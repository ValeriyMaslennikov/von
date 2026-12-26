#!/usr/bin/env python3
"""N54 E-PROBE (pin (m) of canon 23.4, OPEN since N51): the witness A/B
differential -- pre-V-19 kernel (a6edc99) vs the current tree.

Canon 23.4 (m): "E-зонд: witness A/B до/после -- классы событий сравнены,
нет новых silent-отказов/крашей; решение бота адаптирует заполнение бака."

The probe runs ONE FIXED scenario (the first_departure acceptance shape:
3 my_bot probes at the REAL sol-earth, seed 42, ~19 sim-years of warp
strides with slow windows) and prints the OBSERVABLES the pin compares:

  - the event-CLASS histogram (every event kind + count);
  - the ACTION_FAILED refusal-reason histogram (a NEW refusal class on B
    that silently blocks the fleet = the exact thing the probe must catch);
  - the fleet's final states + the per-ship lifecycle trace (deploys,
    departures, hatches -- the CLASSES the bots still exercise);
  - the tank-fill adaptation: the fuel fraction at every DEPARTED/
    ASCENT_BURN event (the doctrine 23.5: "боты адаптируют заполнение
    (добыча/рефайн перед запуском)").

NOT byte-identity: the digests rotate by 23.5 (the two-directional
alignment).  The probe's verdict is about CLASSES and silent blocks.

Run from EITHER tree (the CWD decides which kernel is imported):

    cd <tree> && uv run python scripts/n54_e_probe.py
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter

# N54 (the honest correction of this probe's FIRST run): python puts the
# SCRIPT'S directory on sys.path, not the CWD -- a probe executed from a
# git-worktree copy silently imports the EDITABLE-INSTALLED tree (the venv
# points at the MAIN tree), and the "A side" measured the wrong kernel.
# Self-anchor: the probe always imports the vnp_sim of the tree it lives
# in (the parent of scripts/).
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

# The witness idiom: clear the battery's legacy default, honor an explicit
# user differential (the REAL universe is the anchor's basis).
if os.environ.get("VON_SOLAR_LEGACY_FROM_CONFTEST") == "1":
    os.environ.pop("VON_SOLAR_LEGACY", None)

from vnp_sim.universe.sim import SimState  # noqa: E402


def drain(sim) -> list[dict]:
    got = list(getattr(sim, "pending", []))
    sim.pending.clear()
    for surface in sim.surfaces.values():
        got.extend(surface._pending)
        surface._pending.clear()
    return got


def main() -> None:
    from vnp_sim.universe.bots import load_bot_class

    tree = os.getcwd()
    sim = SimState.create(seed=42)
    [sim.spawn_bot_ship(load_bot_class()) for _ in range(3)]
    assert {s.planet_id for s in sim.ships.values()} == {"sol-earth"}

    events: list[dict] = []
    # ~19 sim-years (the first_departure acceptance horizon)
    for _round in range(5):
        sim.step(2_000_000)
        events.extend(drain(sim))
        for _ in range(400):
            sim.step(1)
        events.extend(drain(sim))
    events.extend(drain(sim))

    kinds = Counter(e.get("event", "?") for e in events)
    refusals = Counter(
        e.get("reason", "?") for e in events if e.get("event") == "ACTION_FAILED"
    )
    departs = [e for e in events if e.get("event") in
               ("DEPARTED", "TRANSIT_STARTED", "ARRIVED")]
    ascents = [e for e in events if e.get("event") == "ASCENT_BURN"]
    landings = [e for e in events if e.get("event") == "LANDING_BURN"]

    fleet = []
    for sid in sorted(sim.ships):
        s = sim.ships[sid]
        fleet.append({
            "id": sid,
            "state": s.state,
            "planet": s.planet_id,
            "hops": s.hops,
            "gen": getattr(s, "gen", 0),
            "fuel_kg": round(s.fuel_kg, 1),
            "cap": round(getattr(s, "fuel_cap_kg", 0.0), 1),
            "children": len(getattr(s, "child_ids", []) or []),
        })

    out = {
        "tree": tree,
        "tick": sim.tick,
        "years": round(sim.tick / 525_600, 2),
        "ships_total": len(sim.ships),
        "event_kinds": dict(sorted(kinds.items())),
        "refusals": dict(sorted(refusals.items())),
        "departures": len(departs),
        "ascent_burns": len(ascents),
        "landing_burns": len(landings),
        "ascent_fuels": [round(e.get("fuel_spent_kg", 0.0), 1)
                         for e in ascents],
        "fleet": fleet,
    }
    print("E_PROBE " + json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
