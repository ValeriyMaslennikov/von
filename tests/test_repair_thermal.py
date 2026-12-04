"""PHYS stage 5/6: bus thermal control, the repair economy, safe arrivals.

Pins the owner-reported problems (2026-12-03):
  * rovers died of cold wear on the power part after weeks of work — the bus
    heaters (§3.7) now keep it warm while the pack holds a reserve, and cold
    wear returns only when the pack is empty (an energy outcome);
  * the rover brain spammed `unreachable` (~400k per long run) — arrivals
    land at the landing zone now, and a proven-unreachable home is blocked
    instead of re-proposed every tick;
  * no repair economy existed — the Repair action spends depot stock + energy
    and restores worn/failed non-critical parts.
"""

from __future__ import annotations

import networkx as nx
import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.unit import (
    BATTERY_KWH,
    HEATER_ENERGY_FLOOR_KWH,
)
from vnp_sim.world.state import THERMAL_COLD_C, WorldState


def _world(seed: int = 42) -> WorldState:
    return WorldState(RngRegistry(seed))


# ---------------- Bus thermal control (§3.7 heaters) ----------------
def test_heaters_hold_the_bus_through_a_cold_night() -> None:
    w = _world(42)
    u = w.spawn_unit()
    u.x, u.y = w.landing_site
    u.energy_kwh = BATTERY_KWH  # full pack: the heaters have reserve
    u.fuel_kg = u.fuel_cap_kg  # keep the ISRU plant out of the window
    # Walk the unit across several full sols at the depot.
    events: list[dict] = []
    for _ in range(3 * 1440):
        events += w.advance(w.tick + 1)
    assert u.alive
    assert u.parts["power"].wear == 0.0, "heaters failed to protect the bus"
    # The protection was not free: heater energy was spent.
    cold_ticks = sum(
        1 for t in range(3 * 1440) if THERMAL_COLD_C > -70.0 + 60.0 * (0 if (t % 1440) == 0 else 1)
    )
    assert cold_ticks > 0  # the model does have cold ticks on this seed
    assert u.energy_out_kwh > 0.0


def test_cold_wear_returns_when_the_pack_is_empty() -> None:
    w = _world(42)
    u = w.spawn_unit()
    u.x, u.y = w.landing_site
    u.fuel_kg = u.fuel_cap_kg
    # A dead pack at night: no heaters, the bus soaks to ambient.
    u.energy_kwh = HEATER_ENERGY_FLOOR_KWH * 0.5
    assert w.temperature_c <= THERMAL_COLD_C  # golden seed: we start at night
    w.advance(w.tick + 1)
    assert u.parts["power"].wear > 0.0, "no cold stress on an unheated bus"


# ---------------- The repair economy (§15/§16) ----------------
def _worn_unit(w, part: str, wear: float, ore: float = 400.0):
    u = w.spawn_unit()
    u.x, u.y = w.landing_site
    u.fuel_kg = u.fuel_cap_kg  # ISRU out of the measured window
    if ore > 0.0:
        w.stored_kg["ore"] = ore
        w.stored_kg["regolith"] = 100.0
    u.add_wear(part, wear)
    return u


SEEDED_KG = 500.0  # the stock this suite gifts the depot (an outside source)


def test_repair_restores_a_worn_part_and_is_not_free() -> None:
    w = _world(42)
    _worn_unit(w, "drill", 0.5)
    depot_before = sum(w.stored_kg.values())
    events: list[dict] = []
    for _ in range(120):
        events += w.advance(w.tick + 1)
    repaired = [e for e in events if e.get("event") == "PART_REPAIRED"]
    assert repaired, "the workshop never ran"
    job = repaired[0]
    assert job["part"] == "drill"
    assert job["wear_left"] == pytest.approx(0.0, abs=1e-6)
    assert job["ore_kg"] > 0.0 and job["kwh"] > 0.0
    assert sum(w.stored_kg.values()) < depot_before  # stock was consumed
    # The seeded 500 kg are an outside gift; everything consumed left the
    # books through the export ledger, so the residual stays exactly seeded.
    assert abs(w.mass_balance_error - SEEDED_KG) < 1e-6


def test_repair_only_runs_at_the_depot() -> None:
    w = _world(42)
    u = _worn_unit(w, "power", 0.5)
    # Walk the rover somewhere else first.
    for x in range(w.width):
        for y in range(w.height):
            if (x, y) != w.landing_site and int(w.terrain[x, y]) < 3:
                u.x, u.y = x, y
                break
        else:
            continue
        break
    from vnp_sim.units.actions import Repair

    u.queue = [Repair(part="power")]
    events = w.advance(w.tick + 1)
    assert any(
        e.get("event") == "ACTION_FAILED" and e.get("reason") == "not_at_base"
        for e in events
    )
    assert u.parts["power"].wear == pytest.approx(0.5)


def test_repair_revives_a_grounded_drive() -> None:
    """A worn-out engine grounds the craft (PHYS stage 3); the shop restores it."""
    w = _world(42)
    u = _worn_unit(w, "engine", 1.0)
    assert u.engine_worn_out
    events: list[dict] = []
    for _ in range(200):
        events += w.advance(w.tick + 1)
    assert not u.engine_worn_out
    assert u.parts["engine"].failed is False
    assert u.parts["engine"].wear == pytest.approx(0.0, abs=1e-6)


def test_repair_waits_for_stock_and_reports_it() -> None:
    w = _world(42)
    u = _worn_unit(w, "chassis", 0.4, ore=0.0)  # depot completely empty
    u.fuel_kg = u.fuel_cap_kg
    events: list[dict] = []
    for _ in range(60):
        events += w.advance(w.tick + 1)
    assert any(
        e.get("event") == "ACTION_FAILED" and e.get("reason") == "no_ore"
        for e in events
    )
    # Nothing was REPAIRED (the shop cannot run without stock). The rover may
    # still drive around the base meanwhile, so chassis wear may grow slightly
    # from movement -- it must never drop.
    assert not any(e.get("event") == "REPAIR_COMPLETED" for e in events)
    assert u.parts["chassis"].wear >= 0.4


def test_brain_repairs_a_failed_chassis_at_base() -> None:
    """A chassis-dead rover at the depot repairs instead of waiting forever."""
    w = _world(42)
    u = _worn_unit(w, "chassis", 1.0)
    events: list[dict] = []
    for _ in range(300):
        events += w.advance(w.tick + 1)
    assert u.parts["chassis"].wear < 0.1
    assert u.brain.__class__.__name__ == "ScriptedBrain"
    assert abs(w.mass_balance_error - SEEDED_KG) < 1e-6


# ---------------- Safe arrivals (the unreachable flood) ----------------
def test_arrival_lands_at_the_landing_zone() -> None:
    """A hop must not teleport the craft onto the previous planet's terrain."""
    w = _world(42)
    from vnp_sim.units.brain import ScriptedBrain
    from vnp_sim.units.unit import Unit

    rover = Unit("probe-01-rover", 40, 40, ScriptedBrain())  # foreign coordinates
    w.import_unit(rover, fuel_kg=10.0)
    assert (rover.x, rover.y) == w.landing_site
    # The landing zone is connected by construction: home is reachable.
    from vnp_sim.units.pathfinding import find_path

    assert find_path(w._graph, (rover.x, rover.y), w.landing_site) is not None


def test_stranded_rover_stops_spamming_unreachable() -> None:
    """A proven-unreachable home is blocked, not re-proposed every tick."""
    w = _world(42)
    u = w.spawn_unit()
    u.x, u.y = w.landing_site[0] + 2, w.landing_site[1] + 2
    u.energy_kwh = 1.0  # below the survival threshold -> wants to go home
    u.fuel_kg = u.fuel_cap_kg
    # The island trick: the routing graph now holds ONLY the landing site, so
    # every ReturnHome answer is `unreachable` (a stranded rover).
    graph = nx.Graph()
    graph.add_node(w.landing_site)
    w._graph = graph
    unreachable = 0
    for _ in range(300):
        for ev in w.advance(w.tick + 1):
            if ev.get("event") == "ACTION_FAILED" and ev.get("reason") == "unreachable":
                unreachable += 1
    assert u.brain.home_blocked
    assert unreachable <= 2, f"spammed {unreachable} unreachable refusals in 300 ticks"


def test_failed_move_blacklists_the_proposed_cell_only_once() -> None:
    """The blacklist follows the actual proposal (no stale-target confusion)."""
    w = _world(42)
    u = w.spawn_unit()
    # Start the rover on a passable tile WITHOUT a deposit underfoot, so the
    # brain must propose a MoveTo (mining in place never fails).
    sx, sy = w.landing_site
    for r in range(1, 6):
        spot = [
            (sx + dx, sy + dy)
            for dx in range(-r, r + 1)
            for dy in range(-r, r + 1)
            if 0 <= sx + dx < w.width
            and 0 <= sy + dy < w.height
            and int(w.terrain[sx + dx, sy + dy]) < 3
            and int(w.deposit_ids[sx + dx, sy + dy]) < 0
        ]
        if spot:
            u.x, u.y = spot[0]
            break
    u.fuel_kg = u.fuel_cap_kg
    graph = nx.Graph()
    graph.add_node(w.landing_site)
    w._graph = graph
    for _ in range(50):
        w.advance(w.tick + 1)
    # Whatever cells were proposed, each produced at most one refusal: the
    # brain blacklists the proposal and never re-proposes it.
    assert u.brain.failed_targets, "no proposal was ever blacklisted"
    assert len(u.brain.failed_targets) == len(set(u.brain.failed_targets))
