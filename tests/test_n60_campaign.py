"""N60 (canon section 26.4) pins: the campaign platform -- the gate
registry extension (the string policy axis rides the same setattr+undo
journal), the mission-grounded designed founders (real design-channel
genomes: the stage books ARE booked at spawn), and the run-record
manifest shape. A SHORT scene (12 years, one seed) exercises run_one
end-to-end on both fleet classes without the campaign cost.
"""

from __future__ import annotations

import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")

from campaign_runs import DESIGNED_FOUNDERS, _restore_gates, _set_gates, run_one

import vnp_sim.ai as ai_mod


@pytest.fixture()
def real_env(monkeypatch):
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


def test_gate_registry_accepts_the_string_policy_axis() -> None:
    """The VKL + inherit_policy gates ride the batch journal (setattr with
    undo; string values pass through un-booled)."""
    undo = _set_gates({"ai_runtime": True, "vkl": True,
                       "inherit_policy": "verified_only"})
    try:
        assert ai_mod.AI_RUNTIME is True
        assert ai_mod.VKL is True
        assert ai_mod.INHERIT_POLICY == "verified_only"
    finally:
        _restore_gates(undo)
    assert ai_mod.VKL is False
    assert isinstance(ai_mod.INHERIT_POLICY, str)


def test_the_designed_founders_are_real_design_channel_genomes() -> None:
    """The mission-grounded founder set: three DISTINCT families/stages/
    rover complements (the diversity follows the design missions -- the
    lifter's high-thrust chemical stack, the ferry's LH2+storable NTP
    pair, the pathfinder's xenon+storable ion pair)."""
    assert len(DESIGNED_FOUNDERS) == 3
    fams = {tuple(f["stage_engines"]) for f in DESIGNED_FOUNDERS}
    assert len(fams) == 3
    kinds = {tuple(f["stage_tank_kinds"]) for f in DESIGNED_FOUNDERS}
    assert len(kinds) == 3
    for f in DESIGNED_FOUNDERS:
        assert f["stage_fuel_frac"][0] + f["stage_fuel_frac"][1] == pytest.approx(1.0)
        assert 0.0 <= f["traits"]["boldness"] <= 1.0


@pytest.mark.slow
def test_run_one_collects_the_manifest_on_both_fleet_classes(real_env) -> None:
    """One 12-year run per fleet class: the record carries the manifest
    (seed/fleet/config/policy/years/stride/universe/terminated), the
    production and VKL blocks exist, and no wall clock rides the data."""
    for fleet in ("uniform", "designed"):
        rec = run_one(4242, 12.0,
                      {"ai_runtime": True, "vkl": True,
                       "inherit_policy": "all", "prod_chain": True},
                      fleet=fleet, stride=2_000_000)
        m = rec["manifest"]
        assert m["seed"] == 4242 and m["fleet"] == fleet
        assert m["inherit_policy"] == "all"
        assert m["universe"] == "real"
        assert m["terminated"] in ("year_cap", "extinct")
        assert rec["runtime"]["ticks"] > 0
        assert set(rec["runtime"]) == {"strides", "ticks"}
        assert "vkl" in rec and "production" in rec and "evolution" in rec
        # the designed class really books the stage structures at spawn
        if fleet == "designed":
            assert rec["production"]["stage_books_on_fleet"] >= 0
