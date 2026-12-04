"""Headless check: can von Neumann probes ("drones") leave their home star system?

Terminology fixed by the owner (2026-12-03):
  bot   = the probe's brain (pilot);
  drone = a von Neumann probe itself (Ship in code);
  rover = the mining craft working a planet's surface.

Phase A -- direct capability (no bots): a seed probe at Sol tries to fly to
Alpha Centauri before and after fuelling, then warps to arrival. Also
documents the cross-star ROVER refusal (rovers are surface craft).

Phase B -- natural history: the real bot pilots decide on their own; we watch
who leaves Sol, where they go, and who arrives (budgeted warp run).

Run:
  .venv/bin/python scripts/interstellar_probe_check.py [strides] [stride_ticks] [budget_s]
"""

from __future__ import annotations

import sys
import time
from collections import Counter

from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState, rover_unit_id

TICKS_PER_YEAR = 525_960  # 1 tick = 1 sim minute


def fmt_years(tick: int) -> str:
    y = tick / TICKS_PER_YEAR
    return f"{y:,.0f}y" if y >= 100 else f"{y:.1f}y"


# --------------------------------------------------------------------------
# Phase A: can a probe physically leave its home system?
# --------------------------------------------------------------------------
def phase_a() -> None:
    print("=" * 74)
    print("PHASE A - direct capability check (no bots)")
    print("=" * 74)
    sim = SimState.create(seed=42)
    ship = sim.spawn_ship(
        "probe-test", "sol", sim.best_planet_of("sol").id, is_bot=False
    )
    target = sim.best_planet_of("alpha-cen")
    print(
        f"[A] seed probe at Sol: fuel={ship.fuel_kg:.0f}/{ship.fuel_cap_kg:.0f} kg, "
        f"hold={ship.hold_kg:.0f} kg, engine={ship.engine_name}, dry={ship.dry_kg:.0f} kg"
    )
    print(f"[A] target: {target.name} (star alpha-cen, 4.37 ly)")

    # 1) fresh probe, start fuel only -> honest refusal expected
    ok = sim.travel_to_planet(ship.id, target.id)
    sim.drain_events()
    print(f"[A] attempt on start fuel -> ok={ok}, refusal={ship.last_result}")
    assert not ok and ship.last_result == "not_enough_fuel"

    # 2) full tank -> the boost-cruise-brake departure
    ship.fuel_kg = ship.fuel_cap_kg
    ship.hold_kg = 0.0
    ok = sim.travel_to_planet(ship.id, target.id)
    evs = sim.drain_events()
    dep = next(e for e in evs if e["event"] == "SHIP_DEPARTED")
    print(
        f"[A] attempt on full tank -> ok={ok}, transfer={dep['transfer']}, "
        f"cruise={dep['cruise_kms']} km/s, dist={dep['dist_au']:.0f} AU, "
        f"duration={dep['duration_years']:.0f} years, fuel spent={dep['fuel_spent_kg']} kg"
    )
    assert ok and ship.state == "TRANSIT"

    # 3) warp to arrival (no landed ships -> cheap strides)
    arr_ev = None
    strides = 0
    t0 = time.time()
    while ship.state == "TRANSIT":
        sim.step(500_000_000)
        strides += 1
        for e in sim.drain_events():
            if e["event"] == "SHIP_ARRIVED":
                arr_ev = e
    assert arr_ev is not None
    print(
        f"[A] ARRIVED after {strides} warp strides ({time.time() - t0:.1f} s wall): "
        f"planet={arr_ev['planet_id']} star={arr_ev['star_id']} "
        f"interstellar={arr_ev['interstellar']} stars_visited={arr_ev['stars_visited']}"
    )
    print(f"[A] ship.visited_stars = {ship.visited_stars}")
    assert ship.star_id == "alpha-cen" and arr_ev["interstellar"] is True
    assert "alpha-cen" in ship.visited_stars

    # 4) document: a cross-star ROVER dispatch is refused (rovers are surface
    #    craft; whether/where rovers fly is the probes' evolution business)
    ship.fuel_kg = 60_000.0  # tonnage scale: the landing burn alone is ~28 t
    sim.deploy(ship.id)
    sol_planet = sim.best_planet_of("sol").id
    ok = sim.drone_travel_to_planet(
        ship.planet_id, rover_unit_id(ship.id), sol_planet
    )
    sim.drain_events()
    corpse = sim.get_surface(ship.planet_id).units[rover_unit_id(ship.id)]
    print(f"[A] rover hop alpha-cen -> Sol: ok={ok}, refusal={corpse.last_result}")
    print("[A] RESULT: probes CAN leave their home star system (fuel-gated, ~44k years)")
    print()


# --------------------------------------------------------------------------
# Phase B: do the bots actually do it on their own?
# --------------------------------------------------------------------------
def phase_b(strides: int, stride_ticks: int, budget_s: float) -> None:
    print(
        "=" * 74
    )
    print(
        f"PHASE B - natural history (bots decide), "
        f"{strides} strides x {stride_ticks:,} ticks, budget {budget_s:.0f} s"
    )
    print("=" * 74)
    sim = SimState.create(seed=42)
    Bot = load_bot_class()
    for _ in range(3):
        sim.spawn_bot_ship(Bot)
    home_star = {sid: s.star_id for sid, s in sim.ships.items()}

    departs: list[dict] = []  # interstellar departures
    arrivals: list[dict] = []  # interstellar arrivals
    rover_flights = Counter()  # DRONE_DEPARTED/ARRIVED
    refuses: Counter = Counter()
    builds = 0
    bot_errors: list[str] = []
    lost = 0

    t0 = time.time()
    stopped = "stride cap"
    for i in range(1, strides + 1):
        sim.step(stride_ticks)
        for e in sim.drain_events():
            kind = e.get("event", "")
            if kind == "SHIP_DEPARTED" and e.get("transfer") == "boost-cruise-brake":
                departs.append(e)
                print(
                    f"  >> DEPART t={fmt_years(sim.tick)} {e['ship_id']} "
                    f"{e['from_planet']} -> {e['to_planet']} "
                    f"cruise={e['cruise_kms']} km/s, ETA {e['duration_years']:.0f} y "
                    f"(#{len(departs)} interstellar departure)"
                )
            elif kind == "SHIP_ARRIVED" and e.get("interstellar"):
                arrivals.append(e)
                print(
                    f"  >> ARRIVE t={fmt_years(sim.tick)} {e['ship_id']} at "
                    f"{e['planet_id']} (star {e['star_id']}) stars_visited={e['stars_visited']}"
                )
            elif kind == "ACTION_FAILED":
                refuses[e.get("reason", "?")] += 1
            elif kind == "DRONE_DEPARTED":
                rover_flights["departed"] += 1
            elif kind == "DRONE_ARRIVED":
                rover_flights["arrived"] += 1
            elif kind == "ROVER_LOST":
                lost += 1
            elif kind == "SHIP_BUILT":
                builds += 1
            elif kind == "BOT_ERROR":
                bot_errors.append(str(e.get("error"))[:120])
        if i % 10 == 0 or i == 1 or i == strides:
            stars = sorted({s.star_id for s in sim.ships.values()})
            print(
                f"  stride {i:4d} t={fmt_years(sim.tick):>9s} ships={len(sim.ships):2d} "
                f"gens={max((s.gen for s in sim.ships.values()), default=1):2d} "
                f"stars={len(stars)} dep={len(departs)} arr={len(arrivals)} "
                f"builds={builds} wall={time.time() - t0:6.0f}s"
            )
        if time.time() - t0 > budget_s:
            stopped = "wall-clock budget"
            break
        if not sim.any_transit() and len(departs) >= 3 and arrivals and i > 60:
            # everyone home, nothing in flight: enough evidence, stop early
            stopped = "settled (in-flight queue empty)"
            break

    print(
        f"\n[B] stopped: {stopped} at t={fmt_years(sim.tick)} ({sim.years:,.0f} years)"
    )
    print(
        f"[B] fleet: {len(sim.ships)} ships, builds={builds}, "
        f"rover flights={dict(rover_flights)}, rovers lost={lost}"
    )
    print(f"[B] refusal reasons: {dict(refuses)}")
    if bot_errors:
        print(f"[B] BOT ERRORS: {bot_errors[:3]}")

    print("\n[B] per-ship (drone = von Neumann probe):")
    for s in sorted(sim.ships.values(), key=lambda x: x.id):
        left = any(st != home_star.get(s.id, s.star_id) for st in s.visited_stars)
        flag = "LEFTHOME" if left else "home    "
        print(
            f"  {s.id:20s} gen={s.gen:<3d} {s.engine_name:14s} {s.state:8s} "
            f"star={s.star_id:9s} planet={s.planet_id:16s} fuel={s.fuel_kg:6.0f} "
            f"hops={s.hops:<3d} stars={','.join(s.visited_stars):28s} {flag}"
        )

    stars_reached = sorted({st for s in sim.ships.values() for st in s.visited_stars})
    print(f"\n[B] stars reached by probes: {stars_reached}")
    print(f"[B] interstellar departures: {len(departs)}, arrivals: {len(arrivals)}")
    verdict = (
        "YES - probes left their home star system"
        if departs
        else "NO - no probe left its home star system in this run"
    )
    print(f"[B] VERDICT: {verdict}")
    if departs:
        in_flight = sum(1 for s in sim.ships.values() if s.state == "TRANSIT")
        print(f"[B] still in transit at stop: {in_flight}")
    print()


def main() -> int:
    strides = int(sys.argv[1]) if len(sys.argv) > 1 else 700
    stride_ticks = int(sys.argv[2]) if len(sys.argv) > 2 else 100_000_000
    budget_s = float(sys.argv[3]) if len(sys.argv) > 3 else 1800.0
    phase_a()
    phase_b(strides, stride_ticks, budget_s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
