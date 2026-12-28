# RESEARCH.md — Autonomous Von Neumann Probe Simulator: Scientific Program

> **Agent reading guide.** Four documents define the project:
> - **RESEARCH.md** (this file) — the WHY: global goal, hypotheses, what counts as a result,
>   what must never be claimed as novel, sources, and the science action plan.
> - **instructions.md** — the constitution: philosophy, invariants, the working
>   protocol for the AI agent (§27–§57: task protocol, night protocol, bundle
>   delivery); phases live in `docs/ROADMAP_PHASES.md`, the authoritative
>   engineering route in `docs/TZ-PHYSICAL-ENGINEERING-REALISM.md` (its §26
>   carries the registered N57–N61 plan; dated night 57).
> - **PLAN.md** — the HOW: architecture, tickets, phase mapping to instructions.md §26.
> - `docs/spec_ru.md` — domain truth (the owner's 20-section technical project, v1.0).
>   On any conflict (owner 2026-12-10): **instructions.md + RESEARCH.md > spec > PLAN.md**.
>
> VON is a **simulation** (a research instrument; the client is view-only, I-8) —
> not a computer game.
>
> An agent writing simulation code must understand §0–§5 of this file. An agent running
> experiments (Phase 6+ of PLAN.md) must follow §5–§9 exactly.

---

## 0. Global Goal

Build and run an **experimental environment** for studying long-term autonomy, engineering
reasoning and evolution of artificial systems: autonomous self-reproducing agents ("von Neumann
probes") that plan, mine, manufacture, repair, reproduce and die in a world with **physically
verified production**, **irreversible death** and **inheritance of everything** — body, brain,
production strategies and knowledge.

The point of the project is *not* to demonstrate that an LLM can talk about self-replication.
The point (spec §23) is to test whether agents can **actually achieve self-reproduction in a
complex physical medium** — where a part that is declared manufactured does not exist until the
physics says it does, and a dead probe stays dead.

**Main hypothesis (spec §0.2):**

> Совместная эволюция конструкции космического аппарата, его интеллектуальной архитектуры и
> производственных возможностей в условиях неполной наблюдаемости, ограниченных ресурсов и
> физических последствий ошибок позволяет формировать более устойчивые стратегии автономного
> исследования и самовоспроизводства, чем независимая оптимизация этих компонентов.

This is a hypothesis, not an established result. The whole experimental program (§5–§6) exists
to confirm or refute it, piece by piece, as H1–H4.

**The one methodological principle (spec §23):** the AI has full freedom of decision-making —
it may err, hallucinate, change goals, invent technologies, pass defects to descendants — but it
has **no ability to violate the laws of the virtual universe**: it cannot create matter from
nothing, get free energy, produce a part without a technological process, cancel damage, declare
a broken unit functional, or change world truth with its text output. In PLAN.md this is
enforced as the **ground-truth firewall** (I-1, P1-T05) — a *tested property*, not a slogan.

---

## 1. Research Questions (spec §19) and how they map to hypotheses

| # | Question (condensed from spec §19) | Served by |
|---|-------------------------------------|-----------|
| Q1 | Which mode of intelligence inheritance best preserves useful knowledge across generations? | H2 |
| Q2 | How much does joint evolution of construction and AI beat independent optimization? | H3 |
| Q3 | Can agents discover and build new technological chains autonomously? | H3, P8 open-ended runs |
| Q4 | Can natural selection reduce critical AI errors over generations? | H2/H4 metrics, P8 |
| Q5 | Do specialized probe sub-populations emerge from identical starting capability? | P8, diversity metrics |
| Q6 | Is it better to inherit the parent's whole history, or only verified knowledge? | H2 directly |
| Q7 | How do AI architectures fare when the planet/resource distribution shifts? | H4 directly |
| Q8 | Can the system keep generating new useful functions without a fixed endpoint? | P8 open-endedness |

---

## 2. State of the Art — what already exists (do not rebuild, do not claim)

Sources `[n]` refer to §10. Full survey rationale: the owner's novelty audit (Nov 2026,
`download/Проверка_новизны_симулятора_зондов.docx`).

**D1. Self-replicating machines & probe concepts.** NASA's 1980 study proposed autonomous
lunar factories with self-replication [5]. JohnnyVon simulated self-replicators in continuous
space with virtual physics (2003) [1]. Robots physically reproduced a simple structure
(Cornell, 2005) [2]. Decision-making self-replicating robot systems were simulated explicitly
(Jones & Straub 2021) [3]. Near-term self-replicating probe concept design exists [4]; galactic
exploration strategies were modeled [6]; an independent research series on self-replicating
probes is public (Deep Time AI) [7]. The closest conceptual neighbor: **electricsheephq/von-
neumann-probe** (GitHub, Aug 2026, MIT license) — a ground-testing-ladder roadmap and
engine-neutral action contract, documentation-stage only (4 commits at audit time) [8].

**D2. LLM agents building production in open environments.** Factorio Learning Environment
(2025): agents build factory chains in a game with fixed recipes [9]. Project Sid (2024):
large populations of LLM agents with culture transmission in Minecraft-like worlds [10].
Voyager (2023): open-ended embodied agent with a portable skill library [11].

**D3. AI architecture evolution.** Darwin Gödel Machine (2025) evolves agent code against
benchmarks [12]. ADAS (ICLR 2025) discovers agentic designs automatically [13].

**D4. Body–brain co-evolution.** Sims (1994) co-evolved morphology and control [22];
Evolution Gym (2021) is the large-scale soft-robot co-evolution benchmark [14].

**D5. Planetary mining robotics.** NASA SRC2 and SEELO simulate lunar excavation [16][17];
multi-robot lunar ISRU cooperation studied (2023) [18].

**D6. Cultural/knowledge transmission in agent populations.** Cumulative culture across
animals/humans/machines [19]; cultural transmission without human data (DeepMind 2022) [20];
cultural evolution in synthetic swarms [21].

**D7. Embodied LLM hallucinations.** HEAL (2025) benchmarks hallucination *frequency* in
embodied agents [15].

**D8. Artificial-life overviews** for positioning and venues: [23].

**Consequence (spec §20):** novelty cannot be claimed from *combining* these directions —
every component exists somewhere. The contribution must be measured effects and artifacts that
only this environment can produce (§4).

---

## 3. NOT New — never write these into claims, papers, or README

1. The idea of simulating self-replicating machines [1][2][3].
2. Co-evolution of morphology and control [22][14].
3. Automatic generation/evolution of AI agent architectures [12][13].
4. LLM agents building production chains in open environments (from game recipes) [9].
5. Populations of agents with cultural transmission [10][19][20].
6. Portable skill libraries as inheritable memory [11].
7. Planetary resource mining simulation [16][17][18].
8. Benchmarks of embodied-agent hallucinations [15].
9. Multi-objective evolutionary algorithms and event-driven simulation as *tools*.

Rule for all generated texts: if a sentence claims one of the above as new, it is a bug — fix
the sentence, not the survey.

---

## 4. What IS Claimed as Novel (audit result, Nov 2026)

Four pillars where the novelty audit found **no direct implemented analog**:

- **P1. Unified full-lifecycle environment under "environment never helps the agent."**
  Arrival → landing → geology → mining → manufacturing → assembly → qualification → death,
  with the ground-truth firewall as a tested property. Nearest works cover only fragments:
  FLE (production only, fixed recipes) [9], DGM (code lineage only, no body/world) [12],
  electricsheephq (roadmap + contract, no implementation yet) [8].
- **P2. Physically verified production layer.** Continuous technological routes, parts with
  factual quality/tolerances, scrap, compatibility checks, machines with wear, hidden defects.
  Nothing in the surveyed literature lets an agent build production *and* validates the result
  physically.
- **P3. Joint three-layer co-evolution with dual inheritance.** Hardware genome + brain + production
  strategies evolve together; knowledge is inherited through a **Verified Knowledge Ledger (VKL)**
  with provenance and verification status; defects are inherited too. Not found anywhere.
- **P4. Experimental program on hypotheses H1–H4 with thought-cost accounting.** No surveyed work
  tests whether *physical grounding changes evolutionary outcomes* (H1) or manipulates
  hallucination pressure with physical consequences.

**Named artifacts** (the audit's recommendation: name things so they become citable — the
"skill library" of Voyager [11] is the precedent):

| Artifact | One-line definition | Where |
|----------|--------------------|-------|
| **VKL** (Verified Knowledge Ledger) | inheritable records with origin + verification status; the Experiment API is the only verifier | PLAN.md §4.7 |
| **Ground-truth firewall** | agents propose, environment disposes; proven by property tests | PLAN.md §4.10 |
| **K(g) — knowledge decay curve** | share of verified/refuted/unverified entries per generation g; slope = headline H2 result | PLAN.md §8 |
| **Physical cost of hallucination** | Δ physical losses (wrecks, scrap, energy, deaths) between hallucination-pressure levels | PLAN.md §8 |
| **Inherited-defect statistics** | lineage deaths attributable to defects inserted k generations earlier | PLAN.md §4.8 |

---

## 5. Hypotheses H1–H4 — exact wording and operationalization

Wording is from spec §20 (verbatim). Operationalizations below are the preregistration
defaults; deviations require a new preregistration *before* data collection.

### H1 (physical grounding changes evolution)

**[Dated night 57 — platform status, NOT a verdict:]** the pilot campaign
was run (N28, `reports/EXP-H1-PILOT.md`): the platform conducts a paired
seeded campaign end-to-end; the axis was INERT on the uniform RULE-bot
class (arms byte-identical). A designed-fleet probe (N41-S2,
`reports/EXP-H1-AXIS-DESIGNED.md`) showed the axis is REACHABLE for the
designed class (chain_stocks_ships 0≠3) but behavior did not yet differ
(SHIP_BUILT=0 at the time). Since night 56 the live fleet replicates
(SHIP_BUILT>0), so a real campaign will see second-generation data.
Confirm/refute remains FORBIDDEN until the preregistered campaign (canon
§26.4–26.5, N60–N61); the pilot's legacy arm is NOT the fair abstract
baseline (owner question registered in EXP-H1-PILOT).

> Физически ограниченное производство и возможность необратимой гибели меняют результаты
> эволюции интеллектуальных систем по сравнению с абстрактной средой самовоспроизводства.

- **Axis**: production resolution = physical (quality rolls, compatibility, wear, scrap — PLAN.md §4.6)
  vs abstract (recipe + time → success, no margins).
- **Design**: ≥2 seeds × ≥10 episodes per arm, identical maps/brains; PLAN.md P6-T04.
- **Primary metric**: reproduction success rate per 10k ticks; secondary: survival
  (Kaplan–Meier, log-rank), cause-of-death distribution, scrap rate.
- **Confirm**: significant distribution difference (log-rank p < 0.05) AND qualitative shift of
  death causes toward production-related in the physical arm.
- **Refute (publishable negative)**: indistinguishable distributions across seeds → abstract
  environments are valid proxies for this class of questions.
- **Trap**: do not tune the abstract mode to be weak. It must be a *fair* baseline (same recipes,
  same timings).

### H2 (verified inheritance helps; excessive inheritance of wrong models degrades)

**[Dated night 58 — platform status, NOT a verdict:]** the VKL machinery
this axis needs now EXISTS (canon §29: derived verification statuses, the
P5-T04 policy switch all/verified_only/all_with_mutation, the logged
inheritance events = the K(g) source, the observation memory block, the
child's consultation of the inherited ledger — gated, byte-identical when
closed). The first campaign (EXP-H2-CAMPAIGN1, exploratory per its
preregistration: no power calculation possible) RUNS on the uniform fleet
(the designed class measured NOT viable — docs/prereg/PREREG-H1-DESIGNED-
DIAGNOSTIC). The pilot measured the machinery working end-to-end but the
four arms' OUTCOMES identical (the inherited dead-well bans are redundant
with the child's own pre-flight recomputation on the same-family class) —
disclosed in the prereg BEFORE the campaign. Confirm/refute claims remain
forbidden outside the preregistered criteria (prereg §10).

> Наследование проверенных инженерных знаний улучшает устойчивость популяции, но чрезмерное
> наследование ошибочных моделей приводит к систематической деградации поколений.

- **Axis**: VKL inheritance policy = `all` / `verified_only` / `all_with_mutation` (PLAN.md P5-T04).
- **Design**: ≥3 policies × ≥10 lineage runs, ≥20 generations or extinction; PLAN.md P6-T05.
- **Primary metric**: **K(g)** slope per policy; secondary: lineage survival, reproduction rate,
  functional-knowledge share at birth.
- **Confirm part 1**: `verified_only` ≥ `all` on survival (non-inferiority margin preregistered).
- **Confirm part 2**: `all` with polluted ledgers shows significant K(g) decline and elevated
  production-related deaths across generations.
- **Refute**: K(g) flat everywhere → inheritance robustness is insensitive to verification;
  report and investigate filters (selection pressure may already clean ledgers — check logs).

### H3 (joint co-evolution beats independent optimization)

> Совместная эволюция производственной инфраструктуры, аппаратуры и ИИ создаёт стратегии,
> которые не возникают при независимой оптимизации компонентов.

- **Axis**: groups G2/G3/G5 of §6 (single-layer vs joint evolution), plus rotation baselines.
- **Primary metric**: end-of-run composite fitness; secondary: presence of *co-adaptation
  signatures* — strategies present in joint runs and absent in all single-layer runs
  (e.g., hardware choices causally coupled to production thresholds, extracted from lineage DB).
- **Confirm**: joint > single-layer on fitness (p < 0.05) AND at least one reproducible
  co-adaptation signature documented with causal trace.
- **Refute**: no fitness gap and no signatures → components are approximately independent;
  a useful engineering simplification, reported honestly.
- **Schedule**: after MVP, PLAN.md P8 (needs stable mutation operators from P5).

### H4 (architectural diversity beats mono-architecture under environment shift)

> Популяции с разнообразными архитектурами ИИ могут быть устойчивее к изменениям планетарных
> условий, чем популяции с единой оптимизированной архитектурой.

- **Axis**: mixed-zoo vs mono-zoo populations (brains from the qualified zoo bench, PLAN.md
  P4-T07); mid-run shift of planet parameters (deposit distribution, day length, temperature).
- **Primary metric**: post-shift population survival at horizon T; secondary: time to restore
  pre-shift reproduction rate; architectural diversity index (spec §16.3).
- **Confirm**: mixed > best mono on post-shift survival (p < 0.05).
- **Refute**: mono wins or tie → diversity premium not supported in this environment.
- **Schedule**: PLAN.md P8; preregister the shift parameters before any mixed run.

---

## 6. Experimental Program (spec §16, condensed)

### 6.1 Groups G0–G5

| Group | Construction | AI | Inheritance |
|-------|--------------|----|-------------|
| G0 | fixed | fixed algorithm | none |
| G1 | fixed | adaptive | none |
| G2 | evolving | fixed | yes |
| G3 | fixed | evolving | yes |
| G4 | evolving | evolving | yes |
| G5 | evolving | evolving | yes + production strategies |

G5 is the flagship (spec's main hypothesis is a G5 vs {G0–G4} claim). Every group must run on
the same maps, seeds policy, budgets and metrics.

### 6.2 Metrics

**Task metrics (spec §16.2)**: survival; landing success (P8+); production success; reproduction
success; lifetime; resource efficiency; energy efficiency; scientific return; robustness under
perturbation.

**Evolution metrics (spec §16.3)**: genetic diversity; AI-architecture diversity; technological
diversity; evolution speed; lineage persistence; share of inherited improvements; degradation
frequency; **share of independent discoveries** (several lineages independently inventing the
same process — requires the similarity-hashing detector, PLAN.md P8; until then logged as
disabled).

**New metrics unique to this project (§4 artifacts)**: K(g) decay curve; physical cost of
hallucination; thought-cost share of fitness; inherited-defect death share.

### 6.3 Statistical methodology (spec §16.4, binding)

No conclusions from single runs. For every arm: multiple independent series; identical initial
conditions; varied seeds; **full history saved**; means with confidence intervals; outlier
analysis; cause-of-death analysis; bootstrap for complex statistics; Kaplan–Meier survival
curves (lifelines). Preregistration *before* each series (template `docs/prereg/TEMPLATE.md`,
PLAN.md P6-T06; **dated night 58:** `docs/prereg/` EXISTS — created by the
N60 campaign-preparation batch before any data collection: the TEMPLATE,
PREREG-H2-CAMPAIGN1 (running, exploratory), PREREG-H1-DESIGNED-DIAGNOSTIC
(the fleet-class suitability verdicts), H4-H3-PLANS-AND-GAPS (the owner
gates: the H4 zoo source, the H3 mutation operators + the mid-run
environment-shift mechanism)): hypothesis, arms, metrics, confirmation/refutation criteria, N, seeds, budget.

---

## 7. Science Action Plan (synced with PLAN.md phases)

| # | When | Action | Output |
|---|------|--------|--------|
| S1 | PLAN.md P0 | Preregistration template; README positioning section (D1–D8 contrast); ADR citing this file | `docs/prereg/TEMPLATE.md` (создаётся партией N60, канон §26.4), README |
| S2 | PLAN.md P3 gate | **Manual walkthrough criterion** (spec §23): the chain arrive → land → find ore → mine → refine → make part → assemble child must be passable *by hand*, each step validated by the physics core, before LLM experiments start | Gate-3 report section |
| S3 | PLAN.md P6 | PREREG-H1, PREREG-H2 → runs → `reports/EXP-H1.md`, `EXP-H2.md` (English, publishable style) | first two experiment reports + corpus |
| S4 | PLAN.md P6 | Corpus package: JSONL archives + parquet aggregates + manifest, DOI-ready layout, secrets scrubbed | `runs/` layout per PLAN.md P6-T03 |
| S5 | PLAN.md P8 | G0–G5 full matrix; factorial ablation 2×2×2 (physical production × irreversible death × inheritance policy); H4 mixed populations; independent-discovery detector; K(g) and hallucination-cost studies at scale | experiment series + synthesis report |
| S6 | continuous | Half-year novelty re-check (arXiv cs.AI/cs.MA/cs.RO/nlin.AO, IEEE Xplore, patents); monitor electricsheephq repo; update §2–§4 of this file if the field moves | dated audit notes in `docs/` |

Negative results are results. A refuted hypothesis gets the same report quality as a confirmed
one — the environment's credibility depends on it.

---

## 8. Priority & Publication Path

1. **Now (repo private, owner decision)**: priority is fixed by *dated artifacts*, not by repo
   visibility — versioned spec, preregistrations (S3), CHANGELOG, tags (PLAN.md P0-T06).
2. **MVP done (Gate 5)**: demo GIF + saved replay + cost report → these are the first citable
   demos.
3. **First paper (after S3)**: *environment/benchmark paper* — the environment, the four
   contracts (Observation/Action/Engineering/Experiment) as public JSON Schema, metrics
   including K(g), the H1/H2 minimal results. Venue family: artificial life / agents / ALife
   style ([23] for positioning).
4. **Corpus DOI** (Zenodo) at first publication; repo flips **public** in the same release —
   an explicit owner decision at Gate P8-publication, never automatic.
5. **Positioning discipline**: every paper/README cites [8][9][12] and states the contrast
   table (populational three-layer evolution; VKL dual inheritance; H1–H4; implementation vs
   roadmap for [8]). Never cite a source not present in §10 (or newly verified by an
   owner-approved search with the URL logged).

---

## 9. Integrity Rules for Agents (binding)

1. **Never invent data.** Every number in a report must be traceable to a corpus artifact
   (episode id + query). If a number cannot be produced, write "not measured".
2. **Preregister before running.** Editing criteria after seeing data is forbidden; surprises
   go to a "post-hoc observations" section, clearly labeled.
3. **Baselines stay fair.** The abstract-production mode of H1 and mono-zoo of H4 must be
   configured honestly; weakening a baseline to win is scientific fraud in miniature.
4. **Cite only §10** or newly verified sources logged with URL and date. No decorative
   citations; no citing papers not opened.
5. **Claims discipline**: §3 items are never claimed as new; §4 claims are always paired with
   the audit date and the contrast table.
6. **Language**: experiment reports and paper drafts in English; stage reports and this file in
   Russian (owner's language); code/docs per PLAN.md conventions.
7. **Spec wins** on domain conflicts (I-10); this file wins over PLAN.md on *science* conflicts
   (metrics, hypotheses, claims) — reconcile via ticket, never silently.

---

## 10. Sources

Verified during the novelty audit; all links valid as of 29 Nov 2026. Do not extend this list
without an owner-approved search (rule 9.4).

1. Smith A., Turney P., Ewaschuk R. Self-Replicating Machines in Continuous Space with Virtual Physics. Artificial Life, 2003, 9:21–40. https://arxiv.org/abs/cs/0304022
2. Zykov V., Mytilinaios E., Adams B., Lipson H. Robotics: Self-reproducing machines. Nature, 2005. https://pubmed.ncbi.nlm.nih.gov/15889080
3. Jones A., Straub J. Simulation and Analysis of Self-Replicating Robot Decision-Making Systems. Computers, 2021, 10(1):9. https://doi.org/10.3390/computers10010009
4. Borgue O., Dachwald B. Near-term self-replicating probes — a concept design. Acta Astronautica, 2021. https://arxiv.org/abs/2005.12303
5. Freitas R., Gilbreath W. (eds.) Advanced Automation for Space Missions. NASA, 1980. https://molecularassembler.com/KSRM
6. Barlow M. Galactic exploration by directed Self-Replicating Probes. arXiv:1206.0953, 2012. https://arxiv.org/abs/1206.0953
7. Stone S. The Deep Time AI research series. https://deep-time-ai.org
8. electricsheephq/von-neumann-probe. GitHub, Aug 2026. https://github.com/electricsheephq/von-neumann-probe
9. Hopkins J., Bakler M., Khan A. Factorio Learning Environment. arXiv:2503.09617, 2025. https://arxiv.org/abs/2503.09617
10. Altera. Project Sid: Many-agent simulations toward AI civilization. arXiv:2411.00114, 2024. https://arxiv.org/abs/2411.00114
11. Wang G. et al. Voyager: An Open-Ended Embodied Agent with Large Language Models. arXiv:2305.16291, 2023. https://arxiv.org/abs/2305.16291
12. Zhang J., Hu S., Lu C., Lange R., Clune J. Darwin Gödel Machine: Open-Ended Evolution of Self-Improving Agents. arXiv:2505.22954, 2025. https://arxiv.org/abs/2505.22954
13. Hu S. et al. Automated Design of Agentic Systems. ICLR 2025, arXiv:2408.08435. https://github.com/ShengranHu/ADAS
14. Bhatia J. et al. Evolution Gym: A Large-Scale Benchmark for Evolving Soft Robots. NeurIPS 2021, arXiv:2201.09863. https://arxiv.org/abs/2201.09863
15. Chakraborty T. et al. HEAL: An Empirical Study on Hallucinations in Embodied Agents Driven by Large Language Models. Findings of EMNLP 2025. https://aclanthology.org/2025.findings-emnlp.1158
16. NASA. Space Robotics Challenge Phase 2 (overview). arXiv:2109.09620, 2021. https://arxiv.org/abs/2109.09620
17. NASA. SEELO — Simulated Excavation Environment for Lunar Operations. TechPort project 146627. https://techport.nasa.gov/projects/146627
18. Rocamora B. et al. Multi-robot cooperation for lunar In-Situ resource utilization. Frontiers in Robotics and AI, 2023. https://doi.org/10.3389/frobt.2023.1149080
19. Whiten A. et al. The emergence of collective knowledge and cumulative culture in animals, humans and machines. 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8666904
20. DeepMind. Learning Robust Real-Time Cultural Transmission without Human Data. arXiv:2203.00715, 2022. https://arxiv.org/abs/2203.00715
21. Cambier N. et al. Cultural evolution of probabilistic aggregation in synthetic swarms. Applied Soft Computing, 2021.
22. Sims K. Evolving Virtual Creatures. SIGGRAPH 1994. https://doi.org/10.1145/192161.192167
23. Stepney S. Towards origins of virtual artificial life: an overview. 2025. https://pmc.ncbi.nlm.nih.gov/articles/PMC12489504

Additions from the owner-approved pre-implementation survey (2026-11-29; rule 9.4 satisfied —
the search log and per-item evidence live in `docs/survey_2026-11.md`; all links accessed
2026-11-29):

24. Factorio Learning Environment — code repository (MIT, active; engineering-reuse donor).
    https://github.com/JackHopkins/factorio-learning-environment
25. electricsheephq/von-neumann-probe — MIT license confirmed 2026-11-26 (repository remains
    documentation-only; supplements [8]). https://github.com/electricsheephq/von-neumann-probe
26. HEAL dataset (public; dataset card carries no license — local use only, no redistribution).
    https://huggingface.co/datasets/Trishna13/HEAL
27. Hintze B. Self-Replicating Language Models. arXiv:2611.25839, 2026 (weight-level
    self-replication; no physical production — baseline family for the LoRA stage).
    https://arxiv.org/abs/2611.25839
28. Dalek: A Constructive Agent Machine. arXiv:2609.03546, 2026 (theory; no embodied
    benchmark). https://arxiv.org/abs/2609.03546 ; bounded software-package replication
    audits: https://github.com/lhassa8/replicate ; third-party reimplementation of [3]
    (MIT, concept reference only): https://github.com/vishalgattani/srrs

Additional (from the spec's own bibliography, owner-provided, verify before citing in papers):
NASA ALHAT (autonomous landing/hazard avoidance); NASA JPL MuSCAT (https://github.com/nasa/muscat);
Stone S. "Growth, Not Speed" (Deep Time AI working manuscript — requires critical reading).

*Full audit with per-factor novelty comparison and threats: `Проверка_новизны_симулятора_зондов.docx` (owner's copy, Nov 2026).*

---

## 11. Автономная геологоразведка — исследовательский слой программы GEO (ночь 59; TZ-PLANETARY-GEOLOGY)

Геологическая подсистема (docs/TZ-PLANETARY-GEOLOGY.md, этапы GEO-0–GEO-7; аудит —
reports/PLANETARY-GEOLOGY-BASELINE-AUDIT.md) открывает собственные исследовательские
вопросы, ортогональные H1–H4, но измеримые той же дисциплиной (prereg ДО данных,
§6.3; доступность ≠ научный результат — урок EXP-H2-CAMPAIGN1):

- **RQ-G1 (стоимость неопределённости).** Меняет ли переход от вербатим-истины к
  приборным наблюдениям с погрешностями (GEO-4) выживаемость/экспансию флота, и как
  распределяется физическая цена ошибочных геологических гипотез (бурение пустых
  участков, истощение энергетики на бесперспективных телах)?
- **RQ-G2 (перенос знаний между телами).** Наследуют ли потомки геологические знания
  с проверкой применимости (GEO-5), и различается ли исход «наивного переноса» карт
  одного тела на другое против «осторожного переноса общих закономерностей»? Связь с H2:
  канал переноса теперь физически насыщен, а не избыточен.
- **RQ-G3 (селекция средой).** Селектируют ли геологически неоднородные системы
  (провинции, бедные/богатые тела, глубинные залежи — GEO-2/3) различные стратегии
  исследования и конструкции ИИ? Связь с H4: среда получает физическое разнообразие,
  а не только стохастику погоды.
- **RQ-G4 (экономика минеральных маршрутов).** Как минеральные цепочки переработки
  (окислы ≠ сульфиды ≠ гидраты, GEO-6) меняют структуру производственных решений и
  карту дефицитов по сравнению с обезличенной рудой?

Вердикты по RQ-G* запрещены до появления приборов (GEO-4) и preregistration; пилоты
пригодности (достаточность осей) обязательны до кампаний — по образцу ночей 58–59.
