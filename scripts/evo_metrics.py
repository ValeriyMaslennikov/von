"""Evolution metrics per spec 16.2/16.3 -- the "check the evolution" instrument.

Reads a saved evo_headless state pickle (/tmp/evo_headless.pkl by default)
and prints the evolution-health report: survival, reproduction, genome
diversity, selection pressure, exploration and the honest-economy ledger.
Every number is computed from the registry state (births/deaths/ships/
surfaces), never estimated.

    .venv/bin/python scripts/evo_metrics.py [/tmp/evo_headless.pkl]

Spec sections covered (docs/spec_ru.md):
- 16.2 survivability / reproduction success / lifespan / resource ledger;
- 16.3 fitness by generation, engine mix, genome spread (mutation work).

No wall clocks, no randomness (I-3/I-5): pure read-only analysis.
"""

from __future__ import annotations

import collections
import pickle
import statistics
import sys

sys.path.insert(0, ".")

from vnp_sim.core.si import TICKS_PER_YEAR
from vnp_sim.universe.genome import TRAIT_KEYS, fitness


def _years(ticks: float) -> float:
    return ticks / TICKS_PER_YEAR


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/evo_headless.pkl"
    with open(path, "rb") as fh:
        st = pickle.load(fh)
    sim = st["sim"]
    stats = st["stats"]

    ships = list(sim.ships.values())
    births = sim.births
    deaths = sim.deaths
    tick = sim.tick

    print(f"=== evolution metrics @ y={_years(tick):.1f} "
          f"({path}) ===")

    # ---- population structure ------------------------------------------
    by_gen: dict[int, list] = collections.defaultdict(list)
    for s in ships:
        by_gen[s.gen].append(s)
    print(f"alive: {len(ships)}  caps: MAX_SHIPS={len(ships)}"
          f"  births: {len(births)}  deaths: {len(deaths)}")
    for g in sorted(by_gen):
        n = len(by_gen[g])
        eng = collections.Counter(s.engine_name for s in by_gen[g])
        print(f"  gen{g}: {n} alive  engines={dict(eng)}")

    # ---- spec 16.2: survivability / lifespan ---------------------------
    print("--- survivability (16.2) ---")
    ages = [
        _years(tick - births[s.id]["tick"]) for s in ships if s.id in births
    ]
    if ages:
        print(f"  age of the living, y: min={min(ages):.1f} "
              f"median={statistics.median(ages):.1f} max={max(ages):.1f}")
    for sid, d in sorted(deaths.items(), key=lambda kv: kv[1]["tick"]):
        born = births.get(sid, {}).get("tick")
        age = _years(d["tick"] - born) if born is not None else None
        print(f"  DEATH {sid}: cause={d['cause']} age={age and round(age, 1)}y "
              f"state={d['state']} gen={d.get('gen')}")
    worst = max(ships, key=lambda s: s.bus_wear)
    # bus wear accrues per burn (PHYS stage 7), not per year: the mortality
    # projection is a BAND, not a date -- report the honest wear margin.
    print(f"  bus wear margin: max={worst.bus_wear:.3f} "
          f"(death at 1.0) on {worst.id}; median="
          f"{statistics.median([s.bus_wear for s in ships]):.3f}")
    worn = sum(1 for s in ships if s.engine_worn_out)
    leaky = sum(1 for s in ships if s.tank_leak_frac > 1e-12)
    print(f"  drives worn_out: {worn}/{len(ships)}  tanks leaky: {leaky}")

    # ---- spec 16.2: reproduction ---------------------------------------
    print("--- reproduction (16.2) ---")
    attempts = sum(s.build_attempts for s in ships)
    born_n = sum(1 for b in births.values() if b["is_bot"])
    print(f"  build attempts (living): {attempts}  bot births: {born_n}")
    if attempts:
        print(f"  reproduction success: {born_n / attempts * 100:.1f}% "
              f"of living-fleet attempts")
    kids = [s.children for s in ships]
    if kids:
        print(f"  children per living probe: min={min(kids)} "
              f"median={statistics.median(kids)} max={max(kids)}")
    stats_fails = stats.get("fails", collections.Counter())
    fleet_limit = stats_fails.get("fleet_limit", 0)
    print(f"  fleet_limit refusals (cumulative): {fleet_limit}")

    # ---- spec 16.3: selection / diversity ------------------------------
    print("--- selection & diversity (16.3) ---")
    for g in sorted(by_gen):
        fit = [fitness(s) for s in by_gen[g]]
        dry = [s.genome.dry_kg for s in by_gen[g]]
        print(f"  gen{g}: fitness mean={statistics.mean(fit):.2f} "
              f"max={max(fit):.2f}  dry_kg spread "
              f"{min(dry)/1000:.0f}..{max(dry)/1000:.0f}t")
    for g in sorted(by_gen):
        if len(by_gen[g]) < 2:
            continue
        spread: dict[str, float] = {}
        for k in TRAIT_KEYS:
            vals = [
                s.genome.traits.get(k, 0.5)
                for s in by_gen[g] if s.genome.traits
            ]
            if len(vals) >= 2 and statistics.pstdev(vals) > 0:
                spread[k] = statistics.pstdev(vals)
        top = sorted(spread.items(), key=lambda kv: -kv[1])[:4]
        print(f"  gen{g} trait stdev: "
              + ", ".join(f"{k}={v:.3f}" for k, v in top))

    # ---- exploration ----------------------------------------------------
    print("--- exploration ---")
    hops = [s.hops for s in ships]
    stars = sorted({sid for s in ships for sid in s.visited_stars})
    transits = [s for s in ships if s.state == "TRANSIT"]
    print(f"  hops: median={statistics.median(hops) if hops else 0} "
          f"max={max(hops) if hops else 0}  stars_reached={stars}")
    eta = sorted(
        (_years(t.arrival_tick - tick), t.id, t.target_planet_id)
        for t in transits
    )
    for y, sid, tgt in eta[:6]:
        print(f"  TRANSIT {sid} -> {tgt} ETA {y:.1f}y")
    if len(eta) > 6:
        print(f"  ... +{len(eta) - 6} more in flight")

    # ---- honest-economy ledger -----------------------------------------
    print("--- economy ---")
    dry = sum(s.dry_kg for s in ships)
    fuel = sum(s.fuel_kg for s in ships)
    hold = sum(s.hold_kg for s in ships)
    print(f"  fleet mass t: dry={dry/1000:.0f} fuel={fuel/1000:.0f} "
          f"hold={hold/1000:.0f}")
    depots = 0.0
    for pid in sorted({s.planet_id for s in ships if s.planet_id}):
        surf = sim.get_surface(pid)
        depots += sum(surf.stored_kg.values())
    print(f"  depots total: {depots/1000:.1f}t  "
          f"production waste: {sim.production_waste_kg/1000:.1f}t")
    builds = stats.get("builds", collections.Counter())
    print(f"  builds (cumulative): {dict(builds)}")
    print(f"  fails (cumulative): {dict(stats_fails)}")
    print(f"  refits: {stats.get('refits', 0)}  deaths: "
          f"{stats.get('deaths', 0)}  bot_errors: {len(stats.get('bot_err_log', []))}")
    return 0


if __name__ == "__main__":
    main()
