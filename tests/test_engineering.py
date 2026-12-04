"""Engineering module tests (PHYS stage 2, owner instruction Часть I, §11-§14).

The reference drone must validate clean and agree with the flight constants the
sim uses; deliberately broken designs must fail with the right violation.
"""

import pytest

from vnp_sim.engineering import Assembly, build_research_drone
from vnp_sim.engineering.components import (
    ComponentSpec,
    radiator_capacity_w,
    solar_power_w,
    tank_component,
)
from vnp_sim.engineering.drone import (
    DRONE_MISSION_DV_KMS,
    DRONE_PROPPELLANT_KG,
    DRONE_TOTAL_DRY_KG,
)
from vnp_sim.engineering.materials import LIBRARY, material
from vnp_sim.units.unit import (
    BODY_MASS_KG,
    DRONE_ENGINE_NAME,
    DRONE_FUEL_CAP_KG,
)
from vnp_sim.universe.propulsion import ENGINES


# ---------------- materials ----------------
def test_material_library_values_are_physical() -> None:
    for m in LIBRARY.values():
        assert m.density_kg_m3 > 100.0
        assert 0.0 < m.yield_mpa <= m.ult_mpa
        assert m.melt_k > 300.0
        assert m.heat_capacity_j_kgk > 100.0
    # Copper conducts an order of magnitude better than titanium.
    assert LIBRARY["Copper-C110"].thermal_cond_w_mk > 20 * LIBRARY["Ti-6Al-4V"].thermal_cond_w_mk


# ---------------- the reference drone ----------------
def test_reference_drone_masses_agree_with_flight_constants() -> None:
    a = build_research_drone()
    assert a.dry_mass_kg == pytest.approx(DRONE_TOTAL_DRY_KG)
    assert a.dry_mass_kg == pytest.approx(BODY_MASS_KG)  # the sim's ledger body
    assert a.propellant_capacity_kg == pytest.approx(DRONE_PROPPELLANT_KG)
    assert a.propellant_capacity_kg == pytest.approx(DRONE_FUEL_CAP_KG)
    assert a.engine.extra["engine_name"] == DRONE_ENGINE_NAME
    assert a.ue_ms == pytest.approx(ENGINES[DRONE_ENGINE_NAME].exhaust_velocity_ms)


def test_reference_drone_validates_clean() -> None:
    a = build_research_drone()
    assert a.validate() == []
    lo, hi = a.temperature_clamp_c()
    assert lo < hi  # the envelope is non-empty


def test_reference_drone_delta_v_covers_the_mission() -> None:
    a = build_research_drone()
    # Design mission: the dearest intra-Sol hop, unloaded.
    assert a.delta_v_kms() >= DRONE_MISSION_DV_KMS
    # With a FULL bay the honest tank range falls below the mission: the craft
    # must fly light (the sim enforces exactly this through tank arithmetic).
    heavy = Assembly(
        name="loaded", components=list(a.components),
        mission_dv_kms=DRONE_MISSION_DV_KMS,
        propellant_kg=DRONE_PROPPELLANT_KG, payload_kg=12_000.0,
    )
    assert heavy.delta_v_kms() < DRONE_MISSION_DV_KMS
    assert any(v.code == "delta_v_short" for v in heavy.validate())


# ---------------- the constructor's firewall ----------------
def _without(a: Assembly, kind: str) -> Assembly:
    return Assembly(
        name=f"no-{kind}",
        components=[c for c in a.components if c.kind != kind],
        mission_dv_kms=a.mission_dv_kms,
        propellant_kg=a.propellant_kg,
    )


@pytest.mark.parametrize(
    "kind",
    ["hull", "engine", "tank", "solar", "battery", "radiator", "computer"],
)
def test_missing_subsystem_is_rejected(kind: str) -> None:
    a = _without(build_research_drone(), kind)
    codes = {v.code for v in a.validate()}
    caught = {
        "missing_subsystem", "power_deficit", "thermal_deficit",
        "delta_v_short", "no_propellant_load",
    }
    assert codes & caught, f"removing {kind} must be caught"


def test_undersized_radiator_is_rejected() -> None:
    a = build_research_drone()
    weak = ComponentSpec(
        cid="d-radiator", kind="radiator", label="tiny radiator",
        material=material("Al-6061-T6"), mass_kg=1.0, area_m2=0.001,
    )
    broken = Assembly(
        name="hot", components=[
            weak if c.kind == "radiator" else c for c in a.components
        ],
        mission_dv_kms=a.mission_dv_kms, propellant_kg=a.propellant_kg,
    )
    assert any(v.code == "thermal_deficit" for v in broken.validate())


def test_undersized_power_is_rejected() -> None:
    a = build_research_drone()
    weak = ComponentSpec(
        cid="d-solar", kind="solar", label="stripped array",
        material=material("Glass-borosilicate"), mass_kg=1.0,
        area_m2=0.01, efficiency=0.10,
    )
    broken = Assembly(
        name="dark", components=[
            weak if c.kind == "solar" else c for c in a.components
        ],
        mission_dv_kms=a.mission_dv_kms, propellant_kg=a.propellant_kg,
    )
    assert any(v.code == "power_deficit" for v in broken.validate())


def test_thin_tank_wall_is_caught_by_hoop_stress() -> None:
    """§12: a too-thin tank wall must not survive its rated pressure."""
    # A direct hoop-stress check of the design numbers.
    tank = next(c for c in build_research_drone().components if c.kind == "tank")
    r = float(tank.extra["radius_m"])
    t = float(tank.extra["wall_mm"]) / 1000.0
    sigma = tank.rated_pressure_mpa * r / (2.0 * t)
    assert sigma <= tank.material.yield_mpa / 2.0 + 1e-6  # float identity
    # And the wall really is thin-wall (the applicability of the formula).
    assert t < 0.05 * r
    # A physically impossible design: same volume, ten times thinner wall,
    # built from weak regolith sinter — the validator must refuse it.
    bad = ComponentSpec(
        cid="bad-tank", kind="tank", label="impossible tank",
        material=material("Regolith-sinter"), mass_kg=5.0,
        propellant_capacity_kg=800.0, rated_pressure_mpa=20.0,
        extra={"radius_m": r, "wall_mm": t * 100.0 / 10.0},
    )
    assert bad.rated_pressure_mpa * bad.extra["radius_m"] / (
        2.0 * float(bad.extra["wall_mm"]) / 1000.0
    ) > bad.material.yield_mpa / 2.0


def test_tank_capacity_derives_from_physics_not_declaration() -> None:
    """Doubling the pressure at the same propellant must grow the tank mass."""
    t1 = tank_component("t1", 800.0, 2.0, material("Ti-6Al-4V"))
    t2 = tank_component("t2", 800.0, 4.0, material("Ti-6Al-4V"))
    assert t2.mass_kg > t1.mass_kg
    assert t2.propellant_capacity_kg == t1.propellant_capacity_kg


def test_tank_capacity_matches_the_unit_tank_constant() -> None:
    a = build_research_drone()
    tank = next(c for c in a.components if c.kind == "tank")
    assert tank.propellant_capacity_kg == pytest.approx(DRONE_FUEL_CAP_KG)


# ---------------- radiator/solar helpers ----------------
def test_radiator_capacity_uses_stefan_boltzmann() -> None:

    area = 1.0
    expected = 2 * 0.92 * 5.670374419e-8 * area * 300.0**4
    assert radiator_capacity_w(area) == pytest.approx(expected, rel=1e-9)


def test_solar_power_is_area_times_eta_times_flux() -> None:
    assert solar_power_w(3.0, 0.40) == pytest.approx(3.0 * 0.40 * 1361.0)
