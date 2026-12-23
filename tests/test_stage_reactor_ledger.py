"""B-10 / TZ-CORE-1-VARIANT-B §14 pins (cycle 10, night 39): the PER-STAGE
LOCAL reactor-block hour LEDGERS.

The §13 p.6 registered remainder, closed: a designed stage's LOCAL fission
blocks (the B-4 `StageEnergy.reactor_blocks` record) are discrete
SP-100-class hardware with their OWN hour ledgers -- aging and dying EXACTLY
like the ship-level blocks (PHASE 3-R), never the eternal factor 1.0. This
is the TDD pin matrix written BEFORE the kernel (the proven night-38
discipline): every pin below targets the §14 contract, exercised through
the EXISTING public API only (spawn, burn_time_s, stage_local_supply_w,
the fleet announcement scan, stage_books, blueprint_view).

The contract, one section per pin letter (§14 p.7 items (a)-(j)):

1. FIELDS: `StageStructure.reactor_s: list[float] | None = None` (the 3-R
   None sentinel, the `panel_dose` pattern: None = NO book = FRESH blocks,
   factor 1.0, no invented age, no migration; the first bank materializes
   [0.0] * rec.reactor_blocks and accrues into it) plus
   `StageStructure.reactor_announced: set[int]` (the once-emission book,
   the `modules_announced` pattern). The rating and the hard-fail threshold
   are the ONE ship-level source (propulsion.py REACTOR_RATED_S /
   REACTOR_FAIL_FRACTION -- a second table is banned).
2. BANKING: an ELECTRIC burn (reactor_load_w > 0.0) banks t into the SHIP
   ledger verbatim AND into the FIRING stages' own local ledgers (the fire
   set, else the whole attached set, FIXED ascending j); alive entries
   only (dead bank nothing -- reactor_bank_seconds semantics); non-electric
   families and blockless stages bank nothing; CHAINS never touch the
   local ledgers (the ship bus feeds chains, a local section feeds only
   its own burns -- the registered decision, not a forgotten seam).
3. THETA: the stage_local_supply_w fission term reads the stage's ALIVE
   block count (a None ledger reads every booked block alive -- bit-identical
   for every pre-B-10 stack and every uniform ship); the local bus_kw clamp
   unchanged; a dead block delivers 0 W -- theta deepens, the chain cannot
   be sped up by dead hardware.
4. EVENT: the fleet §15 announcement point extends the ENGINE_MODULE_
   FAILED slice-3 pattern -- the designed scan walks the stages and a
   crossing block emits REACTOR_BLOCK_FAILED with block_idx (the LOCAL
   ledger index), stage (ADDITIVE; its absence = the ship ledger -- the
   uniform stream byte-identical), hours, alive_left (that stage's own
   alive local blocks) and alive_ship (the ship-ledger alive count);
   announced ONCE; uniform ships keep the flat ship-level scan verbatim.
5. OBSERVABILITY: stage_books on a blocks-carrying stage publish
   `local_reactor_hours` (max-worn/3600, rounded 2) and
   `local_reactor_failed` (the dead count) ADDITIVELY; blockless stages
   and every uniform surface gain NO keys (the anchor fleets are uniform
   -- their evolution_report is byte-identical by construction); a
   blueprint stage row with blocks carries local_reactor_blocks +
   the hours/failed pair, uniform rows stay unchanged.

Uniform byte-identity is the invariant under every pin: a DESIGNED-stack
slice may not move one bit of any uniform book, event or view.
"""

from __future__ import annotations

import pickle
import sys

import pytest

sys.path.insert(0, ".")

from dataclasses import replace

from tests.test_stage_power import TRAITS, _power_genome, _sim, _spawn

from vnp_sim.engineering.production import chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import REACTOR_FAIL_FRACTION, REACTOR_RATED_S
from vnp_sim.universe.sim import SimState, _reactor_block_kw_w

# The families of the reference stacks (the test_stage_power idiom): the
# ion cruise stage books the LOCAL fission blocks, the NTP bus books
# nothing local (R2: the hull IS the bus stage -- the ship-level genome
# fields are its record).
ION = "electric-ion"
NTP = "nuclear-thermal"
# The ONE ship-level threshold source (contract p.1: no second table).
THR = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
KW = _reactor_block_kw_w()


def _blocked(sim: SimState, ship_id: str, blocks: int = 2, ship_blocks: int = 0):
    """The standard designed stack: `blocks` LOCAL fission blocks on the
    ion cruise stage, the NTP bus record forced to zeros (the B-4 idiom);
    `ship_blocks` additionally books SHIP-level blocks (the bus's own
    3-R ledger -- the contrast book of the chain pins)."""
    genome = _power_genome(((0.0, blocks, 0.0), (0.0, 0, 0.0)))
    if ship_blocks:
        genome = replace(genome, reactor_blocks=ship_blocks)
    return _spawn(sim, ship_id, genome)


def _uniform(sim: SimState, ship_id: str, reactor_blocks: int = 0):
    """The uniform craft: no stage structs at all, the flat ship books --
    the legacy 3-R path every anchor fleet flies."""
    return _spawn(
        sim,
        ship_id,
        Genome(
            engine_name=ION,
            stages=1,
            dry_kg=260_000.0,
            rover_count=2,
            fuel_frac=2.0,
            hold_frac=1.7,
            engines=2,
            reactor_blocks=reactor_blocks,
            traits=dict(TRAITS),
        ),
    )


def _twin_genome() -> Genome:
    """The isolation/determinism stack: TWO ion cruise stages, each with
    its own TWO local blocks, over the NTP bus -- two INDEPENDENT local
    ledgers in one craft (the bus record forced to zeros)."""
    return Genome(
        engine_name=ION,
        stages=3,
        dry_kg=500_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=(ION, ION, NTP),
        stage_fuel_frac=(0.25, 0.25, 0.50),
        stage_power=((0.0, 2, 0.0), (0.0, 2, 0.0), (0.0, 0, 0.0)),
        traits=dict(TRAITS),
    )


def _burn_hour(sim: SimState, ship, stage: int) -> float:
    """One ~1-hour ELECTRIC burn of `stage` (a small dv so no engine module
    crosses anything): returns the real seconds the burn banked."""
    m0 = ship.dry_kg + ship.hold_kg + 1_000.0
    t = ship.burn_time_s(
        2_000.0, 1_000.0, thrust_n=2_000.0 * m0 / 3_600.0, stage=stage
    )
    assert t == pytest.approx(3_600.0, rel=1e-9)
    return t


def _burn_minute(sim: SimState, ship, stage: int) -> float:
    """One ~1-minute ELECTRIC burn of `stage` (the freeze probe)."""
    m0 = ship.dry_kg + ship.hold_kg + 500.0
    t = ship.burn_time_s(
        2_000.0, 500.0, thrust_n=2_000.0 * m0 / 60.0, stage=stage
    )
    assert t == pytest.approx(60.0, rel=1e-9)
    return t


def _reactor_events(sim: SimState) -> list[dict]:
    return [
        e for e in sim.drain_events()
        if e.get("event") == "REACTOR_BLOCK_FAILED"
    ]


# ---------------- (a): materialization + the first-burn bit-identity --------


def test_fresh_blocks_stay_unbooked_until_the_first_burn_banks() -> None:
    """(a) The birth state is the 3-R None sentinel (NOT a materialized
    list): a fresh stage owns its blocks at factor 1.0 with no book, no
    invented age; the first ELECTRIC burn materializes [0.0]*n and banks
    the real seconds into every entry -- and the bus stage never grows a
    ledger for hardware it does not carry."""
    sim = _sim()
    ship = _blocked(sim, "R-1", blocks=2)
    st0, st1 = ship.stage_structs
    assert st0.reactor_s is None  # the sentinel, not [0.0, 0.0]
    assert st0.reactor_announced == set()
    assert st1.reactor_s is None  # the bus books nothing local (R2)
    # the fresh theta at a dead-dark station: the two booked blocks carry
    # the stage's burn alone, the exact pre-B-10 arithmetic
    demand = ship.electric_burn_demand_w(0)
    assert demand > 0.0
    theta0 = sim._burn_throttle_at(ship, 0, 0.0)
    assert theta0 == 1.0
    assert ship.stage_local_supply_w(0, 0.0) == 2 * KW
    # the first electric burn: [0.0]*2 materializes, both entries bank t
    t = ship.burn_time_s(
        100.0, 1_000.0, thrust_n=ship.stage_thrust_n(0), stage=0
    )
    assert t > 0.0
    assert st0.reactor_s == [t, t]  # 0.0 + t: bit-exact, no invented age
    assert st1.reactor_s is None
    # the SHIP ledger is not where stage hours go (no ship-level blocks)
    assert ship.reactor_s == []
    # (a) the theta path did NOT move: the alive-count term equals the
    # booked-count term while every block is below the threshold, so the
    # first burn changed no theta number (bit-identical)
    assert ship.stage_local_supply_w(0, 0.0) == 2 * KW
    assert sim._burn_throttle_at(ship, 0, 0.0) == theta0
    assert sim._burn_throttle_at(ship, 0, 0.0) == 1.0


def test_non_electric_burns_and_foreign_stages_bank_nothing() -> None:
    """(a) The banking gate is the ELECTRIC loading (reactor_load_w > 0):
    the NTP bus demands zero power, so its burn banks hours into its own
    modules but nothing into any reactor ledger -- and never materializes
    the neighbor stage's book."""
    sim = _sim()
    ship = _blocked(sim, "R-1", blocks=2)
    st0 = ship.stage_structs[0]
    assert ship.electric_burn_demand_w(1) == 0.0  # the NTP family
    # thrust_n=None prices the BUS cluster (the stage-1 burn's own thrust)
    ship.burn_time_s(2_000.0, 1_000.0, stage=1)
    assert st0.reactor_s is None  # a foreign family never touches the book
    assert ship.reactor_s == []


# ---------------- (b): death -- the 0 W pin + the once-emission ----------------


def test_dead_local_blocks_deliver_zero_watts_and_deepen_theta() -> None:
    """(b) A block past the ONE-SOURCE threshold is dead hardware: it
    delivers 0 W, the fission term reads the ALIVE count, theta deepens --
    the exact NUMBER through the same burn_throttle_factor arithmetic,
    down to the honest 0.0 refusal when the last block dies."""
    sim = _sim()
    ship = _blocked(sim, "R-1", blocks=3)
    st0 = ship.stage_structs[0]
    assert chain_power_w(ship, 0.0) == 0.0  # the ship bus carries nothing here
    bright = chain_power_w(ship, 1361.0)  # the farm at a bright station
    demand = ship.electric_burn_demand_w(0)
    # three fresh blocks: the count term is the booked count, theta passes
    assert ship.stage_local_supply_w(0, 0.0) == 3 * KW
    assert sim._burn_throttle_at(ship, 0, 0.0) == 1.0
    # two of the three past the threshold: 0 W each -- the alive count is
    # the term, the same s < THR edge the ship ledger uses
    st0.reactor_s = [THR, THR, 3_600.0]
    assert ship.stage_local_supply_w(0, 0.0) == 1 * KW
    theta_one = sim._burn_throttle_at(ship, 0, 0.0)
    assert theta_one == (chain_power_w(ship, 0.0) + 1 * KW) / demand
    assert 0.0 < theta_one < 1.0  # theta DEEPENED -- pin the honest number
    # the exact edge: s == THR is dead (alive means strictly below)
    st0.reactor_s = [THR - 1.0, THR, THR]
    assert ship.stage_local_supply_w(0, 0.0) == 1 * KW
    # the last block dies: the SAME kept refusal branch, 0 W
    st0.reactor_s = [THR, THR, THR]
    assert ship.stage_local_supply_w(0, 0.0) == 0.0
    assert sim._burn_throttle_at(ship, 0, 0.0) == 0.0
    # the local deaths never route into the SHIP bus (no cross_feed
    # hardware): the craft's chain supply did not move by one bit
    assert chain_power_w(ship, 1361.0) == bright


def test_the_crossing_announces_once_then_the_dead_block_freezes() -> None:
    """(b) The event fires ONCE per block (the announced set), the corpse
    banks nothing afterwards (reactor_bank_seconds semantics) and the
    re-scan stays silent -- the once-emission discipline of the ship
    ledger, extended to the stage's own book."""
    sim = _sim()
    ship = _blocked(sim, "R-1", blocks=2)
    st0 = ship.stage_structs[0]
    # a mid-life book: block 0 sits half an hour short of the threshold
    st0.reactor_s = [THR - 1_800.0, 0.0]
    _burn_hour(sim, ship, 0)  # the burn that kills block 0 while firing it
    assert st0.reactor_s[0] >= THR
    assert st0.reactor_s[1] == pytest.approx(3_600.0, rel=1e-9)
    # the announcement: exactly one event, the LOCAL index, the stage key
    sim._announce_module_failures(ship)
    evs = _reactor_events(sim)
    assert len(evs) == 1
    ev = evs[0]
    assert ev["stage"] == 0
    assert ev["block_idx"] == 0
    assert ev["hours"] == round(st0.reactor_s[0] / 3600.0, 2)
    assert ev["alive_left"] == 1  # THIS stage's own alive local blocks
    assert ev["alive_ship"] == ship.reactor_alive
    assert ship.reactor_alive == 0  # the ship ledger carries no blocks
    assert st0.reactor_announced == {0}
    # the re-scan is silent (the once-emission book)
    sim._announce_module_failures(ship)
    assert _reactor_events(sim) == []
    # the dead block BANKS NOTHING afterwards: the survivor alone accrues
    frozen = st0.reactor_s[0]
    _burn_minute(sim, ship, 0)
    assert st0.reactor_s[0] == frozen  # bit-exact: dead hardware rests
    assert st0.reactor_s[1] == pytest.approx(3_660.0, rel=1e-9)
    sim._announce_module_failures(ship)
    assert _reactor_events(sim) == []  # still silent: no resurrection


# ---------------- (c): isolation -- no banking, no routing ---------------------


def test_local_blocks_never_bank_or_feed_another_stage() -> None:
    """(c) A stage's own blocks are ITS OWN: a stage-0 burn banks only
    stage 0's ledger, a stage-1 burn only stage 1's; killing one stage's
    blocks never deepens the neighbor's theta and the neighbor's fresh
    blocks never rescue the dead stage's burn (the locals do not route
    without the explicit cross_feed hardware, §4)."""
    sim = _sim()
    ship = _spawn(sim, "T-1", _twin_genome())
    st0, st1, st2 = ship.stage_structs
    # the banking isolation: each burn touches ONLY its firing stage's book
    ship.burn_time_s(100.0, 1_000.0, thrust_n=ship.stage_thrust_n(0), stage=0)
    assert st0.reactor_s is not None and len(st0.reactor_s) == 2
    assert st1.reactor_s is None  # not in the firing set: no bank, no book
    assert st2.reactor_s is None  # the bus books nothing local
    ship.burn_time_s(100.0, 1_000.0, thrust_n=ship.stage_thrust_n(1), stage=1)
    assert st1.reactor_s is not None and len(st1.reactor_s) == 2
    # the feed isolation: stage 0's deaths are stage 0's alone
    bright = chain_power_w(ship, 1361.0)
    st0.reactor_s = [THR, THR]
    assert ship.stage_local_supply_w(0, 0.0) == 0.0
    assert ship.stage_local_supply_w(1, 0.0) == 2 * KW  # its own, untouched
    # the whole FIRING set reads the sum of its own locals -- no more
    assert ship.stage_local_supply_w(None, 0.0) == 2 * KW
    # and each stage's THETA reads only its own supply: the dead stage is
    # refused at its own dark station even while the neighbor glows
    assert sim._burn_throttle_at(ship, 0, 0.0) == 0.0
    assert sim._burn_throttle_at(ship, 1, 0.0) == 1.0
    # the ship bus never reads the local books (no routing back either)
    assert chain_power_w(ship, 1361.0) == bright


# ---------------- (d): chains never touch the local ledgers ------------------


def test_chain_stamps_bank_the_ship_ledger_and_freeze_the_locals(
    monkeypatch,
) -> None:
    """(d) The chain is SHIP-BUS work (B-4: the manifold is explicit
    equipment): two successful chain stamps bank the elapsed into the
    SHIP ledger verbatim (the 3-R chain path) while the NON-EMPTY local
    ledger stays frozen bit-exactly -- a local section feeds only its own
    burns, the registered decision."""
    monkeypatch.setattr("vnp_sim.engineering.production.PROD_CHAIN", True)
    from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS

    sim = _sim()
    ship = _blocked(sim, "C-1", blocks=2, ship_blocks=1)
    st0 = ship.stage_structs[0]
    # materialize the local ledger through the BURN path, with the ship
    # ledger banking the same burn (the verbatim 3-R path, both books)
    t = ship.burn_time_s(100.0, 1_000.0, thrust_n=ship.stage_thrust_n(0), stage=0)
    assert st0.reactor_s == [t, t]
    assert ship.reactor_s == [t]
    # two successful chain stamps: the SHIP ledger banks both elapsed
    # periods, the LOCAL ledger never moves
    ship.hold_kg = 100_000.0
    assert sim.refine_ore(ship.id) is True
    assert ship.reactor_s == [pytest.approx(t + DECIDE_EVERY_TICKS * TICK_SECONDS)]
    assert st0.reactor_s == [t, t]  # frozen across the first stamp
    sim.tick += 120
    ship.hold_kg = 100_000.0
    assert sim.refine_ore(ship.id) is True
    assert ship.reactor_s == [
        pytest.approx(t + (DECIDE_EVERY_TICKS + 120) * TICK_SECONDS)
    ]
    assert st0.reactor_s == [t, t]  # still frozen: chains feed no local section


# ---------------- (e): the uniform byte-identity ------------------------------


def test_uniform_ship_after_the_same_actions_stays_byte_identical(
    monkeypatch,
) -> None:
    """(e) A uniform craft runs the SAME actions (an electric burn, a chain
    stamp, a block death, the announcement) through the ONE flat ship
    ledger: every observable book stays the exact legacy shape -- no
    stage card, no local keys, the event stream byte-identical -- while
    the DESIGNED stack in the same fleet does publish its own books (the
    slice is additive-only, the uniform digests cannot move)."""
    monkeypatch.setattr("vnp_sim.engineering.production.PROD_CHAIN", True)
    sim = _sim()
    uni = _uniform(sim, "U-1", reactor_blocks=2)
    uni.state = "LANDED"
    uni.hold_kg = 100_000.0
    t_u = uni.burn_time_s(100.0, 1_000.0)
    assert uni.reactor_s == [t_u, t_u]  # the one ship ledger, 3-R verbatim
    assert sim.refine_ore(uni.id) is True
    uni.reactor_s[0] = THR + 1.0  # a ship-level block dies
    sim._announce_module_failures(uni)
    evs = _reactor_events(sim)
    assert len(evs) == 1
    # THE byte-identity pin: the uniform event carries NO stage key -- the
    # exact legacy key set, nothing added
    assert set(evs[0]) == {
        "event", "tick", "ship_id", "block_idx",
        "hours", "alive_left", "supply_kw",
    }
    # every uniform observable stays the legacy shape
    assert uni.stage_structs == ()
    obs = sim._bot_observation(uni)["ship"]
    assert "stage_books" not in obs
    card = uni.to_view(sim.tick, sim)
    assert "local_reactor_hours" not in card
    assert "local_reactor_failed" not in card
    assert card["reactor_hours"] == pytest.approx((THR + 1.0) / 3600.0)
    assert card["reactor_alive"] == 1
    for row in uni.blueprint_view(sim)["stages"]:
        assert "local_reactor_hours" not in row
        assert "local_reactor_failed" not in row
    # the contrast: the DESIGNED stack in the same fleet publishes its own
    # books -- the additive direction, never a uniform key
    ship = _blocked(sim, "D-1", blocks=2)
    ship.stage_structs[0].reactor_s = [THR + 1.0, 0.0]
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert books[0]["local_reactor_failed"] == 1
    assert books[0]["local_reactor_hours"] == round((THR + 1.0) / 3600.0, 2)


# ---------------- (f): the 3-R era-strip + the pickle discipline -------------


# The EXACT __dict__ a pre-B-10 pickle carried: the state fields of the
# B-1..B-9 eras PLUS the B-10 pair. The B-4 design record (`energy`) and
# the genome's `stage_power` STAY -- a post-B-4 save is B-10's parent era
# and the blocks ride the design; stripping those would unbook the
# hardware itself, which no pickle era ever did.
ERA_STATE_FIELDS = (
    "propellant_kind",  # B-1
    "propellant_kind_2",  # B-1 (the chemical pair's oxidizer slot)
    "propellant_cap_2_kg",  # B-1
    "propellant_kg",  # B-2 (the live per-tank stock)
    "propellant_2_kg",  # B-3
    "leak_frac",  # B-8 (the bench seal verdict)
    "panel_dose",  # B-9 (the own wing book)
    "panel_health",  # B-9
    "reactor_s",  # B-10 (the own hours ledger -- this slice's pair)
    "reactor_announced",  # B-10 (the once-emission book)
)


def test_full_era_strip_resumes_fresh_blocks_with_no_invented_age() -> None:
    """(f) The full era-strip (the test_save_migration idiom, staged here
    for this slice): a WORN local ledger and its announced book, stripped
    of every B-era state field, round-trips through a REAL pickle -- the
    struct reads NO book (the class default), the blocks come back FRESH
    (factor 1.0: the worn hours did not survive the era, nothing was
    invented), the resume is silent, and the re-pickle world is
    view-identical."""
    sim = _sim()
    ship = _blocked(sim, "E-1", blocks=2)
    st0 = ship.stage_structs[0]
    # the worn pre-strip state: one dead block, one young, one event sent
    st0.reactor_s = [THR, 7_200.0]
    st0.reactor_announced = {0}
    for st in ship.stage_structs:
        for f in ERA_STATE_FIELDS:
            st.__dict__.pop(f, None)
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["E-1"]
    st_r = r.stage_structs[0]
    # the strip survived the round trip: NO book -- the 3-R class default
    assert "reactor_s" not in st_r.__dict__
    assert st_r.reactor_s is None
    # the blocks read FRESH (factor 1.0): the pre-B-10 arithmetic, EXACT
    assert r.stage_local_supply_w(0, 0.0) == 2 * KW
    assert "reactor_s" not in st_r.__dict__  # the theta read never migrates
    # the resume is silent: no invented crossing, no invented announcement
    restored._announce_module_failures(r)
    restored._announce_module_failures(r)
    assert _reactor_events(restored) == []
    # the published book is the honest fresh one: 0.0 hours, 0 dead
    books = restored._bot_observation(r)["ship"]["stage_books"]
    assert books[0]["local_reactor_blocks"] == 2
    assert books[0]["local_reactor_hours"] == 0.0
    assert books[0]["local_reactor_failed"] == 0
    # the FIRST bank after the resume starts from the fresh zeros
    t = r.burn_time_s(100.0, 1_000.0, thrust_n=r.stage_thrust_n(0), stage=0)
    assert st_r.reactor_s == [t, t]  # NOT [THR + t, 7_200.0 + t]
    # and the re-pickle keeps the resumed world view-identical
    view1 = restored._bot_observation(r)["ship"]["stage_books"]
    rows1 = r.blueprint_view(restored)["stages"]
    again = pickle.loads(pickle.dumps(restored))
    r2 = again.ships["E-1"]
    assert again._bot_observation(r2)["ship"]["stage_books"] == view1
    assert r2.blueprint_view(again)["stages"] == rows1


def test_a_worn_local_ledger_pickles_with_its_event_book() -> None:
    """(f) A normal (unstripped) round trip preserves BOTH books bit for
    bit -- the worn hours ledger AND the announced set -- and the books
    still publish the worn truth on the far side."""
    sim = _sim()
    ship = _blocked(sim, "P-1", blocks=2)
    st0 = ship.stage_structs[0]
    st0.reactor_s = [1.0e8, 2.0e8]
    sim._announce_module_failures(ship)  # no crossings yet
    assert st0.reactor_announced == set()
    # a real crossing and its announcement, then the pickle
    st0.reactor_s = [THR + 3_600.0, 2.0e8]
    sim._announce_module_failures(ship)
    assert len(_reactor_events(sim)) == 1  # the card itself, drained here
    assert st0.reactor_announced == {0}
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["P-1"]
    st_r = r.stage_structs[0]
    assert st_r.reactor_s == [THR + 3_600.0, 2.0e8]  # bit-exact resume
    assert st_r.reactor_announced == {0}
    # the announced book DEDUPS on the far side: the re-scan is silent
    restored._announce_module_failures(r)
    assert _reactor_events(restored) == []
    # the worn truth still publishes through the round trip
    books = restored._bot_observation(r)["ship"]["stage_books"]
    assert books[0]["local_reactor_hours"] == round(
        max(st_r.reactor_s) / 3600.0, 2
    )
    assert books[0]["local_reactor_failed"] == 1


# ---------------- (g): the event payloads -------------------------------------


def test_stage_event_is_additive_ship_event_is_byte_identical() -> None:
    """(g) The two event faces of one announcement point: the UNIFORM
    crossing publishes the exact legacy card (NO stage key -- the old
    stream byte-identical), the DESIGNED crossing adds stage (which
    stage), block_idx (the LOCAL ledger index), that stage's alive_left
    and alive_ship (whose ledger is which)."""
    sim = _sim()
    # the uniform side: the flat ship-level scan, verbatim
    uni = _uniform(sim, "U-1", reactor_blocks=2)
    uni.reactor_s = [0.0, THR + 2.0]
    sim._announce_module_failures(uni)
    evs_u = _reactor_events(sim)
    assert len(evs_u) == 1
    assert set(evs_u[0]) == {
        "event", "tick", "ship_id", "block_idx",
        "hours", "alive_left", "supply_kw",
    }
    assert "stage" not in evs_u[0]
    # the designed side: the SAME crossing on a stage's OWN ledger
    ship = _blocked(sim, "D-1", blocks=2)
    ship.stage_structs[0].reactor_s = [0.0, THR + 2.0]
    sim._announce_module_failures(ship)
    evs_d = _reactor_events(sim)
    assert len(evs_d) == 1
    ev = evs_d[0]
    assert ev["stage"] == 0  # additive: WHICH stage's block died
    assert ev["block_idx"] == 1  # the LOCAL index inside that stage's ledger
    assert ev["hours"] == round((THR + 2.0) / 3600.0, 2)
    assert ev["alive_left"] == 1  # that stage's own alive local blocks
    assert ev["alive_ship"] == ship.reactor_alive
    assert ship.reactor_alive == 0  # the ship ledger is the empty other book


# ---------------- (h): determinism -- the fixed ascending-j walk --------------


def _run_two_ledger_scenario():
    """One deterministic scenario over TWO local ledgers: both ion stages'
    first blocks sit half an hour short of the threshold; ONE cluster burn
    over the explicit firing set (0, 1) crosses both; the announcement
    walks the stages in the FIXED ascending order."""
    sim = _sim()
    ship = _spawn(sim, "T-1", _twin_genome())
    for j in (0, 1):
        ship.stage_structs[j].reactor_s = [THR - 1_800.0, 0.0]
    m0 = ship.dry_kg + ship.hold_kg + 1_000.0
    ship.burn_time_s(
        2_000.0, 1_000.0, thrust_n=2_000.0 * m0 / 3_600.0, fire=(0, 1)
    )
    sim._announce_module_failures(ship)
    evs = [
        e for e in sim.drain_events()
        if e.get("event") == "REACTOR_BLOCK_FAILED"
    ]
    ledgers = [
        list(ship.stage_structs[j].reactor_s) for j in (0, 1)
    ]
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    return ship, evs, ledgers, books


def test_two_runs_are_identical_and_the_walk_is_ascending() -> None:
    """(h) Two runs of one scenario with live local ledgers: identical
    ledgers, identical stage_books, identical event streams -- the
    banking and the announcement walk the firing set in the FIXED
    ascending-j order, so the events land (stage, block)-sorted."""
    ship, evs, ledgers, books = _run_two_ledger_scenario()
    ship2, evs2, ledgers2, books2 = _run_two_ledger_scenario()
    # the fixed walk: stage 0's crossing publishes before stage 1's
    assert [(e["stage"], e["block_idx"]) for e in evs] == [(0, 0), (1, 0)]
    assert len(evs) == 2
    # both corpses fired their crossing burn; both survivors banked the hour
    for led in ledgers:
        assert led[0] >= THR
        assert led[1] == pytest.approx(3_600.0, rel=1e-9)
    # the bus never grew a book: it banked nothing at any stamp
    assert ship.stage_structs[2].reactor_s is None
    assert ship2.stage_structs[2].reactor_s is None
    # determinism: the same scenario twice -> identical books and events
    assert ledgers == ledgers2
    assert evs == evs2
    assert books == books2


# ---------------- (i): the anchors never rotate --------------------------------


def test_uniform_anchor_surfaces_never_gain_the_slice_keys() -> None:
    """(i) The anchor fleets are UNIFORM: a designed stack may work its
    own books as hard as it likes in the same fleet -- kills, worn
    ledgers, announcements -- and the uniform craft's every digest-bearing
    surface (the event card, the observation, the to_view card, the
    blueprint rows) keeps the exact legacy shape, the 3-R ship books
    untouched. Nothing in this matrix can rotate a witness/golden digest."""
    sim = _sim()
    uni = _uniform(sim, "U-1", reactor_blocks=2)
    # the designed stack works its books hard in the same fleet
    ship = _blocked(sim, "D-1", blocks=2)
    ship.stage_structs[0].reactor_s = [THR, THR]
    sim._announce_module_failures(ship)
    sim.drain_events()  # the designed stack's own stream, discarded here
    # the uniform craft answers through the ONE ship ledger -- and every
    # surface below is a digest input the anchors hash
    uni.reactor_s = [THR + 1.0, 0.0]
    sim._announce_module_failures(uni)
    evs = _reactor_events(sim)
    assert len(evs) == 1
    assert evs[0]["ship_id"] == uni.id
    assert "stage" not in evs[0]  # the legacy card, byte for byte
    assert uni.stage_structs == ()
    obs = sim._bot_observation(uni)["ship"]
    assert "stage_books" not in obs
    card = uni.to_view(sim.tick, sim)
    assert "local_reactor_hours" not in card
    assert "local_reactor_failed" not in card
    # the 3-R ship books are the exact legacy expressions
    assert card["reactor_blocks"] == 2
    assert card["reactor_alive"] == 1
    assert card["reactor_hours"] == pytest.approx((THR + 1.0) / 3600.0)
    for row in uni.blueprint_view(sim)["stages"]:
        assert "local_reactor_blocks" not in row
        assert "local_reactor_hours" not in row
        assert "local_reactor_failed" not in row
    # the contrast: the designed stack's own books DID move (the additive
    # direction -- designed state may not hide behind the uniform path)
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert books[0]["local_reactor_failed"] == 2
    assert books[0]["local_reactor_hours"] == round(THR / 3600.0, 2)


# ---------------- (j): the blueprint rows --------------------------------------


def test_blueprint_rows_carry_the_local_reactor_books() -> None:
    """(j) The N36 full engineering record: a stage row whose design books
    blocks carries local_reactor_blocks + the NEW hours/failed pair (the
    max-worn hours and the dead count of ITS OWN ledger); a blockless
    stage row and every uniform row gain NO keys."""
    sim = _sim()
    ship = _blocked(sim, "B-1", blocks=2)
    ship.stage_structs[0].reactor_s = [THR, 7_200.0]
    rows = ship.blueprint_view(sim)["stages"]
    assert rows[0]["local_reactor_blocks"] == 2
    assert rows[0]["local_reactor_hours"] == round(THR / 3600.0, 2)
    assert rows[0]["local_reactor_failed"] == 1
    # the blockless bus row: no new keys (the gate is blocks > 0)
    assert "local_reactor_blocks" not in rows[1]
    assert "local_reactor_hours" not in rows[1]
    assert "local_reactor_failed" not in rows[1]
    # the uniform rows: nothing (the anchors' blueprint fixtures are uniform)
    uni = _uniform(sim, "U-1", reactor_blocks=2)
    for row in uni.blueprint_view(sim)["stages"]:
        assert "local_reactor_blocks" not in row
        assert "local_reactor_hours" not in row
        assert "local_reactor_failed" not in row


# ---------------- §14 p.5: the stage_books mirror ------------------------------


def test_stage_books_publish_hours_and_failed_only_for_block_stages() -> None:
    """§14 p.5: the stage_books ADDITIVE pair -- a blocks-carrying stage
    publishes its max-worn hours and its dead count; a FRESH stage (the
    None sentinel) honestly carries 0.0/0; a panels-only stage publishes
    the B-4 source card but NONE of the ledger keys (the gate is
    rec.reactor_blocks > 0, not has_source); uniform ships publish no
    stage card at all."""
    sim = _sim()
    # the worn book: one dead of two, the corpse max-worn
    ship = _blocked(sim, "S-1", blocks=2)
    ship.stage_structs[0].reactor_s = [THR, 7_200.0]
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert books[0]["local_reactor_blocks"] == 2  # the B-4 key, unchanged
    assert books[0]["local_reactor_hours"] == round(THR / 3600.0, 2)
    assert books[0]["local_reactor_failed"] == 1
    assert "local_reactor_hours" not in books[1]  # the bus books no blocks
    assert "local_reactor_failed" not in books[1]
    # the fresh stage: the honest 0.0 hours / 0 dead
    fresh = _blocked(sim, "S-2", blocks=2)
    books_f = sim._bot_observation(fresh)["ship"]["stage_books"]
    assert books_f[0]["local_reactor_hours"] == 0.0
    assert books_f[0]["local_reactor_failed"] == 0
    # the panels-only stage: the source card WITHOUT the ledger keys
    winged = _spawn(sim, "S-3", _power_genome(((300.0, 0, 0.0), (0.0, 0, 0.0))))
    books_w = sim._bot_observation(winged)["ship"]["stage_books"]
    assert books_w[0]["has_source"] is True
    assert books_w[0]["local_reactor_blocks"] == 0
    assert "local_reactor_hours" not in books_w[0]
    assert "local_reactor_failed" not in books_w[0]
    # uniform ships publish no stage card at all
    uni = _uniform(sim, "U-1")
    assert "stage_books" not in sim._bot_observation(uni)["ship"]
