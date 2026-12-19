"""Stage-6 pilot pins (reports/EXP-H1-PILOT.md, scripts/h1_pilot_campaign.py).

Pinned here:
- the GRID is the design: one seed list for BOTH arms, two configs
  (prod_chain 0/1), every record carries the arm field;
- the GATE DISCIPLINE: run_paired flips PROD_CHAIN through batch_runs'
  own undo journal and RESTORES it after (the campaign never leaks a
  gate flip into the process);
- the PAIRED REPRODUCIBILITY: the same paired grid twice -> byte-identical
  records (I-3/I-5 at the package level -- batch_runs' own pin, held by
  the paired wrapper too);
- the honest PAIRED SUMMARY: per-arm quartiles + the paired table keep
  the extinction accounting (extinct runs counted, seeds listed).
"""

from __future__ import annotations

import json
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")

from batch_runs import STRIDE
from h1_pilot_campaign import (
    ARM_OFF,
    ARM_ON,
    build_grid,
    reproduction_rate,
    run_paired,
)

YEARS = 6.0
SEEDS = [2026]


def _canon(recs: list[dict]) -> list[str]:
    return [json.dumps(r, sort_keys=True, separators=(",", ":"))
            for r in recs]


def test_grid_is_the_design():
    seeds = build_grid(2026, 3)
    assert seeds == [2026, 2027, 2028]
    # both arms run the SAME seed list (paired design)
    assert ARM_OFF["prod_chain"] is False
    assert ARM_ON["prod_chain"] is True


def test_gate_restored_after_the_paired_run():
    import vnp_sim.engineering.production as prod
    before = prod.PROD_CHAIN
    records, _ = run_paired(SEEDS, YEARS, stride=STRIDE)
    assert prod.PROD_CHAIN == before, "the campaign leaked a gate flip"
    arms = {r["arm"] for r in records}
    assert arms == {0, 1}, "the paired grid must produce both arms"


def test_paired_records_replay_byte_identically():
    a, _ = run_paired(SEEDS, YEARS, stride=STRIDE)
    b, _ = run_paired(SEEDS, YEARS, stride=STRIDE)
    assert _canon(a) == _canon(b)


def test_arm_field_and_summary_honesty():
    records, summary = run_paired(SEEDS, YEARS, stride=STRIDE)
    for r in records:
        assert r["arm"] in (0, 1)
        assert isinstance(r["extinct_before_threshold"], bool)
    per_arm = summary["per_arm"]
    for key in ("prod_chain_0", "prod_chain_1"):
        s = per_arm[key]
        assert "extinct_seeds" in s, "extinction must be listed, not hidden"
        alive = s["ships_alive_quartiles"]
        assert {"q25", "median", "q75"} <= set(alive)
    paired = summary["paired"]
    assert len(paired) == len(SEEDS)
    for p in paired:
        assert p["seed"] in SEEDS
        assert len(p["ships_alive"]) == 2  # [legacy, physical]


def test_reproduction_rate_proxy_shape():
    records, _ = run_paired(SEEDS, YEARS, stride=STRIDE)
    rates = reproduction_rate(records)
    assert set(rates) == {0, 1}
    for a in rates:
        assert rates[a] >= 0.0


def test_cli_smoke_end_to_end(tmp_path, monkeypatch, capsys):
    # the smallest sane end-to-end pass THROUGH the CLI: two JSONL lines
    # (one per arm), summary.json parses, the table prints, gates intact
    import vnp_sim.engineering.production as prod
    before = prod.PROD_CHAIN
    out = tmp_path / "h1pilot-smoke"
    monkeypatch.setattr(sys, "argv", [
        "h1_pilot_campaign.py", "--seed-base", "2026", "--seeds", "1",
        "--years", "6", "--stride", str(STRIDE), "--out", str(out)])
    from h1_pilot_campaign import main
    assert main() == 0
    assert prod.PROD_CHAIN == before
    lines = (out / "metrics.jsonl").read_text().strip().splitlines()
    assert len(lines) == 2, "one seed x two arms = two records"
    arms = set()
    for line in lines:
        rec = json.loads(line)
        for key in ("seed", "config", "ships_alive", "arm",
                    "extinct_before_threshold", "runtime"):
            assert key in rec
        arms.add(rec["arm"])
    assert arms == {0, 1}
    payload = json.loads((out / "summary.json").read_text())
    assert {"per_arm", "paired", "rates_per_10k_ticks"} <= set(payload)
    printed = capsys.readouterr().out
    assert "prod_chain=0 (legacy)" in printed
    assert "paired" in printed
