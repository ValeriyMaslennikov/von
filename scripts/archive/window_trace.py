"""Per-window energy trace for one rover across warp strides."""

from __future__ import annotations

import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState
from vnp_sim.world import state as wstate


def main() -> int:
    sim = SimState.create(seed=42)
    anchor = sim.best_planet_of("sol").id
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class("vnp_sim.units.my_bot")
    for i in range(3):
        sim.spawn_ship(f"probe-{i + 1:02d}", "sol", anchor, is_bot=True, bot_class=Bot)
    w = sim.get_surface(sim.ships["probe-01"].planet_id)
    orig = sim._advance_surface
    n = [0]

    def traced(planet_id, n_ticks, end_tick):
        rid = "probe-01-rover"
        u = w.units.get(rid) if planet_id == sim.ships["probe-01"].planet_id else None
        before = (u.energy_kwh, u.state_label, u.fuel_kg) if u else None
        orig(planet_id, n_ticks, end_tick)
        if u is not None:
            n[0] += 1
            if n[0] % 6 == 0 or u.energy_kwh < 20 or not u.alive:
                print(
                    f"win y={end_tick / 525600.0:.2f} dt={n_ticks} E {before[0]:.1f}->"
                    f"{u.energy_kwh:.1f} state={before[1]}->{u.state_label} "
                    f"fuel={before[2]}->{u.fuel_kg:.0f} pos=({u.x},{u.y}) alive={u.alive}",
                    flush=True,
                )
        if not (u is not None and u.alive):
            return
        return

    sim._advance_surface = traced
    for stride in range(2):
        sim.step(ticks=48_000_000)
        sim.drain_events()
        print(f"-- stride {stride}: y={sim.years:.0f} units={list(w.units.keys())}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
