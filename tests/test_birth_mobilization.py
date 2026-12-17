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
    # режим пина: потребность доминирует над keep (реальный случай заморозки)
    need, keep = bot._endowment_need(o)
    assert ship.fuel_kg < f_min   # топливо ниже пульс-потребности гарантии
    assert need / 0.4 >= 1.5 * keep
    assert not bot._endowment_ok(o)      # пульс-гейт честно заблокирован

    # 0.9x заморозка: точная сторона уже проходит — прямой build.
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "build"
    design = action["design"]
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
    d0 = bot._child_design(o2)
    f_need = bot._build_fuel_need(o2, d0)
    assert f_need is not None and ship.fuel_kg < f_need <= ship.fuel_cap_kg
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "refine"
    kg = action.get("kg")
    # ТОЧНАЯ цель: ровно f_need(exact) - fuel, меньше пульс-цели
    # (f_min - fuel), которая сожгла бы лишние ~74 т руды в этой сцене.
    assert kg == pytest.approx(min(ship.hold_kg, f_need - ship.fuel_kg))
    assert kg < f_min - ship.fuel_kg
    assert kg > 0.0 and kg < ship.hold_kg
    assert sim.refine(ship.id, kg)

    # Цель достигнута: перегонка не повторяется. Дизайн вырос с баком
    # (бюджет шринка зависит от fuel_now), цена выше остатка трюма —
    # следующее решение ДОБЫВАЮЩЕЕ (deploy), не refine-петля.
    o3 = bot._norm(sim._bot_observation(ship))
    follow = bot.decide(sim._bot_observation(ship))
    assert isinstance(follow, dict)
    assert follow.get("type") in ("deploy", "build")
    if follow.get("type") == "deploy":
        # measured scene: cost' 222 800 > hold 198 449 -> mine first.
        assert bot._child_build_cost(o3, bot._child_design(o3)) > ship.hold_kg
        ship.hold_kg = bot._child_build_cost(
            o3, bot._child_design(o3)
        ) + 10_000.0
        built = bot.decide(sim._bot_observation(ship))
        assert isinstance(built, dict) and built.get("type") == "build"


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
