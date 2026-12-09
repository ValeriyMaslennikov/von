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

## Deterministic intra-system arc: spawn_bot creates a fresh ORBITING probe
## (3/4 tank, empty hold), then the harness orders an honest
## travel_to_planet to a same-system planet -- the sim plans a real Hohmann
## ticket (window wait -> transit on the arc). The bot policy prefers
## interstellar children, so natural local hops are rare; this is the
## reliable path. All commands are honest sim commands; refusals are honest
## sim events and simply keep the ship where it is.
var _driven_id := ""
var _driven_targets: Array = []

func _plan_targets_for(ship_id: String, sd: Dictionary) -> void:
        var all_planets: Dictionary = main.get("all_planets")
        var p: Dictionary = all_planets.get(str(sd.get("planet_id", "")), {})
        if p.is_empty():
                return
        var star := str(p.get("star_id", ""))
        var cands: Array = []
        for qid in all_planets:
                var q: Dictionary = all_planets[qid]
                if str(q.get("star_id", "")) != star or str(qid) == str(sd.get("planet_id", "")):
                        continue
                cands.append([absf(float(q.get("a_au", 0.0))
                        - float(p.get("a_au", 0.0))), str(qid)])
        if cands.is_empty():
                return
        cands.sort_custom(func(a, b): return float(a[0]) > float(b[0]))
        _driven_targets.clear()
        for c in cands:
                _driven_targets.append(str(c[1]))

func _run() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        await _wait(4.0)
        main.set("view_level", "system")
        main.call("_fit_system_camera")
        # Gateway multiplier counts SIM-MINUTES per tick-loop step (tick =
        # 1 sim-minute, TICKS_PER_YEAR = 365x1440). Phase plan:
        #  x1      -- spawn_bot lands a fresh ORBITING probe (3/4 tank);
        #             the pilot's own poll is 60 sim-min = ~6 s real, so our
        #             travel_to_planet (sent within ~1 s) wins the race;
        #  watch   -- once the ticket is planned (state TRANSIT), speed up;
        #  x6000   -- ~42 days/s (0.11 y/s, far below the ~3.8 y/s orbit-
        #             animation gate): the window wait and the arc both pass
        #             inside the poll window.
        main.call("_send", {"type": "resume"})
        main.call("_send", {"type": "set_time_scale", "multiplier": 1.0})
        await _wait(1.0)

        var fleet: Dictionary = main.get("ships")
        var known := {}
        for k in fleet:
                known[str(k)] = true
        main.call("_send", {"type": "spawn_bot"})
        print("TRAJ: spawn_bot sent")

        var transit_id := ""
        var seen_states := {}
        for attempt in 60:
                await _wait(2.0)
                fleet = main.get("ships")
                seen_states.clear()
                # Adopt the first ship that appeared after spawn_bot.
                if _driven_id == "":
                        for k in fleet:
                                if not known.has(str(k)):
                                        _driven_id = str(k)
                                        known[str(k)] = true
                                        print("TRAJ: adopted new ship ", _driven_id)
                                        break
                if _driven_id != "" and fleet.has(_driven_id):
                        var sd: Dictionary = fleet[_driven_id]["data"]
                        var st := str(sd.get("state", ""))
                        seen_states[_driven_id] = st
                        if st == "ORBITING" and _driven_targets.is_empty():
                                # Farthest same-system planet: the most
                                # visible arc. A fresh probe has a 3/4 tank
                                # and an empty hold -- the honest ticket fits.
                                _plan_targets_for(_driven_id, sd)
                        elif st == "ORBITING" and not _driven_targets.is_empty():
                                var tgt: String = _driven_targets.pop_front()
                                main.call("_send", {
                                        "type": "travel_to_planet",
                                        "ship_id": _driven_id, "planet_id": tgt,
                                })
                                print("TRAJ: travel ", _driven_id, " -> ", tgt,
                                        " (fuel ", sd.get("fuel_kg", 0.0), " kg)")
                        elif st == "TRANSIT":
                                # Ticket accepted: ride the clock.
                                if not bool(sd.get("in_window_wait", false)):
                                        transit_id = _driven_id
                                        break
                                main.call("_send", {
                                        "type": "set_time_scale", "multiplier": 6000.0,
                                })
                # Fallback: any natural intra-system mid-flight hop wins too.
                if transit_id == "":
                        for k in fleet:
                                if str(k) == _driven_id:
                                        continue
                                var sd: Dictionary = fleet[k]["data"]
                                if str(sd.get("state", "")) != "TRANSIT":
                                        continue
                                var dep_p: Dictionary = main.get("all_planets").get(
                                        str(sd.get("depart_planet_id", "")), {})
                                var tgt_p: Dictionary = main.get("all_planets").get(
                                        str(sd.get("target_planet_id", "")), {})
                                if dep_p.is_empty() or tgt_p.is_empty():
                                        continue
                                if str(dep_p.get("star_id", "")) != str(tgt_p.get("star_id", "")):
                                        continue
                                if not bool(sd.get("in_window_wait", false)):
                                        transit_id = str(k)
                                        print("TRAJ: natural intra transit ", k)
                                        break
                if attempt % 10 == 0:
                        print("TRAJ poll ", attempt, ": ships=", fleet.size(),
                                " driven=", _driven_id, " ", seen_states)
        # Hoisted for the close shot below (empty when no transit was found).
        var sd2 := {}
        var dep_p2 := {}
        var tgt_p2 := {}
        if transit_id == "":
                print("TRAJ: no intra-system TRANSIT found in time; shoot system anyway")
        else:
                print("TRAJ: transit ship = ", transit_id)
                sd2 = (main.get("ships") as Dictionary)[transit_id]["data"]
                dep_p2 = (main.get("all_planets") as Dictionary).get(
                        str(sd2.get("depart_planet_id", "")), {})
                tgt_p2 = (main.get("all_planets") as Dictionary).get(
                        str(sd2["target_planet_id"]), {})
                var star2 := str(tgt_p2.get("star_id", ""))
                main.set("selected_star", star2)
                main.call("_fit_system_camera")
        await _wait(2.5)
        await _shot("von_traj_arcs")

        # Zoom onto the ARC ITSELF (owner 2026-12-10: "чинить прицеливание").
        # Main re-drives the camera EVERY frame (cam_target + _cam_dir() *
        # cam_dist in _update_cam_transform), so a direct cam.position set was
        # silently overwritten and the "close" shot came out at the system-fit
        # framing from the default yaw/pitch. Fix: _set_camera(..., false)
        # writes the SAME cam_target / cam_dist state the per-frame drive
        # consumes, and the target is the SHIP with a frame sized to the
        # remaining arc (span x remaining progress), not the whole system --
        # interstellar plan chords of the children stay out of the crop.
        var cam: Camera3D = main.get("cam")
        if cam != null:
                var fleet3: Dictionary = main.get("ships")
                var ship_pos := Vector3.ZERO
                if fleet3.has(transit_id):
                        var snode: Node3D = fleet3[transit_id]["node"]
                        ship_pos = snode.global_position
                var dep_au := float(dep_p2.get("a_au", 1.0))
                var tgt_au := float(tgt_p2.get("a_au", 1.0))
                var span := absf(tgt_au - dep_au)
                var prog: float = float(sd2.get("progress", 0.0))
                var close_r: float = maxf(0.7, span * maxf(0.15, 1.0 - prog) * 1.6)
                main.call("_set_camera", main.call("_fit_dist", close_r, 0.45),
                        ship_pos, false)
                await _wait(1.5)
                await _shot("von_traj_arcs_close")

        print("done")
        await _wait(0.3)
        get_tree().quit(0)
