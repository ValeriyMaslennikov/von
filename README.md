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

**Current engineering program (dated 2026-12-57, HEAD `d5752e4`).** The
authoritative general route of the physical-engineering program is
[docs/TZ-PHYSICAL-ENGINEERING-REALISM.md](docs/TZ-PHYSICAL-ENGINEERING-REALISM.md)
(§1 stages, §1.3 directions A–F, §13 continuation point, §26 the registered
N57–N61 plan). Since the PHASE list below was last updated (2026-12-17), the
program has closed: direction A (unified burn bookkeeping, V-18, night 42),
CORE-1 variant B slices B-1…B-12 (nights 29–41), the full LOX/LH₂ production
pair B-1/B-2 (nights 49–50: staged chain S1–S8, parcel water provenance,
pair compatibility at O/F 6.0), cryogenic physics V-20 (nights 43–45:
boil-off/ZBO/transit drift/bus thermal node), first resource slices D
(night 46), the V-19 ignition-mass m0 base (nights 51–55, reconciliation
ledger exhausted), and autonomous interstellar expansion E (nights
47–48/55/56: honest decision flow, arrival + live colony, mobilization
mirrors rebase, d0-designer under the assembly class floor — **live fleet
replicates: SHIP_BUILT 0→1, a gen-2 child born through the honest channel**).
Next per the registered plan (canon §26): N57 E-3 acceptance → N58 m0/burn
math audit → N59 fixes + acceptance → N60 H1–H4 campaign preparation +
preregistration → N61 first full campaign H2/H4. Full documentation audit:
`reports/DOC-AUDIT-N56.md`.

Per the master roadmap (`instructions.md` §26, the authoritative phase system).
Further development follows the research program
[docs/VON-NEUMANN-RESEARCH-PROGRAM.md](docs/VON-NEUMANN-RESEARCH-PROGRAM.md)
(owner directive 2026-12-15: physics fidelity over game balance — the
mandatory principles, stage order 0–6, owner sign-off points and the
progress journal live there; the physics-fidelity registry including the
Class-A/B/C model classification and the honest violations ledger is
[docs/TZ-PHYSICS-FIDELITY.md](docs/TZ-PHYSICS-FIDELITY.md)).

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
  copper is trace: 7 ppm measured, Apollo 17 -- the honest supply is
  recycling dead hardware).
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
- **TZ-MULTISTAGE-TECH Э1–Э9 (PHASE 5/10 gate hygiene + PHASE 3-D/P/S,
  2026-12-12/14)**: the probe drive is a PER-STAGE stack (one family + fuel
  share per stage, per-stage components/benches, the birth guarantee reads
  the LANDING stage); experiment novelty Э2 (a proven experiment = a NEW
  blueprint — the fingerprint ledger, anti-farming); jettison/recycle
  (Э4); drones fly nuclear-thermal (Э7, honest hop recalculation);
  electric burns pay real kW (Э8, `insufficient_power` before pricing);
  the solar sail joins as the sixth family (Э9: IKAROS ×10 wings,
  ue = ∞, thrust 1/r², 0.5 km/s demonstrated cap); defect odds follow the
  families' proven practice (Э6: `0.4 + 0.6·8/(8+experience)` over
  `engine_maturity + engine_service_record`). Witness `d8e097c9…`
  byte-identical on every slice.
- **PHASE 10-4 / ENV-1 / PHASE 12-1 (2026-12-14/15)**: the design channel
  mounts COMPONENT hardware (farm `panels_m2`, PMAD `bus_kw`, tank shell
  material — the live energy balance `power_deficit`/`bus_overrated`);
  deterministic weather under `VON_ENV_STOCH` (dust storms, cold waves —
  mars-analog constants); the science platform's repeat package
  (`scripts/batch_runs.py`: seeds × gate-configs grid, medians/quartiles
  over RUNS, byte-identical package replay).
- **STAGE-OBJECTS slice 2 (2026-12-17, program stage 3)**: a DESIGNED
  stage is an explicit engineering OBJECT (`universe/stages.py`:
  `StageStructure` + `Ship.stage_structs`, empty tuple = the uniform
  legacy ship) — per-stage structural mass = tank shell by fuel share
  (the sphere shell is LINEAR in propellant mass; Σ = the whole-tank
  mass the design already pays) + the engine cluster by the catalog
  masses, the hull remainder rides the bus stage; shed/jettison/recycle
  move the stage's OWN mass with the sum-of-structures invariant pinned
  per operation (the old abstract `dry/attached` division stays only for
  uniform ships and pre-slice pickles). Witness `d8e097c9…` and golden
  `ee5fdcf4…` byte-identical; acceptance runs on a uv.lock-synced venv
  (a golden mismatch is an environment check BEFORE a model suspicion —
  numpy 2.1.3 vs the locked 2.5.5 drifted the surface heights a last
  ulp). See docs/TZ-STAGE-OBJECTS.md §6.1 and reports/night-2026-12-17.md.
- **STAGE-OBJECTS slice 3 (2026-12-17, program stage 3)**: the stage owns
  ITS RESOURCES — `StageStructure.module_s` is the per-module hours book
  of the stage's OWN cluster (`engines_n` modules) and the structs tuple
  is THE hours book of a DESIGNED ship (uniform ships keep the flat
  book byte-identically). Every module is judged by ITS OWN family's
  rating (the flat scan applied the stage-0 family threshold to ALL
  modules — on a mixed stack the ion endurance judged NERVA modules
  whose own resource is 1400x shorter; the closed consequences: banking,
  failure announcements, refit — the per-stage scan sees a spent NTP bus
  the flat scan refused as `drive_serviceable`). Refit benches fire PER
  FAMILY from their own deterministic streams; shed/jettison/recycle
  move the stage WITH its hours; a pre-slice pickle migrates lazily
  (hours move with NO invented age). Telemetry honesty: modules_mounted
  of a designed stack = the sum of the attached stages' clusters. See
  docs/TZ-STAGE-OBJECTS.md §6.2 and reports/night-2026-12-17-2.md.
- **FLEET FREEZE CLOSED (2026-12-17, night 17)**: the long evolution runs
  (3 seeds x ~1500 y) exposed a permanent `decide=None` stall — mothers
  with can_build holds, the birth guarantee refusing on the FUEL side by
  a hair (need 169.6 t vs endowment 154.9 t), and every exit branch
  closed (depot_target=0: the ore is sufficient; hop=None; the emergency
  refine demands fuel < MIN_FUEL). The fix adds the honest mobilization
  path: `_endowment_need` (factored bit-identically), `_build_fuel_need`
  (the closed-form minimum tank of the CONJUNCTIVE predicate with a
  verifying guard), the targeted refine `min(hold, F - fuel)` in
  `_when_orbiting`, and the validator keeping the targeted kg. Proof of
  life: seed 2026 — 2 SHIP_BUILT, fleet 5, generation 2, the first
  transit (an honest 294-kyr NTP cruise to wolf-359), reproduction 100%.
  See reports/night-2026-12-17-3.md.
- **PHASE 3-E (2026-12-15): the booked fission power** — the bus ledger's
  missing source closes honestly: `reactor_blocks` (0..5) books SP-100-class
  units (100 kWe / 3600 kg each — the conservative end of the program's
  2770–3600 kg estimate band, ground-tested hardware class); supply =
  farm(local flux) + reactor, the bus ceiling cuts the SUM, the validator
  referees the SUM (`power_deficit`/`bus_overrated`); the ion family
  becomes the honest all-system NEP class; legacy craft (0 blocks) stay
  bit-identical. See docs/PROPULSION_REALISM.md §6 and docs/TZ-SIM-DEEPENING.md §11.
- **PHASE 3-T (2026-12-15): the honest burn throttle** — the Э8 variant
  (refuse when the array cannot cover the electric wall) is superseded by
  the second TZ-authorized option: θ = clamp(supply/demand, 0, 1) — the
  booked electric thrust scales by θ (surface tickets re-price with the
  gravity losses, the fill line caps at the throttled liftoff margin, the
  departure landing reserve prices the TARGET's clear-sky θ), the burn
  duration banks 1/θ engine hours (a long weak burn honestly wears the
  drive), the interstellar hop accelerates at θ; the ue-priced fuel is
  INVARIANT (Tsiolkovsky does not care about thrust); only a ZERO supply
  still refuses outright. See docs/TZ-SIM-DEEPENING.md §12.
- **PHASE 3-R (2026-12-15): the reactor block resource** — the 3-E class-B
  simplification closes: each SP-100-class block carries a rated resource of
  10 years of FULL load (REACTOR_RATED_S = 87,600 h — AIAA 1991-3588:
  "full rated power over a period of ten years", "over 90% of initial power
  after 13 years in space", the model reads 92% at 1.3×). Blocks accrue
  OPERATING hours only (an electric burn banks the same real seconds the
  engines bank, throttled burns bank the 1/θ stretch; a successful chain
  action banks the elapsed the chain budget paces with — one energy
  bookkeeping); the thermoelectric conversion fades per-block (1.0 → 0.90
  at 150%, saturates); a block past 1.5× is DEAD hardware (0 W,
  REACTOR_BLOCK_FAILED) — the craft does not die, it honestly loses the
  power: the chain paces slower, the burn θ deepens. Refit restores the
  DRIVE, never the reactor; pre-3-R pickles read zeros. See
  docs/TZ-SIM-DEEPENING.md §13 and docs/PROPULSION_REALISM.md §6.
- **PHASE 10-3 items 2–3 (2026-12-15): production PROCESSES as discoverable
  technologies** — variant A of the research program's stage 4: the fleet
  unlocks new combinations of the operations it already proved. Recycling
  first (demounted stages book as `scrap`; the process opens on refine +
  smelt + fabricate each ≥ 8 proven operations — PROC_CHAIN_MIN), then the
  wafer line (packaged electronics opens on fabricate ≥ 8 — mechanical
  prints accrue the same ledger; the refusal lands before any bookkeeping;
  consuming an EXISTING electronics stock is inventory, not knowledge).
  The agent sees both gates in `processes_proven` (tech_progress,
  evolution_report, the bot's chain block). See docs/TZ-SIM-DEEPENING.md
  §14–§15.
- **CORE-1 variant A (2026-12-16): the mixed-stack burn booking is a SET**
  — the owner delegated the session-11 open questions ("answer them
  yourself"); variant A "booked-set" chosen with scientific justification
  (B rejected, C = stage 3). The surface tickets read the BUS stage's own
  electric demand (a power-starved ion cruise stage no longer gates a
  chemical landing), the whole-cluster burn books F_eff = Σ F_j·θ_j (a
  throttled stage no longer books full rated thrust beside a full-throttle
  chemical stage — the V-2 class-C removed), the hours bank the honest
  t = dv·m0/F_eff, and the hop ticket + the menu price by the flow-mixture
  ue_eff = F_eff / Σ(F_j·θ_j/ue_j) (one family's ue no longer draws the
  propellant two families burn). Uniform stacks are bit-identical (witness
  `d8e097c9…` byte-stable); the θ=0 refusal stays the owner's revert point.
  See docs/TZ-SIM-DEEPENING.md §16 and docs/TZ-CORE-1-MIXED-STACK.md.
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
docs/               registered documents (map: instructions.md §3.8);
                    spec_ru.md (domain truth), survey, adr/, TZ-* specs
                    (prereg/ appears at P6 per PLAN.md §7)
reports/            night journals, stage reports, REVIEW packages, pinned PNGs
scripts/            dev utilities
runs/               git-ignored: JSONL event archives + manifests
client_godot/       Godot 4 viewer (view-only, invariant I-8)
```

(The `zoo/` line is gone: the local model zoo appears at Phase 4 with its
own directory; today nothing references it. The `prereg/` set appears at
P6 per PLAN.md §7.) Full canonical map with per-directory rules:
[docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md).

## Docs

- [instructions.md](instructions.md) — the constitution: philosophy,
  invariants, agent protocol (§27–§57), bundle delivery (§51); the complete
  document registry lives in its §3.8
- [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) — the canonical repo
  map, junk/duplicate classification, commit checklist, determinism anchors
- [docs/spec_ru.md](docs/spec_ru.md) — the owner's technical project (domain truth)
- [PLAN.md](PLAN.md) — phases, tickets, stage gates (§10: invariants I-1…I-11)
- [RESEARCH.md](RESEARCH.md) — hypotheses H1–H4, metrics, sources
- [docs/survey_2026-11.md](docs/survey_2026-11.md) — ready-made solutions survey (2026-11-29)
- [docs/adr/](docs/adr/) — decision records · [CHANGELOG.md](CHANGELOG.md)
  (current era; pre-2026-12-12 epochs verbatim in
  [docs/CHANGELOG-archive-2026-11-29_2026-12-12.md](docs/CHANGELOG-archive-2026-11-29_2026-12-12.md)) ·
  [docs/VERSIONING.md](docs/VERSIONING.md)
