#!/usr/bin/env python3
"""N24-A4 (TZ-AI-MULTIAGENT section 4): honest throughput benchmark.

Measures sim-years per wall second in BOTH time modes (stepwise slow
path; analytic warp path) against fleet size, plus process RSS -- the
numbers the owner needs to pick a multiplier for a 16 GB / no-GPU PC.
Headless (no gateway, no client): the client's rendering cost is a
separate axis (the Godot client is GPU/window-bound, the sim is pure
CPU). Reports medians of 3 runs per cell.

    python scripts/bench_years_per_sec.py [--ships 1,3,8,16,32] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

sys.path.insert(0, ".")

os.environ.pop("VON_SOLAR_LEGACY", None)  # bench the REAL universe

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_DECIDE_ROUNDS = 4

TICKS_PER_YEAR = 525_600


def rss_mb() -> float:
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return -1.0


def bench_cell(n_ships: int, mode: str, seconds: float = 8.0) -> dict:
    """One (ships, mode) cell: median ticks/sec over 3 fresh runs."""
    rates = []
    mems = []
    for _ in range(3):
        sim = SimState.create(seed=42)
        for i in range(n_ships):
            sim.spawn_ship(f"probe-{i:02d}", "sol",
                           sim.best_planet_of("sol").id, is_bot=False)
        # fleet ships without brains: decision cycles are CHEAP; with rule
        # bots the decide cost dominates -- bench BOTH? keep pilots off:
        # the pure-physics ceiling, honestly labelled.
        if mode == "slow":
            # stepwise: measure short bursts (the slow path is O(ticks))
            n = 0
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < seconds:
                sim.step(200)
                n += 200
            rates.append(n / (time.perf_counter() - t0))
        else:
            n = 0
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < seconds:
                sim.step(2_000_000)
                n += 2_000_000
            rates.append(n / (time.perf_counter() - t0))
        mems.append(rss_mb())
    tps = statistics.median(rates)
    return {
        "ships": n_ships,
        "mode": mode,
        "ticks_per_sec": round(tps, 1),
        "years_per_sec": round(tps / TICKS_PER_YEAR, 5),
        "rss_mb": round(statistics.median(mems), 1),
    }


def bench_bots(seconds: float = 10.0) -> dict:
    """The pilot cost axis: the same fleet WITH the rule bot brains."""
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class()
    rates = []
    for _ in range(2):
        sim = SimState.create(seed=42)
        for _ in range(3):
            sim.spawn_bot_ship(Bot)
        n = 0
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < seconds:
            sim.step(2_000_000)
            n += 2_000_000
        rates.append(n / (time.perf_counter() - t0))
    tps = statistics.median(rates)
    return {
        "ships": 3,
        "mode": "warp+rulebots",
        "ticks_per_sec": round(tps, 1),
        "years_per_sec": round(tps / TICKS_PER_YEAR, 5),
        "rss_mb": round(rss_mb(), 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ships", default="1,3,8,16,32")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    sizes = [int(x) for x in args.ships.split(",")]
    rows = []
    print("mode                 ships   ticks/s      years/s     rss_mb")
    for n in sizes:
        for mode in ("slow", "warp"):
            cell = bench_cell(n, mode)
            rows.append(cell)
            print(f"{cell['mode']:<20} {cell['ships']:>5} "
                  f"{cell['ticks_per_sec']:>10.1f} "
                  f"{cell['years_per_sec']:>11.5f} "
                  f"{cell['rss_mb']:>10.1f}")
    bots = bench_bots()
    rows.append(bots)
    print(f"{bots['mode']:<20} {bots['ships']:>5} "
          f"{bots['ticks_per_sec']:>10.1f} "
          f"{bots['years_per_sec']:>11.5f} "
          f"{bots['rss_mb']:>10.1f}")
    if args.json:
        print(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
