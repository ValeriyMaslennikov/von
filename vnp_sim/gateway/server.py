"""sim-gateway: FastAPI+WS realtime transport (VIS-T01; PLAN.md 4.9, P7-T01 slice).

Serves the Godot viewer: static `world_info` once, then a `snapshot` stream at
the sim tick rate, plus client commands (pause/resume/step/spawn/set_speed/
restart). The client is a pure consumer — no simulation logic lives here or in
the client (invariant I-8). Pacing is done by an asyncio sleep OUTSIDE sim logic
(invariant I-5): with the gateway off, `SimEngine` remains byte-deterministic.

Transport robustness: the sim loop NEVER awaits socket writes. Each client has
an outbox queue and a dedicated sender task; a dead/blocked socket can only
kill its own sender, never the tick loop. A failing tick or command is logged
and skipped — the stream must survive bad input.

Realtime command sequences are NOT part of the deterministic batch corpus
(invariant I-6 scope); this mode still writes its events under runs/realtime/
for observation, while the DOI-grade corpus comes from batch `demo` runs.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from vnp_sim.config import Settings
from vnp_sim.core.clock import SimClock
from vnp_sim.core.engine import SimEngine
from vnp_sim.core.events import EventBus, JsonlEventSink
from vnp_sim.core.rng import RngRegistry
from vnp_sim.lineage.db import LineageRecorder
from vnp_sim.protocol import PROTOCOL_VERSION, Command
from vnp_sim.world import deposits as deposits_mod
from vnp_sim.world.state import WorldState

DEFAULT_TPS = 10.0
MIN_TPS = 0.5
MAX_TPS = 60.0
OUTBOX_MAX = 128  # snapshots buffered per client before it is dropped as too slow

log = structlog.get_logger("vnp_sim.gateway")


def _world_info(world: WorldState) -> dict[str, Any]:
    """Static planet description, sent once per world (viewer builds the scene)."""
    fields = [
        {
            "id": field.id,
            "kind": field.kind,
            "color": deposits_mod.KIND_COLOR_HEX[field.kind],
            "hardness": field.hardness,
            "concentration": field.concentration,
            "center": [field.center[0], field.center[1]],
        }
        for field in world.deposit_fields
    ]
    return {
        "type": "world_info",
        "protocol_version": PROTOCOL_VERSION,
        "size": world.size,
        "heights": [[round(float(v), 4) for v in row] for row in world.heights],
        "terrain": world.terrain.tolist(),
        "deposit_ids": world.deposit_ids.tolist(),
        "deposit_fields": fields,
        "landing_site": [world.landing_site[0], world.landing_site[1]],
    }


class Client:
    """One connected viewer: socket + bounded outbox fed by the tick loop."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.outbox: asyncio.Queue[str] = asyncio.Queue(maxsize=OUTBOX_MAX)

    def offer(self, message: str) -> bool:
        """Non-blocking enqueue; False if the client is too slow (dropped)."""
        try:
            self.outbox.put_nowait(message)
            return True
        except asyncio.QueueFull:
            return False


class SimSession:
    """Owns the live world + engine + corpus sink; restarts rebuild everything."""

    def __init__(
        self,
        *,
        seed: int,
        tps: float,
        drone: bool,
        runs_root: Path,
    ) -> None:
        self.tps = float(tps)
        self.paused = False
        self.spawn_drone = drone
        self.runs_root = Path(runs_root) / "realtime"
        self._sink: JsonlEventSink | None = None
        self._build(seed)

    def _build(self, seed: int) -> None:
        self.settings = Settings(EPISODE_SEED=int(seed))
        self.bus = EventBus()
        self.world = WorldState(RngRegistry(self.settings.EPISODE_SEED), self.settings.WORLD_SIZE)
        if self.spawn_drone:
            self.world.spawn_unit()
        self.engine = SimEngine(
            settings=self.settings,
            world=self.world,
            bus=self.bus,
            clock=SimClock(),
        )
        self.world_info = _world_info(self.world)
        self._open_corpus()

    def restart(self, seed: int | None = None) -> None:
        """New episode: fresh world/engine/bus + a fresh corpus file."""
        self._close_corpus()
        self._build(seed if seed is not None else self.settings.EPISODE_SEED)
        self.paused = False

    def _open_corpus(self) -> None:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        run_dir = self.runs_root / f"{ts}-seed{self.settings.EPISODE_SEED}"
        self._sink = JsonlEventSink(run_dir / "events.jsonl")
        self._lineage = LineageRecorder(run_dir / "lineage.db")
        self.bus.subscribe(self._sink)
        self.bus.subscribe(self._lineage)

    def _close_corpus(self) -> None:
        if self._sink is not None:
            self.bus.unsubscribe(self._sink)
            self._sink.close()
            self._sink = None
        if getattr(self, "_lineage", None) is not None:
            self.bus.unsubscribe(self._lineage)
            self._lineage.close()
            self._lineage = None


def _snapshot_msg(session: SimSession) -> str:
    snap = session.world.full_snapshot()
    return json.dumps(
        {
            "type": "snapshot",
            "protocol_version": PROTOCOL_VERSION,
            "paused": session.paused,
            "tps": session.tps,
            **snap.model_dump(),
        }
    )


def _broadcast(app: FastAPI, message: str) -> None:
    """Enqueue for every client; never blocks the caller (socket I/O is elsewhere)."""
    for client in list(app.state.clients):
        if not client.offer(message):
            app.state.clients.discard(client)


def _broadcast_snapshot(app: FastAPI) -> None:
    _broadcast(app, _snapshot_msg(app.state.session))


async def _client_sender(app: FastAPI, client: Client) -> None:
    """Dedicated writer task: the only place that awaits socket sends."""
    try:
        while True:
            message = await client.outbox.get()
            await client.ws.send_text(message)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # dead/blocked socket: drop this client only
        log.info("client_sender_dropped", error=str(exc))
        app.state.clients.discard(client)


async def _apply_command(app: FastAPI, cmd: Command) -> None:
    session: SimSession = app.state.session
    if cmd.type == "pause":
        session.paused = True
    elif cmd.type == "resume":
        session.paused = False
    elif cmd.type == "step":
        if session.paused:
            session.engine.step_once()
    elif cmd.type == "spawn":
        session.world.spawn_unit()
    elif cmd.type == "set_speed":
        if cmd.ticks_per_second is not None:
            session.tps = min(max(float(cmd.ticks_per_second), MIN_TPS), MAX_TPS)
    elif cmd.type == "restart":
        session.restart(cmd.seed)
        _broadcast(app, json.dumps(session.world_info))  # scene rebuild
    _broadcast_snapshot(app)


async def _run_loop(app: FastAPI) -> None:
    """Drive the sim at the requested rate; process commands between ticks.

    The loop must survive anything a client can throw at it: a failing tick
    or command is logged and skipped, never allowed to kill the stream.
    """
    while True:
        try:
            while not app.state.queue.empty():
                cmd = app.state.queue.get_nowait()  # sync: never block the loop
                await _apply_command(app, cmd)
            session: SimSession = app.state.session
            if not session.paused:
                session.engine.step_once()
                _broadcast_snapshot(app)
        except Exception as exc:
            log.error("gateway_loop_error", error=str(exc))
        await asyncio.sleep(1.0 / app.state.session.tps)


def create_app(
    *,
    seed: int = 42,
    tps: float = DEFAULT_TPS,
    drone: bool = True,
    runs_root: Path = Path("runs"),
) -> FastAPI:
    """Build the gateway app (VIS-T01). Batch mode never imports this module."""
    app = FastAPI(title="vnp-sim gateway", version="0.0.2")
    app.state.session = SimSession(seed=seed, tps=tps, drone=drone, runs_root=runs_root)
    app.state.clients: set[Client] = set()
    app.state.queue: asyncio.Queue[Command] = asyncio.Queue()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(_run_loop(app))
        yield
        task.cancel()
        for client in list(app.state.clients):
            client.outbox.put_nowait("")  # nudge senders so they can exit
        app.state.session._close_corpus()

    app.router.lifespan_context = lifespan

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        s: SimSession = app.state.session
        return {
            "ok": True,
            "tick": s.world.tick,
            "paused": s.paused,
            "tps": s.tps,
            "units": len(s.world.units),
            "clients": len(app.state.clients),
        }

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        session: SimSession = app.state.session
        client = Client(ws)
        sender = asyncio.create_task(_client_sender(app, client))
        app.state.clients.add(client)
        client.offer(json.dumps(session.world_info))
        client.offer(_snapshot_msg(session))
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    cmd = Command.model_validate_json(raw)
                except ValidationError as exc:
                    client.offer(json.dumps({"type": "error", "detail": exc.errors()}))
                    continue
                await app.state.queue.put(cmd)
        except WebSocketDisconnect:
            pass
        finally:
            app.state.clients.discard(client)
            sender.cancel()

    return app


def run_gateway(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    seed: int = 42,
    tps: float = DEFAULT_TPS,
    drone: bool = True,
    log_level: str = "INFO",
) -> None:
    """Console entry: `python -m vnp_sim gateway`."""
    import logging

    import uvicorn

    logging.getLogger("uvicorn").setLevel(log_level.upper())
    app = create_app(seed=seed, tps=tps, drone=drone)
    print("vnp-sim gateway (VIS-T01)")
    print(f"  websocket : ws://{host}:{port}/ws")
    print(f"  health     : http://{host}:{port}/api/health")
    print(f"  seed={seed} tps={tps} drone={'on' if drone else 'off'}")
    print("  viewer     : start dist/VonViewer.exe — it connects automatically")
    # ws="wsproto": uvicorn's `websockets`-based impl drops client->server
    # frames with websockets>=17 (verified 2026-11-29); wsproto is stable here.
    uvicorn.run(app, host=host, port=port, log_level=log_level.lower(), ws="wsproto")
