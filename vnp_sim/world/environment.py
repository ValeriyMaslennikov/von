"""Environment cycles: day/night solar curve + temperature (PLAN.md P1-T06; spec 5.1).

Class-B analytic model (spec 11.2): the sun follows a sinusoidal elevation over
the sim day (1 tick = 1 sim-minute; 1440 ticks = 1 sol). Solar flux drives unit
charging; temperature is a class-C surface effect for now (thermal wear penalties
arrive with the full model in later phases). Pure function of the tick — no
state, no wall clock (invariant I-5).
"""

from __future__ import annotations

import math


def sun_state(tick: int, cycle_ticks: int) -> tuple[float, float]:
    """Return (flux, elevation_angle_rad) for a tick.

    flux in [0, 1] (0 at night, 1 at noon); angle in [0, pi] over the day,
    negative angles are clamped to night (flux 0).
    """
    phase = (tick % cycle_ticks) / cycle_ticks
    angle = 2.0 * math.pi * phase
    flux = max(0.0, math.sin(angle))
    return flux, angle


def temperature_c(flux: float) -> float:
    """Airless-body surface temperature class-C approximation (Celsius)."""
    return -70.0 + 60.0 * flux
