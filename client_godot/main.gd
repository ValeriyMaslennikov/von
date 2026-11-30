extends Node3D
## Von Viewer v3 — Godot 4 client (ASTRO v3; ADR-002).
## OBSERVATION-ONLY research instrument (owner: "это не компьютерная игрушка"):
## the user never controls probes — bots fly, mine and replicate on their own.
## Levels: galaxy (10 real stars) -> system (Kepler orbits) -> ship info card
## (click a probe: generation, engine, speeds, fuel) -> planet map (the WHOLE
## surface in Mercator projection with rover markers, zoomable per-tile) ->
## optional 3D close-up of the same surface. All data from the gateway (I-8).

const WS_URL := "ws://127.0.0.1:8765/ws"
const HEIGHT_SCALE := 3.0
const PICK_RADIUS_PX := 30.0
const TICKS_PER_YEAR := 525600.0
const TRAIL_LEN := 300
const MAP_PX := 8  # mercator image: pixels per world cell (base zoom)

var peer: WebSocketPeer
var retry_clock := 0.0

# ---- universe data ----
var stars := {}
var star_order: Array = []
var planets := {}
var all_planets := {}
var selected_star := ""
var selected_planet := ""
var selected_ship := ""
var sim_tick := 0
var sim_years := 0.0
var multiplier := 60.0
var paused := false
var tps := 20.0

# ---- view state ----
var view_level := "galaxy"
var mode := "space"
var surface_show_3d := false

# ---- fleet ----
var ships := {}

# ---- surface data ----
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
var system_root: Node3D
var fleet_root: Node3D
var lines_root: Node3D
var surface_root: Node3D
var terrain_mmi: MultiMeshInstance3D
var deposit_mmi: MultiMeshInstance3D
var base_marker: MeshInstance3D
var unit_root: Node3D
var units := {}
var wreck_root: Node3D
var wreck_nodes := {}
var trails_mesh: MeshInstance3D
var plans_mesh: MeshInstance3D

# ---- HUD ----
var hud_root: CanvasLayer
var hud_top: HBoxContainer
var hud_box: VBoxContainer
var hud_time: Label
var hud_status: Label
var hud_info: Label
var hud_units: Label
var hud_hint: Label
var btn_pause: Button
var btn_collapse: Button
var btn_nav: Button
var btn_map3d: Button
var speed_slider: HSlider
var slider_label: Label
var panel_collapsed := false

# ---- mercator map ----
var map_layer: CanvasLayer
var map_panel: Control
var map_texture: TextureRect
var map_markers: Node2D
var map_img: Image
var map_tex: ImageTexture
var map_zoom := 1.0
var map_offset := Vector2.ZERO
var map_dragging := false
var merc_row_y := []
var _last_units := []
var _last_wrecks := []

# ---- camera ----
var cam_yaw := -0.8
var cam_pitch := 1.05
var cam_dist := 34.0
var cam_target := Vector3.ZERO
var orbiting := false
var panning := false

const GALAXY_DIST := 34.0
var SYSTEM_DIST := 13.0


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
			_navigate_keys(delta)
			_render_space()
	elif state == WebSocketPeer.STATE_CLOSED:
		retry_clock += delta
		if retry_clock > 2.0:
			_connect_ws()


# ============ time formatting (owner: years since gen-1 launch) ============
func fmt_years(y: float) -> String:
	if y < 0.01:
		return "%.1f д" % (y * 365.25)
	if y < 1.0:
		return "%.2f г" % y
	if y < 1000.0:
		return "%.1f г" % y
	if y < 1000000.0:
		return "%.1f тыс. лет" % (y / 1000.0)
	return "%.2f млн лет" % (y / 1000000.0)


func fmt_eta(ticks_left: float) -> String:
	return fmt_years(ticks_left / TICKS_PER_YEAR)


func _fmt_mult(m: float) -> String:
	if m < 1000.0:
		return "%d" % int(m)
	if m < 1000000.0:
		return "%d тыс." % (int(m) / 1000.0)
	return "%d млн" % (int(m) / 1000000.0)


# ======================= scene =======================

func _build_scene() -> void:
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.004, 0.005, 0.016)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.22, 0.25, 0.38)
	env.ambient_light_energy = 0.55
	world_env.environment = env
	add_child(world_env)

	sun = DirectionalLight3D.new()
	sun.shadow_enabled = true
	sun.light_energy = 0.9
	add_child(sun)

	cam = Camera3D.new()
	add_child(cam)
	cam.make_current()

	space_root = Node3D.new()
	add_child(space_root)
	_build_starfield()
	system_root = Node3D.new()
	space_root.add_child(system_root)
	fleet_root = Node3D.new()
	space_root.add_child(fleet_root)
	lines_root = Node3D.new()
	space_root.add_child(lines_root)
	trails_mesh = MeshInstance3D.new()
	trails_mesh.mesh = ImmediateMesh.new()
	trails_mesh.material_override = _line_material()
	lines_root.add_child(trails_mesh)
	plans_mesh = MeshInstance3D.new()
	plans_mesh.mesh = ImmediateMesh.new()
	plans_mesh.material_override = _line_material()
	lines_root.add_child(plans_mesh)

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

	_build_hud()
	_build_map_layer()
	_set_camera(GALAXY_DIST, Vector3.ZERO)


func _build_starfield() -> void:
	var mmi := MultiMeshInstance3D.new()
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	var quad := QuadMesh.new()
	quad.size = Vector2(0.5, 0.5)
	mm.mesh = quad
	var n := 1500
	mm.instance_count = n
	var rng := RandomNumberGenerator.new()
	rng.seed = 20261130
	for i in n:
		var dir := Vector3(
			rng.randf_range(-1, 1), rng.randf_range(-1, 1), rng.randf_range(-1, 1)
		).normalized()
		mm.set_instance_transform(i, Transform3D(Basis(), dir * rng.randf_range(260.0, 380.0)))
		var shade := rng.randf_range(0.45, 1.0)
		var tint := Color(1, 1, 1)
		var pick := rng.randf()
		if pick < 0.12:
			tint = Color(0.75, 0.83, 1.0)
		elif pick < 0.2:
			tint = Color(1.0, 0.85, 0.7)
		mm.set_instance_color(i, Color(tint.r * shade, tint.g * shade, tint.b * shade, 1))
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	mat.billboard_keep_scale = true
	mmi.multimesh = mm
	mmi.material_override = mat
	space_root.add_child(mmi)


func _mk_glow(radius: float, color: Color, strength: float) -> MeshInstance3D:
	var glow := MeshInstance3D.new()
	var sphere := SphereMesh.new()
	sphere.radius = radius
	sphere.height = radius * 2.0
	glow.mesh = sphere
	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.albedo_color = Color(color.r, color.g, color.b, strength)
	glow.material_override = mat
	return glow


func _line_material() -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.vertex_color_use_as_albedo = true
	mat.no_depth_test = true
	return mat


# ======================= HUD =======================

func _build_hud() -> void:
	hud_root = CanvasLayer.new()
	hud_root.layer = 10  # above the map dimming layer (layer 5)
	add_child(hud_root)

	hud_top = HBoxContainer.new()
	hud_top.position = Vector2(12, 8)
	hud_top.add_theme_constant_override("separation", 12)
	hud_root.add_child(hud_top)

	hud_time = Label.new()
	hud_time.add_theme_font_size_override("font_size", 22)
	hud_time.add_theme_color_override("font_color", Color(0.85, 0.95, 1.0))
	hud_time.text = "старт…"
	hud_top.add_child(hud_time)

	slider_label = Label.new()
	slider_label.text = "×60"
	hud_top.add_child(slider_label)

	speed_slider = HSlider.new()
	speed_slider.min_value = 0.0
	speed_slider.max_value = 9.0
	speed_slider.step = 1.0
	speed_slider.value = 2.0
	speed_slider.custom_minimum_size = Vector2(220, 20)
	speed_slider.value_changed.connect(_on_slider)
	hud_top.add_child(speed_slider)

	btn_pause = Button.new()
	btn_pause.text = "Пауза"
	btn_pause.pressed.connect(_on_pause_btn)
	hud_top.add_child(btn_pause)

	btn_nav = Button.new()
	btn_nav.text = "Система"
	btn_nav.pressed.connect(_on_nav_btn)
	hud_top.add_child(btn_nav)

	btn_map3d = Button.new()
	btn_map3d.text = "3D"
	btn_map3d.visible = false
	btn_map3d.pressed.connect(_on_map3d_btn)
	hud_top.add_child(btn_map3d)

	btn_collapse = Button.new()
	btn_collapse.text = "Свернуть"
	btn_collapse.pressed.connect(_on_collapse_btn)
	hud_top.add_child(btn_collapse)

	hud_box = VBoxContainer.new()
	hud_box.position = Vector2(12, 44)
	hud_box.add_theme_constant_override("separation", 4)
	hud_root.add_child(hud_box)
	hud_status = _mk_label(hud_box, "")
	hud_info = _mk_label(hud_box, "")
	hud_units = _mk_label(hud_box, "")

	hud_hint = Label.new()
	hud_hint.position = Vector2(12, 780)
	hud_hint.text = (
		"ЛКМ: выбрать (звезду/планету/зонд) | колесо: зум | ПКМ: вращать |"
		+ " СКМ/WASD: двигать | Q/E: поворот | Esc: назад"
	)
	hud_root.add_child(hud_hint)


func _mk_label(parent: Control, text: String) -> Label:
	var label := Label.new()
	label.text = text
	parent.add_child(label)
	return label


func _on_slider(value: float) -> void:
	var m: float = pow(10.0, value)
	slider_label.text = "×%s" % _fmt_mult(m)
	_send({"type": "set_time_scale", "multiplier": m})


func _on_pause_btn() -> void:
	_send({"type": "resume" if paused else "pause"})


func _on_nav_btn() -> void:
	if mode != "space":
		return
	if view_level == "galaxy":
		_switch_level("system")
	else:
		_switch_level("galaxy")


func _on_map3d_btn() -> void:
	surface_show_3d = not surface_show_3d
	btn_map3d.text = "Карта" if surface_show_3d else "3D"
	_apply_surface_layout()


func _on_collapse_btn() -> void:
	panel_collapsed = not panel_collapsed
	hud_box.visible = not panel_collapsed
	btn_collapse.text = "Развернуть" if panel_collapsed else "Свернуть"


# ======================= mercator map =======================

func _build_map_layer() -> void:
	map_layer = CanvasLayer.new()
	map_layer.layer = 5
	add_child(map_layer)
	map_panel = Control.new()
	map_panel.anchor_right = 1.0
	map_panel.anchor_bottom = 1.0
	map_panel.visible = false
	map_panel.clip_contents = true
	map_layer.add_child(map_panel)

	var bg := ColorRect.new()
	bg.color = Color(0.02, 0.03, 0.06, 0.94)
	bg.anchor_right = 1.0
	bg.anchor_bottom = 1.0
	map_panel.add_child(bg)

	map_texture = TextureRect.new()
	map_texture.stretch_mode = TextureRect.STRETCH_KEEP
	map_panel.add_child(map_texture)

	map_markers = Node2D.new()
	map_panel.add_child(map_markers)

	var hint := Label.new()
	hint.text = "Карта поверхности (Меркатор) | колесо: зум | ЛКМ-драг: пан | точки = роверы"
	hint.position = Vector2(140, 34)
	map_panel.add_child(hint)


func _build_mercator() -> void:
	"""Whole-surface Mercator image from the terrain grid (owner directive).

	Optimization: one Image + one ImageTexture for the ENTIRE planet (no
	per-tile meshes at overview zoom); the 3D close-up is a separate toggle.
	"""
	if heights.is_empty():
		return
	merc_row_y.clear()
	var total_w := float(world_size)
	var weights := []
	var wsum := 0.0
	for r in world_size:
		var lat_top := 84.0 - (float(r) / total_w) * 168.0
		var lat_bot := 84.0 - ((float(r) + 1.0) / total_w) * 168.0
		var w: float = maxf(0.35, _merc_y(lat_top) - _merc_y(lat_bot))
		weights.append(w)
		wsum += w
	var bands := []
	var img_h := 0
	for r in world_size:
		var band: int = maxi(1, int(round(90.0 * weights[r] / wsum)))
		bands.append(band)
		img_h += band
	var img_w := world_size * MAP_PX
	var big_h := img_h * MAP_PX
	map_img = Image.create(img_w, big_h, false, Image.FORMAT_RGB8)
	var y := 0
	for r in world_size:
		merc_row_y.append((y + bands[r] * 0.5) * MAP_PX)
		for yy in bands[r]:
			for x in world_size:
				var col := _map_cell_color(x, r)
				for dx in MAP_PX:
					for dy in MAP_PX:
						var py: int = (y + yy) * MAP_PX + dy
						if py < big_h:
							map_img.set_pixel(x * MAP_PX + dx, py, col)
		y += bands[r]
	map_tex = ImageTexture.create_from_image(map_img)
	map_texture.texture = map_tex
	# Auto-fit: the whole planet fills the window at start (owner directive).
	map_zoom = clampf(1140.0 / float(img_w), 1.0, 12.0)
	map_offset = Vector2.ZERO
	_layout_map()


func _merc_y(lat_deg: float) -> float:
	var rad := deg_to_rad(lat_deg)
	return log(tan(PI / 4.0 + rad / 2.0))


func _map_cell_color(x: int, y_row: int) -> Color:
	var palette: Array = [
		Color(0.55, 0.47, 0.33), Color(0.42, 0.38, 0.28),
		Color(0.36, 0.36, 0.40), Color(0.16, 0.16, 0.20),
	]
	var bc: Color = palette[int(terrain[x][y_row])]
	var shade: float = 0.6 + 0.55 * float(heights[x][y_row])
	var col := Color(bc.r * shade, bc.g * shade, bc.b * shade)
	var dep := int(deposit_ids[x][y_row])
	if dep >= 0:
		var dc: Color = deposit_colors.get(dep, Color.WHITE)
		col = Color(
			col.r * 0.45 + dc.r * 0.55,
			col.g * 0.45 + dc.g * 0.55,
			col.b * 0.45 + dc.b * 0.55,
		)
	return col


func _layout_map() -> void:
	if map_tex == null:
		return
	map_texture.scale = Vector2(map_zoom, map_zoom)
	map_texture.position = Vector2(140, 60) + map_offset
	var tex_size := map_tex.get_size() * map_zoom
	map_offset.x = clamp(map_offset.x, -tex_size.x + 220.0, 1140.0 - 140.0)
	map_offset.y = clamp(map_offset.y, -tex_size.y + 90.0, 720.0 - 60.0)
	map_texture.position = Vector2(140, 60) + map_offset
	map_markers.position = map_texture.position


func _sync_map_markers(units_arr: Array, wrecks: Array) -> void:
	if map_img == null or merc_row_y.size() < world_size:
		return
	for child in map_markers.get_children():
		child.queue_free()
	for u in units_arr:
		var x := int(u["x"])
		var y_row := int(u["y"])
		var pos := Vector2(
			(float(x) + 0.5) * MAP_PX * map_zoom,
			merc_row_y[y_row] * map_zoom
		)
		var dot := ColorRect.new()
		dot.color = Color(0.2, 0.9, 1.0) if bool(u["alive"]) else Color(0.9, 0.15, 0.1)
		dot.size = Vector2(7, 7) * clamp(map_zoom, 1.0, 2.0)
		dot.position = pos - dot.size * 0.5
		map_markers.add_child(dot)
		if map_zoom >= 3.0:
			var lbl := Label.new()
			lbl.text = "%s %d%%" % [
				str(u["id"]),
				int(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])),
			]
			lbl.add_theme_font_size_override("font_size", 11)
			lbl.position = pos + Vector2(6, -8)
			map_markers.add_child(lbl)
	for w in wrecks:
		var pos := Vector2(
			(float(w[0]) + 0.5) * MAP_PX * map_zoom,
			merc_row_y[int(w[1])] * map_zoom
		)
		var dot := ColorRect.new()
		dot.color = Color(0.75, 0.12, 0.08)
		dot.size = Vector2(6, 6) * clamp(map_zoom, 1.0, 2.0)
		dot.position = pos - dot.size * 0.5
		map_markers.add_child(dot)


func _apply_surface_layout() -> void:
	map_panel.visible = mode == "surface" and not surface_show_3d
	surface_root.visible = mode == "surface" and surface_show_3d
	btn_map3d.visible = mode == "surface"


func _map_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			map_zoom = clampf(map_zoom * 1.3, 1.0, 40.0)
			_layout_map()
			_sync_map_markers(_last_units, _last_wrecks)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			map_zoom = clampf(map_zoom / 1.3, 1.0, 40.0)
			_layout_map()
			_sync_map_markers(_last_units, _last_wrecks)
		elif event.button_index == MOUSE_BUTTON_LEFT:
			map_dragging = event.pressed
	elif event is InputEventMouseMotion and map_dragging:
		map_offset += event.relative
		_layout_map()


# ======================= websocket =======================

func _connect_ws() -> void:
	peer = WebSocketPeer.new()
	if peer.connect_to_url(WS_URL) != OK:
		hud_time.text = "нет шлюза — запустите start_von.bat"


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
			_switch_mode("space")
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
	_apply_surface_layout()
	if mode == "space":
		_set_camera(
			SYSTEM_DIST if view_level == "system" else GALAXY_DIST, cam_target
		)
		sun.light_energy = 0.9
	else:
		surface_show_3d = false
		btn_map3d.text = "3D"
		_set_camera(58.0, Vector3.ZERO)


func _set_camera(dist: float, target: Vector3) -> void:
	cam_dist = dist
	cam_target = target
	_update_cam_transform()


# ======================= galaxy =======================

func _on_universe_info(d: Dictionary) -> void:
	for key in stars.keys():
		stars[key]["node"].queue_free()
	stars.clear()
	star_order.clear()
	all_planets.clear()
	for s in d["stars"]:
		var id: String = str(s["id"])
		var color := Color(str(s["color"]))
		var node := Node3D.new()
		var pos: Array = s["position"]
		node.position = Vector3(pos[0], pos[2], pos[1])
		var mesh := MeshInstance3D.new()
		var sphere := SphereMesh.new()
		sphere.radius = 0.07 + 0.05 * sqrt(clamp(float(s["luminosity_solar"]), 0.001, 30.0))
		sphere.height = sphere.radius * 2.0
		mesh.mesh = sphere
		var mat := StandardMaterial3D.new()
		mat.albedo_color = color
		mat.emission_enabled = true
		mat.emission = color * 1.7
		mesh.material_override = mat
		node.add_child(mesh)
		node.add_child(_mk_glow(sphere.radius * 2.2, color, 0.16))
		var label := Label3D.new()
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.pixel_size = 0.012
		label.modulate = Color(0.78, 0.85, 1.0, 0.9)
		label.position = Vector3(0, sphere.radius + 0.4, 0)
		label.text = "%s %s" % [str(s["name"]), str(s["spectral"])]
		node.add_child(label)
		space_root.add_child(node)
		stars[id] = {"node": node, "label": label, "data": s}
		star_order.append(id)
	for p in d["planets"]:
		all_planets[str(p["id"])] = p
	_select_star("sol")


# ======================= system =======================

func _select_star(star_id: String) -> void:
	selected_star = star_id
	selected_planet = ""
	selected_ship = ""
	for child in system_root.get_children():
		child.queue_free()
	planets.clear()
	if star_id == "" or not stars.has(star_id):
		return
	var star_pos: Vector3 = stars[star_id]["node"].position
	for pid in all_planets:
		var p: Dictionary = all_planets[pid]
		if str(p["star_id"]) != star_id:
			continue
		var orbit_r := _orbit_display_r(float(p["a_au"]))
		var ring := MeshInstance3D.new()
		var im := ImmediateMesh.new()
		ring.mesh = im
		im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
		im.surface_set_color(Color(0.55, 0.62, 0.82, 0.34))
		for i in 130:
			var ang := TAU * (i % 128) / 128.0
			im.surface_add_vertex(
				star_pos + Vector3(cos(ang) * orbit_r, 0, sin(ang) * orbit_r)
			)
		im.surface_end()
		ring.material_override = _line_material()
		system_root.add_child(ring)
		var node := Node3D.new()
		var mesh := MeshInstance3D.new()
		var sphere := SphereMesh.new()
		sphere.radius = 0.085 + 0.045 * (float(p["radius_km"]) / 6000.0)
		sphere.height = sphere.radius * 2.0
		mesh.mesh = sphere
		var mat := StandardMaterial3D.new()
		var tc: float = float(p["temp_c"])
		if tc > 150.0:
			mat.albedo_color = Color(0.92, 0.45, 0.22)
		elif tc > -40.0:
			mat.albedo_color = Color(0.34, 0.62, 0.86)
		else:
			mat.albedo_color = Color(0.74, 0.80, 0.94)
		mat.emission_enabled = true
		mat.emission = mat.albedo_color * 0.35
		mesh.material_override = mat
		node.add_child(mesh)
		node.add_child(_mk_glow(sphere.radius * 1.8, mat.albedo_color, 0.2))
		var label := Label3D.new()
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.pixel_size = 0.011
		label.modulate = Color(0.85, 0.9, 1.0, 0.95)
		label.position = Vector3(0, sphere.radius + 0.22, 0)
		label.text = "%s %d°C" % [str(p["name"]), int(round(tc))]
		node.add_child(label)
		system_root.add_child(node)
		planets[pid] = {"node": node, "label": label, "data": p}
	var max_r := 3.0
	for pid2 in all_planets:
		var p2: Dictionary = all_planets[pid2]
		if str(p2["star_id"]) == star_id:
			max_r = max(max_r, _orbit_display_r(float(p2["a_au"])))
	SYSTEM_DIST = clamp(2.3 * max_r, 8.0, 24.0)
	cam_pitch = 0.95
	_switch_level("system")


func _orbit_display_r(a_au: float) -> float:
	return 1.1 + 1.35 * a_au


func _planet_angle(p: Dictionary, tick: float) -> float:
	return float(p["phase0_rad"]) + TAU * tick / (float(p["period_years"]) * TICKS_PER_YEAR)


func _planet_display_pos(star_id: String, p: Dictionary, tick: float) -> Vector3:
	if not stars.has(star_id):
		return Vector3.ZERO
	var star_pos: Vector3 = stars[star_id]["node"].position
	var ang := _planet_angle(p, tick)
	var r := _orbit_display_r(float(p["a_au"]))
	return star_pos + Vector3(cos(ang) * r, 0, sin(ang) * r)


func _switch_level(level: String) -> void:
	if view_level == level:
		return
	view_level = level
	btn_nav.text = "Система" if level == "galaxy" else "Галактика"
	if level == "system":
		if selected_star != "" and stars.has(selected_star):
			_set_camera(SYSTEM_DIST, stars[selected_star]["node"].position)
	else:
		_set_camera(GALAXY_DIST, Vector3.ZERO)
	for sid in stars:
		var far: bool = view_level == "system" and sid != selected_star
		stars[sid]["label"].visible = not far
	for sid in ships:
		ships[sid]["trail"] = PackedVector3Array()


# ======================= space rendering =======================

func _on_space_snapshot(d: Dictionary) -> void:
	sim_tick = int(d["tick"])
	sim_years = float(d["years"])
	paused = bool(d.get("paused", false))
	tps = float(d.get("tps", 20.0))
	multiplier = float(d.get("multiplier", 60.0))
	btn_pause.text = "Продолжить" if paused else "Пауза"
	hud_time.text = "Год %s" % fmt_years(sim_years)
	_sync_fleet(d["ships"])
	_upd_space_hud(d)


func _sync_fleet(fleet: Array):
	var seen := {}
	for sdata in fleet:
		var sid := str(sdata["id"])
		seen[sid] = true
		if not ships.has(sid):
			_mk_ship(sid, Color(str(sdata["color"])))
		var entry: Dictionary = ships[sid]
		entry["data"] = sdata
		entry["label"].text = "%s·п%d" % [sid, int(sdata["gen"])]
	for sid in ships.keys():
		if not seen.has(sid):
			ships[sid]["node"].queue_free()
			ships.erase(sid)


func _mk_ship(sid: String, color: Color) -> void:
	"""A small probe model: hull capsule + engine bell + fins (no more boxes)."""
	var node := Node3D.new()
	var hull := MeshInstance3D.new()
	var capsule := CapsuleMesh.new()
	capsule.radius = 0.05
	capsule.height = 0.34
	hull.mesh = capsule
	hull.rotation = Vector3(0, 0, PI / 2.0)
	var hmat := StandardMaterial3D.new()
	hmat.albedo_color = Color(0.82, 0.86, 0.92)
	hmat.metallic = 0.6
	hull.material_override = hmat
	node.add_child(hull)

	var stripe := MeshInstance3D.new()
	var band := CylinderMesh.new()
	band.top_radius = 0.052
	band.bottom_radius = 0.052
	band.height = 0.07
	stripe.mesh = band
	stripe.rotation = Vector3(0, 0, PI / 2.0)
	stripe.position = Vector3(-0.04, 0, 0)
	var smat := StandardMaterial3D.new()
	smat.albedo_color = color
	smat.emission_enabled = true
	smat.emission = color * 0.8
	stripe.material_override = smat
	node.add_child(stripe)

	var bell := MeshInstance3D.new()
	var cone := CylinderMesh.new()
	cone.top_radius = 0.035
	cone.bottom_radius = 0.075
	cone.height = 0.12
	bell.mesh = cone
	bell.rotation = Vector3(0, 0, PI / 2.0)
	bell.position = Vector3(-0.22, 0, 0)
	var bmat := StandardMaterial3D.new()
	bmat.albedo_color = Color(0.25, 0.28, 0.34)
	bmat.metallic = 0.8
	bell.material_override = bmat
	node.add_child(bell)

	for fin_spec in [[Vector3(0, 1, 0), Vector3(0.1, 0.16, 0.012)], [Vector3(0, -1, 0), Vector3(0.1, 0.16, 0.012)], [Vector3(0, 0, 1), Vector3(0.1, 0.012, 0.16)], [Vector3(0, 0, -1), Vector3(0.1, 0.012, 0.16)]]:
		var fin := MeshInstance3D.new()
		var fbox := BoxMesh.new()
		fbox.size = fin_spec[1]
		fin.mesh = fbox
		var dir: Vector3 = fin_spec[0]
		fin.position = Vector3(-0.12, dir.y * 0.1, dir.z * 0.1)
		fin.material_override = hmat
		node.add_child(fin)

	var flame := _mk_glow(0.09, Color(0.4, 0.75, 1.0), 0.9)
	flame.position = Vector3(-0.3, 0, 0)
	flame.visible = false
	node.add_child(flame)

	var glow := _mk_glow(0.14, color, 0.45)
	node.add_child(glow)

	var label := Label3D.new()
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.pixel_size = 0.008
	label.modulate = Color(0.9, 0.95, 1.0, 0.95)
	label.position = Vector3(0, 0.28, 0)
	label.text = sid
	node.add_child(label)

	fleet_root.add_child(node)
	ships[sid] = {
		"node": node, "label": label, "flame": flame, "color": color,
		"trail": PackedVector3Array(), "data": {},
	}


func _planet_star(planet_id: String, fallback: String) -> String:
	var p: Dictionary = all_planets.get(planet_id, {})
	if p.is_empty():
		return fallback
	return str(p["star_id"])


func _ship_display_pos(sdata: Dictionary) -> Vector3:
	if sdata.is_empty():
		return Vector3.ZERO
	var state := str(sdata["state"])
	var star_id := str(sdata["star_id"])
	if view_level == "galaxy":
		if state == "TRANSIT":
			var from_star := _planet_star(str(sdata["depart_planet_id"]), star_id)
			var to_star := _planet_star(str(sdata["target_planet_id"]), star_id)
			if from_star != to_star and stars.has(from_star) and stars.has(to_star):
				var a: Vector3 = stars[from_star]["node"].position
				var b: Vector3 = stars[to_star]["node"].position
				return a.lerp(b, float(sdata.get("progress", 0.0)))
		if stars.has(star_id):
			return stars[star_id]["node"].position
		return Vector3.ZERO
	if state == "ORBITING" or state == "LANDED":
		var p: Dictionary = all_planets.get(str(sdata["planet_id"]), {})
		if p.is_empty():
			return Vector3.ZERO
		return _planet_display_pos(str(p["star_id"]), p, sim_tick)
	if state == "TRANSIT":
		var dep_p: Dictionary = all_planets.get(str(sdata["depart_planet_id"]), {})
		var tgt_p: Dictionary = all_planets.get(str(sdata["target_planet_id"]), {})
		if dep_p.is_empty() or tgt_p.is_empty():
			return Vector3.ZERO
		var dep_star := str(dep_p["star_id"])
		var tgt_star := str(tgt_p["star_id"])
		if dep_star != tgt_star:
			if stars.has(dep_star) and stars.has(tgt_star):
				var a: Vector3 = stars[dep_star]["node"].position
				var b: Vector3 = stars[tgt_star]["node"].position
				return a + (b - a).normalized() * (1.0 + 8.0 * float(sdata.get("progress", 0.0)))
			return Vector3.ZERO
		var from_pos := _planet_display_pos(dep_star, dep_p, float(sdata["depart_tick"]))
		var to_pos := _planet_display_pos(tgt_star, tgt_p, float(sdata["arrival_tick"]))
		return from_pos.lerp(to_pos, float(sdata.get("progress", 0.0)))
	return Vector3.ZERO


func _render_space() -> void:
	for pid in planets:
		var info: Dictionary = planets[pid]
		info["node"].position = _planet_display_pos(selected_star, info["data"], sim_tick)
	var cam_pos := cam.global_position
	# Co-located ships stack their labels vertically (no pixel mush).
	var stack_count := {}
	for sid in ships:
		var entry: Dictionary = ships[sid]
		var pos := _ship_display_pos(entry["data"])
		var key := Vector2(round(pos.x * 20.0), round(pos.z * 20.0))
		var idx: int = stack_count.get(key, 0)
		stack_count[key] = idx + 1
		entry["node"].position = pos
		# Constant-ish screen size for ships and labels (owner: labels must
		# shrink on approach, not merge into pixel mush).
		var dist := cam_pos.distance_to(pos)
		var s: float = clampf(0.06 * dist, 0.9, 2.8)
		entry["node"].scale = Vector3(s, s, s)
		entry["label"].pixel_size = clamp(0.0009 * dist, 0.0025, 0.05)
		entry["label"].visible = dist > 1.2 and dist < 120.0
		entry["label"].position = Vector3(0, 0.3 + 0.14 * float(idx), 0)
		var state := str(entry["data"].get("state", ""))
		entry["flame"].visible = (
			state == "TRANSIT" and str(entry["data"].get("phase", "")) != "cruise"
		)
		if view_level == "system" and state != "":
			var trail: PackedVector3Array = entry["trail"]
			if trail.size() == 0 or trail[trail.size() - 1].distance_to(pos) > 0.005:
				trail.append(pos)
				while trail.size() > TRAIL_LEN:
					trail.remove_at(0)
				entry["trail"] = trail
	for pid in planets:
		var info: Dictionary = planets[pid]
		var dist := cam_pos.distance_to(info["node"].position)
		info["label"].pixel_size = clamp(0.0011 * dist, 0.003, 0.05)
		info["label"].visible = dist > 1.0
	for sid in stars:
		var spos: Vector3 = stars[sid]["node"].position
		var dist := cam_pos.distance_to(spos)
		stars[sid]["label"].pixel_size = clamp(0.0012 * dist, 0.004, 0.05)
	_draw_trails()
	_draw_plans()
	_draw_sun()


func _draw_trails() -> void:
	var im: ImmediateMesh = trails_mesh.mesh
	im.clear_surfaces()
	if view_level != "system":
		return
	for sid in ships:
		var entry: Dictionary = ships[sid]
		var trail: PackedVector3Array = entry["trail"]
		if trail.size() < 2:
			continue
		im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
		var col: Color = entry["color"]
		for i in trail.size():
			var f := float(i) / float(trail.size())
			im.surface_set_color(Color(col.r, col.g, col.b, 0.04 + 0.5 * f * f))
			im.surface_add_vertex(trail[i])
		im.surface_end()


func _draw_plans() -> void:
	var im: ImmediateMesh = plans_mesh.mesh
	im.clear_surfaces()
	for sid in ships:
		var entry: Dictionary = ships[sid]
		var sdata: Dictionary = entry["data"]
		if str(sdata.get("state", "")) != "TRANSIT":
			continue
		var cur: Vector3 = entry["node"].position
		var tgt_p: Dictionary = all_planets.get(str(sdata["target_planet_id"]), {})
		if tgt_p.is_empty():
			continue
		var tgt_star := str(tgt_p["star_id"])
		var aim: Vector3
		if view_level == "system" and tgt_star != str(sdata["star_id"]):
			var dep_star := _planet_star(str(sdata["depart_planet_id"]), str(sdata["star_id"]))
			if not stars.has(dep_star) or not stars.has(tgt_star):
				continue
			var a: Vector3 = stars[dep_star]["node"].position
			aim = a + (stars[tgt_star]["node"].position - a).normalized() * 9.0
		else:
			aim = _planet_display_pos(tgt_star, tgt_p, float(sdata["arrival_tick"]))
		var col: Color = entry["color"]
		im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
		im.surface_set_color(Color(col.r * 1.2, col.g * 1.2, col.b * 1.2, 0.8))
		im.surface_add_vertex(cur)
		im.surface_add_vertex(aim)
		im.surface_end()


func _draw_sun() -> void:
	if view_level == "system" and stars.has(selected_star):
		var spos: Vector3 = stars[selected_star]["node"].position
		sun.position = spos + Vector3(4, 10, 3)
		sun.look_at(cam_target, Vector3.UP)
		sun.light_energy = 1.0
	else:
		sun.light_energy = 0.5


# ======================= space HUD (fleet + ship card) =======================

func _upd_space_hud(d: Dictionary) -> void:
	var level_txt := "ГАЛАКТИКА" if view_level == "galaxy" else "СИСТЕМА"
	hud_status.text = "%s  |  ×%s  |  %s  |  зондов: %d" % [
		level_txt, _fmt_mult(multiplier), "ПАУЗА" if paused else "идёт", len(d["ships"]),
	]
	if selected_star != "" and stars.has(selected_star):
		var sel: Dictionary = stars[selected_star]["data"]
		hud_status.text += "  |  звезда: %s (%s)" % [str(sel["name"]), str(sel["spectral"])]
	if selected_planet != "" and all_planets.has(selected_planet):
		var p: Dictionary = all_planets[selected_planet]
		hud_status.text += "  |  планета: %s (%d°C)" % [
			str(p["name"]), int(round(float(p["temp_c"])))
		]

	var lines := ""
	if selected_ship != "" and ships.has(selected_ship):
		lines += _ship_card(ships[selected_ship]["data"])
	lines += "\nФлот:\n"
	for sid in ships:
		var sdata: Dictionary = ships[sid]["data"]
		var detail := ""
		match str(sdata["state"]):
			"TRANSIT":
				var left: float = float(sdata["arrival_tick"]) - sim_tick
				detail = "в полёте, ETA %s" % fmt_eta(left)
			"LANDED":
				detail = "добыча на %s" % str(sdata["planet_id"])
			"ORBITING":
				detail = "орбита %s" % str(sdata["planet_id"])
		lines += "  %s·п%d  топл %d/%d кг  груз %d кг  %s\n" % [
			str(sdata["id"]), int(sdata["gen"]),
			int(float(sdata["fuel_kg"])), int(float(sdata["fuel_cap_kg"])),
			int(float(sdata["hold_kg"])), detail,
		]
	hud_info.text = lines
	hud_units.text = ""


func _ship_card(s: Dictionary) -> String:
	"""Info card the owner asked for: click a probe -> everything about it."""
	var eta := ""
	if str(s["state"]) == "TRANSIT":
		eta = "\nETA: %s (тик %d)" % [
			fmt_eta(float(s["arrival_tick"]) - sim_tick), int(s["arrival_tick"])
		]
	return (
		"ЗОНД %s  [поколение %d]\n"
		+ "двигатель: %s (ue=%s км/с, тяга %s кН)\n"
		+ "скорость: %s км/с  [%s]\n"
		+ "фаза: %s\n"
		+ "топливо: %d/%d кг  |  груз: %d/%d кг  |  масса: %s кг\n"
		+ "потомков построено: %d%s"
	) % [
		str(s["id"]), int(s["gen"]),
		str(s["engine"]), str(s["exhaust_velocity_kms"]), str(s["thrust_kn"]),
		str(s["speed_kms"]), str(s["speed_reference"]),
		str(s["phase"]),
		int(float(s["fuel_kg"])), int(float(s["fuel_cap_kg"])),
		int(float(s["hold_kg"])), int(float(s["hold_cap_kg"])), str(s["mass_kg"]),
		int(s["children"]), eta,
	]


# ======================= surface (mercator + 3D close-up) =======================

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
	_build_mercator()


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
		return
	paused = bool(d.get("paused", false))
	tps = float(d.get("tps", 20.0))
	multiplier = float(d.get("multiplier", 60.0))
	btn_pause.text = "Продолжить" if paused else "Пауза"
	_last_units = d["units"]
	_last_wrecks = d.get("wrecks", [])
	if not surface_show_3d:
		_sync_map_markers(_last_units, _last_wrecks)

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
	sun.position = Vector3(0, 30, 0)
	_sync_wrecks(d.get("wrecks", []))
	_upd_surface_hud(d)


func _upd_surface_hud(d: Dictionary) -> void:
	hud_status.text = "%s — %s  |  %s  |  ×%s" % [
		str(d.get("star_name", "")), str(d.get("planet_name", "")),
		"ПАУЗА" if paused else "идёт", _fmt_mult(multiplier),
	]
	var txt := ""
	var stored: Dictionary = d["stored_kg"]
	var kinds := stored.keys()
	kinds.sort()
	for k in kinds:
		txt += "%s %.0f кг   " % [str(k), float(stored[k])]
	txt += "\n"
	for u in d["units"]:
		var epct := int(round(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])))
		txt += "%s  %-9s  E %3d%%   груз %3.0f/%3.0f кг   добыто %4.0f кг\n" % [
			str(u["id"]), str(u["state"]), epct, float(u["cargo_kg"]),
			float(u["cargo_cap_kg"]), float(u["mined_total_kg"]),
		]
	hud_info.text = txt
	hud_units.text = ""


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


# ======================= input =======================

func _navigate_keys(delta: float) -> void:
	var speed := cam_dist * 0.9 * delta
	var moved := false
	var dir := _cam_dir()
	var right := Vector3(dir.z, 0.0, -dir.x).normalized()
	var fwd := Vector3(-dir.x, 0.0, -dir.z).normalized()
	if Input.is_physical_key_pressed(KEY_W) or Input.is_physical_key_pressed(KEY_UP):
		cam_target += fwd * speed
		moved = true
	if Input.is_physical_key_pressed(KEY_S) or Input.is_physical_key_pressed(KEY_DOWN):
		cam_target -= fwd * speed
		moved = true
	if Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT):
		cam_target -= right * speed
		moved = true
	if Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT):
		cam_target += right * speed
		moved = true
	if moved:
		_update_cam_transform()


func _unhandled_input(event: InputEvent) -> void:
	if mode == "surface" and not surface_show_3d and map_panel.visible:
		_map_input(event)
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
			if mode == "space":
				_pick_at(event.position)
		elif event.button_index == MOUSE_BUTTON_WHEEL_UP:
			if mode == "space":
				cam_dist = clampf(cam_dist * 0.88, 1.2, 420.0)
				_update_cam_transform()
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			if mode == "space":
				cam_dist = clampf(cam_dist * 1.14, 1.2, 420.0)
				_update_cam_transform()
		elif event.button_index == MOUSE_BUTTON_RIGHT:
			orbiting = event.pressed
		elif event.button_index == MOUSE_BUTTON_MIDDLE:
			panning = event.pressed
	elif event is InputEventMouseMotion and (orbiting or panning) and mode == "space":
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
		elif event.keycode == KEY_ESCAPE:
			if mode == "surface":
				if surface_show_3d:
					surface_show_3d = false
					btn_map3d.text = "3D"
					_apply_surface_layout()
				else:
					_send({"type": "view_planet", "planet_id": null})
			elif view_level == "system":
				_switch_level("galaxy")


func _pick_at(screen_pos: Vector2) -> void:
	"""Select: ships first (info card), then planets, then stars."""
	var best := ""
	var best_kind := ""
	var best_dist := PICK_RADIUS_PX
	for sid in ships:
		var pos: Vector3 = ships[sid]["node"].position
		if cam.is_position_behind(pos):
			continue
		var d: float = cam.unproject_position(pos).distance_to(screen_pos)
		if d < best_dist:
			best = sid
			best_kind = "ship"
			best_dist = d
	if view_level == "system":
		for pid in planets:
			var ppos: Vector3 = planets[pid]["node"].position
			if cam.is_position_behind(ppos):
				continue
			var d: float = cam.unproject_position(ppos).distance_to(screen_pos)
			if d < best_dist:
				best = pid
				best_kind = "planet"
				best_dist = d
	for sid in star_order:
		var pos: Vector3 = stars[sid]["node"].position
		if cam.is_position_behind(pos):
			continue
		var d: float = cam.unproject_position(pos).distance_to(screen_pos)
		if d < best_dist:
			best = sid
			best_kind = "star"
			best_dist = d
	if best_kind == "ship":
		selected_ship = best
	elif best_kind == "planet":
		selected_planet = best
		selected_ship = ""
	elif best_kind == "star":
		selected_ship = ""
		if view_level == "system" and best == selected_star:
			_switch_level("galaxy")
		else:
			_select_star(best)


func _cam_dir() -> Vector3:
	return Vector3(
		cos(cam_pitch) * sin(cam_yaw), sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)
	)


func _update_cam_transform() -> void:
	if cam == null:
		return
	cam.position = cam_target + _cam_dir() * cam_dist
	cam.look_at(cam_target, Vector3.UP)
