"""PHASE 10-3 item 2 (TZ-SIM-DEEPENING section 14): the RECYCLING PROCESS.

Structural scrap (the demounted stack stages, booked by recycle_stage
since the V-1 fix) -> refined feedstock, opened by PROVEN PRACTICE: the
fleet's chain_service_record must show refine + smelt + fabricate each at
PROC_CHAIN_MIN successful operations (success stamps only, refusals never
record). The prep pass costs RECYCLE_PREP_J_PER_KG (an order below the
ore path: scrap skips mining and beneficiation) and loses
RECYCLE_LOSS_FRACTION overboard. One power-paced batch per call, the ONE
plant wear ledger, the reactor banks the same elapsed (3-R).

Pinned here:
- the constants and their honest relations (prep << refine, loss in band);
- the V-1 fix: recycle_stage books the shed share as scrap and the
  partition invariant partitions_total == hold_kg holds (drain included);
- the gate: 7/8/8 refused process_not_proven (and NOT recorded),
  8/8/8 opens; the ledger records only successes;
- the pass: feed + loss == batch (mass conservation), hold shrinks by the
  loss only, wear lands on the plant, chain_tick stamps, the reactor
  banks the elapsed, SCRAP_RECYCLED once;
- the refusals: prod_chain_off (gate closed, byte-identical legacy),
  no_scrap, plant_busy;
- telemetry additive: scrap_kg published only when nonzero, the chain
  dict byte-identical otherwise; tech_progress / evolution_report gain
  chain_service_record + processes_proven additively;
- pickle round trip + the pre-slice resume (no attribute -> empty ledger,
  the gate closed -- the honest resume invents no age);
- e2e: the protocol vocabulary routes recycle_scrap through the ONE
  dispatcher to the same verdicts (I-1: the world decides).
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.ai.protocol import ACTION_TYPES
from vnp_sim.engineering import production as prod
from vnp_sim.engineering.production import (
    PROC_CHAIN_MIN,
    RECYCLE_LOSS_FRACTION,
    RECYCLE_PREP_J_PER_KG,
    partitions_total,
    recycling_proven,
)
from vnp_sim.universe import sim as sim_mod

SEED = 20261215


@pytest.fixture()
def chain_sim(monkeypatch):
    """The gate OPEN, one landed ship (recycling demands a working line)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("R-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    return sim, ship


def _prove(sim: sim_mod.SimState, n: int = PROC_CHAIN_MIN) -> None:
    """Fill the ledger directly: the gate reads what the industry did."""
    rec = sim.chain_service_record
    for op in ("refine", "smelt", "fabricate"):
        rec[op] = rec.get(op, 0) + n


def _book_scrap(ship, kg: float) -> None:
    """Book scrap the honest way: the stage-recycle booking (add_scrap)."""
    from vnp_sim.engineering.production import add_scrap

    add_scrap(ship, kg)


# ---------------- constants and their honest relations ----------------


def test_constants_and_their_relations() -> None:
    """The formulas fixed BEFORE code (TZ section 14 items 2-5)."""
    assert RECYCLE_PREP_J_PER_KG == 0.6e6
    assert RECYCLE_LOSS_FRACTION == 0.03
    assert PROC_CHAIN_MIN == 8
    # Scrap skips mining + beneficiation: prep is an order below the ore path.
    assert prod.REFINE_J_PER_KG / RECYCLE_PREP_J_PER_KG >= 4.0
    # The loss sits in the real remelt band (2-5 %), never negative.
    assert 0.0 < RECYCLE_LOSS_FRACTION < 0.05


def test_gate_threshold_is_the_proven_practice_class() -> None:
    """PROC_CHAIN_MIN = 8: the same class as genome.TECH_EXP_T3 = 8."""
    from vnp_sim.universe.genome import TECH_EXP_T3

    assert PROC_CHAIN_MIN == TECH_EXP_T3
    # The family thresholds are untouched.
    from vnp_sim.universe.genome import TECH_EXP_T4

    assert TECH_EXP_T3 == 8 and TECH_EXP_T4 == 32


# ---------------- the V-1 fix: the scrap booking ----------------


def test_recycle_stage_books_scrap_and_the_invariant_holds(monkeypatch) -> None:
    """recycle_stage demounts the structure INTO the hold as SCRAP.

    The V-1 drift (the audit probe: 129,990 kg after two stages) is gone:
    partitions_total == hold_kg right after each booking, and a hold take
    (hold first, then the partition drain -- the rebalance_after_take
    contract) keeps the invariant with the scrap in the drain order.
    """
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    share = ship.dry_kg / ship.attached_stages
    assert sim.recycle_stage("X-1") is True
    st = ship.chain_stocks
    assert st["scrap"] == pytest.approx(share, rel=1e-9)
    assert partitions_total(st) == pytest.approx(ship.hold_kg, rel=1e-9)
    # A second stage: the drift stays zero (the invariant is live).
    assert sim.recycle_stage("X-1") is True
    assert partitions_total(st) == pytest.approx(ship.hold_kg, rel=1e-9)
    assert st["scrap"] == pytest.approx(2 * share, rel=1e-9)
    # A hold consumer drains the scrap after the bulk stocks (ore-first):
    # the caller moves the hold mass, the drain follows the SAME kg.
    ship.hold_kg -= share / 2.0
    prod.rebalance_after_take(ship, share / 2.0)
    assert partitions_total(st) == pytest.approx(ship.hold_kg, rel=1e-9)
    assert st["scrap"] == pytest.approx(2 * share - share / 2.0, rel=1e-9)


def test_recycle_stage_gate_closed_is_a_strict_noop() -> None:
    """Gate closed: the historical path is byte-identical (no split at all)."""
    assert prod.PROD_CHAIN is False
    sim = sim_mod.SimState.create(seed=SEED)
    sim.spawn_ship("X-0", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["X-0"]
    ship.state = "ORBITING"
    hold_before = ship.hold_kg
    assert sim.recycle_stage("X-0") is True
    assert ship.hold_kg == pytest.approx(hold_before + ship.dry_kg / ship.stages)
    assert ship.chain_stocks == {}


# ---------------- the process gate ----------------


def test_gate_closed_by_default_and_refusals_never_record(chain_sim) -> None:
    """Empty ledger -> process_not_proven; refusals never record."""
    sim, ship = chain_sim
    assert sim.chain_service_record == {}
    assert recycling_proven(sim.chain_service_record) is False
    _book_scrap(ship, 10_000.0)
    assert sim.recycle_scrap(ship.id) is False
    assert ship.last_result == "process_not_proven"
    assert sim.chain_service_record == {}


def test_gate_needs_the_full_chain_partial_refuses(chain_sim) -> None:
    """7/8/8 (and any short leg) refuses; only 8/8/8 opens."""
    sim, ship = chain_sim
    _prove(sim, PROC_CHAIN_MIN - 1)
    assert recycling_proven(sim.chain_service_record) is False
    _book_scrap(ship, 10_000.0)
    assert sim.recycle_scrap(ship.id) is False
    assert ship.last_result == "process_not_proven"
    _prove(sim, 1)
    assert recycling_proven(sim.chain_service_record) is True
    assert sim.recycle_scrap(ship.id) is True


# ---------------- the pass: conservation and bookkeeping ----------------


def test_pass_conserves_mass_and_banks_the_books(chain_sim) -> None:
    """feed + loss == batch; the hold shrinks by the loss ONLY; the plant
    wears; chain_tick stamps; the ledger records the recycle."""
    sim, ship = chain_sim
    _prove(sim)
    ship.hold_kg = 10_000.0  # the scrap mass exists in the hold
    _book_scrap(ship, 10_000.0)
    hold_before = ship.hold_kg
    wear_before = ship.plant_wear
    prev_tick = ship.chain_tick
    assert sim.recycle_scrap(ship.id, kg=1_000.0) is True
    st = ship.chain_stocks
    assert st["scrap"] == pytest.approx(9_000.0, rel=1e-9)
    feed = float(st["feedstock"])
    loss = hold_before - ship.hold_kg
    assert feed + loss == pytest.approx(1_000.0, rel=1e-9)
    assert loss == pytest.approx(30.0, rel=1e-9)  # 3 % of the batch
    assert ship.plant_wear > wear_before
    assert ship.chain_tick != prev_tick
    assert sim.chain_service_record["recycle"] == 1
    ev = [e for e in sim.drain_events() if e["event"] == "SCRAP_RECYCLED"]
    assert ev and ev[0]["scrap_kg"] == pytest.approx(1000.0, rel=1e-6)
    assert ev[0]["feed_kg"] == pytest.approx(970.0, rel=1e-6)
    assert ev[0]["loss_kg"] == pytest.approx(30.0, rel=1e-6)


def test_pass_budget_paces_the_batch(chain_sim) -> None:
    """One call processes at most the power-paced budget (no free lunch)."""
    sim, ship = chain_sim
    _prove(sim)
    ship.hold_kg = 10_000.0
    _book_scrap(ship, 10_000.0)
    budget = prod.chain_budget_kg(
        ship, sim.tick, RECYCLE_PREP_J_PER_KG, sim._chain_flux(ship)
    )
    assert budget > 1e-9
    assert sim.recycle_scrap(ship.id) is True  # kg=None -> the budget cap
    st = ship.chain_stocks
    assert 10_000.0 - float(st["scrap"]) == pytest.approx(
        min(10_000.0, budget), rel=1e-9
    )


def test_refusals_of_the_process_line(chain_sim) -> None:
    """no_scrap (empty and exhausted), plant_busy (no elapsed power), and
    the exhaustion path (batch clamps to what exists)."""
    sim, ship = chain_sim
    _prove(sim)
    assert sim.recycle_scrap(ship.id) is False
    assert ship.last_result == "no_scrap"
    # No elapsed since the last chain work: the furnace budget is zero.
    ship.hold_kg = 500.0
    _book_scrap(ship, 500.0)
    ship.chain_tick = sim.tick
    assert sim.recycle_scrap(ship.id) is False
    assert ship.last_result == "plant_busy"
    # A fresh period: the batch clamps to the scrap on hand, then no_scrap.
    ship.chain_tick = -1
    assert sim.recycle_scrap(ship.id, kg=500.0) is True
    assert sim.recycle_scrap(ship.id) is False
    assert ship.last_result == "no_scrap"


def test_reactor_banks_the_recycle_elapsed(chain_sim) -> None:
    """The reactor work banks the same elapsed the budget paced (3-R): a
    fresh period (chain_tick < 0) banks the full decision period."""
    import dataclasses

    sim, ship = chain_sim
    _prove(sim)
    ship.hold_kg = 10_000.0
    _book_scrap(ship, 10_000.0)
    # The design books two SP-100 blocks (genome is a frozen dataclass).
    ship.genome = dataclasses.replace(ship.genome, reactor_blocks=2)
    ship.reactor_s = [0.0, 0.0]
    ship.chain_tick = -1  # a fresh period: the full decision elapsed banks
    assert sim.recycle_scrap(ship.id, kg=1_000.0) is True
    after = ship.reactor_s
    assert len(after) == 2
    assert all(h > 0.0 for h in after)


# ---------------- telemetry: additive, legacy byte-identical ----------------


def test_scrap_published_only_when_nonzero(chain_sim) -> None:
    """obs['chain'] gains scrap_kg only while the craft carries scrap."""
    sim, ship = chain_sim
    ship.state = "ORBITING"
    ship.hold_kg = 2_500.0
    _book_scrap(ship, 2_500.0)
    obs = sim._bot_observation(ship)
    assert obs["chain"]["scrap_kg"] == pytest.approx(2500.0, rel=1e-9)
    # Drain it (hold first, then the partition drain): the key disappears
    # (the legacy dict shape restored).
    ship.hold_kg -= 2_500.0
    prod.rebalance_after_take(ship, 2_500.0)
    obs = sim._bot_observation(ship)
    assert "scrap_kg" not in obs["chain"]


def test_tech_progress_and_evolution_report_additive(chain_sim) -> None:
    """The ledger + the process gates are additive keys; the legacy keys
    keep their values (the E6/Э1 consumers are untouched).

    PHASE 10-3 item 3 (TZ-SIM-DEEPENING §15): the slice-10 processes_proven
    dict is extended with the 'electronics' key -- the honest pin rewrite
    (an additive dict gaining an additive key, CHANGELOG-logged)."""
    sim, _ship = chain_sim
    tp = sim.tech_progress()
    assert tp["chain_service_record"] == {}
    assert tp["processes_proven"] == {
        "recycling": False,
        "electronics": False,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }
    assert tp["engine_service_record"] == {}
    _prove(sim, 3)
    tp = sim.tech_progress()
    assert tp["chain_service_record"] == {
        "refine": 3,
        "smelt": 3,
        "fabricate": 3,
    }
    assert tp["processes_proven"] == {
        "recycling": False,
        "electronics": False,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }
    _prove(sim)
    rep = sim.evolution_report()
    assert rep["processes_proven"] == {
        "recycling": True,
        "electronics": True,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }
    assert rep["chain_service_record"]["refine"] == PROC_CHAIN_MIN + 3


# ---------------- state: pickle + the pre-slice resume ----------------


def test_pickle_round_trip_keeps_the_ledger(chain_sim) -> None:
    """chain_service_record survives a pickle round trip (core state)."""
    sim, _ship = chain_sim
    _prove(sim, 2)
    data = pickle.dumps(sim)
    sim2 = pickle.loads(data)
    assert sim2.chain_service_record == {
        "refine": 2,
        "smelt": 2,
        "fabricate": 2,
    }
    assert recycling_proven(sim2.chain_service_record) is False


def test_pre_slice_state_reads_an_empty_ledger() -> None:
    """A pre-slice pickle (no attribute) lazily reads an empty ledger."""
    sim = sim_mod.SimState.create(seed=SEED)
    sim.chain_service_record = {"refine": 9, "smelt": 9, "fabricate": 9}
    data = pickle.dumps(sim)
    sim2 = pickle.loads(data)
    del sim2.chain_service_record  # simulate the pre-slice attribute gap
    assert recycling_proven(getattr(sim2, "chain_service_record", None)) is False
    # And the recording helper bootstraps the ledger safely.
    sim2._record_chain_op("refine")
    assert sim2.chain_service_record == {"refine": 1}


# ---------------- e2e: the protocol routes through the ONE dispatcher -------


def test_protocol_vocabulary_routes_recycle_scrap(chain_sim, monkeypatch) -> None:
    """ACTION_TYPES carries recycle_scrap; the dispatcher reaches the same
    public method and the same verdicts (no second physics). `last_result`
    is the LAST-REFUSAL feedback: the success is pinned by the ledger and
    the event, not by the stale refusal string."""
    sim, ship = chain_sim
    assert "recycle_scrap" in ACTION_TYPES
    # Gate closed: the vocabulary is live, the world refuses honestly.
    monkeypatch.setattr(prod, "PROD_CHAIN", False)
    sim.dispatch_bot_action(ship.id, {"type": "recycle_scrap"})
    assert ship.last_result == "prod_chain_off"
    # Gate open without proven practice: the world refuses again (I-1).
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    ship.hold_kg = 1_000.0
    _book_scrap(ship, 1_000.0)
    ship.chain_tick = -1  # a fresh furnace period
    sim.dispatch_bot_action(ship.id, {"type": "recycle_scrap"})
    assert ship.last_result == "process_not_proven"
    _prove(sim)
    sim.dispatch_bot_action(ship.id, {"type": "recycle_scrap", "kg": 1000.0})
    # The success: the ledger records the proven process IN USE.
    assert sim.chain_service_record["recycle"] == 1
    ev = [e for e in sim.drain_events() if e["event"] == "SCRAP_RECYCLED"]
    assert ev and ev[0]["scrap_kg"] == pytest.approx(1000.0, rel=1e-6)
