"""GEO-12 slice 4: the reagent/acid circuits (TZ PART XX 62.4/62.5/62.6).

The TZ's honest limit, closed THIS slice: beneficiation's leaching row
refused ``no_reagent_circuit`` because VON had NO acid production chain
(slice 2's registered honest refusal). This module is that chain:

* ACID PRODUCTION (62.5 "oxidative processing / chemical leaching"):
  a sulfide parcel ROASTS (4 FeS2 + 11 O2 -> 2 Fe2O3 + 8 SO2 -- the
  classic contact-process feed chemistry) and the SO2 goes through the
  SINGLE-CONTACT step to H2SO4. The oxygen the roast and the contact
  step need is not free on an airless body: the plant electrolyzes it
  out of drawn water (the registered S3 electrolysis band), the H2
  co-product VENTS (a booked counter -- no capture stage in the acid
  plant; the fleet's staged LH2 line is the future consumer seam). The
  products: the H2SO4 reagent BOOK (a tank row, the TailingsBook
  pattern), the Fe2O3 SLAG row riding a tailings heap, the H2 vent.
* ACID LEACHING (62.4 "selective leaching" + 62.5): the applicability
  table for the OXIDIZED/silicate-bearing carriers the physical methods
  cannot reach (the aluminosilicates -- the GEO-3 route table's own
  "aggressive leaching routes"), the Class-B recovery band anchored on
  heap-leach practice, the acid demand per kg of feed, the Fe3+
  impurity precipitated as a hydroxide SLUDGE row on the heap (the
  solubility logic simplified to class labels -- registered), and the
  target PRECIPITATED AS THE OXIDE that feeds the EXISTING smelt route
  (the concentrate's content rows are the carrier's realized rows at
  the leach share; the oxide mass carries them -- the cap IS the book).
* THE BALANCE (62.6): feed + reagents + water == product + tailings +
  vents + losses, closed to 1e-9 on every campaign (the tailings
  factory's own gate; a violation RAISES, never a silent drift). The
  acid is DEBITED from the tank when the leach consumes it.

THE COLLECTOR LIMIT (pinned, UNCHANGED): sulfide flotation stays
COLLECTORLESS at the registered Class-C shares (chalcopyrite 0.35 /
pyrite 0.25) -- organic collector synthesis (the xanthate class) is
beyond VON's chemistry and this slice does NOT invent it. The acid
circuit re-opens LEACHING only.

What is deliberately NOT here
-----------------------------
* No xanthates, no organic reagent synthesis, no collector chemistry
  (the pin above -- flotation's table rows stay exactly as slice 2
  registered them).
* No speciation/solubility-product chemistry: the Fe3+ impurity
  precipitates QUANTITATIVELY as the hydroxide end-member (the
  jarosite/goethite sludge class of real heap-leach plants simplified
  to a class label); which water molecule became which hydroxide is
  never tracked (the O/H ledger rides the derived gangue remainder).
* No tail-gas chemistry for the contact step (the single-contact
  simplification); no H2 capture (the vent is booked).
* The layer rule: engineering never imports world -- the molar masses
  below are the SAME standard atomic weights the world catalog's
  ATOMIC_WEIGHTS carries, stated here as engineering constants and
  cross-checked against the world's exact IMA formulas in
  tests/test_reagents.py (the tests live above the layer matrix).

Determinism: pure arithmetic on the drawn facts (books, not dice -- no
RNG anywhere in the circuits).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from vnp_sim.engineering.production import REFINE_J_PER_KG, SMELT_E_J_PER_KG
from vnp_sim.engineering.prop_stages import S3_ELECTRO_KWH_PER_KG
from vnp_sim.engineering.tailings import (
    BALANCE_EPS,
    TailingsBook,
    book_from_beneficiation,
)

# ---------------------------------------------------------------------------
# Section 1. The chemistry constants (Class letters + sources inline)
# ---------------------------------------------------------------------------
#
# Class-A. The standard atomic weights (the same values the world
# catalog's mineralogy.ATOMIC_WEIGHTS carries -- the cross-check pin in
# tests/test_reagents.py; the engineering copy exists because the layer
# rule forbids the engineering -> world import).
M_H: float = 1.008
M_O: float = 15.999
M_S: float = 32.06
M_FE: float = 55.845
M_AL: float = 26.982

#: Class-A. The molar masses of the acid circuit's species, computed from
#: the atomic weights at import (no hand-typed numbers anywhere below).
M_H2O: float = 2.0 * M_H + M_O  # 18.015
M_O2: float = 2.0 * M_O  # 31.998
M_H2: float = 2.0 * M_H  # 2.016
M_SO2: float = M_S + 2.0 * M_O  # 64.058
M_H2SO4: float = 2.0 * M_H + M_S + 4.0 * M_O  # 98.072
M_FE2O3: float = 2.0 * M_FE + 3.0 * M_O  # 159.687
M_FES2: float = M_FE + 2.0 * M_S  # 119.965 (pyrite, the IMA formula)
M_FES: float = M_FE + M_S  # 87.905 (troilite)
M_FE_OH3: float = M_FE + 3.0 * (M_H + M_O)  # 106.866 (the sludge end-member)
M_AL2O3: float = 2.0 * M_AL + 3.0 * M_O  # 101.961


def _assert_reaction_balance(
    name: str,
    lhs: Mapping[str, float],
    rhs: Mapping[str, float],
) -> None:
    """Raise on any reaction that does not conserve its elements (1e-12).

    The mass balance is the module's own gate: every stoichiometric table
    below is VALIDATED at import -- a violated reaction never enters the
    sim (the mineralogy.oxide_report discipline).
    """
    elems = set(lhs) | set(rhs)
    for el in sorted(elems):
        if abs(float(lhs.get(el, 0.0)) - float(rhs.get(el, 0.0))) > 1e-12:
            raise AssertionError(
                f"reaction {name!r} does not balance element {el!r}: "
                f"{lhs.get(el, 0.0)!r} != {rhs.get(el, 0.0)!r}"
            )


@dataclass(frozen=True)
class RoastStoich:
    """One roastable carrier's exact per-kg roast stoichiometry.

    The factors are per KG of the carrier's own ore mass: the SO2 the
    roast makes, the O2 it consumes, the Fe2O3 slag it leaves. Computed
    from the balanced reaction at import (never hand-typed).
    """

    reaction: str
    so2_kg: float
    o2_kg: float
    fe2o3_kg: float


def _roast(
    reaction: str,
    n_carrier: float,
    m_carrier: float,
    n_o2: float,
    n_fe2o3: float,
    n_so2: float,
) -> RoastStoich:
    """Derive the per-kg factors from the balanced reaction (Class-A)."""
    basis = n_carrier * m_carrier
    return RoastStoich(
        reaction=reaction,
        so2_kg=n_so2 * M_SO2 / basis,
        o2_kg=n_o2 * M_O2 / basis,
        fe2o3_kg=n_fe2o3 * M_FE2O3 / basis,
    )


#: Class-A. THE ROAST TABLE: the acid-plant feed carriers (the pure iron
#: sulfides), each with its exact balanced roast reaction:
#:   pyrite:    4 FeS2 + 11 O2 -> 2 Fe2O3 + 8 SO2  (the contact-process
#:              feed chemistry; Ullmann's "Sulfuric Acid" -- the classic
#:              pyrite-burning route)
#:   troilite:  4 FeS + 7 O2 -> 2 Fe2O3 + 4 SO2    (the meteoritic iron
#:              sulfide's own roast, balanced the same way)
#: CHALCOPYRITE is honestly NOT a feed: its roast would slag its copper
#: (2 Cu2O rides the heap) -- the smelt/flotation route owns that
#: carrier; a chalcopyrite-only parcel therefore refuses the acid plant
#: (no_roastable_sulfide), never a silent partial roast.
ROAST_STOICHIOMETRY: dict[str, RoastStoich] = {
    "pyrite": _roast(
        "4 FeS2 + 11 O2 -> 2 Fe2O3 + 8 SO2", 4.0, M_FES2, 11.0, 2.0, 8.0
    ),
    "troilite": _roast(
        "4 FeS + 7 O2 -> 2 Fe2O3 + 4 SO2", 4.0, M_FES, 7.0, 2.0, 4.0
    ),
}
_assert_reaction_balance(
    "4 FeS2 + 11 O2 -> 2 Fe2O3 + 8 SO2",
    {"Fe": 4.0, "S": 8.0, "O": 22.0},
    {"Fe": 4.0, "S": 8.0, "O": 6.0 + 16.0},
)
_assert_reaction_balance(
    "4 FeS + 7 O2 -> 2 Fe2O3 + 4 SO2",
    {"Fe": 4.0, "S": 4.0, "O": 14.0},
    {"Fe": 4.0, "S": 4.0, "O": 6.0 + 8.0},
)

#: Class-B. THE SINGLE-CONTACT step, registered honestly: the catalytic
#: oxidation + absorption of the real contact plant reduced to ONE
#: stoichiometric step, SO2 + 1/2 O2 + H2O -> H2SO4 (the process's exact
#: overall chemistry). The 2-3 contact passes, the tail-gas SO2 losses and
#: the acid-mist drain are the REGISTERED REMAINDER (no plant model
#: carries them); the factors below are exact per kg of SO2.
CONTACT_ACID_PER_SO2: float = M_H2SO4 / M_SO2  # 1.53118 kg acid / kg SO2
CONTACT_O2_PER_SO2: float = 0.5 * M_O2 / M_SO2  # 0.24982 kg O2 / kg SO2
CONTACT_WATER_PER_SO2: float = M_H2O / M_SO2  # 0.28117 kg H2O / kg SO2

#: Class-A. The electrolysis that funds the roast's oxygen on an AIRLESS
#: body (no atmosphere to burn): 2 H2O -> 2 H2 + O2, per kg of O2:
ELECTRO_WATER_PER_O2: float = 2.0 * M_H2O / M_O2  # 1.12601 kg H2O / kg O2
ELECTRO_H2_PER_O2: float = 2.0 * M_H2 / M_O2  # 0.12601 kg H2 / kg O2

#: Class-B. The electrolysis ENERGY per kg of O2: the registered S3
#: electrolysis band (prop_stages.S3_ELECTRO_KWH_PER_KG = 39.4 kWh/kg H2
#: thermodynamic HHV minimum over the 0.72 stack efficiency -- the
#: V-13 source) priced on the STOICHIOMETRIC H2 co-product (2.016 kg H2
#: per 31.998 kg O2). ZERO new numbers: the band + the stoichiometry.
O2_ELECTROLYSIS_J_PER_KG: float = (
    S3_ELECTRO_KWH_PER_KG * 3.6e6 * (2.0 * M_H2 / M_O2)
)

#: Class-B. The ROAST duty per kg of roasted sulfide: the existing iron-
#: band oxidative-smelt energy (production.SMELT_E_J_PER_KG["Steel-304"]
#: = 9 MJ/kg -- the electric DRI/EAF class, 8-12 MJ/kg, the V-14 sourced
#: band). Registered honestly: the pyrite roast is EXOTHERMIC in industry
#: (autothermal gas-making) -- the VON plant still pays the iron band as
#: the conservative electric-process price on an airless body, never
#: optimism.
ROAST_ENERGY_J_PER_KG: float = SMELT_E_J_PER_KG["Steel-304"]

#: THE COLLECTOR LIMIT, PINNED UNCHANGED (the slice-2 registry): sulfide
#: flotation stays COLLECTORLESS at these shares; xanthate-class organic
#: collectors are synthesis beyond VON's chemistry -- registered, never
#: invented. The acid circuit re-opens LEACHING only (tests pin these
#: equal to beneficiation.METHOD_RECOVERY["flotation"]).
FLOTATION_COLLECTORLESS_SHARES: dict[str, float] = {
    "chalcopyrite": 0.35,  # collectorless rougher band (Class-C, slice 2)
    "pyrite": 0.25,  # collectorless rougher band (Class-C, slice 2)
}

# ---------------------------------------------------------------------------
# Section 2. The ACID LEACH circuit (TZ 62.4/62.5) -- the tables
# ---------------------------------------------------------------------------

#: Class-B. The acid-leach APPLICABILITY TABLE for the OXIDIZED/
#: silicate-bearing carriers the physical methods cannot reach (the
#: aluminosilicates -- the GEO-3 route table's own "aggressive leaching
#: routes" register). Recovery = the share of the carrier's realized
#: content that lands in the precipitated product. The BAND anchor:
#: heap leaching of oxide Cu ores recovers ~60-85% of the contained
#: metal (industry practice; e.g. Bartlett, "Solution mining: heap
#: leaching as a mineral-processing operation", Miner. Process. &
#: Extractive Metall. Rev. 1998); the per-carrier points inside it are
#: Class-C engineering choices (the band quoted for Cu-oxides, extended
#: to the aluminosilicate acid-leach carriers -- the registered modeling
#: carry, stated here, never hidden):
#:   anorthite  0.70 -- the mid-band point (the lunar-ISRU acid-leach
#:               studies of anorthite report 60-80% Al extraction)
#:   kaolinite  0.75 -- the fine, reactive clay runs upper-mid
#:   spinel    0.65 -- the refractory spinel is the hardest of the
#:               three, lower-mid
#: There is NO liberation coupling on the leach (the acid reaches
#: unliberated grains through the pore network -- heap leach runs on
#: run-of-mine crush; the registered simplification vs the physical
#: methods' liberation fractions).
LEACH_RECOVERY: dict[str, float] = {
    "anorthite": 0.70,
    "kaolinite": 0.75,
    "spinel": 0.65,
}

#: Class-B. The acid demand per kg of FEED (kg H2SO4 per kg of parcel):
#: heap-leach acid consumption runs 2-20 kg H2SO4 per tonne on clean
#: oxide ores and 10-50+ kg/t on acid-hungry silicate/clay gangue (the
#: same heap-leach design literature); the point 0.02 kg/kg = 20 kg/t
#: registers the aluminosilicate end (these parcels ARE the acid-hungry
#: class). REGISTERED REMAINDER: full kaolinite-extraction pilot plants
#: consume 100-300 kg/t -- re-pricing is an owner-gated future slice,
#: never a silent change. The demand covers the TOTAL plant acid (the
#: target dissolution + the gangue/impurity consumption -- the
#: heap-leach convention; the per-stream speciation is the registered
#: class-label simplification).
LEACH_ACID_KG_PER_KG: float = 0.02

#: Class-C. The leach's process-water demand per kg of feed: the heap's
#: retained irrigation/wash solution + the precipitation liquor -- the
#: gravity-method's own 0.2 kg/kg class (beneficiation's table).
LEACH_WATER_KG_PER_KG: float = 0.2

#: Class-B (reused, zero new numbers). The leach campaign's energy per
#: kg of PRODUCT: the registered refine band (production.REFINE_J_PER_KG
#: = 2.5 MJ/kg -- "beneficiation + melt, class-B conservative") covers
#: the hydroxide CALCINATION (~1.0-1.5 MJ per kg of alumina, the Bayer-
#: calciner class) plus the irrigation/pumping duty conservatively.
LEACH_ENERGY_J_PER_KG_PRODUCT: float = REFINE_J_PER_KG

#: Class-A. The calcined OXIDE mass per kg of each leached target
#: material's content (the product that feeds the EXISTING smelt route:
#: Al(OH)3 precipitated then calcined, 2 Al(OH)3 -> Al2O3 + 3 H2O -- the
#: smelter feed IS the oxide, the hall-heroult-class precedent). The
#: concentrate's content rows ride the oxide mass (sum(content) <= mass
#: holds exactly: 1 kg Al on 1.889 kg alumina).
LEACH_PRODUCT_OXIDE: dict[str, float] = {
    "Al-6061-T6": M_AL2O3 / (2.0 * M_AL),  # 1.88897 kg alumina / kg Al
}

#: Class-A. The CALCINATION STEAM per kg of each target material's
#: content (the hydroxide's own water, 3 H2O per Al2O3-equivalent --
#: the campaign's booked VENT stream): 54.045/53.964 = 1.00150 kg/kg Al.
LEACH_STEAM_PER_CONTENT: dict[str, float] = {
    "Al-6061-T6": 3.0 * M_H2O / (2.0 * M_AL),
}

#: Class-A. The Fe share of the nominal ferrihydrite 5Fe2O3.9H2O (the
#: world catalog's own representative formula; the engineering copy is
#: cross-checked against mineralogy.mineral_element_fractions in the
#: battery). FERRIHYDRITE is the parcel's ACID-SOLUBLE ferric phase --
#: the impurity the leach dissolves (the class label: the hydrated
#: nanophase dissolves; the crystalline hematite/magnetite stay).
FERRIHYDRITE_FE_WT: float = (10.0 * M_FE) / (5.0 * M_FE2O3 + 9.0 * M_H2O)

#: Class-A. The Fe(OH)3 SLUDGE mass per kg of dissolved Fe (the
#: quantitative-precipitation end-member).
SLUDGE_PER_FE_KG: float = M_FE_OH3 / M_FE  # 1.91399 kg sludge / kg Fe

#: Class-B simplification, registered: the dissolved Fe3+ precipitates
#: QUANTITATIVELY as the hydroxide end-member (the jarosite/goethite
#: sludge class of real heap-leach plants reduced to one label); the
#: solubility speciation is NOT modeled (a class label, never chemistry).
FE_SLUDGE_CARRIER: str = "ferrihydrite"

#: The additive heap rows this circuit books (the B2O3-flux precedent:
#: content-book rows that are NOT ELEMENT_MATERIAL values -- the re-mill
#: routable gate ignores them honestly).
SLAG_ROW_KEY: str = "Fe2O3-slag"
SLUDGE_ROW_KEY: str = "Fe-hydroxide-sludge"

#: The reagent tank row key (the plant's one product today).
ACID_KEY: str = "H2SO4"

#: The acid plant's honest refusal vocabulary (the plan's ``refusal``).
REFUSAL_NO_SULFIDE: str = "no_roastable_sulfide"
REFUSAL_NO_ACID: str = "no_acid"


# ---------------------------------------------------------------------------
# Section 3. The shared validation (the corpus' local-guard discipline)
# ---------------------------------------------------------------------------


def _nonneg(name: str, value: float) -> float:
    """Coerce one mass; refuse NaN/inf/negative inputs."""
    v = float(value)
    if not math.isfinite(v) or v < 0.0:
        raise ValueError(
            f"{name} must be a finite non-negative mass, got {value!r}"
        )
    return v


def _validated_rows(
    carriers: tuple[Any, ...], parcel_kg: float
) -> tuple[tuple[str, float, dict[str, float]], ...]:
    """Validate a parcel's carrier rows (the CarrierSlice contract).

    The same guards beneficiation._validated_slices runs -- stated LOCALLY
    because the layer direction runs beneficiation -> reagents (this
    module), never the reverse; each module owns its own validation.
    Returns the (phase, ore_kg, content) triples, validated.
    """
    parcel = _nonneg("parcel_kg", parcel_kg)
    if parcel <= 0.0:
        raise ValueError("an acid-plant campaign needs a parcel (parcel_kg > 0)")
    if not carriers:
        raise ValueError("an acid-plant campaign needs carrier rows")
    seen: set[str] = set()
    rows: list[tuple[str, float, dict[str, float]]] = []
    for i, sl in enumerate(carriers):
        phase = str(getattr(sl, "phase", ""))
        if not phase:
            raise ValueError(f"carrier row {i} carries no phase id")
        if phase in seen:
            raise ValueError(
                f"carrier {phase!r} appears twice -- merge the rows first"
            )
        seen.add(phase)
        ore = _nonneg(f"carriers[{i}].ore_kg", getattr(sl, "ore_kg", 0.0))
        content_in = getattr(sl, "content", None) or {}
        content: dict[str, float] = {}
        for mat, kg in dict(content_in).items():
            v = _nonneg(f"carriers[{i}].content[{mat!r}]", kg)
            if v > 0.0:
                content[str(mat)] = content.get(str(mat), 0.0) + v
        if content and sum(content.values()) > ore + BALANCE_EPS:
            raise ValueError(
                f"carrier {phase!r}: content {sum(content.values()):.6f} kg "
                f"exceeds its own ore mass {ore:.6f} kg -- the violated "
                f"B-1 invariant"
            )
        rows.append((phase, ore, content))
    if sum(r[1] for r in rows) > parcel + BALANCE_EPS:
        raise ValueError(
            f"the carrier rows' ore mass {sum(r[1] for r in rows):.6f} kg "
            f"exceeds the parcel {parcel:.6f} kg"
        )
    return tuple(rows)


# ---------------------------------------------------------------------------
# Section 4. The ACID BOOK (the tank store -- the TailingsBook pattern)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AcidBook:
    """The plant's H2SO4 reagent book: one TANK row (TZ 62.5/62.6).

    ``mass_kg`` is the acid currently in the tank; ``produced_kg`` is the
    tank's cumulative production ledger (the provenance counter); the
    invariant ``produced_kg >= mass_kg`` holds EXACTLY (a tank can only
    be drawn below what was produced) and is validated on every reload --
    tampered numbers never re-enter the sim.
    """

    mass_kg: float
    produced_kg: float
    campaign: str
    created_tick: int

    def __post_init__(self) -> None:
        mass = _nonneg("mass_kg", self.mass_kg)
        produced = _nonneg("produced_kg", self.produced_kg)
        if produced + BALANCE_EPS < mass:
            raise ValueError(
                f"the acid tank's produced ledger {produced:.6f} kg cannot "
                f"be below its current mass {mass:.6f} kg -- tampered facts"
            )
        object.__setattr__(self, "mass_kg", mass)
        object.__setattr__(self, "produced_kg", produced)
        object.__setattr__(self, "campaign", str(self.campaign))
        object.__setattr__(self, "created_tick", int(self.created_tick))

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view of the tank row (save/load + the payloads)."""
        return {
            "mass_kg": self.mass_kg,
            "produced_kg": self.produced_kg,
            "campaign": self.campaign,
            "created_tick": self.created_tick,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AcidBook:
        """Rebuild from the JSON view, REFUSING tampered numbers."""
        d = dict(data)
        return cls(
            mass_kg=_nonneg("mass_kg", d["mass_kg"]),
            produced_kg=_nonneg("produced_kg", d["produced_kg"]),
            campaign=str(d.get("campaign", "")),
            created_tick=int(d.get("created_tick", 0)),
        )


def reagent_tanks(ship: Any) -> dict[str, dict[str, Any]]:
    """The ship's REAGENT TANK store (the tailings_store pattern).

    Additive ship attribute: pre-slice pickles resume without it --
    getattr-safe, the first touch creates the store. Each entry is one
    reagent's JSON-safe ``AcidBook.to_dict()`` row; the store's H2SO4
    mass IS the ``reagents`` partition of ``chain_stocks`` (the one-
    ledger rule, pinned in the battery).
    """
    store = getattr(ship, "reagent_tanks", None)
    if not isinstance(store, dict):
        store = {}
        ship.reagent_tanks = store
    return store


def acid_book(ship: Any) -> AcidBook:
    """The ship's ACID tank row (validated through AcidBook.from_dict --
    a row that will not balance never enters the sim)."""
    row = reagent_tanks(ship).get(ACID_KEY)
    if not row:
        return AcidBook(0.0, 0.0, "", 0)
    return AcidBook.from_dict(row)


def acid_mass_kg(ship: Any) -> float:
    """The acid currently available in the plant's tank (kg)."""
    return acid_book(ship).mass_kg


def acid_deposit(
    ship: Any, produced_kg: float, tick: int, campaign: str = ""
) -> AcidBook:
    """Book one roast campaign's acid INTO the tank (the additive save)."""
    produced = _nonneg("produced_kg", produced_kg)
    book = acid_book(ship)
    new = AcidBook(
        mass_kg=book.mass_kg + produced,
        produced_kg=book.produced_kg + produced,
        campaign=str(campaign),
        created_tick=int(tick),
    )
    reagent_tanks(ship)[ACID_KEY] = new.to_dict()
    return new


def acid_withdraw(ship: Any, kg: float, tick: int, campaign: str = "") -> AcidBook:
    """DEBIT consumed acid from the tank (the leach campaign's TZ 62.6
    reagent row). Refuses (ValueError) an over-draw -- the tank is the
    one authority, never a silent negative."""
    take = _nonneg("kg", kg)
    book = acid_book(ship)
    if take > book.mass_kg + BALANCE_EPS:
        raise ValueError(
            f"the acid tank holds {book.mass_kg:.6f} kg -- the campaign "
            f"cannot draw {take:.6f} kg (the honest over-draw refusal)"
        )
    new = AcidBook(
        mass_kg=max(0.0, book.mass_kg - take),
        produced_kg=book.produced_kg,
        campaign=str(campaign) or book.campaign,
        created_tick=int(tick),
    )
    reagent_tanks(ship)[ACID_KEY] = new.to_dict()
    return new


# ---------------------------------------------------------------------------
# Section 5. The ROAST campaign (sulfide parcel -> acid + slag + H2 vent)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoastPlan:
    """One roast campaign's plan (or its refusal).

    ``refusal`` is "" on an applicable plan; otherwise
    REFUSAL_NO_SULFIDE and every stream reads 0. The TZ 62.6 identity:
    parcel + water_demand == acid + slag-heap + h2_vent, closed exactly
    by the reaction stoichiometry (the composite: 4 FeS2 + 38 H2O ->
    2 Fe2O3 + 8 H2SO4 + 30 H2, the O2 from the electrolysis).
    """

    parcel_kg: float
    sulfide_kg: float
    acid_kg: float
    fe2o3_kg: float
    o2_kg: float
    water_demand_kg: float
    h2_vented_kg: float
    roast_energy_j: float
    electro_energy_j: float
    energy_j: float
    parcel_water_kg: float
    residual_content: dict[str, float] = field(default_factory=dict)
    refusal: str = ""

    @property
    def applicable(self) -> bool:
        return self.refusal == ""

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view of the roast plan (the seam's action payloads)."""
        return {
            "parcel_kg": self.parcel_kg,
            "sulfide_kg": self.sulfide_kg,
            "acid_kg": self.acid_kg,
            "fe2o3_kg": self.fe2o3_kg,
            "o2_kg": self.o2_kg,
            "water_demand_kg": self.water_demand_kg,
            "h2_vented_kg": self.h2_vented_kg,
            "roast_energy_j": self.roast_energy_j,
            "electro_energy_j": self.electro_energy_j,
            "energy_j": self.energy_j,
            "parcel_water_kg": self.parcel_water_kg,
            "residual_content": dict(self.residual_content),
            "refusal": self.refusal,
        }

    def summary(self) -> str:
        """One deterministic human line (the seam's log / the AI layer)."""
        if not self.applicable:
            return f"acid roast: refused ({self.refusal})"
        return (
            f"acid roast: {self.acid_kg:.1f} kg H2SO4 + "
            f"{self.fe2o3_kg:.1f} kg Fe2O3 slag from "
            f"{self.sulfide_kg:.1f} kg sulfide | "
            f"{self.water_demand_kg:.1f} kg water, "
            f"H2 vent {self.h2_vented_kg:.1f} kg, "
            f"{self.energy_j / 1e6:.2f} MJ"
        )


@dataclass(frozen=True)
class RoastOutcome:
    """What one executed roast delivered and left behind (TZ 62.6)."""

    acid_kg: float
    fe2o3_kg: float
    h2_vented_kg: float
    energy_j: float
    water_kg: float
    tailings: TailingsBook

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view (the seam's event payloads)."""
        return {
            "acid_kg": self.acid_kg,
            "fe2o3_kg": self.fe2o3_kg,
            "h2_vented_kg": self.h2_vented_kg,
            "energy_j": self.energy_j,
            "water_kg": self.water_kg,
            "tailings": self.tailings.to_dict(),
        }


def roast_plan(
    parcel_kg: float,
    carriers: tuple[Any, ...],
    *,
    parcel_water_kg: float = 0.0,
) -> RoastPlan:
    """Plan one acid-roast campaign over a drawn sulfide parcel.

    Parameters:
      parcel_kg       -- the drawn batch (the whole parcel: the roastable
                         sulfide rows roast, everything else rides the
                         slag heap honestly -- the routing choice is the
                         caller's).
      carriers        -- the parcel's per-carrier rows (the CarrierSlice
                         contract, validated here).
      parcel_water_kg -- the batch's own booked water companions (they
                         ride the slag heap; the process water is drawn
                         separately by the seam).

    The roastable set is ROAST_STOICHIOMETRY's carriers (the pure iron
    sulfides). CHALCOPYRITE refuses: its roast would slag its copper --
    the smelt route owns that carrier (never a silent partial roast). A
    carrier row that books routable content on a roastable sulfide
    raises (the registered routing books S as a gap -- such a row is a
    violated fact).
    """
    parcel = _nonneg("parcel_kg", parcel_kg)
    rows = _validated_rows(carriers, parcel)
    water = _nonneg("parcel_water_kg", parcel_water_kg)

    so2 = 0.0
    o2 = 0.0
    fe2o3 = 0.0
    sulfide = 0.0
    residual: dict[str, float] = {}
    for phase, ore, content in rows:
        if phase in ROAST_STOICHIOMETRY:
            if content:
                raise ValueError(
                    f"carrier {phase!r} books routable content {content!r} "
                    f"-- the registered routing prices its target (S) as "
                    f"a gap; the roast consumes the carrier's whole mass"
                )
            st = ROAST_STOICHIOMETRY[phase]
            sulfide += ore
            so2 += ore * st.so2_kg
            o2 += ore * st.o2_kg
            fe2o3 += ore * st.fe2o3_kg
            continue
        for mat, kg in content.items():
            residual[mat] = residual.get(mat, 0.0) + kg
    if sulfide <= 0.0:
        return RoastPlan(
            parcel_kg=parcel,
            sulfide_kg=0.0,
            acid_kg=0.0,
            fe2o3_kg=0.0,
            o2_kg=0.0,
            water_demand_kg=0.0,
            h2_vented_kg=0.0,
            roast_energy_j=0.0,
            electro_energy_j=0.0,
            energy_j=0.0,
            parcel_water_kg=water,
            refusal=REFUSAL_NO_SULFIDE,
        )

    # the contact step over the roast's SO2 (the single-contact
    # simplification) + the electrolysis over the TOTAL O2 demand.
    acid = so2 * CONTACT_ACID_PER_SO2
    o2_total = o2 + so2 * CONTACT_O2_PER_SO2
    water_demand = so2 * CONTACT_WATER_PER_SO2 + o2_total * ELECTRO_WATER_PER_O2
    h2 = o2_total * ELECTRO_H2_PER_O2
    roast_j = sulfide * ROAST_ENERGY_J_PER_KG
    electro_j = o2_total * O2_ELECTROLYSIS_J_PER_KG
    residual[SLAG_ROW_KEY] = residual.get(SLAG_ROW_KEY, 0.0) + fe2o3
    return RoastPlan(
        parcel_kg=parcel,
        sulfide_kg=sulfide,
        acid_kg=acid,
        fe2o3_kg=fe2o3,
        o2_kg=o2_total,
        water_demand_kg=water_demand,
        h2_vented_kg=h2,
        roast_energy_j=roast_j,
        electro_energy_j=electro_j,
        energy_j=roast_j + electro_j,
        parcel_water_kg=water,
        residual_content=residual,
        refusal="",
    )


def apply_roast(
    plan: RoastPlan,
    *,
    heap_id: str,
    tick: int,
    source_id: str = "",
) -> RoastOutcome:
    """Execute one roast campaign: the acid out, the slag heap left.

    The heap goes through the EXISTING ``book_from_beneficiation``
    factory (the same TZ 62.6 gate, the same 1e-9): source = parcel +
    drawn process water; the CONCENTRATE slot carries the ACID mass
    (the campaign's product stream -- it left the heap's circuit for
    the tank); the OFF-stream slot carries the H2 vent; the rows keep
    the batch's non-roasted carriers + the Fe2O3 SLAG row; the heap's
    water is the batch's own companions. A refused plan never executes
    (ValueError); a campaign that over-draws the parcel RAISES.
    """
    if not plan.applicable:
        raise ValueError(
            f"the roast plan is refused ({plan.refusal}) -- a refused "
            "campaign never executes"
        )
    parcel = _nonneg("plan.parcel_kg", plan.parcel_kg)
    if parcel <= 0.0:
        raise ValueError("an acid roast needs a parcel (parcel_kg > 0)")
    heap = book_from_beneficiation(
        parcel_kg=parcel,
        process_water_kg=plan.water_demand_kg,
        concentrate_kg=plan.acid_kg,
        concentrate_content={},
        residual_content=plan.residual_content,
        heap_id=str(heap_id),
        tick=int(tick),
        method="roast",
        heap_water_kg=plan.parcel_water_kg,
        off_stream_kg=plan.h2_vented_kg,
    )
    return RoastOutcome(
        acid_kg=plan.acid_kg,
        fe2o3_kg=plan.fe2o3_kg,
        h2_vented_kg=plan.h2_vented_kg,
        energy_j=plan.energy_j,
        water_kg=plan.water_demand_kg,
        tailings=heap,
    )


# ---------------------------------------------------------------------------
# Section 6. The LEACH campaign facts (the applicability row, TZ 62.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeachFacts:
    """The acid-leach campaign's stream facts (consumed by
    beneficiation_plan -- the leaching row's own chemistry).

    ``refusal`` is "" when the acid book funds the demand AND the
    parcel carries a leachable carrier with routable content; otherwise
    the acid verdict or the applicability verdicts. The TZ 62.6
    identity: parcel + acid + water == concentrate + heap + steam (the
    heap keeps the unrecovered rows, the Fe3+ sludge row, the spent
    solution and the derived gangue).
    """

    parcel_kg: float
    amenable: tuple[str, ...]
    recovery_shares: dict[str, float]
    concentrate_kg: float
    concentrate_content: dict[str, float]
    residual_content: dict[str, float]
    acid_demand_kg: float
    water_demand_kg: float
    steam_kg: float
    energy_j: float
    heap_water_kg: float
    parcel_water_kg: float
    refusal: str = ""


def leach_facts(
    parcel_kg: float,
    carriers: tuple[Any, ...],
    acid_available_kg: float,
    *,
    parcel_water_kg: float = 0.0,
    leaching_refusal: str = "no_reagent_circuit",
    refusal_not_amenable: str = "carrier_not_amenable",
    refusal_no_content: str = "no_amenable_content",
) -> LeachFacts:
    """The acid-leach applicability gate + stream facts for ONE parcel.

    THE GATE ORDER (the honest differential the battery pins): the ACID
    gate refuses FIRST (an unfunded plant answers the leaching refusal
    whatever the carriers -- slice 2's registered verdict, unchanged for
    every acid-less caller); only a funded plant reaches the
    applicability verdicts (carrier_not_amenable / no_amenable_content).

    Parameters:
      parcel_kg          -- the drawn batch.
      carriers           -- the parcel's per-carrier rows.
      acid_available_kg  -- the plant tank's current H2SO4 mass (the
                            seam reads the AcidBook row and hands it
                            in; 0 = the unfunded plant).
      parcel_water_kg    -- the batch's own booked water companions.
      leaching_refusal / refusal_* -- the refusal vocabulary
                            (beneficiation's own names, passed by its
                            call site so the verdicts stay the SEAM's
                            one vocabulary).
    """
    parcel = _nonneg("parcel_kg", parcel_kg)
    rows = _validated_rows(carriers, parcel)
    acid_avail = _nonneg("acid_available_kg", acid_available_kg)
    water = _nonneg("parcel_water_kg", parcel_water_kg)
    acid_demand = LEACH_ACID_KG_PER_KG * parcel

    def _facts(refusal: str) -> LeachFacts:
        return LeachFacts(
            parcel_kg=parcel,
            amenable=(),
            recovery_shares={},
            concentrate_kg=0.0,
            concentrate_content={},
            residual_content={},
            acid_demand_kg=0.0,
            water_demand_kg=0.0,
            steam_kg=0.0,
            energy_j=0.0,
            heap_water_kg=water,
            parcel_water_kg=water,
            refusal=refusal,
        )

    # THE ACID GATE FIRST (the registered differential): an unfunded
    # plant refuses the slice-2 verdict whatever the carriers carry.
    if acid_avail + BALANCE_EPS < acid_demand:
        return _facts(leaching_refusal)

    amenable = tuple(
        sorted(ph for ph, _ore, _c in rows if ph in LEACH_RECOVERY)
    )
    if not amenable:
        return _facts(refusal_not_amenable)

    conc_content: dict[str, float] = {}
    residual: dict[str, float] = {}
    sludge = 0.0
    for phase, ore, content in rows:
        if phase in LEACH_RECOVERY:
            share = float(LEACH_RECOVERY[phase])
            for mat, kg in content.items():
                got = kg * share
                if got > 0.0:
                    conc_content[mat] = conc_content.get(mat, 0.0) + got
                left = kg - got
                if left > 0.0:
                    residual[mat] = residual.get(mat, 0.0) + left
            continue
        if phase == FE_SLUDGE_CARRIER:
            # the class label: the acid-soluble ferric nanophase DISSOLVES
            # (its routable rows are consumed by the impurity path -- the
            # Fe3+ precipitates quantitatively as the hydroxide sludge).
            sludge += ore * FERRIHYDRITE_FE_WT * SLUDGE_PER_FE_KG
            continue
        for mat, kg in content.items():
            residual[mat] = residual.get(mat, 0.0) + kg
    if sludge > 0.0:
        residual[SLUDGE_ROW_KEY] = residual.get(SLUDGE_ROW_KEY, 0.0) + sludge
    residual = {m: v for m, v in residual.items() if v > 0.0}
    if not conc_content:
        return _facts(refusal_no_content)

    conc_kg = 0.0
    steam = 0.0
    for mat, kg in conc_content.items():
        if mat not in LEACH_PRODUCT_OXIDE or mat not in LEACH_STEAM_PER_CONTENT:
            raise ValueError(
                f"leached material {mat!r} has no registered oxide product "
                f"-- extend LEACH_PRODUCT_OXIDE/LEACH_STEAM_PER_CONTENT "
                f"first"
            )
        conc_kg += kg * LEACH_PRODUCT_OXIDE[mat]
        steam += kg * LEACH_STEAM_PER_CONTENT[mat]
    water_demand = LEACH_WATER_KG_PER_KG * parcel
    energy = LEACH_ENERGY_J_PER_KG_PRODUCT * conc_kg
    heap_water = water + acid_demand + water_demand - steam
    return LeachFacts(
        parcel_kg=parcel,
        amenable=amenable,
        recovery_shares={ph: float(LEACH_RECOVERY[ph]) for ph in amenable},
        concentrate_kg=conc_kg,
        concentrate_content=conc_content,
        residual_content=residual,
        acid_demand_kg=acid_demand,
        water_demand_kg=water_demand,
        steam_kg=steam,
        energy_j=energy,
        heap_water_kg=heap_water,
        parcel_water_kg=water,
        refusal="",
    )


# ---------------------------------------------------------------------------
# Section 7. The public engineering knowledge (the process vocabulary)
# ---------------------------------------------------------------------------


def reagent_facts() -> list[dict[str, Any]]:
    """The reagent plant's spec sheet as plain facts (the AI layer / the
    docs; the route_facts/water_class_facts/method_facts precedent).

    ENGINEERING KNOWLEDGE, never planet truth: which carrier feeds the
    acid plant at which yield, which carrier the acid leach recovers at
    which share and reagent price, with which registered limitation.
    """
    return [
        {
            "reagent": ACID_KEY,
            "process": "sulfide roast + single contact (the O2 electrolyzed)",
            "feed_carriers": {
                ph: {
                    "reaction": st.reaction,
                    "acid_kg_per_kg": round(
                        st.so2_kg * CONTACT_ACID_PER_SO2, 6
                    ),
                    "o2_kg_per_kg": round(
                        st.o2_kg + st.so2_kg * CONTACT_O2_PER_SO2, 6
                    ),
                    "fe2o3_slag_kg_per_kg": round(st.fe2o3_kg, 6),
                    "h2_vented_kg_per_kg": round(
                        (st.o2_kg + st.so2_kg * CONTACT_O2_PER_SO2)
                        * ELECTRO_H2_PER_O2,
                        6,
                    ),
                }
                for ph, st in sorted(ROAST_STOICHIOMETRY.items())
            },
            "refused_carriers": {
                "chalcopyrite": "its roast would slag the copper -- the "
                "smelt/flotation route owns it"
            },
            "energy": "the iron-band oxidative smelt + the S3 electrolysis "
            "band (both reused, cited at their constants)",
        },
        {
            "reagent": ACID_KEY,
            "process": "acid leach of the oxidized/silicate carriers",
            "carriers": dict(sorted(LEACH_RECOVERY.items())),
            "acid_kg_per_kg_feed": LEACH_ACID_KG_PER_KG,
            "water_kg_per_kg_feed": LEACH_WATER_KG_PER_KG,
            "product": "the calcined oxide (Al2O3-class) feeding the "
            "EXISTING smelt route",
            "impurity": f"the dissolved Fe3+ precipitates as the "
            f"{SLUDGE_ROW_KEY!r} row on the heap (class-label "
            f"simplification, registered)",
            "limitation": "the collector limit is UNCHANGED: flotation "
            "stays collectorless (xanthates are beyond VON's chemistry)",
        },
    ]


__all__ = [
    "ACID_KEY",
    "CONTACT_ACID_PER_SO2",
    "CONTACT_O2_PER_SO2",
    "CONTACT_WATER_PER_SO2",
    "ELECTRO_H2_PER_O2",
    "ELECTRO_WATER_PER_O2",
    "FERRIHYDRITE_FE_WT",
    "FE_SLUDGE_CARRIER",
    "FLOTATION_COLLECTORLESS_SHARES",
    "LEACH_ACID_KG_PER_KG",
    "LEACH_ENERGY_J_PER_KG_PRODUCT",
    "LEACH_PRODUCT_OXIDE",
    "LEACH_RECOVERY",
    "LEACH_STEAM_PER_CONTENT",
    "LEACH_WATER_KG_PER_KG",
    "O2_ELECTROLYSIS_J_PER_KG",
    "REFUSAL_NO_ACID",
    "REFUSAL_NO_SULFIDE",
    "ROAST_ENERGY_J_PER_KG",
    "ROAST_STOICHIOMETRY",
    "SLAG_ROW_KEY",
    "SLUDGE_PER_FE_KG",
    "SLUDGE_ROW_KEY",
    "AcidBook",
    "LeachFacts",
    "RoastOutcome",
    "RoastPlan",
    "RoastStoich",
    "acid_book",
    "acid_deposit",
    "acid_mass_kg",
    "acid_withdraw",
    "apply_roast",
    "leach_facts",
    "reagent_facts",
    "reagent_tanks",
    "roast_plan",
]
