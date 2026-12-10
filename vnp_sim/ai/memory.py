"""The agent's long-term memory (§58.2 memory.py; PHASE 9 slice §59).

PHASE 8 scope: a FIXED skeleton the runtime reads/writes. PHASE 9 slice
(instructions.md §59) adds the evolution of that memory WITHOUT touching
the fleet path (I-1): memory is data the AI sees, never physics it drives.

- goals: the agent's declared plan stack (short strings);
- visited: the worlds the craft has been at (planet ids);
- refusals: the learned refusal ledger (reason -> count) -- "the fire the
  probe already put its hand into";
- notes: free-form facts the agent wrote to itself (<= 32 entries);
- degraded: the honest degradation flag (§59.4) -- 3 refusals in a row.

The memory lives on the ship (`Ship.ai_memory`, a plain dict) so it is
snapshotted with the fleet and offered back to the policy in every
observation packet. Nothing in the kernel reads it.

PHASE 9 additions (all gated by VON_AI_RUNTIME at the call sites):

- inherit_memory(parent, child): the PRUNED inheritance at build_child --
  the child starts with what the parent actually SAW (visited worlds, the
  learned refusals ledger, recent notes) and NO goals of its own;
- ai_fitness(ship): the deterministic effectiveness verdict (§59.3) from
  the counters and the memory -- the future selection input.
"""

from __future__ import annotations

from typing import Any

NOTES_LIMIT = 32
GOALS_LIMIT = 8
# The inheritance caps (§59.1): a child starts with a PRUNED copy, not the
# whole ledger -- the memory "mutates" in volume every generation.
INHERIT_REFUSALS_LIMIT = 16
INHERIT_NOTES_LIMIT = 16
# Degradation (§59.4): this many consecutive refused decisions flag the
# agent as degraded (an honest indicator, never a fleet-path change).
DEGRADATION_STREAK = 3
REFUSAL_PENALTY = 2.0
CHILDREN_REWARD = 100.0
VISIT_REWARD = 10.0
DEGRADED_PENALTY = 50.0


def empty_memory() -> dict[str, Any]:
    return {"goals": [], "visited": [], "refusals": {}, "notes": []}


def ensure_memory(ship: Any) -> dict[str, Any]:
    mem = getattr(ship, "ai_memory", None)
    if not isinstance(mem, dict):
        mem = empty_memory()
        ship.ai_memory = mem
    for key, default in empty_memory().items():
        mem.setdefault(key, default)
    return mem


def remember_visit(ship: Any, planet_id: str) -> None:
    mem = ensure_memory(ship)
    if planet_id and planet_id not in mem["visited"]:
        mem["visited"].append(str(planet_id))


def remember_refusal(ship: Any, reason: str) -> None:
    mem = ensure_memory(ship)
    key = str(reason)
    mem["refusals"][key] = int(mem["refusals"].get(key, 0)) + 1


def set_goal(ship: Any, goal: str) -> None:
    mem = ensure_memory(ship)
    goal = str(goal).strip()[:120]
    if goal:
        mem["goals"].append(goal)
        del mem["goals"][: len(mem["goals"]) - GOALS_LIMIT]


def add_note(ship: Any, note: str) -> None:
    mem = ensure_memory(ship)
    note = str(note).strip()[:160]
    if note:
        mem["notes"].append(note)
        del mem["notes"][: len(mem["notes"]) - NOTES_LIMIT]


def inherit_memory(parent: Any, child: Any) -> dict[str, Any]:
    """§59.1: the child's memory is a PRUNED copy of the parent's.

    Deterministic, RNG-free, and honest: only what the parent actually saw
    transfers; the child's goals start empty. The caps ARE the mutation --
    every generation the inherited ledger narrows (PHASE 9: volume
    mutation; weighted/policy mutation lands with the future evolution
    rung). Called from build_child ONLY under the AI runtime gate.
    """
    pmem = getattr(parent, "ai_memory", None)
    if not isinstance(pmem, dict):
        return ensure_memory(child)
    mem = ensure_memory(child)
    mem["visited"] = [str(p) for p in pmem.get("visited", [])][:GOALS_LIMIT * 4]
    refusals = dict(pmem.get("refusals", {}) or {})
    top = sorted(refusals.items(), key=lambda kv: (-int(kv[1]), kv[0]))
    mem["refusals"] = dict(top[:INHERIT_REFUSALS_LIMIT])
    mem["notes"] = [str(n) for n in pmem.get("notes", [])][-INHERIT_NOTES_LIMIT:]
    mem["goals"] = []  # the child makes its own plans
    mem.setdefault("degraded", False)
    add_note(parent, f"потомок {getattr(child, 'id', '?')} напечатан — память передана")
    return mem


def check_degradation(ship: Any, recent_results: list[Any]) -> bool:
    """§59.4: flag degradation when the last DEGRADATION_STREAK decided
    actions all came back refused. `recent_results` is the rolling window
    of the PREVIOUS cycles' verdicts (None = the world accepted it). The
    flag lives in ai_memory for the panel and the future policy; the fleet
    path is never touched (I-1)."""
    mem = ensure_memory(ship)
    tail = [r for r in recent_results[-DEGRADATION_STREAK:]]
    degraded = len(tail) == DEGRADATION_STREAK and all(tail)
    mem["degraded"] = bool(degraded)
    return degraded


def refusal_share(ship: Any) -> float:
    """Refused decisions / all decided actions (deterministic, 0..1)."""
    counters = getattr(ship, "ai_counters", {}) or {}
    total = int(counters.get("total", 0))
    refusals = int(sum((getattr(ship, "ai_memory", {}) or {}).get("refusals", {}).values()))
    if total <= 0:
        return 0.0
    return min(1.0, refusals / total)


def ai_fitness(ship: Any) -> float:
    """§59.3: the effectiveness verdict (PHASE 9's selection input).

    Deterministic from what the agent DID (counters) and SAW (memory):
    built children dominate, visited worlds reward, refusals and the
    degradation flag cost. Pure function of the ship's state.
    """
    counters = getattr(ship, "ai_counters", {}) or {}
    children = int(getattr(ship, "children", 0) or 0)
    visits = len((getattr(ship, "ai_memory", {}) or {}).get("visited", []))
    refusals = int(sum((getattr(ship, "ai_memory", {}) or {}).get("refusals", {}).values()))
    degraded = bool((getattr(ship, "ai_memory", {}) or {}).get("degraded", False))
    score = (
        CHILDREN_REWARD * children
        + VISIT_REWARD * visits
        - REFUSAL_PENALTY * refusals
        - DEGRADED_PENALTY * degraded
    )
    # The refusal SHARE refines the picture for busy agents: a probe that
    # decided 500 times with 5 refusals is healthier than a 12-decision
    # probe with the same 5 refusals.
    share = refusal_share(ship)
    score -= 100.0 * share
    return round(score, 2)


__all__ = [
    "DEGRADATION_STREAK",
    "GOALS_LIMIT",
    "INHERIT_NOTES_LIMIT",
    "INHERIT_REFUSALS_LIMIT",
    "NOTES_LIMIT",
    "add_note",
    "ai_fitness",
    "check_degradation",
    "empty_memory",
    "ensure_memory",
    "inherit_memory",
    "refusal_share",
    "remember_refusal",
    "remember_visit",
    "set_goal",
]
