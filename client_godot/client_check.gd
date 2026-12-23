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
## button per bubble + the merged feed surviving a re-feed). Step 9d (N26-C,
## night 26) then opens the SIMULATIONS MENU from the summary and pins the
## spawn/restart request builders, the peer hot-swap of «ПЕРЕКЛЮЧИТЬСЯ»,
## the client-state reset on a re-fed universe_info, and the Esc chain.
## Then FRAMES_OF_SOAK idle frames with re-feeds to exercise the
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

## N26-A: recursive search for the per-stage hide-toggle button (meta
## stage_idx == idx; skips rows queued for deletion — the menu rebuilds
## on every toggle press, the stale row lives until end of frame).
func _bp_find_toggle(under: Node, idx: int) -> Button:
        for c in under.get_children():
                if c is Button and not c.is_queued_for_deletion() \
                                and c.has_meta("stage_idx") \
                                and int(c.get_meta("stage_idx")) == idx:
                        return c
                var deeper: Button = _bp_find_toggle(c, idx)
                if deeper != null:
                        return deeper
        return null

## N27-A: count the descendants of `under` whose name is `nm` -- the
## rebuilt 3D model NESTS its hardware (stage node -> Engines node ->
## EngineModule nodes -> meshes), so the family pins walk the tree.
## Godot auto-renames same-parent duplicates ("PanelSegment2"), so a
## name match means the exact name OR the name + an integer suffix.
func _count_named(under: Node, nm: String) -> int:
        var n := 0
        for c in under.get_children():
                var cn := str(c.name)
                if cn == nm or (cn.begins_with(nm) \
                                and cn.substr(nm.length()).is_valid_int()):
                        n += 1
                n += _count_named(c, nm)
        return n

## N26-A: every descendant node of `under` (the HUD fleet rows nest
## HBox rows inside VBox group boxes inside the rows container).
func _collect_descendants(under: Node) -> Array:
        var out: Array = []
        for c in under.get_children():
                out.append(c)
                out.append_array(_collect_descendants(c))
        return out

## N26-D: recursive search for a Button BY ITS TEXT (the МЕНЮ ПРОЦЕССА
## button sits in the summary's chat footer; a direct child-index lookup
## would break the moment another agent adds «МЕНЮ СИМУЛЯЦИЙ» nearby).
func _find_button(node: Node, label: String) -> Button:
        if node is Button and (node as Button).text == label:
                return node
        for c in node.get_children():
                var r := _find_button(c, label)
                if r != null:
                        return r
        return null

## N26-C helper: the menu's buttons are built in code; find one by its
## EXACT text (ЗАПУСТИТЬ ПАРАЛЛЕЛЬНО vs ПЕРЕЗАПУСТИТЬ are distinct).
func _find_button_by_text(root: Node, label: String) -> Button:
        if root is Button and (root as Button).text == label:
                return root
        for c in root.get_children():
                var found: Button = _find_button_by_text(c, label)
                if found != null:
                        return found
        return null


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
        # 1b) N25 star scale (owner 2026-12-18: other stars merged with the
        # planets): flipping into the system view must HIDE every galaxy
        # star node (they are light-years away, not scene members), and
        # flipping back must restore them. The central star's system copy
        # (system_root) stays visible as the blazing center.
        main.call("_switch_level", "system")
        await _frames(5)
        var all_hidden := true
        for sid_v in main.stars:
                if main.stars[sid_v]["node"].visible:
                        all_hidden = false
        var sys_vis: bool = main.system_root.visible
        main.call("_switch_level", "galaxy")
        await _frames(5)
        var all_back := true
        for sid_b in main.stars:
                if not main.stars[sid_b]["node"].visible:
                        all_back = false
        if all_hidden and sys_vis and all_back:
                ok("system view hides the galaxy stars, galaxy restores")
        else:
                bad("system view hides the galaxy stars, galaxy restores",
                        "hidden=%s sys=%s back=%s" % [str(all_hidden),
                        str(sys_vis), str(all_back)])
        # 1b2) The system-view central ball is sized against THIS system's
        # own innermost orbit (owner 2026-12-18): r = min(0.35,
        # 0.16 * innermost_orbit_r), orbit = 1.1 + 1.35*a_au. The fixture
        # sol's nearest planet sits at a=0.199 AU -> orbit 1.369 -> the
        # pin wants r=0.219, NOT the 0.35 cap -- the ball must read
        # small-but-blazing with the innermost ring clearly clear of it.
        var want_ball := INF
        for p_v in main.all_planets.values():
                if str(p_v["star_id"]) == "sol":
                        want_ball = minf(want_ball,
                                1.1 + 1.35 * float(p_v["a_au"]))
        want_ball = minf(0.35, 0.16 * want_ball)
        var got_ball: float = main.stars["sol"]["sys_ball_r"]
        if abs(got_ball - want_ball) < 0.001:
                ok("system star ball sized by the innermost orbit",
                        "r=%.3f (cap 0.35)" % got_ball)
        else:
                bad("system star ball sized by the innermost orbit",
                        "r=%.3f want %.3f" % [got_ball, want_ball])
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
        # 6b) N41-B (the N40 registered leftover): the STRAND vigil strings.
        # The fixture `lineage_info_strand` is the same tree with two live
        # stranded episodes: probe-01's deadline sits 2 years ahead of the
        # pinned sim clock (the card must read "СТРАНД, гибель через ..."),
        # probe-02's deadline already passed ("СТРАНД (дедлайн прошёл)").
        # I-8: the client only FORMATS the sim's own deadline ticks -- the
        # grace constant never lives here.
        _feed("lineage_info_strand")
        await _frames(5)
        var st_01: Dictionary = main._lineage_by_id.get("probe-01", {})
        var st_02: Dictionary = main._lineage_by_id.get("probe-02", {})
        if st_01.is_empty() or st_02.is_empty():
                bad("strand lineage cached the tree", "probe-01/02 missing")
        else:
                var txt_01: String = main._lineage_state_text(st_01)
                if txt_01.begins_with("СТРАНД, гибель через"):
                        ok("strand line: the vigil countdown",
                                txt_01)
                else:
                        bad("strand line: the vigil countdown", txt_01)
                var txt_02: String = main._lineage_state_text(st_02)
                if txt_02 == "СТРАНД (дедлайн прошёл)":
                        ok("strand line: the passed deadline", txt_02)
                else:
                        bad("strand line: the passed deadline",
                                "[%s] deadline=%s sim_tick=%d" % [
                                        txt_02,
                                        str(st_02.get("stranded_deadline_tick", "NONE")),
                                        main.sim_tick,
                                ])
        # restore the plain tree so later checks see the shipped fixture.
        _feed("lineage_info")
        await _frames(5)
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
        # N39-S1 (owner: «перестал отображаться 3D-чертёж ступени»): BOTH
        # stages carry a LONG Russian `attribution` telemetry line -- the
        # real gateway payloads do (a whole sentence per stage, rendered
        # verbatim in the menu rows, and the card's menu labels do not
        # autowrap) -- so the layout pins below measure the card under
        # the real collapse pressure; a fixture with only short labels
        # cannot catch the class (the child counts stay green while the
        # geometry collapses).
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
                                        "attribution": "designed: модель "
                                                + "выжига — параллельные "
                                                + "доли по кластерам "
                                                + "(геном проекта); масса "
                                                + "разложена по подсистемам; "
                                                + "кластер — нижняя ступень "
                                                + "(конфигурация зажигания)",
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
                                        "attribution": "designed: модель "
                                                + "выжига — шина выжигает "
                                                + "после сброса нижней "
                                                + "ступени (геном проекта); "
                                                + "масса разложена "
                                                + "по подсистемам; реакторные "
                                                + "блоки едут на шине "
                                                + "(конфигурация "
                                                + "сопровождения)",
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
                # 9b-1) N39-S1: the PIXEL-LAYOUT pin (the child-count checks
                # above cannot see geometry). The real bug: the menu's long
                # telemetry lines forced the stage-menu ScrollContainer's
                # minimum width to the longest line, the HBox starved the
                # 3D holder to a sliver (the viewport rendered 2 px wide)
                # and the panel's content minimum grew the card past its
                # anchor rect -- the owner saw no 3D model at all. Four
                # floors/caps measured live on the opened card: the render
                # target may never collapse (>= 240 px), the
                # SubViewportContainer keeps a real floor (>= 300 px), the
                # stage menu stays a column (<= 400 px -- found by walking
                # UP from the viewport to the HBox and taking the other
                # child, never a stored widget name a rename could break),
                # and the card respects its anchor rect (content minimum
                # may not grow it past 52% of the window + stylebox slack;
                # N39-A widened the card 0.30..0.70 -> 0.24..0.76 so the
                # 3D pane floor 320 + the menu lane 268 both fit INSIDE
                # the rect instead of growing past it).
                await _frames(3)
                var bp_vp_w: float = main.blueprint_3d_vp.size.x
                var bp_ct_w: float = main.blueprint_3d_c.size.x
                var bp_hb: Container = main.blueprint_3d_vp \
                                .get_parent().get_parent().get_parent()
                var bp_menu_w := -1.0
                for bp_sib in bp_hb.get_children():
                        if bp_sib is VBoxContainer:
                                bp_menu_w = (bp_sib as Control).size.x
                var bp_panel_w: float = main.blueprint_panel.size.x
                var bp_win_w: float = main.get_viewport().size.x
                var bp_cap_w: float = (0.76 - 0.24) * bp_win_w + 16.0
                # N39-A (hermeticity): under --headless Godot runs with a
                # 64x64 window (no real display); a real-window anchor
                # contract is meaningless there. TWO contracts: on a real
                # window the card fits INSIDE its anchor rect (content
                # minimum may not balloon it); in a tiny headless window
                # the same minima GROW the panel instead -- the floors
                # (holder 320 + menu 268) must still hold.
                if bp_win_w >= 800.0:
                        if bp_panel_w <= bp_cap_w:
                                ok("blueprint card respects its anchor rect",
                                        "panel=%.0f px cap=%.0f px (win %.0f)" % [
                                                bp_panel_w, bp_cap_w, bp_win_w])
                        else:
                                bad("blueprint card respects its anchor rect",
                                        "panel=%.0f px want <= %.0f px (win %.0f)" % [
                                                bp_panel_w, bp_cap_w, bp_win_w])
                else:
                        if bp_panel_w >= 588.0:
                                ok("blueprint card keeps its floors in a tiny window",
                                        "panel=%.0f px (floors 320+268; win %.0f)" % [
                                                bp_panel_w, bp_win_w])
                        else:
                                bad("blueprint card keeps its floors in a tiny window",
                                        "panel=%.0f px want >= 588 px (win %.0f)" % [
                                                bp_panel_w, bp_win_w])
                if bp_vp_w >= 240.0:
                        ok("blueprint 3D viewport keeps a render width",
                                "vp=%.0f px (floor 240)" % bp_vp_w)
                else:
                        bad("blueprint 3D viewport keeps a render width",
                                "vp=%.0f px want >= 240" % bp_vp_w)
                if bp_ct_w >= 300.0:
                        ok("blueprint 3D container keeps its floor",
                                "container=%.0f px (floor 300)" % bp_ct_w)
                else:
                        bad("blueprint 3D container keeps its floor",
                                "container=%.0f px want >= 300" % bp_ct_w)
                if bp_menu_w >= 0.0 and bp_menu_w <= 400.0:
                        ok("blueprint stage menu stays a column",
                                "menu=%.0f px (cap 400)" % bp_menu_w)
                else:
                        bad("blueprint stage menu stays a column",
                                "menu=%.0f px want <= 400" % bp_menu_w)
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
        # 9c) N25 (owner 2026-12-18): the blueprint button in the MISSION
        # SUMMARY + the 3D model of the stack. Feed the blueprint-baked
        # snapshot FIXTURE (a real gateway-shaped message, not a runtime
        # injection), open the summary, refresh the rows, find the row
        # button of the fixture ship and PRESS it (a real Button press,
        # not a direct call), then assert: the card is visible ABOVE the
        # summary, the 3D stack built exactly (per-stage nodes: hull +
        # interstage collar (upper stages) + bells + tank fill, the bus
        # with panel wings / the HGA dish / rovers / reactor blocks),
        # the per-stage MENU column carries one block per stage with a
        # hide-toggle. Then the N26-A pins, then close both.
        var sum_snap: Dictionary = fixtures["space_snapshot_blueprint"]
        var sum_ship: Dictionary = sum_snap.get("ships", [])[0]
        var sum_sid := str(sum_ship.get("id", ""))
        main.call("_on_message", sum_snap)
        await _frames(5)
        main.call("_set_summary_open", true)
        await _frames(5)
        main.call("_refresh_summary")
        await _frames(3)
        var row_btn: Button = null
        var row_btn_n := 0
        for row_c in main.summary_rows_v.get_children():
                if row_c is HBoxContainer:
                        for rc in row_c.get_children():
                                if rc is Button and not rc.disabled:
                                        row_btn_n += 1
                                        if str(rc.get_meta("ship_id", "")) == sum_sid:
                                                row_btn = rc
        if row_btn_n >= 1 and row_btn != null:
                ok("summary rows carry blueprint buttons",
                        "%d live row buttons" % row_btn_n)
        else:
                bad("summary rows carry blueprint buttons",
                        "buttons=%d found=%s" % [row_btn_n, str(row_btn != null)])
        if row_btn != null:
                row_btn.emit_signal("pressed")
                await _frames(3)
                var stack_n: int = main.blueprint_3d_root.get_child_count()
                var notes_n: int = main.blueprint_3d_notes_v.get_child_count()
                # Exact shape pin (the owner's "no simplified models"),
                # N27-A rebuilt model + the N27 visual pass + the N28-A
                # externals: stage 0 node = hull + 2 ring-frame bands +
                # AFT BULKHEAD + tank fill + thrust skirt + the Engines
                # cluster node + the Plumbing node (feed tubes -- the
                # stage is decomposed) + 3 LONGITUDINAL SEAMS = 11 (no
                # adapter -- the bottom stage has no joint below); the
                # bus node = hull + 2 bands + AFT BULKHEAD + 3 seams
                # + fill + skirt + engines + interstage adapter + ogive
                # fairing + Wings node + DishMast node + Rovers node +
                # Reactors node + the Plumbing node (feed tubes + the
                # bus harness ring) = 17 (N28 visual rounds 3-4:
                # +1 AftBulkhead, +3 Seams each).
                var st0_n: int = main.blueprint_3d_root.get_child(0).get_child_count()
                var bus_n: int = main.blueprint_3d_root.get_child(1).get_child_count()
                var eye_pin: Button = _bp_find_toggle(
                        main.blueprint_3d_notes_v, 0)
                if main.blueprint_panel.visible and stack_n == 2 \
                                and st0_n == 11 and bus_n == 17 and notes_n == 2 \
                                and eye_pin != null:
                        ok("summary button opened the 3D blueprint",
                                "stages=%d stage0=%d bus=%d menu rows=%d" % [
                                        stack_n, st0_n, bus_n, notes_n])
                else:
                        bad("summary button opened the 3D blueprint",
                                "vis=%s stages=%d stage0=%d bus=%d rows=%d eye=%s" % [
                                        main.blueprint_panel.visible, stack_n,
                                        st0_n, bus_n, notes_n, str(eye_pin != null)])
                # 9c-1) N26-A pin (a): the viewer SubViewport owns its
                # World3D — the blueprint geometry physically cannot leak
                # into the main world (owner bug: «чертёж посреди
                # солнца»).
                if main.blueprint_3d_vp.own_world_3d:
                        ok("viewer SubViewport owns its world")
                else:
                        bad("viewer SubViewport owns its world")
                # 9c-2) N26-A pin (d): the stage menu's hide-toggle. The
                # first press makes the whole stage translucent (the
                # hull material alpha < 0.5), the second press returns it
                # to opaque — pressed through the real Button, the menu
                # rebuilds in between so the button is re-found.
                var alpha_shown: float = main.blueprint_viewer.stage_hull_alpha(0)
                eye_pin.emit_signal("pressed")
                await _frames(2)
                var alpha_hidden: float = main.blueprint_viewer.stage_hull_alpha(0)
                var eye_pin2: Button = _bp_find_toggle(
                        main.blueprint_3d_notes_v, 0)
                if eye_pin2 != null:
                        eye_pin2.emit_signal("pressed")
                await _frames(2)
                var alpha_back: float = main.blueprint_viewer.stage_hull_alpha(0)
                if abs(alpha_shown - 1.0) < 0.01 and alpha_hidden < 0.5 \
                                and abs(alpha_back - 1.0) < 0.01:
                        ok("the stage hide-toggle translucency cycles",
                                "alpha %.2f -> %.2f -> %.2f" % [
                                        alpha_shown, alpha_hidden, alpha_back])
                else:
                        bad("the stage hide-toggle translucency cycles",
                                "alpha %.2f -> %.2f -> %.2f" % [
                                        alpha_shown, alpha_hidden, alpha_back])
                # 9c-3) N26-A pin (b): Esc with the card open (and the
                # summary open UNDER it) closes ONLY the card — the
                # summary stays, the mode and the view level do not move
                # (the old fallthrough switched modes/levels).
                var mode_before: String = main.mode
                var level_before: String = main.view_level
                var esc := InputEventKey.new()
                esc.keycode = KEY_ESCAPE
                esc.pressed = true
                main.call("_unhandled_input", esc)
                await _frames(2)
                if not main.blueprint_panel.visible \
                                and main.summary_panel.visible \
                                and main.mode == mode_before \
                                and main.view_level == level_before:
                        ok("Esc closes only the blueprint card",
                                "mode=%s level=%s summary still open" % [
                                        main.mode, main.view_level])
                else:
                        bad("Esc closes only the blueprint card",
                            "vis=%s summary=%s mode=%s->%s level=%s->%s" % [
                                        main.blueprint_panel.visible,
                                        main.summary_panel.visible,
                                        mode_before, main.mode,
                                        level_before, main.view_level])
                # 9c-4) N26-A pin (c): the closed card's render target is
                # DISABLED — the hidden viewport burns no frames (the
                # meshes stay in the isolated world, they render nowhere).
                if main.blueprint_3d_vp.render_target_update_mode \
                                == SubViewport.UPDATE_DISABLED:
                        ok("closed card stops its render target")
                else:
                        bad("closed card stops its render target")
                # 9c-5) N26-A pin (e): the ONE blueprint glyph in all three
                # entry points — the HUD fleet row button, the summary
                # ship row button (the pressed one) and the unit-card
                # button.
                var hud_glyph := ""
                for hud_row in _collect_descendants(main.fleet_rows):
                        if hud_row is HBoxContainer:
                                for hc in (hud_row as Container).get_children():
                                        if hc is Button \
                                                        and str((hc as Button).tooltip_text) == "Чертёж зонда":
                                                hud_glyph = str((hc as Button).text)
                if hud_glyph == main.BP_BTN_GLYPH \
                                and str(row_btn.text) == main.BP_BTN_GLYPH \
                                and str(main.summary_card_btn.text) == main.BP_BTN_GLYPH:
                        ok("blueprint glyph unified across the three entries",
                                "hud=%s rows=%s card=%s" % [hud_glyph,
                                str(row_btn.text),
                                str(main.summary_card_btn.text)])
                else:
                        bad("blueprint glyph unified across the three entries",
                                "hud=%s rows=%s card=%s" % [hud_glyph,
                                str(row_btn.text),
                                str(main.summary_card_btn.text)])
                # Re-open so the ORIGINAL close pin below still exercises
                # the explicit close-from-the-summary path.
                main.call("_on_blueprint_btn", sum_sid)
                await _frames(2)
                main.call("_on_blueprint_close")
                await _frames(2)
                if not main.blueprint_panel.visible:
                        ok("3D blueprint card closes from the summary")
                else:
                        bad("3D blueprint card closes from the summary")
        # 9c-6) N27-A (night 27; the owner's verdict «модели ступеней
        # просто ужасные. просто выглядят как какие-то куски фигур» ->
        # the REBUILT model, blueprint_viewer.gd): (c) the stage-menu
        # toggle carries a DRAWN eye icon (Button.icon, empty text --
        # headless-safe pixels, no font glyph); (a)+(b) the rebuilt
        # geometry pinned on the appended bp_stage_designed3 fixture
        # (3 stage nodes, the bus ogive fairing, 2+2 hinged wing
        # segments, the 3-leg dish tripod, the family hardware: exactly
        # engines_n RS-25 bells under the chemical stage, NERVA pods,
        # the ion thruster wall); (d) the appended bp_uniform_legacy
        # fixture (tank_shell null -- the undecomposed genome path)
        # builds one stage without errors. Direct build_stack calls:
        # the viewer IS the system under test, and the 9d flow below
        # must not see ships it was not fed.
        main.call("_on_blueprint_btn", sum_sid)
        await _frames(3)
        var eye_a: Button = _bp_find_toggle(main.blueprint_3d_notes_v, 0)
        var eye_b: Button = _bp_find_toggle(main.blueprint_3d_notes_v, 1)
        if eye_a != null and eye_b != null \
                        and eye_a.icon != null and eye_b.icon != null \
                        and str(eye_a.text) == "" and str(eye_b.text) == "":
                ok("stage toggles carry the drawn eye icon",
                        "Button.icon set, text empty")
        else:
                bad("stage toggles carry the drawn eye icon",
                        "row0=%s row1=%s" % [
                        str(eye_a != null and eye_a.icon != null),
                        str(eye_b != null and eye_b.icon != null)])
        main.call("_on_blueprint_close")
        await _frames(2)
        var fx3: Dictionary = fixtures["bp_stage_designed3"]
        main.blueprint_viewer.build_stack(fx3["stages"], fx3["bus"],
                fx3["mass_list"], fx3["sum"])
        await _frames(2)
        var st_n3: int = main.blueprint_3d_root.get_child_count()
        var fair_n := _count_named(main.blueprint_3d_root.get_child(2),
                "Fairing")
        var seg_n := _count_named(main.blueprint_3d_root, "PanelSegment")
        var leg_n := _count_named(main.blueprint_3d_root, "FeedLeg")
        var bell_n := _count_named(main.blueprint_3d_root.get_child(0),
                "BellBody")
        var pod_n := _count_named(main.blueprint_3d_root.get_child(1),
                "ShieldDisc")
        var ion_n := _count_named(main.blueprint_3d_root.get_child(2),
                "IonPlate")
        if st_n3 == 3 and fair_n == 1 and seg_n == 4 and leg_n == 3:
                ok("the designed 3-stage stack builds its full shape",
                        "stages=%d fairing=%d wing segments=%d feed legs=%d" % [
                        st_n3, fair_n, seg_n, leg_n])
        else:
                bad("the designed 3-stage stack builds its full shape",
                        "stages=%d fairing=%d wing segments=%d feed legs=%d" % [
                        st_n3, fair_n, seg_n, leg_n])
        if bell_n == 5 and pod_n == 2 and ion_n == 3:
                ok("engine modules follow the family hardware",
                        "RS-25 bells=%d NERVA pods=%d ion walls=%d" % [
                        bell_n, pod_n, ion_n])
        else:
                bad("engine modules follow the family hardware",
                        "bells=%d pods=%d ion walls=%d (want 5/2/3)" % [
                        bell_n, pod_n, ion_n])
        var fxu: Dictionary = fixtures["bp_uniform_legacy"]
        main.blueprint_viewer.build_stack(fxu["stages"], fxu["bus"],
                fxu["mass_list"], fxu["sum"])
        await _frames(2)
        var st_nu: int = main.blueprint_3d_root.get_child_count()
        var a_u: float = main.blueprint_viewer.stage_hull_alpha(0)
        if st_nu == 1 and absf(a_u - 1.0) < 0.01:
                ok("the uniform legacy stack builds (tank_shell null)",
                        "1 stage, hull alpha %.2f" % a_u)
        else:
                bad("the uniform legacy stack builds (tank_shell null)",
                        "stages=%d hull alpha %.2f" % [st_nu, a_u])
        # Restore the 9c fixture's stack: the direct builds above bypass
        # _maybe_build_blueprint_3d's change signature, so rebuild its
        # meshes by hand (the same cluster+tank+structure mass convention
        # main.gd feeds it) -- nothing below re-opens the card, but the
        # viewer must not hold a foreign stack.
        var bp9: Dictionary = sum_ship.get("blueprint", {})
        var ml9: Array = []
        var sm9 := 0.0
        for st9 in bp9.get("stages", []):
                var m9: float = main.call("_bp_f",
                                st9.get("cluster_mass_kg")) \
                                + main.call("_bp_f",
                                st9.get("tank_shell_kg")) \
                                + main.call("_bp_f",
                                st9.get("structure_kg"))
                ml9.append(m9)
                sm9 += m9
        main.blueprint_viewer.build_stack(bp9.get("stages", []),
                bp9.get("bus", {}), ml9, sm9)
        await _frames(2)
        # 9d) N26-D (owner 2026-12-19: «удобство слежения за всем процессом,
        # также должно быть меню»): the МЕНЮ ПРОЦЕССА flow. The button lives
        # in the summary's chat footer next to API-КЛЮЧИ, so the honest
        # press path goes through an OPEN chat; the overlay opens ABOVE the
        # summary (layer 22 > 20); every section must render from the
        # ALREADY-FED telemetry (the pace line with the N26-D snapshot seed,
        # the fleet counters from the lineage fixture, the tech_progress
        # milestones, the live event tail with the step-7 ARRIVED event);
        # ONE Esc closes ONLY the menu — the chat under it survives (the
        # documented close stack: чертёж → меню процесса → меню симуляций
        # (N26-C) → чат → сводка).
        main.call("_on_ai_chat_btn")
        await _frames(3)
        var pm_btn: Button = null
        for w in main.summary_panel.get_children():
                var pm_found := _find_button(w, "МЕНЮ ПРОЦЕССА")
                if pm_found != null:
                        pm_btn = pm_found
        if pm_btn != null:
                ok("process-menu button present in the summary")
        else:
                bad("process-menu button present in the summary")
        if pm_btn != null:
                pm_btn.emit_signal("pressed")
                await _frames(5)
                if main.process_menu.open \
                                and main.process_menu.panel.visible:
                        ok("process menu opens from the summary button")
                else:
                        bad("process menu opens from the summary button",
                                        "open=%s" % str(main.process_menu.open))
                var pm_pace: String = main.process_menu.pace_label.text
                var pm_fleet: String = main.process_menu.fleet_label.text
                var pm_mile: String = main.process_menu.milestones_label.text
                var pm_ev: String = main.process_menu.events_label.text
                var pm_pace_ok := pm_pace.find("лет/с") >= 0 \
                                and pm_pace.find("сид: 42") >= 0
                var pm_fleet_ok := pm_fleet.find("живых 3") >= 0 \
                                and pm_fleet.find("макс. поколение") >= 0
                var pm_mile_ok := pm_mile.find("уровень технологий") >= 0 \
                                and pm_mile.find("звёзды: рекорд") >= 0
                var pm_ev_ok := pm_ev.length() > 0 \
                                and pm_ev.find("ARRIVED") >= 0
                if pm_pace_ok and pm_fleet_ok and pm_mile_ok and pm_ev_ok:
                        ok("process menu sections rendered from telemetry",
                                        "pace %d · fleet %d · milestones %d · events %d chars" % [
                                                pm_pace.length(), pm_fleet.length(),
                                                pm_mile.length(), pm_ev.length()])
                else:
                        bad("process menu sections rendered from telemetry",
                                        "pace=%s fleet=%s mile=%s ev=%s" % [
                                                str(pm_pace_ok), str(pm_fleet_ok),
                                                str(pm_mile_ok), str(pm_ev_ok)])
                var esc_ev := InputEventKey.new()
                esc_ev.keycode = KEY_ESCAPE
                esc_ev.pressed = true
                main.call("_unhandled_input", esc_ev)
                await _frames(3)
                if not main.process_menu.open \
                                and main.ai_chat_panel.visible \
                                and main.summary_open:
                        ok("Esc closes only the process menu")
                else:
                        bad("Esc closes only the process menu",
                                        "menu=%s chat=%s summary=%s" % [
                                                str(main.process_menu.open),
                                                str(main.ai_chat_panel.visible),
                                                str(main.summary_open)])
                main.call("_on_ai_chat_close")
                await _frames(2)
        main.call("_set_summary_open", false)
        await _frames(5)
        if not main.summary_panel.visible and main.mode == "space":
                ok("summary closes")
        else:
                bad("summary closes",
                        "vis=%s mode=%s" % [main.summary_panel.visible,
                        main.mode])
        # 9d) N26-C (TZ-SIM-MENU, night 26): the SIMULATIONS MENU pins. No
        # live gateway runs here: the real HTTP answers would call the same
        # apply_sims_payload hook these pins drive, the spawn POST fails
        # honestly (there is no :8765 in the headless run) and the pins check
        # the REQUEST the button built, the peer swap the row button made,
        # the full client-state reset on a re-fed universe_info, and the Esc
        # chain (menu closes first, the summary second).
        main.call("_set_summary_open", true)
        await _frames(5)
        if main.sim_menu_btn != null and not main.sim_menu.is_open():
                main.sim_menu_btn.emit_signal("pressed")
                await _frames(3)
        if main.sim_menu != null and main.sim_menu.is_open():
                ok("summary carries the МЕНЮ СИМУЛЯЦИЙ button")
        else:
                bad("summary carries the МЕНЮ СИМУЛЯЦИЙ button")
        var menu = main.sim_menu
        if menu.new_seed_in != null and menu.new_gstars_in != null \
                        and menu.rst_seed_in != null and menu.rst_gseed_in != null:
                ok("sim menu forms carry the seed/stars fields")
        else:
                bad("sim menu forms carry the seed/stars fields")
        # The current-sim card renders the /api/sims me-block verbatim.
        menu.call("apply_sims_payload", {
                "me": {
                        "port": 8765, "seed": 42, "tps": 20.0, "bots": 3,
                        "galaxy": {"seed": 777, "stars": 32},
                        "years": 1.0, "tick": 555,
                },
        }, false)
        await _frames(2)
        if str(menu.card_l.text).find("42") >= 0 \
                        and str(menu.card_l.text).find("777") >= 0:
                ok("current-sim card renders the me-block",
                        "seed 42, galaxy 777")
        else:
                bad("current-sim card renders the me-block",
                        str(menu.card_l.text).substr(0, 120))
        # The launch form builds the honest POST /api/sims body.
        menu.new_seed_in.text = "99"
        menu.new_galaxy_chk.button_pressed = true
        menu.new_gseed_in.text = "4242"
        menu.new_gstars_in.text = "24"
        menu.new_bots_sp.value = 3
        menu.new_tps_sp.value = 20.0
        var launch_btn: Button = _find_button_by_text(menu, "ЗАПУСТИТЬ ПАРАЛЛЕЛЬНО")
        if launch_btn != null:
                launch_btn.emit_signal("pressed")
                await _frames(2)
        var want_req := {
                "seed": 99, "galaxy_seed": 4242, "galaxy_stars": 24,
                "bots": 3, "tps": 20.0,
        }
        var got_json = JSON.parse_string(menu.last_spawn_json)
        # The JSON compare is a Godot-side STRING round-trip: JSON numbers
        # parse back as floats, so a Dictionary == against an int-bearing
        # want is type-fragile; the two stringify calls are identical
        # key-sorted bytes for identical dicts.
        if menu.last_spawn_request == want_req \
                        and got_json is Dictionary \
                        and menu.last_spawn_json == JSON.stringify(want_req) \
                        and menu.last_spawn_url == "http://127.0.0.1:8765/api/sims":
                ok("launch button builds the expected spawn request",
                        menu.last_spawn_json)
        else:
                bad("launch button builds the expected spawn request",
                        menu.last_spawn_json + " -> " + menu.last_spawn_url)
        # The restart form builds the honest restart command.
        menu.rst_seed_in.text = "7"
        menu.rst_galaxy_chk.button_pressed = true
        menu.rst_gseed_in.text = "777"
        menu.rst_gstars_in.text = "12"
        var restart_btn: Button = _find_button_by_text(menu, "ПЕРЕЗАПУСТИТЬ")
        if restart_btn != null:
                restart_btn.emit_signal("pressed")
                await _frames(2)
        var want_cmd := {
                "type": "restart", "seed": 7,
                "galaxy_seed": 777, "galaxy_stars": 12,
        }
        if menu.last_restart_command == want_cmd:
                ok("restart form sends the parameterized restart command",
                        JSON.stringify(menu.last_restart_command))
        else:
                bad("restart form sends the parameterized restart command",
                        JSON.stringify(menu.last_restart_command))
        # N31-A (night 31) pins: the honest parallel-sims/notice machinery.
        # (a) A warming child row says «стартует…», not «не отвечает».
        menu.call("apply_sims_payload", {
                "me": {
                        "port": 8765, "seed": 42, "tps": 20.0, "bots": 3,
                        "galaxy": null, "years": 2.0, "tick": 1000,
                },
                "children": [
                        {
                                "port": 8801, "pid": 77,
                                "params": {"seed": 5, "galaxy_seed": 0,
                                        "galaxy_stars": null, "bots": 2,
                                        "tps": 10.0},
                                "spawned_at": "2026-12-30T00:00:00",
                                "warming": true, "alive": false,
                                "years": null, "tick": null,
                        },
                        {
                                "port": 8802, "pid": 78,
                                "params": {"seed": 6, "galaxy_seed": 0,
                                        "galaxy_stars": null, "bots": 2,
                                        "tps": 10.0},
                                "spawned_at": "2026-12-01T00:00:00",
                                "warming": false, "alive": false,
                                "years": 1.0, "tick": 300,
                        },
                ],
        }, true)
        await _frames(3)
        var warming_seen := false
        var dead_seen := false
        for row_c in menu.list_v.get_children():
                if row_c is HBoxContainer:
                        var row_texts := ""
                        for rc in row_c.get_children():
                                if rc is Label:
                                        row_texts += (rc as Label).text + "|"
                        if row_texts.find(":8801") >= 0 and row_texts.find("стартует…") >= 0:
                                warming_seen = true
                        if row_texts.find(":8802") >= 0 and row_texts.find("не отвечает") >= 0:
                                dead_seen = true
        if warming_seen and dead_seen:
                ok("warming child renders «стартует…», cold dead child «не отвечает»")
        else:
                bad("warming child renders «стартует…», cold dead child «не отвечает»",
                        "warming=%s dead=%s" % [str(warming_seen), str(dead_seen)])
        # (b) The spawn POST result is named by cause, not «код 0»:
        # a Godot RESULT_TIMEOUT must surface the honest window.
        menu.call("_on_spawn_completed", HTTPRequest.RESULT_TIMEOUT, 0,
                PackedStringArray(), PackedByteArray())
        await _frames(2)
        if str(menu.status_l.text).find("не пришёл") >= 0 \
                        and str(menu.status_l.text).find("60") >= 0:
                ok("spawn timeout is named by cause (the 60 s window)")
        else:
                bad("spawn timeout is named by cause (the 60 s window)",
                        menu.status_l.text)
        menu.call("_on_spawn_completed", HTTPRequest.RESULT_CANT_CONNECT, 0,
                PackedStringArray(), PackedByteArray())
        await _frames(2)
        if str(menu.status_l.text).find("не принял соединение") >= 0:
                ok("spawn cant-connect names the transport cause")
        else:
                bad("spawn cant-connect names the transport cause",
                        menu.status_l.text)
        # The busy guard: a second press while the POST is in flight is an
        # honest «уже в полёте», never a silent ERR_BUSY.
        menu._http_spawn_busy = true
        var launch_btn2: Button = _find_button_by_text(menu, "ЗАПУСТИТЬ ПАРАЛЛЕЛЬНО")
        if launch_btn2 != null:
                launch_btn2.emit_signal("pressed")
                await _frames(2)
        if str(menu.status_l.text).find("уже в полёте") >= 0:
                ok("second launch press is answered honestly (busy)")
        else:
                bad("second launch press is answered honestly (busy)",
                        menu.status_l.text)
        # A completed spawn frees the busy flag and the button even when
        # the menu is closed mid-flight (the former permanent disable).
        menu._http_spawn_busy = true
        menu.call("close")
        menu.call("_on_spawn_completed", HTTPRequest.RESULT_TIMEOUT, 0,
                PackedStringArray(), PackedByteArray())
        menu.call("open")
        await _frames(2)
        if not menu._http_spawn_busy and launch_btn2 != null \
                        and not launch_btn2.disabled:
                ok("spawn completion frees busy+button even if menu was closed")
        else:
                bad("spawn completion frees busy+button even if menu was closed",
                        "busy=%s disabled=%s" % [str(menu._http_spawn_busy),
                        str(launch_btn2.disabled if launch_btn2 != null else true)])
        # (c) Restart RESETS the panel (C1-1): a second universe_info under
        # a pending restart must clear the old universe's event tape and
        # AI chat, per the documented contract.
        main._event_log.append({"tick": 999, "kind": "OLD_WORLD", "data": {}})
        main._ai_chat_history.append({"role": "user", "content": "old world"})
        menu._restart_pending = true
        menu.call("on_universe_rebuilt")
        await _frames(3)
        if main._event_log.is_empty() and main._ai_chat_history.is_empty() \
                        and str(menu.status_l.text).find("Перезапуск подтверждён") >= 0:
                ok("restart confirmation resets the client tape and chat")
        else:
                bad("restart confirmation resets the client tape and chat",
                        "events=%d chat=%d" % [main._event_log.size(),
                        main._ai_chat_history.size()])
        # (d) A gateway `error` refusal is VISIBLE (LESSONS §8), not a
        # debug-console push_warning.
        main.call("_on_message", {"type": "error", "detail": "тест-отказ-шлюза",
                        "protocol_version": 3})
        await _frames(2)
        if str(main.hud_status.text).find("тест-отказ-шлюза") >= 0:
                ok("gateway error refusal is visible in the HUD")
        else:
                bad("gateway error refusal is visible in the HUD",
                        main.hud_status.text)
        # (e) Protocol drift warning (C2-10): a mismatched protocol_version
        # on any message is surfaced, parsing continues.
        main.call("_on_message", {"type": "sim_event", "tick": 1,
                        "kind": "X", "data": {}, "protocol_version": 99})
        await _frames(2)
        if str(main.hud_status.text).find("версия протокола") >= 0:
                ok("protocol drift warning is visible")
        else:
                bad("protocol drift warning is visible", main.hud_status.text)
        # (f) _send honesty (C1-3): a dead socket must SAY the command did
        # not leave — the UI may not claim «отправлено».
        main.peer = WebSocketPeer.new()
        var sent_ok: bool = main.call("_send", {"type": "pause"})
        await _frames(2)
        if not sent_ok and str(main.hud_status.text).find("не ушла") >= 0:
                ok("_send refuses honestly on a dead socket")
        else:
                bad("_send refuses honestly on a dead socket",
                        "ret=%s hud=%s" % [str(sent_ok), main.hud_status.text])
        # (g) A dropped live connection is ANNOUNCED (C1-4), not silent.
        main._ws_was_open = true
        await _frames(3)
        if str(main.hud_time.text).find("переподключаемся") >= 0:
                ok("closed-after-open connection is announced in the HUD")
        else:
                bad("closed-after-open connection is announced in the HUD",
                        main.hud_time.text)
        main._ws_was_open = false
        main.peer = null
        # The row ПЕРЕКЛЮЧИТЬСЯ hot-swaps the active peer to the given port.
        menu.call("apply_sims_payload", {
                "me": {
                        "port": 8765, "seed": 42, "tps": 20.0, "bots": 3,
                        "galaxy": null, "years": 2.0, "tick": 1000,
                },
                "children": [
                        {
                                "port": 8799, "pid": 4242,
                                "params": {"seed": 99, "galaxy_seed": 4242,
                                        "galaxy_stars": 24, "bots": 3,
                                        "tps": 20.0},
                                "spawned_at": "2026-12-19T00:00:00",
                                "alive": true, "years": 0.5, "tick": 50,
                        },
                ],
        }, true)
        await _frames(2)
        var old_peer = main.peer
        var switch_btn: Button = null
        for row_c in menu.list_v.get_children():
                if row_c is HBoxContainer:
                        for rc in row_c.get_children():
                                if rc is Button and not rc.disabled \
                                                and int(rc.get_meta("port", -1)) == 8799:
                                        switch_btn = rc
        if switch_btn != null:
                switch_btn.emit_signal("pressed")
                await _frames(3)
        if main.ws_url == "ws://127.0.0.1:8799/ws" and main.peer != null \
                        and main.peer != old_peer and main.ships.is_empty():
                ok("switch swaps the active peer and resets the client",
                        main.ws_url)
        else:
                bad("switch swaps the active peer and resets the client",
                        "ws=%s peer_swapped=%s ships=%d" % [main.ws_url,
                        str(main.peer != old_peer), main.ships.size()])
        # A re-fed universe_info = the new gateway's world arriving: the menu
        # confirms the switch and the client rebuilds the universe cleanly.
        # N39-A (hermeticity): the menu's PERIODIC list refresh fires real
        # HTTP at the primary gateway; in a gateway-less harness environment
        # its honest failure line («Первичный шлюз не дал список (HTTP 0)»,
        # LESSONS §8 -- the interface must speak) can land inside this
        # window and overwrite the stateful switch confirmation -- a timing
        # race the assertion must not depend on. The switch itself has its
        # OWN pin right above; the load-bearing fact here is the REBUILD,
        # so the status passes when it carries either the confirmation or
        # the environmental notice.
        _feed("universe_info")
        await _frames(5)
        _feed("space_snapshot")
        await _frames(5)
        var refeed_status := str(menu.status_l.text)
        var refeed_confirmed: bool = refeed_status.find("8799") >= 0 \
                        or refeed_status.find("Первичный шлюз") >= 0
        if refeed_confirmed \
                        and main.stars.size() >= 1 and main.ships.size() >= 1:
                ok("re-fed universe_info rebuilds after the switch",
                        "stars=%d ships=%d status=%.30s" % [
                        main.stars.size(),
                        main.ships.size(), refeed_status])
        else:
                bad("re-fed universe_info rebuilds after the switch",
                    "status=%s stars=%d ships=%d" % [refeed_status,
                    main.stars.size(), main.ships.size()])
        # Esc chain: the FIRST Esc closes only the menu, the second the
        # summary (the existing branch); pressed through _unhandled_input.
        var esc_ev := InputEventKey.new()
        esc_ev.keycode = KEY_ESCAPE
        esc_ev.pressed = true
        main.call("_unhandled_input", esc_ev)
        await _frames(2)
        var menu_closed: bool = not menu.is_open() and main.summary_open
        main.call("_unhandled_input", esc_ev)
        await _frames(2)
        if menu_closed and not main.summary_open:
                ok("Esc closes the sim menu first, the summary second")
        else:
                bad("Esc closes the sim menu first, the summary second",
                        "menu_closed=%s summary=%s" % [str(menu_closed),
                        str(main.summary_open)])
        # HERMETIC (night 24) restore: the switch pin left a REAL peer trying
        # the dead :8799 -- park the websocket branch again for the soak.
        main.peer = null
        main.ws_url = main.WS_URL
        menu._switch_pending_port = 0
        await _frames(2)
        # 9e) N27-B (night 27, TZ-UNIVERSE-REALISM §7 row 7 + the dead N26
        # planets pins): the per-body planetology paths. Fixtures (appended
        # at the END of the JSON):
        #   universe_info_planetology -- the universe deep copy with the N26
        #       additive keys baked in (sol-p1 venusian: thick 92-bar CO2,
        #       episodic, cream tint; sol-p2 martian: thin 0.0064-bar CO2,
        #       ancient, rust tint; alpha-cen-p1 airless mercury-like);
        #   region_info_palette -- sol-p1's section WITH the body's own 5
        #       survey stops + a thick atmosphere (the per-body sky branch);
        #   region_info_legacy_sky -- the same section WITHOUT the palette
        #       key (the byte-identical legacy sky branch).
        # (a) The system-view ball paints by the PUBLISHED body tint.
        _feed("universe_info_planetology")
        await _frames(10)
        var ball_tint: Color = main.call("planet_ball_color", "sol-p1")
        var want_tint := Color("#d5c59f")  # geochem.body_tint(VENUS_CHEMISTRY)
        if ball_tint == want_tint:
                ok("system ball paints by the published body tint",
                        "albedo %s" % want_tint.to_html(false))
        else:
                bad("system ball paints by the published body tint",
                        "got %s want %s" % [ball_tint.to_html(false),
                        want_tint.to_html(false)])
        # (c) The planet HUD planetology lines: composition + pressure
        # (the _fmt_sig3 band) + geology, additive-key driven. The click's
        # selection state is set directly (the click path needs a screen
        # position; the HUD reads all_planets either way).
        main.selected_planet = "sol-p1"
        _feed("space_snapshot")
        await _frames(5)
        var hud_venus: String = main.hud_info.text
        var hud_v_ok := hud_venus.find(
                "атмосфера: плотная — 96.5% CO2, 3.5% N2 (облака серной к-ты) · 92.0 бар") >= 0 \
                        and hud_venus.find("геология: эпизодический вулканизм") >= 0
        main.selected_planet = "sol-p2"
        _feed("space_snapshot")
        await _frames(5)
        var hud_mars: String = main.hud_info.text
        var hud_m_ok := hud_mars.find(
                "атмосфера: тонкая — 95.1% CO2, 2.6% N2, 1.9% Ar · 0.0064 бар") >= 0 \
                        and hud_mars.find("геология: древняя кора") >= 0
        if hud_v_ok and hud_m_ok:
                ok("planet HUD renders composition, pressure and geology",
                        "venusian 92.0 бар + martian 0.0064 бар lines")
        else:
                bad("planet HUD renders composition, pressure and geology",
                        "venus=%s mars=%s" % [str(hud_v_ok), str(hud_m_ok)])
        # The pressure formatter's banded output (the N27 %.3g crash fix):
        # three significant digits, the honest "0" for an exact zero.
        if main.call("_fmt_sig3", 92.0) == "92.0" \
                        and main.call("_fmt_sig3", 0.00612) == "0.0061" \
                        and main.call("_fmt_sig3", 1.75) == "1.75" \
                        and main.call("_fmt_sig3", 0.0) == "0":
                ok("fmt_sig3 banded output",
                        "92.0 / 0.0061 / 1.75 / 0")
        else:
                bad("fmt_sig3 banded output",
                        "%s / %s / %s / %s" % [main.call("_fmt_sig3", 92.0),
                        main.call("_fmt_sig3", 0.00612),
                        main.call("_fmt_sig3", 1.75),
                        main.call("_fmt_sig3", 0.0)])
        # (b) A payload WITHOUT the additive keys keeps the legacy
        # temperature-bin ball AND prints no planetology lines.
        _feed("universe_info")
        await _frames(10)
        var ball_legacy: Color = main.call("planet_ball_color", "sol-p1")
        if ball_legacy == Color(0.92, 0.45, 0.22):
                ok("legacy payload keeps the temperature-bin ball",
                        "sol-p1 308°C -> the hot bin")
        else:
                bad("legacy payload keeps the temperature-bin ball",
                        "got %s" % ball_legacy.to_html(false))
        main.selected_planet = "sol-p1"
        _feed("space_snapshot")
        await _frames(5)
        var hud_legacy: String = main.hud_info.text
        if hud_legacy.find("атмосфера:") < 0 and hud_legacy.find("геология:") < 0:
                ok("legacy payload prints no planetology lines")
        else:
                bad("legacy payload prints no planetology lines",
                        "the additive-key HUD lines leaked into the legacy path")
        # (d) + the §7-row-7 sky: the region payload's own palette drives
        # the section colours AND the sky gradient. Noon is pinned
        # (last_sun_flux = 1.0) so the derived pair shows unblended by the
        # day/night machinery.
        main.last_sun_flux = 1.0
        _feed("region_info_palette")
        await _frames(15)
        var pal: Array = main.region_pal
        if pal.size() == 7 and pal[2] == Color("#ac9883") \
                        and pal[4] == Color("#5b4e44") \
                        and pal[6] == Color("#e0e8f3"):
                ok("region palette stops drive the section colours",
                        "the body's own stops at [2..6]")
        else:
                bad("region palette stops drive the section colours",
                        "size=%d" % pal.size())
        # Sky: horizon = mean of the two WARMEST stops (plains+hills),
        # zenith = mean of the two COOLEST (ice+cliff) -- the documented
        # formula of main.gd _body_sky_pair, recomputed the SAME way here
        # so a drift in either the selection or the mix fails the pin.
        var want_hor: Color = Color("#ac9883").lerp(Color("#7b6d5f"), 0.5)
        var want_zen: Color = Color("#e0e8f3").lerp(Color("#2a2726"), 0.5)
        if main.sky_mat != null \
                        and main.sky_mat.sky_horizon_color.is_equal_approx(want_hor) \
                        and main.sky_mat.sky_top_color.is_equal_approx(want_zen):
                ok("the 3D-section sky derives from the body's own palette",
                        "zenith %s horizon %s" % [want_zen.to_html(false),
                        want_hor.to_html(false)])
        else:
                bad("the 3D-section sky derives from the body's own palette",
                        "top=%s hor=%s" % [
                        main.sky_mat.sky_top_color.to_html(false) if main.sky_mat != null else "none",
                        main.sky_mat.sky_horizon_color.to_html(false) if main.sky_mat != null else "none"])
        # The ABSENT-palette branch: the byte-identical legacy sky (the
        # fixed hot-landscape pair) + the landscape-mirror section fallback.
        _feed("region_info_legacy_sky")
        await _frames(15)
        var lpal: Array = main.region_pal
        var lsec_ok: bool = lpal.size() == 7 \
                        and lpal[2] == Color(0.76, 0.60, 0.42) \
                        and lpal[6] == Color(0.85, 0.88, 0.92)
        if lsec_ok:
                ok("no-palette payload falls back to the landscape mirror")
        else:
                bad("no-palette payload falls back to the landscape mirror",
                        "size=%d" % lpal.size())
        var lsky_ok: bool = main.sky_mat != null \
                        and main.sky_mat.sky_top_color.is_equal_approx(Color(0.42, 0.24, 0.12)) \
                        and main.sky_mat.sky_horizon_color.is_equal_approx(Color(0.88, 0.55, 0.28))
        if lsky_ok:
                ok("no-palette payload keeps the byte-identical legacy sky",
                        "hot pair (0.42, 0.24, 0.12)/(0.88, 0.55, 0.28)")
        else:
                bad("no-palette payload keeps the byte-identical legacy sky",
                        "top=%s hor=%s" % [
                        main.sky_mat.sky_top_color.to_html(false) if main.sky_mat != null else "none",
                        main.sky_mat.sky_horizon_color.to_html(false) if main.sky_mat != null else "none"])

        # 9e) N27-D (night 27, leftovers 8 + 6, ONE BLOCK): the process
        # menu's PAUSE pin and the events_history tape-seed pins. The
        # peer-switch reset above cleared the live tape, so the feeds here
        # start from an empty _event_log exactly like a console that just
        # joined a run: (a) the paused snapshot must render the ПАУЗА
        # state with the honest pace lines; (b) a snapshot WITH the
        # additive `events_history` key must seed the tape with the run's
        # past (the gateway's 128-event ring), deduping the row the live
        # sim_event stream already delivered; (c) a re-feed of the history
        # key must NOT duplicate anything (identity+tick dedupe); (d) the
        # plain space_snapshot (key ABSENT) must leave the seeded tape
        # byte-identical -- the old-gateway behavior. refresh() is driven
        # explicitly: the menu's own 2 Hz repaint is not frame-deterministic
        # in a headless sprint.
        _feed("space_snapshot_paused")
        await _frames(5)
        main.call("_on_process_menu_btn")
        await _frames(3)
        if main.process_menu.open:
                ok("process menu opens for the pause scenario")
        else:
                bad("process menu opens for the pause scenario")
        var pm_pace2: String = main.process_menu.pace_label.text
        if pm_pace2.find("ПАУЗА") >= 0 and pm_pace2.find("честно:") >= 0 \
                        and pm_pace2.find("шлюз:") >= 0 \
                        and pm_pace2.find("идёт") < 0:
                ok("paused run renders ПАУЗА with honest pace lines",
                                pm_pace2.substr(0, 90))
        else:
                bad("paused run renders ПАУЗА with honest pace lines",
                                pm_pace2.substr(0, 120))
        _feed("sim_event")
        await _frames(3)
        _feed("space_snapshot_history")
        await _frames(3)
        main.process_menu.refresh()
        await _frames(2)
        var pm_ev2: String = main.process_menu.events_label.text
        var tape_n: int = main._event_log.size()
        var n_arrived: int = pm_ev2.count("ARRIVED")
        if tape_n == 3 and pm_ev2.find("SHIP_SPAWNED") >= 0 \
                        and pm_ev2.find("SHIP_DEPARTED") >= 0 \
                        and n_arrived == 1 \
                        and pm_ev2.find("ARRIVED") < pm_ev2.find("SHIP_DEPARTED"):
                ok("events_history seeds the tape with the run's past",
                                "%d rows, %d ARRIVED (newest on top)" % [
                                                tape_n, n_arrived])
        else:
                bad("events_history seeds the tape with the run's past",
                                "rows=%d arrived=%d spawned=%d departed=%d" % [
                                                tape_n, n_arrived,
                                                pm_ev2.find("SHIP_SPAWNED"),
                                                pm_ev2.find("SHIP_DEPARTED")])
        _feed("space_snapshot_history")
        await _frames(3)
        main.process_menu.refresh()
        await _frames(2)
        if main._event_log.size() == 3 \
                        and main.process_menu.events_label.text.count("ARRIVED") == 1:
                ok("history re-feed dedupes by identity+tick",
                                "log stays %d rows" % main._event_log.size())
        else:
                bad("history re-feed dedupes by identity+tick",
                                "log=%d rows" % main._event_log.size())
        _feed("space_snapshot")
        await _frames(3)
        main.process_menu.refresh()
        await _frames(2)
        if main._event_log.size() == 3 \
                        and main.process_menu.events_label.text.find("SHIP_SPAWNED") >= 0:
                ok("snapshot without events_history leaves the tape unchanged",
                                "log stays %d rows" % main._event_log.size())
        else:
                bad("snapshot without events_history leaves the tape unchanged",
                                "log=%d rows" % main._event_log.size())
        main.call("_on_process_menu_close")
        await _frames(2)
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
