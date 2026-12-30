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
    return frac, max(0.0, float(feed_kg)) * frac


def smelt_books(
    ship: Any,
    feed_kg: float,
    feed_used_kg: float,
    produced_kg: float,
    material: str,
    slag_kg: float,
) -> None:
    """Post-pass composition books for ONE selective extraction (gated).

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
    decay = 1.0 - d * (1.0 - s)
    prod_booked = min(float(book.get(material, 0.0)) * d, produced)
    for mat in list(book):
        book[mat] = max(0.0, float(book[mat]) * decay)
    if prod_booked > 0.0:
        book[material] = max(0.0, book.get(material, 0.0) - prod_booked * s)
    ship.feed_typed_kg = max(0.0, typed_kg * decay - prod_booked * s)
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
    """
    s = float(structural_share)
    if not (0.0 <= s <= 1.0):
        return 0.0
    return s * DEHYDRATION_J_PER_KG_H2O


# ---------------------------------------------------------------------------
# Section 4. The public engineering knowledge (the process vocabulary)
# ---------------------------------------------------------------------------
# The route FACTS table lives in world/ore_deposits.route_facts() (the
# carriers are GEO-3's vocabulary); this module owns only the PROCESS
# constants the world side reads back (ELEMENT_MATERIAL / CARRIER_VENT
# / the dehydration band) -- the world -> engineering direction.


__all__ = [
    "CARRIER_VENT",
    "DEHYDRATION_J_PER_KG_H2O",
    "ELEMENT_MATERIAL",
    "TYPED_MINING",
    "books_active",
    "drain_contained",
    "gangue_of",
    "mix_contained",
    "mix_frac",
    "refine_move_contained",
    "smelt_books",
    "smelt_mix",
    "structural_premium_j_per_kg_h2o",
    "vented_gas",
]
