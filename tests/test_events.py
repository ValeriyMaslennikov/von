"""Event bus and JSONL sink tests (PLAN.md P0-T04 DoD)."""

import json

import pydantic
import pytest

from vnp_sim.core.events import (
    EpisodeFinished,
    EpisodeStarted,
    EventBus,
    JsonlEventSink,
    SimEvent,
    TickEvent,
)


def test_events_are_frozen() -> None:
    ev = TickEvent(episode_id="ep-1", tick=3)
    with pytest.raises((TypeError, pydantic.ValidationError)):
        ev.tick = 4


def test_event_kinds() -> None:
    assert EpisodeStarted(episode_id="e", tick=0).kind == "episode_started"
    assert TickEvent(episode_id="e", tick=1).kind == "tick"
    assert EpisodeFinished(episode_id="e", tick=9).kind == "episode_finished"
    assert SimEvent(kind="custom", episode_id="e", tick=2).kind == "custom"


def test_bus_delivery_order() -> None:
    received: list[str] = []
    bus = EventBus()
    bus.subscribe(lambda e: received.append(f"a:{e.kind}"))
    bus.subscribe(lambda e: received.append(f"b:{e.kind}"))
    bus.publish(TickEvent(episode_id="e", tick=1))
    bus.publish(EpisodeFinished(episode_id="e", tick=2))
    assert received == ["a:tick", "b:tick", "a:episode_finished", "b:episode_finished"]


def test_bus_unsubscribe() -> None:
    received: list[str] = []

    def handler_a(event: SimEvent) -> None:
        received.append(f"a:{event.kind}")

    bus = EventBus()
    bus.subscribe(handler_a)
    bus.publish(TickEvent(episode_id="e", tick=1))
    bus.unsubscribe(handler_a)
    bus.publish(TickEvent(episode_id="e", tick=2))
    assert received == ["a:tick"]


def test_jsonl_sink_writes_corpus(tmp_path) -> None:
    path = tmp_path / "run" / "events.jsonl"
    bus = EventBus()
    with JsonlEventSink(path) as sink:
        bus.subscribe(sink)
        bus.publish(EpisodeStarted(episode_id="ep", tick=0, data={"random_seed": 1}))
        bus.publish(TickEvent(episode_id="ep", tick=1, data={"solar_flux": 0.5}))
        bus.publish(EpisodeFinished(episode_id="ep", tick=1))
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    parsed = [json.loads(line) for line in lines]
    assert [p["kind"] for p in parsed] == ["episode_started", "tick", "episode_finished"]
    for p in parsed:
        assert p["episode_id"] == "ep"
        assert isinstance(p["tick"], int)
    assert parsed[1]["data"] == {"solar_flux": 0.5}


def test_corpus_lines_have_required_fields() -> None:
    # spec 17.5: every event log record must identify the run and the tick.
    for ev in (
        EpisodeStarted(episode_id="ep", tick=0),
        TickEvent(episode_id="ep", tick=1),
        EpisodeFinished(episode_id="ep", tick=2),
    ):
        record = json.loads(ev.model_dump_json())
        assert {"kind", "episode_id", "tick", "data"} <= set(record)
