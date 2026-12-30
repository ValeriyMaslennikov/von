"""GEO-12 (TZ-PLANETARY-GEOLOGY PART XX section 62.7): the tailings pins.

The heap keeps its composition; re-processing is its OWN process; after the
first pass the useful components have NOT vanished. Pinned from every side:

- the TZ 62.6 chemical balance closes EXACTLY (1e-9) on every creating pass:
  residual + water + gangue + produced + vents == the drawn feed, and the
  heap's own composition closes: residual + water + gangue == tailings;
- a rich TYPED batch leaves a REAL residual (the first pass did not take
  everything): a magnetitite-parcel draw keeps the Steel the want-limited
  smelt did not produce, and spares every OTHER material (one pass, one
  target -- the refinery rule);
- the vents leave through the GANGUE (chalcopyrite's SO2 is the feed's S
  mass; the gas's oxygen is a reagent input, never invented feed mass);
- a LEGACY untyped batch degrades honestly: typed=False, an EMPTY residual
  (a body-wide fallback mean is not a parcel fact), the CRUST_FRACTION
  arithmetic leaving exactly 0 at the cap -- the re-process gain is 0-able;
- the plan refuses a lean heap (< MIN_REGRADE_WT), a small heap (< the
  campaign floor) and an unroutable target;
- the second pass is STRICTLY worse than the first: its recovery share sits
  below the GEO-3 route table's own first-pass shares (pinned ratio vs the
  REAL magnetite recovery), and its energy per kg sits above the primary
  smelt band by the pinned REGRIND_ENERGY_MULT multiplier;
- apply_reprocess leaves a LEANER second heap with a POSITIVE residual
  (never zero -- the TZ forbids "everything vanished"), whose own balance
  closes exactly, and whose residuals-of-residuals still plan a third pass;
- the guards raise: over-drawn facts, NaN, a stale/forged plan, a campaign
  that would vanish the heap; JSON round-trips; everything is deterministic.
"""

from __future__ import annotations

import dataclasses
import json
import math

import pytest

from vnp_sim.engineering import tailings as tl
from vnp_sim.engineering.production import (
    CRUST_FRACTION,
    SMELT_E_J_PER_KG,
    SMELT_SLAG_FRACTION,
)
from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG
from vnp_sim.engineering.refinery import ELEMENT_MATERIAL
from vnp_sim.world import mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.ore_deposits import realized_contained

# ---------------- Fixtures: the REAL GEO-3/GEO-6 facts, never hand-cooked ----

FEED_KG = 10_000.0
ORE_SHARE = 0.60  # the fixture deposit's ore share (tests/test_refinery style)


def _mag_drawn(feed_kg: float = FEED_KG) -> dict[str, float]:
    """A magnetitite parcel's realized content (the REAL route table)."""
    return realized_contained((("magnetite", 1.0),), ORE_SHARE, feed_kg)


def _mixed_drawn(feed_kg: float = FEED_KG) -> dict[str, float]:
    """A magnetite+anorthite parcel: two routable materials in one heap."""
    return realized_contained(
        (("magnetite", 0.7), ("anorthite", 0.3)), ORE_SHARE, feed_kg
    )


def _mag_book(
    produced_kg: float = 2000.0,
    feed_kg: float = FEED_KG,
    heap_id: str = "h-mag",
    tick: int = 1234,
) -> tl.TailingsBook:
    """A want-limited first pass over a rich magnetitite parcel: the smelt
    cap did NOT take everything, so the heap keeps a real Steel residual."""
    drawn = _mag_drawn(feed_kg)
    frac = drawn["Steel-304"] / feed_kg
    return tl.book_from_smelt(
        feed_kg, produced_kg, drawn, frac, 0.0, heap_id, tick,
        material="Steel-304",
    )


def _cu_book() -> tl.TailingsBook:
    """A chalcopyrite smelt with the roast's SO2 vent (the feed's S mass --
    the gas's oxygen is a reagent input, never feed mass; TZ 62.6)."""
    drawn = realized_contained((("chalcopyrite", 1.0),), ORE_SHARE, FEED_KG)
    s_frac = dict(mineralogy.phase_element_fractions("chalcopyrite"))["S"]
    vents = FEED_KG * ORE_SHARE * s_frac
    return tl.book_from_smelt(
        FEED_KG, 800.0, drawn, drawn["Copper-C110"] / FEED_KG, vents,
        "h-cu", 99, material="Copper-C110",
    )


def _balance_parts(book: tl.TailingsBook) -> tuple[float, ...]:
    """The heap's residual/water/gangue/produced/vents row (for the pins)."""
    return (
        sum(book.residual_content.values()),
        book.residual_water_kg,
        book.gangue_kg,
        book.first_pass_yield_kg,
        book.implied_vents_kg,
    )


# ---------------- The first pass: books + the TZ 62.6 balance ----------------


def test_first_pass_balance_closes_exactly() -> None:
    book = _mag_book()
    residual, water, gangue, produced, vents = _balance_parts(book)
    # the TZ 62.6 chemical balance, exact to 1e-9 (residual+gangue+produced+vents)
    assert abs(residual + water + gangue + produced + vents - FEED_KG) <= tl.BALANCE_EPS
    # the heap's own composition closes
    assert abs(residual + water + gangue - book.tailings_kg) <= tl.BALANCE_EPS
    assert book.typed is True
    assert book.source_batch_kg == FEED_KG
    assert book.first_pass_yield_kg == 2000.0
    assert book.created_tick == 1234
    assert book.grade_residual_wt == pytest.approx(residual / book.tailings_kg)
    # no vents in this draw: the heap is exactly what the pass returned
    assert book.tailings_kg == pytest.approx(FEED_KG - 2000.0)
    # the product attribution is identical when the smelt target is inferred
    # (the seam passes it explicitly; the inference is deterministic anyway)
    drawn = _mag_drawn()
    inferred = tl.book_from_smelt(
        FEED_KG, 2000.0, drawn, drawn["Steel-304"] / FEED_KG, 0.0, "h-mag", 1234
    )
    assert inferred == book


def test_rich_typed_batch_leaves_a_real_residual() -> None:
    drawn = _mag_drawn()
    book = _mag_book(produced_kg=2000.0)
    # the first pass did NOT take everything: the want-limited smelt left the
    # Steel its cap did not produce (TZ 62.7: no automatic vanishing)
    assert book.residual_content["Steel-304"] > 0.0
    assert book.residual_content["Steel-304"] == pytest.approx(
        drawn["Steel-304"] - 2000.0, abs=1e-9
    )
    assert book.grade_residual_wt > tl.MIN_REGRADE_WT
    # the drawn content itself was priced at the REAL route share (0.90 for
    # magnetite): the heap is a first-pass artifact, never a re-draw
    assert drawn["Steel-304"] == pytest.approx(
        FEED_KG
        * ORE_SHARE
        * dict(mineralogy.phase_element_fractions("magnetite"))["Fe"]
        * od.route_recovery("magnetite")
    )


def test_one_target_smelt_spares_the_other_materials() -> None:
    drawn = _mixed_drawn()
    book = tl.book_from_smelt(
        FEED_KG, 500.0, drawn, drawn["Steel-304"] / FEED_KG, 0.0, "h-mix", 8,
        material="Steel-304",
    )
    # the Steel smelt bit ONLY the Steel row; the Al rode the furnace intact
    assert book.residual_content["Al-6061-T6"] == pytest.approx(
        drawn["Al-6061-T6"], abs=1e-9
    )
    assert book.residual_content["Steel-304"] == pytest.approx(
        drawn["Steel-304"] - 500.0, abs=1e-9
    )
    # and the second pass spares it too: only the fused share bites it
    plan = tl.reprocess_plan(book)
    assert plan is not None
    assert plan.target_material == "Steel-304"  # the dominant routable residual
    outcome = tl.apply_reprocess(book, plan)
    new = outcome.tailings
    assert new.residual_content["Al-6061-T6"] == pytest.approx(
        drawn["Al-6061-T6"] * (1.0 - SMELT_SLAG_FRACTION), rel=1e-9
    )


def test_gas_vents_leave_through_the_gangue() -> None:
    drawn = realized_contained((("chalcopyrite", 1.0),), ORE_SHARE, FEED_KG)
    s_frac = dict(mineralogy.phase_element_fractions("chalcopyrite"))["S"]
    vents = FEED_KG * ORE_SHARE * s_frac
    book = _cu_book()
    residual, water, gangue, produced, got_vents = _balance_parts(book)
    assert got_vents == pytest.approx(vents, abs=1e-9)
    # the balance closes exactly WITH the vent term
    assert abs(residual + water + gangue + produced + vents - FEED_KG) <= tl.BALANCE_EPS
    # the vents came out of the GANGUE: the venting carrier's routable content
    # (Cu) stays booked; its S share was never product
    assert book.residual_content["Copper-C110"] == pytest.approx(
        drawn["Copper-C110"] - 800.0, abs=1e-9
    )
    assert book.gangue_kg == pytest.approx(
        FEED_KG - sum(drawn.values()) - vents, abs=1e-9
    )
    assert book.tailings_kg == pytest.approx(FEED_KG - 800.0 - vents, abs=1e-9)


def test_residual_water_rides_the_balance() -> None:
    drawn = _mag_drawn()
    book = tl.book_from_smelt(
        FEED_KG, 2000.0, drawn, drawn["Steel-304"] / FEED_KG, 0.0, "h2o", 7,
        material="Steel-304", residual_water_kg=120.0,
    )
    residual, water, gangue, produced, vents = _balance_parts(book)
    assert water == 120.0
    assert abs(residual + water + gangue + produced + vents - FEED_KG) <= tl.BALANCE_EPS
    assert abs(residual + water + gangue - book.tailings_kg) <= tl.BALANCE_EPS


def test_legacy_untyped_batch_degrades_honestly() -> None:
    frac = CRUST_FRACTION["Steel-304"]  # the REAL fallback share (0.12)
    produced_cap = FEED_KG * frac  # a legacy smelt that ran to its cap
    book = tl.book_from_smelt(
        FEED_KG, produced_cap, {}, frac, 0.0, "h-legacy", 5
    )
    # the legacy path kept NO composition: the book claims NOTHING
    assert book.typed is False
    assert book.residual_content == {}
    assert book.grade_residual_wt == 0.0
    # the fallback-share arithmetic itself leaves exactly 0 at the cap --
    # the honest 0-able re-process gain on a legacy heap
    assert tl.legacy_residual_estimate(FEED_KG, produced_cap, frac) == 0.0
    # want-limited legacy: the mean arithmetic leaves an estimate, but a
    # body-wide mean is not a parcel fact -- the residual stays honestly
    # empty and the plan refuses the heap
    book2 = tl.book_from_smelt(FEED_KG, 500.0, {}, frac, 0.0, "h-legacy2", 5)
    assert tl.legacy_residual_estimate(FEED_KG, 500.0, frac) > 0.0
    assert book2.residual_content == {}
    assert book2.typed is False
    assert tl.reprocess_plan(book2) is None
    # the whole non-product mass is honestly gangue
    assert book2.gangue_kg == pytest.approx(FEED_KG - 500.0, abs=1e-9)
    assert book2.tailings_kg == pytest.approx(FEED_KG - 500.0, abs=1e-9)


# ---------------- The plan gate: what refuses --------------------------------


def test_plan_refuses_a_lean_heap() -> None:
    book = tl.book_from_smelt(
        FEED_KG, 10.0, {"Steel-304": 20.0}, 20.0 / FEED_KG, 0.0, "h-lean", 1,
        material="Steel-304",
    )
    assert book.tailings_kg >= tl.MIN_REPROCESS_BATCH_KG
    assert 0.0 < book.grade_residual_wt < tl.MIN_REGRADE_WT
    assert tl.reprocess_plan(book) is None


def test_plan_refuses_a_small_heap() -> None:
    book = tl.book_from_smelt(
        500.0, 0.0, {"Steel-304": 150.0}, 0.3, 0.0, "h-small", 1,
        material="Steel-304",
    )
    assert book.tailings_kg == 500.0 < tl.MIN_REPROCESS_BATCH_KG
    assert book.grade_residual_wt >= tl.MIN_REGRADE_WT
    assert tl.reprocess_plan(book) is None


def test_plan_refuses_an_unroutable_target() -> None:
    book = tl.book_from_smelt(
        1000.0, 0.0, {"Glass-borosilicate": 300.0}, 0.3, 0.0, "h-glass", 1,
        material="Glass-borosilicate",
    )
    assert book.tailings_kg == tl.MIN_REPROCESS_BATCH_KG
    assert book.grade_residual_wt == pytest.approx(0.3)
    assert "Glass-borosilicate" not in set(ELEMENT_MATERIAL.values())
    assert tl.reprocess_plan(book) is None


# ---------------- The plan's own process: yield, energy, time, wear ----------


def test_plan_yield_pinned_below_the_first_pass_share() -> None:
    drawn = _mag_drawn()
    book = _mag_book(produced_kg=2000.0)
    plan = tl.reprocess_plan(book)
    assert plan is not None
    assert plan.heap_id == book.heap_id
    assert plan.target_material == "Steel-304"
    assert plan.grade_residual_wt == book.grade_residual_wt
    assert plan.residual_kg == pytest.approx(
        drawn["Steel-304"] - 2000.0, abs=1e-9
    )
    # the second-pass recovery is a share OF THE RESIDUAL...
    assert plan.yield_kg == pytest.approx(
        plan.residual_kg * tl.RECOVERY_SECOND_PASS["Steel-304"], rel=1e-12
    )
    # ...STRICTLY below the first-pass route share (the pinned ratio: the
    # re-mill is finer but the easy grains are gone)
    first_share = od.route_recovery("magnetite")
    assert tl.RECOVERY_SECOND_PASS["Steel-304"] < first_share
    assert tl.RECOVERY_SECOND_PASS["Steel-304"] / first_share < 1.0
    # an explicit target hint plans the identical campaign
    assert tl.reprocess_plan(book, material="Steel-304") == plan


def test_second_pass_table_below_the_route_table_for_every_material() -> None:
    first_min: dict[str, float] = {}
    for pid in od.PHASE_TARGETS:
        mat = od.route_material(pid)
        if mat is not None:
            first_min[mat] = min(first_min.get(mat, 1.0), od.route_recovery(pid))
    # one table per routable material -- no universal coefficient anywhere
    assert set(tl.RECOVERY_SECOND_PASS) == set(ELEMENT_MATERIAL.values())
    assert set(first_min) == set(ELEMENT_MATERIAL.values())
    for mat, second in tl.RECOVERY_SECOND_PASS.items():
        assert 0.0 < second < first_min[mat]


def test_plan_energy_time_wear_and_new_heap_pinned() -> None:
    book = _mag_book(produced_kg=2000.0)
    plan = tl.reprocess_plan(book)
    assert plan is not None
    primary_kj_per_kg = SMELT_E_J_PER_KG["Steel-304"] / 1000.0
    expected_kj = (
        SMELT_E_J_PER_KG["Steel-304"]
        * tl.REGRIND_ENERGY_MULT
        * plan.yield_kg
        / 1000.0
    )
    # energy: the primary band x the documented multiplier, total kJ
    assert plan.energy_kj == pytest.approx(expected_kj, rel=1e-12)
    per_kg = plan.energy_kj / plan.yield_kg
    # per kg STRICTLY above the primary smelt -- the pinned multiplier
    assert per_kg > primary_kj_per_kg
    assert per_kg / primary_kj_per_kg == pytest.approx(
        tl.REGRIND_ENERGY_MULT, rel=1e-12
    )
    # time: the mobile regrind line's documented throughput
    assert plan.time_min == pytest.approx(
        book.tailings_kg / tl.REPROCESS_RATE_KG_PER_MIN
    )
    # wear: the production ledger's own per-kg figure over the drawn heap
    assert plan.wear == pytest.approx(
        SMELTER_WEAR_PER_KG * book.tailings_kg, rel=1e-12
    )
    # the new heap: leaner, never zero, the same fused-loss ledger as the
    # primary smelt
    fused = book.tailings_kg * SMELT_SLAG_FRACTION
    assert plan.new_tailings_kg == pytest.approx(
        book.tailings_kg - plan.yield_kg - fused, abs=1e-9
    )
    assert plan.new_tailings_kg > 0.0
    assert plan.new_tailings_kg < book.tailings_kg
    summary = plan.summary()
    assert "Steel-304" in summary and "h-mag" in summary and "reprocess" in summary


# ---------------- The executor: the leaner second heap ----------------------


def test_apply_leaves_a_leaner_heap_with_a_positive_residual() -> None:
    book = _mag_book(produced_kg=2000.0)
    plan = tl.reprocess_plan(book)
    assert plan is not None
    outcome = tl.apply_reprocess(book, plan)
    new = outcome.tailings
    # the campaign delivered exactly what the plan promised
    assert outcome.produced_kg == plan.yield_kg
    assert outcome.energy_kj == plan.energy_kj
    assert outcome.wear == plan.wear
    assert outcome.time_min == plan.time_min
    assert outcome.fused_kg == pytest.approx(
        book.tailings_kg * SMELT_SLAG_FRACTION, abs=1e-9
    )
    assert abs(new.tailings_kg - plan.new_tailings_kg) <= tl.BALANCE_EPS
    # LEANER: strictly less mass AND strictly lower grade
    assert new.tailings_kg < book.tailings_kg
    assert new.grade_residual_wt < book.grade_residual_wt
    # never zero: the second heap keeps a positive residual of the target
    assert new.residual_content["Steel-304"] > 0.0
    assert new.tailings_kg > 0.0
    assert new.heap_id == book.heap_id + tl.REPROCESSED_HEAP_SUFFIX
    assert new.source_batch_kg == book.tailings_kg
    assert new.first_pass_yield_kg == plan.yield_kg
    assert new.typed == book.typed
    # the fused share bit the residual the same smelt_books way, then the
    # yield left: the residual OF THE RESIDUAL
    decayed = book.residual_content["Steel-304"] * (1.0 - SMELT_SLAG_FRACTION)
    assert new.residual_content["Steel-304"] == pytest.approx(
        decayed - plan.yield_kg, rel=1e-9
    )


def test_apply_second_pass_balance_closes_exactly() -> None:
    book = _mag_book(produced_kg=2000.0)
    plan = tl.reprocess_plan(book)
    assert plan is not None
    outcome = tl.apply_reprocess(book, plan)
    new = outcome.tailings
    residual, water, gangue = (
        sum(new.residual_content.values()),
        new.residual_water_kg,
        new.gangue_kg,
    )
    # the heap's own composition closes
    assert abs(residual + water + gangue - new.tailings_kg) <= tl.BALANCE_EPS
    # and the TZ 62.6 balance of the SECOND pass closes: produced + fused +
    # the new heap == the drawn heap (no invented streams, no vanished mass)
    assert (
        abs(
            residual + water + gangue + outcome.produced_kg + outcome.fused_kg
            - book.tailings_kg
        )
        <= tl.BALANCE_EPS
    )
    # the residuals of residuals still carry real value: a third campaign plans
    plan2 = tl.reprocess_plan(new)
    assert plan2 is not None
    assert plan2.target_material == "Steel-304"
    assert plan2.yield_kg < plan.yield_kg  # honestly shrinking returns


# ---------------- The guards: ValueError on violated facts ------------------


def test_book_from_smelt_refuses_violated_facts() -> None:
    with pytest.raises(ValueError):  # drawn content above the drawn feed
        tl.book_from_smelt(
            1000.0, 0.0, {"Steel-304": 1500.0}, 0.5, 0.0, "bad", 1
        )
    with pytest.raises(ValueError):  # content+product+vents over-draw the feed
        tl.book_from_smelt(
            1000.0, 0.0, {"Steel-304": 700.0}, 0.7, 400.0, "bad", 1
        )
    with pytest.raises(ValueError):  # NaN feed
        tl.book_from_smelt(math.nan, 0.0, {}, 0.12, 0.0, "bad", 1)
    with pytest.raises(ValueError):  # negative vents
        tl.book_from_smelt(1000.0, 0.0, {}, 0.12, -1.0, "bad", 1)
    with pytest.raises(ValueError):  # frac_eff out of range
        tl.book_from_smelt(1000.0, 0.0, {}, 0.0, 0.0, "bad", 1)
    with pytest.raises(ValueError):  # a smelt of nothing has no heap
        tl.book_from_smelt(0.0, 0.0, {}, 0.12, 0.0, "bad", 1)


def test_apply_refuses_stale_or_forged_plans() -> None:
    book = _mag_book(produced_kg=2000.0)
    plan = tl.reprocess_plan(book)
    assert plan is not None
    with pytest.raises(ValueError):  # a plan from another heap
        tl.apply_reprocess(book, dataclasses.replace(plan, heap_id="other"))
    with pytest.raises(ValueError):  # a forged yield above the heap's facts
        tl.apply_reprocess(
            book,
            dataclasses.replace(
                plan, yield_kg=book.residual_content["Steel-304"] * 5.0
            ),
        )
    with pytest.raises(ValueError):  # a campaign that would vanish the residual
        tl.apply_reprocess(
            book,
            dataclasses.replace(
                plan,
                yield_kg=book.residual_content["Steel-304"]
                * (1.0 - SMELT_SLAG_FRACTION),
            ),
        )
    with pytest.raises(ValueError):  # a stale projected heap
        tl.apply_reprocess(
            book, dataclasses.replace(plan, new_tailings_kg=plan.new_tailings_kg + 1.0)
        )


# ---------------- JSON round-trip + determinism -----------------------------


def test_json_round_trip_and_tamper_refusal() -> None:
    book = _cu_book()  # the vented, waterless, two-sided case round-trips
    blob = json.dumps(book.to_dict(), sort_keys=True)
    again = tl.TailingsBook.from_dict(json.loads(blob))
    assert again == book
    assert again.to_dict() == book.to_dict()
    # a reloaded heap still plans and executes
    plan = tl.reprocess_plan(again)
    assert plan is not None
    tl.apply_reprocess(again, plan)
    # the plan and the outcome are payload-safe too
    assert json.dumps(plan.to_dict(), sort_keys=True)
    assert json.dumps(tl.apply_reprocess(again, plan).to_dict(), sort_keys=True)
    # tampered numbers never re-enter the sim
    tampered = book.to_dict()
    tampered["gangue_kg"] += 1.0
    with pytest.raises(ValueError):
        tl.TailingsBook.from_dict(tampered)


def test_determinism() -> None:
    b1 = _mag_book()
    b2 = _mag_book()
    assert b1 == b2
    p1 = tl.reprocess_plan(b1)
    p2 = tl.reprocess_plan(b2)
    assert p1 is not None and p2 is not None
    assert p1 == p2
    assert p1.summary() == p2.summary()
    o1 = tl.apply_reprocess(b1, p1)
    o2 = tl.apply_reprocess(b2, p2)
    assert o1 == o2
