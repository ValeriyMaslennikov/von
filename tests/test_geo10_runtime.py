"""GEO-10 slice 2 pins: the survey-operations RUNTIME (TZ-PLANETARY-
GEOLOGY PART XX section 60; the state.py verbs over world/sampling.py).

The library (tests/test_sampling.py) already pins the pure physics of
dig/drill/analyze. These pins hold the RUNTIME contract:

* legacy byte-identity: a scripted-brain corpus run never fires the new
  verbs, the save carries none of the new books, and an old-style save
  (the dict without the new keys) loads with the honest defaults and
  replays identically -- the strongest practical identity fence;
* every verb's honest refusals: adjacency, no subsurface, broken part,
  the drill's EQUIPMENT depth cap (both the runtime refusal and the
  library's own cap), the exhausted/depleted sample, the full rack;
* the books: energy-out exact through the two-world differential (the
  op's draw equals the record's energy, all environmental drains
  cancel), manipulator/drill wear from the library's own models, the
  curated-geology mass books closing the ledger to 0.0 exactly;
* the honest events: SURVEY_DONE / SAMPLE_TAKEN / CORE_RECOVERED /
  GPR_SCANNED / ANALYSIS_DONE with the library's to_facts() payloads;
  a jammed core loses its intervals visibly; a mid-op brownout fails
  the op with nothing curated;
* beliefs: the measurement facts reach the belief store as revisable
  per-site records (method-dependent information content -- XRF never
  phases, XRD never elements, TGA names temperatures only);
* GPR: the deep-body anomaly echo whose depth estimate sits inside the
  honest velocity-model band, with NO composition anywhere in the
  facts (TZ 60.3's indirect-anomaly clause);
* save/load: the curated store, the consumed-aliquot book, the in-
  flight op ticket and the belief facts all survive the roundtrip; the
  subsurface truth attach NEVER rides the save.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.actions import (
    Analyze,
    Dig,
    Drill,
    GprScan,
    Survey,
    Wait,
)
from vnp_sim.units.unit import IDLE_DRAIN_PER_TICK
from vnp_sim.universe.sim import SimState
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import sampling as sp
from vnp_sim.world.state import DIG_MANIP_WEAR, SAMPLE_STORE_CAP_KG, WorldState
from vnp_sim.world.subsurface import (
    CLASS_C,
    LayerUncertainty,
    StratigraphicLayer,
    SubsurfaceColumn,
    SubsurfaceModel,
)

NEW_EVENTS = (
    "SURVEY_DONE",
    "SAMPLE_TAKEN",
    "CORE_RECOVERED",
    "GPR_SCANNED",
    "ANALYSIS_DONE",
)
NEW_WORLD_KEYS = ("curated_geology_kg", "lab_consumed_kg")
NEW_UNIT_KEYS = ("samples", "geo_job")
NEW_BELIEF_KEYS = ("geo_facts",)


@pytest.fixture(autouse=True)
def _real_universe(monkeypatch):
    """Clear the battery's VON_SOLAR_LEGACY default (the test_geo8_truth
    precedent): the seeded-world pins measure the REAL measured bodies."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


@pytest.fixture(scope="module")
def ceres():
    """The real measured seeded universe (seed 42): one sim,
    module-scoped (the test_sampling `mars` fixture pattern -- the module
    scope instantiates before any function-scoped fixture, so the legacy
    default is cleared with the fixture's OWN MonkeyPatch)."""
    mp = pytest.MonkeyPatch()
    mp.delenv("VON_SOLAR_LEGACY", raising=False)
    mp.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)
    try:
        yield SimState.create(seed=42)
    finally:
        mp.undo()


# ---------------- the synthetic truth (the test_sampling style) ----------------

_MOD = (("anorthite", 0.5), ("diopside", 0.3), ("forsterite", 0.2))
_ICY = (
    ("water_ice", 0.2),
    ("montmorillonite", 0.3),
    ("antigorite", 0.3),
    ("quartz", 0.2),
)


def make_layer(
    name: str,
    kind: str,
    top_m: float,
    bottom_m: float,
    *,
    strength_mpa: float | None,
    porosity: float | None,
    mineralogy: tuple[tuple[str, float], ...] = _MOD,
    volatile_wt: float = 0.0,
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
        volatile_wt=volatile_wt,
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


#: The standard 3-layer stack: loose dry regolith over weak sedimentary
#: rock over strong volcanic rock (the dig/drill/survey/GPR paths all
#: exercise distinct physics through it).
GEO_COLUMN = make_column(
    "p-geo",
    (
        make_layer("soil", "regolith", 0.0, 1.2, strength_mpa=None, porosity=0.4),
        make_layer(
            "sediment", "sedimentary", 1.2, 3.0, strength_mpa=20.0, porosity=0.1
        ),
        make_layer(
            "basalt", "volcanic", 3.0, 5.0, strength_mpa=150.0, porosity=0.05
        ),
    ),
)
#: Bare competent basalt from the surface: the scoop's honest refusal.
BARE_COLUMN = make_column(
    "p-bare",
    (make_layer("basalt", "volcanic", 0.0, 5.0, strength_mpa=200.0, porosity=0.05),),
)
#: Hydrated icy cover over rock: the lab methods' distinct information
#: content made real (free water, structural-water carriers).
ICY_COLUMN = make_column(
    "p-icy",
    (
        make_layer(
            "soil", "regolith", 0.0, 1.2, strength_mpa=None,
            porosity=0.4, mineralogy=_ICY,
        ),
        make_layer(
            "sediment", "sedimentary", 1.2, 3.0, strength_mpa=20.0,
            porosity=0.1, mineralogy=_ICY,
        ),
    ),
)
#: Single competent hard-rock layer: the long slow drill (the mid-op
#: energy-depletion pin).
HARD_COLUMN = make_column(
    "p-hard",
    (make_layer("basalt", "volcanic", 0.0, 5.0, strength_mpa=150.0, porosity=0.05),),
)


def make_world(column: SubsurfaceColumn, seed: int = 42) -> WorldState:
    """A legacy-shaped world with ONE synthetic stratigraphic column
    attached (the set_subsurface seam; every cell resolves to province 0)."""
    w = WorldState(RngRegistry(seed))
    w.set_subsurface(
        SubsurfaceModel(planet_id=column.planet_id, columns=(column,)),
        np.zeros((w.width, w.height), dtype=np.int16),
    )
    return w


def place_unit(w: WorldState, x: int = 10, y: int = 10):
    u = w.spawn_unit()
    u.x, u.y = x, y
    return u


def advance_until(
    w: WorldState,
    unit,
    action,
    want: str,
    ticks: int = 2500,
):
    """Queue one action followed by a long wait, advance until ``want``
    fires (or the bound); returns (events, n_ticks_advanced)."""
    unit.queue = [action, Wait(ticks=10**6)]
    out = []
    for _ in range(ticks):
        out.extend(w.advance(w.tick + 1))
        if any(e.get("event") == want for e in out):
            return out, w.tick
    return out, w.tick


def last_event(events, name: str):
    matched = [e for e in events if e.get("event") == name]
    assert matched, f"no {name} in the run's events"
    return matched[-1]


def refusal(events):
    matched = [
        e for e in events
        if e.get("event") == "ACTION_FAILED" and e.get("unit_id")
    ]
    assert matched, "no ACTION_FAILED in the run's events"
    return matched[-1]


# ---------------------------------------------------------------------------
# 1. Legacy byte-identity (the strongest practical fence)
# ---------------------------------------------------------------------------


def test_legacy_corpus_never_fires_the_new_verbs() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    for _ in range(1200):
        events = w.advance(w.tick + 1)
        for e in events:
            assert e.get("event") not in NEW_EVENTS, e
        assert not isinstance(
            u.current, (Survey, Dig, Drill, GprScan, Analyze)
        )
    # the legacy books never moved: no rack, no curated mass, no job
    assert u.samples == {}
    assert u.geo_job is None
    assert u.brain.beliefs.geo_facts == {}
    assert w._curated_geology_kg == 0.0
    assert w._lab_consumed_kg == 0.0
    assert abs(w.mass_balance_error) < 1e-6
    # the save carries NONE of the new keys (a pre-slice byte-identical dict)
    d = json.loads(json.dumps(w.to_dict()))
    for key in NEW_WORLD_KEYS:
        assert key not in d
    for ud in d["units"]:
        for key in NEW_UNIT_KEYS:
            assert key not in ud
        for key in NEW_BELIEF_KEYS:
            assert key not in ud["brain"]["beliefs"]


def test_old_style_save_loads_and_replays_identically() -> None:
    # a run with the new code, saved WITHOUT any of the new keys (the
    # pre-slice save shape): must load with the honest defaults and
    # replay identically to the same seed run straight through.
    w = WorldState(RngRegistry(42))
    w.spawn_unit()
    for _ in range(300):
        w.advance(w.tick + 1)
    d = json.loads(json.dumps(w.to_dict()))
    for key in NEW_WORLD_KEYS:
        d.pop(key, None)
    for ud in d["units"]:
        for key in NEW_UNIT_KEYS:
            ud.pop(key, None)
        for key in NEW_BELIEF_KEYS:
            ud["brain"]["beliefs"].pop(key, None)
    w2 = WorldState.from_dict(json.loads(json.dumps(d)))
    u2 = next(iter(w2.units.values()))
    assert u2.samples == {}
    assert u2.geo_job is None
    assert u2.brain.beliefs.geo_facts == {}
    assert w2._curated_geology_kg == 0.0
    assert w2._lab_consumed_kg == 0.0
    # replay: both worlds continue identically (the RNG state restored)
    for _ in range(100):
        ev1 = w.advance(w.tick + 1)
        ev2 = w2.advance(w2.tick + 1)
        assert [e.get("event") for e in ev1] == [e.get("event") for e in ev2]
        assert [e.get("reason") for e in ev1] == [e.get("reason") for e in ev2]
    assert w.truth_fingerprint() == w2.truth_fingerprint()
    assert abs(w2.mass_balance_error) < 1e-6


# ---------------------------------------------------------------------------
# 2. The survey verb (TZ 60.2)
# ---------------------------------------------------------------------------


def test_survey_fires_contact_grade_facts_and_beliefs() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    events, _ = advance_until(w, u, Survey(x=10, y=10), "SURVEY_DONE")
    ev = last_event(events, "SURVEY_DONE")
    f = ev["facts"]
    assert f["surface_kind"] == "regolith"
    assert f["surface_layer"] == "soil"
    assert f["consolidated"] is False
    assert f["strength_class"] == "granular"
    # the contact's pacing error band: +/-20% of the true 1.2 m base
    assert abs(f["contact_depth_m"] - 1.2) <= 0.24 + 1e-9
    assert f["knowledge"] == "confirmed"  # contact evidence (sensing.py)
    assert "mineralogy" not in f and "oxides_wt_pct" not in f
    # the contact-grade facts reached the belief store (revisable record)
    assert (10, 10) in u.brain.beliefs.geo_facts
    assert u.brain.beliefs.geo_facts[(10, 10)][-1]["survey_id"] == f["survey_id"]
    # the sample rack was not touched by a survey
    assert u.samples == {}


def test_survey_adjacency_refusal() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w, x=10, y=10)
    u.queue = [Survey(x=11, y=10)]
    events = w.advance(w.tick + 1)
    assert refusal(events)["reason"] == "not_on_target"
    assert u.last_result == "not_on_target"


def test_survey_energy_book_exact() -> None:
    # the two-world differential: identical worlds, one runs the survey,
    # the other idles the same ticks -- every environmental drain cancels
    # and the energy-out difference IS the survey's own draw (the record's
    # energy, not the rounded event field).
    w_a = make_world(GEO_COLUMN)
    u_a = place_unit(w_a)
    w_b = make_world(GEO_COLUMN)
    u_b = place_unit(w_b)
    t0 = w_a.tick
    events, _ = advance_until(w_a, u_a, Survey(x=10, y=10), "SURVEY_DONE")
    ev = last_event(events, "SURVEY_DONE")
    n = w_a.tick - t0
    u_b.queue = [Wait(ticks=10**6)]
    for _ in range(n):
        w_b.advance(w_b.tick + 1)
    diff = u_a.energy_out_kwh - u_b.energy_out_kwh
    assert abs(diff - ev["facts"]["energy_kj"] / 3600.0) < 1e-9
    assert abs(ev["kwh"] - ev["facts"]["energy_kj"] / 3600.0) < 1e-6
    assert diff > IDLE_DRAIN_PER_TICK  # the survey really drew energy


# ---------------------------------------------------------------------------
# 3. The dig verb (TZ 60.4)
# ---------------------------------------------------------------------------


def test_dig_happy_path_books_and_event() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    wear_before = u.parts["manipulator"].wear
    events, _ = advance_until(w, u, Dig(x=10, y=10), "SAMPLE_TAKEN")
    ev = last_event(events, "SAMPLE_TAKEN")
    f = ev["facts"]
    assert f["collected_by"] == "scoop"
    assert f["x"] == 10 and f["y"] == 10
    assert 0.0 < f["mass_kg"] <= sp.ROVER_SCOOP.sample_mass_kg
    # the sample landed in the store under its own id
    assert f["sample_id"] in u.samples
    assert u.samples_mass_kg == pytest.approx(f["mass_kg"], abs=1e-9)
    # the curated-geology credit books the take; the ledger closes at 0
    assert w._curated_geology_kg == pytest.approx(f["mass_kg"], abs=1e-9)
    assert abs(w.mass_balance_error) < 1e-9
    # the manipulator wore the dig book (an order below the salvage pull)
    assert u.parts["manipulator"].wear - wear_before == pytest.approx(DIG_MANIP_WEAR)
    # no belief ingest for a physical take (the measurement is the lab's)
    assert u.brain.beliefs.geo_facts == {}


def test_dig_bare_rock_refusal_is_the_library_refusal() -> None:
    w = make_world(BARE_COLUMN)
    u = place_unit(w)
    events, _ = advance_until(w, u, Dig(x=10, y=10), "ACTION_FAILED", ticks=3)
    ev = refusal(events)
    assert ev["reason"] == "scoop_cannot_cut"
    assert "scoop cannot cut" in ev["detail"]
    assert "200.0 MPa" in ev["detail"]  # the library's own honest sentence
    assert u.samples == {}
    assert w._curated_geology_kg == 0.0


def test_dig_energy_book_exact() -> None:
    w_a = make_world(GEO_COLUMN)
    u_a = place_unit(w_a)
    w_b = make_world(GEO_COLUMN)
    u_b = place_unit(w_b)
    t0 = w_a.tick
    events, _ = advance_until(w_a, u_a, Dig(x=10, y=10), "SAMPLE_TAKEN")
    ev = last_event(events, "SAMPLE_TAKEN")
    n = w_a.tick - t0
    u_b.queue = [Wait(ticks=10**6)]
    for _ in range(n):
        w_b.advance(w_b.tick + 1)
    diff = u_a.energy_out_kwh - u_b.energy_out_kwh
    assert abs(diff - ev["facts"]["energy_kj"] / 3600.0) < 1e-9


def test_dig_refuses_when_rack_full() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    # the world seeds the rack to just under the cap (the world owns the
    # store; a dig's nominal bite then cannot fit -- the honest refusal)
    u.samples["rack-stub"] = {
        "sample_id": "rack-stub",
        "collected_by": "scoop",
        "x": 0,
        "y": 0,
        "depth_m": 0.1,
        "mass_kg": SAMPLE_STORE_CAP_KG - sp.ROVER_SCOOP.sample_mass_kg + 0.01,
        "contamination_frac": 0.0,
        "energy_kj": 0.0,
        "time_min": 0.0,
        "tick": 0,
        "material": sp.material_from_mineralogy(_MOD).to_facts(),
        "refused": None,
    }
    u.queue = [Dig(x=10, y=10)]
    events = w.advance(w.tick + 1)
    assert refusal(events)["reason"] == "sample_store_full"


# ---------------------------------------------------------------------------
# 4. The drill verb (TZ 60.5)
# ---------------------------------------------------------------------------


def test_drill_layered_core_recovery() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    wear_before = u.parts["drill"].wear
    events, _ = advance_until(w, u, Drill(x=10, y=10, depth_m=2.0), "CORE_RECOVERED")
    ev = last_event(events, "CORE_RECOVERED")
    f = ev["facts"]
    assert [iv["layer_kind"] for iv in f["intervals"]] == [
        "regolith",
        "sedimentary",
    ]
    assert f["intervals"][0]["from_m"] == 0.0
    assert f["intervals"][0]["to_m"] == pytest.approx(1.2, abs=1e-6)
    assert f["intervals"][1]["to_m"] == pytest.approx(2.0, abs=1e-6)
    for iv in f["intervals"]:
        assert 0.0 < iv["recovered_frac"] <= 1.0
        assert iv["material"]["mineralogy"]  # the truth-side take rides
    assert f["jammed_at_m"] is None
    core_mass = sum(iv["recovered_mass_kg"] for iv in f["intervals"])
    assert core_mass > 0.0
    # the core is curated; the ledger closes; the bit wear is the
    # library's own bit-wear model (granular 0.1x then rock 1.0x per m)
    assert ev["core_id"] in u.samples
    assert w._curated_geology_kg == pytest.approx(core_mass, abs=1e-9)
    assert u.parts["drill"].wear - wear_before == pytest.approx(
        f["wear_consumed"], abs=1e-9
    )
    assert abs(w.mass_balance_error) < 1e-9


def test_drill_depth_cap_refusal_pins_both_caps() -> None:
    # the runtime refusal: the 2 m rover drill asked for 10 m
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    u.queue = [Drill(x=10, y=10, depth_m=10.0)]
    events = w.advance(w.tick + 1)
    ev = refusal(events)
    assert ev["reason"] == "depth_beyond_equipment"
    assert "equipment limit 2.0 m" in ev["detail"]
    assert u.samples == {}
    # the LIBRARY's own cap holds the same line (never a silent clamp)
    rng = RngRegistry(1).get("test")
    out = sp.drill_core(GEO_COLUMN, 10, 10, sp.ROVER_DRILL, 10.0, 0, rng)
    assert isinstance(out, str) and "exceeds the drill's" in out
    # and a zero/negative depth is refused up front
    u.queue = [Drill(x=10, y=10, depth_m=0.0)]
    events = w.advance(w.tick + 1)
    assert refusal(events)["reason"] == "bad_depth"


def test_drill_jam_replays_deterministically() -> None:
    # construct the jam by the ground hash itself: scan x on the porous
    # regolith column for a first interval that jams (deterministic per
    # (planet, x, y, depth) -- the same hole jams identically on replay)
    rng = RngRegistry(7).get("test")
    jam_x = None
    direct = None
    for x in range(400):
        out = sp.drill_core(GEO_COLUMN, x, 10, sp.ROVER_DRILL, 1.0, 0, rng)
        assert not isinstance(out, str)
        if out.jammed_at_m is not None:
            jam_x, direct = x, out
            break
    assert jam_x is not None, "no jam found in the scan band"
    w = make_world(GEO_COLUMN)
    u = place_unit(w, x=jam_x, y=10)
    events, _ = advance_until(w, u, Drill(x=jam_x, y=10, depth_m=1.0), "CORE_RECOVERED")
    ev = last_event(events, "CORE_RECOVERED")
    f = ev["facts"]
    # the runtime reproduces the SAME ground decision (SHA-replayed); the
    # comparison is FACTS-TO-FACTS (the library's own to_facts() rounding
    # applies to both sides -- the object's raw attributes are finer)
    direct_facts = direct.to_facts()
    assert f["jammed_at_m"] == pytest.approx(direct_facts["jammed_at_m"], abs=1e-9)
    assert ev["recovered_m"] == pytest.approx(direct_facts["recovered_m"], abs=1e-9)
    # the jammed run stays visible: drilled-but-lost intervals at 0.0
    assert any(iv["recovered_frac"] == 0.0 for iv in f["intervals"]) or (
        direct.recovered_m == 0.0
    )
    if direct.recovered_m <= 0.0:
        # nothing physically came up: no phantom rack entry
        assert ev["core_id"] not in u.samples
        assert w._curated_geology_kg == 0.0
    # replay identically: a second world jams at exactly the same depth
    w2 = make_world(GEO_COLUMN)
    u2 = place_unit(w2, x=jam_x, y=10)
    events2, _ = advance_until(w2, u2, Drill(x=jam_x, y=10, depth_m=1.0), "CORE_RECOVERED")
    assert last_event(events2, "CORE_RECOVERED")["facts"] == f


def test_drill_energy_depletion_mid_op_fails_honestly() -> None:
    # The op runs INSIDE the night window: the sol's flux is exactly
    # 0.0 for phases 720..1439 (the environment table), so every tick of
    # this drill carries ZERO solar charge and the pack arithmetic below
    # is exact -- a mid-day drain would legitimately be topped back over
    # the draw by the panels and the op would continue.
    w = make_world(HARD_COLUMN)
    for t in range(1, 718):
        w.advance(t)  # the empty world idles into the night window
    u = place_unit(w)
    u.queue = [Drill(x=10, y=10, depth_m=2.0), Wait(ticks=10**6)]
    # 3 ticks in: the op is mid-flight (2 m of 150 MPa rock is a ~1000
    # tick run -- the record's own physics)
    for t in (718, 719, 720):
        w.advance(t)
    assert u.state_label == "drilling"
    assert u.geo_job is not None and u.geo_job["kind"] == "drill"
    spent = u.energy_out_kwh
    draw = float(u.geo_job["kwh_per_tick"])
    # the pack is drained past the op's draw but above the idle-drain
    # floor (the world is the truth owner -- an external load may drain
    # a craft mid-run): the next op tick cannot pay and the run aborts
    u.energy_kwh = IDLE_DRAIN_PER_TICK + 0.5 * draw
    events = w.advance(721)
    ev = refusal(events)
    assert ev["reason"] == "brownout"
    assert u.alive  # an aborted op is a failure, not a death
    assert u.energy_out_kwh >= spent  # the ticks already paid stay paid
    assert u.samples == {}
    assert w._curated_geology_kg == 0.0
    for e in events:
        assert e.get("event") != "CORE_RECOVERED"


# ---------------------------------------------------------------------------
# 5. The analyze verb (TZ 60.6): method-dependent information content
# ---------------------------------------------------------------------------


def _dig_icy_sample(w: WorldState, u) -> str:
    events, _ = advance_until(w, u, Dig(x=10, y=10), "SAMPLE_TAKEN")
    ev = last_event(events, "SAMPLE_TAKEN")
    return ev["sample_id"]


def test_analyze_information_content_is_the_methods() -> None:
    w = make_world(ICY_COLUMN)
    u = place_unit(w)
    sid = _dig_icy_sample(w, u)
    for method in ("XRF", "XRD", "TGA", "MOISTURE", "DENSITY"):
        events, _ = advance_until(
            w, u, Analyze(sample_id=sid, method=method), "ANALYSIS_DONE",
            ticks=1200,
        )
        ev = last_event(events, "ANALYSIS_DONE")
        assert ev["method"] == method
        raw = ev["facts"]["raw"]
        interp = ev["facts"]["interpretation"]
        if method == "XRF":
            # ELEMENTS/oxides only: never a phase id, never a modal list
            assert set(raw) == {"oxides_wt_pct", "censored"}
            assert raw["oxides_wt_pct"]
            assert "phases_wt_pct" not in raw
            assert "mineralogy" not in json.dumps(raw)
        elif method == "XRD":
            # PHASES only: no element quantification
            assert set(raw) == {
                "phases_wt_pct", "censored", "crystalline_reported_total_wt_pct",
            }
            assert "water_ice" in raw["phases_wt_pct"]
            assert "oxides" not in json.dumps(raw)
        elif method == "TGA":
            # water BANDS named by temperature: no element, no phase
            assert set(raw) == {"bands_wt_pct", "censored", "residue_wt_pct"}
            assert "free_lt150C" in raw["bands_wt_pct"]
            assert "structural_100_250C" in raw["bands_wt_pct"]
            assert "montmorillonite" not in json.dumps(raw)
        elif method == "MOISTURE":
            assert set(raw) == {"free_adsorbed_water_wt_pct", "censored"}
        else:
            assert set(raw) == {
                "grain_density_kg_m3", "bulk_density_kg_m3", "porosity",
            }
        assert interp["note"]  # the honest method-limits note rides
    # the belief store holds FIVE distinct revisable records at the site
    records = u.brain.beliefs.geo_facts[(10, 10)]
    assert [r["method"] for r in records] == [
        "XRF", "XRD", "TGA", "MOISTURE", "DENSITY",
    ]
    # every measurement carries provenance with the contact grade
    for r in records:
        assert any(p.startswith("knowledge=") for p in r["provenance"])


def test_analyze_unknown_sample_and_bad_method_refusals() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    u.queue = [Analyze(sample_id="no-such-sample", method="XRF")]
    events = w.advance(w.tick + 1)
    assert refusal(events)["reason"] == "unknown_sample"
    sid = _dig_icy_sample(w, u)
    u.queue = [Analyze(sample_id=sid, method="NMR")]
    events = w.advance(w.tick + 1)
    assert refusal(events)["reason"] == "bad_method"


def test_analyze_consumes_mass_and_ledger_closes() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    sid = _dig_icy_sample(w, u)
    mass0 = u.samples_mass_kg
    events, _ = advance_until(
        w, u, Analyze(sample_id=sid, method="TGA"), "ANALYSIS_DONE"
    )
    assert u.samples_mass_kg == pytest.approx(
        mass0 - sp.TGA.sample_mass_kg, abs=1e-9
    )
    assert w._lab_consumed_kg == pytest.approx(sp.TGA.sample_mass_kg, abs=1e-9)
    assert abs(w.mass_balance_error) < 1e-9
    # the record's own provenance mass is NOT mutated (the consumption is
    # the additive book): the base take stays what the scoop delivered
    assert u.samples[sid]["mass_kg"] == pytest.approx(mass0, abs=1e-9)
    # exhaust the rack: the next method's aliquot no longer fits
    u.samples[sid]["consumed_mass_kg"] = mass0 - sp.XRF.sample_mass_kg + 1e-4
    u.queue = [Analyze(sample_id=sid, method="XRF")]
    events = w.advance(w.tick + 1)
    ev = refusal(events)
    assert ev["reason"] == "sample_exhausted"
    assert "below XRF's" in ev["detail"]


# ---------------------------------------------------------------------------
# 6. The GPR verb (TZ 60.3): echoes, never composition
# ---------------------------------------------------------------------------


def test_gpr_boundaries_are_echoes_never_lithology() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    events, _ = advance_until(w, u, GprScan(x=10, y=10), "GPR_SCANNED")
    ev = last_event(events, "GPR_SCANNED")
    f = ev["facts"]
    assert f["instrument"] == sp.ROVER_GPR.instrument
    assert f["penetration_m"] > 0.0
    # the two boundaries of the 3-layer stack, as echoes: measured
    # two-way time -> the velocity-model depth estimate +/-35%
    assert [b["reflector"] for b in f["boundaries"]]
    for b, true_depth in zip(f["boundaries"], (1.2, 3.0), strict=True):
        lo, hi = b["depth_band_m"]
        assert lo <= true_depth <= hi  # the true contact sits in the band
        assert abs(b["est_depth_m"] - true_depth) <= 0.35 * b["est_depth_m"] + 1e-9
    # NO composition anywhere: no phases, no oxides, no lithology names
    text = json.dumps(f)
    for banned in (
        "mineralogy", "anorthite", "diopside", "forsterite",
        "regolith", "sedimentary", "volcanic",
    ):
        assert banned not in text
    # the scan reached the belief store as a revisable record
    assert u.brain.beliefs.geo_facts[(10, 10)][-1]["scan_id"] == f["scan_id"]


def test_gpr_anomaly_depth_estimate_and_no_composition(ceres):
    """The seeded real Ceres world: a deep typed body under the cell is
    an ECHO at its top depth (within the honest velocity-model band),
    never a composition."""
    surface = ceres.get_surface("sol-ceres")
    tmap = ceres._typed_map_for(ceres.planet("sol-ceres"), surface)
    foot = od.deposit_footprints(tmap, surface.width, surface.height)
    deep = [d for d in tmap.deposits if d.access_class == "deep"]
    assert deep, "the seeded world carries no deep body"
    dep = min(deep, key=lambda d: d.depth_top_m)
    cell = next(c for c, did in foot.items() if did == dep.did)
    assert surface._subsurface is not None  # the sim attached the truth
    u = surface.spawn_unit()
    u.x, u.y = cell
    events, _ = advance_until(surface, u, GprScan(x=cell[0], y=cell[1]), "GPR_SCANNED")
    ev = last_event(events, "GPR_SCANNED")
    f = ev["facts"]
    text = json.dumps(f)
    # NO composition leaks: not the deposit's type, target, carriers or
    # grades -- the echo carries geometry only (TZ 60.3's clause)
    for banned in (
        dep.dtype, dep.target, "carriers", "ore_share", "grade_wt",
        "mineralogy",
    ):
        assert banned not in text
    assert f["anomaly"] is not None, (
        "the shallowest deep body of the seeded world must echo through "
        "Ceres' dry regolith + low-loss ice cover"
    )
    lo, hi = f["anomaly"]["depth_band_m"]
    assert lo <= dep.depth_top_m <= hi  # the true top sits in the band
    est = f["anomaly"]["est_depth_m"]
    assert abs(est - dep.depth_top_m) <= 0.35 * est + 1e-9
    # amplitude decays with depth/attenuation but stands above the floor
    assert f["anomaly"]["echo_amplitude"] > 1e-3


# ---------------------------------------------------------------------------
# 7. The sim seam + the seeded real-world chain
# ---------------------------------------------------------------------------


def test_sim_attach_is_idempotent_pure_data(ceres):
    s1 = ceres.get_surface("sol-ceres")
    s2 = ceres.get_surface("sol-ceres")
    assert s1 is s2
    assert s1._subsurface is not None and s1._subsurface_grid is not None
    assert s1._subsurface is ceres.subsurface_for("sol-ceres")
    # the attach is pure data: it registers NO survey-op stream. The
    # stream check runs on a FRESH body's surface (its own registry):
    # ceres/mars already ran ops for the other pins in this module, so
    # their registries legitimately carry the runtime stream now.
    surveyed = {"sol-ceres", "sol-mars"}
    fresh = [
        p
        for planets in ceres.planets_by_star.values()
        for p in planets
        if p.id not in surveyed
    ]
    assert fresh, "the seeded neighborhood has no third body"
    fs = ceres.get_surface(fresh[0].id)
    assert fs._subsurface is not None  # the attach ran here too
    assert "geo_survey" not in fs._rngs.to_state()
    # the verbs work through the sim-attached truth
    u = s1.spawn_unit()
    u.x, u.y = s1.landing_site
    events, _ = advance_until(s1, u, Survey(x=u.x, y=u.y), "SURVEY_DONE")
    f = last_event(events, "SURVEY_DONE")["facts"]
    assert f["surface_kind"] in {
        "regolith", "megaregolith", "volcanic", "intrusive",
        "sedimentary", "metamorphic", "ice", "hydrated", "crust",
    }


def test_full_chain_on_the_real_mars_world(ceres):
    """Survey -> dig -> analyze -> beliefs, end to end on the seeded
    measured Mars (the runtime twin of the library's chain pin)."""
    surface = ceres.get_surface("sol-mars")
    assert surface._subsurface is not None
    model = surface._subsurface
    # stand on a cell whose column's surface is scoopable regolith
    col = next(
        c for c in model.columns if c.layers[0].kind == "regolith"
    )
    grid = surface._subsurface_grid
    cell = next(
        (x, y)
        for x in range(surface.width)
        for y in range(surface.height)
        if int(grid[x, y]) == col.province_pid
    )
    u = surface.spawn_unit()
    u.x, u.y = cell
    events, _ = advance_until(surface, u, Survey(x=cell[0], y=cell[1]), "SURVEY_DONE")
    assert last_event(events, "SURVEY_DONE")["facts"]["surface_kind"] == "regolith"
    events, _ = advance_until(surface, u, Dig(x=cell[0], y=cell[1]), "SAMPLE_TAKEN")
    sid = last_event(events, "SAMPLE_TAKEN")["sample_id"]
    assert sid in u.samples
    events, _ = advance_until(
        surface, u, Analyze(sample_id=sid, method="XRF"), "ANALYSIS_DONE",
        ticks=300,
    )
    ev = last_event(events, "ANALYSIS_DONE")
    assert set(ev["facts"]["raw"]) == {"oxides_wt_pct", "censored"}
    assert ev["facts"]["raw"]["oxides_wt_pct"]  # Mars regolith reports oxides
    records = u.brain.beliefs.geo_facts[cell]
    assert [r["method"] if "method" in r else "survey" for r in records][-1] == "XRF"
    assert abs(surface.mass_balance_error) < 1e-6


# ---------------------------------------------------------------------------
# 8. Save/load with curated samples (additive; the subsurface never rides)
# ---------------------------------------------------------------------------


def test_save_load_roundtrip_with_curated_samples() -> None:
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    advance_until(w, u, Survey(x=10, y=10), "SURVEY_DONE")
    events, _ = advance_until(w, u, Dig(x=10, y=10), "SAMPLE_TAKEN")
    sid = last_event(events, "SAMPLE_TAKEN")["sample_id"]
    advance_until(w, u, Analyze(sample_id=sid, method="XRF"), "ANALYSIS_DONE")
    d = json.loads(json.dumps(w.to_dict()))
    ud = d["units"][0]
    assert "samples" in ud and sid in ud["samples"]
    assert "curated_geology_kg" in d and "lab_consumed_kg" in d
    assert "geo_facts" in ud["brain"]["beliefs"]
    w2 = WorldState.from_dict(json.loads(json.dumps(d)))
    u2 = w2.units["u-001"]
    # the rack, the consumed book and the belief facts survive
    assert sid in u2.samples
    assert u2.samples_mass_kg == pytest.approx(u.samples_mass_kg, abs=1e-9)
    assert w2._curated_geology_kg == pytest.approx(w._curated_geology_kg, abs=1e-9)
    assert w2._lab_consumed_kg == pytest.approx(w._lab_consumed_kg, abs=1e-9)
    assert u2.brain.beliefs.geo_facts.keys() == u.brain.beliefs.geo_facts.keys()
    # the subsurface truth NEVER rides the save (rebuilt at the next attach)
    assert w2._subsurface is None and w2._subsurface_grid is None
    # the books still close after the resume; then park the unit cleanly
    # (the test owns the world here) so the final analyze starts from a
    # fresh action slot -- advance_until replaces the QUEUE, never an
    # in-flight action, and the scripted brain legitimately keeps the
    # freed slot busy with its own proposals
    u2.queue = [Wait(ticks=15)]
    for _ in range(20):
        w2.advance(w2.tick + 1)
    u2.current = None
    u2.action_ticks_left = 0
    u2.queue = []
    assert abs(w2.mass_balance_error) < 1e-9
    # the resumed lab still analyzes the resumed sample
    events, _ = advance_until(
        w2, u2, Analyze(sample_id=sid, method="XRD"), "ANALYSIS_DONE",
        ticks=1200,
    )
    assert last_event(events, "ANALYSIS_DONE")["facts"]["method"] == "XRD"


def test_mid_op_save_replays_the_run_ticket() -> None:
    # a save taken MID-OP carries the in-flight ticket; the loaded world
    # completes the op with the SAME record the start computed (the run
    # factor replays exactly -- no fresh draw at completion).
    w = make_world(GEO_COLUMN)
    u = place_unit(w)
    u.queue = [Survey(x=10, y=10), Wait(ticks=10**6)]
    for _ in range(10):
        w.advance(w.tick + 1)
    assert u.geo_job is not None
    ticket = dict(u.geo_job)
    d = json.loads(json.dumps(w.to_dict()))
    assert d["units"][0]["geo_job"]["record"] == ticket["record"]
    w2 = WorldState.from_dict(d)
    u2 = w2.units["u-001"]
    assert u2.geo_job == ticket
    events = []
    while not any(e.get("event") == "SURVEY_DONE" for e in events):
        events = w2.advance(w2.tick + 1)
    ev = last_event(events, "SURVEY_DONE")
    assert ev["facts"] == ticket["record"]
    assert ev["kwh"] == pytest.approx(ticket["total_kwh"], abs=1e-9)
    assert abs(w2.mass_balance_error) < 1e-9
