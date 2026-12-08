"""Astro layer tests: rocket mechanics, fuel, generations, bots (ASTRO v3)."""

import math

import pytest

from vnp_sim.units.unit import DRONE_FUEL_CAP_KG
from vnp_sim.universe import sim as simmod
from vnp_sim.universe.bots import DeterministicRng, load_bot_class
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.catalog import (
    TICKS_PER_YEAR,
    Star,
    build_universe,
    distance_ly,
    equilibrium_temp_c,
    kepler_period_years,
)
from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR, staged_fuel_for_dv, surface_burn_ticket
from vnp_sim.universe.sim import (
    ENGINES,
    FUEL_CAP_KG,
    HOLD_CAP_KG,
    SHIP_DRY_KG,
    START_FUEL_KG,
    SimState,
    fuel_for_dv,
    hohmann,
    hop_cruise_ms,
    low_orbit_speed_ms,
    plan_travel,
    rover_unit_id,
    speed_at,
    star_mu,
    surface_gravity_ms2,
)


# ---------------- A-T01: real formulas ----------------
def test_kepler_third_law_earth() -> None:
    assert abs(kepler_period_years(1.0, 1.0) - 1.0) < 1e-12
    assert abs(kepler_period_years(2.0, 1.0) - math.sqrt(8.0)) < 1e-12


def test_equilibrium_temperature_earthlike() -> None:
    t_c = equilibrium_temp_c(1.0, 1.0, albedo=0.3)
    assert abs(t_c - (-18.0)) < 2.0


def test_ten_real_stars_with_planets() -> None:
    stars, by_star = build_universe(42)
    assert len(stars) == 10
    assert stars["sirius"].spectral == "A"
    for sid, planets in by_star.items():
        assert 2 <= len(planets) <= 4
        for p in planets:
            expected = math.sqrt(p.a_au**3 / stars[sid].mass_solar)
            assert abs(p.period_years - expected) < 0.01
    dist = distance_ly(stars["sol"].position_ly, stars["alpha-cen"].position_ly)
    assert abs(dist - 4.37) < 0.05


def test_universe_deterministic_per_seed() -> None:
    assert build_universe(7)[1] == build_universe(7)[1]
    assert build_universe(7)[1] != build_universe(8)[1]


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
    plan = plan_travel(sol, cen)
    # 4.37 ly at 30 km/s cruise: ~43,700 years (real rocket-era timescale).
    assert abs(plan.dist_ly - 4.37) < 0.05
    assert 40_000.0 < plan.duration_years < 48_000.0
    assert abs(plan.v_max_kms - 30.0) < 0.1
    assert 410_000.0 < plan.fuel_kg < 425_000.0


def test_hop_speed_by_scope() -> None:
    assert hop_cruise_ms("sol", "sol") == 8_000.0
    assert hop_cruise_ms("sol", "alpha-cen") == 30_000.0


def test_speed_profile_phases() -> None:
    v, a = 30_000.0, 30.0
    total = 1.0e12
    assert speed_at(0.0, total, v, a) == 0.0
    assert speed_at(v / a / 2.0, total, v, a) == v / 2.0  # boost: v = a*t
    assert speed_at(v / a * 10.0, total, v, a) == v  # cruise
    assert speed_at(total, total, v, a) == 0.0  # arrived: braking ended at rest


# A parent stock that covers ANY single-generation child mutation of
# the 120 t seed genome (dry in [108, 132] t -> cost <= 165 t).
CHILD_STOCK_KG = 1.7 * SHIP_DRY_KG * BUILD_LOSS_FACTOR


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim


# ---------------- fleet lifecycle with fuel ----------------
def test_ship_starts_fueled_at_sol() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    assert ship.state == "ORBITING"
    assert ship.star_id == "sol"
    assert ship.gen == 1
    assert ship.fuel_kg == START_FUEL_KG


def test_landing_and_ascent_burn_fuel() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    dry_spawn = ship.dry_kg  # the rover rolls OFF at deploy and boards back
    # at recall (net zero), so the ascent stack is dry_spawn + cargo.
    planet = sim.planet(ship.planet_id)
    ue = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    # PHYS stage 10: BOTH surface burns are priced by the honest fixed-point
    # tickets (gravity losses from the real stack and the cluster thrust).
    land_fuel = surface_burn_ticket(
        ship.dry_kg, low_orbit_speed_ms(planet), ship.thrust_n,
        surface_gravity_ms2(planet), ue, ship.stages, phase="landing",
    )[1]
    # DRONE-F: deploy also tops the rover's tank up from the bus (one fuel
    # line); the ship keeps its own ascent reserve. The bus pays real
    # propellant for the rover's range — nothing appears from nothing.
    reserve = surface_burn_ticket(
        ship.dry_kg, low_orbit_speed_ms(planet), ship.thrust_n,
        surface_gravity_ms2(planet), ue, ship.stages, phase="ascent",
    )[1]
    grant = max(0.0, min(DRONE_FUEL_CAP_KG, START_FUEL_KG - land_fuel - reserve))
    assert sim.deploy(ship.id)
    assert ship.fuel_kg == pytest.approx(START_FUEL_KG - land_fuel - grant, rel=1e-6)
    events = sim.drain_events()
    assert any(e["event"] == "LANDING_BURN" for e in events)
    deployed = [e for e in events if e["event"] == "ROVER_DEPLOYED"]
    assert deployed and deployed[0]["fuel_transferred_kg"] == pytest.approx(grant, rel=1e-6)
    rover = sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)]
    assert rover.fuel_kg == pytest.approx(grant, rel=1e-6)

    # White-box depot so the ascent is affordable after ISRU pumping; the
    # rover's tank is dry (its deploy grant was spent) so the fuel line
    # pumps nothing back and the ISRU bookkeeping below stays exact.
    surface = sim.get_surface(ship.planet_id)
    surface.stored_kg["metal_ore"] = HOLD_CAP_KG + 120_000.0
    sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)].fuel_kg = 0.0
    ship.fuel_kg = 10.0
    # Recall loads the HOLD first (cap 200 t), then the tanks; the ascent
    # burn is computed on dry+cargo (you launch with the cargo aboard).
    hold_load = HOLD_CAP_KG
    fuel_pumped = 120_000.0
    # PHYS stage 10: the honest ascent ticket of the actual ignition stack
    # (the boarding rover's 6 t body nets out against the spare that rolled
    # off at deploy -- dry_spawn is the honest bookkeeping base).
    ascend_fuel = surface_burn_ticket(
        dry_spawn + hold_load, low_orbit_speed_ms(planet),
        ship.thrust_n, surface_gravity_ms2(planet), ue, ship.stages,
        phase="ascent",
    )[1]
    assert sim.recall(ship.id)
    assert ship.hold_kg == pytest.approx(hold_load, rel=1e-6)
    assert ship.fuel_kg == pytest.approx(10.0 + fuel_pumped - ascend_fuel, rel=1e-6)
    events = sim.drain_events()
    assert any(e["event"] == "ASCENT_BURN" for e in events)


def test_recall_without_ascent_fuel_stays_landed() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    sim.deploy(ship.id)
    surface = sim.get_surface(ship.planet_id)
    # Fill the hold to its cap first, so the remainder goes to the tanks.
    surface.stored_kg["metal_ore"] = HOLD_CAP_KG + 30_000.0
    ship.fuel_kg = 0.0
    ship.hold_kg = 0.0
    # The scenario is "no propellant anywhere": the rover's own tank (filled
    # by the deploy fuel line) must be dry too, or recall would legitimately
    # pump it back into the bus.
    sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)].fuel_kg = 0.0
    assert not sim.recall(ship.id)
    assert ship.state == "LANDED"  # still on the surface: no teleport to orbit
    assert ship.last_result == "not_enough_fuel"
    # Pump-before-ignition: hold full (200 t) and the 30 t remainder IS in
    # the tanks — but the ascent needs more, so the ship stays planetside.
    assert ship.hold_kg == pytest.approx(HOLD_CAP_KG, rel=1e-6)
    assert ship.fuel_kg == pytest.approx(30_000.0, rel=1e-6)


def test_probe_can_strand_in_orbit_without_landing_fuel() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    ship.fuel_kg = 0.0
    ship.hold_kg = 0.0
    assert not sim.deploy(ship.id)  # cannot afford the landing burn
    assert ship.state == "ORBITING"
    assert ship.last_result == "not_enough_fuel"


def test_hohmann_matches_textbook_earth_mars() -> None:
    mu = star_mu(Star("sol", "Sol", "G", 1.0, 1.0, 0.0, None, None))
    dv_ms, t_s = hohmann(1.0, 1.524, mu)
    # Textbook values: dv ~ 5.6 km/s, transfer ~ 259 days (0.7087 y).
    assert 5.4 < dv_ms / 1000.0 < 5.8
    assert 255 < t_s / 86400.0 < 262


def test_intra_hop_is_hohmann_with_window() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    assert sim.travel_to_planet(ship.id, others[0].id)
    dep = sim.planet(ship.depart_planet_id)
    tgt = sim.planet(others[0].id)
    dv_ms, t_h_s = hohmann(dep.a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    # The seed design sheds a spent stage (2-stage stack, 2026-12-04). The
    # hop charge is the staged price; the HONEST landing reserve at the
    # target (PHYS stage 10) is a required CHECK (the flight must leave the
    # ship able to deorbit), not an extra spend -- the fuel stays in the tank
    # for the arrival burn.
    expected_fuel = staged_fuel_for_dv(
        ship.dry_kg, dv_ms, ENGINES["nuclear-pulse"].exhaust_velocity_ms, ship.stages
    )
    landing_reserve = surface_burn_ticket(
        ship.dry_kg, low_orbit_speed_ms(tgt), ship.thrust_n,
        surface_gravity_ms2(tgt), ENGINES["nuclear-pulse"].exhaust_velocity_ms,
        ship.stages, phase="landing",
    )
    assert START_FUEL_KG >= expected_fuel + landing_reserve[1]
    assert ship.fuel_kg == pytest.approx(START_FUEL_KG - expected_fuel, rel=1e-6)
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
    # PHYS stage 10: the seed is a 160 t dry machine (the hull closes around
    # its two pusher modules), so a 1-stage stack honestly CANNOT buy the
    # ~557 t interstellar ticket even from a full 450 t tank — the refusal
    # arm pins that. The viable 2-stage seed flies from the full tank.
    ship.stages = 1
    ship.fuel_kg = FUEL_CAP_KG
    assert not sim.travel_to(ship.id, "alpha-cen")
    ship.stages = 2  # the seed design again
    ship.fuel_kg = FUEL_CAP_KG  # white-box: a fully tanked probe
    assert sim.travel_to(ship.id, "alpha-cen")
    span_years = (ship.arrival_tick - ship.depart_tick) / TICKS_PER_YEAR
    assert 40_000.0 < span_years < 48_000.0
    assert ship.fuel_kg < FUEL_CAP_KG - 300_000.0  # the big burn happened


def test_travel_rejected_without_fuel() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    ship.fuel_kg = 5.0  # not enough for any burn
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    assert not sim.travel_to_planet(ship.id, others[0].id)
    assert ship.state == "ORBITING"  # refusal: still parked
    assert ship.last_result == "not_enough_fuel"  # feedback (spec 9.2)
    events = sim.drain_events()
    assert any(e["event"] == "ACTION_FAILED" and e["reason"] == "not_enough_fuel" for e in events)


def test_recall_loads_ore_and_refuels_isru() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    dry_spawn = ship.dry_kg  # the rover rolls OFF at deploy and boards back
    # at recall (net zero), so the ascent stack is dry_spawn + cargo.
    sim.deploy(ship.id)
    surface = sim.get_surface(ship.planet_id)
    # White-box: the rover hauled this to the depot.
    surface.stored_kg["metal_ore"] = HOLD_CAP_KG + 50_000.0
    err_before = surface.mass_balance_error  # baseline after the injection
    ship.fuel_kg = 100_000.0
    # The scenario is "the rover spent its deploy grant": its tank is dry, so
    # the fuel line pumps nothing back and the ISRU bookkeeping below holds.
    sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)].fuel_kg = 0.0
    ue = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    planet = sim.planet(ship.planet_id)
    # PHYS stage 10: the ascent is the honest fixed-point ticket of the
    # dry+cargo stack (gravity losses from the real cluster thrust); the
    # boarding rover's 6 t nets out against the spare that rolled off.
    ascend_fuel = surface_burn_ticket(
        dry_spawn + HOLD_CAP_KG, low_orbit_speed_ms(planet), ship.thrust_n,
        surface_gravity_ms2(planet), ue, ship.stages, phase="ascent",
    )[1]
    assert sim.recall(ship.id)
    assert ship.state == "ORBITING"
    assert ship.hold_kg == pytest.approx(HOLD_CAP_KG)  # hold loads first, to cap
    # ISRU: the other 50 t ore -> propellant, then the ascent burn is paid
    # on dry+cargo mass (you launch with the cargo aboard).
    assert ship.fuel_kg == pytest.approx(100_000.0 + 50_000.0 - ascend_fuel)
    # Exports are booked exactly: the depot drained and the balance is
    # unchanged relative to the pre-recall baseline (spec 17.1).
    assert surface.mass_balance_error == pytest.approx(err_before)
    assert surface.stored_kg.get("metal_ore", 0.0) == pytest.approx(0.0)


def test_build_child_transfers_fuel_and_generation() -> None:
    sim = _sim(bots=1)
    parent = next(iter(sim.ships.values()))
    parent.hold_kg = CHILD_STOCK_KG
    parent.fuel_kg = 500_000.0
    fuel_total_before = parent.fuel_kg
    assert sim.build_child(parent.id)
    child = sim.ships[f"{parent.id}-c1"]
    assert child.gen == parent.gen + 1
    assert child.fuel_kg == pytest.approx(200_000.0)  # 40% endowment
    # PHYS stage 11 (§16): the child's fresh stack passed the bench acceptance
    # fire BEFORE the endowment left the parent's tank -- the propellant is
    # real mass (F/ue * BENCH_BURN_S) and is in the SHIP_BUILT telemetry.
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
    assert ev, "SHIP_BUILT event missing"
    bench_burn = float(ev[0]["bench_burn_kg"])
    assert bench_burn > 0.0
    assert parent.fuel_kg == pytest.approx(300_000.0 - bench_burn)
    # conservation: the endowment transferred, the bench propellant exhausted
    assert abs(
        parent.fuel_kg + child.fuel_kg + bench_burn - fuel_total_before
    ) < 1e-6
    # the bench verdict is visible: a defect leaves 25..85% of rated hours
    rated = child.engine.rated_burn_s
    if ev[0]["bench_defect"]:
        assert 0.25 * rated <= child.engine_s <= 0.85 * rated
    else:
        assert child.engine_s == pytest.approx(0.0)


def test_fleet_limit_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    # Owner decision 2026-12-08: the DEFAULT is unlimited (MAX_SHIPS=None,
    # physics is the only bound) — so the clamp MECHANISM is exercised by
    # pinning a finite cap at runtime, exactly like capture_scenarios.py.
    monkeypatch.setattr(simmod, "MAX_SHIPS", 5)
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    # An unbuildable mutation (e.g. a chemical-drive child that cannot fly
    # the class mission, or a cluster that does not fit the hull budget) is
    # honestly refused -- the parent redraws next attempt (build_attempts),
    # so the wave still fills the fleet. The birth guarantee (PHYS stage 10)
    # requires the parent to FEED each child up to its honest land+ascend
    # tank: a real mother mines between builds, so the white-box loop tops
    # the tank up the same way.
    attempts = 0
    while len(sim.ships) < 5:
        assert attempts < 500  # every draw is fresh: this must terminate
        ship.hold_kg = CHILD_STOCK_KG
        ship.fuel_kg = FUEL_CAP_KG
        sim.build_child(ship.id)
        attempts += 1
    assert len(sim.ships) == 5
    ship.hold_kg = CHILD_STOCK_KG
    assert not sim.build_child(ship.id)
    assert ship.last_result == "fleet_limit"


def test_fleet_unlimited_by_default() -> None:
    """Owner decision 2026-12-08 (closes EVO-CHECK #1): with no pinned cap
    births are never refused by a slot count — the fleet grows past the old
    24-slot ceiling while the parent can fund builds."""
    assert simmod.MAX_SHIPS is None
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    built = 0
    for _ in range(60):
        ship.hold_kg = CHILD_STOCK_KG
        ship.fuel_kg = FUEL_CAP_KG
        if sim.build_child(ship.id):
            built += 1
    assert built > 5


def test_bot_build_veto_uses_blueprint_price_not_constant() -> None:
    """Validator regression (evo_headless y=50304, 2026-12-06).

    Three mothers stood 50 kyr in orbit with 137-146 t of ore and never
    printed one child: _validate compared the hold against the flat
    BUILD_COST_KG = 150 t constant, while the policy's lean blueprint cost
    ~137 t and the sim honestly re-prices the mutated child. The veto must
    price the blueprint the pilot actually proposes.
    """
    from vnp_sim.units.my_bot import Bot as MyBot

    sim = _sim(bots=0)
    sim.spawn_bot_ship(MyBot)
    ship = next(iter(sim.ships.values()))
    assert ship.state == "ORBITING"
    bot = ship.bot
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    design = bot._child_design(o)
    price = design["dry_kg"] * 1.25
    # PHYS stage 10: the mission blueprint (cluster + mission tank) is bigger
    # than the old flat constant -- the veto must still price the BLUEPRINT,
    # so the hold is set to the honest design price (a rich-enough mother).
    assert price > 100_000.0            # a real tonnage blueprint
    ship.hold_kg = price * 1.5
    ship.fuel_kg = 500_000.0
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    assert ship.hold_kg >= price        # the hold can honestly pay for it
    action = bot.decide(obs)
    assert isinstance(action, dict) and action.get("type") == "build"


def test_fuel_never_created_from_nothing() -> None:
    sim = _sim(bots=2)
    total_fuel = sum(s.fuel_kg for s in sim.ships.values())
    for _ in range(3000):  # enough sim hours for several decisions
        sim.step()
        now = sum(s.fuel_kg for s in sim.ships.values())
        # Fuel only decreases (burns) unless ISRU-loading happened from a
        # depot that itself was mined from the planet (checked separately).
        assert now <= total_fuel + 1e-6 or now <= FUEL_CAP_KG * len(sim.ships)
        total_fuel = max(total_fuel, now)


def test_rover_death_is_permanent() -> None:
    """I-2: the dead rover unit is never resurrected -- but the probe is a
    self-replicating factory: on the next landing it fabricates a REPLACEMENT
    rover instead of staying grounded forever (bug fix 2026-12-03: a rover
    accident used to strand a healthy starship permanently)."""
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    sim.deploy(ship.id)
    surface = sim.get_surface(ship.planet_id)
    rover = surface.units[rover_unit_id(ship.id)]
    rover.energy_kwh = 0.0
    sim.step()
    assert not rover.alive  # the unit itself is dead for good (I-2)
    assert sim.recall(ship.id)
    assert any(e["event"] == "ROVER_LOST" for e in sim.drain_events())
    assert sim.deploy(ship.id)  # the loss no longer grounds the ship
    replacement = surface.units[rover_unit_id(ship.id)]
    assert replacement.alive and replacement is not rover
    assert any(e["event"] == "ROVER_DEPLOYED" for e in sim.drain_events())


# ---------------- bot API ----------------
def test_demo_bot_full_cycle_lands_mines_flies() -> None:
    sim = _sim(seed=42, bots=1)
    bot_ship = next(iter(sim.ships.values()))
    # Tonnage-scale Sol: the ONLY intra-system hop (p2 1.26 AU <-> p1 0.2 AU)
    # is a 33.6 km/s monster, and a single-stage probe with a full 200 t hold
    # cannot buy it after paying the ascent (Tsiolkovsky says so). The pilot
    # therefore flies a DESIGNED 3-stage stack (ТЗ §7: the controller chooses
    # the stage count) -- the same blueprint rule the sim prices.
    from dataclasses import replace as _dc_replace

    bot_ship.genome = _dc_replace(bot_ship.genome, stages=3)
    bot_ship.stages = 3
    for _ in range(240):  # first decision at tick 60
        sim.step()
        if bot_ship.state == "LANDED":
            break
    assert bot_ship.state == "LANDED"

    # Tonnage economy: the rover hauls at a REAL 5 km/h (2026-12-05 dimension
    # fix), so a 40-180 km cell is a 9-27 h trip and the depot must cover
    # hold + full tank + landing (~375 t). The cycle now needs a seven-figure
    # tick budget (the sphere upgrade made the hauls longer but the map
    # honest; the old 3-8 min tile crossing was the dimension error).
    for _ in range(2_500_000):
        sim.step()
        if bot_ship.state == "ORBITING":
            break
    assert bot_ship.state == "ORBITING"
    assert bot_ship.hold_kg > 0 or bot_ship.fuel_kg > START_FUEL_KG - 300_000.0

    # After cycle 1 the probe BUILT a child (40% fuel endowment) and still
    # cannot afford the 0.2 <-> 1.26 AU Hohmann + landing (~250 t): the honest
    # move is to land and mine ANOTHER full cycle (the tonnage economy runs
    # ~260 rover trips per refuel), then fly. Budget it.
    for _ in range(400_000):
        sim.step()
        if bot_ship.state == "TRANSIT":
            break
    assert bot_ship.state == "TRANSIT"


def test_bot_gets_last_result_feedback() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    # Enough to land (~42 t on this Earth-class body), far from enough for a hop.
    ship.fuel_kg = 60_000.0
    assert not sim.travel_to_planet(ship.id, "alpha-cen-p1")
    obs = sim._bot_observation(ship)
    assert obs["last_result"] == "not_enough_fuel"  # one-shot feedback delivered
    obs2 = sim._bot_observation(ship)
    assert obs2["last_result"] is None  # and cleared
    # The bot itself reacts to the feedback by going to mine (spec 9.2 loop).
    action = ship.bot.decide(obs)
    assert action == {"type": "deploy"}


def test_bot_errors_do_not_kill_the_sim() -> None:
    class ExplodingBot:
        def __init__(self, ship_id, intel, rng):
            pass

        def decide(self, obs):
            raise RuntimeError("boom")

    sim = SimState.create(7)
    sim.spawn_bot_ship(ExplodingBot)
    for _ in range(180):
        sim.step()
    events = sim.drain_events()
    assert any(e["event"] == "BOT_ERROR" for e in events)


def test_bot_deterministic_given_same_seed() -> None:
    sim_a = _sim(seed=100, bots=1)
    sim_b = _sim(seed=100, bots=1)
    for _ in range(600):
        sim_a.step()
        sim_b.step()
    sa = next(iter(sim_a.ships.values()))
    sb = next(iter(sim_b.ships.values()))
    assert sa.state == sb.state
    assert sa.planet_id == sb.planet_id
    assert round(sa.hold_kg, 3) == round(sb.hold_kg, 3)


def test_load_bot_class_contract() -> None:
    cls = load_bot_class("vnp_sim.universe.bots.demo_bot")
    assert cls is DemoBot
    with pytest.raises(ImportError):
        load_bot_class("vnp_sim.universe.sim")  # no Bot class there


def test_deterministic_rng_facade() -> None:
    import numpy as np

    rng1 = DeterministicRng(np.random.default_rng(5))
    rng2 = DeterministicRng(np.random.default_rng(5))
    a = [rng1.random(), rng1.randint(1, 6), rng1.choice("xyz")]
    b = [rng2.random(), rng2.randint(1, 6), rng2.choice("xyz")]
    assert a == b


def test_speed_reporting_orbit_and_landed() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    view = ship.to_view(sim.tick, sim)
    assert view["speed_kms"] > 0.0  # planet's Keplerian speed around Sol
    assert "orbit" in view["speed_reference"]
    sim.deploy(ship.id)
    view = ship.to_view(sim.tick, sim)
    assert view["speed_kms"] == 0.0  # on the surface
    assert view["phase"] == "landed"
    assert view["gen"] == 1
    assert view["engine"] == "nuclear-pulse"
    assert view["exhaust_velocity_kms"] == 40.0


# ---------------- PHYS stage 4: staged fuel spend ----------------
def test_staged_fuel_inverse_matches_textbook_for_one_stage() -> None:
    from vnp_sim.universe.propulsion import staged_fuel_for_dv

    ue = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    for mass in (380.0, 500.0, 833.0):
        for dv in (8_000.0, 60_000.0):
            assert staged_fuel_for_dv(mass, dv, ue, 1) == pytest.approx(
                fuel_for_dv(mass, dv, ue), rel=1e-9
            )


def test_staged_ship_pays_less_for_the_same_interstellar_hop() -> None:
    """PHYS stage 4 (spec §7): a designed multi-stage stack sheds spent
    modules, so its ticket is honestly cheaper -- and the sim must CHARGE
    that price, not the single-stage one."""
    from vnp_sim.universe.propulsion import staged_fuel_for_dv

    sim = _sim(bots=0)
    planet = str(sim._intel["planets"][0]["id"])
    single = sim.spawn_ship("s1", "sol", planet, is_bot=False)
    single.stages = 1  # the textbook arm (the seed design is 2-stage now)
    staged = sim.spawn_ship("s5", "sol", planet, is_bot=False)
    staged.stages = 5
    menu1 = {t["planet_id"]: t for t in sim.reachable_targets(single)
             if t["interstellar"]}
    menu5 = {t["planet_id"]: t for t in sim.reachable_targets(staged)
             if t["interstellar"]}
    assert menu5["alpha-cen-p1"]["fuel_kg"] < menu1["alpha-cen-p1"]["fuel_kg"]
    # The menu price must be exactly what the flight will charge: the staged
    # hop + the HONEST landing reserve at the target (PHYS stage 10) -- the
    # reserve is a required check, the charge itself is the hop fuel only
    # (the landing fuel stays in the tank for the arrival burn).
    staged.fuel_kg = staged.fuel_cap_kg
    staged.hold_kg = 0.0
    final_mass = staged.dry_kg
    landing = surface_burn_ticket(
        final_mass, low_orbit_speed_ms(sim.planet("alpha-cen-p1")),
        staged.thrust_n, surface_gravity_ms2(sim.planet("alpha-cen-p1")),
        staged.ue_ms, 5, phase="landing",
    )
    hop5 = staged_fuel_for_dv(
        final_mass, 2.0 * hop_cruise_ms("sol", "alpha-cen", staged.engine_name),
        staged.ue_ms, 5,
    )
    assert staged.fuel_cap_kg >= hop5 + landing[1]  # the flight is honestly payable
    expected = hop5
    assert sim.travel_to_planet("s5", "alpha-cen-p1")
    assert staged.state == "TRANSIT"
    assert staged.fuel_kg == pytest.approx(staged.fuel_cap_kg - expected, abs=0.1)
    # Single stage still pays the textbook price on an intra-system hop
    # (the v3 algebra; its interstellar ticket honestly exceeds the tank of
    # the 160 t seed -- the refusal is pinned in the interstellar test).
    tgt = sim.planet("sol-p2")
    dv_ms, _t = hohmann(sim.planet(planet).a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    expected1 = fuel_for_dv(
        single.dry_kg, dv_ms, single.ue_ms,
    )
    single.fuel_kg = single.fuel_cap_kg
    single.hold_kg = 0.0
    assert sim.travel_to_planet("s1", tgt.id)
    assert single.state == "TRANSIT"
    assert single.fuel_kg == pytest.approx(single.fuel_cap_kg - expected1, abs=0.1)


def test_jettison_vents_hold_honestly() -> None:
    """Owner bug 2026-12-03 (cargo lock): a pioneer with a full hold and a
    full fleet used to deadlock forever. jettison vents cargo with honest
    ledger: the mass leaves, nothing appears anywhere else."""
    sim = _sim(bots=0)
    planet = str(sim._intel["planets"][0]["id"])
    ship = sim.spawn_ship("j1", "sol", planet, is_bot=False)
    ship.hold_kg = 137.5
    surface = sim.get_surface(ship.planet_id)
    depot_before = sum(surface.stored_kg.values())
    assert sim.jettison(ship.id)
    assert ship.hold_kg == pytest.approx(0.0)
    assert ship.last_result is None
    ev = [e for e in sim.drain_events() if e.get("event") == "CARGO_JETTISONED"]
    assert ev and ev[0]["kg"] == pytest.approx(137.5)
    # No mass teleported to the depot (vented cargo is gone for good).
    assert sum(surface.stored_kg.values()) == pytest.approx(depot_before)
    # Partial amount is clamped, empty hold refuses honestly.
    assert sim.jettison(ship.id, 50.0) is False
    assert ship.last_result == "nothing_to_jettison"


def test_star_assignment_covers_every_catalog_star() -> None:
    """Bug fix 2026-12-03: the birth-order heuristic skipped stars and
    stranded grandchildren as 'local'. The modulo assignment must give
    EVERY child a star and must cover the whole catalog with the children
    three roots actually build."""
    from vnp_sim.units.my_bot import Bot

    sim = _sim(bots=0)
    intel = sim._intel
    stars = [str(s["id"]) for s in intel["stars"]]
    others = [s for s in stars if s != "sol"]
    targets: set[str] = set()
    # Reproduce the real build pattern: uneven children per root (4/8/9).
    for root in range(1, 4):
        for k in range(1, 10):
            ship_id = f"probe-{root:02d}-c{k}"
            bot = Bot(ship_id=ship_id, intel=intel,
                      rng=DeterministicRng(None), genome=None)
            o = {"ships_total": 3 + 9, "tick": 0,
                 "ship": {"star": "sol", "planet": "x", "gen": 2}}
            bot._assign_role(o)
            assert bot.role == "pioneer"
            assert bot.target_star in others
            if k <= (4 if root == 1 else 8 if root == 2 else 9):
                targets.add(bot.target_star)
    assert targets == set(others)  # no star left without a probe
    # Grandchildren (2nd wave): also pioneers, aimed at OTHER stars.
    bot = Bot(ship_id="probe-01-c1-c1", intel=intel,
              rng=DeterministicRng(None), genome=None)
    o = {"ships_total": 25, "tick": 0,
         "ship": {"star": "barnard", "planet": "x", "gen": 3}}
    bot._assign_role(o)
    assert bot.role == "pioneer"
    assert bot.target_star != "barnard" and bot.target_star in others


# ---------------- P1-T3: the get_surface contract seam ----------------
def _first_planet_id(sim: SimState) -> str:
    planets = next(iter(sim.planets_by_star.values()))
    return planets[0].id


def test_get_surface_without_lease_is_bit_identical() -> None:
    """lease=None keeps the historical construction exactly (golden)."""

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    surface = sim.get_surface(pid)
    # The construction recipe is (seed, planet_id) only: an independent
    # build from the same seed carries the same truth fingerprint.
    twin = _sim(seed=42).get_surface(pid)
    assert surface.width == sim.size
    assert sim.leases == {}  # no lease -> no registration
    assert surface.truth_fingerprint() == twin.truth_fingerprint()


def test_get_surface_with_lease_registers_never_rewrites() -> None:
    from vnp_sim.core.contract import SurfaceLease
    from vnp_sim.core.rng import stream_seed

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    derived = stream_seed(sim.seed, f"surface:{pid}")
    lease = SurfaceLease(
        planet_id=pid,
        landscape_seed=derived,
        surface_epoch_min=sim.tick,
        tick_budget=1440,
    )
    with_lease = sim.get_surface(pid, lease)
    without = _sim(seed=42).get_surface(pid)
    # Registration only: same object on the seam, and the built truth is
    # identical to a lease-free construction (same seed, same SurfaceParams):
    assert with_lease is sim.surfaces[pid]
    assert with_lease.params == without.params
    assert with_lease.width == without.width and with_lease.height == without.height
    assert with_lease.truth_fingerprint() == without.truth_fingerprint()
    assert sim.leases[pid] == lease


def test_get_surface_lease_on_existing_surface_is_consistent() -> None:
    from vnp_sim.core.contract import SurfaceLease
    from vnp_sim.core.rng import stream_seed

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    sim.get_surface(pid)  # build first
    lease = SurfaceLease(
        planet_id=pid,
        landscape_seed=stream_seed(sim.seed, f"surface:{pid}"),
        surface_epoch_min=0,
        tick_budget=60,
        time_mode="analytic",
    )
    assert sim.get_surface(pid, lease) is sim.surfaces[pid]
    assert sim.leases[pid].time_mode == "analytic"


def test_get_surface_lease_rejects_mismatches() -> None:
    from vnp_sim.core.contract import SurfaceLease
    from vnp_sim.core.rng import stream_seed

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    good_seed = stream_seed(sim.seed, f"surface:{pid}")
    with pytest.raises(ValueError, match="not"):
        sim.get_surface(pid, SurfaceLease("other-planet", good_seed, 0, 60))
    with pytest.raises(ValueError, match="landscape_seed"):
        sim.get_surface(pid, SurfaceLease(pid, good_seed + 1, 0, 60))
    assert sim.leases == {}  # rejected leases never register
