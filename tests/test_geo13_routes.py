"""GEO-13 slice 4 (TZ-PLANETARY-GEOLOGY PART XX 63.6): the
PRODUCTION-COMPLETENESS qualification battery -- the eight raw-material
routes, each traced END TO END from the deposit to the final product with
the actual mass and chemistry closing through every container.

The section's own criterion (TZ 63.6, "checking production completeness"):
for EACH of the eight routes -- metallic ore, silicate rock, a hydrated
(water-bearing) mineral, ice feedstock, a multicomponent deposit, a poor
deposit with high extraction cost, a deep deposit, and a
tailings-bearing route -- follow the FACTUAL mass and chemical composition
from the deposit to the final product. Every pin below drives the real
runtime (the GEO-7 scenario worlds through the sim's own construction
seam; the targeted hand-built typed bodies where a route needs a specific
carrier mix -- the test_ore_deposits surgical-fixture precedent), and the
1e-9 mass identities close at every hop: mine cart -> depot book -> drawn
batch -> concentrate book -> smelt output.

The routes and their product sides (honest, per the shipped chain):

1.  METALLIC ORE -- the icy-water scenario world's regolith-concentrate
    iron body (native_iron + troilite + ilmenite on a real, minable
    legacy cell): mine -> depot provenance -> beneficiate (magnetic) ->
    concentrate -> the EXISTING smelt -> Steel-304. The booked Steel is
    re-derived from the body's own carrier stoichiometry x the route
    share; the campaign identity (concentrate + heap + vapor == parcel +
    process water) closes to 1e-9.
2.  SILICATE ROCK -- the quartz-dominated parcel: quartz has NO physical
    beneficiation method (the applicability table's own honest gap -- the
    circuit refuses carrier_not_amenable) so the route runs straight to
    the shipped product side: the Si-monocrystal smelt at the parcel's
    own booked carrying. The borate-flux GLASS line (TZ 62.9): a
    borate-bearing evaporite parcel books its B2O3-flux row, and the
    glass smelt turns it into Glass-borosilicate at the exact 12.6 wt%
    stoichiometry.
3.  HYDRATED MINERAL -- the icy-water scenario world's hydrated blanket
    (antigorite/smectite carriers): the parcel's water books STRUCTURAL
    (the water-class rows are the binary books' data view, 1e-9), the
    structural share NEVER moves as free water (the depot's free fund is
    exactly zero and draw_depot_water refuses 0.0 kg), and the
    dehydration premium prices the energy book at the Class-B anchor
    2.2 MJ/kg H2O.
4.  ICE FEEDSTOCK -- the cryogenic cap's water_ice parcel: the ice
    class rows book free water at the T-gate, the parcel's OWN water
    share (not the body-wide crust mean) rides the hold books, and the
    staged LOX/LH2 fuel line converts the hold into LH2 + LOX with the
    O2 side placed in the LOX slots -- the full closure book of
    prop_stages closes to 1e-9.
5.  MULTICOMPONENT DEPOSIT -- the polymetallic body (magnetite +
    ilmenite + quartz): the parcel books THREE product streams at THREE
    different route shares (no universal coefficient -- the ratio of the
    booked products equals the carriers' own stoichiometry x their own
    table rows), the magnetic concentrate carries Steel + Ti, the Steel
    smelt delivers the Steel product, and the OTHER carriers' rows ride
    the smelt heap where the re-mill delivers the Ti product at the
    strictly-lower second-pass share.
6.  POOR DEPOSIT, HIGH EXTRACTION COST -- the lean, heavily-stripped
    body: the reserve LEDGER refuses it (the economy gates recorded,
    economically_extractable_kg == 0.0) while the same gates pass the
    rich twin; the runtime prices the high-cost path honestly (the
    panel's strip ratio multiplies the op's energy book by 1 + SR) and
    the smelt of the lean parcel delivers its OWN tiny booked carrying
    -- never the crust fallback an unbooked pile would price (the
    no-silent-upgrade differential).
7.  DEEP DEPOSIT -- the iron-rich scenario world's metal riches sit
    below the scoop's reach: no borehole -> the pinned refusal; a
    shallow hole -> the numbered refusal; a target past the DEEP_RIG's
    50 m equipment bound -> the TZ 60.5 refusal; the real DrillCore
    verb builds the cased borehole, the Mine verb hoists 600 kg batches
    through it (the import book keeps the surface identity EXACT), and
    the deep parcel refines and smelts into Steel-304 at its booked
    carrying.
8.  TAILINGS-BEARING ROUTE -- the beneficiate campaign's heap (the
    primary processing's tailings book) re-mills through
    reprocess_tailings: the second-pass share sits STRICTLY below the
    first-pass route share, the second heap is leaner and never zero,
    and heap_before == produced + fused + heap_after closes to the
    books' own 1e-9 across both passes.

Registered honest remainders (stated, never papered over): the pure
silicate beneficiation gap (no physical method carries a quartz row --
the route's product side is the direct smelt); the structural-water
product side is the ISRU feedstock seam (there is no dedicated "water
product" store -- the premium and the class books are the shipped
machinery); the DEEP_RIG's 50 m bound is the shipped access ceiling
(deeper bodies refuse honestly). The gates (VON_TYPED_MINING /
PROD_CHAIN) are monkeypatched IN-TEST only; the defaults never change.

Runtime discipline: every route test builds its OWN world (the scenario
sims are ~0.9 s each; the fresh plain sims ~0.5 s) -- a test that
depletes its own ground owns its own world, so the routes are
order-independent by construction.
"""

from __future__ import annotations

import dataclasses

import pytest

from vnp_sim.engineering import beneficiation as bf
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import prop_stages as ps
from vnp_sim.engineering import refinery as rf
from vnp_sim.engineering import tailings as tl
from vnp_sim.universe.catalog import Star
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.geo_scenarios import scenario_planet
from vnp_sim.universe.sim import SimState
from vnp_sim.world import mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.state import WorldState

#: The GEO-7 protocol seed (the scenario worlds' own; no cherry-picking).
SCENARIO_SEED = 65

#: The battery's own seed for the fresh plain-sim worlds.
SEED = 20270104

#: The scenario universe seam (geo_scenarios.scenario_universe's shape):
#: the real Sol anchor + ONE pinned body, so the decision space is the
#: world (the geo13-knowledge battery's own precedent).
_SOLE_STAR = Star("sol", "Sol", "G", 1.00, 1.00, 0.0, None, None)

_TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
_ION = "electric-ion"
_CHEM = "chemical"


# ---------------------------------------------------------------------------
# The shared helpers (the benefic/reagents battery precedents)
# ---------------------------------------------------------------------------


def _gates(monkeypatch) -> None:
    """The house gate pattern: books + chain open, IN-TEST only."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)


def _scenario_sim(name: str):
    """One scenario world through the sim's OWN construction seam.

    Identical to geo_scenarios.run_experiment's construction (the
    explicit-universe pair; get_surface welds the causal stack, the typed
    map, the crust water and the subsurface survey context exactly as the
    runtime does -- no test-side attach, the sim's own weld is the pin).
    """
    planet = scenario_planet(name)
    sim = SimState(
        seed=SCENARIO_SEED,
        universe=({_SOLE_STAR.id: _SOLE_STAR}, {_SOLE_STAR.id: (planet,)}),
    )
    surface = sim.get_surface(planet.id)
    return sim, surface, planet


def _fresh_sim(seed: int = SEED):
    """A plain seeded sim world with a LANDED ship (the benefic pattern)."""
    sim = SimState.create(seed=seed)
    pid = sim.planets_by_star["sol"][0].id
    ship = sim.spawn_ship("B-1", "sol", pid, is_bot=False)
    ship.state = "LANDED"
    return sim, ship, sim.get_surface(ship.planet_id)


def _deposit(did: str, center: tuple[int, int], **kw) -> od.DepositModel:
    """A hand-built typed body (the test_survey_verbs precedent)."""
    base = dict(
        did=did, dtype="volcanic-hosted", province_pid=0,
        province_kind="volcanic-plains", origin_process="volcanism",
        host_rock="basalt", carriers=(("magnetite", 0.7), ("anorthite", 0.3)),
        ore_share=0.40, target_kind="element", target="Fe",
        grade_wt=0.29, grade_oxide_wt=0.40, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=center, area_cells=1, area_km2=1.0, shape="compact",
        depth_top_m=0.5, thickness_m=20.0, depth_center_m=10.5,
        heterogeneity=0.3, structure="massive", density_kg_m3=3300.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.6,
        wall_stability="good", permeability="low",
        rock_mass_kg=2.64e7, ore_mass_kg=1.06e7, contained_mass_kg=7.6e6,
        recoverable_mass_kg=6.1e6, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="surface", dip="flat",
        surface_state="exposed", drill_class="scoop", overburden_kg=0.0,
        hazard="nominal", note="test body",
    )
    base.update(kw)
    return od.DepositModel(**base)


def _column() -> tuple[od.SubsurfaceLayer, ...]:
    return (od.SubsurfaceLayer(name="cover", top_m=0.0, thickness_m=500.0),)


def _attach(world: WorldState, *deposits: od.DepositModel) -> None:
    world.set_typed_deposits(od.TypedDepositMap(
        planet_id="test", deposits=tuple(deposits), column=_column(),
    ))


def _cells_of(
    world: WorldState, kind: str, min_ab: float, n: int
) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for dep_id, field in enumerate(world.deposit_fields):
        if field.kind != kind:
            continue
        for x in range(world.width):
            for y in range(world.height):
                if (
                    int(world.deposit_ids[x, y]) == int(dep_id)
                    and float(world.deposit_abundance[x, y]) >= min_ab
                ):
                    out.append((x, y))
                    if len(out) == n:
                        return out
                    break
    raise AssertionError(f"no {kind!r} cells with abundance >= {min_ab}")


def _untyped_cells_of(
    world: WorldState, kind: str, min_ab: float, n: int
) -> list[tuple[int, int]]:
    """N distinct UNTYPED cells of the requested legacy kind (the
    process-water fund -- cells outside every typed body's footprint)."""
    out: list[tuple[int, int]] = []
    for dep_id, field in enumerate(world.deposit_fields):
        if field.kind != kind:
            continue
        for x in range(world.width):
            for y in range(world.height):
                if (
                    int(world.deposit_ids[x, y]) == int(dep_id)
                    and float(world.deposit_abundance[x, y]) >= min_ab
                    and (x, y) not in world._typed_cells
                ):
                    out.append((x, y))
                    if len(out) == n:
                        return out
                    break
    raise AssertionError(f"no untyped {kind!r} cells >= {min_ab}")


def _mine_once(world: WorldState, unit, x: int, y: int) -> float:
    """One mining op through the world's own lifecycle twins."""
    events: list[dict] = []
    assert world._mine_op_start(unit, x, y, events) is True
    got = world._mine_op_complete(unit, x, y, events)
    assert got > 0.0
    return got


def _rows_from_draw(surface, dep_draw):
    """The carrier rows of the beneficiate draw, re-derived the way the
    verb does (the independent re-derivation of the campaign's plan)."""
    merged: dict[str, list] = {}
    for kind in sorted(dep_draw):
        for did in sorted(dep_draw[kind]):
            dep = surface._typed_index[did]
            for pid, ore_kg, cont in od.parcel_carrier_rows(
                dep, float(dep_draw[kind][did])
            ):
                row = merged.setdefault(pid, [0.0, {}])
                row[0] += ore_kg
                for m, v in cont.items():
                    row[1][m] = row[1].get(m, 0.0) + v
    return tuple(
        bf.CarrierSlice(pid, r[0], dict(r[1]))
        for pid, r in sorted(merged.items())
        if r[0] > 0.0
    )


def _element_frac(phase: str, element: str) -> float:
    """The carrier's own stoichiometric element share (the world catalog)."""
    return float(dict(mineralogy.mineral_element_fractions(phase))[element])


# ---------------------------------------------------------------------------
# Route 1: METALLIC ORE (the icy-water world's regolith-concentrate iron)
# ---------------------------------------------------------------------------


def test_route1_metallic_ore_to_the_steel_product(monkeypatch) -> None:
    """The metallic route E2E on real scenario geology: the
    regolith-concentrate iron body's parcel (native_iron + troilite +
    ilmenite -- a REAL minable legacy cell of the icy-water world) rides
    mine cart -> depot provenance -> the magnetic campaign -> the
    concentrate book -> the smelt, with the 1e-9 identities at every hop
    and the smelt cap being the CONCENTRATE's own booked Steel (never
    the crust fallback)."""
    _gates(monkeypatch)
    sim, surface, planet = _scenario_sim("icy-water")
    ship = sim.spawn_ship("B-1", "sol", planet.id, is_bot=False)
    ship.state = "LANDED"
    unit = surface.spawn_unit("rover-r1")
    # the iron body's two minable cells + the silicates wet fund (the
    # benefic fixture precedent: a kind the campaign draw never touches,
    # so the slurry demand draws from moisture the parcel draw left)
    fe_xys = [
        (136 % surface.width, 92), (136 % surface.width, 93),
    ]
    fund_xys = _untyped_cells_of(surface, "silicates", 1000.0, 4)
    mined = 0.0
    for xy in fe_xys:
        unit.x, unit.y = xy
        mined += _mine_once(surface, unit, *xy)
    for xy in fund_xys:
        unit.x, unit.y = xy
        _mine_once(surface, unit, *xy)
    # HOP 1: cart -> depot (the provenance names the typed bodies; the
    # composition book rides the whole-cart move)
    cart_steel = float(
        unit.cargo_contained_kg.get("regolith", {}).get("Steel-304", 0.0)
    )
    cart_water = float(unit.cargo_water_kg.get("regolith", 0.0))
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    dep_tbl = surface.stored_parcel_dep_kg["regolith"]
    assert sum(dep_tbl.values()) == pytest.approx(mined, abs=1e-9)
    assert set(dep_tbl) == {"geo7-icy#d025"}  # the iron body's own cells
    assert surface.stored_contained_kg["regolith"]["Steel-304"] == (
        pytest.approx(cart_steel, abs=1e-9)
    )
    assert float(surface.stored_water_kg["regolith"]) == pytest.approx(
        cart_water, abs=1e-9
    )
    water_avail = surface.free_depot_water_kg()
    assert water_avail > 0.0
    # HOP 2: the campaign -- the plan re-derived from the same truth
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    captured: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        captured.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    assert sim.beneficiate_ore(ship.id) is True
    payload = next(kw for n, kw in captured if n == "ORE_BENEFICIATED")
    assert payload["method"] == "magnetic"
    dep_draw = getattr(surface, "_last_draw_dep", None) or {}
    parcel_kg = sum(sum(t.values()) for t in dep_draw.values())
    rows = _rows_from_draw(surface, dep_draw)
    book_draw = getattr(surface, "_last_draw_book", None) or {}
    struct_draw = getattr(surface, "_last_draw_struct", None) or {}
    water_kg = sum(w for _, w in book_draw.values())
    struct_kg = sum(struct_draw.values())
    plan = bf.beneficiation_plan(
        parcel_kg, rows, "magnetic",
        parcel_water_free_kg=water_kg - struct_kg,
        parcel_water_struct_kg=struct_kg,
        temp_c=surface.temperature_c,
    )
    conc_kg = float(ship.chain_stocks["feedstock"])
    assert conc_kg == pytest.approx(plan.concentrate_kg, rel=1e-9)
    # the concentrate's own book is the plan's, exactly
    assert float(ship.feed_contained_kg["Steel-304"]) == pytest.approx(
        plan.concentrate_content["Steel-304"], rel=1e-9
    )
    # the chemistry of the concentrate: the iron carriers' own rows x the
    # magnetic shares (native_iron 0.95, ilmenite 0.70 -- the method
    # table, never a universal coefficient)
    ni = next(r for r in rows if r.phase == "native_iron")
    il = next(r for r in rows if r.phase == "ilmenite")
    assert plan.concentrate_content["Steel-304"] == pytest.approx(
        ni.content["Steel-304"]
        * bf.METHOD_RECOVERY["magnetic"]["native_iron"]
        * plan.liberation["native_iron"],
        rel=1e-9,
    )
    assert plan.concentrate_content["Ti-6Al-4V"] == pytest.approx(
        il.content["Ti-6Al-4V"]
        * bf.METHOD_RECOVERY["magnetic"]["ilmenite"]
        * plan.liberation["ilmenite"],
        rel=1e-9,
    )
    # HOP 3: the campaign's TZ 62.6 identity closes to 1e-9
    store = prod.tailings_store(ship)
    heap = tl.TailingsBook.from_dict(store[payload["tailings_heap_id"]])
    drawn_mass = sum(getattr(surface, "_last_draw", {}).values())
    assert conc_kg + heap.tailings_kg + plan.dried_vapor_kg == (
        pytest.approx(drawn_mass + plan.water_demand_kg, abs=1e-9)
    )
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-9)
    # the water fund paid exactly the slurry demand AND released the
    # drawn batch's OWN free moisture with the mass (the ISRU draw
    # convention: the mass, its water book and the provenance leave the
    # depot together -- the fund's full honest identity, closing here to
    # 1240.24 - 99.11 - 77.17 = 1063.97 exactly)
    assert surface.free_depot_water_kg() == pytest.approx(
        water_avail - plan.water_demand_kg - water_kg, abs=1e-9
    )
    # HOP 4: the smelt delivers the concentrate's FULL booked Steel
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    steel_book = float(ship.feed_contained_kg["Steel-304"])
    assert sim.smelt_materials(ship.id, "Steel-304", kg=conc_kg) is True
    produced = float(ship.chain_stocks["materials"]["Steel-304"])
    assert produced == pytest.approx(steel_book, rel=1e-6)
    assert produced > 0.0
    assert sim.chain_service_record.get("beneficiate") == 1


# ---------------------------------------------------------------------------
# Route 2: SILICATE ROCK (quartz -> Si; the borate flux -> glass)
# ---------------------------------------------------------------------------


def test_route2a_silicate_to_si_the_honest_beneficiation_stop(
    monkeypatch,
) -> None:
    """The silicate route: a quartz-dominated parcel through its shipped
    product side. The beneficiation circuit HONESTLY REFUSES it (no
    physical method carries a quartz row -- the applicability table's own
    registered gap, refused atomically), so the route runs mine -> depot
    -> hold -> refine -> the Si-monocrystal smelt, and the product IS the
    parcel's own booked Si content (quartz -> Si at the route share 0.90,
    re-derived from the carrier's stoichiometry)."""
    _gates(monkeypatch)
    sim, ship, surface = _fresh_sim(seed=20270105)
    surface.set_crust_water_wt(0.02)
    qz_xy = _cells_of(surface, "silicates", 200.0, 1)[0]
    quartz_dep = _deposit(
        "test#qz000", qz_xy, dtype="impact-reworked",
        origin_process="impact", host_rock="anorthosite",
        carriers=(("quartz", 0.9), ("anorthite", 0.1)),
        ore_share=0.70, target="Si",
    )
    _attach(surface, quartz_dep)
    unit = surface.spawn_unit("rover-r2a")
    unit.x, unit.y = qz_xy
    mined = _mine_once(surface, unit, *qz_xy)
    # the booked Si is the quartz carrier's own stoichiometry x the route
    si_frac = _element_frac("quartz", "Si")
    booked_si = float(
        unit.cargo_contained_kg["silicates"]["Si-monocrystal"]
    )
    assert booked_si == pytest.approx(
        mined * 0.70 * 0.9 * si_frac * od.RECOVERY_ROUTES["quartz"],
        rel=1e-9,
    )
    # the honest stop: the circuit refuses the quartz parcel ATOMICALLY
    # (no physical method carries quartz -- the table's own gap)
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    depot_before = sum(surface.stored_kg.values())
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id) is False
    assert ship.last_result == "carrier_not_amenable"
    assert sum(surface.stored_kg.values()) == pytest.approx(
        depot_before, abs=1e-9
    )
    # the shipped route: load -> refine -> the Si smelt at the booked cap
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.load_depot(ship.id) is True
    # the books ride the depot -> hold move exactly
    assert float(getattr(ship, "hold_ore_contained_kg", {}).get(
        "Si-monocrystal", 0.0
    )) == pytest.approx(booked_si, rel=1e-9)
    sim.tick += 100_000
    assert sim.refine_ore(ship.id) is True
    assert float(ship.feed_contained_kg["Si-monocrystal"]) == (
        pytest.approx(booked_si, rel=1e-9)
    )
    sim.tick += 100_000
    assert sim.smelt_materials(ship.id, "Si-monocrystal") is True
    produced = float(ship.chain_stocks["materials"]["Si-monocrystal"])
    assert produced == pytest.approx(booked_si, rel=1e-6)
    assert produced > 0.0


def test_route2b_the_borate_flux_glass_line(monkeypatch) -> None:
    """The glass line consuming silicate + flux (TZ 62.9): the
    borate-bearing evaporite parcel books its B2O3-flux row through every
    container (cart -> depot -> hold -> feed, 1e-9 at each hop), and the
    glass smelt turns the flux into Glass-borosilicate at the exact
    Class-A stoichiometry (1 kg B2O3 fluxes 1/0.126 kg of the standard
    melt), capped by the crustal silica ceiling."""
    _gates(monkeypatch)
    sim, ship, surface = _fresh_sim(seed=20270106)
    surface.set_crust_water_wt(0.02)
    ev_xy = _cells_of(surface, "regolith", 200.0, 1)[0]
    borate_dep = dataclasses.replace(
        _deposit(
            "test#ev000", ev_xy, dtype="evaporite",
            origin_process="evaporation", host_rock="sediment",
            carriers=(("halite", 0.5), ("gypsum", 0.3), ("quartz", 0.2)),
            ore_share=0.50, target="Na",
        ),
        borate_facies=od.BorateFacies(
            phase="borax", member_share=0.30, member_b2o3_wt=0.30,
        ),
    )
    _attach(surface, borate_dep)
    unit = surface.spawn_unit("rover-r2b")
    unit.x, unit.y = ev_xy
    mined = _mine_once(surface, unit, *ev_xy)
    # the parcel books the B2O3 flux row (the borate member's own oxide
    # mass at the carrier's route share -- realized_b2o3_kg's arithmetic)
    flux_cart = float(
        unit.cargo_contained_kg["regolith"][rf.B2O3_FLUX_KEY]
    )
    assert flux_cart == pytest.approx(
        mined * 0.50 * 0.30 * 0.30 * od.RECOVERY_ROUTES["borax"],
        rel=1e-9,
    )
    # the flux row rides the whole-cart move and the depot -> hold move
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    assert float(surface.stored_contained_kg["regolith"][rf.B2O3_FLUX_KEY]) \
        == pytest.approx(flux_cart, rel=1e-9)
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.load_depot(ship.id) is True
    assert float(getattr(ship, "hold_ore_contained_kg", {})[
        rf.B2O3_FLUX_KEY
    ]) == pytest.approx(flux_cart, rel=1e-9)
    sim.tick += 100_000
    assert sim.refine_ore(ship.id) is True
    flux_feed = float(ship.feed_contained_kg[rf.B2O3_FLUX_KEY])
    assert flux_feed == pytest.approx(flux_cart, rel=1e-9)
    # the glass smelt: the flux stoichiometrically enables glass
    sim.tick += 100_000
    assert sim.smelt_materials(ship.id, "Glass-borosilicate") is True
    produced = float(ship.chain_stocks["materials"]["Glass-borosilicate"])
    # the product IS the flux's stoichiometric glass mass (12.6 wt% B2O3
    # of the standard melt)
    assert produced == pytest.approx(
        rf.b2o3_enabled_glass_kg(flux_feed), rel=1e-6
    )
    # the drawn flux share is IN the product: it left the live books
    assert rf.B2O3_FLUX_KEY not in (getattr(ship, "feed_contained_kg", {})
                                    or {})


# ---------------------------------------------------------------------------
# Route 3: HYDRATED MINERAL (the structural-water route)
# ---------------------------------------------------------------------------


def test_route3_hydrated_mineral_structural_water_never_free(
    monkeypatch,
) -> None:
    """The hydrated route on real scenario geology (the icy-water world's
    hydrated blanket, antigorite/smectite carriers): the parcel's water
    books STRUCTURAL only -- the class rows ARE the binary books' data
    view (1e-9 through the ONE classify machine) -- the free-water fund
    is exactly ZERO and draw_depot_water refuses (the structural share
    NEVER moves as free water), the physical circuit honestly refuses
    the hydrous carriers, and the dehydration premium prices the parcel's
    energy book at the Class-B anchor 2.2 MJ/kg H2O."""
    _gates(monkeypatch)
    sim, surface, planet = _scenario_sim("icy-water")
    unit = surface.spawn_unit("rover-r3")
    # the hydrated body's minable overlap cell (shallow access)
    hyd_xy = (192 % surface.width, 27)
    dep = surface._typed_index[surface._typed_cells[hyd_xy]]
    assert dep.dtype == "hydrated"
    assert dep.target_kind == "h2o-structural"
    unit.x, unit.y = hyd_xy
    mined = _mine_once(surface, unit, *hyd_xy)
    # the class rows: STRUCTURAL only, exactly the binary books' split
    water_kg = float(unit.cargo_water_kg["regolith"])
    struct_kg = float(unit.cargo_water_struct_kg["regolith"])
    assert struct_kg == pytest.approx(water_kg, rel=1e-9)
    tbl = surface._cart_water_class[unit.id]["regolith"]
    assert set(tbl) == {"structural"}
    assert tbl["structural"] == pytest.approx(water_kg, rel=1e-9)
    # the composition book of a WATER-TARGET body is honestly EMPTY (the
    # water rides the B-1 parcel mechanism, never the route table)
    assert unit.cargo_contained_kg.get("regolith", {}) == {}
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    # the free fund: the structural share never counts as free water
    assert surface.free_depot_water_kg() == pytest.approx(0.0, abs=1e-12)
    assert surface.draw_depot_water(50.0) == 0.0
    # the physical circuit honestly refuses the hydrous carriers
    ship = sim.spawn_ship("B-1", "sol", planet.id, is_bot=False)
    ship.state = "LANDED"
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    depot_before = sum(surface.stored_kg.values())
    assert sim.beneficiate_ore(ship.id) is False
    assert ship.last_result == "carrier_not_amenable"
    assert sum(surface.stored_kg.values()) == pytest.approx(
        depot_before, abs=1e-9
    )
    # the dehydration premium prices the parcel's water at the Class-B
    # anchor: the class-table read and the binary premium agree EXACTLY
    class_mix = rf.classify_parcel_water(0.0, water_kg, surface.temperature_c)
    assert rf.water_class_premium_j_per_kg_h2o(class_mix) == (
        pytest.approx(rf.DEHYDRATION_J_PER_KG_H2O, rel=1e-12)
    )
    assert rf.water_class_premium_j_per_kg_h2o(class_mix) == (
        pytest.approx(
            rf.structural_premium_j_per_kg_h2o(1.0), rel=1e-12
        )
    )
    # the parcel's own energy book: the full structural mass x 2.2 MJ/kg
    assert rf.water_extraction_energy_j(class_mix) == pytest.approx(
        water_kg * rf.DEHYDRATION_J_PER_KG_H2O, rel=1e-9
    )
    # the honest resource arithmetic: the hydrated blanket's parcel water
    # share rides the body's own volatile truth (not the crust mean)
    assert water_kg / mined < 0.27
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Route 4: ICE FEEDSTOCK (the water/LOX fuel line)
# ---------------------------------------------------------------------------


def _lh2_lox_ship(sim: SimState, planet_id: str):
    """A designed chemical LOX/LH2 two-slot bus through the REAL genome
    seam (the B-5 wiring: a declared LH2 kind on a chemical family
    carries the LOX slot at the catalog O/F -- the test_synth_chemistry
    precedent, the design channel's own path)."""
    genome = Genome(
        engine_name=_ION, stages=2, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.7, engines=2,
        stage_engines=(_ION, _CHEM), stage_fuel_frac=(0.25, 0.75),
        traits=dict(_TRAITS),
    )
    sim.spawn_ship(
        "L-1", "sol", planet_id, is_bot=False,
        genome=dataclasses.replace(genome, stage_tank_kinds=("", "LH2")),
    )
    ship = sim.ships["L-1"]
    ship.state = "LANDED"
    ship.set_tanks(0.0)
    return ship


def test_route4_ice_feedstock_to_the_lox_lh2_pair(monkeypatch) -> None:
    """The ice route: the cryogenic cap's water_ice parcel books FREE
    water (the T-gate class), rides the depot -> hold books with its OWN
    water share (the parcel's provenance -- NOT the body-wide crust mean),
    and the staged LOX/LH2 fuel line converts the hold into LH2 + LOX with
    the O2 side placed in the LOX slots. The prop_stages closure book
    closes the drawn ore to 1e-9 (rock tailings + reject + every named
    gas loss + the LH2 + the LOX)."""
    _gates(monkeypatch)
    sim, surface, planet = _scenario_sim("icy-water")
    ship = _lh2_lox_ship(sim, planet.id)
    st = ship.stage_structs[ship.bus_stage_index]
    assert st.propellant_kind == "LH2" and st.propellant_kind_2 == "LOX"
    assert ship.synth_product_kind() == "LH2"
    unit = surface.spawn_unit("rover-r4")
    # the cryogenic cap's minable cells: the parcel books ICE-class water
    ice_xys = [(156 % surface.width, 10), (156 % surface.width, 11)]
    mined = 0.0
    for xy in ice_xys:
        unit.x, unit.y = xy
        mined += _mine_once(surface, unit, *xy)
    water_kg = float(unit.cargo_water_kg["regolith"])
    struct_kg = float(unit.cargo_water_struct_kg["regolith"])
    classes = surface._cart_water_class[unit.id]["regolith"]
    assert "ice" in classes  # the T-gate: -70 C classifies free water ICE
    assert classes["ice"] == pytest.approx(water_kg - struct_kg, rel=1e-9)
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    assert surface.free_depot_water_kg() == pytest.approx(
        water_kg - struct_kg, rel=1e-9
    )
    # the hold books: the parcel's OWN water share rides (not the crust)
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.load_depot(ship.id) is True
    hold_kg = ship.hold_kg
    assert hold_kg == pytest.approx(mined, rel=1e-9)
    assert float(ship.hold_ore_water_kg) == pytest.approx(
        water_kg, rel=1e-9
    )
    share = float(ship.hold_ore_water_kg) / hold_kg
    from vnp_sim.engineering.production import hold_ore_water_share

    eff = hold_ore_water_share(ship, sim.crust_water_wt(planet.id))
    assert eff == pytest.approx(share, rel=1e-9)
    assert eff != pytest.approx(0.27, abs=1e-6)  # the provenance won
    # the staged line converts the whole hold
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    fuel0 = float(ship.stage_structs[ship.bus_stage_index].propellant_kg)
    lox0 = float(ship.stage_structs[ship.bus_stage_index].propellant_2_kg)
    assert sim.refine(ship.id) is True
    ore_used = hold_kg - ship.hold_kg
    chain = ps.staged_plan(share)
    assert ore_used == pytest.approx(hold_kg, rel=1e-9)
    # the O2 side: the gross LOX from the parcel's own water, placed in
    # the LOX slots minus the S8 line chilldown
    gross = ore_used * chain.product_per_ore
    lox_gross = ore_used * chain.lox_per_ore
    st_after = ship.stage_structs[ship.bus_stage_index]
    fuel_placed = float(st_after.propellant_kg) - fuel0
    lox_placed = float(st_after.propellant_2_kg) - lox0
    assert fuel_placed == pytest.approx(
        gross - ps.chilldown_kg(gross), rel=1e-6
    )
    assert lox_placed == pytest.approx(
        lox_gross - ps.chilldown_kg(lox_gross), rel=1e-6
    )
    assert lox_placed > 0.0  # the fuel line's O2 rides the LOX slots
    # the full closure book of the drawn ore closes to 1e-9
    book = ps.chain_closure(ore_used, share)
    assert ps.closure_residual(book) == pytest.approx(0.0, abs=1e-9)
    assert book["lox_kg"] == pytest.approx(lox_gross, rel=1e-9)
    # the surface identity stays exact through the export
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Route 5: MULTICOMPONENT DEPOSIT (each carrier its own stream)
# ---------------------------------------------------------------------------


def test_route5_multicomponent_each_carrier_its_own_stream(
    monkeypatch,
) -> None:
    """The polymetallic route: the parcel books THREE product streams at
    THREE different route shares (magnetite 0.90 -> Steel, ilmenite 0.85
    -> Ti, quartz 0.90 -> Si -- the ratio of the booked products equals
    the carriers' own stoichiometry x their own table rows, never a
    universal coefficient); the magnetic concentrate carries the Steel +
    Ti rows; the Steel smelt delivers the Steel product and the drawn
    share's OTHER carriers' rows ride the smelt heap; the re-mill of
    that heap delivers the Ti product at the strictly-lower second-pass
    share. Every carrier's book is followed to its own product stream."""
    _gates(monkeypatch)
    sim, ship, surface = _fresh_sim(seed=20270107)
    surface.set_crust_water_wt(0.40)
    # the chain needs ~10 t of ground: the SMELT heap must clear the
    # 1000 kg MIN_REPROCESS_BATCH_KG campaign floor HONESTLY (the
    # under-provisioned 4-cell chain left a 106 kg heap and the world
    # rightly refused 'nothing_reprocessable' -- the floor is physics,
    # the fix is more ground, never a lowered floor). The corpus
    # universe (the conftest's VON_SOLAR_LEGACY default) runs its
    # metal_ore cells ~1.5-2 t apiece, so every cart trip carries at
    # most FOUR cells (the 12 t industrial cart) and the water fund
    # gets its own wet trips (the slurry demand ~0.3 kg/kg of the
    # drawn parcel vs the fund's 0.4 kg/kg of the wet rock).
    poly_xys = _cells_of(surface, "metal_ore", 200.0, 6)
    wet_xys = _untyped_cells_of(surface, "regolith", 1000.0, 12)
    _attach(surface, *(
        _deposit(
            f"test#p{i:03d}", xy, ore_share=0.60,
            carriers=(("magnetite", 0.35), ("ilmenite", 0.35),
                      ("quartz", 0.30)),
        )
        for i, xy in enumerate(poly_xys)
    ))
    unit = surface.spawn_unit("rover-r5")
    mined = 0.0
    for i in range(0, len(poly_xys), 4):
        for xy in poly_xys[i:i + 4]:
            unit.x, unit.y = xy
            mined += _mine_once(surface, unit, *xy)
        unit.x, unit.y = surface.landing_site
        events: list[dict] = []
        assert surface._start_unload(unit, events) is True
    for i in range(0, len(wet_xys), 4):
        for xy in wet_xys[i:i + 4]:
            unit.x, unit.y = xy
            _mine_once(surface, unit, *xy)
        unit.x, unit.y = surface.landing_site
        events = []
        assert surface._start_unload(unit, events) is True
    # the chemistry: each carrier's own stoichiometry x its OWN route
    # share (three different table rows -- no universal coefficient)
    booked = surface.stored_contained_kg["metal_ore"]
    fe_mag = _element_frac("magnetite", "Fe")
    ti_ilm = _element_frac("ilmenite", "Ti")
    si_qz = _element_frac("quartz", "Si")
    assert booked["Steel-304"] == pytest.approx(
        mined * 0.60 * 0.35 * fe_mag * od.RECOVERY_ROUTES["magnetite"],
        rel=1e-9,
    )
    assert booked["Ti-6Al-4V"] == pytest.approx(
        mined * 0.60 * 0.35 * ti_ilm * od.RECOVERY_ROUTES["ilmenite"],
        rel=1e-9,
    )
    assert booked["Si-monocrystal"] == pytest.approx(
        mined * 0.60 * 0.30 * si_qz * od.RECOVERY_ROUTES["quartz"],
        rel=1e-9,
    )
    # the three streams are priced by their OWN table rows (magnetite and
    # quartz happen to share 0.90; ilmenite's is its own 0.85) -- the
    # ratio of the booked products is the carriers' own arithmetic
    assert od.RECOVERY_ROUTES["ilmenite"] not in (
        od.RECOVERY_ROUTES["magnetite"], od.RECOVERY_ROUTES["quartz"],
    )
    assert booked["Ti-6Al-4V"] / booked["Steel-304"] == pytest.approx(
        (ti_ilm * od.RECOVERY_ROUTES["ilmenite"])
        / (fe_mag * od.RECOVERY_ROUTES["magnetite"]),
        rel=1e-9,
    )
    # the campaign: the magnetic concentrate carries Steel + Ti
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id) is True
    conc_books = dict(ship.feed_contained_kg)
    assert set(conc_books) == {"Steel-304", "Ti-6Al-4V"}
    # the Steel product stream: the smelt delivers the concentrate's Steel
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    steel_book = float(conc_books["Steel-304"])
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    assert float(ship.chain_stocks["materials"]["Steel-304"]) == (
        pytest.approx(steel_book, rel=1e-6)
    )
    # the drawn share's other carriers' rows left with the smelt heap
    store = prod.tailings_store(ship)
    heap_ids = sorted(store)
    smelt_heap_id = next(h for h in heap_ids if h.endswith("Steel-304"))
    heap = tl.TailingsBook.from_dict(store[smelt_heap_id])
    assert heap.residual_content["Ti-6Al-4V"] > 0.0
    # the Ti product stream: the re-mill of that heap delivers the Ti at
    # the strictly-lower second-pass share (of the residual)
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.reprocess_tailings(ship.id, heap_id=smelt_heap_id) is True
    ti_residual = heap.residual_content["Ti-6Al-4V"]
    produced_ti = float(ship.chain_stocks["materials"]["Ti-6Al-4V"])
    assert produced_ti == pytest.approx(
        ti_residual * tl.RECOVERY_SECOND_PASS["Ti-6Al-4V"], rel=1e-6
    )
    assert tl.RECOVERY_SECOND_PASS["Ti-6Al-4V"] < (
        od.RECOVERY_ROUTES["ilmenite"]
    )
    assert sim.chain_service_record.get("reprocess") == 1


# ---------------------------------------------------------------------------
# Route 6: POOR DEPOSIT WITH HIGH EXTRACTION COST
# ---------------------------------------------------------------------------


def test_route6_poor_deposit_the_ledger_refuses_and_no_silent_upgrade(
    monkeypatch,
) -> None:
    """The poor route: the lean, heavily-stripped body is REFUSED by the
    economy (the reserve ledger's own gates -- the strip ratio and the
    energy intensity priced from the refinery's own smelt band -- both
    recorded, economically_extractable_kg == 0.0) while the same gates
    PASS the rich twin at the same knowledge and equipment; the runtime
    prices the high-cost path honestly (the panel's strip ratio
    multiplies the op's energy book by exactly 1 + SR) and the smelt of
    the lean parcel delivers its OWN tiny booked carrying -- never the
    crust fallback an unbooked pile would price (the no-silent-upgrade
    differential)."""
    _gates(monkeypatch)
    sim, ship, surface = _fresh_sim(seed=20270108)
    lean_xy = _cells_of(surface, "metal_ore", 400.0, 1)[0]
    lean = _deposit(
        "test#lean00", lean_xy, ore_share=0.03,
        carriers=(("magnetite", 0.5), ("anorthite", 0.5)),
        grade_wt=0.01, grade_oxide_wt=0.02,
        ore_mass_kg=7.9e5, contained_mass_kg=1.1e5,
        recoverable_mass_kg=1.0e5, overburden_kg=2.64e8,
    )
    rich = _deposit(
        "test#rich00", lean_xy, ore_share=0.40,
        overburden_kg=1.0e6, contained_mass_kg=7.6e6,
    )
    # the LEDGER: the caller prices the per-ore-kg energy intensity from
    # the refinery's own smelt band over the body's realized product
    # fraction (the leaner the body, the more rock per kg of product)
    fe_mag = _element_frac("magnetite", "Fe")

    def _intensity(share: float, carrier: float) -> float:
        frac = share * carrier * fe_mag * od.RECOVERY_ROUTES["magnetite"]
        return prod.SMELT_E_J_PER_KG["Steel-304"] / 1000.0 / frac

    caps = od.TechnicalCaps(rig_reach_m=2.0)
    econ_cap = _intensity(0.40, 0.7) * 2.0
    led_lean = od.reserve_ledger(
        lean, "inferred", caps,
        od.Economics(
            max_strip_ratio=3.0,
            energy_intensity_kj_per_kg=_intensity(0.03, 0.5),
            max_energy_kj_per_kg=econ_cap,
        ),
    )
    led_rich = od.reserve_ledger(
        rich, "inferred", caps,
        od.Economics(
            max_strip_ratio=3.0,
            energy_intensity_kj_per_kg=_intensity(0.40, 0.7),
            max_energy_kj_per_kg=econ_cap,
        ),
    )
    gates_lean = dict(led_lean.gates)
    assert gates_lean["econ:strip-ratio"] is False
    assert gates_lean["econ:energy"] is False
    assert led_lean.economically_extractable_kg == 0.0
    gates_rich = dict(led_rich.gates)
    assert gates_rich["econ:strip-ratio"] is True
    assert gates_rich["econ:energy"] is True
    assert led_rich.economically_extractable_kg > 0.0
    # the honest deep-access differential while we are at the ledger: a
    # scoop (2 m rig reach) never opens a deep body (TZ prohibition 10)
    deep_ledger = od.reserve_ledger(
        dataclasses.replace(lean, access_class="deep", depth_top_m=25.0),
        "inferred", caps,
        od.Economics(max_strip_ratio=3.0),
    )
    assert dict(deep_ledger.gates)["rig-reach"] is False
    assert deep_ledger.technically_recoverable_kg == 0.0
    # the RUNTIME: the high-cost path priced honestly -- the panel's site
    # book publishes the overburden and the strip ratio multiplies the
    # op's energy by exactly (1 + SR)
    from vnp_sim.units.unit import MINE_COST_PER_OP

    lean_geom = dataclasses.replace(
        lean, geometry=od.deposit_geometry(lean)
    )
    _attach(surface, lean_geom)
    unit = surface.spawn_unit("rover-r6")
    unit.x, unit.y = lean_xy
    e0 = unit.energy_kwh
    events: list[dict] = []
    assert surface._mine_op_start(unit, *lean_xy, events) is True
    mined = surface._mine_op_complete(unit, *lean_xy, events)
    site = next(e for e in events if e.get("event") == "SITE_PREPARED")
    mined_ev = next(
        e for e in events if e.get("event") == "MINING_COMPLETED"
    )
    sr = float(mined_ev["strip_ratio"])
    assert sr > 3.0  # the honest book that killed the economic case
    assert site["overburden_kg"] > 0.0
    # the energy book: the op paid exactly the strip-priced multiple (the
    # site's own cached strip book -- the event's sr is its rounded view)
    sr_book = surface._panel_strip_ratio_for(lean_geom, *lean_xy)
    assert unit.energy_kwh == pytest.approx(
        e0 - MINE_COST_PER_OP * (1.0 + sr_book), rel=1e-9
    )
    assert sr == pytest.approx(sr_book, rel=1e-6)
    assert float(mined_ev["waste_moved_kg"]) == pytest.approx(
        mined * sr_book, rel=1e-6
    )
    # the smelt of the lean parcel: its OWN tiny carrying, never the
    # crust fallback the unbooked pile would price
    booked_steel = float(
        unit.cargo_contained_kg["metal_ore"]["Steel-304"]
    )
    assert booked_steel == pytest.approx(
        mined * 0.03 * 0.5 * fe_mag * od.RECOVERY_ROUTES["magnetite"],
        rel=1e-9,
    )
    unit.x, unit.y = surface.landing_site
    ev2: list[dict] = []
    assert surface._start_unload(unit, ev2) is True
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.load_depot(ship.id) is True
    sim.tick += 100_000
    assert sim.refine_ore(ship.id) is True
    feed_kg = float(ship.chain_stocks["feedstock"])
    sim.tick += 100_000
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    produced = float(ship.chain_stocks["materials"]["Steel-304"])
    assert produced == pytest.approx(booked_steel, rel=1e-6)
    # the no-silent-upgrade differential: the parcel's own carrying is
    # far below the crust proxy an unbooked pile of the same mass would
    # have priced (the books cut the yield honestly, never inflate it)
    assert produced < prod.CRUST_FRACTION["Steel-304"] * feed_kg


# ---------------------------------------------------------------------------
# Route 7: DEEP DEPOSIT (the borehole chain)
# ---------------------------------------------------------------------------


def _deep_body(did: str, center: tuple[int, int]) -> od.DepositModel:
    """The surgical deep magnetite body (the test_survey_verbs precedent
    -- the iron-rich world's own magmatic-segregation class, under the
    base at 25 m where the DEEP rig can reach)."""
    return od.DepositModel(
        did=did, dtype="magmatic-segregation", province_pid=0,
        province_kind="volcanic-plains", origin_process="magmatism",
        host_rock="anorthosite",
        carriers=(("magnetite", 0.5), ("anorthite", 0.5)),
        ore_share=0.40, target_kind="element", target="Fe",
        grade_wt=0.29, grade_oxide_wt=0.40, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=center, area_cells=4, area_km2=4.0, shape="compact",
        depth_top_m=25.0, thickness_m=20.0, depth_center_m=35.0,
        heterogeneity=0.3, structure="massive", density_kg_m3=3300.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.6,
        wall_stability="good", permeability="low",
        rock_mass_kg=2.64e7, ore_mass_kg=1.06e7, contained_mass_kg=7.6e6,
        recoverable_mass_kg=6.1e6, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="deep", dip="flat",
        surface_state="buried", drill_class="deep-drill",
        overburden_kg=1.0e6, hazard="nominal", note="deep route body",
    )


def _deep_world():
    """The iron-rich scenario world EXTENDED with the surgical deep body
    under the landing site (the world's own typed map preserved -- the
    targeted-deposit-machinery precedent)."""
    sim, surface, planet = _scenario_sim("iron-rich")
    tmap = surface._typed_deposits
    deep = _deep_body("geo7-iron#deep01", surface.landing_site)
    surface.set_typed_deposits(od.TypedDepositMap(
        planet_id=tmap.planet_id,
        deposits=(*tmap.deposits, deep),
        column=tmap.column,
    ))
    ship = sim.spawn_ship("B-1", "sol", planet.id, is_bot=False)
    ship.state = "LANDED"
    return sim, surface, planet, ship


def test_route7a_deep_borehole_construction_and_extraction(
    monkeypatch,
) -> None:
    """The deep route's access machinery (TZ 62.2): the iron-rich
    scenario world's metal riches sit BELOW the scoop's reach -- without
    a borehole the Mine verb refuses the pinned refusal, a shallow hole
    refuses with its numbers, a target past the DEEP_RIG's 50 m
    equipment bound refuses the TZ 60.5 verdict, and the REAL DrillCore
    verb builds the cased borehole through the world's own survey
    machinery (CORE_COMPLETED + BOREHOLE_UPDATED) whose reach meets the
    body's top; the Mine verb then hoists through the hole (the 62.2
    books: the hoisted batch cap, the body's own composition books, the
    hole's own mined ledger, the import book keeping the surface identity
    EXACT)."""
    _gates(monkeypatch)
    _sim, surface, _planet, _ship = _deep_world()
    lx, ly = surface.landing_site
    unit = surface.spawn_unit("rover-r7a")
    unit.x, unit.y = (lx, ly)
    # the refusals: no borehole, then a shallow hole
    events: list[dict] = []
    assert surface._mine_op_start(unit, lx, ly, events) is False
    assert [
        e["reason"] for e in events if e.get("event") == "ACTION_FAILED"
    ] == ["deep_body_requires_borehole"]
    surface._boreholes[(lx % surface.width, ly)] = {
        "x": lx % surface.width, "y": ly, "depth_reached_m": 10.0,
        "cased": True, "rig": "deep", "wear": 0.0, "mined_kg": 0.0,
        "created_tick": 0,
    }
    events = []
    assert surface._mine_op_start(unit, lx, ly, events) is False
    reason = next(
        e["reason"] for e in events if e.get("event") == "ACTION_FAILED"
    )
    assert reason.startswith("borehole_too_shallow")
    assert "25.0 m" in reason  # the body's own top, in the verdict
    del surface._boreholes[(lx % surface.width, ly)]
    # the DEEP_RIG equipment bound: a target past 50 m refuses
    from vnp_sim.units.actions import DrillCore

    unit.queue = [DrillCore(x=lx, y=ly, target_depth_m=60.0, rig="deep")]
    out: list[dict] = []
    for _ in range(4):
        out.extend(surface.advance(surface.tick + 1))
    fails = [
        e["reason"] for e in out if e.get("event") == "ACTION_FAILED"
    ]
    assert any(
        "exceeds the drill's equipment limit 50.0 m" in r for r in fails
    )
    unit.queue.clear()
    unit.current = None
    unit.x, unit.y = (lx, ly)  # back at the base: the deep rig's site
    # the real borehole: the DrillCore verb through the world's own
    # survey machinery (the deep rig at its base installation)
    unit.queue = [DrillCore(x=lx, y=ly, target_depth_m=35.0, rig="deep")]
    out = []
    for _ in range(2000):
        out.extend(surface.advance(surface.tick + 1))
        if unit.state_label == "idle" and not unit.queue:
            break
    cores = [e for e in out if e.get("event") == "CORE_COMPLETED"]
    holes = [e for e in out if e.get("event") == "BOREHOLE_UPDATED"]
    assert cores and holes
    hole = surface._boreholes[(lx % surface.width, ly)]
    assert hole["cased"] is True
    assert hole["depth_reached_m"] >= 25.0  # the reach meets the top
    assert holes[0]["depth_reached_m"] == pytest.approx(
        float(hole["depth_reached_m"]), abs=1e-3
    )
    # the extraction: the Mine verb hoists through the hole
    from vnp_sim.world.state import DEEP_MINE_OP_CAP_KG

    events = []
    assert surface._mine_op_start(unit, lx, ly, events) is True
    got = surface._mine_op_complete(unit, lx, ly, events)
    assert 0.0 < got <= DEEP_MINE_OP_CAP_KG + 1e-6
    mined_ev = next(
        e for e in events if e.get("event") == "MINING_COMPLETED"
    )
    assert mined_ev["source"] == "borehole"
    assert mined_ev["deposit_dtype"] == "magmatic-segregation"
    assert mined_ev["booked_content_kg"]["Steel-304"] > 0.0
    # the hole's own ledger advanced by exactly the hoisted batch
    assert hole["mined_kg"] == pytest.approx(got, abs=1e-9)
    # the deep rock arrived from the off-ledger geological background:
    # the import book keeps the conservation identity EXACT
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-6)
    # the parcel's booked Steel is the deep body's own stoichiometry x
    # the route share (the chemistry trace)
    booked_steel = float(
        unit.cargo_contained_kg["metal_ore"]["Steel-304"]
    )
    assert booked_steel == pytest.approx(
        got * 0.40 * 0.5 * _element_frac("magnetite", "Fe")
        * od.RECOVERY_ROUTES["magnetite"],
        rel=1e-9,
    )


def test_route7b_deep_parcel_to_the_metal_product(monkeypatch) -> None:
    """The deep route's product side: the borehole parcel rides the same
    container chain as surface ore (cart -> depot provenance -> hold
    books -> the refine seam -> the smelt) and the iron-rich world's deep
    magnetite delivers its Steel product at the parcel's booked carrying."""
    _gates(monkeypatch)
    sim, surface, _planet, ship = _deep_world()
    lx, ly = surface.landing_site
    # the ready borehole (the construction pinned in 7a): the cased hole
    # meets the body's top
    surface._boreholes[(lx % surface.width, ly)] = {
        "x": lx % surface.width, "y": ly, "depth_reached_m": 30.0,
        "cased": True, "rig": "deep", "wear": 0.1, "mined_kg": 0.0,
        "created_tick": 0,
    }
    unit = surface.spawn_unit("rover-r7b")
    unit.x, unit.y = (lx, ly)
    mined = _mine_once(surface, unit, lx, ly)
    booked_steel = float(
        unit.cargo_contained_kg["metal_ore"]["Steel-304"]
    )
    assert booked_steel == pytest.approx(
        mined * 0.40 * 0.5 * _element_frac("magnetite", "Fe")
        * od.RECOVERY_ROUTES["magnetite"],
        rel=1e-9,
    )
    # the container chain: unload -> depot provenance -> hold -> smelt
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    assert surface.stored_parcel_dep_kg["metal_ore"] == {
        "geo7-iron#deep01": pytest.approx(mined, rel=1e-9)
    }
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.load_depot(ship.id) is True
    assert float(ship.hold_kg) == pytest.approx(mined, rel=1e-9)
    assert float(ship.hold_ore_contained_kg["Steel-304"]) == (
        pytest.approx(booked_steel, rel=1e-9)
    )
    sim.tick += 100_000
    assert sim.refine_ore(ship.id) is True
    assert float(ship.feed_contained_kg["Steel-304"]) == pytest.approx(
        booked_steel, rel=1e-9
    )
    sim.tick += 100_000
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    assert float(ship.chain_stocks["materials"]["Steel-304"]) == (
        pytest.approx(booked_steel, rel=1e-6)
    )
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-6)


# ---------------------------------------------------------------------------
# Route 8: TAILINGS-BEARING ROUTE (the heap's second pass)
# ---------------------------------------------------------------------------


def test_route8_tailings_the_second_pass_closes_both_heaps(
    monkeypatch,
) -> None:
    """The tailings route: the primary campaign leaves the heap (the
    tailings book's own composition closes), the re-mill's second-pass
    share sits STRICTLY below every first-pass route share that feeds the
    same material, and the executed campaign closes heap_before ==
    produced + fused + heap_after to the books' own 1e-9 -- the second
    heap leaner, lower grade, never zero."""
    _gates(monkeypatch)
    sim, ship, surface = _fresh_sim(seed=20270109)
    surface.set_crust_water_wt(0.40)
    mag_xys = _cells_of(surface, "metal_ore", 200.0, 4)
    wet_xys = _untyped_cells_of(surface, "regolith", 1000.0, 4)
    _attach(surface, *(
        _deposit(
            f"test#t{i:03d}", xy, ore_share=0.60,
            carriers=(("magnetite", 0.35), ("ilmenite", 0.35),
                      ("quartz", 0.30)),
        )
        for i, xy in enumerate(mag_xys)
    ))
    unit = surface.spawn_unit("rover-r8")
    for xy in mag_xys:
        unit.x, unit.y = xy
        _mine_once(surface, unit, *xy)
    for xy in wet_xys:
        unit.x, unit.y = xy
        _mine_once(surface, unit, *xy)
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    # the primary campaign leaves the heap
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id) is True
    store = prod.tailings_store(ship)
    heap1_id = next(iter(sorted(store)))
    heap1 = tl.TailingsBook.from_dict(store[heap1_id])
    assert heap1.tailings_kg > tl.MIN_REPROCESS_BATCH_KG
    assert heap1.grade_residual_wt > tl.MIN_REGRADE_WT
    # the heap's own composition identity (the factory's invariant)
    residual = heap1.residual_useful_kg
    assert residual + heap1.residual_water_kg + heap1.gangue_kg == (
        pytest.approx(heap1.tailings_kg, abs=1e-9)
    )
    # the table-level honesty: every second-pass share sits STRICTLY below
    # the first-pass route shares of the carriers that feed the material
    feeders = {
        "Steel-304": ("magnetite", "native_iron", "hematite", "chromite",
                      "awaruite"),
        "Ti-6Al-4V": ("ilmenite", "rutile"),
        "Al-6061-T6": ("anorthite", "spinel", "kaolinite"),
        "Si-monocrystal": ("quartz",),
        "Copper-C110": ("chalcopyrite", "native_copper"),
    }
    for mat, carriers in feeders.items():
        second = tl.RECOVERY_SECOND_PASS[mat]
        for carrier in carriers:
            # the PRODUCTION lookup (_recovery's own expression): a
            # carrier outside the route table rides the honest 0.70
            # default floor, never a KeyError -- kaolinite is exactly
            # such a row (the default-priced carrier).
            assert second < od.RECOVERY_ROUTES.get(
                carrier, od._DEFAULT_RECOVERY
            ), (mat, carrier)
    # the second pass: the re-mill runs the heap's own campaign
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.reprocess_tailings(ship.id, heap_id=heap1_id) is True
    # the executed campaign closes heap_before == produced + fused + heap_after
    store_after = prod.tailings_store(ship)
    heap2_id = next(h for h in store_after if h != heap1_id)
    heap2 = tl.TailingsBook.from_dict(store_after[heap2_id])
    produced = float(
        ship.chain_stocks["materials"].get("Si-monocrystal", 0.0)
    )
    assert produced > 0.0
    fused = heap1.tailings_kg * prod.SMELT_SLAG_FRACTION
    assert heap1.tailings_kg == pytest.approx(
        produced + fused + heap2.tailings_kg, abs=1e-9
    )
    # the second heap: leaner, lower grade, never zero
    assert 0.0 < heap2.tailings_kg < heap1.tailings_kg
    assert heap2.grade_residual_wt < heap1.grade_residual_wt
    assert heap2.heap_id == heap1.heap_id + tl.REPROCESSED_HEAP_SUFFIX
    # the product is the residual's own second-pass share (strictly below
    # the first-pass route share that priced the same carrier)
    si_residual = heap1.residual_content["Si-monocrystal"]
    assert produced == pytest.approx(
        si_residual * tl.RECOVERY_SECOND_PASS["Si-monocrystal"], rel=1e-6
    )
    assert tl.RECOVERY_SECOND_PASS["Si-monocrystal"] < (
        od.RECOVERY_ROUTES["quartz"]
    )
    # the second heap's own composition identity closes too
    residual2 = heap2.residual_useful_kg
    assert residual2 + heap2.residual_water_kg + heap2.gangue_kg == (
        pytest.approx(heap2.tailings_kg, abs=1e-9)
    )
    assert sim.chain_service_record.get("reprocess") == 1
