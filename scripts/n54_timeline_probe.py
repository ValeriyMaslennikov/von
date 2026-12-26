"""N54 timeline probe: WHEN does the full-endowment fleet make its first
move? The universe_real acceptance window is ~90 sols (129,600 ticks);
the 19-year E-probe horizon saw 7 departures -- this probe walks the same
scenario in 129,600-tick strides and prints the first LAND/TRANSIT/DEPLOY
events' tick + the fleet state at the 90-sol boundary.
"""

from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

if os.environ.get("VON_SOLAR_LEGACY_FROM_CONFTEST") == "1":
    os.environ.pop("VON_SOLAR_LEGACY", None)

from vnp_sim.universe.sim import SimState  # noqa: E402


def drain(sim) -> list[dict]:
    got = list(getattr(sim, "pending", []))
    sim.pending.clear()
    for surface in sim.surfaces.values():
        got.extend(surface._pending)
        surface._pending.clear()
    return got


def main() -> None:
    from vnp_sim.universe.bots import load_bot_class

    sim = SimState.create(seed=42)
    bot_class = load_bot_class()
    [sim.spawn_bot_ship(bot_class) for _ in range(3)]
    ninety_sol_ticks = 60 * 24 * 90
    firsts: dict[str, int] = {}
    fleet_at_90 = None
    log = []
    for i in range(20):  # 20 x 90 sols = ~4.9 sim-years
        sim.step(ninety_sol_ticks)
        evs = drain(sim)
        for e in evs:
            k = str(e.get("event", "?"))
            if k not in firsts and k not in ("SHIP_SPAWNED",):
                firsts[k] = sim.tick
                log.append(f"tick={sim.tick} y={sim.tick / 525_600:.3f} "
                           f"FIRST {k}")
        if i == 0:
            fleet_at_90 = [
                {"id": s.id, "state": s.state, "planet": s.planet_id,
                 "hops": s.hops, "fuel": round(s.fuel_kg, 1)}
                for s in sorted(sim.ships.values(), key=lambda x: x.id)
            ]
    for line in log:
        print("TL " + line)
    print("TL fleet_at_90sol " + json.dumps(fleet_at_90, sort_keys=True))
    print("TL final " + json.dumps(
        [{"id": s.id, "state": s.state, "planet": s.planet_id, "hops": s.hops}
         for s in sorted(sim.ships.values(), key=lambda x: x.id)],
        sort_keys=True))


if __name__ == "__main__":
    main()
