"""Stochastic environment (ENV-1, TZ-SIM-DEEPENING §7): deterministic weather.

Class-B weather events on top of the periodic sol curve: DUST STORMS (the
insolation drops -- Opportunity 2018 lost ~95% of its power at the peak of
the planet-encircling storm; regional storms, tau 2-5, are milder) and
COLD WAVES (the thermal load grows -- martian winter nights reach -140 C
against the -70 C climate mean). The frequencies scale with the LOCAL year
(the planet's orbital period), the amplitudes with the observed bands.

Determinism (invariant I-3/I-5): every planet draws from its OWN registered
RNG stream ``env:<planet_id>`` (stream_seed of the EPISODE seed -- a stream
independent of ``surface:<planet_id>``, so the weather never consumes the
terrain/unit draws). The ledger advances sol by sol with a FIXED draw order
(storm marker first, cold marker second) and is stateful-but-lazy: any
forward query sequence produces byte-identical weather for the same seed,
a pickled ledger resumes exactly where it stopped.

Gate: ``VON_ENV_STOCH=1`` (the owner-gate pattern). CLOSED (default): no
ledger is built, no number is touched -- every historical run replays
byte-identically (the witness hash pins this).

Honest class-B simplification (fixed in TZ §7): the analytic warp integrals
(the sol-prefix tables) price the CLIMATE only -- weather has an exact form
on the stepwise windows, where the units actually live (the §6.4 fallback
rule: no analytic form -> stepwise windows).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from vnp_sim.core.rng import generator, stream_seed

# --- owner gate (PHASE 6/12 slice ENV-1): flip per run via VON_ENV_STOCH=1 ---
ENV_STOCH: bool = os.environ.get("VON_ENV_STOCH", "0") == "1"

# --- the martian analogs (class-B constants; sources in the TZ §7) -----------
MARS_YEAR_DAYS = 687.0  # the martian year: the frequency's local scaling base

# Dust storms: a Poisson process over local years. Zurek & Martin (1993):
# planet-encircling storms ~1 per 3.4 martian years; REGIONAL storms are
# more frequent -- the class-B slice prices the regional tempo.
DUST_STORMS_PER_LOCAL_YEAR = 1.5
# Depth = the share of insolation LOST. Opportunity 2018 (JPL mission
# reports): ~95% power loss at the global storm's peak opacity (tau ~10);
# regional storms (tau 2-5) are milder -- the band sits below the extreme.
DUST_DEPTH_MIN, DUST_DEPTH_MAX = 0.45, 0.85
# Duration: regional storms last weeks to months of observations.
DUST_DUR_SOL_MIN, DUST_DUR_SOL_MAX = 10, 60  # inclusive bounds (integers)

# Cold waves: one seasonal minimum per local year.
COLD_WAVES_PER_LOCAL_YEAR = 1.0
# Delta = the temperature SHIFT (Celsius, negative). Martian winter nights
# reach -140 C against the -70 C climate mean the sol curve carries
# (REMS/MEDA nightly profiles; the band is the class-B winter excursion).
COLD_DELTA_MIN, COLD_DELTA_MAX = -70.0, -30.0
COLD_DUR_SOL_MIN, COLD_DUR_SOL_MAX = 5, 30  # inclusive bounds (integers)

SOL_TICKS = 1440  # one sol of surface ticks (the shared clock)


@dataclass(frozen=True)
class WeatherState:
    """The weather at one sol (immutable, snapshot-safe)."""

    flux_mult: float  # the insolation multiplier (1.0 = clear)
    temp_delta_c: float  # the temperature shift (0.0 = clear)
    storm: bool  # a dust storm is active
    cold: bool  # a cold wave is active

    def as_dict(self) -> dict[str, Any]:
        return {
            "flux_mult": round(self.flux_mult, 4),
            "temp_delta_c": round(self.temp_delta_c, 2),
            "storm": self.storm,
            "cold": self.cold,
        }


_CLEAR = WeatherState(1.0, 0.0, False, False)


class WeatherLedger:
    """One planet's deterministic weather (the registered env:<pid> stream).

    The ledger draws FORWARD sol by sol. Per sol, in a FIXED order: the
    storm hazard (arm the next start when none is pending -- one
    exponential interval draw; draw depth+duration when a storm STARTS),
    then the cold hazard (the same discipline). Any two ledgers with the
    same (episode_seed, planet_id, period_days) produce byte-identical
    sequences; a pickled ledger resumes from its exact draw state.
    """

    def __init__(self, episode_seed: int, planet_id: str, period_days: float):
        self._rng = generator(stream_seed(int(episode_seed), f"env:{planet_id}"))
        # The local year in sols (the seasonal cycle the frequencies scale
        # with): the planet's orbital period in days IS the sol count of the
        # class-B model (one sol = one local rotation = 1440 ticks).
        self._year_sols = max(1.0, float(period_days))
        self._sol = -1  # the last sol the ledger has priced
        # Per-hazard state machine: the sol interval the event covers.
        self._storm_start = 0
        self._storm_end = -1  # inactive (start > end)
        self._storm_depth = 0.0
        self._cold_start = 0
        self._cold_end = -1
        self._cold_delta = 0.0

    @property
    def year_sols(self) -> float:
        """The local year this ledger prices (the frequency's scaling base)."""
        return self._year_sols

    # ---------------- the draw primitives (fixed order) ----------------
    def _arm_storm(self) -> None:
        """Draw the next storm: one interval draw now, parameters at start."""
        gap = self._rng.exponential(self._year_sols / DUST_STORMS_PER_LOCAL_YEAR)
        start = self._sol + 1 + int(gap)  # >= 1 clear sol after the gap
        # the parameters are drawn AT ARMING time (a fixed per-event draw
        # count keeps the stream order independent of query patterns)
        depth = float(self._rng.uniform(DUST_DEPTH_MIN, DUST_DEPTH_MAX))
        dur = int(self._rng.integers(DUST_DUR_SOL_MIN, DUST_DUR_SOL_MAX + 1))
        self._storm_start = start
        self._storm_end = start + dur
        self._storm_depth = depth

    def _arm_cold(self) -> None:
        gap = self._rng.exponential(self._year_sols / COLD_WAVES_PER_LOCAL_YEAR)
        start = self._sol + 1 + int(gap)
        delta = float(self._rng.uniform(COLD_DELTA_MIN, COLD_DELTA_MAX))
        dur = int(self._rng.integers(COLD_DUR_SOL_MIN, COLD_DUR_SOL_MAX + 1))
        self._cold_start = start
        self._cold_end = start + dur
        self._cold_delta = delta

    def _advance_to(self, sol: int) -> None:
        while self._sol < sol:
            self._sol += 1
            # fixed order: the storm hazard first, the cold hazard second
            if self._sol >= self._storm_end:
                self._arm_storm()
            if self._sol >= self._cold_end:
                self._arm_cold()

    # ---------------- the public read ----------------
    def at(self, sol: int) -> WeatherState:
        """Weather at a sol (forward-only; any replay sequence is identical)."""
        self._advance_to(int(sol))
        storm = self._storm_start <= self._sol < self._storm_end
        cold = self._cold_start <= self._sol < self._cold_end
        if not storm and not cold:
            return _CLEAR
        return WeatherState(
            flux_mult=(1.0 - self._storm_depth) if storm else 1.0,
            temp_delta_c=self._cold_delta if cold else 0.0,
            storm=storm,
            cold=cold,
        )


# NOTE (layer contract, phase_plan_1_3.md P1): this module stays DOWNWARD --
# it never imports vnp_sim.universe. The sim-level ledger cache (which knows
# the planets' orbital periods) lives in the universe layer (economy.py).


__all__ = [
    "COLD_DELTA_MAX",
    "COLD_DELTA_MIN",
    "COLD_DUR_SOL_MAX",
    "COLD_DUR_SOL_MIN",
    "COLD_WAVES_PER_LOCAL_YEAR",
    "DUST_DEPTH_MAX",
    "DUST_DEPTH_MIN",
    "DUST_DUR_SOL_MAX",
    "DUST_DUR_SOL_MIN",
    "DUST_STORMS_PER_LOCAL_YEAR",
    "ENV_STOCH",
    "MARS_YEAR_DAYS",
    "SOL_TICKS",
    "WeatherLedger",
    "WeatherState",
]
