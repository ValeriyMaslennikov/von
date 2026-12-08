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

import pytest

import vnp_sim.universe.sim as simmod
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


# ---------------- P1-T3/P2-T2 golden baseline ----------------
def _warp_fingerprint(sim: SimState) -> str:
    """Full deterministic state snapshot: universe + every attached surface."""
    import hashlib
    import json

    payload = {
        "tick": sim.tick,
        "ships": sorted(
            (
                s.id,
                s.state,
                s.planet_id,
                round(s.fuel_kg, 6),
                round(s.dry_kg, 6),
                round(s.hold_kg, 6),
                round(s.engine_hours, 6),
                round(s.bus_wear, 6),
                s.gen,
                s.children,
            )
            for s in sim.ships.values()
        ),
        "surfaces": sorted(
            (
                pid,
                surface.tick,
                surface.truth_fingerprint(),
                round(sum(surface.stored_kg.values()), 6),
                sorted(u.id for u in surface.units.values() if u.alive),
            )
            for pid, surface in sim.surfaces.items()
        ),
        "evolution": sim.evolution_report(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def test_warp_fallback_path_is_deterministic_and_freezes_surfaces() -> None:
    """Golden baseline (P1-T3): the fallback warp path (ANALYTIC_WARP=False,
    explicit since the P2-T3 flip made the analytic catch-up the default) is
    the historical warp -- deterministic across runs, and surfaces stay
    bounded-work frozen between windows (class-C #4 signature:
    surface.tick << sim.tick)."""

    monkey = pytest.MonkeyPatch()
    monkey.setattr(simmod, "ANALYTIC_WARP", False)  # explicit fallback path
    try:
        def run() -> str:
            Bot = load_bot_class()
            sim = SimState.create(seed=42)
            sim.spawn_bot_ship(Bot)
            for _ in range(6):
                sim.step(ticks=100_000)
            return _warp_fingerprint(sim)

        fp1 = run()
        fp2 = run()
        assert fp1 == fp2, "warp fallback must be deterministic"

        # The freeze signature: at least one active surface lags its universe.
        Bot = load_bot_class()
        sim = SimState.create(seed=42)
        sim.spawn_bot_ship(Bot)
        for _ in range(6):
            sim.step(ticks=100_000)
        lagging = [
            (pid, s.tick)
            for pid, s in sim.surfaces.items()
            if s.units and s.tick < sim.tick
        ]
        assert lagging, "expected at least one frozen surface at warp (class-C #4)"
    finally:
        monkey.undo()
