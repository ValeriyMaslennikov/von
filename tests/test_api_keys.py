"""N25 (TZ-AI-API): named API keys + per-probe bindings + the auto-pilot loop.

The owner's directive (night 25): paste the key right in the Godot menu,
NAME the keys, BIND a key to a specific probe, and the gateway itself calls
the bound provider so multi-probe scenarios run hands-free. Pinned here:

- the api_key_* command round-trip on the session (honest refusals, the
  duplicate-name overwrite, remove-unbinds-its-ships, the gate discipline);
- the NAMES-ONLY security invariant (I-9): a sentinel key value reaches
  the WIRE (positive control) and NOTHING else -- no snapshot byte, no
  chat log line, no event, no corpus write;
- the ApiBackend wire (the injectable transport): a fenced reply -> the
  valid envelope, a malformed reply -> the honest ValueError, a timeout ->
  a SAFE typed error (no key material in the message);
- the sim-time scheduler: the stride cadence, the worker-thread call, the
  accepted execution path (runtime.step -> dispatch_bot_action), the
  per-ship in-flight guard, the honest failure line + reschedule.
"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest

import vnp_sim.ai as ai_pkg
import vnp_sim.ai.backend as ai_backend
import vnp_sim.gateway.server as gw
from vnp_sim.gateway.server import SimSession
from vnp_sim.protocol.models import Command


def _session(runs_root: Path, bots: int = 1) -> SimSession:
    return SimSession(
        seed=20261218, tps=60.0, bots=bots, bot_module="vnp_sim.units.my_bot",
        runs_root=runs_root,
    )


def _fenced(ship_id: str, action: dict | None = None) -> str:
    envelope = {
        "protocol": 1,
        "ship_id": ship_id,
        "thoughts": [{"kind": "plan", "text": "Решение автопилота"}],
        "action": action if action is not None else {"type": "deploy"},
    }
    return (
        "Ответ модели:\n\n```json\n"
        + json.dumps(envelope, ensure_ascii=False)
        + "\n```\n\nПояснение вне JSON."
    )


def _drive(session: SimSession, ticks: int) -> None:
    """One gateway beat, headless: sim time advances, the pump schedules,
    every in-flight decision is awaited to completion (deterministic)."""

    async def _run() -> None:
        session.sim.step(ticks)
        session.api_pilot_pump()
        pending = list(session._api_tasks)
        if pending:
            await asyncio.gather(*pending)

    asyncio.run(_run())


# ---------------- the Command schema ----------------


def test_command_schema_accepts_api_key_types() -> None:
    for cmd in (
        {"type": "api_key_set", "name": "zai-main", "key": "K"},
        {
            "type": "api_key_set", "name": "x", "key": "K",
            "base_url": "https://api.z.ai/api/paas/v4/",
            "model": "glm-4.7-flash", "prompt_variant": "compact",
        },
        {"type": "api_key_remove", "name": "x"},
        {"type": "api_key_bind", "ship_id": "probe-01", "name": "x"},
        {"type": "api_key_unbind", "ship_id": "probe-01"},
    ):
        assert Command.model_validate(cmd).type == cmd["type"]
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Command.model_validate({"type": "api_key_grab", "name": "x"})


# ---------------- the key store round-trip ----------------


def test_key_set_overwrite_remove_roundtrip(tmp_path) -> None:
    s = _session(tmp_path)
    s.api_key_set_cmd("zai-main", "K1")
    assert s.api_keys_block()["keys"] == ["zai-main"]
    # A duplicate name is an UPDATE (the registry default model is applied).
    s.api_key_set_cmd("zai-main", "K2", model="glm-5.3-flash")
    assert s.api_keys["zai-main"]["key"] == "K2"
    assert s.api_keys["zai-main"]["model"] == "glm-5.3-flash"
    assert "обновлён" in s.api_notice
    # Honest refusals: empty name / empty value / bad prompt variant.
    s.api_key_set_cmd("", "K")
    assert "пустое имя" in s.api_notice and len(s.api_keys) == 1
    s.api_key_set_cmd("empty", "  ")
    assert "пуст" in s.api_notice and "empty" not in s.api_keys
    s.api_key_set_cmd("bad", "K", prompt_variant="tiny")
    assert "full или compact" in s.api_notice and "bad" not in s.api_keys
    # Remove: unknown -> honest notice; known -> gone.
    s.api_key_remove_cmd("ghost")
    assert "не найден" in s.api_notice
    s.api_key_remove_cmd("zai-main")
    assert s.api_keys == {} and s.api_keys_block()["keys"] == []
    # The prompt variant defaults to full; the entry carries it.
    s.api_key_set_cmd("k", "K")
    assert s.api_keys["k"]["prompt_variant"] == "full"


def test_bind_unbind_roundtrip_and_honest_refusals(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    ghost = "ghost-9"
    # Unknown ship: the honest chat line, nothing bound.
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ghost, "zai-main")
    assert ghost not in s.api_bindings
    assert any("не найден" in e["text"] for e in s.ai_chats[ghost]["log"])
    # Unknown key name: honest line naming the key it did not find.
    s.api_key_bind_cmd(ship_id, "no-such-key")
    assert ship_id not in s.api_bindings
    assert any("не найден" in e["text"] for e in s.ai_chats[ship_id]["log"])
    # A real bind parks the rule pilot: the LLM owns the helm.
    bot_pilot = s.sim.ships[ship_id].bot
    assert bot_pilot is not None
    s.api_key_bind_cmd(ship_id, "zai-main")
    assert s.api_bindings[ship_id] == "zai-main"
    assert s.sim.ships[ship_id].bot is None
    assert any("rule-пилот снят" in e["text"] for e in s.ai_chats[ship_id]["log"])
    # Unbind restores the deterministic pilot exactly as it was.
    s.api_key_unbind_cmd(ship_id)
    assert ship_id not in s.api_bindings
    assert s.sim.ships[ship_id].bot is bot_pilot
    assert any("отвязан" in e["text"] for e in s.ai_chats[ship_id]["log"])
    # Unbinding a free probe is honest, not an error.
    s.api_key_unbind_cmd(ship_id)
    assert any("не привязан" in e["text"] for e in s.ai_chats[ship_id]["log"])


def test_remove_bound_key_unbinds_its_ships(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session(tmp_path, bots=2)
    ids = sorted(s.sim.ships)
    s.api_key_set_cmd("zai-main", "K")
    for sid in ids:
        s.api_key_bind_cmd(sid, "zai-main")
    assert len(s.api_bindings) == 2
    s.api_key_remove_cmd("zai-main")
    # A removed key cannot authorize anything: every binding drops, every
    # probe gets ONE honest line, the parked pilots return.
    assert s.api_bindings == {} and s.api_keys == {}
    for sid in ids:
        st = s.ai_chats[sid]
        assert any("удалён — автопилот отключён" in e["text"] for e in st["log"])
        assert s.sim.ships[sid].bot is not None


def test_closed_gate_refuses_bind_but_keeps_the_store(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    # Storing a key is an inert session-data op: allowed, visible, honest.
    s.api_key_set_cmd("zai-main", "K")
    assert s.api_keys_block()["keys"] == ["zai-main"]
    # Binding DRIVES a probe: the closed gate refuses, chat says WHY.
    s.api_key_bind_cmd(ship_id, "zai-main")
    assert s.api_bindings == {}
    assert any("runtime ИИ выключен" in e["text"] for e in s.ai_chats[ship_id]["log"])
    assert "runtime ИИ выключен" in s.api_notice


# ---------------- the blocks: names only (I-9) ----------------


def test_blocks_publish_names_only(tmp_path) -> None:
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    try:
        s = _session(tmp_path)
        ship_id = next(iter(s.sim.ships))
        s.api_key_set_cmd("zai-main", "SENTINEL-SECRET-123")
        s.api_key_bind_cmd(ship_id, "zai-main")
        snap = json.loads(s.snapshot_msg())
        # The agents block: the binding NAME rides per agent.
        entry = next(a for a in snap["agents"] if a["ship_id"] == ship_id)
        assert entry["api_key"] == "zai-main"
        # The api_keys block: names only.
        assert snap["api_keys"]["keys"] == ["zai-main"]
        assert "SENTINEL" not in json.dumps(snap, ensure_ascii=False)
    finally:
        monkeypatch.undo()


def test_sentinel_key_value_never_leaks_the_gateway(tmp_path, monkeypatch) -> None:
    """I-9, the full-flow proof: the sentinel value reaches the WIRE (the
    positive control -- the provider MUST get the real key) and appears in
    NO snapshot byte, NO chat log line, NO event packet, NO corpus file."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    SENTINEL = "SENTINEL-SECRET-123"
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    s.api_key_set_cmd("zai-main", SENTINEL)
    s.api_key_bind_cmd(ship_id, "zai-main")

    seen_entries: list[dict] = []

    def transport(entry: dict, payload: dict) -> str:
        seen_entries.append(dict(entry))
        return _fenced(str(payload_user_ship(payload)))

    def payload_user_ship(payload: dict) -> str:
        # The observation JSON rides the user message; the ship id is in it.
        return ship_id

    monkeypatch.setattr(ai_backend, "http_transport", transport)

    snapshots: list[str] = []
    for _ in range(2):
        _drive(s, 600)
        gw._publish_events(s)
        snapshots.append(s.snapshot_msg())

    # The wire GOT the real key (positive control: the test is not vacuous)
    # -- and only the wire: nowhere else below.
    assert seen_entries and all(e["key"] == SENTINEL for e in seen_entries)
    assert len(seen_entries) == 2  # the stride cadence fired each cycle

    # 1) no snapshot byte carries the sentinel (agents + api_keys + chat).
    for snap_str in snapshots:
        assert SENTINEL not in snap_str
    snap = json.loads(snapshots[-1])
    entry = next(a for a in snap["agents"] if a["ship_id"] == ship_id)
    assert entry["api_key"] == "zai-main"  # the NAME, never the value
    assert snap["api_keys"]["keys"] == ["zai-main"]
    # 2) no chat log line anywhere in the session.
    for st in s.ai_chats.values():
        for e in st["log"]:
            assert SENTINEL not in e["text"]
    assert SENTINEL not in s.api_notice
    # 3) no sim_event packet (the ring the gateway would broadcast).
    for pkt in s._event_out.drain():
        assert SENTINEL not in pkt
    # 4) no corpus write: events.jsonl + lineage.db, flushed and closed.
    s._close_corpus()
    run_dir = tmp_path / "realtime"
    corpus_files = list(run_dir.rglob("events.jsonl")) + list(run_dir.rglob("*.db"))
    assert corpus_files, "expected the realtime corpus to exist"
    for f in corpus_files:
        assert SENTINEL not in f.read_bytes().decode("utf-8", errors="ignore"), str(f)
    # The auto-pilot left its honest trace: action + verdict in the chat.
    log = s.ai_chats[ship_id]["log"]
    assert any("[авто zai-main] действие: deploy" in e["text"] for e in log)
    assert any("вердикт мира" in e["text"] for e in log)


# ---------------- the ApiBackend wire (injectable transport) ----------------


def _obs(ship_id: str) -> dict:
    return {"ship": {"id": ship_id}, "protocol": 1, "tick": 0}


def test_api_backend_fenced_reply_yields_envelope() -> None:
    seen: list[tuple[dict, dict]] = []

    def transport(entry: dict, payload: dict) -> str:
        seen.append((dict(entry), payload))
        return _fenced("probe-01")

    b = ai_backend.ApiBackend(
        {"key": "K", "base_url": "http://x/", "model": "glm-4.7-flash",
         "prompt_variant": "full"},
        transport=transport,
    )
    envelope = b.decide(_obs("probe-01"))
    assert envelope["ship_id"] == "probe-01"
    assert envelope["action"] == {"type": "deploy"}
    payload = seen[0][1]
    # The request shape: OpenAI-compatible, temperature pinned low.
    assert payload["model"] == "glm-4.7-flash"
    assert payload["temperature"] == 0.0
    roles = [m["role"] for m in payload["messages"]]
    assert roles == ["system", "user"]
    # system = the §58.3.4 prompt; user = the observation + the ask.
    assert "НЕЛЬЗЯ" in payload["messages"][0]["content"] or len(
        payload["messages"][0]["content"]) > 5000
    assert "probe-01" in payload["messages"][1]["content"]
    assert "ТЕКУЩЕЕ НАБЛЮДЕНИЕ" in payload["messages"][1]["content"]


def test_api_backend_compact_variant_is_a_key_entry_knob() -> None:
    variants: list[str] = []

    def transport(entry: dict, payload: dict) -> str:
        variants.append(entry["prompt_variant"])
        return _fenced("probe-01")

    for variant in ("full", "compact"):
        b = ai_backend.ApiBackend(
            {"key": "K", "prompt_variant": variant}, transport=transport
        )
        b.decide(_obs("probe-01"))
    assert variants == ["full", "compact"]


def test_api_backend_malformed_reply_is_the_honest_valueerror() -> None:
    def transport(entry: dict, payload: dict) -> str:
        return "Модель ответила прозой без единого JSON-объекта"

    b = ai_backend.ApiBackend({"key": "K"}, transport=transport)
    with pytest.raises(ValueError, match="не найден ни один корректный JSON"):
        b.decide(_obs("probe-01"))


def test_api_backend_wire_errors_are_safe_and_typed(monkeypatch) -> None:
    import httpx

    b = ai_backend.ApiBackend({"key": "SENTINEL-SECRET-123"})

    def _raise(exc: Exception) -> None:
        def fake_post(*args, **kwargs):
            raise exc

        monkeypatch.setattr(httpx, "post", fake_post)

    # Timeout -> one SAFE typed error (the message has no key material).
    _raise(httpx.ReadTimeout("timed out"))
    with pytest.raises(ai_backend.ApiBackendError, match="таймаут"):
        b.decide(_obs("probe-01"))
    # Transport failure -> same discipline.
    _raise(httpx.ConnectError("refused"))
    with pytest.raises(ai_backend.ApiBackendError, match="ошибка транспорта"):
        b.decide(_obs("probe-01"))
    # Non-200 -> the provider's status + a short body excerpt.
    class _Resp:
        status_code = 401
        text = '{"error": "invalid api key"}'
        def json(self):
            return {}

    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: _Resp(), raising=True)
    with pytest.raises(ai_backend.ApiBackendError, match="HTTP 401"):
        b.decide(_obs("probe-01"))
    # A 200 without choices[0].message.content is still an honest error.
    class _Empty:
        status_code = 200
        text = "{}"
        def json(self):
            return {"choices": []}

    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Empty())
    with pytest.raises(ai_backend.ApiBackendError, match="choices"):
        b.decide(_obs("probe-01"))
    # And a 200 whose content is empty.
    class _Blank:
        status_code = 200
        text = ""
        def json(self):
            return {"choices": [{"message": {"content": "  "}}]}

    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Blank())
    with pytest.raises(ai_backend.ApiBackendError, match="пустой ответ"):
        b.decide(_obs("probe-01"))


# ---------------- the scheduler (sim-time auto-pilot) ----------------


def test_scheduler_executes_through_the_accepted_path(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    ship = s.sim.ships[ship_id]
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ship_id, "zai-main")
    assert ship.bot is None  # the parked pilot must not fight the LLM

    payloads: list[dict] = []

    def transport(entry: dict, payload: dict) -> str:
        payloads.append(payload)
        return _fenced(ship_id)

    monkeypatch.setattr(ai_backend, "http_transport", transport)

    counters_before = int((ship.ai_counters or {}).get("total", 0))
    _drive(s, 600)  # one stride -> due -> the call -> the execution
    assert len(payloads) == 1
    # The user message carries the FRESH observation of THIS ship.
    assert ship_id in payloads[0]["messages"][1]["content"]
    # The accepted path: thoughts + counters + ONE dispatch (I-1).
    assert any("Решение автопилота" in t["text"] for t in ship.thoughts)
    assert int((ship.ai_counters or {}).get("total", 0)) == counters_before + 1
    # The chat tells the story the owner reads: the [авто] prefix, the
    # action, the world's verdict (accepted or refused -- the sim decides).
    log = s.ai_chats[ship_id]["log"]
    assert any("[авто zai-main] действие: deploy" in e["text"] for e in log)
    assert any("вердикт мира" in e["text"] for e in log)
    # The SECOND stride fires again (the cadence is the sim clock, I-5):
    # the probe is now LANDED, the repeated deploy gets the honest refusal.
    _drive(s, 600)
    assert len(payloads) == 2
    assert any(e["text"].startswith("[авто zai-main] действие: deploy; вердикт мира:")
               for e in log)


def test_scheduler_inflight_guard_no_double_fire(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ship_id, "zai-main")

    calls: list[int] = []
    entered = threading.Event()
    release = threading.Event()

    def slow_transport(entry: dict, payload: dict) -> str:
        calls.append(1)
        entered.set()
        release.wait(timeout=5.0)  # a slow provider inside the worker thread
        return _fenced(ship_id)

    monkeypatch.setattr(ai_backend, "http_transport", slow_transport)

    async def _run() -> None:
        s.sim.step(600)
        s.api_pilot_pump()
        # Wait until the worker thread is truly INSIDE the provider call --
        # a fixed wall sleep races thread startup on a loaded box.
        for _ in range(200):
            if entered.is_set():
                break
            await asyncio.sleep(0.05)
        assert entered.is_set()
        s.api_pilot_pump()  # due again, but the ship is in flight -> skip
        assert len(calls) == 1
        release.set()
        await asyncio.gather(*list(s._api_tasks))
        s.sim.step(600)
        s.api_pilot_pump()  # the previous call finished -> a fresh stride fires
        await asyncio.gather(*list(s._api_tasks))

    asyncio.run(_run())
    assert len(calls) == 2  # one in-flight call per ship, never two


def test_scheduler_failure_logs_one_line_and_reschedules(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    ship = s.sim.ships[ship_id]
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ship_id, "zai-main")
    state = {"fail": True}

    def flaky(entry: dict, payload: dict) -> str:
        if state["fail"]:
            raise ai_backend.ApiBackendError("HTTP 429: too many requests")
        return _fenced(ship_id)

    monkeypatch.setattr(ai_backend, "http_transport", flaky)
    counters_before = int((ship.ai_counters or {}).get("total", 0))
    _drive(s, 600)
    log = s.ai_chats[ship_id]["log"]
    # ONE honest line with the SAFE provider message; nothing executed.
    assert sum("запрос не прошёл" in e["text"] for e in log) == 1
    assert any("ApiBackendError: HTTP 429" in e["text"] for e in log)
    assert int((ship.ai_counters or {}).get("total", 0)) == counters_before
    # The next stride reschedules: the recovered call executes.
    state["fail"] = False
    _drive(s, 600)
    assert any("[авто zai-main] действие: deploy" in e["text"] for e in log)


def test_scheduler_is_silent_when_the_gate_closes(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ship_id, "zai-main")
    calls: list[int] = []

    def transport(entry: dict, payload: dict) -> str:
        calls.append(1)
        return _fenced(ship_id)

    monkeypatch.setattr(ai_backend, "http_transport", transport)
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)  # the gate closes
    _drive(s, 1200)  # two strides: nothing may fire
    assert calls == []
    assert "запрос" not in json.dumps(s.ai_chats, ensure_ascii=False)


def test_scheduler_prunes_a_dead_bound_probe(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ship_id, "zai-main")
    # The probe dies mid-binding: the pump prunes honestly, once.
    del s.sim.ships[ship_id]
    _drive(s, 600)
    assert ship_id not in s.api_bindings
    log = s.ai_chats[ship_id]["log"]
    assert any("не найден — привязка ключа снята" in e["text"] for e in log)


def test_restart_cancels_the_inflight_llm_call_never_touches_the_new_fleet(
    monkeypatch, tmp_path
) -> None:
    """N31-C (C2-1/C4-4, night 31): a restart while an auto-pilot call is
    in the air used to execute the STALE decision on the freshly rebuilt
    universe (the seed-derived ship ids collide across runs -- the audit
    probe confirmed a ghost deploy landing on the new fleet), log the
    verdict from the dead ship object, and write its chat lines into the
    orphaned pre-restart dict. Pins the honest contract: cancel + the
    generation guard + ONE cancellation line in the NEW run's chat.
    """
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    monkeypatch.setattr(gw, "API_DECIDE_STRIDE_TICKS", 600)
    s = _session(tmp_path)
    ship_id = next(iter(s.sim.ships))
    s.api_key_set_cmd("zai-main", "K")
    s.api_key_bind_cmd(ship_id, "zai-main")

    entered = threading.Event()
    release = threading.Event()

    def slow_transport(entry: dict, payload: dict) -> str:
        entered.set()
        release.wait(timeout=5.0)  # the LLM call mid-flight (worker thread)
        return _fenced(ship_id, {"type": "deploy"})

    monkeypatch.setattr(ai_backend, "http_transport", slow_transport)

    async def _run() -> None:
        s.sim.step(600)
        s.api_pilot_pump()
        for _ in range(200):
            if entered.is_set():
                break
            await asyncio.sleep(0.05)
        assert entered.is_set()
        # RESTART while the call is in the air: the old run dies.
        s.restart()
        release.set()  # the LLM answer arrives AFTER the rebuild
        await asyncio.gather(*list(s._api_tasks), return_exceptions=True)

    asyncio.run(_run())
    # The NEW fleet is untouched by the ghost decision: the new ship of the
    # same id never left orbit (the probe confirmed a deploy landing before).
    new_ship = s.sim.ships[ship_id]
    assert new_ship.state == "ORBITING", (
        f"the stale decision executed on the new fleet: {new_ship.state}"
    )
    # ONE honest cancellation line lives in the NEW run's chat.
    log = s.ai_chats[ship_id]["log"]
    assert sum("пересобрана" in e["text"] for e in log) == 1, (
        [e["text"] for e in log]
    )
    # The inflight guard is free again (the next stride may fire cleanly).
    assert ship_id not in s._api_inflight
