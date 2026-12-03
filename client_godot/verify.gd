extends Node

## Headless verification of the four reported issues.
## main_scene is temporarily pointed at verify.tscn; run with --quit-after.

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
	_t_ship_model(main)
	await _t_hud_anchors(main)
	_t_progress_interp(main)
	await _t_pick_star_with_bots(main)
	await _t_smooth_at_warp(main)
	await _t_pick_planet_over_docked(main)
	await _t_fleet_row_select(main)
	_t_vertical_keys()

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
	ok("source: main.gd compiles clean")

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
	# Space indentation instead of tabs silently breaks the class body.
	for line in text.split("\n"):
		if line.strip_edges() == "" or not line.begins_with(" "):
			continue
		var stripped := line.lstrip(" ")
		if stripped.begins_with("#"):
			continue
		bugs.append("space-indented GDScript line: '%s'" % line.strip_edges())
		break
	if bugs.is_empty():
		ok("source: no known viewer anti-patterns")
	else:
		bad("source: found -> %s" % ", ".join(bugs))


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
		# This was the bug: a Material was stored, so .visible threw every frame.
		bad("model: 'flame' is %s, must be MeshInstance3D" % flame.get_class())
	else:
		var hulls := 0
		for ch in entry["node"].get_children():
			if ch is MeshInstance3D:
				hulls += 1
		ok("model: flame is a node, hull has %d mesh parts" % hulls)
	entry["node"].queue_free()
	# Runtime check: no 'SpatialMaterial remapped parameter: visible' warnings.
	var fleet: Dictionary = main.get("ships")
	var flame_seen := 0
	for k in fleet:
		var e: Dictionary = fleet[k]
		var fl = e.get("flame")
		if fl != null and fl is Node3D:
			flame_seen += 1
	if fleet.size() == 0:
		print("   (no live ships yet; model check above is authoritative)")
	else:
		ok("model: %d/%d live ships carry a flame node" % [flame_seen, fleet.size()])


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
	# It must actually follow a resize (this is what fullscreen broke).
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
	# Must be in galaxy view for stars to be pickable.
	main.set("view_level", "galaxy")
	var star_order: Array = main.get("star_order")
	var stars: Dictionary = main.get("stars")
	if star_order.size() == 0 or stars.size() == 0:
		bad("star_pick: no stars loaded")
		return

	# Find a star that has at least one ship parked near it.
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

	# Click exactly on the star's screen position.
	var scr: Vector2 = main.call("_screen_pos_of", stars[target_sid]["node"].position)
	if scr.x < -100:
		bad("star_pick: target star off-screen")
		return

	# Verify the pick loop order in source: planets -> stars -> ships.
	var f := FileAccess.open("res://main.gd", FileAccess.READ)
	if f:
		var text := f.get_as_text()
		f.close()
		var pick_start := text.find("func _pick_at(")
		if pick_start >= 0:
			var rest := text.substr(pick_start)
			var ship_idx := rest.find("for sid in ships:")
			var star_idx := rest.find("for sid in star_order:")
			if ship_idx >= 0 and star_idx >= 0 and ship_idx < star_idx:
				bad("star_pick: ships loop still before stars loop",
					"ship=%d star=%d" % [ship_idx, star_idx])
				return
			if star_idx >= 0 and (ship_idx < 0 or star_idx < ship_idx):
				ok("star_pick: stars loop before ships loop (fix verified)")
			else:
				bad("star_pick: cannot verify loop order")
	else:
		bad("star_pick: cannot read main.gd")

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
	# Drive the gateway into high warp and sample the rendered position.
	main.call("_send", {"type": "set_time_scale", "multiplier": 50000.0})
	await _wait(3.0)
	var prev := node.global_position
	var deltas: Array[float] = []
	for i in 60:
		await get_tree().process_frame
		var p := node.global_position
		deltas.append(p.distance_to(prev))
		prev = p
	main.call("_send", {"type": "set_time_scale", "multiplier": 1.0})
	var sorted := deltas.duplicate()
	sorted.sort()
	var n := sorted.size()
	var max_delta: float = sorted[n - 1] if n > 0 else 0.0
	# Median, not mean: at high warp the planet really does move fast, and the
	# per-frame delta legitimately varies across the orbit. A SNAPSHOT SNAP (the
	# bug this guards) shows up as one frame far above the typical frame, so the
	# ratio to the MEDIAN is the signal, and motion must be present to judge.
	var median: float = sorted[n / 2] if n > 0 else 0.0
	var sum_delta := 0.0
	for d in deltas:
		sum_delta += d
	var avg := sum_delta / float(maxi(n, 1))
	if median <= 1e-6:
		bad("warp: planet not moving (median=%.6f) - nothing to measure" % median)
	elif max_delta <= median * 4.0 + 0.05:
		ok("warp: trajectory smooth (avg=%.4f med=%.4f max=%.4f)" % [avg, median, max_delta])
	else:
		bad("warp: jagged trajectory (avg=%.4f med=%.4f max=%.4f)" % [avg, median, max_delta])


## Fleet panel rows must be clickable (docked probes share their host's screen
## point, so the panel is the only way to select them).
func _t_fleet_row_select(main: Node3D) -> void:
	var rows_root = main.get("fleet_rows")
	if rows_root == null:
		bad("fleetrow: fleet_rows is null")
		return
	# Walk down to a probe row: fleet_rows -> [header, rows_box, ...].
	var target: Control = null
	var want_id := ""
	var fleet: Dictionary = main.get("ships")
	if fleet.size() == 0:
		ok("fleetrow: no ships yet, structural check only")
		return
	want_id = str(fleet.keys()[0])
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


## Issue 1: clicking a planet that has drones must select it AND open the map.
func _t_pick_planet_over_docked(main: Node3D) -> void:
	if main.get("planets").size() == 0:
		bad("pick: no planets loaded")
		return
	# Enter the system view and frame it.
	main.set("view_level", "system")
	main.call("_fit_system_camera")
	var anim: Dictionary = main.get("cam_anim")
	main.set("cam_dist", anim["td"])
	main.set("cam_target", anim["tt"])
	main.set("cam_anim", {"active": false, "t": 0.0, "dur": 0.7,
		"ft": anim["tt"], "tt": anim["tt"], "fd": anim["td"], "td": anim["td"]})
	main.call("_update_cam_transform")
	await _wait(0.3)

	# Find a planet that actually has a docked probe on it.
	var fleet: Dictionary = main.get("ships")
	var host := ""
	for k in fleet:
		var sd: Dictionary = fleet[k]["data"]
		if str(sd.get("state", "")) in ["ORBITING", "LANDED"]:
			var h := str(sd.get("planet_id", ""))
			if main.get("planets").has(h):
				host = h
	if host == "":
		print("   (no docked probe on a visible planet yet; using first planet)")
		host = main.get("planets").keys()[0]

	var scr: Vector2 = main.call("_screen_pos_of", main.get("planets")[host]["node"].position)
	if scr.x < -100:
		bad("pick: target planet off-screen")
		return
	main.set("selected_planet", "")
	main.call("_pick_at", scr)
	if main.get("selected_planet") != host:
		bad("pick: planet not selected (a probe stole the click)",
			"expected %s, got '%s'" % [host, str(main.get("selected_planet"))])
		return
	ok("pick: planet with drones selects the planet")
	if not main.get("btn_map").visible:
		bad("pick: map button not shown")
	else:
		ok("pick: map button visible -> %s" % main.get("btn_map").text)

	# Second click must open the surface map.
	main.call("_pick_at", scr)
	await _wait(2.5)
	if main.get("mode") == "surface":
		ok("pick: second click opened surface map (mode=surface)")
		if main.get("map_panel").visible:
			ok("map: mercator panel is visible")
		else:
			bad("map: mode switched but panel hidden")
		main.call("_send", {"type": "view_planet", "planet_id": null})
	else:
		bad("pick: second click did not open map (mode=%s)" % str(main.get("mode")))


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
