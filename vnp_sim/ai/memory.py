"""The agent's long-term memory (§58.2 memory.py).

PHASE 8 scope: a FIXED skeleton the runtime reads/writes -- the evolution
of memory (what is inherited, mutated, pruned) is PHASE 9. The skeleton
keeps ONLY what the agent has actually seen (limited observability, §58.4):

- goals: the agent's declared plan stack (short strings);
- visited: the worlds the craft has been at (planet ids);
- refusals: the learned refusal ledger (reason -> count) -- "the fire the
  probe already put its hand into";
- notes: free-form facts the agent wrote to itself (<= 32 entries).

The memory lives on the ship (`Ship.ai_memory`, a plain dict) so it is
snapshotted with the fleet and offered back to the policy in every
observation packet. Nothing in the kernel reads it.
"""

from __future__ import annotations

from typing import Any

NOTES_LIMIT = 32
GOALS_LIMIT = 8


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


__all__ = [
    "GOALS_LIMIT",
    "NOTES_LIMIT",
    "add_note",
    "empty_memory",
    "ensure_memory",
    "remember_refusal",
    "remember_visit",
    "set_goal",
]
