"""Live instrumentation of the looping rover's brain on barnard-p3."""

from __future__ import annotations

import pickle
import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_SURFACE_STEPS = 20
simmod.WARP_MAX_SURFACE_TICKS = 10_000
simmod.WARP_MAX_DECIDE_ROUNDS = 4

TARGET = "probe-01-c2-rover"


def main() -> int:
    p = sys.argv[1] if len(sys.argv) > 1 else "/tmp/evo_headless.pkl"
    ticks = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim: SimState = st["sim"]

    surf = sim.get_surface("barnard-p3")
    unit = surf.units.get(TARGET)
    if unit is None:
        print("no unit", TARGET, "on barnard-p3; units:", list(surf.units)[:10])
        return 1
    brain = unit.brain
    print(f"unit {TARGET} at ({unit.x},{unit.y}) state={unit.state_label} "
          f"last_result={unit.last_result}")
    print(f"brain: known={sorted(brain.known_deposits)[:8]} "
          f"failed_n={len(brain.failed_targets)} target={brain.target} "
          f"proposal={brain.proposal} cool={brain.cool_polls}")

    polls = {"n": 0}
    real_decide = brain.decide

    def decide_spy(snapshot):
        polls["n"] += 1
        n0 = polls["n"]
        lr = snapshot.last_result
        acts = real_decide(snapshot)
        if n0 <= 40 or (acts and any(getattr(a, "x", None) == 128 and
                                     getattr(a, "y", None) == 64 for a in acts)):
            vis = {(x, y): ab for x, y, _k, ab in snapshot.visible_deposits}
            print(f"poll{n0} lr={lr} at=({unit.x},{unit.y}) "
                  f"vis_own={vis.get((unit.x, unit.y))} "
                  f"vis_n={len(vis)} "
                  f"-> {[type(a).__name__ + str(getattr(a, 'x', '')) + ',' + str(getattr(a, 'y', '')) for a in acts]} "
                  f"| tgt={brain.target} fail_n={len(brain.failed_targets)} "
                  f"(own_in_fail={(unit.x, unit.y) in brain.failed_targets}) "
                  f"known_n={len(brain.known_deposits)} "
                  f"known_own={(unit.x, unit.y) in brain.known_deposits} "
                  f"cool={brain.cool_polls} alive={unit.alive} state={unit.state_label}")
        return acts

    brain.decide = decide_spy

    refusals = {"n": 0}
    for t in range(ticks):
        evs = surf.advance(surf.tick + 1)
        for ev in evs:
            if ev.get("reason") == "cell_depleted":
                refusals["n"] += 1
                if refusals["n"] <= 6:
                    print(f"  REFUSED t={surf.tick} unit={ev.get('unit_id')}")
    print(f"\nafter {ticks} surface ticks: polls={polls['n']} refusals={refusals['n']} "
          f"unit at ({unit.x},{unit.y}) alive={unit.alive} state={unit.state_label} "
          f"fail_n={len(brain.failed_targets)} known_n={len(brain.known_deposits)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
