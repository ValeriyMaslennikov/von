"""N44-S1 (night 44): the RED-side test matrix of the "C-REMAINDERS +
E-WITNESS" batch -- the closure of the three registered C-No.1 leftovers
(canon 15): C-No.5 the intra-system transit T_env (the CLOSED linear
radius sweep mean L*S/(a_dep*a_tgt) -- the function that has lived in
cryo.py since night 43 and was read NOWHERE), C-No.4 the station ZBO
reactor-hours (the honest price of powered zero-boil-off: a window whose
coolers ran banks the FULL window seconds into the ship's booked blocks),
and the rover-craft cryo tank on the SURFACE (the climate curve is the
environment, the live temp_c bus node feeds the parasitics, the battery is
the only power source and the heaters' 5 kWh survival floor is
inviolable).

Contract source (authoritative, fixed BEFORE the core; commit 2b8e7ff):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 15 -- the closed intra
sweep (15.1), the ZBO reactor-hours book (15.2), the surface cryo node
(15.3) and THE PIN LIST 15.5 N44-S1 (a)-(m); docs/TZ-PHYSICS-FIDELITY.md
6.2 row V-20 (the night-43 statement this batch finishes).  The kernel
core is written IN PARALLEL by the main agent; this matrix documents the
CONTRACT and must fail against the current kernel for the EXPECTED
reasons (the test_cluster_burn_unification.py / test_cryo_drift.py
precedent: the matrix lands BEFORE the core, the core greens it).

The doctrine the batch pins (section 15, one honest book per slice):

  - 15.1: the intra-system leg's mean flux is the CLOSED harmonic form
    L*S/(a_dep*a_tgt) -- the linear radius sweep r(f) = a_dep +
    f*(a_tgt-a_dep) integrates to EXACTLY 1/(a_dep*a_tgt); the degenerate
    a_dep == a_tgt reads the station's own L*S/a^2; the value sits
    STRICTLY between the two endpoint fluxes.  It replaces the night-43
    conservative max-endpoint bound (the degenerate chord window) and is
    never below the LOWER endpoint.  ONE wiring point: _hop_transit_drift
    -- the menu row, the strand predicate and the atomic booking inherit
    (V-18: price == debit == execution).  Interstellar rows untouched.
  - 15.2: a station scan window whose coolers drew (draw_w > 0) banks the
    FULL dt into every ALIVE booked ship block (class-B: load-fraction
    aging is not modeled -- the same class as burns at theta < 1); a
    window with no draw banks NOTHING; the stages' LOCAL blocks (B-10)
    never bank ZBO hours (the chain feeds from the ship bus); a crossing
    block announces REACTOR_BLOCK_FAILED once through the existing
    announced-set idiom.
  - 15.3: the rover's tank rides the SURFACE climate curve (the already
    folded sky/sun/ground -- NO radiative re-derivation, that would
    double-count), the bus parasitics read the LIVE temp_c node, an empty
    tank never boils, geometry is per-tank sphere-equivalent BY CAP
    (core + each attached drop sphere), the debit clamps at the stock,
    ZBO's only power source is the battery and the coolers respect the
    SAME 5 kWh floor the heaters keep (no new death mode), pump-back at
    recall sees the honest post-boil leftover, and a live rover publishes
    drift_kg_day / boiled_kg additively in rover_info.

The exact pinned API (the names the core must land; every new name is
touched through the lazy `_cryo()` accessor or plain attribute reads so
the FILE collects cleanly against the pre-core kernel):

  module vnp_sim.engineering.cryo (extends the night-43 module):
    surface_tank_heat_w(area_m2, t_sat_k, ambient_k, bus_k) -- the same
      two-term school as tank_heat_w but the environment is given
      DIRECTLY in kelvin (the surface climate the caller computed) and
      bus_k is the rover's LIVE bus node; the MLI term clamps to zero
      when ambient_k < t_sat (a cold sky does not heat);
    pool_tank_area_m2(core_cap_kg, drop_n, drop_cap_kg, fuel_kg,
      density_kg_m3) -- the core sphere whenever fuel > 0 plus
      max(0, min(drop_n, ceil((fuel - core_cap)/drop_cap))) drop spheres.
  Ship / sim.py _hop_transit_drift: the INTRA branch reads
    cryo.intra_mean_flux_w_m2(l_dep, dep.a_au, tgt.a_au).
  fleet.py _cryo_drift_scan: draw_w > 0 -> ship.bank_reactor_s(dt_s)
    then _announce_module_failures(ship); the local stage ledgers stay
    untouched.
  Unit: boiled_kg: float = 0.0 (3-R lazy -- a pre-slice pickle resumes
    at 0.0, no retroactive debit); world/state.py advance() debits the
    tank per surface tick under VON_CRYO (only when fuel_kg > 0), ZBO
    W_int = min(W_zbo, max(0, (energy - HEATER_ENERGY_FLOOR_KWH) *
    3600e3/60)), the battery books the draw, the debit clamps at the
    stock and the counter books the CLAMPED mass.
  sim.py rover_info: every LIVE rover gains drift_kg_day (the passive
    rate at the CURRENT surface climate) and boiled_kg (the cumulative
    counter); at VON_CRYO=0 neither key exists and nothing debits.

Honest red/green table (verified on the pre-batch HEAD `2b8e7ff`, command:
`.venv/bin/python -m pytest tests/test_cryo_route_hours.py -q` -- 17
tests, 5 passed, 12 failed, every failure for its expected reason):

    (a) GREEN -- test_a_uniform_ship_without_a_rover_is_gate_invariant:
                 a uniform craft without a deployed rover keeps the
                 IDENTICAL observation, event stream and books at both
                 gate states across several DECIDE grids (the anchor
                 fence; the pre-core kernel is trivially identical and
                 the post-core kernel must stay so -- the uniform path
                 never walks past the early exit and no rover exists to
                 publish keys).
    (a) RED   -- test_a_uniform_rover_info_gains_exactly_the_two_keys:
                 AssertionError -- the set difference of the twin rover
                 blocks is EMPTY today (no drift_kg_day / boiled_kg
                 published at either gate); the shared-key and the
                 rest-of-observation halves inside are green today.
    (b) GREEN -- test_b_intra_closed_form_green_anchor: intra_mean_
                 flux_w_m2 has lived in cryo.py since night 43 (read
                 nowhere) and its numbers ARE the canon's closed form
                 against this file's 1e6-cell numeric integral -- the
                 anchor that stays green while pin (c) wires it.
    (c) RED   -- test_c_intra_menu_row_rotates_down_from_the_night43_
                 bound: AssertionError -- the sol-earth -> sol-ceres row
                 still carries the night-43 conservative max-endpoint
                 bound (94 775.6 kg of LH2) while the sweep's honest
                 closed form reads 65 381.5 kg (the 1.45x overcharge
                 this slice rotates away); the booking-same-point anchor
                 and the uniform-rows half inside RUN and pass today.
    (d) RED   -- test_d_zbo_window_banks_ship_reactor_hours:
                 AssertionError -- ship.reactor_s stays [0.0, 0.0] (no
                 ZBO window banks hours today); the scene guard
                 (zbo_draw_w_s > 0 -- the night-43 window ledger) and
                 the storable/blockless twins run and pass today, the
                 empty-tank window is post-core arithmetic.
    (e) RED   -- test_e_zbo_hours_crossing_announces_once:
                 AssertionError -- 0 REACTOR_BLOCK_FAILED events (the
                 primed block never banks, never crosses).
    (f) RED   -- test_f_local_stage_ledgers_never_bank_zbo_hours:
                 AssertionError -- the SHIP ledger stays [0.0] (the
                 contrast half); the local-books-untouched contract
                 assert runs and passes today (nothing banks at all
                 pre-core).
    (g) RED   -- test_g_surface_cryo_functions_pure_pins /
                 test_g_rover_boils_the_two_term_formula_exactly /
                 test_g_drop_tank_pool_boils_by_each_sphere:
                 AttributeError -- module 'vnp_sim.engineering.cryo'
                 has no attribute 'surface_tank_heat_w' /
                 'pool_tank_area_m2' (the module itself is the night-43
                 landfall; the two surface functions are the missing
                 names).
    (g) GREEN -- test_g_full_battery_holds_fuel_over_a_whole_sol: the
                 fence -- nothing debits today (fuel constant, the
                 counter absent-but-0 via getattr, the pack never near
                 the floor over a full 1440-tick sol); post-core the
                 full battery's ZBO must hold the tank EXACTLY and the
                 floor must hold.
    (g) RED   -- test_g_empty_and_clamped_tanks: AssertionError -- the
                 hasattr scene guard (Unit.boiled_kg does not exist
                 today).
    (h) RED   -- test_h_rover_info_carries_the_two_keys: AssertionError
                 -- "drift_kg_day" is not in the live rover block today;
                 the gate-off half inside is green.
    (i) RED   -- test_i_pump_back_sees_the_post_boil_leftover:
                 AttributeError (the expected boil derivation dies on
                 the missing surface functions); placed == min(leftover,
                 room) is the post-core pin against the LIVE seam.
    (j) RED   -- test_j_unit_three_r_resume_no_retroactive_debit:
                 AssertionError -- the hasattr scene guard (the counter
                 does not exist today).
    (m) GREEN -- test_m_gate_off_rover_path_is_legacy /
                 test_m_gate_off_station_books_and_rows_are_legacy: the
                 fence is green today (at VON_CRYO=0 nothing new exists
                 to differ: the tank never debits, no keys publish, no
                 window banks hours, not even the scan stamp moves, the
                 designed cryo rows equal the storable twin verbatim);
                 post-core every new path must stay bit-identical to the
                 pre-slice kernel at gate off.

Contract ambiguities and the honest readings this matrix pins (the
minimal reconciliations, listed for the core's author):

  1. `unit.boiled_kg += boil` vs "the debit clamps at the stock": the pin
     list's own wording wins ("pin fuel == 0.0 and boiled_kg == the
     stock") -- the counter books the CLAMPED mass, the same idiom as
     the ship-level `_debit_cryo_drift` (take = min(kg, stock)).  The
     (g) clamp pin enforces it.
  2. "ZBO holds fuel EXACTLY constant": the raw formula leaves an IEEE
     residue (heat - (heat/COP)*COP ~ 1e-19 W -> ~1e-24 kg/tick) -- the
     honest reading is the drift_debits_after_zbo numeric floor (net <=
     1e-9 W is a clean zero vent); the (g) hold pin asserts `==` on the
     fuel and forces the floor.
  3. `min(drop_n, ceil((fuel - core_cap)/drop_cap))` reads NEGATIVE when
     the pool sits under the core cap -- the honest reading clamps at
     zero (a pool under the cap never SUBTRACTS area); the (g) pure pin
     enforces it.
  4. The seam's read order: the cryo block runs AFTER the energy charge
     block (the contract's own words), so W_int reads the POST-charge /
     post-heater pack; the temp_c node is "alongside" the seam, so the
     scenes pin the bus at its EQUILIBRIUM (step_c == 0) -- the recorded
     inputs are order-invariant either way.
  5. The lazy-accessor failures are AttributeError (the cryo module is
     the night-43 landfall; only the two surface functions are missing),
     never a ModuleNotFoundError of this file.
  6. The "ambient below T_sat kills the MLI term" clause is a pure-
     function pin: the surface climate curve never drops below 203 K, so
     the clamp can only be exercised through surface_tank_heat_w itself.

Oracle discipline: every number is either the kernel's own pure function
(reachable_targets, transit_debits_at_flux, reactor_supply_w, the Unit
constants) or THIS file's independent hand formula written straight from
canon 15.1-15.3 (the `_hand_*` helpers, with the canon's constants
retyped and cross-checked against the kernel's single homes in the (g)
pure pins).  The surface scenes hold the environment STILL on one tick of
the sol table (the `advance(0)` cold plate / `advance(360)` hot plate --
the environment is a pure function of tick % 1440, so freezing the tick
freezes the climate) and pin the bus node at its equilibrium so the
debit's inputs are recorded in the test and order-invariant.  No wall
clock, no RNG beyond the seeded universe the fixtures build (the
no-random-outside-rng discipline; every scene here is draw-free).
"""

from __future__ import annotations

import math

import pytest

from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS
from vnp_sim.engineering.components import REAGENTS
from vnp_sim.engineering.drone import DRONE_TANK_KIND
from vnp_sim.engineering.fleet_design import SOLAR_CONSTANT_W_M2
from vnp_sim.units.unit import (
    BATTERY_KWH,
    DRONE_COOL_FLOOR_C,
    DRONE_FUEL_CAP_KG,
    DROP_TANK_CAP_KG,
    HEATER_ENERGY_FLOOR_KWH,
    HEATER_KWH_PER_TICK,
    IDLE_DRAIN_PER_TICK,
)
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    REACTOR_FAIL_FRACTION,
    REACTOR_RATED_S,
)
from vnp_sim.universe.sim import SimState, rover_unit_id
from vnp_sim.universe.sim import reactor_supply_w as _reactor_supply_w

# NOTE (RED discipline): the two NEW cryo surface functions and the
# Unit.boiled_kg counter are written IN PARALLEL with this matrix.  They are
# touched ONLY through the lazy `_cryo()` accessor (module attribute reads
# fail with AttributeError, never an ImportError of this file) and plain
# attribute reads, so the file collects cleanly against the pre-core kernel.

SEED = 42  # the battery-default legacy universe (the conftest default)
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"
# The surface scenes: the legacy home world (a landable sol planet whose
# surface is the standard 1440-tick sol cycle; the climate curve is
# planet-independent so no real-env fixture is needed here).
ROVER_STAR = "sol"
ROVER_PLANET = "sol-p1"
NIGHT_TICK = 0  # the frozen cold plate: flux 0.0, ambient -70 C
NOON_TICK = 360  # the frozen hot plate: flux 1.0, ambient -10 C
# The station scenes (the real measured universe -- 1 AU farm, the far
# worlds): the night-43 idioms.
DRIFT_STAR = "sol"
DRIFT_DEP = "sol-earth"  # 1 AU: the farm covers the ZBO (full intercept)
DRIFT_TGT = "sol-ceres"  # 2.77 AU: the intra row with the 1.45x rotation
LH2_DENSITY = 71.0  # REAGENTS["LH2"].density_kg_m3 (cross-checked in (g))


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_first_departure.py contract: these sims see the REAL
    measured universe (the battery default is the legacy generation; the
    measured system carries sol-earth at exactly 1 AU and the far-out real
    worlds)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEXT", raising=False)


def _cryo():
    """The parallel-in-flight core module (canon 15 extends the night-43
    module): imported INSIDE the tests so the file collects cleanly
    against the pre-core kernel (the N40/N43 discipline)."""
    import vnp_sim.engineering.cryo as cryo

    return cryo


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


# ---------------- scene helpers (the honest channels only) ------------------


def _uniform(sim: SimState, ship_id: str, star: str, planet: str):
    """A UNIFORM craft (no stage_families): the plain spawn -- the legacy
    NTP cluster, the witness/anchor class.  Full tank, ORBITING."""
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    assert not ship.stage_families, "scene guard: the uniform spawn"
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    return ship


def _designed(
    sim: SimState,
    ship_id: str,
    kinds: tuple[str, ...],
    *,
    star: str,
    planet: str,
    engines: tuple[str, ...] | None = None,
    fuel_frac: float = 3.0,
    shares: tuple[float, ...] = (0.6, 0.4),
    reactor_blocks: int = 0,
    stage_power: tuple | None = None,
    state: str = "ORBITING",
):
    """A DESIGNED stack whose tanks declare `kinds` per stage through the
    genome DESIGN channel (the B-5 field the spawn mirrors into
    stage_structs), every tank filled to its own cap, per-stage stocks
    synced into the pool.  Night-44 extensions: `reactor_blocks` (the
    ship-level booked fission the ZBO hours bank into) and `stage_power`
    (the B-4 local per-stage records -- the (f) pin's local blocks)."""
    n = len(kinds)
    fams = engines or (NTP,) * n
    genome = Genome(
        engine_name=fams[0],
        stages=n,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.0,
        engines=2,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(shares),
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=reactor_blocks,
        stage_power=stage_power,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    assert ship.stage_families and ship.stage_structs, (
        "scene guard: the designed genome built a stack"
    )
    ship.state = state
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def _spawn_rover(sim: SimState, ship):
    """The white-box rover line (the test_rover_kind_seam idiom): the
    bay's own fabrication branch, no landing ceremony -- the spare rolls
    off the hull budget and the grant tops the tank.  Returns the live
    unit; the ship keeps whatever state the caller set it to."""
    surface = sim.get_surface(ship.planet_id)
    planet = sim._ship_planet(ship)
    assert ship.rover_slots > 0, "scene guard: a spare is aboard"
    assert sim._fabricate_rover(ship, surface, planet) is True
    ship.rover_planet_id = ship.planet_id  # the deploy pointer
    sim.drain_events()
    return surface.units[rover_unit_id(ship.id)]


def _cold_plate(surface, rover, *, fuel_kg: float, energy_kwh: float,
                ticks: int) -> None:
    """Hold the sol cycle STILL on the midnight tick and let the surface
    run `ticks` of it: flux 0.0 (no charge, no dose, health stays 1.0),
    ambient -70 C, the bus node pinned at its radiator floor -- the
    recorded, order-invariant inputs the (g) hand pins derive from."""
    rover.fuel_kg = float(fuel_kg)
    rover.energy_kwh = float(energy_kwh)
    rover.temp_c = DRONE_COOL_FLOOR_C  # the equilibrium node: step_c == 0
    for _ in range(int(ticks)):
        surface.advance(NIGHT_TICK)


# ------- the independent hand oracles (canon 15.3, retyped) --------------
# These are NOT the module's formulas: they are this file's own reading of
# the contract, with the canon's constants typed here independently and
# cross-checked against the kernel's single homes in the (g) pure pins.

_H_Q_MLI = 0.75
_H_T_REF_K = 290.0
_H_Q_PAR = 0.15
_H_DT_PAR_K = 260.0
_H_HVAP = 445_400.0
_H_TSAT = 20.3


def _hand_area_m2(cap_kg: float, density_kg_m3: float) -> float:
    """Canon 14.2 (the same sphere school the surface pool builds on)."""
    volume = cap_kg / density_kg_m3
    return (36.0 * math.pi) ** (1.0 / 3.0) * volume ** (2.0 / 3.0)


def _hand_surface_heat_w(area_m2: float, ambient_k: float, bus_k: float,
                         t_sat_k: float = _H_TSAT) -> float:
    """Canon 15.3: the two-term school with the environment GIVEN in
    kelvin (no radiative re-derivation -- the surface climate is already
    folded) and the LIVE bus node.  The MLI term clamps to zero when the
    ambient is colder than the tank (a cold sky does not heat)."""
    if area_m2 <= 0.0:
        return 0.0
    mli = 0.0
    if ambient_k > t_sat_k:
        mli = (
            _H_Q_MLI * (ambient_k ** 4 - t_sat_k ** 4)
            / (_H_T_REF_K ** 4 - t_sat_k ** 4)
        )
    par = _H_Q_PAR * max(0.0, bus_k - t_sat_k) / _H_DT_PAR_K
    return area_m2 * (mli + par)


def _night_tick_expected(cryo, heat_w: float, energy_kwh: float,
                        *, cold_night: bool = True):
    """INTEGRATION (main agent, night 44 -- the dated §15.3 amendment): one
    frozen-plate tick's expected (boil_kg, zbo_kwh, energy_after) under the
    PASSIVE-ONLY rover boil. The first draft of this helper priced a
    battery-fed ZBO interception; the integration trace (test_world's mining
    quota) caught the unbooked hardware -- build_research_drone books NO
    cryo-cooler component, and feeding a phantom 4-9 kW demand off the
    120 kWh pack destroyed the craft's whole work cycle for a marginal
    vent. The honest physics the amendment pins: the tank vents the FULL
    passive two-term rate at the recorded climate, the battery NEVER
    funds it (zbo_kwh is identically 0.0, energy_after carries ONLY the
    legacy writes -- the idle drain, the night heaters), and the future
    cooler-as-a-designed-component slice (canon §15.3's registered
    leftover) is the only honest way a rover will ever intercept.
    `cold_night=False` skips the night heaters (the noon plate's ambient
    -10 C is above THERMAL_COLD_C)."""
    e = energy_kwh - IDLE_DRAIN_PER_TICK
    e = e if e > 0.0 else 0.0  # the idle drain
    if cold_night and e > HEATER_ENERGY_FLOOR_KWH:  # the night heaters
        draw = e - HEATER_ENERGY_FLOOR_KWH
        e -= HEATER_KWH_PER_TICK if HEATER_KWH_PER_TICK < draw else draw
    boil = 0.0 if heat_w <= 1e-9 else heat_w / cryo.LH2_HVAP_J_KG * 60.0
    return (boil, 0.0, e)


# ---------------- (a) uniform byte-identity, both gate states --------------


def test_a_uniform_ship_without_a_rover_is_gate_invariant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) GREEN anchor (15.5 (a)): a uniform craft WITHOUT a deployed
    rover keeps the identical observation, event stream and cryo books at
    BOTH gate states across several DECIDE grids -- the uniform fleet
    never walks past the early exit and no rover exists to publish the
    new keys.  Green TODAY; must STAY green when the core lands."""
    def _scene() -> tuple:
        sim = SimState.create(SEED)
        ship = _uniform(sim, "A-U1", ROVER_STAR, ROVER_PLANET)
        sim.step(2 * DECIDE_EVERY_TICKS)
        return sim, ship, sim._bot_observation(ship), sim.drain_events()

    cryo = _cryo()
    monkeypatch.setattr(cryo, "CRYO", True)
    _sim_on, ship_on, obs_on, evs_on = _scene()
    monkeypatch.setattr(cryo, "CRYO", False)
    _sim_off, ship_off, obs_off, evs_off = _scene()
    # the whole observation, the whole event stream: byte-identical
    assert obs_on == obs_off, "a rover-less uniform ship observes identically"
    assert evs_on == evs_off
    assert "rover" in obs_on["ship"] and obs_on["ship"]["rover"] is None
    # the books: identical fresh-state defaults at both gate states
    for ship in (ship_on, ship_off):
        assert ship.fuel_kg == ship_off.fuel_kg
        assert getattr(ship, "cryo_tick", -1) == -1
        assert getattr(ship, "boiled_kg", 0.0) == 0.0
        assert getattr(ship, "zbo_draw_w_s", 0.0) == 0.0
        assert getattr(ship, "reactor_s", []) == []


def test_a_uniform_rover_info_gains_exactly_the_two_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) RED half (15.5 (a)): a uniform ship WITH a live rover gains
    ONLY the two rover_info keys at gate=1 -- the registered observation
    rotation, pinned at the FIRST surface tick after deployment (the
    full pack intercepts the night demand completely, so every published
    number outside the two keys is still identical) -- and NOTHING at
    gate=0 (the block equals the pre-slice block key-for-key)."""
    def _scene() -> tuple:
        sim = SimState.create(SEED)
        ship = _uniform(sim, "A-U2", ROVER_STAR, ROVER_PLANET)
        assert sim.deploy(ship.id) is True  # lands + fabricates the rover
        assert ship.state == "LANDED"
        sim.drain_events()
        surface = sim.get_surface(ship.planet_id)
        surface.advance(surface.tick + 1)  # the first tick after deployment
        return sim, ship, sim._bot_observation(ship)

    cryo = _cryo()
    monkeypatch.setattr(cryo, "CRYO", True)
    _sim_on, _ship_on, obs_on = _scene()
    monkeypatch.setattr(cryo, "CRYO", False)
    _sim_off, _ship_off, obs_off = _scene()
    block_on = obs_on["ship"]["rover"]
    block_off = obs_off["ship"]["rover"]
    assert isinstance(block_on, dict) and isinstance(block_off, dict), (
        "scene guard: the rover block is live on both runs"
    )
    # THE ROTATION: the gate-on block is the gate-off block plus exactly
    # the two new keys  -- RED pre-core: the difference is empty
    assert set(block_on) - set(block_off) == {"drift_kg_day", "boiled_kg"}
    assert set(block_off) - set(block_on) == set()
    for key, val in block_off.items():
        assert block_on[key] == val, (
            f"the shared rover key {key!r} is untouched by the gate"
        )
    # and NOTHING else in the observation rotated
    rest_on = dict(obs_on)
    rest_on["ship"] = dict(obs_on["ship"])
    rest_on["ship"].pop("rover")
    rest_off = dict(obs_off)
    rest_off["ship"] = dict(obs_off["ship"])
    rest_off["ship"].pop("rover")
    assert rest_on == rest_off


# ---------------- (b) the closed form: the green anchor ---------------------


def test_b_intra_closed_form_green_anchor() -> None:
    """(b) GREEN anchor (15.5 (b); canon 15.1): the closed linear-sweep
    mean IS `L*S/(a_dep*a_tgt)` -- checked against THIS file's numeric
    integral of `L*S/r(f)^2` over f in [0, 1] -- the degenerate
    `a_dep == a_tgt` reads the station's own `L*S/a^2`, the harmonic
    form is the canon's own alternate expression, and the value sits
    STRICTLY between the two endpoint fluxes.  The function has lived in
    cryo.py since night 43 (registered as the C-No.5 refinement, read
    nowhere); this anchor stays green while pin (c) wires it."""
    cryo = _cryo()
    cases = [
        (1.0, 1.0, 1.0),
        (1.0, 9.573, 2.768),  # sol-saturn -> sol-ceres (the far leg)
        (1.0, 2.768, 9.573),  # the inward twin (direction-free algebra)
        (1.52, 0.106, 1.367),  # a dim-star pair
        (0.0035, 0.05, 0.4),
    ]
    for l_star, a_dep, a_tgt in cases:
        got = cryo.intra_mean_flux_w_m2(l_star, a_dep, a_tgt)
        # THIS file's numeric integral of canon 15.1 (midpoint, 1e6 cells)
        n = 1_000_000
        step = 1.0 / n
        total = 0.0
        for k in range(n):
            r = a_dep + (k + 0.5) * step * (a_tgt - a_dep)
            total += SOLAR_CONSTANT_W_M2 * l_star / (r * r)
        assert got == pytest.approx(total * step, rel=2e-6), (
            l_star, a_dep, a_tgt
        )
        f_dep = SOLAR_CONSTANT_W_M2 * l_star / (a_dep * a_dep)
        f_tgt = SOLAR_CONSTANT_W_M2 * l_star / (a_tgt * a_tgt)
        if a_dep != a_tgt:
            # the endpoint bracket: STRICTLY between the two endpoint fluxes
            lo, hi = min(f_dep, f_tgt), max(f_dep, f_tgt)
            assert lo < got < hi, "strictly inside the ends (a_dep != a_tgt)"
            # the canon's own harmonic shape: L*S*(1/a_dep - 1/a_tgt)/(da)
            alt = (
                SOLAR_CONSTANT_W_M2 * l_star * (1.0 / a_dep - 1.0 / a_tgt)
                / (a_tgt - a_dep)
            )
            assert got == pytest.approx(alt, rel=1e-9)
        else:
            # the degenerate station reads its own orbit's flux exactly
            assert got == pytest.approx(f_dep, rel=1e-12)
    # the degenerate station: the mean collapses to the orbit's own flux
    assert cryo.intra_mean_flux_w_m2(1.0, 1.0, 1.0) == pytest.approx(
        SOLAR_CONSTANT_W_M2, rel=1e-12
    )
    # the honest floor: a non-positive radius reads zero, never a division
    assert cryo.intra_mean_flux_w_m2(1.0, 0.0, 1.0) == 0.0
    assert cryo.intra_mean_flux_w_m2(1.0, 1.0, -2.0) == 0.0


# ---------------- (c) the intra menu row rotates DOWN ------------------------


def test_c_intra_menu_row_rotates_down_from_the_night43_bound(real_env) -> None:
    """(c) RED (15.5 (c); canon 15.1): the intra hop row of a designed
    LH2 stack carries the SWEEP's drift -- the closed-form flux times the
    same per-slot rates basis, derived here through the cryo module's own
    functions -- it is LOWER than the night-43 conservative max-endpoint
    bound (the dated downward rotation) and NEVER below the lower
    endpoint.  The departure booking reads the SAME one point (green
    today with the old bound; it rotates together when the core lands),
    and uniform ships' intra rows are identical at both gate states."""
    sim = SimState.create(SEED)
    # N53 (V-19, dated scene tune): shares (0.6, 0.4) -> (0.5, 0.5).  The
    # fly price of the earth -> ceres hop (dv 11,179, x = 1.28) is
    # ~0.722 x (dry + hold + T) = 1,264,386 kg and the pair's equal flow
    # shares put 632,193 kg on EACH tank -- the legacy 540 t bus cap sat
    # under it and the deficit rule dropped the bus (the solo LH2 stage
    # cannot cover the whole ticket either: the row vanished).  The
    # symmetric split books fire=(0,1) and the row is affordable (the
    # drift substance -- the sweep vs the night-43 bound -- is cap-based
    # and share-independent; measured: drift 57,898.5).
    ship = _designed(
        sim, "C-1", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_DEP,
        shares=(0.5, 0.5),
    )
    cryo = _cryo()
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == DRIFT_TGT
    )
    dep = sim._ship_planet(ship)
    tgt = sim.planet(DRIFT_TGT)
    lum = sim.stars[dep.star_id].luminosity_solar
    # the two fluxes of the honest rotation: the closed sweep vs the
    # night-43 degenerate-chord bound (the max endpoint)
    flux_sweep = cryo.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
    flux_bound = cryo.route_mean_flux_w_m2(
        lum, lum, abs(tgt.a_au - dep.a_au), dep.a_au, tgt.a_au,
    )
    flux_lower = min(
        SOLAR_CONSTANT_W_M2 * lum / dep.a_au ** 2,
        SOLAR_CONSTANT_W_M2 * lum / tgt.a_au ** 2,
    )
    assert flux_lower < flux_sweep < flux_bound, (
        "scene guard: the rotation is real on this leg"
    )

    def _drift_at(flux: float) -> float:
        debits, _draw = cryo.transit_debits_at_flux(
            ship, parts["total_s"], flux, _reactor_supply_w(ship)
        )
        return sum(kg for _j, _w, _k, kg in debits)

    drift_sweep = _drift_at(flux_sweep)
    drift_bound = _drift_at(flux_bound)
    drift_lower = _drift_at(flux_lower)
    assert drift_lower <= drift_sweep < drift_bound, (
        "the row's honest bracket: never below the target end, always "
        "below the night-43 conservative bound"
    )
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == DRIFT_TGT)
    row_drift = row["transit_drift_kg"]

    # --- the booking reads the SAME one point (the GREEN anchor half) ----
    # today both the row and the atomic departure debit carry the night-43
    # bound; when the core rotates the sweep in, BOTH move together (the
    # V-18 doctrine -- the menu the wallet cannot disagree with).
    sim2 = SimState.create(SEED)
    ship2 = _designed(
        sim2, "C-2", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_DEP,
        shares=(0.5, 0.5),
    )
    assert ship2.tank_leak_frac == 0.0, "scene guard: a sealed stack"
    # N53 (V-19): the REAL ignition stack -- the same basis the gate
    # books and debits (the mirror below composes THIS booking).
    booking = ship2.book_cluster_burn(
        ship2.dry_kg + ship2.hold_kg + ship2.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None
    shares = ship2.cluster_flow_shares(booking[0], theta)
    pre = [st.propellant_kg for st in ship2.stage_structs]
    sim2.drain_events()
    assert sim2.travel_to_planet(ship2.id, DRIFT_TGT) is True
    assert ship2.state == "TRANSIT"
    after = [st.propellant_kg for st in ship2.stage_structs]
    # N53 (V-19): the departure takes its OWN flow share out of the LH2
    # tank BEFORE the vent hits -- the clamp is min(drift, stock-after-
    # burn), the A-3 twin semantics (measured: the share 632,193 leaves
    # 42,807; the 57,898.5 drift vents it to the floor).
    for j in (0, 1):
        stock_after_burn = pre[j] - shares[j] * booking[1]
        take = min(row_drift, max(stock_after_burn, 0.0)) if j == 0 else 0.0
        expected = pre[j] - shares[j] * booking[1] - take
        assert after[j] == pytest.approx(expected, abs=1.0), (
            f"stage {j}: the departure debited the row's own drift"
        )

    # --- uniform ships' intra rows are identical at both gate states ----
    uni = _uniform(sim, "C-U1", DRIFT_STAR, DRIFT_DEP)
    rows_on = {r["planet_id"]: r for r in sim.reachable_targets(uni)}
    cryo_mod = _cryo()
    saved_gate = cryo_mod.CRYO
    cryo_mod.CRYO = False
    try:
        rows_off = {r["planet_id"]: r for r in sim.reachable_targets(uni)}
    finally:
        cryo_mod.CRYO = saved_gate
    assert rows_on.keys() == rows_off.keys()
    for pid, row_u in rows_on.items():
        assert row_u == rows_off[pid], (
            f"the uniform intra row {pid} is gate-invariant"
        )

    # --- THE ROTATION (the RED half) ------------------------------------
    # pre-core the row still prices the night-43 max-endpoint bound -- the
    # ~1.45x conservative overcharge this slice rotates away.
    assert row["transit_drift_kg"] == pytest.approx(drift_sweep, rel=1e-3), (
        "the intra row reads the closed linear sweep, ONE wiring point"
    )
    assert row["transit_drift_kg"] == pytest.approx(
        round(drift_sweep, 1), abs=0.05 + 1e-6
    )


# ---------------- (d) the station ZBO window banks the hours ----------------


def test_d_zbo_window_banks_ship_reactor_hours(real_env) -> None:
    """(d) RED (15.5 (d); canon 15.2): a station window whose coolers
    drew (draw_w > 0) banks the FULL window dt into every alive booked
    ship block -- the honest price of powered ZBO (class-B: load-fraction
    aging is not modeled, the same class as burns at theta < 1); the
    empty-tank window (no liquid -> no cooler demand) banks NOTHING, the
    storable twin banks nothing anywhere, and a cryo twin without booked
    blocks has no ledger to bank into at all."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "D-1", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_DEP,
        reactor_blocks=2,
    )
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    assert list(ship.reactor_s) == [0.0, 0.0], "fresh blocks start pristine"
    # --- the GREEN twins (verified today; the fence that must hold) -----
    # the storable twin: no slots -> the scan skips the craft entirely
    sim_t = SimState.create(SEED)
    twin = _designed(
        sim_t, "D-2", ("storable", "storable"), star=DRIFT_STAR,
        planet=DRIFT_DEP, reactor_blocks=2,
    )
    sim_t.step(2 * DECIDE_EVERY_TICKS)
    assert list(twin.reactor_s) == [0.0, 0.0]
    # the blockless cryo twin: no booked blocks -> no ledger at all
    sim_b = SimState.create(SEED)
    bare = _designed(
        sim_b, "D-3", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_DEP,
    )
    sim_b.step(2 * DECIDE_EVERY_TICKS)
    assert list(bare.reactor_s) == []
    # --- the RED half: a drawing window banks the FULL window seconds ---
    # grid 1 stamps the scan; grid 2 is the first debiting window
    sim.step(2 * DECIDE_EVERY_TICKS)
    assert ship.zbo_draw_w_s > 0.0, (
        "scene guard: the window ran the coolers (the night-43 ledger)"
    )
    # RED pre-core: reactor_s stays [0.0, 0.0] -- no window banks hours
    assert list(ship.reactor_s) == pytest.approx([dt, dt], rel=1e-12), (
        "a drawing window banks the FULL window seconds into every "
        "alive booked block"
    )
    # the second window banks again (multi-year ZBO is priced per window)
    sim.step(DECIDE_EVERY_TICKS)
    assert list(ship.reactor_s) == pytest.approx([2 * dt, 2 * dt], rel=1e-12)
    # a window with NO cooler demand banks NOTHING: empty the LH2 tank
    # (no liquid -> the slot is skipped -> draw_w == 0)
    ship.stage_structs[0].propellant_kg = 0.0
    ship._sync_fuel_from_stocks()
    sim.step(DECIDE_EVERY_TICKS)
    assert list(ship.reactor_s) == pytest.approx([2 * dt, 2 * dt], rel=1e-12), (
        "a window with draw_w == 0 banks nothing"
    )


# ---------------- (e) the threshold crossing announces ONCE -----------------


def test_e_zbo_hours_crossing_announces_once(real_env) -> None:
    """(e) RED (15.5 (e); canon 15.2): a booked block sitting just below
    the hard-fail threshold (primed by direct assignment -- the
    white-box book the test controls) is pushed OVER it by a ZBO window
    and REACTOR_BLOCK_FAILED fires EXACTLY ONCE (the announced-set
    idempotency -- a second window stays silent), through the existing
    ship-ledger card (no `stage` key: the ZBO hours are the SHIP ledger)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "E-1", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_DEP,
        reactor_blocks=2,
    )
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    sim.step(2 * DECIDE_EVERY_TICKS)  # stamp + one honest banking window
    assert ship.zbo_draw_w_s > 0.0, "scene guard: the coolers ran"
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    ship.reactor_s[0] = thr - 0.5 * dt  # just below the crossing point
    sim.drain_events()
    sim.step(2 * DECIDE_EVERY_TICKS)  # window 1 crosses; window 2 idempotent
    events = _of(sim.drain_events(), "REACTOR_BLOCK_FAILED")
    # RED pre-core: nothing banks, nothing crosses -> 0 events
    assert len(events) == 1, (
        "the ZBO window that crossed the threshold announced exactly once"
    )
    assert events[0]["block_idx"] == 0
    assert "stage" not in events[0], (
        "the ZBO hours are the SHIP ledger -- the flat card, no stage key"
    )
    assert ship.reactor_announced == {0}
    assert ship.reactor_s[0] >= thr, "the block really crossed"
    assert 0 < ship.reactor_alive < 2, "the dead block delivers 0 W"


# ---------------- (f) the stages' local blocks never bank -------------------


def test_f_local_stage_ledgers_never_bank_zbo_hours(real_env) -> None:
    """(f) RED (15.5 (f); canon 15.2): the stages' OWN local blocks
    (B-10) do NOT bank ZBO hours -- the chain feeds from the SHIP bus
    (the B-4 doctrine: a local section feeds only its own burns).  A
    designed stack with two LOCAL blocks on its ion cruise stage and the
    cryo slot on the LH2 bus stage runs ZBO windows: the SHIP ledger
    banks, the primed local books keep their pre-window values."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "F-1", ("storable", "LH2"), star=DRIFT_STAR, planet=DRIFT_DEP,
        engines=(ION, NTP), reactor_blocks=1,
        stage_power=((0.0, 2, 0.0), (0.0, 0, 0.0)),
    )
    cryo = _cryo()
    # scene guards: the local hardware is on the ion stage, the cryo slot
    # on the bus stage (the ion family's own tank is storable by design)
    st0 = ship.stage_structs[0]
    assert st0.stage_energy().reactor_blocks == 2
    assert st0.reactor_s is None, "fresh local blocks keep the 3-R sentinel"
    assert [s[1] for s in cryo.ship_cryo_slots(ship)] == ["LH2"]
    st0.reactor_s = [123.0, 123.0]  # the primed pre-window value
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    sim.step(2 * DECIDE_EVERY_TICKS)
    assert ship.zbo_draw_w_s > 0.0, "scene guard: the coolers ran"
    # the contract: the LOCAL books never bank ZBO hours (green today --
    # nothing banks at all; post-core the ship bus feeds the chain and
    # the local sections stay idle on a cooler window)
    assert st0.reactor_s == [123.0, 123.0], (
        "the stages' local blocks bank NOTHING on a ZBO window"
    )
    assert st0.reactor_announced == set()
    # RED pre-core: the SHIP ledger stays [0.0]
    assert list(ship.reactor_s) == pytest.approx([dt], rel=1e-12), (
        "the SHIP ledger banked the window (the chain feeds from the bus)"
    )


# ---------------- (g) the surface cryo node: the pure functions -------------


def test_g_surface_cryo_functions_pure_pins() -> None:
    """(g) RED (15.5 (g); canon 15.3): the two NEW surface functions.
    `surface_tank_heat_w` is the two-term school with the environment
    GIVEN in kelvin (never a radiative re-derivation -- the surface
    climate is already folded) and the LIVE bus node; the MLI term clamps
    to zero under a sky colder than the tank.  `pool_tank_area_m2` is the
    per-tank sphere-equivalent BY CAP: the core sphere whenever there is
    liquid, plus each attached drop sphere the pool beyond the core cap
    fills -- two 12-t spheres carry 2^(1/3) times the area of one 24-t
    sphere (separate shells are honest), an empty pool is zero, and a
    pool under the core cap never SUBTRACTS area.  RED pre-core:
    AttributeError -- the night-43 module has no such names."""
    cryo = _cryo()
    # the shared constants are the kernel's single homes (the night-43
    # module): this file's retyped hand oracles agree with them
    assert cryo.Q_MLI_W_M2 == _H_Q_MLI
    assert cryo.T_REF_K == _H_T_REF_K
    assert cryo.Q_PAR_W_M2 == _H_Q_PAR
    assert cryo.DT_PAR_K == _H_DT_PAR_K
    assert cryo.LH2_TSAT_K == _H_TSAT
    assert cryo.LH2_HVAP_J_KG == _H_HVAP
    assert REAGENTS["LH2"].density_kg_m3 == LH2_DENSITY

    area = cryo.tank_area_m2(DRONE_FUEL_CAP_KG, LH2_DENSITY)
    # the two-term form at the surface's own climate numbers: the -70 C
    # midnight (203.15 K ambient) and the -10 C noon (263.15 K), the bus
    # node at its -20 C radiator floor
    for ambient_c, bus_c in ((-70.0, -20.0), (-10.0, -10.0), (-40.0, 0.0)):
        got = cryo.surface_tank_heat_w(
            area, cryo.LH2_TSAT_K, ambient_c + 273.15, bus_c + 273.15
        )
        assert got == pytest.approx(
            _hand_surface_heat_w(
                area, ambient_c + 273.15, bus_c + 273.15
            ),
            rel=1e-9,
        ), (ambient_c, bus_c)
    # a hot AMBIENT warms through the blanket; a hot BUS leaks through
    # the mounts: the two terms are independent inputs
    h_amb = cryo.surface_tank_heat_w(area, 20.3, 263.15, 253.15)
    h_bus = cryo.surface_tank_heat_w(area, 20.3, 203.15, 263.15)
    assert h_amb > h_bus > cryo.surface_tank_heat_w(area, 20.3, 203.15, 253.15)
    # the clamp: a sky colder than the tank contributes NOTHING through
    # the blanket (the deep-space clause holds on the surface form too)
    assert cryo.surface_tank_heat_w(area, 20.3, 3.0, 253.15) == (
        pytest.approx(
            area * _H_Q_PAR * (253.15 - 20.3) / _H_DT_PAR_K, rel=1e-12
        )
    )
    assert cryo.surface_tank_heat_w(area, 20.3, 20.3, 253.15) == (
        pytest.approx(
            area * _H_Q_PAR * (253.15 - 20.3) / _H_DT_PAR_K, rel=1e-12
        )
    )
    # the no-liquid geometry: a zero area reads exactly zero
    assert cryo.surface_tank_heat_w(0.0, 20.3, 263.15, 263.15) == 0.0

    # --- the pool geometry (canon 15.3: per-tank spheres BY CAP) -------
    a_core = cryo.tank_area_m2(DRONE_FUEL_CAP_KG, LH2_DENSITY)
    a_drop = cryo.tank_area_m2(DROP_TANK_CAP_KG, LH2_DENSITY)
    # an empty pool is NO liquid: zero area, never a negative
    assert cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, 0, DROP_TANK_CAP_KG, 0.0, LH2_DENSITY
    ) == 0.0
    # a pool inside the core cap: the core sphere alone, stock-blind
    for fuel in (1.0, 12_000.0, DRONE_FUEL_CAP_KG):
        assert cryo.pool_tank_area_m2(
            DRONE_FUEL_CAP_KG, 0, DROP_TANK_CAP_KG, fuel, LH2_DENSITY
        ) == pytest.approx(a_core, rel=1e-12), fuel
    # a pool beyond the core cap with NO drops attached: still the core
    assert cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, 0, DROP_TANK_CAP_KG, 30_000.0, LH2_DENSITY
    ) == pytest.approx(a_core, rel=1e-12)
    # one drop filled: the core + the first drop's own sphere
    assert cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, 2, DROP_TANK_CAP_KG, 36_000.0, LH2_DENSITY
    ) == pytest.approx(a_core + a_drop, rel=1e-12)
    # both drops: core + two drop spheres (2^(1/3) > the one big sphere)
    full_pool = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, 2, DROP_TANK_CAP_KG, 48_000.0, LH2_DENSITY
    )
    assert full_pool == pytest.approx(a_core + 2.0 * a_drop, rel=1e-12)
    # INTEGRATION (main agent, night 44): the canon sentence says the TWO
    # DROP spheres alone carry 2^(1/3) x the one 24-t sphere's area -- the
    # subagent's first draft pinned that relation on the FULL pool (the
    # core rides too). Both honest relations, stated exactly:
    assert 2.0 * a_drop == pytest.approx(a_core * 2.0 ** (1.0 / 3.0), rel=1e-9), (
        "two 12-t spheres carry 2^(1/3) x the area of one 24-t sphere"
    )
    assert full_pool == pytest.approx(
        a_core * (1.0 + 2.0 ** (1.0 / 3.0)), rel=1e-9
    )
    # a hair over the core cap still reads the core ONLY (ceil(eps)=1 is
    # capped by the attached count -> zero drops -> the core sphere)
    assert cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, 0, DROP_TANK_CAP_KG, 24_000.001, LH2_DENSITY
    ) == pytest.approx(a_core, rel=1e-12)
    # the pool never SUBTRACTS area when under the core cap (the literal
    # ceil() is negative there; the honest reading clamps at zero)
    assert cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, 2, DROP_TANK_CAP_KG, 12_000.0, LH2_DENSITY
    ) == pytest.approx(a_core, rel=1e-12)


# ---------------- (g) the surface debit: the exact hand pin -----------------


def test_g_rover_boils_the_two_term_formula_exactly() -> None:
    """(g) RED (15.5 (g); canon 15.3): the exact per-tick books.  The
    hot plate first (noon, full pack): the two-term DAY heat at the
    rover's recorded climate, vented PASSIVELY at the module's own rate
    (the battery books NOTHING for the drift -- the dated §15.3
    amendment: no cooler component, no interception).  Then the
    midnight plate: the same passive recurrence at the night climate,
    and the long walk below the floor -- the drift never writes the
    pack (the idle drain and the heaters stay the only energy writes)
    and the tank vents the full two-term rate every tick.  Every
    expected number is THIS file's own recurrence from the recorded
    inputs."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "G-1", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    cryo = _cryo()
    # --- the hot plate: noon, full pack, the bus at its noon equilibrium
    rover.fuel_kg = 12_000.0
    rover.energy_kwh = BATTERY_KWH  # full: the charge adds 0.0 (room 0)
    rover.temp_c = -10.0  # the noon equilibrium node: step_c == 0
    out_0 = rover.energy_out_kwh
    surface.advance(NOON_TICK)
    assert surface.sun_flux == 1.0 and surface.temperature_c == -10.0
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        rover.fuel_kg, LH2_DENSITY,
    )
    heat_noon = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        rover.temp_c + 273.15,
    )
    assert heat_noon > 0.0
    boil_n, zbo_n, e_n = _night_tick_expected(
        cryo, heat_noon, BATTERY_KWH, cold_night=False
    )
    assert boil_n == pytest.approx(
        heat_noon / cryo.LH2_HVAP_J_KG * 60.0, rel=1e-9
    ), "the noon vent is the FULL passive two-term rate"
    assert zbo_n == 0.0, "the amendment: no unbooked cooler draws a watt"
    assert rover.energy_kwh == pytest.approx(e_n, abs=1e-9), (
        "the drift never writes the pack"
    )
    assert rover.energy_out_kwh == pytest.approx(
        out_0 + IDLE_DRAIN_PER_TICK, abs=1e-9
    ), "the noon pack's only energy write is the legacy idle drain"
    assert rover.fuel_kg == pytest.approx(12_000.0 - boil_n, rel=1e-9), (
        "the tank vents the passive rate"
    )
    assert rover.boiled_kg == pytest.approx(boil_n, abs=1e-12)

    # --- the midnight plate: the passive vent at the night climate ----
    fuel_0 = rover.fuel_kg
    out_1 = rover.energy_out_kwh  # recorded BEFORE the midnight tick
    _cold_plate(surface, rover, fuel_kg=fuel_0, energy_kwh=5.075, ticks=1)
    assert surface.sun_flux == 0.0 and surface.temperature_c == -70.0
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        rover.fuel_kg, LH2_DENSITY,
    )
    heat_night = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        rover.temp_c + 273.15,
    )
    assert heat_night > 0.0
    boil_1, zbo_1, e_1 = _night_tick_expected(cryo, heat_night, 5.075)
    assert boil_1 > 0.0, "the night vent is the full passive rate"
    assert zbo_1 == 0.0, "the amendment: the pack funds nothing"
    assert rover.energy_kwh == pytest.approx(e_1, abs=1e-9), (
        "the midnight pack carries ONLY the legacy writes (idle + heaters)"
    )
    assert rover.fuel_kg == pytest.approx(fuel_0 - boil_1, rel=1e-9)
    assert rover.boiled_kg == pytest.approx(boil_n + boil_1, abs=1e-12)
    assert rover.energy_out_kwh == pytest.approx(
        out_1 + IDLE_DRAIN_PER_TICK + HEATER_KWH_PER_TICK, abs=1e-9
    ), "the night pack's only writes are the legacy idle + heater draws"

    # --- below the floor: the tank vents on, the pack writes legacy -----
    boiled = boil_n + boil_1
    for _ in range(1, 12):
        e_pre = rover.energy_kwh
        boil_k, zbo_k, e_k = _night_tick_expected(cryo, heat_night, e_pre)
        assert zbo_k == 0.0, "the drift never funds itself from the pack"
        surface.advance(NIGHT_TICK)
        assert rover.energy_kwh == pytest.approx(e_k, abs=1e-9)
        assert e_pre - rover.energy_kwh == pytest.approx(
            e_pre - e_k, abs=1e-12
        ), (
            "the pack's only writes are the LEGACY ones (the idle drain, "
            "plus the night heaters while the pack rides above the floor "
            "-- the drift itself never writes a watt)"
        )
        boiled += boil_k
        assert rover.boiled_kg == pytest.approx(boiled, abs=1e-9)
        assert rover.fuel_kg == pytest.approx(
            12_000.0 - boiled, rel=1e-9
        )
    assert rover.alive, "no new death mode: the tank vents, the craft lives"
    # the passive boil IS the two-term hand form at the recorded numbers
    assert (boiled - boil_n - boil_1) / 11.0 == pytest.approx(
        heat_night / cryo.LH2_HVAP_J_KG * 60.0, rel=1e-9
    )


# ---------------- (g) the full-battery hold over a whole sol -----------------


def test_g_full_battery_holds_fuel_over_a_whole_sol() -> None:
    """(g) (15.5 (g); canon 15.3, the dated amendment): a full pack over
    a FULL sol cycle (day AND night, 1440 real ticks) -- the drift NEVER
    writes the pack (no cooler component, no interception: the pack's
    writes stay the legacy ones and the floor holds) while the tank
    vents the honest passive recurrence every tick; the mass book closes
    exactly (fuel_0 - fuel_end == boiled) and the per-tick expectation
    is THIS file's own recurrence over the moving climate."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "G-2", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    cryo = _cryo()
    rover.fuel_kg = 24_000.0  # the full core tank, no drops attached
    rover.energy_kwh = BATTERY_KWH
    fuel_0 = rover.fuel_kg
    min_e = rover.energy_kwh
    boiled_exp = 0.0
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        rover.fuel_kg, LH2_DENSITY,
    )
    for _ in range(1440):  # one whole sol: the real moving climate
        surface.advance(surface.tick + 1)
        min_e = min(min_e, rover.energy_kwh)
        if rover.fuel_kg > 0.0:
            heat_i = cryo.surface_tank_heat_w(
                area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
                rover.temp_c + 273.15,
            )
            boil_i = heat_i / cryo.LH2_HVAP_J_KG * 60.0
            boiled_exp += min(boil_i, rover.fuel_kg)
    assert rover.fuel_kg == pytest.approx(fuel_0 - boiled_exp, rel=1e-6), (
        "the tank vents the passive recurrence over the whole sol"
    )
    assert getattr(rover, "boiled_kg", 0.0) == pytest.approx(
        boiled_exp, rel=1e-6
    ), "the mass book closes: fuel lost == counter booked"
    assert boiled_exp > 0.0, "the honest vent is nonzero on this climate"
    assert min_e >= HEATER_ENERGY_FLOOR_KWH, (
        "the drift never takes the pack below the survival floor"
    )
    assert rover.alive


# ---------------- (g) the drop-tank pool + the clamped debit -----------------


def test_g_drop_tank_pool_boils_by_each_sphere() -> None:
    """(g) RED (15.5 (g); canon 15.3): a rover with TWO attached drop
    tanks and a full pool (48 t) boils by the PER-TANK sphere sum --
    the core sphere plus each drop's own sphere (2^(1/3) x the one big
    shell) -- at the frozen night's passive rate, exactly.  The spawn
    seam is the kernel's own drone channel (spawn_drone books the drop
    shells into the body mass)."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "G-3", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    _spawn_rover(sim, ship)  # the ship's own rover stays parked
    tanker = sim.spawn_drone(ship.planet_id, drop_tanks=2)
    cryo = _cryo()
    assert tanker.drop_tanks == 2
    assert tanker.fuel_cap_kg == DRONE_FUEL_CAP_KG + 2 * DROP_TANK_CAP_KG
    _cold_plate(surface, tanker, fuel_kg=48_000.0, energy_kwh=4.99, ticks=3)
    # the per-sphere composition: core + BOTH drop spheres (the pool
    # beyond the core cap fills the two attached drops)
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, tanker.drop_tanks, DROP_TANK_CAP_KG,
        tanker.fuel_kg, LH2_DENSITY,
    )
    assert area == pytest.approx(
        cryo.tank_area_m2(DRONE_FUEL_CAP_KG, LH2_DENSITY)
        + 2.0 * cryo.tank_area_m2(DROP_TANK_CAP_KG, LH2_DENSITY),
        rel=1e-12,
    ), "the pool is the SUM of the attached tank spheres, by cap"
    heat = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        tanker.temp_c + 273.15,
    )
    # the pack sits below the floor: the passive boil stands, unhurried
    assert tanker.energy_kwh < HEATER_ENERGY_FLOOR_KWH
    boil_tick = heat / cryo.LH2_HVAP_J_KG * 60.0
    assert tanker.fuel_kg == pytest.approx(48_000.0 - 3.0 * boil_tick, rel=1e-9)
    assert tanker.boiled_kg == pytest.approx(3.0 * boil_tick, abs=1e-9)


def test_g_empty_and_clamped_tanks() -> None:
    """(g) RED (15.5 (g); canon 15.3): an EMPTY tank never boils (no
    liquid: neither the heat nor the counter moves), and the debit
    CLAMPS at the stock -- a tank holding less than one tick's boil
    vents exactly its stock, the counter books the CLAMPED mass (the
    _debit_cryo_drift idiom: the clamped remainder never happened)."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "G-4", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    cryo = _cryo()
    # the scene guard doubles as the RED reason: the counter does not
    # exist on the pre-slice Unit
    assert hasattr(rover, "boiled_kg"), "scene guard: the core landed it"
    # --- the empty tank: no liquid, no boil, no counter motion ---------
    _cold_plate(surface, rover, fuel_kg=0.0, energy_kwh=BATTERY_KWH, ticks=5)
    assert rover.fuel_kg == 0.0, "an empty tank never boils"
    assert rover.boiled_kg == 0.0
    # --- the clamp: one tick's passive boil dwarfs the stock -----------
    _cold_plate(surface, rover, fuel_kg=0.004, energy_kwh=4.99, ticks=1)
    # INTEGRATION (main agent, night 44): the guard's area/heat must read
    # the PRE-TICK stock (the pool the tick started from) -- the asserts
    # below already confirmed the debit clamped it to 0.0, and a
    # cap-based sphere from a 0.0 stock would read 0 area/0 heat by
    # construction. The demand is derived from the 0.004 kg pool the
    # tick actually priced.
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        0.004, LH2_DENSITY,
    )
    heat = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        rover.temp_c + 273.15,
    )
    assert heat / cryo.LH2_HVAP_J_KG * 60.0 > 0.004, (
        "scene guard: the tick's boil exceeds the stock"
    )
    assert rover.fuel_kg == 0.0, "the debit clamps at the stock"
    assert rover.boiled_kg == pytest.approx(0.004, abs=1e-12), (
        "the counter books the CLAMPED mass (the stock), not the demand"
    )


# ---------------- (h) the rover_info keys ------------------------------------


def test_h_rover_info_carries_the_two_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(h) RED (15.5 (h); canon 15.3): the live rover's telemetry block
    carries `drift_kg_day` -- the CURRENT passive rate at the rover's
    CURRENT surface climate (kg/day = rate_kg_s * 86400, the module's
    own physics at the recorded ambient/bus numbers) -- and `boiled_kg`
    -- the cumulative counter -- on every LIVE rover at gate=1; at
    gate=0 NEITHER key exists."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "H-1", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    rover.temp_c = -20.0  # parked at the radiator floor
    surface.advance(surface.tick + 1)
    surface.advance(surface.tick + 1)
    cryo = _cryo()
    obs = sim._bot_observation(ship)
    block = obs["ship"]["rover"]
    assert isinstance(block, dict) and block["fuel_kg"] > 0.0, (
        "scene guard: the rover block is live"
    )
    # RED pre-core: the keys do not exist
    assert "drift_kg_day" in block
    assert "boiled_kg" in block
    # the passive rate at the rover's CURRENT recorded climate
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        rover.fuel_kg, LH2_DENSITY,
    )
    heat = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        rover.temp_c + 273.15,
    )
    assert block["drift_kg_day"] == pytest.approx(
        heat / cryo.LH2_HVAP_J_KG * 86400.0, rel=2e-3
    ), "the published rate is the module's own two-term passive rate"
    assert block["drift_kg_day"] > 0.0
    assert block["boiled_kg"] == pytest.approx(
        getattr(rover, "boiled_kg", 0.0), abs=0.1
    )
    # the gate-off twin: NEITHER key, nothing debits
    twin = _uniform(sim, "H-2", ROVER_STAR, ROVER_PLANET)
    rover_t = _spawn_rover(sim, twin)
    fuel_t = rover_t.fuel_kg
    monkeypatch.setattr(_cryo(), "CRYO", False)
    for _ in range(60):
        surface.advance(surface.tick + 1)
    block_t = sim._bot_observation(twin)["ship"]["rover"]
    assert "drift_kg_day" not in block_t
    assert "boiled_kg" not in block_t
    assert rover_t.fuel_kg == fuel_t, "gate off: the tank never debits"


# ---------------- (i) the pump-back sees the post-boil leftover --------------


def test_i_pump_back_sees_the_post_boil_leftover() -> None:
    """(i) RED (15.5 (i); canon 15.3): a rover that boiled Y kg on the
    surface pumps back exactly its honest post-boil leftover at recall
    -- placed = min(leftover, room), the substance-checked seam reading
    the LIVE tank, the ROVER_FUEL_TRANSFERRED event is the receipt and
    the boarding rover is left dry when the room covers it."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "I-1", ("LH2", "storable"), star=ROVER_STAR,
        planet=ROVER_PLANET, state="LANDED",
    )
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    cryo = _cryo()
    # a parked bus, the pack pinned below the floor: the passive night
    # boil runs at full rate for 240 frozen ticks -- kilograms, not grams
    _cold_plate(surface, rover, fuel_kg=24_000.0, energy_kwh=4.99, ticks=240)
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        rover.fuel_kg, LH2_DENSITY,
    )
    heat = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        rover.temp_c + 273.15,
    )
    boil_y = 240.0 * heat / cryo.LH2_HVAP_J_KG * 60.0
    assert boil_y > 1.0, "scene guard: the boil is kilograms, not dust"
    assert rover.fuel_kg == pytest.approx(24_000.0 - boil_y, rel=1e-9)
    assert rover.boiled_kg == pytest.approx(boil_y, rel=1e-9)
    # the recall seam: the boarding rover's leftover, substance-checked
    room = ship.stage_kind_room_kg(DRONE_TANK_KIND)
    leftover = rover.fuel_kg
    sim.drain_events()
    sim.recall(ship.id)  # the ascent may refuse; the pump-back ran first
    events = _of(sim.drain_events(), "ROVER_FUEL_TRANSFERRED")
    assert events, "scene guard: the pump-back fired"
    placed = events[0]["fuel_kg"]
    assert placed == pytest.approx(min(leftover, room), abs=0.1), (
        "the ship receives the rover's honest post-boil leftover"
    )
    assert placed == pytest.approx(24_000.0 - boil_y, abs=0.1), (
        "the leftover is exactly the grant minus the boiled kilograms"
    )
    assert rover.fuel_kg == pytest.approx(leftover - min(leftover, room),
                                          abs=1e-6)
    if room >= leftover:
        assert rover.fuel_kg == 0.0, "an ample room drains the rover dry"


# ---------------- (j) the 3-R resume: no retroactive debit -------------------


def test_j_unit_three_r_resume_no_retroactive_debit() -> None:
    """(j) RED (15.5 (j); canon 15.3): a Unit whose counter field does
    not exist (the simulated pre-slice pickle -- `delattr`, the plain-
    class honest mechanism) RESUMES reading 0.0: the next tick books
    only its own boil, never the pre-slice age.  The contrast state is
    a rover that has already boiled for many ticks."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "J-1", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    cryo = _cryo()
    assert hasattr(rover, "boiled_kg"), "scene guard: the core landed it"
    _cold_plate(surface, rover, fuel_kg=24_000.0, energy_kwh=4.99, ticks=30)
    boiled_1 = rover.boiled_kg
    assert boiled_1 > 0.0, "scene guard: the rover boiled pre-pickle"
    # the pre-slice pickle: the field simply does not exist on the unit
    delattr(rover, "boiled_kg")
    area = cryo.pool_tank_area_m2(
        DRONE_FUEL_CAP_KG, rover.drop_tanks, DROP_TANK_CAP_KG,
        rover.fuel_kg, LH2_DENSITY,
    )
    heat = cryo.surface_tank_heat_w(
        area, cryo.LH2_TSAT_K, surface.temperature_c + 273.15,
        rover.temp_c + 273.15,
    )
    _boil_next, _zbo, _e = _night_tick_expected(cryo, heat, rover.energy_kwh)
    fuel_pre = rover.fuel_kg
    surface.advance(NIGHT_TICK)
    # the resume: the counter re-materializes at 0.0 + the NEW tick's boil
    assert getattr(rover, "boiled_kg", 0.0) == pytest.approx(
        _boil_next, abs=1e-9
    ), "the resume books ONE tick, never the pre-slice age"
    assert rover.fuel_kg == pytest.approx(fuel_pre - _boil_next, rel=1e-9)
    assert not hasattr(rover, "boiled_kg") or rover.boiled_kg < boiled_1


# ---------------- (m) the gate: every new path is legacy when OFF ------------


def test_m_gate_off_rover_path_is_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(m) GREEN anchor, the rover half (15.5 (m); canon 15.3): with the
    gate OFF the surface cryo node is the pre-slice legacy -- the tank
    never debits, the counter never exists, the rover_info block
    publishes no new keys.  Green TODAY (nothing exists to differ); the
    core must keep it so."""
    monkeypatch.setattr(_cryo(), "CRYO", False)
    sim = SimState.create(SEED)
    ship = _uniform(sim, "M-1", ROVER_STAR, ROVER_PLANET)
    surface = sim.get_surface(ship.planet_id)
    rover = _spawn_rover(sim, ship)
    _cold_plate(surface, rover, fuel_kg=24_000.0, energy_kwh=BATTERY_KWH,
                ticks=300)
    assert rover.fuel_kg == 24_000.0, "gate off: the tank never debits"
    assert getattr(rover, "boiled_kg", 0.0) == 0.0
    block = sim._bot_observation(ship)["ship"]["rover"]
    assert isinstance(block, dict)
    assert "drift_kg_day" not in block and "boiled_kg" not in block


def test_m_gate_off_station_books_and_rows_are_legacy(
    monkeypatch: pytest.MonkeyPatch,
    real_env,
) -> None:
    """(m) GREEN anchor, the station half (15.5 (m); canon 15.2/15.1):
    with the gate OFF no ZBO window banks reactor hours (not even the
    scan stamp moves) and the designed cryo menu equals the storable
    twin's verbatim.  Green TODAY; the core must keep it so."""
    monkeypatch.setattr(_cryo(), "CRYO", False)
    # --- the station: no ZBO hours bank at gate off ----------------------
    sim_s = SimState.create(SEED)
    blocked = _designed(
        sim_s, "M-2", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_DEP, reactor_blocks=2,
    )
    sim_s.step(2 * DECIDE_EVERY_TICKS)
    assert list(blocked.reactor_s) == [0.0, 0.0], (
        "gate off: no window banks reactor hours"
    )
    assert blocked.zbo_draw_w_s == 0.0
    assert blocked.cryo_tick == -1, "the gate short-circuits BEFORE the stamp"
    # --- the rows: the designed cryo menu equals the storable twin ------
    sim_r = SimState.create(SEED)
    lh2 = _designed(
        sim_r, "M-3", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_DEP,
    )
    twin = _designed(
        sim_r, "M-4", ("storable", "storable"), star=DRIFT_STAR,
        planet=DRIFT_DEP,
    )
    rows_l = {r["planet_id"]: r for r in sim_r.reachable_targets(lh2)}
    rows_t = {r["planet_id"]: r for r in sim_r.reachable_targets(twin)}
    assert rows_l.keys() == rows_t.keys()
    for pid, row in rows_l.items():
        assert row == rows_t[pid], f"gate off: row {pid} is the twin verbatim"
        assert row["transit_drift_kg"] == 0.0
