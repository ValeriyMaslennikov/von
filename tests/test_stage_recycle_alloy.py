"""TZ-STAGE-OBJECTS slice 7 (§6.6): the per-alloy stage recycling.

Pinned here (the formulas were FIXED BEFORE CODE, commit 8b9880c):
- the DESIGNED stage's composition is a pure function of the EXISTING
  books: the tank shell credits the genome's tank material at the clean
  wall share (1 / TANK_FEED_FACTOR), the engine cluster credits the
  FAB_SPECS drive_module MIX the refit pays to build a module (the
  anti-amplification rule: the recycle credit MIRRORS the build price --
  100% catalog SiC would mint SiC from nothing through the
  remelt->refit cycle), the mechanism share (2%) + the tank's feed share
  + the bus remainder book as the untyped MIXED slot; the composition
  sums to dry_kg EXACTLY by construction;
- recycle_stage on a designed stage books the clean alloys into the new
  typed `alloy_scrap` partition slot and the mixed share into the
  legacy untyped `scrap` (partition invariant extended and pinned);
  the uniform/genome-None paths keep the pre-slice untyped booking
  byte-identically (V-6 closed for designed stacks, legacy untouched);
- the per-alloy remelt (recycle_scrap with material): alloy_scrap[m] ->
  materials[m] with NO crustal dilution (the batch IS the alloy -- the
  ~1.2% Ti shell return of the untyped path was the V-6 over-price),
  the derived per-alloy remelt energy (remelt_prep_j_per_kg: the
  primary-energy ratio floored at unity, zero new constants), the same
  3% dross loss, the same proven-chain gate / wear / ledger stamp /
  V-9 / V-8b patterns, the additive ALLOY_REMELTED event;
- rebalance_after_take drains alloy_scrap with the scrap class -- AFTER
  the untyped share, BEFORE the refined materials;
- the protocol dispatcher routes the optional `material` field; the
  observation surfaces (stage_struct_view composition, chain-obs
  alloy_scrap) are additive-when-nonzero.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering import production as prod
from vnp_sim.engineering.components import TANK_FEED_FACTOR
from vnp_sim.engineering.probe import ENGINE_MODULE_KG
from vnp_sim.engineering.production import (
    FAB_SPECS,
    PROC_CHAIN_MIN,
    RECYCLE_LOSS_FRACTION,
    partitions_total,
    remelt_prep_j_per_kg,
)
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import (
    SEPARATION_MECHANISM_FRACTION,
    STAGE_MIXED,
    StageStructure,
    stage_composition,
)

SEED = 20261221


@pytest.fixture()
def alloy_sim(monkeypatch):
    """Gate OPEN + a built designed ion-cruise/NTP-bus child in orbit."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    parent = sim.ships["S-1"]
    parent.state = "ORBITING"
    from tests.conftest import DESIGNED_ION_NTP

    for _ in range(400):
        parent.hold_kg = 2_000_000.0
        parent.set_tanks(parent.fuel_cap_kg)
        if sim.build_child("S-1", design=dict(DESIGNED_ION_NTP)):
            break
    else:
        pytest.fail("the reference designed child never built (acceptance?)")
    child = sim.ships["S-1-c1"]
    child.state = "ORBITING"
    child.hold_kg = 0.0
    return sim, child


def _prove(sim: SimState, n: int = PROC_CHAIN_MIN) -> None:
    """Fill the ledger directly: the gate reads what the industry did."""
    rec = sim.chain_service_record
    for op in ("refine", "smelt", "fabricate"):
        rec[op] = rec.get(op, 0) + n


# ---------------- the composition: sources, invariant, honesty --------


def test_composition_mirrors_its_sources_and_sums_to_dry(alloy_sim) -> None:
    """The non-bus stage: every alloy share is DERIVED from a source
    table, nothing invented; the sum closes on dry_kg exactly."""
    _, child = alloy_sim
    struct = child.stage_structs[0]
    comp = stage_composition(struct, child.genome)
    mu = SEPARATION_MECHANISM_FRACTION
    clean = 1.0 - mu

    # The composition sums to the stage's structural mass EXACTLY.
    assert sum(comp.values()) == pytest.approx(struct.dry_kg, rel=1e-12)

    # Tank shell: the genome's tank material, the CLEAN WALL share only
    # (the feed factor covers insulation/baffles/feeds -- not alloy). The
    # tank alloy MERGES with the drive-module mix share of the same metal
    # (one Ti key: the shell wall + the Ti 45% of the cluster).
    tank_mat = child.genome.tank_material
    e_cluster = struct.engines_n * float(ENGINE_MODULE_KG[struct.family])
    mix = FAB_SPECS["drive_module"]["mix"]
    assert comp[tank_mat] == pytest.approx(
        struct.tank_shell_kg * clean / TANK_FEED_FACTOR
        + e_cluster * clean * mix.get(tank_mat, 0.0),
        rel=1e-12,
    )
    # Anti-amplification: the cluster credits the FAB mix the refit pays
    # (NOT the 100% catalog SiC of the hot-section declaration).
    for mat, frac in mix.items():
        expect = e_cluster * clean * frac
        if mat == tank_mat:
            expect += struct.tank_shell_kg * clean / TANK_FEED_FACTOR
        assert comp[mat] == pytest.approx(expect, rel=1e-12)
    # A non-bus stage IS shell + cluster: the mixed share is the mechanism
    # carve-out plus the tank's feed share, nothing else.
    assert comp[STAGE_MIXED] == pytest.approx(
        struct.dry_kg * mu
        + struct.tank_shell_kg * clean * (1.0 - 1.0 / TANK_FEED_FACTOR),
        rel=1e-12,
    )


def test_bus_stage_composition_carries_the_remainder_as_mixed(alloy_sim) -> None:
    """The bus stage: the hull/components remainder is NOT claimed as a
    known alloy -- conservative over-priced mixed (the bus never sheds,
    but the view publishes its honest recycle worth)."""
    _, child = alloy_sim
    struct = child.stage_structs[-1]
    comp = stage_composition(struct, child.genome)
    assert sum(comp.values()) == pytest.approx(struct.dry_kg, rel=1e-12)
    e_cluster = struct.engines_n * float(ENGINE_MODULE_KG[struct.family])
    rest = struct.dry_kg - struct.tank_shell_kg - e_cluster
    assert rest > 0.0  # the bus carries the hull/components remainder
    mu = SEPARATION_MECHANISM_FRACTION
    assert comp[STAGE_MIXED] == pytest.approx(
        struct.dry_kg * mu
        + struct.tank_shell_kg * (1.0 - mu) * (1.0 - 1.0 / TANK_FEED_FACTOR)
        + rest * (1.0 - mu),
        rel=1e-12,
    )


def test_r_negative_fallback_composition_still_closes(alloy_sim) -> None:
    """The §6.1 п.5 class (catalog hardware heavier than dry, reachable
    only via direct Genome paths): the proportional rescale keeps the
    composition positive and closing -- never a negative share."""
    _, child = alloy_sim
    struct = child.stage_structs[0]
    heavy = StageStructure(
        family=struct.family,
        dry_kg=struct.dry_kg / 2.0,  # halve the mass: shell+cluster > dry
        tank_shell_kg=struct.tank_shell_kg,
        propellant_cap_kg=struct.propellant_cap_kg,
        engines_n=struct.engines_n,
    )
    comp = stage_composition(heavy, child.genome)
    assert sum(comp.values()) == pytest.approx(heavy.dry_kg, rel=1e-12)
    assert all(v >= 0.0 for v in comp.values())


def test_unknown_genome_degrades_to_all_mixed(alloy_sim) -> None:
    """genome is None (a struct outside spawn) or a non-catalog tank
    name: the composition is UNKNOWN -- the whole mass books as mixed
    (the pre-slice untyped view, never an invented mix)."""
    _, child = alloy_sim
    struct = child.stage_structs[0]
    comp = stage_composition(struct, None)
    assert comp == {STAGE_MIXED: pytest.approx(struct.dry_kg, rel=1e-12)}


# ---------------- the booking: typed alloys + mixed, the invariant ----


def test_recycle_stage_books_typed_alloy_and_mixed(alloy_sim) -> None:
    """The designed recycle: clean alloys -> alloy_scrap, the mixed share
    -> the legacy untyped scrap; the partition invariant holds on the
    EXTENDED partition; the event keeps its payload."""
    sim, child = alloy_sim
    struct = child.stage_structs[0]
    share = struct.dry_kg
    dry0, hold0 = child.dry_kg, child.hold_kg
    assert sim.recycle_stage("S-1-c1") is True
    st = child.chain_stocks
    comp = stage_composition(struct, child.genome)
    typed = {m: kg for m, kg in comp.items() if m != STAGE_MIXED}
    # The typed table carries exactly the clean alloys...
    for mat, kg in typed.items():
        assert st["alloy_scrap"][mat] == pytest.approx(kg, rel=1e-9)
    # ...and nothing else; the mixed share rides the untyped slot.
    assert set(st["alloy_scrap"]) == set(typed)
    assert st["scrap"] == pytest.approx(comp[STAGE_MIXED], rel=1e-9)
    # Mass books: dry down, hold up the same kg (the ship-level ledger).
    assert child.dry_kg == pytest.approx(dry0 - share, rel=1e-9)
    assert child.hold_kg == pytest.approx(hold0 + share, rel=1e-9)
    # The partition invariant on the EXTENDED partition.
    assert partitions_total(st) == pytest.approx(child.hold_kg, rel=1e-9)
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_RECYCLED"]
    # The event field's contract is a 0.1-kg round (fleet.py). The pre-N25
    # redraw chain landed the fixture child's struct dry exactly on the
    # grid by luck; the night-25 chain (the bus-first launch pricing +
    # the landing-endowment contract) lands it off-grid (39740.847..) --
    # so the pin now exercises the rounding contract itself.
    assert ev and ev[0]["recycled_kg"] == pytest.approx(round(share, 1), rel=1e-12)


def test_uniform_recycle_stays_untyped_byte_identical(monkeypatch) -> None:
    """A uniform ship (no structs): the pre-slice untyped booking, the
    same numbers; alloy_scrap never materializes."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = SimState.create(seed=SEED)
    ship = sim.spawn_ship("U-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    ship.hold_kg = 0.0
    share = ship.dry_kg / ship.attached_stages
    assert sim.recycle_stage("U-1") is True
    st = ship.chain_stocks
    assert st["scrap"] == pytest.approx(share, rel=1e-9)
    assert not st.get("alloy_scrap")
    assert partitions_total(st) == pytest.approx(ship.hold_kg, rel=1e-9)


def test_genome_none_designed_struct_books_untyped(alloy_sim) -> None:
    """A designed ship whose genome vanished (a pre-genome pickle class)
    keeps the UNDATED honest path: everything books as untyped scrap."""
    sim, child = alloy_sim
    child.genome = None  # type: ignore[assignment]
    struct = child.stage_structs[0]
    share = struct.dry_kg
    assert sim.recycle_stage("S-1-c1") is True
    st = child.chain_stocks
    assert st["scrap"] == pytest.approx(share, rel=1e-9)
    assert not st.get("alloy_scrap")
    assert partitions_total(st) == pytest.approx(child.hold_kg, rel=1e-9)


# ---------------- the remelt: no crust dilution, derived energy ------


def test_remelt_credits_the_alloy_without_crustal_dilution(alloy_sim) -> None:
    """The V-6 closure: a known Ti batch returns ~97% as materials[Ti]
    -- the untyped path returned ~1.2% (the crustal dilution of ore)."""
    sim, child = alloy_sim
    sim.recycle_stage("S-1-c1")
    _prove(sim)
    sim.tick += 3_600_000  # the chain budget accrues with sim time
    st = child.chain_stocks
    ti0 = st["alloy_scrap"]["Ti-6Al-4V"]
    mtl0 = float(st.get("materials", {}).get("Ti-6Al-4V", 0.0))
    hold0 = child.hold_kg
    wear0 = child.plant_wear
    stamps0 = sim.chain_service_record.get("recycle", 0)
    assert sim.recycle_scrap("S-1-c1", None, "Ti-6Al-4V") is True
    ev = [e for e in sim.drain_events() if e["event"] == "ALLOY_REMELTED"]
    assert ev, "the remelt event is missing"
    # The batch from the BOOKS (the event payload is rounded to 0.1 kg --
    # one book, the exact arithmetic reads the stocks).
    batch = ti0 - float(st["alloy_scrap"].get("Ti-6Al-4V", 0.0))
    produced = batch * (1.0 - RECYCLE_LOSS_FRACTION)
    # The credited materials == the batch MINUS the honest dross loss --
    # NO crustal dilution anywhere (the V-6 over-price removed).
    assert st["materials"]["Ti-6Al-4V"] - mtl0 == pytest.approx(
        produced, rel=1e-6
    )
    assert st["alloy_scrap"]["Ti-6Al-4V"] == pytest.approx(ti0 - batch, rel=1e-6)
    # The loss leaves the ship; the partitions still close on the hold.
    assert child.hold_kg == pytest.approx(hold0 - (batch - produced), rel=1e-6)
    assert partitions_total(st) == pytest.approx(child.hold_kg, rel=1e-9)
    # The plant aged, the ledger stamped, the event carries the batch.
    assert child.plant_wear > wear0
    assert sim.chain_service_record.get("recycle", 0) == stamps0 + 1
    assert ev[0]["material"] == "Ti-6Al-4V"
    # The event payloads are rounded to 0.1 kg by the publisher -- pin the
    # SAME rounding of the exact books (one arithmetic, two views).
    assert ev[0]["produced_kg"] == round(produced, 1)
    assert ev[0]["loss_kg"] == round(batch - produced, 1)
    assert ev[0]["scrap_kg"] == round(batch, 1)
    # And the Ti return is the alloy's own ~97% per batch, not the ore's
    # crustal ~1.2% (the V-6 over-price the untyped feedstock path paid).
    assert produced / batch == pytest.approx(1.0 - RECYCLE_LOSS_FRACTION, rel=1e-9)
    assert produced / batch > 40.0 * prod.CRUST_FRACTION["Ti-6Al-4V"]
    # Drain the rest across windows: every kg of the typed stock credits
    # its 97% -- the loop closes (nothing stranded in the typed slot).
    for _ in range(4):
        sim.tick += 3_600_000
        sim.recycle_scrap("S-1-c1", None, "Ti-6Al-4V")
    assert float(st["alloy_scrap"].get("Ti-6Al-4V", 0.0)) <= 1e-9


def test_remelt_energy_derived_from_primary_ratios() -> None:
    """remelt_prep_j_per_kg: the primary-energy ratio as the class-B
    remelt-difficulty proxy, FLOORED at unity -- no alloy cheaper than
    today's flat conservative number; zero new constants."""
    base = prod.RECYCLE_PREP_J_PER_KG
    al = prod.SMELT_E_J_PER_KG["Al-6061-T6"]
    assert remelt_prep_j_per_kg("Al-6061-T6") == pytest.approx(base)
    # Steel's and copper's ratios sit BELOW unity: the floor keeps the
    # legacy number for every cheaper-than-Al alloy.
    assert remelt_prep_j_per_kg("Steel-304") == pytest.approx(base)
    assert remelt_prep_j_per_kg("Copper-C110") == pytest.approx(base)
    # Harder alloys pay their primary-energy ratio.
    for mat in ("Ti-6Al-4V", "SiC-ceramic"):
        expect = base * prod.SMELT_E_J_PER_KG[mat] / al
        assert remelt_prep_j_per_kg(mat) == pytest.approx(expect)
    # V-14 (2026-12-28): Al primary is now the SOURCED 50 MJ/kg (Hall-
    # Heroult 13-15 kWh/kg) -> the derived Ti prep is 0.6 * 60/50 =
    # 0.72 MJ/kg. The old 1.8 MJ/kg pinned the UNSOURCED Al=20 ratio; the
    # formula is unchanged, only the primary table became sourced. The
    # real Ti VAR remelt band is ~1-5 MJ/kg: the derived proxy sits at its
    # bottom edge -- conservative, and the formula (not the value) is the
    # registered class-B model.
    assert remelt_prep_j_per_kg("Ti-6Al-4V") == pytest.approx(0.72e6)
    # A non-smelted catalog name floors at the base (defensive; the
    # honest composition never produces such an alloy_scrap entry).
    assert remelt_prep_j_per_kg("PEEK-polymer") == pytest.approx(base)


def test_remelt_refusals_are_honest(alloy_sim) -> None:
    """Gate, typos, empty stock, and the same-window pacing."""
    sim, child = alloy_sim
    sim.recycle_stage("S-1-c1")
    child.state = "ORBITING"
    # Unproven industry: the process refuses before any stock moves.
    assert sim.recycle_scrap("S-1-c1", None, "Ti-6Al-4V") is False
    assert child.last_result == "process_not_proven"
    _prove(sim)
    # A typo is not a material.
    assert sim.recycle_scrap("S-1-c1", None, "Ti-666") is False
    assert child.last_result == "unknown_material"
    # An alloy with no stock refuses no_scrap (a DIFFERENT honest refusal
    # than the untyped no_scrap of an empty scrap pool).
    assert sim.recycle_scrap("S-1-c1", None, "Si-monocrystal") is False
    assert child.last_result == "no_scrap"
    # The same decision window has no budget left for a second pass
    # after a full-batch remelt: the honest pacing (plant_busy).
    sim.tick += 3_600_000
    assert sim.recycle_scrap("S-1-c1", None, "Ti-6Al-4V") is True
    assert sim.recycle_scrap("S-1-c1", None, "SiC-ceramic") is False
    assert child.last_result == "plant_busy"


def test_legacy_untyped_path_unchanged_by_the_material_param(alloy_sim) -> None:
    """recycle_scrap WITHOUT material: the pre-slice untyped numbers --
    feedstock at REFINED_PURITY, the SCRAP_RECYCLED event (not the
    remelt mirror); the material param never disturbs the legacy path."""
    sim, child = alloy_sim
    _book_untyped(child, 1_000.0)
    _prove(sim)
    sim.tick += 3_600_000
    hold0 = child.hold_kg
    assert sim.recycle_scrap("S-1-c1", 500.0) is True
    st = child.chain_stocks
    feed = 500.0 * (1.0 - RECYCLE_LOSS_FRACTION)
    assert st["feedstock"] == pytest.approx(feed, rel=1e-9)
    assert st["scrap"] == pytest.approx(500.0, rel=1e-9)
    assert child.hold_kg == pytest.approx(hold0 - (500.0 - feed), rel=1e-9)
    kinds = {e["event"] for e in sim.drain_events()}
    assert "SCRAP_RECYCLED" in kinds and "ALLOY_REMELTED" not in kinds


def _book_untyped(ship, kg: float) -> None:
    from vnp_sim.engineering.production import add_scrap

    ship.hold_kg += kg
    add_scrap(ship, kg)


# ---------------- the drain order and the observation ---------------


def test_drain_order_alloy_after_scrap_before_materials(monkeypatch) -> None:
    """rebalance_after_take drains ore -> feedstock -> scrap ->
    alloy_scrap -> materials -> spares: the least-processed mass leaves
    the ship first (a typed Ti batch is still scrap, just a KNOWN one)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    ship = type("S", (), {})()  # a bare books holder (the helper reads attrs)
    ship.hold_kg = 0.0
    ship.chain_stocks = {
        "ore": 100.0,
        "feedstock": 100.0,
        "scrap": 100.0,
        "alloy_scrap": {"Ti-6Al-4V": 100.0},
        "materials": {"Al-6061-T6": 100.0},
        "spares": {"seal_kit": 100.0},
    }
    prod.rebalance_after_take(ship, 350.0)
    st = ship.chain_stocks
    # 350 = ore 100 + feedstock 100 + scrap 100 + alloy 50: the typed
    # batch drains AFTER the untyped share, BEFORE the refined materials.
    assert (st["ore"], st["feedstock"], st["scrap"]) == (0.0, 0.0, 0.0)
    assert st["alloy_scrap"]["Ti-6Al-4V"] == pytest.approx(50.0)
    assert st["materials"]["Al-6061-T6"] == pytest.approx(100.0)
    prod.rebalance_after_take(ship, 100.0)
    assert float(st["alloy_scrap"].get("Ti-6Al-4V", 0.0)) <= 1e-9
    assert st["materials"]["Al-6061-T6"] == pytest.approx(50.0)
    assert st["spares"]["seal_kit"] == pytest.approx(100.0)


def test_stage_struct_view_publishes_the_composition(alloy_sim) -> None:
    """The per-stage view carries the composition additively; a uniform
    ship keeps the empty legacy view."""
    _, child = alloy_sim
    views = child.stage_struct_view()
    assert len(views) == 2
    for v, s in zip(views, child.stage_structs, strict=True):
        comp = stage_composition(s, child.genome)
        assert set(v["composition"]) == set(comp)
        assert sum(v["composition"].values()) == pytest.approx(
            s.dry_kg, abs=0.2  # the view rounds to 0.1 kg
        )
    # The uniform ship: NO structures, NO composition key (empty view).
    sim2 = SimState.create(seed=SEED)
    ship2 = sim2.spawn_ship("U-1", "sol", "sol-p1", is_bot=False)
    assert ship2.stage_struct_view() == ()


def test_chain_obs_publishes_alloy_scrap_additively(alloy_sim) -> None:
    """obs['chain'] carries the typed table ONLY while it is non-empty
    (the additive-when-nonzero pattern; the uniform dict is untouched)."""
    sim, child = alloy_sim
    obs = sim._bot_observation(child)
    assert "alloy_scrap" not in obs["chain"]
    sim.recycle_stage("S-1-c1")
    obs = sim._bot_observation(child)
    assert "alloy_scrap" in obs["chain"]
    assert obs["chain"]["alloy_scrap"]["Ti-6Al-4V"] > 0.0
    # Uniform: the chain dict gains nothing.
    sim2 = SimState.create(seed=SEED)
    ship2 = sim2.spawn_ship("U-1", "sol", "sol-p1", is_bot=False)
    ship2.state = "ORBITING"
    ship2.hold_kg = 0.0
    sim2.recycle_stage("U-1")
    obs2 = sim2._bot_observation(ship2)
    assert "alloy_scrap" not in obs2["chain"]


# ---------------- protocol, pickles, determinism ----------------------


def test_protocol_dispatcher_routes_the_material_field(alloy_sim) -> None:
    """The recycle_scrap verb gains the optional material payload; the
    dispatcher passes it through (ACTION_TYPES unchanged -- the verb is
    the existing one, additive payload only)."""
    from vnp_sim.ai.protocol import ACTION_TYPES

    assert "recycle_scrap" in ACTION_TYPES
    sim, child = alloy_sim
    sim.recycle_stage("S-1-c1")
    _prove(sim)
    sim.tick += 3_600_000
    before = float(child.chain_stocks["alloy_scrap"].get("Ti-6Al-4V", 0.0))
    sim.dispatch_bot_action(
        "S-1-c1", {"type": "recycle_scrap", "material": "Ti-6Al-4V"}
    )
    after = float(child.chain_stocks["alloy_scrap"].get("Ti-6Al-4V", 0.0))
    assert after < before  # routed: the remelt consumed the typed stock
    kinds = {e["event"] for e in sim.drain_events()}
    assert "ALLOY_REMELTED" in kinds


def test_pickle_round_trip_carries_the_typed_books(alloy_sim) -> None:
    """No new stored state on StageStructure (the composition is pure);
    the typed scrap table rides the stocks dict through save/load."""
    sim, child = alloy_sim
    sim.recycle_stage("S-1-c1")
    st = child.chain_stocks
    ti = st["alloy_scrap"]["Ti-6Al-4V"]
    restored = pickle.loads(pickle.dumps(child))
    assert restored.chain_stocks["alloy_scrap"]["Ti-6Al-4V"] == pytest.approx(ti)
    assert partitions_total(restored.chain_stocks) == pytest.approx(
        restored.hold_kg, rel=1e-9
    )
    # The struct object's stored fields, pinned: the slice-3 set plus the
    # slice-5 state, plus the B-1 / V-17 trio (2026-12-29, the design-side
    # reagent keys), plus the B-2 live stock (N32, 2026-12-31 -- the ONE
    # live field the stage owns; the composition itself stays pure), plus
    # the B-3 pair stock (N35, 2026-12-35 -- the oxidizer slot's live
    # field, 3-R default 0.0, single-slot stages never write it), plus
    # the B-4 local power record (N37/38, cycle 7 -- the StageEnergy
    # carrier; None = no local sources, the 3-R lazy default), plus the
    # B-8 own seal verdict (N38, cycle 9, 2026-12-38 -- `leak_frac`, the
    # bench-found STATE the leak debit/reseal/refit read; None = follows
    # the ship scalar, the 3-R lazy default, never an invented verdict),
    # plus the B-9 own wing degradation books (N38, cycle 9, 2026-12-38
    # -- `panel_dose`/`panel_health`, the aging driver's own pair and
    # the full-farm overhaul's reset; None = the wing follows the ONE
    # ship book, no invented age), plus the B-10 local fission hour
    # ledgers (N39, cycle 10, 2026-12-23 -- `reactor_s`, the staged
    # blocks' own operating-hours book + `reactor_announced`, the
    # once-emission set; None = no book = FRESH blocks, factor 1.0,
    # no invented age; the first electric burn materializes the zeros).
    fields = {f.name for f in StageStructure.__dataclass_fields__.values()}
    assert fields == {
        "family", "dry_kg", "tank_shell_kg", "propellant_cap_kg",
        "engines_n", "module_s", "modules_announced", "state",
        "propellant_kind", "propellant_kind_2", "propellant_cap_2_kg",
        "propellant_kg", "propellant_2_kg", "energy", "leak_frac",
        "panel_dose", "panel_health", "reactor_s", "reactor_announced",
    }


def test_recycle_paths_are_replay_deterministic(monkeypatch) -> None:
    """The composition/booking/remelt are pure accounting: the SAME seed
    replays the whole cycle byte-identically (the unit-level determinism
    pin; the fleet-level witness is the §53 anchor)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)

    def _run() -> tuple:
        sim = SimState.create(seed=SEED)
        sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
        parent = sim.ships["S-1"]
        parent.state = "ORBITING"
        from tests.conftest import DESIGNED_ION_NTP

        for _ in range(400):
            parent.hold_kg = 2_000_000.0
            parent.set_tanks(parent.fuel_cap_kg)
            if sim.build_child("S-1", design=dict(DESIGNED_ION_NTP)):
                break
        child = sim.ships["S-1-c1"]
        child.state = "ORBITING"
        child.hold_kg = 0.0
        sim.recycle_stage("S-1-c1")
        _prove(sim)
        for mat in ("Ti-6Al-4V", "SiC-ceramic"):
            sim.tick += 3_600_000
            sim.recycle_scrap("S-1-c1", None, mat)
        events = [
            (e["event"], e.get("ship_id"), e.get("material"), e.get("kg"))
            for e in sim.drain_events()
        ]
        st = child.chain_stocks
        return (
            events,
            sorted((m, round(v, 6)) for m, v in st["alloy_scrap"].items()),
            sorted((m, round(v, 6)) for m, v in st.get("materials", {}).items()),
            round(st["scrap"], 6),
            round(child.hold_kg, 6),
            round(child.plant_wear, 9),
        )

    assert _run() == _run()
