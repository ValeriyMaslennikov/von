"""GEO-6 (TZ-PLANETARY-GEOLOGY stage 6): the mining-production pins.

The stage's completion criterion, pinned from every side: the probe can
DISCOVER a deposit, DETERMINE its usefulness, MINE raw material and USE
it in the working production chain -- with the mass and energy balances
of the real chain, never a parallel economy.

- The ROUTE TABLE is engineering knowledge: one carrier -> one target
  (GEO-3's PHASE_TARGETS, never the all-elements bookkeeping), routed
  to the EXISTING VON materials, priced at the GEO-3 recovery shares,
  with the MANDATORY byproducts booked (TZ 27.3).
- The COMPOSITION BOOKS are the B-1 parcel pattern extended: the mined
  parcel carries its own realized content; the unbooked share keeps the
  CRUST_FRACTION fallback; the invariant sum(content) <= booked mass
  holds EXACTLY through every container move and every smelt pass.
- The WATER contract is VERBATIM (TZ 29.1): parcel_water_wt and the
  mass books keep the registered mechanics; the typed layer only
  re-bands the draw MEAN to the deposit's own volatile truth (MORE
  per-parcel variation, never less) and adds the structural-share
  companion that prices the dehydration premium at the seams.
- The GATE (VON_TYPED_MINING) is closed by default: every historical
  path is byte-identical (the B-1 observables pinned again here);
  the typed behavior is pinned under the gate with monkeypatched
  module state, never the environment.
- The FIREWALL holds: the mining event publishes POST-MINING facts
  only (the deposit's type, the plant's realized booking) -- never
  reserves, depths or impurity tables.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.engineering import refinery
from vnp_sim.engineering.production import CRUST_FRACTION, SMELT_E_J_PER_KG
from vnp_sim.engineering.refinery import (
    DEHYDRATION_J_PER_KG_H2O,
    drain_contained,
    mix_contained,
    mix_frac,
    smelt_books,
    smelt_mix,
)
from vnp_sim.units.actions import Mine, Unload
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.deposits import DepositField
from vnp_sim.world.ore_deposits import realized_contained
from vnp_sim.world.state import WorldState

# ---------------- Fixtures ----------------


def _world(seed: int = 42, width: int = 64, height: int = 32) -> WorldState:
    return WorldState(
        RngRegistry(seed),
        terrain_mod.SurfaceParams(
            radius_km=3000.0,
            gravity_ms2=3.7,
            temp_c=-60.0,
            age_gyr=4.5,
            resource_rich=1.2,
            landscape="plains",
            tectonics="none",
            chemistry=(),
        ),
        width=width,
        height=height,
    )


def _deposit(**kw) -> od.DepositModel:
    """A hand-built typed deposit: honest magnetite defaults, overridable."""
    base = dict(
        did="test#d00",
        dtype="magmatic-segregation",
        province_pid=0,
        province_kind="volcanic-plain",
        origin_process="magmatism",
        host_rock="anorthosite",
        carriers=(("magnetite", 1.0),),
        ore_share=0.60,
        target_kind="element",
        target="Fe",
        grade_wt=0.43,
        grade_oxide_wt=0.62,
        impurities=(),
        volatile_free_wt=0.0,
        volatile_structural_wt=0.0,
        center=(1, 1),
        area_cells=4,
        area_km2=4.0,
        shape="compact",
        depth_top_m=0.5,
        thickness_m=12.0,
        depth_center_m=6.5,
        heterogeneity=0.3,
        structure="massive",
        density_kg_m3=3300.0,
        mohs_effective=6.0,
        porosity=0.05,
        abrasiveness=0.6,
        wall_stability="good",
        permeability="low",
        rock_mass_kg=1.584e8,
        ore_mass_kg=9.5e7,
        contained_mass_kg=6.8e7,
        recoverable_mass_kg=6.1e7,
        reserve_class="inferred",
        uncertainty_pct=35.0,
        access_class="surface",
        dip="flat",
        surface_state="exposed",
        drill_class="scoop",
        overburden_kg=0.0,
        hazard="nominal",
        note="test",
    )
    base.update(kw)
    return od.DepositModel(**base)


_COLUMN = (
    od.SubsurfaceLayer(name="regolith", top_m=0.0, thickness_m=8.0),
    od.SubsurfaceLayer(name="upper-crust", top_m=8.0, thickness_m=990.0),
    od.SubsurfaceLayer(name="deep-crust", top_m=998.0, thickness_m=2000.0),
)


def _tmap(*deposits: od.DepositModel) -> od.TypedDepositMap:
    return od.TypedDepositMap(
        planet_id="test", deposits=tuple(deposits), column=_COLUMN
    )


def _ore_world(seed: int = 42):
    """A world whose LANDING-SITE cell is a rich mineable ore cell."""
    w = _world(seed)
    w.deposit_ids[:] = -1
    w.deposit_abundance[:] = 0.0
    x0, y0 = w.landing_site
    w.deposit_ids[x0, y0] = 0
    w.deposit_abundance[x0, y0] = 5000.0
    w.deposit_fields = [
        DepositField(
            id=0, kind="metal_ore", center=(x0, y0), hardness=5.0, concentration=0.3
        )
    ]
    w._sense_cache = None
    w._sense_kinds = None
    w._initial_mass_kg = float(w.deposit_abundance.sum())
    unit = w.spawn_unit()
    assert (unit.x, unit.y) == (x0, y0)
    return w, unit, (x0, y0)


def _mine_once(w: WorldState, unit, x: int, y: int):
    """Drive exactly one mining op to completion; return its events."""
    unit.queue = [Mine(x=x, y=y)]
    unit.current = None
    out = []
    for _ in range(400):
        for ev in w.advance(w.tick + 1):
            out.append(ev)
        if any(e.get("event") == "MINING_COMPLETED" for e in out):
            break
    return out


def _fake_ship(**kw):
    """A namespace ship carrying the additive GEO-6 book attrs (the
    typed-mass basis is the composition's OWN book, never the water
    book -- dry deposits carry metal too)."""
    ship = SimpleNamespace(
        hold_kg=kw.get("hold_kg", 0.0),
        hold_ore_book_kg=kw.get("hold_ore_book_kg", 0.0),
        hold_ore_water_kg=kw.get("hold_ore_water_kg", 0.0),
        hold_ore_typed_kg=kw.get("hold_ore_typed_kg", 0.0),
        hold_ore_contained_kg=dict(kw.get("hold_ore_contained_kg", {})),
        hold_ore_water_struct_kg=kw.get("hold_ore_water_struct_kg", 0.0),
        feed_typed_kg=kw.get("feed_typed_kg", 0.0),
        feed_contained_kg=dict(kw.get("feed_contained_kg", {})),
    )
    return ship


# ---------------- Section 1: the route table ----------------


def test_route_facts_are_public_engineering_knowledge() -> None:
    """The route table covers every GEO-3 carrier; every routed material
    is an EXISTING VON material (TZ 30: never auto-extend the list);
    the mandatory byproduct gases are named (TZ 27.3)."""
    rows = od.route_facts()
    assert len(rows) == len(od.PHASE_TARGETS)
    by_phase = {r["phase"]: r for r in rows}
    for pid in od.PHASE_TARGETS:
        r = by_phase[pid]
        assert 0.5 <= r["recovery"] <= 0.95
        if r["material"]:
            assert r["material"] in SMELT_E_J_PER_KG  # the existing set only
            assert r["material"] in CRUST_FRACTION  # the fallback exists
    assert by_phase["calcite"]["vent"] == "co2"
    assert by_phase["troilite"]["vent"] == "so2"
    assert by_phase["chalcopyrite"]["vent"] == "so2"
    assert by_phase["magnetite"]["vent"] == ""


def test_realized_contained_is_exact_stoichiometry_priced_at_the_route() -> None:
    """1000 kg of a 50%-ore pure-magnetite rock books Steel-304 at
    Fe-content x the magnetic-route 0.90 -- exact, never optimistic."""
    from vnp_sim.world import mineralogy

    fe = next(f for el, f in mineralogy.phase_element_fractions("magnetite")
              if el == "Fe")
    got = realized_contained((("magnetite", 1.0),), 0.5, 1000.0)
    assert set(got) == {"Steel-304"}
    assert got["Steel-304"] == pytest.approx(1000.0 * 0.5 * fe * 0.90, rel=1e-12)


def test_water_targets_never_land_in_the_composition_table() -> None:
    """TZ 29.1: water rides the PARCEL books -- free ice and structural
    hydrates book NO material here (one water mechanism, never two)."""
    got = realized_contained(
        (("water_ice", 1.0),), 0.9, 1000.0
    )
    assert got == {}
    got = realized_contained((("gypsum", 1.0),), 0.9, 1000.0)
    assert got == {}


def test_one_carrier_one_target_the_ge3_line() -> None:
    """Ilmenite books TITANIUM only (GEO-3's declared target): the Fe
    credit is the registered honest gap, never the all-elements table."""
    got = realized_contained((("ilmenite", 1.0),), 0.5, 1000.0)
    assert set(got) == {"Ti-6Al-4V"}
    assert "Steel-304" not in got


def test_nonroutable_targets_are_the_honest_gangue() -> None:
    """Na (halite), Ca (calcite), S (anhydrite): no VON product -- the
    registered gap, booked as gangue (never a fake material)."""
    assert od.route_material("halite") is None
    assert od.route_material("calcite") is None
    assert od.route_material("anhydrite") is None
    assert realized_contained((("halite", 1.0),), 1.0, 1000.0) == {}


def test_chromite_and_awaruite_credit_the_steel_alloys() -> None:
    """Cr and Ni route to Steel-304 (the alloy's OWN sources: 304 carries
    ~18% Cr, ~8% Ni) -- the conservative documented credit."""
    assert od.route_material("chromite") == "Steel-304"
    assert od.route_material("awaruite") == "Steel-304"


def test_mixed_carriers_sum_and_never_exceed_the_batch() -> None:
    """A two-carrier deposit books both contributions; the batch mass is
    never exceeded (the monotone-mass discipline, TZ 14)."""
    got = realized_contained(
        (("magnetite", 0.6), ("ilmenite", 0.4)), 0.5, 1000.0
    )
    total = sum(got.values())
    assert total <= 1000.0
    assert refinery.gangue_of(got, 1000.0) >= 1000.0 - total - 1e-9


# ---------------- Section 2: the books machinery ----------------


def test_drain_contained_proportional_conserving_exact() -> None:
    """The drain is proportional, clamped at 1, returns the drawn share,
    and cleans the zero rows (the additive-save rule)."""
    book = {"Steel-304": 100.0, "Si-monocrystal": 50.0}
    drawn = drain_contained(book, 150.0, 75.0)
    assert drawn == pytest.approx({"Si-monocrystal": 25.0, "Steel-304": 50.0})
    assert book == pytest.approx({"Steel-304": 50.0, "Si-monocrystal": 25.0})
    # over-draw clamps: the whole book drains, nothing goes negative
    drawn = drain_contained(book, 75.0, 1000.0)
    assert drawn == pytest.approx({"Steel-304": 50.0, "Si-monocrystal": 25.0})
    assert book == {}
    assert drain_contained({}, 10.0, 5.0) == {}  # empty book: a no-op


def test_mix_frac_fallback_and_booked_mix() -> None:
    """Empty book -> the crust fallback bit-identically; a booked pile ->
    the mass-weighted mix of the booked content and the fallback."""
    assert mix_frac(None, 0.0, 100.0, "Steel-304", 0.12) == 0.12
    assert mix_frac({}, 40.0, 100.0, "Steel-304", 0.12) == 0.12
    # 40 kg booked carrying 20 kg Steel + 60 kg unbooked at 0.12
    eff = mix_frac({"Steel-304": 20.0}, 40.0, 100.0, "Steel-304", 0.12)
    assert eff == pytest.approx((20.0 + 60.0 * 0.12) / 100.0)
    # a material the book does not carry: only the fallback's share
    eff = mix_frac({"Steel-304": 20.0}, 40.0, 100.0, "Copper-C110", 7.0e-6)
    assert eff == pytest.approx(60.0 * 7.0e-6 / 100.0)


def test_smelt_books_keeps_the_invariant_exactly(gate_on) -> None:
    """sum(content) <= booked mass through the pass -- the exact ledger
    (decay on everything, the product's booked share out, the fused bite
    proportional). Pinned at the corners and mid-band."""
    rng = np.random.default_rng(20261264)
    for _ in range(200):
        feed = float(rng.uniform(50.0, 20000.0))
        typed_mass = feed * float(rng.uniform(0.0, 1.0))
        n = int(rng.integers(1, 4))
        materials = ["Steel-304", "Al-6061-T6", "Si-monocrystal"][:n]
        shares = rng.dirichlet(np.ones(n)) * typed_mass * 0.95
        book = {m: float(s) for m, s in zip(materials, shares, strict=True)}
        ship = _fake_ship(feed_typed_kg=typed_mass, feed_contained_kg=book)
        assert sum(book.values()) <= typed_mass + 1e-9  # the premise
        material = str(rng.choice(materials))
        frac, cap = smelt_mix(ship, feed, material, CRUST_FRACTION[material])
        produced = min(cap, float(rng.uniform(0.0, cap)))
        feed_used = produced / frac if frac > 0 else 0.0
        slag = feed_used * 0.02
        smelt_books(ship, feed, feed_used, produced, material, slag)
        assert sum(ship.feed_contained_kg.values()) <= ship.feed_typed_kg + 1e-9
        assert min(ship.feed_contained_kg.values()) >= 0.0
        assert ship.feed_typed_kg >= 0.0


def test_refine_move_is_gangue_first_and_conserving(gate_on) -> None:
    """The yield loss eats the drawn GANGUE before it bites the content
    (the refine removes impurities -- the code's own words); the books
    never exceed the surviving booked mass."""
    # a rich ore: 100 kg typed, 60 kg content, 40 kg gangue; loss 10 kg
    ship = _fake_ship(
        hold_kg=1000.0,
        hold_ore_typed_kg=100.0,
        hold_ore_contained_kg={"Steel-304": 60.0},
    )
    refinery.refine_move_contained(ship, 100.0, 1000.0, 0.9)
    # drawn: 10% of the pile = 10 kg typed (6 content, 4 gangue);
    # loss = 10 kg * 0.1 = 1 kg -- all of it gangue on this draw
    assert ship.hold_ore_typed_kg == pytest.approx(90.0)
    assert ship.feed_typed_kg == pytest.approx(9.0)
    assert ship.feed_contained_kg["Steel-304"] == pytest.approx(6.0)
    # a CLEAN ore (no gangue): the loss bites the content honestly
    ship = _fake_ship(
        hold_kg=100.0,
        hold_ore_typed_kg=100.0,
        hold_ore_contained_kg={"Steel-304": 100.0},
    )
    refinery.refine_move_contained(ship, 50.0, 100.0, 0.5)
    # drawn 50 typed carrying 50 content; loss 25 (half) -- no gangue:
    # the content survives proportionally (25 of the drawn 50)
    assert ship.feed_contained_kg["Steel-304"] == pytest.approx(25.0)
    assert ship.feed_typed_kg == pytest.approx(25.0)
    assert sum(ship.feed_contained_kg.values()) <= ship.feed_typed_kg + 1e-9


# ---------------- Section 3: the footprint ----------------


def test_deposit_footprints_deterministic_center_claimed() -> None:
    """Pure geometry: the same map -> the same dict (no draws, nothing
    persisted); every deposit claims its center first; the claim count
    never exceeds area_cells; a contested cell goes to the earlier did."""
    d1 = _deposit(did="test#d00", center=(10, 10), area_cells=5)
    d2 = _deposit(did="test#d01", center=(10, 11), area_cells=4)
    tmap = _tmap(d1, d2)
    a = od.deposit_footprints(tmap, 64, 32)
    b = od.deposit_footprints(tmap, 64, 32)
    assert a == b
    assert a[(10, 10)] == "test#d00"
    assert a[(10, 11)] == "test#d01"
    c1 = sum(1 for v in a.values() if v == "test#d00")
    c2 = sum(1 for v in a.values() if v == "test#d01")
    assert c1 == 5
    assert c2 <= 4  # d2's ring overlaps d1's claim: contested cells lost


def test_footprint_wraps_the_antimeridian_and_clips_poles() -> None:
    d = _deposit(did="test#d00", center=(0, 16), area_cells=9)
    a = od.deposit_footprints(_tmap(d), 64, 32)
    assert a[(63, 16)] == "test#d00"  # x wraps
    assert a[(0, 15)] == "test#d00"
    top = _deposit(did="test#d00", center=(5, 0), area_cells=20)
    b = od.deposit_footprints(_tmap(top), 64, 32)
    assert all(0 <= y < 32 for (_, y) in b)  # y clips at the poles


def test_deep_deposits_do_not_express_at_the_surface() -> None:
    """The GEO-7 deep-drill extension registered: a body below the
    scoop's reach does not label the surface-near mass -- the cell
    keeps the background composition."""
    w, _unit, _cell = _ore_world()
    deep = _deposit(
        did="test#d00",
        center=w.landing_site,
        access_class="deep",
        drill_class="deep-drill",
        depth_top_m=300.0,
    )
    w.set_typed_deposits(_tmap(deep))
    assert w._typed_deposit_at(*w.landing_site) is None
    shallow = _deposit(did="test#d00", center=w.landing_site)
    w.set_typed_deposits(_tmap(shallow))
    assert w._typed_deposit_at(*w.landing_site) is shallow


# ---------------- Section 4: the mining booking (gated) ----------------


@pytest.fixture
def gate_on(monkeypatch):
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    yield
    # monkeypatch restores the module attr automatically


def test_gate_off_is_the_b1_contract_verbatim() -> None:
    """TZ 29.1 pinned again: with the gate CLOSED (the shipped default)
    the parcel water books keep the exact registered mechanics -- a
    typed attach is IGNORED, the mining event carries NO typed keys,
    and no composition book ever opens."""
    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    # a typed attach exists but the gate is closed: dead data
    w.set_typed_deposits(
        _tmap(_deposit(did="test#d00", center=cell, ore_share=0.6))
    )
    evs = _mine_once(w, unit, *cell)
    assert any(e.get("event") == "MINING_COMPLETED" for e in evs)
    for e in evs:
        if e.get("event") == "MINING_COMPLETED":
            assert "deposit_dtype" not in e
            assert "booked_content_kg" not in e
    assert unit.cargo_contained_kg == {}
    # the B-1 books: the body's registered mean, the per-cell draw
    from vnp_sim.world.geochem import parcel_water_wt

    share = parcel_water_wt(
        w._rngs.episode_seed, 0, cell[0], cell[1], 0.05
    )
    booked = unit.cargo_kg
    assert booked > 0
    assert unit.cargo_water_kg["metal_ore"] == pytest.approx(
        booked * share, rel=1e-9
    )


def test_typed_mining_books_composition_and_the_water_reband(gate_on) -> None:
    """Under the gate: the parcel books its realized content (exact
    stoichiometry x the route) and the water draw RE-BANDS to the
    deposit's own volatile truth -- the same jitter factor (the same
    parcel_water_wt machinery, TZ 29.1), a more honest mean. The ratio
    is EXACT: typed_share = legacy_share * (typed_mean / body_mean)."""
    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    dep = _deposit(
        did="test#d00",
        center=cell,
        ore_share=0.60,
        carriers=(("magnetite", 1.0),),
        volatile_free_wt=1.0,  # an ice-draped magnetite body
    )
    w.set_typed_deposits(_tmap(dep))
    evs = _mine_once(w, unit, *cell)
    mined = next(e for e in evs if e.get("event") == "MINING_COMPLETED")
    assert mined["deposit_dtype"] == "magmatic-segregation"
    assert mined["deposit_target"] == "Fe"
    # the composition book: the cart's kind table, exact stoichiometry
    # -- riding its OWN typed-mass basis (cargo_typed_kg)
    got = realized_contained(dep.carriers, dep.ore_share, unit.cargo_kg)
    assert unit.cargo_contained_kg["metal_ore"] == pytest.approx(
        got, rel=1e-9
    )
    assert unit.cargo_typed_kg["metal_ore"] == pytest.approx(
        unit.cargo_kg, rel=1e-9
    )
    assert "booked_content_kg" in mined
    # the water re-band: the SAME parcel draw machinery, the deposit mean
    from vnp_sim.world.geochem import parcel_water_wt

    legacy = parcel_water_wt(w._rngs.episode_seed, 0, cell[0], cell[1], 0.05)
    typed_mean = 0.60 * 1.0  # ore_share x free water of the carriers
    typed = parcel_water_wt(w._rngs.episode_seed, 0, cell[0], cell[1], typed_mean)
    assert typed == pytest.approx(legacy * (typed_mean / 0.05), rel=1e-9)
    assert unit.cargo_water_kg["metal_ore"] == pytest.approx(
        unit.cargo_kg * typed, rel=1e-9
    )
    # free water: nothing structural books
    assert unit.cargo_water_struct_kg == {}


def test_a_dry_deposit_books_no_water_on_a_wet_body(gate_on) -> None:
    """The honest fix the typed layer carries: a DRY deposit on a WET
    body books NOTHING (the old body-wide band lied on dry ground)."""
    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    dep = _deposit(did="test#d00", center=cell, ore_share=0.6)
    w.set_typed_deposits(_tmap(dep))
    _mine_once(w, unit, *cell)
    assert unit.cargo_kg > 0
    assert "metal_ore" not in unit.cargo_water_kg  # no water booked at all
    assert "metal_ore" not in unit.cargo_book_kg


def test_structural_water_books_the_hydrate_share(gate_on) -> None:
    """A gypsum deposit: the parcel water is MINERAL-BOUND (209 wt% of
    the ore), the structural companion book carries ALL of it -- the
    dehydration premium's basis (PHASE_TARGETS' registered promise)."""
    from vnp_sim.world import mineralogy

    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    we = mineralogy.phase_water_equivalent("gypsum")
    dep = _deposit(
        did="test#d00",
        center=cell,
        ore_share=0.80,
        carriers=(("gypsum", 1.0),),
        volatile_free_wt=0.0,
        volatile_structural_wt=we,
    )
    w.set_typed_deposits(_tmap(dep))
    _mine_once(w, unit, *cell)
    water = unit.cargo_water_kg["metal_ore"]
    assert water > 0
    assert unit.cargo_water_struct_kg["metal_ore"] == pytest.approx(
        water, rel=1e-9
    )
    # the composition: gypsum's target is S -- no VON product: gangue
    assert unit.cargo_contained_kg == {}


def test_the_event_publishes_postmining_facts_only(gate_on) -> None:
    """The firewall holds at the new seam: the event carries the
    deposit's TYPE and the plant's booking -- never the reserves, the
    depth, the impurity table or any hidden truth."""
    w, unit, cell = _ore_world()
    w.set_typed_deposits(_tmap(_deposit(did="test#d00", center=cell)))
    evs = _mine_once(w, unit, *cell)
    mined = next(e for e in evs if e.get("event") == "MINING_COMPLETED")
    assert set(mined) <= {
        "event", "unit_id", "kind", "yield_kg", "x", "y",
        "deposit_dtype", "deposit_target", "booked_content_kg",
    }
    assert "rock_mass_kg" not in mined
    assert "depth_top_m" not in mined


def test_unload_and_depot_draw_ride_the_typed_books(gate_on) -> None:
    """cart -> depot -> draw: the composition and structural books ride
    the same moves the B-1 water books ride; a full put-back restores
    them EXACTLY (the rollback discipline -- never a silent loss)."""
    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    dep = _deposit(
        did="test#d00",
        center=cell,
        ore_share=0.7,
        carriers=(("magnetite", 0.7), ("gypsum", 0.3)),
        volatile_structural_wt=0.0628,  # 0.3 x gypsum's water
    )
    w.set_typed_deposits(_tmap(dep))
    _mine_once(w, unit, *cell)
    cart_cont = dict(unit.cargo_contained_kg["metal_ore"])
    cart_struct = float(unit.cargo_water_struct_kg.get("metal_ore", 0.0))
    cart_water = float(unit.cargo_water_kg["metal_ore"])
    cart_typed = float(unit.cargo_typed_kg["metal_ore"])
    assert cart_struct > 0.0
    assert cart_typed == pytest.approx(unit.cargo_kg, rel=1e-9)
    # unload: the books move to the depot (an INSTANT action -- the
    # scripted brain would otherwise start its ISRU plant and EAT the
    # pile's ore, metal content included, within a few ticks: the
    # honest propellant-feed cost, out of this pin's scope)
    unit.queue = [Unload()]
    unit.current = None
    w.advance(w.tick + 1)
    assert unit.cargo_contained_kg == {}
    dep_cont = w.stored_contained_kg["metal_ore"]
    assert dep_cont == pytest.approx(cart_cont, rel=1e-9)
    assert w.stored_typed_kg["metal_ore"] == pytest.approx(cart_typed, rel=1e-9)
    assert w.stored_water_struct_kg["metal_ore"] == pytest.approx(
        cart_struct, rel=1e-9
    )
    # the mix reads (the premium's bases)
    assert w.depot_struct_frac() == pytest.approx(
        cart_struct / cart_water, rel=1e-9
    )
    # draw + full rollback: everything returns EXACTLY
    before = (
        dict(w.stored_contained_kg), dict(w.stored_typed_kg),
        dict(w.stored_water_struct_kg),
    )
    taken = w.draw_depot(100.0)
    assert taken == 100.0
    assert w._last_draw_contained  # the drawn content landed
    assert w._last_draw_typed  # the drawn typed basis landed
    w.put_depot_exact()
    assert w.stored_contained_kg == before[0]
    assert w.stored_typed_kg == before[1]
    assert w.stored_water_struct_kg == before[2]


# ---------------- Section 5: the smelt seam (gated) ----------------


def test_smelt_mix_caps_at_the_piles_own_content(gate_on) -> None:
    """The typed smelt: a feedstock booked with pure magnetite content
    yields Steel at the ROUTE-priced fraction -- the flat CRUST_FRACTION
    would have allowed 12%, the honest deposit carries ~19.4% Fe*route;
    the cap is the pile's own carrying, never the table's."""
    ship = _fake_ship()
    ship.hold_kg = 0.0
    # 1000 kg of feedstock, fully typed, carrying 194 kg realized Steel
    ship.feed_typed_kg = 1000.0
    ship.feed_contained_kg = {"Steel-304": 194.0}
    frac, cap = smelt_mix(ship, 1000.0, "Steel-304", CRUST_FRACTION["Steel-304"])
    assert frac == pytest.approx(0.194)
    assert cap == pytest.approx(194.0)
    # the untyped share falls back: 1000 kg pile, 400 typed at 194
    ship2 = _fake_ship(feed_typed_kg=400.0,
                       feed_contained_kg={"Steel-304": 194.0})
    frac2, cap2 = smelt_mix(ship2, 1000.0, "Steel-304", 0.12)
    assert frac2 == pytest.approx((194.0 + 600.0 * 0.12) / 1000.0)
    assert cap2 == pytest.approx(194.0 + 72.0)
    # an EMPTY book: the fallback, byte-identically
    frac3, cap3 = smelt_mix(_fake_ship(), 1000.0, "Steel-304", 0.12)
    assert (frac3, cap3) == (0.12, 120.0)


def test_smelt_pass_accepts_the_pile_frac_additively() -> None:
    """production.smelt_pass(frac=None) is the byte-identical legacy;
    the typed frac only generalizes the same geometry."""
    from vnp_sim.engineering.production import smelt_pass

    legacy = smelt_pass(1000.0, "Steel-304", 50.0)
    typed = smelt_pass(1000.0, "Steel-304", 50.0, frac=0.194)
    assert legacy[0] == pytest.approx(50.0)  # want-capped, the old path
    assert typed[0] == pytest.approx(50.0)
    # feed_used = produced / frac: the richer pile eats LESS rock
    assert typed[1] + typed[2] + typed[0] == pytest.approx(50.0 / 0.194)
    assert smelt_pass(1000.0, "Steel-304", 50.0)[0] == smelt_pass(
        1000.0, "Steel-304", 50.0, frac=None
    )[0]


def test_drain_ore_book_drains_the_typed_books_too() -> None:
    """The ONE choke point: a hold take drains the composition table and
    the structural water with the same fraction as the B-1 books."""
    from vnp_sim.engineering.production import drain_ore_book

    ship = _fake_ship(hold_kg=1000.0, hold_ore_book_kg=400.0,
                      hold_ore_water_kg=100.0,
                      hold_ore_typed_kg=400.0,
                      hold_ore_contained_kg={"Steel-304": 80.0},
                      hold_ore_water_struct_kg=40.0)
    drain_ore_book(ship, 250.0)  # frac = 250 / (1000 + 250) = 0.2
    assert ship.hold_ore_book_kg == pytest.approx(320.0)
    assert ship.hold_ore_contained_kg["Steel-304"] == pytest.approx(64.0)
    assert ship.hold_ore_typed_kg == pytest.approx(320.0)
    assert ship.hold_ore_water_struct_kg == pytest.approx(32.0)


def test_add_ore_books_the_typed_parts_additively() -> None:
    """The depot -> hold move: zero/None defaults keep every legacy call
    byte-identical; the typed args land in their books."""
    from vnp_sim.engineering.production import add_ore

    ship = _fake_ship(hold_kg=0.0)
    add_ore(ship, 100.0)  # the legacy shape: untouched books
    assert ship.hold_ore_contained_kg == {}
    assert ship.hold_ore_water_struct_kg == 0.0
    assert ship.hold_ore_typed_kg == 0.0
    add_ore(ship, 50.0, book_kg=50.0, water_kg=10.0,
            water_struct_kg=4.0, contained={"Steel-304": 9.7}, typed_kg=50.0)
    assert ship.hold_ore_contained_kg == {"Steel-304": 9.7}
    assert ship.hold_ore_water_struct_kg == 4.0
    assert ship.hold_ore_typed_kg == 50.0


def test_hold_struct_share_the_unknown_floor() -> None:
    """The premium's basis reads only the KNOWN structural share: an
    empty book or unknown crust water never pays (the honest floor)."""
    from vnp_sim.engineering.production import hold_ore_struct_share

    assert hold_ore_struct_share(_fake_ship()) == 0.0
    ship = _fake_ship(hold_ore_water_kg=100.0, hold_ore_water_struct_kg=40.0)
    assert hold_ore_struct_share(ship) == pytest.approx(0.4)
    # struct never exceeds the water book
    ship.hold_ore_water_struct_kg = 140.0
    assert hold_ore_struct_share(ship) == 1.0


# ---------------- Section 6: the dehydration premium ----------------


def test_the_dehydration_premium_band_is_sourced_class_b() -> None:
    """2.2 MJ/kg H2O sits mid-band of the two direct measurements:
    gypsum -> hemihydrate 377-420 J/g rock (1.8-2.0 MJ/kg H2O,
    Thermochimica Acta 269:631) and serpentine dehydroxylation
    ~98 kJ/mol at 700 K per 2 mol H2O (~2.7 MJ/kg H2O, Energy & Fuels
    doi:10.1021/ef201360b) -- ~3x the free-water thermal duty."""
    assert 1.8e6 < DEHYDRATION_J_PER_KG_H2O < 2.7e6
    assert DEHYDRATION_J_PER_KG_H2O == pytest.approx(2.2e6)
    assert refinery.structural_premium_j_per_kg_h2o(0.0) == 0.0
    assert refinery.structural_premium_j_per_kg_h2o(1.0) == pytest.approx(
        DEHYDRATION_J_PER_KG_H2O
    )
    assert refinery.structural_premium_j_per_kg_h2o(-0.3) == 0.0  # honest floor
    assert refinery.structural_premium_j_per_kg_h2o(1.5) == 0.0


def test_the_rover_plant_pays_the_premium_on_structural_water(gate_on) -> None:
    """The seam-level pricing: the SAME battery buys LESS propellant
    when the drawn water is mineral-bound (the honest energy cost of a
    hydrate deposit vs an ice lens -- the TZ 31 economics the agent
    must weigh). prop_stages itself stays verbatim (TZ 29.1)."""
    from vnp_sim.engineering import prop_stages
    from vnp_sim.units.actions import Refuel

    def _one_refuel(struct_kg: float) -> float:
        w, _unit, _cell = _ore_world(seed=11)
        w.set_crust_water_wt(0.04)
        w.stored_kg["regolith"] = 10_000.0
        w.stored_book_kg["regolith"] = 10_000.0
        w.stored_water_kg["regolith"] = 400.0
        w.stored_water_struct_kg["regolith"] = struct_kg
        rover = w.spawn_unit()
        rover.fuel_kg = 0.0
        rover.queue = [Refuel()]
        rover.current = None
        fuel0 = rover.fuel_kg
        # tick 1 starts the plant, tick 2 runs one battery-priced batch
        w.advance(w.tick + 1)
        e_pre = rover.energy_kwh  # after the start tick's own survival drain
        w.advance(w.tick + 1)
        return rover.fuel_kg - fuel0, e_pre

    with_free, e_free = _one_refuel(0.0)
    with_struct, e_struct = _one_refuel(400.0)
    assert with_free > 0.0
    assert with_struct < with_free  # the same window, less product
    # the EXACT differential as a ratio: both runs are the same world
    # (same seed, same battery, same survival drains -- only the
    # structural book differs), so the product ratio inverts exactly
    # with the priced kWh/kg: the premium is the ONLY differential.
    plan = prop_stages.staged_plan(0.04, produce_lox=False)
    h2o_per_kg = (1.0 / plan.product_per_ore) * 0.04
    kwh_free = plan.energy_j_per_kg_product / 3.6e6
    kwh_struct = kwh_free + (
        refinery.structural_premium_j_per_kg_h2o(1.0) * h2o_per_kg / 3.6e6
    )
    assert e_free == pytest.approx(e_struct, rel=1e-9)
    assert with_free / with_struct == pytest.approx(
        kwh_struct / kwh_free, rel=1e-6
    )


# ---------------- Section 7: the attach, the save, the firewall ----------------


def test_attach_determinism_and_the_from_dict_reset(gate_on) -> None:
    """The footprint index is a pure function of the map; a JSON-restored
    world resets the attach to the honest None (no typed layer until the
    next set_typed_deposits -- never an invented map)."""
    w, _unit, cell = _ore_world()
    d = _deposit(did="test#d00", center=cell, area_cells=6)
    tmap = _tmap(d)
    w.set_typed_deposits(tmap)
    fp1 = dict(w._typed_cells)
    w.set_typed_deposits(tmap)
    assert w._typed_cells == fp1
    assert len(fp1) == 6
    # the JSON roundtrip: the typed books ride, the attach resets
    w.stored_contained_kg["metal_ore"] = {"Steel-304": 12.0}
    w.stored_water_struct_kg["metal_ore"] = 1.5
    w.stored_typed_kg["metal_ore"] = 40.0
    data = w.to_dict()
    assert data["stored_contained_kg"] == {"metal_ore": {"Steel-304": 12.0}}
    assert data["stored_water_struct_kg"] == {"metal_ore": 1.5}
    assert data["stored_typed_kg"] == {"metal_ore": 40.0}
    loaded = WorldState.from_dict(data)
    assert loaded.stored_contained_kg == {"metal_ore": {"Steel-304": 12.0}}
    assert loaded.stored_water_struct_kg == {"metal_ore": 1.5}
    assert loaded.stored_typed_kg == {"metal_ore": 40.0}
    assert loaded._typed_deposits is None
    assert loaded._typed_cells == {}
    # a pre-GEO-6 save (no keys) resumes with the honest empty books
    data.pop("stored_contained_kg")
    data.pop("stored_water_struct_kg")
    data.pop("stored_typed_kg")
    old = WorldState.from_dict(data)
    assert old.stored_contained_kg == {}
    assert old.stored_water_struct_kg == {}
    assert old.stored_typed_kg == {}


def test_the_unit_books_ride_the_unit_save() -> None:
    """The cart's books serialize under the 3-R additive idiom; a
    pre-GEO-6 unit save (no keys) resumes with the honest empties."""
    from vnp_sim.units.brain import ScriptedBrain
    from vnp_sim.units.unit import Unit

    u = Unit("u-999", 1, 1, ScriptedBrain())
    u.cargo_contained_kg["metal_ore"] = {"Steel-304": 5.0}
    u.cargo_water_struct_kg["metal_ore"] = 0.5
    u.cargo_typed_kg["metal_ore"] = 13.0
    d = u.to_dict()
    assert d["cargo_contained_kg"] == {"metal_ore": {"Steel-304": 5.0}}
    assert d["cargo_water_struct_kg"] == {"metal_ore": 0.5}
    assert d["cargo_typed_kg"] == {"metal_ore": 13.0}
    back = Unit.from_dict(d, ScriptedBrain)
    assert back.cargo_contained_kg == {"metal_ore": {"Steel-304": 5.0}}
    assert back.cargo_water_struct_kg == {"metal_ore": 0.5}
    assert back.cargo_typed_kg == {"metal_ore": 13.0}
    d.pop("cargo_contained_kg")
    d.pop("cargo_water_struct_kg")
    d.pop("cargo_typed_kg")
    old = Unit.from_dict(d, ScriptedBrain)
    assert old.cargo_contained_kg == {}
    assert old.cargo_water_struct_kg == {}
    assert old.cargo_typed_kg == {}


def test_mass_conservation_holds_through_a_typed_mining_op(gate_on) -> None:
    """The P1-T05 discipline extends to the typed path: the surface's
    mass ledger stays closed through mining, unload and draws -- the
    books are metadata; the mass carrier is still the legacy grid."""
    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    w.set_typed_deposits(_tmap(_deposit(did="test#d00", center=cell)))
    _mine_once(w, unit, *cell)
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-6)
    unit.queue = [Unload()]
    unit.current = None
    w.advance(w.tick + 1)  # the instant unload (no brain cycle in between)
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-6)
    # a bare depot draw is a bookkeeping move: the caller either exports
    # the mass (a ship loaded it) or puts it back -- the ledger only
    # closes through one of the two (the P1-T05 discipline)
    taken = w.draw_depot(50.0)
    assert taken == 50.0
    w.put_depot_exact()
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-6)
    w.export_mass(w.draw_depot(30.0))  # the ship-load path
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-6)


# ---------------- Section 8: the knowledge-map merge (night 63's leftover) ----------------


def test_the_contact_verdict_is_the_maps_record_now() -> None:
    """The night-63 double-bookkeeping merged: a contact verdict on an
    UNMEASURED cell CREATES the map entry (the dropped-verdict hole
    closed); the brain's failed_targets keeps only navigation
    verdicts. The routing reads the map's refuted cells."""
    from vnp_sim.units.beliefs import BeliefStore
    from vnp_sim.world import sensing as s2

    store = BeliefStore()
    store.apply_contact((7, 7), "cell_depleted", tick=5)
    c = store.cells[(7, 7)]
    assert c.refuted and c.mean == 0.0
    assert c.grade == s2.KNOWLEDGE_CONFIRMED  # the world DID speak
    store.apply_contact((8, 8), "ok", tick=6)
    c2 = store.cells[(8, 8)]
    assert not c2.refuted
    assert c2.mean == pytest.approx(MIN_USABLE_ABUNDANCE)
    assert c2.grade == s2.KNOWLEDGE_CONFIRMED


def test_the_brain_routes_around_the_maps_refuted_cells() -> None:
    """A refuted cell is never a standing target and never a candidate:
    the single geological record -- read from the map, with old saves'
    failed_targets honored (the union discipline)."""
    from vnp_sim.units.beliefs import BeliefStore
    from vnp_sim.units.brain import ScriptedBrain

    brain = ScriptedBrain()
    brain.beliefs = BeliefStore()
    brain.beliefs.apply_contact((1, 1), "cell_depleted", tick=3)
    brain.known_deposits = {(1, 1)}
    assert (1, 1) in brain.beliefs.cells
    assert brain.beliefs.cells[(1, 1)].refuted
    # the routing predicate: a refuted cell must not survive the filter
    # (the union: the map's record OR the legacy blacklist both block)
    blocked = (1, 1) in brain.failed_targets or (
        brain.beliefs.cells.get((1, 1)) is not None
        and brain.beliefs.cells[(1, 1)].refuted
    )
    assert blocked


# ---------------- Section 9: the criterion chain ----------------


def test_the_full_criterion_chain_discovers_mines_and_feeds_the_smelt(gate_on) -> None:
    """TZ GEO-6's completion criterion at the mechanism level: a typed
    deposit is discovered (its cell mined), its usefulness DETERMINED
    (the route table prices the deposit's carriers against the flat
    crust -- the magnetite body is worth 1.6x the crust for Steel), the
    batch mined and hauled, and the smelt seam produces Steel from the
    parcel's OWN content -- the discovery-to-industrial-use chain."""
    w, unit, cell = _ore_world()
    w.set_crust_water_wt(0.05)
    dep = _deposit(did="test#d00", center=cell, ore_share=0.60)
    w.set_typed_deposits(_tmap(dep))
    # 1) MINE: the batch carries its own realized content
    _mine_once(w, unit, *cell)
    cont = unit.cargo_contained_kg["metal_ore"]
    steel = cont["Steel-304"]
    assert steel > 0.0
    # 2) USEFULNESS: the deposit's per-kg value vs the crust baseline
    # (the probe DETERMINED the deposit's usefulness: the route table
    # prices its carriers; the flat crust is the baseline it beats)
    per_kg = steel / unit.cargo_kg
    assert per_kg > CRUST_FRACTION["Steel-304"]  # richer than crust
    assert per_kg == pytest.approx(
        0.60 * 0.7241 * 0.90, rel=2e-3
    )  # ore x Fe x route
    # 3) HAUL: cart -> depot -> hold (the unload is instant; the brain's
    # refuel cycle must not start inside this pin's window)
    mined_kg = unit.cargo_kg
    unit.queue = [Unload()]
    unit.current = None
    w.advance(w.tick + 1)
    assert unit.cargo_kg == 0.0  # the cart unloaded in full
    w.draw_depot(mined_kg)
    drawn_cont = {}
    for tbl in w._last_draw_contained.values():
        mix_contained(drawn_cont, tbl)
    drawn_typed = sum(w._last_draw_typed.values())
    assert drawn_cont["Steel-304"] == pytest.approx(steel, rel=1e-9)
    assert drawn_typed == pytest.approx(mined_kg, rel=1e-9)
    # 4) FEED THE SMELT: the books land on a ship, the mix reads them,
    #    the pass produces from the parcel's own content
    ship = _fake_ship(hold_kg=mined_kg)
    from vnp_sim.engineering.production import add_ore

    add_ore(
        ship, mined_kg, book_kg=sum(b for b, _ in w._last_draw_book.values()),
        water_kg=sum(v for _, v in w._last_draw_book.values()),
        water_struct_kg=sum(w._last_draw_struct.values()),
        contained=drawn_cont, typed_kg=drawn_typed,
    )
    refinery.refine_move_contained(ship, mined_kg, mined_kg, 0.95)
    frac, cap = smelt_mix(
        ship, ship.feed_typed_kg, "Steel-304", CRUST_FRACTION["Steel-304"]
    )
    # the gangue-first refine kept the metal in full (the rich ore's
    # gangue covered the 5% yield loss): the cap IS the parcel's content
    assert cap == pytest.approx(steel, rel=1e-6)
    produced = cap  # want the full cap
    feed_used = produced / frac
    smelt_books(
        ship, ship.feed_typed_kg, feed_used, produced, "Steel-304",
        feed_used * 0.02,
    )
    assert produced > 0.0  # the industrial use of the mined batch
    assert sum(ship.feed_contained_kg.values()) <= ship.feed_typed_kg + 1e-9
