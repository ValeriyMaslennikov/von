"""N55 probe 4 (surgical): why does the mother's own landing quote differ
between the 0.9x and the 0.6x freeze states at the SAME total mass?

Prints the raw observation-quote inputs (dry/hold/fuel/thrust/ue/stages/
v_orb/g/tank_leak) for both states, call-for-call identical to the tests.
"""

from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEST", "1")


def main() -> None:
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.orbits import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )
    from vnp_sim.universe.propulsion import (
        staged_burn_from_ignition,
        surface_burn_ticket_ignition,
    )
    from vnp_sim.universe.sim import SimState

    def freeze(m: float) -> dict:
        sim = SimState.create(42)
        sim.spawn_bot_ship(load_bot_class())
        ship = next(iter(sim.ships.values()))
        bot = ship.bot
        bot.bad_targets = {
            pid: 99 for pid in bot.planet_ids if pid != ship.planet_id
        }
        o = bot._norm(sim._bot_observation(ship))
        need, keep = bot._endowment_need(o)
        f_min = max(need / 0.4, 1.5 * keep)
        build_cost = bot._child_build_cost(o)
        ship.set_tanks(min(ship.fuel_cap_kg, m * f_min))
        ship.hold_kg = build_cost + (f_min - ship.fuel_kg) + 50_000.0
        # the raw inputs of the observation quote block
        planet = sim.planet(ship.planet_id)
        v_orb = low_orbit_speed_ms(planet)
        g = surface_gravity_ms2(planet)
        ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
        m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
        ticket = surface_burn_ticket_ignition(
            m0, v_orb, thrust_sur, g, ue_sur, stages_sur, phase="landing",
        )
        obs = bot._norm(sim._bot_observation(ship))["ship"]
        return {
            "m": m,
            "state": ship.state,
            "fuel": ship.fuel_kg,
            "hold": ship.hold_kg,
            "dry": ship.dry_kg,
            "m0_total": m0,
            "v_orb": v_orb,
            "g": g,
            "ue_sur": ue_sur,
            "thrust_sur": thrust_sur,
            "stages_sur": stages_sur,
            "tank_leak_frac": ship.tank_leak_frac,
            "ticket_direct": ticket,
            "obs_landing_fuel": obs.get("landing_fuel"),
            "obs_launch_plan_asc": (obs.get("launch_plan") or {}).get(
                "ascent_fuel_kg"
            ) if isinstance(obs.get("launch_plan"), dict) else None,
        }

    out = {"s090": freeze(0.9), "s060": freeze(0.6)}
    # the shared dv for both (should be identical at identical m0):
    a, b = out["s090"], out["s060"]
    out["same_m0"] = abs(a["m0_total"] - b["m0_total"]) < 1.0
    out["dv_a"] = a["ticket_direct"][0] if a["ticket_direct"] else None
    out["dv_b"] = b["ticket_direct"][0] if b["ticket_direct"] else None
    # decompose the pool for both
    for k in ("s090", "s060"):
        t = out[k]["ticket_direct"]
        if t:
            out[k]["pool_decompose"] = staged_burn_from_ignition(
                out[k]["m0_total"], t[0], out[k]["ue_sur"], out[k]["stages_sur"]
            )
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
