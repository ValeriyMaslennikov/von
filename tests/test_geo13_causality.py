"""GEO-13 battery 2: the WORLD-side qualification of deposit causality
(TZ-PLANETARY-GEOLOGY PART XX section 63.3; night 69).

Section 63.3 demands, for every deposit type, a traceable causal chain
formation-history -> province -> deposit, and the EXCLUSION of five failure
modes: minerals without available chemical components, deposits without
their required processes, provinces that do not influence deposits,
identical conditions producing unexplained different results, and deposits
that exist only to serve the probe's production needs. This battery
qualifies exactly that, from the world's OWN books -- the history records,
the province maps, the typed deposit records and the mineralogy catalog --
re-deriving every causal gate from OUTPUT (the type registry
``ore_deposits.DEPOSIT_TYPES`` is the world's own type table, read as
data; no generator internal is called to manufacture the audit).

The corpus is bounded by design: the seed-42 protocol universe (22 landable
bodies, built through the sim's own get_surface construction, ~9 s
module-scoped) + the seven GEO-7 Class-anchor scenario worlds + the
wet/dry twin pair (the multi-province premise with the H2O constituent
stripped: the contrapositive pin -- strip the premise and the water-gated
geology vanishes) + the seafloor-massive-sulfide surgical fixture (the
registered GEO-2 rarity: the hydrothermal-district province band, pinned
the test_ore_deposits.py way, never by weakening a gate).

What these pins hold, one per 63.3 clause:

* "deposit without its required processes" -- corpus-wide, every deposit
  re-derives its whole chain: the origin process is one of its province's
  OWN processes, one of the type's required processes acted on that
  province, the type is legal in the province, the host rock sits in the
  province's ensemble, and every body-level gate (water / evaporite /
  cold / cryovolcanism / impact) holds. All 16 types appear with legal
  provenance: 15 naturally (pinned census counts) + the sixteenth through
  the surgical fixture.
* "mineral without available components" -- corpus-wide, every carrier's
  XRF-tracked cations (Si, Ti, Al, Fe, Mg, Ca, S, Na) are present in the
  planet's own chemistry; the below-detection trace set is pinned as the
  documented convention; the WATER minerals follow the HISTORY (the polar
  caps' volatile-deposition episode, the hydrated crust's own H2O share),
  never the dry-rock XRF; the three anchor chemistries are spot-checked.
* "province does not influence deposits" -- on Earth and Mars the
  deposit-type sets per province kind are exactly the archetype forward
  links, and the host rocks follow each province's own ensemble.
* "identical conditions, unexplained different results" -- determinism:
  fresh rebuilds of the same world are identical to the last float, for
  the scan body, the twin and the surgical fixture alike.
* "deposits for the probe's convenience" -- the insufficient Class-anchor
  world: the qualifying deposit classes are absent surface-reachable and
  the world invents nothing (every reachable share inside the lean band;
  the rich bodies sit below every drill's reach).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import replace

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.universe import geo_scenarios as gs
from vnp_sim.universe.catalog import Planet
from vnp_sim.universe.sim import SimState
from vnp_sim.world import geochem, geology, mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.geology import ProvinceMap, ProvinceModel
from vnp_sim.world.state import WorldState

SEED = 42
EPISODE_SEED = 42

#: The XRF major-oxide cations the crust chemistry tracks (geochem.OXIDES)
#: -- the components a carrier may need without being below the report's
#: detection limit. The rest of the catalog's elements (C, Cl, Cr, Cu, K,
#: Ni, P, B -- and H, which belongs to the WATER story) are the documented
#: below-detection/structural conventions, pinned as such below.
XRF_CATIONS = ("Si", "Ti", "Al", "Fe", "Mg", "Ca", "S", "Na")

_WATER_CLASSES = ("persistent", "transient-ancient")

#: The water-gated deposit classes (GEO-3's own causal body gates, restated
#: from the type registry's semantics; a world without a water history can
#: never carry these -- the contrapositive pin below strips exactly these).
WATER_GATED = (
    "placer", "sedimentary", "diagenetic", "evaporite",
    "cryogenic", "hydrated", "brine-derived",
    "hydrothermal-vein", "seafloor-massive-sulfide",
)


@contextmanager
def _real_universe_env():
    """The GEO-8 battery's flag discipline: conftest sets VON_SOLAR_LEGACY=1
    for the regression corpus; the scan needs the REAL measured bodies, so
    the flag is cleared for the CONSTRUCTION only and restored after."""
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
    """The seed-42 protocol universe: every landable body's geo stack
    through the sim's own construction path. Entries are (planet, history,
    provinces, typed_map) -- the world's truth-side books."""
    with _real_universe_env():
        sim = SimState.create(seed=SEED)
        entries: dict[str, tuple] = {}
        for _sid, planets in sim.planets_by_star.items():
            for p in planets:
                if not p.landable:
                    continue
                sim.get_surface(p.id)
                h, pm, tmap = sim._geo_stacks[p.id]
                entries[p.id] = (p, h, pm, tmap)
    return sim, entries


@pytest.fixture(scope="module")
def worlds():
    """The seven GEO-7 Class-anchor scenario worlds (episode seed 65)."""
    return {name: gs.build_world(name, gs.SCENARIO_SEED)
            for name in gs.SCENARIOS}


# ---------------- the twin + surgical constructions (the premises) ---------


def _stack_for(planet: Planet, episode_seed: int = gs.SCENARIO_SEED):
    """History + surface + provinces + typed deposits for an arbitrary
    planet, the geo_scenarios.build_world construction order verbatim
    (the ore_deposits battery's full_stack pattern)."""
    h = geology.geological_history(planet, episode_seed)
    rngs = RngRegistry(stream_seed(episode_seed, f"surface:{planet.id}"))
    surface = WorldState(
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
                if planet.atmosphere_composition != "" else None
            ),
            chemistry=planet.chemistry,
        ),
        env_seed=episode_seed,
    )
    pm = geology.partition_provinces(
        planet, h, heights_km=surface.heights, mare=surface.mare,
        terrain_classes=surface.terrain, episode_seed=episode_seed,
        craters=tuple(surface.craters),
    )
    dm = od.generate_typed_deposits(
        planet, h, pm, episode_seed=episode_seed
    )
    return h, surface, pm, dm


def _wet_dry_twins():
    """The 63.3 contrapositive premise pair: the GEO-7 multi-province
    Class anchor and the SAME body with the H2O constituent stripped --
    identical formation facts (radius, density, temperature, age,
    tectonics, the oxide set) except the one water premise."""
    wet = gs.scenario_planet("multi-province")
    dry = replace(
        wet, id="geo7-multi-dry",
        chemistry=tuple((n, v) for n, v in wet.chemistry if n != "H2O"),
    )
    return (wet, *_stack_for(wet)), (dry, *_stack_for(dry))


def _sms_fixture():
    """The seafloor-massive-sulfide surgical fixture, pinned the
    test_ore_deposits.py way (the registered rarity: the
    hydrothermal-district province band is rare by GEO-2 geometry)."""
    wet_chem = geochem.draw_rocky_chemistry(generator(7005), True, False)
    p = Planet(
        id="proc-sms", star_id="sol", name="proc-sms", a_au=1.0,
        period_years=1.0, phase0_rad=0.0, radius_km=6371.0, temp_c=20.0,
        resource_rich=1.0, density_kg_m3=5514.0, age_gyr=1.5,
        gravity_ms2=9.81, landscape="rocky", tectonics="episodic",
        chemistry=wet_chem,
    )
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
    pm = ProvinceMap(
        planet_id=p.id, provinces=(prov,),
        grid=np.zeros((64, 32), dtype=np.int16), block_shape=(8, 4),
    )
    dm = od.generate_typed_deposits(p, h, pm, episode_seed=EPISODE_SEED)
    return p, h, pm, dm


def _corpus(scan, worlds):
    """Every (planet, history, provinces, typed) the audit runs over: the
    22 scan bodies + the 7 scenario worlds + the twin pair + the surgical
    SMS fixture -- 32 worlds, 649 deposits (the pinned census below)."""
    _sim, entries = scan
    out = list(entries.values())
    out += [
        (w.planet, w.history, w.provinces, w.typed) for w in worlds.values()
    ]
    for planet, h, _surface, pm, dm in _wet_dry_twins():
        out.append((planet, h, pm, dm))
    out.append(_sms_fixture())
    return out


# ---------------- the audits (re-derived from OUTPUT records) -------------


def _chain_violations(p, h, pm, tmap) -> list[str]:
    """Re-derive every causal gate from the OUTPUT records alone.

    For each deposit: the type is legal in its province (the GEO-2 forward
    link), one of the type's required processes acted ON THAT PROVINCE,
    the recorded origin process is one of the province's own processes, the
    host rock sits in the province's rock ensemble (or is one of the
    type's process-created bodies), and every body-level gate holds --
    re-derived from the world's own facts (water history, mean
    temperature, cryovolcanism episode, impact record)."""
    bad: list[str] = []
    for d in tmap.deposits:
        tag = f"{p.id}:{d.did}"
        prov = pm.provinces[d.province_pid]
        spec = od.DEPOSIT_TYPES[d.dtype]
        if d.dtype not in prov.deposit_classes:
            bad.append(f"{tag}: type not allowed in {prov.kind}")
        if not any(proc in prov.processes
                   for proc in spec.required_process):
            bad.append(f"{tag}: no required process acted on the province")
        if d.origin_process not in prov.processes:
            bad.append(f"{tag}: origin process not a province process")
        if d.province_kind != prov.kind:
            bad.append(f"{tag}: province kind mismatch")
        if d.dtype == "placer" and h.water_history not in _WATER_CLASSES:
            bad.append(f"{tag}: placer without the water gate")
        if d.dtype == "evaporite" and h.water_history != "transient-ancient":
            bad.append(f"{tag}: evaporite without the closing-basin gate")
        if d.dtype == "cryogenic" and p.temp_c >= -40.0:
            bad.append(f"{tag}: cryogenic on a warm body")
        if d.dtype in ("hydrated", "brine-derived") \
                and not h.has_episode("cryovolcanism"):
            bad.append(f"{tag}: hydrated/brine without cryovolcanism")
        if d.dtype == "impact-reworked" \
                and h.impact_history not in ("saturated", "heavy"):
            bad.append(f"{tag}: impact-reworked without the heavy record")
        ensemble = {rid for rid, _ in prov.rocks}
        if d.host_rock not in ensemble | set(spec.type_hosts):
            bad.append(f"{tag}: host {d.host_rock} outside the province")
        total = sum(w for _, w in d.carriers)
        if abs(total - 1.0) > 1e-9:
            bad.append(f"{tag}: carrier shares sum {total!r}")
        for pid, _ in d.carriers:
            if pid not in mineralogy.PHASE_IDS:
                bad.append(f"{tag}: carrier {pid!r} not a catalog phase")
    return bad


def _component_violations(p, tmap) -> list[str]:
    """No mineral without available components: every carrier's elements
    that the crust XRF table TRACKS must be present in the planet's own
    chemistry. Elements outside the tracked set are the documented
    below-detection trace convention (pinned separately); H belongs to
    the water story (the history gates), pinned separately."""
    chem = dict(p.chemistry)
    available = {el for ox, el in
                 (("SiO2", "Si"), ("TiO2", "Ti"), ("Al2O3", "Al"),
                  ("FeO", "Fe"), ("MgO", "Mg"), ("CaO", "Ca"),
                  ("S", "S"), ("Na2O", "Na"))
                 if chem.get(ox, 0.0) > 0.0}
    bad: list[str] = []
    for d in tmap.deposits:
        for pid, _share in d.carriers:
            needed = {el for el, _ in mineralogy.phase_element_fractions(pid)}
            missing = needed & set(XRF_CATIONS) - available
            if missing:
                bad.append(f"{p.id}:{d.did}:{pid}: missing {sorted(missing)}")
    return bad


# ================= the 63.3 pins ==========================================


def test_every_deposit_of_every_type_carries_its_causal_chain(scan,
                                                               worlds) -> None:
    """63.3 clause 1 ('a deposit forms without its necessary processes'
    excluded): corpus-wide over 32 worlds -- the 22 scan bodies, the 7
    Class-anchor scenarios, the wet and dry twins, the surgical SMS
    fixture -- EVERY deposit re-derives its full causal chain from the
    output records: zero violations. The world's OWN audit machinery
    (deposit_invariants) agrees on every world."""
    worlds_all = _corpus(scan, worlds)
    assert len(worlds_all) == 32
    n = 0
    for p, h, pm, tmap in worlds_all:
        assert _chain_violations(p, h, pm, tmap) == [], p.id
        assert od.deposit_invariants(p, h, pm, tmap) == [], p.id
        n += len(tmap.deposits)
    assert n == 649  # the audit is corpus-scale, not a cherry-pick


def test_fifteen_types_appear_naturally_and_one_is_registered_rare(scan,
                                                                   worlds) -> None:
    """63.3 clause 2: the deposit-type coverage census -- 15 of the 16
    types appear NATURALLY across the scan + scenarios (the pinned counts,
    dominated by the volcanic-hosted disseminations and the magmatic
    segregations that almost every rocky body carries), and the census's
    honest gap is exactly the seafloor-massive-sulfide: NO scan or scenario
    body carries a hydrothermal-district province (the registered GEO-2
    rarity -- the mid-mare/elevation overlap band), so the sixteenth type
    qualifies through the surgical fixture below, never a weakened gate."""
    _sim, entries = scan
    census: dict[str, list[int, int]] = {}
    for _pid, (_p, _h, _pm, tmap) in entries.items():
        for d in tmap.deposits:
            row = census.setdefault(d.dtype, [0, 0])
            row[0] += 1
    for w in worlds.values():
        for d in w.typed.deposits:
            row = census.setdefault(d.dtype, [0, 0])
            row[1] += 1
    assert {t: tuple(v) for t, v in census.items()} == {
        "brine-derived": (8, 2), "cryogenic": (4, 3),
        "diagenetic": (6, 9), "evaporite": (4, 8),
        "hydrated": (14, 5), "hydrothermal-vein": (5, 4),
        "impact-reworked": (18, 35), "magmatic-segregation": (86, 26),
        "metamorphic-hosted": (3, 3), "orogenic-magmatic": (19, 3),
        "placer": (3, 4), "primordial-crust": (3, 3),
        "regolith-concentrate": (56, 25), "sedimentary": (5, 6),
        "volcanic-hosted": (172, 58),
    }
    assert set(od.DEPOSIT_TYPES) - set(census) == {"seafloor-massive-sulfide"}
    # the registered rarity: no natural hydrothermal-district province
    for _pid, (_p, _h, pm, _t) in entries.items():
        assert "hydrothermal-district" not in {pr.kind for pr in pm.provinces}
    for w in worlds.values():
        assert "hydrothermal-district" not in \
            {pr.kind for pr in w.provinces.provinces}


def test_the_sixteenth_type_qualifies_through_the_surgical_fixture() -> None:
    """The seafloor-massive-sulfide path, pinned the GEO-2 way (the
    test_ore_deposits.py precedent): a hand-built hydrothermal-district
    province on a body whose history really realized hydrothermal
    circulation -- the type generates WITH its vein sibling, the audit is
    clean, the carriers are the type's own sulfide assemblage, and the
    targets are the sulfide metals (Cu/S), never free water. Natural
    occurrence is the rarity pinned above; the fixture is the surgical
    qualification, not a gate weakened."""
    p, h, pm, dm = _sms_fixture()
    types = {d.dtype for d in dm.deposits}
    assert types == {"hydrothermal-vein", "seafloor-massive-sulfide"}
    assert od.deposit_invariants(p, h, pm, dm) == []
    assert _chain_violations(p, h, pm, dm) == []
    spec = od.DEPOSIT_TYPES["seafloor-massive-sulfide"]
    for d in dm.deposits:
        if d.dtype != "seafloor-massive-sulfide":
            continue
        carriers = {c for c, _ in d.carriers}
        assert carriers <= {c for c, _ in spec.carriers}
        assert d.host_rock in spec.hosts + spec.type_hosts
        assert d.origin_process == "hydrothermal"
        assert d.target_kind == "element" and d.target in ("Cu", "S")
        assert d.geometry.form == "PIPE"  # the upflow conduit system


def test_no_mineral_without_available_components(scan, worlds) -> None:
    """63.3 clause 3 ('a mineral appears without available chemical
    components' excluded): corpus-wide, every carrier's XRF-tracked
    cations are present in its planet's own chemistry -- zero violations
    across the whole audit corpus. The elements OUTSIDE the major-oxide
    XRF report (the below-detection trace set the catalog honestly carries:
    C, Cl, Cr, Cu, K, Ni, P) are pinned as the documented convention --
    they are never silently assumed abundant; and H is the WATER story,
    pinned in the next test from the history gates."""
    worlds_all = _corpus(scan, worlds)
    untracked: set[str] = set()
    n = 0
    for p, _h, _pm, tmap in worlds_all:
        assert _component_violations(p, tmap) == [], p.id
        for d in tmap.deposits:
            n += 1
            for pid, _share in d.carriers:
                els = {e for e, _ in mineralogy.phase_element_fractions(pid)}
                untracked |= els - set(XRF_CATIONS) - {"O", "H"}
    assert n == 649
    assert untracked == {"C", "Cl", "Cr", "Cu", "K", "Ni", "P"}


def test_water_minerals_follow_the_history_not_the_xrf(scan) -> None:
    """63.3 clause 3, the water half: the H-bearing minerals' availability
    follows the WORLD's water story, never the dry-rock XRF convention.
    Mars' measured crust carries NO H2O pair (a rock analysis), yet its
    polar caps exist -- as the volatile-deposition episode's record in
    polar-volatiles provinces (the origin process names it); Mercury's
    water class is 'cold-traps' but its mean 167 C refuses the cryogenic
    gate (no cap mineralizes); Ceres' hydrated/brine deposits derive from
    the cryovolcanism episode over the 27 wt% H2O crust, their ore shares
    at the water channel's rich end (the chemistry_channel='water' scale
    of the 27% share against the 5% hydrated-crust reference)."""
    _sim, entries = scan
    mars, mercury, ceres = (entries["sol-mars"], entries["sol-mercury"],
                            entries["sol-ceres"])
    assert "H2O" not in dict(mars[0].chemistry)
    cryo = [d for d in mars[3].deposits if d.dtype == "cryogenic"]
    assert cryo and all(d.origin_process == "volatile-deposition"
                        for d in cryo)
    assert {mars[2].provinces[d.province_pid].kind for d in cryo} == {
        "polar-volatiles"}
    assert mars[1].has_episode("volatile-deposition")
    # Mercury: the water class exists, the cold gate refuses
    assert mercury[1].water_history == "cold-traps"
    assert mercury[0].temp_c == 167.0 >= -40.0
    assert "cryogenic" not in {d.dtype for d in mercury[3].deposits}
    # Ceres: the cryovolcanic hydrated crust at 27 wt% H2O
    assert geochem.water_wt(ceres[0].chemistry) == pytest.approx(0.27)
    hyd = [d for d in ceres[3].deposits if d.dtype == "hydrated"]
    brine = [d for d in ceres[3].deposits if d.dtype == "brine-derived"]
    assert len(hyd) == 3 and len(brine) == 2
    assert all(d.origin_process == "cryovolcanism" for d in hyd + brine)
    assert {ceres[2].provinces[d.province_pid].kind for d in hyd + brine} == {
        "cryo-hydrated-plains"}
    shares = sorted(d.ore_share for d in hyd + brine)
    assert shares[0] == pytest.approx(0.6156, abs=1e-4)
    assert shares[-1] == pytest.approx(0.9950, abs=1e-4)


def test_the_anchor_chemistries_supply_their_carriers(scan) -> None:
    """63.3 clause 3, the anchor spot-checks: the three measured anchor
    chemistries supply every element their deposits' carriers need --
    Mars' Fe-Ti oxide+sulfide disseminations (FeO 20.5 / TiO2 0.85 / S 2.5),
    Mars' evaporite salt suite (Na2O 1.4 / CaO 7.0 / S 2.5 -- the halite,
    gypsum, anhydrite, natrite components), and Earth's sedimentary suite
    (the CRC terrestrial set supplying Fe for the hematite, Ca for the
    calcite, Al+Si for the kaolinite/quartz). The stoichiometry is the
    catalog's own; the availability is the crust's own."""
    _sim, entries = scan
    mars, earth = entries["sol-mars"], entries["sol-earth"]
    mchem = dict(mars[0].chemistry)
    echem = dict(earth[0].chemistry)
    assert (mchem["FeO"], mchem["TiO2"], mchem["S"]) == (20.5, 0.85, 2.5)
    assert (mchem["Na2O"], mchem["CaO"]) == (1.4, 7.0)
    assert (echem["FeO"], echem["CaO"], echem["Al2O3"],
            echem["SiO2"]) == (7.2, 5.8, 15.5, 60.3)
    for pid in ("ilmenite", "magnetite", "troilite"):
        els = {e for e, _ in mineralogy.phase_element_fractions(pid)}
        assert els & set(XRF_CATIONS) <= {"Fe", "Ti", "S"}
    for pid in ("halite", "gypsum", "anhydrite", "natrite"):
        els = {e for e, _ in mineralogy.phase_element_fractions(pid)}
        assert els & set(XRF_CATIONS) <= {"Na", "Ca", "S"}
    for pid in ("hematite", "calcite", "kaolinite", "quartz"):
        els = {e for e, _ in mineralogy.phase_element_fractions(pid)}
        assert els & set(XRF_CATIONS) <= {"Fe", "Ca", "Al", "Si"}
    # and the deposit records really carry these carriers
    mars_types = {d.dtype for d in mars[3].deposits}
    assert {"volcanic-hosted", "evaporite"} <= mars_types
    assert {"sedimentary"} <= {d.dtype for d in earth[3].deposits}


def test_provinces_influence_their_deposits(scan) -> None:
    """63.3 clause 4 ('the province does not influence deposits' excluded):
    on the SAME body, different provinces carry different deposit-type
    sets exactly where their conditions differ -- Earth's orogenic belts
    carry the veins + metamorphic + orogenic-magmatic suite, its
    sedimentary basin the placer + sedimentary + diagenetic suite, its
    shields the placer + metamorphic suite, its volcanic plains the
    magmatic suite; Mars' evaporite basins, impact basins, polar caps and
    plains each carry their own. Every set is exactly its archetype's
    forward link (re-derived from the output records), and the HOST ROCKS
    follow each province's own ensemble (the veins host quartzite in the
    belts, the placers host the sandstone country rock wherever they sit)."""
    _sim, entries = scan
    earth, mars = entries["sol-earth"], entries["sol-mars"]

    def by_kind(entry):
        out: dict[str, set] = {}
        for d in entry[3].deposits:
            kind = entry[2].provinces[d.province_pid].kind
            out.setdefault(kind, set()).add(d.dtype)
        return out

    earth_map = by_kind(earth)
    assert earth_map == {
        "orogenic-belt": {"hydrothermal-vein", "metamorphic-hosted",
                          "orogenic-magmatic"},
        "sedimentary-basin": {"diagenetic", "placer", "sedimentary"},
        "stable-shield": {"metamorphic-hosted", "placer"},
        "volcanic-plains": {"magmatic-segregation", "volcanic-hosted"},
    }
    mars_map = by_kind(mars)
    assert mars_map == {
        "evaporite-basin": {"diagenetic", "evaporite"},
        "impact-basin": {"impact-reworked", "regolith-concentrate"},
        "polar-volatiles": {"cryogenic", "regolith-concentrate"},
        "volcanic-plains": {"magmatic-segregation", "regolith-concentrate",
                             "volcanic-hosted"},
    }
    # the sets are exactly the archetype forward links (GEO-2's own table)
    for kind, types in {**earth_map, **mars_map}.items():
        assert types <= set(geology._ARCHETYPES[kind].deposit_classes), kind
    # the host rocks follow the province's own ensemble
    for d in earth[3].deposits:
        prov = earth[2].provinces[d.province_pid]
        ensemble = {rid for rid, _ in prov.rocks}
        spec = od.DEPOSIT_TYPES[d.dtype]
        assert d.host_rock in ensemble | set(spec.type_hosts), d.did
    veins = [d for d in earth[3].deposits
             if d.dtype == "hydrothermal-vein"]
    assert {d.host_rock for d in veins} == {"quartzite"}
    placers = [d for d in earth[3].deposits if d.dtype == "placer"]
    assert len(placers) == 3
    assert {d.host_rock for d in placers} == {"sandstone"}


def test_stripping_the_water_premise_strips_the_deposits() -> None:
    """63.3 clause 2, the CONTRAPOSITIVE (a deposit cannot exist without
    its necessary processes): the wet/dry twin pair -- the GEO-7
    multi-province Class anchor vs the SAME body with the H2O constituent
    stripped. The wet twin (transient-ancient water) carries its
    evaporite-basin province with the evaporite + diagenetic deposits;
    the dry twin (water 'none') loses the basin province and EXACTLY the
    water-gated deposit classes -- its own impact/magmatic record stays.
    Both worlds are healthy (the audit passes on both): causality, not
    deletion."""
    wet, dry = _wet_dry_twins()
    (p_w, h_w, _s_w, pm_w, dm_w) = (*wet[0:1], *wet[1:])
    (p_d, h_d, _s_d, pm_d, dm_d) = (*dry[0:1], *dry[1:])
    assert h_w.water_history == "transient-ancient"
    assert h_d.water_history == "none"
    assert "evaporite-basin" in {pr.kind for pr in pm_w.provinces}
    assert "evaporite-basin" not in {pr.kind for pr in pm_d.provinces}
    wet_types = {d.dtype for d in dm_w.deposits}
    dry_types = {d.dtype for d in dm_d.deposits}
    assert wet_types == {"diagenetic", "evaporite", "impact-reworked",
                         "magmatic-segregation", "volcanic-hosted"}
    assert dry_types == {"impact-reworked", "magmatic-segregation",
                         "volcanic-hosted"}
    assert wet_types - dry_types == {"diagenetic", "evaporite"}
    assert len(dm_w.deposits) == 25 and len(dm_d.deposits) == 16
    assert od.deposit_invariants(p_w, h_w, pm_w, dm_w) == []
    assert od.deposit_invariants(p_d, h_d, pm_d, dm_d) == []
    assert _chain_violations(p_w, h_w, pm_w, dm_w) == []
    assert _chain_violations(p_d, h_d, pm_d, dm_d) == []


def test_same_conditions_produce_identical_results(scan) -> None:
    """63.3 clause 4 ('identical conditions create inexplicably different
    results' excluded) -- determinism: a FRESH process-sim rebuilds Mars'
    whole stack identical to the scan's (history, province grid, typed
    deposit tuple, to the last float); the wet twin rebuilds identical;
    the surgical fixture rebuilds identical. Same premises -> the same
    world, byte for byte (TZ 38)."""
    _sim, entries = scan
    mars = entries["sol-mars"]
    with _real_universe_env():
        sim2 = SimState.create(seed=SEED)
        sim2.get_surface("sol-mars")
        h2, pm2, tmap2 = sim2._geo_stacks["sol-mars"]
    assert h2 == mars[1]
    assert pm2.grid.tolist() == mars[2].grid.tolist()
    assert tmap2.deposits == mars[3].deposits
    # the twin: two independent builds of the same premise are identical
    wet_again = _wet_dry_twins()[0]
    wet = _wet_dry_twins()[0]
    assert wet_again[1] == wet[1]
    assert wet_again[3].grid.tolist() == wet[3].grid.tolist()
    assert wet_again[4].deposits == wet[4].deposits
    # the surgical fixture replays identically too
    _p, h, pm, dm = _sms_fixture()
    _p2, h2b, pm2b, dm2b = _sms_fixture()
    assert h == h2b and dm.deposits == dm2b.deposits
    assert pm.grid.tolist() == pm2b.grid.tolist()


def test_no_deposits_exist_for_the_probes_convenience(worlds) -> None:
    """63.3 clause 5 ('deposits exist only to serve the probe's production
    needs' excluded): the insufficient Class-anchor world -- a body the
    reproduction program genuinely cannot pay for. Its truth-side books
    say it honestly: the qualifying deposit classes are ABSENT (no water
    class for propellant, no vein/metamorphic/placer suite, no primordial
    crust), every surface-reachable deposit sits inside the LEAN band
    (the richest reachable share 0.028 -- the volcanic-hosted disseminations
    of its FeO-2.0 crust at the metal channel's lean end), and the richer
    bodies (the impact sheets at 0.45) sit in the deep class below every
    shipped drill's reach. The world invents nothing: what the GEO-7
    through experiment recorded (43 t of regolith hauled, no children)
    is exactly what these books predict."""
    w = worlds["insufficient"]
    types = {d.dtype for d in w.typed.deposits}
    assert types == {"impact-reworked", "magmatic-segregation",
                     "regolith-concentrate", "volcanic-hosted"}
    assert not types & set(WATER_GATED)
    assert "primordial-crust" not in types
    near = [d for d in w.typed.deposits if d.access_class != "deep"]
    assert len(near) == 9
    assert max(d.ore_share for d in near) == pytest.approx(
        0.027986, abs=1e-6)
    assert {d.dtype for d in near} == {"regolith-concentrate",
                                       "volcanic-hosted"}
    deep = [d for d in w.typed.deposits if d.access_class == "deep"]
    assert max(d.ore_share for d in deep) == pytest.approx(0.4481, abs=1e-4)
    assert all(d.drill_class == "deep-drill" for d in deep)
    # the lean chemistry channel of the FeO-2.0 crust (the honesty itself)
    assert geochem.metal_scale(w.planet.chemistry) == pytest.approx(0.2)
    assert geochem.oxide(w.planet.chemistry, "FeO") == 2.0
