"""Numerical verification of the analytic transfers (PHASE 4 night slice).

Spec §2.2 proposes two transfer modes: the fast approximate model for route
selection, and precise numerically integrated dynamics for chosen
trajectories. The sim flies class-B analytic Hohmann transfers
(``universe/orbits.py``); this module is the PRECISE side of that contract: a
fixed-step RK4 integration of the planar two-body initial value problem along
the committed transfer ellipse, reporting how far the integrated state misses
the arrival apsis at the analytic time of flight.

Pure observer: deterministic functions of (mu, radii) only -- no SimState, no
RNG (I-3: deterministic by construction), no wall clock (I-5), no mutation.
The sim may call it after a launch to REPORT residuals without changing any
physics number: every ticket, arrival tick and digest stays bit-identical.
Owner-gated consumers of these residuals (navigation uncertainty, correction
burns) are a separate agreement.
"""

from __future__ import annotations

import math


def _accel(mu: float, x: float, y: float) -> tuple[float, float]:
    """Planar two-body gravitational acceleration (mu = GM)."""
    r = math.hypot(x, y)
    a = -mu / (r * r * r)
    return a * x, a * y


def _rk4_step(
    mu: float, x: float, y: float, vx: float, vy: float, dt: float
) -> tuple[float, float, float, float]:
    """One classical RK4 step of the planar two-body IVP."""
    ax1, ay1 = _accel(mu, x, y)
    ax2, ay2 = _accel(mu, x + 0.5 * dt * vx, y + 0.5 * dt * vy)
    ax3, ay3 = _accel(
        mu,
        x + 0.5 * dt * (vx + 0.5 * dt * ax1),
        y + 0.5 * dt * (vy + 0.5 * dt * ay1),
    )
    ax4, ay4 = _accel(
        mu, x + dt * (vx + 0.5 * dt * ax2), y + dt * (vy + 0.5 * dt * ay2)
    )
    nx = x + dt * (vx + dt / 6.0 * (ax1 + ax2 + ax3))
    ny = y + dt * (vy + dt / 6.0 * (ay1 + ay2 + ay3))
    nvx = vx + dt / 6.0 * (ax1 + 2.0 * ax2 + 2.0 * ax3 + ax4)
    nvy = vy + dt / 6.0 * (ay1 + 2.0 * ay2 + 2.0 * ay3 + ay4)
    return nx, ny, nvx, nvy


def verify_hohmann(
    mu_m3s2: float, r1_m: float, r2_m: float, n_steps: int = 4000
) -> dict:
    """Integrate the committed Hohmann transfer and report apsis residuals.

    Initial state: the departure point at distance r1 on the transfer ellipse
    (a_t = (r1+r2)/2), moving tangentially at the vis-viva speed for r1 -- the
    departure apsis both for outward (perihelion at r1) and inward
    (aphelion at r1) transfers. Integrated with RK4 for the analytic coast
    time t_h = pi*sqrt(a_t^3/mu) (orbits.hohmann). The step is KEPLER-SCALED
    (dt_i = base_dt * (r/a_t)^1.5): a fixed dt cannot resolve a 0.05 -> 3.9 AU
    ellipse (e = 0.975, ~190 km/s at perihelion -- one fixed step would fly a
    quarter of the perihelion radius), and the integrator would then lie about
    the ticket. Kepler scaling keeps the perihelion resolved with a bounded
    step count; the final partial step is shortened to land exactly on t_h.

    Residuals (all SHOULD be ~0 up to integrator step error; a large value
    means the analytic ticket is lying):

    - ``radial_miss_km`` / ``radial_miss_frac``: the integrated apsis radius
      (radial velocity = 0, linear interpolation over the rdot sign change)
      minus r2 -- how far the coast misses the arrival apsis;
    - ``apsis_angle_err_deg``: true anomaly at the analytic t_h - 180 deg --
      the half-revolution coast must end on the opposite apsis;
    - ``energy_drift_frac``: specific energy vs the analytic ellipse energy
      -mu/(2*a_t) -- RK4 step error indicator;
    - ``tof_err_s``: analytic t_h vs the integrated time of reaching the
      apsis (rdot = 0).
    """
    if r1_m <= 0.0 or r2_m <= 0.0 or mu_m3s2 <= 0.0 or n_steps < 8:
        raise ValueError("verify_hohmann: positive mu/radii and n_steps>=8 required")
    a_t = 0.5 * (r1_m + r2_m)
    v_dep = math.sqrt(mu_m3s2 * (2.0 / r1_m - 1.0 / a_t))
    t_h = math.pi * math.sqrt(a_t**3 / mu_m3s2)
    base_dt = t_h / n_steps
    x, y, vx, vy = r1_m, 0.0, 0.0, v_dep
    energy0 = 0.5 * (vx * vx + vy * vy) - mu_m3s2 / math.hypot(x, y)
    t_apsis = float("nan")
    r_apsis = float("nan")
    theta_at_t_h = 0.0
    energy1 = energy0
    prev = (math.hypot(x, y), x * vx + y * vy)  # (radius, radial velocity)
    # The analytic ticket puts the arrival apsis EXACTLY at t_h; integrate a
    # small tail beyond it so the rdot sign change gets bracketed, while the
    # angle/energy snapshots stay pinned to t_h itself.
    tail = t_h * 0.02
    t = 0.0
    while t < t_h + tail:
        rad = math.hypot(x, y)
        dt_i = base_dt * (rad / a_t) ** 1.5
        dt_i = min(dt_i, t_h - t) if t < t_h else min(dt_i, t_h + tail - t)
        dt_i = max(dt_i, 1e-9)
        x, y, vx, vy = _rk4_step(mu_m3s2, x, y, vx, vy, dt_i)
        t += dt_i
        rad = math.hypot(x, y)
        rdot = x * vx + y * vy
        if t >= t_h and theta_at_t_h == 0.0:
            # First integrated state at or beyond the analytic ticket time.
            # RK4 with a shortened final step lands ON t_h exactly, so this
            # snapshot IS the t_h state (not a state past it).
            theta_at_t_h = math.atan2(y, x)
            energy1 = 0.5 * (vx * vx + vy * vy) - mu_m3s2 / rad
        if math.isnan(t_apsis) and prev[1] * rdot < 0.0:
            # Strict radial-velocity sign change (the START apsis has
            # rdot == 0 exactly and must not be detected as "arrival").
            # Linear interpolation of the rdot(t) zero inside this step.
            frac = 0.0 if rdot == prev[1] else prev[1] / (prev[1] - rdot)
            t_apsis = t - dt_i + frac * dt_i
            r_apsis = prev[0] + frac * (rad - prev[0])
        prev = (rad, rdot)
    theta = theta_at_t_h
    angle_err = (theta - math.pi + math.pi) % (2.0 * math.pi) - math.pi
    if math.isnan(t_apsis):
        # Degenerate ticket (r1 == r2: a circular orbit has rdot == 0
        # everywhere, no sign change to bracket). The honest residual is
        # then the radius drift itself; there is no apsis time to price.
        radial_miss = math.hypot(x, y) - r2_m
        tof_err: float | None = None
    else:
        radial_miss = r_apsis - r2_m
        tof_err = round(t_apsis - t_h, 6)
    return {
        "radial_miss_km": round(radial_miss / 1000.0, 6),
        "radial_miss_frac": round(radial_miss / r2_m, 12),
        "apsis_angle_err_deg": round(math.degrees(angle_err), 9),
        "energy_drift_frac": round(
            (energy1 - energy0) / abs(energy0), 15
        ),
        "tof_err_s": tof_err,
    }
