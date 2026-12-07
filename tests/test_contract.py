"""P1-T2: boundary contract types — validation, immutability, purity.

Acceptance (phase_plan_1_3.md P1-T2): construction succeeds for valid data,
validation rejects bad fields, instances are frozen, ``state_hash`` is stable
for equal reports (determinism), and the module stays pure (no domain imports,
no rng, no clocks).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from vnp_sim.core.contract import SurfaceLease, SurfaceReport, TimeCommand

MODULE_SRC = (
    Path(__file__).resolve().parents[1] / "vnp_sim" / "core" / "contract.py"
).read_text(encoding="utf-8")


# ---------------- SurfaceLease ----------------
def test_lease_construction_and_defaults() -> None:
    lease = SurfaceLease(
        planet_id="p-sol-1",
        landscape_seed=12345,
        surface_epoch_min=7200,
        tick_budget=1440,
    )
    assert lease.time_mode == "batch"
    assert lease == SurfaceLease("p-sol-1", 12345, 7200, 1440)
    # Frozen dataclass with scalar fields is hashable (deterministic):
    assert hash(lease) == hash(SurfaceLease("p-sol-1", 12345, 7200, 1440))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"planet_id": "", "landscape_seed": 1, "surface_epoch_min": 0, "tick_budget": 1},
        {"planet_id": "  ", "landscape_seed": 1, "surface_epoch_min": 0, "tick_budget": 1},
        {"planet_id": "p", "landscape_seed": -1, "surface_epoch_min": 0, "tick_budget": 1},
        {"planet_id": "p", "landscape_seed": 1, "surface_epoch_min": -5, "tick_budget": 1},
        {"planet_id": "p", "landscape_seed": 1, "surface_epoch_min": 0, "tick_budget": 0},
        {
            "planet_id": "p",
            "landscape_seed": 1,
            "surface_epoch_min": 0,
            "tick_budget": 1,
            "time_mode": "warp",
        },
    ],
)
def test_lease_validation_rejects(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        SurfaceLease(**kwargs)


def test_lease_is_frozen() -> None:
    lease = SurfaceLease("p", 1, 0, 1)
    with pytest.raises(dataclasses.FrozenInstanceError):
        lease.tick_budget = 10  # type: ignore[misc]


# ---------------- TimeCommand ----------------
def test_command_modes() -> None:
    assert TimeCommand("step").ticks == 1
    assert TimeCommand("advance", ticks=500).mode == "advance"
    assert TimeCommand("catch_up", ticks=10**7).ticks == 10**7


@pytest.mark.parametrize(
    "mode, ticks",
    [("step", 0), ("step", 2), ("advance", 0), ("catch_up", -3), ("warp", 1)],
)
def test_command_validation_rejects(mode: str, ticks: int) -> None:
    with pytest.raises(ValueError):
        TimeCommand(mode, ticks=ticks)  # type: ignore[arg-type]


def test_command_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        TimeCommand("advance", ticks=5).ticks = 9  # type: ignore[misc]


# ---------------- SurfaceReport ----------------
def test_report_defaults_and_event_tuple() -> None:
    report = SurfaceReport()
    assert report.mined_kg == 0.0 and report.built == 0
    assert report.events == ()
    full = SurfaceReport(
        mined_kg=1200.5,
        refined_kg=0.0,
        built=2,
        wear_h=0.012,
        leaked_kg=4.5,
        events=({"event": "MINING_COMPLETED", "tick": 15},),
        mass_balance_error=1e-12,
        state_hash="abc123",
    )
    # events are normalized into a tuple of dict copies (immutable surface):
    assert isinstance(full.events, tuple)
    assert full.events[0]["event"] == "MINING_COMPLETED"


def test_report_state_hash_stable() -> None:
    a = SurfaceReport(mined_kg=1.0, state_hash="h")
    b = SurfaceReport(mined_kg=1.0, state_hash="h")
    assert a == b and a.state_hash == b.state_hash == "h"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mined_kg": -1.0},
        {"mined_kg": float("nan")},
        {"refined_kg": float("inf")},
        {"wear_h": -1e-9},
        {"leaked_kg": float("nan")},
        {"mass_balance_error": float("inf")},
        {"built": -1},
    ],
)
def test_report_validation_rejects(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        SurfaceReport(**kwargs)


def test_report_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        SurfaceReport().mined_kg = 5.0  # type: ignore[misc]


# ---------------- Purity of the contract module ----------------
def test_contract_module_is_pure_data() -> None:
    # No vnp_sim imports (the contract must never pull domains in), no rng,
    # no wall clock (I-3/I-5 by construction; the layer gate double-checks).
    import ast

    tree = ast.parse(MODULE_SRC)
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    assert imported, "sanity: the module must import something (dataclasses)"
    for module in imported:
        assert "vnp_sim" not in module, f"domain import leaked: {module}"
        assert not module.startswith(("random", "time", "datetime")), (
            f"rng/clock import leaked: {module}"
        )
