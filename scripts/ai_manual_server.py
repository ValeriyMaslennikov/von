"""PHASE 8 (§58.5): the LIVE MANUAL server -- a persistent sim process the
external AI (developer-agent or the owner, no API key needed) drives
through the file queue.

One decision cycle:
  1. the sim advances `--stride` ticks (default: one sim-hour);
  2. `ai.runtime.step` builds the §58.3.1 observation and the ManualBackend
     writes runs/ai/<ship_id>/prompt.txt (the PASTE-READY package: the
     §58.3.4 prompt + the observation -- the night-7 copy-paste bridge)
     and observation.json, then waits up to --wait-seconds for
     decision.json (exact envelope) OR answer.txt (the RAW external-chat
     reply: markdown fences and prose are tolerated, the envelope is
     extracted automatically);
  3. no decision in the window (-1 = wait forever) = the honest skip (a
     reflect thought, the ship keeps its course -- §58.5, never a kernel
     error);
  4. the returned action runs through sim.dispatch_bot_action -- the SAME
     public execution path the fleet pilots use (no second physics, I-1).

THE OWNER'S COPY-PASTE LOOP (no API tokens):
  1. start this server;
  2. open runs/ai/<ship_id>/prompt.txt, copy ALL of it into the chat with
     the external neural network;
  3. copy its reply WHOLE (fences and prose are fine) into
     runs/ai/<ship_id>/answer.txt -- the server picks it up within a
     second and executes the action;
  4. the next cycle refreshes prompt.txt with the new observation.

The session log (runs/ai/<ship_id>/session.log) records every cycle: tick,
state, action, the sim's verdict -- the acceptance evidence for the report.

Client commands (second terminal):
    PYTHONPATH=. python scripts/ai_manual_loop.py connect --print
    PYTHONPATH=. python scripts/ai_manual_loop.py connect --action '{...}'
    PYTHONPATH=. python scripts/ai_manual_loop.py connect --answer-file answer.txt

    PYTHONPATH=. python scripts/ai_manual_server.py --cycles 8
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import vnp_sim.universe.sim as simmod
from vnp_sim.ai import backend as ai_backend
from vnp_sim.ai.backend import ManualBackend
from vnp_sim.ai.runtime import step as ai_step
from vnp_sim.universe.sim import SimState

QUEUE = Path("runs/ai")
DECIDE_STRIDE = 3600  # one sim-hour per cycle: decisions stay observable


def _warp_budget() -> None:
    # NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
    # the sim never read (night-14 class: dead references); the REAL bounded-work
    # knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).

    simmod.WARP_MAX_DECIDE_ROUNDS = 4


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=20261211)
    ap.add_argument("--ship-id", default="ai-1")
    ap.add_argument("--cycles", type=int, default=8, help="decision cycles to run")
    ap.add_argument("--stride", type=int, default=DECIDE_STRIDE, help="sim ticks per cycle")
    ap.add_argument(
        "--wait-seconds", type=float, default=300.0,
        help="how long each decision window stays open (-1 = wait forever; "
        "a real LLM answers in seconds; the file queue stays open longer "
        "for a human doing the copy-paste loop)",
    )
    args = ap.parse_args()
    _warp_budget()
    # The wait window lives in the backend module; widen it for humans
    # (-1 = unlimited: the copy-paste loop may take as long as it takes).
    ai_backend.MANUAL_TIMEOUT_S = (
        float("inf") if args.wait_seconds < 0 else float(args.wait_seconds)
    )

    sim = SimState.create(seed=args.seed)
    sol = [p["id"] for p in sim.intel["planets"] if p["star_id"] == "sol"]
    ship = sim.spawn_ship(args.ship_id, "sol", sol[0], is_bot=False)
    backend = ManualBackend(QUEUE)
    log_lines: list[str] = []
    log_path = QUEUE / ship.id / "session.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    print(
        f"MANUAL server live: seed={args.seed} ship={ship.id} "
        f"stride={args.stride}t wait={args.wait_seconds:.0f}s cycles={args.cycles}\n"
        f"queue: {log_path.parent.absolute()}\n"
        "--- РУЧНОЙ ЦИКЛ (копипаст, без токенов) ---\n"
        f"1. открой {log_path.parent.absolute()}/prompt.txt\n"
        "   и скопируй ВСЁ содержимое в чат с внешней нейросетью;\n"
        f"2. её ответ ЦЕЛИКОМ (можно с markdown) вставь в\n"
        f"   {log_path.parent.absolute()}/answer.txt --\n"
        "   сервер подхватит в течение секунды и исполнит команду;\n"
        "3. следующий цикл обновит prompt.txt новым наблюдением.\n"
        "(решение можно передать и точным JSON: decision.json или\n"
        " ai_manual_loop.py connect --action / --answer-file)",
        flush=True,
    )
    for i in range(1, args.cycles + 1):
        sim.step(args.stride)
        action = ai_step(sim, ship, backend)  # observation written, envelope validated
        if action:
            sim.dispatch_bot_action(ship.id, action)  # ONE public execution path
        verdict = ship.last_result
        last = ship.thoughts[-1] if ship.thoughts else {}
        line = (
            f"CYCLE {i:03d} t={sim.tick:>8d} {ship.state:9s} "
            f"fuel={ship.fuel_kg / 1000.0:8.1f}t hold={ship.hold_kg / 1000.0:9.1f}t "
            f"action={((action or {}).get('type') or 'hold-course'):16s} "
            f"verdict={verdict} | {(last or {}).get('text', '')[:64]}"
        )
        print(line, flush=True)
        log_lines.append(line)
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    summary = {
        "ship_id": ship.id,
        "cycles": args.cycles,
        "ticks": sim.tick,
        "years": round(sim.years, 4),
        "final_state": ship.state,
        "final_fuel_kg": round(ship.fuel_kg, 1),
        "final_hold_kg": round(ship.hold_kg, 1),
        "last_result": ship.last_result,
        "counters": dict(getattr(ship, "ai_counters", {}) or {}),
        "thoughts_in_ring": len(ship.thoughts),
        "log": log_lines[-10:],
    }
    (QUEUE / ship.id / "session_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"session done: {json.dumps(summary, ensure_ascii=False)[:180]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
