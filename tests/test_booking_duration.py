"""N44-S2 (night 44): the RED-side test matrix of the "BOOKING DURATION"
batch -- the E-witness of night 42-(1): the booking-duration observability
of launch_plan (canon 15.4), pinned per the 15.5 N44-S2 list BEFORE the
core lands.

Contract source (authoritative, fixed BEFORE the core; commit 2b8e7ff):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 15.4 (the four additive
launch_plan keys, the stranded block's pair, the Russian note extension,
the VON_CRYO gate independence and the uniform/too_heavy byte-identity
fences) and THE PIN LIST 15.5 N44-S2 (a)-(g).  The core (the sim.py /
fleet.py key publications) is written IN PARALLEL by the main agent; this
matrix documents the CONTRACT and must fail against the current kernel
for the EXPECTED reasons (KeyError: the keys do not exist yet), never for
an ImportError of this file.

The doctrine the batch pins (section 15.4, one honest book per burn):

  - the pilot's plan must SHOW how long each booked burn will run
    (seconds).  An honest ion burn runs for decades and KILLS drive
    modules mid-burn: the modules bank the full impulsive duration, a
    module past its rated time dies during the burn -- the impulsive
    doctrine still delivers the delta-v but the drive lands dead.  Today
    the plan shows fuel and boil-off but NO duration: the design channel
    cannot route around a decade burn it cannot see.
  - `ascent_burn_s = dv_ticket * (final_mass + pool) / thrust_sur` -- the
    impulsive form t = dv*m0/F (the burn_time_s school) on the plan's OWN
    ticket numbers, class-C constant ignition mass.  The seq executor's
    per-phase real time is SHORTER when stages shed (the plan errs LONG
    -- the honest conservative direction; the matrix pins the direction
    via monotonicity, not the executor).
  - `return_burn_s` -- the same form on the RETURN (landing-here) ticket
    of the SAME strand verdict; ABSENT when the verdict's landing ticket
    is None (no return possible).
  - `hop_min_transit_s` -- the cheapest hop candidate's total transit
    seconds (the same calendar basis as the menu row's `years` field:
    hop_duration_s(dist_m, v, accel) for interstellar, parts["total_s"]
    for intra).
  - `hop_min_burn_s` -- that candidate's BOOKING burn seconds t_dep:
    dv * (dry + hold + fuel_dep) / thrust_eff_dep (interstellar banks
    dv = out AND back -- the decades-killer of ion stacks; intra books the
    same form on the Hohmann dv).  ABSENT when no hop candidate prices.
  - the ORBITING stranded block gains `hop_min_transit_s` /
    `hop_min_burn_s` from the SAME `_orbit_strand_state` verdict (the
    predicate carries `hop_transit_s` / `hop_burn_s` for its chosen min
    candidate -- one source).
  - the `note` strings are extended to explain the durations in Russian
    (self-describing observation; the AI prompt is NOT touched).
  - the keys publish at ANY VON_CRYO gate state (burn arithmetic, not
    cryo machinery) but ONLY on the designed path: uniform ships keep the
    byte-identical legacy block, and the too_heavy_to_lift refusal branch
    keeps its legacy block with NO duration keys at all.

The exact pinned API (the names the core must land; every new key is read
via plain dict subscript INSIDE the tests, so this file collects cleanly
against the pre-core kernel and each pin fails for its own expected
KeyError, never an ImportError):

  _launch_plan_block (LANDED, designed stacks -- ship.stage_families
    non-empty) += {ascent_burn_s, return_burn_s?, hop_min_transit_s?,
    hop_min_burn_s?}  -- raw seconds, NOT rounded (the closed forms are
    pinned at rel=1e-6, which a 0.1-s rounding of the ~342-s ascent number
    would break; the matrix's honest reading of "EXACT equal or within
    1e-6 relative");
  _orbit_strand_state verdict += {hop_transit_s, hop_burn_s} for its
    chosen min candidate;
  the ORBITING stranded block += {hop_min_transit_s, hop_min_burn_s}.

Honest red/green table (verified on the pre-core HEAD `2b8e7ff`, command:
`.venv/bin/python -m pytest tests/test_booking_duration.py -q` -- 8 tests,
3 passed, 5 failed, every failure for its expected reason):

    (a) GREEN -- test_a_uniform_launch_plan_keeps_the_legacy_key_set: a
                 uniform LANDED craft's launch_plan key set is EXACTLY
                 the legacy five {ascent_fuel_kg, return_fuel_kg,
                 hop_min_fuel_kg, would_strand, note} and the full block
                 is dict-identical at VON_CRYO=0 -- the anchor fence that
                 must STAY green when the core lands.
    (b) RED   -- test_b_designed_stack_carries_the_four_duration_keys:
                 KeyError: 'ascent_burn_s' (every scene guard passes --
                 the four-key world prices ascent, return AND the
                 whole-cluster intra hop -- but the keys are absent; the
                 monotonicity half and the note half live in the same
                 test and pass post-landing).
    (c) RED   -- test_c_plan_sees_the_ion_decade_killer: KeyError:
                 'hop_min_burn_s' -- the plan cannot SHOW the killer yet
                 (the hand walk prices 4.625e9 s of booked burn against
                 the ion family's 1.5e8 s remaining rating, on the
                 ion-alone firing set (0,)).
        GREEN -- test_c_execution_banks_the_decade_and_retires_modules:
                 the EXECUTION honesty is already landed: booking the
                 same hop banks exactly the closed-form seconds on the
                 firing ion modules, leaves the bus book untouched, and
                 both modules crossing the hard threshold emit
                 ENGINE_MODULE_FAILED -- the observability only EXPOSES
                 this; the module-death physics is NOT new.  Must STAY
                 green.
    (d) RED   -- test_d_stranded_block_carries_the_hop_durations:
                 KeyError: 'hop_min_transit_s' (the stranded block has
                 no duration pair yet; the episode itself opens today via
                 the honest predicate route -- every scene guard,
                 including the verdict's own hop_min_kg floor, is green).
    (e) GREEN -- test_e_too_heavy_refusal_keeps_its_legacy_block: the
                 too_heavy_to_lift refusal branch keeps exactly the five
                 legacy keys with None values and NO duration keys -- the
                 fence that must STAY green.
    (f) RED   -- test_f_no_return_ticket_omits_return_burn_s: KeyError:
                 'ascent_burn_s' (the ascent and hop guards pass and the
                 legacy block already admits return_fuel_kg=None -- the
                 landing-here ticket is None, the verdict's honest
                 landing_kg None -- so return_burn_s must be ABSENT).
    (g) RED   -- test_g_duration_keys_ignore_the_cryo_gate: KeyError:
                 'ascent_burn_s' at the gate-ON read (pre-core); post-
                 landing the four keys are IDENTICAL at VON_CRYO=1 and
                 VON_CRYO=0 and the full blocks are dict-equal.

Oracle discipline: every expected number is recomputed by THIS file from
the plan's own bases -- the ascent basis (ascent_burn_basis + the same
theta scaling the plan applies), the verdict's landing-here ticket, and
the hop walk (the menu's own landing-ticket mirror at the target +
book_cluster_burn) -- mirroring the kernel's calls argument-for-argument,
never re-deriving physics.  Scene constants (planet ids, tank shares,
hold) are fixture parameters; no wall clock, no sleeps, no RNG beyond the
seeded legacy universe the fixtures build.  All scenes run on the
battery-default LEGACY generation (conftest's VON_SOLAR_LEGACY=1); no
real_env fixture is needed.
"""

from __future__ import annotations

import pytest

import vnp_sim.engineering.cryo as _cryo_mod
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    ENGINE_FAIL_FRACTION,
    ENGINES,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
    surface_burn_ticket_seq_ignition,
)
from vnp_sim.universe.sim import (
    SimState,
    hop_cruise_ms,
    hop_duration_s,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)

# NOTE (RED discipline): no NEW kernel module lands with this batch -- the
# pinned surface is additive KEYS inside existing dicts (launch_plan, the
# strand verdict, the stranded block).  Every new key is read via plain
# dict subscript INSIDE the tests, so the file collects cleanly against the
# pre-core kernel and each pin fails for its own expected KeyError.

SEED = 42  # the battery-default legacy universe (the conftest default)
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"  # the ion family: 3.3 N/module, rated 1.5e8 s
CHEM = "chemical"
# The anchor world (the (a)/(e) scenes): sol-p1 of the legacy universe --
# the NTP cluster lifts from it, the chemical cluster honestly refuses.
ANCHOR_STAR = "sol"
ANCHOR_WORLD = "sol-p1"
# The four-key world (the (b)/(g) scenes): eps-eri-p2, the legacy system
# whose intra pair (p2 -> p3, 1.176 -> 1.203 AU) is the only cheap-enough
# Hohmann a plain NTP stack books -- hop_min prices on the WHOLE cluster.
FOUR_STAR = "eps-eri"
FOUR_WORLD = "eps-eri-p2"
FOUR_TARGET = "eps-eri-p3"
# The ion-decade scenes (the (c)/(d) pins): a xenon cruise stage over an
# NTP bus at sol-p1; the p1->p2 Hohmann (33.7 km/s total) books on the ion
# stage ALONE (the bus is deficit-dropped: its flow share of the mixture
# price exceeds any bus tank), so t = dv*m0/6.6 N is measured in CENTURIES
# against the ion family's 4.76-year rating.
KILLER_STAR = "sol"
KILLER_WORLD = "sol-p1"
KILLER_TARGET = "sol-p2"
# The no-return world (the (f) pin), N52/V-19 dated re-derivation: the
# fly book prices the RETURN from the POST-ASCENT state, so the branch
# "the landing ticket refuses while the ascent admits" needs the climb
# to burn a SMALL share of the ignition stack (TWR_post = TWR_full /
# (1 - burn_share) must stay under the descent bar 0.808). A pure-NTP
# stack burns ~49% of itself on any legacy world (the smallest landable
# v_orb is 1985 m/s: 1-exp(-3*1985/8720) = 0.49) -- the branch is
# physically unreachable there. The MIXED ladder (an ion cruise stage
# riding 95% of the climb pool at ue 41.1 km/s, the corpus's own C-1
# architecture) opens the window on small-v_orb worlds only
# (v_orb < ~2315 for the ion ue): alpha-cen-p2 (v_orb 1985, g 2.349) is
# the legacy universe's smallest landable v_orb. The measured scene
# (engines=10, tank 55-frac, shares 0.95/0.05, hold 2 Mt): TWR_full
# 0.6963 (mult 2.748 vs the class cap 3), pool 3.496 Mt (14.1% of the
# stack), TWR_post 0.7992 < 0.808 -- the descent program class REFUSES.
NORET_STAR = "alpha-cen"
NORET_WORLD = "alpha-cen-p2"
# The uniform legacy key set of the launch_plan block (night 40; the
# conditional transit_drift_kg of night 43 never fires for a uniform
# craft -- hop_drift is exactly 0.0, the key stays absent).
LEGACY_PLAN_KEYS = {
    "ascent_fuel_kg",
    "return_fuel_kg",
    "hop_min_fuel_kg",
    "would_strand",
    "note",
}


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


# ---------------- scene helpers (the honest channels only) ------------------


def _uniform_landed(sim: SimState, ship_id: str, star: str, planet: str):
    """A UNIFORM craft (no stage_families) LANDED with a full tank -- the
    legacy NTP cluster, the witness/anchor class of pin (a)."""
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    assert not ship.stage_families, "scene guard: the uniform spawn"
    ship.state = "LANDED"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    return ship


def _designed(
    sim: SimState,
    ship_id: str,
    star: str,
    planet: str,
    kinds: tuple[str, ...],
    fams: tuple[str, ...],
    *,
    fuel_frac: float = 3.0,
    shares: tuple[float, ...] = (0.6, 0.4),
    hold_frac: float = 1.0,
    engines: int = 2,
    state: str = "LANDED",
):
    """A DESIGNED stack through the genome DESIGN channel (the B-5 field
    the spawn mirrors into stage_structs -- the test_cryo_drift idiom),
    every tank filled to its own cap, per-stage stocks synced into the
    pool."""
    n = len(kinds)
    genome = Genome(
        engine_name=fams[0],
        stages=n,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=hold_frac,
        engines=engines,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(shares),
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=0,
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
    `bus_floor` (the test_cryo_drift `_set_pool` idiom: white-box state
    the test owns, the same struct fields the builder writes)."""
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


# ------- the hand oracles: the plan's own bases, argument-for-argument ------
# These are NOT new physics: they MIRROR the kernel's calls with the same
# arguments the plan / the verdict / the booking pass (sim.py
# _launch_plan_block, fleet.py _orbit_strand_state, travel_to_planet's
# t_dep), so the pins below compare the published keys against the exact
# closed forms the core must land.


def _hand_ascent_s(sim: SimState, ship) -> tuple[float | None, tuple | None]:
    """ascent_burn_s: dv_ticket * (final + pool) / thrust_sur on the plan's
    own seq ticket (the same ascent basis and theta scaling the plan's
    LANDED branch applies).  (None, None) when the ascent refuses."""
    planet = sim._ship_planet(ship)
    theta_lp = sim._burn_throttle(ship, ship.bus_stage_index)
    basis = ship.ascent_burn_basis()
    if basis is None:
        return None, None  # the uniform path -- not this matrix's form
    thrust_lift, j_lift, ue_seq, fracs = basis
    if theta_lp < 1.0 and ship.stage_family_electric(j_lift):
        thrust_lift *= theta_lp
    # N51 (V-19): the FLY form -- the plan prices the REAL ignition stack
    # (dry + hold + the whole tank) and the seconds ride the same m0.
    ticket = surface_burn_ticket_seq_ignition(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg,
        low_orbit_speed_ms(planet),
        thrust_lift,
        surface_gravity_ms2(planet),
        ue_seq,
        fracs,
        phase="ascent",
    )
    if ticket is None:
        return None, None
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    return ticket[0] * m0 / thrust_lift, ticket


def _hand_return_s(
    sim: SimState, ship, asc_ticket: tuple | None = None
) -> float | None:
    """return_burn_s: the same impulsive form on the verdict's RETURN
    (landing-here) ticket -- the can_land branch's own basis (the bus
    stage's params at the LOCAL theta).  None = landing_kg is None."""
    planet = sim._ship_planet(ship)
    if not planet.landable:
        return None
    theta_land = sim._burn_throttle(ship, ship.bus_stage_index)
    if theta_land <= 0.0:
        return None
    ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
    if theta_land < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
        thrust_sur *= theta_land
    # N51 (V-19, dated -- the post-state basis): the RETURN program is
    # priced from the POST-ASCENT state (the kernel's plan invokes its
    # verdict with the post-climb levels); the ascent ticket comes as the
    # explicit `asc_ticket` argument -- None prices the CURRENT state.
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    if asc_ticket is not None:
        _leak = sim._leak_kg(ship, asc_ticket[1])
        fuel_post, _bus_post = sim._post_ascent_levels(ship, asc_ticket[1], _leak)
        m0 = ship.dry_kg + ship.hold_kg + max(0.0, fuel_post)
    ticket = surface_burn_ticket_ignition(
        m0,
        low_orbit_speed_ms(planet),
        thrust_sur,
        surface_gravity_ms2(planet),
        ue_sur,
        stages_sur,
        phase="landing",
    )
    if ticket is None:
        return None
    return ticket[0] * m0 / thrust_sur


def _hand_hop_min(sim: SimState, ship) -> tuple | None:
    """(price, planet_id, transit_s, burn_s, fire, fuel_dep, thrust_eff)
    of the verdict's OWN min candidate -- the menu's landing-ticket mirror
    at the target plus book_cluster_burn, the same walk
    fleet._orbit_strand_state runs (price == the hop_min_kg floor)."""
    from vnp_sim.engineering.fleet_design import local_flux_w_m2

    theta = sim._burn_throttle(ship, None)
    dry_hold = ship.dry_kg + ship.hold_kg
    best: tuple | None = None
    for parts in sim._hop_candidates(ship):
        tgt = sim.planet(parts["planet_id"])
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
        landing_ticket = surface_burn_ticket(
            dry_hold,
            low_orbit_speed_ms(tgt),
            m_thrust,
            surface_gravity_ms2(tgt),
            m_ue,
            m_stages,
            phase="landing",
        )
        if landing_ticket is None:
            continue  # land_ok=False: the walk skips the row
        # N51 (V-19): the FLY book -- the booking prices the REAL ignition
        # stack (parts["ignition_kg"]), the transit and burn seconds ride
        # the same m0 (the menu's own basis post-V-19).
        booking = ship.book_cluster_burn(
            parts["ignition_kg"], parts["dv_ms"], theta
        )
        if booking is None:
            continue  # no honest price: the floor keeps the survivors
        fire, fuel_dep, _ue, thrust_eff, _dem = booking
        price = (fuel_dep + landing_ticket[1]) * (1.0 + ship.tank_leak_frac)
        if parts["interstellar"]:
            v = hop_cruise_ms(
                parts["dep_star_id"], tgt.star_id, ship.engine_name
            )
            accel = ship.burn_eff_thrust_n(None, theta) / parts["ignition_kg"]
            transit = hop_duration_s(parts["dist_m"], v, accel)
        else:
            transit = parts["total_s"]
        burn = parts["dv_ms"] * parts["ignition_kg"] / thrust_eff
        if best is None or price < best[0]:
            best = (
                price, parts["planet_id"], transit, burn, fire, fuel_dep,
                thrust_eff,
            )
    return best


def _plan(sim: SimState, ship) -> dict:
    """The LANDED launch_plan block of the ship observation (night 40)."""
    obs = sim._bot_observation(ship)
    plan = obs["ship"]["launch_plan"]
    assert isinstance(plan, dict), "scene guard: the LANDED plan block"
    return plan


# ---------------- (a) uniform byte-identity, both gate states --------------


def test_a_uniform_launch_plan_keeps_the_legacy_key_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) GREEN anchor (15.4 / 15.5 (a)): a UNIFORM craft's launch_plan
    block carries EXACTLY the legacy five keys -- no duration keys, no
    cryo keys -- and the full block is dict-identical with the cryo gate
    OFF.  This is green TODAY and must STAY green when the core lands
    (the uniform fleet never publishes anything new: the anchor fence)."""
    sim = SimState.create(SEED)
    ship = _uniform_landed(sim, "A-U1", ANCHOR_STAR, ANCHOR_WORLD)
    plan = _plan(sim, ship)
    assert set(plan) == LEGACY_PLAN_KEYS, (
        "the uniform block is byte-identical: no new keys at all"
    )
    assert plan["ascent_fuel_kg"] is not None, (
        "scene guard: the anchor world admits the uniform ascent"
    )
    assert plan["return_fuel_kg"] is not None
    legacy_plan = dict(plan)
    # the gate-off twin: the uniform block ignores the cryo gate entirely
    monkeypatch.setattr(_cryo_mod, "CRYO", False)
    plan_off = _plan(sim, ship)
    assert plan_off == legacy_plan, (
        "a uniform craft's plan is gate-invariant verbatim"
    )


# ---------------- (b) designed 4 keys: the closed forms ----------------------


def test_b_designed_stack_carries_the_four_duration_keys() -> None:
    """(b) RED (15.5 (b)): a DESIGNED stack that can lift from the LANDED
    scene publishes all four duration keys, each EXACTLY the closed form
    on the plan's own bases (the seq ticket, the verdict's landing-here
    ticket, the verdict's min-candidate walk -- mirrored
    argument-for-argument); a heavier stack (the honest pool handle: the
    hold the tickets price at) makes every burn LONGER; and the note
    explains the durations by naming them."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "B-1", FOUR_STAR, FOUR_WORLD, ("storable", "storable"),
        # N51 (V-19, dated): the honest climb prices the REAL tank (the
        # whole 3.0-frac tank rides the ladder) -- the 2-engine design
        # honestly cannot lift it; the fixture grows the cluster.
        (NTP, NTP), fuel_frac=3.0, shares=(0.6, 0.4), engines=6,
    )
    asc_s, asc_ticket = _hand_ascent_s(sim, ship)
    ret_s = _hand_return_s(sim, ship, asc_ticket)
    best = _hand_hop_min(sim, ship)
    # scene guards: this stack prices EVERY leg (the whole-cluster booking)
    assert asc_s is not None and asc_ticket is not None, (
        "scene guard: the anchor stack lifts from eps-eri-p2"
    )
    assert ret_s is not None, "scene guard: the landing-here ticket exists"
    assert best is not None and best[1] == FOUR_TARGET, (
        "scene guard: the intra pair is the cheapest hop"
    )
    assert best[4] == (0, 1), (
        "scene guard: the normal-stack booking fires the WHOLE cluster"
    )
    plan = _plan(sim, ship)
    assert plan["ascent_fuel_kg"] is not None  # the ascent publishes today
    # the four keys, each the closed form on the plan's own numbers
    assert plan["ascent_burn_s"] == pytest.approx(asc_s, rel=1e-6), (  # RED
        "ascent_burn_s = dv_ticket * (final + pool) / thrust_sur"
    )
    assert plan["return_burn_s"] == pytest.approx(ret_s, rel=1e-6), (
        "return_burn_s: the same form on the landing-here ticket"
    )
    assert plan["hop_min_transit_s"] == pytest.approx(best[2], rel=1e-6), (
        "hop_min_transit_s: the min candidate's menu calendar"
    )
    assert plan["hop_min_burn_s"] == pytest.approx(best[3], rel=1e-6), (
        "hop_min_burn_s: the min candidate's booking t_dep"
    )
    # the self-describing note names the duration keys (canon 15.4)
    assert "ascent_burn_s" in plan["note"]
    assert "hop_min_burn_s" in plan["note"]
    # the honest semantic: a heavier stack -> LONGER seconds (the class-C
    # direction -- the plan errs long, never short).  The handle the test
    # owns is the hold the tickets price at (dry + hold is the ignition
    # side of every form above).
    ship.hold_kg = 20_000.0
    plan_heavy = _plan(sim, ship)
    assert plan_heavy["ascent_burn_s"] > plan["ascent_burn_s"], (
        "a heavier pool buys a longer ascent"
    )
    assert plan_heavy["return_burn_s"] > plan["return_burn_s"]
    assert plan_heavy["hop_min_burn_s"] > plan["hop_min_burn_s"]
    assert plan_heavy["hop_min_transit_s"] == plan["hop_min_transit_s"], (
        "the transit calendar does not depend on the stack mass"
    )
    ship.hold_kg = 0.0


# ---------------- (c) the ion-decade killer -----------------------------------


def test_c_plan_sees_the_ion_decade_killer() -> None:
    """(c) RED (15.5 (c), the plan-visibility half): a DESIGNED ion stack
    (xenon cruise over an NTP bus) whose CHEAPEST hop books on the ion
    stage ALONE (the bus is deficit-dropped from the 33.7 km/s intra
    ticket) publishes hop_min_burn_s far past the firing modules'
    remaining rated time -- the plan SEES the killer the execution will
    bank: 4.625e9 booked seconds against the ion family's 1.5e8 s
    remaining rating (a 146-year burn on a 4.76-year drive)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "C-1", KILLER_STAR, KILLER_WORLD, ("xenon", "storable"),
        # N51 (V-19, dated): the honest climb prices the REAL tank (the
        # whole 8.0-frac tank rides the ladder) -- the 2-module cluster
        # honestly cannot lift it; the fixture grows the bus cluster to
        # 12 modules. The killer (the ION burn seconds vs the rating)
        # is intact -- the m0-form books MORE seconds than the legacy.
        (ION, NTP), fuel_frac=8.0, shares=(0.8, 0.2), engines=12,
    )
    assert ship.tank_leak_frac == 0.0, "scene guard: a sealed stack"
    best = _hand_hop_min(sim, ship)
    # N51 (V-19, dated note): with the honest 12-module cluster the scene
    # KEEPS its original shape -- the intra pair stays the cheapest row
    # and the bus still drops from the 33.7 km/s ticket (its flow share
    # exceeds the 0.2 tank share); the honest m0-form only moves the
    # NUMBERS (the price and the burn seconds both grow with the real
    # tank riding).
    assert best is not None and best[1] == KILLER_TARGET, (
        "scene guard: the cheapest hop is the intra pair"
    )
    assert best[4] == (0,), (
        "scene guard: the booking fires the ION stage alone -- the bus "
        "tank cannot cover its flow share of the mixture price"
    )
    plan = _plan(sim, ship)
    assert plan["ascent_fuel_kg"] is not None, (
        "scene guard: the NTP bus lifts the stack (no too_heavy refusal)"
    )
    # the firing modules' remaining rated time (the catalog's own number
    # minus what the ledger already banked -- a fresh spawn banks nothing)
    rated_s = ENGINES[ION].rated_burn_s
    banked_s = max(ship._stage_ledger(0))
    remaining_s = rated_s - banked_s
    assert remaining_s == pytest.approx(rated_s), "scene guard: fresh drive"
    # the killer: the published burn seconds exceed the remaining rating
    burn_s = plan["hop_min_burn_s"]  # RED pre-core: KeyError
    assert burn_s == pytest.approx(best[3], rel=1e-6), (
        "the plan quotes the booking's own closed form"
    )
    assert plan["hop_min_transit_s"] == pytest.approx(best[2], rel=1e-6)
    assert burn_s > remaining_s, (
        "THE KILLER: the booked burn outlives the firing modules' rating"
    )
    assert burn_s > ENGINE_FAIL_FRACTION * rated_s, (
        "and past the hard-fail threshold: the modules die mid-burn"
    )


def test_c_execution_banks_the_decade_and_retires_modules() -> None:
    """(c) GREEN anchor (15.5 (c), the execution half -- ALREADY LANDED):
    booking that very hop banks EXACTLY the closed-form seconds on the
    FIRING modules' ledger, the bus book stays untouched, and the modules
    crossing the hard threshold emit ENGINE_MODULE_FAILED -- the impulsive
    doctrine still delivers the delta-v, the drive lands dead.  The
    module-death-during-burn is NOT new physics; the (c) plan key only
    EXPOSES it.  This is green TODAY and must STAY green."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "C-X", KILLER_STAR, KILLER_WORLD, ("xenon", "storable"),
        # N51 (V-19, dated): the C-1 honest scene -- see the C-1 note.
        (ION, NTP), fuel_frac=8.0, shares=(0.8, 0.2), engines=12,
        state="ORBITING",
    )
    best = _hand_hop_min(sim, ship)
    assert best is not None and best[1] == KILLER_TARGET, (
        "scene guard: the same cheapest hop prices in orbit"
    )
    # the booking's own t_dep: the same burn_time_s form travel_to_planet
    # banks (dv * m0 / F over the firing set -- mirrored exactly)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == KILLER_TARGET
    )
    # N51 (V-19): the booking's t_dep rides the REAL ignition stack (the
    # whole tank at ignition -- the same m0 the execution banks).
    t_exp = parts["dv_ms"] * parts["ignition_kg"] / best[6]
    pre_ion = list(ship._stage_ledger(0))
    pre_bus = list(ship._stage_ledger(1))
    assert all(s == 0.0 for s in pre_ion), "scene guard: a fresh drive"
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, KILLER_TARGET) is True
    assert ship.state == "TRANSIT"
    # the firing modules' ledger grows by the BOOKED seconds (class-C: the
    # full impulsive duration on every firing module)
    post_ion = ship._stage_ledger(0)
    assert len(post_ion) == len(pre_ion)
    for i, pre in enumerate(pre_ion):
        assert post_ion[i] == pytest.approx(pre + t_exp, rel=1e-9), (
            f"ion module {i}: the booking banks the full duration"
        )
    # the bus stage did not fire (deficit-dropped): its book is untouched
    assert ship._stage_ledger(1) == pre_bus, (
        "a dropped stage banks no hours"
    )
    # a module past the threshold is DEAD for the next burn -- and the
    # crossing is ANNOUNCED (the existing honesty the plan will expose);
    # the hop still flew (the impulsive doctrine delivered the delta-v)
    assert ship._stage_alive_n(0) == 0, "the ion drive banked itself dead"
    events = sim.drain_events()  # ONE drain: everything the booking emitted
    fails = _of(events, "ENGINE_MODULE_FAILED")
    # N51 (V-19, dated): the honest fixture flies a 12-module ion cluster
    # (the 2-module stack cannot lift its real tank) -- ALL twelve cross.
    assert len(fails) == 12, "every ion module crossed the hard threshold"
    assert {e["module_idx"] for e in fails} == set(range(12))
    assert all(e["stage"] == 0 for e in fails)
    assert all(
        e["hours"] == pytest.approx(round(t_exp / 3600.0, 2))
        for e in fails
    )
    assert _of(events, "SHIP_DEPARTED"), (
        "scene guard: the hop flew despite the dead drive"
    )


# ---------------- (d) the stranded block -------------------------------------


def test_d_stranded_block_carries_the_hop_durations() -> None:
    """(d) RED (15.5 (d)): a DESIGNED ORBITING stack opened as stranded by
    the honest predicate route (the pool's bus share cannot carry the
    landing reserve, so can_hop and can_land both fail -- the
    test_orbit_strand precedent, no hand-set stranded_tick) publishes
    hop_min_transit_s / hop_min_burn_s in its stranded block when the
    verdict still PRICES a hop floor; the values are the verdict's own
    min-candidate numbers (one source) recomputed via the menu's own
    basis, and the block keeps its legacy keys verbatim."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "D-1", KILLER_STAR, KILLER_WORLD, ("xenon", "storable"),
        (ION, NTP), fuel_frac=8.0, shares=(0.8, 0.2), state="ORBITING",
    )
    # a pool whose ion tank still covers the booking's flow share but
    # whose bus tank cannot carry ANY landing reserve: the floor prices,
    # the program does not -- the honest strand
    _set_pool(ship, 700_000.0, 5_000.0)
    verdict = sim._orbit_strand_state(ship)
    best = _hand_hop_min(sim, ship)
    assert best is not None, "scene guard: a hop candidate still prices"
    assert verdict["hop_min_kg"] is not None, (
        "scene guard: the verdict carries the floor"
    )
    assert verdict["hop_min_kg"] == pytest.approx(best[0], rel=1e-9)
    assert verdict["stranded"] is True, "scene guard: the craft is stranded"
    # the honest predicate route opens the episode (the pin (g) precedent)
    sim.tick = 2_000
    sim.drain_events()
    sim._check_fleet_mortality()
    assert ship.stranded_tick == 2_000
    assert _of(sim.drain_events(), "SHIP_STRANDED"), (
        "scene guard: the episode opened"
    )
    # INTEGRATION (main agent, night 44): the hand oracle must be re-run at
    # the OBSERVATION tick -- the intra Hohmann calendar (the departure
    # window's wait) is a function of the CURRENT tick, and the block below
    # is read at tick 2_000 while the first `best` was priced at tick 0
    # (the subagent's first draft compared two honest numbers from two
    # different windows; the verdict/one-source asserts below are the
    # tick-consistent proof, this recompute keeps the hand oracle honest).
    best = _hand_hop_min(sim, ship)
    assert best is not None, "scene guard: the floor still prices at 2_000"
    obs = sim._bot_observation(ship)
    block = obs["ship"]["stranded"]
    # the legacy keys stay verbatim (additive-only)
    assert set(block) >= {
        "since_tick", "deadline_tick", "years_left", "landing_kg",
        "hop_min_kg", "refine_ready_kg", "note",
    }
    # the duration pair: the verdict's OWN min-candidate numbers
    assert block["hop_min_transit_s"] == pytest.approx(  # RED pre-core
        best[2], rel=1e-6
    )
    assert block["hop_min_burn_s"] == pytest.approx(best[3], rel=1e-6)
    verdict2 = sim._orbit_strand_state(ship)
    assert block["hop_min_transit_s"] == verdict2["hop_transit_s"], (
        "ONE source: the block mirrors the predicate's own numbers"
    )
    assert block["hop_min_burn_s"] == verdict2["hop_burn_s"]
    assert "hop_min_burn_s" in block["note"], (
        "the strand explanation names the duration it is dying of"
    )


# ---------------- (e) the too_heavy refusal fence ----------------------------


def test_e_too_heavy_refusal_keeps_its_legacy_block() -> None:
    """(e) GREEN anchor (15.5 (e)): a DESIGNED stack too heavy to lift
    (the chemical cluster cannot climb from the anchor world -- the
    honest Meshchersky refusal) keeps the too_heavy_to_lift branch
    verbatim: the five legacy keys, None prices, would_strand=True, and
    NO duration keys at all.  Green TODAY; must STAY green."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "E-1", ANCHOR_STAR, ANCHOR_WORLD, ("storable", "storable"),
        (CHEM, CHEM), fuel_frac=3.0, shares=(0.6, 0.4),
    )
    plan = _plan(sim, ship)
    assert set(plan) == LEGACY_PLAN_KEYS, (
        "the refusal branch keeps exactly the legacy keys"
    )
    assert plan["ascent_fuel_kg"] is None, "scene guard: too heavy to lift"
    assert plan["return_fuel_kg"] is None
    assert plan["hop_min_fuel_kg"] is None
    assert plan["would_strand"] is True
    assert "too_heavy_to_lift" in plan["note"]
    for key in (
        "ascent_burn_s", "return_burn_s", "hop_min_transit_s",
        "hop_min_burn_s",
    ):
        assert key not in plan, (
            f"the refusal branch publishes no duration key ({key})"
        )


# ---------------- (f) no return ticket ---------------------------------------


def test_f_no_return_ticket_omits_return_burn_s() -> None:
    """(f) (15.5 (f), the N52/V-19 dated re-derivation): a DESIGNED stack
    whose landing-here ticket is None (the verdict's landing_kg None --
    the POST-ASCENT state cannot arrest the fall: the climb burned 14%
    of the stack, yet the post-ascent TWR 0.799 stays under the descent
    bar 0.808 at alpha-cen-p2) publishes ascent_burn_s and the hop keys
    but NOT return_burn_s: there is no return to time.

    N52 (V-19 reconciliation): the pre-V-19 scene (procyon-p4, a
    tank-independent LOAD-form landing fixed point) priced the return
    from dry+hold and "diverged" on the hold alone; the fly book prices
    the state it is asked about -- the post-ascent tank rides the
    descent -- and on every pure-NTP legacy world the climb burns
    ~49% of the stack, more than doubling the post-ascent TWR past the
    descent bar: the branch did not exist in the old scene's physics.
    The honest scene rides the mixed ladder (the ion cruise carrying
    95% of the climb pool at ue 41.1 km/s -- the C-1 architecture),
    measured on the kernel's own books (scripts/n52_f_band_probe.py,
    the engines x fuel_frac band map)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "F-1", NORET_STAR, NORET_WORLD, ("storable", "storable"),
        # N52 (V-19, dated): the honest no-return band -- the ion cruise
        # (95% of the tank) carries the climb pool at ue 41.1 km/s, the
        # NTP bus (5%) prices the liftoff thrust: 10 modules put the
        # full-stack TWR at 0.696 (mult 2.748, inside the ascent class
        # cap 3) while the post-ascent TWR 0.7992 sits under the descent
        # bar 0.808 -- the verdict's landing ticket from the POST-ASCENT
        # state honestly refuses. The inter row books on the ion stage
        # ALONE (the NTP bus is deficit-dropped: its flow share dwarfs
        # its 5% tank), fire == (0,).
        (ION, NTP), fuel_frac=55.0, shares=(0.95, 0.05), hold_frac=40.0,
        engines=10,
    )
    ship.hold_kg = 2_000_000.0
    assert ship.hold_kg <= ship.hold_cap_kg, "scene guard: honest hold"
    asc_s, asc_ticket = _hand_ascent_s(sim, ship)
    ret_s = _hand_return_s(sim, ship, asc_ticket)
    best = _hand_hop_min(sim, ship)
    assert asc_s is not None and asc_ticket is not None, (
        "scene guard: the ascent ticket still admits this stack"
    )
    assert ret_s is None, (
        "scene guard: the landing-here program cannot arrest the fall"
    )
    assert best is not None, (
        "scene guard: a hop candidate still prices (an interstellar row)"
    )
    assert best[4] == (0,), (
        "scene guard: the cruise stage carries the row alone (the bus is "
        "deficit-dropped from the interstellar ticket)"
    )
    plan = _plan(sim, ship)
    assert plan["ascent_fuel_kg"] is not None
    assert plan["return_fuel_kg"] is None, (
        "the legacy block already admits: no landing-here ticket"
    )
    assert plan["hop_min_fuel_kg"] is not None
    assert plan["ascent_burn_s"] == pytest.approx(asc_s, rel=1e-6)
    assert "return_burn_s" not in plan, (
        "no return ticket -> no return duration"
    )
    assert plan["hop_min_transit_s"] == pytest.approx(best[2], rel=1e-6)
    assert plan["hop_min_burn_s"] == pytest.approx(best[3], rel=1e-6)


# ---------------- (g) gate independence --------------------------------------


def test_g_duration_keys_ignore_the_cryo_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(g) RED (15.5 (g)): the designed stack's four duration keys are
    IDENTICAL at VON_CRYO=1 and VON_CRYO=0 -- burn arithmetic ignores the
    cryo gate -- and the full plan blocks are dict-equal across the gate.
    The witness is the storable designed stack of pin (b): its transit
    drift is exactly 0.0 in both gate states, so even the min-candidate
    CHOICE is gate-invariant (the honest minimal reading -- the pinned
    forms are pure burn arithmetic; the note extension is the same string
    at both gates)."""
    sim = SimState.create(SEED)
    ship = _designed(
        sim, "G-1", FOUR_STAR, FOUR_WORLD, ("storable", "storable"),
        # N51 (V-19, dated): the pin-(b) honest cluster (the 2-module
        # stack is honestly unliftable from the full 3.0-frac tank).
        (NTP, NTP), fuel_frac=3.0, shares=(0.6, 0.4), engines=6,
    )
    plan_on = _plan(sim, ship)
    asc_s, _ticket = _hand_ascent_s(sim, ship)
    best = _hand_hop_min(sim, ship)
    assert asc_s is not None and best is not None, "scene guards"
    assert plan_on["ascent_burn_s"] == pytest.approx(  # RED pre-core
        asc_s, rel=1e-6
    )
    monkeypatch.setattr(_cryo_mod, "CRYO", False)
    plan_off = _plan(sim, ship)
    for key in (
        "ascent_burn_s", "return_burn_s", "hop_min_transit_s",
        "hop_min_burn_s",
    ):
        assert plan_off[key] == plan_on[key], (
            f"{key} is gate-invariant (burn arithmetic, not cryo)"
        )
    assert plan_off == plan_on, (
        "the whole designed block ignores the cryo gate"
    )
