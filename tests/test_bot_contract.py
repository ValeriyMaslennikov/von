"""Bot-contract pins: the demo pilot's full land/mine/fly/build
cycle, last_result feedback, BOT_ERROR containment, per-seed
determinism, the load_bot_class contract, the DeterministicRng
facade and speed reporting (split from test_universe.py, night
20 -- one file per contour)."""


import pytest

from vnp_sim.universe.bots import DeterministicRng, load_bot_class
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.propulsion import (
    DEFAULT_ENGINE,
)
from vnp_sim.universe.sim import (
    ENGINES,
    SimState,
)


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim



# ---------------- bot API ----------------
def test_demo_bot_full_cycle_lands_mines_flies() -> None:
    """The demo pilot completes the honest NTP cycle: land -> mine -> climb
    (a LIFTABLE hold -- the sim's fill rule bounds the bay on heavy worlds)
    -> and refuses the fantasy hop. The ROVER's hauling time is a fixture
    budget, not the behaviour under test -- the depot is white-boxed to the
    pilot's own need level, and every STATE TRANSITION below is the bot's
    own decision (decide() -> sim action), not a direct sim call.

    §9.5 (2026-12-29): the final refine-to-landing leg is honestly
    DECADE-scale sim time (the p-smelter pays the sourced 216 MJ/kg from
    the bus -- the ~152 t the pilot needs at this station is ~3.8 sim
    years of windows), so the grind now steps the world in WARP STRIDES --
    the client's own fast-time mode. The stride runs the bounded-work path
    and the refine batch harvests the ACCUMULATED window (the V-13
    warp-honest contract, economy.refine docstring); the pilot's decisions
    are unchanged -- refine every poll until its landing estimate is
    funded, then deploy. The cycle completes in ~23 strides here."""
    sim = _sim(seed=42, bots=1)
    bot_ship = next(iter(sim.ships.values()))
    other_id = next(p.id for p in sim.planets_by_star["sol"] if p.id != bot_ship.planet_id)

    for _ in range(240):  # first decision at tick 60
        sim.step()
        if bot_ship.state == "LANDED":
            break
    assert bot_ship.state == "LANDED"

    # The rover's real hauling takes millions of ticks (5 km/h trips, REALISM
    # 2026-12-05); the DECISIONS under test are what the pilot does once the
    # depot is full. White-box the depot to the pilot's own recall need:
    ship_o = bot_ship
    surf = sim.get_surface(ship_o.planet_id)
    need = (
        ship_o.hold_cap_kg * 0.95
        + (ship_o.fuel_cap_kg - ship_o.fuel_kg)
        + 250_000.0
    )
    surf.stored_kg["metal_ore"] = need
    for _ in range(600):  # the recall decision + the honest climb
        sim.step()
        if ship_o.state == "ORBITING":
            break
    assert ship_o.state == "ORBITING"
    # the liftable-hold rule held: the bay is loaded, the stack climbed
    assert 0.0 < ship_o.hold_kg <= ship_o.hold_cap_kg
    assert ship_o.fuel_kg > 0.0

    # REALISM (the honest end state): Sol's ONLY intra-system hop
    # (0.199 <-> 1.26 AU) costs ~33.6 km/s of Hohmann dv -- beyond ANY
    # existing-technology staged budget (NTP capacity ~22 km/s). The probe
    # does not fantasy-hop: the sim refuses the ticket and the pilot goes
    # back down to mine another honest cycle. The pulse study drive (an
    # EARNED tier-3 capability) unlocks the shuttle run later in evolution.
    assert not sim.travel_to_planet(ship_o.id, other_id)
    # The pilot refines hold ore into propellant and lands to mine again --
    # both steps are its OWN decisions (the test only steps the world).
    # V-13 (2026-12-28): the synthesis is WINDOW-PACED (216 MJ/kg from the
    # bus, ~7 kg per window at this station): the ~155 t landing ticket is
    # ~22,000 windows (~decade-scale sim time) -- the honest ISRU reality.
    # §9.5 (2026-12-29): that honest horizon needs the warp the client
    # itself runs -- the grind below takes WARP STRIDES, and the pins are
    # re-pinned honestly: the smelter's books moved (the FUEL pin reads
    # the PEAK the grind reached -- the landing burn at the cycle's end
    # legitimately spends it back down), the HOLD pin is unchanged (the
    # grind only shrinks it), no deadlock, no bot errors.
    fuel_gap_loop = ship_o.fuel_kg
    hold_loop = ship_o.hold_kg
    fuel_peak = ship_o.fuel_kg
    for _ in range(200):  # ~23 strides honestly land it; budget for drift
        sim.step(86_400)  # 60 sim days: > WARP_FAST_THRESHOLD, warp-honest
        fuel_peak = max(fuel_peak, ship_o.fuel_kg)
        if ship_o.state == "LANDED":
            break
    assert fuel_peak > fuel_gap_loop
    assert ship_o.hold_kg < hold_loop
    events_now = sim.drain_events()
    assert all(e["event"] != "BOT_ERROR" for e in events_now)
    assert ship_o.state == "LANDED"


def test_bot_gets_last_result_feedback() -> None:
    sim = _sim(bots=1)
    ship = next(iter(sim.ships.values()))
    # Enough to land (the honest NTP landing ticket on this world is
    # ~155 t), far from enough for a hop.
    ship.set_tanks(200_000.0)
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
    assert view["engine"] == DEFAULT_ENGINE
    assert view["exhaust_velocity_kms"] == pytest.approx(
        ENGINES[DEFAULT_ENGINE].ue_kms, abs=0.1
    )
