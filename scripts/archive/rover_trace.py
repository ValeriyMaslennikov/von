"""Trace the rover life cycle: fabrication, death causes, wrecks, mining.

Fresh sim, 2600 years in warp strides, every fleet-relevant event printed.
"""

from __future__ import annotations

import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState


def main() -> int:
    sim = SimState.create(seed=42)
    anchor = sim.best_planet_of("sol").id
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class("vnp_sim.units.my_bot")
    for i in range(3):
        sim.spawn_ship(
            f"probe-{i + 1:02d}", "sol", anchor, is_bot=True, bot_class=Bot
        )
    t0 = sim.tick
    for stride in range(14):  # 14 x 48M ticks ~ 1280 years... use bigger
        sim.step(ticks=48_000_000)
        evs = sim.drain_events()
        interesting = {}
        for e in evs:
            ev = str(e.get("event"))
            if ev in (
                "ROVER_FABRICATED", "WRECK_RECOVERED", "UNIT_DIED", "ROVER_LOST",
                "SHIP_LANDED", "SHIP_BUILT", "ACTION_FAILED", "ROVER_DEPLOYED",
            ):
                key = ev if ev != "ACTION_FAILED" else f"FAIL:{e.get('reason')}"
                if ev == "UNIT_DIED":
                    key = f"DIED:{e.get('cause')}"
                interesting[key] = interesting.get(key, 0) + 1
        w = sim.get_surface(sim.ships["probe-01"].planet_id)
        print(
            f"y={sim.years:8.0f} ships={len(sim.ships)} units={len(w.units)} "
            f"wrecks={len(w.wrecks)} depot={sum(w.stored_kg.values()):.0f} "
            f"{dict(sorted(interesting.items()))}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
