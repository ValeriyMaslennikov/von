"""PHASE 10 slice 1 (instructions.md §60): TECHNOLOGY EXPERIMENTS through
the AI protocol.

Pinned here: the design_guide in the observation (the same fields the
design validator clamps, gate-gated), the experiment ledger in the
agent's memory (design -> world verdict, chat path), and the chat
agent's refusal learning (the world's verdicts feed the §59.5 weights
like the RULE path's do).
"""

from __future__ import annotations

import json

import vnp_sim.ai as ai_pkg
from vnp_sim.ai import memory as mem
from vnp_sim.gateway.server import SimSession


def _session() -> SimSession:
    return SimSession(
        seed=20261211, tps=60.0, bots=1, bot_module="vnp_sim.units.my_bot",
        runs_root="/tmp/ai_exp_test",
    )


def _chat(s: SimSession, ship_id: str, design: dict) -> None:
    envelope = {
        "protocol": 1,
        "ship_id": ship_id,
        "thoughts": [{"kind": "plan", "text": "Эксперимент: дизайн"}],
        "action": {"type": "build", "design": design},
    }
    paste = "```json\n" + json.dumps(envelope, ensure_ascii=False) + "\n```"
    s.ai_chat_cmd(ship_id, paste)


# ---------------- design_guide ----------------


def test_observation_carries_design_guide_under_gate(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    from vnp_sim.ai.protocol import build_observation

    s = _session()
    ship = next(iter(s.sim.ships.values()))
    guide = build_observation(s.sim, ship)["design_guide"]
    # The fields mirror reproduction.apply_design's clamps.
    f = guide["fields"]
    assert f["stages"] == "1..5"
    # Cleanup 2026-12-17: the design_guide key was the "dry_kg_kg" typo and
    # the range drifted from genome.DRY_MAX; both fixed, pinned to the
    # canonical bound (mirror rule, see test_repo_hygiene).
    assert f["dry_kg"] == "100000..320000"
    assert f["rover_count"] == "1..4"
    assert set(f["traits"].keys()) >= {"boldness", "drive"}
    assert isinstance(f["engine"], list) and f["engine"]
    assert guide["last_verdict"] is None


def test_design_guide_absent_when_gate_closed(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", False)

    s = _session()
    ship = next(iter(s.sim.ships.values()))
    # The gate guards the CALLERS, but the guide itself is honest data --
    # the kernel observation (sim._bot_observation) never carries it.
    assert "design_guide" not in s.sim._bot_observation(ship)


# ---------------- the experiment ledger ----------------


def test_remember_experiment_appends_and_caps(monkeypatch) -> None:
    ship = type("S", (), {"ai_memory": {}})()
    for i in range(mem.EXPERIMENTS_LIMIT + 4):
        mem.remember_experiment(
            ship, {"engines": i + 1, "stages": 2}, f"design_invalid:x{i}", tick=i
        )
    exp = ship.ai_memory["experiments"]
    assert len(exp) == mem.EXPERIMENTS_LIMIT
    assert exp[-1]["verdict"] == f"design_invalid:x{mem.EXPERIMENTS_LIMIT + 3}"
    assert isinstance(exp[-1]["design"], dict)


def test_chat_build_with_design_records_experiment(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    ship = s.sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.hold_kg = 2_000_000.0
    _chat(s, ship_id, {"engines": 2, "stages": 3, "dry_kg": 250000.0})
    exp = ship.ai_memory.get("experiments", [])
    assert exp, "the experiment must land in the agent's memory"
    assert exp[-1]["design"].get("engines") == 2
    # The verdict is the world's honest answer (None = accepted or a
    # design refusal reason -- whatever the validator said).
    assert "verdict" in exp[-1]
    # The chat log tells the owner the experiment was recorded.
    st = s.ai_chats[ship_id]
    assert any("эксперимент записан" in e["text"] for e in st["log"])


def test_chat_refusal_feeds_memory_weights(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    s = _session()
    ship_id = next(iter(s.sim.ships))
    ship = s.sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.hold_kg = 2_000_000.0
    # A deliberately UNASSEMBLABLE blueprint: negative-budget hull.
    _chat(s, ship_id, {"dry_kg": 100000.0, "engines": 8, "stages": 5,
                       "rover_count": 4, "hold_frac": 2.0, "fuel_frac": 1.6})
    weights = ship.ai_memory.get("refusals", {})
    assert weights, "a refused experiment must be remembered as a refusal"
    assert any(k.startswith("design_invalid") for k in weights)
