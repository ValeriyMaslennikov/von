"""GEO-12 slice 2: the beneficiation circuit -- parcel -> concentrate + tails
(TZ-PLANETARY-GEOLOGY PART XX section 62.4).

The TZ's completion criterion (62.4 / 64.6): the probe runs a REAL
physical-separation circuit between mining and the smelt -- the route
chosen by the CARRIERS' own physics (mineralogy x grain size x
liberation x the available equipment), never one universal recovery
coefficient for all deposits (TZ 65.6 -- pinned from three sides in
tests/test_beneficiation.py: different minerals give different shares
in one method; one mineral gives different shares across methods; the
liberation fraction multiplies whatever the method's table says).

What this module owns
---------------------
* The METHOD APPLICABILITY TABLES as ENGINEERING KNOWLEDGE (Class-B/C,
  sources in the constant comments): which separation method can pull
  which carrier, at which demonstrated share. The layer contract forbids
  engineering -> world imports, so the tables are keyed by the CARRIER
  PHASE IDS the world side already speaks -- the CARRIER_VENT precedent
  (refinery.py): the process vocabulary lives here, the geology lives
  there, the direction runs world -> engineering only.
* The COMMINUTION model: Bond's third-theory grinding energy (Bond
  1952, Class-B work-index band 10-20 kWh/t for common ores) against
  the carriers' grain sizes; the LIBERATION fraction is the honest
  coupling -- a grind coarser than the carrier's grain liberates only
  the proportional share, and the separator can only catch what is
  liberated (recovery = method share x liberation, never more).
* The WATER-CLASS consumption (TZ 62.10): the plan classifies the
  parcel's booked water (free/structural companions + the T-gate on the
  free share) through refinery's class functions; the DRY method
  (electrostatic) pays the WATER_DRYING duty to drive the FREE and
  ADSORBED water off as vapor -- a BOOKED off-stream, never a silent
  discard; the mineral-bound share stays (it does not wet the surfaces
  the field sees).
* The CONCENTRATE: the same B-1 book pattern (an ENRICHED content on a
  SMALLER mass; sum(content) <= mass EXACTLY, a violation raises). The
  concentrate enters the EXISTING smelt seam untouched:
  ``load_concentrate`` merges it into the feedstock books and
  ``refinery.smelt_mix`` reads it from there -- the pinned cap (a 30%
  Steel concentrate yields its own booked Steel from its carrying mass,
  the cap IS the book, never the crust fallback).
* The TAILINGS: through the EXISTING TailingsBook machinery
  (``tailings.book_from_beneficiation``): the heap keeps the residual
  content of every material (the non-amenable carriers' rows included),
  the process water, the gangue DERIVED from the identity, and the
  TZ 62.6 balance closes to 1e-9 or the factory raises. The heap is
  re-millable through the SAME reprocess machinery (the grade/route
  gates apply unchanged).

The honest limitations (registered, never silently bypassed)
------------------------------------------------------------
* FLOTATION needs WATER and a COLLECTOR (a xanthate-class reagent). VON
  has NO collector synthesis and never will in this design: the table
  carries only the COLLECTORLESS rougher shares (low, Class-C, explicitly
  marked) and ``method_facts()`` publishes the limitation
  (reagents.FLOTATION_COLLECTORLESS_SHARES pins the unchanged pin). The
  plan REFUSES nothing but reports the low shares and the 2.0 kg/kg
  water demand the seam must fund.
* SELECTIVE LEACHING needs an ACID circuit -- GEO-12 slice 4 DELIVERS it
  (``engineering/reagents.py``: the sulfide roast -> H2SO4 book). The
  method's verdict flips on the funded circuit: an acid-less caller
  still gets the honest refusal ``no_reagent_circuit`` (the registered
  differential, unchanged); a funded plant gets the leach plan at the
  anchored Class-B band. The refusal stays a first-class outcome, never
  a silent skip.
* The GEOLOGIC boron carriers (evaporitic borates) are the world side's
  registered remainder; a parcel's B2O3-flux book rows ride the content
  tables like any row (refinery.B2O3_FLUX_KEY is the registered row
  name the world seam will book).

Determinism: the whole circuit is DETERMINISTIC arithmetic over the
facts the seam hands in (no RNG draws anywhere -- books, not dice).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from vnp_sim.engineering.reagents import LEACH_RECOVERY
from vnp_sim.engineering.refinery import (
    WATER_CLASS_ADSORBED_J_PER_KG,
    WATER_DRYING_J_PER_KG_H2O,
    classify_parcel_water,
)
from vnp_sim.engineering.tailings import (
    BALANCE_EPS,
    TailingsBook,
    book_from_beneficiation,
)

# ---------------------------------------------------------------------------
# Section 1. The engineering constants (Class letters + sources inline)
# ---------------------------------------------------------------------------

#: The engineering tolerance of the TZ 62.6 mass balance (kg) -- the
#: same number the tailings books close on (one tolerance, imported).
# BALANCE_EPS imported above.

#: Class-B. Bond's third-theory WORK INDEX of the named ore minerals
#: (metric kWh/t; the standard comminution reference bands -- Bond 1952
#: "The Third Theory of Comminution" and the reference-ore comparative
#: measurements): magnetite-class ores ~9-13, sulfides ~10-12, dense
#: oxides ~12-16. Mid-band points.
BOND_WORK_INDEX_KWH_PER_T: dict[str, float] = {
    "magnetite": 11.0,
    "hematite": 11.5,
    "ilmenite": 12.0,
    "rutile": 12.5,
    "chromite": 13.5,
    "chalcopyrite": 11.5,
    "pyrite": 10.5,
    "native_iron": 12.0,
    "native_copper": 11.0,
    "awaruite": 12.0,
}

#: Class-B. The default work index: the mid of Bond's common-ore band
#: 10-20 kWh/t (an unknown carrier is never priced optimistically).
BOND_WI_DEFAULT_KWH_PER_T: float = 13.0

#: Class-C. Typical LIBERATION grain sizes of the carriers (m): the
#: order-of-magnitude band mineral-processing practice grinds TO (the
#: coarser the carrier's own grains, the coarser the grind that frees
#: them): massive magnetite/chromite ~0.1-1 mm; mineral-sands
#: ilmenite/rutile ~0.05-0.3 mm; chalcopyrite needs a fine ~0.02-0.2 mm
#: grind; native metals run coarse.
CARRIER_GRAIN_SIZE_M: dict[str, float] = {
    "magnetite": 300e-6,
    "hematite": 150e-6,
    "ilmenite": 150e-6,
    "rutile": 150e-6,
    "chromite": 300e-6,
    "chalcopyrite": 100e-6,
    "pyrite": 150e-6,
    "native_iron": 1000e-6,
    "native_copper": 1000e-6,
    "awaruite": 500e-6,
}

#: Class-C. The DEFAULT grind when no amenable carrier carries a known
#: grain size (a typical rougher liberation grind ~250 um).
DEFAULT_GRIND_P80_M: float = 250e-6

#: Class-C. The default FEED size: run-of-mine rock after a primary
#: crush (~10 mm crusher product) -- mineral-sands parcels arrive finer
#: and the caller passes their own feed_p80_m.
DEFAULT_FEED_P80_M: float = 10e-3

#: Class-B. The method applicability table: the DEMONSTRATED-ROUTE
#: recovery share of the CARRIER'S OWN GRAIN MASS into the concentrate
#: (the separator pulls grains; the realized content rides the grains
#: at the carrier's own grade -- so the concentrate's grade IS the
#: carrier's realized grade: a magnetitite concentrate runs ~65% of the
#: pure-magnetite book, the real 60-70% Fe concentrates band). There is
#: NO universal coefficient: every (method, carrier) pair carries its
#: own share, and the LIBERATION fraction multiplies it.
#:
#: magnetic -- wet low-intensity magnetic separation (LIMS) of
#:   magnetite ores recovers 85-95% of the magnetite mass (the standard
#:   taconite flowsheet; Wills' Mineral Processing Technology ch. 13):
#:   magnetite 0.90. Native metals are strongly ferromagnetic:
#:   native_iron/awaruite 0.95. The weakly magnetic (paramagnetic)
#:   ilmenite/hematite need HIGH-FIELD circuits (WHIMS): the
#:   conservative 0.70 / 0.80 (bands 60-80).
#: gravity -- chromite (sp.gr. 4.5-5.1) against silicates (~2.6-3.3):
#:   jigs/spirals/tables, NO reagents, 70-85% on massive ores: 0.80.
#:   Native metals 0.90 (coarse grains separate cleanly). The dense
#:   sulfides (chalcopyrite 4.1-4.3, pyrite ~5.0, troilite ~4.8)
#:   separate but their finer grains cap the share: 0.70-0.75.
#: electrostatic -- the mineral-sands precedent (high-tension
#:   conductance separation of ilmenite/rutile against insulating
#:   quartz), DRY -- the honest advantage on airless bodies: sands
#:   circuits recover 80-90%: 0.85. Native metals conduct: 0.85-0.90.
#: flotation -- THE HONEST LIMITATION: sulfide flotation needs WATER
#:   and a COLLECTOR (a xanthate-class reagent); VON has NO collector
#:   synthesis and never will in this design. The entries are the
#:   COLLECTORLESS rougher shares ONLY (Class-C: chalcopyrite's native
#:   hydrophobicity recovers ~30-60% in collectorless lab flotation; the
#:   industrial 85-92% is unreachable without the collector): chalcopyrite
#:   0.35, pyrite 0.25 -- reagents.FLOTATION_COLLECTORLESS_SHARES pins
#:   them UNCHANGED (GEO-12 slice 4 delivers the acid circuit, never the
#:   collector).
#: leaching -- THE ACID ROUTE (GEO-12 slice 4, TZ 62.4/62.5): the
#:   applicability row for the OXIDIZED/silicate-bearing carriers the
#:   physical methods cannot reach. The AUTHORITATIVE table lives in
#:   ``engineering/reagents.py`` (LEACH_RECOVERY -- the Class-B band
#:   anchored on heap-leach practice, sources there); the row below is its
#:   published copy (one table, pinned equal in tests/test_reagents.py).
#:   NO liberation coupling on the leach (the acid reaches unliberated
#:   grains through the pore network -- the registered simplification).
METHOD_RECOVERY: dict[str, dict[str, float]] = {
    "magnetic": {
        "magnetite": 0.90,
        "native_iron": 0.95,
        "awaruite": 0.95,
        "ilmenite": 0.70,
        "hematite": 0.80,
    },
    "gravity": {
        "chromite": 0.80,
        "native_iron": 0.90,
        "native_copper": 0.90,
        "awaruite": 0.90,
        "chalcopyrite": 0.70,
        "pyrite": 0.75,
        "troilite": 0.75,
    },
    "electrostatic": {
        "ilmenite": 0.85,
        "rutile": 0.85,
        "native_iron": 0.85,
        "native_copper": 0.90,
        "awaruite": 0.85,
    },
    "flotation": {
        "chalcopyrite": 0.35,
        "pyrite": 0.25,
    },
    "leaching": dict(LEACH_RECOVERY),
}

#: The weakly magnetic carriers: pulling them needs the HIGH-FIELD
#: circuit (the field generation costs more per tonne -- the plan prices
#: the high-field separation energy when any of them is being pulled).
WEAKLY_MAGNETIC: frozenset[str] = frozenset({"ilmenite", "hematite"})

#: Class-C. The separation energy per kg of FEED (J): mid-band points of
#: the standard circuits -- low-intensity magnetic drums ~0.5-2 kWh/t;
#: gravity jigs/spirals are mostly pumping ~0.2-1 kWh/t; high-tension
#: electrostatic rolls are low-power ~0.2-1 kWh/t; flotation
#: (agitation + aeration) ~1.5-3.5 kWh/t. (1 kWh/t = 3600 J/kg.)
METHOD_SEP_ENERGY_J_PER_KG: dict[str, float] = {
    "magnetic": 3600.0,
    "gravity": 1800.0,
    "electrostatic": 1800.0,
    "flotation": 9000.0,
}

#: Class-C. The HIGH-FIELD magnetic separation energy per kg of feed
#: (the induced-roll/WHIMS field generation sits a multiple above the
#: low-intensity drums).
HIGH_FIELD_SEP_ENERGY_J_PER_KG: float = 9000.0

#: Class-C. The NET process-water demand per kg of feed (the rig's
#: internal slurry recirculates; the NET demand is the heap moisture +
#: losses): magnetic (the wet-drum analog) 0.3; gravity (wet
#: jigs/tables) 0.2; electrostatic 0.0 (DRY -- it MUST be dry, the
#: physics the drying duty enforces); flotation 2.0 (a ~30 wt% solids
#: pulp is ~2.3 kg water per kg solids -- no recycle credit taken, the
#: conservative floor).
METHOD_WATER_KG_PER_KG: dict[str, float] = {
    "magnetic": 0.3,
    "gravity": 0.2,
    "electrostatic": 0.0,
    "flotation": 2.0,
}

#: The method vocabulary in its canonical order (facts/ids).
METHODS: tuple[str, ...] = (
    "magnetic", "gravity", "electrostatic", "flotation", "leaching",
)

#: THE HONEST REFUSAL of the leaching route (TZ 62.4: selective
#: leaching of oxides/silicates needs an ACID circuit). GEO-12 slice 4
#: delivers the circuit (``engineering/reagents.py``): the refusal now
#: fires only for an UNFUNDED plant (the acid book empty or below the
#: demand) -- the registered differential, the same name slice 2
#: registered (a first-class outcome the AI layer reads, never a silent
#: skip); the funded plant gets the leach plan.
LEACHING_REFUSAL: str = "no_reagent_circuit"

#: The refusal vocabulary of the circuit (the plan's ``refusal`` field).
REFUSAL_UNKNOWN_METHOD: str = "unknown_method"
REFUSAL_NOT_AMENABLE: str = "carrier_not_amenable"
REFUSAL_NO_CONTENT: str = "no_amenable_content"

# ---------------------------------------------------------------------------
# Section 2. The parcel facts (the seam hands the per-carrier rows in)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CarrierSlice:
    """One carrier's slice of the mined parcel (the per-carrier facts).

    ``ore_kg`` is the carrier's OWN grain mass inside the parcel (the
    world seam computes it: parcel x ore_share x carrier_share --
    stoichiometry stays on the world side, the layer rule); ``content``
    is that slice's realized {VON material: kg} book (the
    realized_contained arithmetic, per carrier). The invariant
    sum(content) <= ore_kg holds EXACTLY (validated at plan time; a
    violation raises -- an over-stuffed slice never enters the circuit).
    """

    phase: str
    ore_kg: float
    content: dict[str, float] = field(default_factory=dict)


def _nonneg(name: str, value: float) -> float:
    """Coerce one mass; refuse NaN/inf/negative inputs."""
    v = float(value)
    if not math.isfinite(v) or v < 0.0:
        raise ValueError(
            f"{name} must be a finite non-negative mass, got {value!r}"
        )
    return v


def _validated_slices(
    carriers: tuple[CarrierSlice, ...], parcel_kg: float
) -> tuple[CarrierSlice, ...]:
    """Validate the parcel's carrier rows (raise on violated facts)."""
    parcel = _nonneg("parcel_kg", parcel_kg)
    if parcel <= 0.0:
        raise ValueError("a beneficiation plan needs a parcel (parcel_kg > 0)")
    if not carriers:
        raise ValueError("a beneficiation plan needs carrier rows")
    seen: set[str] = set()
    rows: list[CarrierSlice] = []
    for i, sl in enumerate(carriers):
        phase = str(sl.phase)
        if not phase:
            raise ValueError(f"carrier row {i} carries no phase id")
        if phase in seen:
            raise ValueError(
                f"carrier {phase!r} appears twice -- merge the rows first"
            )
        seen.add(phase)
        ore = _nonneg(f"carriers[{i}].ore_kg", sl.ore_kg)
        rows_content: dict[str, float] = {}
        for mat, kg in dict(sl.content or {}).items():
            v = _nonneg(f"carriers[{i}].content[{mat!r}]", kg)
            if v > 0.0:
                rows_content[str(mat)] = rows_content.get(str(mat), 0.0) + v
        if sum(rows_content.values()) > ore + BALANCE_EPS:
            raise ValueError(
                f"carrier {phase!r}: content {sum(rows_content.values()):.6f} "
                f"kg exceeds its own ore mass {ore:.6f} kg -- the violated "
                f"B-1 invariant"
            )
        rows.append(CarrierSlice(phase=phase, ore_kg=ore, content=rows_content))
    if sum(r.ore_kg for r in rows) > parcel + BALANCE_EPS:
        raise ValueError(
            f"the carrier rows' ore mass {sum(r.ore_kg for r in rows):.6f} kg "
            f"exceeds the parcel {parcel:.6f} kg"
        )
    return tuple(rows)


# ---------------------------------------------------------------------------
# Section 3. The comminution model (Bond 1952) + the liberation coupling
# ---------------------------------------------------------------------------


def bond_grind_energy_j(
    parcel_kg: float, work_index_kwh_per_t: float, p80_m: float, f80_m: float
) -> float:
    """Bond's third-theory grinding energy of one batch (J).

    E = 10 x Wi x (1/sqrt(P80) - 1/sqrt(F80)) kWh per tonne, with the
    sizes in microns (Bond 1952, the standard comminution design
    equation; Wi in metric kWh/t, Class-B). A grind coarser than the
    feed needs no energy (the term floors at 0 -- mineral sands that
    arrive liberated pay ~no comminution, the honest electrostatic
    precedent).
    """
    parcel = _nonneg("parcel_kg", parcel_kg)
    wi = float(work_index_kwh_per_t)
    if not math.isfinite(wi) or wi <= 0.0:
        raise ValueError(f"work index must be finite positive, got {wi!r}")
    p80_um = max(1e-3, _nonneg("p80_m", p80_m) * 1e6)
    f80_um = max(1e-3, _nonneg("f80_m", f80_m) * 1e6)
    kwh_per_t = max(
        0.0, 10.0 * wi * (1.0 / math.sqrt(p80_um) - 1.0 / math.sqrt(f80_um))
    )
    return kwh_per_t * 3.6e6 * (parcel / 1000.0)


def liberation_fraction(grain_size_m: float, grind_p80_m: float) -> float:
    """The LIBERATION fraction of one carrier at a grind (Class-C proxy).

    The honest coupling the TZ demands (62.4: the route must be
    determined by "mineralogy, grain size, liberation"): a grind at or
    below the carrier's grain size liberates fully (1.0); a coarser
    grind liberates only the proportional share -- the conservative
    LINEAR proxy min(1, grain/p80), no claimed precision beyond its
    monotone shape (finer grind -> more liberation; the separator can
    only catch liberated grains).
    """
    grain = _nonneg("grain_size_m", grain_size_m)
    p80 = _nonneg("grind_p80_m", grind_p80_m)
    if p80 <= 0.0:
        return 1.0
    return min(1.0, grain / p80)


# ---------------------------------------------------------------------------
# Section 4. The plan / the outcome / the concentrate book
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BeneficiationPlan:
    """One beneficiation campaign's plan (or its refusal, TZ 62.4).

    ``refusal`` is "" on an applicable plan; otherwise one of the
    REFUSAL_* names (or LEACHING_REFUSAL) and every stream field reads
    0 -- a refused plan is HONEST KNOWLEDGE too (which method refuses
    this parcel and why), never an exception. ``residual_content`` is
    the heap's per-material book (what the method did NOT recover --
    the non-amenable carriers' rows included, never a silent loss).
    ``acid_demand_kg`` is the LEACH route's reagent demand (0 for every
    physical method; the acid-plant book debits it at the seam -- the
    TZ 62.6 reagent row, GEO-12 slice 4).
    """

    method: str
    parcel_kg: float
    refusal: str
    amenable: tuple[str, ...]
    grind_p80_m: float
    work_index_kwh_per_t: float
    liberation: dict[str, float]
    recovery_shares: dict[str, float]
    concentrate_kg: float
    concentrate_content: dict[str, float]
    residual_content: dict[str, float]
    tailings_kg: float
    grind_energy_j: float
    sep_energy_j: float
    drying_energy_j: float
    energy_j: float
    water_demand_kg: float
    heap_water_kg: float
    dried_vapor_kg: float
    water_class_mix: dict[str, float]
    parcel_water_kg: float
    acid_demand_kg: float = 0.0

    @property
    def applicable(self) -> bool:
        return self.refusal == ""

    def summary(self) -> str:
        """One deterministic human line (the seam's log / the AI layer)."""
        if not self.applicable:
            return f"beneficiation {self.method}: refused ({self.refusal})"
        conc_grade = (
            sum(self.concentrate_content.values()) / self.concentrate_kg
            if self.concentrate_kg > 0.0
            else 0.0
        )
        return (
            f"beneficiation {self.method}: {self.concentrate_kg:.1f} kg "
            f"concentrate (grade {conc_grade:.1%}) + "
            f"{self.tailings_kg:.1f} kg tails from {self.parcel_kg:.1f} kg | "
            f"{self.energy_j / 1e6:.2f} MJ, water {self.water_demand_kg:.1f} kg"
        )

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view of the plan (the seam's action payloads)."""
        return {
            "method": self.method,
            "parcel_kg": self.parcel_kg,
            "refusal": self.refusal,
            "amenable": list(self.amenable),
            "grind_p80_m": self.grind_p80_m,
            "work_index_kwh_per_t": self.work_index_kwh_per_t,
            "liberation": dict(self.liberation),
            "recovery_shares": dict(self.recovery_shares),
            "concentrate_kg": self.concentrate_kg,
            "concentrate_content": dict(self.concentrate_content),
            "residual_content": dict(self.residual_content),
            "tailings_kg": self.tailings_kg,
            "grind_energy_j": self.grind_energy_j,
            "sep_energy_j": self.sep_energy_j,
            "drying_energy_j": self.drying_energy_j,
            "energy_j": self.energy_j,
            "water_demand_kg": self.water_demand_kg,
            "heap_water_kg": self.heap_water_kg,
            "dried_vapor_kg": self.dried_vapor_kg,
            "water_class_mix": dict(self.water_class_mix),
            "parcel_water_kg": self.parcel_water_kg,
            "acid_demand_kg": self.acid_demand_kg,
        }


@dataclass(frozen=True)
class ConcentrateBook:
    """The campaign's product: an ENRICHED content on a SMALLER mass
    (the B-1 pattern, TZ 62.4/62.11).

    The invariant ``sum(content) <= mass_kg`` holds EXACTLY (validated
    at construction and on every reload -- a violation raises). The
    concentrate enters the EXISTING smelt seam through
    ``load_concentrate`` (below) without any seam change: it IS a typed
    feedstock book.
    """

    content: dict[str, float]
    mass_kg: float
    method: str
    source: str
    created_tick: int

    def __post_init__(self) -> None:
        mass = _nonneg("mass_kg", self.mass_kg)
        rows: dict[str, float] = {}
        for mat, kg in dict(self.content or {}).items():
            v = _nonneg(f"content[{mat!r}]", kg)
            if v > 0.0:
                rows[str(mat)] = rows.get(str(mat), 0.0) + v
        object.__setattr__(self, "content", rows)
        if rows and sum(rows.values()) > mass + BALANCE_EPS:
            raise ValueError(
                f"concentrate {self.source!r}: content "
                f"{sum(rows.values()):.6f} kg exceeds its mass {mass:.6f} kg"
            )

    @property
    def grade_wt(self) -> float:
        """The concentrate's total realized content share of its mass."""
        if self.mass_kg <= 0.0:
            return 0.0
        return sum(self.content.values()) / self.mass_kg

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view (save/load + the seam's payloads)."""
        return {
            "content": dict(self.content),
            "mass_kg": self.mass_kg,
            "method": self.method,
            "source": self.source,
            "created_tick": self.created_tick,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ConcentrateBook:
        """Rebuild from the JSON view (the same validation -- tampered
        numbers never re-enter the sim)."""
        d = dict(data)
        return cls(
            content={str(m): float(v) for m, v in dict(d["content"]).items()},
            mass_kg=_nonneg("mass_kg", d["mass_kg"]),
            method=str(d["method"]),
            source=str(d["source"]),
            created_tick=int(d["created_tick"]),
        )


@dataclass(frozen=True)
class BeneficiationOutcome:
    """What one executed campaign delivered and left behind (TZ 62.6)."""

    concentrate: ConcentrateBook
    tailings: TailingsBook
    energy_j: float
    water_kg: float
    losses: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view (the seam's event payloads)."""
        return {
            "concentrate": self.concentrate.to_dict(),
            "tailings": self.tailings.to_dict(),
            "energy_j": self.energy_j,
            "water_kg": self.water_kg,
            "losses": dict(self.losses),
        }


# ---------------------------------------------------------------------------
# Section 5. The public planning API
# ---------------------------------------------------------------------------


def beneficiation_plan(
    parcel_kg: float,
    carriers: tuple[CarrierSlice, ...],
    method: str,
    *,
    parcel_water_free_kg: float = 0.0,
    parcel_water_struct_kg: float = 0.0,
    parcel_water_pore_kg: float = 0.0,
    parcel_water_adsorbed_kg: float = 0.0,
    temp_c: float | None = None,
    grind_p80_m: float | None = None,
    feed_p80_m: float = DEFAULT_FEED_P80_M,
    acid_available_kg: float = 0.0,
) -> BeneficiationPlan:
    """The applicability gate + the campaign plan for ONE method (TZ 62.4).

    Parameters:
      parcel_kg  -- the mined batch the circuit would draw.
      carriers   -- the parcel's per-carrier rows (``CarrierSlice``):
                    each carrier's own ore mass in the parcel + its
                    realized content book. The world seam computes them
                    (stoichiometry stays world-side; the layer rule).
      method     -- one of METHODS ("magnetic", "gravity",
                    "electrostatic", "flotation", "leaching").
      parcel_water_* -- the parcel's booked water by class companion
                    (free + structural today; pore/adsorbed additive).
      temp_c    -- the local temperature fact (the water-class T-gate;
                    None = unknown -- the free share then classifies as
                    ICE, never liquid).
      grind_p80_m -- the target grind; None = the DESIGN DEFAULT (the
                    coarsest size that fully liberates the COARSEST
                    amenable carrier -- the standard flowsheet choice;
                    finer amenable carriers honestly get less).
      feed_p80_m -- the parcel's as-mined size (the run-of-mine default;
                    mineral sands pass their own fine feed).
      acid_available_kg -- the acid plant tank's CURRENT H2SO4 mass
                    (GEO-12 slice 4; 0 = the unfunded plant, the
                    registered LEACHING_REFUSAL verdict -- byte-identical
                    for every pre-slice caller).

    Returns the plan (applicable or refused -- ``refusal`` names the
    honest reason). NO universal recovery anywhere: the yield rows are
    the method's per-carrier shares x the per-carrier liberation
    fractions.
    """
    parcel = _nonneg("parcel_kg", parcel_kg)
    rows = _validated_slices(carriers, parcel)
    water_free = _nonneg("parcel_water_free_kg", parcel_water_free_kg)
    water_struct = _nonneg("parcel_water_struct_kg", parcel_water_struct_kg)
    water_pore = _nonneg("parcel_water_pore_kg", parcel_water_pore_kg)
    water_ads = _nonneg("parcel_water_adsorbed_kg", parcel_water_adsorbed_kg)
    water_mix = classify_parcel_water(
        water_free,
        water_struct,
        temp_c,
        pore_kg=water_pore,
        adsorbed_kg=water_ads,
    )
    parcel_water = sum(water_mix.values())

    def _refused(reason: str) -> BeneficiationPlan:
        return BeneficiationPlan(
            method=method,
            parcel_kg=parcel,
            refusal=reason,
            amenable=(),
            grind_p80_m=0.0,
            work_index_kwh_per_t=0.0,
            liberation={},
            recovery_shares={},
            concentrate_kg=0.0,
            concentrate_content={},
            residual_content={},
            tailings_kg=0.0,
            grind_energy_j=0.0,
            sep_energy_j=0.0,
            drying_energy_j=0.0,
            energy_j=0.0,
            water_demand_kg=0.0,
            heap_water_kg=0.0,
            dried_vapor_kg=0.0,
            water_class_mix=dict(water_mix),
            parcel_water_kg=parcel_water,
        )

    if method not in METHODS:
        return _refused(REFUSAL_UNKNOWN_METHOD)
    if method == "leaching":
        # GEO-12 SLICE 4 (TZ 62.4/62.5): the ACID route. The acid gate
        # refuses FIRST (an unfunded plant keeps the slice-2 registered
        # verdict -- the honest differential); a funded plant gets the
        # leach campaign's own chemistry (reagents.leach_facts: the
        # Class-B heap-leach band, the acid demand, the Fe3+ sludge row,
        # the calcined-oxide product that feeds the EXISTING smelt seam).
        from vnp_sim.engineering.reagents import leach_facts

        facts = leach_facts(
            parcel,
            rows,
            _nonneg("acid_available_kg", acid_available_kg),
            parcel_water_kg=parcel_water,
            leaching_refusal=LEACHING_REFUSAL,
            refusal_not_amenable=REFUSAL_NOT_AMENABLE,
            refusal_no_content=REFUSAL_NO_CONTENT,
        )
        if facts.refusal:
            return _refused(facts.refusal)
        return BeneficiationPlan(
            method=method,
            parcel_kg=parcel,
            refusal="",
            amenable=facts.amenable,
            grind_p80_m=feed_p80_m,  # the ROM crush the leach runs on
            work_index_kwh_per_t=0.0,  # no comminution duty (registered)
            liberation={},  # no liberation coupling (registered)
            recovery_shares=dict(facts.recovery_shares),
            concentrate_kg=facts.concentrate_kg,
            concentrate_content=dict(facts.concentrate_content),
            residual_content=dict(facts.residual_content),
            tailings_kg=(
                parcel
                + facts.acid_demand_kg
                + facts.water_demand_kg
                - facts.concentrate_kg
                - facts.steam_kg
            ),
            grind_energy_j=0.0,
            sep_energy_j=facts.energy_j,
            drying_energy_j=0.0,
            energy_j=facts.energy_j,
            water_demand_kg=facts.water_demand_kg,
            heap_water_kg=facts.heap_water_kg,
            dried_vapor_kg=facts.steam_kg,  # the calcination steam (vent)
            water_class_mix=dict(water_mix),
            parcel_water_kg=parcel_water,
            acid_demand_kg=facts.acid_demand_kg,
        )

    table = METHOD_RECOVERY[method]
    amenable = tuple(sorted(sl.phase for sl in rows if sl.phase in table))
    if not amenable:
        # the honest applicability verdict: WHICH carriers this method
        # could pull (the AI layer's spec sheet) vs what THIS parcel
        # carries -- the refusal names the mismatch.
        return _refused(REFUSAL_NOT_AMENABLE)

    # the DESIGN DEFAULT grind: the coarsest full-liberation size of the
    # amenable carriers (the standard flowsheet tradeoff: finer
    # amenable carriers honestly get a partial liberation at it).
    grains = [
        CARRIER_GRAIN_SIZE_M[ph]
        for ph in amenable
        if CARRIER_GRAIN_SIZE_M.get(ph, 0.0) > 0.0
    ]
    if grind_p80_m is not None:
        p80 = _nonneg("grind_p80_m", grind_p80_m)
        if p80 <= 0.0:
            raise ValueError(f"grind_p80_m must be > 0, got {grind_p80_m!r}")
    else:
        p80 = max(grains) if grains else DEFAULT_GRIND_P80_M

    lib: dict[str, float] = {}
    shares: dict[str, float] = {}
    conc_kg = 0.0
    conc_content: dict[str, float] = {}
    residual: dict[str, float] = {}
    for sl in rows:
        for mat, kg in sl.content.items():
            residual[mat] = residual.get(mat, 0.0) + kg
    for ph in amenable:
        sl = next(r for r in rows if r.phase == ph)
        share = float(table[ph])
        grain = CARRIER_GRAIN_SIZE_M.get(ph, 0.0)
        frac = liberation_fraction(grain, p80) if grain > 0.0 else 1.0
        lib[ph] = frac
        shares[ph] = share
        conc_kg += sl.ore_kg * share * frac
        for mat, kg in sl.content.items():
            got = kg * share * frac
            if got > 0.0:
                conc_content[mat] = conc_content.get(mat, 0.0) + got
                residual[mat] = max(0.0, residual.get(mat, 0.0) - got)
    residual = {m: v for m, v in residual.items() if v > 0.0}
    if not conc_content:
        # amenable carriers with NOTHING routable booked: the circuit
        # would concentrate empty rock -- the honest verdict.
        return _refused(REFUSAL_NO_CONTENT)

    # the energies: Bond over the WHOLE parcel (the mill grinds
    # everything; the hardest amenable carrier's work index governs),
    # the separation duty over the feed, the drying duty on the DRY
    # method's water precondition.
    wi = max(
        (
            BOND_WORK_INDEX_KWH_PER_T.get(ph, BOND_WI_DEFAULT_KWH_PER_T)
            for ph in amenable
        ),
        default=BOND_WI_DEFAULT_KWH_PER_T,
    )
    grind_j = bond_grind_energy_j(parcel, wi, p80, feed_p80_m)
    sep_j = METHOD_SEP_ENERGY_J_PER_KG[method] * parcel
    if method == "magnetic" and any(ph in WEAKLY_MAGNETIC for ph in amenable):
        # pulling paramagnetic carriers needs the HIGH-FIELD circuit
        sep_j = HIGH_FIELD_SEP_ENERGY_J_PER_KG * parcel
    dry_j = 0.0
    dried = 0.0
    heap_water = parcel_water
    demand = METHOD_WATER_KG_PER_KG[method] * parcel
    if method == "electrostatic":
        # the PHYSICS precondition: a high-tension separator needs DRY
        # feed. The FREE water (ice or liquid -- the T-gate classifies)
        # and the ADSORBED water leave as vapor -- the refinery class
        # constants price the duty (the latent-heat band) and the vapor
        # is a BOOKED off-stream. The STRUCTURAL/PORE water stays:
        # mineral-bound and capillary water does not wet the particle
        # surfaces the field sees.
        free_kg = water_mix.get("ice", 0.0) + water_mix.get("liquid", 0.0)
        ads_kg = water_mix.get("adsorbed", 0.0)
        dried = free_kg + ads_kg
        dry_j = (
            free_kg * WATER_DRYING_J_PER_KG_H2O
            + ads_kg * (WATER_DRYING_J_PER_KG_H2O + WATER_CLASS_ADSORBED_J_PER_KG)
        )
        heap_water = water_mix.get("structural", 0.0) + water_mix.get(
            "pore", 0.0
        )

    tailings_kg = parcel + demand - conc_kg - dried
    return BeneficiationPlan(
        method=method,
        parcel_kg=parcel,
        refusal="",
        amenable=amenable,
        grind_p80_m=p80,
        work_index_kwh_per_t=wi,
        liberation=lib,
        recovery_shares=shares,
        concentrate_kg=conc_kg,
        concentrate_content=conc_content,
        residual_content=residual,
        tailings_kg=tailings_kg,
        grind_energy_j=grind_j,
        sep_energy_j=sep_j,
        drying_energy_j=dry_j,
        energy_j=grind_j + sep_j + dry_j,
        water_demand_kg=demand,
        heap_water_kg=heap_water + demand,
        dried_vapor_kg=dried,
        water_class_mix=dict(water_mix),
        parcel_water_kg=parcel_water,
    )


def apply_beneficiation(
    plan: BeneficiationPlan,
    *,
    heap_id: str,
    tick: int,
    source_id: str = "",
    water_available_kg: float = math.inf,
) -> BeneficiationOutcome:
    """Execute one campaign: the concentrate out, the heap left behind.

    Validates the plan's applicability (a refused plan never executes),
    the seam's water funding (``water_available_kg`` must cover the
    process demand -- the PHYSICAL refusal at the pure level; the seam
    maps it to its ``no_water`` verdict), and closes the TZ 62.6
    balance through ``tailings.book_from_beneficiation`` (a violation
    raises, never a silent drift). The heap is re-millable through the
    SAME reprocess machinery (the grade/routability gates).
    """
    if not plan.applicable:
        raise ValueError(
            f"the plan is refused ({plan.refusal}) -- a refused campaign "
            "never executes"
        )
    demand = _nonneg("plan.water_demand_kg", plan.water_demand_kg)
    avail = float(water_available_kg)
    if math.isnan(avail):
        avail = math.inf
    if demand > avail + BALANCE_EPS:
        raise ValueError(
            f"the campaign needs {demand:.6f} kg process water but only "
            f"{avail:.6f} kg is available -- the seam must refuse"
        )
    conc = ConcentrateBook(
        content=dict(plan.concentrate_content),
        mass_kg=plan.concentrate_kg,
        method=plan.method,
        source=str(source_id) or f"parcel:{heap_id}",
        created_tick=int(tick),
    )
    heap = book_from_beneficiation(
        parcel_kg=plan.parcel_kg,
        # GEO-12 slice 4 (TZ 62.6): a LEACH campaign's liquid feed
        # includes the consumed ACID mass (the reagent row of the
        # balance -- the spent solution rides the heap); the physical
        # methods keep the historical single-water term verbatim
        # (acid_demand_kg == 0 for them, bit-identical).
        process_water_kg=plan.water_demand_kg + plan.acid_demand_kg,
        concentrate_kg=plan.concentrate_kg,
        concentrate_content=plan.concentrate_content,
        residual_content=plan.residual_content,
        heap_id=heap_id,
        tick=tick,
        method=plan.method,
        heap_water_kg=plan.heap_water_kg,
        off_stream_kg=plan.dried_vapor_kg,
    )
    losses = {
        "dried_vapor_kg": plan.dried_vapor_kg,
        "unrecovered_content_kg": sum(heap.residual_content.values()),
        "grind_energy_j": plan.grind_energy_j,
        "sep_energy_j": plan.sep_energy_j,
        "drying_energy_j": plan.drying_energy_j,
        "acid_consumed_kg": plan.acid_demand_kg,  # GEO-12 slice 4
    }
    return BeneficiationOutcome(
        concentrate=conc,
        tailings=heap,
        energy_j=plan.energy_j,
        water_kg=plan.water_demand_kg,
        losses=losses,
    )


def method_facts() -> list[dict[str, Any]]:
    """The applicability table as plain facts (the AI layer / the docs).

    ENGINEERING KNOWLEDGE, never planet truth: which method pulls which
    carrier family, at which demonstrated share, at which energy and
    water price, with which registered limitation -- the plant's spec
    sheet (the route_facts/water_class_facts precedent)."""
    limits = {
        "flotation": "collectorless only -- VON has no reagent production "
        "(a xanthate-class collector); the shares are the low collectorless "
        "rougher band, Class-C",
        "leaching": f"applicable ONLY with the H2SO4 book funded (the "
        f"acid circuit, GEO-12 slice 4); an unfunded plant refuses "
        f"{LEACHING_REFUSAL} -- the oxidized/silicate carriers at the "
        f"heap-leach Class-B band, the Fe3+ sludge to the heap, the "
        f"calcined oxide into the smelt route",
        "electrostatic": "DRY process: the free/adsorbed parcel water is "
        "driven off first (the drying duty, a booked off-stream)",
        "magnetic": "weakly magnetic carriers (ilmenite, hematite) engage "
        "the high-field circuit (a higher separation energy)",
        "gravity": "reagentless -- the dense carriers against the "
        "~2.6-3.3 silicates",
    }
    facts: list[dict[str, Any]] = []
    for method in METHODS:
        table = METHOD_RECOVERY.get(method, {})
        facts.append(
            {
                "method": method,
                "carriers": dict(sorted(table.items())),
                "sep_energy_j_per_kg": METHOD_SEP_ENERGY_J_PER_KG.get(
                    method, 0.0
                ),
                "water_kg_per_kg": METHOD_WATER_KG_PER_KG.get(method, 0.0),
                "limitation": limits.get(method, ""),
            }
        )
    return facts


def load_concentrate(ship: Any, concentrate: ConcentrateBook) -> bool:
    """Merge a concentrate into the ship's FEEDSTOCK books (the smelt's
    entry, gated -- the books' half; the caller owns the hold ledger).

    The concentrate IS a typed feedstock book: its full mass joins the
    typed basis and its rows join the content table, so the EXISTING
    smelt seam reads it untouched (``refinery.smelt_mix`` -- the cap is
    the booked content of the pile, never the crust fallback; pinned in
    tests/test_beneficiation.py). Refuses (False, no mutation) when the
    books gate or the chain gate is closed: a concentrate loaded onto a
    closed-gate ship would smelt at the crust fallback and its content
    would silently vanish -- the refusal is the honest alternative.
    """
    from vnp_sim.engineering.production import PROD_CHAIN, ensure_stocks
    from vnp_sim.engineering.refinery import books_active, mix_contained

    if not books_active() or not PROD_CHAIN:
        return False
    stocks = ensure_stocks(ship)
    stocks["feedstock"] = max(
        0.0, float(stocks.get("feedstock", 0.0)) + float(concentrate.mass_kg)
    )
    book: dict[str, float] = getattr(ship, "feed_contained_kg", None) or {}
    mix_contained(book, concentrate.content)
    ship.feed_contained_kg = book
    ship.feed_typed_kg = (
        max(0.0, float(getattr(ship, "feed_typed_kg", 0.0) or 0.0))
        + float(concentrate.mass_kg)
    )
    return True


__all__ = [
    "BALANCE_EPS",
    "BOND_WI_DEFAULT_KWH_PER_T",
    "BOND_WORK_INDEX_KWH_PER_T",
    "CARRIER_GRAIN_SIZE_M",
    "DEFAULT_FEED_P80_M",
    "DEFAULT_GRIND_P80_M",
    "HIGH_FIELD_SEP_ENERGY_J_PER_KG",
    "LEACHING_REFUSAL",
    "METHODS",
    "METHOD_RECOVERY",
    "METHOD_SEP_ENERGY_J_PER_KG",
    "METHOD_WATER_KG_PER_KG",
    "REFUSAL_NOT_AMENABLE",
    "REFUSAL_NO_CONTENT",
    "REFUSAL_UNKNOWN_METHOD",
    "WEAKLY_MAGNETIC",
    "BeneficiationOutcome",
    "BeneficiationPlan",
    "CarrierSlice",
    "ConcentrateBook",
    "apply_beneficiation",
    "beneficiation_plan",
    "bond_grind_energy_j",
    "liberation_fraction",
    "load_concentrate",
    "method_facts",
]
