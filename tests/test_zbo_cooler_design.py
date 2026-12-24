"""N46-S1 (night 46): the RED-side test matrix of the D-No.1 ZBO-COOLER batch
(canon 17) -- the cryo-cooler becomes a DESIGNED ROVER COMPONENT: the block
that until now does not exist PHYSICALLY (the dated night-44/45 integration
amendment of 15.3: build_research_drone books NOT ONE cryo-cooler, so the
battery never funds an interception -- the honest LH2 logistics on the
surface).  This batch gives the hardware EXISTENCE: one 20 K turbo-Brayton
block is booked INSIDE the rover frame, closes the SAME 6000 kg dry budget
(the hull pays for it), carries its DERIVED power rating (the COP school
14.6 -- no second literals), and a pure surface-tick helper (17.5) converts
it into an interception; the genome learns the field design-channel ONLY
(the blind mutation ladder never invents hardware, the E9/10-4 discipline).

Contract source (authoritative, fixed BEFORE code):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 17 -- the gate (17.1, no new
gate: VON_CRYO), the hardware (17.2: lift 20 W at 20 K, mass 88 kg, ONE block
per rover, the DERIVED rating), the design book (17.3: the hull closes the
budget, the drop_tanks clamp idiom, byte-identical default), the genome and
design channel (17.4: rover_zbo_coolers field, publish-only-when-set,
design_limits mirrors), the runtime tick (17.5 -- S2's half), the pins
(17.8) and THE PIN LIST 17.9-N46-S1 (a)-(j).  Also 15.3 (the rover cryo tank
node this hardware plugs into) and 14.6 (the COP school the rating derives
from).  The kernel core is written IN PARALLEL by the main agent (S2 pins
the runtime wiring); this matrix documents the CONTRACT and must fail against
the current kernel for the EXPECTED reasons (the test_cluster_burn_
unification.py / test_cryo_drift.py / test_cryo_route_hours.py /
test_bus_node_physics.py precedent: the matrix lands BEFORE the core, the
core greens it).

The exact pinned API (the names the core must land; every not-yet-existing
name is touched INSIDE the tests -- lazy module attribute reads fail with
AttributeError, new keywords fail with TypeError, new dict keys fail with
KeyError -- so this FILE collects cleanly against the pre-core kernel and
every pin fails for its own expected reason, never an ImportError of this
file):

  module vnp_sim.engineering.drone (extends):
    DRONE_ZBO_LIFT_W = 20.0, DRONE_ZBO_MASS_KG = 88.0, DRONE_ZBO_MAX = 1
    build_research_drone(zbo_coolers: int = 0) -- 0/default = the EXACT
      legacy build; >0 clamps max(0, min(1, int(...))) (the drop_tanks
      idiom), books ONE cryo_cooler_component and the HULL closes the same
      DRONE_TOTAL_DRY_KG = 6000 kg budget (the frame shrinks by exactly the
      cooler mass; 836.6 -> 748.6 kg, the real marginal trade, 17.3).
  module vnp_sim.engineering.components (extends):
    cryo_cooler_component(cid) -> ComponentSpec(kind="cryo-cooler",
      mass_kg=88.0, power_draw_w = DERIVED zbo_watts(20.0, LH2_TSAT_K) =
      1198.1 W, heat_w=0.0 (the warm side rides the live bus node, 17.5),
      temp band -40..60 C, label "20 K ZBO cryocooler (turbo-Brayton)");
    the Kind Literal gains "cryo-cooler" ADDITIVELY (no legacy kind moves).
  module vnp_sim.engineering.cryo (extends):
    rover_cooler_tick(heat_w, lift_w, t_sat_k, energy_kwh, floor_kwh,
    tick_s) -> (net_heat_w, draw_w, draw_kwh, on) -- the PURE 17.5 helper:
    no heat / no lift -> (heat, 0, 0, False); draw_w = zbo_watts(lift,
    t_sat_k); draw_kwh = draw_w*tick_s/3.6e6; ON iff
    energy_kwh - floor_kwh >= draw_kwh (the heaters' 5 kWh floor 3.7);
    ON: net = max(0, heat - lift).
  Unit (units/unit.py): __init__ keyword zbo_coolers: int = 0 (clamped
    0..1, the drop_tanks idiom); to_dict() publishes "zbo_coolers" ONLY
    when > 0 (legacy saves byte-identical); from_dict reads it, default 0.
  WorldState.spawn_unit(..., zbo_coolers: int = 0) threads to Unit;
    sim.spawn_drone(planet_id, drop_tanks=0, zbo_coolers=0) threads to
    spawn_unit; economy._fabricate_rover reads the SHIP's genome field
    (clamped) for the rover it prints (the SPARE branch is ungated).
  Genome (universe/genome.py): dataclass field rover_zbo_coolers: int = 0
    -- design-channel ONLY (mutate() never touches it, children inherit
    via replace() unchanged); is_component_designed grows the member
    bool(rover_zbo_coolers); as_dict()/design_fingerprint publish the key
    ONLY when > 0 (the reactor_blocks idiom: legacy dicts byte-identical).
  apply_design (universe/reproduction.py): parses design.get(
    "rover_zbo_coolers", parent's) as int with clamp [0, DRONE_ZBO_MAX];
    non-coercible garbage keeps the parent's value (the reactor_blocks
    discipline); omission inherits the parent.
  design_limits of BOTH books (the sim.py observation AND the my_bot.py
    mirror) gain "rover_zbo_coolers": [0, 1] (the mirror rule; the
    repo_hygiene pin is extended with a dated note in the CORE's commit).

Honest red/green table (verified on the pre-batch HEAD `a548044`, command:
`.venv/bin/python -m pytest tests/test_zbo_cooler_design.py -q` -- 22
tests, 18 failed, 4 passed in 2.65s, every failure for its own expected
reason; the dot stream reads "F..FFFFFF.FFFF.FFFFFFF" -- the four dots
are the (a)/(b)/(e)/(h) green anchors, in file order):

    (a) RED   -- test_a_ref_identity_default_equals_zero_kwarg: TypeError:
                 build_research_drone() got an unexpected keyword argument
                 'zbo_coolers' (the legacy half inside -- no "cryo-cooler"
                 kind in the default build -- is green today and must stay
                 green post-core, byte-identical).
    (a) GREEN -- test_a_ref_drone_and_unit_constants_green_anchor:
                 unit.REF_DRONE (the module-import build), the 10 m2
                 radiator area constant, the DRONE_COOL_POWER_W rejection
                 and the clean legacy validator verdict -- the REF fence
                 that must STAY green when the core lands.
    (b) GREEN -- test_b_zbo_school_numbers_green_anchor: the COP school's
                 own numbers (14.6/17.8: COP 0.0166929, 59.9 W/W, draw
                 1198.1 W, 0.019969 kWh/tick, bus dT +0.017116 K) from the
                 EXISTING cryo home -- the derivation every designed-build
                 pin below leans on.
    (b) RED   -- test_b_the_three_drone_constants: AttributeError:
                 module 'vnp_sim.engineering.drone' has no attribute
                 'DRONE_ZBO_LIFT_W' (the block's own constants are the
                 missing names).
    (b) RED   -- test_b_kind_literal_gains_cryo_cooler: AssertionError --
                 the Kind Literal has no "cryo-cooler" member yet (the
                 legacy members all present: the additive half is green).
    (b) RED   -- test_b_cryo_cooler_component_spec: AttributeError: module
                 'vnp_sim.engineering.components' has no attribute
                 'cryo_cooler_component' (the factory is the missing
                 name).
    (b) RED   -- test_b_build_one_closes_the_budget: TypeError: the
                 build_research_drone keyword (post-landing: ONE 88.0 kg
                 cooler with the derived 1198.1 W rating, the total dry
                 == DRONE_TOTAL_DRY_KG == 6000.0 PIN, the hull shrinks by
                 EXACTLY 88.0 -> 748.6 kg, every other component
                 untouched).
    (c) RED   -- test_c_the_clamp_idiom: TypeError: the same keyword
                 (post-landing: 5 -> 1, -1 -> 0, the component lists
                 identical to the clamped builds; non-int-coercible
                 garbage is accepted EITHER as the quiet clamp or as the
                 honest int() coercion exception).
    (d) RED   -- test_d_designed_build_still_validates: TypeError: the
                 same keyword (post-landing: validate() == [] and the
                 mission flags stay legal -- the cooler does not break
                 the landing/comms craft).
    (e) GREEN -- test_e_default_genome_stays_legacy_silent: a fresh
                 genome publishes NOTHING (no as_dict key, no fingerprint
                 key, is_component_designed False) -- the legacy fence
                 that must STAY green post-core.
    (e) RED   -- test_e_replace_carries_publishes_and_marks_designed /
                 test_e_mutate_never_invents_the_hardware: TypeError:
                 Genome.__init__() got an unexpected keyword argument
                 'rover_zbo_coolers' (the booked parent cannot even be
                 built pre-core); post-landing: replace carries every
                 other field, the cooler ALONE marks the genome
                 component-designed, as_dict and the fingerprint publish
                 the key only when > 0, the fingerprint ROTATES, and
                 several rng streams never touch the field (0-parent
                 children stay 0, 1-parent children stay 1) with the twin
                 discipline holding (no extra draws: every OTHER field
                 agrees between the twin streams).
    (f) RED   -- test_f_apply_design_parses_clamps_and_inherits:
                 AttributeError: 'Genome' object has no attribute
                 'rover_zbo_coolers' (apply_design today silently IGNORES
                 the unknown key -- the honest RED is the missing field on
                 the returned genome, not an exception); post-landing:
                 1 -> 1, 5 -> 1, 2.7 -> 1 (coercible clamps), -3 -> 0,
                 None/"garbage" keep the PARENT's value, omission
                 inherits (0-parent -> 0, 1-parent -> 1).
    (g) RED   -- test_g_design_limits_both_books_carry_the_band:
                 KeyError: 'rover_zbo_coolers' (the observation's
                 design_limits dict has no such band today; post-landing
                 BOTH books -- the sim observation and the Bot mirror --
                 publish [0, 1] == [0, DRONE_ZBO_MAX], one source).
    (h) GREEN -- test_h_legacy_unit_save_stays_byte_identical: a plain
                 unit's to_dict has NO "zbo_coolers" key and round-trips
                 identity -- the legacy-save fence that must STAY green.
    (h) RED   -- test_h_unit_three_r_roundtrip: TypeError:
                 WorldState.spawn_unit() got an unexpected keyword
                 argument 'zbo_coolers' (post-landing: the spawned count
                 survives to_dict -> from_dict, the keyless legacy dict
                 reads the honest 0).
    (i) RED   -- test_i_spawn_unit_threads_and_clamps:
                 TypeError: WorldState.spawn_unit() got an unexpected
                 keyword argument 'zbo_coolers' /
                 test_i_spawn_drone_threads_the_count: TypeError:
                 SimState.spawn_drone() got an unexpected keyword
                 argument 'zbo_coolers' / test_i_fabricate_rover_reads_
                 the_ship_genome: TypeError: Genome.__init__() got an
                 unexpected keyword argument 'rover_zbo_coolers' (the
                 new keywords and the genome field cannot be built
                 pre-core); post-landing spawn_unit(1) -> 1 and (99) ->
                 1 (clamped), spawn_drone threads to the unit, and the
                 SPARE-branch _fabricate_rover prints a rover carrying
                 the SHIP genome's clamped count (1 -> 1, plain genome
                 -> 0).
    (j) RED   -- test_j_pure_function_repeat_identical /
                 test_j_reference_case_contract_numbers /
                 test_j_reserve_zbo_moment_and_cold_paths: AttributeError:
                 module 'vnp_sim.engineering.cryo' has no attribute
                 'rover_cooler_tick' (the pure helper is the missing
                 name); post-landing the exact 17.5/17.8 pins hold
                 ((211.16, 20, 20.3, 100, 5, 60) -> (191.16, 1198.115228,
                 0.019969, True), the reserve OFF at the floor, the ZBO
                 moment net == 0.0 at ON, the cold paths, the knife-edge
                 ON at exact equality, and the repeat-call identity).

Oracle discipline: every derived number comes from the kernel's SINGLE
homes (cryo.zbo_cop / cryo.zbo_watts / cryo.LH2_TSAT_K, the existing
night-43 module; drone.DRONE_TOTAL_DRY_KG; unit.REF_RAD_AREA_M2;
components.RAD_EMISSIVITY/RAD_TEMP_K via the DRONE_COOL_POWER_W anchor) --
hardcoded literals appear ONLY as the canon 17.8's own round(...,1)/
round(...,6) sanity bands ALONGSIDE the derived value (the contract's own
numbers, 1198.1 / 0.019969 / 59.9 / 836.6 -> 748.6), never as a second
source.  Scene constants (planet ids, heat/energy/floor plates, rng
salts) are fixture parameters; no wall clock, no unseeded RNG, no
network.  Deterministic small-N scenes only.

Registered ambiguities of the contract and the resolutions pinned here
(the honest reconciliation notes -- part of the project canon):

  1. Canon 17.3 words the clamp `max(0, min(DRONE_ZBO_MAX, int(...)))`
     and says the build "never throws on garbage" -- but int("x") itself
     raises ValueError (int(None) TypeError), exactly like the drop_tanks
     idiom the canon cites (spawn_drone(drop_tanks="x") raises today).
     Resolution: the (c) pin accepts EITHER the quiet clamp OR the honest
     int() coercion exception for NON-COERCIBLE garbage, and pins the
     clamped outcomes for the int cases (5, -1) exactly; "never throws"
     honestly covers int-coercible garbage (2.7, -3, -5) only.
  2. The exact float pin `hull(1) == hull(0) - 88.0`: 88.0 is dyadic and
     the cooler sums LAST in the fixed list, so the subtraction is
     bit-exact for the current component masses (verified:
     836.5653008962872 -> 748.5653008962872).  The pin is exact equality,
     per the canon's own "ровно на 88.0" -- a core that reorders the
     summation and misses by an ulp fails honestly and must not.
  3. The cooler component's CID is NOT frozen by canon 17 (it says only
     `cryo_cooler_component(cid)`); the tests pin the kind, the mass, the
     derived draw, the temp band, the label substring and the COUNT --
     never the cid (the core is free to name it d-zbo / d-cooler / ...).
  4. The rating's IMPLEMENTATION is not pinned: components.py may import
     the cryo home lazily or directly; the tests pin the VALUE (derived
     in the test from zbo_watts(DRONE_ZBO_LIFT_W, LH2_TSAT_K)) -- never
     the import path.
  5. The (g) band pin reads the literal [0, 1] FIRST so the pre-core RED
     reason is the MISSING KEY (KeyError), then cross-checks the band
     against the drone module's own DRONE_ZBO_MAX (one source, the
     mirror rule) -- post-core both hold.
"""

from __future__ import annotations

import dataclasses
import json
import typing

import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.core.si import SIGMA
from vnp_sim.engineering import components as _components
from vnp_sim.engineering import cryo  # the night-43 home: zbo_watts lives
from vnp_sim.engineering import drone as _drone
from vnp_sim.engineering.components import RAD_EMISSIVITY, RAD_TEMP_K
from vnp_sim.engineering.drone import DRONE_MISSION_DV_KMS, DRONE_TOTAL_DRY_KG
from vnp_sim.units.unit import (
    BODY_MASS_KG,
    DRONE_BUS_CP_J_K,
    DRONE_COOL_POWER_W,
    REF_DRONE,
    REF_RAD_AREA_M2,
    Unit,
)
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome, design_fingerprint
from vnp_sim.universe.sim import SimState, rover_unit_id
from vnp_sim.world.state import WorldState

# NOTE (RED discipline): every NEW name this matrix pins lives INSIDE the
# tests -- module attribute reads (_drone.DRONE_ZBO_LIFT_W, _components.
# cryo_cooler_component, cryo.rover_cooler_tick) fail with AttributeError,
# new call keywords (build_research_drone(zbo_coolers=...), spawn_unit(
# zbo_coolers=...), dataclasses.replace(..., rover_zbo_coolers=...)) fail
# with TypeError, new dict keys fail with KeyError.  The file itself
# imports cleanly against the pre-core kernel and every pin fails for its
# own expected reason, never an ImportError of this file (the N43/N44/N45
# discipline).

SEED = 42  # the battery-default legacy universe (the conftest default)
SEED_MUT = 20261246  # this night's own mutation-stream episode seed
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"
# The surface scenes: the legacy home world (the test_cryo_route_hours /
# test_drone_flights idiom -- sol-p1 exists in the seed-42 legacy universe).
ROVER_STAR = "sol"
ROVER_PLANET = "sol-p1"


# ---------------- the scene helpers (the honest channels only) ---------------


def _world(seed: int = SEED) -> WorldState:
    """The tests/test_world.py idiom: a plain seeded surface world."""
    return WorldState(RngRegistry(seed))


def _uniform(sim: SimState, ship_id: str, star: str, planet: str):
    """A UNIFORM craft (no stage_families): the plain spawn -- the legacy
    NTP cluster, full tank, ORBITING (the test_cryo_drift.py idiom)."""
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    assert not ship.stage_families, "scene guard: the uniform spawn"
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    return ship


def _spawn_rover(sim: SimState, ship):
    """The white-box rover line (the test_cryo_route_hours.py idiom): the
    bay's own SPARE branch -- ungated, rover_slots > 0 -- no landing
    ceremony; the spare rolls off the hull budget and the grant tops the
    tank.  Returns the live rover unit."""
    surface = sim.get_surface(ship.planet_id)
    planet = sim._ship_planet(ship)
    assert ship.rover_slots > 0, "scene guard: a spare is aboard"
    assert sim._fabricate_rover(ship, surface, planet) is True
    ship.rover_planet_id = ship.planet_id  # the deploy pointer
    sim.drain_events()
    return surface.units[rover_unit_id(ship.id)]


def _specs(assembly) -> list[tuple]:
    """The comparable component book of a build: cid, kind and the three
    design numbers (the byte-identity pin of the (a)/(b)/(c) letters)."""
    return [
        (c.cid, c.kind, c.mass_kg, c.power_draw_w, c.heat_w)
        for c in assembly.components
    ]


def _rng(salt: str) -> DeterministicRng:
    """The project's own deterministic rng stream (the test_reactor_power
    idiom): the mutate() calls draw from a real seeded generator."""
    return DeterministicRng(generator(stream_seed(SEED_MUT, salt)))


# ---------------- (a) REF identity: the default build is the legacy build ---


def test_a_ref_identity_default_equals_zero_kwarg() -> None:
    """(a) RED half (17.9): build_research_drone() and build_research_
    drone(zbo_coolers=0) are the SAME build -- the same cids, kinds and
    masses, the whole component list dataclass-equal -- and neither
    carries a "cryo-cooler" kind.  Pre-core the keyword does not exist
    (TypeError); the no-cooler half on the DEFAULT build inside runs and
    holds today."""
    a_default = _drone.build_research_drone()
    assert "cryo-cooler" not in {c.kind for c in a_default.components}, (
        "scene guard: the legacy default build books no cooler"
    )
    a_zero = _drone.build_research_drone(zbo_coolers=0)  # TypeError pre-core
    # the SAME component book -- cid, kind and every design number
    assert _specs(a_zero) == _specs(a_default)
    # and the strongest form: the whole build is dataclass-equal
    assert a_zero.components == a_default.components
    assert a_zero.name == a_default.name
    assert a_zero.mission_dv_kms == a_default.mission_dv_kms
    assert a_zero.extra_checks == a_default.extra_checks
    assert "cryo-cooler" not in {c.kind for c in a_zero.components}


def test_a_ref_drone_and_unit_constants_green_anchor() -> None:
    """(a) GREEN anchor (17.9): unit.py's REF_DRONE (built at import, no
    arguments) is the legacy reference -- its radiator area constant still
    computes from the SAME build, the derived cool-power constant still
    closes, the dry mass pins to the drone module's own source and the
    legacy build validates clean.  Green TODAY; must STAY green byte-for-
    byte when the core lands (REF_DRONE and every equality pin of the
    legacy fleet are untouched by the opt-in keyword)."""
    assert [v.code for v in REF_DRONE.validate()] == []
    assert "cryo-cooler" not in {c.kind for c in REF_DRONE.components}
    assert REF_DRONE.dry_mass_kg == DRONE_TOTAL_DRY_KG == BODY_MASS_KG == 6000.0
    # the radiator area constant is a live function of the same build
    assert REF_RAD_AREA_M2 == sum(
        c.area_m2 for c in REF_DRONE.components if c.kind == "radiator"
    )
    assert REF_RAD_AREA_M2 == 10.0  # the design's own d-radiator literal
    # the derived rejection at the RAD_TEMP_K design point (one source:
    # SIGMA + the component catalog's own emissivity constant; the kernel
    # rounds to 1 decimal -- the same expression, the same rounding)
    assert DRONE_COOL_POWER_W == round(
        2.0 * RAD_EMISSIVITY * SIGMA * REF_RAD_AREA_M2 * RAD_TEMP_K ** 4, 1
    )
    # and the default build keeps the same validator verdict
    assert [v.code for v in _drone.build_research_drone().validate()] == []


# ---------------- (b) the hardware constants and the designed build --------


def test_b_zbo_school_numbers_green_anchor() -> None:
    """(b) GREEN anchor (17.8): the COP school's own numbers from the
    EXISTING cryo home -- the derivation the cooler's rating leans on.
    COP(20.3) = 0.0166929, 1/COP = 59.9 W/W (the canon "59.9" pair of
    14.6), the 20 W lift costs 1198.1 W, one 60 s tick books 0.019969 kWh
    and warms the 4.2 MJ/K bus node +0.017116 K.  Green TODAY; must STAY
    green post-core (the rating has no other source)."""
    cop = cryo.zbo_cop(cryo.LH2_TSAT_K)
    assert round(cop, 7) == 0.0166929  # the canon 17.8 band
    assert round(1.0 / cop, 1) == 59.9  # the canon "59.9 W/W" pair
    draw = cryo.zbo_watts(20.0, cryo.LH2_TSAT_K)
    assert round(draw, 1) == 1198.1  # the canon 17.8 rating band
    kwh = draw * 60.0 / 3.6e6
    assert round(kwh, 6) == 0.019969  # the canon 17.8 per-tick band
    assert round(draw * 60.0 / DRONE_BUS_CP_J_K, 6) == 0.017116  # dT/tick


def test_b_the_three_drone_constants() -> None:
    """(b) RED (17.2): the block's own constants on the drone module --
    the lift 20 W at 20 K (Nugent 2022), the mass 88 kg (Hill 2007's own
    optimized turbo-Brayton, the canon 14.6 point) and the ONE-block
    ceiling.  Pre-core the names do not exist (AttributeError)."""
    assert _drone.DRONE_ZBO_LIFT_W == 20.0
    assert _drone.DRONE_ZBO_MASS_KG == 88.0
    assert _drone.DRONE_ZBO_MAX == 1
    # the rating is DERIVED, not a second literal: the pair (17.2) closes
    assert round(
        cryo.zbo_watts(_drone.DRONE_ZBO_LIFT_W, cryo.LH2_TSAT_K), 1
    ) == 1198.1


def test_b_kind_literal_gains_cryo_cooler() -> None:
    """(b) RED (17.2): the components Kind Literal gains "cryo-cooler"
    ADDITIVELY -- every legacy member stays (the additive half is green
    today; the new member is the missing pin)."""
    args = set(typing.get_args(_components.Kind))
    for legacy in (
        "hull", "engine", "tank", "solar", "battery", "radiator",
        "computer", "drill", "manipulator", "cargo", "payload", "antenna",
        "sensor", "heatshield", "furnace", "machine", "printer",
    ):
        assert legacy in args, f"the legacy kind {legacy!r} moved"
    assert "cryo-cooler" in args, "the Kind Literal gained no cryo-cooler"


def test_b_cryo_cooler_component_spec() -> None:
    """(b) RED (17.2): the factory -- kind "cryo-cooler", mass 88.0, the
    DERIVED rating (the COP school, no second literal), heat 0.0 (the
    warm side rides the live bus node, 17.5 -- it is NOT a static member
    of the assembly), the compressor/radiator temp band, the canon label.
    Pre-core the factory does not exist (AttributeError)."""
    spec = _components.cryo_cooler_component("d-zbo")
    assert spec.kind == "cryo-cooler"
    assert round(spec.mass_kg, 6) == 88.0
    draw = cryo.zbo_watts(_drone.DRONE_ZBO_LIFT_W, cryo.LH2_TSAT_K)
    # the VALUE pin (never the import path -- reconciliation 4)
    assert spec.power_draw_w == pytest.approx(draw, rel=1e-12)
    assert round(spec.power_draw_w, 1) == 1198.1  # the canon 17.8 band
    assert spec.heat_w == 0.0
    assert spec.temp_min_c == -40.0
    assert spec.temp_max_c == 60.0
    assert "20 K ZBO cryocooler" in spec.label, spec.label


def test_b_build_one_closes_the_budget() -> None:
    """(b) RED (17.3): the designed build -- exactly ONE cooler of 88.0 kg
    with the derived 1198.1 W rating, the total dry PIN DRONE_TOTAL_DRY_KG
    == 6000.0 (the frame closes the budget; the hull is the flexible
    element), the hull shrinks by EXACTLY the cooler mass (836.6 ->
    748.6, the canon's own documented marginal trade) and every other
    component is untouched.  Pre-core the keyword does not exist."""
    a0 = _drone.build_research_drone()
    a1 = _drone.build_research_drone(zbo_coolers=1)  # TypeError pre-core
    coolers = [c for c in a1.components if c.kind == "cryo-cooler"]
    assert len(coolers) == 1, "exactly one block per rover (17.2)"
    assert round(coolers[0].mass_kg, 6) == 88.0
    draw = cryo.zbo_watts(_drone.DRONE_ZBO_LIFT_W, cryo.LH2_TSAT_K)
    assert coolers[0].power_draw_w == pytest.approx(draw, rel=1e-12)
    assert round(coolers[0].power_draw_w, 1) == 1198.1
    # the total dry mass: the PIN of the whole design book
    assert a1.dry_mass_kg == DRONE_TOTAL_DRY_KG == 6000.0
    # the hull closes the budget: shrinks by EXACTLY the cooler mass
    hull0 = next(c for c in a0.components if c.cid == "d-hull")
    hull1 = next(c for c in a1.components if c.cid == "d-hull")
    assert hull1.mass_kg == hull0.mass_kg - _drone.DRONE_ZBO_MASS_KG
    assert round(hull0.mass_kg, 1) == 836.6  # the canon 17.3 reference
    assert round(hull1.mass_kg, 1) == 748.6  # ...and its post-trade value
    # every OTHER component is the same book (cid, kind, design numbers)
    rest0 = sorted(
        (c.cid, c.kind, c.mass_kg, c.power_draw_w, c.heat_w)
        for c in a0.components
        if c.cid != "d-hull"
    )
    rest1 = sorted(
        (c.cid, c.kind, c.mass_kg, c.power_draw_w, c.heat_w)
        for c in a1.components
        if c.cid != "d-hull" and c.kind != "cryo-cooler"
    )
    assert rest1 == rest0


# ---------------- (c) the clamp: the drop_tanks idiom -------------------------


def test_c_the_clamp_idiom() -> None:
    """(c) RED (17.3): the clamp max(0, min(DRONE_ZBO_MAX, int(...))) --
    the drop_tanks idiom.  5 -> 1 (the component list identical to
    build(1)), -1 -> 0 (identical to the legacy build).  NON-INT garbage
    is accepted EITHER as the quiet clamp (the canon's "never throws")
    OR as the honest int() coercion exception (ValueError/TypeError --
    reconciliation 1); the INT outcomes are pinned exactly either way."""
    a0 = _drone.build_research_drone()
    a1 = _drone.build_research_drone(zbo_coolers=1)  # TypeError pre-core
    a_hi = _drone.build_research_drone(zbo_coolers=5)
    assert _specs(a_hi) == _specs(a1), "5 clamps to the single block"
    a_lo = _drone.build_research_drone(zbo_coolers=-1)
    assert _specs(a_lo) == _specs(a0), "-1 clamps to the legacy build"
    # non-int-coercible garbage: EITHER the quiet clamp or the honest
    # int() refusal -- both accepted by the contract (reconciliation 1)
    try:
        a_garbage = _drone.build_research_drone(zbo_coolers="x")
    except (TypeError, ValueError):
        pass
    else:
        assert _specs(a_garbage) == _specs(a0)


# ---------------- (d) the designed build stays a legal craft -----------------


def test_d_designed_build_still_validates() -> None:
    """(d) RED (17.9): the designed rover build passes the constructor's
    firewall (the test_reactor_power _violations idiom): no missing
    subsystem, no power deficit (the 1198.1 W cooler draw rides the duty
    budget of the 24 m2 farm), no thermal deficit (the warm side is NOT a
    static member), and the landing/comms mission flags stay legal with
    the same mission dv.  Pre-core the keyword does not exist."""
    a = _drone.build_research_drone(zbo_coolers=1)  # TypeError pre-core
    assert [v.code for v in a.validate()] == []
    # the mission is unchanged: still a legal landing/comms craft
    assert a.extra_checks.get("landing") is True
    assert a.extra_checks.get("comms") is True
    assert a.extra_checks.get("interstellar") is False
    assert a.mission_dv_kms == DRONE_MISSION_DV_KMS
    # the dry budget closed -> the delta-v the craft actually delivers is
    # the legacy one (the cooler never bought range)
    assert a.delta_v_kms() + 1e-9 >= a.mission_dv_kms


# ---------------- (e) the genome: design-channel ONLY -----------------------


def test_e_default_genome_stays_legacy_silent() -> None:
    """(e) GREEN anchor (17.4): a fresh default genome publishes NOTHING
    of the field -- no as_dict key, no fingerprint key, not component-
    designed -- and reads the honest 0.  Green TODAY (the field does not
    exist) and must STAY green post-core (legacy dicts and fingerprints
    byte-identical, the reactor_blocks idiom)."""
    g = Genome()
    assert getattr(g, "rover_zbo_coolers", 0) == 0
    assert "rover_zbo_coolers" not in g.as_dict()
    assert "rover_zbo_coolers" not in json.loads(design_fingerprint(g))
    assert not g.is_component_designed


def test_e_replace_carries_publishes_and_marks_designed() -> None:
    """(e) RED (17.4): dataclasses.replace carries the field and
    everything else; the cooler ALONE marks the genome component-designed
    (it IS bus/rover hardware); as_dict and the design fingerprint
    publish the key ONLY when > 0 and the fingerprint ROTATES (a block is
    a hardware claim).  Pre-core the field does not exist (TypeError)."""
    g = Genome(engine_name=NTP, traits=dict(TRAITS))
    assert not g.is_component_designed  # the plain parent: no hardware
    g1 = dataclasses.replace(g, rover_zbo_coolers=1)  # TypeError pre-core
    assert g1.rover_zbo_coolers == 1
    # replace carries EVERY other field unchanged
    for f in dataclasses.fields(Genome):
        if f.name != "rover_zbo_coolers":
            assert getattr(g, f.name) == getattr(g1, f.name), f.name
    # the cooler ALONE is component hardware
    assert g1.is_component_designed
    # publish-only-when-set: the legacy dict/fingerprint stay silent
    assert g1.as_dict()["rover_zbo_coolers"] == 1
    assert "rover_zbo_coolers" not in g.as_dict()
    fp1 = json.loads(design_fingerprint(g1))
    fp0 = json.loads(design_fingerprint(g))
    assert fp1["rover_zbo_coolers"] == 1
    assert "rover_zbo_coolers" not in fp0
    assert design_fingerprint(g1) != design_fingerprint(g)  # it ROTATES


def test_e_mutate_never_invents_the_hardware() -> None:
    """(e) RED (17.4): the blind mutation ladder NEVER touches the field
    -- several real rng streams on a 0-parent AND a 1-parent: the child
    always equals the parent; and the twin discipline (the
    test_reactor_power precedent): two parents identical except the block
    take the SAME mutation stream, so every OTHER field agrees (no extra
    draws -- the witness replay).  Pre-core the booked parent cannot even
    be built (TypeError)."""
    plain = Genome(engine_name=NTP, traits=dict(TRAITS))
    booked = dataclasses.replace(plain, rover_zbo_coolers=1)  # TypeError
    for salt in ("genome:zbo-a1", "genome:zbo-a2", "genome:zbo-a3"):
        c_plain = plain.mutate(_rng(salt), 2)
        c_booked = booked.mutate(_rng(salt), 2)
        # the field rides UNCHANGED through the blind ladder
        assert c_plain.rover_zbo_coolers == 0, salt
        assert c_booked.rover_zbo_coolers == 1, salt
        # no extra draws: every other field agrees between the twins
        assert c_plain.engine_name == c_booked.engine_name
        assert c_plain.stages == c_booked.stages
        assert c_plain.dry_kg == c_booked.dry_kg
        assert c_plain.rover_count == c_booked.rover_count
        assert c_plain.fuel_frac == c_booked.fuel_frac
        assert c_plain.hold_frac == c_booked.hold_frac
        assert c_plain.engines == c_booked.engines
        assert c_plain.traits == c_booked.traits


# ---------------- (f) apply_design: parse / clamp / inherit ------------------


def test_f_apply_design_parses_clamps_and_inherits() -> None:
    """(f) RED (17.4): the design channel parses `rover_zbo_coolers`
    with the reactor_blocks discipline -- int coercion, clamp [0, 1],
    non-coercible garbage keeps the PARENT's value, omission INHERITS.
    Pre-core apply_design silently IGNORES the unknown key, so the honest
    RED is the missing field on the returned genome (AttributeError),
    not an exception.  Post-landing every proposal below is quiet."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "F-Z1", ROVER_STAR, ROVER_PLANET)
    # a plain parent: the provided value lands
    g = sim.apply_design(ship, {"rover_zbo_coolers": 1})
    assert g.rover_zbo_coolers == 1  # AttributeError pre-core
    # coercible-but-out-of-band proposals CLAMP (never the parent's 0)
    assert sim.apply_design(ship, {"rover_zbo_coolers": 5}).rover_zbo_coolers == 1
    assert sim.apply_design(ship, {"rover_zbo_coolers": 2.7}).rover_zbo_coolers == 1
    assert sim.apply_design(ship, {"rover_zbo_coolers": -3}).rover_zbo_coolers == 0
    # non-coercible garbage: quiet, keeps the parent's value (0 here)
    assert sim.apply_design(
        ship, {"rover_zbo_coolers": None}
    ).rover_zbo_coolers == 0
    assert sim.apply_design(
        ship, {"rover_zbo_coolers": "garbage"}
    ).rover_zbo_coolers == 0
    # omission inherits the parent's value (0-parent -> 0)
    assert sim.apply_design(
        ship, {"engine": ION}
    ).rover_zbo_coolers == 0
    # a parent carrying the block: omission inherits 1 ...
    ship.genome = sim.apply_design(ship, {"rover_zbo_coolers": 1})
    assert sim.apply_design(ship, {}).rover_zbo_coolers == 1
    assert sim.apply_design(
        ship, {"engine": ION}
    ).rover_zbo_coolers == 1
    # ... garbage keeps the 1 (the parent's hardware) ...
    assert sim.apply_design(
        ship, {"rover_zbo_coolers": "garbage"}
    ).rover_zbo_coolers == 1
    # ... and a NEGATIVE proposal CLAMPS to 0 (the clamp, not the fallback)
    assert sim.apply_design(
        ship, {"rover_zbo_coolers": -3}
    ).rover_zbo_coolers == 0


# ---------------- (g) design_limits: BOTH books carry the band ---------------


def test_g_design_limits_both_books_carry_the_band() -> None:
    """(g) RED (17.4, the mirror rule): the observation's design_limits
    AND the Bot's conservative default mirror both gain the band
    "rover_zbo_coolers": [0, 1] == [0, DRONE_ZBO_MAX] (one source; the
    repo_hygiene mirror pin is extended with a dated note in the CORE's
    commit).  Pre-core the key does not exist (KeyError)."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "G-Z1", ROVER_STAR, ROVER_PLANET)
    obs = sim._bot_observation(ship)  # the test_stage_spent_cycle idiom
    limits = obs["design_limits"]
    assert limits["rover_zbo_coolers"] == [0, 1]  # KeyError pre-core
    # the mirror rule: the client bot's own conservative defaults carry
    # the SAME band (test_repo_hygiene constructs the Bot this way)
    from vnp_sim.units.my_bot import Bot

    bot = Bot(
        ship_id="probe-01",
        intel={"stars": [], "planets": []},
        rng=None,
    )
    assert bot.design_limits["rover_zbo_coolers"] == [0, 1]
    # one source: the band is the drone module's own ceiling (17.2)
    assert [0, 1] == [0, _drone.DRONE_ZBO_MAX]


# ---------------- (h) 3-R: the Unit save/load roundtrip ---------------------


def test_h_legacy_unit_save_stays_byte_identical() -> None:
    """(h) GREEN anchor (17.4): a plain unit's to_dict carries NO
    "zbo_coolers" key and round-trips identity -- the legacy-save fence
    (byte-identical saves at count 0).  Green TODAY; must STAY green
    post-core."""
    w = _world()
    unit = w.spawn_unit()
    data = unit.to_dict()
    assert "zbo_coolers" not in data
    assert Unit.from_dict(data, type(unit.brain)).to_dict() == data


def test_h_unit_three_r_roundtrip() -> None:
    """(h) RED (17.4): the 3-R roundtrip -- a unit spawned with
    zbo_coolers=1 (the WorldState.spawn_unit scene idiom) serializes the
    count, from_dict restores it, a keyless LEGACY dict reads the honest
    0 and a count-0 unit never writes the key.  Pre-core the spawn
    keyword does not exist (TypeError)."""
    w = _world()
    unit = w.spawn_unit(unit_id="u-zbo", zbo_coolers=1)  # TypeError pre-core
    assert unit.zbo_coolers == 1
    data = unit.to_dict()
    assert data["zbo_coolers"] == 1
    restored = Unit.from_dict(data, type(unit.brain))
    assert restored.zbo_coolers == 1
    # a PRE-SLICE dict (no key) resumes at the honest 0 -- no invented age
    legacy = w.spawn_unit(unit_id="u-legacy")
    legacy_data = legacy.to_dict()
    assert "zbo_coolers" not in legacy_data
    assert Unit.from_dict(legacy_data, type(legacy.brain)).zbo_coolers == 0


# ---------------- (i) the spawn threading ------------------------------------


def test_i_spawn_unit_threads_and_clamps() -> None:
    """(i) RED (17.4): WorldState.spawn_unit threads the keyword to the
    Unit with the drop_tanks clamp idiom -- 1 lands as 1, 99 clamps to
    the single block.  Pre-core the keyword does not exist (TypeError)."""
    w = _world()
    a = w.spawn_unit(unit_id="u-z1", zbo_coolers=1)  # TypeError pre-core
    assert a.zbo_coolers == 1
    b = w.spawn_unit(unit_id="u-z99", zbo_coolers=99)
    assert b.zbo_coolers == 1  # max(0, min(1, int(99)))
    c = w.spawn_unit(unit_id="u-z0")
    assert c.zbo_coolers == 0


def test_i_spawn_drone_threads_the_count() -> None:
    """(i) RED (17.4): sim.spawn_drone threads its zbo_coolers keyword
    through surface.spawn_unit to the drone unit (the drop_tanks
    precedent: the returned unit carries the count).  Pre-core the
    keyword does not exist (TypeError)."""
    sim = SimState.create(SEED)  # the test_drone_flights idiom
    unit = sim.spawn_drone(ROVER_PLANET, 0, zbo_coolers=1)  # TypeError
    assert unit.id.startswith("drone-")
    assert unit.zbo_coolers == 1


def test_i_fabricate_rover_reads_the_ship_genome() -> None:
    """(i) RED (17.4): _fabricate_rover's SPARE branch (ungated,
    rover_slots > 0 -- the test_cryo_route_hours white-box idiom) prints
    a rover carrying the SHIP GENOME's clamped count: a genome with the
    block prints a 1-rover, the plain legacy genome prints a 0-rover.
    Pre-core the genome field does not exist (TypeError at replace)."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "I-F1", ROVER_STAR, ROVER_PLANET)
    ship.genome = dataclasses.replace(
        ship.genome, rover_zbo_coolers=1
    )  # TypeError pre-core: the field does not exist
    rover = _spawn_rover(sim, ship)
    assert rover.zbo_coolers == 1  # the genome's count, threaded
    # the SAME scene with the plain legacy genome prints a 0-rover
    ship2 = _uniform(sim, "I-F2", ROVER_STAR, ROVER_PLANET)
    rover2 = _spawn_rover(sim, ship2)
    assert rover2.zbo_coolers == 0


# ---------------- (j) rover_cooler_tick: the pure 17.5 helper ----------------


def test_j_pure_function_repeat_identical() -> None:
    """(j) RED (17.5, I-3/I-5): the helper is a CLOSED FORM -- the same
    inputs produce the IDENTICAL tuple (exact ==, call after call), and
    interleaving the other cases never drifts the first result (no
    module state, no clocks, no RNG).  Pre-core the name does not exist
    (AttributeError)."""
    tick = cryo.rover_cooler_tick  # AttributeError pre-core
    args = (211.16, 20.0, 20.3, 100.0, 5.0, 60.0)
    first = tick(*args)
    assert first == tick(*args)  # the repeat call: bit-identical
    # interleave the other paths, then re-read the reference case
    tick(0.0, 20.0, 20.3, 100.0, 5.0, 60.0)
    tick(211.16, 0.0, 20.3, 100.0, 5.0, 60.0)
    tick(10.0, 20.0, 20.3, 5.0, 5.0, 60.0)
    assert tick(*args) == first  # no module state changed anything
    assert len(first) == 4  # (net_heat_w, draw_w, draw_kwh, on)


def test_j_reference_case_contract_numbers() -> None:
    """(j) RED (17.5/17.8): the reference case -- the canon's own plate:
    heat 211.16 W (the 290 K day of the 24 t/234.7 m2 tank), lift 20 W,
    LH2 at 20.3 K, a 100 kWh pack over the 5 kWh survival floor, a 60 s
    tick: the cooler runs, nets 191.16 W, draws the DERIVED 1198.115228
    W, books 0.019969 kWh.  Pre-core the name does not exist."""
    tick = cryo.rover_cooler_tick  # AttributeError pre-core
    net, draw_w, draw_kwh, on = tick(211.16, 20.0, 20.3, 100.0, 5.0, 60.0)
    assert on is True
    assert round(net, 6) == 191.16  # the canon 17.8 net band
    assert net == pytest.approx(211.16 - 20.0, abs=1e-9)
    # the draw is the COP school's own number -- DERIVED, never a literal
    assert draw_w == cryo.zbo_watts(20.0, cryo.LH2_TSAT_K)
    assert round(draw_w, 6) == 1198.115228  # the canon 17.8 band
    assert round(draw_kwh, 6) == 0.019969  # the canon 17.8 per-tick band
    assert draw_kwh == pytest.approx(draw_w * 60.0 / 3.6e6, rel=1e-12)


def test_j_reserve_zbo_moment_and_cold_paths() -> None:
    """(j) RED (17.5/17.3.7): the reserve discipline -- at the 5 kWh
    survival floor the machine pauses (on False, the passive heat passes
    through untouched); the knife edge: energy - floor == draw_kwh is
    still ON (>=, not >); heat <= lift at ON is the full ZBO moment
    (net EXACTLY 0.0); and the cold paths -- no heat or no lift burns
    NOTHING.  Pre-core the name does not exist."""
    tick = cryo.rover_cooler_tick  # AttributeError pre-core
    draw_w = cryo.zbo_watts(20.0, cryo.LH2_TSAT_K)
    draw_kwh = draw_w * 60.0 / 3.6e6
    # the reserve: the pack at the floor -> the machine pauses
    net, _w, _k, on = tick(211.16, 20.0, 20.3, 5.0, 5.0, 60.0)
    assert on is False
    assert net == pytest.approx(211.16, abs=1e-9)  # the passive heat passes
    # the knife edge: the boundary point floor + draw_kwh is ON (the >=
    # comparison, not >).  The float sum 5.0 + 0.0199686 rounds one ulp
    # UP (verified: energy - floor == draw_kwh + 2.3e-16), so the point
    # reads ON under either evaluation form of the 17.5 predicate; a
    # hair below it the machine pauses.
    _n, _w2, _k2, on_edge = tick(
        211.16, 20.0, 20.3, 5.0 + draw_kwh, 5.0, 60.0
    )
    assert on_edge is True
    _n3, _w3, _k3, on_below = tick(
        211.16, 20.0, 20.3, 5.0 + draw_kwh - 1e-9, 5.0, 60.0
    )
    assert on_below is False
    # the ZBO moment: heat <= lift at ON -> net EXACTLY 0.0
    net_zbo, _wz, _kz, on_zbo = tick(10.0, 20.0, 20.3, 100.0, 5.0, 60.0)
    assert on_zbo is True
    assert net_zbo == 0.0
    # the cold paths: no heat / no lift -> nothing runs, nothing burns
    assert tick(0.0, 20.0, 20.3, 100.0, 5.0, 60.0) == (0.0, 0.0, 0.0, False)
    assert tick(211.16, 0.0, 20.3, 100.0, 5.0, 60.0) == (
        211.16, 0.0, 0.0, False,
    )
