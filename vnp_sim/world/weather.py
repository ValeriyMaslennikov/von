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
from vnp_sim.world import geochem as geochem_mod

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

# --- Night 26 (TZ-UNIVERSE-REALISM): per-body hazard profiles ----------------
#
# The original model was a single martian analog (thin CO2 veil, dust
# lifted by insolation gradients). Night 26 parameterizes the ledger by
# the body's own retained atmosphere -- measured for real bodies (TZ
# section 1), derived by the retention model for seeded worlds:
#
#   airless ("") -- no medium to lift dust or carry a cold front: the
#     sol curve alone (the lunar/Mercurian regime); ZERO draws.
#   thin -- the measured Mars calibration above, unchanged (the model
#     IS the thin-veil analog).
#   thick, venusian (CO2-dominant, >=10 bar) -- the PERMANENT global deck:
#     Venus's surface light is ~1-3% of the orbital flux (Venera 9/10
#     lander photometry; Seiff 1985 -- the diffuse trickle under 92 bar
#     of cloud), a CONSTANT, not a stochastic event; ZERO draws (deep
#     weather -- the deck's circulation -- is registry section 7).
#   thick, other (Earth/Titan-class) -- CLOUD EVENTS: synoptic systems
#     attenuate the surface insolation (overcast transmits ~40-90% of
#     clear-sky, measured terrestrial meteorology -- class-B band) and
#     the dense veil's thermal inertia damps the cold excursion (Venus's
#     measured day-night range is < ~3 C; Earth cold snaps sit far above
#     the martian band).
CLOUDS_PER_LOCAL_YEAR = 4.0  # synoptic systems per local year (Earth-like tempo)
CLOUD_DEPTH_MIN, CLOUD_DEPTH_MAX = 0.10, 0.45  # overcast attenuation share
CLOUD_DUR_SOL_MIN, CLOUD_DUR_SOL_MAX = 2, 15  # inclusive bounds (integers)
THICK_COLD_DELTA_MIN, THICK_COLD_DELTA_MAX = -12.0, -2.0  # inertia-damped band
VENUSIAN_FLUX_MULT = 0.02  # the permanent-deck surface light share (Venera)
_VENUSIAN_PRESSURE_BAR = 10.0  # >= this + CO2-dominant = the venusian regime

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
    same (episode_seed, planet_id, period_days, atmosphere...) produce
    byte-identical sequences; a pickled ledger resumes from its exact
    draw state.

    Night 26 hazard profiles (see the constants block): atmosphere=None
    keeps the original single martian-analog model -- every historical
    call shape and pinned env stream replays byte-identically; "" is the
    airless calm (zero draws); "thin" is the same martian calibration;
    "thick" splits into the venusian constant deck (CO2 >= 10 bar) and
    the Earth/Titan-class cloud regime.
    """

    def __init__(
        self,
        episode_seed: int,
        planet_id: str,
        period_days: float,
        atmosphere: str | None = None,
        composition: str = "",
        pressure_bar: float | None = None,
    ):
        self._rng = generator(stream_seed(int(episode_seed), f"env:{planet_id}"))
        # The local year in sols (the seasonal cycle the frequencies scale
        # with): the planet's orbital period in days IS the sol count of the
        # class-B model (one sol = one local rotation = 1440 ticks).
        self._year_sols = max(1.0, float(period_days))
        self._sol = -1  # the last sol the ledger has priced
        # The body's hazard profile (night 26): None -> the original single
        # martian-analog model (the historical shape).
        if atmosphere is None or atmosphere == "thin":
            self._profile = "martian"
        elif atmosphere == "":
            self._profile = "airless"
        elif (
            pressure_bar is not None
            and pressure_bar >= _VENUSIAN_PRESSURE_BAR
            # The DOMINANT constituent, never a substring: the CO2-deck
            # regime is Venus's (96.5% CO2 at 92 bar), while a 20-bar N2
            # world whose fact line mentions "следы CO2" is a cloudy
            # Earth/Titan-class veil, not a permanent deck.
            and geochem_mod.dominant_gas(composition) == "CO2"
        ):
            self._profile = "venusian"
        else:
            self._profile = "cloudy"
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
        if self._profile == "cloudy":
            rate, dmin, dmax, dur_lo, dur_hi = (
                CLOUDS_PER_LOCAL_YEAR,
                CLOUD_DEPTH_MIN,
                CLOUD_DEPTH_MAX,
                CLOUD_DUR_SOL_MIN,
                CLOUD_DUR_SOL_MAX,
            )
        else:
            rate, dmin, dmax, dur_lo, dur_hi = (
                DUST_STORMS_PER_LOCAL_YEAR,
                DUST_DEPTH_MIN,
                DUST_DEPTH_MAX,
                DUST_DUR_SOL_MIN,
                DUST_DUR_SOL_MAX,
            )
        gap = self._rng.exponential(self._year_sols / rate)
        start = self._sol + 1 + int(gap)  # >= 1 clear sol after the gap
        # the parameters are drawn AT ARMING time (a fixed per-event draw
        # count keeps the stream order independent of query patterns)
        depth = float(self._rng.uniform(dmin, dmax))
        dur = int(self._rng.integers(dur_lo, dur_hi + 1))
        self._storm_start = start
        self._storm_end = start + dur
        self._storm_depth = depth

    def _arm_cold(self) -> None:
        if self._profile == "cloudy":
            dmin, dmax = THICK_COLD_DELTA_MIN, THICK_COLD_DELTA_MAX
        else:
            dmin, dmax = COLD_DELTA_MIN, COLD_DELTA_MAX
        gap = self._rng.exponential(self._year_sols / COLD_WAVES_PER_LOCAL_YEAR)
        start = self._sol + 1 + int(gap)
        delta = float(self._rng.uniform(dmin, dmax))
        dur = int(self._rng.integers(COLD_DUR_SOL_MIN, COLD_DUR_SOL_MAX + 1))
        self._cold_start = start
        self._cold_end = start + dur
        self._cold_delta = delta

    def _advance_to(self, sol: int) -> None:
        # Airless/venusian worlds never draw: the profile is a constant of
        # the body (no stochastic hazards exist there at this model's depth).
        if self._profile in ("airless", "venusian"):
            self._sol = max(self._sol, sol)
            return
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
        if self._profile == "airless":
            return _CLEAR
        if self._profile == "venusian":
            # The permanent deck: a CONSTANT dim trickle, not an event (the
            # deep-atmosphere circulation lives in registry section 7).
            return WeatherState(
                flux_mult=VENUSIAN_FLUX_MULT, temp_delta_c=0.0, storm=False, cold=False
            )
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
    "CLOUDS_PER_LOCAL_YEAR",
    "CLOUD_DEPTH_MAX",
    "CLOUD_DEPTH_MIN",
    "CLOUD_DUR_SOL_MAX",
    "CLOUD_DUR_SOL_MIN",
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
    "THICK_COLD_DELTA_MAX",
    "THICK_COLD_DELTA_MIN",
    "VENUSIAN_FLUX_MULT",
    "WeatherLedger",
    "WeatherState",
]
