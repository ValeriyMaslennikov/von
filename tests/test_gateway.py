"""Gateway tests: in-process ASGI-level E2E, no HTTP server (ASTRO v3)."""

from __future__ import annotations

import asyncio
import json

import pytest

from vnp_sim.gateway.server import create_app
from vnp_sim.world import mapgen


def _run(app, coro_factory, timeout: float = 120.0):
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

    async def wait_for(self, predicate, tries: int = 600, delay: float = 0.03):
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


async def _test_autonomous_fleet_and_views(app) -> None:
    sock = FakeSocket(app)
    await sock.connect()

    # 1) universe + fleet of autonomous probes (no manual ship exists).
    info = await sock.wait_for(lambda m: m["type"] == "universe_info")
    assert len(info["stars"]) == 10
    first = await sock.wait_for(lambda m: m["type"] == "space_snapshot")
    assert all(s["is_bot"] for s in first["ships"])
    probe = first["ships"][0]
    # REALISM 2026-12-12: the honest NTP seed (NERVA quad pods, 900 t tank)
    assert probe["engine"] == "nuclear-thermal"
    assert probe["exhaust_velocity_kms"] == pytest.approx(8.72, abs=0.05)
    assert probe["gen"] == 1
    assert probe["fuel_cap_kg"] == 900_000.0
    probe_id = str(probe["id"])

    # 2) bots act on their own: one lands within a couple of decisions.
    def _any_landed() -> bool:
        return any(
            t["type"] == "space_snapshot"
            and any(s["state"] == "LANDED" for s in t["ships"])
            for t in sock.texts()
        )

    for _ in range(900):
        await asyncio.sleep(0.05)
        if _any_landed():
            break
    assert _any_landed(), "bots never landed on their own"

    # 3) time scale: the owner's slider drives sim-minutes per step.
    sock.send_frame({"type": "set_time_scale", "multiplier": 200.0})
    await sock.wait_for(lambda m: m.get("multiplier") == 200.0)
    sock.send_frame({"type": "set_time_scale", "multiplier": 60.0})
    await sock.wait_for(lambda m: m.get("multiplier") == 60.0)

    # 4) view_planet: the true-scale survey chart opens (map PNG included).
    some_planet = str(info["planets"][0]["id"])
    sock.send_frame({"type": "view_planet", "planet_id": some_planet})
    world = await sock.wait_for(lambda m: m["type"] == "world_info")
    assert world["width"] == 256 and world["height"] == 128
    assert world["map_meta"]["proj"] == "mercator"
    assert len(world["map_png"]) > 100_000
    surf = await sock.wait_for(
        lambda m: m["type"] == "snapshot" and m.get("planet_id") == some_planet
    )
    assert surf["planet_id"] == some_planet

    # 4b) view_region: the true-scale 3D section (one mining cell across,
    #     PATCH_N samples, per-subcell terrain codes + the sim's own ore field).
    landing = world["landing_site"]
    sock.send_frame({"type": "view_region", "cx": landing[0], "cy": landing[1]})
    region = await sock.wait_for(lambda m: m["type"] == "region_info")
    assert region["n"] == mapgen.PATCH_N
    assert abs(region["patch_km"] - region["cell_km"]) < 1e-6
    assert len(region["heights"]) == region["n"]
    assert len(region["heights"][0]) == region["n"]
    assert len(region["terrain"]) == region["n"]
    assert len(region["ore"]) == region["n"]
    assert region["landscape"] in ("hot", "icy", "rocky")
    assert region["sub_km"] > 0.0 and region["cell_km"] > 0.0

    # 5) programmatic control still exists for research/tests (not user UI).
    sock.send_frame({"type": "view_planet", "planet_id": None})
    await sock.wait_for(lambda m: m["type"] == "space_snapshot")
    sock.send_frame({"type": "recall", "ship_id": probe_id})
    err_or_snap = await sock.wait_for(
        lambda m: m["type"] in ("space_snapshot", "error"), tries=200
    )
    assert err_or_snap is not None  # refusal or snapshot: the loop survives

    # 6) invalid command -> typed error; loop survives client death.
    sock.send_frame({"type": "warp_to_mars"})
    await sock.wait_for(lambda m: m["type"] == "error")
    await sock.close()
    tick_before = app.state.session.sim.tick
    await asyncio.sleep(0.3)
    assert app.state.session.sim.tick > tick_before


def test_gateway_autonomous_fleet_and_views() -> None:
    app = create_app(seed=123, tps=50.0, bots=3)
    _run(app, _test_autonomous_fleet_and_views)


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
    app = create_app(seed=5, tps=50.0, bots=1)
    _run(app, _test_step_only_when_paused)
