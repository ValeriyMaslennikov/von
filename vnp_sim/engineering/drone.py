"""The reference industrial rover as an ENGINEERED BUILD (PHYS stage 2 + 2026-12-04 tonnage rework).

This is the design document of the craft that `units.unit` flies: hull, engine
(wrapped from the propulsion roster — one source), a tank sized from hoop
stress, power plant, thermal control, tools. Its dry mass MUST equal
units.unit.BODY_MASS_KG (6000 kg) and its tank capacity MUST equal
DRONE_FUEL_CAP_KG (24000 kg) — tests pin the equality, so a design change and a
sim-constant change cannot silently drift apart.

Owner directive 2026-12-04: the rover is the WORKING COMPLEMENT of a >=100 t
von Neumann probe, not a toy scout — an industrial 6 t miner (drill head,
manipulator, 12 t ore bay: the mothership refuels ~650 t per cycle, so a
wheelbarrow-scale rover would bottleneck the whole economy). The craft is
carried ABOARD the mothership as part of its dry mass (engineering/probe.py
books it as a component) and rolls off on landing.

Mass budget: components are sized first (tank from physics, payloads by role),
and the hull frame closes the budget — the standard mass-margin allocation
practice. The frame is the flexible element, not the physics.
"""

from __future__ import annotations

from vnp_sim.engineering.assembly import Assembly
from vnp_sim.engineering.components import (
    ComponentSpec,
    antenna_component,
    battery_component,
    cryo_cooler_component,
    engine_component,
    heat_shield_component,
    radiator_component,
    solar_component,
    tank_component,
)
from vnp_sim.engineering.materials import material
from vnp_sim.universe.propulsion import family_legal_kinds

# The design targets (single source of truth for the drone craft).
# PHASE 3-D (TZ-MULTISTAGE-TECH Э7, owner directive «существующие
# технологии»): the rover flies nuclear-thermal (TRL 6), never a study drive.
# V-12 (TZ-PHYSICAL-ENGINEERING-REALISM §9.3, D-9, cycle 2 2026-12-29):
# the rover's drive is PEWEE -- the small-class NTR that actually ran
# (111 kN / Isp 845 s / 40 min forced mode) -- NOT the ship-scale NERVA
# quad pod (4.44 MN) the 1.6 t component previously commanded. The
# honest single-stage range: ue*ln((dry+prop)/dry) =
# 8.28662*ln(30000/6000) = 13.34 km/s (class req): close planet pairs at
# small g still fly; Mars-class g (3.71) refuses the LIFT (TWR < 1) and
# the dearest Hohmann pairs (30-50 km/s) refuse on range -- those
# consequences are the point of the realism slice, not a regression.
# The old 46.2 km/s requirement existed only because the drone flew the
# Orion pulse STUDY (TRL 3) -- hardware the starting fleet never owned.
DRONE_MISSION_DV_KMS = 13.3
DRONE_PROPPELLANT_KG = 24_000.0
DRONE_TOTAL_DRY_KG = 6_000.0  # == units.unit.BODY_MASS_KG
DRONE_ENGINE_FAMILY = "nuclear-thermal"  # the family the tech ladders rank
# V-12: the rover's OWN roster row -- Pewee (see propulsion.py for the
# sourced numbers and the class-B component mass).
DRONE_ENGINE_NAME = "ntp-pewee"
# B-11 (TZ-CORE-1-VARIANT-B §15, night 40): the rover's TANK SUBSTANCE --
# the catalog projection of the rover's OWN roster row (the first declared
# reagent kind; Pewee's "LH2" -> "LH2", degenerating to "storable" if a row
# ever declares none). ONE source with the engine: the row changes, the
# tank kind follows. The rover fuel seams (the deploy grant, the recall
# pump-back) and the onboard synthesis (world/state.py _tick_refuel) all
# read THIS name -- no hardcoded "LH2" anywhere else.
DRONE_TANK_KIND = next(
    (
        kind
        for kind in family_legal_kinds(DRONE_ENGINE_NAME)
        if kind != "storable"
    ),
    "storable",
)

# --- N46 (Direction D-1, canon §17.2): the DESIGNED ZBO cooler block --------
# Class-B design points: the LIFT is the NASA 20-W-at-20-K reverse
# turbo-Brayton development unit [25 NTRS 20220009350]; the MASS is the
# Hill 2007 optimized flight turbo-Brayton [22] -- the canon §14.6 point
# the ship-side ZBO already cites ("61 W/W, 88 kg, 23% Carnot"). The RATED
# DRAW carries NO literal anywhere in the project: it derives from the cryo
# home's own COP school (zbo_watts(lift, LH2_TSAT_K) ~= 1198.1 W). One block
# per rover: DRONE_ZBO_MAX -- the frame budget and the craft's own power
# book honestly carry one; a second needs the energy book redone (canon
# §17.10, a registered leftover).
DRONE_ZBO_LIFT_W = 20.0  # [25] 20 W of heat lifted at 20 K
DRONE_ZBO_MASS_KG = 88.0  # [22] the flight turbo-Brayton unit mass
DRONE_ZBO_MAX = 1  # one block: the frame and the pack carry one honestly


def build_research_drone(zbo_coolers: int = 0) -> Assembly:
    """The standard industrial rover: mine, refuel, hop between planets.

    N46 (Direction D-1, canon §17.3): `zbo_coolers` opts the build into a
    DESIGNED cryo-cooler block (the 20-K ZBO unit, canon §17.2) -- the
    hardware the pre-slice tank could only vent passively without (canon
    §15.3's dated amendment: the battery never powers boil-off UNTIL a
    cooler component exists in the build; this is that component). The
    block rides INSIDE the pinned 6000 kg budget -- the hull frame is the
    flexible element of the mass-margin allocation practice (module
    docstring) -- so the ship's rover-complement book (6000/rover), the
    fabricator's price (DRONE_TOTAL_DRY_KG x loss) and every legacy number
    stay byte-identical: the default 0 books NO cooler and the reference
    assembly is bit-for-bit the pre-slice build. The clamp is the
    drop_tanks idiom: below 0 reads 0, above DRONE_ZBO_MAX reads
    DRONE_ZBO_MAX, the build never raises on it.

    PHYS stage 2 cont.: the mission is declared (`extra_checks`) and the
    validator enforces its component pairings -- landing demands a heat
    shield, fleet comms demand an antenna. The hull frame still closes the
    mass budget, so the pinned 6000 kg dry mass holds.

    V-17 + V-12 (cycle 2 2026-12-29): the tank is sized on the reagent
    table -- the rover's propellant is LH2 (the NTR working fluid), so
    the honest storage density is 71 kg/m3 at the 0.25 MPa cryo ullage
    band, NOT the water-like 1000 kg/m3: the 24 t pool honestly needs a
    ~338 m3 sphere (~4.3 m radius). The old DRONE_TANK_PRESSURE_MPA
    constant is gone -- the storage pressure now comes from the single
    REAGENTS source (components.py), like the density. The drive
    component is the Pewee row's class-B mass (760 kg, the jet-power
    kg/MW of the catalog's own NERVA block -- propulsion.py docstring).
    """
    tank = tank_component(
        "d-tank", DRONE_PROPPELLANT_KG, 0.0,
        material("Ti-6Al-4V"), reagent="LH2",
    )
    fixed: list[ComponentSpec] = [
        engine_component("d-engine", DRONE_ENGINE_NAME, 760.0),
        tank,
        solar_component("d-solar", 24.0, 0.40, 100.0),
        battery_component("d-battery", 120.0, 300.0),
        radiator_component("d-radiator", 10.0, 200.0),
        antenna_component("d-antenna", 20.0),
        heat_shield_component("d-shield", 160.0),
        ComponentSpec(
            cid="d-computer", kind="computer", label="avionics + fault management",
            material=material("SiC-ceramic"), mass_kg=50.0,
            power_draw_w=300.0, heat_w=300.0, temp_min_c=-40.0, temp_max_c=85.0,
        ),
        ComponentSpec(
            cid="d-drill", kind="drill", label="industrial mining drill head",
            material=material("SiC-ceramic"), mass_kg=500.0,
            power_draw_w=3_600.0, heat_w=400.0, temp_min_c=-60.0, temp_max_c=120.0,
        ),
        ComponentSpec(
            cid="d-manip", kind="manipulator", label="6-DOF industrial manipulator",
            material=material("Steel-304"), mass_kg=400.0,
            power_draw_w=2_400.0, heat_w=160.0, temp_min_c=-60.0, temp_max_c=100.0,
        ),
        ComponentSpec(
            cid="d-cargo", kind="cargo", label="ore bay 12000 kg",
            material=material("Al-6061-T6"), mass_kg=440.0, cargo_cap_kg=12_000.0,
        ),
    ]
    # N46 (canon §17.3): the opt-in ZBO block joins the fixed list AFTER the
    # legacy members; the hull pin is bit-exact (the cooler's 88.0 kg is
    # dyadic -- the frame closes hull(0) - 88.0 to the last ulp).
    n_coolers_n46 = max(0, min(DRONE_ZBO_MAX, int(zbo_coolers)))
    for _i_n46 in range(n_coolers_n46):
        fixed.append(
            cryo_cooler_component(
                f"d-zbo-cooler-{_i_n46 + 1}",
                lift_w=DRONE_ZBO_LIFT_W,
                mass_kg=DRONE_ZBO_MASS_KG,
            )
        )
    # The hull frame closes the mass budget (margin allocation; see module doc).
    hull_mass = DRONE_TOTAL_DRY_KG - sum(c.mass_kg for c in fixed)
    hull = ComponentSpec(
        cid="d-hull", kind="hull", label="load-carrying frame + panels",
        material=material("Al-6061-T6"), mass_kg=hull_mass,
        temp_min_c=-100.0, temp_max_c=90.0,
    )
    return Assembly(
        name="research-drone",
        components=[hull, *fixed],
        mission_dv_kms=DRONE_MISSION_DV_KMS,
        propellant_kg=DRONE_PROPPELLANT_KG,
        payload_kg=0.0,  # the design mission flies light (honest tank range)
        extra_checks={"landing": True, "comms": True, "interstellar": False},
    )
