"""GEO-12: tailings books -- the heap keeps its composition (TZ PART XX 62.7).

TZ-PLANETARY-GEOLOGY PART XX section 62.7 ("Хвосты и повторная переработка" --
"Tailings and re-processing") closes the registered gap: a smelt pass
returned ``tailings_kg`` -- a BARE mass in the MATERIALS_SMELTED payload --
and the stream's composition was nowhere (after the first pass the useful
components "magically vanished"). This module makes the returned heap a
BOOK and re-processing its OWN process:

* the heap keeps the residual realized content of every VON material the
  first pass did NOT recover, the residual water, and the gangue (TZ 62.7:
  the tails must keep the information about their own composition);
* every creating pass closes the TZ 62.6 chemical balance EXACTLY --
  residual + water + gangue + produced + vents == the drawn feed, to 1e-9
  (a violation raises; the gangue is DERIVED from that identity, so an
  over-drawn fact cannot hide);
* re-processing is a separate campaign with its own recovery (below the
  first-pass route share -- the easy grains are gone), its own energy
  (a per-kg multiplier over the primary smelt band -- the grind is finer,
  the feed poorer), its own time, wear and fused losses (production's real
  2% ledger), and its own LEANER second heap -- never zero (TZ 62.7: it is
  forbidden to consider that after the first pass all useful components
  automatically vanished).

What is deliberately NOT here
-----------------------------
* Books only; the economy seam wiring is the integrator's batch. Nothing in
  this module reads the sim, the gate (VON_TYPED_MINING) or a clock: the
  factories are pure deterministic arithmetic over the drawn facts the seam
  hands them, and the seam decides when the books ride.
* No copies of the real chain's numbers: the primary smelt band
  (``SMELT_E_J_PER_KG``), the fused-loss share (``SMELT_SLAG_FRACTION``),
  the wear ledger (``SMELTER_WEAR_PER_KG``) and the routable material set
  (``ELEMENT_MATERIAL``) are imported from their owners. The FIRST-pass
  recovery shares live in ``world/ore_deposits.RECOVERY_ROUTES`` (the
  world -> engineering direction); this module never re-states them -- the
  second-pass table below is pinned strictly BELOW them in tests.
* The vents term is the drawn FEED's share of the route gas (TZ 62.6): the
  carbonate calcinations are self-contained (the CO2's oxygen is the
  mineral's own), the sulfide roasts vent the S mass and the SO2's oxygen
  is a REAGENT input the seam books, never invented feed mass.

The degradation of LEGACY heaps is honest (TZ 62.7's "no automatic
vanishing" rule): a batch drawn without composition books claims NOTHING --
``typed=False``, an empty residual, grade 0, and a re-process plan that
refuses. The only residual estimate derivable there is the CRUST_FRACTION
fallback-share arithmetic (``legacy_residual_estimate`` -- exactly 0 for a
pass that ran to its cap, a body-wide mean otherwise); a mean is not a parcel
fact, so the book refuses to claim it and the re-process gain on legacy
heaps is honestly 0-able.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from vnp_sim.engineering.production import SMELT_E_J_PER_KG, SMELT_SLAG_FRACTION
from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG
from vnp_sim.engineering.refinery import ELEMENT_MATERIAL

# ---------------------------------------------------------------------------
# Section 1. Constants (every physical number carries its Class letter + source)
# ---------------------------------------------------------------------------

#: Engineering tolerance of the TZ 62.6 mass balance (kg). Sim-scale batches
#: (~1e3-1e6 kg) sit orders of magnitude inside double-precision round-trip.
BALANCE_EPS: float = 1e-9

#: Class-C. The regrade threshold: a heap is worth re-grinding only above it.
#: Anchor: industrial tailings retreatment reworks Cu residues at ~0.3-1.5
#: wt% Cu (flotation retreatment of legacy tailings dams) and Fe tailings at
#: ~8-15 wt% Fe (magnetite-tails re-beneficiation); the gate takes the
#: CONSERVATIVE end for the metals: 0.3 wt% = 0.003. Fe-class heaps sit ~25x
#: above it and pass comfortably; genuinely barren dust refuses honestly.
MIN_REGRADE_WT: float = 0.003

#: Class-C. Minimum campaign batch (kg): a retreatment shorter than ~1 h of
#: line throughput never pays its mobilization -- 1 t at the rate below is
#: ~67 min, the campaign floor. Smaller heaps accumulate in the pond instead.
MIN_REPROCESS_BATCH_KG: float = 1000.0

#: Class-C. Specific-energy multiplier of the retreatment pass over the
#: PRIMARY smelt band, per kg of product: re-grinding to re-liberation sizes
#: roughly doubles-to-triples the specific energy of the primary comminution
#: circuit (fine-grind energy curves: regrind ~30-70 kWh/t vs primary
#: ~10-20 kWh/t; conservative low end), and the feed is poorer on top.
REGRIND_ENERGY_MULT: float = 2.0

#: Class-C. Throughput of the mobile regrind line (kg/min): compact mobile
#: crusher+grinder trains process ~1-5 t/h of rock; the conservative end
#: ~0.9 t/h = 15 kg/min (the VON smelter rig is a mobile plant, not a fixed
#: mill). One sim tick is one sim minute (core/si.py), so time_min is
#: tick-native arithmetic.
REPROCESS_RATE_KG_PER_MIN: float = 15.0

#: Class-C. SECOND-pass recovery, as a share OF THE RESIDUAL, per material
#: (the route table's own material granularity -- TZ 62.4 forbids one
#: universal recovery coefficient for all deposits; there is NO universal
#: coefficient here either). Band anchor: a re-milled second pass recovers
#: ~55-70% of the residual -- the grind is finer (liberation improves)
#: but the first pass already took the easy liberated grains. Every entry
#: is pinned STRICTLY BELOW the first-pass shares of the carriers that feed
#: it (world/ore_deposits.RECOVERY_ROUTES, tests/test_tailings.py):
#:   Steel-304        0.65 -- magnetic re-beneficiation of Fe tails: mid-band
#:   Copper-C110      0.55 -- re-flotation of fine Cu tails: conservative end
#:   Ti-6Al-4V        0.60 -- mineral-sands gravity/magnetic re-runs
#:   Al-6061-T6       0.55 -- re-leach of clay/anorthite tails: conservative end
#:   Si-monocrystal   0.60 -- quartz re-cleaning re-runs
RECOVERY_SECOND_PASS: dict[str, float] = {
    "Steel-304": 0.65,
    "Copper-C110": 0.55,
    "Ti-6Al-4V": 0.60,
    "Al-6061-T6": 0.55,
    "Si-monocrystal": 0.60,
}

#: The routable material set (refinery's own one-carrier-one-target table).
_ROUTABLE: frozenset[str] = frozenset(ELEMENT_MATERIAL.values())

#: Suffix of a re-processed heap's id (lineage convention, not a number).
REPROCESSED_HEAP_SUFFIX: str = ":re"

# ---------------------------------------------------------------------------
# Section 2. The books (frozen; deterministic arithmetic on the drawn facts)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TailingsBook:
    """One tailings heap and its FULL composition (TZ 62.7).

    ``tailings_kg`` is the heap mass; its composition is the residual
    realized content (what the creating pass did NOT recover, per VON
    material), the residual water, and the gangue -- closing exactly:
    ``sum(residual_content) + residual_water_kg + gangue_kg == tailings_kg``.
    The creating pass closes the wider TZ 62.6 identity against the drawn
    feed: ``residual + water + gangue + first_pass_yield + vents ==
    source_batch_kg`` (the vents term is implied: source - yield - heap).
    """

    heap_id: str
    source_batch_kg: float
    first_pass_yield_kg: float
    tailings_kg: float
    residual_content: dict[str, float]
    residual_water_kg: float
    gangue_kg: float
    grade_residual_wt: float
    created_tick: int
    typed: bool

    @property
    def residual_useful_kg(self) -> float:
        """The heap's total residual useful mass (kg)."""
        return sum(self.residual_content.values())

    @property
    def implied_vents_kg(self) -> float:
        """The vented route gas of the creating pass (kg), by difference."""
        return (
            self.source_batch_kg
            - self.first_pass_yield_kg
            - self.tailings_kg
        )

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view of the book (save/load + the seam's payloads)."""
        return {
            "heap_id": self.heap_id,
            "source_batch_kg": self.source_batch_kg,
            "first_pass_yield_kg": self.first_pass_yield_kg,
            "tailings_kg": self.tailings_kg,
            "residual_content": dict(self.residual_content),
            "residual_water_kg": self.residual_water_kg,
            "gangue_kg": self.gangue_kg,
            "grade_residual_wt": self.grade_residual_wt,
            "created_tick": self.created_tick,
            "typed": self.typed,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TailingsBook:
        """Rebuild a book from its JSON view, REFUSING tampered numbers.

        Validates finiteness, the heap-composition identity, the grade
        definition and a non-negative implied vent stream to BALANCE_EPS;
        raises ValueError on any violation (a heap that will not balance
        never enters the sim again).
        """
        d = dict(data)
        book = cls(
            heap_id=str(d["heap_id"]),
            source_batch_kg=_nonneg("source_batch_kg", d["source_batch_kg"]),
            first_pass_yield_kg=_nonneg(
                "first_pass_yield_kg", d["first_pass_yield_kg"]
            ),
            tailings_kg=_nonneg("tailings_kg", d["tailings_kg"]),
            residual_content={
                str(m): _nonneg(f"residual_content[{m!r}]", v)
                for m, v in dict(d["residual_content"]).items()
            },
            residual_water_kg=_nonneg(
                "residual_water_kg", d.get("residual_water_kg", 0.0)
            ),
            gangue_kg=_nonneg("gangue_kg", d["gangue_kg"]),
            grade_residual_wt=_nonneg("grade_residual_wt", d["grade_residual_wt"]),
            created_tick=int(d["created_tick"]),
            typed=bool(d["typed"]),
        )
        residual = book.residual_useful_kg
        heap = residual + book.residual_water_kg + book.gangue_kg
        if abs(heap - book.tailings_kg) > BALANCE_EPS:
            raise ValueError(
                f"heap {book.heap_id!r} composition does not close: "
                f"residual {residual:.6f} + water {book.residual_water_kg:.6f} "
                f"+ gangue {book.gangue_kg:.6f} = {heap:.6f} "
                f"!= tailings {book.tailings_kg:.6f}"
            )
        grade = residual / book.tailings_kg if book.tailings_kg > 0.0 else 0.0
        if abs(grade - book.grade_residual_wt) > BALANCE_EPS:
            raise ValueError(
                f"heap {book.heap_id!r} grade {book.grade_residual_wt!r} "
                f"!= residual/tailings {grade!r}"
            )
        if book.implied_vents_kg < -BALANCE_EPS:
            raise ValueError(
                f"heap {book.heap_id!r} implies negative vents "
                f"({book.implied_vents_kg:.6f} kg) -- tampered facts"
            )
        return book


@dataclass(frozen=True)
class ReprocessPlan:
    """The re-processing campaign for ONE heap (its own process, TZ 62.7).

    ``yield_kg`` is a SECOND-pass recovery BELOW the first-pass route share
    (of the RESIDUAL, per material); ``energy_kj`` is per kg of product
    ABOVE the primary smelt band (the REGRIND_ENERGY_MULT multiplier);
    ``new_tailings_kg`` is the LEANER second heap -- never zero.
    """

    heap_id: str
    target_material: str
    residual_kg: float
    yield_kg: float
    energy_kj: float
    time_min: float
    wear: float
    new_tailings_kg: float
    grade_residual_wt: float

    def summary(self) -> str:
        """One deterministic human line (the seam's log / the AI layer)."""
        return (
            f"reprocess {self.heap_id}: {self.yield_kg:.1f} kg "
            f"{self.target_material} from {self.residual_kg:.1f} kg residual "
            f"in a grade-{self.grade_residual_wt:.3%} heap -> "
            f"{self.new_tailings_kg:.1f} kg leaner heap | "
            f"{self.energy_kj:.0f} kJ, {self.time_min:.0f} min, "
            f"wear +{self.wear:.5f}"
        )

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view of the plan (the seam's action payloads)."""
        return {
            "heap_id": self.heap_id,
            "target_material": self.target_material,
            "residual_kg": self.residual_kg,
            "yield_kg": self.yield_kg,
            "energy_kj": self.energy_kj,
            "time_min": self.time_min,
            "wear": self.wear,
            "new_tailings_kg": self.new_tailings_kg,
            "grade_residual_wt": self.grade_residual_wt,
        }


@dataclass(frozen=True)
class ReprocessOutcome:
    """What one executed re-process pass delivered and left behind."""

    produced_kg: float
    fused_kg: float
    energy_kj: float
    wear: float
    time_min: float
    tailings: TailingsBook

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view of the outcome (the seam's event payloads)."""
        return {
            "produced_kg": self.produced_kg,
            "fused_kg": self.fused_kg,
            "energy_kj": self.energy_kj,
            "wear": self.wear,
            "time_min": self.time_min,
            "tailings": self.tailings.to_dict(),
        }


# ---------------------------------------------------------------------------
# Section 3. The validation helpers (the TZ 62.6 gate)
# ---------------------------------------------------------------------------


def _nonneg(name: str, value: float) -> float:
    """Coerce one mass and refuse NaN/inf/negative inputs."""
    v = float(value)
    if not math.isfinite(v) or v < 0.0:
        raise ValueError(
            f"{name} must be a finite non-negative mass, got {value!r}"
        )
    return v


def _check_balance(
    heap_id: str,
    residual_kg: float,
    water_kg: float,
    gangue_kg: float,
    produced_kg: float,
    offheap_kg: float,
    drawn_kg: float,
) -> None:
    """The TZ 62.6 chemical balance, to BALANCE_EPS (ValueError on drift)."""
    total = residual_kg + water_kg + gangue_kg + produced_kg + offheap_kg
    if abs(total - drawn_kg) > BALANCE_EPS:
        raise ValueError(
            f"mass balance violated for heap {heap_id!r} (TZ 62.6): residual "
            f"{residual_kg:.6f} + water {water_kg:.6f} + gangue {gangue_kg:.6f} "
            f"+ produced {produced_kg:.6f} + vents/fused {offheap_kg:.6f} = "
            f"{total:.6f} != drawn {drawn_kg:.6f} (tol {BALANCE_EPS})"
        )


def _dominant_routable(content: Mapping[str, float]) -> str | None:
    """The drawn book's dominant ROUTABLE material (deterministic inference
    for callers that did not record the smelt's target; ties alphabetical).
    None when nothing routable is booked -- the product then came from the
    unbooked fallback share and eats gangue, never booked content."""
    cands = [m for m in content if m in _ROUTABLE]
    if not cands:
        return None
    return sorted(cands, key=lambda m: (-content[m], m))[0]


# ---------------------------------------------------------------------------
# Section 4. The first-pass factory (the smelt seam's heap book)
# ---------------------------------------------------------------------------


def legacy_residual_estimate(
    feed_kg: float, produced_kg: float, frac_eff: float
) -> float:
    """The CRUST_FRACTION-fallback-share residual estimate of a LEGACY pass.

    The legacy smelt modeled the drawn feed's useful content as
    ``feed * frac_eff`` (the body-wide fallback, the seam's frac when no
    books ride) and produced ``produced_kg`` of the target; what that MEAN
    arithmetic leaves behind is ``max(0, feed*frac_eff - produced)`` --
    exactly 0 for a pass that ran to its cap (the typical legacy smelt).
    This is an ESTIMATE for the AI layer's information, never a composition
    claim: a body-wide mean is not a parcel fact, and the legacy book keeps
    an honestly empty residual either way (the re-process gain is 0-able).
    """
    drawn = _nonneg("feed_kg", feed_kg)
    produced = _nonneg("produced_kg", produced_kg)
    frac = float(frac_eff)
    if not (math.isfinite(frac) and 0.0 < frac <= 1.0):
        raise ValueError(f"frac_eff must be in (0, 1], got {frac_eff!r}")
    return max(0.0, drawn * frac - produced)


def book_from_smelt(
    feed_kg: float,
    produced_kg: float,
    drawn_book: Mapping[str, float],
    frac_eff: float,
    vents_kg: float,
    heap_id: str,
    tick: int,
    *,
    material: str | None = None,
    residual_water_kg: float = 0.0,
) -> TailingsBook:
    """Derive the heap book from the FIRST-PASS facts (the smelt seam).

    Parameters (all deterministic facts of the finished pass):
      feed_kg        -- the drawn feed mass the balance closes on. The seam
                       convention: pass the drawn feed NET OF the fused slag
                       (``feed_used - slag``) so the booked heap lands
                       exactly on the returned tailings; passing the raw
                       feed_used books the fused clinker inside the gangue
                       instead. Either convention closes exactly.
      produced_kg    -- the pass's delivered product.
      drawn_book     -- the drawn share's realized content {VON material: kg}
                       (the seam drains the pile's book the drain_contained
                       way). EMPTY mapping = legacy untyped ore.
      frac_eff       -- the pile's effective fraction the pass ran at (the
                       legacy world: the CRUST_FRACTION fallback; validated
                       to (0, 1]; see legacy_residual_estimate).
      vents_kg       -- the drawn FEED's share of the vented route gas
                       (carbonates: the self-contained CO2 mass; sulfide
                       roasts: the S mass -- the SO2's oxygen is a reagent
                       input the seam books, never feed mass; TZ 62.6).
      heap_id, tick  -- the new heap's id and the sim tick of the pass.
      material       -- optional explicit smelt target; None infers the drawn
                       book's dominant routable entry (the seam always knows
                       and passes it).
      residual_water_kg -- optional drawn-feed residual water riding the
                       heap (the B-1 water books' feed-side companion).

    Typed batch: the residual is the drawn content MINUS the smelt's booked
    product (only the target's share is reduced; the other materials ride
    intact) and the vents leave through the GANGUE (the venting carriers
    book no routable content, or vent their non-target share). Legacy
    batch: typed=False, an honestly EMPTY residual, grade 0 -- see the
    module docstring for the degradation contract.

    Raises ValueError when the facts violate the TZ 62.6 balance (drawn
    content above the drawn feed, or content+product+vents over-drawing it).
    """
    drawn = _nonneg("feed_kg", feed_kg)
    if drawn <= 0.0:
        raise ValueError("a tailings book needs a drawn batch (feed_kg > 0)")
    produced = _nonneg("produced_kg", produced_kg)
    vents = _nonneg("vents_kg", vents_kg)
    water = _nonneg("residual_water_kg", residual_water_kg)
    frac = float(frac_eff)
    if not (math.isfinite(frac) and 0.0 < frac <= 1.0):
        raise ValueError(f"frac_eff must be in (0, 1], got {frac_eff!r}")

    content: dict[str, float] = {}
    for mat, kg in dict(drawn_book or {}).items():
        v = _nonneg(f"drawn_book[{mat!r}]", kg)
        if v > 0.0:
            content[str(mat)] = content.get(str(mat), 0.0) + v
    if content and sum(content.values()) > drawn + BALANCE_EPS:
        raise ValueError(
            f"drawn content {sum(content.values()):.6f} kg exceeds the drawn "
            f"feed {drawn:.6f} kg -- the facts violate the TZ 62.6 balance"
        )

    residual = dict(content)
    if content:  # typed batch: the product bites ONLY its target's share
        target = (
            material if material is not None else _dominant_routable(content)
        )
        booked = (
            min(content.get(target, 0.0), produced)
            if target is not None
            else 0.0
        )
        if booked > 0.0:
            left = content[target] - booked
            if left > 0.0:
                residual[target] = left
            else:
                residual.pop(target, None)

    gangue = drawn - sum(residual.values()) - water - produced - vents
    if gangue < -BALANCE_EPS:
        raise ValueError(
            f"the drawn facts over-draw the feed (TZ 62.6): residual "
            f"{sum(residual.values()):.6f} + water {water:.6f} + produced "
            f"{produced:.6f} + vents {vents:.6f} > drawn {drawn:.6f} kg"
        )
    gangue = max(0.0, gangue)
    heap = sum(residual.values()) + water + gangue
    grade = sum(residual.values()) / heap if heap > 0.0 else 0.0
    _check_balance(
        heap_id, sum(residual.values()), water, gangue, produced, vents, drawn
    )
    return TailingsBook(
        heap_id=str(heap_id),
        source_batch_kg=drawn,
        first_pass_yield_kg=produced,
        tailings_kg=heap,
        residual_content=residual,
        residual_water_kg=water,
        gangue_kg=gangue,
        grade_residual_wt=grade,
        created_tick=int(tick),
        typed=bool(content),
    )


# ---------------------------------------------------------------------------
# Section 4.5. The physical-separation heap (GEO-12 slice 2, TZ 62.4/62.7)
# ---------------------------------------------------------------------------


def book_from_beneficiation(
    parcel_kg: float,
    process_water_kg: float,
    concentrate_kg: float,
    concentrate_content: Mapping[str, float],
    residual_content: Mapping[str, float],
    heap_id: str,
    tick: int,
    *,
    method: str,
    heap_water_kg: float,
    off_stream_kg: float = 0.0,
) -> TailingsBook:
    """Derive the heap book from a BENEFICIATION campaign's facts.

    The physical-separation sibling of ``book_from_smelt`` (TZ 62.4:
    the circuit parcel -> concentrate + tailings; TZ 62.7: the tails
    keep their composition). The stream semantics map onto the
    TailingsBook fields one-to-one:

    * ``source_batch_kg`` = parcel + process water (everything the
      campaign took in);
    * ``first_pass_yield_kg`` = the CONCENTRATE mass (the campaign's
      product stream);
    * ``implied_vents_kg`` = source - yield - heap = the OFF-stream
      (the water a DRY method drove off as vapor -- a booked counter,
      never a silent discard; 0 for the wet methods);
    * the heap closes exactly: residual + water + gangue == tailings,
      with the gangue DERIVED from the identity so an over-drawn fact
      cannot hide (the same TZ 62.6 gate, the same BALANCE_EPS).

    Parameters (all deterministic facts of the finished campaign):
      parcel_kg          -- the mined batch the circuit drew.
      process_water_kg   -- the wet method's drawn process water (0 for
                            the dry methods); it rides the heap (the
                            slurry pond -- real tailings leave as pulp).
      concentrate_kg     -- the concentrate mass out.
      concentrate_content -- the concentrate's realized content (the
                            seam loads it into the smelt books); only
                            validated here for the <= mass invariant.
      residual_content   -- the heap's residual realized content per VON
                            material (what the method did NOT recover --
                            INCLUDING the non-amenable carriers' rows,
                            never a silent loss).
      heap_id, tick      -- the new heap's id and the sim tick.
      method             -- the circuit's method name (provenance).
      heap_water_kg      -- the water mass riding the heap (the parcel's
                            own residual water + the process water).
      off_stream_kg      -- the dried-off vapor mass (electrostatic
                            campaigns; 0 otherwise).

    Raises ValueError on any violated fact (NaN/negative masses,
    concentrate content above the concentrate mass, the residual rows
    above the heap, a campaign that over-draws the parcel). The returned
    heap is re-processable through the SAME re-mill machinery (the
    grade/routability gates apply unchanged).
    """
    parcel = _nonneg("parcel_kg", parcel_kg)
    proc_water = _nonneg("process_water_kg", process_water_kg)
    conc = _nonneg("concentrate_kg", concentrate_kg)
    off = _nonneg("off_stream_kg", off_stream_kg)
    heap_water = _nonneg("heap_water_kg", heap_water_kg)
    if parcel <= 0.0:
        raise ValueError("a beneficiation heap needs a parcel (parcel_kg > 0)")
    source = parcel + proc_water
    conc_rows: dict[str, float] = {}
    for mat, kg in dict(concentrate_content or {}).items():
        v = _nonneg(f"concentrate_content[{mat!r}]", kg)
        if v > 0.0:
            conc_rows[str(mat)] = conc_rows.get(str(mat), 0.0) + v
    if conc_rows and sum(conc_rows.values()) > conc + BALANCE_EPS:
        raise ValueError(
            f"concentrate content {sum(conc_rows.values()):.6f} kg exceeds "
            f"the concentrate mass {conc:.6f} kg -- violated B-1 invariant"
        )
    residual: dict[str, float] = {}
    for mat, kg in dict(residual_content or {}).items():
        v = _nonneg(f"residual_content[{mat!r}]", kg)
        if v > 0.0:
            residual[str(mat)] = residual[str(mat)] + v if str(mat) in residual else v
    heap = source - conc - off
    if heap < -BALANCE_EPS:
        raise ValueError(
            f"campaign {method!r} over-draws the parcel: concentrate "
            f"{conc:.6f} + off-stream {off:.6f} > parcel+water {source:.6f}"
        )
    heap = max(0.0, heap)
    if sum(residual.values()) + heap_water > heap + BALANCE_EPS:
        raise ValueError(
            f"heap {heap_id!r}: residual {sum(residual.values()):.6f} + water "
            f"{heap_water:.6f} exceed the heap mass {heap:.6f} kg"
        )
    gangue = heap - sum(residual.values()) - heap_water
    if gangue < -BALANCE_EPS:
        raise ValueError(f"heap {heap_id!r}: the campaign facts over-draw the heap")
    gangue = max(0.0, gangue)
    _check_balance(
        heap_id,
        sum(residual.values()),
        heap_water,
        gangue,
        conc,
        off,
        source,
    )
    grade = sum(residual.values()) / heap if heap > 0.0 else 0.0
    return TailingsBook(
        heap_id=str(heap_id),
        source_batch_kg=source,
        first_pass_yield_kg=conc,
        tailings_kg=heap,
        residual_content=residual,
        residual_water_kg=heap_water,
        gangue_kg=gangue,
        grade_residual_wt=grade,
        created_tick=int(tick),
        typed=bool(residual),
    )


# ---------------------------------------------------------------------------
# Section 5. The re-process plan + executor (a process of its own, TZ 62.7)
# ---------------------------------------------------------------------------


def reprocess_plan(
    book: TailingsBook, *, material: str | None = None
) -> ReprocessPlan | None:
    """The feasibility gate + campaign plan for one heap (None = refused).

    Re-processable ONLY when ALL hold:
      * the heap's grade is at or above MIN_REGRADE_WT (the Class-C metal
        retreatment floor; legacy heaps sit at 0 and refuse honestly);
      * the heap is at least MIN_REPROCESS_BATCH_KG (the campaign floor);
      * the residual's material is routable (a refinery ELEMENT_MATERIAL
        value with a second-pass share in the table).

    One pass, ONE target (the refinery's own one-carrier-one-target rule):
    ``material=None`` reworks the dominant routable residual; a multi-material
    heap needs one campaign per material, each leaving its own leaner heap.
    The plan's yield is a share OF THE RESIDUAL strictly below the first-pass
    route share; the energy is the primary smelt band times
    REGRIND_ENERGY_MULT per kg of product; the new heap is LEANER and NEVER
    zero (the TZ forbids "everything vanished").
    """
    if book.tailings_kg < MIN_REPROCESS_BATCH_KG:
        return None
    if book.grade_residual_wt < MIN_REGRADE_WT:
        return None
    if material is None:
        target = _dominant_routable(book.residual_content)
    else:
        target = material if material in book.residual_content else None
    if target is None or target not in _ROUTABLE:
        return None
    share = RECOVERY_SECOND_PASS.get(target)
    if share is None or share <= 0.0:
        return None  # a routable material with no second-pass table: refuse
    residual = float(book.residual_content[target])
    if residual <= 0.0:
        return None
    yield_kg = residual * share
    fused = book.tailings_kg * SMELT_SLAG_FRACTION
    new_tailings = book.tailings_kg - yield_kg - fused
    if new_tailings <= BALANCE_EPS:
        return None  # never a vanishing heap
    return ReprocessPlan(
        heap_id=book.heap_id,
        target_material=target,
        residual_kg=residual,
        yield_kg=yield_kg,
        energy_kj=(
            SMELT_E_J_PER_KG[target] * REGRIND_ENERGY_MULT * yield_kg / 1000.0
        ),
        time_min=book.tailings_kg / REPROCESS_RATE_KG_PER_MIN,
        wear=SMELTER_WEAR_PER_KG * book.tailings_kg,
        new_tailings_kg=new_tailings,
        grade_residual_wt=book.grade_residual_wt,
    )


def apply_reprocess(
    book: TailingsBook, plan: ReprocessPlan
) -> ReprocessOutcome:
    """Execute one campaign: the product out, the LEANER heap left behind.

    The whole heap is the campaign batch. Streams (TZ 62.6): the product
    (``plan.yield_kg``, delivered as planned), the fused share of the
    production ledger (``SMELT_SLAG_FRACTION`` of the drawn heap -- the same
    2% clinker the primary smelt pays, overboard), and the new heap whose
    residual is the RESIDUAL OF THE RESIDUAL: every content row and the
    residual water decay by the fused-bitten survive share (the smelt_books
    geometry for a full draw), the target additionally gives up the yield.
    The second pass adds NO new vent stream: the heap's carbonates/sulfides
    vented in the first pass (a retreatment of post-vent gangue vents no
    gas it does not carry -- an honest floor, extendable at the seam).

    Validates the same TZ 62.6 balance on the new book, refuses stale or
    forged plans (heap mismatch, yield above the heap's facts, a vanishing
    residual) with ValueError, and never returns a zero heap.
    """
    if plan.heap_id != book.heap_id:
        raise ValueError(
            f"plan {plan.heap_id!r} does not belong to heap {book.heap_id!r}"
        )
    drawn = book.tailings_kg
    if drawn <= 0.0:
        raise ValueError("an empty heap cannot be re-processed")
    if abs(plan.grade_residual_wt - book.grade_residual_wt) > BALANCE_EPS:
        raise ValueError(
            f"plan grade {plan.grade_residual_wt!r} does not match heap "
            f"{book.heap_id!r} grade {book.grade_residual_wt!r}"
        )
    target = plan.target_material
    yield_kg = _nonneg("plan.yield_kg", plan.yield_kg)
    fused = drawn * SMELT_SLAG_FRACTION
    decay = 1.0 - fused / drawn

    if yield_kg > book.residual_content.get(target, 0.0) * decay + BALANCE_EPS:
        raise ValueError(
            f"plan yield {yield_kg:.6f} kg exceeds heap {book.heap_id!r} "
            f"residual {book.residual_content.get(target, 0.0):.6f} kg "
            f"bitten by the fused share -- a forged or stale plan"
        )
    new_content = {
        m: v * decay for m, v in sorted(book.residual_content.items())
    }
    new_content[target] = new_content.get(target, 0.0) - yield_kg
    if new_content[target] <= 0.0:
        new_content.pop(target, None)
    residual_left = sum(new_content.values())
    if residual_left <= BALANCE_EPS and book.residual_useful_kg > BALANCE_EPS:
        raise ValueError(
            f"heap {book.heap_id!r}: the campaign would vanish the residual "
            f"(TZ 62.7 forbids 'everything vanished') -- a forged plan"
        )
    new_water = book.residual_water_kg * decay
    new_gangue = drawn - residual_left - new_water - yield_kg - fused
    if new_gangue < -BALANCE_EPS:
        raise ValueError(
            f"heap {book.heap_id!r}: the campaign facts over-draw the heap"
        )
    new_gangue = max(0.0, new_gangue)
    new_heap = residual_left + new_water + new_gangue
    if new_heap <= BALANCE_EPS:
        raise ValueError(
            f"heap {book.heap_id!r}: the campaign would leave a zero heap"
        )
    _check_balance(
        book.heap_id, residual_left, new_water, new_gangue, yield_kg,
        fused, drawn,
    )
    if abs(plan.new_tailings_kg - new_heap) > BALANCE_EPS:
        raise ValueError(
            f"plan's projected heap {plan.new_tailings_kg:.6f} kg != the "
            f"executed {new_heap:.6f} kg -- a stale plan"
        )
    new_book = TailingsBook(
        heap_id=book.heap_id + REPROCESSED_HEAP_SUFFIX,
        source_batch_kg=drawn,
        first_pass_yield_kg=yield_kg,
        tailings_kg=new_heap,
        residual_content=new_content,
        residual_water_kg=new_water,
        gangue_kg=new_gangue,
        grade_residual_wt=(residual_left / new_heap if new_heap > 0.0 else 0.0),
        created_tick=book.created_tick,
        typed=book.typed,
    )
    return ReprocessOutcome(
        produced_kg=yield_kg,
        fused_kg=fused,
        energy_kj=plan.energy_kj,
        wear=plan.wear,
        time_min=plan.time_min,
        tailings=new_book,
    )


__all__ = [
    "BALANCE_EPS",
    "MIN_REGRADE_WT",
    "MIN_REPROCESS_BATCH_KG",
    "RECOVERY_SECOND_PASS",
    "REGRIND_ENERGY_MULT",
    "REPROCESSED_HEAP_SUFFIX",
    "REPROCESS_RATE_KG_PER_MIN",
    "ReprocessOutcome",
    "ReprocessPlan",
    "TailingsBook",
    "apply_reprocess",
    "book_from_beneficiation",
    "book_from_smelt",
    "legacy_residual_estimate",
    "reprocess_plan",
]
