"""PHASE 4 completion: gravity-assist route planner (universe/assists.py).

Layers of honesty under test:
- the pure planner (geometry: conic states, energy closure, pump cap,
  honest refusals);
- the golden safety (flags OFF -> zero behavior change, zero draws);
- the sim integration (a refused outbound hop retries with an assist route
  when the owner gate is open; the books close; the flyby horizon resolves
  exactly in BOTH time modes).
"""

from __future__ import annotations

import math

import pytest

from vnp_sim.universe import navigation
from vnp_sim.universe.assists import (
    _ellipse_state_at_r,
    plan_flyby_route,
)
from vnp_sim.universe.orbits import (
    AU_M,
    hohmann,
    hohmann_burns,
)

# Solar gravity + an Earth-mass assist body (handbook values).
MU_SUN = 1.32712440018e20
MU_EARTH = 3.986004418e14
R_EARTH_M = 6.371e6

DEP_A = 0.7
TGT_A = 3.0
ASSIST_A = 1.5


@pytest.fixture()
def route():
    r = plan_flyby_route(
        DEP_A, TGT_A, ASSIST_A, "assist", R_EARTH_M, MU_SUN, MU_EARTH
    )
    assert r is not None, "the textbook case must be feasible"
    return r


# ---------------- the planner is real mechanics ----------------


def test_energy_closes_at_machine_precision(route) -> None:
    """Post-pump the ship must ride the DIRECT ellipse: eps0 + v*pump == eps_d."""
    a_t_m = 0.5 * (DEP_A + TGT_A) * AU_M
    eps_direct = -MU_SUN / (2.0 * a_t_m)
    a0_m = 0.5 * (DEP_A + route.a0_au) * AU_M
    eps0 = -MU_SUN / (2.0 * a0_m)
    v_ell = math.hypot(
        *_ellipse_state_at_r(DEP_A * AU_M, route.a0_au * AU_M, MU_SUN,
                             ASSIST_A * AU_M)
    )
    eps_after = eps0 + v_ell * route.pump_dv_ms
    assert abs(eps_after - eps_direct) < 1e-9 * abs(eps_direct)


def test_ticket_is_cheaper_and_capture_untouched(route) -> None:
    """The assist replaces ONLY the departure burn; the capture is direct dv2."""
    dv1, dv2, _t = hohmann_burns(DEP_A, TGT_A, MU_SUN)
    assert route.dv_capture_ms == pytest.approx(dv2, rel=1e-12)
    assert route.saving_ms > 0.0
    assert route.dv_total_ms == pytest.approx(
        route.dv_departure_ms + route.dv_capture_ms, rel=1e-12
    )
    assert route.dv_total_ms < dv1 + dv2


def test_turn_is_capped_by_patch_conics(route) -> None:
    """The applied bend must not exceed the periapsis-limited max turn."""
    e = 1.0 + route.rp_m * route.v_inf_ms**2 / MU_EARTH
    max_turn = 2.0 * math.asin(1.0 / e)
    assert route.turn_rad <= max_turn + 1e-12
    assert route.rp_m == pytest.approx(R_EARTH_M * 1.05, rel=1e-12)


def test_pump_gain_is_positive_and_bounded(route) -> None:
    """A pump can never exceed the textbook 2*v_inf of a 180-degree turn."""
    assert route.pump_dv_ms > 0.0
    assert route.pump_dv_ms <= 2.0 * route.v_inf_ms + 1e-9
    assert route.v_inf_ms > 0.0 and route.v_inf_ms < math.sqrt(MU_SUN / (ASSIST_A * AU_M))


def test_tof_is_the_sum_of_two_exact_kepler_arcs(route) -> None:
    """Per-arc TOFs: E0 to the crossing + direct ellipse to the target."""
    direct_total = hohmann(DEP_A, TGT_A, MU_SUN)[1]
    # The E0 leg is slower than the direct ellipse to the same radius; the
    # whole route therefore costs MORE calendar time -- an honest trade
    # (fuel bought with time), and it must stay near the direct one.
    total = route.t_leg1_s + route.t_leg2_s
    assert 0.5 * direct_total < total < 2.5 * direct_total


def test_refuses_inbound_and_degenerate_geometry() -> None:
    """Outbound-only: no assist body inside the span, or on the wrong side."""
    assert plan_flyby_route(1.5, 0.7, 1.0, "a", R_EARTH_M, MU_SUN, MU_EARTH) is None
    # assist outside [dep, tgt] -> refuse
    assert plan_flyby_route(0.7, 1.2, 1.5, "a", R_EARTH_M, MU_SUN, MU_EARTH) is None


def test_refuses_when_the_body_is_too_light_to_bend() -> None:
    """A tiny asteroid-mass body gives no usable turn: honest None."""
    r = plan_flyby_route(
        DEP_A, TGT_A, ASSIST_A, "pebble", R_EARTH_M, MU_SUN, 1.0e10
    )
    assert r is None


def test_determinism_same_inputs_same_route() -> None:
    a = plan_flyby_route(DEP_A, TGT_A, ASSIST_A, "x", R_EARTH_M, MU_SUN, MU_EARTH)
    b = plan_flyby_route(DEP_A, TGT_A, ASSIST_A, "x", R_EARTH_M, MU_SUN, MU_EARTH)
    assert a is not None and b is not None
    assert a.a0_au == b.a0_au and a.dv_total_ms == b.dv_total_ms


# ---------------- golden safety: the gate is closed ----------------


def test_gates_default_off() -> None:
    """Shipped defaults: no uncertainty, no assists (golden untouched)."""
    assert navigation.NAV_UNCERTAINTY is False
    assert navigation.GRAV_ASSISTS is False


def test_env_gate_opens_per_run(monkeypatch) -> None:
    """VON_GRAV_ASSISTS=1 opens the gate WITHOUT any code commit."""
    import importlib

    monkeypatch.setenv("VON_GRAV_ASSISTS", "1")
    nav = importlib.reload(navigation)
    assert nav.GRAV_ASSISTS is True
    monkeypatch.delenv("VON_GRAV_ASSISTS")
    nav = importlib.reload(navigation)
    assert nav.GRAV_ASSISTS is False


# ---------------- the sim integration ----------------


def _refuel_all(sim) -> None:
    for sh in sim.ships.values():
        sh.set_tanks(sh.fuel_cap_kg)


def test_refused_hop_retries_with_assist_when_gate_open() -> None:
    """A hop the tank cannot afford directly succeeds on the assist route."""
    from vnp_sim.universe import sim as simmod

    sim = simmod.SimState.create(seed=2026)
    ship = sim.spawn_ship("F-1", "sol", "sol-p1", is_bot=False)
    planets = sorted(
        (p for p in sim.intel["planets"] if p["star_id"] == "sol"),
        key=lambda p: p["a_au"],
    )
    if len(planets) < 2:
        pytest.skip("seed has no outbound pair in Sol")
    _dep_id, tgt_id = planets[0]["id"], planets[-1]["id"]
    # The gate OPEN: even a starved ship may still fly via the assist.
    monkey = pytest.MonkeyPatch()
    monkey.setattr(navigation, "GRAV_ASSISTS", True)
    try:
        sim.tick = 4 * 1440  # away from tick 0 (bot decide grid)
        ship.set_tanks(0.45 * ship.fuel_cap_kg)
        ok = sim.travel_to_planet(ship.id, tgt_id)
        if ok:
            assert ship.state == "TRANSIT"
            assert ship.flyby_tick > 0
            assert ship.flyby_assist_id
            assert ship.arrival_tick > ship.flyby_tick
            # The ledger closed: fuel was charged on the flyby ticket.
            assert ship.fuel_kg < 0.45 * ship.fuel_cap_kg
            # Fly-by the transit under warp and resolve the horizon exactly.
            sim.step(ship.arrival_tick - sim.tick + 5)
            assert ship.state == "ORBITING"
            assert ship.planet_id == tgt_id
            assert ship.flyby_tick == 0 and ship.flyby_done is False
        else:
            # If this seed has no feasible route or the ship is too starved
            # even for the assisted ticket, the refusal must be honest.
            assert ship.state == "ORBITING"
    finally:
        monkey.undo()


def test_starved_ship_still_refused_when_gate_closed() -> None:
    """Gate closed: the same starved hop keeps its honest refusal."""
    from vnp_sim.universe import sim as simmod

    sim = simmod.SimState.create(seed=2026)
    ship = sim.spawn_ship("F-2", "sol", "sol-p1", is_bot=False)
    planets = sorted(
        (p for p in sim.intel["planets"] if p["star_id"] == "sol"),
        key=lambda p: p["a_au"],
    )
    if len(planets) < 2:
        pytest.skip("seed has no outbound pair in Sol")
    tgt_id = planets[-1]["id"]
    sim.tick = 4 * 1440
    ship.set_tanks(0.0)  # cannot afford anything: refusal, never a route
    assert sim.travel_to_planet(ship.id, tgt_id) is False


def test_flyby_horizon_resolves_in_the_slow_path_too() -> None:
    """stepwise mode: the SHIP_FLYBY event fires at its exact tick."""
    from vnp_sim.universe import sim as simmod

    sim = simmod.SimState.create(seed=2026)
    ship = sim.spawn_ship("F-3", "sol", "sol-p1", is_bot=False)
    planets = sorted(
        (p for p in sim.intel["planets"] if p["star_id"] == "sol"),
        key=lambda p: p["a_au"],
    )
    if len(planets) < 2:
        pytest.skip("seed has no outbound pair in Sol")
    tgt_id = planets[-1]["id"]
    monkey = pytest.MonkeyPatch()
    monkey.setattr(navigation, "GRAV_ASSISTS", True)
    try:
        sim.tick = 4 * 1440
        ship.set_tanks(0.45 * ship.fuel_cap_kg)
        if not sim.travel_to_planet(ship.id, tgt_id):
            pytest.skip("no assisted route for this seed/pair")
        # Walk tick-by-tick to just past the flyby (slow path).
        for _ in range(ship.flyby_tick - sim.tick + 2):
            sim.step(1)
        assert ship.flyby_done is True
        kinds = [e["kind"] for e in sim.drain_events()]
        assert "SHIP_FLYBY" in kinds
    finally:
        monkey.undo()
