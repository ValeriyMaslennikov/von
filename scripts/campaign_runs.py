"""N60 (canon sections 26.4/29): the CAMPAIGN PLATFORM -- the runner for
preregistered scientific experiments on H1-H4.

Everything the H1 pilot (scripts/h1_pilot_campaign.py) learned, built out
into the campaign frame the research program requires:

- FLEET CLASSES (the instruction section 4): ``uniform`` (the legacy
  3-founder anchor shape the evo evidence uses) and ``designed`` (the
  MISSION-GROUNDED founder set -- each founder's family/stages/rovers
  follow its design mission, not an artificial random draw):
  the chemical heavy-lifter (the fat-hold miner for heavy-g wells),
  the nuclear-thermal ferry (the mid-mass workhorse: an LH2 auxiliary +
  a storable bus, the designed-class precedent of the axis probe),
  the electric-ion pathfinder (the long-range low-mass family). Children
  inherit + mutate through the honest EVO-V1 channel either way.
- THE VKL ARMS (canon section 29): ``ai_runtime`` + ``vkl`` +
  ``inherit_policy`` are first-class config entries (the batch gate
  journal extended to string values); the run record carries the K(g)
  table from ``sim.vkl_log`` and the consultation outcomes from the
  final bot states -- the "actual influence on decisions" measurement,
  not just entry counts.
- THE MANIFEST (the instruction section 6): every run writes its
  reproducibility record (seed, tree, protocol version, fleet class,
  gate config, policy, universe, stride, years, termination reason);
  no wall clock anywhere in the dataset (I-3/I-5 at the package level).
- THE METRIC BATTERY (the instruction section 7): population (alive,
  generations, births, extinctions, death causes, lineages), expansion
  (visited stars, transits/arrivals, inter arrivals, first-birth year),
  production (the chain counters, ISRU/refine/recycle, stage books on
  the fleet), evolution (the engine-family census, the trait spread),
  AI quality (bot errors, the refusal histogram, the learned dead wells,
  the live-cleared bans).

CLI (the campaign shape is pinned by the preregistration, not guessed):
    uv run python scripts/campaign_runs.py --fleet designed \\
        --seeds 6 --seed-base 4200 --years 900 --stride 2000000 \\
        --arm all --arm verified_only --arm all_with_mutation \\
        --out runs/h2c1
writes <out>/metrics.jsonl (one line per run), <out>/summary.json (the
per-arm aggregates + the K(g) table) and prints the paired table.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from batch_runs import _DECIDE_ROUNDS, _GATES

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState

# ISOLATION FIX (night 68, 2026-12-31): the module-level
# ``simmod.WARP_MAX_DECIDE_ROUNDS = 4`` was an import side effect leaking
# the tight decide budget into any importing process (caught by the
# night-68 corpus when the new geo batteries shifted geo7_integration
# into test_n60_campaign's pytest chunk). The set now rides INSIDE
# run_one with a try/finally restore (the batch_runs fix); the import
# is side-effect-free and every run still decides at 4.

STRIDE = 2_000_000
# The gate registry extension: the VKL axis as first-class config (the
# string values ride the same setattr+undo journal as the bool gates).
_GATES["vkl"] = ("vnp_sim.ai", "VKL")
_GATES["ai_runtime"] = ("vnp_sim.ai", "AI_RUNTIME")
_GATES["inherit_policy"] = ("vnp_sim.ai", "INHERIT_POLICY")

CHEM = "chemical"
NTP = "nuclear-thermal"
ION = "electric-ion"

# The mission-grounded founder set (the instruction section 4: the
# diversity follows the DESIGN MISSIONS, never an artificial random
# draw; every field is the honest genome channel the children mutate on).
#
# N71-A RE-SPECIFICATION (PREREG-H1-DESIGNED-DIAGNOSTIC item (g), the
# designed-engineering batch): the N60/N71 probes measured the OLD specs
# physically incoherent at the cradle -- probe-01 (a chemical/chemical
# stack, 2x RS-25 = 4.46 MN vs the 960-t stack's 9.42 MN weight: the
# TWR cannot arrest the fall, and the chemical ue-family books no menu
# row) and probe-02 (the landing ticket 570,739.1 kg vs the 540-t pool
# and the 432-t bus tank) both STRANDED AT SPAWN and died
# stranded_in_orbit by y~7.6; only the ion pathfinder was viable. This
# is a FOUNDER-VIABILITY re-specification under the SHIPPED physics
# (no vnp_sim/ physics, kernel or gate was touched). The honest physics
# that shapes every field below (all MEASURED, seed 4200 at the
# sol-earth anchor g=9.821 m/s2, v_orb=7617 m/s):
#   - the BUS stage (the LAST stage, stage_engines[-1]) flies every
#     surface burn alone (B-2: no cross-feed) -- the Earth landing
#     ticket must fit the BUS TANK ALONE, so the bus share of the tank
#     is ~0.9+ for both inner-system founders;
#   - a CHEMICAL bus can never land a full founder tank at the cradle
#     (ue 4.42 km/s: the ticket needs 1-exp(-dv/ue) >= 0.82 of the
#     stack vs the 0.75 a fuel_frac-1.6 tank holds -- the honest wall,
#     reports/night-71-subagent-notes-N71A.md); the NTP bus closes it
#     (ue 8.72: 595,555.9 kg on the lifter's 940-t stack, 627,828.5 kg
#     on the ferry's 960-t stack), so the heavy-g surface program flies
#     on NERVA quads while the chemical family stays the genome's
#     primary (cruise/ascent-upper) family -- the codebase's own stage
#     geometry (stage_engines[0] is the primary/cruise family; the
#     last stage is the surface bus);
#   - the HOP menu books on the FIRING SET's flow mixture with the
#     deficit rule: the small chemical auxiliary is dropped (its tank
#     cannot cover its ~0.5 flow share) and the NTP bus books the row
#     alone at ue 8.72 -- the chemical ue-family's old "no row books"
#     verdict is gone without touching any physics.
DESIGNED_FOUNDERS = (
    # probe-01, the chemical heavy-lifter: the fat-hold miner (hold_frac
    # 2.0 = the 400-t hold, 3 rovers) for heavy-g wells. The chemical
    # family keys the genome (the children mutate around the RS-25
    # family); the stack geometry is the honest NTP heavy-lift-study
    # shape: a NERVA-quad BUS (engines=4 -> 4 quads = 17.76 MN, TWR 1.93
    # on the 940-t full stack [220 t dry + 720 t fuel], g=9.821) that
    # lands and lifts the heavy stacks, with the chemical stage as the
    # cruise/upper family (its 4 RS-25s, 14.4 t storable + the LOX slot
    # at the catalog O/F). MEASURED at spawn (the n71 probe, seed 4200):
    # can_land=True (ticket 595,555.9 kg vs the 705.6-t bus tank =
    # 0.98 x 720 t), can_hop=True (hop_min 549,250.7 kg vs the 720-t
    # pool), NOT stranded -- the old chem/chem spec was can_land=False
    # landing_kg=None, can_hop=False hop_min_kg=None, stranded=True.
    {"engine": CHEM, "stages": 2, "dry_kg": 220_000.0, "engines": 4,
     "rover_count": 3, "fuel_frac": 1.6, "hold_frac": 2.0,
     "stage_engines": (CHEM, NTP), "stage_fuel_frac": (0.02, 0.98),
     "stage_tank_kinds": ("storable", "storable"),
     "traits": {"boldness": 0.3, "drive": 0.6, "patience": 0.8, "curiosity": 0.3}},
    # probe-02, the nuclear-thermal ferry: the mid-mass workhorse
    # (the designed-class precedent: an LH2 auxiliary + a storable bus).
    # The N60 prescription was MARGIN: pool >= hop_min + target landing
    # reserve and the BUS tank >= the Earth landing ticket alone. The
    # honest fix is the cluster lever + the leaner hull + the full tank
    # + the bus-heavy split: engines=3 -> the bus's 3 NERVA quads =
    # 13.32 MN (TWR 1.41 on the 960-t full stack [240 t dry + 720 t
    # fuel], g=9.821), fuel_frac at the 1.6 cap (720 t), the storable
    # bus tank 98% (705.6 t; the LH2 auxiliary keeps the 14.4-t kick
    # stage + its drift book). MEASURED at spawn (the n71 probe, seed
    # 4200): can_land=True (ticket 627,828.5 kg vs the 705.6-t bus
    # tank -- a 77.8-t margin), can_hop=True (hop_min 574,762.6 kg vs
    # the 720-t pool), NOT stranded -- the old spec was can_land=False
    # (ticket 570,739.1 vs the 540-t pool AND the 108-t LH2 bus tank),
    # can_hop=False (hop_min 566,131 > pool), stranded=True.
    {"engine": NTP, "stages": 2, "dry_kg": 240_000.0, "engines": 3,
     "rover_count": 2, "fuel_frac": 1.6, "hold_frac": 1.0,
     "stage_engines": (NTP, NTP), "stage_fuel_frac": (0.02, 0.98),
     "stage_tank_kinds": ("LH2", "storable"),
     "traits": {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}},
    # probe-03, the electric-ion pathfinder: the long-range low-mass
    # family. UNCHANGED -- the N71 probe measured it VIABLE as
    # specified (can_hop=True at spawn, hop_min 155,342.8 kg on the
    # Ceres row booked by the ion stage alone, departs/hops/lands and
    # survives the window); no field needs touching.
    {"engine": ION, "stages": 2, "dry_kg": 180_000.0, "engines": 2,
     "rover_count": 1, "fuel_frac": 1.0, "hold_frac": 0.8,
     "stage_engines": (ION, NTP), "stage_fuel_frac": (0.4, 0.6),
     "stage_tank_kinds": ("xenon", "storable"),
     "traits": {"boldness": 0.8, "drive": 0.7, "patience": 0.3, "curiosity": 0.8}},
)

_BUILD_EVENTS = (
    "ROVER_DISPATCHED", "DEPOT_LOADED", "ISRU_REFINED", "WRECK_RECOVERED",
    "ROVER_FABRICATED", "SHIP_BUILT", "STAGE_RECYCLED", "SCRAP_RECYCLED",
    "ALLOY_REMELTED", "ORE_REFINED", "MATERIALS_SMELTED", "PART_FABRICATED",
    "RIG_INSTALLED", "ROVER_DEPLOYED",
)


def _q(values: list[float]) -> dict[str, float]:
    """The batch platform's own quartile shape (medians/quartiles over
    RUNS -- the same aggregation semantics as batch_runs.summarize)."""
    import numpy as np

    arr = np.asarray(values, dtype=float)
    q25, q50, q75 = np.percentile(arr, [25.0, 50.0, 75.0])
    return {"q25": float(q25), "median": float(q50), "q75": float(q75)}


def _set_gates(config: dict[str, Any]) -> list[tuple[Any, str, Any]]:
    """The batch journal, extended for STRING values (the policy axis)."""
    import importlib

    undo: list[tuple[Any, str, Any]] = []
    for name, on in config.items():
        if name not in _GATES:
            raise KeyError(f"unknown gate in config: {name}")
        mod_path, attr = _GATES[name]
        mod = importlib.import_module(mod_path)
        undo.append((mod, attr, getattr(mod, attr)))
        setattr(mod, attr, bool(on) if isinstance(on, bool) else on)
    return undo


def _restore_gates(undo: list[tuple[Any, str, Any]]) -> None:
    for mod, attr, value in reversed(undo):
        setattr(mod, attr, value)


def spawn_fleet(sim: SimState, Bot, fleet: str) -> None:
    """The founders. ``uniform``: the legacy anchor shape (spawn_bot_ship,
    the seed genome, the full-tank endowment). ``designed``: the
    mission-grounded founder set -- REAL design-channel genomes (the
    spawn books the stage structures), the same anchor + endowment."""
    if fleet == "uniform":
        for _ in range(3):
            sim.spawn_bot_ship(Bot)
        return
    if fleet != "designed":
        raise KeyError(f"unknown fleet class: {fleet}")
    from vnp_sim.universe.genome import Genome

    anchor = sim.best_planet_of("sol").id
    for i, spec in enumerate(DESIGNED_FOUNDERS):
        genome = Genome(
            engine_name=spec["engine"],
            stages=spec["stages"],
            dry_kg=spec["dry_kg"],
            rover_count=spec["rover_count"],
            fuel_frac=spec["fuel_frac"],
            hold_frac=spec["hold_frac"],
            engines=spec["engines"],
            stage_engines=tuple(spec["stage_engines"]),
            stage_fuel_frac=tuple(spec["stage_fuel_frac"]),
            stage_tank_kinds=tuple(spec["stage_tank_kinds"]),
            traits=dict(spec["traits"]),
        )
        sim.spawn_ship(f"probe-{i + 1:02d}", "sol", anchor, is_bot=True,
                       bot_class=Bot, genome=genome)


def run_one(seed: int, years: float, config: dict[str, Any],
            fleet: str = "uniform", stride: int = STRIDE) -> dict[str, Any]:
    """One campaign run: the batch_runs loop + the VKL/production/expansion
    collectors. The record is JSON-safe and carries its own manifest."""
    undo = _set_gates(config)
    # the tight decide budget for THIS run only (the isolation fix)
    saved_rounds = simmod.WARP_MAX_DECIDE_ROUNDS
    simmod.WARP_MAX_DECIDE_ROUNDS = _DECIDE_ROUNDS
    try:
        Bot = load_bot_class()
        sim = SimState.create(seed=int(seed))
        spawn_fleet(sim, Bot, fleet)
        counters: collections.Counter = collections.Counter()
        death_causes: collections.Counter[str] = collections.Counter()
        fails: collections.Counter[str] = collections.Counter()
        builds: collections.Counter[str] = collections.Counter()
        first_birth_year = None
        strides = 0
        ticks = 0
        terminated = "year_cap"
        while sim.years < years:
            sim.step(ticks=stride)
            strides += 1
            ticks += stride
            for ev in sim.drain_events():
                kind = ev.get("event")
                if kind == "BOT_ERROR":
                    counters["bot_errors"] += 1
                elif kind == "SHIP_DEPARTED":
                    counters["transits"] += 1
                elif kind == "SHIP_ARRIVED":
                    counters["arrivals"] += 1
                    if ev.get("interstellar"):
                        counters["inter_arrivals"] += 1
                elif kind == "SHIP_LANDED":
                    counters["landings"] += 1
                elif kind == "SHIP_LOST":
                    counters["deaths"] += 1
                    death_causes[str(ev.get("cause", "?"))] += 1
                elif kind == "ENGINE_REFIT":
                    counters["refits"] += 1
                elif kind == "ACTION_FAILED":
                    fails[str(ev.get("reason", "?"))] += 1
                elif kind == "UNIT_DEATH":
                    death_causes["unit:" + str(ev.get("cause", "?"))] += 1
                elif kind == "SHIP_BUILT":
                    builds["SHIP_BUILT"] += 1
                    if first_birth_year is None:
                        first_birth_year = round(sim.years, 1)
                elif kind in _BUILD_EVENTS:
                    builds[kind] += 1
        alive = list(sim.ships.values())
        extinct = len(alive) == 0
        if extinct:
            terminated = "extinct"
        visited: set[str] = set()
        fleet_dry = fleet_fuel = fleet_hold = 0.0
        fams: collections.Counter = collections.Counter()
        stage_books = 0
        for s in alive:
            visited.update(s.visited_stars)
            fleet_dry += s.dry_kg
            fleet_fuel += s.fuel_kg
            fleet_hold += s.hold_kg
            fams[tuple(s.stage_families) if s.stage_families else (s.engine_name,)] += 1
            stage_books += 1 if getattr(s, "stage_structs", None) else 0
        # the VKL block: K(g) from the log + the consultation outcomes
        vkl_log = list(getattr(sim, "vkl_log", ()) or ())
        kg_table = []
        by_policy: collections.Counter = collections.Counter()
        for ev in vkl_log:
            by_policy[ev.get("policy", "?")] += 1
            comp = ev.get("composition") or {}
            kg_table.append({
                "gen": ev.get("gen"),
                "verified": comp.get("verified", 0),
                "refuted": comp.get("refuted", 0),
                "observed": comp.get("observed", 0),
                "unverified": comp.get("unverified", 0),
            })
        consult = {}
        dead_wells_learned = 0
        for s in alive:
            bot = s.bot
            if bot is None:
                continue
            c = getattr(bot, "vkl_consulted", None)
            if c:
                consult[s.id] = c
            dead_wells_learned += len(getattr(bot, "dead_wells", ()) or ())
        lineages = len({b.get("parent") or b_id
                        for b_id, b in (getattr(sim, "births", {}) or {}).items()})
        record = {
            "manifest": {
                "seed": int(seed),
                "fleet": fleet,
                "config": dict(sorted((str(k), str(v)) for k, v in config.items())),
                "inherit_policy": str(config.get("inherit_policy", "-")),
                "arm": (str(config["inherit_policy"]) if "inherit_policy" in config
                        else ("baseline" if not config.get("vkl") else "vkl_on")),
                "years_target": float(years),
                "stride": int(stride),
                "universe": "legacy" if os.environ.get("VON_SOLAR_LEGACY") == "1" else "real",
                "protocol": 4,
                "terminated": terminated,
            },
            "years_done": round(float(sim.years), 2),
            "ships_alive": len(alive),
            "extinct_before_threshold": extinct,
            "deaths": int(counters.get("deaths", 0)),
            "death_causes": dict(sorted(death_causes.items())),
            "births": int(builds.get("SHIP_BUILT", 0)),
            "first_birth_year": first_birth_year,
            "transits": int(counters.get("transits", 0)),
            "arrivals": int(counters.get("arrivals", 0)),
            "inter_arrivals": int(counters.get("inter_arrivals", 0)),
            "landings": int(counters.get("landings", 0)),
            "refits": int(counters.get("refits", 0)),
            "bot_errors": int(counters.get("bot_errors", 0)),
            "builds": dict(sorted(builds.items())),
            "fails": dict(sorted(fails.items())),
            "production": {
                "isru_refined": int(builds.get("ISRU_REFINED", 0)),
                "depot_loaded": int(builds.get("DEPOT_LOADED", 0)),
                "stage_recycled": int(builds.get("STAGE_RECYCLED", 0)),
                "scrap_recycled": int(builds.get("SCRAP_RECYCLED", 0)),
                "alloy_remelted": int(builds.get("ALLOY_REMELTED", 0)),
                "parts_fabricated": int(builds.get("PART_FABRICATED", 0)),
                "rover_deployed": int(builds.get("ROVER_DEPLOYED", 0)),
                "stage_books_on_fleet": stage_books,
            },
            "evolution": {
                "engine_families": {">".join(k): v for k, v in sorted(fams.items())},
                "lineages": lineages,
                "stars_visited": len(visited),
            },
            "fleet_kg": {"dry": round(fleet_dry, 1), "fuel": round(fleet_fuel, 1),
                         "hold": round(fleet_hold, 1)},
            "vkl": {
                "inherit_events": len(vkl_log),
                "by_policy": dict(sorted(by_policy.items())),
                "kg_table": kg_table,
                "consultations": consult,
                "dead_wells_learned": dead_wells_learned,
            },
            "runtime": {"strides": strides, "ticks": ticks},
        }
        return record
    finally:
        simmod.WARP_MAX_DECIDE_ROUNDS = saved_rounds
        _restore_gates(undo)


def campaign_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-arm aggregates: the batch quartiles + the campaign's own K(g)/
    influence/expansion tables (distributions over runs, extinction
    honest -- never averaged away)."""
    import numpy as np

    arms: collections.defaultdict[str, list[dict]] = collections.defaultdict(list)
    for r in records:
        arms[r["manifest"]["arm"]].append(r)
    out: dict[str, Any] = {"n_runs": len(records), "arms": {}}
    for arm, rs in sorted(arms.items()):
        births = [float(r["births"]) for r in rs]
        alive = [float(r["ships_alive"]) for r in rs]
        firsts = [r["first_birth_year"] for r in rs if r["first_birth_year"] is not None]
        extinct = [r for r in rs if r["extinct_before_threshold"]]
        # K(g): the mean composition per generation index across runs
        kg: collections.defaultdict[int, list[dict]] = collections.defaultdict(list)
        for r in rs:
            for row in r["vkl"]["kg_table"]:
                kg[row["gen"]].append(row)
        kg_table = [
            {"gen": g,
             "verified": float(np.mean([x["verified"] for x in rows])),
             "refuted": float(np.mean([x["refuted"] for x in rows])),
             "observed": float(np.mean([x["observed"] for x in rows])),
             "unverified": float(np.mean([x["unverified"] for x in rows])),
             "n": len(rows)}
            for g, rows in sorted(kg.items())
        ]
        out["arms"][arm] = {
            "n": len(rs),
            "ships_alive_quartiles": _q(alive),
            "births_quartiles": _q(births),
            "extinct_runs": len(extinct),
            "extinct_seeds": sorted(r["manifest"]["seed"] for r in extinct),
            "first_birth_year_quartiles": _q([float(x) for x in firsts]) if firsts else None,
            "no_birth_runs": sum(1 for r in rs if r["births"] == 0),
            "bot_errors_total": sum(r["bot_errors"] for r in rs),
            "inter_arrivals_total": sum(r["inter_arrivals"] for r in rs),
            "deaths_total": sum(r["deaths"] for r in rs),
            "death_causes_total": dict(sorted(collections.Counter({
                c: sum(r["death_causes"].get(c, 0) for r in rs)
                for c in {k for r in rs for k in r["death_causes"]}
            }).items())),
            "kg_table": kg_table,
            "consultations_total": sum(
                c for r in rs
                for cs in r["vkl"]["consultations"].values()
                for c in cs.values()
            ),
            "dead_wells_learned_total": sum(r["vkl"]["dead_wells_learned"] for r in rs),
        }
    # the paired per-seed table across arms
    seeds = sorted({r["manifest"]["seed"] for r in records})
    paired = []
    for seed in seeds:
        row = {"seed": seed}
        for r in records:
            if r["manifest"]["seed"] == seed:
                row[r["manifest"]["arm"]] = {
                    "alive": r["ships_alive"], "births": r["births"],
                    "first_birth": r["first_birth_year"],
                    "extinct": r["extinct_before_threshold"],
                    "deaths": r["deaths"],
                }
        paired.append(row)
    out["paired"] = paired
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fleet", choices=("uniform", "designed"), default="designed")
    ap.add_argument("--seed-base", type=int, default=4200)
    ap.add_argument("--seeds", type=int, default=6)
    ap.add_argument("--years", type=float, default=900.0)
    ap.add_argument("--stride", type=int, default=STRIDE)
    ap.add_argument("--arm", action="append", default=[],
                    help="inherit policy arm: all | verified_only | "
                         "all_with_mutation | baseline (VKL off)")
    ap.add_argument("--prod-chain", type=int, default=1)
    ap.add_argument("--out", default="runs/h2c1")
    args = ap.parse_args()

    arms = args.arm or ["all", "verified_only", "all_with_mutation"]
    seeds = [args.seed_base + i for i in range(max(1, args.seeds))]
    records = []
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # INCREMENTAL collection (the multi-shift discipline, canon 26.5):
    # every completed run is appended immediately -- an interrupted
    # collection resumes without losing finished runs; the grid completion
    # is checkable against the (arm x seed) manifest.
    with (out / "metrics.jsonl").open("a", encoding="utf-8") as fh:
        for arm in arms:
            for seed in seeds:
                if arm == "baseline":
                    config = {"ai_runtime": True, "vkl": False,
                              "prod_chain": bool(args.prod_chain)}
                else:
                    config = {"ai_runtime": True, "vkl": True,
                              "inherit_policy": arm,
                              "prod_chain": bool(args.prod_chain)}
                rec = run_one(seed, args.years, config, fleet=args.fleet,
                              stride=args.stride)
                records.append(rec)
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
                fh.flush()
                print(f"arm={arm} seed={seed}: alive={rec['ships_alive']} "
                      f"births={rec['births']} first={rec['first_birth_year']} "
                      f"errors={rec['bot_errors']} "
                      f"extinct={rec['extinct_before_threshold']}",
                      flush=True)
    summary = campaign_summary(records)
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({a: {k: v for k, v in s.items() if k != "kg_table"}
                      for a, s in summary["arms"].items()}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
