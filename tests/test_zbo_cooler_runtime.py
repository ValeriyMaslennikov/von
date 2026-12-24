"""N46-S2 (night 46): the RED-side test matrix of the D-1 ZBO-COOLER batch
(canon 17) -- the RUNTIME side of "the cryo-cooler as a designed rover
component": the night-44 amendment ended the surface tank's story at the
PASSIVE vent ("build_research_drone books NO cryo-cooler -- the battery
never funds the boil"), and canon 17 gives that hardware an honest
existence: ONE 20 K turbo-Brayton block, booked inside the rover frame by
the design channel (the S1 twin matrix), fed from the craft's OWN energy
book, intercepting the surface ingress by the COP school (14.6) and
respecting the SAME 5 kWh survival floor the bus heaters keep.

Contract source (authoritative, fixed BEFORE the core):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 17 -- the gate (17.1: no
new gate, everything rides VON_CRYO), the hardware (17.2: 20 W lift at
20 K [NTRS 20220009350], 88 kg [Hill 2007], ONE block), the pure tick
helper and the world wiring (17.5), the observability (17.6), the numeric
pins (17.8) and THE PIN LIST 17.9-N46-S2 (a)-(i); section 15.3 is the
passive boil this batch EXTENDS (the surface_tank_heat_w /
pool_tank_area_m2 seam of night 44).  The core (rover_cooler_tick, the
Unit field, the state.py tick wiring, the view keys) is written IN
PARALLEL by the main agent; this matrix documents the CONTRACT and must
fail against the current kernel for the EXPECTED reasons (the
test_cryo_drift.py / test_cryo_route_hours.py precedent: the matrix lands
BEFORE the core, the core greens it).

The doctrine the batch pins (section 17, one honest book per tick):

  - ONE source for tick and views: vnp_sim.engineering.cryo.rover_cooler_tick
    (heat_w, lift_w, t_sat_k, energy_kwh, floor_kwh, tick_s) ->
    (net_heat_w, draw_w, draw_kwh, on).  No benefit -> no burn (heat<=1e-9
    or lift<=0 draws nothing); draw_w = zbo_watts(lift_w, t_sat_k) (the
    14.6 COP school -- 20 W at 20.3 K costs 1198.1 W); draw_kwh =
    draw_w*tick_s/3.6e6; ON iff energy - floor >= draw_kwh (the heaters'
    5 kWh reserve is inviolable -- a real Brayton runs full tick or OFF);
    ON -> intercept = min(heat, lift), net = max(0, heat - lift).
  - The world tick (state.py advance, INSIDE the 15.3 block, between the
    passive heat computation and the boil debit) runs ONLY behind
    getattr(unit, "zbo_coolers", 0) > 0 AND the CRYO gate AND
    unit.fuel_kg > 0.0: lift = n * 20.0 W; ON -> the pack pays draw_kwh
    (energy_kwh -=, energy_out_kwh += -- the firewall books), the warm
    side soaks into the lumped bus node (+draw_w*60/4.2e6 K -- the
    documented ONE-TICK q_par lag: the injection lands after this tick's
    passive read, before the debit); the boil runs on the NET heat.
    Legacy units (no flag) and gate-off runs: NOT ONE new statement.
  - The views publish additive keys ONLY when the block exists AND the
    gate is on: zbo_lift_w (round 1), zbo_draw_w (round 1), cooler_on
    (a PURE re-derivation of the same helper on the CURRENT pack and
    climate at observation time -- no stored state, no invented age),
    and drift_kg_day becomes the NET rate for a block rover (a rover
    WITHOUT the block keeps the night-44 passive rate byte-identically).
  - The numbers (17.8, derived in-test from the single homes): COP(20.3)
    = 0.0166929; draw 1198.1 W; 0.019969 kWh per ON tick; dT bus
    +0.017116 K per ON tick; the intercept 3.880 kg/sol, climate-free.

The exact pinned API (the names the core must land; the new pure helper is
touched ONLY through the lazy `_cryo()` accessor and plain attribute
reads, so this FILE collects cleanly against the pre-core kernel -- the
N43/N44 discipline):

  module vnp_sim.engineering.cryo:
    rover_cooler_tick(heat_w, lift_w, t_sat_k, energy_kwh, floor_kwh,
                      tick_s) -> (net_heat_w, draw_w, draw_kwh, on)
  Unit: __init__(..., zbo_coolers: int = 0)  (getattr-guarded readers)
  world/state.py advance(): the interception statements inside the 15.3
    block (see the doctrine above); to_view: the three additive keys and
    the NET drift_kg_day for a block rover.
  universe/sim.py rover_info: the same three additive keys + the NET
    drift via the same helper.
  Ship genome: rover_zbo_coolers: int = 0 (design channel; the (g) scene
    sets it via dataclasses.replace BEFORE deploy so the fabricated rover
    carries the block).

Oracle discipline: every number is either the kernel's own pure function
(surface_tank_heat_w, pool_tank_area_m2, zbo_watts, panel_health_of_dose,
the Unit constants -- all landed in nights 43/44) or THIS file's own
recurrence written with the SAME float operations the tick executes (the
`_heat_w` / `_draw_kwh` / `_dim_warm_tick_books` helpers below).  The ONE
typed literal is the canon 17.2 lift (20.0 W -- the S1 matrix pins its
kernel home
engineering.drone.DRONE_ZBO_LIFT_W; every hardcoded number below is a
round() sanity pin standing NEXT to its derivation).  The scenes freeze
the sol table on one plate (advance(0) the frozen night, advance(360)
the noon, advance(23) the dim-warm morning -- the environment is a pure
function of tick % 1440, so freezing the tick freezes the climate) and
pin the bus node at its equilibrium so every recorded input is written in
the test.  No wall clock, no RNG beyond the seeded worlds the fixtures
build.

Honest red/green table (verified on the pre-batch kernel, command:
`.venv/bin/python -m pytest tests/test_zbo_cooler_runtime.py -q` --
14 tests, 5 passed, 9 failed, 4.5 s, every failure for its expected
reason):

    (a) GREEN -- test_a_legacy_byte_path_matches_the_passive_pins: the
                 cooler-less rover on the noon cryo plate books the
                 EXACT 15.3 passive pins (the probe-verified N44 numbers)
                 -- the byte-path the new branch must not touch; green
                 today and must STAY green.
    (a) GREEN -- test_a_gate_off_hardware_exists_physics_off: a flagged
                 rover at VON_CRYO=0 books the gate-off legacy verbatim
                 (no debit -- the night-44 test_m anchor) and is
                 byte-identical to its cooler-less twin; green today,
                 must STAY green.
    (b) RED   -- test_b_unit_ctor_carries_the_count: TypeError --
                 Unit.__init__() got an unexpected keyword argument
                 'zbo_coolers' (the field does not exist yet).
    (b) RED   -- test_b_on_tick_intercepts_exactly: AssertionError --
                 the tank vents the FULL passive boil (the books carry no
                 interception: the fuel/boiled assert fails first);
                 post-core the net boil, the 0.019969 kWh draw, the
                 energy_out write and the +0.017116 K soak must hold.
    (c) GREEN -- test_c_reserve_floor_off_tick: the pack at the floor on
                 the night plate is fully passive and the twin-isolated
                 books are byte-identical -- the reserve fence, green
                 today, must STAY green (the core may never breach it).
    (c) RED   -- test_c_boundary_is_inclusive_pure_pin: AttributeError --
                 module 'vnp_sim.engineering.cryo' has no attribute
                 'rover_cooler_tick' (the exact >= boundary and the
                 empty-benefit clauses are the helper's own contract).
    (c) RED   -- test_c_boundary_bracket_world_noon: AssertionError --
                 "the ON unit pays exactly one tick's draw" (the books
                 carry no interception: the ON-side unit books the OFF
                 side verbatim; the bracket itself lands, the derived
                 live pack reads 5.019969587 == floor + draw + 1e-6
                 exactly); post-core the ON unit pays and soaks, the OFF
                 unit does not.
    (d) RED   -- test_d_zbo_moment_pure_helper_pins: AttributeError (the
                 same missing name); the ZBO moment (heat <= lift -> net
                 0.0 at ON), the empty-benefit clauses, the >= boundary
                 and the 17.8 reference numbers are pinned pure.
    (e) RED   -- test_e_reserve_walk_never_breaks_the_floor: AttributeError
                 (the recurrence predicts through the helper, at the
                 first loop tick); post-core the 40-tick dim-warm walk
                 must keep the pack above the floor on every tick, bank
                 exactly draw_kwh per ON tick into the twin difference
                 and STOP when the margin is under one tick's draw
                 (the duty cycle).
    (f) RED   -- test_f_cooler_view_publishes_net_and_duty_state:
                 AssertionError -- the snapshot dump carries none of the
                 three keys today; post-core they publish with the NET
                 drift (both sides derived with the same helper) and
                 cooler_on follows the pack.
    (f) GREEN -- test_f_no_cooler_and_gate_off_publish_nothing: the
                 cooler-less rover keeps the night-44 passive drift and
                 no new keys; gate-off publishes nothing at all -- green
                 today, must STAY green.
    (g) RED   -- test_g_ship_rover_info_carries_the_keys: TypeError --
                 "Genome.__init__() got an unexpected keyword argument
                 'rover_zbo_coolers'" (the genome field does not exist
                 yet); post-core the deployed rover carries the block
                 and its ship-side telemetry publishes the same three
                 keys plus the NET drift.
    (h) RED   -- test_h_conservation_over_night_ticks: AssertionError --
                 the cooler unit's fuel book is the passive 24-tick sum
                 (no interception); the twin's half and the firewall
                 identity itself run green today and must STAY green.
    (i) GREEN -- test_i_determinism_identical_scenes_identical_books:
                 the same scene built twice (spawn order swapped) books
                 identically -- trivially green today (the flag is
                 inert); post-core the interception must introduce NO
                 order dependence, and this anchor must STAY green.

Contract ambiguities and the honest readings this matrix pins (the
minimal reconciliations, listed for the core's author):

  1. The 17.8 "290-K day" reference prices the bus at its 280 K design
     point (T_BUS_K), not at 290 K: surface_tank_heat_w(A_24t, 20.3,
     290, 290) = 212.5 W, while (290, 280) reads 211.16 W == the
     canon's own 211.2 W / 41.0 kg/sol (the (210, 280) night twin reads
     83.55 W == the canon's 83.6 W / 16.2 kg/sol).  The (d) pure pin
     derives the bus at T_BUS_K.
  2. The (a) gate-off twin "fully passive" reads as canon 17.1's own
     words: "the gate off -- no interception, no keys, the construction
     exists, the physics is off".  The WHOLE 15.3 node is gated
     (cryo_cfg is None at VON_CRYO=0 -- the night-44 test_m anchor: the
     tank never debits), so the pinned gate-off books are the NO-boil
     legacy, byte-identical between the flagged and the plain rover.
  3. The (d) in-world ZBO moment is NOT constructible on the honest
     surface: the MLI term alone (ambient 203-263 K -> 42-119 W over the
     234.7 m2 core sphere) exceeds the 20 W lift at EVERY tick of the
     sol curve, and the bus node never leaves the 253 K radiator-floor
     band; full ZBO needs ambient < 20.3 K AND bus < ~168 K -- both
     out-of-band.  The pin takes the task's own escape hatch: the PURE
     helper pin (heat 15 W <= lift -> net 0.0 at ON) plus the warm-world
     net>0 scene in (b), and records the honest boundary as a derived
     assertion (even the coldest honest plate dwarfs the lift -- canon
     17.8's "one block is honestly PARTIAL").
  4. The exact >= boundary of the reserve gate is pinned at the HELPER
     level; in-world the boundary is bracketed at +/-1e-6 kWh because
     the tick's own charge/idle float algebra sits between the test's
     pack write and the helper's read (the noon plate charges +0.16
     kWh/tick, and at night the HEATER discipline clamps the live pack
     AT the floor every cold tick -- canon 17.8's own line: "the nights
     eat the pack down to the floor, the farm pays by day" -- so at
     night the cooler can never run at all; the duty is day-only).
  5. "Key absence" in the views: UnitView is a pydantic model -- the
     dump always carries its Optional fields, so absence is pinned as
     the None sentinel, the same convention the night-44 drift_kg_day /
     boiled_kg keys already publish at gate-off.
  6. The runtime scenes place the flag by direct attribute assignment
     (the white-box idiom the world tests already use for fuel / pack /
     temp); the spawn-seam wiring itself (spawn_unit / _fabricate_rover
     / spawn_drone carrying the clamped count) is the S1 matrix's (i)
     pin -- this matrix owns exactly ONE wiring pin, the ship genome ->
     the fabricated rover of scene (g).
  7. The (e) duty scene uses the tick-23 dim-warm plate: the sol table
     has NO warm-no-charge tick (warm <=> flux > 1/12 <=> charge), so
     the honest exercisable duty point is a warm-but-dim morning where
     the 0.019969 kWh draw exceeds the 0.01603 kWh charge and the pack
     walks DOWN to the stop -- the only plate where the "once under
     floor+draw the cooler stops" clause is observable in-world.  The
     walk re-places the recorded state after the environment-freeze
     advance (the freeze tick's books are not counted), and the (h)
     conservation scene needs no freeze at all: a fresh WorldState is
     BORN on the tick-0 night plate, so every counted tick runs from the
     placed state (the first run of this matrix caught a freeze-tick
     off-by-one in (h) exactly there -- 24 vs 25 ticks of passive boil).
"""

from __future__ import annotations

import dataclasses

import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.core.si import TICK_SECONDS, TICKS_PER_YEAR
from vnp_sim.engineering.components import REAGENTS
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.units.unit import (
    BATTERY_KWH,
    DRONE_BUS_CP_J_K,
    DRONE_COOL_FLOOR_C,
    DRONE_FUEL_CAP_KG,
    DROP_TANK_CAP_KG,
    HEATER_ENERGY_FLOOR_KWH,
    HEATER_KWH_PER_TICK,
    IDLE_DRAIN_PER_TICK,
    SOLAR_ETA,
    SOLAR_M2,
    Unit,
    panel_health_of_dose,
)
from vnp_sim.universe.sim import SimState, rover_unit_id
from vnp_sim.world import environment
from vnp_sim.world.state import WorldState

# NOTE (RED discipline): vnp_sim.engineering.cryo.rover_cooler_tick, the
# Unit.zbo_coolers field, the genome's rover_zbo_coolers and the tick/view
# wiring are written IN PARALLEL with this matrix.  The helper is touched
# ONLY through the lazy `_cryo()` accessor inside the tests, so this file
# imports cleanly against the pre-core kernel and every pin fails for its
# own expected reason (AttributeError / TypeError / AssertionError),
# never an ImportError of this file.

SEED = 42  # the battery-default legacy universe (the conftest default)
# The surface plates (the sol table is a pure function of tick % 1440):
NIGHT_TICK = 0  # the frozen cold plate: flux 0.0, ambient -70 C (heaters on)
NOON_TICK = 360  # the frozen hot plate: flux 1.0, ambient -10 C
DIM_WARM_TICK = 23  # the dim morning: flux 0.1002, ambient -63.99 C (just
# above the -65 C heater cut: WARM, no heaters) whose 0.01603 kWh charge is
# smaller than the cooler's 0.019969 kWh draw -- the only plate where the
# pack walks DOWN toward the reserve stop on a warm bus.
LH2_DENSITY = REAGENTS["LH2"].density_kg_m3  # 71.0 (the B-1 catalog row)
# The canon 17.2 lift of ONE block [NTRS 20220009350: 20 W at 20 K].  The
# kernel's single home (engineering.drone.DRONE_ZBO_LIFT_W) is pinned by
# the S1 twin matrix; here it is the typed scene parameter.
_ZBO_LIFT_W = 20.0


def _cryo():
    """The parallel-in-flight core module (canon 17 extends the night-43
    module): imported INSIDE the tests so the file collects cleanly
    against the pre-core kernel (the N43/N44 discipline)."""
    import vnp_sim.engineering.cryo as cryo

    return cryo


# ---------------- the file's own recurrences (the tick's own ops) --------


def _heat_w(cryo, ambient_c: float, bus_c: float, fuel_kg: float,
            drop_tanks: int = 0) -> float:
    """The 15.3 passive ingress at the RECORDED plate inputs (the kernel's
    own two-term home; the bus node is the value the tick READS -- the
    pre-injection equilibrium, per the documented one-tick q_par lag)."""
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, drop_tanks, DROP_TANK_CAP_KG,
        fuel_kg, LH2_DENSITY,
    )
    return cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, ambient_c + 273.15, bus_c + 273.15
    )


def _draw_w(cryo) -> float:
    """The block's electric rating (the 14.6 COP school, one source)."""
    return cryo.zbo_watts(_ZBO_LIFT_W, cryo.LH2_TSAT_K)


def _draw_kwh(cryo) -> float:
    """The per-tick energy price of ONE full ON tick (tick_s = 60 s)."""
    return _draw_w(cryo) * TICK_SECONDS / 3.6e6


def _dt_c(cryo) -> float:
    """The warm side into the lumped bus node per ON tick (canon 17.5.4)."""
    return _draw_w(cryo) * TICK_SECONDS / DRONE_BUS_CP_J_K


def _dim_warm_tick_books(cryo, unit, heat_w: float):
    """One dim-warm tick's expected (live_pack, on, rated_draw_kwh) for
    `unit`, mirroring the kernel's own statement order: dose/health ->
    charge -> idle drain -> (no heaters: the plate is warm) -> the cooler
    helper on the LIVE pack.  Returns the pack the cooler READS plus its
    verdict.

    Dated reconciliation (post-core, the (c) pin's semantics adopted by
    the kernel): the helper's returned draw_kwh is now the BOOKED debit --
    0.0 whenever the machine pauses -- while this recurrence's margin
    arithmetic needs the machine's RATED appetite (a constant per tick).
    The returned third element is therefore the RATED draw (== the booked
    debit on every ON tick, the twin-difference bank either way)."""
    flux, _angle = environment.sun_state_sol(DIM_WARM_TICK)  # frozen plate
    dose_now = unit.panel_dose + flux / TICKS_PER_YEAR
    health = panel_health_of_dose(dose_now)
    added = flux * SOLAR_M2 * SOLAR_ETA / 60.0 * health
    energy = unit.energy_kwh + added  # room = 120 - pack >> added: no clamp
    drained = energy - IDLE_DRAIN_PER_TICK
    live = drained if drained > 0.0 else 0.0
    _net, _w, booked_kwh, on = cryo.rover_cooler_tick(
        heat_w, _ZBO_LIFT_W, cryo.LH2_TSAT_K, live,
        HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS,
    )
    rated = _draw_kwh(cryo)
    if on:
        assert booked_kwh == pytest.approx(rated, rel=1e-12), (
            "an ON tick books exactly the rated draw"
        )
    else:
        assert booked_kwh == 0.0, "an OFF tick books nothing (the (c) pin)"
    return live, on, rated


def _spawn_parked(world: WorldState, *, coolers: int = 0, fuel_kg: float,
                  energy_kwh: float, temp_c: float):
    """A parked rover on the plate (the white-box idiom: the flag, fuel,
    pack and bus node are the state the test writes; the brain sits in
    its survival Wait while the pack is under 25% of the battery)."""
    unit = world.spawn_unit()
    if coolers:
        # the white-box flag (the spawn-seam wiring is the S1 (i) pin)
        unit.zbo_coolers = int(coolers)
    unit.fuel_kg = float(fuel_kg)
    unit.energy_kwh = float(energy_kwh)
    unit.temp_c = float(temp_c)
    return unit


# ---------------- (a) the legacy byte-path: the passive 15.3 pins --------


def test_a_legacy_byte_path_matches_the_passive_pins() -> None:
    """(a) GREEN anchor (17.9-S2 (a); canon 17.1/15.3): a rover WITHOUT
    the block on the noon cryo plate books the EXACT passive 15.3 pins --
    the two-term vent at the recorded climate, the legacy-only energy
    writes, the equilibrium node untouched.  Green TODAY (the new branch
    adds not one statement for a cooler-less unit); the core must keep it
    so -- this is the byte-path fence."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    rover = _spawn_parked(world, fuel_kg=12_000.0, energy_kwh=BATTERY_KWH,
                          temp_c=-10.0)
    assert getattr(rover, "zbo_coolers", 0) == 0, "the legacy default is 0"
    world.advance(NOON_TICK)
    assert world.sun_flux == 1.0 and world.temperature_c == -10.0, (
        "scene guard: the frozen noon plate"
    )
    # the passive expectation at the recorded inputs (the noon climate,
    # the bus at its pre-tick equilibrium)
    heat = _heat_w(cryo, world.temperature_c, -10.0, rover.fuel_kg,
                   rover.drop_tanks)
    boil = heat / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    assert boil > 0.0, "scene guard: the noon plate boils"
    assert rover.fuel_kg == pytest.approx(12_000.0 - boil, rel=1e-9), (
        "the cooler-less tank vents the FULL passive rate"
    )
    assert rover.boiled_kg == pytest.approx(boil, abs=1e-12)
    assert rover.energy_kwh == pytest.approx(
        BATTERY_KWH - IDLE_DRAIN_PER_TICK, abs=1e-9
    ), "the drift never writes the pack"
    assert rover.energy_in_kwh == 0.0  # full pack: the charge clamps at 0
    assert rover.energy_out_kwh == pytest.approx(
        IDLE_DRAIN_PER_TICK, abs=1e-9
    ), "the noon pack's only energy write is the legacy idle drain"
    assert rover.temp_c == pytest.approx(-10.0, abs=1e-12), (
        "the equilibrium node is untouched"
    )


def test_a_gate_off_hardware_exists_physics_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) GREEN anchor, the twin (17.9-S2 (a); canon 17.1): a rover
    CARRYING the block at VON_CRYO=0 books the gate-off legacy verbatim
    -- the whole 15.3 node is gated (the night-44 test_m anchor: the tank
    never debits), the counter never moves, the pack carries only the
    legacy writes, and the books are byte-identical to the cooler-less
    twin in the same world.  Green TODAY; the core must keep it so
    ("the gate off -- no interception, no keys, the construction exists,
    the physics is off")."""
    cryo = _cryo()
    monkeypatch.setattr(cryo, "CRYO", False)
    world = WorldState(RngRegistry(SEED))
    plain = _spawn_parked(world, fuel_kg=12_000.0, energy_kwh=BATTERY_KWH,
                          temp_c=-10.0)
    flagged = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                            energy_kwh=BATTERY_KWH, temp_c=-10.0)
    world.advance(NOON_TICK)
    for unit in (plain, flagged):
        assert unit.fuel_kg == 12_000.0, (
            "gate off: the tank never debits (the night-44 anchor)"
        )
        assert getattr(unit, "boiled_kg", 0.0) == 0.0
        assert unit.energy_kwh == pytest.approx(
            BATTERY_KWH - IDLE_DRAIN_PER_TICK, abs=1e-9
        )
        assert unit.temp_c == pytest.approx(-10.0, abs=1e-12)
    # the flag adds NOTHING at gate off: byte-identical books
    assert flagged.fuel_kg == plain.fuel_kg
    assert flagged.energy_kwh == plain.energy_kwh
    assert flagged.energy_out_kwh == plain.energy_out_kwh
    assert flagged.temp_c == plain.temp_c
    # and the observation publishes no new keys at all
    dump = world.snapshot_for(flagged).unit.model_dump()
    assert dump.get("drift_kg_day") is None and dump.get("boiled_kg") is None
    assert dump.get("zbo_lift_w") is None
    assert dump.get("zbo_draw_w") is None
    assert dump.get("cooler_on") is None


# ---------------- (b) the ON tick + the hardware field -------------------


def test_b_unit_ctor_carries_the_count() -> None:
    """(b) RED, the hardware half (17.9-S2 (b); canon 17.3): the Unit
    constructor takes the block count -- `Unit(..., zbo_coolers: int =
    0)` -- and the default is the legacy 0 (a plain spawn reads 0 through
    the getattr guard; the spawn-seam clamp is the S1 (i) pin).  RED
    pre-core: TypeError (the field does not exist)."""
    rover = Unit("u-ctor", 0, 0, ScriptedBrain(), zbo_coolers=1)
    assert rover.zbo_coolers == 1
    assert rover.fuel_cap_kg == DRONE_FUEL_CAP_KG  # the ctor pins stay
    plain = Unit("u-plain", 0, 0, ScriptedBrain())
    assert getattr(plain, "zbo_coolers", 0) == 0, "the legacy default is 0"


def test_b_on_tick_intercepts_exactly() -> None:
    """(b) RED, the tick half (17.9-S2 (b); canon 17.5): ONE noon tick of
    a fueled block rover with a full pack: the tank vents the NET two-
    term rate (passive - 20 W exactly), the counter books the net boil,
    the pack pays draw_kwh (the 17.8 pin 0.019969, round 6), the firewall
    book energy_out grows by the same draw, and the warm side soaks
    +0.017116 K (round 6) into the bus node AFTER this tick's passive
    read (the documented one-tick q_par lag)."""
    cryo = _cryo()
    assert cryo.CRYO is True, "scene guard: the default gate is ON"
    world = WorldState(RngRegistry(SEED))
    rover = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                          energy_kwh=BATTERY_KWH, temp_c=-10.0)
    world.advance(NOON_TICK)
    assert world.sun_flux == 1.0 and world.temperature_c == -10.0, (
        "scene guard: the frozen noon plate"
    )
    # the recorded inputs: the noon climate, the bus at its PRE-injection
    # equilibrium (the tick's passive read precedes the injection)
    heat = _heat_w(cryo, world.temperature_c, -10.0, rover.fuel_kg,
                   rover.drop_tanks)
    assert heat > _ZBO_LIFT_W, "scene guard: the noon plate is a PARTIAL intercept"
    draw_kwh = _draw_kwh(cryo)
    dt_c = _dt_c(cryo)
    assert round(draw_kwh, 6) == 0.019969  # the 17.8 pin, next to the source
    assert round(dt_c, 6) == 0.017116  # the 17.8 pin, next to the source
    net_boil = (heat - _ZBO_LIFT_W) / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    passive_boil = heat / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    intercept = passive_boil - net_boil
    assert intercept == pytest.approx(
        _ZBO_LIFT_W / cryo.LH2_HVAP_J_KG * TICK_SECONDS, rel=1e-9
    ), "the intercept is exactly the lift's own boil, climate-free"
    assert round(
        _ZBO_LIFT_W / cryo.LH2_HVAP_J_KG * 86400.0, 3
    ) == 3.880  # the 17.8 rate pin, next to the source
    # --- THE BOOKS -----------------------------------------------------
    assert rover.fuel_kg == pytest.approx(12_000.0 - net_boil, rel=1e-9), (
        "the tank vents the NET rate (passive - lift)"
    )
    assert rover.boiled_kg == pytest.approx(net_boil, abs=1e-12), (
        "the counter books the NET boil"
    )
    live = BATTERY_KWH - IDLE_DRAIN_PER_TICK  # the pack at the cooler's read
    assert rover.energy_kwh == pytest.approx(live - draw_kwh, abs=1e-9), (
        "the pack pays the draw (the floor discipline above it)"
    )
    assert rover.energy_out_kwh == pytest.approx(
        IDLE_DRAIN_PER_TICK + draw_kwh, abs=1e-9
    ), "the firewall book sees the draw"
    assert rover.energy_in_kwh == 0.0  # full pack: the charge clamps at 0
    assert rover.temp_c == pytest.approx(-10.0 + dt_c, abs=1e-9), (
        "the warm side soaks into the bus node after the passive read"
    )


# ---------------- (c) the reserve: OFF at the floor, the >= boundary ----


def test_c_reserve_floor_off_tick() -> None:
    """(c) GREEN anchor (17.9-S2 (c); canon 17.5): the pack AT the
    survival floor on the frozen night plate is fully passive -- the
    cooler draws nothing (the helper reads the post-idle book 4.997 <
    floor), the tank vents the passive rate, the node is untouched by the
    cooler, and the flagged rover's books are byte-identical to its
    cooler-less twin in the same world.  Green TODAY (nothing exists to
    differ); post-core this is the fence the reserve gate must hold."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    twin = _spawn_parked(world, fuel_kg=12_000.0,
                         energy_kwh=HEATER_ENERGY_FLOOR_KWH,
                         temp_c=DRONE_COOL_FLOOR_C)
    rover = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                          energy_kwh=HEATER_ENERGY_FLOOR_KWH,
                          temp_c=DRONE_COOL_FLOOR_C)
    world.advance(NIGHT_TICK)
    assert world.sun_flux == 0.0 and world.temperature_c == -70.0, (
        "scene guard: the frozen night plate"
    )
    heat = _heat_w(cryo, world.temperature_c, DRONE_COOL_FLOOR_C,
                   rover.fuel_kg, rover.drop_tanks)
    boil = heat / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    # the legacy night writes: the idle drain; the heaters QUIT at/below
    # the floor (the same reserve), so the cooler reads 5.0 - 0.003 < floor
    live = HEATER_ENERGY_FLOOR_KWH - IDLE_DRAIN_PER_TICK
    for unit, name in ((twin, "twin"), (rover, "flagged")):
        assert unit.fuel_kg == pytest.approx(12_000.0 - boil, rel=1e-9), (
            f"{name}: the passive vent stands at the reserve"
        )
        assert unit.boiled_kg == pytest.approx(boil, abs=1e-12)
        assert unit.energy_kwh == pytest.approx(live, abs=1e-9), (
            f"{name}: the cooler never touches the reserve"
        )
        assert unit.temp_c == pytest.approx(DRONE_COOL_FLOOR_C, abs=1e-12), (
            f"{name}: the node is untouched (no injection at OFF)"
        )
    # the twin isolation: the flagged rover books the twin byte-identically
    assert rover.fuel_kg == twin.fuel_kg
    assert rover.energy_kwh == twin.energy_kwh
    assert rover.energy_out_kwh == twin.energy_out_kwh
    assert rover.temp_c == twin.temp_c


def test_c_boundary_is_inclusive_pure_pin() -> None:
    """(c) RED, the pure boundary (17.9-S2 (c); canon 17.5): the ON gate
    is INCLUSIVE -- `energy - floor >= draw_kwh` -- and the empty-benefit
    clauses draw nothing.  RED pre-core: AttributeError (the helper is
    the missing name)."""
    cryo = _cryo()
    tick = cryo.rover_cooler_tick
    t_sat = cryo.LH2_TSAT_K
    pack = 100.0  # any pack far above the floor
    # the empty-benefit clauses: no heat (or no lift) -> OFF, nothing drawn
    assert tick(0.0, _ZBO_LIFT_W, t_sat, pack, HEATER_ENERGY_FLOOR_KWH,
                TICK_SECONDS) == (0.0, 0.0, 0.0, False)
    assert tick(0.9e-9, _ZBO_LIFT_W, t_sat, pack, HEATER_ENERGY_FLOOR_KWH,
                TICK_SECONDS) == (0.9e-9, 0.0, 0.0, False)
    assert tick(150.0, 0.0, t_sat, pack, HEATER_ENERGY_FLOOR_KWH,
                TICK_SECONDS) == (150.0, 0.0, 0.0, False)
    assert tick(150.0, -1.0, t_sat, pack, HEATER_ENERGY_FLOOR_KWH,
                TICK_SECONDS) == (150.0, 0.0, 0.0, False)
    # THE BOUNDARY IS >=: exactly one tick's draw above the floor -> ON
    draw_kwh = _draw_kwh(cryo)
    _net, w, kwh, on = tick(150.0, _ZBO_LIFT_W, t_sat,
                            HEATER_ENERGY_FLOOR_KWH + draw_kwh,
                            HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS)
    assert on is True, "the boundary is INCLUSIVE (>=)"
    assert w == pytest.approx(_draw_w(cryo), rel=1e-12)
    assert kwh == pytest.approx(draw_kwh, rel=1e-12)
    # a hair below -> OFF, and NOTHING is drawn
    _net, w, kwh, on = tick(150.0, _ZBO_LIFT_W, t_sat,
                            HEATER_ENERGY_FLOOR_KWH + draw_kwh - 1e-9,
                            HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS)
    assert on is False
    assert (w, kwh) == (0.0, 0.0), "an OFF tick draws nothing"


def test_c_boundary_bracket_world_noon() -> None:
    """(c) RED, the world bracket (17.9-S2 (c); canon 17.5): two flagged
    rovers on the noon plate whose LIVE packs at the cooler's read sit
    1e-6 kWh under / over the exact boundary (the pre-cooler charge and
    idle algebra is derived in-test with the kernel's own ops -- the
    recorded float sequence between the test's write and the helper's
    read).  The ON unit pays the draw and soaks its node; the OFF unit
    books the passive legacy verbatim.  RED pre-core: both book the OFF
    side (no branch exists)."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    off_unit = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                             energy_kwh=0.0, temp_c=-10.0)
    on_unit = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                            energy_kwh=0.0, temp_c=-10.0)
    # the noon charge, derived with the kernel's own float sequence (a
    # fresh unit's panel_dose is 0; the room clamp never binds here)
    flux = 1.0
    health = panel_health_of_dose(flux / TICKS_PER_YEAR)
    added = flux * SOLAR_M2 * SOLAR_ETA / 60.0 * health
    draw_kwh = _draw_kwh(cryo)
    base = HEATER_ENERGY_FLOOR_KWH + draw_kwh + IDLE_DRAIN_PER_TICK - added
    off_unit.energy_kwh = base - 1e-6  # live == floor + draw - 1e-6 -> OFF
    on_unit.energy_kwh = base + 1e-6  # live == floor + draw + 1e-6 -> ON
    # the PRE-tick packs (the charge/idle algebra the tick itself applies)
    pack_off = off_unit.energy_kwh
    pack_on = on_unit.energy_kwh

    def _live(pack: float) -> float:
        return (pack + added) - IDLE_DRAIN_PER_TICK

    world.advance(NOON_TICK)
    assert world.sun_flux == 1.0 and world.temperature_c == -10.0
    heat = _heat_w(cryo, world.temperature_c, -10.0, on_unit.fuel_kg,
                   on_unit.drop_tanks)
    passive_boil = heat / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    net_boil = (heat - _ZBO_LIFT_W) / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    # --- the OFF side: the passive legacy, untouched by the cooler ------
    assert off_unit.energy_kwh == pytest.approx(_live(pack_off), abs=1e-9), (
        "the OFF unit pays nothing"
    )
    assert off_unit.fuel_kg == pytest.approx(12_000.0 - passive_boil, rel=1e-9)
    assert off_unit.temp_c == pytest.approx(-10.0, abs=1e-12)
    # --- the ON side: the draw and the soak ------------------------------
    assert on_unit.energy_kwh == pytest.approx(
        _live(pack_on) - draw_kwh, abs=1e-9
    ), "the ON unit pays exactly one tick's draw"
    assert on_unit.energy_kwh >= HEATER_ENERGY_FLOOR_KWH, (
        "the boundary tick lands ON the floor, never through it"
    )
    assert on_unit.fuel_kg == pytest.approx(12_000.0 - net_boil, rel=1e-9)
    assert on_unit.temp_c == pytest.approx(-10.0 + _dt_c(cryo), abs=1e-9), (
        "the ON unit's node soaks the warm side"
    )
    assert off_unit.temp_c != pytest.approx(on_unit.temp_c, abs=1e-6)


# ---------------- (d) the ZBO moment + the 17.8 reference ---------------


def test_d_zbo_moment_pure_helper_pins() -> None:
    """(d) RED (17.9-S2 (d); canon 17.5/17.8): the pure helper's ZBO
    moment -- heat <= lift at ON reads net EXACTLY 0.0 (the full
    intercept saves the heat itself), the intercept under a partial ON is
    exactly the lift (the climate-free 3.880 kg/sol), the helper is
    repeatable -- plus the 17.8 reference numbers of the full 24 t core
    sphere (day 211.16 W / night 83.55 W at the bus's 280 K design
    point) and the honest boundary: the real surface's climate alone
    dwarfs one block's lift at every plate, so the in-world full-ZBO
    moment is unreachable (canon 17.8's "one block is honestly PARTIAL")
    -- the world scene for the net>0 side is (b), pinned on the noon
    plate.  RED pre-core: AttributeError (the helper is the missing
    name)."""
    cryo = _cryo()
    tick = cryo.rover_cooler_tick
    t_sat = cryo.LH2_TSAT_K
    draw_w = _draw_w(cryo)
    draw_kwh = _draw_kwh(cryo)
    pack = 100.0
    # --- THE ZBO MOMENT: heat <= lift -> net exactly 0.0 at ON -----------
    net, w, kwh, on = tick(15.0, _ZBO_LIFT_W, t_sat, pack,
                           HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS)
    assert on is True, "a cool tank still runs the machine (the pack pays)"
    assert net == 0.0, "the ZBO moment: net is EXACTLY zero"
    assert w == pytest.approx(draw_w, rel=1e-12)
    assert kwh == pytest.approx(draw_kwh, rel=1e-12)
    assert round(15.0 / cryo.LH2_HVAP_J_KG * 86400.0, 3) == 2.910, (
        "the saved rate is the HEAT itself when heat <= lift"
    )
    # --- the partial intercept: net = heat - lift, saved == lift --------
    args = (150.0, _ZBO_LIFT_W, t_sat, pack, HEATER_ENERGY_FLOOR_KWH,
            TICK_SECONDS)
    first = tick(*args)
    second = tick(*args)
    assert first == second, "the helper is pure (the S1 (j) twin pin)"
    net, w, kwh, on = first
    assert on is True
    assert net == pytest.approx(150.0 - _ZBO_LIFT_W, rel=1e-12)
    assert round(_ZBO_LIFT_W / cryo.LH2_HVAP_J_KG * 86400.0, 3) == 3.880, (
        "the intercept rate is the lift's own boil, climate-free (17.8)"
    )
    # --- the 17.8 reference scenes: the full 24 t core sphere -----------
    area = cryo.pool_tank_area_m2(DRONE_FUEL_CAP_KG, 0, DROP_TANK_CAP_KG,
                                  24_000.0, LH2_DENSITY)
    assert round(area, 3) == 234.667  # the 17.8 geometry pin, next to it
    day = cryo.surface_tank_heat_w(area, t_sat, 290.0, cryo.T_BUS_K)
    night = cryo.surface_tank_heat_w(area, t_sat, 210.0, cryo.T_BUS_K)
    assert round(day, 2) == 211.16  # the 17.8 day pin (bus at the 280 K point)
    assert round(night, 2) == 83.55  # the 17.8 night pin
    assert round(day / cryo.LH2_HVAP_J_KG * 86400.0, 1) == 41.0  # kg/sol
    assert round(night / cryo.LH2_HVAP_J_KG * 86400.0, 1) == 16.2
    # one block against the references: the honest fractions of 17.8
    net_day, *_rest = tick(day, _ZBO_LIFT_W, t_sat, pack,
                           HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS)
    net_night, *_rest2 = tick(night, _ZBO_LIFT_W, t_sat, pack,
                              HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS)
    assert net_day == pytest.approx(day - _ZBO_LIFT_W, rel=1e-12)
    assert net_night == pytest.approx(night - _ZBO_LIFT_W, rel=1e-12)
    # --- the honest boundary: the real surface never yields heat<=lift --
    night_cold = cryo.surface_tank_heat_w(area, t_sat, 203.15,
                                          DRONE_COOL_FLOOR_C + 273.15)
    noon_hot = cryo.surface_tank_heat_w(area, t_sat, 263.15, 263.15)
    assert night_cold > _ZBO_LIFT_W and noon_hot > _ZBO_LIFT_W, (
        "even the coldest honest plate dwarfs one block: the in-world "
        "full-ZBO moment is unreachable (17.8: one block is honestly "
        "PARTIAL) -- the pure pin above is the contract's arithmetic"
    )


# ---------------- (e) the reserve walk: the floor never breaks ----------


def test_e_reserve_walk_never_breaks_the_floor() -> None:
    """(e) RED (17.9-S2 (e); canon 17.5/17.8): 40 ticks of the dim-warm
    plate (the only warm regime where the 0.019969 kWh draw exceeds the
    0.01603 kWh charge, so the pack WALKS DOWN) starting at floor + 2
    draws: the pack NEVER drops below the floor (asserted after every
    tick), the twin difference banks EXACTLY one draw per ON tick and
    NOTHING on the ticks the margin is under one draw (the cooler STOPS --
    the duty cycle), and every step matches the recurrence derived with
    the same helper.  RED pre-core: AttributeError (the recurrence
    predicts through the helper)."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    twin = _spawn_parked(world, fuel_kg=12_000.0,
                          energy_kwh=HEATER_ENERGY_FLOOR_KWH + 2.0 * _draw_kwh(cryo),
                          temp_c=DRONE_COOL_FLOOR_C)
    rover = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                           energy_kwh=HEATER_ENERGY_FLOOR_KWH + 2.0 * _draw_kwh(cryo),
                           temp_c=DRONE_COOL_FLOOR_C)
    world.advance(DIM_WARM_TICK)  # the freeze: the environment to the plate
    assert world.temperature_c > -65.0 and world.sun_flux > 0.0, (
        "scene guard: the dim-warm plate (no heaters, real charge)"
    )
    # re-place the recorded state (the freeze tick's books are NOT counted:
    # the walk's twin difference starts from exactly zero)
    for unit in (twin, rover):
        unit.fuel_kg = 12_000.0
        unit.energy_kwh = HEATER_ENERGY_FLOOR_KWH + 2.0 * _draw_kwh(cryo)
        unit.temp_c = DRONE_COOL_FLOOR_C
    # the constant passive read of the walk: the bus rides the radiator
    # floor (the injection is cooled back to it every tick -- the lag)
    heat = _heat_w(cryo, world.temperature_c, DRONE_COOL_FLOOR_C,
                   rover.fuel_kg, rover.drop_tanks)
    assert heat > _ZBO_LIFT_W, "scene guard: a partial intercept throughout"
    drew_total = 0.0
    on_ticks = 0
    off_ticks = 0
    for step in range(40):
        live, on, draw_kwh = _dim_warm_tick_books(cryo, rover, heat)
        world.advance(DIM_WARM_TICK)
        if on:
            on_ticks += 1
            drew_total += draw_kwh
        else:
            off_ticks += 1
        assert rover.energy_kwh == pytest.approx(
            live - (draw_kwh if on else 0.0), abs=1e-9
        ), f"tick {step}: the recurrence holds"
        assert rover.energy_kwh >= HEATER_ENERGY_FLOOR_KWH - 1e-9, (
            f"tick {step}: the reserve NEVER breaks (the >= gate is exact; "
            "the slack is the last subtraction's rounding)"
        )
        # the twin difference isolates the cooler's bank exactly
        assert twin.energy_kwh - rover.energy_kwh == pytest.approx(
            drew_total, abs=1e-9
        ), f"tick {step}: the twin difference is the draw bank"
        if not on:
            assert live - HEATER_ENERGY_FLOOR_KWH < draw_kwh, (
                "an OFF tick is exactly a margin under one draw"
            )
    # the duty cycle the walk was built to show
    assert on_ticks >= 1 and off_ticks >= 1, (
        "the walk crossed the stop: the cooler ran AND stopped"
    )
    assert twin.energy_kwh > rover.energy_kwh, "the cooler really drew"


# ---------------- (f) the views: keys, values, absences ------------------


def test_f_cooler_view_publishes_net_and_duty_state() -> None:
    """(f) RED (17.9-S2 (f); canon 17.6): the snapshot of a block rover
    on the noon plate publishes zbo_lift_w == 20.0 (round 1),
    zbo_draw_w == 1198.1 (round 1) and cooler_on -- a PURE derivation of
    the same helper on the CURRENT pack and climate (True high above the
    floor, False at it) -- and drift_kg_day becomes the NET rate (both
    sides derived with the same helper; the view rounds to 3).  RED
    pre-core: AssertionError -- the dump carries none of the keys."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    cooler = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                           energy_kwh=10.0, temp_c=-10.0)
    at_floor = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                             energy_kwh=HEATER_ENERGY_FLOOR_KWH,
                             temp_c=-10.0)
    plain = _spawn_parked(world, fuel_kg=12_000.0, energy_kwh=10.0,
                          temp_c=-10.0)
    world.advance(NOON_TICK)
    assert world.sun_flux == 1.0 and world.temperature_c == -10.0, (
        "scene guard: the frozen noon plate"
    )
    # the observation point: the state is recorded AFTER the plate settles
    # (the noon charge must not sit between the test's pack write and the
    # view's read -- the duty flag is derived from the CURRENT pack)
    for unit, pack in (
        (cooler, 10.0),
        (at_floor, HEATER_ENERGY_FLOOR_KWH),
        (plain, 10.0),
    ):
        unit.fuel_kg = 12_000.0
        unit.energy_kwh = float(pack)
        unit.temp_c = -10.0
    dumps = {
        unit.id: world.snapshot_for(unit).unit.model_dump()
        for unit in (cooler, at_floor, plain)
    }
    d_on = dumps[cooler.id]
    # RED pre-core: the keys do not exist in the dump
    assert "zbo_lift_w" in d_on, "the block rover publishes its lift"
    assert "zbo_draw_w" in d_on, "the block rover publishes its draw"
    assert "cooler_on" in d_on, "the block rover publishes its duty"
    # derive BOTH sides with the ONE helper (the view's own source)
    heat = _heat_w(cryo, world.temperature_c, -10.0, cooler.fuel_kg,
                   cooler.drop_tanks)
    t_sat = cryo.LH2_TSAT_K
    net_on, draw_w, _kwh, on = cryo.rover_cooler_tick(
        heat, _ZBO_LIFT_W, t_sat, cooler.energy_kwh,
        HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS,
    )
    passive_rate = heat / cryo.LH2_HVAP_J_KG * 86400.0
    intercept_rate = _ZBO_LIFT_W / cryo.LH2_HVAP_J_KG * 86400.0
    assert round(draw_w, 1) == 1198.1  # the 17.8 pin, next to the source
    assert d_on["zbo_lift_w"] == round(_ZBO_LIFT_W, 1) == 20.0
    assert d_on["zbo_draw_w"] == round(draw_w, 1)
    assert d_on["cooler_on"] is on is True, "a high pack runs the machine"
    assert d_on["drift_kg_day"] == round(
        net_on / cryo.LH2_HVAP_J_KG * 86400.0, 3
    ), "the published rate is the helper's own NET"
    assert d_on["drift_kg_day"] == round(passive_rate - intercept_rate, 3), (
        "the NET rate is the passive rate minus the climate-free intercept"
    )
    # --- the at-floor rover: keys stay, the duty flips, drift == passive
    d_off = dumps[at_floor.id]
    assert "zbo_lift_w" in d_off and "zbo_draw_w" in d_off
    net_off, _w, _k, on_off = cryo.rover_cooler_tick(
        heat, _ZBO_LIFT_W, t_sat, at_floor.energy_kwh,
        HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS,
    )
    assert d_off["cooler_on"] is on_off is False, (
        "a pack at the floor pauses the machine (no stored state)"
    )
    assert d_off["drift_kg_day"] == round(
        net_off / cryo.LH2_HVAP_J_KG * 86400.0, 3
    ), "an OFF cooler cuts nothing: the drift is the passive rate"
    assert d_off["drift_kg_day"] == dumps[plain.id]["drift_kg_day"], (
        "the OFF block rover drifts exactly like a cooler-less rover"
    )


def test_f_no_cooler_and_gate_off_publish_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(f) GREEN anchor (17.9-S2 (f); canon 17.6/17.1): a cooler-LESS
    rover keeps the night-44 passive drift_kg_day byte-identically and
    NONE of the three new keys; a block rover at gate-off publishes
    nothing at all (the night-44 keys vanish too -- the None sentinel the
    N44 model already uses).  Green TODAY; the core must keep it so."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    plain = _spawn_parked(world, fuel_kg=12_000.0, energy_kwh=10.0,
                          temp_c=-10.0)
    flagged = _spawn_parked(world, coolers=1, fuel_kg=12_000.0,
                            energy_kwh=10.0, temp_c=-10.0)
    world.advance(NOON_TICK)
    d_plain = world.snapshot_for(plain).unit.model_dump()
    # the night-44 passive rate, unchanged (the legacy value)
    heat = _heat_w(cryo, world.temperature_c, -10.0, plain.fuel_kg,
                   plain.drop_tanks)
    assert d_plain["drift_kg_day"] == round(
        heat / cryo.LH2_HVAP_J_KG * 86400.0, 3
    ), "the cooler-less drift is the night-44 passive rate"
    assert d_plain["boiled_kg"] is not None
    # none of the three new keys on a cooler-less rover
    assert d_plain.get("zbo_lift_w") is None
    assert d_plain.get("zbo_draw_w") is None
    assert d_plain.get("cooler_on") is None
    # gate off: the block rover publishes nothing at all
    monkeypatch.setattr(cryo, "CRYO", False)
    d_off = world.snapshot_for(flagged).unit.model_dump()
    assert d_off.get("drift_kg_day") is None
    assert d_off.get("boiled_kg") is None
    assert d_off.get("zbo_lift_w") is None
    assert d_off.get("zbo_draw_w") is None
    assert d_off.get("cooler_on") is None


# ---------------- (g) the ship-side rover_info ----------------------------


def test_g_ship_rover_info_carries_the_keys() -> None:
    """(g) RED (17.9-S2 (g); canon 17.6): a ship whose genome carries
    rover_zbo_coolers=1 BEFORE the deploy fabricates a block rover, and
    its ship-side telemetry (rover_info) publishes the same three keys
    with the same values as the world view -- plus the NET drift via the
    same helper and the night-44 boiled_kg.  RED pre-core: TypeError --
    the genome field does not exist yet (dataclasses.replace refuses the
    unknown keyword)."""
    sim = SimState.create(SEED)
    sim.spawn_ship("G-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["G-1"]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    # the design channel: the genome carries the block BEFORE the deploy
    ship.genome = dataclasses.replace(ship.genome, rover_zbo_coolers=1)
    assert sim.deploy(ship.id) is True  # lands + fabricates the rover
    assert ship.state == "LANDED"
    surface = sim.get_surface(ship.planet_id)
    rover = surface.units[rover_unit_id(ship.id)]
    assert getattr(rover, "zbo_coolers", 0) == 1, (
        "the fabricated rover carries the block (the spawn wiring)"
    )
    surface.advance(NOON_TICK)
    assert surface.sun_flux == 1.0 and surface.temperature_c == -10.0, (
        "scene guard: the frozen noon plate"
    )
    # the observation point: recorded state, no further ticks
    rover.fuel_kg = 12_000.0
    rover.energy_kwh = 10.0  # high above the floor: cooler_on True
    rover.temp_c = -10.0  # the noon equilibrium node
    sim.drain_events()
    cryo = _cryo()
    block = sim._bot_observation(ship)["ship"]["rover"]
    assert isinstance(block, dict) and block["fuel_kg"] > 0.0, (
        "scene guard: the rover block is live"
    )
    assert "zbo_lift_w" in block, "the ship-side telemetry publishes the lift"
    assert "zbo_draw_w" in block, "the ship-side telemetry publishes the draw"
    assert "cooler_on" in block, "the ship-side telemetry publishes the duty"
    # the same values as (f), derived with the same helper
    heat = _heat_w(cryo, surface.temperature_c, rover.temp_c, rover.fuel_kg,
                   rover.drop_tanks)
    t_sat = cryo.LH2_TSAT_K
    net, draw_w, _kwh, on = cryo.rover_cooler_tick(
        heat, _ZBO_LIFT_W, t_sat, rover.energy_kwh,
        HEATER_ENERGY_FLOOR_KWH, TICK_SECONDS,
    )
    assert block["zbo_lift_w"] == round(_ZBO_LIFT_W, 1) == 20.0
    assert block["zbo_draw_w"] == round(draw_w, 1)
    assert round(draw_w, 1) == 1198.1  # the 17.8 pin, next to the source
    assert block["cooler_on"] is on is True
    assert block["drift_kg_day"] == round(
        net / cryo.LH2_HVAP_J_KG * 86400.0, 3
    ), "the ship-side drift is the helper's own NET"
    assert block["drift_kg_day"] == round(
        heat / cryo.LH2_HVAP_J_KG * 86400.0
        - _ZBO_LIFT_W / cryo.LH2_HVAP_J_KG * 86400.0,
        3,
    ), "passive rate minus the climate-free intercept, one source"
    assert "boiled_kg" in block, "the night-44 counter line stays"
    assert block["boiled_kg"] == pytest.approx(
        float(getattr(rover, "boiled_kg", 0.0)), abs=0.1
    )


# ---------------- (h) conservation over N ticks ---------------------------


def test_h_conservation_over_night_ticks() -> None:
    """(h) RED (17.9-S2 (h); canon 17.5): 24 frozen night ticks (zero
    solar: no charge to mind) across a block rover AND its cooler-less
    twin in one world: the firewall identity energy_in - energy_out ==
    pack_final - pack_initial holds for BOTH (the night's legacy writes
    -- idle drain + the floor-respecting heaters -- plus the cooler's
    draw on the flagged unit), and the mass books close exactly: fuel
    drop == the summed boil (NET for the block rover, passive for the
    twin) and boiled_kg == the same sum.  RED pre-core: the cooler unit's
    books are passive (the fuel assert fails); the identity and the
    twin's half run green today and must STAY green."""
    cryo = _cryo()
    world = WorldState(RngRegistry(SEED))
    twin = _spawn_parked(world, fuel_kg=12_000.0, energy_kwh=10.0,
                          temp_c=DRONE_COOL_FLOOR_C)
    rover = _spawn_parked(world, coolers=1, fuel_kg=12_000.0, energy_kwh=10.0,
                          temp_c=DRONE_COOL_FLOOR_C)
    # the world is BORN on the tick-0 night plate: flux 0.0, ambient -70 C
    # (no freeze advance -- every counted tick runs from the placed state)
    assert world.sun_flux == 0.0 and world.temperature_c == -70.0, (
        "scene guard: the frozen night plate (zero solar)"
    )
    heat = _heat_w(cryo, world.temperature_c, DRONE_COOL_FLOOR_C,
                   rover.fuel_kg, rover.drop_tanks)
    assert heat > _ZBO_LIFT_W, "scene guard: a partial intercept throughout"
    draw_kwh = _draw_kwh(cryo)
    passive_boil = heat / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    net_boil = (heat - _ZBO_LIFT_W) / cryo.LH2_HVAP_J_KG * TICK_SECONDS
    n_ticks = 24
    # the per-tick legacy writes of the night plate (the pack rides far
    # above the floor for all 24 ticks: the heaters draw their full 0.02)
    legacy = IDLE_DRAIN_PER_TICK + HEATER_KWH_PER_TICK
    for _ in range(n_ticks):
        world.advance(NIGHT_TICK)
    assert world.sun_flux == 0.0 and world.temperature_c == -70.0, (
        "scene guard: the plate never moved"
    )
    for unit, name, boil in ((rover, "the block rover", net_boil),
                            (twin, "the twin", passive_boil)):
        # --- the mass books: fuel drop == the summed boil ---------------
        assert unit.fuel_kg == pytest.approx(
            12_000.0 - n_ticks * boil, abs=1e-8
        ), f"{name}: fuel initial - final == the summed boil"
        assert unit.boiled_kg == pytest.approx(n_ticks * boil, abs=1e-8), (
            f"{name}: the counter books the summed boil"
        )
        # --- the firewall identity --------------------------------------
        assert unit.energy_in_kwh == 0.0, f"{name}: zero solar at night"
        assert unit.energy_in_kwh - unit.energy_out_kwh == pytest.approx(
            unit.energy_kwh - 10.0, abs=1e-9
        ), f"{name}: in - out == the pack's delta (the firewall identity)"
    # the block rover's own books: the legacy writes PLUS the draw
    assert rover.energy_kwh == pytest.approx(
        10.0 - n_ticks * (legacy + draw_kwh), abs=1e-9
    ), "the pack pays idle + heaters + the cooler's draw every tick"
    assert rover.energy_out_kwh == pytest.approx(
        n_ticks * (legacy + draw_kwh), abs=1e-9
    )
    assert twin.energy_kwh == pytest.approx(
        10.0 - n_ticks * legacy, abs=1e-9
    ), "the twin pays the legacy writes only"
    # the twin difference isolates exactly the cooler's draw bank
    assert twin.energy_kwh - rover.energy_kwh == pytest.approx(
        n_ticks * draw_kwh, abs=1e-9
    )
    # the node: the twin rides the floor, the block rover ends one
    # injection above it (the last tick's soak, not yet cooled back)
    assert twin.temp_c == pytest.approx(DRONE_COOL_FLOOR_C, abs=1e-9)
    assert rover.temp_c == pytest.approx(
        DRONE_COOL_FLOOR_C + _dt_c(cryo), abs=1e-9
    )
    assert rover.temp_c > twin.temp_c


# ---------------- (i) determinism -----------------------------------------


def test_i_determinism_identical_scenes_identical_books() -> None:
    """(i) GREEN anchor (17.9-S2 (i); canon 17.5): the same scene built
    twice from the same seed -- the spawn ORDER of the block rover and
    its twin SWAPPED, so the unit-dict iteration order differs -- books
    identically on every line (fuel, pack, in/out, boiled, temp, position,
    label).  Trivially green today (the flag is inert); post-core the
    interception must introduce NO order dependence, and this anchor
    must STAY green."""
    def _scene(block_first: bool):
        world = WorldState(RngRegistry(SEED))
        first = _spawn_parked(
            world, coolers=1 if block_first else 0, fuel_kg=12_000.0,
            energy_kwh=10.0, temp_c=DRONE_COOL_FLOOR_C,
        )
        second = _spawn_parked(
            world, coolers=0 if block_first else 1, fuel_kg=12_000.0,
            energy_kwh=10.0, temp_c=DRONE_COOL_FLOOR_C,
        )
        block = first if block_first else second
        twin = second if block_first else first
        for _ in range(24):
            world.advance(NIGHT_TICK)
        return block, twin

    block_a, twin_a = _scene(True)
    block_b, twin_b = _scene(False)
    for u1, u2 in ((block_a, block_b), (twin_a, twin_b)):
        assert u1.fuel_kg == u2.fuel_kg
        assert u1.energy_kwh == u2.energy_kwh
        assert u1.energy_in_kwh == u2.energy_in_kwh
        assert u1.energy_out_kwh == u2.energy_out_kwh
        assert u1.boiled_kg == u2.boiled_kg
        assert u1.temp_c == u2.temp_c
        assert (u1.x, u1.y, u1.state_label) == (u2.x, u2.y, u2.state_label)
