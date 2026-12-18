extends Node3D
## N26-A (TZ-PROBE-BLUEPRINT «Ночь 26», owner bugs 2026-12-19): the ISOLATED
## blueprint 3D viewer. The old inline stack shared the main viewport's
## World3D/RenderingServer scenario (SubViewport.own_world_3d defaulted to
## false), so the geometry rendered from the MAIN world at the origin —
## «чертёж посреди солнца» — and survived the card close. This scene is
## instantiated INSIDE the card's SubViewport, which the host (main.gd) sets
## own_world_3d = true on: the stack physically cannot leak into the main
## world, and the main scene cannot bleed in.
##
## The second owner verdict («модель — одна сплошная колонна», «сделай
## нормальную модель на основе существующих технологий»): every stage is a
## SEPARATE readable body, all geometry strictly from the published
## `blueprint` telemetry (I-8: display arithmetic only, zero sim logic):
##   stage cylinder HEIGHT  -> stage (cluster+tank+structure) mass share
##                             of the attached dry total (BP3D_H_TOTAL)
##   stage RADIUS           -> sqrt of the stage's dry mass vs the HEAVIEST
##                             stage (linear size ~ sqrt(mass) at a fixed
##                             density -- documented display convention)
##   interstage collar      -> a wider ring at every joint except the
##                             bottom (the joint reads as a joint)
##   engine bells           -> COUNT = engines_n (BP3D_BELL_CAP drawn),
##                             ring layout of _bp3d_bell_positions
##   tank fill              -> inner translucent cylinder of height
##                             h * propellant/(m+propellant): the stage's
##                             propellant mass fraction, propellant low
##   bus                    -> role colour + panel wings of TOTAL area
##                             panels_m2 (linear size ~ sqrt of area,
##                             2.5:1 aspect, BP3D_PANEL_UNIT_PER_M) +
##                             the parabolic HGA dish by comms.dish_m
##                             (Voyager-class X-band) + rover_count boxes
##                             + reactor_blocks cylinders on the skirt
## StandardMaterial3D only (no custom shaders) so the headless dummy
## driver constructs the scene cleanly. The engineering grid floor, the
## dark Environment and the slow spin are drawing dressing, not data.

const BP3D_H_TOTAL := 2.2      # whole attached dry mass, in viewport units
const BP3D_GAP := 0.16         # interstage gap: bells + collar stay readable
const BP3D_BELL_CAP := 16      # bells drawn; engines_n always in the menu
const BP3D_ROVER_CAP := 12    # rovers drawn; rover_count always in the menu
const BP3D_REACTOR_CAP := 8   # reactor blocks drawn; count in the menu
const BP3D_PANELS_REF_M2 := 100.0  # genome catalog's own PANELS_M2_MIN,
                                   # drawn when panels_m2 == 0 (the menu
                                   # marks it «референсная»)
const BP3D_PANEL_UNIT_PER_M := 0.03  # display fit for sqrt(area) metres
const BP3D_DISH_UNIT_PER_M := 0.05    # display fit for the dish DIAMETRE
const BP3D_HIDE_FACTOR := 0.2        # hidden stage: alpha ~0.15-0.25

# Palette: hull roles, propellant, panels, dish, rovers, reactors -- every
# subsystem reads as its own material (owner: engineering minimalism, no
# decorative elements that are not in the data).
const COL_HULL_BOOSTER := Color(0.52, 0.58, 0.72)
const COL_HULL_BUS := Color(0.80, 0.62, 0.30)
const COL_FILL := Color(0.30, 0.62, 0.95)
const COL_PANEL := Color(0.16, 0.24, 0.42)
const COL_DISH := Color(0.86, 0.88, 0.93)
const COL_ROVER := Color(0.72, 0.52, 0.28)
const COL_REACTOR := Color(0.34, 0.38, 0.34)
const COL_RING := Color(0.30, 0.34, 0.44)
const COL_BELL := Color(0.20, 0.19, 0.20)

var cam: Camera3D
var stack_root: Node3D
var stage_nodes: Array = []    # per-stage Node3D, bottom-up (index 0 first)
var bells_drawn: Array = []    # per-stage drawn bell count (cap-honest)
var rovers_drawn := -1         # the bus's drawn rovers (-1 = no bus extras)
var reactors_drawn := -1       # the bus's drawn reactor blocks


func _ready() -> void:
        # Dark engineering background + ambient lift: with own_world_3d the
        # SubViewport owns an EMPTY world, so the Environment rides the
        # camera (the world carries none).
        var env := Environment.new()
        env.background_mode = Environment.BG_COLOR
        env.background_color = Color(0.024, 0.03, 0.052)
        env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
        env.ambient_light_color = Color(0.24, 0.28, 0.40)
        env.ambient_light_energy = 0.55
        cam = Camera3D.new()
        cam.fov = 45.0
        cam.environment = env
        add_child(cam)
        # In-tree before look_at (the call walks the global transform);
        # a slight orbit angle, elevated ~25 deg, yaw ~50 deg.
        cam.position = Vector3(3.5, 1.9, 3.0)
        cam.look_at(Vector3(0.0, 1.12, 0.0), Vector3.UP)
        # Key + fill light (no shadows: the headless dummy driver must
        # stay cheap; the collar/relief reads by material contrast).
        var key := DirectionalLight3D.new()
        key.rotation_degrees = Vector3(-52.0, 28.0, 0.0)
        key.light_energy = 1.3
        add_child(key)
        var fill := OmniLight3D.new()
        fill.position = Vector3(-2.6, 1.4, 2.2)
        fill.omni_range = 9.0
        fill.light_energy = 0.55
        add_child(fill)
        _build_floor()
        stack_root = Node3D.new()
        stack_root.name = "StackRoot"
        add_child(stack_root)


## Engineering grid floor: a procedurally drawn texture (pure display
## dressing; nothing here reads telemetry).
func _build_floor() -> void:
        var img := Image.create(512, 512, false, Image.FORMAT_RGBA8)
        var bg := Color(0.05, 0.06, 0.095)
        var line := Color(0.13, 0.17, 0.26)
        var axis := Color(0.18, 0.24, 0.36)
        img.fill(bg)
        for k in 16:
                var p := k * 32
                for i in 512:
                        img.set_pixel(i, p, line)
                        img.set_pixel(p, i, line)
        for i in 512:
                img.set_pixel(i, 256, axis)
                img.set_pixel(256, i, axis)
        var floor := MeshInstance3D.new()
        var pm := PlaneMesh.new()
        pm.size = Vector2(6.0, 6.0)
        floor.mesh = pm
        var fm := StandardMaterial3D.new()
        fm.albedo_texture = ImageTexture.create_from_image(img)
        fm.roughness = 0.9
        floor.material_override = fm
        floor.position = Vector3(0.0, -0.34, 0.0)
        add_child(floor)


func _bp_mat(col: Color, metallic := 0.25, rough := 0.55,
                alpha := 1.0) -> StandardMaterial3D:
        var m := StandardMaterial3D.new()
        m.albedo_color = Color(col.r, col.g, col.b, alpha)
        if alpha < 1.0:
                m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
        m.metallic = metallic
        m.roughness = rough
        return m


func _bp3d_bell_positions(n: int, r: float) -> Array:
        # Ring layout of the engine cluster: 1 centre; up to 8 on one
        # ring; beyond that two rings (outer rim + inner ring). Pure
        # display geometry — the COUNT stays engines_n.
        var out: Array = []
        if n <= 0:
                return out
        if n == 1:
                out.append(Vector3(0, 0, 0))
                return out
        var outer := n
        var inner := 0
        if n > 8:
                outer = int(ceil(float(n) * 0.625))
                inner = n - outer
        for k in outer:
                var ang := TAU * float(k) / float(outer)
                out.append(Vector3(cos(ang) * r * 0.68, 0.0, sin(ang) * r * 0.68))
        for k2 in inner:
                var ang2 := TAU * float(k2) / float(inner) + 0.3
                out.append(Vector3(cos(ang2) * r * 0.32, 0.0, sin(ang2) * r * 0.32))
        return out


## Parabolic HGA dish (Voyager-class, comms.dish_m): an ArrayMesh
## paraboloid of revolution y = depth*(rho)^2 with analytic normals.
## CULL_DISABLED: the concave face is the antenna, the convex face is the
## backing -- both read. No custom shaders, StandardMaterial3D only.
func _dish_mesh(radius: float, depth: float) -> ArrayMesh:
        var seg := 24
        var rings := 6
        var st := SurfaceTool.new()
        st.begin(Mesh.PRIMITIVE_TRIANGLES)
        var k := depth / maxf(radius * radius, 0.0001)
        for r in rings:
                var t0 := float(r) / float(rings)
                var t1 := float(r + 1) / float(rings)
                for s in seg:
                        var a0 := TAU * float(s) / float(seg)
                        var a1 := TAU * float(s + 1) / float(seg)
                        var quad := [Vector2(t0, a0), Vector2(t0, a1),
                                Vector2(t1, a1), Vector2(t1, a0)]
                        for q in range(4):
                                var v0: Vector2 = quad[q]
                                var v1: Vector2 = quad[(q + 1) % 4]
                                var v2: Vector2 = quad[(q + 2) % 4]
                                for v in [v0, v1, v2]:
                                        var rho: float = v.x
                                        var ang: float = v.y
                                        var px := radius * rho * cos(ang)
                                        var pz := radius * rho * sin(ang)
                                        var py := depth * rho * rho
                                        var nrm := Vector3(
                                                -2.0 * k * px, 1.0,
                                                -2.0 * k * pz).normalized()
                                        st.set_normal(nrm)
                                        st.add_vertex(Vector3(px, py, pz))
        return st.commit()


func clear_stack() -> void:
        for c in stage_nodes:
                c.queue_free()
        stage_nodes.clear()
        bells_drawn.clear()
        rovers_drawn = -1
        reactors_drawn = -1


## Rebuilds the whole stack from the published telemetry. Caller owns the
## change signature; the meshes here are rebuilt only on real shape change
## (closing the card keeps them -- reopening must not flash).
func build_stack(stages: Array, bus: Dictionary,
                mass_list: Array, sum_mass: float) -> void:
        clear_stack()
        var m_max := 0.0
        for m in mass_list:
                m_max = maxf(m_max, float(m))
        # --- the stack, bottom-up: stage 0 (the launch stage) at y=0 ---
        var y := 0.0
        for i in stages.size():
                var st: Dictionary = stages[i]
                var m_i: float = float(mass_list[i])
                # Height by mass share (display floor: a stage must stay
                # visible even at a tiny share).
                var h := maxf(BP3D_H_TOTAL * m_i / maxf(sum_mass, 0.001), 0.10)
                # Radius: linear size ~ sqrt(mass) at a fixed density --
                # heavier stages read THICKER (documented convention).
                var r := clampf(0.30 * sqrt(m_i / maxf(m_max, 0.001)),
                        0.10, 0.30)
                var is_bus := str(st.get("role", "")) == "bus"
                var node := Node3D.new()
                node.position = Vector3(0, y, 0)
                stack_root.add_child(node)
                stage_nodes.append(node)
                var hull_col := COL_HULL_BOOSTER
                if is_bus:
                        hull_col = COL_HULL_BUS
                var cyl := MeshInstance3D.new()
                var cm := CylinderMesh.new()
                cm.top_radius = r
                cm.bottom_radius = r
                cm.height = h
                cm.radial_segments = 28
                cyl.mesh = cm
                cyl.material_override = _bp_mat(hull_col, 0.3, 0.5)
                cyl.set_meta("a0", 1.0)
                cyl.position = Vector3(0, h * 0.5, 0)
                node.add_child(cyl)
                # Interstage collar: a wider ring at every joint except the
                # bottom stage's -- the joint reads as a separate ring, the
                # stack is never one plain column.
                if i > 0:
                        var ring := MeshInstance3D.new()
                        var rm := CylinderMesh.new()
                        rm.top_radius = r * 1.12 + 0.02
                        rm.bottom_radius = r * 1.12 + 0.02
                        rm.height = 0.06
                        rm.radial_segments = 28
                        ring.mesh = rm
                        ring.material_override = _bp_mat(COL_RING, 0.5, 0.4)
                        ring.set_meta("a0", 1.0)
                        ring.position = Vector3(0, 0.01, 0)
                        node.add_child(ring)
                # Engine bells under the stage (COUNT = engines_n, capped;
                # the interstage gap keeps them visible for upper stages).
                var n_bells := int(_bp_f(st.get("engines_n", 1)))
                var n_drawn := mini(maxi(n_bells, 0), BP3D_BELL_CAP)
                bells_drawn.append(n_drawn)
                for pos_v in _bp3d_bell_positions(n_drawn, r):
                        var pbell: Vector3 = pos_v
                        var bell := MeshInstance3D.new()
                        var bm := CylinderMesh.new()
                        bm.top_radius = 0.035
                        bm.bottom_radius = 0.075
                        bm.height = 0.09
                        bm.radial_segments = 12
                        bell.mesh = bm
                        bell.material_override = _bp_mat(COL_BELL, 0.7, 0.4)
                        bell.set_meta("a0", 1.0)
                        bell.position = Vector3(pbell.x, -0.05, pbell.z)
                        node.add_child(bell)
                # Tank fill: the stage's propellant mass fraction as an
                # inner translucent cylinder (propellant sits low).
                var prop := _bp_f(st.get("propellant_cap_kg"))
                var fill_h := h * clampf(
                        prop / maxf(prop + m_i, 0.001), 0.0, 1.0)
                if fill_h > 0.02:
                        var fill := MeshInstance3D.new()
                        var fmesh := CylinderMesh.new()
                        fmesh.top_radius = r * 0.72
                        fmesh.bottom_radius = r * 0.72
                        fmesh.height = fill_h
                        fmesh.radial_segments = 20
                        fill.mesh = fmesh
                        fill.material_override = _bp_mat(COL_FILL, 0.1, 0.3, 0.38)
                        fill.set_meta("a0", 0.38)
                        fill.position = Vector3(0, fill_h * 0.5, 0)
                        node.add_child(fill)
                # The bus carries the mission hardware: panel wings, the
                # HGA dish, rovers, reactor blocks.
                if is_bus:
                        _build_bus_extras(node, bus, r, h)
                y += h + BP3D_GAP


func _build_bus_extras(node: Node3D, bus: Dictionary, r: float,
                h: float) -> void:
        # Panel wings of TOTAL area panels_m2: a thin sheet of area A has a
        # characteristic side sqrt(A); aspect 2.5:1, one plane per wing
        # (panels_m2 / 2 each) -- the linear size honestly scales with
        # sqrt of the published area.
        var pm := _bp_f(bus.get("panels_m2"))
        if pm <= 0.0:
                pm = BP3D_PANELS_REF_M2
        var side_m := sqrt(2.5 * pm * 0.5)
        var w := clampf(side_m * BP3D_PANEL_UNIT_PER_M, 0.30, 1.60)
        for wing_f in [-1.0, 1.0]:
                var panel := MeshInstance3D.new()
                var pmesh := BoxMesh.new()
                pmesh.size = Vector3(w, 0.02, w / 2.5)
                panel.mesh = pmesh
                panel.material_override = _bp_mat(COL_PANEL, 0.5, 0.35)
                panel.set_meta("a0", 1.0)
                panel.position = Vector3(
                        wing_f * (r + w * 0.5), h * 0.5, 0.0)
                node.add_child(panel)
        # The telecom dish: diameter by comms.dish_m (Voyager-class HGA),
        # opening tilted up-out so the parabola reads from the orbit view.
        var comms: Dictionary = bus.get("comms", {})
        var dish_d := _bp_f(comms.get("dish_m"))
        if dish_d > 0.0:
                var dish_r := clampf(dish_d * BP3D_DISH_UNIT_PER_M, 0.10, 0.45)
                var dish := MeshInstance3D.new()
                dish.mesh = _dish_mesh(dish_r, dish_r * 0.35)
                var dm := _bp_mat(COL_DISH, 0.7, 0.3)
                dm.cull_mode = BaseMaterial3D.CULL_DISABLED
                dish.material_override = dm
                dish.set_meta("a0", 1.0)
                dish.position = Vector3(0.0, h + 0.03, 0.0)
                dish.rotation = Vector3(deg_to_rad(-22.0), deg_to_rad(30.0), 0.0)
                node.add_child(dish)
        # Rovers on the skirt: boxes by rover_count, drawn count capped.
        var n_rovers := int(_bp_f(bus.get("rover_count")))
        var n_rdrawn := mini(maxi(n_rovers, 0), BP3D_ROVER_CAP)
        rovers_drawn = n_rdrawn
        for k in n_rdrawn:
                var ang := TAU * float(k) / float(maxi(n_rdrawn, 1))
                var rover := MeshInstance3D.new()
                var rmesh := BoxMesh.new()
                rmesh.size = Vector3(0.09, 0.055, 0.12)
                rover.mesh = rmesh
                rover.material_override = _bp_mat(COL_ROVER, 0.2, 0.6)
                rover.set_meta("a0", 1.0)
                rover.position = Vector3(
                        cos(ang) * (r + 0.09), 0.03,
                        sin(ang) * (r + 0.09))
                node.add_child(rover)
        # Reactor blocks on the skirt (above the rover ring, half-step
        # offset so the two skirt belts never overlap): cylinders by
        # reactor_blocks, drawn count capped.
        var n_react := int(_bp_f(bus.get("reactor_blocks")))
        var n_ract := mini(maxi(n_react, 0), BP3D_REACTOR_CAP)
        reactors_drawn = n_ract
        for k2 in n_ract:
                var ang2 := TAU * (float(k2) + 0.5) / float(maxi(n_ract, 1))
                var re := MeshInstance3D.new()
                var rem := CylinderMesh.new()
                rem.top_radius = 0.045
                rem.bottom_radius = 0.045
                rem.height = 0.09
                rem.radial_segments = 10
                re.mesh = rem
                re.material_override = _bp_mat(COL_REACTOR, 0.55, 0.45)
                re.set_meta("a0", 1.0)
                re.position = Vector3(
                        cos(ang2) * (r + 0.085), h * 0.35,
                        sin(ang2) * (r + 0.085))
                node.add_child(re)


## A null-safe float read (a uniform ship publishes null tank_shell).
func _bp_f(v) -> float:
        if v is float or v is int:
                return float(v)
        return 0.0


## The stage hide-toggle (owner: «кнопка скрыть, чтобы ступень стала
## полупрозрачной, и смотреть ступени по отдельности»): every mesh of the
## stage goes TRANSPARENCY_ALPHA at ~0.15-0.25; the toggle-off restores
## each material's own base alpha (the tank fill stays translucent).
func set_stage_hidden(idx: int, hidden: bool) -> void:
        if idx < 0 or idx >= stage_nodes.size():
                return
        for c in stage_nodes[idx].get_children():
                if c is MeshInstance3D:
                        var mat = (c as MeshInstance3D).material_override
                        if mat is StandardMaterial3D:
                                var m3: StandardMaterial3D = mat
                                var a0: float = (c as MeshInstance3D).get_meta("a0", 1.0)
                                if hidden:
                                        m3.albedo_color.a = clampf(
                                                a0 * BP3D_HIDE_FACTOR, 0.05, 0.25)
                                        m3.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
                                else:
                                        m3.albedo_color.a = a0
                                        m3.transparency = (
                                                BaseMaterial3D.TRANSPARENCY_ALPHA
                                                if a0 < 0.999
                                                else BaseMaterial3D.TRANSPARENCY_DISABLED)


## The hull (first child) material alpha of a stage -- the CLIENT-1 pin
## target: 1.0 when shown, < 0.5 when hidden, 1.0 again after the second
## press.
func stage_hull_alpha(idx: int) -> float:
        if idx < 0 or idx >= stage_nodes.size():
                return -1.0
        var hull: Node = stage_nodes[idx].get_child(0)
        if hull is MeshInstance3D \
                        and (hull as MeshInstance3D).material_override is StandardMaterial3D:
                return ((hull as MeshInstance3D).material_override as StandardMaterial3D).albedo_color.a
        return -1.0
