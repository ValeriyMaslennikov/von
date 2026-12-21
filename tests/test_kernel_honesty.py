"""Kernel honesty pins (night 23): the verdict must never contradict the
world, mass must never be minted, and a bot action must never kill the run.

Each pin names the bug it closes (found by the night-23 parallel audit):

- H1  a rover whose critical part dies IN the departure soak must not crash
      the kernel (export_unit would raise on a dead unit -> the whole run
      died mid-dispatch); the containment wraps the dispatch paths too;
- H2  deploy() lands the ship FIRST: once state=LANDED the action succeeds
      and the rover-fabrication verdict travels in last_result +
      ROVER_FAB_FAILED (the old code returned False with the ship already
      on the ground -- a verdict contradicting the world);
- H3  a nearly-empty belt hands over exactly its remaining mass (the old
      code minted the difference between the yield and the ledger);
- M1  a respawned bot gets a FRESH id -- the dead probe's birth record
      must survive (the id derived from the LIVING count reused numbers);
- M2  refine_ore / build_child refuse honestly when the site vanishes
      instead of forging purity 1.0 / silently skipping the birth
      guarantee (the blanket except KeyError/Exception classes);
- M3  the p-smelter and the stranded-refund keep the chain PARTITION
      invariant (partitions_total == hold_kg) on both sides of the take.
"""
from __future__ import annotations

import pytest

import vnp_sim.engineering.production as prod
import vnp_sim.universe.minor as minor_mod
from vnp_sim.units.unit import DRONE_HOT_CLAMP_C
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.minor import MinorBody
from vnp_sim.universe.sim import SimState

_SEED = 20261207
_HOP_SEED = 100  # the close Sol pair an honest NTP rover can fly (see
# tests/test_drone_flights.py -- p1<->p2 Hohmann 3.83 km/s)


def _light_worlds(sim, pids, g_ms2=1.62):
    """V-12 fixture (2026-12-29): the Pewee rover lifts only from small-g
    worlds; the hop scene white-boxes Luna-like moons (the full note
    lives in tests/test_drone_flights.py)."""
    from vnp_sim.universe.sim import surface_gravity_ms2

    for pid in pids:
        p = sim.planet(pid)
        object.__setattr__(
            p, "density_kg_m3", p.density_kg_m3 * (g_ms2 / surface_gravity_ms2(p))
        )
        object.__setattr__(p, "gravity_ms2", g_ms2)


# ---------------- H1: dispatch containment ----------------
def test_hot_departure_death_never_kills_the_dispatch() -> None:
    """Power part at 0.999 + a hot departure soak: the drone dies (I-2,
    honest), the kernel lives, the events reach the corpus."""
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    unit = sim.spawn_drone("sol-p1")
    plan = sim.drone_hop_plan(sim.planet("sol-p1"), sim.planet("sol-p2"), unit)
    unit.fuel_kg = plan.fuel_kg  # the exact ticket: the hop is affordable
    # One hot-wear step from death on the CRITICAL part, parked AT the
    # clamp: the departure soak (f_asc + f_transfer at 32 kJ/kg into the
    # 4.2 MJ/K bus) then pushes the bus far over it -- hot_ticks alone
    # exceed 20, hot wear alone exceeds (1.0 - 0.999) many times over.
    unit.parts["power"] = unit.parts["power"].model_copy(update={"wear": 0.999})
    unit.temp_c = DRONE_HOT_CLAMP_C + 1.0

    res = sim.drone_travel_to_planet("sol-p1", unit.id, "sol-p2")

    assert res is False  # refused -- and no exception escapes (H1)
    assert not unit.alive  # death is final (I-2)
    assert unit.id not in sim.drone_flights  # the body never boarded
    events = sim.drain_events()
    names = [e["event"] for e in events]
    assert "UNIT_DIED" in names and "WRECK_CREATED" in names
    failed = [e for e in events if e["event"] == "ACTION_FAILED"]
    assert failed and failed[0]["reason"] == "drone_lost_on_departure"


def test_bot_action_crash_is_quarantined_as_bot_error(monkeypatch) -> None:
    """decide() always had its quarantine; the DISPATCH path has it too:
    a raising action surfaces as BOT_ERROR and the run continues."""

    class _BoomBot:
        def __init__(self, ship_id, intel=None, rng=None, genome=None):
            pass

        def decide(self, obs):  # minimal contract bot
            return {"type": "refine-ore"}  # any non-None action

    sim = SimState.create(_SEED)
    ship = sim.spawn_bot_ship(_BoomBot)

    def _boom(ship_id, action):
        raise RuntimeError("boom: dispatch containment pin")

    monkeypatch.setattr(sim, "dispatch_bot_action", _boom)
    sim._run_bot_decisions()  # must not raise (H1b)
    events = [e for e in sim.drain_events() if e["event"] == "BOT_ERROR"]
    assert events and events[0]["ship_id"] == ship.id
    assert "boom: dispatch containment pin" in events[0]["error"]


# ---------------- H2: deploy() verdict honesty ----------------
def test_deploy_lands_even_when_the_rover_cannot_be_fabricated() -> None:
    """rover_slots=0 + empty hold/depot/wrecks: the landing happens (state,
    LANDING_BURN, fuel) -- the ACTION succeeds; the fabrication verdict
    travels in last_result + ROVER_FAB_FAILED instead of a False that
    contradicted the world."""
    sim = SimState.create(_SEED)
    ship = sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    ship.rover_slots = 0
    fuel0 = ship.fuel_kg
    assert ship.hold_kg <= 1e-9  # nothing to build a rover from

    assert sim.deploy(ship.id) is True  # H2: the world landed the ship

    assert ship.state == "LANDED"
    assert ship.fuel_kg < fuel0  # the landing burn was paid
    events = sim.drain_events()
    names = [e["event"] for e in events]
    assert "LANDING_BURN" in names
    assert "SHIP_LANDED" in names
    fab = [e for e in events if e["event"] == "ROVER_FAB_FAILED"]
    assert fab and fab[0]["reason"] == "no_rover_aboard"
    assert ship.last_result == "no_rover_aboard"  # one-shot pilot feedback


# ---------------- H3: the belt ledger is the yield ceiling ----------------
def test_skim_never_mints_mass_from_a_nearly_empty_belt(monkeypatch) -> None:
    """A belt holding its last 500 kg hands over exactly 500 kg -- the hold
    gain equals the ledger drop; the next skim refuses (no_belt_here)."""
    monkeypatch.setattr(minor_mod, "SMALL_BODIES", True)
    sim = SimState.create(_SEED)
    ship = sim.spawn_ship("S-2", "sol", "sol-p1", is_bot=False)
    belt = MinorBody(
        id="sol-belt-h3", star_id="sol", inner_au=2.0, outer_au=3.0,
        mass_kg=5.0e19, resource_rich=1.0,
    )
    sim.minor_bodies["sol"] = (belt,)
    sim.belt_mass_left[belt.id] = 500.0  # the last crumbs

    hold0 = ship.hold_kg
    assert sim.skim_belt(ship.id) is True
    gained = ship.hold_kg - hold0
    assert gained == pytest.approx(500.0)  # H3: clamped to the ledger
    assert sim.belt_mass_left[belt.id] == pytest.approx(0.0)
    events = sim.drain_events()
    skim = [e for e in events if e["event"] == "BELT_SKIMMED"]
    assert skim and skim[0]["kg"] == pytest.approx(500.0, abs=0.1)

    assert sim.skim_belt(ship.id) is False  # drained: honest refusal
    assert ship.last_result == "no_belt_here"


# ---------------- M1: probe ids never reuse a dead ship's slot -------------
def test_respawned_bot_gets_a_fresh_id_and_history_survives() -> None:
    bot_class = load_bot_class()  # the real research pilot
    sim = SimState.create(_SEED)
    b1 = sim.spawn_bot_ship(bot_class)
    b2 = sim.spawn_bot_ship(bot_class)
    assert b1.id == "probe-01" and b2.id == "probe-02"  # legacy numbering
    record_before = dict(sim.births["probe-01"])

    b1.bus_wear = 1.0  # terminal bus fatigue (PHYS stage 7)
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    sim.step(DECIDE_EVERY_TICKS + 1)  # the mortality pass rides the decide cadence
    assert "probe-01" not in sim.ships  # death is final (I-2)
    assert sim.deaths["probe-01"]["cause"] == "bus_wear_exhausted"

    b3 = sim.spawn_bot_ship(bot_class)
    assert b3.id == "probe-03"  # M1: NOT the freed probe-01
    assert sim.births["probe-01"] == record_before  # history intact
    assert "probe-01" in sim.births and "probe-03" in sim.births


# ---------------- M2: honest refusals instead of forged success ------------
def test_refine_ore_refuses_when_the_site_vanishes(monkeypatch) -> None:
    """The old blanket except priced the batch at a FORGED purity 1.0; the
    honest kernel refuses (invalid_target) and refines nothing."""
    import vnp_sim.engineering.quality as quality

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = SimState.create(_SEED)
    ship = sim.spawn_ship("S-3", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 5000.0

    def _boom(geology):
        raise KeyError("site-vanished")

    monkeypatch.setattr(quality, "geology_purity", _boom)
    assert sim.refine_ore(ship.id) is False
    assert ship.last_result == "invalid_target"
    assert ship.hold_kg == pytest.approx(5000.0)  # nothing was consumed
    assert "ORE_REFINED" not in [e["event"] for e in sim.drain_events()]


def test_build_child_refuses_when_the_site_vanishes_and_refunds(monkeypatch) -> None:
    """The birth guarantee must never be silently skipped: an unresolvable
    build site refuses the print and refunds the ore (hold, children slot,
    waste -- all books restored)."""
    sim = SimState.create(_SEED)
    ship = sim.spawn_ship("S-4", "sol", "sol-p1", is_bot=False)
    ship.hold_kg = ship.hold_cap_kg  # can afford any child price
    hold0 = ship.hold_kg
    children0 = ship.children

    def _boom(planet_id):
        raise KeyError("site-vanished")

    monkeypatch.setattr(sim, "planet", _boom)
    assert sim.build_child(ship.id) is False
    assert ship.last_result == "invalid_target"
    assert ship.hold_kg == pytest.approx(hold0)  # full refund
    assert ship.children == children0  # no slot consumed
    assert "SHIP_BUILT" not in [e["event"] for e in sim.drain_events()]


# ---------------- M3: the partition invariant on both sides ----------------
def test_refine_propellant_keeps_the_partition_invariant(monkeypatch) -> None:
    """PROD_CHAIN open: the p-smelter's take draws the partitions ore-first
    (partitions_total == hold_kg after the conversion; the phantom-ore
    class is closed)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = SimState.create(_SEED)
    ship = sim.spawn_ship("S-5", "sol", "sol-p1", is_bot=False)
    ship.set_tanks(ship.fuel_cap_kg * 0.5)  # tank space for the conversion
    ship.hold_kg = 1000.0
    prod.ensure_stocks(ship)["ore"] = 1000.0  # the split is pure ore

    sim.refine_propellant(ship.id)  # arms the accrual clock
    sim.step(50)
    assert sim.refine_propellant(ship.id) is True
    assert prod.partitions_total(prod.ensure_stocks(ship)) == pytest.approx(
        ship.hold_kg, rel=1e-9
    )  # M3a: invariant holds after the take
    assert ship.fuel_kg > ship.fuel_cap_kg * 0.5


def test_stranded_refund_keeps_the_partition_invariant(monkeypatch) -> None:
    """PROD_CHAIN open: a refused (stranded) build refunds the ore into the
    PARTITIONS too -- partitions_total == hold_kg after the rollback."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = SimState.create(_SEED)
    ship = sim.spawn_ship("S-6", "sol", "sol-p1", is_bot=False)
    ship.hold_kg = ship.hold_cap_kg
    prod.ensure_stocks(ship)["ore"] = ship.hold_cap_kg
    ship.set_tanks(0.0)  # the parent cannot feed ANY endowment: a design
    # that clears the assembly gates is still refused -- landable+ascendable
    # needs fuel the empty tank cannot transfer (headroom == 0).
    # The SEED-mother geometry (260 t dry, 4 stages, 2 NTP pods: +1 t of
    # hull per stage over the engine mass -- the tightest legal stack) at
    # fuel_frac 1.6 carries ~21.4 km/s staged dv over the 20 km/s assembly
    # gate; only a chemical family-swap draw falls short, and every
    # attempt draws a FRESH mutation (deterministic for this fixed seed):
    # the loop walks the draws until a valid-but-unfeedable one lands.
    design = {"engine": "nuclear-thermal", "stages": 4,
              "dry_kg": 260_000.0, "fuel_frac": 1.6, "engines": 2}
    verdict = ""
    for _ in range(6):
        if not sim.build_child(ship.id, design):
            verdict = ship.last_result
            if verdict in ("child_stranded", "too_heavy_to_lift"):
                break
    assert verdict in ("child_stranded", "too_heavy_to_lift")
    assert ship.hold_kg == pytest.approx(ship.hold_cap_kg)  # full refund
    assert prod.partitions_total(prod.ensure_stocks(ship)) == pytest.approx(
        ship.hold_kg, rel=1e-9
    )  # M3b: the refund reached the partitions
    assert ship.fuel_kg == pytest.approx(0.0)  # nothing was minted
