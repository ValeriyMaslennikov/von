# ADR-001: Core technology stack

- **Status:** accepted 2026-11-29 (owner approved the survey amendments)
- **Deciders:** assistant (owner delegated technical choices; owner approved)
- **References:** PLAN.md §5, docs/survey_2026-11.md (all claims verified 2026-11-29)

## Context

CPU-only Windows machine (16 GB RAM, no usable GPU), hard determinism
requirement (one seed → byte-identical event log, invariant I-3), two LLM
backends behind one interface (cloud Z.ai GLM + local llama.cpp zoo), SQLite
lineage DB, batch experiments over hundreds of episodes, optional localhost
gateway + Godot viewer. Owner rule: no reinventing wheels; every dependency
must be alive and maintained (survey §3).

## Decision

- **Tooling:** uv (env + lockfile), ruff (lint/format), pytest + hypothesis,
  Python ≥ 3.12 (dev on 3.15).
- **Contracts:** pydantic v2 + pydantic-settings — genome, observations,
  actions, events, protocol schemas; JSON Schema export; frozen models for
  immutable snapshots.
- **Numerics:** numpy; graphs/pathfinding: networkx (A* on a 64×64 grid and
  small DAGs is trivial for it).
- **Event logs:** structlog for operational JSON logs; the run corpus is the
  typed-event JSONL written by our own sink (P0-T04).
- **Storage:** SQLite (stdlib, WAL) for the lineage DB; duckdb + parquet for
  analysis (duckdb writes parquet natively — pyarrow unused).
- **Stats/plots:** lifelines (Kaplan–Meier; analysis env on CPython 3.14 due
  to its pandas<3 pin — revisit at P6), scipy.stats, statsmodels, matplotlib.
- **Gateway (P7):** FastAPI + uvicorn + websockets, localhost only.
- **SimPy rejected:** our world is a fixed-tick pull loop; pause/step and
  deterministic LLM-response injection compose naturally in an owned ~50-line
  loop; SimPy's realtime mode puts wall-clock *inside* the event loop (violates
  I-5) and byte-exactness would depend on auditing framework scheduling forever.
- **Terrain noise hand-rolled** (seeded numpy value noise + fBm): every Python
  noise library is dead, archived, or has no wheels for our interpreter
  (survey §3.2); a 64×64 grid is 4096 samples — instant in numpy.
- **instructor added** as the unified structured-output client over both
  OpenAI-compatible backends (owner-approved survey addition).
- **Repo license:** intentionally unset — owner decision at the
  first-publication gate (PLAN.md §2 decision 6).

## Consequences

- No dead or abandoned dependencies; everything verified active with wheels
  for the current interpreter.
- Determinism is owned end-to-end (RNG registry + owned loop + stable JSONL).
- We maintain ~50 lines of noise code ourselves (acceptable: trivial,
  dependency-free, byte-deterministic on one machine).
- lifelines needs a separate analysis env decision at P6 (watch item).
