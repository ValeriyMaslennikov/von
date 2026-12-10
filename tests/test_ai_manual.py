"""Night-7 continuation: the MANUAL copy-paste bridge (owner directive).

The owner's workflow: copy runs/ai/<ship_id>/prompt.txt (the §58.3.4
prompt + the observation, ONE file) into a chat with an external LLM,
paste the reply back as answer.txt (raw chat text). These tests pin:

- load_system_prompt: the exportable text starts BELOW the marker (repo
  meta-commentary never reaches the external network);
- build_prompt_package: prompt + observation in one paste-ready block;
- extract_envelope: the forgiving reply parser (fences, prose, stray
  objects, braces inside thought strings);
- ManualBackend: prompt.txt written per cycle; decision.json AND
  answer.txt accepted; a malformed paste keeps the window open (honest
  skip only on a real timeout); consumed files are cleaned up.

The kernel stays untouched: everything here lives in the AI layer.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import vnp_sim.ai.backend as ai_backend
from vnp_sim.ai.manual import (
    DEFAULT_PROMPT_PATH,
    PROMPT_MARKER,
    build_prompt_package,
    extract_envelope,
    load_system_prompt,
)
from vnp_sim.universe import sim as sim_mod
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot


@pytest.fixture()
def ai_sim(monkeypatch):
    import vnp_sim.ai as ai_pkg

    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    return sim, ship


ENVELOPE = {
    "protocol": 1,
    "ship_id": "ai-1",
    "thoughts": [
        {"kind": "perceive", "text": "Орбита sol-p1: топливо 340 т, отказов нет."},
        {"kind": "plan", "text": "Сажусь: билет 6.6 т << 340 т, добываю руду."},
        {"kind": "act", "text": "deploy"},
    ],
    "action": {"type": "deploy"},
    "rationale": "Посадка окупается с запасом.",
}


# ---------------- system prompt file (§58.3.4, v2) ----------------


def test_load_system_prompt_returns_text_below_marker() -> None:
    text = load_system_prompt()
    assert text.startswith("# БОРТОВОЙ ИИ ЗОНДА ФОН НЕЙМАНА")
    # The repo meta-commentary above the marker must NOT leak to a chat
    # with an external network.
    assert "ЕДИНСТВЕННЫЙ источник текста" not in text
    assert "instructions.md" not in text
    assert PROMPT_MARKER not in text
    # The operational contract sections an external LLM needs.
    for anchor in (
        "Словарь действий",
        "Формат твоего ответа",
        "Чек-лист перед отправкой",
        "Полный пример",
        "Приоритеты выживания",
    ):
        assert anchor in text


def test_load_system_prompt_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="не найден"):
        load_system_prompt(tmp_path / "nope.md")


def test_load_system_prompt_missing_marker_raises(tmp_path: Path) -> None:
    p = tmp_path / "broken.md"
    p.write_text("текст без маркера", encoding="utf-8")
    with pytest.raises(ValueError, match="маркера"):
        load_system_prompt(p)


def test_build_prompt_package_is_self_contained(ai_sim) -> None:
    sim, ship = ai_sim
    from vnp_sim.ai.protocol import build_observation

    obs = build_observation(sim, ship)
    package = build_prompt_package(load_system_prompt(), obs)
    # One paste: prompt + observation + the response instruction.
    assert package.index("БОРТОВОЙ ИИ") < package.index("ТЕКУЩЕЕ НАБЛЮДЕНИЕ")
    assert ship.id in package
    assert '"ship"' in package
    assert "РОВНО ОДНИМ JSON-конвертом" in package
    # The observation JSON must be embedded verbatim (fenced).
    assert json.dumps(obs["ship"]["fuel_cap_kg"]) in package or "fuel_cap_kg" in package


def test_prompt_file_carries_the_marker_line() -> None:
    raw = DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
    assert PROMPT_MARKER in raw


# ---------------- extract_envelope (the reply parser) ----------------


def test_extract_plain_json() -> None:
    assert extract_envelope(json.dumps(ENVELOPE)) == ENVELOPE


def test_extract_from_fenced_reply_with_prose() -> None:
    raw = (
        "Вот моё решение, выполняю посадку:\n\n"
        "```json\n" + json.dumps(ENVELOPE, ensure_ascii=False, indent=1) + "\n```\n\n"
        "Если нужно что-то уточнить — напишите."
    )
    assert extract_envelope(raw)["action"] == {"type": "deploy"}


def test_extract_prefers_envelope_shaped_object() -> None:
    stray = '{"note": "пример формата из чата"}'
    raw = f"Сначала пояснение {{с фигурными скобками}}, потом конверт.\n{stray}\n" + json.dumps(
        ENVELOPE, ensure_ascii=False
    )
    got = extract_envelope(raw)
    assert got["ship_id"] == "ai-1"


def test_extract_survives_braces_inside_strings() -> None:
    env = dict(ENVELOPE)
    env["thoughts"] = [{"kind": "plan", "text": "формат {\"type\": ...} помню"}]
    raw = "```json\n" + json.dumps(env, ensure_ascii=False) + "\n```"
    assert extract_envelope(raw)["thoughts"][0]["text"].startswith("формат")


def test_extract_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="JSON"):
        extract_envelope("нейросеть ответила обычным текстом без JSON")
    with pytest.raises(ValueError, match="пуст"):
        extract_envelope("   ")


# ---------------- ManualBackend: the copy-paste queue ----------------


def _writable_env(ai_sim):
    sim, ship = ai_sim
    from vnp_sim.ai.protocol import build_observation

    return build_observation(sim, ship)


def test_manual_backend_writes_prompt_package(ai_sim, tmp_path: Path) -> None:
    obs = _writable_env(ai_sim)

    def poller(d):
        return None  # skip

    q = tmp_path / "queue"
    mb = ai_backend.ManualBackend(q, poller=poller)
    mb.decide(obs)
    d = q / "ai-1"
    assert (d / "observation.json").exists()
    package = (d / "prompt.txt").read_text(encoding="utf-8")
    assert "ТЕКУЩЕЕ НАБЛЮДЕНИЕ" in package
    assert "ai-1" in package
    # with_package=False keeps the old two-file behavior.
    q2 = tmp_path / "queue2"
    ai_backend.ManualBackend(q2, poller=poller, with_package=False).decide(obs)
    assert not (q2 / "ai-1" / "prompt.txt").exists()


def test_manual_backend_accepts_raw_answer_file(ai_sim, tmp_path: Path) -> None:
    obs = _writable_env(ai_sim)
    q = tmp_path / "queue"
    d = q / "ai-1"
    d.mkdir(parents=True)
    raw = (
        "Конечно, выполняю посадку.\n\n```json\n"
        + json.dumps(ENVELOPE, ensure_ascii=False)
        + "\n```"
    )
    (d / "answer.txt").write_text(raw, encoding="utf-8")
    mb = ai_backend.ManualBackend(q, poller=lambda _d: mb._read_decision(_d))
    env = mb.decide(obs)
    assert env["action"] == {"type": "deploy"}
    # The consumed files are cleaned: one decision per paste.
    assert not (d / "answer.txt").exists()
    assert not (d / "decision.json").exists()


def test_manual_backend_decision_json_still_works(ai_sim, tmp_path: Path) -> None:
    obs = _writable_env(ai_sim)
    q = tmp_path / "queue"
    d = q / "ai-1"
    d.mkdir(parents=True)
    (d / "decision.json").write_text(json.dumps(ENVELOPE), encoding="utf-8")
    mb = ai_backend.ManualBackend(q, poller=lambda _d: mb._read_decision(_d))
    assert mb.decide(obs)["action"] == {"type": "deploy"}


def test_manual_backend_broken_paste_keeps_window_open(ai_sim, tmp_path: Path, monkeypatch) -> None:
    obs = _writable_env(ai_sim)
    q = tmp_path / "queue"
    d = q / "ai-1"
    d.mkdir(parents=True)
    (d / "answer.txt").write_text("полускоpированный текст без JSON", encoding="utf-8")
    monkeypatch.setattr(ai_backend, "MANUAL_TIMEOUT_S", 0.2)
    mb = ai_backend.ManualBackend(q)
    env = mb.decide(obs)  # no poller: the REAL poll loop runs
    assert env["action"] is None
    assert env["rationale"] == "manual timeout"


def test_manual_backend_timeout_is_honest_skip(ai_sim, tmp_path: Path, monkeypatch) -> None:
    obs = _writable_env(ai_sim)
    monkeypatch.setattr(ai_backend, "MANUAL_TIMEOUT_S", 0.1)
    mb = ai_backend.ManualBackend(tmp_path / "queue")
    env = mb.decide(obs)
    assert env["action"] is None
    assert env["thoughts"][0]["kind"] == "reflect"
