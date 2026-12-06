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


# --- PHYS stage 9 (spec §7/§11.2): honest surface launch + drone drop tanks ---

# Gravity losses of a surface-to-orbit ascent. The burn is impulsive (class-C
# trajectory) but its DURATION is real: t = dv*m0/F (burn_time_s convention,
# constant-start mass), and while the craft climbs, gravity taxes it:
#     dv = v_orb + g*t*mean_sin(pitch)  with  t = dv*m0/F  and  T = F/(m0*g)
#   =>  dv = v_orb * T / (T - K),  K = mean_sin(pitch) of the pitch program.
# K is calibrated on real launch families (class-B anchor): Saturn V
# (T ~ 1.2 at liftoff) pays ~1.5 km/s of gravity losses on ~9.3 km/s ideal,
# i.e. K = loss/dv * T ~ 0.2. Below T = 1 the hover-climb constraint forces a
# steeper program: K blends toward the hover physics (a craft at T slightly
# below 1 spends nearly all its thrust on holding itself up). A stack whose
# T does not clear K(T) cannot climb at ANY pitch of this class -- the launch
# is refused outright (the honest answer: lighten the stack or fit more thrust;
# ASCENT_DV_MAX_MULT caps the program class: real vehicles never pay 3x).
ASCENT_K_BASE = 0.2  # mean sin(pitch), T >= 1 launch family (class-B anchor)
ASCENT_K_HOVER_SLOPE = 0.8  # dK per unit of (1 - T) below T = 1
ASCENT_DV_MAX_MULT = 3.0  # refusal ceiling on dv/v_orb (program-class cap)


def ascent_k_factor(twr: float) -> float:
    """Mean sin(pitch) of the ascent program for a thrust-to-weight T.

    T >= 1: the calibrated gravity-turn family (K ~ 0.2). T < 1: the program
    must stay steeper to keep climbing, K blends linearly toward the hover
    ceiling (K -> T as T drops: at the blend point all thrust fights gravity).
    """
    if twr >= 1.0:
        return ASCENT_K_BASE
    return min(twr, ASCENT_K_BASE + ASCENT_K_HOVER_SLOPE * (1.0 - twr))


def ascent_dv_ms(
    v_orb_ms: float, m_ignition_kg: float, thrust_n: float, g_ms2: float
) -> float:
    """Honest Meshchersky surface launch (PHYS stage 9, spec §8/§11.2).

    The ascent must BUY the circular orbital speed on top of gravity losses
    priced from the craft's REAL stack (mass at ignition, engine thrust, local
    gravity) -- not from a blind constant. dv = v_orb*T/(T-K(T)) where
    T = F/(m0*g) and t = dv*m0/F is the burn duration the gravity tax
    integrates over (t = dv*m0/F is linear in dv, hence the closed form).

    Returns math.inf when the launch is refused: K(T) >= T (no pitch program
    of this class climbs) or the honest multiplier would exceed
    ASCENT_DV_MAX_MULT (the program-class fiction ceiling). Drag is NOT
    modelled (the sim has no atmosphere yet -- class-C, documented); the
    rotation bonus of the launch site is neglected (conservative).
    """
    if v_orb_ms <= 0.0 or m_ignition_kg <= 0.0 or thrust_n <= 0.0 or g_ms2 <= 0.0:
        return math.inf
    twr = thrust_n / (m_ignition_kg * g_ms2)
    k = ascent_k_factor(twr)
    if twr <= k:
        return math.inf
    mult = twr / (twr - k)
    if mult > ASCENT_DV_MAX_MULT:
        return math.inf
    return v_orb_ms * mult


def drop_tank_walk(
    core_kg: float,
    cargo_kg: float,
    n_tanks: int,
    shell_kg: float,
    tank_cap_kg: float,
    pool_kg: float,
    ue_ms: float,
    phase_dv_ms: tuple[float, ...] = (),
    burn_kg: float | None = None,
) -> dict[str, float]:
    """Burn propellant through the DROP-TANK sequence (spec §7).

    The pool fills the craft AT DEPARTURE in feed order: drop tank 1 (content
    = min(cap, pool left)), tank 2, ..., core tank. The flight burns
    `burn_kg` of that pool (default: the whole pool) THROUGH the sequence;
    the shell of a tank is SHED the moment the burn empties that tank -- a
    tank the ticket does not empty stays attached with its leftover. A shed
    leaves at the craft's own velocity: it carries no momentum, so it must
    NOT enter the rocket equation -- it only lightens the next burn (the
    same sequential rule as the ships' `staged_delta_v_kms`, PHYS stage 4).

    Returns: 'dv_ms' (total bought by the burn), 'fuel_by_phase' (list aligned
    with `phase_dv_ms` -- each phase's dv is bought in order; a burn spanning
    a phase boundary shares its fuel proportionally to the dv portions, a
    class-C split used only for the per-burn heat pricing), 'shells_shed_kg',
    'shells_left_kg' (tanks still attached).
    """
    n = max(0, int(n_tanks))
    if burn_kg is None:
        burn_kg = pool_kg
    # Fill order at departure (independent of how much will burn).
    contents: list[float] = []
    left = pool_kg
    for _ in range(n):
        c = min(tank_cap_kg, max(0.0, left))
        contents.append(c)
        left -= c
    core_content = max(0.0, left)
    m = core_kg + n * shell_kg + cargo_kg + pool_kg
    to_burn = max(0.0, min(burn_kg, pool_kg))
    dv_total = 0.0
    sheds = 0
    per_phase = [0.0] * len(phase_dv_ms)
    chunks: list[tuple[float, float]] = []  # (dv, fuel) burned, in order
    segments: list[tuple[float, bool]] = [(contents[i], True) for i in range(n)]
    segments.append((core_content, False))
    for fuel_seg, is_tank in segments:
        if to_burn <= 1e-12:
            break
        burn = min(fuel_seg, to_burn)
        if burn <= 1e-12:
            continue  # an unfilled (or already dry) segment
        if m - burn <= 0.0:
            break
        dv = ue_ms * math.log(m / (m - burn))
        chunks.append((dv, burn))
        dv_total += dv
        m -= burn
        to_burn -= burn
        if is_tank and fuel_seg - burn <= 1e-9:
            m -= shell_kg  # the emptied module drops its shell at craft velocity
            sheds += 1
    # Allocate the burned fuel to the requested phases, in order -- EXACTLY,
    # not by dv proportions: each phase consumes m*(1-e^(-dv/ue)) from the
    # current stack, crossing chunk boundaries (a tank empties mid-phase ->
    # its shell drops and the phase continues on the lighter stack). This is
    # the same telescoped algebra the legacy backward chain used; the split
    # prices the per-burn heat soak and must be audit-exact.
    if phase_dv_ms:
        m_now = core_kg + n * shell_kg + cargo_kg + pool_kg
        seg_idx = 0
        for j, dv_need in enumerate(phase_dv_ms):
            dv_left = dv_need
            while dv_left > 1e-9 and seg_idx < len(segments):
                fuel_seg, is_tank = segments[seg_idx]
                if fuel_seg <= 1e-12:
                    seg_idx += 1
                    continue
                want = m_now * (1.0 - math.exp(-dv_left / ue_ms))
                use = min(want, fuel_seg)
                if use <= 1e-12:
                    seg_idx += 1
                    continue
                per_phase[j] += use
                m_after = m_now - use
                dv_left -= ue_ms * math.log(m_now / m_after)
                m_now = m_after
                if use >= fuel_seg - 1e-9:
                    if is_tank:
                        m_now -= shell_kg
                    seg_idx += 1
    return {
        "dv_ms": dv_total,
        "fuel_by_phase": per_phase,
        "shells_shed_kg": sheds * shell_kg,
        "shells_left_kg": (n - sheds) * shell_kg,
    }


def drop_tank_fuel_for_dv(
    core_kg: float,
    cargo_kg: float,
    n_tanks: int,
    shell_kg: float,
    tank_cap_kg: float,
    dv_ms: float,
    ue_ms: float,
) -> float:
    """Minimal pool that BUYS dv_ms through the drop-tank sequence (inverse).

    Prices the STANDARD flight: the craft loads exactly what the flight burns
    (pool = ticket, dry arrival), so the plan is independent of the pilot's
    current tank state -- menus stay stable and a dispatcher can demand the
    ticket with a plain `fuel_now >= ticket` check. The forward model
    (`drop_tank_walk`, burn = pool) is monotone in the pool, so the price is
    a bisection. With zero tanks this reduces EXACTLY to the textbook
    dry-tank flight `fuel_for_dv(core+cargo, dv, ue)` (verified by test).
    math.inf = unreachable even in theory with this drive.
    """
    n = max(0, int(n_tanks))
    if dv_ms <= 0.0:
        return 0.0
    if core_kg + cargo_kg <= 0.0 or ue_ms <= 0.0:
        return math.inf
    if n == 0:
        return fuel_for_dv(core_kg + cargo_kg, dv_ms, ue_ms)
    hi = max(1.0, n * tank_cap_kg)
    for _ in range(200):
        if (
            drop_tank_walk(
                core_kg, cargo_kg, n, shell_kg, tank_cap_kg, hi, ue_ms
            )["dv_ms"]
            >= dv_ms
        ):
            break
        hi *= 2.0
    else:
        return math.inf  # no finite pool reaches dv with this drive
    lo = 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if (
            drop_tank_walk(
                core_kg, cargo_kg, n, shell_kg, tank_cap_kg, mid, ue_ms
            )["dv_ms"]
            < dv_ms
        ):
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
    "ASCENT_DV_MAX_MULT",
    "ASCENT_K_BASE",
    "ASCENT_K_HOVER_SLOPE",
    "BUS_WEAR_PER_DV_KMS",
    "CHILD_FUEL_SHARE",
    "CRUISE_CAP_MS",
    "CRUISE_INTRA_MS",
    "DEFAULT_ENGINE",
    "ENGINES",
    "ENGINE_FAIL_FRACTION",
    "FUEL_CAP_KG",
    "HOLD_CAP_KG",
    "SHIP_DRY_KG",
    "UE_LOSS_MAX",
    "Engine",
    "ascent_dv_ms",
    "ascent_k_factor",
    "burn_time_s",
    "drop_tank_fuel_for_dv",
    "drop_tank_walk",
    "engine",
    "fuel_for_dv",
    "hop_duration_s",
    "hop_dv_ms",
    "staged_delta_v_kms",
    "staged_fuel_for_dv",
    "ue_degradation_factor",
]
