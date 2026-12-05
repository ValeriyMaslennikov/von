extends Node

## Visual check for the owner's 2026-12-05 report:
##   1) sunset must not wash the terrain white;
##   2) walking the camera east must re-centre the streamed section
##      (new cells load, the old centre becomes a neighbour).
## Run: xvfb-run godot --path client_godot stream_check.tscn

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


func _run() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        await _wait(4.0)
        main.call("_send", {"type": "view_planet", "planet_id": "sol-p2"})
        var waited := 0.0
        while main.get("mode") != "planet_map" and waited < 15.0:
                await _wait(0.3)
                waited += 0.3
        var ls: Vector2i = main.get("landing_site")
        main.call("_send", {"type": "view_region", "cx": ls.x, "cy": ls.y})
        waited = 0.0
        while main.get("mode") != "surface" and waited < 15.0:
                await _wait(0.3)
                waited += 0.3
        await _wait(1.0)
        print("region: ", (main.get("region") as Dictionary).get("cx", -1),
                ",", (main.get("region") as Dictionary).get("cy", -1),
                " patch_km=", (main.get("region") as Dictionary).get("patch_km", -1.0))

        # 1) wait for the sun to reach the horizon (flux 0.12..0.40)
        waited = 0.0
        var flux := 1.0
        while waited < 45.0:
                await _wait(0.2)
                waited += 0.2
                flux = float(main.get("last_sun_flux"))
                if flux >= 0.12 and flux <= 0.40:
                        break
        print("sunset flux=", flux, " after ", waited, "s")
        await _shot("von_sunset")

        # 1b) night: wait for the flux to drop below the night gate
        waited = 0.0
        flux = 1.0
        while waited < 45.0:
                await _wait(0.2)
                waited += 0.2
                flux = float(main.get("last_sun_flux"))
                if flux < 0.10:
                        break
        print("night flux=", flux, " after ", waited, "s")
        await _shot("von_night")

        # 2) walk the camera 1.6 cells east: the stream centre must follow
        var region: Dictionary = main.get("region")
        var cx0 := int(region.get("cx", -1))
        var cy0 := int(region.get("cy", -1))
        var cell_km := float(region.get("cell_km", 136.0))
        var e_km := cell_km * 1.6
        var h: float = main.call("_patch_height_bilinear_at", e_km, 0.0)
        main.set("cam_target", Vector3(e_km * 1000.0, h * 1000.0, 0.0))
        main.call("_maybe_recenter")
        waited = 0.0
        var moved := false
        while waited < 8.0:
                await _wait(0.2)
                waited += 0.2
                var r2: Dictionary = main.get("region")
                if int(r2.get("cx", -1)) != cx0 or int(r2.get("cy", -1)) != cy0:
                        moved = true
                        break
        print("recenter: ", cx0, ",", cy0, " -> ",
                (main.get("region") as Dictionary).get("cx", -1), ",",
                (main.get("region") as Dictionary).get("cy", -1),
                " moved=", moved, " nodes=", (main.get("_neighbor_nodes") as Dictionary).size())
        for key in (main.get("_neighbor_nodes") as Dictionary).keys():
                var nd: Dictionary = (main.get("_neighbor_nodes") as Dictionary)[key]
                print("  neighbour ", key, " root=", (nd["root"] as Node3D).position)
        # Give the asynchronous lod requests time to arrive (3 per second).
        for k in 6:
                main.set("_lod_budget", 3)
                main.call("_request_stream_ring")
                await _wait(1.0)
                print("  stream t+", k, " nodes=", (main.get("_neighbor_nodes") as Dictionary).size(),
                        " pending=", (main.get("_neighbor_pending") as Dictionary).size(),
                        " data=", (main.get("_neighbor_data") as Dictionary).size())
        await _shot("von_stream_recenter")
        # 3) Hohmann arc: send a probe to another planet of the same star and
        # capture the system view. The sim prices the transfer; the viewer
        # must draw the ellipse, not a straight chord.
        main.call("_send", {"type": "view_planet", "planet_id": null})
        await _wait(1.0)
        main.set("view_level", "system")
        main.call("_fit_system_camera")
        await _wait(0.5)
        var star_pos: Vector3 = (main.get("stars") as Dictionary)["sol"]["node"].position
        main.set("cam_target", star_pos)
        main.set("cam_dist", float(main.get("cam_dist")) * 0.55)
        main.call("_update_cam_transform")
        main.call("_send", {"type": "travel_to_planet", "ship_id": "probe-01", "planet_id": "sol-p1"})
        await _wait(3.0)
        await _shot("von_hohmann")
        main.call("_send", {"type": "set_time_scale", "multiplier": 60.0})
        await _wait(0.5)
        get_tree().quit()
