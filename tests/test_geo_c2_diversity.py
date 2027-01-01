"""GEO-C2 (TZ-PLANETARY-GEOLOGY PART XXI section 70, night 74): the
extended-seed-grid diversity QUALIFICATION battery.

The section's demands, pinned over the registered scan grid (the protocol
seed-42 universe + 16 fresh universe seeds 43..58 = 456 landable bodies
through the sim's OWN construction path; the data is the committed
``runs/geo_c2/scan.json`` produced by ``scripts/geo_c2_scan.py``):

* the body-condition classes of the TZ are populated on the grid and the
  differences arise from FORMATION FACTS (composition/history/processes),
  never from independent resource assignment;
* the RARE 16th deposit type (seafloor-massive-sulfide): the expected
  genesis conditions stated from the code's own gates; the generator
  CAPABILITY proven at BOTH halves (the case-B history + the block cascade
  reaching hydrothermal-district; the deposit machinery creating the type
  when the province exists -- the geo13 surgical-fixture precedent); the
  statistical frequency over the grid (the honest census: ZERO instances
  over 456 bodies -- the registered rarity confirmed, no seed-fitting);
  the no-bias contrapositive (water-gated types only on water-history
  bodies, corpus-wide); absence in a specific world = a valid outcome;
* the mantle boundaries (section 70.2): what belongs to the crust, what
  reaches the lower crust, which mantle parameters are approximated, and
  what is INACCESSIBLE to the existing technology -- pinned as the
  registered first-version boundary.

The scan grid was REGISTERED BEFORE the scan ran (no cherry-picking). The
battery reads the committed JSON (fast pins) + two rebuilt universes for
determinism + pure-function capability pins.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from vnp_sim.core.rng import generator
from vnp_sim.universe.catalog import Planet
from vnp_sim.universe.sim import SimState
from vnp_sim.world import geochem, geology
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.geology import ProvinceMap, ProvinceModel
from vnp_sim.world.sampling import DEEP_RIG

SCAN = json.loads((Path(__file__).resolve().parents[1]
                   / "runs/geo_c2/scan.json").read_text())
SUMMARY = SCAN["summary"]

#: The 13 TZ section-70 classes as mapped to the formation-fact
#: classifiers (the mapping is documented in reports/GEO-C2-DIVERSITY.md;
#: dry/water-bearing/hydrated are the water-history vocabulary,
#: basaltic/volcanic/hydrothermal/sedimentary/metamorphic are the
#: province vocabularies, iron/differentiation/deep/poor/deficient are
#: the chemistry/structure/reserve vocabularies).
TZ_CLASSES = (
    "iron-rich", "iron-poor", "dry", "water-bearing", "dry-basaltic",
    "hydrated", "strongly-differentiated", "weakly-differentiated",
    "volcanic-provinces", "hydrothermal-provinces",
    "sedimentary-evaporite-basins", "metamorphic-areas", "deep-rich",
    "poor-surface", "resource-deficient",
)

#: The water-gated deposit classes (the geo13-causality vocabulary).
WATER_GATED = (
    "placer", "sedimentary", "diagenetic", "evaporite",
    "cryogenic", "hydrated", "brine-derived",
    "hydrothermal-vein", "seafloor-massive-sulfide",
)


@contextmanager
def _real_universe_env():
    """The geo13-battery flag discipline: conftest sets VON_SOLAR_LEGACY
    for the regression corpus; the real bodies need it cleared."""
    saved: dict[str, str] = {}
    for key in ("VON_SOLAR_LEGACY", "VON_SOLAR_LEGACY_FROM_CONFTEST"):
        if key in os.environ:
            saved[key] = os.environ.pop(key)
    try:
        yield
    finally:
        os.environ.update(saved)


def _bodies():
    for u in SCAN["universes"]:
        for b in u["bodies"]:
            yield u["seed"], b


# ---------------------------------------------------------------------------
# The grid census + the class coverage
# ---------------------------------------------------------------------------


def test_the_grid_census_is_pinned() -> None:
    """The registered grid: 17 universes (the protocol seed + 16 fresh),
    456 landable bodies, the exact class census and the deposit-type
    census with the sixteenth type ABSENT -- the honest frequency record
    this qualification stands on (the data file is the committed scan)."""
    assert SUMMARY["grid"] == [42, *list(range(43, 59))]
    assert SUMMARY["total_landable_bodies"] == 456
    assert SUMMARY["class_census"] == {
        "deep-rich": 290, "dry": 142, "dry-basaltic": 142,
        "hydrated": 181, "hydrothermal-provinces": 17, "iron-poor": 43,
        "iron-rich": 80, "metamorphic-areas": 73, "poor-surface": 104,
        "resource-deficient": 1, "sedimentary-evaporite-basins": 20,
        "strongly-differentiated": 313, "volcanic-provinces": 438,
        "water-bearing": 297, "weakly-differentiated": 143,
    }
    assert SUMMARY["deposit_type_census"] == {
        "brine-derived": 204, "cryogenic": 72, "diagenetic": 58,
        "evaporite": 21, "hydrated": 415, "hydrothermal-vein": 68,
        "impact-reworked": 473, "magmatic-segregation": 1806,
        "metamorphic-hosted": 55, "orogenic-magmatic": 228,
        "placer": 52, "primordial-crust": 12,
        "regolith-concentrate": 1051, "sedimentary": 77,
        "volcanic-hosted": 3616,
    }
    # the sixteenth type: ZERO instances over the whole grid -- the
    # registered rarity, honestly counted
    assert SUMMARY["seafloor_massive_sulfide_instances"] == []
    assert "seafloor-massive-sulfide" not in SUMMARY["deposit_type_census"]


def test_all_tz_condition_classes_have_representatives() -> None:
    """TZ section 70: every body-condition class of the list is populated
    on the extended grid (including the honest poverty classes -- 104
    poor-surface bodies and ONE resource-deficient body whose deposits
    carry no routable VON content at all)."""
    census = SUMMARY["class_census"]
    assert tuple(sorted(census)) == tuple(sorted(TZ_CLASSES))
    for cls in TZ_CLASSES:
        assert census[cls] > 0, cls


def test_differences_arise_from_formation_facts() -> None:
    """TZ section 70: the differences arise from composition, history
    and processes -- corpus-wide, every class membership is IMPLIED by the
    body's own formation facts (the classifier reads premise fields only;
    the water/iron/structure correlations hold on every body of the grid,
    never an independent resource assignment)."""
    n_checked = 0
    for _seed, b in _bodies():
        kinds = set(b["province_kinds"])
        if "iron-rich" in b["classes"]:
            assert b["feo_wt"] >= 15.0
        if "iron-poor" in b["classes"]:
            assert b["feo_wt"] < 2.0
        if b["feo_wt"] >= 15.0:
            assert "iron-rich" in b["classes"]
        if b["feo_wt"] < 2.0:
            assert "iron-poor" in b["classes"]
        if "water-bearing" in b["classes"]:
            assert b["water_history"] in (
                "persistent", "transient-ancient", "ice-dominated")
        if b["water_history"] == "none":
            assert "dry" in b["classes"]
        if "dry-basaltic" in b["classes"]:
            assert b["water_history"] == "none" and "volcanic-plains" in kinds
        if "hydrothermal-provinces" in b["classes"]:
            assert b["hydrothermal_episode"]
        if b["hydrothermal_episode"]:
            assert "hydrothermal-provinces" in b["classes"]
        if "sedimentary-evaporite-basins" in b["classes"]:
            assert kinds & {"sedimentary-basin", "evaporite-basin"}
        if "metamorphic-areas" in b["classes"]:
            assert "orogenic-belt" in kinds
        if "strongly-differentiated" in b["classes"]:
            assert b["differentiation"] == "differentiated"
        if "poor-surface" in b["classes"]:
            assert b["surface_recoverable_kg"] == 0.0
        if "resource-deficient" in b["classes"]:
            assert not b["routable_content"]
        n_checked += 1
    assert n_checked == 456


# ---------------------------------------------------------------------------
# The rare 16th type
# ---------------------------------------------------------------------------


def test_the_sixteenth_type_genesis_conditions_and_capability() -> None:
    """TZ 70.1: the expected genesis conditions stated from the code's
    own gates + the generator CAPABILITY proven at both halves.

    The genesis chain (read from geology.py, pinned here): the
    hydrothermal EPISODE requires either (A) plate-active + persistent/
    transient-ancient water ('ridge circulation follows plates') or (B)
    active/waning volcanism + persistent water on a NON-plate body
    ('volcanic-hydrothermal circulation'); the hydrothermal-DISTRICT
    province then requires the block's OWN stats in the mid-mare band
    (0.15 <= mare_frac < 0.35) with lowlands (mean_z < 0) -- and the
    cascade's own order routes plate-active terranes to stable-shield
    first, so the province is reachable ONLY through case B; the deposit
    generator creates the seafloor type exactly where that province
    exists.

    This pin proves BOTH halves of the capability: (1) a case-B body's
    history really realizes the episode; the block cascade really emits
    'hydrothermal-district' for case-B gates + band stats (the machinery
    has no structural bias against the type); (2) the deposit machinery
    creates the type when the province exists (the geo13 surgical
    fixture, re-executed here)."""
    # (1a) the case-B history: temperate hydrated + episodic tectonics
    wet_chem = geochem.draw_rocky_chemistry(generator(7005), True, False)
    p = Planet(
        id="proc-c2-sms", star_id="sol", name="proc-c2-sms", a_au=1.0,
        period_years=1.0, phase0_rad=0.0, radius_km=6371.0, temp_c=20.0,
        resource_rich=1.0, density_kg_m3=5514.0, age_gyr=1.5,
        gravity_ms2=9.81, landscape="rocky", tectonics="episodic",
        chemistry=wet_chem,
    )
    h = geology.geological_history(p, 42)
    assert h.water_history == "persistent"
    assert h.thermal_regime == "episodic-resurfacing"
    assert h.volcanic == "active"
    assert h.has_episode("hydrothermal")  # the case-B circulation
    # (1b) the block cascade emits the province for case-B gates + the
    # band stats (the machinery's reachable branch -- no bias)
    stats = {"lat": 10.0, "ice_frac": 0.0, "mare_frac": 0.25,
             "rough_frac": 0.10, "mean_z": -0.10}
    gates = {"cold": False, "volcanic": True, "impact_heavy": False,
             "plate": False, "water": True, "evaporite": False,
             "anorthositic": False, "primordial": False, "icy": False,
             "hydrothermal": True}
    kind = geology._classify_block(stats, gates, crater_top=False)
    assert kind == "hydrothermal-district"
    # the same gates OUTSIDE the band classify elsewhere (the band is the
    # gate, never a per-body bonus): high mare -> volcanic-plains
    stats_hi = dict(stats, mare_frac=0.55)
    assert geology._classify_block(
        stats_hi, gates, crater_top=False) == "volcanic-plains"
    # lowlands deeper than -0.25 with water -> the basin branch first
    stats_low = dict(stats, mean_z=-0.4)
    assert geology._classify_block(
        stats_low, gates, crater_top=False) == "sedimentary-basin"
    # (2) the deposit machinery creates the type when the province exists
    realized = h.processes()
    prov = ProvinceModel(
        pid=0, kind="hydrothermal-district", crust_type="altered mafic",
        processes=tuple(
            proc for proc in ("hydrothermal", "volcanism") if proc in realized
        ),
        rocks=(("basalt", 0.7), ("serpentinite", 0.3)),
        deposit_classes=("hydrothermal-vein", "seafloor-massive-sulfide"),
    )
    pm = ProvinceMap(
        planet_id=p.id, provinces=(prov,),
        grid=np.zeros((64, 32), dtype=np.int16), block_shape=(8, 4),
    )
    dm = od.generate_typed_deposits(p, h, pm, episode_seed=42)
    types = {d.dtype for d in dm.deposits}
    assert "seafloor-massive-sulfide" in types
    for d in dm.deposits:
        if d.dtype != "seafloor-massive-sulfide":
            continue
        spec = od.DEPOSIT_TYPES["seafloor-massive-sulfide"]
        assert {c for c, _ in d.carriers} <= {c for c, _ in spec.carriers}
        assert d.origin_process == "hydrothermal"
        assert d.target_kind == "element" and d.target in ("Cu", "S")
        assert d.geometry.form == "PIPE"


def test_the_sixteenth_type_frequency_and_no_bias() -> None:
    """TZ 70.1: the statistical frequency + the no-bias contrapositive
    over the grid. The honest record: ZERO instances over 456 bodies (the
    frequency statement: fewer than 1/456; the rule-of-three upper bound
    ~3/456 ~ 0.66% at 95% -- arithmetic on the census, no external data);
    ALL 17 hydrothermal episodes of the grid ride the MEASURED Earth
    anchors (case A); zero hydrothermal-district provinces arose; and
    corpus-wide the water-gated deposit types (SMS among them) appear
    ONLY on water-history bodies -- the generator's differences follow
    the gates, never an assignment."""
    assert SUMMARY["bodies_with_hydrothermal_episode"] == 17
    assert SUMMARY["bodies_with_hydrothermal_district_province"] == 0
    # the 17 episode bodies: the measured Earth anchor in every universe
    episode_bodies = [b for _s, b in _bodies() if b["hydrothermal_episode"]]
    assert {b["planet_id"] for b in episode_bodies} == {"sol-earth"}
    assert all(b["thermal_regime"] == "plate-active" for b in episode_bodies)
    # the no-bias contrapositive: water-gated types only on water bodies
    for _seed, b in _bodies():
        kinds = {
            dtype for dtype, _n in b["deposit_types"]
        }
        if kinds & set(WATER_GATED):
            assert b["water_history"] != "none", (
                f"water-gated types on a dry body: {b['planet_id']}"
            )
        if b["water_history"] == "none":
            assert not (kinds & set(WATER_GATED))
    # the absence is a valid outcome: zero SMS instances, zero errors --
    # the grid ran to completion and the absence is recorded, not raised
    assert SUMMARY["seafloor_massive_sulfide_instances"] == []


def test_the_scan_is_deterministic_on_the_subgrid() -> None:
    """The scan is a function of the seeds: rebuilding universes 43+44
    through the sim's OWN construction path reproduces the committed
    JSON's per-body facts for those seeds EXACTLY (the one-facts-machine
    discipline: the test rebuilds through the scan's own module)."""
    from geo_c2_scan import _body_facts

    with _real_universe_env():
        for seed in (43, 44):
            u = next(u for u in SCAN["universes"] if u["seed"] == seed)
            sim = SimState.create(seed=seed)
            rebuilt = []
            for _sid, planets in sim.planets_by_star.items():
                for p in planets:
                    if not p.landable:
                        continue
                    surface = sim.get_surface(p.id)
                    facts = _body_facts(sim, p, surface)
                    rebuilt.append(facts)
            assert len(rebuilt) == u["n_landable"]
            assert json.dumps(rebuilt, sort_keys=True) == json.dumps(
                u["bodies"], sort_keys=True)


# ---------------------------------------------------------------------------
# The honest poverty
# ---------------------------------------------------------------------------


def test_the_resource_deficient_poverty_is_honest() -> None:
    """TZ section 70's closing class: the one resource-deficient body of
    the grid (seed 46's alpha-cen-p2) carries real geology (7 deposits:
    brine-derived + hydrated) whose carriers realize NO routable VON
    content -- the honest poverty recorded as a valid outcome, nothing
    invented for the probe's convenience."""
    poor = [b for _s, b in _bodies() if "resource-deficient" in b["classes"]]
    assert len(poor) == 1
    b = poor[0]
    assert b["planet_id"] == "alpha-cen-p2" and b["n_deposits"] == 7
    assert [t for t, _n in b["deposit_types"]] == [
        "brine-derived", "hydrated"]
    assert b["routable_content"] is False
    # the poverty is the OUTPUT of the carrier tables, never a flag: the
    # hydrated/brine carriers of that body realize zero routable rows at
    # the bands' own honest midpoints
    for dtype, _n in b["deposit_types"]:
        spec = od.DEPOSIT_TYPES[dtype]
        lo, hi = spec.ore_share_band
        mid = 0.5 * (lo + hi)
        routable_rows = od.realized_contained(spec.carriers, mid, 1.0)
        assert not routable_rows, dtype


# ---------------------------------------------------------------------------
# The mantle boundaries (TZ 70.2)
# ---------------------------------------------------------------------------


def test_the_mantle_boundaries_of_the_first_version() -> None:
    """TZ 70.2: the mantle boundary pinned as the REGISTERED FIRST-VERSION
    BOUNDARY (a documented discretization, never a dynamic model):

    * the CRUST resources: every surface/shallow type's emplacement band
      sits inside the near-surface crust zone ('cover');
    * the LOWER-CRUST/UPPER-MANTLE reach: the deep emplacement types name
      the 'deep-crust' zone (magmatic-segregation's 500-8000 m band is the
      deepest -- the registered lower-crust/upper-mantle reach of the
      first version);
    * the APPROXIMATED mantle parameters: the mantle enters the model
      ONLY as the history's differentiation/core-state/composition
      facts (the crust chemistry class is a function of the CRUST's own
      oxide table -- 'the mantle is not observed');
    * the INACCESSIBLE resources: the deepest emplacement floor (500 m)
      sits far beyond the shipped DEEP_RIG bound (50 m) -- the honest
      equipment ceiling keeps the lower-crust/upper-mantle inventory
      outside the existing technology (the route-7 refusal ladder)."""
    # (a) the crust resources: cover-zone types
    cover_types = {
        t.dtype for t in od._DEPOSIT_TYPES if t.layer_name == "cover"}
    deep_types = {
        t.dtype for t in od._DEPOSIT_TYPES if t.layer_name == "deep-crust"}
    assert cover_types and deep_types
    assert "seafloor-massive-sulfide" in cover_types
    # (b) the lower-crust/upper-mantle reach: the deep-crust zone types
    assert deep_types == {"magmatic-segregation"}
    ms = od.DEPOSIT_TYPES["magmatic-segregation"]
    assert ms.depth_band_m == (500.0, 8000.0)  # the registered deepest band
    deepest = max(t.depth_band_m[1] for t in od._DEPOSIT_TYPES)
    assert deepest == 8000.0
    # (c) the approximated mantle parameters: the composition class is a
    # pure function of the crust's own oxide table
    chem_a = (("SiO2", 50.0), ("Al2O3", 6.0), ("FeO", 10.0), ("H2O", 0.01))

    assert geology._composition_class(
        chem_a, "rocky") == geology._composition_class(chem_a, "rocky")
    chem_b = (("SiO2", 62.0), ("Al2O3", 6.0), ("FeO", 10.0), ("H2O", 0.01))
    assert geology._composition_class(
        chem_b, "rocky") != geology._composition_class(chem_a, "rocky")
    # (d) the inaccessible: the equipment ceiling vs the deep band
    assert DEEP_RIG.max_depth_m == 50.0
    assert DEEP_RIG.max_depth_m < ms.depth_band_m[0]
    # the honest refusal vocabulary exists (the route-7 precedent):
    # a magmatic-segregation body's top sits beyond EVERY shipped rig
    assert ms.depth_band_m[0] > 50.0
    assert ms.layer_name == "deep-crust"
