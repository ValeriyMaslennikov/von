"""N72-A (PLAN.md decision-table row 22 + the night-71 journal's
continuation point): the designed-class BIRTH-HORIZON instrument -- the
registered next measurement after night 71 closed the viability gate
(``fit_for_campaign=True`` at 50 y and the full 300-y N60 window, births=0
honestly registered). The mission: measure the first-birth horizon of the
designed class over long windows and a seed sweep, and -- the part the
night-71 census could not say -- the RESOURCE TRAJECTORY: which of the
birth gates (the bot's own arithmetic) actually blocks, how far each
resource is from each gate, and whether the deficits approach closing at
all. The instrument measures and records; it NEVER rescues. births=0 with
a policy wall is a registered scientific finding, not a failure.

The birth gates, in the bot's own mirror code (vnp_sim/units/my_bot.py):
``can_build`` = hold >= the child design's dry x 1.25 (``_child_build_cost``);
``_endowment_ok`` = 0.4 x parent fuel >= the child's landing need AND the
parent keeps 1.5 x its own post-build landing ticket (``_build_fuel_need``
is the same algebra solved for the minimal parent tank F); the child
design's staged dv >= DESIGN_MISSION_DV_KMS (20 km/s) both in the bot's V6
mirror and in the environment's own validator (refusals arrive as
``design_invalid`` ACTION_FAILED reasons).

Sampling discipline (the purity contract, pinned by the battery):
- The census loop is the n71 diagnostic's own shape verbatim
  (``campaign_runs._set_gates``/``_restore_gates``, the
  ``WARP_MAX_DECIDE_ROUNDS`` isolation, ``spawn_fleet``, the stride loop,
  ``cr._BUILD_EVENTS`` counters, ``first_birth_year``).
- At each k x ``--sample-every`` sim-year boundary the instrument reads
  every warm (ORBITING/LANDED) ship: the live masses, the planet depot
  (the LANDED planet's own ``stored_kg`` book -- a pure dict read, never
  ``get_surface`` so no surface is ever constructed by the instrument),
  and the bot's OWN gate arithmetic -- the clone design (the parent's own
  ``genome0`` verbatim; registered honestly as the same-mass-class proxy:
  the true child design varies around the parent by mutation) passed
  EXPLICITLY to ``_child_build_cost``/``_build_fuel_need``/``_endowment_ok``
  so no RNG is drawn and no design is mutated (calling them with
  ``design=None`` would draw the EVO-V1 mutation and perturb the window).
- ``_bot_observation`` clears ``ship.last_result`` (the one-shot feedback
  contract) -- the instrument saves and restores it around every call, and
  the NON-PERTURBATION pin (sampling on vs off over the same seed/window
  = byte-identical census counters) is the empirical proof the reads are
  pure.

The verdict block is a PURE function over the record (unit-tested on
synthetic records): per run -- births, first_birth_year, the best resource
approach as shares (hold/cost, fuel/f_need) with the years of closest
approach, and the honest wall classification when births=0:
``hold_wall`` / ``fuel_wall`` / ``both_walls`` (a resource never came
within 50% of its gate), ``design_wall`` (design_invalid refusals with the
resources closed), ``unclosed_window`` (resources DID close but the birth
did not happen inside the window -- the horizon plausibly lies beyond),
``births_in_window``. A mirror honestly returning an unbounded fuel need
(``None``/inf -- the design-branch contract: an unknown world refuses,
never estimates) records ``fuel_need_unavailable`` and never fabricates a
number.

Determinism (I-3/I-5): explicit seeds, no wall clock in the record,
``sort_keys`` JSON -- the same seed yields byte-identical output. The
per-seed JSONs are written INCREMENTALLY (an interrupted sweep keeps its
completed seeds; ``--merge-only`` rebuilds the merged document from what
is on disk).

CLI (the sweep interface):
    .venv/bin/python scripts/n72_birth_horizon.py --fleet designed \\
        --seeds 1 --seed-base 4200 --years 300 --sample-every 5 \\
        --out runs/n72_birth_horizon
writes <out>/horizon_<seed>.json per seed and <out>/horizon.json (the
merged manifest + runs + the fleet-level verdict).
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import campaign_runs as cr
from batch_runs import _DECIDE_ROUNDS

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class

# The canonical diagnostic configuration (the campaign's own "all"
# inheritance arm -- the standard arm of scripts/campaign_runs.py main);
# a measurement instrument runs ONE fixed, recorded configuration.
CONFIG: dict[str, Any] = {
    "ai_runtime": True,
    "vkl": True,
    "inherit_policy": "all",
    "prod_chain": True,
}

_WARM = ("ORBITING", "LANDED")

# The wall-classification vocabulary (the honest outcome space when
# births=0; every class is a measurement statement, never a judgement).
WALLS = (
    "births_in_window",
    "hold_wall",
    "fuel_wall",
    "both_walls",
    "design_wall",
    "unclosed_window",
)

# The closing threshold: a resource "approaches closing" its gate when it
# reaches >= this share of the gate's own requirement at some sample. 0.5
# = halfway; registered as the classification threshold, nothing more.
_CLOSING_SHARE = 0.5


def _r1(value: float | None) -> float | None:
    """One-decimal rounding for the record (None/inf stay None: JSON-safe)."""
    if value is None:
        return None
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return round(value, 1)


def clone_design(bot: Any) -> dict[str, Any] | None:
    """The parent's own genome0 VERBATIM as the design dict -- the
    same-mass-class proxy the gate mirrors accept (an explicit design:
    the mutation RNG is never drawn). The true child design varies around
    the parent by the EVO-V1 mutation; the clone prices the parent's own
    class, which is the honest floor of the gate's requirement."""
    g = getattr(bot, "genome0", None)
    if not isinstance(g, dict) or not g:
        return None
    clone = dict(g)
    if "engine" not in clone:
        engine = getattr(bot, "engine_name", None) or ""
        if engine:
            clone["engine"] = str(engine)
    if not clone.get("dry_kg"):
        dry = getattr(bot, "dry", None)
        if dry:
            clone["dry_kg"] = float(dry)
    return clone


def _sample_ship(sim: Any, ship: Any) -> dict[str, Any] | None:
    """One per-ship sample row: the live masses + the planet depot + the
    bot's OWN gate arithmetic on the clone design. Purity: the observation
    builder's one-shot feedback clear is undone (saved/restored) around
    the call; the mirrors get an EXPLICIT design (no RNG); the depot is
    the observation's own read. The battery's non-perturbation pin is the
    empirical proof."""
    if ship.state not in _WARM or ship.bot is None:
        return None
    bot = ship.bot
    saved_feedback = ship.last_result
    try:
        obs = sim._bot_observation(ship)
    finally:
        ship.last_result = saved_feedback
    # the bot's own adapter: the mirrors consume the NORMALIZED
    # observation (planet/hold/fuel keys), never the raw sim block --
    # exactly the format the bot itself decides on every poll.
    o = bot._norm(obs)
    clone = clone_design(bot)
    cost_kg: float | None = None
    f_need_kg: float | None = None
    endow_ok: bool | None = None
    if clone is not None:
        try:
            cost_kg = _r1(bot._child_build_cost(o, design=clone))
        except Exception:
            cost_kg = None
        try:
            f_need_kg = _r1(bot._build_fuel_need(o, design=clone))
        except Exception:
            f_need_kg = None
        try:
            endow_ok = bool(bot._endowment_ok(o, design=clone))
        except Exception:
            endow_ok = None
    # the depot exactly as the LANDED bot itself sees it (the observation's
    # own depot block; a bare read, no surface construction)
    depot_kg = _r1(obs.get("ship", {}).get("depot_kg"))
    hold_kg = _r1(ship.hold_kg)
    fuel_kg = _r1(ship.fuel_kg)
    row: dict[str, Any] = {
        "year": round(float(sim.years), 2),
        "id": str(ship.id),
        "state": str(ship.state),
        "hold_kg": hold_kg,
        "hold_cap_kg": _r1(ship.hold_cap_kg),
        "fuel_kg": fuel_kg,
        "fuel_cap_kg": _r1(ship.fuel_cap_kg),
        "depot_kg": depot_kg,
        "cost_kg": cost_kg,
        "f_need_kg": f_need_kg,
        "endow_ok": endow_ok,
        "channel": "clone_genome0",
    }
    if cost_kg is not None and cost_kg > 0.0 and hold_kg is not None:
        row["hold_share_of_cost"] = round(
            max(0.0, hold_kg / cost_kg), 4)
    if f_need_kg is not None and f_need_kg > 0.0 and fuel_kg is not None:
        row["fuel_share_of_need"] = round(
            max(0.0, fuel_kg / f_need_kg), 4)
    return row


def classify_horizon(samples: list[dict[str, Any]],
                     census: dict[str, Any]) -> dict[str, Any]:
    """The verdict block -- a PURE function over the per-run record (the
    battery unit-tests it on synthetic records). Every wall class is a
    measurement statement about which gate blocked; the 50% closing share
    is the registered threshold of "approaching closed"."""
    births = int(census.get("births", 0) or 0)
    block: dict[str, Any] = {
        "births": births,
        "first_birth_year": census.get("first_birth_year"),
        "samples_n": len(samples),
    }
    if births > 0:
        block["wall"] = "births_in_window"
        return block
    hold_best: tuple[float, float, str] | None = None  # (share, year, id)
    fuel_best: tuple[float, float, str] | None = None
    cost_seen = False
    fuel_need_seen = False
    fuel_need_unavailable = False
    for row in samples:
        share = row.get("hold_share_of_cost")
        if share is not None:
            cost_seen = True
            key = (float(share), float(row["year"]), str(row["id"]))
            if hold_best is None or key > hold_best:
                hold_best = key
        share = row.get("fuel_share_of_need")
        if share is not None:
            fuel_need_seen = True
            key = (float(share), float(row["year"]), str(row["id"]))
            if fuel_best is None or key > fuel_best:
                fuel_best = key
        elif row.get("f_need_kg") is None and row.get("cost_kg") is not None:
            fuel_need_unavailable = True
    if hold_best is not None:
        block["hold_best_share"] = round(hold_best[0], 4)
        block["hold_best_year"] = hold_best[1]
        block["hold_best_ship"] = hold_best[2]
    else:
        block["hold_best_share"] = None
    if fuel_best is not None:
        block["fuel_best_share"] = round(fuel_best[0], 4)
        block["fuel_best_year"] = fuel_best[1]
        block["fuel_best_ship"] = fuel_best[2]
    else:
        block["fuel_best_share"] = None
    block["fuel_need_unavailable"] = bool(
        fuel_need_unavailable and not fuel_need_seen)
    hold_closed = bool(hold_best and hold_best[0] >= _CLOSING_SHARE)
    fuel_closed = bool(fuel_best and fuel_best[0] >= _CLOSING_SHARE)
    block["hold_closed_50pct"] = hold_closed
    block["fuel_closed_50pct"] = fuel_closed
    fails = census.get("fails") or {}
    design_invalid = any(
        "design_invalid" in str(k) for k in fails) or bool(
        census.get("design_invalid_refusals"))
    if hold_closed and fuel_closed:
        wall = ("design_wall" if design_invalid else "unclosed_window")
    elif hold_closed and not fuel_closed:
        wall = "fuel_wall"
    elif fuel_closed and not hold_closed:
        wall = "hold_wall"
    else:
        wall = "both_walls"
    block["wall"] = wall
    block["design_invalid_refusals"] = design_invalid
    block["cost_measured"] = cost_seen
    block["fuel_need_measured"] = fuel_need_seen
    return block


def _fleet_verdict(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """The fleet-level aggregate over the per-seed records: any births, the
    per-seed wall classes, the best resource approaches across seeds, and
    the honest horizon statement (never a judgement -- a measurement)."""
    walls = [r["verdict"]["wall"] for r in runs]
    births_total = sum(int(r["census"].get("births", 0) or 0) for r in runs)
    hold_best = max(
        (r["verdict"].get("hold_best_share") or 0.0) for r in runs) if runs else 0.0
    fuel_best = max(
        (r["verdict"].get("fuel_best_share") or 0.0) for r in runs) if runs else 0.0
    return {
        "seeds_n": len(runs),
        "births_total": births_total,
        "walls": walls,
        "hold_best_share_overall": round(hold_best, 4),
        "fuel_best_share_overall": round(fuel_best, 4),
        "horizon_statement": (
            "births observed" if births_total > 0 else
            "no births in any swept window; the wall classes above are the "
            "measured blocking attribution (a policy wall is a registered "
            "scientific finding, never a failure)"),
    }


def diagnose_seed(seed: int, years: float, fleet: str,
                   stride: int = cr.STRIDE,
                   sample_every: float = 5.0,
                   samples_on: bool = True,
                   config: dict[str, Any] | None = None) -> dict[str, Any]:
    """One instrumented run per seed: the n71 diagnostic's own loop shape
    (spawn, gates, stride, census, first_birth_year) extended with the
    per-boundary resource/gate sampling and the verdict block."""
    config = dict(CONFIG if config is None else config)
    undo = cr._set_gates(config)
    saved_rounds = simmod.WARP_MAX_DECIDE_ROUNDS
    simmod.WARP_MAX_DECIDE_ROUNDS = _DECIDE_ROUNDS
    try:
        Bot = load_bot_class()
        sim = simmod.SimState.create(seed=int(seed))
        cr.spawn_fleet(sim, Bot, fleet)
        counters: collections.Counter = collections.Counter()
        death_causes: collections.Counter[str] = collections.Counter()
        fails: collections.Counter[str] = collections.Counter()
        builds: collections.Counter[str] = collections.Counter()
        lost: dict[str, dict[str, Any]] = {}
        first_birth_year: float | None = None
        strides = 0
        ticks = 0
        samples: list[dict[str, Any]] = []
        next_sample = float(sample_every) if sample_every and sample_every > 0 else None
        terminated = "year_cap"
        while sim.years < years:
            sim.step(ticks=stride)
            strides += 1
            ticks += stride
            for ev in sim.drain_events():
                kind = ev.get("event")
                if kind == "BOT_ERROR":
                    counters["bot_errors"] += 1
                elif kind == "SHIP_DEPARTED":
                    counters["departures"] += 1
                elif kind == "SHIP_ARRIVED":
                    counters["arrivals"] += 1
                    if ev.get("interstellar"):
                        counters["inter_arrivals"] += 1
                elif kind == "SHIP_LANDED":
                    counters["landings"] += 1
                elif kind == "SHIP_LOST":
                    counters["deaths"] += 1
                    cause = str(ev.get("cause", "?"))
                    death_causes[cause] += 1
                    sid = str(ev.get("ship_id") or ev.get("ship")
                              or ev.get("id") or "?")
                    lost[sid] = {"year": round(float(sim.years), 1),
                                 "cause": cause}
                elif kind == "SHIP_STRANDED":
                    counters["stranded_episodes"] += 1
                elif kind == "ENGINE_REFIT":
                    counters["refits"] += 1
                elif kind == "ACTION_FAILED":
                    fails[str(ev.get("reason", "?"))] += 1
                elif kind == "UNIT_DEATH":
                    death_causes["unit:" + str(ev.get("cause", "?"))] += 1
                elif kind == "SHIP_BUILT":
                    builds["SHIP_BUILT"] += 1
                    if first_birth_year is None:
                        first_birth_year = round(float(sim.years), 1)
                elif kind in cr._BUILD_EVENTS:
                    builds[kind] += 1
            if (samples_on and next_sample is not None
                    and sim.years >= next_sample):
                for ship in sorted(sim.ships.values(), key=lambda s: s.id):
                    row = _sample_ship(sim, ship)
                    if row is not None:
                        samples.append(row)
                while next_sample is not None and next_sample <= sim.years:
                    next_sample += float(sample_every)
        alive = list(sim.ships.values())
        extinct = len(alive) == 0
        if extinct:
            terminated = "extinct"
        survivors = [{"id": s.id, "state": s.state}
                     for s in sorted(alive, key=lambda s: s.id)]
        census = {
            "years_done": round(float(sim.years), 2),
            "ships_alive": len(alive),
            "extinct": extinct,
            "deaths": int(counters.get("deaths", 0)),
            "death_causes": dict(sorted(death_causes.items())),
            "landings": int(counters.get("landings", 0)),
            "departures": int(counters.get("departures", 0)),
            "arrivals": int(counters.get("arrivals", 0)),
            "inter_arrivals": int(counters.get("inter_arrivals", 0)),
            "refits": int(counters.get("refits", 0)),
            "bot_errors": int(counters.get("bot_errors", 0)),
            "stranded_episodes": int(counters.get("stranded_episodes", 0)),
            "births": int(builds.get("SHIP_BUILT", 0)),
            "first_birth_year": first_birth_year,
            "builds": dict(sorted(builds.items())),
            "fails": dict(sorted(fails.items())),
            "lost": {sid: lost[sid] for sid in sorted(lost)},
            "survivors": survivors,
            "runtime": {"strides": strides, "ticks": ticks},
        }
        return {
            "manifest": {
                "seed": int(seed),
                "fleet": fleet,
                "config": dict(sorted((str(k), str(v))
                                      for k, v in config.items())),
                "years_target": float(years),
                "stride": int(stride),
                "sample_every": float(sample_every) if sample_every else 0.0,
                "samples_on": bool(samples_on),
                "universe": "legacy"
                if os.environ.get("VON_SOLAR_LEGACY") == "1" else "real",
                "protocol": 1,
                "terminated": terminated,
            },
            "census": census,
            "samples": samples,
            "verdict": classify_horizon(samples, census),
        }
    finally:
        simmod.WARP_MAX_DECIDE_ROUNDS = saved_rounds
        cr._restore_gates(undo)


def merge_document(fleet: str, years: float, sample_every: float,
                   stride: int, out: Path) -> dict[str, Any]:
    """The merged horizon.json rebuilt from the per-seed files on disk
    (an interrupted sweep keeps its completed seeds; the merge is a pure
    aggregation over what exists)."""
    runs = []
    for path in sorted(out.glob("horizon_*.json")):
        runs.append(json.loads(path.read_text(encoding="utf-8")))
    seeds = [r["manifest"]["seed"] for r in runs]
    return {
        "instrument": "n72_birth_horizon",
        "protocol": 1,
        "spec": "PLAN.md decision-table row 22 + the night-71 journal "
                "continuation (the designed-class birth evidence)",
        "fleet": fleet,
        "seeds": seeds,
        "years": float(years),
        "sample_every": float(sample_every) if sample_every else 0.0,
        "stride": int(stride),
        "config": dict(sorted((str(k), str(v)) for k, v in CONFIG.items())),
        "universe": "legacy"
        if os.environ.get("VON_SOLAR_LEGACY") == "1" else "real",
        "runs": runs,
        "fleet_verdict": _fleet_verdict(runs),
    }


def _write_json(path: Path, doc: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fleet", choices=("uniform", "designed"),
                    default="designed")
    ap.add_argument("--seed-base", type=int, default=4200)
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--years", type=float, default=300.0)
    ap.add_argument("--stride", type=int, default=cr.STRIDE)
    ap.add_argument("--sample-every", type=float, default=5.0)
    ap.add_argument("--out", default="runs/n72_birth_horizon")
    ap.add_argument("--no-samples", action="store_true",
                    help="run the census loop without sampling (the "
                         "non-perturbation comparison arm)")
    ap.add_argument("--merge-only", action="store_true",
                    help="skip running; rebuild the merged document from "
                         "the per-seed files on disk")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.merge_only:
        doc = merge_document(args.fleet, args.years, args.sample_every,
                             args.stride, out)
        _write_json(out / "horizon.json", doc)
        verdict = doc["fleet_verdict"]
        print(f"merged {verdict['seeds_n']} seeds: "
              f"births_total={verdict['births_total']} "
              f"walls={verdict['walls']}")
        return 0

    seeds = [args.seed_base + i for i in range(max(1, args.seeds))]
    for seed in seeds:
        rec = diagnose_seed(seed, args.years, args.fleet,
                            stride=args.stride,
                            sample_every=args.sample_every,
                            samples_on=not args.no_samples)
        _write_json(out / f"horizon_{seed}.json", rec)
        census = rec["census"]
        verdict = rec["verdict"]
        print(f"fleet={args.fleet} seed={seed}: "
              f"alive={census['ships_alive']} births={census['births']} "
              f"deaths={census['deaths']} "
              f"stranded={census['stranded_episodes']} "
              f"wall={verdict['wall']} "
              f"hold_best={verdict.get('hold_best_share')} "
              f"fuel_best={verdict.get('fuel_best_share')}", flush=True)
    doc = merge_document(args.fleet, args.years, args.sample_every,
                         args.stride, out)
    _write_json(out / "horizon.json", doc)
    verdict = doc["fleet_verdict"]
    print(f"fleet verdict: births_total={verdict['births_total']} "
          f"walls={verdict['walls']}")
    print(f"horizon: {verdict['horizon_statement']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
