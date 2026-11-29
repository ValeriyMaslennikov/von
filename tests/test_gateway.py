"""Gateway tests: in-process ASGI-level E2E, no HTTP server needed (VIS-T01)."""

from __future__ import annotations

import asyncio
import json

from vnp_sim.gateway.server import create_app


def _run(app, coro_factory, timeout: float = 10.0):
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


async def _test_commands_flow(app) -> None:
    app.state.session.paused = False
    sock = FakeSocket(app)
    await sock.connect()
    await asyncio.sleep(0.3)  # let the loop tick a few times

    texts = sock.texts()
    kinds = [t["type"] for t in texts]
    assert kinds[0] == "world_info"
    assert kinds[1] == "snapshot"
    assert sum(1 for k in kinds if k == "snapshot") >= 3  # stream is flowing

    # pause -> next snapshot reflects it
    sock.send_frame({"type": "pause"})
    for _ in range(100):
        await asyncio.sleep(0.02)
        snaps = [t for t in sock.texts() if t["type"] == "snapshot"]
        if snaps and snaps[-1]["paused"] is True:
            break
    assert app.state.session.paused is True

    # spawn -> unit count grows in the next snapshot
    sock.send_frame({"type": "spawn"})
    for _ in range(100):
        await asyncio.sleep(0.02)
        snaps = [t for t in sock.texts() if t["type"] == "snapshot"]
        if snaps and len(snaps[-1]["units"]) == 1:
            break
    assert len(app.state.session.world.units) == 1

    # set_speed -> tps reflected
    sock.send_frame({"type": "set_speed", "ticks_per_second": 30})
    for _ in range(100):
        await asyncio.sleep(0.02)
        if sock.texts() and sock.texts()[-1].get("tps") == 30.0:
            break
    assert app.state.session.tps == 30.0

    # invalid command -> typed error message, stream continues
    n_before = len(sock.sent)
    sock.send_frame({"type": "warp_to_mars"})
    for _ in range(100):
        await asyncio.sleep(0.02)
        errs = [t for t in sock.texts() if t["type"] == "error"]
        if errs:
            break
    assert errs, "invalid command must produce an error message"
    assert len(sock.sent) > n_before

    # resume -> sim ticks again
    tick_frozen = app.state.session.world.tick
    sock.send_frame({"type": "resume"})
    for _ in range(100):
        await asyncio.sleep(0.02)
        if app.state.session.world.tick > tick_frozen:
            break
    assert app.state.session.world.tick > tick_frozen

    # client death must not kill the loop
    await sock.close()
    tick_before = app.state.session.world.tick
    await asyncio.sleep(0.3)
    assert app.state.session.world.tick > tick_before


def test_gateway_ws_command_flow() -> None:
    app = create_app(seed=123, tps=50.0, drone=False)
    _run(app, _test_commands_flow)


async def _test_step_only_when_paused(app) -> None:
    session = app.state.session
    session.paused = True
    sock = FakeSocket(app)
    await sock.connect()
    tick0 = session.world.tick
    await asyncio.sleep(0.2)
    assert session.world.tick == tick0  # paused: no ticking

    sock.send_frame({"type": "step"})
    for _ in range(100):
        await asyncio.sleep(0.02)
        if session.world.tick == tick0 + 1:
            break
    assert session.world.tick == tick0 + 1  # exactly one step


def test_gateway_step_only_when_paused() -> None:
    app = create_app(seed=5, tps=50.0, drone=False)
    _run(app, _test_step_only_when_paused)
