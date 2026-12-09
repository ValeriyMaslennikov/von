"""Tally bench acceptance outcomes over many births (report statistic)."""

from __future__ import annotations

import sys

sys.path.insert(0, "/home/z/my-project/von")

from vnp_sim.universe.sim import SimState

for seed in (42, 7, 101):
    sim = SimState.create(seed)
    ship_id, planet = "P", str(sim._intel["planets"][0]["id"])
    sim.spawn_ship(ship_id, "sol", planet, is_bot=False)
    ship = sim.ships[ship_id]
    stock = 1.7 * 120_000 * 1.25
    builds = 0
    defects = 0
    burns = []
    attempts = 0
    while builds < 15 and attempts < 60:  # stay under MAX_SHIPS=24
        attempts += 1
        ship.hold_kg = stock
        ship.fuel_kg = ship.fuel_cap_kg
        if sim.build_child(ship_id):
            builds += 1
            child = sim.ships[f"{ship_id}-c{ship.children}"]
            evs = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
            if evs:
                defects += int(evs[-1]["bench_defect"])
                burns.append(float(evs[-1]["bench_burn_kg"]))
        else:
            sim.drain_events()  # refusal (design/fleet): the redraw is honest
    rate = defects / builds
    avg = sum(burns) / len(burns) if burns else 0.0
    print(f"seed {seed}: builds={builds} defects={defects} ({rate:.0%}) "
          f"avg_burn={avg:.0f} kg (pulse cluster ~600 kg/module-set)")
