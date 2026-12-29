"""Бот-пилот для симулятора зондов фон Неймана (v3).

Один файл, только stdlib, без random/time/os/файлов/сети/потоков. Стратегия
детерминирована: единственная случайность — множитель 2–8% к цели на общем складе
для нескольких маток, и разыгрывается он только через rng из конструктора.

Стратегия (кратко):
  * корневой зонд («матка») добывает руду там, где богато, и строит копии,
    пока во флоте есть место; несколько маток на одном складе не мешают друг
    другу: цель каждой случайно чуть отличается, очередь честная;
  * каждая копия по своей родословной получает роль «первопроходца» и звезду
    по модулю числа звёзд каталога (birth_idx % N): пропуски исключены,
    дубли — резерв; внуки, рождённые колонистами у чужих звёзд, — вторая
    волна, расходящаяся дальше (фикс раздачи 2026-12-03);
  * первопроходец копит топливо на межзвёздный перелёт (цена — из меню
    среды: ступенчатый Циолковский, PHYS stage 4) и летит к богатейшей
    планете своей звезды; груз, мешающий старту, уходит в потомка, а если
    строить некуда — сбрасывается (jettison, честный вывод массы);
  * пониженный пионер возвращается в роль первопроходца, как только перелёт
    снова влезает в бак; если же бак мал даже пустым — работает в системе:
    разведывает непосещённые планеты, добывает и строит;
  * топливо проверяется ДО предложения перелёта; после отказа not_enough_fuel
    зонд идёт копать, запас на перелёт растёт, после двух отказов цель меняется;
  * сколько сидеть на планете, решается из потребности (руда на стройку +
    топливо на следующий шаг с учётом 40%, уходящих потомку), а не по порогу;
    если чужой recall раз за разом забирает склад раньше — перелетаем;
  * правила симулятора (что заполняет recall раньше — бак или трюм; платит
    ли родитель топливом за стройку) выводятся по наблюдениям и попадают в план.
"""

import math

# P1-T1 (approved ТЗ 2026-12-08): the year constant lives in core/si.py; the
# repository copy of the bot imports it instead of keeping a private literal
# copy that could drift from the sim's calendar convention. This is the ONLY
# vnp_sim import in the bot file — the bot itself stays stdlib-only logic.
from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICKS_PER_YEAR

# --- Константы мира (ТЗ §5–§6; директива 2026-12-04: тонnage-масштаб) ---
DRY_KG = 120_000.0             # сухая масса корабля, кг (>=100 t)
UE_KMS = 40.0                  # nuclear-pulse: скорость истечения, км/с
CRUISE_SYS_KMS = 8.0           # крейсерская внутри системы, км/с
CRUISE_STAR_KMS = 30.0         # крейсерская межзвёздная, км/с
HOLD_CAP_KG = 200_000.0         # трюм, кг
FUEL_CAP_KG = 450_000.0        # бак, кг
# Руда на копию: сумма масс компонент потомка x коэффициент потерь
# (1.25). Точная цена приходит в наблюдении (genome.build_cost_kg);
# это запасное значение для старых версий протокола.
BUILD_COST_KG = 150_000.0      # руда на копию, кг
# Директива владельца 2026-12-03: лимит 12 = тупик воспроизводства (3 матки +
# 9 детей — и стройки навсегда останавливаются). Директива владельца
# 2026-12-10: лимит поднят до 1000 — потолок популяции фон-Неймана задаётся
# ресурсами (руда/топливо), а не политикой пилота (журнал ночи 2: стазис
# ships=24 при снятом сим-потолке — пилот сам не тратил попытки).
FLEET_LIMIT = 1000
CHILD_FUEL_SHARE = 0.4         # доля топлива родителя, уходящая потомку
TICKS_PER_POLL = 60
POLLS_PER_YEAR = TICKS_PER_YEAR // TICKS_PER_POLL

MIN_FUEL_KG = 70_000.0         # мобильный запас: ~2 перелёта внутри системы
POOR_RICH = 0.7                # планета с resource_rich ниже — «бедная»
RICH_GAIN = 1.5                # перелетать ради добычи только на настолько же более богатую
MAX_STAY_POLLS = 3 * POLLS_PER_YEAR   # предельный срок одного сидения на планете (3 года)
STALL_POLLS = 24 * 30                  # 30 суток без роста склада — ровер, похоже, застрял
# N33 (каденц-баг): оба бэкстопа выше — В ОПРОСАХ (часовых при
# реальном времени), но warp даёт лишь ~4 опроса за 3.8 года: замерший
# склад ждал 684 года, предельный срок — 25 000. Те же ФИЗИЧЕСКИЕ
# длительности в тиках среды (каденц-независимо):
MAX_STAY_TICKS = MAX_STAY_POLLS * DECIDE_EVERY_TICKS      # 3 года
STALL_TICKS = STALL_POLLS * DECIDE_EVERY_TICKS           # 30 суток
# Честный сигнал от собственного ровера (телеметрия, не истина мира): Broker
# «месторождения в памяти кончились» — pilот уводит корабль, не дожидаясь,
# пока склад замрёт (фикс 2026-12-04: warp-огрубление оставляло флот на
# выработанной планете).
ROVER_IDLE_POLLS = 3
EPS_KG = 1_000.0               # абсолютный запас сверх расчётной стоимости перелёта
ROVER_BUILD_KG = 7_500.0       # цена печати ровера из трюма (6 т x 1.25 — тонаж 2026-12-04)
ROVER_BODY_KG = 6_000.0         # зеркала BODY_MASS_KG среды: ровер возвращается
                               # в сухие книги при recall (ночь 25: билет
                               # поднимаемого трюма обязан это учитывать)

_K_SYS = math.exp(2.0 * CRUISE_SYS_KMS / UE_KMS) - 1.0     # ≈ 0.4918
_K_STAR = math.exp(2.0 * CRUISE_STAR_KMS / UE_KMS) - 1.0   # ≈ 3.4817

# --- EVO-V1: физика берётся из наблюдения, а не из этих констант ---
# Зонд поколения 1 летает на nuclear-thermal (существующая техника, ТЗ
# владельца 2026-12-12), поэтому константы выше остаются значением по
# умолчанию. Потомок может родиться с другим двигателем и другой схемой
# ступеней — тогда стоимость перелёта считается по ЕГО у.
CRUISE_STAR_BY_ENGINE = {
    "chemical": 3.5,
    "electric-ion": 40.0,
    "nuclear-thermal": 8.0,
    "nuclear-pulse": 30.0,
    "fusion": 110.0,
}
# Приоритет эволюции: насколько ценен каждый следующий двигатель.
# REALISM 2026-12-12: electric-ion — топливно-дешёвый, но тяга ~Н: такой
# потомок не сядет и не взлетит (орбитальный класс), поэтому на ничьей
# рейтинга он проигрывает ядерной тепловой связке; 15% исследовательской
# доли всё равно пробует его (честная селекция отберёт сама).
ENGINE_DESIREE = {
    "fusion": 4,
    "nuclear-pulse": 3,
    "nuclear-thermal": 2,
    "electric-ion": 1,
    "chemical": 0,
}
# Двигатель по умолчанию (поколение 1), если наблюдение ничего не сказало.
DEFAULT_ENGINE = "nuclear-thermal"


def _k_cost(dv_kms, ue_kms):
    """Множитель Циолковского (m_fuel/m_final) для бюджет Δv при данной у."""
    ue = _num(ue_kms, UE_KMS) or UE_KMS
    if ue <= 0.0:
        return float("inf")
    try:
        return math.exp(max(0.0, _num(dv_kms)) / ue) - 1.0
    except OverflowError:
        return float("inf")


# Скорость истечения по семейству двигателя (км/с) — для оценки ЧУЖОГО
# чертежа: у ребёнка может быть другой двигатель, чем у этого зонда.
UE_BY_ENGINE = {
    "chemical": 4.42,
    "electric-ion": 41.1,
    "nuclear-thermal": 8.72,
    "nuclear-pulse": 40.0,
    "fusion": 110.0,
    # V-12 (2026-12-29): the rover's own Pewee row (the hygiene gate
    # syncs every roster mirror; the bot's SHIP design ladders stay the
    # five mission families -- the row exists for _ue_of completeness).
    "ntp-pewee": 8.28662,
}


def _ue_of(engine_name):
    """ue (км/с) двигателя по имени; неизвестный — как у nuclear-pulse."""
    return UE_BY_ENGINE.get(str(engine_name), UE_KMS)


# Двигатели по возрастанию у (для пессимистичной оценки потомка).
_ENGINE_BY_UE = (
    "chemical",
    "nuclear-thermal",
    "nuclear-pulse",
    "electric-ion",
    "fusion",
)

# --- PHYS stage 10: открытая физика поверхностного старта -----------------
# Тяга одного модуля по семейству (кН) и масса модуля (кг) — те же таблицы,
# что у среды (propulsion.ENGINES, engineering/probe.ENGINE_MODULE_KG).
# Чертёж — ПРЕДЛОЖЕНИЕ: среда валидирует его по тем же формулам (firewall),
# поэтому бот обязан считать по тем же открытым константам, иначе будет
# стабильно предлагать нежизнеспособные стеки.
ENGINE_THRUST_KN = {
    "chemical": 2230.0,
    "electric-ion": 0.0033,
    "nuclear-thermal": 4440.0,
    "nuclear-pulse": 3000.0,
    "fusion": 4000.0,
    "ntp-pewee": 111.0,
}
ENGINE_MODULE_MASS_KG = {
    "chemical": 3_525.0,
    "electric-ion": 5_000.0,
    "nuclear-thermal": 32_000.0,
    "nuclear-pulse": 18_000.0,
    "fusion": 24_000.0,
    "ntp-pewee": 760.0,
}
# Гравпотери прожигов (те же class-B калибровки, что в propulsion): средний
# синус тангажа программы подъёма K ~ 0.2, посадочной программы ~ 0.25
# (Аполлон: ~2.0 км/с на ~1.7 км/с идеала при T ~ 1.85). Ниже T = 1 — K
# подмешивается к hover-физике; потолки кратности — 3.0x и 2.0x.
ASCENT_K = 0.2
LANDING_K = 0.25
ASCENT_MULT_CAP = 3.0
LANDING_MULT_CAP = 2.0
TWR_FILL_MIN = 1.15          # топливопровод не лъёт выше этого T (как у среды)
TWR_DESIGN = 1.30            # проектный запас тяговооружённости стека потомка
CLUSTER_MAX = 30             # модулей в кластере (зеркало ENGINE_CLUSTER_MAX
                             # среды, ночь 25: 3 -> 30 на реальных кластерах --
                             # N1 несла 30 двигателей, Saturn V пять F-1;
                             # реальный band среда публикует в design_limits)
# Замыкание корпуса (design_limits.cluster_ref среды; дубликат для старых
# протоколов): шина масштабируется линейно от референс-зонда.
BUS_REF_TOTAL_KG = 58_720.0
REF_DRY_KG = 120_000.0
REF_ROVER_KG = 12_000.0
TANK_KG_PER_PROP_KG = 23_786.0795 / 450_000.0  # обечайка на кг топлива (линейный фит)

# --- TZ-DESIGN-CHANNEL (ночь 22): зеркала и сетка поиска ------------------
# Зеркала существующих констант среды (паттерн дубликатов модуля: значения
# сверяются пинами; единый источник — среда):
# мутация ±10% поверх КАЖДОГО предложенного чертежа (genome.py
# HARDWARE_MUTATION_SIGMA) — шеврон V4 держит его в баке ребёнка;
DESIGN_MUTATION_SIGMA = 0.10
# сборочные ворота ДО гарантии рождения (engineering/probe.py
# PROBE_MISSION_DV_KMS): собранный стек обязан уметь 20 км/с, иначе
# design_invalid:delta_v_short навсегда (живая сцена sol-p2, rev.2 ТЗ);
DESIGN_MISSION_DV_KMS = 20.0
# Сетка поиска (именованные, БЕЗ физического смысла — численный грид;
# все физические коэффициенты внутри V1-V6 — существующие константы):
DESIGN_DRY_STEP = 0.8       # сухая масса за ступень лесенки (need −20-36%/rung)
DESIGN_DRY_RUNGS = 12       # покрывает log(320т/112т)/log(0.8) с запасом
DESIGN_TANK_UP_STEP = 1.25  # бак ребёнка вверх: V4 (need <= бак)
DESIGN_TANK_DOWN_STEP = 0.8 # бак вниз: легче обечайка -> ниже пол кластера
DESIGN_TANK_RUNGS = 3       # в каждую сторону (<= 7 значений phi)


FAILURES = ("not_in_orbit", "not_landed", "already_there", "invalid_target",
            "not_enough_fuel", "not_enough_mass", "fleet_limit", "no_rover_aboard",
            "drone_refused", "rover_not_deployed", "nothing_to_jettison",
            "engine_worn_out", "drive_serviceable", "nothing_to_load",
            # PHYS stage 10: honest surface burns + the birth guarantee.
            "too_heavy_to_lift", "landing_impossible", "child_stranded",
            # TZ-SIM-DEEPENING §21 (N40): the ascent return-program gate.
            "ascent_would_strand")

RULE_UNKNOWN, RULE_FUEL_FIRST, RULE_HOLD_FIRST, RULE_INDEPENDENT = 0, 1, 2, 3


def _num(value, default=0.0):
    """Число из наблюдения (или default): NaN/inf/мусор не проходят."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v or v in (float("inf"), float("-inf")):
        return default
    return v


class Bot:
    def __init__(self, ship_id: str, intel: dict, rng, genome=None) -> None:
        self.ship_id = str(ship_id)
        self.rng = rng  # единственный допустимый источник случайности; используется только для race_cut
        # EVO-V1: собственный чертёж корабля. Симулятор передаёт его сюда (и в
        # каждое наблюдение); если бота запустили без генома — работаем с
        # константами поколения 1, поведение не меняется.
        self.genome0 = genome if isinstance(genome, dict) else {}
        self.ue = _num(self.genome0.get("exhaust_velocity_kms"), UE_KMS) or UE_KMS
        self.dry = _num(self.genome0.get("dry_kg"), DRY_KG) or DRY_KG
        self.stages = max(1, int(_num(self.genome0.get("stages"), 1) or 1))
        self.cruise_star = CRUISE_STAR_BY_ENGINE.get(
            str(self.genome0.get("engine", "")), CRUISE_STAR_KMS
        )
        self.tech = 2                # открытое технологическое поколение флота
        self.targets = {}            # planet_id -> оценка перелёта из наблюдения
        # Performance (2026-12-12, instructions.md #35): bounded memos for the
        # two pure physics helpers (see _staged_fuel docstring) -- the decide
        # search repeats ~95% of the same arguments every window.
        self._staged_fuel_cache = {}
        self._surface_ticket_cache = {}
        # N36 (инструкция #35, класс фикса ночи 33): мемо максимального
        # подъёмного трюма. _liftable_hold_kg — ЧИСТАЯ функция своего
        # ключа (планета рождения g/v_orb, сухая с/без ровера, дизайн
        # ue/thrust/stages, ёмкость трюма) и стоит ~170 мс на вызов
        # (бисекция по грузу × 80-итерационный фикспойнт-билет ×
        # бисекция _staged_fuel — замер ночи 36: 70% стоимости решающего
        # цикла в орбитном режиме, ~510 мс на раунд на 3 ботов). Годами
        # орбитирования бот переспрашивает ОДНО И ТО ЖЕ каждый опрос —
        # теперь платит один раз на состояние. Ключ полный, результат
        # (включая None) идентичен, решения байт-в-байт.
        self._liftable_cache = {}
        self._liftable_missing = object()
        # EVO-V1: чертёж потомка. Симулятор присылает design_limits и
        # tech_unlocked в каждом опросе; без них — консервативные границы v3.
        self.design_limits = {
            # 400000 was a drift from the canonical genome ceiling (320 t,
            # universe/genome.py DRY_MAX); synced 2026-12-17 -- bit-neutral
            # for decisions: _child_design clamps dry_hi by the parent's
            # hold budget (<= 276.4 t) before any proposal.
            "stages": [1, 5], "dry_kg": [100_000.0, 320_000.0],
            "rover_count": [1, 4],
            "fuel_frac": [0.35, 1.6], "hold_frac": [0.35, 2.0],
            # N46 (canon §17.4): the complement's ZBO cooler band. The
            # stdlib-only contract forbids imports, so this is a COPY of the
            # sim's [0, DRONE_ZBO_MAX] -- the dry_kg mirror rule; the pin
            # (test_repo_hygiene) catches drift. The bot does not propose
            # the field yet (E-routing is a later party); the band rides
            # along so a future design walk sees honest bounds.
            "rover_zbo_coolers": [0, 1],
        }
        self.tech_unlocked = {"chemical": True, "electric-ion": True,
                              "nuclear-thermal": True,
                              "nuclear-pulse": False, "fusion": False}
        # память корабля (живёт, пока жив этот экземпляр) — заводим до разбора данных,
        # чтобы конструктор не мог упасть: любой мусор в id/intel даёт безопасные значения
        self.birth = None            # снимок первого опроса
        self.role = None             # mother | pioneer | local | colonizer
        self.target_star = None      # звезда первопроходца
        self.r_est = 1               # оценка числа корневых зондов
        self.visited = []            # планеты, где уже были (список — ради стабильного порядка)
        self.bad_targets = {}        # planet_id -> счётчик отказов (>= 2 — цель пропускается)
        self.slow_planet = None      # планета, где склад не растёт
        # N60-A (канон §28.2а): выученные МЁРТВЫЕ КОЛОДЦЫ — переживают вылет
        # (slow_planet сбрасывается при смене планеты, знание «посадочной
        # программы нет» — нет). Снятие — только живой посадкой.
        self.dead_wells = set()
        self.margin = 1.0            # множитель к расчётной стоимости перелёта (растёт после not_enough_fuel)
        self.rule = RULE_UNKNOWN     # что заполняет recall раньше: бак или трюм
        self.build_costs_fuel = None # платит ли родитель 40% топлива за стройку
        self.fuel_blocked = False    # пришёл not_enough_fuel — нужно копать
        self.no_rover = False        # симулятор ответил no_rover_aboard
        self.prev = None             # нормализованный прошлый опрос
        self.last_action = None
        self.polls = 0
        self.land_tick = None
        self.stall_ref = None
        self.drops = 0               # сколько раз чужой recall «обгонял» нас на складе этой планеты
        self.drop_level = None       # уровень склада перед последним просадом
        self.drop_planet = None
        self.contested = None        # планета, где склад забирают раньше нас
        self.race_cut = 0.0          # случайная скидка 2–8% к цели на общем складе (разыгрывается при высадке)
        self.quick = 0               # подряд идущие «мгновенные» recall после deploy
        self.bored = None            # планета, где чередование deploy/recall бессмысленно
        try:
            self.path, self.root_idx = self._parse_id(self.ship_id)
            self._load_intel(intel if isinstance(intel, dict) else {})
        except Exception:
            self.path, self.root_idx = None, -1
            try:
                self._load_intel({})
            except Exception:
                self.planets, self.planet_ids, self.by_id, self.by_star = [], set(), {}, {}
                self.star_pos, self.star_ly, self.star_ids = {}, {}, []

    # --- Карта и идентификаторы ---

    # --- Стоимость перелёта для ЭТОГО корабля (EVO-V1) ---
    # Формулы поколения 1 (разгон+торможение: (сухая+груз)·K) — здесь, в
    # методах класса: реальный зонд может унаследовать другой двигатель,
    # число ступеней и массу, поэтому множители считаются по бортовому
    # чертежу, а не по константам модуля (мёртвые модульные копии удалены
    # в ночь 19; git history хранит их).
    def _k_sys(self):
        return _k_cost(2.0 * CRUISE_SYS_KMS, self.ue)

    def _k_star(self):
        return _k_cost(2.0 * self.cruise_star, self.ue)

    def _hop_cost(self, hold_kg):
        return (self.dry + max(0.0, hold_kg)) * self._k_sys()

    def _cluster_thrust_n(self, o=None):
        """F-2 (канон §19.3, ночь 47): тяга СВОЕГО кластера, Н.

        Источники — только опубликованные факты: сперва наблюдение
        (имя семьи × смонтированные модули — самая свежая книга), затем
        геном (thrust_kn, иначе таблица × engines). Никаких новых
        физических чисел: все три источника — поля протокола/каталога.
        """
        if isinstance(o, dict):
            ship = o.get("ship")
            if isinstance(ship, dict):
                eng = str(ship.get("engine", ""))
                mods = max(1, int(_num(ship.get("modules_mounted"), 1.0) or 1))
                if eng in ENGINE_THRUST_KN and ENGINE_THRUST_KN[eng] > 0.0:
                    return ENGINE_THRUST_KN[eng] * 1000.0 * mods
        g = self.genome0 if isinstance(self.genome0, dict) else {}
        thr = _num(g.get("thrust_kn"), 0.0) * 1000.0
        if thr > 0.0:
            return thr
        return (
            ENGINE_THRUST_KN.get(str(g.get("engine", "")), 0.0)
            * 1000.0
            * max(1, int(_num(g.get("engines"), 1) or 1))
        )

    def _worlds_land_fuel(self, star_id, final_mass_kg, thrust_n, ue_kms, stages):
        """F-2 (канон §19.3): САМЫЙ ДЕШЁВЫЙ посадочный билет ПО МИРАМ
        звезды для данной конечной массы — базис ВОЗМОЖНОСТЕЙ (F-2:
        «может ли чертёж в принципе прибыть»). inf — НИ один мир не
        принимает стек (честный вердикт alpha-cen из §19.2). Зеркало
        kernel-land_ok по открытым фактам intel g/v_orb через существующее
        зеркало _surface_ticket; чистая функция аргументов; мемоизация —
        внутри _surface_ticket (ограниченная, N36).
        """
        best = float("inf")
        if thrust_n <= 0.0 or final_mass_kg <= 0.0 or ue_kms <= 0.0:
            return best
        for w in self.by_star.get(star_id, []):
            v_orb = _num(w.get("v_orb"), 0.0)
            g = _num(w.get("g"), 0.0)
            if v_orb <= 0.0 or g <= 0.0:
                continue
            tk = self._surface_ticket(
                final_mass_kg, v_orb, thrust_n, g, ue_kms, stages, "landing"
            )
            if tk is not None and tk[1] < best:
                best = tk[1]
        return best

    def _worlds_land_ticket(self, star_id, final_mass_kg, thrust_n, ue_kms, stages):
        """F-3 (канон §19.3): посадочный билет МИССИИ — богатейший
        ПРИЗЕМЛЯЕМЫЙ мир звезды (тот же приоритет «богатейший сначала»,
        что и _launch_planet — ребёнок целиться будет именно туда) с
        данным грузом. None — приземляемых миров нет (V7-отказ семьи).
        Ф-бронирование бронирует этот мир; F-2-базис возможностей
        (min-билет) остаётся отдельным шовом — бронирование не ниже
        возможностей по построению.
        """
        if thrust_n <= 0.0 or final_mass_kg <= 0.0 or ue_kms <= 0.0:
            return None
        best_key = None
        best = None
        for w in self.by_star.get(star_id, []):
            v_orb = _num(w.get("v_orb"), 0.0)
            g = _num(w.get("g"), 0.0)
            if v_orb <= 0.0 or g <= 0.0:
                continue
            tk = self._surface_ticket(
                final_mass_kg, v_orb, thrust_n, g, ue_kms, stages, "landing"
            )
            if tk is None:
                continue
            key = (-_num(w.get("rich"), 0.0), str(w.get("id", "")))
            if best_key is None or key < best_key:
                best_key, best = key, (w, tk)
        return best

    def _star_cost(self, hold_kg):
        """F-1 (канон §19.3, ночь 47): честный межзвёздный ВЫЕЗДНОЙ билет —
        СТУПЕНЧАТАЯ цена зеркала _staged_fuel (то же, что миссионный билет
        дизайн-канала) на СВОИХ фактах: dry+max(0,hold), 2·cruise_star, ue,
        stages. Заменяет одноступенчатый множитель дефектной эпохи
        ((dry+hold)·(e^(dv/ue)−1) — отравленный фолбэк 3.4–6.8× из §19.2,
        из-за которого пионеры с ОПЛАЧИВАЕМОЙ миссией демотировались
        вечно). Посадочный член композиции НЕ здесь: его складывают
        владельцы миссионного базиса (_star_ticket-фолбэк, F-2, V7) — это
        шов цены выезда, зеркало staged_fuel_for_dv по аргументам.
        """
        return self._staged_fuel(
            self.dry + max(0.0, hold_kg),
            2.0 * self.cruise_star,
            self.ue,
            self.stages,
        )

    def _max_cargo(self, margin):
        """F-1 (канон §19.3): ОБРАТНАЯ задача честного билета — максимум
        груза h, с которым ticket(dry+h)·margin ≤ cap. Бисекция по
        монотонной ступенчатой цене (свойство запинено матрицей N47-S1);
        одноступенчатая обратная формула эпохи дефекта была ОТРИЦАТЕЛЬНОЙ
        на геометрии ночи 46 (−57 992 кг «не везёт ничего»), хотя
        честная книга поднимает ~136 т.
        """
        cap = self.genome0.get("fuel_cap_kg", FUEL_CAP_KG)
        if cap is None or cap <= 0.0:
            return 0.0
        if self._star_cost(0.0) * margin > cap:
            return 0.0            # даже пустым не влезает
        hi = 1.0
        while self._star_cost(hi) * margin <= cap:
            hi *= 2.0
            if hi > 1e12:
                return float(cap)  # never reachable: the honest cap
        lo = 0.0                  # lo always fits
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if self._star_cost(mid) * margin <= cap:
                lo = mid
            else:
                hi = mid
        return lo

    def _cost_of(self, pid, hold_kg, inter):
        """Топливо на перелёт: сначала вердикт среды (меню целей), потом оценка.

        Среда считает бюджет по ступенчатому Циолковскому иWindow-ожиданию,
        поэтому её цифра точнее бортовой оценки; своя формула остаётся
        запасным вариантом для старых версий протокола без поля targets.
        """
        t = self.targets.get(pid)
        if t is not None and t["fuel"] != float("inf"):
            return t["fuel"]
        return (self._star_cost if inter else self._hop_cost)(hold_kg)

    def _affordable(self, pid, hold_kg, inter, fuel):
        """Влезает ли перелёт в бак: по меню среды или по своей оценке."""
        t = self.targets.get(pid)
        if t is not None:
            return t["ok"]
        return fuel + 1e-9 >= self._cost_of(pid, hold_kg, inter) * self.margin + EPS_KG

    def _load_intel(self, intel):
        self.planets = []
        for p in intel.get("planets") or []:
            if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not p["id"]:
                continue
            self.planets.append({
                "id": p["id"],
                "star": str(p.get("star_id", "")),
                "a": _num(p.get("a_au"), 0.0),
                "rich": _num(p.get("resource_rich"), 1.0),
                # GEO-5 (night 63): was this world's richness MEASURED (the
                # intel row carries a survey estimate) or is the 1.0 the
                # neutral PRIOR of an unsurveyed world? Under the legacy
                # verbatim card every row is measured -- the flag is
                # always True, every path byte-identical.
                "rich_measured": "resource_rich" in p,
                "temp": _num(p.get("temp_c"), 0.0),
                # PHYS stage 10 (design-for-mission): поверхностная гравитация
                # и скорость низкой орбиты — открытые факты мира (спека 2.1),
                # по ним мать считает честный старт и посадку потомка.
                "g": _num(p.get("gravity_ms2"), 0.0),
                "v_orb": _num(p.get("v_orb_ms"), 0.0),
            })
        self.planets.sort(key=lambda p: p["id"])
        self.planet_ids = set(p["id"] for p in self.planets)
        self.by_id = {p["id"]: p for p in self.planets}
        self.by_star = {}
        for p in self.planets:
            self.by_star.setdefault(p["star"], []).append(p)
        self.star_pos = {}
        self.star_ly = {}
        for s in intel.get("stars") or []:
            if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"]:
                continue
            sid = s["id"]
            if sid in self.star_pos:
                continue
            pos = s.get("position")
            xyz = None
            if isinstance(pos, (list, tuple)) and len(pos) == 3:
                xyz = [_num(x, None) for x in pos]
                if any(x is None for x in xyz):
                    xyz = None
            self.star_pos[sid] = xyz
            self.star_ly[sid] = _num(s.get("distance_ly"), None)
        for sid in self.by_star:
            if sid not in self.star_pos:
                self.star_pos[sid] = None
                self.star_ly[sid] = None
        self.star_ids = sorted(self.star_pos)

    @staticmethod
    def _parse_id(ship_id):
        """Родословная из id вида 'probe-03-c1-c2': путь (1, 2), номер корня 2 (с нуля).
        Если формат другой — path = None, дальше опираемся на gen."""
        parts = str(ship_id).split("-c")
        digits = ""
        for ch in reversed(parts[0]):
            if ch.isdigit():
                digits = ch + digits
            else:
                break
        root_idx = int(digits) - 1 if digits else -1
        path = []
        for tok in parts[1:]:
            if not tok.isdigit():
                return None, root_idx
            path.append(int(tok))
        return tuple(path), root_idx

    def _star_dist(self, a, b):
        pa, pb = self.star_pos.get(a), self.star_pos.get(b)
        if pa and pb:
            return math.sqrt(sum((x - y) ** 2 for x, y in zip(pa, pb)))
        da, db = self.star_ly.get(a), self.star_ly.get(b)
        if da is not None and db is not None:
            return abs(da - db)
        return 1.0

    def _other_stars(self, from_star):
        """Остальные звёзды от ближайшей к дальнейшей (масштаб расстояния важен лишь для порядка)."""
        others = [s for s in self.star_ids if s != from_star]
        others.sort(key=lambda s: (self._star_dist(from_star, s), s))
        return others

    # --- Наблюдение ---

    def _norm(self, obs):
        """Нормализованное наблюдение: числа приведены, отсутствующие поля не роняют логику."""
        raw = obs.get("ship") if isinstance(obs, dict) else None
        s = raw if isinstance(raw, dict) else {}
        # GEO-5 (ночь 63): СВЕЖИЙ survey-блок — сходящиеся оценки богатства
        # миров, которые флот уже обследовал (механизм PHASE-6 «сенсоры с
        # эффектом» оживает для ЖИВОГО пилота: строительство видело снимок
        # intel один раз). Ключ публикуется ТОЛЬКО под туманом — легаси
        # карта не несёт ключа, слияния нет, путь байт-идентичен.
        _survey = obs.get("world_survey") if isinstance(obs, dict) else None
        if isinstance(_survey, list):
            for _row in _survey:
                if not isinstance(_row, dict):
                    continue
                _p = self.by_id.get(str(_row.get("id")))
                if _p is None:
                    continue
                _p["rich"] = max(0.0, _num(_row.get("resource_rich"), _p["rich"]))
                _p["rich_measured"] = True
        # DRONE-F: ровер — отдельный аппарат. «Вдали» = rover_planet_id непуст
        # и НЕ текущая планета корабля; hop-меню ровера приходит из среды.
        rp = str(s.get("rover_planet_id", ""))
        rover_away = bool(rp) and rp != str(s.get("planet_id", ""))
        rover_info = s.get("rover") if isinstance(s.get("rover"), dict) else None
        ship = {
            "id": str(s.get("id", self.ship_id)),
            "state": str(s.get("state", "")),
            "star": str(s.get("star_id", "")),
            "planet": str(s.get("planet_id", "")),
            "hold": max(0.0, _num(s.get("hold_kg"))),
            "hold_cap": _num(s.get("hold_cap_kg"), HOLD_CAP_KG) or HOLD_CAP_KG,
            "fuel": max(0.0, _num(s.get("fuel_kg"))),
            "fuel_cap": _num(s.get("fuel_cap_kg"), FUEL_CAP_KG) or FUEL_CAP_KG,
            "depot": max(0.0, _num(s.get("depot_kg"))),
            "rover": bool(s.get("rover_available", True)),
            "rover_away": rover_away,
            "rover_planet": rp,
            "rover_info": rover_info,
            "gen": max(1, int(_num(s.get("gen"), 1.0))),
            "children": max(0, int(_num(s.get("children")))),
            "engine": str(s.get("engine", "")) or str(self.genome0.get("engine", "")),
            "dv_budget": _num(s.get("dv_budget_kms"), -1.0),
            "hops": max(0, int(_num(s.get("hops")))),
            # Бюджет посадки/взлёта от среды (бот API): у бота нет радиусов
            # планет, поэтому цена высадки и подъёма приходит в наблюдении.
            "landing_fuel": _num(s.get("landing_fuel_kg"), -1.0),
            "ascent_fuel": _num(s.get("ascent_fuel_kg"), -1.0),
            "can_land": s.get("can_land"),
            "can_ascend": s.get("can_ascend"),
            # N33 (директива владельца «зонды должны покидать Землю»):
            # СОВРЕМЕННЫЙ (пер-груз) билет взлёта. Полный трюм часто не
            # поднимается ВООБЩЕ (ascent_fuel -1/None), и старые ветки
            # мобилизации молча пропускали частично-подъёмный борт: зонд с
            # трюмом и растущим баком не рефайнил и замерзал на поверхности.
            "ascent_fuel_now": _num(s.get("ascent_fuel_partial_kg"), -1.0),
            "can_ascend_now": s.get("can_ascend_partial"),
            # N40 (TZ-SIM-DEEPENING §21): вердикты анти-странда от САМОГО ядра —
            # план взлёта (LANDED: would_strand/return_fuel_kg/hop_min) и блок
            # живого эпизода (ORBITING в странде). Бот читает ТОЛЬКО
            # опубликованные числа (зеркальная дисциплина одного источника);
            # отсутствующий блок (легаси-снимок) = None — прежнее поведение.
            "launch_plan": (
                s.get("launch_plan")
                if isinstance(s.get("launch_plan"), dict)
                else None
            ),
            "stranded": (
                s.get("stranded")
                if isinstance(s.get("stranded"), dict)
                else None
            ),
            # PHYS stage 7: состояние привода и цена его переборки.
            "engine_worn": bool(s.get("engine_worn", False)),
            "bus_wear": max(0.0, _num(s.get("bus_wear"))),
            "refit_cost": max(0.0, _num(s.get("refit_cost_kg"), -1.0)),
            # PHYS stage 11 (§16): часы наработки и паспорт — по ним видно
            # дефект стендовых испытаний (модуль рождается с часами > 0).
            "engine_hours": max(0.0, _num(s.get("engine_hours"), -1.0)),
            "engine_rated_hours": max(0.0, _num(s.get("engine_rated_hours"), -1.0)),
            # PHYS stage 12 (§15): отказ бьёт по конкретному модулю — бот
            # видит, сколько модулей ещё стреляют, и течь ли бак.
            "modules_ok": max(0, int(_num(s.get("modules_ok"), 0.0))),
            "modules_mounted": max(1, int(_num(s.get("modules_mounted"), 1.0))),
            # N55 (канон §24.3 п.1): живая ue борта (ядро публикует
            # ue_effective_kms с износом; до сих пор норм его ронял, и
            # keep-зеркало формы загрузки читало геномную/дефолтную ue —
            # 8.7 против 8.72, второй порядок, но зеркало обязано быть
            # точным). Бот-сторона только: ядро уже публикует поле.
            "ue_effective_kms": _num(s.get("ue_effective_kms"), -1.0),
            "tank_leak_pct": max(0.0, _num(s.get("tank_leak_pct"), 0.0)),
            # TZ-STAGE-OBJECTS slice 8: per-stage books of a DESIGNED stack
            # (family, cluster, alive modules, the book's max hours and the
            # family's passport). Uniform craft: the key is absent -- the
            # empty list keeps the legacy predicates byte-identical.
            # N27-C (program stage 5): each book also carries its mount
            # state, its explicit structural mass and the environment's own
            # `spent` read (B-2/N32: the stage's OWN live tank is empty --
            # the deficit rule drops it from every burn set, its structure
            # is dead mass) -- the spent-stage cycle below decides strictly
            # on these PUBLISHED fields. B-2 also publishes the live
            # `propellant_kg` per book (additive; the cycle does not branch
            # on it -- spent is the honest boolean the kernel computes).
            "stage_books": (
                [
                    {
                        "family": str(b.get("family", "")),
                        "state": str(b.get("state", "attached")),
                        "modules_mounted": max(0, int(_num(b.get("modules_mounted"), 0.0))),
                        "modules_alive": max(0, int(_num(b.get("modules_alive"), 0.0))),
                        "hours_max_h": max(0.0, _num(b.get("hours_max_h"), -1.0)),
                        "rated_hours_h": max(0.0, _num(b.get("rated_hours_h"), -1.0)),
                        "dry_kg": max(0.0, _num(b.get("dry_kg"), 0.0)),
                        "spent": bool(b.get("spent", False)),
                    }
                    for b in s.get("stage_books", [])
                    if isinstance(b, dict)
                ]
                if isinstance(s.get("stage_books"), list)
                else []
            ),
            # N27-C: the stack counts (in-tuple attached / carried / firing)
            # and the environment's OWN legality card for the stage verbs
            # (published for designed stacks only; the defaults keep every
            # uniform predicate byte-identical).
            "stages_attached": max(0, int(_num(s.get("stages_attached"), 0.0))),
            "stages_carried": max(0, int(_num(s.get("stages_carried"), 0.0))),
            "stages_firing": max(0, int(_num(s.get("stages_firing"), 0.0))),
            "stage_verbs": (
                s.get("stage_verbs")
                if isinstance(s.get("stage_verbs"), dict)
                else {}
            ),
        }
        # EVO-V1: чертёж приходит в каждом опросе — обновляем физику, чтобы
        # стоимость перелёта считалась по фактическому двигателю и ступеням,
        # а не по константам поколения 1.
        g = obs.get("genome") if isinstance(obs, dict) else None
        if isinstance(g, dict):
            self.genome0 = g
            self.ue = _num(g.get("exhaust_velocity_kms"), self.ue) or self.ue
            self.dry = _num(g.get("dry_kg"), self.dry) or self.dry
            self.stages = max(1, int(_num(g.get("stages"), self.stages) or self.stages))
            self.cruise_star = CRUISE_STAR_BY_ENGINE.get(
                str(g.get("engine", ship["engine"])), self.cruise_star
            )
        if isinstance(obs, dict):
            self.tech = max(0, int(_num(obs.get("tech_level"), self.tech)))
            # Лимиты чертежа и открытые двигатели — из наблюдения; без них
            # остаются значения протокола v3 (фолбэк не должен падать).
            lim = obs.get("design_limits")
            if isinstance(lim, dict):
                self.design_limits = lim
            unlock = obs.get("tech_unlocked")
            if isinstance(unlock, dict):
                self.tech_unlocked = unlock
        # Меню целей от среды: «куда реально хватит топлива» (EVO-V1).
        menu = obs.get("targets") if isinstance(obs, dict) else None
        if isinstance(menu, list):
            for t in menu:
                if isinstance(t, dict) and isinstance(t.get("planet_id"), str):
                    self.targets[t["planet_id"]] = {
                        "dv": _num(t.get("dv_kms"), 0.0),
                        "fuel": _num(t.get("fuel_kg"), float("inf")),
                        "years": _num(t.get("years"), 0.0),
                        "inter": bool(t.get("interstellar")),
                        "ok": bool(t.get("affordable")),
                        # F-3 (канон §19.3, ночь 47): вердикт посадки
                        # строки меню — МАРШРУТИЗАЦИЯ (меню публиковал его
                        # всегда; раньше кэш просто ронял поле — ход решений
                        # не мог отличить «не по карману» от «физически не
                        # сяду никогда»). По умолчанию True = легаси-согласие
                        # со строками без ключа.
                        "land_ok": bool(t.get("land_ok", True)),
                        "star": str(t.get("star_id", "")),
                    }
        # --- EVO-V2 (night 23): телеметрия флота доходит до ранжирования ----
        # The environment lists the whole live fleet in every observation
        # (sim._bot_observation: "fleet": [s.to_view(...)]), but _norm dropped
        # it -- the observed-outcome engine ranking in _child_design (the
        # EVO-V2 block) read an always-empty list and every tech-2 design
        # degenerated to the static desire ladder (night-22 journal:
        # «EVO-V2 мёртв; кандидат на срез»). The fix is bot-side ONLY: the
        # sim is the truth and its view already carries the data (I-1).
        # EXACTLY the fields the EVO-V2 scoring consumes, defensively:
        #   engine (str) -- a non-dict or engineless raw entry is skipped
        #     (the scoring ignores engineless entries anyway, never crashes);
        #   hops (int >= 0) -- Ship.to_view does NOT publish hops (only the
        #     own-ship view does), so a live fleet entry normalizes to the
        #     honest 0, never an invented number; a view that starts
        #     publishing hops is passed through as-is;
        #   visited_stars_n (int >= 0) -- to_view publishes the COUNT
        #     ("visited_stars_n"); a view that ships the LIST
        #     ("visited_stars", as the own-ship view does) is converted
        #     list -> count.
        # Liveness: the scoring counts EVERY listed entry as an "alive"
        # carrier and that is the environment's contract -- bus death is
        # terminal and DELETES the ship from sim.ships
        # (fleet._check_fleet_mortality, I-2), so the fleet list IS the
        # live fleet; no extra state-based filter here (a TRANSIT ship is
        # alive and flying -- dropping it would undercount alive).
        # The key is always present ([] when the raw fleet is absent/empty):
        # a stable shape keeps the legacy predicates byte-identical -- an
        # empty list is exactly what _child_design's o.get("fleet", []) saw
        # before the slice.
        fleet = []
        raw_fleet = obs.get("fleet") if isinstance(obs, dict) else None
        if isinstance(raw_fleet, list):
            for f in raw_fleet:
                if not isinstance(f, dict):
                    continue
                fam = str(f.get("engine", "") or "")
                if not fam:
                    continue
                stars = f.get("visited_stars_n", f.get("visited_stars"))
                if isinstance(stars, (list, tuple)):
                    stars = len(stars)
                fleet.append({
                    "engine": fam,
                    "hops": max(0, int(_num(f.get("hops"), 0.0))),
                    "visited_stars_n": max(0, int(_num(stars, 0.0))),
                })
        # N27-C (program stage 5): the production chain's recycling state --
        # the published gate verdict (processes_proven) and the scrap the
        # stage cycle books (the untyped scrap_kg + the typed alloy table).
        # The chain block rides the observation only while the production
        # chain is on; absent -> the honest empty view (the gate is closed,
        # there is nothing to recycle and the sim would refuse prod_chain_off).
        chain = {}
        raw_chain = obs.get("chain") if isinstance(obs, dict) else None
        if isinstance(raw_chain, dict):
            proven = raw_chain.get("processes_proven")
            chain = {
                "scrap_kg": max(0.0, _num(raw_chain.get("scrap_kg"), 0.0)),
                "alloy_scrap": {
                    str(m): max(0.0, _num(kg, 0.0))
                    for m, kg in (raw_chain.get("alloy_scrap") or {}).items()
                },
                "recycling_proven": bool(
                    proven.get("recycling") if isinstance(proven, dict) else False
                ),
            }
        # N60-B (канон §29.3): блок памяти VKL проходит насквозь
        # АДДИТИВНО — ключа нет (гейты закрыты) → normalized-вид его не
        # содержит → все старые пути байт-идентичны.
        raw_memory = obs.get("memory") if isinstance(obs, dict) else None
        out = {
            "tick": int(_num(obs.get("tick"))) if isinstance(obs, dict) else 0,
            "ships_total": max(0, int(_num(obs.get("ships_total"), 1.0))) if isinstance(obs, dict) else 1,
            "last_result": obs.get("last_result") if isinstance(obs, dict) else None,
            "ship": ship,
            "fleet": fleet,
            "chain": chain,
        }
        if isinstance(raw_memory, dict):
            out["memory"] = raw_memory
        return out

    def _assign_role(self, o):
        """Роль по родословной: матка или первопроходец со своей звездой.

        Баг-фикс 2026-12-03 (галактика не захватывалась, reports/
        GALAXY_CONQUEST.md п.1): прежний номер звезды n = s_birth - r_est - 1
        зависел от ОЦЕНКИ числа корней r_est и от ПОРЯДКА строек; оценка плыла
        — звёзды и дублировались, и ПРОПУСКАЛИСЬ (Lalande 21185, Ross 128,
        Procyon не имели цели ни у одного зонда), а внуки и глубже всегда
        становились запасными — второй волны межзвёздных зондов не
        существовало.

        Теперь раздача по модулю числа звёзд каталога: КАЖДЫЙ потомок (любой
        глубины) получает звезду birth_idx % len(others). Пропуски исключены
        по построению; дубли — не ошибка, а резерв (два зонда на одну звезду
        переживут отказ одного из них). Для детей 1-го поколения индекс —
        (номер корня + номер ребёнка - 1): он не зависит ни от порядка
        строек, ни от оценок. Внук, рождённый колонистом у чужой звезды,
        тут же становится пионером следующей волны — цель у него другая
        (others не содержит его звезды рождения).
        """
        ship = o["ship"]
        self.birth = {"star": ship["star"], "planet": ship["planet"],
                      "ships_total": o["ships_total"], "tick": o["tick"]}
        path = self.path
        if path is None and ship["gen"] == 2:
            path = (1,)  # id непонятного формата у копии: считаем её первым ребёнком
        if not path:
            self.role = "mother"
            return
        others = self._other_stars(ship["star"])
        if not others:
            self.role = "local"          # последняя звезда каталога: колонизируем её
            self.target_star = ship["star"]
            return
        if len(path) == 1:
            # Номер звезды детерминирован родословной: (номер корня + номер
            # ребёнка - 1) mod N. Баг-фикс 2026-12-03, итерация 2: индекс от
            # ships_total через оценку r_est плыл при НЕРАВНОМЕРНЫХ стройках
            # (одна матка строит 9 детей, другая 4) — звёзды сгребались в
            # сгустки, 3 звезды каталога остались без зонда при полном флоте.
            # (k - 1 + root_idx) % N не зависит ни от порядка строек, ни от
            # числа корней: корни со сдвигами 0,1,2,... закрывают все N звёзд
            # первыми же детьми (N = len(others)).
            birth_idx = (path[0] - 1 + max(0, self.root_idx))
        else:
            # Внуки и глубже: их «номер рождения» — размер флота при рождении.
            # Смешение поколений в индексе не страшно: mod даёт каждому
            # детерминированную звезду, а дубли остаются резервом.
            birth_idx = o["ships_total"] - 1
        n = birth_idx % len(others)
        self.role, self.target_star = "pioneer", others[n]

    # --- Точка входа ---

    def decide(self, obs: dict) -> "dict | None":
        """ОДНО действие (dict) или None («ждать»). Исключения наружу не выходят."""
        try:
            o = self._norm(obs)
            action = self._validate(self._decide(o), o)
        except Exception:
            try:
                action = self._validate(self._safe_fallback(obs), self._norm(obs))
            except Exception:
                action = None
        self.last_action = action
        return action

    def _decide(self, o):
        self.polls += 1
        ship = o["ship"]
        prev = self.prev
        if ship.get("rover"):
            self.no_rover = False        # ровер жив: снимаем залипший отказ
        if self.birth is None:
            self._assign_role(o)
        if ship["planet"] and ship["planet"] not in self.visited:
            self.visited.append(ship["planet"])
        # N60-B (canон §29.4): the VKL consultation — ОДИН раз при первом
        # опросе: унаследованный леджер (блок obs["memory"], гейтирован
        # AI_RUNTIME∧VON_VKL) сеет стартовое состояние решений потомка.
        # Гейт закрыт — ключа нет — пути байт-идентичны. Ядро остаётся
        # единственным источником истины: унаследованные записи — веры,
        # каждое действие валидирует ядро; живая посадка снимает запрет
        # (N60-A), пред-вылетная проверка пересчитывает своей конструкцией.
        if not getattr(self, "vkl_seeded", False):
            _mem = o.get("memory") if isinstance(o, dict) else None
            if isinstance(_mem, dict):
                # пометка ставится ТОЛЬКО при живом блоке: закрытый гейт
                # не меняет даже НАБОР АТРИБУТОВ бота (пин design_channel
                # сравнивает __dict__ до/после decide)
                self.vkl_seeded = True
                _scars = _mem.get("world_scars") or {}
                # (1) долговечные шрамы миров -> bad_targets (существующий
                # порог пропуска 2; новых констант нет)
                _seeded = 0
                for _w, _reasons in (_scars.get("refused_at") or {}).items():
                    _total = sum(float(v) for v in (_reasons or {}).values())
                    if _total >= 1.0:
                        self.bad_targets[str(_w)] = max(
                            self.bad_targets.get(str(_w), 0), min(2, int(_total))
                        )
                        _seeded += 1
                # (2) выученно-мёртвые колодцы родословной -> навигационный
                # приор (присутствует только под all/all_with_mutation —
                # политически различающийся канал оси H2)
                _wells = [str(x) for x in (_scars.get("dead_wells") or [])]
                for _w in _wells:
                    self.dead_wells.add(_w)
                # (3) наблюдённые миры -> разведочный приор tour-режима
                for _w in (_mem.get("visited") or []):
                    _w = str(_w)
                    if _w not in self.visited:
                        self.visited.append(_w)
                self.vkl_consulted = {"scars": _seeded, "wells": len(_wells)}
        if self.slow_planet is not None and self.slow_planet != ship["planet"]:
            self.slow_planet = None
        # N60-A (канон §28.2а): живая посадка сильнее выученного запрета —
        # успешный LANDED на мире снимает его из dead_wells (канал
        # «обнаруживать и исправлять ошибки»).
        if ship.get("state") == "LANDED":
            self.dead_wells.discard(ship["planet"])
        if self.contested is not None and self.contested != ship["planet"]:
            self.contested = None
        if self.drop_planet != ship["planet"]:
            self.drop_planet, self.drops, self.drop_level = ship["planet"], 0, None
        if self.bored is not None and self.bored != ship["planet"]:
            self.bored, self.quick = None, 0
        self._infer_rules(o)
        self.prev = o                        # снимок опроса: по дельтам к следующему выводим правила
        self._register_failure(self._failure(o), o)
        if self.role == "pioneer" and ship["star"] == self.target_star:
            self.role = "colonizer"          # добрались — осваиваем систему
        # PHYS stage 7: ресурс двигателя выработан (engine_worn_out). Первым
        # делом — переборка (§10.4: «ремонтировать, модернизировать или
        # отказаться»); пока денег нет, перелёты не предлагаем — среда их
        # отклонит (engine_worn_out), а опросы пусть идут на добычу/стройку.
        # PHYS stage 11 (§16): решение ПРИНИМАЕТСЯ ЗАРАНЕЕ — модуль с часами
        # ≥ паспортных (дефект стендовых испытаний или наработка) меняется
        # до жёсткого отказа на 150%: обнаружить дефект и решить — ремонт
        # или новый модуль. Если трюм не тянет — модуль честно летает
        # деградировавшим (ue −8% к 150%), перелёты считает среда.
        # PHYS stage 12 (§15/§16): среда теперь ПРИНИМАЕТ плановую переборку
        # (модули ≥ 1.0× паспорта и/или текущий бак) — цикл «обнаружить и
        # решить» замкнут с обеих сторон.
        rated = ship.get("engine_rated_hours")
        hours = ship.get("engine_hours")
        # TZ-STAGE-OBJECTS slice 8: a DESIGNED stack is judged PER STAGE --
        # each stage's own book against ITS family's passport (the same
        # 1.0x criterion the environment's per-family scan applies since
        # slice 3). The legacy comparison (the MAX book vs the stage-0
        # passport) let the ion cruise's huge rating judge a worn NTP bus:
        # the bus module never got a PLANNED overhaul and had to die at
        # 1.5x (night-17 finding). Uniform craft: no stage_books -- the
        # legacy predicate, bit-identical decisions.
        books = ship.get("stage_books") or []
        if books:
            proactive = any(
                b.get("rated_hours_h", 0.0) > 0.0
                and b.get("hours_max_h", 0.0) >= b["rated_hours_h"]
                for b in books
            )
        else:
            proactive = (
                rated is not None and rated > 0.0 and hours is not None
                and hours >= rated
            )
        leaky = ship.get("tank_leak_pct", 0.0) > 0.0
        module_dead = ship.get("modules_ok", 1) < ship.get("modules_mounted", 1)
        # Night-18 remainder #3 (TRANSIT loop): the environment accepts an
        # overhaul only in ORBITING/LANDED (fleet.refit_drive: not_in_orbit);
        # a due-overhaul craft in TRANSIT burned every poll on the honest
        # refusal. The proposal guard is the environment's own state rule --
        # in flight the branch falls through to the state handlers (a ship
        # in TRANSIT waits, same as before) and the poll is not wasted.
        if (
            ship.get("engine_worn") or proactive or leaky or module_dead
        ) and ship["state"] in ("ORBITING", "LANDED"):
            cost = ship.get("refit_cost")
            if cost is not None and ship["hold"] >= cost:
                return {"type": "refit"}
        # PHYS stage 7b (2026-12-06): нехватка топлива при руде в трюме —
        # сначала переработка (p-smelter на борту, ISRU 1:1), и только потом
        # поход за рудой: руда уже поднята, топливо из неё близко. Сброс
        # флага — по факту успеха (fuel вырос), не по честному слову.
        # The same state rule as the overhaul above: economy.refine refuses
        # not_in_orbit -- the onboard smelter works parked, not in flight.
        if self.fuel_blocked and ship["hold"] > 0.0 and ship["state"] in ("ORBITING", "LANDED"):
            return {"type": "refine"}
        if ship["state"] == "LANDED":
            action = self._when_landed(o, prev)
        elif ship["state"] == "ORBITING":
            action = self._when_orbiting(o)
        else:
            return None
        # страховка от осцилляции: recall сразу (в следующий опрос) после deploy ничего не даёт
        last = self.last_action if isinstance(self.last_action, dict) else {}
        if (action is not None and action.get("type") == "recall" and prev is not None
                and prev["ship"]["state"] == "ORBITING" and prev["ship"]["planet"] == ship["planet"]
                and last.get("type") == "deploy"):
            self.quick += 1
            if self.quick >= 4:
                self.bored = ship["planet"]
        elif action is not None and action.get("type") == "recall":
            self.quick = 0                   # взлёт после настоящей добычи — цикла нет
        return action

    # --- Обратная связь: отказы и вывод правил симулятора ---

    @staticmethod
    def _failure(o):
        """Код отказа из last_result (строка или dict) либо None."""
        lr = o["last_result"]
        if isinstance(lr, str):
            return lr if lr in FAILURES else None
        if isinstance(lr, dict):
            for key in ("reason", "error", "code", "result", "status"):
                val = lr.get(key)
                if isinstance(val, str) and val in FAILURES:
                    return val
        return None

    def _register_failure(self, fail, o):
        if fail is None:
            return
        act = self.last_action if isinstance(self.last_action, dict) else {}
        target = act.get("planet_id")
        if fail == "not_enough_fuel":
            self.fuel_blocked = True                       # идём копать
            self.margin = min(1.6, self.margin + 0.1)     # и в следующий раз просим больше
            if isinstance(target, str):
                self.bad_targets[target] = self.bad_targets.get(target, 0) + 1
        elif fail == "ascent_would_strand":
            # TZ-SIM-DEEPENING §21 (N40): ядро отказало взлёту, после которого
            # нечем ни вернуться, ни улететь. Это ТОПЛИВНАЯ мобилизация (даже
            # не взлетевший полный бак может не покрывать обратный билет —
            # тогда нужен балласт/дизайн), но копать/синтезировать —
            # единственное, что закрывает гейт изнутри; landing_fuel/launch_plan
            # в наблюдении дают точные числа. Заливка recall (окно цепи) —
            # уже учтена гейтом ДО отказа, значит дело в массе/баке: копим.
            self.fuel_blocked = True
            self.margin = min(1.6, self.margin + 0.1)
        elif fail == "drone_refused":
            # Среда отклонила drone_send (окно/топливо ровера). Цель помечаем,
            # запас тоже растим: переспам невыполнимых отправок хуже ожидания.
            self.margin = min(1.6, self.margin + 0.1)
            if isinstance(target, str):
                self.bad_targets[target] = self.bad_targets.get(target, 0) + 1
        elif fail == "invalid_target":
            if isinstance(target, str):
                self.bad_targets[target] = 99
        elif fail == "already_there":
            if isinstance(target, str) and target not in self.visited:
                self.visited.append(target)
        elif fail == "no_rover_aboard":
            self.no_rover = True
        elif fail == "child_stranded":
            # PHYS stage 10, гарантия при рождении: среда отказала стройке —
            # родитель не может прокормить жизнеспособного потомка (посадка +
            # взлёт его стека). Это не барахло-чертёж, а нехватка топлива:
            # идём копать (та же реакция, что на not_enough_fuel), и только
            # когда бак богат, стройка пройдёт гарантию.
            self.fuel_blocked = True
            self.margin = min(1.6, self.margin + 0.05)

    def _infer_rules(self, o):
        """По дельтам между опросами узнаём, как симулятор делит склад и берёт ли топливо за стройку."""
        prev = self.prev
        if prev is None:
            return
        ps, s = prev["ship"], o["ship"]
        if (ps["planet"], ps["star"]) != (s["planet"], s["star"]):
            return                                   # между опросами был перелёт — дельты ни о чём не говорят
        dh, df = s["hold"] - ps["hold"], s["fuel"] - ps["fuel"]
        if df > EPS_KG and self.fuel_blocked:
            self.fuel_blocked = False               # переработка дала топливо — пробуем снова
        if ps["state"] == "LANDED" and s["state"] == "ORBITING":
            self.fuel_blocked = False                 # склад забрали: топливо для новой попытки есть
            self.race_cut = 0.0                       # до следующей высадки цель полная
            self.drops, self.drop_level = 0, None     # счётчик «голодовки» начинается заново
            # N33: взлёт принят — сброс too-heavy пошаговой настройки
            self.too_heavy_polls = 0
            depot = ps["depot"]                      # прошёл recall: смотрим, кому достался склад
            tol = 0.5 + 0.02 * depot
            hold_cap = max(ps["hold"], ps["hold_cap"])
            fuel_cap = max(ps["fuel"], ps["fuel_cap"])
            if min(hold_cap - ps["hold"], fuel_cap - ps["fuel"]) > tol:   # обоим было куда расти — наблюдение различает правила
                got_hold = dh > tol and dh >= min(depot, hold_cap - ps["hold"]) - tol
                got_fuel = df > tol and df >= min(depot, fuel_cap - ps["fuel"]) - tol
                if got_hold and got_fuel:
                    self.rule = RULE_INDEPENDENT
                elif got_hold:
                    self.rule = RULE_HOLD_FIRST
                elif got_fuel:
                    self.rule = RULE_FUEL_FIRST
        elif (ps["state"] == "ORBITING" and s["state"] == "ORBITING"
              and abs((ps["hold"] - s["hold"]) - BUILD_COST_KG) <= 0.15 * BUILD_COST_KG
              and ps["fuel"] > 0.0):
            ratio = s["fuel"] / ps["fuel"]            # прошла стройка: 0.6 — родитель платит
            if ratio <= 0.7:
                self.build_costs_fuel = True
            elif ratio >= 0.95:
                self.build_costs_fuel = False

    # --- Сидим на планете ---

    def _liftable_hold_kg(self, o):
        """Максимальный трюм, при котором взлётный билет ещё существует
        (ночь 25). Зеркальные билеты самой среды (_surface_ticket), бисекция
        по грузу: dry+hold+pool против тяги кластера. None — не взлетает и
        пустым (too_heavy без вариантов: нужен другой чертёж/мир).
        N36: мемо — чистая функция ключа (планета/сухая/дизайн/трюм),
        байт-в-байт (класс _staged_fuel, инструкция #35)."""
        ship = o["ship"]
        rinfo = ship.get("rover_info") or {}
        rovers_aboard = (
            1
            if isinstance(rinfo, dict)
            and str(rinfo.get("planet_id", "")) == str(ship.get("planet", ""))
            else 0
        )
        d = max(1.0, (_num(self.dry, 0.0) or 0.0)
                + rovers_aboard * ROVER_BODY_KG)
        ue, thrust, stages = self._design_basis(
            {"engine": ship.get("engine", DEFAULT_ENGINE),
             "engines": int(_num(ship.get("modules_mounted", 1), 1) or 1),
             "stages": int(_num(self.genome0.get("stages"), 1) or 1)}
        )
        key = (str(ship.get("planet", "")), d, ue, thrust, stages,
               max(1.0, _num(ship.get("hold_cap", 0.0), 0.0)))
        hit = self._liftable_cache.get(key, self._liftable_missing)
        if hit is not self._liftable_missing:
            return hit
        result = self._liftable_compute(o, d, ue, thrust, stages)
        if len(self._liftable_cache) >= 4096:
            self._liftable_cache.clear()
        self._liftable_cache[key] = result
        return result

    def _liftable_compute(self, o, d, ue, thrust, stages):
        """Исходная бисекция (математика не тронута, вызывается на промахе)."""
        ship = o["ship"]
        birth = self.by_id.get(ship["planet"]) or {}
        g = _num(birth.get("g"), 0.0)
        v_orb = _num(birth.get("v_orb"), 0.0)
        if g <= 0.0 or v_orb <= 0.0 or thrust <= 0.0 or ue <= 0.0:
            return None
        if self._surface_ticket(d, v_orb, thrust, g, ue, stages, "ascent") \
                is None:
            return None  # not even the empty bay lifts here
        hi = max(1.0, float(ship.get("hold_cap", 0.0)))
        if self._surface_ticket(d + hi, v_orb, thrust, g, ue, stages,
                                "ascent") is not None:
            return hi  # the full bay lifts fine
        lo = 0.0
        for _ in range(40):  # 1 kg precision on any sane bay
            mid = 0.5 * (lo + hi)
            if self._surface_ticket(d + mid, v_orb, thrust, g, ue, stages,
                                     "ascent") is not None:
                lo = mid
            else:
                hi = mid
        return lo

    def _planned_hold_kg(self, o):
        """Сколько руды реально нужно в трюме на этот вылет (команда recall).

        Первопроходцу руда — балласт (0): пустой трюм покупает заметно более
        дешёвый билет. Строитель грузит ровно цену копии. Симулятор принимает
        эту величину в recall.hold_kg (bug fix 2026-12-04: прежняя загрузка
        трюма «до отказа» делала каждый взлёт тяжелее и каждый билет дороже
        плана).
        """
        ship = o["ship"]
        hold = ship["hold"]
        pioneer = self.role == "pioneer" and ship["star"] != self.target_star
        if pioneer:
            return 0.0
        if o["ships_total"] >= FLEET_LIMIT:
            return 0.0
        build_cost = self._child_build_cost(o)   # цена чертежа, не генома (фикс 2026-12-06)
        return max(0.0, build_cost - hold)

    def _when_landed(self, o, prev):
        ship = o["ship"]
        if self.land_tick is None:
            # N33: тик среды, не счётчик опросов — warp даёт ~4 опроса за
            # 3.8 года, и «предельный срок сидения» в опросах растягивался
            # до 25 000 лет (замершие флоты владельца).
            self.land_tick = o["tick"]
            # склад общий: у равных целей побеждает тот, кого опрашивают первым. Несколько маток с
            # одинаковыми целями разыгрывают случайный множитель 2–8% заново при каждой высадке — очередь
            # становится справедливой без перелётов. Первопроходцам (их цель — точное топливо для старта),
            # одиночной матке и запасным скидка не нужна.
            if self.role == "mother" and self.birth["ships_total"] >= 2:
                self.race_cut = 0.02 + 0.06 * self._rand()
            else:
                self.race_cut = 0.0
        depot = ship["depot"]
        # PHYS stage 7b (2026-12-06): стоим LANDED, топлива на взлёт нет, а в
        # трюме руда — перерабатываем трюм (p-smelter на борту, ISRU 1:1).
        # Без этого стоянка вечна: депо пусто, recall отклоняется
        # (not_enough_fuel), а руда лежит мёртвым грузом (заморозка флота).
        # N33: если ПОЛНЫЙ трюм вообще не поднимается (ascent-цитата None),
        # мобилизуем по СОВРЕМЕННОМУ (пер-груз) билету — живая проба:
        # зонд с трюмом 80 т и баком 30.6 т молчал 230 лет, потому что
        # ветка читала только полный-трюмный ascent_fuel. Дефицит — ЦЕЛИком
        # врат взлёта (подъём + ходка): голого билета взлёта мало,
        # орбита с 2 т и пустой ходкой — та же заморозка.
        hold, fuel = ship["hold"], ship["fuel"]
        deficit = self._recall_deficit_kg(o)
        if deficit is None:
            # N51 (V-19, canon 23.1): the launch need reads the PLAN'S FLY
            # QUOTE first -- launch_plan.ascent_fuel_kg is the kernel's own
            # ignition ticket for THIS stack (dry + hold + tank), INVARIANT
            # under the hold->tank refine (the mass moves, the stack does
            # not grow), so driving the tank to it makes the recall gate
            # affordable by construction. The worst-case load-form quotes
            # stay the no-plan fallback.
            plan = ship.get("launch_plan")
            plan_asc = (
                plan.get("ascent_fuel_kg")
                if isinstance(plan, dict)
                else None
            )
            if isinstance(plan_asc, (int, float)) and plan_asc > 0.0:
                ascent = float(plan_asc)
            else:
                ascent = ship.get("ascent_fuel")
                if ascent is None or ascent <= 0.0:
                    ascent = ship.get("ascent_fuel_now")
            deficit = (
                max(0.0, ascent - fuel) if ascent is not None and ascent > 0.0
                else None
            )
        if hold > 0.0 and deficit is not None and deficit > 0.0:
            # N33: точный kg — столько, сколько не хватает до врат
            # (среда клампит по окну/трюму/баку; прежний голый refine
            # конвертировал вслепую, а тестовые прессы не видели цель).
            return {"type": "refine", "kg": min(hold, deficit)}
        # Ночь 25 (директива «Земля — не плохая колыбель», evo-свидетель:
        # 859 too_heavy_to_lift за 403 года на реальной Земле): полный
        # трюм НЕ поднимается (билет too_heavy), пустой — да. Честный
        # выход реального носителя: часть руды перегоняем в ТОПЛИВО
        # (масса уходит из трюма в бак — то, что было балластом, станет
        # рабочим телом подъёма), оставшийся трюм = полезный груз.
        if hold > 0.0:
            # N33: ВИДИМЫЙ отказ ядра по массе (too_heavy_to_lift живёт в
            # last_result ровно до следующего успешного действия) — сброс
            # лишнего РАСТУЩИМ шагом: перегонка массу не убирает (TWR не
            # изменится), только честный вывод массы за борт. Шаг растёт
            # 1 т, 2 т, 3 т... — граница зеркала/ядра расходится на ~1-3 т
            # (night-25 «bay-cap boundary churn»), сбрасываем до приёмки;
            # успешный взлёт обнуляет счётчик (_infer_rules).
            if self._failure(o) == "too_heavy_to_lift":
                self.too_heavy_polls = getattr(self, "too_heavy_polls", 0) + 1
                step = 1000.0 * self.too_heavy_polls
                return {"type": "jettison", "kg": min(hold, step)}
            lift_cap = self._liftable_hold_kg(o)
            if lift_cap is not None and lift_cap < hold - 1.0:
                space = min(
                    hold - lift_cap,
                    max(0.0, ship["fuel_cap"] - fuel),
                )
                if space > 0.0:
                    return {"type": "refine", "kg": space}
                # N33 (живая проба probe-03): полный бак + невзлетаемый
                # трюм — refinery не перегоняет (баку некуда), refine
                # молчит, recall бессилен (too_heavy_to_lift ×51), зонд
                # стоит вечно с полным баком. Единственный честный ход
                # физики — вывод массы за борт: лишняя руда disperses в
                # реголит (ledger jettison честный, kernel:660).
                return {"type": "jettison"}
        # Ровер telegrafирует «в памяти не осталось месторождений» —
        # честный сигнал выработанной планеты: ждать склада бессмысленно.
        info = ship.get("rover_info") or {}
        if (
            ship["rover"]
            and not self.no_rover
            and info.get("deposits_known") == 0
            and not info.get("exploring", True)
        ):
            self.rover_idle_polls = getattr(self, "rover_idle_polls", 0) + 1
            if self.rover_idle_polls >= ROVER_IDLE_POLLS:
                self.rover_idle_polls = 0
                ready = self._recall_ready(o)
                if ready is not None:
                    self.slow_planet = ship["planet"]
                    return ready
        else:
            self.rover_idle_polls = 0
        if self.stall_ref is None or self.stall_ref[0] != depot:
            # N33: тик среды — 30 суток стагнации склада и при warp, и при
            # реальном времени (прежние 720 опросов = 684 года на warp).
            self.stall_ref = (depot, o["tick"])
        # DRONE-F: ровер улетел работать на другую планету — здесь копать нечем,
        # сидеть LANDED бессмысленно: взлетаем и летим к нему.
        if ship["rover_away"]:
            ready = self._recall_ready(o)
            if ready is not None:
                return ready
        # DRONE-F: ровер здесь с полным баком, а рядом (та же звезда) есть
        # заметно более богатая планета, до которой среда даёт «по карману» —
        # отправляем ровер туда первым: он накопит склад, корабль догонит.
        send = self._drone_dispatch(o)
        if send is not None:
            return send
        if not (ship["rover"] and not self.no_rover):
            # 2026-12-05: базовое домоводство без ровера. Склад продолжает
            # пополняться салважем и добычей других машин — трюм принимает
            # его прямо на земле; если на взлёт не хватает топлива, завод
            # буса перегоняет трюмную руду в бак (refine). Только после
            # этого recall — раньше корабль без ровера замирал навсегда:
            # recall отказывал not_enough_fuel, и некому было копать.
            hspace = ship["hold_cap"] - ship["hold"]
            if depot > 1e-9 and hspace > 1e-9:
                return {"type": "load_depot"}
            ascent = ship.get("ascent_fuel")
            if ascent is None or ascent <= 0.0:
                ascent = ship.get("ascent_fuel_now")
            if ship["hold"] > 0.0 and ascent is not None and ascent > 0.0 \
                    and ship["fuel"] < ascent:
                return {"type": "refine"}
            ready = self._recall_ready(o)
            if ready is not None:
                return ready                # добывать больше нечем: забираем что есть
        if ship["planet"] == self.bored:
            ready = self._recall_ready(o)
            if ready is not None:
                return ready                # здесь чередование deploy/recall ничего не даёт
        target = self._depot_target(o)
        if depot >= target * (1.0 - self.race_cut):
            ready = self._recall_ready(o)
            if ready is not None:
                return ready
        if self._contested(prev, o, depot, target):
            ready = self._recall_ready(o)
            if ready is not None:
                return ready
        stalled = o["tick"] - self.stall_ref[1] >= STALL_TICKS
        if stalled or o["tick"] - self.land_tick >= MAX_STAY_TICKS:
            # N33 (живая проба №6/§6.7): мёртвый резервуар и ЖИВЫЙ ровер —
            # ровер намыл склад и остановился, но ветка load_depot
            # существовала только для мёртвого ровера, а recall-вратам
            # нужно топливо. Замыкание ISRU-цепочки склад->трюм->бак —
            # только по СПАСАТЕЛЬНОМУ сигналу (стагнация/предельный срок):
            # жадная загрузка раскалывала §6.7-тождество режимов (часовой
            # и warp-каденс дают разное число окон конвертации) и осушала
            # склад в честных сценах бенчей.
            if hold <= 1e-9 and depot > 1e-9 and ship["hold_cap"] - hold > 1e-9:
                deficit_now = self._recall_deficit_kg(o)
                if deficit_now is not None and deficit_now > 0.0:
                    return {"type": "load_depot", "kg": min(
                        ship["hold_cap"] - hold, depot
                    )}
            ready = self._recall_ready(o)
            if ready is not None:
                self.slow_planet = ship["planet"]        # здесь копают медленно — после взлёта уйдём
                return ready
        return None

    def _drone_dispatch(self, o):
        """DRONE-F: куда послать ровер (или None — сидит и копает здесь).

        Кандидаты берутся ИЗ МЕНЮ СРЕДЫ (obs.ship.rover.hops): там уже посчитан
        точный бюджет трёх прожигов по Циолковскому для массы этого ровера и
        verdict «по карману». Отправляем только на планету заметно богаче
        текущей (RICH_GAIN) — ping-pong беднее-богаче исключён самим порогом.
        """
        info = o["ship"].get("rover_info")
        if not info:
            return None
        here_rich = self.by_id.get(o["ship"]["planet"], {}).get("rich", 1.0)
        best = None
        best_key = None
        for h in info.get("hops") or []:
            if not isinstance(h, dict) or not h.get("affordable"):
                continue
            pid = str(h.get("planet_id", ""))
            p = self.by_id.get(pid)
            if p is None or pid == o["ship"]["planet"] or self.bad_targets.get(pid, 0) >= 2:
                continue
            if p["rich"] < here_rich * RICH_GAIN:
                continue
            key = (-p["rich"], _num(h.get("days"), 0.0), pid)
            if best_key is None or key < best_key:
                best, best_key = pid, key
        if best is None:
            return None
        return {"type": "drone_send", "planet_id": best}

    def _rand(self):
        """Случайное число [0, 1) только через переданный rng (если у него нет random — константа)."""
        try:
            return min(1.0, max(0.0, float(self.rng.random())))
        except Exception:
            return 0.5

    def _contested(self, prev, o, depot, target):
        """Склад на планете общий. Если чужой recall раз за разом забирает его, не дав накопиться даже
        85% нашей цели (корабль с заметно меньшей целью), ждать бессмысленно: после трёх таких просадков
        улетаем — если есть куда и на чем. Просадки, равные нашей цели, — это гонка равных маток
        (см. race_cut): счётчик их не считает, а проигравший сразу переразыгрывает свою скидку, чтобы
        не остаться с «неудачным» множителем на всё сидение. Просадки меньше 20% цели — чужой аварийный
        или довесочный recall по мелочи — тоже не считаются."""
        if (prev is None or prev["ship"]["state"] != "LANDED"
                or prev["ship"]["planet"] != o["ship"]["planet"]):
            return False
        if self.drop_level is not None and depot > self.drop_level * 1.05:
            self.drops, self.drop_level = 0, None    # склад перерос прошлый уровень: обгонщик ушёл
        dropped = prev["ship"]["depot"] - depot
        if dropped < 0.2 * target:
            return False                             # мелочь: чужой довесочный recall — не считается
        if dropped >= 0.85 * target:
            if self.race_cut > 0.0:                  # гонка равных маток: проигравший переразыгрывает скидку
                self.race_cut = 0.02 + 0.06 * self._rand()
            return False
        self.drops += 1
        self.drop_level = prev["ship"]["depot"]
        if self.drops < 3:
            return False
        ship = o["ship"]
        hop = self._hop_candidate(o, leave=True)
        if hop is None or ship["fuel"] < self._hop_budget(ship["hold"], True):
            return False                             # улетать некуда или не на чем — ждём
        self.contested = ship["planet"]
        return True

    # --- В орбите ---

    def _own_birth_keep_ticket(self, o):
        """N55 (канон §24.3 п.1–2): ПОСАДОЧНЫЙ билет самой матери на ФОРМЕ
        ЗАГРУЗКИ — база гейта рождения среды (economy.build_child:
        parent_keep = surface_burn_ticket(ship.dry_kg + ship.hold_kg, …,
        "landing") — лемма угла §23.1: birth-билеты остались на форме
        загрузки).

        До V-19 это число приходило полем наблюдения landing_fuel; Ф3
        перевела ПОЛЕ на летающую книгу (dry+hold+fuel — «всё aboard едет
        вниз»), и три потребителя-зеркала гейта рождения молча уехали на
        чужую базу (измерено: пульс 253.2 т против точной 127.1 т; стена
        1.5×keep 731.8 т > кап 720 т — матка, которую СРЕДА пускает строить,
        стояла вечно, зонд n55_mobilization_probe.py). Развязка (§24.2):
        поле честно отвечает СВОЙ вопрос (гейты deploy/recall), а зеркала
        ГЕЙТА РОЖДЕНИЯ обязаны судить на ЕГО базе — считаем её сами,
        зеркалом той же замкнутой формы (прецедент D1-фикса «Зеркалим
        среду ТОЧНО").

        Базис: uniform-мать -> (живая ue_effective_kms наблюдения | геном,
        тяга кластера _cluster_thrust_n, стадии генома); designed-мать ->
        тройка БУС-ступени (ue/thrust семьи буса, stages=1 — фасад среды
        surface_burn_params для designed, Q1). Зарегистрированный остаток
        (§24.4): износ ue БУС designed-матери и shed-ступени читаются
        каталогом/геномом, не живой книгой — вторые порядки, датированы.
        None — мир неизвестен или посадочной программы нет (честный NTP:
        keep = 0, доктрина 2026-12-12 — матка, чей стек не садится, строит
        с орбиты)."""
        ship = o["ship"]
        birth = self.by_id.get(ship.get("planet")) or {}
        g = _num(birth.get("g"), 0.0)
        v_orb = _num(birth.get("v_orb"), 0.0)
        if g <= 0.0 or v_orb <= 0.0:
            return None
        fams0 = self.genome0.get("stage_engines")
        if isinstance(fams0, (list, tuple)) and fams0:
            ue, thrust, stages = self._design_basis(
                {"stage_engines": fams0,
                 "engines": _num(self.genome0.get("engines"), 1) or 1},
                "landing",
            )
        else:
            ue = _num(ship.get("ue_effective_kms"), self.ue) or self.ue
            thrust = self._cluster_thrust_n(o)
            stages = self.stages
        if thrust <= 0.0 or ue <= 0.0:
            return None
        ticket = self._surface_ticket(
            self.dry + _num(ship.get("hold"), 0.0), v_orb, thrust, g,
            ue, stages, "landing",
        )
        return ticket

    def _own_birth_keep_kg(self, o, design=None):
        """N55 (§24.3 п.2): keep матери ПОСЛЕ стройки на форме загрузки —
        §9.5-скейлинг (2026-12-29, база перенесена с переместившегося поля
        на собственное зеркало): руда, уходящая в потомка, не весит в её
        посадке. design=None — текущая масса (легаси-вопрос); ticket None —
        честный 0."""
        ticket = self._own_birth_keep_ticket(o)
        if ticket is None:
            return 0.0
        landing = ticket[1]
        hold = _num(o["ship"].get("hold"), 0.0)
        mass_now = self.dry + hold
        if design is None or landing <= 0.0 or mass_now <= 0.0:
            return float(landing)
        mass_post = self.dry + max(
            0.0, hold - self._child_build_cost(o, design)
        )
        if mass_post < mass_now:
            return landing * (mass_post / mass_now)
        return float(landing)

    def _endowment_need(self, o, design=None):
        """(need, parent_keep) гарантии рождения — ровно те числа, которыми
        судит _endowment_ok (одно место: ветка мобилизации бака читает ту же
        алгебру, а не свою копию).

        need = dry чертежа × 2 × k_child × 1.25 — посадка+взлёт потомка СВОИМ
        стеком и СВОИМ топливом (мир рождения — те же открытые формулы
        фикспойнта, что у среды; fallback — пульс-калибровка по системе).
        parent_keep — посадочный билет самой матери (0, если её стек физически
        не садится: честный NTP на тяжёлом мире, реализм 2026-12-12).
        §9.5 (2026-12-29): на design-ветке билет ценится на ПОСЛЕ-СТРОЙНОЙ
        массе матери (руда уходит в потомка, а не в её посадку); легаси-ветка
        D0 и uniform-путь — байт-в-байт как раньше (пин
        test_uniform_mother_pulse_path_is_byte_identical, свидетель d8e097c9).

        TZ-DESIGN-CHANNEL (ночь 22): design=None — легаси-путь D0
        (пульс → прямые билеты → _k_sys), байт-в-байт как до среза;
        design=DICT — дисциплина поиска (ТЗ §4.4): ТОЛЬКО точные билеты
        кандидата на его собственной базе (пульс — приближение про
        чертёж самой матери; чужому кандидату он не принадлежит), без
        fallback: мир неизвестен или билета нет — need = inf (честный
        отказ, не оценка).
        """
        if design is not None:
            need = self._design_need_exact(o, design)
            # §9.5 (TZ-PHYSICAL-ENGINEERING-REALISM, 2026-12-29): the keep
            # side prices the mass the mother will ACTUALLY land with --
            # AFTER the judged build consumes its ore. The old reading
            # priced 1.5x the CURRENT-mass ticket, build stock included:
            # ore that becomes the CHILD was charged as landing mass, the
            # mobilization target moved with every window, and the V-13
            # window-paced chase diverged (the registered §9.5 finding --
            # the night-22/25 algebra was calibrated for instant
            # conversion). Derived from PUBLISHED fields only, no kernel
            # reads: k = landing / (dry + hold) at the observed point;
            # the kernel's surface ticket grows FASTER than linear in
            # mass (gravity losses), so scaling k DOWN to the smaller
            # post-build mass OVER-estimates the honest ticket --
            # conservative, the 1.5 safety margin still stands on top.
            # Empty bay / equal mass / not derivable: the observed ticket
            # verbatim (no invented discount).
            # N55 (канон §24.3 п.2, 2026-12-27): база билета — форма
            # ЗАГРУЗКИ гейта рождения среды, собственным зеркалом
            # (Ф3 перевела ПОЛЕ наблюдения на летающую книгу — чужой
            # вопрос для этого гейта; зонд n55_mobilization_probe.py).
            parent_keep = self._own_birth_keep_kg(o, design)
            return need, parent_keep
        design = self._child_design(o)
        ue_child = _ue_of(design["engine"])
        # N55 (канон §24.3 п.1/п.3): пульс и легаси-keep читают ФОРМУ
        # ЗАГРУЗКИ гейта рождения среды — собственным зеркалом, а не
        # переместившимся полем Ф3 (до V-19 поле БЫЛО этой формой;
        # калибровка ночей 17/22/25 восстановлена на её собственной базе).
        keep_ticket = self._own_birth_keep_ticket(o)
        landing = keep_ticket[1] if keep_ticket is not None else None
        mass_now = self.dry + o["ship"]["hold"]
        # D1-фикс, вторая половина (ТЗ §3): пульс-перенос структурно
        # когерентен ТОЛЬКО для uniform-матери — её посадка ступенчата, как
        # и посадка ребёнка. У designed-матери посадку летит БАС
        # неступенчато на полном стеке (Q1), а её uniform-ребёнок сядет
        # СВОИМ ступенчатым стеком — тот же Δv не переносится; пульс
        # завышал need 82.6× (декод по ue первичной) и 2.2× (после
        # правильного декода). Зеркалим среду ТОЧНО: прямые билеты
        # чертежа на мире рождения (та же замкнутая форма).
        fams0 = self.genome0.get("stage_engines")
        if isinstance(fams0, (list, tuple)) and fams0:
            need = self._design_need_exact(o, design)
            parent_keep = landing if landing and landing > 0 else 0.0
            return need, parent_keep
        if landing is not None and landing > 0.0 and mass_now > 0.0 and ue_child > 0.0:
            k_land_parent = landing / mass_now
            # Uniform-мать: жгущая семья ЕСТЬ первичная — self.ue, байт-в-байт.
            ue_burn = self.ue or UE_KMS
            k_child = math.expm1(math.log1p(k_land_parent) * ue_burn / ue_child)
        else:
            # Честный NTP (реализм 2026-12-12): стек МАТЕРИ может быть слишком
            # тяжёл для посадки на тяжёлых мирах, но потомок садится на СВОЙ
            # стек и СВОЁ топливо. Оцениваем его билеты посадки+взлёта
            # напрямую по телеметрии мира рождения (те же открытые формулы
            # фикспойнта, что у среды), а не пульс-калибровку полного
            # перелёта по системе (старый fallback завышал need x10).
            k_child = None
            ship_o = o["ship"]
            birth = self.by_id.get(ship_o["planet"]) or {}
            g_birth = _num(birth.get("g"), 0.0)
            v_orb_birth = _num(birth.get("v_orb"), 0.0)
            thrust_child = (
                _num(design.get("engines"), 1) or 1
            ) * ENGINE_THRUST_KN.get(str(design["engine"]), 0.0) * 1000.0
            stages_child = int(_num(design.get("stages"), 1) or 1)
            if g_birth > 0.0 and v_orb_birth > 0.0 and thrust_child > 0.0:
                land = self._surface_ticket(
                    design["dry_kg"], v_orb_birth, thrust_child, g_birth,
                    ue_child, stages_child, "landing",
                )
                if land is not None:
                    # Ночь 25: посадочная доля (взлёт — ISRU-заправка
                    # ребёнка на поверхности, не бак родителя).
                    k_child = land[1] / max(1.0, design["dry_kg"])
            if k_child is None:
                k_child = self._k_sys()
        # Ночь 25: эндоумент рождения — ПОСАДКА (взлётный бассейн ребёнок
        # намывает сам с поверхности, доктрина ISRU среды). Старый x2.0
        # (need = 2*dry*k*1.25) аппроксимировал land+ascend одним баком —
        # контракт, который Земля (и любая честная тяжёлая колыбель)
        # физически не даёт собрать; среда теперь дарит только посадку,
        # пульс-перенос — её посадочная доля.
        need = design["dry_kg"] * k_child * 1.25
        # Родитель отдаёт 40% бака и доливает до живучести (симулятор гарантирует,
        # что ребёнок сядет), но обязан оставить себе топливо на посадку.
        # РЕАЛИЗМ 2026-12-12: тот же контракт, что у среды (economy.build_child):
        # родитель, чей текущий стек физически не садится (heavy world, честный
        # NTP), получает keep = 0 — его единственное осмысленное действие всё
        # равно стройка с орбиты, а не пульс-билет перелёта по системе.
        parent_keep = landing if landing and landing > 0 else 0.0
        return need, parent_keep

    def _build_fuel_need(self, o, design=None):
        """Минимальный бак родителя F, при котором гарантия рождения пропускает
        стройку: та же алгебра, что у _endowment_ok, решённая относительно F.

        Предикат КОНЪЮНКТИВЕН: endowment = 0.4·F >= need И
        F − max(0, need − 0.4·F) >= 1.5·L. Первая конъюнкция требует
        F >= need/0.4 (в этом режиме max(0,...) = 0), вторая — F >= 1.5·L.
        Итого F = max(need/0.4, 1.5·L); «случай B» (endowment<need при
        длинном keep) предикат отвергает первым же членом — его не существует.
        Возвращает None, если предикат на этом F всё ещё против (алгебра
        точна; защита от дрейфа формул — честный отказ мобилизации).
        TZ-DESIGN-CHANNEL: design≠None судит указанный чертёж (точные
        билеты); need=inf кандидата без билетов → честный None.

        Диагностика ночи 17 (evo-сид 2026, y=1583): три матки стоят с
        decide=None вечно — can_build, но need 169.6 т против endowment
        154.9 т (не хватает 14.7 т топлива), трюм полон рудой (280 т),
        depot_target=0 (руды хватает), hop нет, аварийная refine-ветка
        требует fuel<MIN. Мобилизация трюма в бак разблокирует стройку.
        """
        need, parent_keep = self._endowment_need(o, design)
        if need == float("inf"):
            return None
        l15 = 1.5 * parent_keep
        f_min = max(need / CHILD_FUEL_SHARE, l15)
        endow = CHILD_FUEL_SHARE * f_min
        if endow >= need and (f_min - max(0.0, need - endow)) >= l15:
            return f_min
        return None

    def _endowment_ok(self, o, design=None):
        """Хватит ли топлива, которое уйдёт потомку (40%), чтобы он жил.

        Ребёнок рождается в орбите и должен хотя бы сесть, чтобы копать и
        заправиться. Если 40% бака родителя не покрывают посадку+взлёт его
        чертежа, стройка производит мёртвый груз — сначала копим топливо.
        TZ-DESIGN-CHANNEL: design≠None — точные билеты кандидата (поиск);
        need=inf честно проваливает гейт.
        """
        fuel = o["ship"]["fuel"]
        if fuel <= 0.0:
            return False
        need, parent_keep = self._endowment_need(o, design)
        endowment = CHILD_FUEL_SHARE * fuel
        # Safety factor: the parent must keep enough to land AND ascend (or at
        # least land + margin) after all top-ups. A mother that can't even land
        # is a wasted fleet slot.
        # EPS both sides (night-25 finding): the observation rounds fuel to
        # 0.1 kg while the keep side carries float dust -- a mother tanked
        # EXACTLY to f_need was refused by 3e-8 kg forever (decide None, the
        # epsilon-guarded refine refusing to loop). The same EPS_KG slack
        # the hold/fuel comparisons already use.
        return (
            endowment + EPS_KG >= need
            and (fuel - max(0.0, need - endowment)) + EPS_KG >= 1.5 * parent_keep
        )

    def _child_build_cost(self, o, design=None):
        """Руда на СЛЕДУЮЩЕГО потомка — цена ТОГО чертежа, который бот реально
        предложит (диагностика 2026-12-06). PHYS stage 10: цена = dry_kg
        чертежа x 1.25 БЕЗ занижающего min() с геномом: диагностика заморозки
        2026-12-07 (матки y=2222, орбита, полные трюмы, decide=None) — жирный
        чертёж (кластер+бак) дороже генома, min() маскировал цену, валидатор
        ветоировал каждую стройку, ветка добычи не запускалась вообще.
        TZ-DESIGN-CHANNEL: design≠None — цена указанного кандидата."""
        genome_cost = _num((self.genome0 or {}).get("build_cost_kg"), BUILD_COST_KG)
        try:
            d = design if design is not None else self._child_design(o)
            design_cost = _num(d.get("dry_kg"), 0.0) * 1.25
        except Exception:
            return genome_cost
        if design_cost <= 0.0:
            return genome_cost
        return design_cost

    # --- TZ-DESIGN-CHANNEL (ночь 22): дизайн-канал мобилизации ---------------

    def _design_rover_count(self):
        """Ровера в чертеже потомка — ЕДИНАЯ точка для _child_design и
        поиска (анти-дрейф предиката: пол кластера зависит от ровера)."""
        lim = self.design_limits
        g = self.genome0 if isinstance(self.genome0, dict) else {}
        return max(
            int(lim.get("rover_count", [1, 4])[0]),
            int(_num(g.get("rover_count"), 2) or 2),
        )

    def _staged_dv_kms(self, dry_kg, fuel_kg, ue_kms, stages):
        """Зеркало staged_delta_v_kms среды (propulsion.py): последовательная
        модель — ступень жжёт свою долю топлива (Циолковский на текущем
        стеке), затем сбрасывает конструкцию на скорости корабля (без
        фиктивного импульса). Та же арифметика, что во внутреннем forward()
        _staged_fuel_compute; нужна отдельно для ворот V6."""
        n = max(1, int(stages))
        if dry_kg <= 0.0 or fuel_kg <= 0.0 or ue_kms <= 0.0:
            return 0.0
        per_fuel = fuel_kg / n
        per_struct = dry_kg / n
        mass = dry_kg + fuel_kg
        dv = 0.0
        for j in range(n):
            if mass <= 0.0:
                break
            burn = min(per_fuel, mass)
            if burn <= 0.0:
                break
            dv += ue_kms * math.log(mass / (mass - burn))
            mass -= burn
            if j < n - 1:
                mass -= min(per_struct, mass)
        return dv

    def _design_basis(self, design, phase="landing"):
        """(ue_kms, thrust_n, stages), по которым СРЕДА ценит ребёнка этого
        чертежа (E1/E7, ТЗ §3 rev.2): бот-чертёж БЕЗ stage_engines →
        uniform-ребёнок на ПЕРВИЧНОЙ семье чертежа (apply_design обнуляет
        stage-дизайн опущенных полей — семантика проверена исполнением);
        чертёж СО stage_engines (внешний AI-канал) → designed-ребёнок.

        Ночь 25 (фаза разделилась, как в среде): ПОСАДКУ летит СТОКОВАЯ
        семья неступенчато (stages=1, Q1 среды); ВЗЛЁТ designed-ребёнка
        среда теперь ценит СНИЗУ ВВЕРХ — НИЖНЯЯ семья (stage_engines[0])
        возвращает тягу для гравитационных потерь, а топливная сторона
        идёт последовательным ходом по семьям (_design_ascent_seq);
        uniform-кандидаты не изменились ни в одной фазе."""
        n = int(_num(design.get("engines"), 1) or 1)
        fams = design.get("stage_engines")
        if isinstance(fams, (list, tuple)) and fams:
            fam = str(fams[-1])
            return (
                _ue_of(fam),
                ENGINE_THRUST_KN.get(fam, 0.0) * 1000.0 * n,
                1,
            )
        fam = str(design.get("engine", DEFAULT_ENGINE))
        return (
            _ue_of(fam),
            ENGINE_THRUST_KN.get(fam, 0.0) * 1000.0 * n,
            int(_num(design.get("stages"), 1) or 1),
        )

    def _design_ascent_seq(self, design):
        """(ue_kms_seq, fracs) designed-взлёта или None (uniform-чертёж:
        легаси-билет одной семьи, как в среде). Зеркало
        ascent_burn_basis среды (ночь 25): взлёт зажигает ПОВЕРХНОСТНУЮ
        ступень — БУС (посадочная по Q1, она же несёт посадочные опоры) —
        и идёт по стеку ВВЕРХ: семьи в ОБРАТНОМ порядке (бус первой),
        доли бака — из stage_fuel_frac чертежа (нормировка среды:
        пол 0.02, потом сумма в 1), тоже развёрнутые."""
        fams = design.get("stage_engines")
        if not (isinstance(fams, (list, tuple)) and fams):
            return None
        ue_seq = tuple(_ue_of(str(f)) for f in reversed(fams))
        fracs = design.get("stage_fuel_frac")
        if isinstance(fracs, (list, tuple)) and len(fracs) == len(fams):
            raw = [max(0.02, float(x)) for x in fracs]
            total = sum(raw)
            fracs = (
                tuple(x / total for x in reversed(raw)) if total > 0.0 else None
            )
        else:
            fracs = None
        return ue_seq, fracs

    def _design_ascent_ticket(self, d, v_orb_ms, g_ms2, design):
        """Взлётный билет чертежа: uniform → легаси-фикспойнт, designed →
        seq-фикспойнт (зеркало surface_burn_ticket_seq среды, ночь 25)."""
        seq = self._design_ascent_seq(design)
        if seq is None:
            ue, thrust, stages = self._design_basis(design, phase="ascent")
            return self._surface_ticket(
                d, v_orb_ms, thrust, g_ms2, ue, stages, "ascent"
            )
        ue, thrust, _stages = self._design_basis(design, phase="ascent")
        ue_seq, fracs = seq
        return self._surface_ticket_seq(
            d, v_orb_ms, thrust, g_ms2, ue_seq, fracs, "ascent"
        )

    def _design_need_exact(self, o, design):
        """Потребность гарантии рождения чертежа ТОЧНЫМИ билетами (V1+V2,
        ТЗ §4.1): посадка+взлёт потомка на мире рождения на его собственной
        базе; None-билет или неизвестный мир → inf (честный отказ поиска,
        не оценка). d сокращается: need = 1.25·(land+asc) — замкнутая форма
        _endowment_need, строго >= среды на запас 1.25."""
        birth = self.by_id.get(o["ship"]["planet"]) or {}
        g_birth = _num(birth.get("g"), 0.0)
        v_orb_birth = _num(birth.get("v_orb"), 0.0)
        d = max(1.0, _num(design.get("dry_kg"), 0.0))
        # Ночь 25: фазы разведены как в среде (посадка — Q1/сток;
        # взлёт designed — снизу вверх). Uniform-чертежи не изменились.
        ue, thrust, stages = self._design_basis(design, "landing")
        if g_birth <= 0.0 or v_orb_birth <= 0.0 or thrust <= 0.0 or ue <= 0.0:
            return float("inf")
        land = self._surface_ticket(
            d, v_orb_birth, thrust, g_birth, ue, stages, "landing"
        )
        asc = self._design_ascent_ticket(d, v_orb_birth, g_birth, design)
        if land is None or asc is None:
            return float("inf")
        # Ночь 25, зеркало нового контракта рождения среды: родитель
        # дарит ПОСАДКУ (ребёнок родился на орбите), взлётный бассейн
        # ребёнок намывает сам с поверхности (доктрина ISRU флота) —
        # НО каждый жгут обязан влезать в его собственный бак: билет
        # больше бака = физически мёртвый чертёж (child_stranded).
        fuel_cap = _num(design.get("fuel_frac"), 1.0) * FUEL_CAP_KG
        if land[1] + 1e-9 > fuel_cap or asc[1] + 1e-9 > fuel_cap:
            return float("inf")
        return 1.25 * land[1]

    def _design_v(self, o, cand, ctx):
        """Предикат жизнеспособности V1-V6 (ТЗ §4.1, rev.2) кандидата
        cand=(family, engines_n, fuel_frac, dry_kg) в контексте ctx
        (g, v_orb, parent_keep, fuel_cap, dry_hi, rover). True — кандидат
        переживёт ПОЛНУЮ проверку среды (предфильтр, не замена: V2/V3/V4
        строже среды — 1.25×/3.125×/шеврон σ)."""
        fam, n, phi, d = cand
        g, v_orb, keep, fuel_cap, dry_hi, rover, stages = ctx
        ue, thrust, _ = self._design_basis(
            {"engine": fam, "engines": n, "stages": stages}
        )
        # V5: пол кластера и кошелёк (существующие зеркала B5).
        floor = (
            self._cluster_floor_dry(fam, n, phi * FUEL_CAP_KG, rover) * 1.12
        )
        if d + 1.0 < floor or d > dry_hi + 1.0:
            return False
        # V1+V2: точные билеты (None — физический отказ); ночь 25: V2 —
        # взлётная СПОСОБНОСТЬ (билет существует и влезает в бак ребёнка
        # после поверхностной заправки ISRU), не цена кругового рейса.
        land = self._surface_ticket(
            d, v_orb, thrust, g, ue, stages, "landing"
        )
        asc = self._surface_ticket(
            d, v_orb, thrust, g, ue, stages, "ascent"
        )
        if land is None or asc is None:
            return False
        if asc[1] + 1e-9 > (1.0 - DESIGN_MUTATION_SIGMA) * phi * FUEL_CAP_KG:
            return False
        # Ночь 25: эндоумент рождения = посадка (среда дарит посадочный
        # бассейн; взлёт ребёнок намывает сам) + запас 1.25 среды.
        need = 1.25 * land[1]
        # V4: бак ребёнка вмещает гарантию с шевроном мутации (±σ от среды).
        if need > (1.0 - DESIGN_MUTATION_SIGMA) * phi * FUEL_CAP_KG:
            return False
        # V3: геометрия бака матери (алгебра B4 с гвардом).
        f_min = max(need / CHILD_FUEL_SHARE, 1.5 * keep)
        if f_min > fuel_cap:
            return False
        # V6: сборочные ворота — собранный стек обязан уметь 20 км/с
        # (design_invalid:delta_v_short ДО гарантии; живая сцена sol-p2).
        if (
            self._staged_dv_kms(d, phi * FUEL_CAP_KG, ue, stages)
            < DESIGN_MISSION_DV_KMS
        ):
            return False
        return True

    def _viable_design(self, o, d0):
        """Дизайн-канал (ТЗ, ночь 22): детерминированный поиск жизнеспособного
        чертежа, когда легаси-гейт гарантии D0 не прошёл. Возвращает D0, если
        V(D0) прошёл (маркер жизнеспособности — решает легаси-гейт наверху),
        D*≠D0 — первого прошедшего кандидата по порядку ТЗ §4.3, None —
        пространство пусто (честный отказ, как до среза). Ноль RNG; всё —
        замкнутая форма поверх существующих мемо-кэшей."""
        ship_o = o["ship"]
        birth = self.by_id.get(ship_o["planet"]) or {}
        g = _num(birth.get("g"), 0.0)
        v_orb = _num(birth.get("v_orb"), 0.0)
        if g <= 0.0 or v_orb <= 0.0:
            return None  # мир рождения неизвестен: не угадываем (ТЗ §4.4)
        # N55 (канон §24.3 п.4): ctx.keep — та же алгебра, что и гейт
        # дизайна (_endowment_need на D0): форма ЗАГРУЗКИ гейта рождения
        # среды, §9.5-скейлинг на после-стройной массе с ценой D0.
        # До V-19 это читалось полем наблюдения; Ф3 перевела поле на
        # летающую книгу, и V3-стена (1.5×keep > кап) молча опустошала
        # ВСЁ пространство поиска (keep не зависит от кандидата) —
        # измерено зондом n55_f3_probe.py (keep_ctx 754,016.7 при
        # кап 900,000: decide=None у матки, которую среда пускает).
        keep = self._own_birth_keep_kg(o, d0)
        lim = self.design_limits
        dry_lo, dry_hi = lim.get("dry_kg", [100_000.0, 320_000.0])
        fuel_lo, fuel_hi = lim.get("fuel_frac", [0.35, 1.6])
        cl_lo, cl_hi = int(lim.get("engines", [1, CLUSTER_MAX])[0]), int(
            lim.get("engines", [1, CLUSTER_MAX])[-1]
        )
        stages = int(_num(d0.get("stages"), 1) or 1)
        rover = self._design_rover_count()
        ctx = (g, v_orb, keep, ship_o["fuel_cap"], dry_hi, rover, stages)
        d0_v = (
            d0["engine"],
            int(_num(d0.get("engines"), 1) or 1),
            float(_num(d0.get("fuel_frac"), fuel_lo)),
            float(_num(d0.get("dry_kg"), dry_lo)),
        )
        if self._design_v(o, d0_v, ctx):
            return d0  # D0 жизнеспособен: легаси-гейт решает наверху
        # §4.3: семейство — f0, затем лестница по убыванию яруса (дешевле
        # билеты при большей ue), затем химический TWR-фоллбэк; всё —
        # tech_unlocked (firewall I-1: среда клампит, бот не спамит).
        ladder = [
            fam
            for fam in ("nuclear-pulse", "fusion", "nuclear-thermal",
                        "electric-ion", "chemical")
            if self.tech_unlocked.get(fam)
        ]
        fams = [str(d0_v[0]), *(f for f in ladder if f != str(d0_v[0]))]
        # Кластер: n0, затем по близости; бак: phi0, затем вверх (V4) и вниз
        # (пол кластера) перекрёстно; сухая: лесенка 0.8 до пола (ТЗ §4.2).
        n0 = d0_v[1]
        n_ladder = list(dict.fromkeys(
            [n0, *sorted(range(cl_lo, cl_hi + 1), key=lambda n: (abs(n - n0), n))]
        ))
        phi0 = min(fuel_hi, max(fuel_lo, d0_v[2]))
        phis = [phi0]
        for k in range(1, DESIGN_TANK_RUNGS + 1):
            phis.append(min(fuel_hi, phi0 * DESIGN_TANK_UP_STEP ** k))
            phis.append(max(fuel_lo, phi0 * DESIGN_TANK_DOWN_STEP ** k))
        phis = list(dict.fromkeys(round(p, 2) for p in phis))
        for fam in fams:
            for n in n_ladder:
                for phi in phis:
                    floor = (
                        self._cluster_floor_dry(
                            fam, n, phi * FUEL_CAP_KG, rover
                        )
                        * 1.12
                    )
                    # N56 (канон §25.3 п.3): старт лесенки зажимается ВВЕРХ
                    # до пола кластера колонки. Под полом обшивка не
                    # закрывается (V5 отсекает КАЖДУЮ ступень), а лестница
                    # умела только спускаться — колонка с полом выше dry(D0)
                    # была мертва ЦЕЛИКОМ, хотя на самом полу физика есть
                    # (измерено на живом флоте: кандидат (NTP, n1, phi 0.84,
                    # dry 141,028) проходил все шесть V, но лежал в 7.3 т
                    # ВЫШЕ старта 133,727 — недостижим; зонд
                    # n56_designer_probe.py). Дешёвые-первыми сохранено:
                    # лестница по-прежнему спускается от старта.
                    d = max(d0_v[3], floor)
                    seen = set()
                    for _ in range(DESIGN_DRY_RUNGS + 2):
                        cand = (fam, n, phi, d)
                        key = (fam, n, phi, round(d, 1))
                        if key not in seen:
                            seen.add(key)
                            if self._design_v(o, cand, ctx):
                                return {
                                    "engine": fam,
                                    "stages": stages,
                                    "dry_kg": round(d, 1),
                                    "fuel_frac": round(phi, 2),
                                    "hold_frac": d0.get("hold_frac"),
                                    "engines": n,
                                    "traits": d0.get("traits"),
                                }
                        d_next = max(floor, round(d * DESIGN_DRY_STEP, 1))
                        if d_next >= d:
                            break  # сошлись к полу: ниже физики нет
                        d = d_next
        return None

    def _affordable_inter_star(self, o):
        """N59 (канон §27.2): самый дешёвый ДОСТУПНЫЙ межзвёздный ряд меню
        к звезде, ОТЛИЧНОЙ от текущей (мёртвой) цели и от дома. Цены —
        только кэш меню (окружения); None — таких строк нет."""
        ship = o["ship"]
        dead = self.target_star
        best_star, best_fuel = None, None
        for t in (self.targets or {}).values():
            if not isinstance(t, dict) or not t.get("inter"):
                continue
            star = t.get("star")
            if not star or star == dead or star == ship["star"]:
                continue
            if not t.get("ok") or not t.get("land_ok", True):
                continue  # только честно доступные строки (меню решает)
            fuel = t.get("fuel")
            if fuel is None or fuel == float("inf"):
                continue
            if best_fuel is None or fuel < best_fuel:
                best_star, best_fuel = star, fuel
        return best_star

    def _when_orbiting(self, o):
        self.land_tick, self.stall_ref = None, None
        ship = o["ship"]
        hold, fuel = ship["hold"], ship["fuel"]
        rover = ship["rover"] and not self.no_rover
        # 2026-12-05: завод буса работает и в орбите. Застрявший корабль
        # (топлива меньше посадочного билета, а строить не из чего) сначала
        # перегоняет трюмную руду в бак: масса уходит в топливо, а не за борт.
        # Диагностика 2026-12-05: 5 из 7 кораблей висели в орбите с баками
        # 3-21 т при полных трюмах 36-80 т и отказами not_enough_fuel x773.
        landing = ship.get("landing_fuel")
        if (
            landing is not None and landing > 0.0 and fuel < landing
            and hold > 0.0
        ):
            need = min(hold, max(0.0, landing - fuel) * 1.1 + EPS_KG)
            return {"type": "refine", "kg": need}
        # --- N27-C (program stage 5): SPENT-STAGE MANAGEMENT -----------------
        # The post-ascent moment: parked in orbit with the pool below the
        # bottom stage's designed propellant share, the stage's structure
        # is dead mass every later burn carries (the same sequential book
        # the environment's own staged tickets price sheds after its burn).
        # The honest pilot cycle: demount it into the hold as production
        # stock (recycle_stage, one poll per stage), then -- once the
        # fleet PROVED the chain -- remelt the booked scrap into feedstock
        # (recycle_scrap, the plant's own power-paced budget is the batch).
        # Designed stacks ONLY: the uniform observation publishes no
        # per-stage state at all, so a uniform pilot's decisions stay
        # byte-identical (the slice-8 information boundary, not a guard).
        stage_action = self._spent_stage_action(o)
        if stage_action is not None:
            return stage_action
        # 2026-12-04: цена копии — сумма компонент потомка x 1.25; точное
        # значение приходит в наблюдении (genome.build_cost_kg).
        # 2026-12-06: сравниваем с ЧЕРТЕЖОМ, который реально предложим
        # (см. _child_build_cost) — иначе жирный геном стерилизует колониста.
        build_cost = self._child_build_cost(o)
        can_build = o["ships_total"] < FLEET_LIMIT and hold >= build_cost
        # Bug fix (2026-12-03): a downgraded pioneer may go back to its star
        # target when the tank geometry allows the flight again (a bigger
        # tank, a lighter hold). Before this, the first-generation downgrade
        # was permanent and the fleet never expanded past the home system.
        if (self.role == "local" and self.target_star
                and ship["star"] != self.target_star
                and self._star_flight_possible(o)):
            self.role = "pioneer"
        pioneer = self.role == "pioneer"
        # Демотируем ТОЛЬКО когда перелёт физически не влезает в бак. Раньше
        # здесь также проверялся _launch_planet(o) is None — то есть «сейчас не
        # по карману», и пионера понижали за простое отсутствие топлива: он
        # никогда не копил на старт, и флот навсегда оставался в своей системе.
        pioneer_stuck = False
        if pioneer:
            ticket_now = self._star_ticket(o)
            ticket_empty = self._star_ticket(o, empty=True)
            # The flight is stuck when the ticket does not fit the TANK, or
            # when it fits the tank but not the CURRENT fuel (the target menu
            # prices the current hold; a full hold makes the ticket heavier).
            if not self._star_flight_possible(o) or ship["fuel"] + EPS_KG < ticket_now * self.margin:
                if ship["hold"] > 0.0 and (
                        ship["fuel"] + ship["hold"]
                        >= ticket_empty * self.margin + EPS_KG):
                    pioneer_stuck = True  # ISRU can turn the hold into the ticket
                elif (
                    self._star_ticket(o, empty=True) * self.margin + EPS_KG
                    <= ship["fuel_cap"]
                ):
                    pioneer_stuck = True  # jettison is the only way
                else:
                    # N59 (канон §27.2): назначенная цель не помещается в бак
                    # НИ ПРИ КАКОМ заполнении. Честная альтернатива — ДОСТУПНАЯ
                    # межзвёздная строка меню ДРУГОЙ звезды (цены меню —
                    # единственный источник): перебор цели лучше молчаливой
                    # демотации; если строк нет — та же честная демотация.
                    _alt = self._affordable_inter_star(o)
                    if _alt is not None:
                        self.target_star = _alt
                        if self._star_flight_possible(o):
                            if ship["fuel"] + EPS_KG \
                                    >= self._star_ticket(o) * self.margin:
                                pass  # новая цель доступна сейчас: шаг 3 выкупит
                            else:
                                pioneer_stuck = True  # новая цель: копим
                    else:
                        self.role, pioneer = "local", False  # до другой звезды так не долететь
        # 1) стройка: копия — самый быстрый рост флота. Первопроходец перед стартом не
        #    строит (копит топливо), кроме случая, когда руда в трюме мешает старту.
        #    EVO-V1: при каждой стройке предлагается новый чертёж, чтобы
        #    поколение N+1 отличалось от N (двигатель, ступени, масса, traits).
        #    Топливо родителя должно покрыть жизнеспособного потомка (40% бака).
        #    TZ-DESIGN-CHANNEL (ночь 22, остаток №2 ночи 17 «дизайн-стена»):
        #    когда легаси-гейт гарантии НЕ прошёл для D0, пилот ИЩЕТ
        #    жизнеспособный чертёж в существующих ручках (V1-V6, ТЗ §4:
        #    точные билеты, ноль новых физических констант). Поиск — только
        #    в мёртвом для легаси-гейта состоянии (после can_build): сцены,
        #    где пульс-гейт проходит, идут прежним путём байт-в-байт. В
        #    стеновом состоянии суждение ТОЧНОЕ для самого D0 (пульс —
        #    приближение; его завышение — тот же класс стены, rev.2 §1а)
        #    и для кандидатов лестницы: первый прошедший V побеждает;
        #    пустое пространство — честный None, как до среза. Среда всё
        #    равно реферирует КАЖДУЮ стройку по полной алгебре
        #    (firewall I-1: боты предлагают, мир решает).
        search_design = None
        d0 = None
        if can_build and (not pioneer or hold > self._max_cargo(self.margin)):
            d0 = self._child_design(o)
            if self._endowment_ok(o):
                # N55 (канон §24.3 п.5): зеркальный V6-гейт сборки на
                # легаси-пути. Измерено (зонд n55_f2_probe.py, живой флот
                # полного эндовмента): легаси-путь предлагал d0 со
                # стейджированным dv 17.28 < 20 — СРЕДА отказывала КАЖДЫЙ
                # редрафром (design_invalid:delta_v_short ×23, SHIP_BUILT=0
                # за 19 лет) — бот спамил невыполнимым, которое его
                # СОБСТВЕННОЕ зеркало V6 знает (поиск V6 держит по
                # построению, легаси-путь — не спрашивал). Провал ->
                # падение в поиск (та же дисциплина, что у ядра:
                # «не долбим невыполнимое»).
                _ue_d0, _t_d0, _s_d0 = self._design_basis(d0, "landing")
                if (
                    self._staged_dv_kms(
                        _num(d0.get("dry_kg"), 0.0),
                        _num(d0.get("fuel_frac"), 1.0) * FUEL_CAP_KG,
                        _ue_d0,
                        int(_num(d0.get("stages"), 1) or 1),
                    )
                    >= DESIGN_MISSION_DV_KMS
                ):
                    return {"type": "build", "design": d0}
            search_design = self._viable_design(o, d0)
            if search_design is not None:
                # Топливо сейчас коротко (V3 геометрию бака уже прошёл) или
                # трюм не тянет цену кандидата — падаем в мобилизацию
                # ниже: она дозаправит под f_need(D*) (согласованность
                # веток: та же алгебра, один и тот же чертёж).
                if (self._endowment_ok(o, search_design)
                        and ship["hold"] + EPS_KG
                        >= self._child_build_cost(o, search_design)):
                    return {"type": "build", "design": search_design}
        # 1б) замок груза: строить было нельзя (флот полон) или нечем.
        #     Сначала — ISRU: руда в трюме это топливо, а не балласт. Если
        #     после перегонки бака хватает на межзвёздный билет, груз
        #     становится топливом (масса сохраняется), и пионер летит.
        #     Jettison — только когда и это не помогает (2026-12-05: из-за
        #     реальной скорости роверов пионеры стояли с полными трюмами
        #     и пустыми баками, хотя биллет стоил 111-134 т при 5 ступенях).
        if pioneer_stuck and ship["hold"] > 0.0:
            need = self._star_ticket(o, empty=True) * self.margin + EPS_KG - ship["fuel"]
            if need > 0.0 and ship["fuel"] + ship["hold"] >= need:
                return {"type": "refine", "kg": min(ship["hold"], need)}
            return {"type": "jettison"}
        # 2) после not_enough_fuel — копать: руда со склада через recall попадает в бак.
        #    Высадка стоит топлива: если его нет даже на посадку, копать нечего —
        #    не долбим невыполнимое (иначе зонд вечно спамит отказами).
        if self.fuel_blocked:
            # N33: врата КОЛОДЦА + can_land-зеркало и здесь — иначе после
            # отказа not_enough_fuel бот тут же предлагал невыполнимую
            # высадку, а _validate молча съедал её без обратной связи.
            if rover and ship.get("can_land") is not False \
                    and self._well_round_trip_ok(o):
                return {"type": "deploy"}
            self.fuel_blocked = False                 # копать нечем: остаёмся с тем, что есть
        # DRONE-F: ровер улетел работать на другую планету — догоняем его:
        # без него здесь не добыть и не заправиться. Не по карману — ждём...
        # ФИКС заморозки (2026-12-06): «ждём» оказалось вечным — флоты по
        # 16 тыс. лет стояли без единого действия, пока ровер погибал там,
        # где его никто не ждал (диагностика evo_headless y=17922). Теперь
        # при неподъёмном воссоединении корабль садится ЗДЕСЬ и поднимает
        # добычу на месте: запасной ровер сходит с борта или печатается из
        # трюма (deploy честно откажет, если не по средствам); если старый
        # ровер там погиб, среда разрешит это при посадке (ROVER_LOST) —
        # а воссоединение остаётся целью, когда топливо накопится.
        away = ship.get("rover_planet")
        if away and away != ship["planet"]:
            t = self.targets.get(away)
            affordable = bool(t["ok"]) if t else (
                fuel >= self._hop_cost(hold) * self.margin + EPS_KG
            )
            if affordable:
                return {"type": "travel_to_planet", "planet_id": away}
            if (ship.get("can_land") is not False
                    and (rover or hold >= ROVER_BUILD_KG)):
                return {"type": "deploy"}
            return None                              # копить негде: ровер не здесь
        # 3) первопроходец: старт, когда есть цель, на которую хватает топлива
        #    (с учётом торможения/посадки — вердикт среды в меню целей).
        if pioneer:
            launch = self._launch_planet(o)
            if launch is not None:
                return {"type": "travel_to_planet", "planet_id": launch}
            # 2026-12-05: трюм первопроходца — это запас топлива, а не балласт:
            # завод буса перегоняет руду в бак (refine), прежде чем сбрасывать
            # её за борт или демотировать пионера. Демотация — только когда
            # перегонять уже нечего (руда кончилась, топлива не хватает).
            space = ship["fuel_cap"] - fuel
            if hold > 0.0 and space > EPS_KG:
                return {"type": "refine"}
            if rover:
                hop = self._hop_candidate(o, mine_only=True)
                # N33: бюджет — меню среды (легаси-формула лишь для целей
                # без котировки).
                if hop is not None and fuel >= self._hop_affordable_kg(o, hop["id"], rover):
                    return {"type": "travel_to_planet", "planet_id": hop["id"]}
                if self._depot_target(o) > 0.0:
                    # N33: врата КОЛОДЦА — даже пионеру нельзя входить
                    # в колодец, который он не покинет с миссией.
                    if self._well_round_trip_ok(o):
                        return {"type": "deploy"}    # копим топливо здесь
                    return None                      # колодец не по карману: ждём/ищем другое
                return None                          # копить нечего: ждём (например, места во флоте)
            self.role = "local"
        # 4) своя система: разведка непосещённых планет, затем добыча под стройку/заправку
        #    N33: бюджет перелёта — МЕНЮ СРЕДЫ (staged + посадочный резерв);
        #    пульс-эра _hop_budget (≈2739 т при баке 900 т) держал первое
        #    поколение в колыбели навсегда — теперь вердикт меню решает.
        hop = self._hop_candidate(o)
        if hop is not None and fuel >= self._hop_affordable_kg(o, hop["id"], rover):
            return {"type": "travel_to_planet", "planet_id": hop["id"]}
        # Гарантия рождения блокирует стройку ТОПЛИВОМ, а не рудой (ночь 17):
        # матка с достаточным трюмом мобилизует его в бак (ISRU 1:1) — та же
        # дисциплина, что у пионера (pioneer_stuck refine), иначе вечный
        # decide=None: depot_target=0 (руды хватает), hop нет, аварийная
        # refine-ветка требует fuel<MIN (не про стройку). Цифры случая:
        # need 169.6 т против endowment 154.9 т при 280 т руды в трюме и
        # баке 900 т — перегонка ~37 т разблокирует копию.
        # TZ-DESIGN-CHANNEL (ночь 22): мобилизация судит ТОТ ЖЕ чертёж, что
        # предложит ветка стройки — найденный поиском (точные билеты,
        # включая D0 в стеновом состоянии), а не пульс-легаси D0; без
        # находки — легаси-алгебра D0 байт-в-байт.
        if can_build and hold > 0.0 and not self._endowment_ok(o):
            f_need = self._build_fuel_need(o, search_design)
            if (f_need is not None and ship["fuel_cap"] + EPS_KG >= f_need
                    and fuel + hold + EPS_KG >= f_need
                    and fuel + EPS_KG < f_need):
                # EPS on the thirst side too: at fuel == f_need up to a
                # float residue the old bare `fuel < f_need` emitted an
                # eternal ~0-kg refine (found by the night-25 mobilization
                # re-scene: the mother tanks exactly to the target and the
                # bot kept "refining" 5.8e-11 kg forever).
                return {"type": "refine", "kg": min(hold, f_need - fuel)}
        if rover and ship["planet"] != self.bored and self._depot_target(o) > 0.0:
            # N33: врата КОЛОДЦА (посадка+подъём+ходка) и зеркало can_land —
            # до этой ночи зонд предлагал deploy по одному только посадочному
            # билету (can_land=True при 277 т!) и молча ветировался в
            # _validate без обратной связи, если билет не покрывал остаток.
            if ship.get("can_land") is not False and self._well_round_trip_ok(o):
                return {"type": "deploy"}
            # N48 (E-3, «последняя миля» прибытия): ОСНОВАТЕЛЬ КОЛОНИИ.
            # Прибывший колонизатор (role=colonizer — звезда достигнута,
            # назначение исполнено) не входит в чужой колодец по
            # шахтёрским вратам N33: его миссия — ОСНОВАНИЕ. Посадка без
            # обратного билета честна, когда местная руда может НАМЫТЬ
            # взлёт — та же ISRU-физика, которой корпус живёт в колыбели
            # (живая проба E-3: probe-03-c1 прибывает к wolf-359-p1 с
            # 214 291 кг против круга колодца 294 527 — посадка
            # 155 396 влезает, взлёт 139 131 намывается на месте;
            # шахтёрские врата навечно запирали основателя на орбите —
            # заморозка класса ночи 46, теперь уже на стороне цели).
            # Условия: вердикт среды can_land не False; ПОСАДОЧНЫЙ билет
            # СРЕДЫ (landing_fuel, котировка по фактическому состоянию)
            # влезает с запасом 1.25 (дисциплина эндоумента); мир
            # ДОБЫВАЕМ (resource_rich > 0 — открытый факт intel; пустая
            # планета честно не кормит колонию). Ядро остаётся рефери
            # deploy по СВОИМ вратам — бот лишь получает право
            # ПРЕДЛОЖИТЬ основание. Правило живёт только в роли
            # colonizer: локальные/матки/пионеры продолжают ходить
            # по вратам N33 байт-в-бит (якорная дисциплина).
            if (
                self.role == "colonizer"
                and ship.get("can_land") is not False
                and _num(ship.get("landing_fuel"), 0.0) > 0.0
                and fuel + EPS_KG
                >= 1.25 * _num(ship.get("landing_fuel"), 0.0)
                and _num(
                    (self.by_id.get(ship["planet"]) or {}).get("rich"), 0.0
                ) > 0.0
            ):
                return {"type": "deploy"}
            # N33: врата закрыты, но трюм МОЖЕТ их закрыть — мобилизуем
            # руду в топливо (та же ISRU-доктрина, что у посадочного
            # rescuer): колодец входят с оплаченным обратным билетом.
            need = self._well_closure_need_kg(o)
            if (need is not None and need > EPS_KG and hold > 0.0
                    and fuel + hold + EPS_KG >= need):
                return {"type": "refine", "kg": min(hold, need)}
            # N33: колодец больше НЕ КОРМИТ этот план (дефицит больше
            # того, что бак+трюм могут закрыть) — честный вердикт
            # «здесь копать бессмысленно»: медленная планета, следующий
            # опрос уйдёт по leave-ходу (не входим — и не стоим вечно).
            if need is None or fuel + hold + EPS_KG < need:
                self.slow_planet = ship["planet"]
                # N60-A (канон §28.2а): «посадочной программы НЕТ» —
                # знание класса колодца, а не состояния бака: помечаем
                # мир выученно-мёртвым (переживёт вылет; снимет только
                # живая посадка). Дефицит топлива (need конечен) —
                # состояние, НЕ мёртвый колодец: не помечаем.
                if need is None:
                    self.dead_wells.add(ship["planet"])
            elif not self._well_round_trip_ok(o) and hold <= EPS_KG:
                # N59 (канон §27.2): колодец план не закрывает НИ ПРИ КАКОМ
                # баке (взвешивание не сходится), а мобилизовать нечего
                # (трюм пуст — refine-ветка выше не может закрыть дефицит).
                # Наблюдаемое сравнение, которое стратегический стол обязан
                # исполнить: вечное ожидание против доступной строки меню.
                # Тот же honest-leave канал (slow_planet -> leave-ход).
                self.slow_planet = ship["planet"]
            return None
        # PHYS stage 7b: трюм с рудой и голодный бак — мобилизуем трюм в
        # топливо (p-smelter на борту, ISRU 1:1). Стройка выше уже проверена;
        # если она не светит, топливо ценнее мёртвого груза.
        if hold > 0.0 and fuel < MIN_FUEL_KG:
            return {"type": "refine"}
        return None

    # --- N27-C (program stage 5): the spent-stage management cycle ---------

    def _spent_stage_action(self, o):
        """СПЕНД-СТЕПЕНЬ: отработавшая нижняя ступень становится запасом.

        Строго по ОПУБЛИКОВАННЫМ полям наблюдения (никаких чтений ядра):
        cycle 1 -- recycle_stage: нижняя ступень со spent=true (B-2/N32:
        её СОБСТВЕННЫЙ бак пуст -- дефицитное правило ядра исключает её из
        каждого firing-set, её структура -- мёртвая масса для всех
        последующих выжигов) и state="attached" или "carried"
        демонтируется в трюм как производственный лом -- легальность и
        запас трюма уже посчитаны средой в stage_verbs.recycle_stage (трюм
        не принимает массу -- бот честно не предлагает; автобус не
        сбрасывается никогда);
        cycle 2 -- recycle_scrap: когда флот ДОКАЗАЛ цепочку рециклинга
        (chain.processes_proven.recycling) и лом на борту есть, переплавка
        идёт пачкой САМОГО завода (kg опущен = бюджет мощности окна; никак
        своих порогов бот не выдумывает), пер-сплавочно для типированного
        alloy_scrap (без crust-разбавления, отсортированное имя для
        детерминизма) и без material для нетипированного лома.

        Юниформ-аппарат не получает НИ ОДНОГО из этих полей (срез 8: без
        stage_books нет и per-ступенчатого состояния) -- его решения
        побайтово прежние.

        N28-B (night-27 honest-leftovers registry item 5): the cycle's
        recycle_stage leg now covers a CARRIED bottom stage too. The
        kernel's own predicate (fleet._shed_stage) sheds structs[0]
        WHATEVER its mount state -- the night-27 live probe proved the
        environment accepts a carried-stage recycle_stage -- and the
        stage_verbs.recycle_stage card mirrors exactly that predicate,
        so the bot's honest source of legality already covers it. A
        spent carried stage is dead mass exactly like a spent attached
        one: it goes into the hold as scrap through the proven process.
        The bot still never PROPOSES detach_stage/reattach_stage
        themselves: keeping a stage for a later reuse stays the pilot's
        own deliberate choice, not the bot's.
        """
        ship = o["ship"]
        books = ship.get("stage_books") or []
        if books:
            bottom = books[0]
            # N28-B: the bottom book in EITHER mount state (the night-27
            # attached case, or a detached-but-kept carried stage) enters
            # the SAME honest cycle -- the kernel's _shed_stage takes
            # structs[0] whatever its state, and the card mirrors that.
            # Mirror rule (night 17): _validate carries the SAME
            # predicate below -- keep the two copies textually in step.
            if bottom.get("spent") and bottom.get("state") in ("attached", "carried"):
                verbs = ship.get("stage_verbs") or {}
                rec = verbs.get("recycle_stage")
                if isinstance(rec, dict) and rec.get("ok"):
                    return {"type": "recycle_stage"}
        chain = o.get("chain") or {}
        if chain.get("recycling_proven"):
            alloy = chain.get("alloy_scrap") or {}
            material = next(
                (m for m in sorted(alloy) if float(alloy[m]) > 0.0),
                None,
            )
            if material is not None:
                return {"type": "recycle_scrap", "material": material}
            if float(chain.get("scrap_kg", 0.0) or 0.0) > 0.0:
                return {"type": "recycle_scrap"}
        return None

    # --- EVO-V1: предложение чертёжа потомка ---

    def _dv_surface(self, v_orb_ms, m_ignition_kg, thrust_n, g_ms2, k_base):
        """Честный dv поверхностного прожига (та же формула, что у среды).

        dv = v_orb * T / (T - K), T = F / (m0 * g); при T < 1 программа
        круче (K подмешивается к hover-физике). None — прожиг физически
        невозможен (T <= K или кратность вышла за класс программ).
        """
        if v_orb_ms <= 0.0 or m_ignition_kg <= 0.0 or thrust_n <= 0.0 or g_ms2 <= 0.0:
            return None
        twr = thrust_n / (m_ignition_kg * g_ms2)
        k = k_base if twr >= 1.0 else min(twr, k_base + 0.8 * (1.0 - twr))
        if twr <= k:
            return None
        cap = ASCENT_MULT_CAP if k_base == ASCENT_K else LANDING_MULT_CAP
        mult = twr / (twr - k)
        if mult > cap:
            return None
        return v_orb_ms * mult

    def _staged_fuel(self, final_mass_kg, dv_kms, ue_kms, stages):
        """Ступенчатая цена билета (зеркало staged_fuel_for_dv среды).

        Прямая модель: ступень сначала жжёт свою долю топлива (Циолковский
        на текущем стеке), потом сбрасывает конструкцию; цена — бисекция по
        монотонной прямой модели. inf — недостижимо вовсе.

        Performance (2026-12-12, instructions.md #35): the search re-asks the
        SAME (mass, dv, ue, stages) questions ~95% of the time (measured:
        740 calls / 40 unique per decide window), so a bounded memo returns
        the identical float the bisection would produce for those arguments
        -- a pure function of its inputs (no rng, no state), byte-identical
        decisions, ~20x fewer forward() integrations.
        """
        key = (final_mass_kg, dv_kms, ue_kms, stages)
        cache = self._staged_fuel_cache
        hit = cache.get(key)
        if hit is not None:
            return hit
        result = self._staged_fuel_compute(final_mass_kg, dv_kms, ue_kms, stages)
        if len(cache) >= 200_000:
            cache.clear()
        cache[key] = result
        return result

    def _staged_fuel_compute(self, final_mass_kg, dv_kms, ue_kms, stages):
        """The original bisection (unchanged math, called on cache misses)."""
        n = max(1, int(stages))
        ue = _num(ue_kms, UE_KMS) or UE_KMS
        if dv_kms <= 0.0 or final_mass_kg <= 0.0:
            return 0.0

        def forward(fuel_kg):
            per_fuel = fuel_kg / n
            per_struct = final_mass_kg / n
            mass = final_mass_kg + fuel_kg
            dv = 0.0
            for j in range(n):
                if mass <= 0.0:
                    break
                burn = min(per_fuel, mass)
                if burn <= 0.0:
                    break
                dv += ue * math.log(mass / (mass - burn))
                mass -= burn
                if j < n - 1:
                    mass -= min(per_struct, mass)
            return dv

        if forward(final_mass_kg * math.expm1(dv_kms / ue)) >= dv_kms:
            hi = final_mass_kg * math.expm1(dv_kms / ue)
        else:
            hi = max(1.0, final_mass_kg)
            ok = False
            for _ in range(100):
                if forward(hi) >= dv_kms:
                    ok = True
                    break
                hi *= 2.0
            if not ok:
                return float("inf")
        lo = 0.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if forward(mid) < dv_kms:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def _surface_ticket(self, final_mass_kg, v_orb_ms, thrust_n, g_ms2,
                        ue_kms, stages, phase):
        """Честный фикспойнт-билет (dv_ms, fuel_kg) на старт или посадку.

        Тот же фикспойнт, что у среды (surface_burn_ticket): бассейн топлива
        сам себе утяжеляет стек — dv пересчитывается, пока не сойдётся.
        None — физический отказ (не взлетит / не сядет).
        """
        # Performance (2026-12-12): bounded memo -- pure function of its
        # arguments (measured 160 calls / 11 unique per decide window); the
        # None result is cached too via the sentinel (byte-identical).
        key = (final_mass_kg, v_orb_ms, thrust_n, g_ms2, ue_kms, stages, phase)
        cache = self._surface_ticket_cache
        _MISS = self._ticket_missing
        hit = cache.get(key, _MISS)
        if hit is not _MISS:
            return hit
        result = self._surface_ticket_compute(
            final_mass_kg, v_orb_ms, thrust_n, g_ms2, ue_kms, stages, phase
        )
        if len(cache) >= 200_000:
            cache.clear()
        cache[key] = result
        return result

    _ticket_missing = object()

    def _surface_ticket_compute(self, final_mass_kg, v_orb_ms, thrust_n, g_ms2,
                        ue_kms, stages, phase):
        """Честный фикспойнт-билет (dv_ms, fuel_kg) на старт или посадку.

        Тот же фикспойнт, что у среды (surface_burn_ticket): бассейн топлива
        сам себе утяжеляет стек — dv пересчитывается, пока не сойдётся.
        None — физический отказ (не взлетит / не сядет).
        """
        k_base = ASCENT_K if phase == "ascent" else LANDING_K
        pool = self._staged_fuel(final_mass_kg, v_orb_ms / 1000.0, ue_kms, stages)
        if pool == float("inf"):
            return None
        for _ in range(80):
            dv = self._dv_surface(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2, k_base)
            if dv is None:
                return None
            new_pool = self._staged_fuel(final_mass_kg, dv / 1000.0, ue_kms, stages)
            if new_pool == float("inf"):
                return None
            if abs(new_pool - pool) < 1.0:
                pool = new_pool
                break
            pool = new_pool
        else:
            return None
        dv = self._dv_surface(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2, k_base)
        if dv is None:
            return None
        return (dv, pool)

    # --- Ночь 25: seq-зеркала (designed-взлёт снизу вверх, как в среде) ---

    def _surface_ticket_seq(self, final_mass_kg, v_orb_ms, thrust_n, g_ms2,
                            ue_kms_seq, fracs, phase):
        """Seq-фикспойнт-билет designed-взлёта (зеркало
        surface_burn_ticket_seq среды): гравитационные потери по тяге
        НИЖНЕЙ ступени на полном стеке зажигания (консервативно —
        сбросы только поднимают T дальше), топливо — последовательный
        ход по семьям (ue_kms_seq) с долями fracs. None — физический
        отказ. Мемо-кэш: чистая функция аргументов, байт-в-байт."""
        key = ("seq", final_mass_kg, v_orb_ms, thrust_n, g_ms2,
               tuple(ue_kms_seq), tuple(fracs) if fracs else None, phase)
        cache = self._surface_ticket_cache
        _MISS = self._ticket_missing
        hit = cache.get(key, _MISS)
        if hit is not _MISS:
            return hit
        k_base = ASCENT_K if phase == "ascent" else LANDING_K
        result = None
        pool = self._staged_fuel_seq(
            final_mass_kg, v_orb_ms / 1000.0, ue_kms_seq, fracs
        )
        if pool != float("inf"):
            # N42 (V-18, канон 12.6): зеркало следует фикспойнту среды ДОСЛОВНО
            # -- сходимость обрывает цикл, билет считается ПОСЛЕ него; 80
            # несходящихся раундов = отказ. Прежний инвертированный for/else
            # возвращал None на каждом СХОДЯЩЕМСЯ билетe (бот читал свои
            # жизнеспособные чертежи как "не взлетит" -- латентная причина
            # инертности designed-флота ночей 37-41, SHIP_BUILT=0).
            settled = False
            for _ in range(80):
                dv = self._dv_surface(
                    v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2, k_base
                )
                if dv is None:
                    break
                new_pool = self._staged_fuel_seq(
                    final_mass_kg, dv / 1000.0, ue_kms_seq, fracs
                )
                if new_pool == float("inf"):
                    break
                if abs(new_pool - pool) < 1.0:
                    pool = new_pool
                    settled = True
                    break
                pool = new_pool
            if settled:
                dv = self._dv_surface(
                    v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2, k_base
                )
                if dv is not None:
                    result = (dv, pool)
        if len(cache) >= 200_000:
            cache.clear()
        cache[key] = result
        return result

    def _staged_fuel_seq(self, final_mass_kg, dv_kms, ue_kms_seq, fracs):
        """Ступенчатая цена по ПОСЛЕДОВАТЕЛЬНОСТИ семей (зеркало
        staged_fuel_for_dv_seq среды, НОЩЬ 42: KEEP-ALL — доля топлива и ue
        свои у каждой ступени, конструкция НЕ сбрасывается между фазами,
        как и исполняет взлёт; прежний shed-кредит оценивал ракету-носитель,
        которой не летали — V-18). Мемо: чистая функция аргументов
        (байт-в-байт с прямой моделью)."""
        key = ("seq", final_mass_kg, dv_kms, tuple(ue_kms_seq),
               tuple(fracs) if fracs else None)
        cache = self._staged_fuel_cache
        hit = cache.get(key)
        if hit is not None:
            return hit
        seq = tuple(float(u) for u in ue_kms_seq)
        n = len(seq)
        if not seq or dv_kms <= 0.0 or final_mass_kg <= 0.0:
            return 0.0
        shares = None
        if fracs and len(fracs) == n:
            # Зеркало normalize_fuel_fracs среды: пол 0.02, потом нормировка.
            raw = [max(0.02, float(x)) for x in fracs]
            total = sum(raw)
            if total > 0.0:
                shares = tuple(x / total for x in raw)
        if shares is None:
            shares = (1.0 / n,) * n
        result = self._staged_fuel_seq_compute(
            final_mass_kg, dv_kms, seq, shares
        )
        if len(cache) >= 200_000:
            cache.clear()
        cache[key] = result
        return result

    def _staged_fuel_seq_compute(self, final_mass_kg, dv_kms, ue_seq, shares):
        """Бисекция по монотонной прямой seq-модели (как у среды)."""

        def forward(fuel_kg):
            # N42 (V-18, F-2): keep-all — структура остаётся в стеке всех
            # последующих фаз (зеркало staged_delta_v_seq_kms(keep=True));
            # per_struct-сброс убран вместе с shed-кредитом.
            mass = final_mass_kg + fuel_kg
            dv = 0.0
            for j, ue in enumerate(ue_seq):
                if mass <= 0.0 or ue <= 0.0:
                    break
                burn = min(fuel_kg * shares[j], mass)
                if burn <= 0.0:
                    break
                dv += ue * math.log(mass / (mass - burn))
                mass -= burn
            return dv

        hi = max(1.0, final_mass_kg)
        for _ in range(200):
            if forward(hi) >= dv_kms:
                break
            hi *= 2.0
        else:
            return float("inf")
        lo = 0.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if forward(mid) < dv_kms:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def _cluster_floor_dry(self, engine, n_eng, propellant_kg, rover_count):
        """Минимальная сухая масса, при которой корпус закрывается вокруг
        кластера из n_eng модулей (публичные константы замыкания среды).

        hull = dry - (n*mod + bus(dry) + rovers + tank) >= 0, где
        bus(dry) = BUS_REF * (dry - rovers) / (REF_DRY - REF_ROVER).
        """
        mod = ENGINE_MODULE_MASS_KG.get(engine, 18_000.0)
        rovers = max(1, int(rover_count)) * 6_000.0
        tank = TANK_KG_PER_PROP_KG * max(0.0, propellant_kg)
        denom = 1.0 - BUS_REF_TOTAL_KG / max(1.0, REF_DRY_KG - REF_ROVER_KG)
        if denom <= 0.05:
            return 100_000.0
        floor = (n_eng * mod + rovers + tank
                 - BUS_REF_TOTAL_KG * rovers / (REF_DRY_KG - REF_ROVER_KG)) / denom
        return max(100_000.0, floor)

    def _child_target_star(self, o):
        """Звезда, которую ребёнок выберет себе сам при первом опросе.

        Это точное зеркало раздачи _assign_role: для ребёнка корня номер
        звезды = (номер ребёнка - 1 + номер корня) mod N, для внука —
        размер флота на момент рождения. Мать обязана знать цель заранее:
        под неё проектируется бак и кластер (задача владельца 2026-12-07:
        «комбинирует ступени и двигатели, чтобы взлететь и долететь»).
        """
        ship = o["ship"]
        others = self._other_stars(ship["star"])
        if not others:
            return ship["star"]
        child_no = int(_num(ship.get("children"), 0)) + 1
        if self.path is None or not self.path:
            birth_idx = (child_no - 1 + max(0, self.root_idx))
        else:
            # Внук: его ships_total на первом опросе = текущий + 1,
            # birth_idx = ships_total - 1 (та же формула, что у среды).
            birth_idx = int(_num(o.get("ships_total"), 0))
        return others[birth_idx % len(others)]

    def _child_design(self, o):
        """Составить чертёж для build-действия (EVO-V1).

        Что даёт перелёт к другой звезде — это бюджет Δv, а он считается по
        ступенчатому Циолковскому: каждая отстреленная ступень снимает свою
        конструкционную массу, поэтому 3..5 ступеней дают почти вдвое больше Δv
        при том же топливе. Отсюда приоритеты:

          mother / pioneer / colonizer → Δv: худой корпус, полный бак, максимум
              ступеней, самый продвинутый из ОТКРЫТЫХ двигателей;
          local (остаётся в системе)  → грузоподъёмность: высокий hold_frac.

        Двигатель выбирается только из tech_unlocked: симулятор всё равно
        клампит чертёж к заработанному технологическому уровню (firewall I-1),
        но просить невыполнимое бессмысленно.
        """
        g = self.genome0 if isinstance(self.genome0, dict) else {}
        lim = self.design_limits
        unlock = self.tech_unlocked
        # --- EVO-V2 (2026-12-05): selection from OBSERVED outcomes ---------
        # The fleet view the pilot already receives lists every ship's
        # engine family, hop count and reached-star count -- honest
        # telemetry of the pilot's own fleet, no world truth. Engine
        # families whose carriers actually FLY (and reach other stars) are
        # handed to the next generation preferentially; a fixed exploration
        # share keeps probing the rest of the ladder so a family never gets
        # locked out by one unlucky first draw. The draw goes through the
        # constructor rng (the bot's only randomness source).
        counts: dict = {}

        def _score(fam: str) -> float:
            c = counts.get(fam)
            if not c or c["alive"] <= 0:
                return 0.0
            return (c["stars"] * 3.0 + c["hops"]) / c["alive"]

        for s in o.get("fleet", []) if isinstance(o, dict) else []:
            fam = str(s.get("engine", "")) if isinstance(s, dict) else ""
            if not fam:
                continue
            c = counts.setdefault(fam, {"alive": 0, "hops": 0.0, "stars": 0.0})
            c["alive"] += 1
            c["hops"] += _num(s.get("hops"), 0)
            c["stars"] += _num(s.get("visited_stars_n"), 0)
        candidates = [
            name for name in (
                # порядок = лестница ценности (15% исследовательская доля
                # берёт ПЕРВОГО кандидата, поэтому ион после NTP)
                "fusion", "nuclear-pulse", "nuclear-thermal", "electric-ion",
                "chemical",
            )
            if unlock.get(name)
        ]
        if candidates:
            # Observed success first; the static desire ladder breaks ties
            # (an unflown family must not beat a proven one just on desire).
            if self._rand() < 0.15:
                ranked = candidates          # exploration share
            else:
                ranked = sorted(
                    candidates,
                    key=lambda n: (-_score(n), -ENGINE_DESIREE.get(n, -1)),
                )
            engine = ranked[0]
        else:
            engine = g.get("engine", DEFAULT_ENGINE)
            ranked = [str(engine)]
        # PHYS stage 10: полная лестница семейств от выбранного вниз по у —
        # проектировщик спускается по ней, когда билет выбранного семейства
        # не влезает в бак (fusion: 240 км/с не купить никаким баком).
        _ladder = ("nuclear-pulse", "nuclear-thermal", "chemical") if engine == "fusion" \
                else ("chemical",) if engine == "nuclear-pulse" else []
        _ladder = [f for f in _ladder if (not candidates or f in candidates)]
        engine_ladder_all = [str(engine)] + [f for f in ranked[1:] if f not in (str(engine),)] + _ladder
        dry_lo, dry_hi = lim.get("dry_kg", [100_000.0, 320_000.0])
        stages_lo, stages_hi = lim.get("stages", [1, 5])
        fuel_lo, fuel_hi = lim.get("fuel_frac", [0.35, 1.6])
        hold_lo, hold_hi = lim.get("hold_frac", [0.35, 2.0])
        cl_lo, cl_hi = lim.get("engines", [1, CLUSTER_MAX])
        own_stages = max(stages_lo, int(_num(g.get("stages"), 1) or 1))
        # 2026-12-04: бюджет стройки. Потомок стоит dry x 1.25 руды, и руду
        # берёт из ТРЮМА родителя — проектировать сухую массу дороже трюма
        # бессмысленно (not_enough_mass навсегда). Клампим по своему трюму с
        # запасом на мутацию (±10%) и на подкачку склада.
        hold_budget = (
            _num(g.get("hold_cap_kg"), HOLD_CAP_KG) or HOLD_CAP_KG
        ) * 0.95 / 1.25 / 1.1
        dry_hi = min(dry_hi, max(dry_lo, hold_budget))
        # --- PHYS stage 10: проект под ЦЕЛЬ ПОЛЁТА --------------------------
        # Мать знает звезду, которую ребёнок выберет себе сам (зеркало
        # раздачи), и гравитацию места рождения. Комбинирует СТУПЕНИ
        # (максимум первопроходцу), КЛАСТЕР (тяговооружённость под честный
        # старт на этой планете) и БАК (билет до цели + посадка там + один
        # взлёт оттуда). Всё — по открытым формулам среды; среда валидирует
        # чертёж (гарантия при рождении: нежизнеспособный отклоняется).
        ship_o = o["ship"]
        birth = self.by_id.get(ship_o["planet"]) or {}
        g_birth = _num(birth.get("g"), 0.0)
        v_orb_birth = _num(birth.get("v_orb"), 0.0)
        target_star = self._child_target_star(o)
        mission_planets = [
            p for p in self.by_star.get(target_star, [])
            if p["id"] != ship_o["planet"]
        ]
        mission_planets.sort(key=lambda p: (-_num(p.get("rich"), 0.0), p["id"]))
        tgt = mission_planets[0] if mission_planets else None
        ue_child = _ue_of(engine)
        # TZ-DESIGN-CHANNEL: общая точка с поиском (анти-дрейф пола кластера).
        rover_child = self._design_rover_count()
        # N43 (V-20): the ZBO blocks the mission's cryo tankage demands --
        # 0 for every local mission, every no-cryo family and every closed
        # gate (the design key appears only when the physics demands it).
        zbo_blocks = 0
        if self.role == "local":
            # Грузовик своей системы: трюм важнее, НО класс тот же: ворота
            # сборки среды (delta_v_short, PROBE_MISSION_DV_KMS) проверяют
            # КАЖДЫЙ потомок — N56 (канон §25.3 п.2): легаси-строка
            # fuel_lo + 0.3·range давала frac 0.72 (стейджированный dv
            # 14.6 < 20, измерено на легаси- и реальной сценах) —
            # гарантированный отказ сборки. Пол — та же инверсия, та же
            # маржа; семья, не закрывающая пол, остаётся за decide-
            # зеркалом V6 (N55 §24.3 п.5) и поиском.
            dry = round(dry_lo + 0.5 * (dry_hi - dry_lo), 1)
            stages = own_stages
            _asm_floor_frac = 1.15 * self._staged_fuel(
                dry, DESIGN_MISSION_DV_KMS, ue_child, stages
            ) / FUEL_CAP_KG
            fuel = round(max(
                fuel_lo + 0.3 * (fuel_hi - fuel_lo),
                min(fuel_hi, _asm_floor_frac),
            ), 2)
            hold = round(hold_lo + 0.7 * (hold_hi - hold_lo), 2)
            n_eng = int(max(cl_lo, min(cl_hi, _num(g.get("engines"), 1) or 1)))
            floor = self._cluster_floor_dry(engine, n_eng, fuel * FUEL_CAP_KG, rover_child) * 1.12
            dry = round(max(dry, min(floor, dry_hi)), 1)
        else:
            # Матка растит будущих первопроходцев, первопроходец летит сам,
            # колонист оставляет запасной вариант — всем нужен максимум Δv.
            stages = stages_hi
            hold = round(hold_lo + 0.2 * (hold_hi - hold_lo), 2)
            # Билет миссии РЕБЁНКА (не роль родителя!): дети матки — это и
            # есть первопроходцы, поэтому смотрим на цель, которую ребёнок
            # выберет сам: чужая звезда — межзвёздный билет (2 x крейсерская
            # семейства), другая планета своей системы — внутрисистемный.
            if tgt is not None and tgt["star"] != ship_o["star"]:
                inter_mission = True
            elif tgt is not None and tgt["id"] != ship_o["planet"]:
                inter_mission = False
            else:
                inter_mission = None  # резервный вариант без перелёта
            # PHYS stage 10 (диагностика заморозки 2026-12-07): чертёж обязан
            # быть В РАМКАХ ВОЗМОЖНОГО (задача владельца) — по КОШЕЛЬКУ матери
            # (dry_hi = её трюм/1.25) и по БАКУ (билет миссии <= fuel_hi).
            # Жирное семейство (fusion: крейсер 120 км/с -> билет 240 км/с)
            # не влезает ни в какой бак — лестница семейств спускается вниз,
            # пока билет не сойдётся; пол кластера зажимает модули и бак.
            engine_ladder = engine_ladder_all
            dry = round(dry_lo + 0.25 * (dry_hi - dry_lo), 1)
            fuel = fuel_lo
            n_eng = int(max(cl_lo, min(cl_hi, _num(g.get("engines"), 2) or 2)))
            mission_fuel = 0.0
            # F-3 (канон §19.3, ночь 47): мission-pass — если МИССИЯ на
            # назначенную звезду не закрывается НИ одной семьёй (билет или
            # V7-посадка), ЧЕСТНЫЙ резерв протокола — локальный потомок
            # (inter_mission=None, «резервный вариант без перелёта»), а не
            # мусорное состояние последней опробованной семьи: цена потомка
            # читается вратами колодца/целями добычи, и мёртвый межзвёздный
            # чертёж искажал бы весь локальный ход (находка примирения N47:
            # пин N33 well-closure читал цену мусора). Ребёнок при рождении
            # сам переоценит цель по фактическому ходу (_assign_role).
            for _mission_pass in range(2):
              for fam in engine_ladder:
                ue_fam = _ue_of(fam)
                thrust_fam = ENGINE_THRUST_KN.get(fam, 3000.0) * 1000.0
                if inter_mission is True:
                    dv_m = 2.0 * CRUISE_STAR_BY_ENGINE.get(fam, CRUISE_STAR_KMS)
                elif inter_mission is False:
                    dv_m = 2.0 * CRUISE_SYS_KMS
                else:
                    dv_m = 0.0
                engine = fam
                fuel = fuel_lo
                n_eng = int(max(cl_lo, min(cl_hi, _num(g.get("engines"), 2) or 2)))
                feasible = False
                # N48 (канон §20): бронь прибытия этой семьи (сброс на входе
                # в 12-цикл — путь «честной попытки» floor>dry_hi уходит на
                # continue ДО прайсинга и не должен читать мусор; False =
                # ряд без брони, для inter-миссии семья отказывает).
                _arr_ok = False
                prev_state = None
                for _ in range(12):
                    # Стабильность: полный проход без изменений состояния —
                    # чертёж сошёлся (кошелёк, бак и TWR согласованы).
                    state = (dry, fuel, n_eng)
                    if state == prev_state:
                        feasible = True
                        break
                    prev_state = state
                    prop = fuel * FUEL_CAP_KG
                    floor = self._cluster_floor_dry(fam, n_eng, prop, rover_child) * 1.12
                    if floor > dry_hi + 1.0:
                        # Не по кошельку: меньше топлива (бак тяжелее корпуса),
                        # затем меньше модулей; на нижней границе — сухой
                        # минимум кошелька (валидатор проверит замыкание).
                        # N56 (канон §25.3 п.1): бак не сжимается НИЖЕ
                        # сборочного пола класса — под полом конструкция
                        # мертва у ворот delta_v_short среды ещё ДО
                        # кошелька. Измерено (n56_loop_trace.py, сцена
                        # сида 900 т): трим 0.15 уводил frac 1.42 -> 0.98
                        # (dv 17.85 < 20) и фикспойнт осцилляции честно
                        # сходился на зомби — ниже пола бак не существует.
                        _cls_floor_frac = 1.15 * self._staged_fuel(
                            dry, DESIGN_MISSION_DV_KMS, ue_fam, stages
                        ) / FUEL_CAP_KG
                        _fuel_min = max(fuel_lo, _cls_floor_frac)
                        if fuel > _fuel_min + 0.011:
                            fuel = round(max(_fuel_min, fuel - 0.15), 2)
                        elif n_eng > cl_lo:
                            n_eng -= 1
                        else:
                            # Последняя честная попытка: максимальный корпус
                            # кошелька с класс-легальным баком. Семья, чей
                            # пол и на dry_hi выше fuel_hi, мертва для этой
                            # миссии — существующий глагол need_frac >
                            # fuel_hi: лестница семей спускается.
                            _cls_hi = 1.15 * self._staged_fuel(
                                dry_hi, DESIGN_MISSION_DV_KMS, ue_fam, stages
                            ) / FUEL_CAP_KG
                            if _cls_hi > fuel_hi + 1e-6:
                                break
                            dry = round(dry_hi, 1)
                            fuel = round(max(fuel, _cls_hi), 2)
                            feasible = True  # честная попытка; живучесть судит среда
                        continue
                    dry = round(max(dry_lo + 0.25 * (dry_hi - dry_lo), floor), 1)
                    # Честный билет при УХУДШЁННОМ ue потомка нельзя знать
                    # заранее (наработка мутирует) — считаем по номиналу, а
                    # запас 1.15 покрывает деградацию и мутацию ±10%.
                    mission_fuel = self._staged_fuel(
                        dry, dv_m, ue_fam, stages
                    ) if dv_m > 0.0 else 0.0
                    # N43 (V-20, canon §14.10): an interstellar CRYO child
                    # must hold its tanks through the cruise. The honest
                    # engineering answer is ZBO: the child books fission
                    # blocks sized to its own tankage's cooler demand at the
                    # deep-cruise parasitic floor -- with the coolers fed
                    # the cruise boils nothing and the mission ticket keeps
                    # its size (the no-power floor of the same tankage
                    # exceeds ANY tank: passive LH2 over light-years is
                    # dead hardware, and a ladder that priced it would stop
                    # birthing at all -- the physics verdict, not a
                    # regression). One SP-100 block covers many tanks
                    # (100 kWe vs a ~7 kW cooler demand per 200 t of LH2);
                    # the pair split follows the catalog's O/F. The ONE
                    # physics module does the arithmetic (no formula
                    # copies). GATED: VON_CRYO=0 keeps even the design
                    # channel on the exact pre-slice books.
                    if inter_mission is True and mission_fuel > 0.0:
                        from vnp_sim.engineering import cryo as _cryo_mod
                        from vnp_sim.universe.genome import (
                            REACTOR_BLOCK_KW,
                            REACTOR_BLOCKS_MAX,
                        )
                        from vnp_sim.universe.propulsion import (
                            CHEM_STAGE_O_F,
                            family_legal_kinds,
                        )

                        _pair = tuple(
                            k for k in family_legal_kinds(engine)
                            if k in _cryo_mod.CRYO_REAGENT
                        ) if _cryo_mod.CRYO else ()
                        # N48 (канон §20, датированная поправка
                        # «наследованные вещества»): хвост и бронь ZBO ценят
                        # то, что ребёнок ФАКТИЧЕСКИ понесёт. Ребёнок
                        # наследует бки МАТЕРИ (apply_design: без явных kinds —
                        # родительские, ресайз рождением: хвост режется,
                        # последняя достаётся новым ступеням); юниформ-мать
                        # (kind'ов нет) рождает storable-ребёнка — НИЧЕГО не
                        # кипит, хвост/бронь не существуют. Виды СЕМЕЙСТВА —
                        # это паспорт двигателя, а не бак ребёнка: ценить их —
                        # ложный отказ юниформ-конвейера (storable не кипит —
                        # потому реальная инженерия межзвёздных зондов его и
                        # не использует... наоборот: потому стorable и
                        # живёт веками). Физический хвост существует только
                        # у designed-cryo-линий (находка ночи 46 — 8.2 Мт —
                        # именно про LH2-на-блоках ряд).
                        _mom_kinds = [
                            str(k) for k in (g.get("stage_tank_kinds") or ()) if k
                        ]
                        if _mom_kinds:
                            _mom_kinds = (
                                _mom_kinds + [_mom_kinds[-1]] * stages
                            )[:stages]
                        _fam_legal = family_legal_kinds(engine)
                        _child_cryo = any(
                            k in _cryo_mod.CRYO_REAGENT and k in _fam_legal
                            for k in _mom_kinds
                        )
                        if not _child_cryo:
                            _pair = ()
                        if _pair:
                            _shares = (
                                {
                                    "LH2": 1.0 / (1.0 + CHEM_STAGE_O_F),
                                    "LOX": CHEM_STAGE_O_F
                                    / (1.0 + CHEM_STAGE_O_F),
                                }
                                if len(_pair) > 1
                                else {_pair[0]: 1.0}
                            )
                            from vnp_sim.engineering.components import (
                                REAGENTS,
                            )

                            _zbo_w = 0.0
                            for _k in _pair:
                                _mass = mission_fuel * _shares.get(_k, 0.0)
                                _sat, _vap = _cryo_mod.CRYO_REAGENT[_k]
                                _area = _cryo_mod.tank_area_m2(
                                    _mass,
                                    REAGENTS[_k].density_kg_m3,
                                )
                                _zbo_w += _cryo_mod.zbo_watts(
                                    _cryo_mod.tank_heat_w(
                                        _area, _sat, 0.0
                                    ),
                                    _sat,
                                )
                            if _zbo_w > 0.0:
                                zbo_blocks = min(
                                    REACTOR_BLOCKS_MAX,
                                    math.ceil(
                                        _zbo_w
                                        / (REACTOR_BLOCK_KW * 1000.0)
                                    ),
                                )
                            # N48 (канон §20): МЁРТВЫЙ ХВОСТ транзита —
                            # забронированные выше блоки УМИРАЮТ в круизе
                            # (каскад N46-II: одно поколение умирает ВМЕСТЕ,
                            # thr = REACTOR_FAIL_FRACTION × REACTOR_RATED_S
                            # = 15 сим-лет непрерывной работы; дубликаты
                            # износа схлопываются, число блоков окно НЕ
                            # расширяет) — дальше танки кипят ПАССИВНО
                            # весь остаток тысячелетнего перелёта. Поиск
                            # обязан отклонить такой ряд САМ (ТЗ экспансии
                            # §4.3: никаких мертворождённых миссионеров):
                            # СУЩЕСТВУЮЩАЯ оценка пассивного пола N43
                            # (безопасная сторона: шина 280 К, flux=0 —
                            # ядро с живым route-flux котирует дороже) по
                            # долям той же пары, базис — полный бак
                            # кандидата (выжиг разгона происходит ВНУТРИ
                            # окна ZBO — строго консервативен); отказ —
                            # существующий need_frac > fuel_hi (никакого
                            # спец-правила). Дистанция — ОТКРЫТЫЙ факт
                            # intel (Class-A астрометрия, position);
                            # легаси-снимок без позиций = фолбэк без
                            # дрейфа (ядро-меню всё равно честно откажет
                            # каскадом). Xenon/storable в CRYO_REAGENT не
                            # входят — _pair пуст — строка не тронута.
                            _home_xyz = self.star_pos.get(ship_o["star"])
                            _tgt_xyz = self.star_pos.get(target_star)
                            if _home_xyz and _tgt_xyz:
                                from vnp_sim.universe.propulsion import (
                                    REACTOR_FAIL_FRACTION,
                                    REACTOR_RATED_S,
                                )
                                from vnp_sim.universe.sim import LIGHT_YEAR_M

                                _v_fam = (
                                    CRUISE_STAR_BY_ENGINE.get(
                                        fam, CRUISE_STAR_KMS
                                    )
                                    * 1000.0
                                )
                                if _v_fam > 0.0:
                                    _transit_s = (
                                        math.dist(_home_xyz, _tgt_xyz)
                                        * LIGHT_YEAR_M
                                        / _v_fam
                                    )
                                    _tail_s = max(
                                        0.0,
                                        _transit_s
                                        - REACTOR_FAIL_FRACTION
                                        * REACTOR_RATED_S,
                                    )
                                    if _tail_s > 0.0:
                                        _prop = fuel * FUEL_CAP_KG
                                        for _k in _pair:
                                            mission_fuel += (
                                                _cryo_mod
                                                .design_transit_drift_kg(
                                                    _prop
                                                    * _shares.get(_k, 0.0),
                                                    _k,
                                                    _tail_s,
                                                )
                                            )
                    # F-3 (канон §19.3, ночь 47): V7 «ARRIVAL CLOSURE» —
                    # межзвёздный ребёнок обязан СЕСТЬ на назначенную
                    # звезду (хотя бы один мир, С МИССИОННЫМ трюмом
                    # dry+hold·HOLD_CAP) и провезти посадочный билет в
                    # СВОЁМ баке: design, который только долетает до звезды
                    # — мертворождённый миссионер (слепота H-6 §19.2: дети
                    # alpha-cen рождались с inf-строками меню и замораживали
                    # родословную). Отказ семейства — тот же механизм, что
                    # и need_frac>fuel_hi: break внутреннего цикла —
                    # лестница семей спускается дальше, среда всё равно
                    # реферирует рождение по полной алгебре (I-1).
                    _v7_land = None
                    if inter_mission is True and target_star:
                        # F-3 (финальная редакция, ночь 47 — по полной цепочке
                        # живых прогонов): V7 = ТОЛЬКО БРОНИРОВАНИЕ. Бронируем
                        # посадочный билет богатейшего ПРИЗЕМЛЯЕМОГО мира цели
                        # на сухой массе (новорождённый пионер прибывает пустым;
                        # грузо-цикл колонии защищён СВОИМИ вратами: N33
                        # многотрипный doctrine + F-2 пустой-трюм базис + врата
                        # колодца). МИССИЮ РЕАЛЬНОГО ребёнка судит F-2 в
                        # runtime по его фактическому состоянию (двойное
                        # гейтование на уровне дизайна убирало рождения: гейт с
                        # полным трюмом — 0 рождений за 51 640 лет; break на
                        # None-посадке в середине итерации — вечный decide=None,
                        # 0 рождений за 15 065 лет). Отличие от эпохи HEAD ровно
                        # одно и в честную сторону: если богатейший мир цели
                        # отказывает посадку, но ПРИЗЕМЛЯЕМЫЙ мир существует —
                        # бронируем ЕГО билет (HEAD молча терял прибытие).
                        _v7_pick = self._worlds_land_ticket(
                            target_star,
                            dry,
                            n_eng * thrust_fam,
                            ue_fam,
                            stages,
                        )
                        if _v7_pick is not None:
                            _v7_w, _v7_tk = _v7_pick
                            _v7_land = _v7_tk
                            mission_fuel += _v7_tk[1]
                    # N48 (канон §20): бронь ПРИБЫТИЯ этого сошедшегося
                    # ряда — истина итерации: V7 забронировал ИЛИ легаси-
                    # посадка на цель существует. Семья межзвёздной миссии,
                    # сошедшаяся БЕЗ брони прибытия (V7=None и посадка=None:
                    # ион-строка «долетает до звезды, но не может сесть ни
                    # на один её мир»), — мертворождённый миссионер того же
                    # класса H-6 §19.2: семья отказывает ПОСЛЕ сходимости
                    # (примирение (c) ночи 47 не тронуто: разрыв по None
                    # СЕРЕДИНЫ итерации не возвращается — проверка читает
                    # фактический сошедшийся ряд, который поехал бы в birth;
                    # лёгкий сухой путь ниже пола семьи не существует).
                    _arr_ok = _v7_land is not None
                    if _v7_land is None and tgt is not None:
                        # легаси-ветка локальной миссии (внутри-системный
                        # хоп): посадка на планету-цель — без изменений
                        land = self._surface_ticket(
                            dry, _num(tgt.get("v_orb"), 0.0), n_eng * thrust_fam,
                            _num(tgt.get("g"), 0.0), ue_fam, stages, "landing",
                        )
                        if land is not None:
                            _arr_ok = True
                            mission_fuel += land[1]
                    # F-3 (примирение pass-2, ночь 47): ВЗЛЁТНЫЙ билет рождения
                    # обязателен для ЛЮБОЙ миссии — он не зависит от tgt
                    # (прежде ехал внутри `tgt is not None` и резерв без tgt
                    # рождал неспособного подняться ребёнка — живая проба
                    # Земли: fuel_frac 0.9 при g=9.82).
                    if g_birth > 0.0 and v_orb_birth > 0.0:
                        asc = self._surface_ticket(
                            dry, v_orb_birth, n_eng * thrust_fam,
                            g_birth, ue_fam, stages, "ascent",
                        )
                        if asc is not None:
                            mission_fuel += asc[1]
                    # N56 (канон §25.3 п.1): СБОРОЧНЫЙ ПОЛ КЛАССА. Ворота
                    # среды delta_v_short (PROBE_MISSION_DV_KMS, зеркало
                    # DESIGN_MISSION_DV_KMS) проверяют СОБРАННЫЙ стек на
                    # 20 км/с КАЖДУЮ стройку — какой бы ни была миссия.
                    # Измерено (n56_designer_probe.py, живой флот полного
                    # эндовмента): миссия NTP сжимала frac до 0.54 при
                    # стейджированном dv 17.28 < 20 — среда отказала ВСЕ
                    # 23 предложения (SHIP_BUILT=0 за 19 лет), при этом
                    # гейты матери были открыты (блокирует только бак).
                    # Пол ездит ТОЙ ЖЕ ступенчатой инверсией, что ценит
                    # круиз, под ТОЙ ЖЕ маржей 1.15 (мутация ±10%) —
                    # ноль новых формул и констант. Семья, чей пол выше
                    # fuel_hi, честно умирает существующим механизмом
                    # need_frac > fuel_hi -> лестница семей спускается.
                    mission_fuel = max(
                        mission_fuel,
                        self._staged_fuel(
                            dry, DESIGN_MISSION_DV_KMS, ue_fam, stages
                        ),
                    )
                    need_frac = (
                        1.15 * mission_fuel / FUEL_CAP_KG if mission_fuel > 0.0 else fuel_lo
                    )
                    if need_frac > fuel_hi + 1e-6:
                        # Билет не влезает даже в максимальный бак: семейство
                        # для этой миссии неосуществимо — спускаемся по
                        # лестнице (комбинируем двигатели в рамках возможного).
                        break
                    fuel = round(max(fuel_lo, min(fuel_hi, 3.4 * dry / FUEL_CAP_KG, need_frac)), 2)
                    # Кластер: TWR >= TWR_DESIGN на старте с полным баком/трюмом,
                    # но КОШЕЛЁК ГЛАВНЕЕ тяговооружённости: модули, которые не
                    # помещаются в сухую массу чертежа, не существуют — child
                    # с T ниже проектной честно летает на меньшем заправе
                    # (топливопровод среды зажмёт бак до T = 1.15).
                    # N33 (производительность): линейный спуск −1 при ионных
                    # тягах доходил до ~7.7М модулей и ~13М вызовов
                    # _cluster_floor_dry (каждый ranked-ion decide — ~12.5 с;
                    # три теста evo — 112 с). Предикат аффинен по n_eng
                    # (n*mod + C)/denom и монотонен — бинарный поиск находит
                    # ТОТ ЖЕ наибольший n с floor(n)*1.12 <= dry_hi,
                    # бит-идентично линейному спуску (дифф-пин в
                    # tests/test_first_departure.py).
                    if g_birth > 0.0 and thrust_fam > 0.0:
                        m_ign = dry + fuel * FUEL_CAP_KG + hold * HOLD_CAP_KG
                        need = TWR_DESIGN * m_ign * g_birth
                        want_eng = math.ceil(need / thrust_fam)
                        cl_floor = int(cl_lo)
                        hi = int(want_eng)
                        best = cl_floor
                        lo_i = cl_floor + 1
                        while lo_i <= hi:
                            mid = (lo_i + hi) // 2
                            if self._cluster_floor_dry(
                                fam, mid, fuel * FUEL_CAP_KG, rover_child
                            ) * 1.12 > dry_hi:
                                hi = mid - 1
                            else:
                                best = mid
                                lo_i = mid + 1
                        want_eng = best
                        n_eng = int(max(cl_lo, min(cl_hi, want_eng)))
                    else:
                        n_eng = int(max(cl_lo, min(cl_hi, _num(g.get("engines"), 2) or 2)))
                    feasible = True
                # N48 (канон §20): интер-семья без брони прибытия НЕ
                # закрывает миссию — лестница спускается (среда всё равно
                # реферирует рождение по полной алгебре, I-1; проверка
                # ТОЛЬКО для inter_mission=True — локальные ряды не тронуты,
                # их конвенции остаются за срезом E-2).
                import os as _osdbg
                if _osdbg.environ.get("N48_DBG"):
                    print(f"[N48DBG] inter={inter_mission} fam={fam} feas={feasible} "
                          f"arr={_arr_ok} dry={dry} fuel={fuel} n={n_eng}", flush=True)
                if feasible and inter_mission is True and not _arr_ok:
                    feasible = False
                if feasible:
                    break
              if feasible or inter_mission is not True:
                  break
              # F-3 (примирение с классом валидатора): межзвёздная миссия
              # не закрыта НИ одной семьёй (билет или V7-посадка) — честный
              # резерв НЕ «без перелёта» (dv_m=0 роняет способность чертежа
              # ниже КЛАСС-минимума валидатора 20 км/с — живой прогон ночи 47:
              # 42 306 delta_v_short за 51 640 лет, ноль рождений), а
              # ВНУТРИ-СИСТЕМНАЯ миссия (inter_mission=False, dv=16 км/с) с
              # честной целью — богатейший ДРУГОЙ мир СВОЕЙ системы
              # (посадка+взлёт бронируются как у любого локального ребёнка):
              # ребёнок рождается способным жить и работать дома; его
              # собственный ход (_assign_role → F-2-базис) сам решит судьбу
              # назначенной звезды — родословная лечится поколениями, а не
              # мёртвыми миссионерами.
              inter_mission = False
              _local_worlds = [
                  p for p in self.by_star.get(ship_o["star"], [])
                  if p["id"] != ship_o["planet"]
              ]
              _local_worlds.sort(
                  key=lambda p: (-_num(p.get("rich"), 0.0), p["id"])
              )
              tgt = _local_worlds[0] if _local_worlds else None
              # второй проход пересчитает dv_m=2·CRUISE_SYS (внутри-системный
              # резерв) и пустит ту же лестницу — без межзвёздного V7
        traits = dict(g.get("traits", {}))
        # Первопроходец выбирает межзвёздную цель — ему нужны смелость и напор.
        if self.role == "pioneer":
            traits["boldness"] = max(traits.get("boldness", 0.5), 0.7)
            traits["drive"] = max(traits.get("drive", 0.5), 0.8)
        # N56: ue финальной семьи (лестница могла спуститься от ранжированной
        # семьи — её ue (ue_child выше) больше не ответ ребёнка; пульс
        # k-перенос и класс-синхронизация ниже обязаны читать ФИНАЛЬНУЮ).
        ue_child = _ue_of(engine)
        # --- N56 (канон §25.3 п.1): КЛАСС-КОНСИСТЕНТНОСТЬ финала -------------
        # 12-цикл сходится в предельном цикле (осцилляция dry/fuel/n через
        # TWR-бинарный поиск и пол кластера; измерено, сцена сида 900 т:
        # выход (156,791.7; 0.98; n2) — класс-легален ПРИ СВОЁМ dry, но
        # пульс-клэмп ниже поднимает dry до пола кластера, НЕ поднимая
        # бак — финал ломал сборочный пол (dv 17.85 < 20, зомби).
        # Синхронизация: монотонный со-рост (dry, fuel) до выполнения
        # ОБОИХ полов — кластер при текущем баке, класс при текущем dry;
        # капы — кошелёк dry_hi (семья, чей класс-легальный корпус не
        # лезет в кошелёк, честно умирает: decide-V6 + поиск решают) и
        # fuel_hi. Та же инверсия _staged_fuel, те же маржи 1.15/1.12 —
        # ноль новых формул и констант.
        for _sync in range(8):
            _floor = self._cluster_floor_dry(
                engine, n_eng, fuel * FUEL_CAP_KG, rover_child
            ) * 1.12
            _dry_need = max(dry, _floor)
            _cls_frac = 1.15 * self._staged_fuel(
                _dry_need, DESIGN_MISSION_DV_KMS, ue_child, stages
            ) / FUEL_CAP_KG
            _fuel_need = max(fuel, min(fuel_hi, _cls_frac))
            if _dry_need <= dry + 0.05 and _fuel_need <= fuel + 0.005:
                break
            dry, fuel = round(_dry_need, 1), round(_fuel_need, 2)
            if dry > dry_hi + 1.0:
                dry = round(dry_hi, 1)
                _cls_cap = 1.15 * self._staged_fuel(
                    dry, DESIGN_MISSION_DV_KMS, ue_child, stages
                ) / FUEL_CAP_KG
                fuel = round(max(fuel, min(fuel_hi, _cls_cap)), 2)
                break
        # --- Не печатать заведомо мёртвого потомка -------------------------
        # Ребёнок получает CHILD_FUEL_SHARE топлива родителя. Если его сухая
        # масса слишком велика для его двигателя, он родится в орбите без
        # топлива даже на посадку и навсегда займёт слот флота. Оцениваем
        # цену посадки на кг (форма ЗАГРУЗКИ гейта рождения / текущая масса)
        # и ужимаем dry так, чтобы хватило на посадку + один взлёт.
        # N55 (канон §24.3 п.3): пульс-цена посадки — та же ре-база: до
        # V-19 поле БЫЛО формой загрузки; Ф3-поле (летающая книга) здесь
        # занижало dry_max вдвое (измерено: зонд n55_mobilization_probe F2
        # — миссионный d0 сжался до frac 0.54/1 движка).
        fuel_now = o["ship"]["fuel"]
        keep_ticket = self._own_birth_keep_ticket(o)
        landing = keep_ticket[1] if keep_ticket is not None else None
        mass_now = self.dry + o["ship"]["hold"]
        if fuel_now > 0.0 and landing is not None and landing > 0.0 and mass_now > 0.0:
            k_land_parent = landing / mass_now          # кг топлива на кг массы
            ue_parent = self.ue or UE_KMS
            if ue_child > 0.0 and k_land_parent > 0.0:
                # k = expm1(dv/ue); dv фиксирован планетой, поэтому
                # k_child = expm1( ln(1+k_parent) * ue_parent / ue_child )
                k_child = math.expm1(math.log1p(k_land_parent) * ue_parent / ue_child)
                budget = CHILD_FUEL_SHARE * fuel_now
                # посадка + один взлёт (с запасом 1.25 на груз и потери)
                dry_max = budget / max(1e-9, 2.0 * k_child * 1.25)
                # PHYS stage 10: ужимаем dry, но НЕ ниже пола кластера —
                # мёртворождённый по TWR не лучше мёртворождённого по баку.
                floor = self._cluster_floor_dry(
                    engine, n_eng, fuel * FUEL_CAP_KG, rover_child
                ) * 1.12
                dry = round(max(floor, min(dry, max(dry_lo, dry_max))), 1)
        return {
            "engine": engine,
            "stages": stages,
            "dry_kg": dry,
            "fuel_frac": fuel,
            "hold_frac": hold,
            # PHYS stage 10: кластер — часть чертежа (переменная конструкции).
            "engines": n_eng,
            # N43 (V-20, canon §14.10): the interstellar cryo child books its
            # own cooler power -- additive ONLY when the mission demands it
            # (a no-cryo design and every VON_CRYO=0 path keep the exact
            # legacy key set).
            **(
                {"reactor_blocks": zbo_blocks}
                if zbo_blocks > 0
                else {}
            ),
            "traits": {k: round(min(1.0, max(0.0, v)), 3) for k, v in traits.items()},
        }

    def _launch_planet(self, o=None):
        """Богатейшая планета звезды-цели, на которую реально хватит топлива.

        Отказ отклоняет цель (bad_targets); при наличии меню целей (EVO-V1)
        планета считается пригодной только если среда сказала affordable — это
        уже включает торможение/посадку, поэтому корабль не прилетит в орбиту
        без топлива на высадку.
        """
        ship = o["ship"] if isinstance(o, dict) else None
        best, best_key = None, None
        for p in self.by_star.get(self.target_star, []):
            if self.bad_targets.get(p["id"], 0) >= 2:
                continue
            if ship is not None and not self._affordable(
                p["id"], ship["hold"], True, ship["fuel"]
            ):
                continue
            key = (-p["rich"], p["id"])
            if best_key is None or key < best_key:
                best, best_key = p, key
        return best["id"] if best else None

    def _star_ticket(self, o, empty=False):
        """Цена межзвёздного билета: точная — из меню среды, иначе своя оценка.

        Среда считает цену по ступенчатому Циолковскому для ФАКТИЧЕСКИХ массы
        и числа ступеней (PHYS stage 4), поэтому её цифра и точнее, и ниже
        бортовой консервативной оценки. Меню пересчитывается на каждом опросе,
        так что цена следует за текущим трюмом автоматически. empty=True —
        оценка для ПУСТОГО трюма (решение «стоит ли сбрасывать балласт»):
        меню пересчитывается по сухой массе, ступенчатая цена почти линейна
        по массе в конце разгона.
        """
        ship = o["ship"]
        prices = []
        for p in self.by_star.get(self.target_star, []):
            t = self.targets.get(p["id"])
            if t is not None and t["inter"] and t["fuel"] != float("inf"):
                prices.append(t["fuel"])
        if prices:
            price = min(prices)
            if empty and ship["hold"] > 0.0:
                price *= self.dry / max(self.dry, self.dry + ship["hold"])
            return price
        # F-1/F-2 (канон §19.3, ночь 47): честный МИССИОННЫЙ фолбэк —
        # ступенчатый выезд (F-1, _star_cost) ПЛЮС самый дешёвый посадочный
        # билет на мирах цели при ЗАПРОШЕННОМ трюме (F-2-зеркало по открытым
        # g/v_orb). inf-семантика повторяет меню: «посадка с этим грузом
        # невозможна» — не «бесплатно». Дефектная эпоха возвращала сюда
        # одноступенчатый отравленный множитель (§19.2: 1.5 Мт против
        # честных 451/377 т) — источник вечной демоции ночи 46.
        _hold = 0.0 if empty else ship["hold"]
        return self._star_cost(_hold) + self._worlds_land_fuel(
            self.target_star or "",
            self.dry + max(0.0, _hold),
            self._cluster_thrust_n(o),
            self.ue,
            self.stages,
        )

    def _star_flight_possible(self, o):
        """F-2 (канон §19.3, ночь 47): базис возможностей ПУСТОГО ТРЮМА.

        Вопрос предиката — «может ли ЭТОТ чертёж ВООБЩЕ слетать на
        назначенную звезду»: (ступенчатый выезд пустым + самый дешёвый
        посадочный билет на мирах цели пустым)·margin ≤ cap. Демоция и
        промоция обязаны читать только этот базис (§19.3: демоция — лишь
        когда миссия невозможна даже пустым; заморозка local ночи 46 была
        следствием отравленного одноступенчатого фолбэка, который называл
        невозможной ОПЛАЧИВАЕМУЮ миссию 377 097 ≤ 435 960). Посадочный
        член — зеркало kernel-land_ok по открытым фактам; сама бронь
        всегда остаётся за меню/гейтами среды (I-1).
        """
        ship = o["ship"]
        if self.rule in (RULE_HOLD_FIRST, RULE_INDEPENDENT):
            if self.build_costs_fuel is True:
                return False       # стройка заберёт 40% бака — билет не накопить
        if not self.target_star:
            return False            # без назначенной звезды миссии нет
        departure = self._staged_fuel(
            self.dry, 2.0 * self.cruise_star, self.ue, self.stages
        )
        if departure <= 0.0 or math.isinf(departure):
            return False
        landing = self._worlds_land_fuel(
            self.target_star, self.dry, self._cluster_thrust_n(o), self.ue,
            self.stages,
        )
        if math.isinf(landing):
            return False            # ни один мир цели не примет даже пустой стек
        return (departure + landing) * self.margin + EPS_KG <= ship["fuel_cap"]

    # --- План: сколько копать и куда лететь ---

    def _depot_target(self, o):
        """Сколько руды должно лежать на складе, чтобы взлёт (recall) имел смысл."""
        ship = o["ship"]
        hold, fuel = ship["hold"], ship["fuel"]
        hold_cap = max(hold, ship["hold_cap"])
        fuel_cap = max(fuel, ship["fuel_cap"])
        filled = self.rule in (RULE_HOLD_FIRST, RULE_INDEPENDENT)   # recall наполняет трюм до отказа
        pioneer = self.role == "pioneer" and ship["star"] != self.target_star
        fleet_full = o["ships_total"] >= FLEET_LIMIT
        if pioneer:
            ore_want = 0.0                        # первопроходцу руда — балласт
            # Точная цена старта — из меню среды: симулятор считает её по
            # Циолковского для ФАКТИЧЕСКИХ сухой массы и трюма (баг-фикс
            # 2026-12-03: своя оценка занижала стоимость — при полном флоте
            # груз не сбросить стройкой, и баку не хватало считаных кг,
            # пионер замирал с полным баком и нулевой целью на складе).
            prices = []
            for p in self.by_star.get(self.target_star, []):
                t = self.targets.get(p["id"])
                # F-1 (канон §19.3, ночь 47): inf-строки (посадка с этим
                # грузом невозможна) не ценят добычу — фильтр зеркалит
                # _star_ticket; дефектная эпоха брала min с inf и цель
                # склада становилась недостижимой вечно.
                if (
                    t is not None and t["inter"]
                    and t["fuel"] != float("inf")
                ):
                    prices.append(t["fuel"])
            if prices:
                f_target = min(prices) * self.margin + EPS_KG
            else:
                # Базовая цена в меню не пришла: считаем сами (ruff-фикс
                # 2026-12-05: build_cost здесь не был определён — NameError
                # в ветке пионера без меню, бот молча терял ход решателя).
                build_cost_p = _num(
                    o.get("genome", {}).get("build_cost_kg"), BUILD_COST_KG
                )
                h_launch = max(0.0, hold_cap - build_cost_p) if filled else hold
                f_target = self._star_cost(h_launch) * self.margin + EPS_KG
        else:
            build_cost = self._child_build_cost(o)   # цена чертежа, не генома
            ore_want = 0.0 if fleet_full else max(0.0, build_cost - hold)
            will_build = (not fleet_full) and (ore_want > 0.0 or hold >= build_cost)
            h_after = max(0.0, hold + ore_want - build_cost) if will_build else hold + ore_want
            hop = self._hop_candidate(o)
            rover_live = ship["rover"] and not self.no_rover
            # N33: цена ходки — МЕНЮ СРЕДЫ, не пульс-эра. Легаси-формула
            # (exp(16/ue)−1 ≈ 5.26 → ~2739 т) делала цель склада
            # недостижимой на истощаемой планете (руда кончалась раньше
            # цели) — матка замерзала на поверхности навсегда. Меню-цена
            # включает торможение и посадочный резерв; страховка ровера —
            # доктринный мобильный запас MIN_FUEL_KG, а не второй билет
            # из пульс-эры.
            if hop is not None:
                t = self.targets.get(hop["id"])
                if t is not None and t["fuel"] != float("inf"):
                    need_hop = (
                        t["fuel"] * self.margin + EPS_KG
                        + (MIN_FUEL_KG if rover_live else 0.0)
                    )
                else:
                    reserve = self._hop_cost(0.0) + EPS_KG if rover_live else 0.0
                    need_hop = self._hop_cost(h_after) * self.margin + EPS_KG + reserve
            else:
                need_hop = 0.0
            f_target = max(MIN_FUEL_KG, need_hop)
            if will_build and self.build_costs_fuel is not False:
                f_target /= (1.0 - CHILD_FUEL_SHARE)      # 40% бака уйдёт потомку
        fuel_want = max(0.0, min(f_target, fuel_cap) - fuel)
        rule = self.rule
        if rule == RULE_FUEL_FIRST:
            if ore_want > 0.0:
                return (fuel_cap - fuel) + ore_want       # бак наполняется раньше трюма
            return fuel_want
        if rule == RULE_HOLD_FIRST:
            hold_take = max(0.0, hold_cap - hold)
            return hold_take + fuel_want if fuel_want > 0.0 else min(ore_want, hold_take)
        if rule == RULE_INDEPENDENT:
            return max(fuel_want, ore_want)
        return fuel_want + ore_want

    def _dest_row_trap(self, o, pid):
        """N60-A (канон §28.2б): пред-вылетная проверка колодца НАЗНАЧЕНИЯ.

        Строка меню «affordable» гарантирует перелёт + СУХОЙ посадочный
        резерв, но НЕ посадку на реальной пост-прибытие массе. Сравнение
        наблюдаемых чисел (порогов нет): post = fuel − строка (консервативно:
        строка включает перелёт+резерв, post ≤ реальный остаток прибытия);
        посадочный билет цели — СУЩЕСТВУЮЩЕЕ зеркало _surface_ticket на
        intel-фактах g/v_orb (тот же load-form фикспойнт, которым меню
        считает свой резерв; прецедент — F-2/F-3 мира рождения детей).
        True = строка-ловушка: билета нет ИЛИ он не покрыт остатком.
        Миры без конечной котировки не проверяются (туман честен).
        """
        ship = o["ship"]
        t = self.targets.get(pid)
        if t is None or t["fuel"] == float("inf"):
            return False
        w = self.by_id.get(pid) or {}
        g = _num(w.get("g"), 0.0)
        v_orb = _num(w.get("v_orb"), 0.0)
        if g <= 0.0 or v_orb <= 0.0:
            return False  # непосчитанное не запрещаем
        # N60-A (ревизия после бит-пробы сида 42): бюджет посадки —
        # (топливо − строка) + ТРЮМ: орбитальный завод буса перегоняет
        # руду в топливо 1:1 (та же ISRU-доктрина, что у врат колодца
        # «fuel + hold >= need»); без трюма проба отказала честный хоп
        # марс→церера (post 6 505,4 + трюм 25 679 ≥ билет ~8,4 т).
        post = ship["fuel"] - t["fuel"] + max(0.0, ship["hold"])
        if post <= EPS_KG:
            return True   # после строки нечем садиться вообще
        # базис посадки: сухая масса с борт-ровером + трюм (как у врат
        # текущего мира — _surface_basis; груз едет вниз)
        rinfo = ship.get("rover_info") or {}
        rovers_aboard = (
            1
            if isinstance(rinfo, dict)
            and str(rinfo.get("planet_id", "")) == str(ship.get("planet", ""))
            else 0
        )
        d = max(1.0, (_num(self.dry, 0.0) or 0.0)
                + rovers_aboard * ROVER_BODY_KG + max(0.0, ship["hold"]))
        # N60-A (ревизия по диагностики пригодности designed-флота): базис
        # обязан нести stage_engines — ПОСАДКУ designed-стека летит СТОКОВАЯ
        # (= ШИННАЯ, fams[-1]) семья (Q1 среды, _design_basis), а не
        # первичная; без этого ионный основатель (первичная electric-ion)
        # зеркалом отказывал ВСЕ строки и замерзал у колыбели.
        ue, thrust, stages = self._design_basis(
            {"engine": ship.get("engine", DEFAULT_ENGINE),
             "engines": int(_num(ship.get("modules_mounted"), 1) or 1),
             "stages": int(_num(self.genome0.get("stages"), 1) or 1),
             "stage_engines": self.genome0.get("stage_engines") or ()}
        )
        if thrust <= 0.0 or ue <= 0.0:
            return False
        ticket = self._surface_ticket(d, v_orb, thrust, g, ue, stages, "landing")
        return ticket is None or ticket[1] > post + EPS_KG

    def _hop_candidate(self, o, mine_only=False, leave=False):
        """Куда имеет смысл перелететь внутри системы; None — лучше копать, где стоим.
        mine_only: не разведка, а только поиск более богатого места добычи.
        leave: искать любую другую планету (здесь склад забирают или копают медленно)."""
        ship = o["ship"]
        here = self.by_id.get(ship["planet"])
        here_rich = here["rich"] if here else 0.0
        here_a = here["a"] if here else 0.0
        leave = leave or self.slow_planet == ship["planet"] or self.contested == ship["planet"]
        # GEO-5 (ночь 63): тур по НЕИЗВЕСТНОСТИ — в системе есть миры, чьё
        # богатство ещё НЕ измерено (туман: строка без resource_rich).
        # Разведчик не может ранжировать невидимое — единственная честная
        # политика: ПОЕХАТЬ И ПОСМОТРЕТЬ (прибытие = survey, оценка
        # сходится в системе, решение меняется — ТЗ §43). Дисъюнкт живёт
        # ТОЛЬКО при наличии неизмеренных строк: легаси вербатим-карта
        # измеряет все миры сразу → тур не зажигается, путь байт-идентичен.
        _unmeasured = any(
            not p.get("rich_measured", True)
            for p in self.by_star.get(ship["star"], [])
        )
        tour = not mine_only and (
            o["ships_total"] >= FLEET_LIMIT
            or self.role in ("local", "colonizer")
            or _unmeasured
        )
        best, best_key = None, None
        for p in self.by_star.get(ship["star"], []):
            if p["id"] == ship["planet"] or self.bad_targets.get(p["id"], 0) >= 2:
                continue
            if not tour and (
                # N60-A (канон §28.2): мир, чей колодец этот бот уже
                # выучил как непосадочный (или чья строка — ловушка
                # назначения), не вариант вылета. Tour-осмотр без посадки
                # не фильтруется (канон §28.3 п.2).
                p["id"] in self.dead_wells
                or self._dest_row_trap(o, p["id"])
            ):
                continue
            # GEO-5 (ночь 63): карта измеренности. Измеренный мир ранжируется
            # легаси-ключом (богаче/ближе); НЕИЗМЕРЕННЫЙ — вера 1.0 без
            # разброса: ранжировать его по богатству НЕЧЕСТНО (все равны —
            # тай-брейк по расстоянию уводил флот в ближайшую ловушку
            # Меркурия, ночь 62). Честная политика разведки: неизвестное
            # опрашивать ДЕШЁВО и с круговым бюджетом (билет туда + такой же
            # обратно — разведчик не летит в одностороннюю ловушку на
            # догадке), измеренное — эксплуатировать.
            _measured = bool(p.get("rich_measured", True))
            _t = self.targets.get(p["id"])
            if leave:
                # N33: выход должен быть ПОСИЛЬНЫМ. Прежний безусловный ok
                # выбирал богатейшую планету — живая проба: probe-01 с
                # 297.7 т вечно целился в Юпитер (rich 1.436, но билет inf:
                # гигант без поверхности), затем в Венеру (308.5 т при
                # баке 297.7), игнорируя доступный Марс 191.5 т. Кандидат
                # на выход — только тот, на который бак реально хватает.
                ok = (
                    _t is not None
                    and _t["fuel"] != float("inf")
                    and ship["fuel"] + EPS_KG >= _t["fuel"] * self.margin
                )
                if ok and not _measured:
                    # GEO-5: survey-прыжок держит круговой бюджет.
                    ok = (
                        ship["fuel"] + EPS_KG
                        >= 2.0 * _t["fuel"] * self.margin
                    )
            elif tour:
                ok = p["id"] not in self.visited
                if ok and not _measured:
                    # GEO-5: неизмеренный тур-кандидат — только с билетом
                    # И круговым бюджетом (измеренные сохраняют легаси
                    # «не посещён» без цензуры — байт-идентичный путь).
                    ok = (
                        _t is not None
                        and _t["fuel"] != float("inf")
                        and ship["fuel"] + EPS_KG
                        >= 2.0 * _t["fuel"] * self.margin
                    )
            else:
                ok = here_rich < POOR_RICH and p["rich"] >= here_rich * RICH_GAIN
            if not ok:
                continue
            if _measured:
                key = (0, -p["rich"], abs(p["a"] - here_a), p["id"])
            else:
                # Неизвестное ранжируется ЦЕНОЙ опроса, не догадкой.
                _ticket = _t["fuel"] if (_t is not None and _t["fuel"] != float("inf")) else float("inf")
                key = (1, _ticket, p["id"])
            if best_key is None or key < best_key:
                best, best_key = p, key
        return best

    def _hop_budget(self, hold, rover):
        """Сколько топлива должно быть в баке, чтобы предлагать перелёт (с запасом на ещё один)."""
        return self._hop_cost(hold) * self.margin + EPS_KG + (self._hop_cost(0.0) + EPS_KG if rover else 0.0)

    # --- N33: честные (меню-цитированные) бюджеты миссий ----------------------

    def _hop_leg_fuel_kg(self, o):
        """Самый дешёвый ЧЕСТНЫЙ перелёт из текущей системы по меню среды.

        Меню reachable_targets — ЦИТАТА СРЕДЫ: ступенчатый Циолковский по
        фактической сухой массе + посадочный резерв + течь (сим 3710).
        Пока бот в орбите меню свежее; на поверхности self.targets
        сохраняет последнюю орбитальную котировку — для ВРАТ этого
        достаточно (ядро на бронирующем вылете всё перепроверит само).
        None — котировок нет (юная система/нет меню).
        """
        best = None
        for pid, t in self.targets.items():
            if t.get("inter") or t["fuel"] == float("inf"):
                continue
            # N33: «ходка, которую мы реально полетим» — планеты, отравленные
            # отказами (bad_targets >= 2), в резерве не считаются: сцена
            # заморозки держала врата закрытыми ценой отравленной sol-p1
            # в 5647 т, хотя честная страховка — MIN_FUEL_KG.
            if self.bad_targets.get(pid, 0) >= 2:
                continue
            p = self.by_id.get(pid)
            if p is None or p.get("star") != o["ship"]["star"]:
                # вне системы легаси-оценка не применима к этому гейту —
                # только внутри-системные котировки
                continue
            if best is None or t["fuel"] < best:
                best = t["fuel"]
        return best

    def _hop_affordable_kg(self, o, pid, rover):
        """N33: бюджет предложения перелёта — МЕНЮ ПРЕЖДЕ ЛЕГАСИ.

        Пульс-эра _hop_cost (16 км/с на внутри-системный хоп: _k_sys =
        exp(16/ue) − 1 ≈ 5.26 при NTP 8.72 км/с) оценивала перелёт в
        ~2739 т против бака 900 т — первое поколение НИКОГДА не
        предлагало вылет с Земли (диагностика N33: hop-ветка молчала при
        честной котировке меню в 150-400 т). Меню-цена включает
        торможение и посадочный резерв — это тот же вердикт, которому
        доверяет _validate (фикс 2026-12-03); легаси-формула остаётся
        запасной веткой только для целей без котировки.
        """
        t = self.targets.get(pid)
        if t is not None and t["fuel"] != float("inf"):
            return t["fuel"] * self.margin + EPS_KG
        return self._hop_budget(o["ship"]["hold"], rover)

    def _surface_basis(self, o, extra_hold_kg=0.0):
        """Базис зеркала поверхностного билета: сухая масса с борт-ровером
        + плановый груз. None — планета без известных g/v_orb (не бывает
        у породившей среды, но бот не выдумывает радиусы)."""
        ship = o["ship"]
        birth = self.by_id.get(ship["planet"]) or {}
        g = _num(birth.get("g"), 0.0)
        v_orb = _num(birth.get("v_orb"), 0.0)
        if g <= 0.0 or v_orb <= 0.0:
            return None
        rinfo = ship.get("rover_info") or {}
        rovers_aboard = (
            1
            if isinstance(rinfo, dict)
            and str(rinfo.get("planet_id", "")) == str(ship.get("planet", ""))
            else 0
        )
        d = max(1.0, (_num(self.dry, 0.0) or 0.0)
                + rovers_aboard * ROVER_BODY_KG + max(0.0, extra_hold_kg))
        ue, thrust, stages = self._design_basis(
            {"engine": ship.get("engine", DEFAULT_ENGINE),
             "engines": int(_num(ship.get("modules_mounted"), 1) or 1),
             "stages": int(_num(self.genome0.get("stages"), 1) or 1)}
        )
        if thrust <= 0.0 or ue <= 0.0:
            return None
        return d, v_orb, thrust, g, ue, stages

    def _ascent_with_cargo_kg(self, o, extra_hold_kg):
        """ЧЕСТНЫЙ билет взлёта с данным грузом (зеркало среды). None —
        взлётный программы для этой массы не существует."""
        basis = self._surface_basis(o, extra_hold_kg)
        if basis is None:
            return None
        d, v_orb, thrust, g, ue, stages = basis
        ticket = self._surface_ticket(d, v_orb, thrust, g, ue, stages, "ascent")
        return ticket[1] if ticket is not None else None

    def _liftable_cargo_kg(self, o, cargo_kg):
        """N33: груз к взлёту, ограниченный ПОДЪЁМНЫМ ПРЕДЕЛОМ зеркала
        (многотрипная добыча): чертёж потомка может требовать больше руды,
        чем стек поднимает за один рейс (живая проба: probe-02/03 с ценой
        284.7 т — план 204-284 т не лезет в предел ~246 т, врата
        закрывались НАВСЕГДА, хотя два рейса закрывают его честно)."""
        if cargo_kg <= 0.0:
            return cargo_kg
        try:
            lift_cap = self._liftable_hold_kg(o)
        except Exception:
            return cargo_kg
        if lift_cap is None:
            return cargo_kg
        return min(cargo_kg, max(0.0, lift_cap))

    def _well_closure_need_kg(self, o):
        """N33: сколько кг топлива не хватает до честного закрытия врат
        колодца (посадка + подъём с фактическим+плановым грузом + ходка).
        None — врата не закрываются топливом В ПРИНЦИПЕ (взлётной
        программы для этой массы нет) или посадки не существует."""
        ship = o["ship"]
        landing = ship.get("landing_fuel")
        if landing is None or landing <= 0.0:
            return None
        try:
            planned = max(0.0, float(self._planned_hold_kg(o)))
        except Exception:
            planned = 0.0
        # N33: многотрипный кламп — план больше подъёмного предела
        # разбивается на рейсы, врата честно считают ОДИН подъёмный рейс.
        cargo = self._liftable_cargo_kg(o, ship["hold"] + planned)
        asc = self._ascent_with_cargo_kg(o, cargo)
        if asc is None:
            return None
        leg = self._hop_leg_fuel_kg(o)
        if leg is None:
            leg = MIN_FUEL_KG
        return max(0.0, landing + asc + leg - ship["fuel"])

    def _well_round_trip_ok(self, o):
        """N33 (директива владельца): врата КОЛОДЦА перед deploy.

        Не входить в гравитационный колодец, который не по силам покинуть
        С МИССИЕЙ: цена посадки (котировка среды по фактическому трюму) +
        честный билет обратного взлёта (зеркало среды) с грузом,
        который вернётся наверх (фактический трюм + плановая догрузка из
        склада) + один перелёт по меню — всё уже в баке. Живая проба
        N33 y=15-19: зонд с 277 т сел по посадочному билету 246 т
        (can_land=True говорил только про посадку!) и остался с 30.6 т
        против взлёта 227 т — вечная заморозка в колодце. Физика не
        жертвуется: все числа — котировки среды/её зеркала, ядро всё
        равно рефери на брони.
        """
        need = self._well_closure_need_kg(o)
        if need is None:
            return False
        if need <= EPS_KG:
            return True
        # N33: ХОДКУ МОЖНО НАМЫТЬ ЗДЕСЬ ЖЕ. Посадка и подъём — структурные,
        # их бак обязан покрыть на входе; перелёточный резерв входит в
        # собственную цель добычи матки (_depot_target уже несёт menu-leg
        # в f_target), поэтому дефицит в пределах ОДНОЙ ходки честно
        # закрывается ISRU на месте. Живая проба: свежий зонд у Земли —
        # дефицит 2.6 т (посадка 176 + подъём 346 + Марс 155.5 против
        # бака 675) не должен запирать колыбель на ровном крае.
        leg = self._hop_leg_fuel_kg(o)
        if leg is None:
            leg = MIN_FUEL_KG
        return need <= leg * self.margin + EPS_KG

    def _recall_deficit_kg(self, o):
        """N33: сколько топлива не хватает вратам МИССИОННОГО взлёта
        (подъём с фактическим+плановым грузом + ходка). None — взлётной
        программы нет (масса не поднимается — путь лежит через ветку
        too-heavy: refine-излишка/jettison), иначе >= 0."""
        ship = o["ship"]
        try:
            planned = max(0.0, float(self._planned_hold_kg(o)))
        except Exception:
            planned = 0.0
        # N33: догрузка из склада не может превышать подъёмный предел
        # (многотрипная добыча); фактический трюм едет наверх в любом
        # случае — если он сам за пределом, путь через ветку too-heavy
        # (refine-излишек/jettison), не через врата.
        hold = ship["hold"]
        try:
            lift_cap = self._liftable_hold_kg(o)
        except Exception:
            lift_cap = None
        if lift_cap is not None:
            planned = min(planned, max(0.0, lift_cap - hold))
        # N51 (V-19, canon 23.1): when the kernel publishes its FLY quote
        # (launch_plan.ascent_fuel_kg -- the ignition ticket for the CURRENT
        # stack), the ASC member reads IT and the mirror contributes only
        # the DELTA of the planned depot load (a load-form pair on both
        # sides of the small increment; the full fly-mirror matrix for the
        # depot composition is the registered V-19 bot debt).
        plan = ship.get("launch_plan")
        plan_asc = (
            plan.get("ascent_fuel_kg")
            if isinstance(plan, dict)
            else None
        )
        asc = self._ascent_with_cargo_kg(o, hold + planned)
        if asc is None:
            return None
        if isinstance(plan_asc, (int, float)) and plan_asc > 0.0:
            base = self._ascent_with_cargo_kg(o, hold)
            if base is None:
                return None
            asc = float(plan_asc) + max(0.0, asc - base)
        leg = self._hop_leg_fuel_kg(o)
        if leg is None:
            # N40 (§21): дыра ночи N33 закрыта — лега-фолбэк теперь ЧЕСТНЫЙ
            # обратный билет ядра (launch_plan.return_fuel_kg), а не константа
            # MIN_FUEL_KG, занижавшая резерв на порядки.
            leg = self._launch_plan_return_fuel_kg(o)
        return max(0.0, asc + leg - ship["fuel"])

    def _launch_plan_return_fuel_kg(self, o):
        """N40 (TZ-SIM-DEEPENING §21): честный ПОЛ резерва взлёта из блока
        launch_plan самого ядра (билет возврата + суффикс утечки); None
        когда среда не публикует план (старый снимок) — фолбэк MIN_FUEL_KG
        сохраняет легаси-поведение байт-в-байт."""
        plan = o["ship"].get("launch_plan")
        if isinstance(plan, dict):
            ret = plan.get("return_fuel_kg")
            if isinstance(ret, (int, float)) and ret > 0.0:
                return float(ret)
        return MIN_FUEL_KG

    def _recall_ready(self, o):
        """N33: врата МИССИОННОГО взлёта — план recall или None.

        Взлетать «на первые попавшиеся» нельзя: живая проба владельца —
        зонд поднялся с билетом только на подъём и завис на орбите с
        2 т топлива («Наблюдаю (ORBITING)» навсегда). Врата требуют: бак
        покрывает взлёт (зеркало среды, груз = фактический трюм +
        догрузка из склада) + один перелёт по меню. Если полная догрузка
        не лезет — честный выход: подняться с МЕНЬШЕЙ догрузкой (руда
        остаётся общему складу планеты, её подберёт другой корабль).
        Существующий трюм едет наверх всегда (сброс — отдельное
        осознанное решение ветки too-heavy, не тихий хвост).

        N40 (TZ-SIM-DEEPENING §21): первым делом — вердикт САМОЙ СРЕДЫ
        (launch_plan.would_strand): ядро теперь имеет гейт программы
        возврата, и бот не должен предлагать взлёт, который среда
        отвергнет (зеркальная дисциплина: план опубликован — читаем ЕГО,
        а не вторую копию формул).
        """
        ship = o["ship"]
        plan = ship.get("launch_plan")
        if isinstance(plan, dict) and plan.get("would_strand"):
            # Среда уже посчитала: после взлёта ни вернуться, ни улететь.
            # сидим и мобилизуем (руда -> топливо), пока вердикт не
            # станет False; врата ниже не открываются.
            return None
        leg = self._hop_leg_fuel_kg(o)
        if leg is None:
            leg = self._launch_plan_return_fuel_kg(o)
        try:
            planned = max(0.0, float(self._planned_hold_kg(o)))
        except Exception:
            planned = 0.0
        # N33: догрузка ≤ подъёмного остатка (многотрипная добыча).
        try:
            lift_cap = self._liftable_hold_kg(o)
        except Exception:
            lift_cap = None
        if lift_cap is not None:
            planned = min(planned, max(0.0, lift_cap - ship["hold"]))
        fuel = ship["fuel"]
        asc_full = self._ascent_with_cargo_kg(o, ship["hold"] + planned)
        if asc_full is not None and fuel + EPS_KG >= asc_full + leg:
            return {"type": "recall", "hold_kg": planned}
        # (б) та же масса подъёма, но БЕЗ догрузки из склада: то, что уже
        # в трюме, едет наверх в любом случае; если и это не лезет —
        # врата закрыты: сидим и мобилизуем (refine/load) дальше.
        asc_bare = self._ascent_with_cargo_kg(o, ship["hold"])
        if planned > 0.0 and asc_bare is not None \
                and fuel + EPS_KG >= asc_bare + leg:
            return {"type": "recall", "hold_kg": 0.0}
        return None

    # --- Страховка ---

    def _validate(self, action, o):
        """Действие, которое симулятор гарантированно примет (по состоянию, ресурсам и топливу); иначе None."""
        if not isinstance(action, dict):
            return None
        kind = action.get("type")
        ship = o["ship"]
        state = ship["state"]
        rover = ship["rover"] and not self.no_rover
        # PHYS stage 7: с выработанным двигателем среда отклонит любой
        # прожиг (travel/deploy/recall) с engine_worn_out — не долбим:
        # пропускаем только бездвигательные действия (refit/build/jettison).
        if ship.get("engine_worn") and kind in (
            "travel_to_planet", "deploy", "recall", "drone_send"
        ):
            return None
        if kind == "refit":
            # Переборка имеет смысл, когда привод выработан (жёсткий отказ),
            # модуль прослужил паспорт (плановая, §16) или течёт бак (§15):
            # среда принимает переборку ровно при этих условиях и отклонит
            # её с drive_serviceable на свежем приводе — не долбим впустую.
            # Slice 8 (TZ-STAGE-OBJECTS §6.4): на designed-стеке критерий
            # «служил паспорт» судится ПО СТУПЕНЯМ — книга каждой ступени
            # против паспорта СВОЕЙ семьи (тот же критерий, по которому
            # среда среза 3 сканирует due). Легаси-сравнение (max-книга
            # против паспорта ступени-0) позволяло ионному круизу судить
            # изношенный NTP-бас — та же зеркальная проверка, тот же класс
            # «чужой порог», что и в proactive-ветке выше.
            books = ship.get("stage_books") or []
            if books:
                due = any(
                    b.get("rated_hours_h", 0.0) > 0.0
                    and b.get("hours_max_h", 0.0) >= b["rated_hours_h"]
                    for b in books
                )
            else:
                due = (
                    ship.get("engine_rated_hours", 0.0) > 0.0
                    and ship.get("engine_hours", 0.0)
                    >= ship.get("engine_rated_hours", 0.0)
                )
            due = (
                due
                or ship.get("engine_worn")
                or ship.get("tank_leak_pct", 0.0) > 0.0
                or ship.get("modules_ok", 1) < ship.get("modules_mounted", 1)
            )
            # Night-18 remainder #3: the state rule is part of "the simulator
            # will accept" -- fleet.refit_drive refuses not_in_orbit, so a
            # due-overhaul craft in TRANSIT validates to None (no wasted
            # polls; the mirror must carry the same predicate as _decide).
            return (
                {"type": "refit"}
                if due and state in ("ORBITING", "LANDED")
                else None
            )
        if kind == "refine":
            # Переработка трюма в топливо: пустому трюму нечего перерабатывать.
            # Целевой «kg» ветки-инициатора СОХРАНЯЕТСЯ (ночь 17): ветка
            # мобилизации под стройку считает точную перегонку до потребности
            # гарантии рождения — обнулять её до «всего трюма» значило жечь
            # руду, которая нужна самой стройке (держатель kg — pioneer_stuck
            # с той же потерей намерения). Симулятор сам клампит kg в
            # [0, min(hold, tank space)] — валидатору остаётся проверить
            # непустой трюм и состояние: economy.refine отказывает
            # not_in_orbit в полёте (тот же гард, что у переборки выше).
            if ship["hold"] <= 0.0:
                return None
            if state not in ("ORBITING", "LANDED"):
                return None
            kg = action.get("kg")
            if isinstance(kg, (int, float)) and kg > 0.0:
                return {"type": "refine", "kg": float(kg)}
            return {"type": "refine"}
        if kind == "travel_to_planet" and state == "ORBITING":
            pid = action.get("planet_id")
            if not (isinstance(pid, str) and pid in self.planet_ids and pid != ship["planet"]):
                return None
            dest = self.by_id[pid]
            # Фикс 2026-12-03, итерация 2 (галактика не захватывалась: Barnard
            # без зонда 200 тыс. лет): вердикт меню t["ok"] — это ЦИТАТА СРЕДЫ
            # (топливо ≥ ступенчатый билет + посадочный резерв). Требовать
            # сверху ещё и price×margin+EPS — значит ветировать перелёт на
            # границе: зонд с 700.4 кг против билета 699.7 кг предлагал вылет
            # каждый опрос и сам же его отклонял (не хватало 0.3 кг до
            # собственного порога), а ветка добычи не выполнялась — ветка
            # вылета возвращалась первой. Симулятор всё равно перепроверит
            # топливо: отказ вернётся not_enough_fuel и вырастит margin.
            t = self.targets.get(pid)
            if t is not None and t["ok"]:
                return {"type": "travel_to_planet", "planet_id": pid}
            cost = self._cost_of(pid, ship["hold"], dest["star"] != ship["star"])
            if ship["fuel"] + 1e-9 < cost * self.margin + EPS_KG:
                return None                         # топлива заведомо нет — не долбим невыполнимое
            return {"type": "travel_to_planet", "planet_id": pid}
        if kind == "deploy":
            if state != "ORBITING" or not rover:
                return None
            if ship.get("can_land") is False:
                return None                         # посадка не по карману: не предлагаем
            return {"type": "deploy"}
        if kind == "recall":
            # Взлёт проверяет симулятор по ФАКТУ (ascent_fuel_kg — худший
            # случай с полным трюмом, им нельзя блокировать частичный
            # взлёт). N40 (§21): НОВОЕ — ядро имеет гейт программы
            # возврата (ascent_would_strand); зеркалим ЕГО опубликованный
            # вердикт (launch_plan.would_strand), чтобы не тратить опрос
            # на предложение, которое среда отвергнет (дисциплина зеркал:
            # тот же предикат, один источник — блок наблюдения).
            if state == "LANDED":
                lp = ship.get("launch_plan")
                if isinstance(lp, dict) and lp.get("would_strand"):
                    return None
                return {"type": "recall"}
            return None
        if kind == "drone_send":
            # DRONE-F: отправка ровера. Симулятор проверит окно и бак ровера;
            # отказ придёт feedback'ом (drone_refused) и цель будет помечена.
            pid = action.get("planet_id")
            if not (isinstance(pid, str) and pid in self.planet_ids):
                return None
            return {"type": "drone_send", "planet_id": pid}
        if kind == "build":
            # Цена стройки — цена ЧЕРТЁЖА, который бот реально предложит
            # (см. _child_build_cost), а не константа BUILD_COST_KG.
            # Диагностика evo_headless y=50304 (2026-12-06): 3 матки висели
            # в орбите с 137-146 т руды против барьера 150 т — константа
            # ветоировала каждую стройку 50 тыс. лет: ни одного потомка,
            # ни одного транзита, эволюция стояла на поколении 1. Симулятор
            # всё равно пересчитывает цену по факту (мутированный потомок,
            # отказ not_enough_mass возвращается feedback'ом): валидатор
            # лишь не должен ветоировать то, что среда приняла бы.
            d = action.get("design")
            price = _num(d.get("dry_kg"), 0.0) * 1.25 if isinstance(d, dict) else 0.0
            if price <= 0.0:
                try:
                    price = self._child_build_cost(o)
                except Exception:
                    price = BUILD_COST_KG
            if (state == "ORBITING" and ship["hold"] + 1e-9 >= price
                    and o["ships_total"] < FLEET_LIMIT):
                out = {"type": "build"}
                if isinstance(d, dict):
                    out["design"] = d
                return out
        if kind == "load_depot":
            # LANDED housekeeping: depot -> hold (no rocket attached).
            if state == "LANDED" and ship["hold"] + 1e-9 < ship.get("hold_cap", 0.0):
                return {"type": "load_depot", "kg": action.get("kg")}
            return None
        if kind == "jettison":
            # Сброс балласта симулятор ограничивает сам (kg -> фактический
            # трюм, масса уходит из учёта честно). Предлагаем только с грузом.
            # N33: ветка too-heavy с полным баком передаёт ТОЧНЫЙ kg — ровно
            # лишнее против взлётного предела (зеркало _liftable_hold_kg);
            # без kg среда сбрасывает весь трюм.
            if state in ("ORBITING", "LANDED") and ship["hold"] > 0.0:
                out = {"type": "jettison"}
                kg = action.get("kg")
                if isinstance(kg, (int, float)) and float(kg) > 0.0:
                    out["kg"] = float(kg)
                return out
            return None
        if kind == "recycle_stage":
            # N27-C (зеркало ночи-18/срез 8: тот же предикат, что и ветка
            # _spent_stage_action -- иначе валидатор отбросил бы честное
            # решение, а без него долбил бы отказами). Среда принимает
            # демонтаж при attached > 1 и свободном месте под ЯВНУЮ массу
            # ступени (books[0].dry_kg); решение бота -- только отработавшую
            # (spent) нижнюю ступень designed-стека В ЛЮБОМ состоянии
            # крепления (N28-B: attached или carried). Юниформ
            # без stage_books не предлагает и не валидирует -- побайтово
            # прежние решения.
            books = ship.get("stage_books") or []
            if not books:
                return None
            if state not in ("ORBITING", "TRANSIT", "LANDED"):
                return None
            if ship.get("stages_attached", 0) <= 1:
                return None  # автобус не сбрасывается (last_stage)
            bottom = books[0]
            # N28-B: carried enters the cycle too -- the mirror of the
            # _spent_stage_action predicate above (night-17 discipline).
            if not (
                bottom.get("spent")
                and bottom.get("state") in ("attached", "carried")
            ):
                return None  # не отработавшая -- не трогаем
            if ship["hold"] + _num(bottom.get("dry_kg")) > ship["hold_cap"] + 1e-9:
                return None  # нет места (no_hold_space): не долбим отказом
            return {"type": "recycle_stage"}
        if kind == "recycle_scrap":
            # N27-C: зеркало гейта процесса. Гейт -- ДОКАЗАННАЯ практика
            # флота (chain.processes_proven.recycling, публикуется только
            # при включённой цепочке); линия работает на орбите/поверхности;
            # пер-сплавочная ветка требует лом ИМЕННО этого сплава, ветка
            # без material -- нетипированный лом > 0. Бюджет мощности окна
            # средой не публикуется: plant_busy остаётся честным разовым
            # отказом самой среды, не порогом бота.
            chain = o.get("chain") or {}
            if not chain.get("recycling_proven"):
                return None
            if state not in ("ORBITING", "LANDED"):
                return None
            material = action.get("material")
            if isinstance(material, str) and material:
                alloy = chain.get("alloy_scrap") or {}
                if float(alloy.get(material, 0.0) or 0.0) <= 0.0:
                    return None  # нет лома этого сплава
                return {"type": "recycle_scrap", "material": material}
            if float(chain.get("scrap_kg", 0.0) or 0.0) <= 0.0:
                return None  # нетипированного лома нет
            return {"type": "recycle_scrap"}
        return None

    def _safe_fallback(self, obs):
        """Аварийная логика на случай непредвиденной ошибки в основной."""
        ship = obs.get("ship") if isinstance(obs, dict) else None
        if not isinstance(ship, dict):
            return None
        state = ship.get("state")
        if state == "LANDED":
            return {"type": "recall"} if _num(ship.get("depot_kg")) >= 200.0 else None
        if state != "ORBITING":
            return None
        if (_num(ship.get("hold_kg")) >= BUILD_COST_KG
                and int(_num(obs.get("ships_total"), 1.0)) < FLEET_LIMIT):
            return {"type": "build"}
        here = ship.get("planet_id")
        here_a = self.by_id[here]["a"] if here in self.by_id else 0.0
        pool = [p["id"] for p in self.by_star.get(str(ship.get("star_id")), []) if p["id"] != here]
        pool.sort(key=lambda pid: (abs(self.by_id[pid]["a"] - here_a), pid))
        if pool and _num(ship.get("fuel_kg")) >= 3.0 * self._hop_cost(0.0):
            return {"type": "travel_to_planet", "planet_id": pool[0]}
        return None

