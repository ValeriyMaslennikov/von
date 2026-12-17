"""Headless evolution run with my_bot: collect errors, check colonization.

Chunked like galaxy_conquest_chunk.py -- survives the sandbox killing long
processes. The sim state is pickled between invocations:

    uv run python scripts/evo_headless.py                 # keep going
    EVO_FRESH=1 uv run python scripts/evo_headless.py     # restart

    argv: [wall_s] [stride] [year_cap] [seed]

    EVO_STATE=/path/evo.pkl ...   # distinct state file: PARALLEL seeds
                                  # (each seed needs its own file)

Reports: bot errors (first 200 logged), failure reasons, fleet lifecycle
(SHIP_LOST / ENGINE_REFIT counters -- PHYS stage 7 mortality), transits,
arrivals (incl. interstellar), builds, visited stars and evolution_report.
"""

from __future__ import annotations

import collections
import os
import pickle
import sys
import time

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# Tighten the per-stride work budget for kyr-scale strides (documented knobs).
# NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
# the sim never read (night-14 class: dead references); the REAL bounded-work
# knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).
simmod.WARP_MAX_DECIDE_ROUNDS = 4

STRIDE = 2_000_000  # ~3.8 sim-years per stride
YEAR_CAP = 120_000.0
WALL_BUDGET_S = 470.0
SEED = 42
STATE = os.environ.get("EVO_STATE", "/tmp/evo_headless.pkl")

BOT_ERR_SAMPLE = 200


def main() -> int:
    global STRIDE, YEAR_CAP, SEED, WALL_BUDGET_S
    args = sys.argv[1:]
    if args:
        WALL_BUDGET_S = float(args[0])
    if len(args) > 1:
        STRIDE = int(args[1])
    if len(args) > 2:
        YEAR_CAP = float(args[2])
    if len(args) > 3:
        SEED = int(args[3])
    if os.environ.get("EVO_WALL_S"):
        WALL_BUDGET_S = float(os.environ["EVO_WALL_S"])

    Bot = load_bot_class()
    fresh = bool(os.environ.get("EVO_FRESH"))
    if fresh and os.path.exists(STATE):
        os.remove(STATE)

    if fresh or not os.path.exists(STATE):
        sim = SimState.create(seed=SEED)
        for _ in range(3):
            sim.spawn_bot_ship(Bot)
        stats = {
            "bot_errors": collections.Counter(),
            "bot_err_log": [],
            "deaths": 0,
            "refits": 0,
            "transits": 0,
            "arrivals": 0,
            "inter_arrivals": 0,
            "landings": 0,
            "builds": collections.Counter(),
            "fails": collections.Counter(),
        }
    else:
        with open(STATE, "rb") as f:
            st = pickle.load(f)
        sim, stats = st["sim"], st["stats"]

    def visited_union() -> set[str]:
        out: set[str] = set()
        for s in sim.ships.values():
            out.update(s.visited_stars)
        return out

    done = False
    n = 0
    t0 = time.time()
    while time.time() - t0 < WALL_BUDGET_S:
        sim.step(ticks=STRIDE)
        n += 1
        for ev in sim.drain_events():
            kind = ev.get("event")
            if kind == "BOT_ERROR":
                err = str(ev.get("error", "?"))[:160]
                stats["bot_errors"][err.split(":")[0]] += 1
                if len(stats["bot_err_log"]) < BOT_ERR_SAMPLE:
                    stats["bot_err_log"].append(f"y={sim.years:.0f} {ev.get('ship_id')}: {err}")
            elif kind == "SHIP_DEPARTED":
                stats["transits"] += 1
            elif kind == "SHIP_ARRIVED":
                stats["arrivals"] += 1
                if ev.get("interstellar"):
                    stats["inter_arrivals"] += 1
            elif kind == "SHIP_LANDED":
                stats["landings"] += 1
            elif kind == "SHIP_LOST":
                stats["deaths"] += 1
                stats.setdefault("death_causes", collections.Counter())
                stats["death_causes"][str(ev.get("cause", "?"))] += 1
            elif kind == "ENGINE_REFIT":
                stats["refits"] += 1
            elif kind == "ACTION_FAILED":
                stats["fails"][str(ev.get("reason", "?"))] += 1
            elif kind in ("UNIT_DEATH", "ROVER_DEATH", "UNIT_DIED"):
                stats.setdefault("rover_deaths", collections.Counter())
                stats["rover_deaths"][str(ev.get("cause", "?"))] += 1
            elif kind in ("ROVER_DISPATCHED", "DEPOT_LOADED", "ISRU_REFINED",
                          "WRECK_RECOVERED", "ROVER_FABRICATED", "SHIP_BUILT"):
                stats["builds"][kind] += 1
        if sim.years >= YEAR_CAP:
            done = True
            break

    vis = visited_union()
    fleet_dry = sum(s.dry_kg for s in sim.ships.values())
    fleet_fuel = sum(s.fuel_kg for s in sim.ships.values())
    fleet_hold = sum(s.hold_kg for s in sim.ships.values())
    wear = sorted(
        ((s.bus_wear, s.engine_hours, s.id, s.gen) for s in sim.ships.values()),
        reverse=True,
    )
    print(
        f"evo chunk: +{n} strides y={sim.years:.0f} ships={len(sim.ships)} "
        f"visited={len(vis)}/10 (wall={time.time() - t0:.0f}s, stride={STRIDE})",
        flush=True,
    )
    print(f"transits={stats['transits']} arrivals={stats['arrivals']} "
          f"(inter={stats['inter_arrivals']}) landings={stats['landings']} "
          f"deaths={stats['deaths']} refits={stats['refits']}", flush=True)
    print(f"fleet mass t: dry={fleet_dry / 1000:.0f} fuel={fleet_fuel / 1000:.0f} "
          f"hold={fleet_hold / 1000:.0f}", flush=True)
    print(f"builds: {dict(stats['builds'])}", flush=True)
    print(f"fails: {dict(stats['fails'])}", flush=True)
    print(f"bot_errors: {dict(stats['bot_errors'])}", flush=True)
    if stats["bot_err_log"]:
        print("bot_err sample:", flush=True)
        for line in stats["bot_err_log"][:10]:
            print(f"  {line}", flush=True)
    if wear:
        print("top bus wear:", flush=True)
        for w, eh, sid, gen in wear[:5]:
            print(f"  {sid} gen{gen} bus_wear={w:.3f} engine_h={eh:.1f}", flush=True)
    rep = sim.evolution_report()
    print(f"evolution: gen={rep['generations']} tech={rep['tech_level']} "
          f"engines={rep['engines']}", flush=True)
    print(f"stars_reached: {rep['stars_reached']}", flush=True)
    # PHASE 9 (§59): the memory-evolution verdicts, when the AI gate is open.
    ai = rep.get("ai")
    if ai:
        print(f"ai_evolution: agents={ai['agents']} degraded={ai['degraded']} "
              f"spec={ai['specialization']} fitness_best={ai['fitness_best']} "
              f"fitness_avg={ai['fitness_avg']}", flush=True)

    if done:
        if os.path.exists(STATE):
            os.remove(STATE)
        print("RUN COMPLETE", flush=True)
        return 0
    with open(STATE, "wb") as f:
        pickle.dump({"sim": sim, "stats": stats}, f)
    print("state saved ->", STATE, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
