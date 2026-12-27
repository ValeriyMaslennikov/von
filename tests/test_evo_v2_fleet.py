"""EVO-V2 (night 23): the fleet-telemetry engine-selection channel is
alive again -- _norm passes the environment's fleet view through, so
_child_design ranks engine families by the fleet's OWN observed outcomes
instead of degenerating to the static desire ladder.

The night-22 journal declared the channel dead ("EVO-V2 is dead; a slice
candidate"): the environment lists the whole live fleet in every
observation (sim._bot_observation: "fleet": [s.to_view(...)]), but _norm
dropped it, so the observed-outcome scoring read an always-empty list
and every tech-2 design fell back to nuclear-thermal. The fix is
bot-side ONLY (I-1: the sim is the truth, its view already carries the
data). Pins (the scenes were MEASURED on HEAD):

- _norm passthrough: a REAL observation normalizes to EXACTLY the fields
  the EVO-V2 scoring consumes (engine / hops / visited_stars_n);
  Ship.to_view publishes the visited_stars_n count and does NOT publish
  hops (only the own-ship view does) -- an absent field stays the honest
  0, never an invented number;
- defensive shapes: a visited_stars LIST converts to a count, malformed
  and engineless entries are skipped (never a crash), and every legacy
  input -- absent key, empty list, even a non-dict observation -- yields
  the same always-present [] (exactly what _child_design's
  o.get("fleet", []) saw before the slice);
- the ranking is ALIVE: proven electric-ion evidence (an alive carrier
  that reached stars and made hops) beats the static ladder at tech 2,
  and the score arithmetic discriminates close cases; an empty fleet and
  the real fresh-fleet observation keep the legacy nuclear-thermal choice
  byte-identically; the 15% exploration share still draws the ladder top
  (the evidence must not hijack it);
- an alive-but-unproven carrier does NOT outrank a proven family;
- determinism (§33): two same-seed constructor rngs + one observation ->
  the identical blueprint; a pickle round-trip replays it;
- the FULL decide() path (the mirror rule, PROJECT_STRUCTURE §3: the pin
  goes through the public entry the environment polls): with a live ion
  probe in the fleet the mother proposes the ranked family's build; the
  same scene without the evidence proposes the legacy nuclear-thermal
  build. The environment stays the referee of every build (I-1): it may
  honestly refuse a proposal and feed the refusal back -- this pin is
  the bot's POLICY, not the world's verdict.
"""

from __future__ import annotations

import pickle
import sys

import numpy as np

sys.path.insert(0, ".")

from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

NTP = "nuclear-thermal"
ION = "electric-ion"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
SEED = 42


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _spawn(sim: SimState, pid: str, ship_id: str, engine: str,
           kinds: tuple[str, ...] = ()):
    """The standard orbiting mother/probe fixture (test_design_channel's
    _mother shape): full tank, 350 t of hold, NTP-worthy 4-stage genome.

    N48 re-pin (2026-12-48, canon 20): `kinds=("LH2",)*4` builds the
    DESIGNED-CRYO mother — her children INHERIT LH2 tanks, so the inter
    design rows pay the N48 transit dead tail (canon 20: the blocks die
    at 15 sim-years of continuous cruise, the tankage then boils
    passively for the rest of the millennia ride) and the inter pass
    refuses EVERY family — the ranking discrimination moved from the
    STILLBORN ion inter row (pre-N48: the ion family converged with NO
    arrival booked and won the walk — exactly the dead-missionary class
    the expansion TZ 4.3 kills) to the honest pass-2 INTRA RESERVE
    ladder, where the evidence still ranks the families. The uniform
    mother (kinds=()) keeps the pre-party behavior: her children inherit
    storable tanks (nothing boils — the N43/N48 family-kinds vs
    child-kinds seam, the dated canon-20 amendment) and the NTP inter
    row closes with the V7 arrival booking.
    """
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


def _bot(sim: SimState, ship, gen=None):
    from vnp_sim.units.my_bot import Bot

    # DeterministicRng(None) has no .random -> _rand()'s honest constant
    # 0.5: above the 15% exploration share, i.e. the RANKED branch.
    return Bot(ship_id=ship.id, intel=sim._intel,
               rng=DeterministicRng(gen), genome=None)


# --- _norm passes the live fleet through ------------------------------------


def test_norm_passes_the_live_fleet_through() -> None:
    """A REAL environment observation (the NTP mother polled while an ion
    probe shares the fleet): _norm hands the EVO-V2 scoring EXACTLY the
    three fields it consumes. to_view publishes the visited_stars_n COUNT
    (the birth star already counts for a fresh ship) and -- night 23 (F6)
    -- the hop count too: the normalized entry carries the REAL number,
    never an invented one."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    ion = _spawn(sim, "sol-p2", "ION-1", ION)
    ion.visited_stars = ("sol", "barnard")  # the probe reached 2 stars
    ion.hops = 3  # and flew three real hops
    bot = _bot(sim, mom)
    obs = sim._bot_observation(mom)
    assert len(obs["fleet"]) == 2                    # the whole live fleet
    assert obs["fleet"][1]["hops"] == 3             # to_view publishes hops
    assert "visited_stars" not in obs["fleet"][0]   # it ships the COUNT
    o = bot._norm(obs)
    assert o["fleet"] == [
        {"engine": NTP, "hops": 0, "visited_stars_n": 1},
        {"engine": ION, "hops": 3, "visited_stars_n": 2},
    ]


def test_norm_fleet_is_defensive_and_keeps_the_legacy_shape() -> None:
    """Older/defensive raw shapes never crash the poll: a visited_stars
    LIST converts to a count, malformed and engineless entries are
    skipped, and every legacy input -- an absent key, an empty list, even
    a non-dict observation -- yields the same always-present [] key. The
    pre-slice observation (NO fleet key at all) selects the byte-identical
    blueprint an empty fleet does: the legacy predicates are untouched."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    bot = _bot(sim, mom)
    raw = {
        "tick": 60, "ships_total": 3, "last_result": None, "ship": {},
        "fleet": [
            {"engine": ION, "hops": 2, "visited_stars_n": 3},
            {"engine": NTP, "visited_stars": ["sol", "barnard"]},
            "garbage",
            {"visited_stars_n": 9},
            {"engine": None, "hops": 5},
            {"engine": "chemical"},
        ],
    }
    o = bot._norm(raw)
    assert o["fleet"] == [
        {"engine": ION, "hops": 2, "visited_stars_n": 3},
        {"engine": NTP, "hops": 0, "visited_stars_n": 2},
        {"engine": "chemical", "hops": 0, "visited_stars_n": 0},
    ]
    no_fleet = {"tick": 0, "ships_total": 1, "last_result": None}
    assert bot._norm(no_fleet)["fleet"] == []
    assert bot._norm(dict(raw, fleet=[]))["fleet"] == []
    assert bot._norm(None)["fleet"] == []  # decide()'s except path feeds garbage
    # a pre-slice observation (no fleet key) == an empty fleet, byte-wise
    obs = sim._bot_observation(mom)
    d_nofleet = bot._child_design(bot._norm(
        {k: v for k, v in obs.items() if k != "fleet"}))
    d_emptyfleet = bot._child_design(bot._norm(dict(obs, fleet=[])))
    assert d_nofleet == d_emptyfleet
    assert d_nofleet["engine"] == NTP


# --- the observed-outcome ranking is alive -----------------------------------


def test_ranking_alive_proven_evidence_beats_the_static_ladder(monkeypatch) -> None:
    """The channel the night-22 journal declared dead: with fleet evidence
    that a PROVEN carrier outranks the static desire ladder while the
    legacy family is unproven, the non-exploration draw RANKS it first;
    with an empty fleet the SAME call selects nuclear-thermal -- the
    legacy choice. The score arithmetic discriminates close cases, and
    the 15% exploration share is untouched by the evidence: a frozen
    exploration draw still takes the ladder top (candidates[0] =
    nuclear-thermal at tech 2), a frozen ranked draw takes the evidence.

    [DATED RE-PIN -- N48 (canon 20), 2026-12-48] The evidence family
    moved from electric-ion to CHEMICAL -- and that move IS the re-pin:
    the pre-N48 ion pins rode on the STILLBORN ion inter row (the walk
    converged with NO arrival booked: an ion cluster can neither land
    nor ascent on any real world -- exactly the dead-missionary class
    the expansion TZ 4.3 removes; post-N48 the row is REFUSED outright,
    pinned in tests/test_e3_dead_tail.py). The ranking is re-pinned on
    a family whose row HONESTLY CLOSES: a proven chemical hull (score
    (2*3+1)/1 = 7) ranks chemical first and the chemical inter row
    closes with the V7 arrival booking (the 3.5 km/s cruise keeps the
    inter dv at 7 km/s -- an honest 395-thousand-year storable cruise).
    The mother stays the UNIFORM fixture (the N48 dead tail never
    fires for storable children -- the canon-20 inherited-kinds
    amendment; the DESIGNED-LH2 mother's tail refusals are pinned in
    tests/test_e3_dead_tail.py)."""
    CHEM = "chemical"
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    bot = _bot(sim, mom)
    obs = sim._bot_observation(mom)
    assert obs["tech_unlocked"][CHEM] and obs["tech_unlocked"][NTP]  # tech 2
    proven = dict(obs, fleet=[{"engine": CHEM, "visited_stars_n": 2, "hops": 1}])
    assert bot._child_design(bot._norm(proven))["engine"] == CHEM
    d_legacy = bot._child_design(bot._norm(dict(obs, fleet=[])))
    assert d_legacy["engine"] == NTP
    # the REAL fresh-fleet observation ([other]: score (1*3+0)/1 = 3, the
    # honest baseline a candidate must beat) keeps the legacy blueprint
    assert bot._child_design(bot._norm(obs)) == d_legacy
    # the score math, not mere presence: chemical 6 beats two NTP at 2
    close = dict(obs, fleet=[
        {"engine": NTP, "visited_stars_n": 1, "hops": 1},
        {"engine": NTP, "visited_stars_n": 1, "hops": 1},
        {"engine": CHEM, "visited_stars_n": 2, "hops": 0},
    ])
    assert bot._child_design(bot._norm(close))["engine"] == CHEM
    # the exploration share: below 0.15 the draw takes the ladder top
    # regardless of the evidence; above it, the evidence ranks
    monkeypatch.setattr(type(bot), "_rand", lambda self: 0.05)
    assert bot._child_design(bot._norm(proven))["engine"] == NTP
    monkeypatch.setattr(type(bot), "_rand", lambda self: 0.99)
    assert bot._child_design(bot._norm(proven))["engine"] == CHEM


def test_alive_but_unproven_carrier_does_not_outrank_the_proven_ladder() -> None:
    """Honesty guard: an alive ion hull that reached NOTHING (0 stars,
    0 hops) scores 0 and must not beat a proven family -- the mirror of
    the scoring comment ("an unflown family must not beat a proven one
    just on desire"): the proven NTP mother keeps the blueprint; with
    both families unproven the static desire ladder decides."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    bot = _bot(sim, mom)
    obs = sim._bot_observation(mom)
    mixed = dict(obs, fleet=[
        {"engine": NTP, "visited_stars_n": 1, "hops": 0},  # the proven mother
        {"engine": ION, "visited_stars_n": 0, "hops": 0},   # an unflown ion hull
    ])
    assert bot._child_design(bot._norm(mixed))["engine"] == NTP
    unproven = dict(obs, fleet=[{"engine": ION, "visited_stars_n": 0, "hops": 0}])
    assert bot._child_design(bot._norm(unproven))["engine"] == NTP


# --- determinism (§33) -------------------------------------------------------


def test_fleet_ranking_is_deterministic_same_seed_same_choice() -> None:
    """The EVO-V2 draw goes through the constructor rng (the bot's only
    randomness source): two same-seed instances given one observation
    produce the IDENTICAL blueprint (seed 7's first draw is 0.625 -- the
    non-exploration branch, so the pin exercises the ranked channel), and
    a pickle round-trip replays the same design.

    [DATED RE-PIN -- N48 (canon 20), 2026-12-48]: the evidence moved
    to a PROVEN CHEMICAL carrier (the stillborn ion row is refused
    post-N48 -- see test_ranking_alive... for the full re-pin note);
    the ranked channel now closes the chemical inter row with the V7
    arrival booking; the determinism property itself is unchanged."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    proven = sim._bot_observation(mom)
    proven["fleet"] = [{"engine": "chemical", "visited_stars_n": 2,
                        "hops": 1}]
    designs = []
    for _ in range(2):
        bot = _bot(sim, mom, np.random.default_rng(7))
        designs.append(bot._child_design(bot._norm(proven)))
    assert designs[0] == designs[1]
    assert designs[0]["engine"] == "chemical"
    bot = _bot(sim, mom, np.random.default_rng(7))
    clone = pickle.loads(pickle.dumps(bot))
    assert clone._child_design(clone._norm(proven)) == designs[0]


# --- the FULL decide() path (the mirror rule) --------------------------------


def test_decide_proposes_the_ranked_family_build() -> None:
    """The mirror rule (PROJECT_STRUCTURE §3): the pin goes through the
    FULL decide() -- the public entry the environment polls -- not the
    _child_design internals. A live PROVEN carrier sits in the mother's
    REAL observation and decide() proposes the ranked family's build.
    Without the probe the SAME scene proposes the legacy nuclear-thermal
    build.

    [DATED RE-PIN -- N48 (canon 20), 2026-12-48]: the evidence moved from
    a live ION probe to a live PROVEN CHEMICAL probe. The reason is the
    honest core of the N48 party: the pre-N48 pin proposed the build of
    the STILLBORN ion inter design (the walk converged with NO arrival
    booked -- an ion cluster can neither land nor ascent on any real
    world; the row is the dead-missionary class the expansion TZ 4.3
    removes, and post-N48 it is REFUSED outright, pinned in
    tests/test_e3_dead_tail.py). A proven chemical carrier (fleet
    scores: the chemical carrier 6, the NTP mother 3) ranks chemical
    first and its inter row HONESTLY CLOSES (3.5 km/s cruise, the V7
    arrival booking) -- so the full decide() path keeps proposing a
    BIRTHING build and the night-23 feature pin stays a build pin, on
    physics that actually flies.

    [DATED RE-PIN -- N55 (canon 24.3 п.5), 2026-12-27]: V-19 moved the
    mission tickets the d0 fuel-sizing reads; the ranked chemical d0 at
    this scene now lands at staged dv 12.62 < 20.0 -- the bot's OWN V6
    mirror refuses it (exactly what the environment's delta_v_short
    assembly gate does -- measured on the live full-endowment fleet:
    23/23 such proposals refused, SHIP_BUILT=0 for 19 y, scripts/
    n55_f2_probe.py). The honest decide() therefore does NOT propose
    the ranked-but-unbuildable chemical, and the design search honestly
    empties at this scene (the chemical k-clamp squeezed d0's dry to
    the 112 t chemical floor; the NTP rungs all die on the V5 cluster
    floor since the dry ladder only descends). The RANKING channel
    itself is untouched and stays pinned (chemical evidence -> the
    chemical d0 at the _child_design level). The no-probe pin survives
    VERBATIM: its NTP d0 (staged dv 20.33) passes the same V6 mirror,
    decide() proposes it and the environment accepts through the
    mutation-redraw channel."""
    CHEM = "chemical"
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    probe = _spawn(sim, "sol-p2", "CHEM-1", CHEM)
    probe.visited_stars = ("sol", "barnard")
    bot = _bot(sim, mom)
    d0 = bot._child_design(bot._norm(sim._bot_observation(mom)))
    # the ranking channel: the proven chemical evidence routes the draw
    assert d0["engine"] == CHEM
    # the full decide(): the ranked chemical is UNBUILDABLE at this scene
    # (the bot's V6 mirror == the env's delta_v_short gate, both honest
    # refusals) and the search empties -- decide() proposes NOTHING
    # rather than spam the kernel with a known-unbuildable blueprint.
    action = bot.decide(sim._bot_observation(mom))
    assert action is None or action.get("type") != "build"
    # the same scene without the probe: the legacy nuclear-thermal d0
    # flies (staged dv 20.33 >= 20), decide() proposes the build and the
    # environment accepts through the mutation-redraw channel.
    sim2 = _sim()
    mom2 = _spawn(sim2, "sol-p1", "M-1", NTP)
    action2 = _bot(sim2, mom2).decide(sim2._bot_observation(mom2))
    assert isinstance(action2, dict) and action2["type"] == "build"
    assert action2["design"]["engine"] == NTP
