"""Instrumented warp run: catch energy_starvation deaths with context."""

from __future__ import annotations

import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState
from vnp_sim.world import state as wstate


def main() -> int:
    orig_die = wstate.WorldState._die

    def die(self, unit, cause, events):
        print(
            f"DIE unit={unit.id} cause={cause} "
            f"E={unit.energy_kwh:.2f} fuel={unit.fuel_kg:.0f} pos=({unit.x},{unit.y}) "
            f"flux={self.sun_flux:.1f} temp={self.temperature_c:.0f}C "
            f"state={unit.state_label} cur={type(unit.current).__name__ if unit.current else None} "
            f"wear={unit.wear:.3f} parts={{{','.join(f'{n}:{p.wear:.2f}' for n, p in unit.parts.items() if p.wear > 0.05)}}}",
            flush=True,
        )
        return orig_die(self, unit, cause, events)

    wstate.WorldState._die = die

    sim = SimState.create(seed=42)
    anchor = sim.best_planet_of("sol").id
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class("vnp_sim.units.my_bot")
    for i in range(3):
        sim.spawn_ship(f"probe-{i + 1:02d}", "sol", anchor, is_bot=True, bot_class=Bot)
    for stride in range(3):
        sim.step(ticks=48_000_000)
        evs = sim.drain_events()
        cnt: dict = {}
        for e in evs:
            ev = str(e.get("event"))
            if ev in ("ROVER_FABRICATED", "UNIT_DIED", "ROVER_DEPLOYED", "SHIP_LANDED"):
                cnt[ev] = cnt.get(ev, 0) + 1
        print(f"-- stride {stride}: y={sim.years:.0f} {cnt}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
