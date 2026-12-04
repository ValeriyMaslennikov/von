# ADR-003: LLM brain providers — one interface, two backends

- **Status:** accepted 2026-11-29 (owner approved the survey amendments)
- **References:** PLAN.md §4.5, §5; docs/survey_2026-11.md §1–§2 (verified
  2026-11-29); spec §6.4 (LLMs emit structured proposals, never truth)

## Context

Units' brains come from two OpenAI-compatible sources: the cloud Z.ai GLM API
(strong/cheap tiers under a hard $20/month budget, invariant I-9) and a local
llama.cpp `llama-server` zoo of small instruct models (0.5–4B Q4 GGUF, ≤3
concurrent instances on 16 GB RAM). Tiny models must be grammar-constrained,
never trusted. The unit's code must not know which backend serves it.

## Decision

- **One `BrainProvider` interface** (P4-T01), backends: cloud Z.ai via the
  `openai` SDK (pin `>=3,<4`) at `https://api.z.ai/api/paas/v4/`; local
  llama-server subprocesses (one model per process, supervised in P4-T06).
- **Cloud pins:** strong `glm-5.3` (with `reasoning_effort=low` — the default
  "max" is costly), cheap `glm-5.3-flash`, free fallback `glm-4.7-flash`.
  **Standard pay-as-you-go API key only** — Coding Plan subscription keys
  cannot drive the sim (subscription terms). Re-verify IDs at P4 start
  (GLM-5.4 API launch was pending at survey time).
- **Structured outputs:** Z.ai supports only `json_object` (no
  `json_schema`/strict mode) → schema in system prompt + `json_object` +
  pydantic validation/repair, unified through **instructor** for both
  backends; local backend uses llama.cpp's built-in json-schema/GBNF grammars.
- **Local zoo roster** (final list = P4-T07 bench survivors): primary
  Qwen3-4B-Instruct-2507; mid SmolLM3-3B (disable thinking via `/no_think`),
  Gemma-4-E2B-it (new — bench before committing); tiny Qwen3-1.7B /
  Qwen3.5-0.8B (set `enable_thinking:false` via `chat_template_kwargs`).
  Ungated Apache-2.0/MIT GGUF sources only (bartowski / unsloth / ggml-org).
- **Determinism pins** (every local call): `temperature: 0` (greedy) or a
  fixed per-request seed; `-np 1`; no MTP speculative decoding; the llama.cpp
  build id is recorded in every run manifest — replay exactness is
  build-scoped.

## Consequences

- Budget enforcement, retries (tenacity) and the replay cache live in the
  provider layer (P4-T03/T09/T10); brains are swappable per genome without
  touching unit code.
- llama-server defaults are non-deterministic (temperature 0.8, seed -1) —
  the provider wrapper, not the caller, owns the sampling pins.
- Zoo roster may churn quickly (Gemma-4 is brand-new); the P4-T07 bench is
  the gate that keeps the genome's design space honest.
