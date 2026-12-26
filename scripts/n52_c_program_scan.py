#!/usr/bin/env python3
"""N52 (V-19 reconciliation, orbit_strand pins c/e/k): the honest Earth
program scan.  Under the fly book the sol-earth ascent prices the WHOLE
staged tank (everything rides), so a mission program tank is the
self-consistent fixed point T = fly_climb(dry+hold+T)*(1+leak) + post_pool.
The night-51 scenes grew `engines` ALONE (a label: module_s is the flat
book thrust_n reads) and the program diverged to None; this scan MEASURES
the honest cluster growth (engines AND module_s) and which verdict the
grown stack produces (recall / can_hop / can_land / stranded).

Usage: .venv/bin/python scripts/n52_c_program_scan.py
"""
from __future__ import annotations

import os

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState

# the REAL measured Sol (the battery default is the legacy generation);
# the flag is read at SimState.create (catalog._solar_legacy).
os.environ.pop("VON_SOLAR_LEGACY", None)
os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEST", None)

simmod.WARP_MAX_DECIDE_ROUNDS = 4


def scene(engines: int, cap: float, hop_mult: float = 1.03) -> dict:
    """The pin_c body on a candidate cluster size."""
    import sys

    sys.path.insert(0, "tests")
    import test_orbit_strand as tos

    sim = SimState.create(tos.LEGACY_SEED)
    ship = tos._spawn(sim, "C-1", "sol-earth")
    # N52: the white-box cluster growth must touch BOTH faces -- engines
    # alone never reaches thrust_n (module_s is the flat cluster book the
    # alive count reads); the cap growth keeps the set_tanks room.
    ship.engines = engines
    ship.module_s = [0.0] * engines
    ship.fuel_cap_kg = cap
    ship.state = "LANDED"
    asc, _land = tos._tickets(sim, ship)
    hop = tos._hop_min(sim, ship)
    if hop is None:
        return {"hop": None}
    post = hop * hop_mult
    staged = tos._honest_staged(sim, ship, asc, post)
    if staged is None:
        return {"hop": hop, "staged": None}
    ship.set_tanks(staged)
    sim.drain_events()
    if not sim.recall(ship.id):
        return {"hop": hop, "staged": staged, "recall": False,
                "last": ship.last_result}
    sim._check_fleet_mortality()
    events = sim.drain_events()
    verdict = sim._orbit_strand_state(ship)
    return {
        "hop": hop, "staged": staged, "recall": True,
        "stranded": bool(tos._of(events, "SHIP_STRANDED")),
        "can_hop": verdict["can_hop"], "can_land": verdict["can_land"],
        "verdict_strand": verdict["stranded"],
    }


def main() -> None:
    print("scan engines x cap (hop*1.03 post pool):")
    for engines in (8, 10, 12, 16, 30):
        for cap in (2_000_000.0, 4_000_000.0):
            r = scene(engines, cap)
            if r.get("hop") is None:
                print(f"  eng={engines:2d} cap={cap / 1e6:.0f}Mt: hop=None")
                continue
            if r.get("staged") is None:
                print(
                    f"  eng={engines:2d} cap={cap / 1e6:.0f}Mt: "
                    f"hop={r['hop'] / 1e3:.1f}t staged=DIVERGED"
                )
                continue
            if not r.get("recall"):
                print(
                    f"  eng={engines:2d} cap={cap / 1e6:.0f}Mt: "
                    f"hop={r['hop'] / 1e3:.1f}t "
                    f"staged={r['staged'] / 1e6:.3f}Mt "
                    f"recall=REFUSE ({r.get('last')})"
                )
                continue
            print(
                f"  eng={engines:2d} cap={cap / 1e6:.0f}Mt: "
                f"hop={r['hop'] / 1e3:.1f}t "
                f"staged={r['staged'] / 1e6:.3f}Mt recall=OK "
                f"stranded={r['stranded']} can_hop={r['can_hop']} "
                f"can_land={r['can_land']} v_strand={r['verdict_strand']}"
            )


if __name__ == "__main__":
    main()
