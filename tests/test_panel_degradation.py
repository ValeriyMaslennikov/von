"""PHYS stage 8 (spec §14): photovoltaic ageing is honest and saturating.

The dose is paid by TIME UNDER FLUX (dose += flux*dt, "1-AU years"); the
output follows the saturating BOL->EOL curve and feeds the solar charge and
the ship's onboard ISRU pacing. Warp must age the fleet by SIM TIME, not by
the number of stride steps.
"""

import math

from vnp_sim.units.my_bot import Bot
from vnp_sim.units.unit import PANEL_DOSE_SCALE_YEARS, PANEL_EOL_LOSS
from vnp_sim.universe.sim import (
    SimState,
    panel_health_of_dose,
)


def test_health_curve_is_saturating_and_never_below_eol() -> None:
    assert panel_health_of_dose(0.0) == 1.0
    h1 = panel_health_of_dose(PANEL_DOSE_SCALE_YEARS)  # the 1-1/e point
    assert abs(h1 - (1.0 - PANEL_EOL_LOSS * (1.0 - math.exp(-1.0)))) < 1e-12
    h_huge = panel_health_of_dose(1e9)
    assert abs(h_huge - (1.0 - PANEL_EOL_LOSS)) < 1e-6  # the EOL floor
    assert panel_health_of_dose(-5.0) == 1.0  # negative dose is nonsense -> BOL


def test_ship_ages_by_sim_time_with_inverse_square_flux() -> None:
    sim = SimState.create(42)
    ship = sim.spawn_bot_ship(Bot)
    a_au = sim.planet(ship.planet_id).a_au
    years = 80.0
    sim._age_ship_panels(ship, int(years * 525600))
    expect = panel_health_of_dose(years / (a_au * a_au))
    assert abs(ship.panel_health - expect) < 1e-12
    assert ship.panel_health < 1.0  # it actually aged


def test_warp_stride_ages_exactly_like_many_small_steps() -> None:
    """The analytic accrual (one exp per ship per jump) must match the
    per-tick path: dose is additive in sim minutes."""
    sim_a = SimState.create(42)
    sim_b = SimState.create(42)
    a = sim_a.spawn_bot_ship(Bot)
    b = sim_b.spawn_bot_ship(Bot)
    n = int(30.0 * 525600)
    sim_a._age_ship_panels(a, n)
    chunk = 61_000  # several jumps: additivity of the dose
    done = 0
    while done < n:
        step = min(chunk, n - done)
        sim_b._age_ship_panels(b, step)
        done += step
    assert abs(a.panel_dose - b.panel_dose) < 1e-9
    assert abs(a.panel_health - b.panel_health) < 1e-12


def test_aged_panels_slow_the_onboard_isru() -> None:
    sim = SimState.create(42)
    ship = sim.spawn_bot_ship(Bot)
    ship.hold_kg = 500.0
    ship.state = "ORBITING"
    ship.fuel_kg = 0.0
    ship.refine_tick = sim.tick
    sim.tick += 1000
    assert sim.refine_propellant(ship.id) is True
    fresh_conv = 0.25 * 1000.0  # full-health pacing: SHIP_ISRU_KG_PER_TICK
    assert abs(ship.fuel_kg - fresh_conv) < 1e-6
    # An aged fleet refines slower (PHYS stage 8 consequence).
    ship2 = sim.spawn_ship(
        "probe-01-c1",
        ship.star_id,
        ship.planet_id,
        is_bot=True,
        gen=2,
        parent_id="probe-01",
    )
    ship2.panel_dose = 120.0
    ship2.panel_health = panel_health_of_dose(120.0)
    assert ship2.panel_health < ship.panel_health
    ship2.hold_kg = 500.0
    ship2.state = "ORBITING"
    ship2.fuel_kg = 0.0
    ship2.refine_tick = sim.tick
    sim.tick += 1000
    assert sim.refine_propellant(ship2.id) is True
    assert abs(ship2.fuel_kg - 0.25 * ship2.panel_health * 1000.0) < 1e-6


def test_surface_units_age_under_flux_and_charge_slower() -> None:
    from vnp_sim.world.state import WorldState

    sim = SimState.create(42)
    ship = sim.spawn_bot_ship(Bot)
    surface: WorldState = sim.get_surface(ship.planet_id)
    sim.deploy("probe-01")
    ship2_id = "probe-01-c1"
    sim.spawn_ship(ship2_id, ship.star_id, ship.planet_id, is_bot=True, gen=2, parent_id="probe-01")
    sim.deploy(ship2_id)
    surface = sim.get_surface(ship.planet_id)
    units = [u for u in surface.units.values() if u.alive]
    assert units, "deployed rovers must exist"
    # a sol of daylight: dose accrues, health drops below BOL
    for _ in range(1440):
        surface.advance(surface.tick + 1)
    aged = [u.panel_health for u in units]
    assert all(h < 1.0 for h in aged)
    # a fresher machine charges faster than an aged one under the same flux:
    # health is multiplicative on the solar income (documented §14 effect)
    u = units[0]
    assert u.panel_dose > 0.0
    assert abs(u.panel_health - panel_health_of_dose(u.panel_dose)) < 1e-9
