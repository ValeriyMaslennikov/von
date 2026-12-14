# Changelog

All notable changes to this project are documented here. Format: Keep a
Changelog; versioning policy and tags: [docs/VERSIONING.md](docs/VERSIONING.md).

## [Unreleased] — 2026-12-15 (session 10): этап 0 программы развития + PHASE 10-3 п.2 (рециклинг как открываемый процесс)

Base: `596136c` (owner push — сессия 9 применена; локальная песочница
fast-forward к origin/main). Директива владельца: программа развития
физически достоверной симуляции — сначала документация этапа 0, затем
исполнение («после написания плана-документации приступай к выполнению;
сделай много работы за эту ночь»). Журнал ночи: reports/night-2026-12-15-4.md.

### Этап 0 — программа развития (документация)

- **docs/VON-NEUMANN-RESEARCH-PROGRAM.md** — основной рабочий маршрут
  (директива §4): исследовательская цель, обязательные принципы §2
  (физика важнее баланса, запрет преимуществ дронов, не игровое дерево,
  коэффициенты с источниками, разделение фактов и приближений, не
  оптимизировать под статистику, визуализация не определяет физику),
  аудит подсистем с доказательствами, этапы 0-6 с зависимостями и
  критериями, точки согласования, реестр нерешённых вопросов, журнал
  прогресса.
- **docs/TZ-PHYSICS-FIDELITY.md** — ТЗ физической достоверности:
  классификация Class-A/B/C, реестр моделей с источниками (двигательный
  каталог, энергетика, тепло, ресурс, орбита, дроны, производственная
  цепь), обязательный аудит дронов по чек-листу §2.2 директивы
  (необоснованных преимуществ НЕ обнаружено; связь/управление дронов —
  честное заявленное Class-C), порядок проверки численных моделей,
  требования к тестам, реестр нарушений §6.
- **docs/TZ-CORE-1-MIXED-STACK.md** — архитектурное заключение CORE-1:
  заявленный class-C смешанного стека с точными адресами кода
  (`stage_family_electric` масштабирует только ступень бронирования при
  суммарном спросе), полный обзор 13 контуров бронирования, варианты
  0/A/B/C со сравнением, последствия/миграции/риски, обзор СКРЫТЫХ
  противоречий (новая находка: конкуренция выжига и цепи за одно
  предложение в одном периоде — V-8). РЕАЛИЗАЦИЯ НЕ НАЧИНАЕТСЯ без
  решения владельца (инструкции §38/§39; директива «CORE-1 — ждёт
  запроса»).
- **docs/TZ-STAGE-OBJECTS.md** — ТЗ ступеней как самостоятельных
  инженерных объектов: 13 пунктов структуры (масса, баки, двигатели,
  энерговооружение, ресурс, ремонт, тепло, механизмы отделения,
  состояние, сохранение, повторное использование, демонтаж/переработка,
  инвариант массы), свобода ИИ без навязанного сценария, жёсткие
  ограничения (посадка/взлёт потомка, без орбитального воспроизводства,
  пороги 8/32, детерминизм, I-1/I-8, перестановка двигателей — только с
  согласования), открытые архитектурные вопросы, порядок срезов.
- **instructions.md** v1.8: шапка (дата 15.12.2026), приоритет
  instructions → программа → PLAN (§3.7), карта §3.8 (+4 документа),
  НОВЫЙ §3.9 (принципы директивы компактно: физика выше баланса, дроны,
  не игровое дерево, коэффициенты, разработка по программе, VON — не
  игра).
- **PLAN.md** §6.5: указатель на программу как рабочий маршрут (таблица
  глубины остаётся критерием закрытия фаз). **docs/ROADMAP_PHASES.md**:
  шапка-указатель (PHASE-система — система отсчёта глубины, не
  конкурирующий план). **README.md**: Status отсылает к программе и
  реестру физдостоверности. RESEARCH.md — без изменений (формулировки
  исследовательских задач директивой не меняются).

### Аудит этапа 0 (находки)

- **V-1 (нарушение учёта, проверено пробой)**: `recycle_stage` не
  бронирует массу демонтированной ступени в партициях цепочки
  (`fleet._shed_stage(into_hold=True)` увеличивает `hold_kg` без
  `add_ore`) — инвариант `partitions_total == hold_kg` (docstring
  `production.py`) нарушается; при VON_PROD_CHAIN=1 дрейф растёт на долю
  каждой ступени (проба: две ступени — дрейф 129 990 кг; масса в трюме
  есть, производственная линия её не видит — переработанная структура
  не может быть переплавлена). Ошибка ПРОТИВ зондов (не в их пользу).
  Исправление — в срезе PHASE 10-3 п.2 ниже.
- **V-8 (новая находка заключения CORE-1)**: конкуренция выжига и
  производственной цепи за одно энергопредложение в одном периоде
  решений не проверяется (двойное бронирование мощности) — верификация
  пином при реализации CORE-1.
- Аудит дронов (TZ-PHYSICS-FIDELITY §3.5): все пункты чек-листа §2.2
  закрыты моделью `engineering/drone.py` (масса 6000 кг запинена, NTP
  TRL 6, бак hoop-stress, тяга/ue каталог, энергопотребление компонентов,
  ферма 24 м² + АКБ, радиатор, ресурс/ремонт, производство из реального
  склада); связь/управление не моделируются — заявлено честно.


## [Unreleased] — 2026-12-15 (session 9): PHASE 3-R — ресурс/наработка реакторного блока

Base: `bbf1e2b` (owner push — сессия 8 применена). Директива владельца:
«продолжай исходя из твоего сообщения (я все подтверждаю)» — подтверждён
список честных остатков; рекомендуемый шаг = class-B остаток PHASE 3 из
PLAN §6.5 — ресурс/наработка реакторного блока (упрощение, заявленное
срезом 3-E в ТЗ §11/§6). Формулы зафиксированы ДО кода
(docs/TZ-SIM-DEEPENING §13 — новый срез PHASE 3-R; «Порядок работ» → §14).
Смешанный стэк (class-C, ТЗ §12 п.2) остаётся ЗАЯВЛЕННЫМ упрощением;
CLIENT-1 не сработал (правок main.gd нет); CORE-1 ждёт запроса.
Witness `d8e097c9…` НЕ ИЗМЕНИЛСЯ (химия/NTR: demand = 0 → банковка 0;
цепочка ботов: blocks = 0 → 0 с).

### PHASE 3-R — ресурс реакторного блока (TZ-SIM-DEEPENING §13) `86e362d`

- **Внешний якорь** (трейл проверки в reports/night-2026-12-15-3.md):
  SP-100 «designed to produce full rated power over a period of ten years
  with high reliability», «over 90% of initial power after 13 years in
  space» (AIAA 1991-3588, abstract arc.aiaa.org/doi/10.2514/6.1991-3588;
  полный текст за Cloudflare-верификацией — числа из аннотации, оговорка
  в ТЗ честно; второе подтверждение десятки лет — science.gov). Календарь
  сима: `REACTOR_RATED_S` = 315,360,000 с = 87,600 ч (10 лет ПОЛНОЙ
  нагрузки, YEAR_DAYS = 365); `REACTOR_FAIL_FRACTION` = 1.5 (тот же класс
  порога, что `ENGINE_FAIL_FRACTION`).
- **Банковка часов — только операционные события** (operating-stress,
  календарной смерти нет): (а) электрический выжиг — реальные секунды t в
  `Ship.burn_time_s` (единая точка; спрос читается НА ЗАЖИГАНИИ, до
  bank_burn — пережёгший модуль всё ещё отработал выжиг); дроссель 3-T
  автоматически удлиняет банковку (t = t_nominal/θ — слабый выжиг работает
  блок дольше); (б) успешное действие цепочки (refine/smelt/fabricate —
  только точки штампа `chain_tick`, отказы не банкуют) — тот же elapsed,
  которым `chain_budget_kg` пейсит бюджет: бюджет = P × elapsed /
  J_per_kg — одна бухгалтерия энергии (`reactor_bank_chain`).
- **Деградация per-block**: `f(s) = 1 - 0.10 × clamp(s/RATED - 0.5, 0, 1)`
  — 1.0 до 50 % ресурса, 0.90 при 150 %, насыщение (форма
  `ue_degradation_factor`, свои константы); пин: 0.92 при 1.3× ресурса =
  «over 90 % after 13 years» соблюдено.
- **Предложение**: `reactor_supply_w = Σ_живые 100 кВтэ × f(s_блока)` в
  `chain_power_w` — единый источник pacing цепочки И θ выжига; свежие
  блоки = число 3-E бит-в-бит; легаси (blocks = 0) — байт-в-байт.
- **Отказ**: блок за 1.5× ресурса — мёртвое железо (0 Вт); событие
  `REACTOR_BLOCK_FAILED` раз на блок (реестр `reactor_announced`, единая
  точка `_announce_module_failures` после каждого выжига и действия
  цепочки); корабль НЕ гибнет — честно теряет мощность (цепочка медленнее,
  θ глубже, `insufficient_power` при supply ≤ 0 — ветка 3-T сохранена).
- **Состояние/save-load**: `Ship.reactor_s` + `reactor_announced`;
  нормализация в `__post_init__` и `spawn_ship` (генома после конструктора
  — как rebuild module_s); getattr-безопасность — пре-3-R пикли читают
  нули (честное возобновление, не выдуманный возраст); рефит
  восстанавливает двигатель, НЕ реактор (паттерн bus_wear); ребёнок —
  с нулевым реестром; мутации и Э2-отпечаток не тронуты (реестр —
  состояние корабля).
- **Телеметрия аддитивна** при blocks > 0 (to_view + _bot_observation):
  reactor_blocks/alive/hours/rated_hours/kw; легаси-дикты байт-идентичны.
- **Технические находки**: цикл импорта genome↔propulsion снят ленивым
  импортом `REACTOR_BLOCK_KW`; `_reactor_ledger` возвращает ЖИВОЙ список
  (срез-копия теряла банковки — поймано дым-тестом); спрос на зажигании
  против спроса после bank_burn (модули, пережёгшие ресурс этим же
  выжигом).
- **Верификация**: pytest полный сюит EXIT=0 (696 collected: 694 passed +
  2 skipped; +19 новых пинов tests/test_reactor_lifetime.py, перевёрнутых
  пинов НЕТ — все прежние числа держатся бит-в-бит); witness `d8e097c9…`
  байт-в-байт (slow + warp); ruff 0; evo_headless EVO_FRESH RUN COMPLETE
  y=65, флёт жив 0 bot_errors, pickle round-trip между 17 инвокациями;
  кросс-инвокационный pickle реакторного корабля (реестр и supply
  сходятся); слоевой контракт соблюдён (engineering → universe.propulsion
  разрешён матрицей; цикл genome→propulsion не создан).

## [Unreleased] — 2026-12-15 (session 8): PHASE 3-T — честное дросселирование электрического выжига

Base: `91cd88d` (owner push — сессия 7 применена). Директива владельца:
«я сделал пуш. продолжай, переходи к следующему рекомендуемому шагу».
Рекомендуемый шаг = первый честный остаток PHASE 3 из PLAN §6.5 —
«дросселирование вместо отказа при нехватке мощности» (второй, заранее
допущенный ТЗ §4 п.3 вариант, зафиксированный как будущий слайс в
PROPULSION_REALISM §3 п.6); формулы зафиксированы ДО кода
(docs/TZ-SIM-DEEPENING §12 — новый срез PHASE 3-T; «Порядок работ» → §13).
Witness `d8e097c9…` НЕ ИЗМЕНИЛСЯ (химия/NTR: demand = 0 → θ = 1).

### PHASE 3-T — дросселирование выжига, ревизия варианта Э8 (TZ-SIM-DEEPENING §12) `7f6b746`

- **Точка согласования №3 соблюдена** (ТЗ §13): Э8 реализовал отказ
  (2026-12-14), PHASE 3-T реализует дросселирование — вариант предложен
  агентом и задокументирован ДО кода; владелец может вернуть отказ
  (ветка θ = 0 сохранена — откат одна строка порога в `_burn_throttle`).
- **Модель**: θ = clamp(supply/demand, 0, 1) от спроса Э8; ветка прохода
  Э8 бит-в-бит (supply + 1e-9 ≥ demand → ровно 1.0); supply ≤ 0 → отказ
  `insufficient_power` (выжиг не начинается на нулевых ваттах —
  единственная сохранившаяся ветка отказа по мощности); при
  0 < θ < 1 забронированная электрическая тяга масштабируется θ
  (`stage_family_electric`: сурс-тикеты/часы — шина/юниформ, коррекция и
  межзвёздный accel — круизная семья; химия/NTR/импульс/fusion/парус —
  никогда).
- **Инвариант топлива** (запинен): тикеты по ue (Циолковский) от тяги не
  зависят — дроссель не меняет цену топлива ни одного выжига; сурс-тикеты
  переоцениваются с F_eff (гравпотери растут; T ≤ K(T) → честный
  `too_heavy_to_lift`/`landing_impossible` — отказ отвечает физикой там,
  где настоящий лимит тяга); часы наработки × 1/θ (t = t_nominal/θ) —
  ресурс и есть честный «минимальный режим» класса B (пола дросселя нет);
  линия заправки считает F_eff (T = 1.15 на дросселированный кластер);
  резерв посадки при departure переоценивается на θ_цели (прозрачное небо
  цели — `local_flux_w_m2`; фактическая посадка переоценивается гейтом
  deploy на месте с местной погодой ENV-1); межзвёздный accel × θ — хоп
  честно дольше; телеметрия публикует ФАКТИЧЕСКИ потреблённые кВт
  (θ × demand) и аддитивное поле `throttle` только при θ < 1.
- **Без изменений**: Э6-реестр (дросселированный выжиг = flown-операция),
  Э2-отпечаток, мутации, save/load (θ вычисляется на гейте, не хранится),
  witness-сценарий.
- **Честные следствия**: юниформ-ион на тусклой станции теперь доходит до
  TWR-гейтов и получает ФИЗИЧЕСКИЙ отказ (`landing_impossible`), а не
  «нет мощности»; смешанный стэк ion-cruise+chem-bus на тусклой станции
  ЛЕТИТ дросселированным (для Э8 это был отказ) — ионная ступень платит
  θ-долю кВт, часовой резерв бронируется по забронированной семье;
  глубокое дросселирование самонаказуемо ресурсом (1/θ часов за выжиг).
- **Приёмка**: tests/test_burn_power.py — 15 пинов (9 прежних Э8, из них
  3 перевыполнены на θ-семантику, 6 новых: ветки θ, инвариант топлива на
  дросселированном отправлении, часы 1/θ коррекции, монотонность
  гравпотерь по θ, линия заправки с F_eff, сохранённый отказ при
  нулевом предложении); tests/test_reactor_power.py — 19 пинов
  (4 перевыполнены: θ-доли вместо отказов); pytest полный EXIT=0
  (675 passed, 2 skipped), witness `d8e097c9…` байт-в-байт,
  evo_headless RUN COMPLETE y=61 — флёт жив, 0 bot_errors, ruff 0,
  пикль-раундтрип между вызовами.
- Документы: PROPULSION_REALISM §3 п.6 (ревизия варианта, модель 3-T
  целиком) + §4 (закрытие упрощения «дросселирование — будущий слайс»),
  PLAN §6.5 (PHASE 3 deep, 3-T), instructions §3.8, README (строка фазы
  3-T), TZ-SIM-DEEPENING §12 + порядок §13 (диаграмма + статус точки №3).

## [Unreleased] — 2026-12-15 (session 7): PHASE 3-E — полная энерго-книга борта (реактор SP-100)

Base: `789ece0` (owner push — сессия 6 применена). Директива владельца:
«я сделал пуш. продолжай по рекомендуемому шагу и продолжай углублять
достоверность физики». Рекомендуемый шаг = честный остаток PHASE 3 из
PLAN §6.5 «полная энерго-книга борта (блок SP-100 как источник)»,
разблокированный компонентами PHASE 10-4; формулы зафиксированы ДО кода
(docs/TZ-SIM-DEEPENING §11, новый срез PHASE 3-E; «Порядок работ» → §12).
Witness `d8e097c9…` НЕ ИЗМЕНИЛСЯ (боты не проектируют реакторы).

### PHASE 3-E — реакторные блоки как дизайн-железо (TZ-SIM-DEEPENING §11) `ae3b368`

- **Дизайн-поле** `genome.reactor_blocks` (int, 0..5): 0 = легаси
  (бит-в-бит все прежние числа), 1..5 — ЧИСЛО блоков SP-100-класса
  (реактор — дискретное изделие, не площадь). Один блок = 100 кВтэ /
  3600 кг = 36 кг/кВтэ — КОНСЕРВАТИВНЫЙ конец вилки оценок массы SP-100
  (2770 кг — Dean 1985: щит 790 кг = 28.5 % системы; ~3600 кг —
  system-definition study, щит ~38 %; требование программы 1983 — < 3000 кг).
  Источник — существующая техника по правилу §0.2: SP-100 (DOE/NASA/DoD,
  2 МВт(т) быстрый реактор + термоэлектрика, полная наземная отработка
  1990-х, не летало — класс NERVA XE); нижняя полоса класса —
  Kilopower/KRUSTY (1 кВтэ = 134 кг, демонстратор 2018).
- **Физика источника**: деление не зависит от солнечного потока — мощность
  постоянна `P = blocks × 100 кВтэ` (нет 1/r², нет panel_health);
  наработка блока — заявленное class-B упрощение.
- **Единый источник предложения**: `chain_power_w` = ферма(локальный
  поток) + реактор; потолок шины режет СУММУ (`min(ферма+реактор, шина)`);
  гейт Э8-выжига берёт ту же формулу (без второй физики). Легаси-путь
  (blocks = 0) — прежняя формула байт-в-байт (+0.0 бит-безопасно).
- **Валидатор судит СУММУ**: gen(1 а.е.) = ферма + реактор;
  `power_deficit`/`bus_overrated` по ферме+реактору (пин: реактор сам не
  бэкит 1 МВт-шину — ферма 700 м² + 5 блоков = 804.9 кВт < 1000 кВт);
  реактор без фермы — легальный класс аппаратов; компонент `p-reactor`
  (kind "reactor"), корпус платит полную массу, `heat_w = 0` (конверсия и
  радиаторы в массе блока — единый источник, паттерн нулевого draw PMAD).
- **Совместимость**: fingerprint Э2 канонизирует реактор (`reactor_blocks`
  в payload при > 0, легаси-строка неизменна); apply_design зажимает к
  ЦЕЛЫМ блокам (дробь = «нет», мусор → родительское, пропуск →
  наследование); мутации поле не трогают и НЕ берут лишних дров РНГ
  (поток мутаций идентичен с реактором и без — пин); пре-3-E пикли читают
  класс-дефолт 0.
- **Честные следствия**: ионная семья — всесистемный NEP-класс при
  забуквирированных блоках (1 модуль NEXT-C 96.6 кВт ≈ 1 блок; пины на
  тусклой станции eps-eri: отказ без блока → проход с 2 блоками; 3 модуля
  требуют 3 блока); производственная цепочка пейсит постоянной мощностью
  там, где фермы мертвы; внутренний (небуквируемый) блок ионного модуля
  остаётся консервативным упрощением (переплата, не недоплата).
- **Приёмка**: tests/test_reactor_power.py — 19 пинов; pytest полный
  EXIT=0 (671 collected), witness `d8e097c9…` байт-в-байт, evo_headless
  60 лет — флёт жив, 0 bot_errors, ruff 0.
- Документы: PROPULSION_REALISM §6 (новый пункт) + §3 п.6 + §4 (закрытие
  упрощения), PLAN §6.5 (PHASE 3 deep, 3-E), instructions §3.8, README
  (строки фаз сессий 4-7), TZ-SIM-DEEPENING §11 + порядок §12.

## [Unreleased] — 2026-12-14/15 (session 6): PHASE 10-4 компонентный дизайн + ENV-1 стохастика среды

Base: `caae35a` (owner push — сессия 5 применена, ТЗ TZ-MULTISTAGE-TECH
закрыто Э1-Э9). Директива владельца: «я сделал пуш. изучи на каком этапе
процесс разработки, затем напиши, что собираешься делать и приступай
согласно instructions.md. это ночное задание, не задавай вопросов». Ночная
сессия 6 работает по порядку TZ-SIM-DEEPENING §11 (PHASE 10-4 → ENV-1 →
PHASE 12-1; CORE-1 — порог согласования владельца, не начат). Witness
`d8e097c9…` НЕ ИЗМЕНИЛСЯ ни одним срезом.

### PHASE 10-4 — пространство компонентов (TZ-SIM-DEEPENING §3) `92cf901`

- **Компонентные поля дизайна** (formulas fixed BEFORE code): панели
  `panels_m2` 100..2000 м² (масса 2.2143 кг/м² — 1550/700 референсной
  фермы; генерация A×0.32×1361 Вт×panel_health; границы —
  демонстрированное железо: ISS ~2500 м², NEA Scout 86 м²), шина `bus_kw`
  10..1000 кВт (PMAD-рейтинг; масса 5.0842 кг/кВт — консервативная вилка,
  кг/кВт самой фермы), класс бака — материал оболочки из каталога металлов
  (Ti-6Al-4V дефолт бит-в-бит, Al-6061-T6, Steel-304; керамика исключена;
  hoop-stress уже в tank_component, ремкомплект следует материалу).
- **Энергобаланс шины стал ЖИВЫМ**: `power_deficit` (существующий чек)
  перестал быть мёртвым кодом — ферма теперь дизайн-переменная
  (референсная точка 304.9 кВт против 283.1 кВт duty-потребления, запас
  7%; 320 т dry требует ≥ ~1922 м²); новый отказ `bus_overrated` —
  рейтинг выше генерации есть фикция.
- **Потолок маршрутизации** через ту же `chain_power_w`: pacing цепочки
  И снабжение Э8-выжига `P = min(ферма, шина)` — яркая звезда даёт ферме
  мегаватты, PMAD пропускает ровно рейтинг (e2e-пин: рождённый ребёнок
  ion-cruise+NTP-bus с фермой 2000 м² и шиной 700 кВт pacing'ит 700 кВт).
- **Совместимость**: дефолты 0.0/Ti — бит-в-бит все прежние числа;
  fingerprint Э2 канонизирует компоненты (другая ферма/шина/бак = другая
  доказанная конфигурация, повтор — производственный прогон); мутации
  поля не трогают (design-канал — единственный изобретатель, правило Э9);
  pre-10-4 пикли читают класс-дефолты. tests/test_component_design.py —
  18 пинов.

### ENV-1 — стохастика среды (TZ-SIM-DEEPENING §7) — гейт `VON_ENV_STOCH` `eafe279`

- **Детерминированная погода** (formulas fixed BEFORE code): пылевая буря
  — пуассоновский процесс 1.5/местный год (Zurek & Martin 1993 —
  глобальные ~1/3.4 марс-года, региональные чаще; Opportunity 2018 —
  ~95% потерь в пике глобальной), глубина 45-85% инсоляции, 10-60 сол;
  холодная волна — 1/местный год, -70..-30 °C (марсианские зимние ночи),
  5-30 сол.
- **Поток I-3**: `env:<planet_id>` семени эпизода — независим от
  `surface:<pid>` (рельеф/юниты не смещаются); фиксированный порядок
  дров на сол; ленивый forward-only реестр, пиклит состояние (рестарт из
  сохранения — байт-в-байт та же погода).
- **Доведение**: WorldState._advance_environment применяет погоду к
  sun_flux/temperature_c — зарядка, доза, thermal-износ и снапшоты юнитов
  получают события автоматически; флот: `_chain_flux` корабля на станции
  честно проседает в бурю (pacing цепочки + снабжение Э8), TRANSIT не
  затронут. Честное ограничение: аналитический warp-путь прайсит климат
  без погоды (§6.4: без аналитической формы — шаговые окна).
- tests/test_env_stoch.py — 12 пинов; spec_ru.md §2.5 (раздел среды);
  witness на закрытом гейте байт-в-байт.

### PHASE 12-1 — научная платформа: пакет повторов (TZ-SIM-DEEPENING §10)

- **scripts/batch_runs.py** (design fixed BEFORE code): сетка
  seeds×конфигураций гейтов → полный прогон флота на RULE-ботах (петля
  evo_headless, фиксированный stride, стоп по years) → строка JSONL на
  прогон (формат метанабора зафиксирован в докстринге и пине: seed,
  config, ships_alive, extinct_before_threshold, death_causes, счётчики
  миссии, tech_experiments/maturity/service_record, milestones, fleet_kg,
  evolution, runtime БЕЗ wall-clock); сводка summarize(): медианы и
  квартили 25/50/75 ПО ПРОГОНАМ (не средние по живым), честные отказные
  ветки — extinct_runs + список seeds, масса живых без вымерших с явным
  n_extinct_excluded; гейты — setattr с восстановлением (CLI — env до
  импорта); интеграция: runs/<name>/metrics.jsonl + summary.json +
  reports/BATCH-<дата>.md.
- **Воспроизводимость на уровне пакета (I-3/I-5)**: два одинаковых
  вызова run_batch — байт-в-байт одинаковые записи (пин).
- tests/test_batch_runs.py — 5 пинов; PLAN §6.5 PHASE 12: shallow→medium;
  ~1.7 с на 6-летний прогон.

## [Unreleased] — 2026-12-14 (session 5): ТЗ TZ-MULTISTAGE-TECH завершено — Э6, Э8, Э9, Q8

Base: 1754b5a (owner push — сессия 4 применена). Директива владельца:
«я сделал пуш. продолжай работу по плану... Осталось по ТЗ (следующая
сессия): Э6 (дефектность от зрелости), Э8 (мощность выжига), Э9
(парус-ступень) и пересмотр порогов 8/32 по данным evo (Q8). и проверь,
что все предыдущие правки реалистичны и работают». База верифицирована:
pytest 586/2 skipped, witness `d8e097c9…` байт-идентичен, ruff 0. Каждый
этап — отдельный коммит (тесты + witness + docs). Witness `d8e097c9…`
НЕ ИЗМЕНИЛСЯ ни одним из трёх слайсов (см. совместимость ниже).

### Э6 — дефектность от proven practice (PHASE 10-3) `92f8c26`

- **Fixed (L9/L10)**: дефектность стенда не знала истории семьи —
  промышленность, доказавшая десяток сборок и сотню операций, печатала
  детей с той же вероятностью дефекта, что и вчера.
- Формулы ЗАФИКСИРОВАНЫ ДО КОДА (ТЗ TZ-SIM-DEEPENING §2):
  `experience(F) = engine_maturity[F] + engine_service_record[F]`
  (оба счётчика весом 1 — сборка и операция «флот это уже делал»),
  множитель `0.4 + 0.6 × 8/(8+experience)`: насыщение, ПОЛ 0.4
  (опыт не делает производство бездефектным), при опыте 0 — ровно 1.0
  (все прежние прогоны бит-в-бит).
- НОВЫЙ реестр `sim.engine_service_record[family]` — успешные операции
  (посадка/восхождение/хоп/коррекция), пишется ТОЛЬКО в точке исполнения
  выжига (`_note_engine_service`); отказ (`not_enough_fuel`,
  `landing_impossible`, `engine_worn_out`) никогда не пишет — честный
  «опыт без отказов» §4.1.3 ТЗ. Монотонный, pickle-совместимый (старые
  прогоны лениво читают пустой реестр; зрелость они уже несут).
- Тяговый вердикт стенда — по семье ступени (refit — по семье заменяемого
  модуля); герметичность бака — по ПОСАДОЧНОЙ семье ребёнка (бак сажает
  посадочная ступень; ТЗ §4.3: каждая ступень входит со зрелостью СВОЕЙ
  семьи). НЕ вход гейта тиров.
- `Ship.burn_families(stage)` — кто реально стрелял: uniform = одна семья;
  designed whole-cluster = все ПРИКРЕПЛЁННЫЕ семьи; сброшенные ступени
  не получают опыт.
- Наблюдаемость: `engine_service_record` в `tech_progress()` +
  `evolution_report()` (аддитивно).
- Тесты: tests/test_service_maturity.py (9 пинов).
- Реальные данные: evo_headless ~2534 лет — 71 успешная операция NTP
  (дефект-фактор 0.10 → 0.046 без единой строки риска).

### Э8 — электрический выжиг платит кВт (PHASE 3-P) `6334eab`

- **Fixed (L6)**: `power_kw = 96.6 кВт` ионного модуля объявлялся в
  каталоге, но энергоучёт его не списывал — даровой импульс (§3.1).
- Вариант ЗАФИКСИРОВАН ДО КОДА (ТЗ §4 п.3): ОТКАЗ, без дросселирования —
  билеты считаются на ПОЛНЫЙ кластер, частичный выжиг пересчитал бы
  каждую ветку ценообразования; модуль — изделие номинального режима
  (реальное дросселирование NEXT-C — будущий слайс PHYS).
- СПРОС: `Ship.electric_burn_demand_w(stage)` = `power_kw × живые модули`
  каждой электрической семьи выжига. `power_kw = 0` семьи (химия/NTR/
  pulse/fusion) не меняются ни на бит.
- ПРЕДЛОЖЕНИЕ: солнечная ферма борта на ЛОКАЛЬНОМ потоке — та же
  `chain_power_w` модель, что питает производство. Класс-B упрощение
  заявлено честно: блок SP-100 ионного модуля — в справочной массе/TRL,
  но не в энергокниге борта (игнорирование источника консервативно).
- Отказ `insufficient_power` срабатывает ДО ценообразования в четырёх
  воротах: departure (travel), landing (deploy), ascent (recall),
  nav-correction (stage 0 → честная ветка дефицита). Топливо при отказе
  не трогается.
- Телеметрия: `burn_power_kw` на SHIP_DEPARTED (×2) / LANDING_BURN /
  ASCENT_BURN / SHIP_CORRECTION_BURN — ТОЛЬКО у электрических выжигов
  (payload power_kw=0 семей байт-идентичен).
- Честное следствие: ион — аппарат внутренней системы при бюджетной
  ферме (~3.2 а.е. — граница для референсной матки); у перигелия гейт
  проходит и дальше отвечает честный TWR-гейт (пин).
- Тесты: tests/test_burn_power.py (9 пинов).

### Э9 — солнечный парус как ступень (PHASE 3-S) `5cfea26`

- **Fixed (L7)**: парусных семейств в каталоге не было вовсе.
- Шестая семья `solar-sail` — REAL FLYING HARDWARE (TRL 9): один модуль =
  10 крыльев IKAROS (JAXA 2010, 196 м², 7.5 мкм полиимид) = 1960 м²,
  400 кг; тяга на 1 а.е. = 2·P·A·R/c = 15.12 мН (P = 1361 Вт/м²,
  R = 0.85 — измеренный класс IKAROS; NEA Scout 2022 — второй летавший
  парус). Ресурс 1e8 с (~3.2 года непрерывной тяги, класс B по срокам
  миссий).
- ue = ∞: парус отражает ВНЕШНИЕ фотоны — рабочего тела НЕТ; все
  топливные формулы возвращают ровно 0.
- Тяга f(r): `Ship.planet_a_au` (новое поле: spawn/arrival; прежние
  пиклы — 1 а.е.) × `thrust_flux_factor()` — обратный квадрат станции;
  ТОЛЬКО парусная семья масштабируется, остальные — ровно 1.0.
- Крейсерский потолок 0.5 км/с — НЕ Циолковский, а ДЕМОНСТРИРОВАННЫЙ
  диапазон Δv миссий (IKAROS ~0.1, NEA Scout ~0.4 км/с).
- Парус — крыло DESIGN-КАНАЛА (ТЗ §5): слепая лестница мутаций его
  НЕ рисует (исторический ±1 tier порядок пяти миссионных семей сохранён
  бит-в-бит — witness цел), `apply_design` принимает его per-stage;
  сборка честно платит крылья в бюджете корпуса (400 кг/модуль).
- Отказные ветки: парусная ступень НЕ садится нигде (surface ticket None →
  гарантия рождения честно отказывает парусный бак; на тяжёлом мире g 10.1
  честно отказывает и sail+chem дизайн); межзвёздная длительность честно
  огромна (0.5 км/с → >1000 лет на хоп).
- Стенд парусной ступени = deployment-тест: burn_kg = 0, дефект-мембрана/
  герметичность — прежние механики.
- JSON-безопасность: `_json_kms` публикует null вместо Infinity в
  to_view / наблюдении бота / genome.as_dict.
- РЕЗУЛЬТАТ ИССЛЕДОВАНИЯ (заявлен ТЗ): парус не решает логистику флота
  100+ т — вспомогательное крыло для проектировщика.
- Тесты: tests/test_sail_stage.py (11 пинов).

### Q8 — пересмотр порогов 8/32 по данным evo: СОХРАНЕНЫ

- Данные: свежий evo_headless (seed 42, ~2534 лет, 3 корабля):
  tech_experiments = 0, engine_maturity пуст — НОЛЬ спроектированных
  сборок; ограничитель — экономика рождения и стазис добычи
  (2437 cell_depleted), не гейт. Исторические прогоны
  (EVO-CHECK-2026-12-08): рождения останавливались потолком популяции
  и стазисом (gen ≤ 3).
- Механика Э2 не замедляет честного проектировщика: fingerprint блокирует
  ТОЛЬКО точные повторы чертежа; джиттер мутатора делает почти каждую
  сборку новой конфигурацией → «8/32 разных доказанных конфигураций»
  количественно ≈ прежним «8/32 успешных design-сборок».
- Решение: TECH_EXP_T3 = 8 / TECH_EXP_T4 = 32 остаются (понижение
  открыло бы Orion без честного промышленного следа — против философии
  PHASE 10). Зафиксировано в PROPULSION_REALISM §5.

### Совместимость (контракт сессии)

- witness `d8e097c9…` байт-идентичен на всех трёх слайсах (стартовый флот
  — химия/NTR: power_kw = 0; лестница мутаций без паруса; реестр сервиса
  не пишет событий).
- Все новые поля/ключи аддитивны: `planet_a_au` (default 1.0),
  `engine_service_record` (default {}), `burn_power_kw` (только
  электрические выжиги), `null`-ue в отчётах для парусных геномов.
- Прежние пиклы: без инициализации читают дефолты; поведение меняется
  только у новых действий (парусные дизайны, электрические выжиги).

### Проверки сессии

pytest 615 passed / 2 skipped (29 новых пинов Э6/Э8/Э9), witness
`d8e097c9…` байт-идентичен, ruff 0, evo_headless (~2534 лет) — 0
bot_errors, флот жив. Документы: PROPULSION_REALISM §1/§3/§4/§5,
TZ-SIM-DEEPENING §2/§4/§5 (статусы), TZ-MULTISTAGE-TECH §12 (таблица
Э1-Э9 закрыта), PLAN §6.5 (строки PHASE 3/10), reports/night-2026-12-14.md.

## [Unreleased] — 2026-12-12 (session 4): реализация ТЗ TZ-MULTISTAGE-TECH по согласованному плану владельца

Base: 04d425c (owner push — ТЗ применено). Директива владельца: «согласен
с твоим планом, работай в рекомендациях, решай выявленные проблемы» —
рекомендованный порядок §8 ТЗ: Э1 → Э2 → Э3 → Э4 → Э5 → Э7 (Э6/Э8/Э9 —
следующая сессия), ответы Q1-Q8 по рекомендациям агента. Каждый этап —
отдельный коммит: зелёные тесты + witness-прогон + документация. Witness
хеша d8e097c9… НЕ ИЗМЕНИЛСЯ ни одним этапом (uniform-мир бит-в-бит;
semantic-изменения срабатывают только на новых действиях/дизайнах).

### Э1 — исторические вехи (high-water marks) `0af4eb7`

- **Fixed (L5)**: вехи гейта (`stars_reached`/`generations`) читают
  ЖИВУЮ популяцию — гибель/уход носителей откатывала `tech_level`, и
  `clamp_to_tech` отказывал ступени, которые промышленность уже доказала.
- `SimState.milestones_high {stars, generations}` — монотонный реестр;
  пишут только `note_star_reached` (_arrive + spawn) и `note_generation`
  (spawn); `genome.fleet_milestones` — единый вход гейта.
- Ленивый бутстрап старых пиклов (без атрибута) из живого скана — прежняя
  семантика сохраняется до первого касания.
- `tech_progress` публикует ОБА показателя: `milestones` (исторические —
  вход гейта) и `population_now` (живой разброс) — имена перестали лгать;
  `evolution_report` — аддитивные ключи.

### Э2 — анти-фарминг экспериментов `f85e8bf`

- **Fixed (L4)**: каждая успешная сборка с design = +1 эксперимент — счётчик
  фармился серийным выпуском одного чертежа.
- Эксперимент = НОВАЯ доказанная конфигурация: clamped-чертёж канонизируется
  в `genome.design_fingerprint` (аппаратные поля; черты — поведение, шум не
  знание); реестр `sim.proven_designs`; повтор — СЕРИЙНЫЙ ВЫПУСК: зрелость
  растёт, счётчик экспериментов нет. Пороги 8/32 теперь честно значат
  «8/32 РАЗНЫХ доказанных конфигураций» (Q8: пересмотр по данным evo).
- `SHIP_BUILT` — аддитивный `experiment_novel`; отказы и копии не считаются.

### Э7 — дроны на существующих технологиях (PHASE 3-D) `91a4117`

- **Fixed (L8)**: межпланетные дроны летали на nuclear-pulse (Orion, TRL 3 —
  бумажный проект) в нарушение директивы «существующие технологии».
- `DRONE_ENGINE_NAME = "nuclear-thermal"` — единоисточно с постройкой ровера
  (`engineering/drone.py DRONE_ENGINE_FAMILY`); миссия дрона — честный
  одно-ступенчатый запас NTP: 8.72·ln(5) ≈ 14 км/с (было 46.2 «под pulse»).
- Честные следствия pinned (РЕЗУЛЬТАТ, не регрессия): близкие пары летают
  (seed 100, Хоман 3.83 км/с: пустой ~17.8 т, полный трюм ~31 т — «летай
  лёгким»); дальние пары (33.65 км/с) отказывают `too_heavy_to_lift` до
  траты топлива; полный трюм не летает даже с дроп-баками (54.4 > 48 т);
  лёгкий рейс сбрасывает ровно ОДНУ оболочку. PROPULSION_REALISM §4
  фиксирует пересчёт.

### Э3+Э5 — per-stage геном, физика, производство, гарантия `ffda873`

- **Fixed (L1/L2/L3/L11)**: одна семья на весь аппарат; ступени — равные
  доли формулы; посадка платит ue межзвёздной семьи; зрелость одного
  двигателя.
- `Genome.stage_engines/stage_fuel_frac` (пустые = uniform legacy, бит-в-бит;
  инвариант stage 0 == engine_name); мутации per-stage (±1 тир ступени,
  джиттер долей с ренормализацией; uniform-родители без новых бросков);
  `clamp_to_tech` per-stage (нелегальная семья ступени зажимается).
- Физика: `staged_delta_v_seq_kms/staged_fuel_for_dv_seq` — та же
  последовательная модель со своим ue/долёй на ступень; на uniform-аргументах
  совпадает с legacy до 1e-12; фасад Ship маршрутизирует uniform корабли в
  ТОЧНО legacy вызовы (все точки билетов — travel/hops/assists/nav/
  observation/reserve — через фасад).
- Производство: per-stage компоненты (каждая ступень несёт кластер СВОЕЙ
  семьи — цена честная, корпус закрывает бюджет); валидатор: одна семья
  ВНУТРИ ступени, любые легальные МЕЖДУ ступенями (`engine_ambiguous`
  остаётся для нарушений); стенды per-stage (свой поток на семью).
- Гарантия рождения (правило владельца 2026-12-07 ДОСЛОВНО, Q1
  консервативно): билет посадки+взлёта по СТУПЕНИ ПОСАДКИ на полном стеке
  «как построен». Результат: хим-бус честно отказывает 300 т на мире
  6.25 м/с² (посадочный бассейн 573 т делает стек неподъёмным), а
  «ионный крейсер + NTP-ландер» строится end-to-end (41 км/с класс).
- Зрелость (§4.3): по КАЖДОЙ уникальной семье ступеней ребёнка.
- `design_fingerprint` покрывает per-stage план; design_guide — аддитивные
  `stage_engines`/`stage_fuel_frac`; телеметрия (as_dict/to_view) аддитивна
  только для designed (uniform байт-идентичен).

### Э4 — пилот владеет стеком `23911e7`

- **Fixed (L2, сценарий §2.2 задания)**: сброс ступени был автоматом
  учётной модели; сохранение/переработка непредставимы.
- `Ship.stages_attached` — текущая длина стека (0 = ленивый legacy-дефолт
  «все attached»); фасады билетов считают ATTACHED стек.
- `jettison_stage` — сброс нижней (сгоревшей первой) ступени за борт:
  конструкция уходит из книг (обломки, кг в событии — §9.2 закрыт);
  `recycle_stage` (Q4 одобрен) — демонтаж В ТРЮМ: dry вниз, hold вверх на
  те же кг (консервация массы ВНУТРИ корабля; лимит трюма referees).
- Последняя ступень (бус) не сбрасывается (`last_stage`); designed-стек
  сбрасывает семью ступени и её блок моточасов, следующая ступень становится
  первичной. Действия — в §58 диспетчере и ACTION_TYPES (I-1: мир
  валидирует всё).

### Проверки

- pytest **586 passed / 2 skipped** (было 556): +7 Э1, +6 Э2, +11 Э3/Э5,
  +7 Э4, обновления pinned-тестов Э7.
- witness `d8e097c9…` **байт-идентичен** всем четырём этапам.
- ruff: All checks passed. Ни одного коммита в GitHub (доставка бандлом §51).

### Осталось по ТЗ (следующая сессия)

- Э6 = PHASE 10-3: дефектность от per-family зрелости + `engine_service_record`
  (эксплуатационная эффективность как третий, отдельный показатель §4.1).
- Э8 = PHASE 3-P: списание `power_kw` выжига из энергоучёта (L6).
- Э9 = PHASE 3-S: парус как ступень-семейство (L7).
- Q8: пересмотр порогов TECH_EXP по фактической динамике evo-прогонов.

## [Unreleased] — 2026-12-12 (session 3): ТЗ «Многоступенчатые зонды и зрелость технологий» — DOC-ONLY, ждёт согласования владельца

Base: 155e9e0 (owner push). Задание владельца (§8): «На текущем этапе
выполнить только исследование и подготовку ТЗ» — КОД НЕ МЕНЯЛСЯ, тесты не
тронуты (pytest 556 база HEAD).

### Added

- **docs/TZ-MULTISTAGE-TECH.md** (v1.0-draft, registered in instructions.md
  §3.8): 12 sections -- verified current state with file:line addresses;
  11 limitations (L1 single-engine genome + `engine_ambiguous` assembly
  refusal assembly.py:156; L2 stages are equal-share formula terms, not
  objects; L3 birth guarantee priced on the interstellar family; L4
  tech_experiments farmable by repeating one blueprint economy.py:999; L5
  stars/generations milestones read the LIVING population only -- tech_level
  can REGRESS after fleet deaths; L6 burn power_kw declared but never
  consumed; L7 no sails; L8 drones on nuclear-pulse TRL 3; L9 maturity
  unused; L10 stale staged_fuel_for_dv docstring; L11 single-engine
  maturity). Target architecture: per-stage genome fields
  (stage_engines/stage_fuel_frac, uniform default bit-identical), explicit
  stages_attached with jettison/recycle as PILOT decisions, per-stage
  engine legality (TRL/tier rules unchanged), birth guarantee kept VERBATIM
  (no orbital reproduction -- a conscious decision, not forgotten work),
  experiment novelty via design fingerprint registry (proven_designs),
  high-water-marks milestone registry (monotone, gate reads history,
  population_now published alongside), three separate maturity stages
  (buildability / experimental proof / operational record). 9 staged
  implementation steps (Э1-Э9, Э1-Э2 recommended first: small, gate
  hygiene) each with acceptance criteria and tests; 8 owner questions
  (Q1 guarantee pricing basis, Q2 HWM, Q3 fingerprint, Q4 stage recycling,
  Q5 drone re-pinning, Q6 PROPULSION_REALISM §0.4 amendment, Q7 ion branch,
  Q8 thresholds); §10 lists what is intentionally NOT implemented.
- Cross-reference note in TZ-SIM-DEEPENING §11: the new ТЗ EXTENDS its
  slices (no competing order).

### Changed

- instructions.md §3.8 document map: TZ-MULTISTAGE-TECH.md row added.

## [Unreleased] — NIGHT 9 session 2 2026-12-12: PHASE 10 slice 2 (the honest technology gate) + TZ for the next stages + cleanup sweep

Base: af21ee2 (owner push of session 1). Journal: reports/night-2026-12-12-2.md.
Tasks: the owner's TZ handoff (via ChatGPT) -- audit, cleanup, continue PHASE
10 with working functionality -- plus the owner's directive "подготовь себе
документацию-тз для следующих этапов".

### PHASE 10 slice 2: technology discovery EARNED from proven experiments

- **The gap** (PLAN §6.5): tier 3/4 flipped on star/generation milestones
  alone -- a fleet that reached 3 systems could suddenly mount the Orion
  study drive its industry never prototyped. Now milestones are NECESSARY
  but not SUFFICIENT: a design study (catalog TRL < 6) opens only with a
  PROVEN experimental record.
- `vnp_sim/universe/genome.py`: `TECH_EXP_T3=8` / `TECH_EXP_T4=32` named
  thresholds (the x4 proportion = the depth of the climb from proven
  engineering: Orion TRL 3 vs gas-core fusion TRL 2); `tech_level(sim)`
  reads `sim.tech_experiments` (core physical state, backend-independent --
  RULE bots design children through the same EVO-V1 channel).
- `vnp_sim/universe/economy.py` build_child: a SUCCESSFUL designed build =
  one proven experiment (a refused blueprint produces no hardware and
  counts for nothing; design=None is a photocopy, not an experiment);
  `sim.engine_maturity[family]` keys the family the CHILD actually flew
  (post-clamp/mutation); the SHIP_BUILT event carries an additive
  `experiment` flag.
- TRL linkage (single source: docs/PROPULSION_REALISM.md §5 new): TRL >= 6
  families (chemical 9 / ion 6 / NTR 6) stay unconditionally inside the
  baseline tier 2; TRL < 6 (pulse 3, fusion 2) open ONLY through the
  experiment gate. No other opening path added.
- Observability, ONE source of numbers `SimState.tech_progress()`:
  evolution_report (additive `tech_experiments`/`engine_maturity`), the
  gateway snapshot (additive `tech_progress` block, both modes), the gated
  AI `design_guide.tech_progress` (an experiment is now a PLANNABLE
  activity for the agent), docs/ai_system_prompt.md §3.1 ladder section.
- Tests: tests/test_tech_gate.py -- 12 tests: milestones alone do NOT open
  the pulse study (pinned refusal), milestones+8 open it END-TO-END (a
  pulse child is actually PRINTED and the maturity ledger keys it), tier 4
  needs its own 32, refusals/design-less builds never count, the ion birth
  honesty (stocked parent prints an ion-design child; a drained parent is
  honestly refused and not counted), gate discipline (the kernel
  observation never carries design_guide).

### TZ for the next stages (owner directive)

- **docs/TZ-SIM-DEEPENING.md** (registered in instructions.md §3.8): 11
  sections, each a SLICE of an existing §26 phase, not a competing
  roadmap: PHASE 10-2 (this session) / 10-3 (family maturity ->
  defect curves, production processes as technology) / 10-4 (component
  design space with an energy-balance validator); PHASE 3-P (burn power
  into the energy accounting: NEXT-C 96.6 kWe/module is declared but never
  paid); PHASE 3-S (solar sails, IKAROS/NEA Scout class, real flux);
  PHASE 3-D (DRONE-PROP: interplanetary drones currently fly the
  nuclear-pulse STUDY drive -- existing-tech hop recalculation); ENV-1
  (deterministic seeded environment stochasticity, gate-off by default);
  CLIENT-1 (headless client runtime smoke -- the LESSONS §2 rule
  executed); CORE-1 (the §39 architectural memo before any kernel
  refactoring, owner approval required); PHASE 12-1 (batch reruns and
  honest survival statistics).

### Cleanup sweep (small, safe changes only)

- CHANGELOG.md: duplicated header removed; README stage now carries
  PHASE 10; PLAN §6.5 rows for PHASE 3/10 point at the TZ slices.
- ruff: 26 pre-existing errors -> **0** ("the noise does not grow" -- now
  finished): the dead `view_before` in the gateway command path, 4x
  redundant `int(round(...))` casts, 4x unused unpacks, 4x Cyrillic «ТЗ»
  in English docstrings (invariant I-11), one 101-char line, and two
  historical Russian comments translated verbatim (mapgen 3D fix owner
  quote, brain 2026-12-06 blacklist fix note -- meaning preserved).

### Honest consequences found and recorded (NOT silently changed)

- Ion/chemical reproduction through build_child is nearly impossible: the
  birth guarantee (owner decision 2026-12-07: viability = land + ascend)
  refuses an ion blueprint with a drained parent tank, and chemical
  designs cannot close the 20 km/s mission dv. Honest physics, but it
  means drive evolution through reproduction currently lives in the NTP
  class only. Raised to the owner as a research finding + question
  (orbital-only births?); no silent change (§38).

### Checks (§53 + witness)

- pytest: full suite green (556 collected, exit 0, 1 skipped as before);
- ruff: All checks passed;
- determinism witness: d8e097c9... -- byte-identical before/after (the
  gate is never crossed in the witness scenario; crossing it later is the
  DECLARED semantic change);
- evo_headless fresh (~120 years): 0 bot_errors, fleet alive, tech=2;
- gateway e2e: E2E OK; AI-chat e2e (gate open): AI-CHAT E2E OK (5/5).

## [Unreleased] — NIGHT 9 2026-12-12: PROPULSION REALISM + docs modularization + cleanup (owner: «где реализм двигателей?.. зонды обходились существующими технологиями», «instructions.md разросся», «почисти проект», «напиши о прошлых ошибках», «это симуляция, не игра»)

Base: 927d8a6 (owner perf commit). Journal: reports/night-2026-12-12.md
(NIGHT 9 section). The fleet flies EXISTING technologies only; every number
now cites real hardware. Full suite: pytest green, ruff noise scoped.

### Propulsion realism (the core of the directive)

- **New single source of numbers**: docs/PROPULSION_REALISM.md -- the catalog
  of real reference hardware (RS-25 flown TRL 9; NEXT-C ion wall flying on
  Psyche + 100 kWe SP-100-class unit TRL 6; NERVA NRX quad pods TRL 6 from
  the 1968-69 XE ground demos; Orion and gas-core fusion kept as
  `buildable=False` DESIGN STUDIES, tiers 3-4), per-module masses/powers/
  propellants/TRLs, and the DERIVED cruise caps (seed staged budget 2.06 ->
  v_cap = (ue*2.06 - 2 km/s)/2). Old unwished caps (chemical 12, NTP 25,
  fusion 120 km/s) violated the sim's own Tsiolkovsky budget -- replaced.
- `vnp_sim/universe/propulsion.py`: Engine gained reference/isp_s/
  engine_mass_kg/power_kw/propellant/trl/buildable/source fields; new
  electric-ion family (the flown efficient tech the roster was missing);
  DEFAULT_ENGINE nuclear-pulse -> **nuclear-thermal** (the top EXISTING
  family); tier map re-based: chemical 0, ion 1, NTP 2 (baseline =
  existing tech only), pulse 3 (earned study), fusion 4 (earned deeper;
  genome.tech_level extended).
- Honest fleet consequences (pinned by tests): the 4.37 ly hop on the NTP
  cap takes ~163,800 years; Sol's only intra hop (33.6 km/s Hohmann) is
  beyond NTP capacity (~22 km/s) -- refusal pinned by
  test_ntp_cannot_afford_the_dearest_sol_hop; the seed probe is now a
  DESIGNED 260 t / 4-stage / 2-quad / 900 t-fuel / 340 t-hold stack
  (validated hull closure + 20 km/s class mission); START_FUEL tracks the
  seed tank; ENGINE_MODULE_KG now DERIVED from Engine.engine_mass_kg
  (single source).
- `my_bot` knowledge tables synced (UE/cruise/thrust/mass per family, the
  new tier map in candidates+desire, ENDOWMENT now prices the child's own
  land+ascend tickets from birth-world telemetry instead of the pulse-era
  full-hop proxy, parent_keep mirrors economy.build_child semantics).
- `demo_bot`: ue from the flown genome (not the stale 40 km/s), the
  LIFTABLE-HOLD rule (the sim's T=1.15 fill bound), recall with a planned
  hold_kg, honest refine-before-stranding in orbit, LOSS_LANDING calibrated
  to the world's K_land family; orbit-refine keeps the cycle alive after
  the honest ascent drain.
- economy.build_child/refit: the mass gate prices the EFFECTIVE charge
  (a finished spare leaves the hold at its stocked mass).
- fleet_design: the dv firewall validates the genome's STAGED capacity
  (fleet_design_verdict "dv_short"), Vehicle gained nested_staging_ok for
  the fleet's documented monolithic-bus model.

### Docs modularization + lessons (owner directives)

- instructions.md 2863 -> 597 lines (constitution only: philosophy,
  invariants, agent rules, reporting, delivery). New section 3.8 "doc map"
  keeps every historical "instructions.md N" resolvable (sections kept
  verbatim in the new files).
- New docs: ARCHITECTURE.md (parts II-XVIII), ROADMAP_PHASES.md (part XIX +
  XXIV), AGENT_TASKS_ARCHIVE.md (part XXIII), TZ-AI-AGENT.md (parts
  XXVI-XXVIII: TZ 58/59/60), PROPULSION_REALISM.md, LESSONS_LEARNED.md
  (10 lessons: parse gate, runtime vs syntax, "you broke a lot", breadth
  over depth, sourceless numbers, doc bloat, constant duplication, silent
  refusals, repo junk, simulation-vs-game wording).
- PLAN.md 6.5: phase depth audit table (deep/medium/shallow with honest
  gaps); docs/ai_system_prompt.md teaches the new tier map.

### Cleanup

- scripts/archive/ deleted (18 legacy diagnostic scripts; git history keeps
  them); ruff.toml: legacy capture/visual tools scoped with per-file
  ignores so the noise stops growing; new-code lint footprint clean.

### Tests

- Full suite green; new pins: per-family derived cruise caps, the honest
  NTP hop refusal, staged-dv verdict, liftable-hold demo cycle (land ->
  mine -> climb -> honest hop refusal -> refine -> land again).
- Determinism: unchanged paths are untouched; the propulsion/seed changes
  are a declared semantic change (the witness hash changes with them --
  documented in the night journal).

## [Unreleased] — NIGHT 8 2026-12-12: simulation PERFORMANCE pass per instructions.md §35 (+51% warp ticks/s, +25% gateway slow path, 2.65x on the profiled slow window) with the determinism witness hash BYTE-IDENTICAL (base 5e810bb)

Owner night directive: "продолжай работу согласно instructions.md и поработай
над оптимизацией симуляции". Journal: reports/night-2026-12-12.md. No semantic
change: `scripts/perf_witness.py` (seed 42, 3 ships, 11.43 sim-years, 1005
events) printed the same sha256 before and after every optimization step
(5aedd20672340d3cb2db61dce4b6955962aba4fb7edc225922fdfe03d225b72c).

### Performance (all byte-identical, §35: profile -> optimize -> verify)

- **New harnesses**: `scripts/perf_witness.py` (determinism witness sha256 +
  slow/warp ticks-per-second) and `scripts/profile_sim.py` (cProfile of the
  gateway realtime path W1 and the kyr-scale warp path W2). Baselines: warp
  3.64M ticks/s, slow 2352 ticks/s, W1 287 us/tick.
- `world/environment.py`: precomputed 1440-tick sol table (`sun_state_sol`)
  returning exactly the floats the formula produces; per-tick trig is now an
  O(1) lookup (I-5 kept: still a pure function of the tick).
- `world/state.py advance()`: environment read into locals once; Unit.charge /
  Unit.consume / max-min thermal clamps inlined with the same float expression
  order; `_check_failures` iterates the parts dict directly (no per-unit list
  copy per tick); panel health inlined into the hot loop (same expression).
- `units/unit.py`: `panel_health_of_dose` binds math.exp at module level (no
  per-call import); new `parts_dirty` guard (set by add_wear / repair_wear /
  from_dict / world import) lets the per-tick failure net skip units whose
  parts were untouched -- older pickles default to a full sweep.
- `universe/panels.py`: the inverse-square panel flux factor is cached per
  planet_id (a_au is immutable; cached value == the expression bit-for-bit) --
  the slow path recomputed it per ship per tick.
- `universe/sim.py step()`: hoisted method/dict lookups out of the per-tick
  loop, drone scan skipped when no drone is in flight.
- `units/my_bot.py`: bounded memos for the two PURE physics helpers
  `_staged_fuel` / `_surface_ticket` (measured 740 calls / 40 unique and 160 /
  11 per decide window) -- ~19x fewer forward() integrations per decision,
  identical floats for identical arguments (no rng, no state read).
- `world/state.py snapshot_for()`: the 625-cell Python sensor scan is one
  numpy window (np.ix_ + nonzero); scan order and int()/float() conversions
  preserved -- observations byte-identical.

Results: warp 5.49M ticks/s (+51%), gateway slow path ~2950 ticks/s (+25%),
profiled slow window 2.65x (287 -> 108 us/tick), bot decide window ~19x less
forward() work. Ruff: the 4 new errors fixed (102 pre-existing ones outside
tonight's scope untouched).

## [Unreleased] — NIGHT 7 2026-12-11: PHASE 8 acceptance completed, PHASE 9 slices 1+2+3 (ТЗ §59/§59.5/§59.6), the MANUAL copy-paste bridge + system prompt v2, and §58.9 the AI-CHAT in the Godot summary (no answer files; live-gateway e2e) (base 7c40dda)

Owner night shift 7 (autonomous decisions per the night directive; the
developer-agent played the probe's AI in live sessions). Journals:
reports/night-2026-12-11-2.md, reports/AI-LIVE-SESSION-2026-12-11.md,
reports/AI-MANUAL-COPYPASTE-2026-12-11.md.

### Added

- **PHASE 10 slice 1 -- technology experiments through the AI protocol
  (ТЗ instructions.md §60)**: the observation gains `design_guide` (the
  same fields/clamps the design validator enforces: engines by earned
  tech, stages/dry_kg/rover_count/fuel_frac/hold_frac/engines/traits +
  can_build + last_verdict); the chat agent's world verdicts now feed
  the memory like the RULE path's (refusal weights §59.5); a build
  action carrying a `design` lands in the agent's EXPERIMENT ledger
  (`ai_memory["experiments"]`, tail 16, design -> world verdict); the
  system prompt gains §3.1 (the experiment contract: change 1-2 fields
  at a time, a refusal is data, the memory lives across generations).
  Gate closed = byte-identical (golden cb2a8ba0...). Tests 533 passed.

- **§58.9 AI-CHAT in the Godot summary -- the owner chats with an
  external LLM WITHOUT answer files (owner directive 2026-12-11)**:
  the "CHAT WITH AGENT (AI)" button in the agents column opens a chat
  overlay (log tape sim/owner/system, COPY PROMPT puts the fresh
  prompt+observation package on the OS clipboard, a paste field sends
  the raw reply to the gateway); the reply goes through the ACCEPTED
  manual cycle (ChatBackend extract -> ai.runtime.step thoughts/counters
  -> dispatch_bot_action, I-1); the chat state lives in the SESSION (not
  the sim state -- golden untouched); additive ai_chat snapshot block
  (gate-gated); Command += ai_mode/ai_prompt/ai_chat (+text/on);
  start_von.bat enables VON_AI_RUNTIME=1 so the chat works out of the
  box; the file bridge (prompt.txt/answer.txt) stays as the CLI backup.
  Evidence: scripts/e2e_ai_chat_check.py on a LIVE gateway
  (mode block, 18742-char package, fenced envelope executed, honest
  garbage hold line). Tests 528 passed 1 skipped (+10).

- **PHASE 9 slices 2+3 — weighted memory mutations + agent
  specialization (ТЗ instructions.md §59.5/§59.6, v1.6)**: the refusal
  ledger is FLOAT-WEIGHTED and mutates at inheritance on the REGISTERED
  stream `genome:<child_id>mem` (I-3: forget p=0.35, survivors decay
  exp(−0.18) with a ±0.25 multiplicative jitter, floor 0.05, top-16 by
  weight; fresh refusals add +1.0 on top of decayed ancestry); the
  agent's STABLE specialization `ai_memory["role"]` (inherit p=0.7,
  else the birth-telemetry mutation — a mutation must change), rendered
  by `agent_view` with the telemetry fallback; the evolution report
  carries an additive `ai` block (agents/degraded/specialization/
  fitness best+avg/lineage with provenance) and evo_headless prints the
  `ai_evolution:` line; `remember_refusal`/`refusal_share`/`ai_fitness`
  operate on weights; gate closed = byte-identical (golden cb2a8ba0…).
  Tests 518 passed 1 skipped (+7). evo evidence: 18 prints, gen 3,
  0 bot_errors, weights decay across generations (2.0 → 0.82…1.92).

- **MANUAL copy-paste bridge (night-7 continuation, owner directive):
  drive the probe through an external chat WITHOUT API tokens** —
  `vnp_sim/ai/manual.py` (`load_system_prompt` — only the text below the
  file's marker reaches the network; `build_prompt_package` — the
  paste-ready prompt+observation block; `extract_envelope` — the
  forgiving parser of a RAW chat reply: markdown fences, prose, stray
  objects, braces inside strings); `ManualBackend` writes
  `runs/ai/<id>/prompt.txt` EVERY cycle and accepts decision.json OR
  answer.txt/decision.txt (a malformed paste keeps the window open);
  the server banner prints the owner's step-by-step, `--wait-seconds -1`
  waits forever; `ai_manual_loop.py observe --package` and
  `connect --answer-file`; the HOWTO for the owner:
  docs/ai_manual_howto.md; the LIVE copy-paste session (the
  developer-agent as the external network, 3 cycles: deploy executed
  from a fenced reply, hold accepted, the honest timeout skip) —
  reports/AI-MANUAL-COPYPASTE-2026-12-11.md.
- **System prompt v2 (docs/ai_system_prompt.md, §58.3.4)**: the previous
  text was «абсолютно не понятен для внешней нейросети» (owner) — the v2
  is a self-contained operational contract: the observation schema field
  by field with units, the action dictionary with REAL arguments and
  refusal names, world rules, survival priorities, the hard output
  format (ONE JSON envelope, Russian thoughts ≤ 200 chars), a full
  example including a refusal breakdown, a self-check list.
- **RULE acceptance §58.8.2** (`scripts/ai_rule_e2e.py`): a LIVE SimSession
  fleet (4 my_bot ships) × 25 sim-years with the AI runtime gate open —
  0 BOT_ERROR, 444/444 decision cycles carried thoughts (a hook wrapper
  proves the tail advances even with a full ring), the fleet reproduced
  (probe-03-c1's thoughts led too); the REAL gateway `space_snapshot`
  captured with the `agents` block as evidence
  (reports/AI-AGENTS-SNAPSHOT-2026-12-11.json, now with `ai_fitness`).
- **Persistent MANUAL server** (`scripts/ai_manual_server.py` +
  `ai_manual_loop.py connect`): a live sim process drives the file queue
  runs/ai/<id>/observation.json -> decision.json (timeout = the honest
  reflect skip, §58.5); the client prints the observation / delivers one
  pre-validated envelope; session.log + session_summary.json per run.
  Two live sessions (realtime 1 sim-hour/step; warp 60 days/step): deploy,
  first ore 849.6 kg, load_depot executed, the nothing_to_load refusal
  worked through a reflect thought on the next cycle
  (reports/AI-LIVE-SESSION-2026-12-11.md).
- **PHASE 9 slice 1 ТЗ** (instructions.md v1.4, ЧАСТЬ XXVII/§59) and its
  implementation, all under `VON_AI_RUNTIME`:
  - `ai/memory.inherit_memory(parent, child)` hooked into `build_child`:
    the child starts with a PRUNED copy of what the parent SAW (visited
    worlds, the top-16 refusal ledger, the last 16 notes; goals empty);
    the gate closed leaves the empty default (golden untouched);
  - `ai/memory.ai_fitness(ship)`: the deterministic effectiveness verdict
    (100×children + 10×visits − 2×refusals − 50×degraded −
    100×refusal_share), additive `ai_fitness` field in the `agents` block;
  - degradation: the rolling 3-verdict window in ai_counters.verdicts (a
    helper table, the decisions total stays clean) — 3 refusals in a row
    flag `ai_memory.degraded` and write a reflect thought; any accepted
    action clears the streak. The fleet path is never touched (I-1).

### Fixed

- **One public execution path**: the bot dispatcher moved out of
  `_run_bot_decisions` into the public `SimState.dispatch_bot_action`
  (RULE and MANUAL share it; no second physics). Fleet path byte-identical
  (golden cb2a8ba0… re-verified after every kernel edit).
- **The AI action vocabulary matches the REAL bot contract**: the
  fictitious `dispatch_drone`/`drone_action` names are gone (an envelope
  with them always got BOT_ERROR), the real `drone_send` is legal, and
  `skim_belt` + `refine_propellant` became REACHABLE (the inline
  dispatcher had a dead `refine` branch shadowing refine_propellant).
  `docs/ai_system_prompt.md` synchronized.

### Tests

- 496 passed, 1 skipped (ai runtime 19; ai evolution 8: pruned
  inheritance, the fitness monotonicity + formula, degradation streaks,
  the dispatcher vocabulary coverage, the persistent server cycle).
- ruff 115 (the 7c40dda baseline is 116 — cleaner than the base);
  golden cb2a8ba0… byte-identical.

## [Unreleased] — NIGHT 6 2026-12-11: PHASE 7 deepened (staged ISRU chain), PHASE 8 slice (AI Runtime + protocol + agents panel), PHASE 8 ТЗ committed (base 460afa8)

Owner night shift 6 (autonomous decisions per the night directive; the
owner authorized using the developer-agent itself as the probe's AI for
testing). Journals: reports/night-2026-12-11.md,
reports/AI-MANUAL-SESSION-2026-12-11.md.

### Added

- **PHASE 8 ТЗ (owner-mandated)** (instructions.md v1.3, ЧАСТЬ XXVI/§58):
  the full technical specification for the AI architecture — runtime
  modules, the exact sim<->AI protocol (observation packet / action
  envelope / thought records), the LLM system prompt structure
  (`docs/ai_system_prompt.md` as the single source), backend modes
  RULE/MANUAL/API, the summary-menu agents panel spec, effectiveness
  counters, acceptance criteria. Committed BEFORE the implementation
  ("четкое тз нужно сделать обязательно").
- **Staged ISRU production chain (PHASE 7 deeper, owner-gated
  `VON_PROD_CHAIN`, env `VON_PROD_CHAIN=1`)**
  (`engineering/production.py`): ore -> refined feedstock (yield = the
  crust's geology purity; the slag IS the removed impurity) -> selective
  per-material extraction (titanium 1.2% of the crust, copper 0.15% --
  electronics is the scarce resource; polymers honestly NOT producible
  from regolith) -> fabricated spare parts (drive_module / panel_set /
  seal_kit / electronics) and industrial rigs (a rig INSTALLS a parallel
  line; RIGS_MAX=4 -- capacity reproduction is itself a production act).
  Mass-conserving at every stage (tailings RETURN to the feedstock, only
  fused slag leaves), power-paced at the LOCAL flux x panel_health (the
  p-smelter's honest pacing), wearing the ONE plant ledger. 17 tests
  (`tests/test_production.py`) + `scripts/chain_e2e.py` (4 planets x 25
  years: refine -> smelt -> fabricate, partitions consistent 4/4).
- **Cargo partitions** (`Ship.chain_stocks`): the hold stays ONE mass
  ledger (burns price it); the chain's ore/feedstock/materials/spares
  view is drained ORE-FIRST by every hold consumer (build, refit,
  refine, jettison, overhaul) -- a strict no-op while the gate is closed.
- **QC bridge to repairs**: fabricated spares carry lot quality
  REFINED_PURITY 0.95; `refit_drive` prefers a fabricated spare (a
  finished good, no swarf) over the raw-ore emergency machine shop, and
  the bench defect odds scale with the lot quality
  (`failure_rate_factor`) -- a scrap emergency lot doubles them.
- **PHASE 8 slice (owner-gated `VON_AI_RUNTIME`, env
  `VON_AI_RUNTIME=1`)** (`vnp_sim/ai/`): the sim<->AI protocol
  `VON_AI_PROTOCOL=1` -- observation packets (public facts + role +
  recent thoughts + memory), action envelopes (1-4 Russian thoughts <=
  200 chars + ONE action from the exact Bot-contract vocabulary), thought
  records (a 64-entry ring on every ship); RuleBackend (the fleet pilots
  fly byte-identically, their decisions are TEMPLATED into thoughts with
  the observed numbers), ManualBackend (the file-queue loop
  `runs/ai/<id>/observation.json -> decision.json` -- the
  developer-agent-as-AI mode), ApiBackend (the fixed request shape;
  fails loudly until the owner supplies an endpoint -- no keys in the
  repo); agent memory (goals/visited/refusals/notes) and effectiveness
  counters (decisions/refusals/actions) as the PHASE 9 fitness input.
  15 tests (`tests/test_ai_runtime.py`).
- **Agents panel (§58.6)**: the summary menu's 4th column «АГЕНТЫ ИИ» --
  the agent list (id/role/state/last thought) and the thought feed with
  colored kinds; data from the additive `agents` gateway block on both
  snapshot types (view-only, I-8; PROTOCOL_VERSION unchanged).
- **`scripts/ai_manual_loop.py`**: observe/decide/auto modes for the
  MANUAL acceptance; the session journal
  `reports/AI-MANUAL-SESSION-2026-12-11.md` (6 decisions, 2 honest
  refusals worked through reflect thoughts).
- **`docs/ai_system_prompt.md`**: the single-source LLM system prompt
  (world rules, the exchange contract, survival priorities, the
  canonical example).
- **`scripts/chain_e2e.py`**: the chain's end-to-end smoke (also runs the
  AI-runtime acceptance §58.8.2: thoughts on EVERY decision cycle).

### Fixed

- **`_bot_observation` returned an inline dict** -- it now builds `obs`
  first and appends the gated `chain` block (the golden obs is
  byte-identical when the gates are closed).
- Layer contracts (tests/test_layer_contracts.py): universe/gateway ->
  ai is now an ALLOWED direction (the documented ТЗ exception); ai may
  not import gateway.

## [Unreleased] — NIGHT 5 2026-12-10: PHASE 5 + PHASE 6 completed, PHASE 7 slice (plant QC), three owner-gated extensions (base f4dec8e)

Owner night shift 5 (decisions autonomous per the night directive).
Journal: reports/night-2026-12-10-3.md.

### Added

- **Nodal thermal network (PHASE 5 completion)** (`engineering/thermal.py`):
  steady-state one-bus model — mounted nodes with conductance links (the
  heat-pipe rule: no component runs >60 K above the bus, required pipe mass
  priced at 2000 W/kg), SELF-RADIATING solar arrays (absorption (1-eta)x
  flux rejected from their own two faces), engines on the open cycle (the
  PHYS 2 rule), thermostatic survival heaters priced against the bus's own
  power surplus at the LOCAL flux — a big radiator on a cold small bus
  honestly needs heaters and a deficit is refused. 8 tests
  (`tests/test_thermal.py`).
- **Maintainability (PHASE 5 completion)** (`engineering/vehicle.py`):
  `spares_fraction` with the maintenance factor on the series lambda
  (full coverage at 15% of dry mass, 2% floor, missions > 2 yr without a
  parts room are refused `no_spares`); reference builder carries a 5%
  parts room and a heater-affordable radiator.
- **Genome -> Vehicle verdict (PHASE 5 completion, owner-gated
  `VEHICLE_CHECKS`, env `VON_VEHICLE_CHECKS=1`)**
  (`engineering/fleet_design.py` + `economy.build_child`): the live fleet
  blueprint passes the hierarchy firewall the assembly cannot run —
  engine life against the drive resource, the reliability budget with the
  parts room, the thermal network at the LOCAL flux (1361 x L / a^2) at
  the child's OWN birth gravity. Gate closed = byte-identical fleet path.
  6 tests (`tests/test_fleet_design.py`).
- **Derived planetology (PHASE 6 completion)** (`universe/catalog.py`):
  `Planet.atmosphere` (ONE source of truth — the surface renderer's
  retention model; transit spectroscopy = public intel fact) and
  `Planet.geology` (crater-age class young/mature/ancient from the seeded
  age). Derived properties: no stored fields, no draws — replays and
  fingerprints byte-identical.
- **Minor bodies / asteroid belts (PHASE 6 completion)**
  (`universe/minor.py`): 0..1 belts per star seeded in REAL planetary gaps
  (stream `belts:<star>`, independent of the planet streams), public
  astrometry in `intel["belts"]`; owner-gated `VON_SMALL_BODIES=1`
  interaction: `skim_belt` — rendezvous priced with the ship's OWN exhaust
  velocity, the belt ledger decrements by exactly what the hold gains
  (double mass conservation, `BELT_SKIMMED`). Bots do not call it yet.
  9 tests (`tests/test_minor.py`).
- **Sensors with an effect (PHASE 6 completion)**: the survey flag is a
  design requirement (`MISSION_REQUIREMENTS["survey"] = "sensor"`); under
  `PLANET_FOG` the intel reports the sensor suite's CURRENT richness
  estimate — a deterministic geometry-signed error decaying with days in
  system (SURVEY_ERR0 0.30, TAU 20 sols), exact below 2%.
  `tests/test_observability.py` +3.
- **Plant quality control (PHASE 7 slice, owner-gated `PLANT_QC`, env
  `VON_PLANT_QC=1`)** (`engineering/quality.py`): the replicator plant
  WEARS — every smelted tonne and every printed child accrues
  `Ship.plant_wear`; a child INHERITS a fraction of the parent's wear
  (worn builds worn); lot quality = crust purity (the PHASE 6 geology
  classes) x machine condition; a worn plant pays MORE production waste
  and its lots carry lambda/q in the reliability budget; `overhaul_plant`
  action (5% of dry mass as feedstock, wear x0.2 — never factory-new) +
  the demo bot's maintenance loop (a QC-refused pilot overhauls before
  retrying). The wear ledger accrues ungated; all consumers are gated
  (golden safe). Gated evo (60 s): 30 ships, 0 bot_errors, overhauls in
  the event stream. 9 tests (`tests/test_quality.py`).

### Fixed

- **The QC bridge was dead**: `Vehicle.validate()` priced the reliability
  budget WITHOUT the lot quality (the `quality` parameter never reached
  the check). `Vehicle.quality` is a real field now — the verdict
  honestly penalizes worn-plant lots.
- **Fleet policy retune (autonomous)**: the parts room 6% -> 10% — with
  the seed lambda 0.0615 a plant below lot quality 0.45 lost R(4) under
  the floor even FRESH (the gate would sterilize the fleet); now a fresh
  plant builds on any crust and a FULLY worn one honestly refuses the
  HEAVY lots (lean mutations still clear — selection pressure toward
  reliability under QC).

## [Unreleased] — NIGHT 4 2026-12-10: PHASE 4 completed (gravity-assist routes), PHASE 5 slice (vehicle hierarchy), env-gated owner extensions (base 8f21411)

Owner night shift 4 (decisions on the morning questions made autonomously
per the night directive). Journal: reports/night-2026-12-10-2.md.

### Added

- **Gravity-assist routes (PHASE 4 completion, owner-gated `GRAV_ASSISTS`)**
  (`universe/assists.py`): linked-conics planner — the ship departs onto an
  intermediate ellipse E0 (aphelion bisected until the flyby's energy supply
  `v·ΔV_pump` covers the gap to the direct ellipse), crosses the heaviest
  body between the orbits OFF-apsis (v_inf > 0 by construction), turns the
  asymptote by the honest patched-conic max at rp = 1.05 body radii, then
  rides the direct ellipse's remaining arc (capture burn unchanged). Energy
  closes at machine precision. The refused ross-128 outer hop flies at −40%
  dv (`scripts/evidence_flyby.py`, `reports/phase4_flyby_route.png`).
  Integration: `travel_to_planet` retries a refused OUTBOUND hop with the
  assisted route; `SHIP_FLYBY` is a non-cancellable telemetry horizon wired
  into both step paths and the §6.6 belt; 12 tests (`tests/test_assists.py`).
- **Run-scoped owner gates** (`navigation.py`): `VON_NAV_UNCERTAINTY=1` /
  `VON_GRAV_ASSISTS=1` open the PHASE 4 extensions for ONE RUN without a
  code commit; shipped defaults stay OFF — the golden slice is untouched,
  a permanent flip remains a dedicated owner decision.
- **PHASE 5 slice: hierarchical construction** (`engineering/vehicle.py`):
  Stage/Vehicle hierarchy, TWR ≥ 1.05 at every stage ignition, engine life
  vs the fleet's own resource ledger (`rated_burn_s × ENGINE_FAIL_FRACTION`,
  carried in `engine_component.extra` — one source of truth), series-system
  reliability budget R(t) = Πe^(−λt) with documented per-kind rates and
  floor R ≥ 0.85; nested staging inside one Assembly is a modeling error.
  Reference two-stager validates clean; 12 tests (`tests/test_vehicle.py`).
- **PHASE 6 slice: partial observability** (`universe/observability.py`,
  owner-gated `PLANET_FOG`, env `VON_PLANET_FOG=1`): the bots' intel stops
  printing `resource_rich` from tick 0 — astrometry stays public (a telescope
  measures it), deposit richness is fogged until a fleet ship ORBITS or LANDS
  on the world (one low-orbit pass = a survey, class-B). The bots' readers
  degrade honestly to the neutral prior 1.0; a child is constructed with the
  intel of its birth (parents' surveys included). `PLANET_SURVEYED` event on
  first survey, gate-conditional. 7 tests (`tests/test_observability.py`).
  Fog+gates evo (240 s): 42 ships, 15 transits, 7 arrivals vs the base
  43/12/4 — fleet behavior honestly changes (priors push exploration).
- **Feature-injection spec** (`docs/feature_injection_spec.md`): the ТЗ the
  EVO-CHECK queue demanded before any code (what/who/sign, determinism,
  owner gate, acceptance) — awaiting the owner's signature.
- **Morning-question decisions** (autonomous per night directive):
  Q1 gravity assists — model chosen (linked conics, outbound pump), shipped
  owner-gated; Q2 NAV_UNCERTAINTY — stays OFF in the core (golden firewall),
  enabled per run via env gate with paired evolution evidence; Q3 cruise
  calibration — UNCHANGED (30 km/s is the honest drive capability; ETA of
  thousands of years is the physics, not a bug); Q4 — spec written, no code
  until signed; propulsion-type relocation (`units/unit.py` seam) — types
  STAY in `universe.propulsion` (no cross-domain churn).

### Fixed

- **orbits.hohmann_burns**: departure/capture split extracted so the assist
  planner prices only the departure replacement; `hohmann` derives from it
  (same math, bit-identical).

### Notes

- §53 golden protocol finding: the digest is environment-sensitive (the
  same 5fcc4d9 tree prints 04c0e8f6… in the night-3 sandbox, cb2a8ba0… in
  this one — python 3.12.16, numpy 2.1.3). The invariant is pre/post
  bit-identity WITHIN one sandbox; recorded in docs/PHYSICS_ROADMAP.md §3g.

## [Unreleased] — NIGHT 3 2026-12-10: fleet ceiling 1000, harness aiming, docs alignment, PHASE 4 nav uncertainty (base 5fcc4d9)

Owner night shift 3 (blanket-confirmed, no questions per §56). Journal:
reports/night-2026-12-10.md.

### Fixed

- **Fleet ceiling raised to 1000** (owner directive): the stasis at
  ships=24 lived in the BOT POLICIES (`my_bot.FLEET_LIMIT`,
  `demo_bot.FLEET_LIMIT`), not in the sim (`MAX_SHIPS` already None).
  evo_headless 300 s: 46 alive at y=452 (was frozen at 24), gen3 alive,
  fusion 34/41 in gen2, 8 interstellar transits to 5 stars;
  reports/EVO-CHECK-FLEET1000-2026-12-10.md.
- **traj harness aiming** (owner: «чинить прицеливание нужно»): the close
  camera set cam.position directly, which the per-frame drive
  (`cam_target + _cam_dir()*cam_dist`) silently overwrote — the "close"
  shot came out at the system-fit framing. Now `_set_camera(…, false)`
  writes the same state the drive consumes; the close shot targets the
  transit ship with a frame sized to the remaining arc. Harness got a
  deterministic intra-system transit (spawn_bot + honest travel_to_planet
  at x1, then x6000 ≈ 42 d/s below the 3.8 y/s orbit gate); evidence:
  von_traj_arcs.png (full plan arc) + von_traj_arcs_close.png
  (ship-centred, curved trail).

### Added

- **PHASE 4 slice — navigational uncertainty (class-B), owner-gated**:
  universe/navigation.py draws a relative burn-execution error
  eps ~ N(0, 0.2%) per major burn (deterministic per-ship stream,
  I-3/I-5); the departure ticket stays priced as planned, the residual
  |eps|·dv is paid at the arrival apsis from the ship's own tank (staged
  inverse pricing + honest drive hours); unaffordable correction stays
  UNPAID as NAV_CORRECTION_DEFICIT (existing reserve mechanics bite — no
  stranding path). NAV_UNCERTAINTY=False default: zero draws, golden slice
  04c0e8f6… bit-identical. 8 new tests.

### Docs

- Documentation aligned with instructions.md (owner: «instructions.md и
  ресерч в приоритете… не игру, а симуляцию»): README Status = the real
  stage per instructions.md §26 (PHASE 0–3 closed, PHASE 4 in progress);
  PLAN.md hierarchy block (instructions + RESEARCH > spec > PLAN) with the
  phase-system mapping; RESEARCH.md guide updated; PHYSICS_ROADMAP.md §3f
  documents the 2026-12-09 PHASE 4 slice; BOT_AGENT_BRIEF fleet limit.
- Repo cleanup: 21 one-off stage diagnostics moved to scripts/archive/
  (with a per-investigation map); .hypothesis/ ignored; README layout
  matches reality (prereg/ appears at P6).

## [Unreleased] — NIGHT 2 2026-12-09: plan = Hohmann arc, PHASE 4 slice, revisit cache (base 7669082)

Owner night shift 2 (blanket-confirmed, no questions per §56). Journal:
reports/night-2026-12-09-2.md.

### Fixed

- **Плановая траектория = реальный путь** (client_godot/main.gd): the
  intra-system plan was a 2-point straight chord while the ship rides the
  Hohmann ellipse; the plan now samples the SAME arc from the ship's current
  progress to the arrival apsis (29 vertices). Interstellar plans stay
  honestly straight. Proof: verify.gd plan_arc reads the ImmediateMesh back
  (29 vertices, bulge 52% of chord) + von_traj_arcs.png.

### Added

- **PHASE 4 slice** (spec §2.2 "точный режим" + roadmap "численное
  интегрирование", "гравитационные манёвры"): universe/transfer_check.py
  verifies the analytic Hohmann ticket by RK4 integration with a
  KEPLER-SCALED step (fixed dt lied -17% on the catalog's worst pair,
  0.05 -> 3.92 AU e=0.975; adaptive certifies 2e-10);
  scripts/transfer_integrity.py certifies the whole seeded catalog (worst
  residual 2.2e-10 of orbit radius = 127 m on 782 Mkm); orbits.py gains
  flyby_turn_angle_rad + gravity_pump_dv_ms (patched conics, library only,
  not wired); 16 new tests; golden digest 04c0e8f6... bit-in-bit, I-3/I-5
  clean.
- **Region revisit cache** (client): the centre mesh + 295k-triangle
  collider are pure functions of the region payload; revisits now reuse the
  built pair from an LRU-3 cache keyed by payload hashes (~60 MB cap)
  instead of re-deriving ~150k vertices in GDScript. Boulders/far ring
  rebuild as before; shot.gd revisit step + von_revisit_cache.png evidence.

### Notable finding

- **Population pinned at 24 by PILOT POLICY, not physics**: after the
  ceiling removal (4c89c4c) evo_headless still shows ships=24 at y=1739 —
  both pilots self-limit (`FLEET_LIMIT = 24` in units/my_bot.py:717 and
  universe/bots/demo_bot.py:27) and never attempt birth. Raising it is an
  owner decision about his external bot (my_bot.py is owner-owned per
  phase_plan) — morning question #1 in the journal.

## [Unreleased] — NIGHT 2026-12-09: lakes ROOT CAUSE (client clamp typo) + summary fixes + region_patch x6 (base 57853c7)

Owner confirmed the 9f4cc58 payload fix did not cure the "lakes"; this
night found the real layer and closed it, plus the two summary-window
tasks and a server-side perf pass.

### Fixed

- **«Озёра» — корневая причина** (client_godot/main.gd): the defensive
  cell-size clamp was written `maxf(50.0, sub_km)` in
  `_build_patch_mesh`/`_build_neighbor_rocks` — 50 KILOMETRES per cell
  (the intended 50-metre form `maxf(0.05, sub_km)` lives in
  `_heights_bilinear`). The lod payload's sub_km is 1.42 km, so every
  streamed neighbour mesh stretched to 96x50 km = 4800 km across and
  draped a gentle blanket plane over the honest centre patch; the centre
  hid under it, depressions read as flat lakes. Present since streaming
  was born (c66bfd3). Evidence chain: payload healthy (5.44 km span,
  20.6% pits), the flat plane survives hiding the centre mesh AND killing
  the sky -> streamed geometry. After the clamp: von_lakes_oblique shows
  rolling shaded relief, von_diag_noterrain shows honest lod neighbours.
- **Сводка: закрытие без «промотки»** — render_tick froze while the
  summary was open while snapshots kept retargeting _tick_to; on close
  the clock raced the whole missed span in one snapshot interval. Now
  the render clock keeps gliding while the summary is open (3D still not
  drawn), so closing simply continues the animation; the sim untouched.
- **Сводка: шкала времени** — the meta row now carries the menu's
  `x<multiplier> · <honest лет/с>` (refreshed ~1 Hz with measurements).

### Performance

- `mapgen.region_patch` full-res 578 ms -> 96 ms (x6): every Pike crater
  stamp (planet list + fine tiers) now cuts only its bounding box
  instead of full-grid 384x384 temporaries; heights serialization
  vectorized. Payloads verified BIT-IDENTICAL against before-fixtures
  (8 payloads, 8.5 MB JSON). Viewer-only, sim untouched, golden digest
  unchanged. The 578 ms stall hit the gateway on every section
  open/re-centre; lod patch 14 -> 8 ms.

## [Unreleased] — "lakes" fix: honest fine-crater population + unified concavity hillshade (owner 2026-12-08b, base 4c89c4c)

Owner report: at zoomed-out 3D-surface views the terrain renders as flat
"lakes" — depressions flatten into featureless planes. Screenshot forensics
(von_lakes_*/von_diag_* harness runs) found the full causal chain, none of
it was LOD cheating:

1. The section's relief carried ~65% of its energy in 34-68 km swells;
   the residual roughness at ~2 km scale was ±20-30 m — flat.
2. The sim's crater population starts at D=25 km (the 136 km sim grid
   cannot hold smaller impacts) and is sparse — a 136 km section usually
   contains ZERO bowls.
3. The baked hillshade differed between the centre patch (2.2/1.6) and the
   LOD ring (old weak 1.4/1.1), and no shading cue marked concave floors:
   bowls/valleys read exactly like plains.
4. Probe diagnostics (von_diag_probe) PROVED vertex colors + the material
   work; the flatness was the data and the shade formula, not the renderer.

### Added

- `mapgen.region_patch`: per-section fine-crater population, power-law
  honest (pdf ~ D^-3, same Pike bowl+rim geometry as the sim's own list):
  tier 1 — D 1.5-24 km, N ~ 24-44 per 136 km cell; tier 2 (full-res only,
  lod patches skip it) — D 0.7-1.5 km, N ~ 120-180, the regolith
  pockmark texture. Own rng stream `region:finecrat` (invariant I-3),
  rim-tapered so streamed patches still tile. Viewer-grade truth: the sim
  grid (rovers, trafficability) is untouched — same class as the detail
  noise.
- `_PATCH_OCTAVES` rebalance (owner 2026-12-08b): energy shifted into the
  2-17 km waves (~55% vs ~26%); the single roughness-driven amplitude is
  unchanged, height-range tests stay green, golden slice bit-identical
  (04c0e8f6...).

### Changed

- `main.gd`: ONE hillshade formula for the whole world (centre + LOD ring):
  2.2/1.6 with concavity shading — floors of bowls darken (window 8 cells
  ~2.8 km, WIDER than a typical bowl: the old 2-cell window sat inside the
  bowl and computed zero), convex rims highlight (+1.2), clamp 0.24..1.45.
- Evidence harness `client_godot/lakes.gd/lakes.tscn`: staged screenshot
  runs (descent aerial 3 km, settled ceiling 700 m, grazing 441 m eye —
  the owner's real zoomed-out view, dist capped by 700/sin(pitch)),
  diagnostics: mesh color range print, grain off, triplanar off, sky off,
  terrain hidden, and a black->white vertex-color probe plane.
- `instructions.md`: §56 NIGHT PROTOCOL (owner directive: night runs must
  ask questions first, plan, work in 15-30 min portions, commit+bundle
  every portion, keep a reports/night-<date>.md journal, never break the
  golden slice, stop-crane on owner-needed decisions) and §57 PRE-TASK
  PROTOCOL (before EVERY task: fetch/ff-only to origin/main, bundle
  relative to the last owner commit, only then work).

## [Unreleased] — 3D presentation fixes (owner 2026-12-08b) + fleet ceiling removed (base 7091ddc)

Owner directive on 7091ddc: continue per instructions, and fix the 3D
surface-view defect list: rovers teleport instead of driving, the whole
surface reads as black dots (shadows in every dip), the ore rocks look like
game drops («ископаемые — это не дроп как в играх»), the day/night cycle
keeps strobing above the freeze threshold, the overload warning fires
~never, and the summary text/menu mix in the top strip. Owner decisions
(§55 of instructions.md): the population ceiling is removed ENTIRELY
(`MAX_SHIPS = None`), rocks stay by terrain code, NO ore markers/tint in
the 3D section (ore lives on the survey chart), normal map OFF (option B),
smooth rover driving with wheel roll only for visible machines, day/night
pin above 1.4 days/s (≈×100), summary polish at the agent's discretion.

### Added

- Server hop telemetry (smooth driving, I-1-safe): `UnitView.move_from/
  move_to/move_progress/move_delay_total` (additive fields; the bot state
  already exposed path/path_pos/move_delay, so no new truth leaks).
  `Unit.move_delay_total` is stamped at every hop start (stepwise
  `_start_move`/`_tick_action` continuation + scheduler
  `_catch_up_move_step`), pickled with a pre-telemetry default.
  `tests/test_move_telemetry.py` — 6 tests: idle/riding/arrival/
  monotonicity/determinism/old-pickle fallback.
- `main.gd` `_animate_surface_units()`: per-frame interpolation along the
  hop between snapshot ticks on the shared render clock, hull heading
  along the hop, wheel roll by ground covered (capped 2.5 rad/frame —
  beyond that it is strobe, same reasoning as the day/night pin). Hidden
  machines skip all per-frame work (owner: not visible → no animation).

### Changed

- Fleet ceiling: `MAX_SHIPS: int | None = None` (was 24) — closes
  EVO-CHECK decision #1; the clamp mechanism stays (tests pin it via
  `monkeypatch`, capture_scenarios pins per-scenario fleet caps);
  `test_fleet_unlimited_by_default` pins the new default.
- Rocks: terrain-code scatter only, neutral grey — the ore-marker branch
  and the deposit tint on centre/neighbour terrain are gone; `ore_mmi` →
  `rock_mmi`; neighbour patches get the same code-based slope rocks
  instead of ore-only ones; the client no longer stores deposit colors
  (they live on the server-rendered chart).

### Fixed

- Day/night gate: `_surface_anim_on()` multiplied by 1440/TICKS_PER_YEAR
  (= yps/365, the INVERSE of days/s) — the pin could not close below
  ~511 y/s, i.e. never; now yps × 365 (1.4 days/s ≈ ×100 at 20 tps,
  owner rule 2026-12-05 restored).
- Overload warning ~never fired: the client ignored the server's
  `overloaded` flag, the day/night branch won the HUD priority fight and
  the sun-pin branch stomped the text later in the same snapshot; now the
  server flag is the primary detector, the warning has top priority, the
  measure window is 4 s (long gaps happen exactly when the PC struggles).
- Summary top strip: the year/meta text sits on its own line under the
  header (was squeezed inline), «ЮНИТ · СОБЫТИЯ» → «КАРТОЧКА ЮНИТА», the
  ⛽ tofu glyphs replaced with text (hud + summary).
- verify.gd gate test updated to the corrected rate semantics (forces the
  measured rate instead of relying on gateway speed) and the boulder check
  re-pointed at `rock_mmi`.

### Verified

- pytest: 357 green (350 + 6 move-telemetry + 1 unlimited-default).
- Golden slice digest: re-run after the ceiling change (see commit message
  for the digest value; the golden scenarios never hit the old cap unless
  re-baselined there).
- Client harness: verify.tscn headless (RESULTS N passed, 0 failed),
  shot.gd evidence before/after (evo_baseline/ in download).

## [Unreleased] — Evolution check (1233 sim-years) + spec 17.4 inheritance tests + I-1 genome-aliasing fix (2026-12-08)

Continuation per the owner's "продолжай по плану и проверь эволюцию"
(`4ec1500` base). The evolution verdict: ALIVE and healthy inside the home
system (engine swap to fusion, −24…−37 % dry-mass optimization, behavioral
trait drift, 92.3 % reproduction success, 0 bot errors), but the fleet
enters STASIS by y≈650–1233 — the population ceiling (MAX_SHIPS=24, owner
directive 2026-12-03) plus depleted home-system mining cells freeze births,
mining and burns; with burn-driven mortality (PHYS-7) nobody dies while
nobody flies. Three owner decisions are queued in the report (population
ceiling, interstellar cruise calibration, the intergenerational trait
injection spec).

### Added

- `scripts/evo_metrics.py` — the standing §16.2/§16.3 evolution-metrics
  instrument: reads a saved evo_headless state pickle and prints survival,
  reproduction, selection/diversity (fitness by generation, trait stdev,
  engine mix, dry-mass spread), exploration (transit ETAs) and the honest
  economy ledger. Registry-sourced numbers only; ruff clean.
- `tests/test_inheritance.py` — 9 tests for spec §17.4: exact genome
  transfer at spawn, mutation bounds for EVERY mutable field (stages/
  rovers/cluster/dry/fuel/hold/traits + the tech gate on engine tiers),
  no mutation of the parent genome, per-seed determinism, clamp_to_tech
  demotion, and the no-photocopy exploration guarantee.
- `reports/EVO-CHECK-2026-12-08.md` — the full owner report: verdict,
  §16.2/§16.3 metric tables, the stasis finding, owner decision queue.

### Fixed

- I-1 firewall hole found by the new tests: `Genome.clamp_to_tech`
  returned `self` on the pass-through branch, aliasing the MUTABLE traits
  dict between the caller's genome, the ship and the bot (spawn_ship hands
  `genome=ship.genome` to the bot constructor) — a bot writing into its
  own genome object silently rewrote the sim's truth. Now clamp always
  returns a fresh instance with a fresh traits dict, a `Genome.copy()`
  seam was added, and spawn_ship hands the bot its own copy. Values are
  bit-identical (golden slice 04c0e8f6… reproduced); behavior unchanged.

### Verified

- Evolution run: 4 chunks, 1233 sim-years, bot_errors empty, 92.3 %
  reproduction success, gen2 = 14/20 fusion drives, dry mass 160→101–123 t,
  trait stdev up to 0.079 within gen2, interstellar ETAs 10.6–20.4 kyr
  (honest cruise physics), stasis from y≈650 (population ceiling + depleted
  cells).
- Full §53 loop: pytest 350 green (341 + 9 inheritance), ruff touched files
  clean with the 31-error baseline unchanged, evo headless 4 chunks OK,
  gateway e2e OK.

## [Unreleased] — PHASE 3 complete: P3-T3 reproduction + P3-T4 panels + P3-T5 fleet (2026-12-08)

Continuation per the owner's "продолжай и выполняй следующие задачи по плану"
(`bf40b9d` base, session resumed after an interruption). The three remaining
PHASE 3 move-don't-rewrite extractions landed in one enlarged portion (the
owner's ×3 directive), each behind the SimState facade with bit-identical
behavior; the monolith decomposition of `reports/architecture_conclusion.md`
§PHASE 3 is now COMPLETE: `universe/sim.py` is down from 3338 lines (audit
baseline) to 2192 lines, and every extracted subsystem lives in its own
module with the golden-slice gate.

### Added

- `scripts/golden_slice.py` — the deterministic golden-slice harness for the
  PHASE 3 acceptance gate: three fixed-seed universes (fallback + analytic
  30-sol warp strides + a lineage/build_child/evolution slice), one sha256
  digest over the full fleet views, surface truth_fingerprints and drained
  events. Double-run determinism verified on the pre-move tree
  (04c0e8f6…), and the SAME digest reproduced after every extraction below.
- `vnp_sim/universe/reproduction.py` (P3-T3, move-don't-rewrite, 297 lines,
  830a3f5): spawn_ship (EVO-V1 genome→vehicle, PHYS-10 cluster clamp, PHYS-11
  bench-seeded module hours, the births registry recorded BEFORE
  SHIP_SPAWNED), spawn_bot_ship, lineage_view (I-8-safe genealogy) and
  apply_design (the I-1 inheritance firewall) moved verbatim into a
  ReproductionMixin. START_FUEL_KG + SHIP_COLORS moved with spawn (their only
  consumer); sim.py re-imports START_FUEL_KG (DroneFlight default + tests
  read it from sim); MAX_SHIPS stays patchable in sim.py and ENGINES stays
  the historical roster copy — both read through the late module binding.
- `vnp_sim/universe/panels.py` (P3-T4, move-don't-rewrite, 63e76de): the
  PHYS stage 8 accrual policy (_age_ship_panels) moved verbatim into a
  PanelsMixin — LANDED/ORBITING pay 1/a² by their planet's radius, TRANSIT
  pays the 1-AU rate (class-C, documented), the dose is paid by sim time.
  Ship fields panel_dose/panel_health stay on the vehicle schema; units/
  unit.py keeps the BOL→EOL curve (sim re-exports panel_health_of_dose for
  the historical test import surface).
- `vnp_sim/universe/fleet.py` (P3-T5, move-don't-rewrite, 615 lines,
  5a6e0f0): the ship lifecycle moved verbatim into a FleetMixin — deploy/
  recall (PHYS-10 honest powered descent + Meshchersky ascent, DRONE-F rover
  hardware ledger, pilot-chosen ore load), jettison (2026-12-03 cargo-lock
  fix), _announce_module_failures/_leak_kg/_charge_leak (PHYS-12 failure
  emission + seal-leak ledger), _refit_cost_kg/_tank_seal_kit_kg/refit_drive
  (PHYS-7 per-module overhaul + PHYS-11 bench fire, bus wear never resets),
  _check_fleet_mortality (terminal bus death, PLAN 4.8), _bench_new_drive
  (deterministic registry-stream verdict, I-3), _arrive (orbit insertion).

### Changed

- `universe/sim.py` 2992 → 2192 lines (was 3338 before PHASE 3): the four
  subsystem mixins (Economy, Reproduction, Panels, Fleet) + the orbits
  module now carry the domain logic; SimState keeps the public API, the
  gateway surface and PROTOCOL_VERSION untouched. The moved globals stay
  reachable from sim.py or live where their consumers are; the namespace
  seams (_sim.rover_unit_id, _sim._engine_module_kg, _sim._tank_kg_per_prop,
  _sim.MAX_SHIPS, _sim.ENGINES, _sim.Ship) are documented in each module's
  docstring. sim.py's own import list lost only the names whose sole
  consumers moved.

### Verified

- Golden slice: 04c0e8f6… bit-identical pre/post for EACH of the three
  extractions (fallback + analytic modes, fleet views, surface
  fingerprints, event digests).
- Full §53 loop: pytest 341 green; ruff touched files clean, baseline
  unchanged (vnp_sim 21 + tests 10 = the documented 31, +66 in scripts/,
  same as before this session); evo headless gen=3 tech=3 (builds 20
  SHIP_BUILT, deaths 0, bot_errors empty); gateway e2e OK.

## [Unreleased] — P2-T3 closed (owner-gated ANALYTIC_WARP flip + 10-year window) + P3-T2 economy extraction (2026-12-08)

Continuation per the owner's "продолжай по плану, я подтверждаю" (`bf40b9d`
base). The confirmation fired the acceptance trigger pinned in spec P2-T3 and
in STAGE-PHASE2-BENCH §4: the flip is done as the owner-gated separate
commit, the extended benchmark window documents the long-horizon divergence
classes, and PHASE 3 proceeds with the second move-don't-rewrite extraction.

### Changed

- `ANALYTIC_WARP` default `False → True` (f0e271f, the owner-gated separate
  commit): the analytic resource catch-up is now the DEFAULT warp path —
  class-C #4 (warp freeze) is lifted by default. The byte-identical frozen
  fallback survives behind `ANALYTIC_WARP=False`; the WARP_SURFACE_* handles
  stay the budget source in both modes. The si.py warp-freeze register entry
  is reworded (the fallback is now the non-default path); tests re-pinned:
  a new default-is-analytic test, the fallback tests (warp-mining golden,
  scheduler fallback stride) set the flag explicitly.

### Added

- 10-year benchmark window (STAGE-PHASE2-BENCH §4c, the §6.7 protocol §4
  step runnable in the sandbox; the 100-year run stays on the owner's
  machine, `python scripts/bench_time_modes.py 100`): mode A 849.8 s wall
  (6185 ticks/s), mode B 0.9 s (933× faster). Divergence classes match the
  3-year report: the mass ledger closes on both sides (−3.9e-8 / 2e-9),
  surfaces ride sim time in BOTH modes (surface_tick = 5,256,000 — the
  class-C #4 signature is gone at the 10-year horizon), per-unit resource
  equivalence holds (B's single rover 100.5 kWh ≈ A's ~101.6 kWh per unit);
  the fleet-size divergence (A 8 ships / 2 generations vs B 1/1) is the
  documented duty-limit class — B/A mining 10.2 %, inside the same 5–20 %
  band pinned by the 30-day golden test.
- `vnp_sim/universe/economy.py` (P3-T2, move-don't-rewrite, 568 lines,
  fef4a52): the honest fleet-side economy ledger moved VERBATIM into an
  EconomyMixin that SimState inherits — _take_stored, _recover_wreck_mass,
  _fabricate_rover + maintain_rovers (the rover fab/maintenance loop incl.
  the 2026-12-08 refusal-leak fix), refine_propellant + refine (onboard ISRU
  1:1), load_depot, build_child (EVO-V1 replication + birth guarantee +
  PHYS-11 bench + PHYS-12 tank seal), _fail (the spec 9.2 rejection
  taxonomy). sim.py 3498 → 2992 lines; the historical import surface is
  unchanged. The only seams are three count-checked namespace reads through
  the late module binding at economy.py's bottom (_sim.MAX_SHIPS,
  _sim.SHIP_ISRU_KG_PER_TICK, _sim.rover_unit_id) — those globals stay in
  sim.py because staying code uses them too and runtime patching must keep
  working (capture_scenarios.py patches simmod.MAX_SHIPS); heavy engineering
  imports remain lazy exactly where they were.

### Verified

- Bit-identity pre/post extraction: sha256 fingerprints of a 2×1M-tick
  scenario (analytic warp + explicit fallback; direct calls into every moved
  method recorded in the payload) are identical (dcc3f287… / e24b6533…).
- Full §53 loop: pytest 341 green (341 = 340 + the flipped-default test),
  ruff at the 31-error baseline, evo headless gen=3 tech=3 (the fleet now
  evolves ON the flipped analytic default), gateway e2e OK.

## [Unreleased] — PHASE 2 complete (P2-T3 golden + P2-T4 adaptive step) + PHASE 3 started (P3-T1 orbits) (2026-12-08)

Continuation per the owner's "продолжай по плану" (`e651980` base). PHASE 2 is
now functionally complete: the §6.7 golden tolerance test pins the mode-A↔B
divergence classes, and the adaptive timestep (§6.5) wires the Event Scheduler
into the warp walk. PHASE 3 opens with the move-don't-rewrite orbit extraction.
ANALYTIC_WARP default stays False until the owner's benchmark acceptance (ТЗ
P2-T3: the flip is a separate owner-gated commit).

### Added

- `tests/test_bench_tolerances.py` (P2-T3) — the golden tolerance test of the
  §6.7 comparison on a 30-day window (mode A ~8 s, both runs deterministic
  double-checked): identity points exact (clocks, fleet mass/wear, alive
  units, wrecks, surface tick), mass ledger closed on BOTH sides, resource
  equivalence bands (energy ≤2 %, panel dose ≤5 %, deposits ≤0.5 %, power
  wear 0), and the WARP_SURFACE_BUDGET duty-limit pinned as a band (analytic
  mining 5–20 % of stepwise, stored > 0, drill wear ≤) — a silent drop to 0,
  a phantom death or an accrual drift now fails CI.
- `adaptive_step()` in `core/scheduler.py` (P2-T4, §6.5) — the pure step
  planner: one jump = min(next scheduled event, characteristic process times,
  numeric stability limit, target), lands exactly ON every horizon (a
  discontinuity is never crossed — the step before a boundary shrinks
  automatically), stale horizons ignored, min-step floor guarantees progress.
- Scheduler-driven warp walk in `_step_fast` (P2-T4) — every transit launch
  (2 ship sites + drone launches) registers a physically-fixed
  (cancellable=False) arrival in `SimState.scheduler`; the ANALYTIC_WARP=True
  path plans each jump with `adaptive_step` from the scheduler horizon and
  releases arrivals via `advance_to`, with a §6.6 belt assertion that every
  released arrival is actually resolved (scheduler and the historical scan
  are two independent sources of the same truth — disagreement fails loud).
  The fallback path keeps the historical scan and is byte-identical; the
  3-year benchmark re-run after the wiring reproduced the STAGE-PHASE2-BENCH
  report numbers exactly (energy −0.76 %, mined −86.18 %, ledger 2e-9/0.0) —
  the scheduler ride is jump-identical.
- `vnp_sim/universe/orbits.py` (P3-T1) — first PHASE 3 extraction
  (move-don't-rewrite, ~200 lines): star_mu, planet_mass_kg,
  low_orbit_speed_ms, surface_gravity_ms2, hohmann, mean_motion_rad_s, the
  pure ephemerides (planet_angle, planet_pos_au), the O(1) closed-form
  transfer-window solver (window_wait_ticks), and the transfer profile math
  (fuel_for_dv, hop_duration_s, speed_at) moved VERBATIM from sim.py with
  their celestial constants (G_MS2/SOLAR_MASS_KG/AU_M/ORBIT_ALT_M — now
  single-homed); sim.py re-imports every name so the historical import
  surface (`from vnp_sim.universe.sim import hohmann`) is unchanged;
  SimState methods became thin delegates. Bit-identity proven by the 30-day
  mode-B double run (snapshot equal pre/post move).

### Fixed

- 2 pre-existing RUF003 baseline comments in sim.py (cyrillic "ТЗ" in a code
  comment → "spec 20") — ruff on the touched files now fully clean.

## [Unreleased] — PHASE 1 complete (contract+SI) + PHASE 2 P2-T1/P2-T2/P2-T3-first (2026-12-08)

Owner approved the PHASE 1–3 specs (ТЗ, `03b2c67`) and ordered a 3x work
portion. Delivered in one reply, per-task commits: the whole PHASE 1 (P1-T1…T4),
P2-T1 (Event Scheduler), P2-T2 (analytic warp catch-up incl. the analytic walk
and the honest-ledger fix it exposed), and the first P2-T3 benchmark evidence
(3-year window; the 100-year acceptance run stays with the owner).

### Added

- `vnp_sim/core/si.py` (P1-T1) — single home of the sim-time constants
  (TICKS_PER_YEAR derived, TICK_SECONDS/SOL_TICKS/YEAR_DAYS/DECIDE_EVERY_TICKS)
  + CLASS_C_REGISTER pinning all six audit §3 simplifications; consumers
  rewired (catalog re-exports, world/state imports core.si — the
  world→universe edge is gone, my_bot imports instead of a drifting literal,
  sim.py takes DECIDE_EVERY_TICKS from si); single-definition test enforces
  `rg 525600 == core/si.py`.
- `vnp_sim/core/contract.py` (P1-T2) — the boundary contract: frozen slots
  dataclasses SurfaceLease / TimeCommand / SurfaceReport, pure data (no rng,
  no clocks, no vnp_sim imports — AST-tested).
- `SimState.get_surface(planet_id, lease=None)` (P1-T3) — the lease seam:
  validates the lease against the derived stream seed and registers it in
  `SimState.leases`; lease=None is bit-identical (goldens: same truth
  fingerprint as an independent same-seed build; mismatches raise and never
  register).
- `tests/test_layer_contracts.py` (P1-T4) — TRANSITIONAL burned down to `{}`;
  the guard tightened to "must stay empty forever" (a new leak is an owner
  decision per §38).
- `vnp_sim/core/scheduler.py` (P2-T1) — deterministic Event Scheduler per
  §6.3: SimEventRecord (full field list), release order = (t_min, priority,
  seq), lazy-tombstone cancel/reschedule keeping FIFO seq, causality guard
  (no scheduling into the past), kind+"*" handler rules, EventBusBridge
  publishing released records as corpus SimEvents with the exact t_min;
  no wall clock (I-5 scan test).
- `WorldState.catch_up(n_ticks, end_tick)` (P2-T2) — the analytic warp
  catch-up lifting class-C #4 behind `ANALYTIC_WARP=False` (default until the
  benchmark acceptance): mining op chains through the shared stepwise helpers
  and the same "mining" rng stream in chronological boundary order (I-3),
  exact flux-prefix panel doses, per-SOL-ALIGNED energy/thermal integration
  (charge and drain do not commute across nights — found by the benchmark),
  analytic walk along committed paths (no rng, exact, with brownout gates),
  exact-tick stamped events (depletion/completion/failure/arrival/death),
  death at the boundary tick (I-2), mass ledger closed.
- `_step_fast` analytic branch (P2-T2) — complement catch-up before every
  window + tail to the exact stride end; surface.tick == sim.tick when True;
  the fallback path stays bit-identical (golden fingerprint pins the freeze
  signature); complement events enter the corpus chronologically
  (`_emit_payload_chronological`).
- `scripts/bench_time_modes.py` + `reports/STAGE-PHASE2-BENCH.md` (P2-T3
  first evidence, §6.7) — mode A vs mode B on identical conditions: 3-year
  window, energy −0.76%, ledger closed in both, rover alive in both, 558x
  wall speedup; production throughput −86% is the documented
  WARP_SURFACE_BUDGET duty limit (brain consults happen only in windows),
  not an accrual error; the 100-year acceptance run protocol documented for
  the owner.

### Fixed

- Honest-ledger bug (pre-existing, exposed by the analytic warp): the
  replicator bay drew the planet depot BEFORE the wreck-recovery check, so a
  refused fabrication vanished the drawn depot mass off the books (export
  never booked). Now nothing is drawn until every source is KNOWN sufficient;
  regression test added (mode-independent).
- Phantom starvation in the analytic complement: one charge-then-drain block
  over a multi-sol interval booked the day income against the whole
  interval's heater bill (pack 120→15 where stepwise never starves; power
  wear from nothing). Fixed by sol-aligned segment integration.

## [Unreleased] — PHASE 1–3 detailed specs (§48) + layer import-direction CI gate (2026-12-08)

Owner approved the §39/§47 conclusion and pushed `c20ca4e`; per §48 the detailed
specifications for PHASE 1–3 come next. Sandbox rollback recovery: the recycled
sandbox reverted the working tree to the 942b92e snapshot; recovered by the §51
item-4 protocol (the whole chain was already on GitHub — fast-forward, zero loss);
first live exercise of the recovery rule. Code fact-check grounded the specs:
`SimState.get_surface` (sim.py:1093) is the surface-attach seam; TICKS_PER_YEAR=525600
is duplicated as a literal in units/my_bot.py:50; K-constants live correctly in
propulsion.py:387–427 (no sim.py duplication found — audit debt #7 narrowed);
analytic precedent already in code (panel dose, sim.py:1088).

### Added

- `reports/phase_plan_1_3.md` — §48 task #6 detailed specs (files/interfaces/
  algorithms/formulas/tests/acceptance/dependencies per task): PHASE 1 (P1-T1
  core/si.py time-constant registry burning the TICKS_PER_YEAR duplication incl.
  the my_bot literal; P1-T2 contract types core/contract.py; P1-T3 get_surface
  lease seam, bit-identical behavior; P1-T4 TRANSITIONAL burn-down), PHASE 2
  (P2-T1 Event Scheduler per §6.3; P2-T2 analytic warp catch-up removing class-C
  #4 behind ANALYTIC_WARP=False default; P2-T3 §6.7 mode benchmark; P2-T4 adaptive
  timestep §6.5), PHASE 3 (sim.py 3338-line decomposition into
  orbits/economy/reproduction/panels/fleet, move-don't-rewrite behind the SimState
  facade). STATUS: awaiting owner approval before implementation starts (§48).
- `tests/test_layer_contracts.py` — the approved conclusion §3 rules as CI:
  domain import matrix (core/world/universe/gateway/units/engineering/lineage/
  protocol/config), gateway single front door (I-1), TRANSITIONAL table with task
  references (world/state.py→universe.catalog TICKS_PER_YEAR → P1-T1). Green on
  today's graph — freezes it; any new leak fails CI.

### Fixed

- `reports/architecture_conclusion.md` §3 rule 2 clarified against the code
  (dated): core hosts the surface episode engine — SimEngine composes world by
  design; the enforced rule is: core must not import
  universe/gateway/lineage/protocol/units/engineering.

## [Unreleased] — instructions v1.2 bundle-protocol fix + §39 architecture conclusion (2026-12-08)

Continuation of the 2026-12-08 directive. Owner report: `fatal: couldn't find remote
ref main` when applying the previous bundle — it was created as `<BASE>..HEAD` and
carried no named branch ref. Sandbox recovery: the local repo had not been fetched
since 325b65a and lacked the audit chain entirely; the chain (`747aed2` instructions
v1.1 + `5103da9` PHASE 0 audit) was recovered from the previously delivered bundle
(`git fetch <bundle> HEAD:refs/heads/recovered-audit`) and fast-forwarded on top of
origin/main `165dc12` (PHYS 7–12 included). Original commit SHAs preserved.

### Added

- `reports/architecture_conclusion.md` — the §39/§47 control-point document:
  surface↔universe contract formalized (SurfaceLease / TimeCommand / SurfaceReport
  + 5 import-direction rules to be enforced by a test), A/B/C comparison across
  7 criteria (complexity, risk, compatibility, performance, testability, migration
  cost, extensibility), PHASE 1–3 transition sketch (B: contract + SI registry →
  C: Event Scheduler + analytical warp catch-up → sim.py decomposition), owner
  approval checklist. STATUS: awaiting owner approval — no core refactoring starts
  before it (§47).

### Fixed

- `instructions.md` v1.2 §51: bundles are created as `<BASE_SHA>..main` and MUST
  carry the named `main` branch — a `..HEAD` bundle carries only `HEAD` and breaks
  the owner's apply command; `git bundle list-heads` must show `refs/heads/main`;
  owner-side recipe fixed to the exact `git pull --ff-only ../von.bundle main`;
  added the missing-BASE_SHA note and the recovery-from-bundle protocol (§51 item 4).

## [Unreleased] — docs: instructions v1.1 reconciliation + PHASE 0 audit (2026-12-08)

Owner directive: study the new instructions.md (commit 165dc12), verify it against
the repo, fix inaccuracies, add the working-environment/delivery protocol, then
start implementing it. Owner decisions 2026-12-08: instructions.md > PLAN.md
(PLAN §2 owner decisions and §10 invariants stay in force); minimal single-report
audit; core direction B (two domain levels + contracts) migrating to C in PHASE 2;
PHYS stages continue in parallel with the audit; ONE git bundle at the end of
EVERY agent reply (bundle-only, never zip/patch); work in parts.

### Added

- `instructions.md` v1.1: document hierarchy (§3.7: instructions > PLAN, I-1…I-11
  referenced); §39 rewritten from "two duplicate cores" to the verified fact (two
  domain levels per owner decision #16: `universe/sim.py` is the live gateway core,
  `core/engine.py`+`world/` is the P0–P1 surface episode stack); §43 minimal audit
  scope + PHYS-in-parallel; §44 updated for the already-built honest clock
  (PHYS-11) and reframed to the remaining delta (event-driven mode B);
  new PART XXV: git bundle protocol (fetch+rebase on the last GitHub commit,
  bundle per reply relative to BASE_SHA, verify+list-heads, apply recipe),
  sandbox constraints (120 s command timeouts — no repo-wide rg/find, sandbox
  recycling between messages, no display — Godot validated via e2e/headless/code,
  context limits), standard verification loop (pytest 256 / ruff / evo_headless /
  e2e_gateway_check), incremental work rule.
- `reports/architecture_audit.md` — PHASE 0 minimal consolidated audit: subsystem
  status table (18 rows: implemented/partial/missing), dependency map, class-C
  physics register, tech debt (universe/sim.py 3337-line monolith, EventBus != Event
  Scheduler, zoo/ and LLM provider missing, VKL not started), doc-vs-code
  discrepancies found and their fixes.

### Fixed

- instructions.md v1.0 §4 listed `zoo/` as an existing landmark — marked planned
  (ADR-003); gateway added to the landmarks; PLAN.md described as the working plan.

## [Unreleased] — PHYS-12: local component failures (§15) — per-module drive + tank leak (2026-12-07)

Owner directive: «продолжай улучшение физики по плану». Spec §15: «Отказ
должен затрагивать конкретный компонент и иметь последствия для всей системы»
(the fuel-valve example — not an abstract reliability stat). Report:
`reports/STAGE-FAILURES-PHYS12.md`.

### Added — the drive is a cluster of individual modules (§15)

- `Ship.module_s` — a per-module thrust-hours ledger. Every burn banks its
  real duration `t = dv·m₀/F` into every ALIVE module (they fire together);
  a module past `ENGINE_FAIL_FRACTION × rated` (1.5×) is DEAD: it stops
  firing, the cluster thrust and ue drop (ue = mean over the ALIVE modules),
  the survivors bank LONGER burns for the same dv, and the liftoff margin
  (`too_heavy_to_lift`) shrinks. The craft is grounded only when the LAST
  module dies. `ENGINE_MODULE_FAILED` fires once per dying module with
  `alive_left`/`thrust_kn` after the loss.
- `engine_s`/`engine_hours` telemetry = the most-worn module's ledger
  (derived, never stale); for the seed's 1-module craft the numbers are
  bit-identical to the previous single-counter semantics.

### Added — leaking tank seal (§15 утечка, §16 герметичность)

- The bench's seal check (§16's own example) now runs at every birth:
  `bench_tank_defect_p` (base 6%, same novelty×tier scaling, blind-bench
  doubling). A found leak carries a measured share of the priced burn that
  seeps past the closure (`TANK_LEAK_FRAC_MIN..MAX = 1..5%`): every burn —
  Hohmann departure, landing, ascent — pays priced + surcharge; the seeped
  mass produces no thrust, vents overboard, and is tracked in `leaked_kg`
  so the mass books close (`Δfuel = priced + leaked`). Menus/quotes carry
  the surcharge (`reachable_targets`, `landing_fuel_kg`, `ascent_fuel_kg`).
  Leaks are OPERATING-stress events (same class-C principle as bus_wear): a
  coasting probe does not leak.
- `SHIP_BUILT` telemetry: `bench_tank_defect`, `bench_leak_frac`; `SHIP_DEPARTED`/
  `LANDING_BURN`/`ASCENT_BURN`: `leaked_kg`.

### Changed — overhaul touches only what is due (§10.4/§16)

- `refit` replaces exactly the modules at/past the SERVICE limit (1.0×
  rated — the planned-overhaul threshold behind the bot's §16 policy) or
  dead, at THEIR per-module mass (`ENGINE_MODULE_KG × count × build loss`),
  and reseals a leaking tank (seal kit = 10% of the hoop-stress shell ×
  build loss). Healthy modules keep their hours. The replacement batch
  passes the bench acceptance fire (propellant from own tank; the bench
  samples ONE unit of the batch). Refusals: `drive_serviceable` only when
  nothing is due — the proactive (≥1.0×) refit now works on BOTH sides of
  the firewall (previously the sim refused it below 1.5× while the bot
  offered it — a broken decision loop, fixed).
- Bot: refit decision/validator include `tank_leak_pct > 0`, a dead module,
  and the proactive hours rule; ship info carries `modules_ok`,
  `modules_mounted`, `tank_leak_pct`, `leaked_kg`.
- Viewer tech passport (summary card): «Модули привода: N из M стреляют»,
  a leak warning line, and a thrust-drop warning for a lamed cluster.

### Tests

- New `tests/test_module_failures.py` (15): dead module stops firing (thrust
  halves, ue = alive-mean), survivors bank longer burns, event emitted once,
  last-module grounding, refit replaces only due modules at per-module
  price, proactive refit at 1.0×, reseal pricing/behaviour, bench finds a
  measured leak (deterministic), surcharge charged and booked, landing
  reserve covers the leak, menu prices carry the surcharge, birth bench
  feeds the child's tank condition, spawn seeds the sampled module only.
- Suite: **256 green** (241 + 15). Ruff at baseline on the touched files.

## [Unreleased] — PHYS-11: bench acceptance tests + honest clock + viewer UI/3D fixes (2026-12-07)

Owner messages 2026-12-07: сводка перекрывает счётчик годов; «сделать честные
n лет за секунду, а если не получается — честно сообщить, что у ПК не хватает
мощности и показать реальную скорость»; чёрные точки и квадратные тени на 3D-
поверхности; «продолжай улучшение физики по плану». Report:
`reports/STAGE-UI-TIME-3D-PHYS11.md`.

### Added — bench acceptance tests (PHYS stage 11, spec §16)

- A freshly printed drive stack (child build AND drive refit) passes a bench
  acceptance fire BEFORE service: `propulsion.bench_acceptance` burns
  `BENCH_BURN_S = 8 s` of rated cluster thrust, propellant = F/ue·t real mass
  from the builder's spare tank (child) or own tank (refit), booked in
  `SHIP_BUILT`/`ENGINE_REFIT` telemetry (`bench_burn_kg`, `bench_complete`,
  `bench_defect`, `bench_hours`).
- The pass is NOT guaranteed (spec): defect odds come from measurable causes
  (`bench_defect_p`: +6%/mutated hardware field, halved per tech tier above
  the seed baseline, capped 0.9; an incomplete bench doubles the odds). A
  defect seeds the new module's engine-hours ledger (25–85% of rated life) —
  measured AT THE BENCH, never invented mid-flight; stage 3 degradation and
  stage 7 hard-failure accounting apply on top unchanged.
- The controller sees honest telemetry (`engine_hours`/`engine_rated_hours`
  in the bot observation) and decides (§16): the pilot now refits proactively
  at ≥1.0× rated hours (before the 1.5× hard failure) when hold stock
  affords it, otherwise flies degraded (ue −8% at saturation) — environment
  prices every hop anyway.
- `spawn_ship(..., engine_s=...)` seeds the ledger; the seed probes (built by
  the launching civilisation) enter service unbenched, as before.

### Fixed — honest clock (owner: «честные n лет за секунду»)

- The gateway paced `sleep(1/tps) AFTER the step`: every step's compute time
  became permanent drift (a 30 ms step at 20 tps ran the clock at ~80% of the
  promised rate). Now the beat is deadline-based (`next_beat += 1/tps`,
  resync on lag, no debt banking): the requested years-per-second is actually
  delivered whenever the PC can.
- When it cannot, the gateway MEASURES: `real_tps` (steps per wall second,
  1 s window) and `overloaded` (real < 0.90×requested) go into every snapshot
  and `/api/health`.
- The viewer measures independently (tick deltas between snapshots, both
  space and surface packets feed the same estimator) and shows the HONEST
  rate next to the slider (`×N · X лет/с`); all animation gates
  (day/night strobe 1.4 d/s, orbit freeze 3.8 y/s) now key off the measured
  rate. Overload shows «⚠ ПК не тянет: реально X лет/с (запрошено Y)».

### Fixed — viewer UI and 3D surface

- Summary menu: its CanvasLayer was BELOW the HUD (6 vs 10) — the year
  counter, speed slider and info/fleet panels drew over the full-screen
  summary and mixed with its header. Summary is now layer 20 AND hides the
  HUD while open (restored on close, respecting the collapse state).
- Black dots on the surface: the regolith-pit speckle was single-texel
  (256-px tile ≈ 33 m → 13 cm dots) with NO mipmaps — it aliased into black
  sparkle everywhere. Pits are now rarer and softer (×0.90 vs ×0.74), the
  normal-map dip is 3× shallower, normal_scale 1.7→1.25, and the albedo tile
  generates mipmaps.
- Square midday «cloud» shadows: terrain self-shadowing with a 4000 m shadow
  range (≈1 m texels = acne blocks). Terrain meshes (center, far ring,
  neighbours) no longer cast shadows (baked hillshade keeps the relief);
  object shadows stay, range 900 m (≈22 cm texels), bias tuned.
- Optimisation: the terrain material (200k+ noise samples + Sobel normal
  tile) was rebuilt for EVERY streamed patch — now built once and cached.

## [Unreleased] — PHYS-10: inherited mission-driven stacks, honest ship ascent/landing, 3D surface overhaul (2026-12-07)

Owner decisions: «А. Кластеры» + «Б. Отстрел баков» (редизайн стека),
«Расчёт под билет» (мозг стройки), «Гарантия при рождении», 3D — все четыре
аспекта; ремарка: «нужна честная физика с реалистичными двигателями… проверь,
что ещё нечестного, и исправь». Report: `reports/STAGE-LAUNCH-PHYS10.md`.

### Added — engine clusters (the TWR becomes a heritable design variable)

- `Genome.engines` (1..3): cluster thrust = family × modules; modules are
  printed at FIXED per-family mass (`p-engine-i` components — the old
  "scaled with the bus" made a heavier engine with the SAME thrust), the
  hull budget referees (2 pulse modules need dry ≥ ~143 t, 3 need ≥ ~183 t).
- The seed probe is now a two-module 160 t stack: with one module the honest
  liftoff T = 0.55–0.84 on catalog worlds (PHYS9 report) — the fleet would
  never leave the ground.
- Design channel: `apply_design`/design_limits accept `engines`; telemetry
  (`ShipView`, bot observation) carries the cluster size and honest thrust.

### Added — the mother designs the child FOR THE FLIGHT GOAL

- `_child_target_star` mirrors the fleet's own star assignment, so the
  mother knows the child's mission BEFORE printing it. The blueprint sizes
  STAGES (max for pioneers), the CLUSTER (TWR ≥ 1.3 at the birth world,
  wallet-clamped — modules that do not fit the dry target do not exist) and
  the TANK (mission ticket + landing at the target + one ascent there).
- Family LADDER: a family whose ticket cannot fit any tank (fusion: cruise
  120 km/s ⇒ 240 km/s ticket) steps down to one that converges — the owner's
  «комбинирует ступени и двигатели в рамках возможного» as a rule.
- Birth guarantee (`build_child`): the child's own honest land+ascend tickets
  at its birth world must exist and be fuelable from the endowment+top-up —
  otherwise the print is refused (`too_heavy_to_lift` / `child_stranded`),
  ore and slot returned; the bot responds by maturing fuel.
- Intel now carries per-planet surface gravity and v_orb (public world facts
  for design); design_limits expose the cluster bounds and closure constants.

### Fixed — honesty audit (ship ascent + landing + fuel line)

- SHIP ascent is the honest Meshchersky launch now (`surface_burn_ticket`,
  fixed point on the real cluster thrust and stack) — the 1.3× constant that
  masked unlaunchable stacks is retired (option Г not needed: clusters fix T).
- Landing is honest on BOTH craft classes: the old 1.0×v_orb was the T→∞
  ideal (optimistic — Apollo LM paid ~1.16×); `landing_dv_ms` (K = 0.25,
  class-B anchor, cap 2.0×) prices `deploy`, the target landing reserve
  (`land_ok` in the hop menus) and the drone hop plan (joint fixed point —
  ascent, landing and pool close on each other at rel 1e-9).
- The FUEL LINE tops a surface tank only to T = 1.15 on its own stack
  (`safe_fill_cap_kg`) — a real vehicle is fueled to its liftoff margin.
- `my_bot._child_build_cost` no longer under-quotes the blueprint (the old
  `min(genome, design)` let a fat cluster design deadlock the mothers: full
  holds, every build vetoed, decide=None — diagnosed at y≈2222 and fixed by
  wallet-clamped sizing + the family ladder).

### Improved — 3D surface (owner: «отображение всё ещё ужасно»)

- Terrain material: two-octave albedo tile with regolith pits (±18%) and a
  PROCEDURAL NORMAL MAP from the same height field (tileable Sobel) — the
  micro relief finally catches the sun; world-anchored triplanar ~33 m.
- Light: sun 0.06→1.45 following the flux (warm at dusk), ambient 0.40→0.30 —
  relief contrast comes from light, not flat fill; nights stay readable.
- Baked hillshade contrast raised (2.2/1.6, range 0.30..1.45).
- Boulders on rocky slopes and hills too (neutral grey, sparser), ore
  outcrops as before; honest cell-centre snap.
- mapgen detail octaves shifted toward the mid-scale (8–34 km waves — what
  the section camera actually sees); total amplitude unchanged (test pin).

### Tests

- 236 green; pins updated to the honest tickets (surface burns, interstellar
  ranges, TWR-limited fills, cluster budgets); validator regression test now
  prices the real blueprint; mapgen pins untouched by the octave reshuffle.

## [Unreleased] — SURF-3D + SUMMARY + PHYS-8: honest terrain frame, summary menu, panel ageing (2026-12-06)

Owner report: «при открытии поверхности в три де все еще много багов и
лагов: камера проваливается в текстуры, ровер проваливается под землю;
сделай меню вместо 3D — кто куда летит, генеалогическое древо дронов;
при открытии меню визуализация останавливается».

### Fixed — the terrain vertex frame (the root cause of «провалов»)

- The sim samples `heights[i][j]` at CELL CENTRES (`mapgen`: east =
  `(i+0.5-n/2)*sub`, north = `(n/2-j-0.5)*sub`), and every honest consumer
  (bilinear placement of machines, the pad, the camera) already used that
  convention. The meshes did NOT: they drew `heights[i]` half a subcell WEST
  and ran the rows the WRONG WAY round the north axis — the drawn surface
  was a mirrored, half-shifted copy of the data, so machines stood metres
  away from the ground you SEE. `_build_region` and `_build_patch_mesh` now
  place interior vertices at the honest cell centres (with a boundary ring
  ON the patch edge for the LOD seams), the normals and the triangulation
  handedness are fixed for the corrected frame, and the boulder scatter
  (centre + neighbour) sits on the same honest grid.
- Camera protection now works over ANY streamed patch: a unified
  `_ground_height_m(x, z)` answers for the centre payload, the streamed
  neighbour LOD payloads, or the best clamped fallback. The eye clamp
  (`_update_cam_transform`), the soft 700 m ceiling AND the pivot floor
  (`_apply_camera_ceiling` — the pivot also eases UP out of a buried spot)
  all use it. The old clamp only knew the centre patch, so flying over a
  neighbour let the eye sink into that neighbour's hills.
- Гибрид (owner choice): the centre (near-LOD) patch now carries a real
  trimesh collider (`StaticBody3D` + `create_trimesh_shape`) — the visible
  ground is also a physical surface; neighbour LOD patches stay visual
  (machines snap analytically to the same data the meshes draw).

### Added — the summary menu (render-only pause)

- New HUD button «Сводка» opens a full-screen menu that REPLACES the 3D
  view: flight summary (every probe: state, route, ETA, fuel, hold, panel
  health), the genealogical tree of ALL units ever built (dead ones greyed
  with cause+year), a per-unit card (tech passport / route / family /
  biography from the live event log) and a scrolling event feed.
- Owner choice «только рендер»: the sim keeps ticking in the gateway; the
  menu hides every 3D root (GPU stops drawing the scene) and refreshes from
  live `lineage_info` at ~1 Hz. Closing restores the view of the same mode,
  and the picture continues along the timeline that never stopped.
- New protocol: `view_lineage` command -> `lineage_info` (full family tree
  + live telemetry, `SimState.lineage_view()`), and every sim event now
  rides to clients as a small `sim_event` packet (tail-capped at 24 per
  publish so a huge warp stride cannot flood the socket).

### Added — PHYS stage 8: photovoltaic ageing (spec §14)

- Panels age by TIME UNDER FLUX: dose += flux·dt in «1-AU years» (the same
  inverse-square law the solar charge obeys); the output follows a
  saturating BOL->EOL curve `1 - 0.45·(1-exp(-dose/60))` — an EOL panel
  floors at 55% output, never dies of age alone.
- Surfaces charge with the aged output (per-unit `panel_health`), the ship
  p-smelter refines slower (`SHIP_ISRU_KG_PER_TICK × health`), ship dose
  accrues analytically per stride (warp-honest; transit pays the 1-AU
  rate — documented class-C), telemetry exposes `panel_health` in the unit
  and ship views and in the lineage passport.

### Fixed — the streaming freezes («лаги»)

- A re-anchor used to FREE and rebuild every neighbour mesh in ONE frame.
  Surviving nodes are kept now (the mesh is patch-local, so only the grid
  offset is corrected; the stale curvature bake costs tens of metres at the
  far ring edge — documented class-C), the old centre is rebuilt immediately
  (no hole under the flight path), and everything else drains through a
  progressive build queue: at most ONE patch mesh per frame.

Tests: pytest 221 green (10 new: lineage registry ×5, panel ageing ×5);
`verify.tscn` must be re-run on the owner machine (Godot not available in
this sandbox): headless `--path client_godot res://verify.tscn`.

## [Unreleased] — LAUNCH-PHYS9: honest Meshchersky ascent + drone drop tanks (2026-12-07)

Roadmap portion (этап 3 remainder, spec §7/§8/§11.2; foundation:
`docs/REVIEW-launch_vehicle.md`). Report: `reports/STAGE-LAUNCH-PHYS9.md`.

### Added — PHYS stage 9: drop tanks / отстрел баков (spec §7)

- A rover may carry up to 2 jettisonable propellant modules (`spawn
  {drop_tanks}` / `spawn_drone(planet, drop_tanks)`): each adds 12 t of
  tank capacity (24 -> 48 t pool at two). The shell is the honest
  hoop-stress sizing of the same vessel class as the core tank
  (Ti-6Al-4V, 2 MPa) — 634.3 kg per module; shells ride in the craft's
  bookable dry mass through spawn/export/import (no mass out of nothing).
- The flight burns the modules FIRST (feed order: tank 1, tank 2, core);
  an EMPTIED module sheds its shell at craft velocity the moment it runs
  dry — the shed carries no momentum and never enters the rocket equation
  (the same sequential rule as the ships' staged model, PHYS stage 4). A
  module the ticket does not empty stays aboard with its leftover.
- Per-burn fuel shares are the exact telescoped chain ACROSS shed
  boundaries (a phase may cross a shed and continue on the lighter stack);
  they keep pricing the burn heat soak (§13).
- Capability, not discount: a FULL bay could not honestly cross Sol p1->p2
  on the 24 t core tank; with two modules the loaded hop flies (39.4 t
  ticket out of a 48 t pool, both shells shed en route). Range is now a
  function of the design, and the shells honestly ride the ascent.
- Ledger: the origin exports the full body (shells aboard); the arrival
  books the lighter craft; the difference = shed shells = orbital debris
  (the same books treatment as jettison). `DRONE_DEPARTED`/`DRONE_ARRIVED`
  carry `drop_tanks` and `shells_shed_kg`; the surface `UnitView` carries
  `drop_tanks` and `body_mass_kg` for the viewer.
- Protocol: the `spawn` command accepts `drop_tanks` (clamped 0..2 by the
  gateway). The bot does not order modules yet (my_bot policy adaptation is
  the follow-up; the mechanics are tested and available to the researcher
  console).

### Changed — honest ascent for DRONE launches (Meshchersky, spec §8/§11.2)

- The drone ascent used to pay a blind `1.3 x v_orb`. It is now priced by
  `propulsion.ascent_dv_ms`: gravity losses integrated over the REAL burn
  time (t = dv*m0/F, constant-start convention) with the mean-sine-of-pitch
  factor K calibrated on real launch families (K ~ 0.2, Saturn V anchor),
  a hover-blend below TWR 1, and honest refusals: `too_heavy_to_lift` when
  no pitch program of this class can climb (K(T) >= T) or the program-class
  cap (3x orbital) is exceeded.
- A 6 t rover on the 3 MN pulse drive has TWR 7-25 on the working worlds,
  so the honest tax is ~1-2% — the 1.3x constant was overcharging light
  craft by design. Tickets dropped accordingly (unloaded p1->p2: 21.0 t ->
  12.9 t); hop plans are fixed-point priced (pool -> ignition stack ->
  ascent dv -> pool) to float precision, so menus stay stable with an
  empty tank and the plan closes on its own stack exactly (audit test at
  rel=1e-9).
- SHIP ascents deliberately stay on the documented class-C constant: the
  570 t seed stack has TWR 0.55-0.84 on the working worlds, so an honest
  ship ascent needs a stack/thrust redesign first — an owner-facing
  decision with options tabled in `reports/STAGE-LAUNCH-PHYS9.md`.

Tests: pytest 236 green (11 new in `tests/test_honest_launch.py`: ascent
limits/monotonicity/refusal, the walk's textbook collapse, shed rules and
the exact phase chain, the loaded-hop capability, the ledger across a
tanked flight, spawn books, the honest refusal path; 2 tests pinned to the
old constant re-derived for the honest model). ruff over the touched files
is clean (3 pre-existing baseline notes remain elsewhere). Headless
evolution sanity (seed 42, 689 y): fleet 24/24, gen 2, tech 3, 21 builds,
49 landings, zero deaths, zero bot errors — no deadlocks on honest prices.

## [Unreleased] — ASTRO-7b: rate-based animation gates, volumetric stars, clean chart (2026-12-05 evening)

Owner report: «анимация для всего, кроме межзвёздных перелётов — off выше
3.8 лет/с, сутки — выше 1.4 дней/с; звёзды плоские; при открытии карты
анархия: слои смешиваются, квадратные тени, провалы под карту».

- Animation gates are RATE-based now (1.4 days/s / 3.8 years/s at any
  gateway tps, not hardcoded x100/x100k). Above 3.8 years/s a frozen
  animation clock holds planets, trails, intra-system ships and drones;
  interstellar flights keep riding their path on the live clock.
- Night starlight fill pointed FROM BELOW the terrain (rotation.x = -1.0):
  top faces got nothing (pitch-black owner screenshot) and the shadow map
  projected blocky squares. Night light now comes from above (-0.35 rad),
  ambient 0.60; `_update_sky_flux` no longer overrides the presentation
  pin with the strobing real flux.
- Stars are volumetric: an emissive unshaded sphere inside the glow sprite,
  in the galaxy view AND the system view (planets were already spheres).
- The chart is a clipped viewport between the HUD panels (opaque backing,
  fit-to-view initial zoom, clamped pan, clicks outside the viewport
  ignored): no layers mixing, no texture under panels, no holes.

Tests: `verify.tscn` 33/0.

## [Unreleased] — ASTRO-7: streaming re-centre, honest rover speed, Hohmann arc (2026-12-05)

Owner report: «новые участки так и не подгружаются; с заходом солнца всё
белеет; роверы проезжают полпланеты за несколько дней — проверь размерности;
`_build_far_ring` errors; почему корабли летают по прямой?».

- **Streaming** (`client_godot/main.gd`, `vnp_sim/world/mapgen.py`): one
  section per mining cell (`patch_km = cell_km`), automatic re-centre when
  the camera target crosses half a cell, old centre kept as a neighbour,
  camera keeps its world position; meshes now have an outer vertex ring ON
  the patch boundary (the old half-subcell gap showed dark sky bands);
  neighbour LOD meshes get the same baked hillshade; the far ring is drawn
  only without neighbours (fixes the `array_len == 0` mesh error); lost
  `region_info` watchdog.
- **Day/night sky**: `_update_sky_flux()` follows the sim's sun flux (dark
  blue night, orange dusk, day palette), dark sky ground half, sun glow
  30° -> 1.5°, no white wash at sunset.
- **Rover dimensions**: `MOVE_DELAY_TICKS` are pathfinding weights only;
  `move_delay_ticks(distance_km, terrain)` uses real speeds 5/3/1.5/4 km/h.
  A 136 km plains cell is 27 h, not 3 min (the old 300-3600 km/h was the
  dimension error). Deposits raised to 1.5-3 t/cell to keep the economy
  alive; HUD shows the real speed. Bot `refine`/`load_depot` now pass
  `_validate` (the missing branch made the old "stuck with a full hold"
  fix dead code).
- **Trajectory**: intra-system ships and drones ride the Hohmann ellipse
  (`_transfer_arc_pos`), not a straight chord; interstellar brachistochrone
  stays a straight line.
- Tests: 203 passed; `verify.tscn` 33/0; e2e OK. Base capture: 24 ships,
  18 interstellar transits launched by y≈1826.

## [Unreleased] — true-scale planetary chart + local 3D sections (2026-12-04b)

Owner directives: «карта должна быть как настоящая... несколько тысяч километров
в радиусе», «моделировать все сразу не нужно — при клике показывается небольшой
3D-участок, а сама карта — просто плоскость», «дроны ничего не добывают — где-то
баг», «навигация по карте не работает — вместо карты месиво», «проводи тесты
всевозможные перед тем, как отдавать проект в бандл».

### Added — world/render split: the chart is flat truth, the section is local

- **`vnp_sim/world/mapgen.py`**: the planet map is now a REAL-SCALE flat chart
  of the whole surface, rendered by the sim (client only displays, I-8).
  Web-Mercator square 2048x2048 px (~5.5-23 km/px for catalog radii) shipped as
  a base64 PNG inside `world_info` (~1.5 MB, stdlib-zlib encoder, Up-filtered
  scanlines — no new dependencies). Everything it shows is the world's own
  truth re-rendered at pixel scale: sim heights bilinearly upsampled + one
  finer noise octave + the planet's OWN crater population drawn per-pixel,
  hypsometric coloring (continuous height ramp per landscape), slope-darkened
  escarpments, polar ice bands, soft mare dimming, soft ore-province tints,
  analytic hillshade. Crater list refactored out of the grid applier
  (`terrain.generate_craters` + `terrain.apply_craters(craters, ...)`): the
  same list renders onto the grid, the chart and the 3D section — no rng draws
  in any renderer (invariant I-3), world version 4 (`p4-planet-realmap`).
- **`view_region {cx, cy}` -> `region_info`**: the small true-scale 3D section
  ("небольшой 3д участок") on a chart click — 6x6 mining cells subdivided 16x
  (96x96 true-aspect subcells, ~2.8-11 km each, heights in km at 1:1 vertical
  scale), detail noise amplitude driven by the sim's own roughness channel,
  per-subcell terrain codes, deposits with live abundance. Own rng streams per
  (seed, planet, cell); the truth fingerprint is untouched by any rendering
  (tested). The rover state machine stays on the mining grid (class-C, spec
  11.3) — the section is presentation, not a second simulation.
- **Client**: the chart panel is click-transparent (the old STOP filters ate
  every mouse event — "навигация не работает"), pan/zoom/click work on the
  chart, a click selects the section and `view_region` opens the 3D patch
  (96x96 boxes, true aspect, rovers/wrecks/ore slabs stand on its terrain,
  units outside it are not drawn). ESC: section -> chart -> space.
  Protocol version 3; world_info no longer ships the 256x128 grid JSON.

### Fixed — "дроны ничего не добывают"

- **Warp sub-step windows could kill every rover**: a window up to 6000 ticks
  could land a waiting pack inside one long dark stretch (~0.023 kWh/tick ->
  more than a whole battery) — rovers died of energy_starvation at warp and
  the fleet mined nothing. Surface sub-steps are now window-capped at 720
  ticks (< half a sol) and spread evenly across the stride with a bounded
  budget (WARP_SURFACE_WINDOW / _BUDGET / _DUTY / _BUDGET_MAX): mining stays
  alive at any multiplier, small strides run at full speed, huge strides hold
  a 1-in-64 sampling duty (documented class-C artifact). A 1M-tick warp run
  now takes ~1.8 s wall with hundreds of mining ops and zero rover deaths.
- **A LANDED probe never replaced a dead rover** (deploy runs from orbit
  only): after one rover loss the depot froze forever. New
  `SimState.maintain_rovers()` rebuilds a lost rover on the spot through the
  same honest ledger as deploy (spare off the hull budget, else hold stock at
  component sum x loss — never out of nothing), polled at every bot round.
- Duplicate `_start_repair` / `_tick_repair` / `_complete_repair` definitions
  in WorldState (three copies; Python silently used the last) — deduplicated.

### Tests

- `tests/test_mapgen.py` (12): chart determinism, PNG validity/size, seam
  continuity across the antimeridian (filter-decoded), geographic scale,
  crater splat determinism, patch determinism/true-scale/sim-consistency/
  wrap/terrain codes, truth-fingerprint invariance under rendering.
- `tests/test_warp_mining.py` (3): sub-sol window bound, 800k-tick warp run
  with mining and no starvation deaths, on-the-spot rover replacement with a
  balanced mass ledger.
- `tests/test_gateway.py`: world_info carries the chart (proj/PNG size),
  view_region returns the 96x96 section; `scripts/e2e_gateway_check.py` the
  same against a live gateway (websockets client frame limit raised to 32 MB).
- Full suite: 188 tests green; demo determinism (same seed -> same event sha)
  verified; client `verify.gd` extended to 14 checks (chart decode, map
  navigation flow, click-transparent panel) — all pass headless against a
  live gateway under Godot 4.7.2.

## [Unreleased] — owner session 2026-12-04c: exit the chart, no grey button,
## the section is a landscape, rovers are machines

Owner directives: «не могу выйти обратно в просмотр звёздной системы», «кнопка
открыть участок серая», «такое ощущение, что вся поверхность плоская — проверь
это», «при выборе участка должна открываться не маленькая площадка, а большая
площадь, горизонт и небо соответствующего атмосфере цвета», «роверы должны быть
реалистичными».

### Fixed — client regressions

- **ESC left the chart was dead code**: the `planet_map` branch of
  `_unhandled_input` returned for EVERY event, so the ESC chain below never
  ran. ESC on the chart now sends `view_planet: null` (back to the system
  view); a visible «← В систему» button does the same (discoverable exit).
- **«Открыть участок» stayed grey after the first section**: the button was
  disabled by «Загрузка участка...» and re-enabled only in `_switch_mode`.
  Re-enabled in `_select_region_at` and in `_on_world_info` (a world_info can
  arrive with the mode already `planet_map` on client join — no switch runs
  after it, so the pre-selected landing-site button was unreachable).
- **The section camera snapped back into the sky**: `_set_camera(..., false)`
  did not cancel a pending animated move, so the system-view fit animation
  kept lerping and overwrote the section framing next frame — the eye ended
  up inside a hill seeing the sky's ground half. The direct set now kills the
  pending animation; per-mode clip planes (space 5 km, section 500 km far)
  replace the single 2e6 m far plane.
- **Rovers/площадка stood at the nearest-vertex height**: on slopes the true
  bilinear surface differs from the vertex sample by metres to tens of metres
  — machines sank into crater-rim hills. Units, wrecks and the base pad now
  take `_patch_height_bilinear_at()` at their exact spot; the camera's
  ground-clearance clamp uses the same sampler.
- **Night read as a broken black screen**: at 60x one sol lasts ~1.2 real
  seconds, so the owner crosses nights constantly; the starlight fill was
  raised (sun 1.1, ambient 0.85) to keep the relief readable.
- **Grain texture silently missing**: `triplanar` is a Godot 3 property name
  (4.x: `uv1_triplanar`); and NoiseTexture2D is async-generated (a blank
  white sheet in headless runs) — replaced with a synchronous CPU-baked
  ImageTexture.

### Added — the section is a landscape, rovers are machines

- **Sky + horizon per landscape** (`_apply_env`): procedural sky (top/horizon
  colors per hot/icy/rocky), horizon haze (fog tuned for 160 km), ambient
  tied to the day phase; the space view keeps its dark void.
- **Aerial framing**: the section opens 12 km above the clicked cell (wheel
  zoom 4 m .. 400 km), the whole landscape reads below with the horizon and
  the atmosphere sky above — no black background anywhere.
- **Realistic ~2 m rover**: six wheels on rocker bars, warm-white chassis,
  solar panel, camera mast with lens pair, high-gain dish, state beacon —
  only the beacon carries the state color. Far distance: a screen-constant
  diamond marker + label (scaled with the zoom, hidden on close-up).
- **`PATCH_N` 256 -> 384** (~417 m subcells): the close-up ground stops
  reading as smooth bilinear sheets; `tests/test_gateway.py` and
  `scripts/e2e_gateway_check.py` pin PATCH_N/PATCH_KM via the module
  constants, not literals.
- **Evidence harness**: `shot.gd` (xvfb screenshots: space / live chart /
  section / rover close-up) waits for the chart texture, retries the planet
  double-click when clustered planets swallow it, pins noon for night-side
  planets, parks its demo machine on the true surface east of the pad;
  `verify.gd` leaves the shared gateway resumed at 60x for the next harness.

### Tests — 190 green, 22 client checks, all reproducible

- `pytest tests/` — **190 passed** (mapgen/patch/warp-mining/gateway/e2e).
- `verify.tscn` headless vs the live gateway — **22 checks, 0 failed**,
  7 consecutive clean runs (chart decode, map flow incl. the exit-button and
  ESC regressions, sky/fog/ArrayMesh/rover-model look, ESC chain).
- `scripts/e2e_gateway_check.py` — «E2E OK» against the live gateway
  (resume-first, freeze-first ship pick — the bot pilots race the old flow).
- Demo determinism: same seed -> same `events_sha256`
  (`834fc423...` unchanged — client/mapgen presentation does not perturb sim
  truth).
- Warp mining still green: 1M ticks, 386 MINING_COMPLETED, 0 deaths.

## [Unreleased] — whole-sphere planets, honest tonnage economy (2026-12-04)

Owner directives: «не нужно масштабировать месторождения, нужно масштабировать
карту» (whole planet surface in Mercator, realistic), «зонды фон Неймана >=100 т
сухой массы, честная цена репликации», «симуляция должна быть максимально
реалистичной». Spec 2.3 (W(x,y,z) = h, T, P, g, R, C).

### Added — whole-sphere planetary surfaces (spec 2.3)

- **Equirectangular 256x128 sphere grid** replaces the 64x64 square patch:
  longitude wraps across the antimeridian, poles clamp. 3D value noise
  sampled on the unit sphere (no seam, no pole pinch), heights in physical
  kilometres with gravity-scaled relief (Everest 8.8 km at 1 g -> ~23 km at
  Mars g, capped), mare provinces (top-28% basalt mask, metal ore prefers
  them), power-law crater population with bowl+rim profiles (simple craters
  depth/diameter ~1:5, complex shallower above a gravity-dependent
  transition), regional roughness channel from local relief + crater rims.
- **Per-planet physics from the catalog**: seeded density (3300-5500 kg/m^3),
  gravity g = (4/3) pi G rho R (2.35-9.55 m/s^2 on the current catalog),
  geological age (crater density), landscape class from equilibrium
  temperature (hot / rocky / icy; ice fields on cold worlds, polar caps on
  Mars-class ones). Terrain classes now include TERRAIN_ICE (passable, slow).
- **Client**: planet click opens the WHOLE-PLANET Mercator map first (square
  web Mercator, one pixel per cell, linear upscale, realistic palette by
  landscape + height shading + mare darkening + ice); a map click selects the
  region, "Открыть участок" opens the surface view centered there; ESC walks
  surface -> planet map -> space. world_info carries width/height/planet
  physics/mare.
- Deposits: per-cell abundance unchanged (owner directive); field COUNT
  scales with map area (an honest x8 ore per planet), metal fields prefer
  mare basalt (72%).

### Changed — honest mass economy consequences

- **Seed genome is a designed 2-stage stack** (ТЗ §7: the controller chooses
  the stage count): a single-stage 120 t probe cannot buy ascent + an
  interstellar ticket + landing on one 450 t tank (27 + 418 + ~20 = 465 t >
  450 t, Tsiolkovsky, nuclear-pulse ue 40 km/s). Two stages: 270 t total.
- **`recall` takes an optional `hold_kg`** (the pilot's planned ore load):
  a pioneer loads no balast and buys a much cheaper ticket; a builder loads
  exactly the child's ore price. The old unconditional fill-to-cap made
  every ascent heavier and every ticket bigger than the plan.
- **Rover exhaustion telemetry**: the ship's own rover reports
  `deposits_known` / `exploring` (its BELIEF, not world truth); the pilot
  leaves a planet whose rover has nothing left to mine.
- Warp surface budget raised to 200k surface ticks per kyr-scale stride
  (the honest ~600 t-per-cycle economy needs surface work to keep pace).

### Fixed

- G0 brain: hauls a meaningful load home when the local blob is exhausted
  (15% bay) instead of wandering with cargo; unloads any cargo at the base;
  exploration rings are fractions of the planet grid, not a hardcoded 64x64.
- Mine op time scales with the extracted mass (drill rate, not per-cell
  ritual): a 170 kg cell is eaten proportionally faster than a 6 t bite.
- `MIN_USABLE_ABUNDANCE` 250 -> 50 kg: a decision threshold of the agent,
  not physics (a 50 kg cell is worth one drill op).
- Bot stall/stay clocks are poll-based again (sim-tick clocks break under
  warp coarsening); the honest leave signal is the rover's telemetry.

### Known result — galaxy conquest NOT achieved under honest mass

`reports/GALAXY_CONQUEST.md` iteration 3: 0 of 10 stars in 9,100 years. Sol
holds ~1.6 kt of extractable ore; one star cycle costs ~600 t; the current
my_bot spends it on 4 children (the old economy's "free copies" habit) and
depot races, leaving every tank too dry for a ticket. The physics allows the
capture (270 t of 450); the strategy must evolve ("ticket before copies",
serialized depots) -- the research question of RESEARCH.md H3/H4.

## [Unreleased] — fleet limit 24, honest staged fuel spend, jettison (2026-12-03, portion 4)

Owner directive: «лимит флота нужно увеличить, пробуй еще раз, фикси баги,
продолжай улучшать физику». Roadmap: docs/PHYSICS_ROADMAP.md §3c.

### Fixed — the three root causes of the failed galaxy conquest

- **Fleet limit 12 → 24** (`MAX_SHIPS`/`FLEET_LIMIT`): 12 slots dead-locked
  reproduction (immortal ships fill them by year ~30; builds stop; no second
  wave).
- **Star assignment rewritten** (`my_bot._assign_role`): every child of any
  depth is a pioneer with target `birth_idx % N`; for depth-1 children the
  index is `(root_idx + k − 1)` — independent of build order and of the
  root-count estimate that used to drift (3 catalog stars had no probe at
  all). Grandchildren born at a colonized star are the SECOND WAVE aimed at
  other stars; duplicates are redundancy.
- **Cargo lock fixed with a `jettison` action** (sim + bot): a pioneer with a
  full hold and a full fleet used to deadlock forever. The vented mass leaves
  the books honestly (no depot teleport; the mining/lifting cost stays paid).
  New refusal `nothing_to_jettison`.

### Fixed — fictitious physics in the staged Δv model (PHYS stage 4)

- `staged_delta_v_kms` credited Δv for DROPPED INERT MASS (it folded the
  shedded structure into the burn's mass ratio). Jettison leaves at ship
  velocity: no momentum. New sequential model: burn first (Tsiolkovsky on the
  current stack), shed after; n=1 reduces to the textbook equation exactly.
- Hops and the bot's target menu now CHARGE by the staged inverse
  (`staged_fuel_for_dv`): a 5-stage 533 kg probe pays ~594 kg for the
  60 km/s interstellar ticket instead of 1856 kg — staging is load-bearing,
  not cosmetic. Landing/ascent burns stay on the textbook (conservative).
- Tests: `staged_fuel_inverse_matches_textbook_for_one_stage`,
  `staged_ship_pays_less_for_the_same_interstellar_hop`,
  `jettison_vents_hold_honestly`, `star_assignment_covers_every_catalog_star`.

### Result — GALAXY CAPTURED at year 60,274 (all 10 catalog stars)

Long headless run (seed 42, 3 roots, chunked runner
`scripts/galaxy_conquest_chunk.py` with pickled state): the colonization wave
departs Sol within ~1 kyr on 594-kg staged tickets, fusion unlocks
(tech_level 3) and settles the far stars, the last probe reaches Barnard at
y60,274 — 139 kyr before the 200 kyr ceiling. Full report:
[reports/GALAXY_CONQUEST.md](reports/GALAXY_CONQUEST.md).

- Zero `not_enough_fuel` refusals across the whole run (was 19,034) after
  the follow-up bot fix: the bot's action validator demanded
  `price × margin + EPS` on TOP of the environment's menu verdict, so a
  probe holding 700.4 kg against a 699.7 kg ticket proposed the flight every
  poll and vetoed it itself forever. The menu verdict is now trusted (the
  sim still re-validates; a refusal would come back as honest feedback).

## [Unreleased] — galaxy conquest check: capture of the 10-star neighborhood is impossible under current rules (2026-12-03)

Owner directive: run the fleet until it captures the whole multi-star system
— or prove it impossible and say why. Script: `scripts/galaxy_conquest_check.py`,
report: [reports/GALAXY_CONQUEST.md](reports/GALAXY_CONQUEST.md).

**Result: 2/10 stars in ~117 kyr (sol + Barnard, arrived year 59,909). NOT
CAPTURED.** Root causes (all empirical, seed 42):

- star-assignment gaps: only depth-1 children become pioneers; the
  `s_birth − r_est − 1` heuristic duplicates stars (Sirius ×2) and skips
  3–4 of 9 (Lalande, Ross 128, Procyon — nobody's target, deterministically);
- fleet limit 12 with immortal ships = no builds after year ~30, no second
  wave (grandchildren are always `local`), so the skipped stars can never be
  reached — and the Barnard colonizer cannot reproduce (global limit is full
  of Sol ships);
- the Sol fuel commons: pioneers need dry×3.48×margin ≈ 2200–3800 kg; 11
  ships share 4 planetary depots and every recall drains them; after 117 kyr
  the pioneers hold 159–1530 kg (19,034 `not_enough_fuel` refusals); only the
  leanest design (575.7 kg dry) ever launched; cargo lock (fleet full, no
  jettison action) permanently heavies the pioneers;
- the calendar: nuclear-pulse cruise 30 km/s = 10,000 yr/ly (43.7–119 kyr per
  flight); fusion never unlocked (`tech_level=2`).

Not causes: flight physics (the Sol→Barnard flight is exact Tsiolkovsky),
rover economy (zero cold deaths, repairs flowing), the unreachable flood
(1,672 one-shot learning refusals per 117 kyr vs ~400k before the fix).

## [Unreleased] — rover economy follow-ups + PHYS stage 5/6 portion (2026-12-03)

Owner directive: fix the two known follow-ups (rovers dying of cold power
wear; the rover brain spamming `unreachable`), then continue the physics
instruction (`улучшение физики.md`). Roadmap: docs/PHYSICS_ROADMAP.md.

### Fixed — the `unreachable` flood (126,725 → 1,662 refusals over the same 6M-tick soak; the rest is honest one-shot learning)

- **Interplanetary arrivals no longer teleport onto foreign terrain**:
  `import_unit` kept the unit's (x, y) FROM THE PREVIOUS PLANET. An arrival
  could come down on a cliff tile of the new surface — an impassable graph
  node — and the stranded rover then proposed `ReturnHome` EVERY TICK
  forever (~400k `unreachable` refusals per long run, one rover at ~91k per
  stride). Arrivals now land at the designated landing zone (the same
  safe-site selection ships use; the landing burn puts the craft down there).
- **A proven-unreachable home is blocked, not re-proposed**: the brain
  latches `home_blocked` on the one-shot feedback and waits on the survival
  reserve (the world still decides whether the reserve lasts — honest
  physics for a genuinely stranded rover).
- **The blacklist follows the actual proposal**: feedback processing
  blacklists the last-proposed move target, so a failed `ReturnHome` no
  longer blacklists a stale deposit cell (and vice versa); a 3-poll cooldown
  keeps a cluster of dead targets from failing one-per-tick in a burst.

### Added — PHYS stage 5 portion: bus thermal control (§3.7/§13)

- Bus heaters (§3.7): while the pack holds the survival reserve
  (`HEATER_ENERGY_FLOOR_KWH`), the heaters keep the bus above the
  cold-stress threshold for `HEATER_KWH_PER_TICK` (~12% of a night's solar
  income); below the reserve they quit and the power part takes the cold
  wear again. Death from cold is an ENERGY outcome, not an automatic timer.
- Latent double-death guarded: a bus that dies of cold at zero charge can no
  longer also die of starvation in the same tick (two wrecks for one body).

### Added — PHYS stage 6 portion: the repair economy (§15/§16)

- New surface action `repair {part}` (world-validated, firewall I-1): at the
  depot only; restores a worn part progressively (0.01 wear/tick) for depot
  stock (2 kg per 1.0 wear, through the export ledger — the fresh material
  becomes part of the body; `BODY_MASS_KG` stays the catalog stub) + shop
  energy (2.5 kWh per 1.0 wear). A failed NON-critical part is restorable —
  a grounded craft gets its drive overhauled instead of being replaced;
  failed critical parts still kill outright (spec 10.3, no resurrection).
  Refusals: `not_at_base` / `bad_part` / `nothing_to_repair` / `no_ore`
  (shares the depot-dry flag with the ISRU plant). `PART_REPAIRED` event
  carries wear/stock/energy totals.
- G0 brain policy: at the depot, any part past 0.25 wear goes to the
  workshop (FAILED parts jump the queue); priority power/compute → engine →
  drill/manipulator → chassis. A chassis-dead rover at the depot now repairs
  instead of waiting forever.

### Tests

- `tests/test_repair_thermal.py` (10 tests): heaters hold the bus through
  cold nights at zero wear and quit on an empty pack; repair restores wear
  and is not free (stock + energy consumed, books still cancel), revives a
  grounded drive, reports `no_ore` on an empty depot; arrivals land at the
  landing zone; a stranded rover stops spamming (≤2 refusals per 300 ticks
  vs ~300 before); the blacklist follows the proposal. Suite at 157 passed,
  ruff clean.
- Live soak (same 30-warp-stride probe as before, 6M ticks, 3-root fleet):
  `component_failure:power` deaths 5 → 0; rover-ticks with power wear > 0.3
  6/15 → 0/176; `unreachable` refusals 126,725 → 1,662.

## [Unreleased] — interstellar probe check (2026-12-03): the fleet now actually leaves Sol

Headless verification demanded by the owner («могут ли зонды перелетать в
другие системы?»): `scripts/interstellar_probe_check.py` — phase A proves the
physics (a fuelling probe flies Sol -> Alpha Centauri, boost-cruise-brake,
~43,700 years, arrival confirmed), phase B lets the bot fleet decide on its
own. Result after the fixes below: probe-02-c1 departed Sol at year 1,331 and
ARRIVED at Barnard's p3 at year 60,556 (stars visited: sol, barnard).

### Fixed — the rover economy was a deadlock chain (each link blocked interstellar expansion)

- **ISRU plant drained the battery to death**: `_tick_refuel` computed the
  affordable conversion from the WHOLE battery, so a fresh rover synthesizing
  fuel at night converted its own last joule and died `energy_starvation`
  with zero output. The plant now draws the battery only down to the same
  25% survival reserve the rover brain uses for going home
  (`REFUEL_RESERVE_KWH`); it stalls at the reserve and resumes at dawn.
- **A dead rover grounded its ship forever**: a corpse on the ship's own
  planet made every `deploy` refuse `no_rover_aboard`, and a corpse found
  away flipped `rover_available=False` permanently. Now a dead rover is
  LOST wherever it lies (wreck keeps the mass, I-2 unchanged) and the bus —
  a self-replicating factory — fabricates a replacement on the next landing
  (same ledger path as the first deploy). A rover IN FLIGHT is never reported
  lost and never duplicated.
- **Stale corpse crashed the replacement's arrival**: `import_unit` raised on
  any same-id entry; a fabricated rover flying to the planet where its
  predecessor died hit the stale corpse. Arrival now replaces a DEAD same-id
  entry (the corpse's mass is already in the wreck); a LIVING duplicate still
  raises.
- **Pioneers demoted for being poor**: `my_bot` downgraded a pioneer to
  `local` whenever the launch planet was not affordable YET
  (`_launch_planet is None`), so nobody ever accumulated the flight fuel; the
  downgrade was also permanent. Demotion now happens only when the flight
  physically cannot fit the tank (`_star_flight_possible`), a downgraded
  pioneer re-promotes when the geometry allows again, and the fuel target is
  priced from the environment hop menu (the bot's own estimate ignored the
  real evolved dry mass — it fell 14 kg short and froze with a full tank).
- The `no_rover` latch clears once the pilot sees its live rover again.

### Known follow-ups (not blockers)

- ~~Rover power parts still fail after weeks of cold-night work~~ — fixed in
  the stage 5/6 portion above (bus heaters + repair economy).
- ~~The rover brain re-learns unreachable deposit cells~~ — fixed above
  (arrivals land at the landing zone; `home_blocked`; proposal-following
  blacklist).

## [Unreleased] — PHYS stage 3: engine resource + burn overheating (pending owner gate)

Portion 2 of the physics instruction (`улучшение физики.md`), after DRONE-F +
the engineering module (portion 1). Roadmap: docs/PHYSICS_ROADMAP.md.

### Added — the engine is a real machine (§6: ресурс работы, потери эффективности)

- `Engine.rated_burn_s`: rated operating time between overhauls per family
  (chemical 10 h, NTP 30 h, nuclear-pulse 50 h, fusion 100 h of cumulative
  thrust). `burn_time_s(dv, F, m0) = dv*m0/F` prices every impulsive burn;
  fresh engines are exact — every pre-existing number holds at zero hours.
- Ships bank burn seconds on every departure/landing/ascent burn
  (`ship.engine_s`, telemetry `engine_hours`/`engine_rated_hours` in the ship
  view and bot observation). Past 50% of the resource the drive loses
  efficiency, linear to −8% at 150% (`ue_degradation_factor`); all fuel
  pricing, the Δv budget and the bot hop menu use the degraded ue, so an old
  probe honestly flies shorter hops on the same tank — selection pressure the
  evolution loop can act on.
- Drones take engine-part wear per hop, priced by the delivered Δv
  (2e-4/km-s; the `engine` part joined the parts catalog). A worn drive pays
  more (effective ue, −10% at wear 1.0); a WORN-OUT drive is grounded: hop
  refused `engine_worn_out`, empty hop menu, `engine_worn` in the rover
  telemetry (the craft still drives, mines and can be rescued by its ship).
- Hop plans now carry the exact per-burn fuel split (ascent/transfer/landing,
  the backward-telescoped chain m1·e^(later dv)·(e^(dv/ue)−1); verified
  against the forward per-burn consumptions in tests).

### Added — burn overheating (§13: lumped-capacity thermal node)

- The bus is one thermal node (`unit.temp_c`, viewer-visible): burns soak
  22.5 kJ per kg of propellant into 210 kJ/K of structure (calibrated: the
  dearest intra-Sol hop spikes ~60 K above ambient; jet power itself is NOT
  modelled — the exhaust carries it away, documented class-C).
- Radiators of the reference assembly (422 W) pull the bus back: per tick on
  the surface (world advance), exact exponential over the coast to the
  cruise-heater floor (−20 C, the coldest component's limit) at arrival.
- While above the tightest component limit (45 C — the battery, pinned to the
  reference assembly by test) the hot soak wears chassis/engine/power faster;
  the departure hot-soak wear is priced exactly from the hours above the
  clamp, so daytime departures of heavy hops are the damaging ones — honest
  coupling between hop cadence, radiator size and craft lifetime.

### Added — engineering module continuation (stage 2: components & compatibility)

- New components: comms antenna (§3.6), star tracker (§3.5), landing heat
  shield (§3.1); the reference drone carries antenna + heat shield (the hull
  frame closes the budget, the pinned 300 kg / 800 kg numbers hold).
- Mission compatibility (§5): declared mission flags in `extra_checks` demand
  their pairings — `landing` → heat shield, `comms` → antenna, `interstellar`
  → star tracker — with machine-readable violations `no_heatshield`,
  `no_antenna`, `no_sensor`. Legacy designs without flags validate unchanged.

### Tests

- `tests/test_engine_wear.py` (17 tests): resource math and saturation, ship
  burn-hour accounting (landing/ascent, ignition-mass pricing), degraded-ue
  pricing, drone wear per hop, worn-out refusal + empty menu, heat spike and
  arrival cooldown, hot-soak wear priced by hours above the clamp, surface
  cooling loop, reference-assembly pinning of the thermal constants, mission
  compatibility violations, per-burn fuel split vs the forward sequence.
  Suite at 147 passed, ruff clean; warp liveness probe PASS.

## [Unreleased] — DRONE-F: interplanetary drone hops + engineering module (pending owner gate)

Owner directive 2026-12-03: (1) drones must fly to other planets, (2) physics
work continues per `улучшение физики.md`. Audit + staged plan:
[docs/PHYSICS_ROADMAP.md](docs/PHYSICS_ROADMAP.md).

### Added — drones are rockets of their own (DRONE-F)

- Drone craft: own propellant tank (800 kg, sized by the reference assembly),
  nuclear-pulse engine from the shared roster, ISRU plant. New surface action
  `refuel`: depot ore -> tank 1:1 via the export ledger, power-limited
  (2 kg/tick, 0.02 kWh/kg), stalls at night instead of failing.
- Interplanetary hops: `SimState.drone_travel_to_planet` (intra-system only —
  honest: a 300 kg rover cannot reach another star). Exact Tsiolkovsky on the
  TOTAL burn budget (ascent 1.3 x v_orb + Hohmann + landing 1.0 x v_orb),
  Hohmann departure windows, refusals with one-shot feedback and numbers
  (`not_enough_fuel` with needs/has, `interstellar_unsupported`,
  `no_transfer_window`, `drone_in_flight`). The unit object rides the flight
  frozen (`DroneFlight`) and is reborn on the target surface with its brain
  memory (planet-local deposit beliefs reset — spec 6.2).
- Mass conservation across planets: departure exports body+cargo from the
  origin's books, arrival books them through the new IMPORT side of the
  ledger (`_imported_kg`); propellant stays fleet-level like a ship's tank.
  `test_mass_balance_holds_on_both_surfaces_across_a_round_trip` pins ~0
  residual on BOTH planets after a round trip.
- Ship-rover pairing: `ship.rover_planet_id` tracks where the rover works.
  Deploy tops the rover's tank up from the bus (keeping the ship's own ascent
  reserve — a fuel line, not magic, `fuel_transferred_kg` in the event);
  recall pumps the leftover propellant back (`ROVER_FUEL_TRANSFERRED`); the
  bus can land/ascend without the rover (`ROVER_AWAY`); reunion = land where
  the rover works, then recall.
- Bot pilot (`my_bot`): rover telemetry in the observation (`ship.rover` with
  the sim-scored hop menu), new action `drone_send` — dispatch the rover to a
  same-star planet >= 1.5x richer that the sim prices as affordable;
  reunion travel to an away rover; `drone_refused` marks the target. Live
  soak: rovers autonomously hop from poor to rich planets and their ships
  follow.
- Wire/viewer: `drone_travel {unit_id, planet_id}` command; `spawn` now issues
  globally unique drone ids; surface snapshot carries unit fuel + per-drone
  `hop_menus` (sim-priced, no truth leak); space snapshot carries
  `drones_in_transit`. Godot: "Перелёт" dialog (drone + target from the
  sim-scored menu, verdict notice), fuel in unit labels/HUD, orange in-flight
  markers.

### Fixed — physics

- Drone hop fuel was UNDERCHARGED by summing three per-burn Tsiolkovsky terms
  (498 kg for Sol p1->p2 instead of the exact 650 kg): single-stage burns
  telescope, so the cost is m1*(e^(dv_total/ue)-1); verified against the
  explicit sequential burn sum in tests. Consequence: a fully-laden drone
  honestly cannot afford long hops and must fly light (the G0 loop and the
  bot dispatch unload first).

### Added — engineering module (PHYS stage 2 of `улучшение физики.md`)

- `vnp_sim/engineering/`: material library (8 real-handbook materials),
  component catalog (hull, engine — wrapped from the propulsion roster, hoop-
  stress-sized tank, solar, battery, Stefan-Boltzmann radiator, avionics,
  drill, manipulator, cargo bay), assembly validator (missing subsystems,
  power/thermal balance, tank wall over-pressure, delta-v vs mission) and the
  reference `research-drone` build whose dry mass (300 kg) and tank capacity
  (800 kg) are pinned by tests to the flight constants.
- Tests: `tests/test_engineering.py`, `tests/test_drone_flights.py` (hop
  physics, refuel, refusals, round-trip mass balance, pairing, determinism);
  suite at 130 passed, ruff clean.

## [Unreleased] — ASTRO v3: real rocket mechanics + observation UI (pending owner gate)

### Added — physics the owner demanded (Мещерский/Циолковский)

- Engines (`EngineSpec`): nuclear-pulse, ue = 40 km/s, thrust 15 kN; mass flow
  ṁ = F/ue (Мещерский's equation family, spec 2.2).
- Fuel per Tsiolkovsky: hop cost = (dry+cargo)·(e^(Δv/ue)−1); Δv = 2·v_cruise.
  Intra-system hops (8 km/s) ~246 kg; interstellar (30 km/s) ~1741 kg — more
  than the 1500 kg start tank: probes must MINE propellant (ISRU) before
  leaving a star system. Refusal with one-shot `last_result` feedback
  (`not_enough_fuel`, spec 9.2) instead of magic motion.
- Realistic speeds and times: 8/30 km/s cruises (no more 0.2c); Alpha Centauri
  = ~43,700 years; orbital speed = planet's Keplerian v★ + local circular v⊕;
  flight phases (boost/cruise/braking) with honest v(t).
- ISRU: `recall` converts the depot into fuel 1:1 (tank 2000 kg) and cargo
  (300 kg); planet mass books stay balanced (tests).
- Generations: every ship carries `gen`; `build` endows the child with 40% of
  the parent's fuel (conservation); ids like probe-01-c1-c1.

### Changed — research instrument, not a game (owner directive)

- No manual ship: ALL probes are autonomous bots; travel/deploy/recall/build
  remain wire commands (with `ship_id`) for research/tests, removed from the UI.
- Time is reported in YEARS SINCE THE FIRST-GENERATION LAUNCH everywhere
  (big counter, ETA, ages); flights of thousands of years are first-class.
- Viewer v3: probe models (capsule hull + engine bell + fins + thrust flame),
  smaller stars/planets, distance-scaled labels (constant screen size,
  vertical stacking in clusters — no more pixel mush), time slider
  (x1..x10^9, `set_time_scale`), collapsible info panel, click-a-probe info
  card (generation, engine ue/thrust, speed+reference frame, fuel, mass,
  children, ETA).
- Planet map: the WHOLE surface as a Mercator projection (rows stretched by
  latitude, poles clipped at ±84°) rendered as ONE Image texture (no
  per-tile meshes at overview zoom); rover markers as dots (labels at zoom
  >=3x), wrecks as dark dots; wheel zoom x1-40, drag pan; "3D" toggle for the
  close-up surface view.

### Docs

- `docs/BOT_AGENT_BRIEF.md` v3: self-contained spec for the EXTERNAL bot agent
  (fuel economics, last_result feedback, generations, updated mock harness —
  verified against demo_bot: MOCK OK).
- `docs/REVIEW-launch_vehicle.md`: review of the owner's launch_vehicle.cpp —
  the Мещерский/Tsiolkovsky core is correct (class-B); three documented
  simplifications (no (v_h,v_v) state, no centrifugal relief, no planet
  rotation bonus); recommended fixes for its future use as the sim's real
  ascent phase.

### Tests

- 91 passed, ruff clean: Tsiolkovsky numbers, mass flow, interstellar
  duration/fuel bounds, fuel refusal + feedback, ISRU balances, fuel transfer
  to children, generation numbering, bot cycle (lands→mines→flies), bot error
  isolation, determinism, speed reporting per frame.

## [Unreleased] — Phase 2 + ASTRO (pending owner gates; becomes 0.0.3)

### Added — ASTRO: star-system scale (owner decision 16)

- Star catalog (A-T01): 10 real nearby stars (Sol, Alpha Centauri A, Barnard's
  Star, Wolf 359, Lalande 21185, Sirius A, Epsilon Eridani, Ross 128, Procyon A,
  Tau Ceti) with real masses/luminosities/spectral classes; positions computed
  from real RA/Dec + distance into cartesian light-years.
- Seeded planets per star (2–4): Kepler-III periods `P = sqrt(a³/M)` and
  radiative equilibrium temperatures `T = 278.6K·L^¼·(1-A)^¼/√a` — real
  formulas, class-C (spec §2.1); deterministic per episode seed.
- Ship + travel (A-T02): ship state machine ORBITING → TRANSIT → LANDED;
  interstellar flight = 1 g boost + 0.2 c cruise + 1 g braking (a pure 1 g
  brachistochrone would require v_max = 2.1 c to Alpha Centauri — forbidden by
  physics; the cruise cap keeps the model honest, spec §2.2). Transit is a
  time-jump event (spec §22): real simulated years pass, gateway warp-strides
  through them (~1 month per step).
- Per-planet surfaces (A-T03): the P1/P2 WorldState generated lazily from
  (episode_seed, planet_id); unfocused surfaces frozen; rover deploy/recall
  with a planet-level export ledger (mass stays balanced when the rover
  boards, spec §17.1); ship hold is a separate mass pool.
- Gateway v2 (A-T04): `universe_info` (stars/planets/ephemeris) once, space /
  surface snapshot modes, commands travel_to/deploy/recall (+ existing surface
  commands); clients joining mid-surface-session receive the terrain first.
- Viewer (A-T05): 3D star map (real star colors by spectral class), click a
  star to select (camera focus, orbit rings in the orbital plane, planets on
  client-computed Kepler ephemerides), ship marker with live transit telemetry
  (distance, speed, ETA), auto-switch to the surface scene on deploy.
- Tests (A-T06): Kepler/equilibrium-temperature physics checks, travel-profile
  numbers (22.04 y / 59,958 km/s to Alpha Centauri), full ship lifecycle over
  two star systems, rover-death permanence (no rover aboard until a new one is
  built — P3), per-planet surface distinctness, gateway ASGI E2E for the whole
  cycle; `scripts/e2e_gateway_check.py` rewritten for the new protocol.

### Added — Phase 2 (units, survival, death)

- Unit body parts with wear/failure (P2-T01; spec 4.3): chassis/drill/manipulator/
  power/compute, per-part accumulated damage with one-shot `PART_FAILED` events;
  a worn drill slows mining; failed drill/manipulator block mining/salvage,
  failed chassis blocks movement; power/compute failure is death
  (`component_failure:<part>`, spec 10.3). Hidden-defect record fields present as
  data only (mechanics arrive with P3-T05b).
- Damage model (P2-T05): impact wear on the chassis scales with terrain
  roughness; night cold (< -65 C) stresses the power part each tick.
- Wrecks + salvage (P2-T05; spec 10.4 spirit): death converts the unit into a
  wreck holding cargo + full body mass (cargo cleared on the corpse — mass can
  never be double-counted or destroyed, spec 17.1); live units may `Salvage` a
  wreck tile into "scrap" cargo (bounded per op and by cargo space), storable at
  the base; `WRECK_CLEARED` when emptied. Scripted brains prioritize visible
  wrecks when no usable deposits are in memory and stop mining when the drill
  is dead.
- Lineage DB (PLAN.md 4.8 "written from day one"; P5-T06 schema seed): SQLite
  `lineage.db` next to every run's event log — units (birth/death/cause/yields)
  and wrecks tables, fed from the event bus in demo and gateway modes.
- Mass accounting: `mass_balance_error` property (deposits + cargo + stored +
  wrecks + alive bodies vs initial + spawned bodies) — asserted ~0 by tests.
- Gateway/viewer: snapshots now carry per-unit `parts_integrity`, `salvaged_
  total_kg` and a `wrecks` list; the Godot viewer renders wrecks (dark red
  slabs) and shows a wreck counter in the HUD.
- Tests: parts wear/failure, wreck creation/salvage/scrap storage, lineage
  birth/death rows, firewall property tests (hypothesis: mass conservation and
  seed-determinism over random seeds; brain decisions never mutate truth), the
  Gate-2 mining-quota check on the golden seed.

### Fixed

- `Wait` actions never completed (a stuck tick counter froze the unit forever);
  they now finish and return the unit to idle.
- Critical-part failure via gradual wear emitted `PART_FAILED` but did not
  kill; the kill now happens at the crossing itself (spec 10.3).
- Dead units' cargo was counted both on the corpse and inside the wreck;
  cargo now transfers into the wreck at death.

## [0.0.2] - 2026-11-29

### Added

- Phase 1 world (PLAN.md P1-T01…T06):
  - Seeded planet procgen: 4-octave fBm heightmap (spectrum calibrated for ~33–42%
    cliffs with one dominant connected region across seeds), terrain classes
    with per-class move delays, landing site picked inside the largest passable
    component (ALHAT-inspired).
  - Mineral deposits: 3 kinds (regolith/metal_ore/silicates), per-cell float64
    abundance (strict mass conservation), depletion events.
  - Day/night solar curve + temperature (class-B/C models).
  - Class-C interstellar transfer stubs: scripted ARRIVAL/ORBIT/LANDING events.
  - `WorldState` v1: single truth object, frozen per-unit observation snapshots
    and viewer snapshots (spec 9.1/9.4), save/load with exact RNG stream
    positions (JSON round-trip identity test), corpus event pipeline through the
    engine (TICK/arrival/world events, deterministic order).
- Scripted G0 drone (VIS-T03; P2-T02/T03/T04/T06 slice):
  - Unit body: battery/solar energy with brownout handling, cargo, wear;
    starvation → irreversible death (I-2).
  - A* pathfinding over terrain (networkx); move/mine/return/unload/wait
    actions validated by the world (firewall I-1); rejected proposals return a
    one-shot `last_result` to the agent (spec 9.2) — the brain blacklists
    unreachable targets and forgets re-observed depleted cells.
  - On golden seeds 42/43 the drone mines and delivers (13–19 base trips per
    5k ticks, zero failed actions after tuning).
- sim-gateway (VIS-T01; P7-T01 slice): FastAPI+WS on localhost; per-client
  outbox queues + dedicated sender tasks (a dead socket can never stall the
  tick loop); commands pause/resume/step/spawn/set_speed/restart; realtime
  corpus under runs/realtime/; console entry `python -m vnp_sim gateway|demo`.
  - Gateway backend pinned to `wsproto`: uvicorn's websockets>=17 code path
    drops client→server frames (verified 2026-11-29).
- Godot viewer (VIS-T02; P7-T02/T03 slice): Godot 4.7.2 compatibility-renderer
  project — MultiMesh terrain + deposit overlays, drone meshes with energy
  labels, day/night sun, HUD (status/resources/per-unit lines) and command
  buttons, orbit/pan/zoom camera; exported preset to `dist/VonViewer.exe`
  (unsigned — see the Smart App Control note in STAGE-P1-VIS.md).
- Tests: terrain/determinism/firewall/conservation/death/save-load plus two
  in-process ASGI-level gateway E2E tests (command flow + resilience) and the
  network-level `scripts/e2e_gateway_check.py`; 48 tests green, ruff clean.
- Owner decision 15 recorded in PLAN.md §2: early visual .exe milestone (VIS).

### Fixed

- fBm octave spectrum was inverted (highest amplitude on the highest
  frequency), turning ~85% of the map into impassable cliffs; recalibrated
  with a connectivity scan across seeds.
- Sensor snapshots hid depleted cells, trapping agent memory in an infinite
  mine-retry loop; depletion is now reported with true abundance (spec 6.2).
- Mining yield could exceed the cell's actual mass (float32 + factor > 1);
  clamped to the true remaining abundance (spec 23: no matter from nothing).

## [0.0.1] - 2026-11-29

### Added

- Phase 0 foundation (PLAN.md P0-T01…P0-T07):
  - Repository skeleton: `pyproject.toml` (uv + hatchling), `ruff.toml`,
    `uv.lock`, package layout per PLAN.md §6, `.env.example` (P0-T01).
  - CI workflow (lint + tests; random-usage gate as a test) plus a local
    equivalent `scripts/ci_local.sh` — GitHub remote deferred by owner
    decision (P0-T02).
  - `Settings` config module: all §3–§4 knobs (seeds, budget caps, decision
    cadence, GLM endpoints/tiers, zoo paths, batch parallelism, world/time
    scale), `SecretStr` key hygiene, corpus-relevant settings `fingerprint()`
    (P0-T03).
  - Seeded RNG registry with named streams — the only module permitted to
    touch `numpy.random` (invariant I-3) (foundation for P0-T07).
  - Typed immutable events, in-process pub/sub, JSONL corpus sink; every event
    carries `episode_id` + `tick` (P0-T04).
  - `SimClock` with pluggable pacing (`NullPacer` batch / `RealtimePacer`
    realtime; wall-clock only behind the clock abstraction, invariant I-5),
    `SimEngine` deterministic tick loop, P0 empty-world stub (P0-T07).
  - Gate-0 demo `python -m vnp_sim.demo`: headless deterministic run, JSONL
    event log + spec §17.5 manifest, printed sha256 as determinism evidence.
  - Docs: README with positioning vs FLE / Project Sid / DGM / ADAS /
    electricsheephq; ADR-001 (stack), ADR-002 (Godot), ADR-003 (providers);
    versioning policy; CHANGELOG discipline (P0-T05, P0-T06).
  - Ready-made-solutions survey `docs/survey_2026-11.md` and owner-approved
    amendments to PLAN.md §5 / RESEARCH.md §10.

[0.0.1]: https://example.com/v0.0.1
