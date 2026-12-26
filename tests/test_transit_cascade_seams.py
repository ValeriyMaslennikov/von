"""N46-II-S2 (night 46, second party): the RED-side test matrix of the D-2
TRANSIT CASCADE SEAMS (canon 18) -- menu == predicate == launch_plan ==
booking on ONE designed cascade scene (V-18), the atomic aging bank at the
departure, the wallet that cannot disagree with the cascade price, the
additive observability keys, the uniform anchor fence and the VON_CRYO gate.

Contract source (authoritative, fixed BEFORE the core; the S1 arithmetic
matrix lands in parallel): docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section
18 -- the cascade quote (18.2), the transit aging bank (18.3), the SEAMS
(18.4: the one quote point _hop_transit_drift, the one writer
_debit_cryo_drift, the additive keys, the once-per-block announcement),
the anchor expectations (18.5), the numerical pins (18.6) and THE PIN LIST
18.7 N46-II-S2 (a)-(f).  The kernel core is written IN PARALLEL by the main
agent; this matrix documents the CONTRACT and must fail against the current
kernel for the EXPECTED reasons (ValueError: the 4-tuple return, TypeError:
the transit_s/dead_bus_k keywords, AttributeError: reactor_bank_transit,
KeyError: the new dict keys, AssertionError: the ledger that never ages),
never for an ImportError of this file.

The doctrine the batch pins (section 18, one honest book per seam):

  - 18.4 THE QUOTE: _hop_transit_drift returns a 5-tuple
    (debits, total_kg, bus_kg, zbo_w_s, cascade) with cascade =
    (deaths_n, zbo_alive_s); the caller passes dead_bus_k = the t_natural of
    the SAME bus_node(ship, mean_flux) that gave bus_k (one node, one
    book).  The first four elements keep their exact current values on
    every legacy scene (no blocks / no cryo slots / short cruise).
  - 18.4 THE CONSUMERS: the hop menu row, the strand predicate
    (_orbit_strand_state), the LANDED launch_plan and the atomic booking
    all read THE ONE QUOTE -- the same drift number in all four (V-18).
    ADDITIVE only when deaths_n > 0: the menu row's "block_deaths_n", the
    launch_plan's "transit_block_deaths_n" + a self-describing note phrase,
    the stranded block's same key.  Legacy scenes: not one new key.
  - 18.4 THE WRITER: _debit_cryo_drift(ship, debits, zbo_w_s, transit_s=0.0)
    -- at transit_s > 0 AND a non-empty block ledger it banks
    reactor_bank_transit(ship, transit_s) and announces the crossed blocks
    through the EXISTING _announce_module_failures point (once per block,
    the ship.reactor_announced discipline).  Default 0.0 == today exactly.
    The contract's condition names the LEDGER, not the cryo slots: a
    blocked STORABLE stack ages too (the writer pin).
  - 18.3 reactor_bank_transit banks min(transit_s, thr - s_i) per ALIVE
    block -- the EXACT death cap (a block dies in cruise and does not work
    posthumously), against reactor_bank_seconds' documented burn-class
    overshoot.
  - 18.5 THE ANCHORS: the uniform fleet (0 blocks, 0 slots) and the
    gate-off state stay byte-identical -- the events, the books, the keys.

The scenes (every number derived from the kernel's own single homes; the
seeded ledgers are built from REAL seconds s_i = k * thr with k derived
from the priced window -- no magic floats):

  - THE NATURAL CASCADE SCENE (a)/(c): the legacy eps-eri-p2 -> eps-eri-p3
    hop is WAIT-DOMINATED -- a 27.55-year launch window plus a 0.72-year
    Hohmann, total_s ~ 8.911e8 s = 28.24 years, LONGER than the 15-year
    hard-fail threshold thr = 473,040,000 s.  A FRESH 100 kWe block dies at
    year 15 of that cruise with no seeding at all -- canon 18.6's own
    ">15-year intra hop" scene, and the cheapest honest drive there is
    (one analytic booking, no stepping; the wait window boils transit-mode,
    the inherited 14.8 semantics, 18.8 leftover 2).  The (a) consumers are
    read on ONE LANDED stack (the menu, the predicate and the launch_plan
    all walk the same candidates at the same planet and tick); the
    booking runs on an ORBITING twin of the same scene.
  - THE SEEDED SHORT-WINDOW SCENES (b)/(d): where the priced window is
    SHORTER than thr, the cascade is driven the honest cheap way -- the
    ledger is seeded to k * thr with k = 1 - window/(2*thr), so the block's
    death time (thr - s_0 = window/2) falls strictly inside the ORDINARY
    window: the cascade triggers on LEDGER WEAR, not calendar length.

Honest red/green table (verified on the pre-core HEAD, command
`.venv/bin/python -m pytest tests/test_transit_cascade_seams.py -q` -- 9
tests, 3 passed, 6 failed, every failure for its expected reason):

    (a) RED   -- test_a_one_quote_four_consumers_and_the_deaths_key:
                 ValueError: not enough values to unpack (expected 5, got
                 4) -- _hop_transit_drift still returns the night-45
                 4-tuple; the scene guards before it (the only priced row,
                 the 28.24-year window > thr, the legacy quote exactly
                 0.0 -- the sealed block intercepts the whole window at
                 the constant-supply price) all run green today.
    (b) RED   -- test_b_writer_transit_s_keyword_ages_the_ledger:
                 TypeError: _debit_cryo_drift() got an unexpected keyword
                 argument 'transit_s' (the writer's new keyword; the
                 default 3-arg no-op half inside is green today and must
                 stay green -- the existing callers never age).
    (b) RED   -- test_b_booking_banks_the_exact_death_cap: AssertionError
                 -- the ledger stays [0.0, 0.0] after the 28.24-year
                 booking (no transit aging at the departure today); the
                 booking itself flies (green guard), the SHIP_DEPARTED
                 receipt is green, and the post-core pins behind it (the
                 [thr, thr] exact cap, the once-per-block events, the
                 reactor_bank_transit pure twin) wait on the same core.
    (b) RED   -- test_b_repeated_booking_is_silent_for_the_dead:
                 AssertionError -- the seeded block's ledger stays at its
                 seeded wear after the booking (the exact-capping pin
                 min(window, thr - s_0)); the white-box arrival + the
                 second booking fly green today (SHIP_DEPARTED twice), so
                 the post-core idempotency pins (the dead block banks
                 nothing, announces nothing new) sit right behind it.
    (c) RED   -- test_c_wallet_cannot_disagree_with_the_cascade:
                 AssertionError -- the knife-edge pool (exactly the legacy
                 price: fuel + leak + landing + the legacy drift 0.0,
                 plus a 1 kg hair) still BOOKS today (travel returns
                 True); post-core the cascade quote makes the same pool
                 refuse not_enough_fuel BEFORE any book moves, and the
                 topped-up twin (the cascade price) books -- the
                 both-directions wallet fence.
    (d) RED   -- test_d_menu_and_plan_carry_the_deaths_keys: KeyError:
                 'block_deaths_n' -- the seeded 2-block stack's menu rows
                 carry no deaths key today; the uniform half inside (the
                 plain craft's rows and plan publish NOTHING) is green
                 today and must stay green.
    (d) RED   -- test_d_stranded_block_carries_the_deaths_key: KeyError:
                 'transit_block_deaths_n' -- the stranded episode opens
                 green today (the (j) knife-edge route: the pool misses
                 the min-hop price, the gas giant denies the landing),
                 but the stranded block has no deaths key; the storable
                 twin's and the fresh-blocks' absence halves inside are
                 green today and must stay green.
    (e) GREEN -- test_e_uniform_anchor_cleanliness: the uniform craft's
                 ordinary intra hop (alpha-cen-p1 -> alpha-cen-p2, a
                 129-day window) books with the exact pre-slice
                 arithmetic (the fuel drop == the booking's own price +
                 the quote's exact 0.0 drift, read through SHAPE-AGNOSTIC
                 indexing so the 4->5 tuple extension cannot flip the
                 fence), zero REACTOR_BLOCK_FAILED, and the ledger never
                 appears (blocks == 0).  Green TODAY; must STAY green.
    (f) GREEN -- test_f_gate_off_whole_branch_is_inert: at VON_CRYO=0
                 the designed cascade scene is the storable twin
                 verbatim (row for row), the booking flies, the ledger
                 never ages, no block event fires, no key appears.
                 Green TODAY; must STAY green (the 14.11 gate-off
                 semantics).

Contract ambiguities and the honest readings this matrix pins (the
minimal reconciliations, listed for the core's author):

  1. THE WRITER'S CONDITION (18.4: "transit_s > 0 and a non-empty
     ledger"): the aging does NOT name the cryo slots -- a blocked
     STORABLE stack ages at the booking and its crossed block announces,
     even though its quote is the slotless early exit (no drift, no
     deaths keys anywhere).  The current `_debit_cryo_drift` early return
     (`if not debits and zbo_w_s <= 0.0: return`) sits BEFORE any aging
     could run -- the core must restructure it (or hoist the aging) so the
     contract's own condition holds.  The (b) writer pin enforces it.
  2. THE GATE VS THE AGING: the task's (f) demands the ledger untouched
     at VON_CRYO=0 -- so the booking passes its window to the writer ONLY
     through the gated drift branch (or the writer checks the gate); the
     (f) pin forbids a gate-blind transit_s plumbing that would age a
     blocked ship at cryo-off.
  3. THE PLAN'S KEY GATE: the launch_plan/stranded keys ride the existing
     `if hop_drift > 0.0` additive branch today; the contract gates them
     on deaths_n > 0.  My plan/strand scenes' min rows carry BOTH
     (deaths > 0 and drift > 0), so the plan-side condition is not
     discriminable there; the MENU pin (the p4 row: block_deaths_n == 1
     with transit_drift_kg == 0.0 -- the surviving block keeps the ZBO
     alive, the dying one still counts) discriminates deaths-vs-drift for
     the menu, and the core should mirror that condition into the plan.
  4. THE MENU PRICES UNAFFORDABLE ROWS: the p4 row (land_ok False) still
     carries transit_drift_kg -- and post-core block_deaths_n -- because
     the menu quotes the drift for every bookable row before the landing
     ticket; the deaths key is pinned on that row too.
  5. THE REPEATED BOOKING CHANNEL: a second booking on the same ship needs
     the arrival, and stepping the ~852k-tick transit would dwarf the
     runtime budget -- the scene mirrors `_arrive`'s own field writes
     (state/star/planet/planet_a_au/target_planet_id/wait_ticks/hops),
     the same white-box channel the reference matrices use for sim.tick
     and ship.state.
  6. THE WAIT-DOMINATED WINDOW: the (a) window includes a 27.55-year
     LAUNCH WAIT; 18.8 leftover 2 keeps the wait boiling transit-mode
     (the inherited atomic semantics) -- the cascade prices the WHOLE
     window, wait included, and the fresh block's death lands inside the
     wait segment.

Oracle discipline: every number is the kernel's own pure function
(book_cluster_burn, _hop_transit_drift, _orbit_strand_state,
transit_debits_at_flux, drift_debits_after_zbo, bus_node/bus_k_for,
intra_mean_flux_w_m2, reachable_targets, surface_burn_ticket) called
argument-for-argument the way the menu/predicate/booking call them, or a
two-segment hand form written straight from canon 18.2 with the kernel's
own node and rate functions (the dead-bus wiring pin).  No wall clock, no
RNG beyond the seeded universes the fixtures build, no stepping anywhere
(the whole matrix is analytic-scene arithmetic); the seeded ledgers are
constructed from REAL seconds (s_i = k * thr, k derived from the priced
window).  Every scene runs on the conftest's legacy battery universe
except the measured-universe scenes (real_env), which follow the
test_cryo_route_hours / test_cryo_drift precedent worlds.
"""

from __future__ import annotations

import pytest

import vnp_sim.engineering.cryo as _cryo_mod
from vnp_sim.engineering import bus_thermal
from vnp_sim.engineering.fleet_design import local_flux_w_m2
from vnp_sim.universe.genome import REACTOR_BLOCK_KW, Genome
from vnp_sim.universe.propulsion import (
    REACTOR_FAIL_FRACTION,
    REACTOR_RATED_S,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    SimState,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)
from vnp_sim.universe.sim import (
    reactor_supply_w as _reactor_supply_w,
)

# NOTE (RED discipline): the new names this batch pins -- the 5-tuple
# return, the transit_s/dead_bus_k keywords, reactor_bank_transit, the
# block_deaths_n/transit_block_deaths_n keys -- are touched ONLY inside
# the tests (tuple unpacks, keyword calls, lazy module attribute reads and
# plain dict subscripts), so the file collects cleanly against the
# pre-core kernel and every pin fails for its own expected reason.

SEED = 42  # the battery-default legacy universe (the conftest default)
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
# The one physics home of the hard-fail threshold (canon 18.1): thr =
# REACTOR_FAIL_FRACTION * REACTOR_RATED_S = 1.5 * 315,360,000 = 473,040,000 s.
_THR = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
# The legacy-universe cascade scenes: eps-eri's p2 -> p3 pair is the only
# hop this stack class prices from p2, and its calendar (wait + Hohmann)
# runs 28.24 years -- past the 15-year threshold.
EPS = "eps-eri"
EPS_P2 = "eps-eri-p2"
EPS_P3 = "eps-eri-p3"
EPS_P4 = "eps-eri-p4"
# The measured-universe scenes (real_env): the sol system of the
# test_cryo_route_hours / test_cryo_drift precedent worlds.
SOL = "sol"
EARTH = "sol-earth"
MARS = "sol-mars"
CERES = "sol-ceres"
SATURN = "sol-saturn"  # the gas giant: can_land is structurally False
# The uniform anchor world (the ordinary short hop a plain craft books).
ACEN = "alpha-cen"
ACEN_P1 = "alpha-cen-p1"
ACEN_P2 = "alpha-cen-p2"


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_first_departure.py contract: these sims see the REAL
    measured universe (the conftest default is the legacy generation; the
    measured system carries sol-earth at exactly 1 AU, sol-mars, sol-ceres
    and the gas giants)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEXT", raising=False)


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


# ---------------- scene helpers (the honest channels only) ------------------


def _uniform(sim: SimState, ship_id: str, star: str, planet: str,
             state: str = "ORBITING"):
    """A UNIFORM craft (no stage_families): the plain spawn -- the legacy
    NTP cluster, the witness/anchor class.  Full tank."""
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    assert not ship.stage_families, "scene guard: the uniform spawn"
    ship.state = state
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
    blocks: int = 0,
    state: str = "ORBITING",
    fuel_frac: float = 3.0,
    shares: tuple[float, ...] = (0.6, 0.4),
):
    """A DESIGNED stack through the genome DESIGN channel (the
    test_cryo_route_hours._designed idiom): an LH2 cruise stage over a
    storable bus stage, every tank filled to its own cap, per-stage stocks
    synced into the pool, optionally with booked fission blocks (the
    ship-level ledger the cascade reads and the aging banks).

    N53 (V-19, dated): fuel_frac/shares are scene parameters now -- the
    fly book's per-tank needs (the bus must carry its flow share + the
    landing reserve; the LH2 tank its share + the cascade drift) differ
    per scene, and the legacy one-size (0.6/0.4 at frac 3.0) fits only the
    scenes whose tickets are small."""
    n = len(kinds)
    genome = Genome(
        engine_name=NTP,
        stages=n,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.0,
        engines=2,
        stage_engines=(NTP,) * n,
        stage_fuel_frac=shares,
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=blocks,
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
    `bus_floor` (the test_cryo_drift `_set_pool` idiom: white-box state the
    test owns, the same struct fields the builder writes)."""
    ship._seed_stage_stocks_once()
    structs = ship.stage_structs
    bus = ship.bus_stage_index
    assert structs[bus].propellant_cap_kg >= bus_floor, "scene guard: fits"
    structs[bus].propellant_kg = float(bus_floor)
    rest = float(pool_kg) - float(bus_floor)
    for j in range(len(structs)):
        if j == bus:
            continue
        take = min(max(0.0, rest), structs[j].propellant_cap_kg)
        structs[j].propellant_kg = take
        rest -= take
    ship._sync_fuel_from_stocks()


def _menu_landing_ticket(sim: SimState, ship, tgt):
    """The menu's own landing-reserve mirror at the target (sim.py
    reachable_targets, argument-for-argument): the bus stage's params at
    the throttle the craft will face at the TARGET's flux."""
    m_star = sim.stars.get(tgt.star_id)
    m_theta = sim._burn_throttle_at(
        ship,
        ship.bus_stage_index,
        local_flux_w_m2(
            m_star.luminosity_solar if m_star else 1.0, tgt.a_au
        ),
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


def _min_hop(sim: SimState, ship):
    """The predicate's own hop-floor walk (fleet._orbit_strand_state's can_hop
    pricing, argument-for-argument): the min-price candidate over the rows
    that price (a landing ticket AND a live-tank booking), the price with
    the drift the walk subtracts.  The drift is read through SHAPE-AGNOSTIC
    INDEXING (q[1]) so the mirror runs identically before and after the
    return tuple grows its fifth element.

    N53 (V-19, canon 23.1): the walk prices from the REAL ignition stack
    (dry + hold + T) -- the predicate's own basis (parts["ignition_kg"]),
    never the legacy dry+hold corner."""
    theta = sim._burn_throttle(ship, None)
    ignition = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    best = None
    for parts in sim._hop_candidates(ship):
        tgt = sim.planet(parts["planet_id"])
        land = _menu_landing_ticket(sim, ship, tgt)
        if land is None:
            continue  # land_ok=False: the walk skips the row
        booking = ship.book_cluster_burn(ignition, parts["dv_ms"], theta)
        if booking is None:
            continue  # no honest price: the floor keeps the survivors
        q = sim._hop_transit_drift(ship, parts, tgt, booking[1], theta)
        price = (
            (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac) + q[1]
        )
        if best is None or price < best[0]:
            best = (price, parts["planet_id"], parts, tgt, booking, land)
    return best


def _legacy_quote_kg(sim: SimState, ship, parts, tgt, fuel_dep: float,
                     theta: float) -> float:
    """The PRE-SLICE one-pass price: the constant-supply arithmetic with NO
    dead_bus_k (the byte-path canon 18.2 keeps for the legacy class -- today
    the kernel's own quote, post-core the twin path the core must leave
    untouched).  One source: the kernel's own functions, the caller's own
    arguments."""
    dep = sim._ship_planet(ship)
    lum = sim.stars[dep.star_id].luminosity_solar
    mean_flux = _cryo_mod.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
    debits, _draw = _cryo_mod.transit_debits_at_flux(
        ship,
        parts["total_s"],
        mean_flux,
        _reactor_supply_w(ship),
        bus_thermal.bus_k_for(ship, mean_flux),
    )
    return sum(kg for _j, _w, _k, kg in debits)


def _seed_half_window(ship, window_s: float, idx: int = 0) -> float:
    """Seed one block's ledger wear from REAL seconds: s_idx = k * thr with
    k = 1 - window/(2*thr), so the block's death time (thr - s_idx ==
    window/2) falls strictly INSIDE the priced window -- the honest cheap
    cascade scene (the cascade triggers on ledger wear, not calendar
    length).  Returns the seeded wear."""
    k = 1.0 - 0.5 * float(window_s) / _THR
    assert 0.0 < k < 1.0, "scene guard: a real inside-the-window death"
    wear = k * _THR
    ship.reactor_s[idx] = wear
    return wear


def _whitebox_arrive(sim: SimState, ship, planet_id: str) -> None:
    """The white-box arrival mirror: fleet._arrive's own field writes
    (state/star/planet/planet_a_au/target/wait/hops), the same channel the
    reference matrices use for sim.tick and ship.state -- the honest way to
    reach a SECOND booking on the same ship without stepping the
    ~852k-tick transit (the runtime fence)."""
    tgt = sim.planet(planet_id)
    ship.state = "ORBITING"
    ship.star_id = tgt.star_id
    ship.planet_id = tgt.id
    ship.planet_a_au = float(tgt.a_au)
    ship.target_planet_id = ""
    ship.wait_ticks = 0
    ship.hops += 1


def _books(ship) -> dict:
    """The frozen-books snapshot: the stocks, the pool, the ledger, the
    announced set and the cryo counters a refusal must not move."""
    return {
        "stocks": [st.propellant_kg for st in ship.stage_structs],
        "fuel_kg": ship.fuel_kg,
        "reactor_s": list(ship.reactor_s),
        "announced": set(getattr(ship, "reactor_announced", ()) or ()),
        "boiled_kg": float(getattr(ship, "boiled_kg", 0.0)),
        "zbo_draw_w_s": float(getattr(ship, "zbo_draw_w_s", 0.0)),
    }


# ---------------- (a) one quote, four consumers -------------------------------


def _place_launch_program(sim: SimState, ship, hop_target: str) -> None:
    """N53 (V-19, dated): the honest LANDED staging of the four-consumer
    scene.  Under the fly book the FULL 1.8 Mt stack cannot LIFT off
    eps-eri-p2 (the SEQ ticket None at that TWR), and the minimal
    launch-then-HOP program (each post-climb tank carrying its share of
    the p3 hop: the ion its share + the cascade drift, the bus its share
    + the 410,239 kg reserve) exceeds the 900 t caps by ~330 t -- measured
    (scripts/n53_cascade_probe.py); even a 6-module cluster's ticket
    (1.70 Mt) does not fit.  The honest program that DOES fly is the
    pin_a precedent: a LIFTABLE tank (the SEQ ticket exists) plus ORE in
    the hold -- the post-climb craft's refine program keeps the ascent
    legal (ascent_would_strand reads programs, not wishes), and the plan
    prices its hop floor with the cascade.  Measured at 350 t + 350 t:
    the climb 661,231.6 kg, the plan floor 829,184.8, the drift 377,658.3,
    deaths 1.
    """
    from vnp_sim.universe.propulsion import surface_burn_ticket_seq_ignition
    from vnp_sim.universe.sim import low_orbit_speed_ms, surface_gravity_ms2

    planet = sim._ship_planet(ship)
    basis = ship.ascent_burn_basis()
    assert basis is not None, "scene guard: the designed SEQ ladder"
    ship.set_tanks(700_000.0, per_stage=(350_000.0, 350_000.0))
    tk = surface_burn_ticket_seq_ignition(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, low_orbit_speed_ms(planet),
        basis[0], surface_gravity_ms2(planet), basis[2], basis[3],
        phase="ascent",
    )
    assert tk is not None, "scene guard: the placed stack lifts"
    assert tk[1] <= ship.fuel_kg, "scene guard: the tank covers the climb"
    ship.hold_kg = 5_000.0  # ore in the hold: the post-climb refine program
    sim.drain_events()


def test_a_one_quote_four_consumers_and_the_deaths_key() -> None:
    """(a) RED (18.7-S2 (a); canon 18.4/18.6): ONE designed cascade scene
    -- a fresh 1-block LH2 stack at eps-eri-p2 whose only priced hop (the
    p2 -> p3 pair) runs 28.24 years, past the 15-year threshold, so the
    fresh block dies at year 15 of the cruise (the NATURAL cascade: no
    seeding; the cheapest honest 15+-year window the fixtures drive).  The
    ONE quote's total is THE number in all four consumers -- the menu row,
    the strand predicate, the launch_plan, the booking's per-slot debit --
    and the menu row gains the additive block_deaths_n == deaths_n.  The
    dead-bus wiring is pinned by the two-segment hand form at the SAME
    node's t_natural, and the new dead_bus_k keyword reconciles the
    kernel's quote.  RED pre-core: ValueError -- the 4-tuple return."""
    sim = SimState.create(SEED)
    # N53 (V-19, dated scene tune): fuel_frac 4.0 + the symmetric split --
    # the FULL 1.8 Mt stack cannot LIFT off eps-eri-p2 (the SEQ ticket None
    # at that TWR), and the minimal launch-then-hop program needs ion
    # ~782 t (its climb share + its hop share + the cascade drift) and
    # bus ~815 t (its climb share + the p3 landing reserve) -- the 900 t
    # tanks of this config admit it (measured, scripts/n53_cascade_probe.py).
    ship = _designed(
        sim, "A-1", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=1, state="LANDED", fuel_frac=4.0, shares=(0.5, 0.5),
    )
    # --- the honest LAUNCH program (the compound fixed point): after the
    # SEQ climb each tank still covers its share of the p3 hop -- the ion
    # its departure share + the drift, the bus its share + the reserve.
    _place_launch_program(sim, ship, EPS_P3)
    # --- the scene guards (all green today) -----------------------------
    assert ship.tank_leak_frac == 0.0, "scene guard: a sealed stack"
    assert list(ship.reactor_s) == [0.0], "scene guard: a fresh block"
    assert _reactor_supply_w(ship) == pytest.approx(
        REACTOR_BLOCK_KW * 1000.0, rel=1e-9
    ), "scene guard: the fresh block's full 100 kWe"
    theta = sim._burn_throttle(ship, None)
    assert theta == 1.0, "scene guard: the NTP cluster is unthrottled"
    best = _min_hop(sim, ship)
    assert best is not None and best[1] == EPS_P3, (
        "scene guard: the p2 -> p3 pair is the priced hop"
    )
    price, _pid, parts, tgt, booking, land = best
    fire, fuel_dep = booking[0], booking[1]
    assert fire == (0, 1), "scene guard: the whole cluster fires"
    window_s = parts["total_s"]
    assert window_s > _THR, (
        "scene guard: the wait-dominated calendar runs past the hard-fail "
        "threshold -- the fresh block dies at year 15 of the cruise"
    )
    legacy_kg = _legacy_quote_kg(sim, ship, parts, tgt, fuel_dep, theta)
    assert legacy_kg == 0.0, (
        "scene guard: the constant-supply legacy price is the full "
        "interception (the sealed block covers the whole window)"
    )
    # the pre-departure hand: the cooler demand sits under the supply, so
    # segment-0 (the block alive) is a clean zero vent
    dep = sim._ship_planet(ship)
    lum = sim.stars[dep.star_id].luminosity_solar
    mean_flux = _cryo_mod.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
    seg0_rates, _seg0_draw = _cryo_mod.drift_debits_after_zbo(
        ship, mean_flux, _reactor_supply_w(ship),
        bus_thermal.bus_k_for(ship, mean_flux),
    )
    assert sum(r for _j, _w, _k, r in seg0_rates) == 0.0, (
        "scene guard: the alive block intercepts the whole segment-0"
    )

    # --- THE ONE QUOTE (RED pre-core: the 4-tuple return) ----------------
    debits, total_kg, _bus_kg, _zbo_w_s, cascade = sim._hop_transit_drift(
        ship, parts, tgt, fuel_dep, theta
    )
    deaths_n, zbo_alive_s = cascade
    assert deaths_n == 1, "one block dies inside the priced window"
    assert zbo_alive_s == pytest.approx(_THR, rel=1e-9), (
        "the ZBO had the fresh block's whole rated life (the alive segment "
        "[0, thr))"
    )
    assert total_kg > legacy_kg, "the cascade is strictly dearer than legacy"
    assert total_kg > 1_000.0, "scene guard: kilograms, not dust"
    # the dead-bus wiring: the SAME node's t_natural prices the post-death
    # segment (canon 18.1/18.4 -- one node, one book)
    node = bus_thermal.bus_node(ship, mean_flux)
    seg1_rates, _seg1_draw = _cryo_mod.drift_debits_after_zbo(
        ship, mean_flux, 0.0, node.t_natural_k,
    )
    hand_tail = sum(r for _j, _w, _k, r in seg1_rates) * (window_s - _THR)
    assert total_kg == pytest.approx(hand_tail, rel=1e-9), (
        "the quote is the two-segment closed form: a zero segment-0 plus "
        "the dead-bus tail at the same node's natural temperature"
    )
    # the new keyword surface reconciles the kernel's own quote (the
    # caller passes dead_bus_k = the node that gave bus_k)
    kw_debits, _kw_draw = _cryo_mod.transit_debits_at_flux(
        ship, window_s, mean_flux, _reactor_supply_w(ship),
        bus_thermal.bus_k_for(ship, mean_flux),
        dead_bus_k=node.t_natural_k,
    )
    assert sum(kg for _j, _w, _k, kg in kw_debits) == pytest.approx(
        total_kg, rel=1e-9
    ), "the dead_bus_k call reproduces the kernel's quote (one book)"
    kg0 = sum(kg for j, _w, _k, kg in debits if j == 0)
    assert kg0 == pytest.approx(total_kg, rel=1e-9), (
        "the drift rides the single LH2 slot on stage 0"
    )

    # --- (i) the menu row: the same number + the additive key -----------
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == EPS_P3)
    assert row["transit_drift_kg"] == pytest.approx(
        round(total_kg, 1), abs=0.05 + 1e-6
    ), "the menu row quotes the ONE number"
    assert row["block_deaths_n"] == deaths_n, (
        "the deaths key is additive on the row (the dying count)"
    )
    # --- (ii) the strand predicate: the same unrounded number -----------
    verdict = sim._orbit_strand_state(ship)
    assert verdict["hop_drift_kg"] == pytest.approx(total_kg, rel=1e-9), (
        "the predicate's hop floor carries the ONE number"
    )
    # Dated reconciliation (post-core): _min_hop's price ALREADY carries
    # the drift (its own definition: (fuel + land) x (1+leak) + q[1]), so the
    # predicate's floor equals THE price, not price + total_kg again -- the
    # V-18 pin is exact: the same ONE number in every consumer.
    assert verdict["hop_min_kg"] == pytest.approx(price, rel=1e-9)
    # --- (iii) the launch_plan: the same number --------------------------
    plan = sim._bot_observation(ship)["ship"]["launch_plan"]
    assert isinstance(plan, dict) and plan["hop_min_fuel_kg"] is not None, (
        "scene guard: the LANDED plan prices its hop floor"
    )
    assert plan["transit_drift_kg"] == pytest.approx(
        round(total_kg, 1), abs=0.05 + 1e-6
    ), "the plan quotes the ONE number"

    # --- (iv) the booking: the per-slot debit of the same quote ----------
    sim2 = SimState.create(SEED)
    # N53 (V-19): the twin shares the A-1 config (fuel_frac 4.0, 0.5/0.5);
    # ORBITING and FULL -- the impulse booking has no liftoff TWR bar, the
    # whole 1.8 Mt tank rides the burn and the p3 row books fire=(0,1).
    ship2 = _designed(
        sim2, "A-2", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=1, fuel_frac=4.0, shares=(0.5, 0.5),
    )
    parts2 = next(
        p for p in sim2._hop_candidates(ship2) if p["planet_id"] == EPS_P3
    )
    tgt2 = sim2.planet(EPS_P3)
    theta2 = sim2._burn_throttle(ship2, None)
    # N53 (V-19): the REAL ignition stack (the twin shares the full tank).
    booking2 = ship2.book_cluster_burn(
        ship2.dry_kg + ship2.hold_kg + ship2.fuel_kg, parts2["dv_ms"], theta2
    )
    assert booking2 is not None and booking2[0] == (0, 1)
    q2 = sim2._hop_transit_drift(
        ship2, parts2, tgt2, booking2[1], theta2
    )
    assert q2[1] == pytest.approx(total_kg, rel=1e-9), (
        "the twin ships share the ONE quote"
    )
    pre = [st.propellant_kg for st in ship2.stage_structs]
    shares = ship2.cluster_flow_shares(booking2[0], theta2)
    sim2.drain_events()
    assert sim2.travel_to_planet(ship2.id, EPS_P3) is True
    assert ship2.state == "TRANSIT"
    after = [st.propellant_kg for st in ship2.stage_structs]
    take0 = min(kg0, pre[0])
    assert after[0] == pytest.approx(
        pre[0] - shares[0] * booking2[1] - take0, abs=1e-6
    ), "stage 0 pays its flow share plus the quote's own drift"
    assert after[1] == pytest.approx(
        pre[1] - shares[1] * booking2[1], abs=1e-6
    ), "the bus tank pays only its flow share"
    assert ship2.boiled_kg == pytest.approx(take0, rel=1e-9), (
        "the counter books the debited mass"
    )
    dep_events = _of(sim2.drain_events(), "SHIP_DEPARTED")
    assert dep_events and dep_events[0]["boiled_transit_kg"] == (
        pytest.approx(round(total_kg, 1), abs=0.05)
    ), "the departure telemetry rides the same number"

    # --- the clamp twin: the debit clamps at the stock ------------------
    sim3 = SimState.create(SEED)
    ship3 = _designed(
        sim3, "A-3", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=1, fuel_frac=4.0, shares=(0.5, 0.5),
    )
    structs3 = ship3.stage_structs
    bus3 = ship3.bus_stage_index
    structs3[bus3].propellant_kg = structs3[bus3].propellant_cap_kg
    structs3[1 - bus3].propellant_kg = kg0 - 1.0  # just under the quote
    ship3._sync_fuel_from_stocks()
    assert ship3.fuel_kg >= fuel_dep + land[1] + total_kg, (
        "scene guard: the wallet covers the cascade price (the landing "
        "reserve alone fits the bus tank, so the twin is robust at any "
        "honest drift)"
    )
    # Dated reconciliation (post-core): the departure burn takes its OWN
    # flow share out of the LH2 tank BEFORE the vent hits -- the clamp is
    # min(quote, stock-after-burn), so the expected clamped vent is the
    # placed stock minus the burn's share of THIS tank (the booking's own
    # books, one source).
    theta3 = sim3._burn_throttle(ship3, None)
    parts3 = next(
        p for p in sim3._hop_candidates(ship3) if p["planet_id"] == EPS_P3
    )
    booking3 = ship3.book_cluster_burn(
        ship3.dry_kg + ship3.hold_kg + ship3.fuel_kg, parts3["dv_ms"], theta3
    )
    shares3 = ship3.cluster_flow_shares(booking3[0], theta3)
    expected_clamp_n46 = (kg0 - 1.0) - shares3[1 - bus3] * booking3[1]
    sim3.drain_events()
    assert sim3.travel_to_planet(ship3.id, EPS_P3) is True
    assert structs3[1 - bus3].propellant_kg == 0.0, (
        "the debit clamps at the stock (the vent is bounded by the liquid)"
    )
    assert ship3.boiled_kg == pytest.approx(expected_clamp_n46, rel=1e-9), (
        "the counter books the CLAMPED mass (the post-burn stock), never "
        "the demand"
    )


# ---------------- (b) the writer keyword + the exact cap --------------------


def test_b_writer_transit_s_keyword_ages_the_ledger() -> None:
    """(b) RED, the writer half (18.7-S2 (b); canon 18.4): the ONE writer's
    new keyword.  The DEFAULT call is a no-op on a fresh ledger (green
    today -- the existing 3-arg signature; post-core transit_s=0.0 must
    keep today's behavior exactly, so no existing caller ever ages).  The
    transit_s call on a blocked STORABLE stack -- a ship with NO cryo
    slots -- ages the ledger to the exact death cap and announces each
    crossed block: the contract's condition names the LEDGER (transit_s >
    0 and a non-empty ledger), not the drift debits.  RED pre-core:
    TypeError -- the keyword does not exist."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "B-W", ("storable", "storable"), star=EPS, planet=EPS_P2,
        blocks=2,
    )
    assert list(ship.reactor_s) == [0.0, 0.0]
    assert _cryo_mod.ship_cryo_slots(ship) == (), (
        "scene guard: the storable twin has no cryo slots -- the aging is "
        "the ledger's own book, never the drift's shadow"
    )
    # the DEFAULT call: today's behavior exactly (the green anchor)
    sim._debit_cryo_drift(ship, (), 0.0)
    assert list(ship.reactor_s) == [0.0, 0.0], (
        "the default transit_s=0.0 never ages a block (today's signature "
        "and the contract's default agree)"
    )
    assert not _of(sim.drain_events(), "REACTOR_BLOCK_FAILED")
    # the window: the same 28.24-year calendar the bookings price
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == EPS_P3
    )
    window_s = parts["total_s"]
    assert window_s > _THR, "scene guard: the calendar runs past the cap"
    # RED pre-core: TypeError (the keyword)
    sim._debit_cryo_drift(ship, (), 0.0, transit_s=window_s)
    capped = min(window_s, _THR - 0.0)
    assert list(ship.reactor_s) == [capped, capped], (
        "the writer banks min(transit_s, thr - s_i) per block -- the exact "
        "death cap, no posthumous work"
    )
    events = _of(sim.drain_events(), "REACTOR_BLOCK_FAILED")
    assert len(events) == 2, "each crossed block announces exactly once"
    assert {e["block_idx"] for e in events} == {0, 1}
    assert getattr(ship, "reactor_announced", set()) == {0, 1}


def test_b_booking_banks_the_exact_death_cap() -> None:
    """(b) RED, the booking half (18.7-S2 (b); canon 18.3/18.4): a fresh
    2-block stack BOOKS the 28.24-year hop -- the atomic aging at the
    departure banks min(window, thr - s_i) == thr on EVERY block EXACTLY
    (the death cap: a block dies in cruise and does not work posthumously),
    REACTOR_BLOCK_FAILED fires once per crossed block with the existing
    flat card, and the pure function reactor_bank_transit reproduces the
    booked ledger on a twin (the booking and the writer share ONE bank)
    while reactor_bank_seconds OVERSHOOTS the same window (the burn-class
    doctrine the docstring distinction records).  RED pre-core:
    AssertionError -- the ledger stays [0.0, 0.0]."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "B-1", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=2,
    )
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == EPS_P3
    )
    window_s = parts["total_s"]
    # N53 (V-19): the REAL ignition stack.
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None and booking[0] == (0, 1)
    assert list(ship.reactor_s) == [0.0, 0.0], "scene guard: fresh blocks"
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, EPS_P3) is True, (
        "scene guard: the hop flies (the wallet covers the cascade price)"
    )
    assert ship.state == "TRANSIT"
    # RED pre-core: the ledger never ages at the booking
    expected = min(window_s, _THR - 0.0)
    assert list(ship.reactor_s) == [expected, expected], (
        "the booking banks the EXACT death cap on every block "
        f"(min(window, thr - s_i) == {_THR})"
    )
    assert expected == _THR, "the window outruns the block: the cap binds"
    booked_n46 = sim.drain_events()
    events = _of(booked_n46, "REACTOR_BLOCK_FAILED")
    assert len(events) == 2, (
        "REACTOR_BLOCK_FAILED fires exactly once per crossed block"
    )
    assert {e["block_idx"] for e in events} == {0, 1}
    for e in events:
        assert e["hours"] == pytest.approx(round(_THR / 3600.0, 2)), (
            "the existing card's hours field at the exact cap"
        )
        assert e["alive_left"] == 0
        assert e["supply_kw"] == 0.0
    # Dated reconciliation (post-core): drain_events() CLEARS the stream --
    # the departure receipt must be read from the SAME drained list, not a
    # second drain (the first drain consumed it).
    assert _of(booked_n46, "SHIP_DEPARTED"), (
        "scene guard: the departure receipt"
    )
    # the pure function reproduces the booked ledger (one bank, two paths)
    import vnp_sim.universe.propulsion as _propulsion

    sim_t = SimState.create(SEED)
    twin = _designed(
        sim_t, "B-T", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=2,
    )
    crossed = _propulsion.reactor_bank_transit(twin, window_s)
    assert crossed == [0, 1], "both blocks cross inside the window"
    assert list(twin.reactor_s) == list(ship.reactor_s), (
        "the pure transit bank and the booking's writer agree bit-for-bit"
    )
    # the contrast twin: the BURN-class bank overshoots the same window
    sim_o = SimState.create(SEED)
    over = _designed(
        sim_o, "B-O", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=2,
    )
    _propulsion.reactor_bank_seconds(over, window_s)
    assert list(over.reactor_s) == [window_s, window_s], (
        "reactor_bank_seconds banks the real seconds of a burn -- the "
        "documented overshoot past the threshold the transit cap refuses"
    )
    assert over.reactor_s[0] > _THR, "the two disciplines differ honestly"


def test_b_repeated_booking_is_silent_for_the_dead(real_env) -> None:
    """(b) RED, the idempotency half (18.7-S2 (b); canon 18.4): the seeded
    short-window scene -- sol-earth -> sol-mars (a 1.62-year window), the
    ledger seeded so block 0 dies mid-window while block 1 survives.  The
    booking banks block 0 to EXACTLY s_0 + min(window, thr - s_0) and
    block 1 by the full window; ONE event fires (the crossed block only --
    the survivor stays silent).  After the white-box arrival the SECOND
    booking (mars -> ceres, the only priced row) banks NOTHING new for the
    now-dead block, announces NOTHING new for it (the announced-set
    discipline), and its row carries NO cascade key -- the ledger, not the
    calendar, is the truth.  RED pre-core: AssertionError -- the ledger
    stays at its seeded wear."""
    sim = SimState.create(SEED)
    # N53 (V-19, dated scene tune): fuel_frac 4.0 + the symmetric split.
    # The fly book's per-tank needs bind twice here: the sol-earth ->
    # sol-mars departure (the bus must carry its flow share 414,462 + the
    # 200,396.1 reserve = 614,858 kg -- the legacy 540 t bus cap sits
    # 74,858 kg SHORT, honest not_enough_fuel) and the SECOND booking at
    # mars (the lean post-climb LH2 tank must still cover its share of
    # the ceres row -- at frac 3.0 every mars row goes deficit-None).
    # Measured: the first travel banks the exact death cap
    # [473,040,000.0, 51,120,832.8]; the ceres row books 582,055 kg.
    ship = _designed(
        sim, "B-2", ("LH2", "storable"), star=SOL, planet=EARTH,
        blocks=2, fuel_frac=4.0, shares=(0.5, 0.5),
    )
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == MARS
    )
    window1 = parts["total_s"]
    assert window1 < _THR, "scene guard: the ordinary short hop"
    wear = _seed_half_window(ship, window1, idx=0)
    assert 0.0 < _THR - wear < window1, (
        "scene guard: block 0 dies strictly inside the window"
    )
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None and booking[0] == (0, 1)
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, MARS) is True, (
        "scene guard: the seeded stack books the hop"
    )
    # RED pre-core: no aging at the booking
    assert list(ship.reactor_s) == pytest.approx(
        [wear + min(window1, _THR - wear), min(window1, _THR - 0.0)],
        rel=1e-12,
    ), (
        "the booking banks the exact death cap on the dying block and the "
        "full window on the survivor"
    )
    events1 = _of(sim.drain_events(), "REACTOR_BLOCK_FAILED")
    assert len(events1) == 1, "exactly one crossed block announces"
    assert events1[0]["block_idx"] == 0
    assert getattr(ship, "reactor_announced", set()) == {0}
    s1_after = ship.reactor_s[1]
    # --- the second booking: the dead block is silent -------------------
    _whitebox_arrive(sim, ship, MARS)
    _theta2 = sim._burn_throttle(ship, None)
    best2 = _min_hop(sim, ship)
    assert best2 is not None, "scene guard: a row still prices at mars"
    pid2 = best2[1]
    sim.drain_events()
    menu2 = sim.reachable_targets(ship)
    row2 = next(r for r in menu2 if r["planet_id"] == pid2)
    assert "block_deaths_n" not in row2, (
        "the second booking's row carries no deaths key: the dead block "
        "is not alive at departure and the survivor outlives the window"
    )
    assert sim.travel_to_planet(ship.id, pid2) is True, (
        "scene guard: the second hop books"
    )
    assert ship.reactor_s[0] == pytest.approx(wear + min(window1, _THR - wear),
                                               rel=1e-12), (
        "the dead block banks NOTHING on the second transit"
    )
    window2 = best2[2]["total_s"]
    assert ship.reactor_s[1] == pytest.approx(
        s1_after + min(window2, _THR - s1_after), rel=1e-12
    ), "the survivor banks the second window, capped at its own death"
    # Dated reconciliation (post-core): drain_events() CLEARS the stream
    # (the first test_b's own lesson) -- the silence check and the second
    # departure's receipt read ONE drained list.
    booked2_n46 = sim.drain_events()
    events2 = _of(booked2_n46, "REACTOR_BLOCK_FAILED")
    assert not events2, (
        "no duplicates across repeated bookings: the announced block "
        "stays silent forever"
    )
    assert getattr(ship, "reactor_announced", set()) == {0}
    assert _of(booked2_n46, "SHIP_DEPARTED"), (
        "scene guard: the second departure receipt"
    )


# ---------------- (c) the wallet cannot disagree -----------------------------


def test_c_wallet_cannot_disagree_with_the_cascade() -> None:
    """(c) RED (18.7-S2 (c); canon 18.4): the knife-edge wallet.  A pool
    holding EXACTLY the legacy price -- fuel + leak + landing + leak + the
    legacy drift (here 0.0: the sealed block intercepts the whole window
    at the constant-supply price) plus a 1 kg hair -- BOOKS today but must
    REFUSE not_enough_fuel once the cascade quote (the block dies at year
    15 of the 28.24-year window and the tail boils at the dead bus) joins
    the price, and the refusal moves NO book (stocks, pool, ledger,
    counters, no block event).  Topped up to the cascade price the same
    scene books and the drift debits the LH2 tank cleanly.  RED pre-core:
    AssertionError -- the booking still flies at the legacy-size pool."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "C-1", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=1,
    )
    theta = sim._burn_throttle(ship, None)
    best = _min_hop(sim, ship)
    assert best is not None and best[1] == EPS_P3, (
        "scene guard: the p2 -> p3 pair is the priced hop"
    )
    _price, _pid, parts, tgt, booking, land = best
    fire, fuel_dep = booking[0], booking[1]
    assert fire == (0, 1), "scene guard: the whole cluster fires"
    leak_dep = sim._leak_kg(ship, fuel_dep)
    leak_land = sim._leak_kg(ship, land[1])
    legacy_kg = _legacy_quote_kg(sim, ship, parts, tgt, fuel_dep, theta)
    assert legacy_kg == 0.0, (
        "scene guard: the legacy drift is the full interception"
    )
    legacy_sum = fuel_dep + leak_dep + land[1] + leak_land + legacy_kg
    # the knife edge: the bus tank keeps its flow share + the landing
    # reserve (+0.5 kg), the pool is the legacy price + a 1 kg hair
    shares = ship.cluster_flow_shares(fire, theta)
    bus_j = ship.bus_stage_index
    share_bus = shares[fire.index(bus_j)] if bus_j in fire else 0.0
    bus_floor = share_bus * fuel_dep + land[1] + leak_land + 0.5
    _set_pool(ship, legacy_sum + 1.0, bus_floor)
    for j, share in enumerate(shares):
        assert ship.stage_structs[j].propellant_kg >= share * fuel_dep, (
            f"scene guard: stage {j} keeps its flow share (no re-price)"
        )
    frozen = _books(ship)
    sim.drain_events()
    # RED pre-core: the booking still flies at the legacy-size pool
    assert sim.travel_to_planet(ship.id, EPS_P3) is False, (
        "the wallet cannot disagree: the pool that covered the legacy "
        "price refuses the cascade price"
    )
    assert ship.last_result == "not_enough_fuel"
    assert _books(ship) == frozen, (
        "the refusal happens BEFORE any debit: stocks, pool, ledger and "
        "counters all frozen"
    )
    evs = sim.drain_events()
    assert {e["event"] for e in evs} == {"ACTION_FAILED"}, (
        "the refusal's own receipt is the only new event"
    )
    assert not _of(evs, "REACTOR_BLOCK_FAILED"), "no block died at the gate"

    # --- the cascade quote behind the refusal ---------------------------
    _debits, total_kg, _bus, _zbo, cascade = sim._hop_transit_drift(
        ship, parts, tgt, fuel_dep, theta
    )
    deaths_n, _zbo_alive = cascade
    assert deaths_n == 1
    assert total_kg > legacy_kg, "the cascade price is strictly dearer"
    assert legacy_sum + 1.0 < legacy_sum + total_kg, (
        "scene guard: the hair cannot cover the cascade"
    )
    # --- the topped-up twin: the cascade price books --------------------
    sim2 = SimState.create(SEED)
    ship2 = _designed(
        sim2, "C-2", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=1,
    )
    _set_pool(ship2, legacy_sum + total_kg + 1.0, bus_floor)
    pre2 = [st.propellant_kg for st in ship2.stage_structs]
    # N53 (V-19): the placed pool prices its OWN fly ticket (cheaper than
    # the full-tank booking above -- the lean stack, canon 23.2); the
    # debit mirror composes THE booking the gate debits.
    theta2_c = sim2._burn_throttle(ship2, None)
    booking2_c = ship2.book_cluster_burn(
        ship2.dry_kg + ship2.hold_kg + ship2.fuel_kg, parts["dv_ms"],
        theta2_c,
    )
    assert booking2_c is not None and booking2_c[0] == fire, (
        "scene guard: the topped twin books the same set"
    )
    shares2_c = ship2.cluster_flow_shares(booking2_c[0], theta2_c)
    sim2.drain_events()
    assert sim2.travel_to_planet(ship2.id, EPS_P3) is True, (
        "topped up to the cascade price the wallet books again"
    )
    take = min(
        total_kg, pre2[0] - shares2_c[0] * booking2_c[1]
    )
    assert ship2.stage_structs[0].propellant_kg == pytest.approx(
        pre2[0] - shares2_c[0] * booking2_c[1] - take, abs=1e-6
    ), "the topped-up booking debits the quote's own drift"
    assert ship2.boiled_kg == pytest.approx(take, rel=1e-9)


# ---------------- (d) the observability keys ---------------------------------


def test_d_menu_and_plan_carry_the_deaths_keys() -> None:
    """(d) RED, the menu/plan half (18.7-S2 (d); canon 18.4): the seeded
    2-block stack at eps-eri-p3 -- block 0 seeded so its death falls inside
    the SHORT p4 window (2.73 yr), block 1 fresh (its death at thr sits
    outside p4 but inside the 28.23-year p2 window).  The MENU carries the
    per-row count: the p2 row reads block_deaths_n == 2 (both die) while
    the p4 row reads block_deaths_n == 1 with transit_drift_kg == 0.0 (the
    SURVIVOR keeps the ZBO alive -- the deaths key is NOT the drift key's
    shadow, and the dying count is not the booked count).  The LANDED
    launch_plan carries transit_block_deaths_n == its min row's count and
    the note names the key.  The UNIFORM half inside is the green fence:
    a plain craft publishes NOTHING anywhere.  RED pre-core: KeyError --
    the menu rows carry no deaths key."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "D-1", ("LH2", "storable"), star=EPS, planet=EPS_P3,
        blocks=2,
    )
    _theta = sim._burn_throttle(ship, None)
    parts_p4 = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == EPS_P4
    )
    w_p4 = parts_p4["total_s"]
    assert w_p4 < _THR, "scene guard: p4 is the ordinary short window"
    wear = _seed_half_window(ship, w_p4, idx=0)
    assert 0.0 < _THR - wear < w_p4, "block 0 dies inside the p4 window"
    assert _THR > w_p4, "block 1 (fresh) outlives the p4 window"
    parts_p2 = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == EPS_P2
    )
    assert parts_p2["total_s"] > _THR, (
        "scene guard: both blocks die inside the 28.23-year p2 window"
    )
    menu = sim.reachable_targets(ship)
    rows = {r["planet_id"]: r for r in menu}
    assert EPS_P2 in rows and EPS_P4 in rows, (
        "scene guard: both rows price (p4 books, land_ok or not)"
    )
    # RED pre-core: KeyError -- the keys do not exist
    assert rows[EPS_P2]["block_deaths_n"] == 2, (
        "the p2 row counts BOTH dying blocks"
    )
    assert rows[EPS_P4]["block_deaths_n"] == 1, (
        "the p4 row counts the ONE dying block, not the two booked"
    )
    assert rows[EPS_P4]["transit_drift_kg"] == 0.0, (
        "the surviving block keeps the ZBO alive: a deaths key with a "
        "zero drift"
    )
    # the LANDED plan twin: the same seeding, the min row's count
    sim2 = SimState.create(SEED)
    ship2 = _designed(
        sim2, "D-2", ("LH2", "storable"), star=EPS, planet=EPS_P3,
        blocks=2, state="LANDED",
    )
    ship2.reactor_s[0] = wear
    best = _min_hop(sim2, ship2)
    assert best is not None and best[1] == EPS_P2, (
        "scene guard: the p2 return is the only row that prices"
    )
    plan = sim2._bot_observation(ship2)["ship"]["launch_plan"]
    assert plan["hop_min_fuel_kg"] is not None, (
        "scene guard: the LANDED plan prices its hop floor"
    )
    assert plan["transit_block_deaths_n"] == 2, (
        "the plan counts the dying blocks of its own min row"
    )
    assert "transit_block_deaths_n" in plan["note"], (
        "the plan's note is self-describing (the 15.4 idiom)"
    )
    assert plan["transit_drift_kg"] > 0.0, (
        "the min row's cascade drift rides the plan"
    )
    # --- the green fence: the uniform craft publishes NOTHING -----------
    uni_orbit = _uniform(sim, "D-U1", ACEN, ACEN_P1, state="ORBITING")
    for row in sim.reachable_targets(uni_orbit):
        assert "block_deaths_n" not in row, (
            "the uniform rows carry no deaths key"
        )
    uni_landed = _uniform(sim, "D-U2", ACEN, ACEN_P1, state="LANDED")
    plan_u = sim._bot_observation(uni_landed)["ship"]["launch_plan"]
    assert plan_u["hop_min_fuel_kg"] is not None, (
        "scene guard: the uniform plan prices"
    )
    assert "transit_drift_kg" not in plan_u
    assert "transit_block_deaths_n" not in plan_u


def test_d_stranded_block_carries_the_deaths_key(real_env) -> None:
    """(d) RED, the strand half (18.7-S2 (d); canon 18.4): the stranded
    episode of the seeded 1-block stack at the sol-saturn gas giant (the
    test_cryo_drift (j) route: the pool sits just under the min-hop price,
    the giant denies the landing -- the episode opens today, green), with
    the ledger seeded so the block dies inside the 13.07-year ceres
    window.  The stranded block gains transit_drift_kg (the cascade makes
    the min row's drift positive) and the SAME transit_block_deaths_n key
    the plan carries.  The storable twin inside (the episode opens the
    same way) publishes NEITHER key -- no slots, no drift, no deaths --
    and the fresh-blocks menu half carries no key on any row (the
    windows outrun no block).  RED pre-core: KeyError."""
    # --- the LH2 twin: the cascade stranded episode ----------------------
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "D-3", ("LH2", "storable"), star=SOL, planet=SATURN,
        blocks=1,
    )
    theta = sim._burn_throttle(ship, None)
    best = _min_hop(sim, ship)
    assert best is not None and best[1] == CERES, (
        "scene guard: the ceres row is the min hop from the giant"
    )
    price, _pid, parts, _tgt, booking, land = best
    window_s = parts["total_s"]
    assert window_s < _THR, (
        "scene guard: the ceres window is short -- the SEEDED ledger wear "
        "carries the death (the cascade triggers on wear, not calendar)"
    )
    wear = _seed_half_window(ship, window_s, idx=0)
    assert 0.0 < _THR - wear < window_s
    # the (j) knife-edge pool.  N53 (V-19, dated): under the fly book the
    # placed pool prices its OWN (cheaper) ticket -- the old one-shot
    # 'full-state price - 5000' placement now OVERCOVERS the lean-stack
    # price and the craft stops being stranded.  The honest edge is the
    # SELF-CONSISTENT corner: iterate pool = (the min row's price from the
    # PLACED pool) - 5000 until stable, then the pool sits strictly under
    # its own price and can_hop honestly refuses.
    shares = ship.cluster_flow_shares(booking[0], theta)
    bus_j = ship.bus_stage_index
    share_bus = shares[booking[0].index(bus_j)] if bus_j in booking[0] else 0.0
    pool_c = price - 5_000.0
    for _ in range(60):
        _set_pool(
            ship,
            pool_c,
            share_bus * booking[1] + land[1] - 5_000.0,
        )
        best_c = _min_hop(sim, ship)
        if best_c is None:
            break  # no row prices at all: the strand is even stronger
        new_pool = best_c[0] - 5_000.0
        if abs(new_pool - pool_c) < 1e-6:
            break
        pool_c = new_pool
    _set_pool(
        ship,
        pool_c,
        share_bus * booking[1] + land[1] - 5_000.0,
    )
    verdict = sim._orbit_strand_state(ship)
    assert verdict["stranded"] is True, (
        "scene guard: the knife-edge pool strands the craft"
    )
    assert verdict["hop_min_kg"] is not None, (
        "scene guard: the hop floor still prices"
    )
    sim.drain_events()
    sim._check_fleet_mortality()
    assert _of(sim.drain_events(), "SHIP_STRANDED"), (
        "scene guard: the episode opened"
    )
    assert ship.stranded_tick is not None
    block = sim._bot_observation(ship)["ship"]["stranded"]
    # RED pre-core: KeyError -- the key does not exist
    assert block["transit_block_deaths_n"] == 1, (
        "the stranded block counts the dying block of its own min row"
    )
    assert block["transit_drift_kg"] == pytest.approx(
        round(verdict["hop_drift_kg"], 1), abs=0.05
    ), "the cascade drift rides the stranded block's own line"
    assert block["transit_drift_kg"] > 0.0

    # --- the storable twin: the same episode, NO key --------------------
    sim_t = SimState.create(SEED)
    twin = _designed(
        sim_t, "D-4", ("storable", "storable"), star=SOL, planet=SATURN,
        blocks=1,
    )
    theta_t = sim_t._burn_throttle(twin, None)
    best_t = _min_hop(sim_t, twin)
    assert best_t is not None, "scene guard: the twin prices the same row"
    parts_t = best_t[2]
    twin.reactor_s[0] = (1.0 - 0.5 * parts_t["total_s"] / _THR) * _THR
    booking_t = best_t[4]
    land_t = best_t[5]
    shares_t = twin.cluster_flow_shares(booking_t[0], theta_t)
    bus_t = twin.bus_stage_index
    share_bus_t = (
        shares_t[booking_t[0].index(bus_t)] if bus_t in booking_t[0] else 0.0
    )
    # N53 (V-19): the same self-consistent corner as the LH2 twin (the
    # storable quote class reads drift exactly 0.0, the price walk the
    # same fly book).
    pool_t = best_t[0] - 5_000.0
    for _ in range(60):
        _set_pool(
            twin,
            pool_t,
            share_bus_t * booking_t[1] + land_t[1] - 5_000.0,
        )
        best_tc = _min_hop(sim_t, twin)
        if best_tc is None:
            break
        new_pool = best_tc[0] - 5_000.0
        if abs(new_pool - pool_t) < 1e-6:
            break
        pool_t = new_pool
    _set_pool(
        twin,
        pool_t,
        share_bus_t * booking_t[1] + land_t[1] - 5_000.0,
    )
    assert sim_t._orbit_strand_state(twin)["stranded"] is True
    sim_t.drain_events()
    sim_t._check_fleet_mortality()
    assert _of(sim_t.drain_events(), "SHIP_STRANDED"), (
        "scene guard: the twin's episode opened"
    )
    block_t = sim_t._bot_observation(twin)["ship"]["stranded"]
    assert "transit_drift_kg" not in block_t
    assert "transit_block_deaths_n" not in block_t, (
        "no cryo slots -> the legacy quote class -> no keys anywhere, "
        "even though the twin's block would die in the window"
    )

    # --- the fresh-blocks menu half: no key on any row ------------------
    sim_f = SimState.create(SEED)
    fresh = _designed(
        sim_f, "D-5", ("LH2", "storable"), star=SOL, planet=EARTH,
        blocks=2,
    )
    for row in sim_f.reachable_targets(fresh):
        if row["interstellar"]:
            continue
        assert "block_deaths_n" not in row, (
            "fresh blocks outlive every short window: no deaths key"
        )


# ---------------- (e) the uniform anchor fence --------------------------------


def test_e_uniform_anchor_cleanliness() -> None:
    """(e) GREEN anchor (18.7-S2 (e); canon 18.5): a UNIFORM craft booking
    an ordinary intra-system hop (alpha-cen-p1 -> alpha-cen-p2, a 129-day
    window) keeps the anchor fence: the event list holds NO
    REACTOR_BLOCK_FAILED, the block ledger never appears (blocks == 0),
    and the booking's fuel movement is the exact pre-slice arithmetic --
    the booking's own price plus the quote's exact 0.0 drift, read through
    SHAPE-AGNOSTIC INDEXING (q[1]) so the 4 -> 5 tuple extension cannot
    flip this fence.  Green TODAY; must STAY green when the core lands."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "E-1", ACEN, ACEN_P1)
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == ACEN_P2
    )
    assert parts["interstellar"] is False, "scene guard: the ordinary hop"
    tgt = sim.planet(ACEN_P2)
    # N53 (V-19): the REAL ignition stack (the anchor fence composes THE
    # booking the gate debits).
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
    )
    assert booking is not None, "scene guard: the plain craft books the row"
    q = sim._hop_transit_drift(ship, parts, tgt, booking[1], theta)
    assert q[0] == () and q[1] == 0.0, (
        "the uniform craft reads the exact legacy zeros (no slots, the "
        "early exit)"
    )
    leak = sim._leak_kg(ship, booking[1])
    expected_drop = booking[1] + leak + q[1]
    fuel_pre = ship.fuel_kg
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, ACEN_P2) is True
    assert ship.state == "TRANSIT"
    assert ship.fuel_kg == pytest.approx(fuel_pre - expected_drop, abs=1e-6), (
        "the booking's fuel movement is the pre-slice arithmetic: the "
        "ticket, the leak and the quote's exact zero drift"
    )
    evs = sim.drain_events()
    assert not _of(evs, "REACTOR_BLOCK_FAILED"), (
        "the anchor fleet never sees a block failure"
    )
    dep = _of(evs, "SHIP_DEPARTED")
    assert dep and dep[0]["fuel_spent_kg"] == pytest.approx(
        round(booking[1], 1), abs=0.05
    )
    assert list(getattr(ship, "reactor_s", ())) == [], (
        "the ledger never appears on a blocks=0 craft"
    )
    assert getattr(ship, "boiled_kg", 0.0) == 0.0
    assert getattr(ship, "zbo_draw_w_s", 0.0) == 0.0


# ---------------- (f) the gate: the whole branch is inert --------------------


def test_f_gate_off_whole_branch_is_inert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(f) GREEN anchor (18.7-S2 (f); canon 18.4/14.11): at VON_CRYO=0 the
    whole cascade branch is inert on the natural cascade scene -- a fresh
    1-block stack whose 28.24-year window WOULD kill the block at gate-on:
    the designed cryo menu equals the storable twin's verbatim (row for
    row, so no deaths key anywhere), the booking flies, the ledger never
    ages (the aging rides the gated drift branch -- the booking passes its
    window only under the gate), no block event fires and no cryo counter
    moves.  Green TODAY; must STAY green when the core lands."""
    monkeypatch.setattr(_cryo_mod, "CRYO", False)
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "F-1", ("LH2", "storable"), star=EPS, planet=EPS_P2,
        blocks=1,
    )
    twin = _designed(
        sim, "F-2", ("storable", "storable"), star=EPS, planet=EPS_P2,
        blocks=1,
    )
    assert list(ship.reactor_s) == [0.0]
    rows_l = {r["planet_id"]: r for r in sim.reachable_targets(ship)}
    rows_t = {r["planet_id"]: r for r in sim.reachable_targets(twin)}
    assert rows_l.keys() == rows_t.keys()
    for pid, row in rows_l.items():
        assert row == rows_t[pid], (
            f"gate off: the designed cryo row {pid} is the twin verbatim"
        )
        assert "block_deaths_n" not in row, (
            "no cascade key exists anywhere at gate off"
        )
        assert row["transit_drift_kg"] == 0.0
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == EPS_P3
    )
    assert parts["total_s"] > _THR, (
        "scene guard: the window would kill the block at gate-on"
    )
    q = sim._hop_transit_drift(
        ship, parts, sim.planet(EPS_P3), 0.0, sim._burn_throttle(ship, None)
    )
    assert q[1] == 0.0, "the gate short-circuits the quote before anything"
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, EPS_P3) is True, (
        "scene guard: the gate-off booking flies (the legacy wallet)"
    )
    assert list(ship.reactor_s) == [0.0], (
        "gate off: no aging -- the ledger is untouched even though the "
        "window outruns the block"
    )
    evs = sim.drain_events()
    assert not _of(evs, "REACTOR_BLOCK_FAILED"), (
        "gate off: no block event fires"
    )
    assert getattr(ship, "boiled_kg", 0.0) == 0.0
    assert getattr(ship, "zbo_draw_w_s", 0.0) == 0.0
    assert _of(evs, "SHIP_DEPARTED"), "scene guard: the departure receipt"
