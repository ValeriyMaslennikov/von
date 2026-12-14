"""Э8 (TZ-SIM-DEEPENING §4, PHASE 3-P): electric burns pay real kW.

The variant FIXED BEFORE CODE: an electric burn the craft's power system
cannot cover is REFUSED outright ("insufficient_power"), no throttling -- the
priced tickets (TWR gravity losses, staged fuel) are computed for the FULL
cluster, and the module is a rated-fired unit in this class-C model.

Pinned here:
- the demand model: power_kw x alive modules of every ELECTRIC family that
  fires the burn; power_kw=0 families (chemical/NTR/pulse/fusion) demand
  nothing and keep the bit-identical paths (the witness hash proves it);
- the supply model: the craft's solar array at the LOCAL flux -- the SAME
  chain_power_w pacing the production chain uses (700 m2, eta 0.32, dry-mass
  scale, panel_health);
- an ion craft at a far/dim station refuses the departure BEFORE any fuel is
  spent; near the star the power gate passes (the next honest gate answers);
- the ion-cruise + chemical-bus DESIGNED stack (the Э3 example) flies on the
  bus's honest landing ticket while the ion stage pays its kW;
- the burn events carry burn_power_kw ONLY for electric burns (additive).
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from vnp_sim.engineering.production import chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 20261212

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _ion_genome(stages: int = 1, bus: str | None = None) -> Genome:
    kwargs = dict(
        engine_name="electric-ion",
        stages=stages,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        traits=dict(TRAITS),
    )
    if bus is not None:
        kwargs["stage_engines"] = ("electric-ion", bus)
        kwargs["stage_fuel_frac"] = (0.5, 0.5)
    return Genome(**kwargs)


def _ion_ship(sim: SimState, ship_id: str, star: str, planet: str, bus: str | None = None):
    sim.spawn_ship(
        ship_id, star, planet, is_bot=False, genome=_ion_genome(2 if bus else 1, bus)
    )
    ship = sim.ships[ship_id]
    ship.fuel_kg = ship.fuel_cap_kg
    return ship


# --- the demand model ---------------------------------------------------------


def test_demand_zero_for_non_electric_families():
    sim = _sim()
    sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["C-1"]
    assert ship.engine.power_kw == 0.0  # NTR seed: no electric demand
    assert ship.electric_burn_demand_w(None) == 0.0
    assert ship.electric_burn_demand_w(0) == 0.0


def test_demand_counts_electric_modules():
    sim = _sim()
    ship = _ion_ship(sim, "I-1", "sol", "sol-p1")
    kw = ship.engine.power_kw
    assert kw > 0.0  # the ion family is the roster's electric family
    n = ship.alive_module_count()
    assert ship.electric_burn_demand_w(None) == kw * 1000.0 * n
    assert ship.electric_burn_demand_w(0) == kw * 1000.0 * n


def test_designed_mixed_stack_demands_only_electric_stages():
    sim = _sim()
    ship = _ion_ship(sim, "I-2", "sol", "sol-p1", bus="chemical")
    per_module = ship.engine.power_kw * 1000.0
    ion_modules = ship.stage_alive_modules(0)
    assert ion_modules > 0
    assert ship.electric_burn_demand_w(0) == per_module * ion_modules
    assert ship.electric_burn_demand_w(1) == 0.0  # the chemical bus pays no kW
    assert ship.electric_burn_demand_w(None) == per_module * ion_modules
    # a shed ion stage no longer demands (only the attached stack fires)
    ship.stages_attached = 1
    assert ship.electric_burn_demand_w(None) == per_module * ion_modules


# --- the honest refusals -------------------------------------------------------


def test_ion_departure_refuses_at_dim_flux_before_pricing():
    sim = _sim()
    # eps-eri worlds sit far out: the array cannot cover one ion wall
    ship = _ion_ship(sim, "I-3", "eps-eri", "eps-eri-p1")
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    assert planets
    fuel_before = ship.fuel_kg
    assert sim.travel_to_planet("I-3", planets[0].id) is False
    assert ship.last_result == "insufficient_power"
    assert ship.fuel_kg == fuel_before  # nothing was priced or spent
    # and the array model agrees with the refusal: supply < the demand
    demand = ship.electric_burn_demand_w(None)
    supply = chain_power_w(ship, sim._chain_flux(ship))
    assert supply < demand


def test_power_gate_passes_where_the_array_is_strong():
    sim = _sim()
    ship = _ion_ship(sim, "I-4", "sol", "sol-p1")
    planets = [p for p in sim.planets_by_star["sol"] if p.id != "sol-p1"]
    assert sim.travel_to_planet("I-4", planets[0].id) is False
    # the POWER gate passed (the perihelion array covers the wall); the
    # next honest gate answered: a bare ion craft cannot land at the target
    assert ship.last_result == "landing_impossible"


def test_ion_cruise_with_chemical_bus_flies_and_books_service():
    sim = _sim()
    _ion_ship(sim, "I-5", "alpha-cen", "alpha-cen-p1", bus="chemical")
    assert sim.travel_to_planet("I-5", "alpha-cen-p2") is True
    # the burn's families booked into the Э6 service ledger (both fired)
    assert sim.engine_service_record.get("electric-ion") == 1
    assert sim.engine_service_record.get("chemical") == 1


def test_degraded_panels_refuse_an_outer_system_ion_burn():
    sim = _sim()
    ship = _ion_ship(sim, "I-6", "sol", "sol-p2")  # 1.26 AU: a weaker array
    ship.panel_health = 0.1
    planets = [p for p in sim.planets_by_star["sol"] if p.id != "sol-p2"]
    assert sim.travel_to_planet("I-6", planets[0].id) is False
    assert ship.last_result == "insufficient_power"


def test_ion_landing_refuses_on_power_at_dim_stations():
    sim = _sim()
    ship = _ion_ship(sim, "I-7", "eps-eri", "eps-eri-p1")
    # the POWER gate answers before the TWR gate here (the dim array first)
    assert sim.deploy("I-7") is False
    assert ship.last_result == "insufficient_power"


# --- the telemetry is additive -------------------------------------------------


def test_departure_event_carries_power_only_for_electric_burns():
    sim = _sim()
    ship = _ion_ship(sim, "I-8", "alpha-cen", "alpha-cen-p1", bus="chemical")
    sim.travel_to_planet("I-8", "alpha-cen-p2")
    events = [e for e in sim.drain_events() if e.get("event") == "SHIP_DEPARTED"]
    assert events and "burn_power_kw" in events[-1]
    assert events[-1]["burn_power_kw"] == round(
        ship.engine.power_kw * ship.stage_alive_modules(0), 1
    )
    # the NTR (power_kw=0) path publishes NO power field
    sim.spawn_ship("C-2", "alpha-cen", "alpha-cen-p1", is_bot=False)
    sim.ships["C-2"].fuel_kg = sim.ships["C-2"].fuel_cap_kg
    sim.travel_to_planet("C-2", "alpha-cen-p2")
    chem_events = [
        e
        for e in sim.drain_events()
        if e.get("event") == "SHIP_DEPARTED" and e.get("ship_id") == "C-2"
    ]
    assert chem_events and "burn_power_kw" not in chem_events[-1]
