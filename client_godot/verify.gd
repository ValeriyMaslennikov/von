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
        _t_plan_arc(main)
        await _t_pick_star_with_bots(main)
        await _t_smooth_at_warp(main)
        await _t_map_flow(main)
        await _t_section_look(main)
        await _t_horizon_and_gates(main)
        await _t_esc_and_section(main)
        await _t_fleet_row_select(main)
        _t_vertical_keys()

        # Leave the SHARED gateway in a live state for the next harness:
        # the key test synthesised SPACE (the client's pause hotkey) and the
        # warp check changed the multiplier — an E2E run right after this
        # would find a paused, slowed sim and time out.
        main.call("_send", {"type": "resume"})
        main.call("_send", {"type": "set_time_scale", "multiplier": 60.0})

        print("\n=== RESULTS: %d passed, %d failed ===" % [npass, nfail])
        await _wait(0.5)
        get_tree().quit(0 if nfail == 0 else 1)


## The parse/compile gate: ONE parse error makes the whole main.gd dead and the
## viewer silently runs the previous build, so this must be checked generically.
func _t_source_fixes() -> void:
        var f := FileAccess.open("res://main.gd", FileAccess.READ)
        if f == null:
                bad("source: cannot read main.gd")
                return
        var text := f.get_as_text()
        f.close()
        # Compile an ISOLATED copy: reloading the live resource would disturb the
        # main.tscn instance that is already running in this harness.
        var probe := GDScript.new()
        probe.source_code = text
        var err := probe.reload()
        if err != OK:
                bad("source: main.gd does not compile (%s)" % error_string(err))
                return
        var bugs := []
        # Only actual usage counts; the fix left an explanatory comment naming it.
        if text.contains("ConeMesh.new("):
                bugs.append("ConeMesh.new() (does not exist in Godot 4)")
        if text.contains("minii("):
                bugs.append("minii() (not a function)")
        # _mk_label() already parents the label: wrapping it in add_child() throws
        # "Can't add child, already has a parent" at runtime (HUD never builds).
        if text.contains("add_child(_mk_label("):
                bugs.append("add_child(_mk_label(...)) double-parenting")
        # Mixed indentation (tabs in a space-indented file) silently breaks the
        # class body. Detect by looking for any tab-indented non-blank line.
        var tab_lines := 0
        var space_lines := 0
        for line in text.split("\n"):
                if line.strip_edges() == "":
                        continue
                if line.begins_with("\t"):
                        tab_lines += 1
                elif line.begins_with(" "):
                        space_lines += 1
        if tab_lines > 0 and space_lines > 0:
                bugs.append("mixed tab+space indentation (%d tab, %d space lines)" % [tab_lines, space_lines])
        if bugs.is_empty():
                ok("source: no known viewer anti-patterns")
        else:
                bad("source: found -> %s" % ", ".join(bugs))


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


## PHASE 4 night slice (owner 2026-12-09: "траектория, по которой
## планируется лететь, все еще прямая"): the intra-system PLAN must be the
## Hohmann arc the ship rides, not a straight chord. Borrow one live ship
## entry (restored after), aim it at two REAL planets of one star, draw the
## plans and read the immediate mesh back: the arc must carry the full
## sample count and bulge off the chord like a half-revolution ellipse.
func _t_plan_arc(main: Node3D) -> void:
        main.set("view_level", "system")
        var fleet: Dictionary = main.get("ships")
        var all_planets: Dictionary = main.get("all_planets")
        if fleet.size() == 0 or all_planets.size() < 2:
                ok("plan_arc: no ships/planets loaded yet, skipping")
                return
        var pa := {}
        var pb := {}
        var star_id := ""
        var ids := all_planets.keys()
        for i in ids.size():
                var p1: Dictionary = all_planets[ids[i]]
                var s1 := str(p1.get("star_id", ""))
                for j in range(i + 1, ids.size()):
                        var p2: Dictionary = all_planets[ids[j]]
                        if str(p2.get("star_id", "")) == s1:
                                pa = p1
                                pb = p2
                                star_id = s1
                                break
                if not pa.is_empty():
                        break
        if pa.is_empty():
                ok("plan_arc: no two planets share a star, skipping")
                return
        var borrowed_sid: String = str(fleet.keys()[0])
        var entry: Dictionary = fleet[borrowed_sid]
        var saved: Dictionary = entry["data"]
        var tick: float = main.get("_space_anim_tick")
        entry["data"] = {"state": "TRANSIT", "star_id": star_id,
                "depart_planet_id": str(pa["id"]), "target_planet_id": str(pb["id"]),
                "depart_tick": tick - 10.0, "arrival_tick": tick + 1000.0,
                "in_window_wait": false, "progress": 0.0}
        main.call("_draw_plans")
        entry["data"] = saved
        var pm = main.get("plans_mesh")
        var mesh: Mesh = pm.mesh
        if mesh == null or mesh.get_surface_count() == 0:
                bad("plan_arc: plan mesh empty")
                return
        var arr := mesh.surface_get_arrays(0)
        var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
        if verts.size() < 8:
                bad("plan_arc: plan has %d vertices (a chord would have 2)" % verts.size())
                return
        var p0 := verts[0]
        var pn := verts[verts.size() - 1]
        var chord := pn - p0
        var L := chord.length()
        var maxdev := 0.0
        for i in range(1, verts.size() - 1):
                var t: float = (verts[i] - p0).dot(chord) / maxf(L * L, 1e-9)
                var proj := p0 + chord * t
                maxdev = maxf(maxdev, (verts[i] - proj).length())
        var rel := maxdev / maxf(L, 1e-9)
        if rel < 0.01:
                bad("plan_arc: arc bulge %.2f%% of chord (want > 1%%: an ellipse" % (100.0 * rel))
                return
        ok("plan_arc: plan is the Hohmann arc (%d vertices, bulge %.0f%% of chord)" % [
                verts.size(), 100.0 * rel])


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
        # Settle: the warp snapshot can lag behind the request on a loaded machine.
        # Sampling before the planet actually moves yields median=0 and a bogus
        # verdict, so wait for real motion first (was a known order-dependent flake).
        var settled := false
        for i in 60:
                await get_tree().process_frame
                var p := node.global_position
                if p.distance_to(prev) > 1e-3:
                        settled = true
                        prev = p
                        break
                prev = p
        if not settled:
                main.call("_send", {"type": "set_time_scale", "multiplier": 60.0})
                bad("warp: planet never started moving within 60 frames of warp")
                return
        var deltas: Array[float] = []
        for i in 120:
                await get_tree().process_frame
                var p := node.global_position
                deltas.append(p.distance_to(prev))
                prev = p
        main.call("_send", {"type": "set_time_scale", "multiplier": 60.0})
        var sorted := deltas.duplicate()
        sorted.sort()
        var n := sorted.size()
        var max_delta: float = sorted[n - 1] if n > 0 else 0.0
        # Median, not mean: at high warp the planet really does move fast, and the
        # per-frame delta legitimately varies across the orbit. A SNAPSHOT SNAP
        # (the bug this guards) shows up as one frame far above the typical frame,
        # so the ratio to the MEDIAN is the signal, and motion must be present.
        var median: float = sorted[n / 2] if n > 0 else 0.0
        var sum_delta := 0.0
        for d in deltas:
                sum_delta += d
        var avg := sum_delta / float(maxi(n, 1))
        if median <= 1e-6:
                bad("warp: planet not moving (median=%.6f, avg=%.4f)" % [median, avg])
                return
        if max_delta <= median * 4.0 + 0.05:
                ok("warp: trajectory smooth (avg=%.4f p90max=%.4f)" % [avg, max_delta])
        else:
                bad("warp: jagged trajectory (avg=%.4f p90max=%.4f)" % [avg, max_delta])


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
        # Early in the sim the planets cluster near the star: one pair of
        # clicks can straddle two bodies (first selects A, second switches
        # the selection to B — view_planet never fires). Retry the
        # double-click on the host's refreshed screen position. Waits are
        # frame-paced: under llvmpipe one frame is ~0.5 s, so two clicks
        # 0.2 s apart coalesced into one and the flow flaked (sandbox log
        # 2026-12-08); 0.45 s keeps the clicks in distinct frames.
        var waited := 0.0
        var attempts := 0
        while main.get("mode") != "planet_map" and waited < 30.0 and attempts < 10:
                scr = main.call("_screen_pos_of", main.get("planets")[host]["node"].position)
                main.call("_pick_at", scr)
                await _wait(0.45)
                main.call("_pick_at", scr)
                attempts += 1
                waited += 0.45
                var inner := 0.0
                while main.get("mode") != "planet_map" and inner < 1.5:
                        await _wait(0.2)
                        inner += 0.2
                        waited += 0.2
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

        # Click the chart through the client's OWN mapping (texture, zoom,
        # offset, merc rows) at the landing-site cell — a hardcoded screen
        # point raced the chart fit and could land outside the image.
        var mtex2 = main.get("map_tex")
        var zoom2: float = main.get("map_zoom")
        var off2: Vector2 = main.get("map_offset")
        var rows2: Array = main.get("merc_row_y")
        var lsi: Vector2i = main.get("landing_site")
        var lon_l := (float(lsi.x) + 0.5) / 256.0 * 360.0 - 180.0
        var chart_pt := Vector2(352, 60) + off2 + Vector2(
                (lon_l + 180.0) / 360.0 * float(mtex2.get_width()) * zoom2,
                float(rows2[lsi.y]) * zoom2,
        )
        main.call("_select_region_at", chart_pt)
        if main.get("selected_region").x >= 0:
                ok("mapflow: chart click selected a section")
        else:
                bad("mapflow: chart click did not select a section")
        var btn = main.get("btn_open_region")
        if btn != null and btn.visible and not btn.disabled:
                ok("mapflow: open-region button is visible and enabled")
        else:
                bad("mapflow: open-region button grey/invisible",
                    "visible=%s disabled=%s" % [str(btn.visible), str(btn.disabled)])
        if btn != null and btn.visible and not btn.disabled:
                btn.emit_signal("pressed")
        waited = 0.0
        while main.get("mode") != "surface" and waited < 15.0:
                await _wait(0.5)
                waited += 0.5
        var region: Dictionary = main.get("region")
        if main.get("mode") == "surface" and not region.is_empty():
                ok("mapflow: 3D section opened (n=%d subcells, sub=%.0f m, %.0f km across)" % [
                        int(region.get("n", 0)), float(region.get("sub_km", 0.0)) * 1000.0,
                        float(region.get("patch_km", 0.0))])
        else:
                bad("mapflow: 3D section did not open (mode=%s)" % str(main.get("mode")))


## The owner regressions 2026-12-04: ESC must leave the chart back to the
## system view, and the open-region button must not stay grey after the
## first section. Also: the section is a landscape (sky + fog + a smooth
## terrain mesh in metres) with a realistic rover model.
func _t_esc_and_section(main: Node3D) -> void:
        # ESC in the section -> back to the chart.
        var ev := InputEventKey.new()
        ev.keycode = KEY_ESCAPE
        ev.pressed = true
        main.call("_unhandled_input", ev)
        var waited := 0.0
        while main.get("mode") != "planet_map" and waited < 5.0:
                await _wait(0.2)
                waited += 0.2
        if main.get("mode") == "planet_map":
                ok("esc: ESC in the section returns to the chart")
        else:
                bad("esc: ESC in the section did nothing (mode=%s)" % str(main.get("mode")))
        var btn = main.get("btn_open_region")
        if btn != null and not btn.disabled:
            ok("esc: open-region button re-enabled after a section")
        else:
            bad("esc: open-region button stayed grey after a section")
        # ESC on the chart -> back to the system view.
        main.call("_unhandled_input", ev)
        waited = 0.0
        while main.get("mode") != "space" and waited < 8.0:
                await _wait(0.2)
                waited += 0.2
        if main.get("mode") == "space":
                ok("esc: ESC on the chart returns to the system view")
        else:
                bad("esc: ESC on the chart did nothing (mode=%s)" % str(main.get("mode")))


## The section must look like a landscape: atmosphere sky + haze (no black
## void), a smooth terrain mesh in true-scale metres, and a rover built
## from real parts (six wheels, mast, panel, dish) rather than a cube.
func _t_section_look(main: Node3D) -> void:
        if main.get("mode") != "surface":
                bad("look: not in the section (mode=%s)" % str(main.get("mode")))
                return
        var env = main.get("env")
        if env == null:
                bad("look: environment is null")
        elif env.background_mode == Environment.BG_SKY and env.fog_enabled:
            ok("look: atmosphere sky + horizon haze active")
        else:
            bad("look: sky/fog missing (bg=%d fog=%s)" % [
                env.background_mode, str(env.fog_enabled)])
        var tm: MeshInstance3D = main.get("terrain_mesh")
        if tm != null and tm.mesh is ArrayMesh:
            var arrays: Array = tm.mesh.surface_get_arrays(0)
            var idx: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
            if idx.size() >= 100000:
                ok("look: smooth terrain mesh (%d triangles)" % (idx.size() / 3))
            else:
                bad("look: terrain mesh too small (%d indices)" % idx.size())
        else:
            bad("look: terrain is not an ArrayMesh landscape")
        # A realistic rover: 6 wheels + mast head + panel + dish.
        main.call("_mk_unit", "verify-rover")
        var units: Dictionary = main.get("units")
        var info: Dictionary = units.get("verify-rover", {})
        var node: Node3D = info.get("node")
        if node == null:
                bad("look: rover node missing")
                return
        var wheels := 0
        var parts := 0
        for ch in node.get_children():
                if ch is MeshInstance3D:
                        parts += 1
                        if ch.mesh is CylinderMesh and ch.rotation.z != 0.0:
                                wheels += 1
        if wheels == 6 and parts >= 15:
                ok("look: realistic rover (%d parts, %d wheels)" % [parts, wheels])
        else:
                bad("look: rover not realistic (parts=%d wheels=%d)" % [parts, wheels])
        if info.get("marker") != null and info.get("label") != null:
                ok("look: far marker + label attached")
        else:
                bad("look: marker/label missing")
        node.queue_free()
        units.erase("verify-rover")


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


## Owner rule 2026-12-05 (rate-based): >1.4 days/s freezes the day/night
## strobe; >3.8 years/s freezes planets/trails/intra-system ships, while
## interstellar flights keep animating. The sim-fed horizon ring, the honest
## sky of airless bodies, the lander model and the machine auto-jump.
func _t_horizon_and_gates(main: Node3D) -> void:
        if main.get("mode") != "surface":
                bad("gates: not in the section (mode=%s)" % str(main.get("mode")))
                return
        # 1) Animation gate predicates — RATE-based, so force the measured
        # rate instead of depending on the gateway's real speed (in a slow
        # headless run the honest rate stays tiny and mult=150 never trips
        # anything). Owner 2026-12-08: the old fraction inversion is dead —
        # days/s = yps * 365; 0.01 y/s = 3.65 days/s > 1.4 -> day/night OFF.
        var m0: float = main.get("multiplier")
        var h0: float = main.get("_honest_yps")
        main.set("_honest_yps", 0.01)
        var surf_off: bool = not main.call("_surface_anim_on")
        main.set("_honest_yps", 0.0005)
        var surf_on: bool = main.call("_surface_anim_on")
        main.set("_honest_yps", 10.0)
        var orb_off: bool = not main.call("_orbit_anim_on")
        main.set("_honest_yps", h0)
        main.set("multiplier", m0)
        if surf_off and surf_on and orb_off:
                ok("gates: 0.01 л/с (3.65 сут/с) останавливает сутки, 0.0005 — нет; >3.8 л/с — орбиты")
        else:
                bad("gates: предикаты порогов не сработали (off=%s on=%s orb=%s)" % [
                        surf_off, surf_on, orb_off])
        # 2) Far ring: payload + mesh + curvature drop at the outer edge.
        var region: Dictionary = main.get("region")
        var fr: Dictionary = region.get("far_ring", {})
        if fr.is_empty():
                bad("horizon: в payload нет far_ring")
        else:
                var fm: MeshInstance3D = main.get("far_mesh")
                if fm != null and fm.mesh is ArrayMesh and fm.mesh.get_surface_count() > 0:
                        var arrs: Array = fm.mesh.surface_get_arrays(0)
                        var vs: PackedVector3Array = arrs[Mesh.ARRAY_VERTEX]
                        var r_out: float = float(fr["radii_km"][fr["radii_km"].size() - 1])
                        var dmax := 0.0
                        var drop_ok := false
                        for v in vs:
                                var dd := Vector2(v.x, v.z).length()
                                dmax = maxf(dmax, dd)
                                if dd > 300000.0 and v.y < -1000.0:
                                        drop_ok = true
                        if dmax <= r_out * 1000.0 + 1.0 and drop_ok:
                                ok("horizon: кольцо построено (%d вершин, R %.0f км, край уходит за горизонт)" % [vs.size(), dmax / 1000.0])
                        else:
                                bad("horizon: кольцо кривое (dmax=%.0f км drop=%s)" % [dmax / 1000.0, drop_ok])
                else:
                        bad("horizon: far_mesh без меша")
        # 3) Honest atmosphere model from physics (presentation payload).
        var atm := str(region.get("atmosphere", "?"))
        if atm in ["thick", "thin", ""]:
                ok("atmos: модель атмосферы пришла (%s)" % (atm if atm != "" else "airless"))
        else:
                bad("atmos: неизвестное значение '%s'" % atm)
        # 4) Deterministic star panorama + lander model.
        var pan = main.call("_make_star_panorama")
        if pan != null and pan is ImageTexture:
                ok("airless: панорама звёзд готова (%dx%d)" % [pan.get_width(), pan.get_height()])
        else:
                bad("airless: панорама не построилась")
        var dm: Node3D = main.get("drone_model")
        var parts := 0
        if dm != null:
                for ch in dm.get_children():
                        if ch is MeshInstance3D:
                                parts += 1
        if parts >= 8:
                ok("lander: модель приземлившегося дрона (%d частей)" % parts)
        else:
                bad("lander: модель дрона пуста (%d частей)" % parts)
        # 5) Goto buttons visible in the section (the rover button hides when
        # the fleet has no rovers on this planet — honest sim state).
        var bd: Button = main.get("btn_goto_drone")
        var br: Button = main.get("btn_goto_rover")
        var lu: Array = main.get("_last_units")
        var d_ok := bd != null and bd.visible
        var r_ok := br != null and (br.visible or lu.is_empty())
        if d_ok and r_ok:
                ok("goto: кнопки перехода на месте (rover visible=%s, units=%d)" % [
                        str(br != null and br.visible), lu.size()])
        else:
                bad("goto: кнопки не на месте (drone=%s rover=%s)" % [d_ok, r_ok])
        # 6) Marker click: a pad hit -> the section with the auto-approach.
        var mtex = main.get("map_tex")
        if mtex != null:
                var lsi: Vector2i = main.get("landing_site")
                var zoom: float = main.get("map_zoom")
                var off2: Vector2 = main.get("map_offset")
                var rows: Array = main.get("merc_row_y")
                var lon_l := (float(lsi.x) + 0.5) / 256.0 * 360.0 - 180.0
                var chart_pt := Vector2(352, 60) + off2 + Vector2(
                        (lon_l + 180.0) / 360.0 * float(mtex.get_width()) * zoom,
                        float(rows[lsi.y]) * zoom,
                )
                main.set("focus_machine", false)
                main.call("_select_region_at", chart_pt)
                if bool(main.get("focus_machine")) and main.get("selected_region") == lsi:
                        ok("marker: клик по точке дрона -> участок с автоподлётом")
                else:
                        bad("marker: клик по площадке не дал фокус (fm=%s reg=%s)" % [
                                str(main.get("focus_machine")), str(main.get("selected_region"))])
        else:
                ok("marker: карта недоступна в этом прогоне, пропуск")
        # 7) Owner 2026-12-08: валуны — только нейтральные скальные (по кодам
        #    рельефа); рудных камней-маркеров больше нет («ископаемые — это
        #    не дроп как в играх»). rock multimesh несёт фасеточный ArrayMesh.
        var ommi: MultiMeshInstance3D = main.get("rock_mmi")
        if ommi != null and ommi.multimesh != null \
                        and ommi.multimesh.mesh is ArrayMesh:
                var cnt: int = int(ommi.multimesh.instance_count)
                if cnt > 0:
                        ok("boulders: скальные валуны по кодам рельефа (%d шт.), без рудных маркеров" % cnt)
                else:
                        ok("boulders: меш валунов на месте (на этом участке склоны без камней)")
        else:
                bad("boulders: rock_mmi не несёт ArrayMesh валунов")
        # 8) Streaming ring: соседние патчи подгружаются вокруг секции.
        var waited8 := 0.0
        while waited8 < 10.0 and (main.get("_neighbor_nodes") as Dictionary).size() < 8:
                await get_tree().create_timer(0.5).timeout
                waited8 += 0.5
        var nn: Dictionary = main.get("_neighbor_nodes")
        if nn.size() >= 8:
                ok("stream: кольцо соседей собрано (%d патчей, ring=%d)" % [
                        nn.size(), main.get("_stream_ring")])
        else:
                bad("stream: кольцо не собралось (%d/8 за %.0f с)" % [nn.size(), waited8])
        # 9) Soft ceiling: форсируем высокий глаз — пружина возвращает под 700 м.
        var pitch0: float = main.get("cam_pitch")
        main.set("cam_pitch", 1.1)
        main.set("cam_dist", 26000.0)
        main.call("_update_cam_transform")
        var waited9 := 0.0
        var cam9: Camera3D = main.get("cam")
        var eye9 := 1e9
        while waited9 < 4.0:
                await get_tree().create_timer(0.25).timeout
                waited9 += 0.25
                var d9: float = sqrt(cam9.position.x * cam9.position.x + cam9.position.z * cam9.position.z)
                var g9: float = main.call("_patch_height_bilinear_at", cam9.position.x / 1000.0, -cam9.position.z / 1000.0)
                eye9 = cam9.position.y - g9 * 1000.0
                if eye9 < 900.0:
                        break
        main.set("cam_pitch", pitch0)
        if eye9 < 900.0:
                ok("ceiling: мягкий потолок вернул глаз под 700 м (%.0f м за %.1f с)" % [eye9, waited9])
        else:
                bad("ceiling: глаз остался высоко (%.0f м)" % eye9)
        # 10) Goto far switch: машина вне участка -> секция переключается.
        var lsi2: Vector2i = main.get("landing_site")
        var ww2: int = main.get("world_w")
        var far_cell := Vector2i((lsi2.x + 5) % ww2, clampi(lsi2.y + 6, 0, int(main.get("world_h")) - 1))
        var fake := {
                "id": "verify-far-rover", "x": far_cell.x, "y": far_cell.y,
                "alive": true, "state": "moving",
                "energy_kwh": 90.0, "battery_kwh": 120.0,
                "fuel_kg": 1000.0, "fuel_cap_kg": 24000.0,
                "cargo_kg": 0.0, "cargo_cap_kg": 12000.0, "mined_total_kg": 0.0,
        }
        main.set("_last_units", [fake])
        main.call("_on_goto_rover")
        var waited10 := 0.0
        while waited10 < 10.0:
                await get_tree().create_timer(0.5).timeout
                waited10 += 0.5
                var rg: Dictionary = main.get("region")
                if int(rg.get("cx", -1)) == far_cell.x and int(rg.get("cy", -1)) == far_cell.y:
                        break
        var rgF: Dictionary = main.get("region")
        if int(rgF.get("cx", -1)) == far_cell.x and int(rgF.get("cy", -1)) == far_cell.y:
                ok("goto far: секция переключилась на дальнюю машину (%d,%s за %.1f с)" % [far_cell.x, far_cell.y, waited10])
        else:
                bad("goto far: секция не переключилась (осталась %s,%s)" % [
                        str(rgF.get("cx", -1)), str(rgF.get("cy", -1))])
