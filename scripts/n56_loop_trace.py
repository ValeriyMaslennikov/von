"""N56 designer-loop replica trace: the mission-pass loop of _child_design
reproduced pass by pass with the branch decisions printed, to explain the
measured d0 at the seed_fulltank_legacy scene (the honest zombie hunt)."""

from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEST", "1")


def main() -> None:
    from vnp_sim.units import my_bot as mb
    from vnp_sim.units.my_bot import (
        CRUISE_STAR_BY_ENGINE,
        DESIGN_MISSION_DV_KMS,
        FUEL_CAP_KG,
        HOLD_CAP_KG,
    )
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(42)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    ship.set_tanks(ship.fuel_cap_kg)
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    lim = bot.design_limits
    g0 = bot.genome0 or {}
    dry_lo, dry_hi = lim.get("dry_kg", [100_000.0, 320_000.0])
    fuel_lo, fuel_hi = lim.get("fuel_frac", [0.35, 1.6])
    cl_lo, cl_hi = int(lim.get("engines", [1, 30])[0]), int(lim.get("engines", [1, 30])[-1])
    stages_hi = int(lim.get("stages", [1, 5])[-1])
    max(1, int(g0.get("stages", 1) or 1))
    hold_lo, hold_hi = lim.get("hold_frac", [0.35, 2.0])
    # the wallet clamp exactly as the designer
    hold_budget = (_num(g0.get("hold_cap_kg"), HOLD_CAP_KG) or HOLD_CAP_KG) * 0.95 / 1.25 / 1.1
    dry_hi_w = min(dry_hi, max(dry_lo, hold_budget))
    ship_o = o["ship"]
    birth = bot.by_id.get(ship_o["planet"]) or {}
    g_birth = float(birth.get("g") or 0.0)
    v_orb_birth = float(birth.get("v_orb") or 0.0)
    fam = "nuclear-thermal"
    ue_fam = mb._ue_of(fam)
    thrust_fam = mb.ENGINE_THRUST_KN.get(fam, 3000.0) * 1000.0
    stages = stages_hi
    hold = round(hold_lo + 0.2 * (hold_hi - hold_lo), 2)
    target_star = bot._child_target_star(o)
    mission_planets = [p for p in bot.by_star.get(target_star, [])
                       if p["id"] != ship_o["planet"]]
    mission_planets.sort(key=lambda p: (-float(p.get("rich") or 0.0), p["id"]))
    tgt = mission_planets[0] if mission_planets else None
    dv_m = 2.0 * CRUISE_STAR_BY_ENGINE.get(fam, 30.0)
    dry = round(dry_lo + 0.25 * (dry_hi_w - dry_lo), 1)
    fuel = fuel_lo
    n_eng = int(max(cl_lo, min(cl_hi, float(g0.get("engines", 2) or 2))))
    prev_state = None
    rover = bot._design_rover_count()
    print(f"target={target_star} tgt={tgt and tgt['id']} g_birth={g_birth} "
          f"v_orb={v_orb_birth} dry_hi_w={dry_hi_w:.1f} midrange={dry:.1f} "
          f"hold={hold} n0={n_eng} rover={rover}")
    for pass_i in range(12):
        state = (dry, fuel, n_eng)
        if state == prev_state:
            print(f"pass{pass_i}: FROZEN {state} -> feasible break")
            break
        prev_state = state
        prop = fuel * FUEL_CAP_KG
        floor = bot._cluster_floor_dry(fam, n_eng, prop, rover) * 1.12
        if floor > dry_hi_w + 1.0:
            cls = 1.15 * bot._staged_fuel(
                dry, DESIGN_MISSION_DV_KMS, ue_fam, stages) / FUEL_CAP_KG
            fmin = max(fuel_lo, cls)
            if fuel > fmin + 0.011:
                fuel = round(max(fmin, fuel - 0.15), 2)
                print(f"pass{pass_i}: BUST floor={floor:.0f}>{dry_hi_w:.0f} "
                      f"-> fuel trim to {fuel} (cls_min {fmin:.3f})")
            elif n_eng > cl_lo:
                n_eng -= 1
                print(f"pass{pass_i}: BUST -> n down to {n_eng}")
            else:
                cls_hi = 1.15 * bot._staged_fuel(
                    dry_hi_w, DESIGN_MISSION_DV_KMS, ue_fam, stages) / FUEL_CAP_KG
                print(f"pass{pass_i}: BUST -> honest attempt cls_hi={cls_hi:.3f}")
                break
            continue
        dry_new = round(max(dry_lo + 0.25 * (dry_hi_w - dry_lo), floor), 1)
        cruise = bot._staged_fuel(dry_new, dv_m, ue_fam, stages) if dv_m > 0 else 0.0
        v7 = bot._worlds_land_ticket(
            target_star, dry_new, n_eng * thrust_fam, ue_fam, stages)
        asc = bot._surface_ticket(
            dry_new, v_orb_birth, n_eng * thrust_fam, g_birth, ue_fam, stages, "ascent")
        asm = bot._staged_fuel(dry_new, DESIGN_MISSION_DV_KMS, ue_fam, stages)
        mission_fuel = cruise + (v7[1][1] if v7 else 0.0) + (asc[1] if asc else 0.0)
        mission_fuel = max(mission_fuel, asm)
        need_frac = 1.15 * mission_fuel / FUEL_CAP_KG
        fuel_new = round(max(fuel_lo, min(fuel_hi, 3.4 * dry_new / FUEL_CAP_KG, need_frac)), 2)
        # TWR cluster
        want = None
        if g_birth > 0 and thrust_fam > 0:
            m_ign = dry_new + fuel_new * FUEL_CAP_KG + hold * HOLD_CAP_KG
            want = int((1.3 * m_ign * g_birth) // thrust_fam + 1)
        n_new = int(max(cl_lo, min(cl_hi, want if want else n_eng)))
        print(
            f"pass{pass_i}: state={state} floor={floor:.0f} dry={dry_new} "
            f"cruise={cruise:.0f} v7={'None' if v7 is None else round(v7[1][1], 0)} "
            f"asc={'None' if asc is None else round(asc[1], 0)} asm={asm:.0f} "
            f"need={need_frac:.3f} fuel={fuel_new} n={n_new} "
            f"arr_ok={v7 is not None}"
        )
        dry, fuel, n_eng = dry_new, fuel_new, n_new
        if v7 is not None:
            print(f"pass{pass_i}: bottom reached, arrival booked -> feasible break")
            break
    ue, _thrust, st = bot._design_basis(
        {"engine": fam, "engines": n_eng, "stages": stages}, "landing")
    dv = bot._staged_dv_kms(dry, fuel * FUEL_CAP_KG, ue, st)
    print(f"FINAL: dry={dry} fuel={fuel} n={n_eng} dv={dv:.3f}")


def _num(x, default=0.0):
    try:
        v = float(x)
        return v if v == v else default
    except (TypeError, ValueError):
        return default


if __name__ == "__main__":
    main()
