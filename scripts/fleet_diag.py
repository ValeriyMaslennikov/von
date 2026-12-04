"""Diagnostic: why does the fleet freeze at N ships?

Owner question 2026-12-05: "почему зонды не покидают планету" — introspect
every ship's pilot state (role, target, fuel vs ticket) and the sim-side
economy (depot levels, mining rates, build attempts). No world changes.

  uv run python scripts/fleet_diag.py [state.pkl]
"""

from __future__ import annotations

import collections
import pickle
import sys

from pathlib import Path

import vnp_sim.universe.sim as simmod
from vnp_sim.units.my_bot import EPS_KG


def main() -> int:
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/capture_sweep/base-3-42.pkl")
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim = st["sim"]
    print(f"years={sim.years:.0f} ships={len(sim.ships)} fails={dict(st['fails'].most_common(6))}")
    print(f"builds={sum(st['builds'].values())} landings={sum(st['landings'].values())}")
    print()
    for sid, ship in sorted(sim.ships.items()):
        bot = getattr(ship, "bot", None)
        state = ship.state
        line = f"{sid:18s} {state:10s} gen={getattr(ship, 'generation', '?')}"
        line += f" fuel={ship.fuel_kg:.0f}/{ship.fuel_cap_kg:.0f} hold={ship.hold_kg:.0f}"
        line += f" planet={ship.planet_id}"
        print(line)
        if bot is None:
            continue
        obs_fuel = None
        try:
            # The pilot's own view: role, target star, margin, blocked flags.
            print(
                f"    role={bot.role} target={bot.target_star} margin={bot.margin:.2f} "
                f"fuel_blocked={bot.fuel_blocked} drops={bot.drops} "
                f"rule={bot.rule} build_costs_fuel={bot.build_costs_fuel}"
            )
        except AttributeError as e:
            print(f"    (pilot attrs unavailable: {e})")
        # Star ticket from the environment menu for the pilot's target.
        if getattr(bot, "target_star", None) and state == "ORBITING":
            prices = []
            for pl in sim.planets_by_star.get(bot.target_star, []):
                t = sim.travel_menu(ship.id, pl.id) if hasattr(sim, "travel_menu") else None
                if t:
                    prices.append(t)
            if prices:
                print(f"    ticket_to_target={prices[0]:.0f} kg (tank {ship.fuel_cap_kg:.0f})")
    print()
    # Surface economy of the busiest planets: depots and mining output.
    depot_kg = collections.Counter()
    for sid, ship in sim.ships.items():
        try:
            depot_kg[ship.planet_id] += 0.0
        except Exception:
            pass
    print("planets with fleet presence:")
    for pid, c in collections.Counter(
        s.planet_id for s in sim.ships.values() if s.state != "TRANSIT"
    ).items():
        w = sim.get_surface(pid)
        st2 = w.full_snapshot()
        stored = sum(float(v) for v in st2.stored_kg.values())
        print(f"  {pid}: ships={c} depot={stored:.0f} kg units={len(st2.units)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
