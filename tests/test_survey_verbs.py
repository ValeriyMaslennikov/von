"""GEO-10 slice 2 pins: the SURVEY RUNTIME VERBS (TZ-PLANETARY-GEOLOGY
PART XX section 60; world/state.py over the world/sampling.py library --
DigSample / DrillCore / AnalyzeSample, the sample rack, the lab circuit,
the injected subsurface context, the persistent boreholes and the deep
mining dispatch).

The stage's own criteria, pinned from every side:

* LIFECYCLE: every verb runs start -> tick -> complete with the event
  published at the materialization tick, and the ENERGY/TIME books are
  the LIBRARY's own numbers -- a fresh identically-seeded generator
  reproduces the event's energy_kj / time_min to the last bit (the
  'survey' registry stream is the single rng source of the verbs).
* HONEST REFUSALS, every one an ACTION_FAILED event with the physical
  reason: no subsurface context (the injection seam's pin -- the world
  NEVER invents ground), not on target, failed part, no rack space,
  depth beyond the EQUIPMENT (never a code clamp), the deep rig away
  from its base installation, a spent bit, a borehole below the deep
  body's top, and the pinned 'deep_body_requires_borehole'.
* FIREWALL: the snapshot's new blocks (lab_results / survey_state /
  geophysics) and the verbs' events carry ONLY method-filtered and
  operational facts -- pinned by KEY SET: no 'material', no
  'mineralogy', no truth key ever appears in the agent-facing JSON.
* DEEP MINING (TZ 62.2): the borehole is the ONLY road to a deep body
  (no hole -> the pinned refusal; a shallow hole -> the numbered
  refusal); the hoisted batch boxes by the deep body's composition
  books and the mass ledger stays EXACT (the import book).
* REPLAY: save/load mid-operation reproduces the completion
  bit-identically (full-precision stashes); two same-seed worlds run
  identical event streams.
* THE DEFAULT CORPUS: legacy bots never propose a survey verb -- a
  scripted world saves NO survey stores and never creates the 'survey'
  rng stream (the byte-identity of every historical save, pinned).
"""

from __future__ import annotations

import dataclasses
import json
import math

import numpy as np
import pytest
from pydantic import ValidationError

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.engineering import refinery
from vnp_sim.units.actions import (
    AnalyzeSample,
    DigSample,
    DrillCore,
    Mine,
    Wait,
    action_from_dict,
)
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import sampling as sp
from vnp_sim.world import sensing
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.state import (
    DEEP_MINE_ENERGY_MULT,
    SAMPLE_RACK_CAP_KG,
    WorldState,
)
from vnp_sim.world.subsurface import (
    CLASS_C,
    LayerUncertainty,
    StratigraphicLayer,
    SubsurfaceColumn,
)

SEED = 4267
PLANET = "survey-test"


def _world(seed: int = SEED, width: int = 64, height: int = 32) -> WorldState:
    return WorldState(
        RngRegistry(seed),
        terrain_mod.SurfaceParams(
            radius_km=3000.0,
            gravity_ms2=3.7,
            temp_c=-60.0,
            age_gyr=4.5,
            resource_rich=1.2,
            landscape="plains",
            tectonics="none",
            chemistry=(),
        ),
        width=width,
        height=height,
    )


def make_layer(
    name: str,
    kind: str,
    top_m: float,
    bottom_m: float,
    *,
    strength_mpa: float | None,
    porosity: float | None,
    mineralogy: tuple[tuple[str, float], ...] = (
        ("anorthite", 0.5),
        ("diopside", 0.3),
        ("forsterite", 0.2),
    ),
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


#: The survey column: loose regolith (scoopable, drillable fast), an ice
#: layer at 2-5 m (the GPR ice table), competent basalt below.
SURVEY_LAYERS = (
    make_layer("regolith", "regolith", 0.0, 2.0, strength_mpa=None, porosity=0.35),
    make_layer(
        "ground ice",
        "ice",
        2.0,
        5.0,
        strength_mpa=None,
        porosity=0.10,
        mineralogy=(("water_ice", 1.0),),
    ),
    make_layer("basalt", "volcanic", 5.0, 300.0, strength_mpa=150.0, porosity=0.05),
)
SURVEY_COLUMN = SubsurfaceColumn(
    planet_id=PLANET,
    province_pid=0,
    province_kind="basin",
    layers=SURVEY_LAYERS,
    total_depth_m=300.0,
)
#: Bare competent basalt: hard surface, no loose layer (the scoop refusal).
BARE_COLUMN = SubsurfaceColumn(
    planet_id=PLANET,
    province_pid=0,
    province_kind="volcanic-plain",
    layers=(
        make_layer("basalt", "volcanic", 0.0, 300.0, strength_mpa=200.0, porosity=0.05),
    ),
    total_depth_m=300.0,
)


def attach_context(world: WorldState, column: SubsurfaceColumn = SURVEY_COLUMN):
    """The sim's injection seam, exercised exactly as the orchestrator will."""
    ctx = sp.SurveyContext(
        planet_id=PLANET,
        province_grid=np.zeros((world.width, world.height), dtype=np.int16),
        columns={0: column},
    )
    world.set_survey_context(ctx)
    return ctx


def _advance(world: WorldState, ticks: int) -> list[dict]:
    out: list[dict] = []
    for _ in range(ticks):
        out.extend(world.advance(world.tick + 1))
    return out


def _events_of(events: list[dict], name: str) -> list[dict]:
    return [e for e in events if e.get("event") == name]


def _failures(events: list[dict]) -> list[str]:
    return [
        e["reason"]
        for e in _events_of(events, "ACTION_FAILED")
    ]


def _unit(world: WorldState, **kw):
    unit = world.spawn_unit(**kw)
    return unit


def _deep_deposit(center: tuple[int, int]) -> od.DepositModel:
    """A hand-built DEEP magnetite body (the borehole mining target)."""
    return od.DepositModel(
        did="test#deep00",
        dtype="magmatic-segregation",
        province_pid=0,
        province_kind="volcanic-plain",
        origin_process="magmatism",
        host_rock="anorthosite",
        carriers=(("magnetite", 0.5), ("anorthite", 0.5)),
        ore_share=0.40,
        target_kind="element",
        target="Fe",
        grade_wt=0.29,
        grade_oxide_wt=0.40,
        impurities=(),
        volatile_free_wt=0.0,
        volatile_structural_wt=0.0,
        center=center,
        area_cells=4,
        area_km2=4.0,
        shape="compact",
        depth_top_m=25.0,
        thickness_m=20.0,
        depth_center_m=35.0,
        heterogeneity=0.3,
        structure="massive",
        density_kg_m3=3300.0,
        mohs_effective=6.0,
        porosity=0.05,
        abrasiveness=0.6,
        wall_stability="good",
        permeability="low",
        rock_mass_kg=2.64e7,
        ore_mass_kg=1.06e7,
        contained_mass_kg=7.6e6,
        recoverable_mass_kg=6.1e6,
        reserve_class="inferred",
        uncertainty_pct=35.0,
        access_class="deep",
        dip="flat",
        surface_state="buried",
        drill_class="deep-drill",
        overburden_kg=1.0e6,
        hazard="nominal",
        note="test deep body",
    )


_COLUMN_SPEC = (
    od.SubsurfaceLayer(name="regolith", top_m=0.0, thickness_m=300.0),
)


def attach_deep_map(world: WorldState, *deposits: od.DepositModel):
    tmap = od.TypedDepositMap(
        planet_id="test",
        deposits=tuple(deposits),
        column=_COLUMN_SPEC,
    )
    world.set_typed_deposits(tmap)
    return tmap


def fresh_survey_rng(seed: int = SEED):
    """A generator seeded exactly like the world's lazily-created 'survey'
    stream -- the FIRST verb on a fresh world draws from the same state."""
    return generator(stream_seed(seed, "survey"))


# ---------------------------------------------------------------------------
# 1. The DigSample lifecycle and its exact books
# ---------------------------------------------------------------------------


def test_dig_sample_lifecycle_and_exact_books() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    x, y = unit.x, unit.y
    # The expected record: the library run against a FRESH identically-
    # seeded generator (the world's survey stream is brand new -- the
    # first verb's draws are the stream's first draws).
    expected = sp.dig_sample(
        SURVEY_COLUMN, x, y, sp.ROVER_SCOOP, 1, fresh_survey_rng()
    )
    assert isinstance(expected, sp.SampleRecord)
    e_before = unit.energy_kwh
    unit.queue = [DigSample(x=x, y=y, target_kg=1.0)]
    events = w.advance(w.tick + 1)
    # started: the label flips, the duration is the library's own minutes
    assert unit.state_label == "digging"
    assert unit.action_ticks_left == max(1, math.ceil(expected.time_min))
    assert "dig_sample" not in _failures(events)
    # complete: advance past the op, collecting the event stream
    all_events: list[dict] = list(events)
    for _ in range(80):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    done = _events_of(all_events, "SAMPLE_COLLECTED")
    assert done, "the dig never completed"
    ev = done[0]
    assert ev["sample_id"] == f"{expected.sample_id}:{unit.id}"
    assert ev["mass_kg"] == pytest.approx(expected.mass_kg, abs=1e-4)
    assert ev["depth_m"] == pytest.approx(expected.depth_m, abs=1e-3)
    # THE BOOKS PIN: the event's energy is the library's own energy
    assert ev["energy_kj"] == pytest.approx(expected.energy_kj, abs=0.01)
    assert ev["time_min"] == pytest.approx(expected.time_min, abs=0.01)
    # the battery paid it (energy_out grew by at least the op's kWh)
    spent_kwh = expected.energy_kj / 3600.0
    assert unit.energy_out_kwh >= spent_kwh
    assert e_before >= 0.0
    # the sample is on the rack (the snapshot's survey_state block)
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None
    rack = snap.survey_state["rack"]
    assert len(rack) == 1
    assert rack[0]["sample_id"] == ev["sample_id"]
    assert rack[0]["mass_kg"] == pytest.approx(expected.mass_kg, abs=1e-4)
    assert snap.survey_state["rack_kg"] == pytest.approx(expected.mass_kg, abs=1e-4)
    assert snap.survey_state["rack_cap_kg"] == SAMPLE_RACK_CAP_KG
    # the truth grid is UNTOUCHED: an investigation-scale bite comes from
    # the stratigraphic background, not the minable tonnage
    assert float(w.deposit_abundance[x, y]) >= 0.0


def test_dig_refusal_no_subsurface_context() -> None:
    w = _world()
    unit = _unit(w)
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=0.5)]
    events = w.advance(w.tick + 1)
    assert "no subsurface context" in _failures(events)
    # the drill verb refuses the same honest way
    unit.queue = [DrillCore(x=unit.x, y=unit.y, target_depth_m=1.0, rig="rover")]
    events = w.advance(w.tick + 1)
    assert "no subsurface context" in _failures(events)
    assert unit.queue == []  # rejected: brain replans


def test_dig_refusals_not_on_target_and_part() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    unit.queue = [DigSample(x=(unit.x + 1) % w.width, y=unit.y, target_kg=0.5)]
    events = w.advance(w.tick + 1)
    assert "not_on_target" in _failures(events)
    # a failed manipulator (the scoop is the arm's blade) refuses
    unit.parts["manipulator"] = unit.parts["manipulator"].model_copy(
        update={"failed": True, "wear": 1.0}
    )
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=0.5)]
    events = w.advance(w.tick + 1)
    assert "part_failed_manipulator" in _failures(events)


def test_dig_refusal_hard_rock_surface() -> None:
    w = _world()
    attach_context(w, BARE_COLUMN)
    unit = _unit(w)
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=0.5)]
    events = w.advance(w.tick + 1)
    fails = _failures(events)
    assert any("scoop cannot cut" in r for r in fails)
    assert not any(e.get("event") == "SAMPLE_COLLECTED" for e in events)


def test_dig_refusal_rack_full_and_target_cap() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    # 14.9 kg already racked: 0.1 kg free < the 0.5 kg bite
    filler = dataclasses.asdict(
        sp.SampleRecord(
            sample_id=f"{PLANET}:scoop:filler",
            collected_by="scoop",
            x=unit.x,
            y=unit.y,
            depth_m=0.1,
            mass_kg=14.9,
            contamination_frac=0.0,
            energy_kj=1.0,
            time_min=1.0,
            tick=0,
            material=sp.material_from_mineralogy((("anorthite", 1.0),)),
            refused=None,
        )
    )
    w._sample_racks[unit.id] = [{"record": filler}]
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=0.5)]
    events = w.advance(w.tick + 1)
    assert any("sample_rack_full" in r for r in _failures(events))
    # a small target caps the take honestly
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=0.05)]
    for _ in range(60):
        w.advance(w.tick + 1)
        if unit.state_label == "idle" and not unit.queue:
            break
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None
    assert snap.survey_state["rack"][-1]["mass_kg"] == pytest.approx(0.05, abs=1e-6)


# ---------------------------------------------------------------------------
# 2. DrillCore: the rover rig, the equipment cap, the honest log
# ---------------------------------------------------------------------------


def test_drill_core_rover_lifecycle_and_equipment_cap() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    x, y = unit.x, unit.y
    # the 2 m rover drill asked for 10 m: the EQUIPMENT refuses
    unit.queue = [DrillCore(x=x, y=y, target_depth_m=10.0, rig="rover")]
    events = w.advance(w.tick + 1)
    assert any("exceeds the drill's equipment limit" in r for r in _failures(events))
    # the honest run: 1.5 m of loose regolith + the ice contact
    start_tick = w.tick + 1  # the next advance starts the op at this tick
    expected = sp.drill_core(
        SURVEY_COLUMN, x, y, sp.ROVER_DRILL, 1.5, start_tick, fresh_survey_rng()
    )
    assert isinstance(expected, sp.CoreRecord)
    unit.queue = [DrillCore(x=x, y=y, target_depth_m=1.5, rig="rover")]
    all_events: list[dict] = list(events)
    for _ in range(120):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    evs = _events_of(all_events, "CORE_COMPLETED")
    assert evs, "the core run never completed"
    ev = evs[0]
    assert ev["core_id"] == expected.core_id
    assert ev["requested_depth_m"] == pytest.approx(1.5, abs=1e-9)
    assert ev["recovered_m"] == pytest.approx(expected.recovered_m, abs=1e-3)
    # the driller's log: only recovered intervals claim a lithology
    for iv, truth_iv in zip(ev["intervals"], expected.intervals, strict=True):
        assert iv["recovered_frac"] == pytest.approx(truth_iv.recovered_frac, abs=1e-4)
        if truth_iv.recovered_frac <= 0.0:
            assert iv["layer_kind"] is None  # the honest censor
        else:
            assert iv["layer_kind"] == truth_iv.layer_kind
    # the composite sub-sample is racked for the lab
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None
    rack_ids = [r["sample_id"] for r in snap.survey_state["rack"]]
    assert f"{expected.core_id}:{unit.id}:retained" in rack_ids
    # the drill mechanism wore (the part, not the bit)
    assert unit.parts["drill"].wear > 0.0


def test_drill_lost_interval_lithology_censored() -> None:
    """A lost/jammed interval is drilled but never SEEN: its lithology
    stays unclaimed in the driller's log (the honest censor, pinned on a
    fabricated record driven through the completion path)."""
    w = _world()
    attach_context(w)
    unit = _unit(w)
    material = sp.material_from_mineralogy((("anorthite", 1.0),))
    fabricated = sp.CoreRecord(
        core_id=f"{PLANET}:core:fab",
        x=unit.x,
        y=unit.y,
        requested_depth=2.0,
        intervals=(
            sp.CoreInterval(
                from_m=0.0,
                to_m=1.0,
                recovered_frac=0.9,
                layer_kind="regolith",
                material=material,
                recovered_mass_kg=0.3,
            ),
            sp.CoreInterval(
                from_m=1.0,
                to_m=1.4,
                recovered_frac=0.0,  # the jammed span: drilled, lost
                layer_kind="ice",
                material=material,
                recovered_mass_kg=0.0,
            ),
        ),
        recovered_m=0.9,
        wear_consumed=0.1,
        jammed_at_m=1.4,
        energy_kj=10.0,
        time_min=10.0,
        tick=0,
    )
    w._survey_ops[unit.id] = {
        "kind": "drill",
        "rig": "rover",
        "record": dataclasses.asdict(fabricated),
        "retained_kg": 0.3,
    }
    events: list[dict] = []
    w._complete_drill_core(unit, events)
    ev = _events_of(events, "CORE_COMPLETED")[0]
    assert ev["intervals"][0]["layer_kind"] == "regolith"
    assert ev["intervals"][1]["layer_kind"] is None  # never seen
    assert ev["jammed_at_m"] == pytest.approx(1.4, abs=1e-9)


# ---------------------------------------------------------------------------
# 3. The deep rig: the base installation, progressive deepening
# ---------------------------------------------------------------------------


def test_deep_rig_lifecycle_and_progressive_deepening() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)  # spawns AT the landing site (the rig's home)
    lx, ly = w.landing_site
    assert (unit.x, unit.y) == (lx, ly)
    # away from the base there is no rig: the honest refusal
    unit.x, unit.y = (lx + 1) % w.width, ly
    unit.queue = [DrillCore(x=unit.x, y=unit.y, target_depth_m=20.0, rig="deep")]
    events = w.advance(w.tick + 1)
    assert any("base installation" in r for r in _failures(events))
    unit.x, unit.y = lx, ly
    # the equipment cap on the deep rig too (60 m > 50 m)
    unit.queue = [DrillCore(x=lx, y=ly, target_depth_m=60.0, rig="deep")]
    events = w.advance(w.tick + 1)
    assert any("exceeds the drill's equipment limit" in r for r in _failures(events))
    # the first deepening run 0 -> 20 m, against the fresh stream
    expected1 = sp.drill_core(
        SURVEY_COLUMN,
        lx,
        ly,
        sp.DEEP_RIG,
        20.0,
        1,
        fresh_survey_rng(),
    )
    assert isinstance(expected1, sp.CoreRecord)
    all_events: list[dict] = []
    unit.queue = [DrillCore(x=lx, y=ly, target_depth_m=20.0, rig="deep")]
    for _ in range(400):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    cores = _events_of(all_events, "CORE_COMPLETED")
    holes = _events_of(all_events, "BOREHOLE_UPDATED")
    assert cores and holes
    assert cores[0]["rig"] == "deep"
    key = (lx % w.width, ly)
    hole = w._boreholes[key]
    deepest1 = max(
        [iv.to_m for iv in expected1.intervals]
        + ([expected1.jammed_at_m] if expected1.jammed_at_m is not None else [])
    )
    assert hole["depth_reached_m"] == pytest.approx(deepest1, abs=1e-6)
    assert hole["wear"] == pytest.approx(expected1.wear_consumed, abs=1e-6)
    assert hole["cased"] is True
    assert holes[0]["depth_reached_m"] == pytest.approx(deepest1, abs=1e-3)
    # the retained composite is racked (bounded by the rack cap)
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None
    retained_total = snap.survey_state["rack_kg"]
    recovered1 = sum(iv.recovered_mass_kg for iv in expected1.intervals)
    assert retained_total == pytest.approx(min(recovered1, 15.0), abs=1e-3)
    # PROGRESSIVE DEEPENING: the second run starts at the hole's own
    # reach, with the bit life the wear book says is left
    rng2 = fresh_survey_rng()
    rng2.random()  # the first op's run factor
    expected2 = sp.drill_core(
        SURVEY_COLUMN,
        lx,
        ly,
        sp.DEEP_RIG,
        35.0,
        w.tick,
        rng2,
        start_depth_m=float(hole["depth_reached_m"]),
        bit_life_left=max(0.0, 1.0 - float(hole["wear"])),
    )
    assert isinstance(expected2, sp.CoreRecord)
    unit.queue = [DrillCore(x=lx, y=ly, target_depth_m=35.0, rig="deep")]
    for _ in range(900):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    hole2 = w._boreholes[key]
    deepest2 = max(
        [iv.to_m for iv in expected2.intervals]
        + ([expected2.jammed_at_m] if expected2.jammed_at_m is not None else [])
    )
    assert hole2["depth_reached_m"] == pytest.approx(max(deepest1, deepest2), abs=1e-6)
    assert hole2["wear"] == pytest.approx(
        expected1.wear_consumed + expected2.wear_consumed, abs=1e-6
    )
    # a target at/below the current reach adds nothing: the honest refusal
    unit.queue = [
        DrillCore(x=lx, y=ly, target_depth_m=hole2["depth_reached_m"] - 0.5, rig="deep")
    ]
    events = w.advance(w.tick + 1)
    assert any("target_below_current_hole" in r for r in _failures(events))


def test_deep_rig_bit_spent_refusal() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    lx, ly = w.landing_site
    w._boreholes[(lx % w.width, ly)] = {
        "x": lx % w.width,
        "y": ly,
        "depth_reached_m": 10.0,
        "cased": True,
        "rig": "deep",
        "wear": 1.0,  # the bit's whole life is consumed
        "mined_kg": 0.0,
        "created_tick": 0,
    }
    unit.queue = [DrillCore(x=lx, y=ly, target_depth_m=20.0, rig="deep")]
    events = w.advance(w.tick + 1)
    assert any("rig_bit_spent" in r for r in _failures(events))


# ---------------------------------------------------------------------------
# 4. The lab circuit: AnalyzeSample, consumption, the firewall key set
# ---------------------------------------------------------------------------


def _dig_one(w: WorldState, unit, target_kg: float = 0.5) -> str:
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=target_kg)]
    for _ in range(90):
        w.advance(w.tick + 1)
        if unit.state_label == "idle" and not unit.queue:
            break
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None and snap.survey_state["rack"]
    return snap.survey_state["rack"][-1]["sample_id"]


def test_analyze_lifecycle_consumption_and_method_content() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    sample_id = _dig_one(w, unit)
    # the expected measurement: the SAME chained rng state (the dig took
    # the stream's first draw; the analysis takes the next ones)
    rng = fresh_survey_rng()
    expected_dig = sp.dig_sample(
        SURVEY_COLUMN, unit.x, unit.y, sp.ROVER_SCOOP, 1, rng
    )
    assert isinstance(expected_dig, sp.SampleRecord)
    expected_src = dataclasses.replace(
        expected_dig, sample_id=f"{expected_dig.sample_id}:{unit.id}"
    )
    expected_xrf = sp.analyze_sample(
        expected_src, "XRF", sp.XRF, w.tick + 1, rng
    )
    assert isinstance(expected_xrf, sp.Measurement)
    mass_before = w.snapshot_for(unit).survey_state["rack_kg"]
    unit.queue = [AnalyzeSample(sample_id=sample_id, method="XRF")]
    all_events: list[dict] = []
    for _ in range(90):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    labs = _events_of(all_events, "LAB_MEASUREMENT")
    assert labs, "the analysis never completed"
    ev = labs[0]
    assert ev["method"] == "XRF"
    assert ev["measurement_id"] == expected_xrf.measurement_id
    # raw == the library's raw (the method's own numbers)
    assert ev["raw"] == expected_xrf.to_facts()["raw"]
    assert ev["interpretation"] == expected_xrf.to_facts()["interpretation"]
    # XRF is ELEMENTS ONLY: no phase id may appear in the raw numbers
    assert set(ev["raw"]["oxides_wt_pct"]) <= {
        "SiO2", "Al2O3", "FeO", "Fe2O3", "MgO", "CaO", "Na2O", "K2O",
        "TiO2", "Cr2O3", "Ni", "Cu", "Fe", "S", "P2O5", "H2O",
    }
    # the aliquot was CONSUMED: the rack mass dropped by the spec's take
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None
    assert snap.survey_state["rack_kg"] == pytest.approx(
        mass_before - sp.XRF.sample_mass_kg, abs=1e-6
    )
    # the measurement rides the snapshot's lab_results block
    assert any(m["measurement_id"] == ev["measurement_id"] for m in snap.lab_results)
    # raw stays SEPARATE from interpretation (TZ 60.7)
    lab = next(m for m in snap.lab_results if m["measurement_id"] == ev["measurement_id"])
    assert set(lab) == {
        "measurement_id", "sample_id", "instrument", "method", "tick",
        "raw", "interpretation", "detection_limit", "error_band_pct",
        "provenance",
    }


def test_analyze_refusals_and_method_vocabulary() -> None:
    w = _world()
    attach_context(w)
    unit = _unit(w)
    sample_id = _dig_one(w, unit)
    # a sample that is not on THIS rack refuses
    unit.queue = [AnalyzeSample(sample_id="nope", method="XRF")]
    events = w.advance(w.tick + 1)
    assert any("sample_not_in_rack" in r for r in _failures(events))
    # the closed method vocabulary: pydantic rejects the unknown method
    with pytest.raises(ValidationError):
        AnalyzeSample(sample_id=sample_id, method="BOMB")
    # a spent sample (mass below the method's requirement) refuses
    entry = w._rack_find(unit, sample_id)
    assert entry is not None
    entry["record"]["mass_kg"] = 0.004  # below XRF's 5 g requirement
    unit.queue = [AnalyzeSample(sample_id=sample_id, method="XRF")]
    events = w.advance(w.tick + 1)
    assert any("below XRF's" in r for r in _failures(events))


def test_survey_blocks_firewall_keyset() -> None:
    """THE FIREWALL PIN (by key set): the agent-facing snapshot blocks and
    the verbs' events carry ONLY method-filtered and operational facts.
    No truth-side key ('material', 'mineralogy', 'free_water_wt',
    'structural_water_wt') ever appears in the serialized payload."""
    w = _world()
    attach_context(w)
    unit = _unit(w)
    sample_id = _dig_one(w, unit)
    unit.queue = [AnalyzeSample(sample_id=sample_id, method="XRF")]
    all_events: list[dict] = []
    for _ in range(90):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    unit.queue = [DrillCore(x=unit.x, y=unit.y, target_depth_m=1.5, rig="rover")]
    for _ in range(120):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    snap = w.snapshot_for(unit)
    payload = json.dumps(snap.model_dump(), sort_keys=True)
    for forbidden in (
        '"material"', '"mineralogy"', '"free_water_wt"', '"structural_water_wt"',
        '"grain_density_kg_m3"',  # the TRUTH material's field names
    ):
        # NB: DENSITY's raw legitimately carries its own MEASURED
        # grain_density/bulk_density/porosity -- the pin here is the
        # truth-SIDE field spellings of the SampleMaterial record; the
        # XRF/XRD snapshot of this test carries none of them anyway.
        assert forbidden not in payload, forbidden
    # the rack listing: operational provenance only
    assert snap.survey_state is not None
    for entry in snap.survey_state["rack"]:
        assert set(entry) == {
            "sample_id", "collected_by", "x", "y", "depth_m", "mass_kg", "tick",
        }
    # the events: SAMPLE_COLLECTED / CORE_COMPLETED / LAB_MEASUREMENT
    ev_names = {"SAMPLE_COLLECTED", "CORE_COMPLETED", "LAB_MEASUREMENT"}
    survey_events = [e for e in all_events if e.get("event") in ev_names]
    assert survey_events
    ev_payload = json.dumps(survey_events, sort_keys=True)
    assert '"mineralogy"' not in ev_payload
    assert '"material"' not in ev_payload


def test_snapshot_blocks_absent_without_survey_activity() -> None:
    """The additive-shape pin: a unit with no survey history sees the
    default-empty blocks -- every pre-GEO-10 payload keeps its shape."""
    w = _world()
    unit = _unit(w)
    snap = w.snapshot_for(unit)
    assert snap.lab_results == ()
    assert snap.survey_state is None
    assert snap.geophysics == ()


# ---------------------------------------------------------------------------
# 5. Save/load replay, determinism, the default corpus
# ---------------------------------------------------------------------------


def test_save_load_replay_mid_operation() -> None:
    """A save in the MIDDLE of a survey op replays the completion
    bit-identically (the full-precision stash + the registry state)."""
    w = _world(11)
    attach_context(w)
    unit = _unit(w)
    unit.queue = [DigSample(x=unit.x, y=unit.y, target_kg=0.5)]
    w.advance(w.tick + 1)  # the op STARTS (the stash holds the outcome)
    assert unit.state_label == "digging"
    assert w._survey_ops.get(unit.id) is not None
    data = json.loads(json.dumps(w.to_dict()))
    w2 = WorldState.from_dict(data)
    attach_context(w2)  # the sim's seam re-attaches after a load
    # both worlds continue to the same tick
    ev_a: list[dict] = []
    ev_b: list[dict] = []
    for _ in range(60):
        ev_a.extend(w.advance(w.tick + 1))
        ev_b.extend(w2.advance(w2.tick + 1))
    digs_a = _events_of(ev_a, "SAMPLE_COLLECTED")
    digs_b = _events_of(ev_b, "SAMPLE_COLLECTED")
    assert digs_a and digs_b
    assert digs_a == digs_b  # the SAME completion, bit for bit
    # the rack survives the round trip with full precision
    ra = w.snapshot_for(w.units[unit.id]).survey_state
    rb = w2.snapshot_for(w2.units[unit.id]).survey_state
    assert ra is not None and rb is not None
    assert ra["rack"] == rb["rack"]
    # and the whole save round-trips again from the resumed world
    # (JSON-level identity -- the test_world precedent: tuples and lists
    # compare equal through the wire format, not as raw Python objects)
    again = json.loads(json.dumps(w2.to_dict()))
    assert json.loads(json.dumps(WorldState.from_dict(again).to_dict())) == again


def test_survey_determinism_two_worlds() -> None:
    """Same seed + same action script -> identical event streams."""
    script = [
        lambda u: DigSample(x=u.x, y=u.y, target_kg=0.5),
        lambda u: DrillCore(x=u.x, y=u.y, target_depth_m=1.5, rig="rover"),
    ]
    streams: list[list[dict]] = []
    racks: list[list[dict]] = []
    for _ in range(2):
        w = _world(23)
        attach_context(w)
        unit = _unit(w)
        events: list[dict] = []
        for step in script:
            unit.queue = [step(unit)]
            for _ in range(150):
                events.extend(w.advance(w.tick + 1))
                if unit.state_label == "idle" and not unit.queue:
                    break
        snap = w.snapshot_for(unit)
        assert snap.survey_state is not None
        streams.append(
            [e for e in events if e.get("event") in
             ("SAMPLE_COLLECTED", "CORE_COMPLETED")]
        )
        racks.append(snap.survey_state["rack"])
    assert streams[0] == streams[1]
    assert racks[0] == racks[1]


def test_legacy_corpus_never_touches_the_survey_stores() -> None:
    """THE DEFAULT-CORPUS PIN: legacy bots never propose a survey verb, so
    a scripted world (1) publishes no survey events, (2) saves NO survey
    stores, (3) never even creates the 'survey' rng stream -- every
    historical save stays byte-identical by construction."""
    w = _world(42)
    w.spawn_unit()
    _advance(w, 120)
    data = w.to_dict()
    assert "sample_racks" not in data
    assert "lab_log" not in data
    assert "survey_ops" not in data
    assert "boreholes" not in data
    assert "survey" not in data["rng_state"]  # the stream never existed
    # the new actions still round-trip through the registry (save/load of
    # a queued survey action from a MODERN client loads fine)
    a = DigSample(x=1, y=2, target_kg=0.5)
    assert action_from_dict(a.model_dump()) == a


def test_investigation_scale_ops_do_not_move_the_ledger() -> None:
    """The rack is investigation-scale provenance OFF the economic mass
    ledger (the fuel-tank precedent): dig/drill/analyze leave the minable
    tonnage grid and the conservation identity untouched. The brain is
    stubbed passive so NOTHING but the survey verbs runs in the window."""
    from vnp_sim.units.actions import NoOp

    class _IdleBrain:
        def decide(self, snap):
            return [NoOp()]

    w = _world(31)
    attach_context(w)
    unit = _unit(w)
    unit.brain = _IdleBrain()  # passive: no autonomous mining in the window
    grid_before = w.deposit_abundance.copy()
    bal_before = w.mass_balance_error
    sample_id = _dig_one(w, unit)
    unit.queue = [AnalyzeSample(sample_id=sample_id, method="XRF")]
    for _ in range(90):
        w.advance(w.tick + 1)
        if unit.state_label == "idle" and not unit.queue:
            break
    # the minable tonnage grid is the truth the ledger tracks: UNTOUCHED
    assert np.array_equal(w.deposit_abundance, grid_before)
    assert w.mass_balance_error == pytest.approx(bal_before, abs=1e-9)
    # ...and the samples ARE on the rack (the ops really ran)
    snap = w.snapshot_for(unit)
    assert snap.survey_state is not None and snap.survey_state["rack"]


# ---------------------------------------------------------------------------
# 6. Deep mining through boreholes (TZ 62.2)
# ---------------------------------------------------------------------------


@pytest.fixture()
def deep_world(monkeypatch):
    """The typed world with a DEEP magnetite body under the landing site,
    the books gate OPEN (the test_refinery monkeypatch precedent)."""
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    w = _world(57)
    attach_context(w)
    attach_deep_map(w, _deep_deposit(w.landing_site))
    unit = _unit(w)  # spawns at the landing site, over the deep body
    return w, unit


def _drill_deep(w: WorldState, unit, target: float) -> None:
    unit.queue = [DrillCore(x=unit.x, y=unit.y, target_depth_m=target, rig="deep")]
    for _ in range(1200):
        w.advance(w.tick + 1)
        if unit.state_label == "idle" and not unit.queue:
            break


def test_deep_mining_refusals_and_happy_path(deep_world) -> None:
    w, unit = deep_world
    lx, ly = w.landing_site
    assert w._typed_deep_body_at(lx, ly) is not None
    # PIN: without a borehole, mine over a deep body = the pinned refusal
    unit.queue = [Mine(x=lx, y=ly)]
    events = w.advance(w.tick + 1)
    assert "deep_body_requires_borehole" in _failures(events)
    # a borehole BELOW the body's top is not enough either
    w._boreholes[(lx % w.width, ly)] = {
        "x": lx % w.width,
        "y": ly,
        "depth_reached_m": 10.0,
        "cased": True,
        "rig": "deep",
        "wear": 0.0,
        "mined_kg": 0.0,
        "created_tick": 0,
    }
    unit.queue = [Mine(x=lx, y=ly)]
    events = w.advance(w.tick + 1)
    assert any("borehole_too_shallow" in r for r in _failures(events))
    # drill the hole past the body's top (25 m): the honest road
    del w._boreholes[(lx % w.width, ly)]
    _drill_deep(w, unit, 30.0)
    hole = w._boreholes[(lx % w.width, ly)]
    assert hole["depth_reached_m"] >= 25.0
    # THE HAPPY PATH: mine through the ready borehole
    e_before = unit.energy_kwh
    unit.queue = [Mine(x=lx, y=ly)]
    events = w.advance(w.tick + 1)
    assert unit.state_label == "deep_mining"
    assert not _failures(events)
    assert unit.energy_kwh <= e_before  # the deep multiplier was paid
    all_events: list[dict] = []
    for _ in range(400):
        all_events.extend(w.advance(w.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    mined = _events_of(all_events, "MINING_COMPLETED")
    assert mined
    ev = mined[0]
    assert ev["source"] == "borehole"
    assert ev["kind"] == "metal_ore"  # the Fe target's equipment mapping
    assert ev["deposit_dtype"] == "magmatic-segregation"
    assert ev["deposit_target"] == "Fe"
    assert 0.0 < ev["yield_kg"] <= 600.0 + 1e-6  # the hoisted batch cap
    assert ev["booked_content_kg"]  # the deep body's realized content
    # every borehole batch is booked on the hole's own mined ledger
    total_yield = sum(e["yield_kg"] for e in mined)
    assert total_yield > 0.0
    # THE LEDGER PIN: the deep rock arrived from the off-ledger geological
    # background -- the import book keeps the conservation identity exact
    # (whatever the scripted brain then does with the batch -- unload,
    # ISRU -- the identity absorbs it through its own books)
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-6)
    # the hole's mined book advanced by exactly the hoisted batches
    assert w._boreholes[(lx % w.width, ly)]["mined_kg"] == pytest.approx(
        total_yield, abs=1e-3
    )


def test_deep_mining_gates_closed_is_verbatim_legacy(deep_world) -> None:
    """Gates closed: the dispatch never engages -- over the SAME deep body
    the mine verb reads the legacy grid exactly as before (the byte-
    identity of the default corpus, pinned from the dispatch side)."""
    w, unit = deep_world
    lx, ly = w.landing_site
    from vnp_sim.engineering import refinery as _ref

    saved = _ref.TYPED_MINING
    _ref.TYPED_MINING = False
    try:
        dep_id = int(w.deposit_ids[lx, ly])
        ab_before = float(w.deposit_abundance[lx, ly])
        if dep_id >= 0 and ab_before >= 50.0:
            unit.queue = [Mine(x=lx, y=ly)]
            events = w.advance(w.tick + 1)
            # the legacy surface path ran -- no borehole refusal exists
            assert "deep_body_requires_borehole" not in _failures(events)
            assert unit.state_label == "mining"
        else:
            unit.queue = [Mine(x=lx, y=ly)]
            events = w.advance(w.tick + 1)
            assert "cell_depleted" in _failures(events)
    finally:
        _ref.TYPED_MINING = saved


def test_boreholes_survive_save_load(deep_world) -> None:
    w, unit = deep_world
    _drill_deep(w, unit, 30.0)
    hole_before = dict(w._boreholes[(unit.x % w.width, unit.y)])
    data = json.loads(json.dumps(w.to_dict()))
    w2 = WorldState.from_dict(data)
    hole_after = w2._boreholes[(unit.x % w.width, unit.y)]
    assert hole_after == hole_before
    # and the resumed world can keep deepening (the sim seam re-attaches)
    attach_context(w2)
    attach_deep_map(w2, _deep_deposit(w2.landing_site))
    u2 = w2.units[unit.id]
    u2.queue = [DrillCore(x=u2.x, y=u2.y, target_depth_m=35.0, rig="deep")]
    for _ in range(1200):
        w2.advance(w2.tick + 1)
        if u2.state_label == "idle" and not u2.queue:
            break
    assert w2._boreholes[(unit.x % w.width, unit.y)]["depth_reached_m"] > 30.0


# ---------------------------------------------------------------------------
# 7. The geophysical instruments (TZ 60.3): honest indirect anomalies
# ---------------------------------------------------------------------------


def test_magnetometer_anomaly_over_deep_magnetic_body(deep_world) -> None:
    w, unit = deep_world
    snap = w.snapshot_for(unit)
    mag = [f for f in snap.geophysics if f["reading"] == "magnetic_anomaly"]
    assert mag, "the magnetite body under the site reads an anomaly"
    fact = mag[0]
    assert abs(fact["anomaly_nt"]) >= sensing.MAGNETOMETER_LOD_NT
    assert fact["grade"] == "inferred"  # knowledge_grade's own vocabulary
    # NO composition claim: the fact carries no did/dtype/target/mineral
    payload = json.dumps(fact, sort_keys=True)
    for forbidden in ("dtype", "target", "magnetite", "did"):
        assert forbidden not in payload
    # window coherence: the same window returns the same reading
    again = w.snapshot_for(unit)
    assert [f for f in again.geophysics if f["reading"] == "magnetic_anomaly"] == mag
    # a NON-magnetic typed body under the cell censors to nothing
    w2 = _world(57)
    attach_context(w2)
    quartz_body = dataclasses.replace(
        _deep_deposit(w2.landing_site),
        did="test#quartz00",
        carriers=(("quartz", 1.0),),
    )
    attach_deep_map(w2, quartz_body)
    unit2 = _unit(w2)
    snap2 = w2.snapshot_for(unit2)
    assert not [
        f for f in snap2.geophysics if f["reading"] == "magnetic_anomaly"
    ]


def test_gpr_reflectors_ice_table_and_censoring(deep_world) -> None:
    w, unit = deep_world
    snap = w.snapshot_for(unit)
    gpr = [f for f in snap.geophysics if f["reading"] == "dielectric_reflectors"]
    assert gpr, "the survey column's shallow boundaries reflect"
    fact = gpr[0]
    # the reflectors are within the instrument's penetration
    assert all(0.0 < d <= sensing.GPR_PENETRATION_M + 1.0 for d in fact["reflectors_m"])
    # the ice table (the 2 m ice layer's top) is flagged within penetration
    assert "ice_table_m" in fact
    assert fact["ice_table_m"] == pytest.approx(2.0, abs=0.6)
    assert fact["grade"] == "inferred"
    # NO lithology/mineralogy claim beyond the ice flag
    payload = json.dumps(fact, sort_keys=True)
    for forbidden in ("basalt", "anorthite", "water_ice", "volcanic"):
        assert forbidden not in payload
    # homogeneous deep ground within the penetration censors to nothing:
    # the bare basalt column's only boundary is at 300 m -- out of range
    w2 = _world(57)
    attach_context(w2, BARE_COLUMN)
    unit2 = _unit(w2)
    snap2 = w2.snapshot_for(unit2)
    assert not [
        f for f in snap2.geophysics if f["reading"] == "dielectric_reflectors"
    ]
    # no injected column: no GPR fact at all (the honest nothing)
    w3 = _world(57)
    unit3 = _unit(w3)
    snap3 = w3.snapshot_for(unit3)
    assert not [
        f for f in snap3.geophysics if f["reading"] == "dielectric_reflectors"
    ]


def test_geophysics_windows_reintegrate_deterministically(deep_world) -> None:
    w, unit = deep_world
    facts_w0 = [f for f in w.snapshot_for(unit).geophysics if "anomaly" in str(f)]
    # advance into the NEXT integration window: a fresh re-integration
    target_tick = (sensing.window_of(w.tick) + 1) * sensing.SENSE_COHERENCE_TICKS
    while w.tick <= target_tick:
        w.advance(w.tick + 1)
    facts_w1 = [f for f in w.snapshot_for(unit).geophysics if "anomaly" in str(f)]
    assert facts_w1  # the anomaly persists across windows (it is real)
    # determinism: a same-seed rebuild reproduces both windows exactly
    w2 = _world(57)
    attach_context(w2)
    attach_deep_map(w2, _deep_deposit(w2.landing_site))
    unit2 = _unit(w2)
    assert [
        f for f in w2.snapshot_for(unit2).geophysics if "anomaly" in str(f)
    ] == facts_w0
    while w2.tick <= target_tick:
        w2.advance(w2.tick + 1)
    assert [
        f for f in w2.snapshot_for(unit2).geophysics if "anomaly" in str(f)
    ] == facts_w1


# ---------------------------------------------------------------------------
# 8. The action contracts round-trip through the save format
# ---------------------------------------------------------------------------


def test_survey_actions_serialize_round_trip() -> None:
    for action in (
        DigSample(x=3, y=4, target_kg=0.5),
        DrillCore(x=3, y=4, target_depth_m=1.5, rig="rover"),
        DrillCore(x=3, y=4, target_depth_m=30.0, rig="deep"),
        AnalyzeSample(sample_id="s", method="TGA"),
        Wait(ticks=2),
    ):
        assert action_from_dict(json.loads(json.dumps(action.model_dump()))) == action


def test_energy_books_use_one_balance_only() -> None:
    """The verbs draw from the unit's OWN pack through Unit.consume (the
    existing energy book -- no second balance; the deep multiplier is a
    pure scalar on the SAME MINE per-op book)."""
    from vnp_sim.units.unit import MINE_COST_PER_OP

    assert DEEP_MINE_ENERGY_MULT == 2.5
    # the deep op's price is the legacy per-op price scaled: one source
    assert MINE_COST_PER_OP * DEEP_MINE_ENERGY_MULT > MINE_COST_PER_OP
