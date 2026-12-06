"""Diagnose the evo_headless pickle: why no departures / no reproduction.

Loads /tmp/evo_headless.pkl (or argv[1]), prints per-ship state, the pilot's
next decision for each ship, and the departure-veto reasoning.
"""

from __future__ import annotations

import pickle
import sys


def main() -> int:
    p = sys.argv[1] if len(sys.argv) > 1 else "/tmp/evo_headless.pkl"
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim = st["sim"]
    stats = st.get("stats", {})
    print(f"tick={sim.tick} y={sim.years:.0f} ships={len(sim.ships)}")

    for sid, ship in sorted(sim.ships.items()):
        bot = getattr(ship, "bot", None)
        print(f"\n== {sid} gen={ship.gen} state={ship.state} "
              f"engine={getattr(ship, 'engine_name', '?')} "
              f"fuel={ship.fuel_kg:.0f}/{getattr(ship, 'fuel_cap_kg', 0):.0f} "
              f"hold={ship.hold_kg:.0f}/{getattr(ship, 'hold_cap_kg', 0):.0f} "
              f"dry={ship.dry_kg:.0f} wear={getattr(ship, 'bus_wear', 0):.3f} "
              f"engine_h={getattr(ship, 'engine_hours', 0):.1f} "
              f"worn_out={getattr(ship, 'engine_worn_out', '?')}")
        print(f"   planet={getattr(ship, 'planet_id', None)} "
              f"star={getattr(ship, 'star_id', None)} "
              f"role={getattr(bot, 'role', '?')} "
              f"visited={sorted(getattr(ship, 'visited_stars', []))}")
        print(f"   target={getattr(bot, 'target_star', getattr(bot, '_target', None))} "
              f"children={getattr(ship, 'children', 0)}")
        # Next decision + observation summary
        if bot is not None:
            try:
                obs = sim.observe(ship.id)
                act = bot.decide(obs)
                s = obs.get("ship", {})
                print(f"   decide -> {act}")
                print(f"   obs: fuel={s.get('fuel')} hold={s.get('hold')} "
                      f"planet={s.get('planet')} state={s.get('state')} "
                      f"landing_fuel={s.get('landing_fuel')}")
                for key in ("departure_ok", "window", "can_depart", "veto",
                            "fuel_needed", "next_window"):
                    if key in obs:
                        print(f"   obs.{key} = {obs[key]}")
            except Exception as e:  # noqa: BLE001
                print(f"   decide/observe FAILED: {type(e).__name__}: {e}")

    print(f"\nfails so far: {dict(stats.get('fails', {}))}")
    print(f"builds: {dict(stats.get('builds', {}))}")
    print(f"transits={stats.get('transits')} deaths={stats.get('deaths')} "
          f"refits={stats.get('refits')}")
    rep = sim.evolution_report()
    print(f"evolution: {rep}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
