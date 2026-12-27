"""N55 follow-up probe: the exact red-scene replicas that the main probe
approximated (self-anchored, the N54 methodology).

Sections:
  D1b: the mass_ledger kill-cycle EXACT replica (DemoBot ship, the full
       kill_deployed_rover loop) with the refusal reason at every recall.
  F2:  the live-fleet replication blocker: at the E-probe final state
       (ceres, lean tank) -- the bot's proposed d0, its staged dv on the
       bot basis, and the ENV's verdict over N mutation redraws (which
       refusal class dominates, the knife-edge question).
  B2:  the birth_mobilization 0.9x/0.6x freeze: the EXACT decide() and
       the branch-by-branch explanation (why None / why build), plus the
       search's V3 keep vs the design-branch keep (the consistency
       contract the probe A/B found broken).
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

SECTIONS: dict[str, object] = {}


def sec(name: str, obj: object) -> None:
    SECTIONS[name] = obj
    print(f"\n===== {name} =====")
    print(json.dumps(obj, indent=1, default=str, ensure_ascii=False))


def main() -> None:
    from collections import Counter

    from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
    from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR
    from vnp_sim.universe.sim import SimState, rover_unit_id

    # ---------------------------------------------------------------- D1b
    sim = SimState.create(42)
    sim.spawn_bot_ship(DemoBot)
    ship = next(iter(sim.ships.values()))
    from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG

    DRONE_TOTAL_DRY_KG * BUILD_LOSS_FACTOR
    trace: list = []

    def kill_deployed_rover(idx: int) -> None:
        surface = sim.get_surface(ship.planet_id)
        rover = surface.units[rover_unit_id(ship.id)]
        rover.energy_kwh = 0.0
        sim.step()
        trace.append({
            "i": idx, "rover_alive": surface.units[rover_unit_id(ship.id)].alive,
            "recall": None, "last_result": None,
        })
        ok = sim.recall(ship.id)
        trace[-1]["recall"] = ok
        trace[-1]["last_result"] = ship.last_result
        trace[-1]["fuel"] = round(ship.fuel_kg, 1)
        trace[-1]["hold"] = round(ship.hold_kg, 1)

    i = 0
    while ship.rover_slots > 0:
        dep = sim.deploy(ship.id)
        trace.append({"i": i, "deploy": dep,
                      "deploy_fail": ship.last_result if not dep else None,
                      "fuel": round(ship.fuel_kg, 1)})
        if not dep:
            break
        kill_deployed_rover(i)
        i += 1
        if i > 8:
            break
    d1b = {"slots": ship.rover_slots, "trace": trace}
    sec("D1b_mass_ledger_kill_cycle_exact", d1b)

    # ---------------------------------------------------------------- F2
    os.environ.pop("VON_SOLAR_LEGACY", None)
    from vnp_sim.universe.bots import load_bot_class

    sim = SimState.create(seed=42)
    [sim.spawn_bot_ship(load_bot_class()) for _ in range(3)]
    for _round in range(5):
        sim.step(2_000_000)
        for _ in range(400):
            sim.step(1)
    # the first ship at its final state: what does the bot propose?
    ship = next(iter(sim.ships.values()))
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    d0 = bot._child_design(o)
    from vnp_sim.units.my_bot import DESIGN_MISSION_DV_KMS, FUEL_CAP_KG

    bot_dv = bot._staged_dv_kms(
        d0.get("dry_kg", 0.0), d0.get("fuel_frac", 1.0) * FUEL_CAP_KG,
        bot._design_basis(d0, "landing")[0], d0.get("stages", 1),
    )
    # the env's own assembly verdict over redraws
    verdicts: Counter = Counter()
    action = bot.decide(sim._bot_observation(ship))
    proposed = action.get("design") if isinstance(action, dict) else None
    design = dict(proposed) if proposed else dict(d0)
    for _ in range(30):
        ok = sim.build_child(ship.id, design=design)
        verdicts[ship.last_result if not ok else "ACCEPTED"] += 1
    # the bot's V6 dv for the PROPOSED design
    bot_dv_prop = bot._staged_dv_kms(
        design.get("dry_kg", 0.0), design.get("fuel_frac", 1.0) * FUEL_CAP_KG,
        bot._design_basis(design, "landing")[0], design.get("stages", 1),
    )
    f2 = {
        "ship_state": {"state": ship.state, "planet": ship.planet_id,
                       "fuel": round(ship.fuel_kg, 1),
                       "hold": round(ship.hold_kg, 1)},
        "d0": d0, "bot_dv_d0": bot_dv, "gate": DESIGN_MISSION_DV_KMS,
        "decide_action": (
            None if not isinstance(action, dict)
            else {"type": action.get("type"),
                  "design": None if not action.get("design") else {
                      k: action["design"].get(k)
                      for k in ("engine", "stages", "dry_kg", "fuel_frac",
                               "engines")
                  }}
        ),
        "proposed_design": design if proposed else None,
        "bot_dv_proposed": bot_dv_prop,
        "env_verdicts_30_redraws": dict(verdicts),
    }
    sec("F2_live_fleet_build_blocker", f2)

    # ---------------------------------------------------------------- B2
    os.environ["VON_SOLAR_LEGACY"] = "1"
    sim = SimState.create(42)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bbot = ship.bot
    bbot.bad_targets = {pid: 99 for pid in bbot.planet_ids
                        if pid != ship.planet_id}
    o_full = bbot._norm(sim._bot_observation(ship))
    need, keep = bbot._endowment_need(o_full)
    max(need / 0.4, 1.5 * keep)
    out = {}
    for m in (0.9, 0.6):
        sim = SimState.create(42)
        sim.spawn_bot_ship(load_bot_class())
        ship = next(iter(sim.ships.values()))
        bbot = ship.bot
        bbot.bad_targets = {pid: 99 for pid in bbot.planet_ids
                            if pid != ship.planet_id}
        o_f = bbot._norm(sim._bot_observation(ship))
        need_f, keep_f = bbot._endowment_need(o_f)
        f_min_f = max(need_f / 0.4, 1.5 * keep_f)
        ship.set_tanks(min(ship.fuel_cap_kg, m * f_min_f))
        ship.hold_kg = (
            bbot._child_build_cost(o_f) + (f_min_f - ship.fuel_kg) + 50_000.0
        )
        o_m = bbot._norm(sim._bot_observation(ship))
        d0_m = bbot._child_design(o_m)
        # the branch ladder, exactly as decide() walks it
        legacy_keep = o_m["ship"].get("landing_fuel")
        d_keep = bbot._endowment_need(o_m, d0_m)[1]
        ctx_keep = None
        birth = bbot.by_id.get(o_m["ship"]["planet"]) or {}
        if birth.get("g", 0.0) > 0 and birth.get("v_orb", 0.0) > 0:
            ctx_keep = legacy_keep  # _viable_design's ctx keep source
        out[f"m{m}"] = {
            "fuel": round(ship.fuel_kg, 1),
            "hold": round(ship.hold_kg, 1),
            "d0": {k: d0_m.get(k) for k in
                   ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
            "legacy_gate": {
                "need": bbot._endowment_need(o_m)[0],
                "keep_raw_fly": legacy_keep,
                "ok": bbot._endowment_ok(o_m),
            },
            "design_gate": {
                "keep_postbuild": d_keep,
                "ok_d0": bbot._endowment_ok(o_m, d0_m),
            },
            "search_v3": {
                "keep_ctx": ctx_keep,
                "wall_1_5x": 1.5 * (ctx_keep or 0.0),
                "cap": o_m["ship"]["fuel_cap"],
                "wall_blocks_all": 1.5 * (ctx_keep or 0.0)
                > o_m["ship"]["fuel_cap"],
                "result": bbot._viable_design(o_m, d0_m),
            },
            "f_need": {
                "legacy": bbot._build_fuel_need(o_m),
                "d0": bbot._build_fuel_need(o_m, d0_m),
            },
            "decide": bbot.decide(sim._bot_observation(ship)),
        }
    sec("B2_freeze_branch_ladder", out)


if __name__ == "__main__":
    main()
    print("\nPROBE2 COMPLETE")
