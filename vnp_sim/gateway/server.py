"""sim-gateway: FastAPI+WS realtime transport (ASTRO A-T04; VIS-T01 successor).

Drives the multi-scale SimState (universe + focused surface, decision 16):
- space mode: star map data once (`universe_info`), then `space_snapshot` at the
  tick rate; while IN_TRANSIT the clock advances in warp strides so the flight
  is real sim time (planets orbit visibly fast) — spec 8.1/22;
- surface mode: the existing `world_info` + snapshot stream for the planet the
  rover works on;
- commands: pause/resume/step/restart/set_speed/spawn (surface only) plus the
  ship lifecycle travel_to/deploy/recall.

Transport robustness (unchanged): per-client outbox + sender task; the tick
loop never awaits sockets; a failing tick/command is logged and skipped.
Batch determinism (I-6) is defined on demo runs; gateway runs write an
observation corpus under runs/realtime/.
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

from vnp_sim.core.events import EventBus, JsonlEventSink, SimEvent
from vnp_sim.lineage.db import LineageRecorder
from vnp_sim.protocol import PROTOCOL_VERSION, Command, UniverseInfo
from vnp_sim.universe.catalog import SPECTRAL_COLOR_HEX, TICKS_PER_YEAR
from vnp_sim.universe.sim import SHIP_ID, WARP_TICKS_PER_STEP, SimState
from vnp_sim.world import deposits as deposits_mod

DEFAULT_TPS = 10.0
MIN_TPS = 0.5
MAX_TPS = 60.0
OUTBOX_MAX = 128

log = structlog.get_logger("vnp_sim.gateway")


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
    """Owns the multi-scale sim + corpus sinks; restart rebuilds everything."""

    def __init__(self, *, seed: int, tps: float, runs_root: Path) -> None:
        self.tps = float(tps)
        self.paused = False
        self.runs_root = Path(runs_root) / "realtime"
        self.episode_id = f"rt-{seed}"
        self._sink: JsonlEventSink | None = None
        self._lineage: LineageRecorder | None = None
        self._build(seed)

    def _build(self, seed: int) -> None:
        self.seed = int(seed)
        self.bus = EventBus()
        self.sim = SimState.create(self.seed)
        self._open_corpus()

    def restart(self, seed: int | None = None) -> None:
        self._close_corpus()
        self._build(seed if seed is not None else self.seed)
        self.paused = False

    def _open_corpus(self) -> None:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        run_dir = self.runs_root / f"{ts}-seed{self.seed}"
        self._sink = JsonlEventSink(run_dir / "events.jsonl")
        self._lineage = LineageRecorder(run_dir / "lineage.db")
        self.bus.subscribe(self._sink)
        self.bus.subscribe(self._lineage)

    def _close_corpus(self) -> None:
        if self._sink is not None:
            self.bus.unsubscribe(self._sink)
            self._sink.close()
            self._sink = None
        if self._lineage is not None:
            self.bus.unsubscribe(self._lineage)
            self._lineage.close()
            self._lineage = None

    # ---------------- messages ----------------
    def universe_info(self) -> str:
        sim = self.sim
        stars = tuple(
            {
                "id": s.id,
                "name": s.name,
                "spectral": s.spectral,
                "color": SPECTRAL_COLOR_HEX[s.spectral],
                "mass_solar": s.mass_solar,
                "luminosity_solar": s.luminosity_solar,
                "distance_ly": s.distance_ly,
                "position": list(s.position_ly),
            }
            for s in sim.stars.values()
        )
        planets = tuple(
            {
                "id": p.id,
                "star_id": p.star_id,
                "name": p.name,
                "a_au": p.a_au,
                "period_years": p.period_years,
                "phase0_rad": p.phase0_rad,
                "orbit_r": round(p.a_au * 0.15, 4),
                "radius_km": p.radius_km,
                "temp_c": p.temp_c,
                "resource_rich": p.resource_rich,
            }
            for planets in sim.planets_by_star.values()
            for p in planets
        )
        return UniverseInfo(
            home_star_id="sol",
            stars=stars,  # type: ignore[arg-type]
            planets=planets,  # type: ignore[arg-type]
        ).model_dump_json()

    def snapshot_msg(self) -> str:
        sim = self.sim
        if sim.mode == "surface":
            planet = sim._ship_planet()
            star = sim.stars[sim.ship.star_id]
            snap = sim.get_surface(sim.ship.planet_id).full_snapshot()
            data = snap.model_dump()
            data.update(
                {
                    "type": "snapshot",
                    "protocol_version": PROTOCOL_VERSION,
                    "mode": "surface",
                    "paused": self.paused,
                    "tps": self.tps,
                    "star_name": star.name,
                    "planet_name": planet.name,
                    "planet_id": planet.id,
                }
            )
            return json.dumps(data)
        ship = sim.ship
        transit = ship.transit
        return json.dumps(
            {
                "type": "space_snapshot",
                "protocol_version": PROTOCOL_VERSION,
                "tick": sim.tick,
                "years": round(sim.tick / TICKS_PER_YEAR, 3),
                "paused": self.paused,
                "tps": self.tps,
                "ship": {
                    "id": SHIP_ID,
                    "state": ship.state,
                    "star_id": ship.star_id,
                    "planet_id": ship.planet_id,
                    "hold_kg": round(ship.hold_kg, 3),
                    "rover_available": ship.rover_available,
                    "position": [round(v, 4) for v in sim.ship_position()],
                    "transit_dist_ly": round(transit.dist_ly, 3) if transit else None,
                    "transit_years": round(transit.duration_years, 2) if transit else None,
                    "transit_v_max_kms": transit.v_max_kms if transit else None,
                    "arrival_tick": ship.arrival_tick if transit else None,
                },
            }
        )

    def surface_world_info(self) -> str | None:
        """Existing world_info payload for the focused surface (terrain build)."""
        if self.sim.mode != "surface":
            return None
        world = self.sim.get_surface(self.sim.ship.planet_id)
        fields = [
            {
                "id": f.id,
                "kind": f.kind,
                "color": deposits_mod.KIND_COLOR_HEX[f.kind],
                "hardness": f.hardness,
                "concentration": f.concentration,
                "center": [f.center[0], f.center[1]],
            }
            for f in world.deposit_fields
        ]
        return json.dumps(
            {
                "type": "world_info",
                "protocol_version": PROTOCOL_VERSION,
                "size": world.size,
                "heights": [[round(float(v), 4) for v in row] for row in world.heights],
                "terrain": world.terrain.tolist(),
                "deposit_ids": world.deposit_ids.tolist(),
                "deposit_fields": fields,
                "landing_site": [world.landing_site[0], world.landing_site[1]],
            }
        )


def _broadcast(app: FastAPI, message: str) -> None:
    for client in list(app.state.clients):
        if not client.offer(message):
            app.state.clients.discard(client)


async def _client_sender(app: FastAPI, client: Client) -> None:
    try:
        while True:
            message = await client.outbox.get()
            await client.ws.send_text(message)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # dead/blocked socket: drop this client only
        log.info("client_sender_dropped", error=str(exc))
        app.state.clients.discard(client)


def _publish_events(session: SimSession) -> None:
    """Drain sim events into the bus at their exact ticks (corpus, spec 8.2)."""
    for payload in session.sim.drain_events():
        event = dict(payload)
        tick = int(event.pop("tick", session.sim.tick))
        kind = event.pop("event")
        session.bus.publish(
            SimEvent(episode_id=session.episode_id, tick=tick, kind=kind, data=event)
        )


async def _apply_command(app: FastAPI, cmd: Command) -> None:
    session: SimSession = app.state.session
    sim = session.sim
    mode_before = sim.mode
    if cmd.type == "pause":
        session.paused = True
    elif cmd.type == "resume":
        session.paused = False
    elif cmd.type == "step":
        if session.paused:
            sim.step(1)
    elif cmd.type == "spawn":
        if sim.mode != "surface":
            _broadcast(app, json.dumps({"type": "error", "detail": "spawn requires surface mode"}))
        else:
            sim.get_surface(sim.ship.planet_id).spawn_unit()
    elif cmd.type == "set_speed":
        if cmd.ticks_per_second is not None:
            session.tps = min(max(float(cmd.ticks_per_second), MIN_TPS), MAX_TPS)
    elif cmd.type == "restart":
        session.restart(cmd.seed)
        _broadcast(app, session.universe_info())
    elif cmd.type == "deploy":
        sim.deploy()
    elif cmd.type == "recall":
        sim.recall()
    elif cmd.type == "travel_to":
        if cmd.star_id is None:
            _broadcast(app, json.dumps({"type": "error", "detail": "star_id required"}))
        else:
            sim.travel_to(cmd.star_id)
    _publish_events(session)
    # Surface entered: every client needs the terrain before surface snapshots.
    if sim.mode == "surface" and mode_before != "surface":
        info = session.surface_world_info()
        if info:
            _broadcast(app, info)
    _broadcast(app, session.snapshot_msg())


async def _run_loop(app: FastAPI) -> None:
    """Drive the sim; warp strides while in transit so flights take seconds."""
    while True:
        try:
            while not app.state.queue.empty():
                cmd = app.state.queue.get_nowait()  # sync: never block the loop
                await _apply_command(app, cmd)
            session: SimSession = app.state.session
            if not session.paused:
                sim = session.sim
                stride = WARP_TICKS_PER_STEP if sim.ship.state == "TRANSIT" else 1
                sim.step(stride)
                _publish_events(session)
                _broadcast(app, session.snapshot_msg())
        except Exception as exc:
            log.error("gateway_loop_error", error=str(exc))
        session = app.state.session
        await asyncio.sleep(1.0 / session.tps)


def create_app(
    *,
    seed: int = 42,
    tps: float = DEFAULT_TPS,
    runs_root: Path = Path("runs"),
) -> FastAPI:
    """Build the gateway app. Batch mode never imports this module."""
    app = FastAPI(title="vnp-sim gateway", version="0.1.0")
    app.state.session = SimSession(seed=seed, tps=tps, runs_root=runs_root)
    app.state.clients: set[Client] = set()
    app.state.queue: asyncio.Queue[Command] = asyncio.Queue()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(_run_loop(app))
        yield
        task.cancel()
        for client in list(app.state.clients):
            client.outbox.put_nowait("")
        app.state.session._close_corpus()

    app.router.lifespan_context = lifespan

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        s: SimSession = app.state.session
        return {
            "ok": True,
            "tick": s.sim.tick,
            "years": round(s.sim.tick / TICKS_PER_YEAR, 3),
            "mode": s.sim.mode,
            "ship_state": s.sim.ship.state,
            "star": s.sim.ship.star_id,
            "tps": s.tps,
            "paused": s.paused,
            "clients": len(app.state.clients),
        }

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        session: SimSession = app.state.session
        client = Client(ws)
        sender = asyncio.create_task(_client_sender(app, client))
        app.state.clients.add(client)
        client.offer(session.universe_info())
        # A client joining mid-surface-session needs the terrain FIRST
        # (world_info is otherwise only broadcast on deploy).
        if session.sim.mode == "surface":
            info = session.surface_world_info()
            if info:
                client.offer(info)
        client.offer(session.snapshot_msg())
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
    log_level: str = "INFO",
) -> None:
    """Console entry: `python -m vnp_sim gateway`."""
    import logging

    import uvicorn

    logging.getLogger("uvicorn").setLevel(log_level.upper())
    app = create_app(seed=seed, tps=tps)
    print("vnp-sim gateway (ASTRO)")
    print(f"  websocket : ws://{host}:{port}/ws")
    print(f"  health     : http://{host}:{port}/api/health")
    print(f"  seed={seed} tps={tps} home=Sol")
    print("  viewer     : start VonViewer (via start_von.bat)")
    # ws="wsproto": uvicorn's `websockets`-based impl drops client->server
    # frames with websockets>=17 (verified 2026-11-29); wsproto is stable here.
    uvicorn.run(app, host=host, port=port, log_level=log_level.lower(), ws="wsproto")
