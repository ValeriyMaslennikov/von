#!/usr/bin/env python3
"""N41-S2: does a DESIGNED fleet engage the prod_chain axis? (the registered
EXP-H1-PILOT open question).

The H1 pilot (reports/EXP-H1-PILOT.md) ran the SAME axis (prod_chain=0 vs 1)
on the legacy-genome UNIFORM RULE-bot fleet and found it INERT for that
class: uniform ships carry no stage books, so the spent-stage cycle never
fires, no scrap is ever booked and recycle_scrap stays unreachable -- the
fleet builds through refine -> working mass and every recorded metric is
byte-identical across the arms. The registered open question: would a
DESIGNED fleet (a real design-channel genome: per-stage families, fuel
shares, tank substances, rover complement) engage the chain so the axis
differentiates?

This is a PLATFORM DIAGNOSTIC, not a hypothesis test: one seed, a short
horizon, three byte-comparable arms. NO H1 verdicts are allowed from it.

Arms (the same A/B/C pattern as scripts/h1_axis_probe.py, the uniform
twin of this probe):

  A) the gate off before create (the pre-PHASE-7 legacy default);
  B) the batch platform's own in-process flip (batch_runs._set_gates /
     _restore_gates + the template's outer setattr, undone after);
  C) a fresh process with VON_PROD_CHAIN=1 in the environment (the
     intended CLI path; this script re-executes itself as the child).

Fleet: FLEET designed probes at the Sol anchor -- a REAL design-channel
genome, the helper of tests/test_rover_kind_seam.py verbatim (2-stage NTP
stack, per-stage families / fuel shares / tank substances LH2+storable,
rover complement, traits). is_stage_designed -> the spawn books the stage
structures (stage_structs / stage_families), so the observation carries
stage_books -- exactly the slice-8 information boundary the uniform pilot
sat on the wrong side of.

Every record carries the pilot's byte-comparable counters PLUS the
CHAIN-ENGAGEMENT block the uniform pilot could not move: stage books on
the fleet, STAGE_RECYCLED / JETTISONED / DETACHED / REATTACHED counts and
the recycled mass, the chain service proofs (refine / smelt / fabricate /
recycle / rover), the recycling / electronics / rover process gates, the
alloy_scrap partitions booked on the fleet, and the ROVER_FABRICATED
chain proof stamps.

Run: uv run python scripts/h1_axis_probe_designed.py [years]
"""

from __future__ import annotations

import collections
import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

# The pilot comparability anchor, BEFORE any vnp_sim import: the H1 pilot
# campaign ran VON_SOLAR_LEGACY=1 (the pre-N24 legacy universe). setdefault
# puts every arm -- and the arm-C subprocess -- on the same universe
# whatever the caller exported.
os.environ.setdefault("VON_SOLAR_LEGACY", "1")
# Arm A must be the pre-PHASE-7 LEGACY default whatever the shell exported:
# the only legitimate VON_PROD_CHAIN in this probe is arm C's subprocess, so
# the PARENT scrubs a stray value before its first vnp_sim import -- the
# child (arm C) must KEEP the inherited gate instead.
if "--child" not in sys.argv:
    os.environ.pop("VON_PROD_CHAIN", None)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from batch_runs import _restore_gates, _set_gates

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.genome import fleet_milestones, tech_level
from vnp_sim.universe.sim import SimState

# The same tight per-stride work budget the platform uses (batch_runs sets
# the identical knob at its own import; repeated so the probe stays
# self-contained whatever the import order).
simmod.WARP_MAX_DECIDE_ROUNDS = 4

SEED = 2026
YEARS = 300.0
STRIDE = 2_000_000  # the batch platform's own stride (~3.8 sim-years)
FLEET = 3  # the same fleet shape the campaign and the evo evidence use

NTP = "nuclear-thermal"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

# The platform's own build-event tuple, kept verbatim for byte-comparability
# with the pilot records (ROVER_DISPATCHED is the pilot's own always-0 key;
# the rover line's real event, ROVER_DEPLOYED, is counted in the chain
# block below).
_BUILD_EVENTS = (
    "ROVER_DISPATCHED", "DEPOT_LOADED", "ISRU_REFINED",
    "WRECK_RECOVERED", "ROVER_FABRICATED", "SHIP_BUILT",
)


def designed_genome():
    """A REAL design-channel genome (tests/test_rover_kind_seam.py
    ``_designed_ship``, verbatim): a 2-stage nuclear-thermal stack with
    per-stage fuel shares (0.2 / 0.8) and per-stage tank SUBSTANCES (an
    LH2 auxiliary + a storable bus), a 2-rover complement and the neutral
    trait block. ``is_stage_designed`` is True, so the spawn books the
    stage structures -- the designed class the pilot asked for."""
    from vnp_sim.universe.genome import Genome

    return Genome(
        engine_name=NTP,
        stages=2,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=3.0,
        hold_frac=1.0,
        engines=2,
        stage_engines=(NTP, NTP),
        stage_fuel_frac=(0.2, 0.8),
        stage_tank_kinds=("LH2", "storable"),
        traits=dict(TRAITS),
    )


def run_designed(seed: int, years: float, config: dict[str, bool],
                 expect_gate: bool | None = None,
                 log=print) -> dict[str, Any]:
    """One designed-fleet run: batch_runs.run_one's loop, counters and
    record shape (same stride, same event vocabulary, no wall clock in the
    dataset) + the chain-engagement block. The gates go through the
    platform's own _set_gates/_restore_gates -- flipped BEFORE the
    SimState.create, undo-restored after."""
    undo = _set_gates(config)
    try:
        prod = importlib.import_module("vnp_sim.engineering.production")
        if expect_gate is not None:
            assert bool(prod.PROD_CHAIN) == bool(expect_gate), (
                f"gate mismatch at run start: PROD_CHAIN={prod.PROD_CHAIN}"
            )
        Bot = load_bot_class()
        sim = SimState.create(seed=int(seed))
        anchor = sim.best_planet_of("sol").id
        genome = designed_genome()
        for i in range(FLEET):
            sim.spawn_ship(f"probe-{i + 1:02d}", "sol", anchor,
                           is_bot=True, bot_class=Bot, genome=genome)
        sim.drain_events()
        # Scene guard (the honest diagnostic note, identical in every arm):
        # the designed genome really booked a stack; the bus-first birth
        # fill spends the whole 675 t endowment on the storable bus tank,
        # so the LH2 auxiliary starts EMPTY -- its book is spent at spawn
        # and the honest pilot cycle has something to recycle immediately.
        ship0 = sim.ships["probe-01"]
        assert ship0.stage_families and ship0.stage_structs, (
            "scene guard: the designed genome booked no stack"
        )
        books = ship0.stage_structs
        log("  designed stack: "
            f"families={tuple(ship0.stage_families)} "
            f"kinds={[st.propellant_kind for st in books]} "
            f"dry_kg={[round(st.dry_kg, 1) for st in books]} "
            f"fuel_kg={[round(ship0.stage_fuel_kg(j), 1) for j in range(len(books))]}"
            )

        counters: dict[str, int] = collections.Counter()
        death_causes: collections.Counter[str] = collections.Counter()
        fails: collections.Counter[str] = collections.Counter()
        bot_errors: collections.Counter[str] = collections.Counter()
        builds: collections.Counter[str] = collections.Counter()
        chain: dict[str, Any] = {
            "stages_recycled": 0, "stage_recycled_kg": 0.0,
            "stages_jettisoned": 0, "stages_detached": 0, "stages_reattached": 0,
            "rover_deployed": 0, "rover_fab_recorded": 0,
            "ore_refined": 0, "materials_smelted": 0, "parts_fabricated": 0,
            "rigs_installed": 0, "scrap_recycled": 0, "alloy_remelted": 0,
            "first_recycle_year": None,
        }
        strides = 0
        ticks = 0
        t0 = time.time()
        while sim.years < years:
            sim.step(ticks=STRIDE)
            strides += 1
            ticks += STRIDE
            for ev in sim.drain_events():
                kind = ev.get("event")
                if kind == "BOT_ERROR":
                    bot_errors[str(ev.get("error", "?")).split(":")[0]] += 1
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
                elif kind in ("UNIT_DEATH", "ROVER_DEATH", "UNIT_DIED"):
                    death_causes[str(ev.get("cause", "?"))] += 1
                elif kind in _BUILD_EVENTS:
                    builds[kind] += 1
                    if kind == "ROVER_FABRICATED" and ev.get("recorded"):
                        chain["rover_fab_recorded"] += 1
                elif kind == "ROVER_DEPLOYED":
                    chain["rover_deployed"] += 1
                elif kind == "STAGE_RECYCLED":
                    chain["stages_recycled"] += 1
                    chain["stage_recycled_kg"] += float(ev.get("recycled_kg", 0.0))
                    if chain["first_recycle_year"] is None:
                        chain["first_recycle_year"] = round(sim.years, 2)
                elif kind == "STAGE_JETTISONED":
                    chain["stages_jettisoned"] += 1
                elif kind == "STAGE_DETACHED":
                    chain["stages_detached"] += 1
                elif kind == "STAGE_REATTACHED":
                    chain["stages_reattached"] += 1
                elif kind == "SCRAP_RECYCLED":
                    chain["scrap_recycled"] += 1
                elif kind == "ALLOY_REMELTED":
                    chain["alloy_remelted"] += 1
                elif kind == "ORE_REFINED":
                    chain["ore_refined"] += 1
                elif kind == "MATERIALS_SMELTED":
                    chain["materials_smelted"] += 1
                elif kind == "PART_FABRICATED":
                    chain["parts_fabricated"] += 1
                elif kind == "RIG_INSTALLED":
                    chain["rigs_installed"] += 1
            if strides % 10 == 0:
                log(f"  stride {strides}: y={sim.years:.1f} ships={len(sim.ships)} "
                    f"recycled={chain['stages_recycled']} wall={time.time() - t0:.0f}s")
        wall = time.time() - t0
        log(f"  done: y={sim.years:.1f} strides={strides} wall={wall:.0f}s "
            f"({years / max(wall, 1e-9):.2f} sim-years/s)")

        # ---- the final-state aggregation (the chain-engagement reads) ----
        alive = list(sim.ships.values())
        extinct = len(alive) == 0
        visited: set[str] = set()
        fleet_dry = fleet_fuel = fleet_hold = 0.0
        books_ships = 0
        attached_total = 0
        stocks_ships = 0
        part = {"ore": 0.0, "feedstock": 0.0, "scrap": 0.0,
                "alloy_scrap": 0.0, "materials": 0.0, "spares": 0.0}
        alloy_by_mat: collections.Counter[str] = collections.Counter()
        for s in alive:
            visited.update(s.visited_stars)
            fleet_dry += s.dry_kg
            fleet_fuel += s.fuel_kg
            fleet_hold += s.hold_kg
            if getattr(s, "stage_structs", ()):
                books_ships += 1
                attached_total += int(getattr(s, "attached_stages", 0) or 0)
            stocks = getattr(s, "chain_stocks", None) or {}
            if stocks:
                stocks_ships += 1
                for key in ("ore", "feedstock", "scrap"):
                    part[key] += float(stocks.get(key, 0.0) or 0.0)
                # the typed tables: {name: kg} dicts, summed per key
                for table in ("alloy_scrap", "materials", "spares"):
                    tbl = stocks.get(table) or {}
                    for name, kg in tbl.items():
                        if table == "alloy_scrap":
                            alloy_by_mat[name] += float(kg)
                        part[table] += float(kg)
        rep = sim.evolution_report()
        visited_m, generations = fleet_milestones(sim)
        record: dict[str, Any] = {
            "seed": int(seed),
            "config": dict(sorted(config.items())),
            "years_target": float(years),
            "years_done": float(sim.years),
            "ships_alive": len(alive),
            "extinct_before_threshold": extinct,
            "deaths": int(counters.get("deaths", 0)),
            "death_causes": dict(sorted(death_causes.items())),
            "transits": int(counters.get("transits", 0)),
            "arrivals": int(counters.get("arrivals", 0)),
            "inter_arrivals": int(counters.get("inter_arrivals", 0)),
            "landings": int(counters.get("landings", 0)),
            "refits": int(counters.get("refits", 0)),
            "builds": dict(sorted(builds.items())),
            "fails": dict(sorted(fails.items())),
            "bot_errors": dict(sorted(bot_errors.items())),
            "tech_experiments": int(getattr(sim, "tech_experiments", 0)),
            "tech_level": int(tech_level(sim)),
            "engine_maturity": dict(sorted(
                getattr(sim, "engine_maturity", {}).items())),
            "engine_service_record": dict(sorted(
                getattr(sim, "engine_service_record", {}).items())),
            "milestones": {"stars": len(visited_m), "generations": generations},
            "fleet_kg": {
                "dry": round(fleet_dry, 1),
                "fuel": round(fleet_fuel, 1),
                "hold": round(fleet_hold, 1),
            },
            "evolution": {
                "generations": rep.get("generations"),
                "engines": rep.get("engines"),
                "fitness_best": (rep.get("ai") or {}).get("fitness_best"),
                "fitness_avg": (rep.get("ai") or {}).get("fitness_avg"),
            },
            "runtime": {"strides": strides, "ticks": ticks},
            "chain": {
                "stage_books_ships": books_ships,
                "stages_attached_total": attached_total,
                "stages_recycled": chain["stages_recycled"],
                "stage_recycled_kg": round(chain["stage_recycled_kg"], 1),
                "first_recycle_year": chain["first_recycle_year"],
                "stages_jettisoned": chain["stages_jettisoned"],
                "stages_detached": chain["stages_detached"],
                "stages_reattached": chain["stages_reattached"],
                "rover_deployed": chain["rover_deployed"],
                "rover_fab_recorded": chain["rover_fab_recorded"],
                "ore_refined": chain["ore_refined"],
                "materials_smelted": chain["materials_smelted"],
                "parts_fabricated": chain["parts_fabricated"],
                "rigs_installed": chain["rigs_installed"],
                "scrap_recycled": chain["scrap_recycled"],
                "alloy_remelted": chain["alloy_remelted"],
                "service_record": dict(sorted(
                    getattr(sim, "chain_service_record", {}) or {}.items())),
                "chain_stocks_ships": stocks_ships,
                "partitions_kg": {k: round(v, 1)
                                  for k, v in sorted(part.items())},
                "alloy_scrap_by_material": {m: round(kg, 1) for m, kg
                                            in sorted(alloy_by_mat.items())},
            },
        }
        return record
    finally:
        _restore_gates(undo)


def _process_gates(rec: dict[str, Any]) -> dict[str, Any]:
    """The three DISCOVERABLE process gates, read through the kernel's own
    predicates (one source: the fleet's chain_service_record)."""
    from vnp_sim.engineering import production as prod

    service = rec["chain"]["service_record"]
    return {
        "recycling": prod.recycling_proven(service),
        "electronics": prod.electronics_proven(service),
        "rover": prod.rover_process_proven(service),
    }


def canon(rec: dict[str, Any]) -> str:
    """Byte-comparable record text: the config dict is the ONLY legitimate
    difference between the arms."""
    r = dict(rec)
    r.pop("config", None)
    return json.dumps(r, sort_keys=True, separators=(",", ":"))


def canon_diff(rec_x: dict[str, Any], rec_y: dict[str, Any],
               prefix: str = "") -> list[str]:
    """The leaf paths whose values differ between two records (the honest
    WHERE of an A != B verdict -- the report names the keys, not just the
    inequality)."""
    out: list[str] = []
    keys = sorted(set(rec_x) | set(rec_y))
    for k in keys:
        path = f"{prefix}.{k}" if prefix else str(k)
        vx, vy = rec_x.get(k), rec_y.get(k)
        if isinstance(vx, dict) and isinstance(vy, dict):
            out.extend(canon_diff(vx, vy, path))
        elif vx != vy:
            out.append(f"{path}: {vx!r} != {vy!r}")
    return out


def _chain_line(name: str, rec: dict[str, Any]) -> str:
    c = rec["chain"]
    return (f"{name}: books={c['stage_books_ships']} "
            f"recycled={c['stages_recycled']} kg={c['stage_recycled_kg']} "
            f"first_y={c['first_recycle_year']} "
            f"service={c['service_record']} "
            f"stocks_ships={c['chain_stocks_ships']} "
            f"alloy={c['partitions_kg']['alloy_scrap']} "
            f"scrap={c['partitions_kg']['scrap']} "
            f"rover_deployed={c['rover_deployed']} "
            f"rover_fab_recorded={c['rover_fab_recorded']}")


def child_main(years: float) -> int:
    """Arm C's fresh process: the env gate is ON from the import, the record
    goes to stdout (progress to stderr) for the parent to parse."""
    log = lambda msg: print(msg, file=sys.stderr, flush=True)  # noqa: E731
    rec = run_designed(SEED, years, {}, expect_gate=True, log=log)
    print(json.dumps(rec, sort_keys=True, separators=(",", ":")))
    return 0


def main(argv: list[str]) -> int:
    years = float(argv[0]) if argv else YEARS

    print(f"H1-AXIS-DESIGNED probe: seed={SEED} years={years} "
          f"stride={STRIDE} fleet={FLEET} designed probes", flush=True)

    # A) the gate off before create (the pre-PHASE-7 legacy default)
    print("arm A (gate off):", flush=True)
    t0 = time.time()
    rec_a = run_designed(SEED, years, {}, expect_gate=False)
    wall_a = time.time() - t0

    # B) the platform's own in-process flip (outer setattr like the uniform
    #    probe + batch_runs._set_gates inside the runner; undo-restored)
    print("arm B (in-process flip on):", flush=True)
    prod = importlib.import_module("vnp_sim.engineering.production")
    before = prod.PROD_CHAIN
    prod.PROD_CHAIN = True
    try:
        t0 = time.time()
        rec_b = run_designed(SEED, years, {"prod_chain": True},
                             expect_gate=True)
        wall_b = time.time() - t0
    finally:
        prod.PROD_CHAIN = before
    assert prod.PROD_CHAIN == before, "gate flip leaked"

    # C) a fresh process with the env gate (the intended CLI path)
    print("arm C (fresh env VON_PROD_CHAIN=1):", flush=True)
    env = dict(os.environ)
    env["VON_PROD_CHAIN"] = "1"
    t0 = time.time()
    out = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--child", str(years)],
        env=env, capture_output=True, text=True, cwd=str(Path(__file__).resolve().parents[1]),
    )
    wall_c = time.time() - t0
    if out.returncode != 0:
        print(out.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f"arm C child failed: rc={out.returncode}")
    rec_c = json.loads(out.stdout.strip().splitlines()[-1])

    a, b, c = canon(rec_a), canon(rec_b), canon(rec_c)
    print("\n=== records (canon, config dropped) ===", flush=True)
    print("A (gate off)           :", a[:96], flush=True)
    print("B (in-process flip on) :", b[:96], flush=True)
    print("C (fresh env VON_..=1) :", c[:96], flush=True)
    print("\nflip reaches runtime (B == C)        :", b == c, flush=True)
    print("axis differentiates here (A != B)     :", a != b, flush=True)
    print("axis differentiates via env (A != C)  :", a != c, flush=True)
    if a != b:
        print("the A-vs-B differing leaves:", flush=True)
        ra = {k: v for k, v in rec_a.items() if k != "config"}
        rb = {k: v for k, v in rec_b.items() if k != "config"}
        for line in canon_diff(ra, rb):
            print("  ", line, flush=True)
    if b != c:
        print("the B-vs-C differing leaves:", flush=True)
        rb = {k: v for k, v in rec_b.items() if k != "config"}
        rc = {k: v for k, v in rec_c.items() if k != "config"}
        for line in canon_diff(rb, rc):
            print("  ", line, flush=True)

    print("\n=== byte-comparable counters ===", flush=True)
    for name, rec in (("A", rec_a), ("B", rec_b), ("C", rec_c)):
        print(f"{name}: alive={rec['ships_alive']} gens="
              f"{rec['milestones']['generations']} stars={rec['milestones']['stars']} "
              f"builds={sum(rec['builds'].values())} "
              f"SHIP_BUILT={rec['builds'].get('SHIP_BUILT', 0)} "
              f"deaths={rec['deaths']} bot_errors={sum(rec['bot_errors'].values())} "
              f"years={rec['years_done']:.1f} strides={rec['runtime']['strides']}",
              flush=True)
        print(f"   builds={rec['builds']}", flush=True)
        print(f"   fails={rec['fails']}", flush=True)
        print(f"   death_causes={rec['death_causes']}", flush=True)
        print(f"   tech_exp={rec['tech_experiments']} tech={rec['tech_level']} "
              f"fleet_kg={rec['fleet_kg']}", flush=True)

    # The evidence dump for the report (ephemeral /tmp: the runs/ tree stays
    # out of the repo, the key numbers go inline into the report like the
    # pilot did).
    dump = Path("/tmp/h1_axis_designed_records.json")
    dump.write_text(json.dumps(
        {"seed": SEED, "years": years, "stride": STRIDE, "fleet": FLEET,
         "A": rec_a, "B": rec_b, "C": rec_c},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nrecords dumped -> {dump}", flush=True)

    print("\n=== chain engagement per arm ===", flush=True)
    for name, rec in (("A", rec_a), ("B", rec_b), ("C", rec_c)):
        print(_chain_line(name, rec), flush=True)
    print("process gates (recycling/electronics/rover) A:",
          _process_gates(rec_a), flush=True)
    print("process gates (recycling/electronics/rover) B:",
          _process_gates(rec_b), flush=True)
    print("process gates (recycling/electronics/rover) C:",
          _process_gates(rec_c), flush=True)

    print(f"\nwall: A={wall_a:.0f}s B={wall_b:.0f}s C={wall_c:.0f}s "
          f"(~{years / max(wall_a, 1e-9):.2f} / "
          f"{years / max(wall_b, 1e-9):.2f} / "
          f"{years / max(wall_c, 1e-9):.2f} sim-years/s per arm)", flush=True)
    print("PROBE COMPLETE", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        raise SystemExit(child_main(float(sys.argv[2]) if len(sys.argv) > 2 else YEARS))
    raise SystemExit(main(sys.argv[1:]))
