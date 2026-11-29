# Changelog

All notable changes to this project are documented here. Format: Keep a
Changelog; versioning policy and tags: [docs/VERSIONING.md](docs/VERSIONING.md).

## [0.0.1] - 2026-11-29

### Added

- Phase 0 foundation (PLAN.md P0-T01…P0-T07):
  - Repository skeleton: `pyproject.toml` (uv + hatchling), `ruff.toml`,
    `uv.lock`, package layout per PLAN.md §6, `.env.example` (P0-T01).
  - CI workflow (lint + tests; random-usage gate as a test) plus a local
    equivalent `scripts/ci_local.sh` — GitHub remote deferred by owner
    decision (P0-T02).
  - `Settings` config module: all §3–§4 knobs (seeds, budget caps, decision
    cadence, GLM endpoints/tiers, zoo paths, batch parallelism, world/time
    scale), `SecretStr` key hygiene, corpus-relevant settings `fingerprint()`
    (P0-T03).
  - Seeded RNG registry with named streams — the only module permitted to
    touch `numpy.random` (invariant I-3) (foundation for P0-T07).
  - Typed immutable events, in-process pub/sub, JSONL corpus sink; every event
    carries `episode_id` + `tick` (P0-T04).
  - `SimClock` with pluggable pacing (`NullPacer` batch / `RealtimePacer`
    realtime; wall-clock only behind the clock abstraction, invariant I-5),
    `SimEngine` deterministic tick loop, P0 empty-world stub (P0-T07).
  - Gate-0 demo `python -m vnp_sim.demo`: headless deterministic run, JSONL
    event log + spec §17.5 manifest, printed sha256 as determinism evidence.
  - Docs: README with positioning vs FLE / Project Sid / DGM / ADAS /
    electricsheephq; ADR-001 (stack), ADR-002 (Godot), ADR-003 (providers);
    versioning policy; CHANGELOG discipline (P0-T05, P0-T06).
  - Ready-made-solutions survey `docs/survey_2026-11.md` and owner-approved
    amendments to PLAN.md §5 / RESEARCH.md §10.

[0.0.1]: https://example.com/v0.0.1
