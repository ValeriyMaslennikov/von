"""PHYS stage 7 (2026-12-06): resource mortality of the fleet.

spec §6 (rated drive resource -> hard failure), §10.3 (failure levels:
grounded craft, terminal bus death), §10.4 (repair economy: refit),
PLAN 4.8 (death is terminal). Ships were immortal before; with
MAX_SHIPS = 24 the population saturated and evolution stalled at
generation 2. Now the ACTIVE fleet turns over: a spent drive grounds the
craft (an overhaul from hold stock restores it), and the irreparable bus
heat-fatigue kills it, freeing the slot for the next generation.
"""

from __future__ import annotations

import pytest

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    BUS_WEAR_PER_DV_KMS,
    ENGINE_FAIL_FRACTION,
    ENGINES,
)
from vnp_sim.universe.sim import SimState


def _sim() -> SimState:
    return SimState.create(42)


def _ship(sim: SimState, sid: str = "m1"):
    planet = str(sim._intel["planets"][0]["id"])
    return sim.spawn_ship(sid, "sol", planet, is_bot=False)


def _other_planet(sim: SimState, ship) -> str:
    for p in sim._intel["planets"]:
        pid = str(p["id"])
        if pid != ship.planet_id and sim.planet(pid).star_id == "sol":
            return pid
    raise AssertionError("no second planet in sol")


# ---------------- the drive resource ends in a hard failure ----------------

def test_worn_drive_refuses_burns_and_spends_nothing() -> None:
    sim = _sim()
    ship = _ship(sim)
    rated = ENGINES[ship.engine_name].rated_burn_s
    ship.engine_s = ENGINE_FAIL_FRACTION * rated
    assert ship.engine_worn_out
    fuel0, hold0 = ship.fuel_kg, ship.hold_kg

    assert sim.travel_to_planet(ship.id, _other_planet(sim, ship)) is False
    assert ship.last_result == "engine_worn_out"
    assert ship.state == "ORBITING"
    assert ship.fuel_kg == pytest.approx(fuel0)

    # the landing refuses the same way
    assert sim.deploy(ship.id) is False
    assert ship.last_result == "engine_worn_out"
    assert ship.fuel_kg == pytest.approx(fuel0)

    # ... and the ascent from the surface
    ship.state = "LANDED"
    assert sim.recall(ship.id) is False
    assert ship.last_result == "engine_worn_out"
    assert ship.fuel_kg == pytest.approx(fuel0)
    assert ship.hold_kg == pytest.approx(hold0)  # nothing was loaded either

    # a fresh drive below the failure point is serviceable
    ship.state = "ORBITING"
    ship.engine_s = ENGINE_FAIL_FRACTION * rated - 1.0
    assert not ship.engine_worn_out


def test_burns_bank_bus_wear_proportional_to_dv() -> None:
    sim = _sim()
    ship = _ship(sim)
    assert ship.bus_wear == pytest.approx(0.0)
    ship.burn_time_s(dv_ms=50_000.0, fuel_burned_kg=0.0)
    assert ship.bus_wear == pytest.approx(BUS_WEAR_PER_DV_KMS * 50.0)
    # the wear is cumulative across burns (spec D(t)+dt*k)
    ship.burn_time_s(dv_ms=10_000.0, fuel_burned_kg=0.0)
    assert ship.bus_wear == pytest.approx(BUS_WEAR_PER_DV_KMS * 60.0)


def test_real_hop_charges_bus_wear() -> None:
    sim = _sim()
    ship = _ship(sim)
    # family-agnostic mechanics (bus-wear accrual): earned pulse drive
    ship.engine_name = "nuclear-pulse"
    ship.hold_kg = 0.0
    assert sim.travel_to_planet(ship.id, _other_planet(sim, ship))
    assert ship.bus_wear > 0.0


# ---------------- the overhaul (spec 10.4 repair economy) ----------------

def test_refit_restores_drive_and_pays_from_hold() -> None:
    sim = _sim()
    ship = _ship(sim)
    rated = ENGINES[ship.engine_name].rated_burn_s
    ship.engine_s = ENGINE_FAIL_FRACTION * rated  # spent
    cost = sim._refit_cost_kg(ship)
    assert cost > 0.0
    ship.hold_kg = cost + 500.0
    fuel0 = ship.fuel_kg
    waste0 = sim.production_waste_kg

    # a serviceable drive refuses the overhaul (no preventive churn)
    ship.engine_s = 0.0
    assert sim.refit_drive(ship.id) is False
    assert ship.last_result == "drive_serviceable"
    ship.engine_s = ENGINE_FAIL_FRACTION * rated

    assert sim.refit_drive(ship.id) is True
    # PHYS stage 11: the replacement module passed the bench acceptance fire
    # first -- a clean bench seeds 0 hours, a defect 25..85% of the rated
    # life (measured at the bench, never invented mid-flight).
    assert ship.engine_s == pytest.approx(0.0) or (
        0.25 * rated <= ship.engine_s <= 0.85 * rated
    )
    assert not ship.engine_worn_out
    assert ship.hold_kg == pytest.approx(500.0)
    assert sim.production_waste_kg == pytest.approx(waste0 + cost - cost / BUILD_LOSS_FACTOR)
    ev = [e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"]
    assert ev and ev[0]["cost_kg"] == pytest.approx(cost, rel=1e-6)
    # the bench is in the telemetry: propellant is real mass (F/ue * t)
    assert ev[0]["bench_burn_kg"] >= 0.0
    assert ev[0]["bench_defect"] == (ship.engine_s > 0.0)
    assert ev[0]["bench_hours"] == pytest.approx(ship.engine_hours, rel=1e-6)
    assert ship.fuel_kg == pytest.approx(fuel0 - ev[0]["bench_burn_kg"])
    # the bus wear is NOT reset by the overhaul (it is the mortality clock)
    assert ev[0]["bus_wear"] == pytest.approx(ship.bus_wear, rel=1e-6)


def test_refit_refuses_without_stock_and_drive_flies_after() -> None:
    sim = _sim()
    ship = _ship(sim)
    rated = ENGINES[ship.engine_name].rated_burn_s
    ship.engine_s = ENGINE_FAIL_FRACTION * rated
    ship.hold_kg = sim._refit_cost_kg(ship) / 2.0
    assert sim.refit_drive(ship.id) is False
    assert ship.last_result == "not_enough_mass"
    # paid overhaul -> the craft flies again
    ship.hold_kg = sim._refit_cost_kg(ship) + 100.0
    assert sim.refit_drive(ship.id)
    ship.hold_kg = 0.0
    ship.engine_name = "nuclear-pulse"
    ship.set_tanks(ship.fuel_cap_kg)
    assert sim.travel_to_planet(ship.id, _other_planet(sim, ship))
    assert ship.state == "TRANSIT"


def test_grounded_craft_can_still_print_children() -> None:
    """A spent drive removes the BURNS, not the replicator bay: a grounded
    bus in orbit can assemble a child (assembly needs no engine)."""
    sim = _sim()
    ship = _ship(sim)
    ship.genome = Genome.seed_genome()
    rated = ENGINES[ship.engine_name].rated_burn_s
    ship.engine_s = ENGINE_FAIL_FRACTION * rated
    ship.hold_kg = 1.7 * ship.genome.dry_kg * BUILD_LOSS_FACTOR
    ship.set_tanks(ship.fuel_cap_kg)
    ok = False
    for _ in range(12):  # honest NTP mutations: refused drafts redraw
        if sim.build_child(ship.id):
            ok = True
            break
    assert ok
    assert ship.children == 1


# ---------------- terminal death (spec 10.3 level 4, PLAN 4.8) ------------

def test_bus_death_is_terminal_and_frees_the_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    # Owner decision 2026-12-08: the default cap is UNLIMITED; the
    # slot-turnover semantics is exercised with a pinned finite cap.
    monkeypatch.setattr(simmod, "MAX_SHIPS", 8)
    sim = _sim()
    ship = _ship(sim)
    ship.bus_wear = 1.0
    sim._check_fleet_mortality()
    assert ship.id not in sim.ships
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_LOST"]
    assert ev and ev[0]["cause"] == "bus_wear_exhausted"
    assert ev[0]["state"] == "ORBITING"

    # the freed slot is usable again: fill the fleet, kill one, build again
    planet = str(sim._intel["planets"][0]["id"])
    while len(sim.ships) < 8:
        sim.spawn_ship(f"f{len(sim.ships)}", "sol", planet, is_bot=False)
    assert len(sim.ships) == 8
    doomed = sim.ships["m1"] if "m1" in sim.ships else next(iter(sim.ships.values()))
    doomed.bus_wear = 1.0
    sim._check_fleet_mortality()
    assert len(sim.ships) == 7


def test_fresh_fleet_survives_the_mortality_check() -> None:
    sim = _sim()
    _ship(sim, "a")
    _ship(sim, "b")
    sim._check_fleet_mortality()
    assert len(sim.ships) == 2
    assert not [e for e in sim.drain_events() if e.get("event") == "SHIP_LOST"]
