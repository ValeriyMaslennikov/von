"""N55 probe 3: the EXACT failing-test replicas (call-for-call, so the
bot rng sits at the same position the tests see), with instrumentation
wrapped around the branch functions to explain each decision.

Tests replicated:
  - test_endowment_fuel_gap_mobilizes_the_hold (0.9x freeze)
  - test_deep_fuel_freeze_keeps_the_targeted_refine (0.6x freeze)
  - test_decide_proposes_the_ranked_family_build (evo_v2)

Instrumentation: wrappers on _endowment_ok / _viable_design /
_build_fuel_need / decide that record (gate inputs, verdict) per call.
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

TRACE: list = []


def wrap(cls) -> None:
    orig_ok = cls._endowment_ok
    orig_v = cls._viable_design
    orig_fn = cls._build_fuel_need

    def ok(self, o, design=None):
        r = orig_ok(self, o, design)
        need, keep = self._endowment_need(o, design)
        TRACE.append({
            "call": "_endowment_ok",
            "design": None if design is None else design.get("dry_kg"),
            "verdict": r, "need": need, "keep": keep,
            "fuel": o["ship"]["fuel"],
        })
        return r

    def v(self, o, d0):
        r = orig_v(self, o, d0)
        self.by_id.get(o["ship"]["planet"]) or {}
        TRACE.append({
            "call": "_viable_design",
            "d0_dry": d0.get("dry_kg"),
            "result": None if r is None else r.get("dry_kg"),
            "keep_ctx": o["ship"].get("landing_fuel"),
            "cap": o["ship"]["fuel_cap"],
        })
        return r

    def fn(self, o, design=None):
        r = orig_fn(self, o, design)
        TRACE.append({
            "call": "_build_fuel_need",
            "design": None if design is None else design.get("dry_kg"),
            "f_need": r,
        })
        return r

    cls._endowment_ok = ok
    cls._viable_design = v
    cls._build_fuel_need = fn


def main() -> None:
    from vnp_sim.units.my_bot import Bot
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    wrap(Bot)

    def _sim(seed: int = 42, bots: int = 0) -> SimState:
        sim = SimState.create(seed)
        for _ in range(bots):
            from vnp_sim.universe.bots.demo_bot import Bot as DemoBot

            sim.spawn_bot_ship(DemoBot)
        return sim

    def _freeze_state(sim, ship):
        bot = ship.bot
        bot.bad_targets = {
            pid: 99 for pid in bot.planet_ids if pid != ship.planet_id
        }
        o = bot._norm(sim._bot_observation(ship))
        need, keep = bot._endowment_need(o)
        f_min = max(need / 0.4, 1.5 * keep)
        build_cost = bot._child_build_cost(o)
        ship.set_tanks(min(ship.fuel_cap_kg, f_min * 0.9))
        ship.hold_kg = build_cost + (f_min - ship.fuel_kg) + 50_000.0
        return bot, o, f_min

    out = {}

    # --- test 1: the 0.9x freeze ---------------------------------------
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, o, f_min = _freeze_state(sim, ship)
    need, keep = bot._endowment_need(o)
    action = bot.decide(sim._bot_observation(ship))
    out["t1_0.9x"] = {
        "f_min": f_min, "need": need, "keep": keep,
        "action": None if not isinstance(action, dict) else
        {"type": action.get("type"), "kg": action.get("kg")},
        "trace_len": len(TRACE), "trace": list(TRACE),
    }
    TRACE.clear()

    # --- test 3: the 0.6x deep freeze -----------------------------------
    sim = _sim(seed=42, bots=0)
    sim.spawn_bot_ship(load_bot_class())
    ship = next(iter(sim.ships.values()))
    bot, _o, f_min = _freeze_state(sim, ship)
    ship.set_tanks(min(ship.fuel_cap_kg, 0.6 * f_min))
    o2 = bot._norm(sim._bot_observation(ship))
    ok_legacy = bot._endowment_ok(o2)
    action = bot.decide(sim._bot_observation(ship))
    out["t3_0.6x"] = {
        "f_min": f_min, "ok_legacy_asserted_not": ok_legacy,
        "action": None if not isinstance(action, dict) else
        {"type": action.get("type"), "kg": action.get("kg"),
         "design": None if not action.get("design") else {
             k: action["design"].get(k)
             for k in ("engine", "stages", "dry_kg", "fuel_frac", "engines")
         }},
        "trace_len": len(TRACE), "trace": list(TRACE),
    }
    TRACE.clear()

    # --- evo_v2: the ranked family build --------------------------------
    from vnp_sim.universe.genome import Genome

    NTP = "nuclear-thermal"
    CHEM = "chemical"
    TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

    def _spawn(sim, pid, ship_id, engine):
        genome = Genome(
            engine_name=engine, stages=4, dry_kg=260_000.0,
            rover_count=2, fuel_frac=1.6, hold_frac=2.0, engines=2,
            traits=dict(TRAITS),
        )
        sim.spawn_ship(ship_id, "sol", pid, is_bot=False, genome=genome)
        s = sim.ships[ship_id]
        s.state = "ORBITING"
        s.set_tanks(s.fuel_cap_kg)
        s.hold_kg = 350_000.0
        return s

    sim = _sim()
    mom = _spawn(sim, "sol-p1", "M-1", NTP)
    probe = _spawn(sim, "sol-p2", "CHEM-1", CHEM)
    probe.visited_stars = ("sol", "barnard")
    ebot = Bot(ship_id=mom.id, intel=sim._intel, rng=None, genome=None)
    action = ebot.decide(sim._bot_observation(mom))
    out["evo_v2"] = {
        "action": None if not isinstance(action, dict) else
        {"type": action.get("type"),
         "design": None if not action.get("design") else
         action["design"].get("engine")},
        "trace_len": len(TRACE), "trace": list(TRACE),
    }
    TRACE.clear()

    print(json.dumps(out, indent=1, default=str, ensure_ascii=False))


if __name__ == "__main__":
    main()
