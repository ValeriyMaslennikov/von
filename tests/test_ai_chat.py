"""§58.9: the AI CHAT bridge -- the owner's chat with an external LLM
right in the Godot summary (no answer FILES).

Pinned here: the ChatBackend's forgiving extraction on the ACCEPTED
runtime path (ai.runtime.step -> dispatch_bot_action, I-1), the gateway
session's chat state machine (ai_mode / ai_prompt / ai_chat), the gate
discipline (closed gate = honest system lines, empty snapshot block),
the Command schema extension, and the N25-C full-response pins (owner
directive 2026-12-18): after an EXECUTED action the sim entry carries the
WHOLE protocol response in `full` (verdict header + the fresh observation
JSON + the copy hint), the snapshot trims `full` to the LAST full-carrying
entry per agent, and the owner's pasted reply keeps its full text.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

import vnp_sim.ai as ai_pkg
from vnp_sim.ai.backend import ChatBackend
from vnp_sim.gateway.server import SimSession
from vnp_sim.protocol.models import Command


def _session() -> SimSession:
    return SimSession(
        seed=20261211, tps=60.0, bots=1, bot_module="vnp_sim.units.my_bot",
        runs_root="/tmp/ai_chat_test",
    )


def _fenced_envelope(ship_id: str, action: dict | None = None) -> str:
    envelope = {
        "protocol": 1,
        "ship_id": ship_id,
        "thoughts": [{"kind": "plan", "text": "Решение из чата"}],
        "action": action if action is not None else {"type": "deploy"},
    }
    return (
        "Вот мой ответ:\n\n```json\n"
        + json.dumps(envelope, ensure_ascii=False)
        + "\n```\n\nПояснение вне JSON."
    )


def _padded_envelope(ship_id: str, action: dict | None = None) -> str:
    """A paste LONGER than CHAT_TEXT_MAX -- the N25-C owner entry must keep
    its full text while the short `text` carries the 500-char head."""
    return (
        _fenced_envelope(ship_id, action)
        + "\n\n"
        + (
            "Я тщательно взвесил телеметрию, остатки топлива и расписание "
            "следующего окна запуска; разбор проведён по всем пунктам "
            "оперативного контракта. "
        )
        * 8
    )


def _full_observation(full_text: str) -> dict:
    """The observation JSON embedded in a full-response text (N25-C)."""
    import re

    m = re.search(r"```json\n(.*?)\n```", full_text, re.S)
    assert m, "the full response carries no fenced observation"
    return json.loads(m.group(1))


# ---------------- ChatBackend ----------------


def test_chat_backend_extracts_fenced_envelope() -> None:
    b = ChatBackend()
    b.submit(_fenced_envelope("probe-01"))
    obs = {"ship": {"id": "probe-01"}}
    envelope = b.decide(obs)
    assert envelope["action"] == {"type": "deploy"}
    assert envelope["ship_id"] == "probe-01"


def test_chat_backend_garbage_is_reflect_not_error() -> None:
    b = ChatBackend()
    b.submit("Нейросеть ответила прозой без единого JSON-объекта")
    envelope = b.decide({"ship": {"id": "probe-01"}})
    assert envelope["action"] is None
    assert any("не распознан" in t["text"] for t in envelope["thoughts"])


def test_chat_backend_empty_submit_holds_course() -> None:
    b = ChatBackend()
    b.submit("   ")
    envelope = b.decide({"ship": {"id": "probe-01"}})
    assert envelope["action"] is None
    assert "не поступил" in envelope["thoughts"][0]["text"]


# ---------------- gateway session: the chat cycle ----------------


def test_ai_prompt_builds_package_with_observation(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    msg = json.loads(s.ai_prompt_cmd(ship_id))
    assert msg["type"] == "ai_prompt"
    # The package carries the §58.3.4 prompt AND the current observation.
    assert len(msg["package"]) > 1000
    assert ship_id in msg["package"]
    assert "ТЕКУЩЕЕ НАБЛЮДЕНИЕ" in msg["package"]


def test_ai_chat_executes_action_through_public_path(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    ship = s.sim.ships[ship_id]
    counters_before = int((ship.ai_counters or {}).get("total", 0))
    s.ai_chat_cmd(ship_id, _fenced_envelope(ship_id))
    st = s.ai_chats[ship_id]
    # The chat mode flipped on implicitly and the log tells the story.
    assert st["mode"] is True
    dirs = [e["dir"] for e in st["log"]]
    assert "owner" in dirs and "sim" in dirs
    assert any("действие: deploy" in e["text"] for e in st["log"])
    # The ACCEPTED runtime path: thoughts + counters, ONE execution path.
    assert ship.thoughts and any("Решение из чата" in t["text"] for t in ship.thoughts)
    assert int((ship.ai_counters or {}).get("total", 0)) == counters_before + 1
    # The snapshot block carries the chat for the client (view-only).
    blocks = {b["ship_id"]: b for b in s.ai_chat_block()}
    assert blocks[ship_id]["mode"] is True and blocks[ship_id]["log"]


def test_ai_chat_garbage_reply_is_honest_no_crash(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    s.ai_chat_cmd(ship_id, "Свободный текст нейросети без JSON")
    st = s.ai_chats[ship_id]
    assert any("не исполнено" in e["text"] for e in st["log"])
    assert any("не распознан" in e["text"] for e in st["log"])
    # The fleet is untouched: no action executed for the garbage reply.
    assert s.sim.ships[ship_id].last_result is None


def test_ai_mode_toggle_and_unknown_ship(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    s.ai_mode_cmd(ship_id, True)
    assert s.ai_chats[ship_id]["mode"] is True
    s.ai_mode_cmd(ship_id, False)
    assert s.ai_chats[ship_id]["mode"] is False
    s.ai_mode_cmd("ghost-9", True)
    assert any("не найден" in e["text"] for e in s.ai_chats["ghost-9"]["log"])
    # The unknown ship still shows its honest error trail (alive=False),
    # never a live-looking agent.
    ghost = [b for b in s.ai_chat_block() if b["ship_id"] == "ghost-9"]
    assert ghost and ghost[0]["alive"] is False


def test_closed_gate_is_honest_and_block_speaks(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    s.ai_mode_cmd(ship_id, True)
    assert any("выключен" in e["text"] for e in s.ai_chats[ship_id]["log"])
    s.ai_chat_cmd(ship_id, _fenced_envelope(ship_id))
    assert any("не исполнен" in e["text"] for e in s.ai_chats[ship_id]["log"])
    msg = json.loads(s.ai_prompt_cmd(ship_id))
    assert msg["package"] == ""
    # Owner 2026-12-11: an empty package MUST explain itself — the client
    # renders the reason; a silent reply reads as a dead button.
    assert "runtime ИИ выключен" in msg["reason"]
    # Owner 2026-12-12 (bug: «Ждём первый ответ шлюза…» forever): the closed
    # gate used to answer ai_mode with an EMPTY block -- the honest refusal
    # lines never left the server and the client could not tell WHY. A
    # closed gate must SPEAK: the refusal rides the snapshot block.
    blocks = {b["ship_id"]: b for b in s.ai_chat_block()}
    blk = blocks[ship_id]
    assert blk["mode"] is False          # the gate refused: mode stays OFF
    assert blk["alive"] is True
    assert any("выключен" in e["text"] for e in blk["log"])


# ---------------- N25-C: the FULL protocol response in the chat --------


def test_full_response_entry_after_executed_action(monkeypatch) -> None:
    """Owner 2026-12-18: the chat must answer with the FULL protocol
    response, not one short line. After an EXECUTED action the sim entry
    keeps its short summary text AND carries `full`: the verdict header,
    the fresh §58.3.1 observation (the exact view the next cycle would
    send, built AFTER the action) and the copy instruction."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    ship = s.sim.ships[ship_id]
    s.ai_chat_cmd(ship_id, _fenced_envelope(ship_id))
    sim_entries = [e for e in s.ai_chats[ship_id]["log"] if e["dir"] == "sim"]
    full_entries = [e for e in sim_entries if "full" in e]
    # exactly ONE full-carrying response entry, and the short text stays
    # the old one-line summary (unchanged old behavior, test d of N25-C)
    assert len(full_entries) == 1
    resp = full_entries[0]
    assert resp["text"] == (
        f"действие: deploy; вердикт мира: {ship.last_result or 'принят (отказов нет)'}"
    )
    assert len(resp["text"]) <= 500
    full = resp["full"]
    assert "ПОЛНЫЙ ОТВЕТ СИМУЛЯЦИИ" in full
    assert "действие: deploy" in full and "вердикт мира:" in full
    assert "НАБЛЮДЕНИЕ СЛЕДУЮЩЕГО ЦИКЛА" in full
    assert "вставьте во внешнюю нейросеть" in full
    # the embedded JSON is the fresh post-action protocol view: whole and
    # parseable, the same ship the owner is chatting with
    obs = _full_observation(full)
    assert obs["protocol"] == 1
    assert obs["ship"]["id"] == ship_id
    assert obs["tick"] == int(s.sim.tick)
    assert obs["design_guide"]["can_build"] == (ship.state == "ORBITING")


def test_full_response_after_refused_action(monkeypatch) -> None:
    """A REFUSED executed action answers with the full response too: the
    header names the world's verdict and the observation carries it in
    obs["last_result"] -- the owner pastes the refusal onward instead of
    learning about it from a 40-char line."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    before = s.sim.ships[ship_id].rover_planet_id
    # deploy while the craft is not in orbit: the world refuses honestly
    s.ai_chat_cmd(
        ship_id,
        _fenced_envelope(
            ship_id, {"type": "build", "design": {"engine": "no-such", "stages": 9}}
        ),
    )
    ship = s.sim.ships[ship_id]
    verdict = ship.last_result
    assert verdict is not None, "the session must produce a real refusal"
    assert before == ship.rover_planet_id  # nothing actually executed
    resp = next(e for e in reversed(s.ai_chats[ship_id]["log"]) if "full" in e)
    assert f"действие: build; вердикт мира: {verdict}" in resp["full"]
    obs = _full_observation(resp["full"])
    assert obs["last_result"] == verdict


def test_snapshot_rides_full_only_for_last_entry(monkeypatch) -> None:
    """N25-C snapshot size discipline: the `full` text is ephemeral -- the
    block serializes it ONLY for the LAST full-carrying entry per agent;
    older entries keep their short text (one manual session must not pin
    ~20 KB per executed cycle into every snapshot)."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    for _ in range(2):
        s.ai_chat_cmd(ship_id, _fenced_envelope(ship_id))
        s.sim.step()
    log = s.ai_chats[ship_id]["log"]
    session_fulls = [e for e in log if "full" in e]
    assert len(session_fulls) == 2  # the session memory keeps BOTH whole
    blk = next(b for b in s.ai_chat_block() if b["ship_id"] == ship_id)
    riding = [e for e in blk["log"] if "full" in e]
    assert len(riding) == 1  # only the newest one rides
    assert riding[0]["full"] == session_fulls[-1]["full"]
    # nothing AFTER the riding entry may carry a full (it is the LAST
    # full-carrying one, whatever short lines follow it)
    ride_idx = blk["log"].index(riding[0])
    assert not any("full" in e for e in blk["log"][ride_idx + 1 :])
    # the older response keeps its short summary, its full stripped
    older = [e for e in blk["log"] if e["text"].startswith("действие:")]
    assert len(older) == 2
    assert "full" not in older[0] and "full" in older[1]


def test_owner_entry_keeps_full_pasted_text(monkeypatch) -> None:
    """N25-C: the owner's pasted LLM reply used to be truncated to 500
    chars forever. The session log keeps the WHOLE paste in `full` (the
    owner may want to copy it back); the short `text` stays the head."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    paste = _padded_envelope(ship_id)
    assert len(paste) > 500
    s.ai_chat_cmd(ship_id, paste)
    owner = next(
        e for e in reversed(s.ai_chats[ship_id]["log"]) if e["dir"] == "owner"
    )
    assert owner["text"] == paste[: s.CHAT_TEXT_MAX]
    assert owner["full"] == paste
    # that paste EXECUTED, so the sim's full response follows it in the log
    # and the owner full stays server-side (the snapshot rides the newest).
    # A LONG GARBAGE paste executes nothing -> the owner entry IS the last
    # full-carrying one, so its full text rides the snapshot block and the
    # owner can copy his own paste back from the chat.
    garbage = (
        "Нейросеть передумала и ответила длинной прозой без единого "
        "JSON-объекта: " * 12
    )
    assert len(garbage) > 500
    s.ai_chat_cmd(ship_id, garbage)
    blk = next(b for b in s.ai_chat_block() if b["ship_id"] == ship_id)
    riding = [e for e in blk["log"] if "full" in e]
    assert len(riding) == 1
    assert riding[0]["dir"] == "owner"
    assert riding[0]["full"] == garbage


def test_short_summary_unchanged_for_old_behavior(monkeypatch) -> None:
    """The N25-C changes must not alter the old log contract: short texts
    stay 1-2 line summaries capped at CHAT_TEXT_MAX, the old verdict line
    and the honest 'не исполнено' hold line keep their exact wording."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    s.ai_chat_cmd(ship_id, _fenced_envelope(ship_id))
    s.ai_chat_cmd(ship_id, "проза без конверта")
    texts = [e["text"] for e in s.ai_chats[ship_id]["log"]]
    assert any(
        t == "действие: deploy; вердикт мира: принят (отказов нет)" for t in texts
    )
    assert "действие не исполнено: держим текущий курс" in texts
    assert all(len(t) <= s.CHAT_TEXT_MAX for t in texts)
    # the hold line (no action executed) carries no full text: the sim's
    # answer there is the refusal itself, not a fresh observation
    hold = next(
        e for e in s.ai_chats[ship_id]["log"]
        if e["text"].startswith("действие не исполнено")
    )
    assert "full" not in hold


def test_command_schema_accepts_ai_chat_types() -> None:
    for cmd in (
        {"type": "ai_mode", "ship_id": "probe-01", "on": True},
        {"type": "ai_prompt", "ship_id": "probe-01"},
        {"type": "ai_chat", "ship_id": "probe-01", "text": "```json\n{}"},
        {"type": "ai_chat"},  # text is optional (the gateway guards it)
    ):
        assert Command.model_validate(cmd).type == cmd["type"]
    # An UNKNOWN type must fail the schema (the client cannot invent verbs).
    with pytest.raises(ValidationError):
        Command.model_validate({"type": "ai_hack", "ship_id": "x", "text": "y"})


def test_snapshot_msg_carries_ai_chat_block(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    s.ai_chat_cmd(ship_id, _fenced_envelope(ship_id))
    snap = json.loads(s.snapshot_msg())
    assert "ai_chat" in snap
    blocks = {b["ship_id"]: b for b in snap["ai_chat"]}
    assert ship_id in blocks and blocks[ship_id]["mode"] is True
    # Owner 2026-12-12: with the gate OFF the agents/thoughts stay hidden,
    # but existing chat history keeps flowing (a closed gate must SPEAK --
    # the refusal lines and the log trail are how the owner learns WHY).
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)
    snap2 = json.loads(s.snapshot_msg())
    assert snap2.get("agents", []) == []
    # Night 25 (slice A) ride policy: UNCHANGED ai_chat content is OMITTED
    # from the next snapshot -- the Godot client keeps the previous block
    # on a missing key (only an explicit empty Array clears the feed).
    assert "ai_chat" not in snap2
    # The first snapshot of a JOINING viewer always carries the block.
    snap3 = json.loads(s.snapshot_msg(force_ai_chat=True))
    blocks3 = {b["ship_id"]: b for b in snap3["ai_chat"]}
    assert ship_id in blocks3 and blocks3[ship_id]["mode"] is True


def test_ai_chat_block_rides_only_on_change_or_heartbeat() -> None:
    """Night 25 (slice A): the `ai_chat` snapshot-bloat fix.

    Up to 30 entries x 500 chars PER chatting agent used to ride EVERY
    snapshot at 10-20 Hz, forever. Now the block rides ONLY when its
    serialized content changed since the last ride, or on the ~1 Hz
    heartbeat (CHAT_HEARTBEAT_BEATS broadcasts); when skipped the key is
    OMITTED (the client keeps the previous block -- main.gd null-guard).
    """
    s = _session()
    # The first ride happens (content changed from "never sent") ...
    assert s.ai_chat_payload() == []
    # ... then unchanged content is omitted beat after beat:
    assert s.ai_chat_payload() is None
    assert s.ai_chat_payload() is None
    # A content change (any chat line, here the closed gate's honest
    # refusal) rides IMMEDIATELY:
    s.ai_mode_cmd("ghost-9", True)
    payload = s.ai_chat_payload()
    assert payload and payload[0]["ship_id"] == "ghost-9"
    assert s.ai_chat_payload() is None
    # Heartbeat: after CHAT_HEARTBEAT_BEATS - 1 omitted broadcasts the
    # block re-rides even without a change (a viewer never waits long).
    for _ in range(s.CHAT_HEARTBEAT_BEATS - 1):
        assert s.ai_chat_payload() is None
    assert s.ai_chat_payload() == payload
    # Force: the joining viewer's first snapshot always carries the block.
    assert s.ai_chat_payload(force=True) == payload
