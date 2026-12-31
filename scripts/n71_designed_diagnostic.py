"""N71-B (the designed-engineering batch, PREREG-H1-DESIGNED-DIAGNOSTIC.md
"Consequences" list + the night-70 journal's continuation point): the
designed-fleet VIABILITY DIAGNOSTIC instrument -- the campaign-readiness
gate the preregistration requires to be RE-MEASURED after the founder
re-specification (the parallel N71-A worktree re-specifies the founders in
scripts/campaign_runs.py DESIGNED_FOUNDERS; this instrument reads those
specs DYNAMICALLY at run time -- it never carries its own copy, so it works
for ANY founder specification that lands on the tree).

The prereg's measured verdict (tree f995b16): the designed fleet is NOT
fit for campaigns AS SPECIFIED -- 2 of 3 founders strand at the cradle and
die ``stranded_in_orbit`` by y ~ 7.6. The registered consequence: a
designed engineering batch must re-specify the founders under the physics,
then RE-MEASURE the viability before any designed campaign is allowed.
This instrument IS that re-measurement machine: per founder and per seed
it publishes, honestly and without rescue,

- (a) the SPAWN-TRUTH table: dry/fuel/hold, the stage families, the
  per-tank KINED fills read from the ship's own ``stage_structs`` (the
  B-2 live books -- bus-first fill policy at spawn);
- (b) the CRADLE VERDICT: the fleet's own gates, ``sim._orbit_strand_state``
  (vnp_sim/universe/fleet.py ~line 2039) called for every founder at
  spawn: can_land / landing_kg / can_hop / hop_min_kg / can_refine /
  can_skim / stranded (can_skim rides because ``stranded`` aggregates it);
- (c) the GENOME-CHANNEL LEGALITY table: the founder spec checked against
  the Genome module's own declared bands (fuel_frac in 0.35..1.6,
  hold_frac in 0.35..2.0, engines in 1..30, the designed-channel
  invariants stage_engines[0] == engine_name and
  len(stage_engines) == len(stage_fuel_frac) == stages, and every
  declared tank kind legal for its stage family -- family_legal_kinds).
  The table is the re-specified founder's admission check: a spec the
  genome channel would not accept is flagged row by row;
- (d) the LIVE-WINDOW CENSUS over ``--years``: deaths by cause (the
  stranded_in_orbit vigil included), landings, departures (the hop verb,
  SHIP_DEPARTED) / arrivals / interstellar arrivals, bot errors, stranded
  episodes (SHIP_STRANDED), births / SHIP_BUILT with the first-birth year,
  and the build counters -- the campaign platform's own run_one census
  shape, extended with the strand episodes and the per-founder death
  attribution of the N71 probe;
- (e) the VERDICT record: ``<out>/diagnostic.json`` with every number
  above plus the fleet-level ``fit_for_campaign`` flag -- true ONLY if
  every founder is NOT stranded at spawn AND zero stranded_in_orbit
  deaths over all windows AND zero bot errors AND (>= 1 landing AND
  >= 1 departure) per seed AND every founder is genome-channel-legal.

REUSE, not fork (the instruction section 27 discipline): the instrument
imports the campaign platform's own machinery -- ``campaign_runs.spawn_fleet``
(the one founder-spawn source), ``campaign_runs._set_gates/_restore_gates``
(the batch gate journal), ``campaign_runs._BUILD_EVENTS`` / ``STRIDE`` and
the ``WARP_MAX_DECIDE_ROUNDS`` isolation fix -- and its census loop keeps
run_one's event-loop shape (same stride, same dispatch, same counter
semantics; the n71_designed_probe pattern for the per-founder verdicts).
The uniform fleet (``--fleet uniform``, the legacy 3-founder
``spawn_bot_ship`` anchor) is the instrument's CALIBRATION arm: its
viability is established by the long runs of nights 57/58, so a healthy
instrument must report the uniform founders fit (not stranded) at spawn.
The uniform founders carry no design-channel spec -- their legality block
records the channel honestly as not applicable, and their measured
genome scalars ride the spawn truth.

Determinism (I-3/I-5, instruction section 33): no wall clock in the
record, explicit seeds, no RNG outside the sim, ``sort_keys`` JSON so the
same seed yields byte-identical output. The instrument NEVER fakes: it
measures and records, whatever the tree's truth is.

CLI (the gate's interface):
    .venv/bin/python scripts/n71_designed_diagnostic.py --fleet designed \\
        --seeds 2 --years 50 --out runs/n71_designed_diag
writes <out>/diagnostic.json and prints the per-founder verdict lines.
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

import campaign_runs as cr
from batch_runs import _DECIDE_ROUNDS

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.genome import (
    CLUSTER_MAX,
    CLUSTER_MIN,
    FUEL_FRAC_MAX,
    FUEL_FRAC_MIN,
    HOLD_FRAC_MAX,
    HOLD_FRAC_MIN,
)
from vnp_sim.universe.propulsion import family_legal_kinds

# The canonical diagnostic configuration: the campaign's own "all"
# inheritance arm (the standard arm of scripts/campaign_runs.py main) --
# a gate instrument runs ONE fixed, recorded configuration, never a grid.
CONFIG: dict[str, Any] = {
    "ai_runtime": True,
    "vkl": True,
    "inherit_policy": "all",
    "prod_chain": True,
}

# The cradle-verdict key set (task (b)); can_skim rides with the six
# required keys because ``stranded`` aggregates it (one truth, no drift).
_CRADLE_KEYS = (
    "can_land", "landing_kg", "can_hop", "hop_min_kg",
    "can_refine", "can_skim", "stranded",
)


def _r1(value: float | None) -> float | None:
    """One-decimal rounding for the record's kg fields (None stays None)."""
    return None if value is None else round(float(value), 1)


def legality_table(spec: dict[str, Any]) -> dict[str, Any]:
    """(c) the GENOME-CHANNEL LEGALITY table -- a pure function over the
    DECLARED founder spec (never the sim, never the tree's state).

    Every band is the Genome module's own declared constant (imported, not
    restated): fuel_frac/hold_frac bands, the engine-cluster band, the
    designed-channel invariants (stage_engines[0] == engine_name, the
    length triple, per-family tank-kind legality). A founder spec with an
    EMPTY stage channel is the uniform legacy degenerate the genome module
    itself declares always-legal -- its stage rows record the degeneracy,
    never a failure."""
    rows: list[dict[str, Any]] = []

    def row(name: str, ok: bool, detail: str) -> None:
        rows.append({"check": name, "ok": bool(ok), "detail": detail})

    fuel_frac = float(spec["fuel_frac"])
    row("fuel_frac_band", FUEL_FRAC_MIN <= fuel_frac <= FUEL_FRAC_MAX,
        f"fuel_frac {fuel_frac} in [{FUEL_FRAC_MIN}, {FUEL_FRAC_MAX}]")
    hold_frac = float(spec["hold_frac"])
    row("hold_frac_band", HOLD_FRAC_MIN <= hold_frac <= HOLD_FRAC_MAX,
        f"hold_frac {hold_frac} in [{HOLD_FRAC_MIN}, {HOLD_FRAC_MAX}]")
    engines = int(spec["engines"])
    row("engines_band", CLUSTER_MIN <= engines <= CLUSTER_MAX,
        f"engines {engines} in [{CLUSTER_MIN}, {CLUSTER_MAX}]")
    stage_engines = tuple(spec.get("stage_engines") or ())
    if not stage_engines:
        rows.append({"check": "stage_channel", "ok": True,
                     "detail": "no stage channel declared (the uniform legacy "
                               "degenerate -- always legal per the genome "
                               "module)"})
        return {"legal": True, "applicable": False, "checks": rows}
    stage_fuel_frac = tuple(spec.get("stage_fuel_frac") or ())
    stages = int(spec["stages"])
    row("primary_stage_invariant", stage_engines[0] == spec["engine"],
        f"stage_engines[0] {stage_engines[0]!r} == engine_name "
        f"{spec['engine']!r}")
    lengths_ok = len(stage_engines) == len(stage_fuel_frac) == stages
    row("stage_channel_lengths", lengths_ok,
        f"len(stage_engines)={len(stage_engines)} "
        f"len(stage_fuel_frac)={len(stage_fuel_frac)} stages={stages}")
    kinds = tuple(spec.get("stage_tank_kinds") or ())
    bad_kinds: list[str] = []
    if len(kinds) != len(stage_engines):
        bad_kinds.append(f"len(stage_tank_kinds)={len(kinds)} != "
                         f"len(stage_engines)={len(stage_engines)}")
    for j in range(min(len(kinds), len(stage_engines))):
        legal_kinds = family_legal_kinds(stage_engines[j])
        if kinds[j] not in legal_kinds:
            bad_kinds.append(f"stage {j}: {kinds[j]!r} not in {legal_kinds}")
    row("stage_tank_kinds", not bad_kinds,
        "; ".join(bad_kinds) if bad_kinds else
        "every declared kind legal for its stage family "
        "(family_legal_kinds)")
    return {"legal": all(r["ok"] for r in rows), "applicable": True,
            "checks": rows}


def spawn_truth(ship: Any) -> dict[str, Any]:
    """(a) the SPAWN-TRUTH table, read from the SHIP the platform spawned
    (never from the spec alone): the dry/fuel/hold masses, the stage
    families, and the per-tank KINED fills from the ship's own
    ``stage_structs`` -- the B-2 live books after the bus-first spawn fill
    policy. Uniform craft carry no stage structs: the pool is the one
    implicit bus tank, recorded as an empty tanks table."""
    structs = tuple(getattr(ship, "stage_structs", ()) or ())
    tanks: list[dict[str, Any]] = []
    for j, st in enumerate(structs):
        tank: dict[str, Any] = {
            "stage": j,
            "family": st.family,
            "kind": st.propellant_kind or "storable",
            "fuel_kg": _r1(ship.stage_fuel_kg(j)),
            "cap_kg": _r1(st.propellant_cap_kg),
            "engines_n": int(st.engines_n),
        }
        if st.propellant_kind_2:
            tank["kind_2"] = st.propellant_kind_2
            tank["cap_2_kg"] = _r1(st.propellant_cap_2_kg)
        tanks.append(tank)
    genome = ship.genome
    return {
        "dry_kg": _r1(ship.dry_kg),
        "fuel_kg": _r1(ship.fuel_kg),
        "fuel_cap_kg": _r1(ship.fuel_cap_kg),
        "hold_kg": _r1(ship.hold_kg),
        "hold_cap_kg": _r1(ship.hold_cap_kg),
        "stages": int(ship.stages),
        "engines": int(ship.engines),
        "stage_families": list(ship.stage_families) if ship.stage_families
        else [ship.engine_name],
        "tanks": tanks,
        # the measured genome scalars (the uniform founder's fuel_frac 2.0
        # is a legacy build value OUTSIDE the design mutation band -- a
        # recorded fact of the tree, visible here, never a legality row)
        "genome_fields": {
            "engine_name": genome.engine_name,
            "stages": int(genome.stages),
            "dry_kg": _r1(genome.dry_kg),
            "fuel_frac": round(float(genome.fuel_frac), 4),
            "hold_frac": round(float(genome.hold_frac), 4),
            "engines": int(genome.engines),
        },
    }


def cradle_verdict(sim: Any, ship: Any) -> dict[str, Any]:
    """(b) the CRADLE VERDICT: the fleet's own gates, called verbatim --
    ``sim._orbit_strand_state(ship)`` (fleet.py ~2039), a pure read with
    no mutation and no RNG draws, so measuring it at spawn (before the
    first tick) never perturbs the window that follows."""
    verdict = sim._orbit_strand_state(ship)
    return {
        "can_land": bool(verdict["can_land"]),
        "landing_kg": _r1(verdict["landing_kg"]),
        "can_hop": bool(verdict["can_hop"]),
        "hop_min_kg": _r1(verdict["hop_min_kg"]),
        "can_refine": bool(verdict["can_refine"]),
        "can_skim": bool(verdict["can_skim"]),
        "stranded": bool(verdict["stranded"]),
    }


def diagnose_seed(seed: int, years: float, fleet: str,
                  stride: int = cr.STRIDE,
                  config: dict[str, Any] | None = None) -> dict[str, Any]:
    """One diagnostic run per seed: the platform's own spawn + gates +
    event loop (run_one's shape), wrapped with the per-founder spawn
    measurements ((a)/(b)/(c) before the first tick -- the pure verdict
    reads never perturb the window) and the extended census ((d))."""
    config = dict(CONFIG if config is None else config)
    undo = cr._set_gates(config)
    saved_rounds = simmod.WARP_MAX_DECIDE_ROUNDS
    simmod.WARP_MAX_DECIDE_ROUNDS = _DECIDE_ROUNDS
    try:
        Bot = load_bot_class()
        sim = simmod.SimState.create(seed=int(seed))
        # the founder specs are read DYNAMICALLY at call time -- whatever
        # the (possibly re-specified) DESIGNED_FOUNDERS tuple holds NOW
        specs = tuple(cr.DESIGNED_FOUNDERS) if fleet == "designed" else ()
        cr.spawn_fleet(sim, Bot, fleet)
        ships = list(sim.ships.values())
        founders: list[dict[str, Any]] = []
        for i, ship in enumerate(ships):
            spec = dict(specs[i]) if i < len(specs) else None
            block: dict[str, Any] = {"id": ship.id}
            if spec is not None:
                block["channel"] = "designed_spec"
                block["spec"] = spec
                block["legality"] = legality_table(spec)
            else:
                block["channel"] = "spawn_bot_ship"
                block["spec"] = None
                block["legality"] = {
                    "legal": True, "applicable": False, "checks": [],
                    "detail": "the uniform founder is the legacy seed genome "
                              "(spawn_bot_ship channel); no design-channel "
                              "spec exists to check",
                }
            block["spawn_truth"] = spawn_truth(ship)
            block["cradle_verdict"] = cradle_verdict(sim, ship)
            founders.append(block)
        # (d) the live-window census -- run_one's event-loop shape verbatim
        # (same stride, same dispatch, same counter semantics), extended
        # with the SHIP_STRANDED episode census and the per-founder death
        # attribution (the n71_designed_probe pattern).
        counters: collections.Counter = collections.Counter()
        death_causes: collections.Counter[str] = collections.Counter()
        fails: collections.Counter[str] = collections.Counter()
        builds: collections.Counter[str] = collections.Counter()
        lost: dict[str, dict[str, Any]] = {}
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
                    counters["departures"] += 1
                elif kind == "SHIP_ARRIVED":
                    counters["arrivals"] += 1
                    if ev.get("interstellar"):
                        counters["inter_arrivals"] += 1
                elif kind == "SHIP_LANDED":
                    counters["landings"] += 1
                elif kind == "SHIP_LOST":
                    counters["deaths"] += 1
                    cause = str(ev.get("cause", "?"))
                    death_causes[cause] += 1
                    sid = str(ev.get("ship_id") or ev.get("ship")
                              or ev.get("id") or "?")
                    lost[sid] = {"year": round(float(sim.years), 1),
                                 "cause": cause}
                elif kind == "SHIP_STRANDED":
                    counters["stranded_episodes"] += 1
                elif kind == "ENGINE_REFIT":
                    counters["refits"] += 1
                elif kind == "ACTION_FAILED":
                    fails[str(ev.get("reason", "?"))] += 1
                elif kind == "UNIT_DEATH":
                    death_causes["unit:" + str(ev.get("cause", "?"))] += 1
                elif kind == "SHIP_BUILT":
                    builds["SHIP_BUILT"] += 1
                    if first_birth_year is None:
                        first_birth_year = round(float(sim.years), 1)
                elif kind in cr._BUILD_EVENTS:
                    builds[kind] += 1
        alive = list(sim.ships.values())
        extinct = len(alive) == 0
        if extinct:
            terminated = "extinct"
        survivors = [{"id": s.id, "state": s.state}
                     for s in sorted(alive, key=lambda s: s.id)]
        survivor_verdicts: dict[str, Any] = {}
        for s in alive:
            # the verdict machinery's own domain is the ORBITING craft
            # (a transit craft is executing its program by definition)
            if s.state == "ORBITING":
                survivor_verdicts[s.id] = cradle_verdict(sim, s)
        census = {
            "years_done": round(float(sim.years), 2),
            "ships_alive": len(alive),
            "extinct": extinct,
            "deaths": int(counters.get("deaths", 0)),
            "death_causes": dict(sorted(death_causes.items())),
            "landings": int(counters.get("landings", 0)),
            "departures": int(counters.get("departures", 0)),
            "arrivals": int(counters.get("arrivals", 0)),
            "inter_arrivals": int(counters.get("inter_arrivals", 0)),
            "refits": int(counters.get("refits", 0)),
            "bot_errors": int(counters.get("bot_errors", 0)),
            "stranded_episodes": int(counters.get("stranded_episodes", 0)),
            "births": int(builds.get("SHIP_BUILT", 0)),
            "first_birth_year": first_birth_year,
            "builds": dict(sorted(builds.items())),
            "fails": dict(sorted(fails.items())),
            "lost": {sid: lost[sid] for sid in sorted(lost)},
            "survivors": survivors,
            "survivor_verdicts": survivor_verdicts,
            "runtime": {"strides": strides, "ticks": ticks},
        }
        return {
            "manifest": {
                "seed": int(seed),
                "fleet": fleet,
                "config": dict(sorted((str(k), str(v))
                                      for k, v in config.items())),
                "years_target": float(years),
                "stride": int(stride),
                "universe": "legacy"
                if os.environ.get("VON_SOLAR_LEGACY") == "1" else "real",
                "protocol": 1,
                "terminated": terminated,
            },
            "founders": founders,
            "census": census,
        }
    finally:
        simmod.WARP_MAX_DECIDE_ROUNDS = saved_rounds
        cr._restore_gates(undo)


def evaluate_fit(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """(e) the fleet-level fit_for_campaign predicate -- a PURE function
    over the collected run records (the battery unit-tests it on synthetic
    records; the record carries the same shape).

    fit_for_campaign is True only if EVERY founder is not stranded at
    spawn AND zero stranded_in_orbit deaths occurred over all windows AND
    zero bot errors AND (>= 1 landing AND >= 1 departure) per seed AND
    every founder is genome-channel-legal. Every violated clause emits its
    own reason string (sorted for the byte-identical record); the clause
    sub-flags ride the verdict so a reader sees WHICH clause failed."""
    reasons: list[str] = []
    not_stranded = True
    no_strand_deaths = True
    no_bot_errors = True
    activity = True
    legal = True
    for run in runs:
        seed = run["manifest"]["seed"]
        for founder in run["founders"]:
            if founder["cradle_verdict"]["stranded"]:
                not_stranded = False
                reasons.append(f"seed {seed}: founder {founder['id']} "
                               f"stranded at spawn")
            legality = founder["legality"]
            if not legality["legal"]:
                legal = False
                bad = [c["check"] for c in legality["checks"] if not c["ok"]]
                reasons.append(f"seed {seed}: founder {founder['id']} "
                               f"genome-channel illegal ({', '.join(bad)})")
        census = run["census"]
        strand_deaths = int(census["death_causes"].get("stranded_in_orbit", 0))
        if strand_deaths:
            no_strand_deaths = False
            reasons.append(f"seed {seed}: {strand_deaths} "
                           f"stranded_in_orbit deaths")
        if census["bot_errors"]:
            no_bot_errors = False
            reasons.append(f"seed {seed}: {census['bot_errors']} bot errors")
        if census["landings"] < 1 or census["departures"] < 1:
            activity = False
            reasons.append(f"seed {seed}: landings={census['landings']} "
                           f"departures={census['departures']} (need >=1 "
                           f"landing AND >=1 departure)")
    reasons.sort()
    return {
        "fit_for_campaign": bool(not_stranded and no_strand_deaths
                                 and no_bot_errors and activity and legal),
        "reasons": reasons,
        "every_founder_not_stranded_at_spawn": not_stranded,
        "zero_stranded_in_orbit_deaths": no_strand_deaths,
        "zero_bot_errors": no_bot_errors,
        "landing_and_departure_per_seed": activity,
        "every_founder_genome_channel_legal": legal,
    }


def build_document(fleet: str, seeds: list[int], years: float,
                   stride: int, runs: list[dict[str, Any]]) -> dict[str, Any]:
    """The VERDICT record's outer shape (one JSON document: manifest +
    runs + the fleet-level verdict)."""
    return {
        "instrument": "n71_designed_diagnostic",
        "protocol": 1,
        "spec": "PREREG-H1-DESIGNED-DIAGNOSTIC.md (Consequences) + the "
                "night-70 journal continuation (the designed-engineering "
                "batch)",
        "fleet": fleet,
        "seeds": [int(s) for s in seeds],
        "years": float(years),
        "stride": int(stride),
        "config": dict(sorted((str(k), str(v)) for k, v in CONFIG.items())),
        "universe": "legacy"
        if os.environ.get("VON_SOLAR_LEGACY") == "1" else "real",
        "runs": runs,
        "fleet_verdict": evaluate_fit(runs),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fleet", choices=("uniform", "designed"),
                    default="designed")
    ap.add_argument("--seed-base", type=int, default=4200)
    ap.add_argument("--seeds", type=int, default=2)
    ap.add_argument("--years", type=float, default=50.0)
    ap.add_argument("--stride", type=int, default=cr.STRIDE)
    ap.add_argument("--out", default="runs/n71_designed_diag")
    args = ap.parse_args()

    seeds = [args.seed_base + i for i in range(max(1, args.seeds))]
    runs = []
    for seed in seeds:
        rec = diagnose_seed(seed, args.years, args.fleet,
                             stride=args.stride)
        runs.append(rec)
        census = rec["census"]
        print(f"fleet={args.fleet} seed={seed}: "
              f"alive={census['ships_alive']} "
              f"landings={census['landings']} "
              f"departures={census['departures']} "
              f"deaths={census['deaths']} "
              f"stranded_episodes={census['stranded_episodes']} "
              f"bot_errors={census['bot_errors']}", flush=True)
        for founder in rec["founders"]:
            verdict = founder["cradle_verdict"]
            print(f"  founder {founder['id']} [{founder['channel']}]: "
                  f"stranded={verdict['stranded']} "
                  f"can_land={verdict['can_land']} "
                  f"can_hop={verdict['can_hop']} "
                  f"legal={founder['legality']['legal']}", flush=True)
    doc = build_document(args.fleet, seeds, args.years, args.stride, runs)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "diagnostic.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    verdict = doc["fleet_verdict"]
    print(f"fit_for_campaign={verdict['fit_for_campaign']}")
    for reason in verdict["reasons"]:
        print(f"  reason: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
