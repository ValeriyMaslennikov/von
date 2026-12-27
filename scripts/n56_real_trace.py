"""N56: run the REAL _child_design on the seed_fulltank_legacy scene with
the code's own N48_DBG hook (the family-attempt trace)."""

from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEST", "1")


def main() -> None:
    from vnp_sim.units import my_bot as mb
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    orig_land = mb.Bot._worlds_land_ticket

    def land_traced(self, star, dry, thrust_n, ue, stages):
        r = orig_land(self, star, dry, thrust_n, ue, stages)
        print(f"  [V7] star={star} dry={dry:.1f} thrust={thrust_n:.0f} "
              f"ue={ue} st={stages} -> "
              f"{'None' if r is None else (r[0], round(r[1][1], 1))}",
              flush=True)
        return r

    mb.Bot._worlds_land_ticket = land_traced

    sim = SimState.create(42)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    ship.set_tanks(ship.fuel_cap_kg)
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    d0 = bot._child_design(o)
    print(f"d0={d0}")


if __name__ == "__main__":
    main()
