extends Node3D
## Von Viewer — Godot 4 client (ASTRO A-T05; ADR-002).
## Two modes driven by the gateway (owner decision 16):
##   space  — 3D star map of 10 real stars; select a star, see orbits/planets,
##            command the ship (travel / deploy);
##   surface — the focused planet's map: terrain, deposits, rover (P1/P2 sim).
## Viewer + commands ONLY (invariant I-8): the client never simulates. Planet
## ephemerides are computed client-side from real Kepler params (display).

const WS_URL := "ws://127.0.0.1:8765/ws"
const HEIGHT_SCALE := 3.0
const SPEEDS := [5.0, 10.0, 20.0, 40.0]
const PICK_RADIUS_PX := 42.0

var peer: WebSocketPeer
var retry_clock := 0.0

# ---- universe data (from universe_info; display only) ----
var stars := {}        # star_id -> {node, label, data}
var planets := {}      # planet_id -> {node, label, data}
var star_order: Array = []
var selected_star := ""
var sim_tick := 0

# ---- mode ----
var mode := "space"
var ship := {}         # last ship snapshot fields
var paused := false
var tps := 10.0

# ---- surface scene data (existing P1/P2 viewer) ----
var world_size := 64
var heights: Array = []
var terrain: Array = []
var deposit_ids: Array = []
var deposit_colors: Dictionary = {}
var landing_site := Vector2i(32, 32)

# ---- nodes ----
var sun: DirectionalLight3D
var cam: Camera3D
var space_root: Node3D
var orbit_root: Node3D   # rings + planets of the selected star
var ship_node: Node3D
var ship_label: Label3D
var surface_root: Node3D
var terrain_mmi: MultiMeshInstance3D
var deposit_mmi: MultiMeshInstance3D
var base_marker: MeshInstance3D
var unit_root: Node3D
var units := {}
var wreck_root: Node3D
var wreck_nodes := {}

# ---- HUD ----
var hud_status: Label
var hud_info: Label
var hud_units: Label
var hud_hint: Label
var btn_pause: Button
var btn_speed: Button
var btn_action: Button   # context action: Deploy / Recall / Travel
var btn_extra: Button    # secondary: + Rover (surface) / disabled
var speed_idx := 1

# ---- camera ----
var cam_yaw := -0.7
var cam_pitch := 0.95
var cam_dist := 58.0
var cam_target := Vector3.ZERO
var orbiting := false
var panning := false

const SPACE_CAM := {"dist": 30.0, "pitch": 1.05, "yaw": -0.8}
const SURF_CAM := {"dist": 58.0, "pitch": 0.95, "yaw": -0.7}


func _ready() -> void:
	_build_scene()
	_connect_ws()


func _process(delta: float) -> void:
	if peer == null:
		return
	peer.poll()
	var state := peer.get_ready_state()
	if state == WebSocketPeer.STATE_OPEN:
		while peer.get_available_packet_count() > 0:
			_on_message(JSON.parse_string(peer.get_packet().get_string_from_utf8()))
		retry_clock = 0.0
		if mode == "space":
			_animate_space()
	elif state == WebSocketPeer.STATE_CLOSED:
		retry_clock += delta
		if retry_clock > 2.0:
			_connect_ws()


# ======================= scene =======================

func _build_scene() -> void:
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.012, 0.014, 0.03)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.3, 0.32, 0.42)
	env.ambient_light_energy = 0.5
	world_env.environment = env
	add_child(world_env)

	sun = DirectionalLight3D.new()
	sun.shadow_enabled = true
	sun.light_energy = 0.0
	add_child(sun)

	cam = Camera3D.new()
	add_child(cam)
	cam.make_current()

	space_root = Node3D.new()
	add_child(space_root)
	orbit_root = Node3D.new()
	space_root.add_child(orbit_root)

	surface_root = Node3D.new()
	add_child(surface_root)
	terrain_mmi = MultiMeshInstance3D.new()
	surface_root.add_child(terrain_mmi)
	deposit_mmi = MultiMeshInstance3D.new()
	surface_root.add_child(deposit_mmi)
	base_marker = MeshInstance3D.new()
	var marker_mesh := CylinderMesh.new()
	marker_mesh.top_radius = 0.9
	marker_mesh.bottom_radius = 0.9
	marker_mesh.height = 0.04
	base_marker.mesh = marker_mesh
	var marker_mat := StandardMaterial3D.new()
	marker_mat.albedo_color = Color(0.2, 0.95, 0.4)
	marker_mat.emission_enabled = true
	marker_mat.emission = Color(0.05, 0.35, 0.12)
	base_marker.material_override = marker_mat
	surface_root.add_child(base_marker)
	unit_root = Node3D.new()
	surface_root.add_child(unit_root)
	wreck_root = Node3D.new()
	surface_root.add_child(wreck_root)

	surface_root.visible = false
	_build_ship()
	_build_hud()
	_set_camera(SPACE_CAM)


func _build_ship() -> void:
	ship_node = Node3D.new()
	var mesh := MeshInstance3D.new()
	var body := BoxMesh.new()
	body.size = Vector3(0.25, 0.25, 0.6)
	mesh.mesh = body
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.25, 0.85, 1.0)
	mat.emission_enabled = true
	mat.emission = Color(0.05, 0.25, 0.4)
	mesh.material_override = mat
	ship_node.add_child(mesh)
	ship_label = Label3D.new()
	ship_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	ship_label.pixel_size = 0.02
	ship_label.modulate = Color(0.7, 0.9, 1.0)
	ship_label.position = Vector3(0, 0.5, 0)
	ship_label.text = "VNP-01"
	ship_node.add_child(ship_label)
	space_root.add_child(ship_node)


func _build_hud() -> void:
	var hud := CanvasLayer.new()
	add_child(hud)
	var box := VBoxContainer.new()
	box.position = Vector2(12, 10)
	box.add_theme_constant_override("separation", 6)
	hud.add_child(box)
	hud_status = _mk_label(box, "connecting…")
	hud_info = _mk_label(box, "")
	hud_units = _mk_label(box, "")
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	box.add_child(row)
	btn_action = _mk_button(row, "…", _on_action_btn)
	btn_extra = _mk_button(row, "+ Rover", _send_spawn)
	btn_extra.visible = false
	var row2 := HBoxContainer.new()
	row2.add_theme_constant_override("separation", 8)
	box.add_child(row2)
	btn_pause = _mk_button(row2, "Pause", _on_pause_btn)
	_mk_button(row2, "Step", _send_step)
	_mk_button(row2, "Restart", _send_restart)
	btn_speed = _mk_button(row2, "Speed 10 t/s", _cycle_speed)
	hud_hint = _mk_label(box, "wheel: zoom | RMB drag: orbit | MMB drag: pan | LMB: select")


func _mk_label(parent: Control, text: String) -> Label:
	var label := Label.new()
	label.text = text
	parent.add_child(label)
	return label


func _mk_button(parent: Control, text: String, cb: Callable) -> Button:
	var button := Button.new()
	button.text = text
	button.pressed.connect(cb)
	parent.add_child(button)
	return button


# ======================= websocket =======================

func _connect_ws() -> void:
	peer = WebSocketPeer.new()
	var err := peer.connect_to_url(WS_URL)
	if err != OK:
		hud_status.text = "gateway unreachable — start it:  start_von.bat"


func _send(cmd: Dictionary) -> void:
	if peer != null and peer.get_ready_state() == WebSocketPeer.STATE_OPEN:
		peer.send_text(JSON.stringify(cmd))


func _on_message(data: Variant) -> void:
	if data == null or not data is Dictionary:
		return
	match data.get("type", ""):
		"universe_info":
			_on_universe_info(data)
		"space_snapshot":
			_on_space_snapshot(data)
		"world_info":
			_switch_mode("surface")
			_on_world_info(data)
		"snapshot":
			_switch_mode("surface")
			_on_snapshot(data)
		"error":
			push_warning("gateway error: %s" % [str(data)])


func _switch_mode(new_mode: String) -> void:
	if new_mode == mode:
		return
	mode = new_mode
	space_root.visible = mode == "space"
	surface_root.visible = mode == "surface"
	if mode == "space":
		_set_camera(SPACE_CAM)
		sun.light_energy = 0.9
	else:
		_set_camera(SURF_CAM)


func _set_camera(preset: Dictionary) -> void:
	cam_dist = preset["dist"]
	cam_pitch = preset["pitch"]
	cam_yaw = preset["yaw"]
	cam_target = Vector3.ZERO
	_update_cam_transform()


# ======================= universe (star map) =======================

func _on_universe_info(d: Dictionary) -> void:
	for key in stars.keys():
		stars[key]["node"].queue_free()
	stars.clear()
	_all_planets.clear()
	planets.clear()
	star_order.clear()
	selected_star = ""
	for s in d["stars"]:
		var id: String = str(s["id"])
		var node := Node3D.new()
		var mesh := MeshInstance3D.new()
		var sphere := SphereMesh.new()
		var lum: float = float(s["luminosity_solar"])
		sphere.radius = 0.10 + 0.16 * sqrt(clamp(lum, 0.001, 30.0))
		sphere.height = sphere.radius * 2.0
		mesh.mesh = sphere
		var mat := StandardMaterial3D.new()
		mat.albedo_color = Color(str(s["color"]))
		mat.emission_enabled = true
		mat.emission = Color(str(s["color"])) * 1.4
		mesh.material_override = mat
		node.add_child(mesh)
		var label := Label3D.new()
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.pixel_size = 0.012
		label.modulate = Color(0.85, 0.9, 1.0)
		label.position = Vector3(0, sphere.radius + 0.25, 0)
		label.text = "%s  %s" % [str(s["name"]), str(s["spectral"])]
		node.add_child(label)
		var pos: Array = s["position"]
		node.position = Vector3(pos[0], pos[2], pos[1])  # galactic -> scene
		space_root.add_child(node)
		stars[id] = {"node": node, "label": label, "data": s}
		star_order.append(id)
	for p in d["planets"]:
		_all_planets[str(p["id"])] = p
	_select_star("sol")


func _select_star(star_id: String):
	selected_star = star_id
	if mode == "space" and stars.has(star_id):
		cam_target = stars[star_id]["node"].position
		_update_cam_transform()
	# Clear old orbits/planets.
	for child in orbit_root.get_children():
		child.queue_free()
	planets.clear()
	if star_id == "":
		return
	for p in _planets_of(star_id):
		var orbit_r: float = float(p["orbit_r"])
		# Orbit ring (display scale: AU -> map units).
		var ring := MeshInstance3D.new()
		var torus := TorusMesh.new()
		torus.inner_radius = orbit_r
		torus.outer_radius = orbit_r + 0.015
		torus.rings = 64
		torus.ring_segments = 4
		ring.mesh = torus
		ring.rotation = Vector3(PI / 2.0, 0, 0)  # torus (XY) -> orbital XZ plane
		var rmat := StandardMaterial3D.new()
		rmat.albedo_color = Color(0.55, 0.6, 0.75, 0.5)
		rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		ring.material_override = rmat
		var spos: Vector3 = stars[star_id]["node"].position
		ring.position = spos
		orbit_root.add_child(ring)
		# Planet sphere.
		var node := Node3D.new()
		var mesh := MeshInstance3D.new()
		var sphere := SphereMesh.new()
		sphere.radius = 0.06 + 0.05 * (float(p["radius_km"]) / 6000.0)
		sphere.height = sphere.radius * 2.0
		mesh.mesh = sphere
		var mat := StandardMaterial3D.new()
		var tc: float = float(p["temp_c"])
		if tc > 150.0:
			mat.albedo_color = Color(0.9, 0.45, 0.25)
		elif tc > -40.0:
			mat.albedo_color = Color(0.35, 0.65, 0.85)
		else:
			mat.albedo_color = Color(0.75, 0.82, 0.95)
		mat.emission_enabled = true
		mat.emission = mat.albedo_color * 0.35
		mesh.material_override = mat
		node.add_child(mesh)
		var label := Label3D.new()
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.pixel_size = 0.01
		label.modulate = Color(0.8, 0.85, 0.95)
		label.position = Vector3(0, sphere.radius + 0.18, 0)
		label.text = "%s   %d°C" % [str(p["name"]), int(round(tc))]
		node.add_child(label)
		orbit_root.add_child(node)
		planets[str(p["id"])] = {"node": node, "label": label, "data": p}


func _planets_of(star_id: String) -> Array:
	var out: Array = []
	for pid in _all_planets:
		if str(_all_planets[pid]["star_id"]) == star_id:
			out.append(_all_planets[pid])
	return out


var _all_planets := {}  # planet_id -> data (filled in _on_universe_info)


# ======================= space snapshots =======================

func _on_space_snapshot(d: Dictionary) -> void:
	_switch_mode("space")
	sim_tick = int(d["tick"])
	paused = bool(d.get("paused", false))
	tps = float(d.get("tps", 10.0))
	ship = d["ship"]
	btn_pause.text = "Resume" if paused else "Pause"
	_animate_space()
	_upd_space_hud(d)


func _animate_space() -> void:
	# Planets move on real Kepler ephemerides (client-side, display only).
	for pid in planets:
		var info: Dictionary = planets[pid]
		var p: Dictionary = info["data"]
		var spos: Vector3 = stars[str(p["star_id"])]["node"].position
		var period_ticks: float = float(p["period_years"]) * 525600.0
		var angle: float = float(p["phase0_rad"]) + TAU * sim_tick / period_ticks
		var r: float = float(p["orbit_r"])
		info["node"].position = Vector3(
			spos.x + r * cos(angle), spos.y, spos.z + r * sin(angle)
		)
	# Ship follows the gateway-provided position.
	if ship.has("position") and not ship["position"] == null:
		var pos: Array = ship["position"]
		ship_node.position = Vector3(pos[0], pos[2] + 0.22, pos[1])


func _upd_space_hud(d: Dictionary) -> void:
	var s: Dictionary = ship
	var state_txt: String = str(s.get("state", "?"))
	var line1 := "VNP-01  |  tick %d  (Y %.1f)  |  %s  |  %d tps" % [
		int(d["tick"]), float(d["years"]), "PAUSED" if paused else "running", int(tps)
	]
	var ship_star: String = str(s.get("star_id", ""))
	var ship_planet: String = str(s.get("planet_id", ""))
	var pname := ""
	for pid in _all_planets:
		if str(pid) == ship_planet:
			pname = str(_all_planets[pid]["name"])
	var line2 := ""
	match state_txt:
		"TRANSIT":
			var eta_years: float = (
				(float(s.get("arrival_tick", 0)) - float(d["tick"])) / 525600.0
			)
			line2 = "IN TRANSIT  %s ly @ %.0f km/s   ETA ~%.1f y" % [
				str(s.get("transit_dist_ly", 0.0)),
				float(s.get("transit_v_max_kms", 0.0)),
				eta_years,
			]
		"ORBITING":
			line2 = "ORBITING %s — %s" % [str(_star_name(ship_star)), pname]
		"LANDED":
			line2 = "LANDED on %s" % pname
	var line3 := ""
	if s.get("rover_available", true):
		line3 += "rover aboard   "
	line3 += "hold %.0f kg" % float(s.get("hold_kg", 0.0))
	hud_status.text = line1
	hud_info.text = "%s\n%s" % [line2, line3]
	if selected_star != "":
		var sel: Dictionary = stars[selected_star]["data"]
		var dist := 0.0
		if ship.has("position"):
			var spos: Vector3 = stars[ship_star]["node"].position
			dist = (Vector3(sel["position"][0], sel["position"][2], sel["position"][1]) - spos).length()
		hud_info.text += "\nselected: %s — %d planets — %s ly from ship" % [
			str(sel["name"]), _planets_of(selected_star).size(), "%.2f" % dist
		]
	# Context action button.
	if state_txt == "ORBITING":
		if selected_star != "" and selected_star != ship_star:
			btn_action.text = "Travel to %s" % str(_star_name(selected_star))
			btn_action.disabled = false
		else:
			btn_action.text = "Deploy rover on %s" % pname
			btn_action.disabled = not bool(s.get("rover_available", false))
	elif state_txt == "TRANSIT":
		btn_action.text = "In flight…"
		btn_action.disabled = true
	else:
		btn_action.text = "…"
		btn_action.disabled = true
	btn_extra.visible = false
	hud_units.text = ""


func _star_name(star_id: String) -> String:
	if stars.has(star_id):
		return str(stars[star_id]["data"]["name"])
	return star_id


# ======================= surface (existing P1/P2 viewer) =======================

func _on_world_info(d: Dictionary) -> void:
	world_size = int(d["size"])
	heights = d["heights"]
	terrain = d["terrain"]
	deposit_ids = d["deposit_ids"]
	deposit_colors.clear()
	for f in d["deposit_fields"]:
		deposit_colors[int(f["id"])] = Color(str(f["color"]))
	landing_site = Vector2i(int(d["landing_site"][0]), int(d["landing_site"][1]))
	_clear_units()
	_clear_wrecks()
	_rebuild_terrain()


func _rebuild_terrain() -> void:
	var half := world_size / 2.0
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	var box := BoxMesh.new()
	box.size = Vector3(0.98, 1.0, 0.98)
	mm.mesh = box
	mm.instance_count = world_size * world_size
	var colors := [
		Color("#c9b18a"), Color("#8f7a55"), Color("#6f6f78"), Color("#2f2f3a")
	]
	for x in world_size:
		for y in world_size:
			var i := x * world_size + y
			var h: float = float(heights[x][y])
			mm.set_instance_transform(
				i,
				Transform3D(
					Basis(),
					Vector3(x - half + 0.5, h * HEIGHT_SCALE - 0.6, y - half + 0.5)
				)
			)
			mm.set_instance_color(i, colors[int(terrain[x][y])])
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	terrain_mmi.multimesh = mm
	terrain_mmi.material_override = mat

	var cells := []
	for x in world_size:
		for y in world_size:
			var id := int(deposit_ids[x][y])
			if id >= 0:
				cells.append([x, y, id])
	var dmm := MultiMesh.new()
	dmm.transform_format = MultiMesh.TRANSFORM_3D
	dmm.use_colors = true
	var slab := BoxMesh.new()
	slab.size = Vector3(0.55, 0.08, 0.55)
	dmm.mesh = slab
	dmm.instance_count = cells.size()
	for i in cells.size():
		var c: Array = cells[i]
		var h: float = float(heights[c[0]][c[1]])
		dmm.set_instance_transform(
			i,
			Transform3D(
				Basis(),
				Vector3(
					c[0] - half + 0.5, h * HEIGHT_SCALE - 0.6 + 0.55, c[1] - half + 0.5
				)
			)
		)
		dmm.set_instance_color(i, deposit_colors.get(c[2], Color.WHITE))
	var dmat := StandardMaterial3D.new()
	dmat.vertex_color_use_as_albedo = true
	dmat.emission_enabled = true
	dmat.emission = Color(0.08, 0.08, 0.08)
	deposit_mmi.multimesh = dmm
	deposit_mmi.material_override = dmat

	var bh: float = float(heights[landing_site.x][landing_site.y])
	base_marker.position = Vector3(
		landing_site.x - half + 0.5, bh * HEIGHT_SCALE - 0.6 + 0.54, landing_site.y - half + 0.5
	)


func _on_snapshot(d: Dictionary) -> void:
	if heights.is_empty():
		return  # terrain (world_info) not built yet; wait for it
	paused = bool(d.get("paused", false))
	tps = float(d.get("tps", 10.0))
	btn_pause.text = "Resume" if paused else "Pause"
	var half := world_size / 2.0
	var seen := {}
	for u in d["units"]:
		var uid := str(u["id"])
		seen[uid] = true
		if not units.has(uid):
			_mk_unit(uid)
		var info: Dictionary = units[uid]
		var x := int(u["x"])
		var y := int(u["y"])
		var h: float = float(heights[x][y])
		info["node"].position = Vector3(
			x - half + 0.5, h * HEIGHT_SCALE - 0.6 + 0.85, y - half + 0.5
		)
		var state := str(u["state"])
		var col := Color(0.2, 0.75, 1.0)
		if state == "mining":
			col = Color(1.0, 0.55, 0.1)
		elif state == "moving":
			col = Color(0.3, 0.9, 0.5)
		elif state == "returning":
			col = Color(1.0, 0.9, 0.2)
		elif state == "waiting":
			col = Color(0.65, 0.65, 0.75)
		if not bool(u["alive"]):
			col = Color(0.8, 0.15, 0.1)
		info["mat"].albedo_color = col
		var epct := int(round(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])))
		info["label"].text = "%s %d%%" % [uid, epct]
	for uid in units.keys():
		if not seen.has(uid):
			units[uid]["node"].queue_free()
			units.erase(uid)

	var flux: float = float(d["sun_flux"])
	sun.light_energy = flux * 1.5
	var ang: float = float(d.get("sun_angle_rad", 0.0))
	sun.rotation = Vector3(-ang, 0.6, 0)
	_sync_wrecks(d.get("wrecks", []))
	_upd_surface_hud(d)


func _upd_surface_hud(d: Dictionary) -> void:
	var online := peer.get_ready_state() == WebSocketPeer.STATE_OPEN
	hud_status.text = "%s — %s  |  tick %d  |  %s  |  %d tps  |  gateway %s" % [
		str(d.get("star_name", "")), str(d.get("planet_name", "")),
		int(d["tick"]), "PAUSED" if paused else "running", int(tps),
		"online" if online else "OFFLINE"
	]
	hud_sun_line(d)
	var txt := ""
	var stored: Dictionary = d["stored_kg"]
	var kinds := stored.keys()
	kinds.sort()
	for k in kinds:
		txt += "%s %.0f kg   " % [str(k), float(stored[k])]
	txt += "\n"
	for u in d["units"]:
		var epct := int(round(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])))
		txt += "%s  %-9s  E %3d%%   cargo %3.0f/%3.0f kg   mined %4.0f kg\n" % [
			str(u["id"]), str(u["state"]), epct, float(u["cargo_kg"]),
			float(u["cargo_cap_kg"]), float(u["mined_total_kg"]),
		]
	hud_units.text = txt
	btn_action.text = "Recall & lift off"
	btn_action.disabled = false
	btn_extra.visible = true


func hud_sun_line(d: Dictionary) -> void:
	hud_info.text = "sun %3d%%    temp %d C    wrecks %d" % [
		int(round(100.0 * float(d["sun_flux"]))),
		int(round(float(d["temperature_c"]))),
		d.get("wrecks", []).size(),
	]


func _clear_units() -> void:
	for uid in units.keys():
		units[uid]["node"].queue_free()
	units.clear()


func _clear_wrecks() -> void:
	for key in wreck_nodes.keys():
		wreck_nodes[key].queue_free()
	wreck_nodes.clear()


func _sync_wrecks(wrecks: Array) -> void:
	var half := world_size / 2.0
	var seen := {}
	for w in wrecks:
		var key := "%d|%d" % [int(w[0]), int(w[1])]
		seen[key] = true
		if not wreck_nodes.has(key):
			var mesh := MeshInstance3D.new()
			var box := BoxMesh.new()
			box.size = Vector3(0.95, 0.3, 0.95)
			mesh.mesh = box
			var mat := StandardMaterial3D.new()
			mat.albedo_color = Color(0.45, 0.10, 0.07)
			mat.emission_enabled = true
			mat.emission = Color(0.10, 0.02, 0.01)
			mesh.material_override = mat
			wreck_root.add_child(mesh)
			wreck_nodes[key] = mesh
		var h: float = float(heights[int(w[0])][int(w[1])])
		wreck_nodes[key].position = Vector3(
			int(w[0]) - half + 0.5, h * HEIGHT_SCALE - 0.6 + 0.35, int(w[1]) - half + 0.5
		)
	for key in wreck_nodes.keys():
		if not seen.has(key):
			wreck_nodes[key].queue_free()
			wreck_nodes.erase(key)


func _mk_unit(uid: String) -> void:
	var node := Node3D.new()
	var mesh := MeshInstance3D.new()
	var body := BoxMesh.new()
	body.size = Vector3(0.7, 0.7, 0.7)
	mesh.mesh = body
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.2, 0.75, 1.0)
	mat.emission_enabled = true
	mat.emission = Color(0.03, 0.1, 0.16)
	mesh.material_override = mat
	node.add_child(mesh)
	var label := Label3D.new()
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.pixel_size = 0.012
	label.modulate = Color(1, 1, 1, 0.9)
	label.position = Vector3(0, 0.9, 0)
	label.text = uid
	node.add_child(label)
	unit_root.add_child(node)
	units[uid] = {"node": node, "mat": mat, "label": label}


# ======================= commands =======================

func _on_action_btn() -> void:
	if mode == "surface":
		_send({"type": "recall"})
	else:
		if ship.get("state", "") == "ORBITING":
			if selected_star != "" and selected_star != str(ship.get("star_id", "")):
				_send({"type": "travel_to", "star_id": selected_star})
			else:
				_send({"type": "deploy"})


func _send_spawn() -> void:
	_send({"type": "spawn"})


func _on_pause_btn() -> void:
	_send({"type": "resume" if paused else "pause"})


func _send_step() -> void:
	_send({"type": "step"})


func _send_restart() -> void:
	_send({"type": "restart"})


func _cycle_speed() -> void:
	speed_idx = (speed_idx + 1) % SPEEDS.size()
	btn_speed.text = "Speed %d t/s" % [int(SPEEDS[speed_idx])]
	_send({"type": "set_speed", "ticks_per_second": SPEEDS[speed_idx]})


# ======================= picking + camera =======================

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT and event.pressed and mode == "space":
			_pick_at(event.position)
		elif event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = clampf(cam_dist * 0.9, 1.0, 260.0)
			_update_cam_transform()
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = clampf(cam_dist * 1.1, 1.0, 260.0)
			_update_cam_transform()
		elif event.button_index == MOUSE_BUTTON_RIGHT:
			orbiting = event.pressed
		elif event.button_index == MOUSE_BUTTON_MIDDLE:
			panning = event.pressed
	elif event is InputEventMouseMotion and (orbiting or panning):
		if orbiting:
			cam_yaw -= event.relative.x * 0.006
			cam_pitch = clampf(cam_pitch + event.relative.y * 0.005, 0.05, 1.5)
		if panning:
			var dir := _cam_dir()
			var right := Vector3(dir.z, 0.0, -dir.x).normalized()
			var fwd := Vector3(-dir.x, 0.0, -dir.z).normalized()
			var scale := cam_dist * 0.0016
			cam_target -= right * event.relative.x * scale
			cam_target += fwd * event.relative.y * scale
		_update_cam_transform()
	elif event is InputEventKey and event.pressed:
		if event.keycode == KEY_Q:
			cam_yaw += 0.06
			_update_cam_transform()
		elif event.keycode == KEY_E:
			cam_yaw -= 0.06
			_update_cam_transform()


func _pick_at(screen_pos: Vector2) -> void:
	"""Nearest projected star (and planets of the selected star) to the click."""
	var best: String = ""
	var best_kind := ""  # "star" | "planet"
	var best_dist := PICK_RADIUS_PX
	for sid in star_order:
		var pos: Vector3 = stars[sid]["node"].position
		if cam.is_position_behind(pos):
			continue
		var d: float = cam.unproject_position(pos).distance_to(screen_pos)
		if d < best_dist:
			best = sid
			best_kind = "star"
			best_dist = d
	for pid in planets:
		var ppos: Vector3 = planets[pid]["node"].position
		if cam.is_position_behind(ppos):
			continue
		var d: float = cam.unproject_position(ppos).distance_to(screen_pos)
		if d < best_dist:
			best = pid
			best_kind = "planet"
			best_dist = d
	if best_kind == "star":
		_select_star(best)
	elif best_kind == "planet":
		hud_info.text += "\n[planet %s selected]" % str(planets[best]["data"]["name"])


func _cam_dir() -> Vector3:
	return Vector3(
		cos(cam_pitch) * sin(cam_yaw), sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)
	)


func _update_cam_transform() -> void:
	if cam == null:
		return
	cam.position = cam_target + _cam_dir() * cam_dist
	cam.look_at(cam_target, Vector3.UP)
