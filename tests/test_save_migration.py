"""CORE-1 variant B / B-6: the SAVE-MIGRATION pins (TZ-CORE-1-VARIANT-B
§5 item 6; the promised standalone migration document is
docs/MIGRATION-VARIANT-B.md).

The whole B-1..B-5 era grew its state with the 3-R pattern: a pickle
written BEFORE a slice carries NO instance attribute for the fields that
slice added, and the CURRENT class defaults / first-touch migrations make
it resume honestly -- no invented age, no invented stock, no eager
rewrite. Pinned here on genuine pickle round trips (the era strip below
reproduces the EXACT __dict__ a pre-slice pickle carries):

- FULL-ERA: a designed mixed stack (xenon ion cruise + LH2/LOX chemical
  pair + LH2 NTP bus, a local fission block, live stocks) stripped of
  EVERY B-era attribute -- structs and genome -- unpickles into the
  "bus tank carries it" world: the pool maps onto the BUS tank
  bit-exactly, every other stage reads 0.0, the kinds degrade to
  "storable"/""/0.0 caps, the local power resolves to the zero
  sentinel, one burn and one landing fire on the bus tank alone, and a
  re-pickle round trip is view-identical;
- the ERA LATTICE: strip one slice's fields at a time -- each single
  default (B-5 empty tuples, the B-4 sentinel, the B-3 O/F
  redistribution, the B-2 pool seeding) holds INDEPENDENTLY of the rest;
- UNIFORM: an era-stripped uniform ship never grows structs and keeps
  the "the pool IS the implicit bus tank" semantics bit-exactly (the
  anchors' fleets are uniform -- their resume is byte-identical by
  construction).

Two honest staging notes read off the kernel:

- the Ship itself carries NO B-era instance fields: the migration's
  bookkeeping marker IS the per-struct `__dict__` key
  (Ship._seed_stage_stocks_once, sim.py), and `Ship.fuel_kg` is the
  PRE-SLICE pool state the migration CONSUMES -- it is kept, never
  stripped (the pool==sum invariant the era preserves);
- the birth channel honestly REFUSES a kinded child from a storable
  parent (the B-5b substance gate, economy.py), so the kinded stacks
  are staged by direct spawn_ship(genome=...) -- the test_substance_v4
  idiom -- while the plain designed lattice cases ride the conftest
  birth channel (the `designed_child` fixture).
"""

from __future__ import annotations

import pickle
import sys

import pytest

sys.path.insert(0, ".")

from dataclasses import replace

from vnp_sim.universe.genome import Genome, design_fingerprint
from vnp_sim.universe.propulsion import (
    CHEM_STAGE_O_F,
    ignition_burn_kg,
)
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import STAGE_ENERGY_NONE

SEED = 20261239
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

# The EXACT __dict__ a pickle written before each slice carried. The
# StageStructure is a mutable dataclass: `del` drops the instance key and
# every read falls to the CLASS default the current dataclass defines --
# the byte shape pickle.load itself produces from a pre-slice archive.
B1_STRUCT_FIELDS = ("propellant_kind", "propellant_kind_2", "propellant_cap_2_kg")
B2_STRUCT_FIELDS = ("propellant_kg",)
B3_STRUCT_FIELDS = ("propellant_2_kg",)
B4_STRUCT_FIELDS = ("energy",)
B8_STRUCT_FIELDS = ("leak_frac",)
B9_STRUCT_FIELDS = ("panel_dose", "panel_health")
B10_STRUCT_FIELDS = ("reactor_s", "reactor_announced")
# The Genome is FROZEN: the dataclass __delattr__ raises, so the strip
# goes through the base implementation (object.__delattr__) -- the same
# instance-key removal an old archive performs on load.
B4_GENOME_FIELDS = ("stage_power",)
B5_GENOME_FIELDS = ("stage_tank_kinds",)


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _strip_structs(ship, fields: tuple[str, ...]) -> None:
    """Drop the era's instance keys off every stage struct (3-R staging)."""
    for st in ship.stage_structs:
        for f in fields:
            st.__dict__.pop(f, None)


def _strip_genome(ship, fields: tuple[str, ...]) -> None:
    """Drop the era's instance keys off the (frozen) genome."""
    for f in fields:
        object.__delattr__(ship.genome, f)


def _kinds_genome(
    fams: tuple[str, ...],
    kinds: tuple[str, ...],
    power: tuple[tuple[float, int, float], ...] = (),
) -> Genome:
    """A designed stack with declared substances / local power records
    (the B-5/B-4 genome fields; direct spawn is the staging idiom because
    the birth channel refuses kinded children from a storable parent)."""
    return Genome(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=fams,
        stage_fuel_frac=(0.25, 0.30, 0.45)[: len(fams)],
        stage_tank_kinds=kinds,
        stage_power=tuple(power),
        traits=dict(TRAITS),
    )


def _spawn_kinded(
    sim: SimState,
    ship_id: str,
    fams: tuple[str, ...],
    kinds: tuple[str, ...],
    power: tuple[tuple[float, int, float], ...] = (),
):
    sim.spawn_ship(
        ship_id,
        "eps-eri",
        "eps-eri-p1",
        is_bot=False,
        genome=_kinds_genome(fams, kinds, power),
    )
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


def _era_ship(sim: SimState, ship_id: str = "E-1"):
    """The FULL-era stack: a xenon ion cruise over an LH2/LOX chemical
    pair over an LH2 NTP bus, one local fission block on the cruise stage,
    spawned and fully tanked by the fill policy (the honest B-2 state)."""
    ship = _spawn_kinded(
        sim,
        ship_id,
        fams=(ION, CHEM, NTP),
        kinds=("xenon", "LH2", "LH2"),
        power=((0.0, 1, 0.0), (0.0, 0, 0.0), (0.0, 0, 0.0)),
    )
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _stocks(ship) -> list[float]:
    return [ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))]


# --- the FULL-ERA pin -------------------------------------------------------


def test_full_era_strip_unpickles_into_the_bus_tank_policy_and_flies() -> None:
    """THE B-6 acceptance: every B-era instance attribute removed at once
    (exactly what a pre-B-1 pickle carries) resumes through the lazy
    defaults -- the bus-tank policy, the storable degenerate, the zero
    energy sentinel -- and the craft still burns and lands."""
    sim = _sim()
    ship = _era_ship(sim, "E-1")
    bus = ship.bus_stage_index  # == 2: the LAST stage is the landing bus
    pool = ship.fuel_kg
    # the modern state the strip erases back to the B-1 era:
    assert [st.propellant_kind for st in ship.stage_structs] == [
        "xenon",
        "LH2",
        "LH2",
    ]
    assert ship.stage_structs[1].propellant_kind_2 == "LOX"
    assert ship.stage_local_supply_w(0, 0.0) == pytest.approx(100_000.0)
    assert sum(_stocks(ship)) == pool  # the modern pool is the tanks' sum

    _strip_structs(
        ship,
        B1_STRUCT_FIELDS + B2_STRUCT_FIELDS + B3_STRUCT_FIELDS + B4_STRUCT_FIELDS
        + B8_STRUCT_FIELDS + B9_STRUCT_FIELDS + B10_STRUCT_FIELDS,
    )
    _strip_genome(ship, B5_GENOME_FIELDS + B4_GENOME_FIELDS)
    # the Ship keeps its PRE-SLICE pool field: the migration's SOURCE (no
    # B-era Ship instance fields exist -- the marker is the struct keys)
    assert ship.fuel_kg == pool
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["E-1"]

    # 1) the bus-tank policy: the pool maps onto the BUS tank, every other
    #    stage reads 0.0, the sum is preserved BIT-exactly (no invented,
    #    no destroyed stock -- the first read SEEDS once)
    assert r.genome.stage_tank_kinds == () and r.genome.stage_power == ()
    assert r.stage_fuel_kg(0) == 0.0
    assert r.stage_fuel_kg(1) == 0.0
    assert r.stage_fuel_kg(bus) == pool  # bit-exact, not approx
    assert r.fuel_kg == pool
    assert sum(_stocks(r)) == r.fuel_kg
    # the documented TRANSITIONAL state: an old save's pool was never
    # per-tank clamped, so the bus legitimately sits above its design cap
    # in this one read -- it drains by burns and never fills again until
    # it is under the cap (sim.py _seed_stage_stocks_once)
    assert r.stage_fuel_kg(bus) > r.stage_fuel_cap_kg(bus)
    # idempotence rides the struct keys: the seed wrote them back
    assert all("propellant_kg" in st.__dict__ for st in r.stage_structs)

    # 2) the B-1 degenerate: kinds/caps read the class defaults
    assert [st.propellant_kind for st in r.stage_structs] == [
        "storable",
        "storable",
        "storable",
    ]
    assert all(st.propellant_kind_2 == "" for st in r.stage_structs)
    assert all(st.propellant_cap_2_kg == 0.0 for st in r.stage_structs)

    # 3) the B-4 lazy default: the record resolves to the ZERO sentinel
    #    (no invented hardware; the accessor never migrates)
    assert all(st.stage_energy() == STAGE_ENERGY_NONE for st in r.stage_structs)
    assert r.stage_local_supply_w(0, 1361.0) == 0.0
    assert r.stage_local_supply_w(None, 1361.0) == 0.0

    # 3a) the B-10 lazy default: a struct WITHOUT the ledger reads None
    #     (fresh blocks, factor 1.0 -- no invented age, no migration)
    assert all(st.reactor_s is None for st in r.stage_structs)
    assert all("reactor_s" not in st.__dict__ for st in r.stage_structs)
    # 3b) the B-8 lazy default: a struct WITHOUT the verdict reads None
    #     ("never benched per-stage" -- the leak follows the ship scalar;
    #     no invented verdict) and the wire publishes no leak key
    assert all(st.stage_leak_frac() is None for st in r.stage_structs)
    books0 = restored._bot_observation(r)["ship"]["stage_books"]
    assert all("leak_pct" not in b for b in books0)

    # 4) the observation surfaces stay readable and honest: the books read
    #    through the canonical accessor (seeding rides it), the wire
    #    degrades to the storable degenerate, no era keys appear
    books = restored._bot_observation(r)["ship"]["stage_books"]
    assert [b["propellant_kind"] for b in books] == ["storable"] * 3
    assert all("propellant_kind_2" not in b for b in books)
    assert all("has_source" not in b for b in books)
    assert [b["spent"] for b in books] == [True, True, False]
    view = r.to_view(restored.tick, restored)
    assert view["fuel_kinds"] == ["storable"]
    bp = r.blueprint_view(restored)
    assert all(row["propellant_kind"] == "storable" for row in bp["stages"])
    assert all(row["propellant_kind_2"] is None for row in bp["stages"])

    # 5) one BURN works: the empty auxiliaries are IN DEFICIT, the ticket
    #    re-prices on the bus tank alone and debits ONLY it
    # N53 (V-19): the REAL ignition stack (the riding bus tank included --
    # the empty auxiliaries ride as dry mass); the re-price mirror is the
    # ignition form on the bus chemistry.
    ignition = r.dry_kg + r.hold_kg + r.fuel_kg
    booking = r.book_cluster_burn(ignition, 500.0, 1.0)
    assert booking is not None
    fire, fuel_req, _ue_eff, _thrust_eff, _demand = booking
    assert fire == (bus,)
    assert fuel_req == pytest.approx(
        ignition_burn_kg(ignition, 500.0, r.stage_ue_ms(bus)),
        rel=1e-9,
    )
    bus_before = r.stage_fuel_kg(bus)
    r.draw_cluster_fuel(fire, 1.0, fuel_req)
    assert r.stage_fuel_kg(0) == 0.0 and r.stage_fuel_kg(1) == 0.0
    assert bus_before - r.stage_fuel_kg(bus) == pytest.approx(fuel_req, rel=1e-9)
    assert sum(_stocks(r)) == pytest.approx(r.fuel_kg, abs=1e-9)

    # 6) one LANDING works: the surface tickets fire the BUS stage and the
    #    D-15 transfer (empty auxiliaries) pays the rover grant from the
    #    bus tank too -- or the kernel refuses honestly on the ticket
    bus_before = r.stage_fuel_kg(bus)
    ok = restored.deploy("E-1")
    if ok:
        assert r.state == "LANDED"
        assert r.stage_fuel_kg(0) == 0.0 and r.stage_fuel_kg(1) == 0.0
        assert r.stage_fuel_kg(bus) < bus_before
    else:
        assert r.last_result == "not_enough_fuel"
    assert sum(_stocks(r)) == pytest.approx(r.fuel_kg, abs=1e-9)

    # 7) the RE-PICKLE round trip: load -> re-pickle -> load is
    #    view-identical; the once-seeded stocks now ride the pickle
    #    NATIVELY (a pickle written by THIS code carries the new fields;
    #    the energy/kind fields stay lazily resolved -- never materialized)
    again = pickle.loads(pickle.dumps(restored))
    s2 = again.ships["E-1"]
    assert s2.to_view(again.tick, again) == r.to_view(restored.tick, restored)
    assert s2.stage_struct_view() == r.stage_struct_view()
    assert all("propellant_kg" in st.__dict__ for st in s2.stage_structs)
    assert all("energy" not in st.__dict__ for st in s2.stage_structs)
    assert all(st.stage_energy() == STAGE_ENERGY_NONE for st in s2.stage_structs)
    assert s2.fuel_kg == r.fuel_kg
    # the B-8 verdict stays lazily resolved too: nothing in this resume
    # benched or resealed anything, so the structs never materialize it
    assert all("leak_frac" not in st.__dict__ for st in s2.stage_structs)
    assert all(st.stage_leak_frac() is None for st in s2.stage_structs)


# --- the ERA LATTICE: one slice's default at a time ---------------------------


def test_lattice_b5_only_strip_reads_the_empty_tuples() -> None:
    """Only the B-5 genome field removed: the genome reads the class
    default () (substance-blind, the empty-tuples byte shape, the same
    fingerprint as a plain design); the BUILT structs keep their kinds --
    stored state is never re-derived from the genome at load."""
    sim = _sim()
    ship = _spawn_kinded(sim, "L-B5", fams=(ION, NTP), kinds=("xenon", "LH2"))
    _strip_genome(ship, B5_GENOME_FIELDS)
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["L-B5"]
    g = r.genome
    assert g.stage_tank_kinds == ()  # the CLASS default
    assert "stage_tank_kinds" not in g.as_dict()  # the empty byte shape
    assert design_fingerprint(g) == design_fingerprint(replace(ship.genome, stage_tank_kinds=()))
    # the structs are the BUILT hardware: their kinds ride the pickle
    assert [st.propellant_kind for st in r.stage_structs] == ["xenon", "LH2"]


def test_lattice_b4_only_strip_resolves_the_zero_sentinel(
    designed_child,
) -> None:
    """Only the B-4 fields removed (genome records + struct records): the
    stage that flew on its own local fission block now reads the ZERO
    sentinel -- no invented hardware, exactly the pre-B-4 resume. The
    stack rides the conftest birth channel with the B-4 design key
    merged in (a local SP-100 block on the ion cruise stage; apply_design
    forces the bus record to zeros)."""
    sim = _sim()
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    child = designed_child(sim, stage_power=[[0.0, 1, 0.0]])
    child.state = "ORBITING"
    assert child.genome.stage_power[0] == (0.0, 1, 0.0)
    assert child.stage_local_supply_w(0, 0.0) == pytest.approx(100_000.0)
    _strip_genome(child, B4_GENOME_FIELDS)
    _strip_structs(child, B4_STRUCT_FIELDS)
    restored = pickle.loads(pickle.dumps(sim))
    rchild = restored.ships["S-1-c1"]
    rchild.state = "ORBITING"
    assert rchild.genome.stage_power == ()
    assert "stage_power" not in rchild.genome.as_dict()
    assert all(st.stage_energy() == STAGE_ENERGY_NONE for st in rchild.stage_structs)
    assert rchild.stage_local_supply_w(0, 0.0) == 0.0
    assert rchild.stage_local_supply_w(None, 1361.0) == 0.0
    books = restored._bot_observation(rchild)["ship"]["stage_books"]
    assert all("has_source" not in b for b in books)


def test_lattice_b3_only_strip_re_runs_the_of_redistribution() -> None:
    """Only the B-3 field removed (the B-2 one-slot convention staged
    first): the first read REDISTRIBUTES the one-slot stock into the
    LOX/LH2 pair by the catalog O/F -- the pair sum equals the one-slot
    stock BIT-exactly, the burnable stock is preserved verbatim."""
    sim = _sim()
    ship = _spawn_kinded(sim, "L-B3", fams=(CHEM, NTP), kinds=("LH2", "LH2"))
    ship.set_tanks(0.0, per_stage=(7_000.0, 100_000.0))
    st = ship.stage_structs[0]  # the chemical stage carries the pair
    assert st.propellant_kind_2 == "LOX"
    # the B-2-era convention: the WHOLE stage stock in the one field the
    # old code knew (the pool still sums the same 7 t)
    one_slot = st.propellant_kg + st.propellant_2_kg
    st.propellant_kg = one_slot
    _strip_structs(ship, B3_STRUCT_FIELDS)
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["L-B3"]
    st_r = r.stage_structs[0]
    assert "propellant_2_kg" not in st_r.__dict__  # the pickle kept the strip
    # the first read redistributes: 7000 one-slot -> 1000 fuel + 6000 ox
    eff = r.stage_fuel_kg(0)
    assert eff == pytest.approx(one_slot)
    assert st_r.propellant_kg == pytest.approx(one_slot / (1.0 + CHEM_STAGE_O_F))
    assert st_r.propellant_2_kg == pytest.approx(one_slot - one_slot / (1.0 + CHEM_STAGE_O_F))
    # the pair sum is the one-slot stock BIT-exactly (the complement
    # construction: ox = total - fuel)
    assert st_r.propellant_kg + st_r.propellant_2_kg == one_slot


def test_lattice_b2_only_strip_maps_the_pool_onto_the_bus_tank(
    designed_child,
) -> None:
    """Only the B-2 field removed on a plain designed child (the honest
    pre-B-2 production shape): the pool maps onto the BUS tank
    bit-exactly, the auxiliary reads 0.0 -- and the bus legitimately
    sits above its design cap in the transitional read."""
    sim = _sim()
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    child = designed_child(sim)
    child.state = "ORBITING"
    # stage a RICH pre-B-2 save: the old pool was never per-tank clamped,
    # and the fill policy put the auxiliary's 25% share aboard too
    child.set_tanks(child.fuel_cap_kg)
    pool = child.fuel_kg
    bus = child.bus_stage_index
    assert child.stage_fuel_kg(1 - bus) > 0.0  # the fill policy filled the auxiliary
    _strip_structs(child, B2_STRUCT_FIELDS)
    restored = pickle.loads(pickle.dumps(sim))
    rchild = restored.ships["S-1-c1"]
    # the first read SEEDS: bus = pool, the auxiliary 0.0, the sum bit-exact
    assert rchild.stage_fuel_kg(1 - bus) == 0.0
    assert rchild.stage_fuel_kg(bus) == pool  # bit-exact
    assert rchild.fuel_kg == pool
    assert sum(rchild.stage_fuel_kg(j) for j in range(2)) == pool
    # the transitional over-full bus (an old save's pool was never
    # per-tank clamped): the birth had filled the auxiliary's 25% too
    assert rchild.stage_fuel_kg(bus) > rchild.stage_fuel_cap_kg(bus)
    # idempotent: the seed marker is the struct key, no ship-level flag
    assert all("propellant_kg" in st.__dict__ for st in rchild.stage_structs)


def test_lattice_b8_only_strip_follows_the_ship_scalar() -> None:
    """Only the B-8 verdict removed: the accessor reads the CLASS default
    None ("never benched per-stage") and every leak consumer falls back to
    the ship scalar -- the debit takes the exact legacy scalar total, the
    reseal prices the aggregate stages, the wire publishes no leak key.
    The struct never materializes the field on resume (idempotent)."""
    sim = _sim()
    ship = _era_ship(sim, "L-B8")
    # a post-B-8 birth WOULD carry numbers; stage the pre-slice shape by
    # hand: the verdicts stripped, the scalar keeps the aggregate verdict
    _strip_structs(ship, B8_STRUCT_FIELDS)
    ship.tank_leak_frac = 0.04
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["L-B8"]
    assert all(st.stage_leak_frac() is None for st in r.stage_structs)
    assert all("leak_frac" not in st.__dict__ for st in r.stage_structs)
    # the debit: the firing set is all-None -> the exact legacy scalar
    # total split by the flow shares (bit-exact, not approx)
    fire = r.burn_set_stages(None)
    shares = r.cluster_flow_shares(fire, 1.0)
    priced = 10_000.0
    before = [r.stage_fuel_kg(j) for j in range(len(r.stage_structs))]
    leaked = restored._charge_leak(r, priced, fire, shares)
    assert leaked == 0.04 * priced  # bit-exact: frac * max(0, priced)
    after = [r.stage_fuel_kg(j) for j in range(len(r.stage_structs))]
    for k, j in enumerate(fire):
        assert before[j] - after[j] == pytest.approx(
            leaked * shares[k], rel=1e-9, abs=1e-6
        )
    assert r.leaked_kg == pytest.approx(leaked)
    # the wire keeps the pre-slice shape: no leak key on any stage
    books = restored._bot_observation(r)["ship"]["stage_books"]
    assert all("leak_pct" not in b for b in books)


def test_lattice_b10_only_strip_reads_fresh_blocks() -> None:
    """Only the B-10 ledger removed: the struct reads the CLASS default
    None (FRESH blocks -- factor 1.0 in the supply arithmetic, no invented
    age), the first bank materializes from ZEROS, and the wire honestly
    publishes 0.0 hours / 0 failed on the fresh book."""
    sim = _sim()
    ship = _era_ship(sim, "L-B10")
    st0 = ship.stage_structs[0]
    # a WORN book (a real electric burn on the ion cruise stage banks it)
    t_worn = ship.burn_time_s(
        100.0, 1_000.0, thrust_n=ship.stage_thrust_n(0), stage=0
    )
    assert st0.reactor_s is not None and st0.reactor_s == [t_worn]
    supply_worn = ship.stage_local_supply_w(0, 0.0)
    assert supply_worn == 100_000.0  # one alive block, nowhere near thr
    # stage the pre-slice shape: the ledger keys removed by hand
    _strip_structs(ship, B10_STRUCT_FIELDS)
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["L-B10"]
    rst0 = r.stage_structs[0]
    # the class default: NO book, NO migration, no invented age
    assert rst0.reactor_s is None
    assert "reactor_s" not in rst0.__dict__
    assert rst0.stage_reactor_alive() == 1  # fresh: factor 1.0
    assert r.stage_local_supply_w(0, 0.0) == supply_worn  # bit-identical
    # the wire: the B-10 keys still publish on the FRESH book (honest 0.0)
    books = restored._bot_observation(r)["ship"]["stage_books"]
    assert books[0]["local_reactor_blocks"] == 1
    assert books[0]["local_reactor_hours"] == 0.0
    assert books[0]["local_reactor_failed"] == 0
    # the blueprint row mirrors the same fresh honesty
    row0 = r.blueprint_view(restored)["stages"][0]
    assert row0["local_reactor_blocks"] == 1
    assert row0["local_reactor_hours"] == 0.0
    assert row0["local_reactor_failed"] == 0
    # the first bank after the strip starts from ZEROS (the worn age is
    # GONE with the book -- never invented back)
    t_fresh = r.burn_time_s(
        100.0, 1_000.0, thrust_n=r.stage_thrust_n(0), stage=0
    )
    assert t_fresh == t_worn  # the physics is the same clock
    assert rst0.reactor_s == [t_fresh]


# --- the UNIFORM pin ---------------------------------------------------------


def test_uniform_era_stripped_ship_keeps_the_pool_paths_bit_exact() -> None:
    """An era-stripped UNIFORM ship (no stage structs at all) keeps its
    legacy paths BIT-EXACT: the pool IS the one implicit bus tank, the
    primitives take the exact legacy single-float branches, no era keys
    appear in the views (the anchors' fleets are uniform -- their resume
    is byte-identical by construction)."""
    sim = _sim()
    sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships["U-1"]
    assert ship.stage_structs == ()  # uniform: nothing to strip on structs
    ship.state = "ORBITING"
    _strip_genome(ship, B5_GENOME_FIELDS + B4_GENOME_FIELDS)
    restored = pickle.loads(pickle.dumps(sim))
    u = restored.ships["U-1"]
    assert u.genome.stage_tank_kinds == () and u.genome.stage_power == ()
    assert u.stage_structs == ()  # never grows stage structs
    u.set_tanks(123_000.0)
    assert u.fuel_kg == 123_000.0  # the pool assignment itself
    assert u.stage_fuel_kg(0) == 123_000.0  # the pool IS the implicit bus tank
    u.draw_tanks_ordered(3_000.0)
    assert u.fuel_kg == 120_000.0  # the exact legacy single subtraction
    placed = u.fill_stage_tanks(30.0)
    assert placed == 30.0 and u.fuel_kg == 120_030.0
    assert u.stage_fill_room_kg() == u.fuel_cap_kg - u.fuel_kg
    u.fuel_kg = 100_000.0
    u.draw_stage_fuel(0, 40_000.0)
    assert u.fuel_kg == 60_000.0
    u.fuel_kg = 100_000.0
    u.draw_cluster_fuel((), 1.0, 40_000.0)
    assert u.fuel_kg == 60_000.0
    # the era never leaks into the uniform wire shape (byte-identical keys)
    view = u.to_view(restored.tick, restored)
    assert "fuel_kinds" not in view and "stage_families" not in view
    assert "stage_books" not in restored._bot_observation(u)["ship"]
    # and the re-pickle round trip keeps the pool untouched
    again = pickle.loads(pickle.dumps(restored))
    assert again.ships["U-1"].fuel_kg == 60_000.0
    assert again.ships["U-1"].stage_structs == ()
