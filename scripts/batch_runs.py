"""PHASE 12-1 (TZ-SIM-DEEPENING §10): the repeat-package runner + statistics.

One experiment = a GRID of full fleet runs (seeds x gate configs). Every run
drives the SAME headless loop the evo runner uses (RULE bots, fixed strides,
stop on the year cap), collects the run's metrics into ONE JSONL line and
the batch summary aggregates over RUNS with medians/quartiles.

META-DATASET FORMAT (the TZ acceptance: documented). One JSONL line = one
run; required keys:
    seed                      the episode seed
    config                    the gate dict the run priced (env_stoch, ...)
    years_target, years_done  the planned and actual horizon (sim years)
    ships_alive               the fleet at the stop tick
    extinct_before_threshold  HONEST refusal branch: the fleet died before
                              the year threshold (the run counts, its mass
                              does NOT feed the living-fleet aggregates)
    deaths, death_causes      SHIP_LOST counts by cause
    transits/arrivals/inter_arrivals/landings   the mission counters
    builds, fails             the production/attempt counters
    bot_errors                the BOT_ERROR count (first-cause map)
    tech_experiments, tech_level, engine_maturity, engine_service_record
                              the PHASE 10 ledgers
    milestones                stars/generations (the tech-gate half)
    fleet_kg                  dry/fuel/hold (0.0 when extinct)
    evolution                 gen/engines/fitness summary (AI gate dependent)
    runtime                   stride count / ticks -- NO wall clock anywhere:
                              the same seed set replays byte-identically
                              (I-3/I-5 at the package level, pinned by a test)

SUMMARY: medians and 25/50/75 quartiles over RUNS (never a mean over living
ships -- extinction is reported, not averaged away): ships_alive,
tech_experiments, deaths, generations, stars; extinct_runs (count + seeds);
the living-fleet mass aggregates carry their n_extinct explicitly.

GATES: the config dict flips the owner gates for the run (in-process: the
module constants are set via setattr and RESTORED after the run; CLI: the
env vars go up before the imports). PROD_CHAIN/AI_RUNTIME stay class-B
optional; the batch never changes the sim CORE.

CLI:
    uv run python scripts/batch_runs.py --seed-base 42 --repeats 3 \
        --years 12 --stride 2000000 --config env_stoch=1 \
        [--out runs/mybatch]
writes runs/<out>/metrics.jsonl + summary.json and a short
reports/BATCH-<date>.md for the owner.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.genome import fleet_milestones, tech_level
from vnp_sim.universe.sim import SimState

# The same tight per-stride work budget the evo runner uses (the kyr-scale
# strides spend their surface/decide budget the same way, so the batch
# numbers are comparable with the nightly evo evidence).
# NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
# the sim never read (night-14 class: dead references); the REAL bounded-work
# knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).
# ISOLATION FIX (night 68, 2026-12-31): this used to be a MODULE-LEVEL
# ``simmod.WARP_MAX_DECIDE_ROUNDS = 4`` -- an import side effect that
# leaked the tight decide budget into ANY process importing this module.
# The night-68 corpus caught it: the two new geo batteries shifted
# tests/test_geo7_integration.py into the same pytest CHUNK as
# tests/test_h1_pilot.py (whose import set the knob to 4), and the geo7
# outcome pins moved (mined_ops 80->82, rover_fuel_ops 1->2,
# full-profile Al 88.9->94.0) -- the pins are the CLEAN WARP-8 values,
# confirmed by a standalone probe on the final tree. The set now rides
# INSIDE run_one with a try/finally restore, so the import is
# side-effect-free; every run still decides at 4 (the standalone
# campaign behavior UNCHANGED).
_DECIDE_ROUNDS = 4  # the tight per-stride decide budget (the evo parity)

STRIDE = 2_000_000  # ~3.8 sim-years per stride
BOT_SHIPS = 3  # the same fleet shape the evo evidence uses

# The gate registry: config name -> (module attr path, on/off value source).
# The in-process runner setattr's these and RESTORES them (try/finally).
_GATES: dict[str, tuple[str, str]] = {
    "env_stoch": ("vnp_sim.world.weather", "ENV_STOCH"),
    "prod_chain": ("vnp_sim.engineering.production", "PROD_CHAIN"),
    "ai_runtime": ("vnp_sim.ai", "AI_RUNTIME"),
}


def _set_gates(config: dict[str, bool]) -> list[tuple[Any, str, Any]]:
    """Flip the owner gates for a run; returns the undo journal."""
    import importlib

    undo: list[tuple[Any, str, Any]] = []
    for name, on in config.items():
        if name not in _GATES:
            raise KeyError(f"unknown gate in config: {name}")
        mod_path, attr = _GATES[name]
        mod = importlib.import_module(mod_path)
        undo.append((mod, attr, getattr(mod, attr)))
        setattr(mod, attr, bool(on))
    return undo


def _restore_gates(undo: list[tuple[Any, str, Any]]) -> None:
    for mod, attr, value in reversed(undo):
        setattr(mod, attr, value)


def run_one(seed: int, years: float, config: dict[str, bool],
            stride: int = STRIDE) -> dict[str, Any]:
    """One full fleet run; returns the JSON-safe metrics record."""
    undo = _set_gates(config)
    # the tight decide budget for THIS run only (the isolation fix: never
    # an import side effect; restored with the gate journal)
    saved_rounds = simmod.WARP_MAX_DECIDE_ROUNDS
    simmod.WARP_MAX_DECIDE_ROUNDS = _DECIDE_ROUNDS
    try:
        Bot = load_bot_class()
        sim = SimState.create(seed=int(seed))
        for _ in range(BOT_SHIPS):
            sim.spawn_bot_ship(Bot)
        counters: dict[str, int] = collections.Counter()
        death_causes: collections.Counter[str] = collections.Counter()
        fails: collections.Counter[str] = collections.Counter()
        bot_errors: collections.Counter[str] = collections.Counter()
        builds: collections.Counter[str] = collections.Counter()
        strides = 0
        ticks = 0
        while sim.years < years:
            sim.step(ticks=stride)
            strides += 1
            ticks += stride
            for ev in sim.drain_events():
                kind = ev.get("event")
                if kind == "BOT_ERROR":
                    bot_errors[str(ev.get("error", "?")).split(":")[0]] += 1
                elif kind == "SHIP_DEPARTED":
                    counters["transits"] += 1
                elif kind == "SHIP_ARRIVED":
                    counters["arrivals"] += 1
                    if ev.get("interstellar"):
                        counters["inter_arrivals"] += 1
                elif kind == "SHIP_LANDED":
                    counters["landings"] += 1
                elif kind == "SHIP_LOST":
                    counters["deaths"] += 1
                    death_causes[str(ev.get("cause", "?"))] += 1
                elif kind == "ENGINE_REFIT":
                    counters["refits"] += 1
                elif kind == "ACTION_FAILED":
                    fails[str(ev.get("reason", "?"))] += 1
                elif kind in ("UNIT_DEATH", "ROVER_DEATH", "UNIT_DIED"):
                    death_causes[str(ev.get("cause", "?"))] += 1
                elif kind in ("ROVER_DISPATCHED", "DEPOT_LOADED", "ISRU_REFINED",
                              "WRECK_RECOVERED", "ROVER_FABRICATED", "SHIP_BUILT"):
                    builds[kind] += 1

        alive = list(sim.ships.values())
        extinct = len(alive) == 0
        visited: set[str] = set()
        fleet_dry = fleet_fuel = fleet_hold = 0.0
        for s in alive:
            visited.update(s.visited_stars)
            fleet_dry += s.dry_kg
            fleet_fuel += s.fuel_kg
            fleet_hold += s.hold_kg
        rep = sim.evolution_report()
        visited, generations = fleet_milestones(sim)
        record: dict[str, Any] = {
            "seed": int(seed),
            "config": dict(sorted(config.items())),
            "years_target": float(years),
            "years_done": float(sim.years),
            "ships_alive": len(alive),
            "extinct_before_threshold": extinct,
            "deaths": int(counters.get("deaths", 0)),
            "death_causes": dict(sorted(death_causes.items())),
            "transits": int(counters.get("transits", 0)),
            "arrivals": int(counters.get("arrivals", 0)),
            "inter_arrivals": int(counters.get("inter_arrivals", 0)),
            "landings": int(counters.get("landings", 0)),
            "refits": int(counters.get("refits", 0)),
            "builds": dict(sorted(builds.items())),
            "fails": dict(sorted(fails.items())),
            "bot_errors": dict(sorted(bot_errors.items())),
            "tech_experiments": int(getattr(sim, "tech_experiments", 0)),
            "tech_level": int(tech_level(sim)),
            "engine_maturity": dict(sorted(
                getattr(sim, "engine_maturity", {}).items())),
            "engine_service_record": dict(sorted(
                getattr(sim, "engine_service_record", {}).items())),
            "milestones": {"stars": len(visited), "generations": generations},
            "fleet_kg": {
                "dry": round(fleet_dry, 1),
                "fuel": round(fleet_fuel, 1),
                "hold": round(fleet_hold, 1),
            },
            "evolution": {
                "generations": rep.get("generations"),
                "engines": rep.get("engines"),
                "fitness_best": (rep.get("ai") or {}).get("fitness_best"),
                "fitness_avg": (rep.get("ai") or {}).get("fitness_avg"),
            },
            "runtime": {"strides": strides, "ticks": ticks},
        }
        return record
    finally:
        simmod.WARP_MAX_DECIDE_ROUNDS = saved_rounds
        _restore_gates(undo)


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """The batch aggregates: medians/quartiles over RUNS, extinction honest."""
    import numpy as np

    def _q(values: list[float]) -> dict[str, float]:
        arr = np.asarray(values, dtype=float)
        q25, q50, q75 = np.percentile(arr, [25.0, 50.0, 75.0])
        return {"q25": float(q25), "median": float(q50), "q75": float(q75)}

    alive = [float(r["ships_alive"]) for r in records]
    extinct = [r for r in records if r["extinct_before_threshold"]]
    living = [r for r in records if not r["extinct_before_threshold"]]

    def _living_mass(key: str) -> dict[str, Any]:
        vals = [r["fleet_kg"][key] for r in living]
        return {
            "median": float(np.median(vals)) if vals else None,
            "n_extinct_excluded": len(extinct),
        }

    generations = [float(r["milestones"]["generations"]) for r in records]
    stars = [float(r["milestones"]["stars"]) for r in records]
    summary = {
        "n_runs": len(records),
        "configs": sorted({json.dumps(r["config"], sort_keys=True) for r in records}),
        "ships_alive_quartiles": _q(alive),
        "tech_experiments_quartiles": _q(
            [float(r["tech_experiments"]) for r in records]
        ),
        "deaths_quartiles": _q([float(r["deaths"]) for r in records]),
        "generations_quartiles": _q(generations),
        "stars_quartiles": _q(stars),
        "extinct_runs": len(extinct),
        "extinct_seeds": sorted(r["seed"] for r in extinct),
        "fleet_dry_kg_living": _living_mass("dry"),
        "fleet_fuel_kg_living": _living_mass("fuel"),
        "death_causes_total": dict(sorted(collections.Counter(
            {c: sum(r["death_causes"].get(c, 0) for r in records)
             for c in {k for r in records for k in r["death_causes"]}}
        ).items())),
    }
    return summary


def run_batch(seeds: list[int], years: float,
              configs: list[dict[str, bool]] | dict[str, bool] | None = None,
              stride: int = STRIDE) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The full grid: one record per (seed, config); the summary after."""
    if configs is None:
        cfgs: list[dict[str, bool]] = [{}]
    elif isinstance(configs, dict):
        cfgs = [configs]
    else:
        cfgs = [dict(c) for c in configs]
    records = []
    for config in cfgs:
        for seed in seeds:
            records.append(run_one(seed, years, config, stride))
    return records, summarize(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed-base", type=int, default=42)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--years", type=float, default=12.0)
    parser.add_argument("--stride", type=int, default=STRIDE)
    parser.add_argument("--out", default=None, help="runs/<name> subdir")
    parser.add_argument(
        "--config", action="append", default=[],
        help="gate=val pairs, e.g. --config env_stoch=1",
    )
    args = parser.parse_args()

    config: dict[str, bool] = {}
    for item in args.config:
        name, _, raw = item.partition("=")
        config[name.strip()] = raw.strip() in ("1", "true", "yes")

    seeds = [args.seed_base + i for i in range(max(1, args.repeats))]
    records, summary = run_batch(seeds, args.years, config, args.stride)

    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.gmtime())
    out_dir = Path("runs") / (args.out or f"batch-{stamp}")
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / "metrics.jsonl"
    with open(jsonl, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n")
    with open(out_dir / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, sort_keys=True)

    report = Path("reports") / f"BATCH-{stamp}.md"
    report.write_text(
        "# BATCH runs (PHASE 12-1)\n\n"
        f"- seeds: {seeds}\n- config: {config}\n- years: {args.years}\n\n"
        "## Summary (quartiles over runs)\n\n```json\n"
        + json.dumps(summary, indent=2, sort_keys=True) + "\n```\n\n"
        f"- metrics: `{jsonl}`\n",
        encoding="utf-8",
    )
    print(f"batch done: {len(records)} runs -> {jsonl}")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
