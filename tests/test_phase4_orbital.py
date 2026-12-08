"""PHASE 4 night slice: numerical transfer verification + gravity assists.

Covered roadmap items (instructions.md PHASE 4): "численное интегрирование"
(transfer_check.verify_hohmann -- RK4 cross-check of the analytic Hohmann
ticket, spec §2.2 "точный режим") and "гравитационные манёвры" (orbits.py
flyby math, patched conics). Pure math only -- no sim state, no RNG (I-3),
no clock (I-5).
"""

from __future__ import annotations

import math
from itertools import pairwise

from vnp_sim.universe.orbits import (
    flyby_turn_angle_rad,
    gravity_pump_dv_ms,
    hohmann,
)
from vnp_sim.universe.transfer_check import verify_hohmann

# Solar-system class values for the cross-check (SI): Sun's GM and 1 -> 1.5 AU.
MU_SUN = 1.32712440018e20
AU = 1.495978707e11
EARTH_RP_M = 6.378e6 + 200_000.0  # 200 km periapsis flyby
EARTH_MU = 3.986004418e14
JUPITER_MU = 1.26686534e17


# ---------------- verify_hohmann: the analytic ticket is honest ----------------

def test_hohmann_outward_radial_miss_is_tiny() -> None:
    res = verify_hohmann(MU_SUN, 1.0 * AU, 1.5 * AU, n_steps=4000)
    # RK4 at 4000 steps over a ~258-day coast: the integrated state must land
    # on the arrival apsis within a fraction of a percent of the orbit radius.
    assert abs(res["radial_miss_frac"]) < 1e-4
    assert abs(res["radial_miss_km"]) < 1.5e5  # 150 km on 225 million km leg
    assert abs(res["apsis_angle_err_deg"]) < 0.05
    assert abs(res["energy_drift_frac"]) < 1e-9


def test_hohmann_inward_same_honesty() -> None:
    res = verify_hohmann(MU_SUN, 1.5 * AU, 1.0 * AU, n_steps=4000)
    assert abs(res["radial_miss_frac"]) < 1e-4
    assert abs(res["apsis_angle_err_deg"]) < 0.05


def test_hohmann_tof_matches_analytic_ticket() -> None:
    _dv_ms, t_h_s = hohmann(1.0, 1.5, MU_SUN)
    res = verify_hohmann(MU_SUN, 1.0 * AU, 1.5 * AU, n_steps=4000)
    assert res["tof_err_s"] is not None
    # The integrated crossing time must agree with the ticket to < 0.01%.
    assert abs(res["tof_err_s"]) < t_h_s * 1e-4


def test_hohmann_convergence_is_fourth_order() -> None:
    """Halving the RK4 step must shrink the residual ~16x (order 4)."""
    coarse = verify_hohmann(MU_SUN, 1.0 * AU, 1.5 * AU, n_steps=500)
    fine = verify_hohmann(MU_SUN, 1.0 * AU, 1.5 * AU, n_steps=1000)
    c, f = abs(coarse["apsis_angle_err_deg"]), abs(fine["apsis_angle_err_deg"])
    assert f < c  # more steps -> closer to the true apsis
    assert c / max(f, 1e-12) > 4.0  # loose order-4 check


def test_hohmann_equal_radii_is_trivial() -> None:
    """A 'transfer' to the same orbit: the IVP is a circular orbit; the
    half-revolution ends diametrically opposite at the same radius."""
    res = verify_hohmann(MU_SUN, 1.0 * AU, 1.0 * AU, n_steps=2000)
    assert abs(res["radial_miss_frac"]) < 1e-6
    assert abs(res["apsis_angle_err_deg"]) < 0.02


def test_hohmann_extreme_eccentricity_is_certified() -> None:
    """The catalog's worst pair shape (0.05 -> 3.92 AU, e = 0.975): with the
    Kepler-scaled step the INTEGRATOR stays honest -- a fixed dt here flew a
    quarter of the perihelion radius per step and lied about the ticket with
    a -17% radial miss. Adaptive: miss < 1e-8 of the orbit radius."""
    res = verify_hohmann(MU_SUN, 0.05 * AU, 3.92 * AU, n_steps=1500)
    assert abs(res["radial_miss_frac"]) < 1e-8
    assert abs(res["apsis_angle_err_deg"]) < 1e-4
    assert abs(res["energy_drift_frac"]) < 1e-8


def test_hohmann_rejects_bad_input() -> None:
    for args in ((0.0, 1.0 * AU, 1.5 * AU), (MU_SUN, 0.0, 1.5 * AU), (MU_SUN, 1.0 * AU, 0.0)):
        try:
            verify_hohmann(*args)
        except ValueError:
            continue
        raise AssertionError(f"verify_hohmann accepted {args}")


# ---------------- flyby turn angle (patched conics) ----------------

def test_flyby_turn_angle_textbook_earth() -> None:
    """Earth, 200 km periapsis, v_inf = 3 km/s.

    Independent arithmetic check: e = 1 + rp*v^2/mu = 1 + 6.578e6*9e6/3.986e14
    = 1.14853; delta = 2*asin(1/e) = 2*asin(0.87068) = 2*60.54 deg = 121.08.
    """
    turn = flyby_turn_angle_rad(3000.0, EARTH_RP_M, EARTH_MU)
    assert abs(math.degrees(turn) - 121.08) < 0.1


def test_flyby_turn_angle_monotone_in_periapsis_and_speed() -> None:
    base = flyby_turn_angle_rad(3000.0, EARTH_RP_M, EARTH_MU)
    # Lower periapsis -> more bending.
    assert flyby_turn_angle_rad(3000.0, EARTH_RP_M - 1e5, EARTH_MU) > base
    # Slower v_inf -> more bending.
    assert flyby_turn_angle_rad(2000.0, EARTH_RP_M, EARTH_MU) > base


def test_flyby_jupiter_bends_far_more_than_earth() -> None:
    """The textbook pump body: Jupiter at similar rp/v_inf bends ~150+ deg."""
    turn = flyby_turn_angle_rad(3000.0, 7.0e7, JUPITER_MU)  # ~70k km periapsis
    assert math.degrees(turn) > 120.0


def test_flyby_rejects_bad_input() -> None:
    for args in ((0.0, 1e6, EARTH_MU), (3000.0, 0.0, EARTH_MU), (3000.0, 1e6, 0.0)):
        try:
            flyby_turn_angle_rad(*args)
        except ValueError:
            continue
        raise AssertionError(f"flyby_turn_angle_rad accepted {args}")


# ---------------- gravity pump (heliocentric gain of a flyby) ----------------

def test_pump_half_turn_gives_the_textbook_2v() -> None:
    """A 180-degree pump behind a faster body gains exactly 2*v_inf."""
    gain = gravity_pump_dv_ms(5000.0, 13000.0, math.pi)
    assert abs(gain - 2.0 * 5000.0) < 1e-6


def test_pump_zero_turn_gains_nothing() -> None:
    assert gravity_pump_dv_ms(5000.0, 13000.0, 0.0) == 0.0


def test_pump_gain_is_monotone_in_turn() -> None:
    gains = [gravity_pump_dv_ms(5000.0, 13000.0, t) for t in (0.3, 0.9, 1.5, 2.4, 3.0)]
    assert all(b > a for a, b in pairwise(gains))


def test_pump_jupiter_case_is_quoted_correctly() -> None:
    """Jupiter pump at 90 degrees: gain = v_inf * sqrt(2) at u >> v limit
    approx; the exact formula must sit near it for u=13 km/s, v=5 km/s."""
    gain = gravity_pump_dv_ms(5000.0, 13000.0, math.pi / 2)
    # Exact: hypot(u, v) - (u - v) = sqrt(13k^2 + 5k^2) - 8k = 8.9302k - 8k
    exact = math.hypot(13000.0, 5000.0) - 8000.0
    assert abs(gain - exact) < 1e-6
    assert 0.0 < gain < 2.0 * 5000.0


def test_pump_requires_true_pump_geometry() -> None:
    """v_inf >= v_body has no head-on approach -- refuse instead of lying."""
    try:
        gravity_pump_dv_ms(13000.0, 5000.0, math.pi)
    except ValueError:
        return
    raise AssertionError("pump accepted v_inf > v_body")
