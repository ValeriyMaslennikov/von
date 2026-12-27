"""Mass-conservation tests for the tonnage rework (owner directive 2026-12-04).

Spec §21.1: mass is never created without a source. The replication step used to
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
    parent.hold_kg = 360_000.0
    parent.set_tanks(900_000.0)
    fleet_before = _fleet_mass(sim)
    ok = False
    for _ in range(12):  # honest NTP mutations: refused drafts redraw
        if sim.build_child(parent.id):
            ok = True
            break
    assert ok
    child = sim.ships[f"{parent.id}-c1"]
    ore_spent = 360_000.0 - parent.hold_kg
    waste = sim.production_waste_kg
    assert ore_spent == pytest.approx(child.dry_kg * BUILD_LOSS_FACTOR)
    assert waste == pytest.approx(ore_spent - child.dry_kg)
    # PHYS stage 11: the child's fresh stack passed the bench acceptance fire
    # BEFORE the endowment left the parent's tank -- that propellant left the
    # fleet as exhaust and is booked in the SHIP_BUILT telemetry.
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
    assert ev, "SHIP_BUILT event missing"
    bench_burn = float(ev[0]["bench_burn_kg"])
    # Fleet mass: the child appeared, the ore left the hold; the vented
    # production waste AND the bench exhaust are gone (the fuel for the
    # child itself was only TRANSFERRED).
    assert _fleet_mass(sim) - fleet_before == pytest.approx(-waste - bench_burn)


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
        # N55 (2026-12-27, the V-19 fly book, dated scene tune): the
        # honest surface burns of the kill cycle at sol-p2 now price the
        # REAL stack -- measured: the first deploy+recall pair burns
        # ~755 t of the 900 t seed tank (the landing ~475 t + the ascent
        # ~230 t at the post-cycle state), so the SECOND recall arrives
        # with 45.3 t and the honest not_enough_fuel. The ledger the test
        # pins (the rover body/refunds/waste) does not read the fuel
        # book -- the per-cycle top-up is the same white-box discipline
        # the fabrication step below already applies.
        ship.set_tanks(ship.fuel_cap_kg)
        assert sim.recall(ship.id)  # boards, reports the loss, rover stays dead

    # Burn every spare: deploy, lose, repeat until rover_slots == 0.
    while ship.rover_slots > 0:
        assert sim.deploy(ship.id)
        kill_deployed_rover()
    assert ship.rover_slots == 0

    # No spares left: the next deploy must fabricate one FROM HOLD STOCK.
    # REALISM: the honest NTP surface burns drained the tank across the kill
    # cycle above -- top it up (white-box) so the fabrication deploy is
    # affordable again.
    ship.set_tanks(300_000.0)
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

    # 2026-12-05: the honest chain is now hold -> depot -> wrecks. With the
    # hold empty, the base (depot stock + the wreck of the rover that just
    # died) may still cover the price; only a truly exhausted world refuses.
    surface.units[rover_unit_id(ship.id)].energy_kwh = 0.0
    sim.step()
    # N55 (2026-12-27, the same dated V-19 tune): the second kill's recall
    # rides the fly-book ascent too -- the first fab deploy left ~109 t in
    # the tank (the landing burned ~191 t of the 300 t top-up), which
    # cannot fund the sol-p2 ascent (~230 t at that state) -- without the
    # top-up the recall refuses, the ship stays LANDED and the next
    # deploy below would refuse not_landed.
    ship.set_tanks(ship.fuel_cap_kg)
    sim.recall(ship.id)
    ship.hold_kg = 0.0
    surface = sim.get_surface(ship.planet_id)
    available = sum(surface.stored_kg.values()) + sum(
        w.mass_kg for w in surface.wrecks.values()
    )
    if available + 1e-9 >= fab_cost:
        wrecks_before = len(surface.wrecks)
        # REALISM: top the tank up again -- the honest NTP surface burns
        # across the cycles above drained it below the landing ticket.
        ship.set_tanks(300_000.0)
        assert sim.deploy(ship.id)  # the base pays for the replacement
        events = sim.drain_events()
        fab = next(e for e in events if e.get("event") == "ROVER_FABRICATED")
        assert fab["from_hold_kg"] == pytest.approx(0.0)
        assert fab["from_depot_kg"] + fab["from_wrecks_kg"] == pytest.approx(fab_cost)
        assert len(surface.wrecks) <= wrecks_before
        assert surface.units[rover_unit_id(ship.id)].alive
    else:
        assert not sim.deploy(ship.id)
        assert ship.last_result == "no_rover_aboard"
    assert surface.mass_balance_error == pytest.approx(0.0)


def test_rover_fabrication_draws_depot_then_wrecks_in_order() -> None:
    """The bay prefers the hold, then the depot, then wreck stripping."""
    from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG

    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    fab_cost = DRONE_TOTAL_DRY_KG * BUILD_LOSS_FACTOR
    surface = sim.get_surface(ship.planet_id)
    rid = rover_unit_id(ship.id)

    # Burn every spare so the bay must pay for the next body (same drill as
    # the hold-stock test above).
    def kill_deployed_rover() -> None:
        rover = surface.units[rid]
        rover.energy_kwh = 0.0
        sim.step()
        assert not rover.alive
        # N55 (2026-12-27, the same dated V-19 tune as the hold-stock
        # test: the fly-book surface burns of one kill cycle at sol-p2
        # exceed what the 900 t seed tank can fund twice).
        ship.set_tanks(ship.fuel_cap_kg)
        assert sim.recall(ship.id)

    while ship.rover_slots > 0:
        assert sim.deploy(ship.id)
        kill_deployed_rover()
    assert ship.rover_slots == 0

    # Stage the base: half the price in scrap, a wreck holding the rest.
    surface.stored_kg["scrap"] = fab_cost * 0.5
    from vnp_sim.world.wrecks import Wreck

    surface.wrecks[9999] = Wreck(
        id=9999, unit_id="old-rover", x=1, y=1, mass_kg=fab_cost,
        died_tick=sim.tick, cause="test",
    )
    ship.hold_kg = 0.0
    # REALISM: top the tank up (white-box) -- the honest NTP kill cycle
    # above drained it below the landing ticket.
    ship.set_tanks(300_000.0)
    waste_before = sim.production_waste_kg
    # The staged scrap+wreck break the absolute books by construction (the
    # fixture conjures mass) -- the fab step itself must stay delta-neutral.
    balance_before = surface.mass_balance_error
    assert sim.deploy(ship.id)
    # The depot covered half, the wreck the rest; the wreck keeps the surplus.
    assert surface.stored_kg["scrap"] == pytest.approx(0.0)
    assert surface.wrecks[9999].mass_kg == pytest.approx(fab_cost * 0.5)
    assert sim.production_waste_kg == pytest.approx(
        waste_before + fab_cost - DRONE_TOTAL_DRY_KG
    )
    assert surface.mass_balance_error == pytest.approx(balance_before)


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
    # REALISM: the seed design's OWN stage count (3) -- a 1-stage honest NTP
    # stack cannot buy the 20 km/s class mission (13.1 km/s), and the seed
    # is a DESIGNED staged stack for exactly that reason.
    a = build_vn_probe(g.dry_kg, g.engine_name, g.rover_count, g.fuel_cap_kg,
                       stages=g.stages)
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

    [DATED RE-SEED -- N55 (the V-19 fly book), 2026-12-27]: the cycle
    moved to the REAL universe's sol-ceres. Measured on the legacy
    sol-p1: the seed stack's fly round trip (the landing ~215 t + the
    ascent ~563 t at the full 340 t hold, 2 modules) leaves ~122 t in
    the 900 t tank -- below the birth gate's honest endowment bar
    (~255 t: 0.4 x fuel must cover the mutated child's landing pool),
    so the build leg of the cycle PHYSICALLY refuses there (the honest
    one-way trap class, the N54-A finding). sol-ceres (g 0.277,
    v_orb 253.5 m/s) closes the whole cycle in ~37 t of surface burns
    -- the same world the live fleet mines (the first_departure
    acceptance flow). The N24 staged-migration doctrine applies: the
    file's pin re-derived on the real data, its own SimState clears the
    battery's legacy default (the tests/test_universe_real.py
    monkeypatch precedent -- the flag pops ONLY for this test)."""
    import os

    saved = (
        os.environ.get("VON_SOLAR_LEGACY"),
        os.environ.get("VON_SOLAR_LEGACY_FROM_CONFTEST"),
    )
    os.environ.pop("VON_SOLAR_LEGACY", None)
    os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEST", None)
    try:
        sim = SimState.create(42)
        ship = sim.spawn_ship("s1", "sol", "sol-ceres", is_bot=False)
        surface = sim.get_surface(ship.planet_id)
        depot_gift = 700_000.0
        surface.stored_kg["metal_ore"] += depot_gift
        before = _fleet_mass(sim) + _surface_mass(sim)
        assert sim.deploy(ship.id)
        assert sim.recall(ship.id)
        ok = False
        for _ in range(12):  # honest NTP mutations: refused drafts redraw
            if sim.build_child(ship.id):
                ok = True
                break
        assert ok
    finally:
        for key, val in zip(
            ("VON_SOLAR_LEGACY", "VON_SOLAR_LEGACY_FROM_CONFTEST"), saved,
            strict=False,
        ):
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
    after = _fleet_mass(sim) + _surface_mass(sim)
    # Every burn event reports the propellant it vented as exhaust; the
    # bench acceptance fire of the child's fresh stack vents too (PHYS 11).
    burned = 0.0
    for e in sim.drain_events():
        if e.get("event") in ("LANDING_BURN", "ASCENT_BURN", "SHIP_BUILT"):
            burned += float(e.get("fuel_spent_kg", 0.0)) + float(
                e.get("bench_burn_kg", 0.0)
            )
    assert burned > 0.0  # the cycle really flew
    assert before - after == pytest.approx(sim.production_waste_kg + burned)
    assert sim.production_waste_kg > 0.0


def test_refine_moves_hold_mass_into_the_tank() -> None:
    """Bus ISRU (2026-12-05): hold ore -> propellant, ledger exact."""
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    ship.hold_kg = 40_000.0
    ship.set_tanks(10_000.0)
    tank_space = ship.fuel_cap_kg - ship.fuel_kg
    assert sim.refine(ship.id, None)
    # V-13 (2026-12-28): the conversion is WINDOW-PACED (216 MJ/kg from
    # the bus): one call moves the OPEN WINDOW's share, and the ledger
    # stays exact to the kilogram on both books -- per window.
    conv = 40_000.0 - ship.hold_kg
    assert 0.0 < conv < min(40_000.0, tank_space)
    assert ship.fuel_kg == pytest.approx(10_000.0 + conv)
    assert sim.drain_events()  # ISRU_REFINED emitted
    # An empty hold refines nothing.
    ship.hold_kg = 0.0
    assert not sim.refine(ship.id, None)
    assert ship.last_result == "nothing_to_refine"


def test_load_depot_moves_base_stock_into_the_hold() -> None:
    """Landed housekeeping (2026-12-05): depot -> hold while parked."""
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    surface = sim.get_surface(ship.planet_id)
    assert sim.deploy(ship.id)  # land first: load_depot is a LANDED action
    surface.stored_kg["scrap"] = 5_000.0
    surface.stored_kg["metal_ore"] = 3_000.0
    before = surface.mass_balance_error
    ship.hold_kg = 0.0
    assert sim.load_depot(ship.id, None)
    assert ship.hold_kg == pytest.approx(8_000.0)
    assert sum(surface.stored_kg.values()) == pytest.approx(0.0)
    assert surface.mass_balance_error == pytest.approx(before)
    assert sim.drain_events()  # DEPOT_LOADED emitted
