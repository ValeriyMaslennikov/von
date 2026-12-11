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
- ApiBackend: the stub for an external LLM (§58.3.4 system prompt). The
  request shape is fixed; the transport raises until the owner supplies a
  real endpoint (no keys in this repo, ever).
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
        }.get(state, f"Наблюдаю ({state}): штатная работа, решение не требуется.")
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
    """The external-LLM stub (§58.3.4). No keys live in this repo.

    The request shape is fixed NOW so the transport can be swapped in
    without touching the protocol: POST {system_prompt, observation} ->
    {envelope}. Until the owner supplies an endpoint, every call fails
    loudly (the runtime converts it to a reflect thought).
    """

    def __init__(self, system_prompt: str, endpoint: str = "") -> None:
        self.system_prompt = system_prompt
        self.endpoint = endpoint

    def decide(self, observation: dict[str, Any]) -> dict[str, Any]:
        if not self.endpoint:
            raise RuntimeError(
                "ApiBackend: no endpoint configured (set VON_AI_API_ENDPOINT; "
                "the repo carries no keys by design)"
            )
        raise NotImplementedError(
            "ApiBackend transport lands when the owner supplies an LLM endpoint"
        )


__all__ = [
    "MANUAL_TIMEOUT_S",
    "ApiBackend",
    "ChatBackend",
    "ManualBackend",
    "PolicyBackend",
    "RuleBackend",
    "rule_thoughts",
]
