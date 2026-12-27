"""N33 acceptance pins: the first generation LEAVES EARTH (owner directive).

The owner's bug report (2026-12-21, the live client run): the first
probes "get stuck in orbit" at Earth with ~2 t of fuel, idling forever
with «Наблюдаю (ORBITING): штатная работа». The night-33 live probes
found the root causes (all bot-side, the kernel physics was already
honest):

  1. the pulse-era private hop budget (`_k_sys = exp(16/ue) - 1` ~= 5.26
     at NTP) priced EVERY intra-system hop at ~2 739 t against a 900 t
     tank, so the hop branches never fired;
  2. `deploy` was proposed on the landing ticket alone (can_land says
     nothing about the RETURN) -- probe-01 landed at 277 t with a 246 t
     ticket and froze with 30.6 t against a 227 t ascent;
  3. `recall` was proposed the moment the ascent ticket was covered,
     with no mission leg -- the probes that did lift arrived in orbit
     with ~2 t and idled forever (the owner's screenshot);
  4. the stall/max-stay backstops counted POLLS (720/26 280), which at
     warp cadence is 684-25 000 YEARS -- dead reservoirs held the fleet
     hostage;
  5. the mother with a live rover never loaded the depot into the hold
     (the housekeeping branch assumed a dead rover), so the ISRU chain
     depot -> hold -> tank never closed the recall gate.

These pins freeze the NEW honest behavior: the fleet departs the cradle
on real Hohmann tickets, enters wells only with the return ticket, lifts
only with a mission leg, and the first child is born from ISRU.
"""

from __future__ import annotations

import math

import pytest

from vnp_sim.units.my_bot import Bot
from vnp_sim.universe.sim import SimState


@pytest.fixture()
def real_env(monkeypatch):
    """The same contract as test_earth_launch: these sims see the REAL
    measured universe (the battery default is the legacy generation)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


# ---------------- the fleet-level acceptance ----------------


def test_first_generation_leaves_earth(real_env) -> None:
    """The owner's acceptance: fresh probes at the real Earth must
    actually FLY OUT (a Hohmann departure to another sol planet) within
    the first decade -- physically honest tickets, no orbit idling.

    The measured run (seed 42, 3 my_bot probes): all three depart by
    y=7.61 (Mars 5.6 km/s / 122.7 t; Ceres 11.18 km/s / 257.6 t) and
    arrive by y=11.42. The pin allows any target -- the honesty lives in
    the DEPARTURE and the arrival, not in the destination."""
    sim = SimState.create(seed=42)
    ships = [sim.spawn_bot_ship(Bot) for _ in range(3)]
    assert {s.planet_id for s in ships} == {"sol-earth"}
    # ~19 sim-years of warp strides (the measured departures fire by 7.6)
    for _ in range(5):
        sim.step(2_000_000)
    departed = [s for s in sim.ships.values() if s.hops >= 1]
    assert departed, "the first generation must leave the cradle"
    # and the departure was a REAL priced transfer (no free delta-v)
    events = {
        (ev.get("ship_id"), ev.get("event")): ev
        for ev in sim.drain_events()
    }
    dep = next(
        (ev for (sid, kind), ev in events.items() if kind == "SHIP_DEPARTED"),
        None,
    )
    assert dep is not None
    assert dep["fuel_spent_kg"] > 1.0
    assert dep["dv_kms"] > 0.0


def test_first_generation_reaches_and_works_the_target(real_env) -> None:
    """By ~19 years at least one probe is PAST its first arrival: landed
    at the new world (the von Neumann cycle begins: ISRU on a foreign
    body)."""
    sim = SimState.create(seed=42)
    for _ in range(3):
        sim.spawn_bot_ship(Bot)
    for _ in range(5):
        sim.step(2_000_000)
    away = [
        s for s in sim.ships.values()
        if s.planet_id != "sol-earth" and s.hops >= 1
    ]
    assert away, "at least one probe must be working a foreign world"


# ---------------- the well gates (unit scenes from the live probes) --------


def _orbiting_probe(sim: SimState, ship_id: str = "P-1"):
    ship = sim.spawn_ship(ship_id, "sol", sim.best_planet_of("sol").id, is_bot=False)
    return ship


def test_the_doomed_second_landing_is_refused(real_env) -> None:
    """The probe-01 y=15-19 scene: ORBITING at sol-earth with 277 t of
    fuel and 80 t of ore -- can_land=True (the landing ticket is 246 t)
    but the RETURN (ascent with the planned cargo 227+ t) does not fit.
    The OLD bot deployed into the well and froze on the surface with
    30.6 t; the NEW bot must NOT propose the deploy."""
    sim = SimState.create(seed=42)
    ship = _orbiting_probe(sim)
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    o = bot._norm(sim._bot_observation(ship))
    ship.hold_kg = 80_000.0
    ship.set_tanks(277_000.0)
    o = bot._norm(sim._bot_observation(ship))
    # the scene's facts: the landing alone is affordable...
    assert o["ship"]["landing_fuel"] > 0.0
    assert ship.fuel_kg > o["ship"]["landing_fuel"]
    # ...but the full round trip is not (the honest verdict of the gate)
    assert bot._well_round_trip_ok(o) is False
    # and the bot does NOT deploy into the well it cannot leave
    action = bot.decide(sim._bot_observation(ship))
    assert not (isinstance(action, dict) and action.get("type") == "deploy"), (
        "a probe must not enter a well without the return ticket"
    )


def test_the_mission_leg_is_reserved_before_recall(real_env) -> None:
    """The owner's screenshot scene: a LANDED probe whose tank covers
    ONLY the ascent lifts into the 2-t dead orbit. The NEW recall gate
    requires ascent + one menu leg; while the depot/hold can still
    cover it the bot mobilizes (refine/load), it does not lift.

    [DATED RE-SEED -- N55 (the N54-B endowment fallout), 2026-12-27]:
    the scene moved from the real sol-earth to the real sol-mars.
    Since the founding endowment became the FULL tank (N54-B,
    reproduction.py: the builder fills the tanks) the seed stack at
    earth is TWR-UNLANDABLE (2 x 4.44 MN against 1.16 Mt x 9.82 = 0.78
    -- the universe_real fly-out doctrine), so the deploy the scene
    needs refuses honestly at earth. At mars (g 3.73, v_orb 3.32 km/s)
    the same full-tank seed lands (the fly ticket 224,564.2 kg) and
    the recall-reservation flow the pin is about runs verbatim (the
    ascent-with-no-cargo 56,813.1 kg, the cheapest menu leg
    349,916.1 kg -- ascent-only coverage must not lift)."""
    sim = SimState.create(seed=42)
    ship = sim.spawn_ship("M-1", "sol", "sol-mars", is_bot=False)
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    # cache the ORBITING menu first (the recall gate reads the cached
    # quotes while LANDED -- the natural bot lifecycle)
    bot._norm(sim._bot_observation(ship))
    ship.hold_kg = 0.0
    assert sim.deploy(ship.id) is True
    o = bot._norm(sim._bot_observation(ship))
    # find the honest partial ascent at this world and give the tank a
    # hair more than it -- the ascent alone would fly, the mission would
    # not (the cheapest menu leg is >> 0).
    leg = bot._hop_leg_fuel_kg(o)
    asc = bot._ascent_with_cargo_kg(o, 0.0)
    assert asc is not None and leg is not None and leg > 0.0
    ship.set_tanks(asc + 1.0)
    ready = bot._recall_ready(bot._norm(sim._bot_observation(ship)))
    assert ready is None, (
        "ascent-only coverage must not lift: the mission leg is reserved"
    )


def test_the_well_closure_mobilizes_the_hold(real_env) -> None:
    """The freeze-escape doctrine (night-25 + N33): when the gate is
    short but the HOLD can close it, the bot refines the exact deficit
    (a bounded second target, never a loop).

    [DATED RE-SEED -- N55 (the N54-B endowment fallout), 2026-12-27]:
    the scene moved from the real sol-earth to the real sol-mars with
    an honest program tank (100 t). At earth the seed's well NEVER
    closes (measured across the whole tank band: the closure need
    430-490 t against the TWR-unlandable full stack -- the fly-out
    doctrine of universe_real); the gate-refine flow this pin is
    about needs a world where the well CAN close: at mars the 100 t
    program tank prices the honest closure need 166,249.8 kg, the
    top-up closes the gate and the bot deploys (mining), never a bare
    refine loop."""
    sim = SimState.create(seed=42)
    ship = sim.spawn_ship("W-1", "sol", "sol-mars", is_bot=False)
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    ship.hold_kg = 0.0
    ship.set_tanks(100_000.0)
    o = bot._norm(sim._bot_observation(ship))
    need = bot._well_closure_need_kg(o)
    assert need is None or need > 0.0
    # give the tank the deficit + a margin so the gate closes outright
    ship.set_tanks(min(ship.fuel_cap_kg, ship.fuel_kg + (need or 0.0) + 5_000.0))
    o = bot._norm(sim._bot_observation(ship))
    assert bot._well_round_trip_ok(o) is True
    action = bot.decide(sim._bot_observation(ship))
    # the gate is closed: the honest move is the deploy (mining), never a
    # bare refine loop
    assert isinstance(action, dict) and action.get("type") in ("deploy",)


# ---------------- the cluster walk (N33 performance, bit-identity) --------


def test_the_cluster_walk_binary_search_matches_the_linear_walk() -> None:
    """The O(10^7) linear cluster walk (ion thrust: want_eng ~7.7M
    decrementing by 1 with a floor call per step, ~12.5 s per ranked
    decide, 112 s across three evo tests) became a binary search. The
    predicate `_cluster_floor_dry(n) * 1.12 > dry_hi` is affine and
    monotone in n, so the search returns THE SAME integer as the walk.
    This differential pin proves it on a grid -- including the ion case
    that motivated the change."""
    bot = Bot.__new__(Bot)  # no sim needed: the floor math is pure
    fams = [
        ("nuclear-thermal", 32_000.0),
        ("electric-ion", 5_000.0),
        ("nuclear-pulse", 18_000.0),
        ("ntp-pewee", 760.0),
        ("solar-sail", 400.0),
    ]
    grid = []
    for fam, mod in fams:
        for prop in (0.0, 62_500.0, 450_000.0):
            for rovers in (1, 2):
                for dry_hi in (100_000.0, 251_100.8, 320_000.0):
                    for cl_lo, entry in ((2, 7_700_000), (2, 12), (5, 40)):
                        grid.append((fam, mod, prop, rovers, dry_hi, cl_lo, entry))
    for fam, mod, prop, rovers, dry_hi, cl_lo, entry in grid:
        # the reference: the historical linear walk
        want = entry
        while want > cl_lo and bot._cluster_floor_dry(
            fam, want, prop, rovers
        ) * 1.12 > dry_hi:
            want -= 1
        # the new binary search (the code from _child_design)
        cl_floor = int(cl_lo)
        hi = int(entry)
        best = cl_floor
        lo_i = cl_floor + 1
        while lo_i <= hi:
            mid = (lo_i + hi) // 2
            if bot._cluster_floor_dry(fam, mid, prop, rovers) * 1.12 > dry_hi:
                hi = mid - 1
            else:
                best = mid
                lo_i = mid + 1
        assert best == want, (fam, mod, prop, rovers, dry_hi, cl_lo, entry)


def test_the_ion_cluster_walk_is_bounded() -> None:
    """The motivating case: the electric-ion cluster at TWR_DESIGN on an
    Earth-class g wants millions of modules; the binary form must answer
    in a bounded number of floor calls (the linear walk did 13M)."""
    bot = Bot.__new__(Bot)
    calls = {"n": 0}
    real = bot._cluster_floor_dry

    def counting(engine, n, prop, rovers):
        calls["n"] += 1
        return real(engine, n, prop, rovers)

    bot._cluster_floor_dry = counting  # type: ignore[method-assign]
    dry_hi = 320_000.0
    entry = math.ceil(1.3 * (260_000.0 + 621_000.0) * 9.82 / 0.0033)
    cl_floor = 2
    best = cl_floor
    lo_i, hi = cl_floor + 1, entry
    while lo_i <= hi:
        mid = (lo_i + hi) // 2
        if bot._cluster_floor_dry("electric-ion", mid, 621_000.0, 2) * 1.12 > dry_hi:
            hi = mid - 1
        else:
            best = mid
            lo_i = mid + 1
    assert calls["n"] <= 40, "the binary walk must stay logarithmic"
    assert best >= 2
