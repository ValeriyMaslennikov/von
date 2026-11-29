# Changelog

All notable changes to this project are documented here. Format: Keep a
Changelog; versioning policy and tags: [docs/VERSIONING.md](docs/VERSIONING.md).

## [0.0.2] - 2026-11-29

### Added

- Phase 1 world (PLAN.md P1-T01…T06):
  - Seeded planet procgen: 4-octave fBm heightmap (spectrum calibrated for ~33–42%
    cliffs with one dominant connected region across seeds), terrain classes
    with per-class move delays, landing site picked inside the largest passable
    component (ALHAT-inspired).
  - Mineral deposits: 3 kinds (regolith/metal_ore/silicates), per-cell float64
    abundance (strict mass conservation), depletion events.
  - Day/night solar curve + temperature (class-B/C models).
  - Class-C interstellar transfer stubs: scripted ARRIVAL/ORBIT/LANDING events.
  - `WorldState` v1: single truth object, frozen per-unit observation snapshots
    and viewer snapshots (spec 9.1/9.4), save/load with exact RNG stream
    positions (JSON round-trip identity test), corpus event pipeline through the
    engine (TICK/arrival/world events, deterministic order).
- Scripted G0 drone (VIS-T03; P2-T02/T03/T04/T06 slice):
  - Unit body: battery/solar energy with brownout handling, cargo, wear;
    starvation → irreversible death (I-2).
  - A* pathfinding over terrain (networkx); move/mine/return/unload/wait
    actions validated by the world (firewall I-1); rejected proposals return a
    one-shot `last_result` to the agent (spec 9.2) — the brain blacklists
    unreachable targets and forgets re-observed depleted cells.
  - On golden seeds 42/43 the drone mines and delivers (13–19 base trips per
    5k ticks, zero failed actions after tuning).
- sim-gateway (VIS-T01; P7-T01 slice): FastAPI+WS on localhost; per-client
  outbox queues + dedicated sender tasks (a dead socket can never stall the
  tick loop); commands pause/resume/step/spawn/set_speed/restart; realtime
  corpus under runs/realtime/; console entry `python -m vnp_sim gateway|demo`.
  - Gateway backend pinned to `wsproto`: uvicorn's websockets>=17 code path
    drops client→server frames (verified 2026-11-29).
- Godot viewer (VIS-T02; P7-T02/T03 slice): Godot 4.7.2 compatibility-renderer
  project — MultiMesh terrain + deposit overlays, drone meshes with energy
  labels, day/night sun, HUD (status/resources/per-unit lines) and command
  buttons, orbit/pan/zoom camera; exported preset to `dist/VonViewer.exe`
  (unsigned — see the Smart App Control note in STAGE-P1-VIS.md).
- Tests: terrain/determinism/firewall/conservation/death/save-load plus two
  in-process ASGI-level gateway E2E tests (command flow + resilience) and the
  network-level `scripts/e2e_gateway_check.py`; 48 tests green, ruff clean.
- Owner decision 15 recorded in PLAN.md §2: early visual .exe milestone (VIS).

### Fixed

- fBm octave spectrum was inverted (highest amplitude on the highest
  frequency), turning ~85% of the map into impassable cliffs; recalibrated
  with a connectivity scan across seeds.
- Sensor snapshots hid depleted cells, trapping agent memory in an infinite
  mine-retry loop; depletion is now reported with true abundance (spec 6.2).
- Mining yield could exceed the cell's actual mass (float32 + factor > 1);
  clamped to the true remaining abundance (spec 23: no matter from nothing).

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
