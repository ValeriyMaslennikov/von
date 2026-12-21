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


def _spawn(sim: SimState, pid: str, ship_id: str, engine: str):
    """The standard orbiting mother/probe fixture (test_design_channel's
    _mother shape): full tank, 350 t of hold, NTP-worthy 4-stage genome."""
    genome = Genome(
        engine_name=engine, stages=4, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.6, hold_frac=2.0, engines=2,
        stage_engines=(), stage_fuel_frac=(), traits=dict(TRAITS),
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


def test_ranking_alive_ion_evidence_beats_the_static_ladder(monkeypatch) -> None:
    """The channel the night-22 journal declared dead: with fleet evidence
    that an electric-ion carrier is PROVEN (alive, reached stars, made
    hops -- score (2*3+1)/1 = 7) while nuclear-thermal is unflown, the
    non-exploration draw RANKS electric-ion above the static desire ladder;
    with an empty fleet the SAME call selects nuclear-thermal -- the legacy
    choice. The score arithmetic discriminates close cases (two proven NTP
    carriers at score 2 still lose to an ion carrier at 6), and the 15%
    exploration share is untouched by the evidence: a frozen exploration
    draw still takes the ladder top (candidates[0] = nuclear-thermal at
    tech 2), a frozen ranked draw takes the evidence."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    bot = _bot(sim, mom)
    obs = sim._bot_observation(mom)
    assert obs["tech_unlocked"][ION] and obs["tech_unlocked"][NTP]  # tech 2
    proven = dict(obs, fleet=[{"engine": ION, "visited_stars_n": 2, "hops": 1}])
    assert bot._child_design(bot._norm(proven))["engine"] == ION
    d_legacy = bot._child_design(bot._norm(dict(obs, fleet=[])))
    assert d_legacy["engine"] == NTP
    # the REAL fresh-fleet observation ([mother]: score (1*3+0)/1 = 3, the
    # honest baseline a candidate must beat) keeps the legacy blueprint
    assert bot._child_design(bot._norm(obs)) == d_legacy
    # the score math, not mere presence: ion 6 beats two NTP carriers at 2
    close = dict(obs, fleet=[
        {"engine": NTP, "visited_stars_n": 1, "hops": 1},
        {"engine": NTP, "visited_stars_n": 1, "hops": 1},
        {"engine": ION, "visited_stars_n": 2, "hops": 0},
    ])
    assert bot._child_design(bot._norm(close))["engine"] == ION
    # the exploration share: below 0.15 the draw takes the ladder top
    # regardless of the evidence; above it, the evidence ranks
    monkeypatch.setattr(type(bot), "_rand", lambda self: 0.05)
    assert bot._child_design(bot._norm(proven))["engine"] == NTP
    monkeypatch.setattr(type(bot), "_rand", lambda self: 0.99)
    assert bot._child_design(bot._norm(proven))["engine"] == ION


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
    a pickle round-trip replays the same design."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    proven = sim._bot_observation(mom)
    proven["fleet"] = [{"engine": ION, "visited_stars_n": 2, "hops": 1}]
    designs = []
    for _ in range(2):
        bot = _bot(sim, mom, np.random.default_rng(7))
        designs.append(bot._child_design(bot._norm(proven)))
    assert designs[0] == designs[1]
    assert designs[0]["engine"] == ION
    bot = _bot(sim, mom, np.random.default_rng(7))
    clone = pickle.loads(pickle.dumps(bot))
    assert clone._child_design(clone._norm(proven)) == designs[0]


# --- the FULL decide() path (the mirror rule) --------------------------------


def test_decide_proposes_the_ranked_family_build() -> None:
    """The mirror rule (PROJECT_STRUCTURE §3): the pin goes through the
    FULL decide() -- the public entry the environment polls -- not the
    _child_design internals. A live ion probe with two reached stars sits
    in the mother's REAL observation (fleet scores: the ion carrier 6, the
    NTP mother 3): decide() proposes the ranked family's build. Without
    the probe the SAME scene proposes the legacy nuclear-thermal build --
    the pre-slice policy, byte-identical."""
    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    ion = _spawn(sim, "sol-p2", "ION-1", ION)
    ion.visited_stars = ("sol", "barnard")
    action = _bot(sim, mom).decide(sim._bot_observation(mom))
    assert isinstance(action, dict) and action["type"] == "build"
    assert action["design"]["engine"] == ION
    # the same scene without the probe: the legacy ladder engine
    sim2 = _sim()
    mom2 = _spawn(sim2, "sol-p1", "M-1", NTP)
    action2 = _bot(sim2, mom2).decide(sim2._bot_observation(mom2))
    assert isinstance(action2, dict) and action2["type"] == "build"
    assert action2["design"]["engine"] == NTP
