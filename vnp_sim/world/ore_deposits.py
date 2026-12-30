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
    deposits = tuple(
        replace(d, did=f"{planet.id}#d{i:03d}")
        for i, d in enumerate(collected)
    )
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
    return bad


# ---------------------------------------------------------------------------
# Section 8. GEO-9 slice 3: per-type deposit GEOMETRY (TZ section 59.2)
#
# The honest 3-D shape of each typed body, DERIVED (never redrawn) from the
# facts ``DepositModel`` already carries: dtype (the genetic type -> the
# shape family), area_km2/area_cells (the lateral extent), thickness_m (the
# drawn mean slab thickness -- a FACT, restated verbatim), dip (the drawn dip
# WORD), heterogeneity (the drawn 0-1 nugget proxy). All new numbers come from
# closed-form geology scalings plus the coordinate-hash jitter pattern
# (``sampling._ground_u``): a stream seed derived from the deposit's OWN id
# and lattice coordinates -- ZERO draws from any generation stream, so the
# typed map, the legacy grid and every existing anchor stay byte-identical.
# Nothing below is called by generation; the geometry is a pure LAZY view of
# the finished deposit (no new DepositModel fields -- the frozen dataclass is
# the byte-identity contract, see tests/test_refinery.py's hand-built dicts).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DepositGeometry:
    """The 3-D shape of one typed deposit (TZ section 59.2/59.7).

    ``kind``
        The genetic shape family (the closed vocabulary of
        ``DTYPE_GEOMETRY_KIND``): vein, stratiform, blanket, channel, lens,
        disseminated, layered-mafic.
    ``strike_deg``
        Azimuth of the long axis, 0-360 (arbitrary per body -- the
        coordinate-hash jitter).
    ``dip_deg``
        True dip of the body's mid-plane, 0-90, CONSISTENT with the drawn
        dip word on the deposit (a "flat" fact stays < 5 deg).
    ``length_m`` / ``width_m``
        Lateral extents along/across strike. Rectangle kinds conserve
        L x W = the drawn footprint area; ellipse kinds conserve
        pi L W / 4 = the drawn footprint area (the mass chain's area).
    ``thickness_mean_m``
        The drawn slab thickness, VERBATIM (``DepositModel.thickness_m``);
        the geometry never redraws a fact it already has.
    ``thickness_var``
        Pinch-and-swell: the CV of local thickness along strike.
    ``boundary_sharpness``
        0 = fully gradational boundary (a halo that tapers out), 1 = a sharp
        wall (the tabular/massive kinds cut at the contact).
    ``grade_cv``
        The CV of local grade inside the body (the drawn ``heterogeneity``
        nugget proxy scaled per kind).
    ``grade_correlation_len_m``
        The geostatistical range of the grade field (lateral); grade varies
        smoothly inside this scale and is point-symmetric about the center
        so the footprint-wide mean equals the deposit's own ``grade_wt``.
    ``vertical_range_m``
        The grade-field correlation range in DEPTH (~ the slab's own
        half-thickness: one geological unit's grade is one value through it).
    ``envelope``
        "rectangle" | "ellipse" -- the lateral footprint shape of the kind.
    ``derived_from``
        The causality trace: the ``DepositModel`` fact names this geometry
        was derived from (the ``subsurface.StratigraphicLayer`` idiom).
    """

    kind: str
    strike_deg: float
    dip_deg: float
    length_m: float
    width_m: float
    thickness_mean_m: float
    thickness_var: float
    boundary_sharpness: float
    grade_cv: float
    grade_correlation_len_m: float
    vertical_range_m: float
    envelope: str
    derived_from: tuple[str, ...]


#: dtype -> the genetic shape family. ONE kind per dtype, closed over the
#: 16-name ``_DEPOSIT_TYPES`` vocabulary (an unknown dtype raises loudly --
#: a deposit type without an honest shape is a modelling bug, not a
#: convenient default). Basis: the type table's own ``shape``/``structure``
#: text (GEO-3) re-read as geometry:
#:   magmatic-segregation  "lens ... layered-intrusion cumulate bands" ->
#:     layered-mafic (steep tabular cumulate bands; the Bushveld-class
#:     chromitite concept, Class-B: laterally continuous marker bands of
#:     layered intrusions).
#:   volcanic-hosted  "disseminations through the flow stack" (the lunar
#:     mare Fe-Ti concept) -> disseminated (a big, flat, low-grade halo).
#:   regolith-concentrate  "gardening-concentrated fines" -> blanket (a
#:     thin surface sheet, gradational at its gardened base).
#:   primordial-crust  "primary floatation-crust blocks" -> stratiform
#:     (the anorthositic highlands are a thick, near-flat regional unit).
#:   impact-reworked  "crater-floor melt sheets, suevite blankets" ->
#:     stratiform (a crater-floor sheet; sharp contacts against the suevite).
#:   hydrothermal-vein  "fault-controlled veins" -> vein.
#:   seafloor-massive-sulfide  "vent mounds" -> lens (an equant mound/pod;
#:     the Cyprus/VMS analog).
#:   placer  "water-winnowed heavy-mineral lags" -> channel (a paleo-drainage
#:     ribbon; the highest nugget effect of the set).
#:   sedimentary / diagenetic / evaporite / cryogenic  bedded sheets ->
#:     stratiform (beds and basin fills are the type case; cryogenic is the
#:     polar cold-trap fill -- a flat cap/slab).
#:   hydrated  "aqueously altered crust blankets" -> disseminated
#:     (alteration halos are THE gradational case; Dawn hydrated Ceres class).
#:   brine-derived  "facula-spots" (the Occator salt spots) -> lens
#:     (small bright pods).
#:   metamorphic-hosted  "segregations along the foliation" -> lens
#:     (foliation-concordant lenses, variable dip).
#:   orogenic-magmatic  "pegmatite-class pockets" -> lens (zoned pods).
DTYPE_GEOMETRY_KIND: dict[str, str] = {
    "magmatic-segregation": "layered-mafic",
    "volcanic-hosted": "disseminated",
    "regolith-concentrate": "blanket",
    "primordial-crust": "stratiform",
    "impact-reworked": "stratiform",
    "hydrothermal-vein": "vein",
    "seafloor-massive-sulfide": "lens",
    "placer": "channel",
    "sedimentary": "stratiform",
    "diagenetic": "stratiform",
    "evaporite": "stratiform",
    "cryogenic": "stratiform",
    "hydrated": "disseminated",
    "brine-derived": "lens",
    "metamorphic-hosted": "lens",
    "orogenic-magmatic": "lens",
}

#: The closed per-kind geometry vocabulary (all bands are Class-C
#: order-of-magnitude geology scalings unless a Class-B anchor is named):
#:   aspect -- vein districts are fault corridors (strike length >> width:
#:     aspect 8-20, the map trace of a fault-hosted vein field at district
#:     scale); stratiform beds blanket basins (1.5-4); channels ribbon
#:     (6-12); pods and halos are equant (1.2-2.5).
#:   tcv -- pinch-and-swell thickness CV along strike: the classic vein
#:     texture (0.25-0.5); cumulate bands are remarkably planar (0.05-0.2,
#:     Class-B: the Bushveld marker-band continuity); beds 0.1-0.3.
#:   boundary -- veins and cumulates cut sharply at their walls (0.85-0.95);
#:     sedimentary contacts mostly sharp (0.7-0.9); alteration halos and
#:     gardened blankets fade (0.05-0.45 -- a halo has no wall).
#:   cv_scale -- local grade CV = heterogeneity x scale, clipped to <= 1 so
#:     the grade field can never go negative by construction: veins/placers
#:     are nuggety (the "nugget effect" of narrow-vein districts, Class-B
#:     geostatistical practice; scale 1.25-1.3), disseminated halos smooth
#:     (0.45), beds between (0.6).
#:   range_frac -- the grade correlation length as a share of the SHORT
#:     lateral extent: beds/halos are continuous along their own extent
#:     (0.4-0.45), nuggety corridors short-ranged (0.15-0.2). Class-B
#:     anchor: the geostatistical range commonly sits near one third of the
#:     deposit's short dimension (the spherical-variogram rule of thumb,
#:     Journel & Huijbregts 1978, "Mining Geostatistics"); the per-kind
#:     spread around it encodes the honest ordering, not a precise survey.
#:   envelope -- "rectangle" (tabular kinds) | "ellipse" (pods/halos).
_KIND_SPECS: dict[str, dict] = {
    "vein": dict(aspect=(8.0, 20.0), tcv=(0.25, 0.50),
                 boundary=(0.85, 0.95), cv_scale=1.30, range_frac=0.15,
                 envelope="rectangle"),
    "stratiform": dict(aspect=(1.5, 4.0), tcv=(0.10, 0.30),
                       boundary=(0.70, 0.90), cv_scale=0.60, range_frac=0.40,
                       envelope="rectangle"),
    "blanket": dict(aspect=(1.5, 3.0), tcv=(0.15, 0.40),
                    boundary=(0.20, 0.45), cv_scale=0.90, range_frac=0.35,
                    envelope="rectangle"),
    "channel": dict(aspect=(6.0, 12.0), tcv=(0.30, 0.60),
                    boundary=(0.50, 0.75), cv_scale=1.25, range_frac=0.20,
                    envelope="rectangle"),
    "lens": dict(aspect=(1.2, 2.5), tcv=(0.20, 0.45),
                boundary=(0.75, 0.95), cv_scale=1.00, range_frac=0.30,
                envelope="ellipse"),
    "disseminated": dict(aspect=(1.2, 3.0), tcv=(0.10, 0.30),
                         boundary=(0.05, 0.25), cv_scale=0.45, range_frac=0.45,
                         envelope="ellipse"),
    "layered-mafic": dict(aspect=(2.0, 4.0), tcv=(0.05, 0.20),
                          boundary=(0.85, 0.95), cv_scale=0.80, range_frac=0.25,
                          envelope="rectangle"),
}

#: True-dip bands per (kind, drawn dip WORD). The drawn word is a FACT and
#: constrains the band (a "flat" deposit stays < 5 deg -- pinned); the band
#: inside the word is the per-kind honesty: fault-controlled veins are steep
#: (55-85), cumulate bands steep-to-moderate (35-75), foliation-concordant
#: lenses variable (10-55), mounds gently inclined. Closed over the
#: (kind, dip) pairs the 16 dtypes realize -- anything else raises loudly.
_KIND_DIP_BANDS: dict[tuple[str, str], tuple[float, float]] = {
    ("vein", "steep"): (55.0, 85.0),
    ("layered-mafic", "steep"): (35.0, 75.0),
    ("stratiform", "flat"): (0.5, 4.0),
    ("blanket", "flat"): (0.5, 3.0),
    ("channel", "flat"): (0.5, 3.0),
    ("disseminated", "flat"): (0.5, 4.0),
    ("lens", "flat"): (0.0, 12.0),
    ("lens", "variable"): (10.0, 55.0),
}

#: The facts ``geometry_of`` consults (the causality trace payload).
_GEOMETRY_DERIVED_FROM: tuple[str, ...] = (
    "did", "dtype", "area_km2", "area_cells", "thickness_m", "depth_center_m",
    "dip", "heterogeneity",
)


def _geom_u(did: str, i: int, j: int, k: int, salt: str) -> float:
    """One U(0,1) hash of a geometry property at lattice node (i, j, k).

    The ``sampling._ground_u`` pattern (its own precedent line: a stream seed
    derived from the COORDINATES, never from any generation stream): the
    geometry is a fixed property of the deposit's own identity and position,
    so zero draws are consumed anywhere and a save/load replay (or a second
    process) reproduces every hash identically.
    """
    gen = generator(stream_seed(
        0, f"geo9:{did}:{int(i)}:{int(j)}:{int(k)}:{salt}"))
    return float(gen.random())


def _band(band: tuple[float, float], u: float) -> float:
    """One uniform draw inside a documented band (u is a coordinate hash)."""
    lo, hi = band
    return lo + (hi - lo) * u


def geometry_of(d: DepositModel) -> DepositGeometry:
    """The deposit's 3-D geometry, purely derived from its own facts.

    Deterministic in ``(did, dtype, area_km2, area_cells, thickness_m, dip,
    heterogeneity)``: every varying parameter is a closed-form scaling of a
    drawn fact plus the coordinate-hash jitter (``_geom_u``); NOTHING is
    drawn from a generation stream, and the deposit's own facts are never
    rewritten (the TZ section 15.5 rule carried into geometry). Computed
    lazily -- there is no construction-time attach, so ``DepositModel``
    stays byte-identical and old saves need no migration.
    """
    kind = DTYPE_GEOMETRY_KIND[d.dtype]  # loud KeyError on an unmapped type
    spec = _KIND_SPECS[kind]
    # the shape-scaling jitters (one hash each, salted by property name)
    aspect = _band(spec["aspect"], _geom_u(d.did, 0, 0, 0, "aspect"))
    dip = _band(_KIND_DIP_BANDS[(kind, d.dip)],
                _geom_u(d.did, 0, 0, 0, "dip"))
    strike = 360.0 * _geom_u(d.did, 0, 0, 0, "strike")
    tcv = _band(spec["tcv"], _geom_u(d.did, 0, 0, 0, "tcv"))
    boundary = _band(spec["boundary"], _geom_u(d.did, 0, 0, 0, "boundary"))
    # lateral extents from the DRAWN footprint area (the mass chain's area):
    # rectangles conserve L x W = A, ellipses pi L W / 4 = A -- the geometry
    # never invents rock the reserve chain did not book (Class-C: the tabular
    # and ellipsoidal idealizations of district-scale ore bodies).
    area_m2 = d.area_km2 * 1.0e6
    norm = 1.0 if spec["envelope"] == "rectangle" else 4.0 / math.pi
    length = math.sqrt(area_m2 * aspect / norm)
    width = math.sqrt(area_m2 / (aspect * norm))
    # local grade CV: the drawn heterogeneity band IS the nugget proxy
    # (GEO-3), scaled per kind; clipped to <= 1 so 1 + cv * field >= 0
    # always -- the grade is nonnegative BY CONSTRUCTION, not by convenience.
    grade_cv = min(1.0, max(0.03, d.heterogeneity * spec["cv_scale"]))
    corr = spec["range_frac"] * min(length, width)
    # vertical grade continuity: ~ the slab's own half-thickness (one
    # geological unit's grade is one value through it), floored at 5% of the
    # lateral range (a floor of zero would make grade vary vertically like
    # white noise -- physically wrong) and capped by the lateral range.
    vertical_range = min(corr, max(0.5 * d.thickness_m, 0.05 * corr))
    return DepositGeometry(
        kind=kind,
        strike_deg=strike,
        dip_deg=dip,
        length_m=length,
        width_m=width,
        thickness_mean_m=d.thickness_m,
        thickness_var=tcv,
        boundary_sharpness=boundary,
        grade_cv=grade_cv,
        grade_correlation_len_m=corr,
        vertical_range_m=vertical_range,
        envelope=spec["envelope"],
        derived_from=_GEOMETRY_DERIVED_FROM,
    )


def geometry_facts(d: DepositModel) -> dict:
    """The geometry as JSON-safe facts (a NEW truth channel -- deliberately
    NOT part of any existing facts dict; generation output is untouched).

    Rounded for curation; ``derived_from`` lists the ``DepositModel`` fact
    names the geometry was derived from (the causality trace).
    """
    g = geometry_of(d)
    return {
        "kind": g.kind,
        "strike_deg": round(g.strike_deg, 2),
        "dip_deg": round(g.dip_deg, 2),
        "length_m": round(g.length_m, 1),
        "width_m": round(g.width_m, 1),
        "thickness_mean_m": round(g.thickness_mean_m, 3),
        "thickness_var": round(g.thickness_var, 4),
        "boundary_sharpness": round(g.boundary_sharpness, 4),
        "grade_cv": round(g.grade_cv, 4),
        "grade_correlation_len_m": round(g.grade_correlation_len_m, 1),
        "vertical_range_m": round(g.vertical_range_m, 1),
        "envelope": g.envelope,
        "derived_from": list(g.derived_from),
    }


def _swell_factor(did: str, s_along_m: float, corr_m: float,
                  tcv: float) -> float:
    """Local thickness along strike (pinch-and-swell), in ``[1-tcv, 1+tcv]``.

    The factor is MIRROR-SYMMETRIC about the deposit center by construction
    (it is the mean of the raw hash field at +s and at -s, minus its mean),
    which is what makes the footprint-wide grade mean exact (see
    ``grade_at``). Zero draws: coordinate hashes at the correlation length.
    """
    if tcv <= 0.0:
        return 1.0

    def _lin(s: float) -> float:
        q = s / corr_m
        i = math.floor(q)
        fr = q - i
        u0 = _geom_u(did, i, 0, -1, "swell")
        u1 = _geom_u(did, i + 1, 0, -1, "swell")
        return u0 * (1.0 - fr) + u1 * fr

    h = 0.5 * (_lin(s_along_m) + _lin(-s_along_m)) - 0.5
    return 1.0 + 2.0 * tcv * h


def _grade_field(did: str, s_along_m: float, s_across_m: float, depth_m: float,
                 corr_m: float, vr_m: float) -> float:
    """The raw grade-texture field F in [0, 1] at one point.

    A trilinear interpolation of coordinate-hash lattice nodes at the
    geostatistical range -- grades are SPATIALLY CORRELATED, not white noise
    (Class-C geostatistics: the moving-window average of a deposit's grade
    varies smoothly at the range scale; the lattice interpolant is the
    cheapest honest field with exactly that property). Zero draws.
    """
    qa = s_along_m / corr_m
    ia = math.floor(qa)
    fa = qa - ia
    qb = s_across_m / corr_m
    ib = math.floor(qb)
    fb = qb - ib
    qc = depth_m / vr_m
    ic = math.floor(qc)
    fc = qc - ic
    out = 0.0
    for da in (0, 1):
        wa = (1.0 - fa) if da == 0 else fa
        for db in (0, 1):
            wb = (1.0 - fb) if db == 0 else fb
            for dc in (0, 1):
                wc = (1.0 - fc) if dc == 0 else fc
                out += wa * wb * wc * _geom_u(did, ia + da, ib + db,
                                              ic + dc, "grade")
    return out


def grade_at(d: DepositModel, x: float, y: float, depth_m: float,
             geometry: DepositGeometry | None = None) -> float:
    """The deposit's local target grade (wt) at a map position and depth.

    Zero outside the 3-D shape: sharp kinds cut at the wall, gradational
    kinds taper to zero at it (the ``boundary_sharpness`` fringe). Inside,
    the body's ``grade_wt`` scaled by (a) the fringe taper and (b) a
    spatially-correlated antisymmetric jitter of amplitude ``grade_cv``:

    * the jitter is ``F(p) - F(mirror(p))`` with the LATERAL point-mirror
      about the deposit center, so it is EXACTLY antisymmetric: the mean of
      ``grade_at`` over any center-symmetric sample set inside the shape
      equals ``grade_wt`` to float precision (the mass chain's grade is the
      field's mean -- TZ section 15.5's "refinement must not change the
      truth", stated as a tolerance of 1e-9 relative on the mirror-exact
      slice, and empirically < 2% relative over full uniform footprint
      sweeps where the cut edges break the exact pairing);
    * the taper is normalized by its envelope-wide area mean (closed form:
      1 - f + f^2/3 for BOTH envelopes -- the max-norm rectangle and the
      radial ellipse, f the fringe share -- since in both the norm's square
      is area-uniform and the taper is linear in the norm), so a gradational
      halo's CORE sits proportionally above grade_wt -- the halo's low-grade
      rim is paid for by the same mass budget, never invented;
    * never negative: 1 + cv * jitter >= 0 because cv <= 1 and the jitter
      is in [-1, 1] -- by construction, and clamped again for float fuzz.

    ``x``/``y`` are map-cell coordinates (floats allowed: sub-cell survey
    positions); ``depth_m`` is depth below the surface (negative -> 0.0).
    ``geometry`` may be passed precomputed (hot loops pass ``geometry_of``
    once); the function is pure either way. Zero draws from any stream.
    """
    if depth_m < 0.0 or d.grade_wt <= 0.0:
        return 0.0
    g = geometry if geometry is not None else geometry_of(d)
    cx, cy = d.center
    # the map-cell metric side: the drawn area statistics' own cell size
    # (Class-C: equirectangular cells are ~ square at district scale)
    cell_m = math.sqrt(d.area_km2 * 1.0e6 / d.area_cells)
    dx = (float(x) - cx) * cell_m
    dy = (float(y) - cy) * cell_m
    th = math.radians(g.strike_deg)
    s_along = dx * math.cos(th) + dy * math.sin(th)
    s_across = -dx * math.sin(th) + dy * math.cos(th)
    # lateral envelope norm (0 at the center, 1 at the wall)
    if g.envelope == "rectangle":
        norm = max(abs(s_along) / (0.5 * g.length_m),
                   abs(s_across) / (0.5 * g.width_m))
    else:
        norm = math.hypot(s_along / (0.5 * g.length_m),
                          s_across / (0.5 * g.width_m))
    if norm > 1.0:
        return 0.0
    # the dipping slab's mid-plane depth shifts across strike; the vertical
    # half-window is the local (pinch-and-swelled) thickness over cos(dip).
    # The up-dip limb CLAMPS at the surface (z_mid >= half-window): a real
    # dipping ore body daylights and is cut off by erosion -- the subcrop
    # rides the surface, and every column keeps its FULL thickness so the
    # drawn mass chain's volume is preserved (the shift is a shear of the
    # slab, the clamp a bend -- neither stretches it).
    dip_rad = math.radians(g.dip_deg)
    swell = _swell_factor(d.did, s_along, g.grade_correlation_len_m,
                         g.thickness_var)
    half_v = 0.5 * d.thickness_m * swell / max(math.cos(dip_rad), 1e-9)
    z_mid = d.depth_center_m + s_across * math.tan(dip_rad)
    z_mid = max(z_mid, half_v)
    if abs(depth_m - z_mid) > half_v:
        return 0.0
    # the fringe taper (fringe share f = the gradational half of the wall)
    fringe = (1.0 - g.boundary_sharpness) * 0.5
    if fringe <= 0.0 or norm <= 1.0 - fringe:
        taper = 1.0
    else:
        taper = max(0.0, (1.0 - norm) / fringe)
    # the envelope-wide AREA mean of the taper (both envelope norms have an
    # area-uniform norm-square, and the taper is linear in the norm, so the
    # closed form 1 - f + f^2/3 covers both -- the mean grade over the whole
    # envelope then equals grade_wt exactly by construction)
    mean_taper = 1.0 - fringe + fringe * fringe / 3.0
    # the antisymmetric correlated jitter (mean zero over mirror pairs)
    u = _grade_field(d.did, s_along, s_across, depth_m,
                     g.grade_correlation_len_m, g.vertical_range_m)
    u_m = _grade_field(d.did, -s_along, -s_across, depth_m,
                       g.grade_correlation_len_m, g.vertical_range_m)
    jitter = u - u_m  # in [-1, 1]
    return max(0.0, d.grade_wt * (taper / mean_taper)
               * (1.0 + g.grade_cv * jitter))


__all__ = [
    "DEPOSIT_TYPES",
    "DTYPE_GEOMETRY_KIND",
    "PHASE_TARGETS",
    "RECOVERY_ROUTES",
    "DepositGeometry",
    "DepositModel",
    "DepositType",
    "SubsurfaceLayer",
    "TypedDepositMap",
    "deposit_invariants",
    "generate_typed_deposits",
    "geometry_facts",
    "geometry_of",
    "grade_at",
    "local_detail",
    "subsurface_column",
]
