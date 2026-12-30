"""GEO-7 pins: the long integration check (TZ-PLANETARY-GEOLOGY stage 7,
night 65; vnp_sim/universe/geo_scenarios.py + the explicit-universe seam).

The stage's completion criterion (TZ section 28): a REPRODUCIBLE
end-to-end experiment exists -- arrival -> survey -> mining -> refining ->
industrial use -- on SEVEN scenario worlds whose actual conditions
differ, and the probes' decisions differ with them (TZ 45: the chain
geology -> observation -> hypothesis -> action -> drill -> map ->
deposit -> mining -> depot -> refining -> material -> component ->
reproduction, plus the LOX/LH2 parcel provenance apart).

The pinned protocol: EVERY scenario runs at the SAME episode seed 65
(no cherry-picking -- a premise the generator refutes is a bug, never
a deposit to plant); the autonomous phase is a REAL my_bot probe
deciding alone (the harness never proposes there), the operator phase
drives the sim's own validated plant verbs with every verdict counted
(a scripted proposal is still a proposal -- firewall I-1).

These pins hold:
* the premises: each scenario's causal stack builds with EMPTY
  deposit invariants, and its derived character matches the premise
  class (the iron-rich volcanic plains, the Ceres-class icy hull, the
  measured-dry basalt with the water-gated classes forbidden, the
  plate-active orogenic world, the deep-dominant barren body, the
  multi-province shield, the lean regolith world) -- the GEO-3 depth
  regression (the 1.0 m thickness floor pushing a slab's center past
  its layer's bottom) is pinned by the very world that caught it;
* the through records: landings/mined/kinds per scenario, to the exact
  float -- the well depth drives the cycle count (0.28 g -> 68 cycles,
  1.57 g -> 8), the ground drives the haul;
* the DIFFERENTIATION: decisions differ by the world's conditions
  (landing counts, mined mixes, the barren-deep world yields NOTHING --
  its ore sits below the scoop's reach, the registered deep-drill
  extension);
* determinism: same (scenario, seed, profile) -> the identical record;
  the gate flips restore on exit;
* the profile gates (the night-64 owner gates): under 'full' the same
  dry-basalt world produces Al-6061-T6 from its anorthositic crust
  (the composition books route the aluminum) -- the shipped default
  records prod_chain_off instead, both honest;
* the typed layer engages on the REAL legacy/typed overlap (the icy
  surgical scene: the mining event carries the deposit's class and the
  parcel books ice water -- the B-1 provenance);
* the LOX/LH2 verdicts per crust: the three measured-dry worlds refuse
  (synth_plan is None), the four wet worlds run; the iron-rich record
  shows the ORGANIC closure (FUEL_SYNTHESIZED + the booked O2 vent);
* the single-body verdict: children=0 everywhere in-window -- the
  single-probe bootstrap is a centuries program (the evo evidence), the
  honest cost the journal registers; the birth link stays the recorded
  reproduction-attempt protocol + the evo domain.
"""

from __future__ import annotations

import pytest

from vnp_sim.universe import geo_scenarios as gs
from vnp_sim.universe.catalog import Planet, Star
from vnp_sim.universe.sim import SimState

SEED = gs.SCENARIO_SEED

# The water-gated deposit classes (the GEO-3 body gates): a world whose
# water history is 'none' can never carry these -- the causality the
# type registry enforces and these premises pin from the derived side.
WATER_GATED = (
    "placer", "sedimentary", "diagenetic", "evaporite",
    "cryogenic", "hydrated", "brine-derived",
    "hydrothermal-vein", "seafloor-massive-sulfide",
)


# ---------------- the fixtures (module-scoped: the builds are the cost) ----


@pytest.fixture(scope="module")
def worlds():
    return {name: gs.build_world(name, SEED) for name in gs.SCENARIOS}


@pytest.fixture(scope="module")
def chars(worlds):
    return {name: gs.world_character(w) for name, w in worlds.items()}


@pytest.fixture(scope="module")
def records(worlds):
    return {name: gs.run_experiment(name, SEED) for name in gs.SCENARIOS}


# ---------------- section 1: the premises ---------------------------------


def test_the_tz_scenario_list_builds_with_empty_invariants(worlds) -> None:
    """Seven scenarios, the TZ's own order, every causal stack healthy --
    a premise the generator refutes is a bug (the geo7-deep body caught
    exactly one: the depth-slab regression pinned in its own test)."""
    assert gs.SCENARIOS == (
        "iron-rich", "icy-water", "dry-basalt", "hydrothermal",
        "barren-deep", "multi-province", "insufficient",
    )
    for name, w in worlds.items():
        assert w.invariants == (), (name, w.invariants)
        assert w.history.planet_id == w.planet.id
        assert w.provinces.planet_id == w.planet.id


def test_the_iron_rich_volcanic_premise(chars) -> None:
    """Scenario 1: FeO 20.5 / TiO2 1.8 crust -> the metal channel grades
    the volcanic deposits; transient-ancient water opens the evaporitic
    classes; the crust carries 0.6% H2O (the permafrost band's low
    edge) for the ISRU chain."""
    c = chars["iron-rich"]
    assert c["water_history"] == "transient-ancient"
    assert c["deposit_types"]["volcanic-hosted"] == 8
    assert "evaporite" in c["deposit_types"]
    assert c["crust_water_wt"] == 0.006
    assert c["usable_cells"] == 13164


def test_the_icy_water_premise(chars) -> None:
    """Scenario 2: the Ceres class -- ice-dominated, cryovolcanic, the
    cryogenic caps + hydrated blankets + brine salts all derive, and
    the recoverable mass sits NEAR THE SURFACE (the caps are shallow)."""
    c = chars["icy-water"]
    assert c["water_history"] == "ice-dominated"
    assert "cryogenic" in c["deposit_types"]
    assert "hydrated" in c["deposit_types"]
    assert "brine-derived" in c["deposit_types"]
    assert "cryovolcanism" in c["processes"]
    assert "volatile-deposition" in c["processes"]
    assert c["crust_water_wt"] == 0.27
    assert c["surface_recoverable_kg"] > c["deep_recoverable_kg"]


def test_the_dry_basalt_premise(chars) -> None:
    """Scenario 3: measured-DRY crust (hydrogen cannot be mined) and the
    water-gated classes FORBIDDEN by causality, never by fiat."""
    c = chars["dry-basalt"]
    assert c["water_history"] == "none"
    assert c["crust_water_wt"] == 0.0
    assert "regolith-concentrate" in c["deposit_types"]
    for t in WATER_GATED:
        assert t not in c["deposit_types"], t


def test_the_hydrothermal_premise(chars) -> None:
    """Scenario 4: plate-active + persistent water -> ridge circulation;
    the orogenic belts carry the veins; the thick atmosphere erases the
    impact record (erased, never saturated)."""
    c = chars["hydrothermal"]
    assert c["water_history"] == "persistent"
    assert "hydrothermal" in c["processes"]
    assert "hydrothermal-vein" in c["deposit_types"]
    assert "placer" in c["deposit_types"]
    assert "orogenic-belt" in c["province_kinds"]
    assert c["impact_history"] == "erased"


def test_the_barren_deep_premise(chars) -> None:
    """Scenario 5: the Mercury-lean crust over a big differentiated body
    -- the recoverable mass sits DEEP (the magmatic segregations below
    the scoop's reach), the surface-near mass is scraps."""
    c = chars["barren-deep"]
    assert c["water_history"] == "none"
    assert "magmatic-segregation" in c["deposit_types"]
    assert c["deep_recoverable_kg"] > 9.0 * c["surface_recoverable_kg"]
    assert c["usable_cells"] == 4715


def test_the_multi_province_premise(chars) -> None:
    """Scenario 6: several geological provinces at once -- the partition
    splits the surface along distinct blocks with distinct classes."""
    c = chars["multi-province"]
    assert len(c["province_kinds"]) >= 4
    assert len(c["deposit_types"]) >= 5
    assert "evaporite" in c["deposit_types"]
    assert "diagenetic" in c["deposit_types"]


def test_the_insufficient_premise(chars) -> None:
    """Scenario 7: the lean regolith world -- dry, the smallest usable
    surface of the set, and the mining story the record pins below."""
    c = chars["insufficient"]
    assert c["water_history"] == "none"
    assert "regolith-concentrate" in c["deposit_types"]
    assert c["crust_water_wt"] == 0.0
    assert c["usable_cells"] == 3214  # the leanest surface of the seven


def test_scenario_characters_differ_pairwise(chars) -> None:
    """The seven worlds are SEVEN worlds: the derived deposit-type sets
    and water histories differ across conditions (the stage's premise)."""
    type_sets = {
        frozenset(c["deposit_types"]) for c in chars.values()
    }
    waters = {c["water_history"] for c in chars.values()}
    assert len(type_sets) >= 5
    assert waters == {"transient-ancient", "ice-dominated", "none", "persistent"}


# ---------------- section 2: the through records ---------------------------


def test_the_through_experiment_records_the_chain(records) -> None:
    """The per-scenario pins (the protocol seed 65, autonomous + operator
    phases): the well depth drives the cycle count (0.28 g -> 68 cycles
    against 1.57 g -> 8), the ground drives the haul, the barren-deep
    surface yields NOTHING (the deep bodies never express), and the
    rover rolled on every world but that one's empty ground."""
    exp = {
        #            landings  ops   mined_kg      kinds
        "iron-rich": (4, 80, 31931.664, {"regolith", "silicates"}),
        "icy-water": (68, 301, 154079.152,
                      {"metal_ore", "regolith", "silicates"}),
        "dry-basalt": (8, 2, 412.797, {"regolith"}),
        "hydrothermal": (3, 2, 1016.233, {"regolith"}),
        "barren-deep": (4, 0, 0.0, set()),
        "multi-province": (4, 2, 2254.227, {"silicates"}),
        "insufficient": (30, 153, 43180.094, {"metal_ore", "regolith"}),
    }
    for name, (land, ops, kg, kinds) in exp.items():
        r = records[name]
        assert r.seed == SEED and r.profile == "default"
        assert r.rover_deployed is True
        assert r.died is False and r.death_causes == {}
        assert r.landings == land, (name, r.landings)
        assert r.mined_ops == ops, (name, r.mined_ops)
        assert r.mined_kg == pytest.approx(kg, abs=0.01), (name, r.mined_kg)
        assert set(r.mined_kinds) == kinds, (name, r.mined_kinds)
        # the shipped default keeps the plant chain closed: the chain
        # verbs' refusals ARE the recorded verdict (the owner gate)
        assert "prod_chain_off" in r.refusals
        assert r.materials == {} and r.parts == {}
        assert r.children == 0  # the honest single-probe/short-window verdict


def test_the_iron_record_closes_the_rover_isru_loop(records) -> None:
    """The iron-rich record's ORGANIC LOX/LH2 closure: the rover's plant
    ran on the mined parcel water (FUEL_SYNTHESIZED), the O2 byproduct
    VENTED as a booked fact (0.633 kg), and the ship's own refine
    converted the hauled ore into propellant (~the whole haul)."""
    r = records["iron-rich"]
    assert r.rover_fuel_ops == 1
    assert r.o2_vented_kg == pytest.approx(0.633, abs=1e-3)
    assert r.propellant_kg == pytest.approx(31838.004, abs=0.01)
    assert r.propellant_kg > 0.99 * r.mined_kg


def test_decisions_differ_by_conditions(records) -> None:
    """The stage's differentiator: the probe's observable behavior is a
    function of the world's actual conditions -- the landing counts,
    the mined mixes and the haul magnitudes all differ, and the
    barren-deep surface (the deep ores below reach) yields exactly
    nothing while the icy hull feeds 154 t through the same program."""
    landings = {r.landings for r in records.values()}
    kinds = {frozenset(r.mined_kinds) for r in records.values()}
    assert len(landings) >= 5, landings
    assert len(kinds) >= 5, kinds
    kg = {name: r.mined_kg for name, r in records.items()}
    assert kg["icy-water"] > kg["insufficient"] > kg["iron-rich"] \
        > kg["multi-province"] > kg["hydrothermal"] > kg["dry-basalt"] \
        > kg["barren-deep"] == 0.0
    # the well depth drives the cycles: the lightest world lands most
    assert records["icy-water"].landings > records["dry-basalt"].landings


# ---------------- section 3: determinism + the gates -----------------------


def test_the_record_is_bit_for_bit_reproducible(records) -> None:
    """The reproducibility criterion (TZ 44): same (scenario, seed,
    profile) -> the identical record, dataclass-equal to the last
    float (dry-basalt is the cheapest full rerun)."""
    again = gs.run_experiment("dry-basalt", SEED)
    assert again == records["dry-basalt"]


def test_the_full_profile_opens_the_plant_chain(records) -> None:
    """The night-64 owner gates as the through instrument: under 'full'
    (typed + chain flipped INSIDE the harness, restored on exit) the
    SAME dry-basalt world routes its anorthositic aluminum into
    Al-6061-T6 -- the composition books work on real scenario geology;
    the shipped default records prod_chain_off instead (both honest)."""
    from vnp_sim.engineering import production as prod_mod
    from vnp_sim.engineering import refinery as ref_mod

    before_typed, before_chain = ref_mod.TYPED_MINING, prod_mod.PROD_CHAIN
    rec = gs.run_experiment("dry-basalt", SEED, profile="full")
    # the flips restore (the harness never leaks its experiment state)
    assert ref_mod.TYPED_MINING == before_typed
    assert prod_mod.PROD_CHAIN == before_chain
    assert rec.materials == {"Al-6061-T6": pytest.approx(88.9, abs=0.1)}
    assert rec.mined_kg == records["dry-basalt"].mined_kg  # the world is the same
    assert "prod_chain_off" not in rec.refusals
    # the chain verbs now SUCCEED where the default refused
    assert rec.verb_failures["refine_ore"] < rec.verb_calls["refine_ore"]
    assert rec.verb_failures["smelt:Al-6061-T6"] < rec.verb_calls["smelt:Al-6061-T6"]


def test_the_typed_layer_engages_on_the_real_overlap(worlds, monkeypatch) -> None:
    """The GEO-6 typed layer meets the legacy mass grid where the two
    truths intersect (the honest smallness is pinned: the layers are
    independent draws). On an icy OVERLAP cell the mining event carries
    the deposit's class and the parcel books ICE WATER -- the B-1
    provenance, driven through the real world's own op machinery (the
    night-64 gate flipped the battery's established way: monkeypatched
    MODULE state, never the process environment)."""
    from vnp_sim.engineering import refinery as ref_mod
    from vnp_sim.units.actions import Mine

    monkeypatch.setattr(ref_mod, "TYPED_MINING", True)
    w = worlds["icy-water"]
    surface = w.surface
    # the sim's own construction steps (get_surface): the crust water
    # the plant books against, and the typed attach under the gate
    from vnp_sim.world import geochem

    surface.set_crust_water_wt(geochem.water_wt(w.planet.chemistry))
    surface.set_typed_deposits(w.typed)
    # a REAL overlap cell: legacy-minable AND inside a non-deep typed
    # footprint, chosen deterministically (sorted first) -- by the
    # deposit's own target semantics: the first ROUTED target (a metal
    # the VON economy consumes) and the first H2O carrier
    fp = surface._typed_cells
    idx = surface._typed_index
    overlap = sorted(
        (x, y)
        for (x, y), did in fp.items()
        if idx[did].access_class != "deep"
        and surface.deposit_ids[x % surface.width, y] >= 0
        and float(surface.deposit_abundance[x % surface.width, y]) >= 50.0
    )
    assert overlap, "the icy world must carry typed/legacy overlap cells"
    routed = next(
        (c for c in overlap
         if idx[fp[c]].target_kind == "element"
         and idx[fp[c]].target in ("Fe", "Ti", "Al", "Cu", "Si", "Cr", "Ni")),
        None,
    )
    watery = next(
        (c for c in overlap if idx[fp[c]].target_kind.startswith("h2o")),
        None,
    )
    assert routed is not None and watery is not None

    def _mine_at(cx: int, cy: int) -> dict:
        unit = surface.spawn_unit(f"s-{cx}-{cy}")
        unit.x, unit.y = cx, cy
        unit.queue = [Mine(x=cx, y=cy)]
        unit.current = None
        out: list[dict] = []
        for _ in range(400):
            out.extend(surface.advance(surface.tick + 1))
            if any(e.get("event") == "MINING_COMPLETED" for e in out):
                break
        mined = next(e for e in out if e.get("event") == "MINING_COMPLETED")
        return mined, unit

    # 1) the ROUTED deposit: the parcel books its realized MATERIAL
    dep = idx[fp[routed]]
    mined, unit = _mine_at(*routed)
    assert mined["deposit_dtype"] == dep.dtype
    assert mined["booked_content_kg"], "the realized content rides"
    kind = mined["kind"]
    assert unit.cargo_typed_kg.get(kind, 0.0) >= sum(
        mined["booked_content_kg"].values()
    ) - 1e-6
    # 2) the WATER carrier: the composition table is honestly EMPTY
    # (water rides the B-1 parcel mechanism, never the route table) and
    # the parcel books the ICE WATER the cryogenic cap carries
    dep_w = idx[fp[watery]]
    mined_w, unit_w = _mine_at(*watery)
    assert mined_w["deposit_dtype"] == dep_w.dtype
    assert mined_w["booked_content_kg"] == {}
    kind_w = mined_w["kind"]
    assert unit_w.cargo_typed_kg.get(kind_w, 0.0) > 0.0
    assert unit_w.cargo_water_kg.get(kind_w, 0.0) > 0.0
    # cleanup: the typed attach is this scene's own (the shared world
    # fixture must not leak the gate into other pins)
    surface.set_typed_deposits(None)


def test_the_lox_lh2_parcel_verdicts_by_crust(worlds) -> None:
    """The §45 separate check: the SAME rover plant (LH2) reads each
    scenario's OWN crust water -- the three measured-dry worlds refuse
    (no water to electrolyze), the four wet worlds run, and the staged
    chain's ore-per-product rises with the water share (more water per
    rock = less rock per product)."""
    from vnp_sim.engineering.drone import DRONE_TANK_KIND
    from vnp_sim.engineering.production import synth_plan
    from vnp_sim.engineering.prop_stages import staged_plan
    from vnp_sim.world import geochem

    dry = ("dry-basalt", "barren-deep", "insufficient")
    wet = ("iron-rich", "icy-water", "hydrothermal", "multi-province")
    for name in dry:
        water = geochem.water_wt(worlds[name].planet.chemistry)
        assert water == 0.0
        assert synth_plan(DRONE_TANK_KIND, water) is None, name
    rates = {}
    for name in wet:
        water = geochem.water_wt(worlds[name].planet.chemistry)
        assert water > 0.0
        assert synth_plan(DRONE_TANK_KIND, water) is not None, name
        rates[name] = staged_plan(water).product_per_ore
    # the icy hull (27% water) yields far more product per ore than the
    # iron world's 0.6% permafrost band
    assert rates["icy-water"] > 10.0 * rates["iron-rich"]


# ---------------- section 4: the regressions + the seam --------------------


def test_the_deep_slab_stays_inside_its_layer(worlds) -> None:
    """The GEO-3 regression this stage caught: a depth drawn in a
    layer's last half-metre with the 1.0 m thickness FLOOR pushed the
    slab's CENTER past the layer's bottom (geo7-deep#d013, volcanic-
    hosted at 499.65 m of a 500 m cover). The ride-up fix holds on all
    seven bodies -- and the invariant machinery agrees."""
    from vnp_sim.world.ore_deposits import DEPOSIT_TYPES, _layer_of

    for name, w in worlds.items():
        assert w.invariants == ()
        for d in w.typed.deposits:
            layer = _layer_of(
                w.typed.column, DEPOSIT_TYPES[d.dtype].layer_name
            )
            assert layer.top_m - 1e-6 <= d.depth_center_m, (name, d.did)
            assert d.depth_center_m <= (
                layer.top_m + layer.thickness_m + 1e-6
            ), (name, d.did)



def test_the_explicit_universe_seam_defaults_to_generation() -> None:
    """The night-65 construction seam: `universe=None` keeps the
    generated flow exactly (the same planet ids as the plain create);
    an explicit pair REPLACES the universe outright (one body, the
    scenario's own) -- the through experiments ride this seam."""
    plain = SimState.create(seed=42)
    default = SimState.create(seed=42, universe=None)
    assert set(plain.planets_by_star) == set(default.planets_by_star)
    assert {
        p.id for ps in plain.planets_by_star.values() for p in ps
    } == {
        p.id for ps in default.planets_by_star.values() for p in ps
    }
    # the scenario shape: the real Sol star + ONE pinned body
    w = gs.build_world("insufficient", SEED)
    stars, by_star = gs.scenario_universe(w)
    assert isinstance(stars["sol"], Star)
    assert [p.id for p in by_star["sol"]] == [w.planet.id]
    assert isinstance(w.planet, Planet)


def test_scenario_planets_carry_the_pinned_facts() -> None:
    """The premises are Class-anchored facts, stated in the module: the
    gravity agrees with the uniform-sphere formula to the digit (one
    source of truth), the chemistry is the XRF report format, and an
    unknown scenario name refuses loudly."""
    import math

    from vnp_sim.universe.orbits import G_MS2, surface_gravity_ms2

    for name in gs.SCENARIOS:
        p = gs.scenario_planet(name)
        assert p.landable and p.body_class == "rocky"
        assert p.gravity_ms2 == pytest.approx(surface_gravity_ms2(p), abs=5e-3)
        assert p.star_id == "sol" and p.period_years > 0.0
    p = gs.scenario_planet("iron-rich")
    chem = dict(p.chemistry)
    assert chem["FeO"] == 20.5 and chem["TiO2"] == 1.8
    assert "H2O" in chem
    # the r.m.s.-free sanity: the g formula is (4/3) pi G rho R
    r_m = p.radius_km * 1000.0
    assert p.gravity_ms2 == pytest.approx(
        G_MS2 * (4.0 / 3.0) * math.pi * p.density_kg_m3 * r_m, abs=5e-3
    )
    with pytest.raises(KeyError):
        gs.scenario_planet("terra-forma")


def test_the_protocol_seed_is_pinned_and_documented() -> None:
    """The protocol: ONE seed for all seven scenarios -- no per-scenario
    cherry-picking (the scan evidence lives in the night-65 journal)."""
    assert SEED == 65
    # the horizons: short on purpose (the decision sequence is the
    # experiment's unit; the decades after add nothing on a single body)
    assert set(gs.AUTONOMOUS_YEARS.values()) == {10.0}
    assert gs.OPERATOR_YEARS == 10.0
