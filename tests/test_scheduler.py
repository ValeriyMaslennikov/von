"""P2-T1: Event Scheduler — chronological order, determinism, honesty.

Acceptance (phase_plan_1_3.md P2-T1): chronological release; priority then
FIFO tie-breaks; cancel/reschedule with lazy tombstones; deterministic double
runs; no wall clock in the module (I-5, style of test_no_random_outside_rng);
domain-agnostic core (the layer gate enforces the import direction).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vnp_sim.core.events import EventBus
from vnp_sim.core.scheduler import EventBusBridge, EventScheduler, SimEventRecord

MODULE_SRC = (
    Path(__file__).resolve().parents[1] / "vnp_sim" / "core" / "scheduler.py"
).read_text(encoding="utf-8")


# ---------------- chronological order ----------------
def test_release_is_chronological() -> None:
    s = EventScheduler()
    for t in (500, 100, 300, 200, 400):
        s.schedule(t, 100, "test", "tick_x", {"t": t})
    released = s.advance_to(1000)
    assert [r.t_min for r in released] == [100, 200, 300, 400, 500]
    assert s.now == 1000
    assert len(s) == 0


def test_tie_break_priority_then_fifo() -> None:
    s = EventScheduler()
    a = s.schedule(10, 50, "test", "kind_a")
    b = s.schedule(10, 10, "test", "kind_b")
    c = s.schedule(10, 50, "test", "kind_c")
    d = s.schedule(10, 10, "test", "kind_d")
    released = s.advance_to(10)
    # time equal -> priority (smaller first) -> seq FIFO:
    assert [r.id for r in released] == [b, d, a, c]


def test_due_is_non_destructive() -> None:
    s = EventScheduler()
    s.schedule(5, 100, "test", "kind")
    s.schedule(15, 100, "test", "kind")
    first = s.due(10)
    second = s.due(10)
    assert [r.t_min for r in first] == [5]
    assert first == second  # peeking twice changes nothing
    assert len(s) == 2 and s.next_time() == 5
    released = s.advance_to(10)
    assert len(released) == 1 and s.next_time() == 15


def test_next_time_skips_cancelled() -> None:
    s = EventScheduler()
    dead = s.schedule(5, 100, "test", "kind")
    alive = s.schedule(9, 100, "test", "kind")
    s.cancel(dead)
    assert s.next_time() == 9
    released = s.advance_to(20)
    assert [r.id for r in released] == [alive]
    assert s._tombstones == set()  # lazily cleaned on release


# ---------------- cancel / reschedule (§6.3) ----------------
def test_cancel_removes_exactly_one_event() -> None:
    s = EventScheduler()
    keep = s.schedule(10, 100, "test", "kind")
    gone = s.schedule(20, 100, "test", "kind")
    s.cancel(gone)
    with pytest.raises(KeyError):
        s.cancel(gone)  # already cancelled
    released = s.advance_to(30)
    assert [r.id for r in released] == [keep]


def test_non_cancellable_event_is_physically_fixed() -> None:
    s = EventScheduler()
    fixed = s.schedule(10, 100, "test", "arrival", cancellable=False)
    with pytest.raises(ValueError, match="not cancellable"):
        s.cancel(fixed)
    with pytest.raises(ValueError, match="not reschedulable"):
        s.reschedule(fixed, 50)
    assert [r.id for r in s.advance_to(10)] == [fixed]


def test_reschedule_moves_and_keeps_fifo_seq() -> None:
    s = EventScheduler()
    moved = s.schedule(100, 100, "test", "kind")
    other = s.schedule(150, 100, "test", "kind")
    seq_before = s._records[moved].seq
    s.reschedule(moved, 150)
    record = s._records[moved]
    assert record.t_min == 150 and record.seq == seq_before
    # same (t, priority): the moved event releases by its ORIGINAL seq (FIFO
    # order preserved across the move):
    released = s.advance_to(200)
    assert [r.id for r in released] == [moved, other]


def test_reschedule_into_past_rejected() -> None:
    s = EventScheduler()
    eid = s.schedule(200, 100, "test", "kind")
    s.advance_to(120)  # the event stays live (t=200 > 120)
    with pytest.raises(ValueError, match="past"):
        s.reschedule(eid, 110)


def test_reschedule_to_same_time_is_a_noop() -> None:
    s = EventScheduler()
    eid = s.schedule(100, 100, "test", "kind")
    s.reschedule(eid, 100)
    assert len(s._heap) == 1  # no tombstoned duplicate entry


# ---------------- causality (§6.6) ----------------
def test_no_scheduling_in_the_past() -> None:
    s = EventScheduler()
    s.advance_to(500)
    with pytest.raises(ValueError, match="past"):
        s.schedule(499, 100, "test", "kind")
    # scheduling exactly at now is legal:
    assert s.schedule(500, 100, "test", "kind")


def test_time_never_moves_backwards() -> None:
    s = EventScheduler()
    s.advance_to(100)
    assert s.advance_to(50) == []
    assert s.now == 100


# ---------------- determinism (I-3) ----------------
def test_double_run_releases_identically() -> None:
    def run() -> list[tuple[str, int, int, str]]:
        s = EventScheduler()
        ids: dict[str, str] = {}
        for i, (t, p) in enumerate(
            [(10, 1), (10, 1), (10, 0), (30, 5), (20, 7), (10, 2), (30, 5)]
        ):
            ids[f"k{i}"] = s.schedule(t, p, "test", "kind", {"i": i})
        s.cancel(ids["k3"])
        s.reschedule(ids["k4"], 40)
        s.advance_to(15)  # releases t=10 events; t=20/25/30/40 stay live
        s.reschedule(ids["k6"], 25)
        return [(r.id, r.t_min, r.priority, r.kind) for r in s.advance_to(100)]

    assert run() == run()


def test_records_are_immutable_data() -> None:
    import dataclasses

    record = SimEventRecord("e", 5, 1, 0, "test", "kind")
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.t_min = 9  # type: ignore[misc]


# ---------------- processing rules (§6.3) ----------------
def test_handler_order_kind_then_catchall() -> None:
    s = EventScheduler()
    calls: list[str] = []
    s.register_handler("kind_a", lambda r: calls.append("a1"))
    s.register_handler("*", lambda r: calls.append(f"*:{r.kind}"))
    s.register_handler("kind_a", lambda r: calls.append("a2"))
    s.schedule(1, 100, "test", "kind_a")
    s.schedule(2, 100, "test", "kind_b")
    s.advance_to(10)
    assert calls == ["a1", "a2", "*:kind_a", "*:kind_b"]


# ---------------- EventBus bridge ----------------
def test_bridge_publishes_released_records_as_sim_events() -> None:
    scheduler = EventScheduler()
    bus = EventBus()
    seen: list[object] = []
    bus.subscribe(seen.append)
    EventBusBridge(scheduler, bus, episode_id="ep-1")
    scheduler.schedule(42, 100, "universe:warp", "DEPOSIT_CELL_DEPLETED", {"cell": 7})
    scheduler.advance_to(50)
    assert len(seen) == 1
    event = seen[0]
    assert event.kind == "DEPOSIT_CELL_DEPLETED"  # type: ignore[attr-defined]
    assert event.episode_id == "ep-1"  # type: ignore[attr-defined]
    assert event.tick == 42  # exact global time, not the advance window  # type: ignore[attr-defined]
    assert event.data["source"] == "universe:warp"  # type: ignore[attr-defined]


# ---------------- I-5: no wall clock in the module ----------------
def test_scheduler_has_no_wall_clock() -> None:
    for banned in ("time.time", "time.monotonic", "datetime", "perf_counter"):
        assert banned not in MODULE_SRC, f"I-5 violation: {banned} in scheduler"


def test_scheduler_json_stable_for_equal_records() -> None:
    """Equal key sequences serialize identically (determinism smoke)."""
    s = EventScheduler()
    for t in (3, 1, 2):
        s.schedule(t, 100, "test", "kind")
    payload = [
        {"id": r.id, "t_min": r.t_min, "seq": r.seq, "kind": r.kind}
        for r in s.advance_to(10)
    ]
    assert json.dumps(payload, sort_keys=True) == json.dumps(
        [
            {"id": "ev-1", "t_min": 1, "seq": 1, "kind": "kind"},
            {"id": "ev-2", "t_min": 2, "seq": 2, "kind": "kind"},
            {"id": "ev-0", "t_min": 3, "seq": 0, "kind": "kind"},
        ],
        sort_keys=True,
    )
