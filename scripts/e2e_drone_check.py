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
    # The drone scenario runs on sol-p1 (the pinned close pair p1<->p2):
    # the gateway's bot ship lands wherever the seed puts it, and from a
    # far planet EVERY hop is past the 24 t tank (the QA night 2026-12-16
    # observed 38-39 km/s tickets from the bot's landing site). The wire
    # spawn follows the VIEWED planet, so the scenario pins the view.
    planet = "sol-p1"

    # Open the surface view through the wire.
    ws.send_frame({"type": "view_planet", "planet_id": planet})
    await asyncio.sleep(0.2)
    world = [m for m in _texts(ws) if m.get("type") == "world_info"]
    assert world, "view_planet did not return world_info"

    # Spawn a research drone with the globally-unique id path.
    ws.send_frame({"type": "spawn"})
    await asyncio.sleep(0.2)
    surface = sim.get_surface(planet)
    # 40 t piles: the modern p1->p2 Hohmann (~12 km/s, 18.5 t of fuel on
    # seed 100) needs far more propellant than the 2026-12-04 pair priced
    # (the 4 t seed predates the galaxy regeneration -- the QA night found
    # the drone starving at 8 t of fuel with the old pile).
    surface.stored_kg["ore"] = 40_000.0
    surface.stored_kg["silicates"] = 40_000.0
    drone_id = f"drone-{sim._drone_counter:03d}"
    unit = surface.units.get(drone_id)
    assert unit is not None, f"spawn did not create {drone_id}: {list(surface.units)}"
    unit.energy_kwh = 12.0

    # Run ticks until the hop menu prices an affordable hop (ISRU refuels it).
    session = app.state.session
    menu = []
    # 30 k ticks: the modern pair prices ~17.8 t of propellant and the G0
    # ISRU loop converts honestly (~2-10 kg/tick from the depot pile) --
    # the 2026-12-04 budget of 6 k ticks filled the OLD 2.6 t ticket and
    # cannot fill this one (the QA night watch: 10.7 t after 6 k ticks).
    for _ in range(30_000):
        sim.step(1, extra_active_planet=planet)
        menu = sim.drone_hop_menu(planet, drone_id)
        if any(m["affordable"] for m in menu):
            break
    # The scored menu lists EVERY same-star candidate with its own
    # `affordable` verdict: take the first AFFORDABLE hop, not blindly the
    # first item (the QA night 2026-12-16: on seed 100 the first candidate
    # is a far hop the tank can never price -- the affordable one sits
    # further down the menu).
    target = next((m["planet_id"] for m in menu if m["affordable"]), None)
    assert target is not None, f"drone never got affordable: {menu}"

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
    # Seed 100 = the hop-carrying seed (tests/test_drone_flights.py): a CLOSE
    # Sol pair whose Hohmann ticket fits the drone's 24 t tank. The QA night
    # 2026-12-16 found the old seed 42 scenario stale: the regenerated galaxy
    # prices the p1->p2 Hohmann at ~29 km/s -- 161 t of fuel, far past the
    # tank, so the drone could NEVER become affordable and the e2e was
    # unrunnable. Same wire path, a seed the physics can fly.
    app = create_app(seed=100, tps=60.0, bots=1, runs_root="runs")
    _run(app, _scenario)


if __name__ == "__main__":
    main()
