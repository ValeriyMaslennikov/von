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
- inherit_memory(parent, child, rng=...) -- SLICE 2 (§59.5): weighted
  memory mutations. The refusal ledger becomes FLOAT-WEIGHTED and mutates
  on the registered stream `genome:<child_id>mem`: each inherited refusal
  is wholly forgotten with probability FORGET_PROB; a survivor's weight
  decays by exp(-FORGET_LAMBDA) and jitters multiplicatively. Fresh
  refusals add 1.0 -- recent experience outweighs forgotten ancestry.
"""

from __future__ import annotations

import math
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
# Slice 2 (§59.5): the weighted-mutation constants. The ТЗ pins them here
# so the evolution of memory cannot be silently re-tuned.
FORGET_PROB = 0.35          # an inherited refusal is wholly forgotten
FORGET_LAMBDA = 0.18        # exponential weight decay per generation
WEIGHT_JITTER_SIGMA = 0.25  # multiplicative jitter on a surviving weight
MIN_WEIGHT = 0.05           # the floor: quieter entries are erased
# Slice 3 (§59.6): the agent SPECIALIZATION. The role is a stable lineage
# label (the panel and the future selection read it); it mutates 30% of
# the time so the lineages do not ossify. NEVER a physics input (I-1).
ROLE_INHERIT_PROB = 0.7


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
    """A refusal the agent EXPERIENCED itself: +1.0 to the float weight.

    Slice 2 (§59.5): the ledger is weighted, so an accumulated inherited
    weight must grow, never reset to an integer count (fresh experience
    stacks on top of the decayed ancestry, it does not overwrite it).
    """
    mem = ensure_memory(ship)
    key = str(reason)
    mem["refusals"][key] = round(float(mem["refusals"].get(key, 0.0)) + 1.0, 4)


EXPERIMENTS_LIMIT = 16


def remember_experiment(ship: Any, design: dict, verdict: Any, tick: int = 0) -> None:
    """§60: one TECHNOLOGY EXPERIMENT in the agent's memory.

    The agent proposed a build design, the world returned its verdict
    (None = accepted / a design_invalid:* reason / any other refusal) --
    the pair is what future design proposals learn from. The ledger tail
    is capped (EXPERIMENTS_LIMIT); the design is stored compactly (plain
    JSON-safe scalars only). Gate-gated at the call site; the kernel
    never reads this.
    """
    mem = ensure_memory(ship)
    if "experiments" not in mem or not isinstance(mem.get("experiments"), list):
        mem["experiments"] = []
    compact: dict[str, Any] = {}
    for k, v in (design or {}).items():
        if isinstance(v, (int, float, str, bool)):
            compact[str(k)] = v
    mem["experiments"].append(
        {"tick": int(tick), "design": compact, "verdict": verdict}
    )
    del mem["experiments"][: max(0, len(mem["experiments"]) - EXPERIMENTS_LIMIT)]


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


def inherit_memory(parent: Any, child: Any, rng: Any = None) -> dict[str, Any]:
    """§59.1/§59.5: the child's memory is a PRUNED, MUTATED copy of the
    parent's.

    Deterministic, honest, and evolving: only what the parent actually saw
    transfers; the child's goals start empty. Without `rng` (slice 1) the
    prune is deterministic -- byte-compatible with the accepted slice 1.
    With `rng` (slice 2, the registered stream `genome:<child_id>mem`) the
    refusal ledger becomes FLOAT-WEIGHTED and mutates: each entry is wholly
    forgotten with probability FORGET_PROB, a survivor's weight decays by
    exp(-FORGET_LAMBDA) and jitters multiplicatively, entries below
    MIN_WEIGHT are erased, the top-16 by WEIGHT pass on. The caps ARE the
    mutation -- every generation the inherited ledger narrows. Called from
    build_child ONLY under the AI runtime gate.
    """
    pmem = getattr(parent, "ai_memory", None)
    if not isinstance(pmem, dict):
        return ensure_memory(child)
    mem = ensure_memory(child)
    mem["visited"] = [str(p) for p in pmem.get("visited", [])][:GOALS_LIMIT * 4]
    refusals = dict(pmem.get("refusals", {}) or {})
    if rng is None:
        # Slice 1: the deterministic prune (count order), pinned by tests.
        top = sorted(refusals.items(), key=lambda kv: (-float(kv[1]), kv[0]))
        mem["refusals"] = dict(top[:INHERIT_REFUSALS_LIMIT])
        forgotten = 0
    else:
        # Slice 2 (§59.5): the weighted mutation on the registered stream.
        top = sorted(refusals.items(), key=lambda kv: (-float(kv[1]), kv[0]))
        mutated: dict[str, float] = {}
        forgotten = 0
        for key, weight in top[:INHERIT_REFUSALS_LIMIT]:
            if rng.random() < FORGET_PROB:
                forgotten += 1
                continue
            jitter = max(0.5, 1.0 + rng.uniform(-WEIGHT_JITTER_SIGMA, WEIGHT_JITTER_SIGMA))
            w = float(weight) * math.exp(-FORGET_LAMBDA) * jitter
            if w < MIN_WEIGHT:
                forgotten += 1
                continue
            mutated[key] = round(w, 2)
        mem["refusals"] = mutated
        mem["inherited_from"] = str(getattr(parent, "id", "?"))
    mem["notes"] = [str(n) for n in pmem.get("notes", [])][-INHERIT_NOTES_LIMIT:]
    mem["goals"] = []  # the child makes its own plans
    mem.setdefault("degraded", False)
    # Slice 3 (§59.6): the SPECIALIZATION. ONE draw after the refusal
    # mutations (the ТЗ pins the draw order), same registered stream. An
    # unspecialized parent starts the lineage by telemetry (no draw); a
    # specialized one passes the role with ROLE_INHERIT_PROB, else the
    # role mutates to the birth telemetry (or the NEXT role in ROLES when
    # the telemetry repeats the parent's -- a mutation must change).
    parent_role = pmem.get("role")
    if isinstance(parent_role, str) and parent_role:
        if rng is not None and rng.random() >= ROLE_INHERIT_PROB:
            from vnp_sim.ai.protocol import ROLES, ship_role

            birth_role = ship_role(child)
            if birth_role == parent_role:
                birth_role = ROLES[(ROLES.index(parent_role) + 1) % len(ROLES)]
            mem["role"] = birth_role
        else:
            mem["role"] = parent_role
    elif rng is not None:
        from vnp_sim.ai.protocol import ship_role

        mem["role"] = ship_role(child)
    if rng is None:
        add_note(parent, f"потомок {getattr(child, 'id', '?')} напечатан — память передана")
    else:
        add_note(
            parent,
            f"потомок {getattr(child, 'id', '?')} напечатан — "
            f"память передана с мутацией ({forgotten} отказов забыто)",
        )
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
    """Refused decisions / all decided actions (deterministic, 0..1).

    Slice 2 (§59.5): the ledger is float-weighted, so the numerator is the
    WEIGHT sum (an inherited refusal still counts, just decayed).
    """
    counters = getattr(ship, "ai_counters", {}) or {}
    total = int(counters.get("total", 0))
    refusals = float(sum((getattr(ship, "ai_memory", {}) or {}).get("refusals", {}).values()))
    if total <= 0:
        return 0.0
    return min(1.0, refusals / total)


def ai_fitness(ship: Any) -> float:
    """§59.3: the effectiveness verdict (PHASE 9's selection input).

    Deterministic from what the agent DID (counters) and SAW (memory):
    built children dominate, visited worlds reward, refusals and the
    degradation flag cost. Pure function of the ship's state.
    """
    children = int(getattr(ship, "children", 0) or 0)
    visits = len((getattr(ship, "ai_memory", {}) or {}).get("visited", []))
    refusals = float(sum((getattr(ship, "ai_memory", {}) or {}).get("refusals", {}).values()))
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
    "EXPERIMENTS_LIMIT",
    "FORGET_LAMBDA",
    "FORGET_PROB",
    "GOALS_LIMIT",
    "INHERIT_NOTES_LIMIT",
    "INHERIT_REFUSALS_LIMIT",
    "MIN_WEIGHT",
    "NOTES_LIMIT",
    "ROLE_INHERIT_PROB",
    "WEIGHT_JITTER_SIGMA",
    "add_note",
    "ai_fitness",
    "check_degradation",
    "empty_memory",
    "ensure_memory",
    "inherit_memory",
    "refusal_share",
    "remember_experiment",
    "remember_refusal",
    "remember_visit",
    "set_goal",
]
