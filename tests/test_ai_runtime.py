"""PHASE 8: the AI Runtime (vnp_sim/ai, owner gate VON_AI_RUNTIME).

The spec is instructions.md §58 (PART XXVI). These tests pin the protocol
schemas (§58.3), the backend behavior (§58.5), the runtime glue (§58.2)
and the gateway's additive agents block (§58.6). The kernel stays
view-only for the AI: no test lets an envelope write state directly.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import vnp_sim.ai as ai_pkg
from vnp_sim.ai import backend as ai_backend
from vnp_sim.ai import protocol as proto
from vnp_sim.ai import runtime as ai_runtime
from vnp_sim.universe import sim as sim_mod
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot


@pytest.fixture()
def ai_sim(monkeypatch):
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    return sim, ship


def _decide_once(sim, ship):
    obs = sim._bot_observation(ship)
    action = ship.bot.decide(obs)
    ai_runtime.record_decision(sim, ship, obs, action)
    return obs, action


# ---------------- protocol schemas (§58.3) ----------------


def test_observation_packet_carries_the_ai_blocks(ai_sim) -> None:
    sim, ship = ai_sim
    obs = proto.build_observation(sim, ship)
    assert obs["protocol"] == proto.VON_AI_PROTOCOL == 1
    assert obs["role"] in proto.ROLES
    assert obs["thoughts_recent"] == []
    # GEO-5 (night 63): the memory is no longer empty at spawn -- the
    # ship's geological KNOWLEDGE MAP is born with the ship (the spawn
    # survey recorded the home world's first-pass belief). The packet
    # carries exactly that record and the empty scaffolding -- nothing
    # else is invented.
    assert set(obs["memory"].keys()) == {
        "visited", "refusals", "notes", "goals", "geo_worlds",
    }
    assert ship.planet_id in obs["memory"]["geo_worlds"]
    assert obs["memory"]["visited"] == []
    assert obs["memory"]["notes"] == []
    # The packet is built on the Bot contract's public facts, not kernel
    # privacy: the ship block is the SAME dict the bots get.
    base = sim._bot_observation(ship)
    assert obs["ship"] == base["ship"]


def test_role_selection_by_telemetry(ai_sim) -> None:
    _sim, ship = ai_sim
    ship.state = "LANDED"
    assert proto.ship_role(ship) == "engineer"
    ship.state = "TRANSIT"
    ship.set_tanks(ship.fuel_cap_kg * 0.2)
    assert proto.ship_role(ship) == "quartermaster"
    ship.set_tanks(ship.fuel_cap_kg * 0.8)
    assert proto.ship_role(ship) == "explorer"


def test_envelope_round_trip_and_refusals() -> None:
    good = {
        "protocol": 1,
        "ship_id": "ai-1",
        "thoughts": [{"kind": "plan", "text": "иду на посадку"}],
        "action": {"type": "deploy"},
    }
    parsed = proto.parse_envelope(good, ship_id="ai-1")
    assert parsed["action"] == {"type": "deploy"}
    assert parsed["thoughts"][0]["kind"] == "plan"
    # action: null is the honest "hold course" marker.
    null = dict(good, action=None)
    assert proto.parse_envelope(null, ship_id="ai-1")["action"] is None
    # Foreign ship: refused (the envelope is per-craft).
    with pytest.raises(ValueError, match=r"ship_id"):
        proto.parse_envelope(good, ship_id="ai-2")
    # Unknown action: refused (the dispatcher would BOT_ERROR anyway).
    with pytest.raises(ValueError, match=r"action\.type"):
        proto.parse_envelope(dict(good, action={"type": "self_destruct"}))
    # Bad thought kind: refused.
    bad_kind = dict(good, thoughts=[{"kind": "dream", "text": "..."}])
    with pytest.raises(ValueError, match=r"kind"):
        proto.parse_envelope(bad_kind)
    # Wrong protocol: refused.
    with pytest.raises(ValueError, match=r"protocol"):
        proto.parse_envelope(dict(good, protocol=2))


def test_thought_text_is_truncated_and_kinds_checked() -> None:
    rec = proto.make_thought(5, "ai-1", "plan", "x" * 500)
    assert len(rec["text"]) == 200
    with pytest.raises(ValueError):
        proto.make_thought(5, "ai-1", "dream", "...")


def test_thought_ring_caps_at_64(ai_sim) -> None:
    _sim, ship = ai_sim
    for i in range(80):
        proto.push_thought(
            ship, proto.make_thought(i, ship.id, "perceive", f"t{i}")
        )
    assert len(ship.thoughts) == proto.THOUGHT_LIMIT == 64
    assert ship.thoughts[-1]["text"] == "t79"
    assert ship.thoughts[0]["text"] == "t16"


# ---------------- backends (§58.5) ----------------


def test_rule_backend_keeps_the_action_and_tells_why(ai_sim) -> None:
    sim, ship = ai_sim
    backend = ai_backend.RuleBackend(ship.bot)
    sim.step(sim_mod.DECIDE_EVERY_TICKS)
    obs = proto.build_observation(sim, ship)
    envelope = backend.decide(obs)
    parsed = proto.parse_envelope(envelope, ship_id=ship.id)
    action = parsed["action"]
    if action is not None:
        # The pilot's decision is returned UNCHANGED.
        assert action == ship.bot.decide(obs)
    kinds = [t["kind"] for t in parsed["thoughts"]]
    assert kinds[0] == "perceive"
    assert all(set(t) >= {"kind", "text"} for t in parsed["thoughts"])


def test_manual_backend_poller_and_timeout(ai_sim) -> None:
    sim, ship = ai_sim
    from vnp_sim.ai.protocol import build_observation

    obs = build_observation(sim, ship)
    # The poller path: the envelope comes from the queue, the file is
    # consumed (one decision per file).
    seen: list = []

    def poller(d) -> dict | None:
        seen.append(d)
        return {
            "protocol": 1,
            "ship_id": ship.id,
            "thoughts": [{"kind": "plan", "text": "сажусь"}],
            "action": {"type": "deploy"},
        }

    mb = ai_backend.ManualBackend("/tmp/ai-queue-test", poller=poller)
    env = mb.decide(obs)
    assert proto.parse_envelope(env, ship_id=ship.id)["action"] == {"type": "deploy"}
    assert seen and seen[0].name == ship.id


def test_api_backend_refuses_without_key() -> None:
    # N25 (TZ-AI-API): the stub became the REAL wire; the loud-refusal pin
    # survives the swap -- an entry with NO key value must fail LOCALLY
    # with a SAFE message (never a silent 401 round trip, never the key).
    ab = ai_backend.ApiBackend({"key": ""})
    with pytest.raises(ai_backend.ApiBackendError, match="ключ не задан"):
        ab.decide({})


# ---------------- runtime glue (§58.2, §58.7) ----------------


def test_record_decision_writes_thoughts_and_counters(ai_sim) -> None:
    sim, ship = ai_sim
    _obs, action = _decide_once(sim, ship)
    assert ship.thoughts, "the decision cycle must produce thoughts"
    assert ship.thoughts[0]["kind"] == "perceive"
    assert ship.ai_counters["total"] >= 1
    atype = (action or {}).get("type") or "none"
    assert ship.ai_counters["decisions"][atype] >= 1
    # The agent's memory remembers the world it is standing at.
    assert str(ship.planet_id) in ship.ai_memory["visited"]


def test_refusal_ledger_grows(ai_sim) -> None:
    sim, ship = ai_sim
    ship.last_result = "not_enough_fuel"
    obs = sim._bot_observation(ship)
    ai_runtime.record_decision(sim, ship, obs, None)
    assert ship.ai_memory["refusals"]["not_enough_fuel"] == 1


def test_step_converts_a_protocol_breach_into_a_reflect(ai_sim) -> None:
    sim, ship = ai_sim

    class Breach:
        def decide(self, obs):
            return {"protocol": 1, "ship_id": ship.id, "thoughts": [], "action": None}

    action = ai_runtime.step(sim, ship, Breach())
    assert action is None
    assert ship.thoughts[-1]["kind"] == "reflect"
    assert "протокол" in ship.thoughts[-1]["text"]
    assert ship.ai_counters["errors"]["protocol_breach"] == 1


def test_step_delivers_the_manual_action(ai_sim) -> None:
    sim, ship = ai_sim

    class LLM:
        def decide(self, obs):
            return {
                "protocol": 1,
                "ship_id": ship.id,
                "thoughts": [
                    {"kind": "perceive", "text": "орбита, топлива хватает"},
                    {"kind": "plan", "text": "сажусь добывать"},
                    {"kind": "act", "text": "deploy"},
                ],
                "action": {"type": "deploy"},
            }

    action = ai_runtime.step(sim, ship, LLM())
    assert action == {"type": "deploy"}
    kinds = [t["kind"] for t in ship.thoughts]
    assert kinds == ["perceive", "plan", "act"]
    assert ship.ai_counters["decisions"]["deploy"] == 1


# ---------------- the sim integration (closed gate = byte-identical) ----------------


def test_closed_gate_leaves_thoughts_empty() -> None:
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-0", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    assert ai_pkg.AI_RUNTIME is False
    sim.step(sim_mod.DECIDE_EVERY_TICKS * 2)
    assert ship.thoughts == []
    assert ship.ai_counters == {}
    # GEO-5 (night 63): the premise changed honestly -- the ship's
    # geological KNOWLEDGE MAP is born with the ship (the spawn survey
    # record; gate-independent bookkeeping: the gates govern the AI's
    # consultation of the ledger, never the ledger's existence). The
    # closed gate still leaves every AI-RUNTIME structure empty.
    assert set(ship.ai_memory.keys()) == {
        "visited", "refusals", "notes", "goals", "geo_worlds",
    }
    assert ship.ai_memory["visited"] == []
    assert ship.ai_memory["goals"] == []
    assert ship.planet_id in ship.ai_memory["geo_worlds"]


def test_open_gate_fills_the_ring_while_the_fleet_flies(ai_sim) -> None:
    sim, ship = ai_sim
    for _ in range(3):
        sim.step(sim_mod.DECIDE_EVERY_TICKS)
    assert len(ship.thoughts) >= 3
    assert all(t["ship_id"] == ship.id for t in ship.thoughts)


# ---------------- the gateway block (§58.6) ----------------


def test_gateway_agents_block_additive(ai_sim) -> None:
    sim, ship = ai_sim
    _decide_once(sim, ship)
    view = proto.agent_view(ship)
    assert view["ship_id"] == ship.id
    assert view["role"] in proto.ROLES
    assert view["current_thought"]["kind"] in proto.THOUGHT_KINDS
    assert len(view["thoughts"]) <= proto.THOUGHT_LIMIT
    # Gate closed: the block is an empty list (old clients see nothing).
    monkey_off = ai_pkg.AI_RUNTIME
    ai_pkg.AI_RUNTIME = False
    try:
        gw_view = proto.agent_view(ship)
        assert gw_view["thoughts"]  # the ship still carries the ring...
    finally:
        ai_pkg.AI_RUNTIME = monkey_off
    # ...but the GATEWAY suppresses the block when closed (server test):
    # _agents_block returns [] without reading anything.


# ---------------- night-2: one public execution path (§58) ----------------


def test_dispatcher_covers_the_full_action_vocabulary() -> None:
    """Every ACTION_TYPES entry resolves through dispatch_bot_action with no
    BOT_ERROR 'unknown action type' -- the AI protocol's vocabulary is the
    REAL Bot contract (drone_send, skim_belt, refine_propellant included;
    the earlier dispatch_drone/drone_action names are gone)."""
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"  # refit/repair paths want a landed craft
    for atype in proto.ACTION_TYPES:
        sim.dispatch_bot_action(ship.id, {"type": atype})
    errors = [e for e in sim.drain_events() if e.get("event") == "BOT_ERROR"]
    assert not errors, f"dispatcher refused protocol actions: {errors}"


def test_dispatcher_refuses_bad_and_unknown() -> None:
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    sim.dispatch_bot_action(ship.id, {"type": "hold_my_beer"})
    sim.dispatch_bot_action(ship.id, "not a dict")
    errors = [e for e in sim.drain_events() if e.get("event") == "BOT_ERROR"]
    assert len(errors) == 2
    assert "unknown action type" in errors[0]["error"]
    assert "bad action" in errors[1]["error"]


def test_drone_send_is_protocol_legal_and_executable() -> None:
    """my_bot's rover dispatch used to be ILLEGAL for the AI (the old
    vocabulary named dispatch_drone/drone_action). Now the envelope passes
    and the dispatcher runs the rover path."""
    envelope = {
        "protocol": 1,
        "ship_id": "ai-1",
        "thoughts": [{"kind": "act", "text": "ровер идёт сам"}],
        "action": {"type": "drone_send", "planet_id": "sol-p2"},
    }
    parsed = proto.parse_envelope(envelope, ship_id="ai-1")
    assert parsed["action"]["type"] == "drone_send"
    with pytest.raises(ValueError):
        proto.parse_envelope(
            {**envelope, "action": {"type": "dispatch_drone", "planet_id": "x"}},
            ship_id="ai-1",
        )


def test_manual_server_cycle_persistent_sim() -> None:
    """The LIVE manual loop (§58.5, night-2): the sim persists across
    cycles; the decision file is consumed per cycle; the action goes
    through dispatch_bot_action; a timeout cycle is an honest skip."""
    sim = sim_mod.SimState.create(seed=20261211)
    ship = sim.spawn_ship("ai-1", "sol", "sol-p1", is_bot=False)
    delivered: list[dict] = [
        {
            "protocol": 1,
            "ship_id": "ai-1",
            "thoughts": [
                {"kind": "perceive", "text": "Орбита: топливо полное."},
                {"kind": "plan", "text": "Сажусь добывать."},
                {"kind": "act", "text": "deploy"},
            ],
            "action": {"type": "deploy"},
            "rationale": "посадка",
        },
        # Cycle 2: no decision file -> the timeout reflect skip.
    ]

    def poller(queue_dir) -> dict | None:
        return delivered.pop(0) if delivered else None

    backend = ai_backend.ManualBackend(Path("/tmp/ai_server_test"), poller=poller)
    state_before = ship.state
    sim.step(600)
    action = ai_runtime.step(sim, ship, backend)
    assert action == {"type": "deploy"}
    sim.dispatch_bot_action(ship.id, action)
    assert ship.state == "LANDED" and state_before == "ORBITING"
    sim.step(600)
    action2 = ai_runtime.step(sim, ship, backend)
    assert action2 is None
    kinds = [t["kind"] for t in ship.thoughts]
    assert "reflect" in kinds  # the timeout skip is visible on the panel
    assert not delivered  # the queue was drained exactly once
