"""GEO-6: the typed refinery -- deposit composition meets the VON chain.

TZ-PLANETARY-GEOLOGY stage 6 (night 64): the recovery-route table of GEO-3
(``world/ore_deposits.py``) meets ``production.py``/``economy.py``. The
industrial criterion (TZ section 28): the probe can DISCOVER a deposit,
DETERMINE its usefulness, MINE raw material and USE it in the working
production chain -- with the mass and energy balances of the real chain,
never a parallel economy.

What this module owns
---------------------
* The ELEMENT -> VON-MATERIAL routing (TZ section 30): different carriers
  need different processes (oxides != sulfides != hydrates != ices) and the
  target list is the EXISTING ``production.SMELT_E_J_PER_KG`` set -- the
  registered TZ rule "do not automatically extend the final materials
  list" is obeyed: honest production of the materials VON already uses.
* The COMPOSITION BOOKS: the B-1 parcel pattern (canon section 21.3,
  2026-12-49) extended from water to every routable material. A mined
  parcel carries ITS OWN realized content of each VON material; the
  unbooked mass (legacy ore, test seeds, cells outside every typed
  deposit) keeps the body's registered ``CRUST_FRACTION`` -- the
  documented fallback. The books ride cart -> depot -> hold -> feedstock
  -> the smelt seam exactly like the parcel water books do.
* The route PRICING: extraction energy stays the sourced
  ``SMELT_E_J_PER_KG`` band per kg of PRODUCT (V-14, unchanged); the
  route loss is the GEO-3 ``RECOVERY_ROUTES`` share (the demonstrated
  route, never optimism); the STRUCTURAL-water decomposition premium is
  the ONE new Class-B number (see DEHYDRATION_J_PER_KG_H2O).
* The MANDATORY byproducts (TZ 27.3): calcite/natrite calcination vents
  CO2, sulfide roasting vents SO2 -- booked as additive vented counters,
  never a silent discard (the ``o2_vented_kg`` precedent, B-1).

What is deliberately NOT here
-----------------------------
* The B-1 water mechanism is untouched (TZ 29.1): ``parcel_water_wt()``
  and the mass books keep the registered contract; the typed layer only
  RE-BANDS the draw mean for cells inside a typed deposit (the deposit's
  own volatile truth replaces the body-wide mean, the per-cell jitter
  machinery is reused verbatim -- MORE per-parcel variation, never less)
  and adds a companion STRUCTURAL-share book that prices the dehydration
  premium at the seams.
* No new final materials, no new smelt energies, no parallel stock: the
  smelt cap becomes the mix's own realized content; everything else is
  the historical chain, byte-identical with the gate closed.

The gate (VON_TYPED_MINING=1, default 0) is the registered owner-gated
rotation: flipping the default changes what the smelt yields from the
same ore and rotates the economy anchors -- the evidence for the flip is
pinned in tests/test_refinery.py and the night-64 journal; the reserves
mass carrier stays the legacy P1-T05 grid either way (the typed map
labels composition, it never re-roots the minable mass).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

# The gate module-level like PROD_CHAIN (the established flip convention).
TYPED_MINING: bool = os.environ.get("VON_TYPED_MINING", "0") == "1"


def books_active() -> bool:
    """The typed composition books' ACTIVITY predicate (GEO-8, night 66).

    True when EITHER the explicit owner gate VON_TYPED_MINING is open OR
    the whole world is CAUSAL (VON_CAUSAL_GEO -- the P1-T05 grid is
    DERIVED from the typed map there, so every mined cell is typed ground
    by construction and the books must ride). One gate = one consistent
    world: in the derived world the CRUST_FRACTION fallback never engages
    on mined cells. The flag is read LAZILY from core.gates (the
    cross-layer binding -- the layer contract forbids engineering ->
    world imports) so the tests' monkeypatch pattern keeps working on
    BOTH flags.
    """
    from vnp_sim.core import gates

    return bool(TYPED_MINING or gates.CAUSAL_GEO)

# ---------------------------------------------------------------------------
# Section 1. The element routing (TZ section 30: one process per family)
# ---------------------------------------------------------------------------

#: Element -> the VON material whose extraction it feeds. The list is
#: exactly ``production.SMELT_E_J_PER_KG``'s routable subset; an element
#: with no VON product (Na, S, Ca, P, Mg...) books honestly as gangue --
#: an HONEST REGISTERED GAP, not a missing feature (sodium liquor, sulfur,
#: phosphate and magnesia chains have no consumer in the VON economy yet).
#:
#:   Fe -> Steel-304      (magnetite/hematite/native iron DRI-EAF class)
#:   Ti -> Ti-6Al-4V      (ilmenite/rutile Kroll-route class)
#:   Al -> Al-6061-T6     (anorthite/spinel/kaolinite leach class)
#:   Cu -> Copper-C110    (chalcopyrite/native copper)
#:   Si -> Si-monocrystal (quartz/glass carbothermic class)
#:   Cr -> Steel-304      (chromite: the alloy's OWN chromium source --
#:                         304 carries ~18% Cr; crediting the carrier to
#:                         the alloy it feeds is the conservative route)
#:   Ni -> Steel-304      (awaruite: the alloy's OWN nickel source, ~8%)
#:
#: Glass-borosilicate stays on the CRUST_FRACTION fallback for every
#: batch: the borosilicate melt needs a BORON source no carrier carries
#: (B is ~1 ppm crustal) -- the honest gap; the legacy 0.05 remains the
#: registered proxy. SiC-ceramic stays carbon-limited (V-15) -- no
#: carrier maps there either.
ELEMENT_MATERIAL: dict[str, str] = {
    "Fe": "Steel-304",
    "Ti": "Ti-6Al-4V",
    "Al": "Al-6061-T6",
    "Cu": "Copper-C110",
    "Si": "Si-monocrystal",
    "Cr": "Steel-304",
    "Ni": "Steel-304",
}

#: The MANDATORY gas byproduct of a carrier's demonstrated route (TZ 27.3:
#: "CO2 byproduct mandatory" for the calcite route, "SO2 handling
#: mandatory" for sulfide roasting). The gas VENTS (no storage stage in
#: the VON plant yet -- the o2_vented precedent); the counters make the
#: vent a BOOKED fact, never a silent discard.
CARRIER_VENT: dict[str, str] = {
    "calcite": "co2",
    "natrite": "co2",
    "dolomite": "co2",
    "pyrite": "so2",
    "troilite": "so2",
    "chalcopyrite": "so2",
}

#: Class-B: the decomposition energy of MINERAL-BOUND (structural) water,
#: per kg of H2O released. Sourced band:
#:   gypsum -> hemihydrate: 377-420 J per g of rock at 20.9 wt% water =
#:     1.80-2.01 MJ/kg H2O (thermal dehydration of gypsum, Thermochimica
#:     Acta 269:631, 1995; the NIST heat-of-transition cross-check,
#:     J. Research NBS 20:825).
#:   serpentine (antigorite) dehydroxylation: the reaction enthalpy
#:     ~98 kJ/mol at 700 K per formula unit carrying 2 mol H2O =
#:     ~2.72 MJ/kg H2O (Alizadehhesari et al. 2012, Energy & Fuels,
#:     doi:10.1021/ef201360b).
#: The engineering point 2.2 MJ/kg H2O sits mid-band. For scale: the
#: FREE-water thermal duty (ice melt 334 kJ/kg + sensible heat) is
#: ~0.6-0.9 MJ/kg -- mineral-bound water costs ~3x more to liberate.
#: This is the price GEO-3's PHASE_TARGETS registered ("h2o-structural
#: ... costs decomposition energy, priced in GEO-6"): a gypsum deposit
#: is an energy-costly water source next to an ice lens -- exactly the
#: TZ section 31 economics the agent must weigh.
DEHYDRATION_J_PER_KG_H2O = 2.2e6


def vented_gas(pid: str) -> str | None:
    """The mandatory route byproduct gas of a carrier (None = none).

    Layer note: the WORLD-side companions of this table (the carriers'
    targets/recoveries/stoichiometry -- ``route_recovery``,
    ``route_material``, ``realized_contained``, ``route_facts``) live in
    ``world/ore_deposits.py`` (GEO-3's own home; the layer direction runs
    world -> engineering, never the reverse -- tests/test_layer_contracts
    guards it, and the first draft's reverse edges were exactly what it
    caught). They import THIS module's ELEMENT_MATERIAL/CARRIER_VENT
    constants (the process vocabulary) -- the allowed direction.
    """
    return CARRIER_VENT.get(pid)


# ---------------------------------------------------------------------------
# Section 2. The composition books (the B-1 pattern extended to materials)
# ---------------------------------------------------------------------------
#
# Every book below maps AN ORE KIND (cart/depot) or a PILE (hold ore,
# feedstock) to {material: realized kg}. Realized = the stoichiometric
# target content of the carriers PRICED at the demonstrated route share
# (the unrecoverable residue books to gangue up front -- the route's
# honest loss; the stoichiometric content stays derivable from the
# mineralogy for a future re-processing chain). The books are additive
# dicts with empty defaults: absent = the pre-GEO-6 legacy, and the
# fallback keeps CRUST_FRACTION for unbooked mass everywhere.


def gangue_of(contained: Mapping[str, float], booked_kg: float) -> float:
    """The non-product mass of a booked batch (>= 0 by construction)."""
    return max(0.0, float(booked_kg) - sum(float(v) for v in contained.values()))


def mix_contained(
    target: dict[str, float], add: Mapping[str, float]
) -> None:
    """Merge one batch's realized content into a pile's book (mass-weighted
    by construction: each entry is an ABSOLUTE kg riding its own booked
    mass; the merge is a plain sum)."""
    for mat, kg in add.items():
        target[mat] = max(0.0, target.get(mat, 0.0) + max(0.0, float(kg)))


def drain_contained(
    book: dict[str, float], book_kg: float, take_kg: float
) -> dict[str, float]:
    """Drain a book PROPORTIONALLY with a mass take (the B-1
    ``drain_ore_book`` geometry): returns the drawn share's content so the
    caller can carry it to the next container. A no-op on an empty book.

    ``book_kg`` is the booked MASS the table rides (not the whole pile);
    the drawn fraction is ``take_kg / book_kg`` clamped to 1 -- the same
    clamp the water books use.
    """
    if book_kg <= 0.0 or take_kg <= 0.0 or not book:
        return {}
    frac = min(1.0, float(take_kg) / float(book_kg))
    drawn: dict[str, float] = {}
    for mat in sorted(book):
        part = float(book[mat]) * frac
        book[mat] = max(0.0, float(book[mat]) - part)
        if part > 0.0:
            drawn[mat] = drawn.get(mat, 0.0) + part
    # clean the zero rows (the additive-save rule)
    for mat in [m for m, v in book.items() if v <= 1e-12]:
        book.pop(mat, None)
    return drawn


def mix_frac(
    book: Mapping[str, float] | None,
    book_kg: float,
    pile_kg: float,
    material: str,
    fallback_frac: float,
) -> float:
    """The PILE's effective realized fraction of one material (the
    ``hold_ore_water_share`` geometry): the booked mass carries its OWN
    content; the unbooked share keeps the body's registered fallback.
    Empty book/empty pile -> the fallback, bit-identically."""
    if not book or book_kg <= 0.0 or pile_kg <= 0.0:
        return float(fallback_frac)
    unbooked = max(0.0, pile_kg - book_kg)
    eff = (
        float(book.get(material, 0.0)) + unbooked * float(fallback_frac)
    ) / float(pile_kg)
    return max(0.0, min(1.0, eff))


# ---------------------------------------------------------------------------
# Section 3. The seam helpers (refine / smelt / synth; all gated no-ops)
# ---------------------------------------------------------------------------


def refine_move_contained(
    ship: Any,
    batch_kg: float,
    ore_partition_kg: float,
    yield_frac: float,
) -> None:
    """Move the ORE book's drawn share to the FEEDSTOCK book (gated).

    The legacy mass split is untouched (feed = batch * yield_frac; the
    slag leaves the ship as before); only the BOOKS move. The content
    rides the TYPED mass basis (its own book -- never the water book:
    a dry deposit carries metal too); the yield loss is impurity
    removal BY THE CODE'S OWN WORDS -- it eats the drawn GANGUE first;
    only the excess past the gangue bites the drawn content
    proportionally (an over-refined rich ore loses product honestly).
    """
    if not books_active():
        return
    ore_typed_kg = float(getattr(ship, "hold_ore_typed_kg", 0.0) or 0.0)
    if ore_typed_kg <= 0.0 or batch_kg <= 0.0 or ore_partition_kg <= 0.0:
        return
    drawn_frac = min(1.0, float(batch_kg) / float(ore_partition_kg))
    drawn_typed_kg = ore_typed_kg * drawn_frac
    book: dict[str, float] = getattr(ship, "hold_ore_contained_kg", None) or {}
    if not book:
        return
    # the drawn CONTENT is the drawn share of the TYPED basis (the batch
    # draws from the whole ore partition; the typed part of it is
    # drawn_typed_kg -- never batch_kg, which can exceed the whole basis)
    drawn = drain_contained(book, ore_typed_kg, drawn_typed_kg)
    if not drawn:
        return
    ship.hold_ore_contained_kg = book
    ship.hold_ore_typed_kg = max(0.0, ore_typed_kg - drawn_typed_kg)
    # the gangue-first yield loss (the refine removes impurities): the
    # loss share on the drawn typed mass
    drawn_typed_kg = min(drawn_typed_kg, float(batch_kg))
    loss = float(batch_kg) * (1.0 - float(yield_frac)) * (
        drawn_typed_kg / float(batch_kg)
    )
    drawn_gangue = max(0.0, drawn_typed_kg - sum(drawn.values()))
    excess = max(0.0, loss - drawn_gangue)
    total = sum(drawn.values())
    scale = 1.0 if total <= 0.0 else max(0.0, 1.0 - excess / total)
    feed_book = float(getattr(ship, "feed_typed_kg", 0.0) or 0.0)
    feed_cont: dict[str, float] = getattr(ship, "feed_contained_kg", None) or {}
    feed_book = feed_book + max(0.0, drawn_typed_kg - loss)
    mix_contained(feed_cont, {m: v * scale for m, v in drawn.items()})
    ship.feed_typed_kg = feed_book
    ship.feed_contained_kg = feed_cont
    # MFG-1 (night 75, TZ 5.3): the DEPOSIT provenance rides the drawn
    # share into the feedstock book -- the drawn share's per-deposit mass
    # moves ore -> feed proportionally to the drawn fraction, then
    # proportionally to the mass that BECAME feed (the slag's share left
    # the ship; provenance follows the surviving mass). The batches the
    # smelt later creates carry exactly these rows.
    _dep = getattr(ship, "hold_ore_dep_kg", None) or {}
    if _dep:
        drawn_dep = {
            did: v * drawn_frac * float(yield_frac)
            for did, v in sorted(_dep.items())
            if v * drawn_frac * float(yield_frac) > 0.0
        }
        for did, v in drawn_dep.items():
            _dep[did] = max(0.0, float(_dep.get(did, 0.0)) - v)
        for did in [d for d, v in _dep.items() if v <= 1e-12]:
            _dep.pop(did, None)
        fdep = getattr(ship, "feed_dep_kg", None) or {}
        for did, v in sorted(drawn_dep.items()):
            fdep[did] = max(0.0, float(fdep.get(did, 0.0)) + v)
        ship.feed_dep_kg = fdep


def smelt_mix(
    ship: Any,
    feed_kg: float,
    material: str,
    fallback_frac: float,
) -> tuple[float, float]:
    """The feedstock pile's effective fraction of one material (gated read).

    Returns ``(frac_mix, cap_kg)`` where ``cap = feed_kg * frac_mix`` is
    what the pile physically carries of the material at the DEMONSTRATED
    route (the TYPED parcels' booked content + the crust fallback on the
    untyped share). The caller runs the historical mass geometry with
    ``frac_mix`` in place of ``CRUST_FRACTION[material]``; gate closed /
    empty book -> the fallback, the legacy ``smelt_pass`` verbatim.
    """
    book: dict[str, float] = getattr(ship, "feed_contained_kg", None) or {}
    typed_kg = float(getattr(ship, "feed_typed_kg", 0.0) or 0.0)
    frac = mix_frac(book, typed_kg, feed_kg, material, fallback_frac)
    if material == "Glass-borosilicate":
        # GEO-12 slice 2 (TZ 62.9): the booked B2O3 FLUX row extends the
        # glass fraction stoichiometrically (1 kg flux -> 1/0.126 kg of
        # the standard melt), capped by the crustal SILICA ceiling. The
        # branch engages ONLY when the books carry flux mass -- no row,
        # and this is the legacy mix_frac VERBATIM (the 0.05 proxy keeps
        # its registered role, documented Class-C at its definition).
        flux = max(0.0, float(book.get(B2O3_FLUX_KEY, 0.0) or 0.0))
        if flux > 0.0 and feed_kg > 0.0:
            enabled = b2o3_enabled_glass_kg(flux) / float(feed_kg)
            frac = min(GLASS_SILICA_CEILING_WT, frac + enabled)
    return frac, max(0.0, float(feed_kg)) * frac


def smelt_books(
    ship: Any,
    feed_kg: float,
    feed_used_kg: float,
    produced_kg: float,
    material: str,
    slag_kg: float,
    *,
    to_tailings_pond: bool = False,
) -> None:
    """Post-pass composition books for ONE selective extraction (gated).

    ``to_tailings_pond=False`` (the default) keeps the registered
    ledger: the drawn share rides the furnace and RETURNS as tailings
    with its content intact (bitten only by the fused slag share) --
    every existing pin's shape. ``to_tailings_pond=True`` (GEO-12 slice
    2: the seam routes a TYPED pass's tails to the tailings POND, never
    back to the feedstock line) keeps ONLY the undrawn share in the
    live books -- the drawn share's books left with the heap, where the
    per-heap TailingsBook (the seam's book_from_smelt facts) is the one
    authority. Both shapes keep sum(content) <= typed mass EXACTLY.

    The mass ledger is the caller's own (the legacy geometry: feed_used
    drawn, slag overboard, tailings returned). The books: the drawn
    share's OTHER materials ride through the furnace and RETURN as
    tailings with their content intact (bitten only by the fused slag
    share), the PRODUCT's booked contribution leaves the book, the
    untyped share needs no book (the crust fallback is self-contained).

    Exact per-material ledger (d = feed_used/feed the drawn fraction,
    s = survive = 1 - slag/feed_used, p = the product's booked share
    min(book[m]*d, produced)):
        book[m'] <- book[m'] * (1 - d*(1-s))              every material m'
        book[m]  <- book[m]*(1 - d*(1-s)) - p*s          the product
        typed_kg <- typed_kg*(1 - d*(1-s)) - p*s
    The invariant sum(content) <= typed mass holds EXACTLY through the
    pass (the fused bite hits the books the same share it hits the
    mass; the proof is pinned in tests/test_refinery.py). A no-op
    without a book; gate closed -> never called.
    """
    if not books_active():
        return
    book: dict[str, float] = getattr(ship, "feed_contained_kg", None) or {}
    typed_kg = float(getattr(ship, "feed_typed_kg", 0.0) or 0.0)
    if not book or typed_kg <= 0.0 or feed_kg <= 0.0:
        return
    produced = max(0.0, float(produced_kg))
    feed_used = max(0.0, float(feed_used_kg))
    slag = max(0.0, float(slag_kg))
    if feed_used <= 0.0:
        return
    d = min(1.0, feed_used / float(feed_kg))
    s = max(0.0, 1.0 - slag / feed_used)
    prod_booked = min(float(book.get(material, 0.0)) * d, produced)
    if to_tailings_pond:
        # GEO-12 slice 2: the drawn share LEFT the live books with the
        # heap (its per-heap book is the authority; the fused bite and
        # the product's booked contribution both came out of the DRAWN
        # side) -- only the undrawn share stays live.
        keep = max(0.0, 1.0 - d)
        for mat in list(book):
            book[mat] = max(0.0, float(book[mat]) * keep)
        ship.feed_typed_kg = max(0.0, typed_kg * keep)
    else:
        decay = 1.0 - d * (1.0 - s)
        for mat in list(book):
            book[mat] = max(0.0, float(book[mat]) * decay)
        if prod_booked > 0.0:
            book[material] = max(0.0, book.get(material, 0.0) - prod_booked * s)
        ship.feed_typed_kg = max(0.0, typed_kg * decay - prod_booked * s)
    if material == "Glass-borosilicate":
        # GEO-12 slice 2 (TZ 62.9): the drawn B2O3 FLUX share is IN the
        # product -- it leaves the books with the glass (the min-pattern
        # of prod_booked, the same fused-survive bite). A no-op without
        # a flux row (the legacy proxy path).
        flux_used = b2o3_consumed_kg(book, d, produced)
        if flux_used > 0.0:
            left = max(0.0, float(book.get(B2O3_FLUX_KEY, 0.0)) - flux_used * s)
            if left > 1e-12:
                book[B2O3_FLUX_KEY] = left
            else:
                book.pop(B2O3_FLUX_KEY, None)
    # clean the zero rows (the additive-save rule)
    for mat in [m for m, v in book.items() if v <= 1e-12]:
        book.pop(mat, None)
    ship.feed_contained_kg = book


def structural_premium_j_per_kg_h2o(structural_share: float) -> float:
    """The dehydration premium of a water draw (J per kg H2O).

    ``structural_share`` is the fraction of the drawn water that is
    MINERAL-BOUND (the companion book); free ice pays nothing extra here
    (its thermal duty is already in the staged chain's S1 refine stage).
    Returns 0.0 for an unknown (negative/NaN) share -- honest floor.

    The WATER-CLASS generalization (TZ 62.10, Section 5 below) REDUCES
    to this function exactly for the books the sim carries today (free +
    structural only): ``water_class_premium_j_per_kg_h2o`` over
    ``classify_parcel_water(free, struct, temp_c)`` == this value at the
    same structural share -- one mechanism, never two.
    """
    s = float(structural_share)
    if not (0.0 <= s <= 1.0):
        return 0.0
    return s * DEHYDRATION_J_PER_KG_H2O


# ---------------------------------------------------------------------------
# Section 5. The water classes (TZ PART XX 62.10)
# ---------------------------------------------------------------------------
#
# TZ 62.10: "free ice / free liquid / pore water / adsorbed water /
# structural water ... different sources must have different technological
# routes and energy costs" (and water must never appear automatically out
# of the total hydrogen -- the class mix is a FACT the seams read off the
# B-1 books, never a decomposition of an element table). The CLASSES are
# ENGINEERING DATA (the process vocabulary, the route-table precedent);
# the per-parcel CLASS MIX is booked where the water books live:
#
# * FREE water (the B-1 ``hold_ore_water_kg`` book) splits ICE vs LIQUID
#   by the TEMPERATURE gate -- liquid water is claimed ONLY on a measured
#   fact (``temp_c >= 0``); an unknown temperature never classifies
#   liquid (the conservative ice route, the honest floor);
# * STRUCTURAL water (the GEO-6 ``hold_ore_water_struct_kg`` companion)
#   rides the EXISTING dehydration premium -- Section 4's constant, ONE
#   mechanism (no duplicate number below);
# * PORE and ADSORBED water are classes the pre-GEO-12 books never
#   carried: they enter as ADDITIVE facts (default 0 -- today's seams
#   stay byte-identical) and pay their OWN routes on top of the staged
#   chain's flat S2 duty at the seams that draw water.

#: Class-A. The freezing point of pure water at surface pressure (the
#: T-gate of the liquid class; brines depress it -- a registered
#: refinement, never silently assumed).
WATER_FREEZING_POINT_C: float = 0.0

#: Class-B. The ICE-class extraction route (melt + sensible heat to the
#: melt point + handling): the registered 0.3-1 MJ/kg band; point 0.6
#: mid-band. NOTE: the VACUUM route (sublimation, 2.6-2.8 MJ/kg at low
#: temperature -- the NIST latent heats) is priced separately as the
#: DRYING duty (WATER_DRYING_J_PER_KG_H2O): that is what a DRY process
#: pays to drive water OFF, not what extraction pays to collect it.
WATER_CLASS_ICE_J_PER_KG: float = 0.6e6

#: Class-C. The LIQUID-class route: collection/pumping of free liquid
#: water where the T-gate holds (no phase change is paid).
WATER_CLASS_LIQUID_J_PER_KG: float = 0.05e6

#: Class-C. The PORE-class route: filtration / mechanical pressing of
#: grain-bound water (dewatering bands ~0.05-0.3 MJ/kg water).
WATER_CLASS_PORE_J_PER_KG: float = 0.15e6

#: Class-C. The ADSORBED-class route: mild heating to ~100-150 C to
#: desorb surface-bound water (the TGA <150 C band GEO-10 registers).
WATER_CLASS_ADSORBED_J_PER_KG: float = 0.9e6

#: The full class table (J per kg H2O of the class). The STRUCTURAL entry
#: IS Section 4's dehydration constant -- the single mechanism (the class
#: table only NAMES the route the premium always priced).
WATER_CLASS_ENERGY_J_PER_KG: dict[str, float] = {
    "ice": WATER_CLASS_ICE_J_PER_KG,
    "liquid": WATER_CLASS_LIQUID_J_PER_KG,
    "pore": WATER_CLASS_PORE_J_PER_KG,
    "adsorbed": WATER_CLASS_ADSORBED_J_PER_KG,
    "structural": DEHYDRATION_J_PER_KG_H2O,
}

#: Class-A/B. The DRYING duty per kg of water driven OFF a dry-process
#: feed (the electrostatic separator's precondition -- GEO-12 slice 2's
#: beneficiation circuit consumes it): evaporation 2.26 MJ/kg at 100 C
#: (the NIST latent heat) + sensible heat to the boil (~0.42 for cold
#: feed), or sublimation 2.6-2.8 MJ/kg at Mars-like temperatures -- the
#: point 2.6 covers both routes.
WATER_DRYING_J_PER_KG_H2O: float = 2.6e6


def liquid_water_feasible(temp_c: float | None) -> bool:
    """The LIQUID class T-gate (TZ 62.10): free water classifies as
    LIQUID only on a MEASURED fact (``temp_c >= 0 C``); None/unknown is
    the honest refusal -- the conservative ice route."""
    if temp_c is None:
        return False
    return float(temp_c) >= WATER_FREEZING_POINT_C


def classify_parcel_water(
    free_kg: float,
    structural_kg: float,
    temp_c: float | None,
    *,
    pore_kg: float = 0.0,
    adsorbed_kg: float = 0.0,
) -> dict[str, float]:
    """The per-class water masses of ONE parcel (kg, not shares).

    ``free_kg`` splits ICE vs LIQUID by the T-gate (an unknown
    temperature never claims liquid); ``structural_kg`` is the
    mineral-bound companion book; ``pore_kg``/``adsorbed_kg`` are the
    additive finer facts the pre-GEO-12 books never carried (default 0).
    The result keys are exactly the classes with a POSITIVE mass. All
    inputs must be finite non-negative (ValueError otherwise) -- a NaN
    water class never enters the sim.
    """
    free = _water_nonneg("free_kg", free_kg)
    struct = _water_nonneg("structural_kg", structural_kg)
    pore = _water_nonneg("pore_kg", pore_kg)
    ads = _water_nonneg("adsorbed_kg", adsorbed_kg)
    mix: dict[str, float] = {}
    if free > 0.0:
        if liquid_water_feasible(temp_c):
            mix["liquid"] = mix.get("liquid", 0.0) + free
        else:
            mix["ice"] = mix.get("ice", 0.0) + free
    for name, kg in (("pore", pore), ("adsorbed", ads), ("structural", struct)):
        if kg > 0.0:
            mix[name] = mix.get(name, 0.0) + kg
    return mix


def water_extraction_energy_j(class_mix: Mapping[str, float]) -> float:
    """The FULL extraction duty of a class mix (J): the per-class kg x
    per-class route energy sum. This is the DESIGN number (which route
    each class pays); the SEAM premium below is the part the staged
    chain's flat S2 duty does NOT already cover. An unlabelled class key
    raises (an unknown water class is never silently priced at 0)."""
    total = 0.0
    for cls, kg in dict(class_mix or {}).items():
        if cls not in WATER_CLASS_ENERGY_J_PER_KG:
            raise ValueError(
                f"unknown water class {cls!r} -- the class table carries "
                f"{sorted(WATER_CLASS_ENERGY_J_PER_KG)}"
            )
        v = _water_nonneg(f"class_mix[{cls!r}]", kg)
        total += v * WATER_CLASS_ENERGY_J_PER_KG[cls]
    return total


def water_class_premium_j_per_kg_h2o(class_mix: Mapping[str, float]) -> float:
    """The SEAM premium of a drawn water share (J per kg of drawn H2O).

    What the staged chain's flat S2 duty does NOT cover, per class:
    STRUCTURAL pays the dehydration premium (Section 4 -- exactly what
    the binary seam always priced); PORE and ADSORBED pay their own
    routes (classes the flat S2 never covered -- they are neither free
    water nor mineral-bound); ICE and LIQUID pay NOTHING here (the
    registered canon, TZ 29.1: the free-water melt/collection duty rides
    the staged chain's own flat S2 band 0.18-0.72 MJ/kg, which sits
    inside the ice class's own 0.3-1 band -- re-pricing that canon is
    the owner-gated remainder, never a silent change). For the books the
    sim carries today (free + structural only) this REDUCES to
    ``structural_premium_j_per_kg_h2o(struct_share)`` EXACTLY -- the
    pinned reduction (tests/test_beneficiation.py).
    """
    mix = dict(class_mix or {})
    total_kg = sum(float(v) for v in mix.values())
    if total_kg <= 0.0:
        return 0.0
    prem = 0.0
    for cls, e in (
        ("structural", DEHYDRATION_J_PER_KG_H2O),
        ("pore", WATER_CLASS_PORE_J_PER_KG),
        ("adsorbed", WATER_CLASS_ADSORBED_J_PER_KG),
    ):
        prem += max(0.0, float(mix.get(cls, 0.0))) * e
    return prem / total_kg


def ship_water_class_mix(
    ship: Any,
    temp_c: float | None,
    *,
    pore_kg: float = 0.0,
    adsorbed_kg: float = 0.0,
) -> dict[str, float]:
    """The ship's BOOKED water classified (the seams' read).

    The water book (``hold_ore_water_kg``) is the parcel's TOTAL booked
    water; the structural companion (``hold_ore_water_struct_kg``, the
    ``hold_ore_struct_share`` clamp) is its MINERAL-BOUND part; the FREE
    (unbound) mass is the difference -- it splits ICE vs LIQUID by the
    T-gate. The additive pore/adsorbed facts default to 0 (byte-identical
    seams today; the state-side books that will carry them are the
    orchestrator's registered seam -- see the commit message). With the
    pore/adsorbed facts at 0 the seam premium of this mix is EXACTLY the
    binary structural premium (the pinned reduction)."""
    total = max(0.0, float(getattr(ship, "hold_ore_water_kg", 0.0) or 0.0))
    struct = max(0.0, float(getattr(ship, "hold_ore_water_struct_kg", 0.0) or 0.0))
    struct = min(struct, total)
    free = max(0.0, total - struct)
    return classify_parcel_water(
        free, struct, temp_c, pore_kg=pore_kg, adsorbed_kg=adsorbed_kg
    )


def water_class_facts() -> list[dict[str, Any]]:
    """The water-class table as plain facts (the AI layer / the docs).

    ENGINEERING KNOWLEDGE, never planet truth: which water class pays
    which route, at which energy, at which confidence -- the plant's
    spec sheet (the route_facts precedent)."""
    routes = {
        "ice": "melt + sensible heat (the vacuum sublimation route pays "
        "the separate drying duty)",
        "liquid": "collect/pump (the T-gate class)",
        "pore": "filtration / mechanical pressing",
        "adsorbed": "mild heating to 100-150 C (desorption)",
        "structural": "mineral decomposition (the dehydration premium)",
    }
    classes = {
        "ice": "B", "liquid": "C", "pore": "C", "adsorbed": "C",
        "structural": "B",
    }
    return [
        {
            "class": cls,
            "route": routes[cls],
            "extraction_j_per_kg": WATER_CLASS_ENERGY_J_PER_KG[cls],
            "confidence": classes[cls],
            "seam_premium": cls in ("structural", "pore", "adsorbed"),
        }
        for cls in sorted(WATER_CLASS_ENERGY_J_PER_KG)
    ]


def _water_nonneg(name: str, value: float) -> float:
    """Coerce one water mass; refuse NaN/inf/negative inputs."""
    import math

    v = float(value)
    if not math.isfinite(v) or v < 0.0:
        raise ValueError(
            f"{name} must be a finite non-negative mass, got {value!r}"
        )
    return v


# ---------------------------------------------------------------------------
# Section 6. The boron flux of the borosilicate melt (TZ PART XX 62.9)
# ---------------------------------------------------------------------------
#
# TZ 62.9: the borosilicate-glass route ran on the Class-C CRUST_FRACTION
# proxy 0.05 (production.py -- "agglutinates/glass 30-70% in mature soils,
# kept at 0.05", documented ON THE SPOT as the honest gap: B is ~1 ppm
# crustal, so the melt's B2O3 flux has NO geologic carrier in the sim
# today). This section makes the proxy EXTENDABLE without touching it:
#
# * a parcel MAY book its realized B2O3 flux mass as an ADDITIVE ROW of
#   the composition books (``B2O3_FLUX_KEY``) -- it rides the contained
#   table like any row (mass-honest: it is real mass) through every
#   container move, for free;
# * a glass smelt over a booked pile reads the flux row: the B2O3
#   STOICHIOMETRICALLY enables borosilicate glass (the B2O3 share of the
#   standard melt is 12.6 wt%), capped by the crustal SILICA ceiling --
#   the feed physically cannot yield more glass than its silica carries;
# * the drawn flux share is CONSUMED by the pass (it is IN the product),
#   never left in the books;
# * an unbooked share keeps the explicit 0.05 proxy VERBATIM (Class-C,
#   documented at its definition site in production.py) -- no masking.
#
# The GEOLOGIC boron carriers (evaporitic borates -- borax, kurnakovite,
# colemanite, Class-B terrestrial analogs; tourmaline is dispersed and
# non-industrial) are the WORLD side's registered remainder: this module
# owns only the PROCESS vocabulary (the row key, the stoichiometry, the
# ceiling) and the seam that consumes what the books carry.


#: The additive composition-book row of the realized B2O3 flux mass (a
#: FLUX, not a final material -- it never lands in ELEMENT_MATERIAL's
#: values; the re-mill's routable gate ignores it honestly).
B2O3_FLUX_KEY: str = "B2O3-flux"

#: Class-A. The B2O3 share of the standard borosilicate glass 3.3 (the
#: published Schott Duran / Corning Pyrex datasheets: ~80.6 wt% SiO2,
#: ~12.6 wt% B2O3). The stoichiometric cap: 1 kg of booked B2O3 fluxes
#: 1/0.126 kg of glass.
B2O3_IN_BOROSILICATE_WT: float = 0.126

#: Class-B. The SILICA ceiling of a glass melt over ordinary crust: the
#: measured crustal SiO2 band is 40-50 wt% (the lunar-regolith analog the
#: CRUST_FRACTION table itself cites) and the standard melt is ~80 wt%
#: SiO2 -- the feed physically yields at most ~0.50-0.62 kg glass per kg;
#: the engineering point 0.60. However much boron the books carry, glass
#: above this share would mint silica from nothing.
GLASS_SILICA_CEILING_WT: float = 0.60


def b2o3_enabled_glass_kg(b2o3_kg: float) -> float:
    """The glass mass a booked B2O3 flux mass can stoichiometrically
    flux (kg of glass per the 12.6 wt% standard composition)."""
    return max(0.0, float(b2o3_kg)) / B2O3_IN_BOROSILICATE_WT


def b2o3_consumed_kg(
    book: Mapping[str, float] | None,
    drawn_frac: float,
    produced_kg: float,
) -> float:
    """The B2O3 flux mass CONSUMED by one glass pass (kg).

    The min-pattern of the smelt ledger: the drawn share of the booked
    flux row, capped by what the produced glass can physically contain
    (12.6 wt% of the product). Zero when the books carry no flux row --
    the legacy proxy path, byte-identical.
    """
    if not book:
        return 0.0
    have = max(0.0, float(book.get(B2O3_FLUX_KEY, 0.0) or 0.0))
    if have <= 0.0:
        return 0.0
    d = min(1.0, max(0.0, float(drawn_frac)))
    return min(have * d, max(0.0, float(produced_kg)) * B2O3_IN_BOROSILICATE_WT)


# ---------------------------------------------------------------------------
# Section 4. The public engineering knowledge (the process vocabulary)
# ---------------------------------------------------------------------------
# The route FACTS table lives in world/ore_deposits.route_facts() (the
# carriers are GEO-3's vocabulary); this module owns only the PROCESS
# constants the world side reads back (ELEMENT_MATERIAL / CARRIER_VENT
# / the dehydration band) -- the world -> engineering direction.


__all__ = [
    "B2O3_FLUX_KEY",
    "B2O3_IN_BOROSILICATE_WT",
    "CARRIER_VENT",
    "DEHYDRATION_J_PER_KG_H2O",
    "ELEMENT_MATERIAL",
    "GLASS_SILICA_CEILING_WT",
    "TYPED_MINING",
    "WATER_CLASS_ADSORBED_J_PER_KG",
    "WATER_CLASS_ENERGY_J_PER_KG",
    "WATER_CLASS_ICE_J_PER_KG",
    "WATER_CLASS_LIQUID_J_PER_KG",
    "WATER_CLASS_PORE_J_PER_KG",
    "WATER_DRYING_J_PER_KG_H2O",
    "WATER_FREEZING_POINT_C",
    "b2o3_consumed_kg",
    "b2o3_enabled_glass_kg",
    "books_active",
    "classify_parcel_water",
    "drain_contained",
    "gangue_of",
    "liquid_water_feasible",
    "mix_contained",
    "mix_frac",
    "refine_move_contained",
    "ship_water_class_mix",
    "smelt_books",
    "smelt_mix",
    "structural_premium_j_per_kg_h2o",
    "vented_gas",
    "water_class_facts",
    "water_class_premium_j_per_kg_h2o",
    "water_extraction_energy_j",
]
