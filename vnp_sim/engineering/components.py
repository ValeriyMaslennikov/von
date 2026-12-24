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
    "heatshield", "furnace", "machine", "printer", "cryo-cooler",
]

# Design margins (engineering practice, class-B constants).
FOS_STRUCTURAL = 2.0  # factor of safety on yield for pressure walls
RAD_TEMP_K = 300.0  # radiator working temperature for sizing (27 C)
RAD_EMISSIVITY = 0.92
TANK_FILL_DENSITY_KG_M3 = 1000.0  # storable propellant, water-like (class-C)
TANK_FEED_FACTOR = 1.75  # wall + insulation + feeds over the bare shell


# --- V-17 (TZ-PHYSICAL-ENGINEERING-REALISM §9.2, cycle 2 2026-12-29) --------
# The per-reagent storage table: ONE density and ONE storage pressure per
# propellant substance, all sourced (the bibliography is the master doc
# §8). The historical global TANK_FILL_DENSITY_KG_M3 stays as the
# "storable" degenerate case -- every tank_component call without an
# explicit reagent is byte-identical to the pre-slice formula (the
# uniform stacks, every existing design, every pickle).
@dataclass(frozen=True)
class Reagent:
    """One propellant substance as stored aboard (density + ullage/SCD)."""

    name: str
    density_kg_m3: float
    storage_pressure_mpa: float
    cryo: bool
    note: str


REAGENTS: dict[str, Reagent] = {
    # The historical class-C model: water-like storables near room
    # temperature at 2.0 MPa (PROBE_TANK_PRESSURE_MPA). The DEFAULT for
    # every tank that does not name a substance.
    "storable": Reagent(
        "storable", 1000.0, 2.0, False,
        "the historical water-like class-C default (bit-identical path)",
    ),
    # Liquid hydrogen: 71 kg/m3 [Class-A band]; the S-IVB/ET/Centaur
    # cryo ullage band ~0.25 MPa. The flown shell band bounds the model
    # (shell <= 15% of propellant mass -- pinned in tests/test_reagent_tanks).
    "LH2": Reagent(
        "LH2", 71.0, 0.25, True,
        "LH2 71 kg/m3, S-IVB/ET/Centaur ullage ~0.25 MPa (master doc §8)",
    ),
    # Liquid oxygen: 1141 kg/m3 [Class-A]; the same cryo ullage band.
    "LOX": Reagent(
        "LOX", 1141.0, 0.25, True,
        "LOX 1141 kg/m3, the same cryo ullage band (master doc §8)",
    ),
    # Xenon: the DENSITY from the BUILT Psyche xenon tank-1 (1773 kg/m3,
    # AIAA 2021-3427 [10]); the PRESSURE from the Titan Explorer
    # supercritical design point (2000 psia = 13.79 MPa @ 295 K, NTRS
    # 20050212185 [11]). Both sit inside the registered flight band
    # (1600-2000 kg/m3 at SCD 8-20 MPa) -- two sourced anchors, one
    # honest design point each.
    "xenon": Reagent(
        "xenon", 1773.0, 13.79, False,
        "Psyche tank-1 density [10] x Titan Explorer SCD pressure [11]",
    ),
}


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
    reagent: str | None = None,
) -> ComponentSpec:
    """A spherical pressure vessel sized from physics (owner instruction §12).

    Wall thickness from the hoop stress of a thin-wall sphere,
        sigma = p * r / (2 t)  <=  yield / FOS,
    then the shell volume * density gives the bare wall mass; the feed factor
    covers insulation, baffles and plumbing. Applicability: thin wall (t << r),
    storable propellant near room temperature — true for this design space.

    V-17 (TZ-PHYSICAL-ENGINEERING-REALISM §9.2, cycle 2 2026-12-29): a named
    `reagent` sizes the tank on the SUBSTANCE's real storage density and
    pressure (REAGENTS above, all sourced) — LH2 at 71 kg/m3 needs ~14x the
    volume the old water-like 1000 kg/m3 assumed, and the cryo shell honestly
    grows toward the flown S-IVB/ET/Centaur band (<= 15% of the propellant
    mass, pinned). `reagent=None` (default) keeps the EXACT historical
    formula — the 1000 kg/m3 water-like model, the given pressure, the same
    label — byte-identical for every existing caller, design and pickle. A
    `rated_pressure_mpa <= 0.0` together with a reagent reads the reagent's
    own storage pressure from the table.
    """
    density = TANK_FILL_DENSITY_KG_M3
    label_reagent = ""
    if reagent is not None:
        spec = REAGENTS[reagent]
        density = spec.density_kg_m3
        label_reagent = f", {spec.name} @ {spec.density_kg_m3:.0f} kg/m3"
        if rated_pressure_mpa <= 0.0:
            rated_pressure_mpa = spec.storage_pressure_mpa
    volume_m3 = propellant_kg / density
    radius_m = (3.0 * volume_m3 / (4.0 * math.pi)) ** (1.0 / 3.0)
    sigma_allow_mpa = mat.yield_mpa / FOS_STRUCTURAL
    t_m = rated_pressure_mpa * 1e6 * radius_m / (2.0 * sigma_allow_mpa * 1e6)
    shell_m3 = 4.0 * math.pi * radius_m * radius_m * t_m
    mass_kg = shell_m3 * mat.density_kg_m3 * feed_factor
    return ComponentSpec(
        cid=cid,
        kind="tank",
        label=(
            f"tank {propellant_kg:.0f} kg @ {rated_pressure_mpa:.1f} MPa"
            f" ({mat.name}){label_reagent}"
        ),
        material=mat,
        mass_kg=mass_kg,
        temp_min_c=-80.0,
        temp_max_c=80.0,
        propellant_capacity_kg=propellant_kg,
        rated_pressure_mpa=rated_pressure_mpa,
        extra={
            "radius_m": radius_m,
            "wall_mm": t_m * 1000.0,
            "reagent": reagent or "storable",
            "volume_m3": volume_m3,
        },
    )


# --- B-7 (TZ-CORE-1-VARIANT-B §11 п.1-3, cycle 9 2026-12-38) ----------------
# The EXPLICIT cross_feed manifold (§4): inter-stage propellant lines +
# pump. Anchors -- the flown Shuttle ET LOX feedline (17-inch diameter
# carrying 75,800 kg/min, a ~70 ft run against the ET's 8.4 m LOX tank;
# Wikipedia "Space Shuttle external tank", NASA-Klass ET fact sheet):
CROSSFEED_DESIGN_FLUX_KG_M2_S = 8630.0  # the flown design flux: 1263.3 kg/s
#   through pi/4*0.4318^2 m2 of the ET feed line [Class-A-derived]
CROSSFEED_LINE_TANK_D = 2.54  # the same line runs 21.336 m against the
#   ET's 8.4 m LOX tank: the coaxial run per tank diameter [Class-B]
CROSSFEED_PUMP_ETA = 0.5  # [Class-B] conservative centrifugal cryo
#   transfer-pump efficiency (registered; the band of real units)
CROSSFEED_TRANSFER_LOSS = 0.02  # §4: 2% of every moved kilogram vents
#   through the manifold (class-B, registered by the TZ itself)


def crossfeed_segment_mass(
    family: str,
    engines_n: int,
    reagent: str,
    cap_kg: float,
    mat: Material,
) -> float:
    """One coaxial pair (donor j -> j+1) feed line + its valve run, kg.

    The line must carry its DONOR stage's rated burn flow (the biggest
    flow the hardware class ever carries in flight -- exactly what the ET
    feedline was sized for): `mdot = thrust_n*n/ue_ms` from the propulsion
    roster (one source of numbers). Diameter at the flown design flux:
    `D = sqrt(4*mdot/(pi*J))`. Wall from the thin-wall CYLINDER hoop
    (the formulas-doc amendment, §11 п.2: a pipe's hoop `sigma = p*r/t`
    is twice the sphere's -- the honest wall is `t = p*r/(sigma/FOS)`),
    at the donor's REAGENTS storage pressure, in the design's catalog
    tank metal. Length: the coaxial run per the donor tank's own sphere
    diameter (`V = cap/rho -> D = 2*(3V/4pi)^(1/3)`). The same
    TANK_FEED_FACTOR engineering margin family as the tanks covers the
    fittings/insulation (one constant, one place, re-applied and
    registered). A pair donor prices on its PRIMARY substance (the
    pair rides one manifold -- registered class-C simplification).
    """
    eng = ENGINES[family]
    mdot_kg_s = eng.thrust_n * max(1, int(engines_n)) / eng.exhaust_velocity_ms
    spec = REAGENTS[reagent or "storable"]
    d_line = math.sqrt(4.0 * mdot_kg_s / (math.pi * CROSSFEED_DESIGN_FLUX_KG_M2_S))
    sigma_allow_mpa = mat.yield_mpa / FOS_STRUCTURAL
    t_m = spec.storage_pressure_mpa * 1e6 * (d_line / 2.0) / (sigma_allow_mpa * 1e6)
    radius_tank_m = (3.0 * (cap_kg / spec.density_kg_m3) / (4.0 * math.pi)) ** (1.0 / 3.0)
    length_m = CROSSFEED_LINE_TANK_D * 2.0 * radius_tank_m
    wall_m3 = math.pi * d_line * t_m * length_m
    return wall_m3 * mat.density_kg_m3 * TANK_FEED_FACTOR


def crossfeed_kit(
    families: tuple[str, ...],
    engines_n: int,
    kinds: tuple[str, ...],
    caps_kg: tuple[float, ...],
    mat: Material,
    bus_kw: float,
) -> tuple[list[float], float]:
    """The whole manifold: per-pair segment masses + the pump mass.

    Segments: one per adjacent attached pair, donor j = the LOWER stage
    (bottom->up coaxial stack, §4). The pump: rated at the ship's own bus
    (it cannot push more than the switchgear routes; a legacy unrated bus
    pays the smallest real band floor -- class-C, registered), mass at
    the SAME specific mass as the p-pmad switchgear (BUS_KG_PER_KW --
    the power-hardware precedent; no new constant). Pure arithmetic,
    zero RNG.
    """
    n = len(families)
    segments: list[float] = []
    for j in range(max(0, n - 1)):
        kind = kinds[j] if j < len(kinds) else "storable"
        cap = caps_kg[j] if j < len(caps_kg) else 0.0
        segments.append(
            crossfeed_segment_mass(families[j], engines_n, kind, cap, mat)
        )
    # The pump cannot push more than the switchgear routes, and never
    # less than the smallest real bus the catalog flies (BUS_KW_MIN --
    # a pump plugged into a smaller bus is a fiction; class-C floor,
    # registered). One source: the band constants live in genome.py.
    from vnp_sim.universe.genome import BUS_KW_MAX, BUS_KW_MIN

    rating_kw = min(BUS_KW_MAX, max(BUS_KW_MIN, float(bus_kw)))
    pump_kg = rating_kw * _crossfeed_pump_kg_per_kw()
    return segments, pump_kg


def _crossfeed_pump_kg_per_kw() -> float:
    """The pump rides the PMAD specific-mass precedent (one import, no
    duplication -- probe.py owns the constant; a local import keeps the
    module import order clean)."""
    from vnp_sim.engineering.probe import BUS_KG_PER_KW

    return BUS_KG_PER_KW


def crossfeed_component(
    families: tuple[str, ...],
    engines_n: int,
    kinds: tuple[str, ...],
    caps_kg: tuple[float, ...],
    mat: Material,
    bus_kw: float,
) -> ComponentSpec:
    """The p-crossfeed blueprint component (kind="machine"): the whole
    manifold as ONE buildable -- segments + pump, per §11 п.4. Printed
    ONLY on a designed genome that declares the hardware; its mass is
    the SAME number stage_structures charges into the stage weights
    (this helper is the one source -- probe.py and stages.py import,
    never re-derive)."""
    segments, pump_kg = crossfeed_kit(families, engines_n, kinds, caps_kg, mat, bus_kw)
    total = sum(segments) + pump_kg
    return ComponentSpec(
        cid="p-crossfeed",
        kind="machine",
        label=(
            "cross-feed manifold: "
            f"{len(segments)} inter-stage line(s) + transfer pump"
        ),
        material=mat,
        mass_kg=total,
        # The pump's instantaneous draw rides the chain window at runtime
        # (chain_budget_kg); the switchgear loss itself is inside the
        # conservative rates (class-B, the p-pmad pattern).
        power_draw_w=0.0,
        heat_w=0.0,
        temp_min_c=-120.0,
        temp_max_c=120.0,
        extra={
            "segments_kg": segments,
            "pump_kg": pump_kg,
            "pairs": len(segments),
        },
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


def cryo_cooler_component(
    cid: str, lift_w: float = 20.0, mass_kg: float = 88.0
) -> ComponentSpec:
    """The 20-K ZBO cryocooler block (N46, canon §17.2 -- Direction D-1).

    A reverse turbo-Brayton flight-class unit that lifts ``lift_w`` of heat
    at the LH2 saturation temperature so a cryo tank can hold zero boil-off
    against its own ingress. Class-B design points: the LIFT is the NASA
    20-W-at-20-K development unit [25 NTRS 20220009350]; the MASS is the
    Hill 2007 optimized flight turbo-Brayton [22, canon §14.6's own
    "61 W/W, 88 kg" point]; the RATED DRAW is NOT a literal here -- it
    derives from the cryo home's own COP school
    (``zbo_watts(lift_w, LH2_TSAT_K)`` ~= 1198.1 W at 20.3 K, the canon's
    59.9 W/W band), so a future T_hot/COP refinement moves the draw with it
    and no second literal can drift. ``heat_w`` is 0.0 by DESIGN: the
    cooler's warm side is not a static assembly member -- its ~1.2 kW ends
    up in the craft's LIVE bus node while the machine runs (the runtime
    injection, canon §17.5), and booking it statically would double-count.
    The temp band is the compressor/brake side (class-C), not the 20-K end.
    """
    # Lazy import: the cryo home imports THIS module (REAGENTS) at module
    # level, so the draw derivation must not add a cycle (the same seam the
    # universe kernel uses).
    from vnp_sim.engineering.cryo import LH2_TSAT_K, zbo_watts

    return ComponentSpec(
        cid=cid,
        kind="cryo-cooler",
        label="20 K ZBO cryocooler (turbo-Brayton)",
        material=material("Ti-6Al-4V"),
        mass_kg=mass_kg,
        power_draw_w=zbo_watts(float(lift_w), LH2_TSAT_K),
        heat_w=0.0,
        temp_min_c=-40.0,
        temp_max_c=60.0,
        extra={"lift_w": float(lift_w), "t_sat_k": LH2_TSAT_K},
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
