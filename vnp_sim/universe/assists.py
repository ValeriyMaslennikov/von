"""PHASE 4 completion: gravity-assist route planning (owner-gated flag).

instructions.md §26 PHASE 4 item «гравитационные манёвры». The patched-conic
LIBRARY (flyby_turn_angle_rad / gravity_pump_dv_ms, night 2) only answered
geometry questions; this module LINKS the conics into an honest interplanetary
route and replaces the direct Hohmann ticket's departure burn with a cheaper
one onto an intermediate ellipse whose energy shortfall the flyby supplies at
a close pass of a heavy body on the way.

The class-B model (every number below is a closed-form two-body formula; the
assumptions are listed and bounded):

1. OUTBOUND only (a_dep < a_assist < a_tgt): the classic energy pump needs
   the probe SLOWER than the assist body (v_inf < v_body, head-on overtaking
   geometry). Inbound braking assists are a separate model, not shipped.
2. The ship departs onto an intermediate ellipse E0 (perihelion = the
   departure orbit, aphelion A0 < a_tgt chosen by the planner). E0 crosses
   the assist orbit OFF-apsis, so the crossing speed is NOT the circular
   speed and v_inf = |v_ship - v_body| is strictly positive -- the zero-v_inf
   trap of a Hohmann leg that ends exactly at the assist's orbit is avoided
   by construction.
3. At the crossing the flyby rotates v_inf by up to the maximum turn the
   patched-conic bend allows at an honest periapsis (rp = 1.05 body radius,
   a plausible close pass), and the pump gain is gravity_pump_dv_ms -- the
   exact patched-conic speed change for that turn.
4. CLASS-B TARGETING ASSUMPTION (the model's biggest simplification,
   stated plainly): asymptote targeting aligns the post-pump velocity with
   the DIRECT transfer ellipse's local velocity at the same radius, and the
   departure window equals the direct Hohmann window. Real mission design
   pays for this alignment with launch-date flexibility and years of phasing
   -- calendar cost, not fuel cost. The FUEL ledger here is the honest
   physics content; the calendar cost is approximated.
5. Energy bookkeeping: post-pump the ship must carry exactly the DIRECT
   ellipse's specific mechanical energy (it then rides the direct ellipse's
   remaining arc to the target, so the capture burn is the direct ticket's
   dv2, unchanged). The planner bisects A0 until the pump's energy supply
   v_ell * pump_dv equals the shortfall mu/2*(1/a0 - 1/a_t). No solution, or
   a solution without a positive saving, means NO route (honest refusal).
6. Time of flight is priced per arc (exact Kepler TOFs): E0 from the
   departure orbit to the crossing + the direct ellipse from the crossing to
   the target apsis. The pump is assumed to happen exactly at the crossing
   radius (an impulsive patched-conic burn of zero duration).

Determinism: the planner is a pure function of orbital geometry -- no draws,
no wall clock (I-3/I-5). The gate lives in navigation.py next to
NAV_UNCERTAINTY (``VON_GRAV_ASSISTS=1`` enables it per run without touching
the shipped defaults, so the golden slice stays bit-identical).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vnp_sim.universe.orbits import (
    AU_M,
    flyby_turn_angle_rad,
    gravity_pump_dv_ms,
    hohmann_burns,
)

# Honest close pass: 5% above the surface (a real flyby can fly lower, but
# the planner refuses to assume courage beyond the catalog's radius data).
RP_SURFACE_MARGIN = 1.05

# Bisection depth for the aphelion A0: the energy gap is continuous and
# monotone near the root; 80 halvings are far below float noise.
BISECT_ITERATIONS = 80

# Minimum honest benefit of an assisted route (1 m/s). A class-B route pays
# real operational overhead for its targeting assumption (phasing, asymptote
# steering); a "saving" below this threshold cannot pay for itself and the
# planner refuses it -- the direct ticket stays. This also rejects the
# degenerate solutions the bisection can find at A0 ~= a_tgt for bodies too
# light to bend anything (pump gain ~ 1e-6 m/s).
MIN_SAVING_MS = 1.0


@dataclass(frozen=True)
class FlybyRoute:
    """A planned dep -> assist-flyby -> target route (all SI)."""

    assist_id: str
    a0_au: float  # aphelion of the intermediate ellipse E0
    dv_departure_ms: float  # burn onto E0 (replaces the direct dv1)
    dv_capture_ms: float  # the direct ticket's dv2, unchanged by the assist
    dv_total_ms: float  # dv_departure + dv_capture (what the ship is charged)
    dv_direct_ms: float  # the direct Hohmann ticket for comparison
    saving_ms: float  # dv_direct - dv_total (the flyby's honest credit)
    v_inf_ms: float  # hyperbolic excess at the assist crossing
    turn_rad: float  # the bend the flyby applies (<= max turn at rp)
    pump_dv_ms: float  # heliocentric speed gain from the pump geometry
    rp_m: float  # planned periapsis above the assist body
    t_leg1_s: float  # E0: departure orbit -> crossing radius
    t_leg2_s: float  # direct ellipse: crossing radius -> target apsis
    crossing_au: float  # where the flyby happens (= the assist orbit)


def _ellipse_state_at_r(
    r_peri_m: float, r_apo_m: float, mu: float, r_m: float
) -> tuple[float, float]:
    """Velocity components (radial, tangential) on an outbound ellipse at r.

    Real conic mechanics: r = p/(1 + e*cos(nu)), v_r = sqrt(mu/p)*e*sin(nu),
    v_t = sqrt(mu/p)*(1 + e*cos(nu)); outbound leg has sin(nu) > 0.
    """
    a_m = 0.5 * (r_peri_m + r_apo_m)
    e = (r_apo_m - r_peri_m) / (r_apo_m + r_peri_m)
    p = a_m * (1.0 - e * e)
    cos_nu = max(-1.0, min(1.0, (p / r_m - 1.0) / e))
    sin_nu = math.sqrt(max(0.0, 1.0 - cos_nu * cos_nu))  # outbound branch
    s = math.sqrt(mu / p)
    return s * e * sin_nu, s * (1.0 + e * cos_nu)


def _tof_perihelion_to_r(
    r_peri_m: float, r_apo_m: float, mu: float, r_m: float
) -> float:
    """Exact Kepler TOF from the perihelion to radius r (outbound leg)."""
    a_m = 0.5 * (r_peri_m + r_apo_m)
    e = (r_apo_m - r_peri_m) / (r_apo_m + r_peri_m)
    cos_e = max(-1.0, min(1.0, (1.0 - r_m / a_m) / e))
    ecc_anom = math.acos(cos_e)
    mean_anom = ecc_anom - e * math.sin(ecc_anom)
    return math.sqrt(a_m**3 / mu) * mean_anom


def _tof_r_to_aphelion(
    r_peri_m: float, r_apo_m: float, mu: float, r_m: float
) -> float:
    """Exact Kepler TOF from radius r (outbound) to the aphelion."""
    a_m = 0.5 * (r_peri_m + r_apo_m)
    e = (r_apo_m - r_peri_m) / (r_apo_m + r_peri_m)
    cos_e = max(-1.0, min(1.0, (1.0 - r_m / a_m) / e))
    ecc_anom = math.acos(cos_e)
    mean_anom = ecc_anom - e * math.sin(ecc_anom)
    # At the aphelion E = pi: M = pi (the e*sin(pi) term is zero).
    return math.sqrt(a_m**3 / mu) * (math.pi - mean_anom)


def _pump_energy_supply_ms2(
    a_dep_au: float, a0_au: float, r_assist_m: float, mu: float,
    mu_assist: float, rp_m: float,
) -> tuple[float, float, float, float] | None:
    """Energy the flyby supplies if E0 has aphelion ``a0_au``.

    Returns (v_ell * pump_dv, v_inf, turn, pump_dv) -- the specific-energy
    supply rate for the scalar class-B bookkeeping (assumption 4) -- or None
    when the pump geometry does not exist at this A0 (v_inf >= v_body: the
    head-on overtaking frame is gone, e.g. a near-tangential crossing).
    """
    r0_m = a0_au * AU_M
    v_r, v_t = _ellipse_state_at_r(a_dep_au * AU_M, r0_m, mu, r_assist_m)
    v_ell = math.hypot(v_r, v_t)
    v_body = math.sqrt(mu / r_assist_m)
    # Relative velocity at the crossing: the body moves purely tangentially
    # (circular coplanar model), the ship arrives with (v_r, v_t - v_body).
    v_inf = math.hypot(v_r, v_t - v_body)
    if v_inf <= 0.0 or v_inf >= v_body:
        return None
    turn = flyby_turn_angle_rad(v_inf, rp_m, mu_assist)
    pump = gravity_pump_dv_ms(v_inf, v_body, turn)
    return v_ell * pump, v_inf, turn, pump


def plan_flyby_route(
    dep_a_au: float,
    tgt_a_au: float,
    assist_a_au: float,
    assist_id: str,
    assist_radius_m: float,
    mu: float,
    mu_assist: float,
) -> FlybyRoute | None:
    """Plan dep -> assist flyby -> target, or refuse honestly (None).

    All bodies on circular coplanar orbits (the same class-B frame every
    ticket in the fleet already flies). The planner bisects the intermediate
    aphelion A0 until the flyby's energy supply exactly covers the gap
    between E0 and the direct transfer ellipse; feasibility requires
    dep < assist < target and a positive dv saving.
    """
    if not (dep_a_au < assist_a_au < tgt_a_au):
        return None
    rp_m = assist_radius_m * RP_SURFACE_MARGIN
    r_assist_m = assist_a_au * AU_M
    dv1_dir, dv2_dir, _t_dir = hohmann_burns(dep_a_au, tgt_a_au, mu)
    # Energy the pump must add: eps_direct - eps0 = mu/2*(1/a0 - 1/a_t).
    a_t_m = 0.5 * (dep_a_au + tgt_a_au) * AU_M

    def gap(A0: float) -> float:
        a0_m = 0.5 * (dep_a_au + A0) * AU_M
        needed = mu / 2.0 * (1.0 / a0_m - 1.0 / a_t_m)
        supply = _pump_energy_supply_ms2(
            dep_a_au, A0, r_assist_m, mu, mu_assist, rp_m
        )
        if supply is None:
            return float("nan")
        return supply[0] - needed

    lo, hi = assist_a_au, tgt_a_au
    g_lo = gap(lo)
    g_hi = gap(hi)
    if math.isnan(g_hi) or g_hi <= 0.0:
        # At A0 = a_tgt the needed gap is ZERO and supply is positive unless
        # the pump geometry fails there -- either way no useful route below.
        return None
    if math.isnan(g_lo):
        # The pump geometry dies at the lower bound; no route.
        return None
    if g_lo >= 0.0:
        # Supply already covers the gap at the minimal aphelion: ride E0 all
        # the way down to A0 = a_assist (the smallest cheap ellipse).
        a0 = lo
    else:
        a0 = None
        low, high = lo, hi
        for _ in range(BISECT_ITERATIONS):
            mid = 0.5 * (low + high)
            g_mid = gap(mid)
            if math.isnan(g_mid):
                # Geometry hole inside the bracket: shrink from the left.
                low = mid
                continue
            if g_mid < 0.0:
                low = mid
            else:
                high = mid
                a0 = mid
        if a0 is None:
            return None
    supply = _pump_energy_supply_ms2(dep_a_au, a0, r_assist_m, mu, mu_assist, rp_m)
    if supply is None:
        return None
    _supply_dv, v_inf, turn, pump = supply
    dv1_e0, _dv2_e0, _t_e0 = hohmann_burns(dep_a_au, a0, mu)
    dv_total = dv1_e0 + dv2_dir
    if (dv1_dir + dv2_dir) - dv_total < MIN_SAVING_MS:
        return None  # the assist buys (almost) nothing: no route
    t_leg1 = _tof_perihelion_to_r(dep_a_au * AU_M, a0 * AU_M, mu, r_assist_m)
    t_leg2 = _tof_r_to_aphelion(
        dep_a_au * AU_M, tgt_a_au * AU_M, mu, r_assist_m
    )
    return FlybyRoute(
        assist_id=assist_id,
        a0_au=a0,
        dv_departure_ms=dv1_e0,
        dv_capture_ms=dv2_dir,
        dv_total_ms=dv_total,
        dv_direct_ms=dv1_dir + dv2_dir,
        saving_ms=(dv1_dir + dv2_dir) - dv_total,
        v_inf_ms=v_inf,
        turn_rad=turn,
        pump_dv_ms=pump,
        rp_m=rp_m,
        t_leg1_s=t_leg1,
        t_leg2_s=t_leg2,
        crossing_au=assist_a_au,
    )
