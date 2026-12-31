"""GEO-13 slice 3 (TZ-PLANETARY-GEOLOGY PART XX): the AUTONOMOUS-KNOWLEDGE
qualification battery -- docs/TZ-PLANETARY-GEOLOGY.md section 63.5 (the
autonomous-knowledge clauses), 64.4 (the exploration limits) and 64.5
(autonomy), audited END-TO-END over the whole knowledge chain: world truth
-> instrument measurement -> belief update -> decision -> inheritance.

NOT a re-pin of the unit batteries (test_sensing/test_beliefs/
test_geo11_routing/test_geo11_inherit own those): every pin here drives the
INTEGRATED runtime -- the GEO-7 scenario worlds built through the sim's OWN
construction seam (SimState.get_surface over the explicit-universe pair:
the causal stack, the typed map, the subsurface survey context, all welded
exactly as the runtime welds them), a REAL rover unit whose REAL
ScriptedBrain ingests the world's own snapshots, the survey verbs executed
through the world's own verb path (state.DigSample/DrillCore/AnalyzeSample,
the Mine verdict, the MoveTo trip), the belief machine's refresh, and the
six-way geo inheritance through the real pack + inherit_vkl channel.

The pinned clauses (63.5, one integrated pin or more each):

1.  the AI never receives the hidden geological map -- the payload the bot
    sees is audited BY KEY SET and BY VALUE against the world's own truth
    (no truth field name, no dtype string, no truth float ever rides the
    observation blocks or the survey events of a live campaign);
2.  research results are available only after the corresponding operations
    -- the before/after chain at one site (no map entry, no lab knowledge,
    no rack before the verbs; the measurement + the lab ladder only after);
3.  instruments never reveal impossible properties -- the GEO-10 knowledge
    ladder re-derived from the delivered payloads: the orbital pass's own
    resolution limits (footprint + count noise + the LOD 45 censoring, read
    off the seeded catalogue), XRF elements-without-mineralogy, XRD's
    amorphous blindness + the modal-LOD censor, TGA's water bands only, and
    the magnetometer/GPR indirect 'inferred' anomalies without composition;
4.  reserve estimates differ from the true reserves -- the survey+lab+
    estimate chain at a known-rich site: the agent's own record (its did,
    its class, its honest 50% band) is NOT the world's truth value;
5.  uncertainty affects decisions -- the mine-or-decline path through the
    real brain.decide on a live snapshot: the doubt band re-measures (the
    contact check, never a commit), sub-noise ground is never mined, the
    commit fires at P >= P_COMMIT and the ledger declines are recorded;
6.  wrong hypotheses have real consequences -- a wrong 1-cell hypothesis
    the sensor's halo honestly created: the real trip is paid, the world's
    'cell_depleted' verdict refutes it, and the refuted record STAYS in the
    book with its booked price;
7.  repeat research changes the estimate -- two real integration windows
    through the real ingest: the posterior narrows, the mean moves (never
    identical), and the Normal-Normal conjugate holds to the last bit;
8.  descendants never inherit knowledge of unknown deposits -- the six-way
    inheritance over a parent whose record was packed from the rover's own
    measured map: the child carries ONLY the measured sites, unknown cells
    stay unknown, and a planet-keyed entry never applies to another planet;
9.  inheritance preserves provenance and confidence -- the child's rows
    carry 'inherited:<parent>' and the degraded confidence, and a parent's
    contact-'confirmed' cell degrades to 'indicated' (second-hand evidence
    is at most indicated).

Construction notes (the fixtures): TWO scenario worlds at the pinned
episode seed 65 (the GEO-7 protocol -- no multi-seed scans here): the
iron-rich world carries the survey/lab/decision/inheritance chain, the
icy-water world carries the geophysical instruments (its volcanic-plains
columns put a dielectric boundary inside the GPR penetration and its
magnetic impact/magmatic bodies read through the fluxgate). Module scope
(the build is the cost); each test drives its OWN unit + brain and its own
tick window off the shared surface -- the pins are therefore window-local
and re-derived from the live state, the corpus convention (N69-A). The
survey brain gate is monkeypatched IN-TEST only (VON_SURVEY_BRAIN=1, the
geo11 pattern); the default corpus is untouched.
"""

from __future__ import annotations

import json

import pytest

from vnp_sim.units import beliefs as B
from vnp_sim.units import survey_brain as SB
from vnp_sim.units.actions import AnalyzeSample, DigSample, MoveTo, Wait
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.universe.catalog import Star
from vnp_sim.universe.geo_scenarios import scenario_planet
from vnp_sim.universe.sim import Ship, SimState, rover_unit_id
from vnp_sim.world import sampling as sp
from vnp_sim.world import sensing
from vnp_sim.world.deposits import RESOURCE_KINDS
from vnp_sim.world.mineralogy import AMORPHOUS, MINERALS

# The scenario universe seam (geo_scenarios.scenario_universe's own shape):
# the real Sol anchor + ONE pinned body, so the decision space is the world.
_SOLE_STAR = Star("sol", "Sol", "G", 1.00, 1.00, 0.0, None, None)


def _scenario_sim(name: str):
    """One scenario world through the sim's OWN construction seam.

    Identical to geo_scenarios.run_experiment's construction (the explicit
    universe pair; get_surface welds the causal stack, the typed map, the
    crust water and the subsurface survey context exactly as the runtime
    does -- no test-side attach, the sim's own weld is the pin). The
    deterministic construction yields the IDENTICAL truth map on every
    call (the pinned seed 65); the tests that consume ground the earlier
    battery tests deplete (the commit test's real Mine at R) or that run
    parent chains of their own (the pack tests) build a FRESH world per
    test -- the depletion/order independence is the battery's own, never
    the world's.
    """
    planet = scenario_planet(name)
    sim = SimState(
        seed=65,
        universe=({_SOLE_STAR.id: _SOLE_STAR}, {_SOLE_STAR.id: (planet,)}),
    )
    surface = sim.get_surface(planet.id)
    return sim, surface, planet


@pytest.fixture(scope="module")
def iron():
    """The iron-rich world: the survey/lab/decision/inheritance chain."""
    return _scenario_sim("iron-rich")


@pytest.fixture(scope="module")
def icy():
    """The icy-water world: the indirect-instrument (mag/GPR) pins."""
    return _scenario_sim("icy-water")


# The pinned sites of the iron-rich world at seed 65 (verified truth facts
# of the world's own grid -- the pins re-read them from the surface, the
# values here are the docstring's map, not the test's data).
R = (114, 65)          # truth 254.73 kg: the rich regolith under the chain
NEVER_MEASURED = (0, 0)  # truth ~291.8 kg at the far side: never surveyed
# The wrong-hypothesis target: truth 0.0, passable, halo-illuminated (the
# sensor's honest false positive the prospector can actually walk to).
F = (92, 85)


class _IdleBrain:
    """Passive stand-in while the test drives the world's verbs itself."""

    def decide(self, snap):
        return [Wait(ticks=5)]


def _drive(surface, unit, action, cap: int = 1200):
    """Run ONE runtime verb to completion through world.advance."""
    unit.queue = [action]
    out: list[dict] = []
    for _ in range(cap):
        out.extend(surface.advance(surface.tick + 1))
        if unit.current is None and not unit.queue and unit.state_label == "idle":
            break
    return out


def _poll(surface, unit, brain):
    """One REAL decide() over the world's own snapshot (the ingest path).

    The returned proposals are NOT executed here (the test drives the
    verdicts it wants through the world itself); the armed mine receipt is
    cleared so a later poll never confuses a proposal this test did not
    execute with the world's silence (the receipt is the brain's own
    bookkeeping -- agent-side state, honestly controlled by the harness).
    """
    snap = surface.snapshot_for(unit)
    acts = brain.decide(snap)
    brain.mine_probe = None
    return snap, acts


def _mounted(surface, unit):
    """A unit with the world's own brain held aside for _poll drives."""
    real = unit.brain
    unit.brain = _IdleBrain()  # the world polls the passive brain only
    return real


def _floats(node) -> set:
    """Every float (recursively) a JSON payload carries."""
    out: set = set()
    if isinstance(node, bool):
        return out
    if isinstance(node, (int, float)):
        out.add(float(node))
    elif isinstance(node, dict):
        for v in node.values():
            out |= _floats(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            out |= _floats(v)
    return out


def _survey_campaign(surface, unit):
    """The live knowledge chain at R: mast poll -> dig -> TGA/XRF/XRD.

    Returns (snapshots, events) -- everything the bot saw while the world
    executed the verbs (the audit's INPUT side is the OUTPUT side by
    construction: only the published blocks and events are collected).
    """
    snaps: list[dict] = []
    events: list[dict] = []
    snap = surface.snapshot_for(unit)
    snaps.append(snap.model_dump())
    events.extend(_drive(surface, unit, DigSample(x=R[0], y=R[1], target_kg=0.5)))
    rack = surface.snapshot_for(unit).survey_state
    assert rack is not None and rack["rack"]
    sample_id = rack["rack"][0]["sample_id"]  # the world's own label
    for method in ("TGA", "XRF", "XRD"):
        events.extend(_drive(surface, unit, AnalyzeSample(
            sample_id=sample_id, method=method,
        )))
        snaps.append(surface.snapshot_for(unit).model_dump())
    return snaps, events


# ---------------------------------------------------------------------------
# 63.5 clause 1: the AI never receives the hidden geological map
# ---------------------------------------------------------------------------


def test_the_bot_sees_measurements_never_the_hidden_map(iron, monkeypatch) -> None:
    """THE FIREWALL PIN, OUTPUT-SIDE: over a LIVE campaign (mast windows,
    a scoop, three laboratory runs) every payload the bot sees -- the
    observation snapshots and the survey events -- carries MEASUREMENTS
    with the noise/censoring conventions, never the world's own deposit
    facts/grades/shares: no truth-side field name, no typed dtype string,
    no truth float, and the reported readings are NOT the verbatim truth
    (TZ 63.5-1; 64.4 'the AI does not see ground truth'; 65-7)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = iron
    truth = surface.deposit_abundance
    typed = surface._typed_index
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    _mounted(surface, unit)
    snaps, events = _survey_campaign(surface, unit)
    assert snaps and events, "the campaign must have run"

    payload = json.dumps({"snaps": snaps, "events": events}, sort_keys=True)
    # (a) BY KEY SET: the truth-side record fields never appear (the
    # SampleMaterial/DepositModel spellings -- the survey_verbs precedent,
    # now audited over a live scenario campaign with real lab results).
    for forbidden in (
        '"material"', '"mineralogy"', '"free_water_wt"', '"structural_water_wt"',
        '"grain_density_kg_m3"', '"ore_share"', '"grade_wt"', '"grade_oxide_wt"',
        '"contained_mass_kg"', '"recoverable_mass_kg"', '"rock_mass_kg"',
        '"depth_top_m"', '"thickness_m"', '"origin_process"', '"host_rock"',
        '"carriers"', '"dtype"', '"reserve_class"', '"province_kind"',
    ):
        assert forbidden not in payload, forbidden
    # (b) BY VOCABULARY: the world's own deposit-type strings (the typed
    # truth's classes) never appear -- the reported kinds are the SPECTRAL
    # vocabulary, never the geological taxonomy.
    dtypes = {d.dtype for d in typed.values()}
    assert dtypes and dtypes.isdisjoint({"regolith"})
    for dtype in dtypes:
        assert f'"{dtype}"' not in payload, dtype
    kinds = {k for snap in snaps for _x, _y, k, _ab in snap["visible_deposits"]}
    assert kinds and kinds <= set(RESOURCE_KINDS)
    # (c) BY VALUE: the world's own truth floats never ride verbatim --
    # not the site's own abundance, not a typed deposit's grade/share.
    seen_floats = _floats({"snaps": snaps, "events": events})
    assert float(truth[R]) not in seen_floats
    for d in list(typed.values())[:3]:
        assert float(d.grade_wt) not in seen_floats
        assert float(d.ore_share) not in seen_floats
        assert float(d.contained_mass_kg) not in seen_floats
    # (d) the reported reading is a MEASUREMENT, not the truth scan: the
    # multiset of readings differs from the multiset of the same cells'
    # own truth values (the noise + the footprint blur are real), and the
    # count of exactly-equal pairs is strictly below the reported count.
    snap0 = snaps[0]
    readings = sorted(round(float(ab), 1) for _x, _y, _k, ab in snap0["visible_deposits"])
    truths = sorted(
        round(float(truth[x % surface.width, y]), 1)
        for x, y, _k, _ab in snap0["visible_deposits"]
    )
    assert readings != truths
    same = sum(
        1
        for x, y, _k, ab in snap0["visible_deposits"]
        if round(float(ab), 1) == round(float(truth[x % surface.width, y]), 1)
    )
    assert same < len(snap0["visible_deposits"])
    # (e) the provenance discipline (64.4: every fact carries provenance):
    # the lab blocks ride the frozen record shape with the site label
    # (the log re-rides every snapshot; the campaign published 3).
    labs = {m["measurement_id"]: m for snap in snaps for m in snap["lab_results"]}
    assert len(labs) == 3
    for m in labs.values():
        assert set(m) == {
            "measurement_id", "sample_id", "instrument", "method", "tick",
            "raw", "interpretation", "detection_limit", "error_band_pct",
            "provenance",
        }
        assert any(str(p).startswith("site=") for p in m["provenance"])


# ---------------------------------------------------------------------------
# 63.5 clause 2: research results available only after the operations
# ---------------------------------------------------------------------------


def test_lab_knowledge_exists_only_after_the_operations(iron, monkeypatch) -> None:
    """THE BEFORE/AFTER PIN: a cell's knowledge enters the belief map only
    through the operations that measured it. Before any poll the site is
    absent (the orbital catalogue never saw it -- the LOD 45 censoring);
    a mast poll creates the belief but NO laboratory knowledge; the dig
    racks a sample (operational state, still no measurement); only the
    AnalyzeSample verb publishes the lab block and the map's per-method
    ladder fires (TZ 63.5-2)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = iron
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    brain = _mounted(surface, unit)

    # state 0: no pre-knowledge -- no map entry, no lab block, no rack.
    snap = surface.snapshot_for(unit)
    assert R not in brain.beliefs.cells
    assert snap.lab_results == ()
    assert snap.survey_state is None

    # state 1: the mast poll measures the cell -- the belief exists, but
    # the laboratory fields are still empty (no lab verb has run).
    _poll(surface, unit, brain)
    cell = brain.beliefs.cells[R]
    assert cell.n_meas == 1
    assert cell.lab_window == -1 and cell.lab_seen == {} and cell.lab_share == {}

    # state 2: the dig racks the sample -- operational state only; the
    # lab_results block is STILL empty (a take is not a measurement).
    events = _drive(surface, unit, DigSample(x=R[0], y=R[1], target_kg=0.5))
    assert any(e.get("event") == "SAMPLE_COLLECTED" for e in events)
    snap = surface.snapshot_for(unit)
    assert snap.survey_state is not None and len(snap.survey_state["rack"]) == 1
    sample_id = snap.survey_state["rack"][0]["sample_id"]
    assert snap.lab_results == ()

    # state 3: the analyses run -- the measurement exists ONLY now, and
    # the map's lab ladder fires on the site cell (the exactly-once tick).
    _drive(surface, unit, AnalyzeSample(sample_id=sample_id, method="TGA"))
    _drive(surface, unit, AnalyzeSample(sample_id=sample_id, method="XRF"))
    snap = surface.snapshot_for(unit)
    labs = {m["method"]: m for m in snap.lab_results}
    assert set(labs) == {"TGA", "XRF"}
    _poll(surface, unit, brain)  # the real brain slurps the lab block
    cell = brain.beliefs.cells[R]
    assert cell.lab_seen == {"TGA": "censored", "XRF": "confirmed"}
    assert cell.lab_window == int(labs["XRF"]["tick"])
    # the share posterior is the lab step's own conjugate (the wide
    # prior barely pulls it off the published reading -- re-derived):
    fe = float(labs["XRF"]["interpretation"]["fe_total_wt_pct"])
    band = float(labs["XRF"]["error_band_pct"]) / 100.0
    v = max((fe * band) ** 2,
            (0.5 * float(labs["XRF"]["detection_limit"])) ** 2, 1e-6)
    expected = (fe / v) / (1.0 / B.SHARE_PRIOR_VAR + 1.0 / v)
    assert cell.lab_share["elements"][0] == pytest.approx(expected, abs=1e-9)


# ---------------------------------------------------------------------------
# 63.5 clause 3: instruments never reveal impossible properties
# ---------------------------------------------------------------------------


def test_the_orbital_pass_respects_its_resolution_limits(iron) -> None:
    """The coarse instrument's own information content, read off the
    catalogue the lander carries down (the ONLY orbital knowledge the
    agent starts with): every seeded belief is a MEASURED above-LOD value
    (the LOD 45 censoring -- censored cells are never seeded), the seeded
    means are NOT the footprint-blurred truth (the counting noise), and a
    rich truth cell the 7x7 box smeared below the limit stays UNKNOWN --
    R itself (truth 254.73) never entered the catalogue (TZ 63.5-3;
    64.4 'orbital measurements have limitations')."""
    _sim, surface, _planet = iron
    truth = surface.deposit_abundance
    unit = surface.spawn_unit()
    brain = unit.brain  # the orbital catalogue rides the spawned brain
    cells = brain.beliefs.cells
    assert len(cells) == B.ORBITAL_CATALOGUE
    # the delivered payload is the measured pass itself (recomputed by the
    # machinery -- deterministic, tick-free): every seeded value IS the
    # measured pass's own number at that cell, never the truth's.
    measured = sensing.orbital_survey_map(truth, surface._rngs.episode_seed)
    seeded = list(cells.items())
    assert seeded and all(b.mean > 0.0 for _c, b in seeded)
    for cell, b in seeded[:40]:
        assert b.mean == pytest.approx(
            float(measured[cell[0] % surface.width, cell[1]])
        )
        assert b.grade == sensing.KNOWLEDGE_INDICATED  # never confirmed
    # the count noise: the seeded means differ from the noise-free
    # footprint average (an instrument without noise would be an oracle).
    blurred = sensing.orbital_footprint_mean(truth)
    noisy = sum(
        1
        for cell, b in seeded
        if abs(b.mean - float(blurred[cell[0] % surface.width, cell[1]])) > 1e-9
    )
    assert noisy >= 200  # the noise is real on the delivered values
    # the resolution limit: a truth-usable cell the box smeared below the
    # LOD stays unknown -- R itself was never seeded, and the count of
    # truth-usable cells the pass never saw is the honest blind spot.
    assert float(truth[R]) >= MIN_USABLE_ABUNDANCE
    assert R not in cells
    usable = {
        (x, y)
        for x in range(surface.width)
        for y in range(surface.height)
        if float(truth[x, y]) >= MIN_USABLE_ABUNDANCE
    }
    unseen = len(usable - set(cells))
    assert unseen == 12_913  # re-derived: the pass sees 251 usable cells,
    # the box smears the other 12_913 below its limit (deterministic in
    # (truth, seed) -- the honest blind spot of the coarse instrument)


def test_xrf_reports_elements_and_never_mineralogy(iron) -> None:
    """XRF's delivered payload on a real sample: ELEMENTAL OXIDES only --
    the raw numbers are oxide names with a detection limit and an error
    band; no catalog phase id (the truth's mineralogy) ever appears, and
    the interpretation quantifies total Fe only (the GEO-10 ladder:
    XRF makes NO mineralogical claim)."""
    _sim, surface, _planet = iron
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    _mounted(surface, unit)
    _survey_campaign(surface, unit)
    snap = surface.snapshot_for(unit)
    snap.survey_state["rack"][0]["sample_id"]
    xrf = next(m for m in snap.lab_results if m["method"] == "XRF")
    # the raw block is the instrument's own numbers: oxides + the censored
    assert set(xrf["raw"]) == {"oxides_wt_pct", "censored"}
    oxides = set(xrf["raw"]["oxides_wt_pct"])
    assert oxides <= {
        "SiO2", "Al2O3", "FeO", "Fe2O3", "MgO", "CaO", "Na2O", "K2O",
        "TiO2", "Cr2O3", "Ni", "Cu", "Fe", "S", "P2O5", "H2O",
    }
    # NO mineralogical claim: the truth's phase ids (crystalline AND
    # amorphous) never appear anywhere in the delivered payload.
    payload = json.dumps(xrf, sort_keys=True)
    for phase in sorted(MINERALS):
        assert f'"{phase}"' not in payload, phase
    # the interpretation quantifies the elemental head only.
    interp = xrf["interpretation"]
    assert set(interp) == {
        "fe_total_wt_pct", "fe_total_band", "summary", "note",
    }
    assert interp["fe_total_wt_pct"] > 0.0
    assert "mineral" in interp["note"].lower()  # the honest disclaimer


def test_xrd_is_blind_to_amorphous_and_censors_below_the_lod(iron) -> None:
    """XRD's delivered payload on the SAME sample: the CRYSTALLINE phase
    list with modal estimates -- blind to the amorphous phases the sample
    truthfully carries (the unreported remainder is unclaimed, never
    invented), the sub-LOD phases censor honestly, and NO element/oxide
    quantification is ever made (the GEO-10 ladder's second rung)."""
    _sim, surface, _planet = iron
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    _mounted(surface, unit)
    _survey_campaign(surface, unit)
    snap = surface.snapshot_for(unit)
    sample_id = snap.survey_state["rack"][0]["sample_id"]
    xrd = next(m for m in snap.lab_results if m["method"] == "XRD")
    assert set(xrd["raw"]) == {
        "phases_wt_pct", "censored", "crystalline_reported_total_wt_pct",
    }
    reported = set(xrd["raw"]["phases_wt_pct"])
    # the truth-side material of the racked sample (the library's own
    # record -- what the ground ACTUALLY carries at this site).
    rack = surface._rack_find(unit, sample_id)
    assert rack is not None
    record = sp.sample_record_from_map(rack["record"])
    truth_min = dict(record.material.mineralogy)
    amorphous = {p for p in truth_min if p in AMORPHOUS}
    crystalline = {p for p in truth_min if p not in AMORPHOUS}
    assert amorphous and crystalline  # the sample carries BOTH sides
    # (a) the blindness: no amorphous id is ever reported (invisible to
    # diffraction), and every reported phase is a REAL crystalline phase
    # of this sample (never an invented mineral).
    assert reported and reported <= crystalline
    assert reported & amorphous == set()
    # (b) the honest blindness arithmetic: the reported crystalline total
    # leaves the amorphous remainder UNCLAIMED (strictly below the whole
    # sample), and the censored list holds phases the modal LOD hid.
    total = float(xrd["raw"]["crystalline_reported_total_wt_pct"])
    assert 0.0 < total < 100.0
    censored = set(xrd["raw"]["censored"])
    assert censored <= crystalline
    assert censored & reported == set()
    # (c) NO element quantification: no oxide name anywhere in the block.
    payload = json.dumps(xrd, sort_keys=True)
    for oxide in ("SiO2", "Al2O3", "FeO", "Fe2O3", "MgO", "CaO", "TiO2"):
        assert oxide not in payload, oxide
    assert "amorphous" in xrd["interpretation"]["note"].lower()


def test_tga_reports_the_water_bands_only(iron) -> None:
    """TGA's delivered payload on the dry regolith sample: the
    temperature-named water release bands ONLY -- every band honestly
    censored (the sample carries no free water), the residue closes the
    mass, and NO element, oxide or phase name is ever made (the GEO-10
    ladder's third rung; the bands are the honest 'all < LOD' reading of
    arid ground, never a zero invented as truth)."""
    _sim, surface, _planet = iron
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    _mounted(surface, unit)
    _survey_campaign(surface, unit)
    snap = surface.snapshot_for(unit)
    sample_id = snap.survey_state["rack"][0]["sample_id"]
    tga = next(m for m in snap.lab_results if m["method"] == "TGA")
    assert set(tga["raw"]) == {"bands_wt_pct", "censored", "residue_wt_pct"}
    # the band vocabulary is TEMPERATURE, never composition.
    assert set(tga["raw"]["censored"]) == {
        "free_lt150C", "structural_100_250C",
        "structural_500_700C", "structural_gt700C",
    }
    assert tga["raw"]["bands_wt_pct"] == {}  # every band below the LOD
    assert tga["raw"]["residue_wt_pct"] == pytest.approx(100.0)
    interp = tga["interpretation"]
    assert set(interp) == {
        "free_water_wt_pct", "structural_water_wt_pct", "summary", "note",
    }
    assert interp["free_water_wt_pct"] == 0.0
    assert interp["structural_water_wt_pct"] == 0.0
    # NO element or phase claim anywhere in the payload.
    payload = json.dumps(tga, sort_keys=True)
    for token in ("SiO2", "FeO", "anorthite", "enstatite", "diopside",
                  "ilmenite", "water_ice", "opal", "gypsum"):
        assert token not in payload, token
    # the truth-side closure: the sample's own free-water equivalent is
    # (near) zero -- the censoring is the honest reading, not a dodge.
    rack = surface._rack_find(unit, sample_id)
    record = sp.sample_record_from_map(rack["record"])
    assert record.material.free_water_wt < 0.01


def test_geophysics_publishes_inferred_anomalies_without_composition(icy) -> None:
    """The indirect instruments (TZ 60.3/64.4: geophysical methods give
    INDIRECT information): the fluxgate magnetometer publishes a
    total-field ANOMALY (a susceptibility contrast, signed by the body's
    own remanence) and the GPR publishes dielectric REFLECTORS within its
    penetration -- both at the 'inferred' grade (an anomaly is weaker than
    a remote detection), both explicitly composition-free, and neither is
    ever a proven deposit (TZ 65-8)."""
    _sim, surface, _planet = icy
    unit = surface.spawn_unit()
    typed = surface._typed_index
    # (a) the magnetometer: stand on a cell whose typed truth carries a
    # magnetic body (an impact/magmatic body with magnetite carriers).
    mag_cells = sorted(
        (x, y)
        for (x, y), did in surface._typed_cells.items()
        if any(p in sensing.MAGNETIC_CARRIERS for p, _ in typed[did].carriers)
    )
    assert mag_cells
    unit.x, unit.y = mag_cells[0]
    snap = surface.snapshot_for(unit)
    mag = [f for f in snap.geophysics if f["reading"] == "magnetic_anomaly"]
    assert mag
    fact = mag[0]
    assert set(fact) == {"instrument", "reading", "anomaly_nt", "grade", "note"}
    assert fact["grade"] == sensing.KNOWLEDGE_INFERRED  # an anomaly, not ore
    assert fact["anomaly_nt"] != 0.0  # a contrast, never a fake zero
    assert "NO composition claim" in fact["note"]
    payload = json.dumps(fact, sort_keys=True)
    for phase in sorted(MINERALS):
        assert f'"{phase}"' not in payload, phase
    # (b) the GPR: a volcanic-plains column whose regolith/ice boundary
    # sits inside the penetration -- reflectors are DEPTHS, the honest
    # contrast record, capped by the instrument's own reach.
    gpr_cell = None
    for y in range(surface.height):
        for x in range(surface.width):
            col = surface._survey_column_at(x, y)
            if col is None or not col.layers:
                continue
            if col.layers[0].bottom_m <= sensing.GPR_PENETRATION_M:
                gpr_cell = (x, y)
                break
        if gpr_cell:
            break
    assert gpr_cell is not None, "the icy world must expose a shallow boundary"
    unit.x, unit.y = gpr_cell
    snap = surface.snapshot_for(unit)
    gpr = [f for f in snap.geophysics if f["reading"] == "dielectric_reflectors"]
    assert gpr
    fact = gpr[0]
    assert set(fact) <= {
        "instrument", "reading", "reflectors_m", "grade", "note", "ice_table_m",
    }
    assert fact["grade"] == sensing.KNOWLEDGE_INFERRED
    assert all(0.0 < d <= sensing.GPR_PENETRATION_M for d in fact["reflectors_m"])
    assert "NO mineralogy claim" in fact["note"]
    # the anomaly never claims a deposit: no belief was invented -- the
    # anomaly alone never creates ore (the map is untouched by the fact).
    assert (unit.x, unit.y) not in unit.brain.beliefs.cells


# ---------------------------------------------------------------------------
# 63.5 clause 4: reserve estimates differ from the true reserves
# ---------------------------------------------------------------------------


def test_the_reserve_estimate_differs_from_the_truth(iron, monkeypatch) -> None:
    """The survey+lab+estimate chain at a KNOWN-rich site: the agent's
    estimate is ITS OWN record -- the belief-keyed did, the 'believed-cell'
    type (the causal type is unknown to the agent), the honest 'inferred'
    class (the agent never awards itself a class), the 50% uncertainty band
    -- and its resource numbers are the POSTERIOR's, NOT the world's own
    truth value (TZ 63.5-4: an estimate is an estimate)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = iron
    truth = surface.deposit_abundance
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    brain = _mounted(surface, unit)
    # the chain: the mast measures, the belief holds the posterior.
    _poll(surface, unit, brain)
    cell = brain.beliefs.cells[R]
    est = SB.estimate_deposit(R, cell)
    # the record's identity is the agent's own -- never the world's.
    assert est.did == f"belief#{R[0]},{R[1]}"
    assert est.dtype == "believed-cell"
    assert est.reserve_class == "inferred"
    assert est.uncertainty_pct == 50.0  # the honest band, codebase-pinned
    assert est.origin_process == "unknown" and est.host_rock == "unknown"
    assert est.carriers == ()  # no carrier claim without confirmed XRD
    # the estimate is NOT a copy of the truth: the resource is the
    # posterior's own kg, which differs from the cell's truth abundance.
    assert est.contained_mass_kg == pytest.approx(cell.mean)
    assert float(truth[R]) >= MIN_USABLE_ABUNDANCE  # the world's truth
    assert est.contained_mass_kg != pytest.approx(float(truth[R]))
    assert abs(est.contained_mass_kg - float(truth[R])) <= 3.0 * (
        sensing.MAST_SIGMA_REL * float(truth[R]) + 3.0 * sensing.MAST_SIGMA_ABS
    )  # ...inside the instrument's own honest noise band, never a copy
    # the share honestly rides the published floor until a lab confirms
    # the claim component (the regolith claim is water; TGA censored).
    assert est.ore_share == pytest.approx(SB.ORE_SHARE_FLOOR)
    # the ledger the mine decision reads is the AGENT'S books: the dressed
    # extractable kg is the grade's own share of the believed resource.
    ledger = SB.reserve_ledger(est, cell.grade, SB._agent_caps(), SB._agent_econ())
    assert ledger.economically_extractable_kg == pytest.approx(
        ledger.mineral_resource_kg * 0.60  # 'indicated': the dressing factor
    )
    assert ledger.economically_extractable_kg != pytest.approx(float(truth[R]))


# ---------------------------------------------------------------------------
# 63.5 clause 5: uncertainty affects decisions
# ---------------------------------------------------------------------------


def test_the_doubt_band_re_measures_instead_of_committing(iron, monkeypatch) -> None:
    """The decision path through the REAL brain.decide on a live
    snapshot: a cell whose posterior sits INSIDE the doubt band
    [P_DOUBT_FLOOR, P_COMMIT) is never committed -- the brain proposes
    the CONTACT check (the scoop underfoot, the survey cycle's own
    re-measure), not a Mine; and sub-noise ground (a belief below the
    floor over a censored reading) is never mined at all (the brain
    does not drill noise) (TZ 63.5-5; 64.5 'the AI can decline')."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = iron
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    brain = _mounted(surface, unit)
    snap = surface.snapshot_for(unit)
    w = sensing.window_of(snap.tick)
    # the reading at R this window is usable (the rich site underfoot).
    reading = next(ab for x, y, _k, ab in snap.visible_deposits if (x, y) == R)
    assert reading >= MIN_USABLE_ABUNDANCE

    # (a) the doubt band: p == 0.5 exactly (mean at the economic line).
    doubt = B.CellBelief(mean=50.0, var=4.0, n_meas=1, kind="regolith",
                         grade="indicated")
    doubt.last_window = w  # coherent: this window's update already in
    brain.beliefs.cells[R] = doubt
    _, acts = _poll(surface, unit, brain)
    assert B.p_usable(doubt) == pytest.approx(0.5)
    assert SB.P_DOUBT_FLOOR <= B.p_usable(doubt) < B.P_COMMIT
    types = [a.type for a in acts]
    assert "mine" not in types  # never commits inside the doubt band
    assert "dig_sample" in types  # the contact check: re-measure, in place
    dig = next(a for a in acts if a.type == "dig_sample")
    assert (dig.x, dig.y) == R  # the doubt is arbitrated at its own cell

    # (b) sub-noise ground: a below-floor belief over a CENSORED reading
    # (the barren landing site -- the mast reports nothing there) never
    # becomes a Mine target, whatever the map claims.
    noise = B.CellBelief(mean=10.0, var=4.0, n_meas=1, kind="regolith",
                        grade="inferred")
    noise.last_window = w
    L = tuple(surface.landing_site)
    assert float(surface.deposit_abundance[L]) < MIN_USABLE_ABUNDANCE
    unit.x, unit.y = L
    snap = surface.snapshot_for(unit)
    assert not any((x, y) == L for x, y, _k, _ab in snap.visible_deposits)
    brain2 = ScriptedBrain()
    brain2.beliefs.cells[L] = noise
    _poll(surface, unit, brain2)
    assert L not in brain2.beliefs.cells  # the distillation drops noise
    assert B.p_usable(noise) < SB.P_DOUBT_FLOOR


def test_commit_and_decline_run_through_the_agents_own_ledger(
    iron, monkeypatch
) -> None:
    """The commit bar and the ledger decline through the real brain on
    the live world: P(usable) >= P_COMMIT with contact-confirmed knowledge
    proposes the Mine (the commitment), an inferred-grade belief is
    declined BY THE AGENT'S OWN BOOKS ('uneconomic by ledger', recorded,
    never mined -- the agent can refuse to develop), and the declined
    record stays in the brain's economic memory (TZ 63.5-5; 64.5)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = iron
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    brain = _mounted(surface, unit)
    snap = surface.snapshot_for(unit)
    w = sensing.window_of(snap.tick)

    # (a) the commit: an indicated-grade belief at p == 1 mines.
    commit = B.CellBelief(mean=80.0, var=9.0, n_meas=2, kind="regolith",
                          grade="indicated")
    commit.last_window = w
    brain.beliefs.cells[R] = commit
    _, acts = _poll(surface, unit, brain)
    assert B.p_usable(commit) >= B.P_COMMIT
    mines = [a for a in acts if a.type == "mine"]
    assert mines and (mines[0].x, mines[0].y) == R

    # (b) the ledger decline: the SAME believed resource at an INFERRED
    # knowledge grade eats more than the policy floor of it -- declined
    # with the recorded reason, never a Mine proposal.
    poor = B.CellBelief(mean=80.0, var=9.0, n_meas=2, kind="regolith",
                       grade="inferred")
    poor.last_window = w
    brain.beliefs.cells[R] = poor
    _, acts = _poll(surface, unit, brain)
    assert "mine" not in [a.type for a in acts]
    assert brain.declined[R] == "uneconomic by ledger"

    # (c) confirmed knowledge commits through the cleared ledger.
    good = B.CellBelief(mean=80.0, var=9.0, n_meas=3, kind="regolith",
                        grade="confirmed")
    good.last_window = w
    good.lab_share["water"] = (5.0, 1.0)  # the lab-confirmed claim share
    brain.beliefs.cells[R] = good
    brain.declined.pop(R, None)
    _, acts = _poll(surface, unit, brain)
    assert "mine" in [a.type for a in acts]


# ---------------------------------------------------------------------------
# 63.5 clause 6: wrong hypotheses have real consequences
# ---------------------------------------------------------------------------


def test_a_wrong_hypothesis_costs_and_stays_in_the_book(iron, monkeypatch) -> None:
    """The wrong-hypothesis story the sensor itself writes: a passable,
    halo-illuminated cell whose truth is BARREN -- the map (the agent's own
    claim, honestly derived from the sensor's false-positive reading)
    opens a 1-cell hypothesis; the rover PAYS the real trip (the MoveTo
    energy is actually charged); the brain commits the mine through its
    own ledger; the world's verdict is 'cell_depleted'; the hypothesis is
    REFUTED WHOLE and STAYS in the book with its booked price -- never
    erased -- and the cell is never a target again (TZ 63.5-6; 64.5 'the
    AI can be wrong and bear the consequences')."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = iron
    truth = surface.deposit_abundance
    unit = surface.spawn_unit()  # at the landing site
    unit.brain = _IdleBrain()
    assert float(truth[F]) < MIN_USABLE_ABUNDANCE  # the truth: barren
    assert F in surface._graph                   # ...but walkable ground

    # the sensor's own false positive at F this window (the halo of the
    # rich cluster bleeds onto the barren cell) -- the belief the map
    # would honestly hold, derived by the belief machine itself.
    _win, measured, kinds = sensing.mast_window_state(
        truth, surface.deposit_ids,
        sensing.id_kind_index_table(surface.deposit_fields),
        surface._rngs.episode_seed, surface.tick,
    )
    reading = float(measured[F])
    assert reading >= MIN_USABLE_ABUNDANCE  # the halo reads over the line
    belief = B.CellBelief()
    B.update_from_reading(belief, reading, sensing.window_of(surface.tick))
    belief.kind = sensing.kind_name(int(kinds[F]))
    assert B.p_usable(belief) >= B.P_COMMIT  # commit-grade: the wrong claim
    wrong = ScriptedBrain()
    wrong.beliefs.cells[F] = belief
    wrong.beliefs.refresh_hypotheses(surface.tick, force=True)
    hyp = next(h for h in wrong.beliefs.hypotheses if F in h.cells)
    assert hyp.cells == (F,) and hyp.state == "open"

    # THE TRIP: the rover walks to the wrong claim -- the energy the
    # world charges for the wasted campaign is actually paid.
    energy0 = unit.energy_out_kwh
    _drive(surface, unit, MoveTo(x=F[0], y=F[1]), cap=3000)
    assert (unit.x, unit.y) == F
    assert unit.energy_out_kwh > energy0 + 1e-9  # the trip was never free

    # THE COMMIT: the brain proposes the mine (its own ledger cleared the
    # indicated-grade belief); the world's verdict settles the claim.
    unit.brain = wrong
    snap = surface.snapshot_for(unit)
    acts = wrong.decide(snap)
    mine = next(a for a in acts if a.type == "mine")
    assert (mine.x, mine.y) == F
    events = _drive(surface, unit, mine, cap=80)
    verdicts = [e["reason"] for e in events if e.get("event") == "ACTION_FAILED"]
    assert "cell_depleted" in verdicts  # the drill's own ground truth

    # THE CONSEQUENCE: the feedback decide records the refutation.
    wrong.mine_probe = None
    _poll(surface, unit, wrong)
    store = wrong.beliefs
    assert store.cells[F].refuted is True
    assert store.refuted_total == 1
    assert B.p_usable(store.cells[F]) == 0.0  # never a target again
    hyp = next(h for h in store.hypotheses if h.cells == (F,))
    assert hyp.state == "refuted"
    assert hyp.spent_ops == 1
    assert hyp.spent_kj == pytest.approx(B.contact_energy_bound_kj())
    # ...and the record NEVER erases: more windows, more refreshes, the
    # refuted hypothesis stays in the book at its price.
    for _ in range(200):
        surface.advance(surface.tick + 1)
    unit.brain = _IdleBrain()
    wrong.mine_probe = None
    wrong.decide(surface.snapshot_for(unit))
    kept = [h for h in wrong.beliefs.hypotheses if h.cells == (F,)]
    assert kept and kept[0].state == "refuted"
    assert kept[0].spent_kj == pytest.approx(B.contact_energy_bound_kj())


# ---------------------------------------------------------------------------
# 63.5 clause 7: repeat research can change the estimate
# ---------------------------------------------------------------------------


def test_a_second_window_converges_the_posterior(iron, monkeypatch) -> None:
    """Two REAL integration windows through the real ingest path: the
    belief at R is the Normal-Normal posterior of BOTH readings (the
    closed form holds to the last bit), the variance STRICTLY narrows
    (the precision weighting -- one more measurement always tightens the
    band), the mean MOVES (never identical to the first estimate), and
    both estimates stay inside the instrument's own honest noise band
    of the truth (TZ 63.5-7: repeat research changes the estimate).

    A FRESH iron world: the earlier commit test's real Mine at R depletes
    the shared surface's R (the world's honest accounting), and this pin
    needs the cell's rich truth -- the fresh deterministic build carries
    it undepleted.
    """
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    _sim, surface, _planet = _scenario_sim("iron-rich")
    truth = surface.deposit_abundance
    unit = surface.spawn_unit()
    unit.x, unit.y = R
    brain = _mounted(surface, unit)

    snap1 = surface.snapshot_for(unit)
    next(ab for x, y, _k, ab in snap1.visible_deposits if (x, y) == R)
    brain.decide(snap1)
    c1 = brain.beliefs.cells[R]
    mean1, var1, n1 = c1.mean, c1.var, c1.n_meas
    assert n1 == 1

    # roll into the NEXT integration window (the mast re-integrates).
    for _ in range(sensing.SENSE_COHERENCE_TICKS + 4):
        surface.advance(surface.tick + 1)
    snap2 = surface.snapshot_for(unit)
    assert sensing.window_of(snap2.tick) > sensing.window_of(snap1.tick)
    r2 = next(ab for x, y, _k, ab in snap2.visible_deposits if (x, y) == R)
    brain.mine_probe = None
    brain.decide(snap2)
    c2 = brain.beliefs.cells[R]
    assert c2.n_meas == 2
    assert c2.last_window == sensing.window_of(snap2.tick)

    # the conjugate closed form, recomputed from the two real readings:
    # the posterior is the precision-weighted mean of the first posterior
    # and the second window's measurement (the beliefs module's own
    # instrument model -- the exact arithmetic the unit battery pins,
    # now over the world's own two windows).
    v2 = (sensing.MAST_SIGMA_REL * r2) ** 2 + sensing.MAST_SIGMA_ABS ** 2
    v2 += (B.MIST_SIGMA_FRAC * mean1) ** 2
    w_prior, w_meas = 1.0 / var1, 1.0 / v2
    assert c2.mean == pytest.approx((w_prior * mean1 + w_meas * r2) / (w_prior + w_meas))
    assert c2.var == pytest.approx(1.0 / (w_prior + w_meas))
    # the band NARROWS (strictly) and the estimate MOVES (never identical).
    assert c2.var < var1
    assert c2.mean != mean1
    # both estimates stay inside the honest instrument band of the truth.
    band = 3.0 * (sensing.MAST_SIGMA_REL * float(truth[R])
                  + 3.0 * sensing.MAST_SIGMA_ABS)
    assert abs(mean1 - float(truth[R])) <= band
    assert abs(c2.mean - float(truth[R])) <= band
    # the repeat research CHANGED the estimate: the second-window map is
    # a different (tighter) state than the first -- never a rerun.
    assert (mean1, var1) != (c2.mean, c2.var)


# ---------------------------------------------------------------------------
# 63.5 clauses 8 + 9: the six-way inheritance (unknown stays unknown,
# provenance + confidence preserved)
# ---------------------------------------------------------------------------


def _packed_parent():
    """The parent's rover after the REAL knowledge chain at R: the mast
    measurement, the brain's own Mine proposal executed through the world
    (the successful contact -- cargo real, truth depleted), and the
    confirmation recorded on the map; then the REAL pack
    (economy._geo_pack_parent over the sim's own surface seam).

    Builds its OWN fresh iron world per call: the chain needs R undepleted
    (the battery's commit test depletes the shared surface's R) and the
    fixed rover/ship ids ("p1-rover"/"p1") must never collide across the
    two pack tests -- the fresh deterministic build guarantees both.
    """
    sim, surface, planet = _scenario_sim("iron-rich")
    rover = surface.spawn_unit(unit_id=rover_unit_id("p1"))
    rover.x, rover.y = R
    brain = rover.brain
    idle = _IdleBrain()
    rover.brain = idle
    snap = surface.snapshot_for(rover)
    acts = brain.decide(snap)
    brain.mine_probe = None
    mine = next(a for a in acts if a.type == "mine")
    _drive(surface, rover, mine)
    cargo = float(rover.cargo_kg)
    # the world's silence on the successful op IS the confirmation probe
    # the real loop processes on its next poll.
    snap = surface.snapshot_for(rover)
    brain.mine_probe = R
    brain.decide(snap)
    brain.mine_probe = None
    rover.brain = brain  # the pack reads the rover's own brain
    ship = Ship(id="p1", is_bot=False, star_id="sol", planet_id=planet.id,
                color="r", gen=1)
    ship.rover_planet_id = planet.id
    sim.tick = surface.tick
    sim._geo_pack_parent(ship)
    return ship, cargo


def test_descendants_inherit_only_what_the_parent_measured(
    iron, icy, monkeypatch
) -> None:
    """The six-way geo inheritance over the REAL channel (the pack reads
    the rover's own measured map; inherit_vkl applies the policy): the
    child's geo_worlds carries EXACTLY the parent's packed sites -- the
    never-measured rich cell on the far side stays UNKNOWN (no invented
    row), the planet the parent never surveyed has NO entry at all (the
    unknown class), and the planet-keyed applicability never crosses
    bodies (TZ 63.5-8; 64.4's provenance discipline)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    import vnp_sim.ai as ai_mod
    from vnp_sim.ai import memory as mem

    _sim, surface, planet = iron
    truth = surface.deposit_abundance
    ship, cargo = _packed_parent()
    assert cargo > 0.0  # the contact was real (the world yielded ore)
    parent_rec = ship.ai_memory["geo_worlds"][planet.id]
    parent_rows = {tuple(r["site"]) for r in parent_rec["measured"]}
    assert R in parent_rows  # the measured site is in the books
    # the never-measured cell: truth-rich, far from every poll this
    # battery ever made -- the parent's map never held it.
    nm = NEVER_MEASURED
    assert float(truth[nm]) >= MIN_USABLE_ABUNDANCE
    assert nm not in parent_rows

    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all")
    child = Ship(id="c1", is_bot=False, star_id="sol", planet_id=planet.id,
                 color="b", gen=2)
    event = mem.inherit_vkl(ship, child, rng=None)
    assert event["kinds"]["geo_worlds"] == 1
    child_mem = child.ai_memory
    assert set(child_mem["geo_worlds"]) == {planet.id}  # one planet known
    child_rec = child_mem["geo_worlds"][planet.id]
    child_rows = {tuple(r["site"]) for r in child_rec["measured"]}
    # the child carries ONLY what the parent actually measured: the exact
    # packed set transfers 1:1, and nothing else exists.
    assert child_rows == parent_rows
    assert nm not in child_rows  # the unknown cell stays unknown
    # the OTHER planet (the icy world the parent never surveyed): no
    # entry is invented -- the child starts geo-blind there.
    _sim2, _surf2, icy_planet = icy
    assert mem.geo_record(child_mem, icy_planet.id) is None
    assert icy_planet.id not in child_mem["geo_worlds"]
    assert mem.geo_classify(child_mem, icy_planet.id)["unknown"] == 1
    # the applicability check is the key (TZ 43): the P-record never
    # applies to Q -- writing the child's OWN row at Q is a separate
    # book and never touches the inherited P-record.
    mem.geo_note_measurement(child_mem, icy_planet.id, (1, 1), 2.0, 9.0,
                             "inferred", 5)
    assert mem.geo_record(child_mem, icy_planet.id)["provenance"] == \
        mem.GEO_PROV_OWN
    assert mem.geo_record(child_mem, planet.id)["provenance"] == \
        "inherited:p1"


def test_inheritance_carries_provenance_and_degrades_confidence(
    iron, monkeypatch
) -> None:
    """The inherited record's epistemic stamps (TZ 63.5-9): every row
    carries its ORIGIN (provenance 'inherited:<parent>' -- second-hand,
    never silent), the record's CONFIDENCE is degraded to the pinned
    second-hand level, the VALUES ride verbatim (a measurement is a
    measurement), and the parent's contact-CONFIRMED cell degrades to
    'indicated' -- only the child's own contact confirms (never
    'confirmed' for second-hand evidence)."""
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    import vnp_sim.ai as ai_mod
    from vnp_sim.ai import memory as mem

    _sim, _surface, planet = iron
    ship, _cargo = _packed_parent()
    pid = planet.id
    parent_rec = ship.ai_memory["geo_worlds"][pid]
    parent_row = next(r for r in parent_rec["measured"]
                     if tuple(r["site"]) == R)
    assert parent_row["grade"] == "confirmed"  # the drill's own contact
    assert parent_row["provenance"] == mem.GEO_PROV_OWN

    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all")
    child = Ship(id="c2", is_bot=False, star_id="sol", planet_id=pid,
                 color="b", gen=2)
    mem.inherit_vkl(ship, child, rng=None)
    rec = mem.geo_record(child.ai_memory, pid)
    # the origin is named, and the confidence is degraded to the pinned
    # second-hand level (the values never distort).
    assert rec["provenance"] == "inherited:p1"
    assert rec["confidence"] == pytest.approx(mem.GEO_INHERIT_CONF)
    child_row = next(r for r in rec["measured"] if tuple(r["site"]) == R)
    assert child_row["provenance"] == "inherited:p1"
    assert child_row["mean"] == parent_row["mean"]  # verbatim value
    assert child_row["var"] == parent_row["var"]
    # second-hand NEVER confirms: the parent's drill-confirmed cell
    # degrades to 'indicated' for the child -- no row carries 'confirmed'.
    assert child_row["grade"] == "indicated"
    assert "confirmed" not in {r["grade"] for r in rec["measured"]}
    # the degradation compounds down the lineage (the second hand of a
    # second hand: confidence 0.5 -> 0.25).
    grand = mem.inherit_geo_record(rec, "c2")
    assert grand["confidence"] == pytest.approx(mem.GEO_INHERIT_CONF ** 2)
    # the science citation rides VERBATIM (public, always inheritable) --
    # the route-phase count is the code-level fact, never a secret.
    assert rec["science"] == parent_rec["science"]
    assert rec["science"]["route_phases"] > 0

