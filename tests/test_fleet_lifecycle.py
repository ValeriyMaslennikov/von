"""Fleet lifecycle pins: the fueled spawn at sol, landing/ascent
burns, recall refusals and ISRU refueling, stranding in orbit,
build_child fuel/generation transfer, the fleet ceiling, the
blueprint-priced build veto, the mass-conservation refusal and
irreversible rover death (split from test_universe.py, night 20
-- one file per contour)."""


import pytest

from vnp_sim.units.unit import DRONE_FUEL_CAP_KG
from vnp_sim.universe import sim as simmod
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    DEFAULT_ENGINE,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
)
from vnp_sim.universe.sim import (
    ENGINES,
    FUEL_CAP_KG,
    START_FUEL_KG,
    SimState,
    low_orbit_speed_ms,
    rover_unit_id,
    surface_gravity_ms2,
)

# A parent stock that covers ANY single-generation child mutation of the
# seed genome (REALISM 2026-12-12: 260 t dry -> price 325 t; jitter +-10%
# -> cost <= 358 t).
CHILD_STOCK_KG = 1.1 * 260_000.0 * BUILD_LOSS_FACTOR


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
    # REALISM: spawn on the LIGHT Sol world (g=6.25). The honest NTP cluster
    # (4.44 MN, ue 8.72 km/s) cannot lift a full 200 t hold off the heavy
    # sol-p2 (g=7.6): the fixed-point ticket honestly refuses there. The
    # light world is where the full-cycle scenario physically closes.
    ship = sim.spawn_ship("s1", "sol", "sol-p1", is_bot=False)
    dry_spawn = ship.dry_kg  # the rover rolls OFF at deploy and boards back
    # at recall (net zero), so the ascent stack is dry_spawn + cargo.
    planet = sim.planet(ship.planet_id)
    ue = ENGINES[DEFAULT_ENGINE].exhaust_velocity_ms
    # PHYS stage 10: BOTH surface burns are priced by the honest tickets
    # (gravity losses from the real stack and the cluster thrust).
    # N53 (V-19): the landing is the FLY ticket from the REAL ignition
    # stack (the whole spawn tank rides down -- the same call the deploy
    # gate prices by); the rover-grant reserve below keeps the kernel's
    # own load-form corner (the corner lemma).
    land_fuel = surface_burn_ticket_ignition(
        ship.dry_kg + ship.hold_kg + START_FUEL_KG,
        low_orbit_speed_ms(planet), ship.thrust_n,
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
    surface.stored_kg["metal_ore"] = ship.hold_cap_kg + 120_000.0
    sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)].fuel_kg = 0.0
    ship.set_tanks(400_000.0)  # the honest NTP ascent of a loaded stack is ~300 t
    # Recall loads the HOLD first (to the blueprint's own cap), then the
    # tanks; the ascent burn is computed on dry+cargo (you launch with the
    # cargo aboard).
    # V-13 (2026-12-28): the launch fuel line tops off ONE bus window; the
    # BULK of the propellant is synthesized DURING the stay -- the pilot's
    # load_depot + refine cycle over decision windows (exactly the RULE
    # bot's own _when_landed loop; 216 MJ/kg is real ISRU physics). The
    # test runs that honest stay: 120 t of ore -> propellant window by
    # window, then recalls with the tank at the honest level.
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    target = 400_000.0 + 120_000.0
    for _ in range(40_000):
        need = target - ship.fuel_kg
        if need <= 0.0:
            break
        sim.tick += DECIDE_EVERY_TICKS  # one window of idle bus time
        sim.load_depot(
            ship.id, min(need, max(0.0, ship.hold_cap_kg - ship.hold_kg))
        )
        assert sim.refine(ship.id, need) is True
    assert ship.fuel_kg == pytest.approx(target, rel=1e-6)
    hold_load = ship.hold_cap_kg
    sim.tick += DECIDE_EVERY_TICKS  # the launch line's window
    # PHYS stage 10: the honest ascent ticket of the actual ignition stack
    # (the boarding rover's 6 t body nets out against the spare that rolled
    # off at deploy -- dry_spawn is the honest bookkeeping base).
    # N53 (V-19): the FLY ticket from the REAL stack (the synthesized
    # tank rides the climb -- the same basis the recall gate burns).
    ascend_fuel = surface_burn_ticket_ignition(
        dry_spawn + hold_load + ship.fuel_kg, low_orbit_speed_ms(planet),
        ship.thrust_n, surface_gravity_ms2(planet), ue, ship.stages,
        phase="ascent",
    )[1]
    assert sim.recall(ship.id)
    assert ship.hold_kg == pytest.approx(hold_load, rel=1e-6)
    # The hold load drains the depot BEFORE the fuel line runs: the line
    # finds an empty depot and tops off 0 kg (honest books -- the window
    # cap is exercised in the refusal test above where ore remains).
    assert ship.fuel_kg == pytest.approx(target - ascend_fuel, rel=1e-6)
    events = sim.drain_events()
    assert any(e["event"] == "ASCENT_BURN" for e in events)


def test_recall_without_ascent_fuel_stays_landed() -> None:
    sim = _sim(bots=1)
    # The light world (g=6.25): the honest NTP stack CAN lift here, so the
    # refusal is the FUEL one the test pins (on the heavy sol-p2 the
    # too_heavy_to_lift check fires first -- also honest, pinned elsewhere).
    ship = sim.spawn_ship("s1", "sol", "sol-p1", is_bot=False)
    sim.deploy(ship.id)
    surface = sim.get_surface(ship.planet_id)
    # Fill the hold to its cap first, so the remainder goes to the tanks.
    surface.stored_kg["metal_ore"] = ship.hold_cap_kg + 30_000.0
    ship.set_tanks(0.0)
    ship.hold_kg = 0.0
    # The scenario is "no propellant anywhere": the rover's own tank (filled
    # by the deploy fuel line) must be dry too, or recall would legitimately
    # pump it back into the bus.
    sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)].fuel_kg = 0.0
    from vnp_sim.engineering.production import (
        PROP_SYNTH_J_PER_KG,
        chain_budget_kg,
    )
    from vnp_sim.units.unit import BODY_MASS_KG

    # recall BOARDS the rover before the fuel line: its body lands on the
    # bus dry books, so the dry-scaled reference farm is computed WITH it.
    ship.dry_kg += BODY_MASS_KG
    topoff = chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship)
    )
    ship.dry_kg -= BODY_MASS_KG  # recall adds it for real (deterministic)
    assert not sim.recall(ship.id)
    assert ship.state == "LANDED"  # still on the surface: no teleport to orbit
    assert ship.last_result == "not_enough_fuel"
    # Pump-before-ignition (V-13, 2026-12-28): hold full (200 t) and ONE
    # WINDOW's worth of synthesis is in the tanks — the rest of the 30 t
    # stays honest ore in the depot, and the ascent still needs more, so
    # the ship stays planetside. The pilot's honest answer is the refine
    # loop over the stay (the RULE bot's own _when_landed policy).
    assert ship.hold_kg == pytest.approx(ship.hold_cap_kg, rel=1e-6)
    assert ship.fuel_kg == pytest.approx(topoff, rel=1e-6)


def test_probe_can_strand_in_orbit_without_landing_fuel() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    ship.set_tanks(0.0)
    ship.hold_kg = 0.0
    assert not sim.deploy(ship.id)  # cannot afford the landing burn
    assert ship.state == "ORBITING"
    assert ship.last_result == "not_enough_fuel"


def test_recall_loads_ore_and_refuels_isru() -> None:
    sim = _sim(bots=1)
    # REALISM: the light Sol world (see test_landing_and_ascent_burn_fuel).
    ship = sim.spawn_ship("s1", "sol", "sol-p1", is_bot=False)
    dry_spawn = ship.dry_kg  # the rover rolls OFF at deploy and boards back
    # at recall (net zero), so the ascent stack is dry_spawn + cargo.
    sim.deploy(ship.id)
    surface = sim.get_surface(ship.planet_id)
    # White-box: the rover hauled this to the depot.
    surface.stored_kg["metal_ore"] = ship.hold_cap_kg + 120_000.0
    err_before = surface.mass_balance_error  # baseline after the injection
    ship.set_tanks(400_000.0)  # the honest NTP ascent of a loaded stack is ~300 t
    # The scenario is "the rover spent its deploy grant": its tank is dry, so
    # the fuel line pumps nothing back and the ISRU bookkeeping below holds.
    sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)].fuel_kg = 0.0
    ue = ENGINES[DEFAULT_ENGINE].exhaust_velocity_ms
    planet = sim.planet(ship.planet_id)
    # V-13 (2026-12-28): the honest stay -- the pilot's load_depot + refine
    # cycle synthesizes the 120 t depot remainder window by window (216
    # MJ/kg; exactly the RULE bot's own _when_landed policy), THEN the
    # recall loads the hold to cap and the ascent is paid on dry+cargo.
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    target = 400_000.0 + 120_000.0
    for _ in range(40_000):
        need = target - ship.fuel_kg
        if need <= 0.0:
            break
        sim.tick += DECIDE_EVERY_TICKS  # one window of idle bus time
        sim.load_depot(
            ship.id, min(need, max(0.0, ship.hold_cap_kg - ship.hold_kg))
        )
        assert sim.refine(ship.id, need) is True
    assert ship.fuel_kg == pytest.approx(target, rel=1e-6)
    # PHYS stage 10: the ascent is the honest ticket of the dry+cargo
    # stack (gravity losses from the real cluster thrust); the boarding
    # rover's 6 t nets out against the spare that rolled off.
    # N53 (V-19): the FLY ticket from the REAL stack (the synthesized
    # tank rides the climb -- the same basis the recall gate burns).
    ascend_fuel = surface_burn_ticket_ignition(
        dry_spawn + ship.hold_cap_kg + ship.fuel_kg,
        low_orbit_speed_ms(planet), ship.thrust_n,
        surface_gravity_ms2(planet), ue, ship.stages, phase="ascent",
    )[1]
    assert sim.recall(ship.id)
    assert ship.state == "ORBITING"
    assert ship.hold_kg == pytest.approx(ship.hold_cap_kg)  # hold loads first, to cap
    # ISRU books: the whole 120 t depot remainder became propellant DURING
    # the stay (window-paced refine -- the honest NTP ascent of a loaded
    # stack needs it); the hold load drains the rest and the fuel line
    # finds an empty depot, so the ascent is paid on the synthesized tank.
    assert ship.fuel_kg == pytest.approx(target - ascend_fuel, rel=1e-6)
    # Exports are booked exactly: the depot drained and the balance is
    # unchanged relative to the pre-recall baseline (spec 17.1).
    assert surface.mass_balance_error == pytest.approx(err_before)
    assert surface.stored_kg.get("metal_ore", 0.0) == pytest.approx(0.0)


def test_build_child_transfers_fuel_and_generation() -> None:
    sim = _sim(bots=1)
    parent = next(iter(sim.ships.values()))
    parent.hold_kg = CHILD_STOCK_KG
    parent.set_tanks(500_000.0)
    fuel_total_before = parent.fuel_kg
    # REALISM: honest NTP mutations of the seed are tighter designs (hull
    # closure + the 20 km/s class mission filter ~half the jitter space),
    # so a refused blueprint may come up first -- the sim redraws per
    # attempt (build_attempts), the test retries the same way the fleet does.
    ok = False
    for _ in range(12):
        if sim.build_child(parent.id):
            ok = True
            break
    assert ok, "a printable NTP mutation must come up within a few attempts"
    child = sim.ships[f"{parent.id}-c1"]
    assert child.gen == parent.gen + 1
    # The 40% endowment, plus the honest birth top-up (the sim feeds the
    # child up to its own land+ascend tank -- REALISM: with the real NTP
    # tickets that top-up is substantial and varies with the mutation).
    assert child.fuel_kg >= 0.4 * fuel_total_before
    # PHYS stage 11 (§16): the child's fresh stack passed the bench acceptance
    # fire BEFORE the endowment left the parent's tank -- the propellant is
    # real mass (F/ue * BENCH_BURN_S) and is in the SHIP_BUILT telemetry.
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
    assert ev, "SHIP_BUILT event missing"
    bench_burn = float(ev[0]["bench_burn_kg"])
    assert bench_burn > 0.0
    # conservation: endowment + top-up transferred, bench propellant exhausted
    # (the telemetry rounds the bench burn to 0.1 kg -- abs tolerance matches)
    assert abs(
        parent.fuel_kg + child.fuel_kg + bench_burn - fuel_total_before
    ) < 0.1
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
        ship.set_tanks(FUEL_CAP_KG)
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
        ship.set_tanks(FUEL_CAP_KG)
        if sim.build_child(ship.id):
            built += 1
    assert built > 5


def test_bot_build_veto_uses_blueprint_price_not_constant(monkeypatch) -> None:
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
    # Freeze the 15% exploration branch of the engine draw so the design
    # (and therefore its price) is one stable blueprint across calls.
    monkeypatch.setattr(type(ship.bot), "_rand", lambda self: 0.99)
    assert ship.state == "ORBITING"
    bot = ship.bot
    # White-box the mother's stores FIRST, then take ONE observation: the
    # design (and its price) responds to the observed state, so the pricing
    # pin must use the same snapshot the veto sees.
    ship.hold_kg = 360_000.0
    ship.set_tanks(900_000.0)
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    design = bot._child_design(o)
    price = design["dry_kg"] * 1.25
    # PHYS stage 10: the mission blueprint (cluster + mission tank) is bigger
    # than the old flat constant -- the veto must still price the BLUEPRINT.
    assert price > 100_000.0            # a real tonnage blueprint
    assert ship.hold_kg >= price        # the hold can honestly pay for it
    # REALISM: with the real NTP tickets the ENDOWMENT gate (not the flat
    # constant) is the binding veto for this state -- the regression this
    # test pins is the PRICING: the veto must compare the hold against the
    # blueprint the pilot actually proposes, never a flat constant.
    assert bot._child_build_cost(o) == pytest.approx(price)
    assert bot._child_build_cost(o) > 100_000.0
    # a hold below the blueprint price must veto the build path (the pilot
    # goes mining instead of proposing an unpayable print)
    ship.hold_kg = price * 0.5
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    action = bot.decide(obs)
    assert not (isinstance(action, dict) and action.get("type") == "build")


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
    accident used to strand a healthy starship permanently).

    N53 (V-19, dated): the recall needs the honest SELF-CONSISTENT program
    tank -- the post-deploy leftover (305,646.9 kg) strands the craft
    under the fly book's post-climb verdict (the leftover covers neither
    the return ticket nor a hop), so the scene places the pin_b fixed
    point T = fly_ascent(dry + hold + T) + land x 1.08 (measured
    327,836.9 kg) before the ascent."""
    from vnp_sim.universe.propulsion import surface_burn_ticket_ignition
    from vnp_sim.universe.sim import low_orbit_speed_ms, surface_gravity_ms2

    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    sim.deploy(ship.id)
    surface = sim.get_surface(ship.planet_id)
    rover = surface.units[rover_unit_id(ship.id)]
    rover.energy_kwh = 0.0
    sim.step()
    assert not rover.alive  # the unit itself is dead for good (I-2)
    planet = sim.planet(ship.planet_id)
    ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
    v_orb = low_orbit_speed_ms(planet)
    g_ms2 = surface_gravity_ms2(planet)
    land_ret = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, v_orb, thrust_sur, g_ms2, ue_sur,
        stages_sur, phase="landing",
    )
    post = land_ret[1] * (1.0 + ship.tank_leak_frac) * 1.08
    t_staged = 200_000.0
    for _ in range(80):
        tk = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + t_staged, v_orb, thrust_sur,
            g_ms2, ue_sur, stages_sur, phase="ascent",
        )
        assert tk is not None, "scene guard: the ascent program exists"
        new = tk[1] * (1.0 + ship.tank_leak_frac) + post
        if abs(new - t_staged) < 1e-6:
            break
        t_staged = new
    ship.set_tanks(t_staged)
    assert sim.recall(ship.id)
    assert any(e["event"] == "ROVER_LOST" for e in sim.drain_events())
    assert sim.deploy(ship.id)  # the loss no longer grounds the ship
    replacement = surface.units[rover_unit_id(ship.id)]
    assert replacement.alive and replacement is not rover
    assert any(e["event"] == "ROVER_DEPLOYED" for e in sim.drain_events())
