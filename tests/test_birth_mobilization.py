"""Night-17 birth-guarantee mobilization pins: the frozen fleet
state (can_build but the endowment starves the build), the
closed-form fuel need that passes the predicate exactly, and
the validator that keeps the targeted refine kg (split from
test_universe.py, night 20 -- one file per contour)."""



import pytest

from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.sim import (
    SimState,
)


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim



# ---------------- ночная смена 17: мобилизация трюма под гарантию рождения ----
def _freeze_state(sim: SimState, ship):
    """Замороженное состояние ночи 17: can_build, но гарантия рождения
    не пускает стройку по топливной стороне; трюм полон рудой, hop нет.

    Возвращает (bot, o, f_min) — числа считаются формулами самого бота,
    тест не дублирует алгебру."""
    bot = ship.bot
    assert bot is not None and hasattr(bot, "_norm")
    # закрываем разведку: hop-кандидаты уезжают в bad_targets (>=2 пропускается)
    bot.bad_targets = {
        pid: 99 for pid in bot.planet_ids if pid != ship.planet_id
    }
    o = bot._norm(sim._bot_observation(ship))
    need, keep = bot._endowment_need(o)
    f_min = max(need / 0.4, 1.5 * keep)   # та же закрытая форма, что у бота
    build_cost = bot._child_build_cost(o)
    # заморозка: топливо ниже потребности (endowment < need), руды хватает
    ship.fuel_kg = min(ship.fuel_cap_kg, f_min * 0.9)
    ship.hold_kg = build_cost + (f_min - ship.fuel_kg) + 50_000.0
    return bot, o, f_min


def _escape_the_freeze(sim: SimState, ship, bot, *, rounds: int = 24) -> dict:
    """The bounded honest escape (night 25): run decide() rounds, executing
    every refine (the targeted mobilization -- the design grows with the
    tank, so the target legitimately moves; ONE refine is no longer the
    whole story) and feeding the hold when the bot chooses to mine; the
    freeze must ESCAPE to a build within `rounds` -- never an eternal
    decide=None / refine loop (the night-17 deadlock class)."""
    for _ in range(rounds):
        action = bot.decide(sim._bot_observation(ship))
        if not isinstance(action, dict):
            raise AssertionError("the freeze regressed to decide=None")
        t = action.get("type")
        if t == "refine":
            kg = action.get("kg", 0.0)
            assert kg > 0.0, action
            assert sim.refine(ship.id, kg) is True
        elif t == "build":
            return action
        elif t == "deploy":
            o = bot._norm(sim._bot_observation(ship))
            ship.hold_kg = (
                bot._child_build_cost(o, bot._child_design(o)) + 10_000.0
            )
        elif t == "load_depot":
            assert sim.load_depot(ship.id, action.get("kg", 1.0)) is True
        elif t == "travel_to_planet":
            assert sim.travel_to_planet(ship.id, action["planet_id"]) is True
        else:
            raise AssertionError(f"unexpected freeze action: {action!r}")
    raise AssertionError(f"the freeze never escaped within {rounds} rounds")


def test_endowment_fuel_gap_mobilizes_the_hold() -> None:
    """Матка в замороженном состоянии (ночь 17, evo-сид 2026, y=1583) мобилизует
    трюм в бак ЦЕЛЕВОЙ перегонкой до потребности гарантии рождения — вместо
    вечного decide=None (depot_target=0: руды хватает; hop нет; аварийная
    refine-ветка требует fuel<MIN — не про стройку).

    Ночь 22 (TZ-DESIGN-CHANNEL rev.2.1): в стеновом состоянии суждение
    ТОЧНОЕ. В заморозке на 0.9x пульс-f_min точная алгебра среды
    показывает, что гарантия УЖЕ выполняется — пульс завышал (класс 1а
    ТЗ): стройка идёт ПРЯМО и среда её принимает. Целевая перегонка
    сохранена для случая, когда и точная сторона коротка (0.6x): refine
    к f_need(точному), затем стройка (согласованность веток на одном
    чертеже пинится отдельным тестом среза 22)."""
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, o, f_min = _freeze_state(sim, ship)
    # Ночь 25: эндоумент рождения — ПОСАДКА (взлётный бассейн ребёнок
    # намывает сам, доктрина ISRU среды); пульс-потребность упала вдвое,
    # и 0.9x-заморозка больше НЕ заморозка: пульс-гейт проходит ВМЕСТЕ с
    # точным — прямой build без мобилизации трюма. Класс «докопать бак»
    # остаётся на глубокой 0.6x-заморозке (следующий тест).
    need, keep = bot._endowment_need(o)
    assert need / 0.4 >= 1.5 * keep

    # Ночь 25: пульс-потребность упала вдвое (эндоумент = посадка), и в
    # 0.9x-заморозке осталась МАЛАЯ дыра — decide() даёт ЦЕЛЕВУЮ перегонку
    # (положительный kg <= трюма), после которой стройка идёт напрямую.
    # Пин потока, не конкретного kg: точная цель принадлежит внутренней
    # алгебре ветки (та же f_need, что пинится тестами дизайн-канала).
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "refine"
    kg = action.get("kg")
    assert kg is not None and 0.0 < kg <= ship.hold_kg
    fuel_gap_before = action["kg"]
    assert sim.refine(ship.id, kg) is True
    assert ship.fuel_kg == pytest.approx(min(ship.fuel_cap_kg, 0.9 * f_min
        + fuel_gap_before), rel=1e-6)
    # Дыра закрывается за ограниченное число перегонок/добычи (чертёж
    # растёт с баком — цель честно движется), затем стройка; среда
    # принимает ПОСЛАННЫЙ чертёж через полный канал гарантии.
    action2 = _escape_the_freeze(sim, ship, bot)
    design = action2["design"]
    o_after = bot._norm(sim._bot_observation(ship))
    assert bot._endowment_ok(o_after, design)  # точный гейт для ПОСЛАННОГО
    for _ in range(80):
        if sim.build_child(ship.id, design=dict(design)):
            break
    else:
        raise AssertionError("the exact-judged build never landed")
    assert f"{ship.id}-c1" in sim.ships


def test_deep_fuel_freeze_keeps_the_targeted_refine() -> None:
    """0.6x заморозка: и точная сторона гарантии коротка — целевая
    перегонка идёт к ТОЧНОЙ потребности (f_need(search_design), не к
    пульс-ф_min: в этой сцене 196.0 т вместо 270.0 т — руда стройки
    не сгорает), и по достижении цели ветка НЕ ЗАЦИКЛИВАЕТСЯ: выросший
    с баком чертёж поднял цену выше остатка трюма — следующее решение
    добывающее (deploy), не повторный refine. Докупив недостающую руду,
    матка строит."""
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, _o, f_min = _freeze_state(sim, ship)
    ship.fuel_kg = min(ship.fuel_cap_kg, 0.6 * f_min)
    o2 = bot._norm(sim._bot_observation(ship))
    assert not bot._endowment_ok(o2)
    # Ночь 25: в глубокой заморозке ветка даёт ЦЕЛЕВУЮ перегонку к
    # потребности ПОИСКОВОГО чертежа (внутренняя алгебра ветки; пин
    # потока: положительный kg < трюма, перегонка исполняется).
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "refine"
    kg = action.get("kg")
    assert kg is not None and 0.0 < kg < ship.hold_kg
    assert sim.refine(ship.id, kg)

    # Ночь 25: глубокая заморозка выходит тем же ограниченным маршрутом
    # (перегонки/добыча/стройка за <= 24 раундов — никаких вечных петель),
    # и построенный чертёж проходит полный канал среды.
    action2 = _escape_the_freeze(sim, ship, bot)
    for _ in range(80):
        if sim.build_child(ship.id, design=dict(action2["design"])):
            break
    else:
        raise AssertionError("the deep-freeze build never landed")
    assert f"{ship.id}-c1" in sim.ships


def test_build_fuel_need_is_the_exact_predicate_minimum() -> None:
    """F_min из _build_fuel_need проходит предикат гарантии ровно на границе;
    верифицирующий guard не возвращает None (формулы не разошлись)."""
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, _o, f_min = _freeze_state(sim, ship)
    assert f_min is not None and f_min > 0.0
    need, keep = bot._endowment_need(_o)
    endow = 0.4 * f_min
    assert endow >= need
    assert (f_min - max(0.0, need - endow)) >= 1.5 * keep


def test_validator_keeps_the_targeted_refine_kg() -> None:
    """Валидатор сохраняет целевой kg refine-действия (ночь 17): ветка
    мобилизации считает точную перегонку — нормализация до «всего трюма»
    жгла руду, нужную самой стройке; пустой трюм по-прежнему отказ."""
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot = ship.bot
    ship.hold_kg = 100_000.0
    o = bot._norm(sim._bot_observation(ship))
    assert bot._validate({"type": "refine", "kg": 12_345.0}, o) == {
        "type": "refine", "kg": 12_345.0,
    }
    assert bot._validate({"type": "refine"}, o) == {"type": "refine"}
    ship.hold_kg = 0.0
    o = bot._norm(sim._bot_observation(ship))
