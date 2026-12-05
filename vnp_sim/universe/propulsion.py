"""Propulsion roster + staging math (PHYS-V2, owner directive 2026-12-01).

The v3 fleet had exactly one engine (nuclear-pulse, ue = 40 km/s, 15 kN) and no
staging, so the Tsiolkovsky budget for a 4+ ly hop never fit the tank and no
probe could leave Sol. This module keeps the SAME equation (Мещерский's
consequence) but gives the designer a real choice:

  engine family      ue (km/s)   thrust (MN)   note
  -----------------  ---------   ------------   --------------------------------
  chemical              4.4          12.0        current tech, useless interstellar
  nuclear-thermal       9.2           6.0        NERVA-class, current-ish
  nuclear-pulse        40.0           3.0        Orion-class (the fleet default)
  fusion              110.0           4.0        Daedalus-class, near-future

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
SHIP_DRY_KG = 120_000.0  # the von Neumann seed bus (>= 100 t, directive 2026-12-04)
HOLD_CAP_KG = 200_000.0  # ore/child-stock: one 150 t child build fits aboard
FUEL_CAP_KG = 450_000.0  # mass ratio 4.75 on the seed bus (Tsiolkovsky-honest)
# Build cost is DERIVED, not flat: a child is the sum of its component masses
# (the Assembly in engineering/probe.py guarantees dry == component sum)
# times a production-loss factor (swarf, slag, failed prints; §9.2 waste).
BUILD_LOSS_FACTOR = 1.25  # ore kg per kg of finished dry mass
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
    """One propulsion family. `tier` gates what a mutating genome may reach.

    PHYS stage 3 (owner instruction §6): `rated_burn_s` is the rated operating
    time between overhauls -- cumulative seconds of thrust. Past 50% of the
    resource the drive starts losing efficiency (see `ue_degradation_factor`);
    the loss saturates at 150% of the resource. Class-B ordering of the rates
    (pulse/fusion drives are pulse-rated devices, chemical chambers erode
    fastest in seconds of burn).
    """

    name: str
    exhaust_velocity_ms: float
    thrust_n: float
    tier: int
    label: str
    rated_burn_s: float = 36_000.0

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


# Thrusts are sized for the 100-500 t seed-ship class (owner directive
# 2026-12-04: the fleet is tonnage-scale). kN-class drives under a 500+
# tonne stack would put the boost phase at months of burn and blow every
# rated resource on a single departure.
ENGINES: dict[str, Engine] = {
    e.name: e
    for e in (
        Engine("chemical", 4_400.0, 12_000_000.0, 0, "chemical", rated_burn_s=36_000.0),
        Engine("nuclear-thermal", 9_200.0, 6_000_000.0, 1, "NTP", rated_burn_s=108_000.0),
        Engine("nuclear-pulse", 40_000.0, 3_000_000.0, 2, "Orion pulse", rated_burn_s=180_000.0),
        Engine("fusion", 110_000.0, 4_000_000.0, 3, "DDG fusion", rated_burn_s=360_000.0),
    )
}

# Engine wear (PHYS stage 3, owner instruction section 6: rated operating
# time and efficiency loss past the resource).
# The efficiency loss is linear between 50% and 150% of the rated operating
# time; fresh engines are exact (all pre-existing numbers hold at engine_s=0).
UE_LOSS_MAX = 0.08  # ue at -8% once the resource is 150% spent

# PHYS stage 7 (spec §6 resource, §10.3 failure levels, §10.4 repair):
# past ENGINE_FAIL_FRACTION of the rated resource the drive FAILS HARD
# (chamber erosion / pulse-plate fatigue finish what the ue degradation
# started): the craft is grounded until an overhaul. The failure point
# matches where ue degradation saturates (150%) -- the same physics.
ENGINE_FAIL_FRACTION = 1.5

# The bus fatigues from burn heat cycling (spec §10.3 D(t+dt)=D(t)+k*dt,
# same physics family as the drones' per-hop wear 2e-4/km*s): every km/s
# of burn dv adds SHIP_BUS_WEAR_PER_DV_KMS of irreparable damage to the
# bus systems (power/thermal/structure/computation). At 1.0 the probe is
# LOST (level 4, terminal -- PLAN 4.8). Calibration: a 120 t bus cycled
# through full mining visits (transit+landing+ascent ~ 80 km/s) wears out
# in ~12 visits -- the ACTIVE fleet turns over on a century scale, which
# is the selection pressure the evolution loop needs. 5x the drone rate:
# the big stack cycles its structure harder than a 300 kg rover does.
# Class-C: wear accrues from OPERATING stress only -- a coasting probe
# (interstellar transit ~30-40 kyr) ages negligibly, no calendar death
# can kill a flight. Refit (§10.4) restores the DRIVE, never the bus.
BUS_WEAR_PER_DV_KMS = 1.0e-3


def ue_degradation_factor(
    burn_s: float, rated_burn_s: float, max_loss: float = UE_LOSS_MAX
) -> float:
    """Efficiency multiplier of a drive with `burn_s` of cumulative thrust.

    1.0 below 50% of the resource, then linear down to (1 - max_loss) at
    150% of the resource. Documented class-C approximation of chamber
    erosion / pulse-plate fatigue: efficiency first, no hard failure here
    (hard per-craft failure lives with the per-part wear system).
    """
    if rated_burn_s <= 0.0:
        return 1.0
    x = (burn_s / rated_burn_s - 0.5) / 1.0
    return 1.0 - max_loss * min(1.0, max(0.0, x))


def burn_time_s(dv_ms: float, thrust_n: float, ignition_mass_kg: float) -> float:
    """Duration of an impulsive burn: t = dv / (F/m0) = dv * m0 / F.

    m0 is the stack mass AT IGNITION (before the propellant leaves). Class-C:
    uses the constant-start mass instead of integrating the rising
    acceleration -- honest to first order, and it never undercounts the
    engine hours.
    """
    if thrust_n <= 0.0 or ignition_mass_kg <= 0.0:
        return 0.0
    return dv_ms * ignition_mass_kg / thrust_n

# The v3 default: every first-generation probe starts here.
DEFAULT_ENGINE = "nuclear-pulse"


def engine(name: str) -> Engine:
    """Lookup with a safe fallback (a bad genome must not crash the sim)."""
    return ENGINES.get(name, ENGINES[DEFAULT_ENGINE])


def fuel_for_dv(final_mass_kg: float, dv_ms: float, ue_ms: float) -> float:
    """Tsiolkovsky inverse: m1*(e^(dv/ue) - 1). Unchanged from v3."""
    return final_mass_kg * math.expm1(dv_ms / ue_ms)


def staged_delta_v_kms(dry_kg: float, fuel_kg: float, stages: int, ue_kms: float) -> float:
    """Total Δv budget of a staged ship (km/s) -- SEQUENTIAL model.

    PHYS stage 4 (owner directive "не создавай фиктивную физику"): a stage
    first burns its propellant share (Tsiolkovsky on the CURRENT stack), and
    only then sheds its own structural mass. Jettison leaves at the ship's
    own velocity: it carries no momentum, so it must NOT enter the rocket
    equation -- it only lightens the stack for the NEXT burn. (The pre-stage-4
    draft folded `jettison` into the burn's mass ratio, which credited the
    craft with Δv from dropping inert mass -- a fictitious impulse.)

    Every module but the last sheds dry/n when emptied; the last module is
    the bus and keeps its structure. n = 1 collapses to the textbook equation
    ue*ln((dry+fuel)/dry), exactly what the v3 tests assert.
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
        if mass <= 0.0:
            break
        burn = min(per_fuel, mass)
        if burn <= 0.0:
            break
        # The burn: propellant leaves at -ue; Tsiolkovsky on the stack.
        dv += ue_kms * math.log(mass / (mass - burn))
        mass -= burn
        # The shed: the emptied module drops its structure AT SHIP VELOCITY.
        # Mass for the next stage, no momentum of its own.
        if j < n - 1:
            mass -= min(per_struct, mass)
    return dv


def staged_fuel_for_dv(
    final_mass_kg: float, dv_ms: float, ue_ms: float, stages: int
) -> float:
    """Propellant needed to BUY dv_ms with a staged stack (inverse model).

    The forward model is `staged_delta_v_kms(final_mass, F, stages, ue)`: it is
    monotone increasing in F, so the ticket price is found by bisection. With
    one stage this reduces EXACTLY to `fuel_for_dv(final_mass, dv, ue)` (same
    algebra: ue*ln((m+F)/m) = dv  <=>  F = m*(e^(dv/ue)-1)), so every
    pre-existing single-stage number is untouched.

    Why this belongs in the flight model (PHYS stage 4, spec §7 "При отделении
    ступени её масса ... исключается из расчёта"): the sim used to CHARGE for
    hops by the non-staged equation even for a 5-module stack, so a designed
    multi-stage probe paid for its staging without ever getting the benefit --
    staging was cosmetic. Charging by the staged inverse makes the designed
    structure real: a 5-stage ticket costs ~2.5x less propellant than the
    same-dv single stage (the shed modules stop being carried as dead mass).

    Landing/ascent burns stay on the non-staged equation: the modules are
    already gone by then, and the ledger keeps the full dry mass, which makes
    those burns conservative (they overpay, never underpay).
    """
    import math

    n = max(1, int(stages))
    if dv_ms <= 0.0 or final_mass_kg <= 0.0:
        return 0.0
    if n == 1:
        return fuel_for_dv(final_mass_kg, dv_ms, ue_ms)
    ue_kms = ue_ms / 1_000.0
    dv_kms = dv_ms / 1_000.0
    hi = max(1.0, final_mass_kg)
    # Expand the bracket until it covers the request (monotone forward model).
    for _ in range(200):
        if staged_delta_v_kms(final_mass_kg, hi, n, ue_kms) >= dv_kms:
            break
        hi *= 2.0
    else:
        return float("inf")  # no finite stack reaches dv with this drive
    lo = 0.0
    for _ in range(80):  # 80 halvings: exact to float precision
        mid = 0.5 * (lo + hi)
        if staged_delta_v_kms(final_mass_kg, mid, n, ue_kms) < dv_kms:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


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
    "BUS_WEAR_PER_DV_KMS",
    "CHILD_FUEL_SHARE",
    "CRUISE_CAP_MS",
    "CRUISE_INTRA_MS",
    "DEFAULT_ENGINE",
    "ENGINES",
    "ENGINE_FAIL_FRACTION",
    "FUEL_CAP_KG",
    "HOLD_CAP_KG",
    "SHIP_BUILD_COST_KG",
    "SHIP_DRY_KG",
    "UE_LOSS_MAX",
    "Engine",
    "burn_time_s",
    "engine",
    "fuel_for_dv",
    "hop_duration_s",
    "hop_dv_ms",
    "staged_delta_v_kms",
    "staged_fuel_for_dv",
    "ue_degradation_factor",
]
