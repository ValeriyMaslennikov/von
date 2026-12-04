"""Scenario sweep: can the probe fleet capture all accessible stars?

Owner directive 2026-12-05: запустить БЕЗ визуализации долгую симуляцию и
посмотреть, захватят ли корабли все доступные звёзды; изучить разные
сценарии с разными стартовыми условиями (широкий свип: старты, число
зондов, сиды, лимит флота, бедная/богатая окрестность, стратегия бота).

Capture definition (директива 2026-12-03, без изменений): the union of
`visited_stars` over all ships covers every catalog star — the probe
ARRIVED. Колонизация tracked as landings/builds; топливные балансы и
ACTION_FAILED reasons объясняют, почему сценарий не долетел.

Each scenario is a CHUNKED headless run: состояние пиклится между
invocations (как galaxy_conquest_chunk.py), так что sandbox может убить
процесс в любой момент — прогон продолжается следующим вызовом.

  uv run python scripts/capture_scenarios.py list
  uv run python scripts/capture_scenarios.py run <id> [--minutes 8] [--years 12000]
  uv run python scripts/capture_scenarios.py reset <id>
  uv run python scripts/capture_scenarios.py report

Scenario axes (все — стартовые условия/среда, никаких правок физики):
  id, seed, probes, start (best|planet id), fleet_cap (MAX_SHIPS),
  rich (multiplier of every planet's resource_rich), bot (my|demo).
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import pickle
import sys
import time
from pathlib import Path

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# NOTE 2026-12-05: this file used to set simmod.WARP_MAX_SURFACE_STEPS/TICKS
# -- constants the sim never read (dead knobs). The REAL bounded-work knobs
# live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY, WARP_MAX_DECIDE_
# ROUNDS) and stay untouched: no pace tuning, the honest duty cycle applies.
STRIDE_TICKS = 48_000_000  # ~91 sim-years per stride
STATE_DIR = Path("/tmp/capture_sweep")
SNAPSHOT_EVERY = 10  # strides between history points


@dataclasses.dataclass(frozen=True)
class Scenario:
    id: str
    seed: int
    probes: int
    start: str  # "best" or a planet id (sol-p1 = горячий Меркурий-класс)
    fleet_cap: int
    rich: float  # multiplier of every planet's resource_rich (среда)
    bot: str  # "my" (эволюционный my_bot) | "demo" (простой baseline)


def scenario_list() -> list[Scenario]:
    """Wide sweep (owner choice 2026-12-05): 14 сценариев, 12+ осей."""
    out: list[Scenario] = []
    out.append(Scenario("base-3-42", 42, 3, "best", 24, 1.0, "my"))
    out.append(Scenario("base-1-42", 42, 1, "best", 24, 1.0, "my"))
    out.append(Scenario("base-3-7", 7, 3, "best", 24, 1.0, "my"))
    out.append(Scenario("base-3-2026", 2026, 3, "best", 24, 1.0, "my"))
    out.append(Scenario("base-6-42", 42, 6, "best", 24, 1.0, "my"))
    out.append(Scenario("start-p1-3-42", 42, 3, "sol-p1", 24, 1.0, "my"))
    out.append(Scenario("start-p1-1-42", 42, 1, "sol-p1", 24, 1.0, "my"))
    out.append(Scenario("fleet12-3-42", 42, 3, "best", 12, 1.0, "my"))
    out.append(Scenario("fleet48-3-42", 42, 3, "best", 48, 1.0, "my"))
    out.append(Scenario("rich-3-42", 42, 3, "best", 24, 2.0, "my"))
    out.append(Scenario("poor-3-42", 42, 3, "best", 24, 0.5, "my"))
    out.append(Scenario("demo-3-42", 42, 3, "best", 24, 1.0, "demo"))
    out.append(Scenario("rich-1-7", 7, 1, "best", 24, 2.0, "my"))
    out.append(Scenario("fleet48-rich-3-42", 42, 3, "best", 48, 2.0, "my"))
    return out


def scenario_by_id(sid: str) -> Scenario:
    for sc in scenario_list():
        if sc.id == sid:
            return sc
    raise KeyError(f"unknown scenario id {sid!r} (see 'list')")


def build_sim(sc: Scenario) -> SimState:
    """Fresh sim for the scenario: seed, стартовая планета, лимит флота,
    богатство окрестности (среда), бот-стратегия."""
    simmod.MAX_SHIPS = sc.fleet_cap
    sim = SimState.create(seed=sc.seed)
    if sc.rich != 1.0:
        for planets in sim.planets_by_star.values():
            for pl in planets:
                # Planet is a frozen dataclass — the environment axis must
                # still be settable for the scenario (presentation of the
                # starting world, физика не трогается).
                object.__setattr__(pl, "resource_rich", round(pl.resource_rich * sc.rich, 4))
        # Intel — то, что боты видят при рождении: среда должна совпадать.
        sim._intel = sim._build_intel()
    bot = load_bot_class(
        "vnp_sim.units.my_bot" if sc.bot == "my" else "vnp_sim.universe.bots.demo_bot"
    )
    anchor = sim.best_planet_of("sol").id if sc.start == "best" else sc.start
    for i in range(sc.probes):
        # spawn_ship не проверяет лимит — применяем его здесь (spawn_bot_ship
        # поднимает RuntimeError на переполнении, но не даёт выбрать планету).
        if len(sim.ships) >= sc.fleet_cap:
            break
        sim.spawn_ship(
            f"probe-{i + 1:02d}", "sol", anchor, is_bot=True, bot_class=bot
        )
    return sim


def visited_union(sim: SimState) -> set[str]:
    out: set[str] = set()
    for s in sim.ships.values():
        out.update(s.visited_stars)
    return out


def _state_path(sid: str) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / f"{sid}.pkl"


def load_state(sid: str):
    p = _state_path(sid)
    if p.exists():
        with open(p, "rb") as f:
            return pickle.load(f)
    return None


def run_scenario(sc: Scenario, minutes: float, year_cap: float) -> int:
    """Continue (or start) the scenario until the wall budget, the year cap
    or capture. Prints a live line every 10 strides."""
    # The pilot class rides inside the pickled sim; this load only keeps the
    # import side effects in sync with build_sim (parity across restarts).
    load_bot_class(
        "vnp_sim.units.my_bot" if sc.bot == "my" else "vnp_sim.universe.bots.demo_bot"
    )
    st = load_state(sc.id)
    if st is None:
        sim = build_sim(sc)
        arrivals: dict[str, float] = {}
        landings: collections.Counter = collections.Counter()
        builds: collections.Counter = collections.Counter()
        fails: collections.Counter = collections.Counter()
        history: list[tuple[float, int, int]] = []
        n = 0
        print(f"[{sc.id}] fresh: seed={sc.seed} probes={sc.probes} start={sc.start} "
              f"cap={sc.fleet_cap} rich={sc.rich} bot={sc.bot}")
    else:
        sim = st["sim"]
        simmod.MAX_SHIPS = sc.fleet_cap  # module constants не пиклятся
        arrivals, landings, builds, fails = st["arrivals"], st["landings"], st["builds"], st["fails"]
        history, n = st["history"], st["strides"]

    all_stars = set(sim.stars.keys())
    t0 = time.time()
    budget = minutes * 60.0
    stop_reason = ""
    while time.time() - t0 < budget:
        t1 = time.time()
        sim.step(ticks=STRIDE_TICKS)
        n += 1
        for ev in sim.drain_events():
            kind = ev.get("event")
            if kind == "SHIP_ARRIVED":
                star = str(ev.get("star_id"))
                if star not in arrivals:
                    arrivals[star] = sim.years
            elif kind == "SHIP_LANDED":
                try:
                    landings[sim.planet(str(ev.get("planet_id"))).star_id] += 1
                except KeyError:
                    pass
            elif kind == "SHIP_BUILT":
                try:
                    builds[sim.planet(str(ev.get("planet_id"))).star_id] += 1
                except KeyError:
                    pass
            elif kind == "ACTION_FAILED":
                fails[str(ev.get("reason"))] += 1
        vis = visited_union(sim)
        if n % SNAPSHOT_EVERY == 0:
            history.append(
                (round(sim.years, 1), len(vis), len(sim.ships))
            )
            transits = sum(1 for s in sim.ships.values() if s.state == "TRANSIT")
            print(
                f"[{sc.id}] stride {n} y={sim.years:.0f} ships={len(sim.ships)} "
                f"transits={transits} visited={len(vis)}/{len(all_stars)} "
                f"({time.time() - t1:.1f}s)",
                flush=True,
            )
        if len(vis) >= len(all_stars):
            history.append((round(sim.years, 1), len(vis), len(sim.ships)))
            stop_reason = "CAPTURED"
            break
        if sim.years >= year_cap:
            stop_reason = "YEAR_CAP"
            break
    if not stop_reason:
        stop_reason = "WALL_BUDGET"

    wall_before = load_wall(sc.id)
    with open(_state_path(sc.id), "wb") as f:
        pickle.dump(
            {
                "sim": sim,
                "arrivals": arrivals,
                "landings": landings,
                "builds": builds,
                "fails": fails,
                "history": history,
                "strides": n,
                "year_cap": year_cap,
                "scenario": dataclasses.asdict(sc),
                "wall_s": round(wall_before + time.time() - t0, 1),
            },
            f,
        )
    vis = visited_union(sim)
    print(
        f"[{sc.id}] stop={stop_reason} y={sim.years:.0f} visited={len(vis)}/"
        f"{len(all_stars)} ships={len(sim.ships)} wall_total={load_wall(sc.id):.0f}s"
    )
    return 0


def load_wall(sid: str) -> float:
    st = load_state(sid)
    return float(st["wall_s"]) if st and "wall_s" in st else 0.0


def cmd_report() -> int:
    rows = []
    for sc in scenario_list():
        st = load_state(sc.id)
        if st is None:
            rows.append({"id": sc.id, "status": "not started"})
            continue
        sim = st["sim"]
        vis = visited_union(sim)
        all_stars = set(sim.stars.keys())
        captured_at = max(st["arrivals"].values()) if len(vis) >= len(all_stars) and st["arrivals"] else None
        rows.append(
            {
                "id": sc.id,
                "years": round(sim.years),
                "visited": f"{len(vis)}/{len(all_stars)}",
                "captured": "YES" if len(vis) >= len(all_stars) else "no",
                "capture_year": f"{captured_at:.0f}" if captured_at else "-",
                "ships": len(sim.ships),
                "landings": sum(st["landings"].values()),
                "builds": sum(st["builds"].values()),
                "top_fails": dict(st["fails"].most_common(3)),
                "arrivals": {k: round(v) for k, v in sorted(st["arrivals"].items(), key=lambda kv: kv[1])},
            }
        )
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "run", "reset", "report"])
    ap.add_argument("sid", nargs="?", default="")
    ap.add_argument("--minutes", type=float, default=8.0)
    ap.add_argument("--years", type=float, default=12_000.0)
    args = ap.parse_args()
    if args.cmd == "list":
        for sc in scenario_list():
            print(f"{sc.id:20s} seed={sc.seed:<5d} probes={sc.probes} start={sc.start:7s} "
                  f"cap={sc.fleet_cap:<3d} rich={sc.rich:<4} bot={sc.bot}")
        return 0
    if args.cmd == "reset":
        p = _state_path(args.sid)
        if p.exists():
            p.unlink()
            print(f"reset {args.sid}")
        return 0
    if args.cmd == "report":
        return cmd_report()
    run_scenario(scenario_by_id(args.sid), args.minutes, args.years)
    return 0


if __name__ == "__main__":
    sys.exit(main())
