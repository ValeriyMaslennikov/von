"""N71 (the designed-engineering batch, PREREG-H1-DESIGNED-DIAGNOSTIC item
(g)): the founder FAILURE-MODE probe -- the honest per-founder measurement
BEFORE any re-specification.

Discipline (the N56-A precedent): roots are MEASURED with probes BEFORE
one line of the founder spec changes. For every designed founder this probe
publishes:

- the spawn truth: dry/fuel/hold, the stage families, the per-tank fills
  (the bus-first kined endowment policy);
- the ORBIT VERDICT at the cradle anchor (the fleet stranded-check's own
  gates, mirrored verbatim): can_land (the landing ticket + TWR), can_hop
  (hop_min_kg over the menu), can_refine, stranded;
- a short live window (the diagnostic's strandings happen by y ~ 8-12):
  every SHIP_LOST/ACTION_FAILED/refusal fact, the per-founder death year.

Usage:
    .venv/bin/python scripts/n71_designed_probe.py [--years 12] [--seed 4200]
"""

from __future__ import annotations

import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import campaign_runs as cr

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class


def probe(seed: int, years: float) -> int:
    Bot = load_bot_class()
    sim = simmod.SimState.create(seed=int(seed))
    cr.spawn_fleet(sim, Bot, "designed")
    print(f"=== seed {seed}: the spawn truth ===")
    for sid, s in sim.ships.items():
        fams = s.stage_families if s.stage_families else (s.engine_name,)
        tanks = ""
        if getattr(s, "stage_structs", None):
            rows = []
            for j, st in enumerate(s.stage_structs):
                rows.append(
                    f"st{j}:{st.family}/{st.propellant_kind or "storable"}="
                    f"{s.stage_fuel_kg(j):.0f}/{st.propellant_cap_kg:.0f}kg"
                )
            tanks = " " + " ".join(rows)
        print(f"{sid}: dry={s.dry_kg:.0f} fuel={s.fuel_kg:.0f} "
              f"hold={s.hold_kg:.0f}/{s.hold_cap_kg:.0f} "
              f"stages={s.stages} fams={'>'.join(fams)}{tanks}")
        # the orbit verdict at the cradle (pure read, the fleet's own gates)
        verdict = sim._orbit_strand_state(s) if hasattr(sim, "_orbit_strand_state") else None
        if verdict is None:
            verdict = sim._orbit_strand_state(s) if hasattr(sim, "_orbit_strand_state") else None
        if verdict is not None:
            print(f"    verdict: can_land={verdict['can_land']} "
                  f"landing_kg={verdict['landing_kg'] and round(verdict['landing_kg'], 1)} "
                  f"can_hop={verdict['can_hop']} "
                  f"hop_min_kg={verdict['hop_min_kg'] and round(verdict['hop_min_kg'], 1)} "
                  f"can_refine={verdict['can_refine']} "
                  f"stranded={verdict['stranded']}")
    print(f"=== the live window (y < {years}) ===")
    lost: dict[str, tuple[float, str]] = {}
    fails: collections.Counter = collections.Counter()
    events: collections.Counter = collections.Counter()
    while sim.years < years:
        sim.step(ticks=cr.STRIDE)
        for ev in sim.drain_events():
            events[ev.get("event", "?")] += 1
            if ev.get("event") == "SHIP_LOST":
                # the event's own key (ship_id; the N71-B instrument's
                # attribution -- the probe's old fallback printed '?')
                lost[str(ev.get("ship_id", ev.get("ship", "?")))] = (
                    round(sim.years, 1), str(ev.get("cause", "?")))
            if ev.get("event") in ("ACTION_FAILED", "BOT_ERROR"):
                fails[str(ev.get("reason", "?"))] += 1
    for sid, (yr, cause) in sorted(lost.items()):
        print(f"LOST {sid} at y={yr}: {cause}")
    if fails:
        print("fails:", dict(fails.most_common(8)))
    alive = sorted(sim.ships.keys())
    print(f"alive after window: {alive}")
    print(f"event census: {dict(sorted(events.items()))}")
    # the verdicts of the survivors
    for sid in alive:
        s = sim.ships[sid]
        verdict = (sim._orbit_strand_state(s) if hasattr(sim, "_orbit_strand_state")
                   else None)
        if verdict is not None:
            print(f"verdict {sid}: can_land={verdict['can_land']} "
                  f"landing_kg={verdict['landing_kg'] and round(verdict['landing_kg'], 1)} "
                  f"can_hop={verdict['can_hop']} "
                  f"hop_min_kg={verdict['hop_min_kg'] and round(verdict['hop_min_kg'], 1)} "
                  f"can_refine={verdict['can_refine']} "
                  f"stranded={verdict['stranded']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=4200)
    ap.add_argument("--years", type=float, default=12.0)
    args = ap.parse_args()
    return probe(args.seed, args.years)


if __name__ == "__main__":
    raise SystemExit(main())
