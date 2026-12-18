extends Node

## CLIENT-1 (TZ-SIM-DEEPENING section 8): headless RUNTIME check of the real
## main.tscn against SIMULATED gateway messages -- no live sim required, so
## any machine with a Godot binary (CI, a fresh sandbox) catches Godot-4 API
## drift and handler runtime errors that parse-only checks cannot see (the
## set_tooltip class; LESSONS_LEARNED section 2). Spawned by
## scripts/client_check.py; the fixtures are the REAL gateway payloads of a
## seed-42 run, minimized (arrays trimmed, the survey chart replaced by a
## tiny valid PNG, the 384x384 section decimated to 96x96 -- structure intact).
##
## Feed order (the true protocol sequence): universe_info -> space_snapshot
## (the agents/ai_chat carriers) -> world_info (chart) -> region_info (the
## 3D section) -> snapshot (surface state) -> lineage_info -> sim_event ->
## ai_prompt (the 58.3.1 clipboard package) -> space_snapshot again (the
## mode switch back; step 9c then opens the agent chat and pins the N25-C
## full-response bubble: the `full` field rendered whole + a «КОПИРОВАТЬ»
## button per bubble + the merged feed surviving a re-feed). Then
## FRAMES_OF_SOAK idle frames with re-feeds to exercise the
## interpolation/_process machinery, then the verdict.
##
## Self-test mode: pass the user arg `--plant-error` and the harness
## deliberately dereferences a missing method AFTER a healthy feed -- the
## runner MUST flag it (the negative acceptance of the harness itself).

const FRAMES_OF_SOAK := 300
const REFEED_EVERY := 90

var npass := 0
var nfail := 0
var main: Node3D
var fixtures: Dictionary = {}
var base_tick := 0.0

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
        var raw := FileAccess.get_file_as_string(
                "res://client_check_fixtures.json")
        var parsed = JSON.parse_string(raw)
        if parsed == null or not parsed is Dictionary:
                print("FAIL: fixtures JSON did not parse")
                get_tree().quit(1)
                return
        fixtures = parsed
        main = load("res://main.tscn").instantiate()
        add_child(main)
        # HERMETIC (night 24): a live gateway on :8765 (a dev session's)
        # races the fixture feeds with REAL snapshots and flips modes
        # under the check's feet -- the step-9 mode switch failed non-
        # deterministically on exactly that (debugged 2026-12-18:
        # print_stack pointed at _process parsing a REAL packet).
        # peer == null parks the websocket branch forever.
        main.peer = null
        _run()

func _wait(sec: float) -> void:
        await get_tree().create_timer(sec).timeout

func _frames(n: int) -> void:
        for _i in n:
                await get_tree().process_frame

func _feed(key: String) -> void:
        main.call("_on_message", fixtures[key])

func _run() -> void:
        await _frames(30)
        # 1) universe_info: the star system must build.
        _feed("universe_info")
        await _frames(10)
        if main.stars.size() >= 1 and main.all_planets.size() >= 1:
                ok("universe_info built the system",
                        "%d stars, %d planets" % [main.stars.size(),
                        main.all_planets.size()])
        else:
                bad("universe_info built the system")
        # 2) space_snapshot: the tick state + the agents + the chat blocks.
        _feed("space_snapshot")
        await _frames(10)
        var snap: Dictionary = fixtures["space_snapshot"]
        base_tick = float(snap["tick"])
        if abs(float(main.sim_tick) - base_tick) < 0.5:
                ok("space_snapshot set the sim clock", "tick=%d" % main.sim_tick)
        else:
                bad("space_snapshot set the sim clock", "tick=%d" % main.sim_tick)
        var agents_n: int = snap.get("agents", []).size()
        if main._ai_agents.size() == agents_n and main._ai_agents_ever:
                ok("agents blocks arrived", "%d agents" % agents_n)
        else:
                bad("agents blocks arrived", "have %d" % main._ai_agents.size())
        if main._ai_chat_blocks.size() == snap.get("ai_chat", []).size():
                ok("ai_chat blocks cached")
        else:
                bad("ai_chat blocks cached")
        # 3) world_info: the chart decodes and the map view opens.
        _feed("world_info")
        await _frames(15)
        if main.map_tex != null and main.map_tex.get_width() > 0 \
                        and main.mode == "planet_map":
                ok("world_info decoded the chart",
                        "%dx%d px" % [main.map_tex.get_width(),
                        main.map_tex.get_height()])
        else:
                bad("world_info decoded the chart", "mode=%s" % main.mode)
        # 4) region_info: the 3D section builds in the surface mode.
        _feed("region_info")
        await _frames(15)
        if main.mode == "surface" and not main.region.is_empty() \
                        and main.region_heights.size() > 0:
                ok("region_info built the section",
                        "n=%d heights=%d" % [int(main.region.get("n", 0)),
                        main.region_heights.size()])
        else:
                bad("region_info built the section", "mode=%s" % main.mode)
        # 5) the surface snapshot: units/wrecks ride into the state.
        _feed("snapshot")
        await _frames(10)
        if main.region.is_empty():
                bad("surface snapshot kept the section")
        else:
                ok("surface snapshot applied",
                        "units=%d" % main._last_units.size())
        # 6) lineage: the family tree caches.
        _feed("lineage_info")
        await _frames(5)
        if main._lineage.size() >= 1:
                ok("lineage_info cached the tree",
                        "%d ships" % main._lineage.size())
        else:
                bad("lineage_info cached the tree")
        # 7) a sim event lands in the feed.
        _feed("sim_event")
        await _frames(5)
        if main._event_log.size() >= 1:
                ok("sim_event appended to the log")
        else:
                bad("sim_event appended to the log")
        # 8) the ai_prompt package reaches the clipboard sentinel.
        var pkg_len: int = str(fixtures["ai_prompt"].get("package", "")).length()
        _feed("ai_prompt")
        await _frames(5)
        if main.ai_chat_last_prompt_len == pkg_len:
                ok("ai_prompt package observed", "%d chars" % pkg_len)
        else:
                bad("ai_prompt package observed",
                        "len=%d want=%d" % [main.ai_chat_last_prompt_len, pkg_len])
        # 9) back to the space view: the mode switch must return.
        _feed("space_snapshot")
        await _frames(10)
        if main.mode == "space":
                ok("mode switch back to space")
        else:
                bad("mode switch back to space", "mode=%s" % main.mode)
        # 9b) N24 (TZ-PROBE-BLUEPRINT): the engineering card renders the
        # published stack. Inject a DESIGNED 2-stage block into a snapshot
        # copy (the shipped fixtures predate the block), feed, open the
        # card, assert the blocks and the bus budget lines exist.
        var bp_snap: Dictionary = (fixtures["space_snapshot"] as Dictionary).duplicate(true)
        var bp_ships: Array = bp_snap.get("ships", [])
        if bp_ships.size() == 0:
                bad("blueprint card rendered the stack", "no ships in fixture")
        else:
                var bp_ship: Dictionary = bp_ships[0]
                bp_ship["blueprint"] = {
                        "stages": [
                                {
                                        "index": 0, "role": "booster",
                                        "family": "electric-ion",
                                        "engines_n": 2,
                                        "cluster_mass_kg": 12000.0,
                                        "tank_shell_kg": 30000.0,
                                        "propellant_cap_kg": 600000.0,
                                        "structure_kg": 58000.0,
                                        "mechanism_kg": 2000.0,
                                        "engine_hours_avg": 0.0,
                                        "state": "attached",
                                },
                                {
                                        "index": 1, "role": "bus",
                                        "family": "nuclear-thermal",
                                        "engines_n": 1,
                                        "cluster_mass_kg": 32000.0,
                                        "tank_shell_kg": 10000.0,
                                        "propellant_cap_kg": 150000.0,
                                        "structure_kg": 98000.0,
                                        "mechanism_kg": 2800.0,
                                        "engine_hours_avg": 1.5,
                                        "state": "attached",
                                },
                        ],
                        "bus": {
                                "panels_m2": 400.0, "bus_kw": 120.0,
                                "tank_material": "Ti-6Al-4V",
                                "rover_count": 2, "reactor_blocks": 1,
                                "comms": {"dish_m": 3.66, "tx_w": 23.0,
                                        "band": "X",
                                        "note": "телем-стек (Voyager-class)"},
                        },
                        "totals": {
                                "dry_kg": 240000.0, "fuel_cap_kg": 750000.0,
                                "hold_cap_kg": 200000.0, "stages": 2,
                                "stages_attached": 2,
                                "modules_mounted": 3, "decomposed": true,
                        },
                }
                main.call("_on_message", bp_snap)
                await _frames(5)
                main.call("_on_blueprint_btn", str(bp_ship.get("id", "")))
                await _frames(3)
                if main.blueprint_panel.visible \
                                and main.blueprint_stack_v.get_child_count() == 2 \
                                and main.blueprint_bus_v.get_child_count() >= 5:
                        ok("blueprint card rendered the stack",
                                "%d stages, %d bus rows" % [
                                        main.blueprint_stack_v.get_child_count(),
                                        main.blueprint_bus_v.get_child_count()])
                else:
                        bad("blueprint card rendered the stack",
                                "vis=%s stages=%d bus=%d" % [
                                        main.blueprint_panel.visible,
                                        main.blueprint_stack_v.get_child_count(),
                                        main.blueprint_bus_v.get_child_count()])
                main.call("_on_blueprint_close")
                if not main.blueprint_panel.visible:
                        ok("blueprint card closes")
                else:
                        bad("blueprint card closes")
        # 9c) N25-C (owner directive 2026-12-18: the FULL protocol response
        # must live in the chat, copyable): open the agent chat and prove the
        # wire shape the N25-C gateway publishes -- the ai_chat block carries
        # an entry WITH a `full` field (the whole response: verdict header +
        # the fresh observation JSON + the copy hint); the bubble RENDERS
        # that full text (the monospace block) and every bubble carries a
        # «КОПИРОВАТЬ» button; a re-feed must not blank the merged feed.
        main.call("_on_ai_chat_btn")
        await _frames(3)
        var cc_ship: String = str(main.ai_chat_ship)
        var cc_full_len := 0
        var cc_full_bubbles := 0
        var cc_copy_btns := 0
        var cc_hist: int = main._ai_chat_history.size()
        if cc_ship == "" or not main.ai_chat_panel.visible:
                bad("chat opens for the full-response check",
                        "ship=%s vis=%s" % [cc_ship, main.ai_chat_panel.visible])
        else:
                for b in main._ai_chat_blocks:
                        if str(b.get("ship_id", "")) == cc_ship:
                                for e in b.get("log", []):
                                        if "full" in e:
                                                cc_full_len = int(
                                                        str(e.get("full", "")).length())
                if cc_full_len > 5000:
                        ok("chat block carries the full response",
                                "%d chars" % cc_full_len)
                else:
                        bad("chat block carries the full response",
                                "full_len=%d" % cc_full_len)
                for bubble in main.ai_chat_log_v.get_children():
                        var cc_box: Container = bubble.get_child(0)
                        for w in cc_box.get_children():
                                if w is RichTextLabel \
                                                and str((w as RichTextLabel).text).find(
                                                        "НАБЛЮДЕНИЕ СЛЕДУЮЩЕГО ЦИКЛА") >= 0 \
                                                and str((w as RichTextLabel).text).find(
                                                        "\"protocol\": 1") >= 0:
                                        cc_full_bubbles += 1
                                if w is HBoxContainer:
                                        for hw in (w as Container).get_children():
                                                if hw is Button and str(
                                                                (hw as Button).text).find(
                                                                "КОПИРОВАТЬ") >= 0:
                                                        cc_copy_btns += 1
                if cc_full_bubbles == 1 and cc_copy_btns >= 1:
                        ok("full response rendered with copy buttons",
                                "full_bubbles=%d copy_btns=%d" % [
                                        cc_full_bubbles, cc_copy_btns])
                else:
                        bad("full response rendered with copy buttons",
                                "full_bubbles=%d copy_btns=%d" % [
                                        cc_full_bubbles, cc_copy_btns])
                # The re-feed must keep the merged feed (N25-C history merge:
                # a shorter/identical tail is «nothing new», never a blank).
                _feed("space_snapshot")
                await _frames(5)
                if main._ai_chat_history.size() >= cc_hist \
                                and main.ai_chat_log_v.get_child_count() > 0:
                        ok("re-feed keeps the merged chat feed",
                                "%d history, %d bubbles" % [
                                        main._ai_chat_history.size(),
                                        main.ai_chat_log_v.get_child_count()])
                else:
                        bad("re-feed keeps the merged chat feed",
                                "hist=%d bubbles=%d" % [
                                        main._ai_chat_history.size(),
                                        main.ai_chat_log_v.get_child_count()])
                main.call("_on_ai_chat_close")
        # 10) the soak: FRAMES_OF_SOAK idle frames with periodic re-feeds
        # (interpolation, honest-rate EMA, the _process machinery).
        var f := 0
        while f < FRAMES_OF_SOAK:
                await get_tree().process_frame
                f += 1
                if f % REFEED_EVERY == 0:
                        _feed("space_snapshot")
        # 11) negative self-test mode: the PLANTED runtime error must be
        # visible to the runner (the harness must be able to fail). A
        # GDScript runtime error ABORTS the current coroutine, so the quit
        # timer is armed BEFORE the plant -- otherwise the scene hangs
        # until the runner's timeout (found by the first negative run).
        if "--plant-error" in OS.get_cmdline_user_args():
                print("PLANTED: dereferencing a missing method on purpose")
                var quit_timer: SceneTreeTimer = get_tree().create_timer(2.0)
                quit_timer.timeout.connect(
                        func() -> void: get_tree().quit(0)
                )
                main.call("no_such_method_xyz_12345")
                await _frames(3)
                return
        print("RESULTS: %d passed, %d failed" % [npass, nfail])
        get_tree().quit(1 if nfail > 0 else 0)
