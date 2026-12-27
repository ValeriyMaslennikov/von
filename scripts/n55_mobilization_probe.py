"""N55 mobilization-algebra probe (class C of the N52 ledger).

MEASURE BEFORE ANY EDIT (the night-52/53/54 discipline). The V-19 kernel
moved the observation's own-landing quote to the FLY book (canon 23.1 F3:
surface_burn_ticket_ignition on dry+hold+fuel), and the bot's endowment
algebra (the pulse k-transfer + the 1.5x parent keep) reads that field.
This probe dumps, for every red scene of the class-C/D corpus, the full
decision algebra state so each red can be classified honestly:

  bot defect  |  stale pin on a moved input  |  honest physical verdict.

Sections:
  A. design_channel pulse-wall mother (sol-p1, 260 t dry, 288 t tank,
     350 t hold): the pulse path internals, the exact tickets, the keep,
     V1-V6 predicate numbers, the search verdict, decide(), the ENV's own
     birth-gate numbers for the same design (the mirror contract), and
     whether the env accepts the build.
  B. birth_mobilization seed mother: the freeze fixture algebra at 0.9x /
     0.6x, a tank-fill sweep m in [0.30..1.05] x f_min with decide() and
     the search verdict at each fill (the freeze boundary under the fly
     book), the f_need reachability.
  C. evo_v2 ranked-family mother: same shape as A; decide() and the
     ranked design; the keep wall.
  D. the recall-gate scenes (mass_ledger 2x, rover_kind_seam, colony
     cycle): the refusal reason (ship.last_result), theta, tickets.
  E. engine_wear: the burn-duration bases (load form vs the ignition
     stack the kernel now charges).
  F. LIVE FLEET: does the full-endowment witness fleet REPLICATE under
     the moved algebra? (19 y, SHIP_BUILT count, proposals, refusals).
"""

from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

# Sections A-E mirror REGRESSION-BATTERY scenes: the battery runs on the
# LEGACY universe (tests/conftest.py), so the probe must too. Section F
# (the live fleet) runs on the REAL universe (the E-probe class) -- the
# flag flips back before its SimState.create.
os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEST", "1")

SECTIONS: dict[str, object] = {}


def sec(name: str, obj: object) -> None:
    SECTIONS[name] = obj
    print(f"\n===== {name} =====")
    print(json.dumps(obj, indent=1, default=str, ensure_ascii=False))


def main() -> None:
    from vnp_sim.units.my_bot import Bot
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.genome import Genome
    from vnp_sim.universe.orbits import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )
    from vnp_sim.universe.propulsion import (
        staged_fuel_for_dv,
        surface_burn_ticket,
        surface_burn_ticket_ignition,
    )
    from vnp_sim.universe.sim import SimState

    NTP = "nuclear-thermal"
    CHEM = "chemical"
    TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

    def _mother(sim, pid="sol-p1", ship_id="M-1", hold_kg=350_000.0,
                engine=NTP, stages=4, dry_kg=260_000.0, fuel_frac=1.6,
                hold_frac=2.0, engines=2):
        genome = Genome(
            engine_name=engine, stages=stages, dry_kg=dry_kg,
            rover_count=2, fuel_frac=fuel_frac, hold_frac=hold_frac,
            engines=engines, traits=dict(TRAITS),
        )
        sim.spawn_ship(ship_id, "sol", pid, is_bot=False, genome=genome)
        ship = sim.ships[ship_id]
        ship.state = "ORBITING"
        ship.set_tanks(ship.fuel_cap_kg)
        ship.hold_kg = hold_kg
        return ship

    def _bot(sim, ship):
        return Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)

    def algebra(bot, o, design=None):
        """Dump the endowment algebra for one observation."""
        need, keep = bot._endowment_need(o, design)
        d = {"need": need, "parent_keep": keep}
        if design is not None:
            landing = o["ship"].get("landing_fuel")
            d["landing_fuel_obs"] = landing
            ue, thrust, stages = bot._design_basis(design, "landing")
            d["basis"] = {"ue_kms": ue, "thrust_n": thrust, "stages": stages}
            birth = bot.by_id.get(o["ship"]["planet"]) or {}
            v_orb = birth.get("v_orb", 0.0)
            g = birth.get("g", 0.0)
            land = bot._surface_ticket(
                design.get("dry_kg", 0.0), v_orb, thrust, g, ue, stages,
                "landing",
            )
            asc = bot._design_ascent_ticket(
                design.get("dry_kg", 0.0), v_orb, g, design
            )
            d["child_land_ticket"] = land
            d["child_asc_ticket"] = asc
        return d

    # ------------------------------------------------------------------ A
    sim = SimState.create(42)
    mom = _mother(sim)
    bot = _bot(sim, mom)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    ship_o = o["ship"]
    birth = bot.by_id.get(o["ship"]["planet"]) or {}
    keep_wall = 1.5 * (ship_o.get("landing_fuel") or 0.0)
    a = {
        "d0": d0,
        "obs": {
            "fuel": ship_o["fuel"], "fuel_cap": ship_o["fuel_cap"],
            "hold": ship_o["hold"], "dry": bot.dry,
            "landing_fuel": ship_o.get("landing_fuel"),
            "ascent_fuel": ship_o.get("ascent_fuel"),
            "ascent_fuel_now": ship_o.get("ascent_fuel_now"),
            "launch_plan_asc": (ship_o.get("launch_plan") or {}).get(
                "ascent_fuel_kg"
            ) if isinstance(ship_o.get("launch_plan"), dict) else None,
        },
        "birth_world": {"g": birth.get("g"), "v_orb": birth.get("v_orb")},
        "pulse": algebra(bot, o),
        "exact_d0": algebra(bot, o, d0),
        "endowment_ok_legacy": bot._endowment_ok(o),
        "endowment_ok_d0": bot._endowment_ok(o, d0),
        "f_need_legacy": bot._build_fuel_need(o),
        "f_need_d0": bot._build_fuel_need(o, d0),
        "keep_wall_1_5x": keep_wall,
        "keep_wall_le_cap": keep_wall <= ship_o["fuel_cap"],
        "search": bot._viable_design(o, d0),
        "decide": bot.decide(sim._bot_observation(mom)),
        "build_cost_d0": bot._child_build_cost(o, d0),
    }
    # the ENV's own birth-gate basis for the same design (mirror contract)
    child_genome = sim.apply_design(mom, d0) if hasattr(sim, "apply_design") \
        else None
    planet = sim.planet(mom.planet_id)
    v_orb_ms = low_orbit_speed_ms(planet)
    g_ms2 = surface_gravity_ms2(planet)
    if child_genome is not None:
        from vnp_sim.universe.propulsion import engine as engine_spec

        if child_genome.is_stage_designed:
            spec = engine_spec(child_genome.stage_engines[-1])
            c_thrust = spec.thrust_n * child_genome.engines
            c_ue = spec.exhaust_velocity_ms
            c_stages = 1
        else:
            c_thrust = child_genome.thrust_kn * 1000.0
            c_ue = child_genome.ue_kms * 1000.0
            c_stages = child_genome.stages
        env_land = surface_burn_ticket(
            child_genome.dry_kg, v_orb_ms, c_thrust, g_ms2, c_ue, c_stages,
            phase="landing",
        )
        env_asc = surface_burn_ticket(
            child_genome.dry_kg, v_orb_ms, c_thrust, g_ms2, c_ue, c_stages,
            phase="ascent",
        )
        parent_keep_env = surface_burn_ticket(
            mom.dry_kg + mom.hold_kg, v_orb_ms, mom.thrust_n, g_ms2,
            mom.ue_ms * 1000.0 if hasattr(mom, "ue_ms") else 0.0,
            getattr(mom, "stages", 1), phase="landing",
        )
        # the mother's own FLY landing quote (the F3 basis)
        ue_p, thrust_p, stages_p = mom.surface_burn_params()
        mom_fly_land = surface_burn_ticket_ignition(
            mom.dry_kg + mom.hold_kg + mom.fuel_kg, v_orb_ms, thrust_p,
            g_ms2, ue_p, stages_p, phase="landing",
        )
        a["env_gate"] = {
            "child_dry": child_genome.dry_kg,
            "child_fuel_cap": child_genome.fuel_cap_kg,
            "env_child_land_load": env_land,
            "env_child_asc_load": env_asc,
            "env_parent_keep_load": parent_keep_env,
            "mom_fly_land": mom_fly_land,
            "endowment_40pct": 0.4 * mom.fuel_kg,
        }
        a["env_accepts_d0"] = sim.build_child(mom.id, design=dict(d0))
        a["mom_last_result"] = mom.last_result
    sec("A_design_channel_pulse_wall_mother", a)

    # ------------------------------------------------------------------ B
    sim = SimState.create(42)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bbot = ship.bot
    bbot.bad_targets = {pid: 99 for pid in bbot.planet_ids
                        if pid != ship.planet_id}
    o_full = bbot._norm(sim._bot_observation(ship))
    need, keep = bbot._endowment_need(o_full)
    f_min = max(need / 0.4, 1.5 * keep)
    build_cost = bbot._child_build_cost(o_full)
    b = {
        "mother": {
            "planet": ship.planet_id, "dry": ship.dry_kg,
            "fuel_cap": ship.fuel_cap_kg, "hold_cap": ship.hold_cap_kg,
        },
        "at_full": {
            "need": need, "keep": keep, "f_min": f_min,
            "build_cost": build_cost,
            "landing_fuel_obs": o_full["ship"].get("landing_fuel"),
            "endowment_ok": bbot._endowment_ok(o_full),
            "decide": None,
        },
    }
    b["at_full"]["decide"] = bbot.decide(sim._bot_observation(ship))
    sweep = []
    for m in (0.30, 0.45, 0.60, 0.75, 0.90, 1.00, 1.05):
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
        dstar = bbot._viable_design(o_m, d0_m)
        fn_d0 = bbot._build_fuel_need(o_m, d0_m)
        fn_leg = bbot._build_fuel_need(o_m)
        action = bbot.decide(sim._bot_observation(ship))
        env_ok = None
        if isinstance(action, dict) and action.get("type") == "build":
            env_ok = sim.build_child(ship.id, design=dict(action["design"]))
        sweep.append({
            "m": m, "fuel": ship.fuel_kg, "f_min_at_full": f_min_f,
            "need_m": bbot._endowment_need(o_m)[0],
            "keep_m": bbot._endowment_need(o_m)[1],
            "landing_obs_m": o_m["ship"].get("landing_fuel"),
            "endowment_ok": bbot._endowment_ok(o_m),
            "endowment_ok_d0": bbot._endowment_ok(o_m, d0_m),
            "f_need_d0": fn_d0, "f_need_legacy": fn_leg,
            "search": None if dstar is None else {
                "engine": dstar.get("engine"),
                "dry_kg": dstar.get("dry_kg"),
                "fuel_frac": dstar.get("fuel_frac"),
                "stages": dstar.get("stages"),
                "engines": dstar.get("engines"),
            },
            "decide": action if not isinstance(action, dict) else {
                "type": action.get("type"),
                "kg": action.get("kg"),
                "design": None if not action.get("design") else {
                    "engine": action["design"].get("engine"),
                    "dry_kg": action["design"].get("dry_kg"),
                    "fuel_frac": action["design"].get("fuel_frac"),
                },
            },
            "env_accepts": env_ok,
        })
    b["tank_sweep"] = sweep
    sec("B_birth_mobilization_freeze", b)

    # ------------------------------------------------------------------ C
    sim = SimState.create(42)
    mom = _mother(sim, ship_id="M-1")
    probe = _mother(sim, pid="sol-p2", ship_id="CHEM-1", engine=CHEM,
                    stages=3, dry_kg=140_000.0, fuel_frac=1.2)
    probe.visited_stars = ("sol", "barnard")
    cbot = _bot(sim, mom)
    o_c = cbot._norm(sim._bot_observation(mom))
    d0_c = cbot._child_design(o_c)
    c = {
        "ranked_d0_engine": d0_c.get("engine"),
        "decide": cbot.decide(sim._bot_observation(mom)),
        "keep_wall": 1.5 * (o_c["ship"].get("landing_fuel") or 0.0),
        "fuel_cap": o_c["ship"]["fuel_cap"],
        "search": cbot._viable_design(o_c, d0_c),
        "endowment_ok": cbot._endowment_ok(o_c),
    }
    sec("C_evo_v2_ranked_family", c)

    # ------------------------------------------------------------------ D
    # D1: mass_ledger kill-cycle recall
    sim = SimState.create(42)
    sim.spawn_ship("probe-01", "sol", "sol-p2", is_bot=True)
    ship = sim.ships["probe-01"]
    ship.set_tanks(ship.fuel_cap_kg)
    d1 = {"planet": ship.planet_id, "fuel": ship.fuel_kg,
          "fuel_cap": ship.fuel_cap_kg, "dry": ship.dry_kg,
          "deploy": sim.deploy(ship.id)}
    surface = sim.get_surface(ship.planet_id)
    from vnp_sim.universe.sim import rover_unit_id

    rid = rover_unit_id(ship.id)
    surface.units[rid].energy_kwh = 0.0
    sim.step()
    ok = sim.recall(ship.id)
    d1.update({
        "rover_alive": surface.units[rid].alive,
        "recall": ok, "last_result": ship.last_result,
        "fuel_after": ship.fuel_kg, "hold": ship.hold_kg,
    })
    if not ok:
        planet = sim.planet(ship.planet_id)
        v_orb_ms = low_orbit_speed_ms(planet)
        g_ms2 = surface_gravity_ms2(planet)
        ue_p, thrust_p, stages_p = ship.surface_burn_params()
        d1["asc_now_fly"] = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb_ms, thrust_p,
            g_ms2, ue_p, stages_p, phase="ascent",
        )
        d1["asc_load_worstbay"] = surface_burn_ticket(
            ship.dry_kg + ship.hold_cap_kg, v_orb_ms, thrust_p, g_ms2,
            ue_p, stages_p, phase="ascent",
        )
        d1["theta_bus"] = sim._burn_throttle(ship, ship.bus_stage_index)
    sec("D1_mass_ledger_kill_cycle_recall", d1)

    # D2: rover_kind_seam pin_e_f recall (designed D-4, 200 t/950 t stocks)
    sim = SimState.create(42)
    from tests.test_rover_kind_seam import _designed_ship, _spawn_rover

    ship = _designed_ship(sim, "D-4", ("storable", "storable"),
                          stocks=(200_000.0, 950_000.0))
    _spawn_rover(sim, ship)
    rid = rover_unit_id(ship.id)
    surface = sim.get_surface(ship.planet_id)
    surface.units[rid].fuel_kg = 7_000.0
    sim.drain_events()
    ok = sim.recall(ship.id)
    d2 = {"recall": ok, "last_result": ship.last_result,
          "fuel": ship.fuel_kg, "fuel_cap": ship.fuel_cap_kg,
          "dry": ship.dry_kg, "hold": ship.hold_kg,
          "stage_families": getattr(ship, "stage_families", None)}
    if not ok:
        planet = sim.planet(ship.planet_id)
        v_orb_ms = low_orbit_speed_ms(planet)
        g_ms2 = surface_gravity_ms2(planet)
        ue_p, thrust_p, stages_p = ship.surface_burn_params()
        d2["asc_now_fly"] = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb_ms, thrust_p,
            g_ms2, ue_p, stages_p, phase="ascent",
        )
        d2["theta_bus"] = sim._burn_throttle(ship, ship.bus_stage_index)
    sec("D2_rover_kind_seam_pump_back_recall", d2)

    # D3: the colony cycle (sol-p1 light world, 700 t depot gift)
    sim = SimState.create(42)
    sim.spawn_ship("s1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["s1"]
    surface = sim.get_surface(ship.planet_id)
    surface.stored_kg["metal_ore"] += 700_000.0
    d3 = {"deploy": sim.deploy(ship.id), "recall": sim.recall(ship.id),
          "fuel_after_recall": ship.fuel_kg,
          "fuel_cap": ship.fuel_cap_kg, "hold": ship.hold_kg}
    last = None
    for _ in range(12):
        ok = sim.build_child(ship.id)
        last = ship.last_result
        if ok:
            d3["build_ok"] = True
            break
    d3.setdefault("build_ok", False)
    d3["build_last_result"] = last
    sec("D3_colony_cycle", d3)

    # ------------------------------------------------------------------ E
    sim = SimState.create(42)
    sim.spawn_ship("probe-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["probe-1"]
    ship.engine_name = "nuclear-pulse"
    from vnp_sim.universe.propulsion import ENGINES

    ue_nom = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    stack = ship.dry_kg + ship.hold_kg
    planet = sim.planet(ship.planet_id)
    v_orb_ms = low_orbit_speed_ms(planet)
    g_ms2 = surface_gravity_ms2(planet)
    land = surface_burn_ticket(
        stack, v_orb_ms, ship.thrust_n, g_ms2, ue_nom, ship.stages,
        phase="landing",
    )
    pool_land = staged_fuel_for_dv(stack, land[0], ue_nom, ship.stages)
    t_load = land[0] * (stack + pool_land) / ship.thrust_n
    t_fly = land[0] * (stack + ship.fuel_kg) / ship.thrust_n
    e = {
        "stack_dry_hold": stack, "tank_fuel": ship.fuel_kg,
        "land_ticket": land, "pool_land": pool_land,
        "t_load_form_pinned_basis": t_load,
        "t_fly_full_tank_basis": t_fly,
        "engine_s_before": ship.engine_s,
    }
    e["deploy"] = sim.deploy("probe-1")
    e["engine_s_after_deploy"] = ship.engine_s
    e["recall"] = sim.recall("probe-1")
    e["engine_s_after_recall"] = ship.engine_s
    asc = surface_burn_ticket(
        stack, v_orb_ms, ship.thrust_n, g_ms2, ue_nom, ship.stages,
        phase="ascent",
    )
    pool_asc = staged_fuel_for_dv(stack, asc[0], ue_nom, ship.stages)
    e["asc_ticket"] = asc
    e["t_asc_load"] = asc[0] * (stack + pool_asc) / ship.thrust_n
    e["t_asc_fly"] = asc[0] * (stack + ship.fuel_kg) / ship.thrust_n
    sec("E_engine_wear_hours", e)

    # ------------------------------------------------------------------ F
    # LIVE FLEET replication under the moved algebra: the E-probe scenario
    # (3 my_bot probes at the REAL sol-earth, the full-tank endowment --
    # the N54-B kernel default), ~19 y through the REAL stepper (the
    # gateway polls the bots; the count that matters: SHIP_BUILT).
    os.environ.pop("VON_SOLAR_LEGACY", None)
    from collections import Counter

    from vnp_sim.universe.sim import SimState as _RealSim

    sim = _RealSim.create(seed=42)
    [sim.spawn_bot_ship(load_bot_class()) for _ in range(3)]

    def _drain(sim_):
        got = list(getattr(sim_, "pending", []))
        sim_.pending.clear()
        for surface_ in sim_.surfaces.values():
            got.extend(surface_._pending)
            surface_._pending.clear()
        return got

    events: list = []
    for _round in range(5):
        sim.step(2_000_000)
        events.extend(_drain(sim))
        for _ in range(400):
            sim.step(1)
        events.extend(_drain(sim))
    events.extend(_drain(sim))
    kinds = Counter(e.get("event", "?") for e in events)
    refusals = Counter(
        e.get("reason", "?") for e in events
        if e.get("event") == "ACTION_FAILED"
    )
    ship_states = {
        sid: {"state": s.state, "planet": s.planet_id,
              "children": len(getattr(s, "child_ids", []) or []),
              "fuel": round(s.fuel_kg, 1), "cap": round(s.fuel_cap_kg, 1)}
        for sid, s in sorted(sim.ships.items())
    }
    f = {
        "universe": "REAL (VON_SOLAR_LEGACY cleared)",
        "years": round(sim.tick / 525_600, 2),
        "ships_total": len(sim.ships),
        "event_kinds": dict(sorted(kinds.items())),
        "refusals": dict(sorted(refusals.items())),
        "ship_built": kinds.get("SHIP_BUILT", 0),
        "fleet": ship_states,
    }
    sec("F_live_fleet_replication_19y", f)


if __name__ == "__main__":
    main()
    print("\nPROBE COMPLETE")
