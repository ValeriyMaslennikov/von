"""Micro-diagnostic: rover energy economy at 1x vs warp on one surface."""

from __future__ import annotations

import sys

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe.sim import SimState
from vnp_sim.world.state import WorldState


def run_surface(mode: str, total: int, chunk: int) -> None:
    sim = SimState.create(seed=42)
    surface = sim.get_surface("sol-p2")
    planet = sim.planet("sol-p2")
    sim.deploy_first_rover = True
    # Spawn a fresh rover at the landing site (as deploy does), full battery.
    surface.spawn_unit(unit_id="diag-rover", source="fleet")
    surface.units["diag-rover"].fuel_kg = 24000.0
    tick = 0
    mined_peak = 0.0
    min_energy = 999.0
    deaths = 0
    while tick < total:
        if mode == "1x":
            tick += 1
            for ev in surface.advance(tick):
                pass
        else:
            tick += chunk
            # emulate _advance_surface
            start = max(0, tick - chunk + 1)
            for t in range(start, tick + 1):
                for ev in surface.advance(t):
                    pass
        u = surface.units.get("diag-rover")
        if u is not None:
            min_energy = min(min_energy, u.energy_kwh)
            mined_peak = max(mined_peak, u.mined_total_kg)
        for ev in surface.drain_pending():
            if ev.get("event") == "UNIT_DIED":
                deaths += 1
                print(f"  [{mode}] t={tick} DEATH {ev.get('cause')} mined={u.mined_total_kg if u else '?'}")
                # respawn like the ship would
                surface.spawn_unit(unit_id="diag-rover", source="fleet")
                surface.units["diag-rover"].fuel_kg = 24000.0
        if tick % (total // 8) == 0:
            u = surface.units.get("diag-rover")
            depot = sum(surface.stored_kg.values())
            if u is not None:
                print(
                    f"  [{mode}] t={tick} {u.state_label} en={u.energy_kwh:.1f} cargo={u.cargo_kg:.0f} "
                    f"mined={u.mined_total_kg:.0f} depot={depot:.0f} pos=({u.x},{u.y}) "
                    f"flux={surface.sun_flux:.2f} T={surface.temperature_c:.0f}C known={len(u.brain.known_deposits)}"
                )
    print(f"[{mode}] done: deaths={deaths} min_energy={min_energy:.1f} mined_peak={mined_peak:.0f}")


if __name__ == "__main__":
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 100000
    run_surface("1x", total, 1)
    run_surface("warp", total, min(100000, max(1000, total // 20)))
