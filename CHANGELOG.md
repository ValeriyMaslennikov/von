# Changelog

All notable changes to this project are documented here. Format: Keep a
Changelog; versioning policy and tags: [docs/VERSIONING.md](docs/VERSIONING.md).

## [Unreleased] — ASTRO v3: real rocket mechanics + observation UI (pending owner gate)

### Added — physics the owner demanded (Мещерский/Циолковский)

- Engines (`EngineSpec`): nuclear-pulse, ue = 40 km/s, thrust 15 kN; mass flow
  ṁ = F/ue (Мещерский's equation family, spec 2.2).
- Fuel per Tsiolkovsky: hop cost = (dry+cargo)·(e^(Δv/ue)−1); Δv = 2·v_cruise.
  Intra-system hops (8 km/s) ~246 kg; interstellar (30 km/s) ~1741 kg — more
  than the 1500 kg start tank: probes must MINE propellant (ISRU) before
  leaving a star system. Refusal with one-shot `last_result` feedback
  (`not_enough_fuel`, spec 9.2) instead of magic motion.
- Realistic speeds and times: 8/30 km/s cruises (no more 0.2c); Alpha Centauri
  = ~43,700 years; orbital speed = planet's Keplerian v★ + local circular v⊕;
  flight phases (boost/cruise/braking) with honest v(t).
- ISRU: `recall` converts the depot into fuel 1:1 (tank 2000 kg) and cargo
  (300 kg); planet mass books stay balanced (tests).
- Generations: every ship carries `gen`; `build` endows the child with 40% of
  the parent's fuel (conservation); ids like probe-01-c1-c1.

### Changed — research instrument, not a game (owner directive)

- No manual ship: ALL probes are autonomous bots; travel/deploy/recall/build
  remain wire commands (with `ship_id`) for research/tests, removed from the UI.
- Time is reported in YEARS SINCE THE FIRST-GENERATION LAUNCH everywhere
  (big counter, ETA, ages); flights of thousands of years are first-class.
- Viewer v3: probe models (capsule hull + engine bell + fins + thrust flame),
  smaller stars/planets, distance-scaled labels (constant screen size,
  vertical stacking in clusters — no more pixel mush), time slider
  (x1..x10^9, `set_time_scale`), collapsible info panel, click-a-probe info
  card (generation, engine ue/thrust, speed+reference frame, fuel, mass,
  children, ETA).
- Planet map: the WHOLE surface as a Mercator projection (rows stretched by
  latitude, poles clipped at ±84°) rendered as ONE Image texture (no
  per-tile meshes at overview zoom); rover markers as dots (labels at zoom
  >=3x), wrecks as dark dots; wheel zoom x1-40, drag pan; "3D" toggle for the
  close-up surface view.

### Docs

- `docs/BOT_AGENT_BRIEF.md` v3: self-contained spec for the EXTERNAL bot agent
  (fuel economics, last_result feedback, generations, updated mock harness —
  verified against demo_bot: MOCK OK).
- `docs/REVIEW-launch_vehicle.md`: review of the owner's launch_vehicle.cpp —
  the Мещерский/Tsiolkovsky core is correct (class-B); three documented
  simplifications (no (v_h,v_v) state, no centrifugal relief, no planet
  rotation bonus); recommended fixes for its future use as the sim's real
  ascent phase.

### Tests

- 91 passed, ruff clean: Tsiolkovsky numbers, mass flow, interstellar
  duration/fuel bounds, fuel refusal + feedback, ISRU balances, fuel transfer
  to children, generation numbering, bot cycle (lands→mines→flies), bot error
  isolation, determinism, speed reporting per frame.

## [Unreleased] — Phase 2 + ASTRO (pending owner gates; becomes 0.0.3)

### Added — ASTRO: star-system scale (owner decision 16)

- Star catalog (A-T01): 10 real nearby stars (Sol, Alpha Centauri A, Barnard's
  Star, Wolf 359, Lalande 21185, Sirius A, Epsilon Eridani, Ross 128, Procyon A,
  Tau Ceti) with real masses/luminosities/spectral classes; positions computed
  from real RA/Dec + distance into cartesian light-years.
- Seeded planets per star (2–4): Kepler-III periods `P = sqrt(a³/M)` and
  radiative equilibrium temperatures `T = 278.6K·L^¼·(1-A)^¼/√a` — real
  formulas, class-C (spec §2.1); deterministic per episode seed.
- Ship + travel (A-T02): ship state machine ORBITING → TRANSIT → LANDED;
  interstellar flight = 1 g boost + 0.2 c cruise + 1 g braking (a pure 1 g
  brachistochrone would require v_max = 2.1 c to Alpha Centauri — forbidden by
  physics; the cruise cap keeps the model honest, spec §2.2). Transit is a
  time-jump event (spec §22): real simulated years pass, gateway warp-strides
  through them (~1 month per step).
- Per-planet surfaces (A-T03): the P1/P2 WorldState generated lazily from
  (episode_seed, planet_id); unfocused surfaces frozen; rover deploy/recall
  with a planet-level export ledger (mass stays balanced when the rover
  boards, spec §17.1); ship hold is a separate mass pool.
- Gateway v2 (A-T04): `universe_info` (stars/planets/ephemeris) once, space /
  surface snapshot modes, commands travel_to/deploy/recall (+ existing surface
  commands); clients joining mid-surface-session receive the terrain first.
- Viewer (A-T05): 3D star map (real star colors by spectral class), click a
  star to select (camera focus, orbit rings in the orbital plane, planets on
  client-computed Kepler ephemerides), ship marker with live transit telemetry
  (distance, speed, ETA), auto-switch to the surface scene on deploy.
- Tests (A-T06): Kepler/equilibrium-temperature physics checks, travel-profile
  numbers (22.04 y / 59,958 km/s to Alpha Centauri), full ship lifecycle over
  two star systems, rover-death permanence (no rover aboard until a new one is
  built — P3), per-planet surface distinctness, gateway ASGI E2E for the whole
  cycle; `scripts/e2e_gateway_check.py` rewritten for the new protocol.

### Added — Phase 2 (units, survival, death)

- Unit body parts with wear/failure (P2-T01; spec 4.3): chassis/drill/manipulator/
  power/compute, per-part accumulated damage with one-shot `PART_FAILED` events;
  a worn drill slows mining; failed drill/manipulator block mining/salvage,
  failed chassis blocks movement; power/compute failure is death
  (`component_failure:<part>`, spec 10.3). Hidden-defect record fields present as
  data only (mechanics arrive with P3-T05b).
- Damage model (P2-T05): impact wear on the chassis scales with terrain
  roughness; night cold (< -65 C) stresses the power part each tick.
- Wrecks + salvage (P2-T05; spec 10.4 spirit): death converts the unit into a
  wreck holding cargo + full body mass (cargo cleared on the corpse — mass can
  never be double-counted or destroyed, spec 17.1); live units may `Salvage` a
  wreck tile into "scrap" cargo (bounded per op and by cargo space), storable at
  the base; `WRECK_CLEARED` when emptied. Scripted brains prioritize visible
  wrecks when no usable deposits are in memory and stop mining when the drill
  is dead.
- Lineage DB (PLAN.md 4.8 "written from day one"; P5-T06 schema seed): SQLite
  `lineage.db` next to every run's event log — units (birth/death/cause/yields)
  and wrecks tables, fed from the event bus in demo and gateway modes.
- Mass accounting: `mass_balance_error` property (deposits + cargo + stored +
  wrecks + alive bodies vs initial + spawned bodies) — asserted ~0 by tests.
- Gateway/viewer: snapshots now carry per-unit `parts_integrity`, `salvaged_
  total_kg` and a `wrecks` list; the Godot viewer renders wrecks (dark red
  slabs) and shows a wreck counter in the HUD.
- Tests: parts wear/failure, wreck creation/salvage/scrap storage, lineage
  birth/death rows, firewall property tests (hypothesis: mass conservation and
  seed-determinism over random seeds; brain decisions never mutate truth), the
  Gate-2 mining-quota check on the golden seed.

### Fixed

- `Wait` actions never completed (a stuck tick counter froze the unit forever);
  they now finish and return the unit to idle.
- Critical-part failure via gradual wear emitted `PART_FAILED` but did not
  kill; the kill now happens at the crossing itself (spec 10.3).
- Dead units' cargo was counted both on the corpse and inside the wreck;
  cargo now transfers into the wreck at death.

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
