"""N47-S1 (night 47): the test matrix of the E-2 batch -- the frozen
interstellar-expansion contract of canon 19 (docs/TZ-PHYSICAL-ENGINEERING-REALISM.md
section 19, commit 7092ca7, written BEFORE code).

Contract source (authoritative): section 19.3, items F-1..F-4, fixed before
the party; the kernel is NOT touched by E-2 (bot walk + mirrors only).
Diagnosis: section 19.2 (H-1..H-6 with numbers; H-5 is THE cause: the poisoned
single-stage fallback + the local freeze; H-6 the blind design channel).

The scene this matrix freezes (19.1): seed 42, 3 bot probes; the gen-2 child
probe-03-c1 carries target wolf-359 and the tank exactly 435,960 kg, hold
145,880 kg, dry 140,807 kg, 5 stages, one 4.44 MN nuclear-thermal module
(the NERVA quad), ue 8.72 km/s, cruise_star 8.0 km/s -> interstellar
dv 16 km/s.  The REAL measured universe (the conftest battery default is the
legacy generation; the E-1 scene ran the real one -- wolf-359-p1 g=13.666 /
v_orb=10,041.9 m/s, alpha-cen-p1 g=19.275 / v_orb=13,371.6 m/s), so every
scene test carries the `real_env` fixture (the tests/test_cryo_drift.py
precedent).

Oracle numbers (canon 19.2, all re-derived on HEAD by this file's own
mirrors and by the kernel's staged_fuel_for_dv / surface_burn_ticket):
  - staged 5-stage empty-hold departure, dry 140,807:      221,668.7 kg
  - staged 5-stage departure with hold (dry+hold 286,687): 451,323.6 kg
  - single-stage POISON (dry+hold)*(e^(16/8.72)-1):        1,509,198 / 741,246
    (the canon's 1,516,791 / 744,976 are the same formula on the mutated
    ue of the live scene; the class is identical -- a 3.4-6.8x overprice)
  - wolf-359-p1 landing empty-hold: (13,008 m/s, 155,428 kg)
  - wolf-359-p1 landing with hold: None (T/m0 = 15.5 m/s^2 vs g = 13.67:
    the descent cannot arrest)
  - the empty-hold MISSION: 221,668.7 + 155,428.3 = 377,097 <= 435,960 --
    the flight the frozen child could always have bought.

Honest red/green table (verified on HEAD 7092ca7, command
`.venv/bin/python -m pytest tests/test_e2_star_walk.py -q`):

  GREEN (8) -- pass today and MUST STAY green when the party lands (the
  mirrors are the fix's own foundation; the no-new-physics fences):
    test_old_single_stage_fallback_is_the_poison  -- TODAY-baseline: green
      on HEAD, and F-1 is EXPECTED to rotate it (the dated-differential
      precedent of night 44): it pins the defect's own algebra so the
      rotation is an explicit, dated diff, not a silent drift.  The RED
      twins below carry the post-F-1 truth.
    test_staged_fuel_mirror_equals_kernel          (F-1 pin: mirror == kernel)
    test_surface_ticket_mirror_equals_kernel      (F-2 pin: mirror == kernel)
    test_wolf359_empty_hold_mission_pays          (H-1 physics oracle)
    test_intra_hop_cost_basis_untouched            (no-new-physics fence:
      F-1 does not touch _k_sys/_hop_cost)
    test_f2_pioneer_failing_empty_basis_still_demotes (the demotion clause's
      positive direction -- green today via the poison, must stay green via
      the honest refusal)
    test_property_star_cost_monotone_in_hold       (the staged basis keeps
      the monotonicity the F-1 inverse bisection needs)
    test_property_flight_possible_deterministic_and_pure

  RED (10) -- fail on HEAD for the EXPECTED reason (the specific number or
  predicate, never an import error), pass when the party lands E-2:
    test_f1_star_cost_empty_hold_is_the_staged_ticket   741,246 != 221,669
    test_f1_star_cost_with_hold_is_the_staged_ticket  1,509,198 != 451,324
    test_f1_max_cargo_is_the_staged_inverse          -57,992 <= 0 (poison)
    test_f1_cost_of_inter_fallback_is_staged          the inf-row fallback
    test_f1_depot_target_pioneer_fallback_is_staged 335,960 != 201,382
    test_f2_flight_possible_on_the_empty_hold_basis   False, must be True
    test_f2_pioneer_passing_empty_basis_never_demotes demotes to local
    test_f4_local_promotes_on_the_honest_basis        stays local
    test_f3_child_design_arrival_closure             V7 violated (reaches
      alpha-cen, cannot land there)
    test_f3_targets_cache_carries_land_ok            the field is dropped

Contract notes pinned as tests, ambiguities NOT resolved here (no invented
behavior; the party owns the wiring):
  - "best world" of the target for the F-2 landing ticket: wolf-359 has
    exactly ONE world, so the pin is unambiguous; for multi-world stars the
    choice is the party's (the test derives the basis over the landable
    worlds of the intel cache).
  - the demotion clause of F-2 ("only when the empty-hold basis is not
    possible") reads coherently only if the pioneer_stuck branches and the
    L1781 demotion consult the empty-hold MISSION basis (departure + the
    landing reserve), not the bare departure: otherwise a pioneer whose
    target has NO landable world (alpha-cen) churns refine/jettison toward
    a departure ticket it can never complete -- the night-46 freeze in a
    new costume.  test_f2_pioneer_failing_empty_basis_still_demotes pins
    the contract's own sentence ("must demote") for exactly this wiring.
  - the mirror tolerance: the bot's _surface_ticket fixed point stops at
    |dPool| < 1.0 kg while the kernel's stops at 1e-6 kg, so the two
    mirrors may differ by up to ~1 kg BY CONSTRUCTION (the staged-fuel
    bisections agree bit-for-bit); the pin bound is 1.0 kg on the pool.
  - _max_cargo's margin: the canon "tank/margin >= ticket(dry+h)" is
    algebraically the legacy "ticket*margin <= tank"; pinned at margin=1.0
    where the two readings coincide.

No wall clock, no network, no RNG beyond the seeded universe; the whole
file runs in ~1.5 s (at most two _bot_observation menus per test, no sim
strides -- the probes spawn ORBITING and the frozen gen-2 state is
hand-set, the tests/test_birth_mobilization.py synthetic-scene precedent).
"""

from __future__ import annotations

import copy
import math

import pytest

from vnp_sim.units.my_bot import (
    CRUISE_STAR_BY_ENGINE,
    CRUISE_SYS_KMS,
    ENGINE_THRUST_KN,
    EPS_KG,
    FUEL_CAP_KG,
    HOLD_CAP_KG,
    Bot,
    _ue_of,
)
from vnp_sim.universe.bots import DeterministicRng, load_bot_class
from vnp_sim.universe.propulsion import staged_fuel_for_dv, surface_burn_ticket
from vnp_sim.universe.sim import SimState

SEED = 42          # the night-46 corpus scene seed
NTP = "nuclear-thermal"
# The frozen night-46 gen-2 geometry (canon 19.1/19.2).
DRY = 140_807.0            # the child's dry book, kg
HOLD = 145_880.0           # the eternal-mining hold, kg
FUEL_CAP = 435_960.0       # the night-46 tank, kg
FUEL_NOW = 432_264.0       # the 99% tank of the freeze, kg
UE = 8.72                  # the NTP roster exhaust velocity, km/s
DV_STAR = 16.0             # 2 x cruise_star(NTP), km/s
STAGES = 5
THRUST_N = 4_440_000.0     # ONE NTP module = the NERVA quad pod, N
WOLF = "wolf-359"
ALPHA = "alpha-cen"
# The canon 19.2 published wolf-359-p1 facts (rounded as the canon quotes
# them; the exact intel values are read via bot.by_star in the scene tests).
WOLF_G = 13.67
WOLF_VORB = 10_042.0


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_first_departure.py contract: the night-46 scene lives
    in the REAL measured universe (the battery default is the legacy
    generation via conftest; the E-1 probe and the corpus recipe ran the
    real one -- wolf-359-p1 g=13.67, alpha-cen g=19.27)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEXT", raising=False)


def _synth_bot(fuel_cap: float = FUEL_CAP) -> Bot:
    """The frozen night-46 geometry as a hand-built Bot (no sim): the pure
    pricing seams (_star_cost/_max_cargo/_staged_fuel/_surface_ticket) read
    only these attributes (the existing tests construct Bot exactly this
    way -- tests/test_n36_memo.py)."""
    bot = Bot(
        ship_id="probe-03-c1",
        intel={},
        rng=DeterministicRng(None),
        genome=None,
    )
    bot.dry = DRY
    bot.ue = UE
    bot.cruise_star = CRUISE_STAR_BY_ENGINE[NTP]  # 8.0 km/s
    bot.stages = STAGES
    bot.genome0 = {"fuel_cap_kg": fuel_cap}
    bot.margin = 1.0
    return bot


def _night46_scene():
    """The SYNTHETIC-FAST night-46 scene (canon 19.1): seed 42, three bot
    probes at the sol anchor (no sim strides -- the probes spawn ORBITING;
    the frozen gen-2 state is hand-set on probe-03, the exact numbers the
    E-1 probe measured after 2M-tick strides).  Returns (sim, ship, bot, o,
    obs): the live Bot of probe-03, its normalized observation `o` (the
    real menu included: the wolf-359-p1 row is honestly inf/land_ok=False
    with this stack -- the poisoned-fallback precondition of the freeze),
    and the raw observation dict."""
    sim = SimState.create(seed=SEED)
    bot_class = load_bot_class()
    for _ in range(3):
        sim.spawn_bot_ship(bot_class)
    ship = sim.ships["probe-03"]
    ship.state = "ORBITING"
    ship.dry_kg = DRY
    ship.hold_kg = HOLD
    ship.fuel_kg = FUEL_NOW
    ship.fuel_cap_kg = FUEL_CAP
    ship.stages = STAGES
    ship.stages_attached = 0
    ship.engines = 1
    ship.module_s = [0.0]          # ONE pristine NTP module: the 4.44 MN cluster
    ship.engine_name = NTP
    bot = ship.bot
    assert bot is not None
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    # The spawned genome is the default legacy blueprint; the frozen gen-2
    # physics is forced onto the bot's own pricing basis (the observation's
    # ship block already carries the hand-set tank/hold/cluster).
    bot.dry, bot.ue, bot.stages = DRY, UE, STAGES
    bot.cruise_star = CRUISE_STAR_BY_ENGINE[NTP]
    bot.genome0 = {"fuel_cap_kg": FUEL_CAP}
    bot.margin = 1.0
    bot.birth = {
        "star": "sol",
        "planet": ship.planet_id,
        "ships_total": 3,
        "tick": 0,
    }
    return sim, ship, bot, o, obs


# ---------------------------------------------------------------- F-1 anchors


def test_f1_the_poison_is_retired_dated_rotation() -> None:
    """[DATED ROTATION -- N47 core, E-2 F-1] Was
    test_old_single_stage_fallback_is_the_poison: the GREEN-on-7092ca7
    anchor pinning the DEFECT algebra _star_cost == (dry+hold)*
    (e^(2*cruise/ue)-1) = 741,246/1,509,198 kg on the frozen night-46
    geometry -- the 3.4-6.8x overprice of canon 19.2 (H-5a) that
    demoted pioneers with PAYABLE missions.  The E-2 party (canon 19.3
    F-1) REPLACES the fallback by design; this pin is rotated WITH THE
    DIFFERENTIAL rather than silently deleted (the night-44 precedent:
    the anchor rotation is a dated, explained event -- never a drift).

    Post-F-1 truth (the RED twins carry the equality pins):
    _star_cost is the STAGED departure ticket -- 221,669/451,324 kg --
    and the retired poison is preserved here as the DOCUMENTED history
    of the defect era, asserted against the frozen geometry one last
    time in the same arithmetic the old fallback used.
    """
    bot = _synth_bot()
    # the retired defect algebra, recomputed from first principles for the
    # record (no longer reachable through _star_cost):
    k = math.exp(DV_STAR / UE) - 1.0  # the single-stage Tsiolkovsky multiplier
    retired_poison_empty = DRY * k                     # 741,246 kg
    retired_poison_hold = (DRY + HOLD) * k             # 1,509,198 kg
    # the honest staged book that replaced it:
    assert bot._star_cost(0.0) == pytest.approx(221_669.0, abs=1.0)
    assert bot._star_cost(HOLD) == pytest.approx(451_324.0, abs=1.0)
    # the class of the retired defect (canon 19.2: a 3.4-6.8x overprice):
    assert retired_poison_empty > 3.0 * bot._star_cost(0.0)
    assert retired_poison_hold > 3.0 * bot._star_cost(HOLD)


def test_staged_fuel_mirror_equals_kernel() -> None:
    """[GREEN anchor -- the mirror discipline F-1 builds on]

    F-1 names _staged_fuel "the same staged_fuel_for_dv mirror the design
    channel already uses".  Pin the mirror == the kernel on the frozen
    geometry (the night 36/42 mirror discipline), plus the canon 19.2
    oracle numbers 221,669 / 451,324 kg.
    """
    bot = _synth_bot()
    for mass in (DRY, DRY + HOLD):
        mine = bot._staged_fuel(mass, DV_STAR, UE, STAGES)
        kern = staged_fuel_for_dv(mass, DV_STAR * 1000.0, UE * 1000.0, STAGES)
        assert mine == pytest.approx(kern, rel=1e-6)
    assert bot._staged_fuel(DRY, DV_STAR, UE, STAGES) == pytest.approx(
        221_669.0, abs=1.0
    )
    assert bot._staged_fuel(DRY + HOLD, DV_STAR, UE, STAGES) == pytest.approx(
        451_324.0, abs=1.0
    )


def test_surface_ticket_mirror_equals_kernel() -> None:
    """[GREEN anchor -- the F-2 landing-ticket mirror]

    F-2 prices the empty-hold landing via the _surface_ticket mirror on the
    published g/v_orb intel facts.  Pin the mirror == the kernel's
    surface_burn_ticket on the canon wolf-359-p1 facts, and the refusal
    twin: with the hold aboard BOTH mirrors refuse (None), exactly the
    H-1 verdict "the descent cannot arrest".

    Tolerance note (honest mirrors): the bot's fixed point stops at
    |dPool| < 1.0 kg, the kernel's at 1e-6 kg, so the pools may differ by
    up to ~1 kg BY CONSTRUCTION (the dv components agree to ~2e-7 relative).
    """
    bot = _synth_bot()
    mine = bot._surface_ticket(DRY, WOLF_VORB, THRUST_N, WOLF_G, UE, STAGES, "landing")
    kern = surface_burn_ticket(
        DRY, WOLF_VORB, THRUST_N, WOLF_G, UE * 1000.0, STAGES, "landing"
    )
    assert mine is not None
    assert kern is not None
    assert mine[0] == pytest.approx(kern[0], rel=1e-4)
    assert mine[1] == pytest.approx(kern[1], abs=1.0)
    # the refusal twin (H-1): the full-hold stack cannot arrest at wolf-359-p1
    assert (
        bot._surface_ticket(DRY + HOLD, WOLF_VORB, THRUST_N, WOLF_G, UE, STAGES, "landing")
        is None
    )
    assert (
        surface_burn_ticket(
            DRY + HOLD, WOLF_VORB, THRUST_N, WOLF_G, UE * 1000.0, STAGES, "landing"
        )
        is None
    )


def test_wolf359_empty_hold_mission_pays() -> None:
    """[GREEN anchor -- the H-1 physics oracle of canon 19.2]

    The one fact the whole contract rests on: with the hold aboard the
    wolf-359-p1 mission is honestly refused (landing None, departure
    451,324 > tank 435,960 -- the menu row is inf at ANY fill), but
    EMPTY-HOLD the mission PAYS: 221,669 + 155,428 = 377,097 <= 435,960.
    The full tank of night 46 was a SYMPTOM of eternal mining, not the
    blocker.  All numbers from the bot's own pure mirrors; must stay green
    in both worlds (the physics does not move).
    """
    bot = _synth_bot()
    departure_empty = bot._staged_fuel(DRY, DV_STAR, UE, STAGES)
    landing_empty = bot._surface_ticket(
        DRY, WOLF_VORB, THRUST_N, WOLF_G, UE, STAGES, "landing"
    )
    assert landing_empty is not None
    assert departure_empty == pytest.approx(221_669.0, abs=1.0)
    assert landing_empty == pytest.approx((13_008.0, 155_428.0), abs=2.0)
    # the empty-hold mission fits the tank (canon: 377,097 <= 435,960)
    assert departure_empty + landing_empty[1] <= FUEL_CAP
    # the full-hold mission is honestly refused on BOTH legs
    assert (
        bot._surface_ticket(DRY + HOLD, WOLF_VORB, THRUST_N, WOLF_G, UE, STAGES, "landing")
        is None
    )
    assert bot._staged_fuel(DRY + HOLD, DV_STAR, UE, STAGES) > FUEL_CAP


def test_intra_hop_cost_basis_untouched() -> None:
    """[GREEN anchor -- F-1's no-new-physics fence]

    F-1 touches ONLY the interstellar fallback: _k_sys/_hop_cost (the
    intra-system single-stage basis of _cost_of(pid, hold, inter=False))
    must keep the exact legacy algebra -- the witness/golden byte-identity
    gate depends on the intra paths not moving.
    """
    bot = _synth_bot()
    k_sys = math.exp(2.0 * CRUISE_SYS_KMS / UE) - 1.0
    assert bot._k_sys() == pytest.approx(k_sys, rel=1e-12)
    for hold in (0.0, HOLD):
        assert bot._hop_cost(hold) == pytest.approx(
            (DRY + max(0.0, hold)) * k_sys, rel=1e-12
        )
    # the _cost_of intra fallback (a pid absent from the menu cache) keeps
    # the same number -- F-1 does not touch it
    assert bot._cost_of("sol-uncached-legacy-pid", 123.0, False) == pytest.approx(
        bot._hop_cost(123.0), rel=1e-12
    )


# ----------------------------------------------------------------- F-1 (RED)


def test_f1_star_cost_empty_hold_is_the_staged_ticket() -> None:
    """[RED on HEAD] F-1: _star_cost(0.0) := _staged_fuel(dry + max(0, hold),
    2*cruise_star, ue, n_stages) -- the staged mirror basis.

    On HEAD this returns the single-stage poison 741,246 kg; the contract
    requires the kernel's staged book 221,669 kg (canon 19.2)."""
    bot = _synth_bot()
    expected = bot._staged_fuel(DRY, DV_STAR, UE, STAGES)
    assert bot._star_cost(0.0) == pytest.approx(expected, abs=1.0)
    assert bot._star_cost(0.0) == pytest.approx(221_669.0, abs=1.0)
    # the max(0, hold) guard of the contract text: a negative hold is empty
    assert bot._star_cost(-5_000.0) == pytest.approx(expected, abs=1.0)


def test_f1_star_cost_with_hold_is_the_staged_ticket() -> None:
    """[RED on HEAD] F-1: _star_cost(145,880) := _staged_fuel(286,687, 16.0,
    8.72, 5) = 451,324 kg -- NOT the poison 1,509,198 kg."""
    bot = _synth_bot()
    expected = bot._staged_fuel(DRY + HOLD, DV_STAR, UE, STAGES)
    assert bot._star_cost(HOLD) == pytest.approx(expected, abs=1.0)
    assert bot._star_cost(HOLD) == pytest.approx(451_324.0, abs=1.0)


def test_f1_max_cargo_is_the_staged_inverse() -> None:
    """[RED on HEAD] F-1: _max_cargo(margin) is the bisection inverse of the
    monotone staged price -- the max hold h with ticket(dry+h)*margin <= cap
    (canon: "tank/margin >= ticket(dry+h)").

    On HEAD the single-stage inverse is NEGATIVE (cap/k_star - dry =
    435,960/5.2643 - 140,807 = -57,992 kg): the geometry where the frozen
    child "can carry nothing" -- while the staged book honestly lifts
    ~136 t.  Pinned at margin=1.0 where the canon's and the legacy's margin
    readings coincide."""
    bot = _synth_bot()
    old_single_stage = FUEL_CAP / (math.exp(DV_STAR / UE) - 1.0) - DRY
    assert old_single_stage < 0.0  # the defect baseline (H-5a symptom)
    h = bot._max_cargo(1.0)
    assert h > 0.0, "the staged inverse must lift a positive cargo"
    assert h > old_single_stage
    # the inverse property: ticket(dry+h) fits, and h is strictly inside the
    # refused hold (ticket(dry+HOLD) = 451,324 > cap)
    assert bot._staged_fuel(DRY + h, DV_STAR, UE, STAGES) <= FUEL_CAP + 1.0
    assert h < HOLD


def test_f1_cost_of_inter_fallback_is_staged(real_env) -> None:
    """[RED on HEAD] F-1 call site 1: the _cost_of inter fallback.

    The night-46 menu quotes wolf-359-p1 honestly as inf/land_ok=False
    (landing with the 145,880 kg hold is physically impossible -- H-1),
    so _cost_of falls to the bot's own estimate: the staged book, not the
    poison."""
    _sim, _ship, bot, _o, obs = _night46_scene()
    row = next(t for t in obs["targets"] if t["planet_id"] == "wolf-359-p1")
    assert row["fuel_kg"] == float("inf")  # the H-1 menu verdict (support)
    assert bot._cost_of("wolf-359-p1", 0.0, True) == pytest.approx(
        bot._staged_fuel(DRY, DV_STAR, UE, STAGES), abs=1.0
    )
    assert bot._cost_of("wolf-359-p1", HOLD, True) == pytest.approx(
        bot._staged_fuel(DRY + HOLD, DV_STAR, UE, STAGES), abs=1.0
    )


def test_f1_depot_target_pioneer_fallback_is_staged(real_env) -> None:
    """[RED on HEAD] F-1 call site 3: the _depot_target pioneer fallback
    (the "menu did not bring the base price" branch, L2785).

    With the wolf-359 rows absent from the targets cache (the no-menu
    protocol state the fallback exists for), the pioneer's f_target must
    be the STAGED ticket of dry+hold -- 201,382 kg of remaining tank on
    this scene, not the poison-clamped 335,960 kg."""
    sim, ship, bot, _o, _obs = _night46_scene()
    ship.hold_kg = 50_000.0
    ship.fuel_kg = 100_000.0
    o = bot._norm(sim._bot_observation(ship))
    # _norm rebuilds the cache from the menu: drop the target's rows AFTER
    # it so the fallback branch (not the inf-price branch) is exercised
    for pid in [p for p, t in bot.targets.items() if t.get("star") == WOLF]:
        del bot.targets[pid]
    bot.dry, bot.ue, bot.stages = DRY, UE, STAGES
    bot.cruise_star = CRUISE_STAR_BY_ENGINE[NTP]
    bot.genome0 = {"fuel_cap_kg": FUEL_CAP}
    bot.role, bot.target_star = "pioneer", WOLF
    ticket = bot._staged_fuel(DRY + 50_000.0, DV_STAR, UE, STAGES)
    expected = max(
        0.0, min(ticket * bot.margin + EPS_KG, FUEL_CAP) - 100_000.0
    )
    assert bot._depot_target(o) == pytest.approx(expected, abs=2.0)


# ----------------------------------------------------------------- F-2 (RED)


def test_f2_flight_possible_on_the_empty_hold_basis(real_env) -> None:
    """[RED on HEAD] F-2: _star_flight_possible := (staged empty-hold
    interstellar ticket + empty-hold landing ticket at the target star's
    best world, via _surface_ticket on the published g/v_orb intel facts)
    * margin <= fuel_cap.

    The night-46 exit, as a predicate: on HEAD the poisoned fallback reads
    741,246 kg and answers False; the honest empty-hold basis is
    221,669 + 155,396 = 377,065 <= 435,960 -> True.  The child could always
    have flown by emptying its hold."""
    _sim, _ship, bot, o, _obs = _night46_scene()
    bot.role, bot.target_star = "pioneer", WOLF
    # the basis the fixed predicate must consult, derived from the bot's
    # own mirrors over the intel facts of the target's worlds (support)
    departure = bot._staged_fuel(DRY, DV_STAR, UE, STAGES)
    worlds = bot.by_star.get(WOLF, [])
    assert worlds, "the intel cache carries the target's worlds (g/v_orb)"
    landings = [
        bot._surface_ticket(DRY, w["v_orb"], THRUST_N, w["g"], UE, STAGES, "landing")
        for w in worlds
    ]
    assert any(t is not None for t in landings)
    basis = departure + min(t[1] for t in landings if t is not None)
    assert basis * bot.margin <= FUEL_CAP
    # the pinned verdict (RED: False on HEAD via the poison)
    assert bot._star_flight_possible(o) is True


def test_f2_pioneer_passing_empty_basis_never_demotes(real_env) -> None:
    """[RED on HEAD] F-2: demotion of a pioneer to local may happen ONLY when
    the empty-hold basis fails (canon 19.3, the L1781 clause).

    The night-46 freeze pattern, driven through the real _when_orbiting
    walk: the current-hold ticket does not fit (honestly: 451,324 > 435,960
    with the menu inf rows), but the empty-hold mission PAYS (377,065 <=
    435,960) -- so the pioneer must stay a pioneer and mobilize
    (refine/jettison toward the honest empty-hold ticket, F-4's existing
    branch).  On HEAD the poisoned numbers demote it to local instead --
    the irreversible demotion of the diagnosis (H-5b)."""
    _sim, _ship, bot, o, _obs = _night46_scene()
    bot.role, bot.target_star = "pioneer", WOLF
    bot._when_orbiting(o)
    assert bot.role == "pioneer", (
        "the empty-hold basis passes (377,097 <= 435,960): the night-46 "
        "demotion must not fire"
    )


def test_f2_pioneer_failing_empty_basis_still_demotes(real_env) -> None:
    """[GREEN on HEAD -- must STAY green] F-2's demotion clause, the positive
    direction: a pioneer whose empty-hold basis genuinely fails must demote.

    alpha-cen-p1 (g=19.275): the 4.44 MN NTP cluster cannot arrest the
    descent even with an EMPTY hold (the H-6 landability scan), so the
    empty-hold mission is impossible and the pioneer must free the lineage
    (role local) -- never churn refine/jettison toward a departure it can
    never complete (the freeze in a new costume).  Green today via the
    poison (both stuck branches fail); the honest wiring must keep the
    verdict.  This pin is the contract's own sentence; it forces the
    pioneer_stuck/demote branches to consult the empty-hold MISSION basis
    (departure + landing reserve), not the bare departure."""
    _sim, _ship, bot, o, _obs = _night46_scene()
    for w in bot.by_star[ALPHA]:
        landing = bot._surface_ticket(
            DRY, w["v_orb"], THRUST_N, w["g"], UE, STAGES, "landing"
        )
        assert landing is None  # the alpha-cen refusal (canon 19.2 H-6)
    bot.role, bot.target_star = "pioneer", ALPHA
    assert bot._star_flight_possible(o) is False
    bot._when_orbiting(o)
    assert bot.role == "local", (
        "no world of the target accepts the cluster even empty: the "
        "demotion clause must fire"
    )


# ----------------------------------------------------------------- F-4 (RED)


def test_f4_local_promotes_on_the_honest_basis(real_env) -> None:
    """[RED on HEAD] F-4: a local with target_star re-checks the F-2 basis
    every orbit poll and promotes to pioneer when it passes (the L1754
    branch reads the honest basis).

    The night-46 frozen child (demoted local, remembered target, 99% tank)
    must exit the freeze: on HEAD the promotion re-check reads the poison
    (741,246 > cap) and the local stays local forever -- 11,138 years of
    mining with a full tank, the exact observed pattern."""
    _sim, _ship, bot, o, _obs = _night46_scene()
    bot.role, bot.target_star = "local", WOLF
    bot._when_orbiting(o)
    assert bot.role == "pioneer", (
        "the empty-hold basis passes: the promotion must fire on the "
        "honest numbers"
    )


# ----------------------------------------------------------------- F-3 (RED)


def test_f3_child_design_arrival_closure(real_env) -> None:
    """[DATED ROTATION -- N47 core, E-2 F-3 (canon 19.3). Was: the
    "v7 or not reaches" raw-capability reading -- the HEAD-era design
    REACHED alpha-cen (ticket 256,943 <= tank 549,000) but could never
    land there: the dead-on-arrival missionary of canon 19.2 (H-6).

    The landed party changed the walk in TWO ways the raw reading can't
    see: (1) the V7 GATE -- a family whose loaded child (dry + mission
    hold) cannot land on ANY world of the assigned star is refused
    outright; (2) the PASS-2 INTRA RESERVE -- when NO family closes the
    inter arrival, the walk returns the INTRA-SYSTEM design: a child born
    able to hop, land and work AT HOME, never the missionary. The
    reserve's raw tank may still cover the inter BURN (the 20 km/s class
    floor exceeds the 16 km/s inter dv) -- but the walk never sends it
    there: the child's OWN F-2 empty-hold basis refuses alpha-cen and it
    lives as a local worker (the lineage heals over generations, not
    with dead missionaries).

    The externally-checkable property of the landed era: on THIS scene
    (alpha-cen, g=19.27 -- no wallet-feasible family closes the inter
    arrival) the returned design closes an INTRA mission at home: the
    loaded landing on a sol world exists (the night-25 trap guard) and
    the intra hop ticket fits its own tank.
    """
    sim, _ship, _bot, _o, _obs = _night46_scene()
    mother = sim.ships["probe-01"].bot
    o = mother._norm(sim._bot_observation(sim.ships["probe-01"]))
    mother.role = "mother"  # the inter_mission design branch
    tgt = mother._child_target_star(o)
    assert tgt != o["ship"]["star"], (
        "the assignment mirror must hand this child a foreign star "
        "(sol's nearest neighbour is alpha-cen on seed 42)"
    )
    # (support) the honest alpha-cen verdict: NO world of the target
    # accepts a loaded child of the key family -- the canon 19.2 H-6 scan
    worlds = mother.by_star.get(tgt, [])
    assert worlds, "the intel cache carries the target's worlds"
    loaded = mother._worlds_land_ticket(
        tgt, DRY + HOLD, THRUST_N, UE, STAGES
    )
    assert loaded is None, (
        "the frozen night-46 stack must not land on alpha-cen with cargo "
        "(g=19.27 vs the 4.44 MN cluster)"
    )
    d = mother._child_design(o)
    hold_c = d["hold_frac"] * HOLD_CAP_KG
    thrust_c = ENGINE_THRUST_KN[d["engine"]] * 1000.0 * d["engines"]
    ue_c = _ue_of(d["engine"])
    # the reserve must LIVE at home: the loaded landing on a sol world
    home = mother._worlds_land_ticket(
        "sol", d["dry_kg"] + hold_c, thrust_c, ue_c, d["stages"]
    )
    assert home is not None, (
        "the intra reserve must be able to land at home with its mission "
        "cargo (the night-25 trap: a colonizer that cannot land loaded "
        "digs itself into a surface prison)"
    )
    # and its tank covers the intra class mission (the 16 km/s hop)
    intra_ticket = mother._staged_fuel(
        d["dry_kg"], 2.0 * CRUISE_SYS_KMS, ue_c, d["stages"]
    )
    tank = d["fuel_frac"] * FUEL_CAP_KG
    assert intra_ticket + home[1][1] <= tank, (
        f"the intra reserve must book the hop + the loaded arrival inside "
        f"its own tank (intra {intra_ticket:.0f} + landing "
        f"{home[1][1]:.0f} > tank {tank:.0f})"
    )


def test_f3_targets_cache_carries_land_ok(real_env) -> None:
    """[RED on HEAD] F-3: the bot's targets cache must carry land_ok from
    the menu row -- today the field is dropped at _norm (L595-602), so the
    routing that needs it cannot even read it (routing, not physics: the
    menu has published the verdict all along).

    Pinned on the two honest rows of the scene: wolf-359-p1 refuses the
    full-hold stack (land_ok=False -- the H-1 fact) and sol-venus accepts
    it (land_ok=True); the cache must mirror the menu on both."""
    _sim, _ship, bot, _o, obs = _night46_scene()
    rows = {t["planet_id"]: t for t in obs["targets"]}
    assert rows["wolf-359-p1"]["land_ok"] is False  # the H-1 verdict (support)
    assert rows["sol-venus"]["land_ok"] is True
    for pid in ("wolf-359-p1", "sol-venus"):
        row = rows[pid]
        assert "land_ok" in bot.targets[pid], (
            f"the targets cache must carry the menu's land_ok for {pid} "
            "(today dropped at _norm)"
        )
        assert bot.targets[pid]["land_ok"] == row["land_ok"]


# ------------------------------------------------------------- property pins


def test_property_star_cost_monotone_in_hold() -> None:
    """[GREEN both worlds] The staged price is non-decreasing in the hold
    (F-1's _max_cargo is a bisection inverse -- it needs the monotonicity;
    the legacy single-stage line has it too, so the fence is green on HEAD
    and must stay green after)."""
    bot = _synth_bot()
    prev = bot._star_cost(0.0)
    for hold in (50_000.0, 100_000.0, 150_000.0, 200_000.0):
        cost = bot._star_cost(hold)
        assert cost >= prev
        prev = cost


def test_property_flight_possible_deterministic_and_pure(real_env) -> None:
    """[GREEN both worlds] Determinism/purity fence: two polls of the same
    frozen observation give the same verdict, and the predicate mutates
    neither the observation nor the ship state (the deepcopy compare; the
    E-2 party may add memo caches but never o/ship side effects)."""
    _sim, ship, bot, o, _obs = _night46_scene()
    bot.role, bot.target_star = "pioneer", WOLF
    frozen_o = copy.deepcopy(o)
    snap = {
        k: getattr(ship, k)
        for k in ("fuel_kg", "hold_kg", "fuel_cap_kg", "dry_kg", "state")
    }
    first = bot._star_flight_possible(o)
    second = bot._star_flight_possible(o)
    assert isinstance(first, bool)
    assert first == second
    assert o == frozen_o
    assert {k: getattr(ship, k) for k in snap} == snap
