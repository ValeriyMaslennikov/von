# PLAN.md — Von Neumann Probe Simulator: Implementation Plan for AI Coding Agents

> **Read this file fully before writing any code.** The plan is written for an AI orchestrator-agent
> that delegates work to sub-agents. The owner supervises **stage by stage** (approval gate after
> every phase). All code, comments, identifiers and internal docs are in **English**; this plan is
> in Russian (owner's language). Domain truth is `docs/spec_ru.md` (the 20-section technical
> project, v1.0); global goals, hypotheses H1–H4, sources and the science action plan live in
> `RESEARCH.md` — read both. If this plan conflicts with the spec, **the spec wins** — open a
> ticket to reconcile them.

> **Иерархия документов (уточнение владельца 2026-12-10, «инструкции и ресерч в приоритете»).**
> `instructions.md` — мастер-дорожная карта и рабочий протокол (ЧАСТЬ XX: правила §27–§57,
> этапы §26 PHASE 0–12); `RESEARCH.md` — научная программа (ЗАЧЕМ). Данный PLAN.md —
> исполнительный план (КАК), подчинён им обоим. При конфликте:
> **instructions.md (этапы/протокол) + RESEARCH.md (наука/гипотезы) > spec_ru.md (домен) > PLAN.md**.
> VON — **симуляция** (научный инструмент, view-only клиент I-8), не компьютерная игра:
> формулировки «геймплей/игрок» в документации не используются. Соответствие систем этапов:
> Phase 0 PLAN ≈ PHASE 0–1 instructions; Phase 1–2 PLAN (мир/события) ≈ PHASE 1–2;
> Phase ASTRO/VIS/PHYS 1–12 ≈ PHASE 2–4 (космос, перелёты, надёжность); Phase 3–7 PLAN ≈
> PHASE 5–7; Phase 4 PLAN (zoo/мозги) ≈ PHASE 8–9; P8-исследования ≈ PHASE 12.
> Фактическая стадия на 2026-12-10: PHASE 0–3 закрыты, **PHASE 4 в работе** (срез
> 2026-12-09: RK4-верификация билетов + библиотека гравманёвров; см. README «Status»).

---

## 0. Agent Protocol (how to work with this plan)

### 0.1 Roles

- **Orchestrator** (you): owns `PLAN.md`, the ticket board, stage reports; never writes large
  bodies of code itself — it decomposes, delegates, reviews and integrates.
- **Sub-agents**: one ticket = one self-contained task for one sub-agent. Use research/read-only
  sub-agents for exploration (spec lookups, library surveys) and implementation sub-agents for
  code. Never hand a sub-agent a vague task: give it the ticket ID, the exact files to
  touch, the DoD checklist, and the relevant spec section numbers.
- **Owner (human)**: approves each stage gate, owns budget and secrets (API keys are set by the
  owner in `.env`, never committed, never printed by agents).

### 0.2 Stage gates (owner control: "по этапам")

1. Work proceeds **phase by phase** (section 7). Do not start phase N+1 before the gate of
   phase N is approved by the owner.
2. At a gate, the orchestrator produces `reports/STAGE-P<N>.md` using the template in
   Appendix C: what is done, test evidence, demo command, deviations from plan, decisions taken,
   open questions.
3. The owner replies approve / revise. "Revise" means: fix within the same phase, update the
   stage report, re-submit. Never silently roll scope forward.

### 0.3 Ticket rules

> **Update 2026-12-24 (owner directive §6/§7, night 42):** development proceeds in LARGE,
> logically complete batches (data model + physics + limits + integration + observability +
> tests + docs as one result), not micro-slices; the former "full suite after every merged
> ticket" rule is superseded by the tiered testing policy of `instructions.md §32`:
> targeted tests after local changes, integration checks after a large batch, the FULL
> suite ONCE at the batch's final integration. Coverage must never shrink.

- Every ticket has: `ID`, `Goal`, `DoD` (checkbox list), `Size` (S/M/L), `Deps`, and touches an
  explicit list of paths.
- Size means agent sessions: **S ≈ 1 session, M ≈ 2–3, L — must be split** into 2–4 sub-tickets
  before assignment. If a ticket overruns its estimate, stop and re-scope it — do not drift.
- One ticket = one PR-style change set: code + tests + doc updates + `CHANGELOG.md` entry,
  all in English.
- After every merged ticket the affected area tests must be green and the **determinism smoke
  test** must pass when simulation logic changed (see §4.10). Breaking determinism or budget
  caps is a revert, not a follow-up.

### 0.4 Invariants (hard rules, see §10)

Read §10 before every phase. Violations are never "fixed later".

---

## 1. Project Summary

A simulator of **autonomous self-reproducing agents** ("von Neumann probes") in which:

- Production is **physically verified**, not abstract crafting: a manufactured part has factual
  parameters (quality, mass, tolerance), assembly can fail, and a built unit either *actually
  works* under the simulated physics or does not (spec §3, §11 — fidelity classes A/B/C).
- Death is **irreversible** (owner decision "Жёстко"): a dead unit becomes a wreck; its lineage
  continues only through offspring built earlier.
- **Everything evolvable**: hardware genome, the brain (the *parent* decides which AI its child
  gets, from a "zoo" of small open models plus prompt/tool configuration), and production
  strategies. LoRA weight mutations are a later, cloud-funded stage.
- Knowledge is **inherited between generations** through a Verified Knowledge Ledger (VKL), and
  degradation of unverified knowledge is the core research question (hypotheses H1–H4, spec §20).
- The environment never helps agents ("ground-truth firewall", spec §23): an agent may be wrong,
  hallucinate, and die from it — but it can never edit the world's truth.

**MVP (the ladder ×2)**: on one planet's surface, unit A mines ore → produces parts through a
tech chain → assembles a child unit B (with A choosing B's brain) → B passes a qualification
test → B autonomously completes a full work cycle. Headless batch mode + realtime watch mode.

**MVP ≠ the whole project.** After the MVP the course is a product with a 3D client (owner
decision) and a research program (G0–G5, H1/H2 pairs, factorial ablations) — see §8.

Uniqueness measures from the novelty report that this plan embeds: VKL (P5), ground-truth
firewall as tested property (P1), knowledge-decay curve metric (P6), physical cost of
hallucination (P4/P6), inherited-defect tracking (P3/P5), API-as-standard contracts (P4),
run corpus (P6), preregistration template (P6), release discipline (P0).

---

## 2. Confirmed Owner Decisions (do not re-litigate)

| # | Topic | Decision |
|---|-------|----------|
| 1 | Local hardware | CPU-only, ~16 GB RAM, no usable GPU (≤4 GB VRAM, not used for LLM) |
| 2 | "Brain" provider | Z.ai GLM via OpenAI-compatible API, **budget ≤ $20/month**, hard client-side caps |
| 3 | Child brains | **Zoo strategy**: parent composes child's brain from open models 0.5–4B (run locally on CPU) + evolves prompts/tools/params; LoRA weight mutations — later cloud stage |
| 4 | Inheritance | **Everything** is inherited with mutations: body, brain, strategies, knowledge |
| 5 | Death | Hard, irreversible |
| 6 | Repository | **Private** during development; flip-to-public is an explicit owner decision at first-publication gate (P8) |
| 7 | 3D engine | **Godot 4** (chosen by assistant; owner delegated the choice) |
| 8 | Role of 3D | Client/viewer only + human confirmation of critical operations; no game logic in client |
| 9 | First client version | Minimum: watch a run, inspect a unit, approve critical ops, replay a saved run |
| 10 | Time modes | Both: realtime ticking for the client **and** headless accelerated batch runs |
| 11 | Thought cost | LLM token/cost accounting is charged against the unit (fitness and energy-adjacent credit), and logged in real $ |
| 12 | Code language | English (code, comments, internal docs); this plan and stage reports — Russian |
| 13 | Owner supervision | Stage gates after each phase |
| 14 | After MVP | Product course with 3D client; research program runs in parallel (§8) |
| 15 | Early visual client | Owner (2026-11-29): wants a viewable Windows **.exe** before the full MVP. Milestone **VIS** (§7) pulls a gateway slice + a Godot viewer with a scripted drone demo ahead of full Phase 2. Client stays viewer+commands only (I-8); the sim stays the sole truth-owner; batch determinism corpus unaffected |
| 16 | Star-system scale first | Owner (2026-11-29): start from the star/planet scale per spec §0.1/§2.1/§2.2: **5–10 realistic stars** with planets, ships flying between them **by physical laws but class-C** ("без подробностей"); clicking a planet opens its map, zooming shows the robots (current surface sim). Approach: **gradual approximation**. Scope change vs I-7: the world is now a seeded universe of ~10 real nearby stars; surfaces are per-planet (generated lazily from the episode seed + planet id); only the **focused** planet's surface is simulated (others frozen); interstellar travel is a class-C brachistochrone **time-jump event** (duration/energy computed from real physics, no trajectory integration); probe resources stay on the planet where they were mined, the ship hold is a separate mass pool. Full orbital mechanics, propellant bookkeeping and multi-surface simultaneity remain post-MVP |
| 17 | General stage 2026-12-47: direction E first | Owner: the next major engineering direction is **E — autonomous design & interstellar expansion** (BEFORE the storable repricing). Full TZ: `docs/TZ-AUTONOMOUS-INTERSTELLAR-EXPANSION.md` (E-1 diagnostics → E-2 design-channel/strategy → E-3 acceptance). No forced departure scripts, no game rules; physics stays the sole truth source |
| 18 | General stage 2026-12-47: first full chemical pair = LOX/LH₂ | Owner: the first full two-component production chain is **LOX/LH₂** (engine reference RS-25, O/F 6.0). Full TZ: `docs/TZ-LOX-LH2-PRODUCTION.md`. `storable` becomes an explicitly marked legacy mode (old saves/historical anchors only); repricing is a separate owner-gated migration party AFTER the working pair |
| 19 | General stage 2026-12-47: V-19 approved | Owner: V-19 (fuel reserve not in final_mass) is **approved for fixing** — cycle 6 of the general plan, after E and B; formulas fixed before code; honest re-pinning of affected anchors with differentials, untouched paths byte-identical. **[Dated night 57:] EXECUTED — kernel night 51, reconciliation nights 52–55 (N52 ledger exhausted), anchors rotated twice with dated differentials (canon §23.1/§23.2)** |
| 20 | General stage 2026-12-57 (documentation revision): plan N57–N61 | Owner: full Markdown revision first (reports/DOC-AUDIT-N56.md); then the registered sequence of large batches **N57 E-3 acceptance → N58 m0/burn-time math audit → N59 fixes + physical acceptance → N60 H1–H4 campaign preparation + preregistration → N61 first full campaign H2/H4**. Authoritative plan: `docs/TZ-PHYSICAL-ENGINEERING-REALISM.md` §26; continuation point — its §13 |
| 21 | Night 57 (continuation): N57–N59 EXECUTED | **[Dated, night 57 continuation]** E-3 acceptance closed point-by-point (reports/EXP-E3-ACCEPTANCE-N57.md — all §7 criteria GREEN after the N59 repairs; the honest scientific record of the ISRU-rate limit on long horizons); the N58 math audit measured all 12 burn classes (reports/N58-MATH-AUDIT.md — one hours' basis restored on the three diverging sites, canon §27); the strategic comparisons added (honest-leave from a dead well + the target re-choice through the menu's affordable rows — kernel untouched, no new constants); anchors 6/6 byte-identical; next large batch — N60 (canon §26.4) |
| 22 | Night 71 (self-directed, the registered continuation): the designed-engineering batch OPENED | **[Dated, night 71]** After PART XX completed (night 69) and its remainders closed (night 70), the shift executed the registered next stage — the **designed-class engineering batch** (PREREG-H1-DESIGNED-DIAGNOSTIC item (g): the founder re-specification under mission physics — the H1-designed and the designed-extended H2 campaigns are blocked until the class is viable). Two parallel subagents (N71-A + N71-B): the viability diagnostic INSTRUMENT (`scripts/n71_designed_diagnostic.py` + 19 pins, the uniform calibration arm proving the gate can say yes) + the founder RE-SPEC (lifter: the NTP-bus heavy-lift shape closing the measured TWR/ticket/bill gates; ferry: the N60-prescribed margin; pathfinder untouched; ONLY spec fields — zero physics touched; `fit_for_campaign=True` measured 2 seeds × 50 y: alive=3, deaths=0, strandings=0, bot_errors=0, landings=2, departures=3 per seed). The honest walls registered (reports/night-71-subagent-notes-N71A.md): a chemical bus can never land a full founder tank at Earth; the founders' whole-tank staged dv (17.54/16.95/25.92 km/s) is below the 20 km/s BOT child-design class floor (the floor binds the bots' own children, not platform-spawned founders); births=0 in the 50-y windows — the designed class's first-birth horizon is the next measurement. Next: the designed-class birth evidence (long windows) → the H1-designed campaign prereg |
| 23 | Night 72 (self-directed, the registered continuation): the birth-horizon measurement + the H1-designed campaign PREREG | **[Dated, night 72]** The registered route executed: (A) the **designed-class BIRTH-HORIZON measurement** -- the instrument `scripts/n72_birth_horizon.py` + `tests/test_n72_birthhorizon.py` (14 pins; the orchestrator executed N72-A directly after two subagent-launch adapter timeouts, the N67-B/N68-B precedent; commit c592f41): the n71 diagnostic's own loop shape extended with per-boundary resource/gate sampling -- the bot's OWN mirror arithmetic (`_child_build_cost`/`_build_fuel_need`/`_endowment_ok`) on an EXPLICIT clone design (the parent's genome0 verbatim; the mutation RNG never drawn), the one-shot feedback saved/restored, the bot's own `_norm` format; the GOLD non-perturbation pin: sampling ON vs OFF = byte-identical census counters. THE SWEEP (4 seeds 4200-4203 x 300 sim-y, 2-core paired-parallel, incremental per-seed JSON): births=0 on ALL seeds, wall=`hold_wall` on ALL -- the hold NEVER exceeded 3.3-21.1% of the child's clone cost (peak 9-58 t vs 225-300 t), the fuel NEVER the binder (18-23x over f_need; the lifter's tank GREW 33->473 t -- the ISRU loop accumulates propellant), the depot peaks 8.6-36.4 t, the fit pattern of night 71 reproduces (0 deaths/0 strandings/0 bot errors, landings 2 departures 3 per seed). THE REGISTERED FINDING (reports/night-72-orchestrator-notes-N72A.md): the designed class's first-birth horizon in 300-y windows is NOT a waiting time -- it is the measured POLICY WALL of the bot's own cargo cycle (a throughput economy: the hold is drained by ISRU/depot; a birth needs an INSTANT stock >= cost that the bot's own `1б) замок груза` policy structurally never creates); the owner fork (lighter child designs vs an accumulation policy) is the honest wall, never this shift's to decide. (B) the **H1-DESIGNED CAMPAIGN PREREGISTRATION** (`docs/prereg/PREREG-H1-DESIGNED-CAMPAIGN.md` + `tests/test_n72_prereg.py` 11 pins; the N72-B subagent, branch wt/n72b, merged by the orchestrator): registered BEFORE any campaign data -- the TEMPLATE 12 sections + the §13 dated addendum; designed arm vs the full-strength uniform control, paired FRESH seeds 4300-4305 (disjoint from every measurement seed), 500-y windows (covers the uniform first-birth range y~186-460 + 1.67x the n71 diagnostic; the compute price measured by a rate probe ~1.7 s/sim-y), the `survived_500` primary binary (the n71 fit clauses per run), the EXPLORATORY birth arm (births=0 registered as the honest open horizon, never a failure), the H2 §9 numpy statistics discipline, concrete confirm/refute/inconclusive thresholds, the exact campaign commands, the honest walls + §12 limitations; the §13 horizon addendum APPENDED by the orchestrator AFTER the sweep landed (the measured numbers cited, the criteria NOT touched -- the prereg discipline held). Acceptance: test_n72_birthhorizon 14/14 + test_n72_prereg 11/11 + test_n71_diagnostic 19/19, ruff 0 tree-wide, the full corpus + first_departure per the shift journal. Next: the campaign itself (the twin determinism check, then the two §11 commands designed->uniform, the report EXP-H1-DESIGNED-CAMPAIGN1.md) + the owner fork on the birth policy |
| 24 | Night 73 (self-directed, the registered continuation): the H1-DESIGNED CAMPAIGN executed END-TO-END -- the full grid collected in one shift | **[Dated, night 73]** The registered route executed to the letter: the twin determinism check, then the two SS11 commands. SHIFT CONTEXT: the THIRD consecutive sandbox rollback at the shift's start (the repo at the night-67 wave-2 tree d12dc55) -- restored this time DIRECTLY from origin (the network was available: `git fetch origin main` + ff-merge, 54 commits, d12dc55 an ancestor, ZERO loss; verified immediately: ruff 0 + the night-72 batteries 42/42). THE CAMPAIGN TREE fixed by the dated line in `runs/h1dc1/MANIFEST.md` BEFORE the first run (2027-01-01 09:05 UTC): 29a956b (the prereg registration commit), executed from the DETACHED worktree /home/z/my-project/wt_h1dc1 -- vnp_sim/ and scripts/ untouched between registration and start; the tooling (the slice merge `scripts/h1dc1_merge.py` + the fleet-grouped statistics `scripts/h1dc1_stats.py`, the prereg SS9 fixed methods from campaign_stats.py) committed BEFORE data (e061807). THE TWIN: seed 4300 x designed run TWICE -- the records BYTE-IDENTICAL (sha256 983fac3d...); the BONUS cross-restart determinism: designed_A[4300] == twin_a byte-for-byte (a different process, a different moment, the same tree). THE GRID (each arm collected as two paired-parallel 3-seed slices per the registered 2-core cap, incremental per-run appends canon 26.5, the mechanical merge -- records untouched, summary rebuilt by the runner's own campaign_summary): designed 6/6 -- ALL survived_500=1, ZERO deaths/strandings/bot_errors, births=0 on all six (the registered OPEN-HORIZON honest outcome; the N72-A cargo-cycle policy wall CONFIRMED on the fresh grid), >=2 landings per seed, families chemical>NTP + ion>NTP + NTP>NTP, stars_visited=1; uniform 6/6 (the full-strength control, never weakened, never outplayed) -- ALL survived_500=1, ZERO deaths/strandings/bot_errors across ALL 12 runs, births: seed 4300 = 2 children first_birth_year=274.0 (inside the measured uniform band y~186-460), five other seeds births=0, the children's honest K(g) {observed:3, verified:0} under the 'all' policy, pure nuclear-thermal families. THE STATISTICS (SS9 fixed toolkit): survived_500 6/6 vs 6/6 (Clopper-Pearson [0.541,1.0] both; the paired sign on the primary n=0 nonzero pairs); births U=15 (P(U<=u)=0.500, delta -0.17) -- no difference; landings U=5 with the EXACT permutation tails P(U<=5)=0.00649/P(U>=5)=0.99459, Cliff's delta -0.72, the paired sign 6/6 seeds uniform>designed; bot_errors and stars_visited identical (U=18, delta 0); isru_refined U=13 (P(U<=13)=0.242) descriptive. POST-HOC (explicitly marked in the report, no SS10 criterion rides on them): the sign_test clipping at the 6/6 extreme (the exact binomial two-sided 2*2^-6=0.03125) and the p_two_sided_approx doubling the wrong tail at low U (the same permutation's lower tail 0.00649 -> two-sided 0.013). THE VERDICT (SS10 applied mechanically): the CONFIRM-DIRECTION criteria MET on the designed arm (>=4/6 alive [6/6], zero stranded_in_orbit, >=1 landing per run [13/2/2/2/2/2]); the refute criteria ABSENT; the birth arm: births=0 on all six -- the honest 'horizon beyond 500 y on this grid' measurement. NO outcome claimed as an H1 verdict (the camera measures the designed LAYER; the literal physical-vs-abstract contrast stays the owner's decision, SS12.1). THE REPORT: `reports/EXP-H1-DESIGNED-CAMPAIGN1.md` (the verbatim H1 hypothesis, the design/metrics/statistics mirroring the prereg, the per-seed tables, the marked post-hoc section, the limitations, the mechanical interpretation, the reproduction commands); the data: `runs/h1dc1/{designed,uniform}/{metrics.jsonl,summary.json}` + stats.json. Registered NEXT: (a) the confirming camera with the power calculation by the MEASURED spread (the survival spread is 0 -- the birth arm is the differentiator); (b) the OWNER FORK stays open: the birth-policy fork (lighter child designs vs the bot's accumulation policy) -- never this shift's to decide. Owner gates untouched: VON_CAUSAL_GEO, VON_TYPED_MINING, VON_SURVEY_BRAIN. ACCEPTANCE: the full corpus on the final tree 162 files 8 chunks (the new scripts/corpus_chunks.py stride-8 composition) -- 7 chunks rc=0 first-run; the single chunk-8 failure caught ANOTHER latent interaction bug of the night-68 class: scripts/bench_time_modes.py's finally HARDCODED ANALYTIC_WARP=False against the shipped default True, corrupting the geo7 battery in any chunk that ran bench_tolerances+geo7_integration in one pytest process (invisible under the old composition); the fix (save/restore the ORIGINAL value, the night-68 pattern) + the chunk 8 re-run rc=0 (219 tests); first_departure detached rc=0 (7/7); ruff 0 tree-wide. The bundle von_n73.bundle (base 29a956b = the last GitHub commit) follows the registration commit |
| 25 | Night 74 (owner directive 2027-01-01): NEW GENERAL TZ registered -- the final GEO qualification + the manufacturing system; Stage A (GEO-C) launched | **[Dated, night 74]** The owner delivered the two-part general TZ (base `c00dc8a` = the last GitHub commit; the FOURTH consecutive sandbox rollback at the shift's start -- restored by fetch+ff-merge from origin, zero loss). THE TZ INGESTED into documentation FIRST (the TZ's own section 29 demand): docs/TZ-PLANETARY-GEOLOGY.md CHAST XXI SS68-SS74 (GEO-C1..GEO-C5 + the GEO closure criteria; canonical for the qualification) + the NEW canonical doc docs/TZ-MANUFACTURING-SYSTEM.md SS1-SS21 + appendix A (MFG-1..MFG-9, stages A-I, the 16 completion criteria, the 22-step end-to-end demo scenario, the unified chain deposit->..->new probe, failure as a valid physical outcome) + the instructions.md v1.33 registration (doc map row, dated section 3.10) + docs/ROADMAP_PHASES.md 26.10 (the stage table) + this row. THE EXECUTION ORDER: Stage A (GEO-C) first -- the three parallel subagent batches: GEO-C1 (the implementation map of GEO-8..GEO-13 + the unified-geological-truth qualification battery over the 10 mandatory checks + the background material), GEO-C2 (the extended-seed-grid diversity qualification + the rare 16th-type statistics without seed-fitting + the mantle boundary documentation), GEO-C3 (the natural-planet autonomous survey scenarios, no prepared deposits, both successful AND unsuccessful missions + the fleet-level planet-choice test); then GEO-C4 (the four processing limitations: collectorless flotation -- the collector-synthesis feasibility from geological sources, no free xanthates; the single-contact H2SO4 balance audit; the boron five-distinctions check; the cross-world EV contract without activation) + GEO-C5 (the owner-gate evidentiary report; the gate-combination consistency VON_CAUSAL_GEO x VON_TYPED_MINING x VON_PROD_CHAIN; the shipped gate values NOT touched). The MFG stages B-I open AFTER Stage A closes. Owner gates untouched. The shift bundle follows the registration commit | **[Dated, night 74 COMPLETION]** STAGE A (GEO-C) EXECUTED IN ONE SHIFT: GEO-C1 EXECUTED (the implementation map reports/GEO-C1-MAP.md + the battery tests/test_geo_c1_truth.py 12 pins -- ALL TEN mandatory checks of section 69.2, the background-material pin, the unified-chain pin; NO genuine causal bug found -- every check passed on the shipped tree); GEO-C2 EXECUTED (the registered grid 42+43..58 = 456 landable bodies through the sim's own construction path; scripts/geo_c2_scan.py + the committed runs/geo_c2/scan.json, the full re-run BYTE-IDENTICAL; the 15 TZ classes populated incl. the honest poverty -- 104 poor-surface + 1 resource-deficient body; the 16th type seafloor-massive-sulfide: ZERO/456 with the genesis conditions read from the code's own gates, the capability proven at both halves (the case-B history + the block cascade + the surgical fixture), the honest frequency < 1/456, NO generator bias (the corpus-wide contrapositive), absence = a valid outcome; the mantle documented as the first-version boundary -- the four 70.2 bullets); GEO-C3 EXECUTED (the natural missions with NO prepared deposits: the successful iron-rich autonomous 10-year mission -- 4 landings, 80 ops, ~31.9 t, the LOX/LH2 line CLOSED; the unsuccessful insufficient world -- the honest refusals (no_ore, cell_depleted), the fuel line never closes, zero materials/children -- a valid outcome; the leak control on the record; the FLEET-LEVEL planet-choice policy pinned (the my_bot launch policy by its OWN facts, the bad-target discipline, the None decline); the records deterministic); GEO-C4 EXECUTED (reports/GEO-C4-LIMITS.md -- collectorless stays the v1 boundary represented in the tech facts (the collector synthesis needs three absent circuits); the single-contact H2SO4 balances 1e-9 + the canonical skipped-list; the boron five distinctions pinned, the 0.05 proxy never substitutes; the cross-world EV contract defined, the activation FORBIDDEN until the energy ledger); GEO-C5 EXECUTED (reports/GEO-GATES-EVIDENCE.md -- the six-point evidentiary report per gate, the combination consistency CAUSAL_GEO x TYPED_MINING x PROD_CHAIN (no contradictory combination exists -- one predicate books_active), the owner-proposal table; the shipped gate values NOT touched). ACCEPTANCE: 25 new pins; the adjacent batteries green; the full corpus 8 chunks on the final tree + first_departure 7/7 + ruff 0 (the acceptance logs scripts_n74_*). NEXT: Stage B (MFG-1 materials and lots) opens AFTER the owner's closure decision on the geo qualification (or the owner's explicit direction to proceed without pause) |
| 26 | Night 75 (the owner's standing mandate -- continue without pause): ЭТАП B (MFG-1 materials and lots) of docs/TZ-MANUFACTURING-SYSTEM.md section 5 EXECUTED | **[Dated, night 75]** Base `cf58bb3` = the last GitHub commit [night 74 pushed by the owner; the FIFTH consecutive sandbox rollback at the shift's start -- the repo sat on the night-67 tree d12dc55; restored BYTE-EXACTLY from the bundle chain von_n67(d668797)->n68->n69->n70->n71->n72->n73->n74, zero loss -- the bundle protocol survived again; the standing owner mandate is the explicit direction to proceed]. THE SHIFT'S THREE BATCHES: (1) THE MATERIAL CATALOG (section 5.1) -- engineering/materials.py ADDITIVE: the Fact (use-point, honest band, data_class in {handbook-B, sim-product-C, unknown}, basis) + MaterialSpec + CATALOG over ALL 9 LIBRARY materials [band compositions with the EXPLICIT balance element per alloy; the polymer honestly carries NO elemental band; density/yield/ultimate/hardness-HB/elongation/service-temp/melt solidus-liquidus/IACS/corrosion/vacuum-compat ASTM E595-class/radiation/workability -- brittle materials NEVER fabricate ductility; Regolith-sinter honestly sim-product-C; the PEEK melt band honestly spans Tm-to-degradation so the use-point sits inside]; the cross-consistency with the frozen LIBRARY is PINNED (every shared use-point equals the LIBRARY value EXACTLY). tests/test_mfg1_catalog.py 12 pins. (2) THE BATCH ENTITY (section 5.2/5.3) -- NEW engineering/matbatch.py [subagent N75-B, the one adapter launch that survived tonight; both N75-A launches timed out empty -- the N72/N74 precedent, the orchestrator executed the catalog batch itself]: MaterialBatch [deterministic bid, mass, deposit provenance rows, booked product mass, purity+class, phase, route, bounded history] + the pure ledger ops [create/merge mass-weighted 1e-9 with the material-mismatch refusal, split proportional, FIFO draw with the honest short and zero-row retirement, consolidate at LEDGER_CAP 64 (the registered Class-B administrative consolidation -- provenance is NOT lost), validate]. tests/test_mfg1_batches.py 17 pins, the layer contract green. (3) THE RUNTIME SEAMS -- the orchestrator: add_ore gains the optional dep table (the GEO-12 parcel-provenance chain continued onto the ship), drain_ore_book drains the dep book UNCONDITIONALLY [THE HONEST FIND: the pre-MFG-1 guard gated the typed/contained drains behind a non-empty parcel WATER book -- in a dry typed world a plain hold take left the composition books un-drained; NOT silently changed -- the dep book now drains unconditionally, the water/typed blocks keep their guard, the edge is REGISTERED for the next batch's review], refine_move_contained moves the drawn dep share ore->feed through the same mass geometry, smelt_materials CREATES THE BATCH [deposits = the drawn share of the feed provenance, booked = the PRE-DRAIN drawn product row, purity = booked/produced with the honest class realized-book-B | proxy-crust-C, route the ATTESTED stages only, the ledger cap consolidation], fabricate_part drains the ledger FIFO with the SAME mix the pool pays [the payload carries the drawn bids + deposits], recycle_scrap's per-alloy remelt creates the REMELT batch [route scrap-remelt, no deposit rows -- the honest registered gap, purity 1.0 remelt-alloy-B: the output IS the alloy] -- the TZ's own rule 5.2 (two batches of one material are NOT automatically identical) made REAL: the mined batch vs the remelt batch of the same Steel-304 differ in origin, deposits, purity class. THE INVARIANT (pinned): the batch ledger is a PROVENANCE VIEW of the materials pool -- sum(batch masses) == materials[m], never a second mass ledger; partitions_total never counts it. GATES: batch creation only under books_active(); closed -- no key is ever created, the corpus stays byte-identical (pinned). tests/test_mfg1_runtime.py 6 pins [the E2E chain, the non-identity, the FIFO draw, the hold-take drain, the gates-closed identity, save/load replay + determinism]. WAVE 2 (the same shift): MFG-2 SLICE 1 -- NEW engineering/processes.py (the formalized PROCESS registry: ProcessSpec over ALL 23 TZ section-6 classes with the GEO-C1-MAP four statuses -- works/works-gated/library/ABSENT; the honest absent rows the graph CARRIES: metal electrowinning, powder metallurgy, sintering, rolling, extrusion, welding, heat treatment, coating, surface treatment; energies tied PROGRAMMATICALLY to the code's own constants) + ROUTE_EDGES (the static route DAG: the alternatives refine-vs-beneficiate and machine/cast/additive, the REWORK edges reprocess-tailings/remelt/recycle-scrap, the ABSENT edge leach-liquor->electrolyze-metal) + route_feasible (the AI-facing validator of technologically valid routes -- named refusals for unknown/absent/disconnected/gate-closed/not-proven, never an exception). tests/test_mfg2_routes.py 12 pins. THE CORPUS DATA FIND: night-74's runs/geo_c2/scan.json was NEVER committed (runs/ untracked -- it died with the sandbox rollbacks; the corpus caught it at chunk-4 collection); regenerated deterministically by the committed scripts/geo_c2_scan.py (456 bodies, the rare 16th type 0) and COMMITTED force-past the ignore -- the registered lesson: acceptance data a battery reads at module level must live in git. ACCEPTANCE: the four new batteries 12+17+6+12 green; the broad adjacent battery green; the full corpus 168 files 8 chunks (1-3/5-8 rc=0 first run; chunk 4 caught the missing data file at collection, regenerated + committed + re-run green with the full file list -- the night-68/74 pattern, scripts_n75_corpus_chunk4_rerun.log); first_departure detached 3/3 fleet healthy 0 bot errors; ruff 0 tree-wide. NEXT: ЭТАП C continuation -- MFG-2 slice 2 (the runtime route-consumption wiring: the verbs choose valid multi-op routes with per-operation accounting) |

---

## 3. Hardware & Budget (what runs where, and what power is needed)

### 3.1 Current machine (Tier 0 — confirmed: CPU-only, ~16 GB RAM)

Sufficient for phases 0–7 and the MVP: tick simulation (numpy-friendly data, few hundred
entities at most), zoo models 0.5–4B in Q4 quantization (~0.5–3 GB RAM per instance,
plan for **≤ 3 concurrent local instances**), batch episodes with GLM-API brains limited by
rate/cost caps rather than hardware.

Not sufficient for: local 7B+ inference at scale, LoRA training, hundreds of parallel
episodes, multi-architecture population studies (H4) with local brains.

Practical limits to encode in config: local brain concurrency default `3`;
batch episode parallelism default `min(cpu_cores - 1, 4)`.

### 3.2 What power is *needed* per stage (owner's original question, answered)

| Tier | Hardware | Opens up | Needed at |
|------|----------|----------|-----------|
| 0 | 4+ core CPU, 16 GB RAM, SSD 50 GB (owner has this) | MVP ladder, zoo 0.5–4B, G0–G2 small runs | Phases 0–7 |
| 1 | +32 GB RAM (total 48) **or** GPU 12 GB VRAM (e.g. RTX 3060) | Local 7–8B Q4 brains (≈5 GB/instance), 6–10 concurrent local instances, small QLoRA experiments locally | Phase 8 evolution runs |
| 2 | 2×12 GB GPU or hourly cloud GPU rental, 64 GB RAM | Hundreds of episodes, H4 multi-architecture populations, factorial ablation 2×2×2 with statistical power | P8+ research program |
| Cloud | RTX 4090-class ~$0.3–0.5/h | QLoRA weight mutations of 1–4B models (only stage that *requires* GPU) | Optional, post-MVP decision |

**Budget rule**: API spending is capped in code (`LLM_MONTHLY_BUDGET_USD`, default 20) and per
episode (`EPISODE_COST_CAP_USD`). When the monthly cap trips: automatic downgrade to the local
zoo tier, batch runs pause. Rough sizing (estimate, verify at P4): one ladder E2E run with an
LLM brain ≈ 100–400 LLM calls → dozens of ladder runs fit in the $20 cap with the cheap model
tier doing routine ticks and the strong tier reserved for design/assembly decisions.

### 3.3 Secrets & config hygiene

`.env` (git-ignored) holds `LLM_API_KEY`, `LLM_BASE_URL`. Agents must never print keys, never
write them into logs or the run corpus (corpus scrubbing is a P6 ticket DoD item). The key must
be a **standard pay-as-you-go API key** from the z.ai console — Coding Plan subscription keys are
contractually limited to supported tools and cannot drive the simulation
(docs/survey_2026-11.md §2.1).

---

## 4. Architecture

### 4.1 Components (monorepo)

```
┌──────────────────────────── your PC (CPU) ────────────────────────────┐
│  vnp-sim (Python core)          llama-server(s)         Godot 4 client │
│  ┌────────────────────┐  HTTP  ┌──────────────┐   WS    ┌───────────┐ │
│  │ SimEngine (ticks)  │◄───────►│ zoo 0.5–4B   │         │ 3D viewer │ │
│  │ World / Units      │        │ (gguf, Q4)   │         │ approve   │ │
│  │ Production / QA    │  HTTPS │──────────────│         │ replay    │ │
│  │ Genome / VKL       │───┐    │ GLM API      │         └─────▲─────┘ │
│  │ Lineage DB (sq)    │   │    │ (cloud,      │               │WS     │
│  └─────────▲──────────┘   │    │  strong tier)│        sim-gateway    │
│            │Observations  │    └──────────────┘        (FastAPI+WS,   │
│       BrainProvider      │                            optional proc) │
│       (unified interface)│                                           │
└──────────────────────────┼───────────────────────────────────────────┘
                           ▼
              runs/ (JSONL events, snapshots), SQLite lineage DB, parquet aggregates
```

- `vnp-sim` — the simulator + agent runtime (single Python package, console entry points
  `vnp-sim run`, `vnp-sim batch`, `vnp-sim replay`, `vnp-sim gateway`).
- `BrainProvider` — one interface, two backends speaking the same OpenAI-compatible protocol:
  cloud GLM (strong/cheap tiers) and local `llama-server`. The unit's code never knows which.
- `sim-gateway` — optional FastAPI+WebSocket process for the Godot client (off in batch mode).
- Client is a pure consumer of snapshots and a producer of approvals. **No simulation logic in
  the client, ever** (invariant I-8).

### 4.2 Deterministic tick core

- `SimEngine.step()` advances the world one tick (1 tick = 1 sim-minute, see spec §2/§14 scale).
- All randomness via a seeded RNG registry: `rng("mining", episode_seed)`, `rng("quality", …)`.
  No `random.` / `np.random.` direct calls anywhere outside the registry (CI-enforced).
- **Time modes** are wrappers over the same `step()`:
  - `batch`: no sleeps, episodes in a process pool, event logging always on;
  - `realtime`: wall-clock paced ticks, snapshots pushed to the gateway, human approvals may
    pause the world (pausing is a mode concern, not a sim concern).
- Agents do **not** decide every tick: decision cadence = every `DECIDE_EVERY_TICKS` (default 20)
  and immediately on events (arrival, machine done, damage, death nearby, blueprint ready).
  This is the primary cost-control lever (§11 of decisions).

### 4.3 World model (MVP scope)

One star system, one planet. MVP deliberately freezes scope (invariant I-7):

- Surface: seeded heightmap grid 64×64, terrain types → movement cost, several mineral deposit
  fields (3 resource kinds: regolith, metal ore, silicates — align names with spec §2.4).
- Day/night + temperature: sinusoidal solar curve → charging rate and thermal class-C penalties.
- **Interstellar transfer, orbital ops and landing are class-C stubs** (spec §2.2, §11.3): a
  scripted "arrival" event sequence, no orbital mechanics in MVP. A stub emits the same events
  the future real model will, so nothing upstream depends on the stub.
- Truth lives in exactly one place: `WorldState`. Observations are **immutable snapshots**
  (pydantic models, validated). Units hold no world state, only cached beliefs (their own
  memory) — which may be wrong (that's the science).

### 4.4 Genome contract (the evolvable unit design)

```jsonc
// genome v1 (full JSON Schema generated from pydantic models — P5-T01)
{
  "hardware": {           // from the parts catalog + parameter jitters
    "chassis": "ch-std-1", "drill": "drill-2", "manipulator": "man-1",
    "sensors": ["nav-cam", "spectrometer-1"],
    "power": {"battery_kwh": 12.0, "solar_m2": 2.0},
    "modules_seed": ["fab-basic-1"]        // pre-installed modules (spec §14.3 allows some)
  },
  "brain": {
    "base_model": "qwen2.5-1.5b-instruct-q4",   // zoo entry
    "system_prompt": "promptlib.engineer.v7",   // mutable pointer into prompt library
    "toolset": ["mine", "craft", "move", "build", "vk_query"],
    "temperature": 0.2, "decide_every_ticks": 20,
    "reflection": {"enabled": true, "every_ticks": 200}
  },
  "production_strategy": {
    "qa_threshold": 0.62,            // accept/reject quality gate
    "recipe_preference": ["metal", "structural", "chassis"],
    "fallback_policy": "retry_then_salvage"
  },
  "knowledge": {"ledger_ref": "vkl:lineage-42", "inherit_policy": "verified_only"},
  "lineage": {"parent_id": "unit-17", "generation": 3, "mutation_log": ["…"]}
}
```

Mutation operators (registry, each is a small pure function + test): numeric jitter within
catalog constraints; brain: swap zoo entry, prompt mutation (LLM-assisted paraphrase, budgeted),
toolset add/drop, cadence/temperature jitter; strategy: threshold jitter, preference reorder.
Crossover / sexual reproduction — Phase 8 (MVP is asexual: clone + mutate by parent decision).

### 4.5 Brain layer

- `BrainProvider.complete(messages, schema, tier) -> StructuredResult` with retries
  (tenacity), per-call usage/cost capture, and hard budget checks.
- Structured outputs: pydantic schema → JSON Schema; cloud: Z.ai supports only `json_object`
  (no `json_schema`/strict mode) → schema in system prompt + `json_object` + pydantic repair
  loop (via instructor); local: llama.cpp built-in json-schema/GBNF grammars — tiny models
  must be constrained, not trusted. Determinism: every local call pins `temperature: 0`
  (greedy) or a fixed seed; the llama.cpp build id is recorded in every run manifest (replay
  exactness is build-scoped).
- **Zoo qualification bench (P4-T07)**: every candidate model passes a micro-task suite
  (navigate, mine, craft a part, answer a VKL query) before it may be referenced by a genome;
  scores stored → this is the parent's design space.
- **Hallucination injector**: `p_hallucination` knob in the provider wrapper — with probability
  p (seeded RNG!), a mutation strategy perturbs the model's structured output *before* env
  validation (swap a parameter, point at a wrong deposit, inflate a quality claim). This makes
  hallucination a controlled experimental variable → "physical cost of hallucination" metric
  (§8). Default 0 in normal runs.
- In-sim multi-agent crewing (geologist/engineer/QA specialists) is **out of MVP scope**;
  the brain interface is designed so a "crew" is just a composite provider added in Phase 8.
  The unit-level task→sub-agent delegation the owner asked about is covered two ways:
  (a) the coding-agent orchestration protocol in §0, and (b) the composite-provider extension
  point here.

### 4.6 Production & quality (the scientific core)

- Parts catalog + tech-operations graph as data (JSON + networkx DAG): ore → metal → structural
  parts → chassis / mechanical components → assembly. Machines (refinery, fabricator) occupy
  tiles, have throughput, wear, energy draw.
- Every operation produces a part with **factual quality** q ∈ [0,1] (seeded roll driven by
  machine wear, operator state, material grade); assembly enforces compatibility + quality
  gates; scrap is real waste.
- **Hidden defects** (spec §4.3): assembly can insert a latent defect (probability depends on
  quality margins); a latent defect fires later (seeded failure-time distribution). Defect
  records follow the genome lineage → inherited-defect metrics (§8, P5-T06 queries).
- A manufactured unit **works or doesn't**: qualification test (P3-T06) exercises power-up and
  actuator checks against the same physical models; there is no "success by declaration".

### 4.7 VKL — Verified Knowledge Ledger

- Entry: `{id, kind(blueprint|recipe|world_fact|procedure), content, origin(agent, episode, tick),
  verification: {status: verified|refuted|unverified, evidence_ref}}`.
- The **Experiment API** (spec §9) is how entries get verified: a unit declares a micro-experiment
  ("drill X on rock Y"), the environment resolves ground truth (it is the only verifier), result
  → VKL entry with evidence link. Agents can also write *unverified* entries (beliefs, rumors).
- Inheritance policies (per experiment config): `all` / `verified_only` / `all_with_mutation`
  (unverified entries mutate on transfer). This switch is the H2 axis — build it as config,
  never as hardcoded behavior.

### 4.8 Death & lineage

- Death is terminal: unit → wreck entity + salvage pile; its genome and full event history are
  already persisted in the lineage DB (SQLite). No resurrection code paths (invariant I-2).
- The lineage DB is the scientific record: genomes, deaths (+causal trace), defects, VKL diffs
  per birth. Schema built in P5-T06, but **written to from day one** (P2 onwards: unit table).

### 4.9 Transport & Godot client (minimum viable viewer)

- Protocol: pydantic models → JSON Schema (single source of truth in `vnp_sim/protocol/`).
  Snapshot ~N Hz (default 2) + event stream + approval requests; commands: approve/reject,
  pause/resume, step-one-tick, load-replay.
- Godot 4 (GDScript) scenes: planet surface grid, units as primitives with tiny state banners,
  camera pan/zoom, HUD panels (energy/wear/current thought/cost ticker), event log feed,
  modal approval dialogs, replay scrubber. No physics engine use in client; no AI in client.

### 4.10 Ground-truth firewall — how it is enforced, not just declared

1. `WorldState` mutations are confined to the `sim/world/` package; units and brains receive
   frozen snapshots (pydantic frozen models).
2. Agent outputs are **proposals**: every action is validated against physics/catalog/budget by
   the sim; the sim computes outcomes with its own RNG — agent-stated outcomes are ignored.
3. Property tests (hypothesis): for any agent message sequence, world invariants hold
   (mass/energy conservation on closed systems, no truth writes, death finality).
4. CI golden-seed determinism test: same seed → byte-identical event log in batch+replay modes.

---

## 5. Ready-Made Solutions — use these, build nothing here

> Owner's explicit requirement: no reinventing wheels. Anything not in the "build" column of
> §4 must come from this table. If an agent discovers a better library mid-phase: stop, post a
> one-page comparison in the stage report, swap only with owner approval.

| Need | Take | Notes / what it replaces |
|------|------|--------------------------|
| Arrays, numeric models | **numpy** | All class-B/C physics models |
| Contracts & schemas | **pydantic v2** (+ pydantic-settings) | Genome, observations, actions, protocol; generates JSON Schema for providers/client |
| Tech-tree & graphs | **networkx** | Production DAG, topological order, grid pathfinding graphs, lineage trees |
| LLM protocol (cloud) | **openai SDK** (pin `>=3,<4`) → `https://api.z.ai/api/paas/v4/` | Tiers pinned (survey 2026-11-29): strong `glm-5.3` (reasoning_effort=low), cheap `glm-5.3-flash`, free fallback `glm-4.7-flash`. **Standard pay-as-you-go API key only** — Coding Plan subscription keys cannot drive the sim. **Re-verify IDs at P4 start** (GLM-5.4 API launch pending) |
| LLM protocol (local) | **llama.cpp `llama-server`** | Same OpenAI-compatible protocol for zoo models; subprocess supervisor in P4-T06 |
| Structured output (local) | llama.cpp **GBNF / json-schema grammars** | Do not trust 0.5–4B models with free-form JSON |
| Structured outputs (client) | **instructor** | Unified pydantic validation + retry/repair loop over both OpenAI-compatible backends (P4-T02/T03); owner-approved survey addition (2026-11-29) |
| Retries / resilience | **tenacity** | Backoff, circuit-breaker-ish guards around API calls |
| Logs | **structlog** → JSONL | Event log IS the run corpus — structured from day one |
| Local DB | **SQLite** (stdlib) | Lineage DB, runs index. No Postgres/Redis/Kafka — overkill |
| Analysis | **duckdb** or pandas + **parquet** | Notebook-friendly aggregates over JSONL/SQLite |
| Survival stats | **lifelines** | Kaplan–Meier curves for survival metrics (spec §16.2); pins pandas<3 → run the analysis env on CPython 3.14 or hand-roll KM/log-rank — decide at P6 (survey §3 watch list) |
| Stats tests | **scipy.stats**, statsmodels | Group comparisons in experiment reports |
| Quick plots | **matplotlib** | Experiment report charts |
| Gateway | **FastAPI + uvicorn + websockets** | Optional realtime transport; disabled in batch |
| 3D client | **Godot 4** (GDScript; pin 4.7.2-stable, bump to 4.8 when stable) | Chosen by delegation; free, light, runs on any GPU/iGPU |
| Env & tooling | **uv**, **ruff**, **pytest**, (+ **mypy** optional per ticket), **hypothesis** | Lint/format/property tests |
| CI | **GitHub Actions** (private repo) | Lint + tests + determinism smoke |
| Zoo downloads | **huggingface_hub** CLI (≥1.2, HF_TOKEN, ungated repos only) | GGUF Q4 quants of: Qwen3-4B-Instruct-2507, Gemma-4-E2B-it, SmolLM3-3B, Qwen3-1.7B / Qwen3.5-0.8B, Phi-4-mini (alt) — final list = bench survivors; roster per docs/survey_2026-11.md §1.2 (owner-approved 2026-11-29) |
| Changelog | manual **CHANGELOG.md** (Keep-a-Changelog) | Release discipline (P0-T06) |

**Explicitly NOT used** (documented so agents don't drift): ROS (no robots hardware), Unity/Unreal
(client is Godot; sim is headless Python), Celery/Redis/Kafka (process pool is enough), Postgres
(SQLite is enough), poliastro (unmaintained; MVP needs class-C stubs only — reconsider at P8 if
real orbital mechanics is scoped), heavyweight rigid-body physics engines (class-B models are
analytic; Godot physics is client-side only), Docker (not needed for a CPU single-machine dev
flow; revisit if a cloud LoRA stage is greenlit).

---

## 6. Repo Layout & Conventions

```
von-neumann-sim/
├── PLAN.md  CHANGELOG.md  README.md        # README: positioning vs FLE/Sid/DGM/electricsheephq (P0-T05)
├── docs/
│   ├── spec_ru.md                          # owner's 20-section technical project (domain truth)
│   ├── adr/ADR-001-stack.md …              # short decision records (1 per big choice)
│   └── prereg/PREREG-H1.md PREREG-H2.md    # preregistration template + first entries (P6)
├── pyproject.toml  uv.lock  ruff.toml  .github/workflows/ci.yml  .env.example
├── vnp_sim/
│   ├── config/      core/      # clock, scheduler, RNG registry, event bus
│   ├── world/       # WorldState, planet, deposits, weather  ← the ONLY truth-writers
│   ├── units/       # body, energy, wear, actions, death
│   ├── production/  # catalog, techops DAG, machines, quality, assembly, defects
│   ├── brains/      # providers (cloud/local), schemas, budgets, hallucination injector, zoo
│   ├── genome/      # genome models, mutation operators, VKL, inheritance policies
│   ├── lineage/     # SQLite schema & queries
│   ├── batch/       # runner, seeds matrix, record/replay, budget monitor
│   ├── metrics/     # survival, decay K(g), hallucination cost, thought cost
│   ├── protocol/    # pydantic → JSON Schema for gateway/client
│   └── gateway/     # FastAPI+WS (optional)
├── client_godot/            # Godot 4 project (GDScript), consumes protocol schemas
├── zoo/                     # model cards, download script, bench tasks (git-ignored weights)
├── tests/                   # unit + property + golden-seed E2E
├── scripts/                 # dev utilities (download_zoo.py, run_ladder_demo.sh …)
├── runs/                    # git-ignored: JSONL event archives, snapshots, parquet
└── reports/                 # STAGE-P<N>.md, experiment reports
```

Conventions: English identifiers and comments; conventional commits (`feat:`, `fix:`, `test:`,
`docs:`…); ruff clean; every public module has a docstring saying which spec section it implements;
no `random`/`np.random` outside `core/rng.py` (CI grep); runs/ and zoo weights never committed.

---

## 6.5. Phase depth audit (owner directive 2026-12-12: "качество каждой фазы важнее продвижения")

**Датированная запись (ночь 57, продолжение):** партия N57–N59 исполнена —
приёмка E-3 (reports/EXP-E3-ACCEPTANCE-N57.md), математический аудит
выжига (reports/N58-MATH-AUDIT.md), ремонт часов на одну базу зажигания
+ два стратегических сравнения (канон §27, коммит 740b97c; якоря 6/6
байт-идентичны). Следующая партия — N60 (подготовка кампаний H1–H4,
пререга ДО данных; предпосылки VKL/зоопарка — владельческие).

| Phase | Depth | Что закрыто проверяемо | Главные пробелы (честно) |
|---|---|---|---|
| 0 Foundation | deep | pytest 542, ruff, CI, детерминизм-свидетель | - |
| 1 World/MVP | deep | сидированный мир, golden-перезапуск | качество рельефа (terrain) — класс B |
| 2 Units/survival | deep | энергетика, износ, смерть I-2 | - |
| 3 Propulsion/Energy | deep (2026-12-14/15, Э7/Э8/Э9 + 3-E/3-T/3-R) | честный ростер + источники (docs/PROPULSION_REALISM.md), выведенные потолки, TWR-гейты, TRL-тиры; срезы 3-D/3-P/3-S закрыты: дроны на nuclear-thermal (честный пересчёт хопов pinned), электрический выжиг платит кВт (вариант отказ, insufficient_power до ценообразования), солнечный парус — шестая семья (IKAROS x10, ue=∞, тяга 1/r², потолок 0.5 км/с — демонстрационный диапазон, крыло design-канала); 3-E (2026-12-15): полная энерго-книга борта — реакторные блоки SP-100 как дизайн-железо (reactor_blocks 0..5 × 100 кВтэ/3600 кг — консервативный конец вилки 2770-3600 кг с источниками; предложение = ферма+реактор, шина режет СУММУ, валидатор судит СУММУ; ион — честный всесистемный NEP-класс); 3-T (2026-12-15): дросселирование выжига — ревизия варианта Э8 (ТЗ §4 п.3 допускал оба): θ = clamp(supply/demand,0,1), забронированная электрическая тяга ×θ, топливо по ue инвариантно, часы ×1/θ, сурс-тикеты/линия заправки/резерв посадки (θ_цели) переоцениваются с F_eff, межзвёздный accel ×θ, телеметрия публикует фактические кВт + поле throttle; отказ только при supply ≤ 0; 3-R (2026-12-15): ресурс/наработка реакторного блока — проектный ресурс 10 лет полной нагрузки (SP-100, AIAA 1991-3588: «full rated power over a period of ten years», «over 90% of initial power after 13 years», модель 92% при 1.3×), операционная банковка часов (выжиг — те же реальные секунды, что у двигателей, 1/θ при дросселе; цепочка — тот же elapsed, чем пейсит бюджет), per-block деградация термоконверсии (1.0 → 0.90 при 150 %), отказ при 1.5× — 0 Вт + REACTOR_BLOCK_FAILED, корабль жив (честная потеря мощности), рефит реактор не трогает, пре-3-R пикли читают нули (ТЗ §13) CORE-1 вариант A (2026-12-16, делегация владельца «прими решения», TZ-SIM-DEEPENING §16): бронирование множеством ступеней (booked-set) — спрос тикета = ступень буса, F_eff = Σ F_j·θ_j, часы t = dv·m0/F_eff, билет/меню по потоковой смеси ue_eff, отказ θ=0 сохранён; юниформ бит-в-бит (witness `d8e097c9…` цел); пины tests/test_mixed_stack_booking.py 18 | остаток: топливный пул (этап 3, пер-ступенные баки), межзвёздный accel бронирует каталожную тягу одной ступени (заявлено); V-8б ЗАКРЫТ (2026-12-16, сессия 13, TZ-SIM-DEEPENING §18, делегация): «занятая мощность» — бронирование θ·D·t во всех 7 точках исполнения выжига (at-ignition спрос, числа = публикуемому burn_power_kw), одностороннее разрешение в пользу тяги (гейт θ не тронут, ветка θ=0 сохранена), `chain_budget_kg` окна с выжигом = max(0, P·E − draw)/J·rigs, сброс штампом (bank→stamp→reset), легаси байт-в-байт (химия += 0.0 точно), witness `d8e097c9…` цел, зажим перегрузки → plant_busy, пин 7 |
| 4 Orbital mechanics | deep | Хоман+окна, гравманёвры (owner-gated), nav-погрешности | n-тельная интеграция — class-C упрощение |
| 5 Engineering | deep (2026-12-12, Э3/Э4/Э5 ТЗ TZ-MULTISTAGE-TECH) | компонентная сборка, QC; per-stage стек: геном несёт семью+долю топлива на ступень, обобщённая последовательная физика (своё ue на ступень), per-stage компоненты и стенды, гарантия рождения по ступени посадки (правило владельца 2026-12-07 дословно), решения пилота jettison/recycle (масса консервативна §9.2) | полные объекты ступеней (структуры+состав) — СДЕЛАНО (срезы 2–8 TZ-STAGE-OBJECTS, 2026-12-16/17) [ночь 29+: строка обновлена]; остаются: пер-ступенные БАКИ (вариант B, TZ-PHYSICAL-ENGINEERING-REALISM §9.4), переустановка двигателей между ступенями (§10.3); экономика запчастей на длинных миссиях |
| 6 Planetology | medium | генерация, частичная наблюдаемость | геология глубже коры; экзогеология событий |
| 7 Mining/Manufacturing | deep | цепочка, качество лота, отходы §9.2; рециклинг (2026-12-15, PHASE 10-3 п.2): рециклированная ступень бронируется как лом (фикс V-1), процесс рециклинга открывается доказанной практикой refine+smelt+fabricate по 8 (PROC_CHAIN_MIN), лом → feedstock (0.6 МДж/кг, потери 3 %, консервативная крошка CRUST_FRACTION сохранена); фикс V-9 — реактор банкует часы цепной работы; электроника (2026-12-15, PHASE 10-3 п.3): вафельная линия — второй открываемый процесс, fabricate ≥ 8 доказанных печатей (механика копит тот же реестр), отказ process_not_proven до бухгалтерии, потребление готового запаса не гейтится (факт склада); роверы — ТРЕТИЙ открываемый процесс (2026-12-16, сессия 13, TZ-SIM-DEEPENING §19, Р4 делегации): гейт fabricate ≥ 8 (только ветка фабрикации — корпусный резерв не производство, гарантия рождения 2026-12-07 дословно), энергопейсинг по справочнику тяжёлой машинерии БЕЗ новых чисел, МНОГОПЕРИОДНАЯ сборка (поправка реализуемости до кода: период ~4.3 т < 6 т машины — accrual rover_build_progress_kg, массовая книга атомарно в завершении, дисциплина 2026-12-08 дословно), износ по обработанной массе (те же два реестра печати), запись "rover" при завершении, штамп окна при каждом начислении, отказные поверхности process_not_proven/rover_in_build, телеметрия rover_builds + rover_build_kg аддитивна; пины tests/test_rover_process.py 14 | пер-сплавочный состав лома — с объектами ступеней (этап 3) |
| 8 AI Runtime | deep | протокол sim↔AI, firewall, чат, e2e 13/13 | - |
| 9 AI Evolution | medium | наследование памяти, вердикты эффективности | долгосрочные кривые деградации |
| 10 Tech Evolution | deep (2026-12-14, Э1+Э2+Э6+10-4 ТЗ TZ-MULTISTAGE-TECH/TZ-SIM-DEEPENING) | срезы 1-2 (см. выше) + Э1: HWM-реестр исторических вех — гейт монотонен (milestones/population_now в tech_progress); Э2: анти-фарминг — эксперимент = НОВАЯ доказанная конфигурация (fingerprint-реестр proven_designs); Э6 (PHASE 10-3): дефектность стенда от proven practice семейства (engine_maturity + НОВЫЙ engine_service_record, фактор 0.4+0.6·8/(8+exp) — формулы до кода, отказ не пишет); 10-4 (PHASE 10-4, 2026-12-14): компонентные поля дизайна — панели panels_m2 (2.2143 кг/м²), шина bus_kw (5.0842 кг/кВт, потолок chain_power_w и Э8-выжига), класс бака (материал оболочки, hoop-stress); энергобаланс шины ЖИВОЙ (power_deficit + новый bus_overrated), fingerprint Э2 канонизирует компоненты; 10-3 п.2 (2026-12-15, TZ-SIM-DEEPENING §14): ПРОИЗВОДСТВЕННЫЕ ПРОЦЕССЫ как открываемые технологии — вариант А (рециклинг первым): fleet-реестр chain_service_record (успехи только), гейт PROC_CHAIN_MIN = 8 × {refine,smelt,fabricate}, действие recycle_scrap в протоколе, наблюдение processes_proven; 10-3 п.3 (2026-12-15, §15): процесс №2 — вафельная линия (electronics_proven: fabricate ≥ 8, механика копит тот же реестр, отказ до бухгалтерии, бот честно пропускает недостижимые виды — линия открывается доказанной практикой); Q8 закрыт: пороги 8/32 сохранены по данным evo (PROPULSION_REALISM §5) | зрелостный гейт компонентных классов — вместе с классами TRL < 9; вариант Б (принципиально новые процессы) — долгосрочная цель |
| 11 Population | medium | линии, статистика | конкуренция/симбиоз линий |
| 12 Science platform | medium (2026-12-14/15, PHASE 12-1) | конфигурация экспериментов; пакет повторов scripts/batch_runs.py: сетка seeds×гейтов → JSONL метрик (форматы метанабора зафиксированы), сводка МЕДИАНЫ/КВАРТИЛИ по прогонам (не средние по живым), честные отказные ветки вымирания (extinct_runs + seed-список), воспроизводимость пакета байт-в-байт (I-3/I-5 на уровне пакета, пин) | экспериментальные кампании H1/H2 (PLAN §7 Phase 6) и метанаборы в DOI-ready виде |

Правило: фаза считается закрытой только при deep (конкретные числа +
источники + отказные ветки + e2e). Перевод shallow→medium→deep — явные
слайсы с приёмкой, не «галочка».

Развитие ведёт основной рабочий маршрут `docs/VON-NEUMANN-RESEARCH-PROGRAM.md`
(директива владельца 2026-12-15, этапы 0-6 с зависимостями и точками
согласования; зарегистрирован в instructions.md §3.8/§3.9): этап 1 —
физический аудит по docs/TZ-PHYSICS-FIDELITY.md, этап 2 — CORE-1 по
docs/TZ-CORE-1-MIXED-STACK.md (реализация только после решения владельца),
этап 3 — ступени как объекты по docs/TZ-STAGE-OBJECTS.md (архитектура на
согласование), этап 4 — производственные процессы PHASE 10-3 п.2,
этап 5 — интеграция с существующим AI-протоколом, этап 6 — кампании
RESEARCH.md. Эта таблица глубины остаётся критерием закрытия фаз.

[Ночь 29+ (2026-12-28):] действует КРИТИЧЕСКАЯ надстройка над маршрутом —
директива владельца 2026-12-20 «выполни это ТЗ без согласования»:
комплексная программа `docs/TZ-PHYSICAL-ENGINEERING-REALISM.md` (двигательные
системы/топливо/ступени/производство; повторный аудит V-1…V-17, журнал
автономных решений D-1…D-9, sourced-константы). Цикл 1 программы закрыл
V-10/V-13/V-14/V-15/V-16, спроектировал V-11/V-12/V-17 и вариант B
(TZ-CORE-1-VARIANT-B); согласование владельца на перечисленные пакеты
дано этой директивой заранее. Строки глубины выше не менялись: закрытия
регистрируются в реестре TZ-PHYSICS-FIDELITY §6 и CHANGELOG.

[Ночь 57 (документационная ревизия, датировано):] генеральный маршрут
живёт в каноне `docs/TZ-PHYSICAL-ENGINEERING-REALISM.md` (его §1–§1.3/
§13/§26): направления A/B/C/E и V-19 исполнены (сводка — канон §1.3,
строка «Исполнение»); следующий генеральный этап — план N57–N61
(приёмка E-3 → аудит m0 → исправление+приёмка → подготовка кампаний
H1–H4 → первая кампания H2/H4; канон §26). Эта таблица глубины
остаётся критерием закрытия PHASE-фаз (система отсчёта глубины),
не конкурирующим генеральным планом.

## 7. Roadmap — Phases and Tickets

> Gate rule (§0.2) applies to every phase. Sizes: S≈1 session, M≈2–3, L=split before assigning.

### Phase 0 — Foundation (repo, CI, conventions)

| ID | Ticket | DoD (abridged) | Size | Deps |
|----|--------|----------------|------|------|
| P0-T01 | Repo skeleton | layout per §6; `pyproject.toml` via uv; ruff+pytest run locally; `.env.example`; README stub | S | — |
| P0-T02 | CI | GitHub Actions: ruff, pytest, no-random-outside-rng grep | S | T01 |
| P0-T03 | Config module | pydantic-settings; all knobs of §3–§4 present (seeds, budget caps, cadence, endpoints, tiers, zoo paths) with defaults; tests | S | T01 |
| P0-T04 | Event bus + logging | typed events (pydantic), in-proc pub/sub, JSONL sink, every event has episode_id+tick | M | T03 |
| P0-T05 | Docs & ADRs | spec copied to `docs/spec_ru.md`; ADR-001 stack, ADR-002 Godot, ADR-003 providers; README positioning section vs FLE / Project Sid / DGM / ADAS / electricsheephq | S | T01 |
| P0-T06 | Release discipline | semver tags policy, CHANGELOG.md, version string in every run manifest | S | T01 |
| P0-T07 | Clock & scheduler | tick loop + wall-clock/fast modes behind one interface; pause/step for gateway later; unit tests | M | T03 |

**Gate 0**: CI green; `python -m vnp_sim.demo` ticks an empty world deterministically (same seed
→ identical JSONL), with logs.

### Phase 1 — Minimal world (MVP freeze)

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P1-T01 | Planet procgen | seeded 64×64 heightmap, terrain types, ≥3 deposit fields; parameters in config | M | P0-T07 |
| P1-T02 | Resource model | deposit kind/hardness/abundance/depletion; docs mapping to spec §2.4 | S | T01 |
| P1-T03 | Class-C travel stubs | scripted arrival event sequence replacing transfer/landing; stub documented as replaceable | S | — |
| P1-T04 | WorldState & snapshots | single truth object; frozen observation snapshots; save/load + seed; round-trip identity test | M | T01 |
| P1-T05 | Firewall tests | property tests: no agent-write path to truth; conservation checks on closed systems | M | T04 |
| P1-T06 | Environment cycles | day/night solar curve, temperature class-C effects on charge & wear | M | T01 |

**Gate 1**: 10k-tick headless run deterministic; snapshot round-trip identical; firewall tests
red if any truth-write is simulated.

### Phase ASTRO — Star-system scale layer (owner decision 16, 2026-11-29)

Re-bases the simulation onto the spec's own lifecycle (§0.1: choose star → travel →
explore → land → operate) at class-C fidelity (spec §11.3, §22). The P1/P2 surface
sim becomes the per-planet zoom level.

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| A-T01 | Star catalog + planets | ~10 real nearby stars (mass/luminosity/spectral/position); seeded planets per star with Kepler-III periods and equilibrium temperatures (real formulas, spec §2.1) | S | P0 |
| A-T02 | Ship + travel physics | Ship state machine (ORBITING/TRANSIT/LANDED); class-C brachistochrone travel (duration, v_max, energy from real physics — spec §2.2); transit = time-jump event (spec §22) | M | A-T01 |
| A-T03 | Per-planet surfaces | Surface = existing WorldState, seeded by (episode_seed, planet_id), lazy-built on focus; unfocused surfaces frozen; rover deploy/recall with planet-level mass export ledger | M | A-T02, P2 |
| A-T04 | Gateway protocol v2 | universe_info (stars/planets/ephemeris), space/surface snapshot modes, commands travel_to/deploy/recall (+ existing surface commands) | M | A-T03 |
| A-T05 | Star-map viewer | Godot: 3D star map (real positions/colors), selectable stars, orbit rings + moving planets (client-side ephemeris), ship with transit animation; click planet → surface view (existing scene) | M | A-T04 |
| A-T06 | Tests + demo evidence | universe/travel/lifecycle tests; gateway ASGI E2E (deploy→mine→recall→travel→deploy on a new planet) | M | A-T05 |

**Gate ASTRO**: owner can fly the ship between real stars in the viewer, open a
planet's map, watch the rover work there, travel on and see a *different* generated
surface; physics numbers (travel years, v_max, planet periods/temperatures) are
computed, not decorative.

### Phase VIS — Early visual viewer milestone (owner request, decision 15, 2026-11-29)

Pulled ahead of full Phase 2 so the owner can watch the simulation as a Windows .exe.
Closes *slices* of P2/P7 tickets early; the full tickets remain open.

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| VIS-T01 | sim-gateway slice | FastAPI+WS on localhost: world_info once + snapshot stream + commands (pause/resume/step/restart/spawn/set_speed); realtime pacing lives OUTSIDE sim logic (I-5); corpus still written | S | P0 |
| VIS-T02 | Godot viewer slice | Godot 4.7.2 project (compatibility renderer): terrain MultiMesh from world_info, day/night sun, drone meshes + HUD + command buttons; exported to `dist/VonViewer.exe` | M | VIS-T01, P1 |
| VIS-T03 | Drone demo slice | Partial pull of P2-T02/T03/T04/T06: unit with energy/movement/mining + scripted G0 brain with **sensor-bounded** deposit knowledge (no full-map truth, spec §9.1); starvation → irreversible death (I-2) | M | P1 |

Note: realtime-mode commands are not part of the deterministic batch corpus (invariant I-6
scope); the corpus guarantee applies to batch/replay runs, which are unaffected.

### Phase 2 — Unit & survival

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P2-T01 | Unit body | parts from catalog, per-part integrity/wear, hidden-defect record fields (data now, mechanics in P3) | M | P1-T04 |
| P2-T02 | Energy | battery, per-action consumption, solar charging (uses P1-T06), brownout→skip action, starvation→death | S | T01 |
| P2-T03 | Movement | grid pathfinding (networkx), terrain cost, energy cost | S | T01 |
| P2-T04 | Mining | yield = f(tool tier, hardness, wear) + seeded noise; deposits deplete | M | T01,T02 |
| P2-T05 | Damage & death | damage sources (impact/thermal), death → wreck + salvage pile + lineage record; **no respawn paths** | M | T01 |
| P2-T06 | Scripted baseline agent G0 | rule-based: navigate→mine→return; integration test on golden seed | M | T02–T04 |

**Gate 2**: scripted unit completes mining quota on golden seed; energy=0 → death observed;
determinism test green.

### Phase 3 — Production chain (scientific core)

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P3-T01 | Parts catalog | JSON catalog: specs, mass, quality requirements, compatibility matrix; docs = spec §3.1 | M | — |
| P3-T02 | TechOps DAG | ops graph (ore→metal→structural→chassis/components) in networkx; time/energy/inputs/outputs per op | M | T01 |
| P3-T03 | Machines | refinery/fabricator entities: tile placement, throughput, wear, energy draw | M | T02 |
| P3-T04 | Quality model | per-op seeded quality roll (machine wear, material grade, operator state); scrap; thresholds | M | T03 |
| P3-T05 | Assembly | compatibility + quality gates; child unit constructed from parts + seed modules (spec §3.5, §14.3) | L→split (5a checks, 5b hidden-defect insertion mechanics + failure-time distributions) | T04 |
| P3-T06 | Qualification test | boot + actuator self-check against real models; pass/fail event; no declaration-success | S | T05 |
| P3-T07 | E2E scripted reproduction | scripted chain builds non-LLM child that passes qualification and mines ore | M | T06 |

**Gate 3 (important)**: the ladder passes **with scripted brains** — proof the environment is
complete and learnable before any LLM money is spent.

### Phase 4 — Brain layer (LLM)

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P4-T01 | BrainProvider | one interface, two backends (cloud GLM via openai-SDK config; local llama-server subprocess); strong/cheap tiers; **pin current GLM model IDs from Z.ai docs** into config; unit tests with stubbed HTTP | M | P0-T03 |
| P4-T02 | Structured outputs | pydantic action schemas → JSON Schema; cloud: `json_object` + schema-in-prompt + repair loop (instructor); local: llama.cpp json-schema/GBNF; malformed-output counters | M | T01 |
| P4-T03 | Thought budget | per-call usage/cost capture; sim-compute credits charged to unit; `EPISODE_COST_CAP_USD` + monthly monitor enforced in code; real-$ logged per event | M | T01 |
| P4-T04 | Decision cadence | decide every K ticks + on events; observation serializer with size budget; event-trigger table | M | T02 |
| P4-T05 | Hallucination injector | `p_hallucination` knob + seeded mutation strategies applied pre-validation; fully logged (which output was perturbed) | S | T02 |
| P4-T06 | Zoo infra | download script (huggingface_hub), llama-server supervisor with RAM profiles (≤3 concurrent on 16 GB), model cards | M | T01 |
| P4-T07 | Zoo bench | micro-task suite; every candidate model scored; results → `zoo/bench.json` = the parent's design space | M | T06 |
| P4-T08 | Prompt pack v1 | English system prompts (engineer/generalist); prompt library versioned (`promptlib.*`); parent-designs-child-brain prompt template | M | T02 |
| P4-T09 | Record/replay | responses cached by (seed, model, prompt, template-hash); replay mode = deterministic re-run without network; CI replay smoke | M | T02,T03 |
| P4-T10 | Resilience | tenacity retries, provider circuit breaker, budget-trip → auto local-tier fallback | M | T03 |

**Gate 4**: LLM unit matches the scripted baseline's tasks on ≥3 seeds; cost/episode measured and
documented; replay determinism test green; monthly-cap trip tested (stub provider).

### Phase 5 — Reproduction, inheritance, VKL (the ladder ×2 E2E)

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P5-T01 | Genome schema v1 | models per §4.4; JSON Schema export; mutation-operator registry, each operator unit-tested | M | P3-T01,P4-T02 |
| P5-T02 | Parent designs child | Engineering API call → child genome proposal; sim validates against catalog/budget; parent pays thought cost | M | T01,P4-T04 |
| P5-T03 | VKL store | entries per §4.7; Experiment API: declared micro-experiment → env resolves truth → verified entry with evidence_ref; refuted entries possible | L→split (3a store+API, 3b experiment resolution mechanics) | T01 |
| P5-T04 | Inheritance policies | **[EXECUTED night 58, canon §29]** config switch all / verified_only / all_with_mutation (unverified mutate on transfer — VERBATIM); inheritance events logged (sim.vkl_log = the K(g) source); the observation memory block + the child's consultation, gated byte-identical | M | T03 |
| P5-T05 | Birth & knowledge transfer | assembly → qualification → transfer action → child boot on its designed brain (zoo, local CPU) | M | T02,P4-T06 |
| P5-T06 | Lineage DB | SQLite schema: units, genomes, deaths (+causal trace), defects, VKL diffs; written from P2 data onwards; query pack for decay/defect metrics | M | P2-T05 |
| P5-T07 | **Ladder ×2 acceptance** | E2E on golden seed + 2 variants: LLM unit A mines → produces parts → assembles B (A chose B's brain) → B qualified → B completes a work cycle; within tick & $ caps; replay deterministic; demo GIF + saved run | L→split (7a parent-side, 7b child-side E2E) | T04,T05,P4-* |

**Gate 5 = MVP DONE.** Demo artifacts in `reports/`; CHANGELOG `0.1.0`; owner reviews cost report.

### Phase 6 — Batch science instruments

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P6-T01 | BatchRunner | process pool, seed matrices, episode configs, resume-safe, budget-aware scheduling | M | P5-T07 |
| P6-T02 | Metrics module | survival (lifelines KM), reproduction success, quality yields, energy efficiency, **decay curve K(g)** (share of verified knowledge by generation), **physical cost of hallucination** (loss deltas across p_hallucination), thought-cost share; stub for independent-discovery detection (full algo = P8) | M | T01 |
| P6-T03 | Run corpus | JSONL archives + parquet aggregates + dataset manifest; **scrubbing check: no keys/secrets**; DOI-ready layout documented | M | T02 |
| P6-T04 | H1 minimal pair | physical production vs abstract-recipe mode (config axis), N episodes, `reports/EXP-H1.md` + charts | L→split | T01,T02 |
| P6-T05 | H2 minimal pair | inheritance all vs verified_only; decay curve plots; `reports/EXP-H2.md` | M | T02, P5-T04 |
| P6-T06 | Preregistration | **[EXECUTED night 58]** `docs/prereg/` EXISTS: TEMPLATE + PREREG-H2-CAMPAIGN1 (running: the first campaign, exploratory label, fixed stats/criteria) + PREREG-H1-DESIGNED-DIAGNOSTIC + H4-H3-PLANS-AND-GAPS, all **before** data | S | — |

**Gate 6**: two experiment reports with pre-registered hypotheses; corpus reproducible from
manifest; budget report within cap.

### Phase 7 — Godot client (minimum)

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| P7-T01 | sim-gateway | FastAPI+WS: snapshots @2 Hz, event feed, commands (approve/reject/pause/step/load-replay); local token auth; off in batch mode | M | P5-T07 |
| P7-T02 | Godot scaffold + WS client | Godot 4 project, connect/disconnect, surface grid scene, unit primitives, camera pan/zoom | M | T01 |
| P7-T03 | HUD | unit panel (energy/wear/current thought/$ ticker), event log feed | M | T02 |
| P7-T04 | Approval flow | critical ops (launch assembly, activate child) pause world → modal confirm → command; audit-logged | M | T02 |
| P7-T05 | Replay viewer | load corpus, scrub timeline, watch any historical moment | L→split | T02,P6-T03 |

**Gate 7**: owner watches a ladder run live, approves an assembly, scrubs a replay — from the client.

### Phase 8 — Evolution program (post-MVP; re-plan sizing with owner)

- G0–G5 group matrix as configs; crossover/sexual reproduction; production-strategy evolution.
- **Factorial ablation 2×2×2** harness: (physical production on/off) × (irreversible death on/off)
  × (inheritance policy) — the "measured effect of integration" artifact.
- **LoRA cloud stage** (optional, needs owner budget decision ≥ $30–50/mo): QLoRA mutations of
  1–4B zoo models on rented GPU; mutation = adapter swap in genome.
- **H4 multi-architecture populations**: mixed-zoo vs mono-zoo populations under mid-run
  environment shift; metrics: post-shift survival, reproduction recovery time.
- Independent-discovery detection (blueprint similarity hashing across isolated lineages).
- Publication gate: repo flip-to-public decision, corpus DOI, preprint draft, positioning
  section finalized (electricsheephq / FLE / DGM / ADAS contrast table).

---

### Phase GEO — Planetary geology, mineralogy, deposits, autonomous exploration (TZ-PLANETARY-GEOLOGY; owner directive 2026-12-59, night 59)

General spec: `docs/TZ-PLANETARY-GEOLOGY.md` (single source of the full TZ).
Baseline audit (GEO-0 deliverable): `reports/PLANETARY-GEOLOGY-BASELINE-AUDIT.md`.
Execution: large completed batches (§54); the engine is NOT rewritten — levels A–G
are extensions over existing modules; legacy anchor `VON_SOLAR_LEGACY` stays
byte-identical; real-body anchors change only with a differential (precedent nights 24/26).

| ID | Ticket | DoD | Size | Deps |
|----|--------|-----|------|------|
| GEO-0 | Audit + architecture registration | **[EXECUTED night 59]** baseline audit report exists with the 12 mandated sections; `docs/TZ-PLANETARY-GEOLOGY.md` registered in instructions §3.8; architecture + statuses registered in ARCHITECTURE.md / research program / physics roadmap / fidelity registry / TZ-UNIVERSE-REALISM / RESEARCH / PLAN; geology engine NOT touched | M | — |
| GEO-1 | Mineralogical & geochemical foundation | **[EXECUTED night 59]** `vnp_sim/world/mineralogy.py`: 18 elements (IUPAC, zero dead entries), 34 minerals with exact IMA formulas (parser: nested groups + hydrate dot), 20 rocks with nominal modal points inside literature ranges; mass balances mineral→elements→oxides all 1.0±1e-9; sulfides/natives/halides/ice report ELEMENT buckets (no invented FeO for troilite); magnetite = exact 1:1 FeO+Fe2O3; free vs structural water separated; `normalize_wt_percent` closes the audit-§4.7 defect as a pure helper; 22 pins in tests/test_mineralogy.py; no RNG, no generation rewiring — adjacency battery (planet_realism/world/production/firewall/terrain/mapgen/observability/mass_ledger/no_random/hygiene) green | L | GEO-0 |
| GEO-2 | Geological history & provinces | **[EXECUTED night 60]** `vnp_sim/world/geology.py` + `tests/test_geology.py` (32 pins): Level A `GeologicalHistory` -- real bodies carry hand-anchored literature episodes (constants, ZERO draws; Mercury/Venus/Earth/Mars/Ceres with inline sources; Earth heat flow 87 mW/m2 Davies & Davies 2010), procedural bodies derive Class-B bands on the OWN stream `geo:<planet_id>` (the env:<pid> weather precedent -- no surface stream is ever consumed); the TZ section-8 fact registry classifies all 15 characteristics into the four mandated classes; every process kind documents its time scale (TZ section 8.2); giants carry NO episodes and the partition REFUSES (TZ section 17). Level B `partition_provinces`: connected regions of causal block archetypes (13 kinds, gated on history: volcanic plains need volcanism, basins need water, orogens need plates, polar traps need cold) over the EXISTING grid (16x8 int16 blocks, speckle absorbed, uniform bodies split seeded); rock ensembles from the GEO-1 catalog re-weighted by chemistry affinity + a Dirichlet spread, shares 1.0+-1e-9; province processes are always a SUBSET of the realized history; `province_oxide_report` closes to 100 wt% (the audit section 4.7 defect fixed IN THE NEW LAYER -- the legacy generator stays untouched); no runtime dynamics (static precompute) | L→split | GEO-1 |
| GEO-3 | Deposits & deep geology | **[EXECUTED night 61]** `vnp_sim/world/ore_deposits.py` + the mineralogy extension + `tests/test_ore_deposits.py` (34 pins): the typed `DepositModel` (the full TZ-12 record -- identification/spatial/composition/physical/reserves/accessibility, every field with a unit); 16 causally gated types closing the GEO-2 `deposit_classes` forward link exactly (type legal only where the province allows it AND realized its process AND the body gate holds -- never an uncaused type, TZ 13); the TZ-14 semantics never mixed (ore share / element grade from exact stoichiometry / the oxide-bucket equivalent stated separately / the route-table recovery) with the monotone mass chain rock -> ore -> contained -> recoverable (geometry sets rock mass, grade NEVER inflates it); bounded 3-layer subsurface columns (TZ 15.4, centers pinned inside their named layer); `local_detail` refines within-deposit texture mass-conservingly and NEVER rewrites the deposit's truth (TZ 15.5); own stream `geo:<planet_id>:deposits`, the legacy abundance grid stays the P1-T05 mass carrier untouched (byte-identical, pinned); five real bodies carry pairwise-distinct type sets (Mercury lean+impact, Venus plains-only, Earth the full wet chain, Mars sulfate-era+polar, Ceres brine+hydrated); the GEO-1 catalog extension: smectite/chlorite END MEMBERS (montmorillonite/nontronite/clinochlore/chamosite, integer-normalized), natrite (the Occator salt), opal-CT, ferrihydrite, the three oxide-composition glasses (basaltic/impact/palagonite as `AmorphousPhase` records), and the 9 glass/breccia/dust/clay rocks closing the registered ROCK_GAPS | L→split | GEO-2 |
| GEO-4 | Instruments & autonomous survey | **[EXECUTED night 62]** `vnp_sim/world/sensing.py` (the measurement engine: the orbital survey suite -- box footprint / counting noise / censoring below the detection limit; the rover mast spectrometer -- separable [0.05 0.90 0.05] footprint, ~10% one-window precision, dark floor, LOD censoring, spectral classification with a deterministic confusion rotation, 64-tick integration windows derived by SHA sub-streams -- no registry state, replay-identical after load; the GEO-3 knowledge classes closed: remote detection at most 'indicated', only contact/'the drill' awards 'confirmed', `knowledge_grade()` the single vocabulary) + the three runtime switches: `snapshot_for` carries MEASUREMENTS not the verbatim truth scan (the audit 1.6/9 leak CLOSED; PROTOCOL_VERSION 4->5, the sensing rotation; the wire shape unchanged, same scan order/cap/rounding), the landing site derives from the ORBITAL SURVEY map (never the raw ore grid; safety still dominates), and the intel fog OWNER GATE DECIDED WITH EVIDENCE -- the flip was executed in-process and REVERTED on the frozen-fleet evo regression (landings 0, gen 1 under the fog vs 72 landings/gen 2 under the verbatim card; the agent's point-estimate economics has no belief machinery -- GEO-5's subject; the fog stays mechanism-complete opt-in `VON_PLANET_FOG=1`, the flip is registered to land WITH GEO-5); the agent-side adaptation: the prospector brain's standing-mine branch now respects the world's own drill blacklist (a refused spot is never re-drilled while a stale window reads it usable); core.rng save fix: the registry's episode seed rides the save (`_episode_seed`, additive -- from_state historically rebuilt with seed 0, a latent replay divergence for any post-load-created stream); `tests/test_sensing.py` (31 pins: the leak-closed pin with the seed-pinned halo FP, exact measurement reconstruction, censoring, strong-anomaly detection in every window, the marginal-cell flicker 7/24, the self-correction loop, kind influence/classification, orbital determinism/correlation/censoring, the seam pin, knowledge grades, save/load replay identity, budget) | L→split | GEO-3 |
| GEO-5 | Geological memory & hypotheses | **[EXECUTED night 63]** `vnp_sim/units/beliefs.py` (the knowledge map, PURE library -- the truth firewall absolute: inputs are the GEO-4 observation stream and the world's one-shot contact verdicts ONLY): Normal-Normal conjugate updates (precision-weighted, mean clamped ≥0, one update per integration window -- the GEO-4 coherence law), the below-detection censored fill (the analytical-chemistry LOD/2 convention with the 2x inflated band), contradiction handling (an expected detection gone silent widens to the recheck floor and flags -- the map never silently eats a conflict), P(usable) as THE decision quantity (posterior probability the cell's own truth clears the economic line), hypotheses as the agent's OWN claims (connected clusters open; contact confirms/refutes; the wrong ones stay in the book -- the cost record; TZ 43), observation value = var*p(1-p) (the information gain peaks where the decision is most doubtful), the distillation (the working memory keeps lessons + actionable beliefs, evicts by rank -- never lessons), rank-bounded + JSON-safe save; the brain integration (commit at P ≥ 0.6, the marginal doubt band re-measures by waiting the window out -- the prospector does not walk to noise; the mine-probe: no refusal after our own Mine proposal = the drill's contact CONFIRMATION; beliefs reset on relocate -- planet-local, never inherited); the ORBITAL INHERITANCE (the lander carries the survey catalogue down: the top-256 strongest anomalies seed the map 'indicated', coarse-to-fine); the ship-level world map `ai_memory['geo_worlds']` (the first-pass belief per surveyed world, VKL-unverified, policy-aware inheritance: verified_only drops it, all_with_mutation forgets WHOLE entries -- never distorts a measurement; the planet-id key IS the applicability check); the FRESH survey observation block `world_survey` (fog-gated: the PHASE-6 convergence finally LIVE for an in-flight pilot -- the construction intel was a one-time snapshot); the fleet survey policy (unknown worlds rank by the SURVEY TICKET with a ROUND-TRIP budget -- no one-way guesses into fuel traps; measured worlds keep the legacy ranking byte-identically); **THE INTEL-FOG DEFAULT FLIP EXECUTED WITH GEO-5** (the registered night-62 arc completes: the three-window evo differential on the protocol seed 42 under the fog -- landings 7/9/21, fuel 205→344 t, DEPOT 83→152, zero deaths, zero bot errors, growth accelerating; the freeze is dead; the honest cost of uncertainty stretches the reproduction timeline -- a registered RESULT; the verbatim card stays the differential harness VON_PLANET_FOG=0); tests/test_beliefs.py (35 pins) + updated corpus pins (the VKL observation premise, the AI-runtime memory-at-spawn premise, the observability default arc) | L→split | GEO-4 |
| GEO-6 | Mining & production integration | **[EXECUTED night 64]** `vnp_sim/engineering/refinery.py` + the gated integrations (state/economy/fleet/sim) + `tests/test_refinery.py` (33 pins): the route table (element -> the EXISTING VON materials only, TZ 30 -- Fe/Ti/Al/Cu/Si routed, Cr/Ni credited to Steel-304's own alloying, Na/S/Ca/P/Mg honestly gangue; one carrier ONE target per GEO-3's PHASE_TARGETS, priced at the GEO-3 recovery shares); the COMPOSITION BOOKS = the B-1 parcel pattern extended to every routable material on its OWN typed-mass basis (never the water book -- dry deposits carry metal; the untyped share keeps the CRUST_FRACTION fallback), riding cart -> depot -> hold -> feedstock -> the smelt seam with exact rollback companions; `deposit_footprints` (a deterministic no-draw BFS claiming each deposit's area_cells; the P1-T05 grid stays the mass carrier); deep bodies do NOT express at the surface (the GEO-7 drill extension registered); the WATER re-band under the gate (the same parcel_water_wt jitter machinery, the deposit's OWN volatile mean -- ice books ice water, a dry body books nothing on a wet planet; B-1 mechanics VERBATIM, TZ 29.1) + the STRUCTURAL-share companion book pricing the DEHYDRATION premium 2.2 MJ/kg H2O (Class-B: gypsum 1.8-2.0, serpentine ~2.7, doi:10.1021/ef201360b) at the seams -- prop_stages VERBATIM; the smelt reads the MIX (`smelt_pass(frac=...)` additive; cap = the parcel's own carrying); the refine's yield loss eats gangue first; mandatory CO2/SO2 route vents (TZ 27.3); the event publishes post-mining facts only; the night-63 double-bookkeeping MERGED (the map is the single record of contact verdicts, entries created on first contact; failed_targets keeps navigation only); the gate VON_TYPED_MINING=0 default = byte-identical legacy, the flip + the P1-T05 typed-reserves reconciliation = the OWNER gates (evo evidence in the night-64 journal) | L→split | GEO-3 |
| GEO-7 | Long integration verification | **[EXECUTED night 65]** `vnp_sim/universe/geo_scenarios.py` + the `SimState(..., universe=...)` explicit-construction seam (additive; None = the generated flow byte-identically) + `tests/test_geo7_integration.py` (20 pins): the SEVEN scenario worlds of the TZ list (iron-rich / icy-water / dry basalt / hydrothermal / barren-surface-deep-ores / multi-province / insufficient-for-reproduction) as PINNED Class-anchored fact sets run through the SAME causal generator (history -> provinces -> typed deposits; `build_world` refuses non-empty `deposit_invariants`; ONE protocol seed 65 for all seven -- zero cherry-picking); the THROUGH experiment `run_experiment`: a real `my_bot` probe deciding ALONE (autonomous phase -- the harness never proposes for the agent; survey, landing commit, rover prospecting, mining, depot hauls), then the operator protocol driving the sim's OWN validated plant verbs with every verdict counted (firewall I-1 holds for scripted calls; the recall is mass-gated at the child's ore price ~325 t -- lifting to be refused is a treadmill, not a mission); the record is observable data ONLY (events + public ledgers; same seed -> bit-identical); the shipped-default profile records `prod_chain_off` honestly, the `full` profile produces Al-6061-T6 from the dry-basalt crust (the night-64 owner gates as the through instrument); decisions DIFFER by conditions: landings 68/30/8/4/3 track the well depth (0.28..3.95 g), the haul spans icy 154 t -> barren-deep 0 (the deep ores never express), the mined mixes differ; the LOX/LH2 chain closes ORGANICALLY on the iron world (FUEL_SYNTHESIZED + the booked O2 vent) and refuses on every measured-dry crust; the GEO-3 depth-slab regression FIXED (the 1.0 m thickness floor pushed a slab's center past its layer bottom -- caught by geo7-deep, the ride-up fix, mass books untouched); registered findings: the single-body park verdict (no menu -> the honest program-complete state; children=0 in-window, the centuries bootstrap per the evo evidence), the small typed/legacy overlap (0-1.2%, the layers are independent draws -- the GEO-6 books engage only on the intersection; the surgical icy pin proves the engagement: metal targets book realized material, H2O carriers book water, an Na target books an HONEST ZERO -- no VON consumer), the recheck-arbitration self-clearing (~17 windows, no agent fix) | L | GEO-1..6 |
| GEO-8 | Unified geological truth + planetary chemistry integration | **[EXECUTED night 66]** `vnp_sim/world/planet_formation.py` + `deposits.derive_deposits` + the `books_active()` predicate + the transient `SurfaceParams.planet_ref` derived-construction seam + `tests/test_geo8_truth.py` (8 pins): the causal bridge — star metallicity [Fe/H] on each star's OWN `feh:<star_id>` stream (Sol = 0.0 by definition; the Class-C thin-disk band −0.5..+0.4, per-star published values deliberately NOT invented); `causal_chemistry` (refractory enrichment 10^(feh/2) clamped 0.70..1.45, SiO2 half-damped, renormalized to the 100 wt% dry-rock convention + the snow-line volatile gradient 0.55..1.60 — inside the line bakes dry, a dry crust NEVER gets water invented; MEASURED XRF tables never modulated); `ore_fertility` — the physical replacement of the legacy `resource_rich` U(0.5,1.5) draw: the ACCESSIBLE ORE-FIELD DENSITY = the crust's own metal/silicate scales + the tectonic exhumation ladder (plate-active +0.30 / episodic +0.10 / ancient −0.05 / dead −0.15) + a hydrothermal bonus on wet crusts + the disk metallicity, band [0.10, 1.80] overlapping the legacy draw so the calibrated economy does not silently break; THE ONE GATE = ONE WORLD (`VON_CAUSAL_GEO`, default 0 = the corpus byte-identical): open → the chemistry/fertility go CAUSAL in BOTH the real Sol bodies and the seeded exo worlds (the legacy `planets:<star>` draws keep their exact consumption order — the modulation is post-construction `dataclasses.replace`), the P1-T05 grid DERIVES from the typed map (`derive_deposits`: the regolith background = the age-gardened blanket on the same `deposits` stream, the typed bodies claim `deposit_footprints` [deterministic BFS, no draws] and express a SURFACE CELL MASS from their OWN facts — the kind maps from the deposit's target, the per-cell kg calibrates on the legacy economy band × chemistry × the deposit's own ore share damped sqrt, the same Chebyshev falloff, a SHA-hash jitter with NO stream consumed; deep bodies NEVER express; the per-deposit audit book `_derived_surface_kg` holds the EXPOSED SKIN, pinned << the district-scale recoverable — never a second reserve of the same mass, TZ 58.5), the typed attach becomes UNCONDITIONAL in the legacy world too (pure data, the geo:<pid>:deposits episode streams, byte-identity pinned by the ore-deposits battery), and the 8 books seams read ONE predicate `refinery.books_active()` = VON_TYPED_MINING OR VON_CAUSAL_GEO (in the derived world every mined cell is typed ground by construction and the CRUST_FRACTION fallback never engages on it, TZ 58.4); the derived construction seam builds the typed stack (history→provinces→deposits) FIRST then derives the grid when the TRANSIENT planet_ref is present and the gate open (planet_ref NEVER serializes — saves carry the materialized grid, a mined truth is never re-derived under the world's feet); P1-T05 reconciliation designed per TZ 58.6 as the gate flip with the save-migration rules (the arrays persist, the map rebuilds from the seed) — the VON_CAUSAL_GEO default flip + the VON_TYPED_MINING resolution stay the OWNER gates, now with the full-model-consistency evidence (the derived world's battery) | L→split | GEO-7 |
| GEO-9 | Spatial subsurface geology + reserves model | **[EXECUTED night 66–67: slices 1–3; night 68 SLICE 4 — the block-panel mining RUNTIME]** `vnp_sim/world/subsurface.py` (a PARALLEL SUBAGENT per the owner's mandate; 1200 lines) + `sim._geo_stack_for`/`sim.subsurface_for` (slice 2 wiring) + `tests/test_subsurface.py` (19 pins) + 1 pin in test_geo8_truth: `StratigraphicLayer` (frozen: the closed kind vocabulary regolith/megaregolith/volcanic/intrusive/sedimentary/metamorphic/ice/hydrated/crust, top/bottom m, density, porosity, strength_mpa, conductivity, volatile_wt, mineralogy [catalog phases, modal shares sum 1.0, tied to the province ensembles], grade_hint [the GEO-3 classes whose depth band intersects], uncertainty [(class letter, ±%)], derived_from [realized history processes only — the causality trace]); `SubsurfaceColumn.layer_at(depth)` (half-open, the last layer closes inclusively, None outside); `build_subsurface` — ONE COLUMN PER PROVINCE, causally gated (ice cap needs a volatile-deposition window; fine regolith is airless gardening — the thick-atmosphere bodies get NONE; megaregolith ≥3.5 Gyr airless non-icy; ice shell per the ore_deposits icy gate scaled by temp + the measured H2O; volcanic cover needs realized volcanism; sedimentary fill needs basin kinds + water history + a sedimentation episode — NEVER fabricated on a dry body; metamorphic basement only where the history supports it); Class anchors inline (A: ice 917, Ceres 27 wt%; B: megaregolith 1–5 km Hörz 1991, flow stacks DeHon 1979, UCS bands; C stated as such: fine regolith 2–60 m, ice shell 0.2–20 km); granular layers carry strength=None (the TZ's no-convenient-constants honored); `sim._geo_stack_for` = the process-level cache of (history, provinces, typed_map) — ONE construction path shared by the typed attach, the derived world and the subsurface model (pinned: the attach IS the stack's map, a fresh process rebuilds the identical model). HONEST REMAINDER (registered): the deposit GEOMETRY expansion (vein/stratiform/lens shapes beyond center+area — §59.2), the full block-model 3D (§59.3), the technical/economic reserve classes beyond the current inferred epistemics (§59.6) and the per-boundary uncertainty fields (§59.7) — all four EXECUTED in night 67 slice 3 (the N67-A3 subagent, four checkpoint commits): `DepositGeometry` on every deposit — the CLOSED form vocabulary VEIN/STRATIFORM/LENS/PIPE/PLACER/DISSEMINATED mapped to all 16 types BY GENESIS (assert-closed against DEPOSIT_TYPES), strike/dip (None where no structural surface — DISSEMINATED), aspect_ratio/continuity from Class-B/C FORM_SPECS bands, ALL from SHA(did,pid,'geom') — NOT ONE draw added to the geo:<pid>:deposits stream, the night-61..66 pins stand; `block_panel` — ≤4×4 columns (never above area_cells, split by the genetic aspect) × ≤4 ~25 m slices, TWO EXACT normalizations raising at 1e-9 (Σ block mass = rock mass; mass-weighted mean multiplier = 1.0), block_at/slice_range/to_facts for the GEO-12 mining consumption; `reserve_ledger(deposit, knowledge_grade, technical_caps, economics, *, mined_kg)` — the MONOTONE chain geological → resource(×ore_share) → classified (inferred .30/indicated .60/measured .90/confirmed 1.00 — Class-C dressing discounts, the CRIRSCO/NI 43-101 analogy; a LOW class CUTS the confident share, never invents mass) → technical (the depth share in the honest rig reach + the access gate) → economic (None = honestly unevaluated, never a silent gate) → mined → remaining; knowledge/equipment/economics arrive as PARAMETERS (the GEO-11 classifier); the boundary quartet (boundary/depth/thickness/grade ±) from the same SHA determinism with per-form Class-B/C bands (veins ±20–40% along strike Class-C — the terrestrial pre-drilling estimate; stratiform ±10–25% Class-B) — the A-PRIORI generation band the GEO-10 measurements will tighten, never a truth redraw; +17 pins test_ore_deposits 34→51 | L→split | GEO-8 |
| GEO-10 | Real survey operations: sampling, drilling, lab analysis | **[EXECUTED night 66–67: slice 1 the operations library + slice 2 the runtime verbs + the deep-mining runtime + the sim weld]** `vnp_sim/world/sampling.py` (a PARALLEL SUBAGENT; 1405 lines, PURE library — the state.py runtime verbs are the next batch) + `tests/test_sampling.py` (18 pins): the EQUIPMENT (ROVER_SCOOP 0.30 m/0.5 kg; ROVER_DRILL 2 m/80 W — the Honeybee 1-m rotary-percussive class extrapolated honestly — and DEEP_RIG 50 m/3 kW, the GEO-12 deep-mining consumer; the lab presets XRF [elemental oxides, LOD ~0.1 wt%, ±5–10%] / XRD [crystalline only, amorphous-blind, 1–3 wt% modal — the CheMin class] / TGA [the volatile release bands: free <150 C, smectite/gypsum 100–250 C, serpentine 500–700 C, >700 C honestly so-marked] / MOISTURE / DENSITY; SURVEY_PLAYBOOK question→methods, data only); the OPERATIONS: dig_sample (the honest REFUSAL on bare hard rock — never a fabricated sample), drill_core (layer-by-layer via SubsurfaceColumn.layer_at; the penetration rate inverse in strength_mpa; bit wear; jamming a deterministic SHA per (planet,x,y,depth) — replays identical; core loss per porous interval; THE DEPTH CAPPED BY THE EQUIPMENT NOT A CODE CAP — pinned: the rover drill asked for 10 m refuses), analyze_sample (THE METHOD-DEPENDENT INFORMATION CONTENT, the TZ's core demand: XRF gives ELEMENTS with LOD censoring, NO mineralogy claim; XRD gives PHASES, misses amorphous, censors trace modal; TGA separates free/structural water bands — the values derive from the truth PASSED THROUGH the method's noise/censoring, never the raw truth; a deep body the drill never reached never appears); the PROVENANCE records (raw vs interpretation SEPARATED and explicitly revisable per TZ 60.7, detection limits and error bands recorded, JSON-safe to_facts, the contact grade reused from sensing). HONEST REMAINDER (registered): the state.py runtime verbs (the rover's Survey/Dig/Drill/Analyze actions with the energy/time books), the orbital/geophysical method extensions (§60.1/60.3 — sensing.py owns the orbital side), the sample storage/curation queue — slice 2 EXECUTED in night 67 (the N67-B subagent, verified and committed by the orchestrator after a deadline interruption): the THREE VERBS DigSample/DrillCore(rig=rover|deep)/AnalyzeSample(XRF/XRD/TGA/MOISTURE/DENSITY) in the Mine action pattern with validation (equipment/energy/surface/rack space), duration+energy FROM the sampling.py library's own calculi, every refusal an event WITH a reason; the INJECTION SEAM set_survey_context (the set_typed_deposits precedent — world never imports universe; before the attach every verb refuses 'no subsurface context', the world NEVER invents ground, pinned; never serialized — replays from the seed); the per-unit SAMPLE RACK (the honest 10–20 kg Curiosity-class cap, overfill = refusal, full-provenance SampleRecords, save/load replay pinned); the LAB FLOW (analyze consumes a stored sample → method noise/censoring → the snapshot's lab_results block — FIREWALL key-set pinned); THREE ADDITIVE protocol blocks (lab_results/survey_state/geophysics, PROTOCOL_VERSION unchanged); DEEP MINING §62.2 runtime side: persistent CASED boreholes in the world state (progressive deepening, wear, SHA jam, save/load pinned), extraction from a deep body ONLY through a borehole reaching its top ('deep body requires borehole' pinned; access='deep' never expresses at the surface), lower throughput/higher energy/drill wear, the parcel books from the body's own composition; THE GATE _deep_mine_mode() = books_active() — ONE gate ONE world, gates closed = the mine verb byte-identical (pinned); GEOPHYSICS §60.3: magnetometer (susceptibility contrasts, magnetic bodies at depth, NO composition) + GPR (dielectric reflectors — the ice table, layer boundaries within the penetration band, censored beyond, NO mineralogy) at grade 'inferred' with SHA-window determinism; the SIM WELD (the orchestrator's integration commit): get_surface attaches SurveyContext.from_stack(subsurface_for(pid), the stack's province map) after the surfaces-cache write (no recursion) — every surface survey-capable from birth, pure data, ~0.31 s/body one-time; 25 pins tests/test_survey_verbs.py | L→split | GEO-9 |
| GEO-11 | Autonomous prospecting + geological planning by the AI | **[EXECUTED nights 67–68; night 70 — the two REGISTERED REMAINDERS CLOSED (the cross-world deep EV search + the energy-state re-decline)]** `vnp_sim/units/survey_brain.py` (the N67-D subagent) + the beliefs.py lab ingest + `tests/test_geo11_routing.py` (28 pins): the LAB SLURP (update_from_lab/ingest_lab — lab results as mast-class observations: Normal-Normal at the instrument's own sigma, the LOD/2 censored fill, one update per lab window; the PER-METHOD knowledge ladder LAB_METHOD_SIGHT [XRF→elements, XRD→mineralology amorphous-blind, TGA/MOISTURE→water, DENSITY→bulk] × KIND_CLAIM — a detection confirms ONLY what the method can see, pinned; the volatile share kept SEPARATE from the mast's kg update — two different measurands; a censored component on a confident cell flags recheck, only the world's drill refutes; save-additive fields); the VERB PROPOSALS (the doubt band [0.35, P_COMMIT) → CONTACT verification instead of window-remeasuring: rack discipline FIRST [analyze the unfinished methods before a new grab — the bot never buries itself in 'rack full', pinned]; regolith → DigSample, consolidated rock/GPR contact/magnetic anomaly → DrillCore(rig='rover'); the method by the KNOWLEDGE DEFICIT in the SURVEY_PLAYBOOK order [MOISTURE→TGA, XRF→XRD, pinned]; the energy budget: below 0.25× battery → Wait, never a proposal — a physical budget, not a score, pinned); the MINE-OR-DECLINE (the commit passes through reserve_ledger with the AGENT'S OWN parameters — the grade from the map never the truth, the technical caps = the rover's own 2-m rig, estimate_deposit = the agent's own inferred-class record; economic share ≥0.5 → mine; technical 0 → 'below rig reach' [a magnetic anomaly with a barren surface contact = a top beyond the rig; the same anomaly with a confirmed contact → mine — pinned BOTH ways]; 'uneconomic by ledger'; confirmed mineralogy without a processing route (route_facts) → 'no processing route'; the declines remembered in the brain's economic memory, additive, reset on hop); FIREWALL (the brain's sources are the snapshot blocks + the map ONLY — not one truth symbol, not one rng, pinned); THE GATE VON_SURVEY_BRAIN=1, default 0 = the corpus byte-identical (the replay anchors stand; the flip = an OWNER gate on evo evidence, registered like the night-63 fog); remains: EV planning §61.2 (the playbook order, not yet the cost/value-of-information optimum — observation_value exists, the wiring is slice 2), the full hypothesis cycle at STRUCTURE level §61.3, the energy pricing in Economics, re-decline on energy state changes, the LLM-pilot consumption (the mine_or_decline seam is ready), the geological inheritance §61.6 — WAVE 2 (night 67, the N67-F subagent): the EV SURVEY PLANNING §61.2 (survey_plan: the next-investigation choice = max [the expected uncertainty reduction × the decision-change probability] / [energy+time+risk] — a PURE function of observations+map, the negative-EV honest Wait, the slice-1 consistency pinned) + the STRUCTURE-LEVEL HYPOTHESES §61.3 (a connected anomaly over one deposit candidate → a hypothesis-structure with probability from the cell posteriors and a provenance-cited evidence base; confirmed/partial/refuted/contradictory; the XRF-metal-vs-XRD-no-carrier CONTRADICTION held honestly, never eaten; the refuted stay in the book at their cost) + the LLM ADVICE SEAM §61.5 (survey_advice → the fact dict for the pilot context, truth-key-set pinned); 34 pins tests/test_geo11_ev.py; night 68 SLICE 3 CLOSED the inheritance + the advice wiring; NIGHT 70 (the N70-A subagent, `6db71c9`) CLOSED THE LAST TWO REGISTERED REMAINDERS: the ENERGY-STATE RE-DECLINE (a decline entry carries its energy context — the tank fraction at the verdict; a poll observing a materially different state [the shipped ENERGY_RESERVE_FRAC line, zero new constants — the class crossing IS the hysteresis] re-opens the entry for re-evaluation by the EXISTING decide path, never auto-committed; save additive; hop reset stands; gate-off pinned) + THE CROSS-WORLD DEEP EV SEARCH (world_survey_plan — a PURE function: each world's live measured kg × its own KNOWLEDGE_DRESSING × the record confidence over the honest ROUND-TRIP ticket [2× the hop menu's one-way quote, the my_bot precedent]; measured worlds rank by EV; bookless-known and unknown rank after them by the price of the look — the unknown NEVER outranks a measured one [the night-63 rule at the brain level]; rides the pilot advice dict as the additive next_worlds key with the surface_residual trigger facts, wired end-to-end in geo_advice_for; 13 pins tests/test_geo11_remainders.py). Registered honest leftovers: the re-decline seam is dormant on the wired decide path BY CONSTRUCTION (the survival bar precedes the ledger branches); mine_or_decline verdicts remain tank-independent — an energy-priced ledger gate is TZ §65 territory, left to the owner | L→split | GEO-10 |
| GEO-12 | Full mining, beneficiation and ore processing | **[EXECUTED night 66–67: slices 1–3; night 68 SLICE 4 — the reagent/acid circuits: the pyrite roast + the AcidBook + the acid leach + produce_reagent; the collector wall stays honestly]** `vnp_sim/engineering/tailings.py` (a PARALLEL SUBAGENT; books only — the economy-seam wiring is the next batch) + `tests/test_tailings.py` (18 pins): the heap stops being a bare `tailings_kg` mass in the MATERIALS_SMELTED payload and becomes a BOOK — TailingsBook (the residual realized content of every VON material the first pass did NOT recover, the residual water, the gangue, the re-mill grade; the TZ 62.6 chemical balance closed EXACTLY — residual+water+gangue+produced+vents == the drawn feed to 1e-9, a violation RAISES and the gangue is DERIVED from that identity); book_from_smelt (a LEGACY untyped batch degrades honestly — typed=False, empty residual, the re-process refuses); reprocess_plan (its OWN process: feasible only at grade ≥ MIN_REGRADE_WT 0.003 [Class-C: real re-processing reworks ~0.3–1.5 wt% Cu / 8–15 wt% Fe tails — the conservative end] AND ≥1000 kg AND a routable target; the SECOND-PASS recovery pinned strictly BELOW the first-pass route shares — the easy grains are gone; the energy a 2.0× regrind multiplier over the primary smelt band; production's real fused-loss/wear ledgers reused — NO copies); apply_reprocess (a NEW LEANER second heap — never zero, the TZ's no-magic-vanishing rule). HONEST REMAINDER (registered): the economy-seam wiring (the re-mill verb + the smelt payload carrying the book), DEEP mining (the deep-rig ops + the deep-body expression — the DEEP_RIG equipment exists in sampling.py), the beneficiation circuit per mineralogy (§62.4), the boron/glass honest resolution (§62.9 — stays on the 0.05 proxy, the registered gap), the water classes beyond the current free/structural split (§62.10) — slices 2 EXECUTED in night 67 (the code by the N67-C subagent, the 24-pin battery and the commit by N67-C2): `vnp_sim/engineering/beneficiation.py` (923 lines) — the BENEFICIATION CIRCUIT §62.4: the method→carrier applicability table as ENGINEERING knowledge (Class-B, cited: magnetic [magnetite/titanomagnetite strong; ilmenite weak — the 9000 J/kg high-field], gravity [chromite sp.gr. 4.5–5.1, natives], electrostatic [ilmenite/rutile — the mineral-sands precedent, DRY — the airless-body honest advantage], flotation [sulfides collectorless-only 0.35/0.25 — no reagent circuit in VON, an honest LIMIT not a bypass], leaching [behind the reagent circuit — refusal with reason]); the Bond liberation (Class-B, work index 10–20 kWh/t, recovery × min(1, grain/p80)) — NO universal recovery coefficient (pinned both ways: two minerals in one method 90% vs 40%; one mineral in three methods); beneficiation_plan/apply_beneficiation → the concentrate book (the B-1 pattern, enriched at the 1/ore_share multiplier) + the tailings book + energy/water/losses, the mass balance 1e-9 raising; the concentrate feeds the EXISTING smelt seam unchanged (the cap = its own carrying, pinned); THE ECONOMY SEAM §62.7 (the reprocess_tailings verb in the refine_ore pattern: the plan from reprocess_plan, ×2.0 regrind energy, the second pass STRICTLY below the primary route shares [0.55 < 0.80 in the E2E pin], the leaner never-zero second heap, the 1e-9 balance; the tailings pond of books in production.py; the MATERIALS_SMELTED payload carries the book, JSON-safe backward-compatible); THE WATER CLASSES §62.10 (the free-ice/liquid-T-gated/pore/adsorbed/structural vocabulary as engineering data with distinct energy routes; the structural premium REDUCED to the GEO-6 2.2 MJ/kg H2O, never duplicated; the state-side books = the registered seam, default 0 byte-identical); THE BORON CONSUMPTION §62.9 (the glass recipe reads the BOOKED B2O3 — the B2O3-flux line, 12.6 wt% stoichiometry, the 0.60 silica ceiling; without the line the explicit 0.05 proxy stays BYTE-FOR-BYTE, Class-C documented in place); 24 pins tests/test_beneficiation.py; remains: the mine→beneficiate→load_concentrate runtime wiring, the boron WORLD-side carriers (evaporite borates), the state-side water books, the reagent/acid circuits — SLICE 3 (night 67 wave 2, the N67-E subagent): the RUNTIME VERB beneficiate_ore in economy.py (the refine_ore pattern: the parcel through beneficiation_plan/apply_beneficiation, the honest auto-method by the applicability table against the parcel's books, the concentrate into the smelt circuit via load_concentrate, the tailings into the book pond, the untyped-batch refusal under the closed gates = the default corpus untouched; the E2E battery tests/test_benefic_runtime.py: mine → beneficiate → smelt with 1e-9 through depot→concentrate→product→tailings) + the BORON WORLD SIDE §62.9 CLOSED (mineralogy: the evaporite borate series with exact IMA formulas — borax/kernite/colemanite, balances 1e-9 — + tourmaline as the honestly-dispersed unmineable trace; ore_deposits: the evaporite-hosted borate carrier under the STRICT causal gate [basin + water history + closed arid setting — the Turkey/California genesis, Class-B; NEVER on a dry body, pinned] with the honest 15–40 wt% B2O3 ore band; the B2O3 book rides the EXISTING B-1 path, the glass recipe consumes it end-to-end, pinned) + the STATE WATER CLASSES §62.10 (the parcel's water class from the carrier's mineralogy as additive data under books_active, consumed by the EXISTING dehydration-premium seam — no second water machine; default byte-identical, pinned); the reagent/acid circuits EXECUTED in night 68 slice 4 (the pyrite roast + the AcidBook + the acid leach + produce_reagent; the collector wall stays honestly); the block-panel mining consumption EXECUTED in night 68 (the GEO-9 slice 4 runtime); NIGHT 70 (the N70-B subagent, `7121ab8`) CLOSED the LAST registered water remainder — the pore/adsorbed split: the mineralogy tables with their literature anchors (the smectite interlayer, the zeolite channels, the monolayer convention) + carrier_pore_adsorbed_wt (the honest per-carrier rows; the zeolite row pinned honestly ABSENT where the catalog carries no such phase); the three mining twins book the additive pore/adsorbed rows through the ONE classify machine's shipped kwargs (gated on the wet ground — the deposit's own registered free-water truth; anhydrous-free bodies keep the binary rows VERBATIM); the rows are PURE data-view rows — the binary water books untouched, byte-identical; the draw discipline (pore/adsorbed/structural never move in the free draw); the energy seams price ONLY the structural dehydration (the pore share rides the free-water energy where the seam already prices it; NO new constants); 17 pins tests/test_water_classes.py. THE SAVE/LOAD BUG (found by the slice's battery, fixed): the structural water companion book rode NESTED inside the contained-book block — a water-bearing body with NO routable VON content (the pure hydrated blanket) LOST its structural book on save and the reloaded free fund counted the mineral-bound water as FREE; the key now appears exactly when the struct book is non-empty (a strict superset; pre-slice saves load verbatim) | L→split | GEO-11 |
| GEO-13 | Final integration + qualification of the geological subsystem | **[EXECUTED night 69 — ЧАСТЬ XX ЗАВЕРШЕНА]** all five slices: **slice 1+2** the WORLD-side qualification — `tests/test_geo13_diversity.py` (27 pins: the 15 body-condition classes of 63.1 all populated and classified BY FORMATION FACTS over the seed-42 real-universe scan [22 landable bodies through the sim's OWN construction path] + the 7 GEO-7 Class anchors; the Mars-vs-Mercury iron channel with disjoint share bands; the water-gate census; the honest resource-deficient poverty — nothing invented; the 63.2 intra-planet heterogeneity [provinces/associations/types/depths 0.372–7826 m/barren/24-of-36 Mars deposits beyond the 50 m DEEP_RIG cap]; the 64.1 causal gates under the flipped flag; the 64.2 partition/stacks/genesis) + `tests/test_geo13_causality.py` (10 pins: every causal chain formation→province→deposit re-derived from OUTPUT over a 649-deposit audit corpus — zero violations; the 16-type census [15 natural, the 16th the registered GEO-2 rarity qualified surgically]; no mineral without available components; water minerals follow the HISTORY; the contrapositive twin [stripping H2O strips exactly the evaporite basin + its types]; determinism; the probe-convenience exclusion); **slice 3** the AUTONOMOUS-KNOWLEDGE audit — `tests/test_geo13_knowledge.py` (14 pins, each 63.5 clause integrated E2E through the REAL knowledge chain: the bot's payload audited by key-set AND value vs truth; knowledge only after operations; the instrument ladder from delivered payloads; estimates ≠ truth; the doubt-band re-measure; the wrong hypothesis's real cost staying booked; the two-window conjugate convergence; the six-way inheritance [only-what-was-measured, planet-keyed, provenance + degraded confidence, confirmed → indicated]); **slice 4** the PRODUCTION-COMPLETENESS routes — `tests/test_geo13_routes.py` (10 pins, one per 63.6 route, each E2E deposit→product with the mass+chemistry identities at every hop: metallic [magnetic→Steel-304 + the full water-fund identity incl. the drawn parcel's own moisture], silicate [the honest no-method stop + the borate glass line at 12.6 wt%], hydrated [structural water never free, the 2.2 MJ/kg Class-B premium], ice [the staged LOX/LH2 pair], multicomponent [three streams at three different table rows, the smelt heap re-milled at the strictly-lower second-pass share], poor [the ledger refusal + the no-silent-upgrade differential], deep [the honest refusal ladder + the real cased borehole→hoist→smelt], tailings [the production-lookup second-pass check, the never-zero second heap]); **slice 5** the THROUGH AUTONOMOUS MISSION — `tests/test_geo13_mission.py` (10 pins over the deterministic record of ONE full 20-step mission run by the REAL brain under VON_SURVEY_BRAIN: arrival→landing ticket→256-cell orbital catalogue born before any surface step→the autonomous campaign [75 mines, 58 honest depletions, the hypothesis book with 50 refuted staying]→the cased borehole+core+XRF→the agent's OWN assessment [4204.0 vs truth 5398.858]→the magnetic campaign→the four production materials→the HONEST fabricate refusals [a physically-founded negative is a valid result]→the surface identity 1.9e-9 over ~30 t→the TERMINAL stay-or-move = the brain's own move_to; the harness checks, NEVER substitutes a decision; step 2's planet pick honestly mapped to the fleet-level my_bot policy). Acceptance: the five batteries 71 pins green standalone + the adjacent sets in one run each, ruff 0, the FULL CORPUS on the final tree (scripts_n69_corpus.log), first_departure detached. Registered remainders (the honest wall): the 16th deposit type qualified surgically (the registered rarity); no seed-42 resource-deficient body (the GEO-7 anchor carries the class); the crust-vs-mantle distinction at the differentiation-fact level (no separate mantle-composition book); pores/adsorption stay class labels; single-contact H2SO4 Class-B; collectorless flotation; the mission's fabricate verdicts refuse honestly (short materials / process-not-proven electronics) | L | GEO-12 |

**Gate GEO**: the full autonomous geological exploration cycle (TZ §54 scenario, 23 steps)
runs reproducibly; failure modes (poor deposit, wrong hypothesis, stranded drill) are
possible and registered.

---

## 8. Metrics, Data & Experiments (summary)

- **Fitness (config per experiment)**: survival time, reproduction success, resource efficiency,
  minus **thought cost** (sim-compute credits + real $ share). Exact weights are experiment
  config, never hardcoded — G0–G5 and ablations reuse the same metrics.
- **Survival**: Kaplan–Meier per group (lifelines), log-rank tests (scipy) in reports.
- **K(g) decay curve**: per lineage, share of verified/refuted/unverified entries by generation;
  slope = headline artifact for H2 (novelty report measure "knowledge decay curve").
- **Physical cost of hallucination**: Δ(wrecked parts + wasted energy + attributable deaths) per
  1k ticks between `p_hallucination=0` and `p=x` runs.
- **Inherited defects**: fraction of deaths from inherited (vs new) defects; lineage lifetime
  from defect-insertion event (queries in P5-T06).
- Every experiment: preregistration file → batch run → report (`.md` + charts) → corpus entry.
  Data layout is DOI-ready from P6-T03 so publishing later is a copy operation, not a project.

---

## 9. Risks & Fallbacks

| Risk | Signal | Fallback |
|------|--------|----------|
| GLM API outage/limits | provider errors, queue latency | local zoo tier auto-fallback (P4-T10); batch pauses at budget trip |
| LLM brains too weak (0.5–4B) | zoo bench scores low; ladder fails with LLM but passes scripted | expand zoo (4B tier), raise decide-cadence, narrow toolset; scripted agents keep the project unblocked — **sim never waits on AI competence** |
| Cost overrun | monthly monitor trips | hard caps (I-9); strong tier only for design/assembly decisions; replay mode for CI |
| Determinism breaks | CI golden-seed fails | revert PR; no exceptions (I-3) |
| Godot/protocol drift | client crashes on snapshot | schemas are generated from pydantic (single source); protocol version field in every snapshot |
| Scope creep | ticket touches non-ladder features | MVP freeze (I-7); new idea → ticket in Phase 8 backlog |
| Zoo RAM pressure (16 GB) | OOM / swap during batch | ≤3 local instances; batch parallelism auto-drops; P4-T06 RAM profiles |
| Data loss | runs/ deleted | runs/ git-ignored but corpus manifests + aggregates committed per experiment; owner backs up runs/ |

---

## 10. Invariants (hard rules)

1. **I-1**: `WorldState` is the only truth; agents see frozen snapshots; agent-stated outcomes are
   never trusted — the sim computes results with its own seeded RNG.
2. **I-2**: death is irreversible; no respawn code path may exist; dead units never act again.
3. **I-3**: all randomness via the seeded RNG registry; same seed ⇒ byte-identical batch/replay
   event log (CI-enforced).
4. **I-4**: every LLM call is logged with prompt, response, usage, cost — never discarded.
5. **I-5**: no wall-clock reads inside sim logic; only the clock abstraction.
6. **I-6**: batch mode runs fully offline in replay mode; live-provider batch requires explicit
   budget config.
7. **I-7**: MVP scope freeze: one planet, grid surface, class-C travel stubs; no orbital
   [Ночь 29+ (2026-12-28): заморозка снята решением владельца D16 (см. §2) и пост-MVP фазами;
   орбитальная механика и мультипланетность реализованы глубоко (§6.5); строка сохранена
   как историческая запись эпохи MVP, действующие ограничения — §2/D16 + §10 I-1..I-11;]
   mechanics, no multi-planet, no sexual reproduction until Phase 8.
8. **I-8**: zero simulation logic in the Godot client; client = viewer + approvals only.
9. **I-9**: budget caps are enforced in code, not by discipline; keys never in logs/corpus/git.
10. **I-10**: spec (`docs/spec_ru.md`) wins over this plan on domain conflicts; reconciliation via
    ticket, not silent edits.
11. **I-11**: English code/docs; every module docstring cites the spec section it implements.

---

## Appendix A — Ticket Template

```markdown
### <P?-T??> <title>
- Goal: <one sentence, outcome-shaped>
- Paths: <exact files/dirs to create or touch>
- Spec refs: <§…>   Plan refs: <§…>
- DoD:
  - [ ] <observable, testable condition>
  - [ ] tests: <which>
  - [ ] docs: <docstring cites spec §; CHANGELOG entry>
- Size: S|M   Deps: <IDs>
- Notes for implementer: <constraints, e.g. "use networkx, do not hand-roll">
```

## Appendix B — Stage Report Template (`reports/STAGE-P<N>.md`)

```markdown
# Stage P<N> report
- Done: tickets <IDs> — one line each with evidence (test names, demo command)
- Demo: exact command(s) the owner can run
- Deviations from PLAN.md: <list or "none">
- Decisions taken without owner: <list or "none">
- Open questions for owner: <list>
- Next phase readiness: <what Gate N+1 needs>
```

## Appendix C — First actions for the orchestrator (start here)

1. Read `RESEARCH.md` (at least §0–§5: goal, hypotheses, novelty claims) and create the private
   repo; lay out §6; execute P0-T01…P0-T07 (some in parallel via sub-agents).
2. Ask the owner to fill `.env` (GLM key) — before Phase 4, not needed for Phases 0–3.
3. Prepare Gate 0 demo: `python -m vnp_sim.demo` determinism evidence.
4. Deliver `reports/STAGE-P0.md` and **stop for owner approval**.
