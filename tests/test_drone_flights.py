"""DRONE-F tests: interplanetary drone hops (2026-12 owner directive).

Covers the drone as a rocket of its own: ISRU propellant synthesis from depot
ore, the three-burn Tsiolkovsky hop budget (ascent + Hohmann + landing),
window waits, fuel refusals, arrival on another planet with conserved mass,
ship-rover pairing across a dispatch, and determinism of the whole cycle.

PHASE 3-D (TZ-MULTISTAGE-TECH Э7, owner directive «существующие технологии»):
the rover flies nuclear-thermal (TRL 6), NOT the Orion pulse study. Consequences
pinned here honestly: the single-stage NTP range is ~14 km/s, so live hops run
on a CLOSE pair (seed 100, Hohmann 3.83 km/s: an unloaded drone's 10.3 t ticket
fits the 24 t tank, a loaded 18 t residual needs 30.9 t and must fly light) and
the DEAREST pairs (seed 42, 33.65 km/s) refuse outright -- too_heavy_to_lift:
the priced pool outweighs what an honest NTP rover can climb with. Those
refusals are the realism slice's RESULT, not a regression.
"""

import math

import pytest

from vnp_sim.units.unit import (
    BATTERY_KWH,
    BODY_MASS_KG,
    DRONE_ENGINE_NAME,
    DRONE_FUEL_CAP_KG,
    DRONE_REFUEL_KWH_PER_KG,
)
from vnp_sim.universe.propulsion import ascent_dv_ms, landing_dv_ms
from vnp_sim.universe.sim import (
    ENGINES,
    LOSS_LANDING,
    DroneHopPlan,
    SimState,
    hohmann,
    low_orbit_speed_ms,
    rover_unit_id,
    star_mu,
    surface_gravity_ms2,
)
from vnp_sim.world.state import REFUEL_RESERVE_KWH


def _seed_depot(sim: SimState, planet_id: str, kg: float = 30_000.0) -> None:
    surface = sim.get_surface(planet_id)
    surface.stored_kg["ore"] = kg
    surface.stored_kg["silicates"] = kg


def _tank_full(sim: SimState, planet_id: str, unit_id: str) -> float:
    """V-13 honest tank prep for FLIGHT tests (2026-12-28).

    The rover's own depot plant is now an honest TRICKLE: the sourced
    60 kWh/kg (PROP_SYNTH_KWH_PER_KG) against a 120 kWh battery + ~13 kW
    of solar means a 24 t tank is a ~15-YEAR solo project -- real ISRU
    physics (registered V-13, TZ-PHYSICAL-ENGINEERING-REALISM §7.4).
    Fleet logistics fill rovers from the SHIP's line (the deploy grant /
    the recall pump-back transfer ship-synthesized propellant), so the
    flight tests endow the tank the same way: a white-box grant that
    draws the depot 1:1 and books the export -- exactly the books the
    tick plant and the fuel line keep. The tick MECHANICS (energy
    ledger, 1:1 mass, mechanical cap, honest magnitude) are pinned
    separately in the refuel tests below.
    """
    surface = sim.get_surface(planet_id)
    unit = surface.units[unit_id]
    need = unit.fuel_cap_kg - unit.fuel_kg
    stored = surface.stored_kg.get("ore", 0.0)
    take = max(0.0, min(need, stored))
    surface.stored_kg["ore"] = stored - take
    unit.fuel_kg += take
    surface.export_mass(take)
    return unit.fuel_kg


def _sol_pair() -> tuple[str, str]:
    sim = SimState.create(42)
    pids = [p.id for p in sim.planets_by_star["sol"]]
    return pids[0], pids[-1]


def _light_worlds(sim: SimState, pids: tuple[str, ...], g_ms2: float = 1.62) -> None:
    """V-12 fixture (2026-12-29, TZ-PHYSICAL-ENGINEERING-REALISM §9.3):
    the honest Pewee rover drive (111 kN -- the small NTR that ran) lifts
    only from small-g worlds: TWR < 1 at g > ~2.3 m/s2 for the ~30 t wet
    craft, and the map generator's landable band is 4.4-19 -- NO generated
    world is liftable. The FLIGHT-mechanics scenes therefore white-box the
    scene worlds' DENSITY down to Luna-like moons (g ~ 1.6; v_orb follows
    sqrt(rho) -- the physics a real small moon has). The rover's own books
    (hop tickets, wear, mass balance, pairing) are what the tests pin;
    the world density is the fixture. The heavy-world CONSEQUENCE stays
    pinned on the untouched seed-42 scenes (too_heavy_to_lift)."""
    for pid in pids:
        p = sim.planet(pid)
        # frozen dataclass: the white-box goes through object.__setattr__
        rho_new = p.density_kg_m3 * (g_ms2 / surface_gravity_ms2(p))
        object.__setattr__(p, "density_kg_m3", rho_new)
        object.__setattr__(p, "gravity_ms2", g_ms2)


# PHASE 3-D: the hop-carrying seed -- a CLOSE Sol pair (p1<->p2 Hohmann
# 3.83 km/s) an honest NTP rover can fly with its 24 t tank.
_HOP_SEED = 100


# ---------------- hop physics ----------------
def test_drone_hop_plan_matches_tsiolkovsky_on_total_dv() -> None:
    """Single stage: fuel = m1*(e^(dv_total/ue)-1) and nothing cheaper.

    The per-burn decomposition telescopes to the same number (verified here
    against the explicit three-burn sum) — summing three separate
    e^(dv_i/ue)-1 terms would undercharge the flight.
    """
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    dep = sim.planet("sol-p1")
    tgt = sim.planet("sol-p2")
    unit = sim.spawn_drone("sol-p1")
    unit.cargo["ore"] = 40.0
    plan = sim.drone_hop_plan(dep, tgt, unit)
    assert isinstance(plan, DroneHopPlan)
    ue = ENGINES[DRONE_ENGINE_NAME].exhaust_velocity_ms
    thrust = ENGINES[DRONE_ENGINE_NAME].thrust_n
    m1 = BODY_MASS_KG + 40.0
    dv_hoh, _t_s = hohmann(dep.a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    # PHYS stage 10: the LANDING is honest too. The descent happens LAST: the
    # standard flight arrives with exactly the landing fuel aboard, so the
    # landing dv is priced on m1 + land_fuel -- the plan's own fixed point.
    land_fuel = m1 * (math.exp(LOSS_LANDING * low_orbit_speed_ms(tgt) / ue) - 1.0)
    for _ in range(200):
        dv_land = landing_dv_ms(
            low_orbit_speed_ms(tgt), m1 + land_fuel, thrust, surface_gravity_ms2(tgt)
        )
        new_lf = m1 * (math.exp(dv_land / ue) - 1.0)
        if abs(new_lf - land_fuel) < 1e-9:
            land_fuel = new_lf
            break
        land_fuel = new_lf
    dv_land = landing_dv_ms(
        low_orbit_speed_ms(tgt), m1 + land_fuel, thrust, surface_gravity_ms2(tgt)
    )
    # PHYS stage 9: the ascent dv is the honest Meshchersky launch of the
    # stack the plan itself loads. The fixed point must CLOSE: re-deriving
    # the ascent from m1 + the plan's own ticket reproduces the plan's dv.
    dv_asc = ascent_dv_ms(
        low_orbit_speed_ms(dep),
        m1 + plan.fuel_kg,
        ENGINES[DRONE_ENGINE_NAME].thrust_n,
        surface_gravity_ms2(dep),
    )
    total = dv_asc + dv_hoh + dv_land
    expected = m1 * (math.exp(total / ue) - 1.0)
    assert plan.fuel_kg == pytest.approx(expected, rel=1e-9)
    # The exact sequential three-burn sum (telescoping check).
    fc = m1 * (math.exp(dv_land / ue) - 1)
    fb = (m1 + fc) * (math.exp(dv_hoh / ue) - 1)
    fa = (m1 + fc + fb) * (math.exp(dv_asc / ue) - 1)
    assert plan.fuel_kg == pytest.approx(fa + fb + fc, rel=1e-9)
    assert plan.dv_ascent_kms == pytest.approx(dv_asc / 1000.0, rel=1e-3)
    assert plan.dv_landing_kms == pytest.approx(dv_land / 1000.0, rel=1e-3)
    assert plan.dv_transfer_kms == pytest.approx(dv_hoh / 1000.0, rel=1e-3)


def test_drone_hop_budget_fits_the_tank_in_sol() -> None:
    """An unloaded drone affords a CLOSE-pair hop; a loaded one does not.

    Honest physics, not a tuning dial: propellant scales with the residual
    mass, so a drone with a full bay (18 t residual) needs ~30.9 t for the
    seed-100 p1->p2 hop and its 24 t tank cannot carry it. The craft must fly
    LIGHT (unload at the base first) — the G0 loop and the bot dispatch both
    do. And the DEAREST pairs are simply out of an NTP rover's range: the
    seed-42 pair (33.65 km/s Hohmann) refuses the flight outright.
    """
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    dep = sim.planet("sol-p1")
    tgt = sim.planet("sol-p2")
    unit = sim.spawn_drone("sol-p1")
    unloaded = sim.drone_hop_plan(dep, tgt, unit)
    assert unloaded is not None
    assert unloaded.fuel_kg <= DRONE_FUEL_CAP_KG, (
        "a close-pair hop must stay flyable for an unloaded NTP drone"
    )
    unit.cargo["ore"] = 12_000.0  # full bay
    loaded = sim.drone_hop_plan(dep, tgt, unit)
    assert loaded is not None
    assert loaded.fuel_kg > DRONE_FUEL_CAP_KG, (
        "a loaded hop must be honestly out of tank range"
    )
    # The realism consequence (PHASE 3-D): the dearest intra-system pair is
    # beyond the honest single-stage NTP range -- the flight refuses.
    far = SimState.create(42)
    far_unit = far.spawn_drone("sol-p1")
    far_unit.fuel_kg = far_unit.fuel_cap_kg
    refusal: dict[str, str] = {}
    assert far.drone_hop_plan(far.planet("sol-p1"), far.planet("sol-p2"),
                              far_unit, refusal) is None
    assert refusal.get("refusal") == "too_heavy_to_lift"


def test_drone_hop_plan_has_window_and_duration() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    plan = sim.drone_hop_plan(
        sim.planet("sol-p1"), sim.planet("sol-p2"), sim.spawn_drone("sol-p1")
    )
    assert plan is not None
    assert plan.wait_ticks >= 0
    # Months, not minutes: the coast dominates (spec: honest calendar time).
    assert plan.duration_days > 30.0


# ---------------- ISRU refuel ----------------
def test_refuel_converts_depot_ore_into_propellant() -> None:
    """V-13 mechanics pin (2026-12-28): the depot plant still converts
    ore 1:1 by MASS -- but every kg now costs the single-sourced 60 kWh
    (PROP_SYNTH_KWH_PER_KG) out of the battery, so a fresh 120 kWh charge
    converts only ~1.5 kg and the tank keeps its honest trickle pace.
    """
    sim = SimState.create(42)
    pid = "sol-p1"
    unit = sim.spawn_drone(pid)
    _seed_depot(sim, pid, 30_000.0)
    surface = sim.get_surface(pid)
    battery0 = unit.energy_kwh
    # A bounded run of plant ticks: whatever the trickle converts must
    # balance to the kilogram on both ledgers.
    for _ in range(100):
        sim.step(1, extra_active_planet=pid)
    converted = unit.fuel_kg
    assert converted > 0.0
    # the honest magnitude: 100 ticks buy at most the battery's usable
    # charge plus the ticks' solar input, priced at 60 kWh/kg -- NEVER
    # the old 0.02 kWh/kg firehose (which bought 4,000 kg in 100 ticks)
    assert converted * DRONE_REFUEL_KWH_PER_KG <= (
        (battery0 - REFUEL_RESERVE_KWH) + 100 * 0.25
    )
    assert converted < 5.0  # the trickle is the honest physics now
    # 1:1 conversion: the depot lost exactly what the tank gained.
    assert surface.stored_kg["ore"] == pytest.approx(
        30_000.0 - converted, rel=1e-3
    )
    # the battery honestly paid: it sits at/below its usable floor once
    # the big first batch landed (plus whatever sun recharged meanwhile)
    assert unit.energy_kwh <= battery0


def test_refuel_full_tank_needs_the_ship_line_now() -> None:
    """The honest FLEET consequence (V-13): a 24 t tank is 1.44 GWh of
    electrolysis+liquefaction -- ~15 rover-years of solo solar. Pin the
    scale so nobody quietly restores the 0.02 kWh/kg firehose; the
    fleet's honest answer is the SHIP's line (deploy grant, recall
    pump-back), which is why the flight tests endow tanks via grants."""
    energy_gwh = DRONE_FUEL_CAP_KG * DRONE_REFUEL_KWH_PER_KG / 1e3
    assert energy_gwh == pytest.approx(1440.0)  # 24,000 kg x 60 kWh/kg
    # the rover's farm: 24 m2 x eta 0.40 x 1361 W/m2 ~= 13.1 kW
    years_solo = (
        DRONE_FUEL_CAP_KG * DRONE_REFUEL_KWH_PER_KG / (13.1 * 24.0 * 365.25)
    )
    assert years_solo > 10.0  # honest: over a DECADE solo


def test_refuel_refuses_off_base_full_tank_and_empty_depot() -> None:
    from vnp_sim.units.actions import Refuel

    sim = SimState.create(42)
    pid = "sol-p1"
    surface = sim.get_surface(pid)
    unit = sim.spawn_drone(pid)
    # Not at the base (spawn places the drone ON the landing site).
    unit.x, unit.y = 0, 0
    ok = surface._start_action(unit, Refuel(), [])
    assert not ok and unit.last_result == "not_at_base"
    # Empty depot.
    unit.x, unit.y = surface.landing_site
    ok = surface._start_action(unit, Refuel(), [])
    assert not ok and unit.last_result == "no_ore"
    # Full tank.
    _seed_depot(sim, pid, 500.0)
    unit.fuel_kg = unit.fuel_cap_kg
    ok = surface._start_action(unit, Refuel(), [])
    assert not ok and unit.last_result == "tank_full"


def test_refuel_keeps_mass_books_balanced() -> None:
    sim = SimState.create(42)
    pid = "sol-p1"
    unit = sim.spawn_drone(pid)
    _seed_depot(sim, pid, 1000.0)
    _tank_full(sim, pid, unit.id)
    surface = sim.get_surface(pid)
    # The seeded 2000 kg entered from outside the ledger; everything the plant
    # converted left through the export ledger, so the residual is the seed.
    assert surface.mass_balance_error == pytest.approx(2000.0, abs=1e-6)


# ---------------- the hop itself ----------------
def test_drone_flies_between_planets_and_keeps_identity() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    _seed_depot(sim, src)
    _tank_full(sim, src, unit.id)
    unit.cargo["ore"] = 25.0
    assert sim.drone_travel_to_planet(src, unit.id, dst) is True
    assert unit.id in sim.drone_flights
    view = sim.drones_in_transit()
    assert len(view) == 1 and view[0]["unit_id"] == unit.id
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=src)
    arrived = sim.get_surface(dst).units[unit.id]
    assert arrived is not None
    assert arrived.cargo["ore"] == pytest.approx(25.0)  # cargo survives the hop
    assert arrived.hops == 1
    assert 0.0 <= arrived.fuel_kg < DRONE_FUEL_CAP_KG  # some propellant burned
    # The origin no longer holds the body; the target does.
    assert unit.id not in sim.get_surface(src).units


def test_drone_departure_and_arrival_events_carry_physics() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    _seed_depot(sim, src)
    _tank_full(sim, src, unit.id)
    sim.drone_travel_to_planet(src, unit.id, dst)
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=src)
    events = sim.drain_events()
    departed = [e for e in events if e["event"] == "DRONE_DEPARTED"]
    arrived = [e for e in events if e["event"] == "DRONE_ARRIVED"]
    imported = [e for e in events if e["event"] == "UNIT_IMPORTED"]
    assert departed and arrived and imported
    d = departed[0]
    assert d["transfer"] == "hohmann"
    assert d["fuel_spent_kg"] > 0 and d["duration_days"] > 30
    assert d["dv_ascent_kms"] > 0 and d["dv_landing_kms"] > 0
    assert arrived[0]["planet_id"] == dst


def test_drone_hop_is_refused_without_fuel_and_reports_numbers() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))  # liftable pair: the fuel refusal is reachable
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)  # dry tank
    assert sim.drone_travel_to_planet(src, unit.id, dst) is False
    assert unit.last_result == "not_enough_fuel"
    failed = [e for e in sim.drain_events() if e["event"] == "ACTION_FAILED"]
    assert failed and failed[0]["reason"] == "not_enough_fuel"
    assert failed[0]["fuel_needed_kg"] > failed[0]["fuel_has_kg"]
    assert unit.id not in sim.drone_flights  # nothing left the surface


def test_drone_hop_refuses_the_dearest_pair_on_existing_tech() -> None:
    """PHASE 3-D honest consequence: a 33.65 km/s Hohmann pair is beyond an
    NTP rover's single-stage range -- the priced pool outweighs the stack it
    must lift, and the flight refuses BEFORE any fuel is spent."""
    sim = SimState.create(42)
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    unit.fuel_kg = unit.fuel_cap_kg
    assert sim.drone_travel_to_planet(src, unit.id, dst) is False
    assert unit.last_result == "too_heavy_to_lift"
    failed = [e for e in sim.drain_events() if e["event"] == "ACTION_FAILED"]
    assert failed and failed[0]["reason"] == "too_heavy_to_lift"
    assert unit.id not in sim.drone_flights


def test_drone_cannot_hop_to_another_star() -> None:
    sim = SimState.create(42)
    unit = sim.spawn_drone("sol-p1")
    unit.fuel_kg = unit.fuel_cap_kg
    assert sim.drone_travel_to_planet("sol-p1", unit.id, "alpha-cen-p1") is False
    assert unit.last_result == "interstellar_unsupported"


def test_drone_hop_refuses_same_planet_and_unknown_target() -> None:
    sim = SimState.create(42)
    unit = sim.spawn_drone("sol-p1")
    assert sim.drone_travel_to_planet("sol-p1", unit.id, "sol-p1") is False
    assert unit.last_result == "already_there"
    assert sim.drone_travel_to_planet("sol-p1", unit.id, "no-such-planet") is False
    assert unit.last_result == "invalid_target"


def test_mass_balance_holds_on_both_surfaces_across_a_round_trip() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    _seed_depot(sim, src)
    _tank_full(sim, src, unit.id)
    assert sim.drone_travel_to_planet(src, unit.id, dst)
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=src)
    _seed_depot(sim, dst)
    unit = sim.get_surface(dst).units[unit.id]
    unit.energy_kwh = BATTERY_KWH
    unit.x, unit.y = sim.get_surface(dst).landing_site  # park at the depot
    _tank_full(sim, dst, unit.id)
    assert sim.drone_travel_to_planet(dst, unit.id, src)
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=dst)
    seeded = 2 * 30_000.0  # _seed_depot gifts ore + silicates, 30 t each
    assert sim.get_surface(src).mass_balance_error == pytest.approx(seeded, abs=1e-6)
    assert sim.get_surface(dst).mass_balance_error == pytest.approx(seeded, abs=1e-6)


# ---------------- ship-rover pairing across a dispatch ----------------
def _landed_ship_with_rover(sim: SimState, ship_id: str) -> str:
    """Land a MANUAL ship (no pilot) and refuel its rover from the depot."""
    ship = sim.ships[ship_id]
    planet = ship.planet_id
    assert sim.deploy(ship_id) is True
    assert ship.state == "LANDED"
    _seed_depot(sim, planet)
    rover_id = rover_unit_id(ship_id)
    rover = sim.get_surface(planet).units[rover_id]
    rover.energy_kwh = BATTERY_KWH
    _tank_full(sim, planet, rover_id)
    return planet


def test_rover_dispatch_updates_pairing_and_reunion() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    sim.spawn_ship("probe-77", "sol", "sol-p1", is_bot=False)
    src = _landed_ship_with_rover(sim, "probe-77")
    rover_id = rover_unit_id("probe-77")
    ship = sim.ships["probe-77"]
    # family-agnostic mechanics (the bus hop): earned pulse drive
    ship.engine_name = "nuclear-pulse"
    assert ship.rover_planet_id == src
    assert sim.drone_travel_to_planet(src, rover_id, "sol-p2") is True
    assert ship.rover_planet_id == "sol-p2"  # the pairing follows the rover
    # Recall where the rover is NOT: the bus ascends alone, the rover stays.
    assert sim.recall("probe-77") is True
    assert ship.state == "ORBITING"
    assert ship.rover_available is True  # the craft is alive, just away
    assert ship.rover_planet_id == "sol-p2"
    events = sim.drain_events()
    assert any(e["event"] == "ROVER_DISPATCHED" for e in events)
    assert any(e["event"] == "ROVER_AWAY" for e in events)
    assert not any(e["event"] == "ROVER_LOST" for e in events)
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=src)
    # The ship flies to the rover and reunites: deploy lands, rover continues.
    assert sim.travel_to_planet("probe-77", "sol-p2") is True
    while ship.state == "TRANSIT":
        sim.step(5000)
    assert sim.deploy("probe-77") is True
    assert "ROVER_REDEPLOYED" in [e["event"] for e in sim.drain_events()]
    assert ship.rover_planet_id == "sol-p2"
    ship.set_tanks(ship.fuel_cap_kg)  # test setup: the ascent reserve
    assert sim.recall("probe-77") is True  # boards its own rover again
    assert ship.rover_planet_id == ""


def test_ship_lands_without_rover_when_it_is_away() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    sim.spawn_ship("probe-88", "sol", "sol-p2", is_bot=False)
    src = _landed_ship_with_rover(sim, "probe-88")
    rover_id = rover_unit_id("probe-88")
    # Dispatch the rover FIRST (it is still on the surface), then recall.
    assert sim.drone_travel_to_planet(src, rover_id, "sol-p1") is True
    assert sim.recall("probe-88") is True  # the bus ascends without the rover
    assert sim.ships["probe-88"].state == "ORBITING"
    ship = sim.ships["probe-88"]
    assert sim.deploy("probe-88") is True  # the bus lands alone
    events = sim.drain_events()
    assert any(e["event"] == "ROVER_AWAY" for e in events)
    assert rover_id not in sim.get_surface("sol-p2").units  # nothing spawned here
    assert ship.rover_planet_id == "sol-p1"  # the rover still works there


# ---------------- determinism ----------------
def test_drone_cycle_is_deterministic_given_the_same_seed() -> None:

    def run(seed: int) -> tuple[str, float]:
        sim = SimState.create(seed)
        _light_worlds(sim, ("sol-p1", "sol-p2"))
        src, dst = "sol-p1", "sol-p2"
        unit = sim.spawn_drone(src)
        _seed_depot(sim, src)
        _tank_full(sim, src, unit.id)
        sim.drone_travel_to_planet(src, unit.id, dst)
        while sim.drone_flights:
            sim.step(5000, extra_active_planet=src)
        fingerprint = sim.get_surface(dst).truth_fingerprint()
        fuel = sim.get_surface(dst).units[unit.id].fuel_kg
        return fingerprint, fuel

    fp1, fuel1 = run(_HOP_SEED)
    fp2, fuel2 = run(_HOP_SEED)
    assert fp1 == fp2
    assert fuel1 == pytest.approx(fuel2)


def test_standalone_drone_ids_are_globally_unique() -> None:
    sim = SimState.create(42)
    a = sim.spawn_drone("sol-p1")
    b = sim.spawn_drone("sol-p2")
    assert a.id != b.id
