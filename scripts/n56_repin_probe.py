"""N56 re-pin measurement probe: the honest numbers of every scene the
class-floor party moved (each measured BEFORE any pin edit).

Sections:
  P1: design_channel byte-identity mother: the d0 + need_exact/keep.
  P2: evo_v2 ranked scenes: chem-evidence d0 (the family death), the
      ion-evidence candidate re-expression, the no-probe scene.
  P3: earth_launch: the search's found candidate (ff, tickets, T).
  P4: e3_dead_tail: the intra reserve's dv at frac 1.6 (class-legal?).
"""

from __future__ import annotations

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
    print(f"===== {name} =====")
    print(obj)


def main() -> None:
    from vnp_sim.units.my_bot import (
        DESIGN_MISSION_DV_KMS,
        ENGINE_THRUST_KN,
        FUEL_CAP_KG,
        Bot,
    )
    from vnp_sim.universe.genome import Genome
    from vnp_sim.universe.sim import SimState

    NTP = "nuclear-thermal"
    CHEM = "chemical"
    ION = "electric-ion"
    TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

    def _dv(bot, d):
        ue, _t, st = bot._design_basis(d, "landing")
        return bot._staged_dv_kms(
            float(d.get("dry_kg") or 0.0),
            float(d.get("fuel_frac") or 0.0) * FUEL_CAP_KG,
            ue, st,
        )

    # -------------------------------------------------- P1: design_channel
    sim = SimState.create(42)
    genome = Genome(
        engine_name=NTP, stages=4, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.6, hold_frac=2.0, engines=2, traits=dict(TRAITS),
    )
    sim.spawn_ship("M-1", "sol", "sol-p1", is_bot=False, genome=genome)
    mom = sim.ships["M-1"]
    mom.state = "ORBITING"
    mom.set_tanks(mom.fuel_cap_kg)
    mom.hold_kg = 350_000.0
    bot = Bot(ship_id=mom.id, intel=sim._intel, rng=None, genome=None)
    o = bot._norm(sim._bot_observation(mom))
    d0 = bot._child_design(o)
    need_exact, keep = bot._endowment_need(o, d0)
    sec("P1_design_channel_mother", {
        "d0": {k: d0.get(k) for k in ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
        "dv": round(_dv(bot, d0), 3),
        "need_exact": round(need_exact, 1), "keep": round(keep, 1),
        "endowment_ok_d0": bot._endowment_ok(o, d0),
    })

    # -------------------------------------------------- P2: evo_v2 scenes
    # the ranked-chem scene replica: NTP mother + proven CHEM probe
    def _evoscene(probe_fam=None, probe_stars=("sol", "barnard")):
        s = SimState.create(42)
        gmom = Genome(
            engine_name=NTP, stages=4, dry_kg=260_000.0, rover_count=2,
            fuel_frac=1.6, hold_frac=2.0, engines=2, traits=dict(TRAITS),
        )
        s.spawn_ship("M-1", "sol", "sol-p1", is_bot=False, genome=gmom)
        m = s.ships["M-1"]
        m.state = "ORBITING"
        m.set_tanks(m.fuel_cap_kg)
        m.hold_kg = 350_000.0
        if probe_fam:
            gp = Genome(
                engine_name=probe_fam, stages=4, dry_kg=260_000.0,
                rover_count=2, fuel_frac=1.6, hold_frac=2.0, engines=2,
                traits=dict(TRAITS),
            )
            s.spawn_ship("P-1", "sol", "sol-p2", is_bot=False, genome=gp)
            p = s.ships["P-1"]
            p.visited_stars = probe_stars
        b = Bot(ship_id=m.id, intel=s._intel, rng=None, genome=None)
        oo = b._norm(s._bot_observation(m))
        dd = b._child_design(oo)
        act = b.decide(s._bot_observation(m))
        star = b._viable_design(oo, dd)
        return {
            "d0": {k: dd.get(k) for k in ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
            "dv": round(_dv(b, dd), 3),
            "decide": None if not isinstance(act, dict) else
            {"type": act.get("type"),
             "design": None if not act.get("design") else
             {k: act["design"].get(k) for k in ("engine", "dry_kg", "fuel_frac", "engines")}},
            "search": None if star is None else
            {k: star.get(k) for k in ("engine", "dry_kg", "fuel_frac", "engines")},
        }

    sec("P2_chem_evidence", _evoscene(CHEM))
    sec("P2_ion_evidence", _evoscene(ION))
    sec("P2_no_probe", _evoscene())

    # -------------------------------------------------- P3: earth_launch
    os.environ.pop("VON_SOLAR_LEGACY", None)
    sim = SimState.create(seed=42)
    from vnp_sim.universe.bots import DeterministicRng
    from vnp_sim.universe.orbits import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )

    gearth = Genome(
        engine_name=NTP, stages=4, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=2.0, engines=2, traits=dict(TRAITS),
    )
    sim.spawn_ship("M-1", "sol", "sol-earth", is_bot=False, genome=gearth)
    mom_e = sim.ships["M-1"]
    mom_e.state = "ORBITING"
    mom_e.set_tanks(mom_e.fuel_cap_kg)
    bot = Bot(ship_id=mom_e.id, intel=sim._intel, rng=DeterministicRng(None), genome=None)
    o = bot._norm(sim._bot_observation(mom_e))
    d0 = bot._child_design(o)
    star = bot._viable_design(o, d0)
    from vnp_sim.units.my_bot import _ue_of

    g = surface_gravity_ms2(sim.planet("sol-earth"))
    v_orb = low_orbit_speed_ms(sim.planet("sol-earth"))
    thrust = ENGINE_THRUST_KN[NTP] * 1000.0 * star["engines"]
    land = bot._surface_ticket(star["dry_kg"], v_orb, thrust, g, _ue_of(NTP), 5, "landing")
    asc = bot._surface_ticket(star["dry_kg"], v_orb, thrust, g, _ue_of(NTP), 5, "ascent")
    sec("P3_earth_search", {
        "d0": {k: d0.get(k) for k in ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
        "star": {k: star.get(k) for k in ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
        "dv_star": round(_dv(bot, star), 3),
        "land": None if land is None else [round(land[0], 1), round(land[1], 1)],
        "asc": None if asc is None else [round(asc[0], 1), round(asc[1], 1)],
        "t_liftoff": round(thrust / ((star["dry_kg"] + (asc[1] if asc else 0.0)) * g), 3),
    })

    # -------------------------------------------------- P4: e3_dead_tail
    os.environ["VON_SOLAR_LEGACY"] = "1"
    sim = SimState.create(42)
    glh2 = Genome(
        engine_name=NTP, stages=4, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.6, hold_frac=2.0, engines=2, traits=dict(TRAITS),
        stage_tank_kinds=("LH2",) * 4,
    )
    sim.spawn_ship("M-1", "sol", "sol-p1", is_bot=False, genome=glh2)
    mom_l = sim.ships["M-1"]
    mom_l.state = "ORBITING"
    mom_l.set_tanks(mom_l.fuel_cap_kg)
    mom_l.hold_kg = 350_000.0
    bot = Bot(ship_id=mom_l.id, intel=sim._intel, rng=None, genome=None)
    o = bot._norm(sim._bot_observation(mom_l))
    d = bot._child_design(o)
    cls = 1.15 * bot._staged_fuel(
        float(d["dry_kg"]), DESIGN_MISSION_DV_KMS, _ue_of(d["engine"]),
        int(d.get("stages") or 1)) / FUEL_CAP_KG
    sec("P4_dead_tail_reserve", {
        "d": {k: d.get(k) for k in ("engine", "stages", "dry_kg", "fuel_frac", "engines")},
        "dv": round(_dv(bot, d), 3),
        "class_floor_frac": round(cls, 4), "fuel_hi": 1.6,
        "class_legal": _dv(bot, d) >= DESIGN_MISSION_DV_KMS,
    })
    print("\nPROBE COMPLETE")


if __name__ == "__main__":
    main()
