"""GEO-12 slice 3 (TZ-PLANETARY-GEOLOGY PART XX 62.4): the RUNTIME
beneficiation verb, pinned end to end through SimState.

The slice-2 battery (tests/test_beneficiation.py) pinned the CIRCUIT as a
pure library; this battery pins the WIRING the TZ's completion criterion
demands (62.4/64.6: the probe RUNS a physical-separation circuit between
mining and the smelt):

- the E2E chain mine -> cart books -> depot -> beneficiate -> concentrate
  -> the EXISTING smelt, with the mass balances closing to 1e-9 THROUGH
  every container (the depot's provenance book names the typed body every
  kilogram came from; the carrier rows re-derive from that body's truth,
  never a second composition table);
- the honest refusals: a closed gate, an unprovenanced (legacy) batch, an
  unknown/unamenable/leaching method, an unfunded water demand, a busy
  plant -- each ATOMIC (every book put back, nothing moves);
- the tailings heap lands in the night-67 pond and re-mills through the
  SAME reprocess machinery;
- the counters and the event payload (the verdict the AI layer reads);
- the parcel WATER CLASS books (TZ 62.10): ice books free (the T-gate
  classes it), a serpentine body books structural -- the SAME split the
  binary books carry, stated as class rows; determinism; the gates-closed
  default books NOTHING.
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering import beneficiation as bf
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery as rf
from vnp_sim.engineering import tailings as tl
from vnp_sim.universe import sim as sim_mod
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.state import WorldState

SEED = 20261208


# ---------------- Fixture: a typed world with magnetite bodies --------------


def _deposit(did: str, center: tuple[int, int], **kw) -> od.DepositModel:
    """A hand-built typed body (the test_survey_verbs precedent)."""
    base = dict(
        did=did, dtype="volcanic-hosted",
        province_pid=0, province_kind="volcanic-plains",
        origin_process="volcanism", host_rock="basalt",
        carriers=(("magnetite", 0.7), ("anorthite", 0.3)),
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
    """N distinct cells of the requested LEGACY kind with minable
    abundance (the typed deposits will sit on exactly these cells)."""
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


def _mine_once(world: WorldState, unit, x: int, y: int) -> float:
    """One mining op through the world's own lifecycle (start + complete)."""
    events: list[dict] = []
    assert world._mine_op_start(unit, x, y, events) is True
    got = world._mine_op_complete(unit, x, y, events)
    assert got > 0.0
    return got


def _fresh_sim():
    sim = sim_mod.SimState.create(seed=SEED)
    pid = sim.planets_by_star["sol"][0].id
    ship = sim.spawn_ship("B-1", "sol", pid, is_bot=False)
    ship.state = "LANDED"
    return sim, ship, sim.get_surface(ship.planet_id)


def _rows_from_draw(surface, dep_draw, typed_index):
    """Rebuild the carrier rows exactly the way the verb does."""
    merged: dict[str, list] = {}
    for kind in sorted(dep_draw):
        for did in sorted(dep_draw[kind]):
            dep = typed_index[did]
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


@pytest.fixture
def typed_sim(monkeypatch):
    """SimState + LANDED ship + typed magnetite bodies + wet neighbour
    parcels (the process-water fund), all under the house gate pattern."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim, ship, surface = _fresh_sim()
    # the process-water fund: a crust moisture + legacy (untyped) wet
    # parcels of a DIFFERENT depot kind -- the draw below never touches
    # them (kinds drain in sorted order, the batch is the metal_ore pile)
    surface.set_crust_water_wt(0.40)
    mag_xys = _cells_of(surface, "metal_ore", 200.0, 6)
    wet_xys = _cells_of(surface, "regolith", 1000.0, 2)
    _attach(surface, *(
        _deposit(f"test#d{i:03d}", xy) for i, xy in enumerate(mag_xys)
    ))
    unit = surface.spawn_unit("rover-1")
    mined = 0.0
    for xy in mag_xys:
        unit.x, unit.y = xy
        mined += _mine_once(surface, unit, *xy)
    for xy in wet_xys:
        unit.x, unit.y = xy
        _mine_once(surface, unit, *xy)
    # back at the base: unload the whole cart into the depot
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    return sim, ship, surface, unit, mined, mag_xys


# ---------------- Section 1: the E2E chain ------------------------------------


def test_e2e_mine_beneficiate_smelt_closes_to_1e_9(typed_sim) -> None:
    """mine -> cart/depot provenance -> beneficiate -> load_concentrate ->
    smelt: every container's mass balance closes to 1e-9, the surface's
    17.1 conservation identity stays exact, and the smelt cap IS the
    concentrate's booked carrying (never the crust fallback)."""
    sim, ship, surface, _unit, mined, _mag_xys = typed_sim
    # the cart->depot provenance book names the typed bodies, all of it
    dep_tbl = surface.stored_parcel_dep_kg["metal_ore"]
    assert sum(dep_tbl.values()) == pytest.approx(mined, abs=1e-9)
    assert set(dep_tbl) == {f"test#d{i:03d}" for i in range(6)}
    # the wet parcels' moisture is the depot's free water fund
    water_avail = surface.free_depot_water_kg()
    assert water_avail > 0.0
    # run the campaign (auto method: magnetite -> magnetic, the best
    # recovered content of the applicable table)
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    events: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    assert sim.beneficiate_ore(ship.id) is True
    payload = next(kw for n, kw in events if n == "ORE_BENEFICIATED")
    assert payload["method"] == "magnetic"
    # the plan, re-derived independently from the same truth (the rows
    # merged across the batch's deposits with their exact drawn kg -- the
    # draw's own record carries the split)
    dep_draw = getattr(surface, "_last_draw_dep", None) or {}
    carrier_rows = _rows_from_draw(surface, dep_draw, surface._typed_index)
    parcel_kg = sum(sum(t.values()) for t in dep_draw.values())
    drawn_mass = sum(getattr(surface, "_last_draw", {}).values())
    assert parcel_kg == pytest.approx(drawn_mass, abs=1e-6)
    plan = bf.beneficiation_plan(
        parcel_kg, carrier_rows, "magnetic",
        temp_c=surface.temperature_c,
    )
    conc_kg = float(ship.chain_stocks["feedstock"])
    assert conc_kg == pytest.approx(plan.concentrate_kg, rel=1e-9)
    assert abs(conc_kg - float(payload["concentrate_kg"])) <= 0.05
    # the concentrate's Steel book is the plan's, exactly
    steel_book = float(ship.feed_contained_kg["Steel-304"])
    assert steel_book == pytest.approx(
        sum(plan.concentrate_content.values()), rel=1e-9
    )
    assert sum(ship.feed_contained_kg.values()) <= ship.feed_typed_kg + 1e-9
    # the heap filed into the night-67 pond; the partition IS the store
    store = prod.tailings_store(ship)
    heap = tl.TailingsBook.from_dict(store[payload["tailings_heap_id"]])
    assert abs(
        float(ship.chain_stocks["tailings"]) - heap.tailings_kg
    ) <= 1e-9
    # the TZ 62.6 balance, full precision through the books: conc + heap
    # + vapor == the drawn batch + the paid process water
    assert conc_kg + heap.tailings_kg + plan.dried_vapor_kg \
        == pytest.approx(drawn_mass + plan.water_demand_kg, abs=1e-9)
    # the hold ledger: the boarding mass IS conc + heap
    assert ship.hold_kg == pytest.approx(conc_kg + heap.tailings_kg, rel=1e-9)
    # the surface's 17.1 identity stays EXACT through the export
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-9)
    # the water fund paid exactly the demand
    assert surface.free_depot_water_kg() == pytest.approx(
        water_avail - plan.water_demand_kg, abs=1e-9
    )
    # the smelt of the concentrate: a fresh window, the FULL carrying
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.smelt_materials(ship.id, "Steel-304", kg=conc_kg) is True
    produced = float(ship.chain_stocks["materials"]["Steel-304"])
    # the smelt produced the pile's FULL booked carrying (the cap is the
    # book, never the crust fallback -- 600 kg at 0.12 would be 72 kg)
    assert produced == pytest.approx(steel_book, rel=1e-6)
    assert produced > 600.0 * 0.12
    # the counters recorded the campaign
    assert sim.chain_service_record.get("beneficiate") == 1


def test_the_steel_split_closes_exactly(typed_sim) -> None:
    """The campaign's Steel books close to 1e-9 against the drawn truth:
    concentrate + heap residual == the parcel's drawn realized Steel."""
    sim, ship, surface, _unit, _mined, _mag = typed_sim
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id) is True
    store = prod.tailings_store(ship)
    heap = tl.TailingsBook.from_dict(next(iter(store.values())))
    dep_draw = getattr(surface, "_last_draw_dep", None) or {}
    drawn_steel = 0.0
    parcel_kg = 0.0
    for kind in sorted(dep_draw):
        for did in sorted(dep_draw[kind]):
            dep = surface._typed_index[did]
            kg = float(dep_draw[kind][did])
            parcel_kg += kg
            drawn_steel += od.realized_contained(
                dep.carriers, dep.ore_share, kg
            ).get("Steel-304", 0.0)
    # every drawn Steel kilogram is either in the concentrate or the heap
    assert float(ship.feed_contained_kg["Steel-304"]) + \
        heap.residual_content.get("Steel-304", 0.0) \
        == pytest.approx(drawn_steel, rel=1e-9)
    # the heap's source batch is the circuit's WHOLE feed: parcel + the
    # process water it slurrified (the magnetic 0.3 kg/kg demand)
    assert heap.source_batch_kg == pytest.approx(
        parcel_kg * (1.0 + bf.METHOD_WATER_KG_PER_KG["magnetic"]), rel=1e-9
    )


def test_the_heap_re_mills_through_the_tailings_machinery(typed_sim) -> None:
    """The beneficiate heap is a first-class pond citizen: reprocess_tailings
    runs its own campaign on it (the second-pass machinery, the leaner
    second heap, never zero)."""
    sim, ship, _surface, _unit, _mined, _mag = typed_sim
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id) is True
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.reprocess_tailings(ship.id) is True
    # the second heap replaced the first, leaner, never zero
    store = prod.tailings_store(ship)
    assert len(store) == 1
    heap2 = tl.TailingsBook.from_dict(next(iter(store.values())))
    assert heap2.tailings_kg > 0.0
    assert sim.chain_service_record.get("reprocess") == 1


# ---------------- Section 2: the honest refusals (atomic) --------------------


def test_closed_gates_refuse_books_off(monkeypatch) -> None:
    """The default corpus: gates closed -> the verb refuses books_off
    before one book moves (the reprocess rule; byte-identical default)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim, ship, _surface = _fresh_sim()
    assert sim.beneficiate_ore(ship.id) is False
    assert ship.last_result == "books_off"
    assert not getattr(ship, "chain_stocks", None)


def test_untyped_batch_refuses_beneficiation(monkeypatch) -> None:
    """A pile with NO provenance at all refuses nothing_to_beneficiate;
    a MIXED pile (provenanced + legacy ore of the same kind) refuses the
    honest 'untyped batch refuses beneficiation' -- the circuit never
    runs on rock whose carriers it cannot name. Both refusals ATOMIC."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim, ship, surface = _fresh_sim()
    surface.stored_kg["metal_ore"] = 5000.0  # legacy ore, no books at all
    assert sim.beneficiate_ore(ship.id, kg=500.0) is False
    assert ship.last_result == "nothing_to_beneficiate"
    # the mixed pile: 1000 kg provenanced + 2000 kg legacy of the SAME kind
    xy = _cells_of(surface, "metal_ore", 200.0, 1)[0]
    _attach(surface, _deposit("test#d000", xy))
    surface.stored_parcel_dep_kg["metal_ore"] = {"test#d000": 1000.0}
    surface.stored_kg["metal_ore"] = 3000.0
    before = (dict(surface.stored_kg), surface.mass_now_kg)
    assert sim.beneficiate_ore(ship.id, kg=1500.0) is False
    assert ship.last_result == "untyped batch refuses beneficiation"
    assert surface.stored_kg == before[0]
    assert surface.mass_now_kg == pytest.approx(before[1], abs=1e-9)
    # the fully provenanced pile still beneficiates: give the base a wet
    # fund (the books the ISRU plant would have filled) and run the auto
    # pick -- the campaign goes through, the provenance consumed
    surface.stored_kg["metal_ore"] = 1000.0
    surface.stored_kg["regolith"] = 2000.0
    surface.stored_book_kg["regolith"] = 2000.0
    surface.stored_water_kg["regolith"] = 500.0
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id) is True
    assert float(ship.chain_stocks["feedstock"]) > 0.0


def test_no_applicable_method_and_unknown_method(typed_sim) -> None:
    """The applicability verdict is the plan's own: an unamenable carrier
    set refuses carrier_not_amenable; the leaching vocabulary refuses its
    registered no_reagent_circuit; an unknown name refuses unknown_method
    -- each with the draw refunded."""
    sim, ship, surface, _unit, _mined, _mag = typed_sim
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    depot_before = sum(surface.stored_kg.values())
    assert sim.beneficiate_ore(ship.id, method="flotation") is False
    assert ship.last_result == "carrier_not_amenable"
    assert sim.beneficiate_ore(ship.id, method="leaching") is False
    assert ship.last_result == "no_reagent_circuit"
    assert sim.beneficiate_ore(ship.id, method="wishing_well") is False
    assert ship.last_result == "unknown_method"
    # atomic: the depot never lost the batch
    assert sum(surface.stored_kg.values()) == pytest.approx(
        depot_before, abs=1e-9
    )


def test_unfunded_water_demand_refuses_no_water(typed_sim) -> None:
    """A wet method whose process-water demand exceeds the depot's free
    moisture: the honest no_water, the batch back in the depot."""
    sim, ship, surface, _unit, _mined, _mag = typed_sim
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    # grow the typed pile past what the fund can slurry: six more typed
    # bites double the provenanced mass while the fund stays what the two
    # wet parcels booked -- the demand 0.3 kg/kg crosses it
    more_xys = _cells_of(surface, "metal_ore", 200.0, 12)[6:]
    _attach(surface, *(
        _deposit(f"test#e{i:03d}", xy) for i, xy in enumerate(more_xys)
    ), *(
        _deposit(f"test#d{i:03d}", xy) for i, xy in enumerate(_mag)
    ))
    for xy in more_xys:
        _unit.x, _unit.y = xy
        _mine_once(surface, _unit, *xy)
    _unit.x, _unit.y = surface.landing_site
    ev2: list[dict] = []
    assert surface._start_unload(_unit, ev2) is True
    pile = sum(sum(t.values()) for t in surface.stored_parcel_dep_kg.values())
    assert pile * bf.METHOD_WATER_KG_PER_KG["magnetic"] > \
        surface.free_depot_water_kg()
    depot_before = sum(surface.stored_kg.values())
    assert sim.beneficiate_ore(ship.id, kg=pile) is False
    assert ship.last_result == "no_water"
    assert sum(surface.stored_kg.values()) == pytest.approx(
        depot_before, abs=1e-9
    )
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-9)


def test_busy_plant_refuses_plant_busy(typed_sim) -> None:
    """A zero-width power window: plant_busy, the draw refunded."""
    sim, ship, surface, _unit, _mined, _mag = typed_sim
    ship.chain_tick = sim.tick  # no elapsed time -> no budget
    depot_before = sum(surface.stored_kg.values())
    assert sim.beneficiate_ore(ship.id, kg=600.0) is False
    assert ship.last_result == "plant_busy"
    assert sum(surface.stored_kg.values()) == pytest.approx(
        depot_before, abs=1e-9
    )


def test_explicit_method_runs_its_own_route(typed_sim) -> None:
    """The EXPLICIT method parameter overrides the auto-pick and the plan
    follows it exactly (the 600 kg batch's own numbers, the water paid
    from the free fund); a method whose table has no magnetite (gravity)
    refuses carrier_not_amenable -- the honest applicability, never a
    universal route."""
    sim, ship, surface, _unit, _mined, _mag = typed_sim
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    water_before = surface.free_depot_water_kg()
    assert sim.beneficiate_ore(ship.id, method="magnetic", kg=600.0) is True
    dep_draw = getattr(surface, "_last_draw_dep", None) or {}
    carrier_rows = _rows_from_draw(surface, dep_draw, surface._typed_index)
    drawn_mass = sum(getattr(surface, "_last_draw", {}).values())
    assert drawn_mass == pytest.approx(600.0, rel=1e-9)
    plan = bf.beneficiation_plan(
        drawn_mass, carrier_rows, "magnetic", temp_c=surface.temperature_c
    )
    assert float(ship.chain_stocks["feedstock"]) == pytest.approx(
        plan.concentrate_kg, rel=1e-9
    )
    # the wet demand was paid from the free fund, exactly the plan's
    assert surface.free_depot_water_kg() == pytest.approx(
        water_before - plan.water_demand_kg, abs=1e-9
    )
    # gravity's table carries no magnetite: the honest refusal
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.beneficiate_ore(ship.id, method="gravity", kg=600.0) is False
    assert ship.last_result == "carrier_not_amenable"


# ---------------- Section 3: the parcel WATER CLASS books (TZ 62.10) --------


def test_water_class_books_ice_free_serpentine_structural(monkeypatch) -> None:
    """The class rows follow the carrier mineralogy through the ONE
    classify machine: an ice body's parcel books its water FREE (the
    T-gate classes it ice at the local temperature); a serpentine body's
    parcel books STRUCTURAL. Deterministic per cell."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    _sim, _ship, surface = _fresh_sim()
    surface.set_crust_water_wt(0.02)  # measured: the typed re-banding engages
    ice_xy = _cells_of(surface, "regolith", 1000.0, 2)
    serp_xy = (ice_xy[1][0], ice_xy[1][1])
    _attach(
        surface,
        _deposit(
            "test#ice", ice_xy[0], dtype="cryogenic",
            carriers=(("water_ice", 1.0),),
            ore_share=0.95, target_kind="h2o-free", target="H2O",
            volatile_free_wt=1.0, volatile_structural_wt=0.0,
        ),
        _deposit(
            "test#serp", serp_xy, dtype="hydrated",
            carriers=(("antigorite", 1.0),),
            ore_share=0.40, target_kind="h2o-structural", target="H2O",
            volatile_free_wt=0.0, volatile_structural_wt=0.13,
        ),
    )
    unit = surface.spawn_unit("rover-w")
    # the ICE body's parcel: the class rows are FREE (ice or liquid per
    # the T-gate -- never structural, never none)
    unit.x, unit.y = ice_xy[0]
    _mine_once(surface, unit, *ice_xy[0])
    tbl = surface._cart_water_class[unit.id]["regolith"]
    assert set(tbl) <= {"ice", "liquid"}
    assert sum(tbl.values()) > 0.0
    assert tbl.get("structural", 0.0) == pytest.approx(0.0, abs=1e-12)
    # the binary book agrees: the free water == the class rows' sum
    assert sum(tbl.values()) == pytest.approx(
        float(unit.cargo_water_kg["regolith"]), rel=1e-9
    )
    # the SERPENTINE body's parcel: the class rows are STRUCTURAL (a
    # fresh class table + a fresh cart-water book -- both accumulate per
    # kind across mines; the ice parcel's rows were pinned above)
    surface._cart_water_class.pop(unit.id, None)
    unit.cargo_water_kg.clear()
    unit.cargo_water_struct_kg.clear()
    unit.x, unit.y = serp_xy
    _mine_once(surface, unit, *serp_xy)
    tbl2 = surface._cart_water_class[unit.id]["regolith"]
    assert tbl2.get("structural", 0.0) > 0.0
    assert set(tbl2) == {"structural"}
    # the data-view equivalence: the class rows ARE the binary books'
    # split pushed through the ONE classify machine -- the structural
    # complement is exact, no second water machine anywhere
    from vnp_sim.engineering import refinery as _rf

    water_kg = float(unit.cargo_water_kg["regolith"])
    struct_kg = float(unit.cargo_water_struct_kg.get("regolith", 0.0))
    expected = _rf.classify_parcel_water(
        water_kg - struct_kg, struct_kg, surface.temperature_c
    )
    assert {c: v for c, v in tbl2.items() if v > 0.0} == \
        {c: v for c, v in expected.items() if v > 0.0}
    assert sum(tbl2.values()) == pytest.approx(water_kg, rel=1e-9)


def test_gates_closed_books_no_water_classes(monkeypatch) -> None:
    """The default path: a mined parcel books the historical B-1 water
    share but NO class rows and NO provenance (the books are gated data
    views; the default corpus is byte-identical)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    _sim, _ship, surface = _fresh_sim()
    surface.set_crust_water_wt(0.2)
    xy = _cells_of(surface, "regolith", 1000.0, 1)[0]
    unit = surface.spawn_unit("rover-x")
    unit.x, unit.y = xy
    _mine_once(surface, unit, *xy)
    assert unit.cargo_water_kg.get("regolith", 0.0) > 0.0
    assert surface._cart_water_class == {}
    assert surface._cart_parcel_dep == {}
    assert surface.stored_parcel_dep_kg == {}
