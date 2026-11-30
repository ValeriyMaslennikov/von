"""Gateway tests: in-process ASGI-level E2E, no HTTP server (ASTRO A-T04)."""

from __future__ import annotations

import asyncio
import json

from vnp_sim.gateway.server import create_app


def _run(app, coro_factory, timeout: float = 60.0):
    """Run `coro_factory(app)` with the app's lifespan active."""

    async def _main():
        async with app.router.lifespan_context(app):
            await coro_factory(app)

    return asyncio.run(asyncio.wait_for(_main(), timeout))


class FakeSocket:
    """Raw ASGI websocket client: injects frames, records outgoing messages."""

    def __init__(self, app) -> None:
        self.app = app
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.sent: list[dict] = []

    async def receive(self):
        return await self.incoming.get()

    async def send(self, message: dict) -> None:
        self.sent.append(message)

    async def connect(self) -> None:
        self.task = asyncio.create_task(self.app(self._scope(), self.receive, self.send))
        self.incoming.put_nowait({"type": "websocket.connect"})
        for _ in range(100):
            if self.sent:
                assert self.sent[0]["type"] == "websocket.accept"
                return
            await asyncio.sleep(0.02)
        raise AssertionError("websocket was not accepted")

    def send_frame(self, payload: dict) -> None:
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(payload)})

    async def close(self) -> None:
        self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.sleep(0.05)

    def texts(self) -> list[dict]:
        out = []
        for m in self.sent:
            if m.get("type") == "websocket.send" and "text" in m:
                out.append(json.loads(m["text"]))
        return out

    async def wait_for(self, predicate, tries: int = 400, delay: float = 0.03):
        for _ in range(tries):
            matches = [t for t in self.texts() if predicate(t)]
            if matches:
                return matches[-1]
            await asyncio.sleep(delay)
        raise AssertionError("no matching message arrived")

    @staticmethod
    def _scope() -> dict:
        return {
            "type": "websocket",
            "path": "/ws",
            "headers": [],
            "query_string": b"",
            "subprotocols": [],
            "client": ("127.0.0.1", 1),
            "server": ("127.0.0.1", 8765),
        }


async def _test_full_lifecycle(app) -> None:
    sock = FakeSocket(app)
    await sock.connect()

    # 1) universe_info first: 10 real stars, seeded planets, then space snapshot.
    info = await sock.wait_for(lambda m: m["type"] == "universe_info")
    assert len(info["stars"]) == 10
    assert info["stars"][0]["id"] == "sol"
    assert len(info["planets"]) >= 20
    first_space = await sock.wait_for(lambda m: m["type"] == "space_snapshot")
    assert first_space["ship"]["state"] == "ORBITING"
    assert first_space["ship"]["star_id"] == "sol"

    # 2) deploy -> terrain world_info + surface snapshots with the rover.
    sock.send_frame({"type": "deploy"})
    world = await sock.wait_for(lambda m: m["type"] == "world_info")
    assert world["size"] == 64
    surf = await sock.wait_for(
        lambda m: m["type"] == "snapshot" and m.get("mode") == "surface"
    )
    assert surf["planet_id"] == first_space["ship"]["planet_id"]
    assert any(u["id"] == "rover-01" for u in surf["units"])

    # 3) surface commands still work (pause/step/spawn/set_speed).
    sock.send_frame({"type": "pause"})
    await sock.wait_for(lambda m: m.get("paused") is True)
    sock.send_frame({"type": "spawn"})
    await sock.wait_for(lambda m: m["type"] == "snapshot" and len(m["units"]) == 2)
    sock.send_frame({"type": "set_speed", "ticks_per_second": 30})
    await sock.wait_for(lambda m: m.get("tps") == 30.0)
    sock.send_frame({"type": "resume"})

    # 4) recall -> back to space mode; rover boards safely.
    sock.send_frame({"type": "recall"})
    space = await sock.wait_for(
        lambda m: m["type"] == "space_snapshot" and m["ship"]["state"] == "ORBITING"
    )
    assert space["ship"]["rover_available"] is True

    # 5) travel to Alpha Centauri -> transit -> arrival at its best planet.
    sock.send_frame({"type": "travel_to", "star_id": "alpha-cen"})
    transit = await sock.wait_for(
        lambda m: m["type"] == "space_snapshot" and m["ship"]["state"] == "TRANSIT"
    )
    assert transit["ship"]["transit_years"] > 20  # ~22 y at 0.2c (real physics)
    arrived = await sock.wait_for(
        lambda m: m["type"] == "space_snapshot"
        and m["ship"]["state"] == "ORBITING"
        and m["ship"]["star_id"] == "alpha-cen",
        tries=1500,
    )
    assert arrived["ship"]["planet_id"].startswith("alpha-cen-p")
    assert arrived["years"] > 21  # the flight consumed real simulated years

    # 6) deploy on the new planet: a DIFFERENT surface (its own seed).
    sock.send_frame({"type": "deploy"})

    def _second_world_info(m: dict) -> bool:
        return m["type"] == "world_info" and len(
            [t for t in sock.texts() if t["type"] == "world_info"]
        ) >= 2

    world2 = await sock.wait_for(_second_world_info)
    assert world2["terrain"] != world["terrain"]  # per-planet generation
    await sock.wait_for(
        lambda m: m["type"] == "snapshot"
        and m.get("planet_id", "").startswith("alpha-cen-p")
    )

    # 7) invalid command -> typed error; loop survives client death.
    sock.send_frame({"type": "warp_to_mars"})
    await sock.wait_for(lambda m: m["type"] == "error")
    await sock.close()
    tick_before = app.state.session.sim.tick
    await asyncio.sleep(0.3)
    assert app.state.session.sim.tick > tick_before


def test_gateway_full_lifecycle() -> None:
    app = create_app(seed=123, tps=50.0)
    _run(app, _test_full_lifecycle)


async def _test_step_only_when_paused(app) -> None:
    session = app.state.session
    session.paused = True
    sock = FakeSocket(app)
    await sock.connect()
    tick0 = session.sim.tick
    await asyncio.sleep(0.2)
    assert session.sim.tick == tick0  # paused: nothing advances
    sock.send_frame({"type": "step"})
    await sock.wait_for(lambda m: m.get("tick") == tick0 + 1)
    assert session.sim.tick == tick0 + 1


def test_gateway_step_only_when_paused() -> None:
    app = create_app(seed=5, tps=50.0)
    _run(app, _test_step_only_when_paused)
