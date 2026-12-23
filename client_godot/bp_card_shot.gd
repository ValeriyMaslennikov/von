extends Node

## N39-A: the owner's bug probe («перестал отображаться 3D-чертёж ступени
## в соответствующем разделе») — the REAL client path against the LIVE
## gateway (the same one the owner runs): connect as main.tscn does, wait
## for the fleet, open the blueprint card through the public button
## handler, soak a few snapshots, then screenshot:
##   1) the whole card (3D model + stage menu) — bp_card_live.png
##   2) the SubViewport ALONE, captured directly from
##      blueprint_3d_vp.get_texture() — bp_card_viewport.png
## and PRINT the diagnostics a headless agent can assert on:
##   panel visible, built stack signature, stage_nodes count,
##   bells_drawn, the menu row count, and the viewport's own
##   coverage statistic (is the 3D view actually DRAWING?).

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

func _stats(tag: String, img: Image) -> void:
        var w := img.get_width()
        var h := img.get_height()
        var covered := 0
        var dark := 0
        for y in range(0, h, 4):
                for x in range(0, w, 4):
                        var c: Color = img.get_pixel(x, y)
                        if c.r > 0.06 or c.g > 0.06 or c.b > 0.06:
                                covered += 1
                        else:
                                dark += 1
        var total := covered + dark
        print("STATS %s: %dx%d lit=%.1f%%" % [tag, w, h,
                100.0 * covered / float(maxi(1, total))])

func _run() -> void:
        main = load("res://main.tscn").instantiate()
        add_child(main)
        # The gateway is already running on 8765 (the owner's port).
        main.set("ws_url", "ws://127.0.0.1:8765/ws")
        # Wait for the fleet to arrive through the live snapshots.
        var waited := 0.0
        var sid := ""
        while waited < 30.0 and sid == "":
                var fleet: Dictionary = main.get("ships")
                for k in fleet:
                        sid = str(k)
                        break
                if sid == "":
                        await _wait(0.5)
                        waited += 0.5
        print("BP_PROBE fleet_size=", (main.get("ships") as Dictionary).size(),
                " picked=", sid, " waited=", waited)
        if sid == "":
                print("BP_PROBE FAIL: no fleet from the gateway")
                _finish(1)
                return
        await _wait(2.0)
        main.call("_on_blueprint_btn", sid)
        await _wait(2.5)
        var panel = main.get("blueprint_panel")
        var vp: SubViewport = main.get("blueprint_3d_vp")
        var viewer = main.get("blueprint_viewer")
        var menu_v: VBoxContainer = main.get("blueprint_3d_notes_v")
        var stack_v: VBoxContainer = main.get("blueprint_stack_v")
        print("BP_PROBE panel_visible=", panel.visible,
                " update_mode=", vp.render_target_update_mode,
                " vp_size=", vp.size)
        # holder walked up from the container below
        print("BP_PROBE window=", get_viewport().size,
                " panel_size=", (panel as Control).size)
        var bp3dc: Control = main.get("blueprint_3d_c")
        # Walk UP from the container: its holder panel and the HBox row.
        var holder: Control = bp3dc.get_parent() as Control
        var hbox: Control = holder.get_parent() as Control
        print("BP_PROBE container_size=", bp3dc.size,
                " holder_size=", holder.size,
                " hbox_size=", hbox.size,
                " holder_flags=", holder.size_flags_horizontal,
                " hbox_children=", hbox.get_child_count())
        print("BP_PROBE stage_nodes=", (viewer.get("stage_nodes") as Array).size(),
                " bells_drawn=", str(viewer.get("bells_drawn")),
                " rovers_drawn=", int(viewer.get("rovers_drawn")),
                " reactors_drawn=", int(viewer.get("reactors_drawn")))
        print("BP_PROBE menu_rows=", menu_v.get_child_count(),
                " schema_blocks=", stack_v.get_child_count(),
                " sig_len=", str(main.get("blueprint_3d_sig")).length())
        await RenderingServer.frame_post_draw
        var img := get_viewport().get_texture().get_image()
        img.save_png("/home/z/my-project/download/bp_card_live.png")
        _stats("card", img)
        var vimg: Image = vp.get_texture().get_image()
        vimg.save_png("/home/z/my-project/download/bp_card_viewport.png")
        _stats("viewport", vimg)
        _finish(0)

func _finish(code: int) -> void:
        await _wait(0.3)
        print("done")
        get_tree().quit(code)
