extends Node

## Visual evidence for the PHASE 4 night slice: the planned trajectory of an
## intra-system transit must render as the Hohmann arc the ship rides, not a
## straight chord (owner 2026-12-09). Run under xvfb with a live gateway:
##   xvfb-run godot --path client_godot traj.tscn
## Polls the ships registry until someone is in TRANSIT (the live sim keeps
## hopping at x60), drives the camera to the host star and saves
## von_traj_arcs.png plus a straight-chord control absence probe.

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
        main.set("view_level", "system")
        main.call("_fit_system_camera")
        # Keep the sim rolling at x60 so hops happen; orbits animate below the
        # 3.8 years/s gate (render clock rides the planets).
        main.call("_send", {"type": "resume"})
        main.call("_send", {"type": "set_time_scale", "multiplier": 60.0})
        await _wait(1.0)

        var transit_id := ""
        for attempt in 12:
                var fleet: Dictionary = main.get("ships")
                for k in fleet:
                        var sd: Dictionary = fleet[k]["data"]
                        if str(sd.get("state", "")) == "TRANSIT" \
                                        and not bool(sd.get("in_window_wait", false)):
                                var dep_p: Dictionary = main.get("all_planets").get(
                                        str(sd.get("depart_planet_id", "")), {})
                                var tgt_p: Dictionary = main.get("all_planets").get(
                                        str(sd.get("target_planet_id", "")), {})
                                if dep_p.is_empty() or tgt_p.is_empty():
                                        continue
                                # Intra-system hop only (the arc case).
                                if str(dep_p.get("star_id", "")) == str(tgt_p.get("star_id", "")):
                                        transit_id = str(k)
                                        break
                if transit_id != "":
                        break
                await _wait(5.0)

        if transit_id == "":
                print("TRAJ: no intra-system TRANSIT found in time; shoot system anyway")
        else:
                print("TRAJ: transit ship = ", transit_id)
                var sd2: Dictionary = (main.get("ships") as Dictionary)[transit_id]["data"]
                var tgt_p2: Dictionary = (main.get("all_planets") as Dictionary).get(
                        str(sd2["target_planet_id"]), {})
                var star2 := str(tgt_p2.get("star_id", ""))
                main.set("selected_star", star2)
                main.call("_fit_system_camera")
        await _wait(2.5)
        await _shot("von_traj_arcs")

        # Zoom closer on the same star so the arc is legible (the plan line is
        # thin; a tighter camera makes the curvature unambiguous).
        var cam: Camera3D = main.get("cam")
        if cam != null:
                var spos: Vector3 = (main.get("stars") as Dictionary)[
                        str(main.get("selected_star"))]["node"].position
                cam.position = spos + Vector3(0, 26, 34)
                main.set("cam_target", spos)
                await _wait(1.5)
                await _shot("von_traj_arcs_close")

        print("done")
        await _wait(0.3)
        get_tree().quit(0)
