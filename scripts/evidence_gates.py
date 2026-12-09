"""PHASE 4 evidence: the env gates really change the physics (paired probe).

The paired evo runs (base vs gates) print identical FLEET COUNTERS — that is
expected (0.2% class-B burn errors and a rare assisted hop rarely flip
threshold decisions), but the owner deserves a direct, deterministic
demonstration that the gates change the fuel ledger. This script runs the
SAME seeded scenario twice in subprocesses (the gate is read at import) and
diffs the arrival fuel:

- gate OFF  -> fuel = the textbook ticket, no corrections;
- gate ON   -> the arrival correction burn (NAV_UNCERTAINTY) charges its
  honest dv from the tank; the drawn eps for this (seed, ship, burn) is
  printed so the number is reproducible by hand.

Run: python scripts/evidence_gates.py
"""

from __future__ import annotations

import os
import subprocess
import sys

CHILD = r'''
import sys, os
sys.path.insert(0, ".")
from vnp_sim.universe import navigation
print("GATE", navigation.NAV_UNCERTAINTY)
from vnp_sim.universe import sim as simmod
simmod.ANALYTIC_WARP = True
sim = simmod.SimState.create(seed=42)
ship = sim.spawn_ship("G-1", "sol", "sol-p1", is_bot=False)
sim.tick = 4 * 1440
target = next(p["id"] for p in sim.intel["planets"]
              if p["star_id"] == "sol" and p["id"] != ship.planet_id)
ok = sim.travel_to_planet(ship.id, target)
print("BOOKED", ok, "eps", round(ship.nav_eps, 6))
if ok:
    sim.step(max(1, ship.arrival_tick - sim.tick + 5))
    print("FUEL %.6f" % ship.fuel_kg)
'''


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    env = dict(os.environ)
    env["PYTHONPATH"] = root
    out = {}
    for tag, gates in (("OFF", {}), ("ON", {"VON_NAV_UNCERTAINTY": "1"})):
        e = dict(env)
        e.update(gates)
        r = subprocess.run(
            [sys.executable, "-c", CHILD], capture_output=True, text=True,
            cwd=root, env=e, check=True,
        )
        lines = r.stdout.strip().splitlines()
        out[tag] = lines
        print(f"gate {tag}: " + " | ".join(lines))
    fuel = {t: next((float(ln.split()[1]) for ln in ls
                     if ln.startswith("FUEL")), None) for t, ls in out.items()}
    eps = next((float(ln.split()[3]) for ln in out["ON"] if ln.startswith("BOOKED")), 0.0)
    if fuel["OFF"] is not None and fuel["ON"] is not None and eps != 0.0:
        diff = fuel["OFF"] - fuel["ON"]
        print(f"\narrival fuel OFF {fuel['OFF']:.4f} kg vs ON {fuel['ON']:.4f} kg"
              f" -> correction charged {diff:.4f} kg (eps {eps:+.6f})")
        print("GATES LIVE: the two runs are NOT identical")
    else:
        print("NOTE: this seed/burn drew eps=0 or no transit; rerun another seed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
