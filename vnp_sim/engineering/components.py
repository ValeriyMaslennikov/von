"""Component catalog (PHYS stage 2, owner instruction §3-§4).

A component is a DESIGN RECORD: kind, material, measured mass, power/heat
budget, temperature limits and its functional parameters (thrust, tank volume,
radiator area...). Functional parameters DERIVE from physics where it makes
sense (tank wall from hoop stress, radiator from Stefan-Boltzmann) — the
constructor can then detect impossible designs instead of trusting declared
masses (§12: "слишком тонкая стенка бака не должна выдерживать давление").

Engines are NOT redeclared here: the component wraps propulsion.Engine, the
single source of the drive roster (no duplicated families).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from vnp_sim.core.si import SIGMA
from vnp_sim.engineering.materials import Material, material
from vnp_sim.universe.propulsion import ENGINES, Engine

Kind = Literal[
    "hull", "engine", "tank", "solar", "battery", "radiator", "computer",
    "drill", "manipulator", "cargo", "payload", "antenna", "sensor",
    "heatshield", "furnace", "machine", "printer",
]

# Design margins (engineering practice, class-B constants).
FOS_STRUCTURAL = 2.0  # factor of safety on yield for pressure walls
RAD_TEMP_K = 300.0  # radiator working temperature for sizing (27 C)
RAD_EMISSIVITY = 0.92
TANK_FILL_DENSITY_KG_M3 = 1000.0  # storable propellant, water-like (class-C)
TANK_FEED_FACTOR = 1.75  # wall + insulation + feeds over the bare shell


@dataclass(frozen=True)
class ComponentSpec:
    """One buildable component with the characteristics that affect behaviour."""

    cid: str
    kind: Kind
    label: str
    material: Material
    mass_kg: float
    power_draw_w: float = 0.0  # electrical, continuous during duty
    heat_w: float = 0.0  # waste heat to be removed by radiators
    temp_min_c: float = -120.0
    temp_max_c: float = 120.0
    # Functional parameters (only the ones the kind needs):
    thrust_n: float = 0.0  # engine
    exhaust_velocity_ms: float = 0.0  # engine
    propellant_capacity_kg: float = 0.0  # tank
    rated_pressure_mpa: float = 0.0  # tank
    area_m2: float = 0.0  # solar / radiator
    efficiency: float = 0.0  # solar eta
    capacity_kwh: float = 0.0  # battery
    cargo_cap_kg: float = 0.0  # cargo bay
    extra: dict = field(default_factory=dict)


def engine_component(
    cid: str, engine_name: str, mass_kg: float, stage_index: int | None = None
) -> ComponentSpec:
    """Wrap a propulsion-roster engine as a buildable component (no re-declaration).

    `stage_index` (Э3) attributes the module to one stack stage: the assembly
    validator groups engine components by it (one family per stage; different
    stages may differ). None = the legacy unattributed component.
    """
    eng: Engine = ENGINES[engine_name]
    extra: dict = {"engine_name": eng.name, "rated_burn_s": eng.rated_burn_s}
    if stage_index is not None:
        extra["stage_index"] = int(stage_index)
    return ComponentSpec(
        cid=cid,
        kind="engine",
        label=f"engine {eng.label}",
        material=material("SiC-ceramic"),
        mass_kg=mass_kg,
        power_draw_w=250.0,  # pumps/ignition avionics
        heat_w=180.0,
        temp_min_c=-60.0,
        temp_max_c=900.0,  # hot section; the bus stays far cooler
        thrust_n=eng.thrust_n,
        exhaust_velocity_ms=eng.exhaust_velocity_ms,
        # PHASE 5 (vehicle.py): the drive's design life rides with the
        # component -- ONE source of truth (the propulsion roster's
        # rated_burn_s); the hierarchy's life check consumes it.
        extra=extra,
    )


def tank_component(
    cid: str,
    propellant_kg: float,
    rated_pressure_mpa: float,
    mat: Material,
    feed_factor: float = TANK_FEED_FACTOR,
) -> ComponentSpec:
    """A spherical pressure vessel sized from physics (owner instruction §12).

    Wall thickness from the hoop stress of a thin-wall sphere,
        sigma = p * r / (2 t)  <=  yield / FOS,
    then the shell volume * density gives the bare wall mass; the feed factor
    covers insulation, baffles and plumbing. Applicability: thin wall (t << r),
    storable propellant near room temperature — true for this design space.
    """
    volume_m3 = propellant_kg / TANK_FILL_DENSITY_KG_M3
    radius_m = (3.0 * volume_m3 / (4.0 * math.pi)) ** (1.0 / 3.0)
    sigma_allow_mpa = mat.yield_mpa / FOS_STRUCTURAL
    t_m = rated_pressure_mpa * 1e6 * radius_m / (2.0 * sigma_allow_mpa * 1e6)
    shell_m3 = 4.0 * math.pi * radius_m * radius_m * t_m
    mass_kg = shell_m3 * mat.density_kg_m3 * feed_factor
    return ComponentSpec(
        cid=cid,
        kind="tank",
        label=f"tank {propellant_kg:.0f} kg @ {rated_pressure_mpa:.1f} MPa ({mat.name})",
        material=mat,
        mass_kg=mass_kg,
        temp_min_c=-80.0,
        temp_max_c=80.0,
        propellant_capacity_kg=propellant_kg,
        rated_pressure_mpa=rated_pressure_mpa,
        extra={"radius_m": radius_m, "wall_mm": t_m * 1000.0},
    )


def solar_component(cid: str, area_m2: float, eta: float, mass_kg: float) -> ComponentSpec:
    return ComponentSpec(
        cid=cid,
        kind="solar",
        label=f"solar array {area_m2:.1f} m2 (eta {eta:.2f})",
        material=material("Glass-borosilicate"),
        mass_kg=mass_kg,
        area_m2=area_m2,
        efficiency=eta,
        temp_min_c=-120.0,
        temp_max_c=110.0,
    )


def battery_component(cid: str, capacity_kwh: float, mass_kg: float) -> ComponentSpec:
    return ComponentSpec(
        cid=cid,
        kind="battery",
        label=f"battery {capacity_kwh:.0f} kWh",
        material=material("PEEK-polymer"),
        mass_kg=mass_kg,
        power_draw_w=0.0,
        heat_w=8.0,  # charge/discharge losses at average duty
        capacity_kwh=capacity_kwh,
        temp_min_c=-20.0,
        temp_max_c=45.0,
    )


def radiator_component(cid: str, area_m2: float, mass_kg: float) -> ComponentSpec:
    return ComponentSpec(
        cid=cid,
        kind="radiator",
        label=f"radiator {area_m2:.1f} m2 @ {RAD_TEMP_K:.0f} K",
        material=material("Al-6061-T6"),
        mass_kg=mass_kg,
        area_m2=area_m2,
        temp_min_c=-120.0,
        temp_max_c=60.0,
    )


def antenna_component(cid: str, mass_kg: float, gain_dbi: float = 6.0) -> ComponentSpec:
    """Comms antenna (PHYS stage 2 cont., §3.6): the dispatch/telemetry link.

    A craft that must talk to its bus/fleet (rover dispatch, drone_send) needs
    one; the validator enforces it via `extra_checks["comms"]`.
    """
    return ComponentSpec(
        cid=cid,
        kind="antenna",
        label=f"antenna {gain_dbi:.0f} dBi",
        material=material("PEEK-polymer"),
        mass_kg=mass_kg,
        power_draw_w=8.0,
        heat_w=5.0,
        temp_min_c=-40.0,
        temp_max_c=85.0,
        extra={"gain_dbi": gain_dbi},
    )


def star_tracker_component(cid: str, mass_kg: float) -> ComponentSpec:
    """Star tracker (§3.5): optical navigation for interstellar missions.

    Required (validator, `extra_checks["interstellar"]`) when the mission dv
    leaves the home system: dead-reckoning over light-years is not navigation.
    """
    return ComponentSpec(
        cid=cid,
        kind="sensor",
        label="star tracker",
        material=material("Glass-borosilicate"),
        mass_kg=mass_kg,
        power_draw_w=5.0,
        heat_w=3.0,
        temp_min_c=-30.0,
        temp_max_c=50.0,
    )


def heat_shield_component(cid: str, mass_kg: float) -> ComponentSpec:
    """Entry/landing heat protection (§3.1 теплозащита).

    Required (validator, `extra_checks["landing"]`) for craft whose mission
    ends on a surface: the landing-burn soak and the pad environment must not
    reach the pressure vessel. SiC face + insulator backing.
    """
    return ComponentSpec(
        cid=cid,
        kind="heatshield",
        label="heat shield (SiC face)",
        material=material("SiC-ceramic"),
        mass_kg=mass_kg,
        temp_min_c=-100.0,
        temp_max_c=1_600.0,
    )


def radiator_capacity_w(area_m2: float, temp_k: float = RAD_TEMP_K) -> float:
    """Stefan-Boltzmann rejection of a both-sided panel (class-B)."""
    return (
        2.0 * RAD_EMISSIVITY * SIGMA * area_m2 * temp_k**4
    )  # SIGMA imported from core/si.py (single home, cleanup 2026-12-17)


def solar_power_w(area_m2: float, eta: float, flux_w_m2: float = 1361.0) -> float:
    """Photovoltaic input at 1 AU (class-B; callers scale flux by distance)."""
    return area_m2 * eta * flux_w_m2
