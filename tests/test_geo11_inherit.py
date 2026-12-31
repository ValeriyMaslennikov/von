"""GEO-11 slice 3 (TZ PART XX 61.5/61.6, night 68, task N68-C): the
geological KNOWLEDGE INHERITANCE and the AI-layer ADVICE WIRING.

TZ 61.6 (the reconciliation with the existing inheritance subsystem):
the geological memory is distinguished into the SIX classes -- confirmed
general science (cited, public, always inheritable), planet measurements
(inherited SECOND-HAND: provenance, degraded confidence, never
'confirmed' for the child; the child's own measurement overwrites),
interpretations/hypotheses (inherited UNVERIFIED), deposit-specific facts
(keyed BY PLANET, never applicable to another body), refuted hypotheses
(carried at their cost, planet-keyed), and unknown (the parent never
knew -- the child inherits nothing). The record rides the RESERVED VKL
kind "geo_worlds" through the existing inherit_vkl channel (the policy
switch keeps its slice-2 semantics: verified_only drops it,
all_with_mutation forgets WHOLE entries -- a measurement is a
measurement, never silently distorted).

TZ 61.5 (the AI actually USES the route knowledge): the LLM pilot's
prompt context (protocol.build_observation -- the packet every backend
consumes) gains the GEOLOGICAL ADVICE block under the EXISTING AI gates
(AI_RUNTIME + VKL): the ROUTE-KNOWLEDGE summary (the six bullets:
carriers, processes, byproducts, impurity interference, equipment
limits, unobtainable materials) plus the PROSPECTOR'S survey_advice dict
(the agent's own books). Facts-only: never requires VON_SURVEY_BRAIN
(that gate governs autonomous behavior); the decision-layer integration
(mine_or_decline's route verdicts) is the routing battery's pins -- the
advice block carries the SAME ledger verdicts the decision layer emits.

The firewall is absolute and pinned by key set.

Honest remainders (registered): the pack at build_child reads the
rover's books only when a live rover exists (an orbiting parent without
a rover passes the slice-1 richness row alone); the geologic record is
a LINEAGE record -- the working memory stays the rover's BeliefStore;
deposit facts carry the decline reasons the brain recorded (the world's
one-shot words), never re-derived truths.
"""

from __future__ import annotations

import json

import pytest

import vnp_sim.ai as ai_mod
from vnp_sim.ai import memory as mem
from vnp_sim.ai import protocol as proto
from vnp_sim.units import survey_brain as SB
from vnp_sim.units.beliefs import BeliefStore, CellBelief, Hypothesis
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState, rover_unit_id

# ---------------- fixtures (the N60-B battery's shapes) ----------------


@pytest.fixture()
def gates(monkeypatch):
    """The inheritance + observation gates OPEN (the closed-gate pins set
    their own values in their bodies and win over this default)."""
    monkeypatch.setattr(ai_mod, "AI_RUNTIME", True)
    monkeypatch.setattr(ai_mod, "VKL", True)
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all")


class _Ship:
    """The minimal ship facade for the pure-memory unit tests."""

    def __init__(self, sid, gen=1):
        self.id = sid
        self.gen = gen
        self.ai_memory = mem.empty_memory()
        self.state = "ORBITING"
        self.planet_id = "sol-mars"
        self.fuel_kg = 100_000.0
        self.fuel_cap_kg = 400_000.0


class _Rng:
    """A deterministic rng facade (the FORGET_PROB draws are the fixture)."""

    def __init__(self, draws):
        self._draws = list(draws)

    def random(self):
        return self._draws.pop(0) if self._draws else 0.5

    def uniform(self, a, b):
        return a + (b - a) * self.random()


def _packed_parent(sid="p1") -> _Ship:
    """A parent whose geo record carries ALL six classes (its own work)."""
    p = _Ship(sid)
    m = p.ai_memory
    mem.geo_note_science(m, "sol-mars", {"route_phases": 39})
    mem.geo_note_measurement(m, "sol-mars", (5, 5), 55.0, 16.0, "confirmed", 10)
    mem.geo_note_measurement(m, "sol-mars", (9, 9), 80.0, 4.0, "indicated", 11)
    mem.geo_note_hypothesis(m, "sol-mars", ((5, 5), (5, 6)), "open", 12.0, 1)
    mem.geo_note_hypothesis(m, "sol-mars", ((9, 9),), "refuted", 44.0, 2)
    mem.geo_note_deposit_fact(m, "sol-mars", (9, 9), "decline", "below rig reach")
    # the slice-1 first-pass richness row (the pre-slice-3 record shape rides
    # verbatim -- an old pickle resumes exactly like this)
    m["geo_worlds"]["sol-mars"]["rich"] = 1.1
    m["geo_worlds"]["sol-mars"]["tick"] = 10
    return p


# ---------------- the six-way classification (TZ 61.6) ----------------


def test_the_six_way_classification_table():
    """One packed record classifies into ALL SIX classes with the exact
    counts: the citation (a), the measured cells + the richness row (b),
    the open hypothesis (c), the decline memory (d), the refuted
    hypothesis (e) -- and `unknown` is 0 for a KNOWN record."""
    p = _packed_parent()
    table = mem.geo_classify(p.ai_memory, "sol-mars")
    assert set(table) == set(mem.GEO_CLASSES)
    assert table == {
        "general_science": 1,
        "measurements": 3,      # 2 measured cells + the richness row
        "interpretations": 1,   # the open hypothesis
        "deposit_facts": 1,     # the decline memory
        "refuted": 1,           # the refuted hypothesis
        "unknown": 0,           # the record exists: never unknown
    }


def test_the_never_known_planet_is_the_unknown_class():
    """(f) a planet the parent never surveyed classifies as UNKNOWN --
    and the CHILD inherits nothing about it (no record is invented)."""
    p = _packed_parent()
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    assert mem.geo_classify(child.ai_memory, "sol-venus") == {
        "general_science": 0,
        "measurements": 0,
        "interpretations": 0,
        "deposit_facts": 0,
        "refuted": 0,
        "unknown": 1,
    }
    assert "sol-venus" not in (child.ai_memory.get("geo_worlds") or {})


def test_the_applicability_check_is_the_key_both_directions():
    """TZ 43: knowledge about one planet NEVER applies to another body.
    Direction 1 -- the lookup for another planet finds NOTHING (never a
    borrowed entry). Direction 2 -- the parent's P-record is invisible
    at Q even after the inheritance: no accessor, no entry."""
    p = _packed_parent()
    assert mem.geo_record(p.ai_memory, "sol-mars") is not None
    assert mem.geo_record(p.ai_memory, "sol-venus") is None
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    assert mem.geo_record(child.ai_memory, "sol-mars") is not None
    assert mem.geo_record(child.ai_memory, "sol-venus") is None
    # a child landing on a NEW body starts geo-blind there: writing its
    # OWN record for that body creates a SEPARATE entry -- the P-record
    # is untouched (no cross-contamination in either direction).
    mem.geo_note_measurement(child.ai_memory, "sol-venus", (1, 1), 2.0, 9.0, "inferred", 5)
    assert mem.geo_record(child.ai_memory, "sol-venus")["provenance"] == mem.GEO_PROV_OWN
    assert mem.geo_record(child.ai_memory, "sol-mars")["provenance"] == "inherited:p1"


def test_second_hand_inheritance_provenance_and_degraded_confidence():
    """(b) the same-planet measurements inherit as SECOND-HAND: the
    record-level provenance names the parent, the confidence is DEGRADED,
    the VALUES ride verbatim (a measurement is a measurement)."""
    p = _packed_parent()
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    rec = mem.geo_record(child.ai_memory, "sol-mars")
    assert rec["provenance"] == "inherited:p1"
    assert rec["confidence"] == pytest.approx(mem.GEO_INHERIT_CONF)
    assert rec["rich"] == 1.1  # the value never distorts
    row = next(r for r in rec["measured"] if r["site"] == [5, 5])
    assert row["provenance"] == "inherited:p1"
    assert row["mean"] == 55.0 and row["var"] == 16.0  # verbatim values


def test_confidence_degrades_each_generation():
    """The second-hand standing compounds: own 1.0 -> child 0.5 ->
    grandchild 0.25 (the lineage's measurements fade toward hearsay)."""
    rec = _packed_parent().ai_memory["geo_worlds"]["sol-mars"]
    child = mem.inherit_geo_record(rec, "p1")
    assert child["confidence"] == pytest.approx(0.5)
    grand = mem.inherit_geo_record(child, "c1")
    assert grand["confidence"] == pytest.approx(0.25)


def test_a_confirmed_grade_never_survives_for_the_child():
    """Only the child's own contact can confirm: an inherited
    'confirmed' cell degrades to 'indicated'; every other grade rides
    unchanged (second-hand evidence is at most indicated)."""
    rec = _packed_parent().ai_memory["geo_worlds"]["sol-mars"]
    child = mem.inherit_geo_record(rec, "p1")
    grades = {tuple(r["site"]): r["grade"] for r in child["measured"]}
    assert grades[(5, 5)] == "indicated"  # the parent's 'confirmed'
    assert grades[(9, 9)] == "indicated"   # the parent's 'indicated'
    assert "confirmed" not in grades.values()


def test_the_childs_own_measurement_overwrites_the_inherited_row():
    """The child measures the same planet itself: the OWN row REPLACES
    the inherited second-hand entry (fresh first-hand evidence wins),
    the record's authorship returns to the child."""
    p = _packed_parent()
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    mem.geo_note_measurement(child.ai_memory, "sol-mars", (5, 5), 61.0, 9.0, "confirmed", 20)
    rec = mem.geo_record(child.ai_memory, "sol-mars")
    row = [r for r in rec["measured"] if r["site"] == [5, 5]]
    assert len(row) == 1  # exactly one row -- the prior was replaced
    assert row[0]["mean"] == 61.0
    assert row[0]["grade"] == "confirmed"  # the child's OWN contact
    assert row[0]["provenance"] == mem.GEO_PROV_OWN
    assert rec["provenance"] == mem.GEO_PROV_OWN
    # the OTHER row keeps its second-hand standing (mixed provenance is
    # per-row truth, never a record-wide rewrite)
    other = next(r for r in rec["measured"] if r["site"] == [9, 9])
    assert other["provenance"] == "inherited:p1"


def test_hypotheses_inherit_unverified_with_the_parent_state_kept():
    """(c) the interpretations ride UNVERIFIED with the provenance: the
    parent's 'open'/'confirmed' claim is the child's hearsay (the parent
    state is preserved in parent_state, never trusted as the child's)."""
    p = _packed_parent()
    p.ai_memory["geo_worlds"]["sol-mars"]["hypotheses"][0]["state"] = "confirmed"
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    hy = mem.geo_record(child.ai_memory, "sol-mars")["hypotheses"]
    open_row = next(h for h in hy if h["state"] != "refuted")
    assert open_row["state"] == "unverified"
    assert open_row["parent_state"] == "confirmed"
    assert open_row["provenance"] == "inherited:p1"


def test_refuted_hypotheses_carry_their_cost_planet_keyed():
    """(e) the refuted hypothesis transfers STILL MARKED REFUTED with its
    price intact (the error memory), and survives the child's own
    re-measurement of the planet (the lesson is never deleted)."""
    p = _packed_parent()
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    rec = mem.geo_record(child.ai_memory, "sol-mars")
    refuted = next(h for h in rec["hypotheses"] if h["state"] == "refuted")
    assert refuted["spent_kj"] == 44.0 and refuted["spent_ops"] == 2
    # the child re-measures the same ground: a NEW own row replaces the
    # cell, the refuted structure ROW (different cells) stays in the book
    mem.geo_note_measurement(child.ai_memory, "sol-mars", (9, 9), 3.0, 4.0, "inferred", 30)
    still = [h for h in mem.geo_record(child.ai_memory, "sol-mars")["hypotheses"]
             if h["state"] == "refuted"]
    assert still and still[0]["spent_kj"] == 44.0


def test_deposit_facts_are_planet_keyed_never_cross_applicable():
    """(d) the mine/decline economic memory rides INSIDE the planet's
    record (keyed BY PLANET): the child's Q-record never sees P's facts,
    and its own facts at Q are a different book."""
    p = _packed_parent()
    child = _Ship("c1", 2)
    mem.inherit_vkl(p, child, rng=None)
    pmars = mem.geo_record(child.ai_memory, "sol-mars")
    assert pmars["deposit_facts"]["9,9"]["reason"] == "below rig reach"
    assert pmars["deposit_facts"]["9,9"]["provenance"] == "inherited:p1"
    assert mem.geo_record(child.ai_memory, "sol-venus") is None
    # the child writes its OWN deposit fact on the new body: two books
    mem.geo_note_deposit_fact(
        child.ai_memory, "sol-venus", (1, 1), "decline", "no processing route"
    )
    assert "1,1" in mem.geo_record(child.ai_memory, "sol-venus")["deposit_facts"]
    assert "9,9" not in (mem.geo_record(child.ai_memory, "sol-venus")["deposit_facts"])


def test_inherit_vkl_stamps_the_records_second_hand_under_policy_all():
    """The REAL channel: inherit_vkl (policy 'all') transfers the packed
    record through the six-way policy -- the event counts the planet,
    the record is second-hand, the slice-1 keys verbatim."""
    ai_mod.INHERIT_POLICY = "all"
    try:
        p = _packed_parent()
        child = _Ship("c1", 2)
        event = mem.inherit_vkl(p, child, rng=None)
        assert event["kinds"]["geo_worlds"] == 1
        rec = mem.geo_record(child.ai_memory, "sol-mars")
        assert rec["rich"] == 1.1 and rec["tick"] == 10
        assert rec["provenance"] == "inherited:p1"
        assert mem.geo_classify(child.ai_memory, "sol-mars") == mem.geo_classify(
            p.ai_memory, "sol-mars"
        )  # the classification table transfers 1:1
    finally:
        ai_mod.INHERIT_POLICY = "all_with_mutation"


def test_verified_only_drops_the_geo_record():
    """The existing policy discipline is preserved: verified_only drops
    the whole unverified geo kind (the six-way machinery never leaks
    through a closed policy)."""
    ai_mod.INHERIT_POLICY = "verified_only"
    try:
        p = _packed_parent()
        child = _Ship("c1", 2)
        event = mem.inherit_vkl(p, child, rng=None)
        assert "geo_worlds" not in child.ai_memory \
            or not child.ai_memory["geo_worlds"]
        assert event["kinds"].get("dropped_unverified") == 1
    finally:
        ai_mod.INHERIT_POLICY = "all_with_mutation"


def test_all_with_mutation_forgets_whole_entries_never_distorts():
    """The slice-2 measurement discipline holds under the six-way stamps:
    a forgotten planet is lost WHOLLY (rng 0.0); a surviving planet (rng
    0.99) carries its values VERBATIM plus the second-hand stamps."""
    ai_mod.INHERIT_POLICY = "all_with_mutation"
    try:
        p = _packed_parent()
        child = _Ship("c1", 2)
        event = mem.inherit_vkl(p, child, rng=_Rng([0.99]))
        rec = mem.geo_record(child.ai_memory, "sol-mars")
        assert rec["rich"] == 1.1  # never distorted
        assert rec["provenance"] == "inherited:p1"
        assert event["kinds"]["geo_worlds"] == 1
        child2 = _Ship("c2", 2)
        event2 = mem.inherit_vkl(p, child2, rng=_Rng([0.0]))
        assert not child2.ai_memory.get("geo_worlds")
        assert event2["kinds"]["geo_forgotten"] == 1
    finally:
        ai_mod.INHERIT_POLICY = "all_with_mutation"


def test_the_record_is_json_safe_and_legacy_records_resume():
    """Save-additive: the whole geo record serializes; a PRE-slice-3
    record (only rich/tick -- an old pickle's shape) resumes cleanly --
    the machinery classifies it (one planet measurement), the writers
    extend it, the inheritance stamps it, and the legacy values ride
    verbatim."""
    p = _packed_parent()
    text = json.dumps(p.ai_memory["geo_worlds"], sort_keys=True)
    assert "sol-mars" in text
    legacy = _Ship("old")
    legacy.ai_memory["geo_worlds"] = {"sol-mars": {"rich": 1.1, "tick": 10}}
    assert mem.geo_classify(legacy.ai_memory, "sol-mars")["measurements"] == 1
    child = mem.inherit_geo_record(
        legacy.ai_memory["geo_worlds"]["sol-mars"], "old"
    )
    assert child["rich"] == 1.1 and child["provenance"] == "inherited:old"
    assert child["measured"] == [] and child["hypotheses"] == []
    mem.geo_note_measurement(legacy.ai_memory, "sol-mars", (2, 2), 7.0, 9.0, "inferred", 3)
    assert mem.geo_classify(legacy.ai_memory, "sol-mars")["measurements"] == 2


def test_the_record_blocks_are_bounded():
    """The lineage record stays bounded: the measurement cells, the
    hypothesis rows and the deposit facts cap (the newest rows win)."""
    m = mem.empty_memory()
    for i in range(30):
        mem.geo_note_measurement(m, "sol-mars", (i, i), float(i), 4.0, "inferred", i)
        mem.geo_note_hypothesis(m, "sol-mars", ((i, i),), "open", float(i), 1)
        mem.geo_note_deposit_fact(m, "sol-mars", (i, i), "decline", "x")
    rec = mem.geo_record(m, "sol-mars")
    assert len(rec["measured"]) == mem.GEO_MEASUREMENTS_CAP
    assert len(rec["hypotheses"]) == mem.GEO_HYPOTHESES_CAP
    assert len(rec["deposit_facts"]) == mem.GEO_DEPOSIT_CAP
    assert rec["measured"][-1]["site"] == [29, 29]  # the newest row wins


# ---------------- the build_child propagation (TZ 61.6) ----------------


class _FakeBrain:
    """The rover-brain facade: a real BeliefStore + the declined ledger."""

    def __init__(self, store: BeliefStore, declined: dict):
        self.beliefs = store
        self.declined = declined


class _FakeRover:
    def __init__(self, store: BeliefStore, declined: dict):
        self.alive = True
        self.brain = _FakeBrain(store, declined)


def _rover_store() -> BeliefStore:
    store = BeliefStore()
    store.cells[(5, 5)] = CellBelief(mean=55.0, var=16.0, n_meas=2, grade="confirmed")
    store.cells[(9, 9)] = CellBelief(mean=80.0, var=4.0, n_meas=1, grade="indicated")
    store.cells[(7, 7)] = CellBelief(mean=0.0, var=4.0, n_meas=1, refuted=True)
    store.hypotheses.append(
        Hypothesis(cells=((5, 5), (5, 6)), born_window=1, state="open")
    )
    store.hypotheses.append(
        Hypothesis(
            cells=((9, 9),), born_window=2, state="refuted",
            refuted=((9, 9),), spent_kj=44.0, spent_ops=2,
        )
    )
    return store


def test_a_real_birth_packs_and_inherits_the_geo_record(gates):
    """The live wiring: build_child packs the PARENT's rover books into
    the ship-level record, the inheritance carries them to the CHILD as
    second-hand knowledge -- the whole six-way table transfers through
    one real birth."""
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    ship = sim.spawn_bot_ship(Bot)
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = 300_000.0
    surface = sim.get_surface(ship.planet_id)
    rid = rover_unit_id(ship.id)
    surface.units[rid] = _FakeRover(
        _rover_store(), {(9, 9): "below rig reach"}
    )
    ship.rover_planet_id = ship.planet_id
    built = False
    for _ in range(12):
        built = sim.build_child(ship.id)
        sim.drain_events()
        if built:
            break
        ship.hold_kg = 300_000.0  # the failed attempt may spend mass
    assert built is True
    child = sim.ships[f"{ship.id}-c{ship.children}"]
    rec = mem.geo_record(child.ai_memory, ship.planet_id)
    assert rec is not None
    # (a) the citation of the published route table
    assert rec["science"]["route_phases"] == len(SB.PHASE_TARGETS)
    # (b) the parent's measured cells, second-hand, never 'confirmed'
    rows = {tuple(r["site"]): r for r in rec["measured"]}
    assert rows[(5, 5)]["grade"] == "indicated"  # the parent's confirmed
    assert rows[(5, 5)]["provenance"] == f"inherited:{ship.id}"
    assert rows[(9, 9)]["mean"] == 80.0
    # (c) the open hypothesis rides unverified
    open_row = next(h for h in rec["hypotheses"] if h["state"] != "refuted")
    assert open_row["state"] == "unverified"
    # (e) the refuted structure at its cost
    refuted = next(h for h in rec["hypotheses"] if h["state"] == "refuted")
    assert refuted["spent_kj"] == 44.0 and refuted["spent_ops"] == 2
    # (d) the deposit facts: the declined cell AND the refuted contact verdict
    facts = rec["deposit_facts"]
    assert facts["9,9"]["reason"] == "below rig reach"
    assert facts["7,7"]["verdict"] == "refuted"
    # the child's own birth planet survey row (the slice-1 record) rides too
    assert rec["rich"] is not None
    assert mem.geo_classify(child.ai_memory, ship.planet_id) == {
        "general_science": 1,
        # 2 measured cells + the richness row; the refuted CONTACT cell
        # (7,7) is a deposit FACT (the world's one-shot verdict), never a
        # measurement row
        "measurements": 3,
        "interpretations": 1,
        "deposit_facts": 2,
        "refuted": 1,
        "unknown": 0,
    }


def test_pack_without_a_live_rover_is_the_slice1_record_only(gates):
    """No live rover (the parent orbits without one): the record stays
    the slice-1 richness row -- the six-way stamps ride on the
    inheritance, no book is invented."""
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    ship = sim.spawn_bot_ship(Bot)
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = 300_000.0
    ship.rover_planet_id = ""
    built = False
    for _ in range(12):
        built = sim.build_child(ship.id)
        sim.drain_events()
        if built:
            break
        ship.hold_kg = 300_000.0
    assert built is True
    child = sim.ships[f"{ship.id}-c{ship.children}"]
    rec = mem.geo_record(child.ai_memory, ship.planet_id)
    assert rec is not None
    assert rec["rich"] is not None
    assert rec.get("measured", []) == []
    assert rec.get("deposit_facts", {}) == {}
    assert rec["provenance"] == f"inherited:{ship.id}"


# ---------------- TZ 61.5: the route knowledge + the advice wiring ----------------


def test_route_knowledge_carries_the_61_5_six_bullets():
    """The six §61.5 bullets, semantically pinned from the published
    tables: the carriers, the processes (incl. the honest method
    limitations), the byproducts, the impurity interference, the
    equipment limits, the unobtainable elements."""
    k = SB.route_knowledge()
    assert set(k) >= {
        "carriers", "processes", "byproducts", "impurity_interference",
        "equipment_limits", "unobtainable_elements",
    }
    # carriers: the route table rides verbatim (magnetite -> Fe -> Steel-304)
    row = next(c for c in k["carriers"] if c["phase"] == "magnetite")
    assert row["target"] == "Fe" and row["material"] == "Steel-304"
    assert row["recovery"] == pytest.approx(0.9)
    # processes: which carriers feed each material + the methods' honest
    # limitations (the leaching refusal is a first-class published fact)
    assert "Steel-304" in k["processes"]["materials"]
    leach = next(m for m in k["processes"]["methods"] if m["method"] == "leaching")
    from vnp_sim.engineering.beneficiation import LEACHING_REFUSAL

    assert LEACHING_REFUSAL in leach["limitation"]
    assert k["processes"]["water_classes"]
    # byproducts: the mandatory vents
    assert k["byproducts"]["pyrite"] == "so2"
    assert k["byproducts"]["calcite"] == "co2"
    # impurity interference: the sulfide roast + the abrasive free silica
    assert "pyrite" in k["impurity_interference"]["sulfide_roast_so2"]
    assert k["impurity_interference"]["abrasive_phases"]["quartz"] == pytest.approx(1.0)
    # equipment limits: the rover rig opens surface/shallow only
    assert k["equipment_limits"]["cannot_open"] == ["deep"]
    assert k["equipment_limits"]["rig_reach_m"] == pytest.approx(2.0)
    # unobtainable: the honest gangue elements with no VON material
    assert {"Na", "S", "Ca", "P", "Mg"} <= set(k["unobtainable_elements"])


def test_route_knowledge_is_deterministic_and_truth_free():
    """Two calls produce the IDENTICAL dict, the block serializes, and NO
    key names a truth accessor (the firewall by key set -- the advice
    seam's own discipline extended to the route knowledge)."""
    a, b = SB.route_knowledge(), SB.route_knowledge()
    assert a == b
    json.dumps(a, sort_keys=True)
    forbidden = {
        "truth", "ground_truth", "ground truth", "deposit_abundance",
        "deposit_fields", "typed", "subsurface", "SurveyContext",
        "full_snapshot", "composition", "abundance_grid", "geology",
    }

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                assert str(key) not in forbidden, key
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(a)


def test_the_pilot_context_carries_the_geo_advice_under_the_gates(gates):
    """§61.5 wiring: the LLM packet (build_observation -- what every
    backend consumes) gains the block under the EXISTING AI gates; with
    the craft's rover on the ground the block carries the prospector's
    survey advice INCLUDING the decision layer's ledger verdicts (the
    same mine_or_decline the routing battery pins)."""
    sim = SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    obs = proto.build_observation(sim, ship)
    assert "geo_advice" in obs
    assert obs["geo_advice"]["route"]["carriers"]  # the route knowledge
    assert "survey" not in obs["geo_advice"]  # no rover: no advice dict
    # land: the rover deploys, inject a commit-grade belief -> the ledger
    # verdicts (the decision layer's own words) ride the pilot context
    sim.dispatch_bot_action(ship.id, {"type": "deploy"})
    rid = rover_unit_id(ship.id)
    rover = sim.get_surface(ship.rover_planet_id).units.get(rid)
    assert rover is not None and rover.alive
    rover.brain.beliefs.cells[(rover.x, rover.y)] = CellBelief(
        mean=55.0, var=16.0, n_meas=2, grade="confirmed"
    )
    rover.brain.beliefs.dirty = True
    rover.brain.beliefs.refresh_hypotheses(0, force=True)
    obs2 = proto.build_observation(sim, ship)
    block = obs2["geo_advice"]
    assert "survey" in block
    survey = block["survey"]
    assert set(survey) >= {
        "cells", "structures", "ledger", "route", "budget", "measurements",
    }
    assert any(e["verdict"] in ("mine", "decline") for e in survey["ledger"])


def test_the_prompt_context_is_truth_free_by_key_set(gates):
    """The EXTENDED truth-key pin (TZ 61.5): the WHOLE prompt context --
    the observation packet the LLM backends consume, the new geo_advice
    block (route summary + the survey advice) included -- carries NO key
    that names a truth accessor, recursively. The block adds keys only;
    no pre-existing key trips the pin (the packet was already public
    facts)."""
    sim = SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    sim.dispatch_bot_action(ship.id, {"type": "deploy"})
    obs = proto.build_observation(sim, ship)
    assert "geo_advice" in obs
    forbidden = {
        "truth", "ground_truth", "ground truth", "deposit_abundance",
        "deposit_fields", "typed", "subsurface", "SurveyContext",
        "full_snapshot", "composition", "abundance_grid", "geology",
    }

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                assert str(key) not in forbidden, key
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(obs)  # the WHOLE packet: the firewall is absolute, not scoped


def test_gate_off_is_byte_identical_and_the_rule_path_never_carries_it(gates):
    """Gate-off byte-identity, both sides pinned: (1) the RULE
    observation (sim._bot_observation) NEVER carries the block -- the
    AI-layer key lives only in the pilot packet; (2) with either gate
    closed the pilot packet gains NO key and the sim-side builder is
    never even CALLED (the gate short-circuits before the content is
    built -- the packet is byte-identical to the pre-slice shape)."""
    sim = SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    assert "geo_advice" not in sim._bot_observation(ship)  # the rule path
    assert "geo_advice" in proto.build_observation(sim, ship)  # gates on
    def _bomb(*_a, **_k):  # pragma: no cover - must never run
        raise AssertionError("the gate must short-circuit before the builder")
    for gate in ("VKL", "AI_RUNTIME"):
        monkey_gate = getattr(ai_mod, gate)
        setattr(ai_mod, gate, False)
        try:
            sim.geo_advice_for = _bomb  # shadowed: the gate must not call it
            before_tick = ship.ai_counters.get("last_obs_tick")
            obs_off = proto.build_observation(sim, ship)
            ship.ai_counters["last_obs_tick"] = before_tick  # reset the clock
            obs_off2 = proto.build_observation(sim, ship)
            assert "geo_advice" not in obs_off
            assert obs_off == obs_off2  # byte-identical, no side effects
        finally:
            del sim.geo_advice_for  # undo the instance shadow
            setattr(ai_mod, gate, monkey_gate)
    assert "geo_advice" in proto.build_observation(sim, ship)  # restored
