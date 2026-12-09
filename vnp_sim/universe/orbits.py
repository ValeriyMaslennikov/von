"""Celestial mechanics of the VON universe: ephemerides, transfer windows,
the two-body ticket math (P3-T1).

Move-don't-rewrite extraction from ``universe/sim.py`` (phase_plan_1_3.md
P3-T1): every function body below is the HISTORICAL body, moved verbatim --
bit-identical behavior is the acceptance gate (golden slices / double runs).
``universe/sim.py`` re-imports these names, so every historical import site
(``from vnp_sim.universe.sim import hohmann``) keeps working unchanged.

Domain: pure functions of celestial data only -- no SimState, no fleet, no
RNG (I-3: deterministic by construction), no wall clock (I-5). The window
solver is closed-form and O(1) (no scanning), documented on the function.

Dependencies point inward only: core.si (the SI time registry, P1-T1) and
universe.catalog (the celestial bodies). Nothing imports back into this
module's callers, so the layer gate stays trivially green.
"""

from __future__ import annotations

import math

from vnp_sim.core.si import TICK_SECONDS, TICKS_PER_YEAR
from vnp_sim.universe.catalog import AU_PER_LY, Planet, Star

# --- Physical constants (SI) --- moved verbatim from sim.py (P3-T1)
G_MS2 = 6.674e-11
SOLAR_MASS_KG = 1.989e30
AU_M = 1.495978707e11
ORBIT_ALT_M = 500_000.0  # low parking orbit altitude for deploy/recall burns


def star_mu(star: Star) -> float:
    """Gravitational parameter of a star (SI, m^3/s^2)."""
    return G_MS2 * star.mass_solar * SOLAR_MASS_KG


def planet_mass_kg(planet: Planet) -> float:
    """Rocky-body mass from radius x the planet's own density (class-B)."""
    r_m = planet.radius_km * 1000.0
    return (4.0 / 3.0) * math.pi * r_m**3 * planet.density_kg_m3


def low_orbit_speed_ms(planet: Planet) -> float:
    """Circular speed of the ship's parking orbit around the planet."""
    r_m = planet.radius_km * 1000.0 + ORBIT_ALT_M
    return math.sqrt(G_MS2 * planet_mass_kg(planet) / r_m)


def surface_gravity_ms2(planet: Planet) -> float:
    """Surface gravity of the planet (PHYS stage 9: the ascent's gravity tax)."""
    r_m = planet.radius_km * 1000.0
    return G_MS2 * planet_mass_kg(planet) / (r_m * r_m)


def hohmann_burns(a1_au: float, a2_au: float, mu: float) -> tuple[float, float, float]:
    """Split Hohmann ticket: (departure_dv_ms, capture_dv_ms, time_s).

    Same real mechanics as :func:`hohmann` -- the split exists because the
    gravity-assist planner (universe/assists.py) replaces only the DEPARTURE
    burn with a cheaper one onto an intermediate ellipse; the capture burn at
    the target is untouched by the assist, so it must be priced separately.
    """
    r1 = a1_au * AU_M
    r2 = a2_au * AU_M
    v1 = math.sqrt(mu / r1)
    v2 = math.sqrt(mu / r2)
    dv1 = v1 * abs(1.0 - math.sqrt(2.0 * r2 / (r1 + r2)))
    dv2 = v2 * abs(1.0 - math.sqrt(2.0 * r1 / (r1 + r2)))
    t_s = math.pi * math.sqrt(((r1 + r2) / 2.0) ** 3 / mu)
    return dv1, dv2, t_s


def hohmann(a1_au: float, a2_au: float, mu: float) -> tuple[float, float]:
    """Classic Hohmann transfer between circular orbits (real mechanics).

    Returns (total_dv_ms, transfer_time_s). dv = departure burn + capture burn;
    time = half the period of the transfer ellipse.
    """
    dv1, dv2, t_s = hohmann_burns(a1_au, a2_au, mu)
    return dv1 + dv2, t_s


def mean_motion_rad_s(a_au: float, mu: float) -> float:
    """Keplerian angular rate of a circular orbit (rad/s)."""
    return math.sqrt(mu / (a_au * AU_M) ** 3)


# ---------------- ephemerides (deterministic, pure functions) ----------------
def planet_angle(planet: Planet, tick: int) -> float:
    """Keplerian phase of a planet's circular orbit at global ``tick``."""
    return planet.phase0_rad + 2.0 * math.pi * (
        tick / (planet.period_years * TICKS_PER_YEAR)
    )


def planet_pos_au(
    star: Star, planet: Planet, tick: int
) -> tuple[float, float, float]:
    """Position in galactic AU coordinates (orbital plane = XY)."""
    sx, sy, sz = (c * AU_PER_LY for c in star.position_ly)
    ang = planet_angle(planet, tick)
    return (sx + planet.a_au * math.cos(ang), sy + planet.a_au * math.sin(ang), sz)


def window_wait_ticks(
    star: Star, dep: Planet, tgt: Planet, tick: int
) -> int | None:
    """Ticks until the Hohmann departure window opens (closed form).

    The transfer burns at the departure planet's position and arrives
    diametrically opposite (theta_dep + pi) after t_h; the target must sit
    there at arrival, which fixes the required lead angle
        lead_req = pi - n_tgt * t_h   (mod 2*pi).
    The lead evolves at rate n_tgt - n_dep, so the wait is the first time
    the current lead hits lead_req. Deterministic, O(1), no scanning.
    Returns None when the orbits are near-degenerate (no window).
    """
    mu = star_mu(star)
    _dv_ms, t_h_s = hohmann(dep.a_au, tgt.a_au, mu)
    n_dep = mean_motion_rad_s(dep.a_au, mu)
    n_tgt = mean_motion_rad_s(tgt.a_au, mu)
    omega = n_tgt - n_dep
    if abs(omega) < 1e-14:
        return None
    lead_req = (math.pi - n_tgt * t_h_s) % (2.0 * math.pi)
    lead_now = (planet_angle(tgt, tick) - planet_angle(dep, tick)) % (
        2.0 * math.pi
    )
    if omega > 0.0:
        t_wait_s = ((lead_req - lead_now) % (2.0 * math.pi)) / omega
    else:
        t_wait_s = ((lead_now - lead_req) % (2.0 * math.pi)) / (-omega)
    return max(0, int(t_wait_s / TICK_SECONDS))


# ---------------- gravity assists (PHASE 4: patched-conic flyby math) ----
# Pure-function library for the PHASE 4 roadmap item "гравитационные
# манёвры". Not wired into route planning yet: the integration commit is a
# separate owner-gated agreement (the library only answers geometry, it does
# not spend fuel or change any ticket). All inputs SI (m, m/s, m^3/s^2).

def flyby_turn_angle_rad(v_inf_ms: float, periapsis_m: float, mu_m3s2: float) -> float:
    """Max turn angle a flyby can bend the incoming v_inf (patched conics).

    delta = 2*asin(1/e) with e = 1 + rp*v_inf^2/mu. A tighter periapsis or a
    slower v_inf bends more; periapsis below the body surface is the caller's
    error (no clamp here -- the body's radius is its own honest constraint).
    """
    if v_inf_ms <= 0.0 or periapsis_m <= 0.0 or mu_m3s2 <= 0.0:
        raise ValueError("flyby_turn_angle_rad: positive v_inf/rp/mu required")
    e = 1.0 + periapsis_m * v_inf_ms * v_inf_ms / mu_m3s2
    return 2.0 * math.asin(1.0 / e)


def gravity_pump_dv_ms(v_inf_ms: float, v_body_ms: float, turn_rad: float) -> float:
    """Heliocentric speed gain of a flyby turning v_inf by ``turn_rad``.

    Pump geometry: the probe's heliocentric speed is LOWER than the body's
    (v_inf < v_body), the body overtakes it, and in the body frame the probe
    approaches head-on with v_inf anti-parallel to the body's motion. The
    flyby rotates the asymptote by ``turn_rad`` without changing its
    magnitude (body frame), so the heliocentric speeds are
    |u - v| before and sqrt((u - v*cos(turn))^2 + (v*sin(turn))^2) after.
    Signed: positive = the probe gained heliocentric speed (the classic
    2*v_inf maximum at a 180-degree turn). Pump geometry only: the incoming
    v_inf must be smaller than the body's heliocentric speed (v_inf_ms <
    v_body_ms), otherwise the head-on approach does not exist -- raise.
    """
    if v_inf_ms < 0.0 or v_body_ms < 0.0:
        raise ValueError("gravity_pump_dv_ms: non-negative speeds required")
    if v_inf_ms >= v_body_ms:
        raise ValueError("gravity_pump_dv_ms: pump geometry needs v_inf < v_body")
    u, v = v_body_ms, v_inf_ms
    out = math.hypot(u - v * math.cos(turn_rad), v * math.sin(turn_rad))
    return out - (u - v)


# ---------------- the rocket equation / boost-cruise-brake profile ----------------
def fuel_for_dv(final_mass_kg: float, dv_ms: float, ue_ms: float) -> float:
    """Tsiolkovsky inverse: propellant to add Δv to a given final mass.

    m0/m1 = e^(dv/ue)  =>  fuel = m1*(e^(dv/ue) - 1).  The final mass is the
    ship dry mass + cargo (what remains when the tanks are empty).
    """
    return final_mass_kg * (math.expm1(dv_ms / ue_ms))


def hop_duration_s(dist_m: float, v_ms: float, accel_ms2: float) -> float:
    """Boost-cruise-brake calendar time (exact for the 3-phase profile)."""
    d_boost = v_ms * v_ms / (2.0 * accel_ms2)
    if dist_m <= 2.0 * d_boost:
        # No cruise segment: symmetric brachistochrone at constant thrust.
        return 2.0 * math.sqrt(dist_m / accel_ms2)
    return 2.0 * (v_ms / accel_ms2) + (dist_m - 2.0 * d_boost) / v_ms


def speed_at(t_since_dep_s: float, total_s: float, v_ms: float, a_ms2: float) -> float:
    """Physical speed during the hop profile (for reporting)."""
    t_boost = v_ms / a_ms2
    if t_since_dep_s <= t_boost:
        return a_ms2 * t_since_dep_s
    if t_since_dep_s >= total_s - t_boost:
        return max(0.0, v_ms - a_ms2 * (t_since_dep_s - (total_s - t_boost)))
    return v_ms
