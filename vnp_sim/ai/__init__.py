"""PHASE 8: the AI Runtime of the von Neumann probe (owner-gated).

instructions.md §58 (ЧАСТЬ XXVI) is the ТЗ this package implements:

- protocol.py -- the single source of the sim<->AI schemas
  (VON_AI_PROTOCOL = 1): observation packet, action envelope, thought
  records;
- backend.py -- PolicyBackend + RuleBackend (the deterministic fleet
  pilots, thoughts templated), ManualBackend (the file-queue loop: the
  owner or the developer-agent drives the probe WITHOUT an API key),
  ApiBackend (N25: the REAL OpenAI-compatible wire the gateway's
  auto-pilot loop drives with a NAMED session key; keys never live in
  this repo -- I-9);
- runtime.py -- the AgentRuntime glue: records thoughts + effectiveness
  counters on the ships, one hook inside the sim's bot polling;
- memory.py -- the agent's long-term memory skeleton (what the agent has
  SEEN; no future reads), the PHASE 9 evolution surface.

The firewall is non-negotiable (I-1, §34): the AI proposes through the
action envelope, the WORLD validates and executes by its own physics; a
refusal is protocol feedback (last_result), not an error. The runtime
writes thoughts ONLY under the gate (VON_AI_RUNTIME=1): with the gate
closed the fleet behavior is byte-identical (golden slice safe).
"""

from __future__ import annotations

import os

# Owner gate (PHASE 8): flip per run via VON_AI_RUNTIME=1. Read at import
# like the other engineering gates; tests may monkeypatch the attribute.
AI_RUNTIME: bool = os.environ.get("VON_AI_RUNTIME", "0") == "1"

# N60-B (canon §29.2): the VKL gate + the inheritance-policy axis of H2
# (PLAN P5-T04). VON_VKL=1 opens the Verified-Knowledge-Ledger machinery:
# the world-scars mirror, the policy-aware inheritance, the observation
# memory block and the bot's consultation of the inherited ledger. The
# gate CLOSED (default) = every path byte-identical. The policy is one of
# all | verified_only | all_with_mutation (the default mirrors the slice-2
# behavior the rng path already implements); the batch platform flips both
# via setattr-with-undo like the owner gates.
VKL: bool = os.environ.get("VON_VKL", "0") == "1"
INHERIT_POLICY: str = os.environ.get(
    "VON_INHERIT_POLICY", "all_with_mutation"
)
WORLD_SCAR_REASONS = ("cell_depleted", "no_yield", "no_ore")

__all__ = ["AI_RUNTIME", "INHERIT_POLICY", "VKL", "WORLD_SCAR_REASONS"]
