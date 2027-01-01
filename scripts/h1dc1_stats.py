"""N73 (h1dc1): the FIXED statistical analysis of the H1-DESIGNED
CAMPAIGN -- the prereg SS9 methods applied to the fleet-class axis.

The prereg groups by FLEET (SS4: designed vs the full-strength uniform
control, paired seeds 4300-4305); campaign_stats.analyze_campaign groups
by manifest.arm (the policy), so this script applies THE SAME prereg-fixed
toolkit functions (campaign_stats.py, committed BEFORE the data) to the
fleet grouping -- no method is re-implemented or invented here:

- survived_500 per run (the SS8 primary binary, the n71 fit clauses):
  ships_alive >= 3 AND deaths == 0 AND death_causes['stranded_in_orbit']==0;
- per-fleet medians/quartiles + bootstrap 95% CIs (seed 20261258) for the
  continuous secondaries (births, landings, bot_errors, isru_refined,
  stars_visited);
- Clopper-Pearson on the survived_500 proportions;
- exact Mann-Whitney U + Cliff's delta for every designed-vs-uniform
  secondary; the paired sign test on the per-seed pairs (same seeds both
  arms);
- the SS10 threshold verdict computed MECHANICALLY from the numbers
  (confirm-direction / refute / inconclusive + the honest birth arm).

Usage:
    python scripts/h1dc1_stats.py runs/h1dc1/designed/metrics.jsonl \
        runs/h1dc1/uniform/metrics.jsonl
Prints JSON and writes runs/h1dc1/stats.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from campaign_stats import (
    bootstrap_ci_median,
    cliffs_delta,
    clopper_pearson,
    mann_whitney_u,
    sign_test,
)


def survived_500(r: dict) -> int:
    alive = int(r["ships_alive"])
    deaths = int(r["deaths"])
    stranded = int(r.get("death_causes", {}).get("stranded_in_orbit", 0))
    return int(alive >= 3 and deaths == 0 and stranded == 0)


SECONDARIES = ("births", "landings", "bot_errors")


def sec_values(rs: list[dict], key: str) -> list[float]:
    return [sec_one(r, key) for r in rs]


def sec_one(r: dict, key: str) -> float:
    if key in ("births", "landings", "bot_errors"):
        return float(r[key])
    if key == "isru_refined":
        return float(r["production"]["isru_refined"])
    if key == "stars_visited":
        return float(r["evolution"]["stars_visited"])
    raise KeyError(key)


def fleet_block(rs: list[dict]) -> dict:
    surv = [survived_500(r) for r in rs]
    out: dict = {
        "n": len(rs),
        "seeds": sorted(r["manifest"]["seed"] for r in rs),
        "survived_500": {
            "k": int(sum(surv)),
            "n": len(surv),
            "runs": {str(r["manifest"]["seed"]): survived_500(r) for r in rs},
            "ci": clopper_pearson(int(sum(surv)), len(surv)),
        },
        "deaths_total": sum(int(r["deaths"]) for r in rs),
        "death_causes_total": {
            c: sum(int(r.get("death_causes", {}).get(c, 0)) for r in rs)
            for r in rs for c in r.get("death_causes", {})
        },
        "extinct_runs": sum(1 for r in rs if r["extinct_before_threshold"]),
        "births": {
            "total": sum(int(r["births"]) for r in rs),
            "per_seed": {str(r["manifest"]["seed"]): int(r["births"]) for r in rs},
            "first_birth_year": [r["first_birth_year"] for r in rs
                                 if r["first_birth_year"] is not None],
        },
        "bot_errors_total": sum(int(r["bot_errors"]) for r in rs),
        "landings_total": sum(int(r["landings"]) for r in rs),
        "production": {
            k: sum(int(r["production"][k]) for r in rs)
            for k in rs[0]["production"]
        },
    }
    for key in ("landings", "bot_errors", "isru_refined", "stars_visited"):
        vals = sec_values(rs, key)
        out[key] = {
            "median_ci": bootstrap_ci_median(vals),
            "quartiles": {
                "q25": _pct(vals, 25), "median": _pct(vals, 50),
                "q75": _pct(vals, 75),
            },
        }
    return out


def _pct(vals: list[float], q: float) -> float:
    import numpy as np
    return float(np.percentile(vals, q))


def verdict(des: list[dict]) -> dict:
    """The SS10 thresholds applied mechanically to the designed arm."""
    surv = [survived_500(r) for r in des]
    stranded_all = [int(r.get("death_causes", {}).get("stranded_in_orbit", 0))
                    for r in des]
    landings = [int(r["landings"]) for r in des]
    births = [int(r["births"]) for r in des]
    dead_fleets = sum(1 for s in surv if s == 0)
    strand_cluster = (max(stranded_all) >= 2
                      or sum(1 for s in stranded_all if s >= 1) >= 2)
    confirm = (sum(surv) >= 4 and sum(stranded_all) == 0
               and all(x >= 1 for x in landings))
    refute = dead_fleets >= 2 or strand_cluster
    if confirm and not refute:
        v = "confirm_direction"
    elif refute and not confirm:
        v = "refute"
    elif confirm and refute:
        v = "contradictory_thresholds_impossible"
    else:
        v = "inconclusive"
    births_arm = ("births_observed" if sum(births) >= 1 else
                  "horizon_beyond_500y_open_measurement")
    return {
        "survived_n": int(sum(surv)), "n": len(surv),
        "dead_fleet_runs": int(dead_fleets),
        "stranded_per_run": stranded_all,
        "landings_per_run": landings,
        "verdict": v,
        "birth_arm": births_arm,
        "criteria": {
            "confirm": ">=4/6 survived AND zero stranded_in_orbit AND >=1 landing per run",
            "refute": ">=2/6 dead fleets OR strand cluster",
        },
    }


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    paths = {"designed": sys.argv[1], "uniform": sys.argv[2]}
    fleets: dict[str, list[dict]] = {}
    for fleet, p in paths.items():
        fleets[fleet] = [json.loads(line) for line in
                         Path(p).read_text(encoding="utf-8").splitlines()
                         if line.strip()]
    out: dict = {
        "n_runs": sum(len(rs) for rs in fleets.values()),
        "fleets": {f: fleet_block(rs) for f, rs in fleets.items()},
        "verdict_designed": verdict(fleets["designed"]),
    }
    d, u = fleets["designed"], fleets["uniform"]
    pairs_tests: dict = {}
    by_seed_u = {r["manifest"]["seed"]: r for r in u}
    for key in (*SECONDARIES, "isru_refined", "stars_visited"):
        xa, xb = sec_values(d, key), sec_values(u, key)
        mw = mann_whitney_u(xa, xb)
        mw["cliffs_delta"] = cliffs_delta(xa, xb)
        pairs = [(sec_one(r, key),
                  sec_one(by_seed_u[r["manifest"]["seed"]], key))
                 for r in d if r["manifest"]["seed"] in by_seed_u]
        if pairs:
            mw["paired_sign"] = sign_test(pairs)
        pairs_tests[key] = mw
    out["tests_designed_vs_uniform"] = pairs_tests
    # the paired sign test on the PRIMARY binary (survived_500), same seeds
    surv_pairs = [(float(survived_500(r)),
                   float(survived_500(by_seed_u[r["manifest"]["seed"]])))
                  for r in d if r["manifest"]["seed"] in by_seed_u]
    out["paired_sign_survived_500"] = sign_test(surv_pairs)
    dest = Path("runs/h1dc1/stats.json")
    dest.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
