extends Node3D
## Von Viewer v4 — visual layer rewrite (2026-12-01 owner directive).
## OBSERVATION-ONLY research instrument. Simulation logic, protocol and data
## structures are UNCHANGED — this file only renders what the gateway sends.
##
## Design system:
##   - one font (default), sizes 22/13/12/11; fixed pixel-space labels
##   - palette: bg #05070d, text #e8eefc, secondary #9fb0d0, accents
##     cyan #4fc3f7 (fuel), amber #ffb74d (cargo)
##   - bodies: screenRadius = clamp(k*log(D/Dmin), minPx, maxPx); star >= 3x
##     largest planet; probes are 10 px diamond markers (no spheres/halos)
##   - galaxy stars: single style, size/color by spectral class only
##   - labels: 2D overlay with collision boxes, priority hiding, aggregation
##     ("N зондов"), leader lines; fixed 12 px, never scale with zoom
##   - camera: auto-fit (content 70-85% of frame), smooth tweened transitions

const WS_URL := "ws://127.0.0.1:8765/ws"
const TICKS_PER_YEAR := 525600.0
# N25-C: the client-side merged chat history cap (the gateway sends only
# a 30-entry tail per snapshot; the client keeps the whole conversation it
# has seen so a shorter tail never blanks the feed).
const CHAT_HIST_MAX := 200
const PICK_RADIUS_PX := 26.0
const TRAIL_LEN := 300
# N26-A: единый квадратный глиф-кнопка чертежа (строки флота HUD, строки
# юнитов сводки, карточка выбранного юнита — везде один и тот же символ
# вместо разнобоя «ЧЕРТЁЖ»/«▤»/«ЧЕРТЁЖ ЮНИТА»).
const BP_BTN_GLYPH := "▤"

# ---- Animation gates (owner rule 2026-12-05, rate-based — see
# _surface_anim_on / _orbit_anim_on): above 1.4 days/s the surface day/night
# strobe freezes (light pins to a stable daytime fill, the HUD shows a note);
# above 3.8 years/s EVERY animation freezes — planets, trails, intra-system
# ships — EXCEPT interstellar flights, which keep riding their path.

const COL_TEXT := Color(0.91, 0.93, 0.99)
const COL_SEC := Color(0.62, 0.69, 0.82)
const COL_ORBIT := Color(0.35, 0.42, 0.56, 0.30)
const COL_ORBIT_SEL := Color(0.55, 0.85, 1.0, 0.85)
const COL_FUEL := Color(0.31, 0.76, 0.97)
const COL_CARGO := Color(1.0, 0.72, 0.30)
const COL_LEADER := Color(0.62, 0.69, 0.82, 0.42)

# Spectral classes -> single galaxy style (color + fixed screen px).
const SPECTRAL := {
        "M": {"color": Color(1.0, 0.62, 0.50), "px": 12.0},
        "K": {"color": Color(1.0, 0.75, 0.48), "px": 14.0},
        "G": {"color": Color(1.0, 0.95, 0.72), "px": 16.0},
        "F": {"color": Color(0.96, 0.97, 1.0), "px": 18.0},
        "A": {"color": Color(0.74, 0.82, 1.0), "px": 20.0},
}

var peer: WebSocketPeer
# N26-C (TZ-SIM-MENU): адрес АКТИВНОГО шлюза — меняется при переключении
# между параллельными симуляциями; WS_URL остаётся стартовым первичным
# (его меню запоминает как источник списка симуляций).
var ws_url := WS_URL
var retry_clock := 0.0

# ---- universe data ----
var stars := {}
var star_order: Array = []
var planets := {}
var all_planets := {}
var selected_star := ""
var selected_planet := ""
var selected_ship := ""
var sim_tick := 0
var sim_years := 0.0
var multiplier := 60.0
var paused := false
var tps := 20.0
var warping := false
# Local time interpolation: the gateway pushes ~tps snapshots per wall second,
# so at a high multiplier the raw tick jumps in big steps. The viewer renders
# one snapshot interval behind, interpolating between the previous and the
# current tick -> orbits and flight paths stay smooth instead of polygonal.
var render_tick := 0.0
var _tick_from := 0.0
var _tick_to := 0.0
# Frozen animation clock (owner rule): above 3.8 years/s planets, trails and
# intra-system flights freeze at THIS tick; interstellar flights keep using
# render_tick, so the fleet still visibly crosses the galaxy.
var _space_anim_tick := 0.0
var _snap_wall := 0.0
var _snap_interval := 0.05
var _ticks_per_snap := 1.0
# Честная скорость (владелец 2026-12-07): сколько СИМ-лет реально проходит за
# одну стенную секунду — измерено по приходу снапшотов, а не по формуле
# tps × multiplier / 525600. Отрицательное = ещё не измерено (первый снапшот).
var _honest_yps := -1.0
var _rate_last_wall := 0.0
var _rate_last_tick := -1.0

# ---- view state ----
var view_level := "galaxy"
var mode := "space"

# ---- fleet ----
var ships := {}
var _fleet_sig := ""

# ---- DRONE-F: drones on intra-system hops ----
var drones := {}  # unit_id -> {sprite, data}
var _last_hop_menus := {}
var btn_fly: Button
var fly_dialog: AcceptDialog
var fly_drone_opt: OptionButton
var fly_target_opt: OptionButton
var drone_msg: Label
var _drone_msg_left := 0.0

# ---- surface ----
# The mining grid (world_w x world_h, cells of cell_km km) is the rover
# state machine's abstraction; the CHART is the true-scale Mercator PNG the
# sim renders, and `region` is the small true-scale 3D section shown on click.
var world_w := 256
var world_h := 128
var planet_info: Dictionary = {}
var map_meta: Dictionary = {}
var region: Dictionary = {}  # region_info payload: heights/terrain/ore
var region_pal: Array = []  # N26: the region's own 5 terrain stops (payload)
var region_heights: Array = []
var region_terrain: Array = []
var region_sub_km := 1.0
var last_sun_flux := 1.0  # live day-phase of the viewed surface (evidence/UX)
var evidence_noon := false  # evidence harness pins noon for close-up shots
var selected_region := Vector2i(-1, -1)
var map_press_pos := Vector2.ZERO
var landing_site := Vector2i(32, 32)
var _last_units := []
var _last_wrecks := []
var _last_fleet := []  # last space snapshot ships (for the evolution HUD)

# ---- patch streaming (owner 2026-12-05: подгружать новые участки по
# направлению движения, старые выгружать; кольцо 3×3 в базе, 5×5 при FPS≥50)
var _neighbor_data := {}     # "cx|cy" -> lod region payload (LRU-кэш данных)
var _neighbor_nodes := {}    # "cx|cy" -> {root, n, sub_km}
var _neighbor_pending := {}  # "cx|cy" -> true (запрос в полёте)
var _stream_ring := 1        # 1 -> 3×3, 2 -> 5×5
var _fps_avg := 60.0
var _fps_clock := 0.0
var _lod_clock := 0.0
var _lod_budget := 0         # сколько lod-запросов можно отправить за секунду
var _recenter_in_flight := false  # автоматический переход центра стрима
var _pending_recenter := Vector2i(-1, -1)  # cell of the in-flight recenter
var _recenter_sent_ms := 0     # watchdog: a lost answer must not block streaming
# Прогрессивная сборка соседних патчей (владелец 2026-12-06: "лаги"): рецентр
# или пачка lod-ответов собирает меши не за один кадр, а по одному за кадр.
var _neighbor_build_queue: Array = []
var _boulder_mesh: ArrayMesh = null
# Гибрид (владелец 2026-12-06): трисмеш-коллайдер центрального патча --
# ближний LOD имеет настоящую физическую поверхность; соседние LOD-патчи
# остаются визуальными (их высоты всё равно аналитические).
var _terrain_body: StaticBody3D = null
# PHASE 4 night perf (owner "подумай над оптимизацией"): the centre patch
# mesh + its trimesh collider are PURE functions of the region payload
# (heights + terrain codes + cell size). Re-centring to a previously visited
# region rebuilt ~150k vertices in GDScript plus a 295k-triangle collider
# from scratch. Cache the built pair keyed by the payload hashes (LRU 3:
# each entry holds ~9 MB of mesh arrays + ~3.5 MB of collider faces).
# Boulders and the far ring still rebuild every time -- they are cheap and
# their inputs change independently.
var _region_build_cache := {}
var _region_cache_order: Array = []
const REGION_BUILD_CACHE_CAP := 3
const CAM_CEIL_M := 700.0    # мягкий потолок камеры над грунтом (владелец)
const SKIRT_M := 40.0        # юбка кромки патча: прячет шов LOD-соседей

# ---- nodes ----
var sun: DirectionalLight3D
var cam: Camera3D
var env: Environment
var sky_mat: ProceduralSkyMaterial  # live day/night sky (owner 2026-12-05)
var space_root: Node3D
var system_root: Node3D
var fleet_root: Node3D
var lines_root: Node3D
var trails_mesh: MeshInstance3D
var plans_mesh: MeshInstance3D
var surface_root: Node3D
var terrain_mesh: MeshInstance3D
## Нейтральные скальные валуны на склонах (owner 2026-12-08: камни остаются
## там, где рельеф их задаёт — hills/rocks/cliff; рудных камней-маркеров
## больше НЕТ: «ископаемые — это не дроп как в играх», руда видна только
## на обзорной карте).
var rock_mmi: MultiMeshInstance3D
var base_marker: MeshInstance3D
var unit_root: Node3D
var units := {}
var wreck_root: Node3D
var wreck_nodes := {}
# Owner 2026-12-05: horizon ring (coarse sim truth beyond the section), the
# harsh sun disc + star panorama of airless bodies, and the landed probe
# model standing on its pad.
var far_mesh: MeshInstance3D
var sun_disc: Sprite3D
var star_panorama: ImageTexture
var drone_model: Node3D
var focus_machine := false  # the next region opens centred on a machine
var btn_goto_drone: Button
var btn_goto_rover: Button

# ---- Меню-сводка (владелец 2026-12-06: «возможность открыть меню вместо
# три де визуализации: кто куда летит, что происходит, генеалогическое древо
# дронов»; при открытии рендер останавливается, сим тикает в фоне — меню
# показывает живые данные, при закрытии вид продолжается по таймлайну) ----
var summary_layer: CanvasLayer
var summary_panel: Control
var summary_year: Label
# N25 (owner 2026-12-18): every ship row in the summary is a real Control
# row now (not a RichTextLabel line) so each row carries its own «ЧЕРТЁЖ»
# button -- the promised entry point that existed only in the HUD fleet
# card before.
var summary_rows_scroll: ScrollContainer
var summary_rows_v: VBoxContainer
var summary_card_btn: Button
var _summary_rows_sig := ""            # N25: rows rebuild only on change
var summary_tree: Tree
var summary_card: RichTextLabel
var summary_events: RichTextLabel
var summary_agents: Tree
var agent_thoughts: RichTextLabel
var btn_summary: Button
var summary_open := false
var _summary_refresh_clock := 0.0
# N26-C (TZ-SIM-MENU): меню симуляций — перезапуск текущей с параметрами
# Вселенной и ПАРАЛЛЕЛЬНЫЕ прогоны (директива владельца 2026-12-19).
# Вся логика — в отдельном узле client_godot/sim_menu.gd; здесь только
# маленькие хуки с маркером «N26-C» (кнопка, open/close, Esc, сброс).
var sim_menu: CanvasLayer
var sim_menu_btn: Button
# PHASE 8 (§58.6): the AI agents' thought rings from the snapshot's additive
# "agents" block; view-only (I-8) -- the client renders them verbatim.
var _ai_agents: Array = []
var _agents_refreshed_at := 0            # e2e sentinel: agents tree rebuilt OK
var _ai_agents_ever := false             # a non-empty agents block arrived this
                                         # session: an EMPTY one then honestly
                                         # clears the stale tree (bug 2026-12-12)
var _selected_agent_id := ""
# §58.9: the AI chat overlay -- the owner chats with an external LLM right
# in the summary (no answer FILES). View-only I-8 holds: the pasted text
# leaves as a Command and returns as a VALIDATED envelope the sim executes.
var ai_chat_panel: PanelContainer
var ai_chat_scroll: ScrollContainer      # the bubble feed (modern chat look)
var ai_chat_log_v: VBoxContainer         # bubble containers live here
var ai_chat_dot: Label                   # "●" state dot (green = mode on)
var ai_chat_input: TextEdit
var ai_chat_title: Label
var ai_chat_mode_btn: Button
var ai_chat_ship := ""
var _ai_chat_blocks: Array = []          # snapshot "ai_chat" additive block
var _ai_chat_mode := false               # the open agent's chat-mode flag
var _chat_local_tail: Array = []         # instant client lines (expire 30 s,
                                         # survive feed rebuilds, dedup vs log)
var ai_chat_last_prompt_len := -1        # e2e sentinel: last ai_prompt package size
var _ai_chat_feed_sig := ""              # last rendered feed signature: the
                                         # feed rebuilds only on real change
                                         # (it used to rebuild ~20x/s and
                                         # yank the scroll under the reader)
var _ai_chat_force_scroll := false       # snap to bottom once after open
var _ai_chat_wait_deadline_ms := 0       # ai_mode watchdog: when the gateway
                                         # must have answered by (0 = none)
var _ai_chat_wait_warned := false        # one honest diagnostic per open
var _ai_chat_retry_deadline_ms := 0      # N25-C: ONE stale ai_mode re-send
                                         # (~1.2 s after the open) when the
                                         # first send was silently lost
var _ai_chat_retried := false           # the retry fires at most once/open
var _ai_chat_history: Array = []         # N25-C: the merged feed, append-only
                                         # by (tick, dir, text), cap CHAT_HIST_MAX
var _ai_chat_history_ship := ""          # the ship the history belongs to
var _ai_chat_copy_flash: Array = []      # N25-C: pending «СКОПИРОВАНО»
                                         # flashes, one {btn, until_ms} per
                                         # clicked bubble, restored in _process
# N25 (TZ-AI-API): the named API-key manager -- the owner pastes a key right
# in the chat panel, NAMES it and BINDS it to a probe; the gateway itself
# calls the bound provider (the auto-pilot loop). View-only data (I-8): the
# snapshot's `api_keys` block carries NAMES ONLY and the key VALUE never
# comes back (I-9) -- the client is a remote control, never an HTTP client.
var _api_key_names: Array = []            # snapshot "api_keys".keys (names)
var _api_notice := ""                     # the last key-op verdict (honest)
var _ai_key_by_ship := {}                 # ship_id -> bound key NAME
var _api_keys_ui_sig := ""                # rebuild gate (20 Hz snapshots)
var api_keys_box: VBoxContainer          # the collapsible API-КЛЮЧИ section
var api_keys_toggle: Button
var api_keys_status: Label
var api_key_name_in: LineEdit
var api_key_value_in: LineEdit
var api_key_model_in: LineEdit
var api_key_url_in: LineEdit
var api_key_prompt_opt: OptionButton
var api_key_bind_menu: OptionButton
# N24 (TZ-PROBE-BLUEPRINT): the engineering schematic overlay -- the stage
# stack of the pinned probe, strictly from the snapshot's `blueprint` block
# (zero client physics; every number is the sim's own ledger).
var blueprint_panel: PanelContainer
var blueprint_ship := ""
var blueprint_stack_v: VBoxContainer
var blueprint_head_l: Label
var blueprint_bus_v: VBoxContainer
var blueprint_totals_l: Label
# N25 (owner 2026-12-18: «кнопка чертёжа в сводке миссии не существует» +
# «высланная 3D-модель корабля со ступенями -- показывать точно»). The
# uploaded model file never reached the repo (the upload area was wiped by
# a sandbox recycle, git history has no mesh asset), so the honest path is
# the EXACT data-driven model: every visual element of the 3D stack is
# derived from the published `blueprint` telemetry itself (I-8: display
# arithmetic only -- ratios and sums of published values, no sim logic,
# no artistic shortcut). The overlay keeps its own canvas layer so the
# card opens above BOTH the HUD and the mission summary.
var blueprint_layer: CanvasLayer
var blueprint_3d_c: SubViewportContainer
var blueprint_3d_vp: SubViewport
var blueprint_3d_root: Node3D
var blueprint_3d_notes_v: VBoxContainer
var blueprint_3d_sig := ""
# N26-A: корень сцены вьюера (blueprint_viewer.tscn внутри SubViewport;
# вся логика 3D-модели живёт там) + тумблеры скрытия ступеней: индекс ->
# скрыто, живёт между rebuild-ами вьюера (сигнатура rebuild-ит только
# при реальном изменении телеметрии), сбрасывается при смене корабля
# или вселенной; _bp_menu_rows — узлы строк меню ТЕКУЩЕГО рендера
# (для затемнения скрытых).
var blueprint_viewer
var _bp_stage_hidden := {}
var _bp_menu_rows := {}
var _lineage: Array = []                # lineage_info.ships (все юниты эпохи)
var _lineage_tick := 0                  # тик среза lineage_info
var _lineage_by_id := {}
var _selected_lineage_id := ""
var _event_log: Array = []              # последние sim_event (лента + биографии)
const _EVENT_LOG_CAP := 300

# ---- overlays / hud ----
var overlay: Overlay
var hud_root: CanvasLayer
var hud_top: HBoxContainer
var hud_box: PanelContainer
var fleet_box: PanelContainer
var fleet_rows: VBoxContainer
var hud_time: Label
var hud_warp: Label
var hud_status: Label
var hud_info: Label
var hud_hint: Label
var btn_pause: Button
var btn_nav: Button
var btn_map: Button
var btn_map3d: Button
var btn_open_region: Button
var btn_map_back: Button
var btn_collapse: Button
var speed_slider: HSlider
## N36: отложенная отправка ползунка темпа — состояние дренажа (см.
## _slider_send_flush): драг больше не заливает шлюз командами (каждая
## команда = полный снапшот всем), финальное значение уходит по
## отпусканию, промежуточные — не чаще SLIDER_SEND_EVERY_S.
const SLIDER_SEND_EVERY_S := 0.25
var _slider_pending := -1.0
var _slider_flush_clock := 0.0
var _slider_flush_now := false
var slider_label: Label
var panels_collapsed := false
var _slider_synced := false
# N31-A (ночь 31): честные отказы шлюза должны доживать до глаз владельца
# (LESSONS §8), а не перетираться следующим HUD-обновлением: пока метка
# времени не истекла, периодические строки в hud_status молчат.
var _gw_notice_until := 0
# N31-A: был ли сокет когда-либо ОТКРЫТ — после разрыва пишем честную
# строку в hud_time, а не молчаливый повтор подключений.
var _ws_was_open := false

# ---- mercator map ----
var map_layer: CanvasLayer
var map_panel: Control
var map_view: Control    # clipped chart viewport between the HUD panels
var map_hint: Label
var map_texture: TextureRect
var map_title: Label
var map_markers: Node2D

# The chart viewport: it must NOT run under the left info panel (330 px) or
# the right fleet panel (332 px) — the owner's "layers mixing" report.
const MAP_ORIGIN := Vector2(352.0, 60.0)
const MAP_RIGHT_MARGIN := 344.0
const MAP_BOTTOM_MARGIN := 56.0


## Screen rect available to the chart (between the HUD panels).
func _map_area() -> Rect2:
        var vp := get_viewport().get_visible_rect().size
        return Rect2(
                MAP_ORIGIN,
                Vector2(
                        maxf(160.0, vp.x - MAP_ORIGIN.x - MAP_RIGHT_MARGIN),
                        maxf(160.0, vp.y - MAP_ORIGIN.y - MAP_BOTTOM_MARGIN),
                )
        )
var map_tex: ImageTexture
var map_zoom := 1.0
var _map_fit_zoom := 0.25  # the zoom at which the whole planet fits the viewport
var map_offset := Vector2.ZERO
var map_dragging := false
var merc_row_y := []  # map-pixel ordinate of every mining-grid lat row

# ---- textures ----
var tex_glow: ImageTexture
var tex_diamond: ImageTexture

# ---- camera ----
var cam_yaw := -0.8
var cam_pitch := 1.0
var cam_dist := 30.0
var cam_target := Vector3.ZERO
var orbiting := false
var panning := false
var cam_anim := {
        "active": false, "t": 0.0, "dur": 0.7,
        "ft": Vector3.ZERO, "tt": Vector3.ZERO, "fd": 30.0, "td": 30.0,
}


# ===================== inner classes =====================

## Fixed-pixel 2D overlay: collision-managed labels, leader lines, rings,
## selection markers and the galaxy scale legend (req. 3.1-3.3, 6.1-6.2).
class Overlay extends Control:
        var font: Font
        var items: Array = []
        var lines: Array = []
        var rings: Array = []
        var legend: Dictionary = {}
        var _pool: Array = []
        var _placed: Array = []

        func _init() -> void:
                set_anchors_preset(Control.PRESET_FULL_RECT)
                mouse_filter = Control.MOUSE_FILTER_IGNORE
                font = ThemeDB.fallback_font

        func clear_frame() -> void:
                items = []
                lines = []
                rings = []
                legend = {}
                _placed = []

        func add_label(text: String, pos: Vector2, prio: int, col: Color, r: float) -> void:
                items.append({"t": text, "p": pos, "k": prio, "c": col, "r": r})

        func add_line(a: Vector2, b: Vector2, col: Color) -> void:
                lines.append({"a": a, "b": b, "c": col})

        func add_ring(pos: Vector2, r: float, col: Color) -> void:
                rings.append({"p": pos, "r": r, "c": col})

        func set_legend(pos: Vector2, length_px: float, text: String) -> void:
                legend = {"p": pos, "l": length_px, "t": text}

        func _place() -> void:
                items.sort_custom(func(a, b): return a["k"] < b["k"])
                var boxes: Array[Rect2] = []
                for it in items:
                        var sz: Vector2 = font.get_string_size(
                                it["t"], HORIZONTAL_ALIGNMENT_LEFT, -1, 12
                        )
                        var anchor: Vector2 = it["p"]
                        var r: float = it["r"]
                        var x0: float = anchor.x - sz.x * 0.5
                        var cands: Array[Vector2] = [
                                Vector2(x0, anchor.y - r - sz.y - 4.0),
                                Vector2(x0, anchor.y + r + 4.0),
                                Vector2(anchor.x - r - sz.x - 6.0, anchor.y - sz.y * 0.5),
                                Vector2(anchor.x + r + 6.0, anchor.y - sz.y * 0.5),
                                Vector2(x0 + 12.0, anchor.y - r - sz.y - 12.0),
                                Vector2(x0 - 12.0, anchor.y + r + 12.0),
                        ]
                        var chosen: Vector2 = Vector2(0, 0)
                        var ok := false
                        for c in cands:
                                var rect := Rect2(c, sz)
                                var bad := false
                                for b in boxes:
                                        if b.intersects(rect):
                                                bad = true
                                                break
                                if not bad:
                                        chosen = c
                                        ok = true
                                        break
                        if not ok:
                                continue  # crowded out: this label is hidden entirely
                        boxes.append(Rect2(chosen, sz))
                        var leader := chosen.distance_to(anchor) > r + 10.0
                        _placed.append({
                                "t": it["t"], "x": chosen, "c": it["c"],
                                "anchor": anchor, "leader": leader,
                        })
                var i := 0
                for pl in _placed:
                        while _pool.size() <= i:
                                var l := Label.new()
                                l.add_theme_font_size_override("font_size", 12)
                                l.mouse_filter = Control.MOUSE_FILTER_IGNORE
                                add_child(l)
                                _pool.append(l)
                        var lab: Label = _pool[i]
                        lab.text = pl["t"]
                        lab.position = pl["x"]
                        lab.modulate = pl["c"]
                        lab.visible = true
                        i += 1
                for j in range(i, _pool.size()):
                        _pool[j].visible = false

        func apply() -> void:
                _place()
                queue_redraw()

        func _draw() -> void:
                for it in _placed:
                        if it["leader"]:
                                draw_line(it["anchor"], it["x"] + Vector2(0, 6), COL_LEADER, 1.0)
                for rg in rings:
                        draw_arc(rg["p"], rg["r"], 0.0, TAU, 48, rg["c"], 1.5, true)
                for ln in lines:
                        draw_line(ln["a"], ln["b"], ln["c"], 1.0)
                if not legend.is_empty():
                        var p: Vector2 = legend["p"]
                        var l: float = legend["l"]
                        var c := Color(0.62, 0.69, 0.82, 0.8)
                        draw_line(p, p + Vector2(l, 0), c, 1.5)
                        draw_line(p, p + Vector2(0, -5), c, 1.0)
                        draw_line(p + Vector2(l, 0), p + Vector2(l, -5), c, 1.0)
                        draw_string(
                                font, p + Vector2(0, -10), legend["t"],
                                HORIZONTAL_ALIGNMENT_LEFT, -1, 12, c
                        )


## Compact fuel/cargo bar for the fleet panel (req. 5.1).
class MiniBar extends Control:
        var frac := 0.0
        var col := Color(0.31, 0.76, 0.97)

        func _init() -> void:
                custom_minimum_size = Vector2(56, 5)
                mouse_filter = Control.MOUSE_FILTER_IGNORE

        func set_data(f: float, c: Color) -> void:
                frac = clampf(f, 0.0, 1.0)
                col = c
                queue_redraw()

        func _draw() -> void:
                draw_rect(Rect2(0, 0, size.x, size.y), Color(1, 1, 1, 0.10))
                draw_rect(Rect2(1, 1, (size.x - 2) * frac, size.y - 2), col)


# ===================== lifecycle =====================

func _ready() -> void:
        tex_glow = _make_glow_texture(128)
        tex_diamond = _make_diamond_texture(16)
        _build_scene()
        _build_hud()
        _build_map_layer()
        overlay = Overlay.new()
        var overlay_layer := CanvasLayer.new()
        overlay_layer.layer = 3
        overlay_layer.add_child(overlay)
        add_child(overlay_layer)
        _build_summary_menu()
        # N26-D (владелец 2026-12-19: «удобство слежения за всем процессом,
        # также должно быть меню»): сборка оверлея МЕНЮ ПРОЦЕССА — весь его
        # код в process_menu.gd (свой CanvasLayer 22), здесь только хук.
        _setup_process_menu()
        # N26-C (TZ-SIM-MENU): меню симуляций — отдельный слой-узел; вся
        # логика в sim_menu.gd, здесь только ссылка на себя (пульт).
        sim_menu = load("res://sim_menu.gd").new()
        sim_menu.main = self
        add_child(sim_menu)
        _connect_ws()


func _process(delta: float) -> void:
        # N36: отложенная отправка ползунка темпа (не чаще 4/с во время драга:
        # каждая промежуточная позиция — отдельная команда, а каждая команда
        # рассылает полный снапшот — драг больше не заливает шлюз и клиент).
        _slider_send_flush(delta)
        # N25-C: the chat-open resilience is TIME-driven -- a gateway that
        # omits the ai_chat key between changes (or goes silent entirely)
        # must not leave the owner staring at «Ждём первый ответ шлюза…»,
        # and a flashed copy button must fade back on its own.
        _ai_chat_wait_tick()
        _chat_copy_flash_restore()
        # DRONE-F: transient command-result notice.
        if _drone_msg_left > 0.0:
                _drone_msg_left -= delta
                if _drone_msg_left <= 0.0:
                        drone_msg.text = ""
        # N25: the blueprint 3D stack slowly turns while the card is open —
        # a static oblique view would hide each stage's engine ring behind
        # the hull. Deliberately BEFORE the peer gate: the model must also
        # turn under the headless CLIENT-1 soak (peer == null there).
        if blueprint_panel != null and blueprint_panel.visible \
                        and blueprint_3d_root != null:
                blueprint_3d_root.rotate_y(delta * 0.35)
        if peer == null:
                return
        peer.poll()
        var st := peer.get_ready_state()
        if st == WebSocketPeer.STATE_OPEN:
                if not _ws_was_open:
                        _ws_was_open = true
                        hud_time.text = ""
                while peer.get_available_packet_count() > 0:
                        _on_message(JSON.parse_string(peer.get_packet().get_string_from_utf8()))
                retry_clock = 0.0
                # N26-A: the open blueprint card is a full overlay — the
                # camera behind it must not drift on held WASD/Space keys
                # (_unhandled_input blocks event input; _navigate_keys is
                # POLLED and bypasses it, so the branch itself is gated).
                var _bp_overlay := blueprint_panel != null \
                                and blueprint_panel.visible
                if mode == "space" and not summary_open and not _bp_overlay:
                        # Glide the render clock smoothly toward the latest tick using
                        # wall-clock time; never snap forward — that is what made orbits
                        # and flight paths look jagged at high warp.
                        var alpha := 0.0
                        if _snap_interval > 0.001:
                                var now_s := Time.get_ticks_msec() / 1000.0
                                alpha = clampf((now_s - _snap_wall) / _snap_interval, 0.0, 1.0)
                        render_tick = _tick_from + (_tick_to - _tick_from) * alpha
                        # Above the 3.8 years/s gate the frozen clock stops:
                        # planets/trails/intra-system ships hold their frame,
                        # interstellar flights keep gliding on render_tick.
                        if _orbit_anim_on():
                                _space_anim_tick = render_tick
                        _navigate_keys(delta)
                        _update_cam_anim(delta)
                        _render_space()
                elif mode == "surface" and not summary_open and not _bp_overlay:
                        _navigate_keys(delta)
                        _update_cam_anim(delta)
                        _apply_camera_ceiling(delta)
                        # Render clock advances here too: rover motion rides
                        # the same interpolated timeline as the space view
                        # (never snaps — that is what made motion jagged).
                        var alpha_s := 0.0
                        if _snap_interval > 0.001:
                                var now_s := Time.get_ticks_msec() / 1000.0
                                alpha_s = clampf((now_s - _snap_wall) / _snap_interval, 0.0, 1.0)
                        render_tick = _tick_from + (_tick_to - _tick_from) * alpha_s
                        _maybe_recenter()
                        _update_surface_markers()
                        _animate_surface_units()
                        _update_sun_disc()
                        # Прогрессивная сборка соседей: максимум один патч-меш
                        # за кадр (владелец 2026-12-06: рецентр и пачка lod-
                        # ответов больше не дают фриза на сборку мешей).
                        if not _neighbor_build_queue.is_empty():
                                var bkey: String = _neighbor_build_queue.pop_front()
                                if _in_stream(bkey) or _ring_dist(
                                        bkey, int(region.get("cx", 0)), int(region.get("cy", 0))
                                ) <= _stream_ring + 1:
                                        _build_neighbor_node(bkey)
                        # Стриминг: FPS-адаптивное кольцо 3×3 ↔ 5×5 и бюджет
                        # lod-запросов (3 в секунду — шлюз не захлёбывается).
                        _fps_avg = lerpf(_fps_avg, 1.0 / maxf(delta, 0.001), 0.04)
                        _fps_clock += delta
                        _lod_clock += delta
                        if _lod_clock >= 1.0:
                                _lod_clock = 0.0
                                _lod_budget = 3
                                _request_stream_ring()
                        if _fps_clock >= 3.0:
                                _fps_clock = 0.0
                                if _fps_avg >= 50.0 and _stream_ring < 2:
                                        _stream_ring = 2
                                        _request_stream_ring()
                                elif _fps_avg < 30.0 and _stream_ring > 1:
                                        _stream_ring = 1
                                        _shrink_stream()
                                        _request_stream_ring()
                if summary_open:
                        # Пауза рендера (владелец 2026-12-06): 3D не рисуется и
                        # камера не двигается; меню обновляется живыми данными
                        # (~1 Гц) — сим в гейтвее продолжает тикать.
                        # (владелец 2026-12-09) НО визуальные часы продолжают
                        # скользить по снапшотам: раньше render_tick замирал,
                        # а снапшоты продолжали переставлять _tick_to — на
                        # закрытии сводки часы гнали весь пропуск за один
                        # снапшот-интервал (рывок солнца/роверов — «промотка»).
                        # Теперь на закрытии анимация просто ПРОДОЛЖАЕТСЯ.
                        var alpha_sum := 0.0
                        if _snap_interval > 0.001:
                                var now_sum := Time.get_ticks_msec() / 1000.0
                                alpha_sum = clampf(
                                        (now_sum - _snap_wall) / _snap_interval, 0.0, 1.0)
                        render_tick = _tick_from + (_tick_to - _tick_from) * alpha_sum
                        _summary_refresh_clock += delta
                        if _summary_refresh_clock >= 1.0:
                                _summary_refresh_clock = 0.0
                                _send({"type": "view_lineage"})
                                _refresh_summary()
        elif st == WebSocketPeer.STATE_CLOSED:
                # N31-A: разрыв после успешного сеанса — не молчим (LESSONS §8:
                # «интерфейс говорит»); повтор подключений продолжает идти.
                if _ws_was_open:
                        hud_time.text = "нет соединения с шлюзом — переподключаемся…"
                retry_clock += delta
                if retry_clock > 2.0:
                        _connect_ws()


# ===================== time formatting =====================

func fmt_years(y: float) -> String:
        if y < 0.01:
                return "%.1f д" % (y * 365.25)
        if y < 1.0:
                return "%.2f г" % y
        if y < 1000.0:
                return "%.1f г" % y
        if y < 1000000.0:
                return "%.1f тыс. лет" % (y / 1000.0)
        return "%.2f млн лет" % (y / 1000000.0)


func _fmt_mult(m: float) -> String:
        if m < 1000.0:
                return "%d" % int(m)
        if m < 1000000.0:
                return "%d тыс." % (int(m) / 1000.0)
        if m < 1000000000.0:
                return "%d млн" % (int(m) / 1000000.0)
        return "%.1f млрд" % (m / 1000000000.0)


## N27: three-significant-digit display formatting (92.3, 1.75, 0.0061).
## GDScript's % operator has NO %g specifier -- the N26 pressure line
## («%.3g бар») crashed the planet HUD on every snapshot with
## "String formatting error: unsupported format character". The
## magnitude band picks a supported fixed-point form instead; an exact
## zero renders as the honest "0" ("0 бар", not "0.000000 бар"); pure
## display, no data changes.
func _fmt_sig3(v: float) -> String:
        var a := absf(v)
        if a == 0.0:
                return "0"
        if a >= 100.0:
                return "%.0f" % v
        if a >= 10.0:
                return "%.1f" % v
        if a >= 1.0:
                return "%.2f" % v
        if a >= 0.01:
                return "%.3f" % v
        if a >= 0.0001:
                return "%.4f" % v
        return "%.6f" % v


func _rate_per_sec() -> float:
        # Sim years per one wall second at the current pace (the owner must see it).
        return tps * multiplier / TICKS_PER_YEAR


## Честная скорость (владелец 2026-12-07): измеренные сим-леты за стенную
## секунду. Пока измерения нет (первый снапшот), возвращаем номинал.
func _honest_years_per_sec() -> float:
        return _honest_yps if _honest_yps >= 0.0 else _rate_per_sec()


## ПК не тянет запрошенный темп: измеренная скорость просела ниже 85% номинала.
func _overloaded() -> bool:
        return _honest_yps >= 0.0 and _honest_yps < 0.85 * _rate_per_sec() - 1e-12


## N36: измеренный темп шлюза -> сим-леты за стенную секунду. Порядок
## источников: (1) серверный real_ticks_s — измеренные тики/с за окно
## (дословная правда о том, что реально купил ползунок: не зависит от
## того, урезал ли шлюз stride ниже multiplier); (2) старая формула
## real_tps × multiplier — совместимость со старым шлюзом, честна,
## только пока stride == multiplier. Никакой клиентской физики (I-8):
## деление опубликованного числа на константу календаря — тот же
## отображенческий класс, что _rate_line().
func _honest_rate_of(d: Dictionary, tps_fallback: float, mult: float) -> float:
        var ticks_s := float(d.get("real_ticks_s", 0.0))
        if ticks_s > 0.0:
                return ticks_s / TICKS_PER_YEAR
        return float(d.get("real_tps", tps_fallback)) * mult / TICKS_PER_YEAR


func _rate_line() -> String:
        return "%.1f лет/с" % _honest_years_per_sec()


## Единое измерение честной скорости (владелец 2026-12-07): сколько сим-лет
## реально проходит за стенную секунду. Питается ЛЮБЫМИ снапшотами (космос
## и поверхность — часы сима глобальные), поэтому работает и в режиме 3D-
## участка, где space-снапшоты не приходят вовсе.
func _measure_honest_rate(tick: float) -> void:
        var now := float(Time.get_ticks_msec()) / 1000.0
        if _rate_last_wall > 0.0 and _rate_last_tick >= 0.0 and not paused:
                var dtw := now - _rate_last_wall
                var dtick := tick - _rate_last_tick
                # dtw up to 4 s (was 2.0): exactly when the PC cannot keep up
                # the snapshots arrive late and long gaps were silently
                # discarded — the overload warning then never fired
                # (owner 2026-12-08). The SERVER flag (real_tps vs requested)
                # is the primary detector; this local measure is the backup.
                if dtw > 0.01 and dtw < 4.0 and dtick > 0.0:
                        var yps := dtick / dtw / TICKS_PER_YEAR
                        _honest_yps = (
                                yps if _honest_yps < 0.0
                                else lerpf(_honest_yps, yps, 0.40)
                        )
        _rate_last_wall = now
        _rate_last_tick = tick


## Surface day/night animation gate (owner rule: OFF above 1.4 days/s —
## the strobe crosses a sol in under a second). The caps are RATE-based and
## honest: measured wall-rate, not the nominal formula (overload = slower
## sim = the strobe gate must open, not stay shut by a paper number).
## Root cause 2026-12-08 (owner report: day/night kept strobing at high
## warp): the old formula multiplied by 1440/TICKS_PER_YEAR — that is
## yps/365, the INVERSE of days/s — so the gate could not close below
## ~511 years/s, i.e. never. days/s = yps * 525600/1440 = yps * 365.
## 1.4 days/s ≈ the x100 nominal warp at 20 tps (owner 2026-12-05 rule).
func _surface_anim_on() -> bool:
        return _honest_years_per_sec() * TICKS_PER_YEAR / 1440.0 <= 1.4


## Orbit/trail/planet-motion gate (owner rule: OFF above 3.8 years/s for
## everything EXCEPT interstellar flights, which keep riding their path).
func _orbit_anim_on() -> bool:
        return _honest_years_per_sec() <= 3.8


## Sphere-cap drop (m) for a point d metres from the section centre: the
## landscape is bent onto the planet of radius_km, so distant terrain falls
## away below the tangent plane — the horizon becomes a LINE, not a mesh
## edge (owner 2026-12-05: no more a plate floating in the void).
func _curv_drop_m(d_m: float) -> float:
        var r_m := float(region.get("radius_km", 5544.0)) * 1000.0
        var inner := r_m * r_m - d_m * d_m
        if inner < 1.0:
                return r_m - 1.0
        return r_m - sqrt(inner)


# ===================== procedural textures =====================

func _make_glow_texture(size: int) -> ImageTexture:
        var img := Image.create(size, size, false, Image.FORMAT_RGBA8)
        var c := size / 2.0
        for y in size:
                for x in size:
                        var d := Vector2(x - c + 0.5, y - c + 0.5).length() / c
                        # Tight core with a short falloff — avoids the "dust cloud" halo.
                        var a: float = clampf(1.0 - d, 0.0, 1.0)
                        a = pow(a, 5.0)
                        # Keep a small bright center so stars remain readable.
                        if d < 0.08:
                                a = maxf(a, 0.95)
                        img.set_pixel(x, y, Color(1, 1, 1, a))
        return ImageTexture.create_from_image(img)


func _make_diamond_texture(size: int) -> ImageTexture:
        var img := Image.create(size, size, false, Image.FORMAT_RGBA8)
        var c := (size - 1) / 2.0
        for y in size:
                for x in size:
                        var d := absf(x - c) + absf(y - c)
                        if d <= c - 1.0:
                                img.set_pixel(x, y, Color(1, 1, 1, 1))
                        elif d <= c + 0.5:
                                img.set_pixel(x, y, Color(0.4, 0.9, 1.0, 1))
        return ImageTexture.create_from_image(img)


func _make_vignette() -> ImageTexture:
        var size := 256
        var img := Image.create(size, size, false, Image.FORMAT_RGBA8)
        var c := size / 2.0
        for y in size:
                for x in size:
                        var d := Vector2(x - c, y - c).length() / c
                        var a: float = clampf((d - 0.55) / 0.45, 0.0, 1.0) * 0.5
                        img.set_pixel(x, y, Color(0.01, 0.015, 0.04, a))
        return ImageTexture.create_from_image(img)


# ===================== scene =====================

func _build_scene() -> void:
        var world_env := WorldEnvironment.new()
        env = Environment.new()
        env.background_mode = Environment.BG_COLOR
        env.background_color = Color(0.02, 0.027, 0.05)
        env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
        env.ambient_light_color = Color(0.24, 0.28, 0.40)
        env.ambient_light_energy = 0.55
        world_env.environment = env
        add_child(world_env)

        sun = DirectionalLight3D.new()
        sun.shadow_enabled = true
        sun.light_energy = 0.9
        # Квадратные «облачные» тени днём (владелец 2026-12-07) — это acne
        # карты теней: 4000 м дистанции на 4096-карту давали тексель ~1 м,
        # и плоская поверхность самозатенялась квадратными блоками. Теперь:
        # рельеф НЕ отбрасывает тень (см. cast_shadow у мешей), тени остаются
        # только у машин/валунов, дистанция 900 м даёт тексель ~22 см.
        sun.directional_shadow_max_distance = 900.0
        sun.shadow_bias = 0.15
        sun.shadow_normal_bias = 3.0
        add_child(sun)

        cam = Camera3D.new()
        cam.fov = 60.0
        # The 3D section is a true-scale landscape in metres: from a 2 m
        # rover to a 100 km horizon, one near/far pair must cover it all.
        cam.near = 0.3
        # far is set per mode in _apply_clip(): a fixed 2e6 m far plane
        # together with a 160 km-wide terrain AABB made the compatibility
        # renderer drop the whole landscape when the camera came close
        # (the eye saw the sky's ground half instead of ground).
        cam.far = 8000.0
        add_child(cam)
        cam.make_current()

        space_root = Node3D.new()
        add_child(space_root)
        _build_starfield()
        _build_nebulae()
        system_root = Node3D.new()
        space_root.add_child(system_root)
        fleet_root = Node3D.new()
        space_root.add_child(fleet_root)
        lines_root = Node3D.new()
        space_root.add_child(lines_root)
        trails_mesh = MeshInstance3D.new()
        trails_mesh.mesh = ImmediateMesh.new()
        trails_mesh.material_override = _line_material()
        lines_root.add_child(trails_mesh)
        plans_mesh = MeshInstance3D.new()
        plans_mesh.mesh = ImmediateMesh.new()
        plans_mesh.material_override = _line_material()
        lines_root.add_child(plans_mesh)

        surface_root = Node3D.new()
        add_child(surface_root)
        # The section terrain: one smooth-shaded true-aspect mesh (metres).
        terrain_mesh = MeshInstance3D.new()
        # Рельеф не самозатеняется: hillshade/нормал-карта уже несут рельеф,
        # а самозатенение давало квадратные блоки-тени посреди дня.
        terrain_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        surface_root.add_child(terrain_mesh)
        # Horizon ring: coarse sim truth (mapgen.region_far_ring) continuing
        # the landscape to ~400 km, bent on the planet's curvature — the
        # owner 2026-12-05 remedy for the plate-in-the-void look.
        far_mesh = MeshInstance3D.new()
        far_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        surface_root.add_child(far_mesh)
        # Slope rocks: neutral boulders on the rocky/hilly subcells (no ore
        # semantics — owner 2026-12-08: rocks stay, ore markers do not).
        rock_mmi = MultiMeshInstance3D.new()
        surface_root.add_child(rock_mmi)
        base_marker = MeshInstance3D.new()
        var marker_mesh := CylinderMesh.new()
        marker_mesh.top_radius = 16.0
        marker_mesh.bottom_radius = 16.0
        marker_mesh.height = 1.2
        base_marker.mesh = marker_mesh
        var marker_mat := StandardMaterial3D.new()
        marker_mat.albedo_color = Color(0.30, 0.32, 0.36)
        marker_mat.metallic = 0.6
        marker_mat.roughness = 0.5
        base_marker.material_override = marker_mat
        surface_root.add_child(base_marker)
        # The landed von Neumann probe itself (hull + legs + mast + dish): the
        # owner wants to SEE the drone when the section contains the pad.
        drone_model = _mk_lander()
        surface_root.add_child(drone_model)
        # Harsh sun disc of airless bodies (ProceduralSky draws no disc over
        # the star panorama; a bright Sprite3D at the light direction does).
        sun_disc = Sprite3D.new()
        sun_disc.texture = tex_glow
        sun_disc.billboard = BaseMaterial3D.BILLBOARD_ENABLED
        sun_disc.shaded = false
        sun_disc.no_depth_test = false
        sun_disc.visible = false
        surface_root.add_child(sun_disc)
        unit_root = Node3D.new()
        surface_root.add_child(unit_root)
        wreck_root = Node3D.new()
        surface_root.add_child(wreck_root)
        surface_root.visible = false

        # Vignette: the frame is not a bare black void (req. 7.1).
        var v_layer := CanvasLayer.new()
        v_layer.layer = 1
        add_child(v_layer)
        var v_rect := TextureRect.new()
        v_rect.texture = _make_vignette()
        v_rect.stretch_mode = TextureRect.STRETCH_SCALE
        v_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
        v_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
        v_layer.add_child(v_rect)

        _set_camera(30.0, Vector3.ZERO, false)


func _build_starfield() -> void:
        var mmi := MultiMeshInstance3D.new()
        var mm := MultiMesh.new()
        mm.transform_format = MultiMesh.TRANSFORM_3D
        mm.use_colors = true
        var quad := QuadMesh.new()
        quad.size = Vector2(0.4, 0.4)
        mm.mesh = quad
        var n := 1500
        mm.instance_count = n
        var rng := RandomNumberGenerator.new()
        rng.seed = 20261201
        for i in n:
                var dir := Vector3(
                        rng.randf_range(-1, 1), rng.randf_range(-1, 1), rng.randf_range(-1, 1)
                ).normalized()
                mm.set_instance_transform(i, Transform3D(Basis(), dir * rng.randf_range(260.0, 380.0)))
                var shade := rng.randf_range(0.35, 0.85)
                var tint := Color(1, 1, 1)
                var pick := rng.randf()
                if pick < 0.12:
                        tint = Color(0.75, 0.83, 1.0)
                elif pick < 0.2:
                        tint = Color(1.0, 0.85, 0.7)
                mm.set_instance_color(i, Color(tint.r * shade, tint.g * shade, tint.b * shade, 1))
        var mat := StandardMaterial3D.new()
        mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        mat.vertex_color_use_as_albedo = true
        mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
        mat.billboard_keep_scale = true
        mmi.multimesh = mm
        mmi.material_override = mat
        space_root.add_child(mmi)


func _build_nebulae() -> void:
        # Two faint far-away glows so the scene does not look empty (req. 7.1).
        for spec in [[Vector3(-70, 6, -55), Color(0.16, 0.28, 0.55), 28.0],
                        [Vector3(75, -10, -30), Color(0.42, 0.16, 0.38), 20.0]]:
                var sp := Sprite3D.new()
                sp.texture = tex_glow
                sp.position = spec[0]
                sp.modulate = Color(spec[1].r, spec[1].g, spec[1].b, 0.06)
                sp.no_depth_test = true
                sp.pixel_size = float(spec[2]) / 128.0
                space_root.add_child(sp)


func _line_material() -> StandardMaterial3D:
        var mat := StandardMaterial3D.new()
        mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
        mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
        mat.vertex_color_use_as_albedo = true
        mat.no_depth_test = true
        return mat


func _panel_style() -> StyleBoxFlat:
        var s := StyleBoxFlat.new()
        # 0.94: the chart must not read through the HUD panels (owner's
        # "layers mixing" screenshot), but a hint of translucency stays.
        s.bg_color = Color(0.045, 0.06, 0.105, 0.94)
        s.set_corner_radius_all(8)
        s.set_content_margin_all(10)
        s.border_color = Color(0.30, 0.40, 0.60, 0.35)
        s.set_border_width_all(1)
        return s


# ===================== HUD =====================

func _build_hud() -> void:
        hud_root = CanvasLayer.new()
        hud_root.layer = 10
        add_child(hud_root)

        hud_top = HBoxContainer.new()
        hud_top.position = Vector2(12, 8)
        hud_top.add_theme_constant_override("separation", 10)
        hud_root.add_child(hud_top)

        hud_time = Label.new()
        hud_time.add_theme_font_size_override("font_size", 22)
        hud_time.add_theme_color_override("font_color", COL_TEXT)
        hud_time.text = "старт…"
        hud_top.add_child(hud_time)

        slider_label = Label.new()
        slider_label.add_theme_font_size_override("font_size", 12)
        slider_label.add_theme_color_override("font_color", COL_SEC)
        slider_label.text = ""
        hud_top.add_child(slider_label)

        speed_slider = HSlider.new()
        speed_slider.min_value = 0.0
        speed_slider.max_value = 11.0
        speed_slider.step = 1.0
        speed_slider.value = 2.0
        speed_slider.custom_minimum_size = Vector2(190, 20)
        speed_slider.value_changed.connect(_on_slider)
        # N36: отправка финального T — по отпусканию (мгновенный отклик сима
        # после драга, промежуточные — таймером в _slider_send_flush).
        speed_slider.drag_ended.connect(_on_slider_drag_ended)
        hud_top.add_child(speed_slider)

        hud_warp = Label.new()
        hud_warp.add_theme_font_size_override("font_size", 12)
        hud_warp.add_theme_color_override("font_color", Color(1.0, 0.62, 0.35))
        hud_warp.text = ""
        hud_top.add_child(hud_warp)

        btn_pause = _mk_button("Пауза", _on_pause_btn)
        hud_top.add_child(btn_pause)
        btn_nav = _mk_button("Система", _on_nav_btn)
        hud_top.add_child(btn_nav)
        btn_map = _mk_button("Карта", _on_map_btn)
        btn_map.visible = false
        hud_top.add_child(btn_map)
        btn_map3d = _mk_button("3D", _on_map3d_btn)
        btn_map3d.visible = false
        hud_top.add_child(btn_map3d)
        btn_open_region = _mk_button("Открыть участок", _on_open_region_btn)
        btn_open_region.visible = false
        hud_top.add_child(btn_open_region)
        # Owner 2026-12-05: "reach the drone/rover section automatically" — quick
        # jump buttons + clickable machine markers on the chart.
        btn_goto_drone = _mk_button("К дрону", _on_goto_drone)
        btn_goto_drone.visible = false
        hud_top.add_child(btn_goto_drone)
        btn_goto_rover = _mk_button("К роверу", _on_goto_rover)
        btn_goto_rover.visible = false
        hud_top.add_child(btn_goto_rover)
        # Меню-сводка (владелец 2026-12-06): вместо 3D — сводка полётов + древо.
        btn_summary = _mk_button("Сводка", _on_summary_btn)
        hud_top.add_child(btn_summary)
        # The chart needs an explicit way back to the system view (ESC works
        # too, but a visible button is discoverable).
        btn_map_back = _mk_button("← В систему", _on_map_back_btn)
        btn_map_back.visible = false
        hud_top.add_child(btn_map_back)
        btn_collapse = _mk_button("Свернуть", _on_collapse_btn)
        hud_top.add_child(btn_collapse)
        btn_fly = _mk_button("Перелёт", _on_fly_btn)
        btn_fly.visible = false
        hud_top.add_child(btn_fly)

        drone_msg = Label.new()
        drone_msg.add_theme_font_size_override("font_size", 12)
        drone_msg.add_theme_color_override("font_color", Color(1.0, 0.62, 0.35))
        drone_msg.text = ""
        hud_top.add_child(drone_msg)

        fly_dialog = AcceptDialog.new()
        fly_dialog.title = "Перелёт дрона"
        fly_dialog.ok_button_text = "Пуск"
        fly_dialog.confirmed.connect(_on_fly_launch)
        var fv := VBoxContainer.new()
        fv.add_theme_constant_override("separation", 6)
        fv.custom_minimum_size = Vector2(360, 90)
        fly_dialog.add_child(fv)
        _mk_label(fv, "Дрон:", 13, COL_TEXT)
        fly_drone_opt = OptionButton.new()
        fly_drone_opt.item_selected.connect(_on_fly_drone_picked)
        fv.add_child(fly_drone_opt)
        _mk_label(fv, "Куда (та же система, по баку дрона):", 13, COL_TEXT)
        fly_target_opt = OptionButton.new()
        fv.add_child(fly_target_opt)
        hud_root.add_child(fly_dialog)

        hud_box = PanelContainer.new()
        hud_box.position = Vector2(12, 46)
        hud_box.size = Vector2(330, 300)
        hud_box.add_theme_stylebox_override("panel", _panel_style())
        hud_root.add_child(hud_box)
        var lv := VBoxContainer.new()
        lv.add_theme_constant_override("separation", 3)
        hud_box.add_child(lv)
        hud_status = _mk_label(lv, "", 13, COL_TEXT)
        hud_info = _mk_label(lv, "", 12, COL_SEC)
        hud_info.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
        hud_info.custom_minimum_size = Vector2(300, 0)

        fleet_box = PanelContainer.new()
        fleet_box.anchor_left = 1.0
        fleet_box.anchor_right = 1.0
        fleet_box.anchor_top = 0.0
        fleet_box.anchor_bottom = 1.0
        fleet_box.offset_left = -332
        fleet_box.offset_right = -12
        fleet_box.offset_top = 46
        fleet_box.offset_bottom = -12
        fleet_box.add_theme_stylebox_override("panel", _panel_style())
        hud_root.add_child(fleet_box)
        var fbox := VBoxContainer.new()
        fbox.add_theme_constant_override("separation", 4)
        fleet_box.add_child(fbox)
        _mk_label(fbox, "ФЛОТ", 13, COL_TEXT)
        var scroll := ScrollContainer.new()
        scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        scroll.custom_minimum_size = Vector2(300, 0)
        fbox.add_child(scroll)
        fleet_rows = VBoxContainer.new()
        fleet_rows.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        fleet_rows.add_theme_constant_override("separation", 2)
        scroll.add_child(fleet_rows)

        # N24: the blueprint overlay (center, above the HUD, under the
        # summary). Built once; content re-renders per snapshot.
        # N25 (owner 2026-12-18): the card moved to its OWN canvas layer
        # ABOVE the summary (20) -- the owner demanded the blueprint
        # button inside the mission summary, so the card must overlay
        # the summary screen too, not only the HUD (layer 10).
        blueprint_layer = CanvasLayer.new()
        blueprint_layer.layer = 25
        add_child(blueprint_layer)
        blueprint_panel = PanelContainer.new()
        # N39-A: 0.30..0.70 (40% of the window) cannot host the card's
        # honest minima any more (the 3D pane floor 320 + the menu lane
        # 268 + separation): the content minimum grew the panel past its
        # anchor rect (the measured 808-1027 px). The card takes the
        # CENTER 52% now -- the 3D model keeps a real render width, the
        # stage menu keeps its column, and the panel respects its rect.
        blueprint_panel.anchor_left = 0.24
        blueprint_panel.anchor_right = 0.76
        blueprint_panel.anchor_top = 0.05
        blueprint_panel.anchor_bottom = 0.92
        blueprint_panel.add_theme_stylebox_override("panel", _chat_style(
                Color(0.055, 0.062, 0.10, 0.985),
                Color(0.34, 0.42, 0.62, 0.5), 14, 12))
        blueprint_panel.visible = false
        blueprint_layer.add_child(blueprint_panel)
        var bp_v := VBoxContainer.new()
        bp_v.add_theme_constant_override("separation", 6)
        blueprint_panel.add_child(bp_v)
        var bp_head := HBoxContainer.new()
        bp_head.add_theme_constant_override("separation", 8)
        bp_v.add_child(bp_head)
        blueprint_head_l = Label.new()
        blueprint_head_l.add_theme_font_size_override("font_size", 15)
        blueprint_head_l.add_theme_color_override("font_color", COL_TEXT)
        blueprint_head_l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        bp_head.add_child(blueprint_head_l)
        var bp_close := _mk_button("X", _on_blueprint_close)
        bp_close.add_theme_font_size_override("font_size", 13)
        bp_head.add_child(bp_close)
        # --- N25/N26-A: the 3D model of the stack (top half of the card) ---
        # A SubViewport scene assembled bottom-up from the `blueprint`
        # block by the ISOLATED viewer scene (blueprint_viewer.tscn):
        # cylinders by mass share, interstage collars, engine bells by
        # engines_n, the tank fill by propellant share, the bus with panel
        # wings / the HGA dish / rovers / reactor blocks. The right column
        # is the per-stage MENU: every stage's numbers plus a hide-toggle
        # that makes its meshes translucent (ordered like the stack: bus
        # on top, launch stage at the bottom) -- no 3D billboards.
        _mk_label(bp_v,
                "3D-МОДЕЛЬ СТЕКА (собрана из телеметрии blueprint)",
                12, COL_SEC)
        var bp_3d_h := HBoxContainer.new()
        bp_3d_h.add_theme_constant_override("separation", 6)
        # Top HALF of the card (owner's layout): the 3D view and the 2D
        # schema both EXPAND with equal stretch, so the model takes the
        # upper half and the engineering schema scrolls below.
        bp_3d_h.size_flags_vertical = Control.SIZE_EXPAND_FILL
        bp_3d_h.size_flags_stretch_ratio = 1.1
        bp_v.add_child(bp_3d_h)
        var bp_3d_holder := PanelContainer.new()
        bp_3d_holder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        # N39-A (owner bug: «перестал отображаться 3D-чертёж ступени»):
        # the stage-menu labels (long Russian telemetry lines) used to
        # push the ScrollContainer's minimum width to ~770-990 px, the
        # HBox then gave this holder 8 px and the 3D SubViewport
        # collapsed to 2x242 -- the model "stopped displaying" while
        # every child count stayed green. FLOORS on both levels now:
        # the 3D pane can never be squeezed below 320 px again.
        bp_3d_holder.custom_minimum_size = Vector2(320, 250)
        bp_3d_holder.add_theme_stylebox_override("panel", _chat_style(
                Color(0.02, 0.025, 0.045, 1.0),
                Color(0.26, 0.32, 0.48, 0.4), 10, 4))
        bp_3d_h.add_child(bp_3d_holder)
        blueprint_3d_c = SubViewportContainer.new()
        blueprint_3d_c.stretch = true
        blueprint_3d_c.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        blueprint_3d_c.size_flags_vertical = Control.SIZE_EXPAND_FILL
        # N39-A: the container's own floor (the pin asserts >= 300).
        blueprint_3d_c.custom_minimum_size = Vector2(300, 240)
        bp_3d_holder.add_child(blueprint_3d_c)
        blueprint_3d_vp = SubViewport.new()
        # N26-A (owner bug: «чертёж посреди солнца»): OWN World3D. With
        # the default false the SubViewport SHARED the main viewport's
        # World3D/RenderingServer scenario -- the stack's geometry was
        # visible from the main world at the origin and survived the card
        # close (closing only hid the panel, the meshes stayed in the
        # shared scenario). An owned world confines the blueprint geometry
        # to THIS viewport alone; the main scene cannot bleed in either.
        blueprint_3d_vp.own_world_3d = true
        # The own Environment (dark background) lives in the viewer's
        # camera, so the viewport itself is opaque now.
        blueprint_3d_vp.transparent_bg = false
        # Born hidden -> DISABLED: no frames burned on a hidden target
        # (the owner's machine has no GPU); UPDATE_ALWAYS on open.
        blueprint_3d_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
        blueprint_3d_c.add_child(blueprint_3d_vp)
        # The self-sufficient viewer scene: camera + key/fill light +
        # grid floor + dark Environment live INSIDE (it also loads
        # standalone, without main.tscn); the host keeps only the
        # open/close/render hooks.
        blueprint_viewer = load("res://blueprint_viewer.tscn").instantiate()
        blueprint_3d_vp.add_child(blueprint_viewer)
        blueprint_3d_root = blueprint_viewer.stack_root
        # --- N26-A: the per-stage menu column (owner: «должна быть меню,
        # где расписано про каждую ступень; кнопка скрыть, чтобы ступень
        # стала полупрозрачной») — replaces the old plain callout column. ---
        var bp_menu_col := VBoxContainer.new()
        bp_menu_col.add_theme_constant_override("separation", 3)
        # N39-A: the menu column is a COLUMN -- it may never stretch past
        # its own 268-300 px lane (the rows autowrap inside, see
        # _render_bp_stage_menu); without the bound the long telemetry
        # lines re-inflate it and eat the 3D pane again.
        bp_menu_col.custom_minimum_size = Vector2(268, 0)
        bp_3d_h.add_child(bp_menu_col)
        # N27-A: the toggle glyph is a DRAWN eye icon now (see _eye_icon),
        # so the header names it in words, not in glyphs a fallback font
        # may not carry.
        _mk_wrap_label(bp_menu_col, "МЕНЮ СТУПЕНЕЙ · глазик = скрыть ступень",
                11, COL_SEC)
        var bp_menu_scroll := ScrollContainer.new()
        bp_menu_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        bp_menu_scroll.custom_minimum_size = Vector2(268, 0)
        bp_menu_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
        bp_menu_col.add_child(bp_menu_scroll)
        blueprint_3d_notes_v = VBoxContainer.new()
        blueprint_3d_notes_v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        blueprint_3d_notes_v.add_theme_constant_override("separation", 4)
        bp_menu_scroll.add_child(blueprint_3d_notes_v)
        # --- the N24 2D engineering schema (bottom half, unchanged) ---
        _mk_label(bp_v, "СТЕК СТУПЕНЕЙ (снизу вверх — как реальный носитель)", 12, COL_SEC)
        var bp_scroll := ScrollContainer.new()
        bp_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        bp_scroll.size_flags_stretch_ratio = 1.0
        bp_v.add_child(bp_scroll)
        blueprint_stack_v = VBoxContainer.new()
        blueprint_stack_v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        blueprint_stack_v.add_theme_constant_override("separation", 4)
        bp_scroll.add_child(blueprint_stack_v)
        _mk_label(bp_v, "БОРТ (шина/энергетика/телем/роверы)", 12, COL_SEC)
        blueprint_bus_v = VBoxContainer.new()
        blueprint_bus_v.add_theme_constant_override("separation", 2)
        bp_v.add_child(blueprint_bus_v)
        blueprint_totals_l = _mk_label(bp_v, "", 12, COL_TEXT)
        blueprint_totals_l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART

        hud_hint = Label.new()
        hud_hint.add_theme_font_size_override("font_size", 12)
        hud_hint.add_theme_color_override("font_color", COL_SEC)
        hud_hint.anchor_left = 0.0
        hud_hint.anchor_top = 1.0
        hud_hint.anchor_right = 0.0
        hud_hint.anchor_bottom = 1.0
        hud_hint.offset_left = 12
        hud_hint.offset_top = -24
        hud_hint.offset_right = 1200
        hud_hint.offset_bottom = -6
        hud_hint.text = (
                "ЛКМ: выбрать · повторный клик по планете: карта | колесо: зум"
                + " | ПКМ: вращать | СКМ/WASD: двигать | Space/Shift: вверх/вниз | Q/E: поворот | Esc: назад"
        )
        hud_root.add_child(hud_hint)

        get_viewport().size_changed.connect(_on_viewport_size_changed)
        _on_viewport_size_changed()


func _mk_button(text: String, cb: Callable) -> Button:
        var b := Button.new()
        b.text = text
        b.add_theme_font_size_override("font_size", 13)
        b.pressed.connect(cb)
        return b


func _mk_label(parent: Control, text: String, size_px: int, col: Color) -> Label:
        var l := Label.new()
        l.text = text
        l.add_theme_font_size_override("font_size", size_px)
        l.add_theme_color_override("font_color", col)
        parent.add_child(l)
        return l


## N39-A: the stage-menu line label -- AUTOWRAP + horizontal EXPAND. The
## menu column's ScrollContainer runs with horizontal_scroll_mode
## DISABLED, so its minimum width is the CONTENT's minimum width: a
## plain Label reports its whole single-line width and the long Russian
## telemetry lines pushed the column to ~770-990 px, collapsing the 3D
## SubViewport to 2 px (the owner's «перестал отображаться 3D-чертёж»).
## AUTOWRAP_WORD_SMART makes the label's minimum width the longest
## unbreakable WORD instead of the whole line, so the column keeps its
## 268-300 px lane and the rows wrap inside it.
func _mk_wrap_label(parent: Control, text: String, size_px: int,
                col: Color) -> Label:
        var l := _mk_label(parent, text, size_px, col)
        l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
        l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        return l


## Keeps the HUD anchored to the real window size (fullscreen / resize).
func _on_viewport_size_changed() -> void:
        # The info/fleet panels use anchors and follow the window automatically;
        # the map title and hint are absolutely positioned, so move them here.
        if map_title != null:
                map_title.position = Vector2(MAP_ORIGIN.x, 34)
        if map_hint != null:
                map_hint.position = Vector2(MAP_ORIGIN.x, 0.0)  # _layout_map places it
        _layout_map()


func _on_slider(value: float) -> void:
        var m: float = pow(10.0, value)
        # N36: подпись — ОПТИМИСТИЧНО (мгновенный отклик ползунка), отправка
        # — отложенная (_slider_send_flush): не чаще 4/с во время драга,
        # финальное значение — по отпусканию (drag_ended) или через таймер.
        slider_label.text = "×%s · %s" % [_fmt_mult(m), _rate_line()]
        _slider_pending = m


## N36: дренаж отложенной команды ползунка. Пока идёт драг, значения
## копятся; отправляется самое свежее не чаще SLIDER_SEND_EVERY_S
## (промежуточные позиции никому не нужны — сим применяет только
## последнее). Отпускание ползунка (drag_ended) флашит сразу — сим
## стартует с финального T без лишнего окна ожидания.
func _slider_send_flush(delta: float) -> void:
        if _slider_pending < 0.0:
                return
        _slider_flush_clock += delta
        if _slider_flush_now or _slider_flush_clock >= SLIDER_SEND_EVERY_S:
                _send({"type": "set_time_scale", "multiplier": _slider_pending})
                _slider_pending = -1.0
                _slider_flush_clock = 0.0
                _slider_flush_now = false


func _on_slider_drag_ended(_changed: bool) -> void:
        # N36: палец убран — финальный T уходит сразу, не ждя окна.
        if _slider_pending >= 0.0:
                _slider_flush_now = true


func _sync_slider_from_server(m: float) -> void:
        if _slider_synced:
                return
        _slider_synced = true
        speed_slider.value_changed.disconnect(_on_slider)
        var v := log(m) / log(10.0)
        speed_slider.value = clampf(v, 0.0, 11.0)
        speed_slider.value_changed.connect(_on_slider)
        slider_label.text = "×%s" % _fmt_mult(m)


func _on_pause_btn() -> void:
        _send({"type": "resume" if paused else "pause"})


func _on_nav_btn() -> void:
        if mode != "space":
                return
        _switch_level("galaxy" if view_level == "system" else "system")


func _on_map_btn() -> void:
        if selected_planet != "":
                _send({"type": "view_planet", "planet_id": selected_planet})


func _on_map3d_btn() -> void:
        # In the 3D section this button returns to the whole-planet chart.
        if mode == "surface":
                _switch_mode("planet_map")


func _on_map_back_btn() -> void:
        # Leave the whole-planet chart back to the system view. The gateway
        # answers with a space snapshot, which switches the client mode.
        if mode == "planet_map":
                _send({"type": "view_planet", "planet_id": null})


func _on_collapse_btn() -> void:
        panels_collapsed = not panels_collapsed
        hud_box.visible = not panels_collapsed
        fleet_box.visible = not panels_collapsed
        btn_collapse.text = "Развернуть" if panels_collapsed else "Свернуть"


# ===================== websocket =====================

func _connect_ws() -> void:
        peer = WebSocketPeer.new()
        # The world_info packet carries the survey chart (~1-3 MB base64) and
        # region_info the 3D section: far beyond the default 64 KB inbound
        # buffer, which silently dropped the packet and left the viewer
        # without a map (bug 2026-12-04).
        peer.set_inbound_buffer_size(16 * 1024 * 1024)
        peer.set_outbound_buffer_size(4 * 1024 * 1024)
        if peer.connect_to_url(ws_url) != OK:
                hud_time.text = "нет шлюза — запустите start_von.bat"


## N31-A (ночь 31): видимая строка-отказ/уведомление от шлюза или о
## сокете. Держится 6 с (периодические hud_status-обновления её не
## перетирают, пока горит срок) — LESSONS §8 «интерфейс говорит».
func _gateway_notice(text: String) -> void:
        hud_status.text = text
        _gw_notice_until = Time.get_ticks_msec() + 6000


func _send(cmd: Dictionary) -> bool:
        # N31-A: молчаливое проглатывание команд при мёртвом сокете —
        # зарегистрированный дефект (C1-3): кнопки говорили «отправлено»,
        # команды не уходили. Теперь честно: сокет закрыт — владелец видит.
        if peer != null and peer.get_ready_state() == WebSocketPeer.STATE_OPEN:
                peer.send_text(JSON.stringify(cmd))
                return true
        _gateway_notice("нет соединения с шлюзом — команда «%s» не ушла"
                % str(cmd.get("type", "?")))
        return false


func _on_message(data: Variant) -> void:
        if data == null or not data is Dictionary:
                return
        # N31-A: контроль дрейфа протокола (C2-10): шлюз штампует каждую
        # посылку версией; несовместимая версия — видимое предупреждение,
        # разбор продолжается (аддитивно, без блокировки).
        var pv := int(data.get("protocol_version", 0))
        # B-5 (protocol v4, cycle 6 2026-12-37): the substances rotation is
        # additive (old payloads stay valid), the expected version moved
        # with the kernel in the SAME commit (LESSONS §7 -- mirrors never
        # drift). An older gateway still parses: the warning is visible,
        # the reading continues.
        const EXPECTED_PROTOCOL := 4
        if pv != 0 and pv != EXPECTED_PROTOCOL:
                _gateway_notice("версия протокола шлюза %d ≠ ожидаемой %d — возможны несовместимости" % [pv, EXPECTED_PROTOCOL])
        match data.get("type", ""):
                "universe_info":
                        _on_universe_info(data)
                "space_snapshot":
                        # Меню-сводка: смены режима рендера отложены до закрытия.
                        if not summary_open:
                                _switch_mode("space")
                        _on_space_snapshot(data)
                "world_info":
                        # Owner flow (2026-12-04): a planet click opens its FULL true-scale
                        # map first; the 3D section is chosen from that map by a click.
                        if not summary_open:
                                _switch_mode("planet_map")
                        _on_world_info(data)
                "region_info":
                        if not summary_open:
                                _switch_mode("surface")
                        _on_region_info(data)
                "snapshot":
                        # Snapshots feed BOTH planet-map markers and the 3D section.
                        if mode == "space" and not summary_open:
                                _switch_mode("surface")
                        _on_snapshot(data)
                "lineage_info":
                        _on_lineage_info(data)
                "sim_event":
                        _on_sim_event(data)
                "drone_cmd_result":
                        _drone_notice("Перелёт дрона: %s" % ("принято" if bool(data.get("ok")) else "отказано — проверьте бак и окно"))
                "ai_prompt":
                        # §58.9: the fresh paste-ready package (prompt +
                        # observation); it goes to the OS clipboard.
                        _on_ai_prompt_msg(data)
                "error":
                        # N31-A: отказ шлюза обязан доходить до владельца ТЕКСТОМ в
                        # интерфейсе (LESSONS §8) — push_warning виден только в
                        # консоли отладки (зарегистрированный дефект C1-2).
                        _gateway_notice("ШЛЮЗ ОТКАЗАЛ: %s"
                                % str(data.get("detail", str(data))))
                        push_warning("gateway error: %s" % [str(data)])


func _switch_mode(new_mode: String) -> void:
        if new_mode == mode:
                return
        mode = new_mode
        space_root.visible = mode == "space"
        overlay.visible = mode == "space"
        # DRONE-F: transit markers belong to the space view only.
        for uid in drones:
                drones[uid]["sprite"].visible = mode == "space"
        _apply_surface_layout()
        _apply_env()
        btn_map3d.visible = mode == "surface"
        btn_map3d.text = "Карта"
        btn_fly.visible = mode == "surface"
        btn_open_region.visible = mode == "planet_map" and selected_region.x >= 0
        if mode == "planet_map":
                # A section may have been opened before: the button must be
                # clickable again for the next choice (bug 2026-12-04: it
                # stayed disabled/grey after the first "Загрузка участка...").
                btn_open_region.disabled = false
                btn_open_region.text = "Открыть участок (%d°, %d°)" % [
                        selected_region.x, selected_region.y,
                ]
        btn_map_back.visible = mode == "planet_map"
        btn_goto_drone.visible = mode == "planet_map" or mode == "surface"
        btn_goto_rover.visible = (mode == "planet_map" or mode == "surface") and _last_units.size() > 0
        btn_map.visible = mode == "space" and selected_planet != ""
        if mode == "space":
                sun.light_energy = 0.9
        elif mode == "planet_map":
                _set_camera(_surface_camera_distance(), Vector3.ZERO, false)
        elif mode == "surface":
                # The 3D section frames itself when the patch arrives.
                _set_camera(_surface_camera_distance(), Vector3.ZERO, false)


## Sky, fog and light for the current mode: space keeps its dark void, the
## 3D section gets an honest sky: bodies with a retained atmosphere
## (mapgen atmosphere_for: v_esc vs v_rms(N2), documented class-C) paint a
## coloured sky with horizon haze; airless bodies get black sky with stars
## and a crisp terrain silhouette (owner 2026-12-05). EVERY body gets a
## horizon: the far terrain ring + planet curvature.
func _apply_env() -> void:
        if env == null:
                return
        if mode != "surface":
                env.background_mode = Environment.BG_COLOR
                env.background_color = Color(0.02, 0.027, 0.05)
                env.fog_enabled = false
                env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
                env.ambient_light_color = Color(0.24, 0.28, 0.40)
                env.ambient_light_energy = 0.55
                if sun_disc != null:
                        sun_disc.visible = false
                return
        var atmosphere := str(region.get("atmosphere", ""))
        var landscape := str(region.get("landscape", "rocky"))
        var palette := _landscape_palette(landscape)
        var top: Color = palette[0]
        var horizon: Color = palette[1]
        # N27-B (TZ-UNIVERSE-REALISM §7 registry row 7): a body that
        # publishes its own survey palette paints its OWN sky gradient;
        # the per-landscape mirror below stays the legacy fallback (the
        # no-palette branch keeps its byte-identical behaviour).
        var own_sky := _body_sky_pair(region)
        if own_sky.size() == 2:
                top = own_sky[0]
                horizon = own_sky[1]
        if atmosphere == "":
                # Airless body: honest black sky with stars, sharp terrain
                # silhouette, no haze. The horizon itself comes from the far
                # ring + curvature, not from fog.
                var sky := Sky.new()
                var pan := PanoramaSkyMaterial.new()
                pan.panorama = _make_star_panorama()
                sky.sky_material = pan
                env.background_mode = Environment.BG_SKY
                env.sky = sky
                env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
                env.ambient_light_color = Color(0.10, 0.11, 0.15)
                env.ambient_light_energy = 0.55
                env.fog_enabled = false
                if sun_disc != null:
                        sun_disc.visible = true
                return
        if sun_disc != null:
                sun_disc.visible = false
        # Thin atmosphere mutes the palette toward the space-dark zenith;
        # thick keeps the full scattering look.
        if atmosphere == "thin":
                top = top.lerp(Color(0.02, 0.03, 0.06), 0.55)
                horizon = horizon.lerp(Color(0.16, 0.18, 0.22), 0.40)
        var sky := Sky.new()
        var sm := ProceduralSkyMaterial.new()
        sm.sky_top_color = top
        sm.sky_horizon_color = horizon
        sm.ground_bottom_color = horizon.darkened(0.85)
        sm.ground_horizon_color = horizon.darkened(0.65)
        # A real sun is ~0.5 deg across; the old 30 deg glow filled the whole
        # sky at sunset and washed the terrain white (owner 2026-12-05).
        sm.sun_angle_max = 1.5
        sm.sun_curve = 0.12
        sky.sky_material = sm
        sky_mat = sm
        env.background_mode = Environment.BG_SKY
        env.sky = sky
        env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
        env.ambient_light_color = horizon.lerp(top, 0.5)
        env.ambient_light_energy = 0.5
        # Haze: gentle — the terrain must keep its relief; only the far ring
        # melts into the horizon colour. Density scales with the atmosphere:
        # thick veils the ~400 km ring almost fully, thin keeps it readable.
        env.fog_enabled = true
        env.fog_light_color = horizon
        env.fog_light_energy = 1.0
        env.fog_density = 1.0 / 190000.0 if atmosphere == "thick" else 1.0 / 420000.0
        env.fog_sky_affect = 0.1
        _update_sky_flux(last_sun_flux, 0.0)


## Live day/night sky (owner 2026-12-05: "с заходом солнца всё белеет").
## The old sky was a fixed sunset palette: at night the horizon stayed bright
## orange and the ambient light kept the terrain washed out. Now the sky,
## ambient and fog follow the sim's sun flux: dark blue night, orange dusk,
## the landscape's own day colours at noon.
func _update_sky_flux(flux: float, _ang: float) -> void:
        if env == null or mode != "surface":
                return
        var atmosphere := str(region.get("atmosphere", ""))
        var landscape := str(region.get("landscape", "rocky"))
        var palette := _landscape_palette(landscape)
        if atmosphere == "":
                # Airless: no scattering sky; the panorama is already black.
                # Keep a cool starlight fill and hide the sun disc below the
                # horizon (the disc is a billboard, not the sky's sun).
                if sun_disc != null:
                        sun_disc.visible = flux >= 0.05
                env.ambient_light_color = Color(0.10, 0.11, 0.15)
                env.ambient_light_energy = lerpf(0.50, 0.55, clampf(flux / 0.5, 0.0, 1.0))
                # 3D-правка (владелец 2026-12-07): без атмосферы свет тьмы не
                # размывает рельеф -- солнце доминирует днём, контраст даёт
                # нормал-карту и холмшейд.
                sun.light_energy = lerpf(0.05, 1.55, clampf(flux / 0.65, 0.0, 1.0))
                sun.light_color = Color(1.0, 0.97, 0.92)
                return
        if sky_mat == null:
                return
        var top: Color = palette[0]
        var horizon: Color = palette[1]
        # N27-B: the same body-palette override as _apply_env -- the live
        # day/night repaint must follow the VIEWED body's published stops,
        # not the per-landscape mirror.
        var own_sky := _body_sky_pair(region)
        if own_sky.size() == 2:
                top = own_sky[0]
                horizon = own_sky[1]
        if atmosphere == "thin":
                top = top.lerp(Color(0.02, 0.03, 0.06), 0.55)
                horizon = horizon.lerp(Color(0.16, 0.18, 0.22), 0.40)
        var day := clampf(flux / 0.65, 0.0, 1.0)
        var night_top := Color(0.006, 0.008, 0.016)
        var night_hor := Color(0.020, 0.028, 0.050)
        top = night_top.lerp(top, day)
        horizon = night_hor.lerp(horizon, day)
        # Dusk glow peaks near flux 0.18 (sun at the horizon).
        var dusk := clampf(1.0 - absf(flux - 0.18) / 0.22, 0.0, 1.0)
        var dusk_col := Color(0.95, 0.42, 0.14)
        if landscape == "icy":
                dusk_col = Color(0.65, 0.55, 0.48)
        elif landscape == "hot":
                dusk_col = Color(1.0, 0.35, 0.10)
        horizon = horizon.lerp(dusk_col, 0.55 * dusk)
        top = top.lerp(Color(0.10, 0.10, 0.16), 0.35 * dusk)
        sky_mat.sky_top_color = top
        sky_mat.sky_horizon_color = horizon
        # The sky's ground half must be DARK: it is what shows beyond the
        # terrain edge, and the old bright horizon colour there read as a
        # white band at sunset (owner 2026-12-05).
        sky_mat.ground_bottom_color = horizon.darkened(0.85)
        sky_mat.ground_horizon_color = horizon.darkened(0.65)
        env.ambient_light_color = horizon.lerp(top, 0.5)
        # 3D-правка (владелец 2026-12-07): амбиент приглушён -- контраст
        # рельефа должен давать СВЕТ, а не плоская заливка (прежние 0.50-0.55
        # вместе с 0.9-кратным солнцем делали склоны неотличимыми).
        env.ambient_light_energy = lerpf(0.40, 0.30, day)
        env.fog_light_color = horizon
        env.fog_light_energy = lerpf(0.55, 1.0, day)
        # Солнце: днём сильное (1.45), в сумерках тёплое и слабое, ночью
        # почти нулевое -- читаемость ночи держит амбиент, не солнце.
        sun.light_energy = lerpf(0.06, 1.45, day)
        sun.light_color = Color(1.0, 0.84, 0.66).lerp(Color(1.0, 0.97, 0.92), day)


## The sun disc position/scale of airless bodies: a bright billboard at the
## light direction (ProceduralSky can't draw a sun over the star panorama).
func _update_sun_disc() -> void:
        if sun_disc == null or not sun_disc.visible or mode != "surface":
                return
        # DirectionalLight3D shines along its -Z; the sun sits along +Z.
        var to_sun: Vector3 = sun.global_transform.basis.z.normalized()
        var dist := 360000.0
        sun_disc.position = cam_target + to_sun * dist
        # ~1.5 deg across: world size = dist * tan(0.75 deg), glow tex is 128 px.
        sun_disc.pixel_size = (dist * 0.0131) / 128.0
        sun_disc.modulate = Color(1.0, 0.95, 0.86, 1.0)


## Deterministic star panorama of airless bodies (black + stars; cached).
func _make_star_panorama() -> ImageTexture:
        if star_panorama != null:
                return star_panorama
        var w := 1024
        var h := 512
        var img := Image.create(w, h, false, Image.FORMAT_RGB8)
        img.fill(Color(0.003, 0.004, 0.008))
        # Below-horizon half: barely-visible dark ground tone (the terrain
        # covers it; only the limb gap can expose it).
        for py in range(h / 2, h):
                for px in range(w):
                        img.set_pixel(px, py, Color(0.020, 0.017, 0.014))
        var rng := RandomNumberGenerator.new()
        rng.seed = 20261205
        for i in 460:
                var px := rng.randi_range(0, w - 1)
                var py := rng.randi_range(0, h / 2 - 4)
                var shade := rng.randf_range(0.35, 1.0)
                var tint := Color(1, 1, 1)
                var pick := rng.randf()
                if pick < 0.14:
                        tint = Color(0.72, 0.82, 1.0)
                elif pick < 0.24:
                        tint = Color(1.0, 0.85, 0.68)
                var c := Color(tint.r * shade, tint.g * shade, tint.b * shade)
                img.set_pixel(px, py, c)
                if shade > 0.85:
                        # Bright stars get a 2px cross (glare).
                        for nb in [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]:
                                var np := Vector2i(clampi(px + nb.x, 0, w - 1), clampi(py + nb.y, 0, h - 1))
                                img.set_pixel(np.x, np.y, Color(c.r * 0.55, c.g * 0.55, c.b * 0.55))
        star_panorama = ImageTexture.create_from_image(img)
        return star_panorama


## The landed von Neumann probe standing on its pad: hull, four legs with
## foot pads, engineering mast with the comms dish and a solar panel.
## ~10 m tall — the honest silhouette of a >=100 t machine.
func _mk_lander() -> Node3D:
        var root := Node3D.new()
        var metal := StandardMaterial3D.new()
        metal.albedo_color = Color(0.70, 0.70, 0.74)
        metal.metallic = 0.35
        metal.roughness = 0.55
        var dark := StandardMaterial3D.new()
        dark.albedo_color = Color(0.30, 0.31, 0.34)
        dark.roughness = 0.8
        # Hull: a squat truncated cone, ~10 m across, 5 m tall.
        var hull := MeshInstance3D.new()
        var body := CylinderMesh.new()
        body.top_radius = 3.0
        body.bottom_radius = 3.9
        body.height = 5.0
        hull.mesh = body
        hull.material_override = metal
        hull.position = Vector3(0, 4.0, 0)
        root.add_child(hull)
        # Four landing legs with foot pads.
        for k in 4:
                var a := TAU * float(k) / 4.0 + 0.39
                var dir := Vector3(cos(a), 0, sin(a))
                var leg := MeshInstance3D.new()
                var lm := CylinderMesh.new()
                lm.top_radius = 0.18
                lm.bottom_radius = 0.26
                lm.height = 3.2
                leg.mesh = lm
                leg.material_override = dark
                leg.position = dir * 3.6 + Vector3(0, 1.6, 0)
                # Lean the leg outward: rotate around the tangential axis.
                var tng := Vector3(dir.z, 0.0, -dir.x)
                leg.transform.basis = Basis(tng, 0.22)
                root.add_child(leg)
                var foot := MeshInstance3D.new()
                var fm := SphereMesh.new()
                fm.radius = 0.5
                fm.height = 1.0
                foot.mesh = fm
                foot.material_override = dark
                foot.position = dir * 4.55 + Vector3(0, 0.3, 0)
                root.add_child(foot)
        # Engineering mast + comms dish on top.
        var mast := MeshInstance3D.new()
        var mm := CylinderMesh.new()
        mm.top_radius = 0.14
        mm.bottom_radius = 0.2
        mm.height = 2.6
        mast.mesh = mm
        mast.material_override = dark
        mast.position = Vector3(0, 7.8, 0)
        root.add_child(mast)
        var dish := MeshInstance3D.new()
        var dm := CylinderMesh.new()
        dm.top_radius = 1.1
        dm.bottom_radius = 0.2
        dm.height = 0.3
        dish.mesh = dm
        dish.material_override = metal
        dish.position = Vector3(0, 9.2, 0)
        dish.rotation = Vector3(0.9, 0.0, 0.0)
        root.add_child(dish)
        # Deck solar panel.
        var panel := MeshInstance3D.new()
        var pm := BoxMesh.new()
        pm.size = Vector3(3.6, 0.08, 1.8)
        panel.mesh = pm
        var pant := StandardMaterial3D.new()
        pant.albedo_color = Color(0.16, 0.22, 0.38)
        pant.metallic = 0.5
        pant.roughness = 0.35
        pant.emission_enabled = true
        pant.emission = Color(0.05, 0.08, 0.16)
        panel.material_override = pant
        panel.position = Vector3(0, 6.6, 0)
        root.add_child(panel)
        return root


# ===================== galaxy =====================

## Emissive unshaded material of the star ball (the sprite stays the corona).
func _star_ball_material(col: Color) -> StandardMaterial3D:
        var m := StandardMaterial3D.new()
        m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        m.albedo_color = col
        m.emission_enabled = true
        m.emission = col
        m.emission_energy_multiplier = 1.6
        return m


func _on_universe_info(d: Dictionary) -> void:
        # N26-C (TZ-SIM-MENU): повторный universe_info за сессию = рестарт
        # или переключение на другую симуляцию — меню сбрасывает состояние
        # пульта ДО того, как этот обработчик построит новую вселенную.
        if sim_menu != null:
                sim_menu.on_universe_rebuilt()
        # N26-A: a new universe invalidates every pinned ship's telemetry
        # -- the blueprint card closes (its hidden render target stops
        # drawing too) instead of showing a stale stack over a new sky.
        if blueprint_panel != null and blueprint_panel.visible:
                _on_blueprint_close()
        _bp_stage_hidden.clear()
        _bp_menu_rows.clear()
        for key in stars.keys():
                stars[key]["node"].queue_free()
        stars.clear()
        star_order.clear()
        all_planets.clear()
        for s in d["stars"]:
                var id: String = str(s["id"])
                var spec: Dictionary = SPECTRAL.get(str(s["spectral"]), SPECTRAL["G"])
                var node := Node3D.new()
                var pos: Array = s["position"]
                node.position = Vector3(pos[0], pos[2], pos[1])
                var sp := Sprite3D.new()
                sp.texture = tex_glow
                sp.modulate = spec["color"]
                sp.no_depth_test = true
                sp.pixel_size = float(spec["px"]) / 128.0
                node.add_child(sp)
                # Owner 2026-12-05: "звёзды — плоские спрайты, где объёмность?"
                # A real emissive BALL inside the glow: the sprite stays the
                # corona, the sphere gives the star a body with a limb.
                var ball := MeshInstance3D.new()
                var bm := SphereMesh.new()
                bm.radius = 0.5
                bm.height = 1.0
                bm.radial_segments = 24
                bm.rings = 12
                ball.mesh = bm
                ball.material_override = _star_ball_material(spec["color"])
                node.add_child(ball)
                space_root.add_child(node)
                stars[id] = {
                        "node": node, "sprite": sp, "ball": ball, "data": s,
                        "color": spec["color"], "px": float(spec["px"]),
                }
                star_order.append(id)
        for p in d["planets"]:
                all_planets[str(p["id"])] = p
        _select_star("sol", false)
        _fit_galaxy_camera(false)


# ===================== system =====================

func _orbit_display_r(a_au: float) -> float:
        return 1.1 + 1.35 * a_au


func _planet_angle(p: Dictionary, tick: float) -> float:
        return float(p["phase0_rad"]) + TAU * tick / (float(p["period_years"]) * TICKS_PER_YEAR)


func _planet_display_pos(star_id: String, p: Dictionary, tick: float) -> Vector3:
        if not stars.has(star_id):
                return Vector3.ZERO
        var star_pos: Vector3 = stars[star_id]["node"].position
        var ang := _planet_angle(p, tick)
        var r := _orbit_display_r(float(p["a_au"]))
        return star_pos + Vector3(cos(ang) * r, 0, sin(ang) * r)


func _select_star(star_id: String, animate := true) -> void:
        selected_star = star_id
        selected_planet = ""
        selected_ship = ""
        for child in system_root.get_children():
                child.queue_free()
        planets.clear()
        btn_map.visible = false
        if star_id == "" or not stars.has(star_id):
                return
        var star_pos: Vector3 = stars[star_id]["node"].position
        var star_data: Dictionary = stars[star_id]["data"]
        var star_spec: Dictionary = SPECTRAL.get(str(star_data["spectral"]), SPECTRAL["G"])
        var star_sprite := Sprite3D.new()
        star_sprite.texture = tex_glow
        star_sprite.modulate = star_spec["color"]
        star_sprite.no_depth_test = true
        star_sprite.position = star_pos
        system_root.add_child(star_sprite)
        stars[star_id]["sys_sprite"] = star_sprite
        # The same volumetric body for the system view (the sprite is the
        # corona; the ball is the star itself).
        # Owner 2026-12-18 (star scale): the system-view ball is sized
        # against THIS system's own innermost orbit -- min(0.35,
        # 0.16 * innermost_orbit_r). With _orbit_display_r(a) = 1.1 +
        # 1.35*a the ball never reaches a sixth of Mercury's ring, so
        # the star reads as the small-but-blazing center and every
        # planet as a distinct orbiting body (the old fixed 0.5 ball
        # touched the inner orbits). DISPLAY SCALE, the established
        # convention of this file: orbit distances are compressed by
        # _orbit_display_r and the star is NOT drawn to true scale (a
        # to-scale Sun would be ~2 px at the system fit distance); the
        # blazing look stays with the corona sprite, the ball is the
        # honest body under it. No planets -> no orbit to clear, the
        # 0.35 cap keeps a modest body.
        # The innermost orbit of THIS star's own planets: the `planets`
        # dict was cleared above and is only filled further below, so the
        # scan reads all_planets with the same star filter as the planet
        # builder uses (the first cut read the empty dict and the ball
        # silently fell to the 0.35 cap for EVERY system).
        var inner_r := INF
        for pid_orb in all_planets:
                var p_orb: Dictionary = all_planets[pid_orb]
                if str(p_orb["star_id"]) != star_id:
                        continue
                inner_r = minf(inner_r, _orbit_display_r(float(p_orb["a_au"])))
        var ball_r := minf(0.35, 0.16 * inner_r)
        stars[star_id]["sys_ball_r"] = ball_r
        var star_ball := MeshInstance3D.new()
        var sbm := SphereMesh.new()
        sbm.radius = ball_r
        sbm.height = ball_r * 2.0
        sbm.radial_segments = 32
        sbm.rings = 16
        star_ball.mesh = sbm
        star_ball.material_override = _star_ball_material(star_spec["color"])
        star_ball.position = star_pos
        system_root.add_child(star_ball)
        stars[star_id]["sys_ball"] = star_ball
        for pid in all_planets:
                var p: Dictionary = all_planets[pid]
                if str(p["star_id"]) != star_id:
                        continue
                var orbit_r := _orbit_display_r(float(p["a_au"]))
                var ring := MeshInstance3D.new()
                var im := ImmediateMesh.new()
                ring.mesh = im
                system_root.add_child(ring)
                var node := Node3D.new()
                var mesh := MeshInstance3D.new()
                var sphere := SphereMesh.new()
                sphere.radius = 0.1
                sphere.height = 0.2
                mesh.mesh = sphere
                var mat := StandardMaterial3D.new()
                # N26 (night 26): the sim publishes each body's own telescopic
                # tint (derived from its chemistry/atmosphere, '#rrggbb') --
                # Mars reads rust, Venus cream, an icy giant cyan. The old
                # temperature buckets stay as the legacy-payload fallback.
                var tint := str(p.get("tint", ""))
                if tint.length() >= 7 and tint.begins_with("#"):
                        mat.albedo_color = Color(tint)
                else:
                        var tc: float = float(p["temp_c"])
                        if tc > 150.0:
                                mat.albedo_color = Color(0.92, 0.45, 0.22)
                        elif tc > -40.0:
                                mat.albedo_color = Color(0.34, 0.62, 0.86)
                        else:
                                mat.albedo_color = Color(0.74, 0.80, 0.94)
                mat.emission_enabled = true
                mat.emission = mat.albedo_color * 0.25
                mesh.material_override = mat
                node.add_child(mesh)
                system_root.add_child(node)
                planets[pid] = {
                        "node": node, "mesh": mesh, "sphere": sphere,
                        "ring": ring, "orbit_r": orbit_r, "data": p,
                }
        for pid2 in planets:
                _refresh_orbit(pid2)
        system_root.visible = view_level == "system"
        # Star-scale consistency for a freshly built view (owner
        # 2026-12-18): the galaxy star bodies are scene members only in
        # the galaxy view. _switch_level owns the flip on nav; this also
        # covers the non-animated paths -- the initial build and a
        # universe_info that arrives while a system view is open
        # (gateway restart mid-view) -- so a fresh view can never leak
        # the hidden/visible state from the previous one.
        for sid_vis in stars:
                stars[sid_vis]["node"].visible = view_level == "galaxy"
        if animate:
                _switch_level("system")


## N27-B (night 27): pin-readable getter for the ball tint pathway above
## -- the albedo colour the system-view ball carries (the published body
## tint, or the legacy temperature-bin fallback). The CLIENT-1 check reads
## it back after a fixture feed; no display logic lives here.
func planet_ball_color(pid: String) -> Color:
        if not planets.has(pid):
                return Color()
        var mesh: MeshInstance3D = planets[pid]["mesh"]
        if mesh == null or mesh.material_override == null:
                return Color()
        if mesh.material_override is StandardMaterial3D:
                return (mesh.material_override as StandardMaterial3D).albedo_color
        return Color()


func _refresh_orbit(pid: String) -> void:
        # (Re)draw one planet's orbit ring; highlighted when selected (req. 4.3).
        var info: Dictionary = planets[pid]
        var star_pos: Vector3 = stars[selected_star]["node"].position
        var orbit_r: float = info["orbit_r"]
        var col := COL_ORBIT_SEL if pid == selected_planet else COL_ORBIT
        var im: ImmediateMesh = info["ring"].mesh
        im.clear_surfaces()
        im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
        im.surface_set_color(col)
        for i in 130:
                var ang := TAU * (i % 128) / 128.0
                im.surface_add_vertex(
                        star_pos + Vector3(cos(ang) * orbit_r, 0, sin(ang) * orbit_r)
                )
        im.surface_end()
        info["ring"].material_override = _line_material()


func _switch_level(level: String) -> void:
        var was := view_level
        view_level = level
        btn_nav.text = "Система" if level == "galaxy" else "Галактика"
        system_root.visible = level == "system"
        # Owner 2026-12-18 (star scale): inside a system view the other
        # stars are light-years away -- physically they are not scene
        # members at all, but their galaxy bodies (ball + glow, screen-
        # constant) floated among the planets at comparable visual
        # distances and read as extra planets. The system's own star is
        # drawn by system_root's copy at the same position, so EVERY
        # galaxy star node hides for the whole system stay and returns
        # only with the galaxy view.
        for sid in stars:
                stars[sid]["node"].visible = level == "galaxy"
        for sid in ships:
                ships[sid]["trail"] = PackedVector3Array()
        if level == "system" and selected_star != "" and stars.has(selected_star):
                _fit_system_camera()
        elif level == "galaxy":
                _fit_galaxy_camera(was != "galaxy")


# ===================== camera =====================

func _tan_half_fov() -> float:
        return tan(deg_to_rad(cam.fov * 0.5))


func _fit_dist(world_r: float, screen_frac: float) -> float:
        return world_r / (_tan_half_fov() * screen_frac)


func _fit_galaxy_camera(animate := true) -> void:
        var max_r := 4.0
        for sid in stars:
                var pos: Vector3 = stars[sid]["node"].position
                max_r = maxf(max_r, pos.length())
        _set_camera(_fit_dist(max_r + 1.5, 0.40), Vector3.ZERO, animate)


func _fit_system_camera() -> void:
        if selected_star == "" or not stars.has(selected_star):
                return
        var star_pos: Vector3 = stars[selected_star]["node"].position
        var max_r := 2.0
        for pid in planets:
                max_r = maxf(max_r, float(planets[pid]["orbit_r"]))
        var d := _fit_dist(max_r * 1.06, 0.37)
        _set_camera(d, star_pos)


func _set_camera(dist: float, target: Vector3, animate := true) -> void:
        if not animate:
                # A pending animated move must die here, or it keeps lerping on
                # the next frames and overwrites this direct set (owner bug
                # 2026-12-04: the section camera snapped back to the system
                # view, showing the sky's ground half instead of terrain).
                cam_anim["active"] = false
                cam_dist = dist
                cam_target = target
                _update_cam_transform()
                return
        cam_anim = {
                "active": true, "t": 0.0, "dur": 0.7,
                "ft": cam_target, "tt": target, "fd": cam_dist, "td": dist,
        }


func _update_cam_anim(delta: float) -> void:
        if not cam_anim["active"]:
                return
        var t: float = cam_anim["t"] + delta / float(cam_anim["dur"])
        if t >= 1.0:
                cam_target = cam_anim["tt"]
                cam_dist = cam_anim["td"]
                cam_anim["active"] = false
                _update_cam_transform()
                return
        cam_anim["t"] = t
        var e := smoothstep(0.0, 1.0, t)
        cam_target = cam_anim["ft"] + (cam_anim["tt"] - cam_anim["ft"]) * e
        cam_dist = cam_anim["fd"] + (cam_anim["td"] - cam_anim["fd"]) * e
        _update_cam_transform()


func _cam_dir() -> Vector3:
        return Vector3(
                cos(cam_pitch) * sin(cam_yaw), sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)
        )


## Bilinear height (km) at patch-local km offsets — the SAME interpolation
## the terrain mesh draws between its vertices. The nearest-subcell sample
## used by the camera clamp differs from the true mesh surface by up to half
## a local gradient step, which on crater rims buries the eye inside a hill
## (the owner's 2026-12-04 close-up showed fog instead of the rover).
func _patch_height_bilinear_at(e_km: float, n_km: float) -> float:
        var n := int(region.get("n", 256))
        if region_heights.is_empty():
                return 0.0
        var fx := e_km / region_sub_km + n / 2.0 - 0.5
        var fy := n / 2.0 - 0.5 - n_km / region_sub_km
        var i0 := clampi(int(floor(fx)), 0, n - 1)
        var j0 := clampi(int(floor(fy)), 0, n - 1)
        var i1 := clampi(i0 + 1, 0, n - 1)
        var j1 := clampi(j0 + 1, 0, n - 1)
        var tx := clampf(fx - float(i0), 0.0, 1.0)
        var ty := clampf(fy - float(j0), 0.0, 1.0)
        var h00 := _patch_height_at(i0, j0)
        var h10 := _patch_height_at(i1, j0)
        var h01 := _patch_height_at(i0, j1)
        var h11 := _patch_height_at(i1, j1)
        return lerpf(lerpf(h00, h10, tx), lerpf(h01, h11, tx), ty)


## Ground height (m, WITH the planet-curvature drop) under a WORLD point,
## across ALL streamed patches (owner bug 2026-12-06: the camera clamp only
## knew the CENTRE payload, so flying over a streamed neighbour let the eye
## sink into that neighbour's hills -- the old clamp returned the centre's
## EDGE heights out there, kilometres below the real ground). Centre data
## wins inside the centre patch; a streamed neighbour's LOD payload covers
## its own extent; with NO data at all the clamped centre value is still
## better than nothing (the far ring sits below the centre median anyway).
func _ground_height_m(world_x: float, world_z: float) -> float:
        var e_km := world_x / 1000.0
        var n_km := -world_z / 1000.0
        var pk := float(region.get("patch_km", 160.0))
        var half_km := pk * 0.5
        var h_km: float
        if absf(e_km) <= half_km and absf(n_km) <= half_km:
                h_km = _patch_height_bilinear_at(e_km, n_km)
        else:
                var pc := _patch_coord_of_offset(Vector2(e_km, n_km))
                var gx := (int(region.get("cx", 0)) + pc.x + world_w) % world_w
                var gy := clampi(int(region.get("cy", 0)) + pc.y, 0, world_h - 1)
                var key := _patch_key(gx, gy)
                if _neighbor_data.has(key):
                        var le := e_km - float(pc.x) * pk
                        var ln := n_km - float(pc.y) * pk
                        h_km = _heights_bilinear(_neighbor_data[key], le, ln)
                else:
                        h_km = _patch_height_bilinear_at(
                                clampf(e_km, -half_km, half_km),
                                clampf(n_km, -half_km, half_km),
                        )
        var d_m := sqrt(world_x * world_x + world_z * world_z)
        return h_km * 1000.0 - _curv_drop_m(d_m)


func _update_cam_transform() -> void:
        if cam == null:
                return
        # Clip planes per mode: space orbits up to ~420 units, the section is
        # a 160 km landscape seen from 4 m to 400 km. A single far plane big
        # enough for both made the compatibility renderer cull the terrain at
        # close range (huge AABB + huge far -> broken frustum test).
        cam.far = 5000.0 if mode == "space" else 500000.0
        cam.near = 0.3
        cam.position = cam_target + _cam_dir() * cam_dist
        # In the section the eye must stay above the LOCAL ground over ANY
        # streamed patch (the unified _ground_height_m; the centre-only clamp
        # used to let the eye sink into a neighbour's hills -- owner bug
        # 2026-12-06). The margin covers the worst local slope step between
        # the vertex grid samples (~625 m on the centre patch).
        if mode == "surface" and not region.is_empty():
                var ground := _ground_height_m(cam.position.x, cam.position.z)
                var margin := clampf(cam_dist * 0.05, 2.5, 40.0)
                if cam.position.y < ground + margin:
                        cam.position.y = ground + margin
        cam.look_at(cam_target, Vector3.UP)


# ===================== size model (req. 2.1-2.2) =====================

func _px_per_world(dist: float) -> float:
        var h := float(get_viewport().get_visible_rect().size.y)
        return h / (2.0 * _tan_half_fov() * maxf(dist, 0.05))


func _world_for_px(px: float, dist: float) -> float:
        return px / _px_per_world(dist)


func _body_px(k: float, dist: float, min_px: float, max_px: float) -> float:
        # The one size function for all bodies: clamp(k*log(D/Dmin), min, max).
        return clampf(k * log(maxf(dist, 1.0)), min_px, max_px)


# ===================== fleet =====================

func _human_name(sid: String) -> String:
        # probe-03-c2-c1 -> Зонд-3.2.1
        if not sid.begins_with("probe-"):
                return sid
        var parts := sid.substr(6).split("-c")
        var out := "Зонд-" + str(int(parts[0]))
        for i in range(1, parts.size()):
                out += "." + str(int(parts[i]))
        return out


## Selects a ship from the fleet panel (or a 3D click).
func _select_ship(sid: String) -> void:
        selected_ship = sid
        # The fleet panel rebuilds on the next snapshot; force a redraw now.
        _fleet_sig = ""


func _sync_fleet(fleet: Array) -> void:
        var seen := {}
        for sdata in fleet:
                var sid := str(sdata["id"])
                seen[sid] = true
                if not ships.has(sid):
                        var model := _mk_ship_model(Color(str(sdata["color"])))
                        ships[sid] = model
                        ships[sid]["color"] = Color(str(sdata["color"]))
                        ships[sid]["trail"] = PackedVector3Array()
                        ships[sid]["data"] = {}
                        ships[sid]["scr"] = Vector2(-9999, -9999)
                        ships[sid]["shown"] = Vector3.ZERO
                ships[sid]["data"] = sdata
        for sid in ships.keys():
                if not seen.has(sid):
                        ships[sid]["node"].queue_free()
                        ships.erase(sid)
        # N24: an open blueprint card rides every snapshot (live masses).
        if blueprint_panel != null and blueprint_panel.visible:
                _render_blueprint()



# ===================== DRONE-F: interplanetary drones =====================

## Transient notice for drone command results (accepted / refused by the sim).
func _drone_notice(text: String) -> void:
        drone_msg.text = text
        _drone_msg_left = 6.0


func _on_fly_btn() -> void:
        _rebuild_fly_dialog()
        fly_dialog.popup_centered()


## Rebuild the drone/target pickers from the LAST surface snapshot. Targets
## come from the sim-scored hop menu (hop_menus), so the dialog only ever
## offers hops the environment already priced for THAT drone.
func _rebuild_fly_dialog() -> void:
        fly_drone_opt.clear()
        fly_target_opt.clear()
        var first_menu_v = []
        for u in _last_units:
                if not bool(u.get("alive", false)):
                        continue
                var uid := str(u["id"])
                var fuel := int(float(u.get("fuel_kg", 0.0)))
                fly_drone_opt.add_item("%s (бак %d кг)" % [uid, fuel])
                if first_menu_v is Array and (first_menu_v as Array).is_empty():
                        var got = _last_hop_menus.get(uid, [])
                        if got is Array:
                                first_menu_v = got
        fly_drone_opt.set_item_metadata(maxi(0, fly_drone_opt.item_count - 1), first_menu_v)
        if fly_drone_opt.item_count == 0:
                fly_drone_opt.add_item("(дронов нет)")
        _fill_fly_targets(first_menu_v)


func _on_fly_drone_picked(index: int) -> void:
        var got = fly_drone_opt.get_item_metadata(index)
        var menu: Array = (got as Array) if got is Array else []
        _fill_fly_targets(menu)


func _fill_fly_targets(menu: Array) -> void:
        fly_target_opt.clear()
        if menu.is_empty():
                fly_target_opt.add_item("(перелёты недоступны)")
                return
        for h in menu:
                var mark := "OK" if bool(h.get("affordable", false)) else "мало топлива"
                fly_target_opt.add_item("%s — %d кг, %.0f сут [%s]" % [
                        str(h.get("name", h.get("planet_id", ""))),
                        int(float(h.get("fuel_kg", 0.0))),
                        float(h.get("days", 0.0)),
                        mark,
                ])


func _on_fly_launch() -> void:
        var did = fly_drone_opt.get_item_metadata(fly_drone_opt.selected)
        var tid = fly_target_opt.get_item_metadata(fly_target_opt.selected)
        if not (did is String) or not (tid is String):
                _drone_notice("Выберите дрон и цель")
                return
        _send({"type": "drone_travel", "unit_id": str(did), "planet_id": str(tid)})


## Sync transit drone markers (small orange diamonds) with the space snapshot.
func _sync_transit_drones(arr: Array) -> void:
        var seen := {}
        for dd in arr:
                var uid := str(dd.get("unit_id", ""))
                if uid == "":
                        continue
                seen[uid] = true
                if not drones.has(uid):
                        var spr := Sprite3D.new()
                        spr.texture = _make_diamond_texture(20)
                        spr.modulate = Color(1.0, 0.62, 0.25)
                        spr.billboard = BaseMaterial3D.BILLBOARD_ENABLED
                        spr.no_depth_test = true
                        spr.visible = mode == "space"
                        fleet_root.add_child(spr)
                        drones[uid] = {"sprite": spr, "data": {}, "scr": Vector2(-9999, -9999)}
                drones[uid]["data"] = dd
        for uid in drones.keys():
                if not seen.has(uid):
                        drones[uid]["sprite"].queue_free()
                        drones.erase(uid)


## Drones hop INSIDE one system: interpolate between the two planets' display
## positions exactly like an intra-system ship (Hohmann coast, window wait
## rides the departure planet).
func _drone_display_pos(dd: Dictionary) -> Vector3:
        var dep_p: Dictionary = all_planets.get(str(dd.get("from_planet_id", "")), {})
        var tgt_p: Dictionary = all_planets.get(str(dd.get("to_planet_id", "")), {})
        if dep_p.is_empty() or tgt_p.is_empty():
                return Vector3.ZERO
        var star := str(dep_p["star_id"])
        if bool(dd.get("in_window_wait", false)):
                return _planet_display_pos(star, dep_p, _space_anim_tick)
        var from_pos: Vector3 = _planet_display_pos(star, dep_p, float(dd.get("depart_tick", 0)))
        var to_pos: Vector3 = _planet_display_pos(star, tgt_p, float(dd.get("arrival_tick", 0)))
        var dt := float(dd.get("depart_tick", 0))
        var at := float(dd.get("arrival_tick", 0))
        var k := 0.0
        if at > dt:
                # Intra-system hop: it freezes above the 3.8 years/s gate
                # together with the planets it flies between.
                var tick := render_tick if _orbit_anim_on() else _space_anim_tick
                k = clampf((tick - dt) / (at - dt), 0.0, 1.0)
        else:
                k = clampf(float(dd.get("progress", 0.0)), 0.0, 1.0)
        var star_pos: Vector3 = stars[star]["node"].position
        return _transfer_arc_pos(from_pos, to_pos, star_pos, k)


## A probe rendered as a small 3D model (capsule hull + engine bell + fins +
## a coloured fleet stripe), NOT a flat diamond sprite: the owner asked for a
## readable vehicle silhouette. Constant SCREEN size is kept by scaling the
## model from the camera distance every frame (see _render_space).
func _mk_ship_model(col: Color) -> Dictionary:
        var node := Node3D.new()

        var hull_mat := StandardMaterial3D.new()
        hull_mat.albedo_color = Color(0.78, 0.82, 0.90)
        hull_mat.metallic = 0.55
        hull_mat.roughness = 0.42
        var stripe_mat := StandardMaterial3D.new()
        stripe_mat.albedo_color = col
        stripe_mat.emission_enabled = true
        stripe_mat.emission = col * 0.55
        var bell_mat := StandardMaterial3D.new()
        bell_mat.albedo_color = Color(0.34, 0.36, 0.42)
        bell_mat.metallic = 0.8
        bell_mat.roughness = 0.3
        var flame_mat := StandardMaterial3D.new()
        flame_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        flame_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
        flame_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
        flame_mat.albedo_color = Color(1.0, 0.62, 0.22, 0.85)
        flame_mat.emission_enabled = true
        flame_mat.emission = Color(1.0, 0.55, 0.18)

        # Hull: capsule laid along +Z so look_at-style aiming reads naturally.
        var hull := MeshInstance3D.new()
        var hull_mesh := CapsuleMesh.new()
        hull_mesh.radius = 0.28
        hull_mesh.height = 1.35
        hull_mesh.radial_segments = 12
        hull_mesh.rings = 5
        hull.mesh = hull_mesh
        hull.rotation_degrees = Vector3(90, 0, 0)
        hull.material_override = hull_mat
        node.add_child(hull)

        # Fleet stripe around the mid-hull (identifies the lineage at a glance).
        var band := MeshInstance3D.new()
        var band_mesh := CylinderMesh.new()
        band_mesh.top_radius = 0.30
        band_mesh.bottom_radius = 0.30
        band_mesh.height = 0.22
        band_mesh.radial_segments = 12
        band.mesh = band_mesh
        band.rotation_degrees = Vector3(90, 0, 0)
        band.position = Vector3(0, 0, 0.18)
        band.material_override = stripe_mat
        node.add_child(band)

        # Engine bell at the stern (-Z).
        var bell := MeshInstance3D.new()
        var bell_mesh := CylinderMesh.new()
        bell_mesh.top_radius = 0.12
        bell_mesh.bottom_radius = 0.30
        bell_mesh.height = 0.42
        bell_mesh.radial_segments = 10
        bell.mesh = bell_mesh
        bell.rotation_degrees = Vector3(-90, 0, 0)
        bell.position = Vector3(0, 0, -0.78)
        bell.material_override = bell_mat
        node.add_child(bell)

        # Three stabiliser fins.
        for k in 3:
                var fin := MeshInstance3D.new()
                var fin_mesh := BoxMesh.new()
                fin_mesh.size = Vector3(0.06, 0.42, 0.34)
                fin.mesh = fin_mesh
                var ang := TAU * float(k) / 3.0
                fin.position = Vector3(cos(ang) * 0.26, sin(ang) * 0.26, -0.58)
                fin.rotation = Vector3(0, 0, ang)
                fin.material_override = stripe_mat
                node.add_child(fin)

        # Thrust flame — visible only while boosting/braking. Godot has no
        # ConeMesh primitive, so a cylinder collapsed to a point forms the cone.
        var flame := MeshInstance3D.new()
        var flame_mesh := CylinderMesh.new()
        flame_mesh.top_radius = 0.0
        flame_mesh.bottom_radius = 0.24
        flame_mesh.height = 1.1
        flame_mesh.radial_segments = 10
        flame.mesh = flame_mesh
        flame.rotation_degrees = Vector3(90, 0, 0)
        flame.position = Vector3(0, 0, -1.42)
        flame.material_override = flame_mat
        flame.visible = false
        node.add_child(flame)

        fleet_root.add_child(node)
        return {
                "node": node, "hull": hull_mat, "stripe": stripe_mat,
                # "flame" must be the MeshInstance3D node, not its material: the
                # renderer toggles .visible on it every frame.
                "flame": flame,
        }



func _ship_color_for(sdata: Dictionary, base: Color) -> Color:
        match str(sdata["state"]):
                "LANDED":
                        return Color(1.0, 0.72, 0.30)
                "TRANSIT":
                        return base
                _:
                        return Color(0.55, 0.85, 0.75)


func _planet_star(planet_id: String, fallback: String) -> String:
        var p: Dictionary = all_planets.get(planet_id, {})
        if p.is_empty():
                return fallback
        return str(p["star_id"])


## Optimal intra-system path: the Hohmann transfer ellipse, not a straight
## chord (owner 2026-12-05: "почему корабли летают по прямой, а не по
## оптимальной траектории?"). The sim already prices the Hohmann burn and
## picks the launch window; the viewer used to draw a straight line between
## the two planets. The transfer orbit has its perihelion at the departure
## (outward) or arrival (inward) radius, the star at one focus, and the ship
## rides it from apsis to apsis. The residual correction pins the endpoints
## to the planets' displayed positions (interpolated ephemerides).
func _transfer_arc_pos(from_pos: Vector3, to_pos: Vector3, star_pos: Vector3, k: float) -> Vector3:
        var r1 := from_pos - star_pos
        var r2 := to_pos - star_pos
        var d1 := r1.length()
        var d2 := r2.length()
        if d1 < 1.0 or d2 < 1.0:
                return from_pos.lerp(to_pos, k)
        var u1 := r1 / d1
        var u2 := r2 / d2
        var normal := u1.cross(u2)
        if normal.length() < 1e-5:
                # Coplanar orbits: the transfer plane is the orbital plane
                # (XZ), whose normal is +Y. The old fallback used UP x u1,
                # which lies IN the plane and made the arc bulge vertically
                # out of the ecliptic.
                normal = Vector3.UP
                if absf(u1.dot(Vector3.UP)) > 0.99:
                        normal = Vector3.RIGHT
        normal = normal.normalized()
        var outward := d2 >= d1
        var rp := minf(d1, d2)
        var ra := maxf(d1, d2)
        var e := (ra - rp) / (ra + rp)
        var p := 2.0 * rp * ra / (rp + ra)
        var u_peri := u1 if outward else u2
        var u_perp := normal.cross(u_peri).normalized()
        var theta := PI * k if outward else PI * (1.0 - k)
        var rr := p / (1.0 + e * cos(theta))
        var pos := star_pos + rr * (cos(theta) * u_peri + sin(theta) * u_perp)
        # Pin the endpoints: the ellipse ends at the apsis, the planet may be
        # a hair off it in the interpolated display. The correction is zero
        # at departure and exactly the residual at arrival.
        var end_pos := star_pos - ra * u_peri if outward else star_pos + rp * u_peri
        var w := smoothstep(0.0, 1.0, k)
        return pos + (to_pos - end_pos) * w


func _ship_display_pos(sdata: Dictionary) -> Vector3:
        if sdata.is_empty():
                return Vector3.ZERO
        var state := str(sdata["state"])
        var star_id := str(sdata["star_id"])
        if view_level == "galaxy":
                if state == "TRANSIT" and not bool(sdata.get("in_window_wait", false)):
                        var from_star := _planet_star(str(sdata["depart_planet_id"]), star_id)
                        var to_star := _planet_star(str(sdata["target_planet_id"]), star_id)
                        if from_star != to_star and stars.has(from_star) and stars.has(to_star):
                                var a: Vector3 = stars[from_star]["node"].position
                                var b: Vector3 = stars[to_star]["node"].position
                                return a.lerp(b, _ship_progress(sdata, true))
                if stars.has(star_id):
                        return stars[star_id]["node"].position
                return Vector3.ZERO
        if state == "ORBITING" or state == "LANDED":
                var p: Dictionary = all_planets.get(str(sdata["planet_id"]), {})
                if p.is_empty():
                        return Vector3.ZERO
                return _planet_display_pos(str(p["star_id"]), p, _space_anim_tick)
        if state == "TRANSIT" and bool(sdata.get("in_window_wait", false)):
                # Hohmann window wait: parked around the departure planet — the ship
                # visibly rides that planet until the departure burn.
                var wp: Dictionary = all_planets.get(str(sdata["depart_planet_id"]), {})
                if wp.is_empty():
                        return Vector3.ZERO
                return _planet_display_pos(str(wp["star_id"]), wp, _space_anim_tick)
        if state == "TRANSIT":
                var dep_p: Dictionary = all_planets.get(str(sdata["depart_planet_id"]), {})
                var tgt_p: Dictionary = all_planets.get(str(sdata["target_planet_id"]), {})
                if dep_p.is_empty() or tgt_p.is_empty():
                        return Vector3.ZERO
                var dep_star := str(dep_p["star_id"])
                var tgt_star := str(tgt_p["star_id"])
                if dep_star != tgt_star:
                        if stars.has(dep_star) and stars.has(tgt_star):
                                var a: Vector3 = stars[dep_star]["node"].position
                                var b: Vector3 = stars[tgt_star]["node"].position
                                return a + (b - a).normalized() * (1.0 + 8.0 * _ship_progress(sdata, true))
                        return Vector3.ZERO
                var from_pos := _planet_display_pos(dep_star, dep_p, float(sdata["depart_tick"]))
                var to_pos := _planet_display_pos(tgt_star, tgt_p, float(sdata["arrival_tick"]))
                var star_pos: Vector3 = stars[dep_star]["node"].position
                return _transfer_arc_pos(from_pos, to_pos, star_pos, _ship_progress(sdata, false))
        return Vector3.ZERO


## Flight progress derived from the interpolated render clock rather than the
## discrete snapshot field: at a high time multiplier the server value jumps in
## big steps, which is what makes the drawn path look polygonal.
## `inter` = interstellar flight: it keeps animating above the 3.8 years/s
## gate (owner rule), everything else rides the frozen `_space_anim_tick`.
func _ship_progress(sdata: Dictionary, inter := false) -> float:
        var dt := float(sdata.get("depart_tick", 0.0))
        var at := float(sdata.get("arrival_tick", 0.0))
        var tick := render_tick if (inter or _orbit_anim_on()) else _space_anim_tick
        if at > dt:
                return clampf((tick - dt) / (at - dt), 0.0, 1.0)
        return clampf(float(sdata.get("progress", 0.0)), 0.0, 1.0)


# ===================== space render =====================

func _on_space_snapshot(d: Dictionary) -> void:
        var now := float(Time.get_ticks_msec()) / 1000.0
        var dt_wall := now - _snap_wall
        var dt_ok := _snap_wall > 0.0 and dt_wall > 0.01 and dt_wall < 2.0
        if dt_ok:
                _snap_interval = lerpf(_snap_interval, dt_wall, 0.25)
        _snap_wall = now
        # PHASE 8 (§58.6): the agents' thought rings ride the additive key.
        var agents_arr: Array = d.get("agents", [])
        if not agents_arr.is_empty():
                _ai_agents = agents_arr
                _ai_agents_ever = true
        elif _ai_agents_expected():
                _ai_agents = []
        # §58.9: the chat state rides the additive ai_chat key (N25-C: the
        # key may be absent between changes -- null keeps the previous).
        _on_ai_chat_blocks(d.get("ai_chat"))
        # N25: the per-agent binding NAMES ride the agents block; the key
        # list + the honest notice ride the api_keys block.
        _ai_agents_updated()
        _on_api_keys_block(d.get("api_keys", {}))
        var new_tick := float(int(d["tick"]))
        var step := new_tick - _tick_to
        if step > 0.0:
                _ticks_per_snap = step
        elif _ticks_per_snap <= 0.0:
                _ticks_per_snap = 1.0
        # Честная скорость (владелец 2026-12-07): измеряем по снапшотам —
        # если ПК не тянет запрошенный темп, число меньше номинала и идёт
        # в HUD и во все скоростные гейты вместо бумажной формулы.
        _measure_honest_rate(new_tick)
        # The glide segment starts where the interpolated clock actually is and is
        # retargeted to the fresh tick. Snapping render_tick to sim_tick here is
        # exactly what used to make orbits/trajectories polygonal at high warp.
        _tick_from = render_tick if render_tick > 0.0 else new_tick
        _tick_to = new_tick
        sim_tick = int(d["tick"])
        sim_years = float(d["years"])
        paused = bool(d.get("paused", false))
        tps = float(d.get("tps", 20.0))
        multiplier = float(d.get("multiplier", 60.0))
        warping = bool(d.get("warp", multiplier > 600.0))
        _sync_slider_from_server(multiplier)
        if not _orbit_anim_on():
                # Static scheme: drop every accumulated tail the moment the
                # research warp gate engages (the screenshot tangle).
                for sid in ships:
                        ships[sid]["trail"] = PackedVector3Array()
        var ov_server := bool(d.get("overloaded", false))
        if ov_server or _overloaded():
                # Честное сообщение (владелец 2026-12-07): ПК не тянет запрошенный
                # темп — показываем реальную скорость вместо номинальной.
                # Первичный детектор — серверный флаг overloaded (real_tps против
                # запрошенного, EMA в шлюзе); локальная честная мера — резерв.
                # Владелец 2026-12-08: раньше предупреждение вылезало почти
                # никогда — ветка дня/ночи выигрывала приоритет.
                # N36: шлюз теперь публикует ИЗМЕРЕННЫЙ темп (real_ticks_s,
                # тики/с за окно) — раньше печаталось real_tps × multiplier,
                # что честно, только пока шлюз держит stride == multiplier;
                # когда stride урезан (кост-кэп/бюджет варпа), формула
                # врала вверх на порядки при честных ~0.005 лет/с.
                var real_yps := _honest_rate_of(d, tps, multiplier)
                hud_warp.text = "⚠ ПК не тянет: реально %.2f лет/с из %.1f" % [
                        real_yps, _rate_per_sec(),
                ]
        elif warping:
                hud_warp.text = "⏩ варп · поверхности на паузе" + (
                        " · орбиты статичны" if not _orbit_anim_on() else ""
                )
        elif not _surface_anim_on():
                hud_warp.text = "⏩ варп · сутки остановлены (презентация)"
        else:
                hud_warp.text = ""
        btn_pause.text = "Продолжить" if paused else "Пауза"
        hud_time.text = "Год %s" % fmt_years(sim_years)
        slider_label.text = "×%s · %s" % [_fmt_mult(multiplier), _rate_line()]
        _sync_fleet(d["ships"])
        _sync_transit_drones(d.get("drones_in_transit", []))
        _upd_space_hud(d)
        # N26-D (меню процесса): снапшот уходит и в оверлей-кэш — его поля
        # (real_tps/overloaded/seed/tech_progress/multiplier) клиент сам не
        # хранит; закрытое меню тоже получает свежие числа.
        if process_menu != null:
                process_menu.note_snapshot(d)


func _screen_pos_of(world: Vector3) -> Vector2:
        if cam.is_position_behind(world):
                return Vector2(-9999, -9999)
        return cam.unproject_position(world)


func _render_space() -> void:
        overlay.clear_frame()
        var cam_pos := cam.global_position
        var vis_h := float(get_viewport().get_visible_rect().size.y)
        # Stars keep a constant SCREEN size (px from spectral class), so zooming
        # out never lets the glow sprites pile up into a "dust cloud".
        for sid in star_order:
                var st: Dictionary = stars[sid]
                var spos: Vector3 = st["node"].position
                var sdist := cam_pos.distance_to(spos)
                var swd := _world_for_px(float(st["px"]), sdist) * 2.0
                st["sprite"].pixel_size = swd / 128.0
                # The ball is ~45% of the glow width: a solid body with a limb
                # inside the corona (owner: объёмность звёзд).
                var ball: MeshInstance3D = st.get("ball", null)
                if ball != null:
                        ball.scale = Vector3.ONE * maxf(swd * 0.45, 0.001)
                if sid == selected_star:
                        var sys_sp: Sprite3D = st.get("sys_sprite", null)
                        if sys_sp != null:
                                sys_sp.position = spos
                                sys_sp.pixel_size = swd / 128.0
        # Planets: ephemerides + the one size formula.
        for pid in planets:
                var info: Dictionary = planets[pid]
                var p: Dictionary = info["data"]
                var pos := _planet_display_pos(selected_star, p, _space_anim_tick)
                info["node"].position = pos
                var dist := cam_pos.distance_to(pos)
                var kp: float = clampf(
                        1.5 + 0.9 * log(maxf(float(p["radius_km"]), 100.0) / 1800.0) / log(10.0),
                        1.5, 3.2
                )
                var px := _body_px(kp, dist, 4.5, 12.0)
                var world_r := _world_for_px(px, dist)
                info["sphere"].radius = world_r
                info["sphere"].height = world_r * 2.0
        # The star: 3-5x the largest planet; the ball is the body, the sprite
        # the corona (2x wider).
        if selected_star != "" and stars.has(selected_star):
                var spos2: Vector3 = stars[selected_star]["node"].position
                var sdist2 := cam_pos.distance_to(spos2)
                var spx := _body_px(10.0, sdist2, 14.0, 34.0)
                var sworld := _world_for_px(spx, sdist2)
                var star_sprite: Sprite3D = stars[selected_star].get("sys_sprite", null)
                if star_sprite != null:
                        star_sprite.position = spos2
                        star_sprite.pixel_size = sworld * 2.0 / 128.0
                var star_ball: MeshInstance3D = stars[selected_star].get("sys_ball", null)
                if star_ball != null:
                        star_ball.position = spos2
                        # The system star's BODY is a world-scale object
                        # sized against this system's innermost orbit (see
                        # _select_star, owner 2026-12-18), so it is NOT
                        # rescaled with camera distance like the corona
                        # sprite: at any zoom it stays a sixth of the
                        # innermost ring and can never swallow the inner
                        # planets again.
                        star_ball.scale = Vector3.ONE
        # Ships: 3D model, constant screen size, oriented along motion.
        for sid in ships:
                var entry: Dictionary = ships[sid]
                var sdata: Dictionary = entry["data"]
                var pos := _ship_display_pos(sdata)
                var prev: Vector3 = entry.get("prev_pos", pos)
                var vel: Vector3 = pos - prev
                # render_tick already interpolates between snapshots, so no extra
                # position damping is needed (damping cut corners and added lag).
                var target: Vector3 = pos
                entry["prev_pos"] = pos

                var node: Node3D = entry["node"]
                node.position = target
                var dist := cam_pos.distance_to(target)
                # Keep the model roughly constant on screen (~16 px tall hull).
                var world_h := _world_for_px(16.0, dist)
                var sc := world_h / 1.35
                node.scale = Vector3.ONE * clampf(sc, 0.002, 2.5)

                # Aim the hull along the movement. look_at() points -Z at the target,
                # while the model's nose is +Z, so the node is flipped afterwards.
                if vel.length_squared() > 0.0000000001:
                        node.look_at(target + vel.normalized(), Vector3.UP)
                        node.rotate_object_local(Vector3.UP, PI)

                var state := str(sdata.get("state", ""))
                var phase := str(sdata.get("phase", ""))
                entry["flame"].visible = state == "TRANSIT" and phase in ["boost", "braking"]
                var col := _ship_color_for(sdata, entry["color"])
                entry["stripe"].albedo_color = col
                entry["stripe"].emission = col * 0.55
                entry["scr"] = _screen_pos_of(target)

                if view_level == "system" and state != "" and _orbit_anim_on():
                        var trail: PackedVector3Array = entry["trail"]
                        # Record the smoothed point; decimate by distance so high-speed
                        # snapshots don't flood the trail with collinear segments.
                        var min_seg: float = maxf(cam_dist * 0.002, 0.003)
                        if trail.size() == 0 or trail[trail.size() - 1].distance_to(target) > min_seg:
                                trail.append(target)
                                while trail.size() > TRAIL_LEN:
                                        trail.remove_at(0)
                                entry["trail"] = trail
        _draw_trails()
        _draw_plans()
        _draw_sun()
        # Labels (req. 3): priority, collisions, aggregation.
        if view_level == "galaxy":
                for sid in star_order:
                        var st: Dictionary = stars[sid]
                        var scr := _screen_pos_of(st["node"].position)
                        if scr.x < -100:
                                continue
                        var prio := 1
                        var r := float(st["px"]) * 0.5 + 2.0
                        var col := COL_SEC
                        if sid == selected_star:
                                prio = 0
                                r += 6.0
                                col = COL_TEXT
                                overlay.add_ring(scr, r + 5.0, Color(0.55, 0.85, 1.0, 0.9))
                        var nm := "%s %s" % [str(st["data"]["name"]), str(st["data"]["spectral"])]
                        overlay.add_label(nm, scr, prio, col, r)
                var px_per_world := _px_per_world(cam_dist)
                overlay.set_legend(
                        Vector2(vis_h * 0.52, get_viewport().get_visible_rect().size.y - 40.0),
                        5.0 * px_per_world, "5 св. лет"
                )
        else:
                for pid in planets:
                        var info: Dictionary = planets[pid]
                        var scr := _screen_pos_of(info["node"].position)
                        if scr.x < -100:
                                continue
                        var p: Dictionary = info["data"]
                        var prio := 2
                        var dist := cam_pos.distance_to(info["node"].position)
                        var kp: float = clampf(
                                1.5 + 0.9 * log(maxf(float(p["radius_km"]), 100.0) / 1800.0) / log(10.0),
                                1.5, 3.2
                        )
                        var r := _body_px(kp, dist, 4.5, 14.0) + 3.0
                        var col := COL_SEC
                        if pid == selected_planet:
                                prio = 0
                                col = COL_TEXT
                                overlay.add_ring(scr, r + 2.0, Color(0.55, 0.85, 1.0, 0.9))
                        var nm := "%s · %d°C" % [str(p["name"]), int(round(float(p["temp_c"])))]
                        overlay.add_label(nm, scr, prio, col, r)
                # Cluster ships in screen space -> "N зондов" (req. 3.2).
                var clusters: Array = []
                var assigned := {}
                for sid in ships:
                        if assigned.has(sid):
                                continue
                        var group := [sid]
                        assigned[sid] = true
                        var a_scr: Vector2 = ships[sid]["scr"]
                        for sid2 in ships:
                                if assigned.has(sid2):
                                        continue
                                var b_scr: Vector2 = ships[sid2]["scr"]
                                if b_scr.x > -100 and a_scr.distance_to(b_scr) < 34.0:
                                        group.append(sid2)
                                        assigned[sid2] = true
                        clusters.append(group)
                for group in clusters:
                        var anchor := Vector2.ZERO
                        var has_selected := false
                        for sid in group:
                                anchor += ships[sid]["scr"]
                                if sid == selected_ship:
                                        has_selected = true
                        anchor /= float(group.size())
                        if group.size() == 1 or group.size() <= 3 or has_selected:
                                for sid in group:
                                        var entry: Dictionary = ships[sid]
                                        var sdata: Dictionary = entry["data"]
                                        var prio := 3
                                        var col := COL_SEC
                                        if sid == selected_ship:
                                                prio = 0
                                                col = COL_TEXT
                                                overlay.add_ring(entry["scr"], 8.0, Color(1.0, 0.72, 0.30, 0.95))
                                        var glyph := "○"
                                        match str(sdata["state"]):
                                                "LANDED":
                                                        glyph = "⛏"
                                                "TRANSIT":
                                                        glyph = "⏳" if bool(sdata.get("in_window_wait", false)) else "→"
                                        overlay.add_label("%s %s" % [_human_name(sid), glyph], entry["scr"], prio, col, 7.0)
                        else:
                                overlay.add_label("%d зондов" % group.size(), anchor, 3, COL_SEC, 7.0)
                # DRONE-F: transit drone markers + labels (system view).
        for uid in drones:
                var entry: Dictionary = drones[uid]
                var dd: Dictionary = entry["data"]
                var pos := _drone_display_pos(dd)
                var spr: Sprite3D = entry["sprite"]
                spr.position = pos
                var ddist := cam_pos.distance_to(pos)
                var dworld := _world_for_px(10.0, ddist)
                spr.pixel_size = dworld / 20.0
                entry["scr"] = _screen_pos_of(pos)
                if view_level == "system":
                        var glyph := "⏳" if bool(dd.get("in_window_wait", false)) else "⇢"
                        overlay.add_label("%s %s" % [_human_name(uid), glyph], entry["scr"], 3, Color(1.0, 0.72, 0.40), 6.0)
        overlay.apply()


func _draw_trails() -> void:
        var im: ImmediateMesh = trails_mesh.mesh
        im.clear_surfaces()
        if view_level != "system":
                return
        if not _orbit_anim_on():
                # Static honest scheme at research warp (owner 2026-12-05):
                # analytic orbit circles + live ship positions; no accumulated
                # tails for warp to tangle (owner's screenshot). Flight plans
                # (the yellow lines) stay — they animate at every speed.
                for pid in planets:
                        var info: Dictionary = planets[pid]
                        var sd: Dictionary = info.get("data", {})
                        if not stars.has(str(sd.get("star_id", ""))):
                                continue
                        var sp: Vector3 = stars[str(sd["star_id"])] ["node"].position
                        var rr: float = float(info.get("orbit_r", 0.0))
                        if rr <= 0.0:
                                continue
                        im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
                        im.surface_set_color(Color(0.55, 0.62, 0.74, 0.30))
                        for k in 73:
                                var a := TAU * float(k) / 72.0
                                im.surface_add_vertex(sp + Vector3(cos(a) * rr, 0.0, sin(a) * rr))
                        im.surface_end()
                return
        for sid in ships:
                var entry: Dictionary = ships[sid]
                var trail: PackedVector3Array = entry["trail"]
                if trail.size() < 2:
                        continue
                # Subdivide the recorded points with a Catmull-Rom spline so the path
                # reads as a smooth curve even when snapshots arrive far apart (high
                # time multiplier = large world steps between points).
                var smooth_pts := _catmull_rom(trail, 6)
                im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
                var col: Color = entry["color"]
                for i in smooth_pts.size():
                        var f := float(i) / float(maxi(smooth_pts.size() - 1, 1))
                        im.surface_set_color(Color(col.r, col.g, col.b, 0.05 + 0.45 * f * f))
                        im.surface_add_vertex(smooth_pts[i])
                im.surface_end()


## Catmull-Rom resampling of a polyline into a smooth curve.
func _catmull_rom(pts: PackedVector3Array, subdiv: int) -> PackedVector3Array:
        var out := PackedVector3Array()
        if pts.size() < 3:
                return pts
        for i in pts.size() - 1:
                var p0: Vector3 = pts[maxi(i - 1, 0)]
                var p1: Vector3 = pts[i]
                var p2: Vector3 = pts[i + 1]
                var p3: Vector3 = pts[mini(i + 2, pts.size() - 1)]
                for s in subdiv:
                        var t := float(s) / float(subdiv)
                        var t2 := t * t
                        var t3 := t2 * t
                        var v := 0.5 * (
                                (2.0 * p1)
                                + (-p0 + p2) * t
                                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
                        )
                        out.append(v)
        out.append(pts[pts.size() - 1])
        return out


func _draw_plans() -> void:
        var im: ImmediateMesh = plans_mesh.mesh
        im.clear_surfaces()
        if view_level != "system":
                return
        for sid in ships:
                var entry: Dictionary = ships[sid]
                var sdata: Dictionary = entry["data"]
                if str(sdata.get("state", "")) != "TRANSIT":
                        continue
                if bool(sdata.get("in_window_wait", false)):
                        continue
                var cur: Vector3 = entry["node"].position
                var tgt_p: Dictionary = all_planets.get(str(sdata["target_planet_id"]), {})
                if tgt_p.is_empty():
                        continue
                var tgt_star := str(tgt_p["star_id"])
                var aim: Vector3
                if tgt_star != str(sdata["star_id"]):
                        var dep_star := _planet_star(str(sdata["depart_planet_id"]), str(sdata["star_id"]))
                        if not stars.has(dep_star) or not stars.has(tgt_star):
                                continue
                        var a: Vector3 = stars[dep_star]["node"].position
                        aim = a + (stars[tgt_star]["node"].position - a).normalized() * 9.0
                else:
                        aim = _planet_display_pos(tgt_star, tgt_p, float(sdata["arrival_tick"]))
                var col: Color = entry["color"]
                if tgt_star == str(sdata["star_id"]) and stars.has(str(sdata["star_id"])):
                        # The plan IS the transfer ellipse: sample the same
                        # Hohmann arc the ship rides, from its current progress
                        # to the arrival apsis — not a straight chord (owner
                        # 2026-12-09: "траектория, по которой планируется
                        # лететь, все еще прямая"). The first vertex equals the
                        # ship's displayed position by construction (same
                        # inputs as the position code), so the plan grows out
                        # of the ship seamlessly.
                        var dep_p: Dictionary = all_planets.get(str(sdata["depart_planet_id"]), {})
                        if dep_p.is_empty():
                                continue
                        var dep_star := str(sdata["star_id"])
                        var from_pos: Vector3 = _planet_display_pos(dep_star, dep_p, float(sdata["depart_tick"]))
                        var to_pos: Vector3 = aim
                        var star_pos: Vector3 = stars[dep_star]["node"].position
                        var k0 := _ship_progress(sdata, false)
                        var arc_n := 28
                        im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
                        im.surface_set_color(Color(col.r, col.g, col.b, 0.7))
                        for i in arc_n + 1:
                                var kk := k0 + (1.0 - k0) * float(i) / float(arc_n)
                                im.surface_add_vertex(_transfer_arc_pos(from_pos, to_pos, star_pos, kk))
                        im.surface_end()
                else:
                        # Interstellar cruise is honestly straight: no central
                        # body dominates between stars, the sim flies the chord.
                        im.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
                        im.surface_set_color(Color(col.r, col.g, col.b, 0.7))
                        im.surface_add_vertex(cur)
                        im.surface_add_vertex(aim)
                        im.surface_end()


func _draw_sun() -> void:
        if view_level == "system" and stars.has(selected_star):
                var spos: Vector3 = stars[selected_star]["node"].position
                sun.position = spos + Vector3(4, 10, 3)
                sun.look_at(cam_target, Vector3.UP)
                sun.light_energy = 1.0
        else:
                sun.light_energy = 0.5


# ===================== space HUD =====================

func _upd_space_hud(d: Dictionary) -> void:
        var rate := _rate_per_sec()
        slider_label.text = "×%s · 1 с ≈ %s" % [_fmt_mult(multiplier), fmt_years(rate)]
        var level_txt := "ГАЛАКТИКА" if view_level == "galaxy" else "СИСТЕМА"
        # N31-A: живое уведомление шлюза важнее текущего статуса (6 с окно).
        if Time.get_ticks_msec() >= _gw_notice_until:
                hud_status.text = "%s · %s · зондов: %d" % [
                        level_txt, "ПАУЗА" if paused else "идёт", len(d["ships"]),
                ]
        var lines := ""
        if selected_star != "" and stars.has(selected_star):
                var sel: Dictionary = stars[selected_star]["data"]
                lines += "звезда: %s (%s) · планет: %d\n" % [
                        str(sel["name"]), str(sel["spectral"]), _planets_of_count(selected_star),
                ]
        if selected_planet != "" and all_planets.has(selected_planet):
                var p: Dictionary = all_planets[selected_planet]
                lines += "планета: %s\n  a = %.2f а.е. · T = %d°C · период %.2f г · ресурсы ×%.2f\n" % [
                        str(p["name"]), float(p["a_au"]), int(round(float(p["temp_c"]))),
                        float(p["period_years"]), float(p["resource_rich"]),
                ]
                # N26 (night 26): the sim publishes the body's own planetology
                # (additive keys; absent on old payloads -> no extra lines).
                var comp := str(p.get("atmosphere_composition", ""))
                if comp != "":
                        # NOTE: explicit String -- Dictionary.get() returns Variant
                        # and `:=` inference from Variant is a strict-mode error.
                        var atm_txt: String = {
                                "": "без атмосферы", "thin": "тонкая", "thick": "плотная",
                        }.get(str(p.get("atmosphere", "")), "")
                        var pres = p.get("surface_pressure_bar", null)
                        var pres_txt := ""
                        if pres is float or pres is int:
                                pres_txt = " · %s бар" % _fmt_sig3(float(pres))
                        lines += "  атмосфера: %s — %s%s\n" % [atm_txt, comp, pres_txt]
                var tect := str(p.get("tectonics", ""))
                if tect != "":
                        # NOTE: explicit String, same Variant-inference rule.
                        var tect_txt: String = {
                                "plate-active": "тектоника плит",
                                "episodic": "эпизодический вулканизм",
                                "ancient": "древняя кора",
                                "none": "без коры (гигант)",
                        }.get(tect, "")
                        if tect_txt != "":
                                lines += "  геология: %s\n" % tect_txt
                lines += "повторный клик — карта поверхности"
        if selected_ship != "" and ships.has(selected_ship):
                lines += "\n" + _ship_card(ships[selected_ship]["data"])
        hud_info.text = lines
        _update_fleet_panel(d["ships"])


func _planets_of_count(star_id: String) -> int:
        var n := 0
        for pid in all_planets:
                if str(all_planets[pid]["star_id"]) == star_id:
                        n += 1
        return n


func _ship_card(s: Dictionary) -> String:
        var eta := ""
        if str(s["state"]) == "TRANSIT":
                if bool(s.get("in_window_wait", false)):
                        eta = "\n⏳ ждёт стартового окна"
                else:
                        eta = "\nв полёте · ETA %s" % fmt_eta(float(s["arrival_tick"]) - sim_tick)
        # EVO-V2 (владелец 2026-12-05: «должна быть эволюция» + HUD): чертёж,
        # поколение и отличия от родителя — наблюдаемая телеметрия флота.
        var evo := "\nэволюция: пок. %d · %s · ступени %s · сухая %.0f т · звёзд %d" % [
                int(s["gen"]), str(s["engine"]), str(s["stages"]),
                float(s["dry_kg"]) / 1000.0, int(s.get("visited_stars_n", 0)),
        ]
        var pid := _parent_ship_id(str(s["id"]))
        if pid != "":
                for p in _last_fleet:
                        if str(p.get("id", "")) != pid:
                                continue
                        var diffs := []
                        if str(p.get("engine")) != str(s["engine"]):
                                diffs.append("%s→%s" % [str(p.get("engine")), str(s["engine"])])
                        if int(p.get("stages", 0)) != int(s["stages"]):
                                diffs.append("ступени %d→%d" % [int(p.get("stages", 0)), int(s["stages"])])
                        if absf(float(p.get("dry_kg", 0.0)) - float(s["dry_kg"])) > 1000.0:
                                diffs.append("сухая %.0f→%.0f т" % [
                                        float(p.get("dry_kg", 0.0)) / 1000.0,
                                        float(s["dry_kg"]) / 1000.0,
                                ])
                        if int(p.get("fuel_cap_kg", 0)) != int(float(s["fuel_cap_kg"])):
                                diffs.append("бак %.0f→%.0f т" % [
                                        float(p.get("fuel_cap_kg", 0)) / 1000.0,
                                        float(s["fuel_cap_kg"]) / 1000.0,
                                ])
                        if not diffs.is_empty():
                                evo += "\nΔ против родителя: " + ", ".join(diffs)
                        break
        # B-5 (protocol v4): the stack's propellant SUBSTANCES -- a designed
        # stack publishes fuel_kinds (uniform ships carry no key, the card
        # line stays exactly as before); the chemical LOX/LH2 pair shows as
        # its LH2 stage (the per-slot detail lives in the blueprint card).
        var kinds := ""
        if s.has("fuel_kinds"):
                var kinds_arr: Array = s["fuel_kinds"]
                if not kinds_arr.is_empty():
                        kinds = " · «" + "+".join(kinds_arr) + "»"
        return (
                "ЗОНД %s [поколение %d]\n"
                + "двигатель %s · ue %s км/с · тяга %s кН\n"
                + "скорость %s км/с [%s]\n"
                + "фаза: %s\n"
                + "топливо %d/%d%s · груз %d/%d кг · масса %s кг\n"
                + "потомков: %d%s%s"
        ) % [
                _human_name(str(s["id"])), int(s["gen"]),
                str(s["engine"]), str(s["exhaust_velocity_kms"]), str(s["thrust_kn"]),
                str(s["speed_kms"]), str(s["speed_reference"]),
                str(s["phase"]),
                int(float(s["fuel_kg"])), int(float(s["fuel_cap_kg"])), kinds,
                int(float(s["hold_kg"])), int(float(s["hold_cap_kg"])), str(s["mass_kg"]),
                int(s["children"]), eta, evo,
        ]


## "probe-01-c2-c1" -> "probe-01-c2" (родитель по родословной id).
func _parent_ship_id(sid: String) -> String:
        var idx := sid.rfind("-c")
        if idx <= 0:
                return ""
        return sid.substr(0, idx)


func fmt_eta(ticks_left: float) -> String:
        return fmt_years(ticks_left / TICKS_PER_YEAR)


## Fleet panel: grouped by location, collapsible, bars, human names (req 5.1).
func _on_blueprint_btn(sid: String) -> void:
        # Open (or re-pin) the schematic of the clicked probe.
        if sid != blueprint_ship:
                # N26-A: the stage hide-toggles are per-stack state -- a
                # different probe starts with every stage shown.
                _bp_stage_hidden.clear()
        blueprint_ship = sid
        blueprint_panel.visible = true
        # N26-A: the card is open -- the viewer renders (UPDATE_ALWAYS so
        # the model also draws under the headless soak, where the visible
        # detection of a viewport can be unreliable).
        blueprint_3d_vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
        _render_blueprint()

func _on_blueprint_close() -> void:
        blueprint_panel.visible = false
        blueprint_ship = ""
        # N26-A: stop burning frames on the hidden viewport (the owner's
        # machine has no GPU). The meshes STAY in the isolated world --
        # reopening must not flash -- but with the target disabled they
        # render in no world at all.
        blueprint_3d_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED

func _bp_f(v) -> float:
        # A null-safe float read (a uniform ship publishes null tank_shell).
        if v is float or v is int:
                return float(v)
        return 0.0

func _fmt_kg(v) -> String:
        if not (v is float or v is int):
                return "—"
        var f := float(v)
        if f >= 1000.0:
                return "%.1f т" % (f / 1000.0)
        return "%.0f кг" % f


## N39-A: a mass that MEANS "not present" (a uniform model row's empty
## engine cluster / undecomposed tank shell, a family without reactors)
## reads as an em dash, not as a mysterious «0 кг» — the owner's
## «нулей полно, не пойми откуда». Display convention only (I-8):
## zero is indistinguishable from absent in this card's semantics.
func _fmt_mass_or_dash(v) -> String:
        if not (v is float or v is int):
                return "—"
        if float(v) <= 0.0:
                return "—"
        return _fmt_kg(v)


## N36: большие тики/с с разрядом-пробелом (меню процесса: «1 234 567»
## читается лучше, чем «1.234567e6»; отображение, без физики).
func _fmt_big_ticks(v: float) -> String:
        if v >= 1e6:
                return "%.2f млн" % (v / 1e6)
        if v >= 1e5:
                return "%.0f тыс." % (v / 1e3)
        if v >= 1000.0:
                return "%.1f тыс." % (v / 1e3)
        return "%.0f" % v


## N36: целое с разрядом-пробелом для каталожных тяг (333.6 кН — тяга
## NERVA-модуля в каталоге; отображение, без физики).
func _fmt_thousand(v: float) -> String:
        var s := "%.1f" % v
        var parts := s.split(".")
        var int_part := str(int(round(v)))
        var out := ""
        while int_part.length() > 3:
                out = " " + int_part.substr(int_part.length() - 3) + out
                int_part = int_part.substr(0, int_part.length() - 3)
        out = int_part + out
        if parts.size() > 1:
                out += "." + parts[1]
        return out

func _bp_kv(parent: VBoxContainer, key: String, val: String) -> void:
        var row := HBoxContainer.new()
        row.add_theme_constant_override("separation", 10)
        var k := _mk_label(row, key, 12, COL_SEC)
        k.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        _mk_label(row, val, 12, COL_TEXT)
        parent.add_child(row)

func _render_blueprint() -> void:
        if blueprint_stack_v == null:
                return
        for c in blueprint_stack_v.get_children():
                c.queue_free()
        for c in blueprint_bus_v.get_children():
                c.queue_free()
        # N26-A: the stage menu rebuilds every snapshot (engine hours are
        # live) — the rows are dimmed by the persistent toggle state.
        for c in blueprint_3d_notes_v.get_children():
                c.queue_free()
        _bp_menu_rows.clear()
        var model: Dictionary = ships.get(blueprint_ship, {}).get("data", {})
        var bp: Dictionary = model.get("blueprint", {})
        if bp.is_empty():
                blueprint_head_l.text = "%s — нет данных чертежа" % [
                        _human_name(blueprint_ship)]
                blueprint_head_l.add_theme_color_override(
                        "font_color", Color(0.9, 0.6, 0.3))
                _mk_label(blueprint_stack_v,
                        "Нет блока blueprint: зонд погиб (его телеметрия "
                        + "ушла из снапшотов) либо снимок шлюза старее "
                        + "блока blueprint — дождитесь space-снапшота.",
                        12, COL_SEC)
                blueprint_totals_l.text = ""
                # No telemetry -> no model; the 3D scene and the callouts
                # are cleared so a stale stack cannot linger (N25).
                blueprint_3d_sig = ""
                _clear_blueprint_3d()
                return
        blueprint_head_l.add_theme_color_override("font_color", COL_TEXT)
        blueprint_head_l.text = "%s · G%s · %s" % [
                _human_name(blueprint_ship),
                str(model.get("gen", 1)),
                str(model.get("engine", "")),
        ]
        # --- the stage stack, drawn BOTTOM-UP (boosters low, bus on top) ---
        var stages: Array = bp.get("stages", [])
        var totals: Dictionary = bp.get("totals", {})
        var mass_list: Array = []
        var sum_mass := 0.0
        for st in stages:
                var m := _bp_f(st.get("cluster_mass_kg")) \
                        + _bp_f(st.get("tank_shell_kg")) \
                        + _bp_f(st.get("structure_kg"))
                mass_list.append(m)
                sum_mass += m
        # --- N25/N26-A: the 3D model of the same stack (rebuilt ONLY when the
        # shape-relevant telemetry changes; live engine hours just ride
        # the 2D schema and the menu text every snapshot) ---
        _maybe_build_blueprint_3d(stages, bp.get("bus", {}), mass_list, sum_mass)
        _render_bp_stage_menu(stages, bp.get("bus", {}), mass_list, sum_mass)
        # Honest caption for the uniform legacy stack (owner 2026-12-19:
        # «ступени одна сплошная» — a one-stage ship is not a missing
        # feature; its dry mass is genuinely not decomposed, and the
        # attribution below the stage says the same).
        if stages.size() == 1 \
                        and str(stages[0].get("attribution", "")) != "":
                _mk_label(blueprint_stack_v,
                        "Одноступенчатый стек (uniform-легаси): масса не "
                        + "разложена по подсистемам — см. приписку ступени.",
                        11, COL_SEC)
        for i in range(stages.size() - 1, -1, -1):
                var st: Dictionary = stages[i]
                var block := PanelContainer.new()
                var is_stage_bus := str(st.get("role", "")) == "bus"
                var block_border := Color(0.30, 0.38, 0.56, 0.55)
                if is_stage_bus:
                        # N26-A: the bus block gets its own warm border --
                        # adjacent stages never merge into one plain
                        # column (same role tint as the 3D hull).
                        block_border = Color(0.62, 0.50, 0.28, 0.75)
                block.add_theme_stylebox_override("panel", _chat_style(
                        Color(0.09, 0.11, 0.17, 0.98),
                        block_border, 8, 6))
                var share := 0.33
                if sum_mass > 0.0:
                        share = mass_list[i] / sum_mass
                block.custom_minimum_size = Vector2(
                        0.0, 64.0 + 160.0 * share)
                blueprint_stack_v.add_child(block)
                var sv := VBoxContainer.new()
                sv.add_theme_constant_override("separation", 2)
                block.add_child(sv)
                var role := str(st.get("role", "booster"))
                var role_ru := "СТУПЕНЬ"
                if role == "bus":
                        role_ru = "БУС"
                if str(st.get("state", "attached")) == "carried":
                        role_ru += " (в перевозке — не жжёт)"
                var hdr := HBoxContainer.new()
                sv.add_child(hdr)
                var role2 := str(st.get("role", "booster"))
                var eng2 := int(_bp_f(st.get("engines_n", 1)))
                # N39-A: a model row without a cluster no longer reads
                # «×0» — the honest «—» carries the same fact.
                var eng2_txt := "" if eng2 <= 0 else " ×%d" % eng2
                var title := _mk_label(hdr,
                        "%d · %s · %s%s" % [
                                int(st.get("index", i)), role_ru,
                                str(st.get("family", "")),
                                eng2_txt,
                        ], 13, Color(0.35, 0.62, 0.95))
                title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
                var glyphs := Label.new()
                # N36: uniform-ряды выше нижней несут 0 модулей — ноль
                # сопел и есть честная картина (repeat(0) = пусто).
                glyphs.text = "▼".repeat(maxi(0, int(st.get("engines_n", 1))))
                glyphs.add_theme_font_size_override("font_size", 9)
                glyphs.add_theme_color_override("font_color",
                        Color(0.75, 0.55, 0.35))
                hdr.add_child(glyphs)
                _bp_kv(sv, "Сухая масса ступени",
                        _fmt_kg(st.get("dry_kg", null)))
                _bp_kv(sv, "Кластер двигателей",
                        _fmt_mass_or_dash(st.get("cluster_mass_kg", null)))
                _bp_kv(sv, "Бак (конструкция)",
                        _fmt_mass_or_dash(st.get("tank_shell_kg", null)))
                var pk := str(st.get("propellant_kind", ""))
                var cap_s := _fmt_kg(st.get("propellant_cap_kg", null))
                if pk != "":
                        cap_s += " · " + pk
                _bp_kv(sv, "Рабочее тело (ёмкость)", cap_s)
                # N36: живой запас — только когда книга существует (designed
                # per-tank; uniform rows честно несут null — пул один, он в
                # сводке ниже).
                if st.get("propellant_kg", null) != null:
                        _bp_kv(sv, "Запас (живой)", "%s / %s" % [
                                _fmt_kg(st.get("propellant_kg", null)),
                                _fmt_kg(st.get("propellant_cap_kg", null)),
                        ])
                # N36: второй слот пары LOX/LH2 (B-3) — только когда дизайн
                # его букает.
                if st.get("propellant_kind_2", null) != null:
                        _bp_kv(sv, "Окислитель (%s)" % str(
                                st.get("propellant_kind_2", "")),
                                "%s / %s" % [
                                        _fmt_kg(st.get("propellant_2_kg", null)),
                                        _fmt_kg(st.get("propellant_cap_2_kg", null)),
                                ])
                _bp_kv(sv, "Конструкция",
                        _fmt_kg(st.get("structure_kg", null)))
                if _bp_f(st.get("mechanism_kg")) > 0.0:
                        _bp_kv(sv, "Механизм отделения",
                                _fmt_kg(st.get("mechanism_kg", null)))
                # N36: полная книга часов + отказы модулей.
                if int(st.get("engines_n", 0)) > 0:
                        _bp_kv(sv, "Часы модулей", "Σ %.1f ч · макс %.1f ч · отказов %d" % [
                                _bp_f(st.get("module_hours_total")),
                                _bp_f(st.get("module_hours_max")),
                                int(st.get("modules_failed", 0)),
                        ])
                # N39-A: «Часы двигателей (средн.)» дублирует книгу часов
                # выше на кластерных строках и печатала «0.0 ч» на
                # модельных — печатаем только когда есть модули И часы.
                if int(st.get("engines_n", 0)) > 0 \
                                and _bp_f(st.get("engine_hours_avg")) > 0.0:
                        _bp_kv(sv, "Часы двигателей (средн.)",
                                "%.1f ч" % _bp_f(st.get("engine_hours_avg")))
                # N39-A: спецификация семьи из каталога (ue/тяга) — на
                # строках без кластера ue не публикуется (None), строка и
                # так скрыта; защита от «0.0» остаётся для честных нулей.
                if st.get("engine_ue_kms", null) != null:
                        _bp_kv(sv, "Двигатель (каталог)",
                                "ue %.1f км/с · тяга %s кН" % [
                                        _bp_f(st.get("engine_ue_kms")),
                                        _fmt_thousand(_bp_f(st.get("engine_thrust_n")) / 1000.0),
                                ])
                # B-10 (N39): the stage's OWN local fission blocks --
                # published only when the design books them (the row
                # carries no keys otherwise; uniform rows never do).
                if int(_bp_f(st.get("local_reactor_blocks", 0))) > 0:
                        _bp_kv(sv, "Реакторы ступени (локальные)",
                                "%d шт. · часы %.1f ч · отказов %d" % [
                                        int(_bp_f(st.get("local_reactor_blocks"))),
                                        _bp_f(st.get("local_reactor_hours")),
                                        int(_bp_f(st.get("local_reactor_failed"))),
                                ])
                # N43 (V-20): the stage's OWN boil-off rate at the craft's
                # local flux -- published only on live cryo stages (a
                # storable row and every uniform row carry no key; the
                # client prints the gateway's number, I-8).
                if st.has("drift_kg_day"):
                        _bp_kv(sv, "Криодрейф ступени",
                                "%.3f кг/сут" % _bp_f(st.get("drift_kg_day")))
                if st.has("attribution") \
                                and int(_bp_f(st.get("engines_n", 1))) > 0:
                        # N39-A: длинная приписка uniform-модели печатается
                        # ОДИН раз — на нижней (зажигательной) строке,
                        # где она и говорит про кластер; модельные строки
                        # без кластера больше не повторяют её ( owner:
                        # «информация разрозненная, нулей полно»).
                        # АВТОПЕРЕНОС: длинная строка больше не раздувает
                        # минимальную ширину схемы (та же причина, что
                        # убила 3D-вьюпорт).
                        _mk_wrap_label(sv, str(st["attribution"]), 11, COL_SEC)
        # --- the bus budget ---
        var bus: Dictionary = bp.get("bus", {})
        var pm := _bp_f(bus.get("panels_m2"))
        # N39-A: нулевая ферма легаси-геномa не печатает «0.0 м²» —
        # словами и референсной площадью (конвенция отображения, I-8).
        var pm_s := "%s м²" % str(pm)
        if pm <= 0.0:
                pm_s = "референсная, 100 м²"
        _bp_kv(blueprint_bus_v, "Солнечная ферма", pm_s)
        var bw := _bp_f(bus.get("bus_kw"))
        var bw_s := "%s кВт" % str(bw)
        if bw <= 0.0:
                bw_s = "без лимита"
        _bp_kv(blueprint_bus_v, "Шина PMAD", bw_s)
        _bp_kv(blueprint_bus_v, "Материал бака", str(
                bus.get("tank_material", "—")))
        # N39-A: нулевые счётчики читаются как «—» (нет блоков — нет
        # блоков, «0 шт.» выглядело как сломанное поле).
        var n_reactors := int(_bp_f(bus.get("reactor_blocks")))
        _bp_kv(blueprint_bus_v, "Реакторные блоки",
                "%d шт." % n_reactors if n_reactors > 0 else "—")
        # N43 (V-20): the craft's cryo drift summary -- the to_view `cryo`
        # block, published ONLY on a craft with live cryo tanks (uniform
        # schematics keep the exact legacy rows; display arithmetic only).
        var cryo_d: Dictionary = model.get("cryo", {})
        if not cryo_d.is_empty():
                _bp_kv(blueprint_bus_v, "Криодрейф",
                        "%.3f кг/сут · ZBO %.0f Вт · выкипело %s · LH2 %s / LOX %s" % [
                                _bp_f(cryo_d.get("rate_kg_day")),
                                _bp_f(cryo_d.get("zbo_w")),
                                _fmt_kg(cryo_d.get("boiled_kg")),
                                _fmt_kg(cryo_d.get("lh2_kg")),
                                _fmt_kg(cryo_d.get("lox_kg")),
                        ])
        var n_rovers := int(_bp_f(bus.get("rover_count")))
        _bp_kv(blueprint_bus_v, "Роверы (проект)",
                "%d шт." % n_rovers if n_rovers > 0 else "—")
        var comms: Dictionary = bus.get("comms", {})
        if not comms.is_empty():
                _bp_kv(blueprint_bus_v, "Телем/антенна",
                        "HGA %.2f м, %s Вт (%s-диапазон)" % [
                                _bp_f(comms.get("dish_m")),
                                str(int(_bp_f(comms.get("tx_w")))),
                                str(comms.get("band", "")),
                        ])
        # --- the totals (N36: the live pool, the remaining Δv with cargo,
        # the liftoff TWR — every number from the gateway, none computed) ---
        var tot_line := "СУХАЯ %s · БАК %s · ЗАПАС %s · ТРЮМ %s" % [
                _fmt_kg(totals.get("dry_kg", null)),
                _fmt_kg(totals.get("fuel_cap_kg", null)),
                _fmt_kg(totals.get("fuel_kg", null)),
                _fmt_kg(totals.get("hold_cap_kg", null)),
        ]
        tot_line += " · Δv бюджет %.1f км/с · остаток (с грузом) %.1f км/с" % [
                _bp_f(totals.get("dv_budget_kms")),
                _bp_f(totals.get("dv_remaining_kms")),
        ]
        if totals.get("twr_surface", null) != null:
                tot_line += " · TWR поверхности %.2f" % _bp_f(totals.get("twr_surface"))
        tot_line += " · модулей %d/%d" % [
                int(_bp_f(model.get("modules_ok"))),
                int(_bp_f(totals.get("modules_mounted"))),
        ]
        # B-7 (N38): the declared cross-feed manifold -- additive only when
        # the design carries the plumbing (the gateway publishes the key
        # exactly then; every other schematic stays byte-identical).
        if totals.get("cross_feed", false):
                tot_line += " · межступенчатая магистраль: смонтирована (pump_stage)"
        blueprint_totals_l.text = tot_line


# ===================== N25/N26-A: the 3D model + the stage menu =====================
## Owner 2026-12-18: «высланная 3D-модель корабля со ступенями — показывать
## ТОЧНО, по характеристикам, без упрощённых моделей». The uploaded mesh
## never reached the repo (upload area wiped by a sandbox recycle; git
## history holds no .glb/.obj/.fbx/.gltf/.dae/.blend/.stl), so the honest
## path is the EXACT data-driven model: every visual element of the 3D
## stack is derived from the published `blueprint` telemetry itself
## (I-8: display arithmetic only -- ratios and sums of published values,
## no sim logic, no artistic shortcut).
## N26-A: the whole MODEL lives in blueprint_viewer.gd now — the isolated
## scene inside the own_world_3d SubViewport; this file keeps the rebuild
## signature and the per-stage MENU. Display conventions (documented in
## the viewer too):
##   stage cylinder HEIGHT  -> stage (cluster+tank+structure) mass share
##                             of the attached dry total (BP3D_H_TOTAL)
##   stage RADIUS           -> sqrt of the stage's dry mass vs the
##                             HEAVIEST stage (linear size ~ sqrt(mass)
##                             at a fixed density)
##   interstage collar      -> a wider ring at every joint (stage > 0)
##   engine bells          -> COUNT = engines_n, capped; the exact number
##                             is always in the menu
##   tank fill             -> propellant mass fraction, translucent
##   bus                   -> role colour + panel wings by sqrt(panels_m2)
##                             + the parabolic HGA dish by dish_m (the
##                             menu adds the effective area
##                             pi*(D/2)^2*0.63 — the Voyager HGA
##                             aperture efficiency of TZ-COMMS, Class-A)
##                             + rovers + reactor blocks on the skirt

func _clear_blueprint_3d() -> void:
        # N26-A: the meshes belong to the ISOLATED viewer -- clearing them
        # means telling the viewer; the menu rows are ours.
        if blueprint_viewer != null:
                blueprint_viewer.clear_stack()
        if blueprint_3d_notes_v != null:
                for c in blueprint_3d_notes_v.get_children():
                        c.queue_free()
        _bp_menu_rows.clear()

func _maybe_build_blueprint_3d(stages: Array, bus: Dictionary,
                mass_list: Array, sum_mass: float) -> void:
        if blueprint_viewer == null or blueprint_3d_notes_v == null:
                return
        # Rebuild only when the shape-relevant telemetry changes: the
        # masses are round(...,1) from the gateway, so the signature is
        # stable across snapshots and the live fields (engine hours)
        # never churn the meshes at snapshot rate.
        var sig := blueprint_ship
        for st in stages:
                sig += "|%s,%s,%s,%s,%s,%s,%s,%s" % [
                        str(st.get("family", "")),
                        str(st.get("engines_n", 1)),
                        str(st.get("cluster_mass_kg", 0)),
                        str(st.get("tank_shell_kg", 0)),
                        str(st.get("structure_kg", 0)),
                        str(st.get("propellant_cap_kg", 0)),
                        str(st.get("role", "")),
                        str(st.get("state", "")),
                ]
        var comms: Dictionary = bus.get("comms", {})
        # N26-A: the dish diameter and the reactor blocks are shape-relevant
        # now (the HGA dish and the skirt blocks are drawn geometry).
        sig += "|%s,%s,%s,%s" % [str(bus.get("panels_m2", 0.0)),
                str(bus.get("rover_count", 0)),
                str(bus.get("reactor_blocks", 0)),
                str(comms.get("dish_m", 0.0))]
        if sig == blueprint_3d_sig:
                return
        blueprint_3d_sig = sig
        blueprint_viewer.build_stack(stages, bus, mass_list, sum_mass)
        # N26-A: the hide-toggles LIVE ACROSS REBUILDS (the signature only
        # tracks telemetry) — re-apply them onto the fresh meshes so a
        # still-hidden stage stays translucent after the rebuild.
        for k in _bp_stage_hidden.keys():
                if bool(_bp_stage_hidden[k]):
                        blueprint_viewer.set_stage_hidden(int(k), true)

## N26-A: the per-stage menu (owner 2026-12-19: «должна быть меню, где
## расписано про каждую ступень; кнопка скрыть, чтобы ступень стала
## полупрозрачной, и смотреть ступени по отдельности, как они
## располагаются»). One block per stage, bus on top (ordered like the
## stack and the 3D view); every line is published telemetry. The
## eye-icon toggle (_eye_icon, N27-A) makes the whole stage translucent
## in the 3D view (TRANSPARENCY_ALPHA ~0.2 on its meshes); a hidden row
## dims. The old «■/□» text glyph was replaced by a DRAWN icon: a
## fallback font may not carry «👁», but 32x32 Image pixels always
## render (headless-safe, no font dependency at all).
func _render_bp_stage_menu(stages: Array, bus: Dictionary,
                mass_list: Array, sum_mass: float) -> void:
        if blueprint_3d_notes_v == null:
                return
        for i in range(stages.size() - 1, -1, -1):
                var st: Dictionary = stages[i]
                var hidden := bool(_bp_stage_hidden.get(i, false))
                var is_bus := str(st.get("role", "")) == "bus"
                var role_ru := "СТУПЕНЬ"
                var role_col := Color(0.35, 0.62, 0.95)
                if is_bus:
                        role_ru = "БУС"
                        role_col = Color(0.95, 0.72, 0.35)
                var block := PanelContainer.new()
                var border_col := Color(0.30, 0.38, 0.56, 0.55)
                if is_bus:
                        border_col = Color(0.62, 0.50, 0.28, 0.75)
                block.add_theme_stylebox_override("panel", _chat_style(
                        Color(0.085, 0.10, 0.16, 0.98),
                        border_col, 6, 5))
                if hidden:
                        # The hidden stage's row reads dimmed (the toggle
                        # glyph alone is too easy to miss).
                        block.modulate = Color(0.52, 0.55, 0.62, 0.75)
                blueprint_3d_notes_v.add_child(block)
                _bp_menu_rows[i] = block
                var sv := VBoxContainer.new()
                sv.add_theme_constant_override("separation", 1)
                block.add_child(sv)
                var hdr := HBoxContainer.new()
                hdr.add_theme_constant_override("separation", 6)
                sv.add_child(hdr)
                var tog := Button.new()
                # N27-A: the drawn eye replaces the «■/□» text glyph —
                # Button.icon carries the ImageTexture, the text is empty
                # (the icon IS the button), the tooltip stays.
                tog.text = ""
                tog.icon = _eye_icon(hidden)
                tog.add_theme_constant_override("icon_max_width", 16)
                tog.custom_minimum_size = Vector2(24, 20)
                if hidden:
                        tog.tooltip_text = "Показать ступень — вернуть " \
                                + "непрозрачность в 3D"
                else:
                        tog.tooltip_text = "Скрыть ступень — в 3D станет " \
                                + "полупрозрачной,\nчтобы видеть, как " \
                                + "располагаются ступени"
                tog.set_meta("stage_idx", i)
                tog.pressed.connect(func(): _on_bp_stage_toggle(i))
                hdr.add_child(tog)
                var state_txt := ""
                if str(st.get("state", "attached")) == "carried":
                        state_txt = " (в перевозке)"
                # N39-A: «×0» на модельных строках — честное умолчание;
                # автоперенос ВСЕХ строк меню держит колонку в её
                # 268-300 px полосе (корень «пропавшего» 3D-чертежа).
                var ttl_eng := int(_bp_f(st.get("engines_n", 1)))
                var ttl_eng_txt := "" if ttl_eng <= 0 \
                                else " ×%d" % ttl_eng
                var ttl := _mk_label(hdr,
                        "%s · %s%s%s" % [role_ru,
                                str(st.get("family", "")),
                                ttl_eng_txt, state_txt], 11, role_col)
                ttl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
                ttl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
                _mk_wrap_label(sv,
                        "кластер %s · конструкция %s · бак %s" % [
                                _fmt_mass_or_dash(st.get("cluster_mass_kg", null)),
                                _fmt_kg(st.get("structure_kg", null)),
                                _fmt_mass_or_dash(st.get("tank_shell_kg", null))],
                        10, COL_SEC)
                var mech_txt := ""
                if _bp_f(st.get("mechanism_kg")) > 0.0:
                        mech_txt = " · механизм %s" % _fmt_kg(
                                st.get("mechanism_kg", null))
                var hrs_avg := _bp_f(st.get("engine_hours_avg"))
                if hrs_avg > 0.0:
                        _mk_wrap_label(sv,
                                "рабочее тело %s · часы %.1f ч%s" % [
                                        _fmt_kg(st.get("propellant_cap_kg", null)),
                                        hrs_avg, mech_txt],
                                10, COL_SEC)
                else:
                        _mk_wrap_label(sv,
                                "рабочее тело %s%s" % [
                                        _fmt_kg(st.get("propellant_cap_kg", null)),
                                        mech_txt],
                                10, COL_SEC)
                var n_b := int(_bp_f(st.get("engines_n", 1)))
                var n_drawn := n_b
                if blueprint_viewer != null \
                                and i < blueprint_viewer.bells_drawn.size():
                        n_drawn = int(blueprint_viewer.bells_drawn[i])
                if n_b > n_drawn:
                        _mk_wrap_label(sv, "сопел: %d (показаны %d)" % [
                                n_b, n_drawn], 10, COL_SEC)
                if is_bus:
                        var pm2 := _bp_f(bus.get("panels_m2"))
                        var pm_txt := "%s м²" % str(pm2)
                        if pm2 <= 0.0 and blueprint_viewer != null:
                                pm_txt = "референс %s м²" % str(
                                        blueprint_viewer.BP3D_PANELS_REF_M2)
                        var bw := _bp_f(bus.get("bus_kw"))
                        # N39-A: нулевая шина легаси-геномa печатается
                        # словами, без сырого «0.0 кВт» (VLM-проход ночи:
                        # нули читались как сломанное поле).
                        var bw_txt := "%s кВт" % str(bw)
                        if bw <= 0.0:
                                bw_txt = "без лимита"
                        _mk_wrap_label(sv, "ферма панелей %s · шина %s" % [
                                pm_txt, bw_txt], 10, COL_SEC)
                        var comms: Dictionary = bus.get("comms", {})
                        var dish_d := _bp_f(comms.get("dish_m"))
                        if dish_d > 0.0:
                                # Эффективная площадь апертуры:
                                # pi*(D/2)^2*0.63 — апертура-эффективность
                                # Voyager HGA (TZ-COMMS, Class-A;
                                # vnp_sim/universe/comms.py APERTURE_ETA).
                                # Задокументированная конвенция отображения
                                # над опубликованным dish_m (I-8: арифметика
                                # отображения, не сим-логика).
                                var dish_eff := PI * pow(dish_d * 0.5, 2) * 0.63
                                _mk_wrap_label(sv,
                                        "телем-блюдо D %.2f м · эфф. %.1f м² (%s)" % [
                                                dish_d, dish_eff,
                                                str(comms.get("band", ""))],
                                        10, COL_SEC)
                        var n_rv := int(_bp_f(bus.get("rover_count")))
                        var rv_txt := "%d" % n_rv
                        if blueprint_viewer != null and n_rv \
                                        > blueprint_viewer.rovers_drawn \
                                        and blueprint_viewer.rovers_drawn >= 0:
                                rv_txt = "%d (показаны %d)" % [n_rv,
                                        blueprint_viewer.rovers_drawn]
                        var n_rb := int(_bp_f(bus.get("reactor_blocks")))
                        var rb_txt := "%d шт." % n_rb if n_rb > 0 else "—"
                        if n_rb > 0 and blueprint_viewer != null and n_rb \
                                        > blueprint_viewer.reactors_drawn \
                                        and blueprint_viewer.reactors_drawn >= 0:
                                rb_txt = "%d шт. (показаны %d)" % [n_rb,
                                        blueprint_viewer.reactors_drawn]
                        _mk_wrap_label(sv, "реакторы %s · роверы %s" % [
                                rb_txt, rv_txt], 10, COL_SEC)
                if int(_bp_f(st.get("local_reactor_blocks", 0))) > 0:
                        var n_lrb := int(_bp_f(st.get("local_reactor_blocks")))
                        var lrb_txt := "%d шт." % n_lrb
                        if blueprint_viewer != null and i \
                                        < blueprint_viewer.stage_reactors_drawn.size() \
                                        and n_lrb \
                                        > int(blueprint_viewer.stage_reactors_drawn[i]):
                                lrb_txt += " (показаны %d)" % int(
                                        blueprint_viewer.stage_reactors_drawn[i])
                        _mk_wrap_label(sv,
                                "локальные реакторы %s · часы %.1f ч · отказов %d" % [
                                        lrb_txt,
                                        _bp_f(st.get("local_reactor_hours")),
                                        int(_bp_f(st.get("local_reactor_failed"))),
                                ], 10, COL_SEC)
                # N39-A: приписка uniform-модели — один раз, на строке с
                # кластером (нижняя); модельные строки без кластера её не
                # повторяют (убрано «разрозненное» повторение).
                if str(st.get("attribution", "")) != "" \
                                and ttl_eng > 0:
                        var attr_l := _mk_label(sv,
                                str(st.get("attribution", "")), 10, COL_SEC)
                        attr_l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
                        attr_l.size_flags_horizontal = Control.SIZE_EXPAND_FILL

## N27-A: the stage-menu hide-toggle ICON — a drawn 32x32 RGBA8 eye
## (pure Image pixel arithmetic, headless-safe: no font, no glyph, no
## shader). Outline + pupil in light grey #cfd6e4; the hidden variant
## adds the diagonal amber slash #f0a03c over the eye. Attach via
## Button.icon with empty text.
func _eye_icon(hidden: bool) -> ImageTexture:
        var img := Image.create(32, 32, false, Image.FORMAT_RGBA8)
        var col := Color(0.812, 0.839, 0.898)   # #cfd6e4 outline/pupil
        var slash := Color(0.941, 0.627, 0.235) # #f0a03c hidden slash
        for py in 32:
                for px in 32:
                        var x := float(px) - 15.5
                        var y := float(py) - 15.5
                        # Eye outline: an ellipse ring (rx 12, ry 7.5) as
                        # the two arcs of the eyelid.
                        var ex := x / 12.0
                        var ey := y / 7.5
                        var rho := sqrt(ex * ex + ey * ey)
                        var draw_col := Color(0.0, 0.0, 0.0, 0.0)
                        if absf(rho - 1.0) < 0.13:
                                draw_col = col
                        elif sqrt(x * x + y * y) < 2.6:
                                draw_col = col
                        # The hidden state: the diagonal amber slash
                        # (top-left -> bottom-right across the icon).
                        if hidden and absf(x - y) < 1.4:
                                draw_col = slash
                        if draw_col.a > 0.0:
                                img.set_pixel(px, py, draw_col)
        return ImageTexture.create_from_image(img)


func _on_bp_stage_toggle(i: int) -> void:
        _bp_stage_hidden[i] = not bool(_bp_stage_hidden.get(i, false))
        if blueprint_viewer != null:
                blueprint_viewer.set_stage_hidden(i, bool(_bp_stage_hidden[i]))
        # The whole menu re-renders (the row dims, the glyph flips) -- the
        # viewer keeps its meshes: the toggle is NOT shape-relevant
        # telemetry, the rebuild signature does not move.
        _render_blueprint()

func _update_fleet_panel(fleet: Array) -> void:
        _last_fleet = fleet
        var sig := ""
        for s in fleet:
                # N25: the bound key NAME is part of the signature -- a new
                # binding must rebuild the row even when the fleet is calm.
                sig += "%s|%s|%s|%d|%d|%s;" % [
                        str(s["id"]), str(s["state"]), str(s["planet_id"]),
                        int(float(s["fuel_kg"])), int(float(s["hold_kg"])),
                        str(_ai_key_by_ship.get(str(s["id"]), "")),
                ]
        if sig == _fleet_sig:
                return
        _fleet_sig = sig
        for child in fleet_rows.get_children():
                child.queue_free()
        var groups := {}
        var order: Array = []
        for s in fleet:
                var loc: String = "в перелёте" if str(s["state"]) == "TRANSIT" else str(s["planet_id"])
                if not groups.has(loc):
                        groups[loc] = []
                        order.append(loc)
                groups[loc].append(s)
        for loc in order:
                var members: Array = groups[loc]
                var loc_name: String = str(loc)
                if loc != "в перелёте" and all_planets.has(loc):
                        loc_name = str(all_planets[loc]["name"])
                var hb := Button.new()
                hb.text = "▾  %s — %d" % [loc_name, members.size()]
                hb.flat = true
                hb.add_theme_font_size_override("font_size", 12)
                hb.add_theme_color_override("font_color", COL_TEXT)
                hb.alignment = HORIZONTAL_ALIGNMENT_LEFT
                fleet_rows.add_child(hb)
                var rows_box := VBoxContainer.new()
                rows_box.add_theme_constant_override("separation", 2)
                fleet_rows.add_child(rows_box)
                var expanded := {"v": true}
                hb.pressed.connect(
                        func():
                                expanded["v"] = not expanded["v"]
                                hb.text = "%s  %s — %d" % [
                                        "▴" if expanded["v"] else "▸", loc_name, members.size()
                                ]
                                rows_box.visible = expanded["v"]
                )
                for s in members:
                        var sid := str(s["id"])
                        var row := HBoxContainer.new()
                        row.add_theme_constant_override("separation", 8)
                        # Clickable row: docked probes share their host body's screen point
                        # and can never win a 3D click, so the panel is how you select them.
                        row.mouse_filter = Control.MOUSE_FILTER_STOP
                        if sid == selected_ship:
                                row.modulate = Color(0.65, 0.85, 1.0)
                        row.gui_input.connect(
                                func(ev: InputEvent) -> void:
                                        if ev is InputEventMouseButton and ev.pressed \
                                                        and ev.button_index == MOUSE_BUTTON_LEFT:
                                                _select_ship(sid)
                        )
                        rows_box.add_child(row)
                        var name_l := Label.new()
                        # EVO-V2 HUD: поколение прямо в строке флота.
                        name_l.text = "%s ·G%d" % [_human_name(sid), int(s.get("gen", 1))]
                        name_l.add_theme_font_size_override("font_size", 12)
                        name_l.add_theme_color_override("font_color", COL_SEC)
                        name_l.custom_minimum_size = Vector2(96, 0)
                        row.add_child(name_l)
                        var glyph := "○"
                        match str(s["state"]):
                                "LANDED":
                                        glyph = "⛏"
                                "TRANSIT":
                                        glyph = "⏳" if bool(s.get("in_window_wait", false)) else "→"
                        var st_l := Label.new()
                        st_l.text = glyph
                        st_l.add_theme_font_size_override("font_size", 12)
                        row.add_child(st_l)
                        var fb := MiniBar.new()
                        fb.set_data(
                                float(s["fuel_kg"]) / maxf(float(s["fuel_cap_kg"]), 1.0), COL_FUEL
                        )
                        row.add_child(fb)
                        var cb := MiniBar.new()
                        cb.set_data(
                                float(s["hold_kg"]) / maxf(float(s["hold_cap_kg"]), 1.0), COL_CARGO
                        )
                        row.add_child(cb)
                        var pct := Label.new()
                        pct.text = "%d/%d" % [int(float(s["fuel_kg"])), int(float(s["hold_kg"]))]
                        pct.add_theme_font_size_override("font_size", 11)
                        pct.add_theme_color_override("font_color", COL_SEC)
                        row.add_child(pct)
                        # N25: which key drives this probe (empty = manual).
                        var key_name := str(_ai_key_by_ship.get(sid, ""))
                        if key_name != "":
                                var key_l := Label.new()
                                key_l.text = "ключ: %s" % key_name
                                key_l.add_theme_font_size_override("font_size", 11)
                                key_l.add_theme_color_override(
                                        "font_color", Color(0.55, 0.78, 0.97))
                                row.add_child(key_l)
                        # N24/N26-A: the engineering schematic of THIS probe.
                        var bp_btn := Button.new()
                        bp_btn.text = BP_BTN_GLYPH
                        bp_btn.tooltip_text = "Чертёж зонда"
                        bp_btn.add_theme_font_size_override("font_size", 11)
                        bp_btn.pressed.connect(
                                func(): _on_blueprint_btn(sid))
                        row.add_child(bp_btn)


# ===================== surface: mercator + 3D =====================

func _build_map_layer() -> void:
        map_layer = CanvasLayer.new()
        map_layer.layer = 5
        add_child(map_layer)
        map_panel = Control.new()
        map_panel.anchor_right = 1.0
        map_panel.anchor_bottom = 1.0
        map_panel.visible = false
        map_panel.clip_contents = true
        # BUG FIX 2026-12-04 ("навигация по карте не работает"): a Control with
        # the default STOP filter swallows every mouse event, so _unhandled_input
        # never saw clicks/zoom/drag. The map must be click-transparent; input is
        # routed by mode guards instead.
        map_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
        map_layer.add_child(map_panel)
        # Owner 2026-12-05 ("при открытии карты — анархия: слои смешиваются"):
        # the old 0.94-alpha background let the 3D scene and the space view
        # bleed through the chart. The chart backing is now OPAQUE.
        var bg := ColorRect.new()
        bg.color = Color(0.02, 0.03, 0.06, 1.0)
        bg.anchor_right = 1.0
        bg.anchor_bottom = 1.0
        bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
        map_panel.add_child(bg)
        map_title = Label.new()
        map_title.add_theme_font_size_override("font_size", 14)
        map_title.add_theme_color_override("font_color", COL_TEXT)
        map_title.position = Vector2(MAP_ORIGIN.x, 34)
        map_panel.add_child(map_title)
        # The chart itself lives in its own clipped viewport between the two
        # HUD panels: the texture may not run under the info/fleet panels any
        # more, and the pan clamp cannot leave "провалов" (holes) — the view
        # rect is always covered.
        map_view = Control.new()
        map_view.clip_contents = true
        map_view.mouse_filter = Control.MOUSE_FILTER_IGNORE
        map_panel.add_child(map_view)
        map_texture = TextureRect.new()
        map_texture.stretch_mode = TextureRect.STRETCH_KEEP
        map_texture.mouse_filter = Control.MOUSE_FILTER_IGNORE
        map_texture.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR
        map_view.add_child(map_texture)
        map_markers = Node2D.new()
        map_view.add_child(map_markers)
        map_hint = Label.new()
        map_hint.add_theme_font_size_override("font_size", 12)
        map_hint.add_theme_color_override("font_color", COL_SEC)
        map_hint.text = "клик: участок · клик по точке машины: участок с машиной · К дрону/К роверу: автопереход · колесо: зум · ЛКМ-драг: пан"
        map_panel.add_child(map_hint)


func _apply_surface_layout() -> void:
        # The whole-planet chart is the planet_map mode; the surface mode is
        # the small true-scale 3D section built from region_info.
        map_panel.visible = mode == "planet_map"
        surface_root.visible = mode == "surface"


func _surface_camera_distance() -> float:
        # Metres: a ~600 m aerial view over the section (the soft 700 m
        # ceiling, owner 2026-12-05) — the landscape fills the frame and the
        # deposits read from above.
        if mode == "surface" and not region.is_empty():
                return 2400.0
        return 90.0


## Soft ceiling (owner 2026-12-05: запрет подниматься выше ~1 км, выбран
## вариант «мягкий потолок»): after 700 m of eye height the camera is
## gently pushed back down each frame — no hard wall, the eye simply cannot
## STAY high. Distance and the target's own height both ease back.
func _apply_camera_ceiling(delta: float) -> void:
        if cam == null or region.is_empty() or mode != "surface":
                return
        var ground := _ground_height_m(cam.position.x, cam.position.z)
        var eye := cam.position.y - ground
        if eye > CAM_CEIL_M:
                var over := eye - CAM_CEIL_M
                var pitch_sin := maxf(sin(cam_pitch), 0.10)
                var dist_max := CAM_CEIL_M / pitch_sin
                # Exponential approach: small overshoots ease gently, big
                # ones (a 26 km zoom-out) come back in under a second — the
                # eye can never STAY high, but nothing snaps.
                var rate := maxf(over * 2.2, 60.0) * delta
                if cam_dist > dist_max:
                        cam_dist = maxf(dist_max, cam_dist - rate)
        # The pivot also follows the honest ground over ANY streamed patch:
        # the ceiling eases it down when it hangs high, and a pivot buried
        # under a crater rim eases UP (the old code only pulled down, so the
        # camera aimed INTO the ground — the owner's "провал").
        var tg := _ground_height_m(cam_target.x, cam_target.z)
        if cam_target.y > tg + 2.0:
                var trate := maxf((cam_target.y - tg) * 2.2, 60.0) * delta
                cam_target.y = maxf(tg, cam_target.y - trate)
        elif cam_target.y < tg:
                var trate := maxf((tg - cam_target.y) * 2.2, 60.0) * delta
                cam_target.y = minf(tg, cam_target.y + trate)
        _update_cam_transform()


func _on_world_info(d: Dictionary) -> void:
        world_w = int(d.get("width", 256))
        world_h = int(d.get("height", 128))
        planet_info = d.get("planet", {})
        map_meta = d.get("map_meta", {})
        # (deposit field colors live on the server-rendered Mercator chart —
        # owner 2026-12-08: the 3D section carries no ore colors at all.)
        landing_site = Vector2i(int(d["landing_site"][0]), int(d["landing_site"][1]))
        selected_region = landing_site
        # The landing site is pre-selected: the button must be reachable
        # right away (a world_info can arrive while the mode was already
        # planet_map — e.g. on client join — and no _switch_mode will run
        # after it to re-show the button).
        btn_open_region.visible = mode == "planet_map"
        btn_open_region.disabled = false
        region = {}  # a new planet invalidates the old 3D section
        region_pal = []  # N26: the old body's palette dies with its section
        region_heights = []
        region_terrain = []
        _clear_region()
        btn_open_region.text = "Открыть участок"
        _clear_units()
        _clear_wrecks()
        # The chart arrives as a pre-projected web-Mercator PNG rendered by the
        # sim (mapgen): decode once, no per-pixel client work (invariant I-8).
        var bytes: PackedByteArray = Marshalls.base64_to_raw(str(d["map_png"]))
        var img := Image.new()
        var err := img.load_png_from_buffer(bytes)
        if err != OK or img.is_empty():
                push_warning("map png decode failed: %d" % err)
                return
        map_tex = ImageTexture.create_from_image(img)
        map_texture.texture = map_tex
        # Marker anchor: the chart ordinate of every mining-grid lat row.
        var map_h := float(map_meta.get("map_h", float(map_tex.get_height())))
        var y_top := _merc_y(85.0511)
        merc_row_y.resize(world_h)
        for r in world_h:
                var lat := 90.0 - (float(r) + 0.5) / float(world_h) * 180.0
                merc_row_y[r] = (1.0 - _merc_y(lat) / y_top) * 0.5 * map_h
        # Owner 2026-12-05 ("открытие карты — анархия"): the chart opens FITTED
        # to the viewport between the HUD panels — the whole planet visible at
        # once, no over-zoomed crop and no texture running under the panels.
        var area := _map_area()
        _map_fit_zoom = clampf(
                minf(area.size.x, area.size.y) / float(map_tex.get_width()),
                0.05, 8.0,
        )
        map_zoom = _map_fit_zoom
        map_offset = Vector2.ZERO
        _layout_map()
        _sync_map_markers(_last_units, _last_wrecks)


## Automatic re-centre (owner 2026-12-05: "новые участки так и не
## подгружаются"). The old code only ever prefetched a ring around the
## FIRST clicked cell; walking the camera past it showed the ring's edge
## and then empty sky. Now the camera's own cell is the stream centre:
## crossing half a cell re-requests a full section there, the old centre
## becomes a neighbour (no void while the camera crosses), and the camera
## keeps its world position (the local frame shifts by the cell delta).
func _maybe_recenter() -> void:
        if region.is_empty() or mode != "surface":
                return
        if _recenter_in_flight:
                # Lost answer watchdog: never let a dropped region_info freeze
                # the stream centre (the next frame retries).
                if Time.get_ticks_msec() - _recenter_sent_ms > 5000:
                        _recenter_in_flight = false
                        _pending_recenter = Vector2i(-1, -1)
                return
        var cell_km := float(region.get("cell_km", region.get("patch_km", 136.0)))
        if cell_km <= 0.0:
                return
        # Camera target in patch-local km (+east, +north).
        var e_km := cam_target.x / 1000.0
        var n_km := -cam_target.z / 1000.0
        var dx := int(round(e_km / cell_km))
        var dy := int(round(n_km / cell_km))
        if dx == 0 and dy == 0:
                return
        var cx := int(region.get("cx", 0))
        var cy := int(region.get("cy", 0))
        var nx := (cx + dx + world_w) % world_w
        var ny := clampi(cy + dy, 0, world_h - 1)
        if nx == cx and ny == cy:
                return
        _recenter_in_flight = true
        _pending_recenter = Vector2i(nx, ny)
        _recenter_sent_ms = Time.get_ticks_msec()
        _send({"type": "view_region", "cx": nx, "cy": ny})


func _on_region_info(d: Dictionary) -> void:
        # 2026-12-05: стриминг — lod-пейлоады идут в кэш соседей, полный —
        # в центр секции (и старый центр остаётся соседним патчем).
        if bool(d.get("lod", false)):
                _on_neighbor_info(d)
                return
        var old := region
        var recenter := (
                _recenter_in_flight
                and int(d.get("cx", -1)) == _pending_recenter.x
                and int(d.get("cy", -1)) == _pending_recenter.y
        )
        _recenter_in_flight = false
        _pending_recenter = Vector2i(-1, -1)
        region = d
        # N26: cache the body's own terrain stops once per section (the
        # per-subcell color path is hot; the payload palette is the sim's).
        region_pal = _payload_palette(d, str(d.get("landscape", "rocky")))
        region_heights = d["heights"]
        region_terrain = d["terrain"]
        region_sub_km = maxf(0.05, float(d.get("sub_km", 1.0)))
        _reanchor_stream(old)
        _build_region()
        _apply_env()  # the sky needs the landscape that arrived with the patch
        if recenter and not old.is_empty():
                # Keep the camera's world position: the local frame's origin
                # moved to the new cell, so the pivot shifts by the cell delta.
                var cell_km := float(d.get("cell_km", d.get("patch_km", 136.0)))
                var ddx := _wrap_dcell(int(d.get("cx", 0)) - int(old.get("cx", 0)))
                var ddy := int(d.get("cy", 0)) - int(old.get("cy", 0))
                var delta := Vector3(ddx * cell_km * 1000.0, 0.0, -ddy * cell_km * 1000.0)
                cam_target -= delta
                if cam_anim.get("active", false):
                        cam_anim["ft"] = cam_anim["ft"] - delta
                        cam_anim["tt"] = cam_anim["tt"] - delta
                _update_cam_transform()
                _request_stream_ring()
                return
        # Aerial framing: a few hundred metres above the clicked spot (the
        # soft 700 m ceiling, owner 2026-12-05), looking down — the landscape
        # fills the frame and the rovers/deposits read below.
        var n := int(region.get("n", 256))
        var gc := _subcell_of(0.0, 0.0)
        var h_center := _patch_height_at(gc.x, gc.y)
        cam_yaw = 0.55
        if focus_machine:
                # Auto-approach (owner 2026-12-05): the section was opened on
                # a machine marker/goto button — the camera lands at 80 m
                # over the machine, so the machine itself fills the frame.
                focus_machine = false
                cam_pitch = 0.20
                _set_camera(80.0, Vector3(0.0, h_center * 1000.0, 0.0), false)
        else:
                cam_pitch = 0.26
                _set_camera(
                        _surface_camera_distance(),
                        Vector3(0.0, h_center * 1000.0, 0.0),
                        false,
                )
        _request_stream_ring()


# ===================== patch streaming (владелец 2026-12-05) =====================
# Кольцо соседних патчей вокруг центрального: подгрузка по направлению
# движения, выгрузка дальних, LOD-соседи четвертного разрешения. Кромка
# каждого патча — с юбкой (skirt), шов между разрешениями скрыт.

func _patch_key(gx: int, gy: int) -> String:
        return "%d|%d" % [gx, gy]


func _wrap_dcell(d: int) -> int:
        if d > world_w / 2:
                return d - world_w
        if d < -world_w / 2:
                return d + world_w
        return d


## Patch-grid deltas (dx east, dy north) of a patch-local km offset.
func _patch_coord_of_offset(off_km: Vector2) -> Vector2i:
        var pk := float(region.get("patch_km", 160.0))
        return Vector2i(
                int(floorf((off_km.x + pk * 0.5) / pk)),
                int(floorf((off_km.y + pk * 0.5) / pk)),
        )


## Bilinear height (km) on ANY patch payload (centre or neighbour).
func _heights_bilinear(p: Dictionary, e_km: float, n_km: float) -> float:
        var n := int(p.get("n", 96))
        var sub := maxf(0.05, float(p.get("sub_km", 4.167)))
        var hs: Array = p.get("heights", [])
        if hs.is_empty():
                return 0.0
        var fx := e_km / sub + n / 2.0 - 0.5
        var fy := n / 2.0 - 0.5 - n_km / sub
        var i0 := clampi(int(floorf(fx)), 0, n - 1)
        var j0 := clampi(int(floorf(fy)), 0, n - 1)
        var i1 := clampi(i0 + 1, 0, n - 1)
        var j1 := clampi(j0 + 1, 0, n - 1)
        var tx := clampf(fx - float(i0), 0.0, 1.0)
        var ty := clampf(fy - float(j0), 0.0, 1.0)
        var r0: Array = hs[i0]
        var r1: Array = hs[i1]
        var h00 := float(r0[j0]) if j0 < r0.size() else 0.0
        var h01 := float(r0[j1]) if j1 < r0.size() else 0.0
        var h10 := float(r1[j0]) if j0 < r1.size() else 0.0
        var h11 := float(r1[j1]) if j1 < r1.size() else 0.0
        return lerpf(lerpf(h00, h10, tx), lerpf(h01, h11, tx), ty)


func _on_neighbor_info(d: Dictionary) -> void:
        var key := _patch_key(int(d.get("cx", -1)), int(d.get("cy", -1)))
        _neighbor_pending.erase(key)
        _neighbor_data[key] = d
        _prune_neighbor_data()
        if mode == "surface" and not region.is_empty() and _in_stream(key):
                _enqueue_neighbor_build(key)


func _in_stream(key: String) -> bool:
        var parts := key.split("|")
        var dx := _wrap_dcell(int(parts[0]) - int(region.get("cx", 0)))
        var dy := int(parts[1]) - int(region.get("cy", 0))
        return maxi(absi(dx), absi(dy)) <= _stream_ring


## Ask the sim for the missing neighbour patches (prefetch: the ring IS the
## movement direction — the camera can cross into any of them).
func _request_stream_ring() -> void:
        if region.is_empty() or mode != "surface":
                return
        var cx := int(region.get("cx", 0))
        var cy := int(region.get("cy", 0))
        for dx in range(-_stream_ring, _stream_ring + 1):
                for dy in range(-_stream_ring, _stream_ring + 1):
                        if dx == 0 and dy == 0:
                                continue
                        var nx := (cx + dx + world_w) % world_w
                        var ny := clampi(cy + dy, 0, world_h - 1)
                        var key := _patch_key(nx, ny)
                        if _neighbor_nodes.has(key) or _neighbor_pending.has(key):
                                continue
                        if _neighbor_data.has(key):
                                _enqueue_neighbor_build(key)
                                continue
                        if _lod_budget <= 0:
                                continue
                        _lod_budget -= 1
                        _neighbor_pending[key] = true
                        _send({"type": "view_region", "cx": nx, "cy": ny, "lod": true})


## Re-anchor the neighbour nodes after the centre patch moved. Owner bug
## 2026-12-06 ("лаги"): the old path FREED and rebuilt every neighbour mesh
## in one frame (a visible freeze on every re-centre). Now the surviving
## nodes are KEPT -- the mesh is patch-local, so a kept node only needs its
## grid offset corrected; its curvature bake goes stale by tens of metres at
## the far edge of the ring, far below the relief scale (documented
## class-C). The old centre becomes a neighbour right under the flight
## path: it is built immediately (no one-frame hole), the rest drains
## through the progressive build queue.
func _reanchor_stream(old: Dictionary) -> void:
        if old.is_empty():
                return
        var okx := int(old.get("cx", -1))
        var oky := int(old.get("cy", -1))
        var ncx := int(region.get("cx", 0))
        var ncy := int(region.get("cy", 0))
        if okx == ncx and oky == ncy:
                return
        var old_key := _patch_key(okx, oky)
        _neighbor_data[old_key] = old
        _prune_neighbor_data()
        for key in _neighbor_nodes.keys():
                if _ring_dist(key, ncx, ncy) > _stream_ring + 1:
                        _neighbor_nodes[key]["root"].queue_free()
                        _neighbor_nodes.erase(key)
                else:
                        _update_neighbor_root_position(key)
        if not _neighbor_nodes.has(old_key) and _ring_dist(old_key, ncx, ncy) <= _stream_ring + 1:
                _build_neighbor_node(old_key)
        for key in _neighbor_data.keys():
                if _neighbor_nodes.has(key):
                        continue
                if _in_stream(key) or _ring_dist(key, ncx, ncy) <= _stream_ring + 1:
                        _enqueue_neighbor_build(key)


## Grid-offset correction of a kept neighbour node (mesh is patch-local,
## only the root's position depends on the stream centre).
func _update_neighbor_root_position(key: String) -> void:
        var node: Dictionary = _neighbor_nodes.get(key, {})
        if node.is_empty() or region.is_empty():
                return
        var parts := key.split("|")
        var dx := _wrap_dcell(int(parts[0]) - int(region.get("cx", 0)))
        var dy := int(parts[1]) - int(region.get("cy", 0))
        if maxi(absi(dx), absi(dy)) > _stream_ring + 1:
                return
        var patch_km := float(region.get("patch_km", 160.0))
        node["root"].position = Vector3(
                float(dx) * patch_km * 1000.0, 0.0, -float(dy) * patch_km * 1000.0
        )


## Queue a neighbour (re)build: one mesh per frame at most.
func _enqueue_neighbor_build(key: String) -> void:
        if _neighbor_nodes.has(key):
                _update_neighbor_root_position(key)
        if not _neighbor_build_queue.has(key):
                _neighbor_build_queue.append(key)


## Drop meshes beyond the ring+1 halo (data cache keeps a small LRU).
func _shrink_stream() -> void:
        for key: String in _neighbor_nodes.keys():
                if not _in_stream(key):
                        var parts := key.split("|")
                        var dx := _wrap_dcell(int(parts[0]) - int(region.get("cx", 0)))
                        var dy := int(parts[1]) - int(region.get("cy", 0))
                        if maxi(absi(dx), absi(dy)) > _stream_ring + 1:
                                _neighbor_nodes[key]["root"].queue_free()
                                _neighbor_nodes.erase(key)


func _prune_neighbor_data() -> void:
        if _neighbor_data.size() <= 40:
                return
        var cx := int(region.get("cx", 0)) if not region.is_empty() else 0
        var cy := int(region.get("cy", 0)) if not region.is_empty() else 0
        var keys := _neighbor_data.keys()
        keys.sort_custom(
                func(a: String, b: String) -> bool:
                        var da := _ring_dist(a, cx, cy)
                        var db := _ring_dist(b, cx, cy)
                        return da > db  # farthest first
        )
        while _neighbor_data.size() > 40:
                _neighbor_data.erase(keys.pop_back())


func _ring_dist(key: String, cx: int, cy: int) -> int:
        var parts := key.split("|")
        var dx := _wrap_dcell(int(parts[0]) - cx)
        var dy := int(parts[1]) - cy
        return maxi(absi(dx), absi(dy))


## Terrain ArrayMesh for ANY patch payload (neighbour LOD or the previous
## centre). Vertices sit at the patch's OWN local frame at the HONEST cell
## centres (see _build_region: the sim samples heights at cell centres and
## the data's north decreases with j); the curvature drop is computed from
## the GLOBAL distance to the section origin, so adjacent patches share one
## smooth planet curve. Edge skirts hide the LOD seam.
func _build_patch_mesh(p: Dictionary, root_pos: Vector3) -> ArrayMesh:
        var n := int(p.get("n", 96))
        # «Озёра» — КОРНЕВАЯ ПРИЧИНА (владелец 2026-12-09): кламп писался
        # как «минимум 50 МЕТРОВ на клетку», но применялся к sub_km (КМ):
        # maxf(50.0, 1.42) = 50 КМ на клетку -> соседний LOD-меш
        # растягивался в 96x50 = 4800 км и драпировался гигантской пологой
        # плоскостью ПОВЕРХ честного центра (впадины читались как плоские
        # «озёра», скриншоты von_diag_noterrain/nosky: плоскость живёт при
        # скрытом центре). Верная форма -- кламп уже в метрах, как в
        # _heights_bilinear (maxf(0.05, sub_km) км).
        var sub_m := maxf(50.0, float(p.get("sub_km", 4.167)) * 1000.0)
        var half_m := float(n) * 0.5 * sub_m
        var hs: Array = p.get("heights", [])
        var terr: Array = p.get("terrain", [])
        var landscape := str(p.get("landscape", "rocky"))
        var palette := _payload_palette(p, landscape)
        var verts := PackedVector3Array()
        var norms := PackedVector3Array()
        var cols := PackedColorArray()
        # (n+2) vertices per side: the interior sits at the honest cell
        # centres, the outer ring is ON the patch boundary (clamped edge
        # heights) -- the centre mesh and a LOD neighbour meet without a
        # gap, and every vertex now matches the bilinear helpers that place
        # machines and the camera (frame fix, owner 2026-12-06).
        var vn := n + 2
        for vi in vn:
                for vj in vn:
                        var i := vi - 1
                        var j := vj - 1
                        var ci := clampi(i, 0, n - 1)
                        var cj := clampi(j, 0, n - 1)
                        var h := _height_at_payload(hs, n, ci, cj)
                        var vx := -half_m if i < 0 else (
                                half_m if i >= n else (float(i) + 0.5) * sub_m - half_m
                        )
                        var vz := -half_m if j < 0 else (
                                half_m if j >= n else (float(j) + 0.5) * sub_m - half_m
                        )
                        var gx := root_pos.x + vx
                        var gz := root_pos.z + vz
                        verts.append(Vector3(
                                vx,
                                h * 1000.0 - _curv_drop_m(sqrt(gx * gx + gz * gz)),
                                vz,
                        ))
                        var dhdx := (_height_at_payload(hs, n, ci + 1, cj)
                                - _height_at_payload(hs, n, ci - 1, cj)) * 1000.0 / (2.0 * sub_m)
                        # +z is SOUTH, the data's north DECREASES with j: the
                        # honest-frame dh/dz keeps the old sign convention.
                        var dhdz := (_height_at_payload(hs, n, ci, cj + 1)
                                - _height_at_payload(hs, n, ci, cj - 1)) * 1000.0 / (2.0 * sub_m)
                        norms.append(Vector3(-dhdx, 1.0, -dhdz).normalized())
                        var code := 0
                        if ci < terr.size():
                                var trow: Array = terr[ci]
                                if cj < trow.size():
                                        code = int(trow[cj])
                        var col: Color = palette[2 + clampi(code, 0, 4)]
                        # Owner 2026-12-08: NO deposit tint on the terrain —
                        # the ore must not glow like a game pickup (rovers
                        # will not know where ore is either); it reads on the
                        # survey chart only.
                        # Same baked hillshade as the centre patch: without it
                        # the LOD neighbours are flat-bright and read as a
                        # pale band at the horizon (owner 2026-12-05).
                        var sh_dhdx := (_height_at_payload(hs, n, ci + 1, cj)
                                - _height_at_payload(hs, n, ci - 1, cj)) * 0.5
                        var sh_dhdz := (_height_at_payload(hs, n, ci, cj + 1)
                                - _height_at_payload(hs, n, ci, cj - 1)) * 0.5
                        var slope := sqrt(sh_dhdx * sh_dhdx + sh_dhdz * sh_dhdz) / maxf(
                                0.05, float(p.get("sub_km", 4.167)))
                        # «Озёра»-правка (владелец 2026-12-08b): LOD-соседи
                        # несли СТАРЫЙ слабый hillshade (1.4/1.1) при
                        # усиленном центральном патче (2.2/1.6, 2026-12-07)
                        # -- кольцо выглядело площе центра. Формула и диапазон
                        # теперь ОДНИ для всего мира. Окно вогнутости 8 клеток
                        # (шире чаши -- иначе дельта нулевая, см. von_diag_*):
                        # дно впадин темнеет, кромка подсвечивается.
                        var sh_c := (
                                _height_at_payload(hs, n, ci + 8, cj)
                                + _height_at_payload(hs, n, ci - 8, cj)
                                + _height_at_payload(hs, n, ci, cj + 8)
                                + _height_at_payload(hs, n, ci, cj - 8)
                        ) * 0.25 - _height_at_payload(hs, n, ci, cj)
                        var shade := clampf(
                                0.84 + 2.2 * (sh_dhdx * 0.6 + sh_dhdz * 0.5)
                                - 1.6 * slope - 3.0 * maxf(sh_c, 0.0)
                                + 1.2 * maxf(-sh_c, 0.0),
                                0.24, 1.45)
                        col = Color(col.r * shade, col.g * shade, col.b * shade)
                        cols.append(col)
        var indices := PackedInt32Array()
        for i in n:
                for j in n:
                        var a := (i + 1) * vn + (j + 1)
                        var b := (i + 2) * vn + (j + 1)
                        var c := (i + 1) * vn + (j + 2)
                        var d := (i + 2) * vn + (j + 2)
                        # Same handedness fix as _build_region: the honest
                        # frame reverses the old row order, so [a,b,c] keeps
                        # the faces up ([a,c,b] was the mirrored frame's form).
                        indices.append_array([a, b, c, b, d, c])
        # Skirt: duplicate the four borders N metres down and sew them shut —
        # the quarter-resolution neighbour meets the full patch within the
        # interpolation tolerance, and the skirt hides what tolerance cannot.
        var base := verts.size()
        var edge := []  # [i, j] pairs along the boundary, clockwise
        for i in vn:
                edge.append([i, 0])
        for j in range(1, vn):
                edge.append([n, j])
        for i in range(n, -2, -1):
                edge.append([i, n])
        for j in range(n, 0, -1):
                edge.append([0, j])
        for e in edge.size():
                var nxt: Array = edge[(e + 1) % edge.size()]
                var cur: Array = edge[e]
                var ci := (int(cur[0]) + 1) * vn + (int(cur[1]) + 1)
                var ni := (int(nxt[0]) + 1) * vn + (int(nxt[1]) + 1)
                verts.append(verts[ci] + Vector3(0.0, -SKIRT_M, 0.0))
                verts.append(verts[ni] + Vector3(0.0, -SKIRT_M, 0.0))
                norms.append(Vector3(0.0, 1.0, 0.0))
                norms.append(Vector3(0.0, 1.0, 0.0))
                cols.append(cols[ci].lerp(Color(0.3, 0.3, 0.32), 0.5))
                cols.append(cols[ni].lerp(Color(0.3, 0.3, 0.32), 0.5))
                var b0 := base + e * 2
                var b1 := base + ((e + 1) % edge.size()) * 2
                # Reversed winding (frame fix): the skirt keeps facing OUTWARD.
                indices.append_array([ni, b0, ci, b1, b0, ni])
        var arrays := []
        arrays.resize(Mesh.ARRAY_MAX)
        arrays[Mesh.ARRAY_VERTEX] = verts
        arrays[Mesh.ARRAY_NORMAL] = norms
        arrays[Mesh.ARRAY_COLOR] = cols
        arrays[Mesh.ARRAY_INDEX] = indices
        var am := ArrayMesh.new()
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
        return am


func _height_at_payload(hs: Array, n: int, i: int, j: int) -> float:
        var ci := clampi(i, 0, n - 1)
        var cj := clampi(j, 0, n - 1)
        if hs.is_empty() or ci >= hs.size():
                return 0.0
        var row: Array = hs[ci]
        if cj >= row.size():
                return 0.0
        return float(row[cj])


## Build (or keep) the neighbour patch node: terrain + boulders, parented at
## the patch's grid offset from the centre.
func _build_neighbor_node(key: String) -> void:
        if _neighbor_nodes.has(key) or region.is_empty():
                return
        var d: Dictionary = _neighbor_data.get(key, {})
        if d.is_empty():
                return
        var parts := key.split("|")
        var dx := _wrap_dcell(int(parts[0]) - int(region.get("cx", 0)))
        var dy := int(parts[1]) - int(region.get("cy", 0))
        if maxi(absi(dx), absi(dy)) > _stream_ring + 1:
                return
        var patch_km := float(d.get("patch_km", 160.0))
        var root := Node3D.new()
        root.position = Vector3(
                float(dx) * patch_km * 1000.0, 0.0, -float(dy) * patch_km * 1000.0
        )
        surface_root.add_child(root)
        var meshi := MeshInstance3D.new()
        meshi.mesh = _build_patch_mesh(d, root.position)
        meshi.material_override = _make_terrain_material()
        # Соседний патч тоже не самозатеняется (квадратные блоки-тени).
        meshi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        root.add_child(meshi)
        _build_neighbor_rocks(d, root)
        _neighbor_nodes[key] = {"root": root, "n": int(d.get("n", 96)), "sub_km": float(d.get("sub_km", 4.167))}


## Boulder scatter for a neighbour payload: the SAME slope rocks as the
## centre patch — terrain-code based, neutral grey. Owner 2026-12-08: the
## ore-marker rocks are gone (fossils are not a game drop); the lod payload
## carries the same per-cell terrain codes the centre patch uses.
func _build_neighbor_rocks(p: Dictionary, root: Node3D) -> void:
        if _boulder_mesh == null:
                _boulder_mesh = _make_boulder_mesh()
        var n := int(p.get("n", 96))
        # Тот же кламп-опечатка, что и в _build_patch_mesh (озёра): камни
        # соседа ставились с шагом 50 КМ (почти ни одного в кадре).
        var sub_m := maxf(50.0, float(p.get("sub_km", 4.167)) * 1000.0)
        var half_m := float(n) * 0.5 * sub_m
        var terr: Array = p.get("terrain", [])
        var hs: Array = p.get("heights", [])
        var rocks := []
        for i in n:
                for j in n:
                        var tcode := 0
                        if i < terr.size():
                                var trow: Array = terr[i]
                                if j < trow.size():
                                        tcode = int(trow[j])
                        # Same density ladder as the centre patch: rocks/cliff
                        # 1/11, hills 1/23, plains 1/37, ice stays bare.
                        var keep := 11 if tcode >= 2 else (
                                23 if tcode == 1 else 37)
                        if (i * 57 + j * 41) % keep != 0:
                                continue
                        rocks.append([i, j])
        if rocks.is_empty():
                return
        var rmm := MultiMesh.new()
        rmm.transform_format = MultiMesh.TRANSFORM_3D
        rmm.use_colors = true
        rmm.mesh = _boulder_mesh
        rmm.instance_count = rocks.size()
        for k in rocks.size():
                var c: Array = rocks[k]
                var seed_i := (int(c[0]) * 73856093) ^ (int(c[1]) * 19349663)
                var ang := float(absi(seed_i) % 360) * 0.0174533
                var s := 2.2 + float(absi(seed_i >> 4) % 90) / 10.0
                var gx := (float(c[0]) + 0.5) * sub_m - half_m
                # Honest cell-centre placement (+z is SOUTH, north decreases
                # with j) -- same frame fix as the terrain vertices.
                var gz := (float(c[1]) + 0.5) * sub_m - half_m
                var gyy := _height_at_payload(hs, n, int(c[0]), int(c[1])) * 1000.0
                var basis := Basis(Vector3(0.0, 1.0, 0.0), ang)
                basis = basis.rotated(Vector3(1.0, 0.0, 0.0), float(absi(seed_i >> 9) % 40 - 20) * 0.01745)
                basis = basis.rotated(Vector3(0.0, 0.0, 1.0), float(absi(seed_i >> 12) % 40 - 20) * 0.01745)
                basis = basis.scaled(Vector3(s, s * (0.6 + float(absi(seed_i >> 7) % 60) / 100.0), s))
                rmm.set_instance_transform(k, Transform3D(basis, Vector3(gx, gyy + s * 0.18, gz)))
                var g := 0.30 + float(absi(seed_i >> 16) % 40) / 400.0
                rmm.set_instance_color(k, Color(g, g * 0.97, g * 0.92))
        var mmi := MultiMeshInstance3D.new()
        var rmat := StandardMaterial3D.new()
        rmat.vertex_color_use_as_albedo = true
        rmat.roughness = 0.95
        mmi.multimesh = rmm
        mmi.material_override = rmat
        root.add_child(mmi)


## World placement for a unit/wreck whose offset lies on a neighbour patch.
## Returns false when the patch is not streamed (caller hides the node).
func _place_on_patch(node: Node3D, off: Vector2) -> bool:
        var pk := float(region.get("patch_km", 160.0))
        var pc := _patch_coord_of_offset(off)
        if pc == Vector2i.ZERO:
                return false  # центральный патч: обычный путь вызывающего
        var gx := (int(region.get("cx", 0)) + pc.x + world_w) % world_w
        var gy := clampi(int(region.get("cy", 0)) + pc.y, 0, world_h - 1)
        var key := _patch_key(gx, gy)
        if not _neighbor_nodes.has(key) or not _neighbor_data.has(key):
                return false
        var le := off.x - float(pc.x) * pk
        var ln := off.y - float(pc.y) * pk
        var root: Node3D = _neighbor_nodes[key]["root"]
        var h := _heights_bilinear(_neighbor_data[key], le, ln)
        var world := root.position + Vector3(le * 1000.0, 0.0, -ln * 1000.0)
        node.position = Vector3(
                world.x,
                h * 1000.0 - _curv_drop_m(Vector2(world.x, world.z).length()) + 0.02,
                world.z,
        )
        return true


# ===================== the 3D section (true-scale landscape) =====================
# World units are METRES (true aspect: heights km x1000), +X = east,
# +Z = south, so the horizon and a 2 m rover share one honest scale.

## Screen-constant rover labels/markers: a 2 m machine is invisible from a
## kilometre away, so the marker scales with the camera distance and hides
## when the camera is close enough to see the machine itself.
func _update_surface_markers() -> void:
        if region.is_empty():
                return
        var dist := cam_dist
        var mscale := clampf(dist * 0.045, 2.0, 160.0)
        var show_marker := dist > 90.0
        # Screen-constant text: pixel_size must grow with distance, but the
        # 12 km aerial view needs only ~3% of the frame per label line
        # (0.0011*12000 hit the old 9.0 cap and three base rovers printed
        # one giant garbled pile in the middle of the section).
        var lpix := clampf(dist * 0.0006, 0.015, 3.5)
        for uid in units:
                var info: Dictionary = units[uid]
                var marker: MeshInstance3D = info.get("marker")
                if marker != null:
                        marker.visible = show_marker
                        marker.scale = Vector3(mscale, mscale, mscale)
                var lbl: Label3D = info["label"]
                lbl.pixel_size = lpix
                lbl.position.y = 2.2 + mscale * 1.4


## Per-frame rover motion (owner 2026-12-08: «роверы телепортируются, а не
## ездят»). The snapshot carries the sim's own hop progress (move_from/
## move_to/move_progress/move_delay_total — server truth, no invented
## physics); this animator rides the interpolated render clock between
## snapshot ticks, turns the hull along the hop and spins the wheels by
## the ground actually covered. Machines the camera cannot see are skipped
## entirely (owner: не нужно визуализировать, когда пользователь не видит).
func _animate_surface_units() -> void:
        for uid in units:
                var info: Dictionary = units[uid]
                var node: Node3D = info.get("node")
                if node == null or not node.visible:
                        continue
                var mo: Dictionary = info.get("motion", {})
                if mo.is_empty():
                        continue
                var span: float = float(mo["span"])
                var p_now := clampf(
                        float(mo["p0"]) + (render_tick - float(mo["tick0"])) / span,
                        0.0, 1.0,
                )
                var fo: Vector2 = mo["from"]
                var to: Vector2 = mo["to"]
                var off := fo.lerp(to, p_now)
                var d_m := Vector2(off.x, off.y).length() * 1000.0
                var h := _patch_height_bilinear_at(off.x, off.y)
                node.position = Vector3(
                        off.x * 1000.0,
                        h * 1000.0 - _curv_drop_m(d_m) + 0.02,
                        -off.y * 1000.0,
                )
                # Facing: the model drives along its local +Z (three axles
                # spread along z). Offsets are km (+east, +north); world z is
                # south, so the world-space direction is (dir.x, 0, -dir.y).
                var dir := to - fo
                if dir.length() > 0.01:
                        node.rotation.y = atan2(dir.x, -dir.y)
                # Wheels roll by the ground covered since the previous frame.
                # Visual cap: at research warp one frame can span a whole hop —
                # unclamped "spin" would just strobe (same reason day/night
                # pins above its gate).
                var dp := p_now - float(mo["p_last"])
                mo["p_last"] = p_now
                if dp > 0.0 and dir.length() > 0.01:
                        var spin := clampf(
                                dp * dir.length() * 1000.0 / 0.26, 0.0, 2.5)
                        for w in info.get("wheels", []):
                                w.rotate_object_local(Vector3(0, 1, 0), spin)

func _clear_region() -> void:
        terrain_mesh.mesh = null
        far_mesh.mesh = null
        if _terrain_body != null:
                _terrain_body.queue_free()
                _terrain_body = null
        var mm := MultiMesh.new()
        mm.transform_format = MultiMesh.TRANSFORM_3D
        mm.mesh = BoxMesh.new()
        mm.instance_count = 0
        rock_mmi.multimesh = mm
        base_marker.visible = false
        drone_model.visible = false
        # стриминг: новая планета/участок — узлы соседей и очередь запросов
        # сбрасываются (кэш данных тоже: координаты той же планеты, но
        # честнее перестроить), чтобы не висели патчи чужой местности.
        for key in _neighbor_nodes.keys():
                _neighbor_nodes[key]["root"].queue_free()
        _neighbor_nodes.clear()
        _neighbor_data.clear()
        _neighbor_pending.clear()
        _neighbor_build_queue.clear()


func _patch_height_at(i: int, j: int) -> float:
        var n := int(region.get("n", 256))
        var ci := clampi(i, 0, n - 1)
        var cj := clampi(j, 0, n - 1)
        if region_heights.is_empty() or ci >= region_heights.size():
                return 0.0
        var row: Array = region_heights[ci]
        if cj >= row.size():
                return 0.0
        return float(row[cj])


## Subcell index of a patch-local kilometre offset (+east, +north).
func _subcell_of(e_km: float, n_km: float) -> Vector2i:
        var n := int(region.get("n", 256))
        var i := clampi(int(round(e_km / region_sub_km + n / 2.0 - 0.5)), 0, n - 1)
        var j := clampi(int(round(n / 2.0 - 0.5 - n_km / region_sub_km)), 0, n - 1)
        return Vector2i(i, j)


## Patch-local (+east, +north) kilometre offset of a mining-grid cell.
func _cell_offset_km(gx: int, gy: int) -> Vector2:
        var cx := int(region.get("cx", 0))
        var cy := int(region.get("cy", 0))
        var cell_km := float(region.get("cell_km", 136.0))
        var dx := gx - cx
        if dx > world_w / 2:
                dx -= world_w
        elif dx < -world_w / 2:
                dx += world_w
        return Vector2(float(dx) * cell_km, float(cy - gy) * cell_km)


## Terrain code of a patch subcell (mirror of the mapgen payload's own
## classification; 0 = plains, 1 = hills, 2 = rocks, 3 = cliff, 4 = ice).
func _patch_terrain_code_at(i: int, j: int) -> int:
        if region_terrain.is_empty() or i < 0 or i >= region_terrain.size():
                return 0
        var row: Array = region_terrain[i]
        if j < 0 or j >= row.size():
                return 0
        return clampi(int(row[j]), 0, 4)


func _patch_box_color(i: int, j: int) -> Color:
        # Presentation-only palette (mirror of mapgen._PALETTES): the subcell's
        # terrain code + slope shading from the true-aspect heights, tinted by
        # the ore field where the sim says a deposit lies.
        # N26: `region_pal` carries the BODY's own stops from the payload
        # (chemistry-derived, I-8); an old payload falls back to the mirror.
        var palette := (
                region_pal if not region_pal.is_empty()
                else _landscape_palette(str(region.get("landscape", "rocky")))
        )
        var code := 0
        if not region_terrain.is_empty() and i >= 0 and i < region_terrain.size():
                var row: Array = region_terrain[i]
                if j >= 0 and j < row.size():
                        code = int(row[j])
        var col: Color = palette[2 + clampi(code, 0, 4)]
        # Slope shading from neighbouring subcell heights (km per subcell).
        var dx := (_patch_height_at(i + 1, j) - _patch_height_at(i - 1, j)) * 0.5
        var dz := (_patch_height_at(i, j + 1) - _patch_height_at(i, j - 1)) * 0.5
        var slope := sqrt(dx * dx + dz * dz) / maxf(0.05, region_sub_km)
        # Baked hillshade, strong enough to read at landscape distance (the
        # real-material sun shading alone is too subtle on gentle slopes).
        # 3D-правка (владелец 2026-12-07): контраст усилен (2.2/1.6, диапазон
        # 0.30..1.45) -- прежние 1.4/1.1 сливали склоны в плоскость.
        # «Озёра»-правка (владелец 2026-12-08b): затемнение вогнутостей --
        # дно впадин темнеет, кромка подсвечивается. Окно 8 клеток (~2.8 км):
        # оно ДОЛЖНО быть шире типичной чаши (0.7-12 км), иначе соседи сидят
        # внутри той же чаши и вогнутость равна нулю (диагностика von_diag_*).
        var conc := (
                _patch_height_at(i + 8, j) + _patch_height_at(i - 8, j)
                + _patch_height_at(i, j + 8) + _patch_height_at(i, j - 8)
        ) * 0.25 - _patch_height_at(i, j)
        var shade := clampf(
                0.84 + 2.2 * (dx * 0.6 + dz * 0.5) - 1.6 * slope
                - 3.0 * maxf(conc, 0.0) + 1.2 * maxf(-conc, 0.0),
                0.24, 1.45)
        # Owner 2026-12-08: NO deposit tint here either — the 3D section must
        # not glow like a game pickup; ore reads on the survey chart only.
        return Color(col.r * shade, col.g * shade, col.b * shade)


## Shared per-landscape palettes: [0]=sky zenith, [1]=sky horizon,
## [2..6]=terrain classes (plains, hills, rocks, cliff, ice). One source for
## the sky, the section mesh and the far ring (client mirror of mapgen).
func _landscape_palette(landscape: String) -> Array:
        var terrain: Array
        if landscape == "hot":
                terrain = [
                        Color(0.76, 0.60, 0.42), Color(0.63, 0.45, 0.29),
                        Color(0.49, 0.35, 0.27), Color(0.20, 0.14, 0.12),
                        Color(0.85, 0.88, 0.92),
                ]
        elif landscape == "gas":
                # N24: a gas/ice giant paints as its true self -- banded
                # cloud deck (Jupiter/Saturn ambers for "gas", the cooler
                # cyan-blues for ice giants live under the same class at
                # this resolution); NO surface view exists for these.
                terrain = [
                        Color(0.82, 0.72, 0.55), Color(0.72, 0.60, 0.42),
                        Color(0.63, 0.52, 0.38), Color(0.55, 0.45, 0.33),
                        Color(0.90, 0.86, 0.78),
                ]
        elif landscape == "icy":
                terrain = [
                        Color(0.73, 0.76, 0.80), Color(0.58, 0.63, 0.69),
                        Color(0.43, 0.48, 0.55), Color(0.14, 0.15, 0.18),
                        Color(0.93, 0.96, 1.0),
                ]
        else:
                terrain = [
                        Color(0.72, 0.66, 0.53), Color(0.56, 0.48, 0.33),
                        Color(0.43, 0.41, 0.38), Color(0.18, 0.17, 0.19),
                        Color(0.87, 0.91, 0.95),
                ]
        var sky_top := Color(0.36, 0.44, 0.58)
        var sky_hor := Color(0.82, 0.64, 0.45)
        if landscape == "hot":
                sky_top = Color(0.42, 0.24, 0.12)
                sky_hor = Color(0.88, 0.55, 0.28)
        elif landscape == "icy":
                sky_top = Color(0.30, 0.40, 0.58)
                sky_hor = Color(0.78, 0.86, 0.95)
        return [sky_top, sky_hor] + terrain


## N26 (night 26): the sim paints each body from its own geochemistry, and
## the 5 terrain stops ride the region payload (I-8: the client displays
## only what the sim publishes). An old/legacy payload (no palette key, or
## a null palette on a body the sim has not measured) falls back to the
## per-landscape mirror above.
func _payload_palette(payload: Dictionary, landscape: String) -> Array:
        var stops = payload.get("palette", [])
        if typeof(stops) == TYPE_ARRAY and stops.size() >= 5:
                var base := _landscape_palette(landscape)
                var out := [base[0], base[1]]
                for hx in stops:
                        out.append(Color(str(hx)))
                return out
        return _landscape_palette(landscape)


## N27-B (night 27, TZ-UNIVERSE-REALISM §7 registry row 7): the 3D
## section's sky from the VIEWED BODY's own published palette. The region
## payload carries the body's 5 survey stops (plains/hills/rocks/cliff/
## ice) when the sim has measured its geochemistry; the sky gradient
## derives from them with ONE documented deterministic formula (class-C
## display only, I-8 -- no sim, no snapshot changes):
##   warmth(c) = c.r - c.b   (oxidized/irradiated fines read warm, ices
##                            read cool -- the same red-minus-blue axis
##                            the mineral endmembers live on)
##   horizon  = mean of the TWO WARMEST stops  -- the aerosol-lit haze
##               near the ground carries the crust's warm dust tones
##               (a venusian deck reads cream, a martian one rust);
##   zenith   = mean of the TWO COOLEST stops  -- the deep end of the
##               deck; on the survey ladder those two are always the
##               dark escarpment band and the ice stop (the "darkest /
##               coolest" pair).
## The mean is Color.lerp(a, b, 0.5) applied in ranking order; ties break
## toward the LOWER payload index. No palette key / null / <5 stops /
## malformed hex -> [] and the caller keeps the byte-identical legacy
## per-landscape sky (additive-key convention of TZ-AI-AGENT §8).
func _body_sky_pair(payload: Dictionary) -> Array:
        var stops = payload.get("palette", [])
        if typeof(stops) != TYPE_ARRAY or stops.size() < 5:
                return []
        var cols: Array = []
        for hx in stops:
                var s := str(hx)
                if not s.begins_with("#") or s.length() < 7:
                        return []
                cols.append(Color(s))
        # Top-2 / bottom-2 scan by warmth; strict comparisons keep the
        # earlier index in the slot on ties (deterministic on every replay).
        var warm0 := 0
        var warm1 := 1
        if _warmth(cols[warm1]) > _warmth(cols[warm0]):
                warm0 = 1
                warm1 = 0
        var cool0 := 0
        var cool1 := 1
        if _warmth(cols[cool1]) < _warmth(cols[cool0]):
                cool0 = 1
                cool1 = 0
        for i in range(2, cols.size()):
                var w := _warmth(cols[i])
                if w > _warmth(cols[warm0]):
                        warm1 = warm0
                        warm0 = i
                elif w > _warmth(cols[warm1]):
                        warm1 = i
                if w < _warmth(cols[cool0]):
                        cool1 = cool0
                        cool0 = i
                elif w < _warmth(cols[cool1]):
                        cool1 = i
        return [cols[cool0].lerp(cols[cool1], 0.5), cols[warm0].lerp(cols[warm1], 0.5)]


## The warmth axis of _body_sky_pair (see the formula comment there).
func _warmth(c: Color) -> float:
        return c.r - c.b


## One faceted boulder (flat-shaded displaced sphere, radius ~1): the ore
## outcrop mesh. Built once, instanced per patch with random tilt/scale.
func _make_boulder_mesh() -> ArrayMesh:
        var radial := 7
        var rings := 4
        var verts := PackedVector3Array()
        var norms := PackedVector3Array()
        for ri in rings:
                for si in radial:
                        var s1 := (si + 1) % radial
                        var p00 := _boulder_pt(ri, si, radial, rings)
                        var p10 := _boulder_pt(ri + 1, si, radial, rings)
                        var p01 := _boulder_pt(ri, s1, radial, rings)
                        var p11 := _boulder_pt(ri + 1, s1, radial, rings)
                        if ri > 0:
                                _push_tri(verts, norms, p00, p10, p01)
                        if ri < rings - 1:
                                _push_tri(verts, norms, p01, p10, p11)
        var arrays := []
        arrays.resize(Mesh.ARRAY_MAX)
        arrays[Mesh.ARRAY_VERTEX] = verts
        arrays[Mesh.ARRAY_NORMAL] = norms
        var am := ArrayMesh.new()
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
        return am


func _boulder_pt(ri: int, si: int, radial: int, rings: int) -> Vector3:
        var phi := PI * float(ri) / float(rings)
        var th := TAU * float(si) / float(radial)
        var h := absi(int(ri * 73856093) ^ int((si + ri * 3) * 19349663))
        var r := 0.72 + float(h % 100) / 100.0 * 0.42  # 0.72..1.14: рваный камень
        return Vector3(
                sin(phi) * cos(th) * r, cos(phi) * r, sin(phi) * sin(th) * r
        )


func _push_tri(
        verts: PackedVector3Array, norms: PackedVector3Array,
        a: Vector3, b: Vector3, c: Vector3,
) -> void:
        # Flat shading: one face normal shared by the triangle's three verts
        # (a low-poly rock must not look like a smooth sphere).
        var n := (b - a).cross(c - a)
        if n.length() < 1e-6:
                n = Vector3.UP
        n = n.normalized()
        verts.append_array([a, b, c])
        norms.append_array([n, n, n])


## Shared section/ring material: vertex albedo + world-anchored triplanar
## grain (seamless CPU noise; NoiseTexture2D races frames in headless runs).
## Кэш (владелец 2026-12-07 «проверь оптимизацию»): тайл 256×256 с нормал-
## картой — 200k+ сэмплов шума; раньше он пересобирался для ЦЕНТРА, кольца
## и КАЖДОГО соседнего патча (пакетный рецентр давал сотни мс CPU).
var _terrain_mat: StandardMaterial3D = null


func _make_terrain_material() -> StandardMaterial3D:
        if _terrain_mat != null:
                return _terrain_mat
        var mat := StandardMaterial3D.new()
        mat.vertex_color_use_as_albedo = true
        mat.roughness = 1.0
        # Owner 2026-12-08 (вариант B): НОРМАЛ-КАРТА ОТКЛЮЧЕНА ПОЛНОСТЬЮ.
        # Она ловила каждую ямку как чёрную точку («перестарался с тенями в
        # каждой ямке — теперь вся поверхность в чёрных точках»), два
        # ослабления (1.7 -> 1.25, 2026-12-07) проблему не закрыли. Рельеф
        # теперь несут только геометрия меша (честные километровые октавы)
        # и запечённый hillshade вершинных цветов. Зерно реголита (±18%
        # серого, мягкие вкрапления) остаётся в albedo — без нормалей оно
        # не чернит. World-anchored triplanar не даёт зерну плыть.
        var fn := FastNoiseLite.new()
        fn.seed = 7
        fn.frequency = 0.05
        fn.fractal_octaves = 4
        var fn2 := FastNoiseLite.new()
        fn2.seed = 19
        fn2.frequency = 0.22
        fn2.fractal_octaves = 2
        var img := Image.create(256, 256, false, Image.FORMAT_RGB8)
        for py in 256:
                for px in 256:
                        # Tileable: blend two phase-shifted samples on the seam.
                        var g1 := clampf(0.90 + 0.16 * fn.get_noise_2d(float(px), float(py)), 0.70, 1.08)
                        var g2 := clampf(0.92 + 0.13 * fn2.get_noise_2d(float(px), float(py)), 0.76, 1.10)
                        var v := g1 * g2
                        # Мягкие вкрапления реголита: редкие, контраст небольшой
                        # (лёгкое пятнышко, не дыра); mipmaps усредняют дальние
                        # тексели вместо мерцания одиночных пикселей.
                        var sp := fposmod(sin(float(px * 73 + py * 151)) * 43758.5453, 1.0)
                        if sp > 0.988:
                                v *= 0.90
                        elif sp < 0.008:
                                v *= 1.06
                        var b := int(clampf(v, 0.0, 1.2) * 255.0 / 1.2)
                        img.set_pixel(px, py, Color8(b, b, b))
        img.generate_mipmaps()
        mat.albedo_texture = ImageTexture.create_from_image(img)
        # Godot 4 property names (SpatialMaterial remap warning meant the
        # grain silently didn't apply under 4.7).
        mat.uv1_triplanar = true
        mat.uv1_world_triplanar = true  # world-anchored: grain does not swim
        mat.uv1_scale = Vector3(0.03, 0.03, 0.03)  # ~33 m tiles
        mat.normal_enabled = false  # вариант B (владелец 2026-12-08)
        _terrain_mat = mat
        return mat


## Horizon ring from the sim's coarse far_ring payload (mapgen.region_far_ring):
## a polar grid of the SAME truth continuing the landscape to ~400 km, every
## vertex dropped by the sphere-cap curvature so distant terrain falls below
## the tangent plane — against the sky this reads as a horizon line, not a
## plate edge (owner 2026-12-05).
func _build_far_ring() -> void:
        if far_mesh == null:
                return
        var fr: Dictionary = region.get("far_ring", {})
        if fr.is_empty():
                far_mesh.mesh = null
                return
        # With a streamed ring the neighbours ARE the horizon: their outer
        # edge (204 km at 3x3, 340 km at 5x5) is far beyond the ~90 km
        # horizon of a 700 m eye, so the coarse far ring would only z-fight
        # with them. Drawing it only when no neighbour is loaded also removes
        # the old "skip rings under coverage" index arithmetic that fed
        # zero/misaligned arrays to add_surface_from_arrays (owner error
        # 2026-12-05).
        if not _neighbor_nodes.is_empty():
                far_mesh.mesh = null
                return
        var radii: Array = fr["radii_km"]
        var heights: Array = fr["heights"]
        var codes: Array = fr["codes"]
        var s := int(fr.get("sectors", 96))
        var nr := radii.size()
        if nr == 0 or s <= 0:
                far_mesh.mesh = null
                return
        var landscape := str(region.get("landscape", "rocky"))
        # N26: the ring paints from the BODY's own stops (the same payload
        # palette as the section) -- the per-landscape mirror stays the
        # legacy fallback, so the horizon never swaps hue at the seam.
        var pal := (
                region_pal if not region_pal.is_empty()
                else _landscape_palette(landscape)
        )
        var half_km := float(region.get("patch_km", 160.0)) * 0.5
        var r_out := float(radii[nr - 1])
        var verts := PackedVector3Array()
        var norms := PackedVector3Array()
        var cols := PackedColorArray()
        for ri in nr:
                var rk: float = float(radii[ri])
                var dd := rk * 1000.0
                # Inner ring is sunk 2 m under the section corners (they share
                # the base field, so the seam stays closed without z-fighting).
                var drop := _curv_drop_m(dd) + (2.0 if rk <= half_km * 1.1 else 0.0)
                for sj in s:
                        var a := TAU * float(sj) / float(s)
                        var x := cos(a) * dd
                        var z := sin(a) * dd
                        var h := float(heights[ri][sj])
                        verts.append(Vector3(x, h * 1000.0 - drop, z))
                        norms.append(Vector3(0.0, 1.0, 0.0))
                        var code := int(codes[ri][sj])
                        var col: Color = pal[2 + clampi(code, 0, 4)]
                        # Match the section's baked hillshade: the far ring is
                        # flat-lit otherwise and stands out as a pale band at
                        # the horizon (owner 2026-12-05).
                        var h0 := float(heights[ri][sj])
                        var h1 := float(heights[ri][(sj + 1) % s])
                        var h2 := float(heights[mini(ri + 1, nr - 1)][sj])
                        var shade := clampf(0.86 + 3.0 * ((h1 - h0) + (h2 - h0)), 0.45, 1.10)
                        col = Color(col.r * shade, col.g * shade, col.b * shade)
                        var fade := clampf((rk - half_km) / maxf(1.0, r_out - half_km), 0.0, 1.0)
                        cols.append(col.lerp(Color(0.5, 0.5, 0.52), 0.10 * fade))
        # Every ring can fall under the streamed neighbours (5x5 ring covers
        # the whole far ring): an empty surface is not a mesh — return instead
        # of feeding zero arrays to add_surface_from_arrays (the owner's
        # Godot error "array_len == 0", 2026-12-05).
        if verts.is_empty():
                far_mesh.mesh = null
                return
        var idx := PackedInt32Array()
        for ri in nr - 1:
                for sj in s:
                        var sj1 := (sj + 1) % s
                        var a0 := ri * s + sj
                        var b0 := ri * s + sj1
                        var a1 := (ri + 1) * s + sj
                        var b1 := (ri + 1) * s + sj1
                        idx.append_array([a0, b0, a1, a1, b0, b1])
        var arrays := []
        arrays.resize(Mesh.ARRAY_MAX)
        arrays[Mesh.ARRAY_VERTEX] = verts
        arrays[Mesh.ARRAY_NORMAL] = norms
        arrays[Mesh.ARRAY_COLOR] = cols
        arrays[Mesh.ARRAY_INDEX] = idx
        var am := ArrayMesh.new()
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
        far_mesh.mesh = am
        far_mesh.material_override = _make_terrain_material()


## The centre-patch mesh as a pure function of the region payload: verbatim
## extraction of the historical build loop for the re-centre cache (see
## _region_build_cache) -- same payload in, same ArrayMesh out, so revisiting
## a region skips the ~150k-vertex GDScript rebuild. Cell-centre vertices +
## boundary ring + planet-curvature drop + height-field normals + baked box
## colors, exactly as before the extraction (owner 2026-12-06 frame fix).
func _center_mesh_from_region(n: int, sub_m: float, half_m: float) -> ArrayMesh:
        # VERTEX FRAME FIX (owner 2026-12-06: "камера проваливается в
        # текстуры, ровер проваливается под землю"). The sim samples
        # heights[i][j] at the CELL CENTRE (mapgen: east_km = (i+0.5-n/2)*sub,
        # north_km = (n/2-j-0.5)*sub), and every honest consumer (the
        # bilinear helpers that place machines, the pad and the camera)
        # already used that convention. The mesh did NOT: it drew heights[i]
        # at (i-n/2)*sub -- half a subcell WEST -- and ran the rows the
        # WRONG WAY round the north axis. The drawn surface was therefore a
        # mirrored, half-shifted copy of the data: on any slope the terrain
        # you SEE was metres away from the terrain the math placed machines
        # on -- rovers sank, the camera clamp protected the wrong heights.
        # The vertices now sit at the honest cell centres, with a boundary
        # ring ON the patch edge (clamped edge heights) so the streamed
        # neighbours still meet without a gap.
        var vn := n + 2
        var verts := PackedVector3Array()
        var norms := PackedVector3Array()
        var cols := PackedColorArray()
        verts.resize(vn * vn)
        norms.resize(vn * vn)
        cols.resize(vn * vn)
        for vi in vn:
                for vj in vn:
                        var idx := vi * vn + vj
                        var i := vi - 1  # -1..n (the ring outside the data)
                        var j := vj - 1
                        var ci := clampi(i, 0, n - 1)
                        var cj := clampi(j, 0, n - 1)
                        var h := _patch_height_at(ci, cj)
                        var vx := -half_m if i < 0 else (
                                half_m if i >= n else (float(i) + 0.5) * sub_m - half_m
                        )
                        var vz := -half_m if j < 0 else (
                                half_m if j >= n else (float(j) + 0.5) * sub_m - half_m
                        )
                        verts[idx] = Vector3(
                                vx,
                                # Planet curvature: the far rim of the section
                                # sinks below the horizon (R - sqrt(R^2-d^2)).
                                h * 1000.0 - _curv_drop_m(sqrt(vx * vx + vz * vz)),
                                vz,
                        )
                        # Height-field normal: n = (-dh/dx, 1, -dh/dz). +z is
                        # SOUTH, and the data's north DECREASES with j, so
                        # dh/dz = (h[j+1]-h[j-1]) / (2*sub) with this sign.
                        var dhdx := (_patch_height_at(ci + 1, cj) - _patch_height_at(ci - 1, cj)) \
                                * 1000.0 / (2.0 * sub_m)
                        var dhdz := (_patch_height_at(ci, cj + 1) - _patch_height_at(ci, cj - 1)) \
                                * 1000.0 / (2.0 * sub_m)
                        norms[idx] = Vector3(-dhdx, 1.0, -dhdz).normalized()
                        cols[idx] = _patch_box_color(ci, cj)
        var indices := PackedInt32Array()
        for i in n:
                for j in n:
                        var a := (i + 1) * vn + (j + 1)
                        var b := (i + 2) * vn + (j + 1)
                        var c := (i + 1) * vn + (j + 2)
                        var d := (i + 2) * vn + (j + 2)
                        # Godot front faces are CLOCKWISE seen from above; the
                        # honest frame reverses the old row order, so the
                        # triangles reverse with it ([a,b,c] keeps the same
                        # handedness the old [a,c,b] had on the mirrored frame).
                        indices.append_array([a, b, c, b, d, c])
        var arrays := []
        arrays.resize(Mesh.ARRAY_MAX)
        arrays[Mesh.ARRAY_VERTEX] = verts
        arrays[Mesh.ARRAY_NORMAL] = norms
        arrays[Mesh.ARRAY_COLOR] = cols
        arrays[Mesh.ARRAY_INDEX] = indices
        var am := ArrayMesh.new()
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
        return am


func _build_region() -> void:
        if region.is_empty() or region_heights.is_empty():
                return
        var n := int(region.get("n", 256))
        var sub_m := region_sub_km * 1000.0  # metres per subcell (true aspect)
        var half_m := float(n) * 0.5 * sub_m
        # PHASE 4 night perf (owner "подумай над оптимизацией"): the centre
        # mesh + its trimesh collider are PURE functions of the payload
        # (heights + terrain codes + cell size). Revisiting a region reused
        # to re-derive ~150k vertices in GDScript plus a 295k-triangle
        # collider; the LRU cache below returns the built pair instead.
        # Boulders and the far ring below still rebuild every time.
        var cache_key := "%d|%d|%d|%d" % [
                region_heights.hash(), region_terrain.hash(),
                n, int(round(region_sub_km * 1000000.0)),
        ]
        var am: ArrayMesh = null
        var collider_shape: Shape3D = null
        var cached: Variant = _region_build_cache.get(cache_key)
        if cached != null:
                am = cached["mesh"]
                collider_shape = cached["shape"]
                terrain_mesh.mesh = am
                terrain_mesh.material_override = _make_terrain_material()
        else:
                am = _center_mesh_from_region(n, sub_m, half_m)
                terrain_mesh.mesh = am
                terrain_mesh.material_override = _make_terrain_material()
                collider_shape = am.create_trimesh_shape()
                _region_build_cache[cache_key] = {"mesh": am, "shape": collider_shape}
                _region_cache_order.erase(cache_key)
                _region_cache_order.push_back(cache_key)
                while _region_cache_order.size() > REGION_BUILD_CACHE_CAP:
                        var evict: String = str(_region_cache_order.pop_front())
                        _region_build_cache.erase(evict)
        # Гибрид (выбор владельца 2026-12-06): честный snap машин по высоте
        # ПЛЮС настоящий трисмеш-коллайдер ближнего LOD. Машины ставит
        # аналитика (те же данные, что рисует меш), коллайдер -- страховка:
        # любой физический объект (и физический рейкаст камеры) не может
        # пройти сквозь видимый рельеф центрального патча.
        if _terrain_body != null:
                _terrain_body.queue_free()
                _terrain_body = null
        var body := StaticBody3D.new()
        body.name = "TerrainBody"
        var shape := CollisionShape3D.new()
        shape.shape = collider_shape
        body.add_child(shape)
        surface_root.add_child(body)
        _terrain_body = body
        _build_far_ring()

        # Slope rocks (owner 2026-12-08): terrain-code boulders, neutral
        # grey — «камни пусть будут (на тех планетах, где они есть вообще)».
        # The ore-marker outcrops are REMOVED: fossils are not a game drop;
        # ore reads on the survey chart and in the rover menus only.
        if _boulder_mesh == null:
                _boulder_mesh = _make_boulder_mesh()
        # Owner 2026-12-08: rocks come from the TERRAIN CODES only (hills/
        # rocks/cliff — «камни пусть будут на тех планетах, где они есть»);
        # the ore-marker branch is gone — fossils are not a game drop.
        var rocks := []
        for i in n:
                for j in n:
                        var tcode := _patch_terrain_code_at(i, j)
                        # Terrain codes mirror mapgen/terrain: 1 = hills,
                        # 2+ = rocks/cliff (ice keeps the bare look).
                        var keep := 11 if tcode >= 2 else (
                                23 if tcode == 1 else 37)
                        if (i * 57 + j * 41) % keep != 0:
                                continue
                        rocks.append([i, j])
        var rmm := MultiMesh.new()
        rmm.transform_format = MultiMesh.TRANSFORM_3D
        rmm.use_colors = true
        rmm.mesh = _boulder_mesh
        rmm.instance_count = rocks.size()
        for k in rocks.size():
                var c: Array = rocks[k]
                var seed_i := (int(c[0]) * 73856093) ^ (int(c[1]) * 19349663)
                var ang := float(absi(seed_i) % 360) * 0.0174533
                var s := 2.2 + float(absi(seed_i >> 4) % 90) / 10.0  # 2.2..11 м
                # Honest cell-centre placement (see the vertex frame fix
                # above): +z is SOUTH, the data's north decreases with j.
                var gx := (float(c[0]) + 0.5) * sub_m - half_m
                var gz := (float(c[1]) + 0.5) * sub_m - half_m
                var gyy := _patch_height_at(int(c[0]), int(c[1])) * 1000.0 \
                        - _curv_drop_m(sqrt(gx * gx + gz * gz))
                var basis := Basis(Vector3(0.0, 1.0, 0.0), ang)
                basis = basis.rotated(
                        Vector3(1.0, 0.0, 0.0),
                        float(absi(seed_i >> 9) % 40 - 20) * 0.01745,
                )
                basis = basis.rotated(
                        Vector3(0.0, 0.0, 1.0),
                        float(absi(seed_i >> 12) % 40 - 20) * 0.01745,
                )
                basis = basis.scaled(Vector3(
                        s,
                        s * (0.6 + float(absi(seed_i >> 7) % 60) / 100.0),
                        s,
                ))
                var pos := Vector3(gx, gyy + s * 0.18, gz)  # полузарыт в грунт
                rmm.set_instance_transform(k, Transform3D(basis, pos))
                var g := 0.30 + float(absi(seed_i >> 16) % 40) / 400.0
                rmm.set_instance_color(k, Color(g, g * 0.97, g * 0.92))
        var rmat := StandardMaterial3D.new()
        rmat.vertex_color_use_as_albedo = true
        rmat.roughness = 0.95
        rock_mmi.multimesh = rmm
        rock_mmi.material_override = rmat

        # The landing pad (and the landed probe standing on it) stands in the
        # section when the base is inside it.
        var off := _cell_offset_km(landing_site.x, landing_site.y)
        var half_km := float(region.get("patch_km", 160.0)) * 0.5
        if absf(off.x) <= half_km and absf(off.y) <= half_km:
                var drop := _curv_drop_m(sqrt(pow(off.x * 1000.0, 2.0) + pow(off.y * 1000.0, 2.0)))
                var ground_m := _patch_height_bilinear_at(off.x, off.y) * 1000.0 - drop
                base_marker.visible = true
                base_marker.position = Vector3(
                        off.x * 1000.0,
                        # Bilinear height AT the pad's exact spot: the nearest
                        # vertex can sit tens of metres off the true surface
                        # on slopes (the pad sank into crater-rim hills).
                        ground_m + 0.6,
                        -off.y * 1000.0,
                )
                drone_model.visible = true
                drone_model.position = Vector3(off.x * 1000.0, ground_m + 1.22, -off.y * 1000.0)
        else:
                base_marker.visible = false
                drone_model.visible = false


func _merc_y(lat_deg: float) -> float:
        var rad := deg_to_rad(lat_deg)
        return log(tan(PI / 4.0 + rad / 2.0))


func _layout_map() -> void:
        if map_tex == null:
                return
        var area := _map_area()
        map_view.position = area.position
        map_view.size = area.size
        map_hint.position = Vector2(area.position.x, area.position.y + area.size.y + 10.0)
        map_texture.scale = Vector2(map_zoom, map_zoom)
        var tex_size := map_tex.get_size() * map_zoom
        # Clamp panning so the CHART VIEWPORT is always fully covered: the
        # texture may stick out only where it is clipped, never leave a hole
        # ("провалы под карту").
        map_offset.x = clampf(map_offset.x, minf(0.0, area.size.x - tex_size.x), 0.0)
        map_offset.y = clampf(map_offset.y, minf(0.0, area.size.y - tex_size.y), 0.0)
        map_texture.position = map_offset
        map_markers.position = map_offset


func _sync_map_markers(units_arr: Array, wrecks: Array) -> void:
        if map_tex == null or merc_row_y.size() < world_h:
                return
        var map_w := float(map_tex.get_width())
        for child in map_markers.get_children():
                child.queue_free()
        # Chart coordinates of a mining-grid cell: longitude is linear, the
        # latitude ordinate comes from the precomputed Mercator rows.
        for u in units_arr:
                var x := int(u["x"])
                var y_row := int(u["y"])
                var lon := (float(x) + 0.5) / float(world_w) * 360.0 - 180.0
                var pos := Vector2(
                        (lon + 180.0) / 360.0 * map_w * map_zoom,
                        merc_row_y[y_row] * map_zoom,
                )
                var dot := ColorRect.new()
                dot.color = Color(0.2, 0.9, 1.0) if bool(u["alive"]) else Color(0.9, 0.15, 0.1)
                var ds: float = 9.0 * clampf(map_zoom, 1.0, 2.2)
                dot.size = Vector2(ds, ds)
                dot.position = pos - dot.size * 0.5
                map_markers.add_child(dot)
                if map_zoom >= 1.0:
                        var lbl := Label.new()
                        lbl.text = "%s %d%%" % [
                                _human_name(str(u["id"])),
                                int(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])),
                        ]
                        lbl.add_theme_font_size_override("font_size", 11)
                        lbl.add_theme_color_override("font_color", Color(0.9, 0.97, 1.0))
                        lbl.position = pos + Vector2(7, -9)
                        map_markers.add_child(lbl)
        for w in wrecks:
                var lon_w := (float(w[0]) + 0.5) / float(world_w) * 360.0 - 180.0
                var pos2 := Vector2(
                        (lon_w + 180.0) / 360.0 * map_w * map_zoom,
                        merc_row_y[int(w[1])] * map_zoom,
                )
                var dot2 := ColorRect.new()
                dot2.color = Color(0.75, 0.12, 0.08)
                var ds2: float = 7.0 * clampf(map_zoom, 1.0, 2.2)
                dot2.size = Vector2(ds2, ds2)
                dot2.position = pos2 - dot2.size * 0.5
                map_markers.add_child(dot2)
        # The depot (landing site) and the selected region (chart view).
        var lon_b := (float(landing_site.x) + 0.5) / float(world_w) * 360.0 - 180.0
        var bpos := Vector2(
                (lon_b + 180.0) / 360.0 * map_w * map_zoom,
                merc_row_y[landing_site.y] * map_zoom,
        )
        var flag := ColorRect.new()
        flag.color = Color(0.95, 0.85, 0.25)
        flag.size = Vector2(8, 8)
        flag.position = bpos - Vector2(4, 4)
        map_markers.add_child(flag)
        if mode == "planet_map" and selected_region.x >= 0 and selected_region.y < merc_row_y.size():
                var lon_r := (float(selected_region.x) + 0.5) / float(world_w) * 360.0 - 180.0
                var rpos := Vector2(
                        (lon_r + 180.0) / 360.0 * map_w * map_zoom,
                        merc_row_y[selected_region.y] * map_zoom,
                )
                var frame := ColorRect.new()
                frame.color = Color(0.2, 0.95, 0.9, 0.9)
                var fs: float = 14.0 * clampf(map_zoom, 1.0, 3.0)
                frame.size = Vector2(fs, 2.0)
                frame.position = rpos - Vector2(fs * 0.5, 1.0)
                map_markers.add_child(frame)
                var frame2 := ColorRect.new()
                frame2.color = Color(0.2, 0.95, 0.9, 0.9)
                frame2.size = Vector2(2.0, fs)
                frame2.position = rpos - Vector2(1.0, fs * 0.5)
                map_markers.add_child(frame2)
                var rlbl := Label.new()
                rlbl.text = "участок"
                rlbl.add_theme_font_size_override("font_size", 11)
                rlbl.add_theme_color_override("font_color", Color(0.2, 0.95, 0.9))
                rlbl.position = rpos + Vector2(9, -7)
                map_markers.add_child(rlbl)


func _on_snapshot(d: Dictionary) -> void:
        if map_tex == null:
                return
        paused = bool(d.get("paused", false))
        tps = float(d.get("tps", 20.0))
        multiplier = float(d.get("multiplier", 60.0))
        # N36: единый живой тик — снапшот участка несёт ГЛОБАЛЬНЫЙ тик сима;
        # раньше sim_tick обновлялся только космо-снапшотами, и возвращение
        # в космос / сводку читало отстающий источник.
        sim_tick = int(d["tick"])
        # PHASE 8: the AI agents' thoughts ride the snapshot (additive key).
        var agents_arr: Array = d.get("agents", [])
        if not agents_arr.is_empty():
                _ai_agents = agents_arr
                _ai_agents_ever = true
        elif _ai_agents_expected():
                _ai_agents = []
        # §58.9: the chat state rides the additive ai_chat key (N25-C: the
        # key may be absent between changes -- null keeps the previous).
        _on_ai_chat_blocks(d.get("ai_chat"))
        # N25: the per-agent binding NAMES ride the agents block; the key
        # list + the honest notice ride the api_keys block.
        _ai_agents_updated()
        _on_api_keys_block(d.get("api_keys", {}))
        btn_pause.text = "Продолжить" if paused else "Пауза"
        hud_time.text = "Год %s" % fmt_years(float(d["tick"]) / TICKS_PER_YEAR)
        slider_label.text = "×%s · %s" % [_fmt_mult(multiplier), _rate_line()]
        # Честная скорость работает и на поверхности: снапшоты участка несут
        # глобальный тик сима (см. _measure_honest_rate).
        _measure_honest_rate(float(int(d["tick"])))
        # N31-A: живое уведомление шлюза важнее текущего статуса (6 с окно).
        if Time.get_ticks_msec() >= _gw_notice_until:
                hud_status.text = "%s — %s · %s" % [
                        str(d.get("star_name", "")), str(d.get("planet_name", "")),
                        "ПАУЗА" if paused else "идёт",
                ]
        var ov_server := bool(d.get("overloaded", false))
        if ov_server or _overloaded():
                # Первичный детектор — серверный флаг (владелец 2026-12-08:
                # предупреждение вылезало почти никогда); приоритет над
                # презентационными пинами, потому что это actionable.
                # N36: шлюз теперь публикует ИЗМЕРЕННЫЙ темп (real_ticks_s,
                # тики/с за окно) — раньше печаталось real_tps × multiplier,
                # что честно, только пока шлюз держит stride == multiplier;
                # когда stride урезан (кост-кэп/бюджет варпа), формула
                # врала вверх на порядки при честных ~0.005 лет/с.
                var real_yps := _honest_rate_of(d, tps, multiplier)
                hud_warp.text = "⚠ ПК не тянет: реально %.2f лет/с из %.1f" % [
                        real_yps, _rate_per_sec(),
                ]
        elif not _surface_anim_on():
                hud_warp.text = "⏩ варп · сутки остановлены (презентация)"
        elif not _orbit_anim_on():
                hud_warp.text = "⏩ варп · орбиты статичны"
        else:
                hud_warp.text = ""
        map_title.text = "%s — карта поверхности" % str(d.get("planet_name", ""))
        _last_units = d["units"]
        _last_wrecks = d.get("wrecks", [])
        _last_hop_menus = d.get("hop_menus", {})
        if mode == "planet_map":
                _sync_map_markers(_last_units, _last_wrecks)

        # 3D section: rovers/wrecks inside the section stand on its terrain;
        # anything outside it is simply not drawn here (the chart shows all).
        var half_km := float(region.get("patch_km", 160.0)) * 0.5
        var seen := {}
        for u in d["units"]:
                var uid := str(u["id"])
                seen[uid] = true
                if not units.has(uid):
                        _mk_unit(uid)
                var info: Dictionary = units[uid]
                var ux := int(u["x"])
                var uy := int(u["y"])
                var off := _cell_offset_km(ux, uy)
                if region.is_empty() or absf(off.x) > half_km or absf(off.y) > half_km:
                        # вне центрального патча: пробуем соседний из стрима
                        if region.is_empty() or not _place_on_patch(info["node"], off):
                                info["node"].visible = false
                        else:
                                info["node"].visible = true
                else:
                        info["node"].visible = true
                        # Bilinear height at the machine's exact spot (see
                        # _patch_height_bilinear_at): nearest-vertex placement
                        # buried rovers into slopes up to tens of metres.
                        var h := _patch_height_bilinear_at(off.x, off.y)
                        var d_m := sqrt(pow(off.x * 1000.0, 2.0) + pow(off.y * 1000.0, 2.0))
                        info["node"].position = Vector3(
                                off.x * 1000.0,
                                h * 1000.0 - _curv_drop_m(d_m) + 0.02,
                                -off.y * 1000.0
                        )
                # Smooth driving (owner 2026-12-08: «роверы телепортируются,
                # а не ездят»): the sim truth now carries move_from/move_to/
                # move_progress/move_delay_total (server-side hop progress).
                # The per-frame animator rides the interpolated render clock
                # between snapshot ticks; when the hop leaves the central
                # patch (or wraps the antimeridian) we snap instead of
                # inventing a path.
                var mf = u.get("move_from")
                if mf != null and bool(u.get("alive", false)):
                        var mto = u.get("move_to")
                        var mprog := float(u.get("move_progress", 1.0))
                        if mto != null and mprog < 1.0 and not region.is_empty():
                                var fo := _cell_offset_km(int(mf[0]), int(mf[1]))
                                var to := _cell_offset_km(int(mto[0]), int(mto[1]))
                                var cell_km := float(region.get("cell_km", 136.0))
                                if absf(fo.x) <= half_km and absf(fo.y) <= half_km \
                                                and absf(to.x) <= half_km and absf(to.y) <= half_km \
                                                and (to - fo).length() <= 2.5 * cell_km:
                                        info["motion"] = {
                                                "from": fo, "to": to, "p0": mprog,
                                                "tick0": float(d["tick"]),
                                                "span": maxf(1.0, float(u.get("move_delay_total", 1.0))),
                                                "p_last": mprog,
                                        }
                                else:
                                        info.erase("motion")
                        else:
                                info.erase("motion")
                else:
                        info.erase("motion")
                var state := str(u["state"])
                var col := Color(0.2, 0.75, 1.0)
                if state == "mining":
                        col = Color(1.0, 0.55, 0.1)
                elif state == "moving":
                        col = Color(0.3, 0.9, 0.5)
                elif state == "returning":
                        col = Color(1.0, 0.9, 0.2)
                elif state == "waiting":
                        col = Color(0.65, 0.65, 0.75)
                if not bool(u["alive"]):
                        col = Color(0.8, 0.15, 0.1)
                info["mat"].albedo_color = col
                info["mat"].emission = col
                info["marker_mat"].albedo_color = col
                info["marker_mat"].emission = col
                var epct := int(round(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])))
                var fuel := int(float(u.get("fuel_kg", 0.0)))
                info["label"].text = "%s E%d%% топл%d" % [uid, epct, fuel]
        for uid in units.keys():
                # Entries flagged "local" (evidence/demo machines parked by the
                # verify or shot harness) are not server truth: keep them.
                if not seen.has(uid) and not bool(units[uid].get("local", false)):
                        units[uid]["node"].queue_free()
                        units.erase(uid)

        var flux: float = float(d["sun_flux"])
        last_sun_flux = flux  # the evidence harness waits for daylight with it
        var ang: float = float(d.get("sun_angle_rad", 0.0))
        # The sim's sun angle is the day phase (elevation = sin(phase)):
        # light the section like the planet's own sun, warm and low. Keep
        # the exposure sane: the survey palette is already a daylight tan.
        # At night a cool "starlight" fill keeps the relief readable (the
        # rovers' telemetry shows the real darkness; class-C presentation).
        # The evidence harness can pin noon (evidence_noon) for close-ups of
        # planets currently on their night side.
        if bool(evidence_noon):
                # Pinned noon for evidence close-ups (night-side planets).
                sun.light_color = Color(1.0, 0.93, 0.82)
                sun.light_energy = 1.0
                sun.rotation = Vector3(-0.9, 0.6, 0)
                env.ambient_light_energy = 0.5
                env.ambient_light_color = Color(0.55, 0.52, 0.47)
        elif not _surface_anim_on():
                # Presentation illumination above x100 (=1.4 days/s): the
                # day/night strobe crosses a sol in under a second, so light
                # pins to a stable daytime fill (owner 2026-12-05). The
                # rovers' state stays honest. NOTE: no hud_warp write here —
                # the snapshot handler owns that line (owner 2026-12-08: this
                # write used to stomp the overload warning).
                sun.light_color = Color(1.0, 0.93, 0.82)
                sun.light_energy = 1.0
                sun.rotation = Vector3(-0.9, 0.6, 0)
                env.ambient_light_energy = 0.5
                env.ambient_light_color = Color(0.55, 0.52, 0.47)
        elif flux < 0.12:
                # Night: a cool starlight fill from ABOVE (the old -1.0 rad
                # pitched the light from UNDER the terrain: top faces got
                # nothing, the scene went pitch black and the shadow map drew
                # blocky squares — owner screenshot 2026-12-05). A low sun
                # elevation keeps the relief readable at 60x, where one sol
                # is ~1.2 real seconds and the owner crosses nights constantly.
                sun.light_color = Color(0.62, 0.70, 0.90)
                sun.light_energy = 0.90
                sun.rotation = Vector3(-0.35, 0.6, 0)
                env.ambient_light_energy = 0.60
                env.ambient_light_color = Color(0.26, 0.31, 0.46)
        else:
                sun.light_color = Color(1.0, 0.93, 0.82)
                sun.light_energy = 0.2 + flux * 0.85
                var elev := asin(clampf(sin(ang), 0.08, 1.0))
                sun.rotation = Vector3(-elev, 0.6, 0)
                env.ambient_light_energy = 0.5
                env.ambient_light_color = Color(0.55, 0.52, 0.47)
        sun.position = Vector3(0, 3000, 0)
        # The sky must follow the SAME light the branches above chose: when
        # the day/night animation is gated off (or pinned for evidence), feed
        # the sky a full-day flux instead of the real strobing one — otherwise
        # _update_sky_flux silently overrode the presentation pin.
        var sky_flux := flux
        if bool(evidence_noon) or not _surface_anim_on():
                sky_flux = 1.0
        _update_sky_flux(sky_flux, ang)
        _sync_wrecks(d.get("wrecks", []))
        var txt := ""
        var stored: Dictionary = d["stored_kg"]
        var kinds := stored.keys()
        kinds.sort()
        for k in kinds:
                txt += "%s %.0f кг   " % [str(k), float(stored[k])]
        txt += "\n"
        for u in d["units"]:
                var epct := int(round(100.0 * float(u["energy_kwh"]) / float(u["battery_kwh"])))
                var fpct := int(round(100.0 * float(u.get("fuel_kg", 0.0)) / maxf(1.0, float(u.get("fuel_cap_kg", 1.0)))))
                # N44 (canon §15.3): the rover's cryo drift lines — the sim
                # publishes the live passive rate and the vented counter on
                # every unit with a cryo tank (None = the VON_CRYO gate is
                # off; the line prints nothing — I-8: published data only).
                var drift_s := ""
                var drift_v = u.get("drift_kg_day")
                if drift_v != null:
                        drift_s = " · дрейф %.1f кг/сут (выкип. %.0f кг)" % [
                                float(drift_v), float(u.get("boiled_kg", 0.0)),
                        ]
                # N46 (canon §17.6): the designed ZBO block's duty line —
                # additive keys the sim publishes ONLY for a rover whose
                # design booked the 20-K unit (None = no block / gate off:
                # the line prints nothing; I-8 again).
                var zbo_on = u.get("cooler_on")
                if zbo_on != null:
                        drift_s += " · ZBO %s (лифт %.0f Вт, нагр %.0f Вт)" % [
                                ("вкл" if bool(zbo_on) else "пауза"),
                                float(u.get("zbo_lift_w", 0.0)),
                                float(u.get("zbo_draw_w", 0.0)),
                        ]
                txt += "%s · %-9s · E %d%% · топл %d%%%s · груз %.0f/%.0f кг · добыто %.0f кг\n" % [
                        str(u["id"]), str(u["state"]), epct, fpct, drift_s, float(u["cargo_kg"]),
                        float(u["cargo_cap_kg"]), float(u["mined_total_kg"]),
                ]
        # The owner's dimension question (2026-12-05): show the real speed.
        var cell_km := float(region.get("cell_km", 0.0))
        if cell_km > 0.0:
                # N31-C (C1-8): «≈ X ч пути» counted on a client-side flat
                # 5 km/h while the sim's pace is terrain-dependent (plains
                # 5, hills 3, rocks 1.5 km/h) -- a client-invented number
                # (I-8 drift). The honest label names the PLAINS reference
                # and the cell scale; the crossing time rides the unit's
                # own move telemetry (move_delay_total), not a guess.
                txt += "Ровер: 5 км/ч — темп по равнине (реальный зависит от рельефа) · клетка %.0f км\n" % [
                        cell_km,
                ]
        hud_info.text = txt
        # N26-D (меню процесса): поверхностный снапшот — тот же кэш
        # (real_tps/overloaded/seed/multiplier): меню честно показывает темп
        # и в режиме 3D-участка, где space-снапшоты не приходят.
        if process_menu != null:
                process_menu.note_snapshot(d)


func _clear_units() -> void:
        for uid in units.keys():
                units[uid]["node"].queue_free()
        units.clear()


func _clear_wrecks() -> void:
        for key in wreck_nodes.keys():
                wreck_nodes[key].queue_free()
        wreck_nodes.clear()


func _sync_wrecks(wrecks: Array) -> void:
        # Wrecks stand in the 3D section when their cell is inside it (the same
        # section-local mapping as the units); the chart shows them as dots.
        var half_km := float(region.get("patch_km", 160.0)) * 0.5
        var seen := {}
        for w in wrecks:
                var key := "%d|%d" % [int(w[0]), int(w[1])]
                seen[key] = true
                if not wreck_nodes.has(key):
                        # A dead rover: a scorched hull plate + torn fragments,
                        # half-buried, tilted (owner 2026-12-05: не «кубики»). 
                        var holder := Node3D.new()
                        var mat := StandardMaterial3D.new()
                        mat.albedo_color = Color(0.30, 0.24, 0.20)
                        mat.metallic = 0.25
                        mat.roughness = 0.9
                        var dark := StandardMaterial3D.new()
                        dark.albedo_color = Color(0.16, 0.13, 0.11)
                        dark.roughness = 0.95
                        # основной корпус: покорёженная плита
                        var hull := MeshInstance3D.new()
                        var hull_mesh := BoxMesh.new()
                        hull_mesh.size = Vector3(1.7, 0.16, 0.95)
                        hull.mesh = hull_mesh
                        hull.material_override = mat
                        hull.position = Vector3(0.0, 0.05, 0.0)
                        hull.rotation = Vector3(0.16, 0.5, 0.24)
                        holder.add_child(hull)
                        # обрывки: рама и колёсная пара
                        for part in 3:
                                var mesh := MeshInstance3D.new()
                                var box := BoxMesh.new()
                                box.size = Vector3(0.7, 0.18, 0.4)
                                mesh.mesh = box
                                mesh.material_override = dark if part % 2 == 0 else mat
                                mesh.position = Vector3(
                                        float(part - 1) * 0.55,
                                        0.02 + float(part % 2) * 0.10,
                                        float((part * 7) % 5 - 2) * 0.16,
                                )
                                mesh.rotation = Vector3(0.2 * part, 0.6 * part, 0.3 * part)
                                holder.add_child(mesh)
                        holder.rotation.y = float(key.hash() % 360) * 0.01745
                        wreck_root.add_child(holder)
                        wreck_nodes[key] = holder
                var off := _cell_offset_km(int(w[0]), int(w[1]))
                if region.is_empty() or absf(off.x) > half_km or absf(off.y) > half_km:
                        if region.is_empty() or not _place_on_patch(wreck_nodes[key], off):
                                wreck_nodes[key].visible = false
                                continue
                        wreck_nodes[key].visible = true
                else:
                        wreck_nodes[key].visible = true
                        var h := _patch_height_bilinear_at(off.x, off.y)
                        var d_m := sqrt(pow(off.x * 1000.0, 2.0) + pow(off.y * 1000.0, 2.0))
                        wreck_nodes[key].position = Vector3(
                                off.x * 1000.0,
                                h * 1000.0 - _curv_drop_m(d_m) + 0.02,
                                -off.y * 1000.0
                        )
        for key in wreck_nodes.keys():
                if not seen.has(key):
                        wreck_nodes[key].queue_free()
                        wreck_nodes.erase(key)


func _mk_unit(uid: String) -> void:
        # A realistic ~2 m planetary rover: six wheels on rocker bars, a
        # warm-white chassis, a camera mast, a solar panel and a high-gain
        # dish. Only the beacon light carries the state colour; the machine
        # itself stays machine-coloured (owner: rovers must be realistic).
        var node := Node3D.new()
        var white := StandardMaterial3D.new()
        white.albedo_color = Color(0.80, 0.80, 0.76)
        white.metallic = 0.35
        white.roughness = 0.45
        var dark := StandardMaterial3D.new()
        dark.albedo_color = Color(0.10, 0.10, 0.11)
        dark.roughness = 0.9
        var panel_mat := StandardMaterial3D.new()
        panel_mat.albedo_color = Color(0.05, 0.07, 0.22)
        panel_mat.metallic = 0.85
        panel_mat.roughness = 0.2

        var chassis := MeshInstance3D.new()
        var chassis_mesh := BoxMesh.new()
        chassis_mesh.size = Vector3(1.35, 0.38, 0.95)
        chassis.mesh = chassis_mesh
        chassis.material_override = white
        chassis.position = Vector3(0, 0.64, 0)
        node.add_child(chassis)

        var wheel_mesh := CylinderMesh.new()
        wheel_mesh.top_radius = 0.26
        wheel_mesh.bottom_radius = 0.26
        wheel_mesh.height = 0.18
        var wheels := []  # refs for the roll animation (owner 2026-12-08)
        for wx in [-0.62, 0.62]:
                for wz in [-0.52, 0.0, 0.52]:
                        var wheel := MeshInstance3D.new()
                        wheel.mesh = wheel_mesh
                        wheel.material_override = dark
                        wheel.rotation = Vector3(0, 0, PI / 2.0)
                        wheel.position = Vector3(wx, 0.26, wz)
                        node.add_child(wheel)
                        wheels.append(wheel)
                        # Rocker bar from the wheel top to the chassis side.
                        var bar := MeshInstance3D.new()
                        var bar_mesh := BoxMesh.new()
                        bar_mesh.size = Vector3(0.06, 0.06, 0.56)
                        bar.mesh = bar_mesh
                        bar.material_override = white
                        bar.position = Vector3(wx * 0.82, 0.46, wz * 0.5)
                        node.add_child(bar)

        var panel := MeshInstance3D.new()
        var panel_mesh := BoxMesh.new()
        panel_mesh.size = Vector3(1.18, 0.04, 0.82)
        panel.mesh = panel_mesh
        panel.material_override = panel_mat
        panel.position = Vector3(0, 0.87, 0.02)
        panel.rotation = Vector3(-0.10, 0, 0)
        node.add_child(panel)

        var mast := MeshInstance3D.new()
        var mast_mesh := CylinderMesh.new()
        mast_mesh.top_radius = 0.04
        mast_mesh.bottom_radius = 0.05
        mast_mesh.height = 0.66
        mast.mesh = mast_mesh
        mast.material_override = white
        mast.position = Vector3(0.34, 1.16, -0.28)
        node.add_child(mast)
        var head := MeshInstance3D.new()
        var head_mesh := BoxMesh.new()
        head_mesh.size = Vector3(0.26, 0.13, 0.14)
        head.mesh = head_mesh
        head.material_override = white
        head.position = Vector3(0.34, 1.52, -0.28)
        node.add_child(head)
        for lx in [-0.06, 0.06]:
                var lens := MeshInstance3D.new()
                var lens_mesh := CylinderMesh.new()
                lens_mesh.top_radius = 0.03
                lens_mesh.bottom_radius = 0.03
                lens_mesh.height = 0.05
                lens.mesh = lens_mesh
                lens.material_override = dark
                lens.rotation = Vector3(PI / 2.0, 0, 0)
                lens.position = Vector3(0.34 + lx, 1.52, -0.36)
                node.add_child(lens)

        var dish := MeshInstance3D.new()
        var dish_mesh := CylinderMesh.new()
        dish_mesh.top_radius = 0.20
        dish_mesh.bottom_radius = 0.05
        dish_mesh.height = 0.05
        dish.mesh = dish_mesh
        dish.material_override = white
        dish.position = Vector3(-0.42, 1.12, 0.30)
        dish.rotation = Vector3(-0.6, 0.4, 0)
        node.add_child(dish)

        # State beacon on the mast top (the only state-coloured part).
        var beacon := MeshInstance3D.new()
        var beacon_mesh := SphereMesh.new()
        beacon_mesh.radius = 0.07
        beacon_mesh.height = 0.14
        beacon.mesh = beacon_mesh
        var beacon_mat := StandardMaterial3D.new()
        beacon_mat.albedo_color = Color(0.2, 0.75, 1.0)
        beacon_mat.emission_enabled = true
        beacon_mat.emission = Color(0.2, 0.75, 1.0)
        beacon_mat.emission_energy_multiplier = 2.0
        beacon.material_override = beacon_mat
        beacon.position = Vector3(0.34, 1.62, -0.28)
        node.add_child(beacon)

        # Far marker: a screen-constant diamond so the rover reads from a
        # kilometre away (hidden when the camera is close enough for the
        # machine itself).
        var marker := MeshInstance3D.new()
        var marker_mesh := QuadMesh.new()
        marker_mesh.size = Vector2(1.0, 1.0)
        marker.mesh = marker_mesh
        var marker_mat := StandardMaterial3D.new()
        marker_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        marker_mat.albedo_color = Color(0.2, 0.75, 1.0)
        marker_mat.emission_enabled = true
        marker_mat.emission = Color(0.2, 0.75, 1.0)
        marker_mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
        marker_mat.billboard_keep_scale = true
        marker.material_override = marker_mat
        marker.position = Vector3(0, 2.6, 0)
        node.add_child(marker)

        var label := Label3D.new()
        label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
        label.pixel_size = 0.5
        label.modulate = Color(1, 1, 1, 0.95)
        label.outline_size = 6
        label.position = Vector3(0, 3.4, 0)
        label.text = uid
        node.add_child(label)
        unit_root.add_child(node)
        units[uid] = {
                "node": node, "mat": beacon_mat, "marker_mat": marker_mat,
                "label": label, "marker": marker, "wheels": wheels,
        }


# ===================== меню-сводка (владелец 2026-12-06) =====================
# Полноэкранная панель ЗАМЕЩАЕТ 3D-визуализацию: сводка «кто куда летит,
# что происходит» + генеалогическое древо всех дронов (живые и погибшие) с
# карточкой каждого (техпаспорт / маршрут / семья / биография). Выбор
# владельца: пауза ТОЛЬКО РЕНДЕРА — симуляция тикает в гейтвее, меню
# показывает живые данные; при закрытии вид продолжается по таймлайну.

func _build_summary_menu() -> void:
        summary_layer = CanvasLayer.new()
        # Слой ВЫШЕ hud_root (10): раньше счётчик годов, слайдер скорости и
        # инфо-панели HUD рисовались ПОВЕРХ сводки и смешивались с её шапкой
        # (владелец 2026-12-07, скриншоты).
        summary_layer.layer = 20
        add_child(summary_layer)
        summary_panel = Control.new()
        summary_panel.anchor_right = 1.0
        summary_panel.anchor_bottom = 1.0
        summary_panel.visible = false
        # STOP: открытое меню заменяет собой весь ввод 3D-сцены.
        summary_panel.mouse_filter = Control.MOUSE_FILTER_STOP
        summary_layer.add_child(summary_panel)
        var bg := ColorRect.new()
        bg.color = Color(0.02, 0.03, 0.06, 1.0)
        bg.anchor_right = 1.0
        bg.anchor_bottom = 1.0
        bg.mouse_filter = Control.MOUSE_FILTER_STOP
        summary_panel.add_child(bg)

        var root := VBoxContainer.new()
        root.set_anchors_preset(Control.PRESET_FULL_RECT)
        root.offset_left = 12
        root.offset_top = 8
        root.offset_right = -12
        root.offset_bottom = -8
        root.add_theme_constant_override("separation", 6)
        summary_panel.add_child(root)

        var head := HBoxContainer.new()
        head.add_theme_constant_override("separation", 12)
        root.add_child(head)
        var title := Label.new()
        title.text = "СВОДКА МИССИИ"
        title.add_theme_font_size_override("font_size", 22)
        title.add_theme_color_override("font_color", COL_TEXT)
        head.add_child(title)
        var spacer := Control.new()
        spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        head.add_child(spacer)
        # N26-D (ночь 26, владелец: «потрудись над удобством слежения за
        # процессом»): второй вход в МЕНЮ ПРОЦЕССА — всегда видимый, в шапке
        # Сводки (первый остаётся в подвале ИИ-чата рядом с API-КЛЮЧИ).
        var process_menu_hdr_btn := _mk_button("МЕНЮ ПРОЦЕССА", _on_process_menu_btn)
        process_menu_hdr_btn.tooltip_text = (
                "Темп и здоровье прогона, флот, вехи и события — одним экраном")
        head.add_child(process_menu_hdr_btn)
        # N26-C (TZ-SIM-MENU): кнопка «МЕНЮ СИМУЛЯЦИЙ» — переход к перезапуску
        # с параметрами и параллельным прогонам (вся логика — sim_menu.gd).
        # Рядом с «Закрыть» — всегда виден в шапке Сводки.
        sim_menu_btn = _mk_button("МЕНЮ СИМУЛЯЦИЙ", _on_sim_menu_btn)
        sim_menu_btn.tooltip_text = (
                "Перезапуск симуляции с параметрами Вселенной (сид, галактика, "
                + "звёзды) и параллельные прогоны")
        head.add_child(sim_menu_btn)
        head.add_child(_mk_button("Закрыть (Esc)", _on_summary_close))
        # Мета-строка ПОД заголовком (владелец 2026-12-08: зажатая inline-года
        # строка читалась как наложение на шапку; своя строка — чистая
        # иерархия и никакого смешивания).
        summary_year = Label.new()
        summary_year.add_theme_font_size_override("font_size", 13)
        summary_year.add_theme_color_override("font_color", COL_SEC)
        summary_year.text = ""
        root.add_child(summary_year)

        var cols := HBoxContainer.new()
        cols.size_flags_vertical = Control.SIZE_EXPAND_FILL
        cols.add_theme_constant_override("separation", 8)
        root.add_child(cols)

        # Колонка 1: кто куда летит (живые данные lineage_info ~1 Гц).
        # N25 (owner 2026-12-18: «в сводке миссии обещанная кнопка чертежа
        # не существует»): каждая строка корабля — настоящая Control-
        # строка со СВОЕЙ кнопкой «ЧЕРТЁЖ» (раньше строка была текстом в
        # RichTextLabel и кнопки туда физически не влезали). Путь тот же,
        # что у карточки флота HUD: _on_blueprint_btn(sid).
        var flights_box := _summary_column(cols, "ПОЛЁТЫ И СОСТОЯНИЕ", 360.0)
        # N26-D (эргономика сводки, владелец 2026-12-19): длинная секция
        # полётов сворачивается одной кнопкой в узкую колонку — место
        # отдают древу, карточке и событиям; состояние живёт в
        # summary_flights_collapsed (хук ниже, в блоке N26-D).
        summary_flights_toggle = Button.new()
        summary_flights_toggle.text = "▾ список полётов"
        summary_flights_toggle.flat = true
        summary_flights_toggle.add_theme_font_size_override("font_size", 12)
        summary_flights_toggle.add_theme_color_override("font_color", COL_SEC)
        summary_flights_toggle.pressed.connect(_on_summary_flights_toggle)
        flights_box.add_child(summary_flights_toggle)
        summary_rows_scroll = ScrollContainer.new()
        summary_rows_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        summary_rows_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
        flights_box.add_child(summary_rows_scroll)
        summary_rows_v = VBoxContainer.new()
        summary_rows_v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        summary_rows_v.add_theme_constant_override("separation", 1)
        summary_rows_scroll.add_child(summary_rows_v)

        # Колонка 2: генеалогическое древо (все юниты: живые + погибшие).
        var tree_box := _summary_column(cols, "ГЕНЕАЛОГИЧЕСКОЕ ДРЕВО", 320.0)
        summary_tree = Tree.new()
        summary_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
        summary_tree.add_theme_font_size_override("font_size", 12)
        summary_tree.item_selected.connect(_on_tree_selected)
        tree_box.add_child(summary_tree)

        # Колонка 3: карточка юнита + лента событий.
        var card_box := _summary_column(cols, "КАРТОЧКА ЮНИТА", 380.0)
        # N25: карточка выбранного юнита тоже открывает чертёж — кнопка
        # под заголовком колонки (владелец 2026-12-18: кнопка в сводке
        # миссии). Неактивна без выбора и для погибших (телеметрии нет).
        # N26-A: тот же единый квадратный глиф, что и везде (было
        # «ЧЕРТЁЖ ЮНИТА»).
        summary_card_btn = _mk_button(BP_BTN_GLYPH, _on_summary_card_bp_btn)
        summary_card_btn.add_theme_font_size_override("font_size", 13)
        summary_card_btn.disabled = true
        summary_card_btn.tooltip_text = "Чертёж зонда"
        card_box.add_child(summary_card_btn)
        summary_card = RichTextLabel.new()
        summary_card.bbcode_enabled = true
        summary_card.add_theme_font_size_override("normal_font_size", 12)
        summary_card.size_flags_vertical = Control.SIZE_EXPAND_FILL
        summary_card.size_flags_stretch_ratio = 3.0
        card_box.add_child(summary_card)
        _mk_label(card_box, "СОБЫТИЯ (последние)", 12, COL_SEC)
        summary_events = RichTextLabel.new()
        summary_events.bbcode_enabled = true
        summary_events.add_theme_font_size_override("normal_font_size", 12)
        summary_events.size_flags_vertical = Control.SIZE_EXPAND_FILL
        summary_events.size_flags_stretch_ratio = 2.0
        card_box.add_child(summary_events)

        # Колонка 4 (PHASE 8 §58.6): мысли агентов ИИ — что каждый зонд
        # «думает» и что делает. Данные — снимок шлюза (view-only).
        var agents_box := _summary_column(cols, "АГЕНТЫ ИИ", 330.0)
        summary_agents = Tree.new()
        summary_agents.size_flags_vertical = Control.SIZE_EXPAND_FILL
        summary_agents.size_flags_stretch_ratio = 1.0
        summary_agents.add_theme_font_size_override("font_size", 12)
        summary_agents.item_selected.connect(_on_agent_selected)
        agents_box.add_child(summary_agents)
        _mk_label(agents_box, "МЫСЛИ (выберите агента)", 12, COL_SEC)
        agent_thoughts = RichTextLabel.new()
        agent_thoughts.bbcode_enabled = true
        agent_thoughts.add_theme_font_size_override("normal_font_size", 12)
        agent_thoughts.size_flags_vertical = Control.SIZE_EXPAND_FILL
        agent_thoughts.size_flags_stretch_ratio = 2.0
        agents_box.add_child(agent_thoughts)
        # §58.9: the CHAT bridge — чат с внешней нейросетью прямо здесь,
        # без файлов: промпт копируется в буфер, ответ вставляется в поле.
        # Владелец 2026-12-11: кнопка обязана называться plainly и работать
        # без предварительного выбора агента.
        agents_box.add_child(
                _mk_button("РУЧНОЕ УПРАВЛЕНИЕ ИИ (ЧАТ)", _on_ai_chat_btn))

        # Оверлей чата §58.9 поверх сводки — современный LLM-чат (владелец
        # 2026-12-11: «как у современных нейросетей»): тёмная скруглённая
        # панель, шапка со статус-точкой, ПУЗЫРИ сообщений с цветным
        # ролевым кантом, акцентная кнопка отправки, скролл-лента.
        ai_chat_panel = PanelContainer.new()
        ai_chat_panel.add_theme_stylebox_override(
                "panel",
                _chat_style(Color(0.055, 0.062, 0.10, 0.985),
                        Color(0.34, 0.42, 0.62, 0.5), 14, 12))
        ai_chat_panel.anchor_left = 0.08
        ai_chat_panel.anchor_right = 0.92
        ai_chat_panel.anchor_top = 0.06
        ai_chat_panel.anchor_bottom = 0.94
        ai_chat_panel.visible = false
        ai_chat_panel.mouse_filter = Control.MOUSE_FILTER_STOP
        summary_panel.add_child(ai_chat_panel)
        var chat_v := VBoxContainer.new()
        chat_v.add_theme_constant_override("separation", 8)
        ai_chat_panel.add_child(chat_v)
        # -- шапка: статус-точка + заголовок + закрыть
        var chat_head := HBoxContainer.new()
        chat_head.add_theme_constant_override("separation", 8)
        chat_v.add_child(chat_head)
        ai_chat_dot = Label.new()
        ai_chat_dot.text = "●"
        ai_chat_dot.add_theme_font_size_override("font_size", 14)
        ai_chat_dot.add_theme_color_override("font_color", Color(0.36, 0.72, 0.48))
        chat_head.add_child(ai_chat_dot)
        ai_chat_title = Label.new()
        ai_chat_title.add_theme_font_size_override("font_size", 16)
        ai_chat_title.add_theme_color_override("font_color", COL_TEXT)
        ai_chat_title.text = "ЧАТ С АГЕНТОМ"
        ai_chat_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        chat_head.add_child(ai_chat_title)
        chat_head.add_child(_mk_button("✕", _on_ai_chat_close))
        _mk_label(chat_v, "Промпт → буфер обмена → внешняя нейросеть → ответ ниже",
                11, COL_SEC)
        # -- лента пузырей
        ai_chat_scroll = ScrollContainer.new()
        ai_chat_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        ai_chat_scroll.size_flags_stretch_ratio = 1.0
        ai_chat_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
        ai_chat_scroll.add_theme_stylebox_override(
                "panel", _chat_style(Color(0.035, 0.042, 0.07, 1.0),
                        Color(0.24, 0.30, 0.44, 0.4), 10, 6))
        var log_holder := VBoxContainer.new()
        log_holder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        ai_chat_scroll.add_child(log_holder)
        ai_chat_log_v = VBoxContainer.new()
        ai_chat_log_v.add_theme_constant_override("separation", 6)
        ai_chat_log_v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        log_holder.add_child(ai_chat_log_v)
        chat_v.add_child(ai_chat_scroll)
        # -- поле ввода ответа
        _mk_label(chat_v, "Ответ внешней нейросети (можно целиком, с markdown):",
                11, COL_SEC)
        ai_chat_input = TextEdit.new()
        ai_chat_input.custom_minimum_size = Vector2(0, 104)
        ai_chat_input.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
        ai_chat_input.add_theme_font_size_override("font_size", 13)
        ai_chat_input.placeholder_text = "Вставьте ответ нейросети (Ctrl+V)…"
        ai_chat_input.add_theme_stylebox_override(
                "normal", _chat_style(Color(0.07, 0.08, 0.12, 1.0),
                        Color(0.28, 0.34, 0.50, 0.5), 10, 8))
        ai_chat_input.add_theme_stylebox_override(
                "focus", _chat_style(Color(0.07, 0.08, 0.12, 1.0),
                        Color(0.44, 0.52, 0.78, 0.9), 10, 8))
        chat_v.add_child(ai_chat_input)
        # -- футер: промпт + режим ИИ + отправка (акцентная)
        var chat_btns := HBoxContainer.new()
        chat_btns.add_theme_constant_override("separation", 8)
        chat_v.add_child(chat_btns)
        chat_btns.add_child(_chat_accent_button(
                "КОПИРОВАТЬ ПРОМПТ", _on_ai_chat_copy_prompt,
                Color(0.13, 0.20, 0.30), Color(0.55, 0.78, 0.97)))
        ai_chat_mode_btn = _chat_accent_button(
                "РЕЖИМ ИИ: ВЫКЛ", _on_ai_chat_mode_btn,
                Color(0.09, 0.10, 0.14), COL_SEC)
        chat_btns.add_child(ai_chat_mode_btn)
        var chat_spacer := Control.new()
        chat_spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        chat_btns.add_child(chat_spacer)
        chat_btns.add_child(_chat_accent_button(
                "ОТПРАВИТЬ  ▶", _on_ai_chat_send,
                Color(0.25, 0.30, 0.62), Color(0.94, 0.95, 1.0)))
        # N26-D (владелец 2026-12-19: «удобство слежения за всем процессом,
        # также должно быть меню»): кнопка МЕНЮ ПРОЦЕССА рядом с секцией
        # API-КЛЮЧЕЙ — сама строка API-КЛЮЧЕЙ не трогается (зона другого
        # агента: туда встанет «МЕНЮ СИМУЛЯЦИЙ», сольёт майн-агент).
        # Открытие/закрытие — хуки ниже, вся панель — process_menu.gd.
        process_menu_btn = _mk_button("МЕНЮ ПРОЦЕССА", _on_process_menu_btn)
        chat_v.add_child(process_menu_btn)
        # N25 (TZ-AI-API): секция именованных ключей в подвале чата. Владелец
        # вставляет ключ прямо здесь, называет его и привязывает к зонду —
        # шлюз сам зовёт провайдера (автопилот), действия и вердикты пишутся
        # в этот же чат. Значение ключа уходит в сессию шлюза и НИКОГДА не
        # возвращается обратно (I-9): снапшоты несут только имена.
        api_keys_toggle = _mk_button("▼ API-КЛЮЧИ (автопилот)", _on_api_keys_toggle)
        chat_v.add_child(api_keys_toggle)
        api_keys_box = VBoxContainer.new()
        api_keys_box.visible = false
        api_keys_box.add_theme_constant_override("separation", 6)
        chat_v.add_child(api_keys_box)
        api_keys_status = Label.new()
        api_keys_status.add_theme_font_size_override("font_size", 12)
        api_keys_status.add_theme_color_override("font_color", COL_TEXT)
        api_keys_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
        api_keys_box.add_child(api_keys_status)
        var ak_add := HBoxContainer.new()
        ak_add.add_theme_constant_override("separation", 6)
        api_keys_box.add_child(ak_add)
        api_key_name_in = LineEdit.new()
        api_key_name_in.placeholder_text = "имя ключа"
        api_key_name_in.custom_minimum_size = Vector2(120, 0)
        ak_add.add_child(api_key_name_in)
        api_key_value_in = LineEdit.new()
        api_key_value_in.placeholder_text = "ключ (вставьте значение)"
        api_key_value_in.secret = true
        api_key_value_in.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        ak_add.add_child(api_key_value_in)
        ak_add.add_child(_mk_button("ДОБАВИТЬ", _on_api_key_add))
        var ak_opt := HBoxContainer.new()
        ak_opt.add_theme_constant_override("separation", 6)
        api_keys_box.add_child(ak_opt)
        _mk_label(ak_opt, "модель:", 11, COL_SEC)
        api_key_model_in = LineEdit.new()
        api_key_model_in.placeholder_text = "glm-4.7-flash"
        api_key_model_in.custom_minimum_size = Vector2(140, 0)
        ak_opt.add_child(api_key_model_in)
        _mk_label(ak_opt, "base_url:", 11, COL_SEC)
        api_key_url_in = LineEdit.new()
        api_key_url_in.placeholder_text = "https://api.z.ai/api/paas/v4/"
        api_key_url_in.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        ak_opt.add_child(api_key_url_in)
        _mk_label(ak_opt, "промпт:", 11, COL_SEC)
        api_key_prompt_opt = OptionButton.new()
        api_key_prompt_opt.add_item("полный")
        api_key_prompt_opt.add_item("компактный")
        api_key_prompt_opt.add_theme_font_size_override("font_size", 11)
        ak_opt.add_child(api_key_prompt_opt)
        var ak_bind := HBoxContainer.new()
        ak_bind.add_theme_constant_override("separation", 6)
        api_keys_box.add_child(ak_bind)
        _mk_label(ak_bind, "агент этого чата →", 11, COL_SEC)
        api_key_bind_menu = OptionButton.new()
        api_key_bind_menu.add_theme_font_size_override("font_size", 12)
        api_key_bind_menu.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        ak_bind.add_child(api_key_bind_menu)
        ak_bind.add_child(_mk_button("ПРИВЯЗАТЬ", _on_api_key_bind))
        ak_bind.add_child(_mk_button("ОТВЯЗАТЬ", _on_api_key_unbind))
        ak_bind.add_child(_mk_button("УДАЛИТЬ КЛЮЧ", _on_api_key_remove))


func _summary_column(parent: Control, title: String, min_w: float) -> VBoxContainer:
        var panel := PanelContainer.new()
        panel.add_theme_stylebox_override("panel", _panel_style())
        panel.custom_minimum_size = Vector2(min_w, 0)
        panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
        parent.add_child(panel)
        var v := VBoxContainer.new()
        v.add_theme_constant_override("separation", 4)
        panel.add_child(v)
        _mk_label(v, title, 13, COL_TEXT)
        return v


func _on_summary_btn() -> void:
        _set_summary_open(true)


func _on_sim_menu_btn() -> void:
        # N26-C (TZ-SIM-MENU): открыть меню симуляций из Сводки.
        if sim_menu != null:
                sim_menu.open()


func _on_summary_close() -> void:
        _set_summary_open(false)


func _set_summary_open(open: bool) -> void:
        if summary_open == open:
                return
        summary_open = open
        summary_panel.visible = open
        if open and blueprint_panel != null:
                blueprint_panel.visible = false
                # N26-A: the summary taking the screen force-hides the
                # card -- the hidden render target must stop drawing too
                # (the pin stays; _on_blueprint_btn re-enables UPDATE_ALWAYS
                # when the card reopens over the summary).
                if blueprint_3d_vp != null:
                        blueprint_3d_vp.render_target_update_mode = (
                                SubViewport.UPDATE_DISABLED)
        if open:
                # HUD прячется целиком: сводка ЗАМЕЩАЕТ весь экран, счётчик
                # годов и инфо-панели не должны пробивать её фон (владелец
                # 2026-12-07: «перекрывает счётчик годов и смешивается с
                # разделом информации»).
                hud_top.visible = false
                hud_box.visible = false
                fleet_box.visible = false
                hud_hint.visible = false
                if fly_dialog.visible:
                        fly_dialog.hide()
                # Пауза рендера (выбор владельца «только рендер»): все 3D-корни
                # прячутся — GPU перестаёт рисовать сцену; сим тикает в гейтвее,
                # меню питается живыми lineage_info/sim_event.
                space_root.visible = false
                overlay.visible = false
                for uid in drones:
                        drones[uid]["sprite"].visible = false
                map_panel.visible = false
                surface_root.visible = false
                _summary_refresh_clock = 1.0  # refresh on the first frame
                _send({"type": "view_lineage"})
        else:
                # HUD возвращается: свёрнутость панелей учитывается честно.
                hud_top.visible = true
                hud_box.visible = not panels_collapsed
                fleet_box.visible = not panels_collapsed
                hud_hint.visible = true
                # Вид продолжается по таймлайну: сим не останавливался,
                # поэтому снапшоты уже рисуют актуальное состояние.
                # (владелец 2026-12-09) Промотки НЕТ: визуальные часы
                # продолжали скользить по снапшотам и при открытой сводке
                # (см. ветку summary_open в _process), поэтому закрытие
                # просто ПРОДОЛЖАЕТ анимацию с текущего состояния — весь
                # пропуск уже «за кадром», а не проигрывается рывком.
                space_root.visible = mode == "space"
                overlay.visible = mode == "space"
                for uid in drones:
                        drones[uid]["sprite"].visible = mode == "space"
                _apply_surface_layout()
                _apply_env()
                _update_cam_transform()


func _on_lineage_info(d: Dictionary) -> void:
        _lineage = d.get("ships", [])
        # N36: lineage-тик остаётся только ПОДПИСЬЮ ПАКЕТА (для отладки
        # свежести); НИКАКОЙ отображаемый год/ETA больше не считается от
        # него — владелец ловил «время в сводке ≠ время в симуляции»:
        # lineage приходит по запросу (~1 Гц + латентность очереди), а
        # снапшоты — каждый бит шлюза; два источника одной правды
        # расходились на секунды. Единственный источник года теперь
        # ЖИВОЙ sim_tick (обновляется каждым снапшотом — космо и участка).
        _lineage_tick = int(d.get("tick", 0))
        _lineage_by_id.clear()
        for e in _lineage:
                _lineage_by_id[str(e.get("id", ""))] = e
        if summary_open:
                _refresh_summary()


func _on_sim_event(d: Dictionary) -> void:
        _event_log.append(
                {
                        "tick": int(d.get("tick", 0)),
                        "kind": str(d.get("kind", "")),
                        "data": d.get("data", {}),
                }
        )
        if _event_log.size() > _EVENT_LOG_CAP:
                _event_log = _event_log.slice(_event_log.size() - _EVENT_LOG_CAP)
        if summary_open:
                _refresh_summary_events()


func _lineage_state_text(e: Dictionary) -> String:
        if not bool(e.get("alive", false)):
                var cause := str(e.get("death_cause", ""))
                var yr := fmt_years(float(e.get("death_tick", 0)) / TICKS_PER_YEAR)
                return "† %s (%s)" % [cause if cause != "" else "утрачен", yr]
        # N40 (TZ-SIM-DEEPENING §21): the live stranded vigil -- the sim
        # publishes the episode's since/deadline ticks (I-8: the client
        # only FORMATS the deadline, it never recomputes the grace).
        if e.has("stranded_deadline_tick"):
                var left := float(int(e.get("stranded_deadline_tick", 0)) - sim_tick)
                if left > 0.0:
                        return "СТРАНД, гибель через %s" % fmt_eta(left)
                return "СТРАНД (дедлайн прошёл)"
        match str(e.get("state", "")):
                "TRANSIT":
                        return "в полёте"
                "LANDED":
                        return "на поверхности"
                "ORBITING":
                        return "на орбите"
        return "?"


func _lineage_route_text(e: Dictionary) -> String:
        var star := str(e.get("star_id", ""))
        var planet := str(e.get("planet_id", ""))
        if str(e.get("state", "")) == "TRANSIT":
                var tgt := str(e.get("target_planet_id", ""))
                var eta := ""
                var at := int(e.get("arrival_tick", 0))
                # N36: ETA от ЖИВОГО тика снапшотов (sim_tick), не от тика
                # lineage-пакета: прибытия — абсолютные тики, разница с
                # отстающим источником врала ETA на лаг ответа.
                if at > sim_tick:
                        eta = " · ETA " + fmt_eta(float(at - sim_tick))
                return "%s → %s%s" % [planet, tgt, eta]
        if planet != "":
                return "%s / %s" % [star, planet]
        return star


func _lineage_sort_rank(e: Dictionary) -> int:
        if not bool(e.get("alive", false)):
                return 3
        match str(e.get("state", "")):
                "TRANSIT":
                        return 0
                "ORBITING":
                        return 1
                "LANDED":
                        return 2
        return 4


func _fmt_event_line(ev: Dictionary) -> String:
        var yr := fmt_years(float(ev.get("tick", 0)) / TICKS_PER_YEAR)
        var kind := str(ev.get("kind", ""))
        var d: Dictionary = ev.get("data", {})
        var who := str(d.get("ship_id", d.get("unit_id", d.get("child_id", ""))))
        var detail := ""
        for key in [
                "reason", "cause", "to_planet", "from_planet", "planet_id",
                "target_planet", "target_star_id", "star_id", "child_id",
        ]:
                if d.has(key) and str(d[key]) != "":
                        detail = str(d[key])
                        break
        var name := ""
        if who != "":
                name = _human_name(who)
        var out := "[color=#9fb0d0]%s[/color] %s" % [yr, kind]
        if name != "":
                out += " %s" % name
        if detail != "":
                out += " [color=#6b7688]%s[/color]" % detail
        return out


func _ai_agents_expected() -> bool:
        # The runtime is on when the server EVER sent a non-empty agents
        # block this session; an empty block then honestly means the fleet
        # died out OR the gateway restarted without VON_AI_RUNTIME=1
        # (bug 2026-12-12: the old stub returned false, so a stale agent
        # tree survived a gateway restart and the chat button silently
        # talked to a closed gate).
        return _ai_agents_ever


func _refresh_summary_agents() -> void:
        _agents_refreshed_at = Time.get_ticks_msec()
        if summary_agents == null:
                return
        summary_agents.clear()
        var root := summary_agents.create_item()
        summary_agents.set_column_title(0, "агент")
        if _ai_agents.is_empty():
                var it := root.create_child()
                it.set_text(0, "(runtime ИИ выключен — VON_AI_RUNTIME=0)")
                agent_thoughts.text = "[color=#9fb0d0]Режим ИИ не активен: мысли агентов не пишутся. Откройте шлюз с VON_AI_RUNTIME=1.[/color]"
                return
        var selected_present := false
        for a in _ai_agents:
                var id := str(a.get("ship_id", ""))
                if id == _selected_agent_id:
                        selected_present = true
                var cur := root.create_child()
                var role := str(a.get("role", ""))
                var state := str(a.get("state", ""))
                var last_v: Variant = a.get("current_thought", {})
                var last_txt := ""
                if last_v is Dictionary:
                        last_txt = str(Dictionary(last_v).get("text", ""))
                if last_txt.length() > 44:
                        last_txt = last_txt.substr(0, 44) + "…"
                # PHASE 9 (§59.2): the server's ai_fitness verdict rides the
                # same additive block; the client only renders it (I-8).
                var fit := str(a.get("ai_fitness", ""))
                var state_txt := "%s · %s · %s" % [id, role, state]
                if fit != "":
                        state_txt += " · эффект %s" % fit
                var bkey := str(a.get("api_key", ""))
                if bkey != "":
                        state_txt += " · ключ: %s" % bkey
                cur.set_text(0, state_txt)
                cur.set_tooltip_text(0, last_txt)
                cur.set_metadata(0, id)
        if not selected_present:
                # Keep the first agent visible by default.
                if not _ai_agents.is_empty():
                        _selected_agent_id = str(_ai_agents[0].get("ship_id", ""))
        _render_agent_thoughts()


func _on_agent_selected() -> void:
        var it := summary_agents.get_selected()
        if it == null:
                return
        _selected_agent_id = str(it.get_metadata(0))
        _render_agent_thoughts()


func _render_agent_thoughts() -> void:
        if agent_thoughts == null:
                return
        var a := {}
        for x in _ai_agents:
                if str(x.get("ship_id", "")) == _selected_agent_id:
                        a = x
                        break
        if a.is_empty():
                agent_thoughts.text = "[color=#9fb0d0]Агент не найден.[/color]"
                return
        var lines := []
        var counters: Dictionary = a.get("counters", {})
        var decisions: Dictionary = counters.get("decisions", {})
        if not decisions.is_empty():
                lines.append("[color=#6b7688]решений: %s[/color]" % str(counters.get("total", 0)))
        var thoughts: Array = a.get("thoughts", [])
        for i in range(thoughts.size() - 1, -1, -1):
                var t: Dictionary = thoughts[i]
                var kind := str(t.get("kind", ""))
                var col := "#4fc3f7"
                if kind == "plan":
                        col = "#81c784"
                elif kind == "act":
                        col = "#ffb74d"
                elif kind == "reflect":
                        col = "#f06292"
                var tick := int(t.get("tick", 0))
                var txt := str(t.get("text", ""))
                lines.append("[color=#6b7688]%.2f г[/color] [color=%s][%s][/color] %s" % [
                        float(tick) / TICKS_PER_YEAR, col, kind, txt,
                ])
        agent_thoughts.text = "\n".join(lines) if not lines.is_empty() else "[color=#9fb0d0]Мыслей ещё нет.[/color]"


# ---------- §58.9: AI chat (the owner <-> external LLM, no files) ----------


func _on_ai_chat_btn() -> void:
        # Open the chat for the agent selected in the tree; with NO explicit
        # selection take the FIRST known agent (owner 2026-12-11: the button
        # must just work — an empty click must never look like a dead panel).
        # The chat mode turns ON automatically (the gateway flips it on the
        # first reply too, but an explicit enable makes the state visible).
        if _selected_agent_id == "" and not _ai_agents.is_empty():
                _selected_agent_id = str(_ai_agents[0].get("ship_id", ""))
        if _selected_agent_id == "":
                # No agents in the snapshot = the AI runtime is OFF (or the
                # fleet is gone). Open the panel and say WHY — no command
                # leaves (the closed gate answers honestly anyway).
                ai_chat_ship = ""
                ai_chat_panel.visible = true
                _ai_chat_feed_sig = ""       # the feed must rebuild for this open
                _ai_chat_force_scroll = true
                _ai_chat_wait_deadline_ms = 0
                _ai_chat_wait_warned = false
                _ai_chat_retry_deadline_ms = 0
                _ai_chat_retried = false
                _chat_local_tail.clear()
                _ai_chat_history.clear()
                _ai_chat_history_ship = ""
                _chat_clear_log()
                _render_ai_chat_line(
                        "system",
                        "Runtime ИИ выключен или флота нет: шлюз должен быть "
                        + "запущен с VON_AI_RUNTIME=1 (см. start_von.bat / "
                        + "start_ai_manual.bat).",
                        -1)
                ai_chat_title.text = "ЧАТ С АГЕНТОМ"
                _chat_refresh_mode_btn()
                return
        ai_chat_ship = _selected_agent_id
        _ai_chat_feed_sig = ""
        _ai_chat_force_scroll = true
        # Watchdog (bug 2026-12-12: «Ждём первый ответ шлюза…» forever): if
        # the gateway does not confirm ai_mode within 6 s, the owner gets an
        # honest diagnostic instead of an eternal silence — most often a
        # STALE gateway process is still listening (start_von.bat reuses a
        # running one), possibly an old build without the chat bridge.
        _ai_chat_wait_deadline_ms = Time.get_ticks_msec() + 6000
        _ai_chat_wait_warned = false
        # N25-C client-side resilience: ONE early retry of ai_mode (~1.2 s)
        # covers a silently lost first send; NOT a loop -- the deeper
        # transport fix (slow clients dropped by the gateway) belongs to the
        # gateway side, the 6 s watchdog above stays the honest diagnostic.
        _ai_chat_retry_deadline_ms = Time.get_ticks_msec() + 1200
        _ai_chat_retried = false
        if _ai_chat_history_ship != ai_chat_ship:
                _ai_chat_history_ship = ai_chat_ship
                _ai_chat_history.clear()
        _chat_local_tail.clear()
        _send({"type": "ai_mode", "ship_id": ai_chat_ship, "on": true})
        ai_chat_panel.visible = true
        _render_ai_chat()


func _on_ai_chat_close() -> void:
        if ai_chat_panel != null:
                ai_chat_panel.visible = false


func _on_ai_chat_mode_btn() -> void:
        if ai_chat_ship == "":
                return
        _send({"type": "ai_mode", "ship_id": ai_chat_ship, "on": not _ai_chat_mode})


func _on_ai_chat_copy_prompt() -> void:
        # The gateway builds the FRESH package (prompt + the CURRENT
        # observation) and answers with the ai_prompt message; the client
        # then puts it on the OS clipboard (§58.9: no files).
        if ai_chat_ship != "":
                _send({"type": "ai_prompt", "ship_id": ai_chat_ship})


func _on_ai_chat_send() -> void:
        if ai_chat_ship == "" or ai_chat_input == null:
                return
        var txt := ai_chat_input.text
        if txt.strip_edges() == "":
                return
        ai_chat_input.text = ""
        _send({"type": "ai_chat", "ship_id": ai_chat_ship, "text": txt})


func _on_ai_prompt_msg(d: Dictionary) -> void:
        var pkg := str(d.get("package", ""))
        if pkg != "":
                DisplayServer.clipboard_set(pkg)
                ai_chat_last_prompt_len = pkg.length()
                if ai_chat_ship == str(d.get("ship_id", "")):
                        # Same wording the gateway logs, so the dedup in
                        # _render_chat_tail replaces this instant line with
                        # the server copy instead of doubling it.
                        var msg := ("промпт собран (%d символов): скопирован в буфер "
                                + "обмена — вставьте его во внешнюю нейросеть") % pkg.length()
                        _append_chat_local("system", msg)
        else:
                # The gateway could NOT build the package. It explains why in
                # the "reason" field — the owner must never see a dead button
                # (owner 2026-12-11: «не копируется системный промпт» was a
                # silent empty-package reply). Show it in the feed at once.
                ai_chat_last_prompt_len = 0
                var why := str(d.get("reason", ""))
                if why == "":
                        why = ("шлюз вернул пустой пакет — проверьте, что он "
                                + "запущен с VON_AI_RUNTIME=1")
                _append_chat_local("system", "ПРОМПТ НЕ СОБРАН: " + why)
        _render_ai_chat()


func _append_chat_local(dir_name: String, txt: String) -> void:
        # A client-side line for instant feedback (ai_prompt receipts, the
        # empty-package reason). The server's own copy arrives with the next
        # snapshot; until then the line must SURVIVE every feed rebuild,
        # else the owner sees a dead button again (bug 2026-12-11).
        _chat_local_tail.append({
                "dir": dir_name,
                "text": txt,
                "until_ms": Time.get_ticks_msec() + 30000,
        })
        if _chat_local_tail.size() > 10:
                _chat_local_tail.pop_front()
        _render_ai_chat_line(dir_name, txt, -1)


func _on_ai_chat_blocks(blocks_v: Variant) -> void:
        # N25-C + slice-A contract: the gateway may OMIT the ai_chat key
        # between real changes -- null (absent) keeps the previous block; an
        # EMPTY array keeps it too (the merged history owns the feed now, an
        # honest «nothing to publish» must never blank the open chat); a
        # present array replaces the block and merges into the history.
        if blocks_v == null or not (blocks_v is Array):
                return
        var blocks: Array = blocks_v
        if blocks.is_empty() and not _ai_chat_blocks.is_empty():
                return
        _ai_chat_blocks = blocks
        if ai_chat_panel != null and ai_chat_panel.visible:
                _render_ai_chat()


# ---------- N25 (TZ-AI-API): the named API-keys manager (auto-pilot) --------


func _ai_agents_updated() -> void:
        # The per-probe binding NAMES ride the agents block; keep the local
        # lookup fresh so the fleet rows and the status lines stay honest.
        _ai_key_by_ship.clear()
        for a in _ai_agents:
                var k := str(a.get("api_key", ""))
                if k != "":
                        _ai_key_by_ship[str(a.get("ship_id", ""))] = k


func _on_api_keys_block(block_v: Variant) -> void:
        # The additive api_keys block: NAMES ONLY + the honest notice (the
        # key VALUE never rides a snapshot -- I-9).
        if block_v is Dictionary:
                _api_key_names = Array(block_v.get("keys", []))
                _api_notice = str(block_v.get("notice", ""))
        _refresh_api_keys_ui()


func _refresh_api_keys_ui() -> void:
        if api_keys_status == null:
                return
        # One rebuild per real change (the snapshots arrive ~20 Hz; the old
        # feed-rebuild bug class must not return here).
        var sig := "%s|%s|%s" % [
                str(_api_key_names), _api_notice, str(_ai_key_by_ship)]
        if sig == _api_keys_ui_sig:
                return
        _api_keys_ui_sig = sig
        var lines := []
        if _api_key_names.is_empty():
                lines.append("ключей нет — добавьте первый (имя + значение)")
        for n in _api_key_names:
                var bound_to := ""
                for sid in _ai_key_by_ship:
                        if str(_ai_key_by_ship[sid]) == str(n):
                                bound_to = str(sid)
                                break
                lines.append("ключ %s%s" % [str(n),
                        (" → " + bound_to) if bound_to != "" else " (свободен)"])
        if ai_chat_ship != "":
                var open_key := str(_ai_key_by_ship.get(ai_chat_ship, ""))
                if open_key != "":
                        lines.append("агент этого чата управляется ключом: %s"
                                % open_key)
                else:
                        lines.append("агент этого чата без ключа (ручной режим)")
        if _api_notice != "":
                lines.append(_api_notice)
        api_keys_status.text = "\n".join(lines)
        if api_key_bind_menu != null:
                var keep := api_key_bind_menu.selected
                api_key_bind_menu.clear()
                for n in _api_key_names:
                        api_key_bind_menu.add_item(str(n))
                if keep >= 0 and keep < api_key_bind_menu.item_count:
                        api_key_bind_menu.select(keep)
                elif api_key_bind_menu.item_count > 0:
                        # Zero clicks: a fresh key is pre-selected for ПРИВЯЗАТЬ.
                        api_key_bind_menu.select(0)


func _on_api_keys_toggle() -> void:
        if api_keys_box == null:
                return
        api_keys_box.visible = not api_keys_box.visible
        api_keys_toggle.text = ("▲ API-КЛЮЧИ (автопилот)"
                if api_keys_box.visible else "▼ API-КЛЮЧИ (автопилот)")


func _on_api_key_add() -> void:
        if api_key_name_in == null or api_key_value_in == null:
                return
        var kname := api_key_name_in.text.strip_edges()
        var kval := api_key_value_in.text.strip_edges()
        if kname == "" or kval == "":
                api_keys_status.text = "нужны ИМЯ и КЛЮЧ — заполните оба поля"
                return
        var variant := "full" if api_key_prompt_opt.selected <= 0 else "compact"
        _send({
                "type": "api_key_set",
                "name": kname,
                "key": kval,
                "model": api_key_model_in.text.strip_edges(),
                "base_url": api_key_url_in.text.strip_edges(),
                "prompt_variant": variant,
        })
        # The value leaves for the gateway for good; never keep a copy here.
        api_key_value_in.text = ""
        api_key_name_in.text = ""
        api_keys_status.text = "ключ «%s» отправлен на шлюз…" % kname


func _api_selected_key_name() -> String:
        if api_key_bind_menu == null or api_key_bind_menu.selected < 0:
                return ""
        return str(api_key_bind_menu.get_item_text(api_key_bind_menu.selected))


func _on_api_key_bind() -> void:
        if ai_chat_ship == "":
                api_keys_status.text = "откройте чат агента — привязка идёт к его зонду"
                return
        var kname := _api_selected_key_name()
        if kname == "":
                api_keys_status.text = "выберите ключ в списке (или добавьте новый)"
                return
        _send({"type": "api_key_bind", "ship_id": ai_chat_ship, "name": kname})


func _on_api_key_unbind() -> void:
        if ai_chat_ship == "":
                return
        _send({"type": "api_key_unbind", "ship_id": ai_chat_ship})


func _on_api_key_remove() -> void:
        var kname := _api_selected_key_name()
        if kname == "":
                api_keys_status.text = "выберите удаляемый ключ в списке"
                return
        _send({"type": "api_key_remove", "name": kname})


func _render_ai_chat() -> void:
        if ai_chat_log_v == null:
                return
        var block := {}
        for b in _ai_chat_blocks:
                if str(b.get("ship_id", "")) == ai_chat_ship:
                        block = b
                        break
        if block.is_empty():
                # Watchdog (owner 2026-12-12): an open chat with NO gateway
                # block at all must never sit silent — after the deadline
                # one honest diagnostic line explains the likely cause.
                # (N25-C: the same check also ticks in _process, so a
                # gateway that stops answering entirely still speaks.)
                if ai_chat_panel.visible and ai_chat_ship != "" \
                        and _ai_chat_wait_deadline_ms > 0 \
                        and Time.get_ticks_msec() >= _ai_chat_wait_deadline_ms \
                        and not _ai_chat_wait_warned:
                        _ai_chat_fire_watchdog()
                _ai_chat_mode = false
                _chat_refresh_mode_btn()
                # Same rebuild gate as the real branch below: the waiting
                # stub must not clear+re-render itself ~20x/s.
                var esig := "empty|%s|%d|%s|%d" % [
                        ai_chat_ship, _chat_local_tail.size(),
                        str(_ai_chat_wait_warned), _ai_chat_history.size()]
                if esig == _ai_chat_feed_sig:
                        return
                _ai_chat_feed_sig = esig
                if _ai_chat_history.is_empty():
                        _chat_set_feed("system", "Ждём первый ответ шлюза…",
                                "ЧАТ С АГЕНТОМ %s" % ai_chat_ship, false)
                        _render_chat_tail(_ai_chat_history)
                        return
                # N25-C: the merged history owns the feed — a temporarily
                # missing block (nothing published for this agent right
                # now) must not blank the conversation the owner reads.
                _chat_set_feed("chat", "",
                        "ЧАТ С АГЕНТОМ %s · ждём шлюз" % ai_chat_ship, false)
                _render_history_bubbles()
                _render_chat_tail(_ai_chat_history)
                return
        _ai_chat_mode = bool(block.get("mode", false))
        _ai_chat_wait_deadline_ms = 0     # answered: the watchdog stands down
        _chat_refresh_mode_btn()
        var alive := bool(block.get("alive", true))
        var st := str(block.get("state", ""))
        # The verdict is None (JSON null) when the world accepted the last
        # action: no refusal means "принят", never a rendered "<null>".
        var verdict_v: Variant = block.get("verdict", null)
        var verdict := "" if verdict_v == null else str(verdict_v)
        var chat_log: Array = block.get("log", [])
        # N25-C: the gateway tail (30 entries) merges into the client-side
        # history — the bubbles render from the history, never straight
        # from the tail, so a shorter tail cannot blank the feed.
        _chat_history_merge(chat_log)
        # The feed rebuilds ONLY when something actually changed: this runs
        # on every snapshot (~20 Hz), and a full clear+rebuild yanked the
        # scroll under a reading owner (bug 2026-12-12, «ужасно» UX). The
        # signature hashes the RECENT history CONTENT (tick/dir/text/full),
        # not just the count: a changed full response rebuilds the feed.
        var sig := "%s|%s|%s|%s|%s|%s|%d" % [
                ai_chat_ship, str(_ai_chat_mode), str(alive), st,
                verdict, _chat_history_sig(), _chat_local_tail.size(),
        ]
        if sig == _ai_chat_feed_sig:
                return
        _ai_chat_feed_sig = sig
        _chat_set_feed(
                "chat", "",
                "ЧАТ С АГЕНТОМ %s · %s%s" % [
                        ai_chat_ship, st, "" if alive else " · ПОТЕРЯН"],
                _ai_chat_history.is_empty())
        _render_history_bubbles()
        if verdict != "":
                _render_ai_chat_line("system", "последний вердикт мира: %s" % verdict, -1)
        _render_chat_tail(_ai_chat_history)


func _chat_set_feed(mode: String, stub_txt: String, title: String,
        empty_log: bool) -> void:
        # One entry point for the three feed shapes (waiting stub / empty log
        # hint / real log): clears the bubbles, sets the title, renders the
        # stub lines. Keeps _render_ai_chat readable.
        _chat_clear_log()
        ai_chat_title.text = title
        _ai_chat_force_scroll = true
        if mode == "system":
                _render_ai_chat_line("system", stub_txt, -1)
        elif empty_log:
                _render_ai_chat_line(
                        "system",
                        "Лента пуста: соберите промпт и получите ответ внешней нейросети.",
                        -1)


func _render_chat_tail(block_log: Array) -> void:
        # Re-render the instant client lines that the server copy has not
        # covered yet (dedup by exact text) and drop the expired ones.
        var now := Time.get_ticks_msec()
        var known := {}
        for e in block_log:
                known[str(e.get("text", ""))] = true
        var fresh: Array = []
        for e in _chat_local_tail:
                if int(e.get("until_ms", 0)) < now:
                        continue
                if known.has(str(e.get("text", ""))):
                        continue
                fresh.append(e)
                _render_ai_chat_line(
                        str(e.get("dir", "system")), str(e.get("text", "")), -1)
        _chat_local_tail = fresh


func _ai_chat_wait_tick() -> void:
        # N25-C: TIME-driven chat-open resilience. The deadline is armed in
        # _on_ai_chat_btn; while it stands, ONE stale re-send of ai_mode
        # (~1.2 s) covers a silently lost first send — NOT a loop — and the
        # 6 s watchdog fires its single honest diagnostic even when the
        # gateway went silent entirely (no snapshots = no render calls).
        # peer == null = the fixture harness (no live gateway by design).
        if _ai_chat_wait_deadline_ms <= 0 or ai_chat_ship == "":
                return
        if peer == null or not (ai_chat_panel != null and ai_chat_panel.visible):
                return
        var now := Time.get_ticks_msec()
        if not _ai_chat_retried and _ai_chat_retry_deadline_ms > 0 \
                        and now >= _ai_chat_retry_deadline_ms:
                _ai_chat_retried = true
                _send({"type": "ai_mode", "ship_id": ai_chat_ship, "on": true})
        if now >= _ai_chat_wait_deadline_ms and not _ai_chat_wait_warned:
                _ai_chat_fire_watchdog()


func _ai_chat_fire_watchdog() -> void:
        # The single honest diagnostic of the 6 s watchdog. Extracted so the
        # time-driven tick and _render_ai_chat fire it exactly once (the
        # _ai_chat_wait_warned flag is the guard, callers check it first).
        _ai_chat_wait_warned = true
        _append_chat_local(
                "system",
                "ШЛЮЗ НЕ ОТВЕТИЛ на включение чата (6 с). "
                + "Частая причина: работает СТАРЫЙ процесс "
                + "шлюза — start_von.bat переиспользует его "
                + "(«Gateway already running»). Закройте окно "
                + "«vnp-sim gateway» (или stop_von.bat) и "
                + "запустите start_von.bat заново.")


func _chat_entry_key(e: Dictionary) -> String:
        # The merge key of one chat entry: (tick, dir, text). The text is the
        # SHORT summary — two renders of the same server entry collide on
        # purpose; an identical text at a DIFFERENT tick stays a separate
        # entry (a re-pasted reply must not vanish from the feed).
        return "%s|%s|%s" % [str(e.get("tick", -1)),
                str(e.get("dir", "system")), str(e.get("text", ""))]


func _chat_history_merge(block_log: Array) -> void:
        # N25-C: the gateway sends only the TAIL of its per-agent log; the
        # client keeps the whole conversation it has seen, append-only by
        # (tick, dir, text), capped at CHAT_HIST_MAX. This is the honest fix
        # for the blanking feed: a shorter tail (or a temporarily omitted
        # block) merges to «nothing new» instead of wiping the bubbles.
        if _ai_chat_history_ship != ai_chat_ship:
                _ai_chat_history_ship = ai_chat_ship
                _ai_chat_history.clear()
        var seen := {}
        for e in _ai_chat_history:
                seen[_chat_entry_key(e)] = true
        for e in block_log:
                var key := _chat_entry_key(e)
                if not seen.has(key):
                        seen[key] = true
                        _ai_chat_history.append((e as Dictionary).duplicate())
        while _ai_chat_history.size() > CHAT_HIST_MAX:
                _ai_chat_history.pop_front()


func _chat_history_sig() -> String:
        # Content signature of the RECENT history (the gateway tail window
        # is 30 entries; anything older than this view is immutable). The
        # `full` field participates (its hash + the short text hash), so a
        # CHANGED full response forces a rebuild even when the entry count
        # and the short text stay the same.
        var out := "%d|" % _ai_chat_history.size()
        var from: int = maxi(0, _ai_chat_history.size() - 36)
        for i in range(from, _ai_chat_history.size()):
                var e: Dictionary = _ai_chat_history[i]
                out += "%s.%s.%d.%d;" % [str(e.get("tick", -1)),
                        str(e.get("dir", "system")),
                        str(e.get("text", "")).hash(),
                        str(e.get("full", "")).hash()]
        return out


func _render_history_bubbles() -> void:
        # N25-C: the merged client-side history IS the feed — every bubble
        # renders from here (with its optional `full` text), the gateway's
        # short tail only feeds _chat_history_merge.
        for e in _ai_chat_history:
                var ev: Dictionary = e
                _render_ai_chat_line(
                        str(ev.get("dir", "system")),
                        str(ev.get("text", "")),
                        int(ev.get("tick", -1)),
                        str(ev.get("full", "")))


func _chat_copy_button(payload: String) -> Button:
        # N25-C (owner directive 2026-12-18: a copy button next to every
        # chat bubble, like a modern neural-chat UI): copies the FULL
        # response when the entry carries one, else the visible text.
        var b := Button.new()
        b.text = "КОПИРОВАТЬ"
        b.add_theme_font_size_override("font_size", 9)
        b.add_theme_color_override("font_color", Color(0.62, 0.70, 0.86))
        b.add_theme_color_override("font_hover_color", Color(0.80, 0.88, 1.0))
        b.add_theme_color_override("font_pressed_color", Color(0.45, 0.55, 0.75))
        b.add_theme_stylebox_override(
                "normal", _chat_style(Color(0.09, 0.11, 0.17, 1.0),
                        Color(0.30, 0.38, 0.55, 0.45), 6, 3))
        b.add_theme_stylebox_override(
                "hover", _chat_style(Color(0.12, 0.15, 0.23, 1.0),
                        Color(0.40, 0.50, 0.72, 0.6), 6, 3))
        b.add_theme_stylebox_override(
                "pressed", _chat_style(Color(0.07, 0.09, 0.14, 1.0),
                        Color(0.36, 0.46, 0.66, 0.6), 6, 3))
        b.pressed.connect(_on_chat_copy_pressed.bind(payload, b))
        return b


func _on_chat_copy_pressed(payload: String, btn: Button) -> void:
        # The click: clipboard + the least-noisy feedback (the button itself
        # flashes «СКОПИРОВАНО» and fades back in _process; no extra system
        # lines, the feed stays clean).
        DisplayServer.clipboard_set(payload)
        btn.text = "СКОПИРОВАНО"
        btn.add_theme_color_override("font_color", Color(0.55, 0.90, 0.64))
        btn.add_theme_stylebox_override(
                "normal", _chat_style(Color(0.10, 0.24, 0.15, 1.0),
                        Color(0.36, 0.72, 0.48, 0.7), 6, 3))
        _ai_chat_copy_flash.append({
                "btn": btn,
                "until_ms": Time.get_ticks_msec() + 1600,
        })
        if _ai_chat_copy_flash.size() > 8:
                _ai_chat_copy_flash.pop_front()


func _chat_copy_flash_restore() -> void:
        # Fade every flashed copy button back; each click keeps its OWN
        # window (a newer click on another bubble must not strand the
        # older one flashed forever -- the whole point of the array).
        if _ai_chat_copy_flash.is_empty():
                return
        var now := Time.get_ticks_msec()
        var live: Array = []
        for f in _ai_chat_copy_flash:
                var btn: Button = f.get("btn")
                if now < int(f.get("until_ms", 0)):
                        live.append(f)
                        continue
                if btn == null or not is_instance_valid(btn):
                        continue
                btn.text = "КОПИРОВАТЬ"
                btn.add_theme_color_override("font_color", Color(0.62, 0.70, 0.86))
                btn.add_theme_stylebox_override(
                        "normal", _chat_style(Color(0.09, 0.11, 0.17, 1.0),
                                Color(0.30, 0.38, 0.55, 0.45), 6, 3))
        _ai_chat_copy_flash = live


func _render_ai_chat_line(dir_name: String, txt: String, tick: int,
                full_text := "") -> void:
        # One modern chat bubble (owner 2026-12-11): a rounded panel with a
        # colored role accent on the left edge, a small role/time header and
        # the message body. Plain text (bbcode off): LLM replies carry
        # markdown fences and JSON — nothing may break the renderer.
        # N25-C (owner 2026-12-18): the header row also carries a small
        # «КОПИРОВАТЬ» button (full response when present, else the visible
        # text), and a non-empty `full_text` renders BELOW the summary as a
        # monospace, selectable, scroll-capped block — the FULL protocol
        # response lives right in the chat, copyable with one click.
        if ai_chat_log_v == null:
                return
        var who := "СИСТЕМА"
        var who_col := Color(0.56, 0.64, 0.78)
        var bg := Color(0.085, 0.095, 0.14)
        var accent := Color(0.38, 0.46, 0.62)
        if dir_name == "sim":
                who = "СИМ"
                who_col = Color(0.51, 0.78, 0.58)
                bg = Color(0.062, 0.10, 0.075)
                accent = Color(0.32, 0.66, 0.44)
        elif dir_name == "owner":
                who = "ВЫ"
                who_col = Color(0.99, 0.84, 0.44)
                bg = Color(0.115, 0.095, 0.05)
                accent = Color(0.85, 0.68, 0.28)
        var bubble := PanelContainer.new()
        var sb := _chat_style(bg, accent * Color(1, 1, 1, 0.55), 10, 8)
        sb.border_color = accent
        sb.set_border_width(SIDE_LEFT, 3)
        sb.set_border_width(SIDE_TOP, 0)
        sb.set_border_width(SIDE_RIGHT, 0)
        sb.set_border_width(SIDE_BOTTOM, 0)
        bubble.add_theme_stylebox_override("panel", sb)
        var v := VBoxContainer.new()
        v.add_theme_constant_override("separation", 2)
        bubble.add_child(v)
        var head := who
        if tick >= 0:
                head += "  ·  %.2f г" % (float(tick) / TICKS_PER_YEAR)
        var head_row := HBoxContainer.new()
        head_row.add_theme_constant_override("separation", 6)
        v.add_child(head_row)
        var hl := Label.new()
        hl.text = head
        hl.add_theme_font_size_override("font_size", 10)
        hl.add_theme_color_override("font_color", who_col)
        hl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        head_row.add_child(hl)
        head_row.add_child(_chat_copy_button(
                full_text if full_text != "" else txt))
        var body := RichTextLabel.new()
        body.bbcode_enabled = false
        body.fit_content = true
        body.scroll_active = false
        body.text = txt
        body.add_theme_font_size_override("normal_font_size", 13)
        body.add_theme_color_override("default_color", Color(0.90, 0.92, 0.97))
        body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        body.custom_minimum_size = Vector2(0, 18)
        v.add_child(body)
        if full_text != "":
                # The FULL protocol response (N25-C): monospace, selectable
                # (selection_enabled), scroll-capped so one 10-20 KB JSON
                # never eats the feed. Plain text only (bbcode off) — the
                # JSON must never break the renderer.
                var full_label := RichTextLabel.new()
                full_label.bbcode_enabled = false
                full_label.selection_enabled = true
                full_label.fit_content = false
                full_label.scroll_active = true
                full_label.scroll_following = false
                full_label.custom_minimum_size = Vector2(0, 200)
                full_label.text = full_text
                var mono := SystemFont.new()
                mono.font_names = PackedStringArray([
                        "monospace", "DejaVu Sans Mono", "Consolas", "Menlo"])
                full_label.add_theme_font_override("normal_font", mono)
                full_label.add_theme_font_override("bold_font", mono)
                full_label.add_theme_font_override("italics_font", mono)
                full_label.add_theme_font_size_override("normal_font_size", 11)
                full_label.add_theme_color_override(
                        "default_color", Color(0.80, 0.86, 0.93))
                full_label.add_theme_stylebox_override(
                        "normal", _chat_style(Color(0.04, 0.05, 0.08, 1.0),
                                Color(0.22, 0.30, 0.44, 0.35), 6, 6))
                full_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
                v.add_child(full_label)
        ai_chat_log_v.add_child(bubble)
        if ai_chat_panel != null and ai_chat_panel.visible:
                call_deferred("_chat_scroll_bottom")


func _chat_scroll_bottom() -> void:
        # Follow the newest bubble once the layout pass has measured it.
        # Politeness (owner 2026-12-12): snap only right after a feed
        # rebuild (_ai_chat_force_scroll) OR when the reader is already
        # near the bottom — an owner reading the history must never be
        # yanked down by a background snapshot.
        if ai_chat_scroll == null:
                return
        var bar := ai_chat_scroll.get_v_scroll_bar()
        var near_bottom := float(bar.max_value
                - ai_chat_scroll.scroll_vertical) < 420.0
        if not (_ai_chat_force_scroll or near_bottom):
                return
        _ai_chat_force_scroll = false
        ai_chat_scroll.scroll_vertical = int(bar.max_value) + 1000


func _chat_clear_log() -> void:
        # Immediate removal (not queue_free): a same-frame rebuild would
        # otherwise leave GHOST bubbles visible until the frame ends — the
        # watchdog e2e counted two (bug found 2026-12-12).
        if ai_chat_log_v != null:
                for c in ai_chat_log_v.get_children():
                        ai_chat_log_v.remove_child(c)
                        c.free()


func _chat_refresh_mode_btn() -> void:
        # The mode button is a visible SWITCH: green when the manual AI
        # control is on, dim grey when off (owner 2026-12-11).
        if ai_chat_mode_btn == null:
                return
        if ai_chat_dot != null:
                ai_chat_dot.add_theme_color_override(
                        "font_color",
                        Color(0.36, 0.72, 0.48) if _ai_chat_mode
                        else Color(0.34, 0.38, 0.46))
        if _ai_chat_mode:
                ai_chat_mode_btn.text = "РЕЖИМ ИИ: ВКЛ"
                ai_chat_mode_btn.add_theme_stylebox_override(
                        "normal", _chat_style(Color(0.10, 0.24, 0.15, 1.0),
                                Color(0.36, 0.72, 0.48, 0.9), 10, 6))
                ai_chat_mode_btn.add_theme_stylebox_override(
                        "hover", _chat_style(Color(0.13, 0.30, 0.19, 1.0),
                                Color(0.45, 0.82, 0.56, 0.9), 10, 6))
                ai_chat_mode_btn.add_theme_color_override(
                        "font_color", Color(0.72, 0.93, 0.78))
        else:
                ai_chat_mode_btn.text = "РЕЖИМ ИИ: ВЫКЛ"
                ai_chat_mode_btn.add_theme_stylebox_override(
                        "normal", _chat_style(Color(0.09, 0.10, 0.14, 1.0),
                                Color(0.30, 0.38, 0.55, 0.4), 10, 6))
                ai_chat_mode_btn.add_theme_stylebox_override(
                        "hover", _chat_style(Color(0.12, 0.14, 0.20, 1.0),
                                Color(0.38, 0.46, 0.62, 0.6), 10, 6))
                ai_chat_mode_btn.add_theme_color_override(
                        "font_color", COL_SEC)


func _chat_style(bg: Color, border: Color, radius: int, margin: int = 8) -> StyleBoxFlat:
        var s := StyleBoxFlat.new()
        s.bg_color = bg
        s.border_color = border
        s.set_corner_radius_all(radius)
        s.set_border_width_all(1)
        s.set_content_margin_all(margin)
        return s


func _chat_accent_button(text: String, cb: Callable, accent: Color, txt_col: Color) -> Button:
        var b := _mk_button(text, cb)
        b.add_theme_font_size_override("font_size", 13)
        b.add_theme_stylebox_override(
                "normal", _chat_style(accent, accent.lightened(0.18), 10, 6))
        b.add_theme_stylebox_override(
                "hover", _chat_style(accent.lightened(0.12), accent.lightened(0.3), 10, 6))
        b.add_theme_stylebox_override(
                "pressed", _chat_style(accent.darkened(0.18), accent.lightened(0.1), 10, 6))
        b.add_theme_color_override("font_color", txt_col)
        b.add_theme_color_override("font_hover_color", txt_col)
        b.add_theme_color_override("font_pressed_color", txt_col)
        b.add_theme_color_override("font_focus_color", txt_col)
        return b


func _refresh_summary() -> void:
        var alive_n := 0
        var transit_n := 0
        var dead_n := 0
        var max_gen := 1
        for e in _lineage:
                if bool(e.get("alive", false)):
                        alive_n += 1
                        if str(e.get("state", "")) == "TRANSIT":
                                transit_n += 1
                else:
                        dead_n += 1
                max_gen = maxi(max_gen, int(e.get("gen", 1)))
        summary_year.text = "год %s · ×%s · %s · живых %d · в полёте %d · погибло %d · поколений %d" % [
                # N36: год сводки — из ЖИВОГО тика снапшотов (тот же
                # источник, что и часы HUD): раньше брался тик lineage-пакета
                # (~1 Гц + латентность), и год в сводке отставал/расходился
                # с годом симуляции на экране.
                fmt_years(sim_tick / TICKS_PER_YEAR),
                _fmt_mult(multiplier),
                _rate_line(),
                alive_n, transit_n, dead_n, max_gen,
        ]
        var sorted := _lineage.duplicate()
        sorted.sort_custom(func(a, b):
                var ar := _lineage_sort_rank(a)
                var br := _lineage_sort_rank(b)
                if ar != br:
                        return ar < br
                return str(a.get("id", "")) < str(b.get("id", "")))
        # N25: the per-ship rows with their own «ЧЕРТЁЖ» buttons (the
        # signature guard skips rebuilds when the ~1 Hz lineage refresh
        # carries no change; the fleet HUD panel works the same way).
        var rows_sig := "t%d" % _lineage_tick
        for e in sorted:
                # The tick rides the signature: the route line's ETA is
                # derived from it, so in-flight rows refresh at the ~1 Hz
                # lineage rate exactly like the old RichTextLabel lines.
                # alive + live-snapshot membership matter too: a dead unit
                # keeps its last state string, and the row's button must
                # flip to disabled the moment the lineage marks it dead.
                rows_sig += "%s|%s|%s|%s|%d|%d|%d|%s;" % [
                        str(e.get("id", "")),
                        str(e.get("state", "")),
                        str(e.get("planet_id", "")),
                        str(e.get("target_planet_id", "")),
                        int(float(e.get("fuel_kg", 0.0))),
                        int(float(e.get("hold_kg", 0.0))),
                        int(round(float(e.get("panel_health", 1.0)) * 100.0)),
                        str(bool(e.get("alive", false))) + \
                                str(ships.has(str(e.get("id", "")))),
                ]
        if rows_sig != _summary_rows_sig:
                _summary_rows_sig = rows_sig
                for c in summary_rows_v.get_children():
                        c.queue_free()
                if sorted.is_empty():
                        _mk_label(summary_rows_v,
                                "Линейка пуста: живых юнитов нет.",
                                12, COL_SEC)
                for e in sorted:
                        var row := HBoxContainer.new()
                        row.add_theme_constant_override("separation", 6)
                        var sid := str(e.get("id", ""))
                        var alive := bool(e.get("alive", false))
                        # N26-D (читаемость строк юнитов, владелец 2026-12-19):
                        # имя и состояние выровнены по ширине (тот же приём, что
                        # в hud_info), а телеметрия — отдельной строкой с
                        # отступом: колонки чисел читаются по вертикали и
                        # длинный маршрут больше не ломает строку.
                        var txt := "%-17s %-13s %s" % [
                                _human_name(sid),
                                _lineage_state_text(e),
                                _lineage_route_text(e),
                        ]
                        if alive:
                                txt += "\n        топливо %.1f т · груз %.1f т · панели %d%%" % [
                                        float(e.get("fuel_kg", 0.0)) / 1000.0,
                                        float(e.get("hold_kg", 0.0)) / 1000.0,
                                        int(round(float(e.get("panel_health", 1.0)) * 100.0)),
                                ]
                        var l := Label.new()
                        l.text = txt
                        l.add_theme_font_size_override("font_size", 12)
                        l.add_theme_color_override("font_color",
                                Color(0.91, 0.93, 0.99) if alive
                                else Color(0.42, 0.46, 0.53))
                        l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
                        l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
                        row.add_child(l)
                        var b := Button.new()
                        b.text = BP_BTN_GLYPH
                        b.add_theme_font_size_override("font_size", 11)
                        b.set_meta("ship_id", sid)
                        if ships.has(sid):
                                b.tooltip_text = "Чертёж зонда"
                        else:
                                # A dead or gone unit publishes no telemetry:
                                # the button stays visible but honestly off.
                                b.disabled = true
                                b.tooltip_text = "Зонд погиб или ушёл из " \
                                        + "снапшотов: телеметрии для чертежа нет"
                        b.pressed.connect(func(): _on_blueprint_btn(sid))
                        row.add_child(b)
                        summary_rows_v.add_child(row)
        _rebuild_summary_tree()
        _refresh_summary_events()
        _refresh_summary_card()
        _refresh_summary_agents()


func _lineage_item_text(e: Dictionary) -> String:
        return "%s · %s" % [_human_name(str(e.get("id", ""))), _lineage_state_text(e)]


func _rebuild_summary_tree() -> void:
        summary_tree.clear()
        var roots := []
        for e in _lineage:
                if str(e.get("parent", "")) == "":
                        roots.append(e)
        roots.sort_custom(func(a, b):
                return str(a.get("id", "")) < str(b.get("id", "")))
        for r in roots:
                _add_lineage_branch(null, r)
        if _selected_lineage_id != "":
                var found := _tree_find(summary_tree.get_root(), _selected_lineage_id)
                if found != null:
                        found.select(0)


func _add_lineage_branch(parent_item: TreeItem, e: Dictionary) -> void:
        var item := summary_tree.create_item(parent_item)
        item.set_text(0, _lineage_item_text(e))
        item.set_metadata(0, str(e.get("id", "")))
        if not bool(e.get("alive", false)):
                # Погибшие серым, с причиной смерти (выбор владельца).
                item.set_custom_color(0, Color(0.52, 0.56, 0.64))
        for cid in e.get("children", []):
                var child: Dictionary = _lineage_by_id.get(cid, {})
                if not child.is_empty():
                        _add_lineage_branch(item, child)


func _tree_find(item: TreeItem, sid: String) -> TreeItem:
        if item == null:
                return null
        if str(item.get_metadata(0)) == sid:
                return item
        var ch := item.get_first_child()
        while ch != null:
                var found := _tree_find(ch, sid)
                if found != null:
                        return found
                ch = ch.get_next()
        return null


func _on_tree_selected() -> void:
        var item := summary_tree.get_selected()
        if item == null:
                return
        _selected_lineage_id = str(item.get_metadata(0))
        _refresh_summary_card()


## N25 (owner 2026-12-18): the summary's unit-card button opens the
## blueprint of the SELECTED unit -- the same _on_blueprint_btn(sid) path
## as the HUD fleet card and the per-ship rows.
func _on_summary_card_bp_btn() -> void:
        if _selected_lineage_id != "":
                _on_blueprint_btn(_selected_lineage_id)


func _ship_event_lines(sid: String, limit: int) -> Array:
        var out := []
        for ev in _event_log:
                var d: Dictionary = ev.get("data", {})
                var hit := false
                for key in ["ship_id", "unit_id", "child_id", "parent_id"]:
                        if str(d.get(key, "")) == sid:
                                hit = true
                                break
                if hit:
                        out.append(_fmt_event_line(ev))
        if out.size() > limit:
                out = out.slice(out.size() - limit, out.size())
        return out


func _refresh_summary_card() -> void:
        if summary_card == null:
                return
        # N25: the card button follows the selection; a unit without
        # live snapshot telemetry (dead, or the lineage knows it but the
        # space snapshot does not) is honestly disabled.
        if summary_card_btn != null:
                summary_card_btn.disabled = not (
                        _selected_lineage_id != "" and ships.has(_selected_lineage_id))
        if _selected_lineage_id == "":
                summary_card.text = "[color=#9fb0d0]Выберите юнит в древе: техпаспорт, маршрут, семья и биография. Погибшие — серым.[/color]"
                return
        var e: Dictionary = _lineage_by_id.get(_selected_lineage_id, {})
        if e.is_empty():
                return
        var t := ""
        t += "[b]%s[/b]  ·  поколение %d  ·  родился %s\n" % [
                _human_name(str(e.get("id", ""))),
                int(e.get("gen", 1)),
                fmt_years(float(e.get("born_tick", 0)) / TICKS_PER_YEAR),
        ]
        if bool(e.get("alive", false)):
                t += "\n[b]Техпаспорт[/b]\n"
                t += "Двигатель: %s · ступени: %d\n" % [
                        str(e.get("engine", "")), int(e.get("stages", 1)),
                ]
                t += "Сухая масса: %.1f т · бак: %.1f т\n" % [
                        float(e.get("dry_kg", 0.0)) / 1000.0,
                        float(e.get("fuel_cap_kg", 0.0)) / 1000.0,
                ]
                t += "Топливо: %.1f т · груз: %.1f т · наработка: %s ч\n" % [
                        float(e.get("fuel_kg", 0.0)) / 1000.0,
                        float(e.get("hold_kg", 0.0)) / 1000.0,
                        str(e.get("engine_hours", "?")),
                ]
                # PHYS stage 12 (§15): кластер — из отдельных модулей; отказ
                # бьёт по конкретному модулю, и техпаспорт это показывает.
                var m_ok := int(e.get("modules_ok", -1))
                var m_all := int(e.get("modules_mounted", -1))
                if m_all > 1:
                        t += "Модули привода: %d из %d стреляют\n" % [m_ok, m_all]
                var leak_pct := float(e.get("tank_leak_pct", 0.0))
                if leak_pct > 0.0:
                        t += "[color=#ffb36b]Течь бака: %.1f%% расхода на прожиге — переборка (refit) меняет уплотнения.[/color]\n" % leak_pct
                t += "Износ шины: %s · панели: %d%%\n" % [
                        str(e.get("bus_wear", "?")),
                        int(round(float(e.get("panel_health", 1.0)) * 100.0)),
                ]
                if bool(e.get("engine_worn", false)):
                        t += "[color=#ff8888]Двигатель выработан — нужна переборка (refit).[/color]\n"
                elif m_all > 1 and m_ok < m_all:
                        t += "[color=#ff8888]Модуль отказал — тяга кластера снижена.[/color]\n"
                t += "\n[b]Маршрут[/b]\n"
                t += "Состояние: %s\n" % _lineage_state_text(e)
                t += "Локация/цель: %s\n" % _lineage_route_text(e)
                t += "Посещено звёзд: %s\n" % str(e.get("visited_stars_n", 0))
        else:
                t += "\n[color=#ff8888]Погиб: %s[/color]\n" % str(e.get("death_cause", "?"))
                t += "Год смерти: %s · место: %s\n" % [
                        fmt_years(float(e.get("death_tick", 0)) / TICKS_PER_YEAR),
                        str(e.get("planet_id", "")),
                ]
        t += "\n[b]Семья[/b]\n"
        var pid := str(e.get("parent", ""))
        if pid == "":
                t += "Родитель: — (первое поколение)\n"
        else:
                t += "Родитель: %s\n" % _human_name(pid)
        var kids: Array = e.get("children", [])
        if kids.is_empty():
                t += "Дети: —\n"
        else:
                var parts := []
                for cid in kids:
                        var c: Dictionary = _lineage_by_id.get(cid, {})
                        var kid_alive := bool(c.get("alive", false)) if not c.is_empty() else true
                        parts.append(_human_name(cid) + (" (жив)" if kid_alive else " (†)"))
                t += "Дети: %s\n" % ", ".join(parts)
        t += "\n[b]Биография (лента)[/b]\n"
        var bio := _ship_event_lines(_selected_lineage_id, 12)
        if bio.is_empty():
                t += "[color=#9fb0d0]Событий этого юнита в ленте пока нет.[/color]"
        else:
                t += "\n".join(bio)
        summary_card.text = t


func _refresh_summary_events() -> void:
        if summary_events == null:
                return
        var lines := []
        var start := maxi(0, _event_log.size() - 30)
        for i in range(start, _event_log.size()):
                lines.append(_fmt_event_line(_event_log[i]))
        if lines.is_empty():
                summary_events.text = "[color=#9fb0d0]События появятся по мере хода симуляции.[/color]"
        else:
                lines.reverse()  # свежие сверху
                summary_events.text = "\n".join(lines)


# ===================== input =====================

func _navigate_keys(delta: float) -> void:
        var speed := cam_dist * 0.9 * delta
        var moved := false
        var dir := _cam_dir()
        var right := Vector3(dir.z, 0.0, -dir.x).normalized()
        var fwd := Vector3(-dir.x, 0.0, -dir.z).normalized()
        if Input.is_physical_key_pressed(KEY_W) or Input.is_physical_key_pressed(KEY_UP):
                cam_target += fwd * speed
                moved = true
        if Input.is_physical_key_pressed(KEY_S) or Input.is_physical_key_pressed(KEY_DOWN):
                cam_target -= fwd * speed
                moved = true
        if Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT):
                cam_target -= right * speed
                moved = true
        if Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT):
                cam_target += right * speed
                moved = true
        # Vertical movement: Space = up, Shift = down (requested by owner).
        if Input.is_physical_key_pressed(KEY_SPACE):
                cam_target.y += speed
                moved = true
        if Input.is_physical_key_pressed(KEY_SHIFT):
                cam_target.y -= speed
                moved = true
        if moved:
                cam_anim["active"] = false
                _update_cam_transform()


func _unhandled_input(event: InputEvent) -> void:
        # N26-A: an open blueprint card is the TOPMOST overlay — Esc
        # closes ONLY it: the summary stays, the mode and the view level
        # stay, nothing else fires (the old fallthrough let Esc switch
        # modes/levels under the card). Any other stray input dies here
        # too: the card is a full overlay, the scene behind it must not
        # react while the owner reads the drawing.
        if blueprint_panel != null and blueprint_panel.visible:
                if event is InputEventKey and event.pressed \
                                and event.keycode == KEY_ESCAPE:
                        _on_blueprint_close()
                        get_viewport().set_input_as_handled()
                return
        # N26 (владелец 2026-12-19: «меню» + эскейп-стек оверлеев). ПОЛНЫЙ
        # стек закрытия Esc, сверху вниз — каждый уровень закрывает ТОЛЬКО
        # себя, глотает Esc (set_input_as_handled) и возвращается:
        #   1. ЧЕРТЁЖ (вьюер N26-A) — блок выше, САМОЕ НАЧАЛО функции;
        #   2. МЕНЮ ПРОЦЕССА (N26-D) — блок сразу под этим комментарием;
        #   3. МЕНЮ СИМУЛЯЦИЙ (N26-C) — блок ниже (ветка simctl);
        #   4. ЧАТ (§58.9) → СВОДКА — существующая ветка summary_open ниже.
        # N26-D: меню процесса открыто → Esc закрывает только его.
        if process_menu != null and process_menu.open \
                        and event is InputEventKey and event.pressed \
                        and event.keycode == KEY_ESCAPE:
                _on_process_menu_close()
                get_viewport().set_input_as_handled()
                return
        # N26-C (TZ-SIM-MENU): меню симуляций открыто — Esc закрывает ТОЛЬКО
        # его (set_input_as_handled), остальной ввод съедает панель меню.
        if sim_menu != null and sim_menu.is_open():
                if event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
                        sim_menu.close()
                        get_viewport().set_input_as_handled()
                return
        # Меню-сводка открыто: Esc закрывает, остальной ввод съедает панель.
        if summary_open:
                if event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
                        # §58.9: the chat overlay sits ON TOP of the summary —
                        # the first Esc closes the CHAT, the second the summary.
                        if ai_chat_panel != null and ai_chat_panel.visible:
                                _on_ai_chat_close()
                        else:
                                _set_summary_open(false)
                        get_viewport().set_input_as_handled()
                return
        # Whole-planet chart (planet_map): ESC leaves back to the system view,
        # pan/zoom/click-select handle the rest.
        if mode == "planet_map" and map_panel.visible:
                # BUG FIX 2026-12-04 ("не могу выйти обратно в просмотр
                # звёздной системы"): this branch used to return for EVERY
                # event, so the ESC chain below was dead code in map mode.
                if event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
                        _send({"type": "view_planet", "planet_id": null})
                        return
                _map_input(event)
                if event is InputEventMouseButton and event.button_index in [
                                MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN, MOUSE_BUTTON_LEFT]:
                        get_viewport().set_input_as_handled()
                return
        # True when the 3D camera (orbit/pan/zoom keys) should respond.
        var cam_live := mode == "space" or mode == "surface"
        # Zoom range: space is a few hundred units, the section is metres
        # (from a 4 m close-up of a rover to the soft 700 m ceiling — the
        # far cap follows the pitch so the eye can never STAY above it).
        var zmin := 4.0 if mode == "surface" else 1.2
        var zmax := 420.0
        if mode == "surface":
                zmax = maxf(800.0, CAM_CEIL_M / maxf(0.10, sin(cam_pitch)))
        if event is InputEventMouseButton:
                if event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
                        if mode == "space":
                                _pick_at(event.position)
                elif event.button_index == MOUSE_BUTTON_WHEEL_UP and cam_live:
                        cam_dist = clampf(cam_dist * 0.88, zmin, zmax)
                        cam_anim["active"] = false
                        _update_cam_transform()
                elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN and cam_live:
                        cam_dist = clampf(cam_dist * 1.14, zmin, zmax)
                        cam_anim["active"] = false
                        _update_cam_transform()
                elif event.button_index == MOUSE_BUTTON_RIGHT and cam_live:
                        orbiting = event.pressed
                elif event.button_index == MOUSE_BUTTON_MIDDLE and cam_live:
                        panning = event.pressed
        elif event is InputEventMouseMotion and (orbiting or panning) and cam_live:
                cam_anim["active"] = false
                if orbiting:
                        cam_yaw -= event.relative.x * 0.006
                        cam_pitch = clampf(cam_pitch + event.relative.y * 0.005, 0.05, 1.5)
                if panning:
                        var dir := _cam_dir()
                        var right := Vector3(dir.z, 0.0, -dir.x).normalized()
                        var fwd := Vector3(-dir.x, 0.0, -dir.z).normalized()
                        var scale := cam_dist * 0.0016
                        cam_target -= right * event.relative.x * scale
                        cam_target += fwd * event.relative.y * scale
                _update_cam_transform()
        elif event is InputEventKey and event.pressed:
                if event.keycode == KEY_ESCAPE:
                        # galaxy <- system <- planet_map <- surface
                        if mode == "surface":
                                _switch_mode("planet_map")
                        elif mode == "planet_map":
                                _send({"type": "view_planet", "planet_id": null})
                        elif view_level == "system":
                                _switch_level("galaxy")
                elif cam_live:
                        # Q/E rotate the camera around the target (single key press).
                        if event.keycode == KEY_Q:
                                cam_yaw += 0.06
                                _update_cam_transform()
                        elif event.keycode == KEY_E:
                                cam_yaw -= 0.06
                                _update_cam_transform()


func _map_input(event: InputEvent) -> void:
        if event is InputEventMouseButton:
                if event.button_index == MOUSE_BUTTON_WHEEL_UP:
                        map_zoom = clampf(map_zoom * 1.3, _map_fit_zoom, 8.0)
                        _layout_map()
                        _sync_map_markers(_last_units, _last_wrecks)
                elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
                        map_zoom = clampf(map_zoom / 1.3, _map_fit_zoom, 8.0)
                        _layout_map()
                        _sync_map_markers(_last_units, _last_wrecks)
                elif event.button_index == MOUSE_BUTTON_LEFT:
                        map_dragging = event.pressed
                        if event.pressed:
                                map_press_pos = event.position
                        elif event.position.distance_to(map_press_pos) < 6.0:
                                _select_region_at(event.position)
        elif event is InputEventMouseMotion and map_dragging:
                map_offset += event.relative
                _layout_map()


## Chart coordinates of a mining-grid cell (the inverse of the marker sync).
func _map_pos_of_cell(gx: int, gy: int) -> Vector2:
        if map_tex == null or gy >= merc_row_y.size():
                return Vector2(-9999, -9999)
        var lon := (float(gx) + 0.5) / float(world_w) * 360.0 - 180.0
        return Vector2(
                (lon + 180.0) / 360.0 * float(map_tex.get_width()) * map_zoom,
                merc_row_y[gy] * map_zoom,
        )


## Screen hit-test for machine markers: rovers + the landing pad (the landed
## drone). Clicking a marker opens the section centred on that machine.
func _machine_at_screen(spos: Vector2) -> Vector2i:
        var anchor := MAP_ORIGIN + map_offset
        var best_d := 16.0
        var best := Vector2i(-1, -1)
        for u in _last_units:
                var d: float = (anchor + _map_pos_of_cell(int(u["x"]), int(u["y"]))).distance_to(spos)
                if d < best_d:
                        best_d = d
                        best = Vector2i(int(u["x"]), int(u["y"]))
        var bd: float = (anchor + _map_pos_of_cell(landing_site.x, landing_site.y)).distance_to(spos)
        if bd < best_d:
                best = Vector2i(landing_site.x, landing_site.y)
        return best


func _select_region_at(screen_pos: Vector2) -> void:
        """A click on the whole-planet chart picks the section to open.

        Inverse web Mercator: chart pixel -> latitude -> mining-grid cell
        (col=lon, row=lat) — the cell the 3D section will centre on.
        """
        if map_tex == null:
                return
        # A click outside the chart viewport (on the HUD panels) is not a
        # chart click — the old code selected a section from a panel click.
        if not _map_area().has_point(screen_pos):
                return
        var local := (screen_pos - MAP_ORIGIN - map_offset) / map_zoom
        var map_w := float(map_tex.get_width())
        var map_h := float(map_tex.get_height())
        if local.x < 0.0 or local.x >= map_w or local.y < 0.0 or local.y >= map_h:
                return
        # Machine markers win over the bare chart (owner 2026-12-05): a
        # click on a rover/pad dot opens the section on that machine with
        # the 80 m auto-approach.
        var mhit := _machine_at_screen(screen_pos)
        if mhit.x >= 0:
                selected_region = mhit
                focus_machine = true
                btn_open_region.visible = true
                btn_open_region.disabled = false
                btn_open_region.text = "Открыть участок — машина"
                _sync_map_markers(_last_units, _last_wrecks)
                return
        var lon := local.x / map_w * 360.0 - 180.0
        var y_top := _merc_y(85.0511)
        var my := y_top * (1.0 - 2.0 * local.y / map_h)
        var lat := rad_to_deg(2.0 * atan(exp(my)) - PI / 2.0)
        var gx := clampi(int(((lon + 180.0) / 360.0) * float(world_w)) % world_w, 0, world_w - 1)
        var gy := clampi(int((90.0 - lat) / 180.0 * float(world_h)), 0, world_h - 1)
        selected_region = Vector2i(gx, gy)
        focus_machine = false
        # The button must be clickable for the newly chosen spot (it stays
        # disabled after a previous "Загрузка участка..." otherwise).
        btn_open_region.visible = true
        btn_open_region.disabled = false
        btn_open_region.text = "Открыть участок (%d°, %d°)" % [gx, gy]
        _sync_map_markers(_last_units, _last_wrecks)


## Reference cell for "nearest": the current section centre in surface mode,
## the landing site on the whole-planet chart.
func _machine_ref_cell() -> Vector2i:
        if mode == "surface" and not region.is_empty():
                return Vector2i(int(region.get("cx", 0)), int(region.get("cy", 0)))
        return landing_site


## Nearest alive machine of `kind` ("rover" -> surface units, toroidal).
func _nearest_machine(kind: String) -> Vector2i:
        if kind == "drone":
                return landing_site
        var ref := _machine_ref_cell()
        var best := Vector2i(-1, -1)
        var best_d := 999999999
        for u in _last_units:
                if not bool(u.get("alive", true)):
                        continue
                var dx := int(u["x"]) - ref.x
                var dy := int(u["y"]) - ref.y
                if dx > world_w / 2:
                        dx -= world_w
                elif dx < -world_w / 2:
                        dx += world_w
                var d := dx * dx + dy * dy
                if d < best_d:
                        best_d = d
                        best = Vector2i(int(u["x"]), int(u["y"]))
        return best


## Unified patch opener (owner 2026-12-05: переход к машине должен работать
## ИЗ ЛЮБОГО режима — раньше в surface-режиме машина вне участка 160 км
## молча ничего не делала: ни одна ветка не срабатывала). Внутри участка —
## прямой подлёт 80 м; вне — переключение участка на лету (прибывший
## region_info пересобирает секцию вокруг машины, focus_machine сажает
## камеру рядом). С карты — старый путь через кнопку.
func _open_region_at(cell: Vector2i, label: String) -> void:
        if mode == "surface" and not region.is_empty():
                var off := _cell_offset_km(cell.x, cell.y)
                var half_km := float(region.get("patch_km", 160.0)) * 0.5
                if absf(off.x) <= half_km and absf(off.y) <= half_km:
                        var drop := _curv_drop_m(
                                sqrt(pow(off.x * 1000.0, 2.0) + pow(off.y * 1000.0, 2.0))
                        )
                        cam_pitch = 0.18
                        _set_camera(80.0, Vector3(
                                off.x * 1000.0,
                                _patch_height_bilinear_at(off.x, off.y) * 1000.0 - drop,
                                -off.y * 1000.0,
                        ))
                        return
        selected_region = cell
        focus_machine = true
        if mode == "planet_map":
                btn_open_region.visible = true
                btn_open_region.disabled = false
                btn_open_region.text = label
                _on_open_region_btn()
        else:
                _send({"type": "view_region", "cx": cell.x, "cy": cell.y})


## "К дрону": the landed probe itself (the pad) — the nearest drone machine.
func _on_goto_drone() -> void:
        _open_region_at(landing_site, "Открыть участок — дрон")


## "К роверу": the NEAREST alive rover (owner 2026-12-05 choice), with the
## automatic patch switch when it lies outside the current section.
func _on_goto_rover() -> void:
        var target := _nearest_machine("rover")
        if target.x < 0:
                _drone_notice("На поверхности нет роверов")
                return
        _open_region_at(target, "Открыть участок — ровер")


func _on_open_region_btn() -> void:
        if mode != "planet_map" or selected_region.x < 0:
                return
        # Ask the sim for the small true-scale 3D section (region_info arrives
        # asynchronously and switches to the surface mode when built).
        _send({
                "type": "view_region",
                "cx": selected_region.x,
                "cy": selected_region.y,
        })
        btn_open_region.text = "Загрузка участка..."
        btn_open_region.disabled = true


func _pick_at(screen_pos: Vector2) -> void:
        # Planets (system view) → stars → ships, by projected screen distance.
        # Planets and stars are tested FIRST: a docked or parked probe is drawn at
        # the same screen point as its host body, so a plain distance sort let the
        # probe steal every click on planets and stars.
        var best := ""
        var best_kind := ""
        var best_dist := PICK_RADIUS_PX
        # 1) planets — only visible in system view.
        if view_level == "system":
                for pid in planets:
                        var scr := _screen_pos_of(planets[pid]["node"].position)
                        if scr.x < -100:
                                continue
                        var d: float = scr.distance_to(screen_pos)
                        if d < best_dist:
                                best = pid
                                best_kind = "planet"
                                best_dist = d
        # 2) stars — always checked before ships. In the SYSTEM view the
        #    other stars are light-years away and their nodes are hidden
        #    (owner 2026-12-18, star scale) — only the selected star stays
        #    clickable: its system_root copies sit exactly there, and the
        #    click toggles back to the galaxy. Hidden stars must not win
        #    clicks from "empty" sky either.
        for sid in star_order:
                if view_level == "system" and sid != selected_star:
                        continue
                var scr := _screen_pos_of(stars[sid]["node"].position)
                if scr.x < -100:
                        continue
                var d: float = scr.distance_to(screen_pos)
                if d < best_dist:
                        best = sid
                        best_kind = "star"
                        best_dist = d
        # 3) ships — only "free-flying" ones.  A probe merged with its host body
        #    (ORBITING, LANDED, or window-wait) never beats that body because the
        #    body was already checked above.
        for sid in ships:
                var scr: Vector2 = ships[sid].get("scr", Vector2(-9999, -9999))
                if scr.x < -100:
                        continue
                var state := str(ships[sid]["data"].get("state", ""))
                if state in ["ORBITING", "LANDED"]:
                        continue  # visually merged with host → body wins, use fleet panel.
                var d: float = scr.distance_to(screen_pos)
                if d < best_dist:
                        best = sid
                        best_kind = "ship"
                        best_dist = d
        if best_kind == "ship":
                _select_ship(best)
        elif best_kind == "planet":
                selected_ship = ""
                if selected_planet == best:
                        # Second click on the selected planet -> open its surface map.
                        _send({"type": "view_planet", "planet_id": best})
                else:
                        selected_planet = best
                        btn_map.visible = true
                        btn_map.text = "Карта: %s" % str(all_planets[best]["name"])
                        _refresh_orbit(best)
        elif best_kind == "star":
                selected_ship = ""
                if view_level == "system" and best == selected_star:
                        _switch_level("galaxy")
                else:
                        _select_star(best)


# ============== N26-D: МЕНЮ ПРОЦЕССА (process_menu.gd) ==============
# Владелец 2026-12-19: «потрудись над удобством слежения за всем процессом,
# также должно быть меню». ЗДЕСЬ только тонкие хуки (кнопка в сводке,
# открытие/закрытие, кэш снапшотов, свёртка полётов): сами узлы, слои и
# рендер секций живут в process_menu.gd (CanvasLayer 22: НАД сводкой (20),
# ПОД вьюером чертежа (25) — комментарий о стеке оверлеев там же).
# Члены объявлены одним блоком в конце файла, чтобы ханки N26-D не
# пересекались с зонами агентов A (чертёж) и C (меню симуляций).

var process_menu: Node = null
var process_menu_btn: Button = null
var summary_flights_toggle: Button = null
var summary_flights_collapsed := false


func _setup_process_menu() -> void:
        # Хук N26-D из _ready: единственная точка сборки оверлея. Скрипт
        # грузится по пути (а не preload-константой), чтобы этот файл не знал
        # класса process_menu.gd — слияние между ветками остаётся текстовым.
        var pm_script: Script = load("res://process_menu.gd")
        process_menu = pm_script.new()
        add_child(process_menu)
        process_menu.setup(self)


func _on_process_menu_btn() -> void:
        # Открытие из сводки (кнопка рядом с API-КЛЮЧАМИ). Сводка остаётся
        # ПОД оверлеем: её 1 Гц насос lineage_info продолжает питать и меню
        # (флот/события), снапшоты — через note_snapshot в обоих хендлерах.
        if process_menu != null:
                process_menu.set_open(true)


func _on_process_menu_close() -> void:
        # Закрытие (Esc-стек — см. комментарий в _unhandled_input, кнопки
        # «Закрыть (Esc)» и «◀ Сводка» оверлея).
        if process_menu != null:
                process_menu.set_open(false)


func _on_summary_flights_toggle() -> void:
        # N26-D (эргономика сводки): свёртка длинной секции полётов — узкая
        # колонка отдаёт ширину древу/карточке/событиям.
        summary_flights_collapsed = not summary_flights_collapsed
        summary_rows_scroll.visible = not summary_flights_collapsed
        summary_flights_toggle.text = (
                "▸ полёты (свёрнуто)" if summary_flights_collapsed
                else "▾ список полётов")
        var col_panel: PanelContainer = summary_rows_scroll.get_parent().get_parent()
        col_panel.custom_minimum_size = (
                Vector2(170.0, 0.0) if summary_flights_collapsed
                else Vector2(360.0, 0.0))

