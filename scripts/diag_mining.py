"""Diagnostic: do rovers actually mine in the universe sim?

Runs the real bot fleet, tracks MINING_COMPLETED / CARGO_UNLOADED / depot
growth / rover states, and reports per-planet rover telemetry.
"""

from __future__ import annotations

import collections
import sys

from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState, rover_unit_id


def main() -> int:
    strides = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    stride = int(sys.argv[2]) if len(sys.argv) > 2 else 2000  # below warp threshold
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    sim.spawn_bot_ship(Bot)

    counts: collections.Counter[str] = collections.Counter()
    for n in range(strides):
        sim.step(ticks=stride)
        for ev in sim.drain_events():
            counts[ev.get("event", "?")] += 1
        if n % 5 == 0 or n == strides - 1:
            print(f"--- stride {n} tick={sim.tick} ({sim.years:.2f} y)")
            for sid, s in sim.ships.items():
                rover = None
                depot = 0.0
                rstate = "-"
                if s.rover_planet_id:
                    surf = sim.get_surface(s.rover_planet_id)
                    u = surf.units.get(rover_unit_id(sid))
                    if u is not None:
                        rover = u
                        rstate = f"{u.state_label} mined={u.mined_total_kg:.0f}kg cargo={u.cargo_kg:.0f} en={u.energy_kwh:.2f}"
                    depot = sum(surf.stored_kg.values())
                print(
                    f"  {sid} {s.state} planet={s.planet_id} rover@{s.rover_planet_id or '-'} "
                    f"depot={depot:.0f}kg fuel={s.fuel_kg:.0f} hold={s.hold_kg:.0f} | rover: {rstate}"
                )
    print("=== event counts ===")
    for ev, n in counts.most_common(30):
        print(f"  {ev}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
