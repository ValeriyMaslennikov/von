"""Chunked galaxy-conquest run: survives the sandbox killing long processes.

Same scenario as scripts/galaxy_conquest_check.py, but the sim state is
pickled between chunks, so the run can continue across separate process
invocations:

    uv run python scripts/galaxy_conquest_chunk.py            # keep going
    rm -f /tmp/conquest_state.pkl                             # restart

Each invocation steps until WALL_BUDGET_S is exhausted (or capture / the
year cap), then saves /tmp/conquest_state.pkl and prints the report when
the run is finished.

Optional argv (positional): [fresh] [stride_ticks] [year_cap].
Cleanup 2026-12-17: argv[1] used to set WARP_MAX_SURFACE_TICKS -- a dead
attribute the sim never read (a silent no-op knob). It is gone; argv
positions shifted accordingly.
"""

from __future__ import annotations

import collections
import pickle
import sys
import time

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# NOTE (cleanup 2026-12-17): used to set simmod.WARP_MAX_SURFACE_STEPS/
# TICKS -- constants the sim never read (dead knobs). The REAL bounded-work
# knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY) and stay
# untouched: no pace tuning, the honest duty cycle applies.
simmod.WARP_MAX_DECIDE_ROUNDS = 4

from scripts.galaxy_conquest_check import ALL_STARS  # noqa: E402

STRIDE = 192_000_000  # ~364 sim-years per stride
YEAR_CAP = 200_000.0
WALL_BUDGET_S = 470.0
STATE = "/tmp/conquest_state.pkl"


def main() -> int:
    t_all = time.time()
    Bot = load_bot_class()
    if len(sys.argv) > 1 and sys.argv[1] == "fresh":
        import os

        if os.path.exists(STATE):
            os.remove(STATE)
    if len(sys.argv) > 2:
        global STRIDE
        STRIDE = int(sys.argv[2])
    if len(sys.argv) > 3:
        global YEAR_CAP
        YEAR_CAP = float(sys.argv[3])

    if len(sys.argv) > 1 and sys.argv[1] == "fresh":
        sim = SimState.create(seed=42)
        for _ in range(3):
            sim.spawn_bot_ship(Bot)
        arrivals: dict[str, float] = {}
        landings: collections.Counter = collections.Counter()
        builds: collections.Counter = collections.Counter()
        fails: collections.Counter = collections.Counter()
    else:
        with open(STATE, "rb") as f:
            st = pickle.load(f)
        sim, arrivals, landings, builds, fails = (
            st["sim"], st["arrivals"], st["landings"], st["builds"], st["fails"]
        )

    def visited_union() -> set[str]:
        out: set[str] = set()
        for s in sim.ships.values():
            out.update(s.visited_stars)
        return out

    captured_at: float | None = None
    n = 0
    t0 = time.time()
    while time.time() - t0 < WALL_BUDGET_S:
        sim.step(ticks=STRIDE)
        n += 1
        for ev in sim.drain_events():
            kind = ev.get("event")
            if kind == "SHIP_ARRIVED":
                star = str(ev.get("star_id"))
                if star not in arrivals:
                    arrivals[star] = sim.years
            elif kind == "SHIP_LANDED":
                try:
                    landings[sim.planet(str(ev.get("planet_id"))).star_id] += 1
                except KeyError:
                    pass
            elif kind == "SHIP_BUILT":
                try:
                    builds[sim.planet(str(ev.get("planet_id"))).star_id] += 1
                except KeyError:
                    pass
            elif kind == "ACTION_FAILED":
                fails[str(ev.get("reason"))] += 1
        vis = visited_union()
        if captured_at is None and len(vis) >= len(ALL_STARS):
            captured_at = sim.years
            break
        if sim.years >= YEAR_CAP:
            break

    vis = visited_union()
    done = captured_at is not None or sim.years >= YEAR_CAP
    print(
        f"chunk: +{n} strides y={sim.years:.0f} ships={len(sim.ships)} "
        f"visited={len(vis)}/10 {'CAPTURED y=%.0f' % captured_at if captured_at else ''} "
        f"(wall={time.time() - t_all:.0f}s)",
        flush=True,
    )
    print(f"stars: {sorted(vis)}", flush=True)

    if not done:
        with open(STATE, "wb") as f:
            pickle.dump(
                {"sim": sim, "arrivals": arrivals, "landings": landings,
                 "builds": builds, "fails": fails}, f
            )
        print("state saved ->", STATE, flush=True)
        return 0

    # Save the final state too: it is the diagnostic material for a
    # "why did star X never get reached" post-mortem.
    with open(STATE, "wb") as f:
        pickle.dump(
            {"sim": sim, "arrivals": arrivals, "landings": landings,
             "builds": builds, "fails": fails}, f
        )
    print("final state saved ->", STATE, flush=True)

    # ---------------- final report ----------------
    print("\n=== FINAL REPORT ===", flush=True)
    print(f"sim years: {sim.years:.0f}", flush=True)
    print(f"ships: {len(sim.ships)}  visited: {len(vis)}/10", flush=True)
    print(
        f"CAPTURE: {'YES at year ' + format(captured_at, '.0f') if captured_at else 'NOT ACHIEVED'}",
        flush=True,
    )
    print("\nPer-star status:", flush=True)
    for star in ALL_STARS:
        here = [s for s in sim.ships.values() if s.star_id == star]
        arr = arrivals.get(star)
        arr_s = "-" if arr is None else "y" + format(arr, ".0f")
        print(
            f"  {star:10s} arrived={arr_s:>7s} "
            f"ships_now={len(here):2d} landings={landings[star]:3d} builds={builds[star]:3d}",
            flush=True,
        )
    print("\nFleet (diagnostic roles from the pilots):", flush=True)
    for s in sim.ships.values():
        role = getattr(s.bot, "role", "?") or "?"
        tgt = getattr(s.bot, "target_star", None) or "-"
        g = s.genome
        print(
            f"  {s.id:18s} gen={s.gen} {s.state:8s} star={s.star_id:9s} "
            f"role={role:9s} target={tgt!s:9s} eng={s.engine_name:14s} "
            f"dry={g.dry_kg:6.1f} fuel={s.fuel_kg:7.1f}/{g.fuel_cap_kg:7.1f} "
            f"hold={s.hold_kg:6.1f} hops={s.hops}",
            flush=True,
        )
    print(f"\nACTION_FAILED: {dict(fails)}", flush=True)
    rep = sim.evolution_report()
    print(f"tech_level={rep['tech_level']} gens={rep['generations']}", flush=True)
    missing = [st for st in ALL_STARS if st not in vis]
    if missing:
        print(f"\nMISSING STARS: {missing}", flush=True)
        pioneers = [
            (s.id, getattr(s.bot, "target_star", None))
            for s in sim.ships.values()
            if getattr(s.bot, "role", "") == "pioneer"
        ]
        print(f"pioneers and their assigned stars: {pioneers}", flush=True)
    print("\nRESULT:", "CAPTURED" if captured_at else "NOT CAPTURED (see reasons above)", flush=True)
    with open("/tmp/conquest_report.txt", "w") as f:
        f.write(f"captured_at={captured_at}\nyears={sim.years}\nvisited={sorted(vis)}\n")
        f.write(f"arrivals={arrivals}\nlandings={dict(landings)}\nbuilds={dict(builds)}\n")
        f.write(f"fails={dict(fails)}\nships={len(sim.ships)}\ntech={rep['tech_level']}\n")
        f.write(f"gens={rep['generations']}\n")
        for s in sim.ships.values():
            f.write(f"{s.id} gen={s.gen} {s.state} star={s.star_id} "
                    f"eng={s.engine_name} dry={s.genome.dry_kg} fuel={s.fuel_kg:.1f}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
