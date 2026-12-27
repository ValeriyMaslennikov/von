"""Night 25 (owner directive 2026-12-18): "Earth is NOT a bad cradle".

The night-24 real-universe run reported "the reference NTP stack cannot
print children on Earth that can lift off (3739 honest too_heavy_to_lift
over 1317 years) -- Earth is a bad cradle for von Neumann probes".  The
owner rejected the verdict -- modern technology builds rockets that lift
off from Earth every week -- and ordered the honest physics to express
a real launch vehicle: more powerful rockets (clusters), more fuel,
staging.

The three model changes this file pins (all honest, no physics bent):

1. CLUSTERING: ENGINE_CLUSTER_MAX 3 -> 30 modules on real hardware
   (N1 mounted 30 NK-15; Saturn V 5x F-1; Falcon 9 9x Merlin; one module
   here is a real engine pod).  Every module still costs its catalog mass.
2. THE BIRTH CONTRACT: a child born IN ORBIT receives the LANDING
   endowment from the parent; the ASCENT pool it mines itself at the
   surface depot (the fleet's own ISRU doctrine -- the exact cycle every
   bot runs at every depot).  The pre-N25 single-tank land+ascend reading
   priced an Earth birth beyond any honest tank (a Saturn V cannot hold
   its own round trip either -- the round trip REQUIRES refueling).
   Each burn must still FIT the child's own tank (the capability check).
3. THE LAUNCH-VEHICLE ASCENT: a DESIGNED stack ignites its SURFACE stage
   (the bus -- the landing stage per the approved Q1 semantics, the leg
   carrier) first and burns UP the stack (REVERSED firing order), the
   gravity losses priced on the liftoff stage's thrust (conservative:
   shedding only raises T from there) -- surface_burn_ticket_seq.

All numbers below are DERIVED (printed from the honest runs), not
assigned.
"""

from __future__ import annotations

import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
from vnp_sim.universe.propulsion import (
    ENGINES,
    surface_burn_ticket,
    surface_burn_ticket_seq,
)
from vnp_sim.universe.sim import SimState

NTP = "nuclear-thermal"
ION = "electric-ion"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


@pytest.fixture()
def real_env(monkeypatch):
    """These sims see the REAL measured universe (the battery default is
    the legacy generation via conftest)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


def _earth(sim: SimState):
    earth = sim.planet("sol-earth")
    assert earth.name == "Earth"
    return earth


def _orbiting_mother(sim: SimState, ship_id: str = "M-1"):
    genome = Genome(
        engine_name=NTP,
        stages=4,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=1.6,
        hold_frac=2.0,
        engines=2,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "sol", "sol-earth", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = 400_000.0
    return ship


# ---------------- 1. the pure launch-vehicle ticket ----------------


def test_designed_launch_ticket_on_earth_prices_the_surface_stage(real_env):
    """surface_burn_ticket_seq on the measured Earth numbers: an
    ion-cruise + NTP-bus stack (the repo's classic architecture) prices
    its ascent on the BUS thrust (the surface stage, Q1's leg carrier)
    with the fuel walk REVERSED (bus first, then the cruise stage).

    Derived numbers (printed from the honest fixed point): g = 9.82
    m/s2, v_orb = 7616.8 m/s; the 2-module NTP bus (8.88 MN) over a
    320 t stack prices dv = 8.36 km/s for 81.9 t of propellant -- a
    liftoff T of 2.25, comfortably inside the Meshchersky program class
    (mult 1.098 <= the 2.6 ceiling).  The pre-N25 Q1 non-staged bus
    ticket on the SAME stack priced the whole climb on the bus's OWN
    ue/share alone; the reversed walk lets the whole stack's tank serve
    the climb the way a real launch vehicle stages.

    N42 (V-18, F-2) re-pin 2026-12-24: the fuel side is now the KEEP-ALL
    walk -- no stage sheds its structure mid-climb (the designed probe
    keeps every stage for the mission: Q1's bus must stay to land at the
    target). The old shed credit priced this climb at 41.2 t for a launch
    vehicle the executor never flew; the honest ticket costs 81.9 t
    (dv 8.36 km/s, the liftoff T falls to 2.25).
    """
    sim = SimState.create(seed=42)
    earth = _earth(sim)
    g = surface_gravity_ms2(earth)
    v_orb = low_orbit_speed_ms(earth)
    assert g == pytest.approx(9.82, abs=0.01)
    assert v_orb == pytest.approx(7_616.8, abs=0.5)

    dry = 320_000.0
    bus = ENGINES[NTP]
    thrust = bus.thrust_n * 2  # the 2-module bus cluster: 8.88 MN
    # REVERSED walk: the bus (NTP) burns first, the cruise stage (ION,
    # ue 41.1 km/s) serves the rest of the climb; shares 0.15/0.85.
    ticket = surface_burn_ticket_seq(
        dry, v_orb, thrust, g,
        (bus.exhaust_velocity_ms, ENGINES[ION].exhaust_velocity_ms),
        (0.15, 0.85),
        phase="ascent",
    )
    assert ticket is not None
    dv_ms, pool = ticket
    # Printed from the honest KEEP-ALL fixed point (N42/V-18 re-pin
    # 2026-12-24): dv 8359.9 m/s, pool 81.9 t (the ion share's huge ue
    # keeps the propellant side small), the liftoff T 2.25.
    assert dv_ms == pytest.approx(8_359.9, abs=5.0)
    assert pool == pytest.approx(81_890.6, rel=0.01)
    t_liftoff = thrust / ((dry + pool) * g)
    assert t_liftoff == pytest.approx(2.25, abs=0.05)

    # A refusals class that must STAY refused: an ion SURFACE stage
    # (the bus) with milli-newtons of thrust can never lift -- the honest
    # physics never hands out free dv.
    ion_bus = surface_burn_ticket_seq(
        dry, v_orb, ENGINES[ION].thrust_n * 2, g,
        (ENGINES[ION].exhaust_velocity_ms, bus.exhaust_velocity_ms),
        (0.85, 0.15),
        phase="ascent",
    )
    assert ion_bus is None


def test_uniform_ascent_path_is_unchanged_legacy(real_env):
    """Uniform ships keep the legacy single-family ticket: the seq
    machinery never touches them (the witness path is byte-identical)."""
    sim = SimState.create(seed=42)
    earth = _earth(sim)
    g = surface_gravity_ms2(earth)
    v_orb = low_orbit_speed_ms(earth)
    dry = 251_100.8
    legacy = surface_burn_ticket(
        dry, v_orb, ENGINES[NTP].thrust_n * 2, g,
        ENGINES[NTP].exhaust_velocity_ms, 5, phase="ascent",
    )
    assert legacy is not None
    # The same call through the Ship facade for a UNIFORM ship never
    # engages the designed branch (ascent_burn_basis is None) -- and the
    # legacy ticket answers honestly on both sides of the cargo line:
    # the EMPTY mother lifts (printed: dv 8415.6 m/s, pool 169.1 t), the
    # mother with the full 400 t bay aboard is refused (T < 1 -- jettison
    # first, the honest answer on Earth too).
    mom = _orbiting_mother(sim)
    ue, thrust, stages = mom.surface_burn_params()
    assert mom.ascent_burn_basis() is None  # uniform: the legacy path
    empty = surface_burn_ticket(
        mom.dry_kg, v_orb, thrust, g, ue, stages, phase="ascent"
    )
    assert empty is not None
    assert empty[0] == pytest.approx(8_415.6, abs=5.0)
    assert empty[1] == pytest.approx(169_120.0, rel=0.01)
    full = surface_burn_ticket(
        mom.dry_kg + mom.hold_kg, v_orb, thrust, g, ue, stages,
        phase="ascent",
    )
    assert full is None


# ---------------- 2. the bot design search on Earth ----------------


def test_the_bot_finds_a_liftable_design_on_earth(real_env):
    """The design channel on the measured Earth: the deterministic search
    (family/cluster/tank/dry ladders) now CONTAINS liftable candidates
    and finds one -- the pre-N25 chain drew ion-family children whose
    milli-newton thrust can never leave the ground (the honest source of
    the night-24 "bad cradle" verdict).

    Derived from the honest search run: the found candidate is the
    NTP-uniform stack, engines 2, stages 5, dry 251.1 t, ff 1.38 -- the
    Earth ascent ticket 8.35 km/s / 144.4 t at liftoff T = 2.29; the
    landing ticket 8.57 km/s / 149.6 t; the birth endowment (the LANDING
    share) 187.0 t against a 621 t tank.

    [DATED RE-PIN -- N56 (canon 25.3), 2026-12-27]: the assembly class
    floor re-sized the walk's starting d0 and the found candidate moved
    with it: the class-legal point is now dry 263,945.3 / ff 1.6 (the
    n2 cluster floor, dv 21.026); the Earth tickets follow the dry:
    ascent 8,390.3 m/s / 152,862.9 kg at liftoff T = 2.169; landing
    8,624.6 m/s / 158,692.3 kg. Measured scripts/n56_repin_probe.py
    P3 (every scene measured BEFORE the pin edit)."""
    sim = SimState.create(seed=42)
    mom = _orbiting_mother(sim)
    from vnp_sim.units.my_bot import Bot

    bot = Bot(ship_id=mom.id, intel=sim._intel, rng=DeterministicRng(None), genome=None)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    star = bot._viable_design(o, d0)
    assert star is not None, "the Earth design space must contain a liftable design"
    assert star["engine"] == NTP
    assert star["engines"] == 2
    assert star["stages"] == 5
    assert star["dry_kg"] == pytest.approx(263_945.3, rel=1e-6)
    assert star["fuel_frac"] == pytest.approx(1.6, rel=1e-6)
    # The honest Earth tickets of the found design (printed from the run).
    from vnp_sim.units.my_bot import ENGINE_THRUST_KN, _ue_of

    thrust = ENGINE_THRUST_KN[NTP] * 1000.0 * star["engines"]
    g = surface_gravity_ms2(sim.planet("sol-earth"))
    v_orb = low_orbit_speed_ms(sim.planet("sol-earth"))
    land = bot._surface_ticket(
        star["dry_kg"], v_orb, thrust, g, _ue_of(NTP), 5, "landing"
    )
    asc = bot._surface_ticket(
        star["dry_kg"], v_orb, thrust, g, _ue_of(NTP), 5, "ascent"
    )
    assert land is not None and asc is not None
    assert asc[0] == pytest.approx(8_390.3, abs=10.0)
    assert asc[1] == pytest.approx(152_862.9, rel=0.02)
    # The liftoff T of the ascent stack.
    t_liftoff = thrust / ((star["dry_kg"] + asc[1]) * g)
    assert t_liftoff == pytest.approx(2.169, abs=0.05)
    # The birth endowment is the LANDING share (the ascent is the child's
    # own ISRU refill), and both burns fit the child's tank.
    tank = star["fuel_frac"] * 450_000.0
    assert land[1] < tank and asc[1] < tank


# ---------------- 2b. the bot escapes the too-heavy bay ----------------


def test_the_bot_refines_the_unliftable_excess_on_earth(real_env):
    """The honest Earth miner's cycle (night 25): a LANDED probe whose bay
    exceeds what its stack can lift (the seed NTP craft at a 340 t bay: the
    ascent ticket at dry+hold is None, T@hold 1.52 < the pool-weighted bar;
    the empty bay lifts at T 3.56) converts the EXCESS ore into propellant
    (the mass moves hold -> tank: the former ballast becomes the working
    fluid of the climb) and then the recall flies. This is the branch that
    broke the evo too_heavy_to_lift loop (859 -> 125 refusals in the same
    403-year real-universe window; the remainder is the bay-cap boundary
    churn between rover deliveries).

    Derived from the honest scene (seed 42, the real Earth): dry 254 t,
    bay 340/340 t, fuel 117/900 t; the mirror liftable cap is
    ~173.5 t; the first refine moves ~166.5 t (hold - cap, tank-clamped)."""
    sim = SimState.create(seed=42)
    ship = _orbiting_mother(sim, "M-1")
    # Land light (a full 400 t bay cannot land on Earth either -- the
    # honest ticket refuses; the miner's way is to descend empty), then
    # fill the bay the way the rover grind does (the depot cycle
    # compressed).
    ship.hold_kg = 0.0
    assert sim.deploy(ship.id) is True
    ship.hold_kg = 340_000.0
    from vnp_sim.units.my_bot import Bot

    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=DeterministicRng(None), genome=None)
    o = bot._norm(sim._bot_observation(ship))
    lift_cap = bot._liftable_hold_kg(o)
    assert lift_cap is not None
    # Printed from the honest bisection of the mirror tickets (the scene's
    # dry 260 t + the boarding rover's 6 t body, 4 uniform NTP stages,
    # 2 modules): ~246.7 t of bay still lifts; the full 340 t bay does not
    # (the rover boards at recall -- the mirror prices the dry the craft
    # will actually ignite with).
    assert lift_cap == pytest.approx(246_700.0, rel=0.02)
    assert lift_cap < ship.hold_kg - 1.0

    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action["type"] == "refine"
    kg = action["kg"]
    # N51 (V-19, dated re-pin -- the honest launch need): the refine kg is
    # the kernel's OWN fly quote for this stack (launch_plan.ascent_fuel_kg
    # -- the ignition ticket from dry + hold + tank) minus the current tank.
    # The stack is INVARIANT under the hold->tank refine (the mass moves,
    # never vanishes), so driving the tank to the plan quote makes the
    # recall gate affordable by construction; the old pin was the
    # load-form excess only (93.3 t), which left the tank below the
    # honest ignition ticket and the recall gate refusing.
    plan = sim._bot_observation(ship)["ship"]["launch_plan"]
    expected_kg = max(0.0, plan["ascent_fuel_kg"] - ship.fuel_kg)
    assert expected_kg > ship.hold_kg - lift_cap  # the excess converts AND more
    assert kg == pytest.approx(min(ship.hold_kg, expected_kg), rel=0.01)
    hold_before, fuel_before = ship.hold_kg, ship.fuel_kg
    # V-13 (2026-12-28): the committed excess executes over REAL kernel
    # windows (216 MJ/kg from the bus; at the real Earth's flux this is
    # ~decade-of-days of honest ISRU time compressed into the test loop).
    # Both books land on the exact same numbers as the old instant call.
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    converted = 0.0
    first = None
    for _ in range(500_000):
        if converted >= kg - 1e-9:
            break
        sim.tick += DECIDE_EVERY_TICKS
        assert sim.refine(ship.id, kg - converted) is True
        if first is None:
            first = ship.fuel_kg - fuel_before - converted
            assert 0.0 < first < 100.0  # the honest window scale, not the firehose
        converted = ship.fuel_kg - fuel_before
    assert ship.hold_kg == pytest.approx(hold_before - kg, rel=1e-6)
    assert ship.fuel_kg == pytest.approx(fuel_before + kg, rel=1e-6)
    # The lightened bay now lifts: the honest recall flies.
    assert sim.recall(ship.id, hold_kg=0.0) is True
    assert ship.state == "ORBITING"


# ---------------- 3. the end-to-end Earth cycle ----------------


def test_earth_birth_land_refill_and_liftoff_end_to_end(real_env):
    """THE ACCEPTANCE: the full honest cycle on the measured Earth --
    build in orbit, land, refill at the depot, LIFT OFF.  The child
    leaves the planet that the night-24 verdict called a bad cradle.

    The ISRU refill between the landing and the liftoff is the fleet's
    own doctrine compressed for the test: the bots mine and refine at
    every depot (the night-24 bootstrap smoke shows them digging on
    Earth); here the tank tops up to the cap the way the years of
    refine_propellant cycles would.
    """
    sim = SimState.create(seed=42)
    mom = _orbiting_mother(sim)
    from vnp_sim.units.my_bot import Bot

    bot = Bot(ship_id=mom.id, intel=sim._intel, rng=DeterministicRng(None), genome=None)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    star = bot._viable_design(o, d0)
    assert star is not None

    # The honest birth channel: the parent endows the landing, the
    # mutation noise redraws until the environment accepts.
    child = None
    for _ in range(400):
        mom.hold_kg = 400_000.0
        mom.set_tanks(mom.fuel_cap_kg)
        if sim.build_child(mom.id, design=dict(star)):
            child = sim.ships["M-1-c1"]
            break
    assert child is not None, "the Earth birth must go through the honest gate"
    assert child.state == "ORBITING"
    assert child.fuel_kg + 1e-9 >= 0.0

    # Land on Earth with the endowed pool.
    assert sim.deploy(child.id) is True
    assert child.state == "LANDED"

    # The depot refill (the ISRU cycle the fleet runs at every depot,
    # compressed): the tank tops to the cap, then the ascent gate.
    child.set_tanks(child.fuel_cap_kg)
    assert sim.recall(child.id) is True, "the Earth liftoff must fly"
    assert child.state == "ORBITING"
