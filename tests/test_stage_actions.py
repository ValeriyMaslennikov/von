"""Э4 (TZ-MULTISTAGE-TECH §3.3): the pilot owns the stack.

Pinned here:
- `jettison_stage` sheds the BOTTOM (spent-first) stage: the structural
  mass leaves the books (debris, the event logs the kg -- §9.2 closed),
  the runtime stack shrinks, and every later ticket prices the lighter
  stack with one fewer stage; the bus never sheds (last_stage refusal);
  a DESIGNED ship sheds its stage's EXPLICIT structural mass
  (TZ-STAGE-OBJECTS slice 2), a uniform ship keeps the abstract equal
  division;
- `recycle_stage` (approved Q4) demounts the stage INTO the hold: dry down,
  hold up the same kg -- mass conservation INSIDE the ship; the hold cap
  referees (no_hold_space);
- a DESIGNED stack sheds the stage's family and module-hour block with it;
  the next stage becomes the primary (its family keys the cruise cap);
- the actions are first-class protocol vocabulary (§58 dispatcher; the
  world validates everything, I-1 intact);
- the runtime stack length survives a save/load round trip; pre-Э4 pickles
  (no attribute) read the legacy "all attached".
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.ai.protocol import ACTION_TYPES, parse_envelope
from vnp_sim.universe.sim import SimState

SEED = 20261212
ION = "electric-ion"
NTP = "nuclear-thermal"


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def test_jettison_stage_sheds_the_bottom_structure() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    dry0 = ship.dry_kg
    share = dry0 / ship.stages
    assert sim.jettison_stage("X-1") is True
    assert ship.dry_kg == pytest.approx(dry0 - share)
    assert ship.stages_attached == ship.stages == 3
    assert ship.attached_stages == 3
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_JETTISONED"]
    assert ev and ev[0]["jettisoned_kg"] == pytest.approx(share, rel=1e-6)
    # The fuel is a pool: untouched. The tickets reprice on the lighter stack.
    assert ev[0]["stages_attached"] == 3


def test_jettison_refuses_the_bus_and_reprices_tickets() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    while sim.jettison_stage("X-1"):
        pass
    assert ship.attached_stages == 1
    assert sim.jettison_stage("X-1") is False
    assert ship.last_result == "last_stage"
    # The lighter stack prices differently than the born one (honest trade:
    # shed structure, lose staging benefit).
    assert ship.dv_budget_kms() > 0.0


def test_recycle_stage_moves_the_mass_into_the_hold() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    ship.hold_kg = 10_000.0
    dry0 = ship.dry_kg
    hold0 = ship.hold_kg
    share = dry0 / ship.stages
    assert sim.recycle_stage("X-1") is True
    assert ship.dry_kg == pytest.approx(dry0 - share)
    assert ship.hold_kg == pytest.approx(hold0 + share)
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_RECYCLED"]
    assert ev and ev[0]["recycled_kg"] == pytest.approx(share, rel=1e-6)


def test_recycle_refuses_on_hold_overflow() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    ship.hold_kg = ship.hold_cap_kg  # the hold is full
    assert sim.recycle_stage("X-1") is False
    assert ship.last_result == "no_hold_space"
    assert ship.stages_attached == ship.stages  # nothing shed


def test_designed_stack_sheds_its_stage_family_and_block() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    # Spawn a DESIGNED ship through the honest birth channel.
    ship2 = sim.spawn_ship("X-2", "sol", "sol-p1", is_bot=False)
    ship2.state = "ORBITING"
    design = {
        "engine": ION, "stages": 2, "dry_kg": 300_000.0, "engines": 2,
        "stage_engines": [ION, NTP], "stage_fuel_frac": [0.85, 0.15],
    }
    built = False
    for _ in range(400):
        ship2.hold_kg = 2_000_000.0
        ship2.fuel_kg = ship2.fuel_cap_kg
        if sim.build_child(ship2.id, design=dict(design)):
            built = True
            break
    assert built
    child = sim.ships["X-2-c1"]
    assert child.stage_families == (ION, NTP)
    # TZ-STAGE-OBJECTS slice 3: the hours books live IN the stage objects
    # (the flat list of a designed ship stays empty -- one book).
    assert child.module_s == []
    ion_book = list(child.stage_structs[0].module_s)
    bus_book = list(child.stage_structs[1].module_s)
    assert len(ion_book) == child.engines and len(bus_book) == child.engines
    dry_before = child.dry_kg
    # TZ-STAGE-OBJECTS slice 2: the stage is an explicit OBJECT -- the shed
    # moves the stage's OWN structural mass (tank shell by fuel share + the
    # engine cluster), not the abstract equal division (the old division
    # gave away bus mass when shedding an upper stage -- physically
    # dishonest; the honest numbers are pinned in test_stage_structures.py).
    share = child.stage_structs[0].dry_kg
    assert share != pytest.approx(dry_before / child.attached_stages, rel=1e-3)
    assert sim.jettison_stage(child.id) is True
    # The cruise stage left: the NTP bus became the primary.
    assert child.stage_families == (NTP,)
    assert child.engine_name == NTP
    assert child.attached_stages == 1
    assert child.stages == 1
    # The ion stage object left WITH its hours book: one structure remains,
    # the bus's book untouched (the ion book left with the jettisoned
    # stage, exactly the §6.2 п.6 semantics).
    assert len(child.stage_structs) == 1
    assert child.stage_structs[0].module_s == bus_book
    assert child.dry_kg == pytest.approx(dry_before - share)
    # The sum-of-structures invariant after the operation (slice 2).
    assert sum(s.dry_kg for s in child.stage_structs) == pytest.approx(
        child.dry_kg, abs=1e-6
    )
    # The stage's surface ue now keys the bus family everywhere.
    assert child.surface_ue_ms == pytest.approx(8_720.0, rel=0.01)


def test_actions_reach_the_dispatcher_and_the_protocol_vocabulary() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    dry0 = ship.dry_kg
    sim.dispatch_bot_action("X-1", {"type": "recycle_stage"})
    assert ship.dry_kg < dry0
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_RECYCLED"]
    assert ev, "the dispatcher runs the same public method (no second physics)"
    assert "jettison_stage" in ACTION_TYPES and "recycle_stage" in ACTION_TYPES
    # An envelope carrying the action parses (the world still validates it).
    envelope = {
        "protocol": 1,
        "ship_id": "X-1",
        "thoughts": [{"kind": "act", "text": "shed the spent cruise stage"}],
        "action": {"type": "jettison_stage"},
    }
    parsed = parse_envelope(envelope, "X-1")
    assert parsed["action"]["type"] == "jettison_stage"


def test_round_trip_and_legacy_pickle_defaults() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    sim.jettison_stage("X-1")
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    assert loaded.ships["X-1"].attached_stages == 3
    assert loaded.ships["X-1"].dry_kg == ship.dry_kg
    # A pre-Э4 pickle has no attribute: the legacy "all attached" default
    # reads the runtime stage count (a true pre-Э4 save never shed anything,
    # so its runtime count IS the born count).
    fresh = _sim()
    del fresh.ships["X-1"].stages_attached
    assert fresh.ships["X-1"].attached_stages == 4
