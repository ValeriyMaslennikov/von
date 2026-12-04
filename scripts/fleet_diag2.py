"""Deep diagnostic: rovers, wrecks, wear, bot decisions on a frozen fleet."""

from __future__ import annotations

import pickle
import sys

from pathlib import Path


def main() -> int:
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/capture_sweep/base-3-42.pkl")
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim = st["sim"]
    w = sim.get_surface("sol-p2")
    snap = w.full_snapshot()
    print(f"sol-p2: units={len(snap.units)} wrecks={len(snap.wrecks)}")
    for u in snap.units:
        print(f"  unit {u.id} ship={u.ship_id} alive={u.alive} state={u.state_label} "
              f"cargo={u.cargo_kg:.0f} pos=({u.x},{u.y}) battery={u.energy_kwh:.1f}")
    print(f"wrecks: {[tuple(wr) for wr in snap.wrecks[:12]]}")
    print()
    for sid, ship in sorted(sim.ships.items()):
        print(f"{sid}: state={ship.state} rover={bool(getattr(ship, 'rover', None))} "
              f"parts_wear={{{', '.join(f'{k}:{v.wear:.2f}' for k, v in getattr(ship, 'parts', {}).items())}}}")
    print()
    # One mother's decide trace: what does the pilot want?
    bot = sim.ships["probe-01"].bot
    obs = None
    for meth in ("observe", "_observe", "build_obs"):
        if hasattr(sim, meth):
            try:
                obs = getattr(sim, meth)("probe-01")
                break
            except TypeError:
                obs = getattr(sim, meth)("probe-01", 0)
                break
    if obs is None and hasattr(bot, "observe"):
        obs = bot.observe()
    if obs is not None:
        act = bot.decide(obs)
        print("probe-01 decide ->", act)
        ship = obs["ship"]
        print(f"  obs: fuel={ship['fuel']:.0f} hold={ship['hold']:.0f} "
              f"planet={ship['planet']} rover={ship.get('rover')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
