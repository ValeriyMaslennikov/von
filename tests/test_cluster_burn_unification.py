"""N42-S1 (night 42): the RED-side test matrix of the "unified cluster burn
physics" batch -- the closure of registry issue V-18 (the multi-stage burn's
double bookkeeping on the DESIGNED path).

Contract source (authoritative, fixed BEFORE the core):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md §12 (formulas F-1..F-6, the pin list
§12.8 (a)-(k)) and §11.1 (the numeric demo); docs/TZ-PHYSICS-FIDELITY.md §6.2
row V-18 (the problem statement).  The core is written IN PARALLEL by the main
agent; this matrix documents the CONTRACT and must fail against the current
kernel for the EXPECTED reasons (the test_carried_pump.py / test_orbit_strand.py
precedent: the matrix lands BEFORE the core, the core greens it).

The doctrine the batch pins (§12: "ticket price == actual debit == physical
execution", one honest book per burn class; the uniform legacy conventions stay
byte-untouched -- the anchors):

  F-1  the designed cruise burn (hops, assists, interstellar, nav fixes,
       skims, giant exits) is ONE atomic event: the configuration never
       changes mid-burn, so the price is fuel_for_dv(m_final, dv, ue_mix) --
       the single-stage Tsiolkovsky on the firing set's flow mixture.  The
       virtual-staging convention (staged_fuel_for_dv with equal 1/n shares
       and a dry/n shed credit that no execution ever performs) is REMOVED
       from the designed path.  The §11.1 demo stack (ion 41.1 km/s + chem
       4.42 km/s bus, dry 260 t, dv 3 km/s) priced 156 327 kg under the old
       convention while the physically delivered dv was 2080.9 of 3000 m/s;
       the honest parallel price is 252 558 kg.
  F-2  the designed ASCENT is a keep-all sequence: phases fire bottom-up but
       NO structure is shed mid-climb (surface_burn_ticket_seq prices
       staged_delta_v_seq_kms with keep=(True,)*n), so the ticket is >= the
       old shed-credit price.
  F-3  the designed nav correction is a full cluster burn (book_cluster_burn:
       price == flow-share debit, hours on the whole firing set, None -> the
       correction stays unpaid).
  F-4  the menus, the strand gate (hop_min_kg) and the giant-exit reserve
       read the SAME booking (a menu the wallet cannot disagree with becomes
       a construction property).
  F-5  observability: the designed ship/blueprint blocks additionally publish
       dv_burn_kms -- the atomically achievable dv of the current stack,
       ue_mix*ln((dry+hold+fuel)/(dry+hold)) over the firing set; the uniform
       blocks publish NOTHING new; dv_budget_kms values do not change.
  F-6  the bot mirrors move in the same commit: my_bot._surface_ticket_seq
       prices the same keep-all designed ascent.

Honest red/green table (verified on the pre-batch HEAD `ecf71ed`, command:
`.venv/bin/python -m pytest tests/test_cluster_burn_unification.py -q`):

    (a) RED   -- test_a_*: the designed booking prices the virtual-staged
                 convention (156 327 kg) instead of the honest parallel
                 fuel_for_dv (252 558 kg on the §11.1 stack).
    (b) RED   -- test_b_*: the debit split is already the physical flow
                 split (green half), but the booked propellant burns to only
                 2080.9 of the requested 3000 m/s -- price != execution.
    (c) GREEN -- test_c_*: the deficit fixed point already drops the short
                 stage and re-prices on the survivor set; a 1-stage staged
                 inverse IS fuel_for_dv, so the re-price is honest today and
                 must stay honest (B-2 preserved; only full-set numbers move).
    (d) RED   -- test_d_* (designed): the menu row prices the full-set staged
                 expression while the booking deficit-drops the chemical bus
                 (1 666 522.6 kg in the menu vs 204 594.0 kg bookable), and
                 interstellar rows with land_ok=True publish finite prices
                 (9.4e12 kg) their own booking refuses (None).
    (d) GREEN -- test_d_uniform_*: the uniform menu row is the legacy
                 staged_fuel_for_dv expression bit-exactly (via the uniform
                 booking branch).
    (e) RED   -- test_e_* (designed): the strand gate's hop_min_kg floor is
                 the menu's third book (1 666 522.6 kg), not the booking
                 floor (204 594.0 kg).
    (e) GREEN -- test_e_uniform_*: the uniform hop_min_kg is the legacy
                 expression bit-exactly.
    (f) RED   -- test_f_*: the designed nav correction prices the seq book
                 with a shed credit, debits by WALK shares (14 488/33 806 kg
                 of a 48 294 kg ticket) instead of the flow shares, and banks
                 hours on stage 0 only; the unpaid branch (NAV_CORRECTION_
                 DEFICIT) is preserved and green.
    (g) RED   -- test_g_*: surface_burn_ticket_seq prices the shed-credit
                 walk (24 318 kg); the keep-all fixed point prices 44 281 kg.
    (h) GREEN -- test_h_*: every uniform path (booking, menu, nav, ascent) is
                 the legacy expression bit-exactly and MUST STAY GREEN (the
                 anchors' safety fence).
    (i) RED   -- test_i_* (designed): no dv_burn_kms key exists on either
                 surface today.
    (i) GREEN -- test_i_uniform_*: the uniform observation/blueprint blocks
                 publish nothing new.
    (j) RED   -- test_j_*: the giant-exit reserve prices the third book
                 (296 223.2 kg) while the bookable floor is 72 842.3 kg.
    (k) RED   -- test_k_*: the bot mirror answers None on the convergent
                 scene (its fixed-point break path never sets a result) and
                 its fuel walk is shed-credit; the environment's keep-all
                 ticket prices 44 281 kg.

Oracle discipline: every number is computed from the SHIP'S OWN methods and
the kernel's own pure functions (book_cluster_burn, cluster_flow_shares,
set_ue_eff_ms, staged_delta_v_seq_kms, surface_burn_ticket, the menu's own
landing-ticket expression) -- never a hardcoded catalog constant.  Scene
constants (dv requests, tank levels, planet ids) are fixture parameters.
"""

from __future__ import annotations

import math
import sys

import pytest

sys.path.insert(0, ".")

import vnp_sim.universe.navigation as navigation
from vnp_sim.engineering.fleet_design import local_flux_w_m2
from vnp_sim.units.my_bot import Bot
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.navigation import correction_dv_ms
from vnp_sim.universe.orbits import hohmann, star_mu
from vnp_sim.universe.propulsion import (
    ascent_dv_ms,
    ignition_burn_kg,
    staged_burn_from_ignition,
    staged_delta_v_seq_kms,
    surface_burn_ticket,
    surface_burn_ticket_seq,
)
from vnp_sim.universe.sim import (
    SimState,
    _json_kms,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)

# The tests/test_mixed_stack_booking.py scene: the seed that reproduces the
# §11.1 demo stack exactly (ion cruise + chemical bus, dry 260 t).
SEED = 20261212
ION = "electric-ion"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

# The menu/strand scenes run at alpha-cen-p1: the legacy sol system has only
# two planets (the single intra-system row prices an unbookable 48 km/s
# Hohmann), while alpha-cen carries four close orbits with small Hohmann dvs
# and a landable low-g target -- a bookable menu row exists there.
MENU_STAR = "alpha-cen"
MENU_PLANET = "alpha-cen-p1"
MENU_TARGET = "alpha-cen-p3"
MENU_TARGET_UNIFORM = "alpha-cen-p2"


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_earth_launch.py contract: these sims see the REAL
    measured universe (the battery default is the legacy generation; the
    measured solar system carries the non-landable giants pin (j) needs)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEXT", raising=False)


# ---------------- scene helpers ----------------------------------------------


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _designed(
    sim: SimState,
    ship_id: str,
    star: str = "sol",
    planet: str = "sol-p1",
    fams: tuple[str, ...] = (ION, CHEM),
    fracs: tuple[float, ...] = (0.3, 0.7),
):
    """A DESIGNED two-stage stack, spawned through the honest channel and
    fully tanked by the fill policy (the test_mixed_stack_booking idiom)."""
    genome = Genome(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(fracs),
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _uniform(
    sim: SimState, ship_id: str, star: str = "sol", planet: str = "sol-p1"
):
    """A UNIFORM craft (no stage_families): the default spawn -- the legacy
    NTP cluster, the witness/anchor class."""
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _menu_landing_ticket(sim: SimState, ship, tgt):
    """The menu's own landing ticket at `tgt` -- the exact expression
    sim.reachable_targets/_orbit_strand_state price the reserve with (the
    bus-stage basis at the target's clear-sky flux; the N23-12 mirror rule).
    None = the row is land_ok=False."""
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


def _seq_fuel_for_dv_keep(
    final_mass_kg: float,
    dv_ms: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None,
    keep: tuple[bool, ...] | None,
) -> float:
    """The environment's own sequential inverse, written out: a bisection
    over the kernel's pure forward staged_delta_v_seq_kms with an EXPLICIT
    keep tuple.  keep=None is the legacy shed walk; keep=(True,)*n is F-2's
    keep-all.  The forward model already carries the parameter."""
    ue_kms = tuple(u / 1000.0 for u in ue_ms_seq)
    dv_kms = dv_ms / 1000.0

    def forward(fuel_kg: float) -> float:
        return staged_delta_v_seq_kms(final_mass_kg, fuel_kg, ue_kms, fracs, keep)

    hi = max(1.0, final_mass_kg)
    for _ in range(200):
        if forward(hi) >= dv_kms:
            break
        hi *= 2.0
    else:
        return float("inf")
    lo = 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if forward(mid) < dv_kms:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _seq_ticket_oracle(
    final_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None,
    keep: tuple[bool, ...] | None,
):
    """The full Meshchersky fixed-point ticket over the keep-explicit
    inverse (the same fixed point _surface_burn_ticket_seq_compute runs,
    with the keep policy as the only difference)."""
    pool = _seq_fuel_for_dv_keep(final_mass_kg, v_orb_ms, ue_ms_seq, fracs, keep)
    if math.isinf(pool):
        return None
    for _ in range(80):
        dv = ascent_dv_ms(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2)
        if math.isinf(dv):
            return None
        new_pool = _seq_fuel_for_dv_keep(
            final_mass_kg, dv, ue_ms_seq, fracs, keep
        )
        if math.isinf(new_pool):
            return None
        if abs(new_pool - pool) < 1e-6:
            pool = new_pool
            break
        pool = new_pool
    else:
        return None
    dv = ascent_dv_ms(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2)
    if math.isinf(dv):
        return None
    return (dv, pool)


# ---------------- (a) the designed booking is the atomic parallel price -----


def test_a_designed_hop_booking_is_the_atomic_parallel_price():
    """F-1 / §12.8 (a): a designed stack's whole-cluster booking prices the
    SINGLE-STAGE Tsiolkovsky on the firing set's flow mixture -- the
    virtual-staging convention (equal 1/n shares with a dry/n shed credit
    no execution performs) is gone from the designed path.

    N52 (V-19, canon 23.1, dated re-pin): the first argument of
    book_cluster_burn is the IGNITION stack (dry + hold + the tank --
    everything rides), and the atomic inverse is the IGNITION form
    p = m0*(1-exp(-dv/ue_mix)) -- the price that leaves m0-p riding. The
    V-18 load-form mirror (fuel_for_dv from the final mass) is the
    m1-twin algebra (equal only at the self-consistent corner, the
    v19_ticket (g) lemma); the booking's own book is the fly form.

    The scene is the §11.1 demo stack (ion 41.1 km/s cruise + chemical
    4.42 km/s bus, dry 260 t, tanks full, dv 3 km/s)."""
    sim = _sim()
    ship = _designed(sim, "A-1")
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    booking = ship.book_cluster_burn(m0, dv_ms=3000.0, theta=1.0)
    assert booking is not None, "scene guard: full tanks must book 3 km/s"
    fire, fuel_req, ue_eff, _thrust, _demand = booking
    # full tanks: nobody is deficit-dropped, the whole attached set fires
    assert fire == ship.burn_set_stages(None) == (0, 1)
    # THE CONTRACT: the price is the ignition form on the set's mix --
    # the burn that leaves m0 - fuel_req riding
    assert fuel_req == pytest.approx(
        ignition_burn_kg(m0, 3000.0, ship.set_ue_eff_ms(fire, 1.0)),
        rel=1e-9,
    )
    # the published mixture is the set's own (one book, no second convention)
    assert ue_eff == pytest.approx(ship.set_ue_eff_ms(fire, 1.0), rel=1e-12)


# ---------------- (b) the closed loop: price == debit == physics ------------


def test_b_closed_loop_price_equals_debit_equals_execution():
    """F-1 / §12.8 (b): closure.  After the booking is debited
    (draw_cluster_fuel by the flow shares) the fired stack's PARALLEL burn
    delivers exactly the requested dv -- ue_mix*ln(m0/(m0-fuel_req)) == dv.
    The per-tank debits are fuel_req * cluster_flow_shares (this half is the
    B-2 physics that already runs); the closure is what the old price breaks:
    for the old 156 327 kg the stack reaches only 2080.9 of 3000 m/s."""
    sim = _sim()
    ship = _designed(sim, "B-1")
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    booking = ship.book_cluster_burn(m0, dv_ms=3000.0, theta=1.0)
    assert booking is not None
    fire, fuel_req, _ue, _thrust, _demand = booking
    before = [ship.stage_fuel_kg(j) for j in fire]
    ship.draw_cluster_fuel(fire, 1.0, fuel_req)
    # the debit: each firing stage's own tank by its PHYSICAL flow share
    shares = ship.cluster_flow_shares(fire, 1.0)
    for k, j in enumerate(fire):
        assert before[k] - ship.stage_fuel_kg(j) == pytest.approx(
            fuel_req * shares[k], rel=1e-9, abs=1e-6
        )
    # the closure (N52/V-19: STRONGER under the fly book -- the price IS
    # the form that leaves m0 - fuel_req riding): the debited propellant,
    # burned in parallel on the mix from the REAL ignition stack,
    # delivers the dv the ticket sold exactly
    ue_mix = ship.set_ue_eff_ms(fire, 1.0)
    assert ue_mix * math.log(m0 / (m0 - fuel_req)) == pytest.approx(
        3000.0, rel=1e-6
    )


# ---------------- (c) the deficit fixed point survives ----------------------


def test_c_deficit_fixed_point_drops_and_reprices_survivors():
    """F-1 / §12.8 (c): the B-2 deficit fixed point stays LIVE under the new
    book: a stage whose tank cannot cover its flow share drops out (theta_j
    = 0) and the ticket RE-PRICES on the survivor set.  GREEN today and must
    stay green: a 1-stage staged inverse is exactly fuel_for_dv, so the
    survivor re-price is already honest; only the FULL-set numbers move with
    the batch."""
    sim = _sim()
    ship = _designed(sim, "C-1")
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    # scene guard: with both tanks healthy the full set books a small dv
    healthy = ship.book_cluster_burn(m0, dv_ms=100.0, theta=1.0)
    assert healthy is not None and healthy[0] == (0, 1)
    # the short bus: its tank cannot cover its ~whole flow share of 3 km/s
    ship.set_tanks(
        ship.fuel_cap_kg,
        per_stage=(ship.stage_fuel_cap_kg(0), 10_000.0),
    )
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    booking = ship.book_cluster_burn(m0, dv_ms=3000.0, theta=1.0)
    assert booking is not None, "the ion survivor alone must book 3 km/s"
    fire, fuel_req, ue_eff, thrust_eff, demand_w = booking
    assert fire == (0,)  # the short stage dropped, the survivor re-priced
    ue_surv = ship.set_ue_eff_ms((0,), 1.0)
    # N52 (V-19, dated): the survivor re-price is the ignition form from
    # the SAME m0 (the dropped stage's tank RIDEs as mass -- the deficit
    # round's m0 invariance, the v19_ticket (d) pin)
    assert fuel_req == pytest.approx(
        ignition_burn_kg(m0, 3000.0, ue_surv), rel=1e-9
    )
    # the whole returned tuple is the SURVIVOR set's own book
    assert ue_eff == pytest.approx(ue_surv, rel=1e-12)
    assert thrust_eff == pytest.approx(
        ship.set_thrust_eff_n((0,), 1.0), rel=1e-12
    )
    assert demand_w == pytest.approx(ship.set_demand_w((0,)), rel=1e-12)


# ---------------- (d) the menu reads the booking ----------------------------


def test_d_menu_row_equals_the_booking_designed():
    """F-4 / §12.8 (d), the designed half: the intra-system hop menu row
    equals book_cluster_burn's fuel_req for that row's dv (the same theta the
    menu itself computes) plus the menu's own landing ticket and leak -- one
    book, a menu the wallet cannot disagree with.  RED today: the menu
    prices the full-set staged expression while the booking deficit-drops
    the chemical bus."""
    sim = _sim()
    # N52 (V-19, dated scene growth): under the fly book the 0.3/0.7
    # chem-bus design CANNOT buy the p3 hop at ANY fill (measured: the
    # full-set pool 1063 kt exceeds every tank, the ion-alone pool 274.5
    # kt exceeds its 0.3 share at every level -- the row honestly refuses);
    # the design grows the ION tank share so the row books on the cruise
    # alone (the deficit drops the chem bus, fire == (0,))
    ship = _designed(
        sim, "D-1", star=MENU_STAR, planet=MENU_PLANET, fracs=(0.8, 0.2)
    )
    theta_menu = sim._burn_throttle(ship, None)  # the menu's own theta
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == MENU_TARGET)
    assert row["land_ok"] is True  # scene guard: the row is priced
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == MENU_TARGET
    )
    # N52 (V-19, dated): the menu row books the IGNITION stack the parts
    # themselves carry (parts["ignition_kg"] -- the whole current tank)
    booking = ship.book_cluster_burn(
        parts["ignition_kg"], parts["dv_ms"], theta_menu
    )
    assert booking is not None, "scene guard: the row must be bookable"
    land = _menu_landing_ticket(sim, ship, sim.planet(MENU_TARGET))
    assert land is not None
    expected = round(
        (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac), 1
    )
    assert row["fuel_kg"] == expected
    # the wallet-agreement half: a row whose own booking is None (no bookable
    # subset covers the dv) must never publish a FINITE promise -- after the
    # batch the price comes from the booking, so an unbookable row reads
    # unaffordable (inf) or is honestly absent.  RED today: interstellar rows
    # with land_ok=True publish finite 9.4e12 kg prices the booking refuses.
    by_pid = {r["planet_id"]: r for r in menu}
    unbookable = []
    for cand in sim._hop_candidates(ship):
        tgt = sim.planet(cand["planet_id"])
        if _menu_landing_ticket(sim, ship, tgt) is None:
            continue  # land_ok=False rows read inf already
        b = ship.book_cluster_burn(
            cand["ignition_kg"], cand["dv_ms"], theta_menu
        )
        if b is None:
            unbookable.append(cand["planet_id"])
    assert unbookable, "scene guard: the menu carries an unbookable row"
    for pid in unbookable:
        r = by_pid.get(pid)
        if r is not None:
            assert not math.isfinite(r["fuel_kg"]), (
                f"row {pid} promises a finite price its booking refuses"
            )


def test_d_uniform_menu_row_keeps_the_legacy_expression():
    """§12.8 (d), the uniform half. N52 (V-19, dated re-pin): the uniform
    DEPARTURE leg left the legacy numbers on the V-19 kernel (the anchors
    rotated 202531a -- the fly book prices the whole current tank); the
    byte-identity that remains is the uniform booking == the kernel's
    own staged_burn_from_ignition (the C3-3 self-consistent bisection
    from the firing count), EXACT float equality, and the row == that
    booking through the menu's own landing corner (which KEPT the legacy
    load form -- the corner lemma)."""
    sim = _sim()
    ship = _uniform(sim, "D-U1", star=MENU_STAR, planet=MENU_PLANET)
    theta_menu = sim._burn_throttle(ship, None)
    parts = next(
        p
        for p in sim._hop_candidates(ship)
        if p["planet_id"] == MENU_TARGET_UNIFORM
    )
    booking = ship.book_cluster_burn(
        parts["ignition_kg"], parts["dv_ms"], theta_menu
    )
    assert booking is not None and booking[0] == ()
    # the uniform branch is the staged_burn_from_ignition form, EXACT
    # float equality (the kernel's own uniform path, one book)
    assert booking[1] == staged_burn_from_ignition(
        parts["ignition_kg"], parts["dv_ms"], ship.burn_ue_eff_ms(None, theta_menu),
        ship._firing_stages_n(),
    )
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == MENU_TARGET_UNIFORM)
    land = _menu_landing_ticket(sim, ship, sim.planet(MENU_TARGET_UNIFORM))
    assert land is not None
    assert row["fuel_kg"] == round(
        (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac), 1
    )


# ---------------- (e) the strand gate reads the booking ----------------------


def test_e_strand_hop_min_reads_the_booking_designed():
    """F-4 / §12.8 (e), the designed half: the anti-strand predicate's
    hop_min_kg floor is the MIN over bookable rows of
    (booking fuel_req + the menu's own landing ticket) * (1 + leak) -- the
    same book the wallet pays.  RED today: the gate prices the menu's third
    book (the full-set staged expression, 1 666 522.6 kg) while the bookable
    floor is 204 594.0 kg."""
    sim = _sim()
    # N52 (V-19, dated scene growth): the same honest growth as pin (d) --
    # the 0.8/0.2 ion-heavy design books the p3 row on the cruise alone
    ship = _designed(
        sim, "E-1", star=MENU_STAR, planet=MENU_PLANET, fracs=(0.8, 0.2)
    )
    verdict = sim._orbit_strand_state(ship)
    theta = sim._burn_throttle(ship, None)
    best = None
    for cand in sim._hop_candidates(ship):
        tgt = sim.planet(cand["planet_id"])
        land = _menu_landing_ticket(sim, ship, tgt)
        if land is None:
            continue  # land_ok=False rows are not bookable programs
        # N52 (V-19, dated): the verdict's walk books the parts' OWN
        # ignition stack (the whole current tank rides)
        booking = ship.book_cluster_burn(
            cand["ignition_kg"], cand["dv_ms"], theta
        )
        if booking is None:
            continue  # unbookable rows carry no booking price at all
        price = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac)
        if best is None or price < best:
            best = price
    assert best is not None, "scene guard: at least one bookable row exists"
    assert verdict["hop_min_kg"] == pytest.approx(best, rel=1e-9)


def test_e_uniform_strand_hop_min_keeps_the_legacy_floor():
    """§12.8 (e), the uniform half. N52 (V-19, dated re-pin): the uniform
    hop_min floor rides the SAME fly book the verdict walks (the
    staged_burn_from_ignition from the parts' ignition stack, the firing
    count of the attached stages); the landing reserve part keeps the
    menu's load-form corner (the corner lemma)."""
    sim = _sim()
    ship = _uniform(sim, "E-U1", star=MENU_STAR, planet=MENU_PLANET)
    verdict = sim._orbit_strand_state(ship)
    theta = sim._burn_throttle(ship, None)
    best = None
    for cand in sim._hop_candidates(ship):
        tgt = sim.planet(cand["planet_id"])
        land = _menu_landing_ticket(sim, ship, tgt)
        if land is None:
            continue
        fuel_dep = staged_burn_from_ignition(
            cand["ignition_kg"],
            cand["dv_ms"],
            ship.burn_ue_eff_ms(None, theta),
            ship._firing_stages_n(),
        )
        price = (fuel_dep + land[1]) * (1.0 + ship.tank_leak_frac)
        if best is None or price < best:
            best = price
    assert best is not None
    assert verdict["hop_min_kg"] == pytest.approx(best, rel=1e-12)


# ---------------- (f) the nav correction is a full cluster burn -------------


def test_f_nav_correction_is_a_full_cluster_burn(monkeypatch):
    """F-3 / §12.8 (f): the designed mid-flight correction prices, debits,
    banks hours and draws power through book_cluster_burn -- price == debit
    by the FIRING set's flow shares, hours on EVERY firing stage, and a None
    booking leaves the correction UNPAID (the NAV_CORRECTION_DEFICIT
    semantics, preserved verbatim).

    RED today on the PAID half: the correction prices the seq book with a
    shed credit, debits by WALK shares (the genome's tank fracs 0.3/0.7 of a
    48 294 kg ticket) instead of the flow shares, and banks hours on stage 0
    only.  The UNPAID half runs first and is GREEN -- it must stay green.

    Theta note: this stack's only electric stage is stage 0 (the chemical
    bus demands nothing), so the stage-0 and whole-set demand conventions
    coincide; the scene pins theta == 1.0 as a guard."""
    monkeypatch.setattr(navigation, "NAV_UNCERTAINTY", True)
    sim = _sim()

    # --- the UNPAID branch is preserved: no bookable subset -> the correction
    # stays unpaid, the event fires, nothing is drawn and nothing banks.
    ship2 = _designed(sim, "F-2")
    ship2.state = "TRANSIT"
    ship2.set_tanks(ship2.fuel_cap_kg, per_stage=(5_000.0, 5_000.0))
    ship2.nav_eps = 0.01
    ship2.nav_dv_ms = 300_000.0
    sim.drain_events()
    fuel_before = ship2.fuel_kg
    books_before2 = [list(ship2._stage_ledger(j)) for j in range(2)]
    sim._nav_correction_burn(ship2)
    events2 = sim.drain_events()
    assert any(e.get("event") == "NAV_CORRECTION_DEFICIT" for e in events2)
    assert ship2.fuel_kg == pytest.approx(fuel_before, rel=1e-12)
    for j in range(2):
        assert ship2._stage_ledger(j) == books_before2[j]

    # --- the PAID half (RED today): price == flow-share debit, hours on the
    # whole firing set.
    ship = _designed(sim, "F-1")
    ship.state = "TRANSIT"
    ship.nav_eps = 0.01
    ship.nav_dv_ms = 300_000.0
    corr_dv = correction_dv_ms(ship.nav_dv_ms, ship.nav_eps)
    assert corr_dv == pytest.approx(3000.0, rel=1e-12)  # the linearization
    theta_corr = sim._burn_throttle(ship, None)
    assert theta_corr == 1.0  # scene guard: unthrottled at this station
    # N52 (V-19, dated): the correction books the REAL ignition stack
    # (the whole tank the craft carries in transit)
    m0_corr = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    booking = ship.book_cluster_burn(m0_corr, corr_dv, theta_corr)
    assert booking is not None, "scene guard: the correction is bookable"
    fire, fuel_req, _ue, _thrust, _demand = booking
    before = [ship.stage_fuel_kg(j) for j in fire]
    books_before = [list(ship._stage_ledger(j)) for j in fire]
    sim.drain_events()
    sim._nav_correction_burn(ship)
    events = sim.drain_events()
    assert any(e.get("event") == "SHIP_CORRECTION_BURN" for e in events)
    # the debit: every firing stage's own tank by its flow share of the
    # booking's fuel_req (the same split draw_cluster_fuel makes)
    shares = ship.cluster_flow_shares(fire, theta_corr)
    for k, j in enumerate(fire):
        assert before[k] - ship.stage_fuel_kg(j) == pytest.approx(
            fuel_req * shares[k], rel=1e-6, abs=1e-3
        )
    # the hours: EVERY firing stage banked the correction's seconds (the
    # whole set fired one real time)
    for k, j in enumerate(fire):
        assert any(
            s2 > s1
            for s1, s2 in zip(
                books_before[k], ship._stage_ledger(j), strict=True
            )
        ), f"stage {j} fired but banked no hours"


# ---------------- (g) the designed ascent is keep-all ------------------------


def test_g_designed_ascent_ticket_is_keep_all():
    """F-2 / §12.8 (g): the designed surface_burn_ticket_seq prices the
    keep-all sequence -- a manual bisection over the kernel's own forward
    staged_delta_v_seq_kms(..., keep=(True,)*n) inside the SAME Meshchersky
    dv fixed point -- and the keep-all price is >= the old shed-credit price
    (the credit priced a shed no execution performs; F-2 removes it).

    The pin prices the ticket through the environment's public signature
    (the one recall()/the observation/launch_plan call), so the core is free
    to add an explicit keep parameter or bake keep-all in -- the contract is
    the PRICE.  RED today: the ticket is the shed-credit fixed point
    (24 318 kg vs the keep-all 44 281 kg on this stack)."""
    sim = _sim()
    ship = _designed(sim, "G-1")
    planet = sim._ship_planet(ship)
    v_orb = low_orbit_speed_ms(planet)
    g_ms2 = surface_gravity_ms2(planet)
    basis = ship.ascent_burn_basis()
    assert basis is not None  # the designed bottom-up launch geometry
    thrust_lift, _j0, ue_seq, fracs = basis
    final_mass = ship.dry_kg + ship.hold_kg
    ticket = surface_burn_ticket_seq(
        final_mass, v_orb, thrust_lift, g_ms2, ue_seq, fracs, phase="ascent"
    )
    assert ticket is not None, "scene guard: the stack lifts from this world"
    n = len(ue_seq)
    keep_all = _seq_ticket_oracle(
        final_mass, v_orb, thrust_lift, g_ms2, ue_seq, fracs, (True,) * n
    )
    shed_credit = _seq_ticket_oracle(
        final_mass, v_orb, thrust_lift, g_ms2, ue_seq, fracs, None
    )
    assert keep_all is not None and shed_credit is not None
    # the ticket IS the keep-all fixed point (both sides: the dv and the pool)
    assert ticket[0] == pytest.approx(keep_all[0], rel=1e-9)
    assert ticket[1] == pytest.approx(keep_all[1], rel=1e-9)
    # the honest direction: keeping the structure costs at least the old price
    assert ticket[1] >= shed_credit[1]


# ---------------- (h) the uniform byte-identity fence ------------------------


def test_h_uniform_paths_stay_the_legacy_expressions(monkeypatch):
    """§12.8 (h) (GREEN today and MUST STAY GREEN -- the anchors' safety
    fence): on a uniform craft every one of the four paths is the legacy
    expression bit-exactly:
      - the booking == staged_fuel_for_dv(m, dv, ue_ms, stages) (EXACT);
      - the menu row == that expression through the booking;
      - the nav correction debits the single pool by the legacy price;
      - the ascent is the legacy single-family surface_burn_ticket (the
        designed seq machinery never engages: ascent_burn_basis() is None)."""
    monkeypatch.setattr(navigation, "NAV_UNCERTAINTY", True)
    sim = _sim()
    ship = _uniform(sim, "H-1")  # sol-p1, the default NTP craft
    # N52 (V-19, dated re-pin): the uniform fence's byte-identity is now
    # against the kernel's own V-19 forms (the anchors rotated 202531a):
    # the booking == staged_burn_from_ignition (the C3-3 self-consistent
    # bisection); the landing corners and the worst-case ascent quote
    # KEPT the legacy load forms (the corner lemma) and stay byte-exact.
    # (1) the booking is the kernel's uniform fly expression, EXACT float
    # equality, from the REAL ignition stack
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == "sol-p2"
    )
    theta = sim._burn_throttle(ship, None)
    booking = ship.book_cluster_burn(
        parts["ignition_kg"], parts["dv_ms"], theta
    )
    assert booking is not None
    assert booking[0] == ()
    assert booking[1] == staged_burn_from_ignition(
        parts["ignition_kg"], parts["dv_ms"], ship.ue_ms, ship.stages
    )
    # (2) the menu row is the same expression (through the booking)
    menu = sim.reachable_targets(ship)
    row = next(r for r in menu if r["planet_id"] == "sol-p2")
    land = _menu_landing_ticket(sim, ship, sim.planet("sol-p2"))
    assert land is not None
    assert row["fuel_kg"] == round(
        (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac), 1
    )
    # (3) the nav correction debits the single pool by the FLY price
    ship.nav_eps = 0.01
    ship.nav_dv_ms = 1_000_000.0
    corr_dv = correction_dv_ms(ship.nav_dv_ms, ship.nav_eps)
    corr_fuel = staged_burn_from_ignition(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, corr_dv, ship.ue_ms,
        ship.stages,
    )
    sim.drain_events()
    fuel_before = ship.fuel_kg
    sim._nav_correction_burn(ship)
    events = sim.drain_events()
    assert any(e.get("event") == "SHIP_CORRECTION_BURN" for e in events)
    assert ship.fuel_kg == pytest.approx(
        max(0.0, fuel_before - corr_fuel - sim._leak_kg(ship, corr_fuel)),
        rel=1e-12,
    )
    # (4) the ascent stays the legacy single-family ticket (the worst-case
    # full-bay quote KEPT the load-form corner)
    assert ship.ascent_burn_basis() is None
    planet = sim._ship_planet(ship)
    ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
    legacy = surface_burn_ticket(
        ship.dry_kg + ship.hold_cap_kg,
        low_orbit_speed_ms(planet),
        thrust_sur,
        surface_gravity_ms2(planet),
        ue_sur,
        stages_sur,
        phase="ascent",
    )
    assert legacy is not None, "scene guard: the uniform craft lifts"
    obs = sim._bot_observation(ship)["ship"]
    assert obs["ascent_fuel_kg"] == round(
        legacy[1] * (1.0 + ship.tank_leak_frac), 1
    )


# ---------------- (i) observability: dv_burn_kms -----------------------------


def test_i_dv_burn_kms_published_on_designed_stacks():
    """F-5 / §12.8 (i), the designed half: the ship observation block AND the
    blueprint totals publish dv_burn_kms -- the ATOMIC dv the current stack
    can reach with its current tanks in ONE parallel burn:
    ue_mix*ln((dry+hold+fuel)/(dry+hold)) over the firing set (the rated
    mixture; at this station the live theta is exactly 1.0, so the rated and
    live readings coincide -- the scene is convention-proof).  RED today:
    the field exists on neither surface.

    Ambiguity resolved here (documented, not delegated): "fuel" is read as
    the FIRING set's own tank stocks (the stages whose engines would burn);
    on this fixture that sum equals ship.fuel_kg.  dv_budget_kms keeps its
    legacy values on both surfaces."""
    sim = _sim()
    ship = _designed(sim, "I-1", star=MENU_STAR, planet=MENU_PLANET)
    assert sim._burn_throttle(ship, None) == 1.0  # scene guard (see above)
    fire = ship.burn_set_stages(None)
    ue_mix = ship.set_ue_eff_ms(fire, 1.0)
    stock = sum(ship.stage_fuel_kg(j) for j in fire)
    oracle_kms = (
        ue_mix
        * math.log(
            (ship.dry_kg + ship.hold_kg + stock) / (ship.dry_kg + ship.hold_kg)
        )
        / 1000.0
    )
    # the ship observation block carries the new self-descriptive field
    obs = sim._bot_observation(ship)["ship"]
    assert "dv_burn_kms" in obs, "the designed ship block must publish it"
    assert obs["dv_burn_kms"] == pytest.approx(oracle_kms, abs=0.01)
    # the blueprint totals carry it too (where dv_budget_kms lives)
    totals = ship.blueprint_view(sim)["totals"]
    assert "dv_burn_kms" in totals, "the blueprint totals must publish it"
    assert totals["dv_burn_kms"] == pytest.approx(oracle_kms, abs=0.01)
    # additive only: dv_budget_kms is the unchanged legacy value
    assert obs["dv_budget_kms"] == _json_kms(ship.dv_budget_kms(), 2)
    assert totals["dv_budget_kms"] == ship._blueprint_dv_rounded(True, False)


def test_i_uniform_observation_publishes_nothing_new():
    """F-5 / §12.8 (i), the uniform half (GREEN, the anchor fence): the
    uniform craft's observation/blueprint blocks gain NO new key and their
    dv_budget_kms keeps the legacy value."""
    sim = _sim()
    ship = _uniform(sim, "I-U1")
    obs = sim._bot_observation(ship)["ship"]
    totals = ship.blueprint_view(sim)["totals"]
    assert "dv_burn_kms" not in obs
    assert "dv_burn_kms" not in totals
    assert obs["dv_budget_kms"] == _json_kms(ship.dv_budget_kms(), 2)
    assert totals["dv_budget_kms"] == ship._blueprint_dv_rounded(True, False)


# ---------------- (j) the giant-exit reserve reads the booking ----------------


def test_j_giant_exit_reserve_equals_the_booking(real_env):
    """F-4 / §12.8 (j): the anti-stranding reserve for a NON-LANDABLE target
    -- the cheapest Hohmann from the giant's orbit to a landable world of
    the same star -- equals the MIN over candidates of
    book_cluster_burn(final_mass, dv, theta_exit)'s fuel_req, with the theta
    the reserve itself computes (the bus stage's throttle at the giant's
    flux).  RED today: the reserve prices the menu's third book
    (296 223.2 kg) while the bookable floor is 72 842.3 kg.

    Needs the MEASURED solar system (the legacy generation has no
    non-landable giants) -- the test_earth_launch real_env contract."""
    sim = SimState.create(seed=SEED)
    ship = _designed(sim, "J-1", star="sol", planet="sol-earth")
    giants = [q for q in sim.planets_by_star["sol"] if not q.landable]
    assert giants, "scene guard: the measured sol carries the giants"
    giant = giants[0]
    final_mass = ship.dry_kg + ship.hold_kg
    t_star = sim.stars.get(giant.star_id)
    theta_exit = sim._burn_throttle_at(
        ship,
        ship.bus_stage_index,
        local_flux_w_m2(
            t_star.luminosity_solar if t_star else 1.0, giant.a_au
        ),
    )
    candidates = [
        q for q in sim.planets_by_star[giant.star_id] if q.landable
    ]
    mu = star_mu(sim.stars[giant.star_id])
    best = None
    for q in candidates:
        dv_ms, _t = hohmann(giant.a_au, q.a_au, mu)
        # N52 (V-19, dated -- the corner-collapse lemma, canon 23.1 F4):
        # the reserve is a THRESHOLD: the minimal-load corner pool rides and
        # burns to the end mass, and the booking prices the corner-ignition
        # stack final_mass + pool_load (the bisection root and the load
        # form agree at the corner; the survivor price when a stage drops)
        pool_load = ship.staged_fuel(final_mass, dv_ms)
        if math.isinf(pool_load):
            continue
        booking = ship.book_cluster_burn(
            final_mass + pool_load, dv_ms, theta_exit
        )
        if booking is not None and (best is None or booking[1] < best):
            best = booking[1]
    assert best is not None, "scene guard: one exit is bookable"
    assert sim._giant_exit_fuel(ship, giant, final_mass) == pytest.approx(
        best, rel=1e-6
    )


# ---------------- (k) the bot mirror prices the same keep-all ascent ---------


def test_k_bot_mirror_prices_the_keep_all_ascent():
    """F-6 / §12.8 (k): my_bot._surface_ticket_seq prices the SAME keep-all
    designed ascent the environment's surface_burn_ticket_seq prices -- one
    mirror, one commit (LESSONS §7).

    RED today, for a compound reason the core must fix in the same commit:
    the mirror answers None on the convergent scene (its fixed-point break
    path never sets a result -- the inverted-convergence defect that also
    starves the bot's designed-children design gate of every liftable
    designed ascent), and where its books answer at all the fuel walk is the
    shed-credit one.  The pin tolerates the mirror's coarser fixed-point
    stop (1 kg vs the environment's 1e-6 kg).  The environment's own keep-all
    anchor is pinned by (g); it is re-checked at the end of this test so the
    mirror identity is never asserted against an unverified anchor."""
    sim = _sim()
    ship = _designed(sim, "K-1")
    planet = sim._ship_planet(ship)
    v_orb = low_orbit_speed_ms(planet)
    g_ms2 = surface_gravity_ms2(planet)
    basis = ship.ascent_burn_basis()
    assert basis is not None
    thrust_lift, _j0, ue_seq, fracs = basis
    final_mass = ship.dry_kg + ship.hold_kg
    n = len(ue_seq)
    keep_all = _seq_ticket_oracle(
        final_mass, v_orb, thrust_lift, g_ms2, ue_seq, fracs, (True,) * n
    )
    assert keep_all is not None
    # the MIRROR first (the pin's subject): it must ANSWER the convergent
    # designed ascent and price the keep-all ticket (the bot mirror takes ue
    # in km/s -- the units/my_bot.py convention)
    bot = Bot(
        ship_id=ship.id,
        intel=sim._intel,
        rng=DeterministicRng(None),
        genome=None,
    )
    mirror = bot._surface_ticket_seq(
        final_mass,
        v_orb,
        thrust_lift,
        g_ms2,
        tuple(u / 1000.0 for u in ue_seq),
        fracs,
        "ascent",
    )
    assert mirror is not None, (
        "the mirror must ANSWER the convergent designed ascent (its "
        "fixed-point break path never sets a result today)"
    )
    assert mirror[1] == pytest.approx(keep_all[1], abs=2.5)
    assert mirror[0] == pytest.approx(keep_all[0], abs=0.5)
    # the anchor the identity refers to: the environment prices the SAME
    # keep-all ticket (the (g) contract, re-checked here)
    env_ticket = surface_burn_ticket_seq(
        final_mass, v_orb, thrust_lift, g_ms2, ue_seq, fracs, phase="ascent"
    )
    assert env_ticket is not None
    assert env_ticket[1] == pytest.approx(keep_all[1], rel=1e-9)
    assert env_ticket[0] == pytest.approx(keep_all[0], rel=1e-9)
