extends Node

## Visual evidence: open the chart and a 3D section in the real client and
## save screenshots. Run under xvfb with a live gateway:
##   xvfb-run godot --path client_godot shot.tscn

var main: Node3D
var step := 0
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

func _run() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        await _wait(4.0)
        # System view screenshot.
        await _shot("von_space")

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
        # Same retry as verify: clustered planets can swallow one double-click.
        var waited := 0.0
        var attempts := 0
        while main.get("mode") != "planet_map" and waited < 25.0 and attempts < 8:
                scr = main.call("_screen_pos_of", main.get("planets")[host]["node"].position)
                main.call("_pick_at", scr)
                await _wait(0.2)
                main.call("_pick_at", scr)
                attempts += 1
                waited += 0.2
                var inner := 0.0
                while main.get("mode") != "planet_map" and inner < 0.8:
                        await _wait(0.2)
                        inner += 0.2
                        waited += 0.2
        await _wait(0.5)
        await _shot("von_chart_live")

        # Open a section at a spot that actually contains a rover when the
        # fleet is deployed: use the first live unit's own mining-grid cell;
        # otherwise the landing site (the base flag on the chart).
        var pick := Vector2i(main.get("landing_site"))
        var lu: Array = main.get("_last_units")
        for u in lu:
                if bool(u.get("alive", false)):
                        pick = Vector2i(int(u["x"]), int(u["y"]))
                        break
        # The chart texture must be decoded before its mapping is used.
        var mtex_wait := 0.0
        while main.get("map_tex") == null and mtex_wait < 15.0:
                await _wait(0.5)
                mtex_wait += 0.5
        var ls := pick
        var mtex = main.get("map_tex")
        if mtex == null:
                print("shot: chart never arrived, skipping section shots")
                print("done")
                get_tree().quit(1)
                return
        var zoom: float = main.get("map_zoom")
        var off: Vector2 = main.get("map_offset")
        var rows: Array = main.get("merc_row_y")
        var lon_b := (float(ls.x) + 0.5) / 256.0 * 360.0 - 180.0
        var map_x := 140.0 + off.x + (lon_b + 180.0) / 360.0 * float(mtex.get_width()) * zoom
        var map_y := 60.0 + off.y + float(rows[ls.y]) * zoom
        main.call("_select_region_at", Vector2(map_x, map_y))
        var btn = main.get("btn_open_region")
        if btn != null:
                btn.emit_signal("pressed")
        waited = 0.0
        while main.get("mode") != "surface" and waited < 15.0:
                await _wait(0.5)
                waited += 0.5
        await _wait(1.0)
        print("SHOT section: mode=%s region=%d last_units=%d units=%d" % [
                str(main.get("mode")), (main.get("region") as Dictionary).size(),
                (main.get("_last_units") as Array).size(), (main.get("units") as Dictionary).size(),
        ])
        # Owner 2026-12-05: shot 1 — a machine in the landscape (first
        # visible unit; if the fleet moved on — an honest demo machine on
        # the pad, same render path).
        var units0: Dictionary = main.get("units")
        var aim0 := Vector3.ZERO
        var found0 := false
        for uid in units0:
                var un: Node3D = units0[uid].get("node")
                if un != null and un.visible:
                        aim0 = un.position
                        found0 = true
                        break
        if not found0:
                main.call("_mk_unit", "demo-rover")
                units0 = main.get("units")
                var info0: Dictionary = units0.get("demo-rover", {})
                var un0: Node3D = info0.get("node")
                if un0 != null:
                        info0["local"] = true  # survive the snapshot sweep
                        var hc0: float = main.call("_patch_height_bilinear_at", 0.04, 0.0)
                        un0.position = Vector3(40.0, hc0 * 1000.0 + 0.02, 0)
                        un0.visible = true
                        aim0 = un0.position
                        found0 = true
        if found0:
                main.set("evidence_noon", true)
                main.set("cam_target", aim0 + Vector3(0, 1.0, 0))
                main.set("cam_dist", 22.0)
                main.set("cam_pitch", 0.32)
                main.call("_update_cam_transform")
                await _wait(0.4)
        await _shot("von_section_machine")
        # Shot 1b: the landed drone on its pad (when the pad is inside).
        var bm: MeshInstance3D = main.get("base_marker")
        if bm != null and bm.visible:
                main.set("cam_target", bm.position + Vector3(0, 4.5, 0))
                main.set("cam_dist", 20.0)
                main.set("cam_pitch", 0.22)
                main.call("_update_cam_transform")
                await _wait(0.3)
                await _shot("von_lander")
        # Shot 2: aerial — horizon, terrain ring and the atmosphere sky.
        var gc2: Vector2i = main.call("_subcell_of", 0.0, 0.0)
        var hc2: float = main.call("_patch_height_at", gc2.x, gc2.y)
        main.set("cam_pitch", 0.26)
        main.set("cam_yaw", 0.55)
        main.call("_set_camera", 12000.0, Vector3(0.0, hc2 * 1000.0, 0.0), false)
        await _wait(0.6)
        await _shot("von_section_live")
        var cam: Camera3D = main.get("cam")
        var ctgt: Vector3 = main.get("cam_target")
        var cdist: float = main.get("cam_dist")
        var sub_km: float = float((main.get("region") as Dictionary).get("sub_km", -1.0))
        var nn: int = int((main.get("region") as Dictionary).get("n", -1))
        var gc: Vector2i = main.call("_subcell_of", 0.0, 0.0)
        var hcenter: float = main.call("_patch_height_at", gc.x, gc.y)
        var gci: Vector2i = main.call("_subcell_of", cam.position.x / 1000.0, -cam.position.z / 1000.0)
        var gcam: float = main.call("_patch_height_at", gci.x, gci.y)
        print("SHOT cam: pos=%s target=%s dist=%.0f n=%d sub_km=%.3f h_center=%.2fkm ground_at_cam=%.2fkm" % [
                str(cam.position), str(ctgt), cdist, nn, sub_km, hcenter, gcam])
        await _shot("von_section_live")

        # Zoom close to a rover: aim the camera at a visible unit. If the
        # planet currently has no rovers on the ground (the fleet moves on),
        # park one demo machine at the section centre — same render path as
        # the real units (this is evidence for the rover MODEL, not state).
        var units: Dictionary = main.get("units")
        var aim := Vector3.ZERO
        var found := false
        var n_vis := 0
        for uid in units:
                var info: Dictionary = units[uid]
                var un: Node3D = info.get("node")
                if un != null and un.visible:
                        n_vis += 1
                        if not found:
                                aim = un.position
                                found = true
        print("SHOT units=", units.size(), " visible=", n_vis)
        if not found:
                main.call("_mk_unit", "demo-rover")
                units = main.get("units")
                var info0: Dictionary = units.get("demo-rover", {})
                var un0: Node3D = info0.get("node")
                if un0 != null:
                        info0["local"] = true  # survive the snapshot sweep
                        # Park 40 m east of the base pad (the pad disc would
                        # otherwise sit right under the machine), ON the true
                        # bilinear surface (nearest-vertex placement buried
                        # machines on slopes).
                        var hc: float = main.call("_patch_height_bilinear_at", 0.04, 0.0)
                        un0.position = Vector3(40.0, hc * 1000.0 + 0.02, 0)
                        un0.visible = true
                        aim = un0.position
                        found = true
        if found:
                # Evidence lighting: pin noon (the clicked planet may sit on
                # its night side for a long stretch — deep-space orbits). The
                # main script keeps the pin across snapshots; presentation
                # only, no sim state is touched.
                main.set("evidence_noon", true)
                main.set("cam_target", aim + Vector3(0, 0.8, 0))
                main.set("cam_dist", 9.0)
                main.set("cam_pitch", 0.55)
                main.call("_update_cam_transform")
                await _wait(0.4)
                await _shot("von_section_close")
        else:
                await _shot("von_section_close")

        # Owner 2026-12-05: honest sky of an AIRLESS body — sol-p1 (a baked
        # Mercury-class world, 308 C): black sky with stars, crisp terrain
        # silhouette, the sun disc. Open the planet, its pad cell, section.
        main.call("_send", {"type": "view_planet", "planet_id": "sol-p1"})
        waited = 0.0
        while main.get("mode") != "planet_map" and waited < 12.0:
                await _wait(0.5)
                waited += 0.5
        var mtex3 = main.get("map_tex")
        if main.get("mode") == "planet_map" and mtex3 != null:
                var ls3: Vector2i = main.get("landing_site")
                var zoom3: float = main.get("map_zoom")
                var off3: Vector2 = main.get("map_offset")
                var rows3: Array = main.get("merc_row_y")
                var lon3 := (float(ls3.x) + 0.5) / 256.0 * 360.0 - 180.0
                main.set("focus_machine", false)
                main.call("_select_region_at", Vector2(140, 60) + off3 + Vector2(
                        (lon3 + 180.0) / 360.0 * float(mtex3.get_width()) * zoom3,
                        float(rows3[ls3.y]) * zoom3,
                ))
                var btn3 = main.get("btn_open_region")
                if btn3 != null:
                        btn3.emit_signal("pressed")
                waited = 0.0
                while main.get("mode") != "surface" and waited < 15.0:
                        await _wait(0.5)
                        waited += 0.5
                await _wait(1.0)
                await _shot("von_airless")

        print("done")
        await _wait(0.3)
        get_tree().quit(0)
