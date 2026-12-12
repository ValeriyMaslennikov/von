# vnp-sim — Von Neumann Probe Simulator

A deterministic, headless-first simulator of autonomous self-reproducing agents
("von Neumann probes") with **physically verified production**, **irreversible
death**, and **inheritance of everything** — body, brain, production strategy,
and knowledge. Research code implementing the owner's technical project
[docs/spec_ru.md](docs/spec_ru.md) v1.0 (domain truth) via the roadmap in
[PLAN.md](PLAN.md) and the science program in [RESEARCH.md](RESEARCH.md).

## The MVP "ladder" (acceptance target — PLAN.md §7, Gate 5)

On one planet's surface: unit A mines ore → builds a tech chain → produces
parts (real quality rolls, real failures) → assembles a child unit B, itself
choosing B's brain → B passes physical qualification → B autonomously completes
a full work cycle. Headless batch mode + realtime watch mode.

## Positioning (nearest neighbors; full survey: RESEARCH.md §2, docs/survey_2026-11.md)

| System | Has | Lacks here |
|---|---|---|
| Factorio Learning Environment [9] | LLM agents building production chains in a game | fixed recipes; no physical quality/failure, no death, no inheritance |
| Project Sid [10] | large LLM agent populations, cultural transmission | no physically verified production, no evolution of bodies |
| Darwin Gödel Machine [12] / ADAS [13] | self-improving agent code vs benchmarks | no body/world; validation by benchmark, not physics |
| electricsheephq/von-neumann-probe [8] | roadmap + engine-neutral action contract (docs-only, MIT) | no implementation |
| **vnp-sim (this repo)** | full lifecycle — mine → produce → assemble → qualify → inherit → die — with a tested ground-truth firewall, a Verified Knowledge Ledger (VKL), and hypotheses H1–H4 as a preregistered experiment program | — |

## Core principles (spec §23; PLAN.md §10 invariants)

- **Ground-truth firewall**: agents only *propose* actions; the environment is
  the sole verifier of outcomes. Tested as a property (P1-T05), not a slogan.
- **Irreversible death**: dead units become wrecks; no respawn code paths.
- **Determinism**: one seed → byte-identical event log (CI-enforced; all
  randomness flows through the seeded RNG registry).
- **Inheritance of everything**: hardware genome + brain + production strategy
  + knowledge (VKL) with per-experiment inheritance policies.
- **Budget-capped cognition**: every LLM call is costed in real $ against the
  unit and hard caps enforced in code ($20/month, per-episode cap).

## Status

Per the master roadmap (`instructions.md` §26, the authoritative phase system):

- **PHASE 0–3 complete** — architecture audit, physical foundation, global
  time/event architecture, propulsion & energy (incl. the two-domain core
  split: `universe/*` mixins, golden slice `04c0e8f6…` bit-identical).
- **PHASE 4 (Orbital Mechanics) — complete, owner-gated extensions pending a
  flip**: Hohmann transfers with real windows and fuel pricing (long done),
  planned-trajectory rendering = the actual arc the ship rides (2026-12-09),
  RK4 verification of the analytic tickets (`universe/transfer_check.py`,
  worst residual 2.2e-10), patched-conic flyby library (`universe/orbits.py`),
  navigational uncertainty class-B (`universe/navigation.py`), and
  gravity-assist ROUTES (`universe/assists.py`, linked conics — 2026-12-10:
  the ross-128 outer hop that the direct ticket refuses books at −40% dv via
  the flyby; evidence `scripts/evidence_flyby.py`,
  `reports/phase4_flyby_route.png`). The two extensions ship owner-gated and
  OFF (golden untouched); a run opens them with `VON_NAV_UNCERTAINTY=1` /
  `VON_GRAV_ASSISTS=1` — a permanent flip stays an owner decision.
- **PHASE 5 (Engineering Systems) — complete (2026-12-10)**: hierarchical
  construction (`engineering/vehicle.py`: Stage/Vehicle, TWR at every
  ignition, engine life vs the fleet's resource ledger, series-system
  reliability budget R(t) ≥ 0.85), the nodal thermal network
  (`engineering/thermal.py`: self-radiating arrays, heat-pipe rule,
  survival heaters priced at the LOCAL flux), maintainability (spares
  room + maintenance factor, `no_spares` floor), and the live design
  verdict (`engineering/fleet_design.py`: genome -> Vehicle -> build_child
  under owner-gated `VON_VEHICLE_CHECKS` — a heavy world refuses a
  mutation the constructor cannot lift). Reference two-stager validates
  clean at its birth world.
- **PHASE 6 (Planetology and Exploration) — complete (2026-12-10)**:
  derived planetology on the seeded Planet (`atmosphere` — one retention
  model shared with the surface renderer; `geology` — crater-age class),
  partial observability of deposits (owner-gated `PLANET_FOG`) with
  SENSORS THAT DO SOMETHING (the survey estimate converges with days in
  system), asteroid belts (`universe/minor.py`, public astrometry; skim
  interaction under `VON_SMALL_BODIES`), and the `survey` mission flag
  demanding a sensor component.
- **PHASE 7 (Mining & Manufacturing) — deepened (2026-12-11)**: plant QC
  under owner-gated `PLANT_QC` PLUS the staged ISRU production chain
  under `PROD_CHAIN` (`VON_PROD_CHAIN=1`): ore -> refined feedstock ->
  (selective per-material extraction) -> materials -> fabricated spare
  parts / industrial rigs — mass-conserving at every stage, power-paced
  at the LOCAL flux, wearing the ONE plant ledger; fabricated spares
  carry lot quality 0.95 and the refit prefers them over the raw-ore
  emergency machine shop; electronics is the scarce resource (crustal
  copper 1.5 g/kg).
- **PHASE 8 (AI Architecture) — slice (2026-12-11)**: the ТЗ is
  instructions.md §58 (v1.3); `vnp_sim/ai` implements the sim<->AI
  protocol `VON_AI_PROTOCOL=1` (observation packet / action envelope /
  thought records), RULE + MANUAL backends (developer-agent-as-AI; API
  stub for the future LLM key), the thought ring (64) + effectiveness
  counters on every ship, the additive `agents` gateway block, and the
  «АГЕНТЫ ИИ» column of the summary menu — all under owner-gated
  `VON_AI_RUNTIME` (closed = byte-identical).
- **PHASE 8 acceptance completed (2026-12-11, night 7)**: the RULE
  e2e over a LIVE 4-ship fleet × 25 sim-years (0 BOT_ERROR; 444/444
  decision cycles carried thoughts; evidence snapshot in reports/) and
  the persistent MANUAL server (`scripts/ai_manual_server.py` +
  `ai_manual_loop.py connect`) — two live sessions, 20 decision cycles,
  a refusal worked through a reflect thought; one public execution path
  (`SimState.dispatch_bot_action`), the action vocabulary matches the
  REAL bot contract (`drone_send`, `skim_belt`, `refine_propellant`).
- **MANUAL copy-paste bridge + system prompt v2 (2026-12-11, night 7
  continuation, owner directive)**: drive the probe through a chat with
  ANY external neural network WITHOUT API tokens — copy
  `runs/ai/<id>/prompt.txt` (the §58.3.4 prompt + the observation, one
  self-contained block) into the chat, paste its reply as
  `answer.txt` (markdown fences/prose tolerated, the envelope is
  extracted automatically). The HOWTO: `docs/ai_manual_howto.md`.
- **PHASE 9 (AI Evolution) — slice 1 (2026-12-11)**: the ТЗ is
  instructions.md §59 (v1.4); the pruned memory inheritance at
  `build_child` (the child starts with what the parent SAW), the
  deterministic `ai_fitness` verdict (100×children + 10×visits −
  2×refusals − 50×degraded − 100×refusal-share, additive `ai_fitness`
  field in the `agents` block) and the 3-refusal degradation flag with
  its reflect thought — all owner-gated, the fleet path untouched.
- **§58.9 AI-CHAT in the summary (2026-12-11)**: the owner's chat with an
  external LLM lives IN the Godot summary now — the "ЧАТ С АГЕНТОМ (ИИ)"
  button opens an overlay: the fresh prompt+observation package goes to
  the OS clipboard, the pasted reply (markdown/prose tolerated) is
  extracted, validated and executed through the ONE public action path
  (dispatch_bot_action); the verdict and the agent's thoughts return to
  the chat tape. NO answer files. The file bridge (prompt.txt/answer.txt)
  stays as the CLI backup; start_von.bat enables VON_AI_RUNTIME=1 so the
  chat works out of the box. Live-gateway e2e: scripts/e2e_ai_chat_check.py.
- **PHASE 9 — slices 2+3 (2026-12-11)**: the ТЗ is instructions.md
  §59.5/§59.6 (v1.6). Slice 2 — weighted memory mutations on the
  REGISTERED stream `genome:<child_id>mem` (invariant I-3): the refusal
  ledger becomes float-weighted, each inherited entry is wholly
  forgotten with p=0.35 and survivors decay exponentially
  (exp(−λ), λ=0.18) with a ±0.25 multiplicative jitter, floor 0.05 —
  fresh experience (+1.0) stacks on decayed ancestry. Slice 3 — agent
  SPECIALIZATION: the stable lineage role (`ai_memory["role"]`) kept
  with p=0.7, else mutated to the birth telemetry (a mutation must
  change); `agent_view` renders the specialization, telemetry stays the
  fallback. The evolution report carries an additive `ai` block (agents,
  degraded, specialization distribution, fitness best/avg, lineage).
  Owner-gated (`VON_AI_RUNTIME=1`); closed gate = byte-identical
  (golden cb2a8ba0…).
- **PHASE 10 (Technology Evolution) — slices 1+2 (2026-12-12)**: the ТЗ is
  instructions.md §60 (slice 1: the experiment loop — design_guide in the
  observation, the experiment ledger in the agent's memory, chat-path
  refusal learning) and docs/TZ-SIM-DEEPENING.md §1 (slice 2: the HONEST
  technology gate — a design study (nuclear-pulse TRL 3, fusion TRL 2)
  opens only on milestones AND a proven experimental record: one
  successful world-validated designed build = one proven experiment
  (`sim.tech_experiments`, thresholds 8/32 in `genome.TECH_EXP_T3/T4`,
  docs/PROPULSION_REALISM.md §5); the per-family maturity
  (`sim.engine_maturity`) keys what the industry actually produced; the
  ladder is observable via `tech_progress` (evolution_report, the additive
  gateway snapshot block, the gated design_guide).
- Fleet ceiling: the population limit is **resources, not policy** — sim
  `MAX_SHIPS=None`, bot `FLEET_LIMIT=1000` (owner directive 2026-12-10).

See `reports/phase_plan_1_3.md` (PHASE 1–3 acceptance),
`reports/night-2026-12-1*.md`,
`reports/AI-MANUAL-SESSION-2026-12-11.md`,
`reports/AI-LIVE-SESSION-2026-12-11.md` and
`reports/AI-AGENTS-SNAPSHOT-2026-12-11.json` for the evidence trail.

## Quickstart (Python ≥ 3.12; [uv](https://docs.astral.sh/uv/))

```bash
uv sync
uv run python -m vnp_sim.demo --seed 42 --ticks 500   # headless: prints the events sha256
uv run python -m vnp_sim.demo --seed 42 --ticks 500   # same seed → same sha256
uv run pytest
```

On machines where the Windows application-control policy blocks uv's venv
trampolines (os error 4551), create the venv with `python -m venv .venv` and run
`VIRTUAL_ENV=.venv uv sync --active`; then use `.venv/Scripts/python.exe -m …`.

## Watch the simulation live (ASTRO + VIS milestones)

**Easiest (double-click)**: `start_von.bat` in the repo root — starts the gateway
(minimized) and the viewer. Stop with `stop_von.bat`. Works with Smart App
Control ON: every binary in the chain is signed.

The viewer opens on the **star map** (owner decision 16): 10 real nearby stars
with real masses/luminosities/positions, seeded Kepler-orbit planets.

- **LMB click a star** — select it (camera focuses; its planets and orbit rings
  appear, moving on real ephemerides);
- **`Travel to …` button** — interstellar flight: boost–cruise–brake class-C
  profile computed from real physics (1 g-class boosts, cruise capped by the
  drive class). The flight consumes real simulated years (warp-strided so it
  takes ~30 s of wall time); intra-system hops are real Hohmann tickets with
  launch windows and staged fuel pricing.
- **`Deploy rover`** — land on the current planet: the surface sim opens
  (terrain, deposits, the rover mining); **`Recall`** returns to orbit, the
  rover boards with its cargo.

Camera: wheel zoom, RMB-drag orbit, MMB-drag pan, Q/E rotate. Every planet has
its own generated surface (seeded by planet id). HUD buttons:
Pause/Resume, Step (while paused), + Drone, Restart, speed cycling.

**Drones fly between planets (DRONE-F, 2026-12)**: every drone (a ship's rover
or a `+ Drone` unit) is a rocket of its own — it refuels from mined depot ore
(ISRU) and can hop to another planet of the SAME star by the real rocket
equation (ascent + Hohmann + landing). On the surface view press
`Перелёт` to pick a drone and a sim-priced target; in space view drones in
flight appear as orange markers. The bot pilots dispatch their rovers
to richer planets autonomously. Physics and staged plan:
[docs/PHYSICS_ROADMAP.md](docs/PHYSICS_ROADMAP.md).

**Engines wear out and burns overheat (PHYS stage 3, 2026-12)**: every drive
has a rated operating time — ships bank burn hours and lose efficiency past
half the resource (old probes fly shorter hops); drones take engine wear per
hop and a worn-out drive grounds the craft (`engine_worn_out`). Burns soak
heat into the bus: radiators cool it back down, and the hours spent above the
tightest component limit wear the craft faster — daytime departures of heavy
hops are the damaging ones.

## Layout (PLAN.md §6)

```
vnp_sim/            simulator core (config, core: clock/events/rng/engine, world, …)
tests/              unit + property + determinism tests
docs/               spec_ru.md (domain truth), survey, adr/
                    (prereg/ appears at P6 per PLAN.md §7)
reports/            stage reports (STAGE-P<N>.md)
scripts/            dev utilities
runs/               git-ignored: JSONL event archives + manifests
client_godot/       Godot 4 viewer (Phase 7)
zoo/                local model zoo (Phase 4)
```

## Docs

- [docs/spec_ru.md](docs/spec_ru.md) — the owner's technical project (domain truth)
- [PLAN.md](PLAN.md) — phases, tickets, stage gates (§10: invariants I-1…I-11)
- [RESEARCH.md](RESEARCH.md) — hypotheses H1–H4, metrics, sources
- [docs/survey_2026-11.md](docs/survey_2026-11.md) — ready-made solutions survey (2026-11-29)
- [docs/adr/](docs/adr/) — decision records · [CHANGELOG.md](CHANGELOG.md) ·
  [docs/VERSIONING.md](docs/VERSIONING.md)
