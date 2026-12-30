"""GEO-9 slice-1 pins: the stratigraphic subsurface (TZ-PLANETARY-GEOLOGY
PART XX section 59.1; world/subsurface.py).

The slice's criterion (TZ 59.1): the simulator distinguishes regolith,
sedimentary fills, volcanic covers, intrusives, metamorphic complexes, the
crust and ice/volatile horizons as an ORDERED layer stack with physically
meaningful per-layer properties -- and never replaces an honestly unknown
value with a convenient constant. These pins hold:

* determinism: same (planet, history, provinces, episode seed) replays
  bit-identical; the draws live on the geo:<pid>:subsurface stream created
  inside the call, and no surface stream is ever touched (the
  legacy-anchor discipline);
* bookkeeping: top-down non-overlapping stacks, first layer at 0.0 m,
  contiguous contacts, layer_at() at the boundaries (the deeper unit owns
  the contact -- the drilling convention);
* the bounded depth: every column closes at exactly the
  ore_deposits.subsurface_column bottom (one truth with GEO-3), so every
  typed deposit depth sits inside its province's stratigraphic column;
* causality: icy bodies grow ice shells, cold-trap provinces grow caps,
  volcanic provinces grow volcanic covers scaled to the volcanism window,
  sedimentary fills exist ONLY where a water history ran (the surgical
  pin strips Mars' water episodes and the fills vanish), metamorphic
  basements only where the plate regime produced grades, ancient airless
  bodies grow km-scale megaregolith and young ones do not;
* physical honesty: densities inside the documented per-kind bands, ice
  anchored at the pure-ice 917 kg/m3 with a small rocky lag, volatile
  content bounded by the measured crust chemistry (+ the documented 5%
  allowance), None where the chemistry is unmeasured;
* catalog-only mineralogy: layer modal lists name GEO-1/3 phases only and
  close to 1.0; derived_from cites only realized history processes;
  grade_hint stays inside the province's GEO-3 deposit classes;
* to_facts(): the only serialization -- JSON-safe, rounded, round-trips.
"""

from __future__ import annotations

import inspect
import json
import math

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.universe.catalog import Planet, real_sol_planets
from vnp_sim.world import geochem, geology, mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import subsurface as ss
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.geology import ProvinceMap
from vnp_sim.world.state import WorldState

EPISODE_SEED = 42

REAL_BODIES = ("sol-mercury", "sol-venus", "sol-earth", "sol-mars", "sol-ceres")

#: The documented per-kind density bands (kg/m3; the module's inline Class
#: comments are the source -- the numbers are the pins, like every band
#: pin in this suite). Ice: pure water ice 917 (Class-A) plus a <= 4 vol%
#: rocky lag keeps the bulk under 1000.
DENSITY_BANDS = {
    "regolith": (1500.0, 2200.0),
    "megaregolith": (2000.0, 2600.0),
    "volcanic": (2700.0, 3350.0),
    "intrusive": (2800.0, 3400.0),
    "sedimentary": (2000.0, 2900.0),
    "metamorphic": (2500.0, 2950.0),
    "hydrated": (2000.0, 3000.0),
    "crust": (2600.0, 3400.0),
    "ice": (917.0, 1000.0),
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
    """A procedural rocky body with catalog-realistic defaults."""
    base = dict(
        id=pid, star_id="sol", name=pid, a_au=1.0, period_years=1.0,
        phase0_rad=0.0, radius_km=6371.0, temp_c=15.0, resource_rich=1.0,
        density_kg_m3=5514.0, age_gyr=4.0, gravity_ms2=9.81,
        landscape="rocky", tectonics="plate-active",
    )
    base.update(kw)
    return Planet(**base)


def stack_for(planet: Planet, episode_seed: int = EPISODE_SEED):
    """History + surface + provinces + subsurface model in one call."""
    h = geology.geological_history(planet, episode_seed)
    w = surface_for(planet, episode_seed)
    pm = geology.partition_provinces(
        planet, h, heights_km=w.heights, mare=w.mare,
        terrain_classes=w.terrain, episode_seed=episode_seed,
        craters=tuple(w.craters),
    )
    model = ss.build_subsurface(planet, h, pm, episode_seed)
    return h, w, pm, model


@pytest.fixture(scope="module")
def real_models(sol):
    """The five rocky real bodies, full stacks, module-scoped (the surface
    builds are the expensive part -- every real-body pin below reuses
    this; the same shape as tests/test_ore_deposits.py's real_maps)."""
    out = {}
    for pid in REAL_BODIES:
        p = by_id(sol, pid)
        h, w, pm, model = stack_for(p)
        out[pid] = (p, h, w, pm, model)
    return out


@pytest.fixture(scope="module")
def proc_models():
    """The three procedural pins: a cold icy body, a young airless body
    and an ancient airless body (all built once, shared by the pins)."""
    bodies = (
        # the icy-hull test body: cold, icy landscape, measured icy
        # chemistry (the test_ore_deposits proc-cold-icy recipe)
        make_planet(
            "proc-cold-icy", temp_c=-90.0, landscape="icy",
            radius_km=1800.0, density_kg_m3=2600.0, gravity_ms2=1.31,
            tectonics="ancient", age_gyr=4.2,
            chemistry=geochem.draw_rocky_chemistry(generator(7005),
                                                   True, False),
        ),
        # young airless: a 0.8 Gyr surface with no atmosphere and no
        # measured chemistry (170 C cooks the atmosphere off)
        make_planet("proc-young-airless", temp_c=170.0, age_gyr=0.8,
                    tectonics="ancient", chemistry=()),
        # ancient airless: 4.4 Gyr, saturated record, no chemistry
        make_planet("proc-hot-airless", temp_c=170.0, tectonics="ancient",
                    age_gyr=4.4, chemistry=()),
    )
    out = {}
    for p in bodies:
        h, w, pm, model = stack_for(p)
        out[p.id] = (p, h, w, pm, model)
    return out


# ------------- determinism and purity (the stream discipline) --------------


def test_build_replays_identical_per_seed(real_models) -> None:
    p, h, _w, pm, model = real_models["sol-mars"]
    again = ss.build_subsurface(p, h, pm, EPISODE_SEED)
    assert again == model
    assert again.to_facts() == model.to_facts()
    # a different episode seed re-draws the same causal bands differently
    other = ss.build_subsurface(p, h, pm, 777)
    assert other != model


def test_subsurface_never_touches_the_surface_streams(sol) -> None:
    """The geo:<pid>:subsurface stream is DERIVED from the episode seed;
    the surface registry's state is byte-identical before/after and the
    surface arrays are untouched (the legacy-anchor rule)."""
    mars = by_id(sol, "sol-mars")
    world = surface_for(mars)
    state_before = world._rngs.to_state()
    _h, _w, _pm, model = stack_for(mars)
    assert model.columns
    assert world._rngs.to_state() == state_before
    # a fresh identical build matches byte-for-byte: subsurface mutated
    # nothing anywhere
    fresh = surface_for(mars)
    for arr_a, arr_b in ((world.heights, fresh.heights),
                         (world.mare, fresh.mare),
                         (world.terrain, fresh.terrain),
                         (world.deposit_abundance, fresh.deposit_abundance)):
        assert np.array_equal(arr_a, arr_b)


# ------------- bookkeeping: the top-down stack contracts -------------------


def test_columns_are_clean_top_down_stacks(real_models) -> None:
    for pid, (_p, _h, _w, _pm, model) in real_models.items():
        assert model.planet_id == pid
        for col in model.columns:
            assert col.planet_id == pid
            assert col.layers, pid
            assert col.layers[0].top_m == 0.0, (pid, col.province_kind)
            assert col.total_depth_m == col.layers[-1].bottom_m
            for lay in col.layers:
                assert lay.kind in ss.LAYER_KINDS, (pid, lay.kind)
                assert math.isfinite(lay.bottom_m)
                assert lay.bottom_m > lay.top_m
                assert lay.uncertainty.class_letter in ("A", "B", "C")
                assert 0.0 < lay.uncertainty.plus_minus_pct <= 100.0
            for upper, lower in zip(col.layers, col.layers[1:],
                                    strict=False):
                assert lower.top_m == upper.bottom_m, (
                    pid, col.province_pid, upper.name, lower.name)


def test_layer_at_boundaries_and_outside(real_models) -> None:
    model = real_models["sol-mars"][4]
    col = model.columns[0]
    assert col.layer_at(0.0) is col.layers[0]
    assert col.layer_at(-0.5) is None
    assert col.layer_at(col.total_depth_m + 0.5) is None
    # the column bottom itself belongs to the last unit (inclusive close)
    assert col.layer_at(col.total_depth_m) is col.layers[-1]
    # the internal contact belongs to the DEEPER unit (drilling convention)
    for upper, lower in zip(col.layers, col.layers[1:], strict=False):
        assert col.layer_at(upper.bottom_m) is lower
    # every layer owns its mid-depth, on every real body
    for _pid, (_p, _h, _w, _pm, mdl) in real_models.items():
        for c in mdl.columns:
            for lay in c.layers:
                mid = 0.5 * (lay.top_m + lay.bottom_m)
                found = c.layer_at(mid)
                assert found is not None and found.top_m <= mid < found.bottom_m


def test_total_depth_echoes_the_deposit_column_bounds(real_models) -> None:
    """One truth with GEO-3: the stack refines the bounded depth interval
    ``ore_deposits.subsurface_column`` already states, so every column
    closes at exactly the deposit column bottom -- and every typed deposit
    therefore sits inside its province's stratigraphic column."""
    for _pid, (p, h, _w, _pm, model) in real_models.items():
        column = od.subsurface_column(p, h)
        bottom = column[-1].top_m + column[-1].thickness_m
        for col in model.columns:
            assert col.total_depth_m == bottom
    p, h, _w, pm, model = real_models["sol-mars"]
    dmap = od.generate_typed_deposits(p, h, pm, episode_seed=EPISODE_SEED)
    assert dmap.deposits
    for d in dmap.deposits:
        col = model.column_at(d.province_pid)
        assert 0.0 <= d.depth_center_m <= col.total_depth_m, d.did


# ------------- catalog honesty: mineralogy, causality, forward links -------


def test_layer_mineralogy_is_catalog_only_and_closes(real_models) -> None:
    for pid, (_p, _h, _w, _pm, model) in real_models.items():
        for col in model.columns:
            for lay in col.layers:
                total = math.fsum(w for _, w in lay.mineralogy)
                assert abs(total - 1.0) < 1e-9, (pid, lay.name, total)
                for mid, share in lay.mineralogy:
                    assert mid in mineralogy.PHASE_IDS, (pid, lay.name, mid)
                    assert share > 0.0
                    assert isinstance(share, float)  # JSON-safe source values


def test_derived_from_and_grade_hints_stay_causal(real_models) -> None:
    """Every layer cites only processes the history really realized, and
    its grade hints stay inside the province's GEO-3 deposit classes."""
    for pid, (_p, h, _w, pm, model) in real_models.items():
        realized = h.processes()
        for prov, col in zip(pm.provinces, model.columns, strict=True):
            assert col.province_pid == prov.pid
            assert col.province_kind == prov.kind
            for lay in col.layers:
                assert lay.derived_from, (pid, lay.name)
                assert set(lay.derived_from) <= realized, (pid, lay.name)
                assert set(lay.grade_hint) <= set(prov.deposit_classes)
                assert all(c in od.DEPOSIT_TYPES for c in lay.grade_hint)


# ------------- causality: the layer gates (TZ 59.1 -> the GEO-2 truth) -----


def test_icy_bodies_grow_ice_layers_anchored_at_917(proc_models) -> None:
    """The icy-hull body: every province's column carries an ice shell;
    the ice density stays anchored between the pure-water 917 kg/m3
    (Class-A) and the < 1000 bulk a <= 4% rocky lag allows; the volatile
    content is the layer's own free water (> 90%)."""
    p, h, _w, pm, model = proc_models["proc-cold-icy"]
    assert geochem.water_wt(p.chemistry) is not None
    assert h.water_history == "ice-dominated"
    assert len(model.columns) == len(pm.provinces)
    for col in model.columns:
        ice = [lay for lay in col.layers if lay.kind == "ice"]
        assert ice, col.province_kind
        assert any(lay.name == "ice shell" for lay in ice)
        for lay in ice:
            assert 917.0 <= lay.density_kg_m3 < 1000.0
            assert 0.9 <= lay.volatile_wt <= 1.0
            assert lay.strength_mpa is not None
            assert 1.0 <= lay.strength_mpa <= 12.0
            assert lay.conductivity_w_mk is not None
            assert 2.2 <= lay.conductivity_w_mk <= 3.0


def test_polar_provinces_get_ice_caps(real_models) -> None:
    """Cold-trap provinces model the cap AT THE SURFACE (the cap buries the
    gardening zone; its own dust lag is the surface unit), citing the
    deposition/cryo window that built it."""
    for pid in ("sol-mars", "sol-ceres"):
        _p, _h, _w, _pm, model = real_models[pid]
        polar = [c for c in model.columns
                 if c.province_kind == "polar-volatiles"]
        assert polar, pid  # both pinned cold bodies keep polar provinces
        for col in polar:
            cap = col.layers[0]
            assert cap.name == "ice cap" and cap.kind == "ice"
            assert cap.top_m == 0.0
            assert 0.9 <= cap.volatile_wt <= 1.0
            assert set(cap.derived_from) <= {
                "volatile-deposition", "cryovolcanism"}
            assert cap.derived_from  # a real window, never fabricated
        # the non-polar provinces of the same body grow NO cap
        for col in model.columns:
            if col.province_kind != "polar-volatiles":
                assert not any(lay.name == "ice cap"
                               for lay in col.layers)


def test_volcanic_provinces_get_volcanic_cover(real_models) -> None:
    """Venus (100% volcanic kinds, pinned in GEO-2) resolves a volcanic
    cover in EVERY column; Mercury's volcanic provinces keep theirs while
    its impact/primordial provinces honestly do not (the cover follows the
    province kind + the realized volcanism window, never a global bonus)."""
    venus = real_models["sol-venus"][4]
    for col in venus.columns:
        assert any(lay.kind == "volcanic" for lay in col.layers)
    mercury = real_models["sol-mercury"][4]
    saw_volcanic_kind = False
    for col in mercury.columns:
        if col.province_kind in ("volcanic-plains", "volcanic-province"):
            saw_volcanic_kind = True
            cover = [lay for lay in col.layers if lay.kind == "volcanic"]
            assert cover, col.province_kind
            assert cover[0].derived_from == ("volcanism",)
            assert 100.0 <= cover[0].bottom_m - cover[0].top_m <= 2500.0
        else:
            assert not any(lay.kind == "volcanic" for lay in col.layers)
        assert not any(lay.kind == "ice" for lay in col.layers)
    assert saw_volcanic_kind  # Mercury's pinned kinds include volcanic ones


def test_sedimentary_fill_needs_a_water_history(real_models) -> None:
    """Never fabricated: Mercury (cold-traps) and Venus (none) carry no
    sedimentary layer anywhere; Earth's basin resolves the fill; strip
    Mars' water episodes surgically (the h_dead precedent) and the fills
    vanish with the provinces that needed them."""
    for pid in ("sol-mercury", "sol-venus"):
        for col in real_models[pid][4].columns:
            assert not any(lay.kind == "sedimentary" for lay in col.layers), pid
    earth = real_models["sol-earth"][4]
    basin = next(c for c in earth.columns
                 if c.province_kind == "sedimentary-basin")
    fill = [lay for lay in basin.layers if lay.kind == "sedimentary"]
    assert fill and fill[0].name == "sedimentary fill"
    assert set(fill[0].derived_from) <= {"sedimentation", "aqueous"}
    # the surgical strip: no water episodes, no basins, no fills
    p, h, w, _pm, _model = real_models["sol-mars"]
    eps = tuple(e for e in h.episodes
                if e.process not in ("aqueous", "sedimentation"))
    h_dry = geology.GeologicalHistory(
        planet_id=h.planet_id, accessible_surface=h.accessible_surface,
        formation_age_gyr=h.formation_age_gyr,
        surface_age_gyr=h.surface_age_gyr,
        differentiation=h.differentiation, core_state=h.core_state,
        primary_composition=h.primary_composition,
        thermal_regime=h.thermal_regime,
        heat_flow_mw_m2=h.heat_flow_mw_m2,
        volcanic=h.volcanic, volcanic_style=h.volcanic_style,
        impact_history=h.impact_history, water_history="none",
        weathering=h.weathering, crust_mode=h.crust_mode,
        metamorphic_grade=h.metamorphic_grade, episodes=eps,
    )
    assert h_dry.invariants() == []
    pm_dry = geology.partition_provinces(
        p, h_dry, heights_km=w.heights, mare=w.mare,
        terrain_classes=w.terrain, episode_seed=EPISODE_SEED,
        craters=tuple(w.craters),
    )
    assert not any(prov.kind in ("sedimentary-basin", "evaporite-basin")
                   for prov in pm_dry.provinces)
    model_dry = ss.build_subsurface(p, h_dry, pm_dry, EPISODE_SEED)
    for col in model_dry.columns:
        assert not any(lay.kind == "sedimentary" for lay in col.layers)


def test_ancient_airless_regolith_grows_thick_young_stays_thin(
        real_models, proc_models) -> None:
    """Mercury (4.4 Gyr, airless, saturated record) grows the km-scale
    megaregolith under a meters-scale gardening zone; the 0.8 Gyr airless
    body grows only the thin fine regolith and NO megaregolith at all."""
    mercury = real_models["sol-mercury"][4]
    for col in mercury.columns:
        fine = [lay for lay in col.layers if lay.kind == "regolith"]
        mega = [lay for lay in col.layers if lay.kind == "megaregolith"]
        assert fine and all(lay.bottom_m - lay.top_m <= 60.0 for lay in fine)
        assert mega and all(
            lay.bottom_m - lay.top_m >= 1000.0 for lay in mega), col.province_kind
    deepest_mega = min(lay.bottom_m for col in mercury.columns
                       for lay in col.layers if lay.kind == "megaregolith")
    young = proc_models["proc-young-airless"][4]
    gardening = 0.0
    for col in young.columns:
        assert not any(lay.kind == "megaregolith" for lay in col.layers)
        fine = [lay for lay in col.layers if lay.kind == "regolith"]
        assert fine and all(lay.bottom_m - lay.top_m <= 60.0 for lay in fine)
        gardening = max(gardening, max(lay.bottom_m for lay in fine))
    assert deepest_mega > gardening  # ancient saturated >> young


def test_metamorphic_basement_only_where_supported(real_models,
                                                   proc_models) -> None:
    """The plate regime is the premise: Earth's orogenic belts resolve the
    metamorphic basement; Mercury/Venus (grade "none"/"low" without the
    plate kinds) and the stagnant-lid airless body grow none at all."""
    earth = real_models["sol-earth"][4]
    orogens = [c for c in earth.columns if c.province_kind == "orogenic-belt"]
    assert orogens
    for col in orogens:
        basement = [lay for lay in col.layers if lay.kind == "metamorphic"]
        assert basement and basement[0].name == "metamorphic basement"
        assert set(basement[0].derived_from) <= {"metamorphism", "tectonics"}
    for pid in ("sol-mercury", "sol-venus"):
        for col in real_models[pid][4].columns:
            assert not any(lay.kind == "metamorphic"
                           for lay in col.layers), pid
    for col in proc_models["proc-hot-airless"][4].columns:
        assert not any(lay.kind == "metamorphic" for lay in col.layers)


# ------------- physical honesty: the documented Class-A/B/C bands ----------


def test_densities_stay_in_documented_per_kind_bands(real_models,
                                                     proc_models) -> None:
    models = [entry[4] for entry in real_models.values()]
    models += [entry[4] for entry in proc_models.values()]
    for model in models:
        for col in model.columns:
            for lay in col.layers:
                lo, hi = DENSITY_BANDS[lay.kind]
                assert lo <= lay.density_kg_m3 <= hi, (
                    model.planet_id, lay.name, lay.density_kg_m3)


def test_volatile_wt_bounded_by_chemistry_and_none_without_it(
        real_models, proc_models) -> None:
    """Rock layers never claim more volatile mass than the measured crust
    water share plus the documented 5% Class-C allowance; ice layers carry
    their own free water (the concentration mechanism); bodies without
    measured chemistry honestly report None everywhere."""
    for pid, (p, _h, _w, _pm, model) in real_models.items():
        water = geochem.water_wt(p.chemistry)
        assert water is not None, pid  # the five real bodies are measured
        for col in model.columns:
            for lay in col.layers:
                if lay.kind == "ice":
                    assert 0.9 <= lay.volatile_wt <= 1.0, (pid, lay.name)
                else:
                    assert lay.volatile_wt is not None, (pid, lay.name)
                    assert lay.volatile_wt <= water + 0.05 + 1e-9, (
                        pid, lay.name, lay.volatile_wt)
                    assert lay.volatile_wt >= 0.0
    # the icy-hull body keeps the same bound (its chemistry is measured)
    p, _h, _w, _pm, model = proc_models["proc-cold-icy"]
    water = geochem.water_wt(p.chemistry)
    for col in model.columns:
        for lay in col.layers:
            if lay.kind != "ice":
                assert lay.volatile_wt <= water + 0.05 + 1e-9
    # no measured chemistry -> the honest None, everywhere, no constants
    for pid in ("proc-young-airless", "proc-hot-airless"):
        for col in proc_models[pid][4].columns:
            for lay in col.layers:
                assert lay.volatile_wt is None, (pid, lay.name)


# ------------- serialization and accessors ---------------------------------


def test_to_facts_is_json_safe(real_models) -> None:
    p, _h, _w, pm, model = real_models["sol-mars"]
    facts = model.to_facts()
    # JSON round-trips the whole snapshot (any numpy value would explode
    # here -- the pin IS the round-trip)
    assert json.loads(json.dumps(facts)) == facts
    assert facts["planet_id"] == p.id
    assert facts["n_columns"] == len(pm.provinces)
    assert len(facts["columns"]) == len(model.columns)
    for col, colf in zip(model.columns, facts["columns"], strict=True):
        assert colf["province"] == col.province_pid
        assert colf["kind"] == col.province_kind
        assert colf["n_layers"] == len(col.layers)
        assert colf["total_depth_m"] == col.total_depth_m
        for lay, layf in zip(col.layers, colf["layers"], strict=True):
            assert layf["name"] == lay.name
            assert layf["top_m"] == lay.top_m
            assert layf["bottom_m"] == lay.bottom_m
            assert layf["dominant_mineral"] == lay.mineralogy[0][0]
            assert layf["uncertainty_class"] == lay.uncertainty.class_letter
            assert layf["uncertainty_pct"] == lay.uncertainty.plus_minus_pct
            assert layf["derived_from"] == list(lay.derived_from)
            assert layf["grade_hint"] == list(lay.grade_hint)
            # rounded floats, exactly what the snapshot contract demands
            assert isinstance(layf["top_m"], float)
            assert round(layf["top_m"], 1) == layf["top_m"]
            assert isinstance(layf["density_kg_m3"], float)


def test_column_at_lookup_and_refusal(real_models) -> None:
    p, _h, _w, pm, model = real_models["sol-mars"]
    assert len(model.columns) == len(pm.provinces)
    for prov in pm.provinces:
        col = model.column_at(prov.pid)
        assert col.province_pid == prov.pid
        assert col.province_kind == prov.kind
        assert col.planet_id == p.id
    for bad in (-1, len(pm.provinces), 10_000):
        with pytest.raises(ValueError, match="no subsurface column"):
            model.column_at(bad)


def test_giants_and_mismatched_inputs_refuse_loudly(sol,
                                                     real_models) -> None:
    p = by_id(sol, "sol-jupiter")
    h = geology.geological_history(p, EPISODE_SEED)
    empty = ProvinceMap(planet_id=p.id, provinces=(),
                        grid=np.zeros((64, 32), dtype=np.int16),
                        block_shape=(8, 4))
    with pytest.raises(ValueError, match="no solid surface"):
        ss.build_subsurface(p, h, empty, EPISODE_SEED)
    mars, mars_h, _w, mars_pm, _m = real_models["sol-mars"]
    earth_h = real_models["sol-earth"][1]
    with pytest.raises(ValueError, match="history is for"):
        ss.build_subsurface(mars, earth_h, mars_pm, EPISODE_SEED)
    with pytest.raises(ValueError, match="province map is for"):
        ss.build_subsurface(mars, mars_h, ProvinceMap(
            planet_id="someone-else", provinces=(),
            grid=np.zeros((64, 32), dtype=np.int16), block_shape=(8, 4)),
            EPISODE_SEED)


# ------------- module purity (invariant I-3 + the layer rule) --------------


def test_module_purity_no_rng_outside_streams() -> None:
    """subsurface draws only through the core.rng gateway (invariant I-3),
    receives no registry of any surface, and never imports the universe
    package (the layer rule, tests/test_layer_contracts.py)."""
    src = inspect.getsource(ss)
    assert "np.random." not in src.replace("np.random.Generator", "")
    assert "random.random" not in src
    assert "time.time" not in src and "datetime" not in src
    assert "RngRegistry" not in src  # no registry is ever received/held
    assert "vnp_sim.universe" not in src
