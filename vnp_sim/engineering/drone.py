"""The reference research drone as an ENGINEERED BUILD (PHYS stage 2).

This is the design document of the craft that `units.unit` flies: hull, engine
(wrapped from the propulsion roster — one source), a tank sized from hoop
stress, power plant, thermal control, tools. Its dry mass MUST equal
units.unit.BODY_MASS_KG (300 kg) and its tank capacity MUST equal
DRONE_FUEL_CAP_KG (800 kg) — tests pin the equality, so a design change and a
sim-constant change cannot silently drift apart.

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
    engine_component,
    heat_shield_component,
    radiator_component,
    solar_component,
    tank_component,
)
from vnp_sim.engineering.materials import material

# The design targets (single source of truth for the drone craft).
DRONE_MISSION_DV_KMS = 46.2  # dearest intra-Sol Hohmann hop + reserves
DRONE_TANK_PRESSURE_MPA = 2.0
DRONE_PROPPELLANT_KG = 800.0
DRONE_TOTAL_DRY_KG = 300.0  # == units.unit.BODY_MASS_KG


def build_research_drone() -> Assembly:
    """The standard research drone: mine, refuel, hop between planets.

    PHYS stage 2 cont.: the mission is declared (`extra_checks`) and the
    validator enforces its component pairings -- landing demands a heat
    shield, fleet comms demand an antenna. The hull frame still closes the
    mass budget, so the pinned 300 kg dry mass holds.
    """
    tank = tank_component(
        "d-tank", DRONE_PROPPELLANT_KG, DRONE_TANK_PRESSURE_MPA, material("Ti-6Al-4V")
    )
    fixed: list[ComponentSpec] = [
        engine_component("d-engine", "nuclear-pulse", 60.0),
        tank,
        solar_component("d-solar", 3.0, 0.40, 12.0),
        battery_component("d-battery", 12.0, 24.0),
        radiator_component("d-radiator", 0.5, 8.0),
        antenna_component("d-antenna", 4.0),
        heat_shield_component("d-shield", 12.0),
        ComponentSpec(
            cid="d-computer", kind="computer", label="avionics + fault management",
            material=material("SiC-ceramic"), mass_kg=10.0,
            power_draw_w=15.0, heat_w=15.0, temp_min_c=-40.0, temp_max_c=85.0,
        ),
        ComponentSpec(
            cid="d-drill", kind="drill", label="mining drill",
            material=material("SiC-ceramic"), mass_kg=22.0,
            power_draw_w=180.0, heat_w=20.0, temp_min_c=-60.0, temp_max_c=120.0,
        ),
        ComponentSpec(
            cid="d-manip", kind="manipulator", label="3-DOF manipulator",
            material=material("Steel-304"), mass_kg=18.0,
            power_draw_w=120.0, heat_w=8.0, temp_min_c=-60.0, temp_max_c=100.0,
        ),
        ComponentSpec(
            cid="d-cargo", kind="cargo", label="cargo bay 120 kg",
            material=material("Al-6061-T6"), mass_kg=20.0, cargo_cap_kg=120.0,
        ),
    ]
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
