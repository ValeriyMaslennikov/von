"""GEO-11 slice 1 (TZ PART XX 61, night 67): the survey brain pins.

The stage's core demand: the prospector's brain REALLY CONSUMES the
survey verbs -- the laboratory results flow into the knowledge map with
the PER-METHOD honesty ladder (an instrument confirms only the claims
its own physics can see), the marginal doubt band becomes a CONTACT
check (dig / drill / analyze, chosen by the map's own deficit), the
physical budgets gate every proposal (energy below the survival reserve
= wait, never a stranded craft; the finite rack = analysis before any
new take), and the mine commitment runs through the agent's OWN reserve
ledger (its knowledge grade, its rig, its economics -- never the
world's truth) with route_facts refusing unrefinable targets.

The gate: VON_SURVEY_BRAIN=1 turns the behavior on; the default 0 keeps
the legacy corpus byte-identical. The gate differential itself is
pinned here (the same snapshot, two verdicts).

The firewall is pinned by key set: the survey brain consumes ONLY the
snapshot's published blocks + the belief map; the source never touches
a truth symbol; the agent's ledger record is an ESTIMATE (its own did,
its own reserve class), never the world's deposit model.
"""

from __future__ import annotations

import pytest

from vnp_sim.protocol.models import ObservationSnapshot, UnitView
from vnp_sim.units import beliefs as B
from vnp_sim.units import survey_brain as SB
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.world import sensing

# ---------------- fixtures ----------------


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
            raw = {"phases_wt_pct": {"anorthite": 50.0}, "censored": [],
                   "crystalline_reported_total_wt_pct": 50.0}
            interp = {"dominant_phase": "anorthite", "dominant_phase_name": "x",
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


def _cell(kind: str = "metal_ore", mean: float = 50.0, var: float = 1.0,
          grade: str = "indicated"):
    return B.CellBelief(mean=mean, var=var, n_meas=3, kind=kind, grade=grade)


def _store(cells: dict):
    st = B.BeliefStore()
    st.cells = dict(cells)
    return st


# ---------------- checkpoint 1: the lab slurp + the per-method ladder ----------------


def test_xrf_confirms_the_elemental_claim_only():
    """A metal-ore cell: XRF's Fe detection is CONTACT for the elemental
    claim -> the cell's grade rises to 'confirmed'; the kg posterior
    (the mast's measurand) is untouched -- a share and a mass are never
    mixed."""
    st = _store({(5, 5): _cell("metal_ore")})
    mean_before = st.cells[(5, 5)].mean
    st.ingest_lab((_lab("XRF"),), tick=100)
    c = st.cells[(5, 5)]
    assert c.grade == "confirmed"
    assert c.lab_seen["XRF"] == "confirmed"
    assert c.lab_share["elements"][0] == pytest.approx(13.6, abs=0.5)
    assert c.mean == mean_before  # the kg measurand is its own posterior
    assert "mineralogy" not in c.lab_seen  # XRF makes NO mineralogical claim


def test_xrf_never_confirms_a_mineralogy_claim():
    """The per-method ladder: on a SILICATES cell (a mineralogical claim)
    the SAME XRF detection confirms its elements but the cell's grade
    does NOT rise -- an instrument cannot confirm what it cannot see."""
    st = _store({(5, 5): _cell("silicates")})
    st.ingest_lab((_lab("XRF"),), tick=100)
    c = st.cells[(5, 5)]
    assert c.lab_seen["XRF"] == "confirmed"
    assert c.grade == "indicated"  # the claim is mineralogical: unconfirmed
    assert "XRD" not in c.lab_seen


def test_xrd_amorphous_blindness_is_censoring_not_refutation():
    """An all-amorphous sample reports NO crystalline phase: the honest
    read is CENSORED (the unreported remainder is unclaimed), never a
    zero -- and never a refutation (only the world's drill refutes)."""
    st = _store({(5, 5): _cell("silicates")})
    empty = _lab(
        "XRD",
        raw={"phases_wt_pct": {}, "censored": [],
             "crystalline_reported_total_wt_pct": 0.0},
        interp={"dominant_phase": None, "dominant_phase_name": None,
                "n_reported": 0, "summary": "none",
                "note": "crystalline phases only"},
        lod=2.0, band=20.0,
    )
    st.ingest_lab((empty,), tick=100)
    c = st.cells[(5, 5)]
    assert c.lab_seen["XRD"] == "censored"
    assert not c.refuted
    assert c.grade == "indicated"


def test_tga_water_confirms_the_regolith_claim():
    """A regolith cell's claim is its extractable water: the TGA band
    detection is contact for exactly that component."""
    st = _store({(5, 5): _cell("regolith")})
    st.ingest_lab((_lab("TGA", lod=0.1, band=15.0),), tick=100)
    c = st.cells[(5, 5)]
    assert c.lab_seen["TGA"] == "confirmed"
    assert c.lab_share["water"][0] == pytest.approx(5.0, abs=0.2)
    assert c.grade == "confirmed"
    assert "XRF" not in c.lab_seen and "XRD" not in c.lab_seen


def test_censored_claim_on_a_confident_cell_flags_recheck():
    """The contradiction rule: the claim's component came back below the
    LOD while the cell is confidently usable and the share prior sat
    well above the limit -> the recheck flag, never a silent swallow."""
    st = _store({(5, 5): _cell("metal_ore", mean=60.0)})
    st.ingest_lab((_lab("XRF", tick=100),), tick=100)  # a real Fe share ~13.6
    censored = _lab(
        "XRF", tick=110,
        raw={"oxides_wt_pct": {}, "censored": ["FeO", "Fe2O3"]},
        interp={"fe_total_wt_pct": None, "fe_total_band": "+/- 8% rel",
                "summary": "no iron above the LOD",
                "note": "XRF quantifies ELEMENTS/oxides only"},
    )
    st.ingest_lab((censored,), tick=110)
    assert st.cells[(5, 5)].recheck is True
    assert st.cells[(5, 5)].lab_seen["XRF"] == "censored"


def test_lab_results_ingest_exactly_once():
    """The lab_window guard: the log re-rides every snapshot; a result is
    counted exactly once (the mast's one-update-per-window analog)."""
    st = _store({(5, 5): _cell("metal_ore")})
    st.ingest_lab((_lab("XRF", tick=100),), tick=100)
    once = st.cells[(5, 5)].lab_share["elements"]
    st.ingest_lab((_lab("XRF", tick=100),), tick=100)
    st.ingest_lab((_lab("XRF", tick=100),), tick=101)
    assert st.cells[(5, 5)].lab_share["elements"] == once


def test_lab_result_creates_its_own_cell():
    """A sample on an unmeasured cell is still CONTACT knowledge (the
    apply_contact precedent): the cell is created, never dropped."""
    st = _store({})
    st.ingest_lab((_lab("XRF", site=(7, 9)),), tick=100)
    assert (7, 9) in st.cells
    # no spectral kind -> no claim to confirm: the method's own component
    # evidence is recorded, the cell's grade stays honest ('inferred')
    assert st.cells[(7, 9)].lab_seen["XRF"] == "confirmed"
    assert st.cells[(7, 9)].grade == "inferred"


def test_lab_fields_survive_the_save_round_trip():
    st = _store({(5, 5): _cell("metal_ore")})
    st.ingest_lab((_lab("XRF"),), tick=100)
    rt = B.BeliefStore.from_dict(st.to_dict())
    c = rt.cells[(5, 5)]
    assert c.lab_seen["XRF"] == "confirmed"
    assert c.lab_share["elements"][0] == pytest.approx(
        st.cells[(5, 5)].lab_share["elements"][0], abs=1e-3
    )
    assert c.lab_window == 100


# ---------------- checkpoint 2: the verb + method choice ----------------


def test_choose_method_follows_the_knowledge_deficit():
    """metal_ore: XRF first (the elemental claim), then XRD once the
    elements are confirmed (the carrier question). regolith: the cheap
    MOISTURE screen first, TGA once water is confirmed."""
    fresh_metal = _cell("metal_ore")
    assert SB.choose_method(fresh_metal) == "XRF"
    seen_metal = _cell("metal_ore")
    seen_metal.lab_seen["XRF"] = "confirmed"
    assert SB.choose_method(seen_metal) == "XRD"
    assert SB.choose_method(_cell("regolith")) == "MOISTURE"
    wet = _cell("regolith")
    wet.lab_seen["MOISTURE"] = "confirmed"
    assert SB.choose_method(wet) == "TGA"  # the free-vs-structural split


def test_marginal_regolith_gets_the_scoop():
    """The doubt band underfoot + the scoopable kind -> DigSample (the
    cheap contact check; the published hardness table's own loose
    class)."""
    st = _store({(5, 5): _cell("regolith")})  # p = 0.5, inside the band
    act = SB.survey_step(_snap(), st, set(), set())
    assert isinstance(act, SB.DigSample)
    assert (act.x, act.y) == (5, 5)
    assert act.target_kg == pytest.approx(0.5)


def test_marginal_consolidated_kind_gets_the_drill():
    """A consolidated kind (metal ore: hardness 6) is not scoopable --
    the contact check is the CORING run with the rover's own rig."""
    st = _store({(5, 5): _cell("metal_ore")})
    act = SB.survey_step(_snap(), st, set(), set())
    assert isinstance(act, SB.DrillCore)
    assert act.rig == "rover"
    assert act.target_depth_m == pytest.approx(2.0)


def test_energy_poverty_waits_instead_of_proposing():
    """The physical budget: below the survival/return reserve no survey
    op is proposed -- the craft waits (a proposal that strands the
    prospector is a physics bug, not a plan)."""
    unit = _unit(energy=15.01, battery=60.0)  # just above branch-1's bar
    st = _store({(5, 5): _cell("regolith")})
    act = SB.survey_step(_snap(unit=unit), st, set(), set())
    assert isinstance(act, SB.Wait)  # NOT a DigSample


def test_rack_discipline_analysis_before_any_new_take():
    """The finite rack: a stored sample with an un-run method is
    analyzed FIRST -- the analysis consumes mass and frees the rack, so
    the bot never buries itself in 'rack full' refusals."""
    state = {
        "rack": [{"sample_id": "s1", "collected_by": "rover-1", "x": 5, "y": 5,
                  "depth_m": 0.15, "mass_kg": 0.5, "tick": 90}],
        "rack_kg": 0.5, "rack_cap_kg": 15.0, "boreholes": [],
    }
    st = _store({(5, 5): _cell("metal_ore")})
    act = SB.survey_step(_snap(survey_state=state), st, set(), set())
    assert isinstance(act, SB.AnalyzeSample)
    assert act.sample_id == "s1"
    assert act.method == "XRF"  # the deficit method for a metal-ore claim
    # the run already ingested -> the rack turns over: no second XRF
    act2 = SB.survey_step(
        _snap(survey_state=state), st, {("s1", "XRF")}, set()
    )
    assert not (isinstance(act2, SB.AnalyzeSample) and act2.method == "XRF")


def test_no_take_when_the_rack_has_no_room():
    """No room for the bite -> no dig proposal (the routing declines
    politely; the rack discipline above is what frees the room)."""
    state = {
        "rack": [{"sample_id": "old", "collected_by": "rover-1", "x": 1, "y": 1,
                  "depth_m": 0.15, "mass_kg": 14.8, "tick": 50}],
        "rack_kg": 14.8, "rack_cap_kg": 15.0, "boreholes": [],
    }
    st = _store({(5, 5): _cell("regolith")})
    # the old sample is spent (every runnable method already ingested)
    act = SB.survey_step(
        _snap(survey_state=state), st,
        {("old", m) for m in ("XRF", "XRD")}, set(),
    )
    assert act is None  # no dig into a full rack, no spin on the spent one


# ---------------- checkpoint 3: the ledger-dressed mine decision ----------------


def test_confirmed_surface_cell_mines_by_the_ledger():
    """The agent's own books clear the case: confirmed knowledge, the
    rover's rig reaches the slab, the economics hold -> mine."""
    st = _store({(5, 5): _cell("metal_ore", mean=60.0, grade="confirmed")})
    ok, reason = SB.mine_or_decline(st, (5, 5), _snap())
    assert ok is True and reason is None


def test_deep_mag_body_below_rig_reach_declines():
    """A magnetometer anomaly under a contact-barren surface: the agent's
    OWN estimate puts the body's top at the GPR band's floor -- beyond
    the 2 m rover rig -> decline 'below rig reach' (the books-gate
    honesty, decided by the agent's own numbers)."""
    st = _store({(5, 5): _cell("metal_ore", mean=60.0, grade="indicated")})
    geophys = ({"instrument": "fluxgate magnetometer",
                "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
                "grade": "inferred", "note": "x"},)
    ok, reason = SB.mine_or_decline(st, (5, 5), _snap(geophys=geophys))
    assert ok is False
    assert reason == "below rig reach"


def test_poor_knowledge_grade_is_uneconomic_by_ledger():
    """An inferred-grade belief (dressing 0.30) eats more than half the
    believed resource -> decline 'uneconomic by ledger' -- the agent
    does not mine what its own knowledge cannot carry."""
    st = _store({(5, 5): _cell("metal_ore", mean=60.0, grade="inferred")})
    ok, reason = SB.mine_or_decline(st, (5, 5), _snap())
    assert ok is False
    assert reason == "uneconomic by ledger"


def test_unroutable_confirmed_mineralogy_declines_no_processing_route():
    """route_facts honesty: a CONFIRMED carrier assemblage with no
    processing consumer is unrefinable -- the drill does not chase it."""
    st = _store({(5, 5): _cell("silicates", mean=60.0)})
    # forsterite is a published GANGUE phase: no route material
    xrd = _lab(
        "XRD", lod=2.0, band=20.0,
        raw={"phases_wt_pct": {"forsterite": 50.0}, "censored": [],
             "crystalline_reported_total_wt_pct": 50.0},
        interp={"dominant_phase": "forsterite", "dominant_phase_name": "x",
                "n_reported": 1, "summary": "x", "note": "crystalline only"},
    )
    st.ingest_lab((xrd,), tick=100)
    assert st.cells[(5, 5)].lab_seen["XRD"] == "confirmed"
    ok, reason = SB.mine_or_decline(st, (5, 5), _snap(lab=(xrd,)))
    assert ok is False
    assert reason == "no processing route"


def test_deep_body_over_a_confirmed_surface_contact_still_mines():
    """The same anomaly WITH a lab-confirmed surface claim: the contact
    evidence puts ore at the surface -- the estimate stays shallow and
    the ledger clears it (the anomaly alone never buries a cell)."""
    st = _store({(5, 5): _cell("metal_ore", mean=60.0)})
    st.ingest_lab((_lab("XRF"),), tick=100)  # the claim is confirmed
    geophys = ({"instrument": "fluxgate magnetometer",
                "reading": "magnetic_anomaly", "anomaly_nt": 42.0,
                "grade": "inferred", "note": "x"},)
    ok, reason = SB.mine_or_decline(st, (5, 5), _snap(geophys=geophys))
    assert ok is True and reason is None


# ---------------- the firewall ----------------


def test_firewall_by_key_set_no_truth_symbols_in_the_survey_brain():
    """The survey brain's source never touches a truth symbol: no
    deposit grids, no typed-map accessors, no survey-context truth, no
    rng draws (the routing is deterministic)."""
    src = open("vnp_sim/units/survey_brain.py").read()
    for forbidden in (
        "deposit_fields", "deposit_abundance", "SurveyContext",
        "_typed", "set_survey_context", "ground truth", "rng",
        "full_snapshot", "subsurface_for",
    ):
        assert forbidden not in src, forbidden
    beliefs_src = open("vnp_sim/units/beliefs.py").read()
    for forbidden in ("deposit_abundance", "SurveyContext", "full_snapshot"):
        assert forbidden not in beliefs_src, forbidden


def test_the_agents_ledger_record_is_an_estimate_never_truth():
    """The estimate the ledger dresses is the AGENT'S OWN: a belief-keyed
    id, the honest 'inferred' reserve class (the agent never awards
    itself a class), and the resource equals the belief's own kg."""
    belief = _cell("metal_ore", mean=60.0, grade="confirmed")
    dep = SB.estimate_deposit((5, 5), belief)
    assert dep.did == "belief#5,5"
    assert dep.reserve_class == "inferred"
    assert dep.ore_mass_kg == pytest.approx(60.0, rel=0.01)
    assert dep.access_class == "surface"
    # the lab share flows into the ore share honestly
    belief.lab_share["elements"] = (20.0, 4.0)
    dep2 = SB.estimate_deposit((5, 5), belief)
    assert dep2.ore_share == pytest.approx(0.2)


# ---------------- the gate differential + determinism ----------------


def test_gate_off_is_the_legacy_verbatim_path(monkeypatch):
    """Gate off: the lab block is IGNORED (the map unchanged) and the
    commit-grade cell gets the legacy Mine proposal -- byte-identical."""
    monkeypatch.delenv("VON_SURVEY_BRAIN", raising=False)
    brain = ScriptedBrain(known_deposits=((5, 5),))
    brain.beliefs = _store({(5, 5): _cell("metal_ore", mean=51.0)})
    obs = _snap(
        visible=((5, 5, "metal_ore", 80.0),),
        lab=(_lab("XRF"),),
    )
    actions = brain.decide(obs)
    assert actions[0].type == "mine"
    assert brain.beliefs.cells[(5, 5)].grade == "indicated"  # no slurp


def test_gate_on_slurps_the_lab_before_routing(monkeypatch):
    """Gate on: the SAME snapshot slurps the lab result into the map
    BEFORE the routing (the grade rises) and the cleared ledger commits
    the mine -- the differential is the evidence, not a tweak."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    st = _store({(5, 5): _cell("metal_ore", mean=51.0)})
    brain = ScriptedBrain(known_deposits=((5, 5),))
    brain.beliefs = st
    obs = _snap(
        visible=((5, 5, "metal_ore", 80.0),),
        lab=(_lab("XRF"),),
    )
    actions = brain.decide(obs)
    assert actions[0].type == "mine"
    assert brain.beliefs.cells[(5, 5)].grade == "confirmed"
    assert ("s1", "XRF") in brain.lab_done


def test_gate_on_declines_the_uneconomic_cell_and_walks_on(monkeypatch):
    """Gate on: a commit-grade cell whose ledger verdict is 'uneconomic'
    is recorded with its reason and NEVER mined -- the routing moves on
    (the marginal-walk / explore ladder takes over)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    cell = _cell("metal_ore", mean=51.0, grade="inferred")
    cell.last_window = sensing.window_of(100)  # same-window: no mast promotion
    st = _store({(5, 5): cell})
    brain = ScriptedBrain(known_deposits=((5, 5),))
    brain.beliefs = st
    obs = _snap(visible=((5, 5, "metal_ore", 80.0),))
    actions = brain.decide(obs)
    assert actions[0].type != "mine"
    assert brain.declined[(5, 5)] == "uneconomic by ledger"


def test_gate_on_marginal_in_range_gets_the_prospecting_walk(monkeypatch):
    """Gate on: the in-range doubt-band cell gets the CONTACT check --
    the brain walks to it (the survey cycle samples it on arrival);
    gate off: the same snapshot waits out the mast window (legacy)."""
    marginal = _cell("regolith", mean=50.0)  # p = 0.5, the doubt band
    marginal.last_window = sensing.window_of(100)  # same-window: no re-read
    obs = _snap(visible=((13, 5, "regolith", 55.0),))
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    brain = ScriptedBrain(known_deposits=((13, 5),))
    brain.beliefs = _store({(13, 5): marginal})
    actions = brain.decide(obs)
    assert actions[0].type == "move_to"
    assert (actions[0].x, actions[0].y) == (13, 5)
    # gate off: the same map waits the window out
    monkeypatch.setenv("VON_SURVEY_BRAIN", "0")
    brain2 = ScriptedBrain(known_deposits=((13, 5),))
    brain2.beliefs = _store({(13, 5): marginal})
    actions2 = brain2.decide(obs)
    assert actions2[0].type == "wait"


def test_gate_on_survey_cycle_on_the_marginal_ground(monkeypatch):
    """Gate on: standing ON the doubt-band regolith -> the dig proposal
    (3.S); gate off: the same ground waits the window (legacy)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    brain = ScriptedBrain()
    brain.beliefs = _store({(5, 5): _cell("regolith")})
    actions = brain.decide(_snap())
    assert actions[0].type == "dig_sample"
    monkeypatch.setenv("VON_SURVEY_BRAIN", "0")
    brain2 = ScriptedBrain()
    brain2.beliefs = _store({(5, 5): _cell("regolith")})
    actions2 = brain2.decide(_snap())
    assert actions2[0].type in ("wait", "move_to", "no_op")
    assert actions2[0].type != "dig_sample"


def test_routing_is_deterministic(monkeypatch):
    """The same snapshot + the same fresh brain -> the identical proposal
    (no rng anywhere in the survey path; ties break by sort)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    outs = []
    for _ in range(3):
        brain = ScriptedBrain(known_deposits=((5, 5),))
        brain.beliefs = _store({(5, 5): _cell("regolith")})
        outs.append(tuple(a.model_dump() for a in brain.decide(_snap())))
    assert outs[0] == outs[1] == outs[2]


def test_brain_save_round_trip_carries_the_new_books(monkeypatch):
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    brain = ScriptedBrain()
    brain.declined[(7, 7)] = "below rig reach"
    brain.lab_done.add(("s1", "XRF"))
    rt = ScriptedBrain.from_dict(brain.to_dict())
    assert rt.declined == {(7, 7): "below rig reach"}
    assert rt.lab_done == {("s1", "XRF")}
    # an OLD save (no GEO-11 keys) resumes empty, no invented state
    old = brain.to_dict()
    old.pop("declined")
    old.pop("lab_done")
    rt2 = ScriptedBrain.from_dict(old)
    assert rt2.declined == {} and rt2.lab_done == set()
