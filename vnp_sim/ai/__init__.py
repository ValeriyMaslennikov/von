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

__all__ = ["AI_RUNTIME"]
