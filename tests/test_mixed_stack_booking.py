"""CORE-1 variant A "booked-set" (TZ-SIM-DEEPENING §16, TZ-CORE-1 §3):
the mixed multi-stage stack's burn booking becomes a SET.

The removed class-C (V-2, TZ-PHYSICS-FIDELITY §6): theta = clamp(supply /
demand) was computed over the WHOLE burn's electric demand, but scaled only
the BOOKED family's thrust -- a power-starved ion stage booked full rated
thrust next to a full-throttle chemical stage, and the hop ticket drew the
propellant at ONE family's ue while TWO families burned. The sign of the
error depended on the stack composition (an uncontrolled bias -- the worst
kind for a research simulator).

The variant-A model, pinned here:
- the burn set S(stage): None = every attached stage (uniform craft: the
  legacy cluster), j = the ticket's stage;
- the per-set demand: surface tickets read the BUS stage's own demand (the
  landing fires the bus engines only -- the Q1 semantics; a power-starved
  ion cruise stage does not gate a chemical landing);
- the proportional theta: every electric stage of the set gets the SAME
  fraction of its rated power (theta_j = theta), non-electric families
  never scale;
- the booked thrust F_eff = sum(F_j * theta_j) -- the honest set sum;
- the flow mixture ue_eff = F_eff / sum(F_j*theta_j/ue_j) -- the
  thrust-weighted harmonic mean over the ACTUAL flows; the hop ticket and
  the menu price by the mixture (an all-electric set is theta-invariant;
  a sail stage's zero flow lifts the mixture above the pure-chem ue);
- the hours bank the REAL whole-set duration t = dv*m0/F_eff into every
  alive module (they fire together one real time); the reactor banks the
  same seconds exactly once (the 3-R one-bookkeeping rule);
- the theta=0 refusal branch is kept (the owner's revert point).

Bit-identity anchors: uniform stacks resolve to the legacy cluster numbers
on every method (the demand is index-independent; x*1.0 is IEEE-exact) --
the witness `d8e097c9...` stays byte-identical.
"""

from __future__ import annotations

import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.engineering.production import chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.orbits import hohmann, star_mu
from vnp_sim.universe.propulsion import (
    staged_fuel_for_dv,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import SimState, low_orbit_speed_ms, surface_gravity_ms2

SEED = 20261212

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _ion_genome(
    stages: int = 1, bus: str | None = None, reactor_blocks: int = 0
) -> Genome:
    kwargs = dict(
        engine_name="electric-ion",
        stages=stages,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )
    if bus is not None:
        kwargs["stage_engines"] = ("electric-ion", bus)
        kwargs["stage_fuel_frac"] = (0.5, 0.5)
    return Genome(**kwargs)


def _ion_ship(
    sim: SimState, ship_id: str, star: str, planet: str, bus: str | None = None
):
    sim.spawn_ship(
        ship_id, star, planet, is_bot=False, genome=_ion_genome(2 if bus else 1, bus)
    )
    ship = sim.ships[ship_id]
    ship.fuel_kg = ship.fuel_cap_kg
    return ship


# --- the burn set ---------------------------------------------------------------


def test_uniform_stack_burn_set_is_the_legacy_cluster():
    sim = _sim()
    ship = _ion_ship(sim, "U-1", "sol", "sol-p1")
    assert ship.stage_families == ()
    assert ship.burn_set_stages(None) == ()
    assert ship.burn_set_stages(0) == ()


def test_designed_stack_burn_set_follows_attachment():
    sim = _sim()
    ship = _ion_ship(sim, "M-1", "sol", "sol-p1", bus="chemical")
    assert ship.stage_families == ("electric-ion", "chemical")
    assert ship.burn_set_stages(None) == (0, 1)
    assert ship.burn_set_stages(0) == (0,)
    assert ship.burn_set_stages(1) == (1,)
    # the whole-cluster set always follows the ATTACHED count (the Э4 shed
    # path rebuilds stage_families in lockstep -- jettison drops the bottom
    # stage and the tuple shrinks with it)
    assert ship.burn_set_stages(None) == tuple(range(ship.attached_stages))


# --- uniform bit-identity (the witness anchor) -----------------------------------


def test_uniform_stacks_resolve_to_the_legacy_cluster_booking():
    sim = _sim()
    ship = _ion_ship(sim, "U-2", "sol", "sol-p1")
    # the demand is index-independent on a uniform craft
    assert ship.electric_burn_demand_w(None) == ship.electric_burn_demand_w(
        ship.bus_stage_index
    )
    demand = ship.electric_burn_demand_w(None)
    assert demand > 0.0
    half = demand / 2.0
    # F_eff: the legacy cluster booking (thrust * theta when electric)
    assert ship.burn_eff_thrust_n(None, half) == ship.thrust_n * half
    assert ship.burn_eff_thrust_n(None, 1.0) == ship.thrust_n  # x*1.0 exact
    # the mixture degenerates to ue_ms for one family (any theta)
    assert ship.burn_ue_eff_ms(None, half) == ship.ue_ms
    assert ship.burn_ue_eff_ms(None, 1.0) == ship.ue_ms


def test_uniform_non_electric_booking_is_exact_thrust():
    sim = _sim()
    sim.spawn_ship("U-3", "sol", "sol-p1", is_bot=False)  # the NTR default
    craft = sim.ships["U-3"]
    assert craft.engine.power_kw == 0.0
    # a non-electric family never scales -- even at theta < 1
    assert craft.burn_eff_thrust_n(None, 0.3) == craft.thrust_n
    assert craft.burn_ue_eff_ms(None, 0.3) == craft.ue_ms


# --- the per-set theta allocation -------------------------------------------------


def test_theta_scales_only_electric_families():
    sim = _sim()
    ship = _ion_ship(sim, "M-2", "sol", "sol-p1", bus="chemical")
    f0 = ship.stage_thrust_n(0)
    f1 = ship.stage_thrust_n(1)
    assert ship.stage_thrust_eff_n(0, 0.5) == f0 * 0.5  # electric scales
    assert ship.stage_thrust_eff_n(1, 0.5) == f1  # chemical never scales


def test_whole_cluster_booked_thrust_is_the_set_sum():
    sim = _sim()
    ship = _ion_ship(sim, "M-3", "eps-eri", "eps-eri-p1", bus="chemical")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    assert 0.0 < theta < 1.0  # the dim station throttles
    f_eff = ship.burn_eff_thrust_n(None, theta)
    assert f_eff == ship.stage_thrust_n(0) * theta + ship.stage_thrust_n(1)
    # monotone in theta: a deeper deficit books less thrust, an unthrottled
    # burn books the full set thrust
    assert ship.burn_eff_thrust_n(None, theta / 2.0) < f_eff
    assert f_eff < ship.burn_eff_thrust_n(None, 1.0)


# --- the flow mixture ------------------------------------------------------------


def test_flow_mixture_ue_is_the_thrust_weighted_harmonic():
    sim = _sim()
    ship = _ion_ship(sim, "M-4", "sol", "sol-p1", bus="chemical")
    theta = 0.5
    f0 = ship.stage_thrust_n(0) * theta
    f1 = ship.stage_thrust_n(1)
    ue0 = ship.stage_ue_ms(0)
    ue1 = ship.stage_ue_ms(1)
    expected = (f0 + f1) / (f0 / ue0 + f1 / ue1)
    assert ship.burn_ue_eff_ms(None, theta) == pytest.approx(expected, rel=1e-12)
    # the mixture sits BETWEEN the two families' ue (the flow weights)
    assert ue1 < expected < ue0


def test_all_electric_set_mixture_is_theta_invariant():
    sim = _sim()
    ship = _ion_ship(sim, "M-5", "sol", "sol-p1", bus="electric-ion")
    assert ship.burn_ue_eff_ms(None, 0.3) == ship.burn_ue_eff_ms(None, 1.0)


# --- the surface tickets read the BUS stage's demand ------------------------------


def test_surface_demand_is_the_bus_stage_only():
    sim = _sim()
    # ion cruise + chem bus: the landing demand is ZERO (the bus draws no
    # PPU power) while the whole-stack demand is the cruise stage's
    ship = _ion_ship(sim, "M-6", "eps-eri", "eps-eri-p1", bus="chemical")
    assert ship.electric_burn_demand_w(ship.bus_stage_index) == 0.0
    assert ship.electric_burn_demand_w(None) > 0.0
    # ion cruise + ion bus: the landing demand is the BUS stage's modules
    # only -- the cruise stage's modules do not fire the descent
    ship2 = _ion_ship(sim, "M-7", "eps-eri", "eps-eri-p1", bus="electric-ion")
    d_all = ship2.electric_burn_demand_w(None)
    d_bus = ship2.electric_burn_demand_w(ship2.bus_stage_index)
    assert 0.0 < d_bus < d_all
    # the landing gate at exactly the bus demand passes bit-identically
    assert ship2.burn_throttle_factor(ship2.bus_stage_index, d_bus) == 1.0


def test_chem_bus_landing_draws_no_ppu_power_telemetry():
    """The LANDING_BURN event of a mixed stack's chem landing publishes no
    electric draw: the old model published the IDLE cruise stage's demand
    (the ion 'paid' kW for a burn its engines did not fire)."""
    sim = _sim()
    ship = _ion_ship(sim, "M-8", "eps-eri", "eps-eri-p1", bus="chemical")
    assert sim.deploy(ship.id) is True
    events = [
        e for e in sim.drain_events()
        if e.get("event") == "LANDING_BURN" and e.get("ship_id") == ship.id
    ]
    assert events and "burn_power_kw" not in events[-1]
    assert "throttle" not in events[-1]


def test_ion_bus_landing_reaches_the_physics_gate_not_the_power_book():
    """The all-electric stack's landing at the dim world: the gate reads the
    BUS stage's own demand (the honest theta is larger than the old
    whole-stack one) -- and the craft reaches the TWR gate, refused by
    PHYSICS (landing_impossible), never by the power book. The 3-T
    flipped-pin precedent, now honest for the designed stack too."""
    sim = _sim()
    ship = _ion_ship(sim, "M-9", "eps-eri", "eps-eri-p1", bus="electric-ion")
    theta_bus = sim._burn_throttle(ship, ship.bus_stage_index)
    theta_stack = ship.burn_throttle_factor(
        None, chain_power_w(ship, sim._chain_flux(ship))
    )
    assert 0.0 < theta_bus < 1.0
    assert theta_bus > theta_stack  # the honest demand is the firing stage's
    assert sim.deploy(ship.id) is False
    assert ship.last_result == "landing_impossible"  # thrust, not power


def test_landing_reserve_reads_the_bus_demand_at_the_target():
    """The departure's landing reserve prices the LANDING burn -- its theta
    is the bus stage's own at the target's clear-sky flux (a chem bus never
    scales: the reserve reads full thrust whatever the cruise deficit)."""
    sim = _sim()
    ship = _ion_ship(sim, "M-10", "eps-eri", "eps-eri-p1", bus="chemical")
    # a chem bus at ANY flux: demand 0 -> theta exactly 1.0
    assert sim._burn_throttle_at(ship, ship.bus_stage_index, 0.0) == 1.0
    assert sim._burn_throttle_at(ship, ship.bus_stage_index, 1000.0) == 1.0


# --- the hop: the set booking, the hours, the mixture ticket ----------------------


def test_hop_books_the_set_thrust_and_the_honest_hours():
    sim = _sim()
    ship = _ion_ship(sim, "M-11", "eps-eri", "eps-eri-p1", bus="chemical")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    assert 0.0 < theta < 1.0
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, planets[0].a_au,
        star_mu(sim.stars["eps-eri"]),
    )
    ue_eff = ship.burn_ue_eff_ms(None, theta)
    f_eff = ship.burn_eff_thrust_n(None, theta)
    fuel_req = staged_fuel_for_dv(
        ship.dry_kg + ship.hold_kg, dv_ms, ue_eff, ship.stages
    )
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    # every alive module banked the SAME real seconds: t = dv*m0/F_eff
    t_expected = dv_ms * (ship.dry_kg + ship.hold_kg + fuel_req) / f_eff
    hours = list(ship.module_s)
    assert hours[0] == pytest.approx(t_expected, rel=1e-9)
    assert hours[1] == pytest.approx(t_expected, rel=1e-9)


def test_hop_ticket_is_the_flow_mixture_price():
    sim = _sim()
    ship = _ion_ship(sim, "M-12", "eps-eri", "eps-eri-p1", bus="chemical")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, planets[0].a_au,
        star_mu(sim.stars["eps-eri"]),
    )
    fuel_req = staged_fuel_for_dv(
        ship.dry_kg + ship.hold_kg, dv_ms,
        ship.burn_ue_eff_ms(None, theta), ship.stages,
    )
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    events = [
        e for e in sim.drain_events()
        if e.get("event") == "SHIP_DEPARTED" and e.get("ship_id") == ship.id
    ]
    assert events
    assert events[-1]["fuel_spent_kg"] == round(fuel_req, 1)


def test_menu_prices_the_same_mixture():
    sim = _sim()
    ship = _ion_ship(sim, "M-13", "eps-eri", "eps-eri-p1", bus="chemical")
    theta_menu = sim._burn_throttle(ship, None)
    ue_eff = ship.burn_ue_eff_ms(None, theta_menu)
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    tgt = planets[0]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, tgt.a_au, star_mu(sim.stars["eps-eri"])
    )
    hop_fuel = staged_fuel_for_dv(
        ship.dry_kg + ship.hold_kg, dv_ms, ue_eff, ship.stages
    )
    menu = sim.reachable_targets(ship)
    entry = next(e for e in menu if e["planet_id"] == tgt.id)
    # the menu's fuel = (hop mixture price + the landing reserve) x the seal
    # surcharge -- the mixture ue is inside the hop part
    land_ticket = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg,
        low_orbit_speed_ms(tgt),
        ship.thrust_n,
        surface_gravity_ms2(tgt),
        ship.ue_ms,
        ship.stages,
        phase="landing",
    )
    expected = (hop_fuel + land_ticket[1]) * (1.0 + ship.tank_leak_frac)
    assert entry["fuel_kg"] == round(expected, 1)


def test_reactor_banks_the_set_seconds_once():
    sim = _sim()
    sim.spawn_ship(
        "M-14", "eps-eri", "eps-eri-p1", is_bot=False,
        genome=_ion_genome(2, bus="chemical", reactor_blocks=1),
    )
    ship = sim.ships["M-14"]
    ship.fuel_kg = ship.fuel_cap_kg
    assert ship.reactor_s == [0.0]
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, planets[0].a_au,
        star_mu(sim.stars["eps-eri"]),
    )
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    fuel_req = staged_fuel_for_dv(
        ship.dry_kg + ship.hold_kg, dv_ms,
        ship.burn_ue_eff_ms(None, theta), ship.stages,
    )
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    t_expected = dv_ms * (ship.dry_kg + ship.hold_kg + fuel_req) / (
        ship.burn_eff_thrust_n(None, theta)
    )
    # the SAME real seconds the engines bank, exactly once (3-R)
    assert ship.reactor_s[0] == pytest.approx(t_expected, rel=1e-9)


# --- the kept refusal branch + the V-8 contention probe ---------------------------


def test_zero_supply_refusal_branch_kept():
    sim = _sim()
    ship = _ion_ship(sim, "M-15", "eps-eri", "eps-eri-p1", bus="chemical")
    assert ship.burn_throttle_factor(None, 0.0) == 0.0
    assert ship.burn_eff_thrust_n(None, 0.0) == ship.stage_thrust_n(1)


def test_burn_and_chain_read_the_same_supply_in_one_period():
    """V-8 probe (TZ-CORE-1 §5 п.2, registry TZ-PHYSICS-FIDELITY §6): the
    burn's theta and the chain's budget pace from the SAME supply value and
    neither reserves the other's draw -- within one decision period the
    model lets a craft book chain_budget = P*elapsed/J AND a burn theta =
    P/demand off one P. The double booking of one power system is CONFIRMED
    by construction; the direction of the error depends on the period's
    actions. The class-C stays in the registry; the 'busy power' booking is
    a separate owner-noted slice."""
    sim = _sim()
    ship = _ion_ship(sim, "M-16", "eps-eri", "eps-eri-p1", bus="chemical")
    flux = sim._chain_flux(ship)
    supply = chain_power_w(ship, flux)
    assert supply > 0.0
    from vnp_sim.engineering.production import (
        REFINE_J_PER_KG,
        chain_budget_kg,
    )

    # the chain's budget for the first decision period paces at the FULL
    # supply (the elapsed ticks accumulated at power P)
    budget = chain_budget_kg(ship, sim.tick, REFINE_J_PER_KG, flux)
    assert budget > 0.0
    # the burn's theta reads the SAME full supply
    theta = ship.burn_throttle_factor(None, supply)
    demand = ship.electric_burn_demand_w(None)
    assert demand > 0.0
    assert theta == pytest.approx(min(1.0, supply / demand))
    # the chain BOOKS its budget (the success stamp points at this tick):
    # the period's power P is now claimed by the chain...
    prev_theta = theta
    ship.chain_tick = sim.tick
    # ...yet the burn's theta still reads the FULL P -- no 'busy power'
    # reservation exists: both planned draws (P for the chain's pacing,
    # theta*demand for the burn) ride one supply inside the same period
    theta_after = ship.burn_throttle_factor(None, supply)
    assert theta_after == prev_theta
    assert supply + theta * demand > supply  # the overlap exceeds one P
