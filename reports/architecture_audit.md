# Architecture audit (PHASE 0, minimal scope — instructions.md §43 v1.1)

Дата: 2026-12-08. Базовый коммит: `165dc12` (instructions v1.0), рабочий `747aed2` (instructions v1.1).
Метод: сверка instructions.md v1.0 с фактическим кодом, тестами, PLAN.md, docs/spec_ru.md,
docs/PHYSICS_ROADMAP.md, ADR-001–003 и историей PHYS-этапов 1–12. Отдельные отчёты
subsystem_status / technical_debt / physics_assumptions / dependency_map — по запросу владельца.

## 1. Статус подсистем

| Подсистема | Где живёт | Статус | Свидетельство |
|---|---|---|---|
| Tick-ядро (SimEngine, SimClock, Pacers) | `vnp_sim/core/engine.py` (87 стр.), `core/clock.py` (73 стр.) | Реализовано (P0) | batch=NullPacer, realtime=RealtimePacer; I-5 соблюдён (настенные часы — только в Pacer); тесты `test_clock.py`, `test_demo.py` |
| Событийная шина | `vnp_sim/core/events.py` (EventBus, TickEvent, SimEvent, EpisodeStarted/Finished) | Реализовано (P0) | события шлюза и корпуса идут через шину; но это шина публикаций, а НЕ планировщик событий с приоритетами/отменой (см. §4) |
| RNG-реестр | `vnp_sim/core/rng.py` | Реализовано (P0) | I-3; тесты `test_rng.py`, `test_no_random_outside_rng.py` |
| Мир поверхности (WorldState) | `vnp_sim/world/state.py` | Реализовано (P1–P2) | истина I-1; консервация массы `mass_balance_error≈0` (`test_mass_ledger.py`); гибель→wreck (`test_wrecks.py`) |
| Terrain / mapgen / deposits / environment | `vnp_sim/world/{terrain,mapgen,deposits,environment}.py` | Реализовано (P1–P2, VIS, PHYS-8) | `test_terrain.py`, `test_mapgen.py`; утилиты шарятся с universe-слоем |
| Каталог звёзд | `vnp_sim/universe/catalog.py` | Реализовано (ASTRO) | 10 реальных близких звёзд, 2–4 планеты, круговые кеплеровские орбиты (решение владельца №16) |
| Вселенная (SimState, `_step_fast`) | `vnp_sim/universe/sim.py` (3337 стр.) | Реализовано (ASTRO, PHYS 1–12) | живое ядро шлюза; warp-окна, freeze поверхностей (задокументированный class-C артефакт) |
| Движители | `vnp_sim/universe/propulsion.py` (780 стр.) | Реализовано (PHYS 9–11) | кластеры модулей, износ по тяго-часам, `surface_burn_ticket` (ascent K~0.2, landing K=0.25); таблица соответствия реальным технологиям — в `docs/PHYSICS_ROADMAP.md` |
| Геном / наследование | `vnp_sim/universe/genome.py`, `universe/bots/demo_bot.py` | Реализовано частично | геном тела + наследуемые стеки (PHYS-10); наследование мозгов — пока копия класса бота с чистой памятью (BOT_AGENT_BRIEF §2 — осознанное ограничение этапа) |
| Инженерия (материалы/компоненты/сборка) | `vnp_sim/engineering/{materials,components,assembly,probe,drone}.py` | Реализовано (P2–PHYS 11–12) | bench-приёмка (8 с стат. огневой), per-component refit, течь бака; `test_engineering.py`, `test_parts.py`, `test_bench_acceptance.py`, `test_module_failures.py` |
| Линейдж | `vnp_sim/lineage/db.py` | Реализовано (P2+) | LineageRecorder; `test_lineage.py`, ws_lineage_check |
| Шлюз WS | `vnp_sim/gateway/server.py` | Реализовано (VIS, PHYS-11) | deadline-paced beat, `real_tps`+`overloaded` в каждом snapshot/health; `test_gateway.py`, `scripts/e2e_gateway_check.py` |
| Протокол | `vnp_sim/protocol/` | Реализовано | PROTOCOL_VERSION, Command |
| Godot-клиент | `client_godot/` | Реализовано (VIS, PHYS 8–12) | view-only (I-8): 3D-поверхность, HUD, сводка с линиеджем, техпаспорт модулей N-of-M, честные годы/сек; визуальная проверка невозможна (песочница без дисплея) — валидация e2e+код |
| Тесты | `tests/` (28 файлов) | Реализовано | 256 зелёных на PHYS-12; firewall, детерминизм, масс-баланс, износ, bench |
| Инструменты | `scripts/` (30+) | Реализовано | evo_headless 24/24 alive, e2e_gateway_check, diag-* |
| Зоопарк мозгов (`zoo/`) | — | НЕ реализовано | каталог не создан; план — ADR-003, решение владельца №3 |
| LLM-провайдер (GLM API, I-4) | — | НЕ реализовано | боты — script/demo_bot + внешние `my_bot.py`; логирование LLM-вызовов появится с провайдером |
| AI Evolution уровни 1–7 (§18) | — | НЕ реализовано | сейчас — мутации новизны в bench-дефектах и наследование стеков; нейроэволюция — будущие фазы |
| Knowledge Ledger (VKL, §20) | — | НЕ реализовано | концепция в RESEARCH.md/spec §20; в коде отсутствует |

## 2. Фактическая архитектура (два доменных уровня — instructions.md §39 v1.1)

- `universe/sim.py` — живое ядро игры (звёзды→планеты→корабли→диз-дрипы→роверы), использует
  gateway; surface-утилиты `world/terrain`, `world/deposits` шарятся с ним.
- `core/engine.py` + `world/state.py` — планетарный поверхностный стек P0–P1 (эпизод поверхности:
  terrain, месторождения, роверы, wrecks), несёт demo-сценарий и заметную долю тестов.
- Дублирования ядер нет: это два домена по решению владельца №16 («симулируется только
  сфокусированная планета»). Направление зафиксировано: B (два уровня + контракты) → поэтапная
  миграция к C (единое время/события) в PHASE 2.

Карта зависимостей (проверено импортами):

```
gateway/server.py → universe/sim, universe/catalog, world/deposits, core/events, lineage/db, protocol
universe/sim.py   → core/rng, units/unit, universe/{catalog,genome,propulsion}, world/terrain
core/engine.py    → core/{clock,events}, world/{state,travel}
engineering/*     → материалы/компоненты; используются universe (стеки кораблей) и world (юниты)
tests/*           → все слои (unit + integration + firewall + детерминизм)
```

## 3. Физические упрощения (class-C реестр, действует)

1. Межзвёздный перелёт — брахистохронный time-jump без интегрирования траектории (решение №16).
2. Симулируется только сфокусированная планета; остальные заморожены (решение №16).
3. Орбиты круговые кеплеровские: без эксцентриситета, наклонений, возмущений.
4. Warp-окна замораживают поверхности (задокументированный артефакт `_step_fast`).
5. Разгон корабля — честный Мещерский (PHYS-10), но конфигурация стеков кораблей — class-C
   до редизайна стека владельцем (TWR-таблица в reports/STAGE-LAUNCH-PHYS9.md).
6. 1 тик = 1 сим-минута; решения ботов раз в 60 тиков.
7. Тепловая подсистема корабля и отдельная энергетика как независимые компоненты (§9–10
   instructions) — НЕ реализованы; есть деградация панелей (PHYS-8) и износ модулей (PHYS-12).

## 4. Технический долг

1. `universe/sim.py` — монолит 3337 строк: разбить на подсистемы (время, планеты, корабли,
   добыча, воспроизводство) в PHASE 1–3 без смены поведения (пиннед-этапы 3–11).
2. EventBus ≠ Event Scheduler: нет хронологического планировщика с приоритетами, отменой,
   аналитическим продвижением (instructions §6.3–6.5) — основной объект PHASE 2.
3. Контракты между surface-стеком и universe-слоем не формализованы (документировать в §39-заключении).
4. `zoo/` и LLM-провайдер отсутствуют (I-4 не задействован).
5. Godot-клиент не проверяется визуально в песочнице (без дисплея) — полагаемся на e2e/код;
   упаковка .exe (решение №15) не начата.
6. PLAN.md §7 (дорожная карта P-фаз) отставал от фактических PHYS-этапов — финальная фаза P7+
   не актуализировалась после решения №16; расхождения зафиксированы в STAGE-отчётах.
7. Дублирование констант K (ascent/landing) между propulsion и sim — сверять при PHASE 1 (SI-реестр).

## 5. Расхождения документов с кодом (найдено этим аудитом)

| Расхождение | Статус |
|---|---|
| instructions v1.0 §4: `zoo/` существует | Исправлено в v1.1 (планируется, ADR-003) |
| instructions v1.0 §39: «два дублирующих ядра» | Исправлено в v1.1 (два домена, решение №16) |
| instructions v1.0 §44: честные часы «исследовать» | Исправлено в v1.1 (уже реализованы PHYS-11) |
| instructions v1.0: нет инвариантов I-1…I-11 и иерархии документов | Исправлено в v1.1 (§3.7) |
| PLAN.md §2 №16: «поверхностные ожоги class-C» | Частично устарело: PHYS-9/10 дали честный Мещерский для дронов и кораблей; time-jump остался только для межзвёздного участка |

## 6. Предложения по развитию (кратко)

1. PHASE 1 (Physical Foundation): SI-реестр единиц и физдопущений как код+тесты (перенести
   class-C реестр из §3 этого отчёта в проверяемый модуль).
2. PHASE 2 (Time/Events): Event Scheduler поверх EventBus; аналитическое продвижение добычи/
   производства/износа в warp; benchmark сравнения режимов (§6.7 instructions).
3. Разбить `universe/sim.py` итерациями по 300–500 строк, каждый шаг — зелёные 256 тестов.
4. Формализовать контракты surface↔universe (заключение §39).
5. Продолжать PHYS-этапы параллельно (решение владельца от 2026-12-08): следующий — спека 17+.
