"""GEO-10 pins: the survey operations (TZ-PLANETARY-GEOLOGY PART XX section
60; vnp_sim/world/sampling.py -- surface sampling, drilling and core,
laboratory analysis, provenance).

The stage's criterion (TZ 60.4-60.7): sampling is a PHYSICAL operation on
the stratigraphic column, drilling is bounded by the EQUIPMENT (never a
code cap), the analysis reports what its METHOD can honestly see, and
every measurement carries provenance. These pins hold:

* determinism: identical inputs + identically-seeded rng -> identical
  records and measurements; the ground-side draws (jam, core loss,
  surface-fines contamination) are SHA hashes of (planet, x, y, depth)
  and replay identically even with a DIFFERENT rng;
* the scoop refusal on bare consolidated rock (hard volcanic surface
  with no loose layer; also the real Mars polar ice cap -- polycrystalline
  ice at 3.9 MPa is beyond any scoop's cutting limit);
* the drill depth capped by EQUIPMENT: the 2 m rover drill asked for
  10 m refuses, the 50 m deep rig asked for 60 m refuses (TZ 60.5's own
  clause), and the honest 2 m run succeeds;
* penetration slower in strong rock (the pinned inverse-law ratio) and
  the deep rig duty-cycling against its cooling limit in hard rock;
* jamming deterministic per (planet, x, y, depth) -- the same hole jams
  identically on replay, a different rng changes nothing about it;
* core loss recorded (a porous regolith run recovers < 100%, a jammed
  run recovers nothing and the loss stays visible in the intervals);
* XRF gives ELEMENTS/oxides, never phases (LOD-censored below 0.1 wt%);
* XRD gives PHASES, misses the amorphous phases entirely and censors
  trace phases below its ~2 wt% modal detection limit;
* TGA separates free vs structural water BANDS named by temperature;
* MOISTURE reports free water only; DENSITY reports bulk + porosity and
  keeps unknown porosity honestly None;
* provenance: to_facts() JSON round-trips; the playbook lists every lab
  method;
* the FULL CHAIN on the real measured Mars world (SimState.create
  seed=42, the legacy flag off): subsurface -> column -> dig -> drill
  with ROVER_DRILL -> XRF + XRD analysis works end-to-end, and the deep
  volcanic cover the drill never reached never appears in the record.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.universe.sim import SimState
from vnp_sim.world import mineralogy as mx
from vnp_sim.world import sampling as sp
from vnp_sim.world.sensing import KNOWLEDGE_CONFIRMED
from vnp_sim.world.subsurface import (
    CLASS_C,
    LayerUncertainty,
    StratigraphicLayer,
    SubsurfaceColumn,
)


@pytest.fixture(autouse=True)
def _real_universe(monkeypatch):
    """Clear the battery's VON_SOLAR_LEGACY default (the tests/test_geo8_truth
    precedent): these pins measure the REAL measured bodies."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


@pytest.fixture(scope="module")
def mars():
    """The real measured Mars world (seed 42): one sim, module-scoped.

    The module scope instantiates BEFORE any function-scoped fixture, so
    the legacy default would still be set at SimState.create time -- the
    fixture clears it with its OWN MonkeyPatch (undone at teardown, so
    the session battery after this file keeps the conftest default).
    """
    mp = pytest.MonkeyPatch()
    mp.delenv("VON_SOLAR_LEGACY", raising=False)
    mp.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)
    try:
        yield SimState.create(seed=42)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def mars_regolith_column(mars):
    """The first Mars column whose surface is loose regolith (scoopable)."""
    model = mars.subsurface_for("sol-mars")
    col = next(c for c in model.columns if c.layers[0].kind == "regolith")
    return col


@pytest.fixture(scope="module")
def mars_glassy_column(mars):
    """A Mars column whose regolith carries AMORPHOUS glass (XRD's blind
    spot made real): the evaporite-basin aeolian soil with impact glass."""
    model = mars.subsurface_for("sol-mars")
    col = next(
        c
        for c in model.columns
        if any(pid in mx.AMORPHOUS for pid, _ in c.layers[0].mineralogy)
    )
    return col


# ---------------- synthetic columns (pure, hand-built truth) -----------------

_BASALT_MODAL = (("anorthite", 0.5), ("diopside", 0.3), ("forsterite", 0.2))


def make_layer(
    name: str,
    kind: str,
    top_m: float,
    bottom_m: float,
    *,
    strength_mpa: float | None,
    porosity: float | None,
    mineralogy: tuple[tuple[str, float], ...] = _BASALT_MODAL,
) -> StratigraphicLayer:
    return StratigraphicLayer(
        name=name,
        kind=kind,
        top_m=top_m,
        bottom_m=bottom_m,
        density_kg_m3=2900.0,
        porosity=porosity,
        strength_mpa=strength_mpa,
        conductivity_w_mk=2.0,
        volatile_wt=0.0,
        mineralogy=mineralogy,
        grade_hint=(),
        uncertainty=LayerUncertainty(CLASS_C, 50.0),
        derived_from=(),
    )


def make_column(
    planet_id: str, layers: tuple[StratigraphicLayer, ...]
) -> SubsurfaceColumn:
    return SubsurfaceColumn(
        planet_id=planet_id,
        province_pid=0,
        province_kind="basin",
        layers=layers,
        total_depth_m=layers[-1].bottom_m,
    )


#: Bare competent basalt: hard surface, no loose layer anywhere.
BARE_BASALT = make_column(
    "p-basalt",
    (make_layer("basalt", "volcanic", 0.0, 50.0, strength_mpa=200.0, porosity=0.05),),
)
#: Weak sedimentary vs strong volcanic, for the rate/cooling pins.
WEAK_COLUMN = make_column(
    "p-weak",
    (make_layer("sandstone", "sedimentary", 0.0, 10.0, strength_mpa=20.0, porosity=0.1),),
)
STRONG_COLUMN = make_column(
    "p-strong",
    (make_layer("basalt", "volcanic", 0.0, 10.0, strength_mpa=300.0, porosity=0.05),),
)

ICEY_SAMPLE_MATERIAL = sp.material_from_mineralogy(
    (("water_ice", 0.2), ("montmorillonite", 0.3), ("antigorite", 0.3), ("quartz", 0.2)),
    porosity=0.10,
)
TRACE_MATERIAL = sp.material_from_mineralogy(
    (("quartz", 0.999), ("ilmenite", 0.001)), porosity=0.05
)


def with_material(sample: sp.SampleRecord, material: sp.SampleMaterial) -> sp.SampleRecord:
    """A copy of a real scoop record carrying a chosen truth-side material."""
    return dataclasses.replace(sample, material=material, mass_kg=0.5)


def rng_for(label: str):
    """The caller-created rng the operations require (core.rng's factory)."""
    return generator(stream_seed(42, f"geo10-test:{label}"))


# ---------------------------------------------------------------------------
# 1. Determinism (identical inputs + rng -> identical records)
# ---------------------------------------------------------------------------


def test_determinism_same_rng_identical_records(mars_regolith_column):
    col = mars_regolith_column
    results = []
    for _ in range(2):
        rng = rng_for("det")
        dig = sp.dig_sample(col, 5, 0, sp.ROVER_SCOOP, 100, rng)
        core = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 2.0, 100, rng)
        xrf = sp.analyze_sample(dig, "XRF", sp.XRF, 101, rng)
        xrd = sp.analyze_sample(core, "XRD", sp.XRD, 102, rng)
        tga = sp.analyze_sample(dig, "TGA", sp.TGA, 103, rng)
        results.append((dig, core, xrf, xrd, tga))
    first, second = results
    # the records and every measurement replay byte-identically
    for a, b in zip(first, second, strict=True):
        assert a == b
        assert a.to_facts() == b.to_facts()
    # and the per-run rng draw matters: a DIFFERENT rng state shifts the
    # run factor (time/energy), never the ground-hashed draws
    other_rng = rng_for("other")
    dig_b = sp.dig_sample(col, 5, 0, sp.ROVER_SCOOP, 100, other_rng)
    assert dig_b.contamination_frac == first[0].contamination_frac  # ground hash
    assert dig_b.time_min != first[0].time_min  # the run factor is the rng's


def test_ground_hashes_replay_across_rng_states(mars_regolith_column):
    col = mars_regolith_column
    # (5, 0) is clean ground; (5, 5) jams: the SAME ground must replay the
    # SAME jam with any rng whatsoever (the SHA per (planet, x, y, depth))
    a = sp.drill_core(col, 5, 5, sp.ROVER_DRILL, 2.0, 100, rng_for("j1"))
    b = sp.drill_core(col, 5, 5, sp.ROVER_DRILL, 2.0, 100, rng_for("j2"))
    assert isinstance(a, sp.CoreRecord) and isinstance(b, sp.CoreRecord)
    assert a.jammed_at_m == b.jammed_at_m
    assert [iv.to_facts() for iv in a.intervals] == [iv.to_facts() for iv in b.intervals]
    # the jam is real across the province's ground: some cells jam, some do not
    outcomes = [
        sp.drill_core(col, 5, y, sp.ROVER_DRILL, 2.0, 100, rng_for(f"scan{y}"))
        for y in range(20)
    ]
    jams = [r for r in outcomes if isinstance(r, sp.CoreRecord) and r.jammed_at_m]
    clean = [r for r in outcomes if isinstance(r, sp.CoreRecord) and not r.jammed_at_m]
    assert jams and clean  # a deterministic population of both, seed-42 Mars


# ---------------------------------------------------------------------------
# 2. The scoop (TZ 60.4): refusal on bare hard rock, bite physics
# ---------------------------------------------------------------------------


def test_scoop_refusal_on_bare_hard_rock(mars, mars_regolith_column):
    # a synthetic bare basalt surface: consolidated, NO loose layer -> the
    # honest refusal string (never a fake sample)
    out = sp.dig_sample(BARE_BASALT, 4, 4, sp.ROVER_SCOOP, 100, rng_for("ref"))
    assert isinstance(out, str)
    assert "refused" in out and "drill is required" in out
    # the REAL Mars polar cap: polycrystalline ice at 3.9 MPa (Schulson's
    # lab band) is beyond the 1 MPa scoop cutting limit -- refused too
    model = mars.subsurface_for("sol-mars")
    ice_col = next(c for c in model.columns if c.layers[0].kind == "ice")
    assert ice_col.layers[0].strength_mpa is not None
    out_ice = sp.dig_sample(ice_col, 2, 2, sp.ROVER_SCOOP, 100, rng_for("ref"))
    assert isinstance(out_ice, str) and "ice" in out_ice
    # a thin loose cap on the hard rock DOES sample -- a partial bite: the
    # scoop cannot reach deeper than the loose layer it is cutting
    capped = make_column(
        "p-capped",
        (
            make_layer("soil", "regolith", 0.0, 0.05, strength_mpa=None, porosity=0.4),
            make_layer("basalt", "volcanic", 0.05, 50.0, strength_mpa=200.0, porosity=0.05),
        ),
    )
    bite = sp.dig_sample(capped, 1, 1, sp.ROVER_SCOOP, 100, rng_for("ref"))
    assert isinstance(bite, sp.SampleRecord)
    assert bite.depth_m == pytest.approx(0.05)
    assert bite.mass_kg == pytest.approx(0.5 * 0.05 / 0.30)
    assert bite.collected_by == "scoop"
    # the surface-fines contamination is a ground hash in the 2-12% band
    assert 0.02 <= bite.contamination_frac <= 0.12
    # granular is the easy path: the nominal cycle cost (strength None)
    assert bite.time_min <= sp.ROVER_SCOOP.op_time_min * 1.11


# ---------------------------------------------------------------------------
# 3. Drilling (TZ 60.5): equipment depth limits, rates, cooling
# ---------------------------------------------------------------------------


def test_drill_depth_capped_by_equipment(mars_regolith_column):
    col = mars_regolith_column
    # TZ 60.5: "the drilling depth must be limited by the real
    # capabilities of the equipment, not by an arbitrary code limit" --
    # asking the 2 m rover drill for 10 m is a REFUSAL, not a clamp
    refused = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 10.0, 100, rng_for("cap"))
    assert isinstance(refused, str)
    assert "equipment limit" in refused and "10.0 m" in refused
    assert refused.endswith("not by a code cap)")
    # the deep rig has its own, equally honest limit
    refused_rig = sp.drill_core(col, 5, 0, sp.DEEP_RIG, 60.0, 100, rng_for("cap"))
    assert isinstance(refused_rig, str) and "50.0 m" in refused_rig
    # inside the envelope the run succeeds and records the ASKED depth
    ok = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 2.0, 100, rng_for("cap"))
    assert isinstance(ok, sp.CoreRecord)
    assert ok.requested_depth == pytest.approx(2.0)
    assert ok.core_id == "sol-mars:core:5:0:100"
    # zero/negative targets are refused too
    assert isinstance(
        sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 0.0, 100, rng_for("cap")), str
    )


def test_penetration_slower_in_strong_rock():
    # the inverse-strength law, pinned exactly at its calibration anchors:
    # granular (strength None) feeds at the conveying rate ...
    assert sp.penetration_rate_m_per_min(None, 80.0) == pytest.approx(
        0.05 * 0.8
    )
    # ... competent rock goes as INVERSE strength: doubling UCS halves it
    rate_150 = sp.penetration_rate_m_per_min(150.0, 80.0)
    rate_300 = sp.penetration_rate_m_per_min(300.0, 80.0)
    assert rate_150 / rate_300 == pytest.approx(2.0)
    assert rate_150 < sp.penetration_rate_m_per_min(10.0, 80.0)
    # a kilowatt rig legitimately cuts faster than an 80 W rover
    assert sp.penetration_rate_m_per_min(150.0, 3000.0) > rate_150
    # and the record-level consequence: the same 5 m through strong
    # volcanic ground takes an order-plus longer than through weak
    # sedimentary rock (both full-depth, clean runs at pinned clean
    # cells -- the jam ground hash is per-coordinate, so the pins hold)
    weak = sp.drill_core(WEAK_COLUMN, 1, 0, sp.DEEP_RIG, 5.0, 50, rng_for("rate"))
    strong = sp.drill_core(STRONG_COLUMN, 1, 1, sp.DEEP_RIG, 5.0, 50, rng_for("rate"))
    assert isinstance(weak, sp.CoreRecord) and isinstance(strong, sp.CoreRecord)
    assert weak.jammed_at_m is None and strong.jammed_at_m is None
    assert weak.intervals[-1].to_m == pytest.approx(5.0)
    assert strong.intervals[-1].to_m == pytest.approx(5.0)
    assert strong.time_min > 10.0 * weak.time_min


def test_deep_rig_duty_cycles_against_its_cooling_limit():
    # The DEEP_RIG draws 3 kW at full cutting load but can only reject
    # 1.2 kW while drilling: strong rock duty-cycles the rig, so the
    # wall-clock time far EXCEEDS the bit-on-rock time implied by the
    # (duty-independent) energy it spent.
    rec = sp.drill_core(STRONG_COLUMN, 1, 1, sp.DEEP_RIG, 5.0, 50, rng_for("cool"))
    assert isinstance(rec, sp.CoreRecord)
    bit_minutes = rec.energy_kj * 1000.0 / (sp.DEEP_RIG.power_w * 60.0)
    assert rec.time_min > 2.0 * bit_minutes


def test_rover_drill_runs_granular_light(mars_regolith_column):
    col = mars_regolith_column
    rec = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 2.0, 100, rng_for("light"))
    assert isinstance(rec, sp.CoreRecord)
    load_w = sp.ROVER_DRILL.power_w * 0.25  # the granular load fraction
    bit_minutes = rec.energy_kj * 1000.0 / (load_w * 60.0)
    assert rec.time_min == pytest.approx(bit_minutes, rel=0.11)  # duty 1.0


# ---------------------------------------------------------------------------
# 4. Drilling: jamming and core loss (TZ 60.5 -- real drilling loses runs)
# ---------------------------------------------------------------------------


def test_core_loss_recorded(mars_regolith_column):
    col = mars_regolith_column
    rec = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 2.0, 100, rng_for("loss"))
    assert isinstance(rec, sp.CoreRecord)
    assert rec.jammed_at_m is None
    iv = rec.intervals[0]
    # porous unconsolidated regolith loses core: recovered < 100%, and
    # the loss stays VISIBLE in the record (never silently dropped)
    assert 0.0 < iv.recovered_frac < 1.0
    assert iv.layer_kind == "regolith"
    assert rec.recovered_m == pytest.approx(2.0 * iv.recovered_frac)
    # the weighed core mass is bounded by the interval's geometry
    area = 3.141592653589793 * (sp.ROVER_DRILL.core_diameter_m / 2.0) ** 2
    bound = area * (iv.to_m - iv.from_m) * col.layers[0].density_kg_m3
    assert iv.recovered_mass_kg < bound * 1.01 and iv.recovered_mass_kg > 0.0
    # a jammed run records a DRILLED-BUT-LOST interval (frac 0.0) and
    # recovers nothing at all
    jam = sp.drill_core(col, 5, 5, sp.ROVER_DRILL, 2.0, 100, rng_for("loss"))
    assert isinstance(jam, sp.CoreRecord)
    assert jam.jammed_at_m is not None and 0.0 < jam.jammed_at_m < 2.0
    assert all(iv.recovered_frac == 0.0 for iv in jam.intervals)
    assert jam.recovered_m == pytest.approx(0.0)
    # ... and a lab analysis of such an empty take refuses honestly
    refused = sp.analyze_sample(jam, "XRF", sp.XRF, 110, rng_for("loss"))
    assert isinstance(refused, str) and "no material" in refused


def test_bit_wear_accumulates_per_metre():
    # wear: 1.0 fractional bit life per metre of competent rock, an
    # order less in granular ground -- the rover drill spends its bit
    # inside 2 m of hard basalt and the run STOPS mid-interval there
    rec = sp.drill_core(STRONG_COLUMN, 1, 1, sp.ROVER_DRILL, 2.0, 50, rng_for("wear"))
    assert isinstance(rec, sp.CoreRecord)
    assert rec.wear_consumed == pytest.approx(1.0)  # the bit died, exactly
    assert rec.intervals[-1].to_m == pytest.approx(1.0)  # 1 m of hard basalt
    assert rec.jammed_at_m is None
    granular = sp.drill_core(
        make_column(
            "p-soil",
            (make_layer("soil", "regolith", 0.0, 5.0, strength_mpa=None, porosity=0.4),),
        ),
        1,
        1,
        sp.ROVER_DRILL,
        2.0,
        50,
        rng_for("wear"),
    )
    assert isinstance(granular, sp.CoreRecord)
    assert granular.wear_consumed == pytest.approx(2.0 * 1.0 * 0.1)  # 0.2: soil is kind


# ---------------------------------------------------------------------------
# 5. Laboratory analysis (TZ 60.6): method-dependent information content
# ---------------------------------------------------------------------------


def _mars_scoop(mars_regolith_column, x: int = 5, y: int = 0) -> sp.SampleRecord:
    dig = sp.dig_sample(mars_regolith_column, x, y, sp.ROVER_SCOOP, 100, rng_for("scoop"))
    assert isinstance(dig, sp.SampleRecord)
    return dig


def test_xrf_gives_elements_not_phases(mars_regolith_column):
    sample = _mars_scoop(mars_regolith_column)
    xrf = sp.analyze_sample(sample, "XRF", sp.XRF, 101, rng_for("xrf"))
    assert isinstance(xrf, sp.Measurement)
    oxides = xrf.raw["oxides_wt_pct"]
    # ELEMENTAL OXIDES are reported (the classical XRF table) ...
    assert "SiO2" in oxides and "FeO" in oxides and "Al2O3" in oxides
    assert 35.0 < oxides["SiO2"] < 50.0  # the basaltic Mars-crust band
    # ... and NO catalog phase id ever appears: XRF makes no mineral claim
    assert not (set(oxides) & set(mx.PHASE_IDS))
    # the trace bucket that fell below the 0.1 wt% LOD is censored
    assert "H2O" in xrf.raw["censored"]
    # the interpretation derives only from the REPORTED numbers
    fe = xrf.interpretation["fe_total_wt_pct"]
    assert fe is not None and 11.0 < fe < 16.5  # FeO 7.5 + Fe2O3 3.8 + Fe 5.2
    assert "NO mineralogical claim" in xrf.interpretation["note"]
    assert xrf.detection_limit == pytest.approx(0.1)
    assert xrf.error_band_pct == pytest.approx(8.0)


def test_xrd_gives_phases_misses_amorphous_censors_trace(mars_glassy_column):
    dig = sp.dig_sample(mars_glassy_column, 7, 0, sp.ROVER_SCOOP, 100, rng_for("xrd"))
    assert isinstance(dig, sp.SampleRecord)
    # the ground truth of this scoop DOES carry amorphous glass ...
    assert any(pid in mx.AMORPHOUS for pid, _ in dig.material.mineralogy)
    xrd = sp.analyze_sample(dig, "XRD", sp.XRD, 102, rng_for("xrd"))
    assert isinstance(xrd, sp.Measurement)
    phases = xrd.raw["phases_wt_pct"]
    # ... which XRD NEVER sees: crystalline phases only
    assert phases and all(pid in mx.MINERALS for pid in phases)
    assert not (set(phases) & set(mx.AMORPHOUS))
    # trace phases below the ~2 wt% modal detection limit are censored
    # (chromite 0.8% / rutile 0.25% cannot clear 2% even with +20% noise)
    for trace in ("chromite", "rutile"):
        assert trace not in phases
        assert trace in xrd.raw["censored"]
    # every reported phase sits above the LOD, and the amorphous share the
    # instrument cannot see keeps the crystalline total below 100 wt%
    assert all(wt >= sp.XRD.lod_wt_pct for wt in phases.values())
    assert xrd.raw["crystalline_reported_total_wt_pct"] < 90.0
    # XRD makes NO element quantification (its note says so)
    assert "NO element" in xrd.interpretation["note"]
    assert xrd.interpretation["dominant_phase"] == "anorthite"


def test_tga_separates_free_and_structural_bands(mars_regolith_column):
    sample = _mars_scoop(mars_regolith_column)
    # the dry Mars regolith: every band falls below the TGA LOD -> censored
    dry = sp.analyze_sample(sample, "TGA", sp.TGA, 103, rng_for("tga"))
    assert isinstance(dry, sp.Measurement)
    assert not dry.raw["bands_wt_pct"]
    assert len(dry.raw["censored"]) == 4
    assert dry.raw["residue_wt_pct"] == pytest.approx(100.0, abs=0.5)
    # an icy hydrous material: free (<150 C), smectite (100-250 C) and
    # serpentine (500-700 C) bands come out SEPARATED, keyed by
    # TEMPERATURE -- no element and no phase is ever named in the raw
    icy = sp.analyze_sample(
        with_material(sample, ICEY_SAMPLE_MATERIAL), "TGA", sp.TGA, 104, rng_for("tga")
    )
    assert isinstance(icy, sp.Measurement)
    bands = icy.raw["bands_wt_pct"]
    assert 15.0 < bands["free_lt150C"] < 25.0  # the water_ice share ~20%
    assert 0.7 < bands["structural_100_250C"] < 2.5  # smectite ~1.5% (noisy)
    assert 2.4 < bands["structural_500_700C"] < 5.5  # serpentine ~3.9%
    assert bands["free_lt150C"] > bands["structural_500_700C"]
    assert "structural_gt700C" in icy.raw["censored"]
    assert 60.0 < icy.raw["residue_wt_pct"] < 90.0  # the inert remainder
    assert not (set(bands) & set(mx.PHASE_IDS))
    assert "no element or phase claim" in icy.interpretation["note"]


def test_lod_censoring_below_detection(mars_regolith_column):
    sample = _mars_scoop(mars_regolith_column)
    trace = with_material(sample, TRACE_MATERIAL)
    # 0.1 wt% ilmenite in quartz: TiO2 ~0.05 wt% -- below the XRF LOD ...
    xrf = sp.analyze_sample(trace, "XRF", sp.XRF, 105, rng_for("lod"))
    assert isinstance(xrf, sp.Measurement)
    assert "TiO2" in xrf.raw["censored"]
    # the normalized-table clamp keeps the noisy major inside [0, 100] wt%
    assert 90.0 <= xrf.raw["oxides_wt_pct"]["SiO2"] <= 100.0
    # ... and below XRD's ~2 wt% modal limit: the phase is invisible
    xrd = sp.analyze_sample(trace, "XRD", sp.XRD, 106, rng_for("lod"))
    assert isinstance(xrd, sp.Measurement)
    assert "ilmenite" in xrd.raw["censored"]
    assert set(xrd.raw["phases_wt_pct"]) == {"quartz"}
    assert 97.0 <= xrd.raw["phases_wt_pct"]["quartz"] <= 100.0
    # everything the methods DO report clears its own detection limit
    assert all(w >= sp.XRF.lod_wt_pct for w in xrf.raw["oxides_wt_pct"].values())
    assert all(w >= sp.XRD.lod_wt_pct for w in xrd.raw["phases_wt_pct"].values())


def test_moisture_free_only_and_density_properties(mars_regolith_column):
    sample = _mars_scoop(mars_regolith_column)
    icy = with_material(sample, ICEY_SAMPLE_MATERIAL)
    # MOISTURE sees the free water ONLY: no structural band, no elements
    moisture = sp.analyze_sample(icy, "MOISTURE", sp.MOISTURE, 107, rng_for("dens"))
    assert isinstance(moisture, sp.Measurement)
    assert 15.0 < moisture.raw["free_adsorbed_water_wt_pct"] < 25.0
    assert "structural" not in str(moisture.raw)
    assert "TGA" in moisture.interpretation["note"]
    # DENSITY: bulk = grain x (1 - porosity) within its +/-2% band
    density = sp.analyze_sample(icy, "DENSITY", sp.DENSITY, 108, rng_for("dens"))
    assert isinstance(density, sp.Measurement)
    grain = density.raw["grain_density_kg_m3"]
    porosity = density.raw["porosity"]
    assert grain == pytest.approx(icy.material.grain_density_kg_m3, rel=0.03)
    assert porosity == pytest.approx(0.10, rel=0.03)
    assert density.raw["bulk_density_kg_m3"] < grain
    # an honestly UNKNOWN porosity is reported as None -- never invented
    unknown = sp.material_from_mineralogy(
        ICEY_SAMPLE_MATERIAL.mineralogy, porosity=None
    )
    dne = sp.analyze_sample(
        with_material(sample, unknown), "DENSITY", sp.DENSITY, 109, rng_for("dens")
    )
    assert isinstance(dne, sp.Measurement)
    assert dne.raw["porosity"] is None
    assert dne.raw["bulk_density_kg_m3"] is None
    assert "UNKNOWN" in dne.interpretation["summary"]
    # no wt% detection limit applies to DENSITY: None, never a fake zero
    assert sp.DENSITY.lod_wt_pct is None


def test_analysis_refusals(mars_regolith_column):
    sample = _mars_scoop(mars_regolith_column)
    # unknown method / spec-method mismatch / insufficient mass
    assert isinstance(
        sp.analyze_sample(sample, "MASS_SPEC", sp.XRF, 1, rng_for("ref2")), str
    )
    mismatch = sp.analyze_sample(sample, "XRF", sp.XRD, 1, rng_for("ref2"))
    assert isinstance(mismatch, str) and "calibrated" in mismatch
    tiny = dataclasses.replace(sample, mass_kg=0.001)
    low_mass = sp.analyze_sample(tiny, "XRF", sp.XRF, 1, rng_for("ref2"))
    assert isinstance(low_mass, str) and "sample requirement" in low_mass
    # a refusal-marked record cannot be analyzed
    refused_sample = dataclasses.replace(sample, refused="refused: hard rock")
    out = sp.analyze_sample(refused_sample, "XRF", sp.XRF, 1, rng_for("ref2"))
    assert isinstance(out, str) and "refusal record" in out
    # an unknown source type is refused, not guessed
    assert isinstance(
        sp.analyze_sample("not-a-sample", "XRF", sp.XRF, 1, rng_for("ref2")), str
    )


# ---------------------------------------------------------------------------
# 6. Provenance + playbook (TZ 60.7)
# ---------------------------------------------------------------------------


def test_provenance_json_round_trip(mars_regolith_column):
    col = mars_regolith_column
    rng = rng_for("prov")
    dig = sp.dig_sample(col, 5, 0, sp.ROVER_SCOOP, 200, rng)
    core = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 2.0, 200, rng)
    xrf = sp.analyze_sample(dig, "XRF", sp.XRF, 201, rng)
    xrd = sp.analyze_sample(core, "XRD", sp.XRD, 202, rng)
    assert isinstance(dig, sp.SampleRecord)
    assert isinstance(core, sp.CoreRecord)
    assert isinstance(xrf, sp.Measurement) and isinstance(xrd, sp.Measurement)
    for record in (dig, core, xrf, xrd):
        facts = record.to_facts()
        assert json.dumps(facts) and json.loads(json.dumps(facts)) == facts
    # TZ 60.7's chain: instrument, method, place, depth, mass, LOD, error,
    # processing, interpretation -- raw numbers SEPARATE from the labeled
    # interpretation the agent may later re-derive
    assert xrf.sample_id == dig.sample_id
    assert xrd.sample_id == core.core_id
    joined = " | ".join(xrf.provenance)
    for needle in (
        f"source={dig.sample_id}",
        "site=(5,0)",
        "depth_m=0.30",
        f"instrument={sp.XRF.instrument}",
        "method=XRF",
        f"consumed_mass_kg={sp.XRF.sample_mass_kg}",
        f"knowledge={KNOWLEDGE_CONFIRMED}",
    ):
        assert needle in joined
    # raw and interpretation stay separate dicts with different content
    assert xrf.raw != xrf.interpretation
    # frozen records: the truth never mutates after the fact
    import dataclasses as dc

    for record in (dig, core, xrf, core.intervals[0]):
        with pytest.raises(dc.FrozenInstanceError):
            record.tick = 999


def test_playbook_lists_every_method():
    used = {m for methods in sp.SURVEY_PLAYBOOK.values() for m in methods}
    assert used == set(sp.LAB_METHODS)
    # the TZ's own examples: ore grade wants the elements AND the carrier;
    # extractable water wants the free water first, then the structural bands
    assert sp.SURVEY_PLAYBOOK["ore_grade"] == ("XRF", "XRD")
    assert set(sp.SURVEY_PLAYBOOK["extractable_water"]) == {"MOISTURE", "TGA"}
    # data only: every value is a tuple of closed-vocabulary method names
    assert all(isinstance(v, tuple) for v in sp.SURVEY_PLAYBOOK.values())
    assert all(m in sp.LAB_METHODS for v in sp.SURVEY_PLAYBOOK.values() for m in v)


# ---------------------------------------------------------------------------
# 7. The FULL CHAIN on the real measured Mars world (TZ 60.8's loop, closed
#    end-to-end through the pure operations -- the runtime verbs come later)
# ---------------------------------------------------------------------------


def test_full_chain_on_real_mars(mars, mars_regolith_column):
    col = mars_regolith_column
    surface = mars.get_surface("sol-mars")
    assert surface is not None  # the world is the same seed the runtime uses
    assert col.layers[0].kind == "regolith"
    rng = rng_for("chain")
    # 1) dig the scoop sample
    dig = sp.dig_sample(col, 5, 0, sp.ROVER_SCOOP, 300, rng)
    assert isinstance(dig, sp.SampleRecord)
    assert dig.mass_kg == pytest.approx(sp.ROVER_SCOOP.sample_mass_kg)
    assert dig.depth_m == pytest.approx(0.30)
    # 2) drill the 2 m core with the rover drill
    core = sp.drill_core(col, 5, 0, sp.ROVER_DRILL, 2.0, 300, rng)
    assert isinstance(core, sp.CoreRecord)
    assert len(core.intervals) >= 1
    # the deep body the drill NEVER reached never appears: the volcanic
    # cover starts at ~14 m and every recovered interval is regolith
    volcanic_top = min(
        lay.top_m for lay in col.layers if lay.kind in ("volcanic", "intrusive", "crust")
    )
    assert volcanic_top > core.requested_depth
    assert all(iv.layer_kind == "regolith" for iv in core.intervals)
    assert all(iv.to_m <= sp.ROVER_DRILL.max_depth_m + 1e-9 for iv in core.intervals)
    # 3) XRF the scoop: elemental oxides of the Mars crust band
    xrf = sp.analyze_sample(dig, "XRF", sp.XRF, 301, rng)
    assert isinstance(xrf, sp.Measurement)
    assert 35.0 < xrf.raw["oxides_wt_pct"]["SiO2"] < 50.0
    assert 11.0 < xrf.interpretation["fe_total_wt_pct"] < 16.5
    # 4) XRD the CORE (the recovered composite, not the raw truth)
    xrd = sp.analyze_sample(core, "XRD", sp.XRD, 302, rng)
    assert isinstance(xrd, sp.Measurement)
    assert xrd.interpretation["dominant_phase"] == "anorthite"
    # a single interval also analyzes on its own
    one = sp.analyze_sample(core.intervals[0], "XRF", sp.XRF, 303, rng)
    assert isinstance(one, sp.Measurement)
    assert one.sample_id.startswith("interval:")
    # 5) the playbook's question -> methods mapping drives the same chain:
    #    "extractable_water" on the dry regolith honestly finds nothing
    for method in sp.SURVEY_PLAYBOOK["extractable_water"]:
        reading = sp.analyze_sample(
            dig, method, getattr(sp, method), 304, rng_for(f"chain-{method}")
        )
        assert isinstance(reading, sp.Measurement)
    moisture = sp.analyze_sample(
        dig, "MOISTURE", sp.MOISTURE, 305, rng_for("chain-moisture")
    )
    assert isinstance(moisture, sp.Measurement)
    assert moisture.raw["free_adsorbed_water_wt_pct"] is None  # the dry truth


# ---------------------------------------------------------------------------
# GEO-10 slice 2 (night 67): the runtime's progressive-deepening parameters
# (start_depth_m / bit_life_left -- the state.py deep-rig verbs' seam)
# ---------------------------------------------------------------------------


def test_progressive_deepening_starts_at_the_hole_depth() -> None:
    """A cased wireline hole deepens over many runs: the second run's
    intervals start at the hole's own reach, and a target at/below it
    adds nothing (the honest refusal)."""
    col = WEAK_COLUMN  # 10 m of 20 MPa sandstone, total 10 m
    rng = rng_for("deepen")
    first = sp.drill_core(col, 4, 0, sp.DEEP_RIG, 6.0, 100, rng)
    assert isinstance(first, sp.CoreRecord)
    assert first.intervals[0].from_m == pytest.approx(0.0)
    # the hole now reaches 6 m; the next run continues from there
    second = sp.drill_core(
        col, 4, 0, sp.DEEP_RIG, 9.5, 200, rng, start_depth_m=6.0
    )
    assert isinstance(second, sp.CoreRecord)
    assert all(iv.from_m >= 6.0 - 1e-9 for iv in second.intervals)
    assert second.intervals[0].from_m == pytest.approx(6.0)
    # a target the hole already reaches refuses (nothing to drill)
    none = sp.drill_core(col, 4, 0, sp.DEEP_RIG, 6.0, 300, rng, start_depth_m=6.0)
    assert isinstance(none, str) and "adds nothing" in none
    # a start outside the modelled column refuses honestly
    bad = sp.drill_core(
        col, 4, 0, sp.DEEP_RIG, 9.0, 300, rng, start_depth_m=10.5
    )
    assert isinstance(bad, str) and "outside the modelled column" in bad


def test_bit_life_left_stops_the_run_mid_interval() -> None:
    """The rig's REMAINING bit life caps the run exactly like the
    historical within-run exhaustion: half a bit drills half a metre of
    the 1.0 wear-per-metre hard rock, and the record shows why it
    stopped short of the request."""
    col = STRONG_COLUMN  # 10 m of 300 MPa basalt
    rng = rng_for("bitlife")
    # the 2 m rover drill at its own equipment limit: the bit's 1.0 life
    # budget (1.0 wear/m in this rock) stops the fresh run at ~1 m
    fresh = sp.drill_core(col, 7, 0, sp.ROVER_DRILL, 2.0, 100, rng)
    assert isinstance(fresh, sp.CoreRecord)
    assert fresh.wear_consumed == pytest.approx(1.0, abs=1e-9)
    assert max(iv.to_m for iv in fresh.intervals) == pytest.approx(1.0, abs=1e-6)
    half = sp.drill_core(
        col, 7, 0, sp.ROVER_DRILL, 2.0, 200, rng, bit_life_left=0.5
    )
    assert isinstance(half, sp.CoreRecord)
    assert half.wear_consumed == pytest.approx(0.5, abs=1e-9)
    assert max(iv.to_m for iv in half.intervals) == pytest.approx(0.5, abs=1e-6)
    assert half.requested_depth == 2.0  # the request stays visible
    # a fully spent bit starts no interval at all
    spent = sp.drill_core(
        col, 7, 0, sp.ROVER_DRILL, 2.0, 300, rng, bit_life_left=0.0
    )
    assert isinstance(spent, sp.CoreRecord)
    assert spent.intervals == ()
    assert spent.recovered_m == 0.0


def test_deepening_params_default_to_the_historical_calls() -> None:
    """Every historical call shape is unchanged: the defaults reproduce
    the fresh-hole runs bit for bit (the additive-parameter pin)."""
    col = WEAK_COLUMN
    a = sp.drill_core(col, 2, 0, sp.ROVER_DRILL, 5.0, 10, rng_for("dflt-a"))
    b = sp.drill_core(
        col,
        2,
        0,
        sp.ROVER_DRILL,
        5.0,
        10,
        rng_for("dflt-a"),
        start_depth_m=0.0,
        bit_life_left=1.0,
    )
    assert a == b  # the explicit defaults are the historical behavior


def test_survey_context_and_record_rebuilds_round_trip() -> None:
    """The injection context + the full-precision record maps: the
    save/load rebuild path reproduces the records bit for bit."""
    # a tiny province grid + one column: the runtime's exact seam shape
    import numpy as np

    ctx = sp.SurveyContext(
        planet_id="p-weak",
        province_grid=np.zeros((4, 2), dtype=np.int16),
        columns={0: WEAK_COLUMN},
    )
    assert ctx.column_at(3, 1) is WEAK_COLUMN
    assert ctx.from_stack(
        type(
            "M",
            (),
            {"planet_id": "p-weak", "columns": (WEAK_COLUMN,)},
        )(),
        type("P", (), {"planet_id": "p-weak", "grid": np.zeros((4, 2), dtype=np.int16)})(),
    ).column_at(0, 0) is WEAK_COLUMN
    # a cross-planet stack refuses loudly
    with pytest.raises(ValueError, match="mismatch"):
        ctx.from_stack(
            type("M", (), {"planet_id": "OTHER", "columns": ()})(),
            type("P", (), {"planet_id": "p-weak", "grid": None})(),
        )
    # the record maps round-trip at FULL precision (a SCOOPABLE column:
    # the dig needs a loose surface layer)
    loose = make_column(
        "p-loose",
        (
            make_layer(
                "soil", "regolith", 0.0, 3.0, strength_mpa=None, porosity=0.3
            ),
            make_layer(
                "sandstone",
                "sedimentary",
                3.0,
                10.0,
                strength_mpa=20.0,
                porosity=0.1,
            ),
        ),
    )
    rng = rng_for("rebuild")
    dig = sp.dig_sample(loose, 1, 0, sp.ROVER_SCOOP, 55, rng)
    assert isinstance(dig, sp.SampleRecord)
    rebuilt = sp.sample_record_from_map(dataclasses.asdict(dig))
    assert rebuilt == dig
    core = sp.drill_core(loose, 1, 0, sp.ROVER_DRILL, 2.0, 56, rng)
    assert isinstance(core, sp.CoreRecord)
    assert sp.core_record_from_map(dataclasses.asdict(core)) == core
    # the public composite seam matches the analysis path's own material
    assert sp.core_composite_material(core) == sp._composite_material(core)
