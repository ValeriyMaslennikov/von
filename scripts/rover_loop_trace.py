"""Trace rover mine-refusal loop: sensor view vs world grid at the same cell."""

from __future__ import annotations

import collections
import pickle
import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_SURFACE_STEPS = 20
simmod.WARP_MAX_SURFACE_TICKS = 10_000
simmod.WARP_MAX_DECIDE_ROUNDS = 4


def main() -> int:
    p = sys.argv[1] if len(sys.argv) > 1 else "/tmp/evo_headless.pkl"
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim: SimState = st["sim"]

    # Which surfaces have live rovers?
    surf_rover: dict[str, int] = {}
    for ship in sim.ships.values():
        pid = getattr(ship, "rover_planet_id", None)
        if pid:
            surf_rover[pid] = surf_rover.get(pid, 0) + 1
    print("rover hosts:", surf_rover)
    pid = max(surf_rover, key=surf_rover.get)
    surf = sim.get_surface(pid)
    print(f"surface {pid}: units={len(surf.units)} tick={surf.tick}")

    # Instrument _start_mine refusals
    refusals: collections.Counter = collections.Counter()
    real_mine = surf._start_mine

    def mine_spy(unit, action, events):
        before = len(events)
        ok = real_mine(unit, action, events)
        if not ok and events and events[-1][0] if isinstance(events[-1], tuple) else False:
            pass
        if not ok:
            reason = "?"
            for e in events[before:]:
                reason = str(e)
            refusals[(unit.id, (action.x, action.y), reason)] += 1
        return ok

    surf._start_mine = mine_spy

    # Instrument brain decisions of one chatty rover
    for t in range(600):
        surf.advance(surf.tick + 1)

    print(f"\n=== refusals in 600 surface ticks ({pid}) ===")
    for (uid, cell, reason), n in refusals.most_common(12):
        print(f"  {uid} cell={cell} n={n} reason={reason[:60]}")

    # For the top offender: brain view vs world grid
    if refusals:
        uid = refusals.most_common(1)[0][0][0]
        unit = surf.units.get(uid)
        if unit is not None and unit.alive:
            snap = surf.snapshot_for(unit)
            vis = {(x, y): ab for x, y, _k, ab in snap.visible_deposits}
            ux, uy = unit.x, unit.y
            wx = float(surf.deposit_abundance[ux, uy])
            dep_id = int(surf.deposit_ids[ux, uy])
            print(f"\n{uid} at ({ux},{uy}) state={unit.state_label}")
            print(f"  sensor visible[(ux,uy)] = {vis.get((ux, uy))}")
            print(f"  world  deposit_abundance = {wx}  dep_id={dep_id}")
            print(f"  MIN_USABLE={MIN_USABLE_ABUNDANCE}")
            print(f"  brain: known={len(unit.brain.known_deposits)} "
                  f"failed={len(unit.brain.failed_targets)} "
                  f"target={unit.brain.target} proposal={unit.brain.proposal}")
            print(f"  visible cells >=MIN: "
                  f"{sum(1 for v in vis.values() if v >= MIN_USABLE_ABUNDANCE)} "
                  f"(visible total {len(vis)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
