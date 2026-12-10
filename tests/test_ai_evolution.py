"""PHASE 9 slice 1 (instructions.md §59): the EVOLUTION of the agent's
memory and the effectiveness verdict.

Pinned here: the pruned inheritance at build_child (§59.1), the
deterministic ai_fitness formula (§59.2), the refusal-streak degradation
flag (§59.3), and the gate discipline (closed gate = no ai_memory at all,
the fleet path byte-identical, golden safe).
"""

from __future__ import annotations

import vnp_sim.ai as ai_pkg
from vnp_sim.ai import memory as mem
from vnp_sim.ai import protocol as proto
from vnp_sim.ai import runtime as ai_runtime
from vnp_sim.universe import sim as sim_mod
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot


class _Stub:
    """A minimal ship stand-in: memory functions must not need the kernel."""

    def __init__(self, ship_id: str = "stub-1", dirty: bool = False):
        self.id = ship_id
        self.ai_memory = {
            "goals": ["добыть"] if dirty else [],
            "visited": ["sol-p1", "sol-p2", "sol-p3"] if dirty else ["sol-p1"],
            "refusals": (
                {f"r{i}": i + 1 for i in range(20)} if dirty else {}
            ),
            "notes": [f"note-{i}" for i in range(30)] if dirty else [],
        }
        self.children = 0


# ---------------- §59.1 pruned inheritance ----------------


def test_inheritance_transfers_pruned_memory() -> None:
    parent = _Stub("parent", dirty=True)
    child = _Stub("child")
    child.ai_memory = None  # the child starts with nothing
    mem.inherit_memory(parent, child)
    m = child.ai_memory
    assert m["visited"] == parent.ai_memory["visited"][: mem.GOALS_LIMIT * 4]
    assert len(m["refusals"]) == mem.INHERIT_REFUSALS_LIMIT
    # The kept refusals are the MOST FREQUENT ones (r19 has count 20).
    assert m["refusals"]["r19"] == 20 and "r0" not in m["refusals"]
    assert len(m["notes"]) == mem.INHERIT_NOTES_LIMIT
    assert m["notes"][-1] == "note-29"
    assert m["goals"] == []  # the child makes its own plans
    # The parent got the lineage note.
    assert any("child" in n for n in parent.ai_memory["notes"])


def test_inheritance_without_parent_memory_is_safe() -> None:
    child = _Stub("child")
    child.ai_memory = None
    parent = _Stub("parent")
    parent.ai_memory = None  # gate-closed parent: no memory at all
    out = mem.inherit_memory(parent, child)
    assert out == mem.ensure_memory(child)
    assert out["goals"] == [] and out["visited"] == []


def test_build_child_inherits_memory_under_gate(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    # Give the parent a seen world + a learned refusal, then land enough
    # cargo for a print (the sim's own verdict path decides the rest).
    mem.remember_visit(ship, "sol-p2")
    mem.remember_refusal(ship, "not_enough_fuel")
    # build_child prints FROM ORBIT (the night-6 acceptance path): a big
    # enough hold, the orbiting state. Each ATTEMPT draws a fresh mutation
    # (the sim redraws refused blueprints by design) -- so the test retries.
    ship.state = "ORBITING"
    ship.hold_kg = 2_000_000.0
    ok = False
    for _ in range(6):
        if sim.build_child(ship.id, design=None):
            ok = True
            break
    assert ok, "a printable mutation must come up within a few attempts"
    child_id = f"ai-1-c{ship.children}"
    child = sim.ships[child_id]
    m = getattr(child, "ai_memory", None)
    assert isinstance(m, dict) and "sol-p2" in m["visited"]
    assert m["refusals"].get("not_enough_fuel") == 1
    assert m["goals"] == []
    assert any("напечатан" in n for n in ship.ai_memory["notes"])


def test_closed_gate_build_child_writes_no_memory(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    ship.state = "ORBITING"
    ship.hold_kg = 2_000_000.0
    built = any(sim.build_child(ship.id, design=None) for _ in range(6))
    assert built
    child = sim.ships[f"ai-1-c{ship.children}"]
    # Gate closed: the memory stays the EMPTY dataclass default (no
    # inheritance happened) and the ring stays empty.
    assert child.ai_memory == {}
    assert not getattr(ship, "thoughts", [])


# ---------------- §59.2 the effectiveness verdict ----------------


def test_ai_fitness_monotonicity() -> None:
    a, b, c = _Stub("a"), _Stub("b"), _Stub("c")
    b.children = 2
    assert mem.ai_fitness(b) > mem.ai_fitness(a)
    # Refusals cost: same ship with a refusal ledger scores lower.
    c.ai_memory["refusals"] = {"not_enough_fuel": 5}
    assert mem.ai_fitness(a) > mem.ai_fitness(c)
    # Degradation costs 50.
    d = _Stub("d")
    d.ai_memory["degraded"] = True
    assert mem.ai_fitness(a) > mem.ai_fitness(d)
    # The busy-agent refinement: 500 decisions/5 refusals beats 12/5.
    busy, sloppy = _Stub("busy"), _Stub("sloppy")
    busy.ai_counters = {"total": 500}
    busy.ai_memory["refusals"] = {"x": 5}
    sloppy.ai_counters = {"total": 12}
    sloppy.ai_memory["refusals"] = {"x": 5}
    assert mem.ai_fitness(busy) > mem.ai_fitness(sloppy)


def test_agent_view_carries_fitness() -> None:
    ship = _Stub("stub-1")
    ship.state = "ORBITING"
    ship.thoughts = []
    view = proto.agent_view(ship)
    assert "ai_fitness" in view
    assert isinstance(view["ai_fitness"], float)


# ---------------- §59.3 degradation ----------------


def test_degradation_flag_and_thought(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    # Three refused cycles in a row: the runtime flags the agent.
    for last in ("not_enough_fuel", "nothing_to_refine", "not_landed"):
        obs = sim._bot_observation(ship)
        obs["last_result"] = last
        ai_runtime.record_decision(sim, ship, obs, None)
    assert ship.ai_memory["degraded"] is True
    texts = [t["text"] for t in ship.thoughts]
    assert any("Деградация" in t for t in texts)
    # An accepted cycle clears the flag (None = the world accepted it).
    obs = sim._bot_observation(ship)
    obs["last_result"] = None
    ai_runtime.record_decision(sim, ship, obs, None)
    assert ship.ai_memory["degraded"] is False
    # The verdict window never inflates the DECISIONS total (§58.7).
    assert ship.ai_counters["total"] == 4


def test_degradation_ignores_partial_streaks() -> None:
    ship = _Stub("d")
    ship.ai_counters = {}
    assert mem.check_degradation(ship, ["x", None]) is False
    assert mem.check_degradation(ship, ["x", "y", None]) is False
    assert mem.check_degradation(ship, ["x", "y", "z"]) is True
