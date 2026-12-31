# N70-A — GEO-11 registered remainders closure (night 70, task N70-A)

Branch `wt/n70a` (base `main` @ e7d931d). The two REGISTERED gaps the
night-67/68 journals carried («остаются кросс-мировой глубокий EV-поиск и
re-decline при изменении энергосостояния») are closed, pinned, and green.

## What shipped

### Remainder 1 — the energy-state re-decline («повторная проверка при изменении энергосостояния»)

- `vnp_sim/units/survey_brain.py`: `decline_energy_frac(obs)` (the poll's
  tank fraction — the shipped seam's own battery fraction),
  `decline_energy_marginal(frac)` (the class: below the shipped
  `ENERGY_RESERVE_FRAC` survival line — the same line decide()'s branch 1
  and `SurveyBudget.from_obs` read; NO new constant),
  `reopen_declined(energy_book, frac)` (the pure seam: an entry whose
  recorded context sat BELOW the line is re-opened by a poll reading
  at/above it — the recovery direction the registration names; every
  other combination stays closed — the class crossing IS the
  hysteresis). The verdict is NEVER re-derived inside the seam: the
  entry simply leaves the book so the EXISTING decide path re-runs
  `mine_or_decline` (nothing auto-committed).
- `vnp_sim/units/brain.py` (additive, gate-gated, byte-identical
  default-off): the poll's re-open block (before any branch reads the
  declined book), the energy-context recording at the two existing
  decline-recording sites, the `declined_energy` book on
  init/save/load/hop-reset. Old saves resume without the key and read
  healthy (never re-opened); the hop reset semantics stand.

### Remainder 2 — the cross-world deep EV search («глубокий EV-поиск между мирами»)

- `vnp_sim/units/survey_brain.py`: `world_survey_plan(geo_worlds,
  here_pid, tickets, fuel_kg=None)` — a PURE function (the
  survey_plan pattern): each world's LIVE measured kg dressed by its own
  knowledge grade (the ledger's own `KNOWLEDGE_DRESSING`), times the
  record-level confidence (own 1.0 / inherited degraded), over the
  honest round-trip ticket `SURVEY_ROUND_TRIP (2.0) x` the hop menu's
  one-way quote (the my_bot survey-jump precedent: outbound + the same
  back — a prospector never flies one-way into a fuel trap on a guess;
  Class-C registered in the docstring, no adaptive margin at the brain
  level). Ranking: measured worlds by the EV score (value-per-cost, the
  `SurveyOption.score` precedent); a bookless-but-known record
  ("surveyed" — first-pass rich row / all cells dead) and the unknown
  world rank after them by the PRICE of the look — the unknown never
  outranks a measured one on a guess (the night-63 rule at the brain
  level). `surface_residual(beliefs, declined)` publishes the trigger
  facts (live prospects / refuted / declined / exhausted — an unmeasured
  map is NOT exhausted).
- `vnp_sim/universe/sim.py` `geo_advice_for` wiring: the ship's own
  `ai_memory.geo_worlds` records, the hop menu's one-way tickets
  (`reachable_targets` — the environment's own quote the fleet survey
  policy prices), the tank and the brain's declined book feed
  `survey_advice`'s new optional keyword block. The advice dict gains
  the `next_worlds` key ADDITIVELY (ranked candidates capped at 8, the
  cells-8 precedent) — the two-argument call publishes exactly the
  pre-N70-A key set.

### The battery — `tests/test_geo11_remainders.py` (13 tests, ~1.2 s)

1. `test_the_marginal_decline_reopens_on_the_recovery_crossing` — the
   pure seam, the exact re-opened set, the line's semantics, the
   direction (recovery only).
2. `test_the_wired_poll_reopens_and_re_decides_by_the_existing_path` —
   the wired re-open + the SAME poll's re-decline with the fresh context
   (the before/after states).
3. `test_the_healthy_decline_ignores_noise_and_persists` — the
   hysteresis (the shipped band) + the wired book untouched.
4. `test_the_reopen_can_flip_the_verdict_when_the_map_improved` — the
   honest chain: marginal decline + improved map + recovered tank ->
   re-open -> the ledger clears -> the craft walks to the prospect; the
   CONTROL (healthy-context decline, same improved map) stands.
5. `test_the_gate_off_poll_never_touches_the_books` — the default-off
   corpus pin.
6. `test_the_energy_book_rides_the_save_additively` — round trip, the
   old-save derived-healthy default, the hop reset.
7. `test_the_ranked_candidates_are_the_books_ev_arithmetic` — the exact
   ranking over the controlled fixture + the AUDIT re-derivation from
   the books (the exact expected kg/scores/round trips).
8. `test_the_unknown_world_never_ranks_above_a_measured_one` — incl.
   the extreme (a 1 kg book vs the cheapest guess).
9. `test_the_world_plan_is_pure_and_deterministic` — 3 identical runs,
   no input mutation, the here world never ranks, unpriced worlds drop.
10. `test_surface_residual_flags` — the trigger-facts arithmetic.
11. `test_survey_advice_gains_next_worlds_additively` — the additive
    contract (the 2-arg call unchanged), the exact rows, determinism,
    JSON-safety, the rows cap, the unpriced tank (affordable=None).
12. `test_the_remainder_code_is_truth_free_by_key_set` — the source
    scan + the recursive key-set walk.
13. `test_the_live_wiring_publishes_the_ranked_next_worlds` — the real
    sim end-to-end (deploy, the ship's records, build_observation: the
    measured candidate first with the books' arithmetic, the round trip
    = 2 x the menu quote, the unknown tail by ticket price, the orbital
    catalogue live prospects).

## Acceptance (verified)

- `tests/test_geo11_remainders.py` 13/13 green standalone (~1.2 s).
- The adjacent set in ONE run (169 tests):
  geo11_remainders + geo11_routing + geo11_ev + geo11_inherit + beliefs
  + survey_verbs + observability + geo13_knowledge — all green.
- `tests/test_geo13_mission.py` (the 75-mine determinism battery)
  10/10 green — the gate-ON corpus behavior is provably unchanged (see
  the honest finding below).
- `ruff check .` clean tree-wide.
- 4 checkpoint commits + this final one.

## Honest findings / registered notes

1. **The wired-path dormancy of the re-decline seam (by construction,
   pinned as a property)**: decide()'s survival bar (branch 1: energy <
   0.25 x battery) returns BEFORE the ledger branches, so a decline
   the wired decide path itself records always carries a
   healthy-context fraction — `reopen_declined` never fires on those
   entries (the battery pins: a healthy-context decline ignores noise
   AND swings; the geo13 mission trace is byte-identical with the gate
   on). The seam serves the states that path cannot reach: entries
   recorded outside decide's precedence (other callers / direct book
   writes / old saves), exactly the registered API-level gap. NOTE:
   branch 3 (the underfoot commit cell) re-runs the ledger EVERY poll
   and refreshes the recorded context with the current fraction — that
   is the decide path's own re-evaluation cadence (shipped), not the
   re-open seam.
2. **Ownership note**: the brief's ownership list named
   beliefs.py / ai/memory.py / sim.py as the additive touch-points "if
   the wiring needs it"; the declined book and the poll live in
   `vnp_sim/units/brain.py`, so the re-decline wiring NECESSARILY
   touched brain.py — additively, under the existing
   `survey_brain.survey_brain_active()` gate seams, byte-identical
   default-off (pinned). No other files outside the ownership set were
   touched; PLAN.md / CHANGELOG.md / instructions.md / reports/* /
   docs/* untouched.
3. **The advice cost**: `geo_advice_for` now computes the hop menu
   (`reachable_targets`) when the craft's rover is on the ground — the
   same menu my_bot consumes every poll (memoized kernel pricing); the
   default corpus keeps the AI gates closed, so the builder is never
   called and the legacy packet stays byte-identical (the inherit
   battery's gate-off pin re-verified green).
4. **Leftover (registered, not invented)**: `mine_or_decline`'s
   verdicts remain tank-independent (the shipped `Economics` prices no
   energy: `max_energy_kj_per_kg=None`). The re-decline seam re-EXAMINES
   on an energy-state class change, but for a verdict to flip on energy
   ALONE the ledger would need an energy-priced economics gate — a new
   economics channel (TZ §65's no-second-reserves territory), honestly
   left to the owner. The battery's flip case is the honest composite
   (the recovery crossing + the map's own lab improvement).
5. **The "surveyed" class ranks by ticket, not by the first-pass rich
   row** (documented choice): the rich row is a world-level scalar
   with ~30% honest error and no kg book — the brain's EV currency is
   kg; ranking a bookless world by its richness scalar would be the
   FLEET policy's coarse ranking, which the deep search exists to
   supersede. The rich value rides the record verbatim (a fact, never
   a ranking input at this seam).

No registered bugs found on the shipped machinery (no xfail needed in
the battery).
