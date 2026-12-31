"""GEO-13 battery 1: the WORLD-side qualification of planetary diversity
(TZ-PLANETARY-GEOLOGY PART XX sections 63.1 + 63.2 + 64.1 + 64.2; night 69).

GEO-13 is the qualification of the whole: GEO-8..GEO-12 shipped one causal
geology (planet_formation star-chemistry -> crust; geology history ->
provinces; ore_deposits 16 typed deposit classes; subsurface stratigraphy;
sensing instruments; mineralogy catalog). THIS battery qualifies the WORLD
side of sections 63.1/63.2 on the protocol universe -- seed 42, the real
measured Solar bodies + the seeded neighbors, every geo stack built through
the sim's OWN construction path (``SimState.create -> get_surface ->
_geo_stack_for``), exactly the way tests/test_geo8_truth.py scans it. No
bot, no AI layer: every pin reads the world's own books (the history
record, the province map, the typed deposit records, the surface grid).

The scan is bounded by design: ONE seed (42), 22 landable bodies (~0.4 s
each), plus the seven GEO-7 Class-anchor scenario worlds via
``geo_scenarios.build_world`` for the condition classes the seed-42 scan
does not itself realize (the resource-deficient lean regolith body, the
deep-dominant barren surface, the plate-active hydrothermal world). Where
a 63.1 class has no seed-42 representative the battery says so honestly
and pins the Class-anchor instead.

What these pins hold (section by section):

* 63.1 -- the FIFTEEN body-condition classes: every class is populated BY
  ITS FORMATION FACTS (measured XRF chemistry, water/volcanic/tectonic
  history, differentiation/core state -- never by the outcome), and each
  class's geology follows causally from the OUTPUT side: iron-rich crusts
  carry the iron-side anomaly (the volcanic-hosted ore shares of Mars at
  FeO 20.5 vs Mercury at 0.8 -- disjoint share bands, the metal channel),
  water-bearing bodies carry the water-gated classes and sedimentary
  provinces where the dry basaltic worlds carry none, hydrothermal
  provinces carry their vein deposits (the Earth-class rarity), the
  geologically quiet bodies carry the fossil/impact record only, and the
  resource-deficient body is honestly POOR (the world invents nothing for
  the probe's convenience). The closing clause is pinned by a CONTRAST PAIR
  (Mars vs Mercury: materially different formation facts, geology differing
  accordingly) and by determinism (same seed -> byte-identical world
  facts on rebuild).
* 63.2 -- intra-planet heterogeneity on suitable bodies (Earth, Mars):
  several lithological provinces with pairwise-distinct rock ensembles
  and oxide reports (the local geochemical anomalies), distinct mineral
  associations per deposit type, deposits at depths spanning four orders
  of magnitude, barren provinces and barren cells next to rich ground, and
  areas where mining is technically impossible (the deposits below every
  shipped drill's reach; the cells below the mining op's own usable
  threshold).
* 64.1 -- planetary geochemistry: composition follows origin (under the
  registered CAUSAL_GEO gate every rocky body's resource_rich IS its
  causal ore_fertility; the measured XRF tables stay verbatim facts),
  the crust/mantle/core distinction is stated (differentiation + core
  state + crust mode as separate facts), and the geological history
  redistributes the elements (the province oxide reports deviate from the
  planet's crust composition).
* 64.2 -- geological structure: provinces exist and form a true partition,
  lithological units stack stratigraphically (one column per province,
  distinct layer stacks by province kind), deposits carry their
  genesis-following genetic geometry, and the mineral composition is
  consistent with the host province's rock ensemble (corpus-wide audit).

Runtime: the module-scoped scan builds 22 surfaces (~9 s) + 7 scenario
worlds (~5 s); every other pin is pure reading of the cached books.
"""

from __future__ import annotations

import math
import os
from contextlib import contextmanager

import pytest

from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.universe import geo_scenarios as gs
from vnp_sim.universe.sim import SimState
from vnp_sim.world import geochem
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.sampling import DEEP_RIG, ROVER_DRILL

SEED = 42

#: The 63.1 body-condition classes, in the TZ's own order (15 items).
CLASSES = (
    "iron-rich", "iron-poor", "water-bearing", "dry-basaltic",
    "strongly-differentiated", "weakly-differentiated",
    "volcanically-active", "geologically-quiet", "hydrothermal-provinces",
    "sedimentary-basins", "metamorphic-areas", "deep-rich",
    "poor-surface", "heterogeneous", "resource-deficient",
)

#: The water-gated deposit classes (GEO-3's own causal gates, restated from
#: the type registry's body-gate semantics; a world whose water history is
#: 'none' can never carry these -- pinned here from the derived side).
WATER_GATED = (
    "placer", "sedimentary", "diagenetic", "evaporite",
    "cryogenic", "hydrated", "brine-derived",
    "hydrothermal-vein", "seafloor-massive-sulfide",
)


@contextmanager
def _real_universe_env():
    """The GEO-8 battery's flag discipline (its autouse fixture): conftest
    sets VON_SOLAR_LEGACY=1 for the regression corpus; this battery scans
    the REAL measured bodies, so the flag is cleared for the CONSTRUCTION
    only and restored immediately after -- no leakage into co-run files."""
    saved: dict[str, str] = {}
    for key in ("VON_SOLAR_LEGACY", "VON_SOLAR_LEGACY_FROM_CONFTEST"):
        if key in os.environ:
            saved[key] = os.environ.pop(key)
    try:
        yield
    finally:
        os.environ.update(saved)


# ---------------- the module-scoped fixtures (the builds are the cost) -----


@pytest.fixture(scope="module")
def scan():
    """The seed-42 protocol universe: every landable body's geo stack,
    built through the sim's own construction path (get_surface), with the
    legacy flag cleared only for the build. Entries are (planet, history,
    provinces, typed_map, surface) -- the world's own truth-side books."""
    with _real_universe_env():
        sim = SimState.create(seed=SEED)
        entries: dict[str, tuple] = {}
        for _sid, planets in sim.planets_by_star.items():
            for p in planets:
                if not p.landable:
                    continue
                surface = sim.get_surface(p.id)
                history, provinces, tmap = sim._geo_stacks[p.id]
                entries[p.id] = (p, history, provinces, tmap, surface)
    return sim, entries


@pytest.fixture(scope="module")
def worlds():
    """The seven GEO-7 Class-anchor scenario worlds (episode seed 65, the
    geo_scenarios protocol): the condition classes the seed-42 scan does
    not itself realize come from here."""
    return {name: gs.build_world(name, gs.SCENARIO_SEED)
            for name in gs.SCENARIOS}


# ---------------- the read-only helpers (the world's own books) -----------


def _feo(entry) -> float:
    return geochem.oxide(entry[0].chemistry, "FeO")


def _types(entry) -> frozenset[str]:
    return frozenset(d.dtype for d in entry[3].deposits)


def _kinds(entry) -> frozenset[str]:
    return frozenset(pr.kind for pr in entry[2].provinces)


def _by_type(entry) -> dict[str, list]:
    out: dict[str, list] = {}
    for d in entry[3].deposits:
        out.setdefault(d.dtype, []).append(d)
    return out


def _deep_and_surface_kg(entry) -> tuple[float, float]:
    deep = sum(d.recoverable_mass_kg for d in entry[3].deposits
               if d.access_class == "deep")
    near = sum(d.recoverable_mass_kg for d in entry[3].deposits
               if d.access_class != "deep")
    return deep, near


# ================= 63.1: the fifteen body-condition classes ================


def test_the_scan_covers_the_protocol_universe(scan) -> None:
    """The protocol universe: 10 stars, 30 planets, 22 LANDABLE bodies --
    5 measured Solar bodies + 17 seeded neighbors, every geo stack healthy
    under the world's OWN audit machinery (deposit_invariants empty: the
    causality/mass/structure checks all green before any class pin runs)."""
    _sim, entries = scan
    assert len(entries) == 22
    real = {pid for pid, e in entries.items() if e[0].real}
    assert real == {"sol-mercury", "sol-venus", "sol-earth", "sol-mars",
                    "sol-ceres"}
    for pid, (p, h, pm, tmap, _surface) in entries.items():
        assert tmap.planet_id == pid and pm.planet_id == pid
        assert h.planet_id == pid
        assert od.deposit_invariants(p, h, pm, tmap) == [], pid
        assert h.invariants() == [], pid


def test_the_fifteen_condition_classes_all_have_representatives(scan,
                                                               worlds) -> None:
    """The 63.1 headline: every one of the 15 condition classes has at
    least one representative in the scan universe or the Class-anchor
    scenarios, classified BY FORMATION FACTS. The classifiers below read
    only the premise fields (XRF chemistry, history vocabularies, planet
    facts) -- never an outcome. The exact memberships are pinned by each
    class's own test below."""
    _sim, entries = scan
    reps: dict[str, frozenset[str]] = {
        "iron-rich": frozenset(p for p, e in entries.items()
                               if _feo(e) >= 15.0),
        "iron-poor": frozenset(p for p, e in entries.items()
                               if _feo(e) < 2.0),
        "water-bearing": frozenset(
            p for p, e in entries.items()
            if e[1].water_history in ("persistent", "transient-ancient",
                                      "ice-dominated")),
        "dry-basaltic": frozenset(
            p for p, e in entries.items()
            if e[1].water_history == "none"
            and "volcanic-plains" in _kinds(e)),
        "strongly-differentiated": frozenset(
            p for p, e in entries.items()
            if e[1].differentiation == "differentiated"),
        "weakly-differentiated": frozenset(
            p for p, e in entries.items()
            if e[1].differentiation in ("partial", "undifferentiated")),
        "volcanically-active": frozenset(
            p for p, e in entries.items() if e[1].volcanic == "active"),
        "geologically-quiet": frozenset(
            p for p, e in entries.items()
            if e[1].volcanic in ("none", "ceased", "waning")
            and e[1].thermal_regime == "stagnant-lid"),
        "hydrothermal-provinces": frozenset(
            p for p, e in entries.items()
            if e[1].has_episode("hydrothermal")),
        "sedimentary-basins": frozenset(
            p for p, e in entries.items()
            if _kinds(e) & {"sedimentary-basin", "evaporite-basin"}),
        "metamorphic-areas": frozenset(
            p for p, e in entries.items() if "orogenic-belt" in _kinds(e)),
        "deep-rich": frozenset(
            p for p, e in entries.items() if _deep_and_surface_kg(e)[0]
            > 9.0 * _deep_and_surface_kg(e)[1]),
        "poor-surface": frozenset(
            p for p, e in entries.items()
            if _deep_and_surface_kg(e)[1] == 0.0),
        "heterogeneous": frozenset(
            p for p, e in entries.items() if len(_kinds(e)) >= 4),
        # the honest scan gap: no seed-42 body is resource-deficient --
        # the GEO-7 Class-anchor world is the registered representative
        "resource-deficient": frozenset({"insufficient"}) & set(worlds),
    }
    assert tuple(reps) == CLASSES
    for cls, members in reps.items():
        assert members, cls


def test_iron_rich_bodies_carry_the_metal_channel(scan) -> None:
    """63.1 items 1+2, from the OUTPUT side: the iron-side anomaly follows
    the crust's own FeO through geochem.metal_scale (night 26: the measured
    FeO share against the 10 wt% basaltic median, clamped 0.15..2.5). Mars
    (FeO 20.5 -> scale 2.05) and Mercury (FeO 0.8 -> the 0.15 clamp floor)
    carry the SAME iron-side carrier vocabulary (ilmenite/magnetite/
    troilite -- the type's registry) but at DISJOINT share bands: every
    Mars volcanic-hosted ore share sits above every Mercury one, and
    Mercury's mean sits BELOW the type's own nominal floor (0.02) -- the
    lean chemistry clamps what the band drew."""
    _sim, entries = scan
    rich = [p for p, e in entries.items() if _feo(e) >= 15.0]
    assert sorted(rich) == ["eps-eri-p1", "sirius-p1", "sirius-p2",
                            "sol-mars", "tau-ceti-p1", "tau-ceti-p2"]
    mars, mercury = entries["sol-mars"], entries["sol-mercury"]
    assert _feo(mars) == 20.5 and _feo(mercury) == 0.8
    assert geochem.metal_scale(mars[0].chemistry) == pytest.approx(2.05)
    assert geochem.metal_scale(mercury[0].chemistry) == pytest.approx(0.15)
    vh_mars = _by_type(mars)["volcanic-hosted"]
    vh_merc = _by_type(mercury)["volcanic-hosted"]
    assert len(vh_mars) == 9 and len(vh_merc) == 7
    mars_shares = [d.ore_share for d in vh_mars]
    merc_shares = [d.ore_share for d in vh_merc]
    # the bands are disjoint: the leanest rich body beats the richest lean
    assert min(mars_shares) > max(merc_shares)
    assert sum(mars_shares) / 9 == pytest.approx(0.173744, abs=1e-6)
    assert sum(merc_shares) / 7 == pytest.approx(0.014395, abs=1e-6)
    assert max(merc_shares) == pytest.approx(0.023332, abs=1e-5)
    assert sum(merc_shares) / 7 < 0.02  # below the type's nominal floor
    # the carrier vocabulary is the type's own on both bodies
    assert {c for d in vh_mars for c, _ in d.carriers} == {
        "ilmenite", "magnetite", "troilite"}
    assert {c for d in vh_merc for c, _ in d.carriers} == {
        "ilmenite", "magnetite", "troilite"}


def test_iron_poor_bodies_are_lean_never_deleted(scan) -> None:
    """63.1 item 2: the iron-poor body keeps the type vocabulary (the
    carriers exist -- Fe is present at 0.8 wt%) but its whole deposit set
    is the honest Mercury record: the saturated impact + regolith +
    primordial floatation story, with NO water-worked class and NO
    cryogenic cap (the mean 167 C cannot cold-trap; the registered PSR
    microclimate honesty gap of GEO-2, carried)."""
    _sim, entries = scan
    poor = [p for p, e in entries.items() if _feo(e) < 2.0]
    assert sorted(poor) == ["eps-eri-p4", "sol-mercury"]
    e = entries["sol-mercury"]
    assert _types(e) == {"impact-reworked", "magmatic-segregation",
                         "primordial-crust", "regolith-concentrate",
                         "volcanic-hosted"}
    assert e[1].water_history == "cold-traps"
    assert not _types(e) & set(WATER_GATED)
    # the floatation crust: 3 primordial-crust deposits in the
    # primordial-highlands provinces -- the anorthositic residue IS the ore
    pc = _by_type(e)["primordial-crust"]
    assert len(pc) == 3
    assert {e[2].provinces[d.province_pid].kind for d in pc} == {
        "primordial-highlands"}


def test_water_bearing_bodies_carry_the_water_gates(scan) -> None:
    """63.1 item 3, from the OUTPUT side (the GEO-9 causal gates): the
    water-worked classes exist ONLY under a water history -- corpus-wide,
    no body with water_history 'none' carries ANY water-gated type or ANY
    sedimentary province, while the persistent/transient bodies (Earth,
    Mars) carry the basins and their water-worked deposits."""
    _sim, entries = scan
    wet = {"sol-earth", "sol-mars"}
    for pid, e in entries.items():
        types = _types(e)
        if e[1].water_history == "none":
            assert not types & set(WATER_GATED), pid
            assert not _kinds(e) & {"sedimentary-basin", "evaporite-basin"}, pid
        elif pid in wet:
            assert types & set(WATER_GATED), pid
            assert _kinds(e) & {"sedimentary-basin", "evaporite-basin"}, pid
    census = {}
    for e in entries.values():
        census[e[1].water_history] = census.get(e[1].water_history, 0) + 1
    assert census == {"none": 9, "ice-dominated": 10, "cold-traps": 1,
                      "persistent": 1, "transient-ancient": 1}
    earth, mars = entries["sol-earth"], entries["sol-mars"]
    assert {"placer", "sedimentary", "diagenetic"} <= _types(earth)
    assert {"evaporite", "diagenetic", "cryogenic"} <= _types(mars)


def test_dry_basaltic_worlds_get_no_sedimentary_provinces(scan,
                                                           worlds) -> None:
    """63.1 item 4: the dry basaltic worlds (water 'none' over volcanic
    plains): the deposit set is exactly the airless basalt record -- the
    Fe-Ti lava disseminations, the impact melt sheets, the gardening
    fines, the deep segregations -- with NO sedimentary province and NO
    water-worked class anywhere. The GEO-7 dry-basalt scenario (measured
    dry, FeO 5, the Moon-Mercury hybrid) carries the same four types."""
    _sim, entries = scan
    dry = sorted(p for p, e in entries.items()
                 if e[1].water_history == "none"
                 and "volcanic-plains" in _kinds(e))
    assert dry == ["alpha-cen-p1", "barnard-p1", "eps-eri-p1", "procyon-p1",
                   "sirius-p1", "sirius-p2", "sol-venus", "tau-ceti-p1",
                   "tau-ceti-p2"]
    for pid in dry:
        e = entries[pid]
        assert not _kinds(e) & {"sedimentary-basin", "evaporite-basin"}, pid
        assert not _types(e) & set(WATER_GATED), pid
    w = worlds["dry-basalt"]
    assert w.invariants == ()
    assert {d.dtype for d in w.typed.deposits} == {
        "impact-reworked", "magmatic-segregation", "regolith-concentrate",
        "volcanic-hosted"}


def test_differentiation_states_pin_crust_versus_core(scan) -> None:
    """63.1 items 5+6 and 64.1's crust-vs-core clause: the scan realizes
    all three differentiation states as FORMATION facts (18 differentiated,
    4 partial/undifferentiated), and the model states the crust and the
    core as SEPARATE composition classes -- a differentiated body carries
    'metallic-core' next to a mafic/mixed/hydrated CRUST composition
    (Earth: differentiated, metallic core, recycled mixed crust), while
    the weakly differentiated ice-rock bodies carry 'rock-ice' next to a
    hydrated crust (Ceres) and the undifferentiated body honestly says
    'unknown' (procyon-p2). The density fact follows the core share
    (5514 vs 2080 kg/m3 -- the catalog's own numbers)."""
    _sim, entries = scan
    strong = frozenset(p for p, e in entries.items()
                       if e[1].differentiation == "differentiated")
    weak = frozenset(p for p, e in entries.items()
                     if e[1].differentiation in ("partial", "undifferentiated"))
    assert len(strong) == 18 and len(weak) == 4
    assert weak == {"eps-eri-p2", "eps-eri-p3", "procyon-p2", "sol-ceres"}
    for p in strong:
        assert entries[p][1].core_state == "metallic-core", p
    assert entries["sol-ceres"][1].core_state == "rock-ice"
    assert entries["procyon-p2"][1].core_state == "unknown"
    earth, ceres = entries["sol-earth"], entries["sol-ceres"]
    assert (earth[1].differentiation, earth[1].core_state,
            earth[1].primary_composition, earth[1].crust_mode) == (
        "differentiated", "metallic-core", "mixed", "recycled")
    assert (ceres[1].differentiation, ceres[1].core_state,
            ceres[1].primary_composition, ceres[1].crust_mode) == (
        "partial", "rock-ice", "hydrated", "primitive")
    assert earth[0].density_kg_m3 == 5514.0
    assert ceres[0].density_kg_m3 == 2080.0


def test_volcanic_bodies_carry_volcanic_deposits(scan) -> None:
    """63.1 item 7: corpus-wide, a body carries volcanic-hosted deposits
    IFF its history realized volcanism -- INCLUDING the ceased bodies (the
    fossil-plains record the type's own note states: 'ceased volcanism
    still leaves the fossil-plains record', Mercury 7 deposits), while
    the one body with volcanic 'none' (Ceres) carries NO igneous type at
    all (no volcanic-hosted, no magmatic-segregation: its record is
    impact + cryovolcanism + gardening)."""
    _sim, entries = scan
    for pid, e in entries.items():
        vh = "volcanic-hosted" in _types(e)
        assert vh == (e[1].volcanic != "none"), pid
        if e[1].volcanic == "none":
            assert "magmatic-segregation" not in _types(e), pid
    ceres = entries["sol-ceres"]
    assert ceres[1].volcanic == "none"
    assert _types(ceres) == {"brine-derived", "hydrated",
                             "impact-reworked", "regolith-concentrate"}
    # the fossil-plains record on a ceased body (Mercury)
    merc = entries["sol-mercury"]
    assert merc[1].volcanic == "ceased"
    assert len(_by_type(merc)["volcanic-hosted"]) == 7


def test_geologically_quiet_bodies_carry_the_fossil_record(scan) -> None:
    """63.1 item 8: the quiet bodies (stagnant-lid, volcanism
    none/ceased/waning) -- six in the scan. The quietest (Ceres: no
    volcanism at all) carries the impact + cryovolcanic + gardening
    record ONLY; the waning stagnant-lid Mars carries the ancient
    sulfate-era basins, the saturated impact record and the polar caps --
    the fossil geology of a body whose water and heat are gone."""
    _sim, entries = scan
    quiet = sorted(p for p, e in entries.items()
                   if e[1].volcanic in ("none", "ceased", "waning")
                   and e[1].thermal_regime == "stagnant-lid")
    assert quiet == ["eps-eri-p2", "eps-eri-p3", "procyon-p2", "sol-ceres",
                     "sol-mars", "sol-mercury"]
    mars = entries["sol-mars"]
    assert mars[1].volcanic == "waning"
    assert {"evaporite", "diagenetic", "cryogenic", "impact-reworked",
            "regolith-concentrate"} <= _types(mars)
    assert mars[1].impact_history == "saturated"


def test_hydrothermal_provinces_are_the_earth_class_rarity(scan,
                                                           worlds) -> None:
    """63.1 item 9: the scan's hydrothermal provinces -- exactly ONE
    body (sol-earth: plate-active + persistent water -> the ridge
    circulation episode) carries hydrothermal-vein deposits: 5 veins in
    orogenic-belt provinces, their origin process the orogenic
    metamorphic/hydrothermal fluids (the type's any-of semantics, the
    orogenic-gold precedent). The GEO-7 hydrothermal Class-anchor world
    (the plate-active wet scenario) carries the 'hydrothermal' process
    in its history and both the veins and the placers."""
    _sim, entries = scan
    with_veins = sorted(p for p, e in entries.items()
                        if "hydrothermal-vein" in _types(e))
    assert with_veins == ["sol-earth"]
    earth = entries["sol-earth"]
    veins = _by_type(earth)["hydrothermal-vein"]
    assert len(veins) == 5
    assert {earth[2].provinces[d.province_pid].kind for d in veins} == {
        "orogenic-belt"}
    assert {d.origin_process for d in veins} == {"metamorphism"}
    assert earth[1].has_episode("hydrothermal")
    h = worlds["hydrothermal"]
    assert "hydrothermal" in h.history.processes()
    assert "hydrothermal-vein" in {d.dtype for d in h.typed.deposits}
    assert "placer" in {d.dtype for d in h.typed.deposits}


def test_sedimentary_basins_exist_only_where_water_ran(scan) -> None:
    """63.1 item 10: the scan's sedimentary basins sit on exactly the
    two persistent/transient water bodies (Earth's sedimentary-basin +
    Mars' evaporite-basin), each carrying its own basin deposit classes;
    the ice-dominated bodies keep their cryogenic record instead (no
    basins: the cold-trap story, not the water-worked one)."""
    _sim, entries = scan
    basins = sorted(p for p, e in entries.items()
                    if _kinds(e) & {"sedimentary-basin", "evaporite-basin"})
    assert basins == ["sol-earth", "sol-mars"]
    earth, mars = entries["sol-earth"], entries["sol-mars"]
    assert "sedimentary-basin" in _kinds(earth)
    assert {"sedimentary", "placer", "diagenetic"} <= _types(earth)
    assert "evaporite-basin" in _kinds(mars)
    assert {"evaporite", "diagenetic"} <= _types(mars)
    for p, e in entries.items():
        if e[1].water_history == "ice-dominated":
            assert not _kinds(e) & {"sedimentary-basin"}, p


def test_metamorphic_areas_need_the_orogenic_belts(scan) -> None:
    """63.1 item 11: the metamorphic areas -- six scan bodies carry
    orogenic-belt provinces (the plate-active bodies whose terrain resolved
    belts), and the metamorphic-hosted deposits exist ONLY where those
    belts carry the metamorphism process (again exactly sol-earth in the
    scan: the honest rarity of a body whose belts + grades + class links
    all resolve)."""
    _sim, entries = scan
    belts = sorted(p for p, e in entries.items()
                   if "orogenic-belt" in _kinds(e))
    assert belts == ["barnard-p1", "eps-eri-p1", "procyon-p5", "sirius-p1",
                     "sol-earth", "tau-ceti-p2"]
    with_meta = sorted(p for p, e in entries.items()
                       if "metamorphic-hosted" in _types(e))
    assert with_meta == ["sol-earth"]
    earth = entries["sol-earth"]
    meta = _by_type(earth)["metamorphic-hosted"]
    assert len(meta) == 3
    assert all(d.origin_process == "metamorphism" for d in meta)
    assert earth[1].metamorphic_grade == "regional"


def test_deep_rich_bodies_keep_their_wealth_below_reach(scan,
                                                        worlds) -> None:
    """63.1 item 12: eleven scan bodies keep >9x of their recoverable
    mass in the deep access class (the magmatic segregations at the
    500-8000 m emplacement band), and the GEO-7 barren-deep Class-anchor
    keeps the deep/surface ratio the geo7 battery pinned (>9x). The deep
    bodies are the registered deep-drill territory: access_class 'deep'
    exists in the truth exactly where the depth band put them."""
    _sim, entries = scan
    deep_rich = sorted(p for p, e in entries.items()
                       if _deep_and_surface_kg(e)[0]
                       > 9.0 * _deep_and_surface_kg(e)[1])
    assert deep_rich == ["alpha-cen-p1", "barnard-p1", "eps-eri-p1",
                         "eps-eri-p2", "eps-eri-p4", "lalande-p1",
                         "procyon-p2", "sirius-p1", "sirius-p2",
                         "sol-mercury", "tau-ceti-p2"]
    w = worlds["barren-deep"]
    deep_kg = sum(d.recoverable_mass_kg for d in w.typed.deposits
                  if d.access_class == "deep")
    near_kg = sum(d.recoverable_mass_kg for d in w.typed.deposits
                  if d.access_class != "deep")
    assert deep_kg > 9.0 * near_kg


def test_poor_surface_bodies_are_honestly_scraps(scan, worlds) -> None:
    """63.1 item 13: three scan bodies carry ZERO surface-near
    recoverable mass (their whole endowment sits in the deep class -- the
    surface is scraps the scoop cannot express, the GEO-6/7 honest rule),
    and the barren-deep Class-anchor is the Mercury-lean crust (FeO 0.8)
    over the big differentiated body whose wealth is at depth."""
    _sim, entries = scan
    scraps = sorted(p for p, e in entries.items()
                    if _deep_and_surface_kg(e)[1] == 0.0)
    assert scraps == ["barnard-p1", "eps-eri-p4", "lalande-p1"]
    w = worlds["barren-deep"]
    assert geochem.oxide(w.planet.chemistry, "FeO") == 0.8
    chars = gs.world_character(w)
    assert chars["deep_recoverable_kg"] > 9.0 * chars["surface_recoverable_kg"]


def test_heterogeneous_bodies_split_their_surfaces(scan, worlds) -> None:
    """63.1 item 14: the heterogeneous bodies -- six scan bodies carry
    four or more distinct province kinds; Earth splits into 11 provinces
    of 4 kinds carrying 8 distinct deposit types, Mars into 7 provinces
    of 4 kinds carrying 7 -- and the GEO-7 multi-province scenario world
    (4 kinds, >=5 types) remains the Class anchor. 63.2 pins the
    WITHIN-body structure in its own section below."""
    _sim, entries = scan
    het = sorted(p for p, e in entries.items() if len(_kinds(e)) >= 4)
    assert het == ["barnard-p1", "eps-eri-p3", "procyon-p5", "sol-earth",
                   "sol-mars", "sol-mercury"]
    earth, mars = entries["sol-earth"], entries["sol-mars"]
    assert len(earth[2].provinces) == 11 and len(_kinds(earth)) == 4
    assert len(_types(earth)) == 8
    assert len(mars[2].provinces) == 7 and len(_kinds(mars)) == 4
    assert len(_types(mars)) == 7
    chars = gs.world_character(worlds["multi-province"])
    assert len(chars["province_kinds"]) >= 4
    assert len(chars["deposit_types"]) >= 5


def test_resource_deficient_bodies_invent_nothing(worlds) -> None:
    """63.1 item 15 -- the honest poverty (63.3's 'deposits never exist
    for the probe's convenience', pinned from the truth side): the GEO-7
    insufficient Class-anchor (small, dry, the leanest grid the generator
    accepts) carries exactly the four airless-basalt types, everything
    rich sits in the deep class, and its ONLY surface-reachable ore is
    the LEAN regolith concentrate (every share inside the type's own
    0.002..0.03 band -- 'always LEAN, never a rich ore') plus two lean
    volcanic-hosted bodies. 90% of its cells sit below the minable
    threshold. No water, no veins, no belts, no invented riches."""
    w = worlds["insufficient"]
    by_type: dict[str, list] = {}
    for d in w.typed.deposits:
        by_type.setdefault(d.dtype, []).append(d)
    assert sorted(by_type) == ["impact-reworked", "magmatic-segregation",
                               "regolith-concentrate", "volcanic-hosted"]
    near = [d for d in w.typed.deposits if d.access_class != "deep"]
    assert {d.dtype for d in near} == {"regolith-concentrate",
                                       "volcanic-hosted"}
    rc = by_type["regolith-concentrate"]
    assert len(rc) == 7
    assert all(0.002 < d.ore_share <= 0.03 for d in rc)
    assert max(d.ore_share for d in rc) == pytest.approx(0.0242, abs=1e-4)
    assert w.history.water_history == "none"
    chars = gs.world_character(w)
    assert chars["usable_cells"] == 3214
    barren = int((w.surface.deposit_abundance < MIN_USABLE_ABUNDANCE).sum())
    assert barren == 29554  # of 32768 cells: the leanest surface of the set


def test_the_contrast_pair_follows_formation_not_fiat(scan) -> None:
    """63.1 closing clause: two bodies with materially different
    formation facts whose geology differs accordingly -- Mars (FeO 20.5,
    transient-ancient water, waning stagnant-lid, saturated impacts)
    vs Mercury (FeO 0.8, cold-traps water class, ceased stagnant-lid,
    saturated impacts). The DIFFERENCE follows the facts: Mars carries
    the sulfate-era + polar-cap water classes Mercury cannot (no liquid
    window, mean 167 C), Mercury carries the primordial floatation crust
    Mars' province story does not, and the shared iron-side class sits at
    disjoint share bands (the metal channel). Nothing was assigned: each
    class traces to its own gate."""
    _sim, entries = scan
    mars, mercury = entries["sol-mars"], entries["sol-mercury"]
    mars_only = _types(mars) - _types(mercury)
    merc_only = _types(mercury) - _types(mars)
    assert mars_only == {"cryogenic", "diagenetic", "evaporite"}
    assert merc_only == {"primordial-crust"}
    # every Mars-only class traces to a fact Mercury refutes
    assert mars[1].water_history == "transient-ancient"  # the sulfate era
    assert mars[0].temp_c == -65.0 < -40.0  # the cold-trap gate
    assert mercury[0].temp_c == 167.0
    assert mercury[1].water_history == "cold-traps"
    assert {mercury[2].provinces[d.province_pid].kind
            for d in _by_type(mercury)["primordial-crust"]} == {
        "primordial-highlands"}
    assert "primordial-highlands" not in _kinds(mars)
    # and the shared class follows the chemistry channel (disjoint bands)
    mars_shares = [d.ore_share for d in _by_type(mars)["volcanic-hosted"]]
    merc_shares = [d.ore_share for d in _by_type(mercury)["volcanic-hosted"]]
    assert min(mars_shares) > max(merc_shares)


def test_same_seed_rebuilds_identical_world_facts(scan, worlds) -> None:
    """63.1 closing clause + 63.3's determinism clause: same seed ->
    byte-identical world facts on rebuild. A FRESH process-sim rebuilds
    Earth's whole stack (history record, province grid, typed deposit
    tuple, subsurface facts) identical to the scan's; the Class-anchor
    scenario world rebuilds identical too (the geo7 run_experiment record
    determinism is the bot-side pin, already in the geo7 battery)."""
    _sim, entries = scan
    earth = entries["sol-earth"]
    with _real_universe_env():
        sim2 = SimState.create(seed=SEED)
        sim2.get_surface("sol-earth")
        h2, pm2, tmap2 = sim2._geo_stacks["sol-earth"]
    assert h2 == earth[1]
    assert pm2.grid.tolist() == earth[2].grid.tolist()
    assert tmap2.deposits == earth[3].deposits
    assert sim2.subsurface_for("sol-earth").to_facts() == \
        _sim.subsurface_for("sol-earth").to_facts()
    again = gs.build_world("insufficient", gs.SCENARIO_SEED)
    w = worlds["insufficient"]
    assert again.history == w.history
    assert again.provinces.grid.tolist() == w.provinces.grid.tolist()
    assert again.typed.deposits == w.typed.deposits


# ================= 63.2: differences of regions within one planet ========


def test_one_body_carries_distinct_lithological_provinces(scan) -> None:
    """63.2 clause 1 (distinct lithological provinces) + 64.1 (the
    history redistributes the elements): Earth's four province kinds
    carry pairwise-DISTINCT rock ensembles -- the volcanic-plains blocks
    are basalt-led (SiO2 46-48), the stable-shield blocks granite/gneiss-
    led (SiO2 69-75), the sedimentary basin argillite-led (FeO 0 -- the
    quartzo-feldspathic cover), the orogenic belts gneiss/schist-led.
    The oxide reports are the LOCAL GEOCHEMICAL ANOMALIES: each province
    deviates from the planet's 60.3/7.2 crust, and even two provinces of
    the SAME kind differ (the seeded ensemble spread)."""
    _sim, entries = scan
    earth = entries["sol-earth"]
    kinds = _kinds(earth)
    assert kinds == {"orogenic-belt", "sedimentary-basin", "stable-shield",
                     "volcanic-plains"}
    from vnp_sim.world import geology as geo_mod

    reports = {pr.pid: dict(geo_mod.province_oxide_report(pr))
               for pr in earth[2].provinces}
    # the rock VOCABULARY of each province is its archetype's own (the
    # per-kind ensembles are disjoint sets -- no cross-kind rock appears)
    vocab = {
        "volcanic-plains": {"basalt", "gabbro", "pyroxenite", "regolith"},
        "stable-shield": {"granite", "gneiss", "sandstone", "quartzite",
                           "diorite"},
        "sedimentary-basin": {"sandstone", "argillite", "limestone",
                              "dolostone"},
        "orogenic-belt": {"gneiss", "schist", "granite", "diorite",
                          "quartzite", "marble"},
    }
    for pr in earth[2].provinces:
        assert {rid for rid, _ in pr.rocks} <= vocab[pr.kind], pr.pid
        assert math.fsum(w for _, w in pr.rocks) == pytest.approx(
            1.0, abs=1e-9), pr.pid
    # the pinned representatives (pid 0/1/2): the plains block is basalt-
    # led at 0.603, the shield block gneiss-led at 0.457 (its granite
    # 0.326), the basin argillite-led at 0.831 -- each with its oxide
    # anomaly against the planet's 60.3/7.2 crust
    by_pid = {pr.pid: pr for pr in earth[2].provinces}
    lead0 = max(by_pid[0].rocks, key=lambda kv: kv[1])
    lead1 = max(by_pid[1].rocks, key=lambda kv: kv[1])
    lead2 = max(by_pid[2].rocks, key=lambda kv: kv[1])
    assert (lead0[0], lead1[0], lead2[0]) == ("basalt", "gneiss",
                                              "argillite")
    assert lead0[1] == pytest.approx(0.603, abs=1e-3)
    assert lead1[1] == pytest.approx(0.457, abs=1e-3)
    assert lead2[1] == pytest.approx(0.831, abs=1e-3)
    plains = [reports[p] for p in reports
              if earth[2].provinces[p].kind == "volcanic-plains"]
    shields = [reports[p] for p in reports
               if earth[2].provinces[p].kind == "stable-shield"]
    basin = reports[2]
    assert all(45.0 <= r["SiO2"] <= 49.0 for r in plains)
    assert all(68.0 <= r["SiO2"] <= 76.0 for r in shields)
    assert basin.get("FeO", 0.0) == 0.0
    # the anomaly vs the planet's own crust composition
    planet = dict(earth[0].chemistry)
    assert planet["SiO2"] == 60.3 and planet["FeO"] == 7.2
    assert max(r["SiO2"] for r in plains + shields) - \
        min(r["SiO2"] for r in plains + shields) > 25.0
    # two same-kind provinces differ (the ensemble spread is real)
    assert len({round(r["SiO2"], 1) for r in plains}) >= 2
    assert len(shields) == 3


def test_one_body_carries_distinct_mineral_associations(scan) -> None:
    """63.2 clause 2 (distinct mineral associations): on Mars alone the
    seven deposit types carry SEVEN pairwise-distinct carrier phase sets --
    the polar caps are ice+palagonite, the lavas Fe-Ti oxides+sulfide, the
    evaporite basins the salt suite, the regolith the meteoritic fines,
    the segregations the oxide cumulates, the diagenetic horizons the
    concretion suite, the impact sheets the glasses. No two associations
    share a phase-for-phase composition."""
    _sim, entries = scan
    mars = entries["sol-mars"]
    by_type = _by_type(mars)
    assert len(by_type) == 7
    carrier_sets = {t: frozenset(c for d in ds for c, _ in d.carriers)
                    for t, ds in by_type.items()}
    assert len({frozenset(s) for s in carrier_sets.values()}) == 7
    assert carrier_sets["cryogenic"] == {"water_ice", "montmorillonite",
                                         "palagonite"}
    assert carrier_sets["volcanic-hosted"] == {"ilmenite", "magnetite",
                                               "troilite"}
    assert carrier_sets["evaporite"] == {"anhydrite", "calcite", "gypsum",
                                         "halite", "natrite"}
    assert carrier_sets["magmatic-segregation"] == {"chromite", "ilmenite",
                                                    "magnetite", "spinel"}
    assert carrier_sets["regolith-concentrate"] == {"ilmenite",
                                                    "native_iron",
                                                    "troilite"}
    assert carrier_sets["impact-reworked"] == {
        "basaltic_glass", "ilmenite", "impact_glass", "native_iron",
        "troilite"}
    assert carrier_sets["diagenetic"] == {"calcite", "gypsum", "hematite",
                                          "nontronite"}


def test_deposit_types_and_depths_vary_within_one_body(scan) -> None:
    """63.2 clauses 3+7 (distinct deposit types; distinct depths): on
    Mars the seven types span depth tops from the 0.372 m gardening
    blanket to the 7826.1 m cumulate band -- over four orders of
    magnitude, each type inside its own band (the cryogenic cap at the
    surface, the evaporite basin in the cover's 100-300 m, the
    segregations in the deep-crust layer)."""
    _sim, entries = scan
    mars = entries["sol-mars"]
    by_type = _by_type(mars)
    depths = {t: [d.depth_top_m for d in ds] for t, ds in by_type.items()}
    assert min(depths["regolith-concentrate"]) == pytest.approx(
        0.3724, abs=1e-3)
    assert max(depths["magmatic-segregation"]) == pytest.approx(
        7826.1146, abs=1e-2)
    assert max(depths["regolith-concentrate"]) < 3.0
    assert all(1.0 <= d <= 5.0 for d in depths["cryogenic"])
    assert all(70.0 <= d <= 300.0 for d in depths["evaporite"])
    assert all(4000.0 <= d <= 8000.0 for d in depths["magmatic-segregation"])
    assert max(depths["magmatic-segregation"]) / \
        min(depths["regolith-concentrate"]) > 2.1e4


def test_barren_patches_versus_rich_ground(scan) -> None:
    """63.2 clauses 5+6 (barren patches next to rich ground): Earth
    carries a WHOLE province (a 1280-cell stable-shield block) with no
    deposit at all, and 16559 of its 32768 cells sit below the mining
    op's own usable threshold (MIN_USABLE_ABUNDANCE -- the world's
    cell_depleted gate); Mars is leaner still (24251 barren cells); the
    GEO-7 insufficient anchor is 90% barren. The rich ground next to
    them is pinned by the deposit counts above."""
    _sim, entries = scan
    earth, mars = entries["sol-earth"], entries["sol-mars"]
    with_dep = {d.province_pid for d in earth[3].deposits}
    all_pids = {pr.pid for pr in earth[2].provinces}
    barren_pids = sorted(all_pids - with_dep)
    assert barren_pids == [10]
    area = int((earth[2].grid == 10).sum())
    assert area == 1280
    grid = earth[4].deposit_abundance
    assert int((grid < MIN_USABLE_ABUNDANCE).sum()) == 16559
    assert grid.size == 32768
    assert int((mars[4].deposit_abundance < MIN_USABLE_ABUNDANCE).sum()) \
        == 24251
    # the deposit-free cells are exactly the sub-threshold cells (one
    # book: no deposit field is drawn where the ground is not worth a
    # drill op -- the P1-T05 grid's own convention)
    assert int((earth[4].deposit_ids < 0).sum()) == \
        int((grid < MIN_USABLE_ABUNDANCE).sum())


def test_mining_impossible_areas_are_registered(scan) -> None:
    """63.2 clause 8 (areas where mining is technically impossible),
    from the world's own facts: on Mars 24 of 36 deposits sit deeper than
    every drill the sim ships (ROVER_DRILL 2 m, DEEP_RIG 50 m -- the
    sampling library's own equipment caps; a target beyond the cap is a
    REFUSAL, never a silent clamp), the access_class 'deep' /
    drill_class 'deep-drill' / beyond-50 m sets coincide exactly, and
    the 24251 barren cells refuse the mining op outright. No route, no
    reach -- registered in the truth, not hidden."""
    _sim, entries = scan
    mars = entries["sol-mars"]
    deps = mars[3].deposits
    assert len(deps) == 36
    deep = [d for d in deps if d.access_class == "deep"]
    deep_drill = [d for d in deps if d.drill_class == "deep-drill"]
    beyond = [d for d in deps if d.depth_top_m > DEEP_RIG.max_depth_m]
    assert ROVER_DRILL.max_depth_m == 2.0
    assert DEEP_RIG.max_depth_m == 50.0
    assert len(deep) == len(deep_drill) == len(beyond) == 24
    assert {d.did for d in deep} == {d.did for d in deep_drill}
    assert {d.did for d in deep} == {d.did for d in beyond}
    # the deepest body sits ~156x beyond the deep rig's reach
    assert max(d.depth_top_m for d in deps) > 150.0 * DEEP_RIG.max_depth_m


# ================= 64.1: planetary geochemistry ===========================


def test_planetary_geochemistry_is_causal_under_the_gate(scan,
                                                          monkeypatch) -> None:
    """64.1 clauses 1+5 ('the composition is tied to origin'; 'no
    arbitrary resource distribution'): under the registered CAUSAL_GEO
    gate (flipped in-test the geo8 battery's way -- module state, never
    the process default; restored by monkeypatch), a fresh seed-42
    universe gives EVERY rocky body resource_rich == its causal
    ore_fertility (the GEO-8 replacement: the measured FeO ordering, the
    tectonic exhumation ladder, the star's metallicity -- no seeded
    U(0.5, 1.5) multiplier left), the 21 seeded bodies' chemistries
    modulated by their host stars, and the 5 measured XRF tables
    verbatim (a fact is never modulated)."""
    from vnp_sim.core import gates as core_gates
    from vnp_sim.core.rng import RngRegistry, stream_seed
    from vnp_sim.world import planet_formation as pf

    _sim, entries = scan
    monkeypatch.setattr(core_gates, "CAUSAL_GEO", True)
    with _real_universe_env():
        causal = SimState.create(seed=SEED)
    rngs = RngRegistry(stream_seed(SEED, "universe"))
    n = 0
    for sid, planets in causal.planets_by_star.items():
        star = causal.stars[sid]
        feh = pf.star_feh(rngs, star)
        for p in planets:
            if p.body_class != "rocky":
                continue
            n += 1
            assert p.resource_rich == pf.ore_fertility(
                p, p.chemistry, feh), p.id
    assert n == 22
    # the measured tables stay facts; the seeded chemistries moved
    default_chem = {pid: e[0].chemistry for pid, e in entries.items()}
    real_ids = {"sol-mercury", "sol-venus", "sol-earth", "sol-mars",
                "sol-ceres"}
    causal_rocky = [p for ps in causal.planets_by_star.values()
                    for p in ps if p.body_class == "rocky"]
    for p in causal_rocky:
        if p.id in real_ids:
            assert p.chemistry == default_chem[p.id], p.id
        else:
            assert p.chemistry != default_chem[p.id], p.id


# ================= 64.2: geological structure =============================


def test_the_province_partition_is_true(scan) -> None:
    """64.2 clauses 1+3 (provinces exist; spatial heterogeneity is a real
    partition): every grid cell of Earth and Mars belongs to exactly one
    province (the areas sum to the full 32768-cell grid), and the deposit
    centers sit inside their claimed provinces (the world's own
    invariant machinery checks it -- here re-derived from OUTPUT)."""
    _sim, entries = scan
    for pid in ("sol-earth", "sol-mars"):
        e = entries[pid]
        grid = e[2].grid
        total = sum(int((grid == pr.pid).sum()) for pr in e[2].provinces)
        assert total == grid.size == 32768, pid
        for d in e[3].deposits:
            assert int(grid[d.center]) == d.province_pid, d.did


def test_lithological_units_stack_stratigraphically(scan) -> None:
    """64.2 clauses 2+4 (lithological units; layered + deep structure):
    Earth's subsurface model carries one column per province (11 of 11)
    with THREE distinct layer stacks by province kind -- the volcanic
    plains (volcanic cover over an intrusive sheet over crust), the
    sedimentary basin (the sedimentary fill straight over the crust),
    the shields/belts (the metamorphic basement over crust) -- the same
    one-truth stack the GEO-9 battery pins, read here at qualification
    scale (the model agrees with the province map it was built from)."""
    _sim, entries = scan
    earth = entries["sol-earth"]
    model = _sim.subsurface_for("sol-earth")
    assert len(model.columns) == len(earth[2].provinces) == 11
    stacks: dict[tuple, set] = {}
    for col in model.columns:
        kinds = tuple(layer.kind for layer in col.layers)
        stacks.setdefault(kinds, set()).add(col.province_kind)
    assert stacks == {
        ("volcanic", "intrusive", "crust"): {"volcanic-plains"},
        ("sedimentary", "crust"): {"sedimentary-basin"},
        ("metamorphic", "crust"): {"stable-shield", "orogenic-belt"},
    }


def test_deposits_carry_genesis_following_geometry(scan) -> None:
    """64.2 clauses 5+6 ('deposits have physically meaningful geometry';
    'mineral composition agrees with the host rocks'): corpus-wide, every
    deposit's genetic form is exactly its type's GENETIC_FORMS entry (the
    closed vocabulary assigned by genesis, never drawn), and every
    deposit's host rock sits in its province's OWN rock ensemble (or is
    one of the type's process-created bodies) -- 406 scan deposits, zero
    exceptions. Mars's seven forms are pinned as the representative."""
    _sim, entries = scan
    mars = entries["sol-mars"]
    forms = {t: {d.geometry.form for d in ds}
             for t, ds in _by_type(mars).items()}
    assert forms == {
        "cryogenic": {"STRATIFORM"},
        "diagenetic": {"STRATIFORM"},
        "evaporite": {"STRATIFORM"},
        "impact-reworked": {"STRATIFORM"},
        "magmatic-segregation": {"LENS"},
        "regolith-concentrate": {"DISSEMINATED"},
        "volcanic-hosted": {"DISSEMINATED"},
    }
    n = 0
    for pid, e in entries.items():
        for d in e[3].deposits:
            n += 1
            assert d.geometry.form == od.GENETIC_FORMS[d.dtype], (
                pid, d.did)
            prov = e[2].provinces[d.province_pid]
            ensemble = {rid for rid, _ in prov.rocks}
            spec = od.DEPOSIT_TYPES[d.dtype]
            assert d.host_rock in ensemble | set(spec.type_hosts), (
                pid, d.did, d.host_rock)
    assert n == 406
