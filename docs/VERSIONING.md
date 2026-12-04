# Versioning policy (PLAN.md P0-T06)

- Changelog: Keep-a-Changelog format in [CHANGELOG.md](../CHANGELOG.md); one
  entry per merged ticket or phase batch, in English.
- Semver with git tags `v*`:
  - `0.0.x` — pre-MVP development (Phases 0–7). Bump the patch after each
    approved phase gate; tag it.
  - `0.1.0` — reserved for **Gate 5 = MVP done** (PLAN.md §7).
  - Post-MVP: minor bumps per feature stage (client, batch instruments,
    evolution program), majors on breaking corpus/protocol changes.
- `vnp_sim.__version__` is the single source of truth in code; the CI test
  `tests/test_version.py` asserts it equals the `pyproject.toml` version and
  stays pre-MVP (`0.0.x`) until Gate 5.
- Every run manifest embeds `simulation_version` (spec §17.5), so any saved
  corpus can always be traced to the exact code version that produced it.
  From Phase 4 the manifest additionally pins the llama.cpp build id
  (ADR-003: replay exactness is build-scoped).
- Tags are created by the orchestrator **after** the owner approves the phase
  gate (PLAN.md §0.2), never before.
