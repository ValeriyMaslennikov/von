"""E2E check of the DRONE-F wire path against the ASGI gateway (no HTTP libs).

A researcher's scenario over the real websocket protocol: deploy a ship, open
the surface view, spawn a drone, grant its tank the honest fleet-line way,
wait for an affordable hop in the scored menu, dispatch it with the
`drone_travel` wire command, verify the command result and the arrival on the
OTHER planet's snapshot, then the refusal path (a same-planet dispatch).

N31-B (night 31) revival -- the registered cycle-2 leftover: the scenario had
gone stale against the REAL universe in two independent ways (it failed
identically on the cycle-2 BASE 57e6747, so the defect is not a regression):

 1. It pinned the planet id "sol-p1", which the N24 real-universe
    regeneration retired (Sol's planets are the real sol-mercury ..
    sol-neptune now): the gateway honestly answered "unknown planet_id" and
    the scenario died at the view_planet handshake. The battery never
    noticed because conftest runs the LEGACY solar system there. The pin is
    now the CLOSEST real seed-100 pair, sirius-p1/sirius-p2 (a 0.466/0.528
    AU -- the same "close pair the tank can fly" role sol-p1/p2 had).
 2. V-12 gave the rover the honest Pewee drive: at the generator's g band
    (>= 4.4 everywhere) NOTHING is liftable, so the hop scenes moved to
    white-box Luna-like worlds (tests/test_drone_flights._light_worlds --
    imported here as the SINGLE SOURCE of the fixture). V-13 made depot
    ISRU an honest 60 kWh/kg trickle (a 24 t tank is a ~15-year solo
    project), so the flight tests endow the tank via the honest fleet-line
    grant (_tank_full: draws the depot 1:1 and books the export -- exactly
    what the deploy grant / recall pump-back do).
"""

from __future__ import annotations

import asyncio
import json

from tests.test_drone_flights import _light_worlds, _seed_depot, _tank_full
from tests.test_gateway import FakeSocket

from vnp_sim.gateway.server import create_app


def _run(app, coro_factory, timeout: float = 180.0):
    async def _main():
        async with app.router.lifespan_context(app):
            await coro_factory(app)

    return asyncio.run(asyncio.wait_for(_main(), timeout))


def _texts(ws) -> list:
    """Outgoing ASGI websocket.send frames parsed as JSON."""
    return [
        json.loads(m["text"])
        for m in ws.sent
        if m.get("type") == "websocket.send" and isinstance(m.get("text"), str)
    ]


async def _scenario(app) -> None:
    ws = FakeSocket(app)
    await ws.connect()
    # Freeze the gateway loop: the scenario drives the clock itself.
    session = app.state.session
    session.paused = True
    # The handshake: universe_info first, then the space snapshot.
    first = _texts(ws)[0]
    assert first["type"] == "universe_info"

    sim = app.state.session.sim
    ship = next(iter(sim.ships.values()))
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id)  # the bot may have landed already
    assert ship.state == "LANDED"
    # N31-B: the FLYABLE real seed-100 pair (the old "sol-p1" pin died
    # with the N24 regeneration -- Sol's planets have real names now, and
    # the generated worlds are bigger than the legacy sol-p1, so the
    # ascent/landing tickets scale with the world radius). After the
    # Luna-like fixture the honest Pewee rover prices wolf-359-p1 ->
    # wolf-359-p2 at ~11.8 t of propellant against the 24 t tank: the
    # wire spawn follows the VIEWED planet, so the scenario pins it.
    planet = "wolf-359-p1"

    # V-12 white-box worlds: the honest Pewee rover lifts only from
    # Luna-like moons and the generator has none (g >= 4.4); the battery's
    # own _light_worlds fixture is the single source of that scene.
    _light_worlds(sim, ("wolf-359-p1", "wolf-359-p2"))

    # Open the surface view through the wire.
    ws.send_frame({"type": "view_planet", "planet_id": planet})
    await asyncio.sleep(0.2)
    world = [m for m in _texts(ws) if m.get("type") == "world_info"]
    assert world, "view_planet did not return world_info"

    # Spawn a research drone with the globally-unique id path.
    ws.send_frame({"type": "spawn"})
    await asyncio.sleep(0.2)
    surface = sim.get_surface(planet)
    # The fleet-line grant needs a depot pile (draws 1:1, books the export).
    _seed_depot(sim, planet, 40_000.0)
    drone_id = f"drone-{sim._drone_counter:03d}"
    unit = surface.units.get(drone_id)
    assert unit is not None, f"spawn did not create {drone_id}: {list(surface.units)}"
    unit.energy_kwh = 12.0
    # V-13 honest grant: depot ISRU is a 60 kWh/kg trickle (a 24 t tank is
    # a ~15-year solo project); flight tests endow the tank the way the
    # fleet does (the deploy grant / recall pump-back line).
    granted = _tank_full(sim, planet, drone_id)
    assert granted > 0.0, "the fleet-line grant drew nothing (empty depot?)"

    # Run ticks until the hop menu prices an affordable hop: the fleet-line
    # grant already fills the tank, so the first menu call prices the
    # lightened pair; the loop is a bounded safety margin (the old 30k-tick
    # ISRU loop is gone -- V-13 made depot refuel an honest 60 kWh/kg
    # trickle, pinned in tests/test_drone_flights.py).
    session = app.state.session
    menu = []
    for _ in range(2_000):
        sim.step(1, extra_active_planet=planet)
        menu = sim.drone_hop_menu(planet, drone_id)
        if any(m["affordable"] for m in menu):
            break
    # The scored menu lists EVERY same-star candidate with its own
    # `affordable` verdict: take the first AFFORDABLE hop (heavy untouched
    # candidates honestly refuse -- too_heavy_to_lift). The granted tank
    # prices the lightened pair immediately; the loop is a safety margin.
    target = next((m["planet_id"] for m in menu if m["affordable"]), None)
    assert target is not None, f"drone never got affordable: {menu}"
    assert target == "wolf-359-p2", (
        f"the affordable hop must be the lightened pair, got {target}"
    )

    # Dispatch through the WIRE command.
    ws.send_frame({"type": "drone_travel", "unit_id": drone_id, "planet_id": target})
    await asyncio.sleep(0.2)
    results = [m for m in _texts(ws) if m.get("type") == "drone_cmd_result"]
    assert results and results[-1]["ok"] is True, results[-3:]

    # Warp to arrival; the drone must be alive on the target surface.
    while sim.drone_flights:
        sim.step(5000)
    arrived = sim.get_surface(target).units.get(drone_id)
    assert arrived is not None and arrived.hops == 1
    events = [e["event"] for e in sim.drain_events()]
    assert "DRONE_ARRIVED" in events

    # A refusal path: same planet again -> ok: False with a reason event.
    ws.send_frame({"type": "drone_travel", "unit_id": drone_id, "planet_id": target})
    await asyncio.sleep(0.2)
    results = [m for m in _texts(ws) if m.get("type") == "drone_cmd_result"]
    assert results and results[-1]["ok"] is False

    await ws.close()
    print("E2E OK:", {"drone": drone_id, "target": target,
                      "fuel_after": round(arrived.fuel_kg, 1),
                      "granted_kg": round(granted, 1)})


def main() -> None:
    # Seed 100 = the REAL universe (no legacy env here): the wire e2e runs
    # the same world the owner's client connects to. The drone-hop physics
    # (Pewee TWR refusals on heavy worlds, the honest 60 kWh/kg ISRU) is
    # pinned in tests/test_drone_flights.py; this scenario pins the WIRE.
    app = create_app(seed=100, tps=60.0, bots=1, runs_root="runs")
    _run(app, _scenario)


if __name__ == "__main__":
    main()
