extends Node
## N26-D (owner directive 2026-12-19: «потрудись над удобством слежения за
## всем процессом, также должно быть меню») — the PROCESS MENU: one overlay
## to watch the WHOLE run — pace/health, fleet counters, milestones and the
## live event tail, all in one place, without digging through the four
## summary columns.
##
## PHYSICS POSITION (I-8, zero client physics): every number here is either
## (a) published verbatim by the gateway (snapshot keys: tps, real_tps,
## overloaded, multiplier, seed, tech_progress, events_history — the last
## one since N27-D, see below; lineage_info rows; sim_event packets), or
## (b) display arithmetic over already-published values — the
## same class as _refresh_summary's alive/dead counters (sums and maxima of
## the published fleet fields, no sim semantics). No new message type, no
## polling beyond this menu's own 2 Hz label repaint of cached state.
##
## WIRING: main.gd owns only the HOOKS (marker «N26-D»): the «МЕНЮ ПРОЦЕССА»
## button in the summary's chat footer (next to API-КЛЮЧИ, whose line itself
## belongs to another agent), open/close functions, and one note_snapshot(d)
## call in each snapshot handler. This node keeps its OWN CanvasLayer so
## main.gd stays a thin remote control.
##
## OVERLAY STACK (the layer numbers are the single source of truth — keep
## this comment in sync when adding an overlay):
##   3  galaxy overlay        5  planet-map layer     10 HUD root
##   20 MISSION SUMMARY                               22 PROCESS MENU (this)
##   25 blueprint viewer (agent A's N26-A territory)
## Esc close order (see main.gd _unhandled_input): чертёж → меню процесса →
## меню симуляций (N26-C) → чат → сводка.

const LAYER_N26D := 22
## Display-only mirror of main.gd's TICKS_PER_YEAR (525600 = 365 d x 1440 min;
## core/si.py owns the real convention). Used only to convert the published
## tick to years for fmt_years(); no sim semantics live here.
const TICKS_PER_YEAR := 525600.0
const REFRESH_S := 0.5           # label repaint cadence while open
const EVENTS_TAIL := 14           # last N sim_events shown, newest on top

const COL_TEXT := Color(0.91, 0.93, 0.99)
const COL_SEC := Color(0.62, 0.69, 0.82)
const COL_HEAD := Color(0.55, 0.85, 1.0)

# Set by main.gd (_setup_process_menu): the viewer root whose published
# state (sim_tick, tps, _lineage, _event_log, the note_snapshot cache) this
# menu renders. Untyped Node on purpose — main.gd must not know this file's
# class and this file must not force-load main.gd (merge hygiene).
var main: Node = null

# --- the overlay ---
var layer: CanvasLayer
var panel: Control
# Public section labels — the CLIENT-1 gate pins read their .text lengths.
var pace_label: Label
var fleet_label: Label
var milestones_label: Label
var events_label: RichTextLabel
var btn_unit_bp: Button

# --- captured from the last snapshot (note_snapshot) ---
var run_seed := -1
var real_tps := -1.0
## N36: измеренные шлюзом ТИКИ/с за окно — честный темп, который купил
## ползунок (не зависит от того, урезан ли stride ниже multiplier).
var real_ticks_s := -1.0
var server_overloaded := false
var snap_tps := 20.0
var snap_multiplier := 60.0
var snap_paused := false
var tech: Dictionary = {}

var open := false
var _clock := 0.0


func setup(owner_main: Node) -> void:
        main = owner_main
        _build()


func _build() -> void:
        layer = CanvasLayer.new()
        # The stack doc above: ABOVE the summary (20), BELOW the blueprint
        # viewer (25) — the quick-jump blueprint button must open its card
        # on top of this menu.
        layer.layer = LAYER_N26D
        layer.visible = false
        add_child(layer)
        panel = Control.new()
        panel.anchor_right = 1.0
        panel.anchor_bottom = 1.0
        panel.visible = false
        # STOP: the open menu replaces ALL input (the summary's policy).
        panel.mouse_filter = Control.MOUSE_FILTER_STOP
        layer.add_child(panel)
        var bg := ColorRect.new()
        bg.color = Color(0.02, 0.03, 0.06, 1.0)
        bg.anchor_right = 1.0
        bg.anchor_bottom = 1.0
        bg.mouse_filter = Control.MOUSE_FILTER_STOP
        panel.add_child(bg)

        var card := PanelContainer.new()
        card.add_theme_stylebox_override("panel", _pm_style())
        card.anchor_left = 0.07
        card.anchor_right = 0.93
        card.anchor_top = 0.05
        card.anchor_bottom = 0.95
        panel.add_child(card)
        var v := VBoxContainer.new()
        v.add_theme_constant_override("separation", 8)
        card.add_child(v)

        # -- header
        var head := HBoxContainer.new()
        head.add_theme_constant_override("separation", 10)
        v.add_child(head)
        var title := Label.new()
        title.text = "МЕНЮ ПРОЦЕССА"
        title.add_theme_font_size_override("font_size", 22)
        title.add_theme_color_override("font_color", COL_TEXT)
        head.add_child(title)
        var hint := Label.new()
        hint.text = "слежение за прогоном · всё из телеметрии шлюза"
        hint.add_theme_font_size_override("font_size", 12)
        hint.add_theme_color_override("font_color", COL_SEC)
        head.add_child(hint)
        var spacer := Control.new()
        spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        head.add_child(spacer)
        var close_btn := Button.new()
        close_btn.text = "Закрыть (Esc)"
        close_btn.add_theme_font_size_override("font_size", 13)
        close_btn.pressed.connect(_on_close_btn)
        head.add_child(close_btn)

        # -- two columns: numbers left, the event tail right
        var cols := HBoxContainer.new()
        cols.add_theme_constant_override("separation", 12)
        cols.size_flags_vertical = Control.SIZE_EXPAND_FILL
        v.add_child(cols)

        var left := VBoxContainer.new()
        left.add_theme_constant_override("separation", 4)
        left.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        cols.add_child(left)
        _mk_section(left, "ТЕМП И ЗДОРОВЬЕ")
        pace_label = _mk_lines(left)
        _mk_section(left, "ФЛОТ")
        fleet_label = _mk_lines(left)
        _mk_section(left, "ВЕХИ И ТЕХНОЛОГИИ")
        milestones_label = _mk_lines(left)

        var right := VBoxContainer.new()
        right.add_theme_constant_override("separation", 4)
        right.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        cols.add_child(right)
        _mk_section(right, "СОБЫТИЯ (лента, новые сверху)")
        var scroll := ScrollContainer.new()
        scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
        right.add_child(scroll)
        var events_holder := VBoxContainer.new()
        events_holder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        scroll.add_child(events_holder)
        events_label = RichTextLabel.new()
        events_label.bbcode_enabled = true
        events_label.add_theme_font_size_override("normal_font_size", 12)
        events_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        events_label.size_flags_vertical = Control.SIZE_EXPAND_FILL
        events_holder.add_child(events_label)

        # -- quick jumps: ONLY existing paths (the summary close machinery,
        # the view_lineage command, _on_blueprint_btn for the selected unit)
        var quick := HBoxContainer.new()
        quick.add_theme_constant_override("separation", 8)
        v.add_child(quick)
        var sum_btn := Button.new()
        sum_btn.text = "◀ Сводка"
        sum_btn.tooltip_text = "вернуться к сводке миссии"
        sum_btn.add_theme_font_size_override("font_size", 13)
        sum_btn.pressed.connect(_on_close_btn)
        quick.add_child(sum_btn)
        var lineage_btn := Button.new()
        lineage_btn.text = "Родословная"
        lineage_btn.tooltip_text = "закрыть меню и обновить родословную " \
                        + "(существующая команда view_lineage)"
        lineage_btn.add_theme_font_size_override("font_size", 13)
        lineage_btn.pressed.connect(_on_lineage_jump)
        quick.add_child(lineage_btn)
        btn_unit_bp = Button.new()
        btn_unit_bp.text = "Чертёж выделенного юнита"
        btn_unit_bp.add_theme_font_size_override("font_size", 13)
        btn_unit_bp.tooltip_text = "3D-модель и схема ступеней юнита, " \
                        + "выбранного в древе сводки"
        btn_unit_bp.disabled = true
        btn_unit_bp.pressed.connect(_on_unit_bp_btn)
        quick.add_child(btn_unit_bp)
        var src_spacer := Control.new()
        src_spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        quick.add_child(src_spacer)
        var src := Label.new()
        src.text = "источники: снапшоты шлюза · lineage_info (~1 Гц) · sim_event"
        src.add_theme_font_size_override("font_size", 11)
        src.add_theme_color_override("font_color", Color(0.42, 0.46, 0.55))
        quick.add_child(src)


## The hook main.gd calls from BOTH snapshot handlers (space + surface):
## capture the pace/health/tech fields the client itself does not keep.
## Additive-tolerant: a key a given snapshot kind omits keeps the last
## captured value (the ai_chat ride-policy precedent).
##
## N27-D (leftover 6): the additive `events_history` key (the gateway's
## bounded 128-row ring of the run's WORLD events — tick + kind + data,
## the exact sim_event payload) rides only on change/force; on receipt the
## tape SEEDS with the run's past (see _seed_events_history). The tape
## used to start only at console connection — a mid-run join saw an empty
## feed. Absent key (old gateways, snapshots between rides) -> today's
## behavior: no seeding, the live sim_event stream keeps the tape.
func note_snapshot(d: Dictionary) -> void:
        if d.has("seed"):
                run_seed = int(d["seed"])
        if d.has("real_tps"):
                real_tps = float(d["real_tps"])
        # N36: измеренный темп тиков (дословно; старый шлюз без поля
        # оставляет -1.0 — строка ниже честно деградирует).
        if d.has("real_ticks_s"):
                real_ticks_s = float(d["real_ticks_s"])
        if d.has("overloaded"):
                server_overloaded = bool(d["overloaded"])
        if d.has("tps"):
                snap_tps = float(d["tps"])
        if d.has("multiplier"):
                snap_multiplier = float(d["multiplier"])
        if d.has("paused"):
                snap_paused = bool(d["paused"])
        if d.has("tech_progress"):
                tech = d["tech_progress"]
        if d.has("events_history"):
                _seed_events_history(d["events_history"])


## N31-A (ночь 31, C1-6): сброс кэша при смене активной симуляции или
## рестарте (вызывается из sim_menu._reset_client_state). Прежде кэш
## переживал переключение: меню процесса показывало сид/вехи/темп
## ПРЕДЫДУЩЕГО прогона, пока новый шлюз не пришёл первый снапшот.
## tech = {} возвращает честную строку «блок tech_progress ещё не приходил».
func note_reset() -> void:
        run_seed = -1
        real_tps = -1.0
        real_ticks_s = -1.0
        server_overloaded = false
        snap_tps = 20.0
        snap_multiplier = 60.0
        snap_paused = false
        tech = {}


## N27-D (leftover 6): seed the tape with the run's PAST from the additive
## `events_history` snapshot key. Rows already on the live tape (streamed
## sim_events — the ring overlaps the stream by construction) are deduped
## by tick+kind+data identity; the rest PREPEND to main._event_log in the
## exact shape _on_sim_event appends ({"tick","kind","data"}), so the
## formatter and every reader of the log (this menu's tail, the summary
## feed) see one uniform tape. Caps do not grow: the display stays at
## EVENTS_TAIL and the log at main._EVENT_LOG_CAP — the seed never makes
## either bound bigger than what the menu already shows.
func _seed_events_history(rows_raw) -> void:
        if main == null or not (rows_raw is Array):
                return
        var rows: Array = rows_raw
        if rows.is_empty():
                return
        var seen := {}
        for ev in main._event_log:
                seen[_event_identity(ev)] = true
        var fresh: Array = []
        var fresh_seen := {}
        for row in rows:
                if not (row is Dictionary):
                        continue
                var candidate := {
                        "tick": int(row.get("tick", 0)),
                        "kind": str(row.get("kind", "")),
                        "data": row.get("data", {}),
                }
                var ident := _event_identity(candidate)
                if seen.has(ident) or fresh_seen.has(ident):
                        continue
                fresh_seen[ident] = true
                fresh.append(candidate)
        if fresh.is_empty():
                return
        # Prepend: every seeded row predates what the stream delivered to
        # THIS console (the ring holds events up to the snapshot's assembly;
        # anything newer arrived live and was deduped above), so the tape's
        # oldest-first order — which _events_refresh inverts for display —
        # stays honest.
        var merged: Array = fresh.duplicate()
        merged.append_array(main._event_log)
        var cap := int(main._EVENT_LOG_CAP)
        if merged.size() > cap:
                merged = merged.slice(merged.size() - cap)
        main._event_log = merged


## One event's identity for dedupe: tick + kind + the canonical (key-sorted)
## JSON of the payload — the same event serialized twice (a sim_event packet
## and its history row) yields identical strings.
func _event_identity(ev: Dictionary) -> String:
        return "%d|%s|%s" % [
                        int(ev.get("tick", 0)),
                        str(ev.get("kind", "")),
                        JSON.stringify(ev.get("data", {})),
        ]


func set_open(v: bool) -> void:
        if open == v:
                return
        open = v
        layer.visible = v
        panel.visible = v
        if v:
                refresh()
                _clock = 0.0


func is_open() -> bool:
        return open


func _process(delta: float) -> void:
        if not open:
                return
        _clock += delta
        if _clock >= REFRESH_S:
                _clock = 0.0
                refresh()


func refresh() -> void:
        if main == null:
                return
        pace_label.text = _pace_text()
        fleet_label.text = _fleet_text()
        milestones_label.text = _milestones_text()
        _events_refresh()
        # The blueprint quick-jump honestly needs a live selection from the
        # summary tree (and live telemetry for it: main.ships has the view).
        var sel := str(main._selected_lineage_id)
        btn_unit_bp.disabled = sel == "" or not bool(main.ships.has(sel))


## (i) ТЕМП И ЗДОРОВЬЕ — pace and run health, all from published numbers.
func _pace_text() -> String:
        var years := float(main.sim_tick) / TICKS_PER_YEAR
        var nominal := float(main.tps) * snap_multiplier / TICKS_PER_YEAR
        var t := ""
        t += "возраст прогона: %s · тик %d · %s\n" % [
                        main.fmt_years(years),
                        int(main.sim_tick),
                        "ПАУЗА" if snap_paused else "идёт",
                ]
        t += "темп номинал: ×%s → %.2f лет/с · честно: %s\n" % [
                        main._fmt_mult(snap_multiplier),
                        nominal,
                        main._rate_line(),
                ]
        # N36: тики/с — сравнение с ЗАПРОСОМ (tps × multiplier), не с
        # битами: варп-бит умышленно длинный (дороже 1/tps), и сравнение
        # бит/с с tps рисовало ложную «перегрузку» на здоровом варпе.
        var ticks_s := real_ticks_s
        if ticks_s < 0.0 and real_tps >= 0.0:
                ticks_s = real_tps * snap_multiplier  # старый шлюз
        var req := float(snap_tps) * snap_multiplier
        var svr := "—" if ticks_s < 0.0 else "%s" % main._fmt_big_ticks(ticks_s)
        t += "шлюз: %s тиков/с из %s · " % [svr, main._fmt_big_ticks(req)]
        if server_overloaded or main._overloaded():
                t += "перегрузка: ⚠ ДА — ПК не тянет запрошенный темп\n"
        else:
                t += "перегрузка: нет\n"
        t += "сид: %s" % (str(run_seed) if run_seed >= 0
                        else "— (ключ не приходил)")
        return t


## (ii) ФЛОТ — counters over the published lineage rows (display
## arithmetic: per-state counts and sums of the published fuel/hold fields,
## the same class as the summary's own alive/dead counters).
func _fleet_text() -> String:
        var alive := 0
        var dead := 0
        var transit := 0
        var orbiting := 0
        var landed := 0
        var fuel_kg := 0.0
        var hold_kg := 0.0
        var max_gen := 1
        for e in main._lineage:
                if bool(e.get("alive", false)):
                        alive += 1
                        fuel_kg += float(e.get("fuel_kg", 0.0))
                        hold_kg += float(e.get("hold_kg", 0.0))
                        max_gen = maxi(max_gen, int(e.get("gen", 1)))
                        var st := str(e.get("state", ""))
                        if st == "TRANSIT":
                                transit += 1
                        elif st == "ORBITING":
                                orbiting += 1
                        elif st == "LANDED":
                                landed += 1
                else:
                        dead += 1
        var t := ""
        t += "живых %d · погибло %d · всего %d\n" % [alive, dead, alive + dead]
        t += "по состояниям: в полёте %d · на орбите %d · на поверхности %d\n" % [
                        transit, orbiting, landed,
                ]
        t += "суммарно у живых: топливо %.1f т · трюмы %.1f т\n" % [
                        fuel_kg / 1000.0, hold_kg / 1000.0,
                ]
        t += "дронов в перелёте (внутрисистемные): %d\n" % int(main.drones.size())
        # N31-C (C1-9): an empty LIVING fleet has NO generation -- the old
        # «1» was a fabricated number on an empty list.
        t += "макс. поколение (живых): %s" % (
                str(max_gen) if alive > 0 else "—")
        return t


## (iii)-ВЕХИ — the milestone high-water marks vs the living population,
## from the snapshot's tech_progress block (published by sim.tech_progress()).
func _milestones_text() -> String:
        if tech.is_empty():
                return "блок tech_progress ещё не приходил — ждём первый снапшот."
        var m: Dictionary = tech.get("milestones", {})
        var now: Dictionary = tech.get("population_now", {})
        var req: Dictionary = tech.get("experiments_required", {})
        var proc: Dictionary = tech.get("processes_proven", {})
        var t := ""
        t += "уровень технологий: %s · экспериментов доказано: %s\n" % [
                        str(tech.get("tier", "?")),
                        str(tech.get("experiments_proven", "?")),
                ]
        t += "пороги: ур.3 — %s · ур.4 — %s\n" % [
                        str(req.get("tier_3", "?")), str(req.get("tier_4", "?")),
                ]
        t += "звёзды: рекорд %s · сейчас %s\n" % [
                        str(m.get("stars_reached", "?")), str(now.get("stars", "?")),
                ]
        t += "поколения: рекорд %s · сейчас %s\n" % [
                        str(m.get("generations", "?")), str(now.get("generations", "?")),
                ]
        t += "процессы: переработка %s · электроника %s · роверов собрано %s" % [
                        "да" if bool(proc.get("recycling", false)) else "нет",
                        "да" if bool(proc.get("electronics", false)) else "нет",
                        str(proc.get("rover_builds", "?")),
                ]
        return t


## (iii)-СОБЫТИЯ — the live tail of the sim_event stream, newest on top,
## every line bound to sim time by main's own event formatter.
func _events_refresh() -> void:
        var log: Array = main._event_log
        if log.is_empty():
                events_label.text = "[color=#9fb0d0]Событий ещё не было в этом " \
                                + "прогоне (лента живая; при подключении к идущему " \
                                + "прогону шлюз присылает и его недавнее прошлое — " \
                                + "ключ events_history).[/color]"
                return
        var lines := []
        var start := maxi(0, log.size() - EVENTS_TAIL)
        for i in range(log.size() - 1, start - 1, -1):
                lines.append(main._fmt_event_line(log[i]))
        events_label.text = "\n".join(lines)


# ---- quick-jump handlers (all existing main.gd paths) ----

func _on_close_btn() -> void:
        main._on_process_menu_close()


func _on_lineage_jump() -> void:
        # The same command the summary's 1 Hz pump sends; the fresh
        # lineage_info lands in the summary tree AND in this menu's counters.
        main._send({"type": "view_lineage"})
        main._on_process_menu_close()


func _on_unit_bp_btn() -> void:
        # The EXISTING summary path (agent A owns the card's internals; the
        # call site keeps its signature). The blueprint card is layer 25 —
        # it opens ABOVE this menu.
        var sel := str(main._selected_lineage_id)
        if sel != "":
                main._on_blueprint_btn(sel)


# ---- small UI helpers (local on purpose: main.gd's _mk_label add_childs
# the label itself, a trap AGENT.md documents; these mirror that contract) ----

func _mk_section(parent: Control, title: String) -> Label:
        var l := Label.new()
        l.text = title
        l.add_theme_font_size_override("font_size", 13)
        l.add_theme_color_override("font_color", COL_HEAD)
        parent.add_child(l)
        return l


func _mk_lines(parent: Control) -> Label:
        var l := Label.new()
        l.add_theme_font_size_override("font_size", 13)
        l.add_theme_color_override("font_color", COL_TEXT)
        l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
        l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        parent.add_child(l)
        return l


func _pm_style() -> StyleBoxFlat:
        var s := StyleBoxFlat.new()
        s.bg_color = Color(0.045, 0.06, 0.105, 0.94)
        s.set_corner_radius_all(8)
        s.set_content_margin_all(10)
        s.border_color = Color(0.30, 0.40, 0.60, 0.35)
        s.set_border_width_all(1)
        return s
