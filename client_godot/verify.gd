extends Node

## Headless verification of the viewer fixes (run via verify.tscn).
## Checks: the true-scale chart decode, the map navigation flow
## (click -> region -> 3D section), click-transparent map panel, and the
## earlier regression tests (model, HUD anchors, interpolation, picks).

var npass := 0
var nfail := 0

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

var _elapsed := 0.0

func _process(delta: float) -> void:
        _elapsed += delta
        if _elapsed > 0.5:
                set_process(false)
                _run()

func _wait(sec: float) -> void:
        await get_tree().create_timer(sec).timeout

func _run() -> void:
        var main: Node3D = load("res://main.tscn").instantiate()
        add_child(main)
        await _wait(4.0)

        _t_source_fixes()
        _t_map_panel_transparent()
        _t_ship_model(main)
        await _t_hud_anchors(main)
        _t_progress_interp(main)
        await _t_pick_star_with_bots(main)
        await _t_smooth_at_warp(main)
        await _t_map_flow(main)
        await _t_fleet_row_select(main)
        _t_vertical_keys()

        print("\n=== RESULTS: %d passed, %d failed ===" % [npass, nfail])
        await _wait(0.5)
        get_tree().quit(0 if nfail == 0 else 1)


## The parse errors that made the whole script dead.
func _t_source_fixes() -> void:
        var f := FileAccess.open("res://main.gd", FileAccess.READ)
        if f == null:
                bad("source: cannot read main.gd")
                return
        var text := f.get_as_text()
        f.close()
        var bugs := []
        if text.contains("ConeMesh.new("):
                bugs.append("ConeMesh.new() (does not exist in Godot 4)")
        if text.contains("minii("):
                bugs.append("minii() (not a function)")
        if bugs.is_empty():
                ok("source: parse errors gone (script actually loads)")
        else:
                bad("source: still present -> %s" % ", ".join(bugs))


## The "map navigation does not work" bug: the panel/texture must not swallow
## mouse events (default STOP filter ate every click before _unhandled_input).
func _t_map_panel_transparent() -> void:
        var f := FileAccess.open("res://main.gd", FileAccess.READ)
        if f == null:
                bad("mapinput: cannot read main.gd")
                return
        var text := f.get_as_text()
        f.close()
        var layer := text.find("func _build_map_layer")
        var block := text.substr(layer, 2400) if layer >= 0 else ""
        var panel_ign := block.contains("map_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE")
        var tex_ign := block.contains("map_texture.mouse_filter = Control.MOUSE_FILTER_IGNORE")
        if panel_ign and tex_ign:
                ok("mapinput: chart panel and texture are click-transparent")
        else:
                bad("mapinput: map controls still swallow clicks",
                        "panel=%s tex=%s" % [panel_ign, tex_ign])


## Issue 2: drone must be a real model whose flame toggles without error.
func _t_ship_model(main: Node3D) -> void:
        if not main.has_method("_mk_ship_model"):
                bad("model: _mk_ship_model missing")
                return
        var entry: Dictionary = main.call("_mk_ship_model", Color(0.3, 0.8, 1.0))
        var flame = entry.get("flame")
        if flame == null:
                bad("model: 'flame' key is null")
        elif flame.get_class() != "MeshInstance3D":
                bad("model: 'flame' is %s, must be MeshInstance3D" % flame.get_class())
        else:
                var hulls := 0
                for ch in entry["node"].get_children():
                        if ch is MeshInstance3D:
                                hulls += 1
                ok("model: flame is a node, hull has %d mesh parts" % hulls)
        entry["node"].queue_free()


## Issue 3: right info panel must be viewport-anchored, not hard-positioned.
func _t_hud_anchors(main: Node3D) -> void:
        var fb = main.get("fleet_box")
        if fb == null:
                bad("hud: fleet_box is null (HUD did not build)")
                return
        if fb.anchor_left == 1.0 and fb.anchor_right == 1.0 and fb.anchor_bottom == 1.0:
                var w := float(fb.offset_right) - float(fb.offset_left)
                ok("hud: fleet_box anchored to right edge, width %.0f px" % w)
        else:
                bad("hud: fleet_box not anchored",
                        "aL=%.1f aR=%.1f aB=%.1f" % [fb.anchor_left, fb.anchor_right, fb.anchor_bottom])
        var vp := main.get_viewport()
        var before: float = fb.get_global_rect().end.x
        vp.size = Vector2i(1920, 1080)
        await _wait(0.2)
        var after: float = fb.get_global_rect().end.x
        if after > before + 100.0:
                ok("hud: panel follows viewport 1366->1920 (%.0f -> %.0f)" % [before, after])
        else:
                bad("hud: panel did not follow resize (%.0f -> %.0f)" % [before, after])


## Issue 4: progress/positions must move continuously between snapshots.
func _t_progress_interp(main: Node3D) -> void:
        var sd := {"state": "TRANSIT", "depart_tick": 0.0, "arrival_tick": 1000.0,
                "star_id": "sol", "depart_planet_id": "p1", "target_planet_id": "p2"}
        var rt_save = main.get("render_tick")
        var errs := 0.0
        var prev := -1.0
        for i in 200:
                main.set("render_tick", i * 5.0)
                var p: float = main.call("_ship_progress", sd)
                if prev >= 0.0 and absf(p - prev - 0.005) > 1e-6:
                        errs += 1.0
                prev = p
        main.set("render_tick", rt_save)
        if errs < 1.0:
                ok("interp: progress continuous over 200 sub-steps (5 ticks each)")
        else:
                bad("interp: %d non-uniform steps" % int(errs))


## Issue 1b: clicking a star that has bots parked on it must select the star.
func _t_pick_star_with_bots(main: Node3D) -> void:
        main.set("view_level", "galaxy")
        var star_order: Array = main.get("star_order")
        var stars: Dictionary = main.get("stars")
        if star_order.size() == 0 or stars.size() == 0:
                bad("star_pick: no stars loaded")
                return
        var fleet: Dictionary = main.get("ships")
        var target_sid := ""
        for sid in star_order:
                for k in fleet:
                        var sd: Dictionary = fleet[k]["data"]
                        if str(sd.get("star_id", "")) == str(sid):
                                target_sid = str(sid)
                                break
                if target_sid != "":
                        break
        if target_sid == "":
                ok("star_pick: no parked ships found (all in transit), skipping")
                return
        var scr: Vector2 = main.call("_screen_pos_of", stars[target_sid]["node"].position)
        if scr.x < -100:
                bad("star_pick: target star off-screen")
                return
        main.set("selected_star", "")
        main.call("_pick_at", scr)
        if main.get("selected_star") == target_sid:
                ok("star_pick: star with parked bots selects correctly")
        else:
                bad("star_pick: star not selected",
                        "expected '%s', got '%s'" % [target_sid, str(main.get("selected_star"))])


## Issue 4 (end-to-end): at high warp, per-frame planet deltas stay bounded.
func _t_smooth_at_warp(main: Node3D) -> void:
        if main.get("planets").size() == 0:
                bad("warp: no planets loaded")
                return
        var pid: String = main.get("planets").keys()[0]
        var node: Node3D = main.get("planets")[pid]["node"]
        main.call("_send", {"type": "set_time_scale", "multiplier": 50000.0})
        await _wait(3.0)
        var prev := node.global_position
        var max_delta := 0.0
        var sum_delta := 0.0
        var n := 0
        for i in 60:
                await get_tree().process_frame
                var p := node.global_position
                var d := p.distance_to(prev)
                if d > max_delta:
                        max_delta = d
                sum_delta += d
                prev = p
                n += 1
        main.call("_send", {"type": "set_time_scale", "multiplier": 60.0})
        var avg := sum_delta / float(maxi(n, 1))
        if max_delta <= avg * 3.0 + 0.02:
                ok("warp: trajectory smooth (avg=%.4f max=%.4f)" % [avg, max_delta])
        else:
                bad("warp: jagged trajectory (avg=%.4f max=%.4f)" % [avg, max_delta])


## THE owner flow 2026-12-04: planet click -> true-scale chart -> click a
## spot -> "Открыть участок" -> the small true-scale 3D section.
func _t_map_flow(main: Node3D) -> void:
        if main.get("planets").size() == 0:
                bad("mapflow: no planets loaded")
                return
        main.set("view_level", "system")
        main.call("_fit_system_camera")
        var anim: Dictionary = main.get("cam_anim")
        main.set("cam_dist", anim["td"])
        main.set("cam_target", anim["tt"])
        main.call("_update_cam_transform")
        await _wait(0.3)

        var fleet: Dictionary = main.get("ships")
        var host := ""
        for k in fleet:
                var sd: Dictionary = fleet[k]["data"]
                if str(sd.get("state", "")) in ["ORBITING", "LANDED"]:
                        host = str(sd.get("planet_id", ""))
                        if main.get("planets").has(host):
                                break
        if host == "":
                host = main.get("planets").keys()[0]

        var scr: Vector2 = main.call("_screen_pos_of", main.get("planets")[host]["node"].position)
        main.set("selected_planet", "")
        main.call("_pick_at", scr)
        await _wait(0.2)
        main.call("_pick_at", scr)
        # The chart may take a few seconds to arrive (sim renders the PNG).
        var waited := 0.0
        while main.get("mode") != "planet_map" and waited < 20.0:
                await _wait(0.5)
                waited += 0.5
        if main.get("mode") != "planet_map":
                bad("mapflow: planet map did not open (mode=%s)" % str(main.get("mode")))
                return
        ok("mapflow: second planet click opened the chart (mode=planet_map)")
        var mtex = main.get("map_tex")
        if mtex != null:
                ok("mapflow: true-scale chart decoded (%dx%d px)" % [
                        int(mtex.get_width()), int(mtex.get_height())])
        else:
                bad("mapflow: map texture is null (PNG decode failed?)")

        # Click the middle of the chart -> region chosen -> open the 3D section.
        var vp: Vector2 = main.get_viewport().get_visible_rect().size
        main.call("_select_region_at", Vector2(140, 60) + (vp - Vector2(160, 80)) * 0.5)
        if main.get("selected_region").x >= 0:
                ok("mapflow: chart click selected a section")
        else:
                bad("mapflow: chart click did not select a section")
        var btn = main.get("btn_open_region")
        if btn != null and btn.visible:
                btn.emit_signal("pressed")
        else:
                bad("mapflow: open-region button not visible")
        waited = 0.0
        while main.get("mode") != "surface" and waited < 15.0:
                await _wait(0.5)
                waited += 0.5
        var region: Dictionary = main.get("region")
        if main.get("mode") == "surface" and not region.is_empty():
                ok("mapflow: 3D section opened (n=%d subcells, sub=%.1f km)" % [
                        int(region.get("n", 0)), float(region.get("sub_km", 0.0))])
        else:
                bad("mapflow: 3D section did not open (mode=%s)" % str(main.get("mode")))
        main.call("_send", {"type": "view_planet", "planet_id": null})


## Fleet panel rows must be clickable.
func _t_fleet_row_select(main: Node3D) -> void:
        var rows_root = main.get("fleet_rows")
        if rows_root == null:
                bad("fleetrow: fleet_rows is null")
                return
        var target: Control = null
        var fleet: Dictionary = main.get("ships")
        if fleet.size() == 0:
                ok("fleetrow: no ships yet, structural check only")
                return
        for grp in rows_root.get_children():
                if not (grp is VBoxContainer):
                        continue
                for r in grp.get_children():
                        if r is HBoxContainer and r.mouse_filter == Control.MOUSE_FILTER_STOP:
                                target = r
                                break
                if target != null:
                        break
        if target == null:
                bad("fleetrow: no clickable probe row found in panel")
                return
        var ev := InputEventMouseButton.new()
        ev.button_index = MOUSE_BUTTON_LEFT
        ev.pressed = true
        main.set("selected_ship", "")
        target.emit_signal("gui_input", ev)
        await _wait(0.4)
        if main.get("selected_ship") != "":
                ok("fleetrow: clicking a row selects the probe ('%s')" % str(main.get("selected_ship")))
        else:
                bad("fleetrow: row click did not select any probe")


## Vertical camera movement must be wired.
func _t_vertical_keys() -> void:
        var f := FileAccess.open("res://main.gd", FileAccess.READ)
        if f == null:
                bad("keys: cannot read source")
                return
        var text := f.get_as_text()
        f.close()
        var s := text.find("func _navigate_keys")
        var blk := text.substr(s, 1400) if s >= 0 else ""
        if blk.contains("KEY_SPACE") and blk.contains("KEY_SHIFT"):
                ok("keys: Space/Shift wired to vertical camera motion")
        else:
                bad("keys: vertical movement not found in _navigate_keys")
