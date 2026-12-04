"""Mass-conservation tests for the tonnage rework (owner directive 2026-12-04).

ТЗ §21.1: mass is never created without a source. The replication step used to
be the one hole (a flat 240 kg "print" conjured a 500 kg bus + a free rover);
now the child price is its component sum x BUILD_LOSS_FACTOR, rovers are ship
hardware, and every flow below is pinned by a test.
"""

from __future__ import annotations

import pytest

from vnp_sim.units.unit import BODY_MASS_KG
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR
from vnp_sim.universe.sim import (
    MAX_SHIPS,
    SHIP_DRY_KG,
    SimState,
    rover_unit_id,
)


def _fleet_mass(sim: SimState) -> float:
    return sum(s.dry_kg + s.fuel_kg + s.hold_kg for s in sim.ships.values())


def _surface_mass(sim: SimState) -> float:
    return sum(sim.get_surface(pid).mass_now_kg for pid in list(sim.surfaces))


def _sim(bots: int = 1) -> SimState:
    sim = SimState.create(42)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim


def test_ship_is_a_tonnage_machine() -> None:
    """The directive: a von Neumann probe is >=100 t of dry payload."""
    assert SHIP_DRY_KG >= 100_000.0


def test_build_child_charges_component_sum_and_vents_waste() -> None:
    """Replication: hold ore becomes a child whose mass is its component sum.

    ore spent == child dry gained + tracked production waste (§9.2), and the
    fleet's total mass change is exactly the vented waste — never more ore
    destroyed, never less hardware created.
    """
    sim = _sim(bots=1)
    parent = next(iter(sim.ships.values()))
    parent.hold_kg = 300_000.0
    parent.fuel_kg = 500_000.0
    fleet_before = _fleet_mass(sim)
    assert sim.build_child(parent.id)
    child = sim.ships[f"{parent.id}-c1"]
    ore_spent = 300_000.0 - parent.hold_kg
    waste = sim.production_waste_kg
    assert ore_spent == pytest.approx(child.dry_kg * BUILD_LOSS_FACTOR)
    assert waste == pytest.approx(ore_spent - child.dry_kg)
    # Fleet mass: the child appeared, the ore left the hold; only the vented
    # production waste is gone (fuel was only TRANSFERRED to the child).
    assert _fleet_mass(sim) - fleet_before == pytest.approx(-waste)


def test_rover_is_part_of_the_ship_mass() -> None:
    """Deploy rolls the rover off the ship's books; recall boards it back."""
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    dry_full = ship.dry_kg
    slots_full = ship.rover_slots
    surface = sim.get_surface(ship.planet_id)
    err = surface.mass_balance_error
    assert sim.deploy(ship.id)
    assert ship.dry_kg == pytest.approx(dry_full - BODY_MASS_KG)
    assert ship.rover_slots == slots_full - 1
    assert surface.mass_balance_error == pytest.approx(err)
    assert sim.recall(ship.id)
    assert ship.dry_kg == pytest.approx(dry_full)
    assert ship.rover_slots == slots_full
    assert surface.mass_balance_error == pytest.approx(err)


def test_replacement_rover_is_fabricated_from_hold_not_from_nothing() -> None:
    """A lost rover with no spares aboard must be PAID FOR (component sum x loss)."""
    from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG

    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    fab_cost = DRONE_TOTAL_DRY_KG * BUILD_LOSS_FACTOR

    def kill_deployed_rover() -> None:
        surface = sim.get_surface(ship.planet_id)
        rover = surface.units[rover_unit_id(ship.id)]
        rover.energy_kwh = 0.0
        sim.step()
        assert not rover.alive
        assert sim.recall(ship.id)  # boards, reports the loss, rover stays dead

    # Burn every spare: deploy, lose, repeat until rover_slots == 0.
    while ship.rover_slots > 0:
        assert sim.deploy(ship.id)
        kill_deployed_rover()
    assert ship.rover_slots == 0

    # No spares left: the next deploy must fabricate one FROM HOLD STOCK.
    ship.hold_kg = fab_cost + 10.0
    waste_before = sim.production_waste_kg
    assert sim.deploy(ship.id)
    assert ship.hold_kg == pytest.approx(10.0)
    assert sim.production_waste_kg == pytest.approx(
        waste_before + fab_cost - DRONE_TOTAL_DRY_KG
    )
    events = sim.drain_events()
    assert any(e.get("event") == "ROVER_FABRICATED" for e in events)
    surface = sim.get_surface(ship.planet_id)
    assert surface.units[rover_unit_id(ship.id)].alive
    assert surface.mass_balance_error == pytest.approx(0.0)

    # And with no hold stock either, the honest refusal is no_rover_aboard.
    surface.units[rover_unit_id(ship.id)].energy_kwh = 0.0
    sim.step()
    sim.recall(ship.id)
    ship.hold_kg = 0.0
    assert not sim.deploy(ship.id)
    assert ship.last_result == "no_rover_aboard"


def test_genome_tonnage_bounds_and_component_price() -> None:
    from vnp_sim.engineering.probe import build_vn_probe, probe_build_cost_kg
    from vnp_sim.universe.genome import DRY_MAX, DRY_MIN, Genome

    g = Genome.seed_genome()
    assert DRY_MIN >= 100_000.0  # the directive floor
    assert DRY_MIN <= g.dry_kg <= DRY_MAX
    assert g.rover_count >= 1
    # Price == component sum x loss (the assembly closes the dry budget).
    assert g.build_cost_kg == pytest.approx(g.dry_kg * BUILD_LOSS_FACTOR)
    assert probe_build_cost_kg(g.dry_kg, g.engine_name, g.rover_count, g.fuel_cap_kg) == (
        pytest.approx(g.build_cost_kg)
    )
    # The assembly carries the rovers as hardware and validates clean.
    a = build_vn_probe(g.dry_kg, g.engine_name, g.rover_count, g.fuel_cap_kg)
    assert a.dry_mass_kg == pytest.approx(g.dry_kg)
    assert a.validate() == []
    rovers = [c for c in a.components if c.kind == "payload"]
    assert len(rovers) == g.rover_count
    assert sum(c.mass_kg for c in rovers) == pytest.approx(
        g.rover_count * BODY_MASS_KG
    )
    # The replicator bay rides on the probe (§3.8): smelter, shop, printers.
    kinds = {c.kind for c in a.components}
    assert {"furnace", "machine", "printer", "manipulator"} <= kinds


def test_fleet_mass_balance_over_a_full_colony_cycle() -> None:
    """Global conservation across deploy + recall + ISRU + build.

    The only mass that may leave the closed system is the TRACKED production
    waste (vented slag, §9.2) and PROPELLANT BURNED AS EXHAUST (reacted mass
    leaves the ship as jet exhaust — physics, not a ledger hole). Everything
    else is relocated, never created.
    """
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    surface = sim.get_surface(ship.planet_id)
    depot_gift = 700_000.0
    surface.stored_kg["metal_ore"] += depot_gift
    before = _fleet_mass(sim) + _surface_mass(sim)
    assert sim.deploy(ship.id)
    assert sim.recall(ship.id)
    assert sim.build_child(ship.id)
    after = _fleet_mass(sim) + _surface_mass(sim)
    # Every burn event reports the propellant it vented as exhaust.
    burned = 0.0
    for e in sim.drain_events():
        if e.get("event") in ("LANDING_BURN", "ASCENT_BURN"):
            burned += float(e.get("fuel_spent_kg", 0.0))
    assert burned > 0.0  # the cycle really flew
    assert before - after == pytest.approx(sim.production_waste_kg + burned)
    assert sim.production_waste_kg > 0.0
