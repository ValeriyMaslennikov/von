# N71-A — the designed-founder re-specification: the engineering notes

(the designed-engineering batch, PREREG-H1-DESIGNED-DIAGNOSTIC item (g);
the N71-A subagent, interrupted by the harness timeout after its WIP
commit `6d619a6` -- the re-spec itself was complete and measured; the
orchestrator finished the batch per the N67-F/N68-B/N69/N70-B precedent:
the comment numbers re-measured to the final specs, the two tree-truth
pins of `tests/test_n71_diagnostic.py` re-pinned, these notes authored,
the acceptance re-run on the final tree.)

## 0. The mandate and the discipline

The N60 diagnostic (docs/prereg/PREREG-H1-DESIGNED-DIAGNOSTIC.md) measured
the designed fleet NOT FIT for campaigns: 2 of 3 founders died
`stranded_in_orbit` by y~7.6, 0 births on all arms. Its consequence (g)
registered the NEXT designed-class batch: "re-specify the founders under
the physics of their missions: the transit stage for the lifter, the
margin for the ferry, the tire bases of the mirrors". The tire-basis bug
was already fixed in the N60-A tree (f995b16+). This batch closes the
other two. The discipline (the N56-A precedent): the roots were MEASURED
with probes BEFORE one spec field changed (scripts/n71_designed_probe.py,
commit d15d0b8); the re-specification touches ONLY the founder spec
fields — no vnp_sim/ physics, no kernel, no gate, no constant was moved.

## 1. The measured roots (the OLD specs, seed 4200, the sol-earth anchor
g=9.821 m/s2, v_orb=7617 m/s)

- probe-01 (the chemical lifter: 240 t dry / 720 t storable / 2 chem
  stages / 2 modules): **the TWR cannot arrest its own fall** -- 4.46 MN
  of chemical thrust vs the 940-t full stack's 9.22 MN weight; the honest
  landing ticket does not EXIST (`landing_kg=None`), and the chemical
  ue-family (4.42 km/s, storable) **books no menu row at all**
  (`hop_min_kg=None`). Stranded at spawn -> dead by y~7.6.
- probe-02 (the NTP ferry: 300 t dry / 540 t fuel, bus = the 0.2-share
  LH2 tank): the landing ticket exists (570,739.1 kg) but **exceeds both
  the 540-t pool and the 108-t bus tank** (B-2: the landing fires the
  bus ALONE -- no cross-feed), and the cheapest hop (566,131 kg) exceeds
  the pool. Stranded at spawn -> dead.
- probe-03 (the ion pathfinder): VIABLE as specified -- can_hop=True at
  spawn (hop_min 155,342.8 kg), hops, lands, survives. No field touched.

## 2. The honest physics that shapes the re-specification

Three code facts (all shipped, none changed):

1. **The BUS stage is the LAST stage** (the bottom of the stack;
   `stage_engines[-1]`), and every surface burn fires the bus ALONE
   (the B-2 no-cross-feed rule): the Earth landing ticket must fit the
   BUS TANK ALONE. The OLD specs had the small tank on the bus (0.3/0.2
   shares) -- the re-spec puts ~0.98 of the tank on the bus for both
   inner founders.
2. **A chemical bus can never land a full founder tank at the cradle**:
   at ue 4.42 km/s the 7.6-km/s braking needs `1-exp(-dv/ue) >= 0.82`
   of the stack as fuel, while a fuel_frac-1.6 tank holds 0.75 of the
   ignition mass, and no cluster count fixes the exponential -- the
   HONEST WALL (a real Earth-landing reusable chemical stack lands
   nearly empty after shedding most of its dv aerodynamically/stepwise;
   the sim's honest ticket arithmetic prices the full braking burn).
   The NTP bus closes it instead: ue 8.72 km/s prices the lifter's
   ticket at 595,555.9 kg and the ferry's at 627,828.5 kg -- both
   inside a 705.6-t bus tank (0.98 x 720 t).
3. **The hop menu books on the firing set's flow mixture with the
   deficit rule**: a tiny chemical auxiliary (0.02 share) is dropped
   from the firing set (its tank cannot cover its flow share) and the
   NTP bus books the row alone -- the old "the chemical family books
   no row" verdict disappears without touching one line of physics.

## 3. The re-specified founders (all fields; the design mission story)

| field | probe-01 the heavy-lifter | probe-02 the ferry | probe-03 the pathfinder |
|---|---|---|---|
| engine (the genome primary) | chemical | nuclear-thermal | electric-ion |
| stages | 2 | 2 | 2 |
| dry_kg | 220,000 | 240,000 | 180,000 (unchanged) |
| engines (per-stage cluster) | 4 | 3 | 2 (unchanged) |
| rover_count | 3 | 2 | 1 (unchanged) |
| fuel_frac | 1.6 (720 t) | 1.6 (720 t) | 1.0 (450 t, unchanged) |
| hold_frac | 2.0 (400 t) | 1.0 (200 t) | 0.8 (unchanged) |
| stage_engines | (chemical, NTP) | (NTP, NTP) | (ION, NTP) (unchanged) |
| stage_fuel_frac | (0.02, 0.98) | (0.02, 0.98) | (0.4, 0.6) (unchanged) |
| stage_tank_kinds | (storable, storable) | (LH2, storable) | (xenon, storable) (unchanged) |

- **The lifter keeps its mission** (the fat-hold heavy-g miner: the
  400-t hold, 3 rovers, the chemical family keys the genome so the
  children mutate around the RS-25 family) but its stack geometry is
  now the honest NTP-heavy-lift-study shape: a NERVA-quad BUS
  (4 modules = 17.76 MN, TWR 1.93 on the 940-t full stack) lands and
  lifts the heavy stacks; the chemical stage stays the cruise/upper
  family (4 RS-25s, its 14.4-t storable share + the LOX slot at the
  catalog O/F).
- **The ferry keeps its mission** (the mid-mass workhorse, the
  designed-class precedent: the LH2 kick auxiliary + the storable bus)
  and gains the N60-prescribed MARGIN: the leaner hull (240 t), the
  1.6-cap tank (720 t), the bus-heavy split (the storable bus tank
  705.6 t = 0.98 share), the 3-quad bus (13.32 MN, TWR 1.41 on the
  960-t full stack). The landing ticket 627,828.5 kg now sits inside
  the bus tank with a 77.8-t margin; the cheapest hop 574,762.6 kg
  sits inside the 720-t pool.
- **The pathfinder is untouched** -- the probe measured it viable as
  specified; no field needs changing.

## 4. The staged-dv arithmetic (the codebase's own
`staged_delta_v_seq_kms`, whole tank, per-stage families and shares)

- lifter (chem 0.02 + NTP 0.98): **17.54 km/s**
- ferry (NTP 0.02 + NTP 0.98): **16.95 km/s**
- pathfinder (ION 0.4 + NTP 0.6): **25.92 km/s**

The DESIGN_MISSION_DV_KMS = 20 km/s class floor is the BOT'S OWN
child-design mirror criterion (my_bot.py: the mirror checks the stack a
bot ASSEMBLES for its child), NOT a founder-viability gate -- the
founders are the campaign platform's spawn, not bot-designed children,
and the two inner founders honestly trade whole-tank dv for the fat-hold
heavy-g mission. Registered here as the honest trade, not hidden: the
children these founders design are still subject to the 20 km/s floor
through their own design channel.

## 5. The measured gates (the before/after table)

| founder | gate | OLD spec | RE-SPEC |
|---|---|---|---|
| lifter | landing ticket | None (TWR cannot arrest) | 595,555.9 kg vs the 705.6-t bus tank |
| lifter | hop_min_kg | None (no row books) | 549,250.7 kg vs the 720-t pool |
| lifter | stranded at spawn | True | **False** |
| ferry | landing ticket | 570,739.1 vs the 540-t pool + the 108-t bus | 627,828.5 kg vs the 705.6-t bus tank (77.8-t margin) |
| ferry | hop_min_kg | 566,131 > the 540-t pool | 574,762.6 kg vs the 720-t pool |
| ferry | stranded at spawn | True | **False** |
| pathfinder | (unchanged) | viable | viable |

The viability gate (scripts/n71_designed_diagnostic.py, the N71-B
instrument): `--fleet designed --seeds 2 --years 50` ->
**fit_for_campaign=True**, both seeds: alive=3, deaths=0,
stranded_episodes=0, bot_errors=0, landings=2, departures=3,
arrivals=3 (the fleet lands at Ceres after the pathfinder lifts the
fog; the founders mine: the 12-y probe window census -- 165
MINING_COMPLETED, 10 ISRU_REFINED, 2 ROVER_DEPLOYED, 0 deaths).

## 6. Honest walls registered (not holes)

1. A chemical-bus founder cannot land at Earth from orbit with a full
   tank at ANY spec the genome channels allow (the ue-4.42 exponential,
   section 2.2) -- the heavy-g surface program rides NERVA quads; the
   chemical family stays the genome primary (the mutation channel).
2. The founders' whole-tank staged dv (17.5 / 17.0 km/s) is below the
   20 km/s BOT child-design class floor -- the floor binds the
   children the bots design, not the platform-spawned founders
   (section 4).
3. Births: the 50-y windows show births=0 -- the designed class's
   first-birth horizon is beyond 50 y (the uniform class demonstrated
   births at y~200-460 in the night-57/58 long runs; the designed
   class's long-window birth evidence is the NEXT batch's measurement,
   not this one's claim).

## 7. What the orchestrator finished after the interruption

The subagent's harness timed out after the WIP commit (the re-spec +
its measured numbers). The orchestrator: re-ran the probe and the
viability gate on the final tree (the numbers above are the re-measured
FINAL numbers; the WIP comment block carried two stale iteration
numbers -- corrected to the fresh measurements), re-pinned the two
tree-truth pins of tests/test_n71_diagnostic.py (the cradle-verdict
honesty pin and the CLI-surface pin -- the pins' own docstrings mandate
re-measure-never-relax), fixed the probe's death-attribution key (the
N71-B instrument's registered observation), authored these notes, and
re-ran the acceptance (the diagnostic battery 19/19, the campaign
contract batteries green, ruff 0).
