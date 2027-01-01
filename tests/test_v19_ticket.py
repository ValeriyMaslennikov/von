"""N51/N52 (V-19, canon 23.4): the pin matrix of the m0-IGNITION DOCTRINE.

The contract was registered BEFORE the kernel (canon 23, commit 50fbb9a)
and the kernel landed in night 51 (commit 202531a). This matrix is the
acceptance ledger: every pin (a)-(l) of canon 23.4 re-expressed on the
kernel's own books, every scene MEASURED before pinning
(scripts/n52_v19_matrix_probe.py -- the night-51 A2 precedent: the
contract's own demo numbers were artifacts, so no pin here trusts prose).

THE DOCTRINE (canon 23.1): every FLY ticket prices the burn from the REAL
ignition stack m0 = dry + hold + T (T = the FULL tank content at ignition,
all stages, firing or not); p = m0*(1-exp(-dv/ue_eff)); the surviving tank
T-p rides the maneuver as mass instead of accelerating for free. The
THRESHOLD sites keep the load-form corners (the corner lemma, pin (g)).

THE DATED CORRECTION of pin (b)'s T=0 clause (canon 23.4 v1): "T = 0 ->
byte-identity with legacy" is WRONG as written. MEASURED: the m0 form at an
empty tank answers the FLY question from the empty-tank stack (the pool
itself rides: pool* = S(m0 - pool*) = 77,114.45 kg at dry_hold 254 t, dv
5521.2, ue 8720, n=3), NOT the legacy LOAD question (S(m0) = 110,733.02 kg
-- the pool that ENDS at dry+hold); the two forms are different questions
and differ by the riding credit at T=0 (ratio 0.6964). What IS
byte-identical under V-19: the THRESHOLD sites' own numbers (Ship.staged_
fuel, the load-form surface tickets, the menu's landing rows -- the corner
lemma, pinned green by the travel/staged suites) and the kernel finding
that a caller with NO tank keeps the old primitive. The T=0 clause of the
canon is superseded by this record (the night-50 party-D precedent:
history untouched, the record dated).

The scenes: the witness probe-01 stack (dry 254 t) and the legacy seed-42
universe (the battery default). No real_env needed.

Usage: .venv/bin/python -m pytest tests/test_v19_ticket.py -q
"""

from __future__ import annotations

import math

import pytest

import vnp_sim.universe.sim as simmod
from vnp_sim.units.my_bot import MIN_FUEL_KG, Bot
from vnp_sim.universe.propulsion import (
    ENGINES,
    fuel_for_dv,
    ignition_burn_kg,
    reserve_surface_kg,
    seq_burn_from_ignition,
    staged_burn_from_ignition,
    staged_delta_v_seq_kms,
    staged_fuel_for_dv,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
)
from vnp_sim.universe.sim import (
    SimState,
    hop_cruise_ms,
    hop_duration_s,
)


@pytest.fixture(autouse=True)
def _corpus_idiom_warp():
    """The corpus idiom (no decide loops) -- set FOR THIS MODULE'S OWN
    tests and RESTORED after (the night-68/73 interaction-bug class: a
    bare module-level flip leaked into every battery sharing the pytest
    process; caught in the night-74 chunk-5 composition by the GEO-C3
    natural-mission battery, whose autonomous campaign legitimately
    depends on the shipped decide-rounds value)."""
    saved = simmod.WARP_MAX_DECIDE_ROUNDS
    simmod.WARP_MAX_DECIDE_ROUNDS = 4
    yield
    simmod.WARP_MAX_DECIDE_ROUNDS = saved

SEED = 42
NTP = "nuclear-thermal"
ION = "electric-ion"
UE_NTP = ENGINES[NTP].exhaust_velocity_ms  # 8720 m/s
UE_ION = ENGINES[ION].exhaust_velocity_ms  # 41100 m/s
# the witness probe-01 dry+hold (canon 23.2's own reference stack)
DRY_HOLD = 254_000.0
# the witness hop: procyon-p4's honest dv (canon 23.2, probe-01)
DV_WIT = 5_521.2
# the Earth anchor pair (canon 23.2's launch/landing demos): sol-p1's
# legacy numbers pin the surface pair on the measured g/v_orb class
V_ORB_EARTH = 7_616.8
G_EARTH = 9.821
THRUST_2MOD = ENGINES[NTP].thrust_n * 2  # the witness 2-module cluster


# ---------------- (a) the explicit form is the m1 twin ------------------------


def test_pin_a_explicit_form_is_the_m1_twin() -> None:
    """(a): p = m0*(1-exp(-dv/ue)) == fuel_for_dv(m0*exp(-dv/ue), dv, ue) on
    the grid -- the algebraic identity, float-stable in both directions
    (measured worst rel 1.9e-16 across the hot/cold grid; the tolerance
    documents the 1-ulp class of the exp/expm1 pair, not slack)."""
    worst = 0.0
    for dv in (1.0, 100.0, 1_000.0, DV_WIT, 8_394.1, 21_000.0):
        for m0 in (DRY_HOLD, 1e6, 24.9e6, 1.0):
            p = ignition_burn_kg(m0, dv, UE_NTP)
            twin = fuel_for_dv(m0 * math.exp(-dv / UE_NTP), dv, UE_NTP)
            rel = abs(p - twin) / abs(p) if p else 0.0
            worst = max(worst, rel)
            assert p == pytest.approx(twin, rel=1e-12)
    assert worst <= 2e-16, "the measured 1-ulp class, dated"
    # the degenerate gates (the docstring's own contract)
    assert ignition_burn_kg(DRY_HOLD, 0.0, UE_NTP) == 0.0
    assert ignition_burn_kg(0.0, DV_WIT, UE_NTP) == 0.0
    assert ignition_burn_kg(DRY_HOLD, DV_WIT, 0.0) == math.inf
    assert ignition_burn_kg(DRY_HOLD, -1.0, UE_NTP) == 0.0


# ---------------- (b)/(c) monotonicity, the fixed point, n=1 ------------------


def test_pin_b_p_is_strictly_monotone_in_the_riding_tank() -> None:
    """(b): p strictly grows with T on every book (the uniform staged F2,
    the designed seq ladder F3, the surface ticket F3): every kilogram of
    tank rides the ignition stack and grows the burn. THE DATED CORRECTION
    (the module docstring): the canon v1 claim "T=0 -> byte-identity with
    legacy" is superseded -- the m0 form at T=0 is the FLY question from
    the empty-tank stack (pool* = S(m0-pool*)), never the load question;
    the legacy numbers survive at the THRESHOLD sites (pin (g) proves the
    ONE number where the two books meet)."""
    prev = None
    for tank in (0.0, 1e3, 1e4, 1e5, 1e6, 1e7):
        p = staged_burn_from_ignition(
            DRY_HOLD + tank, DV_WIT, UE_NTP, 3
        )
        if prev is not None:
            assert p > prev, "strictly monotone in the riding tank"
        prev = p
    # the designed seq ladder: same law
    ue_seq = (UE_NTP, UE_ION)
    fracs = (0.05, 0.95)
    prev = None
    for tank in (0.0, 1e5, 1e6, 5e6):
        p = seq_burn_from_ignition(
            DRY_HOLD + tank, DV_WIT, ue_seq, fracs, (True, True)
        )
        if prev is not None:
            assert p > prev
        prev = p
    # the surface ticket: dv_req grows with T (the TWR effect) -- pin (e)
    # pins the numbers; here the fuel side's monotonicity
    prev = None
    for tank in (0.0, 1e5, 5e5, 1e6):
        tk = surface_burn_ticket_ignition(
            DRY_HOLD + tank, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
            phase="ascent",
        )
        assert tk is not None, "scene guard: the TWR bar admits these tanks"
        if prev is not None:
            assert tk[1] > prev
        prev = tk[1]


def test_pin_c_the_f2_fixed_point_and_the_n1_collapse() -> None:
    """(c): the F2 bisection's answer IS the fixed point -- the pool
    satisfies pool = S(m0 - pool) to bisection precision (the forward
    staged model from the riding final mass EXACTLY reproduces the pool),
    and stages=1 collapses to F1 bit-identically (measured)."""
    m0 = DRY_HOLD + 1e6
    p = staged_burn_from_ignition(m0, DV_WIT, UE_NTP, 3)
    # the fixed-point property: S(m0 - p) == p (the self-consistent ride)
    s = staged_fuel_for_dv(m0 - p, DV_WIT, UE_NTP, 3)
    assert s == pytest.approx(p, rel=1e-9), "the pool is the fixed point"
    # the legacy divergence guard the bisection replaced: the naive
    # iteration of the DECREASING n=1 map oscillates when |g'| = e^x - 1 > 1,
    # i.e. dv/ue > ln 2 (canon 23.2's own v2 finding) -- pinned as the
    # map's property on a deep-band burn (x = 21000/8720 = 2.41; the
    # witness hop x = 0.63 is inside the convergent band, the honest note)
    x_deep = 21_000.0 / UE_NTP
    assert x_deep > math.log(2.0) > DV_WIT / UE_NTP, (
        "the guard's band: the inter dv is divergent, the witness hop is not"
    )
    # n=1 == F1, bit-identically (measured)
    p1 = staged_burn_from_ignition(m0, DV_WIT, UE_NTP, 1)
    assert p1 == ignition_burn_kg(m0, DV_WIT, UE_NTP)
    # the uniform kernel booking uses the same book: the n-stage walk
    # from the firing count matches the primitive
    sim = SimState.create(SEED)
    ship = sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship.set_tanks(1e6)
    theta = sim._burn_throttle(ship, None)
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, DV_WIT, theta
    )
    assert booking is not None, "scene guard: the uniform craft books"
    assert booking[1] == pytest.approx(
        staged_burn_from_ignition(
            ship.dry_kg + ship.hold_kg + ship.fuel_kg, DV_WIT, UE_NTP,
            ship._firing_stages_n(),
        ),
        rel=1e-9,
    ), "the uniform kernel booking IS the F2 primitive"


# ---------------- (d) the deficit round keeps m0 invariant -------------------


def test_pin_d_deficit_dropped_stage_rides_as_real_mass() -> None:
    """(d): a deficit-dropped stage's TANK RIDES as mass -- the booking
    re-prices on the smaller firing set from the SAME ignition stack (m0
    invariant across the deficit rounds), and the honest price is never
    below the same-set load-form corner. The scene: the corpus's own C-1
    architecture (the ion cruise + the NTP bus with a 95/5 tank split) --
    the bus's flow share dwarfs its 5% tank, so any meaningful pool
    deficit-drops it and the ion stage carries the row alone."""
    from vnp_sim.universe.genome import Genome

    sim = SimState.create(SEED)
    genome = Genome(
        engine_name=ION, stages=2, dry_kg=300_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.0, engines=2,
        stage_engines=(ION, NTP),
        stage_fuel_frac=(0.95, 0.05),
        stage_tank_kinds=("storable", "storable"),
        reactor_blocks=0,
        traits={"boldness": 0.5, "drive": 0.5, "patience": 0.5,
               "curiosity": 0.5},
    )
    sim.spawn_ship("D-1", "sol", "sol-p1", is_bot=False, genome=genome)
    ship = sim.ships["D-1"]
    ship.state = "ORBITING"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    theta = sim._burn_throttle(ship, None)
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    dv = 30_000.0  # an interstellar-class burn
    booking = ship.book_cluster_burn(m0, dv, theta)
    assert booking is not None, "scene guard: the row books"
    fire, fuel_req, ue_eff, _thrust_eff, _dem = booking
    assert fire == (0,), (
        "scene guard: the bus is deficit-dropped (its flow share dwarfs "
        "its 5% tank); the ion cruise carries the row alone"
    )
    # m0 invariance: the price is the ignition form from the SAME m0 on
    # the survivor set -- the dropped bus tank rode as mass
    assert fuel_req == pytest.approx(
        ignition_burn_kg(m0, dv, ue_eff), rel=1e-12
    ), "the deficit round re-priced on the same m0 (the tank rides)"
    # never below the same-set load corner: the LEGACY price of the same
    # firing set is the load question (the pool on top, dry+hold the
    # final) -- the m1 twin fuel_for_dv(m0-p) is this form's algebraic
    # EQUAL (pin (a)), so the honest compare is against the legacy
    # BOOK (the pool that never rode), not the twin
    corner = fuel_for_dv(ship.dry_kg + ship.hold_kg, dv, ue_eff)
    assert fuel_req > corner, (
        "the riding tank makes the honest price exceed the legacy corner"
    )


# ---------------- (e)/(g) the surface pair and the corner lemma ---------------


def test_pin_e_dv_req_grows_with_the_riding_tank() -> None:
    """(e): the surface dv_req (the Meshchersky gravity losses) grows with
    T -- the heavier ignition stack lowers TWR and pays more gravity tax
    -- and the honest book REFUSES past the TWR bar (measured: 8070.42 ->
    18437.94 m/s on the witness pair, refusal at T = 2 Mt)."""
    prev = None
    for tank in (0.0, 1e5, 5e5, 1e6):
        tk = surface_burn_ticket_ignition(
            DRY_HOLD + tank, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
            phase="ascent",
        )
        assert tk is not None, "scene guard: inside the TWR bar"
        if prev is not None:
            assert tk[0] > prev, "the gravity tax grows with the tank"
        prev = tk[0]
    assert surface_burn_ticket_ignition(
        DRY_HOLD + 2e6, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
        phase="ascent",
    ) is None, "the honest refusal past the liftoff TWR bar"


def test_pin_g_the_minimal_corner_lemma() -> None:
    """(g): the ONE number. At tank == the self-consistent load pool the
    fly form reproduces the load-form ticket exactly (the load corner IS
    self-consistent: the pool that ends at dry+hold is the same pool the
    fly form prices when the tank equals it) -- measured bit-close on the
    witness pair (dv 8394.33, pool 164,643.733). Below the corner the fly
    form is CHEAPER (the riding credit -- the lean-tank underpayment class
    of the anchor differential); above it DEARER always (the full-tank
    surcharge class). The leak's own ride: the F4 reserve exceeds the
    corner by the leak surcharge plus the reserve's own mass ride."""
    load = surface_burn_ticket(
        DRY_HOLD, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
        phase="ascent",
    )
    assert load is not None, "scene guard: the load corner exists"
    fly_corner = surface_burn_ticket_ignition(
        DRY_HOLD + load[1], V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
        phase="ascent",
    )
    assert fly_corner is not None
    assert fly_corner[0] == pytest.approx(load[0], rel=1e-9)
    assert fly_corner[1] == pytest.approx(load[1], rel=1e-9), (
        "the corner lemma: at tank == pool the two books give ONE number"
    )
    # below the corner: the fly form is cheaper (the riding credit)
    lean = surface_burn_ticket_ignition(
        DRY_HOLD + 1e5, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
        phase="ascent",
    )
    assert lean is not None
    assert lean[1] < load[1], "a lean tank under-pays the corner honestly"
    # above the corner: the fly form is dearer, always (measured +94% at T=1e6)
    full = surface_burn_ticket_ignition(
        DRY_HOLD + 1e6, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
        phase="ascent",
    )
    assert full is not None
    assert full[1] > load[1], "a riding tank never accelerates for free"
    # the leak's own ride: the F4 reserve (the minimal tank covering its
    # own burn + leak) exceeds the corner by the leak share
    res = reserve_surface_kg(
        DRY_HOLD, V_ORB_EARTH, THRUST_2MOD, G_EARTH, UE_NTP, 4,
        0.01, phase="ascent",
    )
    assert math.isfinite(res)
    assert res > load[1] * 1.01, "the reserve carries its own leak + ride"


# ---------------- (f) the designed seq ladder -------------------------


def test_pin_f_the_seq_ladder_delivers_and_keeps_all() -> None:
    """(f): the seq ladder's pool is the m0-consistent fixed point -- the
    forward per-stage model from the riding final mass delivers the dv
    EXACTLY (measured: fwd dv == target to bisection precision at every
    tank); the keep-all policy prices the climb the executor flies (no
    stage sheds mid-climb), and the shed credit of the historical keep=None
    policy prices the SAME stack strictly cheaper (the potential the
    executor never flew)."""
    ue_seq = (UE_NTP, UE_ION)
    fracs = (0.05, 0.95)
    keep = (True, True)
    for tank in (0.0, 1e6, 5e6):
        m0 = DRY_HOLD + tank
        p = seq_burn_from_ignition(m0, DV_WIT, ue_seq, fracs, keep)
        fwd = staged_delta_v_seq_kms(
            m0 - p, p, tuple(u / 1000.0 for u in ue_seq), fracs, keep
        )
        assert fwd * 1000.0 == pytest.approx(DV_WIT, abs=0.5), (
            "the forward model delivers the dv from the riding mass"
        )
        # keep-all vs the historical shed potential: the climb that keeps
        # every stage costs more (the kept structures ride every phase)
        p_shed = seq_burn_from_ignition(m0, DV_WIT, ue_seq, fracs, None)
        assert p >= p_shed, "keep-all never prices below the shed potential"
    # the fracs convention: the phases burn the renormalized shares of the
    # pool -- pinned by the forward model's exact delivery above


# ---------------- (h) one book: the menu and the verdict ----------------------


def test_pin_h_the_menu_row_and_the_verdict_are_one_walk() -> None:
    """(h): the menu row and the anti-strand verdict read the SAME
    pricing walk (_hop_candidates + book_cluster_burn on the current
    ignition stack): the verdict's hop_min IS the menu's cheapest land_ok
    row (measured equal to the 0.1-kg publication rounding), and the
    interstellar CALENDAR both publish rides the same m0 (pin (j))."""
    sim = SimState.create(SEED)
    ship = sim.spawn_ship("H-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    ship.set_tanks(700_000.0)
    sim.drain_events()
    menu = [r for r in sim.reachable_targets(ship) if r["land_ok"]]
    assert menu, "scene guard: the menu prices rows"
    row = min(menu, key=lambda r: r["fuel_kg"])
    verdict = sim._orbit_strand_state(ship)
    assert verdict["hop_min_kg"] is not None
    assert row["fuel_kg"] == pytest.approx(
        verdict["hop_min_kg"], abs=0.05
    ), "one walk: the menu row == the verdict's floor (the 0.1 rounding)"


# ---------------- (i) the leak is a surcharge, never an impulse ---------------


def test_pin_i_the_leak_is_surcharge_only() -> None:
    """(i): the priced impulse NEVER contains the leak (the seeped mass
    produces no thrust -- it vents overboard), and the gates' sufficiency
    check adds it as a surcharge: need = p * (1 + leak_frac). The uniform
    storable class-C leak frac is 0.0 (the anchor fence); the designed
    corpus uses the real per-kind frac -- the pin drives both."""
    sim = SimState.create(SEED)
    ship = sim.spawn_ship("I-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    ship.set_tanks(1e6)
    sim.drain_events()
    # the impulse side: the booking's pool excludes the leak
    theta = sim._burn_throttle(ship, None)
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    dv = 8_000.0
    booking = ship.book_cluster_burn(m0, dv, theta)
    assert booking is not None, "scene guard: the row books"
    _fire, fuel_req, ue_eff, _th, _dem = booking
    assert fuel_req == pytest.approx(
        staged_burn_from_ignition(m0, dv, ue_eff, ship._firing_stages_n()),
        rel=1e-9,
    ), "the booking is the pure impulse (no leak inside)"
    # the surcharge side: _leak_kg is proportional, the gate adds it
    leak = sim._leak_kg(ship, fuel_req)
    assert leak == pytest.approx(
        ship.tank_leak_frac * fuel_req, rel=1e-12
    ), "the leak is proportional to the priced burn"
    assert ship.tank_leak_frac == 0.0, (
        "the uniform storable class-C leak frac is the registered 0.0 "
        "(the anchor fence)"
    )


# ---------------- (j) the calendar rides the real stack -----------------------


def test_pin_j_the_transit_calendar_rides_the_ignition_stack() -> None:
    """(j): F5 -- the interstellar transit calendar prices from the REAL
    ignition stack: accel = thrust_eff / m0 (the booking's own thrust over
    the whole tank), recomposed here bit-exactly (measured: the recomposed
    hop_duration_s == the verdict's hop_transit_s to the float), and the
    calendar is monotone in the tank (a heavier stack accelerates slower:
    the 400 kt transit is shorter than the 700 kt one)."""
    sim = SimState.create(SEED)
    ship = sim.spawn_ship("J-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    ship.set_tanks(700_000.0)
    sim.drain_events()
    menu = [r for r in sim.reachable_targets(ship) if r["land_ok"]]
    row = min(menu, key=lambda r: r["fuel_kg"])
    verdict = sim._orbit_strand_state(ship)
    assert verdict["hop_transit_s"] is not None, (
        "scene guard: the cheapest row is interstellar (the F5 calendar)"
    )
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship)
        if p["planet_id"] == row["planet_id"]
    )
    booking = ship.book_cluster_burn(
        parts["ignition_kg"], parts["dv_ms"], theta
    )
    assert booking is not None
    accel = booking[3] / parts["ignition_kg"]
    v_hop = hop_cruise_ms(
        parts["dep_star_id"], sim.planet(row["planet_id"]).star_id,
        ship.engine_name,
    )
    recomposed = hop_duration_s(parts["dist_m"], v_hop, accel)
    assert recomposed == pytest.approx(verdict["hop_transit_s"], rel=1e-9), (
        "the calendar is accel = F_eff / m0 on the booking's own numbers"
    )
    # monotone in the riding tank: heavier -> longer
    ship.set_tanks(400_000.0)
    lighter = sim._orbit_strand_state(ship)
    assert lighter["hop_transit_s"] is not None
    assert lighter["hop_transit_s"] < verdict["hop_transit_s"], (
        "a heavier riding tank lengthens the calendar"
    )


# ---------------- (k) the bot's LANDED need rides the kernel's quote -----------


def test_pin_k_the_bots_landed_need_rides_the_kernels_own_quote() -> None:
    """(k): the N51 mirror rule -- the bot's recall-mission composition
    reads the KERNEL's own fly quote (launch_plan.ascent_fuel_kg, the
    ignition ticket for the CURRENT stack) for the ASC member; the
    load-form mirror contributes only the DELTA of the planned depot load.
    Behaviorally pinned (the pin_l1 idiom): a tank covering the LOAD
    mirror + the leg is NOT enough anymore (the pre-V-19 hole -- the kernel
    would refuse the fly-priced ascent), while a tank covering the plan's
    own quote + the leg proposes the recall."""
    sim = SimState.create(SEED)
    ship = sim.spawn_ship("K-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    sim.drain_events()
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    raw = sim._bot_observation(ship)
    plan = raw["ship"]["launch_plan"]
    assert plan["ascent_fuel_kg"] is not None, (
        "scene guard: the kernel publishes its fly quote"
    )
    plan_asc = float(plan["ascent_fuel_kg"])
    o = bot._norm(raw)
    mirror_load = bot._ascent_with_cargo_kg(o, o["ship"]["hold"])
    assert mirror_load is not None
    assert plan_asc > mirror_load, (
        "the fly quote exceeds the load mirror on a loaded tank (the "
        "witness spawn carries the full endowment)"
    )
    # the pre-V-19 hole: the load mirror + the leg fallback -- NOT enough
    ship.set_tanks(mirror_load + MIN_FUEL_KG + 1_000.0)
    o_hole = bot._norm(sim._bot_observation(ship))
    assert bot._recall_ready(o_hole) is None, (
        "the mirror gates must refuse the ascent the kernel would strand"
    )
    # the kernel's own quote + the leg: the mission composes
    ship.set_tanks(plan_asc + MIN_FUEL_KG + 1_000.0)
    o_fly = bot._norm(sim._bot_observation(ship))
    proposal = bot._recall_ready(o_fly)
    assert isinstance(proposal, dict) and proposal["type"] == "recall", (
        "a tank covering the kernel's own fly quote proposes the recall"
    )


# ---------------- (l) the anchor-rotation class pins --------------------------


def test_pin_l_the_rotation_is_two_directional() -> None:
    """(l): the anchor differential is TWO-DIRECTIONAL (canon 23.2/23.5,
    all six rotated and dated in 23.1): a FULL riding tank prices the
    burn DEARER than the legacy load corner (the undercharge class,
    measured +17..+86% on the witness demos), a LEAN tank prices it
    CHEAPER (the legacy overcharge class, measured -6%) -- the rotation is
    an alignment onto physics, never a monotone increase. Pinned as the
    CLASS on the witness stack; the six digests live in canon 23.1
    (cb9df17c / 67834f66 / 62f5f20b / d2523c30 / d0cf25d9 / 388155df --
    the anchor scripts own the byte level)."""
    # the full-tank class: the fly price exceeds the legacy corner
    m0_full = DRY_HOLD + 475_020.0  # the witness probe-01 tank
    p_fly = ignition_burn_kg(m0_full, DV_WIT, UE_NTP)
    p_corner = fuel_for_dv(DRY_HOLD, DV_WIT, UE_NTP)
    assert p_fly > p_corner
    assert p_fly / p_corner > 1.17, (
        "the measured founder-hop class: +17.5% (canon 23.2)"
    )
    # the lean-tank class: the fly price is BELOW the corner (the legacy
    # overcharged -- its demand exceeded the tank)
    m0_lean = DRY_HOLD + 100_000.0
    p_lean = ignition_burn_kg(m0_lean, DV_WIT, UE_NTP)
    p_lean_corner = fuel_for_dv(DRY_HOLD + 100_000.0 - p_lean, DV_WIT, UE_NTP)
    assert p_lean < p_lean_corner, (
        "the lean class: the legacy corner overcharged the lean tank"
    )
    # the degenerate: at the self-consistent minimal corner the two books
    # meet (the (g) lemma) -- the rotation's fixed point
    lo, hi = 0.0, 475_020.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        fly = ignition_burn_kg(DRY_HOLD + mid, DV_WIT, UE_NTP)
        corner = fuel_for_dv(DRY_HOLD + mid - fly, DV_WIT, UE_NTP)
        if fly < corner:
            lo = mid
        else:
            hi = mid
    meet = 0.5 * (lo + hi)
    fly_meet = ignition_burn_kg(DRY_HOLD + meet, DV_WIT, UE_NTP)
    corner_meet = fuel_for_dv(
        DRY_HOLD + meet - fly_meet, DV_WIT, UE_NTP
    )
    assert fly_meet == pytest.approx(corner_meet, rel=1e-6), (
        "the two books meet at the self-consistent corner (the n=1 lemma)"
    )
