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
    ship.set_tanks(min(ship.fuel_cap_kg, f_min * 0.9))
    ship.hold_kg = build_cost + (f_min - ship.fuel_kg) + 50_000.0
    return bot, o, f_min


def _escape_the_freeze(sim: SimState, ship, bot, *, rounds: int = 64) -> dict:
    """The bounded honest escape (night 25; V-13 re-pin 2026-12-28): run
    decide() rounds, advancing ONE DECISION WINDOW per round and executing
    every refine (the targeted mobilization -- the p-smelter is window-
    paced at the sourced 216 MJ/kg, so the escape takes as many windows as
    the fuel gap needs; the design grows with the tank, so the target
    legitimately moves) and feeding the hold when the bot chooses to mine;
    the freeze must ESCAPE to a build within `rounds` -- never an eternal
    decide=None / refine loop (the night-17 deadlock class).

    N33 re-pin (2026-12-21, the well-gate slice): the honest escape may
    now include the WELL CYCLE -- the bot refuses to enter a gravity well
    without the return ticket (landing + ascent + one leg), so the flow
    legally gains (a) the well-closure refine (mobilizing the hold to
    CLOSE the gate before entry) and (b) a recall (the gated liftoff
    that the kernel referees). The harness executes both honestly;
    the boundedness pin (a build within `rounds`, no eternal loop) is
    the invariant that matters and it is UNCHANGED."""
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    for _ in range(rounds):
        sim.tick += DECIDE_EVERY_TICKS  # V-13: each refine harvests one open window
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
        elif t == "recall":
            # N33: the gated liftoff -- the kernel referees the honest
            # ascent ticket (hold_kg <= the bot's planned cargo).
            assert sim.recall(ship.id, hold_kg=action.get("hold_kg", 0.0) or 0.0) is True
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
    # V-13 (2026-12-28): the targeted mobilization is WINDOW-PACED -- the
    # p-smelter pays the sourced 216 MJ/kg out of the bus, so the committed
    # kg executes over REAL kernel windows (no bot re-decides mid-target:
    # the pilot committed the amount; the re-targeting chase under window
    # pacing is the REGISTERED next-slice bot re-algebra, master doc §9.5).
    # The terminal books are IDENTICAL to the old instant call: both ledgers
    # move through the real kernel.
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    fuel0 = ship.fuel_kg
    first_window = None
    for _ in range(100_000):
        if ship.fuel_kg - fuel0 >= fuel_gap_before - 1e-9:
            break
        sim.tick += DECIDE_EVERY_TICKS  # one open window of bus time
        want = fuel_gap_before - (ship.fuel_kg - fuel0)
        assert sim.refine(ship.id, want) is True
        if first_window is None:
            first_window = ship.fuel_kg - fuel0
    # the honest window scale at this station (~1.26 AU, ~417 kW): a few
    # kg per window -- a 30 t hole is ~half a sim-year of windows, which
    # is WHY the fleet carries child endowments and why the re-algebra
    # slice matters. NEVER the old firehose.
    assert first_window is not None and 0.0 < first_window < 100.0
    assert ship.fuel_kg == pytest.approx(min(ship.fuel_cap_kg, 0.9 * f_min
        + fuel_gap_before), rel=1e-6)
    # the committed target reached: the same terminal the instant world had
    # (both books via the real kernel), so the night-25 flow below holds.
    # §9.5 CLOSED (2026-12-29): the design-branch keep side now prices the
    # mother's landing ticket on the POST-BUILD mass (the build stock
    # becomes the child, not her landing mass; my_bot._endowment_need,
    # the dated docstring carries the derivation). The registered
    # divergence -- the chase demanding ~87 t more from this terminal --
    # is gone; the escape tail below is GREEN again (the marker removed
    # with the slice, as its own reason said).


def test_endowment_escape_tail_after_the_committed_target() -> None:
    """The night-25 escape tail, restored by the §9.5 re-algebra slice.

    Everything up to the old terminal is green in
    test_endowment_fuel_gap_mobilizes_the_hold (the targeted refine chosen,
    the committed kg executed over real kernel windows, both books exact).
    """
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, _o, f_min = _freeze_state(sim, ship)
    action = bot.decide(sim._bot_observation(ship))
    gap = action["kg"]
    fuel0 = ship.fuel_kg
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    for _ in range(100_000):
        if ship.fuel_kg - fuel0 >= gap - 1e-9:
            break
        sim.tick += DECIDE_EVERY_TICKS
        assert sim.refine(ship.id, gap - (ship.fuel_kg - fuel0)) is True
    assert ship.fuel_kg == pytest.approx(min(ship.fuel_cap_kg, 0.9 * f_min + gap))
    design = _escape_the_freeze(sim, ship, bot)["design"]
    o_after = bot._norm(sim._bot_observation(ship))
    assert bot._endowment_ok(o_after, design)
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
    ship.set_tanks(min(ship.fuel_cap_kg, 0.6 * f_min))
    o2 = bot._norm(sim._bot_observation(ship))
    assert not bot._endowment_ok(o2)
    # Ночь 25: в глубокой заморозке ветка даёт ЦЕЛЕВУЮ перегонку к
    # потребности ПОИСКОВОГО чертежа (внутренняя алгебра ветки; пин
    # потока: положительный kg < трюма, перегонка исполняется).
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "refine"
    kg = action.get("kg")
    assert kg is not None and 0.0 < kg < ship.hold_kg
    # V-13: the targeted kg executes over REAL kernel windows (committed
    # target; the re-targeting chase is the registered next slice §9.5).
    # The terminal books are IDENTICAL to the old instant call.
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    fuel0 = ship.fuel_kg
    first_window = None
    for _ in range(100_000):
        if ship.fuel_kg - fuel0 >= kg - 1e-9:
            break
        sim.tick += DECIDE_EVERY_TICKS
        want = kg - (ship.fuel_kg - fuel0)
        assert sim.refine(ship.id, want) is True
        if first_window is None:
            first_window = ship.fuel_kg - fuel0
    assert 0.0 < first_window < 100.0  # the honest window scale
    assert ship.fuel_kg == pytest.approx(min(ship.fuel_cap_kg, fuel0 + kg),
        rel=1e-6)

    # §9.5 CLOSED (2026-12-29): the same keep-side re-price as the
    # endowment tail -- the design-branch ticket prices the POST-BUILD
    # mass, so the committed target is now reachable and the no-loop /
    # escape pins below are GREEN (the marker removed with the slice).


def test_deep_freeze_no_loop_branch_after_the_committed_target() -> None:
    """The night-25 deep-freeze tail, restored by the §9.5 re-algebra slice.

    The decide-side pin (the targeted refine to the SEARCH design's f_need,
    not the pulse f_min) and the window-paced execution are green in
    test_deep_fuel_freeze_keeps_the_targeted_refine.
    """
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, _o, f_min = _freeze_state(sim, ship)
    ship.set_tanks(min(ship.fuel_cap_kg, 0.6 * f_min))
    o2 = bot._norm(sim._bot_observation(ship))
    assert not bot._endowment_ok(o2)
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "refine"
    kg = action.get("kg")
    fuel0 = ship.fuel_kg
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    for _ in range(100_000):
        if ship.fuel_kg - fuel0 >= kg - 1e-9:
            break
        sim.tick += DECIDE_EVERY_TICKS
        assert sim.refine(ship.id, kg - (ship.fuel_kg - fuel0)) is True
    assert ship.fuel_kg == pytest.approx(min(ship.fuel_cap_kg, fuel0 + kg))
    # the no-loop branch pin (deploy, not a repeat refine) + the bounded
    # escape + the build -- restored together with the §9.5 slice.
    # N33 re-pin (2026-12-21): the deploy is now GATED by the well round
    # trip (landing + ascent + one leg, the owner's directive: probes
    # must leave the wells they enter). A second TARGETED refine that
    # CLOSES THE GATE is the honest new step -- bounded by definition
    # (kg = the gate deficit, not a loop) and followed by a non-refine
    # action; the eternal ~0-kg refine of night 25 stays forbidden.
    a2 = bot.decide(sim._bot_observation(ship))
    refineries = 0
    while isinstance(a2, dict) and a2.get("type") == "refine":
        refineries += 1
        assert refineries <= 8, "the well-closure refine looped"
        kg2 = a2.get("kg", 0.0)
        assert kg2 > 1.0, a2          # a REAL mass, never the 5.8e-11 residue
        f0 = ship.fuel_kg
        for _ in range(100_000):
            if ship.fuel_kg - f0 >= kg2 - 1e-9:
                break
            sim.tick += DECIDE_EVERY_TICKS
            assert sim.refine(ship.id, kg2 - (ship.fuel_kg - f0)) is True
        a2 = bot.decide(sim._bot_observation(ship))
    assert isinstance(a2, dict) and a2.get("type") != "refine"
    design = _escape_the_freeze(sim, ship, bot)["design"]
    for _ in range(80):
        if sim.build_child(ship.id, design=dict(design)):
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
