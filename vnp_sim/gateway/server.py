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

Transport robustness: per-client outbox + sender task; the tick loop never
awaits sockets; a failing tick/command is logged and skipped. Batch determinism
(I-6) is defined on demo runs; gateway runs write an observation corpus under
runs/realtime/.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from vnp_sim.core.events import EventBus, JsonlEventSink, SimEvent
from vnp_sim.lineage.db import LineageRecorder
from vnp_sim.protocol import PROTOCOL_VERSION, Command
from vnp_sim.universe import sim as simmod
from vnp_sim.universe.catalog import SPECTRAL_COLOR_HEX
from vnp_sim.universe.sim import SimState
from vnp_sim.world import deposits as deposits_mod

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
# N25 (TZ-AI-API): the AUTO-PILOT decision cadence, SIM ticks (I-5: no wall
# clocks inside the kernel; the gateway-side scheduler is the honest clock).
# Reuses the §58.5 manual cadence (scripts/ai_manual_server.py DECIDE_STRIDE
# = 3600 ticks) so a bound probe thinks on the same clock the owner's
# copy-paste loop used; wall time between decisions scales with the slider.
API_DECIDE_STRIDE_TICKS = 3600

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
        self.episode_id = f"rt-{seed}"
        self._bot_module = bot_module
        self._sink: JsonlEventSink | None = None
        self._lineage: LineageRecorder | None = None
        self._build(seed, bots, bot_module)

    def _build(self, seed: int, bots: int, bot_module: str) -> None:
        self.seed = int(seed)
        self.bus = EventBus()
        self.sim = SimState.create(self.seed)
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
        # §58.9: the AI-chat state lives in the SESSION, never in the sim
        # state (the kernel/golden slice are untouched); restart clears it.
        self.ai_chats: dict[str, dict] = {}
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

    def restart(self, seed: int | None = None) -> None:
        bots = sum(1 for s in self.sim.ships.values() if s.is_bot)
        self._close_corpus()
        self._build(
            seed if seed is not None else self.seed,
            bots=bots,
            bot_module=self._bot_module,
        )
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
                "radius_km": p.radius_km,
                "temp_c": p.temp_c,
                "resource_rich": p.resource_rich,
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

    def _chat_state(self, ship_id: str) -> dict:
        return self.ai_chats.setdefault(ship_id, {"mode": False, "log": []})

    def _chat_entry(self, dir_: str, text: Any, tick: int | None = None) -> dict:
        t = str(text)
        return {
            "dir": dir_,
            "text": t[: self.CHAT_TEXT_MAX],
            "tick": int(self.sim.tick if tick is None else tick),
        }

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
        block and whether actions execute)."""
        out = []
        for ship_id, st in self.ai_chats.items():
            if len(st["log"]) > self.CHAT_LOG_TAIL:
                del st["log"][: len(st["log"]) - self.CHAT_LOG_TAIL]
            if not st["mode"] and not st["log"]:
                continue
            ship = self.sim.ships.get(ship_id)
            out.append(
                {
                    "ship_id": ship_id,
                    "mode": bool(st["mode"]),
                    "alive": ship is not None,
                    "state": (ship.state if ship is not None else ""),
                    "verdict": (ship.last_result if ship is not None else None),
                    "log": st["log"][-self.CHAT_SNAPSHOT_TAIL :],
                }
            )
        return out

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

        obs = build_observation(self.sim, ship)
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
        st["log"].append(self._chat_entry("owner", text))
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
        self._ai_execute(ship, st, action)
        for t in list(ship.thoughts)[thoughts_before:][-3:]:
            st["log"].append(self._chat_entry("sim", f"мысль: {t.get('text', '')}"))

    def _ai_execute(
        self, ship: Any, st: dict, action: dict[str, Any] | None, prefix: str = ""
    ) -> None:
        """The SHARED §58.9 execution tail (the chat paste AND the N25
        auto-pilot): run the returned action through dispatch_bot_action --
        ONE public path (I-1) -- then log the world's verdict and feed the
        agent memory (§60). H1 containment: a failing action is one honest
        chat line, never a crash of the chat, the loop or the fleet."""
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
                "sim", f"{prefix}действие: {atype}; вердикт мира: {verdict_txt}"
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

            # The observation is built ON the event loop thread (serialized
            # with sim.step -- a consistent read); ONLY the network call
            # leaves for the worker thread.
            obs = build_observation(self.sim, ship)
            backend = ApiBackend(entry)
            try:
                envelope = await asyncio.to_thread(backend.decide, obs)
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
            from vnp_sim.ai.runtime import step as ai_step

            adapter = _PreDecidedBackend(envelope)
            thoughts_before = len(ship.thoughts)
            action = ai_step(self.sim, ship, adapter)
            self._ai_execute(ship, st, action, prefix=f"[авто {key_name}] ")
            for t in list(ship.thoughts)[thoughts_before:][-3:]:
                st["log"].append(self._chat_entry("sim", f"мысль: {t.get('text', '')}"))
        finally:
            self._api_inflight.discard(ship_id)

    def snapshot_msg(self) -> str:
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
                    "overloaded": self.overloaded,
                    "star_name": star.name,
                    "planet_name": planet.name,
                    "planet_id": planet.id,
                    "hop_menus": hop_menus,
                    "agents": self._agents_block(),
                    "ai_chat": self.ai_chat_block(),
                    "api_keys": self.api_keys_block(),
                    # PHASE 10 slice 2 (additive, view-only): the technology
                    # ladder's proven-experiment status (TZ-SIM-DEEPENING §1).
                    "tech_progress": sim.tech_progress(),
                }
            )
            return json.dumps(data)
        ships = tuple(s.to_view(sim.tick, sim) for s in sim.ships.values())
        return json.dumps(
            {
                "type": "space_snapshot",
                "protocol_version": PROTOCOL_VERSION,
                "tick": sim.tick,
                "years": round(sim.years, 4),
                "paused": self.paused,
                "tps": self.tps,
                "real_tps": round(self.real_tps, 2),
                "overloaded": self.overloaded,
                "multiplier": self.multiplier,
                "ships": ships,
                "drones_in_transit": sim.drones_in_transit(),
                "agents": self._agents_block(),
                "ai_chat": self.ai_chat_block(),
                "api_keys": self.api_keys_block(),
                # PHASE 10 slice 2 (additive, view-only): the technology
                # ladder's proven-experiment status (TZ-SIM-DEEPENING §1).
                "tech_progress": sim.tech_progress(),
            }
        )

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
        _EVENT_OUT.append(pkt)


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


_EVENT_OUT = _EventOut()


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
        if cmd.unit_id and cmd.planet_id:
            if session.view_planet is None:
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
        session.restart(cmd.seed)
        _broadcast(app, session.universe_info())
    elif cmd.type == "set_time_scale":
        if cmd.multiplier is not None:
            session.multiplier = min(max(1.0, float(cmd.multiplier)), 1e9)
    elif cmd.type == "travel_to":
        if cmd.star_id and cmd.ship_id in sim.ships:
            sim.travel_to(cmd.ship_id, cmd.star_id)
    elif cmd.type == "travel_to_planet":
        if cmd.planet_id and cmd.ship_id in sim.ships:
            sim.travel_to_planet(cmd.ship_id, cmd.planet_id)
    elif cmd.type == "deploy":
        if cmd.ship_id in sim.ships:
            sim.deploy(cmd.ship_id)
    elif cmd.type == "recall":
        if cmd.ship_id in sim.ships:
            sim.recall(cmd.ship_id)
    elif cmd.type == "build":
        if cmd.ship_id in sim.ships:
            sim.build_child(cmd.ship_id)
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
    for pkt in _EVENT_OUT.drain():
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
    """
    next_beat = time.monotonic()
    win_t0 = next_beat
    win_steps = 0
    while True:
        try:
            while not app.state.queue.empty():
                cmd = app.state.queue.get_nowait()  # sync: never block the loop
                await _apply_command(app, cmd)
            session: SimSession = app.state.session
            if not session.paused:
                sim = session.sim
                tick_before = sim.tick
                remaining = sim.min_transit_remaining()
                stride = max(1, int(session.multiplier))
                if remaining is not None:
                    # Never overshoot the next arrival (exact-arrival events).
                    stride = min(stride, remaining)
                # Owner directive (2026-12-01): the time slider must reach
                # millions of years per second, so the multiplier is honored
                # in full. Above WARP_FAST_THRESHOLD the sim itself switches
                # to fast warp (surfaces/bot polls pause — documented class-C
                # artifact; the viewer shows a warp notice). At research pace
                # (multiplier <= threshold) everything stays live as before.
                sim.step(stride, extra_active_planet=session.view_planet)
                win_steps += 1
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
                for pkt in _EVENT_OUT.drain():
                    _broadcast(app, pkt)
                _broadcast(app, session.snapshot_msg())
        except Exception as exc:
            log.error("gateway_loop_error", error=str(exc))
        session = app.state.session
        now = time.monotonic()
        next_beat += 1.0 / session.tps
        if next_beat < now:
            # Behind the beat (slow step or paused gap): resync instead of
            # banking the debt -- otherwise a single hiccup slows every
            # following beat forever and the honest rate never recovers.
            next_beat = now
        await asyncio.sleep(max(0.0, next_beat - now))


def _measure_rate(
    session: SimSession, win_t0: float, win_steps: int, win_ticks: int
) -> None:
    """Fold a finished step into the window; close it when the window is due.

    Called right after sim.step: win_t0/win_steps track real wall time since
    the window opened, win_ticks the sim ticks actually advanced (the stride
    may be clamped by an exact arrival). The snapshot carries real_tps (the
    measured pace) and overloaded (real_tps < OVERLOAD_FRACTION * tps).
    """
    elapsed = time.monotonic() - win_t0
    if elapsed <= 0.0 or win_steps <= 0:
        return
    if elapsed < RATE_WINDOW_S:
        # Rolling estimate mid-window keeps the flag fresh on the slider
        # jumps; the window close in the loop refreshes it again.
        est = win_steps / elapsed
        session.real_tps = session.real_tps * 0.7 + est * 0.3
        return
    session.real_tps = win_steps / elapsed
    session.overloaded = session.real_tps < OVERLOAD_FRACTION * session.tps


def create_app(
    *,
    seed: int = 42,
    tps: float = DEFAULT_TPS,
    bots: int = 3,
    bot_module: str | None = None,
    runs_root: Path = Path("runs"),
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
            "years": round(s.sim.years, 3),
            "mode": "surface" if s.view_planet else "space",
            "ships": len(s.sim.ships),
            "paused": s.paused,
            "tps": s.tps,
            "real_tps": round(s.real_tps, 2),
            "overloaded": s.overloaded,
            "multiplier": s.multiplier,
            "warp": s.multiplier > simmod.WARP_FAST_THRESHOLD,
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
        # A client joining mid-surface-view needs the terrain FIRST.
        if session.view_planet is not None:
            client.offer(session.surface_world_info(session.view_planet))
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
    bots: int = 3,
    bot_module: str | None = None,
    log_level: str = "INFO",
) -> None:
    """Console entry: `python -m vnp_sim gateway`."""
    import logging

    import uvicorn

    logging.getLogger("uvicorn").setLevel(log_level.upper())
    app = create_app(seed=seed, tps=tps, bots=bots, bot_module=bot_module)
    print("vnp-sim gateway (ASTRO v2)")
    print(f"  websocket : ws://{host}:{port}/ws")
    print(f"  health     : http://{host}:{port}/api/health")
    print(f"  seed={seed} tps={tps} probes={bots} (autonomous)")
    print("  viewer     : start VonViewer (via start_von.bat)")
    # ws="wsproto": uvicorn's `websockets`-based impl drops client->server
    # frames with websockets>=17 (verified 2026-11-29); wsproto is stable here.
    uvicorn.run(app, host=host, port=port, log_level=log_level.lower(), ws="wsproto")
