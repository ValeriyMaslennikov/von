extends Node

## Headless CLIENT e2e of the §58.9 AI chat (owner 2026-12-11: "проводи
## тесты вручную"): the REAL main.gd scene against a LIVE gateway with
## VON_AI_RUNTIME=1, driven through the same handlers the owner's clicks
## use. Spawned by scripts/e2e_client_ai_chat_check.py (gateway + Godot).
## Covers: agents tree rebuild without script errors (the set_tooltip
## class), chat open with no explicit selection, the prompt round trip
## (package -> clipboard sentinel), the mode switch both ways, an honest
## refusal for a non-JSON reply, and the empty-package reason feedback.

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
        _finish()


func _finish() -> void:
        print("E2E DONE npass=%d nfail=%d" % [npass, nfail])
        get_tree().quit(1 if nfail > 0 else 0)
