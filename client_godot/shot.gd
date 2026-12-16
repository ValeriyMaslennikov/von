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

        # Owner 2026-12-08: summary top-overlap evidence — open the summary
        # menu full-screen and shoot it (its own refresh feeds once a second,
        # so wait past the first tick). Taken right after the system view so
        # a slow chart pick can never starve this evidence.
        var bs: Button = main.get("btn_summary")
        if bs != null:
                main.call("_set_summary_open", true)
                await _wait(2.0)
                await _shot("von_summary_open")
                main.call("_set_summary_open", false)
                await _wait(0.5)

        main.set("view_level", "system")
        main.call("_fit_system_camera")
        await _wait(1.0)
        # The system view builds asynchronously (the gateway streams stars/
        # planets first): wait for a valid host with a BUILT node, else the
        # dict access below races the client (the Invalid-key crash 2026-12-17).
        var host := ""
        var host_wait := 0.0
        while host_wait < 20.0:
                var fleet: Dictionary = main.get("ships")
                var planets: Dictionary = main.get("planets")
                for k in fleet:
                        var sd: Dictionary = fleet[k].get("data", {})
                        var pid := str(sd.get("planet_id", ""))
                        if (str(sd.get("state", "")) in ["ORBITING", "LANDED"]
                                        and planets.has(pid)
                                        and planets[pid].get("node") != null):
                                host = pid
                                break
                if host != "":
                        break
                if planets.size() > 0:
                        for pid0 in planets:
                                if planets[pid0].get("node") != null:
                                        host = str(pid0)
                                        break
                        if host != "":
                                break
                await _wait(0.5)
                host_wait += 0.5
        if host == "":
                print("shot: system view never built, skipping chart shots")
                print("done")
                get_tree().quit(1)
                return
        var scr: Vector2 = main.call("_screen_pos_of", main.get("planets")[host]["node"].position)
        # Select the host planet and open its map through the UI BUTTON
        # (_on_map_btn sends view_planet): pixel double-clicks race the ship
        # labels parked on the planet (the probes cover their host -- the
        # 2026-12-17 evidence run never left the system view). The button
        # path is the same one the pilot uses, deterministic.
        main.set("selected_planet", host)
        main.call("_on_map_btn")
        var waited := 0.0
        while main.get("mode") != "planet_map" and waited < 15.0:
                await _wait(0.5)
                waited += 0.5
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
        var map_x := 352.0 + off.x + (lon_b + 180.0) / 360.0 * float(mtex.get_width()) * zoom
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
                main.call("_select_region_at", Vector2(352, 60) + off3 + Vector2(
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

        # Owner 2026-12-05, new-feature evidence (sol-p2 section is open):
        # (a) залежи СВЕРХУ — камера под мягким потолком (~600 м), тинт
        #     провинции + валуны обязаны читаться;
        # (b) «К роверу» — переход к ближайшей машине с переключением участка;
        # (c) стриминг — соседние патчи подгружаются вокруг секции;
        # (d) потолок — из попытки подняться камера плавно возвращается.
        main.call("_send", {"type": "view_planet", "planet_id": "sol-p2"})
        waited = 0.0
        # The mode switch to planet_map fires exactly on the sol-p2 world_info
        # (the view changed from the airless section's planet), so waiting on
        # the mode is sufficient; world_info carries no planet id field.
        while waited < 15.0 and main.get("mode") != "planet_map":
                await _wait(0.5)
                waited += 0.5
        if main.get("mode") == "planet_map":
                var ls4: Vector2i = main.get("landing_site")
                main.set("selected_region", ls4)
                main.set("focus_machine", false)
                main.call("_on_open_region_btn")
        # Wait for the section payload itself (mode alone races: the previous
        # section may still be open; the payload is the ground truth).
        waited = 0.0
        while waited < 15.0 and (
                main.get("mode") != "surface"
                or int((main.get("region") as Dictionary).get("n", 0)) == 0
        ):
                await _wait(0.5)
                waited += 0.5
        main.set("evidence_noon", true)  # дневной свет для снимков
        await _wait(1.5)
        if main.get("mode") == "surface":
                # (a) slope rocks from above: the rockiest subcell (terrain
                # code 2+) nearest the patch CENTRE (an edge cell looks past
                # the mesh rim into the void; the curvature drop at the rim
                # is ~1 km). Owner 2026-12-08: rocks stay, ore markers do
                # not — this shot is the rocks evidence (no ore tint exists).
                var reg: Dictionary = main.get("region")
                var n5: int = int(reg.get("n", 256))
                var cell5 := Vector2i(-1, -1)
                var best5 := 999999999
                var code5 := 0
                for i5 in range(n5 / 4, 3 * n5 / 4, 4):
                        for j5 in range(n5 / 4, 3 * n5 / 4, 4):
                                var tc := int(main.call("_patch_terrain_code_at", i5, j5))
                                if tc < 2:
                                        continue
                                var dd := (i5 - n5 / 2) * (i5 - n5 / 2) + (j5 - n5 / 2) * (j5 - n5 / 2)
                                if dd < best5 or (dd == best5 and tc > code5):
                                        best5 = dd
                                        cell5 = Vector2i(i5, j5)
                                        code5 = tc
                var sub5: float = float(reg.get("sub_km", 0.417))
                var e_km := 0.0
                var n_km := 0.0
                if cell5.x >= 0:
                        e_km = (float(cell5.x) - n5 / 2.0 + 0.5) * sub5
                        n_km = (n5 / 2.0 - 0.5 - float(cell5.y)) * sub5
                var h5: float = main.call("_patch_height_bilinear_at", e_km, n_km)
                main.set("cam_pitch", 1.25)
                main.call("_set_camera", 500.0, Vector3(e_km * 1000.0, h5 * 1000.0, -n_km * 1000.0), false)
                await _wait(0.6)
                print("SHOT rocks_top: cell=%s code=%d eye=%.0fm" % [str(cell5), code5, main.get("cam").position.y - h5 * 1000.0])
                await _shot("von_rocks_top")
                # (c) streaming: wait for the neighbour ring, then a shot with
                # the camera pulled back to ~ceiling (neighbours on the edges).
                await _wait(4.0)
                var nnodes: int = (main.get("_neighbor_nodes") as Dictionary).size()
                var ndata: int = (main.get("_neighbor_data") as Dictionary).size()
                print("SHOT stream: nodes=%d data=%d ring=%d" % [nnodes, ndata, main.get("_stream_ring")])
                var gc6: Vector2i = main.call("_subcell_of", 0.0, 0.0)
                var h6: float = main.call("_patch_height_at", gc6.x, gc6.y)
                main.set("cam_pitch", 0.20)
                main.call("_set_camera", 3000.0, Vector3(0.0, h6 * 1000.0, 0.0), false)
                await _wait(0.6)
                await _shot("von_stream_ring")
                # (d) soft ceiling: force a high eye, the spring must bring it
                # back under 700 m.
                main.set("cam_dist", 26000.0)
                main.set("cam_pitch", 1.1)
                main.call("_update_cam_transform")
                await _wait(2.5)
                var cam7: Camera3D = main.get("cam")
                var d7: float = sqrt(cam7.position.x * cam7.position.x + cam7.position.z * cam7.position.z)
                var g7: float = main.call("_patch_height_bilinear_at", cam7.position.x / 1000.0, -cam7.position.z / 1000.0)
                var eye7: float = cam7.position.y - g7 * 1000.0
                print("SHOT ceiling: eye=%.0fm (limit 700)" % eye7)
                await _shot("von_ceiling")
                # (b) goto the nearest rover — TWO paths: the real nearest
                # (inside the patch -> direct approach) and a forced FAR cell
                # (outside 160 km -> the automatic patch switch, the owner's
                # original complaint "не получается перейти к роверу").
                var lu9: Array = main.get("_last_units")
                if lu9.size() > 0:
                        var reg0: Dictionary = main.get("region")
                        print("SHOT goto pre: region=%s,%s units=%d ls=%s" % [
                                int(reg0.get("cx", -1)), int(reg0.get("cy", -1)),
                                lu9.size(), str(main.get("landing_site"))])
                        main.call("_on_goto_rover")
                        await _wait(1.0)
                        await _shot("von_goto_rover")
                else:
                        print("SHOT goto_rover: no live units on this planet")
                # Far-cell switch: inject a fake alive rover 5 cells east,
                # 6 south of the pad (outside the current section).
                var lsx: Vector2i = main.get("landing_site")
                var ww: int = main.get("world_w")
                var fake := {
                        "id": "far-rover", "x": (lsx.x + 5) % ww, "y": lsx.y + 6,
                        "alive": true, "state": "moving",
                        "energy_kwh": 90.0, "battery_kwh": 120.0,
                        "fuel_kg": 1000.0, "fuel_cap_kg": 24000.0,
                        "cargo_kg": 0.0, "cargo_cap_kg": 12000.0, "mined_total_kg": 0.0,
                }
                var lu0: Array = main.get("_last_units")
                lu0.append(fake)
                # Only the fake rover: real machines near the pad would win
                # the "nearest" contest and the shot would never exercise the
                # outside-the-patch switch path.
                main.set("_last_units", [fake])
                main.call("_on_goto_rover")
                await _wait(1.5)
                var regF: Dictionary = main.get("region")
                print("SHOT goto far +1.5s: region=%s,%s (want %s,%s)" % [
                        int(regF.get("cx", -1)), int(regF.get("cy", -1)),
                        (lsx.x + 5) % ww, lsx.y + 6])
                await _wait(3.5)
                await _shot("von_goto_far")
                # PHASE 4 night perf: revisit the home section -- the centre
                # mesh + collider must come from the payload-hash LRU cache
                # (no ~150k-vertex rebuild; boulders/far-ring still rebuild).
                main.set("_last_units", lu9)
                main.call("_on_goto_rover")
                await _wait(2.0)
                var regR: Dictionary = main.get("region")
                print("SHOT revisit: region=%s,%s units=%d" % [
                        int(regR.get("cx", -1)), int(regR.get("cy", -1)),
                        (main.get("_last_units") as Array).size()])
                await _shot("von_revisit_cache")

        print("done")
        await _wait(0.3)
        get_tree().quit(0)
