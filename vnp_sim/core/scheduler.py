"""Event Scheduler: the deterministic priority time wheel (§6.3; P2-T1).

The EventBus (core/events.py) is delivery -- pub/sub with no notion of WHEN
an event should happen. The scheduler is the missing half: it holds future
events keyed by their global sim-time and releases them in the exact order
the universe must process them (§6.3: chronological order; §6.6: never skip
a significant event, never break causality).

Determinism by construction (I-3):
- the release order is the tuple order ``(t_min, priority, seq)`` -- time
  first, then priority (smaller = more urgent), then a monotonic sequence
  counter that also makes same-key releases FIFO;
- no iteration over sets/dicts anywhere an order is observable; the only
  ordering source is the key tuple;
- no wall clock anywhere (I-5): the scheduler only knows ``t_min`` values it
  was given and its own logical ``now``.

Storage: a binary heap of key tuples plus a record table. Cancellation and
rescheduling use LAZY TOMBSTONES (the stale heap entry is skipped when it
surfaces), so cancel/reschedule are O(1) and the live set stays exact.

Domain-agnostic (the layer gate enforces it): the scheduler knows nothing
about ships, planets or surfaces -- it is pure core machinery, reusable by
the surface catch-up (P2-T2) and later by the full event-driven mode (§6.2
mode B).
"""

from __future__ import annotations

import heapq
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from vnp_sim.core.events import EventBus, SimEvent

# Smaller priority value = more urgent (released earlier within the same tick).
PRIORITY_DEFAULT = 100


@dataclass(frozen=True, slots=True)
class SimEventRecord:
    """One scheduled event (§6.3 field list, verbatim).

    Attributes:
        id: unique event id (also used for cancel/reschedule handles).
        t_min: the GLOBAL sim-minute the event must fire at.
        priority: release order tie-breaker (smaller = earlier).
        seq: monotonic scheduler sequence (FIFO among equal keys; assigned
            once at scheduling and kept across reschedules).
        source: who scheduled it (e.g. ``"universe:warp"``, ``"surface:p-1"``).
        kind: event type (e.g. ``"DEPOSIT_CELL_DEPLETED"``).
        params: structured payload (treated as immutable by convention).
        cancellable: whether cancel/reschedule is physically allowed (§6.3:
            "отмена или перенос, если это физически допустимо").
    """

    id: str
    t_min: int
    priority: int
    seq: int
    source: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    cancellable: bool = True

    @property
    def key(self) -> tuple[int, int, int, str]:
        """The exact heap key of this record's current live entry."""
        return (self.t_min, self.priority, self.seq, self.id)


EventHandler = Callable[[SimEventRecord], None]


def adaptive_step(
    now: int,
    target: int,
    scheduled: int | None,
    characteristic: tuple[int, ...] | list[int] = (),
    stability: int | None = None,
    min_step: int = 1,
) -> int:
    """The §6.5 step planner: one jump = min of every binding horizon.

    Terms (§6.5, verbatim mapping):
    - ``scheduled`` -- the next significant event's global time (the
      EventScheduler's ``next_time()``); the walk LANDS exactly on it, so a
      discontinuity (arrival, depletion, death) is never crossed -- the step
      before a boundary shrinks automatically to ``boundary - now``;
    - ``characteristic`` -- characteristic times of active processes (decision
      grids, surface sub-cadence, sol phase boundaries);
    - ``stability`` -- the numeric stability limit: the largest span the
      integration may take in ONE step from ``now``;
    - ``target`` -- the caller's requested end of time.

    Non-future horizons (<= now) are ignored (an event due NOW must be
    released, not used as a bound), and the result is floored at
    ``now + min_step`` so a walk always progresses (no infinite loop on
    degenerate inputs). Pure and deterministic (I-3/I-5): no clock, no RNG,
    no iteration order.

    Returns the next strictly-future global time to advance to.
    """
    now = int(now)
    if int(target) <= now:
        raise ValueError(f"target {target} must be > now {now}")
    bounds = [int(target)]
    if scheduled is not None and int(scheduled) > now:
        bounds.append(int(scheduled))
    bounds.extend(int(t) for t in characteristic if int(t) > now)
    if stability is not None:
        cap = max(1, int(stability))
        bounds.append(now + cap)
    jump = min(bounds)
    floor = now + max(1, int(min_step))
    return max(jump, floor)


class EventScheduler:
    """Deterministic priority queue of future sim-time events.

    Time is logical sim-minutes only. ``now`` never moves backwards; events
    cannot be scheduled in the past (§6.6 causality).
    """

    def __init__(self, start_time: int = 0) -> None:
        if start_time < 0:
            raise ValueError(f"start_time must be >= 0, got {start_time}")
        self.now = int(start_time)
        self._seq = 0
        self._heap: list[tuple[int, int, int, str]] = []
        self._records: dict[str, SimEventRecord] = {}
        self._tombstones: set[tuple[int, int, int, str]] = set()
        self._handlers: dict[str, list[EventHandler]] = {}

    # ---------------- scheduling (§6.3) ----------------
    def schedule(
        self,
        t_min: int,
        priority: int,
        source: str,
        kind: str,
        params: dict[str, Any] | None = None,
        *,
        cancellable: bool = True,
        event_id: str | None = None,
    ) -> str:
        """Schedule an event at global time ``t_min``; returns its id."""
        t_min = int(t_min)
        if t_min < self.now:
            raise ValueError(
                f"cannot schedule in the past: t_min={t_min} < now={self.now} (§6.6)"
            )
        eid = event_id or f"ev-{self._seq}"
        if eid in self._records:
            raise ValueError(f"event id already live: {eid!r}")
        record = SimEventRecord(
            id=eid,
            t_min=t_min,
            priority=int(priority),
            seq=self._seq,
            source=source,
            kind=kind,
            params=dict(params or {}),
            cancellable=bool(cancellable),
        )
        self._seq += 1
        self._records[eid] = record
        heapq.heappush(self._heap, record.key)
        return eid

    def cancel(self, event_id: str) -> None:
        """Cancel a future event (lazy tombstone; §6.3 "если допустимо")."""
        record = self._records.get(event_id)
        if record is None:
            raise KeyError(f"no such live event: {event_id!r}")
        if not record.cancellable:
            raise ValueError(
                f"event {event_id!r} is not cancellable (§6.3: physically fixed)"
            )
        self._tombstones.add(record.key)
        del self._records[event_id]

    def reschedule(self, event_id: str, t_new: int) -> None:
        """Move a future event to a new global time (same id, same seq).

        The old heap entry is tombstoned; the new one keeps the original
        ``seq``, so the event's position among simultaneous releases stays
        deterministic across the move.
        """
        t_new = int(t_new)
        record = self._records.get(event_id)
        if record is None:
            raise KeyError(f"no such live event: {event_id!r}")
        if not record.cancellable:
            raise ValueError(
                f"event {event_id!r} is not reschedulable (§6.3: physically fixed)"
            )
        if t_new < self.now:
            raise ValueError(
                f"cannot reschedule into the past: {t_new} < now={self.now}"
            )
        if t_new == record.t_min:
            return  # a no-op move must not tombstone the live entry
        self._tombstones.add(record.key)
        moved = replace(record, t_min=t_new)
        self._records[event_id] = moved
        heapq.heappush(self._heap, moved.key)

    # ---------------- release (§6.3 chronological processing) ----------------
    def _is_ghost(self, key: tuple[int, int, int, str]) -> bool:
        return key in self._tombstones or key[3] not in self._records

    def due(self, t_now: int) -> list[SimEventRecord]:
        """Peek at every live event with ``t_min <= t_now``, in release order.

        Non-destructive: nothing is consumed or processed (the warp catch-up
        uses this to LOOK at event boundaries before committing to a jump).
        """
        t_now = int(t_now)
        picked = sorted(
            key for key in self._heap if key[0] <= t_now and not self._is_ghost(key)
        )
        return [self._records[key[3]] for key in picked]

    def advance_to(self, t_now: int) -> list[SimEventRecord]:
        """Process every live event with ``t_min <= t_now``; returns them in
        release order ``(t_min, priority, seq)``.

        Handlers registered for the kind (and ``"*"`` catch-alls) run per
        record, in release order, at most once; exceptions propagate (a
        broken handler is a bug, not a skipped event).
        """
        t_now = int(t_now)
        released: list[SimEventRecord] = []
        while self._heap and self._heap[0][0] <= t_now:
            key = heapq.heappop(self._heap)
            if key in self._tombstones:
                self._tombstones.discard(key)
                continue
            if key[3] not in self._records:
                continue  # stale entry of a rescheduled event (defense)
            record = self._records.pop(key[3])
            released.append(record)
            for handler in self._handlers.get(record.kind, []):
                handler(record)
            for handler in self._handlers.get("*", []):
                handler(record)
        self.now = max(self.now, t_now)
        return released

    def next_time(self) -> int | None:
        """Global time of the earliest live event (None when empty)."""
        while self._heap:
            key = self._heap[0]
            if self._is_ghost(key):
                heapq.heappop(self._heap)
                self._tombstones.discard(key)
                continue
            return key[0]
        return None

    # ---------------- processing rules (§6.3 "правила обработки") ----------------
    def register_handler(self, kind: str, handler: EventHandler) -> None:
        """Register a handler for a kind (or ``"*"`` for every kind).

        Delivery order per record: kind handlers first, then catch-alls,
        each group in registration order.
        """
        self._handlers.setdefault(kind, []).append(handler)

    def __len__(self) -> int:
        return len(self._records)


class EventBusBridge:
    """Thin §6.3 adapter: publishes released records as corpus SimEvents.

    The scheduler stays domain-agnostic; this bridge is what the universe
    attaches when processed events must join the JSONL run corpus (every
    record becomes one SimEvent stamped with its exact ``t_min``).
    """

    def __init__(self, scheduler: EventScheduler, bus: EventBus, episode_id: str) -> None:
        self._scheduler = scheduler
        self._bus = bus
        self._episode_id = episode_id
        scheduler.register_handler("*", self._publish)

    def _publish(self, record: SimEventRecord) -> None:
        self._bus.publish(
            SimEvent(
                kind=record.kind,
                episode_id=self._episode_id,
                tick=record.t_min,
                data={"source": record.source, "seq": record.seq, **record.params},
            )
        )
