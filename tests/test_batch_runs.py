"""PHASE 12-1 (TZ-SIM-DEEPENING §10): the repeat-package runner.

Pinned here (the design was FIXED BEFORE CODE -- the TZ §10 block):
- PACKAGE-LEVEL REPRODUCIBILITY (I-3/I-5): two identical run_batch calls
  produce BYTE-IDENTICAL metric records (the same seed set replays the
  same fleet history; the metrics carry no wall clock anywhere);
- the META-DATASET FORMAT: every record carries the required keys (seed,
  config, years, ships_alive, extinct_before_threshold, deaths/causes,
  mission counters, the PHASE 10 ledgers, milestones, fleet_kg, evolution,
  runtime);
- the EXTINCTION BRANCH is honest: a run whose fleet died before the year
  threshold is COUNTED (extinct_runs + the seed list), excluded from the
  living-fleet mass aggregates WITH its n_extinct_excluded shown next to
  them -- extinction is reported, not averaged away (no mean over living);
- the quartile aggregates are over RUNS (medians and 25/50/75), the death
  causes sum over the whole package;
- the GATE configs flip the owner gates for a run and are RESTORED after
  it (the batch never leaks a gate flip into the process).
"""

from __future__ import annotations

import json
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")

from batch_runs import run_batch, run_one, summarize

YEARS = 6.0
SEEDS = [42, 43]

REQUIRED_KEYS = (
    "seed", "config", "years_target", "years_done", "ships_alive",
    "extinct_before_threshold", "deaths", "death_causes", "transits",
    "arrivals", "inter_arrivals", "landings", "builds", "fails",
    "bot_errors", "tech_experiments", "tech_level", "engine_maturity",
    "engine_service_record", "milestones", "fleet_kg", "evolution",
    "runtime",
)


def test_package_replays_byte_identically():
    # the acceptance's I-3/I-5-at-the-package-level pin: the same seed set
    # twice -> the same bytes (no wall clock, fixed strides, fixed stop)
    recs_a, _ = run_batch(list(SEEDS), YEARS)
    recs_b, _ = run_batch(list(SEEDS), YEARS)
    a = [json.dumps(r, sort_keys=True, separators=(",", ":")) for r in recs_a]
    b = [json.dumps(r, sort_keys=True, separators=(",", ":")) for r in recs_b]
    assert a == b


def test_record_carries_the_meta_dataset_format():
    rec, _ = run_batch(list(SEEDS), YEARS)
    for r in rec:
        for key in REQUIRED_KEYS:
            assert key in r, f"the meta-dataset format requires {key}"
        # the honest branch fields are well-formed
        assert isinstance(r["extinct_before_threshold"], bool)
        assert r["ships_alive"] == 0 or not r["extinct_before_threshold"]
        assert r["years_done"] >= r["years_target"]  # the cap is respected
        assert set(r["runtime"]) == {"strides", "ticks"}  # no wall clock


def test_extinction_branch_is_honest():
    # a synthetic extinct run: counted, listed, excluded from the living
    # aggregates WITH the exclusion shown next to them
    live = run_one(42, YEARS, {})
    dead = dict(live)
    dead.update({
        "seed": 999,
        "ships_alive": 0,
        "extinct_before_threshold": True,
        "fleet_kg": {"dry": 0.0, "fuel": 0.0, "hold": 0.0},
        "deaths": 3,
        "death_causes": {"starvation": 3},
    })
    summary = summarize([live, dead])
    assert summary["n_runs"] == 2
    assert summary["extinct_runs"] == 1
    assert summary["extinct_seeds"] == [999]
    # the living-fleet mass: the extinct run's zeros are NOT averaged in
    assert summary["fleet_dry_kg_living"]["median"] == live["fleet_kg"]["dry"]
    assert summary["fleet_dry_kg_living"]["n_extinct_excluded"] == 1
    # the death causes sum over the whole package (the extinction COUNTS)
    assert summary["death_causes_total"] == {"starvation": 3}


def test_quartiles_are_over_runs_not_over_living_ships():
    recs, summary = run_batch(list(SEEDS), YEARS)
    assert summary["n_runs"] == len(recs) == len(SEEDS)
    alive = sorted(r["ships_alive"] for r in recs)
    assert summary["ships_alive_quartiles"]["median"] == float(
        alive[len(alive) // 2]
    )
    # the quartile keys exist (25/50/75 -- the medians/quartiles discipline)
    for block in ("ships_alive_quartiles", "tech_experiments_quartiles",
                  "deaths_quartiles", "generations_quartiles", "stars_quartiles"):
        assert set(summary[block]) == {"q25", "median", "q75"}


def test_gate_config_restores_the_process(monkeypatch):
    from vnp_sim.world import weather

    assert weather.ENV_STOCH is False  # the process default
    recs, _ = run_batch(list(SEEDS), YEARS, {"env_stoch": True})
    # the gates the run priced are recorded in every record...
    for r in recs:
        assert r["config"] == {"env_stoch": True}
    # ...and the flip did NOT leak into the process
    assert weather.ENV_STOCH is False
    # the grid runs BOTH configs when given a list (seeds x configs)
    recs2, summary = run_batch(list(SEEDS), YEARS,
                               [{}, {"env_stoch": True}])
    assert len(recs2) == 2 * len(SEEDS)
    assert summary["n_runs"] == 2 * len(SEEDS)
    assert summary["extinct_runs"] == 0  # the honest default at this horizon
