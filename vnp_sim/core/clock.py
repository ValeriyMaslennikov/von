"""Simulation clock and tick pacing (PLAN.md P0-T07; spec 8.1).

Sim logic only ever sees logical tick numbers (invariant I-5). Wall-clock
pacing is isolated behind the Pacer protocol: batch mode uses NullPacer,
realtime mode uses RealtimePacer — the only code allowed to read the wall
clock, and it is not part of sim logic. Pause/step/resume for the gateway
(P7-T01) is expressed by the caller controlling how many times it advances the
clock; the world state itself never sees a pause.
"""

from __future__ import annotations

import time
from typing import Protocol


class Pacer(Protocol):
    """Pacing hook called by SimClock after each tick advance."""

    def pace(self, tick: int) -> None: ...


class NullPacer:
    """Batch mode: no pacing, ticks run as fast as the CPU allows."""

    def pace(self, tick: int) -> None:
        return None


class RealtimePacer:
    """Realtime mode: paces ticks against the wall clock (PLAN.md 4.2).

    This is the only place the simulation process reads wall-clock time, and
    only as a wrapper OUTSIDE sim logic (invariant I-5): with a NullPacer the
    loop is byte-identical and never touches time.monotonic.
    """

    def __init__(self, ticks_per_second: float) -> None:
        if ticks_per_second <= 0:
            raise ValueError(f"ticks_per_second must be > 0, got {ticks_per_second}")
        self._period = 1.0 / ticks_per_second
        self._start: float | None = None

    def pace(self, tick: int) -> None:
        if self._start is None:
            self._start = time.monotonic()
            return
        target = self._start + tick * self._period
        delay = target - time.monotonic()
        if delay > 0:
            time.sleep(delay)


class SimClock:
    """Logical tick counter with pluggable pacing (PLAN.md section 4.2)."""

    def __init__(self, pacer: Pacer | None = None, start_tick: int = 0) -> None:
        self._tick = int(start_tick)
        self._pacer: Pacer = pacer if pacer is not None else NullPacer()

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def pacer(self) -> Pacer:
        return self._pacer

    def advance(self) -> int:
        """Advance one tick; returns the new tick number."""
        self._tick += 1
        self._pacer.pace(self._tick)
        return self._tick
