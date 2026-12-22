"""sim-gateway: FastAPI+WS realtime transport (ASTRO v2; A-T04).

Drives the multi-scale SimState (universe + fleet + focused surface):
- space mode: `universe_info` once, then `space_snapshot` (the whole fleet,
  with per-ship transit data) at the tick rate; while any ship is IN_TRANSIT
  the clock advances in adaptive warp strides so every flight resolves in
  roughly half a minute of wall time while planets visibly orbit;
- surface mode: `world_info` + surface snapshots for the VIEWED planet
  (`view_planet` opens any planet's map; deploy auto-opens the landing site);
- commands: pause/resume/step/restart/set_speed/spawn (surface), the manual
  ship's travel_to/travel_to_planet/deploy/recall/build, spawn_bot, view_planet.

Transport robustness (night 25, slice A -- the owner's freeze report
«долгий прогон виснет намертво»): per-client outbox + sender task; the tick
loop never awaits sockets. A SLOW consumer is never discarded: on outbox
overflow Client.offer() sheds the OLDEST queued packets (realtime snapshots
are replaceable -- latest state wins); the old code permanently removed the
client while its socket stayed open, so the viewer froze forever. Only a
dead socket (the sender-task exception path) removes a client. The stride
of one beat is capped by the measured per-tick cost (BEAT_BUDGET_S) so a
single sim.step call cannot swallow the loop; high multipliers run many
capped beats and real_tps/overloaded keep the reported rate honest. The
additive `ai_chat` snapshot block rides only on content change or a ~1 Hz
heartbeat -- the key is OMITTED otherwise and the Godot client keeps the
previous block on a missing key. The additive `events_history` snapshot key
(N27-D) rides the same way (change/force only): a bounded 128-event ring
of the run's past so a console joining mid-run can seed its tape. A beat
that raises is skipped;
LOOP_ERROR_LIMIT consecutive failures log ONE loud structured traceback
while the loop keeps limping (/api/health stays alive for diagnosis; the
process is never crashed by a repeating error). Batch determinism (I-6)
is defined on demo runs; gateway runs write an observation corpus under
runs/realtime/. Wall-clock pacing lives HERE, in the gateway loop, OUTSIDE
the sim kernel (I-5 forbids clocks inside sim logic only).
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from vnp_sim.core.events import EventBus, JsonlEventSink, SimEvent
from vnp_sim.lineage.db import LineageRecorder
from vnp_sim.protocol import PROTOCOL_VERSION, Command, SimSpawnRequest
from vnp_sim.universe import sim as simmod
from vnp_sim.universe.catalog import SPECTRAL_COLOR_HEX
from vnp_sim.universe.sim import SimState
from vnp_sim.world import deposits as deposits_mod
from vnp_sim.world import mapgen as mapgen_mod

DEFAULT_TPS = 10.0
MIN_TPS = 0.5
MAX_TPS = 60.0
OUTBOX_MAX = 256
# Any transit resolves in ~this many gateway steps (wall seconds at 1 tps=1s).
TRANSIT_STEPS_TARGET = 240
# Honest-rate window (owner 2026-12-07): measured gateway steps/s over this
# many wall seconds go into the snapshot, so the viewer can tell the truth
# when the PC cannot keep the requested pace.
RATE_WINDOW_S = 1.0
# Below this fraction of the requested tps the session flags itself overloaded.
OVERLOAD_FRACTION = 0.90
# Night 25 (slice A) -- loop pacing. Wall time is allowed HERE, in the
# gateway loop, OUTSIDE the sim kernel (I-5 forbids clocks inside sim logic
# only). BEAT_BUDGET_S: the stride of one beat is capped so the EXPECTED
# sim.step call stays under this many seconds -- the loop must answer
# commands and ship snapshots several times per second at ANY multiplier
# (0.20 s gives ~5 responsive beats/s; the 0.15-0.25 s range is the agreed
# slice-A budget).
BEAT_BUDGET_S = 0.20
# EMA weight of the newest per-tick cost sample (0..1).
STEP_COST_EMA_W = 0.25
# Conservative warm-up prior (seconds per tick) until the first measured
# step replaces it: beat 1 runs at most int(BEAT_BUDGET_S / STEP_COST_SEED)
# ticks, so a huge slider cannot stall an unmeasured sim for tens of seconds.
STEP_COST_SEED = 0.02
# N36: the warp band's stride controller. One warp call starts at this
# stride and adapts multiplicatively toward FAST_BEAT_TARGET_S per call;
# the ladder measurements (night 36, mining fleet) put ~50k ticks at
# ~80 ms, so 50k is a safe, responsive start that immediately delivers
# ~1.2 years/s instead of the old ~0.005. The floor stays above
# simmod.WARP_FAST_THRESHOLD so the band never falls back into the
# per-tick slow path, and the ceiling keeps even a wild first overshoot
# bounded (a 5M stride measured 2.0 s -- recoverable in one beat).
FAST_STRIDE_START = 50_000
FAST_STRIDE_CEILING = 5_000_000
# Target wall cost of ONE warp call (80% of the beat budget: the loop
# still needs headroom for the snapshot build/broadcast inside the beat).
FAST_BEAT_TARGET_S = 0.8 * BEAT_BUDGET_S
# Consecutive failing beats before ONE loud structured diagnosis is logged
# (traceback included); the loop keeps limping, /api/health stays alive.
LOOP_ERROR_LIMIT = 50# N25 (TZ-AI-API): the AUTO-PILOT decision cadence, SIM ticks (I-5: no wall
# clocks inside the kernel; the gateway-side scheduler is the honest clock).
# Reuses the §58.5 manual cadence (scripts/ai_manual_server.py DECIDE_STRIDE
# = 3600 ticks) so a bound probe thinks on the same clock the owner's
# copy-paste loop used; wall time between decisions scales with the slider.
API_DECIDE_STRIDE_TICKS = 3600

# N26-C (TZ-SIM-MENU, night 26): the CONTROL PLANE. One sim = ONE PROCESS
# (an honest parallel run: no shared kernel state, zero risk to the
# determinism anchors). The gateway the client is connected to can spawn
# CHILD gateways as subprocesses and keeps their registry; children are
# full independent sims that answer their own /ws + /api/health.
CHILD_PORT_BASE = 8766  # the first child port (the primary lives on 8765)
CHILD_PORT_SCAN = 64  # how many ports to probe for a free one
# N27 acceptance finding (the live spawn check): a fresh galaxy child
# spends its first beats in the honest warp CATCH-UP (real_tps in the
# hundreds), and a /api/health probe must wait out one long beat --
# measured 4.5 s answers while uvicorn already logs 200 OK. The night-26
# window (15 s / 1.0 s per probe) killed HEALTHY children as "silent":
# every probe timed out client-side seconds before the response landed.
# Widened, no semantics change: the child is still owned, still killed
# on the honest deadline, the deadline is just above the real catch-up.
CHILD_HEALTH_TIMEOUT_S = 45.0  # the honest start-up window (uvicorn + build + catch-up)
CHILD_HEALTH_POLL_S = 0.25  # poll cadence inside the window
CHILD_HTTP_TIMEOUT_S = 5.0  # per-request HTTP timeout (one long beat, not more)
# N31-A: the lazy GET /api/sims probe for a child STILL INSIDE its startup
# window: one measured catch-up beat was 4.5 s (N27), so a fresh child
# gets a wider probe than the steady-state 5 s — «не отвечает» right
# after a successful spawn was a probe artifact, not a dead child.
CHILD_HEALTH_POLL_TIMEOUT_S = 10.0
# The repo root: the child runs `sys.executable -m vnp_sim` with this cwd so
# it works BOTH from the editable install and from a plain checkout.
_REPO_ROOT = Path(__file__).resolve().parents[2]
log = structlog.get_logger("vnp_sim.gateway")


def _port_listening(port: int) -> bool:
    """True when something already LISTENS on 127.0.0.1:port (occupied)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _fetch_json(url: str, timeout: float = CHILD_HTTP_TIMEOUT_S) -> dict | None:
    """GET url -> the parsed JSON dict, or None on ANY transport/parse
    failure (the lazy health probe of the control plane)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if not 200 <= int(getattr(resp, "status", 0)) < 300:
                return None
            raw = resp.read()
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _http_ok(url: str, timeout: float = CHILD_HTTP_TIMEOUT_S) -> bool:
    """True when the URL answers a 2xx JSON dict within `timeout`."""
    return _fetch_json(url, timeout) is not None


def _resolve_galaxy_params(
    galaxy_seed: int | None, galaxy_stars: int | None
) -> tuple[int | None, int]:
    """N26-C: resolve an EXPLICIT galaxy directive against the env defaults.

    galaxy_seed None -> the env path decides (galaxy_settings: the CLI
    default; VON_GALAXY_SEED=0/absent = mode off) -- the process
    environment is only READ, never mutated;
    galaxy_seed 0 -> mode OFF, overriding the env (the honest default
    universe: the real neighborhood);
    galaxy_seed > 0 -> mode ON with that seed, overriding the env.
    galaxy_stars: explicit wins, else the env value, else the 32 default;
    always clamped to the same honest 4..200 bounds as galaxy_settings.
    """
    from vnp_sim.universe.galaxy import galaxy_settings

    env_seed, env_stars = galaxy_settings()
    if galaxy_seed is None:
        seed_r: int | None = env_seed
    else:
        seed_r = int(galaxy_seed) if int(galaxy_seed) > 0 else None
    stars_r = (
        max(4, min(200, int(galaxy_stars)))
        if galaxy_stars is not None
        else env_stars
    )
    return seed_r, stars_r


class Client:
    """One connected viewer: socket + bounded outbox fed by the tick loop.

    Night 25 (slice A, owner bug «всё зависает»): a slow consumer is NEVER
    discarded any more. The old offer() returned False on a full outbox and
    _broadcast() then removed the client from the set -- the socket stayed
    open, the sim kept running, but the viewer never received another
    message: a permanently frozen UI that looked like a dead process (the
    fleet grows over minutes, snapshots grow, a slow socket overflows, and
    the first overflow was fatal). Realtime snapshots are REPLACABLE state:
    on overflow the OLDEST queued packets are shed until the newest one
    fits, so a slow viewer always converges to the LATEST state and lags by
    at most OUTBOX_MAX broadcasts. Only a dead socket (the _client_sender
    exception path) removes a client.
    """

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.outbox: asyncio.Queue[str] = asyncio.Queue(maxsize=OUTBOX_MAX)
        # Diagnostics: packets shed to keep this bounded outbox freshest-first.
        self.dropped: int = 0

    def offer(self, message: str) -> bool:
        """Non-blocking enqueue; sheds the OLDEST packets on overflow.

        Never drops a client for being slow (see class docstring): the
        newest message is always queued, the queue stays bounded, and the
        return value is always True (kept bool for the historical call
        contract; the discard path is gone).
        """
        while True:
            try:
                self.outbox.put_nowait(message)
                return True
            except asyncio.QueueFull:
                try:
                    self.outbox.get_nowait()
                except asyncio.QueueEmpty:  # pragma: no cover -- sync path
                    return False  # degenerate unbounded race; never observed
                self.dropped += 1


class _PreDecidedBackend:
    """One-shot backend that returns an envelope decided elsewhere.

    The N25 auto-pilot decides in a WORKER THREAD (the network call), then
    replays the envelope through ai.runtime.step -- the ONE accepted
    observe->validate->thoughts path -- instead of growing a second
    validation implementation. decide() ignores its observation: the
    envelope was built from a FRESH observation on the event loop."""

    def __init__(self, envelope: dict[str, Any]) -> None:
        self._envelope = envelope

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        return self._envelope


class SimSession:
    """Owns the multi-scale sim + corpus sinks; restart rebuilds everything."""

    def __init__(
        self,
        *,
        seed: int,
        tps: float,
        bots: int,
        bot_module: str,
        runs_root: Path,
        galaxy_seed: int | None = None,
        galaxy_stars: int | None = None,
    ) -> None:
        self.tps = float(tps)
        self.paused = False
        self.multiplier = 60.0  # sim minutes per gateway step (time slider)
        # Honest-rate telemetry (owner 2026-12-07): measured steps/s and the
        # overload verdict from the last RATE_WINDOW_S window of actual work.
        self.real_tps: float = float(tps)
        self.overloaded: bool = False
        self.view_planet: str | None = None
        self.runs_root = Path(runs_root) / "realtime"
        # N31-C (C2-6): the episode id is set per RUN in _build (tied to
        # the unique corpus dir) -- a restart is a NEW episode, the lineage
        # DB keys on (episode_id, id).
        self.episode_id = f"rt-{seed}"
        # N31-C (C2-1): the restart GENERATION -- in-flight auto-pilot
        # tasks capture it before their LLM await and re-check after:
        # a decision made against a REBUILT universe never executes.
        self._generation = 0
        self._bot_module = bot_module
        self._sink: JsonlEventSink | None = None
        self._lineage: LineageRecorder | None = None
        # N26-C (TZ-SIM-MENU): the RESOLVED universe mode of this session --
        # explicit parameters override the env when given (never mutate it);
        # None seed = the real neighborhood, >0 = the seeded galaxy mode.
        # restart() may change these; /api/sims publishes them.
        self.galaxy_seed, self.galaxy_stars = _resolve_galaxy_params(
            galaxy_seed, galaxy_stars
        )
        self._build(seed, bots, bot_module)

    def _build(self, seed: int, bots: int, bot_module: str) -> None:
        self._generation += 1  # N31-C: any in-flight LLM call of the OLD
        # run is dead on arrival; the task writes its honest cancel line.
        self.seed = int(seed)
        self.bots_started = int(bots)  # N26-C: /api/sims publishes the start
        self.bus = EventBus()
        # N26-C: the universe mode rides the session's RESOLVED params --
        # build_universe takes them EXPLICITLY (the env path stays for the
        # CLI; os.environ is never touched by a command).
        self.sim = SimState.create(
            self.seed,
            galaxy_seed=self.galaxy_seed,
            galaxy_stars=self.galaxy_stars,
        )
        # All ships are autonomous probes (owner: this is a research
        # instrument, not a game — no manually driven drones exist).
        if bots > 0:
            from vnp_sim.universe.bots import load_bot_class

            bot_class = load_bot_class(bot_module)
            for _ in range(bots):
                try:
                    self.sim.spawn_bot_ship(bot_class)
                except RuntimeError:
                    break
        self.view_planet = None
        self._open_corpus()
        # N31-C (C2-6): every (re)build is a NEW episode, tied to the
        # unique corpus dir (see _open_corpus) -- restarts of the same
        # seed no longer merge in episode-keyed lineage analysis.
        self.episode_id = self._corpus_dir.name
        # N31-C (C2-5): the event outbox is SESSION state (per run), not a
        # module global: two gateway apps in ONE process (the test
        # battery builds one app per test) must never broadcast each
        # other's sim_events, and a restart drops the dead run's packets.
        self._event_out = _EventOut()
        # N27-D (leftover 6): the bounded world-event history ring (session
        # state, NOT sim state). _build runs on __init__ AND restart, so a
        # rebuilt run starts with an empty ring -- the new run's past is not
        # the old run's past (the client resets its tape on the rebuild
        # through the same universe_info hook).
        self._events_history: list[dict] = []
        self._events_history_seq = 0
        self._events_history_ridden = 0
        # §58.9: the AI-chat state lives in the SESSION, never in the sim
        # state (the kernel/golden slice are untouched); restart clears it.
        self.ai_chats: dict[str, dict] = {}
        # Night 25 (slice A): pacing measurement for _capped_stride -- the
        # per-tick cost EMA starts at the conservative STEP_COST_SEED prior
        # and the first real measurement REPLACES it; a restart re-measures
        # the rebuilt fleet honestly.
        self.step_cost_ema = STEP_COST_SEED
        self.cost_measured = False
        # N36 (owner 2026-12-36: «двигаю ползунок — шкала не меняется,
        #   постоянно „не тянет“"): the WARP band keeps its own pacing.
        #   `fast_stride_cap` bounds one warp call so its expected wall
        #   cost stays under BEAT_BUDGET_S -- adapted multiplicatively per
        #   measured call. The slow-path per-tick EMA must NOT gate this
        #   band: a landed fleet's per-tick cost (~400 us) capped the
        #   stride at ~505 ticks, FOREVER below WARP_FAST_THRESHOLD=600,
        #   so the warp path never engaged and the sim crawled at
        #   ~0.005 years/s no matter the slider (measured, night 36:
        #   stride 50k costs 80 ms -> 1.2 years/s; the fast path is the
        #   ONLY honest way to high rates -- its work is bounded by
        #   WARP_MAX_DECIDE_ROUNDS/WARP_SURFACE_BUDGET_MAX, not by the
        #   stride). Measured ticks/s of the last window (published
        #   verbatim so the client never multiplies a beats-rate by a
        #   multiplier the loop could not honor).
        self.fast_stride_cap = FAST_STRIDE_START
        self.fast_cost_ema: float | None = None  # seconds per warp call
        self.real_ticks_s: float = 0.0  # measured ticks/s (the honest pace)
        self._win_ticks: int = 0  # ticks advanced inside the rate window
        # Night 25 (slice A): the ai_chat RIDE policy state -- the block
        # rides a snapshot only on content change or on the heartbeat. The
        # last serialized JSON detects changes cheaply; the counter counts
        # snapshot broadcasts since the last ride (the loop ships exactly
        # one snapshot per beat; command replies add extras).
        self._ai_chat_last_json: str | None = None
        self._ai_chat_beats = 0
        # N25 (TZ-AI-API): the NAMED key store + per-probe bindings, session
        # memory ONLY. api_keys: name -> {"key", "base_url", "model",
        # "prompt_variant"} -- the VALUE never leaves this dict (I-9: no
        # snapshot, chat line, event or corpus write carries it; the blocks
        # publish the NAME at most). api_bindings: ship_id -> key name.
        self.api_keys: dict[str, dict] = {}
        self.api_bindings: dict[str, str] = {}
        self.api_notice: str = ""  # the last key-op verdict (honest, no values)
        self._api_inflight: set[str] = set()  # per-ship: at most ONE call
        self._api_last_fire: dict[str, int] = {}  # ship_id -> schedule tick
        self._api_tasks: set[asyncio.Task] = set()  # strong refs while pending
        # The RULE-pilot handover: a bound probe must be driven by ITS LLM,
        # not fought by the deterministic pilot every 60 ticks. On bind the
        # gateway parks ship.bot here (the kernel's _run_bot_decisions then
        # skips the ship -- an existing check, no kernel change); unbind
        # restores the pilot exactly as it was (session-level, reversible).
        self._api_suspended_bots: dict[str, Any] = {}

    # N27-D (night 27, leftover 6): the bounded WORLD-EVENT HISTORY ring --
    # the last EVENTS_HISTORY_MAX sim_event payloads (tick + kind + data,
    # EXACTLY the shape the stream already publishes), kept in the GATEWAY
    # session so a console connecting mid-run can seed its tape with the
    # run's past (the additive `events_history` snapshot key). Gateway
    # state only: the sim's own event flow (drain -> bus -> stream) is
    # untouched; a burst larger than the ring sheds the OLDEST rows (the
    # same tail-wins discipline as the broadcast cap in _publish_events).
    EVENTS_HISTORY_MAX = 128

    def note_history_event(self, tick: int, kind: str, data: dict) -> None:
        """Append one already-published event payload to the history ring."""
        self._events_history.append({"tick": int(tick), "kind": kind, "data": data})
        self._events_history_seq += 1
        if len(self._events_history) > self.EVENTS_HISTORY_MAX:
            del self._events_history[: len(self._events_history) - self.EVENTS_HISTORY_MAX]

    def events_history_payload(self, *, force: bool = False) -> list[dict] | None:
        """The additive `events_history` snapshot block under its RIDE POLICY.

        The loop broadcasts a fresh snapshot EVERY beat (it does not diff
        them), so a 128-row block riding unconditionally would pin ~20 KB
        to every snapshot. Like `ai_chat` (night 25), the block rides only
        when new events joined the ring since the last ride, or when
        forced (the first snapshot of a joining viewer); the KEY IS OMITTED
        otherwise -- the client keeps its tape, and an old gateway without
        the key leaves the client exactly as it was before night 27.
        """
        if force or self._events_history_seq != self._events_history_ridden:
            self._events_history_ridden = self._events_history_seq
            return list(self._events_history)
        return None

    def restart(
        self,
        seed: int | None = None,
        galaxy_seed: int | None = None,
        galaxy_stars: int | None = None,
    ) -> None:
        """Rebuild the whole universe; N26-C: with optional UNIVERSE params.

        seed None = keep the current seed. galaxy_seed None = keep the
        session's current universe mode (a plain restart changes nothing
        about the universe); 0 = the honest OFF default (the real
        neighborhood, overriding the env); >0 = the seeded galaxy mode
        -- the explicit directive REPLACES the resolved session params.
        The env is only ever READ (_resolve_galaxy_params), never mutated.
        """
        # N31-C (C2-1/C4-4): cancel the in-flight auto-pilot tasks of the
        # OLD run -- a decision mid-LLM-call must never land on the new
        # fleet (the generation guard inside the task is the belt to this
        # braces: a task past its await still checks before executing).
        for t in list(self._api_tasks):
            t.cancel()
        bots = sum(1 for s in self.sim.ships.values() if s.is_bot)
        self._close_corpus()
        if galaxy_seed is not None:
            self.galaxy_seed, self.galaxy_stars = _resolve_galaxy_params(
                galaxy_seed, galaxy_stars
            )
        elif galaxy_stars is not None and self.galaxy_seed is not None:
            # stars-only adjustment inside the ON mode: keep the seed.
            self.galaxy_stars = max(4, min(200, int(galaxy_stars)))
        self._build(
            seed if seed is not None else self.seed,
            bots=bots,
            bot_module=self._bot_module,
        )
        self.paused = False

    def _open_corpus(self) -> None:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        # N31-C (C2-4): the run dir is UNIQUE -- two same-seed sessions
        # born inside one wall second (a double-click spawn, a rapid
        # restart, two parallel children) used to share ONE dir and the
        # second JsonlEventSink TRUNCATED the first run's corpus: a
        # silent destruction of the scientific record. The pid separates
        # processes; the retry loop separates two runs of one process.
        base = f"{ts}-seed{self.seed}-p{os.getpid()}"
        run_dir = self.runs_root / base
        n = 1
        while True:
            try:
                run_dir.mkdir(parents=True, exist_ok=False)
                break
            except FileExistsError:
                n += 1
                run_dir = self.runs_root / f"{base}.{n}"
        self._corpus_dir = run_dir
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
                "radius_km": p.radius_km,
                "temp_c": p.temp_c,
                "resource_rich": p.resource_rich,
                # N26 (TZ-UNIVERSE-REALISM): additive planetology keys -- the
                # client paints ONLY what the sim publishes (I-8): the ball
                # tint (the body's own telescopic color, derived from the
                # chemistry/atmosphere facts), the class facts for the info
                # panel. PROTOCOL_VERSION unchanged (additive keys, the
                # established convention of TZ-AI-AGENT section 8).
                "body_class": p.body_class,
                "landable": p.landable,
                "atmosphere": p.atmosphere,
                "atmosphere_composition": p.atmosphere_composition,
                "surface_pressure_bar": p.surface_pressure_bar,
                "tectonics": p.tectonics,
                "geology": p.geology,
                "landscape": p.landscape,
                "tint": p.tint,
                "real": p.real,
            }
            for planets in sim.planets_by_star.values()
            for p in planets
        )
        return json.dumps(
            {
                "type": "universe_info",
                "protocol_version": PROTOCOL_VERSION,
                "home_star_id": "sol",
                "stars": stars,
                "planets": planets,
            }
        )

    def _agents_block(self) -> list[dict]:
        """PHASE 8 (§58.6): the AI agents' thought rings for the summary
        panel. View-only (I-8): the gateway reads Ship.thoughts; the client
        renders them verbatim. Additive key -- PROTOCOL_VERSION unchanged.
        """
        from vnp_sim.ai import AI_RUNTIME
        from vnp_sim.ai.protocol import agent_view

        if not AI_RUNTIME:
            return []
        # N25: each agent carries the NAME of its bound API key ("" when
        # none) -- the client renders the per-probe "ключ: ..." label.
        # I-9: the VALUE is never published, only the name.
        return [
            {**agent_view(s), "api_key": self.api_bindings.get(s.id, "")}
            for s in self.sim.ships.values()
        ]

    def api_keys_block(self) -> dict:
        """The additive `api_keys` snapshot block: NAMES ONLY (I-9). The
        key VALUE never rides any snapshot; `notice` is the last key-op
        verdict (honest feedback for the Godot API-keys section; no
        values). Bindings are published per-agent in the agents block."""
        return {
            "keys": sorted(self.api_keys),
            "notice": self.api_notice,
        }

    # ---------------- AI chat (§58.9: the CHAT bridge) ----------------

    CHAT_LOG_TAIL = 200  # entries kept per agent (session memory)
    CHAT_SNAPSHOT_TAIL = 30  # entries per agent in one snapshot
    CHAT_TEXT_MAX = 500  # characters of one log entry in the snapshot
    # Night 25 (slice A): the block re-rides UNCHANGED snapshots this often
    # (~1 Hz at the 10-20 tps loop pace) so a viewer can never miss it for
    # long; between heartbeats it rides only when its content changed.
    CHAT_HEARTBEAT_BEATS = 25
    # N25-C (owner directive 2026-12-18: the FULL protocol response must
    # live in the chat): the optional `full` text of an entry -- the fresh
    # observation JSON rides WHOLE, so one manual chat adds at most ~1x this
    # cap per agent per snapshot (the LAST full-carrying entry only), not
    # per log entry. The short `text` stays capped by CHAT_TEXT_MAX.
    CHAT_FULL_MAX = 24000

    def _chat_state(self, ship_id: str) -> dict:
        return self.ai_chats.setdefault(ship_id, {"mode": False, "log": []})

    def _chat_entry(
        self, dir_: str, text: Any, tick: int | None = None, full: str | None = None
    ) -> dict:
        """One log entry. `text` is the short (<= CHAT_TEXT_MAX) summary the
        snapshot tail always carries; the optional `full` (N25-C) is the
        whole copyable response attached only when it differs from the short
        text (a short paste is its own full text -- no duplicate payload)."""
        t = str(text)
        entry = {
            "dir": dir_,
            "text": t[: self.CHAT_TEXT_MAX],
            "tick": int(self.sim.tick if tick is None else tick),
        }
        if full is not None:
            f = str(full)
            if f != entry["text"]:
                entry["full"] = f[: self.CHAT_FULL_MAX]
        return entry

    def ai_chat_block(self) -> list[dict]:
        """The additive `ai_chat` snapshot block (§58.9): chat state per
        agent. Agents with a history stay visible so the owner can re-open
        the chat after toggling the mode off.

        Owner 2026-12-12 (bug: «Ждём первый ответ шлюза…» forever): with
        the gate OFF the honest refusal lines written by ai_mode_cmd /
        ai_chat_cmd were trapped in a log this block never broadcast --
        the client saw an empty feed and could not tell WHY. A closed
        gate must still SPEAK: chats with log entries are emitted whether
        or not AI_RUNTIME is on (the gate still governs the agents/thoughts
        block and whether actions execute).

        N25-C snapshot size discipline: the optional `full` text is
        serialized ONLY for the LAST full-carrying entry per agent -- the
        newest response is the one the owner must copy; older fulls stay
        in the session memory and ride as their short text. Without this,
        one manual session would pin ~20 KB per executed cycle into every
        snapshot (the tail holds 30 entries)."""
        out = []
        for ship_id, st in self.ai_chats.items():
            if len(st["log"]) > self.CHAT_LOG_TAIL:
                del st["log"][: len(st["log"]) - self.CHAT_LOG_TAIL]
            if not st["mode"] and not st["log"]:
                continue
            ship = self.sim.ships.get(ship_id)
            log_tail = st["log"][-self.CHAT_SNAPSHOT_TAIL :]
            last_full = max(
                (i for i, e in enumerate(log_tail) if "full" in e), default=-1
            )
            if last_full >= 0:
                log_tail = [
                    (
                        e
                        if i == last_full or "full" not in e
                        else {k: v for k, v in e.items() if k != "full"}
                    )
                    for i, e in enumerate(log_tail)
                ]
            out.append(
                {
                    "ship_id": ship_id,
                    "mode": bool(st["mode"]),
                    "alive": ship is not None,
                    "state": (ship.state if ship is not None else ""),
                    "verdict": (ship.last_result if ship is not None else None),
                    "log": log_tail,
                }
            )
        return out

    def ai_chat_payload(self, *, force: bool = False) -> list[dict] | None:
        """The additive `ai_chat` block under its night-25 RIDE POLICY.

        The block (up to CHAT_SNAPSHOT_TAIL entries x CHAT_TEXT_MAX chars
        per chatting agent) used to ride EVERY snapshot at the loop pace --
        with a fleet of chatting agents that is hundreds of KB, 10-20 times
        per second, forever (the snapshot-bloat half of the freeze). Now it
        rides ONLY when its serialized content changed since the last ride,
        or on the ~1 Hz heartbeat (every CHAT_HEARTBEAT_BEATS broadcasts),
        or when forced (the first snapshot of a joining viewer). When the
        block is skipped the `ai_chat` KEY IS OMITTED -- the Godot client
        keeps the previous block on a missing key (main.gd treats an absent
        key as null; only an explicit empty Array clears the feed).
        """
        block = self.ai_chat_block()
        serialized = json.dumps(block)
        if (
            force
            or serialized != self._ai_chat_last_json
            or self._ai_chat_beats >= self.CHAT_HEARTBEAT_BEATS
        ):
            self._ai_chat_last_json = serialized
            self._ai_chat_beats = 0
            return block
        self._ai_chat_beats += 1
        return None

    def ai_mode_cmd(self, ship_id: str, on: bool | None) -> None:
        """§58.9 ai_mode: toggle the chat mode for one agent."""
        from vnp_sim.ai import AI_RUNTIME

        ship_id = str(ship_id or "")
        st = self._chat_state(ship_id)
        if not AI_RUNTIME:
            st["log"].append(
                self._chat_entry(
                    "system",
                    "runtime ИИ выключен — запустите шлюз с VON_AI_RUNTIME=1",
                )
            )
            return
        if ship_id not in self.sim.ships:
            st["log"].append(
                self._chat_entry("system", f"агент {ship_id} не найден во флоте")
            )
            return
        st["mode"] = bool(on)
        st["log"].append(
            self._chat_entry(
                "system",
                "чат-режим включён: соберите промпт, вставьте его во внешнюю "
                "нейросеть, её ответ вставьте сюда"
                if st["mode"]
                else "чат-режим выключен",
            )
        )

    def ai_prompt_cmd(self, ship_id: str) -> str:
        """§58.9 ai_prompt: build the FRESH paste-ready package (the §58.3.4
        prompt + the current observation) and answer with a dedicated
        message (4-8 KB -- it must NOT ride every snapshot)."""
        from vnp_sim.ai import AI_RUNTIME

        ship_id = str(ship_id or "")
        st = self._chat_state(ship_id)
        if not AI_RUNTIME:
            st["log"].append(
                self._chat_entry(
                    "system",
                    "runtime ИИ выключен — запустите шлюз с VON_AI_RUNTIME=1",
                )
            )
            return json.dumps(
                {"type": "ai_prompt", "ship_id": ship_id, "package": "",
                 "reason": "runtime ИИ выключен — запустите шлюз с VON_AI_RUNTIME=1"},
                ensure_ascii=False,
            )
        ship = self.sim.ships.get(ship_id)
        if ship is None:
            st["log"].append(
                self._chat_entry("system", f"агент {ship_id} не найден во флоте")
            )
            return json.dumps(
                {"type": "ai_prompt", "ship_id": ship_id, "package": "",
                 "reason": f"агент {ship_id} не найден во флоте"},
                ensure_ascii=False,
            )
        from vnp_sim.ai.manual import build_prompt_package, load_system_prompt
        from vnp_sim.ai.protocol import build_observation

        # N31-C (C4-5): PEEK, do not CONSUME ship.last_result -- the same
        # one-shot guard as _ai_chat_full_response: _bot_observation clears
        # it, and a «КОПИРОВАТЬ ПРОМПТ» click must not erase the deterministic
        # pilot's just-earned refusal feedback for the next decision cycle.
        last_result = getattr(ship, "last_result", None)
        obs = build_observation(self.sim, ship)
        ship.last_result = last_result
        try:
            package = build_prompt_package(load_system_prompt(), obs)
        except ValueError as exc:
            st["log"].append(self._chat_entry("system", f"промпт недоступен: {exc}"))
            return json.dumps(
                {"type": "ai_prompt", "ship_id": ship_id, "package": "",
                 "reason": f"промпт недоступен: {exc}"},
                ensure_ascii=False,
            )
        st["log"].append(
            self._chat_entry(
                "system",
                f"промпт собран ({len(package)} символов): скопирован в буфер "
                "обмена — вставьте его во внешнюю нейросеть",
            )
        )
        return json.dumps(
            {"type": "ai_prompt", "ship_id": ship_id, "package": package,
             "tick": int(self.sim.tick)},
            ensure_ascii=False,
        )

    def ai_chat_cmd(self, ship_id: str, text: str) -> None:
        """§58.9 ai_chat: the owner's pasted reply -> the ACCEPTED manual
        cycle (extract -> runtime.step -> dispatch_bot_action, I-1). A
        reply without a JSON envelope is an honest system line, never a
        crash; the fleet is untouched."""
        from vnp_sim.ai import AI_RUNTIME

        ship_id = str(ship_id or "")
        st = self._chat_state(ship_id)
        if not AI_RUNTIME:
            st["log"].append(
                self._chat_entry(
                    "system", "runtime ИИ выключен — ответ не исполнен"
                )
            )
            return
        ship = self.sim.ships.get(ship_id)
        if ship is None:
            st["log"].append(
                self._chat_entry(
                    "system", f"агент {ship_id} не найден во флоте — ответ не исполнен"
                )
            )
            return
        st["mode"] = True  # chatting with an agent implies the chat mode
        # N25-C: the owner's pasted reply used to be truncated to
        # CHAT_TEXT_MAX forever -- keep the WHOLE paste in `full` so the
        # owner can copy his own reply back (it rides the snapshot while it
        # is the last full-carrying entry, e.g. when nothing executed).
        st["log"].append(self._chat_entry("owner", text, full=text))
        from vnp_sim.ai.backend import ChatBackend
        from vnp_sim.ai.runtime import step as ai_step

        backend = ChatBackend()
        backend.submit(text)
        thoughts_before = len(ship.thoughts)
        try:
            action = ai_step(self.sim, ship, backend)
        except Exception as exc:  # belt-and-braces: the runtime is honest
            st["log"].append(
                self._chat_entry(
                    "system", f"ошибка runtime: {type(exc).__name__}: {exc}"
                )
            )
            return
        # No action came out of the reply (empty/unparsed) -> the honest
        # hold-course line; the world verdicts + §60 memory are the SHARED
        # tail (N25: the auto-pilot loop reuses it verbatim).
        # N25-C: the MANUAL paste path carries the FULL protocol response
        # (the owner copies it back into the external LLM chat); the N25-D
        # auto-pilot answers the same question through the API itself, so
        # its entries stay short (snapshot discipline: one full rides).
        self._ai_execute(ship, st, action, with_full=True)
        for t in list(ship.thoughts)[thoughts_before:][-3:]:
            st["log"].append(self._chat_entry("sim", f"мысль: {t.get('text', '')}"))

    def _ai_execute(
        self,
        ship: Any,
        st: dict,
        action: dict[str, Any] | None,
        prefix: str = "",
        with_full: bool = False,
    ) -> None:
        """The SHARED §58.9 execution tail (the chat paste AND the N25
        auto-pilot): run the returned action through dispatch_bot_action --
        ONE public path (I-1) -- then log the world's verdict and feed the
        agent memory (§60). H1 containment: a failing action is one honest
        chat line, never a crash of the chat, the loop or the fleet.
        `with_full` (the manual paste): the verdict entry also carries the
        copyable FULL protocol response (N25-C) -- the fresh observation
        JSON the owner pastes into the external LLM chat as continuation."""
        if not action:
            st["log"].append(
                self._chat_entry(
                    "sim",
                    f"{prefix}действие не исполнено: держим текущий курс",
                )
            )
            return
        try:
            self.sim.dispatch_bot_action(ship.id, action)  # ONE path (I-1)
        except Exception as exc:
            st["log"].append(
                self._chat_entry(
                    "system",
                    f"{prefix}ошибка runtime: {type(exc).__name__}: {exc}",
                )
            )
            return
        atype = str((action or {}).get("type") or "hold-course")
        # None verdict = the world ACCEPTED the action (a refusal always
        # carries its reason); the wording stays honest for the owner.
        verdict_txt = (
            "принят (отказов нет)"
            if ship.last_result is None
            else str(ship.last_result)
        )
        st["log"].append(
            self._chat_entry(
                "sim",
                f"{prefix}действие: {atype}; вердикт мира: {verdict_txt}",
                full=(
                    self._ai_chat_full_response(ship, atype, verdict_txt)
                    if with_full
                    else None
                ),
            )
        )
        # §60: the agent evolves on the world's verdict -- the refusal
        # weights + the experiment ledger (chat and auto-pilot alike).
        from vnp_sim.ai import memory as ai_mem

        if ship.last_result is not None:
            ai_mem.remember_refusal(ship, str(ship.last_result))
        if atype == "build" and isinstance((action or {}).get("design"), dict):
            ai_mem.remember_experiment(
                ship,
                action["design"],
                ship.last_result,
                tick=int(self.sim.tick),
            )
            st["log"].append(
                self._chat_entry(
                    "sim",
                    f"{prefix}эксперимент записан в память агента (design → вердикт)",
                )
            )

    # ---------------- N25: named API keys + bindings (session memory) ----

    def api_key_set_cmd(
        self,
        name: str,
        key: str,
        base_url: str | None = None,
        model: str | None = None,
        prompt_variant: str | None = None,
    ) -> None:
        """api_key_set: store/overwrite one NAMED key entry. Empty name or
        empty key value refuses honestly (the notice says so); a duplicate
        name is an UPDATE. The value lives in session memory only (I-9)."""
        from vnp_sim.ai.backend import DEFAULT_BASE_URL, DEFAULT_MODEL

        name = str(name or "").strip()
        if not name:
            self.api_notice = "отказ: пустое имя ключа"
            return
        if not str(key or "").strip():
            self.api_notice = f"отказ: ключ {name} пуст — значение не сохранено"
            return
        variant = str(prompt_variant or "full").strip()
        if variant not in ("full", "compact"):
            self.api_notice = (
                f"отказ: вариант промпта должен быть full или compact ({variant!r})"
            )
            return
        existed = name in self.api_keys
        self.api_keys[name] = {
            "key": str(key),
            "base_url": str(base_url or "").strip() or DEFAULT_BASE_URL,
            "model": str(model or "").strip() or DEFAULT_MODEL,
            "prompt_variant": variant,
        }
        verb = "обновлён" if existed else "сохранён"
        self.api_notice = (
            f"ключ {name} {verb} (модель {self.api_keys[name]['model']})"
        )

    def api_key_remove_cmd(self, name: str) -> None:
        """api_key_remove: drop a key. A key that is still bound cannot
        authorize anything, so its ships UNBIND honestly -- every affected
        probe gets one system line in its chat."""
        name = str(name or "").strip()
        if not name:
            self.api_notice = "отказ: пустое имя ключа"
            return
        if name not in self.api_keys:
            self.api_notice = f"ключ {name} не найден"
            return
        del self.api_keys[name]
        bound = [sid for sid, k in self.api_bindings.items() if k == name]
        for sid in bound:
            self._api_release(
                sid,
                f"ключ {name} удалён — автопилот отключён, зонд снова в ручном чате",
            )
        tail = f"; автопилот отключён у {len(bound)}" if bound else ""
        self.api_notice = f"ключ {name} удалён{tail}"

    def api_key_bind_cmd(self, ship_id: str, name: str) -> None:
        """api_key_bind: one probe -> one named key (the auto-pilot loop).
        Gate/refusal discipline follows ai_mode_cmd: the closed runtime
        gate and unknown ships/keys answer with honest chat lines."""
        from vnp_sim.ai import AI_RUNTIME

        ship_id = str(ship_id or "").strip()
        name = str(name or "").strip()
        st = self._chat_state(ship_id)
        if not AI_RUNTIME:
            st["log"].append(
                self._chat_entry(
                    "system",
                    "runtime ИИ выключен — запустите шлюз с VON_AI_RUNTIME=1; "
                    "привязка не выполнена",
                )
            )
            self.api_notice = "runtime ИИ выключен — привязка не выполнена"
            return
        if ship_id not in self.sim.ships:
            st["log"].append(
                self._chat_entry("system", f"агент {ship_id} не найден во флоте")
            )
            self.api_notice = f"агент {ship_id} не найден"
            return
        if not name or name not in self.api_keys:
            st["log"].append(
                self._chat_entry(
                    "system", f"ключ {name or '—'} не найден в списке ключей"
                )
            )
            self.api_notice = f"ключ {name or '—'} не найден"
            return
        self.api_bindings[ship_id] = name
        ship = self.sim.ships[ship_id]
        handover = ""
        if getattr(ship, "bot", None) is not None:
            self._api_suspended_bots[ship_id] = ship.bot
            ship.bot = None  # the kernel's own check skips the probe now
            handover = "; rule-пилот снят с руля (вернуть — отвязать ключ)"
        # Due at the NEXT pump beat (no stored fire tick): the owner sees
        # within seconds whether the pasted key actually works.
        self._api_last_fire.pop(ship_id, None)
        st["log"].append(
            self._chat_entry(
                "system",
                f"ключ {name} привязан к {ship_id}: автопилот решает каждые "
                f"{API_DECIDE_STRIDE_TICKS} тиков, действия и вердикты — "
                f"в этом чате{handover}",
            )
        )
        self.api_notice = f"ключ {name} привязан к {ship_id}"

    def _api_release(self, ship_id: str, line: str) -> None:
        """Drop the binding + restore the parked rule pilot (one honest
        chat line rides the caller's wording)."""
        self.api_bindings.pop(ship_id, "")
        self._api_last_fire.pop(ship_id, None)
        bot = self._api_suspended_bots.pop(ship_id, None)
        ship = self.sim.ships.get(ship_id)
        if bot is not None and ship is not None:
            ship.bot = bot  # the deterministic pilot takes the helm back
        st = self._chat_state(ship_id)
        st["log"].append(self._chat_entry("system", line))
        self.api_notice = line

    def api_key_unbind_cmd(self, ship_id: str) -> None:
        """api_key_unbind: release the probe back to the manual chat (the
        parked rule pilot, if any, takes the helm again)."""
        ship_id = str(ship_id or "").strip()
        st = self._chat_state(ship_id)
        if ship_id not in self.api_bindings:
            st["log"].append(
                self._chat_entry("system", f"к {ship_id} ключ не привязан")
            )
            self.api_notice = f"к {ship_id} ключ не привязан"
            return
        name = self.api_bindings[ship_id]
        self._api_release(
            ship_id,
            f"ключ {name} отвязан от {ship_id} — управление снова через чат",
        )

    # ---------------- N25: the AUTO-PILOT loop (sim-time scheduler) -------

    def api_pilot_pump(self) -> None:
        """Schedule due auto-pilot decisions for bound probes (one call per
        API_DECIDE_STRIDE_TICKS of SIM time; I-5). Called by the gateway
        beat right after sim.step: it never blocks (the LLM call runs in a
        worker thread), never double-fires one ship (a per-ship in-flight
        set) and does nothing when the AI runtime gate is closed."""
        from vnp_sim.ai import AI_RUNTIME

        if not AI_RUNTIME or not self.api_bindings:
            return
        tick = int(self.sim.tick)
        for ship_id, key_name in list(self.api_bindings.items()):
            if ship_id in self._api_inflight:
                continue  # at most ONE in-flight call per ship
            last = self._api_last_fire.get(ship_id)
            if last is not None and tick - last < API_DECIDE_STRIDE_TICKS:
                continue
            ship = self.sim.ships.get(ship_id)
            if ship is None:
                # The probe died while bound: prune the binding honestly.
                del self.api_bindings[ship_id]
                self._api_last_fire.pop(ship_id, None)
                self._api_suspended_bots.pop(ship_id, None)
                self._chat_state(ship_id)["log"].append(
                    self._chat_entry(
                        "system",
                        f"агент {ship_id} не найден — привязка ключа снята",
                    )
                )
                continue
            if key_name not in self.api_keys:
                continue  # removed mid-flight: the task line covers it
            self._api_last_fire[ship_id] = tick
            self._api_inflight.add(ship_id)
            task = asyncio.create_task(self._api_decide_task(ship_id, key_name))
            self._api_tasks.add(task)  # keep a strong ref while pending
            task.add_done_callback(self._api_tasks.discard)

    async def _api_decide_task(self, ship_id: str, key_name: str) -> None:
        """One in-flight auto-pilot decision: observe -> the LLM call IN A
        WORKER THREAD (the tick loop never awaits the network) -> the SAME
        accepted path as the chat paste (ai.runtime.step ->
        dispatch_bot_action, I-1) -> the chat log shows the action and the
        world's verdict. Every failure is ONE honest chat line; the loop,
        the fleet and the key store survive anything the provider does."""
        try:
            ship = self.sim.ships.get(ship_id)
            entry = self.api_keys.get(key_name)
            st = self._chat_state(ship_id)
            if ship is None or entry is None:
                st["log"].append(
                    self._chat_entry(
                        "system",
                        f"агент {ship_id} не найден — решение не исполнено"
                        if ship is None
                        else f"ключ {key_name} удалён — решение не исполнено",
                    )
                )
                return
            from vnp_sim.ai.backend import ApiBackend
            from vnp_sim.ai.protocol import build_observation
            # N31-C (C2-1): capture the run's GENERATION -- a restart that
            # rebuilds the universe while the LLM call is in the air makes
            # this task's world references stale: the returned decision
            # must NEVER execute on the new fleet (the seed-derived ship
            # ids collide across runs -- the probe confirmed a ghost deploy
            # landing on the freshly rebuilt universe).
            generation = self._generation
            # The observation is built ON the event loop thread (serialized
            # with sim.step -- a consistent read); ONLY the network call
            # leaves for the worker thread.
            obs = build_observation(self.sim, ship)
            backend = ApiBackend(entry)
            try:
                envelope = await asyncio.to_thread(backend.decide, obs)
            except asyncio.CancelledError:
                # restart() cancels the OLD run's tasks: one honest line in
                # the NEW run's chat -- not an unretrieved exception.
                self._chat_state(ship_id)["log"].append(
                    self._chat_entry(
                        "system",
                        f"[авто {key_name}] сессия пересобрана — решение отменено",
                    )
                )
                return
            except Exception as exc:
                # ApiBackendError carries a SAFE message (no key, no auth
                # header); extract_envelope's ValueError is safe too.
                st["log"].append(
                    self._chat_entry(
                        "system",
                        f"[авто {key_name}] запрос не прошёл: "
                        f"{type(exc).__name__}: {exc}",
                    )
                )
                return
            # The rebuild may have replaced ai_chats mid-call: the lines
            # below belong to the CURRENT (post-await) world.
            st = self._chat_state(ship_id)
            if self._generation != generation:
                st["log"].append(
                    self._chat_entry(
                        "system",
                        f"[авто {key_name}] сессия пересобрана во время вызова — "
                        "решение отменено (не исполнено на новой вселенной)",
                    )
                )
                return
            from vnp_sim.ai.runtime import step as ai_step

            # Re-read the ship AFTER the await: the OLD object may belong
            # to the pre-restart sim; the generation check above guarantees
            # no rebuild happened, so this is the same live object.
            ship = self.sim.ships.get(ship_id)
            if ship is None:
                st["log"].append(
                    self._chat_entry(
                        "system",
                        f"агент {ship_id} не найден — решение не исполнено",
                    )
                )
                return
            adapter = _PreDecidedBackend(envelope)
            thoughts_before = len(ship.thoughts)
            action = ai_step(self.sim, ship, adapter)
            self._ai_execute(ship, st, action, prefix=f"[авто {key_name}] ")
            for t in list(ship.thoughts)[thoughts_before:][-3:]:
                st["log"].append(self._chat_entry("sim", f"мысль: {t.get('text', '')}"))
        except Exception as exc:  # N31-C: no unretrieved-task exceptions
            try:
                self._chat_state(ship_id)["log"].append(
                    self._chat_entry(
                        "system",
                        f"[авто {key_name}] сбой исполнения: "
                        f"{type(exc).__name__}: {exc}",
                    )
                )
            except Exception:
                pass  # the chat is gone too (a rebuild): nothing left to say
        finally:
            self._api_inflight.discard(ship_id)

    def _ai_chat_full_response(self, ship: Any, atype: str, verdict_txt: str) -> str:
        """N25-C: the FULL protocol response for the chat log -- the verdict
        header, the FRESH §58.3.1 observation (the exact view the NEXT
        cycle would send, built AFTER the action executed) and one short
        copy instruction. The owner pastes this whole block into the
        external LLM chat as the continuation. Pure view (I-8): no sim
        state is computed here beyond the protocol's own observation."""
        from vnp_sim.ai.protocol import build_observation

        header = (
            "ПОЛНЫЙ ОТВЕТ СИМУЛЯЦИИ\n"
            f"действие: {atype}; вердикт мира: {verdict_txt}"
        )
        # PEEK, do not CONSUME: _bot_observation clears ship.last_result
        # (one-shot feedback). The verdict still belongs to the next real
        # decision cycle -- the deterministic pilot's decide or the next
        # manual prompt -- and to the snapshot's verdict field; swallowing
        # it here would render a just-refused action as accepted in the
        # block header. The observation itself already carries the verdict
        # in obs["last_result"], so the LLM sees it exactly once here too.
        last_result = getattr(ship, "last_result", None)
        try:
            obs = build_observation(self.sim, ship)
            obs_json = json.dumps(obs, ensure_ascii=False, indent=2)
        except Exception as exc:  # belt-and-braces: the chat never dies
            ship.last_result = last_result
            return (
                f"{header}\n\n"
                f"наблюдение недоступно: {type(exc).__name__}: {exc}\n"
                "нажмите «КОПИРОВАТЬ ПРОМПТ» — он несёт то же свежее "
                "наблюдение."
            )
        ship.last_result = last_result
        if len(obs_json) > self.CHAT_FULL_MAX - len(header) - 600:
            # Honest overflow: never slice the JSON mid-way (a broken
            # envelope the owner would paste back); point at the prompt
            # button -- it carries the SAME fresh observation.
            return (
                f"{header}\n\n"
                f"полный ответ не помещается в чат ({len(obs_json)} символов). "
                "нажмите «КОПИРОВАТЬ ПРОМПТ» — пакет несёт то же свежее "
                "наблюдение."
            )
        return (
            f"{header}\n\n"
            "НАБЛЮДЕНИЕ СЛЕДУЮЩЕГО ЦИКЛА (observation):\n\n"
            "```json\n"
            f"{obs_json}\n"
            "```\n\n"
            "Скопируйте ЭТОТ блок целиком (кнопка «КОПИРОВАТЬ» у пузыря) и "
            "вставьте во внешнюю нейросеть как продолжение диалога."
        )

    def snapshot_msg(
        self, *, force_ai_chat: bool = False, force_events_history: bool = False
    ) -> str:
        """Snapshot JSON; the `ai_chat` key follows the night-25 ride policy
        (ai_chat_payload) and `events_history` the N27-D change/force policy
        (events_history_payload): present on change/force, OMITTED otherwise
        -- the client keeps the previous state on a missing key."""

        sim = self.sim
        if self.view_planet is not None:
            planet = sim.planet(self.view_planet)
            star = sim.stars[planet.star_id]
            snap = sim.get_surface(self.view_planet).full_snapshot()
            data = snap.model_dump()
            # DRONE-F: per-drone hop menus, scored by the sim with each drone's
            # own engine and mass — the viewer's fly-dialog reads this, and no
            # world truth leaks (the same numbers the bot API gets).
            hop_menus = {}
            for u in snap.units:
                if u.alive:
                    menu = sim.drone_hop_menu(self.view_planet, u.id)
                    if menu:
                        hop_menus[u.id] = menu
            data.update(
                {
                    "type": "snapshot",
                    "protocol_version": PROTOCOL_VERSION,
                    "mode": "surface",
                    "paused": self.paused,
                    "tps": self.tps,
                    "real_tps": round(self.real_tps, 2),
                    "real_ticks_s": round(self.real_ticks_s, 1),
                    "overloaded": self.overloaded,
                    "star_name": star.name,
                    "planet_name": planet.name,
                    "planet_id": planet.id,
                    "hop_menus": hop_menus,
                    "agents": self._agents_block(),
                    "api_keys": self.api_keys_block(),
                    # PHASE 10 slice 2 (additive, view-only): the technology
                    # ladder's proven-experiment status (TZ-SIM-DEEPENING §1).
                    "tech_progress": sim.tech_progress(),
                    # N26-D (owner 2026-12-19: «удобство слежения за всем
                    # процессом»): the surface snapshot now carries the two
                    # session facts the process menu needs -- the run SEED and
                    # the time multiplier (the space snapshot always had the
                    # multiplier; the surface branch did not, so the client's
                    # pace line silently fell back to the default x60 in a
                    # surface view). Additive view-only keys (I-8): numbers
                    # the session already computed, no sim logic here.
                    "seed": self.seed,
                    "multiplier": self.multiplier,
                }
            )
            # Night 25 (slice A): ai_chat rides only on change/heartbeat
            # (or force) -- the key is OMITTED otherwise.
            ai_chat = self.ai_chat_payload(force=force_ai_chat)
            if ai_chat is not None:
                data["ai_chat"] = ai_chat
            # N27-D (leftover 6): the bounded world-event history (the run's
            # past) rides as ONE additive key under the change/force policy
            # -- the process-menu tape can seed from it on a mid-run join.
            events_history = self.events_history_payload(force=force_events_history)
            if events_history is not None:
                data["events_history"] = events_history
            return json.dumps(data)
        ships = tuple(s.to_view(sim.tick, sim) for s in sim.ships.values())
        snap = {
            "type": "space_snapshot",
            "protocol_version": PROTOCOL_VERSION,
            "tick": sim.tick,
            "years": round(sim.years, 4),
            "paused": self.paused,
            "tps": self.tps,
            "real_tps": round(self.real_tps, 2),
            "real_ticks_s": round(self.real_ticks_s, 1),
            "overloaded": self.overloaded,
            "multiplier": self.multiplier,
            "ships": ships,
            "drones_in_transit": sim.drones_in_transit(),
            "agents": self._agents_block(),
            "api_keys": self.api_keys_block(),
            # PHASE 10 slice 2 (additive, view-only): the technology
            # ladder's proven-experiment status (TZ-SIM-DEEPENING §1).
            "tech_progress": sim.tech_progress(),
            # N26-D (owner 2026-12-19): the run SEED rides every snapshot
            # so the process menu can show «сид 42» without a new message
            # type. Additive view-only key (I-8): a session field the
            # gateway already holds, published verbatim.
            "seed": self.seed,
        }
        # Night 25 (slice A): ai_chat rides only on change/heartbeat (or
        # force) -- the key is OMITTED otherwise.
        ai_chat = self.ai_chat_payload(force=force_ai_chat)
        if ai_chat is not None:
            snap["ai_chat"] = ai_chat
        # N27-D (leftover 6): same additive `events_history` key as the
        # surface branch (the client polls both kinds through the same
        # note_snapshot hook).
        events_history = self.events_history_payload(force=force_events_history)
        if events_history is not None:
            snap["events_history"] = events_history
        return json.dumps(snap)
    def surface_world_info(self, planet_id: str) -> str:
        """Per-planet viewer packet: params + the true-scale survey chart.

        The map is a web-Mercator PNG rendered by the sim (mapgen) — the
        client only displays it (I-8). The 256x128 mining grid itself is NOT
        shipped (it is the rover state machine's abstraction, not a map);
        deposit provinces and the landing site are on the chart, live units
        arrive in every snapshot.
        """
        world = self.sim.get_surface(planet_id)
        png, meta = self.sim.get_map_png(planet_id)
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
        import base64

        return json.dumps(
            {
                "type": "world_info",
                "protocol_version": PROTOCOL_VERSION,
                # Mining-grid extents [x=lon, y=lat] — cells map onto the chart.
                "width": world.width,
                "height": world.height,
                "planet": {
                    "radius_km": world.params.radius_km,
                    "gravity_ms2": world.params.gravity_ms2,
                    "temp_c": world.params.temp_c,
                    "age_gyr": world.params.age_gyr,
                    "landscape": world.params.landscape,
                    "resource_rich": world.params.resource_rich,
                    # N26: the viewed body's own planetology (additive keys;
                    # legacy surfaces carry ""/() and the client hides the
                    # rows it does not know).
                    "tectonics": world.params.tectonics,
                    "atmosphere": (
                        world.params.atmosphere
                        if world.params.atmosphere is not None
                        else mapgen_mod.atmosphere_for(
                            world.params.radius_km,
                            world.params.gravity_ms2,
                            float(world.params.temp_c),
                        )
                    ),
                    "chemistry": [
                        [name, wt] for name, wt in world.params.chemistry
                    ],
                },
                # True-scale survey chart (web Mercator, base64 PNG).
                "map_png": base64.b64encode(png).decode("ascii"),
                "map_meta": meta,
                "deposit_fields": fields,
                "landing_site": [world.landing_site[0], world.landing_site[1]],
            }
        )

    def region_info(self, planet_id: str, cx: int, cy: int, lod: bool = False) -> str:
        """The small true-scale 3D section for a map click (mapgen).

        lod=True (2026-12-05): a NEIGHBOUR patch for the client's streaming
        ring -- quarter resolution, no horizon ring, a fraction of the JSON.
        """
        patch = self.sim.region_patch(planet_id, cx, cy, lod=lod)
        return json.dumps(
            {
                "type": "region_info",
                "protocol_version": PROTOCOL_VERSION,
                **patch,
            }
        )

    def lineage_msg(self) -> str:
        """Viewer summary/genealogy (2026-12-06): the run's family tree.

        Every probe ever spawned/built: parent link, birth tick, terminal
        record for the dead, live route/ETA for the living. View-only data
        (I-8): the sim computes it, the client draws it. Small (a few hundred
        bytes per probe) -- the summary menu refreshes it at ~1 Hz.
        """
        return json.dumps(
            {
                "type": "lineage_info",
                "protocol_version": PROTOCOL_VERSION,
                "tick": self.sim.tick,
                "ships": self.sim.lineage_view(),
            }
        )


def _broadcast(app: FastAPI, message: str) -> None:
    # Night 25 (slice A): a full outbox no longer kills a client -- offer()
    # sheds the oldest queued packets instead (see Client). Only a dead
    # socket removes a client (the _client_sender exception path).
    for client in list(app.state.clients):
        client.offer(message)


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
    # Owner directive 2026-12-06 ("кто куда летит, что происходит"): the
    # summary menu's event feed lives on the SAME events the corpus bus
    # already drains. Each event rides to the clients as a small sim_event
    # packet; the per-publish cap keeps a huge warp stride from flooding a
    # slow socket (the viewer needs the tail, not every grain).
    packets: list[str] = []
    for payload in session.sim.drain_events():
        event = dict(payload)
        tick = int(event.pop("tick", session.sim.tick))
        kind = event.pop("event")
        session.bus.publish(
            SimEvent(episode_id=session.episode_id, tick=tick, kind=kind, data=event)
        )
        # N27-D (leftover 6): the gateway keeps a BOUNDED copy of the SAME
        # payload it just put on the stream (tick + kind + data, the exact
        # sim_event shape) -- gateway connection state, zero sim changes:
        # drain/bus/packet flow above is untouched, the ring only mirrors
        # what was already published (see note_history_event).
        session.note_history_event(tick, kind, event)
        packets.append(
            json.dumps(
                {
                    "type": "sim_event",
                    "protocol_version": PROTOCOL_VERSION,
                    "tick": tick,
                    "kind": kind,
                    "data": event,
                }
            )
        )
    # The viewer needs the TAIL of a huge warp stride, not its head: only the
    # last EVENT_BROADCAST_CAP packets of one publish ride to the clients.
    for pkt in packets[-24:]:
        session._event_out.append(pkt)  # N31-C (C2-5): session-scoped ring


class _EventOut:
    """Ring buffer of sim_event packets pending broadcast (latest 24)."""

    def __init__(self, cap: int = 24) -> None:
        self._cap = cap
        self._items: list[str] = []

    def append(self, item: str) -> None:
        self._items.append(item)
        if len(self._items) > self._cap:
            del self._items[: len(self._items) - self._cap]

    def drain(self) -> list[str]:
        out, self._items = self._items, []
        return out


async def _apply_command(app: FastAPI, cmd: Command) -> None:
    session: SimSession = app.state.session
    sim = session.sim
    if cmd.type == "pause":
        session.paused = True
    elif cmd.type == "resume":
        session.paused = False
    elif cmd.type == "step":
        if session.paused:
            sim.step(1, extra_active_planet=session.view_planet)
    elif cmd.type == "spawn":
        if session.view_planet is None:
            detail = {"type": "error", "detail": "spawn requires a surface view"}
            _broadcast(app, json.dumps(detail))
        else:
            # DRONE-F: sim-level globally unique ids (a drone that must be able
            # to fly between planets cannot share a per-surface counter).
            # PHYS stage 9 (spec §7): optional drop-tank modules for long hops
            # (0..DROP_TANK_MAX, clamped by the sim; shells enter the dry mass).
            dt = cmd.drop_tanks if cmd.drop_tanks is not None else 0
            try:
                dt = int(dt)
            except (TypeError, ValueError):
                dt = 0
            sim.spawn_drone(session.view_planet, drop_tanks=dt)
    elif cmd.type == "drone_travel":
        # DRONE-F manual/researcher dispatch: the sim validates everything
        # (same star, window, Tsiolkovsky fuel) and refuses with a reason.
        # Dispatching always happens from the VIEWED surface (the drone's own).
        if not cmd.unit_id or not cmd.planet_id:
            _broadcast(app, json.dumps({"type": "error", "detail": (
                "drone_travel требует unit_id и planet_id")}))
        elif session.view_planet is None:
            _broadcast(
                app,
                json.dumps(
                    {"type": "drone_cmd_result", "ok": False,
                     "reason": "surface_view_required"}
                ),
            )
        else:
            ok = sim.drone_travel_to_planet(
                session.view_planet, cmd.unit_id, cmd.planet_id
            )
            _broadcast(
                app,
                json.dumps({"type": "drone_cmd_result", "ok": bool(ok)}),
            )
    elif cmd.type == "set_speed":
        if cmd.ticks_per_second is not None:
            session.tps = min(max(float(cmd.ticks_per_second), MIN_TPS), MAX_TPS)
    elif cmd.type == "restart":
        # N26-C (TZ-SIM-MENU): restart may carry explicit universe params
        # (galaxy_seed/galaxy_stars; None = keep the current mode).
        session.restart(
            cmd.seed,
            galaxy_seed=cmd.galaxy_seed,
            galaxy_stars=cmd.galaxy_stars,
        )
        _broadcast(app, session.universe_info())
    elif cmd.type == "set_time_scale":
        if cmd.multiplier is not None:
            session.multiplier = min(max(1.0, float(cmd.multiplier)), 1e9)
    elif cmd.type == "travel_to":
        # N31-C (C2-3): a refused/malformed command answers the OWNER, not
        # the void (LESSONS §8: a stale ship id or an empty field was
        # silently dropped before).
        if cmd.star_id and cmd.ship_id in sim.ships:
            sim.travel_to(cmd.ship_id, cmd.star_id)
        else:
            _broadcast(app, json.dumps({"type": "error", "detail": (
                f"неизвестный зонд {cmd.ship_id or '—'} или не указана звезда")}))
    elif cmd.type == "travel_to_planet":
        if cmd.planet_id and cmd.ship_id in sim.ships:
            sim.travel_to_planet(cmd.ship_id, cmd.planet_id)
        else:
            _broadcast(app, json.dumps({"type": "error", "detail": (
                f"неизвестный зонд {cmd.ship_id or '—'} или не указана планета")}))
    elif cmd.type == "deploy":
        if cmd.ship_id in sim.ships:
            sim.deploy(cmd.ship_id)
        else:
            _broadcast(app, json.dumps({"type": "error", "detail": (
                f"неизвестный зонд {cmd.ship_id or '—'}")}))
    elif cmd.type == "recall":
        if cmd.ship_id in sim.ships:
            sim.recall(cmd.ship_id)
        else:
            _broadcast(app, json.dumps({"type": "error", "detail": (
                f"неизвестный зонд {cmd.ship_id or '—'}")}))
    elif cmd.type == "build":
        if cmd.ship_id in sim.ships:
            sim.build_child(cmd.ship_id)
        else:
            _broadcast(app, json.dumps({"type": "error", "detail": (
                f"неизвестный зонд {cmd.ship_id or '—'}")}))
    elif cmd.type == "spawn_bot":
        from vnp_sim.universe.bots import load_bot_class

        try:
            sim.spawn_bot_ship(load_bot_class(session._bot_module))
        except RuntimeError:
            _broadcast(app, json.dumps({"type": "error", "detail": "fleet limit reached"}))
    elif cmd.type == "view_planet":
        planet_id = cmd.planet_id
        known = {p.id for ps in sim.planets_by_star.values() for p in ps}
        if planet_id and planet_id not in known:
            _broadcast(app, json.dumps({"type": "error", "detail": "unknown planet_id"}))
        else:
            changed = session.view_planet != (planet_id or None)
            session.view_planet = planet_id or None
            # world_info goes out when the view CHANGES (and on client join):
            # it carries the survey chart (~1-3 MB), so it must not ride
            # along with every command; snapshots keep the live state fresh.
            if session.view_planet is not None and changed:
                _broadcast(app, session.surface_world_info(session.view_planet))
    elif cmd.type == "view_region":
        # The small true-scale 3D section ("сам небольшой 3д участок"):
        # rendered by the sim from the planet's own truth, presentation only.
        if session.view_planet is None:
            _broadcast(
                app,
                json.dumps({"type": "error", "detail": "view_region requires a surface view"}),
            )
        elif cmd.cx is None or cmd.cy is None:
            _broadcast(app, json.dumps({"type": "error", "detail": "view_region needs cx/cy"}))
        else:
            try:
                _broadcast(
                    app,
                    session.region_info(
                        session.view_planet, int(cmd.cx), int(cmd.cy), lod=bool(cmd.lod)
                    ),
                )
            except Exception as exc:
                log.error("region_error", error=str(exc))
                _broadcast(app, json.dumps({"type": "error", "detail": "region failed"}))
    elif cmd.type == "view_lineage":
        # Viewer summary menu (2026-12-06): the family tree + live routes.
        _broadcast(app, session.lineage_msg())
    elif cmd.type == "ai_mode":
        # §58.9: the AI chat bridge. The text becomes a VALIDATED envelope
        # executed through dispatch_bot_action -- the client never touches
        # the sim directly (I-8 holds: one new gated channel, no truth leak).
        session.ai_mode_cmd(str(cmd.ship_id or ""), cmd.on)
    elif cmd.type == "ai_prompt":
        _broadcast(app, session.ai_prompt_cmd(str(cmd.ship_id or "")))
    elif cmd.type == "ai_chat":
        session.ai_chat_cmd(str(cmd.ship_id or ""), str(cmd.text or ""))
    elif cmd.type == "api_key_set":
        # N25: the NAMED key store (session memory; I-9 -- the value never
        # rides a snapshot/log/event back). The client is a remote control.
        session.api_key_set_cmd(
            str(cmd.name or ""),
            str(cmd.key or ""),
            cmd.base_url,
            cmd.model,
            cmd.prompt_variant,
        )
    elif cmd.type == "api_key_remove":
        session.api_key_remove_cmd(str(cmd.name or ""))
    elif cmd.type == "api_key_bind":
        session.api_key_bind_cmd(str(cmd.ship_id or ""), str(cmd.name or ""))
    elif cmd.type == "api_key_unbind":
        session.api_key_unbind_cmd(str(cmd.ship_id or ""))
    _publish_events(session)
    for pkt in session._event_out.drain():
        _broadcast(app, pkt)
    _broadcast(app, session.snapshot_msg())


async def _run_loop(app: FastAPI) -> None:
    """Drive the sim; adaptive warp so every flight lasts ~half a minute.

    Pacing is deadline-based (owner 2026-12-07 "честные n лет за секунду"):
    the old `sleep(1/tps) AFTER the step` turned every step's compute time
    into a permanent slowdown (a 30 ms step at 20 tps ran the clock at 80%
    of the promised rate). Now each beat is scheduled at next_beat = start +
    k/tps; if the PC cannot hold the beat, the loop runs flat-out and the
    measured rate + overload flag go into every snapshot so the viewer can
    honestly report the real years-per-second.

    Night 25 (slice A, owner bug «всё зависает»): the stride of one beat is
    capped by the MEASURED per-tick cost (_record_step_cost -> _capped_stride)
    so the EXPECTED sim.step call stays under BEAT_BUDGET_S. The old loop
    could spend tens of seconds inside ONE call at a high multiplier --
    answering no commands and shipping no snapshots (frozen UI, the manual
    AI agent stuck at «Ждём первый ответ шлюза…»). High multipliers are
    reached honestly now: MANY capped beats per second; real_tps/overloaded
    keep the rate report truthful (overloaded stays true when even stride 1
    misses the beat). Wall time here is the GATEWAY loop, OUTSIDE the sim
    kernel -- I-5 forbids clocks inside sim logic only. Above the cap the
    owner directive still holds: WARP_FAST_THRESHOLD routes huge strides
    to the sim's own bounded fast path, exactly as before.
    A beat that raises is logged and skipped; LOOP_ERROR_LIMIT consecutive
    failures log ONE loud structured diagnosis with the traceback, and the
    loop keeps limping -- /api/health stays alive for diagnosis, the
    process is never crashed by a repeating error.
    """
    next_beat = time.monotonic()
    win_t0 = next_beat
    win_steps = 0
    consecutive_errors = 0
    while True:
        try:
            while not app.state.queue.empty():
                cmd = app.state.queue.get_nowait()  # sync: never block the loop
                try:
                    await _apply_command(app, cmd)
                except Exception as exc:
                    # N31-C (C2-3): a raising command (a restart build
                    # failure, a corrupt payload) answers the owner with
                    # ONE honest error packet -- never dies into the log
                    # only. The beat's own except keeps the loop alive.
                    _broadcast(app, json.dumps({"type": "error", "detail": (
                        f"команда {cmd.type} не исполнена: "
                        f"{type(exc).__name__}")}))
                    log.error("command_failed", cmd=cmd.type,
                              error=str(exc))
            session: SimSession = app.state.session
            if not session.paused:
                sim = session.sim
                tick_before = sim.tick
                remaining = sim.min_transit_remaining()
                stride = _capped_stride(session, remaining)
                step_t0 = time.monotonic()
                sim.step(stride, extra_active_planet=session.view_planet)
                step_wall = time.monotonic() - step_t0
                # N36: the two bands pace independently -- the slow path
                # feeds the per-tick EMA, a warp call feeds the adaptive
                # fast cap. Folding a warp call into the per-tick EMA would
                # poison the slow band (sublinear cost / huge stride reads
                # as a tiny per-tick number and un-caps the next slow
                # beat into a multi-second freeze).
                if stride > simmod.WARP_FAST_THRESHOLD:
                    _record_fast_cost(session, step_wall, stride)
                else:
                    _record_step_cost(session, step_wall, stride)
                win_steps += 1
                session._win_ticks += sim.tick - tick_before
                _measure_rate(
                    session, win_t0, win_steps, sim.tick - tick_before
                )
                if time.monotonic() - win_t0 >= RATE_WINDOW_S:
                    win_t0 = time.monotonic()
                    win_steps = 0
                # N25: the auto-pilot scheduler rides SIM time (I-5) -- the
                # pump checks the bound probes' due ticks each beat and
                # never blocks (the LLM call leaves for a worker thread).
                session.api_pilot_pump()
                _publish_events(session)
                for pkt in session._event_out.drain():
                    _broadcast(app, pkt)
                _broadcast(app, session.snapshot_msg())
            consecutive_errors = 0
        except Exception as exc:
            # Night 25 (slice A): the old broad except swallowed a
            # REPEATING error silently forever -- the sim froze while the
            # process lived. Bounded counter now: the first failure logs
            # with its consecutive number; the LOOP_ERROR_LIMIT-th in a row
            # logs ONE loud structured diagnosis (traceback), then the
            # counter stays quiet until a healthy beat resets it.
            consecutive_errors += 1
            if consecutive_errors == LOOP_ERROR_LIMIT:
                log.error(
                    "gateway_loop_stuck",
                    consecutive=consecutive_errors,
                    error=str(exc),
                    traceback="".join(traceback.format_exception(exc)),
                    hint="beat keeps failing; process alive for diagnosis "
                    "via /api/health",
                )
            else:
                log.error(
                    "gateway_loop_error",
                    error=str(exc),
                    consecutive=consecutive_errors,
                )
        session = app.state.session
        now = time.monotonic()
        next_beat += 1.0 / session.tps
        if next_beat < now:
            # Behind the beat (slow step or paused gap): resync instead of
            # banking the debt -- otherwise a single hiccup slows every
            # following beat forever and the honest rate never recovers.
            next_beat = now
        await asyncio.sleep(max(0.0, next_beat - now))


def _capped_stride(session: SimSession, remaining: int | None) -> int:
    """Night 25 (slice A) + N36: the stride for the next beat, honestly bounded.

    Pure function (unit-tested in tests/test_gateway.py). Two bands:

    - SLOW band (requested stride <= simmod.WARP_FAST_THRESHOLD): the
      historical behavior -- min(multiplier, exact-arrival cap, the
      per-tick cost cap), floored at 1. The budget cap keeps the EXPECTED
      sim.step call under BEAT_BUDGET_S using the measured per-tick EMA.

    - WARP band (requested stride > simmod.WARP_FAST_THRESHOLD, N36): the
      stride is min(requested, the adaptive `fast_stride_cap`, the
      exact-arrival cap). The warp call's work is BOUNDED by the kernel
      (WARP_MAX_DECIDE_ROUNDS decide rounds, WARP_SURFACE_BUDGET_MAX
      surface ticks) -- sublinear in the stride -- so the per-tick EMA of
      the SLOW path must never gate it (the night-36 bug: a mining
      fleet's ~400 us/tick capped the stride at 505 < 600 forever, the
      warp never engaged, and every slider position delivered the same
      ~0.005 years/s while honestly reporting "не тянет"). The cap
      adapts per measured call in _record_fast_cost.
    """
    stride = max(1, int(session.multiplier))
    if remaining is not None:
        # Never overshoot the next arrival (exact-arrival events).
        stride = min(stride, int(remaining))
    warp_threshold = simmod.WARP_FAST_THRESHOLD
    if stride > warp_threshold:
        # WARP band: the adaptive cap gates, the slow per-tick EMA NEVER
        # does (a ~400 us/tick fleet would clip the stride back below the
        # threshold and the warp would never engage -- the night-36 bug).
        if stride > int(session.fast_stride_cap):
            stride = max(
                warp_threshold + 1, min(stride, int(session.fast_stride_cap))
            )
    else:
        cost = session.step_cost_ema
        if cost > 0.0:
            stride = min(stride, max(1, int(BEAT_BUDGET_S / cost)))
    return max(1, stride)


def _record_fast_cost(session: SimSession, duration_s: float, stride: int) -> None:
    """N36: fold one measured WARP call into the adaptive fast-stride cap.

    The warp call's cost is sublinear in the stride (bounded decide rounds
    + bounded surface budget), so a multiplicative controller converges:
    the next cap moves toward stride * FAST_BEAT_TARGET_S / duration,
    smoothed over an EMA of the measured cost to avoid oscillation, and
    clamped into [WARP_FAST_THRESHOLD+1, FAST_STRIDE_CEILING]. A pause gap
    or a tiny stride never shrinks the band below the warp threshold (the
    loop must be able to ask for warp again the instant the owner drags
    the slider up).
    """
    if stride <= simmod.WARP_FAST_THRESHOLD or duration_s <= 0.0:
        return
    cost = session.fast_cost_ema
    session.fast_cost_ema = (
        duration_s if cost is None else cost * 0.6 + duration_s * 0.4
    )
    ratio = min(4.0, max(0.25, FAST_BEAT_TARGET_S / session.fast_cost_ema))
    cap = int(stride * ratio)
    floor = simmod.WARP_FAST_THRESHOLD + 1
    session.fast_stride_cap = max(floor, min(FAST_STRIDE_CEILING, cap))


def _record_step_cost(session: SimSession, duration_s: float, stride: int) -> None:
    """Fold one measured sim.step call into the per-tick cost EMA.

    The first real measurement REPLACES the conservative STEP_COST_SEED
    prior (no slow ramp-up); later samples fold in with weight
    STEP_COST_EMA_W. Monotonic wall time is the GATEWAY loop's own concern
    (outside the sim kernel; I-5 forbids clocks inside sim logic only) --
    the sim itself never sees a clock.
    """
    if stride <= 0 or duration_s <= 0.0:
        return
    per_tick = duration_s / stride
    if session.cost_measured:
        session.step_cost_ema = (
            session.step_cost_ema * (1.0 - STEP_COST_EMA_W)
            + per_tick * STEP_COST_EMA_W
        )
    else:
        session.step_cost_ema = per_tick
        session.cost_measured = True


def _measure_rate(
    session: SimSession, win_t0: float, win_steps: int, win_ticks: int
) -> None:
    """Fold a finished step into the window; close it when the window is due.

    Called right after sim.step: win_t0/win_steps track real wall time since
    the window opened, win_ticks the sim ticks actually advanced (the stride
    may be clamped by an exact arrival). The snapshot carries real_tps (the
    measured BEATS pace), real_ticks_s (N36: the measured TICKS pace -- the
    number the owner's slider actually bought) and overloaded (the ticks
    pace fell under OVERLOAD_FRACTION of the requested tps*multiplier).
    """
    elapsed = time.monotonic() - win_t0
    if elapsed <= 0.0 or win_steps <= 0:
        return
    if elapsed < RATE_WINDOW_S:
        # Rolling estimate mid-window keeps the flag fresh on the slider
        # jumps; the window close in the loop refreshes it again.
        est = win_steps / elapsed
        session.real_tps = session.real_tps * 0.7 + est * 0.3
        ticks_est = session._win_ticks / elapsed
        session.real_ticks_s = session.real_ticks_s * 0.7 + ticks_est * 0.3
        return
    session.real_tps = win_steps / elapsed
    session.real_ticks_s = session._win_ticks / elapsed
    requested = max(1.0, session.tps) * max(1.0, session.multiplier)
    session.overloaded = session.real_ticks_s < OVERLOAD_FRACTION * requested
    session._win_ticks = 0


def _purge_child(app: FastAPI, port: int) -> None:
    """Drop a DEAD child from the registry (close its log sink; the process
    has already exited, so the Popen is only reaped)."""
    entry = app.state.sims.pop(port, None)
    if entry is None:
        return
    proc = entry["proc"]
    try:
        if proc.poll() is not None:
            proc.wait(timeout=0)  # reap the zombie so pid stays honest
    except Exception:
        pass
    try:
        entry["log"].close()
    except Exception:
        pass


def _shutdown_children(app: FastAPI) -> None:
    """Lifespan teardown: the control plane OWNS its children -- a primary
    that exits cleanly terminates them (a hard crash can leak them; that
    honest limitation is documented in TZ-SIM-MENU)."""
    for _port, entry in list(app.state.sims.items()):
        proc = entry["proc"]
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    pass
        try:
            entry["log"].close()
        except Exception:
            pass
    app.state.sims.clear()


def create_app(
    *,
    seed: int = 42,
    tps: float = DEFAULT_TPS,
    bots: int = 3,
    bot_module: str | None = None,
    runs_root: Path = Path("runs"),
    port: int = 8765,
) -> FastAPI:
    """Build the gateway app. Batch mode never imports this module."""
    if bot_module is None:
        # Owner directive 2026-12-01: the real pilot is my_bot (the demo bot is
        # a contract reference only). Override with VNP_BOT_MODULE / --bot-module.
        bot_module = os.environ.get("VNP_BOT_MODULE", "vnp_sim.units.my_bot")
    app = FastAPI(title="vnp-sim gateway", version="0.3.0")
    session = SimSession(
        seed=seed, tps=tps, bots=bots, bot_module=bot_module, runs_root=runs_root
    )
    app.state.session = session
    app.state.clients: set[Client] = set()
    app.state.queue: asyncio.Queue[Command] = asyncio.Queue()
    # N26-C (TZ-SIM-MENU): this gateway's own port (published in /api/sims)
    # and the CHILD registry it owns as the control plane.
    app.state.port = int(port)
    app.state.sims: dict[int, dict] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(_run_loop(app))
        yield
        task.cancel()
        _shutdown_children(app)  # N26-C: owned children die with the parent
        for client in list(app.state.clients):
            # Night 25 (slice A): offer(), not bare put_nowait -- the shed
            # policy keeps slow clients in the set with FULL outboxes, and
            # a bare put_nowait sentinel would raise QueueFull at shutdown.
            client.offer("")
        app.state.session._close_corpus()

    app.router.lifespan_context = lifespan

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        s: SimSession = app.state.session
        return {
            "ok": True,
            "tick": s.sim.tick,
            "years": round(s.sim.years, 3),
            "mode": "surface" if s.view_planet else "space",
            "ships": len(s.sim.ships),
            "paused": s.paused,
            "tps": s.tps,
            "real_tps": round(s.real_tps, 2),
            "real_ticks_s": round(s.real_ticks_s, 1),
            "overloaded": s.overloaded,
            "multiplier": s.multiplier,
            "warp": s.multiplier > simmod.WARP_FAST_THRESHOLD,
            "clients": len(app.state.clients),
        }

    # ---------- N26-C (TZ-SIM-MENU): the REST control plane ----------

    @app.get("/api/sims")
    async def list_sims() -> dict[str, Any]:
        """The registry this gateway owns: its OWN session + its children.

        A child gateway serves the same route but its registry is EMPTY --
        the LIST always comes from the PRIMARY (the client remembers which
        one it is). `alive` is a LAZY /api/health probe (a hung process is
        still an honest row, alive=false); a child whose PROCESS exited is
        purged from the registry right here.
        """
        s: SimSession = app.state.session
        me = {
            "port": app.state.port,
            "seed": s.seed,
            "tps": s.tps,
            "multiplier": s.multiplier,
            "bots": s.bots_started,
            "ships": len(s.sim.ships),
            # galaxy: null = the real neighborhood; {seed, stars} = the mode.
            "galaxy": (
                None
                if s.galaxy_seed is None
                else {"seed": s.galaxy_seed, "stars": s.galaxy_stars}
            ),
            "years": round(s.sim.years, 3),
            "tick": s.sim.tick,
            "paused": s.paused,
        }
        live_rows: list[tuple[int, dict]] = []
        dead: list[int] = []
        for port_no, entry in sorted(app.state.sims.items()):
            if entry["proc"].poll() is not None:
                dead.append(port_no)  # the process is gone: purge honestly
            else:
                # N31-C (C2-2): the row is SNAPSHOT here, BEFORE the await:
                # a concurrent poll (or a purge) used to be able to remove
                # the entry from app.state.sims while the health probes
                # were in flight -- the re-read below then raised KeyError
                # and the polled endpoint 500ed.
                live_rows.append((port_no, entry))
        # N31-A (night 31, the owner's parallel-sims report): a FRESH child
        # inside its startup window (age < CHILD_HEALTH_TIMEOUT_S) is
        # honest about being mid-catch-up: the lazy probe must give it a
        # wider window (one long beat measured 4.5 s in N27) and the row
        # carries `warming` so the client says «стартует…» instead of the
        # alarming «не отвечает» right after a successful spawn.
        now = time.monotonic()
        checks = await asyncio.gather(
            *(
                asyncio.to_thread(
                    _fetch_json,
                    f"http://127.0.0.1:{p}/api/health",
                    CHILD_HTTP_TIMEOUT_S
                    if now - entry["started_at_monotonic"] >= CHILD_HEALTH_TIMEOUT_S
                    else CHILD_HEALTH_POLL_TIMEOUT_S,
                )
                for p, entry in live_rows
            )
        )
        children = [
            {
                "port": p,
                "pid": entry["pid"],
                "params": entry["params"],
                "spawned_at": entry["spawned_at"],
                # warming: the child is still inside its honest startup
                # window (the spawn POST itself verified it healthy once).
                "warming": (
                    now - entry["started_at_monotonic"] < CHILD_HEALTH_TIMEOUT_S
                ),
                # alive: the health probe answered ok; years/tick: the child's
                # OWN clock from that probe (honest live age, not a guess).
                "alive": bool(health is not None and health.get("ok")),
                "years": (
                    None if health is None else health.get("years")
                ),
                "tick": (
                    None if health is None else health.get("tick")
                ),
            }
            for (p, entry), health in zip(live_rows, checks, strict=True)
        ]
        for p in dead:
            _purge_child(app, p)
        return {"me": me, "children": children}

    @app.post("/api/sims")
    async def spawn_sim(req: SimSpawnRequest) -> Response:
        """Spawn a PARALLEL sim: a fresh gateway PROCESS on a free port.

        One sim = one process (the accepted N26-C decision): honest
        parallelism, no shared kernel state, zero risk to the determinism
        anchors. The child is `sys.executable -m vnp_sim gateway --port
        <p> ...` with the galaxy mode passed through the ENV of the child
        only (the parent's own environment is never mutated); this request
        then WAITS (without blocking the event loop) for the child's
        /api/health -- the honest wire proof -- and registers it.
        """
        s: SimSession = app.state.session
        # Honest defaults: the session's own seed/tps; the CLI bots default.
        seed = int(req.seed) if req.seed is not None else s.seed
        tps = s.tps if req.tps is None else min(max(float(req.tps), MIN_TPS), MAX_TPS)
        bots = 2 if req.bots is None else max(0, int(req.bots))
        g_seed, g_stars = _resolve_galaxy_params(req.galaxy_seed, req.galaxy_stars)
        port = 0
        for cand in range(CHILD_PORT_BASE, CHILD_PORT_BASE + CHILD_PORT_SCAN):
            if cand in app.state.sims:
                continue
            if not _port_listening(cand):
                port = cand
                break
        if port == 0:
            return JSONResponse(
                status_code=503,
                content={
                    "detail": (
                        "нет свободного порта в диапазоне "
                        f"{CHILD_PORT_BASE}..{CHILD_PORT_BASE + CHILD_PORT_SCAN - 1}"
                    )
                },
            )
        # The child env: the parent env with the RESOLVED galaxy mode made
        # EXPLICIT -- on -> both VON_GALAXY_* vars; off -> both REMOVED so an
        # inherited parent mode cannot sneak into a child asked to be OFF.
        # (A COPY: the parent's own os.environ is never mutated. A None
        # galaxy_seed resolves through _resolve_galaxy_params to the
        # parent's env mode -- the honest CLI installation default.)
        env = dict(os.environ)
        if g_seed is None:
            env.pop("VON_GALAXY_SEED", None)
            env.pop("VON_GALAXY_STARS", None)
        else:
            env["VON_GALAXY_SEED"] = str(g_seed)
            env["VON_GALAXY_STARS"] = str(g_stars)
        argv = [
            sys.executable,
            "-m",
            "vnp_sim",
            "gateway",
            "--port",
            str(port),
            "--seed",
            str(seed),
            "--tps",
            str(tps),
            "--bots",
            str(bots),
        ]
        params = {
            "seed": seed,
            "galaxy_seed": g_seed,
            "galaxy_stars": (g_stars if g_seed is not None else None),
            "bots": bots,
            "tps": tps,
        }
        # The child's stderr goes to a real file: a child that never answers
        # must leave honest diagnostics, not a DEVNULL void.
        session.runs_root.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        log_fh = (session.runs_root / f"child-{port}-{ts}.log").open("wb")
        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(_REPO_ROOT),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=log_fh,
            )
        except OSError as exc:
            log_fh.close()
            return JSONResponse(
                status_code=503,
                content={"detail": f"не удалось запустить процесс: {exc}"},
            )
        app.state.sims[port] = {
            "port": port,
            "pid": proc.pid,
            "params": params,
            "spawned_at": datetime.now(UTC).isoformat(),
            # N31-A: monotonic birth mark for the `warming` row field + the
            # wider lazy-probe window in GET /api/sims.
            "started_at_monotonic": time.monotonic(),
            "proc": proc,
            "log": log_fh,
        }
        health_url = f"http://127.0.0.1:{port}/api/health"
        deadline = time.monotonic() + CHILD_HEALTH_TIMEOUT_S
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break  # the child died under our hands: stop polling
            if await asyncio.to_thread(_http_ok, health_url):
                log.info(
                    "sim_child_up",
                    port=port,
                    pid=proc.pid,
                    seed=seed,
                    galaxy_seed=g_seed,
                )
                return {
                    "port": port,
                    "pid": proc.pid,
                    "params": params,
                }
            await asyncio.sleep(CHILD_HEALTH_POLL_S)
        # Honest failure: kill the child we own, drop the registry entry.
        exit_code = proc.poll()
        if exit_code is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                # N31-C (C2-9): reap after the kill -- a dropped Popen handle
                # with an un-reaped SIGKILLed child leaves a zombie until the
                # parent exits.
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    pass
        _purge_child(app, port)
        if exit_code is not None:
            detail = (
                "дочерний шлюз умер при старте "
                f"(код {exit_code}); журнал: runs/realtime/child-{port}-{ts}.log"
            )
        else:
            detail = (
                "дочерний шлюз не ответил /api/health за "
                f"{CHILD_HEALTH_TIMEOUT_S:.0f} с; журнал: "
                f"runs/realtime/child-{port}-{ts}.log"
            )
        return JSONResponse(status_code=503, content={"detail": detail})

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        session: SimSession = app.state.session
        client = Client(ws)
        sender = asyncio.create_task(_client_sender(app, client))
        app.state.clients.add(client)
        client.offer(session.universe_info())
        # A client joining mid-surface-view needs the terrain FIRST.
        if session.view_planet is not None:
            client.offer(session.surface_world_info(session.view_planet))
        # Night 25 (slice A): force the ai_chat block onto the first
        # snapshot of a joining viewer (the ride policy omits unchanged
        # content; a fresh client has no previous block to keep).
        # N27-D (leftover 6): force `events_history` the same way -- a
        # console joining a LIVE run seeds its tape with the run's past
        # here (the change policy would wait for the next world event).
        client.offer(
            session.snapshot_msg(force_ai_chat=True, force_events_history=True)
        )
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
    bots: int = 3,
    bot_module: str | None = None,
    log_level: str = "INFO",
) -> None:
    """Console entry: `python -m vnp_sim gateway`."""
    import logging

    import uvicorn

    logging.getLogger("uvicorn").setLevel(log_level.upper())
    app = create_app(seed=seed, tps=tps, bots=bots, bot_module=bot_module, port=port)
    print("vnp-sim gateway (ASTRO v2)")
    print(f"  websocket : ws://{host}:{port}/ws")
    print(f"  health     : http://{host}:{port}/api/health")
    print(f"  sims       : GET/POST http://{host}:{port}/api/sims (N26-C)")
    print(f"  seed={seed} tps={tps} probes={bots} (autonomous)")
    print("  viewer     : start VonViewer (via start_von.bat)")
    # ws="wsproto": uvicorn's `websockets`-based impl drops client->server
    # frames with websockets>=17 (verified 2026-11-29); wsproto is stable here.
    uvicorn.run(app, host=host, port=port, log_level=log_level.lower(), ws="wsproto")
