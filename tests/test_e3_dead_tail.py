"""N48 (night 48): the E-3-completion test matrix -- the transit DEAD TAIL
in the inter design walk + the stillborn-arrival family refusal (canon 20,
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 20, commit 8a9e25a, the
contract frozen BEFORE code).

Contract source (authoritative): section 20.1, items 1-5, fixed before
the party; the kernel is NOT touched by N48 (the bot's inter design walk +
the existing cryo passive-floor estimate only).

The physics the matrix freezes:
  - thr = REACTOR_FAIL_FRACTION x REACTOR_RATED_S = 473,040,000 s = 15
    sim years of CONTINUOUS full-load cruise -- one generation of fresh
    blocks dies TOGETHER (the N46-II duplicate-wear collapse); the block
    COUNT never extends the window;
  - transit_s(fam) = euclid(star_pos[home], star_pos[target]) /
    cruise(fam) -- Class-A public intel astrometry;
  - dead_tail_s = max(0, transit_s - thr); drift = sum over the child's
    INHERITED cryo kinds (the dated canon-20 amendment: the child inherits
    the MOTHER's tanks -- a uniform mother births storable children and
    NOTHING boils; only designed-cryo lines pay the tail) of
    cryo.design_transit_drift_kg(prop x share_k, kind_k, dead_tail_s);
  - mission_fuel += drift BEFORE need_frac -> the row refuses through the
    EXISTING need_frac > fuel_hi family break (no special rule);
  - [Fix 1] an inter family whose converged row booked NO arrival (V7=None
    AND the legacy target landing=None) is refused -- the stillborn
    missionary of canon 19.2 H-6 / the expansion TZ 4.3, the class the
    night-46 finding demanded the search itself must stop proposing.

The closed-form numbers (alpha-cen 4.37 ly, the NTP cruise 8 km/s -- the
night-46 corpus geometry family; derived in-test from the SAME primitives
the walk reads, never hard-coded magic):
  transit_s ~ 5.17e12 s, tail_s ~ 5.17e12 s (the 15-year window is a
  1e-5 correction), and the passive boil of a 435,960 kg LH2 tank over
  the tail is ~3.96 Mt -- a 3-4 order refusal against any feasible tank.
"""

from __future__ import annotations

import math
import os
import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.engineering import cryo
from vnp_sim.universe.propulsion import (
    REACTOR_FAIL_FRACTION,
    REACTOR_RATED_S,
)
from vnp_sim.universe.sim import (
    LIGHT_YEAR_M,
    SimState,
)

NTP = "nuclear-thermal"
ION = "electric-ion"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=42)


def _spawn(sim: SimState, pid: str, ship_id: str, engine: str,
           kinds: tuple[str, ...] = ()):
    """The evo_v2 fixture shape (the designed-cryo variant rides the
    full designed stack -- kinds ride designed lineages only)."""
    from vnp_sim.universe.genome import Genome

    genome = Genome(
        engine_name=engine, stages=4, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.6, hold_frac=2.0, engines=2,
        stage_engines=(engine,) * 4 if kinds else (),
        stage_fuel_frac=(0.25,) * 4 if kinds else (),
        stage_tank_kinds=kinds,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "sol", pid, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = 350_000.0
    return ship


def _bot(sim: SimState, ship):
    from vnp_sim.units.my_bot import Bot
    from vnp_sim.universe.bots import DeterministicRng

    return Bot(ship_id=ship.id, intel=sim._intel,
               rng=DeterministicRng(None), genome=None)


def _dist_m(sim: SimState, a: str, b: str) -> float:
    pa = pb = None
    for s in sim._intel["stars"]:
        if s["id"] == a:
            pa = s["position"]
        if s["id"] == b:
            pb = s["position"]
    assert pa is not None and pb is not None
    return math.dist(pa, pb) * LIGHT_YEAR_M


# --- the closed form (20.1 items 1-3) ----------------------------------------


def test_the_block_window_is_fifteen_continuous_years() -> None:
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    assert thr == pytest.approx(473_040_000.0)  # 15 sim years, one book
    # the SP-100 class source: REACTOR_RATED_S is the 10-year full-load
    # rating (AIAA 1991-3588) and the hard fail sits at 1.5x -- the SAME
    # constants the kernel cascade reads (one home).
    assert REACTOR_RATED_S == pytest.approx(315_360_000.0)
    assert REACTOR_FAIL_FRACTION == pytest.approx(1.5)


def test_the_alpha_cen_dead_tail_number() -> None:
    """The canon geometry: sol -> alpha-cen at the NTP cruise. The tail
    is the transit minus the 15-year block window; the passive boil of a
    full corpus tank (435,960 kg LH2 -- the night-46 probe-03-c1 tank)
    over the tail is the honest multi-megaton refusal."""
    sim = _sim()
    dist = _dist_m(sim, "sol", "alpha-cen")
    v = 8_000.0  # CRUISE_STAR_BY_ENGINE[nuclear-thermal] -- the mirror of
    # the kernel's CRUISE_CAP_MS (one table; pinned in my_bot's header)
    transit_s = dist / v
    tail_s = max(0.0, transit_s - REACTOR_FAIL_FRACTION * REACTOR_RATED_S)
    # the transit is ~164 thousand years: a 3.5-order multiple of the
    # 15-year block window -- the physics verdict, not a tuning outcome.
    assert transit_s / (REACTOR_FAIL_FRACTION * REACTOR_RATED_S) > 1e3
    drift = cryo.design_transit_drift_kg(435_960.0, "LH2", tail_s)
    # the megaton class: no feasible tank covers it (the fuel_hi ceiling
    # is 1.6 x 435,960 ~ 7e5 kg -- the tail exceeds it by 3+ orders).
    assert drift > 1e8
    assert drift < 1e10  # ...and it is not an absurd divergent number


def test_xenon_and_storable_read_exactly_zero_tail() -> None:
    """The N48 pair gate: xenon and storable are not cryo reagents -- a
    tank of either never boils in the model, so the tail price of an
    all-xenon / all-storable child is EXACTLY zero."""
    assert cryo.design_transit_drift_kg(435_960.0, "xenon", 5.0e12) == 0.0
    assert cryo.design_transit_drift_kg(435_960.0, "storable", 5.0e12) == 0.0


# --- the inherited-kinds gate (the dated canon-20 amendment) -----------------


def test_uniform_mother_pays_no_tail_her_children_inherit_storable() -> None:
    """The uniform fixture: her design dict carries no tank kinds, the
    child inherits the substance-blind legacy storable convention and
    NOTHING boils over the millennia -- the walk must price NO tail and
    the NTP inter row closes with the V7 arrival booking (the pre-party
    behavior, byte-identical: this is the pipeline that flew the corpus
    FLEET1000 and the E-3 departure proof)."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    bot = _bot(sim, mom)
    calls: list[tuple] = []
    orig = cryo.design_transit_drift_kg

    def traced(cap, kind, t):
        calls.append((cap, kind, t))
        return orig(cap, kind, t)

    cryo.design_transit_drift_kg = traced
    try:
        o = bot._norm(sim._bot_observation(mom))
        assert bot._child_target_star(o) == "alpha-cen"
        d = bot._child_design(o)
    finally:
        cryo.design_transit_drift_kg = orig
    assert calls == [], "a uniform (storable-inheriting) child never boils"
    assert d["engine"] == NTP
    # the V7 arrival closure is booked: the returned inter row CAN land
    # on the target at the dry mass (the canon 19.3 booking-only final)
    worlds = bot.by_star.get("alpha-cen", [])
    assert worlds
    assert any(
        bot._surface_ticket(
            d["dry_kg"], _w.get("v_orb", 0.0),
            d["engines"] * 3200.0 * 1000.0,  # ENGINE_THRUST_KN[NTP]
            _w.get("g", 0.0), 8.72, d["stages"], "landing",
        ) is not None
        for _w in worlds
        if _w.get("v_orb", 0.0) > 0.0 and _w.get("g", 0.0) > 0.0
    )


def test_designed_lh2_mother_pays_the_tail_and_falls_to_the_reserve() -> None:
    """The designed-LH2 fixture: her children INHERIT LH2 tanks, the alpha-
    cen cruise boils them passively for ~164 thousand years after the ZBO
    blocks die -- the tail breaks the NTP and chemical inter rows (megaton
    drift vs the ~7e5 kg tank ceiling), the ion row is refused by the
    arrival check, and the walk returns the honest PASS-2 INTRA RESERVE."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP, kinds=("LH2",) * 4)
    bot = _bot(sim, mom)
    calls: list[tuple] = []
    orig = cryo.design_transit_drift_kg

    def traced(cap, kind, t):
        calls.append((cap, kind, t))
        return orig(cap, kind, t)

    cryo.design_transit_drift_kg = traced
    try:
        o = bot._norm(sim._bot_observation(mom))
        assert bot._child_target_star(o) == "alpha-cen"
        d = bot._child_design(o)
    finally:
        cryo.design_transit_drift_kg = orig
    # the tail WAS priced on the inherited LH2 kind of the cryo families
    assert calls, "the designed-LH2 child's inter rows must price the tail"
    assert all(kind == "LH2" for _cap, kind, _t in calls), (
        "the NTP row inherits an all-LH2 tankage (share 1.0)"
    )
    tail_s = calls[0][2]
    # the priced tail is the alpha-cen transit minus the 15-year window
    dist = _dist_m(sim, "sol", "alpha-cen")
    expect_tail = dist / 8_000.0 - REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    assert tail_s == pytest.approx(expect_tail, rel=1e-9)
    # the megaton drift on the priced row: the family break fires
    assert any(orig(cap, kind, t) > 1e6 for cap, kind, t in calls)
    # and the walk fell to the INTRA reserve: the returned design books
    # a HOME-world landing (the richest other sol world), not an
    # alpha-cen arrival -- its mission lives at home
    tgt_worlds = bot.by_star.get("sol", [])
    landed = False
    for w in tgt_worlds:
        if w["id"] == o["ship"]["planet"]:
            continue
        tk = bot._surface_ticket(
            d["dry_kg"] + d.get("hold_frac", 0.68) * 400_000.0,
            w.get("v_orb", 0.0), d["engines"] * 3200.0 * 1000.0,
            w.get("g", 0.0), 8.72, d["stages"], "landing",
        )
        if tk is not None:
            landed = True
            break
    assert landed, "the reserve must be able to land at home loaded"
    # the inter pipeline for THIS mother is empty: no family closed it
    # (the design is the reserve -- dry/tank are the intra class numbers)
    # [DATED RE-PIN -- N56 (canon 25.3 p.1), 2026-12-27]: the assembly
    # class floor sizes the INTRA RESERVE TOO (the env's delta_v_short
    # gate is class-universal) -- the reserve's tank now runs AT the
    # fuel_hi cap (measured scripts/n56_repin_probe.py P4: frac 1.6,
    # the class floor 1.6492 with the 1.15 margin -- the unmargined
    # floor 1.434 fits, dv 21.026 >= 20, class-legal). The reserve stays
    # the intra answer: the tank is the class floor's, NOT an inter
    # booking (the tail-priced inter rows all broke -- the asserts
    # above carry the megaton-drift evidence).
    assert d["fuel_frac"] <= 1.6


def test_von_cryo_gate_off_keeps_the_pre_party_books() -> None:
    """VON_CRYO=0 is the differential hatch: the whole cryo block (the
    N43 ZBO booking AND the N48 tail) is skipped -- the designed-LH2
    mother's inter row closes exactly like the uniform mother's (no
    booking, no tail, the V7 arrival)."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP, kinds=("LH2",) * 4)
    bot = _bot(sim, mom)
    saved = os.environ.get("VON_CRYO")
    calls: list[tuple] = []
    orig = cryo.design_transit_drift_kg

    def traced(cap, kind, t):
        calls.append((cap, kind, t))
        return orig(cap, kind, t)

    cryo.design_transit_drift_kg = traced
    try:
        os.environ["VON_CRYO"] = "0"
        cryo.CRYO = False
        o = bot._norm(sim._bot_observation(mom))
        d = bot._child_design(o)
    finally:
        cryo.design_transit_drift_kg = orig
        if saved is None:
            os.environ.pop("VON_CRYO", None)
        else:
            os.environ["VON_CRYO"] = saved
        cryo.CRYO = os.environ.get("VON_CRYO", "1") != "0"
    assert calls == [], "the gate-off path prices no tail"
    assert "reactor_blocks" not in d, "the gate-off path books no blocks"
    assert d["engine"] == NTP  # the inter row closes as before the party


# --- [Fix 1] the stillborn-arrival refusal ------------------------------------


def test_the_stillborn_ion_inter_row_is_refused_not_returned() -> None:
    """The uniform mother with PROVEN ion evidence: the ranked ion family
    is tried first, its inter row converges on the burn alone -- NO
    arrival can be booked anywhere on the target (an ion cluster cannot
    arrest on any real g) -- and post-N48 the row is REFUSED: the walk
    descends to the first family whose row books an arrival. Pre-N48 this
    exact scene returned the ion stillborn (the night-23 evo_v2 pin rode
    on it); the honest winner is the NTP inter row with the V7 booking.
    """
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    bot = _bot(sim, mom)
    obs = sim._bot_observation(mom)
    proven = dict(obs, fleet=[{"engine": ION, "visited_stars_n": 2,
                               "hops": 1}])
    o = bot._norm(proven)
    assert bot._child_target_star(o) == "alpha-cen"
    # the physics behind the refusal: no alpha-cen world accepts the ion
    # cluster even empty -- the arrival mirror of the kernel's land_ok
    assert bot._worlds_land_ticket(
        "alpha-cen", 254_020.0, 15 * 3.30, 41.1, 5
    ) is None
    d = bot._child_design(o)
    assert d["engine"] == NTP, (
        "the ranked ion row is refused (no arrival booked); the walk "
        "descends to the first family that CAN close the mission"
    )
    # ...and the returned row is the INTER design: it books the arrival
    worlds = bot.by_star.get("alpha-cen", [])
    assert any(
        bot._surface_ticket(
            d["dry_kg"], _w.get("v_orb", 0.0),
            d["engines"] * 3200.0 * 1000.0, _w.get("g", 0.0),
            8.72, d["stages"], "landing",
        ) is not None
        for _w in worlds
        if _w.get("v_orb", 0.0) > 0.0 and _w.get("g", 0.0) > 0.0
    )


# --- the E-3 multi-design verdict table (the acceptance scenario) --------------


def test_the_verdict_table_fixed_mission_all_families() -> None:
    """The E-3 multi-design variety pin (TZ-AUTONOMOUS-INTERSTELLAR-
    EXPANSION §7: 'several construction types verified' -- verified as
    HONEST VERDICTS, not births). Fixed mission: sol -> alpha-cen.

    VERDICT TABLE (the physics each row reads):
      - uniform-storable NTP:  the inter row CLOSES (V7 arrival booked,
        no boil -- the pipeline that flew the corpus and the E-3 proof);
      - designed-LH2 NTP:     REFUSED by the N48 dead tail (megatons of
        passive boil after the block deaths -- the 8.2 Mt class of the
        night-46 finding, priced by the search itself);
      - designed-LH2 chemical: REFUSED by the same tail (3.5 km/s cruise:
        the transit is ~4.4x longer, the drift is proportionally dearer);
      - ion (xenon, any mother): zero drift but REFUSED by the arrival
        closure (no world of the target accepts the ion cluster).
    """
    sim = _sim()
    # (a) the uniform row closes the inter mission
    mom_u = _spawn(sim, "sol-p1", "M-1", NTP)
    bot_u = _bot(sim, mom_u)
    d_u = bot_u._child_design(bot_u._norm(sim._bot_observation(mom_u)))
    assert d_u["engine"] == NTP
    # (b) the designed-LH2 line falls to the intra reserve (the inter
    # rows of BOTH cryo families died by the tail -- the previous pin)
    mom_l = _spawn(sim, "sol-p2", "M-2", NTP, kinds=("LH2",) * 4)
    bot_l = _bot(sim, mom_l)
    d_l = bot_l._child_design(bot_l._norm(sim._bot_observation(mom_l)))
    # the reserve is the intra class: its tank covers the intra hop + the
    # home-world arrival, and it never books an alpha-cen arrival
    intra = bot_l._staged_fuel(
        d_l["dry_kg"], 16.0, 8.72, d_l["stages"],
    )
    assert intra + 50_000.0 < d_l["fuel_frac"] * 435_960.0
    # (c) the ion family never closes ANY inter mission: its pair is
    # empty (xenon is no cryo reagent -- no tail), but its arrival is
    # None everywhere (the mirror scan)
    for w in bot_l.by_star.get("alpha-cen", []):
        if w.get("v_orb", 0.0) > 0.0 and w.get("g", 0.0) > 0.0:
            assert bot_l._surface_ticket(
                200_000.0, w["v_orb"], 15 * 3.30, w["g"], 41.1, 5,
                "landing",
            ) is None
