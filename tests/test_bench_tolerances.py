"""P2-T3: golden tolerance test of the §6.7 mode comparison (30-day gold).

The 3-year evidence and the 100-year acceptance protocol live in
reports/STAGE-PHASE2-BENCH.md (mode A costs ~1 min of wall time per sim-year,
so pytest pins the 30-day gold: ~8 s of fixed-step + <1 s of analytic warp,
both deterministic double runs on seed 42).

The bands below pin TODAY'S divergence classes so a regression fails loudly:

- identity points (§6.7 items 1/6/8): clocks, fleet mass/wear, alive units,
  wrecks -- equal exactly;
- resource-layer equivalence (P2-T2): energy within 2 %, panel dose within
  5 %, deposits within 0.5 %, power wear zero, mass ledger closed on BOTH
  sides (spec 17.1);
- the documented duty-limit (report §3.3: the WARP_SURFACE_BUDGET handle
  gives the analytic rover a bounded share of stepwise work) -- pinned as a
  band, not an error: analytic mining is a small but non-zero fraction of
  stepwise mining.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bench_time_modes as bench

WINDOW_TICKS = 43_200  # 30 sim days, seed 42: probe-01 landed on sol-p2
PLANET = "sol-p2"


@pytest.fixture(scope="module")
def gold() -> tuple[dict[str, Any], dict[str, Any]]:
    sim_a, _wall_a = bench._run_mode_a(WINDOW_TICKS)
    a = bench._snapshot(sim_a)
    sim_b, _wall_b = bench._run_mode_b(WINDOW_TICKS)
    b = bench._snapshot(sim_b)
    return a, b


def _surface(snapshot: dict[str, Any]) -> dict[str, Any]:
    assert set(snapshot["surfaces"]) == {PLANET}  # the bench world: one surface
    return snapshot["surfaces"][PLANET]


# ---------------- identity points (§6.7: 1, 6, 8) ----------------
def test_clock_and_fleet_identical(gold: tuple[dict, dict]) -> None:
    a, b = gold
    assert a["tick"] == b["tick"] == WINDOW_TICKS
    for key in (
        "years",
        "ships",
        "generations",
        "fleet_dry_kg",
        "fleet_fuel_kg",
        "fleet_hold_kg",
        "ship_bus_wear",
        "ship_engine_hours",
    ):
        assert a[key] == b[key], f"§6.7 divergence in {key}"


def test_surface_life_identical(gold: tuple[dict, dict]) -> None:
    sa, sb = _surface(gold[0]), _surface(gold[1])
    # no phantom death, no phantom wreck, the surface clock runs with sim time:
    assert sa["alive_units"] == sb["alive_units"] == 1
    assert sa["wrecks"] == sb["wrecks"] == 0
    assert sa["wreck_kg"] == sb["wreck_kg"] == 0
    assert sa["surface_tick"] == sb["surface_tick"] == WINDOW_TICKS


def test_mass_ledger_closes_on_both_sides(gold: tuple[dict, dict]) -> None:
    a, b = gold
    assert abs(a["ledger_errors"][PLANET]) <= 1e-6
    assert abs(b["ledger_errors"][PLANET]) <= 1e-6


# ---------------- resource-layer equivalence (P2-T2) ----------------
def test_energy_and_dose_within_tolerance(gold: tuple[dict, dict]) -> None:
    sa, sb = _surface(gold[0]), _surface(gold[1])
    assert abs(sb["energy_kwh"] - sa["energy_kwh"]) / sa["energy_kwh"] <= 0.02
    assert abs(sb["panel_dose"] - sa["panel_dose"]) / sa["panel_dose"] <= 0.05
    # the stepwise and analytic paths agree: no phantom power wear anywhere
    assert sa["power_wear"] == sb["power_wear"] == 0.0


def test_deposit_balance_within_tolerance(gold: tuple[dict, dict]) -> None:
    sa, sb = _surface(gold[0]), _surface(gold[1])
    rel = abs(sb["deposits_left_kg"] - sa["deposits_left_kg"]) / sa[
        "deposits_left_kg"
    ]
    assert rel <= 0.005


# ---------------- the documented duty-limit (report §3.3) ----------------
def test_analytic_mining_is_bounded_not_silent(gold: tuple[dict, dict]) -> None:
    sa, sb = _surface(gold[0]), _surface(gold[1])
    ratio = sb["mined_total_kg"] / sa["mined_total_kg"]
    # the WARP_SURFACE_BUDGET handle caps the analytic rover's share of the
    # window; the band pins today's handle (a silent drop to 0 or a jump to
    # full production would both mean the budget mechanics changed):
    assert 0.05 <= ratio <= 0.20, f"duty-limit band violated: {ratio:.3f}"
    assert sb["stored_kg"] > 0  # the rover still delivers through the windows
    assert sb["drill_wear"] <= sa["drill_wear"]  # less work, less wear
