"""Clock and pacer tests (PLAN.md P0-T07 DoD)."""

import pytest

from vnp_sim.core.clock import NullPacer, RealtimePacer, SimClock


class RecordingPacer:
    def __init__(self) -> None:
        self.ticks: list[int] = []

    def pace(self, tick: int) -> None:
        self.ticks.append(tick)


def test_clock_counts_ticks() -> None:
    clock = SimClock()
    assert clock.tick == 0
    assert clock.advance() == 1
    assert clock.advance() == 2
    assert clock.tick == 2


def test_clock_start_offset() -> None:
    assert SimClock(start_tick=100).advance() == 101


def test_default_pacer_is_null() -> None:
    clock = SimClock()
    assert isinstance(clock.pacer, NullPacer)
    clock.advance()  # must not raise or sleep


def test_pacer_receives_tick_numbers_in_order() -> None:
    rec = RecordingPacer()
    clock = SimClock(pacer=rec)
    for _ in range(3):
        clock.advance()
    assert rec.ticks == [1, 2, 3]


def test_realtime_pacer_rejects_bad_rate() -> None:
    with pytest.raises(ValueError):
        RealtimePacer(0.0)
    with pytest.raises(ValueError):
        RealtimePacer(-1.0)


def test_realtime_pacer_smoke() -> None:
    # High rate, few ticks: pacing must complete without error and stay fast.
    # (Cleanup 2026-12-17: this used to be a pure smoke -- it now PINS the
    # period formula 1/tps as a number: 1000 tps -> exactly 0.001 s.)
    pacer = RealtimePacer(1000.0)
    assert pacer._period == pytest.approx(0.001)
    pacer.pace(1)
    pacer.pace(2)
