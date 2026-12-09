"""Count cell_depleted during real warp strides; compare sensor vs world view."""

from __future__ import annotations

import collections
import pickle
import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.universe.sim import SimState
from vnp_sim.world.state import WorldState

simmod.WARP_MAX_SURFACE_STEPS = 20
simmod.WARP_MAX_SURFACE_TICKS = 10_000
simmod.WARP_MAX_DECIDE_ROUNDS = 4


def main() -> int:
    p = sys.argv[1] if len(sys.argv) > 1 else "/tmp/evo_headless.pkl"
    strides = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim: SimState = st["sim"]

    refusals: collections.Counter = collections.Counter()
    samples = []
    real_mine = WorldState._start_mine
    surf_pid: dict[int, str] = {}

    def mine_spy(self, unit, action, events):
        before = len(events)
        ax, ay = int(action.x), int(action.y)
        axw = ax % self.width
        world_ab = float(self.deposit_abundance[axw, ay])
        dep_id = int(self.deposit_ids[axw, ay])
        ok = real_mine(self, unit, action, events)
        if not ok:
            reason = "?"
            for ev in events[before:]:
                reason = str(ev.get("reason", ev))
            pid = surf_pid.get(id(self), "?")
            refusals[(pid, reason)] += 1
            refusals[(pid, reason, unit.id)] += 1
            if len(samples) < 15 and reason == "cell_depleted":
                snap = self.snapshot_for(unit)
                vis = {(x, y): ab for x, y, _k, ab in snap.visible_deposits}
                samples.append(
                    f"{pid} t={self.tick} unit={unit.id} cell=({ax},{ay}) "
                    f"world_ab={world_ab:.1f} dep_id={dep_id} "
                    f"sensor_ab={vis.get((ax, ay))} unit_at=({unit.x},{unit.y}) "
                    f"state={unit.state_label}"
                )
        return ok

    WorldState._start_mine = mine_spy

    for i in range(strides):
        n0 = sim.tick
        sim.step(4_000_000)
        surf_pid = {id(s): pid for pid, s in sim.surfaces.items()}
        print(f"stride {i}: +{sim.tick - n0} ticks y={sim.years:.0f} "
              f"refusals_total={sum(v for (pid, r, *u), v in refusals.items() if len((pid, r, *u)) == 2)}",
              flush=True)

    print("\n=== refusal counts by (planet, reason) ===")
    agg = collections.Counter()
    for (pid, reason, *uid), n in refusals.items():
        if not uid:
            agg[(pid, reason)] += n
    for (pid, reason), n in agg.most_common(10):
        print(f"  {pid} {reason}: {n}")
    print("\n=== by unit (top) ===")
    per_unit = collections.Counter()
    for (pid, reason, *uid), n in refusals.items():
        if uid and reason == "cell_depleted":
            per_unit[(pid, uid[0])] += n
    for (pid, uid), n in per_unit.most_common(8):
        print(f"  {pid} {uid}: {n}")
    if samples:
        print("\n=== cell_depleted samples (sensor vs world) ===")
        for s in samples:
            print(" ", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
