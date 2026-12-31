"""N70-B (night 70): the GEO-12 registered remainder CLOSED -- the
pore/adsorbed water classes as honest data rows through the ONE machine.

TZ-PLANETARY-GEOLOGY 62.10 (PART XX) demands the water vocabulary: FREE
(ice/liquid, T-gated) / PORE / ADSORBED / STRUCTURAL. The night-67 wave
shipped the vocabulary, the seam kwargs
(``refinery.classify_parcel_water(pore_kg=, adsorbed_kg=)``), the
class-energy table and the consumption logic (beneficiation's heap/drying
split, the refinery class premium); the night-67/68 journals REGISTERED
the gap: "поры/адсорбция остаются метками классов ... там, где шов ночи
64 их ещё не несёт (зарегистрировано, не изобретено)". This battery pins
the closure: the carriers' own mineralogy now FEEDS those rows -- the
smectite interlayer convention (the pore class) and the grain-surface
monolayer convention (the adsorbed class) as Class-C catalog data, booked
by the state seam as PURE ADDITIVE rows under ``books_active()``,
consumed by the seams that already price water. NO second water machine,
NO new energy constants, NO invented moisture -- a DATA completion.

The design the pins guard (every clause pinned):

- THE WET-GROUND GATE: the additive rows ride ONLY the parcels whose
  deposit truth already registers FREE water (``volatile_free_wt > 0`` --
  the dirty-ice / icy-regolith ground where the seam's own T-gate is
  live and the dust's held-water conventions are registered facts). A
  body whose registered truth is anhydrous-free (the h2o-structural
  resource) keeps the BINARY rows verbatim -- its carriers' H2O
  equivalent IS its registered structural book (TZ 65 no-invented-
  moisture, the anchor discipline).
- THE BINARY BOOKS NEVER MOVE: the registered volatile truth's mass, the
  free/structural split, the free fund's arithmetic and every existing
  pin stand byte-identical; the additive rows are the DATA VIEW's richer
  vocabulary, closing exactly on the carriers' own composition.
- THE DRAW DISCIPLINE: ``draw_depot_water`` draws ONLY the free share;
  the pore/adsorbed/structural rows never move (the held water is
  another machine's business -- the dehydration premium's energy seams).
- THE HONEST ABSENT ROWS: the zeolite channel convention is registered
  (10-25 wt% literature band) but ABSENT -- the catalog carries no
  zeolite phase, so no carrier ever derives a zeolite pore row; the dry
  phases, the untyped crust ground and the dry-basalt parcel keep the
  honest absent rows.
"""

from __future__ import annotations

import dataclasses
import hashlib

import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.engineering import beneficiation as bf
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery as rf
from vnp_sim.world import mineralogy as mn
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import sampling as sp
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.geochem import parcel_water_wt
from vnp_sim.world.state import WorldState

SEED = 20270110

# ---------------------------------------------------------------------------
# The fixtures: fresh worlds, minable cells, hand-built typed bodies
# ---------------------------------------------------------------------------

#: The wet smectite-bearing body's own truth: a dirty-ice regolith blend
#: (ice + the Na-smectite of bentonitic fines + the serpentine blanket
#: member). The volatile truth is declared EXACTLY the way the generator
#: derives it: free = the ice carriers' share, structural = the carriers'
#: H2O-equivalent blend.
WET_CARRIERS = (
    ("water_ice", 0.50),
    ("montmorillonite", 0.30),
    ("antigorite", 0.20),
)
WET_VS = sum(
    share * mn.phase_water_equivalent(pid)
    for pid, share in WET_CARRIERS
    if not mn.phase_is_ice(pid)
)
#: The anhydrous-registered smectite blanket (the hydrated resource): the
#: smectite carriers carry NO free-water truth -- the binary seam's wall.
DRY_SMECTITE_CARRIERS = (
    ("antigorite", 0.40),
    ("montmorillonite", 0.30),
    ("nontronite", 0.15),
    ("clinochlore", 0.15),
)


def _world(temp_c: float = -60.0, seed: int = SEED) -> WorldState:
    """A fresh world with the stated LOCAL TEMPERATURE FACT (the geo9 rig
    pattern; the temperature attribute is set directly -- the environment's
    flux-derived read has no star in this bare world, and the seam pins the
    T-gate on the measured fact the world carries)."""
    w = WorldState(
        RngRegistry(seed),
        terrain_mod.SurfaceParams(
            radius_km=3000.0,
            gravity_ms2=3.7,
            temp_c=temp_c,
            age_gyr=4.5,
            resource_rich=1.2,
            landscape="plains",
            tectonics="none",
            chemistry=(),
        ),
        width=64,
        height=32,
    )
    w.temperature_c = float(temp_c)  # the measured fact the T-gate reads
    return w


def _gates(monkeypatch) -> None:
    """The house gate pattern: the books + chain open, IN-TEST only."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)


def _column() -> tuple[od.SubsurfaceLayer, ...]:
    return (od.SubsurfaceLayer(name="cover", top_m=0.0, thickness_m=500.0),)


def _deposit(did: str, center: tuple[int, int], **kw) -> od.DepositModel:
    """A hand-built typed body (the test_benefic_runtime precedent)."""
    base = dict(
        did=did, dtype="cryogenic",
        province_pid=0, province_kind="cold-trap",
        origin_process="cold-trapping", host_rock="regolith",
        carriers=WET_CARRIERS,
        ore_share=0.80, target_kind="h2o-free", target="H2O",
        grade_wt=0.52, grade_oxide_wt=0.0, impurities=(),
        volatile_free_wt=0.50, volatile_structural_wt=WET_VS,
        center=center, area_cells=1, area_km2=1.0, shape="compact",
        depth_top_m=0.5, thickness_m=20.0, depth_center_m=10.5,
        heterogeneity=0.3, structure="massive", density_kg_m3=2000.0,
        mohs_effective=2.0, porosity=0.20, abrasiveness=0.2,
        wall_stability="good", permeability="low",
        rock_mass_kg=2.64e7, ore_mass_kg=1.06e7, contained_mass_kg=7.6e6,
        recoverable_mass_kg=6.1e6, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="surface", dip="flat",
        surface_state="exposed", drill_class="scoop", overburden_kg=0.0,
        hazard="nominal", note="test body",
    )
    base.update(kw)
    return od.DepositModel(**base)


def _attach(world: WorldState, *deposits: od.DepositModel) -> None:
    world.set_typed_deposits(od.TypedDepositMap(
        planet_id="test", deposits=tuple(deposits), column=_column(),
    ))


def _cells_of(world: WorldState, kind: str, min_ab: float, n: int):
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


def _wet_body(world: WorldState, did: str = "test#wet01") -> tuple:
    """A fresh wet smectite world: (world, unit, cell, dep_id, body)."""
    world.set_crust_water_wt(0.02)  # measured: the typed re-band engages
    xy = _cells_of(world, "regolith", 1000.0, 1)[0]
    body = _deposit(did, xy)
    _attach(world, body)
    unit = world.spawn_unit("rover-w")
    unit.x, unit.y = xy
    dep_id = int(world.deposit_ids[xy])
    return world, unit, xy, dep_id, body


def _expected_rows(world, dep_id, xy, body, yield_kg, temp_c):
    """The four class rows of one parcel, re-derived the seam's own way
    (the ONE machine over the binary split + the carriers' conventions)."""
    vol = float(body.ore_share) * (
        float(body.volatile_free_wt) + float(body.volatile_structural_wt)
    )
    mean = min(1.0, vol)
    share = parcel_water_wt(
        world._rngs.episode_seed, dep_id, xy[0], xy[1], mean
    )
    w = yield_kg * share
    sf = float(body.volatile_structural_wt) / (
        float(body.volatile_free_wt) + float(body.volatile_structural_wt)
    )
    pore, ads = mn.carrier_pore_adsorbed_wt(body.carriers)
    basis = yield_kg * float(body.ore_share)
    mix = rf.classify_parcel_water(
        w * (1.0 - sf), w * sf, temp_c,
        pore_kg=basis * pore, adsorbed_kg=basis * ads,
    )
    return mix, share, sf


# ---------------------------------------------------------------------------
# Section 1: the MINERALOGY side -- the tables and the honest absent rows
# ---------------------------------------------------------------------------


def test_the_pore_adsorbed_tables_with_their_anchors() -> None:
    """The Class-C tables: the smectite interlayer convention (the
    two-layer ambient hydrate stage, 5 wt%) and the dust monolayer
    convention (sub-wt%, 0.2 wt%) -- EXACT literals, so silent drift is
    impossible; the blend helper is the linear mass balance over the
    carriers (the same arithmetic the oxide report uses)."""
    assert mn.PHASE_PORE_WATER_WT == {"montmorillonite": 0.05, "nontronite": 0.05}
    assert mn.PHASE_ADSORBED_WATER_WT == {
        "montmorillonite": 0.002, "nontronite": 0.002,
        "palagonite": 0.002, "ferrihydrite": 0.002,
    }
    # the per-phase reads
    assert mn.phase_pore_water_wt("montmorillonite") == 0.05
    assert mn.phase_pore_water_wt("nontronite") == 0.05
    assert mn.phase_adsorbed_water_wt("palagonite") == 0.002
    # the blend: per kg of the ORE assemblage (share x row, linear)
    assert mn.carrier_pore_adsorbed_wt(WET_CARRIERS) == (
        pytest.approx(0.30 * 0.05, rel=1e-12),
        pytest.approx(0.30 * 0.002, rel=1e-12),
    )
    # a pure-ice blend carries NO held-water convention (the absent rows)
    assert mn.carrier_pore_adsorbed_wt((("water_ice", 1.0),)) == (0.0, 0.0)


def test_the_zeolite_carrier_stays_the_honest_absent_row() -> None:
    """The ZEOLITE channel convention (the pore class's second physical
    anchor: channel water ~10-25 wt% -- heulandite/chabazite/analcime)
    is REGISTERED in the table's docstring but stays an ABSENT row: the
    catalog carries no zeolite phase, so no carrier ever derives a
    zeolite pore row -- never an invented number, and the table's keys
    are exactly the smectite convention the catalog DOES carry."""
    assert not any(
        "zeolite" in pid for pid in mn.PHASE_IDS
    )
    for zeolite in ("analcime", "clinoptilolite", "chabazite", "heulandite"):
        assert zeolite not in mn.PHASE_IDS  # the catalog carries none
        assert mn.phase_pore_water_wt(zeolite) == 0.0  # the honest absent
    assert set(mn.PHASE_PORE_WATER_WT) == {"montmorillonite", "nontronite"}
    assert set(mn.PHASE_ADSORBED_WATER_WT) <= set(mn.PHASE_IDS)
    assert set(mn.PHASE_PORE_WATER_WT) <= set(mn.PHASE_IDS)
    # a hypothetical zeolite-bearing blend derives exactly NOTHING
    assert mn.carrier_pore_adsorbed_wt(
        (("water_ice", 0.9), ("clinoptilolite", 0.1))
    ) == (0.0, 0.0)


def test_the_binary_water_convention_is_untouched() -> None:
    """The GEO-3/GEO-6 binary conventions stand verbatim (the ONE
    machine's existing rows): the smectite's formula H2O-equivalent is
    STRUCTURAL (the OH groups, `mineral_water_equivalent`), and the
    pore/adsorbed tables never touch it -- the smectite's TOTAL
    convention is the pair (structural 4.9 wt% + interlayer 5 wt% +
    monolayer 0.2 wt%), three separate books, never a re-label."""
    struct = mn.phase_water_equivalent("montmorillonite")
    assert struct == pytest.approx(0.049, rel=2e-3)  # the formula OH share
    assert mn.phase_pore_water_wt("montmorillonite") == 0.05
    assert mn.phase_adsorbed_water_wt("montmorillonite") == 0.002
    # the anhydrous phases carry NOTHING on either side
    for pid in ("quartz", "anorthite", "diopside"):
        assert mn.phase_water_equivalent(pid) == 0.0
        assert mn.phase_pore_water_wt(pid) == 0.0
        assert mn.phase_adsorbed_water_wt(pid) == 0.0
    # the coarse clays keep the honest absent monolayer row (only the
    # fine-habit phases carry the convention)
    assert mn.phase_adsorbed_water_wt("clinochlore") == 0.0
    assert mn.phase_adsorbed_water_wt("kaolinite") == 0.0


# ---------------------------------------------------------------------------
# Section 2: the STATE side -- the seam books the four-row vocabulary
# ---------------------------------------------------------------------------


def test_wet_smectite_parcel_books_all_four_class_rows(monkeypatch) -> None:
    """THE classification pin: a wet smectite-bearing parcel's water-class
    rows are free (the T-gate: ice at -60 C) + pore + adsorbed +
    structural, with the pore/adsorbed shares EXACTLY the carriers' own
    composition (the blend x the parcel's ore mass), the binary rows
    EXACTLY the registered volatile truth's split, and the class book
    closing on both truths to 1e-9."""
    _gates(monkeypatch)
    world, unit, xy, dep_id, body = _wet_body(_world())
    got = _mine_once(world, unit, *xy)
    tbl = world._cart_water_class[unit.id]["regolith"]
    mix, share, sf = _expected_rows(world, dep_id, xy, body, got, -60.0)
    # the four-row vocabulary, each row the exact machine output
    assert set(tbl) == {"ice", "pore", "adsorbed", "structural"}
    assert {c: v for c, v in tbl.items()} == pytest.approx(mix, rel=1e-12)
    # the pore/adsorbed rows are the carriers' own composition, exact
    assert tbl["pore"] == pytest.approx(
        got * float(body.ore_share) * 0.30 * 0.05, rel=1e-12
    )
    assert tbl["adsorbed"] == pytest.approx(
        got * float(body.ore_share) * 0.30 * 0.002, rel=1e-12
    )
    # the binary rows are the registered volatile truth's split, exact
    water = got * share
    assert tbl["structural"] == pytest.approx(water * sf, rel=1e-12)
    assert tbl["ice"] == pytest.approx(water * (1.0 - sf), rel=1e-12)
    # the 1e-9 identities close WITH the richer rows present: the binary
    # class rows close on the parcel's booked water book, and the binary
    # structural companion closes on its own row
    assert float(unit.cargo_water_kg["regolith"]) == pytest.approx(
        tbl["ice"] + tbl["structural"], rel=1e-9
    )
    assert float(unit.cargo_water_struct_kg["regolith"]) == (
        pytest.approx(tbl["structural"], rel=1e-9)
    )
    # the parcel MASS books close (the 17.1 identity) -- the additive
    # rows never touched the mass books
    assert world.mass_balance_error == pytest.approx(0.0, abs=1e-9)
    # determinism: a fresh identical world books byte-identical rows
    world2, unit2, xy2, _dep_id, _body = _wet_body(_world(), "test#wet02")
    got2 = _mine_once(world2, unit2, *xy2)
    assert world2._cart_water_class[unit2.id]["regolith"] == tbl
    assert got2 == pytest.approx(got, rel=1e-12)


def test_anhydrous_registered_bodies_keep_the_binary_rows(monkeypatch) -> None:
    """The wet-ground gate: a body whose registered truth carries NO free
    water (the h2o-structural resource -- smectite carriers included)
    keeps the BINARY rows verbatim; the dry-basalt parcel books NO water
    and NO rows at all (the honest empty); the untyped crust ground
    books the binary free row only (the crust truth registers no
    held-water split -- the honest absent rows)."""
    _gates(monkeypatch)
    world = _world()
    world.set_crust_water_wt(0.02)
    xy = _cells_of(world, "regolith", 1000.0, 2)
    vs = sum(
        share * mn.phase_water_equivalent(pid)
        for pid, share in DRY_SMECTITE_CARRIERS
    )
    hyd = _deposit(
        "test#hyd01", xy[0],
        dtype="hydrated", carriers=DRY_SMECTITE_CARRIERS,
        volatile_free_wt=0.0, volatile_structural_wt=vs,
        target_kind="h2o-structural",
    )
    _attach(world, hyd)
    unit = world.spawn_unit("rover-h")
    unit.x, unit.y = xy[0]
    _mine_once(world, unit, *xy[0])
    # the anhydrous-registered smectite blanket: STRUCTURAL only -- the
    # route-3 discipline (its carriers' H2O-equivalent IS its registered
    # structural book; no pore column is invented for it)
    tbl = world._cart_water_class[unit.id]["regolith"]
    assert set(tbl) == {"structural"}
    assert float(unit.cargo_water_struct_kg["regolith"]) == (
        pytest.approx(tbl["structural"], rel=1e-9)
    )
    # the dry-basalt parcel: NO water, NO rows (the honest empty)
    dry = _deposit(
        "test#dry01", xy[1],
        dtype="volcanic-hosted",
        carriers=(("anorthite", 0.7), ("diopside", 0.3)),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        target_kind="element", target="Fe",
    )
    _attach(world, dry)
    world._cart_water_class.pop(unit.id, None)
    unit.cargo_water_kg.clear()
    unit.cargo_water_struct_kg.clear()
    unit.x, unit.y = xy[1]
    got2 = _mine_once(world, unit, *xy[1])
    assert got2 > 0.0
    assert "regolith" not in unit.cargo_water_kg
    assert world._cart_water_class.get(unit.id, {}) == {}


def test_untyped_crust_ground_keeps_the_binary_rows(monkeypatch) -> None:
    """An UNTYPED wet parcel (the background crust ground): the seam
    books the binary free row through the T-gate and NO pore/adsorbed
    rows -- the crust truth registers no carrier split, so the held-water
    conventions stay the honest absent rows for untyped ground."""
    _gates(monkeypatch)
    world = _world()
    world.set_crust_water_wt(0.30)
    xy = _untyped_cell(world)
    unit = world.spawn_unit("rover-u")
    unit.x, unit.y = xy
    got = _mine_once(world, unit, *xy)
    assert got > 0.0
    assert float(unit.cargo_water_kg["regolith"]) > 0.0
    tbl = world._cart_water_class[unit.id]["regolith"]
    assert set(tbl) == {"ice"}  # -60 C: the T-gate classes free as ice
    assert tbl["ice"] == pytest.approx(
        float(unit.cargo_water_kg["regolith"]), rel=1e-9
    )


def _untyped_cell(world: WorldState) -> tuple[int, int]:
    for dep_id, field in enumerate(world.deposit_fields):
        if field.kind != "regolith":
            continue
        for x in range(world.width):
            for y in range(world.height):
                if (
                    int(world.deposit_ids[x, y]) == int(dep_id)
                    and float(world.deposit_abundance[x, y]) >= 1000.0
                    and (x, y) not in world._typed_cells
                ):
                    return (x, y)
    raise AssertionError("no untyped regolith cells >= 1000.0")


# ---------------------------------------------------------------------------
# Section 3: the T-gate and the release bands (the existing conventions)
# ---------------------------------------------------------------------------


def test_the_t_gate_flips_the_free_row_only(monkeypatch) -> None:
    """The T-gate behavior: a WARM wet world books the free row as
    LIQUID (the measured-temperature fact), the COLD world books ICE --
    and the pore/adsorbed/structural rows are T-independent exactly as
    the shipped class table registers (the pore release band is the
    100-250 C TGA band, never the T-gate)."""
    _gates(monkeypatch)
    cold, cu, cxy = _wet_rig(_world(temp_c=-60.0))
    _mine_once(cold, cu, *cxy)
    cold_tbl = cold._cart_water_class[cu.id]["regolith"]
    warm, wu, wxy = _wet_rig(_world(temp_c=20.0))
    _ = _mine_once(warm, wu, *wxy)
    warm_tbl = warm._cart_water_class[wu.id]["regolith"]
    # the T-gate: the FREE row flips ice <-> liquid on the measured fact
    assert set(cold_tbl) == {"ice", "pore", "adsorbed", "structural"}
    assert set(warm_tbl) == {"liquid", "pore", "adsorbed", "structural"}
    # the held classes are T-independent (identical worlds bar the temp)
    for cls in ("pore", "adsorbed", "structural"):
        assert warm_tbl[cls] == pytest.approx(cold_tbl[cls], rel=1e-12)
    # the gate constant: the freezing point of pure water (Class-A)
    assert rf.WATER_FREEZING_POINT_C == 0.0
    assert rf.liquid_water_feasible(None) is False  # unknown never liquid


def test_the_pore_release_band_rides_the_smectite_tga_band() -> None:
    """The pore band's release logic pinned to the seam's existing bands:
    the smectites' TGA band IS the 100-250 C band (the sampling library's
    own convention, untouched by this slice -- the pore row rides it);
    the ice/free band stays <150 C; the serpentine dehydroxylation stays
    500-700 C. No band moved, no second vocabulary."""
    bands = sp._TGA_BANDS
    # the smectite convention: the pore release band rides this band
    assert bands["montmorillonite"] == "structural_100_250C"
    assert bands["nontronite"] == "structural_100_250C"
    # the free-water band and the serpentine band are untouched
    assert bands["water_ice"] == "free_lt150C"
    assert bands["antigorite"] == "structural_500_700C"
    assert sp._TGA_BAND_ORDER == (
        "free_lt150C",
        "structural_100_250C",
        "structural_500_700C",
        "structural_gt700C",
    )


# ---------------------------------------------------------------------------
# Section 4: the draw discipline + the data views
# ---------------------------------------------------------------------------


def test_draw_depot_water_draws_only_the_free_share(monkeypatch) -> None:
    """THE draw discipline: ``draw_depot_water`` draws ONLY the free
    share -- the free fund's arithmetic includes EXACTLY the free rows
    (the ice row), the drawn mass leaves the binary books together, and
    the pore/adsorbed/structural rows NEVER move (pinned each; the held
    water is the dehydration seam's business, never the free draw's)."""
    _gates(monkeypatch)
    world, unit, xy, _dep_id, _body = _wet_body(_world())
    _mine_once(world, unit, *xy)
    unit.x, unit.y = world.landing_site
    events: list[dict] = []
    assert world._start_unload(unit, events) is True
    tbl = world.stored_water_class_kg["regolith"]
    # the free fund's arithmetic: EXACTLY the free rows (the ice class),
    # never the held classes
    assert world.free_depot_water_kg() == pytest.approx(
        tbl["ice"], rel=1e-9
    )
    assert world.free_depot_water_kg() < float(world.stored_water_kg["regolith"])
    before_mass = float(world.stored_kg["regolith"])
    before_water = float(world.stored_water_kg["regolith"])
    drawn = world.draw_depot_water(1e9)  # want everything free
    assert drawn == pytest.approx(tbl["ice"], rel=1e-9)
    # the held rows NEVER move -- pinned each
    after = world.stored_water_class_kg["regolith"]
    assert after["pore"] == pytest.approx(tbl["pore"], rel=1e-12)
    assert after["adsorbed"] == pytest.approx(tbl["adsorbed"], rel=1e-12)
    assert after["structural"] == pytest.approx(tbl["structural"], rel=1e-12)
    assert after["ice"] == pytest.approx(tbl["ice"], rel=1e-12)
    # the binary books moved exactly together: the water book keeps the
    # structural share, the mass book dropped the drawn water
    assert world.stored_water_kg["regolith"] == pytest.approx(
        before_water - drawn, rel=1e-9
    )
    assert world.stored_water_kg["regolith"] == pytest.approx(
        after["structural"], rel=1e-9
    )
    assert world.stored_kg["regolith"] == pytest.approx(
        before_mass - drawn, rel=1e-9
    )
    # the fund is drained; the held water NEVER funds the free draw
    assert world.free_depot_water_kg() == pytest.approx(0.0, abs=1e-9)
    assert world.draw_depot_water(50.0) == 0.0


def test_the_ore_draw_carries_the_rows_proportionally(monkeypatch) -> None:
    """The ORE draw (``draw_depot``) carries the richer rows out with the
    batch: the class rows drain with the drawn water's own fraction (the
    data view follows the parcel), and the refund puts them back EXACTLY
    (the B-1 rollback discipline over the richer vocabulary)."""
    _gates(monkeypatch)
    world, unit, xy, _dep_id, _body = _wet_body(_world())
    _mine_once(world, unit, *xy)
    unit.x, unit.y = world.landing_site
    events: list[dict] = []
    assert world._start_unload(unit, events) is True
    before = dict(world.stored_water_class_kg["regolith"])
    drawn_kg = world.draw_depot(250.0)
    assert drawn_kg == pytest.approx(250.0, rel=1e-12)
    # the rows drained with the drawn water's fraction
    cls_draw = world._last_draw_class["regolith"]
    assert set(cls_draw) == set(before)
    for cls, kg in before.items():
        assert cls_draw[cls] > 0.0
        assert cls_draw[cls] <= kg
    # the rollback returns them EXACTLY (the B-1 discipline)
    world.put_depot_exact()
    assert world.stored_water_class_kg["regolith"] == pytest.approx(
        before, rel=1e-9
    )


# ---------------------------------------------------------------------------
# Section 5: the energy seams (the existing constants, one mechanism)
# ---------------------------------------------------------------------------


def test_the_energy_seams_price_only_the_structural_dehydration() -> None:
    """The energy seams over the RICHER rows: the dehydration premium
    (2.2 MJ/kg H2O, the GEO-6 Class-B anchor) prices ONLY the structural
    share -- never the pore/adsorbed rows; the pore pays its OWN
    registered route (0.15 MJ/kg, the dewatering band that sits beside
    the free-water collection duty), the adsorbed its own (0.9 MJ/kg);
    the ice/liquid classes pay NOTHING at the seam premium (the staged
    chain's flat S2 covers them) -- NO new energy constant anywhere (all
    values the night-67 table shipped)."""
    mix = {
        "ice": 100.0,
        "pore": 12.0,
        "adsorbed": 0.48,
        "structural": 47.5,
    }
    total = sum(mix.values())
    # the seam premium: structural x 2.2 + pore x 0.15 + ads x 0.9, over
    # the whole mix's kg -- the shipped formula, exact
    assert rf.water_class_premium_j_per_kg_h2o(mix) == pytest.approx(
        (
            47.5 * rf.DEHYDRATION_J_PER_KG_H2O
            + 12.0 * rf.WATER_CLASS_PORE_J_PER_KG
            + 0.48 * rf.WATER_CLASS_ADSORBED_J_PER_KG
        ) / total,
        rel=1e-12,
    )
    # the constants are the night-67 table, verbatim (never a new one)
    assert rf.WATER_CLASS_ICE_J_PER_KG == 0.6e6
    assert rf.WATER_CLASS_LIQUID_J_PER_KG == 0.05e6
    assert rf.WATER_CLASS_PORE_J_PER_KG == 0.15e6
    assert rf.WATER_CLASS_ADSORBED_J_PER_KG == 0.9e6
    assert rf.WATER_CLASS_ENERGY_J_PER_KG["structural"] == (
        rf.DEHYDRATION_J_PER_KG_H2O
    )
    # the extraction duty: the per-class kg x per-class route closure
    assert rf.water_extraction_energy_j(mix) == pytest.approx(
        100.0 * rf.WATER_CLASS_ICE_J_PER_KG
        + 12.0 * rf.WATER_CLASS_PORE_J_PER_KG
        + 0.48 * rf.WATER_CLASS_ADSORBED_J_PER_KG
        + 47.5 * rf.DEHYDRATION_J_PER_KG_H2O,
        rel=1e-12,
    )
    # the reduction: the richer premium REDUCES to the binary structural
    # premium when the held rows are absent (one mechanism, never two)
    binary = {"ice": 100.0, "structural": 47.5}
    assert rf.water_class_premium_j_per_kg_h2o(binary) == pytest.approx(
        rf.structural_premium_j_per_kg_h2o(47.5 / 147.5), rel=1e-12
    )
    # the pure free-water book pays NOTHING at the seam (the flat S2's
    # own duty) -- the shipped canon
    assert rf.water_class_premium_j_per_kg_h2o({"ice": 100.0}) == 0.0


def test_ship_side_mix_defaults_the_held_rows_to_zero() -> None:
    """The ship-side seam's held-row kwargs default to 0 (the registered
    ship-side gap the refinery docstring carries): the hold's books have
    no pore/adsorbed companions yet, so ``ship_water_class_mix`` stays
    the binary read -- byte-identical for every existing save."""
    class _Ship:
        hold_ore_water_kg = 147.5
        hold_ore_water_struct_kg = 47.5

    assert rf.ship_water_class_mix(_Ship(), -60.0) == {
        "ice": 100.0,
        "structural": 47.5,
    }
    assert rf.ship_water_class_mix(_Ship(), -60.0) == (
        rf.classify_parcel_water(100.0, 47.5, -60.0)
    )


# ---------------------------------------------------------------------------
# Section 6: the beneficiate water accounting consumes the richer rows
# ---------------------------------------------------------------------------


def test_beneficiation_plan_carries_the_four_row_vocabulary(monkeypatch) -> None:
    """The beneficiate water accounting: the plan's ``water_class_mix``
    carries the four-row vocabulary when the drawn batch's class rows
    feed the shipped kwargs (the re-derivation the routes battery uses;
    the economy verb's own wiring of these kwargs is the registered gap
    this slice files in NOTES.md). The WET method's heap carries the
    whole parcel water (the drawn moisture rides the heap home); the DRY
    route vents the free+adsorbed share and keeps the structural+pore
    share in the heap -- the shipped consumption logic, pinned with the
    richer rows."""
    _gates(monkeypatch)
    # a dirty-iron regolith blend: ilmenite makes BOTH the magnetic and
    # the electrostatic routes amenable while the ice + smectite +
    # serpentine members carry the four-row water truth
    carriers = (
        ("water_ice", 0.45),
        ("ilmenite", 0.25),
        ("montmorillonite", 0.20),
        ("antigorite", 0.10),
    )
    vs = sum(
        share * mn.phase_water_equivalent(pid)
        for pid, share in carriers
        if not mn.phase_is_ice(pid)
    )
    world = _world()
    world.set_crust_water_wt(0.02)
    xy = _cells_of(world, "regolith", 1000.0, 1)[0]
    _attach(world, _deposit(
        "test#wetfe01", xy,
        carriers=carriers, volatile_free_wt=0.45, volatile_structural_wt=vs,
        target_kind="element", target="Ti",
    ))
    unit = world.spawn_unit("rover-wf")
    unit.x, unit.y = xy
    _mine_once(world, unit, *xy)
    unit.x, unit.y = world.landing_site
    events: list[dict] = []
    assert world._start_unload(unit, events) is True
    drawn_kg = world.draw_depot(600.0)
    # the drawn batch's own books: the class rows + the binary companions
    cls_draw = world._last_draw_class["regolith"]
    book_draw = world._last_draw_book["regolith"]
    world._last_draw_struct["regolith"]
    water_kg, struct_kg = book_draw
    # the carrier rows re-derived the way the verb does
    dep_draw = world._last_draw_dep["regolith"]
    merged: dict[str, list] = {}
    for did in sorted(dep_draw):
        dep = world._typed_index[did]
        for pid, ore_kg, content in od.parcel_carrier_rows(
            dep, float(dep_draw[did])
        ):
            row = merged.setdefault(pid, [0.0, {}])
            row[0] += ore_kg
            for m, v in content.items():
                row[1][m] = row[1].get(m, 0.0) + v
    rows = tuple(
        bf.CarrierSlice(pid, r[0], dict(r[1]))
        for pid, r in sorted(merged.items())
        if r[0] > 0.0
    )
    # the honest free row: the binary books' own split
    free_kg = water_kg - struct_kg
    plan = bf.beneficiation_plan(
        drawn_kg, rows, "magnetic",
        parcel_water_free_kg=free_kg,
        parcel_water_struct_kg=struct_kg,
        parcel_water_pore_kg=float(cls_draw["pore"]),
        parcel_water_adsorbed_kg=float(cls_draw["adsorbed"]),
        temp_c=-60.0,
    )
    # the four-row vocabulary in the plan's own data view
    assert set(plan.water_class_mix) == {
        "ice", "pore", "adsorbed", "structural"
    }
    assert plan.water_class_mix["ice"] == pytest.approx(free_kg, rel=1e-12)
    assert plan.water_class_mix["structural"] == pytest.approx(
        struct_kg, rel=1e-12
    )
    assert plan.water_class_mix["pore"] == pytest.approx(
        cls_draw["pore"], rel=1e-12
    )
    assert plan.water_class_mix["adsorbed"] == pytest.approx(
        cls_draw["adsorbed"], rel=1e-12
    )
    # the heap of the WET method: the WHOLE parcel water (the four rows
    # -- the drawn moisture rides the heap home) + the method's own
    # process-water demand
    assert plan.heap_water_kg == pytest.approx(
        free_kg + struct_kg + float(cls_draw["pore"])
        + float(cls_draw["adsorbed"])
        + bf.METHOD_WATER_KG_PER_KG["magnetic"] * drawn_kg,
        rel=1e-9,
    )
    # the DRY route's bookkeeping: the free + adsorbed vent as vapor
    # (the shipped drying constants) and the heap keeps the HELD share
    # (structural + pore) only
    wet_plan = bf.beneficiation_plan(
        drawn_kg, rows, "electrostatic",
        parcel_water_free_kg=free_kg,
        parcel_water_struct_kg=struct_kg,
        parcel_water_pore_kg=float(cls_draw["pore"]),
        parcel_water_adsorbed_kg=float(cls_draw["adsorbed"]),
        temp_c=-60.0,
    )
    assert wet_plan.applicable  # ilmenite is the electrostatic carrier
    assert wet_plan.dried_vapor_kg == pytest.approx(
        free_kg + float(cls_draw["adsorbed"]), rel=1e-12
    )
    assert wet_plan.heap_water_kg == pytest.approx(
        struct_kg + float(cls_draw["pore"])
        + bf.METHOD_WATER_KG_PER_KG["electrostatic"] * drawn_kg,
        rel=1e-9,
    )
    assert wet_plan.drying_energy_j == pytest.approx(
        free_kg * rf.WATER_DRYING_J_PER_KG_H2O
        + float(cls_draw["adsorbed"]) * (
            rf.WATER_DRYING_J_PER_KG_H2O
            + rf.WATER_CLASS_ADSORBED_J_PER_KG
        ),
        rel=1e-9,
    )


# ---------------------------------------------------------------------------
# Section 7: the default-off corpus + save/load additivity
# ---------------------------------------------------------------------------


def test_gates_closed_books_stay_empty_and_the_verb_refuses(monkeypatch) -> None:
    """The default-off corpus: gates closed, the wet smectite parcel books
    the HISTORICAL B-1 water share (the crust mean, no re-band, no rows)
    and NO class rows anywhere; the saved dict carries NO water-class
    keys (byte-identical legacy); and the beneficiate verb refuses
    ``books_off`` before one book moves."""
    from vnp_sim.universe import sim as sim_mod

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    pid = sim.planets_by_star["sol"][0].id
    ship = sim.spawn_ship("B-1", "sol", pid, is_bot=False)
    ship.state = "LANDED"
    surface = sim.get_surface(pid)
    surface.set_crust_water_wt(0.30)
    xy = _cells_of(surface, "regolith", 1000.0, 1)[0]
    _attach(surface, _deposit("test#off01", xy))
    unit = surface.spawn_unit("rover-o")
    unit.x, unit.y = xy
    _mine_once(surface, unit, *xy)
    # the historical B-1 water share books; NO class rows anywhere
    assert float(unit.cargo_water_kg["regolith"]) > 0.0
    assert surface._cart_water_class == {}
    assert surface.stored_water_class_kg == {}
    assert surface._cart_parcel_dep == {}
    # the saved dict: NO water-class keys (the byte-identity idiom)
    d = surface.to_dict()
    assert "stored_water_class_kg" not in d
    assert "cart_water_class_kg" not in d
    # the verb refuses books_off BEFORE one book moves
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    depot_before = sum(surface.stored_kg.values())
    assert sim.beneficiate_ore(ship.id) is False
    assert ship.last_result == "books_off"
    assert sum(surface.stored_kg.values()) == pytest.approx(
        depot_before, abs=1e-9
    )


def test_save_load_additivity_the_richer_rows_ride(monkeypatch) -> None:
    """Save/load additivity: the richer rows ride the save's class-book
    keys verbatim (full precision); a round trip restores them EXACTLY;
    and a legacy save (the keys absent -- a pre-slice world) loads with
    the binary behavior (the class books empty, the free fund's
    arithmetic unchanged)."""
    _gates(monkeypatch)
    world, unit, xy, _dep_id, _body = _wet_body(_world())
    _mine_once(world, unit, *xy)
    unit.x, unit.y = world.landing_site
    events: list[dict] = []
    assert world._start_unload(unit, events) is True
    before = {
        k: dict(v) for k, v in world.stored_water_class_kg.items()
    }
    fund = world.free_depot_water_kg()
    d = world.to_dict()
    # the richer rows ride, full precision, the additive idiom
    assert d["stored_water_class_kg"] == {
        "regolith": {
            "ice": before["regolith"]["ice"],
            "pore": before["regolith"]["pore"],
            "adsorbed": before["regolith"]["adsorbed"],
            "structural": before["regolith"]["structural"],
        }
    }
    loaded = WorldState.from_dict(d)
    for kind, tbl in before.items():
        assert loaded.stored_water_class_kg[kind] == pytest.approx(
            tbl, rel=1e-12
        )
    assert loaded.free_depot_water_kg() == pytest.approx(fund, rel=1e-12)
    # the legacy save: the keys stripped -- a pre-slice world loads with
    # the binary behavior (empty class books, the same free fund)
    legacy = dict(d)
    legacy.pop("stored_water_class_kg")
    legacy.pop("stored_parcel_dep_kg")
    old = WorldState.from_dict(legacy)
    assert old.stored_water_class_kg == {}
    assert old.free_depot_water_kg() == pytest.approx(fund, rel=1e-12)


# ---------------------------------------------------------------------------
# Section 8: the borehole + panel twins (the seam's three writers)
# ---------------------------------------------------------------------------


def test_the_borehole_twin_books_the_rows(monkeypatch) -> None:
    """The deep twin: a wet smectite body mined through a cased borehole
    books the same four additive rows through the same ONE machine (the
    deep seam's own mean/jitter arithmetic, its own ore basis)."""
    _gates(monkeypatch)
    world = _world()
    world.set_crust_water_wt(0.02)
    xy = _cells_of(world, "regolith", 1000.0, 1)[0]
    body = _deposit(
        "test#deep01", xy, access_class="deep",
        surface_state="buried", drill_class="deep-drill",
        depth_top_m=25.0, depth_center_m=45.0,
    )
    _attach(world, body)
    # the cased borehole whose reach meets the body's top (the route-7a
    # hand-set hole pattern)
    world._boreholes[(xy[0] % world.width, xy[1])] = {
        "x": xy[0] % world.width, "y": xy[1],
        "depth_reached_m": 30.0, "cased": True, "rig": "deep",
        "wear": 0.0, "mined_kg": 0.0, "created_tick": 0,
    }
    unit = world.spawn_unit("rover-d")
    unit.x, unit.y = xy
    events: list[dict] = []
    assert world._mine_op_start(unit, xy[0], xy[1], events) is True
    got = world._mine_op_complete(unit, xy[0], xy[1], events)
    assert got > 0.0
    tbl = world._cart_water_class[unit.id]["regolith"]
    assert set(tbl) == {"ice", "pore", "adsorbed", "structural"}
    # the deep seam's own arithmetic: the jitter keyed on the deep did
    vol = float(body.ore_share) * (
        float(body.volatile_free_wt) + float(body.volatile_structural_wt)
    )
    dep_int = int(
        hashlib.sha256(f"deep:{body.did}".encode()).hexdigest()[:12], 16
    )
    share = parcel_water_wt(
        world._rngs.episode_seed, dep_int, xy[0], xy[1], min(1.0, vol)
    )
    sf = float(body.volatile_structural_wt) / (
        float(body.volatile_free_wt) + float(body.volatile_structural_wt)
    )
    pore, ads = mn.carrier_pore_adsorbed_wt(body.carriers)
    basis = got * float(body.ore_share)
    assert tbl["ice"] == pytest.approx(got * share * (1.0 - sf), rel=1e-12)
    assert tbl["structural"] == pytest.approx(
        got * share * sf, rel=1e-12
    )
    assert tbl["pore"] == pytest.approx(basis * pore, rel=1e-12)
    assert tbl["adsorbed"] == pytest.approx(basis * ads, rel=1e-12)


def test_the_panel_twin_books_the_rows(monkeypatch) -> None:
    """The block-panel twin: a geometric wet smectite body mined through
    the panel machinery books the same four additive rows at the
    UNTEXTURED ore basis (the block's grade multiplier textures the
    TARGET, never the dust's held-water convention)."""
    _gates(monkeypatch)
    world = _world()
    world.set_crust_water_wt(0.02)
    xy = _cells_of(world, "regolith", 1000.0, 1)[0]
    raw = _deposit("test#pan01", xy, target_kind="element", target="Fe")
    body = dataclasses.replace(raw, geometry=od.deposit_geometry(raw))
    _attach(world, body)
    unit = world.spawn_unit("rover-p")
    unit.x, unit.y = xy
    events: list[dict] = []
    assert world._mine_op_start(unit, xy[0], xy[1], events) is True
    got = world._mine_op_complete(unit, xy[0], xy[1], events)
    assert got > 0.0
    tbl = world._cart_water_class[unit.id]["regolith"]
    assert set(tbl) == {"ice", "pore", "adsorbed", "structural"}
    # the panel seam's arithmetic (the untextured mean for a non-H2O
    # target; the same ONE machine)
    vol = float(body.ore_share) * (
        float(body.volatile_free_wt) + float(body.volatile_structural_wt)
    )
    dep_id = int(world.deposit_ids[xy[0], xy[1]])
    share = parcel_water_wt(
        world._rngs.episode_seed, dep_id, xy[0], xy[1], min(1.0, vol)
    )
    sf = float(body.volatile_structural_wt) / (
        float(body.volatile_free_wt) + float(body.volatile_structural_wt)
    )
    pore, ads = mn.carrier_pore_adsorbed_wt(body.carriers)
    basis = got * float(body.ore_share)
    assert tbl["ice"] == pytest.approx(got * share * (1.0 - sf), rel=1e-12)
    assert tbl["structural"] == pytest.approx(got * share * sf, rel=1e-12)
    assert tbl["pore"] == pytest.approx(basis * pore, rel=1e-12)
    assert tbl["adsorbed"] == pytest.approx(basis * ads, rel=1e-12)


def _wet_rig(world: WorldState) -> tuple:
    """A wet rig ready to mine: (world, unit, cell) -- the _wet_body
    tuple without the bookkeeping tails (the T-gate test's own shape)."""
    w, unit, xy, _dep_id, _body = _wet_body(world)
    return w, unit, xy
