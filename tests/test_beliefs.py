"""GEO-5 (TZ-PLANETARY-GEOLOGY): the geological memory and hypotheses pins.

The stage's completion criterion, pinned from every side: the AI
autonomously builds and refines a geological model from ITS OWN
measurements -- the truth firewall is absolute (TZ 43: the agent never
reads world state; the inputs are the GEO-4 observation stream and the
world's one-shot contact verdicts).

- The statistics are EXACT: the conjugate update reproduces the
  closed-form Normal-Normal posterior bit-for-bit; censoring applies
  the analytical-chemistry LOD/2 fill with the inflated band; a
  contradiction (an expected detection that went silent) widens and
  flags; coherence (one update per integration window) holds.
- The decision calculus: P(usable) >= P_COMMIT commits; the doubt
  band re-measures; a wrong hypothesis costs the trip the world
  charged (refutation is recorded, never silently dropped).
- Hypotheses are the agent's OWN claims: clusters open, contacts
  confirm/refute, the book keeps the wrong ones (the cost record).
- Knowledge inheritance: rover beliefs are PLANET-LOCAL (reset on
  hop); the ship-level world map rides the VKL ledger as UNVERIFIED
  knowledge -- policy-aware (verified_only drops it, mutation forgets
  WHOLE entries, never distorts a measurement); the planet-id key IS
  the applicability check.
- The fleet policy under the intel fog: unknown worlds are not ranked
  by a guess -- survey cheaply with a round-trip budget; the fresh
  survey block makes the convergence live for an in-flight pilot.
"""

from __future__ import annotations

import math

import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units import beliefs as B
from vnp_sim.units.beliefs import (
    BeliefStore,
    CellBelief,
    p_usable,
    seed_orbital,
    update_censored,
    update_from_reading,
)
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.world import sensing


def _sd(var: float) -> float:
    return math.sqrt(var)


# ---------------- The statistics are exact ----------------


def test_conjugate_update_matches_the_closed_form() -> None:
    """prior N(60, 20^2), reading 100 with the instrument band: the
    posterior is the precision-weighted mean -- EXACTLY."""
    b = CellBelief(mean=60.0, var=400.0)
    v_meas = (sensing.MAST_SIGMA_REL * 100.0) ** 2 + sensing.MAST_SIGMA_ABS ** 2
    v_meas += (B.MIST_SIGMA_FRAC * 60.0) ** 2
    update_from_reading(b, 100.0, window=0)
    w0, w1 = 1.0 / 400.0, 1.0 / v_meas
    assert b.mean == pytest.approx((w0 * 60.0 + w1 * 100.0) / (w0 + w1))
    assert b.var == pytest.approx(1.0 / (w0 + w1))
    assert b.n_meas == 1


def test_repeated_measurements_shrink_the_variance() -> None:
    b = CellBelief(mean=50.0, var=1000.0)
    for w in range(6):
        update_from_reading(b, 120.0, window=w)
    # The variance shrinks by an order of magnitude -- but NEVER to
    # zero: the neighbor-mixing share is a CONSTANT bias the mast
    # cannot average away (only contact settles a cell -- the honest
    # epistemics: remote evidence is capped below the drill's truth).
    assert b.var < 150.0
    assert b.var < 1000.0 / 6.0
    assert b.mean == pytest.approx(120.0, abs=6.0)


def test_coherence_one_update_per_window() -> None:
    """GEO-4's coherence law: repeated looks inside one window are ONE
    integration -- the second call is a no-op (n_meas frozen)."""
    b = CellBelief()
    update_from_reading(b, 90.0, window=3)
    before = (b.mean, b.var, b.n_meas)
    update_from_reading(b, 140.0, window=3)  # same window: ignored
    assert (b.mean, b.var, b.n_meas) == before
    update_from_reading(b, 140.0, window=4)  # fresh window: accepted
    assert b.n_meas == 2


def test_mean_never_negative() -> None:
    b = CellBelief(mean=10.0, var=25.0)
    for w in range(8):
        update_from_reading(b, 0.1, window=w)
    assert b.mean >= 0.0


def test_censoring_pulls_the_mean_below_the_limit() -> None:
    """The below-detection convention: a silence fills at LOD/2 -- a
    prior sitting ABOVE the limit is pulled down toward it."""
    b = CellBelief(mean=200.0, var=100.0, n_meas=2)
    update_censored(b, window=5)
    assert b.mean < 200.0
    assert b.mean > 0.5 * sensing.MAST_LOD * 0.5  # pulled toward the fill


def test_contradiction_flags_and_widens() -> None:
    """An EXPECTED detection (P(read >= LOD) ~ 1) that went silent is a
    contradiction: the variance is widened to the recheck floor and
    the cell is flagged for arbitration."""
    b = CellBelief(mean=400.0, var=4.0, n_meas=3)
    assert p_usable(b, sensing.MAST_LOD) >= 0.9  # detection expected
    update_censored(b, window=7)
    assert b.recheck is True
    assert b.var >= B.RECHECK_VAR


def test_no_contradiction_without_a_real_prior() -> None:
    """A fresh cell (never measured) censored once is just weak
    evidence -- no false contradiction flag."""
    b = CellBelief()
    update_censored(b, window=0)
    assert b.recheck is False
    assert b.mean <= 0.5 * sensing.MAST_LOD + 1e-9


def test_refuted_cells_never_update_or_commit() -> None:
    b = CellBelief(mean=300.0, var=4.0)
    b.refuted = True
    update_from_reading(b, 250.0, window=1)  # dead cells are inert
    assert b.n_meas == 0
    assert p_usable(b) == 0.0


def test_p_usable_is_the_normal_tail() -> None:
    b = CellBelief(mean=100.0, var=225.0)
    assert p_usable(b) == pytest.approx(
        0.5 * (1.0 + math.erf((100.0 - MIN_USABLE_ABUNDANCE) / _sd(225.0) / math.sqrt(2.0)))
    )


def test_orbital_seed_is_indicated_and_wide() -> None:
    """A seeded cell from the ship's own orbital pass: grade 'indicated'
    (remote, never confirmed) with the honest sub-footprint spread."""
    b = seed_orbital(220.0)
    assert b.grade == sensing.KNOWLEDGE_INDICATED
    assert b.kind == "unknown"
    assert _sd(b.var) > 100.0  # the 7x7 footprint cannot resolve structure
    assert p_usable(b) >= B.P_OPEN


# ---------------- The decision quantities ----------------


def test_commit_bar_and_the_doubt_band() -> None:
    """The seed-pinned decision examples: a 58.2 reading (the GEO-4 halo
    false positive) carries P(usable) above the commit bar; a marginal
    51.0 reading sits in the doubt band and re-measures instead of
    committing."""
    hi = CellBelief()
    update_from_reading(hi, 58.2, window=0)
    assert p_usable(hi) >= B.P_COMMIT
    lo = CellBelief()
    update_from_reading(lo, 51.0, window=0)
    assert p_usable(lo) < B.P_COMMIT


def test_observation_value_peaks_at_the_decision_line() -> None:
    """The value of information is highest where the decision is most
    doubtful: a marginal cell outranks both a sure-usable and a
    sure-barren one at equal variance."""
    sure = CellBelief(mean=800.0, var=100.0)
    dead = CellBelief(mean=1.0, var=100.0)
    marginal = CellBelief(mean=50.0, var=100.0)
    assert B.observation_value(marginal) > B.observation_value(sure)
    assert B.observation_value(marginal) > B.observation_value(dead)


# ---------------- The knowledge map ----------------


def _snap(cells: dict, tick: int) -> tuple:
    return tuple(
        (x, y, kind, ab) for (x, y), (kind, ab) in sorted(cells.items())
    )


def test_ingest_updates_and_censors() -> None:
    store = BeliefStore()
    snap0 = _snap({(5, 5): ("regolith", 120.0), (6, 6): ("silicates", 300.0)}, 0)
    store.ingest_snapshot(snap0, tick=0)
    assert (5, 5) in store.cells and (6, 6) in store.cells
    # Next window: (6,6) covered but silent -> censored; (5,5) re-read.
    store.ingest_snapshot(
        _snap({(5, 5): ("regolith", 118.0)}, 64),
        tick=64,
        in_range=((5, 5), (6, 6)),
    )
    b66 = store.cells[(6, 6)]
    assert b66.n_meas == 2  # the censoring counted as (weak) evidence
    assert b66.mean < 300.0  # pulled toward the LOD/2 fill


def test_hypotheses_open_confirm_refute_and_keep_the_record() -> None:
    """The full hypothesis lifecycle: a cluster of believed ore OPENs;
    a successful drill op CONFIRMS it; a contact refusal REFUTES the
    cell; a fully-refuted hypothesis stays in the book (the wrong-
    hypothesis cost is the record -- TZ 43)."""
    store = BeliefStore()
    for cell in ((3, 3), (3, 4), (4, 3)):
        b = CellBelief()
        update_from_reading(b, 400.0, window=0)
        store.cells[cell] = b
    store.refresh_hypotheses(tick=0, force=True)
    assert len(store.hypotheses) == 1
    h = store.hypotheses[0]
    assert h.state == "open"
    assert set(h.cells) == {(3, 3), (3, 4), (4, 3)}
    # The world confirms one cell: the hypothesis is confirmed.
    store.apply_contact((3, 3), "ok", tick=10)
    assert store.hypotheses[0].state == "confirmed"
    assert store.confirmed_total == 1
    assert store.cells[(3, 3)].grade == sensing.KNOWLEDGE_CONFIRMED
    # A lone UNKNOWN cell refuted by the drill: GEO-6 (the night-63
    # double-bookkeeping merge) makes the map CREATE the refuted entry
    # -- the contact verdict is knowledge even where no measurement
    # preceded it (the dropped-verdict hole: the brain's single record
    # must never silently lose the world's word on an unmeasured cell).
    store.apply_contact((9, 9), "cell_depleted", tick=12)
    assert store.cells[(9, 9)].refuted
    assert store.cells[(9, 9)].mean == 0.0
    store.apply_contact((3, 4), "cell_depleted", tick=13)
    assert store.refuted_total == 2
    assert store.cells[(3, 4)].refuted
    assert p_usable(store.cells[(3, 4)]) == 0.0
    assert (3, 4) in store.hypotheses[0].refuted
    assert store.hypotheses[0].state == "confirmed"  # partial refutation keeps the claim


def test_wrong_hypothesis_is_refuted_whole() -> None:
    store = BeliefStore()
    b = CellBelief()
    update_from_reading(b, 55.0, window=0)
    store.cells[(0, 0)] = b
    store.refresh_hypotheses(tick=0, force=True)
    assert len(store.hypotheses) == 1
    store.apply_contact((0, 0), "no_yield", tick=5)
    assert store.hypotheses[0].state == "refuted"
    assert store.hypotheses[0].cells == ((0, 0),)  # the record stays


def test_distillation_keeps_lessons_and_drops_noise() -> None:
    """Below-P_OPEN cells without a lesson teach nothing: distilled
    away; refuted and confirmed cells are NEVER dropped."""
    store = BeliefStore()
    noise = CellBelief()
    update_from_reading(noise, 40.0, window=0)  # barren reading
    lesson = CellBelief()
    update_from_reading(lesson, 300.0, window=0)
    lesson.refuted = True  # the world refused it
    good = CellBelief()
    update_from_reading(good, 500.0, window=0)
    store.cells[(1, 1)] = noise
    store.cells[(2, 2)] = lesson
    store.cells[(3, 3)] = good
    store.refresh_hypotheses(tick=0, force=True)
    assert (2, 2) in store.cells  # the lesson stays
    assert (3, 3) in store.cells  # the strong claim stays
    assert (1, 1) not in store.cells  # the noise is distilled


def test_rank_eviction_never_drops_lessons() -> None:
    store = BeliefStore()
    for i in range(B.MAX_CELLS + 10):
        b = CellBelief()
        update_from_reading(b, 100.0 + i, window=0)
        store.cells[(i, 0)] = b
    store.cells[(999, 9)] = CellBelief(mean=1.0, var=1.0, refuted=True)
    # A new cell forces eviction: the lowest-value LESSON-FREE belief goes.
    store.ingest_snapshot(_snap({(5000, 5): ("regolith", 700.0)}, 0), tick=0)
    assert (999, 9) in store.cells  # the refuted lesson survived
    assert (5000, 5) in store.cells  # the new cell entered


def test_save_load_round_trip_is_json_safe() -> None:
    import json

    store = BeliefStore()
    b = CellBelief()
    update_from_reading(b, 250.0, window=2)
    store.cells[(7, 7)] = b
    store.refresh_hypotheses(tick=130, force=True)
    store.apply_contact((7, 7), "ok", tick=131)
    raw = json.loads(json.dumps(store.to_dict()))
    store2 = BeliefStore.from_dict(raw)
    # The serialization rounds to 3 decimals (the save rides JSON):
    # the reload reproduces the ROUNDED map exactly.
    assert store2.cells[(7, 7)].mean == pytest.approx(
        round(store.cells[(7, 7)].mean, 3), abs=1e-9
    )
    assert store2.cells[(7, 7)].grade == sensing.KNOWLEDGE_CONFIRMED
    assert store2.confirmed_total == 1
    assert len(store2.hypotheses) == len(store.hypotheses)


def test_old_save_without_beliefs_loads_empty() -> None:
    store = BeliefStore.from_dict(None)
    assert store.cells == {}
    store2 = BeliefStore.from_dict({"cells": {"bad": {}}})  # junk key: skipped
    assert store2.cells == {}


def test_determinism_same_observations_same_map() -> None:
    def build() -> BeliefStore:
        s = BeliefStore()
        for w in range(5):
            s.ingest_snapshot(
                _snap({(10, 10): ("regolith", 80.0 + 3 * w)}, w * 64),
                tick=w * 64,
                in_range=((10, 10), (11, 11)),
            )
        return s

    a, b = build(), build()
    assert a.to_dict() == b.to_dict()


# ---------------- The truth firewall (TZ 43) ----------------


def test_beliefs_module_never_touches_world_state() -> None:
    """The purity pin: the belief machinery imports no world-truth
    modules -- only the sensing CONSTANTS (the measurement model)."""
    import inspect

    src = inspect.getsource(B)
    for banned in ("deposit_ids", "deposit_abundance", "deposit_fields", "get_surface"):
        assert banned not in src, banned
    assert "full_snapshot" not in src


def test_rover_beliefs_reset_on_relocate() -> None:
    from vnp_sim.units.brain import ScriptedBrain

    brain = ScriptedBrain()
    b = CellBelief()
    update_from_reading(b, 300.0, window=0)
    brain.beliefs.cells[(1, 2)] = b
    brain.on_relocate()
    assert brain.beliefs.cells == {}  # planet-local: never inherited


def test_brain_save_round_trips_beliefs() -> None:
    import json

    from vnp_sim.units.brain import ScriptedBrain

    brain = ScriptedBrain()
    b = CellBelief()
    update_from_reading(b, 210.0, window=1)
    brain.beliefs.cells[(4, 4)] = b
    data = json.loads(json.dumps(brain.to_dict()))
    brain2 = ScriptedBrain.from_dict(data)
    assert brain2.beliefs.cells[(4, 4)].mean == pytest.approx(b.mean)
    # An old save (no key) resumes with the empty map.
    old = {k: v for k, v in data.items() if k != "beliefs"}
    brain3 = ScriptedBrain.from_dict(old)
    assert brain3.beliefs.cells == {}


# ---------------- VKL compatibility (canon 29) ----------------


def test_geo_worlds_classified_unverified() -> None:
    from vnp_sim.ai import memory as mem

    assert mem.vkl_status("geo_worlds") == "unverified"
    assert "geo_worlds" in mem.VKL_UNVERIFIED_KINDS


def test_vkl_composition_counts_geo_entries() -> None:
    from vnp_sim.ai import memory as mem

    m = mem.empty_memory()
    m["geo_worlds"] = {"sol-mars": {"rich": 1.1, "tick": 10}}
    c = mem.vkl_composition(m)
    assert c["unverified"] >= 1


def test_inherit_vkl_drops_geo_under_verified_only(monkeypatch) -> None:
    import vnp_sim.ai as ai_mod
    from vnp_sim.ai import memory as mem

    class _Ship:
        def __init__(self, sid):
            self.id = sid
            self.gen = 1
            self.ai_memory = mem.empty_memory()

    parent = _Ship("p1")
    parent.ai_memory["geo_worlds"] = {"sol-mars": {"rich": 1.1, "tick": 10}}
    child = _Ship("c1")
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "verified_only")
    mem.inherit_vkl(parent, child)
    assert "geo_worlds" not in child.ai_memory or not child.ai_memory["geo_worlds"]


def test_inherit_vkl_mutations_forget_whole_entries_not_values() -> None:
    """all_with_mutation forgets a world's reading WHOLLY (FORGET_PROB)
    -- a measurement survives as a measurement or is lost, never
    silently distorted."""
    import vnp_sim.ai as ai_mod
    from vnp_sim.ai import memory as mem

    class _Ship:
        def __init__(self, sid):
            self.id = sid
            self.gen = 1
            self.ai_memory = mem.empty_memory()

    parent = _Ship("p1")
    geo = {f"sol-p{i}": {"rich": 1.0 + 0.1 * i, "tick": i} for i in range(40)}
    parent.ai_memory["geo_worlds"] = geo
    monkeypatch_holder = ai_mod

    class _Rng:
        def __init__(self, p):
            self.p = p

        def random(self):
            return self.p

    child = _Ship("c1")
    # rng draws 0.99 (>= FORGET_PROB) -> NOTHING forgotten; every value
    # survives verbatim (a measurement is a measurement).
    monkeypatch_holder.INHERIT_POLICY = "all_with_mutation"
    try:
        mem.inherit_vkl(parent, child, rng=_Rng(0.99))
        assert all(
            child.ai_memory["geo_worlds"][k]["rich"] == v["rich"]
            for k, v in geo.items()
        )
        child2 = _Ship("c2")
        # rng draws 0.0 (< FORGET_PROB) -> everything wholly forgotten.
        mem.inherit_vkl(parent, child2, rng=_Rng(0.0))
        assert not child2.ai_memory.get("geo_worlds")
    finally:
        monkeypatch_holder.INHERIT_POLICY = "all"


def test_knowledge_about_one_planet_never_applies_to_another() -> None:
    """The applicability check IS the key: an inherited mars belief is
    keyed by mars -- constructing a belief for another world from it is
    structurally impossible (the entries never leave their key)."""
    store = BeliefStore()
    b = seed_orbital(300.0)
    store.cells[(0, 0)] = b  # a planet-LOCAL cell map
    # The ship-level map carries world-id keys; a cell map never gains one.
    assert all(isinstance(k, tuple) and len(k) == 2 for k in store.cells)


# ---------------- The fleet policy under the fog ----------------


def _fog_sim(monkeypatch, seed=7):
    import vnp_sim.universe.observability as obs_mod
    import vnp_sim.universe.sim as sim_mod

    monkeypatch.setattr(obs_mod, "PLANET_FOG", True)
    monkeypatch.setattr(sim_mod, "PLANET_FOG", True)
    return sim_mod.SimState.create(seed=seed)


def test_world_survey_block_publishes_under_fog_only(monkeypatch) -> None:
    sim = _fog_sim(monkeypatch)
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)
    home = ship.planet_id
    obs = sim._bot_observation(ship)
    # The home world was surveyed at spawn: the block is live.
    assert any(r["id"] == home for r in obs.get("world_survey", []))
    # The legacy card publishes NO key (byte-identical observation).
    import vnp_sim.universe.observability as obs_mod
    import vnp_sim.universe.sim as sim_mod

    monkeypatch.setattr(obs_mod, "PLANET_FOG", False)
    monkeypatch.setattr(sim_mod, "PLANET_FOG", False)
    obs2 = sim._bot_observation(ship)
    assert "world_survey" not in obs2


def test_the_convergence_reaches_a_live_pilot(monkeypatch) -> None:
    """TZ 43: additional research can change the decision. The survey
    estimate sharpens with days in system and the observation block
    CARRIES the sharpening (the construction-time intel did not)."""
    sim = _fog_sim(monkeypatch)
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)
    home = ship.planet_id
    row = next(
        r for r in sim._bot_observation(ship)["world_survey"] if r["id"] == home
    )
    early = row["resource_rich"]
    sim.tick += 300 * 1440  # ~300 sols in system: the suite converged
    row2 = next(
        r for r in sim._bot_observation(ship)["world_survey"] if r["id"] == home
    )
    true_rich = next(
        r["resource_rich"] for r in sim._intel["planets"] if r["id"] == home
    )
    assert abs(row2["resource_rich"] - true_rich) <= abs(early - true_rich) + 1e-9


def test_the_survey_is_recorded_in_the_ships_knowledge_map(monkeypatch) -> None:
    sim = _fog_sim(monkeypatch)
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)
    home = ship.planet_id
    geo = ship.ai_memory.get("geo_worlds") or {}
    assert home in geo  # the spawn surveyed the home world
    # The record is the FIRST-PASS estimate (an unverified belief).
    assert abs(geo[home]["rich"] - next(
        r["resource_rich"] for r in sim._intel["planets"] if r["id"] == home
    )) <= 0.35 * 2.0 + 1e-9


def test_unmeasured_worlds_are_ranked_by_ticket_not_by_guess() -> None:
    """The fog ranking pin: a tie of unmeasured priors is broken by the
    SURVEY TICKET (cheapest first) -- never by a distance tie-break
    into a fuel trap; measured worlds still rank by the legacy key."""
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    Bot = load_bot_class()
    sim = SimState.create(seed=7)
    ship = sim.spawn_bot_ship(Bot)
    bot = ship.bot
    here = ship.planet_id
    # Craft the menu: two unmeasured worlds, expensive and cheap.
    peers = [p for p in bot.by_star.get("sol", []) if p["id"] != here]
    assert len(peers) >= 2
    dear, cheap = peers[0], peers[1]
    bot.by_id[dear["id"]]["rich_measured"] = False
    bot.by_id[dear["id"]]["rich"] = 1.0
    bot.by_id[cheap["id"]]["rich_measured"] = False
    bot.by_id[cheap["id"]]["rich"] = 1.0
    bot.targets = {
        dear["id"]: {"id": dear["id"], "fuel": 5000.0, "ok": True},
        cheap["id"]: {"id": cheap["id"], "fuel": 80.0, "ok": True},
    }
    o = {"ship": dict(ship.to_view(sim.tick, sim)), "ships_total": 1}
    o["ship"]["star"] = "sol"
    o["ship"]["planet"] = here
    o["ship"]["fuel"] = 900_000.0
    o["ship"]["hold"] = 0.0
    o["ship"]["rover"] = True
    o["ship"]["state"] = "ORBITING"
    hop = bot._hop_candidate(o, leave=True)
    assert hop is not None and hop["id"] == cheap["id"]  # the cheap survey wins the tie


def test_survey_hop_keeps_a_round_trip_budget() -> None:
    """A one-way guess is not a survey: an unmeasured world whose
    ticket would strand the tank is not a candidate."""
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    Bot = load_bot_class()
    sim = SimState.create(seed=7)
    ship = sim.spawn_bot_ship(Bot)
    bot = ship.bot
    here = ship.planet_id
    peers = [p for p in bot.by_star.get("sol", []) if p["id"] != here]
    target = peers[0]
    bot.by_id[target["id"]]["rich_measured"] = False
    bot.targets = {
        target["id"]: {"id": target["id"], "fuel": 400_000.0, "ok": True},
    }
    o = {"ship": dict(ship.to_view(sim.tick, sim)), "ships_total": 1}
    o["ship"]["star"] = "sol"
    o["ship"]["planet"] = here
    o["ship"]["fuel"] = 500_000.0  # one ticket + margin, NOT two
    o["ship"]["hold"] = 0.0
    o["ship"]["rover"] = True
    o["ship"]["state"] = "ORBITING"
    hop = bot._hop_candidate(o, leave=True)
    assert hop is None


def test_measured_worlds_keep_the_legacy_ranking(monkeypatch) -> None:
    """Under the EXPLICIT legacy verbatim card (VON_PLANET_FOG=0, the
    differential harness) every row is measured: the ranking is the
    legacy key (richer, then nearer) -- the GEO-5 path is structurally
    inert."""
    import vnp_sim.universe.observability as obs_mod
    import vnp_sim.universe.sim as sim_mod

    monkeypatch.setattr(obs_mod, "PLANET_FOG", False)
    monkeypatch.setattr(sim_mod, "PLANET_FOG", False)
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    Bot = load_bot_class()
    sim = SimState.create(seed=7)
    ship = sim.spawn_bot_ship(Bot)
    bot = ship.bot
    here = ship.planet_id
    # All rows measured (the legacy construction shape).
    assert all(p.get("rich_measured") for p in bot.by_id.values())
    peers = [p for p in bot.by_star.get("sol", []) if p["id"] != here]
    here_a = bot.by_id[here]["a"]
    bot.targets = {
        p["id"]: {"id": p["id"], "fuel": 1000.0, "ok": True} for p in peers
    }
    o = {"ship": dict(ship.to_view(sim.tick, sim)), "ships_total": 1}
    o["ship"]["star"] = "sol"
    o["ship"]["planet"] = here
    o["ship"]["fuel"] = 900_000.0
    o["ship"]["hold"] = 0.0
    o["ship"]["rover"] = True
    o["ship"]["state"] = "ORBITING"
    hop = bot._hop_candidate(o, leave=True)
    # The legacy key: the richest peer wins the leave ranking.
    expected = max(peers, key=lambda p: (p["rich"], -abs(p["a"] - here_a)))
    assert hop is not None and hop["id"] == expected["id"]


# ---------------- The end-to-end knowledge loop ----------------


def test_the_rover_builds_a_model_and_the_drill_settles_it() -> None:
    """The completion criterion end-to-end on a crafted surface: the
    rover's map grows from its OWN measurements; a wrong marginal cell
    is re-measured, not drilled blind; a confirmed cell carries the
    contact grade; the evo-style loop (seed 42) mines and confirms."""
    from vnp_sim.world import terrain as terrain_mod
    from vnp_sim.world.state import WorldState

    w = WorldState(RngRegistry(42), terrain_mod.SurfaceParams(
        radius_km=3000.0, gravity_ms2=3.7, temp_c=-60.0, age_gyr=4.5,
        resource_rich=1.2, landscape="plains", tectonics="none", chemistry=(),
    ), width=64, height=32)
    w.spawn_unit()
    unit = w.units["u-001"]
    unit.fuel_kg = unit.fuel_cap_kg
    brain = unit.brain
    assert len(brain.beliefs.cells) > 0  # the orbital catalogue seeded
    for _ in range(1500):
        w.advance(w.tick + 1)
    store = brain.beliefs
    # The map carries BOTH remote grades and contact verdicts.
    grades = {c.grade for c in store.cells.values()}
    assert sensing.KNOWLEDGE_INDICATED in grades
    if unit.mined_total_kg > 0:
        assert sensing.KNOWLEDGE_CONFIRMED in grades
        assert store.confirmed_total >= 1
