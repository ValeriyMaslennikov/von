extends Node

## N27-A: visual self-check of the REBUILT blueprint 3D model (night 27).
## A standalone scene: instantiates blueprint_viewer.tscn directly (no
## main.tscn, no gateway) and calls build_stack with THREE realistic
## telemetry payloads -- the exact shape the gateway's `blueprint` block
## publishes (Ship.blueprint_view, vnp_sim/universe/sim.py):
##   a) "designed3"   a heavy designed 3-stage stack: chemical booster x5,
##                    nuclear-thermal mid x2, electric-ion bus x3,
##                    panels 240 m2, dish 3.66 m, 4 rovers, 3 reactors;
##   b) "uniform_ion" a uniform legacy probe (tank_shell null, a single
##                    bus stage, electric-ion x2, panels 60 m2);
##   c) "orion_pulse" an Orion-style nuclear-pulse craft (engines_n 1:
##                    the pusher plate + the stacked shock rings).
## Each build is rendered three times (rebuild between fixtures, one
## viewport), awaited past frame_post_draw and saved to
## /home/z/my-project/download/: the card shot bp_shot_<name>.png, the
## quarter detail bp_detail_<name>.png and the side elevation
## bp_side_<name>.png (N28-A). A per-image statistic is printed (frame
## coverage, the stack's pixel bounding box, the dominant quantized
## colors) so a headless agent can verify the render without opening
## the PNG.
## Run:
##   xvfb-run -a <godot> --path client_godot --rendering-driver opengl3 \
##     shot_blueprint.tscn

const OUT_DIR := "/home/z/my-project/download"

var viewer: Node3D


func _ready() -> void:
        await get_tree().process_frame
        viewer = load("res://blueprint_viewer.tscn").instantiate()
        add_child(viewer)
        await get_tree().process_frame
        await _shot_stack("designed3", _fx_designed3())
        await _shot_stack("uniform_ion", _fx_uniform_ion())
        await _shot_stack("orion_pulse", _fx_orion_pulse())
        print("done")
        get_tree().quit(0)


func _shot_stack(nm: String, fx: Dictionary) -> void:
        viewer.call("build_stack", fx["stages"], fx["bus"],
                fx["mass_list"], fx["sum"])
        await get_tree().process_frame
        await get_tree().process_frame
        await RenderingServer.frame_post_draw
        var img := get_viewport().get_texture().get_image()
        var path := "%s/bp_shot_%s.png" % [OUT_DIR, nm]
        img.save_png(path)
        _img_stats(nm, img, str(fx["sum"]))
        # N27 detail pass (main agent's VLM inspection): a closer camera
        # on the SAME stack -- the card view must keep the whole vehicle
        # in frame, but a review render needs the hardware legible. The
        # viewer keeps its own camera; we only ride it for the detail PNG.
        var cam: Camera3D = viewer.get("cam")
        var keep_pos := cam.position
        var keep_look := Vector3(0.0, 1.12, 0.0)
        # Adaptive detail framing: the fixtures know their stack height
        # (the fit scale shrinks tall stacks), so frame each one to fill
        # the view -- mid-height look point, distance ~ 1.9x height.
        var top: float = float(viewer.get("built_top_y"))
        cam.position = Vector3(1.35 * top, 0.78 * top + 0.35, 1.15 * top + 0.3)
        cam.look_at(Vector3(0.0, top * 0.45, 0.0), Vector3.UP)
        await get_tree().process_frame
        await get_tree().process_frame
        await RenderingServer.frame_post_draw
        var dimg := get_viewport().get_texture().get_image()
        dimg.save_png("%s/bp_detail_%s.png" % [OUT_DIR, nm])
        _img_stats("detail_" + nm, dimg, str(fx["sum"]))
        # N28-A: SIDE ELEVATION of the same stack -- the camera on the
        # +X axis, slightly above mid-height, at the quarter-detail
        # range. The night-27 VLM pass read the key light's specular
        # stripe on one flank as "asymmetry"; a perspective view cannot
        # disprove that, an elevation shows the TRUE silhouette (both
        # flanks edge-on, no perspective skew) -- the reflection false
        # positive dies here.
        # N28 visual round 2: 13 deg off the pure +X axis -- the ion
        # engine PAIR rides the X axis (see _bp3d_bell_positions),
        # an exact-axis side view hides one module behind the other
        # (the VLM read the honest occlusion as a "missing engine").
        # N28 round 4: 0.50*top -- from 0.58 the flat wings edge-on
        # read as "hidden panels" (honest occlusion of a flat plate).
        cam.position = Vector3(1.8 * top, 0.50 * top, 0.42 * top)
        cam.look_at(Vector3(0.0, top * 0.45, 0.0), Vector3.UP)
        await get_tree().process_frame
        await get_tree().process_frame
        await RenderingServer.frame_post_draw
        var simg := get_viewport().get_texture().get_image()
        simg.save_png("%s/bp_side_%s.png" % [OUT_DIR, nm])
        _img_stats("side_" + nm, simg, str(fx["sum"]))
        cam.position = keep_pos
        cam.look_at(keep_look, Vector3.UP)


## Headless visual sanity: the stack's coverage of the frame, its pixel
## bounding box above the floor line, and the dominant quantized colors
## (the hull greys, the blue fill, the amber band, the near-black bells
## all show up as distinct clusters when the model actually rendered).
func _img_stats(nm: String, img: Image, sum_s: String) -> void:
        var w := img.get_width()
        var hgt := img.get_height()
        var bg := Color(0.024, 0.03, 0.052)
        var n_diff := 0
        var min_x := w
        var max_x := 0
        var min_y := hgt
        var max_y := 0
        var buckets := {}
        for y in hgt:
                for x in w:
                        var c := img.get_pixel(x, y)
                        if absf(c.r - bg.r) + absf(c.g - bg.g) \
                                        + absf(c.b - bg.b) > 0.06:
                                n_diff += 1
                                if x < min_x:
                                        min_x = x
                                if x > max_x:
                                        max_x = x
                                if y < min_y:
                                        min_y = y
                                if y > max_y:
                                        max_y = y
                                var key := "%d/%d/%d" % [
                                        int(c.r * 8.0), int(c.g * 8.0),
                                        int(c.b * 8.0)]
                                buckets[key] = int(buckets.get(key, 0)) + 1
        var top := []
        for k in buckets.keys():
                top.append([int(buckets[k]), str(k)])
        top.sort_custom(func(a, b): return a[0] > b[0])
        var top_s := ""
        for t in top.slice(0, 8):
                top_s += " %s(%d)" % [str(t[1]), int(t[0])]
        var line := "STATS %s: %dx%d cover=%.1f%% bbox=[%d..%d, %d..%d]" % [
                        nm, w, hgt, 100.0 * float(n_diff) / float(w * hgt),
                        min_x, max_x, min_y, max_y]
        line += " colors:" + top_s + " sum=" + sum_s
        print(line)


## --- fixture (a): the heavy designed 3-stage stack -----------------------
func _fx_designed3() -> Dictionary:
        var stages := [
                {
                        "index": 0, "role": "booster", "family": "chemical",
                        "engines_n": 5, "cluster_mass_kg": 17625.0,
                        "tank_shell_kg": 42000.0,
                        "propellant_cap_kg": 600000.0,
                        "structure_kg": 120000.0, "mechanism_kg": 2100.0,
                        "engine_hours_avg": 0.0, "state": "attached",
                },
                {
                        "index": 1, "role": "booster",
                        "family": "nuclear-thermal", "engines_n": 2,
                        "cluster_mass_kg": 64000.0,
                        "tank_shell_kg": 18000.0,
                        "propellant_cap_kg": 200000.0,
                        "structure_kg": 90000.0, "mechanism_kg": 1900.0,
                        "engine_hours_avg": 12.5, "state": "attached",
                        # N39-C: the B-10 local fission books on the mid
                        # stage -- the 3D power section draws on its skirt.
                        "local_reactor_blocks": 3,
                        "local_reactor_hours": 210.5,
                        "local_reactor_failed": 0,
                },
                {
                        "index": 2, "role": "bus", "family": "electric-ion",
                        "engines_n": 3, "cluster_mass_kg": 15000.0,
                        "tank_shell_kg": 12000.0,
                        "propellant_cap_kg": 80000.0,
                        "structure_kg": 100000.0, "mechanism_kg": 1500.0,
                        "engine_hours_avg": 4200.0, "state": "attached",
                },
        ]
        var bus := {
                "panels_m2": 240.0, "bus_kw": 120.0,
                "tank_material": "Ti-6Al-4V", "rover_count": 4,
                "reactor_blocks": 3,
                "comms": {"dish_m": 3.66, "tx_w": 23.0, "band": "X",
                        "note": "Voyager-class"},
        }
        var mass_list := [179625.0, 172000.0, 127000.0]
        return {"stages": stages, "bus": bus, "mass_list": mass_list,
                "sum": 478625.0}


## --- fixture (b): the uniform legacy probe -------------------------------
func _fx_uniform_ion() -> Dictionary:
        var stages := [
                {
                        "index": 0, "role": "bus", "family": "electric-ion",
                        "engines_n": 2, "cluster_mass_kg": 10000.0,
                        "tank_shell_kg": null,
                        "propellant_cap_kg": 60000.0,
                        "structure_kg": 90000.0, "mechanism_kg": 0.0,
                        "engine_hours_avg": 33100.0, "state": "attached",
                        "attribution": "uniform: масса не разложена "
                                + "(легаси-геном)",
                },
        ]
        var bus := {
                "panels_m2": 60.0, "bus_kw": 40.0,
                "tank_material": "Ti-6Al-4V", "rover_count": 2,
                "reactor_blocks": 2,
                "comms": {"dish_m": 3.66, "tx_w": 23.0, "band": "X",
                        "note": "Voyager-class"},
        }
        return {"stages": stages, "bus": bus, "mass_list": [100000.0],
                "sum": 100000.0}


## --- fixture (c): the Orion-style nuclear-pulse craft --------------------
func _fx_orion_pulse() -> Dictionary:
        var stages := [
                {
                        "index": 0, "role": "bus", "family": "nuclear-pulse",
                        "engines_n": 1, "cluster_mass_kg": 18000.0,
                        "tank_shell_kg": 45000.0,
                        "propellant_cap_kg": 120000.0,
                        "structure_kg": 180000.0, "mechanism_kg": 0.0,
                        "engine_hours_avg": 50.0, "state": "attached",
                },
        ]
        var bus := {
                "panels_m2": 120.0, "bus_kw": 120.0,
                "tank_material": "Ti-6Al-4V", "rover_count": 2,
                "reactor_blocks": 2,
                "comms": {"dish_m": 3.66, "tx_w": 23.0, "band": "X",
                        "note": "Voyager-class"},
        }
        return {"stages": stages, "bus": bus, "mass_list": [243000.0],
                "sum": 243000.0}
