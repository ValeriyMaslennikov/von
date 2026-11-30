"""Astro layer tests: catalog physics, travel, ship lifecycle (ASTRO A-T01..T03)."""

import math

from vnp_sim.universe.catalog import (
    TICKS_PER_YEAR,
    Planet,
    Star,
    best_planet,
    build_universe,
    distance_ly,
    equilibrium_temp_c,
    kepler_period_years,
)
from vnp_sim.universe.sim import ROVER_ID, SimState, plan_travel


# ---------------- A-T01: real formulas ----------------
def test_kepler_third_law_earth() -> None:
    # P^2 = a^3 / M: Earth (1 AU, 1 solar mass) must give exactly 1 year.
    assert abs(kepler_period_years(1.0, 1.0) - 1.0) < 1e-12
    # Doubling the orbit radius multiplies the period by sqrt(8).
    assert abs(kepler_period_years(2.0, 1.0) - math.sqrt(8.0)) < 1e-12


def test_equilibrium_temperature_earthlike() -> None:
    # Earth's equilibrium temperature is ~255 K = -18 C (textbook value).
    t_c = equilibrium_temp_c(1.0, 1.0, albedo=0.3)
    assert abs(t_c - (-18.0)) < 2.0


def test_ten_real_stars_with_planets() -> None:
    stars, by_star = build_universe(42)
    assert len(stars) == 10
    assert stars["sol"].name == "Sol"
    assert stars["sirius"].spectral == "A"
    assert abs(stars["alpha-cen"].distance_ly - 4.37) < 0.01
    for sid, planets in by_star.items():
        assert 2 <= len(planets) <= 4
        for p in planets:
            assert p.star_id == sid
            # Kepler's law must hold for every generated planet (real physics).
            expected = math.sqrt(p.a_au**3 / stars[sid].mass_solar)
            assert abs(p.period_years - expected) < 0.01
    # Sol at the origin; nearest neighbor is Alpha Centauri.
    assert stars["sol"].position_ly == (0.0, 0.0, 0.0)
    dist = distance_ly(stars["sol"].position_ly, stars["alpha-cen"].position_ly)
    assert abs(dist - 4.37) < 0.05


def test_universe_deterministic_per_seed() -> None:
    a = build_universe(7)
    b = build_universe(7)
    c = build_universe(8)
    assert a[1] == b[1]
    assert a[1] != c[1]


def test_best_planet_is_most_temperate() -> None:
    planets = (
        Planet("x", "sol", "X a", 0.2, 0.09, 0.0, 3000, 320.0, 1.0),
        Planet("y", "sol", "X b", 1.0, 1.0, 0.0, 6000, 12.0, 1.0),
        Planet("z", "sol", "X c", 5.0, 11.2, 0.0, 5000, -150.0, 1.0),
    )
    assert best_planet(planets).id == "y"


# ---------------- A-T02: boost-cruise-boost travel ----------------
def test_travel_physics_alpha_cen() -> None:
    sol = Star("sol", "Sol", "G", 1.0, 1.0, 0.0, None, None)
    cen = Star("alpha-cen", "Alpha Centauri A", "G", 1.1, 1.52, 4.37, 220.0, -60.8)
    plan = plan_travel(sol, cen)
    # Real profile: 1 g boosts to 0.2 c, then cruise -> ~22 years to 4.37 ly.
    # (A pure 1 g brachistochrone would need v_max = 2.1c — forbidden; the
    # cruise cap keeps the model inside known physics, spec 2.2.)
    assert abs(plan.dist_ly - 4.37) < 0.05
    assert 21.0 < plan.duration_years < 23.0
    assert abs(plan.v_max_kms - 0.2 * 299_792.0) < 5.0  # cruise speed 0.2c
    assert plan.duration_ticks > 21 * TICKS_PER_YEAR // 2  # real sim minutes
    # Energy: both burns' kinetic energy at cruise speed, m*v^2.
    v = 0.2 * 299_792.458 * 1000.0
    assert abs(plan.energy_j - 5000.0 * v * v) / (5000.0 * v * v) < 0.01


# ---------------- A-T03: ship lifecycle over planets ----------------
def _sim(seed: int = 42) -> SimState:
    return SimState.create(seed)


def test_ship_starts_orbiting_sol_best_planet() -> None:
    sim = _sim()
    assert sim.ship.state == "ORBITING"
    assert sim.ship.star_id == "sol"
    assert sim.ship.planet_id.startswith("sol-p")
    planet = sim._ship_planet()
    others = sim.planets_by_star["sol"]
    assert abs(planet.temp_c - 15.0) <= abs(others[0].temp_c - 15.0)


def test_deploy_mines_recall_exports_mass() -> None:
    sim = _sim()
    assert sim.deploy()
    assert sim.mode == "surface"
    surface = sim.get_surface(sim.ship.planet_id)
    assert ROVER_ID in surface.units
    for _ in range(3000):
        sim.step()
    rover = surface.units[ROVER_ID]
    assert rover.mined_total_kg > 0
    assert abs(surface.mass_balance_error) < 1e-6

    assert sim.recall()
    assert sim.mode == "space"
    assert sim.ship.state == "ORBITING"
    assert ROVER_ID not in surface.units  # boarded
    assert sim.ship.hold_kg > 0  # rover's cargo hauled into the hold
    # Planet books stay balanced after the rover left (export ledger).
    assert abs(surface.mass_balance_error) < 1e-6


def test_travel_then_deploy_new_planet_new_surface() -> None:
    sim = _sim()
    first_planet = sim.ship.planet_id
    first_surface = sim.get_surface(first_planet)
    assert sim.travel_to("alpha-cen")
    assert sim.ship.state == "TRANSIT"
    # Warp through the flight: arrival lands us in orbit of the best planet.
    for _ in range(5000):
        sim.step(43_200)
        if sim.ship.state == "ORBITING":
            break
    assert sim.ship.state == "ORBITING"
    assert sim.ship.star_id == "alpha-cen"
    assert sim.ship.planet_id != first_planet
    # Time really passed: years advanced by the boost-cruise-boost duration.
    assert sim.tick > 21 * TICKS_PER_YEAR  # ~22 years to Alpha Centauri at 0.2c

    assert sim.deploy()
    second_surface = sim.get_surface(sim.ship.planet_id)
    assert second_surface is not first_surface
    assert second_surface.truth_fingerprint() != first_surface.truth_fingerprint()
    assert abs(second_surface.mass_balance_error) < 1e-6


def test_rover_death_is_permanent_no_rover_aboard() -> None:
    sim = _sim()
    sim.deploy()
    surface = sim.get_surface(sim.ship.planet_id)
    rover = surface.units[ROVER_ID]
    rover.energy_kwh = 0.0
    sim.step()  # starvation -> death -> wreck (I-2)
    assert not rover.alive
    assert sim.recall()  # ship lifts off, rover stays as a wreck
    assert sim.ship.rover_available is False  # nothing aboard anymore
    assert not sim.deploy()  # cannot deploy without building a new one (P3)


def test_revisit_planet_reuses_parked_rover() -> None:
    sim = _sim()
    sim.deploy()
    sim.recall()
    assert sim.deploy()  # same planet again: the parked rover is redeployed
    surface = sim.get_surface(sim.ship.planet_id)
    assert ROVER_ID in surface.units


def test_cannot_travel_while_landed() -> None:
    sim = _sim()
    sim.deploy()
    assert not sim.travel_to("tau-ceti")
    events = sim.drain_events()
    assert any(e["event"] == "TRAVEL_FAILED" for e in events)
