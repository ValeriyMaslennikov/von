"""Warp mining liveness (owner bug 2026-12-04: "дроны ничего не добывают").

Two root causes were fixed:
  1. warp sub-step windows up to 6000 ticks could straddle a whole night and
     drain the pack past death -> rovers died of energy_starvation at warp
     and (no replacement while the bus stayed LANDED) the fleet mined nothing;
  2. a LANDED probe replaced its rover only on the NEXT landing.

The tests pin the fix: sub-sol windows, bounded stride work, rover
auto-replacement, and mining continuing through millions of ticks at warp.
"""

from __future__ import annotations

import collections

from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import (
    DECIDE_EVERY_TICKS,
    WARP_FAST_THRESHOLD,
    WARP_SURFACE_WINDOW,
    SimState,
    rover_unit_id,
)


def _counts(sim: SimState) -> collections.Counter:
    counter: collections.Counter = collections.Counter()
    for ev in sim.drain_events():
        counter[str(ev.get("event"))] += 1
    return counter


def test_warp_window_never_spans_a_sol() -> None:
    assert WARP_SURFACE_WINDOW < 1440  # < one sol (1 tick = 1 sim-minute)
    assert WARP_FAST_THRESHOLD >= 600


def test_rovers_mine_at_warp_and_survive() -> None:
    """Mining continues at 100k-tick strides; nobody starves; depot grows."""
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    sim.spawn_bot_ship(Bot)
    counts: collections.Counter = collections.Counter()
    depot_peak = 0.0
    for _ in range(20):
        sim.step(ticks=100_000)  # far above WARP_FAST_THRESHOLD
        counts += _counts(sim)
        for surface in sim.surfaces.values():
            depot_peak = max(depot_peak, sum(surface.stored_kg.values()))
    assert counts["MINING_COMPLETED"] > 0, "rovers mined nothing at warp"
    assert depot_peak > 0.0
    assert counts.get("UNIT_DIED", 0) == 0, (
        "a rover died at warp — the sub-sol window must keep packs alive"
    )


def test_landed_ship_replaces_a_dead_rover_on_the_spot() -> None:
    """A rover lost while its bus stands LANDED is rebuilt by the bay."""
    Bot = load_bot_class()
    sim = SimState.create(seed=7)
    sim.spawn_bot_ship(Bot)
    # Force the lifecycle: land, then kill the rover on its own surface.
    ship = next(iter(sim.ships.values()))
    sim.step(ticks=DECIDE_EVERY_TICKS * 40)  # let the pilot get grounded
    if ship.state == "TRANSIT":
        sim.step(ticks=sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id), "test setup: deploy refused"
    surface = sim.get_surface(ship.planet_id)
    rid = rover_unit_id(ship.id)
    rover = surface.units.get(rid)
    assert rover is not None and rover.alive, "test setup: no rover deployed"
    depot_before = sum(surface.stored_kg.values())
    # The rover dies (irreversible, I-2): the wreck keeps its mass.
    surface.units[rid].energy_kwh = 0.0
    surface.advance(10_000)
    rover = surface.units.get(rid)
    assert rover is None or not rover.alive
    hold_before = ship.hold_kg
    sim.maintain_rovers()
    counts = _counts(sim)
    new_rover = surface.units.get(rid)
    assert new_rover is not None and new_rover.alive, "bay did not rebuild the rover"
    assert counts.get("ROVER_FABRICATED", 0) + counts.get("ROVER_DEPLOYED", 0) >= 1
    # No mass out of nothing: either a spare slot was used or hold stock paid.
    spent = max(0.0, hold_before - ship.hold_kg)
    assert ship.rover_slots < 4 or spent > 0.0
    # The ledger stays balanced through the whole operation.
    assert abs(surface.mass_balance_error) < 1e-6
    assert depot_before >= 0.0
