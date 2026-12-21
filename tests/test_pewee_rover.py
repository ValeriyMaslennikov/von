"""V-12 pins (TZ-PHYSICAL-ENGINEERING-REALISM §9.3, decision D-9, cycle 2
2026-12-29): the rover's honest drive is PEWEE -- the small-class nuclear
rocket that actually ran (December 1968) -- not the ship-scale NERVA quad
pod (4.44 MN) the 1.6 t component previously commanded.

Sourced row (AIAA 2005-3762, the master doc §8 [1]): 25,000 lbf = 111 kN,
Isp 845 s, 503 MW reactor, 40 minutes of forced-mode operation. The
component mass is the registered class-B estimate: the catalog's own
NERVA block priced on JET power (F*ue/2), 32,000 kg / 19.36 GW =
1.653 kg/MW -> 460 MW -> 760 kg.

The honest consequences pinned here:
  - the rover's single-stage range: 8.2856*ln(30/6) = 13.34 km/s;
  - TWR: ~2.28 WET on Luna (g 1.62) -- small-g hops fly; Mars-class g
    (3.71) REFUSES the lift (the honest too_heavy_to_lift branch);
  - the drive's demonstrated life is Pewee's own 40 min forced-mode total
    (2,400 s), not the family block's 12,600 s -- the rover's engine
    wears out ~5.25x sooner than the ship drive it used to borrow.
"""

import math

import pytest

from vnp_sim.engineering.components import REAGENTS
from vnp_sim.units.unit import BODY_MASS_KG, DRONE_ENGINE_NAME, DRONE_FUEL_CAP_KG
from vnp_sim.universe.propulsion import ENGINES
from vnp_sim.universe.sim import SimState, surface_gravity_ms2


def test_the_pewee_row_is_sourced() -> None:
    """The catalog row: 111 kN (25,000 lbf), ue 8,285.6 m/s (Isp 845 s),
    rated 2,400 s (the 40-min forced-mode total), class-B 760 kg, the
    nuclear-thermal tier, LH2 working fluid, TRL 6."""
    eng = ENGINES[DRONE_ENGINE_NAME]
    assert eng.name == "ntp-pewee"
    assert eng.thrust_n == 111_000.0
    assert eng.isp_s == 845.0
    assert eng.exhaust_velocity_ms == pytest.approx(845.0 * 9.80665, rel=1e-6)
    assert eng.rated_burn_s == 2_400.0  # Pewee's own demonstrated life
    assert eng.engine_mass_kg == 760.0  # class-B: 1.653 kg/MW (jet) x 460 MW
    assert eng.tier == 2  # the nuclear-thermal family tier
    assert eng.propellant == "LH2"
    assert eng.trl == 6  # the small NTR that RAN (Dec 1968)
    # NOT the family quad: the ship pod keeps its own row untouched.
    assert ENGINES["nuclear-thermal"].thrust_n == 4_440_000.0
    assert ENGINES["nuclear-thermal"].rated_burn_s == 12_600.0


def test_the_rover_single_stage_range_is_the_honest_ue_figure() -> None:
    """ue*ln((dry+prop)/dry) = 8.2856*ln(30000/6000) = 13.34 km/s: the
    declared mission dv (13.3) is the honest Pewee range, not the old
    8.72-based 14.0."""
    from vnp_sim.engineering.drone import DRONE_MISSION_DV_KMS

    ue = ENGINES[DRONE_ENGINE_NAME].exhaust_velocity_ms
    wet = BODY_MASS_KG + DRONE_FUEL_CAP_KG
    honest_range = ue * math.log(wet / BODY_MASS_KG) / 1000.0
    assert honest_range == pytest.approx(13.34, abs=0.01)
    assert DRONE_MISSION_DV_KMS == 13.3
    assert honest_range >= DRONE_MISSION_DV_KMS


def test_luna_class_g_lifts_but_mars_class_g_refuses() -> None:
    """TWR: the honest Meshchersky ascent refuses the lift when the
    stack outweighs the drive. The probe (empirical, seed-100 close
    pair): at Luna g (1.62) the LOADED rover (12 t bay) prices a 35 t
    ticket -- over the 24 t tank (it must fly light), but liftable; at
    Mars g (3.71) the same loaded stack cannot climb AT ALL
    (too_heavy_to_lift) -- the honest D-9 consequence for the industrial
    rover. (A LIGHT close-pair hop still flies at Mars g: the standard
    flight lifts only its ~14 t ticket stack -- the refusal is the
    loaded case the hauling rover actually faces.)"""

    def _set_g(sim: SimState, pid: str, g: float) -> None:
        p = sim.planet(pid)
        object.__setattr__(
            p, "density_kg_m3", p.density_kg_m3 * (g / surface_gravity_ms2(p))
        )
        object.__setattr__(p, "gravity_ms2", g)

    sim = SimState.create(100)
    _set_g(sim, "sol-p1", 1.62)
    _set_g(sim, "sol-p2", 1.62)
    # the pair is Luna-like: the hop plan prices and closes, loaded or not.
    unit = sim.spawn_drone("sol-p1")
    unit.fuel_kg = unit.fuel_cap_kg
    plan = sim.drone_hop_plan(sim.planet("sol-p1"), sim.planet("sol-p2"), unit)
    assert plan is not None
    unit.cargo["ore"] = 12_000.0  # the full industrial bay
    loaded = sim.drone_hop_plan(sim.planet("sol-p1"), sim.planet("sol-p2"), unit)
    assert loaded is not None and loaded.fuel_kg > DRONE_FUEL_CAP_KG
    # Mars-class g on the DEPARTURE world: the loaded stack cannot climb.
    _set_g(sim, "sol-p1", 3.71)
    refusal: dict[str, str] = {}
    assert sim.drone_hop_plan(sim.planet("sol-p1"), sim.planet("sol-p2"),
                              unit, refusal) is None
    assert refusal.get("refusal") == "too_heavy_to_lift"


def test_the_drone_build_carries_the_pewee_parts() -> None:
    """The craft's own build: the d-engine is the Pewee row's class-B mass
    and the tank is priced on the LH2 reagent (71 kg/m3 at the 0.25 MPa
    cryo band -- V-17), and the assembly still validates (no
    tank_overpressure at the reagent's own storage pressure)."""
    from vnp_sim.engineering.drone import (
        DRONE_PROPPELLANT_KG,
        DRONE_TOTAL_DRY_KG,
        build_research_drone,
    )

    a = build_research_drone()
    violations = a.validate()
    assert violations == []
    engine = next(c for c in a.components if c.cid == "d-engine")
    assert engine.mass_kg == 760.0
    assert engine.thrust_n == 111_000.0
    assert engine.extra["rated_burn_s"] == 2_400.0
    tank = next(c for c in a.components if c.cid == "d-tank")
    assert tank.extra["reagent"] == "LH2"
    assert tank.rated_pressure_mpa == pytest.approx(
        REAGENTS["LH2"].storage_pressure_mpa
    )
    # the honest LH2 volume: 24 t / 71 kg/m3 = ~338 m3 (vs the old 24 m3
    # water-like box) -- the V-17 volume penalty the cryo tank carries.
    assert tank.extra["volume_m3"] == pytest.approx(
        DRONE_PROPPELLANT_KG / 71.0, rel=1e-9
    )
    # the pinned dry mass holds (the frame closes the budget).
    assert a.dry_mass_kg == pytest.approx(DRONE_TOTAL_DRY_KG, abs=0.1)


def test_the_rover_drive_life_is_pewee_s_own() -> None:
    """The wear books: the rover's rated burn is the Pewee 2,400 s -- the
    drive retires ~5.25x sooner than the family block's 12,600 s the
    rover used to borrow (the honest demonstrated life of the small
    engine; V-16 discipline applied to the craft's OWN hardware)."""
    rated_rover = ENGINES[DRONE_ENGINE_NAME].rated_burn_s
    rated_family = ENGINES["nuclear-thermal"].rated_burn_s
    assert rated_rover < rated_family
    assert rated_family / rated_rover == pytest.approx(5.25)


def test_pewee_never_surfaces_on_the_probe_design_channel() -> None:
    """N31-C (C3-2, night 31): the V-12 registration's own wording -- a
    CRAFT drive (mission_drive=False) must never appear as a probe's
    primary or a stage family. The mutation ladders (Genome.mutate /
    clamp_to_tech) always filtered it; the DESIGN channel
    (reproduction.apply_design) did not: the audit probe built a probe
    with ntp-pewee as primary AND as a stage, passing both the assembly
    validator and the birth guarantee. The AI design guide must not
    offer it either.
    """
    from vnp_sim.ai.protocol import build_observation

    sim = SimState.create(42)
    ship = sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    assert ENGINES["ntp-pewee"].mission_drive is False  # the row is CRAFT

    # The primary: a proposed ntp-pewee engine falls back to the parent's.
    genome = sim.apply_design(ship, {"engine": "ntp-pewee", "stages": 2})
    assert genome.engine_name != "ntp-pewee"

    # The stage families: every pewee slot falls back to the parent's.
    genome = sim.apply_design(
        ship,
        {
            "engine": genome.engine_name,
            "stages": 3,
            "stage_engines": ["ntp-pewee", "ntp-pewee", "ntp-pewee"],
        },
    )
    assert "ntp-pewee" not in genome.stage_families()

    # The AI design guide offers MISSION drives only.
    obs = build_observation(sim, ship)
    offered = obs["design_guide"]["fields"]["engine"]
    assert "ntp-pewee" not in offered
    assert "nuclear-thermal" in offered  # the honest tier-2 drive stays
