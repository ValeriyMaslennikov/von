# ТЗ для ИИ-агента: примитивные боты-пилоты для симулятора зондов фон Неймана (v3)

> Этот документ самодостаточен: тебе НЕ нужны файлы проекта, чтобы выполнить задачу.
> Ты пишешь ОДИН Python-файл. Владелец вручную положит его в проект и запустит.
> Всё, что нужно знать о мире, — в этом документе. Версия v3.1 (2026-12-03): к v3
> добавились межпланетные перелёты роверов (DRONE-F) — см. §5а. Остальное без
> изменений. У кораблей теперь
> ЕСТЬ ТОПЛИВО, двигатели и поколения — это меняет стратегию (см. §6).

## 1. Что за система (контекст в двух словах)

Исследовательский симулятор зондов фон Неймана: 10 реальных близких звёзд (Солнце,
α Центавра, Сириус…), у каждой 2–4 процедурные планеты на круговых кеплеровских
орбитах. По вселенной летают автономные зонды-корабли. Корабль может: летать от
планеты к планете (расходуя топливо по формуле Циолковского), высаживать ровер
(ровер сам добывает руду), забирать добычу и заправляться ею же (ISRU), и
**строить копию себя** — новый корабль следующего поколения с новым экземпляром
твоего бота. Все корабли управляются только ботами (это инструмент исследования,
не игра). Ты пишешь brains-пилота: твоя задача — чтобы зонды выживали,
разведывали, добывали топливо и руду и размножались как можно дольше.

Физика честная (class-C): перелёты по уравнению реактивного движения
(Мещерский/Циолковский). Скорости 8–30 км/с. Внутрисистемный перелёт — месяцы;
к α Центавра (4.37 св. года) — ~44 000 лет. Время симуляции: 1 тик = 1 минута.

## 2. Контракт: ровно один файл, ровно один класс

Ты сдаёшь файл **`my_bot.py`** (только stdlib, без сторонних библиотек, без сети,
без файлов, без потоков). В нём — класс `Bot`:

```python
class Bot:
    def __init__(self, ship_id: str, intel: dict, rng) -> None:
        ...  # сохрани что нужно; rng — источник случайности (см. §7)

    def decide(self, obs: dict) -> dict | None:
        ...  # вернуть ОДНО действие (dict) или None («ждать»)
```

Правила:
- **Детерминизм**: запрещены `random`, `time`, `os`, `input`, сетевые вызовы.
  Случайность — только через объект `rng` из конструктора. Одинаковая вселенная
  + одинаковый сид ⇒ одинаковые решения. Это проверяется.
- `decide()` вызывается каждые **60 тиков** (1 сим-час) и только когда твой
  корабль в состоянии `ORBITING` или `LANDED`. Между опросами мир живёт без тебя.
- Твои исключения не роняют симулятор: ошибка → событие `BOT_ERROR`, корабль
  простаивает до следующего опроса. Не злоупотребляй.
- Один экземпляр `Bot` = один корабль. Потомок (копия) получает НОВЫЙ экземпляр
  твоего класса с чистой памятью — передавать знания между поколениями нельзя
  (это осознанное ограничение этапа).
- **Обратная связь**: результат твоего последнего действия приходит одним разом
  в `obs["last_result"]` (см. §5). Используй её, чтобы не долбить невыполнимые
  действия.

## 3. Разведданные на старте: `intel` (аргумент конструктора)

Полная карта звёзд и планет («минимальные разведданные есть на старте»):

```json
{
  "stars": [
    {"id": "sol", "name": "Sol", "spectral": "G", "mass_solar": 1.0,
     "luminosity_solar": 1.0, "distance_ly": 0.0, "position": [0.0, 0.0, 0.0]},
    {"id": "alpha-cen", "name": "Alpha Centauri A", "spectral": "G",
     "mass_solar": 1.1, "luminosity_solar": 1.52, "distance_ly": 4.37,
     "position": [1.34, 3.35, -3.87]}
    // всего 10 звёзд
  ],
  "planets": [
    {"id": "sol-p1", "star_id": "sol", "name": "Sol b", "a_au": 0.31,
     "period_years": 0.17, "phase0_rad": 2.94, "radius_km": 4500.0,
     "temp_c": 308.2, "resource_rich": 0.83},
    {"id": "sol-p2", "star_id": "sol", "name": "Sol c", "a_au": 1.42,
     "period_years": 1.69, "phase0_rad": 1.23, "radius_km": 6100.0,
     "temp_c": -18.4, "resource_rich": 1.17}
    // 2–4 планеты у каждой звезды
  ]
}
```

Смысл полей планеты: `a_au` — радиус орбиты (а.е.); `period_years` — период
обращения (III закон Кеплера); `phase0_rad` — фаза орбиты на тике 0 (позиция
планеты на тик `T`: `angle = phase0_rad + 2π·T/(period_years·525600)`); `temp_c`
— равновесная температура; **`resource_rich` — богатство ресурсов: множитель
скорости добычи. Чем выше, тем быстрее ровер наполняет склад.**

## 4. Наблюдение: `obs` (аргумент `decide`)

```json
{
  "tick": 12540,
  "years": 2.386,                 // лет с запуска первого поколения
  "last_result": null,            // результат твоего прошлого действия (§5)
  "ships_total": 12,
  "ship": {
    "id": "probe-03-c1",          // потомок probe-03 первого поколения
    "state": "ORBITING",          // ORBITING | LANDED (TRANSIT не опрашивается)
    "star_id": "sol",
    "planet_id": "sol-p2",
    "target_planet_id": "",
    "hold_kg": 180.5,             // руда в трюме (для стройки)
    "hold_cap_kg": 300.0,
    "fuel_kg": 702.3,             // ТОПЛИВО (для полётов!)
    "fuel_cap_kg": 2000.0,
    "rover_available": true,      // ровер как КОНСТРУКЦИЯ жив (если погиб — false НАВСЕГДА)
    "rover_planet_id": "",        // v3.1: где ровер работает сейчас ("" = на борту/рядом)
    "rover": null,                // v3.1: телеметрия ровера (см. §5а), null = не развёрнут
    "depot_kg": 0.0,              // только в LANDED: руда на складе планеты
    "children": 1,                // сколько копий этот корабль уже построил
    "gen": 2,                     // поколение: 1 = стартовое, 2 = копия, ...
    "engine": "nuclear-pulse"     // ue=40 км/с, тяга 15 кН
  }
}
```

## 5. Действия и их цена (главное отличие v3 — топливо)

| Действие | JSON | Условия успеха | Последствия |
|---|---|---|---|
| Лететь к планете | `{"type": "travel_to_planet", "planet_id": "tau-ceti-p3"}` | ты `ORBITING`; планета не текущая; **топлива ≥ стоимость перелёта** | Уходит в полёт. Внутри системы — месяцы; к другой звезде — тысячи лет. **Топливо списывается по Циолковскому** (§6) |
| Высадить ровер | `{"type": "deploy"}` | ты `ORBITING`; ровер на борту | `LANDED`, ровер сам добывает и возит руду на склад планеты |
| Забрать руду, заправиться, взлететь | `{"type": "recall"}` | ты `LANDED` | Ровер на борт. Трюм грузится рудой (до 300 кг). **Топливо заправляется из склада 1:1 (до 2000 кг).** `ORBITING` |
| Построить копию | `{"type": "build"}` | ты `ORBITING`; `hold ≥ 240` кг; флот < 24 | Списывается 240 кг руды. Потомку передаётся **40% твоего топлива**. Новый корабль, поколение +1 |
| Сбросить груз | `{"type": "jettison", "kg": 100}` (kg не обязателен — сброс всего трюма) | ты `ORBITING`/`LANDED`; в трюме есть груз | Груз уходит из учёта ЧЕСТНО (сброшенное исчезает — склада это не касается). Лечит замок: балласт мешает межзвёздному билету, а строить некуда |
| Отправить ровер на другую планету | `{"type": "drone_send", "planet_id": "sol-p2"}` | ровер развёрнут и жив (`ship.rover` не null); та же звезда; **бак ровера ≥ стоимость** (verdict в `ship.rover.hops`) | Ровер летит САМ (взлёт+Гоман+посадка по его баку), добывает там, склад копится там. Ты летишь следом обычным `travel_to_planet` и воссоединяетесь посадкой. Отказ — `drone_refused` |

Отказ (событие `ACTION_FAILED`) возвращается тебе **один раз** в
`obs["last_result"]` на следующем опросе. Возможные значения:
`"not_in_orbit"`, `"not_landed"`, `"already_there"`, `"invalid_target"`,
**`"not_enough_fuel"`**, `"not_enough_mass"` (для build: < 240 кг руды),
`"fleet_limit"` (флот = `FLEET_LIMIT` пилота; директива владельца 2026-12-10: 1000), `"no_rover_aboard"`,
**`"drone_refused"`** (v3.1: среда отклонила drone_send),
`"rover_not_deployed"` (v3.1: ровер не развёрнут),
`"nothing_to_jettison"` (v3.2: сбрасывать нечего).

Пример грамотной реакции: получил `not_enough_fuel` → `{"type": "deploy"}`
(копать топливо) → накопил склад → `recall` → снова `travel_to_planet`.

## 5а. Ровер — самостоятельный аппарат (v3.1, DRONE-F)

Ровер больше не пассажир: у него свой бак (800 кг) и двигатель, он умеет
заправляться из склада планеты (ISRU) и летать между планетами ОДНОЙ системы
(межзвёздные перелёты — только у кораблей: честная физика, 300 кг не долетят).

```json
"rover": {
  "unit_id": "probe-03-c1-rover",
  "planet_id": "sol-p1",     // где работает сейчас
  "fuel_kg": 800.0,
  "fuel_cap_kg": 800.0,
  "cargo_kg": 40.0,
  "depot_kg": 512.0,         // руда на складе ЕГО планеты
  "hops": [                  // меню перелётов: посчитано СРЕДОЙ по его баку
    {"planet_id": "sol-p2", "fuel_kg": 650.3, "days": 129.0,
     "affordable": true}
  ]
}
```

Физика перелёта ровера: топливо = m1·(e^(Δv_полное/ue)−1), где
Δv_полное = взлёт (1.3×орбитальная) + Гоман + посадка (1.0×орбитальная),
m1 = корпус 300 кг + груз. Полный трюм (120 кг) честно вылетает из бака на
дальних планетах — ровер летит НАЛЕГКЕ (выгрузится на базе — склад не
пропадёт). При deploy корабль заправляет ровер из своего бака (с запасом на
свой взлёт), при recall остаток откачивается обратно. Корабль умеет летать
без ровера (`ROVER_AWAY` в событиях), воссоединение — посадка на планете
ровера.

Стратегическое правило: ровер + корабль на бедной планете — отправь ровер на
богатую (`ship.rover.hops` с `affordable: true` и богатством ≥ 1.5× текущей),
затем лети следом: там склад копится вдвое быстрее.

## 6. Числа, которые нужно знать наизусть (v3)

- **Двигатель**: `nuclear-pulse`, скорость истечения ue = 40 км/с, тяга 15 кН.
- **Циолковский**: топлива на перелёт = (500 + груз)·(e^(Δv/40км/с) − 1), где
  Δv = 2·v_крейс (разгон + торможение).
  - Внутрисистемный перелёт (крейсер 8 км/с, Δv=16 км/с): **≈ 246 кг топлива**.
  - Межзвёздный (крейсер 30 км/с, Δv=60 км/с): **≈ 1741 кг топлива**.
- **Стартовый запас: 1500 кг** — межзвёздный перелёт СРАЗУ невозможен! Сначала
  накопай ~250 кг топлива (ISRU: склад → recall → бак), потом лети.
- Трюм: 300 кг руды. Постройка копии: 240 кг руды. Бак: 2000 кг. Флот: ≤ 12.
- ISRU: `recall` превращает склад в топливо 1:1 (и в груз) — копай и заправляйся.
- Время: 1 тик = 1 минута; опрос бота — каждые 60 тиков. Внутрисистемный
  перелёт ~год; межзвёздный — тысячи лет (симулятор «пролистывает» их).
- Ровер возит на склад ~30 кг за рейс; `resource_rich` планеты — множитель.
- Ровер может погибнуть (голод/износ). Тогда `rover_available=false` навсегда,
  корабль больше не может добывать (но может строить, если есть руда).

## 7. `rng` — единственный источник случайности

```python
rng.random()          # float [0, 1)
rng.uniform(a, b)     # float [a, b)
rng.randint(a, b)     # int, включительно
rng.choice(seq)       # элемент последовательности
rng.shuffle(lst)      # перемешать список на месте
```

Хорошая стратегия почти не нуждается в случайности — сортируй по расстоянию и id.

## 8. Эталон (уровень «примитивный»; твой — сделай ЛУЧШЕ)

```python
DEPOT_TARGET_KG = 200.0
BUILD_COST_KG = 240.0
FLEET_LIMIT = 1000  # owner 2026-12-10: ceiling is resources, not policy

class Bot:
    def __init__(self, ship_id, intel, rng):
        self.ship_id = ship_id
        self.rng = rng
        self.planets = intel["planets"]
        self.harvested = set()

    def _nearest_unharvested(self, obs):
        here = next((p for p in self.planets if p["id"] == obs["ship"]["planet_id"]), None)
        if here is None:
            return None
        rest = [p for p in self.planets if p["id"] not in self.harvested] or self.planets
        same = [p for p in rest if p["star_id"] == obs["ship"]["star_id"]]
        pool = sorted(same or rest, key=lambda p: (abs(p["a_au"] - here["a_au"]), p["id"]))
        return pool[0] if pool else None

    def decide(self, obs):
        ship = obs["ship"]
        if ship["state"] == "LANDED":
            if ship["depot_kg"] >= DEPOT_TARGET_KG:
                return {"type": "recall"}
            return None
        if ship["state"] != "ORBITING":
            return None
        if obs.get("last_result") == "not_enough_fuel" and ship["rover_available"]:
            return {"type": "deploy"}
        if ship["hold_kg"] >= BUILD_COST_KG and obs.get("ships_total", 0) < FLEET_LIMIT:
            return {"type": "build"}
        planet = ship["planet_id"]
        if planet not in self.harvested and ship["rover_available"]:
            self.harvested.add(planet)
            return {"type": "deploy"}
        target = self._nearest_unharvested(obs)
        if target is not None and target["id"] != planet:
            return {"type": "travel_to_planet", "planet_id": target["id"]}
        return None
```

Слабости эталона — места для улучшений: не учитывает `resource_rich` при выборе
планеты; не проверяет запас топлива ДО предложения перелёта (довольствуется
отказом); не планирует межзвёздные экспансии (копит 1741 кг на бак); не
балансирует «сколько сидеть на планете» перед взлётом.

## 9. Как проверить себя БЕЗ проекта

Сохрани этот мок-харнесс в `mock_test.py` рядом со своим `my_bot.py` и запусти
`python mock_test.py`. Он скармливает твоему боту поток наблюдений (v3-формат с
топливом и `last_result`) и проверяет действия.

```python
"""Standalone mock harness for the Bot contract (v3). No project needed."""

INTEL = {
    "stars": [
        {"id": "sol", "name": "Sol", "spectral": "G", "mass_solar": 1.0,
         "luminosity_solar": 1.0, "distance_ly": 0.0, "position": [0.0, 0.0, 0.0]},
        {"id": "alpha-cen", "name": "Alpha Centauri A", "spectral": "G",
         "mass_solar": 1.1, "luminosity_solar": 1.52, "distance_ly": 4.37,
         "position": [1.34, 3.35, -3.87]},
    ],
    "planets": [
        {"id": "sol-p1", "star_id": "sol", "name": "Sol b", "a_au": 0.31,
         "period_years": 0.17, "phase0_rad": 2.94, "radius_km": 4500.0,
         "temp_c": 308.2, "resource_rich": 0.83},
        {"id": "sol-p2", "star_id": "sol", "name": "Sol c", "a_au": 1.42,
         "period_years": 1.69, "phase0_rad": 1.23, "radius_km": 6100.0,
         "temp_c": -18.4, "resource_rich": 1.17},
        {"id": "alpha-cen-p1", "star_id": "alpha-cen", "name": "Alpha Centauri A b",
         "a_au": 0.75, "period_years": 0.6, "phase0_rad": 0.5, "radius_km": 5200.0,
         "temp_c": 45.0, "resource_rich": 1.4},
    ],
}

class MockRng:
    def __init__(self, seed=1):
        self._s = seed
    def random(self):
        self._s = (self._s * 6364136223846793005 + 1442695040888963407) % (1 << 64)
        return self._s / float(1 << 64)
    def uniform(self, a, b):
        return a + (b - a) * self.random()
    def randint(self, a, b):
        return a + int(self.random() * (b - a + 1))
    def choice(self, seq):
        return seq[self.randint(0, len(seq) - 1)]
    def shuffle(self, lst):
        for i in range(len(lst) - 1, 0, -1):
            j = self.randint(0, i)
            lst[i], lst[j] = lst[j], lst[i]

VALID = {"travel_to_planet", "deploy", "recall", "build"}
PLANET_IDS = {p["id"] for p in INTEL["planets"]}

def make_obs(state, hold=0.0, fuel=1500.0, depot=0.0, rover=True,
             total=2, planet="sol-p2", last=None, tick=60):
    return {
        "tick": tick, "years": tick / 525600.0, "last_result": last,
        "ships_total": total,
        "ship": {"id": "probe-01", "state": state, "star_id": "sol",
                 "planet_id": planet, "target_planet_id": "",
                 "hold_kg": hold, "hold_cap_kg": 300.0,
                 "fuel_kg": fuel, "fuel_cap_kg": 2000.0,
                 "rover_available": rover, "depot_kg": depot,
                 "children": 0, "gen": 1, "engine": "nuclear-pulse"},
    }

def check(bot_cls):
    bot = bot_cls("probe-01", INTEL, MockRng(42))
    # 1) свежая планета -> высадить ровер
    a1 = bot.decide(make_obs("ORBITING"))
    assert a1 == {"type": "deploy"}, f"step 1: {a1}"
    # 2) на планете, склад пуст -> ждать (или осмысленныйNone)
    a2 = bot.decide(make_obs("LANDED", depot=0.0))
    assert a2 is None, f"step 2: {a2}"
    # 3) склад полный -> взлететь и заправиться
    a3 = bot.decide(make_obs("LANDED", depot=250.0))
    assert a3 == {"type": "recall"}, f"step 3: {a3}"
    # 4) трюм полон, есть место во флоте -> строить
    a4 = bot.decide(make_obs("ORBITING", hold=260.0, total=3))
    assert a4 == {"type": "build"}, f"step 4: {a4}"
    # 5) флот полон -> НЕ строить, лететь или ждать
    a5 = bot.decide(make_obs("ORBITING", hold=260.0, total=12))
    assert a5 is None or a5.get("type") == "travel_to_planet", f"step 5: {a5}"
    # 6) отказ топлива -> копать
    a6 = bot.decide(make_obs("ORBITING", last="not_enough_fuel"))
    assert a6 == {"type": "deploy"}, f"step 6: {a6}"
    # 7) валидность всех действий
    for obs in [make_obs("ORBITING", hold=500.0), make_obs("LANDED", depot=999.0)]:
        act = bot.decide(obs)
        if act is not None:
            assert act.get("type") in VALID, f"invalid action: {act}"
            if act["type"] == "travel_to_planet":
                assert act.get("planet_id") in PLANET_IDS - {obs["ship"]["planet_id"]}
    # 8) детерминизм
    b1 = bot_cls("probe-01", INTEL, MockRng(42))
    b2 = bot_cls("probe-01", INTEL, MockRng(42))
    assert b1.decide(make_obs("ORBITING")) == b2.decide(make_obs("ORBITING"))
    print("MOCK OK — контракт соблюдён")

if __name__ == "__main__":
    from my_bot import Bot
    check(Bot)
```

## 10. Критерии приёмки

1. `python mock_test.py` проходит без AssertionError (все 8 проверок).
2. Цикл `deploy → (добываем) → recall → летит дальше; при 240+ кг руды и месте
   во флоте — строит копию; при `not_enough_fuel` — идёт копать`.
3. Детерминизм; только stdlib; без `random`/`time`/`os`/сети/файлов.
4. (Желательно) хотя бы одно улучшение сверх эталона из §8.

## 11. Что сделает владелец после сдачи

Положит `my_bot.py` в `vnp_sim/universe/bots/my_bot.py`, запустит симулятор с
`--bot-module vnp_sim.universe.bots.my_bot`. В 3D-просмотрщике увидит: флот
зондов с траекториями (след + линия к цели), у каждого корабля карточка по
клику (поколение, двигатель, скорость, топливо); клик по планете открывает
карту всей поверхности (Меркатор) с маркерами роверов. Если зонды за несколько
минут разлетаются, копают (в т.ч. топливо), строят копии и лезут к другим
звёздам — задача решена.

Удачи. Если что-то в документе противоречиво — задавай вопросы письменно, не
додумывай молча.
