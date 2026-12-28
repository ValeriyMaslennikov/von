"""GEO-2 pins: geological history and provinces (TZ-PLANETARY-GEOLOGY
sections 8/15/16/17/18; world/geology.py, night 60).

The batch's completion criterion (TZ section 15, GEO-2): DIFFERENT planets
get DIFFERENT geological structures, CAUSALLY tied to their parameters and
history -- never an arbitrary bonus (section 18.1). These pins hold:

* real bodies: hand-anchored literature histories (constants, seed-free),
  giants honest (no solid surface -> no episodes, partition refuses);
* the TZ section-8 fact registry: all 15 characteristics classified into
  the four mandated classes;
* episode time scales documented for every process kind (section 8.2);
* procedural bodies: deterministic per (id, episode seed) on the
  geo:<planet_id> stream, differing across same-class bodies;
* provinces: a true partition of the EXISTING grid; rock ensembles from
  the GEO-1 catalog closing to 1.0; oxide reports closed to 100 wt%
  (the audit section 4.7 defect fixed IN the new layer); processes only
  the history realized; archetypes only where the causal gates open;
* purity: no surface stream consumed, surface bytes untouched (the
  legacy-anchor discipline -- geology is a pure overlay).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.universe.catalog import Planet, real_sol_planets
from vnp_sim.world import geochem, geology, mineralogy
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.state import WorldState
from vnp_sim.world.terrain import TERRAIN_CLIFF, TERRAIN_ICE, TERRAIN_ROCKS

EPISODE_SEED = 42


@pytest.fixture()
def sol() -> tuple[Planet, ...]:
    # real_sol_planets reads the measured tables directly -- the legacy
    # flag only routes build_universe, so no monkeypatch is needed here.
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


def partition(planet: Planet, history=None, world: WorldState | None = None):
    """History + surface + partition in one call (the standard shape)."""
    history = history or geology.geological_history(planet, EPISODE_SEED)
    world = world or surface_for(planet)
    return geology.partition_provinces(
        planet,
        history,
        heights_km=world.heights,
        mare=world.mare,
        terrain_classes=world.terrain,
        episode_seed=EPISODE_SEED,
        craters=tuple(world.craters),
    )


def make_planet(pid: str, **kw) -> Planet:
    """A procedural rocky body with catalog-realistic defaults."""
    base = dict(
        id=pid, star_id="sol", name=pid, a_au=1.0, period_years=1.0,
        phase0_rad=0.0, radius_km=6371.0, temp_c=15.0, resource_rich=1.0,
        density_kg_m3=5514.0, age_gyr=4.0, gravity_ms2=9.81,
        landscape="rocky", tectonics="plate-active",
    )
    base.update(kw)
    return Planet(**base)


# ------------- real bodies: the hand-anchored literature records ----------


def test_real_histories_exist_and_are_clean(sol) -> None:
    for p in sol:
        h = geology.geological_history(p, EPISODE_SEED)
        assert h.planet_id == p.id
        assert h.invariants() == [], (p.id, h.invariants())


def test_real_histories_are_seed_free_constants(sol) -> None:
    """REAL bodies draw NOTHING: any episode seed replays the same record."""
    for p in sol:
        assert geology.geological_history(p, 1) == geology.geological_history(
            p, 999999
        ), p.id


def test_rocky_bodies_have_episodes_giants_have_none(sol) -> None:
    for p in sol:
        h = geology.geological_history(p, EPISODE_SEED)
        if p.landable:
            assert h.accessible_surface and h.episodes, p.id
        else:
            assert not h.accessible_surface
            assert h.episodes == (), p.id  # no crust, no record
            assert h.invariants() == []


def test_mercury_anchor(sol) -> None:
    h = geology.geological_history(by_id(sol, "sol-mercury"), EPISODE_SEED)
    assert h.formation_age_gyr == 4.5
    assert h.surface_age_gyr == 4.4
    assert h.water_history == "cold-traps"
    assert h.impact_history == "saturated"
    assert h.weathering == "space-only"
    assert h.thermal_regime == "stagnant-lid"
    procs = h.processes()
    # dry, airless, dead: no water or hydrothermal windows ever existed
    assert "aqueous" not in procs
    assert "sedimentation" not in procs
    assert "hydrothermal" not in procs
    assert "volatile-deposition" in procs  # polar cold traps


def test_venus_anchor(sol) -> None:
    h = geology.geological_history(by_id(sol, "sol-venus"), EPISODE_SEED)
    assert h.thermal_regime == "episodic-resurfacing"
    assert h.water_history == "none"
    assert h.weathering == "chemical-thick"
    assert h.impact_history == "erased"
    volc = [e for e in h.episodes if e.process == "volcanism"]
    assert len(volc) == 1
    # the global resurfacing window covers the literature 0.3-1 Gyr range
    assert volc[0].start_gyr_ago >= 0.95 and volc[0].end_gyr_ago <= 0.35
    assert volc[0].intensity == 1.0


def test_earth_anchor(sol) -> None:
    h = geology.geological_history(by_id(sol, "sol-earth"), EPISODE_SEED)
    assert h.heat_flow_mw_m2 == 87.0  # Davies & Davies 2010, measured
    assert h.thermal_regime == "plate-active"
    assert h.water_history == "persistent"
    assert h.impact_history == "erased"
    procs = h.processes()
    for needed in ("tectonics", "hydrothermal", "sedimentation", "aqueous",
                   "metamorphism"):
        assert needed in procs, needed
    # the plate-tectonics window matches the >=3 Gyr evidence class
    tect = next(e for e in h.episodes if e.process == "tectonics")
    assert tect.start_gyr_ago == 3.0 and tect.end_gyr_ago == 0.0


def test_mars_anchor(sol) -> None:
    h = geology.geological_history(by_id(sol, "sol-mars"), EPISODE_SEED)
    assert h.volcanic == "waning" and h.volcanic_style == "shield"
    assert h.water_history == "transient-ancient"
    aqueous = next(e for e in h.episodes if e.process == "aqueous")
    # the valley-network window (Fassett & Head 2008) at the grid resolution
    assert aqueous.start_gyr_ago == 3.8 and aqueous.end_gyr_ago == 3.5
    sedim = next(e for e in h.episodes if e.process == "sedimentation")
    assert sedim.start_gyr_ago == 3.5 and sedim.end_gyr_ago == 3.0
    procs = h.processes()
    assert "hydrothermal" not in procs  # heat and water never overlapped
    assert "volatile-deposition" in procs  # Amazonian polar deposits


def test_ceres_anchor(sol) -> None:
    h = geology.geological_history(by_id(sol, "sol-ceres"), EPISODE_SEED)
    assert h.differentiation == "partial"
    assert h.core_state == "rock-ice"
    assert h.primary_composition == "hydrated"
    assert h.water_history == "ice-dominated"
    assert "cryovolcanism" in h.processes()  # Ahuna Mons class (Dawn)


def test_giant_histories_are_honest(sol) -> None:
    for pid in ("sol-jupiter", "sol-saturn", "sol-uranus", "sol-neptune"):
        h = geology.geological_history(by_id(sol, pid), EPISODE_SEED)
        assert h.primary_composition == "gaseous-envelope"
        assert h.crust_mode == "none"
        assert "section 17" in h.caveat  # the TZ refusal contract
        assert "not an accessible solid deposit" in h.caveat


def test_giant_partition_refuses_loudly(sol) -> None:
    p = by_id(sol, "sol-jupiter")
    h = geology.geological_history(p, EPISODE_SEED)
    with pytest.raises(ValueError, match="no solid surface"):
        geology.partition_provinces(
            p, h,
            heights_km=np.zeros((64, 32)),
            mare=np.zeros((64, 32), dtype=bool),
            terrain_classes=np.zeros((64, 32), dtype=np.uint8),
            episode_seed=EPISODE_SEED,
        )


# ------------- the TZ section-8 fact registry and time scales --------------


def test_history_fact_registry_covers_the_fifteen_tz_facts() -> None:
    reg = geology.HISTORY_FACT_REGISTRY
    assert len(reg) == 15
    for name, cls in reg.items():
        assert cls in (
            geology.FACT_EXISTS, geology.FACT_DERIVED,
            geology.FACT_APPROXIMATED, geology.FACT_UNKNOWN,
        ), name
    # the fields the history record actually carries are all registered
    fields = geology.GeologicalHistory.__dataclass_fields__
    for fact in reg:
        assert fact in fields or fact in (
            "thermal_history", "atmosphere_history",
        ), fact


def test_every_process_has_a_documented_time_scale(sol) -> None:
    scales = geology.PROCESS_TIME_SCALES
    for p in sol:
        h = geology.geological_history(p, EPISODE_SEED)
        for e in h.episodes:
            assert e.process in scales, (p.id, e.process)
            assert scales[e.process].strip(), e.process


# ------------- procedural bodies: determinism and section 18.1 -------------


def test_procedural_history_is_deterministic_per_id_and_seed() -> None:
    p = make_planet(
        "proc-a",
        chemistry=geochem.draw_rocky_chemistry(generator(7), False, False),
    )
    h1 = geology.geological_history(p, EPISODE_SEED)
    h2 = geology.geological_history(p, EPISODE_SEED)
    assert h1 == h2 and h1.invariants() == []
    # a different episode seed re-draws the same causal bands differently
    h3 = geology.geological_history(p, 777)
    assert h3 != h1


def test_formation_never_predates_the_surface() -> None:
    for i in range(12):
        p = make_planet(
            f"proc-f{i}",
            age_gyr=round(1.5 + 0.25 * i, 2),
            tectonics=("plate-active", "episodic", "ancient")[i % 3],
        )
        h = geology.geological_history(p, 1000 + i)
        assert h.formation_age_gyr >= h.surface_age_gyr
        assert h.invariants() == []


def test_same_class_bodies_get_different_structures() -> None:
    """TZ 18.1: two same-class rocky worlds differ BECAUSE generation does."""
    star_seed = stream_seed(5, "chem:fake-star")
    pa = make_planet(
        "same-class-a", age_gyr=3.8, tectonics="plate-active",
        chemistry=geochem.draw_rocky_chemistry(generator(star_seed + 1),
                                               False, False),
    )
    pb = make_planet(
        "same-class-b", age_gyr=3.8, tectonics="plate-active",
        chemistry=geochem.draw_rocky_chemistry(generator(star_seed + 2),
                                               False, False),
    )
    ha = geology.geological_history(pa, EPISODE_SEED)
    hb = geology.geological_history(pb, EPISODE_SEED)
    assert ha != hb  # the geo:<pid> stream is per-body
    pm_a = partition(pa, ha)
    pm_b = partition(pb, hb)
    assert not np.array_equal(pm_a.grid, pm_b.grid)
    assert len(pm_a.provinces) >= 4 and len(pm_b.provinces) >= 4


def test_section_18_1_differences_are_not_arbitrary() -> None:
    """The differences trace to the causal chain, not to a random bonus.

    Two identical-parameter bodies with the same id-shape draw from
    DIFFERENT streams only because their ids differ -- and the episodes
    still respect the same causal bands (windows inside formation, the
    same process VOCABULARY for the same tectonic class).
    """
    bodies = [
        make_planet(f"twin-{i}", age_gyr=4.2, tectonics="ancient")
        for i in range(3)
    ]
    histories = [geology.geological_history(p, EPISODE_SEED) for p in bodies]
    for h in histories:
        # the causal bands: same class -> same process vocabulary
        assert h.thermal_regime == "stagnant-lid"
        volc = [e for e in h.episodes if e.process == "volcanism"]
        assert volc, "the fossil-plains episode is the mare record"
        assert "fossil volcanic plains" in volc[0].note
    # at least two of the three differ in their episode draws
    tuples = {
        tuple((e.process, e.start_gyr_ago, e.end_gyr_ago, e.intensity)
              for e in h.episodes)
        for h in histories
    }
    assert len(tuples) > 1


def test_mini_neptune_caveat_is_registered() -> None:
    """The 2-4 R_E water-shell class carries the owner question, not a
    silent reclassification (the stop-crane stays with the owner)."""
    p = make_planet(
        "proc-mn", radius_km=3.0 * 6371.0,
        chemistry=geochem.draw_rocky_chemistry(generator(11), False, True),
    )
    h = geology.geological_history(p, EPISODE_SEED)
    assert h.water_history == "ice-dominated"
    assert h.primary_composition == "icy"
    assert "section 7.11" in h.caveat


def test_legacy_unknown_tectonics_stays_honest() -> None:
    """No chemistry, no tectonics: the history says unknown, not fiction."""
    p = make_planet("proc-legacy", tectonics="", chemistry=(), age_gyr=4.5)
    h = geology.geological_history(p, EPISODE_SEED)
    assert h.thermal_regime == "unknown"
    assert h.primary_composition == "unknown"
    assert h.water_history == "unknown"
    assert h.invariants() == []


# ------------- purity: the surface streams are never consumed --------------


def test_geology_never_touches_the_surface_streams() -> None:
    """The geo:<pid> streams are DERIVED from the episode seed (the weather
    pattern); the surface registry's state is byte-identical before/after,
    and the surface arrays themselves are untouched (legacy-anchor rule)."""
    planets = real_sol_planets(RngRegistry(stream_seed(42, "universe")))
    mars = by_id(planets, "sol-mars")
    world_a = surface_for(mars)
    state_before = world_a._rngs.to_state()
    h = geology.geological_history(mars, EPISODE_SEED)
    pm = geology.partition_provinces(
        mars, h, heights_km=world_a.heights, mare=world_a.mare,
        terrain_classes=world_a.terrain, episode_seed=EPISODE_SEED,
        craters=tuple(world_a.craters),
    )
    assert pm.provinces
    assert world_a._rngs.to_state() == state_before
    # a fresh identical build matches byte-for-byte: geology mutated nothing
    world_b = surface_for(mars)
    for arr_a, arr_b in ((world_a.heights, world_b.heights),
                         (world_a.mare, world_b.mare),
                         (world_a.terrain, world_b.terrain),
                         (world_a.deposit_abundance, world_b.deposit_abundance)):
        assert np.array_equal(arr_a, arr_b)


# ------------- provinces: partition validity and causality ----------------


@pytest.fixture(scope="module")
def real_partitions():
    """Histories + surfaces + partitions for the five rocky real bodies."""
    planets = real_sol_planets(RngRegistry(stream_seed(42, "universe")))
    out = {}
    for pid in ("sol-mercury", "sol-venus", "sol-earth", "sol-mars",
                "sol-ceres"):
        p = by_id(planets, pid)
        h = geology.geological_history(p, EPISODE_SEED)
        w = surface_for(p)
        pm = geology.partition_provinces(
            p, h, heights_km=w.heights, mare=w.mare,
            terrain_classes=w.terrain, episode_seed=EPISODE_SEED,
            craters=tuple(w.craters),
        )
        out[pid] = (p, h, w, pm)
    return out


def test_partition_is_a_true_partition(real_partitions) -> None:
    for pid, (_p, _h, w, pm) in real_partitions.items():
        assert pm.planet_id == pid
        assert len(pm.provinces) >= geology._MIN_PROVINCES, pid
        assert len(pm.provinces) <= geology._MAX_PROVINCES, pid
        assert pm.block_shape == (16, 8)  # the 256x128 grid, 16-cell blocks
        assert pm.grid.shape == w.heights.shape
        assert pm.grid.dtype == np.int16
        ids = np.unique(pm.grid)
        assert set(ids.tolist()) == set(range(len(pm.provinces))), pid
        shares = pm.area_shares()
        assert abs(math.fsum(shares) - 1.0) < 1e-9
        assert all(s > 0.0 for s in shares)  # no empty provinces


def test_partition_is_deterministic(real_partitions) -> None:
    for pid, (p, h, w, pm) in real_partitions.items():
        again = geology.partition_provinces(
            p, h, heights_km=w.heights, mare=w.mare,
            terrain_classes=w.terrain, episode_seed=EPISODE_SEED,
            craters=tuple(w.craters),
        )
        assert np.array_equal(pm.grid, again.grid), pid
        assert pm.provinces == again.provinces, pid


def test_rock_ensembles_come_from_the_geo1_catalog(real_partitions) -> None:
    for pid, (_p, _h, _w, pm) in real_partitions.items():
        for prov in pm.provinces:
            assert len(prov.rocks) >= 2
            for rid, share in prov.rocks:
                assert rid in mineralogy.ROCKS, (pid, rid)
                assert 0.0 < share <= 1.0
            assert abs(prov.rock_shares_total() - 1.0) < 1e-9, (pid, prov.kind)


def test_province_oxide_reports_close_to_100_wt(real_partitions) -> None:
    """The audit section 4.7 closure defect is FIXED in the new layer."""
    for pid, (_p, _h, _w, pm) in real_partitions.items():
        for prov in pm.provinces:
            report = geology.province_oxide_report(prov)
            total = math.fsum(v for _, v in report)
            assert abs(total - 100.0) < 1e-6, (pid, prov.kind, total)
            assert all(v >= 0.0 for _, v in report)


def test_province_processes_subset_of_history(real_partitions) -> None:
    """Causality pin: a province never claims a process the body missed."""
    for pid, (_p, h, _w, pm) in real_partitions.items():
        realized = h.processes()
        for prov in pm.provinces:
            assert prov.processes, (pid, prov.kind)
            assert set(prov.processes) <= realized, (pid, prov.kind)


def test_partition_follows_the_geology_per_body(real_partitions) -> None:
    """The TZ GEO-2 criterion, pinned on the five measured bodies: each
    body's province set reflects ITS history (dry Mercury has no basins,
    plate-active Earth grows orogens, cold Mars keeps polar caps and
    sulfate basins, briny Ceres is cryo-hydrated)."""
    kinds = {pid: {prov.kind for prov in pm.provinces}
             for pid, (_, _, _, pm) in real_partitions.items()}
    # Mercury: airless + dry + dead -> no sedimentary, no polar traps
    assert not kinds["sol-mercury"] & {"sedimentary-basin",
                                       "evaporite-basin", "polar-volatiles",
                                       "hydrothermal-district",
                                       "orogenic-belt"}
    assert "impact-basin" in kinds["sol-mercury"]  # saturated record
    # Earth: the plate-active, water-bearing body
    assert "orogenic-belt" in kinds["sol-earth"]
    assert "sedimentary-basin" in kinds["sol-earth"]
    assert "impact-basin" not in kinds["sol-earth"]  # record erased
    # Mars: transient water + cold -> sulfate-era basins and polar caps
    assert "evaporite-basin" in kinds["sol-mars"]
    assert "polar-volatiles" in kinds["sol-mars"]
    # Ceres: the hydrated ice-rock body
    assert "cryo-hydrated-plains" in kinds["sol-ceres"]
    # Venus: the resurfaced plains world is plains-dominated
    venus_kinds = kinds["sol-venus"]
    assert venus_kinds <= {"volcanic-plains", "volcanic-province"}
    # and every body's structure differs from every other's
    all_kinds = [frozenset(v) for v in kinds.values()]
    assert len(set(all_kinds)) == len(all_kinds)


def test_province_notes_document_the_causal_drivers(real_partitions) -> None:
    for pid, (_p, _h, _w, pm) in real_partitions.items():
        for prov in pm.provinces:
            assert "drivers:" in prov.note, (pid, prov.kind)
            assert prov.crust_type
            assert prov.deposit_classes  # the GEO-3 forward link


def test_impact_basins_require_the_heavy_record(real_partitions) -> None:
    """Provinces never claim an impact record the body did not keep."""
    for pid, (_p, h, _w, pm) in real_partitions.items():
        has_basins = any(prov.kind == "impact-basin"
                         for prov in pm.provinces)
        heavy = h.impact_history in ("saturated", "heavy")
        assert has_basins == heavy, pid


def test_volcanic_provinces_require_volcanism() -> None:
    """Engineered causality: no volcanism episode -> no volcanic kinds."""
    dead = make_planet("proc-dead", age_gyr=4.4, tectonics="ancient",
                       chemistry=())
    h = geology.geological_history(dead, EPISODE_SEED)
    # every procedural rocky body carries the fossil-plains episode (the
    # mare mask IS the volcanic record) -- so kill it surgically: a body
    # whose history has no volcanism must yield no volcanic provinces.
    eps = tuple(e for e in h.episodes if e.process != "volcanism")
    h_dead = geology.GeologicalHistory(
        planet_id=h.planet_id, accessible_surface=True,
        formation_age_gyr=h.formation_age_gyr,
        surface_age_gyr=h.surface_age_gyr,
        differentiation=h.differentiation, core_state=h.core_state,
        primary_composition=h.primary_composition,
        thermal_regime=h.thermal_regime,
        heat_flow_mw_m2=h.heat_flow_mw_m2, volcanic=h.volcanic,
        volcanic_style=h.volcanic_style, impact_history=h.impact_history,
        water_history=h.water_history, weathering=h.weathering,
        crust_mode=h.crust_mode, metamorphic_grade=h.metamorphic_grade,
        episodes=eps,
    )
    assert h_dead.invariants() == []
    pm = partition(dead, h_dead)
    assert not any(prov.kind in ("volcanic-plains", "volcanic-province")
                   for prov in pm.provinces)


def test_polar_provinces_require_the_cold_gate() -> None:
    """A hot body never grows polar volatile provinces, whatever its ice."""
    hot = make_planet("proc-hot", temp_c=170.0, tectonics="ancient",
                      age_gyr=4.4, chemistry=())
    h = geology.geological_history(hot, EPISODE_SEED)
    pm = partition(hot, h)
    assert not any(prov.kind == "polar-volatiles" for prov in pm.provinces)
    cold = make_planet("proc-cold", temp_c=-90.0, tectonics="ancient",
                       age_gyr=4.4, chemistry=(), landscape="icy")
    h2 = geology.geological_history(cold, EPISODE_SEED)
    pm2 = partition(cold, h2)
    assert any(prov.kind == "polar-volatiles" for prov in pm2.provinces)


def test_surface_array_misshape_is_refused() -> None:
    p = make_planet("proc-shape")
    h = geology.geological_history(p, EPISODE_SEED)
    with pytest.raises(ValueError, match="shape"):
        geology.partition_provinces(
            p, h,
            heights_km=np.zeros((64, 32)),
            mare=np.zeros((32, 64), dtype=bool),
            terrain_classes=np.zeros((64, 32), dtype=np.uint8),
            episode_seed=EPISODE_SEED,
        )
    with pytest.raises(ValueError, match="history is for"):
        geology.partition_provinces(
            p, geology.geological_history(make_planet("other-id"),
                                          EPISODE_SEED),
            heights_km=np.zeros((64, 32)),
            mare=np.zeros((64, 32), dtype=bool),
            terrain_classes=np.zeros((64, 32), dtype=np.uint8),
            episode_seed=EPISODE_SEED,
        )


def test_module_purity_no_rng_outside_streams() -> None:
    """geology draws only through the core.rng gateway (invariant I-3)."""
    import inspect

    src = inspect.getsource(geology)
    assert "np.random." not in src.replace("np.random.Generator", "")
    assert "random.random" not in src
    assert "time.time" not in src and "datetime" not in src


# The terrain class imports must stay the honest ones (documentation pin):
# the province rules read the SAME classes the rover drives over.
def test_terrain_class_constants_are_the_engine_ones() -> None:
    from vnp_sim.world import geology as g

    assert g.TERRAIN_ICE == TERRAIN_ICE
    assert g.TERRAIN_ROCKS == TERRAIN_ROCKS
    assert g.TERRAIN_CLIFF == TERRAIN_CLIFF
