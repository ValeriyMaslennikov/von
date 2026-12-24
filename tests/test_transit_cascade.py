"""N46-II-S1 (night 46, second party): the RED-side test matrix of the D-No.2
TRANSIT CASCADE batch (canon 18) -- millennia-ZBO: the reactor-block death
cascade in transit.  Until this batch the transit ZBO rode ONE constant:
``reactor_supply_w`` at departure, frozen for the whole cruise (canon 14.8
-- a block that dies on its 15th year kept its kilowatts for the 30,000
years of an interstellar chord), and the dead blocks kept HEATING the bus:
a block ship holds the 280 K point through any cruise (canon 16.2), so the
death of the last block must also cool the bus toward its own natural
equilibrium (canon 16.6: ~226.9 K, q_par 0.1192 against 0.1498 W/m2).  This
batch closes both lies with one closed form: the SEGMENT CASCADE over the
blocks' death times inside the transit window (18.2) plus the atomic aging
bank at departure (18.3).  The arithmetic/purity half of the 18.7 matrix is
THIS file; the seams (menu == predicate == booking, the event stream, the
anchor fences, the gate) are S2's parallel file test_transit_cascade_seams.

Contract source (authoritative, fixed BEFORE code):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 18 -- the constants (18.1:
NOT ONE new constant; thr = REACTOR_FAIL_FRACTION x REACTOR_RATED_S =
473 040 000 s, the 15-year death; the block kW x reactor_power_factor; the
live bus = the caller's node, the dead bus = the SAME node's t_natural),
the cascade quote (18.2: the extension IN PLACE of transit_debits_at_flux),
the aging bank (18.3: reactor_bank_transit, the exact death cap), the seams
(18.4 -- S2), the anchor expectations (18.5), the numerical pins (18.6: the
30,000-year reference cruise; the cascade kills the ZBO AND cools the bus
at once -- the closed form is the arbiter) and THE PIN LIST 18.7-S1 (a)-(g).
Also 14.6 (the registered leftover this batch closes: "millennia-ZBO with
honest block aging -- a separate batch"), 14.8 (the atomic transit doctrine
being extended), 16.2 (the bus node whose t_natural_k is the dead mode) and
16.6 (the 226.9 K / 0.1192 W/m2 numbers the dead segment leans on).  The
kernel core is written IN PARALLEL by the main agent; this matrix documents
the CONTRACT and must fail against the current kernel for the EXPECTED
reasons (the test_cryo_drift.py / test_cryo_route_hours.py /
test_zbo_cooler_design.py precedent: the matrix lands BEFORE the core, the
core greens it).

The exact pinned API (the names the core must land; every not-yet-existing
name is touched INSIDE the tests -- the dead_bus_k keyword fails with
TypeError on call and AssertionError through inspect.signature, the new
propulsion name fails with a lazy module-attribute AttributeError -- so
this FILE collects cleanly against the pre-core kernel and every pin fails
for its own expected reason, never an ImportError of this file):

  module vnp_sim.engineering.cryo (extends IN PLACE, 18.2):
    transit_debits_at_flux(ship, transit_s, mean_flux_w_m2, reactor_w,
    bus_k=T_BUS_K, dead_bus_k=None) -> ((stage, which, kind, kg)...,
    zbo_w_s) -- the SAME 2-tuple return.  deaths = sorted set of
    thr - s_i over ledger entries s_i < thr, intersected with the OPEN
    interval (0, transit_s); dead_bus_k is None OR deaths empty -> the EXACT
    current single-pass arithmetic (the byte-identical legacy fence); else
    segments [0, ..., deaths..., transit_s]: alive = blocks with
    s_i + t_k < thr, supply_k = sum REACTOR_BLOCK_KW*1000*
    reactor_power_factor(s_i + t_k) (the factor FROZEN at the segment
    start), the segment bus = the caller's bus_k while any block lives else
    dead_bus_k, the rates from the EXISTING drift_debits_after_zbo, the
    per-slot kg accumulated rate*dt across segments (ONE merged tuple per
    slot), zbo_w_s = sum draw_k*dt.
  module vnp_sim.universe.propulsion (new, 18.3):
    reactor_bank_transit(ship, transit_s) -> crossed indices -- every
    ledger entry below thr banks min(transit_s, thr - s_i) EXACTLY (the
    death cap, NO overshoot; dead-at-start entries bank 0); the return is
    the reactor_bank_seconds crossed contract; pure bookkeeping, no RNG.
  The ledger read: ship.reactor_s, normalized by _reactor_ledger(ship)
  against ship.genome.reactor_blocks; a ship without blocks reads EMPTY and
  the cascade is inert.  REACTOR_BLOCK_KW lives in
  vnp_sim.universe.genome (verified: 100.0 kWe) -- every supply in the
  oracles derives from that ONE home (no second literals).

Honest red/green table (verified on the pre-batch HEAD ``f02b333``, command:
`.venv/bin/python -m pytest tests/test_transit_cascade.py -q` -- 22 tests,
20 failed, 2 passed in 1.23s, every failure for its own expected reason;
the dot stream reads "..FFFFFFFFFFFFFFFFFFFF" -- the two dots are the
(a) green anchors, in file order):

    (a) GREEN -- test_a_green_anchor_the_reactor_book_numbers: thr =
                 473 040 000 s, reactor_power_factor(0) == 1.0,
                 REACTOR_BLOCK_KW*1000 == 100 000 W and a fresh 1-block
                 designed ship's reactor_supply_w == exactly that (the
                 integer-valued float sums exactly) -- the single sources
                 every oracle below derives from.  Must STAY green.
    (a) GREEN -- test_a_green_anchor_the_bus_node_166_numbers: the node's
                 own t_natural ~ 226.685 K (the canon 16.7 band 226.9 +/-
                 0.35, scale- and flux-invariant), q_par(280) == 0.1498
                 and q_par(226.9) == 0.1192 W/m2 derived with tank_heat_w --
                 the 16.6 numbers the dead-segment pins lean on.
    (a) RED   -- test_a_signature_extension_in_place: AssertionError -- the
                 frozen parameter list has no "dead_bus_k" yet (pre-core:
                 [ship, transit_s, mean_flux_w_m2, reactor_w, bus_k]).
    (a) RED   -- test_a_legacy_no_blocks_ship_is_the_single_pass /
                 test_a_legacy_short_cruise_deaths_empty /
                 test_a_legacy_dead_bus_none_with_real_deaths /
                 test_a_legacy_no_cryo_slots: TypeError:
                 transit_debits_at_flux() got an unexpected keyword argument
                 'dead_bus_k' (the four legacy scenes -- no blocks, no
                 deaths in window, dead_bus_k=None, no cryo slots -- must
                 stay byte-identical to the current single pass; the green
                 5-arg halves inside run and hold today).
    (b) RED   -- test_b_fresh_block_dies_at_thr /
                 test_b_worn_block_dies_at_thr_minus_wear /
                 test_b_dead_at_start_never_appears /
                 test_b_duplicate_wear_collapses_to_one_death /
                 test_b_open_interval_the_boundary_death_prices_no_dead_tail:
                 TypeError (the same keyword).  Post-landing: the death
                 times are the hand-cascade boundaries (fresh at thr, worn
                 at thr - s_i), dead-at-start blocks contribute NO death
                 and NO kilowatt (the supply-freeze pin rides a
                 demand-exceeds-one-block scene), duplicate wear collapses
                 to one honest death time with ONE merged tuple per slot,
                 and a death EXACTLY at transit_s prices NO dead tail (the
                 open interval) while a death a hair inside does.
    (c) RED   -- test_c_reference_scene_two_segment_hand_oracle /
                 test_c_the_callers_constant_no_longer_feeds_the_cascade /
                 test_c_the_two_effects_compete_the_closed_form_arbitrates:
                 TypeError.  Post-landing: the 30,000-year reference
                 cruise (3_000 x REACTOR_RATED_S) is exactly two segments
                 ([0, thr) alive at the full frozen supply and the caller's
                 bus; [thr, transit) at supply 0 and the dead bus) --
                 per-slot kg == rate_alive*thr + rate_dead*(transit - thr)
                 and zbo_w_s == draw_0*thr, both derived with the existing
                 drift_debits_after_zbo; a mismatched caller reactor_w does
                 not move the cascade branch (the ledger is the truth);
                 and the closed form arbitrates the two competing effects:
                 the today constant-alive lie books 0.0 kg, the honest
                 cascade books more than 0 but LESS than a 280 K dead bus
                 would (the cold-bus saving).
    (d) RED   -- test_d_two_slot_accumulation_and_empty_slots: TypeError.
                 Post-landing: a two-stage LH2/LH2 stack whose alive
                 segment only PARTIALLY intercepts (the demand exceeds one
                 block) -- each slot's kg == the sum of its own per-segment
                 rate*dt (BOTH segments contribute to BOTH slots), the
                 draw is left-exhausted at exactly the one-block supply,
                 and a zero-stock slot appears in NO debit of NO segment.
    (e) RED   -- test_e_pure_repeat_identical_and_ledger_read_only:
                 TypeError.  Post-landing: the same call twice is the
                 IDENTICAL tuple (exact ==, interleaving another ship's
                 quote never drifts the first), and the quote mutates
                 NOTHING -- ship.reactor_s and the stage stocks read the
                 same values after the quotes.
    (f) RED   -- test_f_exact_death_capping_no_overshoot /
                 test_f_worn_block_partial_and_crossing /
                 test_f_dead_at_start_zero_and_two_blocks_sorted /
                 test_f_cruise_caps_where_the_burn_overshoots:
                 AttributeError: module 'vnp_sim.universe.propulsion' has
                 no attribute 'reactor_bank_transit'.  Post-landing: the
                 fresh block banks EXACTLY thr (no overshoot, entry <
                 thr + 1.0), the worn block banks min(transit, thr - s_i)
                 with the honest crossed indices (0.4*thr + 0.5*thr ->
                 0.9*thr, crossed []; 0.7*thr -> thr, crossed [0]),
                 dead-at-start banks 0, two blocks cap at thr with crossed
                 sorted (duplicates of wear do NOT collapse here -- the
                 crossed book is per block), and the documented twin:
                 reactor_bank_seconds OVERSHOOTS (the burn banks the real
                 seconds -- the block worked the whole burn) where
                 reactor_bank_transit CAPS at exact death (the cruise
                 semantics: a dead block does not work posthumously).
    (g) RED   -- test_g_three_r_absent_ledger_is_the_legacy_path:
                 TypeError (the same keyword).  Post-landing: a ship whose
                 reactor_s attribute IS ABSENT (the delattr pickle) raises
                 NO AttributeError -- a no-blocks genome reads the empty
                 ledger, invents NOTHING and prices the legacy single
                 pass even with dead_bus_k set; a BLOCKS ship without the
                 attribute is tolerated by the normalizer (fresh zeros,
                 no invented age) and prices the SAME cascade as its
                 explicit-zeros twin.

Oracle discipline: every derived number comes from the kernel's SINGLE
homes -- propulsion.REACTOR_FAIL_FRACTION/REACTOR_RATED_S (thr),
propulsion.reactor_power_factor, genome.REACTOR_BLOCK_KW,
propulsion.reactor_supply_w, the existing cryo.drift_debits_after_zbo /
tank_heat_w / T_BUS_K, bus_thermal.bus_node -- hardcoded literals appear
ONLY as the canon's own round(...) sanity bands ALONGSIDE the derivation
(473 040 000, 100 000, 0.1192, 0.1498, the 226.9 band) and as scene
parameters (DEAD_BUS_K = 226.9, the canon's own rounded natural point;
the wear fractions of thr; the 3_000 x RATED reference cruise).  The hand
cascade is THIS file's own reading of 18.2 (the deaths set, the alive
filter, the frozen-at-start supply, the bus rule, the accumulation); the
rates inside every segment come from the EXISTING machine the contract
itself names (drift_debits_after_zbo -- nothing new is invented there).
No wall clock, no unseeded RNG, no network; deterministic scenes only
(the plain spawn of the battery-default universe, white-box ledger wear).

Registered ambiguities of the contract and the resolutions pinned here
(the honest reconciliation notes -- part of the project canon):

  1. In the CASCADE branch the caller's reactor_w is nowhere in the frozen
     text (18.2 derives supply_k from the ledger alone) while the LEGACY
     branch is "byte-identical to the current arithmetic" (the caller's
     word IS the price there).  Resolution: both are pinned explicitly --
     the legacy scenes honor a mismatched reactor_w exactly, and
     test_c_the_callers_constant_no_longer_feeds_the_cascade pins that the
     cascade branch ignores it (the ledger is the truth; the whole point
     of the batch is that the 30,000-year constant is a lie).
  2. A death EXACTLY at transit_s is excluded by the OPEN interval, but a
     closed-interval implementation that builds the degenerate zero-length
     segment prices IDENTICALLY (a zero-length segment books nothing).
     The pin polices the CONTRACT-OBSERVABLE: the boundary death prices
     NO dead tail (byte-equal to the alive single pass), while a death a
     hair inside prices one -- which any compliant core produces.
  3. Duplicate wear collapses to ONE death time in the deaths set, but
     the crossed-index book of (f) is PER BLOCK (two same-wear blocks both
     cross).  A non-collapsed segment walk builds an inert zero-length
     segment and prices the same; the pins police the RESULT: the merged
     one-tuple-per-slot book with finite kg, and the per-block crossed
     list.
  4. Canon 18.7 (g) words the 3-R scene as "an old pickle without a
     ledger -- cascade = legacy path".  The honest reading: a PRE-3-R
     pickle carries NO blocks at all (the genome field did not exist), so
     the normalizer's blocks<=0 early return invents nothing and the
     cascade is inert.  A ship WITH blocks but without the attribute is
     tolerated by the normalizer's documented zeros resume ("no invented
     age") and its cascade is honestly the FRESH-block cascade -- pinned
     as the tolerance sub-case against an explicit-zeros twin.
  5. dead_bus_k is an explicit scene number here (226.9 -- the canon's own
     rounded natural point, whose derivation from the ONE node is the (a)
     green anchor); the SEAM (S2's half, canon 18.4) wires
     bus_node(ship, mean_flux).t_natural_k as the caller's dead_bus_k.
     This matrix pins the arithmetic at explicit numbers -- the node's
     own value (226.685...) and the rounded 226.9 differ by 0.2 K, both
     inside the honest band, and every direction pin holds for either.
  6. reactor_bank_transit's transit_s == 0 guard mirrors
     reactor_bank_seconds' own seconds <= 0 early exit (the twin
     discipline): crossed == [] and the ledger unchanged.  Negative
     windows are NOT pinned (the booking seam passes total_s > 0).
"""

from __future__ import annotations

import inspect
import math

import pytest

from vnp_sim.core.si import SIGMA
from vnp_sim.engineering import bus_thermal
from vnp_sim.engineering import cryo  # the night-43/45 home: the drift machine
from vnp_sim.engineering.components import RAD_EMISSIVITY, REAGENTS
from vnp_sim.universe import propulsion  # exists; reactor_bank_transit is lazy
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    REACTOR_FAIL_FRACTION,
    REACTOR_RATED_S,
    reactor_bank_seconds,
    reactor_power_factor,
    reactor_supply_w,
)
from vnp_sim.universe.sim import SimState

# NOTE (RED discipline): the two NEW surface names -- the dead_bus_k keyword
# of cryo.transit_debits_at_flux and propulsion.reactor_bank_transit -- are
# touched ONLY INSIDE the tests (the keyword fails with TypeError on call and
# AssertionError through inspect.signature; the module attribute read fails
# with AttributeError), so this file collects cleanly against the pre-core
# kernel and every pin fails for its own expected reason, never an ImportError
# of this file (the N43/N44/N46 discipline).

SEED = 42  # the battery-default legacy universe (the conftest default)
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
# The death threshold, DERIVED from the propulsion pair (canon 18.1: NOT ONE
# new constant; the round band is the canon's own sanity number).
THR = REACTOR_FAIL_FRACTION * REACTOR_RATED_S  # 473 040 000 s == 15 years
# The deep-cruise mean chord flux of the scenes: the decades a light-year out
# dominate the chord and the MLI member nulls (T_env sinks to the CMB) -- the
# regime where the parasitic bus term is the WHOLE story and the 16.6
# comparison (0.1192 vs 0.1498 W/m2) is clean.
FLUX_DEEP = 0.0
# The dead-bus scene number: the canon's own rounded natural point (16.6/16.7;
# the node's own value 226.685 K is derived and banded in the (a) green
# anchor -- reconciliation 5).
DEAD_BUS_K = 226.9
# The canon 18.6 reference cruise: 30,000 years, derived from the kernel's
# own ten-year RATED resource (no second calendar literal).
CRUISE_30KY_S = 3_000.0 * REACTOR_RATED_S


# ---------------- scene helpers (the honest channels only) -----------------


def _designed(
    sim: SimState,
    ship_id: str,
    kinds: tuple[str, ...],
    *,
    engines: tuple[str, ...] | None = None,
    fuel_frac: float = 3.0,
    shares: tuple[float, ...] = (0.6, 0.4),
    reactor_blocks: int = 0,
):
    """A DESIGNED stack whose tanks declare `kinds` per stage through the
    genome DESIGN channel (the B-5 field the spawn mirrors into
    stage_structs -- the test_cryo_drift.py / test_cryo_route_hours.py
    idiom), every tank filled to its own cap, per-stage stocks synced into
    the pool, the ship-level reactor blocks booked through the genome (the
    N44 extension).  Returns the live ship."""
    n = len(kinds)
    fams = engines or (NTP,) * n
    genome = Genome(
        engine_name=fams[0],
        stages=n,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.0,
        engines=2,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(shares),
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "sol", "sol-earth", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    assert ship.stage_families and ship.stage_structs, (
        "scene guard: the designed genome built a stack"
    )
    ship.state = "ORBITING"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def _uniform(sim: SimState, ship_id: str):
    """A UNIFORM craft (no stage_families): the plain spawn -- the legacy
    NTP cluster, the witness/anchor class (the N43 idiom)."""
    sim.spawn_ship(ship_id, "sol", "sol-earth", is_bot=False)
    ship = sim.ships[ship_id]
    assert not ship.stage_families, "scene guard: the uniform spawn"
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    return ship


def _single_pass(ship, transit_s: float, flux: float, reactor_w: float,
                 bus_k: float):
    """The CURRENT single-pass arithmetic of transit_debits_at_flux, typed
    out verbatim from the kernel (canon 14.8/18.2: the legacy branch IS this
    code) -- the byte-identity oracle every legacy pin leans on."""
    rates, draw_w = cryo.drift_debits_after_zbo(ship, flux, reactor_w, bus_k)
    debits = tuple(
        (j, which, kind, rate * transit_s) for j, which, kind, rate in rates
    )
    return (debits, draw_w * transit_s)


def _hand_cascade(ship, transit_s: float, flux: float, bus_k: float,
                  dead_bus_k: float):
    """THIS file's own reading of canon 18.2 -- the segment walk, written
    straight from the contract text: the deaths set (open interval,
    duplicates collapsed), the alive filter at the segment start, the
    frozen-at-start supply, the bus rule (the caller's while any block
    lives, else the dead one), the per-slot accumulation and the ZBO
    window.  The RATES inside every segment come from the kernel's own
    EXISTING machine (drift_debits_after_zbo) -- the same book the contract
    orders the core to reuse; the WALK is the independent part.
    Returns ({(stage, which, kind): kg}, zbo_w_s)."""
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    ledger = [float(s) for s in getattr(ship, "reactor_s", ())]
    deaths = sorted({THR - s for s in ledger if s < THR})
    deaths = [d for d in deaths if 0.0 < d < float(transit_s)]
    bounds = [0.0] + deaths + [float(transit_s)]
    kg: dict[tuple[int, str, str], float] = {}
    zbo = 0.0
    for k in range(len(bounds) - 1):
        t0, t1 = bounds[k], bounds[k + 1]
        alive = [s for s in ledger if s + t0 < THR]
        supply = sum(
            REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(s + t0)
            for s in alive
        )
        seg_bus = bus_k if alive else dead_bus_k
        rates, draw = cryo.drift_debits_after_zbo(ship, flux, supply, seg_bus)
        zbo += draw * (t1 - t0)
        for j, which, kind, rate in rates:
            key = (j, which, kind)
            kg[key] = kg.get(key, 0.0) + rate * (t1 - t0)
    return kg, zbo


def _assert_cascade(quote, expected_kg: dict, expected_zbo: float) -> None:
    """The cascade comparison: one MERGED tuple per slot (no duplicates),
    the same key set as the hand oracle, per-slot kg and the ZBO window
    equal to the accumulated segment sums (approx -- the core's summation
    order inside a segment list is not frozen, its arithmetic is)."""
    debits, zbo_w_s = quote
    got: dict[tuple[int, str, str], float] = {}
    for j, which, kind, v in debits:
        key = (j, which, kind)
        assert key not in got, f"one merged tuple per slot: {key}"
        got[key] = v
    assert set(got) == set(expected_kg), (sorted(got), sorted(expected_kg))
    for key, want in expected_kg.items():
        assert got[key] == pytest.approx(want, rel=1e-9), key
    assert zbo_w_s == pytest.approx(expected_zbo, rel=1e-9)


def _fresh_block_ship(sim: SimState, ship_id: str, *, fuel_frac: float = 3.0,
                      kinds: tuple[str, ...] = ("LH2", "storable"),
                      blocks: int = 1):
    """The standard cascade scene: a designed LH2 stack with `blocks` FRESH
    ship-level reactor blocks (zeros in the ledger -- the spawn's own
    seeding, checked here so the wear pins below never race a stale book)."""
    ship = _designed(
        sim, ship_id, kinds, fuel_frac=fuel_frac, reactor_blocks=blocks
    )
    assert list(ship.reactor_s) == [0.0] * blocks, (
        "scene guard: fresh blocks start pristine"
    )
    return ship


# ---------------- (a) the legacy byte-path + the green anchors ---------------


def test_a_green_anchor_the_reactor_book_numbers() -> None:
    """(a) GREEN anchor (18.1/18.6): the reactor book's own numbers, from
    the SINGLE propulsion/genome homes every oracle below derives from --
    thr = 473 040 000 s (the 15-year death), the factor 1.0 at zero wear,
    the block's 100 kWe and a fresh one-block designed ship's live supply
    EXACTLY REACTOR_BLOCK_KW*1000 (integer-valued floats sum exactly, the
    3-E note).  Green TODAY; must STAY green byte-for-byte post-core."""
    assert THR == REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    assert round(THR) == 473_040_000  # the canon 18.6 sanity band
    assert reactor_power_factor(0.0) == 1.0
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    assert round(REACTOR_BLOCK_KW * 1000.0) == 100_000.0  # the 18.1 pin
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "A-G1")
    assert reactor_supply_w(ship) == REACTOR_BLOCK_KW * 1000.0 == 100_000.0
    # the supply of a fresh block is the FULL kilowatts: the frozen-at-start
    # supply of segment 0 (canon 18.2) is exactly this number
    assert REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(0.0) == (
        reactor_supply_w(ship)
    )
    # a no-blocks ship reads the honest 0 W (the legacy caller's word)
    sim2 = SimState.create(SEED)
    bare = _designed(sim2, "A-G2", ("LH2", "storable"))
    assert reactor_supply_w(bare) == 0.0


def test_a_green_anchor_the_bus_node_166_numbers() -> None:
    """(a) GREEN anchor (16.6/16.7, via 18.1): the dead-mode numbers -- the
    node's own t_natural (scale- and flux-invariant, ~226.685 K, the canon
    band 226.9 +/- 0.35) and the parasitic shares the dead segment leans
    on: q_par(280) == 0.1498 and q_par(226.9) == 0.1192 W/m2, DERIVED with
    tank_heat_w at the deep-cruise flux where the MLI member nulls.  Green
    TODAY; must STAY green (the dead-segment direction pins read these)."""
    sim = SimState.create(SEED)
    ship = _designed(sim, "A-G3", ("LH2", "storable"))
    node = bus_thermal.bus_node(ship, FLUX_DEEP)
    # the node's own books: the baseline heat over the ladder's own radiator
    # bank -- the same two-sided Stefan-Boltzmann school (16.2)
    t_nat_hand = (
        bus_thermal.bus_baseline_heat_w(ship)
        / (2.0 * RAD_EMISSIVITY * SIGMA * bus_thermal.bus_rad_area_m2(ship))
    ) ** 0.25
    assert node.t_natural_k == pytest.approx(t_nat_hand, rel=1e-6)
    assert abs(node.t_natural_k - 226.9) < 0.35, "the canon 16.7 band"
    # scale invariance: a bigger craft reads the SAME natural point
    sim2 = SimState.create(SEED)
    bigger = _designed(sim2, "A-G4", ("LH2", "storable"), fuel_frac=30.0)
    assert bus_thermal.bus_node(bigger, FLUX_DEEP).t_natural_k == (
        pytest.approx(node.t_natural_k, rel=1e-9)
    )
    # the q_par pins (16.6): per m2 of a deep-space LH2 shell the parasitic
    # share is the whole ingress -- DERIVED, the round bands alongside
    slot = cryo.ship_cryo_slots(ship)[0]
    area = cryo.tank_area_m2(slot[2], REAGENTS["LH2"].density_kg_m3)
    q280 = cryo.tank_heat_w(area, cryo.LH2_TSAT_K, FLUX_DEEP, cryo.T_BUS_K)
    qdead = cryo.tank_heat_w(area, cryo.LH2_TSAT_K, FLUX_DEEP, DEAD_BUS_K)
    assert q280 / area == pytest.approx(
        cryo.Q_PAR_W_M2 * (cryo.T_BUS_K - cryo.LH2_TSAT_K) / cryo.DT_PAR_K,
        rel=1e-12,
    )
    assert round(q280 / area, 4) == 0.1498  # the canon 16.6 band
    assert round(qdead / area, 4) == 0.1192  # the canon 16.6 band
    assert qdead < q280, "the cold bus is the cheaper parasite"


def test_a_signature_extension_in_place() -> None:
    """(a) RED (18.2): the extension IN PLACE -- the frozen parameter list
    [ship, transit_s, mean_flux_w_m2, reactor_w, bus_k, dead_bus_k] with
    dead_bus_k defaulting None (appended LAST: every legacy positional and
    keyword call keeps working).  Pre-core the list has five names
    (AssertionError); post-core the six hold."""
    params = inspect.signature(cryo.transit_debits_at_flux).parameters
    assert list(params) == [
        "ship", "transit_s", "mean_flux_w_m2", "reactor_w", "bus_k",
        "dead_bus_k",
    ]
    assert params["dead_bus_k"].default is None


def test_a_legacy_no_blocks_ship_is_the_single_pass() -> None:
    """(a) RED, sub-case (i) (18.2/18.7): a ship with NO blocks (the empty
    ledger) + live cryo slots -- the cascade is INERT: the quote with
    dead_bus_k set is byte-identical to the CURRENT single pass at the
    caller's (reactor_w, bus_k), for the honest 0 W caller word AND for a
    mismatched one (the legacy branch honors the caller's word exactly).
    Pre-core the keyword does not exist (TypeError); the 5-arg half runs
    and holds today."""
    sim = SimState.create(SEED)
    ship = _designed(sim, "A-N1", ("LH2", "storable"))
    assert reactor_supply_w(ship) == 0.0, "scene guard: no blocks, no watts"
    transit = CRUISE_30KY_S  # far beyond thr: any hypothetical block is long
    # dead -- and the cascade still must not move the no-blocks price
    expected = _single_pass(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K
    )
    assert cryo.transit_debits_at_flux(  # GREEN today: the 5-arg call
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K
    ) == expected
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    ) == expected
    # the mismatched caller word: the legacy branch prices it verbatim
    expected_odd = _single_pass(ship, transit, FLUX_DEEP, 1234.5, cryo.T_BUS_K)
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, 1234.5, cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,
    ) == expected_odd


def test_a_legacy_short_cruise_deaths_empty() -> None:
    """(a) RED, sub-case (ii) (18.2/18.7): blocks aboard but NO death inside
    the window (the cruise shorter than every death time) -- deaths empty,
    the legacy single pass, at the caller's reactor_w/bus_k.  The honest
    caller passes the DEPARTURE supply (reactor_supply_w -- which for fresh
    blocks IS the frozen-at-start supply of a hypothetical segment 0: the
    cascade must not move the price).  Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "A-S1")
    transit = 0.5 * THR  # the fresh block would die at thr: outside
    rw = reactor_supply_w(ship)
    expected = _single_pass(ship, transit, FLUX_DEEP, rw, cryo.T_BUS_K)
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, rw, cryo.T_BUS_K
    ) == expected  # GREEN today
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, rw, cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    ) == expected
    # and the caller's word is the price in the legacy branch (byte-law)
    expected_odd = _single_pass(ship, transit, FLUX_DEEP, 1234.5, cryo.T_BUS_K)
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, 1234.5, cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,
    ) == expected_odd


def test_a_legacy_dead_bus_none_with_real_deaths() -> None:
    """(a) RED, sub-case (iii) (18.2/18.7): dead_bus_k=None is the
    DOCUMENTED DEFAULT -- a scene with REAL deaths inside the window still
    prices the legacy single pass (the opt-in contract: no dead bus, no
    cascade).  The explicit-None call must be byte-identical to the 5-arg
    call AND to the current arithmetic; the zero-length transit guard keeps
    its exact ((), 0.0) return.  Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "A-D1")
    transit = CRUISE_30KY_S  # the fresh block dies at thr: real deaths
    rw = reactor_supply_w(ship)
    expected = _single_pass(ship, transit, FLUX_DEEP, rw, cryo.T_BUS_K)
    q5 = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, rw, cryo.T_BUS_K
    )
    assert q5 == expected  # GREEN today: the today constant-supply price
    q6 = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, rw, cryo.T_BUS_K,
        dead_bus_k=None,  # TypeError pre-core
    )
    assert q6 == q5 == expected
    # the transit_s <= 0 guard keeps the exact zero return under the
    # extension (the segment walk never sees a non-positive window)
    assert cryo.transit_debits_at_flux(
        ship, 0.0, FLUX_DEEP, rw, cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,
    ) == ((), 0.0)


def test_a_legacy_no_cryo_slots() -> None:
    """(a) RED, sub-case (iv) (18.2/18.7): the no-SLOTS legacy scene -- a
    uniform craft (no stage_families, storable tanks) quotes the exact
    empty tuple and zero window under every argument, dead_bus_k included.
    Pre-core the keyword is missing; the 5-arg half holds today."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "A-U1")
    assert cryo.ship_cryo_slots(ship) == (), "scene guard: no slots"
    # the caller's word is irrelevant here (an arbitrary reactor_w scene):
    # the empty slot book exits before any power is priced
    assert cryo.transit_debits_at_flux(
        ship, CRUISE_30KY_S, FLUX_DEEP, 1234.5, cryo.T_BUS_K
    ) == ((), 0.0)  # GREEN today
    assert cryo.transit_debits_at_flux(
        ship, CRUISE_30KY_S, FLUX_DEEP, 1234.5, cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    ) == ((), 0.0)


# ---------------- (b) the deaths set -----------------------------------------


def test_b_fresh_block_dies_at_thr() -> None:
    """(b) RED (18.2/18.7): a FRESH block dies at exactly thr - 0 == thr --
    one death mid-cruise splits [0, 2*thr] into the alive segment at the
    full frozen supply (factor(0) == 1.0, the caller's bus) and the dead
    tail (supply 0, the dead bus).  The quote == the hand cascade; the
    alive segment books NO kg (the 22 kW demand sits far below the 100 kW
    block -- the full intercept) and the dead tail boils passively.
    Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "B-F1")
    transit = 2.0 * THR
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    supply0 = REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(0.0)
    assert round(supply0) == REACTOR_BLOCK_KW * 1000.0  # the frozen supply
    alive_rates, alive_draw = cryo.drift_debits_after_zbo(
        ship, FLUX_DEEP, supply0, cryo.T_BUS_K
    )
    assert alive_rates == (), "scene guard: the alive ZBO fully intercepts"
    expected_kg, expected_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    assert set(expected_kg) == {(0, "primary", "LH2")}
    assert expected_zbo == pytest.approx(alive_draw * THR, rel=1e-9)
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )


def test_b_worn_block_dies_at_thr_minus_wear() -> None:
    """(b) RED (18.2/18.7): a PARTIALLY WORN block (s_i = 0.4*thr) dies at
    thr - s_i == 0.6*thr -- the boundary sits at the wear arithmetic, not
    at thr.  Segment 0 prices the aged supply (factor(0.6*RATED) -> the
    99 kW book), segment 1 is the dead tail; the quote == the hand cascade.
    Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "B-W1")
    ship.reactor_s[0] = 0.4 * THR  # white-box wear (the N44 matrix idiom)
    transit = THR  # the block dies at 0.6*thr, inside the window
    aged_supply = reactor_supply_w(ship)
    assert aged_supply == pytest.approx(
        100_000.0 * reactor_power_factor(0.4 * THR), rel=1e-12
    )
    expected_kg, expected_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    assert set(expected_kg) == {(0, "primary", "LH2")}
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, aged_supply, cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )


def test_b_dead_at_start_never_appears() -> None:
    """(b) RED (18.2/18.7): a DEAD-AT-START block (s_i >= thr) contributes
    NO death time and NO kilowatts.  The scene makes the supply observable:
    the LH2 demand (102 kW at fuel_frac 30) EXCEEDS one block, so segment 0
    prices the left-exhausted draw of the ONE live block (exactly 100 kW
    and a real partial boil); a core that counted the dead block's watts
    would fully intercept and price differently.  Pre-core the keyword is
    missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(
        sim, "B-Z1", fuel_frac=30.0, blocks=2
    )
    ship.reactor_s[0] = THR  # block 0 is dead hardware at departure
    transit = 2.0 * THR
    assert reactor_supply_w(ship) == 100_000.0, (
        "scene guard: only the live block delivers watts"
    )
    expected_kg, expected_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    # the observable: the partial intercept is REAL (demand > one block)
    assert expected_kg[(0, "primary", "LH2")] > 0.0
    assert expected_zbo == pytest.approx(100_000.0 * THR, rel=1e-9), (
        "the draw is left-exhausted at the ONE live block's supply"
    )
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )


def test_b_duplicate_wear_collapses_to_one_death() -> None:
    """(b) RED (18.2/18.7): duplicate ledgers -- two blocks of the SAME
    wear die TOGETHER at ONE death time (the sorted set collapses).  The
    quote is the hand cascade over the single boundary, the merged book
    carries ONE tuple per slot (no double split), and every booked number
    is finite (a degenerate middle segment prices nothing -- reconciliation
    3 polices the RESULT).  Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "B-D1", blocks=2)
    ship.reactor_s[0] = 0.2 * THR
    ship.reactor_s[1] = 0.2 * THR  # the duplicate wear
    transit = THR
    expected_kg, expected_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    assert set(expected_kg) == {(0, "primary", "LH2")}
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )
    debits, zbo_w_s = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,
    )
    assert len(debits) == 1, "one merged tuple per slot"
    assert all(math.isfinite(v) for _j, _w, _k, v in debits)
    assert math.isfinite(zbo_w_s)


def test_b_open_interval_the_boundary_death_prices_no_dead_tail() -> None:
    """(b) RED (18.2/18.7): the OPEN interval (0, transit_s) -- a block
    dying EXACTLY at transit_s prices NO dead tail (the quote is
    byte-identical to the alive single pass: an EMPTY debits tuple, the
    ZBO window drawn the whole way), while a block dying a hair INSIDE the
    window prices the dead tail.  The pair of scenes is the boundary pin.
    Pre-core the keyword is missing."""
    transit = 0.5 * THR
    # scene A: the death lands exactly ON the boundary -> excluded
    sim = SimState.create(SEED)
    at_boundary = _fresh_block_ship(sim, "B-A1")
    at_boundary.reactor_s[0] = THR - transit  # dies exactly at transit_s
    rw_a = reactor_supply_w(at_boundary)  # still alive: 0.5*thr < thr
    expected_a = _single_pass(
        at_boundary, transit, FLUX_DEEP, rw_a, cryo.T_BUS_K
    )
    assert expected_a[0] == (), "scene guard: the alive pass fully intercepts"
    quote_a = cryo.transit_debits_at_flux(
        at_boundary, transit, FLUX_DEEP, rw_a, cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    )
    assert quote_a == expected_a, "the boundary death prices NO dead tail"
    # scene B: the death lands 1000 s INSIDE the window -> the dead tail
    sim_b = SimState.create(SEED)
    inside = _fresh_block_ship(sim_b, "B-B1")
    inside.reactor_s[0] = THR - transit + 1_000.0
    expected_kg, expected_zbo = _hand_cascade(
        inside, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    _assert_cascade(
        cryo.transit_debits_at_flux(
            inside, transit, FLUX_DEEP, reactor_supply_w(inside),
            cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )
    # the boundary direction: the inside-death tail is a REAL dead price
    assert expected_kg[(0, "primary", "LH2")] > 0.0
    assert expected_zbo < expected_a[1], "the tail's ZBO window is shorter"


# ---------------- (c) the two-segment hand oracle ----------------------------


def test_c_reference_scene_two_segment_hand_oracle() -> None:
    """(c) RED (18.2/18.6/18.7): the REFERENCE SCENE -- a fresh one-block
    LH2 ship on the 30,000-year cruise (3_000 x REACTOR_RATED_S): exactly
    TWO segments.  [0, thr): the full frozen supply (REACTOR_BLOCK_KW*1000,
    factor(0) == 1.0) at the caller's bus -- the ZBO fully intercepts
    (rate 0, the draw the canon 18.6 names); [thr, transit): supply 0, the
    dead bus -- the passive tail.  Per-slot kg ==
    rate(alive)*thr + rate(dead)*(transit - thr) with BOTH rates derived
    from the existing drift_debits_after_zbo, and zbo_w_s == draw_0*thr
    (the dead segment draws nothing).  Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "C-R1")
    transit = CRUISE_30KY_S
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    supply0 = REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(0.0)
    alive_rates, alive_draw = cryo.drift_debits_after_zbo(
        ship, FLUX_DEEP, supply0, cryo.T_BUS_K
    )
    dead_rates, dead_draw = cryo.drift_debits_after_zbo(
        ship, FLUX_DEEP, 0.0, DEAD_BUS_K
    )
    assert alive_rates == () and alive_draw > 0.0, (
        "scene guard: ZBO alive intercepts fully, the draw is real"
    )
    assert dead_draw == 0.0, "scene guard: a dead fleet draws nothing"
    assert len(dead_rates) == 1 and dead_rates[0][3] > 0.0, (
        "scene guard: the dead tail boils passively"
    )
    # the hand two-segment oracle: the SAME machine, the contract's walk
    rate_alive = sum(r for _j, _w, _k, r in alive_rates)  # == 0.0
    rate_dead = dead_rates[0][3]
    expected_kg = {
        (0, "primary", "LH2"): rate_alive * THR
        + rate_dead * (transit - THR),
    }
    expected_zbo = alive_draw * THR + dead_draw * (transit - THR)
    assert expected_zbo == pytest.approx(alive_draw * THR, rel=1e-12)
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )


def test_c_the_callers_constant_no_longer_feeds_the_cascade() -> None:
    """(c) RED (18.2, reconciliation 1): in the CASCADE branch the
    caller's reactor_w is DEAD -- supply_k comes from the ledger alone (the
    frozen 18.2 formula; the whole point of the batch is that the
    departure-constant is a lie once a block dies inside the window).  A
    caller passing 0.0 -- or any wrong number -- gets the SAME honest
    cascade the departure-supply caller gets.  (The LEGACY branch keeps
    honoring the caller's word byte-identically -- the (a) pins.)  Pre-core
    the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "C-C1")
    transit = CRUISE_30KY_S
    expected_kg, expected_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    honest = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    )
    _assert_cascade(honest, expected_kg, expected_zbo)
    starved = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, 0.0, cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,
    )
    lying = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, 1.0e9, cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,
    )
    _assert_cascade(starved, expected_kg, expected_zbo)
    _assert_cascade(lying, expected_kg, expected_zbo)


def test_c_the_two_effects_compete_the_closed_form_arbitrates() -> None:
    """(c) RED (18.6, the LH2-specific honesty): the cascade kills the ZBO
    (resurrects the drift) AND cools the bus (cheapens the passive tail) --
    two effects that COMPETE, and the closed form is the arbiter.  Derived
    directions, all from the existing machine: the dead-segment rate at the
    colder bus is CHEAPER per second than a 280 K dead-bus price would be
    (0.1192 vs 0.1498 W/m2 of shell); the today constant-alive lie books
    EXACTLY 0.0 kg over the whole 30,000 years; the honest cascade books
    strictly more than the lie and strictly less than the dishonest
    hot-dead-bus cascade would.  Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "C-E1")
    transit = CRUISE_30KY_S
    # the q_par direction at the SAME zero supply: cold bus < hot bus
    cold = cryo.drift_debits_after_zbo(
        ship, FLUX_DEEP, 0.0, DEAD_BUS_K
    )[0]
    hot = cryo.drift_debits_after_zbo(
        ship, FLUX_DEEP, 0.0, cryo.T_BUS_K
    )[0]
    assert cold and hot and len(cold) == len(hot) == 1
    assert cold[0][3] < hot[0][3], "the cold bus is the cheaper parasite"
    # the closed-form arbitration over the whole cruise
    today_lie = _single_pass(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K
    )
    assert sum(kg for _j, _w, _k, kg in today_lie[0]) == 0.0, (
        "scene guard: the constant-alive price books zero (the today lie)"
    )
    honest_kg, honest_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    hot_dead_kg, _z = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, cryo.T_BUS_K
    )
    key = (0, "primary", "LH2")
    assert 0.0 < honest_kg[key] < hot_dead_kg[key], (
        "the honest price sits between the two dishonest extremes"
    )
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        honest_kg,
        honest_zbo,
    )


# ---------------- (d) the accumulation ---------------------------------------


def test_d_two_slot_accumulation_and_empty_slots() -> None:
    """(d) RED (18.2/18.7): the accumulation -- a TWO-slot ship (two LH2
    stages, fuel_frac 30: the demand exceeds one block so the alive segment
    only PARTIALLY intercepts).  Each slot's kg == the sum of its OWN
    per-segment rate*dt: BOTH segments contribute to BOTH slots (slot 0
    partially intercepted at 280 K, slot 1 fully passive at 280 K; both
    passive at the cold dead bus).  The alive draw is left-exhausted at
    exactly the one-block supply, and a ZERO-STOCK slot appears in NO
    debit of NO segment.  Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(
        sim, "D-1", fuel_frac=30.0, kinds=("LH2", "LH2")
    )
    transit = 2.0 * THR
    slots = cryo.ship_cryo_slots(ship)
    assert [(j, k) for j, k, *_ in slots] == [(0, "LH2"), (1, "LH2")], (
        "scene guard: the two designed slots"
    )
    expected_kg, expected_zbo = _hand_cascade(
        ship, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    assert set(expected_kg) == {
        (0, "primary", "LH2"), (1, "primary", "LH2"),
    }
    # the alive segment really contributes to both slots (partial + zero-W);
    # the one-block supply derives from the single home (no second literal)
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    one_block_w = REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(0.0)
    assert round(one_block_w) == 100_000.0  # the (a) anchor's own band
    alive_rates, alive_draw = cryo.drift_debits_after_zbo(
        ship, FLUX_DEEP, one_block_w, cryo.T_BUS_K
    )
    assert alive_draw == one_block_w, "the draw is left-exhausted (one block)"
    assert len(alive_rates) == 2, "both slots boil in the alive segment"
    _assert_cascade(
        cryo.transit_debits_at_flux(
            ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )
    # the empty-slot guard: a zero-stock slot appears in NO debit
    sim2 = SimState.create(SEED)
    twin = _fresh_block_ship(
        sim2, "D-2", fuel_frac=30.0, kinds=("LH2", "LH2")
    )
    twin.stage_structs[1].propellant_kg = 0.0  # the white-box stock idiom
    empty_kg, empty_zbo = _hand_cascade(
        twin, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    assert set(empty_kg) == {(0, "primary", "LH2")}, (
        "the empty slot never appears -- in NO segment"
    )
    _assert_cascade(
        cryo.transit_debits_at_flux(
            twin, transit, FLUX_DEEP, reactor_supply_w(twin), cryo.T_BUS_K,
            dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        empty_kg,
        empty_zbo,
    )


# ---------------- (e) purity ---------------------------------------------------


def test_e_pure_repeat_identical_and_ledger_read_only() -> None:
    """(e) RED (18.2, I-3/I-5): the quote is a CLOSED FORM -- the same call
    twice returns the IDENTICAL tuple (exact ==, interleaving another
    ship's quote never drifts the first), and the quote mutates NOTHING:
    the block ledger and the stage stocks read the same values after the
    quotes (the price is not the debit -- the booking seam owns the books).
    Pre-core the keyword is missing."""
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "E-1")
    transit = CRUISE_30KY_S
    ledger_before = list(ship.reactor_s)
    stocks_before = [st.propellant_kg for st in ship.stage_structs]
    first = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    )
    # interleave another ship's cascade quote, then repeat the first
    sim2 = SimState.create(SEED)
    other = _fresh_block_ship(sim2, "E-2", blocks=2)
    cryo.transit_debits_at_flux(
        other, 2.0 * THR, FLUX_DEEP, reactor_supply_w(other), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,
    )
    second = cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,
    )
    assert second == first, "the repeat call is bit-identical"
    assert list(ship.reactor_s) == ledger_before, "the ledger is read-only"
    assert [st.propellant_kg for st in ship.stage_structs] == stocks_before, (
        "the quote debits no stock"
    )


# ---------------- (f) reactor_bank_transit -------------------------------------


def test_f_exact_death_capping_no_overshoot() -> None:
    """(f) RED (18.3/18.7): the EXACT death cap -- a fresh block banking a
    cruise beyond thr lands at EXACTLY thr (no overshoot: the entry is
    within a second of the threshold, never thr + anything), with the
    honest crossed == [0]; a cruise SHORTER than the remaining life banks
    the plain window (identical to the burn book -- no death, no cap); and
    the zero-window guard keeps the twin's early exit (crossed == [], the
    ledger unchanged).  Pre-core the name does not exist (AttributeError)."""
    bank = propulsion.reactor_bank_transit  # AttributeError pre-core
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "F-A1")
    crossed = bank(ship, 2.0 * THR)
    assert list(ship.reactor_s) == [pytest.approx(THR)]
    assert ship.reactor_s[0] < THR + 1.0, "no overshoot past exact death"
    assert crossed == [0]
    # a cruise shorter than the remaining life: the plain window banks
    sim2 = SimState.create(SEED)
    short = _fresh_block_ship(sim2, "F-A2")
    assert bank(short, 0.5 * THR) == []
    assert list(short.reactor_s) == [pytest.approx(0.5 * THR)]
    # the zero window: the twin's own early exit (reconciliation 6)
    assert bank(short, 0.0) == []
    assert list(short.reactor_s) == [pytest.approx(0.5 * THR)]


def test_f_worn_block_partial_and_crossing() -> None:
    """(f) RED (18.3/18.7): the worn block -- s_i = 0.4*thr: a transit of
    0.5*thr banks min(0.5*thr, thr - 0.4*thr) == 0.5*thr (the entry
    0.9*thr, NO crossing); a transit of 0.7*thr banks exactly the remaining
    life 0.6*thr (the entry == thr EXACTLY, crossed == [0]).  Pre-core the
    name does not exist."""
    bank = propulsion.reactor_bank_transit  # AttributeError pre-core
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "F-W1")
    ship.reactor_s[0] = 0.4 * THR
    assert bank(ship, 0.5 * THR) == []
    assert list(ship.reactor_s) == [pytest.approx(0.9 * THR)]
    sim2 = SimState.create(SEED)
    twin = _fresh_block_ship(sim2, "F-W2")
    twin.reactor_s[0] = 0.4 * THR
    assert bank(twin, 0.7 * THR) == [0]
    assert list(twin.reactor_s) == [pytest.approx(THR)]
    assert twin.reactor_s[0] < THR + 1.0, "capped at exact death"


def test_f_dead_at_start_zero_and_two_blocks_sorted() -> None:
    """(f) RED (18.3/18.7): dead-at-start entries bank 0 (the entry stays
    past the threshold, never in the crossed list); TWO blocks of different
    wear both cap at thr with the crossed indices SORTED (the per-block
    book); same-wear duplicates do NOT collapse here -- the crossed list is
    per block (reconciliation 3).  Pre-core the name does not exist."""
    bank = propulsion.reactor_bank_transit  # AttributeError pre-core
    sim = SimState.create(SEED)
    ship = _fresh_block_ship(sim, "F-Z1", blocks=2)
    ship.reactor_s[0] = THR  # dead at departure
    ship.reactor_s[1] = 0.0
    assert bank(ship, 0.5 * THR) == []
    assert list(ship.reactor_s) == [pytest.approx(THR), pytest.approx(0.5 * THR)]
    # two live blocks of different wear: both cap, crossed sorted
    sim2 = SimState.create(SEED)
    two = _fresh_block_ship(sim2, "F-T1", blocks=2)
    two.reactor_s[0] = 0.4 * THR
    assert bank(two, 2.0 * THR) == [0, 1]
    assert list(two.reactor_s) == [pytest.approx(THR), pytest.approx(THR)]
    # same-wear duplicates: the crossed book is PER BLOCK
    sim3 = SimState.create(SEED)
    same = _fresh_block_ship(sim3, "F-T2", blocks=2)
    same.reactor_s[0] = 0.2 * THR
    same.reactor_s[1] = 0.2 * THR
    assert bank(same, 2.0 * THR) == [0, 1]


def test_f_cruise_caps_where_the_burn_overshoots() -> None:
    """(f) RED (18.3, the documented twin): reactor_bank_seconds banks the
    REAL seconds of a burn with a possible OVERSHOOT past the threshold (a
    block contributed its kilowatts through the whole burn -- the entry
    lands past thr, the existing function's own semantics, green today);
    reactor_bank_transit banks UP TO THE EXACT DEATH (the cruise semantics:
    a block that dies mid-cruise does not work posthumously -- the entry
    lands exactly ON thr).  Same scene, two honest books, both crossed
    lists equal.  Pre-core the new name does not exist."""
    bank = propulsion.reactor_bank_transit  # AttributeError pre-core
    # the burn twin (the existing book -- green today): the overshoot
    sim = SimState.create(SEED)
    burn = _fresh_block_ship(sim, "F-C1")
    burn.reactor_s[0] = 0.4 * THR
    assert reactor_bank_seconds(burn, 0.7 * THR) == [0]
    assert list(burn.reactor_s) == [pytest.approx(1.1 * THR)], (
        "the burn banks the real seconds: the block worked past its death"
    )
    # the cruise twin (the new book): the exact cap
    sim2 = SimState.create(SEED)
    cruise = _fresh_block_ship(sim2, "F-C2")
    cruise.reactor_s[0] = 0.4 * THR
    assert bank(cruise, 0.7 * THR) == [0]
    assert list(cruise.reactor_s) == [pytest.approx(THR)], (
        "the cruise banks up to the exact death: no posthumous work"
    )
    # and the fresh-block long burn vs long cruise, the same contrast
    sim3 = SimState.create(SEED)
    burn2 = _fresh_block_ship(sim3, "F-C3")
    assert reactor_bank_seconds(burn2, 2.0 * THR) == [0]
    assert list(burn2.reactor_s) == [pytest.approx(2.0 * THR)]
    sim4 = SimState.create(SEED)
    cruise2 = _fresh_block_ship(sim4, "F-C4")
    assert bank(cruise2, 2.0 * THR) == [0]
    assert list(cruise2.reactor_s) == [pytest.approx(THR)]


# ---------------- (g) 3-R: the absent ledger -----------------------------------


def test_g_three_r_absent_ledger_is_the_legacy_path() -> None:
    """(g) RED (18.7, reconciliation 4): the 3-R resume -- a ship whose
    reactor_s attribute IS ABSENT (the delattr pickle; the dataclass field
    has no class attribute, so the instance reads honest absence) raises NO
    AttributeError: a NO-BLOCKS genome reads the empty ledger, invents
    NOTHING (the attribute is still absent after the quote -- the
    normalizer's blocks<=0 early return) and prices the legacy single pass
    even with dead_bus_k set; a BLOCKS ship without the attribute is
    TOLERATED by the normalizer (fresh zeros, no invented age) and prices
    the SAME cascade as its explicit-zeros twin.  Pre-core the keyword is
    missing; post-core no AttributeError anywhere in the letter."""
    sim = SimState.create(SEED)
    ship = _designed(sim, "G-1", ("LH2", "storable"))  # no blocks
    assert ship.genome.reactor_blocks == 0, "scene guard: a no-blocks genome"
    delattr(ship, "reactor_s")
    assert not hasattr(ship, "reactor_s"), "scene guard: the absent ledger"
    transit = CRUISE_30KY_S
    expected = _single_pass(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K
    )
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K
    ) == expected  # GREEN today: the 5-arg call never reads the ledger
    assert cryo.transit_debits_at_flux(
        ship, transit, FLUX_DEEP, reactor_supply_w(ship), cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
    ) == expected
    assert not hasattr(ship, "reactor_s"), (
        "the no-blocks normalizer invents no attribute"
    )
    # the uniform legacy craft: the absent ledger, the empty slot book
    sim_u = SimState.create(SEED)
    uniform = _uniform(sim_u, "G-U1")
    delattr(uniform, "reactor_s")
    assert cryo.transit_debits_at_flux(
        uniform, transit, FLUX_DEEP, 0.0, cryo.T_BUS_K,
        dead_bus_k=DEAD_BUS_K,
    ) == ((), 0.0)
    # the BLOCKS ship without the attribute: the normalizer's zeros resume
    sim_b = SimState.create(SEED)
    absent = _fresh_block_ship(sim_b, "G-B1")
    delattr(absent, "reactor_s")
    sim_c = SimState.create(SEED)
    zeros = _fresh_block_ship(sim_c, "G-B2")  # the explicit-zeros twin
    expected_kg, expected_zbo = _hand_cascade(
        zeros, transit, FLUX_DEEP, cryo.T_BUS_K, DEAD_BUS_K
    )
    _assert_cascade(
        cryo.transit_debits_at_flux(
            absent, transit, FLUX_DEEP, reactor_supply_w(absent),
            cryo.T_BUS_K, dead_bus_k=DEAD_BUS_K,  # TypeError pre-core
        ),
        expected_kg,
        expected_zbo,
    )
    assert hasattr(absent, "reactor_s") and list(absent.reactor_s) == [0.0], (
        "the normalizer's documented zeros resume (no invented age)"
    )
