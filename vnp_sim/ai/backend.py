"""Policy backends (§58.5): RULE / MANUAL / API behind one interface.

- RuleBackend: wraps an EXISTING fleet pilot (the Bot contract) and turns
  its actions into template thoughts -- the fleet flies byte-identically,
  but now the summary panel shows WHAT it does and WHY (the numbers come
  from the same observation the pilot decided on).
- ManualBackend: the file-queue loop. The runtime writes
  runs/ai/<ship_id>/observation.json PLUS the paste-ready prompt.txt
  (the §58.3.4 prompt + the observation -- night-7 copy-paste bridge) and
  waits for decision.json OR answer.txt (the RAW external-chat text; the
  envelope is extracted from markdown fences/prose automatically); a
  timeout is an honest skip (a reflect thought: "решение не поступило").
  This is the "ИИ -- сам агент-разработчик" mode: the developer-agent (or
  the owner, by hand) plays the probe's AI without an API key.
- ApiBackend: the REAL external-LLM wire (N25, TZ-AI-API; the registry:
  docs/LLM-PROVIDERS-2026-12.md). OpenAI-compatible POST {base_url}/chat/
  completions with `Authorization: Bearer <key>`: system = the §58.3.4
  prompt (full/compact variant -- a key-entry knob), user = the SAME
  observation block the copy-paste bridge ships (manual.build_user_message),
  temperature 0, one request per decision. The reply runs through
  manual.extract_envelope (markdown fences tolerated). Keys NEVER live in
  this repo: the gateway stores them in SESSION memory only (the owner
  pastes them in the Godot UI) and hands a key ENTRY dict to this backend;
  the key value never enters any snapshot, chat log, event, corpus write or
  exception message (invariant I-9 -- the errors carry the provider's HTTP
  status/timeout class, never the header). `transport` is injectable: the
  default `http_transport` does the sync httpx call, tests swap the wire.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vnp_sim.ai.protocol import VON_AI_PROTOCOL, parse_envelope

# The ManualBackend wait window per decision (seconds). A real LLM-in-the-
# loop answers in seconds; the night-shift agent may take minutes, so the
# CLI loop passes its own poller instead of wall-clock waits (no wall
# clocks enter the sim kernel -- this is the OUTER loop only).
MANUAL_TIMEOUT_S = 120.0

# ---------------- the API backend (N25, TZ-AI-API) ----------------
# One request budget: a free-tier chat completion answers well inside this;
# a timeout is an honest ApiBackendError, never a hang of the worker thread.
API_TIMEOUT_S = 60.0
# Registry defaults (docs/LLM-PROVIDERS-2026-12.md §2): z.ai GLM-4.7-Flash,
# permanently free, 200K context, OpenAI-compatible endpoint.
DEFAULT_BASE_URL = "https://api.z.ai/api/paas/v4/"
DEFAULT_MODEL = "glm-4.7-flash"


class ApiBackendError(RuntimeError):
    """A SAFE transport failure: the message carries the HTTP status, the
    timeout class or the provider's error excerpt -- NEVER the key value or
    the Authorization header (I-9). The gateway logs the message verbatim
    into the probe's chat; a raised error is the honest "no action" path."""


def http_transport(key_entry: dict[str, str], payload: dict) -> str:
    """The default wire: one SYNCHRONOUS OpenAI-compatible chat completion.

    Module-level (not a method) so tests replace the whole wire with a fake
    transport and the real network never touches CI. Runs inside the
    gateway's worker thread (asyncio.to_thread) -- the tick loop never
    blocks on the network.
    """
    import httpx

    base_url = str(key_entry.get("base_url") or DEFAULT_BASE_URL).rstrip("/")
    try:
        resp = httpx.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {key_entry.get('key', '')}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=API_TIMEOUT_S,
        )
    except httpx.TimeoutException as exc:
        raise ApiBackendError(
            f"таймаут запроса ({API_TIMEOUT_S:.0f} с; {type(exc).__name__})"
        ) from exc
    except httpx.HTTPError as exc:
        raise ApiBackendError(f"ошибка транспорта: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        # The provider's own error body is safe to quote (it has never seen
        # the key); keep it short so one bad gateway cannot flood the chat.
        raise ApiBackendError(
            f"HTTP {resp.status_code}: {resp.text[:160]!r}"
        )
    try:
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ApiBackendError(
            "ответ без choices[0].message.content (не OpenAI-совместимый?)"
        ) from exc
    if not isinstance(content, str) or not content.strip():
        raise ApiBackendError("пустой ответ модели")
    return content


class PolicyBackend:
    """One method contract: observation -> a validated §58.3.2 envelope."""

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class RuleBackend(PolicyBackend):
    """The deterministic fleet pilot (my_bot / demo_bot) + thought templates.

    The pilot's action is returned UNCHANGED: the fleet path stays
    byte-identical. The thoughts are generated AFTER the fact from the same
    observation -- they explain the decision, they do not make it.
    """

    def __init__(self, bot: Any) -> None:
        self.bot = bot

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        action = self.bot.decide(observation)
        thoughts, rationale = rule_thoughts(observation, action)
        envelope = {
            "protocol": VON_AI_PROTOCOL,
            "ship_id": observation["ship"]["id"],
            "thoughts": thoughts,
            "action": action or {"type": "idle"},
            "rationale": rationale,
        }
        if action is None:
            # "no decision this cycle" is legal in the Bot contract; the
            # envelope carries the explicit no-op marker for the runtime.
            envelope["action"] = None
        return envelope


def rule_thoughts(
    obs: dict[str, Any], action: dict[str, Any] | None
) -> tuple[list[dict[str, str]], str]:
    """Russian thought templates from the observation + the chosen action.

    The numbers are the OBSERVED ones (the pilot's own inputs) -- the panel
    shows why the deterministic policy did what it did.
    """
    ship = obs["ship"]
    fuel = float(ship.get("fuel_kg", 0.0)) / 1000.0
    hold = float(ship.get("hold_kg", 0.0)) / 1000.0
    depot = float(ship.get("depot_kg", 0.0)) / 1000.0
    state = ship.get("state", "")
    atype = (action or {}).get("type")
    text = {
        "deploy": (
            f"Сажусь на {ship.get('planet_id', '?')}: топливо {fuel:.0f} т "
            f"покрывает посадочный билет ({ship.get('landing_fuel_kg') or 0:.0f} т)."
        ),
        "recall": (
            f"Склад планеты полон ({depot:.0f} т): всплываю, руда и топливо — на борт."
        ),
        "travel_to_planet": (
            f"Курс на {(action or {}).get('planet_id', '?')}: в баке {fuel:.0f} т — "
            f"билет туда и посадка вмещается."
        ),
        "build": (
            f"Печатаю потомка: трюм {hold:.0f} т покрывает цену проекта."
        ),
        "refine": f"Плавлю руду в топливо (p-smelter): трюм {hold:.0f} т.",
        "refine_propellant": "Бортовой p-smelter: руда → топливо по графику мощности.",
        "load_depot": (
            f"Загружаю со склада {(action or {}).get('kg', 0) / 1000.0:.0f} т руды."
        ),
        "jettison": "Сбрасываю груз: он мешает следующему манёвру (честный вывод массы).",
        "refit": "Модуль двигателя выработал ресурс: переборка из трюма, стенд примет.",
        "skim_belt": "Проход через пояс: захват массы за счёт собственного расхода.",
        "overhaul_plant": "Завод изношен: переборка перед следующей печатью (QC).",
        "refine_ore": "Обогащение: руда → концентрат (шлак за борт, износ завода растёт).",
        "smelt_materials": (
            f"Экстракция {(action or {}).get('material', '')}: "
            "хвосты возвращаются в концентрат."
        ),
        "fabricate_part": f"Печатаю запчасть {(action or {}).get('kind', '')} из материалов.",
        "repair_panels": "Меняю фотоферму: новая панель = здоровье массива 100%.",
        "reseal_tank": "Ставлю fabricated seal-kit: течь бака устранена.",
        "drone_send": "Отправляю ровер в самостоятельный рейс.",
    }.get(atype)
    if text is None and action is None:
        text = {
            "TRANSIT": f"Транзит: топливо {fuel:.0f} т, трюм {hold:.0f} т — решения не требуются.",
            "LANDED": (
                f"Работаю на поверхности: склад {depot:.0f} т, трюм {hold:.0f} т — "
                f"ровер продолжает добычу."
            ),
        }.get(state)
        if text is None and state == "ORBITING":
            # N33: честный тупик вместо «штатной работы». Живая проба
            # владельца: зонд с 2 т топлива висел на орбите годами с
            # текстом «решение не требуется», хотя не мог ни сесть, ни
            # уйти — меню и билеты говорят правду, панель обязана тоже.
            targets = obs.get("targets") or []
            if not targets and fuel <= 0.0:
                text = (
                    f"Бак пуст, трюм {hold:.0f} т: перелётов нет даже теоретически — "
                    f"жду внешнего события (склад/союзника/сальваж)."
                )
            else:
                text = (
                    f"Наблюдаю (ORBITING): топливо {fuel:.0f} т не покрывает ни один "
                    f"билет меню ({len(targets)} целей) — копить нечего, жду."
                )
    if text is None:
        text = f"Действие {atype}: по телеметрии трюма и бака."
    perceive = (
        f"{state}: топливо {fuel:.0f} т, трюм {hold:.0f} т, склад {depot:.0f} т"
        + (f", отказ прошлой команды: {obs.get('last_result')}" if obs.get("last_result") else "")
        + "."
    )
    thoughts = [
        {"kind": "perceive", "text": perceive},
        {"kind": "plan" if action else "reflect", "text": text},
    ]
    if atype:
        thoughts.append({"kind": "act", "text": atype})
    return thoughts, (text or "")


class ManualBackend(PolicyBackend):
    """The file-queue loop (§58.5): prompt.txt + observation.json out,
    decision.json / answer.txt in.

    The NIGHT-7 copy-paste workflow (owner directive): every cycle writes
    the PASTE-READY package (runs/ai/<ship_id>/prompt.txt = the §58.3.4
    prompt + the current observation) next to observation.json -- the
    owner copies that ONE file into a chat with an external LLM. The
    reply goes back as decision.json (exact JSON) OR answer.txt
    (the RAW chat text: markdown fences, prose, anything -- the envelope
    is extracted by ai.manual.extract_envelope). A timeout is an honest
    skip (a reflect thought: "решение не поступило").

    `poller` (optional) overrides the blocking wait for tests/CLIs: it gets
    the queue path and returns an envelope dict or None. The default
    implementation polls the decision files for MANUAL_TIMEOUT_S.
    """

    ANSWER_FILENAMES = ("decision.json", "answer.txt", "decision.txt")

    def __init__(
        self,
        queue_dir: str | Path,
        poller: Callable[[Path], dict | None] | None = None,
        prompt_path: str | Path | None = None,
        with_package: bool = True,
    ) -> None:
        self.queue_dir = Path(queue_dir)
        self.poller = poller
        self.prompt_path = prompt_path
        self.with_package = with_package

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        ship_id = observation["ship"]["id"]
        d = self.queue_dir / ship_id
        d.mkdir(parents=True, exist_ok=True)
        obs_path = d / "observation.json"
        obs_path.write_text(
            json.dumps(observation, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        if self.with_package:
            # The copy-paste bridge: ONE file the owner copies whole into
            # the external chat. A broken prompt file is an honest skip,
            # never a kernel crash (the AI layer is outside the firewall).
            from vnp_sim.ai.manual import build_prompt_package, load_system_prompt

            try:
                package = build_prompt_package(
                    load_system_prompt(self.prompt_path), observation
                )
                (d / "prompt.txt").write_text(package, encoding="utf-8")
            except ValueError:
                pass
        envelope = None
        if self.poller is not None:
            envelope = self.poller(d)
        else:
            deadline = time.monotonic() + MANUAL_TIMEOUT_S
            while time.monotonic() < deadline:
                envelope = self._read_decision(d)
                if envelope is not None:
                    break
                time.sleep(0.2)
        if envelope is None:
            # The honest skip: the loop reports it, the ship keeps its
            # previous course (the sim decides what "no action" means).
            return {
                "protocol": VON_AI_PROTOCOL,
                "ship_id": ship_id,
                "thoughts": [
                    {
                        "kind": "reflect",
                        "text": "Решение не поступило в окно такта: держу текущий курс.",
                    }
                ],
                "action": None,
                "rationale": "manual timeout",
            }
        # The decision files are consumed: the next cycle needs a fresh one.
        for name in self.ANSWER_FILENAMES:
            (d / name).unlink(missing_ok=True)
        parse_envelope(envelope, ship_id=ship_id)
        return envelope

    def _read_decision(self, d: Path) -> dict | None:
        """Poll the answer files: decision.json (exact JSON) first, then
        the RAW paste files (answer.txt / decision.txt) through
        extract_envelope. A malformed paste is NOT an error -- the window
        stays open for the owner to fix the file."""
        from vnp_sim.ai.manual import extract_envelope

        raw_json = d / "decision.json"
        if raw_json.exists():
            try:
                obj = json.loads(raw_json.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                pass
        for name in ("answer.txt", "decision.txt"):
            p = d / name
            if not p.exists():
                continue
            try:
                return extract_envelope(p.read_text(encoding="utf-8"))
            except ValueError:
                continue  # half-pasted file: keep the window open
        return None


class ChatBackend(PolicyBackend):
    """The §58.9 CHAT bridge backend: one pre-submitted raw reply.

    The Godot summary chat (owner directive 2026-12-11: no more answer
    FILES) submits the owner's pasted text BEFORE decide() runs; decide()
    extracts the envelope from it (the same forgiving parser as the file
    bridge) and hands it to ai.runtime.step -- validation, thoughts and
    counters happen on the ACCEPTED runtime path, the action leaves
    through sim.dispatch_bot_action (I-1, one public execution path).

    A reply with no JSON envelope is NOT an exception: decide() returns
    an honest reflect-only envelope (action=None) so the chat loop keeps
    running and the owner sees the diagnostic in the panel's thoughts.
    """

    def __init__(self) -> None:
        self._text: str | None = None

    def submit(self, text: str) -> None:
        """Store the raw owner paste (markdown fences/prose tolerated)."""
        self._text = text

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        ship_id = observation["ship"]["id"]
        text = self._text
        self._text = None
        if text is None or not str(text).strip():
            return {
                "protocol": VON_AI_PROTOCOL,
                "ship_id": ship_id,
                "thoughts": [
                    {
                        "kind": "reflect",
                        "text": "Ответ не поступил: держу текущий курс.",
                    }
                ],
                "action": None,
                "rationale": "chat empty",
            }
        from vnp_sim.ai.manual import extract_envelope

        try:
            return extract_envelope(str(text))
        except ValueError as exc:
            return {
                "protocol": VON_AI_PROTOCOL,
                "ship_id": ship_id,
                "thoughts": [
                    {
                        "kind": "reflect",
                        "text": f"Ответ не распознан ({exc}). Действие не исполнено.",
                    }
                ],
                "action": None,
                "rationale": "chat parse error",
            }


class ApiBackend(PolicyBackend):
    """The external LLM behind one NAMED key entry (gateway session memory).

    `key_entry` is the gateway's store record: {"key": str, "base_url": str,
    "model": str, "prompt_variant": "full"|"compact"}. The repo carries no
    keys by design (I-9); the owner pastes them into the Godot API-keys
    section and they live in SimSession memory until restart.

    decide() builds the OpenAI-compatible chat request (system = the §58.3.4
    prompt of the entry's variant, user = the observation block + the final
    ask, temperature 0) and hands it to the transport. The default transport
    (`http_transport`) does the sync httpx POST; tests inject a fake. The
    reply text goes through manual.extract_envelope (markdown fences and
    prose tolerated) -> the §58.3.2 envelope; the CALLER (the gateway's
    auto-pilot task) executes it through the accepted runtime path.
    """

    def __init__(
        self,
        key_entry: dict[str, str],
        transport: Callable[[dict[str, str], dict], str] | None = None,
    ) -> None:
        if not isinstance(key_entry, dict):
            raise ApiBackendError(
                "key entry must be a dict {key, base_url, model, prompt_variant}"
            )
        self.key_entry = dict(key_entry)
        self.transport = transport if transport is not None else http_transport

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        if not str(self.key_entry.get("key") or "").strip():
            # Loud local refusal beats a guaranteed 401 round trip; the
            # message names NO secret (I-9) -- there is none to name.
            raise ApiBackendError("ключ не задан (пустое значение)")
        from vnp_sim.ai.manual import (
            build_user_message,
            extract_envelope,
            load_system_prompt,
        )

        variant = str(self.key_entry.get("prompt_variant") or "full")
        system_prompt = load_system_prompt(variant=variant)
        payload = {
            "model": str(self.key_entry.get("model") or DEFAULT_MODEL),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": build_user_message(observation)},
            ],
            "temperature": 0.0,
        }
        content = self.transport(self.key_entry, payload)
        return extract_envelope(content)


__all__ = [
    "API_TIMEOUT_S",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "MANUAL_TIMEOUT_S",
    "ApiBackend",
    "ApiBackendError",
    "ChatBackend",
    "ManualBackend",
    "PolicyBackend",
    "RuleBackend",
    "http_transport",
    "rule_thoughts",
]
