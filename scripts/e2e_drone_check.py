"""E2E check of the DRONE-F wire path against the ASGI gateway (no HTTP libs).

A researcher's scenario over the real websocket protocol: deploy a ship, open
the surface view, spawn a drone, wait for ISRU refuel + hop menu, dispatch it
with the `drone_travel` wire command, verify the command result and the
arrival on the OTHER planet's snapshot.
"""

from __future__ import annotations

import asyncio
import json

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
    planet = ship.planet_id

    # Open the surface view through the wire.
    ws.send_frame({"type": "view_planet", "planet_id": planet})
    await asyncio.sleep(0.2)
    world = [m for m in _texts(ws) if m.get("type") == "world_info"]
    assert world, "view_planet did not return world_info"

    # Spawn a research drone with the globally-unique id path.
    ws.send_frame({"type": "spawn"})
    await asyncio.sleep(0.2)
    surface = sim.get_surface(planet)
    surface.stored_kg["ore"] = 4000.0
    surface.stored_kg["silicates"] = 4000.0
    drone_id = f"drone-{sim._drone_counter:03d}"
    unit = surface.units.get(drone_id)
    assert unit is not None, f"spawn did not create {drone_id}: {list(surface.units)}"
    unit.energy_kwh = 12.0

    # Run ticks until the hop menu prices an affordable hop (ISRU refuels it).
    session = app.state.session
    menu = []
    for _ in range(6000):
        sim.step(1, extra_active_planet=planet)
        menu = sim.drone_hop_menu(planet, drone_id)
        if menu and menu[0]["affordable"]:
            break
    assert menu and menu[0]["affordable"], f"drone never got affordable: {menu[:1]}"
    target = menu[0]["planet_id"]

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
                      "fuel_after": round(arrived.fuel_kg, 1)})


def main() -> None:
    app = create_app(seed=42, tps=60.0, bots=1, runs_root="runs")
    _run(app, _scenario)


if __name__ == "__main__":
    main()
