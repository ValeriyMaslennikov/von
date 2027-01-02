"""MFG-1 (TZ-MANUFACTURING-SYSTEM section 5, night 75): the RUNTIME batch
battery -- the material batch wired end to end through SimState.

The unit batteries (tests/test_mfg1_batches.py, tests/test_mfg1_catalog.py)
pin the entity and the catalog as pure libraries; this battery pins the
WIRING the TZ's stage-B completion criterion demands ("the production
system accepts and stores materials with real composition, quality and
history"):

- the E2E chain mine -> depot -> load_depot -> refine -> smelt produces a
  material BATCH with the drawn share's DEPOSIT provenance, the booked
  product mass and the honest realized purity; the ledger is a PROVENANCE
  VIEW of the materials mass (never a second mass ledger);
- the TZ's own rule (5.2): two batches of one material are NOT
  automatically identical -- the mined batch vs the REMELT batch of the
  same alloy differ in origin, deposits and purity class;
- the fabricate consumption drains the batch ledger FIFO with the same
  mix the materials pool pays;
- the hold-take drains the deposit book proportionally (no phantom
  deposits);
- the gates-closed default: no key is ever created, the payload shape is
  exactly historical (byte-identical corpus);
- save/load replays the ledger identically; two identical runs produce
  identical ledgers (determinism).
"""

from __future__ import annotations

import pickle

import pytest

from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery as rf
from vnp_sim.engineering.matbatch import ledger_mass
from vnp_sim.universe import sim as sim_mod
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.state import WorldState

SEED = 20261208


# ---------------- Fixture: a typed world with magnetite bodies --------------


def _deposit(did: str, center: tuple[int, int], **kw) -> od.DepositModel:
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


@pytest.fixture
def typed_sim(monkeypatch):
    """A typed world + a landed ship: mined magnetite parcels sit in the
    depot with their deposit provenance (the test_benefic_runtime
    precedent, trimmed to tonight's chain)."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim, ship, surface = _fresh_sim()
    mag_xys = _cells_of(surface, "metal_ore", 200.0, 4)
    _attach(surface, *(
        _deposit(f"test#d{i:03d}", xy) for i, xy in enumerate(mag_xys)
    ))
    unit = surface.spawn_unit("rover-1")
    mined = 0.0
    for xy in mag_xys:
        unit.x, unit.y = xy
        mined += _mine_once(surface, unit, *xy)
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    return sim, ship, surface, mined, mag_xys


def _window(sim, ship) -> None:
    """A fresh power-pacing window for a chain verb (the E2E precedent)."""
    ship.chain_tick = sim.tick
    sim.tick += 100_000


# ---------------- Section 1: the E2E batch chain ------------------------------


def test_e2e_load_refine_smelt_creates_the_batch(typed_sim) -> None:
    """load_depot -> refine -> smelt: the produced mass becomes a batch
    whose deposits are the drawn share of the FEED provenance, whose
    purity is the booked share of the produced mass, and whose mass keeps
    the ledger == the materials pool (the provenance VIEW invariant)."""
    sim, ship, surface, mined, _xys = typed_sim
    assert sim.load_depot(ship.id) is True
    # the ship-side deposit book carries the depot draw's provenance
    dep_book = dict(ship.hold_ore_dep_kg)
    assert sum(dep_book.values()) == pytest.approx(
        float(ship.chain_stocks["ore"]), abs=1e-6
    )
    assert set(dep_book) == {f"test#d{i:03d}" for i in range(4)}
    # refine: the drawn share moves ore -> feedstock
    _window(sim, ship)
    assert sim.refine_ore(ship.id) is True
    fdep = dict(ship.feed_dep_kg)
    assert sum(fdep.values()) > 0.0
    assert sum(fdep.values()) <= sum(dep_book.values()) + 1e-9
    # smelt: the produced mass becomes a BATCH
    _window(sim, ship)
    events: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    payload = next(kw for n, kw in events if n == "MATERIALS_SMELTED")
    assert "batch_id" in payload and "batch_purity" in payload
    produced = float(ship.chain_stocks["materials"]["Steel-304"])
    assert produced > 0.0
    store = ship.chain_stocks["mat_batches"]
    steel = [b for b in store if b["material"] == "Steel-304"]
    assert len(steel) == 1
    b = steel[0]
    # the batch IS the produced mass, exactly (the provenance view of the
    # pool -- one ledger, one mass)
    assert b["mass_kg"] == pytest.approx(produced, rel=1e-9)
    assert b["bid"] == payload["batch_id"]
    assert 0.0 < b["purity"] <= 1.0
    assert b["purity"] == pytest.approx(payload["batch_purity"], abs=1e-4)
    assert b["phase"] == "bulk-ingot"
    assert b["planet_id"] == ship.planet_id
    # the drawn share's deposit provenance (mass-weighted by the drawn
    # fraction) -- exactly the rows that left the feed book
    drawn_total = sum(b["deposits"].values())
    assert drawn_total > 0.0
    assert set(b["deposits"]) <= {f"test#d{i:03d}" for i in range(4)}
    # the ledger keeps the invariant: batch mass == pool mass
    assert ledger_mass(store, "Steel-304") == pytest.approx(produced, rel=1e-9)


def test_the_two_batches_rule_mined_vs_remelt(typed_sim) -> None:
    """TZ 5.2: two batches of ONE material are NOT automatically
    identical. The mined batch (deposit provenance, realized purity) and
    the remelt batch (scrap origin, purity 1.0 -- the remelt output IS the
    alloy) differ in origin, deposits and purity class."""
    sim, ship, surface, mined, _xys = typed_sim
    assert sim.load_depot(ship.id) is True
    _window(sim, ship)
    assert sim.refine_ore(ship.id) is True
    _window(sim, ship)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    store = ship.chain_stocks["mat_batches"]
    mined_batch = [b for b in store if b["material"] == "Steel-304"][0]
    # the remelt: seeded alloy scrap of the same alloy + the proven ledger
    ship.chain_stocks.setdefault("alloy_scrap", {})["Steel-304"] = 400.0
    sim.chain_service_record = {
        "refine": prod.PROC_CHAIN_MIN,
        "smelt": prod.PROC_CHAIN_MIN,
        "fabricate": prod.PROC_CHAIN_MIN,
    }
    _window(sim, ship)
    assert sim.recycle_scrap(ship.id, material="Steel-304") is True
    remelt = [b for b in store if b["material"] == "Steel-304"][-1]
    # the TZ's own rule: same material, DIFFERENT facts
    assert remelt["bid"] != mined_batch["bid"]
    assert remelt["route"] == ["scrap-remelt"]
    assert remelt["deposits"] == {}
    assert remelt["purity"] == 1.0
    assert remelt["purity_class"] == "remelt-alloy-B"
    assert mined_batch["deposits"] != {}
    assert mined_batch["route"] != remelt["route"]
    # the ledger holds BOTH as distinct facts, and the mass invariant
    # rides the pool (mined produced + remelt produced)
    pool = float(ship.chain_stocks["materials"]["Steel-304"])
    assert ledger_mass(store, "Steel-304") == pytest.approx(pool, rel=1e-9)


def test_fabricate_drains_the_ledger_fifo(typed_sim) -> None:
    """The fabricate consumption drains the batch ledger with the SAME mix
    the materials pool pays: the Steel batch's mass drops by exactly the
    mix's Steel share and the payload carries the drawn bids."""
    sim, ship, surface, _mined, _xys = typed_sim
    # mine 20 more cells of magnetite so the Steel pool covers a whole
    # seal kit (the kit is tank-sized: ~951 kg of Steel at this hull)
    unit = surface.spawn_unit("rover-2")
    extra = _cells_of(surface, "metal_ore", 200.0, 24)
    for xy in extra:
        unit.x, unit.y = xy
        _mine_once(surface, unit, *xy)
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    assert sim.load_depot(ship.id) is True
    _window(sim, ship)
    assert sim.refine_ore(ship.id) is True
    _window(sim, ship)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    store = ship.chain_stocks["mat_batches"]
    batch = next(b for b in store if b["material"] == "Steel-304")
    pre = batch["mass_kg"]
    # seed the OTHER materials of a seal_kit so the verb can run (the
    # ledger holds only the Steel batch -- the others draw short, the
    # honest boundary)
    ship.chain_stocks["materials"]["Al-6061-T6"] = 5_000.0
    ship.chain_stocks["materials"]["Glass-borosilicate"] = 5_000.0
    _window(sim, ship)
    events: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    wear_pre = float(ship.plant_wear)
    assert sim.fabricate_part(ship.id, "seal_kit") is True
    payload = next(kw for n, kw in events if n == "PART_FABRICATED")
    assert payload["batches"] == [batch["bid"]]
    assert "batch_deposits" in payload  # the drawn share's provenance
    mix, _electronics, _waste, _wear = prod.fab_needs(
        "seal_kit", float(ship.chain_stocks["spares"]["seal_kit"]),
        wear_pre,
    )
    drawn_expected = mix["Steel-304"]
    batch2 = next(b for b in store if b["material"] == "Steel-304")
    assert pre - batch2["mass_kg"] == pytest.approx(drawn_expected, rel=1e-6)
    # the provenance view invariant survives the draw
    pool = float(ship.chain_stocks["materials"]["Steel-304"])
    assert ledger_mass(store, "Steel-304") == pytest.approx(pool, rel=1e-9)


def test_hold_take_drains_the_deposit_book_proportionally(typed_sim) -> None:
    """A plain hold take drains the deposit book at the same fraction --
    no phantom deposits survive on mass that left the ship."""
    sim, ship, surface, _mined, _xys = typed_sim
    assert sim.load_depot(ship.id) is True
    pre_dep = dict(ship.hold_ore_dep_kg)
    pre_hold = float(ship.hold_kg)
    take = pre_hold * 0.4
    ship.hold_kg = max(0.0, ship.hold_kg - take)
    prod.rebalance_after_take(ship, take)
    post_dep = ship.hold_ore_dep_kg
    for did, v in pre_dep.items():
        assert post_dep.get(did, 0.0) == pytest.approx(
            v * 0.6, rel=1e-6
        )
    assert sum(post_dep.values()) <= pre_hold - take + 1e-6


def test_gates_closed_books_nothing(typed_sim) -> None:
    """The default-gate contract: with the books gate CLOSED the smelt
    still runs (PROD_CHAIN is open) but NO batch key exists, the payload
    carries no batch fields and the dep books stay empty -- the corpus
    stays byte-identical."""
    sim, ship, surface, _mined, _xys = typed_sim
    # books closed: reload the fixture chain without the typed gate
    rf.TYPED_MINING = False
    try:
        assert sim.load_depot(ship.id) is True
        assert ship.hold_ore_dep_kg == {}
        _window(sim, ship)
        assert sim.refine_ore(ship.id) is True
        assert ship.feed_dep_kg == {}
        _window(sim, ship)
        events: list[tuple[str, dict]] = []
        orig = sim._emit

        def capture(name: str, **kw) -> None:
            events.append((name, kw))
            orig(name, **kw)

        sim._emit = capture
        assert sim.smelt_materials(ship.id, "Steel-304") is True
        payload = next(kw for n, kw in events if n == "MATERIALS_SMELTED")
        assert "batch_id" not in payload
        assert "batch_purity" not in payload
        assert "batch_deposits" not in payload
        assert "mat_batches" not in ship.chain_stocks
    finally:
        rf.TYPED_MINING = True


def test_save_load_replays_the_ledger(typed_sim) -> None:
    """The batch ledger survives save/load IDENTICALLY (a pickle round-trip
    -- the ship's chain_stocks ride the state blob) and two identical
    runs produce identical ledgers (determinism)."""
    import json

    def _run() -> list[dict]:
        # a FRESH typed world per run (the fixture's own state must not
        # leak between the two)
        rf.TYPED_MINING = True
        prod.PROD_CHAIN = True
        sim, ship, surface = _fresh_sim()
        mag = _cells_of(surface, "metal_ore", 200.0, 4)
        _attach(surface, *(
            _deposit(f"test#d{i:03d}", xy) for i, xy in enumerate(mag)
        ))
        unit = surface.spawn_unit("rover-1")
        for xy in mag:
            unit.x, unit.y = xy
            _mine_once(surface, unit, *xy)
        unit.x, unit.y = surface.landing_site
        events: list[dict] = []
        assert surface._start_unload(unit, events) is True
        assert sim.load_depot(ship.id) is True
        _window(sim, ship)
        assert sim.refine_ore(ship.id) is True
        _window(sim, ship)
        assert sim.smelt_materials(ship.id, "Steel-304") is True
        return ship.chain_stocks["mat_batches"]

    # deterministic: two fresh runs agree exactly (json-comparable)

    first = _run()
    second = _run()
    assert json.dumps(first, sort_keys=True) == json.dumps(
        second, sort_keys=True
    )
    sim, ship, surface, _mined, _xys = typed_sim
    assert sim.load_depot(ship.id) is True
    _window(sim, ship)
    assert sim.refine_ore(ship.id) is True
    _window(sim, ship)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    ledger = ship.chain_stocks["mat_batches"]
    blob = pickle.dumps(sim)
    back = pickle.loads(blob)
    ship2 = back.ships[ship.id]
    assert ship2.chain_stocks["mat_batches"] == ledger
    # the partitions invariant still closes (the batches are a VIEW --
    # never a second mass ledger)
    assert prod.partitions_total(ship2.chain_stocks) == pytest.approx(
        float(ship2.hold_kg), abs=1e-6
    )
    # and the reloaded ledger is still consumable
    assert ledger_mass(ship2.chain_stocks["mat_batches"], "Steel-304") > 0.0
