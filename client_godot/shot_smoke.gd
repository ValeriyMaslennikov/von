extends Node3D
## Smoke test for software-GL screenshots under xvfb (N27 tooling).
func _ready() -> void:
        var viewer = load("res://blueprint_viewer.tscn").instantiate()
        add_child(viewer)
        var stages := [{
                "index": 0, "role": "bus", "family": "chemical",
                "engines_n": 3, "cluster_mass_kg": 10575.0,
                "tank_shell_kg": 2000.0, "propellant_cap_kg": 80000.0,
                "structure_kg": 3000.0, "mechanism_kg": 0.0,
                "engine_hours_avg": 0.0, "state": "attached",
        }]
        var bus := {"panels_m2": 120.0, "bus_kw": 1.2, "tank_material": "al-lith",
                "rover_count": 2, "reactor_blocks": 2,
                "comms": {"dish_m": 3.66, "tx_w": 23.0, "band": "X"}}
        viewer.build_stack(stages, bus, [15575.0], 15575.0)
        await RenderingServer.frame_post_draw
        var img := get_viewport().get_texture().get_image()
        img.save_png("/tmp/render/smoke.png")
        print("SMOKE_OK ", img.get_size())
        get_tree().quit()
