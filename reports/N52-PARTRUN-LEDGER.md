# N52: реестр полного part-run (2026-12-52) — карта примирений V-19

**Что это:** первый после ядра V-19 (ночь 51, коммит 202531a) ПОЛНЫЙ прогон
корпуса по частям (12 пакетов + first_departure двумя чанками, проектный venv
numpy 2.5.5). Реестр — исполняемая карта примирений для следующей смены:
каждый красный отнесён к КЛАССУ, классы снабжены доказательством-образцом
(фактический assert из прогона) и рецептом примирения по прецедентам
этой смены (N52-A, коммиты 2f7673d/ecdc5d2).

**Состояние на момент реестра:** 64 красных в 21 файле (из ~1560 тестов);
все 5 журнальных красных ночи 51 закрыты (коммит 2f7673d); пин-матрица
N51-V19 (a)-(l) легла зелёной (tests/test_v19_ticket.py, коммит ecdc5d2);
ai_observability::world_card примирён в дереве (не закоммичен отдельной
партией — в составе финального коммита смены). first_departure 5/7.

**Обновление в конце смены (коммит 9fa167b):** класс A, сьют 1 —
cluster_burn_unification 10/10 красных закрыт (сьют 14/14 зелёный):
бронирования на реальном ignition-стеке, зеркала на летающей книге,
гигант-экзит на лемме corner-collapse, измеренный рост сцены (d)/(e)
(ион-доля 0.8/0.2 — хим-бас 0.3/0.7 не бронирует хоп p3 ни при каком
заполнении). ОСТАЛОСЬ: ~54 красных (класс A: cryo_drift 5, cryo_route_hours
1, mixed_stack 5, calendar 3, transit_cascade 6, stage_leak 1,
stage_live_reserves 2, sail 1, burn_power 3, bus_consumers 6; класс B: 7;
класс C: 11; класс D: 2; gateway timeout).

## Классы (рецепты по прецедентам N52-A)

### Класс A — сигнатура book_cluster_burn теперь IGNITION-стек (~33 теста)

Образец (test_cluster_burn_unification::test_h):
`booking[1] == staged_fuel_for_dv(final_mass, dv, ue, stages)` — пин передаёт
`final_mass` (260 т) как первый аргумент и ждёт легаси load-форму
(17 068 352.1); ядро V-19 читает аргумент как m0 зажигания и возвращает
летающую форму от него (256 098.9 при полном баке сцены).

**Рецепт:** везде, где сцена зовёт `book_cluster_burn(X, dv, theta)`:
X обязан быть `dry + hold + fuel_kg` (реальный стек зажигания); зеркала
пере-выражаются на летающую книгу (`staged_burn_from_ignition(m0, dv, ue, n)`
юниформ / `ignition_burn_kg(m0, dv, ue_mix)` designed) — прецедент:
orbit_strand pin_i/pin_k, v19_ticket (c)/(d)/(h). Байт-идентичность
пере-выражается как СХЕМА-легаси + ЧИСЛА-лёт (прецедент pin_i).

Файлы: test_cluster_burn_unification (10), test_cryo_drift (5),
test_cryo_route_hours (1), test_mixed_stack_booking (5),
test_calendar_honesty (3), test_transit_cascade_seams (6),
test_stage_leak (1), test_stage_live_reserves (2), test_sail_stage (1),
test_burn_power (3 — частично класс D), test_bus_consumers (6 — A+B).

### Класс B — recall на полном баке отказывает (пост-вердикт V-19) (~7)

Образец (test_scheduler::test_universe_transits):
`ship.set_tanks(ship.fuel_cap_kg); assert sim.recall(...)` — ascent
refused. Под V-19 подъём на полном баке дороже, а пост-состояние может
страйндить/не покрыть нужду — врата честно отказывают.

**Рецепт:** сцена ставит ЧЕСТНЫЙ программный бак (фикспойнт
T = fly_cover(dry+hold+T)×(1+leak) + post_pool — идиома `_honest_staged`
из orbit_strand, скан scripts/n52_c_program_scan.py); либо ожидание
отказа пере-пиннуется как честный результат.

Файлы: test_scheduler (1), test_universe_real (1), test_fleet_lifecycle (3),
test_save_migration (1), test_first_departure (2: leaves_earth /
reaches_target — e2e-сценарии полного бака).

### Класс C — поведение бота сместилось (~11)

Образец (test_birth_mobilization::test_endowment_fuel_gap):
бот выбирает `build` вместо ожидаемого `refine` — летающие нужды
переставили пороги мобилизации (нужды миссии выросли, поток решений
другой). Глубокая пере-выводка потоковых пинов: проверять КЛАСС поведения
(мобилизация происходит), а не конкретную ветку; либо растить сцены.

Файлы: test_birth_mobilization (4), test_design_channel (3),
test_mass_ledger (3), test_evo_v2_fleet (1).

### Класс D — часы/телеметрия выжига (~2)

test_engine_wear (1: banked hours на новой календарной базе — прецедент
booking_duration (c)), test_rover_kind_seam (1: pump-back на kind-шве —
проверить, не V-18-остаток ли).

### Прочее

- test_gateway (1) — TIMEOUT в прогоне пакета: тяжёлый e2e, перезапустить
  изолированно перед вердиктом (возможно, не красный).
- test_ai_observability (1) — ПРИМИРЁН в дереве этой смены
  (partial > worst — датированная инверсия, зеркала обеих книг).

## Порядок следующей смены (предложение)

1. Класс A (самый механический, прецеденты готовы) — cluster_burn_unification
   как вход, затем cryo/mixed/calendar/transit_cascade.
2. Класс B — идиома _honest_staged уже в корпусе.
3. Класс C — самый глубокий: потоки бота; возможно, требует решения
   «честный порог мобилизации» (документировать развилку, не блокировать).
4. Класс D + прочее.
5. Повторный part-run по пакетам + якоря (E-зонд (m) ещё не прогнан —
   свидетель A/B witness до/после V-19 остаётся открытым пунктом пина (m)).
