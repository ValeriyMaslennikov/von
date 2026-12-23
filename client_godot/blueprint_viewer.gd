extends Node3D
## N27-A (night 27; the owner's verdict on the night-26 model: «модели
## ступеней просто ужасные. просто выглядят как какие-то куски фигур. это
## вообще не похоже на космический корабль»): the blueprint 3D model
## REBUILT so the stack reads as a real multi-stage launch vehicle /
## interstellar probe. Every hull-class shape is now a BODY OF REVOLUTION
## turned by ONE lathe primitive (_lathe_mesh) from the published
## `blueprint` telemetry (I-8: display arithmetic only, zero sim logic),
## and every engine family module follows its REAL reference hardware
## from vnp_sim/universe/propulsion.py ENGINES (RS-25 bells, NEXT-C
## thruster walls, NERVA quad pods, the Orion pusher plate, fusion coil
## nozzles, IKAROS sails).
##
## Telemetry -> geometry (display conventions; mass_list = cluster +
## tank_shell + structure per stage, published by main.gd):
##   stage HEIGHT h      -> stage mass share of the attached dry total
##                          (BP3D_H_TOTAL, the night-26 convention kept)
##   stage RADIUS r       -> sqrt(mass vs the HEAVIEST stage) at a fixed
##                          density (kept); display floor 0.10..0.30
##   tank body            -> lathe barrel with ELLIPTICAL DOME caps
##                          (dome ~0.25*r) -- a real propellant tank, not
##                          a flat-ended cylinder
##   propellant fill     -> inner dome-capped barrel at 0.72*r, height
##                          fraction prop/(prop+dry), blue alpha 0.38,
##                          drawn only if the fraction > 0.02 (kept)
##   thrust skirt        -> lathe frustum r -> 1.16*r at the bottom of
##                          EVERY stage: the engine modules sit inside a
##                          real thrust structure (dome hidden inside it)
##   interstage adapter  -> lathe frustum (lower stage r -> upper stage r)
##                          at every joint, belongs to the UPPER stage's
##                          node so hiding a stage hides its adapter too;
##                          mechanism_kg > 0 adds the thin amber sep band
##   engine modules      -> BY FAMILY (below), COUNT = engines_n capped
##                          at BP3D_BELL_CAP, ring layout of
##                          _bp3d_bell_positions (kept)
##   bus                 -> warm-white hull + OGIVE nose fairing (tangent
##                          ogive to 1.7*r) + solar wings of TOTAL area
##                          panels_m2 (BP3D_PANEL_UNIT_PER_M kept) with a
##                          procedural cell texture + the parabolic HGA
##                          dish by comms.dish_m on a mast that clears
##                          the nose (Voyager-class) + rovers + reactors
##   camera fit          -> ONE uniform display scale on stack_root when
##                          the whole stack exceeds BP3D_FIT_H (pure
##                          dressing; camera, floor and lights unchanged)
##
## Engine module families (reference hardware, propulsion.ENGINES):
##   chemical        RS-25: lathe bell (chamber -> throat -> parabolic
##                    flare to 0.22*r) + gimbal ring + turbopump box
##   nuclear-thermal NERVA quad pod: 2x2 small bells under a common
##                    graphite shield disc, one pod per module
##   electric-ion    NEXT-C wall: rectangular plate (w ~ 1.4*r for a
##                    single module) with a grid of small cylindrical
##                    thruster heads (BP3D_ION_HEAD_CAP drawn) + exit discs
##   nuclear-pulse   Orion pusher: wide flat disc (1.5*r) + two stacked
##                    torus shock-absorber rings up to the tank
##   fusion          magnetic nozzle: open truncated cone flaring UPWARD
##                    (CULL_DISABLED) + 3 emissive cyan coil rings
##   solar-sail      IKAROS folded membrane: 4 thin quads rotated 45 deg
##                    alternately + 4 diagonal booms -- the sail sits as
##                    the whole stage (no bells; bells_drawn stays 0)
##   unknown         the simple bell fallback
##
## N28-A (night 28; owner directive: continue the visual polish):
##   externals      honest plumbing runs as DISPLAY CONVENTIONS (the
##                  accepted stringer-rib precedent), each tied to a
##                  published field: feed lines ONLY on decomposed
##                  stages (tank_shell_kg published; a uniform legacy
##                  mass has no tank->engine topology to trace), the
##                  bus harness ring on role "bus" (the published bus
##                  block it serves), umbilical connectors only where
##                  mechanism_kg > 0 publishes the separation hardware.
##                  See _build_plumbing / _build_interstage.
##   pulse store    for the nuclear-pulse family propellant_cap_kg IS
##                  the pulse charge store: a magazine DRUM between the
##                  pusher assembly and the tank, sized by the SAME
##                  sqrt-mass-share rule that sizes the stage radii;
##                  discrete pulse units are NOT drawn (the catalog
##                  publishes no unit mass -- inventing one is
##                  forbidden). See _mk_orion_pusher.
##   engine tracts  deeper STATIC exhaust hardware: an interior surface
##                  + throat ring inside the chemical bells (plus the
##                  gimbal block), channel rings in the NERVA pod
##                  bells, a merged emissive grid stack under the ion
##                  wall heads, separated fusion coil rings. NO plume,
##                  NO exhaust jet, NO animation: the burn FACT is not
##                  in the blueprint payload, so a live exhaust would
##                  be decor without data (the night-27 convention).
##
## StandardMaterial3D only (no shaders -- the headless dummy driver must
## construct the scene cleanly). set_stage_hidden walks the stage subtree
## RECURSIVELY (modules nest Node3D clusters -> meshes). The slow spin and
## the hide-toggle menu live in main.gd; the meshes rebuild only on a
## real telemetry change (the caller's signature).

const BP3D_H_TOTAL := 2.2      # whole attached dry mass, in viewport units
const BP3D_GAP := 0.13         # interstage gap: bells peek, stages still
                              # read CONNECTED (the VLM pass called the
                              # night-26 0.16 gap "an exploded view")
const BP3D_BELL_CAP := 16      # engine modules drawn; engines_n in menu
const BP3D_ROVER_CAP := 12    # rovers drawn; rover_count in the menu
const BP3D_REACTOR_CAP := 8   # reactor blocks drawn; count in the menu
const BP3D_ION_HEAD_CAP := 14  # NEXT-C heads drawn per wall module
const BP3D_PANELS_REF_M2 := 100.0  # genome catalog's own PANELS_M2_MIN,
                                   # drawn when panels_m2 == 0 (the menu
                                   # marks it «референсная»)
const BP3D_PANEL_UNIT_PER_M := 0.03  # display fit for sqrt(area) metres
const BP3D_DISH_UNIT_PER_M := 0.05    # display fit for the dish DIAMETRE
const BP3D_HIDE_FACTOR := 0.2        # hidden stage: alpha ~0.15-0.25
const BP3D_FIT_H := 2.9      # camera-fit ceiling for the whole stack

# Palette (owner: engineering minimalism; every subsystem reads as its
# own material, nothing that is not in the data).
const COL_HULL_BOOSTER := Color(0.74, 0.76, 0.80)   # metallic 0.15 rough 0.42
const COL_HULL_BUS := Color(0.82, 0.78, 0.70)       # warm-white hull paint
const COL_FILL := Color(0.30, 0.62, 0.95)            # propellant, alpha 0.38
const COL_INTERSTAGE := Color(0.38, 0.40, 0.44)     # metallic 0.4
const COL_MECH_BAND := Color(0.85, 0.62, 0.25)      # separation band, amber
const COL_BELL := Color(0.12, 0.12, 0.13)           # near-black, metallic 0.9
const COL_ION_WALL := Color(0.55, 0.60, 0.68)       # metallic 0.5
const COL_DISH := Color(0.86, 0.88, 0.93)           # X-band reflector
const COL_ROVER_FOIL := Color(0.80, 0.60, 0.25)    # kapton, metallic 0.5
const COL_REACTOR := Color(0.25, 0.27, 0.30)        # radiators, metallic 0.7
const COL_SHIELD := Color(0.35, 0.36, 0.38)         # NERVA graphite shield
const COL_STEEL := Color(0.62, 0.64, 0.68)          # gimbals/pusher/booms
const COL_SAIL := Color(0.85, 0.65, 0.28)           # aluminized polyimide
const COL_COIL := Color(0.30, 0.92, 0.95)           # fusion coil emission
const COL_WHEEL := Color(0.20, 0.21, 0.23)          # rover wheels
const COL_PIPE := Color(0.50, 0.52, 0.56)           # N28-A plumbing runs
const COL_DRUM := Color(0.44, 0.43, 0.41)          # N28-A pulse-store drum

var cam: Camera3D
var stack_root: Node3D
var stage_nodes: Array = []    # per-stage Node3D, bottom-up (index 0 first)
var built_top_y := 0.0         # N27: the drawn stack's top (post fit-scale),
                               # the shot harness's detail framing reads it
var bells_drawn: Array = []    # per-stage drawn module count (cap-honest;
                               # 0 for the sail -- no bells exist there)
var stage_reactors_drawn: Array = []
                               # N39-C: per-stage drawn LOCAL reactor
                               # blocks (B-10 telemetry; the menu adds
                               # the cap-honest «показаны N»)
var rovers_drawn := -1         # the bus's drawn rovers (-1 = no bus extras)
var reactors_drawn := -1       # the bus's drawn reactor blocks
var _cell_tex: ImageTexture    # the procedural solar-cell texture (1 build)


func _ready() -> void:
        # Dark engineering background + ambient lift: with own_world_3d the
        # SubViewport owns an EMPTY world, so the Environment rides the
        # camera (the world carries none).
        var env := Environment.new()
        env.background_mode = Environment.BG_COLOR
        # N28 visual round 6: DE-BLUE grade -- pixel analysis showed 25%
        # of the stack blue-dominant (blue ambient + blue rim + blue
        # background): a neutral dark stage reads as metal, a blue-graded
        # one reads as "aquarium glass" to a VLM eye.
        env.background_color = Color(0.030, 0.032, 0.036)
        env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
        # N28 visual round 5: the shadowed barrel flank read as DARK NAVY
        # and four VLM rounds called it "a glass drum you see into" (the
        # fill-experiment proved the inner mesh irrelevant: the shadow
        # was the glass). Lift and neutralize the ambient so the unlit
        # flank reads LIGHT GREY rolled steel.
        env.ambient_light_color = Color(0.38, 0.38, 0.38)
        env.ambient_light_energy = 0.70
        cam = Camera3D.new()
        cam.fov = 45.0
        cam.environment = env
        add_child(cam)
        # In-tree before look_at (the call walks the global transform);
        # a slight orbit angle, elevated ~25 deg, yaw ~50 deg.
        cam.position = Vector3(3.5, 1.9, 3.0)
        cam.look_at(Vector3(0.0, 1.12, 0.0), Vector3.UP)
        # Key + fill light (no shadows: the headless dummy driver must
        # stay cheap; the relief reads by material contrast).
        var key := DirectionalLight3D.new()
        key.rotation_degrees = Vector3(-52.0, 28.0, 0.0)
        key.light_energy = 1.55
        add_child(key)
        var fill := OmniLight3D.new()
        fill.position = Vector3(-2.6, 1.4, 2.2)
        fill.omni_range = 9.0
        fill.light_energy = 0.55
        add_child(fill)
        # N28 round 5: the counter fill -- the far flank of the barrels
        # was the "glass" dark side; a soft opposite fill makes every
        # azimuth read solid metal.
        var fill2 := OmniLight3D.new()
        fill2.position = Vector3(2.6, 1.0, -2.4)
        fill2.omni_range = 9.0
        fill2.light_energy = 0.42
        add_child(fill2)
        # N27 visual pass: a cool RIM light from behind-left lifts the
        # silhouette off the dark background (the flat-matte read).
        var rim := DirectionalLight3D.new()
        rim.rotation_degrees = Vector3(-38.0, 205.0, 0.0)
        rim.light_energy = 0.75
        rim.light_color = Color(0.95, 0.93, 0.88)
        add_child(rim)
        _build_floor()
        # N28 visual round 2: the DISPLAY PEDESTAL -- an engineering-card
        # convention: the vehicle stands on a plinth above the floor, not
        # on its own engine bells (the VLM pass read the bells AT the
        # floor as a missing landing ring). Static furniture like the
        # floor: built once, payload-independent (stage radii are
        # clamped to 0.30 by the mass convention, so a 0.60 plinth
        # carries every family, incl. the Orion plate at 1.9*0.30).
        var ped := MeshInstance3D.new()
        ped.name = "Pedestal"
        var pdm := CylinderMesh.new()
        pdm.top_radius = 0.55
        pdm.bottom_radius = 0.58
        pdm.height = 0.19
        pdm.radial_segments = 28
        ped.mesh = pdm
        ped.material_override = _bp_mat(
                Color(0.50, 0.52, 0.56), 0.4, 0.55)
        ped.set_meta("a0", 1.0)
        ped.position = Vector3(0.0, -0.305, 0.0)
        add_child(ped)
        # N28 visual round 3: the plinth LIP -- a steel edge line
        # separates the plinth top from the dark bells above (the
        # bells read as sunk into the plinth without it).
        var plip := MeshInstance3D.new()
        plip.name = "PedestalLip"
        plip.mesh = _lathe_mesh(_torus_profile(0.55, 0.012), 28)
        plip.material_override = _bp_mat(COL_STEEL, 0.5, 0.45)
        plip.set_meta("a0", 1.0)
        plip.position = Vector3(0.0, -0.213, 0.0)
        add_child(plip)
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


## THE lathe primitive for every hull-class shape (N27-A): `profile` is a
## polyline of Vector2(radius, y) ordered bottom->top, revolved around Y
## with `radial_segments` slices. Normals are smooth and analytic-ish:
## each profile point's 2D normal is its adjacent-segment tangent average
## rotated -90 deg ((dy, -dr)) -- the exact surface normal of a lathe
## body traversed bottom->top. Profile ends with radius == 0 close into
## the pole themselves (the elliptical dome caps); degenerate pole quads
## collapse to single triangles. Triangle winding is outward-front:
## [P(i,a0), P(i+1,a0), P(i+1,a1)] + [P(i,a0), P(i+1,a1), P(i,a1)]
## (verified against the plain cylinder case).
func _lathe_mesh(profile: Array[Vector2], radial_segments: int) -> ArrayMesh:
        var n := profile.size()
        if n < 2 or radial_segments < 3:
                return ArrayMesh.new()
        var st := SurfaceTool.new()
        st.begin(Mesh.PRIMITIVE_TRIANGLES)
        var norms: Array[Vector2] = []
        for i in n:
                var t := Vector2.ZERO
                if i > 0:
                        t = profile[i] - profile[i - 1]
                if i < n - 1:
                        t += profile[i + 1] - profile[i]
                var nrm := Vector2(t.y, -t.x)
                if nrm.length() < 1e-9:
                        nrm = Vector2(1.0, 0.0)
                norms.append(nrm.normalized())
        for i in n - 1:
                var r0: float = profile[i].x
                var y0: float = profile[i].y
                var r1: float = profile[i + 1].x
                var y1: float = profile[i + 1].y
                var nr0: Vector2 = norms[i]
                var nr1: Vector2 = norms[i + 1]
                for s in radial_segments:
                        var a0 := TAU * float(s) / float(radial_segments)
                        var a1 := TAU * float(s + 1) / float(radial_segments)
                        var c0 := cos(a0)
                        var s0 := sin(a0)
                        var c1 := cos(a1)
                        var s1 := sin(a1)
                        if r1 > 1e-9:
                                # lower-right triangle of the quad strip
                                # N28 visual round 7 -- THE WINDING FIX: the
                                # night-27 order was inverted for Godot's
                                # CLOCKWISE front faces, so lathe bodies
                                # rendered their FAR wall's inner surface
                                # (the near wall was backface-culled) --
                                # four VLM rounds called the tanks "glass"
                                # because the inner fill shone through the
                                # empty near side. Swap B/C to face OUT.
                                st.set_normal(Vector3(nr0.x * c0, nr0.y, nr0.x * s0))
                                st.add_vertex(Vector3(r0 * c0, y0, r0 * s0))
                                st.set_normal(Vector3(nr1.x * c1, nr1.y, nr1.x * s1))
                                st.add_vertex(Vector3(r1 * c1, y1, r1 * s1))
                                st.set_normal(Vector3(nr1.x * c0, nr1.y, nr1.x * s0))
                                st.add_vertex(Vector3(r1 * c0, y1, r1 * s0))
                        if r0 > 1e-9:
                                # upper-left triangle of the quad strip (same fix:
                                # [A, D, C] -- the half I left inverted in round 7
                                # punched every second triangle out of the barrel --
                                # the "vertical louvres" VLM verdict)
                                st.set_normal(Vector3(nr0.x * c0, nr0.y, nr0.x * s0))
                                st.add_vertex(Vector3(r0 * c0, y0, r0 * s0))
                                st.set_normal(Vector3(nr0.x * c1, nr0.y, nr0.x * s1))
                                st.add_vertex(Vector3(r0 * c1, y0, r0 * s1))
                                st.set_normal(Vector3(nr1.x * c1, nr1.y, nr1.x * s1))
                                st.add_vertex(Vector3(r1 * c1, y1, r1 * s1))
        return st.commit()


## A two-point lathe profile (frustums: skirts, adapters, cones).
func _profile2(r0: float, y0: float, r1: float, y1: float) -> Array[Vector2]:
        var p: Array[Vector2] = []
        p.append(Vector2(r0, y0))
        p.append(Vector2(r1, y1))
        return p


## A dome-capped barrel profile from (0, y0) to (0, y1): elliptical domes
## of height `dome` at both ends (rho = r*sin(e), y = y0 + dome*(1-cos(e))
## -- the ellipse quarter), straight barrel between the two equators.
func _tank_profile(r: float, y0: float, y1: float) -> Array[Vector2]:
        var span := y1 - y0
        var dome := clampf(0.25 * r, 0.006, maxf(0.006, span * 0.35))
        if span < dome * 2.0 + 0.004:
                # Tiny bodies (the min-height fill slivers): the domes must
                # never overrun the span -- a nearly flat capped disc.
                dome = maxf(span * 0.45, 0.0)
        var pts: Array[Vector2] = []
        pts.append(Vector2(0.0, y0))
        for k in range(1, 5):
                var e := PI * 0.5 * float(k) / 5.0
                pts.append(Vector2(r * sin(e), y0 + dome * (1.0 - cos(e))))
        pts.append(Vector2(r, y1 - dome))
        for k in range(4, -1, -1):
                var e2 := PI * 0.5 * float(k) / 5.0
                pts.append(Vector2(r * sin(e2), y1 - dome * (1.0 - cos(e2))))
        return pts


## A torus ring profile (the Orion shock absorbers, the fusion coils): a
## circular cross-section of tube radius `rt` at ring centre-radius `rc`,
## traversed bottom->outer->top->inner (consistent with the winding).
func _torus_profile(rc: float, rt: float) -> Array[Vector2]:
        var prof: Array[Vector2] = []
        for k in 9:
                var e := TAU * float(k) / 8.0 - PI * 0.5
                prof.append(Vector2(rc + rt * cos(e), rt * sin(e)))
        return prof


## A strut (thin cylinder) between two PARENT-LOCAL points, with the
## cylinder axis (Y) aligned to a-b via an explicit basis (no look_at:
## scaled/offset parents must not skew engine-room struts).
func _strut_between(parent: Node3D, a: Vector3, b: Vector3, rad: float,
                nm: String, mat: StandardMaterial3D) -> MeshInstance3D:
        var mi := MeshInstance3D.new()
        mi.name = nm
        var cm := CylinderMesh.new()
        cm.top_radius = rad
        cm.bottom_radius = rad
        cm.height = maxf(a.distance_to(b), 0.01)
        cm.radial_segments = 8
        mi.mesh = cm
        mi.material_override = mat
        mi.set_meta("a0", 1.0)
        parent.add_child(mi)
        mi.position = (a + b) * 0.5
        var dir := (b - a).normalized()
        var helper := Vector3(0.0, 0.0, 1.0)
        if absf(dir.z) > 0.9:
                helper = Vector3(1.0, 0.0, 0.0)
        var x_col := dir.cross(helper).normalized()
        var z_col := x_col.cross(dir).normalized()
        mi.basis = Basis(x_col, dir, z_col)
        return mi


func _bp3d_bell_positions(n: int, r: float) -> Array:
        # Ring layout of the engine cluster: 1 centre; up to 8 on one
        # ring; beyond that two rings (outer rim + inner ring). Pure
        # display geometry -- the COUNT stays engines_n.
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
        elif n >= 5:
                # N27 visual pass: the quincunx class (5, 7, ..) -- one
                # centre engine + the ring reads SYMMETRIC from every
                # azimuth; the pure ring left the cluster looking
                # off-axis with no centre thrust line.
                outer = n - 1
                inner = 1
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
        stage_reactors_drawn.clear()
        rovers_drawn = -1
        reactors_drawn = -1
        if stack_root != null:
                # The previous build's uniform fit-scale must not linger.
                stack_root.scale = Vector3.ONE


## Rebuilds the whole stack from the published telemetry (bottom-up:
## stage 0, the launch stage, at y=0). Caller owns the change signature;
## the meshes are rebuilt only on a real shape change (closing the card
## keeps them -- reopening must not flash). Returns nothing; the uniform
## fit-scale below is pure display dressing.
func build_stack(stages: Array, bus: Dictionary,
                mass_list: Array, sum_mass: float) -> void:
        clear_stack()
        var m_max := 0.0
        for m in mass_list:
                m_max = maxf(m_max, float(m))
        var y := 0.0
        var prev_r := 0.0
        var prev_dome := 0.0
        var top_y := 0.0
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
                var family := str(st.get("family", ""))
                # The thrust skirt wraps the tank's bottom dome: the
                # frustum top ring meets the dome equator, the flare at
                # the bottom is the tail of a real launch vehicle. The
                # nuclear-pulse stage is the exception: its tail is a
                # short collar + the Orion pusher stack -- a flaring
                # boattail would swallow the plate.
                var is_pulse := family == "nuclear-pulse"
                var skirt_h := 0.0
                if is_pulse:
                        skirt_h = clampf(0.075 * h, 0.07, 0.14)
                else:
                        skirt_h = clampf(0.12 * h, 0.08, 0.24)
                var dome := clampf(0.25 * r, 0.006,
                        maxf(0.006, (h - skirt_h) * 0.35))
                var skirt_top := skirt_h + dome
                var node := Node3D.new()
                node.name = "Stage%d" % i
                node.position = Vector3(0, y, 0)
                stack_root.add_child(node)
                stage_nodes.append(node)
                # --- the tank body: a dome-capped lathe barrel (the HULL,
                # always the FIRST child -- stage_hull_alpha reads it) ---
                var hull := MeshInstance3D.new()
                hull.name = "Hull"
                hull.mesh = _lathe_mesh(_tank_profile(r, skirt_h, h), 28)
                var hull_col := COL_HULL_BOOSTER
                if is_bus:
                        hull_col = COL_HULL_BUS
                # N28 visual round 4: MATTE -- the glossy metallic
                # pale shell misread as "a glass drum" in every VLM
                # round; real tank walls are matte foam/rolled steel.
                hull.material_override = _bp_mat(hull_col, 0.05, 0.62)
                hull.set_meta("a0", 1.0)
                node.add_child(hull)
                # N27 visual pass: two ring-frame bands on the barrel
                # (a real tank carries visible weld ring frames; pure
                # display dressing, they ride the hull radius +0.6%).
                for band_f in [0.34, 0.67]:
                        var band := MeshInstance3D.new()
                        band.name = "RingBand%d" % int(band_f * 100.0)
                        # Bands ride the STRAIGHT barrel only (from the
                        # skirt top to the top dome's equator) so the
                        # ring can never float around the dome curve.
                        # NOTE: explicit float -- a `for x in [..]` loop
                        # variable is Variant and `:=` inference refuses.
                        var by: float = skirt_top                                         + (h - dome - skirt_top) * band_f
                        # N28 visual round 2: the bands are HULL-BLENDED
                        # now -- the high-contrast light-grey rings read
                        # as "internal beams seen through glass" at
                        # card scale; a 0.35% protrusion and a near-hull
                        # tone keep the weld-ring read without the lie.
                        band.mesh = _lathe_mesh(
                                _torus_profile(r * 1.0035, 0.0042), 24)
                        band.material_override = _bp_mat(
                                Color(0.66, 0.68, 0.72), 0.3, 0.5)
                        band.set_meta("a0", 1.0)
                        band.position = Vector3(0.0, by, 0.0)
                        node.add_child(band)
                # N28 visual round 3: the AFT BULKHEAD -- the lathe
                # tank's bottom dome is single-sided: from below,
                # through the open skirt mouth, its back faces are
                # culled and the eye sees clean THROUGH the tank
                # (the round-2 VLM verdict: "a glass drum with a
                # visible bottom"). A flat bulkhead disc at the
                # tank's bottom plane closes the mouth the way a
                # real tank's aft ring does (display convention).
                var bh := MeshInstance3D.new()
                bh.name = "AftBulkhead"
                var bhm := CylinderMesh.new()
                bhm.top_radius = r * 0.995
                bhm.bottom_radius = r * 0.995
                bhm.height = 0.012
                bhm.radial_segments = 24
                bh.mesh = bhm
                bh.material_override = _bp_mat(
                        Color(0.30, 0.32, 0.36), 0.35, 0.6)
                bh.set_meta("a0", 1.0)
                bh.position = Vector3(0.0, skirt_top - 0.008, 0.0)
                node.add_child(bh)
                # N28 visual round 4: LONGITUDINAL SEAMS -- three
                # subtle vertical weld lines on the straight barrel
                # (real tank barrels carry longitudinal welds; pure
                # display convention, the ring frames' sibling).
                for sm3 in 3:
                        var sm_a := TAU * float(sm3) / 3.0 + 1.1
                        var seam := MeshInstance3D.new()
                        seam.name = "Seam%d" % sm3
                        var smb := BoxMesh.new()
                        smb.size = Vector3(0.006,
                                (h - dome - skirt_top) * 0.96, 0.003)
                        seam.mesh = smb
                        seam.material_override = _bp_mat(
                                Color(0.60, 0.62, 0.66), 0.3, 0.55)
                        seam.set_meta("a0", 1.0)
                        seam.position = Vector3(
                                cos(sm_a) * r * 1.002,
                                skirt_top + (h - dome - skirt_top) * 0.48,
                                sin(sm_a) * r * 1.002)
                        seam.rotation.y = PI * 0.5 - sm_a
                        node.add_child(seam)
                # --- propellant fill: the stage's propellant mass fraction
                # as an inner translucent dome-capped barrel at 0.72*r
                # (drawn only if the fraction > 0.02; the visible band
                # reaches into the open skirt, and the hidden-stage X-ray
                # reads it through the translucent hull). ---
                var prop := _bp_f(st.get("propellant_cap_kg"))
                var frac := clampf(
                        prop / maxf(prop + m_i, 0.001), 0.0, 1.0)
                # N28-A: the decomposition read -- uniform legacy ships
                # publish tank_shell_kg == null (the gateway's honest
                # legacy block); the externals that trace the tank->
                # engine topology may draw only where the tank exists.
                var tank_ok := st.get("tank_shell_kg") is float \
                                or st.get("tank_shell_kg") is int
                # N28-A: on the nuclear-pulse family propellant_cap_kg
                # IS the pulse-charge store, and it rides the magazine
                # DRUM under the tank (see _mk_orion_pusher); the
                # in-barrel fill would draw the SAME store twice, so
                # the pulse stage skips it.
                if frac > 0.02 and not is_pulse:
                        var fill := MeshInstance3D.new()
                        fill.name = "Fill"
                        # N27 visual pass: the fill lives ONLY in the
                        # closed barrel (from the skirt top up) -- the
                        # first renders let it hang into the open skirt,
                        # where it read as a flat blue DECAL seen through
                        # the skirt mouth. The X-ray read (hidden-stage)
                        # keeps the whole fill; the fraction mapping and
                        # the 0.72*r scale are unchanged.
                        var fy0 := skirt_top + 0.004
                        var fy1 := fy0 + (h - fy0) * frac
                        fill.mesh = _lathe_mesh(
                                _tank_profile(r * 0.72, fy0, fy1), 20)
                        fill.material_override = _bp_mat(
                                COL_FILL, 0.1, 0.3, 0.30)
                        fill.set_meta("a0", 0.30)
                        node.add_child(fill)
                # --- the thrust skirt (every stage except the sail -- a
                # sail stage has no thrust structure -- and the pulse
                # stage, whose short collar + pusher stack replaces
                # it): hull-coloured so the stage reads as ONE airframe,
                # the interstage stays darker only at the joints ---
                if family != "solar-sail" and not is_pulse:
                        var skirt := MeshInstance3D.new()
                        skirt.name = "Skirt"
                        skirt.mesh = _lathe_mesh(_profile2(
                                r * 1.16, 0.0, r, skirt_top), 28)
                        var skm := _bp_mat(hull_col, 0.05, 0.62)
                        skm.cull_mode = BaseMaterial3D.CULL_DISABLED
                        skirt.material_override = skm
                        skirt.set_meta("a0", 1.0)
                        node.add_child(skirt)
                # --- engine modules by family (COUNT = engines_n, capped;
                # the exact number is always in the menu) ---
                var n_engines := int(_bp_f(st.get("engines_n", 1)))
                var n_drawn := mini(maxi(n_engines, 0), BP3D_BELL_CAP)
                if family == "solar-sail":
                        # No bell-shaped modules exist on a sail stage --
                        # the menu stays honest with «показаны 0».
                        bells_drawn.append(0)
                        _build_sail(node, r, h)
                else:
                        bells_drawn.append(n_drawn)
                        _build_engines(node, family, n_drawn, r, skirt_top,
                                i > 0, prev_r, prev_dome, dome, frac)
                # --- N39-C: the stage's OWN local fission blocks (B-10
                # telemetry local_reactor_blocks; a designed boost stage
                # with its own SP-100-class power reads as real hardware
                # on the skirt, not as a bare cylinder). Display only
                # (I-8): count from the published field, capped at
                # BP3D_REACTOR_CAP; the menu prints the honest pair.
                if not is_bus:
                        stage_reactors_drawn.append(
                                _build_stage_reactors(node, st, r, h,
                                        skirt_top, is_pulse))
                # --- N28-A externals: honest plumbing/communication runs
                # (display conventions tied to published fields; see
                # _build_plumbing) ---
                _build_plumbing(node, family, is_bus, tank_ok, n_drawn,
                        r, h, skirt_top, dome)
                # --- the interstage adapter at every joint except the
                # bottom: a lathe frustum from the lower stage's radius to
                # this stage's, BELONGING TO THIS (upper) node so hiding
                # the stage hides its adapter too. It telescopes over the
                # lower tank's rim -- see _build_interstage. ---
                if i > 0 and prev_r > 0.0:
                        _build_interstage(node, r, prev_r,
                                _bp_f(st.get("mechanism_kg")), is_pulse)
                # --- the bus carries the mission hardware on top ---
                if is_bus:
                        top_y = y + h + _build_bus_extras(node, bus, r, h,
                                dome, skirt_top, is_pulse)
                else:
                        top_y = y + h
                prev_r = r
                prev_dome = dome
                y += h + BP3D_GAP
        # Camera fit (pure display dressing): ONE uniform scale when the
        # whole stack (stages + nose + dish mast) outgrows the view.
        if top_y > BP3D_FIT_H:
                var k := BP3D_FIT_H / top_y
                stack_root.scale = Vector3(k, k, k)
                built_top_y = top_y * k
        else:
                stack_root.scale = Vector3.ONE
                built_top_y = top_y


## How deep an engine module at stage-local (x, z) may hang below the
## stage's skirt rim. The bottom stage hangs free over the floor; an
## UPPER stage must clear the LOWER stage's top dome, which peaks
## `prev_dome` at the axis and falls to 0 at the barrel rim -- the
## same ellipse the tank profile draws. Pure display geometry.
func _drop_ok(at: Vector3, has_below: bool, prev_r: float,
                prev_dome: float) -> float:
        if not has_below:
                return 0.26
        var rho := sqrt(at.x * at.x + at.z * at.z)
        var dome_h := 0.0
        if rho < prev_r * 0.99 and prev_r > 0.001:
                dome_h = prev_dome * (1.0 - sqrt(maxf(
                        1.0 - pow(rho / prev_r, 2.0), 0.0)))
        return maxf(BP3D_GAP - dome_h - 0.014, 0.045)


## The engine cluster of one stage: one Node3D ("Engines") holding the
## per-family modules (each its own "EngineModule" node). Every module
## hangs BELOW the thrust skirt rim by its family's share of the
## allowed drop -- the engine cluster is THE launch-vehicle cue.
func _build_engines(node: Node3D, family: String, n_drawn: int,
                r: float, skirt_top: float, has_below: bool,
                prev_r: float, prev_dome: float, dome: float,
                store_frac: float) -> void:
        var eng := Node3D.new()
        eng.name = "Engines"
        node.add_child(eng)
        var positions := _bp3d_bell_positions(n_drawn, r)
        if family == "chemical":
                for p_v in positions:
                        _mk_chemical_bell(eng, p_v, r, skirt_top,
                                _drop_ok(p_v, has_below, prev_r, prev_dome))
        elif family == "nuclear-thermal":
                for p_v in positions:
                        _mk_ntp_pod(eng, p_v, r, skirt_top,
                                _drop_ok(p_v, has_below, prev_r, prev_dome))
        elif family == "electric-ion":
                _mk_ion_walls(eng, positions, r, has_below, prev_r, prev_dome)
        elif family == "nuclear-pulse":
                _mk_orion_pusher(eng, r, skirt_top, dome,
                        _drop_ok(Vector3.ZERO, has_below, prev_r,
                                prev_dome), store_frac)
        elif family == "fusion":
                for p_v in positions:
                        _mk_fusion_nozzle(eng, p_v, r,
                                _drop_ok(p_v, has_below, prev_r, prev_dome))
        else:
                for p_v in positions:
                        var d_ok := _drop_ok(p_v, has_below, prev_r, prev_dome)
                        var y_exit := -clampf(minf(0.38 * r, d_ok), 0.05, 0.118)
                        _mk_bell(eng, Vector3(p_v.x, y_exit, p_v.z), r,
                                0.6, "BellBody")
        # N28 visual round 4: the THRUST FRAME -- a mount ring at the
        # skirt mouth with four diagonal struts from the skirt flare:
        # the bells read as bolted to the airframe, not floating over
        # the plinth (the round-3 VLM verdict). The ion wall mounts on
        # its side rails instead; the pulse and sail bays carry their
        # own structure.
        if family != "electric-ion" and family != "solar-sail" \
                        and family != "nuclear-pulse":
                var fring := MeshInstance3D.new()
                fring.name = "ThrustRing"
                fring.mesh = _lathe_mesh(
                        _torus_profile(r * 0.74, 0.011), 24)
                fring.material_override = _bp_mat(
                        COL_STEEL, 0.55, 0.45)
                fring.set_meta("a0", 1.0)
                fring.position = Vector3(0.0, -0.012, 0.0)
                eng.add_child(fring)
                var fmat := _bp_mat(COL_STEEL, 0.55, 0.45)
                for fs4 in 4:
                        var fa2 := TAU * float(fs4) / 4.0 + 0.35
                        _strut_between(eng,
                                Vector3(cos(fa2) * r * 1.14, 0.012,
                                        sin(fa2) * r * 1.14),
                                Vector3(cos(fa2) * r * 0.74, -0.010,
                                        sin(fa2) * r * 0.74),
                                0.009, "ThrustStrut%d" % fs4, fmat)


## The RS-25 bell lathe profile (chamber -> converging throat -> parabolic
## flare), scaled by `scale` of the stage radius (pod bells are smaller).
## `len_k` stretches ONLY the length (the main chemical bells ride at
## len_k 1.24: RS-25 bell length / exit radius ~3.1 vs the 2.5 baseline;
## the task pins the exit flare at 0.22*r, so only the length may grow).
## Ordered bottom->top: the flared EXIT rim is at the bottom (y=0), the
## throat at 0.62*bh, the chamber cylinder above -- a real bell hangs
## wide-mouth DOWN.
func _bell_profile(r: float, scale: float, len_k := 1.0) -> Array[Vector2]:
        var bh := clampf(0.55 * r * scale * len_k, 0.035, 0.240)
        var prof: Array[Vector2] = []
        for k in range(4):
                var t := float(k) / 4.0
                prof.append(Vector2(
                        r * scale * (0.28 - 0.212 * pow(t, 1.6)),
                        0.62 * bh * t))
        prof.append(Vector2(r * scale * 0.070, 0.62 * bh))
        prof.append(Vector2(r * scale * 0.13, 0.72 * bh))
        prof.append(Vector2(r * scale * 0.13, bh))
        return prof


## One lathe bell mesh (open at the exit so the interior reads) with a
## thin steel EXIT RIM ring at the mouth: the near-black bell against a
## dark floor needs a readable lip (real RS-25 nozzles carry a distinct
## reinforced exit band).
func _mk_bell(parent: Node3D, at: Vector3, r: float, scale: float,
                nm: String, len_k := 1.0) -> MeshInstance3D:
        var bell := MeshInstance3D.new()
        bell.name = nm
        bell.mesh = _lathe_mesh(_bell_profile(r, scale, len_k), 16)
        var bm := _bp_mat(COL_BELL, 0.9, 0.3)
        bm.cull_mode = BaseMaterial3D.CULL_DISABLED
        bell.material_override = bm
        bell.set_meta("a0", 1.0)
        bell.position = at
        parent.add_child(bell)
        var ring := MeshInstance3D.new()
        ring.name = "ExitRing"
        ring.mesh = _lathe_mesh(_torus_profile(
                r * scale * 0.28, 0.009), 14)
        ring.material_override = _bp_mat(COL_STEEL, 0.6, 0.35)
        ring.set_meta("a0", 1.0)
        ring.position = at
        parent.add_child(ring)
        return bell


## RS-25 style module: the bell + the gimbal ring + the turbopump box
## above the chamber -- the chamber stack tucks inside the thrust skirt
## while the flared exit hangs `d_ok` below its rim (the launch-vehicle
## tail read: on real boosters the nozzle cluster is the part that pokes
## out under the boattail).
func _mk_chemical_bell(eng: Node3D, p: Vector3, r: float,
                skirt_top: float, d_ok: float) -> void:
        var mod := Node3D.new()
        mod.name = "EngineModule"
        mod.position = Vector3(p.x, 0.0, p.z)
        eng.add_child(mod)
        # RS-25 proportions: bell length ~3.1x the exit radius (the long
        # vacuum nozzle is THE launch-vehicle cue); the chamber stack
        # tucks inside the thrust skirt while the flared exit hangs as
        # deep as the space below allows -- the bottom stage (no joint
        # below, only the floor) drops to 0.60*r so the cluster READS
        # under the boattail instead of hiding behind its flare.
        var bh := clampf(0.55 * r * 1.24, 0.035, 0.210)
        var y_bottom := -clampf(minf(minf(0.60 * r, d_ok - 0.012),
                        bh - 0.03), 0.05, 0.20)
        _mk_bell(mod, Vector3(0.0, y_bottom, 0.0), r, 1.0,
                "BellBody", 1.24)
        # N28-A deeper tract (static hardware; NO plume -- the burn fact
        # is not in the blueprint payload): the bell's INTERIOR surface,
        # the same profile at 0.82 scale traversed REVERSED so its front
        # faces point into the cavity (properly lit through the open
        # mouth), raised 0.007 so the exit rim shows the wall thickness.
        # Geometry derives ONLY from the same stage radius that sizes
        # the bell itself (display convention).
        var outer_prof := _bell_profile(r, 0.82, 1.24)
        var inner_prof: Array[Vector2] = []
        for k in range(outer_prof.size() - 1, -1, -1):
                inner_prof.append(outer_prof[k])
        var inner := MeshInstance3D.new()
        inner.name = "InnerSurface"
        inner.mesh = _lathe_mesh(inner_prof, 14)
        inner.material_override = _bp_mat(
                Color(0.16, 0.16, 0.17), 0.85, 0.35)
        inner.set_meta("a0", 1.0)
        inner.position = Vector3(0.0, y_bottom + 0.007, 0.0)
        mod.add_child(inner)
        # The inner THROAT RING (the reinforced throat band a real
        # chamber carries), riding the interior surface's own throat.
        var bh_in := clampf(0.55 * r * 0.82 * 1.24, 0.035, 0.240)
        var throat := MeshInstance3D.new()
        throat.name = "ThroatRing"
        throat.mesh = _lathe_mesh(_torus_profile(
                r * 0.062, clampf(r * 0.015, 0.0035, 0.005)), 12)
        throat.material_override = _bp_mat(COL_STEEL, 0.7, 0.35)
        throat.set_meta("a0", 1.0)
        throat.position = Vector3(0.0,
                y_bottom + 0.007 + 0.62 * bh_in, 0.0)
        mod.add_child(throat)
        var y_ring := minf(y_bottom + bh + 0.010, skirt_top - 0.012)
        var ring := MeshInstance3D.new()
        ring.name = "GimbalRing"
        var rm := CylinderMesh.new()
        rm.top_radius = maxf(r * 0.13, 0.020)
        rm.bottom_radius = maxf(r * 0.13, 0.020)
        rm.height = 0.020
        rm.radial_segments = 14
        ring.mesh = rm
        ring.material_override = _bp_mat(COL_STEEL, 0.6, 0.35)
        ring.set_meta("a0", 1.0)
        ring.position = Vector3(0.0, y_ring, 0.0)
        mod.add_child(ring)
        # N28-A: the GIMBAL BLOCK between the ring and the turbopump
        # (the universal joint the bare ring did not read as) + two
        # small actuator cylinders to the sides -- display dressing
        # sized from the stage radius; no motion is simulated.
        var y_pump := minf(y_bottom + bh + 0.037, skirt_top - 0.005)
        var blk := MeshInstance3D.new()
        blk.name = "GimbalBlock"
        var bm4 := BoxMesh.new()
        bm4.size = Vector3(maxf(r * 0.10, 0.024), 0.016,
                maxf(r * 0.08, 0.020))
        blk.mesh = bm4
        blk.material_override = _bp_mat(COL_INTERSTAGE, 0.4, 0.45)
        blk.set_meta("a0", 1.0)
        blk.position = Vector3(0.0,
                minf(y_ring + 0.018, y_pump - 0.009), 0.0)
        mod.add_child(blk)
        for a2 in 2:
                var act := MeshInstance3D.new()
                act.name = "GimbalAct%d" % a2
                var am := CylinderMesh.new()
                am.top_radius = clampf(r * 0.008, 0.0025, 0.004)
                am.bottom_radius = clampf(r * 0.008, 0.0025, 0.004)
                am.height = maxf(r * 0.09, 0.020)
                am.radial_segments = 8
                act.mesh = am
                act.material_override = _bp_mat(COL_STEEL, 0.6, 0.35)
                act.set_meta("a0", 1.0)
                act.rotation.z = PI * 0.5
                var sgn := 1.0 if a2 == 0 else -1.0
                act.position = Vector3(sgn * (r * 0.055 + 0.014),
                        blk.position.y, 0.0)
                mod.add_child(act)
        var pump := MeshInstance3D.new()
        pump.name = "PumpBox"
        var pmesh := BoxMesh.new()
        pmesh.size = Vector3(maxf(r * 0.16, 0.035), 0.034,
                maxf(r * 0.11, 0.024))
        pump.mesh = pmesh
        pump.material_override = _bp_mat(COL_INTERSTAGE, 0.4, 0.45)
        pump.set_meta("a0", 1.0)
        pump.position = Vector3(0.0, y_pump, 0.0)
        mod.add_child(pump)


## NERVA quad pod: four small bells in a 2x2 frame under a common
## graphite radiation shield disc, one pod per engine module. The disc
## rides `d_ok` below the skirt rim -- the pod bells poke out from
## under it like the quad cluster under the NERVA shield.
func _mk_ntp_pod(eng: Node3D, p: Vector3, r: float,
                skirt_top: float, d_ok: float) -> void:
        var mod := Node3D.new()
        mod.name = "EngineModule"
        mod.position = Vector3(p.x, 0.0, p.z)
        eng.add_child(mod)
        var small_r := r * 0.42
        var bh := clampf(0.55 * small_r, 0.030, minf(0.055, d_ok * 0.6))
        var y_disc := -clampf(minf(0.26 * r, d_ok - bh - 0.006),
                0.030, 0.085)
        _strut_between(mod, Vector3(0.0, y_disc - 0.002, 0.0),
                Vector3(0.0, minf(skirt_top * 0.6, 0.09), 0.0), 0.014,
                "PodStrut", _bp_mat(COL_STEEL, 0.6, 0.4))
        var disc := MeshInstance3D.new()
        disc.name = "ShieldDisc"
        var dr := 0.26 * r
        var dprof: Array[Vector2] = []
        dprof.append(Vector2(0.0, y_disc - 0.016))
        dprof.append(Vector2(dr, y_disc - 0.016))
        dprof.append(Vector2(dr, y_disc))
        dprof.append(Vector2(0.0, y_disc))
        disc.mesh = _lathe_mesh(dprof, 20)
        disc.material_override = _bp_mat(COL_SHIELD, 0.3, 0.6)
        disc.set_meta("a0", 1.0)
        mod.add_child(disc)
        for q4 in 4:
                var qx := 0.11 * r if (q4 % 2 == 0) else -0.11 * r
                var qz := 0.11 * r if (q4 < 2) else -0.11 * r
                _mk_bell(mod, Vector3(qx, y_disc - bh, qz), small_r, 1.0,
                        "PodBell%d" % q4)
                # N28-A deeper tract (static; no plume): internal nozzle
                # CHANNEL RINGS at the pod bell's exit cut -- a NERVA
                # nozzle carries regenerative channel ribs that read as
                # ring detail inside the mouth. Display convention; the
                # radii derive from the same small_r that sizes the pod
                # bells (the profile's own flare curve), the count is
                # fixed hardware dressing.
                for c2 in 2:
                        var t_ch := 0.097 + 0.129 * float(c2)
                        var ch_ring := MeshInstance3D.new()
                        ch_ring.name = "ChannelRing%d_%d" % [q4, c2]
                        ch_ring.mesh = _lathe_mesh(_torus_profile(
                                small_r * (0.28 - 0.212 * pow(t_ch, 1.6))
                                * 0.72, 0.0028), 10)
                        ch_ring.material_override = _bp_mat(
                                Color(0.30, 0.31, 0.33), 0.6, 0.45)
                        ch_ring.set_meta("a0", 1.0)
                        ch_ring.position = Vector3(qx,
                                y_disc - bh + 0.62 * bh * t_ch, qz)
                        mod.add_child(ch_ring)


## NEXT-C thruster walls: one rectangular plate per module (the full
## 1.4*r wall for a single module, pitch-shrunk when several share the
## skirt), with a grid of small cylindrical thruster heads and darker
## exit discs hanging below. The plate hangs on the tank bottom,
## `d_ok` under the skirt rim.
func _mk_ion_walls(eng: Node3D, positions: Array, r: float,
                has_below: bool, prev_r: float, prev_dome: float) -> void:
        var w_full := 1.6 * r
        for p_v in positions:
                var p: Vector3 = p_v
                var d_ok := _drop_ok(p, has_below, prev_r, prev_dome)
                var y_plate := -clampf(minf(0.40 * r, d_ok - 0.030),
                        0.038, 0.135)
                var w := w_full
                if positions.size() > 1:
                        var n_pos := positions.size()
                        var pitch := 0.68 * r if n_pos > 8 \
                                        else 2.0 * 0.68 * r \
                                        * sin(PI / float(n_pos))
                        # 0.80 of the ring pitch: the plate corners must
                        # stay INSIDE the telescoping interstage collar.
                        w = clampf(pitch * 0.80, 0.08, w_full)
                var depth := clampf(0.13, 0.06, w * 0.7)
                var heads := clampi(int(round(
                        10.0 * w / maxf(r, 0.001))), 4, BP3D_ION_HEAD_CAP)
                var mod := Node3D.new()
                mod.name = "EngineModule"
                mod.position = Vector3(p.x, y_plate, p.z)
                eng.add_child(mod)
                var plate := MeshInstance3D.new()
                plate.name = "IonPlate"
                var pmsh := BoxMesh.new()
                pmsh.size = Vector3(w, 0.030, depth)
                plate.mesh = pmsh
                plate.material_override = _bp_mat(COL_ION_WALL, 0.5, 0.4)
                plate.set_meta("a0", 1.0)
                mod.add_child(plate)
                # N28 visual round 3: SIDE RAILS -- the wall hung in
                # the open below the skirt rim and read as "a
                # detached module on a plate" (round-2 VLM). Two
                # rails bolt the plate's long edges UP to the
                # skirt mouth line -- real NEXT-C walls mount on
                # the deck structure.
                var rail_h := maxf(-y_plate - 0.015, 0.02)
                for rz2 in [-1.0, 1.0]:
                        var rail := MeshInstance3D.new()
                        rail.name = "IonRail%d" % (0 if rz2 < 0.0 else 1)
                        var rm2 := BoxMesh.new()
                        rm2.size = Vector3(w * 0.98, rail_h, 0.018)
                        rail.mesh = rm2
                        rail.material_override = _bp_mat(
                                COL_ION_WALL, 0.5, 0.4)
                        rail.set_meta("a0", 1.0)
                        rail.position = Vector3(0.0,
                                0.015 + rail_h * 0.5,
                                rz2 * maxf(depth * 0.5 - 0.010, 0.02))
                        mod.add_child(rail)
                var rows := 3 if w > 0.24 else 2
                var cols := maxi(1, int(ceil(float(heads) / float(rows))))
                var sx := w / float(cols)
                var sz := depth / float(rows)
                var hr := minf(0.36 * sx, 0.032)
                var idx := 0
                var head_pts: Array[Vector2] = []
                for row in rows:
                        for col in cols:
                                if idx >= heads:
                                        break
                                var hx := -w * 0.5 + sx * (float(col) + 0.5)
                                var hz := -depth * 0.5 + sz * (float(row) + 0.5)
                                var head := MeshInstance3D.new()
                                head.name = "IonHead%d" % idx
                                var hmesh := CylinderMesh.new()
                                hmesh.top_radius = hr
                                hmesh.bottom_radius = hr
                                hmesh.height = 0.048
                                hmesh.radial_segments = 12
                                head.mesh = hmesh
                                head.material_override = _bp_mat(
                                        Color(0.35, 0.38, 0.42), 0.5, 0.4)
                                head.set_meta("a0", 1.0)
                                head.position = Vector3(hx, -0.031, hz)
                                mod.add_child(head)
                                var disc := MeshInstance3D.new()
                                disc.name = "IonExit%d" % idx
                                var dm2 := CylinderMesh.new()
                                dm2.top_radius = hr * 0.85
                                dm2.bottom_radius = hr * 0.85
                                dm2.height = 0.008
                                dm2.radial_segments = 12
                                disc.mesh = dm2
                                disc.set_meta("a0", 1.0)
                                disc.position = Vector3(hx, -0.070, hz)
                                # N27 visual pass: a faint xenon-blue glow in
                                # the exit -- an ion craft must read as
                                # POWERED hardware (pure display dressing).
                                var dmat := _bp_mat(COL_BELL, 0.7, 0.3)
                                dmat.emission_enabled = true
                                dmat.emission = Color(0.24, 0.62, 0.92)
                                dmat.emission_energy_multiplier = 1.65
                                disc.material_override = dmat
                                mod.add_child(disc)
                                head_pts.append(Vector2(hx, hz))
                                idx += 1
                # N28-A deeper tract (static; no plume): the GRID STACK
                # -- two emissive ring planes recessed under every head
                # mouth (display convention: the NEXT-C accelerator
                # optics read as nested glowing rings; the plane count
                # follows the same drawn-head count, depths and radii
                # are pure dressing). All planes of the wall merge
                # into ONE mesh so the stack costs 1 draw call per
                # module, not 2 per head.
                if not head_pts.is_empty():
                        var gstack := MeshInstance3D.new()
                        gstack.name = "IonGridStack"
                        gstack.mesh = _grid_stack_mesh(head_pts, hr)
                        var gm := _bp_mat(COL_BELL, 0.1, 0.3)
                        gm.emission_enabled = true
                        gm.emission = Color(0.24, 0.62, 0.92)
                        gm.emission_energy_multiplier = 1.1
                        gm.cull_mode = BaseMaterial3D.CULL_DISABLED
                        gstack.material_override = gm
                        gstack.set_meta("a0", 1.0)
                        mod.add_child(gstack)


## Orion pusher plate: ONE wide flat disc (1.5*r -- a real Orion
## overhangs the hull by half its radius) at the stage tail, a short
## skirt cavity, two stacked torus shock rings above the disc (a
## tapering 0.78r / 0.62r stack that stays UNDER the tank's bottom
## dome), and a central column carrying the thrust up into the dome.
## The pulse stage draws no boattail flare: the pusher stack IS the
## tail (the engine MODULE count stays engines_n in the menu).
func _mk_orion_pusher(eng: Node3D, r: float, skirt_top: float,
                dome: float, d_ok: float, store_frac: float) -> void:
        var disc := MeshInstance3D.new()
        disc.name = "PusherDisc"
        var dr := r * 1.9
        # The plate hangs deep under the collar (up to 0.11 when the
        # floor allows): the two-ring stack needs the vertical room,
        # the plate face then reads clearly detached from the tank.
        var y_bot := -clampf(minf(0.15, d_ok - 0.004), 0.030, 0.15)
        # Chamfered edge (1.5r at the face -> 1.36r at the top): the rim
        # catches the key light, a flat disc would read as a blank coin.
        var prof: Array[Vector2] = []
        # N28 visual round 2: a MASSIVE plate -- the night-27 slab read
        # "too thin, dish-like"; the real Orion pusher is hundreds of
        # tonnes of steel, so the slab is 0.135 thick with a deep
        # ablation rim (pure display dressing; nothing published
        # changed).
        prof.append(Vector2(0.0, y_bot))
        prof.append(Vector2(dr, y_bot))
        prof.append(Vector2(dr, y_bot + 0.098))
        prof.append(Vector2(dr * 0.907, y_bot + 0.135))
        prof.append(Vector2(0.0, y_bot + 0.135))
        disc.mesh = _lathe_mesh(prof, 28)
        # Lighter + more diffuse than the bell steel: a downward-facing
        # plate catches no key light, metallic darks read as a hole.
        disc.material_override = _bp_mat(
                Color(0.76, 0.78, 0.82), 0.25, 0.5)
        disc.set_meta("a0", 1.0)
        eng.add_child(disc)
        # N27 visual pass: a raised rim torus at the plate edge -- the
        # ablation ring real Orion designs carried (the bare flat disc
        # read optically flat).
        var rimt := MeshInstance3D.new()
        rimt.name = "PusherRim"
        rimt.mesh = _lathe_mesh(_torus_profile(dr * 0.94, 0.024), 24)
        rimt.material_override = _bp_mat(Color(0.55, 0.57, 0.60), 0.35, 0.45)
        rimt.set_meta("a0", 1.0)
        rimt.position = Vector3(0.0, y_bot + 0.112, 0.0)
        eng.add_child(rimt)
        # Bright diffuse steel: the collar cavity sits in the tank dome's
        # key-light shadow, a metallic dark there reads as a hole (the
        # VLM pass read the first rings as "the same dark navy as the
        # floor").
        var steel := _bp_mat(Color(0.76, 0.78, 0.80), 0.15, 0.5)
        var column := MeshInstance3D.new()
        column.name = "PusherColumn"
        # The column runs from the disc UP INTO the tank's bottom-dome
        # POLE (the dome starts at the collar top) -- it is the thrust
        # path, and it must visibly CONNECT plate to hull.
        var skirt_h := skirt_top - dome
        var col_top := skirt_h + 0.006
        var cm := CylinderMesh.new()
        cm.top_radius = r * 0.50
        cm.bottom_radius = r * 0.50
        cm.height = maxf(col_top - y_bot + 0.01, 0.05)
        cm.radial_segments = 16
        column.mesh = cm
        column.material_override = steel
        column.set_meta("a0", 1.0)
        column.position = Vector3(0.0, (y_bot - 0.01 + col_top) * 0.5, 0.0)
        eng.add_child(column)
        # Shock rings: the two-stage Orion suspension -- thick tori
        # STACKED directly above one another off the plate face (a tight
        # coil stack, the defining Orion visual; the earlier spread-out
        # placement read as "a dark collar"), the top one still clear of
        # the tank's bottom dome AT ITS OWN RADIUS.
        var tube := 0.058
        var da62 := dome * (1.0 - sqrt(maxf(1.0 - 0.62 * 0.62, 0.0)))
        var r1c := y_bot + 0.135 + tube + 0.007
        var r2c := r1c + 2.4 * tube
        # N27 visual pass: tension cables from the plate rim up to the
        # first ring -- the suspension must read CONNECTED (the bare
        # stack read as "the plate floats under an unexplained disc").
        for tc in 6:
                var ca := TAU * float(tc) / 6.0 + 0.26
                _strut_between(eng,
                        Vector3(cos(ca) * r * 1.82, y_bot + 0.112,
                                sin(ca) * r * 1.82),
                        # N28 visual round 3: anchor at the ring's
                        # LOWER flank -- the old end point poked
                        # the cables THROUGH the ring and out over
                        # the plate rim (VLM: "spokes pierce the
                        # ring and stick out past the plate").
                        Vector3(cos(ca) * r * 0.80, r1c - 0.030,
                                sin(ca) * r * 0.80),
                        0.0085, "PusherCable%d" % tc, steel)
        # N27 visual pass: 8 standoff bolts around the rim -- the plate
        # must visibly CONNECT to the suspension stack (real Orion
        # standoff structure), not float under it.
        for sb in 8:
                var bang := TAU * float(sb) / 8.0
                var bolt := MeshInstance3D.new()
                bolt.name = "PusherBolt%d" % sb
                var bmsh := CylinderMesh.new()
                bmsh.top_radius = 0.019
                bmsh.bottom_radius = 0.019
                bmsh.height = 0.10
                bmsh.radial_segments = 8
                bolt.mesh = bmsh
                bolt.material_override = steel
                bolt.set_meta("a0", 1.0)
                bolt.position = Vector3(
                        cos(bang) * r * 0.70, y_bot + 0.170,
                        sin(bang) * r * 0.70)
                eng.add_child(bolt)
        var y_max := skirt_h + da62 - tube - 0.004
        var two_rings := r2c <= y_max
        var ring1 := MeshInstance3D.new()
        ring1.name = "ShockRing0"
        ring1.mesh = _lathe_mesh(_torus_profile(r * 0.78, tube), 24)
        ring1.material_override = steel
        ring1.set_meta("a0", 1.0)
        ring1.position = Vector3(0.0, r1c, 0.0)
        eng.add_child(ring1)
        if two_rings:
                var ring2 := MeshInstance3D.new()
                ring2.name = "ShockRing1"
                ring2.mesh = _lathe_mesh(_torus_profile(r * 0.62, tube), 24)
                ring2.material_override = steel
                ring2.set_meta("a0", 1.0)
                ring2.position = Vector3(0.0, r2c, 0.0)
                eng.add_child(ring2)
        # N28-A: the pulse-charge STORE. For the nuclear-pulse family
        # the stage's propellant_cap_kg IS the pulse charge store (the
        # gateway publishes it as the stage propellant), so the store
        # is drawn as a magazine DRUM in the slot between the pusher
        # assembly and the tank's bottom dome: outer radius = sqrt of
        # the store's share of the stage's wet mass -- the SAME
        # linear-size-at-fixed-density convention that sizes the stage
        # tank radii -- envelope-clamped 0.62r..0.92r so it clears the
        # thrust column (0.50r) and stays under the dome. Discrete
        # pulse-unit geometry is NOT drawn (the catalog publishes no
        # unit mass -- inventing numbers is forbidden); the ring
        # stiffeners are display convention like the stringer ribs.
        if store_frac > 0.02:
                var y_d := (r2c if two_rings else r1c) + tube + 0.004
                var r_d := r * clampf(0.95 * sqrt(maxf(store_frac, 0.0)),
                        0.62, 0.92)
                var y_up := skirt_h + dome * (1.0 - sqrt(maxf(
                        1.0 - pow(r_d / r, 2.0), 0.0))) - 0.004
                if y_up - y_d >= 0.02:
                        var drum := MeshInstance3D.new()
                        drum.name = "StoreDrum"
                        var dm := CylinderMesh.new()
                        dm.top_radius = r_d * 0.985
                        dm.bottom_radius = r_d
                        dm.height = y_up - y_d
                        dm.radial_segments = 20
                        drum.mesh = dm
                        drum.material_override = _bp_mat(
                                COL_DRUM, 0.45, 0.5)
                        drum.set_meta("a0", 1.0)
                        drum.position = Vector3(0.0,
                                (y_d + y_up) * 0.5, 0.0)
                        eng.add_child(drum)
                        var stiff := _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
                        for s3 in 3:
                                var stf := MeshInstance3D.new()
                                stf.name = "DrumRing%d" % s3
                                stf.mesh = _lathe_mesh(_torus_profile(
                                        r_d * 1.008, clampf(r * 0.014,
                                        0.004, 0.0065)), 20)
                                stf.material_override = stiff
                                stf.set_meta("a0", 1.0)
                                stf.position = Vector3(0.0, y_d
                                        + (y_up - y_d)
                                        * (0.22 + 0.30 * float(s3)), 0.0)
                                eng.add_child(stf)
                # N28 visual round 3: DRUM SPOKES -- the store read
                # as "a payload cube sitting in a hole with no
                # adapter" (VLM); four ties make the magazine ride
                # ON the thrust structure, the way a real store
                # bolts to the thrust column.
                for sp4 in 4:
                        var sp_a := TAU * float(sp4) / 4.0 + 0.4
                        _strut_between(eng,
                                Vector3(cos(sp_a) * r * 0.50,
                                        y_d + 0.016,
                                        sin(sp_a) * r * 0.50),
                                Vector3(cos(sp_a) * r_d * 0.97,
                                        y_d + 0.016,
                                        sin(sp_a) * r_d * 0.97),
                                0.007, "DrumSpoke%d" % sp4, steel)
                # N28 visual round 4: the drum SUPPORT COLLAR -- the
                # store's outer annulus overhung the shock ring and
                # read as floating ("a cube in the air"); the
                # frustum carries it from the ring up to the drum's
                # bottom rim (display convention).
                var dcollar := MeshInstance3D.new()
                dcollar.name = "DrumCollar"
                dcollar.mesh = _lathe_mesh(_profile2(
                        r * 0.80, y_d - 0.010,
                        r_d * 1.01, y_d + 0.012), 24)
                dcollar.material_override = steel
                dcollar.set_meta("a0", 1.0)
                eng.add_child(dcollar)


## Fusion magnetic nozzle: an open truncated cone flaring UPWARD
## (CULL_DISABLED so the inside reads) with three thin emissive cyan
## coil rings around it; the throat hangs `d_ok` below the skirt.
func _mk_fusion_nozzle(eng: Node3D, p: Vector3, r: float, d_ok: float) -> void:
        var mod := Node3D.new()
        mod.name = "EngineModule"
        mod.position = Vector3(p.x, 0.0, p.z)
        eng.add_child(mod)
        var drop := clampf(minf(0.26 * r, d_ok - 0.006), 0.035, 0.079)
        var cone := MeshInstance3D.new()
        cone.name = "FusionCone"
        cone.mesh = _lathe_mesh(_profile2(
                r * 0.05, -drop, r * 0.30, 0.02), 22)
        var cm := _bp_mat(COL_BELL, 0.85, 0.35)
        cm.cull_mode = BaseMaterial3D.CULL_DISABLED
        cone.material_override = cm
        cone.set_meta("a0", 1.0)
        mod.add_child(cone)
        # N28-A: slight coil SEPARATION so the count READS -- three
        # distinct rings instead of one bright smear; the count stays 3
        # per drawn module, so the drawn total remains derivable from
        # engines_n (3 x engines_n, capped at BP3D_BELL_CAP modules).
        var coil_gap := clampf((drop + 0.02) * 0.30, 0.014, 0.026)
        for k3 in 3:
                var yy := -drop + 0.012 + coil_gap * float(k3)
                var rc := r * (0.05 + 0.25 * (yy + drop) / (drop + 0.02)) \
                                + 0.013
                var coil := MeshInstance3D.new()
                coil.name = "CoilRing"
                coil.mesh = _lathe_mesh(_torus_profile(rc, 0.0075), 20)
                var em := _bp_mat(COL_COIL, 0.4, 0.35)
                em.emission_enabled = true
                em.emission = COL_COIL
                em.emission_energy_multiplier = 1.2
                coil.material_override = em
                coil.set_meta("a0", 1.0)
                coil.position = Vector3(0.0, yy, 0.0)
                mod.add_child(coil)


## IKAROS folded membrane: 4 thin golden quads rotated 45 deg
## alternately around the hull (the folded bundle wraps the stage -- a
## literal 0.95*r leaf would hide inside the tank silhouette, so the leaf
## side is 0.95 of the stage WIDTH) + 4 short diagonal booms.
func _build_sail(node: Node3D, r: float, h: float) -> void:
        var sail := Node3D.new()
        sail.name = "Sail"
        node.add_child(sail)
        var side := 1.9 * r
        var yc := h * 0.38
        var gold := _bp_mat(COL_SAIL, 0.7, 0.35)
        for k4 in 4:
                var leaf := MeshInstance3D.new()
                leaf.name = "MembraneLeaf%d" % k4
                var lm := BoxMesh.new()
                lm.size = Vector3(side, 0.004, side)
                leaf.mesh = lm
                leaf.material_override = gold
                leaf.set_meta("a0", 1.0)
                leaf.position = Vector3(0.0, yc + 0.014 * float(k4), 0.0)
                leaf.rotation.y = PI * 0.25 * float(k4)
                sail.add_child(leaf)
        var boom_mat := _bp_mat(COL_STEEL, 0.6, 0.4)
        for b4 in 4:
                var ang := PI * 0.25 + PI * 0.5 * float(b4)
                var ca := cos(ang)
                var sa := sin(ang)
                _strut_between(sail,
                        Vector3(ca * side * 0.15, yc + 0.052,
                                sa * side * 0.15),
                        Vector3(ca * side * 0.66, yc + 0.052,
                                sa * side * 0.66),
                        0.007, "SailBoom%d" % b4, boom_mat)


## The interstage adapter: a lathe frustum from the lower stage's radius
## to the upper stage's (a straight ring when the radii match), darker
## grey, CULL_DISABLED; mechanism_kg > 0 adds the thin amber separation
## band at its top. Part of the UPPER stage's node. The collar
## TELESCOPES over the lower tank's rim (its bottom ring rides 0.02
## BELOW the lower stage's top, just outside its barrel): the joint
## reads as ONE airframe with a seam, the way a real interstage shroud
## wraps the tank below it (the repeated VLM verdict called every open
## gap "an exploded view / a floating ring"). The upper stage's engine
## modules sit recessed INSIDE the collar exactly like a real
## interstage -- the owner X-rays them with the stage hide-toggle; the
## launch-vehicle read is carried by the bottom stage's visible cluster.
## A PULSE stage gets only a short mating ring: its pusher plate (1.5*r)
## IS the tail structure and must not be swallowed by a deep collar.
func _build_interstage(node: Node3D, r: float, r_prev: float,
                mech: float, is_pulse := false) -> void:
        var inter := Node3D.new()
        inter.name = "Interstage"
        node.add_child(inter)
        var y_bot := -clampf(BP3D_GAP + 0.02, 0.05, 0.15)
        if is_pulse:
                y_bot = -0.030
        var adapter := MeshInstance3D.new()
        adapter.name = "Adapter"
        adapter.mesh = _lathe_mesh(_profile2(
                r_prev * 1.04, y_bot, r * 1.04, 0.010), 24)
        var am := _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
        am.cull_mode = BaseMaterial3D.CULL_DISABLED
        adapter.material_override = am
        adapter.set_meta("a0", 1.0)
        inter.add_child(adapter)
        if mech > 0.0:
                var band_r := maxf(r, r_prev) * 1.05 + 0.004
                var band := MeshInstance3D.new()
                band.name = "SepBand"
                var bm3 := CylinderMesh.new()
                bm3.top_radius = band_r
                bm3.bottom_radius = band_r
                bm3.height = 0.016
                bm3.radial_segments = 24
                band.mesh = bm3
                band.material_override = _bp_mat(COL_MECH_BAND, 0.25, 0.45)
                band.set_meta("a0", 1.0)
                band.position = Vector3(0.0, 0.014, 0.0)
                inter.add_child(band)
                # N28-A display convention: UMBILICAL CONNECTORS at the
                # separation plane -- small cylinders riding just
                # outside the amber band. mechanism_kg > 0 is the SAME
                # published field that fixes the band (the separation
                # hardware exists), so the connectors draw exactly
                # where it draws and nowhere else; count and size are
                # pure display dressing.
                for u in 3:
                        var ua := TAU * (float(u) + 0.5) / 3.0
                        var umb := MeshInstance3D.new()
                        umb.name = "Umbilical%d" % u
                        var um := CylinderMesh.new()
                        um.top_radius = 0.0062
                        um.bottom_radius = 0.0062
                        um.height = 0.034
                        um.radial_segments = 10
                        umb.mesh = um
                        umb.material_override = _bp_mat(
                                Color(0.30, 0.31, 0.34), 0.5, 0.45)
                        umb.set_meta("a0", 1.0)
                        umb.position = Vector3(
                                cos(ua) * (band_r + 0.0075), 0.014,
                                sin(ua) * (band_r + 0.0075))
                        inter.add_child(umb)


## The bus mission hardware. Returns the height drawn ABOVE the bus
## (fairing / dish mast) for the camera fit.
func _build_bus_extras(node: Node3D, bus: Dictionary, r: float,
                h: float, dome: float, skirt_top: float,
                is_pulse := false) -> float:
        var extra := _build_fairing(node, r, h, dome)
        _build_wings(node, bus, r, h)
        var dish_h := _build_dish(node, bus, r, h)
        _build_rovers(node, bus, r, is_pulse, skirt_top)
        _build_reactors(node, bus, r, h, is_pulse, skirt_top)
        return maxf(extra, dish_h)


## OGIVE nose fairing: the tangent-ogive arc rho(y) = (r-a) +
## sqrt(a*a - y*y) with a = (r^2 + L^2)/(2r), L = 1.7*r -- the vehicle
## ends in a point like a real craft. The shroud's base ring starts just
## below the tank dome's EQUATOR so it SWALLOWS the dome: barrel ->
## shroud reads as one continuous hull (a fairing floating on the dome
## tip leaves a visible waist seam). Belongs to the bus node.
func _build_fairing(node: Node3D, r: float, h: float, dome: float) -> float:
        var fair := MeshInstance3D.new()
        fair.name = "Fairing"
        var ogive_len := 1.7 * r
        var a := (r * r + ogive_len * ogive_len) / (2.0 * r)
        var y0 := h - dome * 0.92
        var prof: Array[Vector2] = []
        prof.append(Vector2(r * 1.004, y0))
        for k in range(1, 9):
                var yy := ogive_len * float(k) / 8.0
                prof.append(Vector2(
                        (r - a) + sqrt(maxf(a * a - yy * yy, 0.0)), y0 + yy))
        prof.append(Vector2(0.0, y0 + ogive_len))
        fair.mesh = _lathe_mesh(prof, 24)
        fair.material_override = _bp_mat(COL_HULL_BUS, 0.15, 0.42)
        fair.set_meta("a0", 1.0)
        node.add_child(fair)
        return y0 + ogive_len - h


## The procedural solar-cell texture (256x256): dark-blue base #101c30,
## an 8x8 cell grid with 2px gold gridlines #b8a23a and a 6px silver
## busbar centerline -- drawn once, shared by every panel segment (the
## MATERIALS stay per-mesh so the hide-toggle cannot cross-contaminate).
func _solar_cell_texture() -> ImageTexture:
        if _cell_tex != null:
                return _cell_tex
        var img := Image.create(256, 256, false, Image.FORMAT_RGBA8)
        img.fill(Color(0.085, 0.145, 0.250))
        var grid := Color(0.845, 0.720, 0.275)
        for k in 6:
                var p := k * 43
                for q in 256:
                        img.set_pixel(q, p, grid)
                        img.set_pixel(q, p + 2, grid)
                        img.set_pixel(p, q, grid)
                        img.set_pixel(p + 2, q, grid)
        var busbar := Color(0.82, 0.84, 0.87)
        for q in 256:
                for w3 in range(-4, 4):
                        img.set_pixel(128 + w3, q, busbar)
        _cell_tex = ImageTexture.create_from_image(img)
        return _cell_tex


## Solar wings: per side a deployment boom (thin cylinder from the hull
## wall outward) then ONE wing of TWO hinged panel segments (BoxMesh,
## segment gap 0.015, opposite 4-deg cant so the hinge reads) -- with a
## steel HINGE ROD at the root and between the segments (the VLM pass
## read the bare boom + boxes as "panels floating with no attachment
## hardware"; real arrays carry visible hinge knuckles). TOTAL wing area
## maps from panels_m2: each of the 4 segments carries a quarter of it,
## characteristic side sqrt(2.5 * area) * BP3D_PANEL_UNIT_PER_M
## (aspect 2.5:1, the night-26 convention kept). panels_m2 == 0 draws
## the reference farm (BP3D_PANELS_REF_M2, the menu says «референсная»).
func _build_wings(node: Node3D, bus: Dictionary, r: float, h: float) -> void:
        var wings := Node3D.new()
        wings.name = "Wings"
        node.add_child(wings)
        var pm := _bp_f(bus.get("panels_m2"))
        if pm <= 0.0:
                pm = BP3D_PANELS_REF_M2
        var a_seg := pm * 0.25
        var seg_w := clampf(sqrt(2.5 * a_seg) * BP3D_PANEL_UNIT_PER_M,
                0.14, 0.95)
        var seg_d := seg_w / 2.5
        var tex := _solar_cell_texture()
        var boom_mat := _bp_mat(COL_STEEL, 0.6, 0.4)
        for side_f in [-1.0, 1.0]:
                var side: float = side_f
                # N27 visual pass: TWIN parallel booms (z = -/+ 0.030) and
                # a root YOKE fairing -- a single 0.013-radius spar was
                # invisible at card scale and the wings read as floating.
                # N28 visual round 3: the booms now span the WHOLE wing
                # -- the 0.165 stubs ended at the first segment and
                # the outboard segment read as floating ("no visible
                # truss"); a full-length spar carries both panels.
                var boom_len := 0.135 + 2.0 * (seg_w + 0.015) + 0.02
                for bz in [-0.030, 0.030]:
                        var boom := MeshInstance3D.new()
                        boom.name = "WingBoom%d" % (
                                2 * (0 if side < 0.0 else 1)
                                + (0 if bz < 0.0 else 1))
                        var bmsh := CylinderMesh.new()
                        bmsh.top_radius = 0.026
                        bmsh.bottom_radius = 0.026
                        bmsh.height = boom_len
                        bmsh.radial_segments = 10
                        boom.mesh = bmsh
                        boom.material_override = boom_mat
                        boom.set_meta("a0", 1.0)
                        boom.rotation.z = PI * 0.5
                        boom.position = Vector3(
                                side * (r * 0.9 + boom_len * 0.5),
                                h * 0.52, bz)
                        wings.add_child(boom)
                var yoke := MeshInstance3D.new()
                yoke.name = "WingYoke%d" % (0 if side < 0.0 else 1)
                var ym := BoxMesh.new()
                ym.size = Vector3(0.095, 0.095, 0.105)
                yoke.mesh = ym
                yoke.material_override = _bp_mat(COL_INTERSTAGE, 0.4, 0.45)
                yoke.set_meta("a0", 1.0)
                yoke.position = Vector3(side * (r + 0.045), h * 0.52, 0.0)
                wings.add_child(yoke)
                # Hinge rods (axis along the panel depth, like a real
                # deployment hinge): one at the wing root, one inside
                # the 0.015 segment gap.
                for hn in 2:
                        var hinge := MeshInstance3D.new()
                        hinge.name = "WingHinge%d" % (2 * (0 if side < 0.0 else 1) + hn)
                        var hm := CylinderMesh.new()
                        hm.top_radius = 0.009
                        hm.bottom_radius = 0.009
                        hm.height = seg_d + 0.012
                        hm.radial_segments = 8
                        hinge.mesh = hm
                        hinge.material_override = boom_mat
                        hinge.set_meta("a0", 1.0)
                        hinge.rotation.x = PI * 0.5
                        var hx_root := r + 0.135 \
                                        + float(hn) * (seg_w + 0.0075)
                        hinge.position = Vector3(side * hx_root,
                                h * 0.5, 0.0)
                        wings.add_child(hinge)
                for k in 2:
                        var seg := MeshInstance3D.new()
                        seg.name = "PanelSegment%d" % (2 * (0 if side < 0.0 else 1) + k)
                        var sm := BoxMesh.new()
                        sm.size = Vector3(seg_w, 0.036, seg_d)
                        seg.mesh = sm
                        var mat := _bp_mat(Color(1.0, 1.0, 1.0), 0.35, 0.4)
                        mat.albedo_texture = tex
                        # A faint cold glow so the dark cell base still
                        # separates from the dark background at the
                        # grazing camera angle (pure display dressing;
                        # the AREA mapping is untouched).
                        mat.emission_enabled = true
                        mat.emission = Color(0.14, 0.26, 0.45)
                        mat.emission_energy_multiplier = 0.55
                        seg.material_override = mat
                        seg.set_meta("a0", 1.0)
                        var x0 := r + 0.135 + seg_w * 0.5 \
                                        + float(k) * (seg_w + 0.015)
                        seg.position = Vector3(side * x0, h * 0.52, 0.0)
                        # N28 visual round 2: FLAT panels -- the mirrored
                        # deployment cant read as an asymmetric wing at
                        # perspective angles (a false defect, but real
                        # arrays deploy flat and the symmetric read is
                        # stronger from every azimuth).
                        wings.add_child(seg)


## The telecom dish (comms.dish_m, Voyager-class): kept paraboloid on a
## short mast anchored at the fairing BASE RING -- azimuth toward the
## camera-side limb so the mast clears the ROUND fairing silhouette (a
## mast hidden BEHIND the flank reads as a modeling error), two diagonal
## foot struts down to the deck -- the reflector clears the nose; tilted
## up-out as before, CULL_DISABLED, plus a feed tripod (small cone at the
## focus + 3 thin legs from the rim to it).
## Returns the height drawn above the bus -- mast + the tilted dish's
## upper-rim overshoot (0 when no comms block) -- for the camera fit.
func _build_dish(node: Node3D, bus: Dictionary, r: float,
                h: float) -> float:
        var comms: Dictionary = bus.get("comms", {})
        var dish_d := _bp_f(comms.get("dish_m"))
        if dish_d <= 0.0:
                return 0.0
        var dish_r := clampf(dish_d * BP3D_DISH_UNIT_PER_M, 0.10, 0.45)
        var depth := dish_r * 0.35
        var fair_h := 1.7 * r
        # N28 visual round 4: +0.35*dish_r and a steeper outward tilt
        # -- the round-3 dish rim visually clipped the fairing cone.
        var mast_h := fair_h + dish_r * 1.50 + 0.05
        # Camera azimuth (fixed view): (0.647, 0, -0.754); the mast rides
        # the limb side so nothing occludes it (display dressing only).
        var az := -0.860
        var mx := cos(az)
        var mz := sin(az)
        # N28 visual round 3: the mast rides the fairing FLANK at
        # 1.08r -- at 1.25r it read as floating on a pin beside the
        # hull (VLM: "hangs in the air without a mount").
        var mast_x := r * 1.08 * mx
        var mast_z := r * 1.08 * mz
        var dm := Node3D.new()
        dm.name = "DishMast"
        node.add_child(dm)
        var mast := MeshInstance3D.new()
        mast.name = "Mast"
        var mm := CylinderMesh.new()
        mm.top_radius = 0.030
        mm.bottom_radius = 0.034
        mm.height = mast_h
        mm.radial_segments = 10
        mast.mesh = mm
        mast.material_override = _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
        mast.set_meta("a0", 1.0)
        mast.position = Vector3(mast_x, h + mast_h * 0.5, mast_z)
        dm.add_child(mast)
        # A yoke collar at the mast head: the dish must mount on VISIBLE
        # structure (the VLM pass read the bare mast-top joint as
        # "levitating"), like Voyager's HGA gimbal ring.
        var yoke := MeshInstance3D.new()
        yoke.name = "DishYoke"
        var yk := CylinderMesh.new()
        yk.top_radius = 0.024
        yk.bottom_radius = 0.020
        yk.height = 0.034
        yk.radial_segments = 12
        yoke.mesh = yk
        yoke.material_override = _bp_mat(COL_STEEL, 0.6, 0.4)
        yoke.set_meta("a0", 1.0)
        yoke.position = Vector3(mast_x, h + mast_h - 0.014, mast_z)
        dm.add_child(yoke)
        var foot_mat := _bp_mat(COL_STEEL, 0.6, 0.4)
        # A radial mounting plate bridging the fairing flank to the mast
        # base: the joint must read as BOLTED STRUCTURE, not a floating
        # cylinder (the VLM iteration found the bare base the one
        # "primitives stuck together" spot).
        var blister := MeshInstance3D.new()
        blister.name = "MastBlister"
        var bl := CylinderMesh.new()
        bl.top_radius = 0.052
        bl.bottom_radius = 0.060
        bl.height = 0.055
        bl.radial_segments = 12
        blister.mesh = bl
        blister.material_override = _bp_mat(COL_HULL_BUS, 0.15, 0.42)
        blister.set_meta("a0", 1.0)
        blister.position = Vector3(mx * r * 1.02, h + 0.020, mz * r * 1.02)
        dm.add_child(blister)
        var pad := MeshInstance3D.new()
        pad.name = "MastPad"
        var pm2 := BoxMesh.new()
        pm2.size = Vector3(r * 0.40 + 0.03, 0.012, 0.040)
        pad.mesh = pm2
        pad.material_override = foot_mat
        pad.set_meta("a0", 1.0)
        pad.position = Vector3(mx * r * 1.03, h + 0.004, mz * r * 1.03)
        pad.rotation.y = -az
        dm.add_child(pad)
        for f3 in 2:
                var fa := az + (0.42 if f3 == 0 else -0.42)
                _strut_between(dm,
                        Vector3(mast_x - mx * 0.010, h + 0.045,
                                mast_z - mz * 0.010),
                        Vector3(r * 0.98 * cos(fa), h + 0.004,
                                r * 0.98 * sin(fa)),
                        0.0095, "MastFoot%d" % f3, foot_mat)
        # N27 visual pass: three head GUY wires from the mast's upper
        # third to the fairing flank -- a bare 2-pixel spar read as
        # "a pin stuck in the nose" even with the base struts.
        for g3 in 3:
                var ga := az + (PI / 3.0) * float(g3) - PI / 3.0
                _strut_between(dm,
                        Vector3(mast_x * 0.66, h + mast_h * 0.72,
                                mast_z * 0.66),
                        Vector3(r * 0.98 * cos(ga),
                                h + fair_h * 0.55,
                                r * 0.98 * sin(ga)),
                        0.008, "MastGuy%d" % g3, foot_mat)
        var asmb := Node3D.new()
        asmb.name = "DishAssembly"
        asmb.position = Vector3(mast_x, h + mast_h, mast_z)
        asmb.rotation = Vector3(deg_to_rad(-30.0), az + PI * 0.5, 0.0)
        dm.add_child(asmb)
        var dish := MeshInstance3D.new()
        dish.name = "Dish"
        dish.mesh = _dish_mesh(dish_r, depth)
        var dmat := _bp_mat(COL_DISH, 0.7, 0.3)
        dmat.cull_mode = BaseMaterial3D.CULL_DISABLED
        dish.material_override = dmat
        dish.set_meta("a0", 1.0)
        asmb.add_child(dish)
        # Feed tripod: the focus of y = R^2 / (4*depth), a small horn cone
        # there, 3 legs from the rim.
        var focus_y := dish_r * dish_r / (4.0 * depth)
        # Feed horn: a small lathe cone at the focus, apex DOWN at the dish.
        var horn := MeshInstance3D.new()
        horn.name = "FeedHorn"
        horn.mesh = _lathe_mesh(_profile2(0.002, -0.026, 0.030, 0.026), 12)
        horn.material_override = _bp_mat(COL_DISH, 0.7, 0.3)
        horn.set_meta("a0", 1.0)
        horn.position = Vector3(0.0, focus_y + 0.015, 0.0)
        asmb.add_child(horn)
        var leg_mat := _bp_mat(COL_DISH, 0.7, 0.3)
        for k in 3:
                var ang := TAU * float(k) / 3.0 + 0.4
                _strut_between(asmb,
                        Vector3(dish_r * cos(ang), depth,
                                dish_r * sin(ang)),
                        Vector3(0.0, focus_y, 0.0), 0.006,
                        "FeedLeg%d" % k, leg_mat)
        return mast_h + dish_r * 0.9


## Rovers strapped to the skirt ring: body box + amber solar lid + 6
## wheels (3 per side, axes horizontal), one "Rover" node each, drawn
## count capped at BP3D_ROVER_CAP. A pulse bus has no skirt flare to
## ride on -- its rovers strap flush to the BARREL, above the collar.
func _build_rovers(node: Node3D, bus: Dictionary, r: float,
                is_pulse := false, skirt_top := 0.0) -> void:
        var n_rovers := int(_bp_f(bus.get("rover_count")))
        var n_rdrawn := mini(maxi(n_rovers, 0), BP3D_ROVER_CAP)
        rovers_drawn = n_rdrawn
        if n_rdrawn <= 0:
                return
        var holder := Node3D.new()
        holder.name = "Rovers"
        node.add_child(holder)
        var ring_r := r * (1.14 if not is_pulse else 1.04) + 0.062
        # A pulse bus straps its rovers flush to the BARREL (above the
        # pusher collar cavity); a skirted stage rides the skirt flare.
        # N27 visual pass: rovers ride the BARREL above the skirt on
        # EVERY craft (on the uniform probe the skirt-mouth position
        # dropped them into the flare's shadow as orphaned fragments).
        var y_base := skirt_top + 0.025
        var foil := _bp_mat(COL_ROVER_FOIL, 0.5, 0.3)
        var boom_pallet_mat := _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
        var lid_mat := _bp_mat(COL_MECH_BAND, 0.3, 0.4)
        var wheel_mat := _bp_mat(COL_WHEEL, 0.2, 0.7)
        for k in n_rdrawn:
                var ang := TAU * float(k) / float(n_rdrawn)
                var rv := Node3D.new()
                rv.name = "Rover%d" % k
                rv.position = Vector3(cos(ang) * ring_r, y_base,
                        sin(ang) * ring_r)
                rv.rotation.y = -ang
                holder.add_child(rv)
                # N27 visual pass: a pallet shelf under the body -- the
                # bare box on the skirt ring read as an orphaned cube.
                var pallet := MeshInstance3D.new()
                pallet.name = "RoverPallet"
                var pmesh := BoxMesh.new()
                pmesh.size = Vector3(0.145, 0.010, 0.105)
                pallet.mesh = pmesh
                pallet.material_override = _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
                pallet.set_meta("a0", 1.0)
                pallet.position = Vector3(0.0, 0.006, 0.0)
                rv.add_child(pallet)
                # N27 visual pass: two angled hold-down struts from the
                # pallet to the hull -- externally mounted stores must
                # read as STRAPPED (a bare ring of boxes read as float).
                for s2 in 2:
                        var sgn := 1.0 if s2 == 0 else -1.0
                        _strut_between(holder,
                                Vector3(cos(ang) * ring_r
                                        - sgn * sin(ang) * 0.055,
                                        y_base + 0.02,
                                        sin(ang) * ring_r
                                        + sgn * cos(ang) * 0.055),
                                Vector3(cos(ang) * (r + 0.012),
                                        y_base + 0.012,
                                        sin(ang) * (r + 0.012)),
                                0.005, "RoverStrut%d_%d" % [k, s2],
                                boom_pallet_mat)
                var body := MeshInstance3D.new()
                body.name = "RoverBody"
                var bmsh := BoxMesh.new()
                bmsh.size = Vector3(0.12, 0.05, 0.09)
                body.mesh = bmsh
                body.material_override = foil
                body.set_meta("a0", 1.0)
                body.position = Vector3(0.0, 0.048, 0.0)
                rv.add_child(body)
                var lid := MeshInstance3D.new()
                lid.name = "RoverLid"
                var lm := BoxMesh.new()
                lm.size = Vector3(0.124, 0.006, 0.094)
                lid.mesh = lm
                lid.material_override = lid_mat
                lid.set_meta("a0", 1.0)
                lid.position = Vector3(0.0, 0.077, 0.0)
                rv.add_child(lid)
                for w6 in 6:
                        var wheel := MeshInstance3D.new()
                        wheel.name = "RoverWheel%d" % w6
                        var wm := CylinderMesh.new()
                        wm.top_radius = 0.016
                        wm.bottom_radius = 0.016
                        wm.height = 0.012
                        wm.radial_segments = 10
                        wheel.mesh = wm
                        wheel.material_override = wheel_mat
                        wheel.set_meta("a0", 1.0)
                        wheel.rotation.x = PI * 0.5
                        var wz := 0.047 if (w6 < 3) else -0.047
                        var wx := -0.036 + 0.036 * float(w6 % 3)
                        wheel.position = Vector3(wx, 0.016, wz)
                        rv.add_child(wheel)


## N39-C: the STAGE's OWN local fission blocks (the B-10 telemetry key
## local_reactor_blocks -- the same SP-100-class hardware the bus skirt
## carries, drawn at 0.8 display scale so a boost stage's flank reads as
## its own power section, not a copy of the bus ring). Returns the DRAWN
## count (capped at BP3D_REACTOR_CAP; the menu prints «показаны N» when
## the design books more). No invented geometry: nothing is drawn when
## the stage publishes no blocks (every uniform row).
func _build_stage_reactors(node: Node3D, st: Dictionary, r: float,
                h: float, skirt_top: float, is_pulse: bool) -> int:
        var n_booked := int(_bp_f(st.get("local_reactor_blocks", 0)))
        var n_drawn := mini(maxi(n_booked, 0), BP3D_REACTOR_CAP)
        if n_drawn <= 0:
                return 0
        var holder := Node3D.new()
        holder.name = "StageReactors"
        node.add_child(holder)
        # The ring sits on the thrust skirt's flare (the bus pulse mount
        # class): a real stage carries its power section OUTSIDE the tank
        # pressure walls, on the thrust structure.
        var y_re := skirt_top * 0.55
        if is_pulse:
                y_re = maxf(h * 0.35, skirt_top + 0.05)
        var boom_mat := _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
        var body_mat := _bp_mat(Color(0.20, 0.22, 0.24), 0.6, 0.4)
        var fin_mat := _bp_mat(COL_REACTOR, 0.7, 0.45)
        for k3 in n_drawn:
                var ang3 := TAU * (float(k3) + 0.5) / float(n_drawn)
                var re := Node3D.new()
                re.name = "StgReactor%d" % k3
                re.position = Vector3(cos(ang3) * (r + 0.022), y_re,
                        sin(ang3) * (r + 0.022))
                re.rotation.y = -ang3
                holder.add_child(re)
                var boom := MeshInstance3D.new()
                boom.name = "ReactorBoom"
                var bmesh := CylinderMesh.new()
                bmesh.top_radius = 0.006
                bmesh.bottom_radius = 0.006
                bmesh.height = 0.044
                bmesh.radial_segments = 8
                boom.mesh = bmesh
                boom.material_override = boom_mat
                boom.set_meta("a0", 1.0)
                boom.rotation.z = -PI * 0.5
                re.add_child(boom)
                var body := MeshInstance3D.new()
                body.name = "ReactorBody"
                var rbm := CylinderMesh.new()
                rbm.top_radius = 0.034
                rbm.bottom_radius = 0.034
                rbm.height = 0.080
                rbm.radial_segments = 14
                body.mesh = rbm
                body.material_override = body_mat
                body.set_meta("a0", 1.0)
                body.position = Vector3(0.046, 0.0, 0.0)
                re.add_child(body)
                for f5 in 4:
                        var fin := MeshInstance3D.new()
                        fin.name = "ReactorFin%d" % f5
                        var fm := BoxMesh.new()
                        fm.size = Vector3(0.024, 0.068, 0.004)
                        fin.mesh = fm
                        fin.material_override = fin_mat
                        fin.set_meta("a0", 1.0)
                        var fang := PI * 0.5 * float(f5)
                        fin.position = Vector3(
                                0.046 + cos(fang) * 0.046, 0.0,
                                sin(fang) * 0.046)
                        fin.rotation.y = -fang
                        re.add_child(fin)
        return n_drawn


## Reactor blocks on the skirt ring: cylinder + 4 radiator fins (thin
## boxes, dark graphite) + a short boom to the hull, capped at
## BP3D_REACTOR_CAP drawn. A pulse bus mounts them on the barrel.
func _build_reactors(node: Node3D, bus: Dictionary, r: float, h: float,
                is_pulse := false, skirt_top := 0.0) -> void:
        var n_react := int(_bp_f(bus.get("reactor_blocks")))
        var n_ract := mini(maxi(n_react, 0), BP3D_REACTOR_CAP)
        reactors_drawn = n_ract
        if n_ract <= 0:
                return
        var holder := Node3D.new()
        holder.name = "Reactors"
        node.add_child(holder)
        var y_re := h * 0.35
        if is_pulse:
                y_re = maxf(h * 0.35, skirt_top + 0.05)
        var boom_mat := _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
        var body_mat := _bp_mat(Color(0.20, 0.22, 0.24), 0.6, 0.4)
        var fin_mat := _bp_mat(COL_REACTOR, 0.7, 0.45)
        for k2 in n_ract:
                var ang2 := TAU * (float(k2) + 0.5) / float(n_ract)
                var re := Node3D.new()
                re.name = "Reactor%d" % k2
                re.position = Vector3(cos(ang2) * (r + 0.028), y_re,
                        sin(ang2) * (r + 0.028))
                re.rotation.y = -ang2
                holder.add_child(re)
                var boom := MeshInstance3D.new()
                boom.name = "ReactorBoom"
                var bmesh := CylinderMesh.new()
                bmesh.top_radius = 0.007
                bmesh.bottom_radius = 0.007
                bmesh.height = 0.056
                bmesh.radial_segments = 8
                boom.mesh = bmesh
                boom.material_override = boom_mat
                boom.set_meta("a0", 1.0)
                boom.rotation.z = -PI * 0.5
                re.add_child(boom)
                var body := MeshInstance3D.new()
                body.name = "ReactorBody"
                var rbm := CylinderMesh.new()
                rbm.top_radius = 0.042
                rbm.bottom_radius = 0.042
                rbm.height = 0.10
                rbm.radial_segments = 14
                body.mesh = rbm
                body.material_override = body_mat
                body.set_meta("a0", 1.0)
                body.position = Vector3(0.058, 0.0, 0.0)
                re.add_child(body)
                for f4 in 4:
                        var fin := MeshInstance3D.new()
                        fin.name = "ReactorFin%d" % f4
                        var fm := BoxMesh.new()
                        fm.size = Vector3(0.030, 0.085, 0.004)
                        fin.mesh = fm
                        fin.material_override = fin_mat
                        fin.set_meta("a0", 1.0)
                        var fang := PI * 0.5 * float(f4)
                        fin.position = Vector3(
                                0.058 + cos(fang) * 0.057, 0.0,
                                sin(fang) * 0.057)
                        fin.rotation.y = -fang
                        re.add_child(fin)


## N28-A: ONE merged flat ring-plane mesh -- an emissive annulus fan
## at each of two depths under every head centre in `pts` (see
## _mk_ion_walls). Pure display geometry: flat 12-segment annuli with
## normals pointing down (the viewer below the wall face), CULL_DISABLED
## on the caller's material so the planes read from both sides.
func _grid_stack_mesh(pts: Array[Vector2], hr: float) -> ArrayMesh:
        var st := SurfaceTool.new()
        st.begin(Mesh.PRIMITIVE_TRIANGLES)
        var depths := [0.058, 0.064]
        var radii := [0.66, 0.48]
        for p_v in pts:
                var p: Vector2 = p_v
                for d in 2:
                        var r_out: float = hr * float(radii[d])
                        var y := -float(depths[d])
                        var r_in := r_out * 0.45
                        for s in 12:
                                var a0 := TAU * float(s) / 12.0
                                var a1 := TAU * float(s + 1) / 12.0
                                var o0 := Vector2(
                                        p.x + cos(a0) * r_out,
                                        p.y + sin(a0) * r_out)
                                var o1 := Vector2(
                                        p.x + cos(a1) * r_out,
                                        p.y + sin(a1) * r_out)
                                var i0 := Vector2(
                                        p.x + cos(a0) * r_in,
                                        p.y + sin(a0) * r_in)
                                var i1 := Vector2(
                                        p.x + cos(a1) * r_in,
                                        p.y + sin(a1) * r_in)
                                st.set_normal(Vector3.DOWN)
                                st.add_vertex(Vector3(o0.x, y, o0.y))
                                st.add_vertex(Vector3(o1.x, y, o1.y))
                                st.add_vertex(Vector3(i1.x, y, i1.y))
                                st.set_normal(Vector3.DOWN)
                                st.add_vertex(Vector3(o0.x, y, o0.y))
                                st.add_vertex(Vector3(i1.x, y, i1.y))
                                st.add_vertex(Vector3(i0.x, y, i0.y))
        return st.commit()


## N28-A externals (display conventions -- the accepted stringer-rib
## precedent: geometry that is NOT published, but whose POSITION follows
## published fields; nothing here reads or simulates flow). Two runs:
##   feed lines -- slim tubes down the barrel flank, tank bottom to the
##     engine cluster top; drawn ONLY on decomposed stages
##     (tank_shell_kg published -- a uniform legacy mass has no
##     tank->engine topology to trace) and only where engine modules
##     draw (a sail stage has none; the pulse stage's store rides the
##     magazine drum, so it carries no tank lines). The tube count and
##     radius derive from the stage's own barrel radius (the mass
##     convention); the run hugs the thrust skirt's flare into the
##     engine bay.
##   bus harness -- a ring conduit + junction blocks along the bus
##     section (role "bus"), the power/comms trunk the published bus
##     block (bus_kw, comms) describes; drawn on EVERY bus including
##     uniform legacy (the bus block is published on both gateway
##     paths). Rides the barrel between the ring-frame bands.
func _build_plumbing(node: Node3D, family: String, is_bus: bool,
                tank_ok: bool, n_drawn: int, r: float, h: float,
                skirt_top: float, dome: float) -> void:
        var feed := tank_ok and n_drawn > 0 \
                        and family != "nuclear-pulse"
        if not feed and not is_bus:
                return
        var plumb := Node3D.new()
        plumb.name = "Plumbing"
        node.add_child(plumb)
        if feed:
                var tube_r := clampf(r * 0.028, 0.005, 0.009)
                var r_top := r * 1.045
                var r_bot := r * 1.19
                for k in 3:
                        var ang := TAU * float(k) / 3.0 + 0.5
                        var ca := cos(ang)
                        var sa := sin(ang)
                        _strut_between(plumb,
                                Vector3(ca * r_top, skirt_top - 0.010,
                                        sa * r_top),
                                Vector3(ca * r_bot, -0.012, sa * r_bot),
                                tube_r, "FeedTube%d" % k,
                                _bp_mat(COL_PIPE, 0.5, 0.42))
                        # The penetration collar at the tank sump: the
                        # line must end BOLTED to the barrel, not float
                        # beside it (the night-27 VLM pass was strict
                        # about orphaned hardware).
                        var flange := MeshInstance3D.new()
                        flange.name = "FeedFlange%d" % k
                        var fm := CylinderMesh.new()
                        fm.top_radius = tube_r * 2.4
                        fm.bottom_radius = tube_r * 2.4
                        fm.height = 0.014
                        fm.radial_segments = 10
                        flange.mesh = fm
                        flange.material_override = _bp_mat(
                                COL_PIPE, 0.5, 0.42)
                        flange.set_meta("a0", 1.0)
                        flange.position = Vector3(ca * r_top,
                                skirt_top - 0.004, sa * r_top)
                        plumb.add_child(flange)
        if is_bus:
                var tray_y := skirt_top + (h - dome - skirt_top) * 0.505
                var tray := MeshInstance3D.new()
                tray.name = "HarnessRing"
                tray.mesh = _lathe_mesh(_torus_profile(r * 1.018,
                        clampf(r * 0.018, 0.004, 0.006)), 24)
                tray.material_override = _bp_mat(COL_INTERSTAGE, 0.4, 0.5)
                tray.set_meta("a0", 1.0)
                tray.position = Vector3(0.0, tray_y, 0.0)
                plumb.add_child(tray)
                for j in 3:
                        var ja := TAU * float(j) / 3.0 + 1.05
                        var jbox := MeshInstance3D.new()
                        jbox.name = "JunctionBox%d" % j
                        var jm := BoxMesh.new()
                        jm.size = Vector3(0.026, 0.020, 0.038)
                        jbox.mesh = jm
                        jbox.material_override = _bp_mat(
                                COL_PIPE, 0.45, 0.5)
                        jbox.set_meta("a0", 1.0)
                        jbox.position = Vector3(cos(ja) * r * 1.012,
                                tray_y, sin(ja) * r * 1.012)
                        jbox.rotation.y = -ja
                        plumb.add_child(jbox)


## A null-safe float read (a uniform ship publishes null tank_shell).
func _bp_f(v) -> float:
        if v is float or v is int:
                return float(v)
        return 0.0


## The stage hide-toggle (owner: «кнопка скрыть, чтобы ступень стала
## полупрозрачной, и смотреть ступени по отдельности»): every mesh of
## the stage subtree -- the modules NEST (cluster Node3D -> meshes) --
## goes TRANSPARENCY_ALPHA at ~0.15-0.25; the toggle-off restores each
## material's own base alpha (the tank fill stays translucent).
func set_stage_hidden(idx: int, hidden: bool) -> void:
        if idx < 0 or idx >= stage_nodes.size():
                return
        _apply_stage_hidden(stage_nodes[idx], hidden)


func _apply_stage_hidden(n: Node, hidden: bool) -> void:
        for c in n.get_children():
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
                _apply_stage_hidden(c, hidden)


## The hull (the stage's FIRST child MeshInstance3D, named "Hull")
## material alpha -- the CLIENT-1 pin target: 1.0 when shown, < 0.5 when
## hidden, 1.0 again after the second press.
func stage_hull_alpha(idx: int) -> float:
        if idx < 0 or idx >= stage_nodes.size():
                return -1.0
        for c in stage_nodes[idx].get_children():
                if c is MeshInstance3D:
                        var mat = (c as MeshInstance3D).material_override
                        if mat is StandardMaterial3D:
                                return (mat as StandardMaterial3D).albedo_color.a
        return -1.0
