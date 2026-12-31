# N70-B — GEO-12: the pore/adsorbed water-class DATA completion (subagent report — finished by the orchestrator)

Task ID N70-B, night 70, branch `wt/n70b`, base `e7d931d` (main).
The subagent was INTERRUPTED after checkpoint 1 (the mineralogy table
+ the state seam twins committed as `c4f940e`) and after writing the
battery (17 tests) and a REAL save/load bug fix in state.py — but
before writing the `_wet_rig` helper (one NameError), the NOTES.md and
the final commit. The orchestrator finished per the N67-F/N68-B/N69
precedent: the missing helper, ruff's F841 renames, this notes file,
the verification and the commit.

## What shipped

- vnp_sim/world/mineralogy.py (+102): the pore/adsorbed water-class
  tables with their literature anchors (the smectite interlayer, the
  zeolite channels, the monolayer convention);
  carrier_pore_adsorbed_wt(carriers) — the honest per-carrier
  convention rows; the honest ABSENT rows where the catalog carries
  no such phase.
- vnp_sim/world/state.py (checkpoint +67/−3, finish +16/−2): the three
  mining twins (surface, borehole deep, block panel) book the additive
  pore/adsorbed class rows through the ONE classify machine's shipped
  kwargs (pore_kg/adsorbed_kg), gated on the WET ground (the deposit's
  own registered free-water truth); an anhydrous-free body keeps the
  binary rows VERBATIM; the rows are PURE data-view rows — the binary
  water books are untouched, byte-identical.
- tests/test_water_classes.py: 17 pins — the tables + the honest
  absent rows; the four-row parcels; the T-gate (the held classes
  T-independent); the pore release band rides the shipped smectite
  100–250 C TGA band; the draw discipline (pore/adsorbed/structural
  never move in the free draw); the energy seams price only the
  structural dehydration; the data views; the save/load round trip.
- THE SAVE/LOAD BUG FIX (found by this slice's battery, fixed in the
  finish): the STRUCTURAL water companion book rode under the GEO-6
  idiom NESTED inside the contained-book block — a water-bearing body
  with NO routable VON content (the pure hydrated blanket) LOST its
  structural book on save, and the reloaded free fund then counted the
  mineral-bound water as FREE. The key now appears exactly when the
  struct book is non-empty (a strict superset of the historical
  appearance; pre-slice saves load verbatim).

## Exact test results (the orchestrator's verification)

- tests/test_water_classes.py: 17/17 passed standalone.
- With the adjacent set in ONE run (benefic_runtime, beneficiation,
  refinery, mineralogy, sampling, survey_verbs, geo13_routes + the
  battery): 92 tests — all green.
- ruff check . from the worktree: clean.

## Honest leftovers

- The rows are DATA completion (the registered remainder's own
  scope): no new water machine, no new energy constants, no new verbs.
- The typed-mass basis' same coupling (stored_typed_kg's appearance
  tied to the contained book) stays registered here — outside the
  water seam's scope, not touched.

## Registered bugs

ONE — found and FIXED by this slice (the save/load structural-book
loss described above; the fix is in the commit).
