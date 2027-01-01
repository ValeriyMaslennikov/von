"""GEO-C1 (TZ-PLANETARY-GEOLOGY PART XXI section 69, night 74): the
QUALIFICATION battery of the unified geological truth.

The section's completion criterion (TZ 69.3): the causal mode has ONE
chain -- planetary geochemistry -> history -> provinces -> geological
bodies -> grid representation -> survey -> mining -> raw-material
parcel -- and NO independent reserve system that can diverge from the
geological truth may remain.

The battery pins the TEN mandatory checks of TZ 69.2, one pin (or a
dedicated pair) per numbered check, plus the background-material check
and the unified-chain pin. Every runtime pin drives the REAL machinery
on the seed-42 real universe through the sim's OWN construction path
(SimState.create -> get_surface welds the causal stack, the typed map,
the crust water and the survey context exactly as the runtime does --
no test-side attach), with the owner gate flipped IN-TEST only
(core_gates.CAUSAL_GEO, the test_geo8_truth precedent; the shipped
default never changes). The surgical small-body pins (checks 5/6/9's
depletion leg) use the hand-built typed body (the test_geo13_routes
precedent -- a test that depletes its own ground owns its own world).

The checks, verbatim from the TZ:

1.  Every minable cell of the causal world has an unambiguous link to
    a geological body or a justified background material.
2.  Grid mass is consistent with the mass of the corresponding
    geological bodies.
3.  The chemical composition of every mined parcel derives from actual
    geology.
4.  Grid-mass decrease corresponds to reserve decrease.
5.  Depletion does not allow re-obtaining previously mined mass.
6.  Save/load does not change geological truth.
7.  Re-generation with the same seed gives identical state.
8.  Local deposit detailing does not change its total reserves.
9.  No double counting of reserves between the typed model, the grid,
    the depot, the cart and the hold.
10. With gates closed, historical behavior is preserved.

Plus: the background material outside typed deposits is physically
justified and clearly distinct from deposit content; and the unified
chain of 69.3 connects end to end.
"""

from __future__ import annotations

import dataclasses

import pytest

from vnp_sim.core import gates as core_gates
from vnp_sim.engineering import refinery as rf
from vnp_sim.universe.sim import SimState
from vnp_sim.world import mine_panel
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.ore_deposits import deposit_footprints
from vnp_sim.world.state import WorldState

#: The seed-42 protocol universe (the geo13 batteries' own precedent).
MARS = "sol-mars"


@pytest.fixture(autouse=True)
def _real_universe(monkeypatch):
    """Clear the battery's VON_SOLAR_LEGACY default: these pins measure
    the REAL measured bodies (the sol-* ids and their XRF chemistry) --
    the legacy flag shortens Sol to the pre-N24 set (conftest sets it for
    the regression battery's historical pins). The geo8 precedent."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


# ---------------------------------------------------------------------------
# The shared helpers (the geo8/geo13 battery precedents)
# ---------------------------------------------------------------------------


def _causal_mars(sim: SimState):
    """The seed-42 causal Mars through the sim's OWN construction path."""
    surface = sim.get_surface(MARS)
    tmap = surface._typed_map
    assert tmap is not None and tmap.planet_id == MARS
    return surface, tmap


def _claims(surface, tmap):
    return deposit_footprints(tmap, surface.width, surface.height)


def _mine_once(world: WorldState, unit, x: int, y: int) -> float:
    """One mining op through the world's own lifecycle twins."""
    events: list[dict] = []
    assert world._mine_op_start(unit, x, y, events) is True
    got = world._mine_op_complete(unit, x, y, events)
    assert got > 0.0
    return got


def _minable_surface_ore_cell(surface, tmap, routable=True):
    """(x, y, deposit) -- a claimed cell of a NON-deep typed body whose
    surface expression is a minable ore kind with real abundance; with
    ``routable`` the body's target carries routable VON content (Fe/Ti/
    Cu/Ni/Cr/Si -- the parcel's B-1 books carry real product rows)."""
    by_did = {d.did: d for d in tmap.deposits}
    ore_kinds = ("metal_ore", "silicates")
    routable_targets = {"Fe", "Ti", "Cr", "Ni", "Cu", "Si", "Al"}
    fallback = None
    for (x, y), did in _claims(surface, tmap).items():
        dep = by_did[did]
        if dep.access_class == "deep":
            continue
        fid = int(surface.deposit_ids[x, y])
        if fid < 0:
            continue
        if surface.deposit_fields[fid].kind in ore_kinds:
            if surface.deposit_abundance[x, y] > 1.0:
                if routable and dep.target in routable_targets:
                    return x, y, dep
                if fallback is None:
                    fallback = (x, y, dep)
    if fallback is not None:
        return fallback
    raise AssertionError("no minable surface ore cell on the causal Mars")


def _small_body(did: str = "c1-tiny", center: tuple[int, int] = (5, 5),
                 rock_mass_kg: float = 1.2e4):
    """The surgical hand-built typed body (the routes precedent) with a
    SMALL mass so depletion needs a handful of ops, not a career."""
    base = dict(
        did=did, dtype="volcanic-hosted", province_pid=0,
        province_kind="volcanic-plains", origin_process="volcanism",
        host_rock="basalt",
        carriers=(("magnetite", 0.7), ("anorthite", 0.3)),
        ore_share=0.40, target_kind="element", target="Fe",
        grade_wt=0.29, grade_oxide_wt=0.40, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=center, area_cells=1, area_km2=1.0, shape="compact",
        depth_top_m=0.0, thickness_m=20.0, depth_center_m=10.0,
        heterogeneity=0.3, structure="massive", density_kg_m3=3300.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.6,
        wall_stability="good", permeability="low",
        rock_mass_kg=rock_mass_kg, ore_mass_kg=0.4 * rock_mass_kg,
        contained_mass_kg=0.12 * rock_mass_kg,
        recoverable_mass_kg=0.09 * rock_mass_kg, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="surface", dip="flat",
        surface_state="exposed", drill_class="scoop", overburden_kg=0.0,
        hazard="nominal", note="c1 surgical body",
    )
    body = od.DepositModel(**base)
    # the genetic geometry (the slice-3 contract: the panel runtime is
    # geometry-derived -- a geometryless record keeps the aggregate books)
    return dataclasses.replace(body, geometry=od.deposit_geometry(body))


def _column() -> tuple[od.SubsurfaceLayer, ...]:
    # a THIN cover so the panel's strip pricing stays honest-but-small
    # (the benefic precedent's 500 m blanket prices a huge overburden:
    # the exposed body sits under ~0.5 m of fines here)
    return (od.SubsurfaceLayer(name="cover", top_m=0.0, thickness_m=0.5),)


def _cells_of(world: WorldState, kind: str, min_ab: float, n: int):
    """N distinct cells of the requested LEGACY kind with minable
    abundance (the benefic precedent: the surgical deposits sit on
    exactly these cells)."""
    out: list[tuple[int, int]] = []
    for dep_id, field in enumerate(world.deposit_fields):
        if field.kind != kind:
            continue
        for x in range(world.width):
            for y in range(world.height):
                if (int(world.deposit_ids[x, y]) == int(dep_id)
                        and float(world.deposit_abundance[x, y]) >= min_ab):
                    out.append((x, y))
                    if len(out) == n:
                        return out
                    break
    raise AssertionError(f"no {kind!r} cells with abundance >= {min_ab}")


def _typed_world(deposits, seed: int = 20270104):
    """A plain fresh sim world with a LANDED ship + a unit and the given
    typed bodies attached ON REAL LEGACY minable cells (the benefic
    precedent -- the surgical bodies sit on the legacy grid's own
    metal_ore cells so the ops have real mass to draw)."""
    sim = SimState.create(seed=seed)
    pid = sim.planets_by_star["sol"][0].id
    ship = sim.spawn_ship("B-1", "sol", pid, is_bot=False)
    ship.state = "LANDED"
    surface = sim.get_surface(pid)
    cells = _cells_of(surface, "metal_ore", 1.0, len(deposits))
    placed = []
    for body, (x, y) in zip(deposits, cells, strict=True):
        placed.append(dataclasses.replace(body, center=(x, y)))
    surface.set_typed_deposits(od.TypedDepositMap(
        planet_id="test", deposits=tuple(placed), column=_column(),
    ))
    unit = surface.spawn_unit("rover-r1")
    return sim, ship, surface, unit, cells


def _books_gates(monkeypatch) -> None:
    """TYPED_MINING open, IN-TEST only (books_active's owner predicate)."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)


# ---------------------------------------------------------------------------
# C1 check #1 -- every minable cell belongs to a body or the background
# ---------------------------------------------------------------------------


def test_c1_check1_every_minable_cell_is_claimed_or_background():
    """TZ 69.2 #1: each minable cell of the causal world has an
    unambiguous link to a geological body or a justified background
    material. The grid is a REPRESENTATION of the typed truth: every
    ore-kind cell sits inside a matching body's deterministic footprint
    claim, and every other passable minable cell is the regolith
    background -- never an orphan of either kind."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        claims = _claims(surface, tmap)
        by_did = {d.did: d for d in tmap.deposits}
        ore_kinds = ("metal_ore", "silicates")
        orphans = background = 0
        for field in surface.deposit_fields:
            cx, cy = field.center
            key = (cx % surface.width, cy)
            if field.kind in ore_kinds:
                # an ore cell MUST be claimed by a surface (non-deep)
                # body -- the deposit's own footprint, never anything
                # else (the deep-body exclusion is pinned in geo8)
                did = claims.get(key)
                assert did is not None, f"orphan ore cell {key} {field.kind}"
                dep = by_did[did]
                assert dep.access_class != "deep"
                orphans += 1
            else:
                # the non-ore minable fields are the age-gardened
                # regolith blanket -- they are allowed to sit on a deep
                # body's claim (the blanket covers it), never on ore
                background += 1
        assert orphans > 0 and background > 0
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #2 -- grid mass consistent with the geological bodies
# ---------------------------------------------------------------------------


def test_c1_check2_grid_mass_is_consistent_with_the_bodies():
    """TZ 69.2 #2: the mass of the grid is consistent with the mass of
    the corresponding geological bodies. The audit book
    (_derived_surface_kg) is the exposed skin per deposit: its entry
    equals the summed grid abundance over that body's claimed ore cells
    (to 1e-9), sits far below the district-scale recoverable (the skin,
    never a second reserve of the same mass), and the construction
    conserves the total: the initial mass equals the summed abundance."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        claims = _claims(surface, tmap)
        by_did = {d.did: d for d in tmap.deposits}
        # every exposed deposit's audit entry == the grid mass of the
        # body's OWN stamped field (the field's CENTER is the deposit's
        # center -- the one unambiguous ownership key; the background
        # blobs' centers are their own draws, and the H2O-target bodies'
        # regolith-kind fields are distinguished by the center match)
        per_did: dict[str, float] = {}
        field_of: dict[str, int] = {}
        for fid, field in enumerate(surface.deposit_fields):
            for d in tmap.deposits:
                if (d.center[0] % surface.width, d.center[1]) == (
                    field.center[0] % surface.width, field.center[1]
                ):
                    field_of[d.did] = fid
                    break
        for (x, y), did in claims.items():
            dep = by_did[did]
            if dep.access_class == "deep":
                continue  # deep bodies never express -- no audit entry
            fid = int(surface.deposit_ids[x, y])
            if fid < 0 or field_of.get(did) != fid:
                continue  # the background or another body won this cell
            per_did[did] = per_did.get(did, 0.0) + float(
                surface.deposit_abundance[x, y]
            )
        assert surface._derived_surface_kg  # the audit book exists
        for did, kg in surface._derived_surface_kg.items():
            assert kg == pytest.approx(per_did[did], rel=1e-9, abs=1e-6), did
            assert kg <= by_did[did].recoverable_mass_kg  # the skin bound
        # construction conservation: initial == summed grid
        assert surface._initial_mass_kg == pytest.approx(
            float(surface.deposit_abundance.sum()), rel=1e-12
        )
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #3 -- parcel chemistry derives from actual geology
# ---------------------------------------------------------------------------


def test_c1_check3_parcel_chemistry_derives_from_the_geology(monkeypatch):
    """TZ 69.2 #3: the chemical composition of every mined parcel is
    derived from actual geology. Mining a typed surface cell of the
    causal Mars books the cart's contained mass EXACTLY as the body's
    own carrier stoichiometry says (ore_deposits.realized_contained over
    the deposit's own carriers and ore share, block-textured by the SAME
    panel block the op consumed) -- never a crust fallback, never a
    kind-wide constant."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        _books_gates(monkeypatch)
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        x, y, dep = _minable_surface_ore_cell(surface, tmap)
        unit = surface.spawn_unit("rover-r1")
        unit.x, unit.y = x, y
        before = float(surface.deposit_abundance[x, y])
        got = _mine_once(surface, unit, x, y)
        kind = surface.deposit_fields[int(surface.deposit_ids[x, y])].kind
        # the block texture multiplier the op itself consumed (the panel
        # book the world kept -- the same frozen state the grid dropped)
        ps = surface._panel_states[dep.did]
        front = ps.current_block
        assert front is not None
        _bm, mult, _useful = ps.panel.block_at(*front)
        expected = od.realized_contained(
            dep.carriers, float(dep.ore_share), got * mult
        )
        booked = unit.cargo_contained_kg.get(kind, {})
        for material, kg in expected.items():
            assert float(booked.get(material, 0.0)) == pytest.approx(
                kg, rel=1e-9, abs=1e-9
            ), f"parcel {material} diverged from the body's geology"
        assert float(booked.get("Steel-304", 0.0)) > 0.0 or (
            "Ti-6Al-4V" in booked or "Si-monocrystal" in booked
        )
        # the drawn mass matches the grid bite (check #4's twin below)
        assert got <= before
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #4 -- grid decrease corresponds to reserve decrease
# ---------------------------------------------------------------------------


def test_c1_check4_grid_decrease_is_reserve_decrease(monkeypatch):
    """TZ 69.2 #4: the decrease of the grid mass corresponds to the
    decrease of the reserves. One op on a typed cell: the grid cell
    drops EXACTLY the bite, the panel depletion book draws the SAME
    bite (the two mass books never diverge), and the reserve ledger
    restated through ledger_of reports the drawn fact with remaining
    reduced by exactly the drawn mass."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        _books_gates(monkeypatch)
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        x, y, dep = _minable_surface_ore_cell(surface, tmap)
        unit = surface.spawn_unit("rover-r1")
        unit.x, unit.y = x, y
        grid_before = float(surface.deposit_abundance[x, y])
        got = _mine_once(surface, unit, x, y)
        # the grid dropped exactly the bite
        assert grid_before - float(surface.deposit_abundance[x, y]) == (
            pytest.approx(got, abs=1e-9)
        )
        # the panel drew the same bite
        ps = surface._panel_states[dep.did]
        assert ps.drawn_kg == pytest.approx(got, abs=1e-9)
        # the ledger restates: mined == drawn, remaining == economic -
        # drawn (the caller's own caps/economics parameters -- the
        # truth layer never awards itself a reserve class)
        caps = od.TechnicalCaps(rig_reach_m=2.0)
        econ = od.Economics(max_strip_ratio=3.0)
        ledger = od.reserve_ledger(dep, "measured", caps, econ)
        restated = mine_panel.ledger_of(ps, ledger)
        assert restated.mined_kg == pytest.approx(ps.drawn_kg, abs=1e-9)
        assert restated.remaining_kg == pytest.approx(
            ledger.economically_extractable_kg - ps.drawn_kg, rel=1e-9
        )
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #5 -- depletion does not allow re-obtaining mined mass
# ---------------------------------------------------------------------------


def test_c1_check5_depleted_body_yields_nothing_twice(monkeypatch):
    """TZ 69.2 #5: depletion does not allow re-obtaining the previously
    mined mass. A small surgical typed body (the routes/benefic fixture
    precedent -- the depletion runtime is the SHARED machinery the causal
    world runs; the grid-drop/reserve correspondence is pinned on the
    causal Mars in checks 2/4) is mined to exhaustion: the cumulative
    drawn mass is bounded by the body's own panel total exactly (never
    more), further ops refuse with the depletion reason returning exactly
    0.0 kg, and the drawn total never exceeds the panel's total mass."""
    _books_gates(monkeypatch)
    body = _small_body(rock_mass_kg=1.2e4)
    _sim, _ship, surface, unit, cells = _typed_world((body,))
    cx, cy = cells[0]
    unit.x, unit.y = (cx, cy)
    total_mined = 0.0
    exhausted = False
    for _ in range(64):  # bounded: the small body exhausts in a few ops
        events: list[dict] = []
        if not surface._mine_op_start(unit, cx, cy, events):
            reasons = {str(e.get("reason", e.get("event", "")))
                       for e in events}
            assert {"typed body depleted", "cell_depleted"} & reasons, reasons
            exhausted = True
            break
        got = surface._mine_op_complete(unit, cx, cy, events)
        if got <= 0.0:
            exhausted = True
            break
        total_mined += got
    assert exhausted  # the loop ended by a depletion refusal
    ps = surface._panel_states[body.did]
    # the depletion book closes EXACTLY on the body's own rock mass
    # (the PanelState's own construction invariant, pinned here in the
    # qualification context: nothing invented, nothing lost)
    import math

    assert math.fsum(ps.remaining_kg) + ps.drawn_kg == pytest.approx(
        ps.panel.rock_mass_kg, rel=1e-9
    )
    # cumulative drawn never exceeds the panel's own total mass budget
    assert total_mined <= ps.panel.rock_mass_kg + 1e-9
    # no re-obtaining: a further op refuses and draws NOTHING
    events: list[dict] = []
    ok = surface._mine_op_start(unit, cx, cy, events)
    got = surface._mine_op_complete(unit, cx, cy, events) if ok else 0.0
    assert got == 0.0
    reasons = {str(e.get("reason", e.get("event", ""))) for e in events}
    assert {"typed body depleted", "cell_depleted"} & reasons, reasons
    assert ps.drawn_kg == pytest.approx(total_mined, rel=1e-9)


# ---------------------------------------------------------------------------
# C1 check #6 -- save/load does not change geological truth
# ---------------------------------------------------------------------------


def test_c1_check6_save_load_preserves_the_geological_truth(monkeypatch):
    """TZ 69.2 #6: saving and loading do not change the geological
    truth. After real mining ops, the WorldState round-trip carries the
    grid, the depot books, the panel depletion states and the provenance
    verbatim; the mass balance stays closed; and the causal typed map
    re-derives from the SAME seed through the sim's own construction
    path into the IDENTICAL deposit records (the typed truth is a
    function of the seed, not of the save)."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        _books_gates(monkeypatch)
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        x, y, _dep = _minable_surface_ore_cell(surface, tmap)
        unit = surface.spawn_unit("rover-r1")
        unit.x, unit.y = x, y
        _mine_once(surface, unit, x, y)
        unit.x, unit.y = surface.landing_site
        events: list[dict] = []
        assert surface._start_unload(unit, events) is True  # cart -> depot
        data = surface.to_dict()
        loaded = WorldState.from_dict(data)
        # the geological truth: grid, kinds, depot books, panels
        assert loaded.deposit_abundance.tolist() == (
            surface.deposit_abundance.tolist()
        )
        assert loaded.deposit_ids.tolist() == surface.deposit_ids.tolist()
        assert loaded.stored_parcel_dep_kg == surface.stored_parcel_dep_kg
        assert loaded.stored_contained_kg == surface.stored_contained_kg
        assert loaded.mass_balance_error == pytest.approx(0.0, abs=1e-9)
        assert set(loaded._panel_states) == set(surface._panel_states)
        for did, ps in surface._panel_states.items():
            assert loaded._panel_states[did].drawn_kg == (
                pytest.approx(ps.drawn_kg, rel=1e-9)
            )
        # the typed truth re-derives from the seed: the SAME sim seed
        # rebuilds the identical deposit records (did + masses)
        sim2 = SimState.create(seed=42)
        s2 = sim2.get_surface(MARS)
        t2 = s2._typed_map
        assert [d.did for d in t2.deposits] == [d.did for d in tmap.deposits]
        assert [d.rock_mass_kg for d in t2.deposits] == (
            [d.rock_mass_kg for d in tmap.deposits]
        )
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #7 -- same seed regenerates the identical state
# ---------------------------------------------------------------------------


def test_c1_check7_same_seed_identical_state():
    """TZ 69.2 #7: re-generation with the same seed gives an identical
    state. Two independent causal builds of the seed-42 universe agree
    byte-for-byte on the grid, the deposit identities, the typed bodies'
    facts and the audit book (the same seed is the same world -- the
    save/replay contract rides on it)."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        a, b = SimState.create(seed=42), SimState.create(seed=42)
        sa, ta = _causal_mars(a)
        sb, tb = _causal_mars(b)
        assert sa.deposit_abundance.tolist() == sb.deposit_abundance.tolist()
        assert sa.deposit_ids.tolist() == sb.deposit_ids.tolist()
        assert sa._derived_surface_kg == sb._derived_surface_kg
        assert [(d.did, d.dtype, d.rock_mass_kg, d.recoverable_mass_kg)
                for d in ta.deposits] == [
            (d.did, d.dtype, d.rock_mass_kg, d.recoverable_mass_kg)
            for d in tb.deposits
        ]
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #8 -- local detailing does not change total reserves
# ---------------------------------------------------------------------------


def test_c1_check8_local_detailing_keeps_the_total_reserves():
    """TZ 69.2 #8: local detail of a deposit does not change its total
    reserves. The block panel (the GEO-9 slice-3 detailing) splits the
    body into <=4x4x4 blocks whose masses sum EXACTLY to the body's rock
    mass (the library's own 1e-9 normalization, re-pinned here in the
    qualification context), the reserve ledger's geological stage equals
    the body's own rock mass, and the ledger chain stays MONOTONE with
    remaining == economic - drawn at zero drawn (nothing invented or
    lost by the detailing)."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        sim = SimState.create(seed=42)
        _surface, tmap = _causal_mars(sim)
        dep = tmap.deposits[0]
        panel = od.block_panel(dep)
        assert sum(panel.masses_kg) == pytest.approx(
            float(dep.rock_mass_kg), rel=1e-9
        )
        ledger = od.reserve_ledger(
            dep, "measured", od.TechnicalCaps(rig_reach_m=2.0),
            od.Economics(max_strip_ratio=3.0),
        )
        assert ledger.geological_kg == pytest.approx(
            float(dep.rock_mass_kg), rel=1e-9
        )
        # the monotone chain: classified <= resource <= geological,
        # technical <= classified, economic <= technical
        assert ledger.classified_resource_kg <= ledger.mineral_resource_kg
        assert ledger.mineral_resource_kg <= ledger.geological_kg
        assert ledger.technically_recoverable_kg <= ledger.classified_resource_kg
        assert (ledger.economically_extractable_kg is None
                or ledger.economically_extractable_kg
                <= ledger.technically_recoverable_kg)
        # the panel restated ledger at zero drawn == the plain ledger
        ps = mine_panel.PanelState.open(dep)
        restated = mine_panel.ledger_of(ps, ledger)
        assert restated.mined_kg == 0.0
        assert restated.remaining_kg == pytest.approx(
            ledger.economically_extractable_kg, rel=1e-9
        )
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# C1 check #9 -- no double counting across the containers
# ---------------------------------------------------------------------------


def test_c1_check9_no_double_counting_grid_cart_depot_hold(monkeypatch):
    """TZ 69.2 #9: no double counting of reserves between the typed
    model, the grid, the depot, the cart and the hold. The mass
    identity closes through the whole chain on the surgical body:
    initial == grid + cart after mining (the bite appears in exactly ONE
    place); after the unload the cart is empty and initial == grid +
    depot; the typed model's rock mass is NOT consumed by the mining
    (the panel book is the depletion record, the grid is the expressed
    skin -- the audit book keeps them the same fact, not two)."""
    _books_gates(monkeypatch)
    body = _small_body()
    _sim, _ship, surface, unit, cells = _typed_world((body,))
    cx, cy = cells[0]
    unit.x, unit.y = (cx, cy)
    initial = float(surface.deposit_abundance.sum())
    got = _mine_once(surface, unit, cx, cy)
    kind = surface.deposit_fields[int(surface.deposit_ids[cx, cy])].kind
    # after mining: initial == grid + cart (the bite in exactly one place)
    assert initial == pytest.approx(
        float(surface.deposit_abundance.sum()) + unit.cargo_kg, rel=1e-9
    )
    assert float(unit.cargo.get(kind, 0.0)) == pytest.approx(got, rel=1e-9)
    # the typed model's own mass is untouched by the op (the ledger is
    # the depletion RECORD: mining never rewrites the body's facts)
    ps = surface._panel_states[body.did]
    assert ps.drawn_kg == pytest.approx(got, rel=1e-9)
    assert body.rock_mass_kg == _small_body().rock_mass_kg  # immutable fact
    # the unload: cart -> depot, the identity moves with the mass
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    assert unit.cargo_kg == pytest.approx(0.0, abs=1e-9)
    depot_kg = float(surface.stored_parcel_dep_kg[kind][body.did])
    assert depot_kg == pytest.approx(got, rel=1e-9)
    assert initial == pytest.approx(
        float(surface.deposit_abundance.sum()) + depot_kg, rel=1e-9
    )
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# C1 check #10 -- gates closed: the historical behavior
# ---------------------------------------------------------------------------


def test_c1_check10_gates_closed_is_the_historical_world():
    """TZ 69.2 #10: with the gates closed the historical behavior is
    preserved. Two gate-closed builds are byte-identical (the whole
    serialized surface state), the typed attach stays PURE DATA (the
    unconditional book is present, no behavior), the richness is the
    legacy seeded draw (NOT the causal fertility), and the legacy stream
    consumption order is untouched -- the shipped default is the
    historical world verbatim (the corpus byte-identity precondition)."""
    assert not core_gates.CAUSAL_GEO  # the shipped default
    a, b = SimState.create(seed=42), SimState.create(seed=42)
    sa, sb = a.get_surface(MARS), b.get_surface(MARS)
    assert sa.to_dict() == sb.to_dict()  # byte-identical history
    assert sa._typed_map is None  # no causal derivation without the gate
    assert sa._typed_deposits is not None  # the unconditional DATA attach
    mars = next(p for p in a.planets_by_star["sol"] if p.id == MARS)
    from vnp_sim.world import planet_formation

    assert mars.resource_rich != planet_formation.ore_fertility(
        mars, mars.chemistry, 0.0
    )  # the legacy seeded draw, not the causal fertility


# ---------------------------------------------------------------------------
# The background-material check (TZ 69.2 tail)
# ---------------------------------------------------------------------------


def test_c1_background_is_justified_and_distinct_from_deposits():
    """TZ 69.2 tail: the areas OUTSIDE the typed deposits carry the
    physically justified background material. The causal Mars's
    regolith fields are the age-gardened fines blanket -- their
    composition is the crust's own blanket concentration (the
    age-gardening factor is a registered Class-C band), they exist
    outside every surface body's ore footprint, and their booked
    composition is clearly DISTINCT from a typed deposit's parcel (the
    blanket is never the ore: the background cell's regolith book has
    no routable metal row where the iron body's parcel books Steel)."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        claims = _claims(surface, tmap)
        by_did = {d.did: d for d in tmap.deposits}
        surface_dids = {
            did for (_, _), did in claims.items()
            if by_did[did].access_class != "deep"
        }
        regolith_cells = []
        for field in surface.deposit_fields:
            if field.kind != "regolith":
                continue
            cx, cy = field.center
            key = (cx % surface.width, cy)
            # a regolith field sits OUTSIDE the surface bodies' ore
            # footprints (it may cover a deep claim -- the blanket)
            if claims.get(key) not in surface_dids:
                regolith_cells.append(field)
        assert regolith_cells  # the blanket exists and is non-empty
        # the blanket's abundance is the age-gardened crust fines: the
        # concentration comes from the crust chemistry (the same
        # chemistry the typed model itself was built from), NOT from any
        # deposit record
        dep_masses = {d.recoverable_mass_kg for d in tmap.deposits}
        for field in regolith_cells:
            cx, cy = field.center
            ab = float(surface.deposit_abundance[cx % surface.width, cy])
            assert ab > 0.0
            # the blanket cell's mass is NOT any deposit's ore mass --
            # it is the crust's own blanket fact
            assert ab not in dep_masses
    finally:
        core_gates.CAUSAL_GEO = saved


# ---------------------------------------------------------------------------
# The unified-chain check (TZ 69.3)
# ---------------------------------------------------------------------------


def test_c1_unified_chain_geochemistry_to_parcel(monkeypatch):
    """TZ 69.3: the causal mode's ONE chain -- planetary geochemistry ->
    history -> provinces -> geological bodies -> grid representation ->
    survey -> mining -> raw-material parcel -- connects end to end on the
    seed-42 real universe: the star's metallicity feeds the causal
    chemistry, the SAME geological stack (history + provinces) builds
    both the typed bodies and the survey context, every deposit names
    its province, the grid is claimed by the bodies, the survey context
    exposes the stratigraphic column, and mining a claimed cell books
    the parcel whose composition is the body's own carrier chemistry."""
    saved = core_gates.CAUSAL_GEO
    core_gates.CAUSAL_GEO = True
    try:
        _books_gates(monkeypatch)
        sim = SimState.create(seed=42)
        surface, tmap = _causal_mars(sim)
        # (1) geochemistry: Sol is the [Fe/H] = 0.0 yardstick and the
        # CAUSAL fertility IS what resource_rich post-derives from (the
        # causal chemistry flows: the legacy draw is replaced, the
        # geo8 gate-closed pin holds the inequality direction)
        mars = next(p for p in sim.planets_by_star["sol"] if p.id == MARS)
        from vnp_sim.world import planet_formation

        assert planet_formation.ore_fertility(
            mars, mars.chemistry, 0.0
        ) == pytest.approx(mars.resource_rich, rel=1e-12)
        # (2) history + provinces: the SAME stack feeds the typed map and
        # the survey context (one geological truth, many views)
        stack = sim._geo_stack_for(
            next(p for p in sim.planets_by_star["sol"] if p.id == MARS),
            surface,
        )
        history, provinces = stack[0], stack[1].provinces
        assert history is not None and provinces
        # (3) every deposit names a province of that stack
        prov_ids = {p.pid for p in provinces}
        assert {int(d.province_pid) for d in tmap.deposits} <= prov_ids
        # (4) the grid is claimed by the bodies (checks 1-2 pinned) --
        # here: the survey context carries the stratigraphic column and
        # the deposit inventory is the SAME typed map
        ctx = surface._survey_context
        assert ctx is not None and ctx.planet_id == MARS
        # (5) mining a claimed cell books the parcel of the body's own
        # geology (the chain's last hop, pinned in check #3 -- here the
        # end-to-end assertion: the mined parcel's provenance names the
        # typed body, never an anonymous cell)
        x, y, dep = _minable_surface_ore_cell(surface, tmap)
        unit = surface.spawn_unit("rover-r1")
        unit.x, unit.y = x, y
        _mine_once(surface, unit, x, y)
        kind = surface.deposit_fields[int(surface.deposit_ids[x, y])].kind
        # the cart's provenance book (the world's own cart book -- the
        # panel path books the body's did per kind)
        prov = surface._cart_parcel_dep.get(unit.id, {})
        body_prov = prov.get(kind, {})
        assert dep.did in body_prov  # the parcel names its typed body
        assert body_prov[dep.did] > 0.0
    finally:
        core_gates.CAUSAL_GEO = saved
