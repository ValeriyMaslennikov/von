"""PHASE 8 acceptance: the MANUAL loop -- the developer-agent plays the
probe's AI (instructions.md §58.5, «ИИ -- сам агент-разработчик»).

Modes:
    observe  -- fresh sim, N strides, dump the controlled ship's observation
                packet to stdout (and runs/ai/<id>/observation.json)
    decide   -- execute ONE decision envelope for a live ship (the envelope
                comes from --action or runs/ai/<id>/decision.json) through
                the SIM's own public action methods (one execution path)
    auto     -- N decision cycles of RuleBackend: the deterministic pilot
                flies, the runtime templates its thoughts -- the acceptance
                smoke for the summary panel

The sim kernel stays view-only for the AI. No wall clocks enter the kernel.

    PYTHONPATH=. python scripts/ai_manual_loop.py observe
    PYTHONPATH=. python scripts/ai_manual_loop.py decide --action '{...}'
    PYTHONPATH=. python scripts/ai_manual_loop.py auto --cycles 12
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import vnp_sim.universe.sim as simmod
from vnp_sim.ai.backend import RuleBackend
from vnp_sim.ai.manual import build_prompt_package, extract_envelope, load_system_prompt
from vnp_sim.ai.protocol import (
    build_observation,
    make_thought,
    parse_envelope,
    push_thought,
    ship_role,
)
from vnp_sim.ai.runtime import step as ai_step
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.sim import SimState

QUEUE = Path("runs/ai")
DECIDE_STRIDE = 3600  # one sim-hour per cycle: decisions stay observable


def _warp_budget() -> None:
    # NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
    # the sim never read (night-14 class: dead references); the REAL bounded-work
    # knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).

    simmod.WARP_MAX_DECIDE_ROUNDS = 4


def cmd_observe(args: argparse.Namespace) -> int:
    _warp_budget()
    sim = SimState.create(seed=20261211)
    sol = [p["id"] for p in sim.intel["planets"] if p["star_id"] == "sol"]
    ship = sim.spawn_ship("ai-1", "sol", sol[0], is_bot=False)
    sim.step(args.stride)
    obs = build_observation(sim, ship)
    d = QUEUE / ship.id
    d.mkdir(parents=True, exist_ok=True)
    (d / "observation.json").write_text(
        json.dumps(obs, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    if args.package:
        # The night-7 copy-paste bridge: print the PASTE-READY package
        # (the §58.3.4 prompt + the observation) and keep prompt.txt next
        # to observation.json -- one file, one copy, one chat paste.
        package = build_prompt_package(load_system_prompt(), obs)
        (d / "prompt.txt").write_text(package, encoding="utf-8")
        print(package)
        print(
            f"\n# paste-ready package: {d / 'prompt.txt'}", file=sys.stderr
        )
        return 0
    if args.strip:
        obs = {
            k: v for k, v in obs.items() if k in (
                "protocol", "tick", "years", "role", "ship", "genome",
                "tech_level", "last_result", "thoughts_recent", "memory",
            )
        }
    print(json.dumps(obs, ensure_ascii=False, indent=1))
    print(f"\n# full packet: {d / 'observation.json'}", file=sys.stderr)
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    _warp_budget()
    sim = SimState.create(seed=20261211)
    sol = [p["id"] for p in sim.intel["planets"] if p["star_id"] == "sol"]
    ship = sim.spawn_ship("ai-1", "sol", sol[0], is_bot=False)
    sim.step(args.stride)
    raw = args.action
    if not raw:
        dec = QUEUE / ship.id / "decision.json"
        raw = dec.read_text(encoding="utf-8")
    envelope = json.loads(raw)
    parsed = parse_envelope(envelope, ship_id=ship.id)
    action = parsed["action"]
    atype = None
    if action is not None:
        t = action["type"]
        # The SIM's own public methods: exactly what the bot dispatcher calls.
        if t == "deploy":
            sim.deploy(ship.id)
        elif t == "recall":
            sim.recall(ship.id, action.get("hold_kg"))
        elif t == "travel_to_planet":
            sim.travel_to_planet(ship.id, str(action.get("planet_id", "")))
        elif t == "build":
            sim.build_child(ship.id, design=action.get("design"))
        elif t == "refine":
            sim.refine(ship.id, action.get("kg"))
        elif t == "load_depot":
            sim.load_depot(ship.id, action.get("kg"))
        elif t == "jettison":
            sim.jettison(ship.id, action.get("kg"))
        else:
            print(f"refused by the loop harness: {t} (use the gateway run)", file=sys.stderr)
            return 2
        atype = action["type"]
    for th in parsed["thoughts"]:
        push_thought(ship, make_thought(sim.tick, ship.id, th["kind"], th["text"], atype))
    print(f"executed: {atype or 'hold-course'} -> last_result={ship.last_result}")
    for rec in ship.thoughts[-3:]:
        print(f"  [{rec['kind']}] {rec['text']}")
    return 0


def cmd_connect(args: argparse.Namespace) -> int:
    """Talk to the LIVE manual server (scripts/ai_manual_server.py) through
    runs/ai/<ship_id>/: print the current observation packet (--print) or
    deliver one decision envelope (--action JSON, --answer-file raw
    external-chat text, or runs/ai/<id>/decision.json).
    """
    ship_id = args.ship_id
    d = QUEUE / ship_id
    obs_path = d / "observation.json"
    if args.print:
        if not obs_path.exists():
            print("no observation yet: is the server running?", file=sys.stderr)
            return 2
        obs = json.loads(obs_path.read_text(encoding="utf-8"))
        print(
            json.dumps(
                {
                    "tick": obs.get("tick"),
                    "years": obs.get("years"),
                    "role": obs.get("role"),
                    "ship": obs.get("ship"),
                    "targets": obs.get("targets"),
                    "chain": obs.get("chain"),
                    "last_result": obs.get("last_result"),
                    "thoughts_recent": obs.get("thoughts_recent"),
                    "memory": obs.get("memory"),
                },
                ensure_ascii=False,
                indent=1,
            )
        )
        package = d / "prompt.txt"
        print(
            f"\n# copy-paste package (if the server is live): {package}",
            file=sys.stderr,
        )
        return 0
    if args.action:
        envelope = json.loads(args.action)
    elif args.answer_file:
        # The RAW external-chat reply (markdown fences, prose -- anything);
        # the envelope is extracted exactly like the server side does.
        raw = Path(args.answer_file).read_text(encoding="utf-8")
        envelope = extract_envelope(raw)
    else:
        dec = d / "decision.json"
        if not dec.exists():
            print(f"no decision yet at {dec}", file=sys.stderr)
            return 2
        envelope = json.loads(dec.read_text(encoding="utf-8"))
    parse_envelope(envelope, ship_id=ship_id)  # client-side pre-flight
    (d / "decision.json").write_text(
        json.dumps(envelope, ensure_ascii=False), encoding="utf-8"
    )
    print(f"delivered: {d / 'decision.json'}")
    return 0


def cmd_auto(args: argparse.Namespace) -> int:
    """The RULE smoke: N decision cycles of the demo pilot with thoughts."""
    _warp_budget()
    sim = SimState.create(seed=20261211)
    sol = [p["id"] for p in sim.intel["planets"] if p["star_id"] == "sol"]
    ship = sim.spawn_ship("ai-1", "sol", sol[0], is_bot=True, bot_class=DemoBot)
    backend = RuleBackend(ship.bot)
    for i in range(args.cycles):
        sim.step(args.stride)
        ai_step(sim, ship, backend)  # thoughts + counters (action untouched)
        last = ship.thoughts[-1] if ship.thoughts else None
        print(f"[{i + 1}] t={sim.tick} state={ship.state} "
              f"last_thought={(last or {}).get('text', '')[:90]}")
    print("--- the ring (newest last) ---")
    for rec in ship.thoughts[-6:]:
        print(f"  [{rec['kind']:8s}] {rec['text']}")
    print(f"counters: {json.dumps(ship.ai_counters, ensure_ascii=False)}")
    print(f"role: {ship_role(ship)}, thoughts in ring: {len(ship.thoughts)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_obs = sub.add_parser("observe", help="advance + dump the observation packet")
    p_obs.add_argument("--stride", type=int, default=DECIDE_STRIDE)
    p_obs.add_argument("--strip", action="store_true", help="short packet")
    p_obs.add_argument(
        "--package", action="store_true",
        help="print the PASTE-READY package (prompt + observation) and keep "
        "prompt.txt next to observation.json",
    )
    p_dec = sub.add_parser("decide", help="execute one decision envelope")
    p_dec.add_argument("--action", default=None)
    p_dec.add_argument("--stride", type=int, default=DECIDE_STRIDE)
    p_auto = sub.add_parser("auto", help="N cycles of RuleBackend with thoughts")
    p_auto.add_argument("--cycles", type=int, default=12)
    p_auto.add_argument("--stride", type=int, default=DECIDE_STRIDE)
    p_con = sub.add_parser("connect", help="talk to the LIVE manual server")
    p_con.add_argument("--ship-id", default="ai-1")
    p_con.add_argument("--action", default=None, help="one §58.3.2 envelope JSON")
    p_con.add_argument(
        "--answer-file", default=None,
        help="a RAW external-chat reply file (fences/prose tolerated; the "
        "envelope is extracted the same way the server side does)",
    )
    p_con.add_argument("--print", action="store_true", help="print the current observation")
    args = ap.parse_args()
    return {
        "observe": cmd_observe,
        "decide": cmd_decide,
        "auto": cmd_auto,
        "connect": cmd_connect,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
