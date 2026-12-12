"""PHASE 5 slice: hierarchical construction (universe/engineering/vehicle.py).

The constructor's firewall at the hierarchy level: per-stage Assembly checks
pass through, cross-stage physics (TWR, engine life, reliability budget) is
new and tested here. The reference two-stager must validate CLEAN.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from vnp_sim.engineering.assembly import Assembly, Violation
from vnp_sim.engineering.components import (
    ComponentSpec,
    battery_component,
    engine_component,
    radiator_component,
    solar_component,
    tank_component,
)
from vnp_sim.engineering.materials import material
from vnp_sim.engineering.vehicle import (
    R_MIN,
    RELIABILITY_LAMBDA_PER_YEAR,
    SPARES_FULL_COVERAGE,
    Stage,
    Vehicle,
    build_two_stage_survey_vehicle,
)


@pytest.fixture()
def vehicle() -> Vehicle:
    v = build_two_stage_survey_vehicle()
    assert v.validate() == [], f"reference vehicle must be clean: {v.validate()}"
    return v


# ---------------- the reference design is real ----------------


def test_reference_vehicle_validates_clean(vehicle: Vehicle) -> None:
    assert len(vehicle.stages) == 2
    assert vehicle.stages[0].jettisoned and not vehicle.stages[1].jettisoned


def test_stage_masses_close_the_ledger(vehicle: Vehicle) -> None:
    """Tank mass is DERIVED from hoop-stress physics, not declared."""
    booster, bus = vehicle.stages
    assert booster.assembly.propellant_capacity_kg == pytest.approx(60_000.0)
    assert bus.assembly.propellant_capacity_kg == pytest.approx(2_500.0)
    # The booster tank (60 t @ 2.5 MPa in Ti) must weigh its physics:
    # V = 60 m^3 -> r = 2.43 m; t = p r / (2 sigma_allow); shell x density x feed.
    tank = next(c for c in booster.assembly.components if c.kind == "tank")
    assert 2_500.0 < tank.mass_kg < 6_000.0


def test_twr_is_physical(vehicle: Vehicle) -> None:
    """REALISM: the honest RS-25-class booster (2.23 MN) under its ~68 t
    stack gives TWR ~3.3 on Earth -- real launch vehicles lift at T 1.2-3
    (Saturn V 1.2), the old 12 MN fantasy number gave 17."""
    twr0 = vehicle.twr_at_ignition(0, 9.81)
    assert 1.5 < twr0 < 25.0
    # The upper stage alone: ~4 t over 2.23 MN -- far above the booster.
    assert vehicle.twr_at_ignition(1, 9.81) > twr0


def test_reliability_is_a_series_system(vehicle: Vehicle) -> None:
    """R(t) = exp(-lambda_eff t); lambda_eff = sum rates / QC x maint. factor.

    PHASE 5 completion: the spares room CONVERTS part of the failure rate
    into on-site repairs (maintenance_factor), so the series rate drops by
    that factor. No spares -> factor 1.0, the textbook series system.
    """
    lam = sum(
        RELIABILITY_LAMBDA_PER_YEAR.get(c.kind, 0.01)
        for c in vehicle.components()
    )
    lam_eff = lam * vehicle.maintenance_factor()
    expected = math.exp(-lam_eff * vehicle.mission_years)
    assert vehicle.reliability_at(vehicle.mission_years) == pytest.approx(
        expected, rel=1e-12
    )
    assert expected >= R_MIN
    # Monotone decay, and a longer horizon is a worse bet.
    assert vehicle.reliability_at(0.0) == pytest.approx(1.0)
    assert vehicle.reliability_at(100.0) < expected


def test_spares_improve_the_budget_and_scrap_lots_worsen_it(vehicle: Vehicle) -> None:
    """Maintainability and manufacturing QC act on the same lambda (PHASE 7 bridge)."""
    bare = math.exp(
        -sum(RELIABILITY_LAMBDA_PER_YEAR.get(c.kind, 0.01) for c in vehicle.components())
        * vehicle.mission_years
    )
    # Full spares coverage (15% of dry) converts 80% of the rate.
    vehicle.spares_fraction = SPARES_FULL_COVERAGE
    assert vehicle.maintenance_factor() == pytest.approx(0.2)
    assert vehicle.reliability_at(vehicle.mission_years) > bare
    # A scrap-quality lot (q clamped at 0.3) multiplies the rate back up.
    vehicle.spares_fraction = 0.0
    assert vehicle.reliability_at(1.0, quality=0.3) < vehicle.reliability_at(1.0)


def test_long_mission_without_spares_is_refused(vehicle: Vehicle) -> None:
    """A 4-year machine with an empty parts room is unmaintainable."""
    vehicle.spares_fraction = 0.0
    codes = [v.code for v in vehicle.validate()]
    assert "no_spares" in codes
    vehicle.spares_fraction = 0.03
    assert "no_spares" not in [v.code for v in vehicle.validate()]


# ---------------- the firewall bites ----------------


def _with_stage0_thrust(vehicle: Vehicle, thrust_n: float) -> Vehicle:
    vehicle.stages[0].assembly.components = [
        replace(c, thrust_n=thrust_n) if c.kind == "engine" else c
        for c in vehicle.stages[0].assembly.components
    ]
    return vehicle


def test_weak_booster_is_refused(vehicle: Vehicle) -> None:
    """A stack that cannot lift itself does not fly: twr_short, s0 only."""
    _with_stage0_thrust(vehicle, 200_000.0)  # 200 kN under 72 t
    codes = [v.code for v in vehicle.validate()]
    assert "s0:twr_short" in codes
    assert not any(c.endswith("twr_short") and c.startswith("s1") for c in codes)


def test_low_gravity_world_eases_the_twr_gate(vehicle: Vehicle) -> None:
    """The same stack lifts off Mars (3.71) with a wider margin."""
    assert vehicle.twr_at_ignition(0, 3.71) > vehicle.twr_at_ignition(0, 9.81)
    assert vehicle.validate(gravity_ms2=3.71) == vehicle.validate(9.81) or (
        vehicle.validate(gravity_ms2=3.71) == []
    )


def test_burn_past_drive_resource_is_refused(vehicle: Vehicle) -> None:
    """A drive whose rated resource outruns the mission: refused.

    With the meganewton-class roster the linearized burns are short, so the
    check is exercised on a fatigued drive component (rated_burn_s cut to 5 s
    -- the same ledger the fleet enforces, PHYS stage 7, at 1.5x).
    """
    vehicle.stages[0].assembly.components = [
        replace(c, extra={"engine_name": "chemical", "rated_burn_s": 5.0})
        if c.kind == "engine" else c
        for c in vehicle.stages[0].assembly.components
    ]
    codes = [v.code for v in vehicle.validate()]
    assert "s0:engine_life_short" in codes


def test_unreliable_design_is_refused(vehicle: Vehicle) -> None:
    """A stack stuffed with failure-prone machinery misses the R floor."""
    drill = ComponentSpec(
        cid="d1", kind="drill", label="heavy drill",
        material=material("Steel-304"),
        mass_kg=1.0, power_draw_w=10.0, heat_w=5.0,
    )
    # Fifteen extra mechanisms: lambda grows by 15 x 0.01/yr over 5 years
    # -> R = exp(-(lam0 + 0.15) x 5) < 0.85 for any sane base lambda.
    for i in range(15):
        vehicle.stages[1].assembly.components.append(
            ComponentSpec(
                cid=f"d{i}", kind="drill", label="drill",
                material=material("Steel-304"),
                mass_kg=0.001, power_draw_w=0.1, heat_w=0.05,
            )
        )
    del drill
    codes = [v.code for v in vehicle.validate()]
    assert "reliability_low" in codes


def test_nested_staging_is_a_modeling_error(vehicle: Vehicle) -> None:
    """Staging lives at Vehicle level; a stage must not hide its own table."""
    vehicle.stages[0].assembly.stages = 3
    codes = [v.code for v in vehicle.validate()]
    assert "s0:nested_staging" in codes


def test_per_stage_violations_pass_through_with_stage_prefix(vehicle: Vehicle) -> None:
    """An Assembly-level defect surfaces as s<i>:code, not swallowed."""
    vehicle.stages[1].assembly.components = [
        c for c in vehicle.stages[1].assembly.components if c.kind != "radiator"
    ]
    codes = [v.code for v in vehicle.validate()]
    assert "s1:thermal_deficit" in codes


def test_empty_vehicle_refused() -> None:
    assert Vehicle("empty", []).validate() == [
        Violation("empty_vehicle", "no stages")
    ]


def test_trust_but_verify_single_stage_min_vehicle() -> None:
    """A one-stage build must pass the same hierarchy checks (no shortcut)."""
    st = Stage(
        "mono",
        Assembly(
            name="mono",
            components=[
                ComponentSpec(
                    cid="m-hull", kind="hull", label="frame",
                    material=material("Al-6061-T6"), mass_kg=200.0,
                ),
                engine_component("m-eng", "nuclear-pulse", 150.0),
                tank_component("m-tank", 1_000.0, 2.5, material("Ti-6Al-4V")),
                battery_component("m-bat", 5.0, 60.0),
                solar_component("m-sol", 3.0, 0.22, 45.0),
                # 1.5 m2: the 98 W bus must keep its survival heaters
                # affordable from its own surplus (thermal.py).
                radiator_component("m-rad", 1.5, 30.0),
                ComponentSpec(
                    cid="m-comp", kind="computer", label="bus brain",
                    material=material("Copper-C110"),
                    mass_kg=30.0, power_draw_w=120.0, heat_w=90.0,
                ),
            ],
            mission_dv_kms=3.0,
            propellant_kg=1_000.0,
            stages=1,
        ),
    )
    v = Vehicle("mono", [st], payload_kg=0.0, spares_fraction=0.05)
    assert v.validate() == [], f"mono must be clean: {v.validate()}"
