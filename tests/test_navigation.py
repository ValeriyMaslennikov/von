"""PHASE 4 slice: navigational uncertainty (class-B, owner-gated).

Golden safety: with NAV_UNCERTAINTY=False (the shipped default) every draw
returns 0.0, no events fire, and travel fuel matches the baseline exactly.
The owner-gated paths are tested with the flag patched ON (late-bound
module attribute, the same seam pattern as _sim.MAX_SHIPS).
"""

from __future__ import annotations

import pytest

from vnp_sim.universe import navigation
from vnp_sim.universe.propulsion import staged_fuel_for_dv

# ---------------------------------------------------------------- flag OFF --

def test_flag_off_draws_zero() -> None:
    """Shipped default: no draws, zero error, golden slice untouched."""
    assert navigation.NAV_UNCERTAINTY is False
    assert navigation.draw_burn_error(42, "probe-01", 1) == 0.0
    assert navigation.draw_burn_error(42, "probe-02", 7) == 0.0


def test_flag_off_no_correction_events() -> None:
    """A full hop with the gate closed: no nav fields, no correction."""
    sim = _make_sim()
    ship = next(iter(sim.ships.values()))
    # MECHANICS under test: the nav-correction machinery is family-agnostic;
    # Sol's honest 33.6 km/s hop needs the earned pulse study drive.
    ship.engine_name = "nuclear-pulse"
    sim.tick = 1
    tgt = _other_planet(sim, ship)
    ok = sim.travel_to_planet(ship.id, tgt)
    assert ok, ship.last_result
    assert ship.nav_eps == 0.0 and ship.nav_dv_ms == 0.0
    events = [e for e in sim.drain_events()
              if e.get("event") in ("SHIP_CORRECTION_BURN", "NAV_CORRECTION_DEFICIT")]
    assert events == []


# ------------------------------------------------------------- unit pieces --

def test_draw_is_deterministic_and_bounded(nav_on) -> None:
    a1 = navigation.draw_burn_error(42, "probe-01", 1)
    a2 = navigation.draw_burn_error(42, "probe-01", 1)
    assert a1 == a2  # same episode seed + ship + burn -> same draw (I-3)
    b = navigation.draw_burn_error(42, "probe-01", 2)
    assert b != a1  # the next burn draws the next stream value
    c = navigation.draw_burn_error(42, "probe-02", 1)
    assert c != a1  # per-ship streams
    for v in (a1, b, c):
        assert abs(v) <= navigation.NAV_EPS_CLAMP * navigation.NAV_BURN_SIGMA
        assert v != 0.0  # an actual draw happened under the open gate


def test_correction_dv_is_linearized() -> None:
    assert navigation.correction_dv_ms(0.0, 0.3) == 0.0
    assert navigation.correction_dv_ms(5000.0, 0.002) == pytest.approx(10.0)
    assert navigation.correction_dv_ms(5000.0, -0.002) == pytest.approx(10.0)


def test_correction_fuel_matches_staged_pricing() -> None:
    mass, ue, stages = 200_000.0, 8000.0, 2
    assert navigation.correction_fuel_kg(mass, 0.0, ue, stages) == 0.0
    want = staged_fuel_for_dv(mass, 10.0, ue, stages)
    assert navigation.correction_fuel_kg(mass, 10.0, ue, stages) == pytest.approx(want)
    # monotone in the residual dv
    f1 = navigation.correction_fuel_kg(mass, 5.0, ue, stages)
    f2 = navigation.correction_fuel_kg(mass, 50.0, ue, stages)
    assert 0.0 < f1 < f2


# ------------------------------------------------------- gate-on integration --

@pytest.fixture()
def nav_on(monkeypatch):
    monkeypatch.setattr(navigation, "NAV_UNCERTAINTY", True)
    yield


def _make_sim():
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(42)
    planet = str(sim._intel["planets"][0]["id"])
    sim.spawn_ship("nav-probe", "sol", planet, is_bot=False)
    return sim


def _other_planet(sim, ship):
    star = sim.planet(ship.planet_id).star_id
    planets = [pl for pl in sim.planets_by_star[star] if pl.id != ship.planet_id]
    assert planets, "no sibling planet in the anchored star"
    return planets[0].id


def _event_kinds(sim):
    kinds = []
    bus = getattr(sim, "bus", None)
    if bus is not None:
        kinds = [getattr(e, "kind", "") for e in getattr(bus, "history", [])]
    return kinds


def test_gate_on_correction_burn_is_paid_and_deterministic(nav_on) -> None:
    """With the gate open a hop draws an error and pays the correction."""
    sim1, sim2 = _make_sim(), _make_sim()
    s1, s2 = sim1.ships["nav-probe"], sim2.ships["nav-probe"]
    # family-agnostic mechanics: the earned pulse drive flies the Sol hop
    s1.engine_name = s2.engine_name = "nuclear-pulse"
    tgt1, tgt2 = _other_planet(sim1, s1), _other_planet(sim2, s2)
    sim1.tick = sim2.tick = 1
    assert sim1.travel_to_planet(s1.id, tgt1)
    assert sim2.travel_to_planet(s2.id, tgt2)
    # the draw happened and is replayable
    assert s1.nav_eps != 0.0 and s2.nav_eps == s1.nav_eps
    assert s2.nav_dv_ms == s1.nav_dv_ms
    pre_eps, pre_dv = s1.nav_eps, s1.nav_dv_ms
    # same seed -> the whole arrival ledger replays identically
    sim1._arrive(s1)
    sim2._arrive(s2)
    assert s1.fuel_kg == pytest.approx(s2.fuel_kg)
    assert s1.nav_eps == 0.0 and s1.nav_dv_ms == 0.0  # fields reset at arrival
    evs = [e for e in sim1.drain_events() if e.get("event") == "SHIP_CORRECTION_BURN"]
    assert len(evs) == 1
    assert evs[0]["fuel_kg"] > 0.0
    # the event payload is rounded (6 / 4 decimals) -- compare accordingly
    assert evs[0]["eps"] == pytest.approx(round(pre_eps, 6))
    assert evs[0]["residual_dv_kms"] == pytest.approx(
        round(navigation.correction_dv_ms(pre_dv, pre_eps) / 1000.0, 4)
    )


def test_gate_on_deficit_branch(nav_on) -> None:
    """A tank that cannot cover the correction: the deficit stays honest."""
    sim = _make_sim()
    ship = sim.ships["nav-probe"]
    ship.set_tanks(0.0)  # dry tank: the correction is unpayable
    ship.nav_eps = 0.002
    ship.nav_dv_ms = 5000.0
    sim._nav_correction_burn(ship)
    assert ship.fuel_kg == 0.0  # nothing was charged
    assert ship.nav_eps == 0.0 and ship.nav_dv_ms == 0.0  # one attempt, reset


def test_gate_on_correction_scales_with_eps(nav_on) -> None:
    """Double the mis-execution -> the correction burn costs more."""
    sim = _make_sim()
    ship = sim.ships["nav-probe"]
    ship.nav_dv_ms = 5000.0
    ship.nav_eps = 0.001
    f0 = ship.fuel_kg
    sim._nav_correction_burn(ship)
    small = f0 - ship.fuel_kg
    ship.set_tanks(f0)
    ship.nav_eps = 0.002
    ship.nav_dv_ms = 5000.0  # the first correction reset the dv field too
    sim._nav_correction_burn(ship)
    big = f0 - ship.fuel_kg
    assert 0.0 < small < big
