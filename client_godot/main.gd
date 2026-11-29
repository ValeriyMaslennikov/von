extends Node3D
## Von Viewer — Godot 4 client (VIS-T02; ADR-002).
## Viewer + commands ONLY (invariant I-8): all simulation truth comes from the
## vnp-sim gateway over WebSocket; this client never simulates anything.

const WS_URL := "ws://127.0.0.1:8765/ws"
const HEIGHT_SCALE := 3.0
const SPEEDS := [5.0, 10.0, 20.0, 40.0]

var peer: WebSocketPeer
var retry_clock := 0.0

# ---- world data (from gateway; display only) ----
var world_size := 64
var heights: Array = []
var terrain: Array = []
var deposit_ids: Array = []
var deposit_colors: Dictionary = {}
var landing_site := Vector2i(32, 32)

# ---- scene nodes ----
var sun: DirectionalLight3D
var cam: Camera3D
var terrain_mmi: MultiMeshInstance3D
var deposit_mmi: MultiMeshInstance3D
var base_marker: MeshInstance3D
var unit_root: Node3D
var units := {}  # unit id -> {node, mat, label}
var wreck_root: Node3D
var wreck_nodes := {}  # "x|y" -> MeshInstance3D (viewer only; mass shown by HUD)

# ---- HUD ----
var hud_status: Label
var hud_sun: Label
var hud_units: Label
var hud_hint: Label
var btn_pause: Button
var btn_speed: Button
var speed_idx := 1

# ---- camera control ----
var cam_yaw := -0.7
var cam_pitch := 0.95
var cam_dist := 58.0
var cam_target := Vector3.ZERO
var orbiting := false
var panning := false

# ---- live snapshot state (display only) ----
var paused := false
var tps := 10.0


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
			var text := peer.get_packet().get_string_from_utf8()
			_on_message(JSON.parse_string(text))
		retry_clock = 0.0
	elif state == WebSocketPeer.STATE_CLOSED:
		retry_clock += delta
		if retry_clock > 2.0:
			_connect_ws()


# ======================= scene construction =======================

func _build_scene() -> void:
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.015, 0.02, 0.045)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.3, 0.32, 0.42)
	env.ambient_light_energy = 0.4
	world_env.environment = env
	add_child(world_env)

	sun = DirectionalLight3D.new()
	sun.shadow_enabled = true
	sun.light_energy = 0.0
	add_child(sun)

	cam = Camera3D.new()
	add_child(cam)
	cam.make_current()
	_update_cam_transform()

	terrain_mmi = MultiMeshInstance3D.new()
	add_child(terrain_mmi)
	deposit_mmi = MultiMeshInstance3D.new()
	add_child(deposit_mmi)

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
	add_child(base_marker)

	unit_root = Node3D.new()
	add_child(unit_root)
	wreck_root = Node3D.new()
	add_child(wreck_root)
	_build_hud()


func _build_hud() -> void:
	var hud := CanvasLayer.new()
	add_child(hud)
	var box := VBoxContainer.new()
	box.position = Vector2(12, 10)
	box.add_theme_constant_override("separation", 6)
	hud.add_child(box)

	hud_status = _mk_label(box, "connecting…")
	hud_sun = _mk_label(box, "")
	hud_units = _mk_label(box, "")
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	box.add_child(row)
	btn_pause = _mk_button(row, "Pause", _on_pause_btn)
	_mk_button(row, "Step", _send_step)
	_mk_button(row, "+ Drone", _send_spawn)
	_mk_button(row, "Restart", _send_restart)
	btn_speed = _mk_button(row, "Speed x1", _cycle_speed)
	hud_hint = _mk_label(
		box,
		"wheel: zoom | RMB drag: orbit | MMB drag: pan | Q/E: rotate"
	)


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
		hud_status.text = "gateway unreachable — start it:  python -m vnp_sim gateway"


func _send(cmd: Dictionary) -> void:
	if peer != null and peer.get_ready_state() == WebSocketPeer.STATE_OPEN:
		peer.send_text(JSON.stringify(cmd))


func _on_message(data: Variant) -> void:
	if data == null or not data is Dictionary:
		return
	match data.get("type", ""):
		"world_info":
			_on_world_info(data)
		"snapshot":
			_on_snapshot(data)
		"error":
			push_warning("gateway error: %s" % [str(data)])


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
	# Terrain blocks: one MultiMesh instance per tile, colored by terrain class.
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	var box := BoxMesh.new()
	box.size = Vector3(0.98, 1.0, 0.98)
	mm.mesh = box
	mm.instance_count = world_size * world_size
	var colors := [
		Color("#c9b18a"),  # plains
		Color("#8f7a55"),  # hills
		Color("#6f6f78"),  # rocks
		Color("#2f2f3a"),  # cliff (impassable)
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

	# Deposit overlay: thin slabs tinted per resource kind.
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
					c[0] - half + 0.5,
					h * HEIGHT_SCALE - 0.6 + 0.55,
					c[1] - half + 0.5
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

	# Base marker at the landing site.
	var bh: float = float(heights[landing_site.x][landing_site.y])
	base_marker.position = Vector3(
		landing_site.x - half + 0.5,
		bh * HEIGHT_SCALE - 0.6 + 0.54,
		landing_site.y - half + 0.5
	)


# ======================= units + snapshot =======================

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


func _on_snapshot(d: Dictionary) -> void:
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

	# Sun follows the simulated day cycle (display only).
	var flux: float = float(d["sun_flux"])
	sun.light_energy = flux * 1.5
	var ang: float = float(d.get("sun_angle_rad", 0.0))
	sun.rotation = Vector3(-ang, 0.6, 0)

	_sync_wrecks(d.get("wrecks", []))
	_upd_hud(d)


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


func _upd_hud(d: Dictionary) -> void:
	var online := peer.get_ready_state() == WebSocketPeer.STATE_OPEN
	var state_txt := "PAUSED" if paused else "running"
	hud_status.text = "Von Viewer  |  tick %d  |  %s  |  %d tps  |  gateway %s" % [
		int(d["tick"]), state_txt, int(tps), "online" if online else "OFFLINE"
	]
	hud_sun.text = "sun %3d%%    temp %d C    wrecks %d" % [
		int(round(100.0 * float(d["sun_flux"]))),
		int(round(float(d["temperature_c"]))),
		d.get("wrecks", []).size(),
	]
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
			str(u["id"]),
			str(u["state"]),
			epct,
			float(u["cargo_kg"]),
			float(u["cargo_cap_kg"]),
			float(u["mined_total_kg"]),
		]
	hud_units.text = txt


# ======================= commands =======================

func _on_pause_btn() -> void:
	_send({"type": "resume" if paused else "pause"})


func _send_step() -> void:
	_send({"type": "step"})


func _send_spawn() -> void:
	_send({"type": "spawn"})


func _send_restart() -> void:
	_send({"type": "restart"})


func _cycle_speed() -> void:
	speed_idx = (speed_idx + 1) % SPEEDS.size()
	btn_speed.text = "Speed x%d" % [int(SPEEDS[speed_idx] / 10.0)]
	_send({"type": "set_speed", "ticks_per_second": SPEEDS[speed_idx]})


# ======================= camera controls =======================

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = clampf(cam_dist * 0.9, 12.0, 150.0)
			_update_cam_transform()
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = clampf(cam_dist * 1.1, 12.0, 150.0)
			_update_cam_transform()
		elif event.button_index == MOUSE_BUTTON_RIGHT:
			orbiting = event.pressed
		elif event.button_index == MOUSE_BUTTON_MIDDLE:
			panning = event.pressed
	elif event is InputEventMouseMotion and (orbiting or panning):
		if orbiting:
			cam_yaw -= event.relative.x * 0.006
			cam_pitch = clampf(cam_pitch + event.relative.y * 0.005, 0.3, 1.45)
		if panning:
			var dir := Vector3(
				cos(cam_pitch) * sin(cam_yaw),
				sin(cam_pitch),
				cos(cam_pitch) * cos(cam_yaw)
			)
			var right := Vector3(dir.z, 0.0, -dir.x).normalized()
			var fwd := Vector3(-dir.x, 0.0, -dir.z).normalized()
			var scale := cam_dist * 0.0016
			cam_target -= right * event.relative.x * scale
			cam_target += fwd * event.relative.y * scale
			var lim := world_size / 2.0
			cam_target.x = clampf(cam_target.x, -lim, lim)
			cam_target.z = clampf(cam_target.z, -lim, lim)
		_update_cam_transform()
	elif event is InputEventKey and event.pressed:
		if event.keycode == KEY_Q:
			cam_yaw += 0.06
			_update_cam_transform()
		elif event.keycode == KEY_E:
			cam_yaw -= 0.06
			_update_cam_transform()


func _update_cam_transform() -> void:
	if cam == null:
		return
	var dir := Vector3(
		cos(cam_pitch) * sin(cam_yaw), sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)
	)
	cam.position = cam_target + dir * cam_dist
	cam.look_at(cam_target, Vector3.UP)
