"""Long headless run: can the bot fleet capture the whole 10-star neighborhood?

Owner directive (2026-12-03): run until the ships have captured the whole
multi-star system (a probe ARRIVED at every catalog star) — or until it turns
out to be impossible, and then say WHY.

Capture = the union of `visited_stars` over all ships covers all 10 stars
(the probe reached the system; settling is tracked as landings/builds).

Run:  .venv/bin/python scripts/galaxy_conquest_check.py [strides] [stride_ticks] [year_cap]

The warp bounded-work knobs (WARP_MAX_SURFACE_STEPS/TICKS, WARP_MAX_DECIDE_
ROUNDS) are tightened for this multi-kiloyear probe — they are the documented
"how much work one huge stride may do" caps, and a kyr-scale run needs a
smaller per-stride budget to stay inside one wall-clock window. Flights,
arrivals and fuel ledgers are still resolved exactly.
"""

from __future__ import annotations

import collections
import sys
import time

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# Tighten the per-stride work budget (documented warp knobs; see docstring)
# only for kyr-scale strides. Fine-grained runs keep the default budget, so
# the departure-phase economics can be cross-checked unmodified.
STRIDE = 48_000_000  # ~91 sim-years per stride
if STRIDE > 20_000_000:
    # 2026-12-04: the honest tonnage economy (~600 t of depot per star
    # cycle) needs more surface work per stride than the scout-era budget;
    # 200k surface ticks/stride keeps the rovers' delivery rate within ~2.5x
    # of real time (measured: ~50 us per surface tick).
    simmod.WARP_MAX_SURFACE_STEPS = 20
    simmod.WARP_MAX_SURFACE_TICKS = 10_000
    simmod.WARP_MAX_DECIDE_ROUNDS = 4

ALL_STARS = (
    "sol", "alpha-cen", "barnard", "wolf-359", "lalande",
    "sirius", "eps-eri", "ross-128", "procyon", "tau-ceti",
)
YEAR_CAP = 200_000.0
WALL_CAP_S = 45.0 * 60.0
STRIDE = 48_000_000  # ~91 sim-years per stride


def main() -> int:
    global STRIDE
    strides = int(sys.argv[1]) if len(sys.argv) > 1 else 2200
    if len(sys.argv) > 2:
        STRIDE = int(sys.argv[2])
    if len(sys.argv) > 3:
        global YEAR_CAP
        YEAR_CAP = float(sys.argv[3])
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    for _ in range(3):
        sim.spawn_bot_ship(Bot)

    started = time.time()
    arrivals: dict[str, float] = {}          # star -> year of first arrival
    landings: collections.Counter = collections.Counter()
    builds: collections.Counter = collections.Counter()
    inter_departed: collections.Counter = collections.Counter()
    fails: collections.Counter = collections.Counter()
    engines: collections.Counter = collections.Counter()

    def visited_union() -> set[str]:
        out: set[str] = set()
        for s in sim.ships.values():
            out.update(s.visited_stars)
        return out

    captured_at: float | None = None
    for n in range(strides):
        t0 = time.time()
        sim.step(ticks=STRIDE)
        dt = time.time() - t0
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
        for s in sim.ships.values():
            engines[s.engine_name] += 0  # roster presence marker
            if s.state == "TRANSIT":
                try:
                    tgt = sim.planet(s.target_planet_id).star_id
                    dep = sim.planet(s.depart_planet_id).star_id
                except KeyError:
                    continue
                if tgt != dep:
                    inter_departed[tgt] += 0  # destination seen marker
        vis = visited_union()
        if captured_at is None and len(vis) >= len(ALL_STARS):
            captured_at = sim.years
        if n % 10 == 0 or captured_at is not None:
            transits = sum(1 for s in sim.ships.values() if s.state == "TRANSIT")
            print(
                f"stride {n+1:4d} y={sim.years:8.0f} ships={len(sim.ships):2d} "
                f"transits={transits} visited={len(vis)}/10 {sorted(vis)} "
                f"({dt:.2f}s/stride, wall={time.time()-started:.0f}s)",
                flush=True,
            )
        if captured_at is not None:
            break
        if sim.years >= YEAR_CAP:
            print(f"STOP: year cap {YEAR_CAP:.0f} reached", flush=True)
            break
        if time.time() - started > WALL_CAP_S:
            print("STOP: wall-clock cap reached", flush=True)
            break

    # ---------------- final report ----------------
    vis = visited_union()
    print("\n=== FINAL REPORT ===")
    print(f"sim years: {sim.years:.0f}  wall: {time.time()-started:.0f}s")
    print(f"ships: {len(sim.ships)}  visited: {len(vis)}/10")
    print(
        f"CAPTURE: {'YES at year ' + format(captured_at, '.0f') if captured_at else 'NOT ACHIEVED'}"
    )
    print("\nPer-star status:")
    for star in ALL_STARS:
        here = [s for s in sim.ships.values() if s.star_id == star]
        arr = arrivals.get(star)
        arr_s = "-" if arr is None else "y" + format(arr, ".0f")
        print(
            f"  {star:10s} arrived={arr_s:>7s} "
            f"ships_now={len(here):2d} landings={landings[star]:3d} builds={builds[star]:3d}"
        )
    print("\nFleet (diagnostic roles from the pilots):")
    for s in sim.ships.values():
        role = getattr(s.bot, "role", "?") or "?"
        tgt = getattr(s.bot, "target_star", None) or "-"
        g = s.genome
        print(
            f"  {s.id:18s} gen={s.gen} {s.state:8s} star={s.star_id:9s} "
            f"role={role:9s} target={tgt!s:9s} eng={s.engine_name:14s} "
            f"dry={g.dry_kg:6.1f} fuel={s.fuel_kg:7.1f}/{g.fuel_cap_kg:7.1f} "
            f"hold={s.hold_kg:6.1f} hops={s.hops}"
        )
    print(f"\ninterstellar destinations seen: {sorted(set(inter_departed))}")
    print(f"ACTION_FAILED: {dict(fails)}")
    rep = sim.evolution_report()
    print(f"tech_level={rep['tech_level']} gens={rep['generations']}")
    missing = [st for st in ALL_STARS if st not in vis]
    if missing:
        print(f"\nMISSING STARS: {missing}")
        pioneers = [
            (s.id, getattr(s.bot, "target_star", None))
            for s in sim.ships.values()
            if getattr(s.bot, "role", "") == "pioneer"
        ]
        print(f"pioneers and their assigned stars: {pioneers}")
        assigned = {t for _, t in pioneers}
        print(f"distinct assigned target stars: {sorted(x for x in assigned if x)}")
        print(f"stars never assigned to any pioneer: "
              f"{[st for st in ALL_STARS if st != 'sol' and st not in assigned]}")
    print("\nRESULT:", "CAPTURED" if captured_at else "NOT CAPTURED (see reasons above)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
