"""N60 (PREREG-H2-CAMPAIGN1 §9): the FIXED statistical toolkit for the
campaign -- written and committed BEFORE the campaign data exists.

scipy/lifelines are UNAVAILABLE in this environment (measured); every
method below is a numpy implementation of the textbook statistic, with
the exact-permutation path where N is small:

- mann_whitney_u(a, b): the exact U statistic + the exact permutation p
  (all C(n+m, n) splits at these sizes -- deterministic, no RNG);
- sign_test(pairs): the exact binomial sign test (two-sided);
- bootstrap_ci_median(x, seed): the 95% percentile CI of the median
  (10_000 resamples, the FIXED bootstrap seed from the prereg);
- cliffs_delta(a, b): the rank-biserial effect size from U;
- clopper_pearson(k, n): the exact binomial CI (the bisection over the
  Beta quantile -- closed form via the regularized incomplete beta,
  numpy); for the extinction proportions;
- hodges_lehmann? NOT used -- the prereg pins medians/quartiles only.

Determinism: no wall clock, no global RNG state (every draw from an
explicit Generator(seed)).
"""

from __future__ import annotations

import json
import math
import sys
from itertools import combinations
from pathlib import Path

import numpy as np

BOOTSTRAP_SEED = 20261258  # pinned by the prereg (§9)
BOOTSTRAP_N = 10_000


def mann_whitney_u(a, b) -> dict[str, float]:
    """The exact U test: U = #((x_i > y_j)) + 0.5*#(ties), with the EXACT
    permutation p-value over all label splits (feasible at n+m <= ~20 --
    the campaign's per-arm N). Deterministic: pure enumeration."""
    x = np.asarray(a, dtype=float)
    y = np.asarray(b, dtype=float)
    u = 0.0
    for xv in x:
        u += float(np.sum(xv > y)) + 0.5 * float(np.sum(xv == y))
    n, m = len(x), len(y)
    # the exact permutation distribution of U over all splits of the
    # pooled sample (choose(n+m, n) of them)
    pooled = np.concatenate([x, y])
    total = math.comb(n + m, n)
    if total > 2_000_000:  # the documented guard (not hit at N=6x6)
        raise RuntimeError("exact enumeration infeasible at this N")
    count_ge = 0
    for idx in combinations(range(n + m), n):
        xs = pooled[list(idx)]
        ys = np.delete(pooled, list(idx))
        u_split = 0.0
        for xv in xs:
            u_split += float(np.sum(xv > ys)) + 0.5 * float(np.sum(xv == ys))
        if u_split >= u:
            count_ge += 1
    return {"u": float(u), "n_x": n, "n_y": m,
            "p_one_sided_ge": count_ge / total,
            "p_two_sided_approx": min(1.0, 2.0 * count_ge / total)}


def sign_test(pairs) -> dict[str, float]:
    """The exact two-sided binomial sign test over paired differences
    (zeros dropped, the standard convention -- documented here)."""
    diffs = [b - a for a, b in pairs]
    diffs = [d for d in diffs if d != 0]
    n = len(diffs)
    plus = sum(1 for d in diffs if d > 0)
    if n == 0:
        return {"n": 0, "plus": 0, "p_two_sided": 1.0}
    # P(X >= plus) + P(X <= plus) clipped at 1 (the standard doubling)
    p_ge = sum(math.comb(n, k) for k in range(plus, n + 1)) / (2 ** n)
    p_le = sum(math.comb(n, k) for k in range(0, plus + 1)) / (2 ** n)
    return {"n": n, "plus": plus, "p_two_sided": min(1.0, p_ge + p_le)}


def bootstrap_ci_median(x, seed: int = BOOTSTRAP_SEED,
                        n_resamples: int = BOOTSTRAP_N) -> dict[str, float]:
    """The 95% percentile bootstrap CI of the median (the FIXED seed)."""
    arr = np.asarray(x, dtype=float)
    rng = np.random.default_rng(seed)
    meds = np.median(
        rng.choice(arr, size=(n_resamples, len(arr)), replace=True), axis=1
    )
    lo, hi = np.percentile(meds, [2.5, 97.5])
    return {"median": float(np.median(arr)), "lo95": float(lo),
            "hi95": float(hi), "n": len(arr)}


def cliffs_delta(a, b) -> float:
    """The rank-biserial effect size: delta = 2U/(n*m) - 1 (the Cliff's
    delta equals the probability-based dominance; signed, [-1, 1])."""
    x = np.asarray(a, dtype=float)
    y = np.asarray(b, dtype=float)
    u = 0.0
    for xv in x:
        u += float(np.sum(xv > y)) + 0.5 * float(np.sum(xv == y))
    return float(2.0 * u / (len(x) * len(y)) - 1.0)


def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Bin(n, p) -- the EXACT integer sum (math.comb);
    deterministic, no floating continued fractions."""
    return sum(math.comb(n, i) * p ** i * (1.0 - p) ** (n - i)
               for i in range(0, k + 1))


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> dict[str, float]:
    """The exact binomial CI (Clopper-Pearson) via bisection on the EXACT
    binomial sums (integer arithmetic, no incomplete-beta):
    lower solves P(X >= k | p) = alpha/2 (INCREASING in p),
    upper solves P(X <= k | p) = alpha/2 (DECREASING in p)."""
    p_hat = k / n if n else 0.0

    def _solve_increasing(target: float, f) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            if f(mid) < target:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def _solve_decreasing(target: float, f) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            if f(mid) > target:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    lo = (_solve_increasing(alpha / 2.0,
                            lambda p: 1.0 - _binom_cdf(k - 1, n, p))
          if k > 0 else 0.0)
    hi = (_solve_decreasing(alpha / 2.0,
                            lambda p: _binom_cdf(k, n, p))
          if k < n else 1.0)
    return {"k": k, "n": n, "p": p_hat, "lo95": lo, "hi95": hi}


def analyze_campaign(metrics_jsonl: str, primary: str = "births") -> dict:
    """The prereg's fixed analysis over the collected metrics.jsonl:
    per-arm medians/quartiles, every pairwise U test on the primary
    metric, the paired sign tests, the bootstrap CIs, the extinction
    proportions, the K(g) trajectories (descriptive)."""
    records = [json.loads(line) for line in
               Path(metrics_jsonl).read_text(encoding="utf-8").splitlines()
               if line.strip()]
    arms: dict[str, list[dict]] = {}
    for r in records:
        arms.setdefault(r["manifest"]["arm"], []).append(r)
    out: dict = {"n_runs": len(records), "arms": {}, "pairs": {},
                 "paired_sign": {}, "kg": {}}
    for arm, rs in sorted(arms.items()):
        births = [float(r["births"]) for r in rs]
        alive = [float(r["ships_alive"]) for r in rs]
        firsts = [float(r["first_birth_year"]) for r in rs
                  if r["first_birth_year"] is not None]
        extinct_n = sum(1 for r in rs if r["extinct_before_threshold"])
        kg: dict[int, list[dict]] = {}
        for r in rs:
            for row in r["vkl"]["kg_table"]:
                kg.setdefault(row["gen"], []).append(row)
        out["arms"][arm] = {
            "n": len(rs),
            "births": bootstrap_ci_median(births),
            "births_quartiles": {
                "q25": float(np.percentile(births, 25)),
                "median": float(np.percentile(births, 50)),
                "q75": float(np.percentile(births, 75)),
            },
            "alive": bootstrap_ci_median(alive),
            "first_birth_year": (bootstrap_ci_median(firsts)
                                 if firsts else None),
            "extinction": clopper_pearson(extinct_n, len(rs)),
            "stars_visited_median": float(np.median(
                [r["evolution"]["stars_visited"] for r in rs])),
            "deaths_total": sum(r["deaths"] for r in rs),
            "bot_errors_total": sum(r["bot_errors"] for r in rs),
            "consultations_total": sum(
                c for r in rs
                for cs in r["vkl"]["consultations"].values()
                for c in cs.values()),
            "kg_by_gen": {
                g: {k: float(np.mean([x[k] for x in rows]))
                    for k in ("verified", "refuted", "observed", "unverified")}
                for g, rows in sorted(kg.items())
            },
        }
    arm_names = sorted(arms)
    for i, a in enumerate(arm_names):
        for b in arm_names[i + 1:]:
            xa = [float(r[primary]) for r in arms[a]]
            xb = [float(r[primary]) for r in arms[b]]
            mw = mann_whitney_u(xa, xb)
            mw["cliffs_delta"] = cliffs_delta(xa, xb)
            out["pairs"][f"{a}_vs_{b}"] = mw
            by_seed_b = {r["manifest"]["seed"]: r for r in arms[b]}
            pairs = [(float(r[primary]), float(by_seed_b[r["manifest"]["seed"]][primary]))
                     for r in arms[a]
                     if r["manifest"]["seed"] in by_seed_b]
            if pairs:
                out["paired_sign"][f"{a}_vs_{b}"] = sign_test(pairs)
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    res = analyze_campaign(sys.argv[1])
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
