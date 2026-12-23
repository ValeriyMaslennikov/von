extends CanvasLayer
## N26-C (TZ-SIM-MENU, night 26): МЕНЮ СИМУЛЯЦИЙ — перезапуск с параметрами
## Вселенной и ПАРАЛЛЕЛЬНЫЕ прогоны (директива владельца 2026-12-19).
## ВСЯ логика меню живёт здесь; main.gd несёт только маленькие хуки с
## маркером «N26-C» (кнопка в Сводке, open/close, блок Esc в
## _unhandled_input, хук on_universe_rebuilt при повторном universe_info).
##
## Клиент остаётся пультом (I-8): ни одного числа он не вычисляет сам —
## карточка текущей симуляции и список параллельных прогонов приходят из
## GET /api/sims соответствующего шлюза, запуск — POST /api/sims
## ПЕРВИЧНОГО шлюза (первичный = тот, к которому клиент подключился при
## старте; дочерние шлюзы реестр НЕ держат — список всегда спрашиваем у
## первичного). Параллельность честная: одна симуляция = один процесс
## шлюза; клиент держит WebSocket только с АКТИВНОЙ симуляцией.
##
## HTTP — узлы HTTPRequest (неблокирующие); ошибки сети подписываются
## по-русски честно. N31-A (ночь 31): таймаут — ПЕР-УЗЛОВОЙ и накрывает
## ЧЕСТНЫЕ ОКНА СЕРВЕРА: список/карточка — 20 с (ленивые health-пробы детей
## в ловле Warp-догона держат ответ до ~5 с на ребёнка), запуск — 60 с
## (сервер ждёт здоровья дочернего шлюза до CHILD_HEALTH_TIMEOUT_S=45 с;
## прежние единые 5 с обрывали запрос → «Шлюз отказал в запуске: код 0» —
## зарегистрированный дефект владельца «HTTP 0.0»). Перезапуск идёт
## командой restart по WebSocket (поля galaxy_seed/galaxy_stars протокола
## N26-C), смена симуляции — горячая подмена активного peer + ПОЛНЫЙ
## сброс состояния клиента; подтверждение обоих — повторный universe_info
## от шлюза.

const COL_TEXT := Color(0.91, 0.93, 0.99)
const COL_SEC := Color(0.62, 0.69, 0.82)
const COL_WARN := Color(1.0, 0.62, 0.36)
const COL_OK := Color(0.36, 0.72, 0.48)
const REFRESH_PERIOD_S := 2.0
const CARD_PERIOD_S := 0.5
const SWITCH_TIMEOUT_MS := 8000
const RESTART_TIMEOUT_MS := 8000
# N31-A: честные окна (см. шапку): список/карточка — широкое окно ленивых
# проб, спавн — серверное окно старта ребёнка (45 с) + запас.
const LIST_HTTP_TIMEOUT_S := 20.0
const SPAWN_HTTP_TIMEOUT_S := 60.0
# Заголовки POST /api/sims (не константа: PackedStringArray — рантайм-тип).
var JSON_HEADERS := PackedStringArray(["Content-Type: application/json"])

var main = null  # Node3D из main.gd; доступ динамический, состояние не копируется

var panel: Control
var card_l: RichTextLabel
var list_v: VBoxContainer
var status_l: Label
# ---- форма «НОВАЯ СИМУЛЯЦИЯ» ----
var new_seed_in: LineEdit
var new_galaxy_chk: CheckBox
var new_gseed_in: LineEdit
var new_gstars_in: LineEdit
var new_bots_sp: SpinBox
var new_tps_sp: SpinBox
var new_launch_btn: Button
# ---- форма «ПЕРЕЗАПУСТИТЬ ТЕКУЩУЮ С ПАРАМЕТРАМИ» ----
var rst_seed_in: LineEdit
var rst_galaxy_chk: CheckBox
var rst_gseed_in: LineEdit
var rst_gstars_in: LineEdit

# HTTP-узлы: список (первичный), карточка (текущий шлюз), запуск (POST).
var _http_list: HTTPRequest
var _http_current: HTTPRequest
var _http_spawn: HTTPRequest
var _http_list_busy := false
var _http_current_busy := false
var _http_spawn_busy := false

# Последние ответы шлюзов (каждое число на экране — отсюда, не выдумано).
var _primary_payload: Dictionary = {}
var _current_me: Dictionary = {}
var _rows_sig := ""
# e2e-сентинелы (client_check): последний собранный запуск/рестарт.
var last_spawn_request: Dictionary = {}
var last_spawn_json := ""
var last_spawn_url := ""
var last_restart_command: Dictionary = {}

# Служебное состояние меню.
var primary_api_base := ""
var primary_port := 8765
var _universe_seen := false
var _restart_pending := false
var _restart_sent_ms := 0
var _switch_pending_port := 0
var _switch_sent_ms := 0
var _refresh_clock := 0.0
var _card_clock := 0.0


func _ready() -> void:
        layer = 30  # над сводкой (20), картой планеты (5) и HUD (10)
        _remember_primary()
        _build_menu()
        _http_list = _make_http("_on_list_completed", LIST_HTTP_TIMEOUT_S)
        add_child(_http_list)
        _http_current = _make_http("_on_current_completed", LIST_HTTP_TIMEOUT_S)
        add_child(_http_current)
        _http_spawn = _make_http("_on_spawn_completed", SPAWN_HTTP_TIMEOUT_S)
        add_child(_http_spawn)


## Первичный шлюз запоминается при старте: адрес, к которому клиент
## подключился изначально (константа WS_URL файла main.gd). Дочерние шлюзы
## реестр не держат — список параллельных прогонов всегда у первичного.
func _remember_primary() -> void:
        var ws_url: String = main.WS_URL
        var host := ws_url
        if host.begins_with("ws://"):
                host = host.substr(5)
        elif host.begins_with("wss://"):
                host = host.substr(6)
        var hostport := host.split("/")[0]
        primary_api_base = "http://" + hostport
        var parts := hostport.split(":")
        if parts.size() >= 2:
                primary_port = int(parts[1])


func _api_base_of(ws_url: String) -> String:
        var host := ws_url
        if host.begins_with("ws://"):
                host = host.substr(5)
        return "http://" + host.split("/")[0]


func current_port() -> int:
        var base := _api_base_of(str(main.ws_url))
        var parts := base.split(":")
        if parts.size() >= 2:
                return int(parts[parts.size() - 1])
        return primary_port


## N31-A: таймаут — аргумент (см. шапку файла): у спавна своё честное окно.
func _make_http(handler: String, timeout_s: float) -> HTTPRequest:
        var hr := HTTPRequest.new()
        hr.timeout = timeout_s
        hr.request_completed.connect(Callable(self, handler))
        return hr


# ===================== открытие/закрытие =====================

func open() -> void:
        if panel == null:
                return
        panel.visible = true
        if new_seed_in.text.strip_edges() == "":
                _prefill_forms()
        _refresh_clock = REFRESH_PERIOD_S  # первое обновление — сразу
        _refresh_all()


func close() -> void:
        if panel != null:
                panel.visible = false


func is_open() -> bool:
        return panel != null and panel.visible


func _set_status(text: String, warn := false) -> void:
        if status_l == null:
                return
        status_l.text = text
        status_l.add_theme_color_override(
                "font_color", COL_WARN if warn else COL_SEC)


## N39 (hermeticity + UX): whether an OPERATION owns the status line —
## a spawn POST is in flight, a gateway switch awaits its snapshot, a
## restart awaits the rebuild. The PERIODIC list refresh (an ambient
## health probe of the primary gateway) must NOT overwrite those stateful
## notices with its own environmental complaint: while the owner is
## mid-operation the line belongs to the operation (LESSONS §8: the
## interface speaks RELEVANTLY; the ambient probe repeats every period
## and gets its turn the moment the operation resolves).
func _op_pending() -> bool:
        return _http_spawn_busy or _switch_pending_port > 0 or _restart_pending


# ===================== сборка UI =====================

func _build_menu() -> void:
        panel = Control.new()
        panel.anchor_right = 1.0
        panel.anchor_bottom = 1.0
        panel.visible = false
        panel.mouse_filter = Control.MOUSE_FILTER_STOP
        add_child(panel)
        var bg := ColorRect.new()
        bg.color = Color(0.02, 0.03, 0.06, 1.0)
        bg.anchor_right = 1.0
        bg.anchor_bottom = 1.0
        bg.mouse_filter = Control.MOUSE_FILTER_STOP
        panel.add_child(bg)
        var root := VBoxContainer.new()
        root.set_anchors_preset(Control.PRESET_FULL_RECT)
        root.offset_left = 14
        root.offset_top = 10
        root.offset_right = -14
        root.offset_bottom = -10
        root.add_theme_constant_override("separation", 8)
        panel.add_child(root)

        var head := HBoxContainer.new()
        head.add_theme_constant_override("separation", 12)
        root.add_child(head)
        var title := Label.new()
        title.text = "МЕНЮ СИМУЛЯЦИЙ"
        title.add_theme_font_size_override("font_size", 22)
        title.add_theme_color_override("font_color", COL_TEXT)
        head.add_child(title)
        var spacer := Control.new()
        spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        head.add_child(spacer)
        head.add_child(main._mk_button("Закрыть (Esc)", close))

        var cols := HBoxContainer.new()
        cols.size_flags_vertical = Control.SIZE_EXPAND_FILL
        cols.add_theme_constant_override("separation", 10)
        root.add_child(cols)

        # Колонка 1: карточка ТЕКУЩЕЙ симуляции.
        var card_box := _column(cols, "ТЕКУЩАЯ СИМУЛЯЦИЯ", 330.0)
        card_l = RichTextLabel.new()
        card_l.bbcode_enabled = true
        card_l.add_theme_font_size_override("normal_font_size", 13)
        card_l.size_flags_vertical = Control.SIZE_EXPAND_FILL
        card_box.add_child(card_l)
        card_box.add_child(main._mk_button("ОБНОВИТЬ", _on_refresh_btn))

        # Колонка 2: список параллельных прогонов (данные первичного шлюза).
        var list_box := _column(cols, "ПАРАЛЛЕЛЬНЫЕ СИМУЛЯЦИИ", 440.0)
        var list_hint := ("список держит первичный шлюз (порт %d); "
                + "переключение меняет активное соединение") % primary_port
        main._mk_label(list_box, list_hint, 11, COL_SEC)
        var scroll := ScrollContainer.new()
        scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
        scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
        list_box.add_child(scroll)
        list_v = VBoxContainer.new()
        list_v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        list_v.add_theme_constant_override("separation", 3)
        scroll.add_child(list_v)

        # Колонка 3: формы запуска и перезапуска.
        var form_box := _column(cols, "УПРАВЛЕНИЕ", 400.0)
        _build_new_form(form_box)
        form_box.add_child(HSeparator.new())
        _build_restart_form(form_box)

        status_l = Label.new()
        status_l.add_theme_font_size_override("font_size", 13)
        status_l.add_theme_color_override("font_color", COL_SEC)
        status_l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
        status_l.custom_minimum_size = Vector2(0, 42)
        root.add_child(status_l)
        _set_status("")


func _column(parent: Control, title: String, min_w: float) -> VBoxContainer:
        var p := PanelContainer.new()
        p.add_theme_stylebox_override("panel", main._panel_style())
        p.custom_minimum_size = Vector2(min_w, 0)
        p.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        p.size_flags_vertical = Control.SIZE_EXPAND_FILL
        parent.add_child(p)
        var v := VBoxContainer.new()
        v.add_theme_constant_override("separation", 6)
        p.add_child(v)
        main._mk_label(v, title, 13, COL_TEXT)
        return v


func _form_row(parent: Control, label_text: String) -> HBoxContainer:
        var row := HBoxContainer.new()
        row.add_theme_constant_override("separation", 6)
        parent.add_child(row)
        main._mk_label(row, label_text, 12, COL_SEC)
        return row


func _line_edit(placeholder: String, w: float) -> LineEdit:
        var le := LineEdit.new()
        le.placeholder_text = placeholder
        le.custom_minimum_size = Vector2(w, 0)
        return le


func _build_new_form(box: VBoxContainer) -> void:
        main._mk_label(box, "НОВАЯ СИМУЛЯЦИЯ (запуск параллельно)", 13, COL_TEXT)
        var seed_row := _form_row(box, "сид:")
        new_seed_in = _line_edit("целое число", 110)
        seed_row.add_child(new_seed_in)
        seed_row.add_child(main._mk_button("случайный", _on_new_random_seed))
        var gal_row := HBoxContainer.new()
        gal_row.add_theme_constant_override("separation", 6)
        box.add_child(gal_row)
        new_galaxy_chk = CheckBox.new()
        new_galaxy_chk.text = "сгенерированная галактика"
        new_galaxy_chk.add_theme_font_size_override("font_size", 12)
        gal_row.add_child(new_galaxy_chk)
        var gseed_row := _form_row(box, "сид галактики:")
        new_gseed_in = _line_edit("например 777", 110)
        gseed_row.add_child(new_gseed_in)
        gseed_row.add_child(main._mk_button("случ.", _on_new_random_gseed))
        var stars_row := _form_row(box, "звёзд (4..200):")
        new_gstars_in = _line_edit("32", 80)
        new_gstars_in.text = "32"
        stars_row.add_child(new_gstars_in)
        var bots_row := _form_row(box, "зондов:")
        new_bots_sp = SpinBox.new()
        new_bots_sp.min_value = 0
        new_bots_sp.max_value = 64
        new_bots_sp.value = 2
        new_bots_sp.custom_minimum_size = Vector2(90, 0)
        bots_row.add_child(new_bots_sp)
        var tps_row := _form_row(box, "tps (0.5..60):")
        new_tps_sp = SpinBox.new()
        new_tps_sp.min_value = 0.5
        new_tps_sp.max_value = 60.0
        new_tps_sp.step = 0.5
        new_tps_sp.value = 10.0
        new_tps_sp.custom_minimum_size = Vector2(90, 0)
        tps_row.add_child(new_tps_sp)
        var launch_btn: Button = main._mk_button(
                "ЗАПУСТИТЬ ПАРАЛЛЕЛЬНО", _on_launch_pressed)
        new_launch_btn = launch_btn
        launch_btn.custom_minimum_size = Vector2(240, 0)
        launch_btn.add_theme_font_size_override("font_size", 14)
        box.add_child(launch_btn)


func _build_restart_form(box: VBoxContainer) -> void:
        main._mk_label(box, "ПЕРЕЗАПУСТИТЬ ТЕКУЩУЮ С ПАРАМЕТРАМИ", 13, COL_TEXT)
        var seed_row := _form_row(box, "сид (пусто = текущий):")
        rst_seed_in = _line_edit("текущий сид", 110)
        seed_row.add_child(rst_seed_in)
        var gal_row := HBoxContainer.new()
        gal_row.add_theme_constant_override("separation", 6)
        box.add_child(gal_row)
        rst_galaxy_chk = CheckBox.new()
        rst_galaxy_chk.text = "сгенерированная галактика"
        rst_galaxy_chk.add_theme_font_size_override("font_size", 12)
        gal_row.add_child(rst_galaxy_chk)
        var gseed_row := _form_row(box, "сид галактики:")
        rst_gseed_in = _line_edit("например 777", 110)
        gseed_row.add_child(rst_gseed_in)
        gseed_row.add_child(main._mk_button("случ.", _on_rst_random_gseed))
        var stars_row := _form_row(box, "звёзд (4..200):")
        rst_gstars_in = _line_edit("32", 80)
        rst_gstars_in.text = "32"
        stars_row.add_child(rst_gstars_in)
        var restart_btn: Button = main._mk_button(
                "ПЕРЕЗАПУСТИТЬ", _on_restart_pressed)
        restart_btn.add_theme_font_size_override("font_size", 14)
        box.add_child(restart_btn)


# ===================== предзаполнение =====================

func _prefill_forms() -> void:
        if new_seed_in.text.strip_edges() == "":
                new_seed_in.text = str(_random_seed())
        if new_gstars_in.text.strip_edges() == "":
                new_gstars_in.text = "32"
        # Рестарт-форма — из последнего честного me-блока текущего шлюза.
        if _current_me.is_empty():
                return
        rst_seed_in.text = str(_current_me.get("seed", ""))
        var gal = _current_me.get("galaxy", null)
        var on_mode: bool = gal is Dictionary and not (gal as Dictionary).is_empty()
        rst_galaxy_chk.button_pressed = on_mode
        if on_mode:
                var g: Dictionary = gal
                rst_gseed_in.text = str(g.get("seed", ""))
                rst_gstars_in.text = str(g.get("stars", "32"))
        else:
                rst_gseed_in.text = ""


func _random_seed() -> int:
        return 1 + (randi() % 99999)


func _on_new_random_seed() -> void:
        new_seed_in.text = str(_random_seed())


func _on_new_random_gseed() -> void:
        new_gseed_in.text = str(_random_seed())
        if not new_galaxy_chk.button_pressed:
                new_galaxy_chk.button_pressed = true


func _on_rst_random_gseed() -> void:
        rst_gseed_in.text = str(_random_seed())
        if not rst_galaxy_chk.button_pressed:
                rst_galaxy_chk.button_pressed = true


func _on_refresh_btn() -> void:
        _refresh_all()


# ===================== периодика =====================

func _process(delta: float) -> void:
        # N31-A: watchdog работают и при закрытом меню — их честные строки
        # обязаны дойти до владельца, а не зависнуть вместе с окном.
        if _switch_pending_port > 0 \
                        and Time.get_ticks_msec() - _switch_sent_ms > SWITCH_TIMEOUT_MS:
                _set_status("Порт %d не отвечает: шлюз не поднялся или уже закрыт."
                        % _switch_pending_port, true)
                _switch_pending_port = 0
        # N31-A (C1-10): у рестарта — тот же честный watchdog, что и у
        # переключения: мёртвый шлюз не должен держать «ждём пересборку…»
        # вечно.
        if _restart_pending \
                        and Time.get_ticks_msec() - _restart_sent_ms > RESTART_TIMEOUT_MS:
                _restart_pending = false
                _set_status("Шлюз не пересобрал вселенную за %d с — нет ответа; проверьте шлюз."
                        % (RESTART_TIMEOUT_MS / 1000), true)
        if not is_open():
                return
        _refresh_clock += delta
        if _refresh_clock >= REFRESH_PERIOD_S:
                _refresh_clock = 0.0
                _refresh_all()
        _card_clock += delta
        if _card_clock >= CARD_PERIOD_S:
                _card_clock = 0.0
                _render_card()


func _refresh_all() -> void:
        _request_list()
        _request_current()


func _request_list() -> void:
        if _http_list == null or _http_list_busy:
                return
        _http_list_busy = true
        var err := _http_list.request(primary_api_base + "/api/sims")
        if err != OK:
                _http_list_busy = false
                _set_status(
                        "Не удалось спросить список у первичного шлюза (%s)."
                        % primary_api_base, true)


func _request_current() -> void:
        if _http_current == null or _http_current_busy:
                return
        _http_current_busy = true
        var err := _http_current.request(
                _api_base_of(str(main.ws_url)) + "/api/sims")
        if err != OK:
                _http_current_busy = false


# ===================== ответы HTTP =====================

func _on_list_completed(_result: int, code: int, _headers: PackedStringArray,
                body: PackedByteArray) -> void:
        _http_list_busy = false
        if not is_open():
                return
        if code != 200 or body.size() == 0:
                # N39: the ambient probe stays silent while an operation
                # owns the line (the busy/switch/spawn notices are
                # STATEFUL; the list failure is a repeating environmental
                # fact that gets its turn right after).
                if _op_pending():
                        return
                _set_status("Первичный шлюз не дал список (HTTP %d)." % code, true)
                return
        var data = JSON.parse_string(body.get_string_from_utf8())
        if data is Dictionary:
                _primary_payload = data
                _render_rows()


func _on_current_completed(_result: int, code: int, _headers: PackedStringArray,
                body: PackedByteArray) -> void:
        _http_current_busy = false
        if not is_open():
                return
        if code != 200 or body.size() == 0:
                return  # карточка остаётся на локальном состоянии клиента
        var data = JSON.parse_string(body.get_string_from_utf8())
        if data is Dictionary and data.get("me", {}) is Dictionary:
                _current_me = data.get("me", {})
                _render_card()
                if rst_seed_in.text.strip_edges() == "":
                        _prefill_forms()


func _on_spawn_completed(result: int, code: int, _headers: PackedStringArray,
                body: PackedByteArray) -> void:
        # N31-A: кнопка и busy-флаг освобождаются ВСЕГДА — даже если меню
        # успели закрыть (прежний ранний return оставлял кнопку выключенной
        # навсегда, зарегистрированный дефект C1-11).
        _http_spawn_busy = false
        if new_launch_btn != null:
                new_launch_btn.disabled = false
        if not is_open():
                return
        if result == HTTPRequest.RESULT_SUCCESS and code == 200 \
                        and body.size() > 0:
                var data = JSON.parse_string(body.get_string_from_utf8())
                if data is Dictionary:
                        var port := int(data.get("port", 0))
                        _set_status("Симуляция запущена на порту %d — нажмите «ПЕРЕКЛЮЧИТЬСЯ» в списке."
                                % port)
                        _refresh_all()
                        return
        # N31-A (C1-11): result-коды Godot честно подписаны по-русски —
        # «код 0» без причины и был загадкой владельца («HTTP 0.0»).
        var cause := ""
        match result:
                HTTPRequest.RESULT_CANT_CONNECT:
                        cause = "первичный шлюз не принял соединение (порт занят или шлюз упал)"
                HTTPRequest.RESULT_CANT_RESOLVE:
                        cause = "адрес первичного шлюза не разрешается"
                HTTPRequest.RESULT_CONNECTION_ERROR:
                        cause = "соединение оборвалось на середине"
                HTTPRequest.RESULT_NO_RESPONSE:
                        cause = "шлюз не дал HTTP-ответа"
                HTTPRequest.RESULT_TIMEOUT:
                        cause = "ответ не пришёл за %d с — дочерний шлюз стартует дольше окна; список обновится, когда ребёнок поднимется" \
                                % int(SPAWN_HTTP_TIMEOUT_S)
                HTTPRequest.RESULT_REQUEST_FAILED:
                        cause = "шлюз отверг запрос"
                _:
                        cause = "ошибка сети запроса (код результата %d)" % result
        var detail := cause
        if result == HTTPRequest.RESULT_SUCCESS:
                detail = "код " + str(code)
                if body.size() > 0:
                        var err_data = JSON.parse_string(body.get_string_from_utf8())
                        if err_data is Dictionary \
                                        and str(err_data.get("detail", "")) != "":
                                detail = str(err_data["detail"])
        _set_status("Шлюз отказал в запуске: %s." % detail, true)


## Тестовый/HTTP-хук: применить ответ GET /api/sims (или подсунуть его
## напрямую в e2e). from_primary — список+me первичного, иначе me текущего.
func apply_sims_payload(data: Dictionary, from_primary := true) -> void:
        if from_primary:
                _primary_payload = data
                _render_rows()
        else:
                _current_me = data.get("me", {})
                _render_card()
                if rst_seed_in.text.strip_edges() == "":
                        _prefill_forms()


# ===================== карточка текущей =====================

func _render_card() -> void:
        if card_l == null:
                return
        var m = main
        var port := current_port()
        var seed_txt := "?"
        var universe_txt := "реальное соседство (запросите у шлюза)"
        var bots_txt := "?"
        if not _current_me.is_empty():
                seed_txt = str(_current_me.get("seed", "?"))
                bots_txt = str(_current_me.get("bots", "?"))
                var gal = _current_me.get("galaxy", null)
                if gal is Dictionary and not (gal as Dictionary).is_empty():
                        universe_txt = "галактика · сид %s · %s звёзд" % [
                                str(gal.get("seed", "?")),
                                str(gal.get("stars", "?")),
                        ]
        var prim_txt := " (первичный)" if port == primary_port else ""
        var conn_state := "нет"
        if m.peer != null:
                conn_state = "открыто" \
                        if m.peer.get_ready_state() == WebSocketPeer.STATE_OPEN \
                        else "подключается…"
        var lines := [
                "[color=#9fb0d0]порт:[/color] %d%s" % [port, prim_txt],
                "[color=#9fb0d0]сид:[/color] %s" % seed_txt,
                "[color=#9fb0d0]Вселенная:[/color] %s" % universe_txt,
                "[color=#9fb0d0]зондов при старте:[/color] %s · [color=#9fb0d0]в флоте:[/color] %d"
                                % [bots_txt, m.ships.size()],
                "[color=#9fb0d0]tps:[/color] %.1f · [color=#9fb0d0]множитель:[/color] ×%d"
                                % [float(m.tps), int(m.multiplier)],
                "[color=#9fb0d0]возраст:[/color] %s · [color=#9fb0d0]тик:[/color] %d"
                                % [m.fmt_years(float(m.sim_years)), int(m.sim_tick)],
                "[color=#9fb0d0]соединение:[/color] %s (%s)"
                                % [str(m.ws_url), conn_state],
        ]
        card_l.text = "\n".join(lines)


# ===================== список симуляций =====================

## Общие поля строки: нормализуем и me первичного, и params ребёнка к одной
## форме {seed, galaxy_seed, galaxy_stars, bots, tps}.
func _row_params(seed_v, gseed_v, gstars_v, bots_v, tps_v) -> Dictionary:
        return {
                "seed": seed_v,
                "galaxy_seed": gseed_v,
                "galaxy_stars": gstars_v,
                "bots": bots_v,
                "tps": tps_v,
        }


func _row_params_text(p: Dictionary) -> String:
        var txt := "сид %s" % str(p.get("seed", "?"))
        var gseed_v = p.get("galaxy_seed", null)
        if gseed_v == null:
                txt += " · реальное соседство"
        else:
                txt += " · галактика %s/%s" % [
                        str(gseed_v), str(p.get("galaxy_stars", "?")),
                ]
        if str(p.get("bots", "")) != "":
                txt += " · %s бот." % str(p.get("bots"))
        if str(p.get("tps", "")) != "":
                txt += " · tps %s" % str(p.get("tps"))
        return txt


func _render_rows() -> void:
        if list_v == null:
                return
        var me: Dictionary = _primary_payload.get("me", {})
        var children: Array = _primary_payload.get("children", [])
        var sig := JSON.stringify({
                "me": [me.get("seed"), me.get("galaxy"), me.get("years"), me.get("tick")],
                "kids": children,
                "cur": current_port(),
        })
        if sig == _rows_sig:
                return
        _rows_sig = sig
        for c in list_v.get_children():
                c.queue_free()
        if me.is_empty():
                var empty := Label.new()
                empty.text = "Первичный шлюз ещё не ответил — список пуст."
                empty.add_theme_font_size_override("font_size", 12)
                empty.add_theme_color_override("font_color", COL_SEC)
                list_v.add_child(empty)
                return
        var gal = me.get("galaxy", null)
        var gseed_v = gal.get("seed", null) if gal is Dictionary else null
        var gstars_v = gal.get("stars", null) if gal is Dictionary else null
        _add_row(primary_port, _row_params(
                        me.get("seed"), gseed_v, gstars_v,
                        me.get("bots"), me.get("tps")),
                me.get("years"), me.get("tick"), true)
        for ch in children:
                var p: Dictionary = ch.get("params", {})
                _add_row(int(ch.get("port", 0)), _row_params(
                                p.get("seed"), p.get("galaxy_seed"),
                                p.get("galaxy_stars"), p.get("bots"), p.get("tps")),
                        ch.get("years"), ch.get("tick"),
                        bool(ch.get("alive", false)),
                        bool(ch.get("warming", false)))


func _add_row(port: int, p: Dictionary, years_v, tick_v, alive: bool,
                warming := false) -> void:
        var m = main
        var row := HBoxContainer.new()
        row.add_theme_constant_override("separation", 8)
        list_v.add_child(row)
        var port_l := Label.new()
        port_l.text = ":%d" % port
        port_l.add_theme_font_size_override("font_size", 14)
        port_l.add_theme_color_override("font_color", COL_TEXT)
        port_l.custom_minimum_size = Vector2(58, 0)
        row.add_child(port_l)
        var info := Label.new()
        info.add_theme_font_size_override("font_size", 12)
        info.add_theme_color_override("font_color", COL_SEC)
        info.size_flags_horizontal = Control.SIZE_EXPAND_FILL
        var age_txt := "—"
        if years_v is float or years_v is int:
                age_txt = m.fmt_years(float(years_v))
        info.text = _row_params_text(p) + "\nвозраст %s · тик %s" % [age_txt, str(tick_v)]
        row.add_child(info)
        var status := Label.new()
        status.add_theme_font_size_override("font_size", 12)
        # N31-A (C2-8): warming — аддитивное поле шлюза (возраст ребёнка ещё
        # внутри стартового окна 45 с): процесс жив, но догоняет варп;
        # «не отвечает» для такого ребёнка — ложь, пугавшая владельца
        # сразу после «Симуляция запущена на порту %d».
        if warming:
                status.text = "стартует…" if not alive else "жив (стартует)"
        else:
                status.text = "жив" if alive else "не отвечает"
        status.add_theme_color_override(
                "font_color", COL_OK if alive else COL_SEC if warming else COL_WARN)
        row.add_child(status)
        var btn: Button = main._mk_button(
                "ПЕРЕКЛЮЧИТЬСЯ", _on_switch_pressed.bind(port))
        btn.set_meta("port", port)
        btn.disabled = port == current_port()
        row.add_child(btn)


func _on_switch_pressed(port: int) -> void:
        switch_to_port(port)


# ===================== переключение симуляции =====================

## Горячая смена активной симуляции: новый WebSocketPeer на порт шлюза,
## ПОЛНЫЙ сброс состояния клиента, старый peer закрывается. Клиент НЕ
## обязан держать соединения с неактивными симами — они живут процессами.
func switch_to_port(port: int) -> void:
        var m = main
        if port <= 0:
                return
        if port == current_port():
                _set_status("Порт %d — это уже активная симуляция." % port)
                return
        var old = m.peer
        # N31-A (C1-10): сначала НОВЫЙ адрес — потом сброс: карточка в конце
        # сброса рендерит current_port() и не должна мигать старым портом.
        m.ws_url = "ws://127.0.0.1:%d/ws" % port
        _reset_client_state()
        m._connect_ws()
        if old != null:
                old.close()
        _switch_sent_ms = Time.get_ticks_msec()
        _switch_pending_port = port
        _set_status("Переключение на порт %d — ждём вселенную…" % port)
        _rows_sig = ""  # кнопки пересоберутся под новый активный порт
        _render_rows()


# ===================== сброс состояния клиента =====================

## Полный сброс пульта перед НОВОЙ вселенной (смена симуляции или
## рестарт): мир/флот/дроны/оверлеи/выделение/лента/агенты/часы. Звёзды и
## планеты перестроит сам _on_universe_info, который вызывается СРАЗУ
## ПОСЛЕ этого хука (маркер N26-C в main.gd).
func _reset_client_state() -> void:
        var m = main
        # Открытые оверлеи старой симуляции закрываются честно.
        if m.blueprint_panel != null and m.blueprint_panel.visible:
                m._on_blueprint_close()
        if m.ai_chat_panel != null and m.ai_chat_panel.visible:
                m._on_ai_chat_close()
        # Флот и маркеры перелётов.
        for sid in m.ships.keys():
                m.ships[sid]["node"].queue_free()
        m.ships.clear()
        m._fleet_sig = ""
        for uid in m.drones.keys():
                m.drones[uid]["sprite"].queue_free()
        m.drones.clear()
        # Поверхностный слой: машины, обломки, участок, карта, стриминг.
        m._clear_units()
        m._clear_wrecks()
        m._clear_region()
        m.region = {}
        m.region_heights = []
        m.region_terrain = []
        m.region_sub_km = 1.0
        m.map_tex = null
        m.merc_row_y = []
        m.planet_info = {}
        m.map_meta = {}
        m.map_panel.visible = false
        m.selected_region = Vector2i(-1, -1)
        for key in m._neighbor_nodes.keys():
                m._neighbor_nodes[key]["root"].queue_free()
        m._neighbor_nodes = {}
        m._neighbor_data = {}
        m._neighbor_pending = {}
        m._neighbor_build_queue = []
        m._region_build_cache = {}
        m._region_cache_order = []
        m._recenter_in_flight = false
        m._pending_recenter = Vector2i(-1, -1)
        m._last_units = []
        m._last_wrecks = []
        m._last_fleet = []
        m._last_hop_menus = {}
        m.focus_machine = false
        # Планеты системного вида старой звезды.
        m._select_star("")
        m.planets.clear()
        # История: генеалогия, события, агенты, чат, ключи.
        m._lineage = []
        m._lineage_by_id = {}
        m._lineage_tick = 0
        m._selected_lineage_id = ""
        m._event_log = []
        m._ai_agents = []
        m._ai_agents_ever = false
        m._selected_agent_id = ""
        m._ai_chat_blocks = []
        m._ai_chat_history = []
        m._ai_chat_history_ship = ""
        m._chat_local_tail = []
        m.ai_chat_ship = ""
        m._ai_chat_feed_sig = ""
        m._ai_chat_wait_deadline_ms = 0
        m._ai_chat_wait_warned = false
        m._ai_chat_retry_deadline_ms = 0
        m._ai_chat_retried = false
        m._ai_key_by_ship = {}
        m._api_key_names = []
        m._api_notice = ""
        m._api_keys_ui_sig = ""
        m.blueprint_ship = ""
        m._summary_rows_sig = ""
        # Выделение и режим: новая симуляция начинается с галактики.
        m.selected_star = ""
        m.selected_planet = ""
        m.selected_ship = ""
        m.view_level = "galaxy"
        m._switch_mode("space")
        # Часы пульта: до первого снапшота новой симуляции — нули.
        m.sim_tick = 0
        m.sim_years = 0.0
        m.render_tick = 0.0
        m._tick_from = 0.0
        m._tick_to = 0.0
        m._space_anim_tick = 0.0
        m._snap_wall = 0.0
        m._honest_yps = -1.0
        m._rate_last_tick = -1.0
        # N31-A (C1-5/6/7): меню обязано сбрасывать и СВОЁ кэш-состояние,
        # не только поля main.*: карточка/форма рестарта показывали сид
        # ПРЕДЫДУЩЕЙ вселенной после переключения; меню процесса — старые
        # вехи; слайдер скорости не переприцеплялся к новому темпу.
        _current_me = {}
        _primary_payload = {}
        _rows_sig = ""
        _restart_pending = false
        _restart_sent_ms = 0
        rst_seed_in.text = ""
        rst_gseed_in.text = ""
        rst_gstars_in.text = ""
        rst_galaxy_chk.button_pressed = false
        if m.process_menu != null:
                m.process_menu.note_reset()
        m._slider_synced = false
        _render_card()


# ===================== рестарт текущей =====================

## Хук из main._on_universe_info (маркер N26-C): ВТОРОЙ universe_info за
## сессию = перезапуск или смена симуляции. Звёзды строит сам вызывающий;
## здесь — подтверждение и честный статус.
func on_universe_rebuilt() -> void:
        if not _universe_seen:
                _universe_seen = true
                return
        if _switch_pending_port > 0:
                _set_status("Подключено к симуляции на порту %d."
                        % _switch_pending_port)
                _switch_pending_port = 0
        elif _restart_pending:
                _restart_pending = false
                # N31-A (C1-1): рестарт = НОВАЯ вселенная на том же сокете.
                # Контракт в шапке _reset_client_state («смена симуляции ИЛИ
                # рестарт») прежде не исполнялся на рестарте: лента событий,
                # чат и агенты показывали мёртвый мир. Сборщик звёзд вызвал
                # нас ДО своей пересборки — сброс здесь безопасен.
                _reset_client_state()
                _set_status("Перезапуск подтверждён: вселенная пересобрана.")
        _render_card()


# ===================== формы: валидация и отправка =====================

func _int_or_null(field: LineEdit, field_name: String, allow_empty := false):
        var txt := field.text.strip_edges()
        if txt == "":
                if allow_empty:
                        return null
                _set_status("Заполните поле «%s»." % field_name, true)
                return null
        if not txt.is_valid_int():
                _set_status("Поле «%s» должно быть целым числом." % field_name, true)
                return null
        return int(txt)


func _galaxy_stars_or_default(field: LineEdit) -> int:
        var txt := field.text.strip_edges()
        if txt == "" or not txt.is_valid_int():
                _set_status("Число звёзд должно быть целым (4..200).", true)
                return 0
        var n := int(txt)
        if n < 4 or n > 200:
                _set_status("Звёзд должно быть от 4 до 200 — введено %d." % n, true)
                return 0
        return n


## Тело запроса POST /api/sims из формы «НОВАЯ СИМУЛЯЦИЯ». Пустой словарь
## = валидация отказала (статус уже честно подписан).
func _spawn_request_dict() -> Dictionary:
        var req := {}
        if new_seed_in.text.strip_edges() != "":
                var seed_v = _int_or_null(new_seed_in, "сид")
                if seed_v == null:
                        return {}
                req["seed"] = int(seed_v)
        if new_galaxy_chk.button_pressed:
                var gseed_v = _int_or_null(new_gseed_in, "сид галактики")
                if gseed_v == null:
                        return {}
                var stars := _galaxy_stars_or_default(new_gstars_in)
                if stars == 0:
                        return {}
                req["galaxy_seed"] = int(gseed_v)
                req["galaxy_stars"] = stars
        else:
                # галактика явно выключена — честный 0 (реальное соседство)
                req["galaxy_seed"] = 0
        req["bots"] = int(round(new_bots_sp.value))
        req["tps"] = float(new_tps_sp.value)
        return req


func _on_launch_pressed() -> void:
        if _http_spawn == null:
                return
        # N31-A (C1-11): повторный клик при неответившем POST — не «ошибка
        # 28» (ERR_BUSY), а честная строка: запрос уже в полёте.
        if _http_spawn_busy:
                _set_status("Запуск уже в полёте — шлюз поднимает дочернюю симуляцию (до %d с)."
                        % int(SPAWN_HTTP_TIMEOUT_S), true)
                return
        var req := _spawn_request_dict()
        if req.is_empty():
                return
        last_spawn_request = req.duplicate(true)
        last_spawn_json = JSON.stringify(req)
        last_spawn_url = primary_api_base + "/api/sims"
        _http_spawn_busy = true
        if new_launch_btn != null:
                new_launch_btn.disabled = true
        _set_status("Поднимаем дочерний шлюз — до %d с (холодный старт и варп-догон не мгновенны)…"
                % int(SPAWN_HTTP_TIMEOUT_S))
        var err := _http_spawn.request(
                last_spawn_url, JSON_HEADERS, HTTPClient.METHOD_POST, last_spawn_json)
        if err != OK:
                _http_spawn_busy = false
                if new_launch_btn != null:
                        new_launch_btn.disabled = false
                _set_status(
                        "Не удалось отправить запрос запуска (ошибка %d)." % err, true)


## Команда restart из формы «ПЕРЕЗАПУСТИТЬ ТЕКУЩУЮ С ПАРАМЕТРАМИ».
## Параметры идут ЯВНО: пустой сид = текущий; галактика выкл = 0 —
## честное значение по умолчанию протокола N26-C.
func _restart_command_dict() -> Dictionary:
        var cmd := {"type": "restart"}
        if rst_seed_in.text.strip_edges() != "":
                var seed_v = _int_or_null(rst_seed_in, "сид")
                if seed_v == null:
                        return {}
                cmd["seed"] = int(seed_v)
        if rst_galaxy_chk.button_pressed:
                var gseed_v = _int_or_null(rst_gseed_in, "сид галактики")
                if gseed_v == null:
                        return {}
                var stars := _galaxy_stars_or_default(rst_gstars_in)
                if stars == 0:
                        return {}
                cmd["galaxy_seed"] = int(gseed_v)
                cmd["galaxy_stars"] = stars
        else:
                cmd["galaxy_seed"] = 0
        return cmd


func _on_restart_pressed() -> void:
        var cmd := _restart_command_dict()
        if cmd.is_empty():
                return
        last_restart_command = cmd.duplicate(true)
        # N31-A (C1-3): «отправлено» — только если реально ушло; _send сам
        # пишет честный отказ при мёртвом сокете (LESSONS §8).
        if not main._send(cmd):
                return
        _restart_pending = true
        _restart_sent_ms = Time.get_ticks_msec()
        _set_status("Команда перезапуска отправлена — ждём пересборку вселенной…")
