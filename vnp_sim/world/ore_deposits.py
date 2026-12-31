"""GEO-3: typed ore deposits and deep geology (TZ-PLANETARY-GEOLOGY 12-15).

This is the GEO-3 batch: audit level D (reports/PLANETARY-GEOLOGY-BASELINE-
AUDIT.md section 12) -- the physically meaningful deposit model ABOVE the
GEO-2 provinces (``world/geology.py``, read-only here) and the GEO-1 catalog
(``world/mineralogy.py``, extended additively this batch with the amorphous
phases, the smectite/chlorite end members and their rocks).

What the batch closes
---------------------
* TZ section 12 -- the full ``DepositModel`` record: identification (type,
  province, host rock, mineral association, origin), spatial (center, area,
  shape, thickness, depth, heterogeneity, structure tie), composition (ore
  assemblage, target grade, impurities, volatiles free-vs-structural),
  physical (density, hardness, porosity, abrasiveness, stability,
  permeability), reserves (rock kg -> ore kg -> contained kg -> recoverable
  kg) and accessibility (depth class, dip, surface state, hazards, drill
  class, overburden). Every field has a physical interpretation and a unit.
* TZ section 13 -- causally gated deposit TYPES. The vocabulary is exactly
  the ``deposit_classes`` forward link the GEO-2 archetypes already carry
  (16 names); each type states the process that must have acted ON THE
  PROVINCE (any-of semantics), the body-level gate, its carriers from the
  catalog, its host rocks, and Class-B literature bands for depth /
  thickness / area / grade. A type with no premise NEVER appears -- the
  "random type" of the legacy generator is impossible by construction.
* TZ section 14 -- the concentration semantics, never mixed: the ORE SHARE
  (ore assemblage wt-fraction of the rock), the TARGET GRADE (wt-fraction
  of the useful component IN THE DEPOSIT ROCK, computed from the carriers'
  exact stoichiometry -- element content, never a decorative number), the
  oxide-bucket equivalent alongside (never merged with the element grade),
  and the RECOVERABLE share from the per-carrier route table. The mass
  chain rock -> ore -> contained -> recoverable is monotone and
  mass-conserving: high grade NEVER inflates the rock mass (the TZ's own
  1 Mt / 5 % example is structurally impossible to misreport).
* TZ section 15.4 -- the bounded subsurface discretization: a documented
  3-layer column per body class (cover / upper crust / deep), the deposit
  centers pinned inside their named layer. No 3-D arrays (audit laziness).
* TZ section 15.5 -- detail-on-demand: ``local_detail`` refines the
  WITHIN-deposit grade texture deterministically from the deposit id, is
  mass-conserving by construction, and NEVER rewrites the deposit's own
  physical parameters (the TZ's "refinement must not change the truth").

Stream discipline
-----------------
All draws come from the module's OWN stream, derived exactly the GEO-2 way
(``weather.py:143`` precedent)::

    generator(stream_seed(episode_seed, f"geo:{planet_id}:deposits"))

No surface stream is received or consumed; the legacy ``world/deposits.py``
grid (the P1-T05 mass carrier the runtime mines) is untouched byte-for-byte.
The typed layer is a pure overlay imported only by tests: wiring it into
``snapshot_for`` / intel / economy is the GEO-4/GEO-6 step with its own
protocol bump and anchor differential (registered, owner-visible -- never
done silently here).

Mass-truth statement (two carriers, one truth, stated honestly)
---------------------------------------------------------------
The typed model states the GEOLOGICAL endowment of a district-scale body
(rock kg from geometry: area x thickness x density -- never inflated by
grade). The legacy per-cell abundance grid remains the EXTRACTABLE-mass
carrier the current mining loop consumes. The two describe the same ground
at two resolutions; the reconciliation protocol (typed reserves vs mined
cells) is the registered GEO-6 seam, priced with its own differential --
until then no runtime line reads this module (anchors byte-identical).

Reserve epistemics: every deposit is ``inferred`` -- "indicated/confirmed"
are KNOWLEDGE classes that only instruments (GEO-4) and hypothesis updating
(GEO-5) can award; the truth layer carries physics, not exploration status.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, replace

import numpy as np

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.world import geochem, mineralogy
from vnp_sim.world.geology import (
    GeologicalHistory,
    PlanetFacts,
    ProvinceMap,
    ProvinceModel,
)

# ---------------------------------------------------------------------------
# Section 1. Subsurface columns (TZ section 15.4: the bounded discretization)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SubsurfaceLayer:
    """One depth interval of the bounded subsurface discretization.

    ``top_m`` is the depth below the surface where the layer starts; bounds
    are [top_m, top_m + thickness_m]. Three layers per body class -- enough
    to place deposits at physically distinct depths, small enough to honour
    the audit's laziness rule (no 3-D arrays, TZ section 15.4's "limited
    depth discretization" is explicit).
    """

    name: str
    top_m: float
    thickness_m: float
    note: str = ""


def _icy_body(planet: PlanetFacts, history: GeologicalHistory) -> bool:
    """The same icy gate the GEO-2 province partition uses (one truth)."""
    return (
        planet.landscape == "icy"
        or history.primary_composition in ("icy", "hydrated")
        or history.water_history == "ice-dominated"
    )


_ICE_COLUMN: tuple[SubsurfaceLayer, ...] = (
    SubsurfaceLayer(
        "cover", 0.0, 500.0,
        "cold-trap fills, dust blankets, altered regolith and near-surface "
        "brine residues (the excavational zone)"),
    SubsurfaceLayer(
        "upper-crust", 500.0, 2500.0,
        "ice-dominated crust with hydrated silicate load (the Dawn-era "
        "Ceres interpretation is brine-fraction Class-B)"),
    SubsurfaceLayer(
        "deep-crust", 3000.0, 20000.0,
        "hydrated silicate mantle; a deep brine reservoir is the "
        "cryovolcanism-body interpretation, not a measurement"),
)

_ROCKY_COLUMN: tuple[SubsurfaceLayer, ...] = (
    SubsurfaceLayer(
        "cover", 0.0, 500.0,
        "regolith blanket, crater fill and megaregolith; the sedimentary, "
        "evaporitic and impact-hosted bodies live here (the excavational "
        "zone; basin fills reach a few hundred metres)"),
    SubsurfaceLayer(
        "upper-crust", 500.0, 3500.0,
        "competent crust: flow stacks, vein systems, intrusions and their "
        "thermal haloes"),
    SubsurfaceLayer(
        "deep-crust", 4000.0, 36000.0,
        "lower crust to upper mantle: layered-intrusion cumulates and the "
        "deep magmatic segregations (deep-drill territory)"),
)


def subsurface_column(
    planet: PlanetFacts, history: GeologicalHistory
) -> tuple[SubsurfaceLayer, ...]:
    """The body's documented layer column (constants, zero draws)."""
    return _ICE_COLUMN if _icy_body(planet, history) else _ROCKY_COLUMN


def _layer_of(column: tuple[SubsurfaceLayer, ...],
              name: str) -> SubsurfaceLayer:
    for layer in column:
        if layer.name == name:
            return layer
    raise KeyError(f"no subsurface layer {name!r} in the column")


# ---------------------------------------------------------------------------
# Section 2. Carrier semantics (TZ section 14): targets and recovery routes
# ---------------------------------------------------------------------------

#: Target-component semantics per carrier phase. ``kind`` is one of
#: "element" (content from the exact stoichiometry), "h2o-free" (free ice
#: water), "h2o-structural" (bound water -- costs decomposition energy,
#: priced in GEO-6). These are the TZ section 14 distinctions; they are
#: never merged into one number.
PHASE_TARGETS: dict[str, tuple[str, str]] = {
    # free water
    "water_ice": ("h2o-free", "H2O"),
    # structural-water carriers (the GEO-1 separation carries into grades)
    "antigorite": ("h2o-structural", "H2O"),
    "montmorillonite": ("h2o-structural", "H2O"),
    "nontronite": ("h2o-structural", "H2O"),
    "clinochlore": ("h2o-structural", "H2O"),
    "chamosite": ("h2o-structural", "H2O"),
    "gypsum": ("h2o-structural", "H2O"),
    "opal": ("h2o-structural", "H2O"),
    "palagonite": ("h2o-structural", "H2O"),
    # metals and their ores
    "ilmenite": ("element", "Ti"),
    "rutile": ("element", "Ti"),
    "magnetite": ("element", "Fe"),
    "hematite": ("element", "Fe"),
    "ferrihydrite": ("element", "Fe"),
    "native_iron": ("element", "Fe"),
    "awaruite": ("element", "Ni"),
    "chromite": ("element", "Cr"),
    "spinel": ("element", "Al"),
    "kaolinite": ("element", "Al"),
    "almandine": ("element", "Fe"),
    "anorthite": ("element", "Al"),
    "orthoclase": ("element", "Al"),
    "albite": ("element", "Na"),
    "natrite": ("element", "Na"),
    "halite": ("element", "Na"),
    "chalcopyrite": ("element", "Cu"),
    "native_copper": ("element", "Cu"),
    "pyrite": ("element", "S"),
    "troilite": ("element", "S"),
    "anhydrite": ("element", "S"),
    "oldhamite": ("element", "Ca"),
    "calcite": ("element", "Ca"),
    "quartz": ("element", "Si"),
    "basaltic_glass": ("element", "Si"),
    "impact_glass": ("element", "Si"),
    "hydroxylapatite": ("element", "P"),
    "enstatite": ("element", "Mg"),
    "forsterite": ("element", "Mg"),
    "diopside": ("element", "Mg"),
}

#: Preliminary per-carrier RECOVERY shares of the ore assemblage (Class-B
#: route table; GEO-6 prices the routes and stages the losses -- the values
#: state the demonstrated-route share of the contained component, physical
#: separation routes high, chemistry-locked phases lower).
RECOVERY_ROUTES: dict[str, float] = {
    "water_ice": 0.95,        # melt/sublimate with handling losses
    "native_iron": 0.95,      # magnetic/physical concentration
    "native_copper": 0.95,    # physical separation
    "awaruite": 0.95,         # the no-smelting Ni concept
    "magnetite": 0.90,        # magnetic separation + reduction
    "hematite": 0.90,         # beneficiation + reduction
    "ilmenite": 0.85,         # H2 reduction to Fe + TiO2 slag (lab-demos)
    "anorthite": 0.80,        # Al needs aggressive leaching routes
    "chalcopyrite": 0.80,     # flotation + smelting + refining
    "halite": 0.95,           # water leach
    "natrite": 0.90,          # water leach of the soluble salt
    "calcite": 0.85,          # calcination (CO2 byproduct mandatory)
    "dolomite": 0.85,
    "gypsum": 0.90,           # mild dehydration for water; rest plaster
    "anhydrite": 0.85,        # sulfate reduction
    "hydroxylapatite": 0.85,  # flotation after fine grinding
    "quartz": 0.90,
    "opal": 0.80,
    "rutile": 0.80,           # chlorination routes
    "chromite": 0.80,         # the only Cr route concept
    "spinel": 0.80,
    "antigorite": 0.80,       # dehydration demos release the water
    "montmorillonite": 0.75,
    "nontronite": 0.75,
    "clinochlore": 0.75,
    "chamosite": 0.75,
    "palagonite": 0.75,
    "troilite": 0.75,         # roasting (SO2 handling mandatory)
    "pyrite": 0.70,           # chemically locked; roasting penalty
    "basaltic_glass": 0.70,
    "impact_glass": 0.70,
    "ferrihydrite": 0.75,
    "enstatite": 0.70,
    "forsterite": 0.70,
    "diopside": 0.70,
    "albite": 0.70,           # alkali source only after aggressive leaching
    "orthoclase": 0.70,
    "almandine": 0.70,
    # GEO-12 slice 3 (TZ 62.9): the BORATE routes (Class-B) -- the
    # sodium borates run the demonstrated dissolution-recrystallization
    # refinery flowsheet (borax plants recover 80-90% of the B2O3; the
    # conservative 0.85), colemanite runs gravity concentration of the
    # bed (the Emet/Death Valley class, 70-80%; the conservative 0.75).
    "borax": 0.85,
    "kernite": 0.85,
    "colemanite": 0.75,
}
_DEFAULT_RECOVERY = 0.70  # unknown route: the honest floor, never optimism


def _recovery(pid: str) -> float:
    return RECOVERY_ROUTES.get(pid, _DEFAULT_RECOVERY)


#: Relative ABRASIVENESS per phase (the classical "free silica and hard
#: anhydrous oxides grind the bits" rule, as a documented 0-1 scale).
_ABRASIVENESS: dict[str, float] = {
    "quartz": 1.0, "opal": 0.8, "rutile": 0.9, "almandine": 0.9,
    "spinel": 0.8, "chromite": 0.7, "ilmenite": 0.7, "magnetite": 0.6,
    "hematite": 0.6, "anorthite": 0.4, "albite": 0.4, "orthoclase": 0.4,
    "forsterite": 0.5, "enstatite": 0.5, "diopside": 0.5, "antigorite": 0.3,
    "native_iron": 0.5, "native_copper": 0.4, "awaruite": 0.5,
    "troilite": 0.4, "pyrite": 0.5, "chalcopyrite": 0.5, "oldhamite": 0.3,
    "calcite": 0.2, "dolomite": 0.2, "gypsum": 0.1, "anhydrite": 0.3,
    "halite": 0.1, "natrite": 0.1, "hydroxylapatite": 0.4, "water_ice": 0.0,
    "basaltic_glass": 0.4, "impact_glass": 0.5, "palagonite": 0.2,
    "ferrihydrite": 0.3, "montmorillonite": 0.1, "nontronite": 0.2,
    "clinochlore": 0.2, "chamosite": 0.3, "muscovite": 0.2, "kaolinite": 0.1,
}


def _component_content(pid: str, kind: str, name: str) -> float:
    """The wt-fraction of one target component inside a carrier phase.

    element: exact stoichiometry (``phase_element_fractions``).
    h2o-free: free-water share (ice only -- hydration water is NEVER free).
    h2o-structural: the LOI-style H2O-equivalent of hydrous phases.
    """
    if kind == "h2o-free":
        return 1.0 if mineralogy.phase_is_ice(pid) else 0.0
    if kind == "h2o-structural":
        if mineralogy.phase_is_ice(pid):
            return 0.0  # free water is never counted as structural
        return mineralogy.phase_water_equivalent(pid)
    for el, frac in mineralogy.phase_element_fractions(pid):
        if el == name:
            return frac
    return 0.0


# ---------------------------------------------------------------------------
# Section 2.5. The processing routing (GEO-6: carriers -> VON materials)
# ---------------------------------------------------------------------------
#
# The WORLD side of the GEO-6 route table: one carrier's declared TARGET
# (PHASE_TARGETS, section 2 above) priced at the demonstrated route share
# and routed to the VON material whose process vocabulary the engineering
# layer owns (refinery.ELEMENT_MATERIAL / CARRIER_VENT -- the layer
# direction runs world -> engineering, never the reverse; the first
# draft's reverse edges were exactly what tests/test_layer_contracts
# caught).


def route_recovery(pid: str) -> float:
    """The demonstrated-route recovery share of one carrier (the public
    face of ``_recovery``; the honest 0.70 floor for unknown routes)."""
    return _recovery(pid)


def route_material(pid: str) -> str | None:
    """The VON material one carrier's TARGET feeds (None = gangue).

    Follows PHASE_TARGETS exactly: one carrier, one target component,
    never the "all elements" bookkeeping. Water targets (free/structural)
    return None HERE -- water books through the B-1 parcel mechanism,
    never through the composition table (TZ section 29.1).
    """
    from vnp_sim.engineering.refinery import ELEMENT_MATERIAL

    kind, name = PHASE_TARGETS.get(pid, ("element", ""))
    if kind in ("h2o-free", "h2o-structural"):
        return None
    return ELEMENT_MATERIAL.get(name)


def route_vent(pid: str) -> str | None:
    """The mandatory route byproduct gas of a carrier (None = none;
    the calcination/sulfide-roast rule, TZ section 27.3)."""
    from vnp_sim.engineering.refinery import CARRIER_VENT

    return CARRIER_VENT.get(pid)


def route_abrasiveness(pid: str) -> float:
    """GEO-11 slice 3 (TZ 61.5): the published relative ABRASIVENESS of
    a carrier phase (0-1) -- which impurities grind the bits (the
    classical free-silica / hard-anhydrous-oxide rule). The public face
    of the ``_ABRASIVENESS`` table (the route_recovery precedent: the
    processing-interference facts for the AI layer's knowledge summary;
    0.0 for phases the table does not carry)."""
    return _ABRASIVENESS.get(pid, 0.0)


def realized_contained(
    carriers: tuple[tuple[str, float], ...],
    ore_share: float,
    kg: float,
) -> dict[str, float]:
    """The realized per-material content of ONE mined batch (kg of rock).

    Pure stoichiometry x the route table: for every carrier phase with a
    VON-routable target, ``kg * ore_share * carrier_share *
    target_content(carrier) * recovery(carrier)`` books to its material
    (the GEO-6 mining seam consumes this at the op's completion). The
    structural/free WATER never lands here (the B-1 parcel books own
    it); non-routable targets (Na, S, Ca, P, Mg...) are the honest
    gangue -- registered gaps, never fake materials.
    """
    out: dict[str, float] = {}
    for pid, share in carriers:
        mat = route_material(pid)
        if mat is None:
            continue
        name = PHASE_TARGETS[pid][1]
        content = _component_content(pid, "element", name)
        if content <= 0.0:
            continue
        got = (
            float(kg) * float(ore_share) * float(share) * content * _recovery(pid)
        )
        if got > 0.0:
            out[mat] = out.get(mat, 0.0) + got
    return out


def parcel_carrier_rows(
    deposit: DepositModel, parcel_kg: float
) -> tuple[tuple[str, float, dict[str, float]], ...]:
    """The per-carrier rows of one provenanced parcel share (GEO-12 62.4).

    The WORLD side of the beneficiation seam: given the deposit a mined
    batch came from (the depot's provenance book names it) and the batch's
    kilograms, return one row per carrier phase -- the carrier's OWN ore
    mass in the batch (``parcel_kg * ore_share * carrier_share``) and its
    realized {VON material: kg} content (the same realized_contained
    arithmetic priced per carrier -- stoichiometry x the demonstrated
    route share; the layer rule keeps it world-side). Rows with zero ore
    mass are dropped; the caller merges rows across deposits before the
    plan (the CarrierSlice contract forbids duplicate phases).
    """
    kg = float(parcel_kg)
    if kg <= 0.0:
        return ()
    rows: list[tuple[str, float, dict[str, float]]] = []
    for pid, share in deposit.carriers:
        ore_kg = kg * float(deposit.ore_share) * float(share)
        if ore_kg <= 0.0:
            continue
        content = realized_contained(((pid, 1.0),), 1.0, ore_kg)
        rows.append((pid, ore_kg, content))
    return tuple(rows)


# ---------------------------------------------------------------------------
# Section 2.6. GEO-12 slice 3: the BORATE FACIES of the evaporite basins
# (TZ section 62.9 -- the honest closure of the registered boron gap)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BorateFacies:
    """The borate member of one closed evaporite basin (TZ 62.9).

    Real borate deposits are FACIES of nonmarine evaporite sequences:
    closed arid basins whose feed springs carried volcanogenic boron
    (the Turkish Kirka/Emet and Californian Kramer/Boron districts all
    sit in Neogene volcanic terrain; the boron arrives with the hot
    springs, not the sediment). The simulator models them exactly that
    way -- NOT as a new deposit type (a new type would re-draw the
    ``geo:<pid>:deposits`` stream and move every recorded replay): the
    ``evaporite`` type's bodies carry an ADDITIVE, stream-free,
    identity-derived facies record, attached under STRICT causal gates
    (all three, no bypass):

    1. the CLOSED-BASIN premise: the deposit is of the ``evaporite``
       type -- which the generation already gates on
       ``water_history == 'transient-ancient'`` (a basin that evaporated
       a real water body) in an evaporite-class province. A dry body
       (no water history) never grows an evaporite body at all, hence
       never a borate -- the pin.
    2. the BORON SOURCE: the body's history realized a volcanogenic/
       hydrothermal episode (``volcanism`` or ``hydrothermal`` or
       ``cryovolcanism``) -- the springs that feed the basin its boron.
       Without a source episode the basin is honestly barren.
    3. the RARITY: even with the source, most basins are barren -- the
       per-basin SHA lottery realizes a borate member in ~30% of the
       source-fed basins (Class-C honest prior: of the dozens of Neogene
       closed basins in the western USA/Turkey/Argentina/China only a
       handful host commercial borates; a modeling prior, never a
       measured frequency).

    ``phase`` -- the borate carrier (borax | kernite | colemanite,
    SHA-picked: the sodium vs calcium lake chemistries are mutually
    exclusive in real basins -- Kirka/Kramer are Na-borate lakes, Emet/
    Death Valley are Ca-borate). ``member_share`` -- the borate member's
    share of the ORE assemblage (Class-C band 0.10-0.45: the mined
    borate bed within the basin's salt/clay unit). ``member_b2o3_wt`` --
    the member's run-of-mine B2O3 grade (Class-B band 0.15-0.40: Kirka
    borax ore ~25-30%, Emet colemanite 25-40%, Kramer ~25%; the pure
    minerals run 36.5-51% -- the clay interbeds dilute the run-of-mine).
    The DEPOSIT-level B2O3 share is ``ore_share * member_share *
    member_b2o3_wt`` (honest band ~1.3-18 wt% of the basin rock -- the
    borate districts' whole-basin average, never the ore-body grade).
    """

    phase: str
    member_share: float
    member_b2o3_wt: float

    def to_facts(self) -> dict:
        """JSON-safe view (the mining seam / the AI facts)."""
        return {
            "phase": self.phase,
            "member_share": round(self.member_share, 4),
            "member_b2o3_wt": round(self.member_b2o3_wt, 4),
        }


#: The borate carriers of the facies (the sodium/calcium lake split is
#: SHA-picked per basin, never mixed -- the real districts' honest
#: either/or chemistry).
BORATE_PHASES: tuple[str, ...] = ("borax", "kernite", "colemanite")

#: The per-basin rarity prior (Class-C, see the class docstring).
BORATE_BASIN_PRIOR: float = 0.30

#: The boron-source episodes (the volcanogenic spring feed; the
#: cryovolcanic case is the icy-body analog of the same source).
_BORON_SOURCE_EPISODES: tuple[str, ...] = (
    "volcanism", "hydrothermal", "cryovolcanism",
)

#: The member-share and run-of-mine grade bands (Class-B/C, docstring).
_BORATE_MEMBER_SHARE_BAND: tuple[float, float] = (0.10, 0.45)
_BORATE_MEMBER_GRADE_BAND: tuple[float, float] = (0.15, 0.40)


def borate_facies(
    deposit: DepositModel, history: GeologicalHistory
) -> BorateFacies | None:
    """The deposit's borate facies, or None (the honest barren answer).

    A PURE function of (deposit, history): the causal gates first (the
    closed-basin premise, the boron-source episode), then the per-basin
    SHA lottery and the per-basin chemistry picks -- NO stream is
    created, touched or consumed (the night-61..67 generation replays
    and every recorded anchor stay byte-identical; the facies is derived
    data the way the genetic geometry is). Deterministic in the deposit
    identity alone.
    """
    if deposit.dtype != "evaporite":
        return None
    if history.water_history != "transient-ancient":
        # the closed-basin premise of the type itself (belt and braces:
        # the generation gate already enforces it; a hand-built record
        # gets the same honest reading)
        return None
    if not any(history.has_episode(e) for e in _BORON_SOURCE_EPISODES):
        return None  # no boron ever reached this basin's springs
    pid = deposit.did.split("#", 1)[0]
    if _sha_uniform("geo12", deposit.did, pid, "borate") >= \
            BORATE_BASIN_PRIOR:
        return None  # the honest barren majority of source-fed basins
    lo, hi = _BORATE_MEMBER_SHARE_BAND
    member_share = lo + (hi - lo) * _sha_uniform(
        "geo12", deposit.did, pid, "member"
    )
    glo, ghi = _BORATE_MEMBER_GRADE_BAND
    grade = glo + (ghi - glo) * _sha_uniform("geo12", deposit.did, pid, "grade")
    phase = BORATE_PHASES[
        int(BORATE_PHASES.__len__()
            * _sha_uniform("geo12", deposit.did, pid, "phase"))
        % len(BORATE_PHASES)
    ]
    return BorateFacies(
        phase=phase,
        member_share=member_share,
        member_b2o3_wt=grade,
    )


def realized_b2o3_kg(deposit: DepositModel, parcel_kg: float) -> float:
    """The realized B2O3 FLUX mass of one mined batch (kg; 0 = none).

    The delivery seam of TZ 62.9: the borate member's own mass
    (``parcel x ore_share x member_share``) at its run-of-mine grade,
    priced at the carrier's demonstrated route share -- the same
    realized-content arithmetic the GEO-6 routing uses, stated in the
    oxide mass the refinery's ``B2O3-flux`` row speaks (never an element
    book: the flux IS B2O3). The member DISPLACES the salt carriers'
    share of the assemblage; today nothing routable rides the salt
    members (halite/gypsum/anhydrite/natrite/calcite all target honest
    gaps), so no dilution correction is needed -- a future routable
    evaporite carrier MUST scale by ``(1 - member_share)`` (registered).
    """
    facies = getattr(deposit, "borate_facies", None)
    if facies is None or parcel_kg <= 0.0:
        return 0.0
    member_kg = float(parcel_kg) * float(deposit.ore_share) \
        * float(facies.member_share)
    return member_kg * float(facies.member_b2o3_wt) * _recovery(facies.phase)


def route_facts() -> list[dict]:
    """The route table as plain facts (for the AI layer / the docs).

    This is ENGINEERING KNOWLEDGE, not planet truth: which carrier
    families process to which VON material, at which demonstrated
    recovery, with which mandatory byproduct -- the plant's spec sheet.
    Publishing it can never leak a deposit: the agent must still MEASURE
    which carriers a cell actually carries (GEO-4) and believe it
    (GEO-5) before any of this becomes actionable.
    """
    rows: list[dict] = []
    for pid in sorted(PHASE_TARGETS):
        kind, name = PHASE_TARGETS[pid]
        mat = route_material(pid)
        rows.append(
            {
                "phase": pid,
                "target_kind": kind,
                "target": name,
                "material": mat or "",
                "recovery": round(route_recovery(pid), 3),
                "vent": route_vent(pid) or "",
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Section 3. The deposit-type registry (TZ section 13: causal types)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DepositType:
    """One causally gated deposit type (the GEO-2 ``deposit_classes`` name).

    Bands are Class-B literature ranges (quoted per type in ``note``); the
    draws inside them are seeded on the body's own ``geo:<pid>:deposits``
    stream. ``required_process`` uses any-of semantics: the listed process
    must have acted ON THE HOST PROVINCE (veins form under hydrothermal OR
    metamorphic fluids -- the orogenic-gold precedent). ``hosts`` are the
    country rocks of the province ensembles; ``type_hosts`` are the bodies
    the process ITSELF creates (impact melt/breccia, the salt faculae) and
    are legal wherever the type is. ``chemistry_channel`` re-grades the ore
    share with the body's OWN measured channel (the night-26 metal/silicate
    scales, the crust-H2O share -- Mercury honestly leans, Mars honestly
    enriches; empty chemistry keeps 1.0, the legacy behaviour).
    """

    dtype: str
    tz_genesis: int  # the TZ section 13 list number (0 = the honest extension)
    genesis_name: str
    required_process: tuple[str, ...]  # any-of; on the PROVINCE
    carriers: tuple[tuple[str, float], ...]  # (phase id, nominal ore share)
    hosts: tuple[str, ...]  # country rocks (province ensembles)
    type_hosts: tuple[str, ...] = ()  # process-created bodies (always legal)
    host_preference: str = "country"  # "country" | "type"
    depth_band_m: tuple[float, float] = (0.0, 100.0)
    thickness_band_m: tuple[float, float] = (5.0, 50.0)
    ore_share_band: tuple[float, float] = (0.02, 0.2)
    area_cells_band: tuple[int, int] = (2, 10)
    rate_per_body: float = 3.0  # district frequency (Class-B nominal)
    heterogeneity_band: tuple[float, float] = (0.3, 0.8)
    uncertainty_band_pct: tuple[float, float] = (30.0, 60.0)
    layer_name: str = "cover"
    shape: str = "stratiform"
    dip: str = "flat"
    structure: str = ""
    chemistry_channel: str = "none"  # "metal" | "silicate" | "water" | "none"
    note: str = ""


_DEPOSIT_TYPES: tuple[DepositType, ...] = (
    DepositType(
        "magmatic-segregation", 1, "magmatic",
        ("magmatism",),
        (("chromite", 0.45), ("ilmenite", 0.30), ("magnetite", 0.15),
         ("spinel", 0.10)),
        ("peridotite", "pyroxenite", "gabbro"),
        depth_band_m=(500.0, 8000.0), thickness_band_m=(20.0, 300.0),
        ore_share_band=(0.05, 0.45), area_cells_band=(2, 10), rate_per_body=4.0,
        heterogeneity_band=(0.4, 0.8), uncertainty_band_pct=(35.0, 60.0),
        layer_name="deep-crust", shape="lens", dip="steep",
        structure="layered-intrusion cumulate bands (the Bushveld-class "
                  "chromitite concept)",
        chemistry_channel="metal",
        note="cumulate segregations in layered intrusions; depth is the "
             "emplacement band -- deep-drill territory by construction",
    ),
    DepositType(
        "volcanic-hosted", 1, "magmatic (extrusive)",
        ("volcanism",),
        (("ilmenite", 0.45), ("magnetite", 0.35), ("troilite", 0.20)),
        ("basalt", "gabbro", "volcanic_glass"),
        depth_band_m=(0.0, 500.0), thickness_band_m=(10.0, 200.0),
        ore_share_band=(0.02, 0.18), area_cells_band=(4, 20), rate_per_body=8.0,
        heterogeneity_band=(0.3, 0.7), uncertainty_band_pct=(30.0, 55.0),
        layer_name="cover", shape="sheet-flows", dip="flat",
        structure="disseminations through the flow stack (the lunar mare "
                  "ilmenite concept; ceased volcanism still leaves the "
                  "fossil-plains record)",
        chemistry_channel="metal",
        note="Fe-Ti oxides in lavas: rich on FeO-rich crusts (Mars-class), "
             "lean on reduced Fe-poor crusts (the Mercury honesty channel)",
    ),
    DepositType(
        "regolith-concentrate", 10, "secondary (gardening residue)",
        ("space-weathering",),
        (("native_iron", 0.40), ("troilite", 0.35), ("ilmenite", 0.25)),
        ("regolith", "dust_deposit", "mixed_loose"),
        type_hosts=("regolith_breccia",),
        depth_band_m=(0.0, 3.0), thickness_band_m=(0.3, 3.0),
        ore_share_band=(0.002, 0.03), area_cells_band=(4, 16), rate_per_body=8.0,
        heterogeneity_band=(0.5, 0.9), uncertainty_band_pct=(40.0, 70.0),
        layer_name="cover", shape="blanket", dip="flat",
        structure="gardening-concentrated fines at the very surface",
        chemistry_channel="none",
        note="the meteoritic fines component (lunar/asteroidal precedent: "
             "a few percent at most) -- always LEAN, never a rich ore",
    ),
    DepositType(
        "primordial-crust", 2, "residual / fractional",
        ("magmatism",),
        (("anorthite", 0.90), ("spinel", 0.06), ("ilmenite", 0.04)),
        ("anorthosite", "gabbro"),
        depth_band_m=(0.0, 800.0), thickness_band_m=(50.0, 500.0),
        ore_share_band=(0.80, 0.95), area_cells_band=(10, 40), rate_per_body=3.0,
        heterogeneity_band=(0.1, 0.4), uncertainty_band_pct=(25.0, 50.0),
        layer_name="cover", shape="block", dip="flat",
        structure="primary floatation-crust blocks (the lunar-anorthosite "
                  "Al-ore concept)",
        chemistry_channel="silicate",
        note="the residue IS the resource: the anorthositic highlands "
             "themselves",
    ),
    DepositType(
        "impact-reworked", 9, "impact",
        ("impact",),
        (("impact_glass", 0.55), ("basaltic_glass", 0.20),
         ("troilite", 0.12), ("native_iron", 0.08), ("ilmenite", 0.05)),
        ("anorthosite", "basalt", "gabbro"),
        type_hosts=("impact_melt", "breccia", "regolith_breccia"),
        host_preference="type",
        depth_band_m=(0.0, 500.0), thickness_band_m=(10.0, 200.0),
        ore_share_band=(0.10, 0.60), area_cells_band=(10, 40), rate_per_body=6.0,
        heterogeneity_band=(0.3, 0.8), uncertainty_band_pct=(35.0, 65.0),
        layer_name="cover", shape="sheet", dip="flat",
        structure="crater-floor melt sheets, suevite blankets and ejecta",
        chemistry_channel="none",
        note="the melt/breccia bodies the process creates (the GEO-1 gap "
             "these hosts close); needs the heavy record -- erased-record "
             "bodies (Earth, Venus) never carry one",
    ),
    DepositType(
        "hydrothermal-vein", 3, "hydrothermal",
        ("hydrothermal", "metamorphism"),
        (("quartz", 0.35), ("pyrite", 0.20), ("chalcopyrite", 0.15),
         ("native_copper", 0.10), ("calcite", 0.10), ("opal", 0.10)),
        ("basalt", "gabbro", "quartzite", "serpentinite"),
        type_hosts=("argillic_cap", "chlorite_schist"),
        depth_band_m=(50.0, 1500.0), thickness_band_m=(1.0, 20.0),
        ore_share_band=(0.02, 0.25), area_cells_band=(2, 12), rate_per_body=4.0,
        heterogeneity_band=(0.5, 0.9), uncertainty_band_pct=(40.0, 70.0),
        layer_name="upper-crust", shape="vein-network", dip="steep",
        structure="fault-controlled veins (magmatic-hydrothermal or "
                  "metamorphic-fluid -- the orogenic-gold precedent)",
        chemistry_channel="metal",
        note="veins and their alteration haloes; the argillic cap and the "
             "chlorite schist are the type's own alteration facies",
    ),
    DepositType(
        "seafloor-massive-sulfide", 4, "sulfide (exhalative)",
        ("hydrothermal",),
        (("chalcopyrite", 0.45), ("pyrite", 0.35), ("native_copper", 0.10),
         ("opal", 0.10)),
        ("basalt", "quartzite"),
        type_hosts=("chlorite_schist", "argillic_cap"),
        depth_band_m=(0.0, 50.0), thickness_band_m=(5.0, 50.0),
        ore_share_band=(0.20, 0.80), area_cells_band=(1, 6), rate_per_body=3.0,
        heterogeneity_band=(0.4, 0.8), uncertainty_band_pct=(40.0, 70.0),
        layer_name="cover", shape="mound", dip="flat",
        structure="vent mounds over fault-controlled upflow zones",
        chemistry_channel="metal",
        note="massive sulfide is most of the mound (high ore share); the "
             " Cyprus/VMS analog",
    ),
    DepositType(
        "placer", 8, "placer",
        ("sedimentation",),
        (("rutile", 0.35), ("ilmenite", 0.35), ("magnetite", 0.20),
         ("native_copper", 0.10)),
        ("sandstone", "mixed_loose"),
        type_hosts=("regolith",),
        depth_band_m=(0.0, 15.0), thickness_band_m=(1.0, 8.0),
        ore_share_band=(0.01, 0.20), area_cells_band=(2, 10), rate_per_body=3.0,
        heterogeneity_band=(0.5, 0.9), uncertainty_band_pct=(40.0, 70.0),
        layer_name="cover", shape="channel", dip="flat",
        structure="water-winnowed heavy-mineral lags (transport + sorting "
                  "REQUIRES liquid water -- the body gate)",
        chemistry_channel="metal",
        note="heavy resistant minerals concentrated by running water; "
             "nugget-effect heterogeneity is the honest worst case",
    ),
    DepositType(
        "sedimentary", 6, "sedimentary",
        ("sedimentation",),
        (("hematite", 0.55), ("calcite", 0.20), ("kaolinite", 0.15),
         ("quartz", 0.10)),
        ("sandstone", "argillite", "limestone", "dolostone"),
        depth_band_m=(0.0, 200.0), thickness_band_m=(5.0, 50.0),
        ore_share_band=(0.03, 0.20), area_cells_band=(6, 25), rate_per_body=5.0,
        heterogeneity_band=(0.2, 0.6), uncertainty_band_pct=(30.0, 60.0),
        layer_name="cover", shape="stratiform", dip="flat",
        structure="bedded chemical/clastic units (red-bed ironstones, "
                  "carbonate beds)",
        chemistry_channel="metal",
        note="the ferruginous/carbonate sedimentary members; needs the "
             "sedimentation episode",
    ),
    DepositType(
        "diagenetic", 6, "sedimentary (diagenetic)",
        ("sedimentation",),
        (("hematite", 0.40), ("calcite", 0.25), ("gypsum", 0.20),
         ("nontronite", 0.15)),
        ("argillite", "sandstone"),
        type_hosts=("smectite_claystone",),
        depth_band_m=(20.0, 300.0), thickness_band_m=(2.0, 20.0),
        ore_share_band=(0.01, 0.15), area_cells_band=(3, 12), rate_per_body=3.0,
        heterogeneity_band=(0.3, 0.7), uncertainty_band_pct=(35.0, 65.0),
        layer_name="cover", shape="concretion-horizons", dip="flat",
        structure="post-burial concretion and cement horizons",
        chemistry_channel="metal",
        note="concretions and cements grown after burial (the Mars "
             "'blueberry' class); modest grade by nature",
    ),
    DepositType(
        "evaporite", 7, "evaporite",
        ("sedimentation",),
        (("halite", 0.40), ("gypsum", 0.25), ("anhydrite", 0.20),
         ("natrite", 0.10), ("calcite", 0.05)),
        ("evaporite", "sulfate_bed"),
        type_hosts=("smectite_claystone",),
        depth_band_m=(0.0, 300.0), thickness_band_m=(5.0, 100.0),
        ore_share_band=(0.85, 1.0), area_cells_band=(10, 40), rate_per_body=4.0,
        heterogeneity_band=(0.1, 0.4), uncertainty_band_pct=(25.0, 50.0),
        layer_name="cover", shape="basin-fill", dip="flat",
        structure="closing-basin bedded salts (dissolved load + evaporation "
                  "-- the Mars sulfate-era gate)",
        chemistry_channel="none",
        note="the salt IS the rock: ore share near 1; brine-sourced waters "
             "of the transient-ancient class only",
    ),
    DepositType(
        "cryogenic", 11, "cryogenic",
        ("volatile-deposition",),
        (("water_ice", 0.96), ("montmorillonite", 0.02), ("palagonite", 0.02)),
        ("ice_deposit", "dust_deposit", "regolith"),
        depth_band_m=(0.0, 5.0), thickness_band_m=(10.0, 2500.0),
        ore_share_band=(0.90, 0.995), area_cells_band=(15, 50), rate_per_body=4.0,
        heterogeneity_band=(0.1, 0.5), uncertainty_band_pct=(20.0, 45.0),
        layer_name="cover", shape="cap/slab", dip="flat",
        structure="polar cold-trap accumulation",
        chemistry_channel="none",
        note="dirty ice: the thin dust lag is real (Mercury PSR tens of m, "
             "Neumann et al. 2013; Mars caps 2-3 km, radar Plaut et al. "
             "2007 -- the honest wide band)",
    ),
    DepositType(
        "hydrated", 10, "secondary (hydrated alteration)",
        ("cryovolcanism",),
        (("antigorite", 0.40), ("montmorillonite", 0.20),
         ("nontronite", 0.15), ("clinochlore", 0.10), ("gypsum", 0.10),
         ("opal", 0.05)),
        ("serpentinite", "dust_deposit", "regolith"),
        type_hosts=("smectite_claystone",),
        depth_band_m=(0.0, 100.0), thickness_band_m=(5.0, 60.0),
        ore_share_band=(0.15, 0.60), area_cells_band=(8, 30), rate_per_body=4.0,
        heterogeneity_band=(0.2, 0.6), uncertainty_band_pct=(30.0, 55.0),
        layer_name="cover", shape="blanket", dip="flat",
        structure="aqueously altered crust blankets (the Dawn hydrated "
                  "Ceres crust class)",
        chemistry_channel="water",
        note="the STRUCTURAL-water resource: grade counts h2o-structural, "
             "never free water -- decomposition energy prices it in GEO-6",
    ),
    DepositType(
        "brine-derived", 11, "cryogenic (brine salts)",
        ("cryovolcanism",),
        (("natrite", 0.55), ("halite", 0.20), ("calcite", 0.10),
         ("gypsum", 0.10), ("anhydrite", 0.05)),
        (),
        type_hosts=("evaporite", "sulfate_bed", "smectite_claystone"),
        host_preference="type",
        depth_band_m=(0.0, 50.0), thickness_band_m=(1.0, 20.0),
        ore_share_band=(0.40, 0.95), area_cells_band=(1, 4), rate_per_body=2.0,
        heterogeneity_band=(0.3, 0.8), uncertainty_band_pct=(40.0, 70.0),
        layer_name="cover", shape="facula-spots", dip="flat",
        structure="brine-eruption salt residues (the Occator faculae "
                  "class, De Sanctis et al. 2016)",
        chemistry_channel="none",
        note="small, bright, salt-rich: the cryovolcanic brine endpoint; "
             "the salt body is type-created within the hydrated terrain",
    ),
    DepositType(
        "metamorphic-hosted", 0, "metamorphic (the TZ-13 honest extension)",
        ("metamorphism",),
        (("almandine", 0.35), ("rutile", 0.20), ("magnetite", 0.20),
         ("hematite", 0.15), ("awaruite", 0.10)),
        ("gneiss", "schist", "quartzite"),
        type_hosts=("chlorite_schist",),
        depth_band_m=(100.0, 2500.0), thickness_band_m=(10.0, 100.0),
        ore_share_band=(0.02, 0.20), area_cells_band=(2, 10), rate_per_body=3.0,
        heterogeneity_band=(0.3, 0.8), uncertainty_band_pct=(35.0, 65.0),
        layer_name="upper-crust", shape="stratiform-lens", dip="variable",
        structure="metamorphic segregations along the foliation",
        chemistry_channel="metal",
        note="TZ section 13 says 'first explore' -- the metamorphic class "
             "is the registered non-enumerated extension, kept honest with "
             "its own genesis label",
    ),
    DepositType(
        "orogenic-magmatic", 1, "magmatic (orogenic differentiate)",
        ("magmatism",),
        (("orthoclase", 0.35), ("quartz", 0.30), ("rutile", 0.15),
         ("albite", 0.15), ("hydroxylapatite", 0.05)),
        ("granite", "gneiss", "diorite"),
        depth_band_m=(200.0, 3000.0), thickness_band_m=(5.0, 50.0),
        ore_share_band=(0.10, 0.35), area_cells_band=(1, 6), rate_per_body=3.0,
        heterogeneity_band=(0.4, 0.9), uncertainty_band_pct=(35.0, 65.0),
        layer_name="upper-crust", shape="pockets", dip="variable",
        structure="late-orogenic differentiates (pegmatite-class pockets "
                  "in the belt)",
        chemistry_channel="silicate",
        note="the felsic differentiate itself is the resource (Al/K/P "
             "channels); small, zoned, honest",
    ),
)

DEPOSIT_TYPES: dict[str, DepositType] = {t.dtype: t for t in _DEPOSIT_TYPES}

# ---------------------------------------------------------------------------
# Section 3.5. GEO-9 slice 3: the GENETIC deposit geometry (TZ section 59.2)
# ---------------------------------------------------------------------------

# The CLOSED form vocabulary (TZ 59.2: the shape must follow the GENESIS;
# one centre + radius is forbidden where the type implies veins, beds,
# lenses, pipes, placers or disseminations). Every type maps to its form BY
# THE PROCESS THAT BUILT IT (read each type's own origin in _DEPOSIT_TYPES):
# a fault-controlled hydrothermal lode -> VEIN; a bedded sedimentary /
# evaporitic / melt-sheet / cold-trap member -> STRATIFORM; a cumulate or
# metamorphic segregation pod -> LENS; a vertical upflow conduit (the VMS
# feeder system, the brine faculae) -> PIPE; a water-winnowed channel lag
# -> PLACER; fines disseminated through flows, regolith or altered crust
# -> DISSEMINATED.
GENETIC_FORMS: dict[str, str] = {
    "magmatic-segregation": "LENS",          # cumulate pods/bands in the intrusion
    "volcanic-hosted": "DISSEMINATED",       # oxide disseminations through the flow stack
    "regolith-concentrate": "DISSEMINATED",  # gardening-concentrated fines blanket
    "primordial-crust": "STRATIFORM",        # the flotation crust IS a layer
    "impact-reworked": "STRATIFORM",         # crater-floor melt sheets, suevite blankets
    "hydrothermal-vein": "VEIN",             # fault-controlled veins (the lode class)
    "seafloor-massive-sulfide": "PIPE",      # the upflow conduit system (VMS stringer zone)
    "placer": "PLACER",                      # water-winnowed heavy-mineral lags
    "sedimentary": "STRATIFORM",             # bedded chemical/clastic members
    "diagenetic": "STRATIFORM",              # post-burial concretion/cement horizons
    "evaporite": "STRATIFORM",               # closing-basin bedded salts
    "cryogenic": "STRATIFORM",               # cold-trap accumulation layers
    "hydrated": "DISSEMINATED",              # aqueous alteration through the crust
    "brine-derived": "PIPE",                 # vertical brine-conduit salt residues
    "metamorphic-hosted": "LENS",            # segregations along the foliation
    "orogenic-magmatic": "LENS",             # pegmatite-class zoned pods
}

# Per-form parameter bands. Every band carries its evidence class:
#   aspect_ratio -- length/width of the body at district scale:
#     VEIN >= 3 (the lode runs along its fault); STRATIFORM 1-4 (beds run
#       but basins are broad); LENS 1-3; PIPE 0.2-1.5 (a conduit is as
#       deep as it is broad or deeper); PLACER 1-4 (the channel runs);
#       DISSEMINATED 0.5-2.5 (no preferred direction).  [Class-C: the
#       aspect of an ore body at mapping scale, an honest shape order]
#   continuity -- the 0-1 lateral persistence of the payable interval:
#     VEIN 0.3-0.8  [Class-B: fault-controlled lodes pinch-and-swell along
#       strike; continuity rises only with dense drill spacing -- the
#       orogenic-gold precedent]
#     STRATIFORM 0.7-0.95  [Class-B: bedded chemical/clastic units are the
#       most laterally continuous bodies at district scale]
#     LENS 0.4-0.8  [Class-C: pod lenses pinch out along strike and dip]
#     PIPE 0.5-0.9  [Class-C: the conduit core is geometrically continuous
#       but narrow]
#     PLACER 0.4-0.85  [Class-B: channel lags follow the drainage but
#       shuffle with the flow -- the nugget effect]
#     DISSEMINATED 0.2-0.6  [Class-B: disseminations are the honest worst
#       case; grade domes die between sections]
#   dip -- the plunge band of the payable interval in degrees, or None
#     where NO coherent structural surface exists (DISSEMINATED): the
#     honest None, never a convenient constant.  [Class-B for VEIN (steep
#     lodes) / STRATIFORM (beds lie flat) / PLACER (gentle palaeo-gradients);
#     Class-C for LENS / PIPE]
#   boundary -- the a-priori +- band of the LATERAL boundary position
#     (percent of the mapped half-extent): VEIN 20-40  [Class-C: vein
#       extents along strike are the honest worst case until a dense
#       drill net closes them]; STRATIFORM 10-25  [Class-B: bedded units
#       map best at district scale]; LENS 15-35 and PIPE 20-45  [Class-C:
#       pods pinch out, conduit widths are guessed from geophysics];
#       PLACER 15-35  [Class-B: the channel wanders but stays a channel];
#       DISSEMINATED 25-50  [Class-C: diffuse grade halos have no edge].
#   thickness_pm -- the a-priori +- band of the PAYABLE THICKNESS
#     (percent): STRATIFORM 10-25  [Class-B: bed thickness is the
#       best-constrained parameter of a mapped unit]; VEIN 20-50
#       [Class-C: pinch-and-swell]; LENS 15-35 / PIPE 25-50 /
#       DISSEMINATED 15-40  [Class-C]; PLACER 20-40  [Class-B: pay
#       streaks shuffle with the flow].
# The depth and grade bands are stated where they are drawn (below).
FORM_SPECS: dict[str, dict] = {
    "VEIN": {
        "aspect": (3.0, 12.0), "continuity": (0.3, 0.8),
        "dip": (55.0, 90.0),
        "boundary": (20.0, 40.0), "thickness_pm": (20.0, 50.0),
    },
    "STRATIFORM": {
        "aspect": (1.0, 4.0), "continuity": (0.7, 0.95),
        "dip": (0.0, 15.0),
        "boundary": (10.0, 25.0), "thickness_pm": (10.0, 25.0),
    },
    "LENS": {
        "aspect": (1.0, 3.0), "continuity": (0.4, 0.8),
        "dip": (20.0, 75.0),
        "boundary": (15.0, 35.0), "thickness_pm": (15.0, 35.0),
    },
    "PIPE": {
        "aspect": (0.2, 1.5), "continuity": (0.5, 0.9),
        "dip": (70.0, 90.0),
        "boundary": (20.0, 45.0), "thickness_pm": (25.0, 50.0),
    },
    "PLACER": {
        "aspect": (1.0, 4.0), "continuity": (0.4, 0.85),
        "dip": (0.0, 8.0),
        "boundary": (15.0, 35.0), "thickness_pm": (20.0, 40.0),
    },
    "DISSEMINATED": {
        "aspect": (0.5, 2.5), "continuity": (0.2, 0.6),
        "dip": None,
        "boundary": (25.0, 50.0), "thickness_pm": (15.0, 40.0),
    },
}

# The a-priori DEPTH band of the top boundary: +- 2-8 % of the drawn
# depth (Class-C: a pre-drilling depth-to-top from orbital geophysics
# carries a few percent of the depth; an exposed body's top is measured,
# the band collapses to 0). The GRADE band is NOT redrawn: it is the
# record's own ``uncertainty_pct`` -- the ONE registered grade-uncertainty
# system (TZ 57 forbids parallel generators; slice 3 adds no second one).
_DEPTH_PM_REL = (0.02, 0.08)

# the tables are CLOSED against the type registry: a new type without a
# genesis form, or a form without bands, is a loud import-time error
assert set(GENETIC_FORMS) == set(DEPOSIT_TYPES), \
    "the genetic form table must cover every deposit type"
assert set(GENETIC_FORMS.values()) == set(FORM_SPECS), \
    "every used form must carry its band spec"


def _sha_uniform(*key: object) -> float:
    """Stable SHA-derived uniform in [0, 1): no stream, no state, no draws.

    The geochem.parcel_water_wt / deposits._cell_jitter precedent (night
    66): identity-keyed hashing keeps the episode streams untouched, so
    the night-61..66 generation pins and every recorded replay stay
    byte-identical. Deterministic in the key alone; machine-independent.
    """
    digest = hashlib.sha256(
        ":".join(str(k) for k in key).encode()
    ).digest()
    return int.from_bytes(digest[:8], "big") / float(2**64)


@dataclass(frozen=True)
class DepositGeometry:
    """The genetic spatial geometry of one deposit (TZ 59.2).

    ``form`` -- the closed genetic vocabulary (VEIN / STRATIFORM / LENS /
    PIPE / PLACER / DISSEMINATED), assigned BY THE TYPE'S GENESIS, never
    drawn. ``strike_deg`` -- the azimuth of the long axis, 0..360.
    ``dip_deg`` -- the plunge of the payable interval where a coherent
    structural surface exists; None where it does not (DISSEMINATED).
    ``aspect_ratio`` -- length/width, per-form band (FORM_SPECS).
    ``continuity`` -- the 0-1 lateral persistence of the payable interval
    (the Class-B/C bands in FORM_SPECS; honest district-scale values, NOT
    post-drilling confidence).

    The boundary-uncertainty quartet (TZ 59.7) -- the A PRIORI GENERATION
    bands, the prior that GEO-10 sampling/dilling will NARROW (an update
    of knowledge, never a redraw of the truth: the drawn mass, grade,
    depth and thickness books stay exactly as drawn):
    ``boundary_pm_pct`` -- the +- band of the lateral boundary position
    (per-form Class-B/C bands in FORM_SPECS; veins +-20-40 % along strike
    until a dense drill net closes them, beds +-10-25 %);
    ``depth_pm_m`` -- the +- band of the top's depth, 2-8 % of the drawn
    depth (Class-C orbital-geophysics prior; 0 for an exposed body);
    ``thickness_pm_pct`` -- the +- band of the payable thickness (per
    form; stratiform +-10-25 % is the best-constrained case);
    ``grade_pm_pct`` -- the grade band, REUSED from the record's own
    ``uncertainty_pct`` (the ONE registered grade-uncertainty system --
    slice 3 deliberately does not build a second one).

    Every parameter is a PURE function of the deposit's identity -- the
    SHA hash of (did, body, 'geom', parameter): NOT ONE draw is taken from
    the ``geo:<pid>:deposits`` stream (the night-61..66 pins stand; the
    mass books are untouched by construction). The geometry is pure ADDED
    data: rock mass stays area x thickness x density, exactly as the
    generation drew it.
    """

    form: str
    strike_deg: float
    dip_deg: float | None
    aspect_ratio: float
    continuity: float
    boundary_pm_pct: float
    depth_pm_m: float
    thickness_pm_pct: float
    grade_pm_pct: float


def deposit_geometry(deposit: DepositModel) -> DepositGeometry:
    """The deposit's genetic geometry -- a pure function of its identity.

    Deterministic in (did, dtype) alone via SHA hashing (no rng stream is
    created, touched or consumed -- the GEO-9 slice 3 rule: the geometry
    may not perturb a single recorded replay). The bands are the per-form
    FORM_SPECS values; each band's evidence class is stated there.
    """
    form = GENETIC_FORMS[deposit.dtype]  # unknown type: loud KeyError
    spec = FORM_SPECS[form]
    did = deposit.did
    pid = did.split("#", 1)[0]  # the generation's own id embeds the body
    a_lo, a_hi = spec["aspect"]
    c_lo, c_hi = spec["continuity"]
    dip_band = spec["dip"]
    b_lo, b_hi = spec["boundary"]
    t_lo, t_hi = spec["thickness_pm"]
    depth_rel = _DEPTH_PM_REL[0] + (_DEPTH_PM_REL[1] - _DEPTH_PM_REL[0]) \
        * _sha_uniform("geo9", did, pid, "geom", "depthpm")
    return DepositGeometry(
        form=form,
        strike_deg=360.0 * _sha_uniform("geo9", did, pid, "geom", "strike"),
        dip_deg=None if dip_band is None else (
            dip_band[0] + (dip_band[1] - dip_band[0])
            * _sha_uniform("geo9", did, pid, "geom", "dip")
        ),
        aspect_ratio=a_lo + (a_hi - a_lo)
        * _sha_uniform("geo9", did, pid, "geom", "aspect"),
        continuity=c_lo + (c_hi - c_lo)
        * _sha_uniform("geo9", did, pid, "geom", "continuity"),
        boundary_pm_pct=b_lo + (b_hi - b_lo)
        * _sha_uniform("geo9", did, pid, "geom", "boundary"),
        depth_pm_m=deposit.depth_top_m * depth_rel,
        thickness_pm_pct=t_lo + (t_hi - t_lo)
        * _sha_uniform("geo9", did, pid, "geom", "thicknesspm"),
        # the ONE grade-uncertainty system: the record's own registered
        # band (drawn on the geo:<pid>:deposits stream at generation) --
        # no second grade band is invented here
        grade_pm_pct=deposit.uncertainty_pct,
    )




def _body_gates(planet: PlanetFacts,
                history: GeologicalHistory) -> dict[str, bool]:
    """Body-level causal gates mirroring the GEO-2 province gates."""
    return {
        "water": history.water_history in ("persistent", "transient-ancient"),
        "evaporite": history.water_history == "transient-ancient",
        "cold": planet.temp_c < -40.0,
        "cryovolcanism": history.has_episode("cryovolcanism"),
        "impact_heavy": history.impact_history in ("saturated", "heavy"),
    }


# ---------------------------------------------------------------------------
# Section 4. The DepositModel record (TZ section 12 -- every property group)
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# Section 3.6. GEO-9 slice 3: the BLOCK PANEL (TZ section 59.3)
# ---------------------------------------------------------------------------

# The vertical slice scale of the panel: ~25 m -- the mining bench/stope
# order of magnitude (open pits mine 10-15 m benches, underground lifts
# run 30-50 m; the honest middle, Class-C). NOT a geological claim: the
# slice count is capped at 4 regardless of thickness.
_PANEL_SLICE_M = 25.0
_PANEL_MAX_SIDE = 4  # the footprint is capped at 4x4 columns, depth <= 4 slices


@dataclass(frozen=True)
class BlockPanel:
    """The deposit's regular block model (TZ 59.3): up to 4x4 footprint
    columns x up to 4 vertical slices over [depth_top, depth_top +
    thickness] -- computationally sane, spatially explicit, and closed on
    the deposit's own books EXACTLY:

    * ``sum(masses_kg) == rock_mass_kg`` to 1e-9 (a violation RAISES --
      the mass/chemistry rule; the panel never invents or loses rock);
    * the mass-weighted mean of ``grade_mult`` is EXACTLY 1.0, so the
      mass-weighted average block grade equals the deposit's ``grade_wt``
      to 1e-9 -- the panel TEXTURES the grade, it never re-grades the
      body (TZ 15.5: refine, never rewrite).

    ``block_at(ix, iz)`` -> (mass_kg, grade_multiplier, useful_fraction):
    the block's rock mass, its grade multiplier against the deposit mean,
    and the block's own useful-component fraction (``grade_wt`` x the
    multiplier). ``slice_range(iz)`` -> the slice's (top_m, bottom_m).
    Blocks are keyed column-major: b(ix, iz) = ix * n_slices + iz.
    All block parameters are SHA-derived from the block identity (no
    stream, no state); two builds of the same deposit are identical.
    """

    did: str
    grade_wt: float
    rock_mass_kg: float
    top_m: float
    bottom_m: float
    nx: int
    ny: int
    n_slices: int
    masses_kg: tuple[float, ...]
    grade_mult: tuple[float, ...]

    @property
    def n_columns(self) -> int:
        return self.nx * self.ny

    def block_at(self, ix: int, iz: int) -> tuple[float, float, float]:
        """(mass_kg, grade_multiplier, useful fraction) of block (ix, iz)."""
        if not (0 <= ix < self.n_columns and 0 <= iz < self.n_slices):
            raise IndexError(
                f"block ({ix}, {iz}) outside the panel "
                f"({self.n_columns} columns x {self.n_slices} slices)"
            )
        b = ix * self.n_slices + iz
        m = self.masses_kg[b]
        mult = self.grade_mult[b]
        return m, mult, self.grade_wt * mult

    def slice_range(self, iz: int) -> tuple[float, float]:
        """The (top_m, bottom_m) depth interval of vertical slice iz."""
        if not 0 <= iz < self.n_slices:
            raise IndexError(f"slice {iz} outside the panel")
        dz = (self.bottom_m - self.top_m) / self.n_slices
        return self.top_m + iz * dz, self.top_m + (iz + 1) * dz

    def to_facts(self) -> dict:
        """JSON-safe view (the GEO-10/12 consumption seam)."""
        return {
            "did": self.did, "grade_wt": self.grade_wt,
            "rock_mass_kg": self.rock_mass_kg,
            "top_m": self.top_m, "bottom_m": self.bottom_m,
            "nx": self.nx, "ny": self.ny, "n_slices": self.n_slices,
            "masses_kg": list(self.masses_kg),
            "grade_mult": list(self.grade_mult),
        }

    def __post_init__(self) -> None:
        nb = self.nx * self.ny * self.n_slices
        if not (1 <= self.nx <= _PANEL_MAX_SIDE
                and 1 <= self.ny <= _PANEL_MAX_SIDE
                and 1 <= self.n_slices <= _PANEL_MAX_SIDE):
            raise ValueError(
                f"panel shape {self.nx}x{self.ny}x{self.n_slices} exceeds "
                f"the {_PANEL_MAX_SIDE}x{_PANEL_MAX_SIDE}x"
                f"{_PANEL_MAX_SIDE} cap"
            )
        if len(self.masses_kg) != nb or len(self.grade_mult) != nb:
            raise ValueError(f"panel books must hold {nb} blocks")
        if self.bottom_m <= self.top_m:
            raise ValueError("the panel's depth interval is empty")
        if self.rock_mass_kg <= 0.0:
            raise ValueError("the panel needs a positive rock mass")
        total = math.fsum(self.masses_kg)
        if abs(total - self.rock_mass_kg) \
                > 1e-9 * max(1.0, abs(self.rock_mass_kg)):
            raise ValueError(
                f"the panel must carry the deposit's rock mass EXACTLY: "
                f"{total!r} vs {self.rock_mass_kg!r}"
            )
        weighted = math.fsum(m * t for m, t in zip(self.masses_kg,
                                                   self.grade_mult,
                                                   strict=True))
        if abs(weighted - self.rock_mass_kg) \
                > 1e-9 * max(1.0, abs(self.rock_mass_kg)):
            raise ValueError(
                f"the mass-weighted mean grade multiplier must be EXACTLY "
                f"1.0: got {weighted / self.rock_mass_kg!r}"
            )
        if not all(m > 0.0 for m in self.masses_kg):
            raise ValueError("every block carries positive rock mass")
        if not all(t > 0.0 for t in self.grade_mult):
            raise ValueError("every block's grade multiplier is positive")


def block_panel(deposit: DepositModel) -> BlockPanel:
    """Build the deposit's block panel (TZ 59.3) -- a PURE function.

    The footprint splits into at most 4x4 columns (the column count never
    exceeds the deposit's own ``area_cells``; the along/across split
    follows the genetic ``aspect_ratio``), the depth interval into at
    most 4 slices of ~25 m or coarser (the bench/stope scale, Class-C).
    Every block's mass share and grade multiplier is the SHA hash of its
    identity -- NO episode stream is created or consumed. The grade
    spread scales with the deposit's own ``heterogeneity`` (the GEO-3
    nugget proxy): multipliers span [1-h, 1+h] around the mean before
    normalization, so a vein's panel is richer and poorer than its
    district mean exactly as the nugget effect demands.

    Refuses a record without its genetic geometry (a hand-built deposit
    must grow one first -- the panel is geometry-derived by construction).
    """
    if deposit.geometry is None:
        raise ValueError(
            f"{deposit.did}: the block panel is derived from the genetic "
            "geometry -- build one with deposit_geometry() first"
        )
    pid = deposit.did.split("#", 1)[0]
    # -- the footprint split: coverage first, then the aspect match ------
    n_col = min(_PANEL_MAX_SIDE * _PANEL_MAX_SIDE,
                max(1, int(deposit.area_cells)))
    aspect = max(deposit.geometry.aspect_ratio, 1e-9)
    best: tuple[int, float, int, int] | None = None
    for nx in range(1, _PANEL_MAX_SIDE + 1):
        for ny in range(1, _PANEL_MAX_SIDE + 1):
            if nx * ny > n_col:
                continue
            key = (nx * ny, -abs(math.log(aspect / (nx / ny))))
            if best is None or key > (best[0], best[1]):
                best = (nx * ny, key[1], nx, ny)
    assert best is not None  # (1, 1) always fits
    nx, ny = best[2], best[3]
    n_slices = min(_PANEL_MAX_SIDE,
                   max(1, math.ceil(deposit.thickness_m / _PANEL_SLICE_M)))
    nb = nx * ny * n_slices
    # -- the mass book: SHA shares, EXACT closure on the deposit's rock --
    raw = [0.1 + 0.9 * _sha_uniform("geo9", deposit.did, pid,
                                    "block", "mass", i)
           for i in range(nb)]
    raw_total = math.fsum(raw)
    masses = [deposit.rock_mass_kg * r / raw_total for r in raw]
    masses[-1] += deposit.rock_mass_kg - math.fsum(masses)  # the fp residual
    # -- the grade texture: SHA multipliers, mass-weighted mean EXACTLY 1 -
    h = min(max(deposit.heterogeneity, 0.0), 0.95)
    graw = [1.0 + h * (2.0 * _sha_uniform("geo9", deposit.did, pid,
                                          "block", "grade", i) - 1.0)
            for i in range(nb)]
    mean = math.fsum(m * g for m, g in zip(masses, graw, strict=True)) \
        / deposit.rock_mass_kg
    mult = [g / mean for g in graw]
    mult[-1] += (deposit.rock_mass_kg - math.fsum(
        m * t for m, t in zip(masses, mult, strict=True))) / masses[-1]
    return BlockPanel(
        did=deposit.did, grade_wt=deposit.grade_wt,
        rock_mass_kg=deposit.rock_mass_kg,
        top_m=deposit.depth_top_m,
        bottom_m=deposit.depth_top_m + deposit.thickness_m,
        nx=nx, ny=ny, n_slices=n_slices,
        masses_kg=tuple(masses), grade_mult=tuple(mult),
    )




# ---------------------------------------------------------------------------
# Section 3.7. GEO-9 slice 3: the RESERVE LEDGER (TZ section 59.6)
# ---------------------------------------------------------------------------

# The knowledge-class dressing of the mineral resource -- the honest
# Class-C "exploration discount" of CONFIDENCE (never of mass):
#   inferred 0.30 / indicated 0.60 / measured 0.90 / confirmed 1.00.
# Terrestrial resource/reserve codes (CRIRSCO family, NI 43-101) classify
# resources by confidence and FORBID converting Inferred material to
# reserves without infill drilling -- an Inferred tonne is NOT a Measured
# tonne. No code publishes a single scalar conversion; these conservative
# central values dress the CONFIDENT SHARE of the resource for planning
# and are labelled Class-C for exactly that reason. A low knowledge class
# CUTS the confident share; it never invents or destroys mass (the
# geological and mineral-resource books stay untouched).
# "measured" is the GEO-10 dense-drilling grade (infill between the
# sensing classes); sensing.contact tops out at "confirmed".
KNOWLEDGE_DRESSING: dict[str, float] = {
    "inferred": 0.30,
    "indicated": 0.60,
    "measured": 0.90,
    "confirmed": 1.00,
}


@dataclass(frozen=True)
class TechnicalCaps:
    """The PROBE's own reach (a parameter, never a code constant): the TZ
    59.6 rule that the same body is minable for an industrial complex and
    out of reach for a small rover. ``rig_reach_m`` -- the honest maximum
    drilling depth of the equipment on site; ``access_classes`` -- the
    depth classes the equipment can open at all (a scoop cannot work a
    "deep" body whatever its nominal reach)."""

    rig_reach_m: float
    access_classes: tuple[str, ...] = ("surface", "shallow", "deep")


@dataclass(frozen=True)
class Economics:
    """The caller's economic cutoffs (parameters for the GEO-11
    classifier; the world layer never invents prices). Every cap is
    Optional: None means NOT PRICED -- an unpriced constraint is never
    silently passed or failed (the unknown stays unknown, never a
    convenient constant).

    ``max_depth_m`` -- the depth beyond which the overburden/haul cost
    kills the case (compared against the deposit's TOP).  ``max_strip_ratio``
    -- the waste:ore-rock cap, compared against the deposit's own
    overburden_kg / rock_mass_kg (the honest stripping ratio of this
    model's slab geometry).  ``energy_intensity_kj_per_kg`` -- the
    processing energy per ore kg, PRICED BY THE CALLER from the refinery's
    own tables (the world layer has no energy book; importing the
    engineering layer is architecturally illegal); ``max_energy_kj_per_kg``
    -- the energy budget cap. An energy cap without a priced intensity is
    an unevaluable gate and is not recorded.
    """

    max_depth_m: float | None = None
    max_strip_ratio: float | None = None
    energy_intensity_kj_per_kg: float | None = None
    max_energy_kj_per_kg: float | None = None


@dataclass(frozen=True)
class ReserveLedger:
    """The TZ 59.6 mass chain of ONE deposit under ONE (knowledge,
    equipment, economics) state -- JSON-safe, every stage in kg of ore
    rock:

    geological_kg (the drawn rock mass, never re-estimated) >=
    mineral_resource_kg (= geological x ore_share -- the ore assemblage)
    >= classified_resource_kg (x the knowledge dressing -- the CONFIDENT
    share; the low class cuts, never invents) >=
    technically_recoverable_kg (x the depth fraction inside the rig's
    honest reach, 0 where the equipment cannot open the access class) >=
    economically_extractable_kg (x the evaluated economic gates) >=
    mined_kg (a FACT passed by the caller) ... remaining_kg = economic -
    mined (a NEGATIVE remainder is the honest overshoot: mining beyond
    the economic estimate -- the fact is kept, never silently clamped).

    ``gates`` records every evaluated cut as (name, passed) for the
    GEO-11 classifier. The chain's monotonicity is enforced with a RAISE
    (1e-9): a ledger that invents mass cannot be constructed.
    """

    did: str
    dtype: str
    knowledge_grade: str
    geological_kg: float
    mineral_resource_kg: float
    classified_resource_kg: float
    technically_recoverable_kg: float
    economically_extractable_kg: float
    mined_kg: float
    remaining_kg: float
    gates: tuple[tuple[str, bool], ...]

    def to_facts(self) -> dict:
        """JSON-safe view (the GEO-11 planning seam)."""
        return {
            "did": self.did, "dtype": self.dtype,
            "knowledge_grade": self.knowledge_grade,
            "geological_kg": self.geological_kg,
            "mineral_resource_kg": self.mineral_resource_kg,
            "classified_resource_kg": self.classified_resource_kg,
            "technically_recoverable_kg": self.technically_recoverable_kg,
            "economically_extractable_kg": self.economically_extractable_kg,
            "mined_kg": self.mined_kg, "remaining_kg": self.remaining_kg,
            "gates": [[name, ok] for name, ok in self.gates],
        }


def reserve_ledger(
    deposit: DepositModel,
    knowledge_grade: str,
    technical_caps: TechnicalCaps,
    economics: Economics,
    *,
    mined_kg: float = 0.0,
) -> ReserveLedger:
    """Dress the deposit's books down the TZ 59.6 chain.

    The knowledge grade, the technical caps and the economics are ALL
    PARAMETERS -- the truth layer never awards itself a reserve class
    (``reserve_class`` stays "inferred" for GEO-4/5 measurements to move;
    the sim-opinion rule of TZ 59.6). Deterministic pure arithmetic on
    the record -- no draws, no stream, no state.
    """
    factor = KNOWLEDGE_DRESSING.get(knowledge_grade)
    if factor is None:
        raise ValueError(
            f"unknown knowledge grade {knowledge_grade!r} -- the ledger "
            "never guesses a class (known: "
            f"{sorted(KNOWLEDGE_DRESSING)})"
        )
    if mined_kg < 0.0:
        raise ValueError(f"negative mined mass {mined_kg!r}")
    if technical_caps.rig_reach_m < 0.0:
        raise ValueError("a rig cannot have negative reach")
    geological = deposit.rock_mass_kg
    resource = geological * deposit.ore_share
    classified = resource * factor
    # -- technical: the honest depth fraction inside the rig's reach -----
    top = deposit.depth_top_m
    bottom = top + deposit.thickness_m
    if top >= technical_caps.rig_reach_m:
        depth_frac = 0.0
    else:
        depth_frac = min(1.0, (min(bottom, technical_caps.rig_reach_m) - top)
                         / deposit.thickness_m)
    access_ok = deposit.access_class in technical_caps.access_classes
    technical = classified * depth_frac * (1.0 if access_ok else 0.0)
    # -- economic: every EVALUATED gate (None = not priced, not recorded) -
    gates: list[tuple[str, bool]] = [
        ("rig-reach", depth_frac > 0.0),
        (f"access:{deposit.access_class}", access_ok),
    ]
    econ_ok = True
    if economics.max_depth_m is not None:
        ok = deposit.depth_top_m <= economics.max_depth_m
        gates.append(("econ:depth", ok))
        econ_ok = econ_ok and ok
    if economics.max_strip_ratio is not None:
        strip = deposit.overburden_kg / geological  # waste : ore-rock
        ok = strip <= economics.max_strip_ratio
        gates.append(("econ:strip-ratio", ok))
        econ_ok = econ_ok and ok
    if economics.energy_intensity_kj_per_kg is not None \
            and economics.max_energy_kj_per_kg is not None:
        ok = economics.energy_intensity_kj_per_kg \
            <= economics.max_energy_kj_per_kg
        gates.append(("econ:energy", ok))
        econ_ok = econ_ok and ok
    economic = technical * (1.0 if econ_ok else 0.0)
    remaining = economic - mined_kg
    ledger = ReserveLedger(
        did=deposit.did, dtype=deposit.dtype,
        knowledge_grade=knowledge_grade,
        geological_kg=geological, mineral_resource_kg=resource,
        classified_resource_kg=classified,
        technically_recoverable_kg=technical,
        economically_extractable_kg=economic,
        mined_kg=mined_kg, remaining_kg=remaining,
        gates=tuple(gates),
    )
    # the monotone chain is a construction invariant: a ledger that
    # invents mass refuses to exist (the 1e-9 mass rule)
    chain = ((ledger.geological_kg, ledger.mineral_resource_kg,
              "resource"), (ledger.mineral_resource_kg,
                            ledger.classified_resource_kg, "classified"),
             (ledger.classified_resource_kg,
              ledger.technically_recoverable_kg, "technical"),
             (ledger.technically_recoverable_kg,
              ledger.economically_extractable_kg, "economic"))
    for big, small, label in chain:
        if small > big * (1.0 + 1e-9) + 1e-9:
            raise ValueError(
                f"{deposit.did}: the {label} stage exceeds its parent "
                f"({small!r} > {big!r}) -- the ledger must stay monotone"
            )
    return ledger


@dataclass(frozen=True)
class DepositModel:
    """One typed deposit: the full TZ section 12 property set.

    Identification
        ``did`` (unique per body), ``dtype`` (the causal type), the host
        ``province_pid``/``province_kind``, the ``host_rock`` (a GEO-1/3
        catalog id), the ``carriers`` mineral association (phase ids with
        shares in the ORE assemblage, sum 1.0) and the ``origin_process``
        that formed it.
    Spatial
        ``center`` (x, y) on the existing grid, ``area_cells``/``area_km2``
        (the spherical equirectangular cell area at the center latitude --
        the honest cos(lat) geometry), ``shape``, ``depth_top_m``,
        ``thickness_m``, ``depth_center_m`` (derived), ``heterogeneity``
        (the 0-1 nugget proxy GEO-4/5 instruments will widen on),
        ``structure`` (the faults/layers tie).
    Composition (TZ section 14 -- never mixed)
        ``ore_share`` (ore assemblage / rock), ``target_kind`` +
        ``target`` + ``grade_wt`` (the useful component IN THE DEPOSIT
        ROCK, computed from stoichiometry), ``grade_oxide_wt`` (the
        conventional oxide-bucket equivalent, stated separately -- native
        and sulfide carriers honestly keep their element bucket, never a
        fake oxide), ``impurities`` (the >=5 % non-target components,
        with the S/Cl/CO2 penalties flagged), ``volatile_free_wt`` /
        ``volatile_structural_wt`` (free vs structural water of the ore --
        the GEO-1 separation carried into grades).
    Physical
        ``density_kg_m3`` (ore mix x host), ``mohs_effective``,
        ``porosity`` (the host band midpoint), ``abrasiveness`` (0-1, the
        free-silica rule), ``wall_stability``, ``permeability``.
    Reserves (the monotone mass chain)
        ``rock_mass_kg`` = area x thickness x density (geometry, NEVER
        grade-inflated), ``ore_mass_kg`` = rock x ore_share,
        ``contained_mass_kg`` = rock x grade_wt,
        ``recoverable_mass_kg`` = contained x the carrier-route recovery.
        ``reserve_class`` is "inferred" for every deposit until GEO-4/5
        measurements exist (knowledge, not truth); ``uncertainty_pct``
        states the honest estimate band.
    Accessibility
        ``access_class`` (surface/shallow/deep), ``dip``, ``surface_state``
        (exposed/buried), ``drill_class`` (scoop/shallow-drill/deep-drill),
        ``overburden_kg`` (the pre-stripping mass), ``hazard``.
    """

    did: str
    dtype: str
    province_pid: int
    province_kind: str
    origin_process: str
    host_rock: str
    carriers: tuple[tuple[str, float], ...]
    ore_share: float
    target_kind: str
    target: str
    grade_wt: float
    grade_oxide_wt: float
    impurities: tuple[tuple[str, str], ...]  # (component, wt in ore)
    volatile_free_wt: float
    volatile_structural_wt: float
    center: tuple[int, int]
    area_cells: int
    area_km2: float
    shape: str
    depth_top_m: float
    thickness_m: float
    depth_center_m: float
    heterogeneity: float
    structure: str
    density_kg_m3: float
    mohs_effective: float
    porosity: float
    abrasiveness: float
    wall_stability: str
    permeability: str
    rock_mass_kg: float
    ore_mass_kg: float
    contained_mass_kg: float
    recoverable_mass_kg: float
    reserve_class: str
    uncertainty_pct: float
    access_class: str
    dip: str
    surface_state: str
    drill_class: str
    overburden_kg: float
    hazard: str
    note: str
    # GEO-9 slice 3 (TZ 59.2): the genetic geometry. Pure identity-derived
    # data (SHA on (did, body, 'geom') -- zero draws on the geo:<pid>:
    # deposits stream); None only for a hand-built record, never after a
    # real generation (deposit_invariants flags it).
    geometry: DepositGeometry | None = None
    # GEO-12 slice 3 (TZ 62.9): the BORATE FACIES of an evaporite basin.
    # Pure identity+history-derived data (SHA on (did, body, 'geo12') --
    # zero draws on the stream); None for every non-evaporite body and
    # every barren basin (the honest majority). Additive: pre-slice
    # records and saves keep the exact historical shape.
    borate_facies: BorateFacies | None = None


@dataclass(frozen=True)
class TypedDepositMap:
    """The typed deposit layer of one body (a pure value; no arrays)."""

    planet_id: str
    deposits: tuple[DepositModel, ...]
    column: tuple[SubsurfaceLayer, ...]


# ---------------------------------------------------------------------------
# Section 5. Generation (the geo:<pid>:deposits stream)
# ---------------------------------------------------------------------------

_DIRICHLET_KAPPA = 20.0  # carrier spread around the type's nominal mix
_HYDRATED_WATER_REF = 0.05  # 5 wt% crust H2O = the hydrated-crust reference


def _chem_scale(channel: str,
                chem: tuple[tuple[str, float], ...]) -> float:
    """The body's own measured channel re-grading the ore share (night-26
    precedent: no chemistry -> 1.0, the legacy behaviour; never a bonus)."""
    if not chem or channel == "none":
        return 1.0
    if channel == "metal":
        return geochem.metal_scale(chem)
    if channel == "silicate":
        return geochem.silicate_scale(chem)
    if channel == "water":
        water = geochem.water_wt(chem)
        if water is None:
            return 1.0
        return float(np.clip(water / _HYDRATED_WATER_REF, 0.2, 4.0))
    raise AssertionError(f"unknown chemistry channel {channel!r}")


def _cell_area_km2(planet: PlanetFacts, width: int, height: int,
                   y: int) -> float:
    """Spherical cell area at latitude row y (equirectangular, cos(lat)).

    The grid is the whole sphere: cell width shrinks with cos(latitude) --
    the honest geometry for reserves (a polar cell holds less rock than an
    equatorial one). Deterministic in (R, W, H, y); no draws.
    """
    lat_deg = 90.0 - (y + 0.5) / height * 180.0
    lat = math.radians(lat_deg)
    dlon_km = 2.0 * math.pi * planet.radius_km * max(math.cos(lat), 0.01) / width
    dlat_km = math.pi * planet.radius_km / height
    return dlon_km * dlat_km


def _carrier_mix(spec: DepositType, rng) -> tuple[tuple[str, float], ...]:
    """Seeded Dirichlet around the type's nominal carrier mix (sum 1.0)."""
    weights = np.array([nom for _, nom in spec.carriers], dtype=np.float64)
    shares = rng.dirichlet(_DIRICHLET_KAPPA * weights)
    shares = shares / shares.sum()
    return tuple(
        (pid, float(w))
        for (pid, _), w in zip(spec.carriers, shares, strict=True)
    )


def _target_of(carriers: tuple[tuple[str, float], ...]) -> tuple[str, str]:
    """The deposit's target = the DOMINANT carrier's target (stated rule)."""
    pid = max(carriers, key=lambda kv: (kv[1], -ord(kv[0][0])))[0]
    kind, name = PHASE_TARGETS[pid]
    return kind, name


def _ore_composition(carriers):
    """Weighted oxide-report of the ore assemblage (sums to 1.0)."""
    acc: dict[str, float] = {}
    for pid, share in carriers:
        for bucket, wt in mineralogy.phase_oxide_report(pid):
            acc[bucket] = acc.get(bucket, 0.0) + share * wt
    return acc


def _make_deposit(planet: PlanetFacts, spec: DepositType,
                  province: ProvinceModel, cells: np.ndarray,
                  column: tuple[SubsurfaceLayer, ...], rng,
                  width: int, height: int) -> DepositModel:
    """One deposit: every parameter drawn from a documented band."""
    # -- placement: a seeded cell of THIS province --------------------------
    pick = int(rng.integers(cells.shape[1]))
    x, y = (int(v) for v in cells[:, pick])
    # -- geometry (Class-B bands; the district scale is stated honestly) ----
    area_cells = int(rng.integers(spec.area_cells_band[0],
                                  spec.area_cells_band[1] + 1))
    area_km2 = area_cells * _cell_area_km2(planet, width, height, y)
    layer = _layer_of(column, spec.layer_name)
    # depth sampling respects BOTH the type's geological band and the named
    # layer of the bounded column (their intersection; never outside)
    lo = max(spec.depth_band_m[0], layer.top_m)
    hi = min(spec.depth_band_m[1], layer.top_m + layer.thickness_m)
    if hi <= lo:
        hi = lo + 1.0
    depth_top = float(rng.uniform(lo, hi))
    thickness = float(rng.uniform(spec.thickness_band_m[0],
                                  spec.thickness_band_m[1]))
    bottom = layer.top_m + layer.thickness_m
    if depth_top + thickness > bottom:  # still fit inside the named layer
        thickness = max(1.0, bottom - depth_top)
        # GEO-7 (night 65): the 1.0 m thickness FLOOR must not push the
        # slab's CENTER past the layer's bottom -- a depth drawn in the
        # layer's last half-metre (the geo7-deep scenario body caught
        # exactly that: volcanic-hosted at 499.65 m of a 500 m cover ->
        # center 500.15, an invariant violation the five real bodies'
        # seeds never drew). The slab rides up so the WHOLE of it
        # stays inside the named layer; the mass books (area x thickness
        # x density) are untouched -- only the depth moves, and only
        # in the degenerate sliver the floor created.
        if depth_top + 0.5 * thickness > bottom:
            depth_top = max(layer.top_m, bottom - 0.5 * thickness)
    # -- carriers and ore share ---------------------------------------------
    carriers = _carrier_mix(spec, rng)
    chem_scale = _chem_scale(spec.chemistry_channel, planet.chemistry)
    lo, hi = spec.ore_share_band
    ore_share = float(np.clip(
        rng.uniform(lo, hi) * chem_scale, 0.001, 0.995))
    # -- host rock (country rock of the ensemble, or the type's own body) ---
    ensemble = [rid for rid, _ in province.rocks]
    if spec.host_preference == "type" and spec.type_hosts:
        host = str(spec.type_hosts[int(
            rng.integers(len(spec.type_hosts)))])
    else:
        pool = [rid for rid in spec.hosts if rid in ensemble]
        if not pool:
            pool = list(spec.type_hosts) or list(spec.hosts)
        host = pool[int(rng.integers(len(pool)))]
    # -- grade (TZ section 14: computed, never decorative) -------------------
    kind, name = _target_of(carriers)
    content = sum(share * _component_content(pid, kind, name)
                  for pid, share in carriers)
    grade_wt = ore_share * content
    ore_report = _ore_composition(carriers)
    oxide_key = {"Fe": "FeO", "Ti": "TiO2", "Al": "Al2O3", "Na": "Na2O",
                 "Cr": "Cr2O3", "Ni": "NiO", "Cu": "CuO", "S": "S",
                 "Ca": "CaO", "Si": "SiO2", "P": "P2O5", "Mg": "MgO",
                 }.get(name, "H2O")
    # The oxide-bucket equivalent: the SINGLE conventional bucket of the
    # target, plus the element bucket where the carriers are native/sulfide
    # (they honestly have no oxide form -- never a fake one). Magnetite's
    # ferric share stays in its Fe2O3 bucket: the split IS the valence
    # information, folding it back into FeO would erase it.
    bucket_wt = ore_report.get(oxide_key, 0.0)
    if oxide_key != name:
        bucket_wt += ore_report.get(name, 0.0)
    grade_oxide_wt = ore_share * bucket_wt
    impurities = tuple(
        (bucket, round(wt, 4))
        for bucket, wt in sorted(ore_report.items(),
                                 key=lambda kv: (-kv[1], kv[0]))
        if bucket not in (oxide_key, "H2O") and wt >= 0.05
    )
    volatile_structural = sum(
        share * mineralogy.phase_water_equivalent(pid)
        for pid, share in carriers if not mineralogy.phase_is_ice(pid))
    volatile_free = sum(share for pid, share in carriers
                        if mineralogy.phase_is_ice(pid))
    # -- physical properties (derived from the catalog, not invented) --------
    ore_density = sum(share * mineralogy.phase_density_kg_m3(pid)
                      for pid, share in carriers)
    host_density = mineralogy.ROCKS[host].density_kg_m3
    density = ore_share * ore_density + (1.0 - ore_share) * host_density
    host_mohs_mid = 0.5 * sum(mineralogy.ROCKS[host].mohs)  # the band midpoint
    mohs = ore_share * sum(share * mineralogy.phase_mohs(pid)
                           for pid, share in carriers) \
        + (1.0 - ore_share) * host_mohs_mid
    mohs = round(mohs / 0.25) * 0.25
    por_lo, por_hi = mineralogy.ROCKS[host].porosity
    porosity = 0.5 * (por_lo + por_hi)
    abrasiveness = sum(
        share * _ABRASIVENESS.get(pid, 0.5) for pid, share in carriers)
    if volatile_free > 0.1 or porosity > 0.35:
        stability = "poor"
    elif porosity > 0.12:
        stability = "fair"
    else:
        stability = "good"
    if porosity > 0.30:
        permeability = "high"
    elif porosity > 0.08:
        permeability = "moderate"
    else:
        permeability = "low"
    # -- reserves: the monotone mass chain (geometry, never grade-inflated) --
    rock_mass = area_km2 * 1.0e6 * thickness * density
    ore_mass = rock_mass * ore_share
    contained = rock_mass * grade_wt
    target_carriers = [
        (pid, share) for pid, share in carriers
        if _component_content(pid, kind, name) > 0.0
    ]
    target_pool = sum(share for _, share in target_carriers) or 1.0
    recovery = sum(share * _recovery(pid)
                   for pid, share in target_carriers) / target_pool
    recoverable = contained * recovery
    # -- epistemics and accessibility ----------------------------------------
    uncertainty = float(rng.uniform(*spec.uncertainty_band_pct))
    het = round(float(rng.uniform(*spec.heterogeneity_band)), 2)
    if depth_top < 2.0:
        access = "surface"
    elif depth_top < 50.0:
        access = "shallow"
    else:
        access = "deep"
    if access == "surface" and thickness < 3.0:
        drill = "scoop"
    elif depth_top < 50.0:
        drill = "shallow-drill"
    else:
        drill = "deep-drill"
    overburden = area_km2 * 1.0e6 * depth_top * 2400.0  # nominal cover
    hazard = "nominal"
    if volatile_free > 0.1:
        hazard = "sublimation/collapse on breach"
    elif porosity > 0.35:
        hazard = "wall collapse (unconsolidated)"
    elif ore_report.get("S", 0.0) >= 0.10:
        hazard = "SO2 on roasting (sulfide penalty)"
    elif ore_report.get("Cl", 0.0) >= 0.10:
        hazard = "corrosive brines (chloride penalty)"
    depth_center = depth_top + 0.5 * thickness
    return DepositModel(
        did="",  # renumbered by the caller (stable order)
        dtype=spec.dtype,
        province_pid=province.pid,
        province_kind=province.kind,
        origin_process=next((p for p in spec.required_process
                             if p in province.processes),
                            spec.required_process[0]),
        host_rock=host,
        carriers=carriers,
        ore_share=ore_share,
        target_kind=kind,
        target=name,
        grade_wt=grade_wt,
        grade_oxide_wt=grade_oxide_wt,
        impurities=impurities,
        volatile_free_wt=volatile_free,
        volatile_structural_wt=volatile_structural,
        center=(x, y),
        area_cells=area_cells,
        area_km2=area_km2,
        shape=spec.shape,
        depth_top_m=depth_top,
        thickness_m=thickness,
        depth_center_m=depth_center,
        heterogeneity=het,
        structure=spec.structure,
        density_kg_m3=density,
        mohs_effective=mohs,
        porosity=porosity,
        abrasiveness=abrasiveness,
        wall_stability=stability,
        permeability=permeability,
        rock_mass_kg=rock_mass,
        ore_mass_kg=ore_mass,
        contained_mass_kg=contained,
        recoverable_mass_kg=recoverable,
        reserve_class="inferred",
        uncertainty_pct=uncertainty,
        access_class=access,
        dip=spec.dip,
        surface_state="exposed" if depth_top < 0.5 else "buried",
        drill_class=drill,
        overburden_kg=overburden,
        hazard=hazard,
        note=(f"{spec.genesis_name} (TZ 13.{spec.tz_genesis}); "
              f"{spec.note}; district-scale body at the sim's cell "
              f"resolution"),
    )


# grid dimensions arrive as explicit parameters -- no module state, the
# generator is a pure function of its arguments.


def _largest_remainder(total: int,
                       shares: list[float]) -> list[int]:
    """Deterministic proportional split of `total` over `shares` (largest
    remainder, ties by index) -- the honest apportionment, no rounding drift."""
    if not shares:
        return []
    raw = [total * s for s in shares]
    counts = [math.floor(v) for v in raw]
    rest = total - sum(counts)
    order = sorted(range(len(raw)),
                   key=lambda i: (-(raw[i] - math.floor(raw[i])), i))
    for i in range(max(0, rest)):
        counts[order[i % len(order)]] += 1
    return counts


def generate_typed_deposits(
    planet: PlanetFacts,
    history: GeologicalHistory,
    provinces: ProvinceMap,
    *,
    episode_seed: int,
) -> TypedDepositMap:
    """Level D entry: the body's typed deposits, deterministic in (id, seed).

    Causality (TZ section 13, impossible to bypass): a deposit of type T
    exists only where (a) T is in the host province's ``deposit_classes``
    (the GEO-2 forward link), (b) one of T's required processes acted ON
    THAT PROVINCE, and (c) the body-level gate holds. The seeded parts draw
    from ``geo:<planet_id>:deposits`` of the EPISODE seed -- no surface
    stream is ever consumed; the legacy deposit grid stays byte-identical.

    Refuses loudly on a body with no solid surface (the sim.get_surface
    contract, TZ section 17) and on mismatched planet/history/provinces.
    """
    if not planet.landable or not history.accessible_surface:
        raise ValueError(
            f"{planet.name}: no solid surface ({planet.body_class}) -- "
            "typed deposits are impossible (TZ section 17)"
        )
    if history.planet_id != planet.id:
        raise ValueError(f"history is for {history.planet_id!r}, not {planet.id!r}")
    if provinces.planet_id != planet.id:
        raise ValueError(
            f"province map is for {provinces.planet_id!r}, not {planet.id!r}"
        )
    width, height = provinces.grid.shape
    column = subsurface_column(planet, history)
    gates = _body_gates(planet, history)
    rng = generator(stream_seed(int(episode_seed), f"geo:{planet.id}:deposits"))

    area_shares = provinces.area_shares()
    per_province_cells = {
        prov.pid: np.stack(np.nonzero(provinces.grid == prov.pid))
        for prov in provinces.provinces
    }

    collected: list[DepositModel] = []
    for spec in _DEPOSIT_TYPES:
        # body-level gates (the type's own premise; never a per-body bonus)
        if spec.dtype == "placer" and not gates["water"]:
            continue
        if spec.dtype == "evaporite" and not gates["evaporite"]:
            continue
        if spec.dtype == "cryogenic" and not gates["cold"]:
            continue
        if spec.dtype in ("hydrated", "brine-derived") \
                and not gates["cryovolcanism"]:
            continue
        if spec.dtype == "impact-reworked" and not gates["impact_heavy"]:
            continue
        legal = [
            prov for prov in provinces.provinces
            if spec.dtype in prov.deposit_classes
            and any(p in prov.processes for p in spec.required_process)
        ]
        if not legal:
            continue
        n_total = max(1, round(spec.rate_per_body
                               * rng.uniform(0.8, 1.25)))
        shares = [area_shares[prov.pid] for prov in legal]
        counts = _largest_remainder(n_total, shares)
        for prov, k in zip(legal, counts, strict=True):
            cells = per_province_cells[prov.pid]
            if cells[0].size == 0:
                continue
            for _ in range(int(k)):
                collected.append(
                    _make_deposit(planet, spec, prov, cells, column, rng,
                                  width, height)
                )

    # stable order: type, then center -- ids follow the order (determinism)
    collected.sort(key=lambda d: (d.dtype, d.center[0], d.center[1],
                                  d.province_pid))
    # GEO-9 slice 3: the genetic geometry rides the renumbering pass -- it
    # is derived from the FINAL identity (did) by SHA hashing, never drawn
    # from the stream (which the draws above have already fully consumed).
    numbered: list[DepositModel] = []
    for i, d in enumerate(collected):
        nd = replace(d, did=f"{planet.id}#d{i:03d}")
        nd = replace(nd, geometry=deposit_geometry(nd))
        # GEO-12 slice 3 (TZ 62.9): the borate facies rides the SAME
        # renumbering pass, derived from the FINAL identity + the body's
        # history (the causal gates + the SHA lottery inside
        # borate_facies) -- NOT ONE stream draw is added; the night-61..67
        # generation replays and the mass books stand untouched.
        numbered.append(replace(nd, borate_facies=borate_facies(nd, history)))
    deposits = tuple(numbered)
    return TypedDepositMap(
        planet_id=planet.id, deposits=deposits, column=column
    )


# ---------------------------------------------------------------------------
# Section 6. Detail on demand (TZ section 15.5: refine, never rewrite)
# ---------------------------------------------------------------------------


def local_detail(deposit: DepositModel, episode_seed: int,
                 cells: int = 16) -> tuple[float, ...]:
    """Mass-conserving within-deposit grade texture, deterministic in seed.

    The refinement splits the deposit's contained mass over ``cells``
    sub-cells (shares sum to 1.0 exactly): the per-cell grade is the
    deposit's grade x share x cells. It is a PURE view -- the deposit's own
    rock/ore/contained/recoverable masses, grade and depths are never
    rewritten (TZ section 15.5: refinement must not change the physical
    truth). GEO-4/5 consume this for ground-truth sampling.
    """
    if cells < 1:
        raise ValueError(f"cells must be >= 1, got {cells}")
    rng = generator(stream_seed(int(episode_seed), f"geo:{deposit.did}:detail"))
    shares = rng.dirichlet(np.full(cells, 5.0))
    shares = shares / shares.sum()
    return tuple(float(s) for s in shares)


# ---------------------------------------------------------------------------
# Section 6.5. The cell->deposit footprint (GEO-6; pure geometry, no draws)
# ---------------------------------------------------------------------------


def deposit_footprints(
    dmap: TypedDepositMap,
    width: int,
    height: int,
) -> dict[tuple[int, int], str]:
    """Cell -> deposit id for every typed deposit on the grid (GEO-6).

    ``DepositModel`` carries the deposit's center and ``area_cells`` as
    AREA STATISTICS, not a cell list; this pure function derives the
    footprint the statistics describe: a deterministic breadth-first
    expansion from each deposit's center (ring order fixed: the 8
    neighbours in (dx, dy) sorted order), claiming up to
    ``area_cells`` UNCLAIMED cells, x wrapping the antimeridian, y
    clipped at the poles. Deposits claim in the map's stable order
    (``did`` -- the generation's own sort), so a contested cell belongs
    to the earlier deposit deterministically.

    NO rng stream is consumed -- the footprint is a fixed geometric rule
    derived from already-drawn facts (center, area), so the same map
    always yields the same footprint, and a save/load replays it without
    persisting anything. The legacy abundance grid is NOT touched: the
    footprint only labels WHICH deposit a cell's mass belongs to; the
    minable mass carrier stays the P1-T05 grid.
    """
    claim: dict[tuple[int, int], str] = {}
    # the 8-neighbour ring order, deterministic (dx before dy, sign order -0+)
    ring = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
    for d in dmap.deposits:
        need = max(1, int(d.area_cells))
        placed = 0
        if d.center not in claim:
            # the deposit's OWN center cell belongs to it first
            claim[d.center] = d.did
            placed = 1
        frontier: list[tuple[int, int]] = [d.center]
        seen: set[tuple[int, int]] = {d.center}
        while placed < need and frontier:
            nxt: list[tuple[int, int]] = []
            for (cx, cy) in frontier:
                for dx, dy in ring:
                    x = (cx + dx) % width  # the antimeridian wraps
                    y = cy + dy
                    cell = (x, y)
                    if not (0 <= y < height) or cell in seen:
                        continue
                    seen.add(cell)
                    nxt.append(cell)
            # ring order is breadth-first: the whole next ring before any
            # deeper one; within a ring the fixed (dx, dy) order above
            for cell in nxt:
                if cell in claim:
                    continue
                claim[cell] = d.did
                placed += 1
                if placed >= need:
                    break
            frontier = nxt
    return claim


# ---------------------------------------------------------------------------
# Section 7. The acceptance machinery (mechanical, deterministic)
# ---------------------------------------------------------------------------


def deposit_invariants(
    planet: PlanetFacts,
    history: GeologicalHistory,
    provinces: ProvinceMap,
    dmap: TypedDepositMap,
) -> list[str]:
    """All causal/mass/structure violations (empty == healthy).

    Checks: planet/history/province map agree; the column is contiguous and
    positive; every deposit's type exists, is legal IN ITS PROVINCE (class
    link + any-of process) and passes the body gates; the host rock is a
    catalog rock allowed by the type; carriers are catalog phases summing
    to 1.0; the mass chain is monotone (rock >= ore >= contained >=
    recoverable >= 0, 1e-6 relative); grade never exceeds ore share; the
    center cell belongs to the claimed province; the depth center sits in
    the named layer; ids are unique.
    """
    bad: list[str] = []
    if dmap.planet_id != planet.id or history.planet_id != planet.id \
            or provinces.planet_id != planet.id:
        bad.append("planet/history/province-map disagreement")
        return bad
    gates = _body_gates(planet, history)
    column = dmap.column
    for i in range(1, len(column)):
        if abs(column[i].top_m
               - (column[i - 1].top_m + column[i - 1].thickness_m)) > 1e-6:
            bad.append(f"column gap/overlap at layer {i}")
    seen: set[str] = set()
    for d in dmap.deposits:
        tag = d.did or d.dtype
        if d.did in seen:
            bad.append(f"duplicate deposit id {d.did}")
        seen.add(d.did)
        spec = DEPOSIT_TYPES.get(d.dtype)
        if spec is None:
            bad.append(f"{tag}: unknown type {d.dtype!r}")
            continue
        if not 0 <= d.province_pid < len(provinces.provinces):
            bad.append(f"{tag}: province index out of range")
            continue
        prov = provinces.provinces[d.province_pid]
        if spec.dtype not in prov.deposit_classes:
            bad.append(f"{tag}: type not allowed in province {prov.kind}")
        if not any(p in prov.processes for p in spec.required_process):
            bad.append(f"{tag}: process premise missing in province")
        if d.origin_process not in prov.processes:
            bad.append(f"{tag}: origin process not a province process")
        if spec.dtype == "placer" and not gates["water"]:
            bad.append(f"{tag}: placer without the water gate")
        if spec.dtype == "evaporite" and not gates["evaporite"]:
            bad.append(f"{tag}: evaporite without the closing-basin gate")
        if spec.dtype == "cryogenic" and not gates["cold"]:
            bad.append(f"{tag}: cryogenic on a warm body")
        if spec.dtype in ("hydrated", "brine-derived") \
                and not gates["cryovolcanism"]:
            bad.append(f"{tag}: brine/hydrated without cryovolcanism")
        if spec.dtype == "impact-reworked" and not gates["impact_heavy"]:
            bad.append(f"{tag}: impact-reworked without the heavy record")
        allowed_hosts = set(spec.hosts) | set(spec.type_hosts)
        if d.host_rock not in mineralogy.ROCKS:
            bad.append(f"{tag}: host {d.host_rock!r} not a catalog rock")
        elif d.host_rock not in allowed_hosts:
            bad.append(f"{tag}: host {d.host_rock!r} not allowed for type")
        if d.province_kind != prov.kind:
            bad.append(f"{tag}: province kind mismatch")
        total = math.fsum(w for _, w in d.carriers)
        if abs(total - 1.0) > 1e-9:
            bad.append(f"{tag}: carrier shares sum {total!r}")
        for pid, _ in d.carriers:
            if pid not in mineralogy.PHASE_IDS:
                bad.append(f"{tag}: carrier {pid!r} not a catalog phase")
        if not 0.0 < d.ore_share <= 1.0:
            bad.append(f"{tag}: ore share {d.ore_share!r} out of (0, 1]")
        if d.grade_wt > d.ore_share + 1e-12:
            bad.append(f"{tag}: grade {d.grade_wt!r} exceeds ore share")
        if d.grade_wt < 0.0:
            bad.append(f"{tag}: negative grade")
        chain = (d.rock_mass_kg, d.ore_mass_kg, d.contained_mass_kg,
                 d.recoverable_mass_kg)
        if not all(v >= 0.0 for v in chain):
            bad.append(f"{tag}: negative mass in the chain")
        for big, small, label in (
            (chain[0], chain[1], "ore"),
            (chain[1], chain[2], "contained"),
            (chain[2], chain[3], "recoverable"),
        ):
            if small > big * (1.0 + 1e-6):
                bad.append(f"{tag}: {label} mass exceeds its parent")
        x, y = d.center
        w, h = provinces.grid.shape
        if not (0 <= x < w and 0 <= y < h):
            bad.append(f"{tag}: center out of the grid")
        elif int(provinces.grid[x, y]) != d.province_pid:
            bad.append(f"{tag}: center not in the claimed province")
        if d.area_cells < 1 or d.area_km2 <= 0.0:
            bad.append(f"{tag}: empty area")
        if d.depth_top_m < 0.0 or d.thickness_m <= 0.0:
            bad.append(f"{tag}: bad depth interval")
        layer = _layer_of(column, spec.layer_name)
        if not layer.top_m - 1e-6 <= d.depth_center_m <= \
                layer.top_m + layer.thickness_m + 1e-6:
            bad.append(f"{tag}: center depth outside the {layer.name} layer")
        if not 0.0 < d.uncertainty_pct < 100.0:
            bad.append(f"{tag}: uncertainty out of (0, 100)")
        if d.reserve_class != "inferred":
            bad.append(f"{tag}: truth layer awards knowledge classes")
        # GEO-12 slice 3 (TZ 62.9): the borate facies obeys its causal
        # gates and its bands -- a facies outside them cannot exist.
        if d.borate_facies is not None:
            f = d.borate_facies
            src_ok = any(history.has_episode(e)
                         for e in _BORON_SOURCE_EPISODES)
            if d.dtype != "evaporite" \
                    or history.water_history != "transient-ancient" \
                    or not src_ok:
                bad.append(f"{tag}: borate facies without its causal premise")
            if f.phase not in BORATE_PHASES:
                bad.append(f"{tag}: borate phase {f.phase!r} outside the "
                           "vocabulary")
            lo, hi = _BORATE_MEMBER_SHARE_BAND
            if not lo <= f.member_share <= hi:
                bad.append(f"{tag}: borate member share {f.member_share!r} "
                           f"outside the ({lo}, {hi}) band")
            glo, ghi = _BORATE_MEMBER_GRADE_BAND
            if not glo <= f.member_b2o3_wt <= ghi:
                bad.append(f"{tag}: borate member grade "
                           f"{f.member_b2o3_wt!r} outside the "
                           f"({glo}, {ghi}) band")
        # GEO-9 slice 3 (TZ 59.2): the genetic geometry must exist on every
        # generated record and follow the type's genesis with its bands.
        if d.geometry is None:
            bad.append(f"{tag}: the genetic geometry is missing")
        else:
            g = d.geometry
            if g.form not in FORM_SPECS:
                bad.append(f"{tag}: form {g.form!r} outside the closed "
                           "vocabulary")
            else:
                if GENETIC_FORMS.get(d.dtype) != g.form:
                    bad.append(f"{tag}: form {g.form!r} does not follow the "
                               "type's genesis")
                a_lo, a_hi = FORM_SPECS[g.form]["aspect"]
                if not a_lo - 1e-9 <= g.aspect_ratio <= a_hi + 1e-9:
                    bad.append(f"{tag}: aspect ratio {g.aspect_ratio!r} "
                               f"outside the {g.form} band")
                c_lo, c_hi = FORM_SPECS[g.form]["continuity"]
                if not c_lo - 1e-9 <= g.continuity <= c_hi + 1e-9:
                    bad.append(f"{tag}: continuity {g.continuity!r} "
                               f"outside the {g.form} band")
                if not 0.0 <= g.strike_deg < 360.0:
                    bad.append(f"{tag}: strike {g.strike_deg!r} not an "
                               "azimuth in [0, 360)")
                dip_band = FORM_SPECS[g.form]["dip"]
                if dip_band is None:
                    if g.dip_deg is not None:
                        bad.append(f"{tag}: {g.form} has no structural "
                                   "surface -- dip must be None")
                elif g.dip_deg is None \
                        or not dip_band[0] - 1e-9 <= g.dip_deg \
                        <= dip_band[1] + 1e-9:
                    bad.append(f"{tag}: dip {g.dip_deg!r} outside the "
                               f"{g.form} band")
                bd_lo, bd_hi = FORM_SPECS[g.form]["boundary"]
                if not bd_lo - 1e-9 <= g.boundary_pm_pct <= bd_hi + 1e-9:
                    bad.append(f"{tag}: boundary band {g.boundary_pm_pct!r} "
                               f"outside the {g.form} band")
                th_lo, th_hi = FORM_SPECS[g.form]["thickness_pm"]
                if not th_lo - 1e-9 <= g.thickness_pm_pct <= th_hi + 1e-9:
                    bad.append(f"{tag}: thickness band "
                               f"{g.thickness_pm_pct!r} outside the "
                               f"{g.form} band")
                lo_pm = _DEPTH_PM_REL[0] * d.depth_top_m - 1e-9
                hi_pm = _DEPTH_PM_REL[1] * d.depth_top_m + 1e-9
                if not lo_pm <= g.depth_pm_m <= hi_pm:
                    bad.append(f"{tag}: depth band {g.depth_pm_m!r} outside "
                               "the 2-8 %-of-depth prior")
                if abs(g.grade_pm_pct - d.uncertainty_pct) > 1e-9:
                    bad.append(f"{tag}: the grade band must be the record's "
                               "own uncertainty_pct (one system, TZ 57)")
    return bad


__all__ = [
    "DEPOSIT_TYPES",
    "FORM_SPECS",
    "GENETIC_FORMS",
    "KNOWLEDGE_DRESSING",
    "PHASE_TARGETS",
    "RECOVERY_ROUTES",
    "BlockPanel",
    "DepositGeometry",
    "DepositModel",
    "DepositType",
    "Economics",
    "ReserveLedger",
    "SubsurfaceLayer",
    "TechnicalCaps",
    "TypedDepositMap",
    "block_panel",
    "borate_facies",
    "deposit_geometry",
    "deposit_invariants",
    "generate_typed_deposits",
    "local_detail",
    "parcel_carrier_rows",
    "realized_b2o3_kg",
    "reserve_ledger",
    "route_abrasiveness",
    "subsurface_column",
]
