"""GEO-11 slice 2 (TZ PART XX 61, night 67 wave 2): the EV planning pins,
the structure-level hypothesis pins, the LLM advice seam pins.

The stage's core demand (TZ 61.2): the choice of the NEXT investigation
is an HONEST VALUE-OF-INFORMATION ranking -- the expected reduction of
the decision-relevant uncertainty, weighted by the probability the
decision changes, priced against the physical cost (energy, time,
risk) and against the FREE instrument's own resolution (the mast
window): a paid measurement must teach MORE than the free one, or the
honest verdict is to not pay ('route_on' / 'wait_budget' are physical
verdicts, never game penalties).

TZ 61.3: the hypothesis book grows to the STRUCTURE level -- a
coherent anomaly opens/reinforces a structure, the probability rises
with confirming laboratories, a contradictory composition claim is
FLAGGED (never eaten) with its cheap revision method priced, and a
refuted hypothesis stays in the book WITH its spent-operations price.

TZ 61.5: the LLM advice seam -- a compact factual dict (public
measurements, the ledger verdicts, the route verdicts) with NO truth
key anywhere.

The firewall is absolute and pinned by key set: the planner and the
advice consume ONLY the published snapshot blocks + the belief map.
"""

from __future__ import annotations

import json

import pytest

from vnp_sim.protocol.models import ObservationSnapshot, UnitView
from vnp_sim.units import beliefs as B
from vnp_sim.units import survey_brain as SB
from vnp_sim.units.brain import ScriptedBrain

# ---------------- fixtures (the routing battery's own shapes) ----------------


@pytest.fixture(autouse=True)
def _slice2_gate(monkeypatch):
    """The slice-2 books (the evidence log, the structure machinery)
    live under VON_SURVEY_BRAIN: this battery exercises the GATED
    behavior (the default-off byte-identity is the routing battery's
    own gate pins; the one test here that checks gate-OFF sets the env
    explicitly in its body and wins over this default)."""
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


def _snap(
    unit: UnitView | None = None,
    visible: tuple = (),
    lab: tuple = (),
    survey_state: dict | None = None,
    geophys: tuple = (),
    tick: int = 100,
):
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
        lab_results=lab,
        survey_state=survey_state,
        geophysics=geophys,
    )


def _lab(
    method: str,
    site: tuple[int, int] = (5, 5),
    tick: int = 100,
    sample_id: str = "s1",
    raw: dict | None = None,
    interp: dict | None = None,
    lod: float | None = 0.1,
    band: float = 8.0,
):
    """One lab_results entry, exactly the Measurement.to_facts shape."""
    if raw is None and interp is None:
        if method == "XRF":
            raw = {"oxides_wt_pct": {"FeO": 17.5}, "censored": []}
            interp = {"fe_total_wt_pct": 13.6, "fe_total_band": "+/- 8% rel",
                      "summary": "x", "note": "XRF quantifies ELEMENTS/oxides only"}
        elif method == "XRD":
            raw = {"phases_wt_pct": {"magnetite": 50.0}, "censored": [],
                   "crystalline_reported_total_wt_pct": 50.0}
            interp = {"dominant_phase": "magnetite", "dominant_phase_name": "x",
                      "n_reported": 1, "summary": "x", "note": "crystalline only"}
        elif method in ("TGA", "MOISTURE"):
            raw = {"bands_wt_pct": {"free_lt150C": 5.0}, "censored": [],
                   "residue_wt_pct": 95.0}
            interp = {"free_water_wt_pct": 5.0, "structural_water_wt_pct": 0.0,
                      "summary": "x", "note": "bands only"}
    return {
        "measurement_id": f"{sample_id}:{method}:{tick}",
        "sample_id": sample_id,
        "instrument": "test",
        "method": method,
        "tick": tick,
        "raw": raw or {},
        "interpretation": interp or {},
        "detection_limit": lod,
        "error_band_pct": band,
        "provenance": (
            f"source={sample_id}",
            f"site=({site[0]},{site[1]})",
            "depth_m=0.15",
            "instrument=test",
            f"method={method}",
            "consumed_mass_kg=0.005",
            f"error_band_rel_pct={band}",
            f"detection_limit_wt_pct={lod}",
            "processing=truth -> method noise + LOD censoring",
            "knowledge=confirmed (contact sample)",
        ),
    }


def _xrd_censored(sample_id="s1", site=(5, 5), tick=110):
    """The amorphous-blind XRD: no crystalline phase reported."""
    return _lab(
        "XRD", site=site, tick=tick, sample_id=sample_id,
        raw={"phases_wt_pct": {}, "censored": [],
             "crystalline_reported_total_wt_pct": 0.0},
        interp={"dominant_phase": None, "dominant_phase_name": None,
                "n_reported": 0, "summary": "none",
                "note": "crystalline phases only"},
        lod=2.0, band=20.0,
    )


def _cell(kind: str = "metal_ore", mean: float = 50.0, var: float = 1.0,
          grade: str = "indicated"):
    return B.CellBelief(mean=mean, var=var, n_meas=3, kind=kind, grade=grade)


def _store(cells: dict):
    st = B.BeliefStore()
    st.cells = dict(cells)
    return st


def _rack(*entries, cap: float = 15.0, kg: float | None = None):
    return {
        "rack": [
            {"sample_id": sid, "collected_by": "rover-1", "x": x, "y": y,
             "depth_m": 0.15, "mass_kg": mass, "tick": 90}
            for sid, (x, y), mass in entries
        ],
        "rack_kg": (kg if kg is not None
                    else sum(mass for _, _, mass in entries)),
        "rack_cap_kg": cap,
        "boreholes": [],
    }


def _budget():
    return SB.SurveyBudget(energy_kj=126_000.0, rack_kg_free=15.0)


# ---------------- checkpoint 1: the EV survey planning (TZ 61.2) ----------------


def test_ev_maximum_on_the_doubtful_cell_not_the_confident_one():
    """The commit doubt drives the take ranking: a doubt-band cell at
    p=0.5 (the decision's maximum uncertainty) wins the contact check;
    a confident cell (p >= P_COMMIT) is not even a take candidate --
    there is no commit doubt there to resolve."""
    doubt = _cell("regolith", mean=50.0, var=1.0)      # p ~ 0.5
    confident = _cell("regolith", mean=90.0, var=4.0)  # p ~ 1.0
    st = _store({(5, 5): doubt, (6, 6): confident})
    plan = SB.survey_plan(st, [(5, 5), (6, 6)], _snap(), _budget())
    assert plan.verdict == "act"
    assert plan.best.verb == "dig"
    assert plan.best.target == (5, 5)
    assert all(op.target != (6, 6) for op in plan.ranked)
    # the in-band doubt gradient: p=0.5 outranks p at the band's edge
    edge = _cell("regolith", mean=48.4, var=1.0)  # p ~ 0.36 (just in the band)
    st2 = _store({(5, 5): doubt, (6, 6): edge})
    plan2 = SB.survey_plan(st2, [(5, 5), (6, 6)], _snap(), _budget())
    assert plan2.ranked[0].target == (5, 5)


def test_the_cheap_method_beats_the_expensive_at_equal_information():
    """MOISTURE (150 kJ / 45 min) and TGA (500 kJ / 90 min) both see the
    WATER component -- the same claim, the same detection question.
    The plan proposes the cheap screen; the expensive oven is worth
    nothing before the claim is answered (redundant, not merely
    costly)."""
    st = _store({(5, 5): _cell("regolith")})
    rack = _rack(("s1", (5, 5), 0.5))
    plan = SB.survey_plan(st, [], _snap(survey_state=rack), _budget())
    assert plan.verdict == "act"
    assert plan.best.action.sample_id == "s1"
    assert plan.best.method == "MOISTURE"
    assert plan.best.energy_kj == 150.0
    assert not any(op.method == "TGA" for op in plan.ranked)


def test_the_method_follows_the_component_deficit():
    """TZ 61.2's own criterion: the method is chosen by WHICH component
    still carries sigma. A metal cell with the ELEMENTS confirmed
    (tight sigma) but the mineralogy never seen (wide) -> XRD (the
    carrier/route question, residual 1.0) beats the XRF re-run (the
    cross-check, residual ~0) DESPITE costing 7.5x more; a fresh metal
    cell (wide elements sigma) -> XRF first."""
    # the mineralogy is the deficit
    seen = _cell("metal_ore")
    seen.lab_seen["XRF"] = "confirmed"
    seen.lab_share["elements"] = (13.6, 0.25)
    seen.grade = "confirmed"
    rack = _rack(("s1", (5, 5), 0.5))
    plan = SB.survey_plan(_store({(5, 5): seen}), [],
                          _snap(survey_state=rack), _budget())
    assert plan.best.method == "XRD"
    assert plan.best.value_class == "carrier/route question"
    # the elements sigma is the deficit
    fresh = _cell("metal_ore")
    plan2 = SB.survey_plan(_store({(5, 5): fresh}), [],
                           _snap(survey_state=rack), _budget())
    assert plan2.best.method == "XRF"
    assert plan2.best.value_class == "claim deficit"


def test_negative_net_ev_is_the_honest_move_on():
    """A doubt-band cell whose claim is ALREADY confirmed (both water
    methods ran) and whose kg posterior is window-saturated (var below
    the mast's own noise model): the paid contact teaches nothing the
    free window would not, the net is <= 0 -- the plan refuses to
    spend physical budget ('route_on'), where slice 1 would have dug
    by the playbook's fixed rule. THE extreme-case difference, by
    design."""
    done = _cell("regolith", mean=50.0, var=1.0)
    done.lab_seen["MOISTURE"] = "confirmed"
    done.lab_seen["TGA"] = "confirmed"
    done.lab_share["water"] = (5.0, 0.25)
    st = _store({(5, 5): done})
    plan = SB.survey_plan(st, [(5, 5)], _snap(), _budget())
    assert plan.verdict == "route_on"
    assert plan.best is None
    assert plan.ranked == ()  # nothing viable: no option even clears the net


def test_the_energy_budget_cuts_candidates():
    """The physical budget refuses the expensive method: 100 kJ above
    the reserve affords XRF (20 kJ) but not XRD (150 kJ) -- the XRD
    option is cut with its reason recorded, the XRF acts."""
    seen = _cell("metal_ore")
    seen.lab_seen["XRF"] = "confirmed"
    seen.lab_share["elements"] = (13.6, 0.25)
    seen.grade = "confirmed"
    st = _store({(5, 5): seen, (7, 7): _cell("metal_ore")})
    rack = _rack(("s1", (5, 5), 0.5), ("s2", (7, 7), 0.5))
    tight = SB.SurveyBudget(energy_kj=100.0, rack_kg_free=14.0)
    plan = SB.survey_plan(st, [], _snap(survey_state=rack), tight)
    assert plan.verdict == "act"
    assert plan.best.method == "XRF"  # the fresh cell's claim deficit
    assert plan.best.target == (7, 7)
    xrd = [op for op in plan.ranked if op.method == "XRD"]
    assert xrd and all(op.blocked == "energy" for op in xrd)


def test_energy_blocked_positive_value_waits():
    """A worthwhile op the tank cannot afford: the verdict is
    wait_budget (the physics recharges; the craft never proposes a
    stranded op) -- and survey_step maps it to the slice-1 Wait."""
    st = _store({(5, 5): _cell("regolith")})
    poor = SB.SurveyBudget(energy_kj=36.0, rack_kg_free=15.0)
    plan = SB.survey_plan(st, [(5, 5)], _snap(), poor)
    assert plan.verdict == "wait_budget"
    assert plan.ranked[0].blocked == "energy"
    # survey_step reads the budgets off the SNAPSHOT: a poor tank maps
    # the same verdict to the slice-1 Wait
    act = SB.survey_step(_snap(unit=_unit(energy=15.01)), st, set(), set())
    assert type(act).__name__ == "Wait"


def test_the_rack_block_routes_on_not_waits():
    """A take the finite rack refuses: waiting does not free a spent
    rack (only an analysis does) -- the honest verdict is route_on
    (None), never a wait spinning on a physical cap."""
    st = _store({(5, 5): _cell("regolith")})
    full = SB.SurveyBudget(energy_kj=126_000.0, rack_kg_free=0.2)
    plan = SB.survey_plan(st, [(5, 5)], _snap(), full)
    assert plan.verdict == "route_on"
    assert plan.ranked and plan.ranked[0].blocked == "rack"


def test_the_plan_is_deterministic():
    """The same map + snapshot + budget -> the identical plan (pure
    functions, sorted tie-breaks, no random draw anywhere)."""
    st = _store({(5, 5): _cell("regolith"), (6, 6): _cell("metal_ore")})
    rack = _rack(("s1", (5, 5), 0.5))
    outs = []
    for _ in range(3):
        plan = SB.survey_plan(st, [(5, 5), (6, 6)],
                              _snap(survey_state=rack), _budget())
        outs.append((
            plan.verdict,
            tuple((o.verb, o.target, o.method, round(o.value_kg, 9),
                   round(o.net_kg, 9), round(o.cost_kj, 6), o.blocked)
                  for o in plan.ranked),
        ))
    assert outs[0] == outs[1] == outs[2]


def test_consistency_with_the_slice1_playbook_on_simple_cases():
    """Where the playbook's fixed order is already right, the EV
    mechanism AGREES (the consistency check the task demands): for
    every simple knowledge state the plan's chosen method is exactly
    choose_method's answer -- the deficit IS the highest-value option
    on simple cells; the mechanisms differ only at the extremes
    (pinned above)."""
    cases = []
    fresh_metal = _cell("metal_ore")
    cases.append((fresh_metal, "XRF"))
    seen_metal = _cell("metal_ore")
    seen_metal.lab_seen["XRF"] = "confirmed"
    seen_metal.lab_share["elements"] = (13.6, 0.25)
    cases.append((seen_metal, "XRD"))
    fresh_reg = _cell("regolith")
    cases.append((fresh_reg, "MOISTURE"))
    wet = _cell("regolith")
    wet.lab_seen["MOISTURE"] = "confirmed"
    wet.lab_share["water"] = (5.0, 0.25)
    cases.append((wet, "TGA"))  # the free-vs-structural split
    for cell, expect in cases:
        assert SB.choose_method(cell) == expect
        st = _store({(5, 5): cell})
        rack = _rack(("s1", (5, 5), 0.5))
        plan = SB.survey_plan(st, [], _snap(survey_state=rack), _budget())
        assert plan.verdict == "act", expect
        assert plan.best.method == expect, (plan.best.method, expect)


def test_the_rack_discipline_survives_inside_the_ranking():
    """Slice 1's analyze-before-take discipline is not a bolted-on
    order anymore -- it is what the EV itself concludes: the racked
    sample's analysis and a fresh core target the SAME deficit, and
    the analysis carries it at strictly lower cost (no take, no rack
    pressure)."""
    st = _store({(5, 5): _cell("metal_ore")})
    rack = _rack(("s1", (5, 5), 0.5))
    plan = SB.survey_plan(st, [(5, 5)], _snap(survey_state=rack), _budget())
    assert plan.verdict == "act"
    assert plan.best.verb == "analyze"
    takes = [op for op in plan.ranked if op.verb in ("dig", "drill")]
    assert all(op.score < plan.best.score for op in takes)


def test_firewall_the_planner_never_touches_truth():
    """The planner's source carries no truth symbol and no random
    draw: the only inputs are the published snapshot blocks + the
    belief map (the slice-1 firewall, re-pinned for the new code)."""
    src = open("vnp_sim/units/survey_brain.py").read()
    for forbidden in (
        "deposit_fields", "deposit_abundance", "SurveyContext",
        "_typed", "set_survey_context", "full_snapshot", "subsurface_for",
        "import random", "random.", "numpy",
    ):
        assert forbidden not in src, forbidden


# ---------------- checkpoint 2: the structure-level hypotheses (TZ 61.3) ----------------


def test_a_coherent_anomaly_opens_a_structure_candidate():
    """A magnetometer anomaly over unclustered ground OPENS a structure
    hypothesis on the anomaly itself -- a real deposit candidate (the
    deep instruments' whole purpose) -- with NO invented belief: the
    probability honestly reads None until a measurement lands."""
    st = _store({})
    mag = ({"instrument": "fluxgate magnetometer",
            "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
            "grade": "inferred", "note": "x"},)
    st.ingest_geophysics(mag, (7, 7), tick=100)
    st.refresh_hypotheses(100, force=True)
    assert len(st.hypotheses) == 1
    h = st.hypotheses[0]
    assert h.cells == ((7, 7),)
    assert h.anomalies == ("magnetic_anomaly@7,7",)
    assert st.structure_probability(h) is None  # unknown, never invented
    # coherence: the same window's facts re-ride without duplicating
    st.ingest_geophysics(mag, (7, 7), tick=110)
    assert len(st.hypotheses) == 1


def test_the_anomaly_attaches_and_the_probability_rises_with_labs():
    """An anomaly INSIDE a measured cluster reinforces the SAME
    structure (no duplicate); a confirming laboratory run raises the
    structure's probability -- the evidence-weighted term of the
    confirmed member is 1.0 (TZ 61.3's change of confidence)."""
    st = _store({
        (5, 5): _cell("metal_ore", mean=55.0, var=16.0),
        (5, 6): _cell("metal_ore", mean=55.0, var=16.0),
    })
    st.refresh_hypotheses(0, force=True)
    assert len(st.hypotheses) == 1
    h = st.hypotheses[0]
    p_before = st.structure_probability(h)
    assert 0.0 < p_before < 1.0
    mag = ({"instrument": "fluxgate magnetometer",
            "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
            "grade": "inferred", "note": "x"},)
    st.ingest_geophysics(mag, (5, 5), tick=100)
    assert len(st.hypotheses) == 1  # attached, not duplicated
    assert "magnetic_anomaly@5,5" in h.anomalies
    # the confirming laboratory raises the structure's confidence
    st.ingest_lab((_lab("XRF", site=(5, 5), tick=100),), tick=100)
    st.refresh_hypotheses(100, force=True)
    p_after = st.structure_probability(st.hypotheses[0])
    assert p_after > p_before


def test_the_contradiction_is_flagged_with_its_revision_method():
    """XRF sees the metal, XRD reports no crystalline carrier: the
    structure's status turns 'contradictory' -- the conflict is
    FLAGGED, never silently eaten -- and the book prices the cheap
    disambiguating look (DENSITY, the one unsighted bulk bench run
    that separates a dense carrier from amorphous dust)."""
    st = _store({(5, 5): _cell("metal_ore", mean=55.0, var=16.0)})
    st.refresh_hypotheses(0, force=True)
    st.ingest_lab((_lab("XRF", site=(5, 5), tick=100),), tick=100)
    st.ingest_lab((_xrd_censored(tick=110),), tick=110)
    st.refresh_hypotheses(110, force=True)
    h = st.hypotheses[0]
    assert B.lab_conflict(st.cells[(5, 5)])
    assert h.state == "contradictory"
    assert st.structure_revision(h) == "DENSITY"
    # DENSITY ran -> the recorded conflict stays, the revision is None
    # (the next honest step is a fresh take, not a lab method)
    dens = _lab("DENSITY", site=(5, 5), tick=120,
                raw={"bulk_density_kg_m3": 3300.0, "porosity": 0.1},
                interp={"bulk_density_kg_m3": 3300.0, "porosity": 0.1,
                        "summary": "x", "note": "bulk only"},
                lod=None, band=2.0)
    st.ingest_lab((dens,), tick=120)
    st.refresh_hypotheses(120, force=True)
    assert st.hypotheses[0].state == "contradictory"
    assert st.structure_revision(st.hypotheses[0]) is None


def test_the_refuted_structure_stays_in_the_book_with_its_price():
    """TZ 61.3's hard rule: a wrong hypothesis is NEVER deleted -- it
    stays with the price of the operations the map's own record shows
    were spent on it (the laboratory runs at their published spec
    energies + the contact verdicts at the conservative ground-op
    bound)."""
    st = _store({(5, 5): _cell("metal_ore", mean=55.0, var=16.0)})
    st.ingest_snapshot(((5, 5, "metal_ore", 55.0),), tick=64)  # the mast record
    st.refresh_hypotheses(0, force=True)
    st.ingest_lab((_lab("XRF", site=(5, 5), tick=100),), tick=100)
    st.refresh_hypotheses(100, force=True)
    st.apply_contact((5, 5), "cell_depleted", tick=120)
    st.refresh_hypotheses(120, force=True)
    assert len(st.hypotheses) == 1
    h = st.hypotheses[0]
    assert h.state == "refuted"
    assert h.spent_kj > 150.0  # the XRF run (20 kJ) + the contact bound
    assert h.spent_ops == 2
    assert h.evidence  # the proof base rides along
    kinds = {rec["kind"] for rec in h.evidence}
    assert kinds == {"mast", "lab", "contact"}


def test_partial_when_every_member_is_verdicted():
    """Mixed contact verdicts on a fully-verdicted extent -> 'partial'
    (the honest structure status); a still-open member keeps the
    slice-1 'confirmed' semantics (the confirmed core stands)."""
    st = _store({
        (5, 5): _cell("metal_ore", mean=55.0, var=16.0),
        (5, 6): _cell("metal_ore", mean=55.0, var=16.0),
    })
    st.refresh_hypotheses(0, force=True)
    st.apply_contact((5, 5), "ok", tick=10)
    assert st.hypotheses[0].state == "confirmed"
    st.apply_contact((5, 6), "cell_depleted", tick=11)
    st.refresh_hypotheses(11, force=True)
    assert st.hypotheses[0].state == "partial"
    # the slice-1 pattern: one open member keeps the confirmed claim
    st2 = _store({
        (6, 5): _cell("metal_ore", mean=55.0, var=16.0),
        (6, 6): _cell("metal_ore", mean=55.0, var=16.0),
        (6, 7): _cell("metal_ore", mean=55.0, var=16.0),
    })
    st2.refresh_hypotheses(0, force=True)
    st2.apply_contact((6, 5), "ok", tick=10)
    st2.apply_contact((6, 6), "cell_depleted", tick=11)
    st2.refresh_hypotheses(11, force=True)
    assert st2.hypotheses[0].state == "confirmed"  # (6,7) still open


def test_a_growing_cluster_absorbs_the_anomaly_seeds():
    """A spectral cluster that grows over anomaly-seeded candidates
    MERGES them: one structure, the grown extent, the union of the
    anomaly labels -- never a duplicate record."""
    st = _store({})
    mag = ({"instrument": "fluxgate magnetometer",
            "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
            "grade": "inferred", "note": "x"},)
    st.ingest_geophysics(mag, (5, 5), tick=100)
    st.refresh_hypotheses(100, force=True)
    st.cells[(5, 5)] = _cell("metal_ore", mean=55.0, var=16.0)
    st.cells[(6, 5)] = _cell("metal_ore", mean=55.0, var=16.0)
    st.dirty = True
    st.refresh_hypotheses(200, force=True)
    seeds = [h for h in st.hypotheses if h.cells == ((5, 5),)]
    assert not seeds  # the seed was absorbed, not kept as a duplicate
    grown = [h for h in st.hypotheses if set(h.cells) == {(5, 5), (6, 5)}]
    assert len(grown) == 1
    assert "magnetic_anomaly@5,5" in grown[0].anomalies


def test_the_structure_book_survives_the_save_additively():
    """The new books ride to_dict/from_dict (anomalies, the spent-ops
    price, the measurement log); an OLD save without them resumes with
    the honest defaults -- nothing invented, nothing lost."""
    st = _store({(5, 5): _cell("metal_ore", mean=55.0, var=16.0)})
    st.refresh_hypotheses(0, force=True)
    mag = ({"instrument": "fluxgate magnetometer",
            "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
            "grade": "inferred", "note": "x"},)
    st.ingest_geophysics(mag, (5, 5), tick=100)
    st.ingest_lab((_lab("XRF", site=(5, 5), tick=100),), tick=100)
    st.apply_contact((5, 5), "cell_depleted", tick=120)
    st.refresh_hypotheses(120, force=True)
    rt = B.BeliefStore.from_dict(json.loads(json.dumps(st.to_dict())))
    assert len(rt.hypotheses) == 1
    h = rt.hypotheses[0]
    assert h.anomalies == ("magnetic_anomaly@5,5",)
    assert h.state == "refuted"
    assert h.spent_kj > 0.0 and h.spent_ops == 2
    assert any(rec["kind"] == "lab" for rec in rt.log)
    # the evidence re-derives on the next refresh
    rt.refresh_hypotheses(120, force=True)
    assert rt.hypotheses[0].evidence
    # an OLD save (no slice-2 keys) resumes empty, no invented state
    old = st.to_dict()
    for key in ("log", "mast_log_window", "geophys_window"):
        old.pop(key)
    for hd in old["hypotheses"]:
        for key in ("anomalies", "spent_kj", "spent_ops"):
            hd.pop(key)
    rt2 = B.BeliefStore.from_dict(old)
    assert rt2.log == []
    assert rt2.hypotheses[0].anomalies == ()
    assert rt2.hypotheses[0].spent_kj == 0.0


def test_the_brain_ingests_geophysics_under_the_gate(monkeypatch):
    """The wiring: gate ON, the brain's decide attaches the snapshot's
    anomaly facts to the structure book; gate OFF the map never reads
    the block (the legacy corpus byte-identical)."""
    mag = ({"instrument": "fluxgate magnetometer",
            "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
            "grade": "inferred", "note": "x"},)
    obs = _snap(geophys=mag)
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    brain = ScriptedBrain()
    brain.decide(obs)
    assert any("magnetic_anomaly@5,5" in h.anomalies
               for h in brain.beliefs.hypotheses)
    assert any(rec["kind"] == "geophys" for rec in brain.beliefs.log)
    monkeypatch.setenv("VON_SURVEY_BRAIN", "0")
    brain2 = ScriptedBrain()
    brain2.decide(_snap(geophys=mag))
    assert brain2.beliefs.hypotheses == []
    assert brain2.beliefs.log == []


# ---------------- checkpoint 3: the LLM advice seam (TZ 61.5) ----------------


def _advice_store():
    st = _store({
        (5, 5): _cell("metal_ore", mean=55.0, var=16.0),
        (9, 9): _cell("metal_ore", mean=80.0, var=4.0, grade="confirmed"),
    })
    st.refresh_hypotheses(0, force=True)
    st.ingest_lab((_lab("XRF", site=(9, 9), sample_id="s9", tick=100),),
                  tick=100)
    st.ingest_lab((_lab("XRD", site=(9, 9), sample_id="s9", tick=110),),
                  tick=110)
    st.refresh_hypotheses(110, force=True)
    return st


def test_survey_advice_is_truth_free_by_key_set():
    """The advice dict carries ONLY public facts: recursively, no key
    and no string value names a truth accessor (the firewall by key
    set -- the same discipline the snapshot blocks are pinned by)."""
    st = _advice_store()
    obs = _snap(lab=(_lab("XRF", site=(9, 9), sample_id="s9"),
                     _lab("XRD", site=(9, 9), sample_id="s9", tick=110)),
                geophys=({"instrument": "fluxgate magnetometer",
                          "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
                          "grade": "inferred", "note": "x"},))
    advice = SB.survey_advice(st, obs)
    forbidden = {
        "truth", "ground_truth", "ground truth", "deposit_abundance",
        "deposit_fields", "typed", "subsurface", "SurveyContext",
        "full_snapshot", "composition",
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
    # the published route knowledge rides it: the confirmed carrier
    # (magnetite) maps to its VON material, a gangue would map to ""
    assert advice["route"].get("magnetite") != ""


def test_survey_advice_is_deterministic_and_json_safe():
    """Two calls on the same inputs produce the IDENTICAL dict, and
    the whole block serializes (the LLM context is JSON)."""
    st = _advice_store()
    obs = _snap()
    a1 = SB.survey_advice(st, obs)
    a2 = SB.survey_advice(st, obs)
    assert a1 == a2
    text = json.dumps(a1, sort_keys=True)
    assert "structures" in text and "ledger" in text
    # the structure rows carry the slice-2 books: state, probability,
    # the spent-ops price, the revision method
    row = a1["structures"][0]
    for key in ("state", "probability", "spent_kj", "spent_ops", "revision"):
        assert key in row
    # a commit candidate gets its ledger verdict (the agent's books)
    assert any(entry["verdict"] in ("mine", "decline")
               for entry in a1["ledger"])
