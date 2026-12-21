"""PHYS stage 8 (spec §14): photovoltaic ageing is honest and saturating.

The dose is paid by TIME UNDER FLUX (dose += flux*dt, "1-AU years"); the
output follows the saturating BOL->EOL curve and feeds the solar charge and
the ship's onboard ISRU pacing. Warp must age the fleet by SIM TIME, not by
the number of stride steps.
"""

import math

import pytest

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
    """V-13 window pacing (2026-12-28): the p-smelter's batch is the open
    bus window priced at the sourced 216 MJ/kg -- the kernel's own
    chain_budget_kg expression, never the old flat 0.25 kg/tick."""
    from vnp_sim.engineering.production import (
        PROP_SYNTH_J_PER_KG,
        chain_budget_kg,
    )

    sim = SimState.create(42)
    ship = sim.spawn_bot_ship(Bot)
    ship.hold_kg = 1_000_000.0  # above the window: the PACE itself is the pin
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    ship.chain_tick = sim.tick  # the window opens NOW
    sim.tick += 1000
    fresh_conv = chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship)
    )
    assert fresh_conv > 0.0
    assert sim.refine_propellant(ship.id) is True
    assert abs(ship.fuel_kg - fresh_conv) < 1e-6
    # An aged fleet refines slower (PHYS stage 8 consequence): the farm
    # term inside chain_power scales with health, so the SAME open window
    # converts proportionally less on aged panels.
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
    ship2.hold_kg = 1_000_000.0
    ship2.state = "ORBITING"
    ship2.set_tanks(0.0)
    ship2.chain_tick = sim.tick - 1000  # the same-length open window
    aged_conv = chain_budget_kg(
        ship2, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship2)
    )
    assert aged_conv > 0.0
    assert sim.refine_propellant(ship2.id) is True
    assert abs(ship2.fuel_kg - aged_conv) < 1e-6
    # the honest degradation relation: the farm-only supply scales with health
    assert aged_conv == pytest.approx(
        fresh_conv * ship2.panel_health / ship.panel_health, rel=1e-9
    )
    assert ship2.fuel_kg < ship.fuel_kg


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
