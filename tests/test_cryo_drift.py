"""N43-S1 (night 43): the RED-side test matrix of the "CRYO DRIFT" batch --
the closure of registry issue V-20 (direction C-No.1: cryogenic propellant
boil-off / ZBO physics; the LH2 tank that today rides a 30,000-year cruise
without losing a gram).

Contract source (authoritative, fixed BEFORE the core; commit 0224af9):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 14 -- the reagent/phase
table (14.1), the sphere-equivalent tank geometry (14.2), the shell
radiation balance T_env (14.3), the MLI+parasitic heat ingress (14.4), the
boil-off debit books and the CRYO_DRIFT event (14.5), the ZBO interception
and its chain-window ledger (14.6), the closed-form chord flux of a transit
(14.7), the mission-honesty doctrine "price == debit == execution" with the
ATOMIC transit quote (14.8), observability (14.9), the VON_CRYO gate (14.11)
and THE PIN LIST 14.12 (a)-(m); docs/TZ-PHYSICS-FIDELITY.md 6.2 row V-20
(the problem statement).  The core module vnp_sim/engineering/cryo.py and
the SimState integration are written IN PARALLEL by the main agent; this
matrix documents the CONTRACT and must fail against the current kernel for
the EXPECTED reasons (the test_cluster_burn_unification.py /
test_orbit_strand.py precedent: the matrix lands BEFORE the core, the core
greens it).

The doctrine the batch pins (section 14, one honest book per tank):

  - the cryo slots are the tank DESIGN's own substances (LH2 20.3 K /
    445.4 kJ/kg, LOX 90.2 K / 213 kJ/kg, densities from REAGENTS); storable
    and xenon never drift, uniform ships have no slots at all -- the
    legacy fleet is byte-identical at ANY gate state (the early exit).
  - geometry is cap-based, not stock-based: V = cap/rho, A = (36*pi)^(1/3)
    * V^(2/3); an empty tank does not boil, a half tank takes the FULL
    heat ingress (the tank does not shrink as it empties).
  - the shell balance T_env^4 = T_CMB^4 + a_cov*F/(4*eps_cov*sigma) feeds a
    real-system MLI band term (0.75 W/m2 at the 290 K design point) plus a
    bus parasitic term (0.15 W/m2 over 260 K); deep space kills the MLI
    term (the tank is passively colder than its environment) and leaves
    the parasitics -- a station at 1 AU boils MORE than deep space.
  - ZBO: COP = 0.23 * T_sat/(T_hot - T_sat) (23% of Carnot, Hill 2007);
    the interception W_int = min(W_zbo, surplus) draws from the SAME energy
    books as the burns (the V-8b chain window, alongside burn_draw_w_s).
  - the transit quote is ATOMIC and CLOSED-FORM: the chord flux 14.7/14.8
    (piecewise exact mean over the [f_lo, f_hi] floors with the
    luminosity-ratio switch), ZBO by reactor power only (the farm is dead
    in deep cruise), ONE quote function read by the menu, the strand
    predicate, the booking and the scan -- the menu the wallet cannot
    disagree with.
  - the debit is a 3-R lazy book (cryo_tick, "no invented age") on the
    DECIDE grid, and the departure books the transit drift ATOMICALLY
    (the burn doctrine: TRANSIT ships are never scanned).

The exact pinned API (the names the core must land; every test below
touches them through the lazy `_cryo()` accessor so the FILE collects
cleanly against the pre-core kernel and each pin fails for its own
expected reason, never an ImportError of this file):

  module vnp_sim.engineering.cryo:
    CRYO, T_CMB_K, ALPHA_COV, EPS_COV, Q_MLI_W_M2, T_REF_K, Q_PAR_W_M2,
    DT_PAR_K, T_BUS_K, T_HOT_K, COP_CARNOT_FRAC, LH2_TSAT_K, LH2_HVAP_J_KG,
    LOX_TSAT_K, LOX_HVAP_J_KG, LY_AU, CRYO_REAGENT,
    tank_area_m2, tank_env_k, tank_heat_w, zbo_cop, zbo_watts,
    ship_cryo_slots, ship_drift_state, drift_rate_after_zbo,
    route_mean_flux_w_m2, transit_drift_kg
  Ship fields (3-R lazy, dataclass defaults, getattr-safe):
    cryo_tick (= -1), boiled_kg (= 0.0), zbo_draw_w_s (= 0.0),
    cryo_announced (= False)
  SimState integration:
    the DECIDE-grid scan (pinned BEHAVIOURALLY through SimState.step -- the
    scan joins the _check_fleet_mortality lattice at both call sites; the
    private method name is free), production.chain_budget_kg subtracting
    zbo_draw_w_s, travel_to_planet debiting ticket + drift atomically at
    departure, reachable_targets rows carrying "transit_drift_kg",
    affordable requiring stock >= fuel + drift, _orbit_strand_state pricing
    hop candidates WITH the drift, the ship observation's "cryo" block
    {rate_kg_day, zbo_w, boiled_kg, lh2_kg, lox_kg}, launch_plan carrying
    "transit_drift_kg", the CRYO_DRIFT event (once per ship) with the
    fields (ship_id, boiled_kg, rate_kg_day, zbo_w, lh2_kg, lox_kg), and
    the per-stage published drift lines "drift_kg_day" on the
    stage_books/blueprint rows of cryo stages (the seam name this matrix
    pins -- the client mirrors only print published data).

Honest red/green table (verified on the pre-batch HEAD `0224af9`, command:
`.venv/bin/python -m pytest tests/test_cryo_drift.py -q` -- 24 tests,
1 passed, 23 failed, every failure for its expected reason):

    (a) RED   -- test_a_uniform_gains_no_cryo_state_or_row_key /
                 test_a_designed_storable_stack_is_cryo_silent:
                 AttributeError: 'Ship' object has no attribute 'cryo_tick'
                 (the field asserts run before the lazy module import); the
                 gate-off twin test_a_gate_off_lh2_rows_equal_the_storable_twin
                 cannot even import the parallel-in-flight module
                 (ModuleNotFoundError).  The GREEN halves (no CRYO_DRIFT
                 event, no observation key, the legacy menu expressions)
                 live inside the same tests and pass today.
    (a) GREEN -- test_a_uniform_menu_keeps_the_legacy_expressions: a
                 uniform craft's menu rows are the legacy booking +
                 reserve + leak expressions bit-exactly and no scan ever
                 emits a cryo event -- the anchor fence that must STAY
                 green when the core lands.
    (b) RED   -- test_b_canon_constants_and_reagent_table /
                 test_b_reference_rate_hand_pin: ModuleNotFoundError (the
                 cryo module is parallel-in-flight); post-landing the
                 numbers are the canon's own (LH2 24 t at 1 AU boils
                 ~13.3 kg/day, hand-derived in the test from 14.2-14.4).
    (c) RED   -- test_c_deep_space_parasitic_pin: same import; the deep
                 rate is the parasitic-only term exactly, and 1 AU boils
                 more.
    (d) RED   -- test_d_full_zbo_zero_boil_and_honest_chain_window:
                 ModuleNotFoundError (the lazy import precedes the book
                 reads; the post-landing half that matters is the zero
                 boil, the zbo_draw_w_s bank and the twin-budget pacing);
                 post-landing a powered station boils zero, banks
                 W_zbo*dt into the chain window and a chain_budget_kg call
                 in the same window processes LESS than the no-ZBO twin.
    (e) RED   -- test_e_partial_interception_fractions /
                 test_e_reference_surplus_1000w_case: the module import;
                 the fraction pinned is surplus*ZBO_share of the passive
                 rate, the draw is the surplus itself.
    (f) RED   -- test_f_empty_slot_never_boils /
                 test_f_half_tank_full_heat /
                 test_f_lox_lh2_pair_debits_both_slots: the module
                 import; the empty tank never boils, the half tank takes
                 the full ingress, the LOX/LH2 pair debits BOTH slots.
    (g) RED   -- test_g_chord_flux_closed_form: the module import; the
                 closed form is checked against the test's own integral
                 of canon 14.7/14.8 (endpoint degeneracy, the switch
                 clamp, the floors).
    (h) RED   -- test_h_three_r_resume_no_invented_age: AttributeError;
                 post-landing a simulated pre-slice pickle (delattr) is
                 STAMPED without a retroactive debit and starts a NEW
                 age on the next grid.
    (i) RED   -- test_i_intra_menu_row_and_atomic_booking /
                 test_i_interstellar_refusal_and_zbo_twin:
                 ModuleNotFoundError (the lazy import precedes the row-key
                 reads; post-landing the intra pin keeps the burn price
                 separate from transit_drift_kg, affordable prices
                 fuel + drift, and travel_to_planet debits ticket +
                 leak + drift atomically at departure while the TRANSIT
                 legs are never scanned; the interstellar pin refuses the
                 row an unpowered LH2 stack's fuel alone covers (the drift
                 is the honest refusal) while a reactor twin books it with
                 drift exactly 0.0).
    (j) RED   -- test_j_strand_predicate_prices_the_drift /
                 test_j_launch_plan_carries_the_drift:
                 ModuleNotFoundError (the lazy import precedes the verdict
                 reads); pre-core the knife-edge stock still books the hop
                 (can_hop True, the booking succeeds) -- the drift is what
                 the predicate and the launch plan do not price yet.
    (k) RED   -- test_k_cryo_drift_event_once_with_the_fields:
                 AssertionError (0 events -- no CRYO_DRIFT event exists
                 today); post-landing it fires exactly once per ship with
                 all six fields.
    (l) RED   -- test_l_observation_cryo_block_and_stage_lines:
                 ModuleNotFoundError (the lazy import precedes the
                 observation read; the uniform half -- no key -- is green
                 today and must stay green);
                 test_l_client_mirror_row_present: AssertionError -- the
                 client mirror string is not committed yet (the mirror
                 lands in the core's commit).
    (m) RED   -- test_m_gate_off_every_path_is_legacy /
                 test_m_gate_env_wiring_default_on: ModuleNotFoundError;
                 post-landing VON_CRYO=0 makes every path (scan, menu,
                 booking, observation) byte-legacy for a DESIGNED LH2
                 stack, and the default gate state is ON.

Oracle discipline: every number is either the kernel's own pure function
(book_cluster_burn, cluster_flow_shares, surface_burn_ticket, the menu's
own expressions) or THIS file's independent hand formula written straight
from canon 14.2-14.8 (the ` _hand_*` helpers below, with the canon's own
constants retyped -- they are cross-checked against the kernel's single
homes in the (b) pins).  Scene constants (planet ids, tank shares, stock
levels) are fixture parameters; no wall clock, no RNG beyond the seeded
universe the fixtures already build.
"""

from __future__ import annotations

import importlib
import math

import pytest

from vnp_sim.core.si import DECIDE_EVERY_TICKS, SIGMA, TICK_SECONDS
from vnp_sim.engineering.components import REAGENTS
from vnp_sim.engineering.fleet_design import (
    SOLAR_CONSTANT_W_M2,
    local_flux_w_m2,
)
from vnp_sim.engineering.production import (
    PROP_SYNTH_J_PER_KG,
    chain_budget_kg,
    chain_power_w,
)
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    staged_burn_from_ignition,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    AU_M,
    LIGHT_YEAR_M,
    SimState,
    hop_cruise_ms,
    hop_duration_s,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)
from vnp_sim.universe.sim import reactor_supply_w as _reactor_supply_w

# NOTE (RED discipline): vnp_sim.engineering.cryo is a NEW kernel module,
# written IN PARALLEL with this matrix.  It is touched ONLY through the
# lazy `_cryo()` accessor inside the tests, so this file imports cleanly
# against the pre-core kernel and every pin fails for its own expected
# reason (ModuleNotFoundError / AttributeError / KeyError), never for an
# ImportError of this file.

SEED = 42  # the battery-default legacy universe (the conftest default)
SEED_MENU = 20261212  # the N42 menu seed: legacy alpha-cen has 4 close orbits
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
PULSE = "nuclear-pulse"
CHEM = "chemical"
# The reference tank of canon 14.12 (b): 24 t of LH2 at 71 kg/m3.
REF_CAP_KG = 24_000.0
REF_FLUX_W_M2 = 1361.0  # 1 AU, L = 1 (the canon's own demo point)
# The drifting-station scenes: the real measured solar system carries the
# far-out worlds where the dry-scaled farm cannot feed the ZBO (sol-saturn
# for the booking/strand scenes, sol-neptune for the boil/event scenes).
DRIFT_STAR = "sol"
DRIFT_BOOK_PLANET = "sol-saturn"
DRIFT_BOOK_TARGET = "sol-ceres"
DRIFT_BOIL_PLANET = "sol-neptune"
# The interstellar scene (the N42 legacy menu universe): a pulse stack is
# the only family that books real interstellar rows.
INTER_STAR = "alpha-cen"
INTER_PLANET = "alpha-cen-p1"
INTER_TARGET = "sol-p1"
# The far dim-star LANDED scene for the launch_plan pin (barnard 0.0035 L:
# the only station class where a LANDABLE world still boils).
PLAN_STAR = "barnard"
PLAN_PLANET = "barnard-p3"


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_first_departure.py contract: these sims see the REAL
    measured universe (the battery default is the legacy generation; the
    measured system carries the far-out real worlds and sol-earth at
    exactly 1 AU -- the canon's reference flux)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEXT", raising=False)


def _cryo():
    """The parallel-in-flight core module (canon 14): imported INSIDE the
    tests so the file collects cleanly against the pre-core kernel (the
    N40/N42 discipline)."""
    import vnp_sim.engineering.cryo as cryo

    return cryo


def _intra_drift_quote(cryo, ship, total_s: float, lum: float, dep, tgt):
    """N44 (C-№5, canon 15.1): the intra quote's NEW one-source basis -- the
    closed linear radius sweep <F> = L*S/(a_dep*a_tgt) replaces the night-43
    degenerate chord window (the REGISTERED ROTATION with its dated
    differential: the honest MEAN of the transfer's own bounds instead of
    the conservative max-endpoint bound; every consumer -- the menu row, the
    strand predicate, the booking debit -- reads the same `_hop_transit_drift`
    point, so this hand form mirrors the kernel's own new basis).

    N45 re-pin (canon 16.4, the dated night-45 differential): the quote
    prices at the LIVE bus node of the SAME mean flux -- the kernel's
    own one-book basis (bus_thermal.bus_k_for), the 280 K point only
    under the gate-off hatch."""
    from vnp_sim.engineering import bus_thermal

    _mean_flux = cryo.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
    debits, zbo_w_s = cryo.transit_debits_at_flux(
        ship,
        total_s,
        _mean_flux,
        _reactor_supply_w(ship),
        bus_k=bus_thermal.bus_k_for(ship, _mean_flux),
    )
    return (sum(kg for _j, _w, _k, kg in debits), zbo_w_s)


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


def _bus_node_k(ship, flux_w_m2: float) -> float:
    """N45 (canon 16.4): the file's one lazy alias of the live bus node --
    every re-pinned oracle prices with the SAME book the kernel's wiring
    reads (bus_thermal.bus_k_for)."""
    from vnp_sim.engineering.bus_thermal import bus_k_for

    return bus_k_for(ship, flux_w_m2)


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
    state: str = "ORBITING",
):
    """A DESIGNED stack whose tanks declare `kinds` per stage through the
    genome DESIGN channel (the B-5 field the spawn mirrors into
    stage_structs -- the test_rover_kind_seam idiom), every tank filled to
    its own cap, per-stage stocks synced into the pool."""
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


def _set_pool(ship, pool_kg: float, bus_floor: float) -> None:
    """Place `pool_kg` across the live tanks with the bus tank at
    `bus_floor` (the D-15-friendly split the scenes own; white-box state
    the test controls, the same struct fields the builder writes)."""
    ship._seed_stage_stocks_once()
    structs = ship.stage_structs
    bus = ship.bus_stage_index
    st_bus = structs[bus]
    other = [j for j in range(len(structs)) if j != bus]
    assert st_bus.propellant_cap_kg >= bus_floor, "scene guard: the split fits"
    assert all(structs[j].propellant_cap_kg >= 0.0 for j in other)
    st_bus.propellant_kg = float(bus_floor)
    rest = float(pool_kg) - float(bus_floor)
    for j in other:  # the auxiliary order: descending index, exact floats
        room = structs[j].propellant_cap_kg
        take = min(max(0.0, rest), room)
        structs[j].propellant_kg = take
        rest -= take
    if structs[0].propellant_kind_2:  # a pair stage: keep the O/F honest
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        st0 = structs[0]
        total = float(st0.propellant_kg)
        st0.propellant_kg = total / (1.0 + CHEM_STAGE_O_F)
        st0.propellant_2_kg = total - st0.propellant_kg
    ship._sync_fuel_from_stocks()


def _menu_landing_ticket(sim: SimState, ship, tgt):
    """The menu's own landing ticket at `tgt` -- the exact expression
    sim.reachable_targets/_orbit_strand_state price the reserve with (the
    bus-stage basis at the target's clear-sky flux; the N23-12 mirror
    rule).  None = the row is land_ok=False."""
    m_star = sim.stars.get(tgt.star_id)
    m_theta = sim._burn_throttle_at(
        ship,
        ship.bus_stage_index,
        local_flux_w_m2(m_star.luminosity_solar if m_star else 1.0, tgt.a_au),
    )
    m_ue, m_thrust, m_stages = ship.surface_burn_params()
    if m_theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
        m_thrust *= m_theta
    return surface_burn_ticket(
        ship.dry_kg + ship.hold_kg,
        low_orbit_speed_ms(tgt),
        m_thrust,
        surface_gravity_ms2(tgt),
        m_ue,
        m_stages,
        phase="landing",
    )


# ------- the independent hand oracles (canon 14.2-14.8, retyped) ------------
# These are NOT the module's formulas: they are this file's own reading of
# the contract, with the canon's constants typed here independently and
# cross-checked against the kernel's single homes in the (b) pins.  If the
# core and the canon disagree, the (b)/(c)/(g) pins catch it here.

_H_T_CMB_K = 2.7
_H_ALPHA_COV = 0.20
_H_EPS_COV = 0.90
_H_Q_MLI = 0.75
_H_T_REF_K = 290.0
_H_Q_PAR = 0.15
_H_DT_PAR_K = 260.0
_H_T_BUS_K = 280.0
_H_T_HOT_K = 300.0
_H_COP_CARNOT_FRAC = 0.23
_H_SOLAR = 1361.0
_H_SIGMA = 5.670374419e-8


def _hand_area_m2(cap_kg: float, density_kg_m3: float) -> float:
    """Canon 14.2: the sphere-equivalent shell of a CAP-sized tank."""
    volume = cap_kg / density_kg_m3
    return (36.0 * math.pi) ** (1.0 / 3.0) * volume ** (2.0 / 3.0)


def _hand_env_k4(flux_w_m2: float) -> float:
    """Canon 14.3: the shell radiation balance (kept in the fourth power --
    the school of thermal.py's array_temp_c)."""
    return _H_T_CMB_K**4 + _H_ALPHA_COV * flux_w_m2 / (
        4.0 * _H_EPS_COV * _H_SIGMA
    )


def _hand_heat_w(area_m2: float, t_sat_k: float, flux_w_m2: float) -> float:
    """Canon 14.4: MLI band term (clamped -- deep space kills it) plus the
    bus parasitic term."""
    mli = _H_Q_MLI * max(0.0, _hand_env_k4(flux_w_m2) - t_sat_k**4) / (
        _H_T_REF_K**4 - t_sat_k**4
    )
    par = _H_Q_PAR * (_H_T_BUS_K - t_sat_k) / _H_DT_PAR_K
    return area_m2 * (mli + par)


def _hand_mean_flux_w_m2(
    l_dep: float, l_tgt: float, d_au: float, a_dep_au: float, a_tgt_au: float
) -> float:
    """Canon 14.7/14.8: the closed piecewise mean of the chord flux with
    the per-endpoint floors, written out as the integral this file
    integrates by hand (the dep branch to the switch, the tgt branch from
    it; the degenerate endpoint case takes the max endpoint flux)."""
    f_lo = a_dep_au / d_au
    f_hi = 1.0 - a_tgt_au / d_au
    if f_hi <= f_lo:
        return max(
            l_dep * _H_SOLAR / (a_dep_au * a_dep_au),
            l_tgt * _H_SOLAR / (a_tgt_au * a_tgt_au),
        )
    f_sw = math.sqrt(l_dep) / (math.sqrt(l_dep) + math.sqrt(l_tgt))
    f_sw = min(max(f_sw, f_lo), f_hi)
    i_dep = (
        l_dep
        * _H_SOLAR
        / (d_au * d_au)
        * max(0.0, 1.0 / f_lo - 1.0 / f_sw)
    )
    i_tgt = (
        l_tgt
        * _H_SOLAR
        / (d_au * d_au)
        * max(0.0, 1.0 / (1.0 - f_hi) - 1.0 / (1.0 - f_sw))
    )
    return (i_dep + i_tgt) / (f_hi - f_lo)


def _hand_route_drift_kg_s(
    ship, l_dep: float, l_tgt: float, d_au: float, a_dep_au: float,
    a_tgt_au: float, density: dict[str, float],
    tsat: dict[str, float], hvap: dict[str, float],
) -> float:
    """The per-slot passive boil rate along a route, composed by THIS file
    from the canon pieces (14.2 -> 14.4 -> 14.5) over the module's own slot
    listing -- the self-consistency oracle for the ship-level quotes."""
    total = 0.0
    for _j, kind, cap_kg, stock_kg, t_sat, h_vap in _cryo().ship_cryo_slots(
        ship
    ):
        if stock_kg <= 0.0:
            continue  # 14.2: an empty tank does not boil
        area = _hand_area_m2(cap_kg, density[kind])
        flux = _hand_mean_flux_w_m2(l_dep, l_tgt, d_au, a_dep_au, a_tgt_au)
        total += _hand_heat_w(area, t_sat, flux) / h_vap
    return total


# ---------------- (a) uniform byte-identity, both gate states --------------


def test_a_uniform_menu_keeps_the_legacy_expressions() -> None:
    """(a) GREEN anchor (14.12 (a), the uniform half): a uniform craft's
    menu rows keep the STRUCTURAL legacy pricing -- the booking's uniform
    branch IS the staged book, the row adds the menu's own landing ticket
    and the leak surcharge, affordable mirrors the pool check -- and no
    DECIDE grid ever emits a cryo event or a new observation key.

    N53 (V-19, canon 23.1/23.3 p.8 -- dated re-expression): the booking
    now prices from the REAL ignition stack (the whole tank rides) and
    the uniform branch is the FLY book staged_burn_from_ignition -- the
    byte-legacy load form survives only at the minimal-load corner (the
    corner lemma 23.4 (g)); the anchors rotated the night this landed
    (canon 23.1: all six, dated).  The SCHEMA pins below stay: no cryo
    keys, the row composes THE booking verbatim, affordable mirrors the
    pool check."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "A-U1", "sol", "sol-p1")
    theta_menu = sim._burn_throttle(ship, None)
    menu = sim.reachable_targets(ship)
    assert menu, "scene guard: the legacy menu has rows"
    sim.step(4 * DECIDE_EVERY_TICKS)  # several DECIDE grids, nothing new
    assert not _of(sim.drain_events(), "CRYO_DRIFT")
    obs = sim._bot_observation(ship)
    assert "cryo" not in obs["ship"]
    dry = ship.dry_kg + ship.hold_kg
    # N51 (V-19): the menu rows price from the REAL ignition stack -- the
    # same ignition_kg basis _hop_candidates hands every consumer (the
    # whole tank rides the burn, never free acceleration).
    ignition = dry + ship.fuel_kg
    by_pid = {r["planet_id"]: r for r in menu}
    for cand in sim._hop_candidates(ship):
        pid = cand["planet_id"]
        row = by_pid.get(pid)
        if row is None:
            continue  # an unbookable row is honestly absent (the N42 rule)
        booking = ship.book_cluster_burn(ignition, cand["dv_ms"], theta_menu)
        assert booking is not None and booking[0] == ()
        # the uniform branch is the FLY book, EXACT float equality (the
        # staged_burn_from_ignition bisection is the menu's own branch)
        assert booking[1] == staged_burn_from_ignition(
            ignition, cand["dv_ms"], ship.ue_ms, ship.stages
        )
        land = _menu_landing_ticket(sim, ship, sim.planet(pid))
        if land is None:
            assert math.isinf(row["fuel_kg"]) and row["land_ok"] is False
            continue
        fuel_req = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac)
        assert row["fuel_kg"] == round(fuel_req, 1)
        # the affordable mirror: the pool check on the UNROUNDED price
        # (a uniform craft's bus shortage is identically 0.0)
        assert row["affordable"] == (
            row["land_ok"] and ship.fuel_kg + 1e-9 >= fuel_req
        )


def test_a_uniform_gains_no_cryo_state_or_row_key() -> None:
    """(a) RED half (14.12 (a)): across many DECIDE grids a uniform ship's
    cryo books stay at their dataclass defaults (cryo_tick -1, boiled 0.0,
    zbo draw 0.0), the pure slot/quote reads see NO slots, and every menu
    row's transit_drift_kg is exactly 0.0 -- the uniform fleet never
    mutates on the cryo path (the early exit, any gate state)."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "A-U2", "sol", "sol-p1")
    sim.step(4 * DECIDE_EVERY_TICKS)
    assert not _of(sim.drain_events(), "CRYO_DRIFT")
    # the 3-R books are untouched fresh-state defaults
    assert ship.cryo_tick == -1  # RED pre-core: AttributeError
    assert ship.boiled_kg == 0.0
    assert ship.zbo_draw_w_s == 0.0
    assert ship.cryo_announced is False
    cryo = _cryo()
    assert cryo.ship_cryo_slots(ship) == ()
    assert cryo.transit_drift_kg(
        ship, 1.0e9, 1.0, 1.0, 100_000.0, 1.0, 1.0, 0.0
    ) == (0.0, 0.0)
    # the menu rows publish the drift line at exactly zero
    for row in sim.reachable_targets(ship):
        assert row["transit_drift_kg"] == 0.0  # RED pre-core: KeyError


def test_a_designed_storable_stack_is_cryo_silent() -> None:
    """(a) RED half (14.12 (a), the designed-storable twin): a DESIGNED
    stack whose every tank declares "storable" is as cryo-silent as the
    uniform fleet -- no slots, no events, no observation block, no drift
    in any menu row."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "A-S1", ("storable", "storable"), star="sol", planet="sol-p1"
    )
    sim.step(3 * DECIDE_EVERY_TICKS)
    assert not _of(sim.drain_events(), "CRYO_DRIFT")
    obs = sim._bot_observation(ship)
    assert "cryo" not in obs["ship"]  # green today; must stay green
    assert ship.cryo_tick == -1  # RED pre-core: AttributeError
    assert ship.boiled_kg == 0.0
    assert ship.zbo_draw_w_s == 0.0
    cryo = _cryo()
    assert cryo.ship_cryo_slots(ship) == ()
    state = cryo.ship_drift_state(ship, 1361.0)
    assert state["slots"] == 0
    assert state["rate_kg_s"] == 0.0
    assert state["zbo_w"] == 0.0
    for row in sim.reachable_targets(ship):
        assert row["transit_drift_kg"] == 0.0


def test_a_gate_off_lh2_rows_equal_the_storable_twin(
    monkeypatch: pytest.MonkeyPatch,
    real_env,
) -> None:
    """(a) RED half (14.12 (a) + 14.11): with the gate OFF a DESIGNED LH2
    stack's menu is INDISTINGUISHABLE from its storable twin -- the rows
    are equal dicts (the gate short-circuits before any pricing publishes
    anything) and the observation carries no cryo block.  The scene is the
    drifting sol-saturn station: gate ON the same ship's row carries a
    positive drift (pinned in (i)), so the equality below really is the
    gate's doing."""
    sim = SimState.create(SEED)
    lh2 = _designed(
        sim, "A-G1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    twin = _designed(
        sim, "A-G2", ("storable", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    monkeypatch.setattr(_cryo(), "CRYO", False)
    rows_l = {r["planet_id"]: r for r in sim.reachable_targets(lh2)}
    rows_t = {r["planet_id"]: r for r in sim.reachable_targets(twin)}
    assert rows_l.keys() == rows_t.keys(), (
        "scene guard: both twins price the same candidate set"
    )
    for pid, row in rows_l.items():
        assert row == rows_t[pid], (
            f"gate off: row {pid} must be the storable twin verbatim"
        )
        assert row["transit_drift_kg"] == 0.0
    assert "cryo" not in sim._bot_observation(lh2)["ship"]
    sim.step(2 * DECIDE_EVERY_TICKS)
    assert lh2.cryo_tick == -1  # the gate short-circuits BEFORE mutation
    assert lh2.boiled_kg == 0.0
    assert lh2.zbo_draw_w_s == 0.0
    assert not _of(sim.drain_events(), "CRYO_DRIFT")


# ---------------- (b) the reference rate hand pin ----------------------------


def test_b_canon_constants_and_reagent_table() -> None:
    """(b) RED (14.12 (b); the constants of 14.1-14.6): the module's own
    numbers ARE the canon's, the reagent table carries the cryo pair with
    their saturation/latent constants, storable/xenon never appear, and
    the two shared physical constants are the kernel's single homes
    (core.si.SIGMA; the 1361 W/m2 solar constant)."""
    cryo = _cryo()
    assert cryo.T_CMB_K == 2.7
    assert cryo.ALPHA_COV == 0.20
    assert cryo.EPS_COV == 0.90
    assert cryo.Q_MLI_W_M2 == 0.75
    assert cryo.T_REF_K == 290.0
    assert cryo.Q_PAR_W_M2 == 0.15
    assert cryo.DT_PAR_K == 260.0
    assert cryo.T_BUS_K == 280.0
    assert cryo.T_HOT_K == 300.0
    assert cryo.COP_CARNOT_FRAC == 0.23
    assert cryo.LH2_TSAT_K == 20.3
    assert cryo.LH2_HVAP_J_KG == 445_400.0
    assert cryo.LOX_TSAT_K == 90.2
    assert cryo.LOX_HVAP_J_KG == 213_000.0
    assert cryo.CRYO_REAGENT == {
        "LH2": (20.3, 445_400.0),
        "LOX": (90.2, 213_000.0),
    }
    assert "storable" not in cryo.CRYO_REAGENT
    assert "xenon" not in cryo.CRYO_REAGENT
    # the shared physics homes this file's hand constants were retyped from
    assert _H_SIGMA == SIGMA
    assert _H_SOLAR == SOLAR_CONSTANT_W_M2
    # 1 light-year in AU (canon 14.7) -- the kernel's own year/meter pair is
    # THE book (63 240.873); the textbook 63 241 is the band it sits in (the
    # two literals differ by 3.2e-6 rel -- the matrix's honest reconciliation
    # of the contract's wording with the kernel's single source).
    assert cryo.LY_AU == pytest.approx(LIGHT_YEAR_M / AU_M, rel=1e-6)
    assert cryo.LY_AU == pytest.approx(63_241.077, rel=5e-6)  # the band
    # the reagent densities feed the geometry (single source: REAGENTS)
    assert REAGENTS["LH2"].density_kg_m3 == 71.0
    assert REAGENTS["LOX"].density_kg_m3 == 1141.0
    assert REAGENTS["LH2"].cryo is True
    assert REAGENTS["LOX"].cryo is True
    assert REAGENTS["storable"].cryo is False


def test_b_reference_rate_hand_pin(real_env) -> None:
    """(b) RED (14.12 (b), the reference numbers): the LH2 tank of
    24 000 kg at 1 AU (L = 1) boils at the hand rate of canon 14.2-14.4 --
    V = 338.03 m3, A ~ 234.8 m2, q ~ 0.291 W/m2, Qdot ~ 68.3 W,
    ~1.534e-4 kg/s ~ 13.3 kg/day ~ 0.055 %/day -- every number asserted
    against THIS file's independent formula (the ` _hand_*` oracle), never
    against the doc's rounded digits."""
    cryo = _cryo()
    rho = REAGENTS["LH2"].density_kg_m3
    # the geometry pin: the sphere-equivalent shell
    area = cryo.tank_area_m2(REF_CAP_KG, rho)
    assert area == pytest.approx(_hand_area_m2(REF_CAP_KG, rho), rel=1e-3)
    assert area == pytest.approx(234.8, rel=1e-3)  # the canon's reference
    # the environment pin: the shell balance at 1 AU
    env_k4 = cryo.tank_env_k(REF_FLUX_W_M2) ** 4
    assert env_k4 == pytest.approx(
        _hand_env_k4(REF_FLUX_W_M2), rel=1e-6
    )
    # the heat ingress pin: MLI band + bus parasitics
    heat = cryo.tank_heat_w(area, cryo.LH2_TSAT_K, REF_FLUX_W_M2)
    assert heat == pytest.approx(
        _hand_heat_w(area, 20.3, REF_FLUX_W_M2), rel=1e-3
    )
    # the boil rate pin: mdot = Qdot / h_vap (canon 14.5)
    rate = heat / cryo.LH2_HVAP_J_KG
    assert rate == pytest.approx(1.534e-4, rel=1e-3)  # the canon demo band
    assert rate * 86_400.0 == pytest.approx(13.26, rel=1e-3)  # kg/day
    assert rate * 86_400.0 / REF_CAP_KG == pytest.approx(
        5.525e-4, rel=1e-3
    )  # the 0.055 %/day band (13.26 kg/day on 24 t -- the literal this
    # matrix's own kg/day pin implies; the first draft's 5.53e-4 was 1.2e-3
    # off its own oracle, outside the tolerance it declared)
    # the ship-level read composes the same physics over the live slots
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "B-1", ("LH2", "storable"), star=DRIFT_STAR, planet="sol-earth"
    )
    st0 = ship.stage_structs[0]  # the reference tank: 24 t of LH2
    st0.propellant_cap_kg = REF_CAP_KG
    st0.propellant_kg = REF_CAP_KG
    ship._sync_fuel_from_stocks()
    state = cryo.ship_drift_state(ship, REF_FLUX_W_M2)
    assert state["slots"] == 1
    assert state["lh2_kg"] == pytest.approx(REF_CAP_KG, abs=1e-9)
    assert state["lox_kg"] == 0.0
    assert state["rate_kg_s"] == pytest.approx(rate, rel=1e-3)
    assert state["zbo_w"] == pytest.approx(
        cryo.zbo_watts(heat, cryo.LH2_TSAT_K), rel=1e-3
    )


# ---------------- (c) deep space vs the star --------------------------------


def test_c_deep_space_parasitic_pin() -> None:
    """(c) RED (14.12 (c)): at zero flux the MLI term is EXACTLY zero
    (T_env 2.7 K < T_sat -- the tank is passively colder than its
    environment; canon 14.4's deep-space clause) and the rate is the
    parasitic-only term verbatim; a station at 1 AU boils MORE than deep
    space."""
    cryo = _cryo()
    rho = REAGENTS["LH2"].density_kg_m3
    area = cryo.tank_area_m2(REF_CAP_KG, rho)
    # the clamp: the deep MLI term is exactly zero, the heat is ONLY the
    # bus parasitics (a 260 K bus pushing through the plumbing)
    par_only = area * _H_Q_PAR * (_H_T_BUS_K - 20.3) / _H_DT_PAR_K
    assert cryo.tank_heat_w(area, cryo.LH2_TSAT_K, 0.0) == pytest.approx(
        par_only, rel=1e-12
    )
    deep_rate = cryo.tank_heat_w(area, 20.3, 0.0) / cryo.LH2_HVAP_J_KG
    assert deep_rate * 86_400.0 == pytest.approx(6.82, rel=1e-3)  # kg/day
    hot_rate = (
        cryo.tank_heat_w(area, 20.3, REF_FLUX_W_M2) / cryo.LH2_HVAP_J_KG
    )
    assert hot_rate > deep_rate, "a station at 1 AU boils more than deep space"
    # the LOX twin: the same deep-space physics at its own saturation point
    rho_ox = REAGENTS["LOX"].density_kg_m3
    area_ox = cryo.tank_area_m2(REF_CAP_KG, rho_ox)
    lox_deep = cryo.tank_heat_w(area_ox, cryo.LOX_TSAT_K, 0.0)
    assert lox_deep == pytest.approx(
        area_ox * _H_Q_PAR * (_H_T_BUS_K - 90.2) / _H_DT_PAR_K, rel=1e-12
    )
    # the shell balance keeps the CMB floor: zero flux is not -273 C of sky
    assert cryo.tank_env_k(0.0) == pytest.approx(_H_T_CMB_K, rel=1e-9)


# ---------------- (d) ZBO at full power: zero boil, honest window ----------


def test_d_full_zbo_zero_boil_and_honest_chain_window(real_env) -> None:
    """(d) RED (14.12 (d); canon 14.6): a station whose power (the
    dry-scaled farm at 1 AU) covers W_zbo boils NOTHING -- the stock is
    untouched, the counter stays 0.0 -- and the interception banks
    W_int*dt into the SAME chain window the burns draw from, so a
    chain_budget_kg call in that window processes strictly less than an
    identical no-ZBO twin (the window shares its joules honestly)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "D-1", ("LH2", "storable"), star=DRIFT_STAR, planet="sol-earth"
    )
    flux = sim._chain_flux(ship)
    power = chain_power_w(ship, flux)
    cryo = _cryo()
    zbo_w = cryo.ship_drift_state(ship, flux)["zbo_w"]
    assert 0.0 < zbo_w < power, (
        "scene guard: the farm covers the ZBO demand but the demand exists"
    )
    sim.step(2 * DECIDE_EVERY_TICKS)  # grid 1: the stamp; grid 2: the debit
    assert not _of(sim.drain_events(), "CRYO_DRIFT")
    assert ship.cryo_tick == sim.tick  # RED pre-core: AttributeError
    assert ship.boiled_kg == 0.0, "full interception: zero boil"
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        ship.stage_structs[0].propellant_cap_kg, abs=1e-9
    ), "nothing left the tank"
    # the interception drew W_zbo * dt from the shared window
    assert ship.zbo_draw_w_s == pytest.approx(
        zbo_w * DECIDE_EVERY_TICKS * TICK_SECONDS, rel=1e-9
    )
    # the twin: the same genome on storable tanks books no ZBO at all
    sim_t = SimState.create(SEED)
    twin = _designed(
        sim_t, "D-2", ("storable", "storable"), star=DRIFT_STAR,
        planet="sol-earth",
    )
    # same-phase guard: both FRESH (the two-grid panel dose ages health by
    # ~1.7e-6 -- a post-step vs pre-step compare would pin that drift, not
    # the hardware; the matrix's honest reconciliation of its own scene)
    assert chain_power_w(twin, sim_t._chain_flux(twin)) == pytest.approx(
        power, rel=1e-9
    ), "scene guard: the twins share the power hardware"
    sim_t.step(2 * DECIDE_EVERY_TICKS)
    # THE WINDOW: each craft's OWN aged power (the same hardware, the same
    # two grids of dose) -- the cryo twin's budget is smaller by its ZBO draw
    power_cryo = chain_power_w(ship, flux)
    power_twin = chain_power_w(twin, sim_t._chain_flux(twin))
    assert power_twin == pytest.approx(power_cryo, rel=1e-9)
    budget_cryo = chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, flux
    )
    budget_twin = chain_budget_kg(
        twin, sim_t.tick, PROP_SYNTH_J_PER_KG, sim_t._chain_flux(twin)
    )
    assert budget_cryo == pytest.approx(
        (
            power_cryo * DECIDE_EVERY_TICKS * TICK_SECONDS - ship.zbo_draw_w_s
        )
        / PROP_SYNTH_J_PER_KG,
        rel=1e-9,
    ), "the window spends its joules on the ZBO first"
    assert budget_twin == pytest.approx(
        power_twin * DECIDE_EVERY_TICKS * TICK_SECONDS / PROP_SYNTH_J_PER_KG,
        rel=1e-9,
    )
    assert budget_cryo < budget_twin


# ---------------- (e) partial interception ----------------------------------


def test_e_partial_interception_fractions(real_env) -> None:
    """(e) RED (14.12 (e); canon 14.6): under a power deficit the
    interception is W_int = min(W_zbo, max(surplus, 0)) -- the boil drops
    by exactly the intercepted fraction surplus*ZBO_share and the draw is
    the surplus itself; an over-generous surplus intercepts only the
    demand (never more), a negative surplus intercepts nothing."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "E-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    flux = sim._chain_flux(ship)
    cryo = _cryo()
    state = cryo.ship_drift_state(ship, flux)
    passive, zbo_w = state["rate_kg_s"], state["zbo_w"]
    cop = cryo.zbo_cop(cryo.LH2_TSAT_K)
    surplus = chain_power_w(ship, flux)
    assert 0.0 < surplus < zbo_w, (
        "scene guard: the far station feeds only a partial interception"
    )
    # the scan-side rate after its own interception (the pinned API)
    boil, draw = cryo.drift_rate_after_zbo(ship, flux, surplus)
    assert draw == pytest.approx(surplus, rel=1e-9)
    assert boil == pytest.approx(
        passive - surplus * cop / cryo.LH2_HVAP_J_KG, rel=1e-9
    )
    # canon (e): the boiled fraction is 1 - surplus/W_zbo
    assert boil == pytest.approx(
        passive * (1.0 - surplus / zbo_w), rel=1e-9
    )
    # the surplus never overdraws: a huge surplus intercepts the demand only
    boil_full, draw_full = cryo.drift_rate_after_zbo(ship, flux, 100.0 * zbo_w)
    assert boil_full == 0.0
    assert draw_full == pytest.approx(zbo_w, rel=1e-9)
    # a dead bus intercepts nothing: the passive rate stands
    boil_zero, draw_zero = cryo.drift_rate_after_zbo(ship, flux, 0.0)
    assert (boil_zero, draw_zero) == (passive, 0.0)
    boil_neg, draw_neg = cryo.drift_rate_after_zbo(ship, flux, -1.0)
    assert (boil_neg, draw_neg) == (passive, 0.0)


def test_e_reference_surplus_1000w_case(real_env) -> None:
    """(e) RED (14.12 (e), the reference numbers): the 24 t LH2 tank at
    1 AU under a 1000 W surplus boils (Qdot - 1000*COP)/h_vap ~ 1.16e-4
    kg/s -- the canon's own demo of a partial interception, asserted
    against this file's hand formula."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "E-2", ("LH2", "storable"), star=DRIFT_STAR, planet="sol-earth"
    )
    st0 = ship.stage_structs[0]
    st0.propellant_cap_kg = REF_CAP_KG
    st0.propellant_kg = REF_CAP_KG
    ship._sync_fuel_from_stocks()
    cryo = _cryo()
    rho = REAGENTS["LH2"].density_kg_m3
    area = cryo.tank_area_m2(REF_CAP_KG, rho)
    heat = cryo.tank_heat_w(area, cryo.LH2_TSAT_K, REF_FLUX_W_M2)
    cop = cryo.zbo_cop(cryo.LH2_TSAT_K)
    assert cop == pytest.approx(
        _H_COP_CARNOT_FRAC * 20.3 / (_H_T_HOT_K - 20.3), rel=1e-9
    )
    assert cryo.zbo_watts(heat, 20.3) == pytest.approx(4093.0, rel=1e-3)
    boil, draw = cryo.drift_rate_after_zbo(ship, REF_FLUX_W_M2, 1000.0)
    assert draw == 1000.0
    assert boil == pytest.approx(
            1.1595e-4, rel=1e-3
        )  # the canon demo band ((68.34 - 1000*COP)/h_vap, the exact hand pin
    expected = (
        _hand_heat_w(
            _hand_area_m2(REF_CAP_KG, rho), 20.3, REF_FLUX_W_M2
        )
        - 1000.0 * cop
    ) / cryo.LH2_HVAP_J_KG
    assert boil == pytest.approx(expected, rel=1e-3)


# ---------------- (f) empty slots, half tanks, the LOX/LH2 pair -------------


def test_f_empty_slot_never_boils(real_env) -> None:
    """(f) RED (14.12 (f); canon 14.2): a cryo stage whose stock is 0.0
    (cap > 0) does not boil -- the scan debits nothing, no CRYO_DRIFT is
    emitted for it -- while the slot stays listed (the skip rule is about
    empty CAPS, not empty stocks)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "F-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    ship.stage_structs[0].propellant_kg = 0.0  # the empty cryo tank
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    cryo = _cryo()
    slots = cryo.ship_cryo_slots(ship)
    assert len(slots) == 1  # the cap-carrying slot stays listed
    assert slots[0][3] == 0.0  # ...with its honest empty stock
    sim.step(4 * DECIDE_EVERY_TICKS)
    assert ship.cryo_tick == sim.tick  # RED pre-core: AttributeError
    assert ship.boiled_kg == 0.0, "an empty tank does not boil"
    assert ship.stage_structs[0].propellant_kg == 0.0
    assert not _of(sim.drain_events(), "CRYO_DRIFT")


def test_f_half_tank_full_heat(real_env) -> None:
    """(f) RED (14.12 (f); canon 14.2): the tank is sized by its CAP -- a
    half-full tank takes the FULL heat ingress (the passive rate is
    stock-independent while stock > 0) and both tanks boil the same kg."""
    sim = SimState.create(SEED)
    full = _designed(
        sim, "F-2", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    half = _designed(
        sim, "F-3", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    half.stage_structs[0].propellant_kg = (
        half.stage_structs[0].propellant_cap_kg / 2.0
    )
    half._sync_fuel_from_stocks()
    cryo = _cryo()
    flux = sim._chain_flux(full)
    rate_full = cryo.ship_drift_state(full, flux)["rate_kg_s"]
    rate_half = cryo.ship_drift_state(half, flux)["rate_kg_s"]
    assert rate_full > 0.0, "scene guard: the station boils LH2"
    assert rate_half == pytest.approx(rate_full, rel=1e-12), (
        "the tank does not shrink as it empties"
    )
    # and the scan debits the same kilograms from both tanks
    sim.step(2 * DECIDE_EVERY_TICKS)
    assert full.boiled_kg == pytest.approx(
        half.boiled_kg, rel=1e-9
    ), "the half tank boils the full ingress"  # RED pre-core: AttributeError
    assert half.stage_structs[0].propellant_kg > 0.0  # no clamp: stock ample


def test_f_lox_lh2_pair_debits_both_slots(real_env) -> None:
    """(f) RED (14.12 (f) + canon 14.1): a chemical stage that books the
    LOX/LH2 pair debits BOTH of its own tanks -- the primary LH2 slot and
    the oxidizer LOX slot, each with its own cap, saturation point and
    latent heat; the pair's passive rate is the sum over both slots (this
    file's hand formula, slot by slot)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "F-4", ("LH2", "storable"), star=DRIFT_STAR, planet="sol-earth",
        engines=(CHEM, NTP), shares=(0.5, 0.5),
    )
    cryo = _cryo()
    slots = cryo.ship_cryo_slots(ship)
    assert len(slots) == 2, "the pair carries two live cryo slots"
    (j_f, k_f, cap_f, stock_f, t_f, h_f), (j_o, k_o, cap_o, stock_o, t_o, h_o
                                          ) = slots
    assert (j_f, k_f) == (0, "LH2")
    assert (j_o, k_o) == (0, "LOX")
    assert (t_f, h_f) == (20.3, 445_400.0)
    assert (t_o, h_o) == (90.2, 213_000.0)
    assert cap_f == pytest.approx(
        ship.stage_structs[0].propellant_cap_kg, rel=1e-12
    )
    assert cap_o == pytest.approx(
        ship.stage_structs[0].propellant_cap_2_kg, rel=1e-12
    )
    state = cryo.ship_drift_state(ship, REF_FLUX_W_M2)
    assert state["slots"] == 2
    assert state["lh2_kg"] == pytest.approx(stock_f, rel=1e-9)
    assert state["lox_kg"] == pytest.approx(stock_o, rel=1e-9)
    rho = {"LH2": REAGENTS["LH2"].density_kg_m3,
           "LOX": REAGENTS["LOX"].density_kg_m3}
    hvap = {"LH2": h_f, "LOX": h_o}
    tsat = {"LH2": t_f, "LOX": t_o}
    # the hand composition over the module's own slot listing, at the
    # degenerate chord whose mean flux is exactly the endpoint 1361 W/m2
    hand = _hand_route_drift_kg_s(
        ship, 1.0, 1.0, 0.5, 1.0, 1.0, rho, tsat, hvap
    )
    # the per-slot hand rate at the SAME flux the state read
    per_slot = sum(
        _hand_heat_w(
            _hand_area_m2(cap, rho[kind]), tsat[kind], REF_FLUX_W_M2
        ) / hvap[kind]
        for _j, kind, cap, stock, _t, _h in slots
        if stock > 0.0
    )
    assert state["rate_kg_s"] == pytest.approx(per_slot, rel=1e-3)
    assert state["rate_kg_s"] == pytest.approx(
        hand, rel=1e-3
    ), "the pair boils by BOTH of its own slots"


# ---------------- (g) the closed-form chord flux ----------------------------


def test_g_chord_flux_closed_form() -> None:
    """(g) RED (14.12 (g); canon 14.7/14.8): the chord mean flux is the
    closed piecewise integral this file integrates by hand -- the
    symmetric deep cruise is tiny compared with 1 AU, the degenerate
    short chord collapses to the max ENDPOINT flux, the luminosity switch
    clamps inside the floors, the mean is monotone in the departure
    luminosity, and the floors keep every value finite near zero
    distance."""
    cryo = _cryo()
    ly_au = cryo.LY_AU
    # the symmetric interstellar chord: 4.37 ly between 1-AU endpoints
    d_au = 4.37 * ly_au
    symmetric = cryo.route_mean_flux_w_m2(1.0, 1.0, d_au, 1.0, 1.0)
    assert symmetric == pytest.approx(
        _hand_mean_flux_w_m2(1.0, 1.0, d_au, 1.0, 1.0), rel=1e-9
    )
    assert 0.0 < symmetric < 1.0, "the deep cruise is far colder than 1 AU"
    # the degenerate chord (d smaller than both orbit radii): the floors
    # leave only the endpoints -- the max endpoint flux stands
    assert cryo.route_mean_flux_w_m2(1.0, 1.0, 0.5, 1.0, 1.0) == (
        pytest.approx(REF_FLUX_W_M2, rel=1e-12)
    )
    assert cryo.route_mean_flux_w_m2(0.25, 4.0, 0.5, 2.0, 1.0) == (
        pytest.approx(4.0 * REF_FLUX_W_M2, rel=1e-12)
    )
    # the switch: bigger departure luminosity -> bigger mean (monotone),
    # every case equal to the hand integral
    cases = [
        (1.0, 1.0, 10.0, 1.0, 1.0),
        (4.0, 1.0, 10.0, 1.0, 1.0),
        (0.25, 1.0, 10.0, 1.0, 1.0),
        (1.0, 4.0, 10.0, 1.0, 1.0),
        (1.52, 1.0, d_au, 0.136, 0.108),
        (1.0, 1.52, d_au, 0.108, 0.136),
        (9.0, 1.0, 10.0, 1.0, 1.0),
    ]
    for l_dep, l_tgt, d, a_dep, a_tgt in cases:
        got = cryo.route_mean_flux_w_m2(l_dep, l_tgt, d, a_dep, a_tgt)
        assert got == pytest.approx(
            _hand_mean_flux_w_m2(l_dep, l_tgt, d, a_dep, a_tgt), rel=1e-9
        ), (l_dep, l_tgt, d, a_dep, a_tgt)
    assert cryo.route_mean_flux_w_m2(4.0, 1.0, 10.0, 1.0, 1.0) > (
        cryo.route_mean_flux_w_m2(1.0, 1.0, 10.0, 1.0, 1.0)
    ) > cryo.route_mean_flux_w_m2(0.25, 1.0, 10.0, 1.0, 1.0)
    # the switch clamps into [f_lo, f_hi]: an extreme luminosity ratio
    # keeps the mean finite (the tgt branch collapses to zero width)
    huge = cryo.route_mean_flux_w_m2(1e8, 1.0, 10.0, 1.0, 1.0)
    assert math.isfinite(huge)
    assert huge == pytest.approx(
        _hand_mean_flux_w_m2(1e8, 1.0, 10.0, 1.0, 1.0), rel=1e-6
    )
    # the floors keep the value finite near zero distance (never a
    # division by zero, never an overflow)
    tiny_d = cryo.route_mean_flux_w_m2(1.0, 1.0, 1e-6, 1.0, 1.0)
    assert tiny_d == pytest.approx(REF_FLUX_W_M2, rel=1e-12)
    tiny_a = cryo.route_mean_flux_w_m2(1.0, 1.0, 0.5, 1e-9, 1e-9)
    assert math.isfinite(tiny_a) and tiny_a > 0.0
    assert tiny_a == pytest.approx(
        _hand_mean_flux_w_m2(1.0, 1.0, 0.5, 1e-9, 1e-9), rel=1e-6
    )


# ---------------- (h) 3-R resume: stamp without a retroactive debit ---------


def test_h_three_r_resume_no_invented_age(real_env) -> None:
    """(h) RED (14.12 (h); canon 14.5): a simulated pre-slice pickle (the
    four books deleted from the live instance, the dataclass defaults the
    only state left) is STAMPED by the first scan without any retroactive
    debit -- no invented age, boiled_kg reads back 0.0, the stock does not
    move -- and the NEXT grid starts a NEW age at the honest grid rate."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "H-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    sim.step(2 * DECIDE_EVERY_TICKS)  # stamp + one honest debit grid
    boiled_1 = ship.boiled_kg  # RED pre-core: AttributeError
    assert boiled_1 > 0.0, "scene guard: the station boils LH2"
    stock_1 = ship.stage_structs[0].propellant_kg
    # the pre-slice pickle: the books simply do not exist on the instance
    for field in ("cryo_tick", "boiled_kg", "zbo_draw_w_s", "cryo_announced"):
        assert hasattr(ship, field), f"scene guard: the core landed {field}"
        delattr(ship, field)
    sim.step(DECIDE_EVERY_TICKS)  # the resume scan: stamp ONLY
    assert ship.cryo_tick == sim.tick, "the resume stamps the scan tick"
    assert getattr(ship, "boiled_kg", 0.0) == 0.0, (
        "no retroactive losses: the resume invents no age"
    )
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        stock_1, abs=1e-9
    ), "the stamp debits nothing"
    # the next grid debits from the FRESH stamp at the grid rate -- the
    # SCAN'S own book (the post-ZBO rate at the station's surplus; the
    # first draft read the passive rate and pinned the station's power
    # hardware as if it did not exist)
    sim.step(DECIDE_EVERY_TICKS)
    _flux_h = sim._chain_flux(ship)
    # N45 re-pin (canon 16.4): the window's rate prices at the LIVE bus
    # node -- the same book the scan debits with.
    _boil_h, _draw_h = _cryo().drift_rate_after_zbo(
        ship, _flux_h, chain_power_w(ship, _flux_h),
        bus_k=_bus_node_k(ship, _flux_h),
    )
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    assert getattr(ship, "boiled_kg", 0.0) == pytest.approx(
        _boil_h * dt, rel=1e-9
    ), "the new age accrues from the stamp, not from the birth tick"


# ---------------- (i) the menu row and the atomic booking --------------------


def test_i_intra_menu_row_and_atomic_booking(real_env) -> None:
    """(i) RED (14.12 (i); canon 14.8): the intra-system menu row carries
    transit_drift_kg as a SEPARATE key (the burn requirement unchanged),
    affordable prices fuel + drift, and travel_to_planet debits ticket +
    leak + drift ATOMICALLY at departure -- the cryo tank pays the drift,
    the storable tank pays only its flow share, and the TRANSIT legs are
    never scanned (boiled_kg does not grow in flight)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "I-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    cryo = _cryo()
    assert ship.tank_leak_frac == 0.0, "scene guard: a sealed stack"
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship)
        if p["planet_id"] == DRIFT_BOOK_TARGET
    )
    dep = sim._ship_planet(ship)
    tgt = sim.planet(DRIFT_BOOK_TARGET)
    lum = sim.stars[dep.star_id].luminosity_solar
    drift_exp, _draw_exp = _intra_drift_quote(
        cryo, ship, parts["total_s"], lum, dep, tgt
    )
    assert drift_exp > 0.0, (
        "scene guard: the far leg boils -- the farm-dead transit is the drift"
    )
    # N51 (V-19): the booking prices from the REAL ignition stack (the
    # whole tank rides) -- the same basis the menu row and the departure
    # debit read (canon 23.1: price == debit == execution).
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None, "scene guard: the row books"
    land = _menu_landing_ticket(sim, ship, tgt)
    assert land is not None
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == DRIFT_BOOK_TARGET)
    # the row keeps the BURN requirement as its fuel price, verbatim
    assert row["fuel_kg"] == round(
        (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac), 1
    )
    # the drift is its own published line, the same quote the gate books
    assert row["transit_drift_kg"] == pytest.approx(drift_exp, rel=1e-3)
    # the full tank covers fuel + drift -> the row stays affordable
    assert ship.fuel_kg >= row["fuel_kg"] + row["transit_drift_kg"]
    assert row["affordable"] is True
    # a pool that covers the fuel ALONE (past the reserve) but not the
    # drift flips the verdict -- the drift is inside the gate.
    # N45 re-pin (the dated cold-bus differential): the old hand-tuned
    # "-50 t" margin was calibrated on the 280 K drift -- the cold node
    # moved the knife edge below the stage-0 dep share (the row vanished:
    # a pool that cannot book has no honest quote). The margin is now
    # DERIVED from the booking's own per-stage shares (robust to any
    # future drift repricing): every stage keeps its dep share + 5 t.
    _shares_i = ship.cluster_flow_shares(booking[0], theta)
    short = 540_000.0 + _shares_i[0] * booking[1] + 5_000.0
    assert short < row["fuel_kg"] + row["transit_drift_kg"], (
        "scene guard: the drift, not the shares, breaks the pool"
    )
    _set_pool(ship, short, 540_000.0)
    row2 = next(
        r for r in sim.reachable_targets(ship)
        if r["planet_id"] == DRIFT_BOOK_TARGET
    )
    # N53 (V-19, canon 23.3 p.8 -- dated re-pin): the menu LOSES its
    # independence from the riding tank -- the burn price is the FLY book
    # from the CURRENT pool (the lean tank is CHEAPER: the lean-
    # underpayment class of canon 23.2; the old byte-equality fence
    # 'the burn price does not depend on the tank level here' was the
    # legacy v3 convention, superseded by the owner-approved fix).  The
    # row still composes THE booking verbatim -- on the reduced basis.
    _ign_short = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    _booking_short = ship.book_cluster_burn(
        _ign_short, parts["dv_ms"], theta
    )
    assert _booking_short is not None, "scene guard: the short pool books"
    assert row2["fuel_kg"] == round(
        (_booking_short[1] + land[1]) * (1.0 + ship.tank_leak_frac), 1
    ), "the burn price is the fly book from the riding tank"
    # the drift line is cap-based (an empty tank does not boil, a half
    # tank takes the FULL ingress) and the intra window is the Hohmann
    # calendar -- both pool-independent, the row keeps the same quote.
    assert row2["transit_drift_kg"] == row["transit_drift_kg"]
    assert row2["affordable"] is False, (
        "affordable requires stock >= fuel + drift"
    )

    # --- the booking: one atomic debit of ticket + leak + drift ----------
    sim2 = SimState.create(SEED)
    ship2 = _designed(
        sim2, "I-2", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    pre = [st.propellant_kg for st in ship2.stage_structs]
    # N51 (V-19): the REAL ignition stack -- the same basis travel_to_planet
    # books and debits (the mirror below composes THIS booking's price).
    booking2 = ship2.book_cluster_burn(
        ship2.dry_kg + ship2.hold_kg + ship2.fuel_kg, parts["dv_ms"], theta
    )
    assert booking2 is not None and booking2[0] == (0, 1)
    leak_dep = sim2._leak_kg(ship2, booking2[1])
    drift2, _draw2 = _intra_drift_quote(
        cryo, ship2, parts["total_s"], lum, dep, tgt
    )
    assert drift2 == pytest.approx(drift_exp, rel=1e-12), (
        "scene guard: the twin ships share the quote"
    )
    sim2.drain_events()
    assert sim2.travel_to_planet(ship2.id, DRIFT_BOOK_TARGET) is True
    assert ship2.state == "TRANSIT"
    shares = ship2.cluster_flow_shares(booking2[0], theta)
    after = [st.propellant_kg for st in ship2.stage_structs]
    for j in (0, 1):
        expected = pre[j] - shares[j] * booking2[1] - leak_dep * shares[j]
        if j == 0:
            expected -= drift2  # the drift debits the cryo tank only
        assert after[j] == pytest.approx(expected, abs=1e-6), (
            f"stage {j}: the atomic departure debit"
        )
    assert after[0] > 0.0, "scene guard: no clamping -- the drift fits"
    # the departure's atomic debit IS the first boil -- the ONE
    # CRYO_DRIFT of canon 14.5 fires at the booking (the once-guard
    # latched at the debit itself, not at some later scan)
    _dep_events = _of(sim2.drain_events(), "CRYO_DRIFT")
    assert len(_dep_events) == 1
    assert _dep_events[0]["boiled_kg"] == pytest.approx(
        ship2.boiled_kg, rel=1e-6
    )
    # the TRANSIT legs are never scanned: the counter does not grow in
    # flight (the atomic debit at departure IS the transit book), and the
    # once-guard keeps the flight SILENT (no second event)
    boiled_mid = ship2.boiled_kg
    sim2.step(2 * DECIDE_EVERY_TICKS)
    assert ship2.state == "TRANSIT"
    assert ship2.boiled_kg == boiled_mid
    assert not _of(sim2.drain_events(), "CRYO_DRIFT")


def test_i_interstellar_refusal_and_zbo_twin() -> None:
    """(i) RED (14.12 (i); canon 14.8): the interstellar leg reads the same
    quote with the STAR chord (d in light-years * LY_AU).  An LH2 stack
    whose pool covers the ticket ALONE still cannot book the row -- the
    drift is the honest refusal (the wallet cannot disagree) -- while a
    reactor twin intercepts the whole mid-cruise boil by REACTOR power
    only (the farm is dead out there) and books with drift exactly 0.0."""
    sim = SimState.create(SEED_MENU)
    # N53 (V-19 scene tune, dated): the tank split follows the FLOW shares
    # (0.5/0.5 on the equal-thrust pair).  The old asymmetric 0.85/0.15
    # tanks fed HALF the fly price from a 15% tank -- the deficit rule
    # dropped the small stage, and the survivor's own tank could not
    # cover the whole 3.36 Mt ticket from the REAL 4.0 Mt stack: the
    # honest V-19 refusal of a fuel-layout the thrust cannot back.  The
    # symmetric split books the pair (fire=(0,1)); the drift lesson this
    # pin teaches is unchanged (5.77 Gt dwarfs any tank).
    ship = _designed(
        sim, "I-3", ("LH2", "storable"), star=INTER_STAR,
        planet=INTER_PLANET, engines=(PULSE, PULSE), fuel_frac=8.0,
        shares=(0.5, 0.5),
    )
    cryo = _cryo()
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == INTER_TARGET
    )
    dep = sim._ship_planet(ship)
    tgt = sim.planet(INTER_TARGET)
    l_dep = sim.stars[dep.star_id].luminosity_solar
    l_tgt = sim.stars[tgt.star_id].luminosity_solar
    # canon 14.7: the CHORD between the two stars (ra/dec/distance
    # spheres) -- the target's distance-from-home is the chord ONLY when
    # the departure IS Sol; this scene departs alpha-cen, where that
    # shortcut reads stars["sol"].distance_ly == 0 and the mean flux
    # degenerates to the max-luminosity endpoint (the matrix's honest
    # reconciliation of its own first draft)
    d_au = math.dist(
        sim.stars[dep.star_id].position_ly,
        sim.stars[tgt.star_id].position_ly,
    ) * cryo.LY_AU
    # N51 (V-19): the REAL ignition stack -- the basis the menu row and
    # the gate read (canon 23.1: the whole tank rides the boost).
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None, "scene guard: the pulse stack books the row"
    land = _menu_landing_ticket(sim, ship, tgt)
    assert land is not None
    # the fuel-alone check the gate ran BEFORE the drift existed: green in
    # both states (the pool covers the ticket alone)
    assert ship.fuel_kg + 1e-9 >= (
        booking[1]
        + sim._leak_kg(ship, booking[1])
        + land[1]
        + sim._leak_kg(ship, land[1])
    )
    # the transit calendar of this very row (the menu's own expression)
    # N51 (V-19, canon 23.1 F5): the calendar acceleration reads the REAL
    # ignition stack -- F_eff / (dry + hold + T), the menu's own basis
    # (the old dry + fuel_dep form under-counted the riding tank).
    v = hop_cruise_ms(dep.star_id, tgt.star_id, ship.engine_name)
    accel = ship.burn_eff_thrust_n(None, theta) / (
        ship.dry_kg + ship.hold_kg + ship.fuel_kg
    )
    dist_m = math.dist(
        sim.planet_pos_au(dep), sim.planet_pos_au(tgt)
    ) * AU_M
    transit_s = hop_duration_s(dist_m, v, accel)
    drift_exp, _draw_exp = cryo.transit_drift_kg(
        ship, transit_s, l_dep, l_tgt, d_au, dep.a_au, tgt.a_au,
        _reactor_supply_w(ship),
        # N45 re-pin (canon 16.4): the live transit node at the same chord
        bus_k=_bus_node_k(
            ship,
            cryo.route_mean_flux_w_m2(l_dep, l_tgt, d_au, dep.a_au, tgt.a_au),
        ),
    )
    assert drift_exp > ship.fuel_kg, (
        "scene guard: the unpowered mid-cruise boil dwarfs any tank -- "
        "the honest physics this slice exists to teach"
    )
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == INTER_TARGET)
    assert row["transit_drift_kg"] == pytest.approx(drift_exp, rel=1e-3)
    assert row["transit_drift_kg"] > 0.0
    assert row["affordable"] is False, (
        "the drift is inside the verdict: the row its fuel alone covered "
        "is not bookable any more"
    )
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, INTER_TARGET) is False
    assert ship.last_result == "not_enough_fuel"
    assert [st.propellant_kg for st in ship.stage_structs] == pre, (
        "a refused booking debits nothing"
    )
    # the reactor twin: 5 x 100 kWe of fission covers the whole W_zbo of
    # the deep cruise -> drift exactly 0.0 and the SAME row books
    sim2 = SimState.create(SEED_MENU)
    # N53 (V-19 scene tune): the same symmetric split as the unpowered
    # twin (the 0.85/0.15 layout cannot back the pair's fly price).
    zbo = _designed(
        sim2, "I-4", ("LH2", "storable"), star=INTER_STAR,
        planet=INTER_PLANET, engines=(PULSE, PULSE), fuel_frac=8.0,
        shares=(0.5, 0.5), reactor_blocks=5,
    )
    assert _reactor_supply_w(zbo) >= 5.0 * 100_000.0 * 0.99
    booking_z = zbo.book_cluster_burn(
        zbo.dry_kg + zbo.hold_kg + zbo.fuel_kg, parts["dv_ms"], theta
    )
    assert booking_z is not None
    # N51 (V-19, F5): the twin's calendar on the REAL stack too.
    accel_z = zbo.burn_eff_thrust_n(None, theta) / (
        zbo.dry_kg + zbo.hold_kg + zbo.fuel_kg
    )
    transit_z = hop_duration_s(dist_m, v, accel_z)
    drift_z, draw_z = cryo.transit_drift_kg(
        zbo, transit_z, l_dep, l_tgt, d_au, dep.a_au, tgt.a_au,
        _reactor_supply_w(zbo),
    )
    assert drift_z == 0.0, "the reactor kills the mid-cruise boil"
    mean_f = cryo.route_mean_flux_w_m2(
        l_dep, l_tgt, d_au, dep.a_au, tgt.a_au
    )
    assert draw_z == pytest.approx(
        cryo.ship_drift_state(zbo, mean_f)["zbo_w"] * transit_z, rel=1e-9
    ), "the transit ZBO draw is the demand over the transit"
    menu2 = sim2.reachable_targets(zbo)
    row_z = next(r for r in menu2 if r["planet_id"] == INTER_TARGET)
    # N46-II re-pin (dated differential, canon 18.6): the reactor twin's
    # CONSTANT-supply zero was the pre-cascade truth -- the cascade kills
    # it honestly: 5 fresh blocks die at year 15 of the multi-millennium
    # interstellar cruise, the ZBO dies with them and the dead bus rides
    # its own natural temperature for the remaining millennia. The row
    # carries the cascade price (one death time -- the five blocks die
    # together; the alive segment [0, thr) intercepts cleanly, the dead
    # tail boils at the node's t_natural), the additive deaths key shows
    # all five, and the row its fuel once covered is not bookable any
    # more -- the SAME honest lesson the unpowered twin above teaches,
    # now on the reactor side of the ledger. The row's own window is the
    # MENU's basis (the accel over dry+fuel, not the booking's dry+hold+
    # fuel) -- the two-segment hand arithmetic is pinned exactly by the
    # N46-II matrices (test_transit_cascade.py (c), test_a's natural
    # scene); here the row reconciles against the kernel's own ONE quote.
    from vnp_sim.universe.propulsion import (
        REACTOR_FAIL_FRACTION as _REACTOR_FAIL,
    )
    from vnp_sim.universe.propulsion import (
        REACTOR_RATED_S as _REACTOR_RATED_S,
    )

    _thr_n46 = _REACTOR_FAIL * _REACTOR_RATED_S
    assert transit_z > _thr_n46, "scene guard: the cruise outruns the blocks"
    _parts_z_n46 = next(
        p for p in sim2._hop_candidates(zbo) if p["planet_id"] == INTER_TARGET
    )
    _theta_z_n46 = sim2._burn_throttle(zbo, None)
    _booking_z_n46 = zbo.book_cluster_burn(
        zbo.dry_kg + zbo.hold_kg + zbo.fuel_kg, _parts_z_n46["dv_ms"],
        _theta_z_n46
    )
    _q_n46 = sim2._hop_transit_drift(
        zbo, _parts_z_n46, tgt, _booking_z_n46[1], _theta_z_n46
    )
    assert _q_n46[4][0] == 5, "the kernel's own cascade: all five die"
    assert row_z["transit_drift_kg"] == pytest.approx(
        round(_q_n46[1], 1), abs=0.05 + 1e-6
    ), "the row carries the kernel's ONE cascade quote (V-18)"
    assert row_z["transit_drift_kg"] > 0.0
    assert row_z.get("block_deaths_n") == 5, (
        "the additive deaths key: all five blocks die in the window"
    )
    assert row_z["affordable"] is False, (
        "the drift is inside the verdict: the reactor row its fuel once "
        "covered is not bookable under the cascade (the honest physics "
        "this slice exists to teach)"
    )
    pre_z = [st.propellant_kg for st in zbo.stage_structs]
    sim2.drain_events()
    assert sim2.travel_to_planet(zbo.id, INTER_TARGET) is False
    assert zbo.last_result == "not_enough_fuel"
    assert [st.propellant_kg for st in zbo.stage_structs] == pre_z, (
        "a refused booking debits nothing"
    )
    assert list(zbo.reactor_s) == [0.0] * 5, (
        "a refused booking ages NOTHING (the cruise is a booking book; "
        "the blocks never departed)"
    )
    assert not _of(sim2.drain_events(), "REACTOR_BLOCK_FAILED"), (
        "no crossing announces from a refusal"
    )


# ---------------- (j) the strand predicate prices the drift -----------------


def test_j_strand_predicate_prices_the_drift(real_env) -> None:
    """(j) RED (14.12 (j); canon 14.8): the anti-strand predicate projects
    hop candidates WITH the drift -- a pool that covers the ticket ALONE
    (pre-core: a legal hop) no longer books once the drift joins the
    price: can_hop turns False, the verdict strands, the booking refuses
    not_enough_fuel (the wallet cannot disagree), and the stranded
    episode's published note explains itself with the drift line."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "J-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    cryo = _cryo()
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship)
        if p["planet_id"] == DRIFT_BOOK_TARGET
    )
    dep = sim._ship_planet(ship)
    tgt = sim.planet(DRIFT_BOOK_TARGET)
    lum = sim.stars[dep.star_id].luminosity_solar
    # N51 (V-19): the FULL-tank booking -- the pool placement and the bus
    # floor derive from the fly book of the state the scene starts from
    # (the verdict below re-prices from the PLACED pool: the lean tank is
    # cheaper, canon 23.2).
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    land = _menu_landing_ticket(sim, ship, tgt)
    assert booking is not None and land is not None
    ticket = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac)
    drift_exp, _draw = _intra_drift_quote(
        cryo, ship, parts["total_s"], lum, dep, tgt
    )
    # the knife edge: the pool covers the ticket ALONE (+ a hair), every
    # tank still covers its own flow share (no deficit re-price). The bus
    # floor is the COMPUTED flow share (the first draft guessed 0.4 --
    # this stack's equal-thrust pair splits 50/50 and the guess tripped
    # the scene's own guard; a scene bug, not a contract question).
    shares = ship.cluster_flow_shares(booking[0], theta)
    bus_j = ship.bus_stage_index
    share_bus = (
        shares[booking[0].index(bus_j)] if bus_j in booking[0] else 0.0
    )
    pool = ticket + 0.5 * drift_exp  # < ticket + drift; > ticket alone
    assert ticket + 0.5 * drift_exp < ticket + drift_exp, (
        "scene guard: the drift, not the ticket, is what the pool misses"
    )
    _set_pool(
        ship, pool, share_bus * booking[1] + land[1] + 5_000.0
    )
    for j, share in enumerate(shares):
        assert ship.stage_structs[j].propellant_kg >= share * booking[1], (
            f"scene guard: stage {j} covers its flow share"
        )
    # N51 (V-19): the verdict prices from the PLACED pool -- the fly book
    # of the CURRENT tank (the lean stack is CHEAPER than the full-tank
    # ticket above: the surviving tank rides the burn, canon 23.2's lean
    # class).  The drift is cap-based and window-based -- identical on
    # both states (measured: the same 282,378.347 kg).
    booking_r = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking_r is not None, "scene guard: the placed pool still books"
    ticket_r = (booking_r[1] + land[1]) * (1.0 + ship.tank_leak_frac)
    assert ship.fuel_kg + 1e-9 >= ticket_r, (
        "scene guard: the pool covers the REDUCED ticket alone"
    )
    verdict = sim._orbit_strand_state(ship)
    assert verdict["can_hop"] is False, (
        "the predicate prices ticket + drift: the knife-edge pool no "
        "longer books the hop it covered yesterday"
    )
    assert verdict["hop_min_kg"] == pytest.approx(
        ticket_r + drift_exp, rel=1e-6
    ), "the hop floor carries the drift verbatim on the placed basis"
    assert verdict["stranded"] is True, "with the drift there is no program"
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, DRIFT_BOOK_TARGET) is False
    assert ship.last_result == "not_enough_fuel"
    assert [st.propellant_kg for st in ship.stage_structs] == pre
    # the stranded episode publishes itself, and the note names the drift
    sim._check_fleet_mortality()
    evs = sim.drain_events()
    assert _of(evs, "SHIP_STRANDED"), "scene guard: the episode opened"
    assert ship.stranded_tick is not None
    obs = sim._bot_observation(ship)
    block = obs["ship"]["stranded"]
    assert "transit_drift_kg" in block["note"], (
        "the strand explanation mentions the drift line self-descriptively"
    )


def test_j_launch_plan_carries_the_drift() -> None:
    """(j) RED (14.12 (j); canon 14.9): the LANDED launch plan carries the
    transit_drift_kg of ITS OWN hop floor -- the drift the post-ascent
    hops would pay (this matrix resolves the canon's `launch_plan +=
    transit_drift_kg` as: the key mirrors the hop-min row's drift; the
    value is checked against the same quote the predicate reads).  The
    scene is a landable world of a dim star -- the only station class
    where the plan's drift is non-zero (the farm cannot feed the ZBO)."""
    sim = SimState.create(SEED_MENU)
    ship = _designed(
        sim, "J-2", ("LH2", "storable"), star=PLAN_STAR, planet=PLAN_PLANET,
        state="LANDED",
    )
    cryo = _cryo()
    theta = sim._burn_throttle(ship, None)
    dep = sim._ship_planet(ship)
    lum = sim.stars[dep.star_id].luminosity_solar
    # the predicate's own hop-floor walk (the kernel's pricing calls)
    best = None
    for parts in sim._hop_candidates(ship):
        tgt = sim.planet(parts["planet_id"])
        land = _menu_landing_ticket(sim, ship, tgt)
        if land is None:
            continue
        booking = ship.book_cluster_burn(
            ship.dry_kg + ship.hold_kg, parts["dv_ms"], theta
        )
        if booking is None:
            continue
        price = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac)
        drift, _draw = cryo.transit_drift_kg(
            ship, parts["total_s"],
            lum, lum if tgt.star_id == dep.star_id
            else sim.stars[tgt.star_id].luminosity_solar,
            abs(tgt.a_au - dep.a_au) if tgt.star_id == dep.star_id
            else sim.stars[tgt.star_id].distance_ly * cryo.LY_AU,
            dep.a_au, tgt.a_au, _reactor_supply_w(ship),
            # N45 re-pin (canon 16.4): the plan's floor prices at the live
            # transit node of the same chord the walk computes
            bus_k=_bus_node_k(
                ship,
                cryo.route_mean_flux_w_m2(
                    lum,
                    lum if tgt.star_id == dep.star_id
                    else sim.stars[tgt.star_id].luminosity_solar,
                    abs(tgt.a_au - dep.a_au)
                    if tgt.star_id == dep.star_id
                    else sim.stars[tgt.star_id].distance_ly * cryo.LY_AU,
                    dep.a_au, tgt.a_au,
                ),
            ),
        )
        if best is None or price < best[0]:
            best = (price, drift)
    assert best is not None and best[1] > 0.0, (
        "scene guard: the dim-star plan carries a positive drift"
    )
    obs = sim._bot_observation(ship)
    plan = obs["ship"]["launch_plan"]  # exists since night 40
    assert "transit_drift_kg" in plan  # RED pre-core: KeyError
    assert plan["transit_drift_kg"] > 0.0
    assert plan["transit_drift_kg"] == pytest.approx(best[1], rel=1e-3), (
        "the plan quotes the drift of its own hop floor"
    )


# ---------------- (k) the CRYO_DRIFT event ------------------------------------


def test_k_cryo_drift_event_once_with_the_fields(real_env) -> None:
    """(k) RED (14.12 (k); canon 14.5): the CRYO_DRIFT event fires EXACTLY
    ONCE per ship -- at the first scan with a non-zero boil -- even across
    many grids of continuing boil (the cryo_announced guard, the N40
    event-once pattern), and carries the ship's id, the accumulated boil,
    the rate, the ZBO demand and the live per-substance stocks."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "K-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    # the event is a SNAPSHOT of the FIRST debiting scan (the once-guard
    # latches at that moment; the live numbers keep flowing through the
    # observation's cryo block) -- step ONE grid at a time so the pin can
    # compare the event against the state it actually announced.
    sim.step(DECIDE_EVERY_TICKS)  # grid 1: the stamp, no debit yet
    assert not _of(sim.drain_events(), "CRYO_DRIFT")
    sim.step(DECIDE_EVERY_TICKS)  # grid 2: the first debit + the ONE event
    events = _of(sim.drain_events(), "CRYO_DRIFT")
    assert len(events) == 1, "the first debiting grid announces once"
    ev = events[0]
    assert ev["ship_id"] == ship.id
    # the event's telemetry rounds to the house's 0.1 kg band (the
    # SHIP_STRANDED/leak event style); the live counter keeps full precision
    assert ev["boiled_kg"] == round(ship.boiled_kg, 1)
    assert ship.boiled_kg > 0.0
    # N45 re-pin (canon 16.4, the dated differential of the night-45 batch):
    # the announced rate prices at the LIVE bus node -- a farm-only craft
    # in the dark reads its cold natural (~227 K), not the 280 K point
    # (the same re-pin class the N43 (i)/(j) pins took for C-№5).
    from vnp_sim.engineering import bus_thermal as _bt_k

    _flux_k = sim._chain_flux(ship)
    _cryo_state = _cryo().ship_drift_state(
        ship, _flux_k, _bt_k.bus_k_for(ship, _flux_k)
    )
    # N45 re-pin (cont.): the event PUBLISHES in the house's rounded bands
    # (rate round 3, zbo round 1, stocks round 1) -- the pin compares
    # against the ROUNDED oracle (the publish contract), never a rel
    # tolerance that the rounding band can exceed.
    assert ev["rate_kg_day"] == pytest.approx(
        round(_cryo_state["rate_kg_s"] * 86_400.0, 3), abs=1e-9
    )
    assert ev["zbo_w"] == pytest.approx(
        round(_cryo_state["zbo_w"], 1), abs=1e-9
    )
    assert ev["lh2_kg"] == pytest.approx(
        round(_cryo_state["lh2_kg"], 1), abs=1e-9
    )
    assert ev["lox_kg"] == 0.0
    assert ship.cryo_announced is True
    _announced_kg = ship.boiled_kg
    # four more boiling grids: the counter grows, the event never repeats
    sim.step(4 * DECIDE_EVERY_TICKS)
    assert ship.boiled_kg > _announced_kg
    assert not _of(sim.drain_events(), "CRYO_DRIFT"), (
        "one event per ship, across the whole boiling episode"
    )
    assert ship.cryo_announced is True


# ---------------- (l) observability mirrors -----------------------------------


def test_l_observation_cryo_block_and_stage_lines(real_env) -> None:
    """(l) RED (14.12 (l); canon 14.9): the designed cryo ship's
    observation carries the `cryo` block with EXACTLY the five published
    keys, its stage_books/blueprint rows carry the per-stage drift line
    (`drift_kg_day` -- the seam name this matrix pins for the client's
    blueprint stage row) and the uniform/storable rows carry NOTHING new.
    The client mirrors only print published data (I-8) -- the pin checks
    the PUBLISHED payload, not the rendering."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "L-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOIL_PLANET,
    )
    sim.step(2 * DECIDE_EVERY_TICKS)
    cryo = _cryo()
    # N45 re-pin (canon 16.4, the dated differential of the night-45 batch):
    # the observation's five-key block prices at the LIVE bus node (the
    # farm-only craft in the dark reads its cold natural, not 280 K).
    from vnp_sim.engineering import bus_thermal as _bt_l

    _flux_l = sim._chain_flux(ship)
    state = cryo.ship_drift_state(
        ship, _flux_l, _bt_l.bus_k_for(ship, _flux_l)
    )
    obs = sim._bot_observation(ship)
    block = obs["ship"]["cryo"]  # RED pre-core: KeyError
    assert set(block) == {
        "rate_kg_day", "zbo_w", "boiled_kg", "lh2_kg", "lox_kg",
    }
    assert block["rate_kg_day"] == pytest.approx(
        round(state["rate_kg_s"] * 86_400.0, 3), abs=1e-9
    )
    assert block["zbo_w"] == pytest.approx(
        round(state["zbo_w"], 1), abs=1e-9
    )
    # the counter rounds to the house's 0.1 kg telemetry band (leaked_kg
    # style); the live books keep the full precision
    assert block["boiled_kg"] == round(ship.boiled_kg, 1)
    assert block["lh2_kg"] == pytest.approx(
        round(state["lh2_kg"], 1), abs=1e-9
    )
    assert block["lox_kg"] == 0.0
    # the per-stage drift line: the cryo stage publishes its own rate, the
    # storable stage and every uniform row publish nothing
    books = obs["ship"]["stage_books"]
    assert "drift_kg_day" in books[0]
    assert books[0]["drift_kg_day"] == pytest.approx(
        state["rate_kg_s"] * 86_400.0, rel=5e-2
    ), "the stage row carries the tank's own boil rate (rounding-tolerant)"
    assert "drift_kg_day" not in books[1]
    bp = ship.blueprint_view(sim)
    assert "drift_kg_day" in bp["stages"][0]
    assert bp["stages"][0]["drift_kg_day"] == pytest.approx(
        state["rate_kg_s"] * 86_400.0, rel=5e-2
    )
    assert all(
        "drift_kg_day" not in s for s in bp["stages"][1:]
    )
    # the uniform twin: no block, no stage lines, anywhere
    uni = _uniform(sim, "L-2", "sol", "sol-earth")
    obs_u = sim._bot_observation(uni)
    assert "cryo" not in obs_u["ship"]  # green today; must stay green
    assert all(
        "drift_kg_day" not in s for s in uni.blueprint_view(sim)["stages"]
    )


def test_l_client_mirror_row_present() -> None:
    """(l) RED (14.12 (l); canon 14.9): the client mirror row of the ship
    card exists (the same commit as the core, per the contract).  This
    matrix does NOT test the client -- it pins that the PUBLISHED mirror
    string is present in the two client menu files the contract names (the
    string is escaped below: this file stays pure ASCII by the house
    rule)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    # "Kriodrift" in Cyrillic -- the ship-card row label of canon 14.9.
    # The card lives in main.gd (the N39 stage-row school: the blueprint
    # card + the per-stage menu; the first draft's file list pointed at
    # the sim-list/process menus -- the wrong panels, my own prompt's
    # guess, honestly reconciled).
    row_label = (
        "\u041a\u0440\u0438\u043e\u0434\u0440\u0435\u0439\u0444"
    )
    texts = []
    for name in ("main.gd", "blueprint_viewer.gd"):
        path = root / "client_godot" / name
        texts.append(path.read_text(encoding="utf-8"))
    assert any(row_label in text for text in texts), (
        "the client mirror row lands with the core's commit"
    )


# ---------------- (m) the gate: every path is legacy when OFF ---------------


def test_m_gate_off_every_path_is_legacy(
    monkeypatch: pytest.MonkeyPatch,
    real_env,
) -> None:
    """(m) RED (14.12 (m); canon 14.11): with the gate patched OFF every
    path of a DESIGNED LH2 stack is the pre-slice legacy -- the scan
    mutates nothing (not even the stamp), the menu equals the storable
    twin's verbatim, the observation carries no cryo block, and the
    booking debits ticket + leak with drift exactly 0.0."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "M-1", ("LH2", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    twin = _designed(
        sim, "M-2", ("storable", "storable"), star=DRIFT_STAR,
        planet=DRIFT_BOOK_PLANET,
    )
    monkeypatch.setattr(cryo, "CRYO", False)
    # the scan: the gate short-circuits BEFORE any state mutation
    sim.step(3 * DECIDE_EVERY_TICKS)
    assert ship.cryo_tick == -1  # RED pre-core: the module import failed
    assert ship.boiled_kg == 0.0
    assert ship.zbo_draw_w_s == 0.0
    assert not _of(sim.drain_events(), "CRYO_DRIFT")
    # the menu: the rows are the storable twin's verbatim
    rows_l = {r["planet_id"]: r for r in sim.reachable_targets(ship)}
    rows_t = {r["planet_id"]: r for r in sim.reachable_targets(twin)}
    assert rows_l.keys() == rows_t.keys()
    for pid, row in rows_l.items():
        assert row == rows_t[pid]
        assert row["transit_drift_kg"] == 0.0
    # the observation: no cryo block on the designed stack
    assert "cryo" not in sim._bot_observation(ship)["ship"]
    # the booking: the atomic debit carries NO drift
    parts = next(
        p for p in sim._hop_candidates(ship)
        if p["planet_id"] == DRIFT_BOOK_TARGET
    )
    theta = sim._burn_throttle(ship, None)
    # N51 (V-19): the REAL ignition stack -- the basis the gate books and
    # debits (the mirror below composes THIS booking's own numbers).
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, DRIFT_BOOK_TARGET) is True
    shares = ship.cluster_flow_shares(booking[0], theta)
    leak_dep = sim._leak_kg(ship, booking[1])
    after = [st.propellant_kg for st in ship.stage_structs]
    for j in (0, 1):
        expected = pre[j] - shares[j] * booking[1] - leak_dep * shares[j]
        assert after[j] == pytest.approx(
            expected, abs=1e-6
        ), f"gate off: stage {j} pays its flow share and nothing else"


def test_m_gate_env_wiring_default_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """(m) RED (14.12 (m); canon 14.11): the gate reads VON_CRYO with the
    sim's default-ON convention -- "0" is off, anything else (and the
    absent variable) is on: the honest-physics-by-default mandate of a
    scientific simulator.  The reload dance re-reads the module's own env
    expression; the final reload restores the default state for the rest
    of the battery."""
    cryo = _cryo()
    monkeypatch.setenv("VON_CRYO", "0")
    importlib.reload(cryo)
    assert cryo.CRYO is False, '"0" switches the honest physics off'
    monkeypatch.setenv("VON_CRYO", "1")
    importlib.reload(cryo)
    assert cryo.CRYO is True
    monkeypatch.delenv("VON_CRYO", raising=False)
    importlib.reload(cryo)
    assert cryo.CRYO is True, "the default gate state is ON"
