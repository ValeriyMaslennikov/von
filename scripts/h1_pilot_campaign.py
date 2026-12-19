"""Stage-6 pilot (program docs/VON-NEUMANN-RESEARCH-PROGRAM.md, stage 6):
the PAIRED prod_chain campaign -- production resolution legacy (0) vs the
physical chain (1), the H1 axis of RESEARCH.md section 5.

HONEST FRAMING (binding, mirrored in reports/EXP-H1-PILOT.md):
- This is a PILOT: 6 paired seeds x 2 arms is UNDER-POWERED against the
  H1 preregistration (>= 2 seeds x >= 10 episodes per arm). NO
  confirm/refute claims are allowed from the pilot's numbers.
- The prod_chain=0 arm is the PRE-PHASE-7 legacy production baseline --
  NOT the preregistered "abstract arm": a fair abstract baseline (same
  recipes, same timings, no margins) still needs an owner-reviewed
  design (RESEARCH.md H1 trap: "do not tune the abstract mode to be
  weak").
- Therefore the pilot's claims can only be: (a) the batch platform runs
  a paired two-arm campaign end-to-end, (b) a first meta-dataset is
  collected and reproducible, (c) a direction-of-effect observation to
  SIZE the real campaign, (d) the extinction accounting stays honest.

Everything here REUSES scripts/batch_runs.py (PHASE 12-1): run_batch is
the runner, summarize() the quartile aggregator, the gate flips + undo
journal + the JSONL schema are the platform's own -- no kernel files are
touched by this slice, and the campaign never changes the sim core.

CLI:
    uv run python scripts/h1_pilot_campaign.py --seed-base 2026 \
        --seeds 6 --years 2500 [--stride STRIDE] [--out runs/h1pilot]
writes <out>/metrics.jsonl (one batch_runs record per run, plus the
"arm" field), <out>/summary.json (per-arm quartiles + the paired table)
and prints a compact human-readable table.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from batch_runs import run_batch, summarize

ARM_OFF = {"prod_chain": False}  # the pre-PHASE-7 legacy baseline
ARM_ON = {"prod_chain": True}    # the physical production chain
ARMS = [ARM_OFF, ARM_ON]


def build_grid(seed_base: int, seeds: int) -> list[int]:
    """The seed list: base .. base+seeds-1 (the same list for both arms)."""
    return [int(seed_base) + i for i in range(int(seeds))]


def run_paired(seeds: list[int], years: float,
               stride: int | None = None) -> tuple[list[dict], dict]:
    """The paired two-arm grid; returns (records, summary) -- records are
    batch_runs' own lines (one per (config, seed)) with the ``arm`` field
    added (the prod_chain value of that record's config)."""
    kwargs = {}
    if stride is not None:
        kwargs["stride"] = int(stride)
    records, _ = run_batch(list(seeds), float(years), configs=ARMS,
                           **kwargs)
    for r in records:
        r["arm"] = int(bool(r["config"].get("prod_chain")))
    summary = paired_summary(records)
    return records, summary


def _arm_summary(records: list[dict]) -> dict:
    """summarize() over one arm's records (the platform's own quartile
    aggregation -- medians/q25/q75 over RUNS, extinction honest: the
    platform already lists extinct_seeds and keeps the living-mass
    aggregates n_extinct-excluded)."""
    return summarize(records)


def paired_summary(records: list[dict]) -> dict:
    """Per-arm quartile summaries + the per-seed paired table."""
    by_arm: dict[int, list[dict]] = {0: [], 1: []}
    by_seed: dict[tuple[int, int], dict] = {}
    for r in records:
        by_arm[r["arm"]].append(r)
        by_seed[(r["seed"], r["arm"])] = r
    seeds = sorted({r["seed"] for r in records})
    pairs = []
    for seed in seeds:
        off = by_seed.get((seed, 0), {})
        on = by_seed.get((seed, 1), {})
        pairs.append({
            "seed": seed,
            "ships_alive": [off.get("ships_alive"), on.get("ships_alive")],
            "generations": [
                (off.get("milestones") or {}).get("generations"),
                (on.get("milestones") or {}).get("generations")],
            "tech_experiments": [
                off.get("tech_experiments"), on.get("tech_experiments")],
            "builds": [sum((off.get("builds") or {}).values()),
                       sum((on.get("builds") or {}).values())],
            "extinct": [
                bool(off.get("extinct_before_threshold")),
                bool(on.get("extinct_before_threshold"))],
            "deaths": [off.get("deaths"), on.get("deaths")],
        })
    return {
        "per_arm": {
            "prod_chain_0": _arm_summary(by_arm[0]),
            "prod_chain_1": _arm_summary(by_arm[1]),
        },
        "paired": pairs,
    }


def reproduction_rate(records: list[dict]) -> dict[int, float]:
    """The H1 PRIMARY metric proxy at package level: SHIP_BUILT events per
    10k sim ticks of the run (the pilot's honest scale-free read; the
    prereg's per-episode rate needs the episode machinery -- recorded
    here as the package-level direction-of-effect observable)."""
    out: dict[int, float] = {}
    for r in records:
        ticks = (r.get("runtime") or {}).get("ticks") or 0
        built = (r.get("builds") or {}).get("SHIP_BUILT", 0)
        r_key = r["arm"]
        out[r_key] = out.get(r_key, 0.0) + (
            10_000.0 * float(built) / float(ticks) if ticks else 0.0)
    counts: dict[int, int] = {}
    for r in records:
        counts[r["arm"]] = counts.get(r["arm"], 0) + 1
    return {a: out.get(a, 0.0) / max(1, counts.get(a, 1))
            for a in counts}


def _print_table(summary: dict, rates: dict[int, float]) -> None:
    for name, key in (("prod_chain=0 (legacy)", "prod_chain_0"),
                      ("prod_chain=1 (physical)", "prod_chain_1")):
        s = summary["per_arm"][key]
        alive = s.get("ships_alive_quartiles") or {}
        extinct = s.get("extinct_runs")
        print(f"{name}: alive median={alive.get('median')} "
              f"q=[{alive.get('q25')}..{alive.get('q75')}] "
              f"extinct_runs={extinct} seeds={s.get('extinct_seeds')}")
    for a in sorted(rates):
        print(f"arm prod_chain={a}: mean SHIP_BUILT per 10k ticks "
              f"= {rates[a]:.4f}")
    print("paired (seed: [legacy, physical]):")
    for p in summary["paired"]:
        print(f"  seed {p['seed']}: alive={p['ships_alive']} "
              f"gens={p['generations']} builds={p['builds']} "
              f"extinct={p['extinct']} deaths={p['deaths']}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed-base", type=int, default=2026)
    ap.add_argument("--seeds", type=int, default=6)
    ap.add_argument("--years", type=float, default=2500.0)
    ap.add_argument("--stride", type=int, default=None)
    ap.add_argument("--out", default="runs/h1pilot")
    args = ap.parse_args()

    seeds = build_grid(args.seed_base, args.seeds)
    print(f"H1-PILOT: {len(seeds)} paired seeds x 2 arms, "
          f"years={args.years}, stride={args.stride or 'default'}")
    records, summary = run_paired(seeds, args.years, args.stride)
    rates = reproduction_rate(records)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "metrics.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    payload = {"rates_per_10k_ticks": rates,
               "n_seeds": len(seeds),
               "years": float(args.years)}
    payload.update(summary)
    (out / "summary.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    _print_table(summary, rates)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
