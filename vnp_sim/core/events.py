"""Typed events, in-process pub/sub, JSONL corpus sink (PLAN.md P0-T04; spec 8.2).

The event log IS the run corpus (PLAN.md section 5): every event carries
`episode_id` and `tick` (spec 17.5 reproducibility fields) and is written as
one JSON object per line. Events are frozen (immutable) and must never contain
wall-clock data (invariant I-5) — only simulated time. Operational logs via
structlog are a separate stream and are NOT part of the corpus.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SimEvent(BaseModel):
    """Base event: kind + episode/tick addressing + structured payload."""

    model_config = ConfigDict(frozen=True)

    kind: str
    episode_id: str
    tick: int
    data: dict[str, Any] = Field(default_factory=dict)


class EpisodeStarted(SimEvent):
    kind: Literal["episode_started"] = "episode_started"


class TickEvent(SimEvent):
    kind: Literal["tick"] = "tick"


class EpisodeFinished(SimEvent):
    kind: Literal["episode_finished"] = "episode_finished"


EventHandler = Callable[[SimEvent], None]


class EventBus:
    """Synchronous in-process pub/sub with deterministic subscriber order."""

    def __init__(self) -> None:
        self._subscribers: list[EventHandler] = []

    def subscribe(self, handler: EventHandler) -> None:
        """Register a handler; delivery order = subscription order."""
        self._subscribers.append(handler)

    def unsubscribe(self, handler: EventHandler) -> None:
        """Remove a handler (used by the gateway to swap corpus sinks)."""
        self._subscribers.remove(handler)

    def publish(self, event: SimEvent) -> None:
        """Deliver to all subscribers in subscription order; errors propagate."""
        for handler in list(self._subscribers):
            handler(event)


class JsonlEventSink:
    """Corpus writer: one JSON object per line with deterministic field order.

    Field order follows the pydantic model declaration (kind, episode_id,
    tick, data), so an identical event sequence always produces identical
    bytes (invariant I-3). Line endings are forced to LF for cross-platform
    byte-stability.
    """

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("w", encoding="utf-8", newline="\n")

    def __call__(self, event: SimEvent) -> None:
        self._fh.write(event.model_dump_json() + "\n")

    def __enter__(self) -> JsonlEventSink:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._fh.flush()
        self._fh.close()
