"""Propulsion roster + staging math (PHYS-V2, owner directive 2026-12-01).

The v3 fleet had exactly one engine (nuclear-pulse, ue = 40 km/s, 15 kN) and no
staging, so the Tsiolkovsky budget for a 4+ ly hop never fit the tank and no
probe could leave Sol. This module keeps the SAME equation (Мещерский's
consequence) but gives the designer a real choice:

  engine family      ue (km/s)   thrust (kN)   note
  -----------------  ---------   -----------   --------------------------------
  chemical              4.4         700        current tech, useless interstellar
  nuclear-thermal       9.2         150        NERVA-class, current-ish
  nuclear-pulse        40.0          15        Orion-class (the v3 default)
  fusion              110.0           5        Daedalus-class, near-future

STAGING. A rocket may split into 1..n modules; every module but the last is
jettisoned once its propellant is spent, so later stages push a lighter stack:

    dv = SUM_j  ue * ln( M_j / (M_j - f_j - s_j) )
    M_0 = dry + fuel,  f_j = fuel/n,  s_j = dry/n  for j < n-1,  s_last = 0

n = 1 collapses to the textbook rocket equation ue*ln((dry+fuel)/dry), which is
exactly what the v3 tests assert, so single-stage ships are unchanged.

THRUST matters as much as ue: the boost phase lasts t = v/(F/m), so a 5 kN
fusion drive takes months to reach 100 km/s. Cruise speed is capped per family
(see CRUISE_CAP_MS) — a probe cannot cruise faster than it can brake.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# --- Mass model (kg) ---
SHIP_DRY_KG = 500.0  # the von Neumann seed: a small self-replicating bus
HOLD_CAP_KG = 300.0  # ore/child-stock carried in the cargo bay (v3 value)
FUEL_CAP_KG = 2_000.0
SHIP_BUILD_COST_KG = 240.0
CHILD_FUEL_SHARE = 0.4  # a parent endows its child with 40% of its propellant

# Cruise-speed caps per family (m/s). Physics: you must be able to brake with
# the propellant you kept, so cruise scales with ue, not with ambition.
CRUISE_INTRA_MS = 8_000.0  # inside one star system (unchanged from v3)
CRUISE_CAP_MS = {
    "chemical": 12_000.0,
    "nuclear-thermal": 25_000.0,
    "nuclear-pulse": 30_000.0,
    "fusion": 120_000.0,
}


@dataclass(frozen=True)
class Engine:
    """One propulsion family. `tier` gates what a mutating genome may reach."""

    name: str
    exhaust_velocity_ms: float
    thrust_n: float
    tier: int
    label: str

    @property
    def ue_kms(self) -> float:
        return self.exhaust_velocity_ms / 1_000.0

    @property
    def thrust_kn(self) -> float:
        return self.thrust_n / 1_000.0

    @property
    def accel_ms2_at(self) -> float:
        """Reference acceleration on the seed bus (F/m at launch mass)."""
        return self.thrust_n / (SHIP_DRY_KG + FUEL_CAP_KG)

    def cruise_ms(self, interstellar: bool) -> float:
        if not interstellar:
            return CRUISE_INTRA_MS
        return CRUISE_CAP_MS.get(self.name, 30_000.0)


ENGINES: dict[str, Engine] = {
    e.name: e
    for e in (
        Engine("chemical", 4_400.0, 700_000.0, 0, "chemical"),
        Engine("nuclear-thermal", 9_200.0, 150_000.0, 1, "NTP"),
        Engine("nuclear-pulse", 40_000.0, 15_000.0, 2, "Orion pulse"),
        Engine("fusion", 110_000.0, 5_000.0, 3, "DDG fusion"),
    )
}

# The v3 default: every first-generation probe starts here.
DEFAULT_ENGINE = "nuclear-pulse"


def engine(name: str) -> Engine:
    """Lookup with a safe fallback (a bad genome must not crash the sim)."""
    return ENGINES.get(name, ENGINES[DEFAULT_ENGINE])


def fuel_for_dv(final_mass_kg: float, dv_ms: float, ue_ms: float) -> float:
    """Tsiolkovsky inverse: m1*(e^(dv/ue) - 1). Unchanged from v3."""
    return final_mass_kg * math.expm1(dv_ms / ue_ms)


def staged_delta_v_kms(dry_kg: float, fuel_kg: float, stages: int, ue_kms: float) -> float:
    """Total Δv budget of a staged ship (km/s).

    Each module carries an equal share of propellant; every module but the last
    also sheds its own structural mass when emptied. One stage reproduces the
    textbook equation, so v3 numbers are untouched.
    """
    import math

    n = max(1, int(stages))
    if dry_kg <= 0.0 or fuel_kg <= 0.0:
        return 0.0
    per_fuel = fuel_kg / n
    per_struct = dry_kg / n
    mass = dry_kg + fuel_kg
    dv = 0.0
    for j in range(n):
        burn = min(per_fuel, mass)
        if burn <= 0.0:
            break
        # The last module is the bus: its structure stays with the payload.
        jettison = 0.0 if j == n - 1 else min(per_struct, mass - burn)
        dry_left = mass - burn - jettison
        if dry_left <= 0.0:
            break
        dv += ue_kms * math.log(mass / dry_left)
        mass = dry_left
    return dv


def hop_duration_s(dist_m: float, v_ms: float, accel_ms2: float) -> float:
    """Boost-cruise-brake calendar time (exact for the 3-phase profile)."""
    d_boost = v_ms * v_ms / (2.0 * accel_ms2)
    if dist_m <= 2.0 * d_boost:
        return 2.0 * math.sqrt(dist_m / accel_ms2)
    return 2.0 * (v_ms / accel_ms2) + (dist_m - 2.0 * d_boost) / v_ms


def hop_dv_ms(v_ms: float) -> float:
    """Out-and-back Δv of a boost-cruise-brake hop (accelerate then stop)."""
    return 2.0 * v_ms


__all__ = [
    "CRUISE_CAP_MS",
    "CRUISE_INTRA_MS",
    "CHILD_FUEL_SHARE",
    "DEFAULT_ENGINE",
    "ENGINES",
    "FUEL_CAP_KG",
    "HOLD_CAP_KG",
    "SHIP_BUILD_COST_KG",
    "SHIP_DRY_KG",
    "Engine",
    "engine",
    "fuel_for_dv",
    "hop_duration_s",
    "hop_dv_ms",
    "staged_delta_v_kms",
]
