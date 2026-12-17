"""Golden-slice harness for the PHASE 3 move-don't-rewrite extractions.

Runs a fixed-seed fleet scenario (mixed: transit, deploy, bot decisions,
warp strides in BOTH time modes), then prints one deterministic digest of
the whole universe state. Usage:

    python scripts/golden_slice.py [--write /tmp/golden.json]

Before each extraction commit the digest is written; after the move the
same run must print the identical digest (bit-identical behavior gate,
phase_plan_1_3.md PHASE 3 acceptance).

No wall clocks, no randomness outside the seeded registry (I-3/I-5).
"""

from __future__ import annotations

# N24: the determinism anchors track the REAL universe (the legacy flag,
# set by the test battery's conftest, is cleared here -- differential:
# `VON_SOLAR_LEGACY=1 python scripts/perf_witness.py` restores the
# pre-N24 digest byte-identically).
import os as _os

# Honor an EXPLICIT user differential (VON_SOLAR_LEGACY=1 ...); clear only
# the battery's inherited default (the conftest marker tells them apart).
if _os.environ.get("VON_SOLAR_LEGACY_FROM_CONFTEST") == "1":
    _os.environ.pop("VON_SOLAR_LEGACY", None)

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, ".")

from vnp_sim.universe import sim as simmod


def _digest(obj: object) -> str:
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_scenario() -> simmod.SimState:
    sim = simmod.SimState.create(seed=20261207)
    # N24 (TZ-UNIVERSE-REALISM): the anchor is the star system's SETTLEMENT
    # anchor (best_planet_of). The flag branch keeps the STRICT
    # differential: VON_SOLAR_LEGACY=1 pins the legacy anchor id
    # (sol-p1) and the whole run reproduces the pre-N24 digest
    # byte-identically; the real universe anchors at the real Sol.
    if os.environ.get("VON_SOLAR_LEGACY") == "1":
        anchor = "sol-p1"
    else:
        anchor = sim.best_planet_of("sol").id
    ship = sim.spawn_ship("P-1", "sol", anchor, is_bot=False)
    planets = sim.intel["planets"]
    # travel to a nearby system planet (deterministic first target)
    target = next(
        p["id"] for p in planets if p["id"] != ship.planet_id
    )
    sim.travel_to_planet(ship.id, target)
    sim.step(200)  # launch burn + some cruise (stepwise path)
    return sim


def run_slice() -> dict:
    out: dict[str, object] = {}

    # --- slice 1: stepwise mode (ANALYTIC_WARP off) --------------------
    simmod.ANALYTIC_WARP = False
    sim_a = build_scenario()
    sim_a.step(30 * 1440)  # 30 sols of warp via _step_fast (fallback scan)
    out["fallback"] = _state(sim_a)

    # --- slice 2: analytic mode ----------------------------------------
    simmod.ANALYTIC_WARP = True
    sim_b = build_scenario()
    sim_b.step(30 * 1440)
    out["analytic"] = _state(sim_b)

    # --- slice 3: lineage + design + refit paths ------------------------
    simmod.ANALYTIC_WARP = True
    sim_c = build_scenario()
    parent = next(iter(sim_c.ships.values()))
    ok = sim_c.build_child(parent.id)
    out["child_built"] = bool(ok)
    out["lineage"] = _digest(sim_c.lineage_view())
    out["evolution"] = _digest(sim_c.evolution_report())

    return out


def _state(sim: simmod.SimState) -> dict:
    ships = []
    for sid in sorted(sim.ships):
        sh = sim.ships[sid]
        ships.append(simmod.Ship.to_view(sh, sim.tick, sim))
    surfaces = {}
    for pid in sorted({s.planet_id for s in sim.ships.values() if s.planet_id}):
        surf = sim.get_surface(pid)
        surfaces[pid] = surf.truth_fingerprint()
    return {
        "tick": sim.tick,
        "ships": ships,
        "surfaces": surfaces,
        "events": _digest(sim.drain_events()),
        # Cleanup 2026-12-17: the old `"fingerprint": sim.fingerprint() ...`
        # slot was DEAD CODE -- SimState has no fingerprint() method (only
        # WorldState.truth_fingerprint, already covered by `surfaces` above),
        # so the slot hashed a constant None. Removed: the digest re-anchored
        # ONCE (mapping recorded in PROJECT_STRUCTURE §3); no coverage lost.
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", default=None, help="save full JSON for diffing")
    ap.add_argument("--expect", default=None, help="fail unless digest matches")
    args = ap.parse_args()

    data = run_slice()
    whole = _digest(data)
    print("GOLDEN_DIGEST", whole)
    if args.expect is not None and whole != args.expect:
        print("MISMATCH expected", args.expect, file=sys.stderr)
        for k, v in data.items():
            print(f"  {k}: {_digest(v)}", file=sys.stderr)
        sys.exit(1)
    if args.write:
        with open(args.write, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True, default=str)
        print("written", args.write)


if __name__ == "__main__":
    main()
