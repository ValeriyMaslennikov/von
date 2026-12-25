"""Rocket-mechanics travel pins: Tsiolkovsky/Meschersky (owner
directive), alpha-Cen travel physics, hop speeds by scope, the
speed profile phases, Hohmann textbook match, intra-hop windows,
interstellar timescales and honest travel refusals (split from
test_universe.py, night 20 -- one file per contour)."""

import math

import pytest

from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.catalog import (
    TICKS_PER_YEAR,
    Star,
)
from vnp_sim.universe.propulsion import (
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    ENGINES,
    SHIP_DRY_KG,
    SimState,
    fuel_for_dv,
    hohmann,
    hop_cruise_ms,
    low_orbit_speed_ms,
    plan_travel,
    speed_at,
    star_mu,
    surface_gravity_ms2,
)


# ---------------- Мещерский / Циолковский (owner directive) ----------------
def test_tsiolkovsky_numbers() -> None:
    ue = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    # Delta-v equal to the exhaust velocity doubles the mass: e^1 - 1.
    assert abs(fuel_for_dv(500.0, ue, ue) - 500.0 * (math.e - 1)) < 1e-6
    # Interstellar hop budget: dv = 2*30 km/s, ue = 40 km/s.
    fuel = fuel_for_dv(SHIP_DRY_KG, 2.0 * 30_000.0, ue)
    assert 410_000.0 < fuel < 425_000.0  # ~418 t: within the 450 t tank
    # Intra-system hop: dv = 2*8 km/s.
    fuel_intra = fuel_for_dv(SHIP_DRY_KG, 2.0 * 8_000.0, ue)
    assert 55_000.0 < fuel_intra < 62_000.0  # ~59.6 t


def test_mass_flow_meschersky() -> None:
    # mdot = F/ue (Мещерский): 3 MN / 40 km/s = 75 kg/s.
    engine = ENGINES["nuclear-pulse"]
    assert abs(engine.thrust_n / engine.exhaust_velocity_ms - 75.0) < 1e-9


def test_travel_physics_alpha_cen_realistic() -> None:
    sol = Star("sol", "Sol", "G", 1.0, 1.0, 0.0, None, None)
    cen = Star("alpha-cen", "Alpha Centauri A", "G", 1.1, 1.52, 4.37, 220.0, -60.8)
    # REALISM (owner 2026-12-12): the DEFAULT probe is nuclear-thermal (the
    # top EXISTING family). 4.37 ly at its derived 8 km/s cap: ~163,800 years
    # -- the honest existing-tech timescale (interstellar expansion is an
    # EARNED capability, not a game mechanic).
    plan = plan_travel(sol, cen)
    assert abs(plan.dist_ly - 4.37) < 0.05
    assert 155_000.0 < plan.duration_years < 175_000.0
    assert abs(plan.v_max_kms - 8.0) < 0.1
    # The pulse STUDY family (earned tier) still plans its 30 km/s cruise:
    plan_p = plan_travel(sol, cen, "nuclear-pulse")
    assert 40_000.0 < plan_p.duration_years < 48_000.0
    assert abs(plan_p.v_max_kms - 30.0) < 0.1
    assert 410_000.0 < plan_p.fuel_kg < 425_000.0


def test_hop_speed_by_scope() -> None:
    """Cruise caps are DERIVED (docs/PROPULSION_REALISM.md §2), per family."""
    assert hop_cruise_ms("sol", "sol") == 8_000.0
    # default family = nuclear-thermal (existing tech): 8 km/s
    assert hop_cruise_ms("sol", "alpha-cen") == 8_000.0
    # every family's honest cap, explicit:
    assert hop_cruise_ms("sol", "alpha-cen", "chemical") == 3_500.0
    assert hop_cruise_ms("sol", "alpha-cen", "electric-ion") == 40_000.0
    assert hop_cruise_ms("sol", "alpha-cen", "nuclear-thermal") == 8_000.0
    assert hop_cruise_ms("sol", "alpha-cen", "nuclear-pulse") == 30_000.0
    assert hop_cruise_ms("sol", "alpha-cen", "fusion") == 110_000.0


def test_speed_profile_phases() -> None:
    v, a = 30_000.0, 30.0
    total = 1.0e12
    assert speed_at(0.0, total, v, a) == 0.0
    assert speed_at(v / a / 2.0, total, v, a) == v / 2.0  # boost: v = a*t
    assert speed_at(v / a * 10.0, total, v, a) == v  # cruise
    assert speed_at(total, total, v, a) == 0.0  # arrived: braking ended at rest


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim


def test_hohmann_matches_textbook_earth_mars() -> None:
    mu = star_mu(Star("sol", "Sol", "G", 1.0, 1.0, 0.0, None, None))
    dv_ms, t_s = hohmann(1.0, 1.524, mu)
    # Textbook values: dv ~ 5.6 km/s, transfer ~ 259 days (0.7087 y).
    assert 5.4 < dv_ms / 1000.0 < 5.8
    assert 255 < t_s / 86400.0 < 262


def test_intra_hop_is_hohmann_with_window() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    # REALISM: Sol's only intra hop (0.199 <-> 1.258 AU) costs ~33.6 km/s
    # Hohmann dv -- beyond the honest NTP staged budget (~20 km/s). The
    # WINDOW MECHANICS under test are family-agnostic, so this test flies
    # the earned pulse study drive explicitly; the honest NTP refusal for
    # the same hop is pinned in test_ntp_cannot_afford_the_dearest_sol_hop.
    ship.engine_name = "nuclear-pulse"
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    t_ign = ship.fuel_kg  # the REAL tank at ignition (N51/V-19)
    assert sim.travel_to_planet(ship.id, others[0].id)
    dep = sim.planet(ship.depart_planet_id)
    tgt = sim.planet(others[0].id)
    dv_ms, t_h_s = hohmann(dep.a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    # N51 (V-19, canon 23.1 -- dated re-pin): the hop charge is the IGNITION
    # form -- the virtual-staged burn from the REAL ignition stack m0 =
    # dry + hold + tank (the whole tank rides; the legacy staged inverse
    # from dry+hold under-counted it). The HONEST landing reserve at the
    # target (PHYS stage 10) stays the load-form threshold CHECK (the
    # minimal self-consistent corner), not an extra spend.
    # the ONE-BOOK pin (N51/V-19): the debit is exactly the kernel's own
    # ignition booking for this stack and dv (theta = 1.0 -- the pulse
    # family is not electric), never a second derivation of the rocket
    # equation.
    expected_fuel = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + t_ign, dv_ms, 1.0
    )[1]
    landing_reserve = surface_burn_ticket(
        ship.dry_kg, low_orbit_speed_ms(tgt), ship.thrust_n,
        surface_gravity_ms2(tgt), ship.ue_ms,
        ship.stages, phase="landing",
    )
    assert t_ign >= expected_fuel + landing_reserve[1]
    assert ship.fuel_kg == pytest.approx(t_ign - expected_fuel, rel=1e-6)
    # Duration = window wait + transfer time (exact closed form).
    assert ship.wait_ticks >= 0
    span_s = (ship.arrival_tick - ship.depart_tick) * 60.0
    assert span_s >= t_h_s
    assert span_s < t_h_s + 2.0 * (2 * math.pi) / abs(
        math.sqrt(star_mu(sim.stars["sol"]) / (dep.a_au * 1.495978707e11) ** 3)
        - math.sqrt(star_mu(sim.stars["sol"]) / (tgt.a_au * 1.495978707e11) ** 3)
    )  # wait < one synodic period


def test_interstellar_hop_takes_tens_of_thousands_of_years() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    # PHYS stage 10: the seed is a 160 t dry machine, so a 1-stage NTP stack
    # honestly CANNOT buy the 16 km/s interstellar ticket (staged capacity
    # ~11.7 km/s) — the refusal arm pins that. The viable 3-stage seed flies
    # from the full tank.
    ship.stages = 1
    ship.set_tanks(ship.fuel_cap_kg)
    assert not sim.travel_to(ship.id, "alpha-cen")
    ship.stages = 3  # the seed design again
    ship.set_tanks(ship.fuel_cap_kg)  # white-box: a fully tanked probe
    assert sim.travel_to(ship.id, "alpha-cen")
    span_years = (ship.arrival_tick - ship.depart_tick) / TICKS_PER_YEAR
    # REALISM: the honest NTP cap (8 km/s, DERIVED) puts a 4.37 ly hop at
    # ~163,800 years -- the existing-tech timescale.
    assert 155_000.0 < span_years < 175_000.0
    assert ship.fuel_kg < ship.fuel_cap_kg - 300_000.0  # the big burn happened


def test_ntp_cannot_afford_the_dearest_sol_hop() -> None:
    """REALISM (owner 2026-12-12): the honest consequence of existing tech.

    Sol's only intra-system hop (0.199 <-> 1.258 AU) costs ~33.6 km/s of
    Hohmann dv; the NTP seed's staged budget is ~20 km/s. The refusal is
    not a bug -- it is the physics that makes the Orion-class study drive
    an EARNED capability (tier 3) instead of a birthright.
    """
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    ship.set_tanks(ship.fuel_cap_kg)  # a fully tanked honest probe
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    assert not sim.travel_to_planet(ship.id, others[0].id)
    assert ship.last_result == "not_enough_fuel"
    assert ship.state == "ORBITING"


def test_travel_rejected_without_fuel() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    ship.set_tanks(5.0)  # not enough for any burn
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    assert not sim.travel_to_planet(ship.id, others[0].id)
    assert ship.state == "ORBITING"  # refusal: still parked
    assert ship.last_result == "not_enough_fuel"  # feedback (spec 9.2)
    events = sim.drain_events()
    assert any(e["event"] == "ACTION_FAILED" and e["reason"] == "not_enough_fuel" for e in events)


def test_staged_budget_of_the_reference_stack() -> None:
    """PROPULSION_REALISM §2: the staged ln-budgets the cruise-cap table
    derives from (night 23, audit N23-9: the doc's "2.06 for 5 stages"
    was the TWO-stage budget; the caps are derived from the 2-stage budget
    and stay conservative vs the honest 5-stage stack). Pinned so the
    "derived, not assigned" derivation stays reproducible."""
    from vnp_sim.universe.propulsion import staged_delta_v_kms

    # the reference stack: dry 120 t, fuel 450 t, ue = 1 km/s (the budget
    # factor -- multiply by the family's ue for real dv).
    assert staged_delta_v_kms(120_000.0, 450_000.0, 1, 1.0) == pytest.approx(
        1.5581, abs=2e-4
    )
    assert staged_delta_v_kms(120_000.0, 450_000.0, 2, 1.0) == pytest.approx(
        2.0602, abs=2e-4
    )
    assert staged_delta_v_kms(120_000.0, 450_000.0, 5, 1.0) == pytest.approx(
        2.7573, abs=2e-4
    )
