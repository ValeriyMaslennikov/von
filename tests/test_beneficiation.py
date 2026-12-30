"""GEO-12 slice 2 (TZ-PLANETARY-GEOLOGY PART XX sections 62.4/62.7/62.9/62.10):
the beneficiation circuit + the boron flux + the water classes, pinned.

The TZ's completion criterion (62.4 / 65.6): the probe runs a REAL
physical-separation circuit between mining and the smelt -- the route chosen
by the CARRIERS' own physics, NEVER one universal recovery coefficient for
all deposits. Pinned from every side:

- the METHOD APPLICABILITY TABLES are engineering knowledge: magnetite
  pulls magnetically; the silicates refuse the drum honestly (a named
  refusal, zero share, never an exception); ilmenite runs the DRY
  electrostatic route (the mineral-sands precedent) AND the high-field
  magnetic route at its weaker share and the higher field energy; chromite
  runs gravity; the sulfide flotation carries ONLY the collectorless
  rougher shares with the reagent limitation published (VON has no
  reagent production -- the honest Class-C band, never the industrial
  85-92%);
- the LIBERATION coupling (no universal coefficient, pinned from two
  sides): two minerals in ONE method give different effective shares at
  the same grind (magnetite liberates fully at 300 um, hematite only
  half); ONE mineral across methods gives different shares (native iron:
  0.95 magnetic / 0.90 gravity / 0.85 electrostatic). The comminution
  energy is Bond's third theory -- monotone in the grind, zero when the
  feed is already finer;
- the TZ 62.6 mass balance closes EXACTLY (1e-9) on every campaign:
  concentrate + heap + the dried off-stream == parcel + process water,
  and the heap's own composition closes (residual + water + gangue ==
  tailings); a forged over-drawing plan RAISES, never a silent drift;
- the CONCENTRATE is richer than the parcel (the grade multiplier pinned:
  a magnetitite parcel runs ~39% realized Fe, its concentrate ~65% -- the
  real 60-70% magnetite-concentrate band), the TAILS are poorer but
  NEVER zero, and the concentrate feeds the EXISTING smelt seam through
  the books (the cap IS the booked carrying, never the crust fallback);
- the heap re-mills through the SAME tailings machinery: the second pass
  sits STRICTLY below the first (the easy grains are gone), the second
  heap is leaner, never zero;
- the BORON seam (62.9): a booked B2O3 flux row raises the glass smelt
  stoichiometrically (1/0.126 kg glass per kg flux, capped by the crustal
  silica ceiling 0.60); NO row keeps the explicit 0.05 proxy VERBATIM;
  the drawn flux share is consumed with the product, never left in the
  books;
- the WATER CLASSES (62.10): the T-gate (an unknown temperature never
  claims liquid -- the conservative ice route), the additive pore/
  adsorbed classes, the per-class extraction routes, and the pinned
  REDUCTION -- for the books the sim carries today (free + structural
  only) the class premium IS the GEO-6 binary structural premium, one
  mechanism, never two;
- the guards raise on violated facts (over-stuffed slices, NaN, duplicate
  carriers, an unfunded water demand); JSON round-trips; everything is
  deterministic (books, not dice -- no RNG anywhere in the circuit).
"""

from __future__ import annotations

import dataclasses
import json
import math
from types import SimpleNamespace

import pytest

from vnp_sim.engineering import beneficiation as bf
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery as rf
from vnp_sim.engineering import tailings as tl
from vnp_sim.engineering.production import CRUST_FRACTION
from vnp_sim.engineering.refinery import (
    B2O3_FLUX_KEY,
    DEHYDRATION_J_PER_KG_H2O,
    WATER_CLASS_ADSORBED_J_PER_KG,
    WATER_CLASS_ICE_J_PER_KG,
    WATER_CLASS_LIQUID_J_PER_KG,
    WATER_CLASS_PORE_J_PER_KG,
    WATER_DRYING_J_PER_KG_H2O,
)
from vnp_sim.world import mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.ore_deposits import realized_contained

# ---------------- Fixtures: the REAL GEO-3 facts, never hand-cooked ----------

PARCEL_KG = 10_000.0
ORE_SHARE = 0.60  # the fixture deposit's ore share (tests/test_refinery style)
FE_GRAIN_KG = PARCEL_KG * ORE_SHARE  # the magnetite grains' own mass (6 t)


def _mag_carriers() -> tuple[bf.CarrierSlice, ...]:
    """A magnetitite parcel's carrier row: the REAL realized content (the
    GEO-3 route table priced it at 0.90 -- the drawn fact the world seam
    hands the circuit)."""
    drawn = realized_contained((("magnetite", 1.0),), ORE_SHARE, PARCEL_KG)
    return (bf.CarrierSlice("magnetite", FE_GRAIN_KG, dict(drawn)),)


def _mag_plan() -> bf.BeneficiationPlan:
    return bf.beneficiation_plan(PARCEL_KG, _mag_carriers(), "magnetic")


def steel_row_grade(ore_kg: float) -> float:
    """The magnetite carrier's own realized grade (the drawn Steel over
    the carrier's grain mass -- what the concentrate's grade IS)."""
    drawn = realized_contained((("magnetite", 1.0),), ORE_SHARE, PARCEL_KG)
    return drawn["Steel-304"] / ore_kg


@pytest.fixture
def gate_on(monkeypatch):
    """The books gate open + the chain gate open (the house monkeypatch
    pattern -- the shipped defaults stay untouched)."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    yield


# ---------------- Section 1: the method applicability tables -----------------


def test_method_tables_are_the_published_engineering_knowledge() -> None:
    """The vocabulary is exactly the TZ's five methods; every table row is
    a per-(method, carrier) share -- no universal coefficient anywhere;
    method_facts publishes every limitation (the AI layer's spec sheet)."""
    assert bf.METHODS == (
        "magnetic", "gravity", "electrostatic", "flotation", "leaching",
    )
    facts = {row["method"]: row for row in bf.method_facts()}
    assert set(facts) == set(bf.METHODS)
    # the honest refusals are PUBLISHED, never silently skipped
    assert bf.LEACHING_REFUSAL in facts["leaching"]["limitation"]
    assert "acid circuit" in facts["leaching"]["limitation"]
    assert "collectorless" in facts["flotation"]["limitation"]
    assert "reagent" in facts["flotation"]["limitation"]
    assert "DRY" in facts["electrostatic"]["limitation"]
    assert "high-field" in facts["magnetic"]["limitation"]
    # the per-method water price rides the facts (the seam's funding gate)
    assert (
        facts["flotation"]["water_kg_per_kg"]
        == bf.METHOD_WATER_KG_PER_KG["flotation"]
    )
    assert facts["electrostatic"]["water_kg_per_kg"] == 0.0
    # every share sits inside its physical band (0, 1)
    for method, table in bf.METHOD_RECOVERY.items():
        assert table, method
        for share in table.values():
            assert 0.0 < share < 1.0


def test_magnetite_pulls_magnetically_at_the_demonstrated_share() -> None:
    """The taconite precedent: LIMS recovers ~90% of the magnetite mass;
    the plan is applicable, the amenable set is the carrier, the share is
    the table's own row (never a universal coefficient)."""
    plan = _mag_plan()
    assert plan.applicable
    assert plan.refusal == ""
    assert plan.amenable == ("magnetite",)
    assert plan.recovery_shares == {"magnetite": 0.90}
    # the design default grind fully liberates the coarsest amenable grain
    assert plan.grind_p80_m == bf.CARRIER_GRAIN_SIZE_M["magnetite"]
    assert plan.liberation == {"magnetite": 1.0}
    # the concentrate: 90% of the carrier's own grain mass
    assert plan.concentrate_kg == pytest.approx(FE_GRAIN_KG * 0.90, rel=1e-12)
    # the work index: the carrier's own Bond row (11.0), never the default
    assert plan.work_index_kwh_per_t == bf.BOND_WORK_INDEX_KWH_PER_T["magnetite"]


def test_silicates_refuse_the_magnetic_drum_honestly() -> None:
    """A pure anorthite parcel carries nothing the drum can pull: the
    refusal is a NAMED first-class outcome (carrier_not_amenable), every
    stream reads 0, and the plan is still honest knowledge (which method
    refuses this parcel and why) -- never an exception, never a fake
    share."""
    carriers = (
        bf.CarrierSlice("anorthite", FE_GRAIN_KG, {"Al-6061-T6": 1500.0}),
    )
    plan = bf.beneficiation_plan(PARCEL_KG, carriers, "magnetic")
    assert not plan.applicable
    assert plan.refusal == bf.REFUSAL_NOT_AMENABLE
    assert plan.amenable == ()
    assert plan.concentrate_kg == 0.0
    assert plan.concentrate_content == {}
    assert plan.recovery_shares == {}
    assert plan.energy_j == 0.0
    assert "refused" in plan.summary()
    # the same parcel under the LEACHING vocabulary refuses for the OTHER
    # honest reason: the acid circuit does not exist (registered, visible)
    leach = bf.beneficiation_plan(PARCEL_KG, carriers, "leaching")
    assert leach.refusal == bf.LEACHING_REFUSAL
    # an unknown method name is refused too, never an exception
    assert (
        bf.beneficiation_plan(PARCEL_KG, carriers, "vibranium").refusal
        == bf.REFUSAL_UNKNOWN_METHOD
    )


def test_ilmenite_runs_the_dry_electrostatic_route() -> None:
    """The mineral-sands precedent: the high-tension roll pulls ilmenite
    at 0.85 DRY -- the water price is 0 and the drying duty is booked
    only when the parcel actually carries free/adsorbed water."""
    carriers = (bf.CarrierSlice("ilmenite", 5000.0, {"Ti-6Al-4V": 1500.0}),)
    plan = bf.beneficiation_plan(
        PARCEL_KG, carriers, "electrostatic", feed_p80_m=100e-6
    )
    assert plan.applicable
    assert plan.recovery_shares == {"ilmenite": 0.85}
    assert plan.water_demand_kg == 0.0  # DRY: no process water
    assert plan.dried_vapor_kg == 0.0  # ...and a dry parcel pays no duty
    assert plan.drying_energy_j == 0.0
    # the design default grind is the carrier's own liberation grain
    assert plan.grind_p80_m == bf.CARRIER_GRAIN_SIZE_M["ilmenite"]
    # mineral sands arrive liberated: a feed already FINER than the target
    # grind pays NO comminution (the Bond term floors at 0)
    assert plan.grind_energy_j == 0.0
    # the SAME carrier under the magnetic route pulls at its WEAKER
    # paramagnetic share -- and pays the HIGH-FIELD circuit energy
    mag = bf.beneficiation_plan(PARCEL_KG, carriers, "magnetic")
    assert mag.applicable
    assert mag.recovery_shares == {"ilmenite": 0.70}
    assert mag.sep_energy_j == bf.HIGH_FIELD_SEP_ENERGY_J_PER_KG * PARCEL_KG
    assert mag.sep_energy_j > _mag_plan().sep_energy_j  # vs the LIMS drum


def test_chromite_runs_gravity_reagentless() -> None:
    """Chromite (sp.gr. 4.5-5.1 against ~2.6-3.3 silicates) separates on
    the wet gravity circuits at 0.80 -- no reagents, no field; the
    magnetic table carries no chromite row, so the drum refuses it."""
    ore_kg = 4500.0
    drawn = realized_contained((("chromite", 1.0),), 0.45, PARCEL_KG)
    carriers = (bf.CarrierSlice("chromite", ore_kg, dict(drawn)),)
    plan = bf.beneficiation_plan(PARCEL_KG, carriers, "gravity")
    assert plan.applicable
    assert plan.recovery_shares == {"chromite": 0.80}
    assert plan.concentrate_kg == pytest.approx(ore_kg * 0.80, rel=1e-12)
    assert (
        plan.water_demand_kg
        == bf.METHOD_WATER_KG_PER_KG["gravity"] * PARCEL_KG
    )
    assert (
        bf.beneficiation_plan(PARCEL_KG, carriers, "magnetic").refusal
        == bf.REFUSAL_NOT_AMENABLE
    )


def test_flotation_carries_only_the_collectorless_honest_band() -> None:
    """THE HONEST LIMITATION (TZ 62.4): sulfide flotation needs a
    xanthate-class collector VON cannot produce. The table carries ONLY
    the collectorless rougher shares -- chalcopyrite 0.35, pyrite 0.25,
    strictly below the industrial 85-92% -- and the plan prices the full
    2.0 kg/kg water demand the seam must fund (a ~30 wt% solids pulp,
    no recycle credit)."""
    carriers = (bf.CarrierSlice("chalcopyrite", 3000.0, {"Copper-C110": 800.0}),)
    plan = bf.beneficiation_plan(PARCEL_KG, carriers, "flotation")
    assert plan.applicable
    assert plan.recovery_shares == {
        "chalcopyrite": bf.METHOD_RECOVERY["flotation"]["chalcopyrite"]
    }
    assert plan.recovery_shares["chalcopyrite"] == 0.35
    assert bf.METHOD_RECOVERY["flotation"]["pyrite"] == 0.25
    assert plan.recovery_shares["chalcopyrite"] < 0.85  # below the band
    assert plan.water_demand_kg == 2.0 * PARCEL_KG
    # the applicability asymmetry: the Fe oxides never float (not in the
    # table) -- the sulfides' own hydrophobicity is the only entry route
    assert (
        bf.beneficiation_plan(PARCEL_KG, _mag_carriers(), "flotation").refusal
        == bf.REFUSAL_NOT_AMENABLE
    )


# ---------------- Section 2: liberation + Bond (62.4's core coupling) --------


def test_bond_energy_is_monotone_in_the_grind() -> None:
    """Bond's third theory: the finer the grind, the more energy; a target
    coarser than the feed needs none (the mineral-sands floor). The
    liberation fraction is the honest linear proxy: full at/below the
    grain, proportional when coarser."""
    coarse = bf.bond_grind_energy_j(1000.0, 11.0, 500e-6, 10e-3)
    fine = bf.bond_grind_energy_j(1000.0, 11.0, 100e-6, 10e-3)
    finer = bf.bond_grind_energy_j(1000.0, 11.0, 50e-6, 10e-3)
    assert 0.0 < coarse < fine < finer  # monotone in the fineness
    # a grind coarser than the feed: zero (already liberated feed)
    assert bf.bond_grind_energy_j(1000.0, 11.0, 20e-3, 10e-3) == 0.0
    # the analytic Bond point (10 x Wi x (1/sqrt(P80) - 1/sqrt(F80)) kWh/t)
    expected_j = (
        10.0
        * 11.0
        * (1.0 / math.sqrt(100.0) - 1.0 / math.sqrt(10_000.0))
        * 3.6e6
    )
    assert fine == pytest.approx(expected_j, rel=1e-12)
    # the liberation proxy: full at/below the grain, linear when coarser
    assert bf.liberation_fraction(150e-6, 150e-6) == 1.0
    assert bf.liberation_fraction(150e-6, 75e-6) == 1.0
    assert bf.liberation_fraction(150e-6, 300e-6) == pytest.approx(0.5)
    assert bf.liberation_fraction(150e-6, 0.0) == 1.0  # infinitely fine


def test_two_minerals_one_method_different_effective_shares() -> None:
    """NO universal coefficient, side 1: at the DESIGN DEFAULT grind (the
    coarsest full-liberation size of the amenable set -- 300 um here)
    magnetite liberates fully but the finer-grained hematite liberates
    only half, so the SAME magnetic method takes 90% of one carrier and
    40% of the other. A finer grind lifts hematite to full liberation --
    at a strictly higher Bond energy (the flowsheet tradeoff, priced)."""
    carriers = (
        bf.CarrierSlice("magnetite", 4200.0, {"Steel-304": 2735.0}),
        bf.CarrierSlice("hematite", 1800.0, {"Steel-304": 700.0}),
    )
    plan = bf.beneficiation_plan(PARCEL_KG, carriers, "magnetic")
    assert plan.amenable == ("hematite", "magnetite")  # sorted
    assert plan.grind_p80_m == 300e-6  # the coarsest amenable grain
    assert plan.liberation == {"magnetite": 1.0, "hematite": 0.5}
    # the effective per-carrier takes DIFFER (share x liberation)
    assert 4200.0 * 0.90 * 1.0 > 1800.0 * 0.80 * 0.5  # 3780 vs 720 kg
    # the heap saw exactly the unrecovered shares, per carrier
    assert plan.residual_content["Steel-304"] == pytest.approx(
        2735.0 * (1.0 - 0.90) + 700.0 * (1.0 - 0.80 * 0.5), rel=1e-9
    )
    # the finer grind: hematite fully liberated, strictly more energy
    fine = bf.beneficiation_plan(
        PARCEL_KG, carriers, "magnetic", grind_p80_m=150e-6
    )
    assert fine.liberation == {"magnetite": 1.0, "hematite": 1.0}
    assert fine.concentrate_kg > plan.concentrate_kg
    assert fine.grind_energy_j > plan.grind_energy_j
    # and a coarse grind takes strictly less of BOTH carriers
    coarse = bf.beneficiation_plan(
        PARCEL_KG, carriers, "magnetic", grind_p80_m=600e-6
    )
    assert coarse.concentrate_kg < plan.concentrate_kg
    assert coarse.liberation == {"magnetite": 0.5, "hematite": 0.25}


def test_one_mineral_two_methods_different_shares() -> None:
    """NO universal coefficient, side 2: ONE carrier (native iron -- the
    strongly ferromagnetic, dense, conductive grains) runs through THREE
    methods at THREE different demonstrated shares: 0.95 magnetic / 0.90
    gravity / 0.85 electrostatic. The route is the carrier's own physics,
    never one number for all deposits (TZ 65.6)."""
    carriers = (bf.CarrierSlice("native_iron", 2000.0, {"Steel-304": 1800.0}),)
    shares = {}
    conc_kg = {}
    for method in ("magnetic", "gravity", "electrostatic"):
        plan = bf.beneficiation_plan(PARCEL_KG, carriers, method)
        assert plan.applicable
        shares[method] = plan.recovery_shares["native_iron"]
        conc_kg[method] = plan.concentrate_kg
    assert shares == {"magnetic": 0.95, "gravity": 0.90, "electrostatic": 0.85}
    assert len(set(shares.values())) == 3  # three methods, three shares
    # the concentrates differ accordingly (same parcel, different routes)
    assert conc_kg["magnetic"] > conc_kg["gravity"] > conc_kg["electrostatic"]


# ---------------- Section 3: the campaign (balance, grade, tails) ------------


def test_magnetite_campaign_streams_pinned() -> None:
    """The full magnetitite campaign, pinned to the real facts: the
    concentrate carries ~65% realized Fe (the real 60-70% magnetite
    concentrate band) on 54% of the parcel mass; the tails keep the
    unrecovered share; the energies are the Bond duty + the drum duty."""
    plan = _mag_plan()
    drawn = realized_contained((("magnetite", 1.0),), ORE_SHARE, PARCEL_KG)
    steel = drawn["Steel-304"]
    # the concentrate: 90% of the grain mass, carrying 90% of the content
    assert plan.concentrate_kg == pytest.approx(5400.0, rel=1e-12)
    assert plan.concentrate_content["Steel-304"] == pytest.approx(
        steel * 0.90, rel=1e-12
    )
    # the heap: parcel + process water - concentrate, exactly
    demand = bf.METHOD_WATER_KG_PER_KG["magnetic"] * PARCEL_KG
    assert plan.tailings_kg == pytest.approx(
        PARCEL_KG + demand - 5400.0, rel=1e-12
    )
    # the residual: exactly the unrecovered share, never a silent loss
    assert plan.residual_content["Steel-304"] == pytest.approx(
        steel * 0.10, rel=1e-12
    )
    # the energies: Bond (Wi 11.0, 10 mm -> 300 um) + the LIMS drum
    assert plan.grind_energy_j == pytest.approx(
        bf.bond_grind_energy_j(
            PARCEL_KG, 11.0, 300e-6, bf.DEFAULT_FEED_P80_M
        ),
        rel=1e-12,
    )
    assert (
        plan.sep_energy_j == bf.METHOD_SEP_ENERGY_J_PER_KG["magnetic"] * PARCEL_KG
    )
    assert plan.drying_energy_j == 0.0
    assert plan.energy_j == plan.grind_energy_j + plan.sep_energy_j
    # the drawn facts were the REAL route-priced content (0.90 GEO-3)
    assert steel == pytest.approx(
        PARCEL_KG
        * ORE_SHARE
        * dict(mineralogy.phase_element_fractions("magnetite"))["Fe"]
        * od.route_recovery("magnetite"),
        rel=1e-12,
    )


def test_the_concentrate_is_richer_and_the_tails_poorer_but_alive() -> None:
    """The enrichment is REAL: the concentrate's grade multiplier over the
    parcel sits at ~1/0.90 (65% vs 39% realized Fe); the tails' grade is
    strictly below the parcel's AND strictly above zero (TZ 62.7: no
    automatic vanishing) -- and the heap still clears the re-mill floor."""
    plan = _mag_plan()
    drawn = realized_contained((("magnetite", 1.0),), ORE_SHARE, PARCEL_KG)
    parcel_grade = sum(drawn.values()) / PARCEL_KG
    conc_grade = sum(plan.concentrate_content.values()) / plan.concentrate_kg
    assert conc_grade == pytest.approx(0.6512, abs=5e-4)  # the real band
    # the concentrate IS the carrier's own grains: its grade is the
    # carrier's realized grade (steel/ore), so the multiplier over the
    # parcel is exactly the parcel-to-ore enrichment 1/ore_share
    assert conc_grade == pytest.approx(steel_row_grade(FE_GRAIN_KG), rel=1e-9)
    assert conc_grade / parcel_grade == pytest.approx(1.0 / ORE_SHARE, rel=1e-9)
    assert conc_grade / parcel_grade > 1.0  # the grade multiplier pinned
    # the tails: poorer than the parcel, richer than nothing
    tails_grade = sum(plan.residual_content.values()) / plan.tailings_kg
    assert 0.0 < tails_grade < parcel_grade
    assert tails_grade > tl.MIN_REGRADE_WT  # the heap is worth re-milling
    # the concentrate's own book keeps the B-1 invariant exactly
    conc = bf.ConcentrateBook(
        content=dict(plan.concentrate_content),
        mass_kg=plan.concentrate_kg,
        method=plan.method,
        source="pin",
        created_tick=1,
    )
    assert conc.grade_wt == pytest.approx(conc_grade, rel=1e-12)


def test_campaign_mass_balance_closes_exactly_and_forged_plans_raise() -> None:
    """The TZ 62.6 balance on the campaign: concentrate + heap + the dried
    off-stream == parcel + process water, EXACTLY to 1e-9, on a wet and a
    dry campaign both; the heap's own composition closes; and a FORGED
    over-drawing plan RAISES at execution -- an over-drawn fact can never
    hide (the gangue is derived from the identity)."""
    dry_plan = bf.beneficiation_plan(
        PARCEL_KG,
        (bf.CarrierSlice("ilmenite", 5000.0, {"Ti-6Al-4V": 1500.0}),),
        "electrostatic",
        parcel_water_free_kg=100.0,
        parcel_water_adsorbed_kg=20.0,
        parcel_water_struct_kg=50.0,
        temp_c=-30.0,
        feed_p80_m=200e-6,
    )
    for plan in (_mag_plan(), dry_plan):  # the wet route + the dry route
        assert plan.applicable
        outcome = bf.apply_beneficiation(plan, heap_id="h", tick=9)
        heap = outcome.tailings
        # concentrate + heap + off-stream == parcel + process water
        assert (
            abs(
                outcome.concentrate.mass_kg
                + heap.tailings_kg
                + plan.dried_vapor_kg
                - (plan.parcel_kg + plan.water_demand_kg)
            )
            <= bf.BALANCE_EPS
        )
        # the heap's own composition closes
        assert (
            abs(
                sum(heap.residual_content.values())
                + heap.residual_water_kg
                + heap.gangue_kg
                - heap.tailings_kg
            )
            <= bf.BALANCE_EPS
        )
        # the wider identity: residual + water + gangue + conc + vents
        assert (
            abs(
                sum(heap.residual_content.values())
                + heap.residual_water_kg
                + heap.gangue_kg
                + heap.first_pass_yield_kg
                + heap.implied_vents_kg
                - heap.source_batch_kg
            )
            <= bf.BALANCE_EPS
        )
        assert heap.implied_vents_kg == pytest.approx(
            plan.dried_vapor_kg, abs=1e-9
        )
        assert heap.residual_water_kg == pytest.approx(
            plan.heap_water_kg, abs=1e-9
        )
    # a forged over-drawing plan raises, never a silent heap
    plan = _mag_plan()
    forged = dataclasses.replace(
        plan, concentrate_kg=plan.parcel_kg + plan.water_demand_kg + 1.0
    )
    with pytest.raises(ValueError):
        bf.apply_beneficiation(forged, heap_id="h", tick=9)
    # and the losses book is the campaign's own honest ledger
    outcome = bf.apply_beneficiation(plan, heap_id="h", tick=9)
    assert outcome.losses["dried_vapor_kg"] == plan.dried_vapor_kg
    assert outcome.losses["unrecovered_content_kg"] == pytest.approx(
        sum(outcome.tailings.residual_content.values()), rel=1e-12
    )
    assert outcome.energy_j == plan.energy_j
    assert outcome.water_kg == plan.water_demand_kg


def test_the_dry_route_books_its_drying_duty() -> None:
    """The electrostatic precondition is DRY feed: the FREE water (the
    T-gate says ice at -30 C) and the ADSORBED water leave as a BOOKED
    off-stream priced at the drying duty; the STRUCTURAL water stays
    (mineral-bound water does not wet the surfaces the field sees); the
    heap keeps it."""
    plan = bf.beneficiation_plan(
        PARCEL_KG,
        (bf.CarrierSlice("ilmenite", 5000.0, {"Ti-6Al-4V": 1500.0}),),
        "electrostatic",
        parcel_water_free_kg=100.0,
        parcel_water_adsorbed_kg=20.0,
        parcel_water_struct_kg=50.0,
        temp_c=-30.0,
        feed_p80_m=200e-6,
    )
    assert plan.water_class_mix == {
        "ice": 100.0,
        "adsorbed": 20.0,
        "structural": 50.0,
    }
    assert plan.dried_vapor_kg == 120.0  # free + adsorbed, never structural
    # the duty: the latent-heat band on the free, + the desorption band
    # on the adsorbed (the refinery's own class constants -- no copies)
    assert plan.drying_energy_j == pytest.approx(
        100.0 * WATER_DRYING_J_PER_KG_H2O
        + 20.0 * (WATER_DRYING_J_PER_KG_H2O + WATER_CLASS_ADSORBED_J_PER_KG),
        rel=1e-12,
    )
    assert plan.heap_water_kg == 50.0  # the structural share rides the heap
    # a WARM parcel classifies its free water as LIQUID -- same duty
    warm = bf.beneficiation_plan(
        PARCEL_KG,
        (bf.CarrierSlice("ilmenite", 5000.0, {"Ti-6Al-4V": 1500.0}),),
        "electrostatic",
        parcel_water_free_kg=100.0,
        temp_c=20.0,
        feed_p80_m=200e-6,
    )
    assert warm.water_class_mix == {"liquid": 100.0}
    assert warm.dried_vapor_kg == 100.0


def test_the_unfunded_water_demand_refuses() -> None:
    """The PHYSICAL refusal at the pure level: a campaign whose process
    water the seam cannot fund never runs (the seam maps it to its own
    no_water verdict); funding exactly the demand passes."""
    plan = _mag_plan()
    assert plan.water_demand_kg > 0.0
    with pytest.raises(ValueError):
        bf.apply_beneficiation(
            plan,
            heap_id="h",
            tick=1,
            water_available_kg=plan.water_demand_kg - 1e-6,
        )
    ok = bf.apply_beneficiation(
        plan, heap_id="h", tick=1, water_available_kg=plan.water_demand_kg
    )
    assert ok.tailings.tailings_kg > 0.0


# ------------- Section 4: the concentrate -> the EXISTING smelt seam ---------


def test_the_concentrate_feeds_the_existing_smelt_seam(gate_on) -> None:
    """The concentrate IS a typed feedstock book: load_concentrate merges
    it into the piles, and the EXISTING smelt seam reads it UNTOUCHED --
    the cap is the pile's own booked carrying (3516.7 kg Steel on 5400 kg
    concentrate), never the 0.12 crust fallback; a closed gate refuses
    the load (a concentrate loaded onto a closed-gate ship would smelt at
    the crust fallback and its content would silently vanish)."""
    plan = _mag_plan()
    outcome = bf.apply_beneficiation(plan, heap_id="h1", tick=77)
    conc = outcome.concentrate
    ship = SimpleNamespace(hold_kg=0.0)
    assert bf.load_concentrate(ship, conc) is True
    assert ship.chain_stocks["feedstock"] == conc.mass_kg
    assert ship.feed_typed_kg == conc.mass_kg
    assert ship.feed_contained_kg == dict(conc.content)
    # the B-1 invariant holds through the merge
    assert sum(ship.feed_contained_kg.values()) <= ship.feed_typed_kg + 1e-9
    # the EXISTING seam: the effective fraction is the concentrate's own
    # grade and the cap IS the booked carrying -- the crust fallback would
    # have capped this pile at 648 kg; the book caps it at its carrying
    frac, cap = rf.smelt_mix(
        ship, conc.mass_kg, "Steel-304", CRUST_FRACTION["Steel-304"]
    )
    assert frac == pytest.approx(conc.grade_wt, rel=1e-12)
    assert cap == pytest.approx(sum(conc.content.values()), rel=1e-12)
    assert cap > conc.mass_kg * CRUST_FRACTION["Steel-304"]
    # a want below the cap is fully fundable: the richer pile eats less
    want = 1000.0
    assert want < cap
    assert conc.mass_kg * frac == pytest.approx(cap, rel=1e-9)
    # the closed gate refuses the load with NO mutation
    rf.TYPED_MINING = False
    bare = SimpleNamespace(hold_kg=0.0)
    assert bf.load_concentrate(bare, conc) is False
    assert not hasattr(bare, "feed_contained_kg")


def test_concentrate_book_guards_and_round_trip() -> None:
    """The B-1 invariant enforced at construction and on every reload:
    content above the mass raises; JSON round-trips; a reloaded book is
    the SAME book; NaN never re-enters the sim."""
    plan = _mag_plan()
    conc = bf.apply_beneficiation(plan, heap_id="h1", tick=77).concentrate
    with pytest.raises(ValueError):  # content above the mass
        bf.ConcentrateBook(
            content={"Steel-304": conc.mass_kg + 1.0},
            mass_kg=conc.mass_kg,
            method="magnetic",
            source="bad",
            created_tick=1,
        )
    blob = json.dumps(conc.to_dict(), sort_keys=True)
    again = bf.ConcentrateBook.from_dict(json.loads(blob))
    assert again == conc
    assert again.to_dict() == conc.to_dict()
    assert again.grade_wt == pytest.approx(conc.grade_wt, rel=1e-15)
    with pytest.raises(ValueError):  # NaN never re-enters the sim
        bf.ConcentrateBook.from_dict({**conc.to_dict(), "mass_kg": math.nan})


# ---------- Section 5: the heap -> the SAME re-mill machinery ----------------


def test_the_heap_re_mills_through_the_tailings_machinery() -> None:
    """The beneficiation heap is a FIRST-class tailings heap: the SAME
    re-mill gates apply (grade >= 0.003, batch >= 1000 kg), the SECOND
    pass sits STRICTLY below the first (0.65 of the residual vs the
    campaign's 0.90 -- the easy grains are gone), and the second heap is
    LEANER, lower-grade and NEVER zero (TZ 62.7's no-vanishing rule)."""
    plan = _mag_plan()
    heap = bf.apply_beneficiation(plan, heap_id="heap-1", tick=77).tailings
    assert heap.tailings_kg >= tl.MIN_REPROCESS_BATCH_KG
    assert heap.grade_residual_wt >= tl.MIN_REGRADE_WT
    re_plan = tl.reprocess_plan(heap)
    assert re_plan is not None
    assert re_plan.target_material == "Steel-304"
    # the second pass is STRICTLY below the first campaign's take
    second_share = re_plan.yield_kg / re_plan.residual_kg
    first_share = plan.recovery_shares["magnetite"] * plan.liberation["magnetite"]
    assert second_share < first_share
    assert second_share == tl.RECOVERY_SECOND_PASS["Steel-304"]
    outcome = tl.apply_reprocess(heap, re_plan)
    new = outcome.tailings
    # the second heap: leaner, lower grade, never zero
    assert 0.0 < new.tailings_kg < heap.tailings_kg
    assert 0.0 < new.grade_residual_wt < heap.grade_residual_wt
    assert new.residual_content["Steel-304"] > 0.0
    # the second pass closes its own TZ 62.6 balance
    assert (
        abs(
            sum(new.residual_content.values())
            + new.residual_water_kg
            + new.gangue_kg
            + outcome.produced_kg
            + outcome.fused_kg
            - heap.tailings_kg
        )
        <= tl.BALANCE_EPS
    )
    # and the residuals of residuals still plan a THIRD campaign
    assert tl.reprocess_plan(new) is not None


# ---------------- Section 6: the boron flux seam (TZ 62.9) -------------------


def test_the_unbooked_boron_keeps_the_proxy_verbatim() -> None:
    """A pile with NO B2O3 row smelts glass at the explicit 0.05 Class-C
    proxy BYTE-IDENTICALLY (the registered legacy -- never masked, never
    silently re-tuned); the pure helpers price the stoichiometry: 1 kg
    flux enables 1/0.126 kg of the standard melt."""
    ship = SimpleNamespace(feed_typed_kg=0.0, feed_contained_kg={})
    frac, cap = rf.smelt_mix(
        ship, 1000.0, "Glass-borosilicate", CRUST_FRACTION["Glass-borosilicate"]
    )
    assert frac == 0.05  # the proxy, verbatim
    assert cap == pytest.approx(50.0)
    # the stoichiometry: the standard melt's own B2O3 share is 12.6 wt%
    assert rf.B2O3_IN_BOROSILICATE_WT == 0.126
    assert rf.b2o3_enabled_glass_kg(126.0) == pytest.approx(1000.0)
    assert rf.b2o3_enabled_glass_kg(0.0) == 0.0
    # no row -> nothing consumed (the legacy path, byte-identical)
    assert rf.b2o3_consumed_kg({}, 1.0, 1000.0) == 0.0
    assert rf.b2o3_consumed_kg({"Steel-304": 5.0}, 1.0, 1000.0) == 0.0


def test_the_booked_boron_raises_the_glass_deterministically(gate_on) -> None:
    """A booked B2O3 row raises the glass fraction STOICHIOMETRICALLY:
    12.6 kg flux on a fully-typed 1000 kg pile -> 0.10 (1/0.126 kg of
    melt per kg flux, over the feed, on top of the pile's own booked
    glass row -- 0 here); a rich row caps at the crustal SILICA ceiling
    0.60 (glass above that share would mint silica from nothing); the
    drawn flux share is CONSUMED with the product, never left in the
    books; every number is deterministic."""
    # 12.6 kg fluxes 100 kg of the standard melt: the fully-typed pile's
    # own glass row is 0, so the enabled share IS the fraction
    ship = SimpleNamespace(
        feed_typed_kg=1000.0, feed_contained_kg={B2O3_FLUX_KEY: 12.6}
    )
    frac, cap = rf.smelt_mix(ship, 1000.0, "Glass-borosilicate", 0.05)
    assert frac == pytest.approx(0.0 + rf.b2o3_enabled_glass_kg(12.6) / 1000.0,
                                 rel=1e-12)
    assert cap == pytest.approx(100.0, rel=1e-12)
    # a HALF-typed pile keeps the proxy on the untyped share: the flux
    # extends the booked half's own fraction, the crust half keeps 0.05
    half = SimpleNamespace(
        feed_typed_kg=500.0, feed_contained_kg={B2O3_FLUX_KEY: 12.6}
    )
    frac_h, _ = rf.smelt_mix(half, 1000.0, "Glass-borosilicate", 0.05)
    assert frac_h == pytest.approx(
        (0.0 + 500.0 * 0.05) / 1000.0 + 100.0 / 1000.0, rel=1e-12
    )
    # a rich row: the enabled glass would be 1000 kg on a 1000 kg pile --
    # the silica ceiling caps the fraction at 0.60
    rich = SimpleNamespace(
        feed_typed_kg=1000.0, feed_contained_kg={B2O3_FLUX_KEY: 126.0}
    )
    frac_r, cap_r = rf.smelt_mix(rich, 1000.0, "Glass-borosilicate", 0.05)
    assert frac_r == rf.GLASS_SILICA_CEILING_WT == 0.60
    assert cap_r == pytest.approx(600.0)
    # determinism: the same facts, the same numbers, bit for bit
    again = SimpleNamespace(
        feed_typed_kg=1000.0, feed_contained_kg={B2O3_FLUX_KEY: 126.0}
    )
    assert rf.smelt_mix(again, 1000.0, "Glass-borosilicate", 0.05) == (
        frac_r,
        cap_r,
    )
    # the consumption: the min-pattern (the drawn share, capped by what
    # the produced glass can physically contain)
    assert rf.b2o3_consumed_kg(
        {B2O3_FLUX_KEY: 126.0}, 0.5, 50.0
    ) == pytest.approx(min(126.0 * 0.5, 50.0 * 0.126), rel=1e-12)
    # the pass CONSUMES the drawn flux share: the row leaves the books
    # with the glass (the fused-survive bite, the smelt_books geometry)
    smelt_ship = SimpleNamespace(
        feed_typed_kg=1000.0, feed_contained_kg={B2O3_FLUX_KEY: 126.0}
    )
    rf.smelt_books(smelt_ship, 1000.0, 500.0, 50.0, "Glass-borosilicate", 10.0)
    survive = 1.0 - 10.0 / 500.0
    decay = 1.0 - 0.5 * (1.0 - survive)
    consumed = min(126.0 * 0.5, 50.0 * 0.126)
    assert smelt_ship.feed_contained_kg[B2O3_FLUX_KEY] == pytest.approx(
        126.0 * decay - consumed * survive, rel=1e-12
    )
    assert smelt_ship.feed_contained_kg[B2O3_FLUX_KEY] < 126.0


# ---------------- Section 7: the water classes (TZ 62.10) --------------------


def test_the_water_class_t_gate_and_the_additive_classes() -> None:
    """The LIQUID class needs a MEASURED fact: an unknown temperature
    never claims liquid (the conservative ice route); a warm parcel
    classifies liquid; the pore/adsorbed classes ride additively (the
    pre-GEO-12 books never carried them -- default 0); NaN refuses; an
    unlabelled class never gets priced (it raises)."""
    # unknown temperature: free water is ICE, never liquid
    assert rf.classify_parcel_water(200.0, 100.0, None) == {
        "ice": 200.0,
        "structural": 100.0,
    }
    # the measured warm fact: LIQUID
    assert rf.classify_parcel_water(200.0, 100.0, 20.0) == {
        "liquid": 200.0,
        "structural": 100.0,
    }
    # below the freezing point: ICE again (the gate is a real gate)
    assert rf.classify_parcel_water(200.0, 0.0, -30.0) == {"ice": 200.0}
    # the additive finer classes
    assert rf.classify_parcel_water(
        200.0, 100.0, -30.0, pore_kg=30.0, adsorbed_kg=10.0
    ) == {"ice": 200.0, "structural": 100.0, "pore": 30.0, "adsorbed": 10.0}
    # the empty book is empty; NaN never enters the sim
    assert rf.classify_parcel_water(0.0, 0.0, None) == {}
    with pytest.raises(ValueError):
        rf.classify_parcel_water(math.nan, 0.0, None)
    with pytest.raises(ValueError):
        rf.classify_parcel_water(0.0, -1.0, None)
    # the extraction duty: the per-class kg x the per-class route, exact
    mix = {
        "ice": 100.0,
        "liquid": 50.0,
        "pore": 10.0,
        "adsorbed": 5.0,
        "structural": 20.0,
    }
    assert rf.water_extraction_energy_j(mix) == pytest.approx(
        100.0 * WATER_CLASS_ICE_J_PER_KG
        + 50.0 * WATER_CLASS_LIQUID_J_PER_KG
        + 10.0 * WATER_CLASS_PORE_J_PER_KG
        + 5.0 * WATER_CLASS_ADSORBED_J_PER_KG
        + 20.0 * DEHYDRATION_J_PER_KG_H2O,
        rel=1e-12,
    )
    assert rf.water_extraction_energy_j({}) == 0.0
    # an unknown class is never silently priced at 0
    with pytest.raises(ValueError):
        rf.water_extraction_energy_j({"plasma": 1.0})
    # the spec sheet is public engineering knowledge
    facts = {row["class"]: row for row in rf.water_class_facts()}
    assert set(facts) == {"ice", "liquid", "pore", "adsorbed", "structural"}
    assert facts["structural"]["extraction_j_per_kg"] == DEHYDRATION_J_PER_KG_H2O
    assert facts["ice"]["seam_premium"] is False
    assert facts["pore"]["seam_premium"] is True


def test_the_class_premium_reduces_to_the_binary_structural_premium() -> None:
    """The pinned REDUCTION (one mechanism, never two): for the books the
    sim carries today (free + structural only) the class premium IS the
    GEO-6 binary structural premium at the same structural share; a pure
    free-water book pays NOTHING at the seam; the additive pore/adsorbed
    classes pay their OWN routes the flat S2 never covered; the T-gate
    (ice vs liquid) does not touch the premium (neither free class
    carries one)."""
    free, struct = 200.0, 100.0
    mix = rf.classify_parcel_water(free, struct, None)
    assert rf.water_class_premium_j_per_kg_h2o(mix) == pytest.approx(
        rf.structural_premium_j_per_kg_h2o(struct / (free + struct)), rel=1e-12
    )
    # a pure free-water book: no seam premium (the canon TZ 29.1 keeps)
    assert rf.water_class_premium_j_per_kg_h2o({"ice": 100.0}) == 0.0
    assert rf.water_class_premium_j_per_kg_h2o({}) == 0.0
    # the pore/adsorbed classes pay their own routes (per kg of the mix)
    with_pore = rf.classify_parcel_water(free, struct, None, pore_kg=100.0)
    assert rf.water_class_premium_j_per_kg_h2o(with_pore) == pytest.approx(
        (
            struct * DEHYDRATION_J_PER_KG_H2O
            + 100.0 * WATER_CLASS_PORE_J_PER_KG
        )
        / (free + struct + 100.0),
        rel=1e-12,
    )
    # the T-gate does not touch the premium
    assert rf.water_class_premium_j_per_kg_h2o(
        rf.classify_parcel_water(free, struct, 20.0)
    ) == pytest.approx(
        rf.water_class_premium_j_per_kg_h2o(
            rf.classify_parcel_water(free, struct, -30.0)
        ),
        rel=1e-12,
    )


# ---------------- Section 8: the guards + determinism ------------------------


def test_validation_guards_raise_on_violated_facts() -> None:
    """The parcel's facts are validated at plan time: an over-stuffed
    carrier slice, NaN masses, a duplicate carrier row, carrier rows
    above the parcel, an empty parcel, a non-positive explicit grind --
    every violated fact raises BEFORE any stream is computed."""
    with pytest.raises(ValueError):  # content above the carrier's own mass
        bf.beneficiation_plan(
            PARCEL_KG,
            (bf.CarrierSlice("magnetite", 1000.0, {"Steel-304": 1500.0}),),
            "magnetic",
        )
    with pytest.raises(ValueError):  # NaN parcel
        bf.beneficiation_plan(
            math.nan, (bf.CarrierSlice("magnetite", 10.0, {}),), "magnetic"
        )
    with pytest.raises(ValueError):  # a plan needs a parcel
        bf.beneficiation_plan(
            0.0, (bf.CarrierSlice("magnetite", 10.0, {}),), "magnetic"
        )
    with pytest.raises(ValueError):  # a plan needs carrier rows
        bf.beneficiation_plan(PARCEL_KG, (), "magnetic")
    with pytest.raises(ValueError):  # the same carrier twice
        bf.beneficiation_plan(
            PARCEL_KG,
            (
                bf.CarrierSlice("magnetite", 10.0, {}),
                bf.CarrierSlice("magnetite", 10.0, {}),
            ),
            "magnetic",
        )
    with pytest.raises(ValueError):  # carrier rows above the parcel
        bf.beneficiation_plan(
            1000.0, (bf.CarrierSlice("magnetite", 2000.0, {}),), "magnetic"
        )
    with pytest.raises(ValueError):  # a non-positive explicit grind
        bf.beneficiation_plan(
            PARCEL_KG,
            (bf.CarrierSlice("magnetite", 10.0, {"Steel-304": 5.0}),),
            "magnetic",
            grind_p80_m=0.0,
        )
    with pytest.raises(ValueError):  # NaN water facts
        bf.beneficiation_plan(
            PARCEL_KG,
            (bf.CarrierSlice("magnetite", 10.0, {"Steel-304": 5.0}),),
            "magnetic",
            parcel_water_free_kg=math.nan,
        )


def test_determinism_and_payload_safety() -> None:
    """The whole circuit is deterministic arithmetic (books, not dice):
    the same facts plan the identical campaign bit for bit, the executed
    outcomes are equal, and every payload is JSON-safe (the seam's action
    payloads)."""
    p1 = bf.beneficiation_plan(PARCEL_KG, _mag_carriers(), "magnetic")
    p2 = bf.beneficiation_plan(PARCEL_KG, _mag_carriers(), "magnetic")
    assert p1 == p2
    assert p1.to_dict() == p2.to_dict()
    assert p1.summary() == p2.summary()
    o1 = bf.apply_beneficiation(p1, heap_id="h", tick=5, source_id="s1")
    o2 = bf.apply_beneficiation(p2, heap_id="h", tick=5, source_id="s1")
    assert o1 == o2
    # the payload view round-trips through JSON
    blob = json.dumps(o1.to_dict(), sort_keys=True)
    assert json.loads(blob)["concentrate"]["method"] == "magnetic"
    heap_again = tl.TailingsBook.from_dict(json.loads(blob)["tailings"])
    assert heap_again == o1.tailings
    # the refused plans are deterministic too
    r1 = bf.beneficiation_plan(PARCEL_KG, _mag_carriers(), "leaching")
    r2 = bf.beneficiation_plan(PARCEL_KG, _mag_carriers(), "leaching")
    assert r1 == r2 and r1.to_dict() == r2.to_dict()


# ---------- Section 9: the tailings ECONOMY seam (TZ 62.7, the verb) ---------


def test_the_tailings_economy_seam_ponds_and_re_mills(monkeypatch) -> None:
    """The seam itself, end to end: a TYPED smelt pass routes its tails to
    the POND as a per-heap book (never back to the feedstock line -- the
    drawn share's books LEFT with the heap), the payload carries the book,
    and the re-mill verb runs the pond's own campaign: the second pass
    sits STRICTLY below the first-pass route share of the same carrier,
    the second heap is leaner, lower-grade and NEVER zero, the pond
    partition IS the store's heap mass, and the second pass closes its
    TZ 62.6 balance to 1e-9."""
    from vnp_sim.universe import sim as sim_mod

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 10_000.0, "materials": {}, "spares": {},
    }
    ship.hold_kg = 10_000.0
    # the typed books the mining seam would have booked: a magnetite +
    # anorthite parcel (two routable materials -- one smelt pass spares
    # the other, the refinery rule)
    drawn = realized_contained(
        (("magnetite", 0.7), ("anorthite", 0.3)), ORE_SHARE, PARCEL_KG
    )
    ship.feed_typed_kg = PARCEL_KG
    ship.feed_contained_kg = dict(drawn)
    events: list[tuple[str, dict]] = []
    orig_emit = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig_emit(name, **kw)

    monkeypatch.setattr(sim, "_emit", capture)
    # a full chain window, then the TYPED pass
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.smelt_materials(ship.id, "Steel-304", 1_000.0) is True
    st = ship.chain_stocks
    produced1 = float(st["materials"]["Steel-304"])
    assert produced1 == pytest.approx(1_000.0, rel=1e-9)
    # the tails went to the POND, never back to the feedstock line
    assert float(st["feedstock"]) == pytest.approx(
        PARCEL_KG - produced1 / (drawn["Steel-304"] / PARCEL_KG), rel=1e-6
    )
    store = prod.tailings_store(ship)
    assert len(store) == 1
    heap1 = tl.TailingsBook.from_dict(next(iter(store.values())))
    assert heap1.typed is True
    # the pond partition IS the store's heap mass (one ledger, to 1e-9)
    assert abs(float(st["tailings"]) - heap1.tailings_kg) <= 1e-9
    # the drawn share's books LEFT the live feedstock book with the heap
    assert ship.feed_typed_kg < PARCEL_KG
    assert sum(ship.feed_contained_kg.values()) <= ship.feed_typed_kg + 1e-9
    # the heap keeps the SPARED material (the pass took its own target's
    # drawn share exactly -- the typed smelt's own geometry)
    assert heap1.residual_content["Al-6061-T6"] > 0.0
    assert heap1.grade_residual_wt > tl.MIN_REGRADE_WT
    # the payload carries the per-heap book (additive, backward-compatible)
    smelt_payload = next(kw for n, kw in events if n == "MATERIALS_SMELTED")
    assert smelt_payload["tailings_heap_id"] == heap1.heap_id
    assert smelt_payload["tailings_book"]["tailings_kg"] == pytest.approx(
        heap1.tailings_kg, rel=1e-12
    )
    # a fresh window, then the pond's own campaign
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.reprocess_tailings(ship.id) is True
    st2 = ship.chain_stocks
    produced2 = float(st2["materials"]["Al-6061-T6"])
    al_residual = heap1.residual_content["Al-6061-T6"]
    # the SECOND pass sits STRICTLY below the first-pass route share of
    # the same carrier (0.55 < 0.80 -- the easy grains are gone)
    assert produced2 == pytest.approx(
        al_residual * tl.RECOVERY_SECOND_PASS["Al-6061-T6"], rel=1e-9
    )
    assert (
        tl.RECOVERY_SECOND_PASS["Al-6061-T6"] < od.route_recovery("anorthite")
    )
    assert produced2 < produced1  # honestly shrinking returns
    store2 = prod.tailings_store(ship)
    assert list(store2) == [heap1.heap_id + tl.REPROCESSED_HEAP_SUFFIX]
    heap2 = tl.TailingsBook.from_dict(next(iter(store2.values())))
    # the second heap: leaner, lower grade, NEVER zero
    assert 0.0 < heap2.tailings_kg < heap1.tailings_kg
    assert 0.0 < heap2.grade_residual_wt < heap1.grade_residual_wt
    assert heap2.residual_content["Al-6061-T6"] > 0.0
    assert abs(float(st2["tailings"]) - heap2.tailings_kg) <= 1e-9
    # the second pass closes its TZ 62.6 balance exactly
    fused = heap1.tailings_kg * prod.SMELT_SLAG_FRACTION
    assert (
        abs(heap2.tailings_kg + produced2 + fused - heap1.tailings_kg)
        <= 1e-9
    )
    rep_payload = next(kw for n, kw in events if n == "TAILINGS_REPROCESSED")
    assert rep_payload["material"] == "Al-6061-T6"
    assert rep_payload["heap_id"] == heap1.heap_id
    # the honest refusals: an unknown heap id never runs
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.reprocess_tailings(ship.id, heap_id="nope") is False
    assert ship.last_result == "heap_missing"
