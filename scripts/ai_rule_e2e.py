"""PHASE 8 acceptance (§58.8.2): the RULE backend over a LIVE 4-ship fleet,
25 sim-years, 0 BOT_ERROR, thoughts written on EVERY decision cycle, plus
the gateway's `agents` block captured from a real full_snapshot message.

Per instructions.md §58.8.2 the acceptance run must prove that the AI
runtime observes the deterministic pilots without touching them (the
action path stays byte-identical), and that the summary panel's data
source (the gateway `agents` block, §58.6) is live on a real snapshot.

    PYTHONPATH=. python scripts/ai_rule_e2e.py [years] [tag]
The evidence JSON is reports/AI-AGENTS-SNAPSHOT-<tag>.json (the tag
defaults to today's date -- a rerun never clobbers the frozen
2026-12-11 acceptance file).

Exit code 0 = PASS, 1 = FAIL.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

REPORTS = Path(__file__).resolve().parent.parent / "reports"

import vnp_sim.ai as ai_pkg  # noqa: E402

ai_pkg.AI_RUNTIME = True  # the owner gate, flipped in-process (env not needed)

import vnp_sim.universe.sim as simmod  # noqa: E402
from vnp_sim.ai import runtime as ai_runtime  # noqa: E402
from vnp_sim.gateway.server import SimSession  # noqa: E402

# NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
# the sim never read (night-14 class: dead references); the REAL bounded-work
# knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).
simmod.WARP_MAX_DECIDE_ROUNDS = 4

HOOK_STATS: dict[str, int] = {
    "calls": 0,
    "empty_ring_after_call": 0,
}


_record_original_ref = None


def _hooked_record(sim, ship, obs, action) -> None:
    """Wrap the RULE hook: every decision cycle MUST leave >= 1 thought."""
    assert _record_original_ref is not None
    before = list(getattr(ship, "thoughts", ()))
    _record_original_ref(sim, ship, obs, action)
    ring = list(getattr(ship, "thoughts", ()))
    HOOK_STATS["calls"] += 1
    if not ring:
        HOOK_STATS["empty_ring_after_call"] += 1
    elif len(ring) == len(before):
        # The ring is capped at 64; when full, the tail MUST still advance
        # (a new record evicts the oldest one).
        if ring[-1] == before[-1]:
            HOOK_STATS["empty_ring_after_call"] += 1


def main() -> int:
    years = float(sys.argv[1]) if len(sys.argv) > 1 else 25.0
    # Night 19 remainder: the evidence filename was a hardcoded date that
    # a rerun would silently CLOBBER (the frozen 2026-12-11 acceptance
    # JSON). The tag defaults to TODAY, so a rerun writes a fresh dated
    # file and the frozen evidence stays; pass an explicit tag to pin it.
    tag = sys.argv[2] if len(sys.argv) > 2 else date.today().isoformat()
    dest = REPORTS / f"AI-AGENTS-SNAPSHOT-{tag}.json"
    # Wrap once: point the sim's hook at our counting shim. The sim imports
    # `record_decision` from the module at call time, so patch the module
    # attribute and keep the original for the shim to call.
    global _record_original_ref
    _record_original_ref = ai_runtime.record_decision
    ai_runtime.record_decision = _hooked_record  # type: ignore[assignment]

    session = SimSession(
        seed=20261211,
        tps=60.0,
        bots=4,
        bot_module="vnp_sim.units.my_bot",
        runs_root=Path("/tmp/ai_rule_runs"),
    )
    sim = session.sim
    ticks = int(years * 525_600)
    stride = 500_000
    bot_errors: list[dict] = []
    while sim.tick < ticks:
        sim.step(min(stride, ticks - sim.tick))
        for ev in sim.drain_events():
            if ev.get("event") == "BOT_ERROR":
                bot_errors.append(ev)
    # The gateway evidence: a REAL full_snapshot message from the live
    # session, parsed, with the `agents` block saved for the report (§58.6).
    msg = json.loads(session.snapshot_msg())
    agents_block = msg.get("agents", [])
    out = {
        "date": date.today().isoformat(),
        "acceptance": "instructions.md §58.8.2 (RULE backend, live fleet)",
        "seed": 20261211,
        "bot_module": "vnp_sim.units.my_bot",
        "years": years,
        "ticks": sim.tick,
        "protocol_version": msg.get("protocol_version"),
        "snapshot_type": msg.get("type"),
        "ships": len(agents_block),
        "agents": agents_block,
        "hook_stats": dict(HOOK_STATS),
        "bot_errors": bot_errors,
    }
    dest.write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    # ---- verdict ----
    ok = True
    if bot_errors:
        ok = False
        print(f"FAIL: {len(bot_errors)} BOT_ERROR events: {bot_errors[:5]}")
    if HOOK_STATS["calls"] == 0:
        ok = False
        print("FAIL: the AI runtime hook never fired (no decision cycles)")
    if HOOK_STATS["empty_ring_after_call"]:
        ok = False
        print(
            f"FAIL: {HOOK_STATS['empty_ring_after_call']} decision cycles "
            "left the thought ring empty/stale (§58.8.2 breach)"
        )
    for a in agents_block:
        if not a.get("thoughts"):
            ok = False
            print(f"FAIL: agent {a.get('ship_id')} has no thoughts in the ring")
    counters_total = 0
    print(f"=== PHASE 8 RULE acceptance: {years:.0f} sim-years, seed 20261211 ===")
    for a in agents_block:
        ring = a.get("thoughts", [])
        counters_total += int(a.get("counters", {}).get("total", 0))
        last = a.get("current_thought") or {}
        print(
            f"{a.get('ship_id'):10s} {a.get('role'):14s} {a.get('state'):9s} "
            f"thoughts={len(ring):2d} decisions="
            f"{a.get('counters', {}).get('total', 0):4d} "
            f"last=[{last.get('kind', '')}] {str(last.get('text', ''))[:70]}"
        )
    print(
        f"hook_calls={HOOK_STATS['calls']} counters_total={counters_total} "
        f"bot_errors={len(bot_errors)} snapshot_type={msg.get('type')} "
        f"agents_block_ships={len(agents_block)}"
    )
    print(f"evidence: {dest.relative_to(REPORTS.parent)}")
    if counters_total != HOOK_STATS["calls"]:
        ok = False
        print(
            "FAIL: counters mismatch — every hook call must bump exactly one "
            "decision"
        )
    print("VERDICT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
