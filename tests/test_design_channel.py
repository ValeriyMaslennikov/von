"""TZ-DESIGN-CHANNEL (night 22): the pilot's design channel -- the
night-17 "design wall" (remainder 2) closed.

The formulas were fixed BEFORE the code (docs/TZ-DESIGN-CHANNEL.md,
commits c8671aa/6a50afb; rev.2 folds in the parallel subagent
validation). Pinned here (the scenes were MEASURED on HEAD, the
constants recomputed in-test wherever possible):

- the pulse-wall rescue: sol-p1/M-1 (ff=1.6) -- the legacy pulse gate
  refuses the birth (326 t vs the 288 t endowment) while the exact
  environment algebra accepts it (252 t); decide() proposes the build
  and the ENVIRONMENT ACCEPTS (the pulse approximation was the only
  blocker -- rev.2 section 1a);
- the designed-mother endowment now prices the blueprint by the
  environment's exact algebra: need 168,895 vs the environment-derived
  168,894 (the pre-fix primary-family pulse decode inflated it 82.6x);
- the mother-keep wall (1.5*keep > tank) and every empty search space
  stay HONEST None -- no design conjured, the freeze preserved;
- V1/V3/V4/V6 predicates as unit contracts (no tickets / tank geometry
  / the sigma-chevron / the 20 km/s assembly gate mirrored from
  probe.py -- the live sol-p2 delta_v_short wall of the validation);
- the staged-dv mirror == the environment's staged_delta_v_kms;
- the legacy default calls are byte-identical (witness/golden live in
  the legacy path; both digests verified byte-identical after the
  slice: d8e097c9 / 807b32a3);
- determinism/replay/pickle: the search is a pure function of the
  observation, zero RNG, no new bot state.
"""

from __future__ import annotations

import pickle
import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.engineering.probe import PROBE_MISSION_DV_KMS
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
from vnp_sim.universe.propulsion import (
    engine as engine_spec,
)
from vnp_sim.universe.propulsion import (
    staged_delta_v_kms,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import SimState

NTP = "nuclear-thermal"
ION = "electric-ion"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
SEED = 42


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _mother(
    sim: SimState,
    pid: str = "sol-p1",
    *,
    ship_id: str = "M-1",
    engine: str = NTP,
    stages: int = 4,
    dry_kg: float = 260_000.0,
    fuel_frac: float = 1.6,
    hold_frac: float = 2.0,
    engines: int = 2,
    stage_engines: tuple = (),
    stage_fuel_frac: tuple = (),
    hold_kg: float = 0.0,
):
    genome = Genome(
        engine_name=engine,
        stages=stages,
        dry_kg=dry_kg,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=hold_frac,
        engines=engines,
        stage_engines=stage_engines,
        stage_fuel_frac=stage_fuel_frac,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "sol", pid, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = hold_kg
    return ship


def _bot(sim: SimState, ship):
    from vnp_sim.units.my_bot import Bot

    return Bot(
        ship_id=ship.id, intel=sim._intel, rng=DeterministicRng(None),
        genome=None,
    )


def _env_accepts(sim: SimState, ship, design, attempts: int = 80) -> bool:
    """The honest channel: the environment referees every attempt; ore is
    refunded on refusal, so the retry is the mutation redraw (E8)."""
    for _ in range(attempts):
        if sim.build_child(ship.id, design=dict(design)):
            return True
    return False


# --- the pulse-wall rescue (the night-17 class 1a wall) ---------------------


def test_pulse_wall_rescued_and_environment_accepts() -> None:
    """sol-p1, ff=1.6, night 25: the pulse-need re-derivation (the
    birth endowment is the LANDING share now) dissolved the historical
    pulse WALL in this scene -- the legacy k-transfer still overestimates
    the exact landing tickets (~1.28x, pinned), but the halved bar no
    longer clears the tank's endowment: the LEGACY gate passes, decide()
    proposes the build and the environment accepts through the full
    honest channel. The wall CLASS stays pinned by the mother-keep and
    V-predicate tests."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    pulse_need, keep = bot._endowment_need(o)
    exact_need, _ = bot._endowment_need(o, d0)
    # The k-transfer overestimate survives (the pulse is an APPROXIMATION,
    # still safely ABOVE the exact tickets -- never a discount)...
    assert exact_need < pulse_need <= 1.3 * exact_need
    # ...but the halved bar no longer walls the fat tank: the legacy gate
    # passes alongside the exact one.
    assert 0.4 * mom.fuel_kg >= pulse_need
    assert 1.5 * keep <= mom.fuel_cap_kg
    assert bot._endowment_ok(o)
    assert bot._endowment_ok(o, d0)
    # The search certifies D0 itself (the exact judgment, rev.2.1)...
    assert bot._viable_design(o, d0) == d0
    # ...decide() proposes the build...
    action = bot.decide(sim._bot_observation(mom))
    assert isinstance(action, dict) and action["type"] == "build"
    assert action["design"] == d0
    # ...and the environment ACCEPTS it (the birth guarantee + the
    # assembly gates all pass; mutations redraw until one lands).
    assert _env_accepts(sim, mom, d0)
    child = sim.ships["M-1-c1"]
    assert child.engine_name == d0["engine"]
    assert child.state == "ORBITING"


def test_mother_keep_wall_stays_honest_none() -> None:
    """The MOTHER wall (found by the night-22 probes): 1.5*her own
    landing ticket exceeds the tank -- no child design can fix
    the mother's reserve; the channel returns None and decide() does not
    propose a build. The environment would have accepted (the base
    endowment is not keep-guarded) -- the bot refuses to strand itself;
    the night-17 conservatism is preserved, not 'fixed'.

    [DATED RE-SEED -- N55 (canon 24.3 п.2/п.4), 2026-12-27]: the wall
    now binds on the POST-BUILD keep (the accepted §9.5 basis: the ore
    that becomes the child is not her landing mass; V-19's F3 field move
    had accidentally restored the raw CURRENT-mass wall via the fly
    book). The old ff=0.8 scene (hold 350 t, d0 cost ~317.5 t) honestly
    DISSOLVED on the post-build basis: 1.5*keep_post = 226.6 t <= the
    360 t cap -- the build that empties her bay makes her landing
    cheaper, and the channel may legally certify it. The wall CLASS is
    re-seeded at ff=0.35 (cap 157.5 t): there 1.5*keep_post = 225.9 t >
    cap for EVERY candidate (the post-build keep bottoms at the dry-hull
    share, 1.5*150.6 t > 157.5 t) -- measured, the search returns None
    and decide() never proposes a build (it may honestly refine toward
    her OWN fly landing -- the deploy-gate consumer, the §24.2 split)."""
    sim = _sim()
    mom = _mother(sim, fuel_frac=0.35, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    _need, keep = bot._endowment_need(o)
    assert 1.5 * keep > mom.fuel_cap_kg
    keep_post = bot._own_birth_keep_kg(o, d0)
    assert 1.5 * keep_post > mom.fuel_cap_kg
    assert bot._viable_design(o, d0) is None
    for _ in range(6):
        action = bot.decide(sim._bot_observation(mom))
        assert not (isinstance(action, dict) and action.get("type") == "build")


def test_empty_search_space_returns_honest_none() -> None:
    """ff=0.35/hf=0.35: the tank (157.5 t) cannot fund any candidate the
    ladders can produce -- the whole space fails V, the channel honestly
    freezes (no design is conjured out of an empty space)."""
    sim = _sim()
    mom = _mother(sim, fuel_frac=0.35, hold_frac=0.35, hold_kg=200_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    assert bot._viable_design(o, d0) is None


def test_unknown_birth_world_skips_the_search() -> None:
    """No telemetry for the birth world -> no tickets can be computed ->
    the search must not guess (no _k_sys fallback): None, and the legacy
    D0 path stands (the environment still referees every build)."""
    sim = _sim()
    mom = _mother(sim, fuel_frac=0.35, hold_frac=0.35, hold_kg=200_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    saved = dict(bot.by_id)
    bot.by_id = {k: v for k, v in saved.items() if k != mom.planet_id}
    d0 = bot._child_design(o)
    assert bot._viable_design(o, d0) is None
    bot.by_id = saved


def test_decoupled_heavy_world_v1_space_is_empty() -> None:
    """The decoupled V1 probe (bot-side contract only): a world with
    g=25 / v_orb=12 km/s kills the tickets of every family the tech can
    offer -- the whole space is V1-empty, the channel returns None (no
    invented tickets, no _k_sys garbage)."""
    sim = _sim()
    mom = _mother(sim, fuel_frac=0.35, hold_frac=0.35, hold_kg=200_000.0)
    from vnp_sim.units.my_bot import Bot

    intel = {
        "planets": [dict(p) for p in sim._intel["planets"]],
    }
    for p in intel["planets"]:
        if p["id"] == mom.planet_id:
            p["g"] = 25.0
            p["v_orb"] = 12_000.0
    bot = Bot(ship_id=mom.id, intel=intel, rng=DeterministicRng(None),
              genome=None)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    assert bot._viable_design(o, d0) is None


# --- the designed-mother exact mirror (the D1 defect) -----------------------


def test_designed_mother_endowment_prices_exact_tickets() -> None:
    """The designed mother (ION cruise + NTP bus): her landing telemetry
    is priced by the BUS (Q1: non-staged on the full stack), her child
    lands with its OWN staged stack -- the pulse k-transfer cannot
    bridge those. Pre-fix: 82.6x inflation (13,949,749 kg). The legacy
    gate prices the blueprint by the exact algebra of its own
    (uniform, primary-family) basis: need 168,895 vs 168,894 recomputed
    in-test (the 1.25x-margin closed form on the blueprint's tickets).
    Night-23 premise shift, pinned honestly: the environment no longer
    BUILDS that uniform child -- apply_design now inherits the designed
    mother's stack into a plain-design child, so the birth guarantee
    prices the born child by the inherited bus (stages=1); the bot
    mirror keeps the primary basis and the designed-mother bot-channel
    counterpart is the queued follow-up (my_bot.py is out of this
    slice's scope)."""
    sim = _sim()
    mom = _mother(
        sim, engine=ION, stages=2,
        stage_engines=(ION, NTP), stage_fuel_frac=(0.5, 0.5),
        fuel_frac=2.0, hold_frac=1.7,
    )
    bot = _bot(sim, mom)
    # Night 23 (EVO-V2 revived): the fleet telemetry now reaches the
    # engine ranking, and this designed ION-cruise mother is her OWN fleet
    # evidence (to_view "engine" is the primary family; her birth star
    # counts as reached) -- _child_design would hand the ranking to an
    # ion-UNIFORM child whose surface tickets honestly do not exist. This
    # pin prices the designed-mother ENDOWMENT MIRROR, so the scene freezes
    # the fleet evidence empty (the pre-slice observation): d0 is the
    # NTP-uniform child again and the night-22 numbers stand. The alive
    # channel is pinned in tests/test_evo_v2_fleet.py.
    obs = sim._bot_observation(mom)
    obs["fleet"] = []
    o = bot._norm(obs)
    need, _keep = bot._endowment_need(o)
    d0 = bot._child_design(o)
    # The blueprint's own tickets on its (uniform, primary-family) basis
    # -- the closed form of the bot's D1 exact path. (Night 23: the birth
    # guarantee prices a designed mother's BORN child by the inherited bus
    # instead; the bot-channel mirror is the queued follow-up.)
    from vnp_sim.universe.propulsion import (
        engine as engine_spec,
    )

    planet = sim.planet(mom.planet_id)
    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    spec = engine_spec(d0["engine"])
    thrust = spec.thrust_kn * 1000.0 * d0["engines"]
    ue = spec.ue_kms * 1000.0
    land = surface_burn_ticket(
        d0["dry_kg"], v_orb, thrust, g, ue, int(d0["stages"]), "landing"
    )
    asc = surface_burn_ticket(
        d0["dry_kg"], v_orb, thrust, g, ue, int(d0["stages"]), "ascent"
    )
    assert land is not None and asc is not None
    # Night 25 (owner directive: "Earth is not a bad cradle"): the birth
    # contract is the LANDING ENDOWMENT + the ISRU-refill ascent -- the
    # environment prices need = land (the parent endows the landing; the
    # child mines its own ascent pool at the depot, the fleet's own
    # doctrine), each burn must fit the child's tank. The pre-N25 single
    # tank land+ascend reading (168,894 here) priced an Earth birth at
    # ~925 t against every honest tank -- unbuildable by physics, not by
    # the cradle.
    env_need = 1.25 * land[1]
    assert asc[1] + 1e-9 <= d0["fuel_frac"] * 450_000.0  # the refillable ascent fits the tank
    # The mirror converges to its documented 1.0 kg fixed-point tolerance
    # (the environment iterates to 1e-6): the residue is well inside the
    # 1.25 margin; the exactness is asserted tightly.
    assert need == pytest.approx(env_need, abs=5.0)
    # And nowhere near the pre-fix pulse garbage.
    assert need < 10.0 * env_need


def test_uniform_mother_pulse_path_is_byte_identical() -> None:
    """The UNIFORM mother keeps the pulse path verbatim: the k-transfer
    formula reproduced in-test matches _endowment_need bit-for-bit (the
    designed-mother fix must not leak into the uniform legacy path --
    witness d8e097c9 lives here).

    Night 25: the formula lost its x2 -- the birth endowment is the
    LANDING share now (the child mines its own ascent pool at the depot,
    the fleet's ISRU doctrine); the k-transfer itself is untouched.

    [DATED RE-PIN -- N55 (canon 24.3 п.1/п.3), 2026-12-27]: the pulse's
    k-source is NO LONGER the observation's landing_fuel field -- V-19's
    F3 moved that field to the FLY book (dry+hold+fuel, the deploy-gate
    question), and the birth-gate mirrors (pulse + keep + the search
    ctx) re-based onto the bot's OWN load-form mirror
    (_own_birth_keep_ticket -- the env birth gate's parent_keep basis,
    the corner-lemma form). The FORMULA is untouched -- only the k
    input: k_land = load_ticket/(dry+hold), reproduced in-test from the
    bot's own mirror; the field itself stays the deploy-gate consumers'
    question (well gates, rescue refine)."""
    import math

    from vnp_sim.units.my_bot import _ue_of

    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    need, keep = bot._endowment_need(o)
    d0 = bot._child_design(o)
    ticket = bot._own_birth_keep_ticket(o)
    assert ticket is not None and ticket[1] > 0.0
    landing = ticket[1]
    k_land = landing / (bot.dry + o["ship"]["hold"])
    ue_child = _ue_of(d0["engine"])
    k_child = math.expm1(math.log1p(k_land) * (bot.ue) / ue_child)
    assert need == pytest.approx(
        d0["dry_kg"] * k_child * 1.25, rel=1e-12
    )
    assert keep == pytest.approx(landing, rel=1e-12)


def test_design_basis_primary_for_bot_designs_bus_for_stage_designs() -> None:
    """E1/E7 bases: a bot design (no stage_engines) on a UNIFORM parent
    (this scene) -> the child is UNIFORM on the primary family with
    design.stages -- the parent's empty stage tuples inherit as empty;
    since night 23 apply_design INHERITS an omitted stage design, so a
    DESIGNED mother's plain blueprints raise designed children (the
    omission pins live in test_stage_design.py); a design WITH
    stage_engines -> the BUS family, non-staged (stages=1)."""
    from vnp_sim.units import my_bot as mb

    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    plain = {"engine": ION, "stages": 5, "engines": 3, "dry_kg": 200_000.0}
    ue, thrust, stages = bot._design_basis(plain)
    spec = engine_spec(ION)
    assert ue == pytest.approx(spec.ue_kms, rel=1e-12)
    assert thrust == pytest.approx(spec.thrust_kn * 1000.0 * 3, rel=1e-9)
    assert stages == 5
    staged = dict(plain, stage_engines=[ION, NTP])
    ue2, thrust2, stages2 = bot._design_basis(staged)
    spec_bus = engine_spec(NTP)
    assert ue2 == pytest.approx(spec_bus.ue_kms, rel=1e-12)
    assert thrust2 == pytest.approx(spec_bus.thrust_kn * 1000.0 * 3, rel=1e-9)
    assert stages2 == 1
    # The environment prices the built children the same way.
    child_genome = sim.apply_design(mom, plain)
    assert not child_genome.is_stage_designed
    assert child_genome.stage_families() == (ION,) * 5
    staged_genome = sim.apply_design(mom, staged)
    assert staged_genome.is_stage_designed
    assert staged_genome.stage_families()[-1] == NTP
    assert mb.Bot._design_basis is not None


def test_staged_dv_mirror_matches_the_environment() -> None:
    """The V6 mirror is the environment's staged_delta_v_kms to the bit
    (the sequential model with at-velocity sheds), on a grid spanning
    the whole design space: 1..5 stages, thin/fat tanks, three ues."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    for stages in (1, 2, 3, 5):
        for dry, fuel in (
            (100_000.0, 157_500.0),
            (254_020.0, 643_500.0),
            (150_000.0, 675_000.0),
        ):
            for ue in (4.42, 8.72, 41.1):
                assert bot._staged_dv_kms(dry, fuel, ue, stages) == (
                    pytest.approx(
                        staged_delta_v_kms(dry, fuel, stages, ue), rel=1e-12
                    )
                )


def test_v6_gate_excludes_short_dv_candidates() -> None:
    """A candidate whose assembled stack misses PROBE_MISSION_DV_KMS is
    design_invalid:delta_v_short forever (the live sol-p2 wall of the
    validation): the predicate must refuse it -- and accept the same
    candidate once the tank rung carries it over the gate."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    g, v_orb = 6.246, 5920.1
    keep, fuel_cap, dry_hi, rover = 0.0, 900_000.0, 320_000.0, 2
    ctx = (g, v_orb, keep, fuel_cap, dry_hi, rover, 5)
    ue = 8.72
    # dv(d=134_600, phi=0.73) = 19.98 < 20: refused (measured).
    assert bot._staged_dv_kms(
        134_600.0, 0.73 * 450_000.0, ue, 5
    ) < PROBE_MISSION_DV_KMS
    assert not bot._design_v(None, (NTP, 1, 0.73, 134_600.0), ctx)
    # The same dry at phi=0.92 clears 20 km/s (measured) -> V6 passes
    # (V1-V4 hold for this candidate on sol-p1 geometry).
    assert bot._staged_dv_kms(
        145_699.0, 0.92 * 450_000.0, ue, 5
    ) >= PROBE_MISSION_DV_KMS
    assert bot._design_v(None, (NTP, 1, 0.92, 145_699.0), ctx)


def test_v4_chevron_rejects_the_mutation_border() -> None:
    """need fits the child's tank but leaves less than the sigma-chevron
    (the +-10% mutation can shrink the tank below the guarantee): the
    candidate is refused at the border and accepted below it. V4 is
    isolated: a giant mother tank in ctx (V3 off), the ion family (V6 at
    59 km/s -- far above the gate), crafted tickets (V1 off), the floor
    checked as a precondition."""
    from vnp_sim.units import my_bot as mb

    cand = (ION, 1, 0.35, 150_000.0)
    ctx = (6.246, 5920.1, 0.0, 1e9, 320_000.0, 2, 5)
    ue_ion = 41.1

    def make_bot(land_kg: float):
        # The crafted closed form (night 25: the phases split): the LANDING
        # ticket carries land_kg (the parent's endowment), the ascent a
        # small pool that fits the tank (the ISRU-refill capability), so
        # need = 1.25*land_kg exactly (the predicate's V2/V4).
        sim = _sim()
        mom = _mother(sim, hold_kg=350_000.0)
        bot = _bot(sim, mom)

        def ticket(final_mass, v_orb, thrust, g, ue, stages, phase):
            return (v_orb, land_kg if phase == "landing" else 1_000.0)

        bot._surface_ticket = ticket
        return bot

    bot = make_bot(0.0)
    # Preconditions: the candidate passes every OTHER gate -- V5 floor,
    # V6 dv (the ion family), the chevron arithmetic itself.
    floor = (
        bot._cluster_floor_dry(ION, 1, 0.35 * 450_000.0, 2) * 1.12
    )
    assert cand[3] >= floor
    dv = bot._staged_dv_kms(cand[3], 0.35 * 450_000.0, ue_ion, 5)
    assert dv >= PROBE_MISSION_DV_KMS
    # need above the chevron (0.9 * 0.35 * 450_000 = 141_750): refused
    # (need = 1.25*120_000 = 150_000 -- the landing endowment alone now).
    assert not make_bot(150_000.0 / 1.25)._design_v(None, cand, ctx)
    # need below the chevron: accepted (1.25*108_000 = 135_000).
    assert make_bot(108_000.0)._design_v(None, cand, ctx)
    assert mb.DESIGN_MUTATION_SIGMA == pytest.approx(0.10)


def test_v3_tank_geometry_and_keep_walls() -> None:
    """V3: the mother's tank must be able to fund the guarantee at all
    (need/0.4) and keep 1.5*her own landing reserve inside -- candidates
    failing either side are refused (the honest walls of the probes)."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    g, v_orb = 6.246, 5920.1
    rover = 2
    # A candidate whose need/0.4 exceeds a 200 t tank: refused.
    ctx_small = (g, v_orb, 0.0, 200_000.0, 320_000.0, rover, 5)
    assert not bot._design_v(None, (NTP, 1, 1.43, 254_020.0), ctx_small)
    # The same candidate with keep pushing 1.5*keep over a 500 t tank:
    # refused on the keep side (the light candidate's need/0.4 sits
    # below 1.5*keep -- the mother wall binds).
    ctx_keep = (g, v_orb, 350_000.0, 500_000.0, 320_000.0, rover, 5)
    assert not bot._design_v(None, (NTP, 1, 0.92, 145_699.0), ctx_keep)
    # A tank that funds both sides: accepted (sol-p1 geometry).
    ctx_ok = (g, v_orb, 314_073.0, 720_000.0, 320_000.0, rover, 5)
    assert bot._design_v(None, (NTP, 2, 1.43, 254_020.0), ctx_ok)
    # And the light candidate under a 600 t tank (keep 525 t fits):
    ctx_ok2 = (g, v_orb, 350_000.0, 600_000.0, 320_000.0, rover, 5)
    assert bot._design_v(None, (NTP, 1, 0.92, 145_699.0), ctx_ok2)


# --- byte-identity of the legacy calls ---------------------------------------


def test_legacy_default_calls_are_byte_identical() -> None:
    """design=None is the EXACT legacy call: every instrumented method
    returns the same numbers with and without the explicit None."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    assert bot._endowment_need(o) == bot._endowment_need(o, None)
    assert bot._endowment_ok(o) == bot._endowment_ok(o, None)
    assert bot._build_fuel_need(o) == bot._build_fuel_need(o, None)
    assert bot._child_build_cost(o) == bot._child_build_cost(o, None)
    # The pulse formula is the only path for a uniform mother with
    # landing telemetry (see test_uniform_mother_pulse_path...), and the
    # search parameter routes to the exact algebra.
    d0 = bot._child_design(o)
    need_exact, keep = bot._endowment_need(o, d0)
    # Night 25 re-derivation: need = 1.25 * landing (the endowment; the
    # ascent is the child's own ISRU refill) -- the land+ascend figure
    # 252,136 became 127,132 (the landing share of the same tickets).
    # [DATED RE-PIN -- N56 (canon 25.3 p.1), 2026-12-27]: the assembly
    # class floor re-sized THIS scene's d0 (the child dry 251,100.8 ->
    # 263,945.3, frac 1.38 -> 1.6 -- the class-legal point at the n2
    # cluster floor; measured scripts/n56_repin_probe.py P1, dv 21.026
    # >= 20) -- the child's landing ticket follows its dry: 127,132.4 ->
    # 132,543.4. The ALGEBRA is byte-identical (the four design=None
    # asserts above are green): need stays EXACTLY 1.25 * landing.
    assert need_exact == pytest.approx(132_543.4, rel=1e-3)
    # §9.5 (2026-12-29): the design-branch keep prices the POST-BUILD
    # mass (the build stock becomes the child, not her landing mass;
    # my_bot._endowment_need docstring carries the derivation) -- the
    # old 314,073 was the CURRENT-mass ticket with the full 350 t hold
    # aboard. Here: landing * (dry + hold - cost(d0)) / (dry + hold)
    # = 313,502.5 * (260,000 + 20,068.4) / 610,000 ~= 144,201.2
    # ([DATED RE-PIN -- N56]: cost(d0) moved with the d0's dry,
    # 317,525 -> 329,931.6; the formula byte-identical).
    assert keep == pytest.approx(144_201.2, rel=1e-3)


# --- determinism / replay / no-new-state ------------------------------------


def test_search_is_deterministic_and_replays() -> None:
    """Zero RNG, pure function of the observation: two fresh runs of the
    pulse-wall scene produce the SAME search result and the SAME decide
    sequence; a pickle round-trip replays the same action; the search
    leaves NO new state on the bot."""
    runs = []
    for _ in range(2):
        sim = _sim()
        mom = _mother(sim, hold_kg=350_000.0)
        bot = _bot(sim, mom)
        o = bot._norm(sim._bot_observation(mom))
        d0 = bot._child_design(o)
        ds = bot._viable_design(o, d0)
        actions = [bot.decide(sim._bot_observation(mom)) for _ in range(3)]
        runs.append((d0, ds, actions, sorted(bot.__dict__)))
    (d0a, dsa, acta, keysa), (d0b, dsb, actb, keysb) = runs
    assert d0a == d0b
    assert dsa == dsb
    assert acta == actb
    assert keysa == keysb

    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    before = sorted(bot.__dict__)
    bot._viable_design(o, d0)
    bot.decide(sim._bot_observation(mom))
    assert sorted(bot.__dict__) == before
    clone = pickle.loads(pickle.dumps(bot))
    assert clone.decide(sim._bot_observation(mom)) == bot.decide(
        sim._bot_observation(mom)
    )


# --- branch coherence: the build and the tank-mobilization judge one design --


def test_build_and_mobilization_judge_the_same_design() -> None:
    """The night-17 tank mobilization re-aims at the design the build
    branch will actually propose: in the pulse-wall scene at 350 t of
    fuel (above her own landing ticket, below the guarantee) the bot
    refines toward f_need(D0-exact) -- NOT toward the dead pulse figure
    (815 t > the tank: the old bot had no reachable target); after the
    tank-up the build goes through the honest acceptance.

    §9.5 (2026-12-29): the keep side now prices the POST-BUILD mass, and
    the old keep-dominant freeze in this scene DISSOLVED -- at 350 t the
    honest gate already passes (0.4*350 t = 140 t covers the 127 t
    endowment; 350 t covers 1.5x the post-build ticket ~150.6 t), so the
    pilot builds DIRECTLY and the environment accepts. The 471 t target
    the old algebra demanded was the double-counted build stock charged
    as landing mass. The mobilization branch (refine toward the SAME
    design's f_need) stays pinned where an honest window still exists:
    the 0.6x/0.9x freeze scenes of tests/test_birth_mobilization.py."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    # 350 t sits ABOVE her own landing reserve (314 t -- the self-survival
    # refine branch must stay quiet) and, since §9.5, ABOVE the honest
    # build target f_need(d0) = max(1.25*land/0.4, 1.5*keep_post) = 317.8 t
    # (the endowment side dominates; the keep side re-priced to the
    # post-build mass).
    mom.set_tanks(350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    star = bot._viable_design(o, d0)
    assert star is not None  # night 25: d0 itself passes the new V set
    f_need = bot._build_fuel_need(o, star)
    assert f_need is not None and f_need < 350_000.0 <= mom.fuel_cap_kg
    # The gate passes at 350 t: the build goes directly (the old 121 t
    # mobilization leg was the double-counted ore, not honest physics).
    action = bot.decide(sim._bot_observation(mom))
    assert isinstance(action, dict) and action["type"] == "build"
    assert _env_accepts(sim, mom, action["design"])


def test_no_discount_on_the_rescued_design() -> None:
    """Anti-amplification: the exact-need certification carries the full
    1.25 margin over the environment's own tickets (never below), the
    build pays the full dry*1.25 ore price -- a hold one kilo short is
    honestly refused (ANY refusal code: the assembly gates run before
    the cost check and the mutation may redraw; the ore comes back), and
    the fed parent builds within the honest retries."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    need_exact, _ = bot._endowment_need(o, d0)
    ue, thrust, stages = bot._design_basis(d0)
    birth = bot.by_id[mom.planet_id]
    land = bot._surface_ticket(
        d0["dry_kg"], birth["v_orb"], thrust, birth["g"], ue, stages,
        "landing",
    )
    asc = bot._surface_ticket(
        d0["dry_kg"], birth["v_orb"], thrust, birth["g"], ue, stages,
        "ascent",
    )
    # Night 25: the certification = the full 1.25 margin over the env's
    # LANDING endowment (the ascent is the child's ISRU refill, bounded
    # by its own tank -- the capability is pinned by the caps assert).
    assert need_exact == pytest.approx(1.25 * land[1], rel=1e-12)
    assert asc[1] + 1e-9 <= d0["fuel_frac"] * 450_000.0
    cost = bot._child_build_cost(o, d0)
    assert cost == pytest.approx(d0["dry_kg"] * 1.25, rel=1e-9)
    # A hold one kilo short: honestly refused, the ore is not conjured.
    children_before = mom.children
    mom.hold_kg = cost - 1.0
    assert not sim.build_child(mom.id, design=dict(d0))
    assert mom.children == children_before
    assert mom.hold_kg == pytest.approx(cost - 1.0)
    # The fed parent builds through the honest channel (mutation redraws).
    mom.hold_kg = cost + 10_000.0
    assert _env_accepts(sim, mom, d0)


def test_refusal_learning_semantics_unchanged() -> None:
    """too_heavy_to_lift and design_invalid:* stay UNLEARNED (the honest
    redraw: V1/V6 never propose the physically dead, the residue is the
    mutation drift; mining would not fix a TWR wall); child_stranded
    keeps its night-17 mine response verbatim."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    margin_before = bot.margin
    bot._register_failure("too_heavy_to_lift", o)
    bot._register_failure("design_invalid:delta_v_short", o)
    assert bot.fuel_blocked is False
    assert bot.margin == pytest.approx(margin_before)
    bot._register_failure("child_stranded", o)
    assert bot.fuel_blocked is True
    assert bot.margin == pytest.approx(min(1.6, margin_before + 0.05))


def test_search_order_bounds_and_tech_gate() -> None:
    """The §4.3 order: D0's own (family, cluster, tank) runs FIRST, the
    family stays f0 while a d-rung survives; the returned design
    respects the cluster/tank/floor bounds and the tech gate; and
    apply_design passes it through without clamps."""
    sim = _sim()
    mom = _mother(sim, hold_kg=350_000.0)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    seen: list = []

    orig_v = type(bot)._design_v

    def recorder(self, o_arg, cand, ctx):
        seen.append(cand)
        return orig_v(self, o_arg, cand, ctx)

    type(bot)._design_v = recorder
    try:
        ds = bot._viable_design(o, d0)
    finally:
        type(bot)._design_v = orig_v
    assert ds == d0  # the exact-judged D0 wins before any ladder rung
    assert seen[0] == (
        d0["engine"], d0["engines"], pytest.approx(d0["fuel_frac"]),
        d0["dry_kg"],
    ) or seen[0][:2] == (d0["engine"], d0["engines"])
    families = [c[0] for c in seen]
    assert families[0] == d0["engine"]
    assert set(families) <= {d0["engine"], NTP, ION, "chemical"}
    # Bounds on the returned design.
    assert 1 <= ds["engines"] <= 3
    assert ds["fuel_frac"] >= 0.35
    floor = bot._cluster_floor_dry(
        ds["engine"], ds["engines"], ds["fuel_frac"] * 450_000.0,
        bot._design_rover_count(),
    ) * 1.12
    assert ds["dry_kg"] + 1.0 >= floor
    genome = sim.apply_design(mom, dict(ds))
    assert genome.dry_kg == pytest.approx(ds["dry_kg"])
    assert genome.fuel_frac == pytest.approx(ds["fuel_frac"])
    assert genome.engines == ds["engines"]
    # The tech gate: with NTP locked the ladder never proposes it.
    bot.tech_unlocked = {k: v for k, v in bot.tech_unlocked.items()
                         if k != NTP}
    seen.clear()
    d0b = dict(d0, engine="chemical")
    try:
        type(bot)._design_v = recorder
        ds2 = bot._viable_design(o, d0b)
    finally:
        type(bot)._design_v = orig_v
    assert ds2 is None or ds2["engine"] != NTP
    assert all(c[0] != NTP for c in seen)
