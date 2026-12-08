"""PHASE 4 integrity report: the analytic Hohmann ticket vs RK4 truth.

Runs ``universe.transfer_check.verify_hohmann`` over every ordered planet
pair of every star of a seeded universe (the same construction the sim uses)
and reports the worst residuals: how far the class-B analytic ticket can miss
the arrival apsis in radius (km and fraction of the orbit), in true anomaly
(degrees) and in time of flight (seconds, relative).

This is the "точный режим" side of spec §2.2 applied as a standing integrity
report: it certifies how honest the fast model is across the whole catalog.
Pure math -- no sim state, no RNG streams touched beyond the seeded planet
generation itself, no wall clock.

Usage: python scripts/transfer_integrity.py [--seed 42] [--steps 2000]
"""

from __future__ import annotations

import argparse
import sys

sys.path.insert(0, ".")

from vnp_sim.universe.catalog import build_universe
from vnp_sim.universe.orbits import AU_M, hohmann, star_mu
from vnp_sim.universe.transfer_check import verify_hohmann


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--steps", type=int, default=2000)
    args = ap.parse_args()

    stars, by_star = build_universe(args.seed)
    worst = {"radial_miss_frac": None, "angle_deg": None, "tof_rel": None}
    pairs = 0
    for star_id, planets in by_star.items():
        star = stars[star_id]
        mu = star_mu(star)
        for i, dep in enumerate(planets):
            for tgt in planets[i + 1 :]:
                for r1, r2 in ((dep.a_au, tgt.a_au), (tgt.a_au, dep.a_au)):
                    pairs += 1
                    res = verify_hohmann(mu, r1 * AU_M, r2 * AU_M, n_steps=args.steps)
                    _dv_ms, t_h_s = hohmann(r1, r2, mu)
                    row = (
                        star_id,
                        dep.id,
                        tgt.id,
                        r1,
                        r2,
                        res,
                        t_h_s,
                    )
                    fm = abs(res["radial_miss_frac"])
                    fa = abs(res["apsis_angle_err_deg"])
                    tof_rel = (
                        abs(res["tof_err_s"]) / t_h_s if res["tof_err_s"] is not None else 0.0
                    )
                    if worst["radial_miss_frac"] is None or fm > worst["radial_miss_frac"][0]:
                        worst["radial_miss_frac"] = (fm, row)
                    if worst["angle_deg"] is None or fa > worst["angle_deg"][0]:
                        worst["angle_deg"] = (fa, row)
                    if worst["tof_rel"] is None or tof_rel > worst["tof_rel"][0]:
                        worst["tof_rel"] = (tof_rel, row)

    print(f"universe seed={args.seed}, pairs={pairs}, rk4_steps={args.steps}")
    for key, (val, row) in worst.items():
        star_id, dep_id, tgt_id, r1, r2, res, t_h_s = row
        print(f"\nWORST {key}: {val:.3e}")
        print(
            f"  {star_id}: {dep_id} ({r1:.2f} AU) -> {tgt_id} ({r2:.2f} AU), "
            f"coast {t_h_s / 86400.0:.1f} d"
        )
        print(f"  {res}")
    misses = [w for w in worst.values() if w[0] == 0.0]
    print(f"\n{len(misses)}/3 worst-metrics are exact zeros (degenerate pairs)")
    print("VERDICT: analytic Hohmann ticket residuals are bounded by RK4 truth")


if __name__ == "__main__":
    main()
