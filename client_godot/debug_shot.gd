extends Node

## Debug: paint the terrain mesh unshaded red to prove it renders, then
## dump the mesh AABB and camera transform.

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

func _run() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        await _wait(4.0)
        main.set("view_level", "system")
        main.call("_fit_system_camera")
        await _wait(1.0)
        var fleet: Dictionary = main.get("ships")
        var host := ""
        for k in fleet:
                var sd: Dictionary = fleet[k]["data"]
                if str(sd.get("state", "")) in ["ORBITING", "LANDED"]:
                        host = str(sd.get("planet_id", ""))
                        if main.get("planets").has(host):
                                break
        if host == "" and main.get("planets").size() > 0:
                host = main.get("planets").keys()[0]
        var scr: Vector2 = main.call("_screen_pos_of", main.get("planets")[host]["node"].position)
        main.set("selected_planet", "")
        main.call("_pick_at", scr)
        await _wait(0.3)
        main.call("_pick_at", scr)
        var waited := 0.0
        while main.get("mode") != "planet_map" and waited < 25.0:
                await _wait(0.5)
                waited += 0.5
        var ls: Vector2i = main.get("landing_site")
        var mtex = main.get("map_tex")
        var zoom: float = main.get("map_zoom")
        var off: Vector2 = main.get("map_offset")
        var rows: Array = main.get("merc_row_y")
        var lon_b := (float(ls.x) + 0.5) / 256.0 * 360.0 - 180.0
        var map_x := 140.0 + off.x + (lon_b + 180.0) / 360.0 * float(mtex.get_width()) * zoom
        var map_y := 60.0 + off.y + float(rows[ls.y]) * zoom
        main.call("_select_region_at", Vector2(map_x, map_y))
        main.get("btn_open_region").emit_signal("pressed")
        waited = 0.0
        while main.get("mode") != "surface" and waited < 15.0:
                await _wait(0.5)
                waited += 0.5
        await _wait(0.5)
        var tm: MeshInstance3D = main.get("terrain_mesh")
        if tm == null or tm.mesh == null:
                print("DEBUG: no terrain mesh")
                get_tree().quit(1)
                return
        var aabb: AABB = tm.mesh.get_aabb()
        print("DEBUG: mesh aabb pos=", aabb.position, " size=", aabb.size)
        var arrs: Array = tm.mesh.surface_get_arrays(0)
        var cols: PackedColorArray = arrs[Mesh.ARRAY_COLOR]
        var nrm: PackedVector3Array = arrs[Mesh.ARRAY_NORMAL]
        var vts: PackedVector3Array = arrs[Mesh.ARRAY_VERTEX]
        var cmin := 1e9
        var cmax := -1e9
        var ny_min := 1e9
        var ny_max := -1e9
        for k in range(0, cols.size(), 97):
                var c: Color = cols[k]
                var v := (c.r + c.g + c.b) / 3.0
                cmin = minf(cmin, v)
                cmax = maxf(cmax, v)
                ny_min = minf(ny_min, nrm[k].y)
                ny_max = maxf(ny_max, nrm[k].y)
        print("DEBUG: color lum range=", cmin, "..", cmax)
        print("DEBUG: normal.y range=", ny_min, "..", ny_max)
        var y0: float = vts[0].y
        var ymin := 1e9
        var ymax := -1e9
        for k in range(0, vts.size(), 97):
                ymin = minf(ymin, vts[k].y)
                ymax = maxf(ymax, vts[k].y)
        print("DEBUG: vertex y range=", ymin, "..", ymax, " sample v0=", vts[0])
        var mat = tm.material_override
        print("DEBUG: mat=", mat, " vcolor=", mat.vertex_color_use_as_albedo if mat != null else "nil")
        var cam: Camera3D = main.get("cam")
        print("DEBUG: cam pos=", cam.global_position, " target=", main.get("cam_target"))
        print("DEBUG: sun energy=", main.get("sun").light_energy)
        var dbg := StandardMaterial3D.new()
        dbg.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        dbg.albedo_color = Color(0.1, 0.9, 0.1)
        tm.material_override = dbg
        await RenderingServer.frame_post_draw
        get_viewport().get_texture().get_image().save_png(
                "/home/z/my-project/download/von_debug_red.png")
        print("DEBUG: shot saved")
        get_tree().quit(0)
