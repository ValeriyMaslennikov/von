"""N72-A pins: the designed-class BIRTH-HORIZON instrument
(scripts/n72_birth_horizon.py) -- the registered next measurement after
night 71 closed the viability gate (fit_for_campaign=True at 50 y and
the 300-y N60 window) with births=0 honestly registered as the open
question (PLAN.md decision-table row 22: the designed-class birth
evidence -- long windows + the seed sweep + the RESOURCE TRAJECTORY:
which of the bot's own birth gates blocks, how far, and whether the
deficits approach closing at all).

Testing tiers (instructions.md section 32): this battery is the
targeted tier -- unit pins on the pure verdict predicate, bounded
in-process scenes (years <= 4, one seed, seconds each; the n71 bounded
window precedent). The heavy E2E (the multi-seed 300-y sweep) is the
orchestrator's job, not the battery's. The instrument's own discipline:
it never fakes and never rescues -- births=0 with a measured wall is a
registered scientific finding; every pin below asserts a MEASURED truth
of the tree it runs on.

The pins in order:
- the record contract (manifest/census/samples/verdict key sets,
  JSON-safe, byte-stable re-dump);
- the verdict predicate on SYNTHETIC records (every wall class + the
  50%-closing boundary + births_in_window + the honest
  fuel-need-unavailable case -- a mirror returning an unbounded need
  never fabricates a number);
- determinism (the same seed twice = byte-identical JSON);
- THE NON-PERTURBATION PIN (the gold one): sampling ON vs OFF over the
  same seed/window = identical census counters -- the empirical proof
  the gate reads are pure (the saved/restored one-shot feedback, the
  explicit clone design so no RNG is drawn, the normalized-observation
  adapter);
- the uniform calibration arm (the legacy channel runs the machinery);
- the honest zero-birth row (births=0, a real wall class, real measured
  deficits -- never fabricated);
- the CLI surface (incremental per-seed JSON + the merged document +
  --merge-only rebuilding from disk).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")

import n72_birth_horizon as n72

_TINY = dict(fleet="designed", seed=4200, years=2.0, sample_every=1.0)


def _run(**kwargs):
    cfg = dict(_TINY)
    cfg.update(kwargs)
    return n72.diagnose_seed(
        cfg["seed"], cfg["years"], cfg["fleet"],
        sample_every=cfg["sample_every"],
        samples_on=cfg.get("samples_on", True))


def test_record_contract():
    rec = _run()
    assert set(rec.keys()) == {"manifest", "census", "samples", "verdict"}
    man = rec["manifest"]
    for key in ("seed", "fleet", "config", "years_target", "stride",
                "sample_every", "samples_on", "universe", "protocol",
                "terminated"):
        assert key in man, key
    assert man["seed"] == 4200 and man["fleet"] == "designed"
    assert man["years_target"] == 2.0 and man["samples_on"] is True
    census = rec["census"]
    for key in ("years_done", "ships_alive", "extinct", "deaths",
                "death_causes", "landings", "departures", "births",
                "first_birth_year", "builds", "fails", "lost",
                "survivors", "bot_errors", "stranded_episodes", "runtime"):
        assert key in census, key
    assert rec["samples"], "the tiny window must sample at least once"
    row = rec["samples"][0]
    for key in ("year", "id", "state", "hold_kg", "hold_cap_kg",
                "fuel_kg", "fuel_cap_kg", "depot_kg", "cost_kg",
                "f_need_kg", "endow_ok", "channel"):
        assert key in row, key
    verdict = rec["verdict"]
    for key in ("births", "first_birth_year", "samples_n", "wall",
                "hold_best_share", "fuel_best_share", "cost_measured",
                "fuel_need_measured"):
        assert key in verdict, key
    # JSON-safe + byte-stable (sort_keys discipline, I-3/I-5)
    dump = json.dumps(rec, sort_keys=True)
    assert json.dumps(json.loads(dump), sort_keys=True) == dump


def _sample(share: float, fuel_share: float | None = 1.0):
    row = {"year": 1.0, "id": "probe-01", "state": "LANDED",
           "hold_kg": 1.0, "hold_cap_kg": 1.0, "fuel_kg": 1.0,
           "fuel_cap_kg": 1.0, "depot_kg": 0.0, "cost_kg": 100.0,
           "f_need_kg": 10.0, "endow_ok": True, "channel": "clone"}
    if share is not None:
        row["hold_share_of_cost"] = share
    if fuel_share is not None:
        row["fuel_share_of_need"] = fuel_share
    else:
        row["f_need_kg"] = None
    return row


@pytest.mark.parametrize(("wall", "samples"), [
    ("births_in_window", [_sample(0.0, 0.0)]),
    ("hold_wall", [_sample(0.1, 1.0)]),
    ("fuel_wall", [_sample(1.0, 0.1)]),
    ("both_walls", [_sample(0.1, 0.1)]),
    ("unclosed_window", [_sample(1.0, 1.0)]),
    ("design_wall", [_sample(1.0, 1.0)]),
])
def test_verdict_predicate_synthetic(wall, samples):
    census = {"births": 1 if wall == "births_in_window" else 0,
              "first_birth_year": 12.3 if wall == "births_in_window"
              else None,
              "fails": {"design_invalid:delta_v_short": 5}
              if wall == "design_wall" else {}}
    verdict = n72.classify_horizon(samples, census)
    assert verdict["wall"] == wall
    if wall == "births_in_window":
        assert verdict["first_birth_year"] == 12.3
    if wall == "design_wall":
        assert verdict["design_invalid_refusals"] is True


def test_verdict_closing_boundary_50pct():
    # the registered threshold: >= 0.5 share closes; 0.49 does not
    v_below = n72.classify_horizon([_sample(0.49, 1.0)], {"births": 0})
    v_exact = n72.classify_horizon([_sample(0.5, 1.0)], {"births": 0})
    assert v_below["wall"] == "hold_wall"
    assert v_below["hold_closed_50pct"] is False
    assert v_exact["hold_closed_50pct"] is True
    assert v_exact["wall"] == "unclosed_window"


def test_verdict_fuel_need_unavailable_is_honest():
    # a mirror honestly returning an unbounded fuel need (unknown world /
    # no ticket: the design-branch contract refuses, never estimates) must
    # record fuel_need_unavailable and never fabricate a share
    row = _sample(0.1, None)
    verdict = n72.classify_horizon([row], {"births": 0})
    assert verdict["fuel_need_unavailable"] is True
    assert verdict["fuel_best_share"] is None
    assert verdict["fuel_closed_50pct"] is False
    assert verdict["wall"] == "both_walls"


def test_determinism_byte_identical():
    a = _run()
    b = _run()
    assert (json.dumps(a, sort_keys=True)
            == json.dumps(b, sort_keys=True))


def test_non_perturbation_sampling_vs_off():
    """THE GOLD PIN: the sampled stream never perturbs the window -- the
    census counters are byte-identical with sampling on and off (the
    saved/restored one-shot feedback, the explicit clone design, the
    normalized adapter: all pure reads, empirically proven here)."""
    kwargs = dict(years=3.0, sample_every=1.0)
    on = _run(samples_on=True, **kwargs)
    off = _run(samples_on=False, **kwargs)
    ca, cb = on["census"], off["census"]
    keys = ("years_done", "ships_alive", "extinct", "deaths",
            "death_causes", "landings", "departures", "arrivals",
            "inter_arrivals", "refits", "bot_errors", "stranded_episodes",
            "births", "first_birth_year", "builds", "fails", "lost",
            "survivors", "runtime")
    for key in keys:
        assert ca.get(key) == cb.get(key), f"{key}: {ca.get(key)} != {cb.get(key)}"
    # and the sampled record DID sample (the reads really happened)
    assert on["samples"] and on["verdict"]["samples_n"] > 0


def test_uniform_calibration_arm():
    rec = n72.diagnose_seed(4200, 2.0, "uniform", sample_every=1.0)
    census = rec["census"]
    assert census["ships_alive"] >= 3
    assert census["bot_errors"] == 0
    # the uniform founders are the calibration anchor: not dead in the
    # bounded window, the machinery runs the legacy channel end-to-end
    assert census["deaths"] == 0


def test_honest_zero_birth_row():
    rec = _run()
    verdict = rec["verdict"]
    assert verdict["births"] == 0
    assert verdict["wall"] in n72.WALLS
    # the deficits are MEASURED, never fabricated: the clone cost is a
    # real number and the shares derive from the live masses
    assert verdict["cost_measured"] is True
    assert isinstance(verdict["hold_best_share"], float)
    assert verdict["hold_best_share"] >= 0.0


def test_cli_incremental_and_merge(tmp_path):
    out = tmp_path / "hor"
    cmd = [sys.executable, "scripts/n72_birth_horizon.py",
           "--fleet", "designed", "--seeds", "1", "--seed-base", "4200",
           "--years", "2", "--sample-every", "1", "--out", str(out)]
    done = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=300, cwd=str(Path.cwd()))
    assert done.returncode == 0, done.stderr[-400:]
    per_seed = out / "horizon_4200.json"
    merged = out / "horizon.json"
    assert per_seed.exists() and merged.exists()
    doc = json.loads(merged.read_text(encoding="utf-8"))
    assert doc["instrument"] == "n72_birth_horizon"
    assert [r["manifest"]["seed"] for r in doc["runs"]] == [4200]
    fv = doc["fleet_verdict"]
    for key in ("seeds_n", "births_total", "walls", "horizon_statement"):
        assert key in fv
    # --merge-only rebuilds the merged doc from the per-seed files on disk
    cmd = [sys.executable, "scripts/n72_birth_horizon.py",
           "--fleet", "designed", "--seeds", "1", "--seed-base", "4200",
           "--years", "2", "--sample-every", "1", "--out", str(out),
           "--merge-only"]
    done = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=120, cwd=str(Path.cwd()))
    assert done.returncode == 0, done.stderr[-400:]
    doc2 = json.loads(merged.read_text(encoding="utf-8"))
    assert (json.dumps(doc2, sort_keys=True)
            == json.dumps(doc, sort_keys=True))
