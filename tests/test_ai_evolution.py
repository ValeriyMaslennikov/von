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
    # Slice 2 (§59.5): the inherited refusal is a FLOAT weight on the
    # registered stream -- either forgotten (>p) or decayed into
    # [MIN_WEIGHT, 1.0*exp(-lambda)*jitter_max] (never an int count reset).
    w = m["refusals"].get("not_enough_fuel")
    assert w is None or (
        isinstance(w, float) and mem.MIN_WEIGHT <= w <= 1.1
    )
    assert m["goals"] == []
    assert m.get("inherited_from") == "ai-1"
    # The parent's note records the MUTATION (slice 2 wording).
    assert any("с мутацией" in n for n in ship.ai_memory["notes"])


def test_memory_mutation_is_deterministic_per_stream(monkeypatch) -> None:
    """§59.5.3: the same seed + child_id rebuilds byte-identical memory
    from the REGISTERED stream `genome:<child_id>mem` (invariant I-3)."""
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng

    rebuilt = []
    for _ in range(2):
        # A FRESH parent each run: inherit_memory appends the lineage note
        # to the parent's ledger, and the note tail is part of what the
        # next child inherits.
        parent = _Stub("parent", dirty=True)
        parent.ai_memory["notes"] = parent.ai_memory["notes"][-16:]
        child = _Stub("child")
        child.ai_memory = None
        rng = DeterministicRng(generator(stream_seed(20261211, "genome:child-1mem")))
        rebuilt.append(mem.inherit_memory(parent, child, rng=rng))
    assert rebuilt[0] == rebuilt[1]
    # Every surviving entry is a float weight BELOW its parent count
    # (exponential decay wins the jitter on most entries) or the entry is
    # gone (forgotten).
    parent_ref = _Stub("parent", dirty=True).ai_memory["refusals"]
    for key, w in rebuilt[0]["refusals"].items():
        assert isinstance(w, float)
        assert w < parent_ref[key]
    # visited transfers whole (§59.1: the parent REALLY was there).
    assert rebuilt[0]["visited"] == ["sol-p1", "sol-p2", "sol-p3"]
    assert rebuilt[0]["inherited_from"] == "parent"


def test_memory_mutation_forgets_and_keeps_order() -> None:
    """§59.5.2: over many streams the top-16-by-weight prune holds and the
    forgetting actually happens (the stochastic nature is exercised)."""
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng as DR

    parent = _Stub("parent", dirty=True)
    parent.ai_memory["notes"] = parent.ai_memory["notes"][-16:]
    top_by_weight = [
        k
        for k, _ in sorted(
            parent.ai_memory["refusals"].items(), key=lambda kv: -float(kv[1])
        )
    ][:6]
    forgotten_seen = False
    for i in range(20):
        child = _Stub(f"child-{i}")
        child.ai_memory = None
        rng = DR(generator(stream_seed(20261211 + i, f"genome:child-{i}mem")))
        m = mem.inherit_memory(parent, child, rng=rng)
        assert len(m["refusals"]) <= mem.INHERIT_REFUSALS_LIMIT
        # Whatever survives must come from the parent's strongest entries.
        for key in m["refusals"]:
            assert key in top_by_weight or parent.ai_memory["refusals"][key] >= 5
        if len(m["refusals"]) < mem.INHERIT_REFUSALS_LIMIT:
            forgotten_seen = True
    assert forgotten_seen, "FORGET_PROB=0.35 must forget entries across seeds"


def test_remember_refusal_accumulates_on_inherited_weight() -> None:
    """§59.5: a fresh refusal adds +1.0 to the decayed inherited weight --
    it must never reset the inheritance to an integer count."""
    ship = _Stub("ship")
    ship.ai_memory["refusals"] = {"not_enough_fuel": 0.66}
    mem.remember_refusal(ship, "not_enough_fuel")
    assert ship.ai_memory["refusals"]["not_enough_fuel"] == 1.66
    mem.remember_refusal(ship, "not_enough_fuel")
    assert ship.ai_memory["refusals"]["not_enough_fuel"] == 2.66


def test_ai_fitness_monotonic_on_float_weights() -> None:
    """§59.5.4: the verdict stays monotonic when the ledger is weighted."""
    light = _Stub("light")
    light.ai_memory["refusals"] = {"x": 0.5}
    heavy = _Stub("heavy")
    heavy.ai_memory["refusals"] = {"x": 5.0}
    assert mem.ai_fitness(light) > mem.ai_fitness(heavy)
    clean = _Stub("clean")
    assert mem.ai_fitness(clean) > mem.ai_fitness(light)


# ---------------- §59.6 agent specialization ----------------


def test_specialization_inherits_and_mutates() -> None:
    """§59.6.2: the KEEP draw is stream-reproducible; a mutation CHANGES
    the role; the first specialization of an unspecialized line is the
    birth telemetry."""
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng as DR

    parent = _Stub("parent")
    parent.ai_memory["role"] = "engineer"
    kept, mutated = [], []
    for i in range(40):
        child = _Stub(f"child-{i}")
        child.ai_memory = None
        rng = DR(generator(stream_seed(20261211 + i, f"genome:child-{i}mem")))
        m = mem.inherit_memory(parent, child, rng=rng)
        assert m["role"] in proto.ROLES
        if m["role"] == "engineer":
            kept.append(i)
        else:
            mutated.append(i)
            assert m["role"] != "engineer"  # a mutation must change
    assert kept and mutated, "ROLE_INHERIT_PROB=0.7 must show both outcomes"
    # The unspecialized parent: the child takes the birth telemetry
    # (a stub has no fuel -> quartermaster).
    plain = _Stub("plain")
    plain_child = _Stub("plain-child")
    plain_child.ai_memory = None
    rng = DR(generator(stream_seed(1, "genome:plain-childmem")))
    m = mem.inherit_memory(plain, plain_child, rng=rng)
    assert m["role"] == "quartermaster"


def test_agent_view_prefers_specialization() -> None:
    """§59.6.3: agent_view renders the memory role; the telemetry stays
    the fallback."""
    ship = _Stub("stub-1")
    ship.state = "ORBITING"
    ship.thoughts = []
    assert proto.agent_view(ship)["role"] == "quartermaster"  # telemetry
    ship.ai_memory["role"] = "explorer"
    assert proto.agent_view(ship)["role"] == "explorer"  # specialization


def test_evolution_report_ai_block_gate_discipline(monkeypatch) -> None:
    """The report's `ai` block exists ONLY under the gate (additive key,
    closed gate = byte-identical dict)."""
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    ship.state = "ORBITING"
    ship.hold_kg = 2_000_000.0
    assert any(sim.build_child(ship.id, design=None) for _ in range(6))

    # The flag is read at CALL time: closing it drops the key entirely.
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)
    assert "ai" not in sim.evolution_report()

    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    block = sim.evolution_report()["ai"]
    assert block["agents"] >= 1
    assert isinstance(block["specialization"], dict)
    assert block["fitness_best"] is not None
    assert block["lineage"] and "ai_fitness" in block["lineage"][0]
    assert "inherited_from" in block["lineage"][0]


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
