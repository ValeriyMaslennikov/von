extends Node

## Headless CLIENT e2e of the §58.9 AI chat (owner 2026-12-11: "проводи
## тесты вручную"): the REAL main.gd scene against a LIVE gateway with
## VON_AI_RUNTIME=1, driven through the same handlers the owner's clicks
## use. Spawned by scripts/e2e_client_ai_chat_check.py (gateway + Godot).
## Covers: agents tree rebuild without script errors (the set_tooltip
## class), chat open with no explicit selection, the prompt round trip
## (package -> clipboard sentinel), the mode switch both ways, an honest
## refusal for a non-JSON reply, and the empty-package reason feedback.
## Bug regressions 2026-12-12 («Ждём первый ответ шлюза…» forever):
## the ai_mode watchdog stays silent on a healthy gateway, fires ONE
## honest diagnostic on a silent one; stale agents clear on an empty
## agents block; a closed-gate refusal block renders in the feed.

var npass := 0
var nfail := 0
var main: Node3D


func ok(name: String, detail: String = "") -> void:
        npass += 1
        print("PASS: %s" % name)
        if detail != "":
                print("   -> %s" % detail)


func bad(name: String, detail: String = "") -> void:
        nfail += 1
        print("FAIL: %s" % name)
        if detail != "":
                print("   -> %s" % detail)


func _ready() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        _run()


func _wait(sec: float) -> void:
        await get_tree().create_timer(sec).timeout


func _wait_until(pred: Callable, timeout_s: float) -> bool:
        var deadline := Time.get_ticks_msec() + int(timeout_s * 1000.0)
        while Time.get_ticks_msec() < deadline:
                if bool(pred.call()):
                        return true
                await get_tree().process_frame
        return bool(pred.call())


func _ws_open() -> bool:
        return main.peer != null \
                and main.peer.get_ready_state() == WebSocketPeer.STATE_OPEN


func _bubble_texts() -> Array:
        var out: Array = []
        if main.ai_chat_log_v == null:
                return out
        for b in main.ai_chat_log_v.get_children():
                var body: RichTextLabel = b.get_child(0).get_child(1)
                out.append(str(body.text))
        return out


func _has_refusal() -> bool:
        for t in _bubble_texts():
                if "не исполнено" in str(t):
                        return true
        return false


func _run() -> void:
        # 1) live gateway + agents
        if not await _wait_until(_ws_open, 25.0):
                bad("websocket connected to live gateway")
                _finish()
                return
        ok("websocket connected to live gateway")

        var agents := await _wait_until(
                func() -> bool: return not main._ai_agents.is_empty(), 40.0)
        if agents:
                ok("agents block arrived (%d agents)" % main._ai_agents.size())
        else:
                bad("agents block arrived")
                _finish()
                return

        # 2) agents tree rebuilds with NO script error (set_tooltip class).
        #    A runtime error aborts the function, so the sentinel set at its
        #    very end would stay untouched.
        var stamp: int = main._agents_refreshed_at
        main._refresh_summary_agents()
        if main._agents_refreshed_at > stamp:
                ok("agents tree rebuild (tooltip fix) runs clean")
        else:
                bad("agents tree rebuild (tooltip fix) runs clean")

        # 3) chat opens with NO explicit selection -> first agent picked
        main._selected_agent_id = ""
        main._on_ai_chat_btn()
        await _wait(0.2)
        if main.ai_chat_panel.visible and main.ai_chat_ship != "":
                ok("chat opens without selection, agent=%s" % main.ai_chat_ship)
        else:
                bad("chat opens without selection",
                        "visible=%s ship=%s" % [main.ai_chat_panel.visible,
                        main.ai_chat_ship])

        # 4) prompt round trip -> package on the clipboard (sentinel)
        main._on_ai_chat_copy_prompt()
        var pkg_pred := func() -> bool:
                return main.ai_chat_last_prompt_len > 0
        if await _wait_until(pkg_pred, 25.0) \
                        and main.ai_chat_last_prompt_len > 1000:
                ok("ai_prompt package %d chars -> clipboard sentinel" %
                        main.ai_chat_last_prompt_len)
        else:
                bad("ai_prompt package -> clipboard sentinel",
                        "len=%d" % main.ai_chat_last_prompt_len)
        if DisplayServer.has_feature(DisplayServer.FEATURE_CLIPBOARD):
                var clip := DisplayServer.clipboard_get()
                if clip.length() > 1000:
                        ok("OS clipboard carries the package (%d chars)" % clip.length())
                else:
                        bad("OS clipboard read-back", "len=%d" % clip.length())
        else:
                # Headless display server has no clipboard feature; the
                # sentinel above proves the set happened.
                print("INFO: display server has no clipboard (headless), sentinel stands")

        # 5) mode switch: gateway block arrives, button flips both ways
        if await _wait_until(func() -> bool: return main._ai_chat_mode, 20.0) \
                        and main.ai_chat_mode_btn.text == "РЕЖИМ ИИ: ВКЛ":
                ok("manual AI mode ON (button green state)")
        else:
                bad("manual AI mode ON (button green state)",
                        "mode=%s btn=%s" % [main._ai_chat_mode,
                        main.ai_chat_mode_btn.text])
        main._on_ai_chat_mode_btn()
        var off_pred := func() -> bool:
                return not main._ai_chat_mode \
                        and main.ai_chat_mode_btn.text == "РЕЖИМ ИИ: ВЫКЛ"
        if await _wait_until(off_pred, 20.0):
                ok("manual AI mode OFF via the switch")
        else:
                bad("manual AI mode OFF via the switch")
        main._on_ai_chat_mode_btn()
        await _wait_until(func() -> bool: return main._ai_chat_mode, 20.0)

        # 6) a non-JSON reply -> the honest refusal line, no crash
        main.ai_chat_input.text = "привет, это мусор без конверта JSON"
        main._on_ai_chat_send()
        if await _wait_until(_has_refusal, 25.0):
                ok("garbage reply -> honest 'не исполнено' bubble")
        else:
                bad("garbage reply -> honest 'не исполнено' bubble",
                        "bubbles=%d" % _bubble_texts().size())

        # 7) empty package -> the reason surfaces in the feed
        main._on_ai_prompt_msg({"type": "ai_prompt", "ship_id": "x",
                "package": "", "reason": "тест-причина"})
        await _wait(0.2)
        var explained := false
        for t in _bubble_texts():
                if "ПРОМПТ НЕ СОБРАН" in str(t) and "тест-причина" in str(t):
                        explained = true
        if explained:
                ok("empty package shows the honest reason bubble")
        else:
                bad("empty package shows the honest reason bubble")

        # 8) watchdog regression (bug 2026-12-12): on a HEALTHY gateway the
        #    ai_mode watchdog must stay silent; on a silent one it must fire
        #    exactly ONE honest diagnostic, never spam. The socket is closed
        #    first so live ~20 Hz snapshots cannot race the offline checks.
        var wd_spam := false
        for t in _bubble_texts():
                if "ШЛЮЗ НЕ ОТВЕТИЛ" in str(t):
                        wd_spam = true
        if not wd_spam:
                ok("watchdog silent on a healthy gateway")
        else:
                bad("watchdog silent on a healthy gateway")
        main.peer.close()
        await _wait(0.3)        # drain anything already buffered
        main._ai_chat_blocks = []
        main._ai_chat_wait_deadline_ms = 1      # long past the deadline
        main._ai_chat_wait_warned = false
        main._render_ai_chat()
        var wd_after_1 := 0
        for t in _bubble_texts():
                if "ШЛЮЗ НЕ ОТВЕТИЛ" in str(t):
                        wd_after_1 += 1
        main._render_ai_chat()                  # a second pass must add nothing
        var wd_after_2 := 0
        for t in _bubble_texts():
                if "ШЛЮЗ НЕ ОТВЕТИЛ" in str(t):
                        wd_after_2 += 1
        if wd_after_1 == 1 and wd_after_2 == 1:
                ok("watchdog fires exactly one honest diagnostic")
        else:
                bad("watchdog fires exactly one honest diagnostic",
                        "after1=%d after2=%d" % [wd_after_1, wd_after_2])

        # 9) stale-agents regression (bug 2026-12-12): after the gateway ever
        #    sent a non-empty agents block, an EMPTY block (a restart without
        #    VON_AI_RUNTIME=1) must honestly clear the stale tree.
        main._ai_agents_ever = true
        main._ai_agents = [{"ship_id": "stale-1"}]
        main._on_space_snapshot({"tick": 2, "years": 0.0, "ships": [],
                "agents": [], "ai_chat": [], "multiplier": 1.0,
                "tps": 20.0, "real_tps": 20.0, "paused": false,
                "overloaded": false, "drones_in_transit": []})
        if main._ai_agents.is_empty():
                ok("stale agents clear on an empty agents block")
        else:
                bad("stale agents clear on an empty agents block",
                        "n=%d" % main._ai_agents.size())

        # 10) closed-gate refusal renders (bug 2026-12-12): the FIXED gateway
        #     now emits a chat block carrying the honest refusal (pytest proves
        #     the wire side); here we prove the client RENDERS that block
        #     instead of waiting forever for «первый ответ шлюза».
        main._on_ai_chat_blocks([
                {"ship_id": main.ai_chat_ship, "mode": false, "alive": true,
                 "state": "", "verdict": null, "log": [
                         {"dir": "system",
                          "text": "runtime ИИ выключен — запустите шлюз "
                          + "с VON_AI_RUNTIME=1", "tick": 0}]}])
        await _wait(0.2)
        var refusal_seen := false
        for t in _bubble_texts():
                if "runtime ИИ выключен" in str(t):
                        refusal_seen = true
        if refusal_seen:
                ok("closed-gate refusal block renders in the feed")
        else:
                bad("closed-gate refusal block renders in the feed")
        _finish()


func _finish() -> void:
        print("E2E DONE npass=%d nfail=%d" % [npass, nfail])
        get_tree().quit(1 if nfail > 0 else 0)
