"""Diagnostic: rover deaths + action failures + energy profile at warp."""

from __future__ import annotations

import collections
import sys

from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState, rover_unit_id


def main() -> int:
    strides = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    stride = int(sys.argv[2]) if len(sys.argv) > 2 else 100000
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    sim.spawn_bot_ship(Bot)

    causes: collections.Counter[str] = collections.Counter()
    fails: collections.Counter[str] = collections.Counter()
    samples: list[str] = []
    for n in range(strides):
        sim.step(ticks=stride)
        for ev in sim.drain_events():
            k = ev.get("event", "")
            if k == "UNIT_DIED":
                causes[f"{ev.get('unit_id')}:{ev.get('cause')}"] += 1
            elif k == "ACTION_FAILED":
                fails[str(ev.get("reason"))] += 1
            elif k == "ROVER_DEPLOYED":
                samples.append(f"t={sim.tick} DEPLOY {ev.get('unit_id')} fuel={ev.get('fuel_transferred_kg')}")
            elif k == "ROVER_FABRICATED":
                samples.append(f"t={sim.tick} FAB {ev.get('cost_kg')}")
            elif k == "PART_FAILED":
                samples.append(f"t={sim.tick} PART_FAILED {ev.get('unit_id')} {ev.get('part')}")
        if n % 2 == 0:
            for sid, s in sim.ships.items():
                if s.rover_planet_id:
                    surf = sim.get_surface(s.rover_planet_id)
                    u = surf.units.get(rover_unit_id(sid))
                    if u is not None and u.alive:
                        samples.append(
                            f"t={sim.tick} {sid} rover {u.state_label} en={u.energy_kwh:.1f} "
                            f"x={u.x} y={u.y} cargo={u.cargo_kg:.0f}"
                        )
    print("=== deaths ===")
    for c, n in causes.most_common():
        print(f"  {c}: {n}")
    print("=== action failures ===")
    for f, n in fails.most_common():
        print(f"  {f}: {n}")
    print("=== rover timeline (tail) ===")
    for s in samples[-60:]:
        print(" ", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
