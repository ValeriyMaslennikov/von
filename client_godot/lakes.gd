extends Node

## Owner 2026-12-08b: "lakes" evidence — depressions flattening into flat
## planes when the 3D surface is viewed zoomed out. Minimal harness: open a
## section on sol-p2 (rocky, cratered), pin noon, pull the camera out.
## Run under Xvfb with a live gateway:
##   DISPLAY=:99 tools/Godot_v4.7.2... --path client_godot lakes.tscn

var main: Node3D
var _elapsed := 0.0

func _process(delta: float) -> void:
        _elapsed += delta
        if _elapsed < 0.5 or main != null:
                return
        set_process(false)
        _run()

func _wait(sec: float) -> void:
        await get_tree().create_timer(sec).timeout

func _shot(name: String) -> void:
        await RenderingServer.frame_post_draw
        var img := get_viewport().get_texture().get_image()
        img.save_png("/home/z/my-project/download/%s.png" % name)
        print("shot: ", name)

func _print_eye() -> void:
        var cam: Camera3D = main.get("cam")
        var gnd: float = main.call("_patch_height_bilinear_at",
                cam.position.x / 1000.0, -cam.position.z / 1000.0)
        print("LAKES eye: pos=%s dist=%.0f above_ground=%.0f m" % [
                str(cam.position), float(main.get("cam_dist")),
                cam.position.y - gnd * 1000.0])

func _run() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        await _wait(4.0)
        # Open sol-p2's planet map directly (the fleet host may be anywhere).
        main.call("_send", {"type": "view_planet", "planet_id": "sol-p2"})
        var waited := 0.0
        while waited < 12.0 and main.get("mode") != "planet_map":
                await _wait(0.5)
                waited += 0.5
        var mtex = main.get("map_tex")
        var mtex_wait := 0.0
        while mtex == null and mtex_wait < 12.0:
                await _wait(0.5)
                mtex_wait += 0.5
                mtex = main.get("map_tex")
        if main.get("mode") != "planet_map" or mtex == null:
                print("lakes: chart never arrived")
                print("done")
                get_tree().quit(1)
                return
        main.set("selected_region", Vector2i(main.get("landing_site")))
        main.set("focus_machine", false)
        main.call("_on_open_region_btn")
        waited = 0.0
        while waited < 15.0 and (
                main.get("mode") != "surface"
                or int((main.get("region") as Dictionary).get("n", 0)) == 0
        ):
                await _wait(0.5)
                waited += 0.5
        await _wait(4.5)  # the neighbour ring streams in
        main.set("evidence_noon", true)
        await _wait(1.0)
        var reg: Dictionary = main.get("region")
        var hs_stats: Array = reg.get("heights", [])
        var hmin := 999.9
        var hmax := -999.9
        for rowL in hs_stats:
                for vL in rowL:
                        var fL := float(vL)
                        hmin = minf(hmin, fL)
                        hmax = maxf(hmax, fL)
        print("LAKES region: n=%d sub_km=%s patch_km=%s span=%.3f km (min %.3f max %.3f)" % [
                hs_stats.size(), str(reg.get("sub_km")), str(reg.get("patch_km")),
                hmax - hmin, hmin, hmax])
        var gc: Vector2i = main.call("_subcell_of", 0.0, 0.0)
        var h0: float = main.call("_patch_height_at", gc.x, gc.y)
        print("LAKES atmosphere=", str(reg.get("atmosphere")), " landscape=", str(reg.get("landscape")))
        # LAKES_STAGE=2 skips the descent shots (the sandbox run window is
        # ~110 s; the harness splits into two runs).
        var stage := OS.get_environment("LAKES_STAGE")
        if stage == "2":
                await _shots_far(h0)
        elif stage == "3" or stage == "4":
                await _diag()
        else:
                # 1) top-down 20 km: the whole centre patch. TWO frames: mid-descent
                # (aerial, the ceiling spring is still falling) and settled (700 m).
                main.set("cam_pitch", 1.4)
                main.call("_set_camera", 20000.0, Vector3(0.0, h0 * 1000.0, 0.0), false)
                await _wait(0.7)
                _print_eye()
                await _shot("von_lakes_top")
                await _wait(3.0)
                _print_eye()
                await _shot("von_lakes_settled")
        print("LAKES nodes=%d data=%d" % [
                (main.get("_neighbor_nodes") as Dictionary).size(),
                (main.get("_neighbor_data") as Dictionary).size()])
        print("done")
        await _wait(0.3)
        get_tree().quit(0)

func _shots_far(h0: float) -> void:
        # The owner's real "zoomed out" view: the ceiling caps the eye at
        # 700 m, and dist_max = 700/sin(pitch) — so zooming out means a
        # NEAR-HORIZONTAL grazing view from 700 m, km back. These are the
        # two settled extremes of that view.
        # 2) grazing far: pitch 0.08 -> dist cap ~8.7 km.
        main.set("cam_pitch", 0.08)
        main.call("_set_camera", 8600.0, Vector3(0.0, h0 * 1000.0, 0.0), false)
        await _wait(5.0)
        _print_eye()
        await _shot("von_lakes_far")
        # 3) grazing mid: pitch 0.2 -> dist cap ~3.5 km.
        main.set("cam_pitch", 0.2)
        main.call("_set_camera", 3400.0, Vector3(0.0, h0 * 1000.0, 0.0), false)
        await _wait(4.0)
        _print_eye()
        await _shot("von_lakes_oblique")
        # 4) pitch 0.45 -> dist cap ~1.5 km.
        main.set("cam_pitch", 0.45)
        main.call("_set_camera", 1500.0, Vector3(0.0, h0 * 1000.0, 0.0), false)
        await _wait(3.5)
        _print_eye()
        await _shot("von_lakes_mid")
        # 5) DIAGNOSTIC: does the baked vertex hillshade reach the screen?
        #    Print the mesh's own color range, then kill the albedo grain
        #    texture (vertex colors stay) and reshoot: bands = colors work
        #    but were drowned; still flat = colors never reach the material.
        var tmesh: MeshInstance3D = main.get("terrain_mesh")
        if tmesh != null and tmesh.mesh != null:
                var arr := tmesh.mesh.surface_get_arrays(0)
                var vcols: PackedColorArray = arr[Mesh.ARRAY_COLOR]
                var lo_c := 9.9
                var hi_c := -9.9
                for c in vcols:
                        var lum: float = (c.r + c.g + c.b) / 3.0
                        lo_c = minf(lo_c, lum)
                        hi_c = maxf(hi_c, lum)
                print("LAKES mesh colors: n=%d lum %.3f..%.3f" % [vcols.size(), lo_c, hi_c])
        var tm: StandardMaterial3D = main.get("_terrain_mat")
        if tm != null:
                tm.albedo_texture = null
                await _wait(0.5)
                await _shot("von_diag_vcol")

func _diag() -> void:
        # LAKES_STAGE=3/4: camera at the grazing view, then diagnostics.
        var reg: Dictionary = main.get("region")
        var gc: Vector2i = main.call("_subcell_of", 0.0, 0.0)
        var h0: float = main.call("_patch_height_at", gc.x, gc.y)
        main.set("cam_pitch", 0.2)
        main.call("_set_camera", 3400.0, Vector3(0.0, h0 * 1000.0, 0.0), false)
        await _wait(4.0)
        _print_eye()
        await _shot("von_lakes_oblique")
        var envd: Environment = main.get("env")
        var tmesh: MeshInstance3D = main.get("terrain_mesh")
        if OS.get_environment("LAKES_STAGE") == "4":
                # A) fog off: if the "lake" turns textured, fog drowned it.
                if envd != null:
                        envd.fog_enabled = false
                await _wait(0.4)
                await _shot("von_diag_nofog")
                # B) centre terrain hidden: is the "lake" the centre mesh?
                if tmesh != null:
                        tmesh.visible = false
                await _wait(0.4)
                await _shot("von_diag_noterrain")
                # C) restore terrain, kill the sky: if the "lake" survives a
                #    black background, it is geometry; if it vanishes, the
                #    terrain mesh is NOT being drawn at all.
                if tmesh != null:
                        tmesh.visible = true
                if envd != null:
                        envd.background_mode = Environment.BG_COLOR
                        envd.background_color = Color(0.05, 0.02, 0.08)
                if tmesh != null:
                        print("LAKES tmesh: visible_in_tree=%s mesh=%s gpos=%s aabb=%s" % [
                                str(tmesh.is_visible_in_tree()),
                                str(tmesh.mesh != null),
                                str(tmesh.global_position),
                                str(tmesh.get_aabb())])
                var nn0: Dictionary = main.get("_neighbor_nodes")
                for k0 in nn0:
                        var nd0: Dictionary = nn0[k0]
                        var root0: Node3D = nd0.get("root")
                        if root0 != null:
                                print("LAKES neighbor %s root_visible=%s gpos=%s" % [
                                        k0, str(root0.is_visible_in_tree()), str(root0.global_position)])
                await _wait(0.4)
                await _shot("von_diag_nosky")
                # D) triplanar off: if the hillshade appears, Godot 4.7
                #    drops vertex colors in the triplanar path and the
                #    terrain needs a custom shader (or no triplanar).
                var tm: StandardMaterial3D = main.get("_terrain_mat")
                if tm != null:
                        tm.uv1_triplanar = false
                        tm.uv1_world_triplanar = false
                await _wait(0.4)
                await _shot("von_diag_notriplanar")
                # E) isolated vertex-color test: a 2x2 subdivided plane with
                #    a black->white vertex gradient, same material, 60 m in
                #    front of the camera. Gradient visible = engine fine,
                #    our mesh is the problem; flat = engine drops colors.
                var probe := MeshInstance3D.new()
                var pm := PlaneMesh.new()
                pm.size = Vector2(20, 20)
                pm.subdivide_width = 2
                pm.subdivide_depth = 2
                probe.mesh = pm
                var arrays2 := []
                arrays2.resize(Mesh.ARRAY_MAX)
                var pv: PackedVector3Array = pm.get_mesh_arrays()[Mesh.ARRAY_VERTEX]
                var pc := PackedColorArray()
                for v2 in pv:
                        var t2: float = clampf((v2.x + 10.0) / 20.0, 0.0, 1.0)
                        pc.append(Color(t2, t2, t2))
                arrays2[Mesh.ARRAY_VERTEX] = pv
                arrays2[Mesh.ARRAY_INDEX] = pm.get_mesh_arrays()[Mesh.ARRAY_INDEX]
                arrays2[Mesh.ARRAY_COLOR] = pc
                var am2 := ArrayMesh.new()
                am2.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays2)
                probe.mesh = am2
                probe.material_override = tm
                main.get("surface_root").add_child(probe)
                var camd: Camera3D = main.get("cam")
                var fwd: Vector3 = -camd.global_transform.basis.z.normalized()
                probe.global_position = camd.global_position + fwd * 60.0
                await _wait(0.4)
                await _shot("von_diag_probe")
                probe.queue_free()
                return
        var tmesh2: MeshInstance3D = main.get("terrain_mesh")
        if tmesh2 != null and tmesh2.mesh != null:
                var arr := tmesh2.mesh.surface_get_arrays(0)
                var vcols: PackedColorArray = arr[Mesh.ARRAY_COLOR]
                var lo_c := 9.9
                var hi_c := -9.9
                for c in vcols:
                        var lum: float = (c.r + c.g + c.b) / 3.0
                        lo_c = minf(lo_c, lum)
                        hi_c = maxf(hi_c, lum)
                print("LAKES mesh colors: n=%d lum %.3f..%.3f" % [vcols.size(), lo_c, hi_c])
        var tm: StandardMaterial3D = main.get("_terrain_mat")
        if tm != null:
                tm.albedo_texture = null
                await _wait(0.5)
                await _shot("von_diag_vcol")
