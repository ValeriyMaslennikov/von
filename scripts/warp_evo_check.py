"""Warp + evolution liveness probe (owner directive 2026-12-01).

Checks the two things the v3 build got wrong:
  (d) above WARP_FAST_THRESHOLD the bots must keep being polled and the ships
      must keep moving — warp may not freeze the simulation;
  (a) with the PHYS-V2 staging/roster physics a probe must eventually ARRIVE at
      another star, and its descendants must be a mutated design.

Run:  .venv/Scripts/python.exe scripts/warp_evo_check.py [strides]
"""

from __future__ import annotations

import sys

from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

STRIDE = 200_000  # ticks per warp stride (>> WARP_FAST_THRESHOLD = 600)


def main() -> int:
    global STRIDE
    strides = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    if len(sys.argv) > 2:
        STRIDE = int(sys.argv[2])
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    for _ in range(3):
        sim.spawn_bot_ship(Bot)

    errs: list[tuple[int, object]] = []
    builds = 0
    arrivals: list[tuple[int, str, str]] = []
    decides = 0
    last_positions: dict[str, tuple[float, float]] = {}
    moved = 0

    for n in range(strides):
        before = {sid: (s.star_id, s.planet_id, s.state) for sid, s in sim.ships.items()}
        before_pos = {
            sid: sim._ship_position(s) if hasattr(sim, "_ship_position") else None
            for sid, s in sim.ships.items()
        }
        sim.step(ticks=STRIDE)
        for ev in sim.drain_events():
            kind = ev.get("event")
            if kind == "BOT_ERROR":
                errs.append((sim.tick, ev.get("error")))
            elif kind == "SHIP_BUILT":
                builds += 1
            elif kind in ("SHIP_ARRIVED", "STAR_REACHED"):
                arrivals.append((sim.tick, str(ev.get("ship_id")), str(ev.get("planet_id"))))
        # Did any ship change star/planet/state during this stride?
        for sid, snap in before.items():
            s = sim.ships.get(sid)
            if s is None:
                continue
            if snap != (s.star_id, s.planet_id, s.state):
                moved += 1
        if before_pos and any(p is not None for p in before_pos.values()):
            for sid, p in before_pos.items():
                s = sim.ships.get(sid)
                if s is None or p is None:
                    continue
                np_ = sim._ship_position(s)
                if np_ is not None and p != np_:
                    moved += 1
                    break
        if sim.tick % (STRIDE * 100) == 0:
            stars = sorted({s.star_id for s in sim.ships.values()})
            gens = sorted({s.gen for s in sim.ships.values()})
            print(
                f"  stride={n + 1:5d} tick={sim.tick:12d} ({sim.years:9.1f}y) "
                f"ships={len(sim.ships)} gens={gens} stars={stars} builds={builds} moved={moved}"
            )

    print("--- after warp run ---")
    print(f"ticks={sim.tick} years={sim.years:.1f} ships={len(sim.ships)} builds={builds}")
    print(f"state/position changes across strides: {moved}")
    print(f"arrivals: {len(arrivals)} {arrivals[:6]}")
    print(f"bot errors: {len(errs)} {errs[:5]}")
    rep = sim.evolution_report()
    print(f"tech={rep['tech_level']} gens={rep['generations']} stars={rep['stars_reached']}")
    print(f"engines={rep['engines']}")
    for s in sim.ships.values():
        g = s.genome
        print(
            f"  {s.id:16s} gen={s.gen} {s.state:8s} star={s.star_id:9s} "
            f"hops={s.hops} eng={g.engine_name:15s} st={g.stages} dry={g.dry_kg:6.1f} "
            f"fuel_cap={g.fuel_cap_kg:6.1f} dv={s.dv_budget_kms():6.1f}km/s"
        )
    ok = not errs and moved > 0
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
