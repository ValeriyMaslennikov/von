#!/usr/bin/env python3
"""Determinism witness + speed benchmark for optimization work (§35).

Runs a FIXED mixed scenario through SimState and prints:
  - sha256 over a canonical dump of the final state + every event payload
    (the "witness hash" -- must stay IDENTICAL across optimizations);
  - wall-clock throughput for the slow path and the warp path.

Any optimization that changes the hash is WRONG (instructions.md §35:
"Ускорение, изменяющее смысл симуляции, не считается корректной оптимизацией").

Usage: uv run python scripts/perf_witness.py [--json]
"""
from __future__ import annotations

import hashlib
import json
import sys
import time

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
# the sim never read (night-14 class: dead references); the REAL bounded-work
# knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).
simmod.WARP_MAX_DECIDE_ROUNDS = 4


def canonical(sim: SimState, events: list[dict]) -> str:
    """Canonical bytes: every event payload + the final fleet/world state."""
    h = hashlib.sha256()
    for ev in events:
        h.update(json.dumps(ev, sort_keys=True, default=str).encode())
    ships = []
    for sid in sorted(sim.ships):
        s = sim.ships[sid]
        ships.append({
            "id": sid,
            "state": s.state,
            "star": s.star_id,
            "planet": s.planet_id,
            "tick": sim.tick,
            "dry_kg": round(getattr(s, "dry_kg", 0.0), 6),
            "fuel_kg": round(getattr(s, "fuel_kg", 0.0), 6),
            "hold_kg": round(getattr(s, "hold_kg", 0.0), 6),
            "panel_dose": round(getattr(s, "panel_dose", 0.0), 9),
            "panel_health": round(getattr(s, "panel_health", 0.0), 9),
            "bus_wear": round(getattr(s, "bus_wear", 0.0), 9),
        })
    world = {
        "ships": ships,
        "tick": sim.tick,
        "n_surfaces": len(sim.surfaces),
    }
    h.update(json.dumps(world, sort_keys=True, default=str).encode())
    return h.hexdigest()


def run() -> tuple[str, dict]:
    Bot = load_bot_class()
    events: list[dict] = []
    t_slow = 0.0
    t_warp = 0.0
    slow_ticks = 0
    warp_ticks = 0

    sim = SimState.create(seed=42)
    for _ in range(3):
        sim.spawn_bot_ship(Bot)

    # ---- slow path (gateway realtime style) ----
    t0 = time.perf_counter()
    for _ in range(200):
        sim.step(1)
        events.extend([])
    t_slow += time.perf_counter() - t0
    slow_ticks += 200

    ship = next(iter(sim.ships.values()))
    sim.step(60 * 40)
    if ship.state == "TRANSIT":
        sim.step(sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id), "witness: deploy refused"

    # collect surface events along the way (the real event stream)
    def take_events():
        got = list(getattr(sim, "pending", []))
        sim.pending.clear()
        for surface in getattr(sim, "_surfaces", {}).values():
            got.extend(surface._pending)
            surface._pending.clear()
        return got

    # ---- mixed: warp strides + slow window, several rounds ----
    for _round in range(3):
        t0 = time.perf_counter()
        sim.step(2_000_000)
        warp_ticks += 2_000_000
        t_warp += time.perf_counter() - t0
        events.extend(take_events())
        t0 = time.perf_counter()
        for _ in range(400):
            sim.step(1)
        slow_ticks += 400
        t_slow += time.perf_counter() - t0
        events.extend(take_events())

    events.extend(take_events())
    sim.step(600 * 3)
    slow_ticks += 1800
    events.extend(take_events())

    h = canonical(sim, events)
    stats = {
        "tick": sim.tick,
        "years": round(sim.tick / 525_600, 4),
        "ships": len(sim.ships),
        "events": len(events),
        "slow_ticks": slow_ticks,
        "warp_ticks": warp_ticks,
        "slow_s": round(t_slow, 3),
        "warp_s": round(t_warp, 3),
        "slow_tps": round(slow_ticks / t_slow) if t_slow else 0,
        "warp_tps": round(warp_ticks / t_warp) if t_warp else 0,
    }
    return h, stats


def main():
    t0 = time.perf_counter()
    h, st = run()
    wall = time.perf_counter() - t0
    st["wall_s"] = round(wall, 2)
    print(f"WITNESS {h}")
    print(f"STATS    {json.dumps(st, sort_keys=True)}")
    if "--json" in sys.argv:
        print(json.dumps({"witness": h, **st}, sort_keys=True))


if __name__ == "__main__":
    main()
