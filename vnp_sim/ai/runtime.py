"""The AgentRuntime (§58.2): the glue between the sim's decision cadence
and the policy backends.

Two entry points, both gated by vnp_sim.ai.AI_RUNTIME:

- `record_decision(sim, ship, obs, action)` -- the RULE path. Called by
  the sim's bot polling RIGHT AFTER the deterministic pilot chose its
  action: the runtime templates the thoughts (backend.RuleBackend logic),
  appends them to the ship's ring, remembers the refusal ledger and
  advances the effectiveness counters. The ACTION IS NOT TOUCHED: the
  fleet path stays byte-identical.
- `AgentRuntime.step(ship, backend)` -- the MANUAL path. Builds the
  observation, asks the backend, validates the envelope, writes the
  thoughts, and returns the action dict for the caller to execute (the
  caller executes through the SAME sim action dispatch the bots use --
  one execution path, no second physics).

Effectiveness counters (§58.7) live on `Ship.ai_counters`: decisions,
refusals by reason, actions by type. They are the PHASE 9 fitness input.
"""

from __future__ import annotations

from typing import Any

from vnp_sim.ai import memory as mem
from vnp_sim.ai.protocol import (
    make_thought,
    parse_envelope,
    push_thought,
    ship_role,
)


def _bump_counters(
    ship: Any, kind: str, key: str, bump_total: bool = True
) -> dict[str, Any]:
    counters = getattr(ship, "ai_counters", None)
    if counters is None:
        counters = {}
        ship.ai_counters = counters
    table = counters.setdefault(kind, {})
    table[key] = int(table.get(key, 0)) + 1
    if bump_total:
        # `total` counts DECISIONS (§58.7); auxiliary tables (the verdict
        # window) must not inflate it.
        counters["total"] = int(counters.get("total", 0)) + 1
    return counters


def record_decision(
    sim: Any, ship: Any, obs: dict[str, Any], action: dict[str, Any] | None
) -> None:
    """RULE path: template the deterministic pilot's decision into thoughts.

    The refusal ledger is remembered BEFORE the action runs (last_result
    still carries the PREVIOUS cycle's verdict) -- the honest "why" is the
    decision the pilot made despite/with that feedback.
    """
    last = obs.get("last_result")
    if last:
        mem.remember_refusal(ship, str(last))
    mem.remember_visit(ship, str(ship.planet_id))
    from vnp_sim.ai.backend import rule_thoughts

    thoughts, _rationale = rule_thoughts(obs, action)
    tick = int(getattr(sim, "tick", 0))
    atype = (action or {}).get("type")
    for t in thoughts:
        push_thought(ship, make_thought(tick, ship.id, t["kind"], t["text"], atype))
    _bump_counters(ship, "decisions", atype or "none")
    # PHASE 9 (§59.4): the rolling verdict window + the degradation flag.
    # A refused streak is honest data for the panel and the future policy;
    # the fleet path itself is never touched (I-1).
    counters = _bump_counters(ship, "verdicts", str(last) if last else "accepted", bump_total=False)
    window = counters.setdefault("recent", [])
    window.append(str(last) if last else None)
    del window[: max(0, len(window) - mem.DEGRADATION_STREAK)]
    # N60-B (canon §29.1): the agent-side scar mirror -- under the VKL
    # gate the runtime records (a) the bot's learned dead-wells set and
    # (b) the world binding of a DURABLE mining refusal, into the ship's
    # own ai_memory (data the agent sees; the kernel never reads it).
    from vnp_sim.ai import VKL

    if VKL:
        mem.mirror_world_scars(ship, getattr(ship, "bot", None), last)
    if mem.check_degradation(ship, window):
        push_thought(
            ship,
            make_thought(
                tick,
                ship.id,
                "reflect",
                f"Деградация: {mem.DEGRADATION_STREAK} отказа подряд — "
                "пересматриваю план, топливо/завод в приоритете.",
            ),
        )


def step(sim: Any, ship: Any, backend: Any) -> dict[str, Any] | None:
    """MANUAL/API path: observe -> backend -> validate -> thoughts -> action.

    Returns the action dict (or None when the backend skipped the cycle);
    the CALLER executes it through the sim's own action dispatch. A
    protocol breach in the envelope becomes a reflect thought, never a
    kernel crash (the firewall works for a misbehaving AI too).
    """
    from vnp_sim.ai.protocol import build_observation

    obs = build_observation(sim, ship)
    try:
        envelope = backend.decide(obs)
    except Exception as exc:  # the backend is OUTSIDE the kernel firewall
        # N31-C (C4-8): the thought carries the backend's OWN honest
        # message (a timeout's seconds, the HTTP status, the parse breach)
        # -- the class name alone left the owner blind to the cause.
        msg = str(exc) or type(exc).__name__
        if len(msg) > 160:  # keep the ring bounded on foreign exceptions
            msg = msg[:157] + "..."
        push_thought(
            ship,
            make_thought(
                int(sim.tick), ship.id, "reflect",
                f"Бэкенд недоступен: {type(exc).__name__}: {msg}. "
                "Держу текущий курс.",
            ),
        )
        _bump_counters(ship, "errors", type(exc).__name__)
        return None
    ship_id = ship.id
    try:
        parsed = parse_envelope(envelope, ship_id=ship_id)
    except ValueError as exc:
        push_thought(
            ship,
            make_thought(
                int(sim.tick), ship_id, "reflect",
                f"Конверт нарушает протокол: {exc}. Действие отброшено.",
            ),
        )
        _bump_counters(ship, "errors", "protocol_breach")
        return None
    tick = int(getattr(sim, "tick", 0))
    atype = (parsed["action"] or {}).get("type")
    for t in parsed["thoughts"]:
        push_thought(ship, make_thought(tick, ship_id, t["kind"], t["text"], atype))
    _bump_counters(ship, "decisions", atype or "none")
    mem.remember_visit(ship, str(ship.planet_id))
    return parsed["action"]


__all__ = ["record_decision", "ship_role", "step"]
