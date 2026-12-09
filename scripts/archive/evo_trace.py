"""Live trace v2: print normalized obs + gate values for parked mothers."""

from __future__ import annotations

import pickle
import sys

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_SURFACE_STEPS = 20
simmod.WARP_MAX_SURFACE_TICKS = 10_000
simmod.WARP_MAX_DECIDE_ROUNDS = 4


def gate_dump(bot, o) -> str:
    ship = o["ship"]
    parts = []
    try:
        bc = bot._child_build_cost(o)
        parts.append(f"build_cost={bc:.0f}")
        parts.append(f"can_hold={ship['hold'] >= bc}")
        parts.append(f"endow_ok={bot._endowment_ok(o)}")
    except Exception as e:  # noqa: BLE001
        parts.append(f"build_gate_ERR={type(e).__name__}:{e}")
    try:
        hop = bot._hop_candidate(o)
        parts.append(f"hop={hop['id'] if hop else None}")
        if hop:
            parts.append(f"hop_budget={bot._hop_budget(ship['hold'], bool(ship.get('rover'))):.0f}")
    except Exception as e:  # noqa: BLE001
        parts.append(f"hop_ERR={type(e).__name__}:{e}")
    try:
        parts.append(f"depot_target={bot._depot_target(o):.0f}")
    except Exception as e:  # noqa: BLE001
        parts.append(f"depot_ERR={type(e).__name__}:{e}")
    parts.append(f"bored={bot.bored} fuel_blocked={bot.fuel_blocked} "
                 f"rover={bool(ship.get('rover'))} rover_away={ship.get('rover_away')}")
    launch = None
    try:
        if bot.role == "pioneer":
            launch = bot._launch_planet(o)
    except Exception as e:  # noqa: BLE001
        launch = f"ERR:{type(e).__name__}"
    parts.append(f"launch={launch}")
    return " ".join(parts)


def main() -> int:
    p = sys.argv[1] if len(sys.argv) > 1 else "/tmp/evo_headless.pkl"
    ticks = int(sys.argv[2]) if len(sys.argv) > 2 else 200_000
    with open(p, "rb") as f:
        st = pickle.load(f)
    sim: SimState = st["sim"]

    events = []
    real_emit = sim._emit

    def emit(kind, **ev):
        if kind in ("ACTION_FAILED", "SHIP_DEPARTED", "SHIP_ARRIVED", "SHIP_BUILT",
                    "UNIT_BUILT", "PROBE_BUILT", "UNIT_CONSTRUCTED", "SHIP_LOST",
                    "BOT_ERROR", "ROVER_FABRICATED", "ENGINE_REFIT", "DEPOT_LOADED"):
            events.append((kind, ev))
        return real_emit(kind, **ev)

    sim._emit = emit

    polls = {"n": 0}
    for sid, ship in sim.ships.items():
        bot = ship.bot
        orig = bot.decide

        def wrap(obs, _sid=sid, _bot=bot, _orig=orig):
            polls["n"] += 1
            a = _orig(obs)
            if polls["n"] <= 30:
                o = _bot._norm(obs)
                s = o["ship"]
                print(f"[{_sid}] st={s['state']} plt={s['planet']} "
                      f"fuel={s['fuel']:.0f} hold={s['hold']:.0f} "
                      f"role={_bot.role} -> {a}")
                print(f"    gates: {gate_dump(_bot, o)}")
            return a

        bot.decide = wrap

    sim.step(ticks)
    print(f"\n=== after {ticks} ticks: y={sim.years:.0f} polls={polls['n']} ===")
    for kind, ev in events[-40:]:
        short = {k: v for k, v in ev.items()
                 if k in ("ship_id", "reason", "planet_id", "target", "star",
                          "cause", "cost_kg", "gen", "engine", "kg")}
        print(f"{kind}: {short}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
