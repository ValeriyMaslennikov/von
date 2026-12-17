#!/usr/bin/env python3
"""Profile the simulation hot paths (instructions.md #35: profile BEFORE
optimizing). Two workloads, cProfile top functions each, plus wall-clock
ticks/s baselines for later comparison.

  W1 realtime: seed 42, 3 bot ships, deploy on first planet, step(600) strides
     (the gateway beat at multiplier <= WARP_FAST_THRESHOLD).
  W2 warp: evo_headless-style strides of 2_000_000 ticks (kyr-scale evolution).

Usage: uv run python scripts/profile_sim.py [w1_ticks] [w2_ticks]
"""
from __future__ import annotations

import cProfile
import io
import pstats
import sys
import time

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# same knobs as evo_headless (kyr-scale strides)
# NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
# the sim never read (night-14 class: dead references); the REAL bounded-work
# knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).
simmod.WARP_MAX_DECIDE_ROUNDS = 4


def make_sim(seed: int = 42, n_ships: int = 3) -> SimState:
    Bot = load_bot_class()
    sim = SimState.create(seed=seed)
    for _ in range(n_ships):
        sim.spawn_bot_ship(Bot)
    return sim


def land_first(sim: SimState) -> SimState:
    ship = next(iter(sim.ships.values()))
    sim.step(60 * 40)
    if ship.state == "TRANSIT":
        sim.step(sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id), "deploy refused"
    return sim


def top(func, args, n=18):
    prof = cProfile.Profile()
    prof.enable()
    func(*args)
    prof.disable()
    out = io.StringIO()
    st = pstats.Stats(prof, stream=out)
    st.strip_dirs().sort_stats("cumulative").print_stats(n)
    return out.getvalue(), prof


def w1(n_strides=8, stride=600):
    sim = land_first(make_sim())
    t0 = time.perf_counter()
    for _ in range(n_strides):
        sim.step(stride)
    dt = time.perf_counter() - t0
    return n_strides * stride, dt


def w2(n_strides=6, stride=2_000_000):
    sim = land_first(make_sim())
    t0 = time.perf_counter()
    for _ in range(n_strides):
        sim.step(stride)
    dt = time.perf_counter() - t0
    return n_strides * stride, dt


def main():
    w1_ticks = int(sys.argv[1]) if len(sys.argv) > 1 else 4800
    w2_ticks = int(sys.argv[2]) if len(sys.argv) > 2 else 12_000_000

    ticks, dt = w1()
    print(f"W1 baseline: {ticks} ticks in {dt:.2f}s = {ticks/dt:,.0f} ticks/s "
          f"({dt/ticks*1e6:.1f} us/tick)")

    ticks, dt = w2()
    print(f"W2 baseline: {ticks} ticks in {dt:.2f}s = {ticks/dt:,.0f} ticks/s "
          f"({dt/ticks*1e6:.1f} us/tick)")

    sim = land_first(make_sim())
    out, _ = top(lambda: sim.step(600 * 4), ())
    print("\n=== W1 profile (2400 slow ticks, 1 landed planet) ===")
    print("\n".join(out.splitlines()[4:30]))

    sim = land_first(make_sim())
    out, _ = top(lambda: sim.step(2_000_000 * 2), ())
    print("\n=== W2 profile (4M warp ticks) ===")
    print("\n".join(out.splitlines()[4:30]))


if __name__ == "__main__":
    main()
