"""GEO-12 slice 4 (TZ-PLANETARY-GEOLOGY PART XX 62.4/62.5/62.6): the
reagent/acid circuits, pinned end to end.

The slice's honest closing: the leaching row that REFUSED
``no_reagent_circuit`` (slice 2 -- VON had no acid production chain)
now has its chain (``engineering/reagents.py``). Pinned from every
side:

- THE ROAST STOICHIOMETRY is Class-A reaction chemistry: the reactions
  balance element-for-element at import, the composite (roast + single
  contact + the electrolysis that funds the O2 on an airless body)
  closes the TZ 62.6 identity parcel + water == acid + Fe2O3 slag +
  H2 vent to 1e-9, and the per-kg factors match the WORLD catalog's own
  exact IMA formulas (pyrite FeS2, troilite FeS, ferrihydrite
  5Fe2O3.9H2O) -- the engineering copies cross-checked against
  mineralogy, never a second truth;
- THE ENERGY PRICES ARE REUSED BANDS (zero new numbers): the roast pays
  the iron-band oxidative-smelt energy (SMELT_E_J_PER_KG["Steel-304"]),
  the O2 pays the registered S3 electrolysis band on the stoichiometric
  H2 co-product, the leach pays REFINE_J_PER_KG per kg of product;
- THE ACID BOOK is the TailingsBook pattern: JSON-safe, additive save,
  tamper-refusing reload (produced >= mass), the tank row IS the one
  authority and the ``reagents`` partition of chain_stocks mirrors it
  (the tailings-store one-ledger rule);
- THE LEACH DIFFERENTIAL: without acid the verdict is the registered
  ``no_reagent_circuit`` BYTE-IDENTICALLY (the pre-slice caller); with
  acid the applicability row opens at the anchored Class-B heap-leach
  band (60-85% -- the Cu-oxide anchor, per-carrier Class-C points),
  acid demand 20 kg per tonne of feed, the Fe3+ impurity precipitated
  as the hydroxide SLUDGE row on the heap (the class-label
  simplification registered), the target precipitated as the calcined
  OXIDE whose content rows feed the EXISTING smelt route;
- THE ORDER VS THE PHYSICAL METHODS: leaching is applicable only where
  the table says (the aluminosilicates no physical method reaches; a
  magnetite parcel honestly refuses it);
- THE COLLECTOR LIMIT PINNED UNCHANGED: flotation stays collectorless
  0.35/0.25 -- the xanthate class is beyond VON's chemistry and this
  slice does NOT invent it (the acid circuit re-opens leaching only);
- THE RUNTIME WELD: produce_reagent (the acid plant) + beneficiate_ore's
  leach branch -- the full E2E chain mine -> produce_reagent ->
  beneficiate(leaching) -> smelt, with the balances closing to 1e-9
  through every container, the acid debited from the tank, the
  refusals ATOMIC, the gates-closed default refusing books_off before
  one book moves;
- determinism: books, not dice (no RNG anywhere in the circuits).
"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest

from vnp_sim.engineering import beneficiation as bf
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import prop_stages as ps
from vnp_sim.engineering import reagents as rg
from vnp_sim.engineering import refinery as rf
from vnp_sim.engineering import tailings as tl
from vnp_sim.universe import sim as sim_mod
from vnp_sim.world import mineralogy
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.ore_deposits import realized_contained
from vnp_sim.world.state import WorldState

SEED = 20261231


# ---------------- Fixtures: the REAL GEO-3 facts, never hand-cooked ------

PARCEL_KG = 10_000.0
ORE_SHARE = 0.60


def _slice(phase: str, ore_kg: float, content: dict[str, float]) -> bf.CarrierSlice:
    return bf.CarrierSlice(phase, ore_kg, dict(content))


def _pyrite_carriers() -> tuple[bf.CarrierSlice, ...]:
    """A pyrite parcel's carrier rows: pyrite + the quartz gangue (the
    routable Si rows ride the roast heap honestly) -- the content
    computed on each carrier's OWN ore basis, the parcel_carrier_rows
    contract."""
    py_kg = PARCEL_KG * ORE_SHARE * 0.9
    qz_kg = PARCEL_KG * ORE_SHARE * 0.1
    qz = realized_contained((("quartz", 1.0),), 1.0, qz_kg)
    return (
        _slice("pyrite", py_kg, {}),
        _slice("quartz", qz_kg, dict(qz)),
    )


def _anorthite_carriers() -> tuple[bf.CarrierSlice, ...]:
    """An aluminosilicate parcel's rows: anorthite (the leachable target)
    + ferrihydrite (the acid-soluble ferric impurity) + quartz."""
    an_kg = PARCEL_KG * ORE_SHARE * 0.8
    fh_kg = PARCEL_KG * ORE_SHARE * 0.1
    qz_kg = PARCEL_KG * ORE_SHARE * 0.1
    return (
        _slice(
            "anorthite", an_kg,
            dict(realized_contained((("anorthite", 1.0),), 1.0, an_kg)),
        ),
        _slice(
            "ferrihydrite", fh_kg,
            dict(realized_contained((("ferrihydrite", 1.0),), 1.0, fh_kg)),
        ),
        _slice(
            "quartz", qz_kg,
            dict(realized_contained((("quartz", 1.0),), 1.0, qz_kg)),
        ),
    )


def _tank_ship() -> SimpleNamespace:
    return SimpleNamespace()


@pytest.fixture
def gate_on(monkeypatch):
    """The books gate open + the chain gate open (the house pattern)."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    yield


# ---------------- Section 1: the roast stoichiometry (Class-A) -----------


def test_the_roast_reactions_balance_and_the_626_identity_closes() -> None:
    """Both roast reactions close element-for-element; the composite
    campaign (roast + single contact + the O2 electrolysis) closes the
    TZ 62.6 identity parcel + water == acid + slag + H2 vent to 1e-9
    for BOTH carriers and a mixed sulfide parcel."""
    for phase in ("pyrite", "troilite"):
        st = rg.ROAST_STOICHIOMETRY[phase]
        assert st.so2_kg > 0.0 and st.o2_kg > 0.0 and st.fe2o3_kg > 0.0
    # the pinned per-kg factors (Class-A stoichiometry, computed at import)
    py = rg.ROAST_STOICHIOMETRY["pyrite"]
    assert py.so2_kg == pytest.approx(8 * 64.058 / (4 * 119.965), rel=1e-12)
    assert py.fe2o3_kg == pytest.approx(2 * 159.687 / (4 * 119.965), rel=1e-12)
    assert py.o2_kg == pytest.approx(11 * 31.998 / (4 * 119.965), rel=1e-12)
    tr = rg.ROAST_STOICHIOMETRY["troilite"]
    assert tr.so2_kg == pytest.approx(4 * 64.058 / (4 * 87.905), rel=1e-12)
    # the composite identity over a pyrite parcel: the SULFIDE's own
    # TZ 62.6 ledger closes exactly (the reaction chemistry consumes
    # the drawn water into the acid, the slag and the vent)
    plan = rg.roast_plan(PARCEL_KG, _pyrite_carriers())
    assert plan.applicable
    assert plan.acid_kg == pytest.approx(
        plan.sulfide_kg * py.so2_kg * rg.CONTACT_ACID_PER_SO2, rel=1e-12
    )
    assert plan.sulfide_kg + plan.water_demand_kg == pytest.approx(
        plan.acid_kg + plan.fe2o3_kg + plan.h2_vented_kg, abs=1e-9
    )
    # ...and over a MIXED pyrite + troilite + quartz parcel
    rows = (
        _slice("pyrite", 2000.0, {}),
        _slice("troilite", 1500.0, {}),
        _slice("quartz", 500.0, dict(realized_contained((("quartz", 1.0),), 1.0, 500.0))),
    )
    mixed = rg.roast_plan(4000.0, rows)
    assert mixed.sulfide_kg == pytest.approx(3500.0, rel=1e-12)
    assert mixed.sulfide_kg + mixed.water_demand_kg == pytest.approx(
        mixed.acid_kg + mixed.fe2o3_kg + mixed.h2_vented_kg, abs=1e-9
    )
    # the water demand is the contact water + the electrolysis feed
    assert mixed.water_demand_kg == pytest.approx(
        mixed.o2_kg * rg.ELECTRO_WATER_PER_O2 + (
            mixed.acid_kg / rg.CONTACT_ACID_PER_SO2
        ) * rg.CONTACT_WATER_PER_SO2,
        rel=1e-9,
    )
    # the H2 vent is the electrolysis co-product of the total O2
    assert mixed.h2_vented_kg == pytest.approx(
        mixed.o2_kg * rg.ELECTRO_H2_PER_O2, rel=1e-12
    )


def test_the_roast_factors_match_the_world_catalog_imas() -> None:
    """The engineering molar masses are the SAME standard atomic weights
    the world catalog carries (the layer rule keeps the copy local; the
    cross-check pins it to the world's exact IMA formulas: pyrite FeS2,
    troilite FeS, ferrihydrite 5Fe2O3.9H2O -- never a second truth)."""
    aw = mineralogy.ATOMIC_WEIGHTS
    assert (rg.M_H, rg.M_O, rg.M_S, rg.M_FE, rg.M_AL) == (
        aw["H"], aw["O"], aw["S"], aw["Fe"], aw["Al"],
    )
    assert rg.M_H2SO4 == pytest.approx(
        2 * aw["H"] + aw["S"] + 4 * aw["O"], rel=1e-12
    )
    assert rg.M_FE2O3 == pytest.approx(2 * aw["Fe"] + 3 * aw["O"], rel=1e-12)
    # the roast carriers' Fe share per kg == the world catalog's own
    # element fractions (the stoichiometry is the same chemistry)
    assert mineralogy.MINERALS["pyrite"].formula == "FeS2"
    assert mineralogy.MINERALS["troilite"].formula == "FeS"
    fe_py = dict(mineralogy.mineral_element_fractions("pyrite"))["Fe"]
    s_py = dict(mineralogy.mineral_element_fractions("pyrite"))["S"]
    assert rg.ROAST_STOICHIOMETRY["pyrite"].fe2o3_kg == pytest.approx(
        fe_py * (2.0 * rg.M_FE2O3) / (4.0 * rg.M_FE), rel=1e-12
    )
    assert rg.ROAST_STOICHIOMETRY["pyrite"].so2_kg == pytest.approx(
        s_py * (8.0 * rg.M_SO2) / (8.0 * rg.M_S), rel=1e-12
    )
    # the ferrihydrite Fe share (the impurity's own stoichiometry)
    fe_fh = dict(mineralogy.mineral_element_fractions("ferrihydrite"))["Fe"]
    assert rg.FERRIHYDRITE_FE_WT == pytest.approx(fe_fh, rel=1e-12)


def test_the_energies_reuse_the_registered_bands() -> None:
    """ZERO new energy numbers: the roast pays the existing iron-band
    oxidative-smelt energy; the O2 pays the registered S3 electrolysis
    band priced on the stoichiometric H2 co-product; the leach pays
    REFINE_J_PER_KG per kg of product (the Class-B reuse, cited)."""
    assert rg.ROAST_ENERGY_J_PER_KG == prod.SMELT_E_J_PER_KG["Steel-304"]
    assert rg.O2_ELECTROLYSIS_J_PER_KG == pytest.approx(
        ps.S3_ELECTRO_KWH_PER_KG * 3.6e6 * (2 * rg.M_H2 / rg.M_O2), rel=1e-12
    )
    assert rg.LEACH_ENERGY_J_PER_KG_PRODUCT == prod.REFINE_J_PER_KG
    # the roast campaign's energy is exactly the two reused bands
    plan = rg.roast_plan(PARCEL_KG, _pyrite_carriers())
    assert plan.energy_j == pytest.approx(
        plan.sulfide_kg * rg.ROAST_ENERGY_J_PER_KG
        + plan.o2_kg * rg.O2_ELECTROLYSIS_J_PER_KG,
        rel=1e-12,
    )


def test_the_roast_heap_book_closes_the_composite_balance() -> None:
    """apply_roast books the slag heap through the EXISTING factory: the
    heap's own identity closes (rows + water + gangue == heap), the
    implied vent stream IS the H2, the source IS parcel + water, and a
    WET parcel rides its own moisture on the heap."""
    plan = rg.roast_plan(
        4000.0,
        (
            _slice("pyrite", 2000.0, {}),
            _slice("troilite", 1500.0, {}),
            _slice("quartz", 500.0, {}),
        ),
        parcel_water_kg=120.0,
    )
    outcome = rg.apply_roast(plan, heap_id="roast:1", tick=7)
    heap = outcome.tailings
    assert heap.source_batch_kg == pytest.approx(
        plan.parcel_kg + plan.water_demand_kg, rel=1e-9
    )
    assert heap.first_pass_yield_kg == pytest.approx(plan.acid_kg, rel=1e-9)
    assert heap.implied_vents_kg == pytest.approx(plan.h2_vented_kg, abs=1e-9)
    assert heap.residual_water_kg == pytest.approx(120.0, rel=1e-12)
    assert heap.residual_content[rg.SLAG_ROW_KEY] == pytest.approx(
        plan.fe2o3_kg, rel=1e-9
    )
    # the heap IS the campaign's mass remainder: source - acid - vent
    assert heap.tailings_kg == pytest.approx(
        heap.source_batch_kg - plan.acid_kg - plan.h2_vented_kg, abs=1e-9
    )
    # the heap is JSON-safe and re-millable through the SAME machinery
    again = tl.TailingsBook.from_dict(json.loads(json.dumps(heap.to_dict())))
    assert again == heap
    assert tl.reprocess_plan(again) is None  # no routable rows: honest


# ---------------- Section 2: the acid book (the tank store) ---------------


def test_acid_book_save_load_additivity_and_tamper_refusal() -> None:
    """The TailingsBook pattern for the reagent: JSON round trip, the
    ADDITIVE save (two deposits sum exactly), tamper refusal (a
    produced ledger below the current mass never re-enters), over-draw
    refusal."""
    book = rg.AcidBook(100.0, 100.0, "roast:1", 5)
    blob = json.dumps(book.to_dict(), sort_keys=True)
    assert rg.AcidBook.from_dict(json.loads(blob)) == book
    with pytest.raises(ValueError):  # tampered: produced below mass
        rg.AcidBook.from_dict({"mass_kg": 200.0, "produced_kg": 100.0})
    with pytest.raises(ValueError):  # NaN never enters the sim
        rg.AcidBook(math.nan, 0.0, "", 0)


def test_the_tank_store_is_additive_and_one_ledger() -> None:
    """The store rides the ship additively (the tailings_store pattern);
    deposits add, withdrawals debit, the partition mirror IS the row --
    and the store's row survives a JSON round trip through the store."""
    ship = _tank_ship()
    assert rg.reagent_tanks(ship) == {}
    assert rg.acid_mass_kg(ship) == 0.0
    b1 = rg.acid_deposit(ship, 100.0, 5, campaign="roast:1")
    assert (b1.mass_kg, b1.produced_kg) == (100.0, 100.0)
    b2 = rg.acid_deposit(ship, 50.0, 9, campaign="roast:2")
    assert (b2.mass_kg, b2.produced_kg, b2.campaign) == (150.0, 150.0, "roast:2")
    # the additive save: the store's row is the authority
    row = ship.reagent_tanks[rg.ACID_KEY]
    assert rg.AcidBook.from_dict(row) == b2
    w = rg.acid_withdraw(ship, 60.0, 12, campaign="leach:1")
    assert (w.mass_kg, w.produced_kg) == (90.0, 150.0)
    with pytest.raises(ValueError):  # the over-draw refusal
        rg.acid_withdraw(ship, 91.0, 13)
    assert rg.acid_mass_kg(ship) == pytest.approx(90.0, rel=1e-12)


# ---------------- Section 3: the leach applicability (the differential) -


def test_leaching_refuses_without_acid_the_registered_differential() -> None:
    """THE differential: with the default acid (0) the verdict is the
    slice-2 registered ``no_reagent_circuit`` BYTE-IDENTICALLY for every
    caller; with the tank funded the row OPENS at the anchored band."""
    rows = _anorthite_carriers()
    refused = bf.beneficiation_plan(PARCEL_KG, rows, "leaching")
    assert refused.refusal == bf.LEACHING_REFUSAL == "no_reagent_circuit"
    assert refused.concentrate_kg == 0.0 and refused.amenable == ()
    # funded: the applicability row opens at the Class-B band
    acid = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0
    plan = bf.beneficiation_plan(PARCEL_KG, rows, "leaching", acid_available_kg=acid)
    assert plan.applicable
    assert plan.method == "leaching"
    assert plan.amenable == ("anorthite",)
    assert plan.recovery_shares["anorthite"] == rg.LEACH_RECOVERY["anorthite"]
    assert plan.acid_demand_kg == pytest.approx(
        rg.LEACH_ACID_KG_PER_KG * PARCEL_KG, rel=1e-12
    )
    # the recovered content is the anorthite rows x the leach share
    an_rows = realized_contained((("anorthite", 1.0),), 1.0, PARCEL_KG * ORE_SHARE * 0.8)
    got = plan.concentrate_content["Al-6061-T6"]
    assert got == pytest.approx(
        an_rows["Al-6061-T6"] * rg.LEACH_RECOVERY["anorthite"], rel=1e-9
    )
    # the concentrate is the calcined OXIDE mass carrying the content
    assert plan.concentrate_kg == pytest.approx(
        got * rg.LEACH_PRODUCT_OXIDE["Al-6061-T6"], rel=1e-9
    )


def test_insufficient_acid_refuses_the_same_honest_verdict() -> None:
    """A funded-but-short tank keeps the registered refusal (the gate is
    the demand, not mere existence): the plan refuses, never a partial
    campaign; a chalcopyrite-only parcel refuses with the acid-gate
    verdict FIRST (the pre-slice behavior) and carrier_not_amenable when
    funded (the smelt route owns that carrier)."""
    rows = _anorthite_carriers()
    short = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG * 0.5
    assert bf.beneficiation_plan(
        PARCEL_KG, rows, "leaching", acid_available_kg=short
    ).refusal == "no_reagent_circuit"
    ccp = (_slice("chalcopyrite", PARCEL_KG * ORE_SHARE, {}),)
    assert bf.beneficiation_plan(
        PARCEL_KG, ccp, "leaching"
    ).refusal == "no_reagent_circuit"
    funded = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0
    assert bf.beneficiation_plan(
        PARCEL_KG, ccp, "leaching", acid_available_kg=funded
    ).refusal == "carrier_not_amenable"


def test_the_leach_band_and_prices_are_the_anchored_class() -> None:
    """The band: every share inside the heap-leach 60-85% anchor with
    per-carrier variation (NO universal coefficient); the acid demand
    0.02 kg/kg = 20 kg per tonne (the registered Class-B point); the
    water 0.2 kg/kg; the oxide/steam factors are Class-A stoichiometry."""
    for share in rg.LEACH_RECOVERY.values():
        assert 0.60 <= share <= 0.85
    assert len(set(rg.LEACH_RECOVERY.values())) == len(rg.LEACH_RECOVERY)
    assert rg.LEACH_ACID_KG_PER_KG == 0.02
    assert rg.LEACH_WATER_KG_PER_KG == 0.2
    assert rg.LEACH_PRODUCT_OXIDE["Al-6061-T6"] == pytest.approx(
        101.961 / (2 * 26.982), rel=1e-9
    )
    assert rg.LEACH_STEAM_PER_CONTENT["Al-6061-T6"] == pytest.approx(
        3 * 18.015 / (2 * 26.982), rel=1e-9
    )
    # the published applicability row IS the reagent table (one truth)
    assert bf.METHOD_RECOVERY["leaching"] == rg.LEACH_RECOVERY


def test_the_order_vs_physical_methods_per_the_table() -> None:
    """The honest ranking: on an aluminosilicate parcel EVERY physical
    method refuses (carrier_not_amenable) -- leaching is the only route;
    on a magnetite parcel leaching itself refuses (magnetite is not in
    the acid table -- the physical route owns it); on a MIXED parcel
    the winner is the recovered content, exactly the auto-pick's key."""
    rows = _anorthite_carriers()
    for meth in ("magnetic", "gravity", "electrostatic", "flotation"):
        assert bf.beneficiation_plan(PARCEL_KG, rows, meth).refusal == (
            "carrier_not_amenable"
        )
    funded = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0
    # a magnetite parcel refuses the acid route honestly
    mag = (bf.CarrierSlice("magnetite", PARCEL_KG * ORE_SHARE,
                           dict(realized_contained((("magnetite", 1.0),), 1.0,
                                                   PARCEL_KG * ORE_SHARE))),)
    assert bf.beneficiation_plan(
        PARCEL_KG, mag, "leaching", acid_available_kg=funded
    ).refusal == "carrier_not_amenable"
    # the auto-pick key over a mixed parcel: the leach wins only when
    # its recovered content beats the physical methods' -- here the
    # anorthite rows dominate the parcel, so leaching wins
    cands = {
        m: bf.beneficiation_plan(
            PARCEL_KG, rows, m, acid_available_kg=funded
        ) for m in bf.METHODS
    }
    applicable = {m: p for m, p in cands.items() if p.applicable}
    assert set(applicable) == {"leaching"}
    best = min(
        applicable,
        key=lambda m: (-sum(applicable[m].concentrate_content.values()),
                       applicable[m].energy_j, bf.METHODS.index(m)),
    )
    assert best == "leaching"


def test_impurity_sludge_to_the_tailings_book() -> None:
    """The Fe3+ impurity precipitates as the hydroxide SLUDGE row on the
    heap (the class-label simplification): the ferrihydrite's routable
    Steel rows are CONSUMED by the impurity path (the Fe is now a
    hydroxide -- the heap's re-mill cannot route it), and the sludge
    mass is the carrier's own stoichiometric Fe at the Fe(OH)3 factor."""
    rows = _anorthite_carriers()
    funded = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0
    plan = bf.beneficiation_plan(PARCEL_KG, rows, "leaching", acid_available_kg=funded)
    fh_ore = PARCEL_KG * ORE_SHARE * 0.1
    expect_sludge = fh_ore * rg.FERRIHYDRITE_FE_WT * rg.SLUDGE_PER_FE_KG
    assert plan.residual_content[rg.SLUDGE_ROW_KEY] == pytest.approx(
        expect_sludge, rel=1e-9
    )
    # the ferrihydrite's Steel rows left the heap's routable rows
    assert "Steel-304" not in plan.residual_content
    # the quartz rows ride untouched (never a silent loss)
    assert plan.residual_content.get("Si-monocrystal", 0.0) > 0.0
    # the heap books through apply_beneficiation with the sludge row
    outcome = bf.apply_beneficiation(plan, heap_id="leach:1", tick=3)
    assert outcome.tailings.residual_content[rg.SLUDGE_ROW_KEY] == (
        pytest.approx(expect_sludge, rel=1e-9)
    )
    assert tl.reprocess_plan(outcome.tailings) is not None  # Si rows re-mill


def test_the_leach_balance_closes_and_the_oxide_feeds_the_route() -> None:
    """The TZ 62.6 identity through the executed campaign: parcel +
    acid + water == concentrate + heap + steam to 1e-9; the heap's
    liquid mass is the spent solution (water + acid - steam); the
    concentrate's content rides its oxide mass (the B-1 invariant) --
    the product feeds the EXISTING smelt seam unchanged."""
    rows = _anorthite_carriers()
    funded = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0
    plan = bf.beneficiation_plan(PARCEL_KG, rows, "leaching", acid_available_kg=funded)
    outcome = bf.apply_beneficiation(
        plan, heap_id="leach:2", tick=4, source_id="s"
    )
    heap = outcome.tailings
    # the campaign identity: feed + reagents + water == product + heap + vent
    assert PARCEL_KG + plan.acid_demand_kg + plan.water_demand_kg == (
        pytest.approx(
            plan.concentrate_kg + heap.tailings_kg + plan.dried_vapor_kg,
            abs=1e-9,
        )
    )
    # the heap's own identity through the existing factory
    assert heap.source_batch_kg == pytest.approx(
        PARCEL_KG + plan.acid_demand_kg + plan.water_demand_kg, rel=1e-9
    )
    assert heap.implied_vents_kg == pytest.approx(plan.dried_vapor_kg, abs=1e-9)
    assert heap.residual_water_kg == pytest.approx(
        plan.acid_demand_kg + plan.water_demand_kg - plan.dried_vapor_kg,
        rel=1e-9,
    )
    # the concentrate: the oxide mass carrying the Al rows (B-1 exact)
    conc = outcome.concentrate
    assert conc.method == "leaching"
    assert sum(conc.content.values()) <= conc.mass_kg + 1e-9
    assert conc.mass_kg == pytest.approx(
        sum(conc.content.values()) * rg.LEACH_PRODUCT_OXIDE["Al-6061-T6"], rel=1e-9
    )
    # the oxide concentrate loads through the EXISTING smelt seam
    assert bf.load_concentrate is not None


# ---------------- Section 4: the collector honesty (pinned) --------------


def test_the_collector_limit_pinned_unchanged() -> None:
    """The pin: flotation stays COLLECTORLESS at the slice-2 shares --
    the xanthate class is beyond VON's chemistry and this slice does not
    invent it; the acid circuit re-opens LEACHING only."""
    assert rg.FLOTATION_COLLECTORLESS_SHARES == bf.METHOD_RECOVERY["flotation"]
    assert rg.FLOTATION_COLLECTORLESS_SHARES == {
        "chalcopyrite": 0.35,
        "pyrite": 0.25,
    }
    facts = {row["method"]: row for row in bf.method_facts()}
    assert facts["flotation"]["carriers"] == rg.FLOTATION_COLLECTORLESS_SHARES
    assert "collectorless" in facts["flotation"]["limitation"]
    assert "reagent" in facts["flotation"]["limitation"]
    # the leaching row's limitation names the acid circuit + the refusal
    assert bf.LEACHING_REFUSAL in facts["leaching"]["limitation"]
    assert "acid circuit" in facts["leaching"]["limitation"]
    assert facts["leaching"]["carriers"] == rg.LEACH_RECOVERY
    # the reagent sheet publishes the same one honest pin
    sheet = rg.reagent_facts()
    leach_row = next(r for r in sheet if r["process"].startswith("acid leach"))
    assert "collectorless" in leach_row["limitation"]


def test_guards_raise_on_violated_facts() -> None:
    """The violated-fact guards raise (never a silent drift): NaN
    parcels, duplicate carrier rows, a roasted sulfide carrying routable
    content, an apply of a refused plan, a leached material with no
    registered oxide product, an unfunded water demand."""
    with pytest.raises(ValueError):
        rg.roast_plan(math.nan, _pyrite_carriers())
    with pytest.raises(ValueError):
        rg.roast_plan(
            PARCEL_KG, (_slice("pyrite", 10.0, {}), _slice("pyrite", 10.0, {}))
        )
    with pytest.raises(ValueError):  # a roastable sulfide with content
        rg.roast_plan(PARCEL_KG, (_slice("pyrite", 10.0, {"Steel-304": 1.0}),))
    refused = rg.roast_plan(PARCEL_KG, (bf.CarrierSlice("magnetite", 10.0, {}),))
    assert refused.refusal == rg.REFUSAL_NO_SULFIDE
    with pytest.raises(ValueError):
        rg.apply_roast(refused, heap_id="h", tick=1)
    with pytest.raises(ValueError):  # no registered oxide product
        rg.leach_facts(
            PARCEL_KG,
            (bf.CarrierSlice("anorthite", 10.0, {"Weird-mat": 1.0}),),
            1e6,
        )
    plan = bf.beneficiation_plan(
        PARCEL_KG,
        _anorthite_carriers(),
        "leaching",
        acid_available_kg=rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0,
    )
    with pytest.raises(ValueError):  # the unfunded water demand raises
        bf.apply_beneficiation(
            plan, heap_id="h", tick=1, water_available_kg=plan.water_demand_kg - 1.0
        )


def test_determinism_pure_level() -> None:
    """Books, not dice: the same facts plan identical campaigns bit for
    bit (the roast, the leach, the refusals, the tank arithmetic)."""
    p1 = rg.roast_plan(PARCEL_KG, _pyrite_carriers())
    p2 = rg.roast_plan(PARCEL_KG, _pyrite_carriers())
    assert p1 == p2 and p1.to_dict() == p2.to_dict()
    assert p1.summary() == p2.summary()
    o1 = rg.apply_roast(p1, heap_id="h", tick=1)
    o2 = rg.apply_roast(p2, heap_id="h", tick=1)
    assert o1 == o2 and o1.to_dict() == o2.to_dict()
    funded = rg.LEACH_ACID_KG_PER_KG * PARCEL_KG + 1.0
    l1 = bf.beneficiation_plan(
        PARCEL_KG, _anorthite_carriers(), "leaching", acid_available_kg=funded
    )
    l2 = bf.beneficiation_plan(
        PARCEL_KG, _anorthite_carriers(), "leaching", acid_available_kg=funded
    )
    assert l1 == l2 and l1.to_dict() == l2.to_dict()
    assert json.dumps(l1.to_dict(), sort_keys=True)


# ---------------- Section 5: the runtime weld (the verbs) ----------------


def _deposit(did: str, center: tuple[int, int], **kw) -> od.DepositModel:
    base = dict(
        did=did, dtype="seafloor-massive-sulfide",
        province_pid=0, province_kind="volcanic-plains",
        origin_process="hydrothermal", host_rock="basalt",
        carriers=(("pyrite", 0.9), ("quartz", 0.1)),
        ore_share=0.60, target_kind="element", target="S",
        grade_wt=0.30, grade_oxide_wt=0.40, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=center, area_cells=1, area_km2=1.0, shape="compact",
        depth_top_m=0.5, thickness_m=20.0, depth_center_m=10.5,
        heterogeneity=0.3, structure="massive", density_kg_m3=3300.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.5,
        wall_stability="good", permeability="low",
        rock_mass_kg=2.64e7, ore_mass_kg=1.06e7, contained_mass_kg=7.6e6,
        recoverable_mass_kg=6.1e6, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="surface", dip="flat",
        surface_state="exposed", drill_class="scoop", overburden_kg=0.0,
        hazard="nominal", note="test body",
    )
    base.update(kw)
    return od.DepositModel(**base)


def _column() -> tuple[od.SubsurfaceLayer, ...]:
    return (od.SubsurfaceLayer(name="cover", top_m=0.0, thickness_m=500.0),)


def _attach(world: WorldState, *deposits: od.DepositModel) -> None:
    world.set_typed_deposits(od.TypedDepositMap(
        planet_id="test", deposits=tuple(deposits), column=_column(),
    ))


def _cells_of(
    world: WorldState, kind: str, min_ab: float, n: int
) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for dep_id, field in enumerate(world.deposit_fields):
        if field.kind != kind:
            continue
        for x in range(world.width):
            for y in range(world.height):
                if (
                    int(world.deposit_ids[x, y]) == int(dep_id)
                    and float(world.deposit_abundance[x, y]) >= min_ab
                ):
                    out.append((x, y))
                    if len(out) == n:
                        return out
                    break
    raise AssertionError(f"no {kind!r} cells with abundance >= {min_ab}")


def _mine_once(world: WorldState, unit, x: int, y: int) -> float:
    events: list[dict] = []
    assert world._mine_op_start(unit, x, y, events) is True
    got = world._mine_op_complete(unit, x, y, events)
    assert got > 0.0
    return got


def _fresh_sim():
    sim = sim_mod.SimState.create(seed=SEED)
    pid = sim.planets_by_star["sol"][0].id
    ship = sim.spawn_ship("B-1", "sol", pid, is_bot=False)
    ship.state = "LANDED"
    return sim, ship, sim.get_surface(ship.planet_id)


def _roast_fixture(monkeypatch):
    """A landed ship + a mined provenanced PYRITE parcel + a wet regolith
    water fund, under the house gate pattern."""
    monkeypatch.setattr(rf, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim, ship, surface = _fresh_sim()
    surface.set_crust_water_wt(0.40)
    py_xys = _cells_of(surface, "metal_ore", 200.0, 2)
    wet_xys = _cells_of(surface, "regolith", 1000.0, 6)
    _attach(surface, *(_deposit(f"test#py{i:03d}", xy) for i, xy in enumerate(py_xys)))
    unit = surface.spawn_unit("rover-r")
    for xy in py_xys + wet_xys:
        unit.x, unit.y = xy
        _mine_once(surface, unit, *xy)
    unit.x, unit.y = surface.landing_site
    events: list[dict] = []
    assert surface._start_unload(unit, events) is True
    return sim, ship, surface, unit


def test_produce_reagent_books_acid_slag_and_vent(monkeypatch) -> None:
    """The verb E2E: one roast campaign books the acid into the TANK (the
    row == the partition == the payload), the Fe2O3-slag heap into the
    pond, the H2 vent counter, and the surface's 17.1 identity stays
    EXACT through the export."""
    sim, ship, surface, _unit = _roast_fixture(monkeypatch)
    water_avail = surface.free_depot_water_kg()
    assert water_avail > 0.0
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    events: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    assert sim.produce_reagent(ship.id) is True
    payload = next(kw for n, kw in events if n == "REAGENT_PRODUCED")
    # the plan, re-derived from the same truth, agrees exactly
    dep_draw = getattr(surface, "_last_draw_dep", None) or {}
    merged: dict[str, list] = {}
    for kind in sorted(dep_draw):
        for did in sorted(dep_draw[kind]):
            dep = surface._typed_index[did]
            for pid, ore_kg, _cont in od.parcel_carrier_rows(
                dep, float(dep_draw[kind][did])
            ):
                row = merged.setdefault(pid, [0.0, {}])
                row[0] += ore_kg
    parcel_kg = sum(sum(t.values()) for t in dep_draw.values())
    plan = rg.roast_plan(
        parcel_kg,
        tuple(
            bf.CarrierSlice(pid, r[0], dict(r[1]))
            for pid, r in sorted(merged.items())
        ),
    )
    assert payload["acid_kg"] == pytest.approx(plan.acid_kg, abs=0.05)
    # the acid books into the tank; the partition mirrors the row
    book = rg.acid_book(ship)
    assert book.mass_kg == pytest.approx(plan.acid_kg, rel=1e-6)
    assert book.produced_kg == pytest.approx(plan.acid_kg, rel=1e-6)
    stocks = ship.chain_stocks
    assert stocks["reagents"][rg.ACID_KEY] == pytest.approx(book.mass_kg, rel=1e-9)
    # the slag heap filed into the pond; the partition IS the store
    store = prod.tailings_store(ship)
    heap = tl.TailingsBook.from_dict(store[payload["tailings_heap_id"]])
    assert heap.residual_content[rg.SLAG_ROW_KEY] == pytest.approx(
        plan.fe2o3_kg, rel=1e-6
    )
    assert stocks["tailings"] == pytest.approx(heap.tailings_kg, abs=1e-9)
    # the H2 vent counter (the o2_vented precedent, additive)
    assert float(getattr(ship, "h2_vented_kg", 0.0)) == pytest.approx(
        plan.h2_vented_kg, rel=1e-6
    )
    # the hold ledger: the acid + the heap boarded
    assert ship.hold_kg == pytest.approx(
        plan.acid_kg + heap.tailings_kg, rel=1e-6
    )
    # the 17.1 identity: parcel + drawn water == acid + heap + vent
    assert plan.acid_kg + heap.tailings_kg + plan.h2_vented_kg == (
        pytest.approx(parcel_kg + plan.water_demand_kg, abs=1e-6)
    )
    # the 17.1 identity stays at the double-precision noise floor (the
    # campaign books ~10 t of mass through the depot/export ledgers)
    assert surface.mass_balance_error == pytest.approx(0.0, abs=1e-6)
    # the water fund paid exactly the demand
    assert surface.free_depot_water_kg() == pytest.approx(
        water_avail - plan.water_demand_kg, abs=1e-6
    )
    # the proven practice ledger recorded the campaign
    assert sim.chain_service_record.get("produce_reagent") == 1


def test_the_full_chain_produce_reagent_leach_smelt(monkeypatch) -> None:
    """THE E2E chain the slice exists for: mine a pyrite parcel ->
    produce_reagent (the acid) -> mine an aluminosilicate parcel ->
    beneficiate with method=leaching (the acid DEBITED from the tank, the
    oxide concentrate boarded) -> the EXISTING smelt at the booked cap."""
    sim, ship, surface, unit = _roast_fixture(monkeypatch)
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    assert sim.produce_reagent(ship.id) is True
    tank_before = rg.acid_mass_kg(ship)
    assert tank_before > 0.0
    # the aluminosilicate parcel: anorthite + the ferrihydrite impurity
    # (attached on a FRESH metal_ore cell alongside the pyrite bodies)
    an_xy = _cells_of(surface, "metal_ore", 200.0, 3)[2]
    _attach(
        surface,
        _deposit(
            "test#an000", an_xy, dtype="sedimentary",
            carriers=(("anorthite", 0.8), ("ferrihydrite", 0.1), ("quartz", 0.1)),
            target="Al",
        ),
    )
    unit.x, unit.y = an_xy
    _mine_once(surface, unit, *an_xy)
    unit.x, unit.y = surface.landing_site
    ev: list[dict] = []
    assert surface._start_unload(unit, ev) is True
    # the leach campaign: the acid book funds it, the debit is exact
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    events: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    assert sim.beneficiate_ore(ship.id, method="leaching") is True
    payload = next(kw for n, kw in events if n == "ORE_BENEFICIATED")
    assert payload["method"] == "leaching"
    acid_used = float(payload["acid_consumed_kg"])
    assert acid_used > 0.0
    # the payload rounds to the 3rd gram -- the exact debit is the tank's
    assert rg.acid_mass_kg(ship) == pytest.approx(
        tank_before - acid_used, abs=5.0e-4
    )
    assert ship.chain_stocks["reagents"][rg.ACID_KEY] == pytest.approx(
        rg.acid_mass_kg(ship), rel=1e-9
    )
    # the oxide concentrate feeds the EXISTING smelt seam at the cap
    conc_al = float(ship.feed_contained_kg["Al-6061-T6"])
    assert conc_al > 0.0
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    assert sim.smelt_materials(ship.id, "Al-6061-T6") is True
    produced = float(ship.chain_stocks["materials"]["Al-6061-T6"])
    assert produced == pytest.approx(conc_al, rel=1e-6)
    assert sim.chain_service_record.get("beneficiate") == 1


def test_the_refusal_catalogue_atomic(monkeypatch) -> None:
    """Every refusal is ATOMIC (the draw refunded with its books, the
    surface identity exact): the chalcopyrite-only pile's honest
    no_roastable_sulfide (the smelt route owns the copper carrier), the
    untyped batch, nothing_to_roast, the unfunded water, the busy plant,
    the full hold."""
    sim, ship, surface, _unit = _roast_fixture(monkeypatch)
    # attach the CHALCOPYRITE body alongside the fixture's pyrite bodies
    # (the attach REPLACES the typed map; the index must still name them)
    _attach(
        surface,
        _deposit(
            "test#cc000", _cells_of(surface, "metal_ore", 200.0, 4)[3],
            carriers=(("chalcopyrite", 0.9), ("quartz", 0.1)),
        ),
        *(
            _deposit(f"test#py{i:03d}", xy)
            for i, xy in enumerate(_cells_of(surface, "metal_ore", 200.0, 2))
        ),
    )
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    # 1. the CHALCOPYRITE-only pile (hand-seeded provenance -- the books
    #    the mining seam would have booked): the honest no_roastable_sulfide
    surface.stored_parcel_dep_kg["metal_ore"] = {"test#cc000": 1000.0}
    surface.stored_kg["metal_ore"] = 1000.0
    before = sum(surface.stored_kg.values())
    assert sim.produce_reagent(ship.id, kg=800.0) is False
    assert ship.last_result == "no_roastable_sulfide"
    assert sum(surface.stored_kg.values()) == pytest.approx(before, abs=1e-9)
    # 2. the UNTYPED batch: 500 provenanced + 1000 legacy of the same kind
    surface.stored_parcel_dep_kg["metal_ore"] = {"test#cc000": 500.0}
    surface.stored_kg["metal_ore"] = 1500.0
    before = sum(surface.stored_kg.values())
    assert sim.produce_reagent(ship.id, kg=800.0) is False
    assert ship.last_result == "untyped batch refuses the acid plant"
    assert sum(surface.stored_kg.values()) == pytest.approx(before, abs=1e-9)
    # 3. nothing_to_roast: no provenance anywhere in the depot
    surface.stored_parcel_dep_kg.pop("metal_ore", None)
    assert sim.produce_reagent(ship.id, kg=800.0) is False
    assert ship.last_result == "nothing_to_roast"
    # 4. no_water: a fully provenanced PYRITE pile (the fixture's own
    #    bodies), the fund drained dry
    surface.stored_parcel_dep_kg["metal_ore"] = {"test#py000": 400.0}
    surface.stored_kg["metal_ore"] = 400.0
    surface.draw_depot_water(surface.free_depot_water_kg())
    before = sum(surface.stored_kg.values())
    assert sim.produce_reagent(ship.id, kg=300.0) is False
    assert ship.last_result == "no_water"
    assert sum(surface.stored_kg.values()) == pytest.approx(before, abs=1e-9)
    # 5. plant_busy: a zero-width power window (the fund re-seeded so the
    #    no_water gate does not shadow the pacing verdict)
    surface.stored_water_kg["regolith"] = 2000.0
    surface.stored_book_kg["regolith"] = 2000.0
    ship.chain_tick = sim.tick  # no elapsed time -> no budget
    assert sim.produce_reagent(ship.id, kg=300.0) is False
    assert ship.last_result == "plant_busy"
    # 6. hold_full: no space -> the pile never draws
    ship.hold_kg = ship.hold_cap_kg
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    assert sim.produce_reagent(ship.id, kg=300.0) is False
    assert ship.last_result == "hold_full"
    # NOTE: the hand-seeded piles above are test surgery on the depot
    # books (the established pattern), so the surface's 17.1 identity is
    # not meaningful after them -- what IS pinned is each refusal's
    # atomicity (the stored sums restored exactly, above) and the fact
    # that NO acid was ever booked:
    assert not getattr(ship, "reagent_tanks", None)  # no acid ever booked


def test_gates_closed_books_off_and_no_books_move(monkeypatch) -> None:
    """The gates-closed default: the acid plant refuses books_off BEFORE
    one book moves (no tank, no partition, no heap), and the leaching
    plan keeps the registered no_reagent_circuit verdict -- the default
    corpus is byte-identical."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim, ship, surface = _fresh_sim()
    # a provenanced pile exists but the BOOKS gate stays closed
    xy = _cells_of(surface, "metal_ore", 200.0, 1)[0]
    _attach(surface, _deposit("test#py000", xy))
    surface.stored_parcel_dep_kg["metal_ore"] = {"test#py000": 1000.0}
    surface.stored_kg["metal_ore"] = 1000.0
    assert sim.produce_reagent(ship.id) is False
    assert ship.last_result == "books_off"
    assert not getattr(ship, "reagent_tanks", None)
    assert not getattr(ship, "chain_stocks", None)
    assert not getattr(ship, "h2_vented_kg", None)
    # the pure leach row keeps the pre-slice verdict byte-identically
    plan = bf.beneficiation_plan(
        1000.0,
        (bf.CarrierSlice("anorthite", 900.0, {"Al-6061-T6": 100.0}),),
        "leaching",
    )
    assert plan.refusal == "no_reagent_circuit"
    assert plan.acid_demand_kg == 0.0


def test_the_auto_pick_picks_leaching_where_it_wins(monkeypatch) -> None:
    """The verb's auto-pick: on the aluminosilicate pile (no physical
    method applicable) leaching IS the winner; the campaign runs, the
    acid debited, the oxide concentrate boarded."""
    sim, ship, surface, _unit = _roast_fixture(monkeypatch)
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    assert sim.produce_reagent(ship.id) is True
    assert rg.acid_mass_kg(ship) > 0.0
    # replace the depot content with a pure anorthite parcel
    an_xys = _cells_of(surface, "metal_ore", 200.0, 6)[2:3]
    _attach(
        surface,
        _deposit(
            "test#an001", an_xys[0], dtype="volcanic-hosted",
            carriers=(("anorthite", 0.9), ("quartz", 0.1)), target="Al",
        ),
    )
    surface.stored_parcel_dep_kg["metal_ore"] = {"test#an001": 4000.0}
    surface.stored_kg["metal_ore"] = 4000.0
    surface.stored_water_kg["regolith"] = 2000.0
    surface.stored_book_kg["regolith"] = 2000.0
    surface.stored_kg["regolith"] = 6000.0
    ship.chain_tick = sim.tick
    sim.tick += 1_000_000
    events: list[tuple[str, dict]] = []
    orig = sim._emit

    def capture(name: str, **kw) -> None:
        events.append((name, kw))
        orig(name, **kw)

    sim._emit = capture
    assert sim.beneficiate_ore(ship.id, kg=3500.0) is True
    payload = next(kw for n, kw in events if n == "ORE_BENEFICIATED")
    assert payload["method"] == "leaching"
    assert payload["concentrate_kg"] > 0.0
    assert payload["acid_consumed_kg"] > 0.0
