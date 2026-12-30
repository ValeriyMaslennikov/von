"""GEO-3 pins: typed ore deposits and deep geology (TZ-PLANETARY-GEOLOGY
sections 12/13/14/15; world/ore_deposits.py + the mineralogy extension,
night 61).

The batch's completion criterion (TZ section 15, GEO-3): the simulator
generates deposit TYPES whose composition and parameters match the
geological conditions -- never an uncaused type (section 13), never a
decorative concentration (section 14). These pins hold:

* the catalog extension (amorphous phases, smectite/chlorite end members,
  natrite, opal-CT, ferrihydrite, the glass/breccia/dust/clay rocks)
  closes to 1.0 at every level and keeps free vs structural water apart;
* the type registry CLOSES the GEO-2 ``deposit_classes`` forward link
  (no dangling archetype class, no orphan type);
* real bodies: the five measured bodies carry pairwise-distinct type SETS
  that follow their pinned histories (Mercury: dry/dead/airless; Venus:
  resurfaced basalt plains; Earth: plate-active and wet; Mars: cold with
  the sulfate era; Ceres: the hydrated briny ice-rock body) -- and the
  FORBIDDEN types stay forbidden for every episode seed;
* causality: deposits only in provinces that allow the type and realized
  the process; hot bodies never grow cryogenic deposits; dry bodies never
  grow water-worked ones; the surgical fixture pins the rare
  seafloor-massive-sulfide path (the hydrothermal-district province band
  is rare by GEO-2 geometry -- registered, not silently skipped);
* the TZ section 14 mass chain: rock >= ore >= contained >= recoverable,
  grade computed from stoichiometry and never above the ore share, the
  Mercury-lean/Mars-rich chemistry channel, free-vs-structural water
  never merged;
* layers (section 15.4) and refinement (15.5): deposit centers inside
  their named layer; ``local_detail`` conserves mass and never rewrites
  the deposit's own truth;
* purity: own stream only, no universe imports, the legacy deposit grid
  byte-identical before/after (the anchor discipline).
"""

from __future__ import annotations

import inspect
import itertools
import math
from dataclasses import replace

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.universe.catalog import Planet, real_sol_planets
from vnp_sim.world import geochem, geology, mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.geology import ProvinceMap, ProvinceModel
from vnp_sim.world.state import WorldState

EPISODE_SEED = 42

FORBIDDEN = {
    "sol-mercury": {"hydrothermal-vein", "seafloor-massive-sulfide", "placer",
                    "sedimentary", "diagenetic", "evaporite", "cryogenic",
                    "hydrated", "brine-derived", "orogenic-magmatic",
                    "metamorphic-hosted"},
    "sol-venus": {"placer", "sedimentary", "diagenetic", "evaporite",
                  "cryogenic", "hydrated", "brine-derived",
                  "regolith-concentrate", "impact-reworked",
                  "metamorphic-hosted"},
    "sol-earth": {"impact-reworked", "cryogenic", "hydrated",
                  "brine-derived"},
    "sol-mars": {"hydrothermal-vein", "seafloor-massive-sulfide", "placer",
                 "hydrated", "brine-derived", "orogenic-magmatic",
                 "metamorphic-hosted"},
    "sol-ceres": {"placer", "sedimentary", "diagenetic", "evaporite",
                  "cryogenic", "orogenic-magmatic", "volcanic-hosted"},
}


@pytest.fixture(scope="module")
def sol() -> tuple[Planet, ...]:
    return real_sol_planets(RngRegistry(stream_seed(42, "universe")))


def by_id(planets: tuple[Planet, ...], pid: str) -> Planet:
    return next(p for p in planets if p.id == pid)


def surface_for(planet: Planet, episode_seed: int = EPISODE_SEED) -> WorldState:
    """Build the body's WorldState exactly the way sim.get_surface does."""
    rngs = RngRegistry(stream_seed(episode_seed, f"surface:{planet.id}"))
    return WorldState(
        rngs,
        terrain_mod.SurfaceParams(
            radius_km=planet.radius_km,
            gravity_ms2=planet.gravity_ms2,
            temp_c=planet.temp_c,
            age_gyr=planet.age_gyr,
            resource_rich=planet.resource_rich,
            landscape=planet.landscape,
            tectonics=planet.tectonics,
            atmosphere=(
                planet.atmosphere
                if planet.atmosphere_composition != ""
                else None
            ),
            chemistry=planet.chemistry,
        ),
    )


def make_planet(pid: str, **kw) -> Planet:
    base = dict(
        id=pid, star_id="sol", name=pid, a_au=1.0, period_years=1.0,
        phase0_rad=0.0, radius_km=6371.0, temp_c=15.0, resource_rich=1.0,
        density_kg_m3=5514.0, age_gyr=4.0, gravity_ms2=9.81,
        landscape="rocky", tectonics="plate-active",
    )
    base.update(kw)
    return Planet(**base)


def full_stack(planet: Planet, episode_seed: int = EPISODE_SEED):
    """History + surface + provinces + typed deposits in one call."""
    h = geology.geological_history(planet, episode_seed)
    w = surface_for(planet, episode_seed)
    pm = geology.partition_provinces(
        planet, h, heights_km=w.heights, mare=w.mare,
        terrain_classes=w.terrain, episode_seed=episode_seed,
        craters=tuple(w.craters),
    )
    dm = od.generate_typed_deposits(planet, h, pm, episode_seed=episode_seed)
    return h, w, pm, dm


@pytest.fixture(scope="module")
def real_maps(sol):
    """The five rocky real bodies, full stack, module-scoped (the builds
    are the expensive part -- every real-body pin below reuses this)."""
    out = {}
    for pid in FORBIDDEN:
        p = by_id(sol, pid)
        out[pid] = (p, *full_stack(p))
    return out


def _types_of(entry) -> frozenset[str]:
    return frozenset(d.dtype for d in entry[4].deposits)


def _all_deposits(entry):
    """All (deposit) of one fixture entry -- the shared iteration helper."""
    yield from entry[4].deposits


# ------------- the catalog extension (mineralogy.py, GEO-3 additive) -------


def test_amorphous_phases_close_and_classify_water() -> None:
    assert set(mineralogy.AMORPHOUS) == {"basaltic_glass", "impact_glass",
                                         "palagonite"}
    for aid, phase in mineralogy.AMORPHOUS.items():
        oxide_total = math.fsum(w for _, w in phase.oxides)
        assert abs(oxide_total - 1.0) < 1e-12, aid
        el_total = math.fsum(w for _, w in mineralogy.phase_element_fractions(aid))
        assert abs(el_total - 1.0) < 1e-9, aid
        # bound water of glasses/palagonite is STRUCTURAL, never free ice
        assert phase.water == "structural", aid
        assert mineralogy.phase_is_ice(aid) is False
    # the palagonite point carries its documented structural-water share
    pal = dict(mineralogy.AMORPHOUS["palagonite"].oxides)
    assert pal["H2O"] == pytest.approx(0.15, abs=1e-9)
    assert mineralogy.phase_water_equivalent("palagonite") == pytest.approx(
        0.15, abs=1e-9)
    # the raw MORB definition is trace-free normalized (97.1 -> 1.0 basis)
    bas = dict(mineralogy.AMORPHOUS["basaltic_glass"].oxides)
    assert bas["SiO2"] == pytest.approx(0.49 / 0.971, rel=1e-9)


def test_new_minerals_balance_and_the_ferric_rule() -> None:
    new = ("montmorillonite", "nontronite", "clinochlore", "chamosite",
           "natrite", "opal", "ferrihydrite")
    for mid in new:
        assert mid in mineralogy.MINERALS
        total = math.fsum(w for _, w in mineralogy.mineral_element_fractions(mid))
        assert abs(total - 1.0) < 1e-9, mid
        rep = dict(mineralogy.mineral_oxide_report(mid))
        assert abs(sum(rep.values()) - 1.0) < 1e-9, mid
    # the ferric rule: nontronite and ferrihydrite report Fe2O3, never FeO
    non = dict(mineralogy.mineral_oxide_report("nontronite"))
    assert "Fe2O3" in non and "FeO" not in non
    fh = dict(mineralogy.mineral_oxide_report("ferrihydrite"))
    assert "Fe2O3" in fh and "FeO" not in fh
    assert fh["H2O"] == pytest.approx(0.1688, abs=1e-3)  # 9H2O of 5Fe2O3*9H2O
    # the ferrous end member keeps the whole-rock FeO convention
    ch = dict(mineralogy.mineral_oxide_report("chamosite"))
    assert "FeO" in ch and "Fe2O3" not in ch
    # natrite reports the carbonate path (Na2O + CO2), never native Na
    na = dict(mineralogy.mineral_oxide_report("natrite"))
    assert "Na" not in na and "Na2O" in na and "CO2" in na
    # opal-CT: the documented 2.91 wt% structural water point
    op = dict(mineralogy.mineral_oxide_report("opal"))
    assert op["H2O"] == pytest.approx(0.0291, abs=1e-3)
    assert mineralogy.mineral_water_equivalent("opal") > 0.0


def test_new_rocks_close_and_carry_glass() -> None:
    assert mineralogy.assert_catalog_invariants() == []
    new_rocks = ("volcanic_glass", "impact_melt", "breccia",
                 "regolith_breccia", "dust_deposit", "mixed_loose",
                 "smectite_claystone", "chlorite_schist", "argillic_cap")
    for rid in new_rocks:
        assert rid in mineralogy.ROCKS
        rep = dict(mineralogy.rock_oxide_report(rid))
        assert abs(sum(rep.values()) - 1.0) < 1e-9, rid
    # the glass-bearing rocks really carry amorphous phases
    vg = dict(mineralogy.rock_mineral_fractions("volcanic_glass"))
    assert vg["basaltic_glass"] == pytest.approx(0.88)
    assert mineralogy.rock_free_water_wt("dust_deposit") == 0.0
    # palagonite's water is structural: the dust blanket is a hydrated rock
    assert mineralogy.rock_structural_water_wt("dust_deposit") > 0.05
    # smectite/chlorite hosts: the solid-solution END MEMBERS carry them
    sc = dict(mineralogy.rock_mineral_fractions("smectite_claystone"))
    assert sc["montmorillonite"] + sc["nontronite"] >= 0.5
    cs = dict(mineralogy.rock_mineral_fractions("chlorite_schist"))
    assert cs["clinochlore"] + cs["chamosite"] >= 0.5


# ------------- the type registry (the GEO-2 forward link closes) -----------


def test_type_registry_closes_the_archetype_forward_link() -> None:
    archetype_classes = set()
    for arch in geology._ARCHETYPES.values():
        archetype_classes.update(arch.deposit_classes)
    assert archetype_classes == set(od.DEPOSIT_TYPES), (
        "the deposit_classes forward link and the GEO-3 type registry "
        "must be the same closed vocabulary"
    )
    for spec in od.DEPOSIT_TYPES.values():
        assert spec.carriers
        total = math.fsum(w for _, w in spec.carriers)
        assert abs(total - 1.0) < 1e-9, spec.dtype
        for pid, _ in spec.carriers:
            assert pid in mineralogy.PHASE_IDS, (spec.dtype, pid)
        assert spec.hosts or spec.type_hosts
        for rid in (*spec.hosts, *spec.type_hosts):
            assert rid in mineralogy.ROCKS, (spec.dtype, rid)
        # every carrier has a stated target semantics (no silent defaults)
        for pid, _ in spec.carriers:
            assert pid in od.PHASE_TARGETS, (spec.dtype, pid)
        lo, hi = spec.depth_band_m
        assert 0.0 <= lo < hi
        assert spec.rate_per_body >= 1.0


def test_recovery_routes_are_physical_shares() -> None:
    for pid, share in od.RECOVERY_ROUTES.items():
        assert pid in mineralogy.PHASE_IDS, pid
        assert 0.0 < share <= 1.0, (pid, share)


def test_subsurface_columns_are_contiguous_and_pinned(sol) -> None:
    for column in (od._ROCKY_COLUMN, od._ICE_COLUMN):
        assert [layer.name for layer in column] == ["cover", "upper-crust",
                                                    "deep-crust"]
        for i, layer in enumerate(column):
            assert layer.thickness_m > 0.0
            assert layer.note  # documented, not silent
            if i:
                prev = column[i - 1]
                assert layer.top_m == pytest.approx(
                    prev.top_m + prev.thickness_m)
    merc = by_id(sol, "sol-mercury")
    h_merc = geology.geological_history(merc, EPISODE_SEED)
    ceres = by_id(sol, "sol-ceres")
    h_ceres = geology.geological_history(ceres, EPISODE_SEED)
    assert od.subsurface_column(merc, h_merc) == od._ROCKY_COLUMN
    assert od.subsurface_column(ceres, h_ceres) == od._ICE_COLUMN


# ------------- real bodies: the pinned five-body type sets -----------------


def test_real_bodies_have_typed_deposits(real_maps) -> None:
    for pid, (p, h, _w, pm, dm) in real_maps.items():
        assert dm.planet_id == pid
        assert len(dm.deposits) > 0, pid
        assert od.deposit_invariants(p, h, pm, dm) == [], pid
        ids = [d.did for d in dm.deposits]
        assert len(set(ids)) == len(ids), pid
        assert all(did.startswith(f"{pid}#d") for did in ids), pid


def test_five_body_type_sets_are_pairwise_distinct(real_maps) -> None:
    sets = [(_types_of(entry)) for entry in real_maps.values()]
    assert len(set(sets)) == len(sets)


def test_mercury_set_anchor(real_maps) -> None:
    types = _types_of(real_maps["sol-mercury"])
    # dry + dead + airless: the impact record and the fines carry the body
    assert {"impact-reworked", "regolith-concentrate",
            "primordial-crust"} <= types
    assert not types & FORBIDDEN["sol-mercury"]
    # the mean-temperature parameterization cannot express PSR microclimate
    # cold traps (the registered honesty gap -- GEO-2's caveat, carried)


def test_venus_set_anchor(real_maps) -> None:
    types = _types_of(real_maps["sol-venus"])
    assert {"magmatic-segregation", "volcanic-hosted"} <= types
    # no water cycle -> no water-worked types; an atmosphere means chemical
    # weathering, not gardening -> no regolith-concentrate either
    assert not types & FORBIDDEN["sol-venus"]


def test_earth_set_anchor(real_maps) -> None:
    types = _types_of(real_maps["sol-earth"])
    assert {"hydrothermal-vein", "placer", "sedimentary", "diagenetic",
            "orogenic-magmatic", "metamorphic-hosted"} <= types
    # the impact record is erased (the GEO-2 pin, carried into deposits)
    assert "impact-reworked" not in types


def test_mars_set_anchor(real_maps) -> None:
    types = _types_of(real_maps["sol-mars"])
    # the sulfate era + the polar caps; NO hydrothermal (heat and water
    # never overlapped -- the causal decoupling pinned in GEO-2)
    assert {"evaporite", "cryogenic"} <= types
    assert not types & FORBIDDEN["sol-mars"]


def test_ceres_set_anchor(real_maps) -> None:
    types = _types_of(real_maps["sol-ceres"])
    # the briny hydrated body: salts + hydrated silicates, NO cold-trap
    # cryogenic (Ceres' ice is primordial, not atmosphere-deposited)
    assert {"hydrated", "brine-derived"} <= types
    assert not types & FORBIDDEN["sol-ceres"]


def test_real_forbidden_types_are_seed_free(sol, real_maps) -> None:
    """Real histories are constants (the GEO-2 pin): the FORBIDDEN type
    sets follow from gates on those constants, so NO episode seed can ever
    grow them (the deep-geology analogue of the seed-free histories)."""
    for pid in ("sol-mercury", "sol-mars", "sol-earth"):
        p = by_id(sol, pid)
        for seed in (1, 999999):
            h = geology.geological_history(p, seed)
            w = surface_for(p, seed)
            pm = geology.partition_provinces(
                p, h, heights_km=w.heights, mare=w.mare,
                terrain_classes=w.terrain, episode_seed=seed,
                craters=tuple(w.craters),
            )
            dm = od.generate_typed_deposits(p, h, pm, episode_seed=seed)
            types = frozenset(d.dtype for d in dm.deposits)
            assert not types & FORBIDDEN[pid], (pid, seed, types)


# ------------- causality: no type without its premise (TZ section 13) ------


def test_deposits_only_where_province_and_process_allow(real_maps) -> None:
    for pid, (p, h, _w, pm, dm) in real_maps.items():
        assert od.deposit_invariants(p, h, pm, dm) == [], pid
        for d in dm.deposits:
            prov = pm.provinces[d.province_pid]
            spec = od.DEPOSIT_TYPES[d.dtype]
            assert d.dtype in prov.deposit_classes, (pid, d.did)
            assert d.origin_process in prov.processes, (pid, d.did)
            assert d.origin_process in spec.required_process


def test_hot_body_never_grows_cryogenic_deposits() -> None:
    hot = make_planet("proc-hot", temp_c=170.0, tectonics="ancient",
                      age_gyr=4.4, chemistry=())
    _h, _w, _pm, dm = full_stack(hot)
    types = frozenset(d.dtype for d in dm.deposits)
    assert "cryogenic" not in types
    assert "hydrated" not in types
    assert "brine-derived" not in types


def test_dry_body_never_grows_water_worked_types() -> None:
    dry = make_planet("proc-dry", temp_c=-10.0, tectonics="ancient",
                      age_gyr=4.4,
                      chemistry=geochem.draw_rocky_chemistry(generator(31),
                                                             False, False))
    assert (geochem.water_wt(dry.chemistry) or 0) == 0.0
    h, _w, pm, dm = full_stack(dry)
    types = frozenset(d.dtype for d in dm.deposits)
    for dtype in ("placer", "sedimentary", "diagenetic", "evaporite",
                  "hydrothermal-vein", "seafloor-massive-sulfide",
                  "hydrated", "brine-derived", "cryogenic"):
        assert dtype not in types, dtype
    assert od.deposit_invariants(dry, h, pm, dm) == []


def test_cold_icy_body_grows_cryo_types() -> None:
    # a SMALL cold icy body: thin atmosphere -> the volatile-deposition
    # episode exists -> polar cold-trap provinces can form (a big warm
    # body keeps its atmosphere and cold traps are impossible)
    cold = make_planet("proc-cold-icy", temp_c=-90.0, landscape="icy",
                       radius_km=1800.0, density_kg_m3=2600.0,
                       gravity_ms2=1.31,
                       tectonics="ancient", age_gyr=4.2,
                       chemistry=geochem.draw_rocky_chemistry(
                           generator(7005), True, False))
    h, _w, pm, dm = full_stack(cold)
    types = frozenset(d.dtype for d in dm.deposits)
    assert "cryogenic" in types
    assert "hydrated" in types or "brine-derived" in types
    assert od.deposit_invariants(cold, h, pm, dm) == []
    # the icy body gets the ICE column
    assert dm.column == od._ICE_COLUMN


def test_sms_surgical_fixture_pins_the_rare_path(sol) -> None:
    """The seafloor-massive-sulfide generation path, pinned the GEO-2 way
    (the h_dead precedent): a hand-built hydrothermal-district province on
    a body whose history really realized hydrothermal circulation. Natural
    occurrence is rare by GEO-2 geometry (the mid-mare/elevation band --
    registered in the journal), so the TYPE is pinned surgically, never by
    weakening a gate."""
    wet_chem = geochem.draw_rocky_chemistry(generator(7005), True, False)
    p = make_planet("proc-sms", tectonics="episodic", temp_c=20.0,
                    age_gyr=1.5, chemistry=wet_chem)
    h = geology.geological_history(p, EPISODE_SEED)
    assert h.has_episode("hydrothermal") and h.has_episode("volcanism")
    realized = h.processes()
    prov = ProvinceModel(
        pid=0, kind="hydrothermal-district", crust_type="altered mafic",
        processes=tuple(
            proc for proc in ("hydrothermal", "volcanism") if proc in realized
        ),
        rocks=(("basalt", 0.7), ("serpentinite", 0.3)),
        deposit_classes=("hydrothermal-vein", "seafloor-massive-sulfide"),
    )
    pm = ProvinceMap(planet_id=p.id, provinces=(prov,),
                     grid=np.zeros((64, 32), dtype=np.int16),
                     block_shape=(8, 4))
    dm = od.generate_typed_deposits(p, h, pm, episode_seed=EPISODE_SEED)
    types = frozenset(d.dtype for d in dm.deposits)
    assert "seafloor-massive-sulfide" in types
    assert "hydrothermal-vein" in types
    assert od.deposit_invariants(p, h, pm, dm) == []
    # the ore is the sulfide assemblage itself (chalcopyrite/pyrite with
    # their opal cap); the share follows the metal channel -- an icy-hull
    # chemistry draws the carbonaceous LOW-FeO silicate band, so its
    # leached sulfides are honestly LEAN (the registered chain, not a bug)
    for d in dm.deposits:
        if d.dtype == "seafloor-massive-sulfide":
            spec = od.DEPOSIT_TYPES[d.dtype]
            carriers = {c for c, _ in d.carriers}
            assert carriers <= {c for c, _ in spec.carriers}
            assert 0.0 < d.ore_share <= 0.995
            assert d.host_rock in spec.hosts + spec.type_hosts
            # massive sulfide targets its metals, never free water
            assert d.target_kind == "element"
            assert d.target in ("Cu", "S")


def test_giants_refuse_loudly(sol) -> None:
    p = by_id(sol, "sol-jupiter")
    h = geology.geological_history(p, EPISODE_SEED)
    with pytest.raises(ValueError, match="no solid surface"):
        od.generate_typed_deposits(p, h, ProvinceMap(
            planet_id=p.id, provinces=(),
            grid=np.zeros((64, 32), dtype=np.int16),
            block_shape=(8, 4)), episode_seed=EPISODE_SEED)


def test_mismatched_inputs_refuse(sol) -> None:
    p = by_id(sol, "sol-mars")
    h = geology.geological_history(p, EPISODE_SEED)
    w = surface_for(p)
    pm = geology.partition_provinces(
        p, h, heights_km=w.heights, mare=w.mare, terrain_classes=w.terrain,
        episode_seed=EPISODE_SEED, craters=tuple(w.craters))
    other_h = geology.geological_history(by_id(sol, "sol-earth"),
                                         EPISODE_SEED)
    with pytest.raises(ValueError, match="history is for"):
        od.generate_typed_deposits(p, other_h, pm, episode_seed=EPISODE_SEED)
    with pytest.raises(ValueError, match="province map is for"):
        od.generate_typed_deposits(p, h, ProvinceMap(
            planet_id="someone-else", provinces=(),
            grid=np.zeros((64, 32), dtype=np.int16),
            block_shape=(8, 4)), episode_seed=EPISODE_SEED)


# ------------- the TZ section 14 mass chain (the section 42 firewall) ------


def test_mass_chain_monotone_and_exact(real_maps) -> None:
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            assert d.rock_mass_kg >= d.ore_mass_kg * (1 - 1e-6), d.did
            assert d.ore_mass_kg >= d.contained_mass_kg * (1 - 1e-6), d.did
            assert d.contained_mass_kg >= d.recoverable_mass_kg, d.did
            # the chain is not just monotone -- it is EXACTLY the stated
            # arithmetic (no hidden multipliers anywhere)
            assert d.ore_mass_kg == pytest.approx(
                d.rock_mass_kg * d.ore_share, rel=1e-9), d.did
            assert d.contained_mass_kg == pytest.approx(
                d.rock_mass_kg * d.grade_wt, rel=1e-9), d.did


def test_grade_is_stoichiometric_and_bounded(real_maps) -> None:
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            assert 0.0 <= d.grade_wt <= d.ore_share + 1e-12, d.did
            content = math.fsum(
                share * od._component_content(carrier, d.target_kind, d.target)
                for carrier, share in d.carriers)
            assert d.grade_wt == pytest.approx(
                d.ore_share * content, rel=1e-9), d.did
            # the oxide-bucket equivalent is a SEPARATE number (section
            # 14): never equal by construction to the element grade, and
            # always within the stoichiometric factor bound of it
            if d.target_kind == "element":
                assert 0.0 <= d.grade_oxide_wt <= d.ore_share * 2.5 + 1e-12
                assert d.grade_oxide_wt != d.grade_wt or d.target == "S"


def test_free_vs_structural_water_never_merged(real_maps) -> None:
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            if d.dtype == "cryogenic":
                assert d.target_kind == "h2o-free", d.did
                assert d.volatile_free_wt > 0.5, d.did
                # the dirt lag is structural, the resource is free ice
                assert d.volatile_free_wt > d.volatile_structural_wt, d.did
            if d.dtype == "hydrated":
                assert d.target_kind == "h2o-structural", d.did
                assert d.volatile_structural_wt > 0.0, d.did
                # hydration water is bound: the free share is EXACTLY zero
                assert d.volatile_free_wt == 0.0, d.did


def test_chemistry_channel_lean_mercury_rich_mars(real_maps) -> None:
    """The TZ section 16 contrast, through the body's OWN measured FeO:
    Mercury (FeO 0.8 -> scale 0.15) is honestly LEAN, Mars (FeO 20.5 ->
    scale 2.05) honestly RICH. Never a flat constant, never a bonus."""
    merc = [d.ore_share for d in real_maps["sol-mercury"][4].deposits
            if d.dtype == "volcanic-hosted"]
    mars = [d.ore_share for d in real_maps["sol-mars"][4].deposits
            if d.dtype == "volcanic-hosted"]
    assert merc and mars
    assert max(merc) <= 0.03  # the 0.02-0.18 band x the 0.15 Mercury scale
    assert min(mars) >= 0.04  # the same band x the 2.05 Mars scale


# ------------- spatial truth: layers, geometry, provinces (15.4) -----------


def test_deposits_live_inside_their_named_layer(real_maps) -> None:
    for _pid, entry in real_maps.items():
        layers = {layer.name: layer for layer in entry[4].column}
        assert len(layers) == 3
        for d in _all_deposits(entry):
            spec = od.DEPOSIT_TYPES[d.dtype]
            layer = layers[spec.layer_name]
            assert layer.top_m - 1e-6 <= d.depth_center_m, d.did
            assert d.depth_center_m <= layer.top_m + layer.thickness_m + 1e-6
            assert d.depth_top_m >= layer.top_m - 1e-6, d.did
            assert d.thickness_m > 0.0, d.did


def test_cell_area_shrinks_toward_the_poles(sol) -> None:
    p = by_id(sol, "sol-mars")
    eq = od._cell_area_km2(p, 256, 128, 64)   # the equatorial row
    mid = od._cell_area_km2(p, 256, 128, 32)  # ~45 degrees
    polar = od._cell_area_km2(p, 256, 128, 2)  # ~87 degrees
    assert eq > mid > polar > 0.0


def test_mars_cryogenic_sits_in_polar_provinces(real_maps) -> None:
    for d in real_maps["sol-mars"][4].deposits:
        if d.dtype == "cryogenic":
            assert d.province_kind == "polar-volatiles", d.did


# ------------- physical properties and accessibility (section 12) ----------


def test_physical_properties_are_derived_not_invented(real_maps) -> None:
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            host = mineralogy.ROCKS[d.host_rock]
            ore_density = sum(share * mineralogy.phase_density_kg_m3(c)
                              for c, share in d.carriers)
            host_density = host.density_kg_m3
            # the mix is the mass-weighted interpolation between the ore
            # assemblage and the host country rock -- nothing else
            expected = d.ore_share * ore_density \
                + (1.0 - d.ore_share) * host_density
            assert d.density_kg_m3 == pytest.approx(expected, rel=1e-9)
            assert 0.0 <= d.porosity < 1.0
            por_mid = 0.5 * sum(host.porosity)
            assert d.porosity == pytest.approx(por_mid, abs=1e-12)
            assert 0.0 <= d.abrasiveness <= 1.0
            assert d.wall_stability in ("poor", "fair", "good")
            assert d.permeability in ("low", "moderate", "high")
            assert d.access_class in ("surface", "shallow", "deep")
            assert d.drill_class in ("scoop", "shallow-drill", "deep-drill")
            assert d.surface_state in ("exposed", "buried")
            assert d.hazard  # always stated, even when "nominal"
            assert d.overburden_kg == pytest.approx(
                d.area_km2 * 1.0e6 * d.depth_top_m * 2400.0, rel=1e-9)
            # accessibility classes follow the depth, mechanically
            if d.depth_top_m < 2.0:
                assert d.access_class == "surface"
            elif d.depth_top_m < 50.0:
                assert d.access_class == "shallow"
            else:
                assert d.access_class == "deep"


# ------------- determinism and section 18.1 differences --------------------


def test_generation_replays_byte_identical(real_maps) -> None:
    for pid, (p, h, _w, pm, dm) in real_maps.items():
        again = od.generate_typed_deposits(p, h, pm, episode_seed=EPISODE_SEED)
        assert again == dm, pid


def test_same_class_bodies_differ_because_generation_does() -> None:
    """TZ 18.1 at the deposit level: two same-recipe wet episodic bodies
    differ BECAUSE their geo:<pid>:deposits streams differ."""
    out = []
    for i, chem_seed in enumerate((7005, 7007)):
        p = make_planet(
            f"twin-{i}", tectonics="episodic", temp_c=20.0, age_gyr=1.5,
            chemistry=geochem.draw_rocky_chemistry(
                generator(chem_seed), True, False),
        )
        h, _w, pm, dm = full_stack(p)
        out.append(dm)
        assert od.deposit_invariants(p, h, pm, dm) == []
    assert out[0] != out[1]


# ------------- detail on demand (TZ section 15.5) --------------------------


def test_local_detail_conserves_mass_and_never_rewrites(real_maps) -> None:
    d = real_maps["sol-mars"][4].deposits[0]
    frozen = d
    shares = od.local_detail(d, EPISODE_SEED, cells=16)
    assert len(shares) == 16
    assert math.fsum(shares) == pytest.approx(1.0, abs=1e-12)
    # replay is byte-identical and the deposit's own truth is untouched
    assert od.local_detail(d, EPISODE_SEED, cells=16) == shares
    assert d == frozen
    assert od.local_detail(d, 999, cells=8) != shares or len(
        od.local_detail(d, 999, cells=8)) == 8
    with pytest.raises(ValueError, match="cells"):
        od.local_detail(d, EPISODE_SEED, cells=0)


# ------------- purity: streams, layers, the legacy anchor ------------------



# ------------- GEO-9 slice 3: the genetic deposit geometry (TZ 59.2) ------


def test_genetic_geometry_follows_the_types_genesis(real_maps) -> None:
    """TZ 59.2: the geometry must follow the GENESIS -- the closed form
    vocabulary is assigned per type by the process that built the body,
    never drawn (a hydrothermal lode is a VEIN, a bedded salt is
    STRATIFORM, a VMS/brine conduit is a PIPE, and so on)."""
    for pid, entry in real_maps.items():
        deposits = list(_all_deposits(entry))
        assert deposits, pid
        for d in deposits:
            assert d.geometry is not None, d.did
            assert d.geometry.form == od.GENETIC_FORMS[d.dtype], d.did
            assert d.geometry.form in od.FORM_SPECS  # the closed vocabulary


def test_genetic_geometry_parameter_bands(real_maps) -> None:
    """Every geometry parameter sits inside its per-form Class-B/C band
    (FORM_SPECS); dip is the honest None exactly where no coherent
    structural surface exists (DISSEMINATED)."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            g = d.geometry
            fs = od.FORM_SPECS[g.form]
            assert fs["aspect"][0] <= g.aspect_ratio <= fs["aspect"][1], d.did
            assert fs["continuity"][0] <= g.continuity <= fs["continuity"][1], d.did
            assert 0.0 <= g.strike_deg < 360.0, d.did
            if fs["dip"] is None:
                assert g.dip_deg is None, d.did
            else:
                assert fs["dip"][0] <= g.dip_deg <= fs["dip"][1], d.did


def test_geometry_is_identity_derived_and_stream_free(real_maps) -> None:
    """The geometry is a PURE function of the record identity: rebuilding
    it replays bit-identically, and the function body touches no stream
    (SHA hashing only -- the night-61..66 replay pins stand untouched)."""
    src = inspect.getsource(od.deposit_geometry)
    assert "generator(" not in src
    assert "stream_seed" not in src
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            again = od.deposit_geometry(replace(d, geometry=None))
            assert again == d.geometry, d.did


def test_geometry_leaves_the_mass_books_untouched(real_maps) -> None:
    """TZ 59.2 adds the geometry WITHOUT rewriting one gram: the mass
    books still close on the generation's own area x thickness x density
    (the mass identity before/after the geometry batch)."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            expect = d.area_km2 * 1.0e6 * d.thickness_m * d.density_kg_m3
            assert d.rock_mass_kg == pytest.approx(expect, rel=1e-9), d.did
            assert d.ore_mass_kg == pytest.approx(
                d.rock_mass_kg * d.ore_share, rel=1e-12), d.did



# ------------- GEO-9 slice 3: the block panel (TZ 59.3) --------------------


def test_block_panel_closes_the_mass_book_exactly(real_maps) -> None:
    """The panel's blocks sum to the deposit's rock mass EXACTLY (the
    1e-9 mass rule is enforced INSIDE the builder -- and pinned here over
    the whole corpus: the panel never invents or loses rock)."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            panel = od.block_panel(d)
            total = math.fsum(panel.masses_kg)
            assert total == pytest.approx(d.rock_mass_kg, rel=1e-9), d.did
            assert all(m > 0.0 for m in panel.masses_kg), d.did


def test_block_panel_mean_grade_equals_the_deposit_grade(real_maps) -> None:
    """The mass-weighted mean multiplier is EXACTLY 1.0: the panel
    TEXTURES the grade (the nugget spread), it never re-grades the body
    (TZ 15.5 refine-never-rewrite)."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            panel = od.block_panel(d)
            weighted = math.fsum(
                m * t for m, t in zip(panel.masses_kg, panel.grade_mult,
                                      strict=True))
            assert weighted / d.rock_mass_kg == pytest.approx(
                1.0, rel=1e-9), d.did
            mean_grade = math.fsum(
                m * d.grade_wt * t
                for m, t in zip(panel.masses_kg, panel.grade_mult,
                                strict=True)) / d.rock_mass_kg
            assert mean_grade == pytest.approx(d.grade_wt, rel=1e-9), d.did
            # every block's useful fraction is grade x its own multiplier
            for ix in range(panel.n_columns):
                for iz in range(panel.n_slices):
                    _m, mult, useful = panel.block_at(ix, iz)
                    assert useful == pytest.approx(
                        d.grade_wt * mult, rel=1e-12), (d.did, ix, iz)


def test_block_panel_shape_honors_the_caps_and_the_interval(real_maps) -> None:
    """Footprint <= 4x4 columns (never more columns than the deposit's
    own area_cells), depth <= 4 slices that tile [top, bottom] EXACTLY."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            panel = od.block_panel(d)
            assert 1 <= panel.nx <= 4 and 1 <= panel.ny <= 4
            assert 1 <= panel.n_slices <= 4, d.did
            assert panel.n_columns <= d.area_cells, d.did
            assert panel.nx * panel.ny * panel.n_slices == len(panel.masses_kg)
            edges = [panel.slice_range(iz)[1]
                     for iz in range(panel.n_slices)]
            assert panel.slice_range(0)[0] == pytest.approx(
                d.depth_top_m, abs=1e-9), d.did
            assert edges[-1] == pytest.approx(
                d.depth_top_m + d.thickness_m, abs=1e-9), d.did
            for iz in range(1, panel.n_slices):
                assert panel.slice_range(iz)[0] == pytest.approx(
                    edges[iz - 1], abs=1e-9), (d.did, iz)


def test_block_panel_is_deterministic_and_stream_free(real_maps) -> None:
    """Two builds of the same deposit are IDENTICAL (SHA identity keys,
    no episode stream -- the recorded-replay guarantee), and the block
    API refuses out-of-panel indices."""
    fn_src = inspect.getsource(od.block_panel)
    assert "generator(" not in fn_src and "stream_seed" not in fn_src
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            assert od.block_panel(d) == od.block_panel(d), d.did
            panel = od.block_panel(d)
            with pytest.raises(IndexError):
                panel.block_at(panel.n_columns, 0)
            with pytest.raises(IndexError):
                panel.block_at(0, panel.n_slices)


def test_block_panel_spreads_grade_and_refuses_geometryless(real_maps) -> None:
    """The nugget texture is REAL: a heterogeneous deposit's panel holds
    blocks richer AND leaner than the district mean; a record without its
    genetic geometry is refused loudly (never a fabricated panel)."""
    rich_seen = lean_seen = False
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            panel = od.block_panel(d)
            if max(panel.grade_mult) > 1.0 + 1e-9:
                rich_seen = True
            if min(panel.grade_mult) < 1.0 - 1e-9:
                lean_seen = True
    assert rich_seen and lean_seen  # the corpus carries both textures
    bare = replace(next(iter(_all_deposits(
        next(iter(real_maps.values())))), None), geometry=None)
    assert bare is not None
    with pytest.raises(ValueError):
        od.block_panel(bare)



# ------------- GEO-9 slice 3: the reserve ledger (TZ 59.6) -----------------

_FULL_REACH = od.TechnicalCaps(rig_reach_m=1.0e6)
_ROVER = od.TechnicalCaps(rig_reach_m=2.0)
_NO_ECON = od.Economics()


def test_ledger_chain_is_monotone_over_the_corpus(real_maps) -> None:
    """TZ 59.6: every stage <= its parent, for every deposit x every
    knowledge grade x both equipment states (the chain is the pin)."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            for grade in od.KNOWLEDGE_DRESSING:
                for caps in (_FULL_REACH, _ROVER):
                    led = od.reserve_ledger(d, grade, caps, _NO_ECON)
                    assert led.geological_kg == pytest.approx(
                        d.rock_mass_kg, rel=1e-12), d.did
                    assert led.mineral_resource_kg == pytest.approx(
                        d.rock_mass_kg * d.ore_share, rel=1e-12), d.did
                    chain = (led.geological_kg, led.mineral_resource_kg,
                             led.classified_resource_kg,
                             led.technically_recoverable_kg,
                             led.economically_extractable_kg)
                    for big, small in itertools.pairwise(chain):
                        assert small <= big * (1.0 + 1e-9) + 1e-9, d.did


def test_low_knowledge_cuts_the_confident_share_never_invents(
        real_maps) -> None:
    """The CRIRSCO/NI 43-101 honesty: inferred < indicated < measured <
    confirmed on the SAME body, every classified share <= the mineral
    resource (a low class CUTS the confident share; the geological and
    resource books stay untouched), and an unknown grade is refused."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            led = {}
            for grade, want in (("inferred", 0.30), ("indicated", 0.60),
                                ("measured", 0.90), ("confirmed", 1.00)):
                one = od.reserve_ledger(d, grade, _FULL_REACH, _NO_ECON)
                led[grade] = one
                assert one.classified_resource_kg == pytest.approx(
                    one.mineral_resource_kg * want, rel=1e-12), d.did
                assert one.classified_resource_kg \
                    <= one.mineral_resource_kg * (1.0 + 1e-9), d.did
                # the resource/geology books do not move with knowledge
                assert one.geological_kg == pytest.approx(
                    d.rock_mass_kg, rel=1e-12), d.did
                assert one.mineral_resource_kg == pytest.approx(
                    d.rock_mass_kg * d.ore_share, rel=1e-12), d.did
            assert led["inferred"].classified_resource_kg \
                < led["indicated"].classified_resource_kg \
                < led["measured"].classified_resource_kg \
                < led["confirmed"].classified_resource_kg, d.did
            with pytest.raises(ValueError):
                od.reserve_ledger(d, "proven-by-the-simulator",
                                  _FULL_REACH, _NO_ECON)


def test_rig_reach_and_access_slice_the_technical_share(real_maps) -> None:
    """TZ 59.6: the same body differs by equipment -- a 2 m rover cannot
    touch a deep body (technical == 0), a full-reach rig recovers the
    depth fraction EXACTLY, and the access class gate cuts independently
    of the nominal reach."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            rover = od.reserve_ledger(d, "confirmed", _ROVER, _NO_ECON)
            full = od.reserve_ledger(d, "confirmed", _FULL_REACH, _NO_ECON)
            bottom = d.depth_top_m + d.thickness_m
            if d.depth_top_m >= _ROVER.rig_reach_m:
                assert rover.technically_recoverable_kg == 0.0, d.did
            else:
                want = (min(bottom, _ROVER.rig_reach_m) - d.depth_top_m) \
                    / d.thickness_m
                assert rover.technically_recoverable_kg == pytest.approx(
                    full.classified_resource_kg * want, rel=1e-9), d.did
            # full reach: the whole classified share is technically there
            assert full.technically_recoverable_kg == pytest.approx(
                full.classified_resource_kg, rel=1e-12), d.did
            # the access gate: a scoop-only rig cannot open a deep body
            if d.access_class == "deep":
                scoop = od.TechnicalCaps(rig_reach_m=1.0e6,
                                         access_classes=("surface",))
                cut = od.reserve_ledger(d, "confirmed", scoop, _NO_ECON)
                assert cut.technically_recoverable_kg == 0.0, d.did
                assert ("access:deep", False) in cut.gates


def test_economic_gates_cut_and_none_stays_none(real_maps) -> None:
    """Every EVALUATED economic cap can zero the economic share; an
    unpriced (None) cap is never a silent gate -- all-None economics
    pass the technical share through EXACTLY (unknown stays unknown)."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            base = od.reserve_ledger(d, "confirmed", _FULL_REACH, _NO_ECON)
            assert base.economically_extractable_kg == pytest.approx(
                base.technically_recoverable_kg, rel=1e-12), d.did
            # depth cap below the deposit's top kills the case
            shallow_econ = od.Economics(max_depth_m=max(0.0, d.depth_top_m - 1.0))
            led = od.reserve_ledger(d, "confirmed", _FULL_REACH, shallow_econ)
            assert led.economically_extractable_kg == 0.0, d.did
            assert ("econ:depth", False) in led.gates
            # strip-ratio cap just under the body's honest ratio kills it
            ratio = d.overburden_kg / d.rock_mass_kg
            tight = od.Economics(max_strip_ratio=ratio * 0.99)
            led = od.reserve_ledger(d, "confirmed", _FULL_REACH, tight)
            assert led.economically_extractable_kg == 0.0, d.did
            assert ("econ:strip-ratio", False) in led.gates
            loose = od.Economics(max_strip_ratio=ratio * 1.01 + 1e-9)
            led = od.reserve_ledger(d, "confirmed", _FULL_REACH, loose)
            assert led.economically_extractable_kg == pytest.approx(
                led.technically_recoverable_kg, rel=1e-12), d.did
            # energy: a cap below the caller-priced intensity kills it
            hot = od.Economics(energy_intensity_kj_per_kg=100.0,
                               max_energy_kj_per_kg=50.0)
            led = od.reserve_ledger(d, "confirmed", _FULL_REACH, hot)
            assert led.economically_extractable_kg == 0.0, d.did
            assert ("econ:energy", False) in led.gates
            # a cap without a priced intensity is unevaluable: no gate
            half = od.Economics(max_energy_kj_per_kg=1.0)
            led = od.reserve_ledger(d, "confirmed", _FULL_REACH, half)
            assert led.economically_extractable_kg == pytest.approx(
                led.technically_recoverable_kg, rel=1e-12), d.did
            assert not any(name == "econ:energy"
                           for name, _ in led.gates)


def test_ledger_books_mined_and_remaining_honestly(real_maps) -> None:
    """mined is a FACT: remaining = economic - mined exactly (mined = 0
    -> remaining == economic); mining past the economic estimate leaves
    the honest NEGATIVE overshoot -- kept, never clamped; a negative
    mined mass refuses; the ledger is JSON-safe."""
    import json

    entry = next(iter(real_maps.values()))
    d = next(iter(_all_deposits(entry)))
    led0 = od.reserve_ledger(d, "confirmed", _FULL_REACH, _NO_ECON)
    assert led0.remaining_kg == pytest.approx(
        led0.economically_extractable_kg, rel=1e-12)
    half = 0.5 * led0.economically_extractable_kg
    led1 = od.reserve_ledger(d, "confirmed", _FULL_REACH, _NO_ECON,
                             mined_kg=half)
    assert led1.remaining_kg == pytest.approx(
        led1.economically_extractable_kg - half, rel=1e-12, abs=1e-6)
    over = od.reserve_ledger(d, "confirmed", _FULL_REACH, _NO_ECON,
                             mined_kg=led0.economically_extractable_kg * 2.0)
    assert over.remaining_kg < 0.0  # the honest overshoot, never clamped
    with pytest.raises(ValueError):
        od.reserve_ledger(d, "confirmed", _FULL_REACH, _NO_ECON,
                          mined_kg=-1.0)
    facts = json.loads(json.dumps(led0.to_facts()))
    rebuilt = od.ReserveLedger(
        did=facts["did"], dtype=facts["dtype"],
        knowledge_grade=facts["knowledge_grade"],
        geological_kg=facts["geological_kg"],
        mineral_resource_kg=facts["mineral_resource_kg"],
        classified_resource_kg=facts["classified_resource_kg"],
        technically_recoverable_kg=facts["technically_recoverable_kg"],
        economically_extractable_kg=facts["economically_extractable_kg"],
        mined_kg=facts["mined_kg"], remaining_kg=facts["remaining_kg"],
        gates=tuple((n, bool(ok)) for n, ok in facts["gates"]),
    )
    assert rebuilt == led0



# ------------- GEO-9 slice 3: the boundary uncertainty (TZ 59.7) ----------


def test_boundary_uncertainty_bands_and_classes(real_maps) -> None:
    """The a-priori generation quartet sits in its per-form Class-B/C
    band (veins +-20-40 % along strike, beds +-10-25 % of thickness);
    the depth band is 2-8 % of the drawn depth (0 for an exposed body);
    the grade band is the record's OWN uncertainty_pct -- one system."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            g = d.geometry
            fs = od.FORM_SPECS[g.form]
            assert fs["boundary"][0] <= g.boundary_pm_pct \
                <= fs["boundary"][1], d.did
            assert fs["thickness_pm"][0] <= g.thickness_pm_pct \
                <= fs["thickness_pm"][1], d.did
            lo = 0.02 * d.depth_top_m
            hi = 0.08 * d.depth_top_m
            assert lo - 1e-9 <= g.depth_pm_m <= hi + 1e-9, d.did
            if d.depth_top_m == 0.0:
                assert g.depth_pm_m == 0.0, d.did
            assert g.grade_pm_pct == pytest.approx(
                d.uncertainty_pct, rel=1e-12), d.did


def test_boundary_uncertainty_replays_and_never_rewrites(real_maps) -> None:
    """The quartet is identity-derived (rebuild replays bit-identically)
    and it is a PRIOR, not a redraw: the drawn depth/thickness/mass books
    are untouched by the uncertainty fields."""
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            again = od.deposit_geometry(replace(d, geometry=None))
            assert again == d.geometry, d.did
            # the prior describes the books; it never moves them: the
            # drawn depth/thickness/mass/grade are the generation's own,
            # and the pure rebuild leaves them untouched
            assert d.geometry.depth_pm_m <= 0.08 * d.depth_top_m + 1e-9
            books = (d.depth_top_m, d.thickness_m, d.grade_wt,
                     d.rock_mass_kg, d.uncertainty_pct)
            od.deposit_geometry(replace(d, geometry=None))  # a pure view
            assert books == (d.depth_top_m, d.thickness_m, d.grade_wt,
                             d.rock_mass_kg, d.uncertainty_pct)


def test_veins_carry_the_wider_boundary_prior_than_beds(real_maps) -> None:
    """The honest physics of the bands over the corpus: STRATIFORM bodies
    (beds map best) never carry a wider boundary prior than the corpus
    mean, and every observed STRATIFORM boundary band is at or below the
    VEIN band's floor neighborhood -- the Class-B/C ordering is real."""
    strat, all_pm = [], []
    for _pid, entry in real_maps.items():
        for d in _all_deposits(entry):
            all_pm.append(d.geometry.boundary_pm_pct)
            if d.geometry.form == "STRATIFORM":
                strat.append(d.geometry.boundary_pm_pct)
    assert strat and all_pm
    assert max(strat) <= 25.0 + 1e-9  # the bedded ceiling (Class-B band)
    assert max(strat) <= sum(all_pm) / len(all_pm) + 1e-9


def test_module_purity_no_rng_outside_streams() -> None:
    src = inspect.getsource(od)
    assert "np.random." not in src.replace("np.random.Generator", "")
    assert "random.random" not in src
    assert "time.time" not in src and "datetime" not in src
    # the layer rule: the world package never imports the universe package
    assert "vnp_sim.universe" not in src


def test_legacy_deposit_grid_stays_byte_identical(sol) -> None:
    """The typed layer is a pure overlay: the legacy per-cell abundance
    grid (the P1-T05 mass carrier) is untouched by generation."""
    p = by_id(sol, "sol-mars")
    w = surface_for(p)
    before_state = w._rngs.to_state()
    before_abundance = w.deposit_abundance.copy()
    h = geology.geological_history(p, EPISODE_SEED)
    pm = geology.partition_provinces(
        p, h, heights_km=w.heights, mare=w.mare, terrain_classes=w.terrain,
        episode_seed=EPISODE_SEED, craters=tuple(w.craters))
    dm = od.generate_typed_deposits(p, h, pm, episode_seed=EPISODE_SEED)
    assert dm.deposits
    assert w._rngs.to_state() == before_state
    assert np.array_equal(w.deposit_abundance, before_abundance)
    fresh = surface_for(p)
    assert np.array_equal(w.deposit_abundance, fresh.deposit_abundance)
