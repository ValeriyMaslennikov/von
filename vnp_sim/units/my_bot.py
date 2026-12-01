"""Бот-пилот для симулятора зондов фон Неймана (v3).

Один файл, только stdlib, без random/time/os/файлов/сети/потоков. Стратегия
детерминирована: единственная случайность — множитель 2–8% к цели на общем складе
для нескольких маток, и разыгрывается он только через rng из конструктора.

Стратегия (кратко):
  * корневой зонд («матка») добывает руду там, где богато, и строит копии,
    пока во флоте есть место; несколько маток на одном складе не мешают друг
    другу: цель каждой случайно чуть отличается, очередь честная;
  * каждая копия по своей родословной (номер корня и номер ребёнка в id)
    получает роль «первопроходца» и свою звезду: ближние звёзды — первым
    номерам, поэтому флот расходится по звёздам без переговоров;
  * первопроходец копит топливо ровно на межзвёздный перелёт (Циолковский,
    груз в трюме учитывается) и летит к богатейшей планете своей звезды;
  * запасные копии и потомки колонистов остаются в системе: разведывают
    непосещённые планеты, добывают и строят, если откроется место во флоте;
  * топливо проверяется ДО предложения перелёта; после отказа not_enough_fuel
    зонд идёт копать, запас на перелёт растёт, после двух отказов цель меняется;
  * сколько сидеть на планете, решается из потребности (руда на стройку +
    топливо на следующий шаг с учётом 40%, уходящих потомку), а не по порогу;
    если чужой recall раз за разом забирает склад раньше — перелетаем;
  * правила симулятора (что заполняет recall раньше — бак или трюм; платит
    ли родитель топливом за стройку) выводятся по наблюдениям и попадают в план.
"""

import math

# --- Константы мира (ТЗ §5–§6) ---
DRY_KG = 500.0                 # сухая масса корабля, кг
UE_KMS = 40.0                  # nuclear-pulse: скорость истечения, км/с
CRUISE_SYS_KMS = 8.0           # крейсерская внутри системы, км/с
CRUISE_STAR_KMS = 30.0         # крейсерская межзвёздная, км/с
HOLD_CAP_KG = 300.0            # трюм, кг
FUEL_CAP_KG = 2000.0           # бак, кг
BUILD_COST_KG = 240.0          # руда на копию, кг
FLEET_LIMIT = 12
CHILD_FUEL_SHARE = 0.4         # доля топлива родителя, уходящая потомку
TICKS_PER_POLL = 60
TICKS_PER_YEAR = 525600
POLLS_PER_YEAR = TICKS_PER_YEAR // TICKS_PER_POLL

MIN_FUEL_KG = 500.0            # мобильный запас: ~2 перелёта внутри системы
POOR_RICH = 0.7                # планета с resource_rich ниже — «бедная»
RICH_GAIN = 1.5                # перелетать ради добычи только на настолько же более богатую
MAX_STAY_POLLS = 3 * POLLS_PER_YEAR   # предельный срок одного сидения на планете (3 года)
STALL_POLLS = 24 * 30                  # 30 суток без роста склада — ровер, похоже, застрял
EPS_KG = 1.0                   # абсолютный запас сверх расчётной стоимости перелёта

_K_SYS = math.exp(2.0 * CRUISE_SYS_KMS / UE_KMS) - 1.0     # ≈ 0.4918
_K_STAR = math.exp(2.0 * CRUISE_STAR_KMS / UE_KMS) - 1.0   # ≈ 3.4817

FAILURES = ("not_in_orbit", "not_landed", "already_there", "invalid_target",
            "not_enough_fuel", "not_enough_mass", "fleet_limit", "no_rover_aboard")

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


def hop_cost(hold_kg):
    """Топливо на перелёт внутри системы (разгон + торможение), кг."""
    return (DRY_KG + max(0.0, hold_kg)) * _K_SYS


def star_cost(hold_kg):
    """Топливо на межзвёздный перелёт (разгон + торможение), кг."""
    return (DRY_KG + max(0.0, hold_kg)) * _K_STAR


def max_cargo_for_star(margin):
    """Максимальный груз, с которым межзвёздный перелёт влезает в полный бак, кг."""
    return FUEL_CAP_KG / (margin * _K_STAR) - DRY_KG


class Bot:
    def __init__(self, ship_id: str, intel: dict, rng) -> None:
        self.ship_id = str(ship_id)
        self.rng = rng  # единственный допустимый источник случайности; используется только для race_cut
        # память корабля (живёт, пока жив этот экземпляр) — заводим до разбора данных,
        # чтобы конструктор не мог упасть: любой мусор в id/intel даёт безопасные значения
        self.birth = None            # снимок первого опроса
        self.role = None             # mother | pioneer | local | colonizer
        self.target_star = None      # звезда первопроходца
        self.r_est = 1               # оценка числа корневых зондов
        self.visited = []            # планеты, где уже были (список — ради стабильного порядка)
        self.bad_targets = {}        # planet_id -> счётчик отказов (>= 2 — цель пропускается)
        self.slow_planet = None      # планета, где склад не растёт
        self.margin = 1.0            # множитель к расчётной стоимости перелёта (растёт после not_enough_fuel)
        self.rule = RULE_UNKNOWN     # что заполняет recall раньше: бак или трюм
        self.build_costs_fuel = None # платит ли родитель 40% топлива за стройку
        self.fuel_blocked = False    # пришёл not_enough_fuel — нужно копать
        self.no_rover = False        # симулятор ответил no_rover_aboard
        self.prev = None             # нормализованный прошлый опрос
        self.last_action = None
        self.polls = 0
        self.land_poll = None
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
                "temp": _num(p.get("temp_c"), 0.0),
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
            "gen": max(1, int(_num(s.get("gen"), 1.0))),
            "children": max(0, int(_num(s.get("children")))),
        }
        return {
            "tick": int(_num(obs.get("tick"))) if isinstance(obs, dict) else 0,
            "ships_total": max(0, int(_num(obs.get("ships_total"), 1.0))) if isinstance(obs, dict) else 1,
            "last_result": obs.get("last_result") if isinstance(obs, dict) else None,
            "ship": ship,
        }

    def _assign_role(self, o):
        """Роль по родословной: матка, первопроходец с номером звезды или запасной."""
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
        k1 = path[0]
        if len(path) == 1:
            # Порядковый номер рождения (ships_total при рождении минус число корней R минус 1) — это номер
            # звезды: у него нет дублей при любом порядке строек. R оцениваем как (флот − 1) / k: у k-го
            # ребёнка флот ≈ k·R + 1 (строят параллельно, порядок любой); минимум — номер своего корня.
            s_birth = o["ships_total"]
            self.r_est = max(1, self.root_idx + 1, (s_birth - 1) // max(1, k1))
            n = max(0, self.root_idx) if k1 <= 1 else s_birth - self.r_est - 1
        else:
            n = len(others) + (k1 - 1) + (path[1] - 1)   # внуки и глубже — запасные
        if n < len(others):
            self.role, self.target_star = "pioneer", others[n]
        else:
            self.role = "local"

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
        if self.birth is None:
            self._assign_role(o)
        if ship["planet"] and ship["planet"] not in self.visited:
            self.visited.append(ship["planet"])
        if self.slow_planet is not None and self.slow_planet != ship["planet"]:
            self.slow_planet = None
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
        elif fail == "invalid_target":
            if isinstance(target, str):
                self.bad_targets[target] = 99
        elif fail == "already_there":
            if isinstance(target, str) and target not in self.visited:
                self.visited.append(target)
        elif fail == "no_rover_aboard":
            self.no_rover = True

    def _infer_rules(self, o):
        """По дельтам между опросами узнаём, как симулятор делит склад и берёт ли топливо за стройку."""
        prev = self.prev
        if prev is None:
            return
        ps, s = prev["ship"], o["ship"]
        if (ps["planet"], ps["star"]) != (s["planet"], s["star"]):
            return                                   # между опросами был перелёт — дельты ни о чём не говорят
        dh, df = s["hold"] - ps["hold"], s["fuel"] - ps["fuel"]
        if ps["state"] == "LANDED" and s["state"] == "ORBITING":
            self.fuel_blocked = False                 # склад забрали: топливо для новой попытки есть
            self.race_cut = 0.0                       # до следующей высадки цель полная
            self.drops, self.drop_level = 0, None     # счётчик «голодовки» начинается заново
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
              and abs((ps["hold"] - s["hold"]) - BUILD_COST_KG) <= 1.0 and ps["fuel"] > 0.0):
            ratio = s["fuel"] / ps["fuel"]            # прошла стройка: 0.6 — родитель платит
            if ratio <= 0.7:
                self.build_costs_fuel = True
            elif ratio >= 0.95:
                self.build_costs_fuel = False

    # --- Сидим на планете ---

    def _when_landed(self, o, prev):
        ship = o["ship"]
        if self.land_poll is None:
            self.land_poll = self.polls
            # склад общий: у равных целей побеждает тот, кого опрашивают первым. Несколько маток с
            # одинаковыми целями разыгрывают случайный множитель 2–8% заново при каждой высадке — очередь
            # становится справедливой без перелётов. Первопроходцам (их цель — точное топливо для старта),
            # одиночной матке и запасным скидка не нужна.
            if self.role == "mother" and self.birth["ships_total"] >= 2:
                self.race_cut = 0.02 + 0.06 * self._rand()
            else:
                self.race_cut = 0.0
        depot = ship["depot"]
        if self.stall_ref is None or self.stall_ref[0] != depot:
            self.stall_ref = (depot, self.polls)
        if not (ship["rover"] and not self.no_rover):
            return {"type": "recall"}                # добывать больше нечем: забираем что есть
        if ship["planet"] == self.bored:
            return {"type": "recall"}                # здесь чередование deploy/recall ничего не даёт
        target = self._depot_target(o)
        if depot >= target * (1.0 - self.race_cut):
            return {"type": "recall"}
        if self._contested(prev, o, depot, target):
            return {"type": "recall"}
        stalled = self.polls - self.stall_ref[1] >= STALL_POLLS
        if stalled or self.polls - self.land_poll >= MAX_STAY_POLLS:
            self.slow_planet = ship["planet"]        # здесь копают медленно — после взлёта уйдём
            return {"type": "recall"}
        return None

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

    def _when_orbiting(self, o):
        self.land_poll, self.stall_ref = None, None
        ship = o["ship"]
        hold, fuel = ship["hold"], ship["fuel"]
        rover = ship["rover"] and not self.no_rover
        can_build = o["ships_total"] < FLEET_LIMIT and hold >= BUILD_COST_KG
        pioneer = self.role == "pioneer"
        if pioneer and (not self._star_flight_possible(o) or self._launch_planet() is None):
            self.role, pioneer = "local", False       # до другой звезды так не долететь
        # 1) стройка: копия — самый быстрый рост флота. Первопроходец перед стартом не
        #    строит (копит топливо), кроме случая, когда руда в трюме мешает старту.
        if can_build and (not pioneer or hold > max_cargo_for_star(self.margin)):
            return {"type": "build"}
        # 2) после not_enough_fuel — копать: руда со склада через recall попадает в бак
        if self.fuel_blocked:
            if rover:
                return {"type": "deploy"}
            self.fuel_blocked = False                 # копать нечем: остаёмся с тем, что есть
        # 3) первопроходец: старт, пока хватает топлива; иначе — копить здесь или на более богатой планете
        if pioneer:
            if fuel >= star_cost(hold) * self.margin + EPS_KG:
                return {"type": "travel_to_planet", "planet_id": self._launch_planet()}
            if rover:
                hop = self._hop_candidate(o, mine_only=True)
                if hop is not None and fuel >= self._hop_budget(hold, rover):
                    return {"type": "travel_to_planet", "planet_id": hop["id"]}
                if self._depot_target(o) > 0.0:
                    return {"type": "deploy"}        # копим топливо здесь
                return None                          # копить нечего: ждём (например, места во флоте)
            self.role = "local"
        # 4) своя система: разведка непосещённых планет, затем добыча под стройку/заправку
        hop = self._hop_candidate(o)
        if hop is not None and fuel >= self._hop_budget(hold, rover):
            return {"type": "travel_to_planet", "planet_id": hop["id"]}
        if rover and ship["planet"] != self.bored and self._depot_target(o) > 0.0:
            return {"type": "deploy"}
        return None

    def _launch_planet(self):
        """Богатейшая планета звезды-цели (если она не отклонена отказами)."""
        best = None
        for p in self.by_star.get(self.target_star, []):
            if self.bad_targets.get(p["id"], 0) >= 2:
                continue
            if best is None or (-p["rich"], p["id"]) < (-best["rich"], best["id"]):
                best = p
        return best["id"] if best else None

    def _star_flight_possible(self, o):
        """Влезает ли межзвёздный перелёт в бак при известных правилах recall/стройки."""
        cap = o["ship"]["fuel_cap"]
        if self.rule in (RULE_HOLD_FIRST, RULE_INDEPENDENT):
            if self.build_costs_fuel is True:
                return False       # трюм будет забит рудой, а стройка заберёт 40% бака
            if (o["ships_total"] >= FLEET_LIMIT and o["ship"]["hold"] > max_cargo_for_star(self.margin)):
                return False       # руду из трюма не сбросить: строить некуда
            return star_cost(HOLD_CAP_KG - BUILD_COST_KG) * self.margin + EPS_KG <= cap
        return star_cost(o["ship"]["hold"]) * self.margin + EPS_KG <= cap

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
            h_launch = max(0.0, HOLD_CAP_KG - BUILD_COST_KG) if filled else hold
            f_target = star_cost(h_launch) * self.margin + EPS_KG
        else:
            ore_want = 0.0 if fleet_full else max(0.0, BUILD_COST_KG - hold)
            will_build = (not fleet_full) and (ore_want > 0.0 or hold >= BUILD_COST_KG)
            h_after = max(0.0, hold + ore_want - BUILD_COST_KG) if will_build else hold + ore_want
            hop = self._hop_candidate(o)
            reserve = hop_cost(0.0) + EPS_KG if (ship["rover"] and not self.no_rover) else 0.0
            need_hop = hop_cost(h_after) * self.margin + EPS_KG + reserve if hop is not None else 0.0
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

    def _hop_candidate(self, o, mine_only=False, leave=False):
        """Куда имеет смысл перелететь внутри системы; None — лучше копать, где стоим.
        mine_only: не разведка, а только поиск более богатого места добычи.
        leave: искать любую другую планету (здесь склад забирают или копают медленно)."""
        ship = o["ship"]
        here = self.by_id.get(ship["planet"])
        here_rich = here["rich"] if here else 0.0
        here_a = here["a"] if here else 0.0
        leave = leave or self.slow_planet == ship["planet"] or self.contested == ship["planet"]
        tour = not mine_only and (o["ships_total"] >= FLEET_LIMIT
                                  or self.role in ("local", "colonizer"))
        best, best_key = None, None
        for p in self.by_star.get(ship["star"], []):
            if p["id"] == ship["planet"] or self.bad_targets.get(p["id"], 0) >= 2:
                continue
            if leave:
                ok = True
            elif tour:
                ok = p["id"] not in self.visited
            else:
                ok = here_rich < POOR_RICH and p["rich"] >= here_rich * RICH_GAIN
            if not ok:
                continue
            key = (-p["rich"], abs(p["a"] - here_a), p["id"])
            if best_key is None or key < best_key:
                best, best_key = p, key
        return best

    def _hop_budget(self, hold, rover):
        """Сколько топлива должно быть в баке, чтобы предлагать перелёт (с запасом на ещё один)."""
        return hop_cost(hold) * self.margin + EPS_KG + (hop_cost(0.0) + EPS_KG if rover else 0.0)

    # --- Страховка ---

    def _validate(self, action, o):
        """Действие, которое симулятор гарантированно примет (по состоянию, ресурсам и топливу); иначе None."""
        if not isinstance(action, dict):
            return None
        kind = action.get("type")
        ship = o["ship"]
        state = ship["state"]
        rover = ship["rover"] and not self.no_rover
        if kind == "travel_to_planet" and state == "ORBITING":
            pid = action.get("planet_id")
            if not (isinstance(pid, str) and pid in self.planet_ids and pid != ship["planet"]):
                return None
            dest = self.by_id[pid]
            cost = (hop_cost if dest["star"] == ship["star"] else star_cost)(ship["hold"])
            if ship["fuel"] + 1e-9 < cost * self.margin + EPS_KG:
                return None                         # топлива заведомо нет — не долбим невыполнимое
            return {"type": "travel_to_planet", "planet_id": pid}
        if kind == "deploy":
            return {"type": "deploy"} if state == "ORBITING" and rover else None
        if kind == "recall":
            return {"type": "recall"} if state == "LANDED" else None
        if kind == "build":
            if (state == "ORBITING" and ship["hold"] + 1e-9 >= BUILD_COST_KG
                    and o["ships_total"] < FLEET_LIMIT):
                return {"type": "build"}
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
        if pool and _num(ship.get("fuel_kg")) >= 3.0 * hop_cost(0.0):
            return {"type": "travel_to_planet", "planet_id": pool[0]}
        return None

