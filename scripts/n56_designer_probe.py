"""N56 designer probe (the direction-E party, canon 13 next task).

MEASURE BEFORE ANY EDIT (the night-52..55 discipline). The registered
leftover 24.4: the mission tickets V-19 compress the d0 fuel_frac below
the ASSEMBLY class floor (PROBE_MISSION_DV_KMS = 20 km/s, the env's own
delta_v_short gate) and the legacy/V6 failure falls into the search whose
DRY ladder only descends while cross-family/floor columns die on the
cluster floor. Sections:

  A_live:  the E-probe final fleet (real universe, 19 y): the d0 mission
           decomposition, the assembly floor frac, the V5/V6 pincer table,
           the full search-space walk with the per-V first-fail breakdown,
           the candidate at the assembly floor (all V gates + the ENV's
           own verdicts over 30 mutation redraws + the mother's gates).
  B_before: the BEFORE table of every standard designer scene (legacy +
           real): the d0, its staged dv, the assembly floor, the
           mission frac -- the differential base for the after-run.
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


NTP = "nuclear-thermal"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def main() -> None:
    from vnp_sim.units.my_bot import (
        DESIGN_MISSION_DV_KMS,
        DESIGN_MUTATION_SIGMA,
        DESIGN_TANK_DOWN_STEP,
        DESIGN_TANK_RUNGS,
        DESIGN_TANK_UP_STEP,
        FUEL_CAP_KG,
        Bot,
    )
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.genome import Genome
    from vnp_sim.universe.sim import SimState

    def _dv(bot, d):
        ue, _t, _st = bot._design_basis(d, "landing")
        return bot._staged_dv_kms(
            float(d.get("dry_kg") or 0.0),
            float(d.get("fuel_frac") or 0.0) * FUEL_CAP_KG,
            ue, int(d.get("stages") or 1),
        )

    def _assembly(bot, d):
        """The fuel/frac the ASSEMBLY class floor demands at the design's
        own dry/basis (the same staged inversion the mission uses)."""
        ue, _t, st = bot._design_basis(d, "landing")
        dry = float(d.get("dry_kg") or 0.0)
        if dry <= 0.0 or ue <= 0.0:
            return None
        f = bot._staged_fuel(dry, DESIGN_MISSION_DV_KMS, ue, st)
        return {"fuel_kg": f, "frac": round(f / FUEL_CAP_KG, 4)}

    def _gates(bot, o, cand, keep):
        """The V1-V6 walk for cand=(fam,n,phi,d) with the same ctx the
        search builds -- the per-gate FIRST-FAIL breakdown (read-only:
        the bot's own mirrors, same call order as _design_v)."""
        fam, n, phi, d = cand
        ship_o = o["ship"]
        birth = bot.by_id.get(ship_o["planet"]) or {}
        g = float(birth.get("g") or 0.0)
        v_orb = float(birth.get("v_orb") or 0.0)
        lim = bot.design_limits
        dry_hi = float(lim.get("dry_kg", [100000.0, 320000.0])[-1])
        rover = bot._design_rover_count()
        stages = int(o.get("_stages") or 1)
        ue, thrust, _ = bot._design_basis({"engine": fam, "engines": n, "stages": stages})
        out: list[str] = []
        floor = bot._cluster_floor_dry(fam, n, phi * FUEL_CAP_KG, rover) * 1.12
        if d + 1.0 < floor:
            out.append(f"V5_floor({floor:.0f})")
        if d > dry_hi + 1.0:
            out.append(f"V5_dry_hi({dry_hi:.0f})")
        land = bot._surface_ticket(d, v_orb, thrust, g, ue, stages, "landing")
        asc = bot._surface_ticket(d, v_orb, thrust, g, ue, stages, "ascent")
        if land is None or asc is None:
            out.append("V1V2_ticket_None")
        else:
            if asc[1] + 1e-9 > (1.0 - DESIGN_MUTATION_SIGMA) * phi * FUEL_CAP_KG:
                out.append(f"V2_asc({asc[1]:.0f})")
            need = 1.25 * land[1]
            if need > (1.0 - DESIGN_MUTATION_SIGMA) * phi * FUEL_CAP_KG:
                out.append(f"V4_endow({need:.0f})")
        from vnp_sim.units.my_bot import CHILD_FUEL_SHARE

        if land is not None:
            f_min = max(1.25 * land[1] / CHILD_FUEL_SHARE, 1.5 * keep)
            if f_min > ship_o["fuel_cap"]:
                out.append(f"V3_wall({f_min:.0f}>{ship_o['fuel_cap']:.0f})")
        dv = bot._staged_dv_kms(d, phi * FUEL_CAP_KG, ue, stages)
        if dv < DESIGN_MISSION_DV_KMS:
            out.append(f"V6_dv({dv:.2f})")
        return out or ["PASS"]

    # ---------------------------------------------------------------- A_live
    os.environ.pop("VON_SOLAR_LEGACY", None)
    sim = SimState.create(seed=42)
    [sim.spawn_bot_ship(load_bot_class()) for _ in range(3)]
    for _round in range(5):
        sim.step(2_000_000)
        for _ in range(400):
            sim.step(1)
    ship = next(iter(sim.ships.values()))
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    d0 = bot._child_design(o)
    ue_d0, thrust_d0, st_d0 = bot._design_basis(d0, "landing")
    birth = bot.by_id.get(o["ship"]["planet"]) or {}
    target_star = bot._child_target_star(o)
    # the mission decomposition (the designer's own pieces, same mirrors)
    from vnp_sim.units.my_bot import CRUISE_STAR_BY_ENGINE

    cruise_dv = 2.0 * CRUISE_STAR_BY_ENGINE.get(d0["engine"], 30.0)
    cruise_fuel = bot._staged_fuel(d0["dry_kg"], cruise_dv, ue_d0, st_d0)
    asc_birth = bot._surface_ticket(
        d0["dry_kg"], float(birth.get("v_orb") or 0.0), thrust_d0,
        float(birth.get("g") or 0.0), ue_d0, st_d0, "ascent",
    )
    v7 = bot._worlds_land_ticket(
        target_star, d0["dry_kg"], thrust_d0, ue_d0, st_d0,
    )
    asm = _assembly(bot, d0)
    keep_ctx = bot._own_birth_keep_kg(o, d0)
    need_d0, keep_d0 = bot._endowment_need(o, d0)
    a_live = {
        "ship": {"planet": o["ship"]["planet"], "fuel": o["ship"]["fuel"],
                 "hold": o["ship"]["hold"], "cap": o["ship"]["fuel_cap"],
                 "role": bot.role, "tech": o.get("tech_level"),
                 "unlock": {k: bool(v) for k, v in (o.get("tech_unlocked") or {}).items()}},
        "d0": d0, "d0_dv_kms": round(_dv(bot, d0), 3),
        "mission": {
            "target_star": target_star, "cruise_dv": cruise_dv,
            "cruise_fuel_kg": round(cruise_fuel, 1),
            "birth_ascent_kg": None if asc_birth is None else round(asc_birth[1], 1),
            "v7_arrival": None if v7 is None else
            [v7[0], round(v7[1][1], 1)],
            "mission_frac_1p15": round(
                1.15 * (cruise_fuel + (asc_birth[1] if asc_birth else 0.0)
                        + (v7[1][1] if v7 else 0.0)) / FUEL_CAP_KG, 4),
        },
        "assembly_floor": asm,
        "gates_mother": {
            "endowment_ok": bot._endowment_ok(o),
            "endowment_ok_d0": bot._endowment_ok(o, d0),
            "need_d0": round(need_d0, 1), "keep_d0": round(keep_d0, 1),
            "keep_ctx": round(keep_ctx, 1),
            "f_need_d0": bot._build_fuel_need(o, d0),
            "build_cost_d0": round(bot._child_build_cost(o, d0), 1),
        },
    }
    sec("A_live_state", a_live)

    # the search-space walk (the exact _viable_design grid), first-fail per
    # candidate, aggregated per (fam, phi) over n and the dry rungs
    from collections import Counter

    lim = bot.design_limits
    _dry_lo, dry_hi = lim.get("dry_kg", [100_000.0, 320_000.0])
    fuel_lo, fuel_hi = lim.get("fuel_frac", [0.35, 1.6])
    cl_lo = int(lim.get("engines", [1, 30])[0])
    cl_hi = int(lim.get("engines", [1, 30])[-1])
    stages = int(d0.get("stages") or 1)
    o_walk = dict(o)
    o_walk["_stages"] = stages
    ladder = [f for f in ("nuclear-pulse", "fusion", "nuclear-thermal",
                          "electric-ion", "chemical")
              if bot.tech_unlocked.get(f)]
    fams = [str(d0["engine"]), *(f for f in ladder if f != str(d0["engine"]))]
    n0 = int(d0.get("engines") or 1)
    n_ladder = list(dict.fromkeys(
        [n0, *sorted(range(cl_lo, cl_hi + 1), key=lambda k: (abs(k - n0), k))]
    ))
    phi0 = min(fuel_hi, max(fuel_lo, float(d0.get("fuel_frac") or fuel_lo)))
    phis = [phi0]
    for k in range(1, DESIGN_TANK_RUNGS + 1):
        phis.append(min(fuel_hi, phi0 * DESIGN_TANK_UP_STEP ** k))
        phis.append(max(fuel_lo, phi0 * DESIGN_TANK_DOWN_STEP ** k))
    phis = list(dict.fromkeys(round(p, 2) for p in phis))
    walk = {}
    any_pass = None
    for fam in fams:
        for n in n_ladder:
            for phi in phis:
                floor = bot._cluster_floor_dry(
                    fam, n, phi * FUEL_CAP_KG, bot._design_rover_count()
                ) * 1.12
                d = float(d0["dry_kg"])
                seen = set()
                fails = Counter()
                rungs = 0
                for _ in range(14):
                    key = round(d, 1)
                    if key not in seen:
                        seen.add(key)
                        rungs += 1
                        gates = _gates(bot, o_walk, (fam, n, phi, d), keep_ctx)
                        fails[gates[0] if len(gates) == 1 else "+".join(gates)] += 1
                        if gates == ["PASS"]:
                            any_pass = {"fam": fam, "n": n, "phi": phi, "d": round(d, 1)}
                            break
                    d_next = max(floor, round(d * 0.8, 1))
                    if d_next >= d:
                        break
                    d = d_next
                col = f"{fam}/n{n}/phi{phi:.2f}"
                walk[col] = {"rungs": rungs, "fails": dict(fails),
                             "start_below_floor": float(d0["dry_kg"]) + 1.0 < floor,
                             "floor": round(floor, 1)}
        if any_pass:
            break
    sec("A_search_walk", {
        "grid": {"fams": fams, "n_ladder": n_ladder[:6], "phis": phis,
                 "dry_start": d0["dry_kg"], "keep_ctx": round(keep_ctx, 1)},
        "first_pass": any_pass,
        "columns": walk,
    })

    # the candidate at the assembly floor: does the physics exist?
    asm_frac = round(max(
        float(d0["fuel_frac"]),
        min(fuel_hi, round(1.15 * asm["fuel_kg"] / FUEL_CAP_KG, 2)),
    ), 2)
    cand = dict(d0)
    cand["fuel_frac"] = asm_frac

    def _redraws(s, sh, design, n_draws=30):
        """The honest per-draw verdict distribution: the mother state is
        restored after every ACCEPT (an accepted birth drains the hold and
        spawns a child -- without the restore the later verdicts measure
        the drained mother, not the design)."""
        from collections import Counter as _C

        verdicts = _C()
        for _ in range(n_draws):
            _hold, _fuel, _kids_n = sh.hold_kg, sh.fuel_kg, sh.children
            ok = s.build_child(sh.id, design=dict(design))
            verdicts[sh.last_result if not ok else "ACCEPTED"] += 1
            if ok:
                # restore the mother and remove EVERY spawned child of this
                # draw so the next draw faces the identical state
                for k in [key for key in list(s.ships)
                          if key.startswith(sh.id + "-c")]:
                    s.ships.pop(k, None)
                sh.hold_kg, sh.fuel_kg, sh.children = _hold, _fuel, _kids_n
        return dict(verdicts)

    verdicts = _redraws(sim, ship, cand)
    sec("A_floor_candidate", {
        "candidate": {k: cand.get(k) for k in
                      ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
        "dv_kms": round(_dv(bot, cand), 3),
        "gates": _gates(bot, o_walk, (cand["engine"], int(cand.get("engines") or 1),
                                      asm_frac, float(cand["dry_kg"])), keep_ctx),
        "mother": {"endowment_ok": bot._endowment_ok(o, cand),
                   "f_need": bot._build_fuel_need(o, cand),
                   "build_cost": round(bot._child_build_cost(o, cand), 1),
                   "hold": o["ship"]["hold"]},
        "env_verdicts_30_redraws": verdicts,
    })

    # the V5/V6 pincer (NTP, n of d0, live dry): phi vs floor dry vs dv
    pincer = []
    for phi in (0.54, 0.6, 0.63, 0.675, 0.7, 0.84, 1.0, 1.05):
        floor = bot._cluster_floor_dry(
            d0["engine"], int(d0.get("engines") or 1), phi * FUEL_CAP_KG,
            bot._design_rover_count()) * 1.12
        pincer.append({
            "phi": phi,
            "floor_dry": round(floor, 1),
            "dv_at_d0_dry": round(bot._staged_dv_kms(
                float(d0["dry_kg"]), phi * FUEL_CAP_KG, ue_d0, st_d0), 2),
            "dv_at_floor_dry": round(bot._staged_dv_kms(
                floor, phi * FUEL_CAP_KG, ue_d0, st_d0), 2),
            "d0_dry": d0["dry_kg"], "dry_hi_wallet": round(dry_hi, 1),
        })
    sec("A_v5_v6_pincer", pincer)

    # the FLOOR-DRY candidate (what the fixed designer converges to): the
    # hull legally closes around the assembly tank, the class floor passes
    from vnp_sim.engineering.quality import production_waste_factor

    floor_dry = round(bot._cluster_floor_dry(
        str(cand["engine"]), int(cand.get("engines") or 1),
        asm_frac * FUEL_CAP_KG, bot._design_rover_count()) * 1.12, 1)
    cand2 = dict(cand)
    cand2["dry_kg"] = floor_dry
    verdicts2 = _redraws(sim, ship, cand2)
    sec("A_floor_dry_candidate", {
        "candidate": {k: cand2.get(k) for k in
                      ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
        "dv_kms": round(_dv(bot, cand2), 3),
        "gates": _gates(bot, o_walk, (cand2["engine"], int(cand2.get("engines") or 1),
                                      asm_frac, floor_dry), keep_ctx),
        "mother": {"endowment_ok": bot._endowment_ok(o, cand2),
                   "hold": o["ship"]["hold"],
                   "plant_wear": round(getattr(ship, "plant_wear", 0.0), 4),
                   "waste_factor": round(production_waste_factor(
                       getattr(ship, "plant_wear", 0.0)), 4),
                   "build_cost_est": round(floor_dry * 1.25, 1)},
        "env_verdicts_30_redraws": dict(verdicts2),
    })

    # ---------------------------------------------------------------- B_before
    def scene(name, legacy=True, role=None, mother_kwargs=None, seed_mothers=1):
        if legacy:
            os.environ["VON_SOLAR_LEGACY"] = "1"
        else:
            os.environ.pop("VON_SOLAR_LEGACY", None)
        s = SimState.create(42)
        if mother_kwargs is None:
            for _ in range(seed_mothers):
                s.spawn_bot_ship(load_bot_class())
            sh = next(iter(s.ships.values()))
            sh.set_tanks(sh.fuel_cap_kg)
        else:
            kw = dict(mother_kwargs)
            genome = Genome(
                engine_name=kw.get("engine", NTP),
                stages=kw.get("stages", 4),
                dry_kg=kw.get("dry_kg", 260_000.0),
                rover_count=2,
                fuel_frac=kw.get("fuel_frac", 1.6),
                hold_frac=kw.get("hold_frac", 2.0),
                engines=kw.get("engines", 2),
                traits=dict(TRAITS),
            )
            s.spawn_ship("M-1", "sol", kw.get("pid", "sol-p1"), is_bot=False,
                         genome=genome)
            sh = s.ships["M-1"]
            sh.state = "ORBITING"
            sh.set_tanks(min(sh.fuel_cap_kg, kw.get("fuel_kg", sh.fuel_cap_kg)))
            sh.hold_kg = kw.get("hold_kg", 350_000.0)
        b = sh.bot if sh.bot is not None else Bot(
            ship_id=sh.id, intel=s._intel, rng=None, genome=None)
        if role is not None:
            b.role = role
        oo = b._norm(s._bot_observation(sh))
        dd = b._child_design(oo)
        dv = _dv(b, dd)
        aa = _assembly(b, dd)
        ue_b, _tt, _ss = b._design_basis(dd, "landing")
        cruise = 2.0 * (CRUISE_STAR_BY_ENGINE.get(dd["engine"], 30.0) if b.role != "local"
                        else 0.0)
        out = {
            "scene": name, "legacy": legacy, "planet": oo["ship"]["planet"],
            "role": b.role, "hold_cap_wallet": round(
                float((b.genome0 or {}).get("hold_cap_kg", 200_000.0))
                * 0.95 / 1.25 / 1.1, 1),
            "d0": {k: dd.get(k) for k in
                   ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
            "d0_dv": round(dv, 3), "gate": DESIGN_MISSION_DV_KMS,
            "assembly_frac": None if aa is None else aa["frac"],
            "mission_frac_guess": round(
                1.15 * b._staged_fuel(float(dd["dry_kg"]), cruise, ue_b,
                                      int(dd.get("stages") or 1)) / FUEL_CAP_KG, 4)
            if cruise > 0 else None,
            "changes_under_fix": dv < DESIGN_MISSION_DV_KMS,
        }
        sec(f"B_{name}", out)

    scene("seed_fulltank_legacy", legacy=True)
    scene("seed_fulltank_real", legacy=False)
    scene("pulse_wall_mother", legacy=True, mother_kwargs=dict(
        pid="sol-p1", engine=NTP, stages=4, dry_kg=260_000.0,
        fuel_frac=1.6, fuel_kg=720_000.0, hold_kg=350_000.0, engines=2))
    scene("freeze_m09", legacy=True, mother_kwargs=dict(
        pid="sol-p2", engine=NTP, stages=4, dry_kg=260_000.0,
        fuel_frac=2.0, fuel_kg=311_430.9, hold_kg=368_557.7, engines=2))
    scene("local_role_mother", legacy=True, role="local")
    scene("local_role_real", legacy=False, role="local")

    print("\nPROBE COMPLETE")


if __name__ == "__main__":
    main()
