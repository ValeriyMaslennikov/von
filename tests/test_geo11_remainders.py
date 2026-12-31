"""GEO-11 remainders (TZ PART XX 61, night 70, task N70-A): the two
REGISTERED gaps the night-67/68 journals carried, closed and pinned.

REMINDER 1 -- the ENERGY-STATE RE-DECLINE («повторная проверка при
изменении энергосостояния»): a decline verdict is a function of the
state it was made in (the TZ 61 honesty rule); the book entry carries
its energy context (the tank fraction at the verdict) and a poll that
observes a MATERIALLY different state -- the recorded context below the
survival line, the tank now at/above it (the shipped ENERGY_RESERVE_FRAC
band the survival bar itself reads; never a new constant) -- re-opens the
entry for re-evaluation by the EXISTING decide path (the brain re-runs
mine_or_decline; nothing is ever auto-committed). Hysteresis: the class
crossing IS the band -- a healthy-context decline ignores noise, and
the wired recorder sits behind the survival bar so its own entries are
healthy-context by construction (the corpus determinism holds with the
gate ON -- pinned here as a property, not an accident).

REMINDER 2 -- the CROSS-WORLD DEEP EV SEARCH («глубокий EV-поиск между
мирами»): the intra-world optimum is shipped (survey_plan, pinned by
the EV battery); the registered gap is the NEXT-WORLD ranking -- which
measured world maximizes the expected value of the next survey
campaign, priced with the honest round-trip ticket (outbound + the same
back: the my_bot survey-jump precedent -- a prospector never flies
one-way into a fuel trap on a guess; the night-63 fleet-survey policy
is the FLEET-level precedent, this seam is the BRAIN level). The
ranking is the EV arithmetic of the books: each world's LIVE measured
kg dressed by its own knowledge grade, times the record's confidence,
over the round-trip ticket; a bookless world ranks by the price of the
look -- the unknown NEVER outranks a measured one on a guess.

The firewall is absolute and pinned by key set + by audit: the world
plan consumes ONLY the ship's own geo_worlds records + the hop menu's
own quotes; the ranking is re-derived from the books by the battery
itself; no truth symbol, no random draw anywhere.
"""

from __future__ import annotations

import json

import pytest

from vnp_sim.protocol.models import ObservationSnapshot, UnitView
from vnp_sim.units import beliefs as B
from vnp_sim.units import survey_brain as SB
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.world import sensing
from vnp_sim.world.ore_deposits import KNOWLEDGE_DRESSING

# ---------------- fixtures (the routing battery's own shapes) ----------------


@pytest.fixture(autouse=True)
def _gate(monkeypatch):
    """The remainders live under VON_SURVEY_BRAIN: this battery
    exercises the GATED behavior (the default-off byte-identity pins
    set the env explicitly in their bodies and win over this
    default)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")


def _unit(x: int = 5, y: int = 5, energy: float = 50.0, battery: float = 60.0):
    return UnitView(
        id="rover-1",
        x=x,
        y=y,
        alive=True,
        energy_kwh=energy,
        battery_kwh=battery,
        cargo_kg=0.0,
        cargo_cap_kg=12000.0,
        wear=0.0,
        state="idle",
        mined_total_kg=0.0,
        energy_in_kwh=0.0,
        energy_out_kwh=0.0,
        parts_integrity={"drill": 1.0, "chassis": 1.0, "power": 1.0},
    )


def _snap(unit: UnitView | None = None, visible: tuple = (), tick: int = 100):
    return ObservationSnapshot(
        tick=tick,
        sun_flux=500.0,
        temperature_c=-20.0,
        landing_site=(0, 0),
        unit=unit or _unit(),
        grid_width=64,
        grid_height=64,
        visible_deposits=visible,
        visible_wrecks=(),
        lab_results=(),
        survey_state=None,
        geophysics=(),
    )


def _cell(kind: str = "metal_ore", mean: float = 50.0, var: float = 1.0,
          grade: str = "indicated"):
    return B.CellBelief(mean=mean, var=var, n_meas=3, kind=kind, grade=grade)


def _store(cells: dict):
    st = B.BeliefStore()
    st.cells = dict(cells)
    return st


# ---------------- checkpoint 1: the energy-state re-decline ----------------


def test_the_marginal_decline_reopens_on_the_recovery_crossing():
    """The registered seam itself: a decline whose recorded energy
    context sat BELOW the survival line (the marginal state -- the
    craft could afford nothing when the books said no) is re-opened by
    a poll that reads at/above the line; the healthy-context entry in
    the same book is NOT. The exact re-opened set, and the materiality
    line is the shipped ENERGY_RESERVE_FRAC -- never a new constant."""
    book = {(5, 5): 0.10, (7, 7): 0.60}
    # the poll's own energy state: the tank fraction, read off the
    # snapshot the decide path already consumes
    frac = SB.decline_energy_frac(_snap(unit=_unit(energy=54.0, battery=60.0)))
    assert frac == pytest.approx(0.9)
    assert SB.reopen_declined(book, frac) == ((5, 5),)
    # the line's own semantics: below = marginal, at/above = operational
    assert SB.decline_energy_marginal(0.2499) is True
    assert SB.decline_energy_marginal(SB.ENERGY_RESERVE_FRAC) is False
    # the direction that can make a marginal decline wrong is RECOVERY:
    # a poorer poll never re-opens (a survival state cannot un-decline)
    assert SB.reopen_declined(book, 0.05) == ()
    # a degenerate battery reads 0.0 (marginal) -- no division by zero
    assert SB.decline_energy_frac(_snap(unit=_unit(energy=1.0, battery=0.0))) == 0.0


def test_the_wired_poll_reopens_and_re_decides_by_the_existing_path():
    """The wiring: gate on, a marginal-context entry, a recovered tank
    -- the poll's re-open block pops the entry and the EXISTING decide
    path re-runs mine_or_decline on the very same poll (the fresh
    verdict re-recorded WITH the fresh energy context; never
    auto-committed, never auto-re-declined by the seam itself)."""
    cell = _cell("metal_ore", mean=60.0, grade="inferred")
    cell.last_window = sensing.window_of(100)  # same window: the map stands still
    brain = ScriptedBrain(known_deposits=((5, 5),))
    brain.beliefs = _store({(5, 5): cell})
    brain.declined = {(5, 5): "uneconomic by ledger"}
    brain.declined_energy = {(5, 5): 0.10}
    obs = _snap(visible=((5, 5, "metal_ore", 80.0),))
    actions = brain.decide(obs)
    # the before/after states: the entry was re-opened, the ledger then
    # re-declined it (the map is still inferred) with the FRESH context
    assert brain.declined == {(5, 5): "uneconomic by ledger"}
    assert brain.declined_energy[(5, 5)] == pytest.approx(50.0 / 60.0)
    assert actions[0].type != "mine"  # the ledger still says no


def test_the_healthy_decline_ignores_noise_and_persists():
    """The hysteresis (the shipped band): a decline made at a HEALTHY
    fraction is not re-opened by noise within the class -- nor by any
    later healthy state (noise or swing); an entry still marginal is
    not re-opened while the state stays marginal. The wired poll leaves
    the books byte-identical."""
    book = {(5, 5): 0.60, (7, 7): 0.30}
    assert SB.reopen_declined(book, 0.55) == ()  # noise, same class
    assert SB.reopen_declined(book, 0.90) == ()  # a big swing, same class
    assert SB.reopen_declined({(5, 5): 0.10}, 0.20) == ()  # still marginal
    # the wired poll: the healthy-context book is untouched (the cell
    # sits out of sensor range -- the underfoot branch would refresh the
    # entry's context every poll by the ledger's own re-evaluation,
    # which is the DECIDE path's cadence, not the re-open seam's)
    target = (30, 30)
    brain = ScriptedBrain(known_deposits=(target,))
    brain.beliefs = _store({target: _cell("metal_ore", mean=60.0,
                                          grade="inferred")})
    brain.declined = {target: "uneconomic by ledger"}
    brain.declined_energy = {target: 0.60}
    before = dict(brain.declined), dict(brain.declined_energy)
    brain.decide(_snap(unit=_unit(energy=33.0)))  # 0.55: noise
    after = dict(brain.declined), dict(brain.declined_energy)
    assert before == after


def test_the_reopen_can_flip_the_verdict_when_the_map_improved():
    """The honest chain that makes the seam matter: a cell declined
    'uneconomic by ledger' at an inferred grade while the craft was
    energy-poor; the map then improves (the lab confirmation the
    recovery makes affordable) and the tank recovers -- the poll
    re-opens the entry, the EXISTING decide path re-runs the ledger on
    the CURRENT map, the verdict flips and the craft walks to the
    prospect. The CONTROL: the same improved map with a
    healthy-context decline -- the energy state did NOT change class,
    the decline STANDS (the map improvement alone is not the
    registered trigger)."""
    target = (30, 30)  # out of sensor range: no censoring contradiction

    def _brain(energy_ctx: float):
        br = ScriptedBrain(known_deposits=(target,))
        br.beliefs = _store({target: _cell("metal_ore", mean=55.0,
                                            var=16.0, grade="confirmed")})
        br.declined = {target: "uneconomic by ledger"}
        br.declined_energy = {target: energy_ctx}
        return br

    # the marginal context + the recovered poll: the wrong decline is
    # corrected by the honest chain
    brain = _brain(0.10)
    actions = brain.decide(_snap())
    assert actions[0].type == "move_to"
    assert (actions[0].x, actions[0].y) == target
    assert brain.declined == {}  # the re-opened entry never re-recorded
    # the healthy-context control: the same improved map, the decline
    # stands (no energy-state class change, no re-examination)
    brain2 = _brain(0.50)
    actions2 = brain2.decide(_snap())
    assert brain2.declined == {target: "uneconomic by ledger"}
    assert not (actions2[0].type == "move_to"
                and (actions2[0].x, actions2[0].y) == target)


def test_the_gate_off_poll_never_touches_the_books(monkeypatch):
    """The default-off corpus pin: gate off, the poll never reads the
    energy state and never touches either book (the re-open block and
    the recording both ride the gate -- the legacy corpus
    byte-identical)."""
    monkeypatch.delenv("VON_SURVEY_BRAIN", raising=False)
    cell = _cell("metal_ore", mean=60.0, grade="inferred")
    cell.last_window = sensing.window_of(100)
    brain = ScriptedBrain(known_deposits=((5, 5),))
    brain.beliefs = _store({(5, 5): cell})
    brain.declined = {(5, 5): "uneconomic by ledger"}
    brain.declined_energy = {(5, 5): 0.10}
    before = dict(brain.declined), dict(brain.declined_energy)
    brain.decide(_snap(visible=((5, 5, "metal_ore", 80.0),)))
    after = dict(brain.declined), dict(brain.declined_energy)
    assert before == after


def test_the_energy_book_rides_the_save_additively():
    """The declined book's energy context is ADDITIVE on the save: the
    round trip carries it, an OLD pickle (no key) resumes empty and its
    entries then read healthy -- never re-opened (no invented state);
    the hop reset still clears both books."""
    monkey_env = pytest.MonkeyPatch()
    monkey_env.setenv("VON_SURVEY_BRAIN", "1")
    try:
        brain = ScriptedBrain()
        brain.declined = {(7, 7): "below rig reach"}
        brain.declined_energy = {(7, 7): 0.10}
        rt = ScriptedBrain.from_dict(json.loads(json.dumps(brain.to_dict())))
        assert rt.declined == {(7, 7): "below rig reach"}
        assert rt.declined_energy == {(7, 7): 0.10}
        # an OLD save (no N70-A key) resumes empty, derived-healthy
        old = brain.to_dict()
        old.pop("declined_energy")
        rt2 = ScriptedBrain.from_dict(old)
        assert rt2.declined == {(7, 7): "below rig reach"}
        assert rt2.declined_energy == {}
        assert SB.reopen_declined(rt2.declined_energy, 0.9) == ()
        # the hop reset clears both books (the planet-local semantics)
        rt2.on_relocate()
        assert rt2.declined == {} and rt2.declined_energy == {}
    finally:
        monkey_env.undo()


# ---------------- checkpoint 2: the cross-world deep EV search ----------------


def _geo_fixture():
    """The controlled geo_worlds record set: two/three measured worlds
    with different residual prospects, one first-pass-only record and
    one never-known planet."""
    return {
        "w-rich": {
            "provenance": "own",
            "confidence": 1.0,
            "measured": [
                {"site": [5, 5], "mean": 60.0, "var": 4.0,
                 "grade": "confirmed", "provenance": "own"},
                {"site": [6, 6], "mean": 40.0, "var": 4.0,
                 "grade": "indicated", "provenance": "own"},
            ],
            "deposit_facts": {},
        },
        "w-halfdead": {
            "provenance": "own",
            "confidence": 1.0,
            "measured": [
                {"site": [1, 1], "mean": 60.0, "var": 4.0,
                 "grade": "confirmed", "provenance": "own"},
                {"site": [2, 2], "mean": 40.0, "var": 4.0,
                 "grade": "indicated", "provenance": "own"},
            ],
            "deposit_facts": {
                "2,2": {"verdict": "decline",
                        "reason": "uneconomic by ledger",
                        "provenance": "own"},
            },
        },
        "w-inherited": {
            "provenance": "inherited:p1",
            "confidence": 0.5,
            "measured": [
                {"site": [3, 3], "mean": 100.0, "var": 9.0,
                 "grade": "confirmed", "provenance": "inherited:p1"},
            ],
            "deposit_facts": {},
        },
        "w-richonly": {"rich": 1.4, "tick": 10, "provenance": "own"},
    }


_TICKETS = {
    "w-rich": 1000.0, "w-halfdead": 1000.0, "w-inherited": 2000.0,
    "w-richonly": 500.0, "w-unknown": 10.0,
}


def test_the_ranked_candidates_are_the_books_ev_arithmetic():
    """The ranking IS the EV arithmetic of the books -- pinned exactly,
    and re-derived by the battery's own audit from the fixture rows
    (the firewall's operational half: nothing but the books and the
    tickets can produce this order)."""
    plan = SB.world_survey_plan(_geo_fixture(), "here", _TICKETS,
                                fuel_kg=3000.0)
    order = tuple(o.planet_id for o in plan)
    assert order == ("w-rich", "w-halfdead", "w-inherited",
                    "w-richonly", "w-unknown")
    # -- the audit: re-derive each world's expected book from its rows
    def _expected(rec):
        dead = {
            k for k, v in (rec.get("deposit_facts") or {}).items()
            if v.get("verdict") in ("refuted", "decline")
        }
        book = 0.0
        for row in rec.get("measured") or ():
            site = tuple(row["site"])
            if f"{site[0]},{site[1]}" in dead:
                continue
            book += row["mean"] * KNOWLEDGE_DRESSING[row["grade"]]
        return float(rec.get("confidence", 1.0)) * book

    audit = {
        pid: _expected(rec) for pid, rec in _geo_fixture().items()
    }
    by_id = {o.planet_id: o for o in plan}
    assert by_id["w-rich"].expected_kg == pytest.approx(audit["w-rich"])
    assert by_id["w-rich"].expected_kg == pytest.approx(60.0 * 1.0 + 40.0 * 0.6)
    assert by_id["w-halfdead"].expected_kg == pytest.approx(
        audit["w-halfdead"])  # the declined cell is OUT of the live book
    assert by_id["w-halfdead"].expected_kg == pytest.approx(60.0)
    assert by_id["w-inherited"].expected_kg == pytest.approx(0.5 * 100.0)
    # the honest round trip: outbound + the same back (SURVEY_ROUND_TRIP)
    for pid, one_way in _TICKETS.items():
        assert by_id[pid].one_way_kg == pytest.approx(one_way)
        assert by_id[pid].round_trip_kg == pytest.approx(
            SB.SURVEY_ROUND_TRIP * one_way)
    # the value-per-cost scores (the SurveyOption.score precedent)
    assert by_id["w-rich"].score == pytest.approx(84.0 / 2000.0)
    assert by_id["w-halfdead"].score == pytest.approx(60.0 / 2000.0)
    assert by_id["w-inherited"].score == pytest.approx(50.0 / 4000.0)
    # the tank verdict: the 4000 kg round trip does NOT fit 3000 kg
    assert by_id["w-rich"].affordable is True
    assert by_id["w-inherited"].affordable is False
    # the audit re-derives the whole ranking from the books alone
    # (the class rule: a live measured book -> the EV score; a record
    # with no live book -> by the price of the look; no record -> last)
    geo = _geo_fixture()
    rows_audit = []
    for pid in sorted(_TICKETS):
        rec = geo.get(pid)
        live_book = audit.get(pid, 0.0)
        if rec is not None and live_book != 0.0:
            key = (0, -live_book / max(SB.SURVEY_ROUND_TRIP
                                       * _TICKETS[pid], 1.0), pid)
        elif rec is not None:
            key = (1, SB.SURVEY_ROUND_TRIP * _TICKETS[pid], pid)
        else:
            key = (2, SB.SURVEY_ROUND_TRIP * _TICKETS[pid], pid)
        rows_audit.append((key, pid))
    order_audit = tuple(pid for _key, pid in sorted(rows_audit))
    assert order_audit == order


def test_the_unknown_world_never_ranks_above_a_measured_one():
    """The night-63 rule at the BRAIN level: the unknown world's look is
    the CHEAPEST ticket in the fixture and the measured world's the
    most expensive -- the unknown still ranks LAST (never above a
    measured one on a guess); the first-pass-only (rich, bookless)
    record sits between -- known, never unknown, but unpriceable in kg."""
    plan = SB.world_survey_plan(_geo_fixture(), "here", _TICKETS)
    order = [o.planet_id for o in plan]
    assert order.index("w-unknown") > order.index("w-rich")
    assert order.index("w-unknown") > order.index("w-inherited")
    assert order.index("w-richonly") < order.index("w-unknown")
    assert order.index("w-richonly") > order.index("w-inherited")
    # the extreme: even a 1 kg measured book outranks the cheapest guess
    geo = {"w-tiny": {"provenance": "own", "confidence": 1.0,
                      "measured": [{"site": [9, 9], "mean": 1.0,
                                    "var": 1.0, "grade": "confirmed",
                                    "provenance": "own"}],
                      "deposit_facts": {}}}
    tickets = {"w-tiny": 4000.0, "w-cheap-unknown": 1.0}
    plan2 = SB.world_survey_plan(geo, "here", tickets)
    assert [o.planet_id for o in plan2] == ["w-tiny", "w-cheap-unknown"]


def test_the_world_plan_is_pure_and_deterministic():
    """Identical inputs -> the identical ranking (three full runs), and
    the inputs are never mutated: the geo records and the tickets are
    deep-equal before and after (a pure function of the books, no
    random draw anywhere)."""
    geo = _geo_fixture()
    snapshot_geo = json.loads(json.dumps(geo))
    tickets = dict(_TICKETS)
    plans = []
    for _ in range(3):
        plans.append(SB.world_survey_plan(geo, "here", tickets,
                                           fuel_kg=3000.0))
    assert plans[0] == plans[1] == plans[2]
    assert json.loads(json.dumps(geo)) == snapshot_geo
    assert tickets == _TICKETS
    # the current world never ranks, and no honest price means no
    # candidate at all (the menu's own not-published doctrine)
    geo2 = dict(geo)
    geo2["here"] = geo2.pop("w-rich")  # the here world holds a book
    plan2 = SB.world_survey_plan(geo2, "here", _TICKETS)
    assert all(o.planet_id != "here" for o in plan2)
    geo3 = dict(geo)
    geo3["w-no-ticket"] = geo3["w-rich"]  # a record with NO menu row
    assert all(o.planet_id != "w-no-ticket" for o in
               SB.world_survey_plan(geo3, "here", _TICKETS))


def test_surface_residual_flags():
    """The trigger facts: the live prospects are the map's non-refuted
    cells at/above the doubt-band floor; exhausted = measurements exist
    and NONE is live (an unmeasured map is NOT exhausted -- the survey
    has not started); the declined count rides the brain's book."""
    live = _store({
        (5, 5): _cell("regolith", mean=50.0),   # p ~ 0.5: above the floor
        (9, 9): _cell("regolith", mean=2.0),    # noise: below the floor
    })
    assert SB.surface_residual(live, {(9, 9)}) == {
        "live_prospects": 1, "refuted": 0, "declined": 1,
        "exhausted": False,
    }
    dead = _store({
        (5, 5): _cell("regolith", mean=50.0),
        (9, 9): _cell("regolith", mean=2.0),
    })
    dead.cells[(5, 5)].refuted = True
    dead.cells[(9, 9)].refuted = True
    assert SB.surface_residual(dead) == {
        "live_prospects": 0, "refuted": 2, "declined": 0,
        "exhausted": True,
    }
    fresh = _store({})
    assert SB.surface_residual(fresh) == {
        "live_prospects": 0, "refuted": 0, "declined": 0,
        "exhausted": False,  # unmeasured, not exhausted
    }


def test_survey_advice_gains_next_worlds_additively():
    """The advice dict adds keys ONLY: the two-argument call publishes
    exactly the pre-N70-A key set (no next_worlds key), the world-fed
    call adds the block (the ranked candidates + the residual flags);
    deterministic, JSON-safe, and truth-free by key set."""
    st = _store({(5, 5): _cell("metal_ore", mean=55.0, var=16.0)})
    st.refresh_hypotheses(0, force=True)
    obs = _snap()
    plain = SB.survey_advice(st, obs)
    assert "next_worlds" not in plain  # the additive contract
    assert set(plain) >= {
        "cells", "structures", "ledger", "route", "budget", "measurements",
    }
    advice = SB.survey_advice(
        st, obs,
        geo_worlds=_geo_fixture(), here_pid="here",
        tickets=_TICKETS, fuel_kg=3000.0, declined={(5, 5)},
    )
    assert set(advice) == set(plain) | {"next_worlds"}
    nw = advice["next_worlds"]
    assert nw["here_residual"] == {
        "live_prospects": 1, "refuted": 0, "declined": 1,
        "exhausted": False,
    }
    rows = nw["candidates"]
    assert [r["planet_id"] for r in rows] == [
        "w-rich", "w-halfdead", "w-inherited", "w-richonly", "w-unknown",
    ]
    assert rows[0]["expected_kg"] == pytest.approx(84.0)
    assert rows[0]["round_trip_kg"] == pytest.approx(2000.0)
    assert rows[0]["score"] == pytest.approx(0.042)
    assert rows[0]["affordable"] is True
    assert rows[0]["class"] == "measured"
    assert rows[4]["class"] == "unknown"
    # deterministic + JSON-safe (the LLM context is JSON)
    advice2 = SB.survey_advice(
        st, obs,
        geo_worlds=_geo_fixture(), here_pid="here",
        tickets=_TICKETS, fuel_kg=3000.0, declined={(5, 5)},
    )
    assert advice == advice2
    json.dumps(advice, sort_keys=True)
    # the rows cap: the advice stays bounded (the cells-8 precedent)
    many = {f"w-{i:02d}": 1.0 + i for i in range(64)}
    capped = SB.survey_advice(
        st, obs, geo_worlds={}, here_pid="here", tickets=many
    )
    assert len(capped["next_worlds"]["candidates"]) == SB.NEXT_WORLD_ROWS
    # the tank unpriced: affordable is None (never a silent verdict)
    unpriced = SB.world_survey_plan(_geo_fixture(), "here", _TICKETS)
    assert all(o.affordable is None for o in unpriced)


def test_the_remainder_code_is_truth_free_by_key_set():
    """The firewall pin for the new code (the routing battery's own
    source discipline): the survey brain never touches a truth symbol,
    a random draw or a survey-context accessor."""
    src = open("vnp_sim/units/survey_brain.py").read()
    for forbidden in (
        "deposit_fields", "deposit_abundance", "SurveyContext",
        "_typed", "set_survey_context", "ground truth", "rng",
        "full_snapshot", "subsurface_for", "import random", "random.",
        "numpy",
    ):
        assert forbidden not in src, forbidden
    # the advice block's key set (recursively): no truth key rides it
    st = _store({(5, 5): _cell("metal_ore", mean=55.0, var=16.0)})
    st.refresh_hypotheses(0, force=True)
    advice = SB.survey_advice(
        st, _snap(),
        geo_worlds=_geo_fixture(), here_pid="here",
        tickets=_TICKETS, fuel_kg=3000.0, declined={(5, 5)},
    )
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

    walk(advice)


def test_the_live_wiring_publishes_the_ranked_next_worlds(monkeypatch):
    """The end-to-end seam: the ship's geo_worlds records + the hop
    menu's own one-way tickets flow into the pilot context's survey
    advice -- the LLM packet carries the ranked NEXT-world candidates,
    the measured world first with the books' own arithmetic, the
    unknown tail by the price of the look."""
    import vnp_sim.ai as ai_mod
    from vnp_sim.ai import memory as mem
    from vnp_sim.ai import protocol as proto
    from vnp_sim.universe.sim import SimState, rover_unit_id

    monkeypatch.setattr(ai_mod, "AI_RUNTIME", True)
    monkeypatch.setattr(ai_mod, "VKL", True)
    sim = SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    sim.dispatch_bot_action(ship.id, {"type": "deploy"})
    rid = rover_unit_id(ship.id)
    rover = sim.get_surface(ship.rover_planet_id).units.get(rid)
    assert rover is not None and rover.alive
    # a menu planet gets a measured record (the ship's own books)
    menu = sim.reachable_targets(ship)
    assert menu
    pid = menu[0]["planet_id"]
    mem.ensure_memory(ship)
    mem.geo_note_measurement(ship.ai_memory, pid, (5, 5), 60.0, 4.0,
                            "confirmed", 10)
    mem.geo_note_measurement(ship.ai_memory, pid, (6, 6), 40.0, 4.0,
                            "indicated", 10)
    obs = proto.build_observation(sim, ship)
    survey = obs["geo_advice"]["survey"]
    nw = survey["next_worlds"]
    # the current surface: the orbital catalogue cells are live (the
    # survey has NOT exhausted the map -- the trigger is a fact)
    assert nw["here_residual"]["live_prospects"] == B.ORBITAL_CATALOGUE
    assert nw["here_residual"]["exhausted"] is False
    rows = nw["candidates"]
    assert len(rows) == SB.NEXT_WORLD_ROWS
    first = rows[0]
    assert first["planet_id"] == pid
    assert first["class"] == "measured"
    assert first["live_cells"] == 2
    assert first["expected_kg"] == pytest.approx(60.0 * 1.0 + 40.0 * 0.6)
    assert first["round_trip_kg"] == pytest.approx(
        SB.SURVEY_ROUND_TRIP * menu[0]["fuel_kg"])
    # the rest are unknown worlds ranked by the price of the look
    assert all(r["class"] == "unknown" for r in rows[1:])
    tail = [r["round_trip_kg"] for r in rows[1:]]
    assert tail == sorted(tail)
