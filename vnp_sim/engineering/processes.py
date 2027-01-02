"""MFG-2 section 6 (TZ-MANUFACTURING-SYSTEM.md, night 75 wave 2): the
formalized TECHNOLOGICAL-OPERATION registry + the route graph + the
AI-facing feasibility checker -- slice 1 (the honest map of the process
space the codebase actually runs today; the runtime route-consumption
wiring is the later slices).

THE HONEST STATUS CONVENTION (the GEO-C1-MAP precedent, four statuses):
  works        -- the class runs end to end in the live chain today;
  works-gated  -- runs under an owner gate / a registered honest limit
                  (flotation collectorless-only, leaching's acid circuit);
  library      -- the library exists, the runtime verb is partial;
  absent       -- NOT modeled; the graph carries the node so an agent
                  (and the owner) SEES the absence and stops there (TZ
                  6.1: "остановка при отсутствии необходимого
                  оборудования" -- absence is a fact, not a gap to
                  paper over).

Every numeric fact is GROUNDED in this codebase's own constants (the
module constant cited in the basis -- no new invented numbers in this
slice; the registry is the formalized view of physics the sim already
runs). The energies are per-kg bands: the class's min..max across its
material rows (the per-material truth stays the owner of any runtime
draw -- the registry never substitutes for it).
"""

from __future__ import annotations

from dataclasses import dataclass

from vnp_sim.engineering.production import (
    FAB_E_J_PER_KG,
    RECYCLE_PREP_J_PER_KG,
    REFINE_J_PER_KG,
    SMELT_E_J_PER_KG,
)


@dataclass(frozen=True)
class ProcessSpec:
    """One formalized technological operation (TZ section 6)."""

    op: str
    klass: int  # the TZ 6-class number 1..23
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    byproducts: tuple[str, ...]
    energy_j_per_kg: tuple[float, float, str]  # (lo, hi, grounding)
    equipment: str
    status: str  # works | works-gated | library | absent
    basis: str
    note: str = ""


def _smelt_band() -> tuple[float, float, str]:
    lo = min(SMELT_E_J_PER_KG.values())
    hi = max(SMELT_E_J_PER_KG.values())
    return (lo, hi,
        "production.SMELT_E_J_PER_KG per-material table (Steel 9 .. Al/Si/Ti 50-60 MJ/kg)")


_SMELT = _smelt_band()

REGISTRY: dict[str, ProcessSpec] = {
    s.op: s
    for s in (
        ProcessSpec(
            "comminute", 1, ("typed-ore",), ("feedstock",), ("tailings",),
            (REFINE_J_PER_KG, REFINE_J_PER_KG,
                "production.REFINE_J_PER_KG (the class-B conservative comminution+melt prep band "
                "rides the refine verb)"),
            "rover scoop / the landed plant's mill", "library",
            "beneficiation.BOND_WORK_INDEX_KWH_PER_T per carrier (Bond's law, kWh/t table) + the "
            "liberation model grind sizes",
            "crushing/grinding/milling -- the physics rides INSIDE the refine/beneficiate "
            "campaigns (no standalone verb)",
        ),
        ProcessSpec(
            "classify", 2, ("typed-ore",), ("feedstock",), (),
            (REFINE_J_PER_KG, REFINE_J_PER_KG,
                "production.REFINE_J_PER_KG rides the refine pass (the size classes ride the "
                "liberation model)"),
            "the plant's screen deck", "library",
            "beneficiation.py LIBERATION grain-size bands (the Class-C table)",
            "screening/size classification -- the applicability table's grain-size axis, inside "
            "the campaigns",
        ),
        ProcessSpec(
            "magnetic", 3, ("typed-ore",), ("concentrate",), ("tailings-heap",),
            (0.0, 0.0,
                "magnetic separation rides the beneficiate campaign's power window; no per-kg "
                "constant of its own -- the honest zero-band (energy accounted at the campaign "
                "level)"),
            "the plant's separator", "library",
            "beneficiation.py APPLICABILITY (magnetite-bearing carriers; the method's own recovery "
            "table)",
            "the magnetic route INSIDE the beneficiate campaign (no standalone verb)",
        ),
        ProcessSpec(
            "gravity", 4, ("typed-ore",), ("concentrate",), ("tailings-heap",),
            (0.0, 0.0, "the campaign-level accounting (the honest zero-band note)"),
            "the plant's separator", "library",
            "beneficiation.py APPLICABILITY (dense carriers)",
            "the gravity route INSIDE the beneficiate campaign",
        ),
        ProcessSpec(
            "electrostatic", 5, ("typed-ore",), ("concentrate",), ("tailings-heap",),
            (0.0, 0.0, "the campaign-level accounting (the honest zero-band note)"),
            "the plant's DRY separator (dry-only: the honest limit, pinned)", "library",
            "beneficiation.py APPLICABILITY (dry carriers)",
            "the dry electrostatic route INSIDE the beneficiate campaign",
        ),
        ProcessSpec(
            "flotation", 6, ("typed-ore",), ("concentrate",), ("tailings-heap",),
            (0.0, 0.0, "the campaign-level accounting (the honest zero-band note)"),
            "the plant's float cells", "library",
            "beneficiation.py: collectorless-ONLY (no reagent circuit for collectors -- the GEO-C4 "
            "registered limit; the collector synthesis needs three absent circuits)",
            "the flotation route INSIDE the beneficiate campaign, in its registered honest limit",
        ),
        ProcessSpec(
            "leach", 7, ("concentrate",), ("leach-liquor",), ("tailings-heap",),
            (REFINE_J_PER_KG, REFINE_J_PER_KG,
                "reagents.LEACH_ENERGY_J_PER_KG_PRODUCT = REFINE_J_PER_KG (the Class-B "
                "conservative band)"),
            "the acid circuit's tanks", "works-gated",
            "engineering/reagents.py: the Class-B sulfuric acid circuit (4FeS2+11O2 ->"
            "2Fe2O3+8SO2; heap-leach-anchored recovery band, the Fe3+ demand, the 1e-9 mass "
            "identities)",
            "the acid leaching of sulfide-bearing concentrates",
        ),
        ProcessSpec(
            "solution-purify", 8, ("leach-liquor",), ("leach-liquor",), (),
            (0.0, 0.0, "reagents.py -- the circuit's own accounting carries the energy"),
            "the acid circuit's column", "library",
            "reagents.py solution stages (partial: the runtime verb coverage is the circuit's own"
            "-- registered)",
            "solution purification inside the acid circuit",
        ),
        ProcessSpec(
            "precipitate", 9, ("leach-liquor",), ("concentrate",), (),
            (0.0, 0.0, "reagents.py -- the circuit's own accounting carries the energy"),
            "the acid circuit's precipitation stage", "library",
            "reagents.py precipitation stages (partial, registered)",
            "precipitation inside the acid circuit",
        ),
        ProcessSpec(
            "smelt", 10, ("feedstock",), ("material",), ("tailings", "slag"),
            _SMELT,
            "the landed plant (p-smelter wear ledger; the power-paced window)", "works",
            "production.SMELT_E_J_PER_KG + smelt_pass (one selective extraction per pass; the "
            "typed book is the cap, GEO-6)",
            "reductive smelting: feedstock -> ONE target material per pass",
        ),
        ProcessSpec(
            "electrolyze-water", 11, ("water",), ("propellant",), ("o2-byproduct",),
            (216.0e6, 216.0e6,
                "production.PROP_SYNTH_J_PER_KG = 60 kWh/kg (the V-13 anchored water electrolysis"
                "+ cryogenic liquefaction)"),
            "the ISRU plant's electrolysis train", "works",
            "production.py synth_plan (the single source of the conversion energy -- every path "
            "pays THIS number)",
            "water electrolysis to propellant; metal electrolysis (Hall, electrowinning) is ABSENT"
            "-- no verb exists",
        ),
        ProcessSpec(
            "electrolyze-metal", 11, ("leach-liquor",), ("material",), (),
            (0.0, 0.0, "no constant exists -- the process is absent", ),
            "electrowinning cells", "absent",
            "NO module implements metal electrowinning; the acid circuit stops at the liquor (the "
            "honest boundary)",
            "metal electrolysis: the registered ABSENCE (the graph's honest stop)",
        ),
        ProcessSpec(
            "cast", 12, ("material",), ("spare-part",), ("scrap",),
            (FAB_E_J_PER_KG, FAB_E_J_PER_KG,
                "production.FAB_E_J_PER_KG (the print/cast/machine line's one band)"),
            "the plant's fabricator bay", "library",
            "fabricate_part (the fab line covers casting/printing/machining as ONE band today --"
            "the class split is the later MFG-2 slices)",
            "casting: rides the fabricate verb's band",
        ),
        ProcessSpec(
            "powder-metallurgy", 13, ("material",), ("spare-part",), (),
            (0.0, 0.0, "no constant -- the process is absent"),
            "the fabricator bay", "absent",
            "no powder route exists; the metals come out of the smelt as bulk ingots",
            "powder metallurgy: absent",
        ),
        ProcessSpec(
            "sinter", 14, ("regolith",), ("material",), (),
            (0.0, 0.0,
                "no constant -- the process is absent (the sim-product material "
                "exists, the verb does not)"),
            "the sinter kiln", "absent",
            "Regolith-sinter exists as a CATALOG material (sim-product-C) but NO production verb "
            "makes it -- the honest absence",
            "sintering: the material's registered provenance is the sim's own product, not a "
            "runtime route",
        ),
        ProcessSpec(
            "roll", 15, ("material",), ("blank",), (),
            (0.0, 0.0, "no constant -- the process is absent"),
            "a rolling mill", "absent",
            "no rolling verb (MFG-4's blank/stock shapes are the later stage)",
            "rolling: absent",
        ),
        ProcessSpec(
            "extrude", 16, ("material",), ("blank",), (),
            (0.0, 0.0, "no constant -- the process is absent"),
            "an extrusion press", "absent",
            "no extrusion verb",
            "extrusion: absent",
        ),
        ProcessSpec(
            "machine", 17, ("material",), ("spare-part",), ("scrap",),
            (FAB_E_J_PER_KG, FAB_E_J_PER_KG,
                "production.FAB_E_J_PER_KG (the machining/print band)"),
            "the fabricator bay", "works",
            "fabricate_part (the waste factor by plant_wear; the atomic take; the fabricated-good "
            "books)",
            "machining: the fabricate verb",
        ),
        ProcessSpec(
            "weld", 18, ("spare-part",), ("assembly",), (),
            (0.0, 0.0, "assembly.py -- no welding verb: assembly is the CHECK not the process"),
            "the assembly stand", "absent",
            "engineering/assembly.py checks designs; the physical joining process is not modeled",
            "welding/brazing: absent (assembly checks exist, the joining physics does not)",
        ),
        ProcessSpec(
            "additive", 19, ("material",), ("spare-part",), (),
            (360.0e6, 360.0e6,
                "production.py V-14: the wafer line 92-137 kWh/kg -- the most demanding "
                "industrial pass aboard; the use-point is the honest registered mid-band anchor"
                "(100 kWh/kg = 360 MJ/kg)"),
            "the fabricator bay + the PROVEN wafer line", "works-gated",
            "fabricate_part('electronics') -- the discoverable process (electronics_proven: the "
            "fleet ledger >= PROC_CHAIN_MIN fabrications)",
            "additive manufacturing; the electronics wafer line is the gated flagship",
        ),
        ProcessSpec(
            "heat-treat", 20, ("spare-part",), ("spare-part",), (),
            (0.0, 0.0, "no constant -- the process is absent"),
            "the furnace (a heat-treatment schedule)", "absent",
            "no temper/anneal/age verb exists -- the T6/annealed states ride the catalog's "
            "declared conditions",
            "heat treatment: absent (the material conditions are catalog facts, not runtime "
            "processes)",
        ),
        ProcessSpec(
            "coat", 21, ("spare-part",), ("spare-part",), (),
            (0.0, 0.0, "no constant -- the process is absent"),
            "the coating cell", "absent",
            "no coating verb",
            "coating: absent",
        ),
        ProcessSpec(
            "surface-treat", 22, ("spare-part",), ("spare-part",), (),
            (0.0, 0.0, "no constant -- the process is absent"),
            "the finishing cell", "absent",
            "no chemical/electrochemical surface verb",
            "chemical/electrochemical surface processing: absent",
        ),
        ProcessSpec(
            "inspect", 23, ("spare-part",), ("spare-part", "verdict",), (),
            (0.0, 0.0,
                "quality.py + sampling.py -- the QC bench and the lab flow carry "
                "the energy"),
            "the quality bench + the lab (XRF/XRD/TGA/MOISTURE/DENSITY)", "works",
            "engineering/quality.py (the wear-driven QC verdicts) + world/sampling.py "
            "AnalyzeSample (the method's own information content)",
            "cleaning/inspection: the QC bench + the sample laboratory",
        ),
        # --- the chain's own ops (the TZ graph's nodes beyond the 23 classes) --
        ProcessSpec(
            "refine", 1, ("ore",), ("feedstock",), ("slag",),
            (REFINE_J_PER_KG, REFINE_J_PER_KG,
                "production.REFINE_J_PER_KG = 2.5 MJ/kg (class-B conservative)"),
            "the landed plant", "works",
            "economy.refine_ore (the crust's own yield; the GEO-6 books ride)",
            "the refine verb: hold ore -> refined feedstock",
        ),
        ProcessSpec(
            "beneficiate", 6, ("ore",), ("concentrate",), ("tailings-heap", "dried-vapor",
                "water-draw"),
            (0.0, 0.0,
                "the campaign's own power window (the per-method energy rides beneficiation_plan)"),
            "the landed plant + the free depot water fund", "works-gated",
            "economy.beneficiate_ore (TZ 62.4: the physical-separation circuit, never a universal "
            "recovery coefficient)",
            "the beneficiation campaign (magnetic/gravity/electrostatic/flotation routes)",
        ),
        ProcessSpec(
            "reprocess-tailings", 6, ("tailings-pond",), ("feedstock",), ("tailings-heap",),
            (2.0 * REFINE_J_PER_KG, 2.0 * REFINE_J_PER_KG,
                "tailings.py: the x2.0 regrind multiplier over the primary band (2 x 2.5 MJ/kg)"),
            "the plant's regrind line", "works-gated",
            "engineering/tailings.py reprocess_plan (the second pass's shares strictly below "
            "primary; the heap never zero)",
            "the rework/return edge of the graph (TZ 6.1: возврат на повторную обработку)",
        ),
        ProcessSpec(
            "remelt", 10, ("alloy-scrap",), ("material",), ("dross",),
            (RECYCLE_PREP_J_PER_KG, RECYCLE_PREP_J_PER_KG,
                "production.RECYCLE_PREP_J_PER_KG (0.6 MJ/kg, the order below the ore path); the "
                "3% dross loss rides the ledger"),
            "the landed plant", "works-gated",
            "economy.recycle_scrap material= (the per-alloy remelt, no crustal dilution -- V-6 "
            "closed)",
            "the recycle/rework edge: alloy scrap -> material",
        ),
        ProcessSpec(
            "recycle-scrap", 10, ("scrap",), ("feedstock",), ("loss",),
            (RECYCLE_PREP_J_PER_KG, RECYCLE_PREP_J_PER_KG,
                "production.RECYCLE_PREP_J_PER_KG + the 3% loss"),
            "the landed plant", "works-gated",
            "economy.recycle_scrap (structural scrap -> feedstock at REFINED_PURITY)",
            "the untyped scrap edge",
        ),
        ProcessSpec(
            "fabricate", 17, ("material", "spares-electronics"), ("spare-part",), ("waste",),
            (FAB_E_J_PER_KG, 360.0e6,
                "production.FAB_E_J_PER_KG 1.5 MJ/kg mechanical; the wafer line's V-14 360 MJ/kg "
                "anchor for the electronics class"),
            "the fabricator bay (RIGS_MAX parallel lines)", "works-gated",
            "economy.fabricate_part (FAB_SPECS; the atomic take; the proven gates:"
            "electronics/wafer, rigs cap)",
            "the fabrication verb (the mix by FAB_SPECS, the waste by plant_wear)",
        ),
    )
}

#: Status honesty note: the method rows that live INSIDE another verb's
#: campaign (magnetic/gravity/electrostatic/flotation inside beneficiate;
#: comminute/classify inside refine/beneficiate) are LIBRARY rows -- the
#: physics is real, the standalone verb is not; the graph carries only
#: verbs. The leach has its own edge (the acid circuit's runtime seam)
#: and stays works-gated.

#: The static route graph (TZ 6.1): the material-kind DAG with the
#: alternatives, the rework edges and the honest stops. Each edge:
#: (from-kind, op, to-kind). Deterministic; no RNG (the no_random
#: contract holds by construction -- a pure table).
ROUTE_EDGES: tuple[tuple[str, str, str], ...] = (
    ("ore", "refine", "feedstock"),
    ("ore", "beneficiate", "concentrate"),
    ("concentrate", "smelt", "material"),  # the concentrate rides the smelt cap
    ("feedstock", "smelt", "material"),
    ("tailings-pond", "reprocess-tailings", "feedstock"),  # rework
    ("alloy-scrap", "remelt", "material"),  # rework
    ("scrap", "recycle-scrap", "feedstock"),  # rework
    ("material", "fabricate", "spare-part"),
    ("spare-part", "inspect", "spare-part"),
    ("material", "machine", "spare-part"),
    ("material", "cast", "spare-part"),
    ("material", "additive", "spare-part"),
    ("concentrate", "leach", "leach-liquor"),
    ("leach-liquor", "electrolyze-metal", "material"),  # the ABSENT edge (the honest stop)
    ("leach-liquor", "solution-purify", "leach-liquor"),
    ("leach-liquor", "precipitate", "concentrate"),
    ("water", "electrolyze-water", "propellant"),
)

_ABSENT_STATUSES = ("absent",)


def build_route_graph() -> dict[str, list[tuple[str, str]]]:
    """The adjacency view of ROUTE_EDGES: kind -> [(op, to-kind), ...].

    Pure derived data (no state, no RNG) -- the AI-facing map of the
    legal routes. Alternatives appear as parallel edges out of a kind
    (refine vs beneficiate; machine vs cast vs additive...).
    """
    out: dict[str, list[tuple[str, str]]] = {}
    for src, op, dst in ROUTE_EDGES:
        out.setdefault(src, []).append((op, dst))
    for src in out:
        out[src].sort()
    return out


def route_feasible(
    route: tuple[str, ...],
    *,
    prod_chain: bool,
    books_active: bool,
    proven: dict[str, int] | None = None,
    proc_chain_min: int = 8,
) -> tuple[bool, list[str]]:
    """The AI-facing technological validity checker (TZ 6.1: "ИИ должен
    выбирать только технологически допустимые маршруты").

    A route (a sequence of op ids) is technologically valid iff:
      1. every op exists in the registry (unknown -> refusal);
      2. every op's status is runnable today (absent -> the honest
         'process_absent' refusal with the class named -- the graph's
         own stop);
      3. consecutive ops CONNECT through the graph (the previous op's
         destination kind must offer an edge whose op is the next one --
         a disconnected jump is 'route_disconnected');
      4. the op's own gate predicate holds in the given context (the
         owner gate for the gated ops, the proven-process ledger for the
         discoverable ones).

    Returns (ok, reasons) -- the reasons list is empty iff ok. NEVER an
    exception: refusals are facts the agent reads (the _fail idiom).
    """
    reasons: list[str] = []
    proven = proven or {}
    adjacency = build_route_graph()
    reachable_kinds: set[str] = set()  # the kinds the route's prefix can hold
    prev_dst: str | None = None
    for i, op in enumerate(route):
        spec = REGISTRY.get(op)
        if spec is None:
            reasons.append(f"{i}:{op}:unknown_op")
            continue
        if spec.status in _ABSENT_STATUSES:
            reasons.append(f"{i}:{op}:process_absent")
        if prev_dst is not None:
            edges = adjacency.get(prev_dst, [])
            if not any(e_op == op for e_op, _dst in edges):
                reasons.append(f"{i}:{op}:route_disconnected_from_{prev_dst}")
        else:
            # the first op only needs SOME source kind in the graph
            if not any(e_op == op for src in adjacency for e_op, _ in adjacency[src]):
                reasons.append(f"{i}:{op}:no_source_edge")
        # the gate predicates
        if op in ("beneficiate", "flotation", "leach", "reprocess-tailings",
                  "remelt", "recycle-scrap"):
            if not (prod_chain and books_active):
                reasons.append(f"{i}:{op}:gate_closed")
        if op in ("smelt", "refine", "fabricate", "machine", "cast",
                  "electrolyze-water"):
            if not prod_chain:
                reasons.append(f"{i}:{op}:gate_closed")
        if op in ("additive",):
            # the discoverable wafer line: the fleet's proven ledger
            if proven.get("fabricate", 0) < proc_chain_min:
                reasons.append(f"{i}:{op}:process_not_proven")
        if op in ("remelt", "recycle-scrap"):
            for need in ("refine", "smelt", "fabricate"):
                if proven.get(need, 0) < proc_chain_min:
                    reasons.append(f"{i}:{op}:process_not_proven_{need}")
        # advance the position: the op's declared destination kinds
        outs = [dst for src in adjacency for e_op, dst in adjacency[src] if e_op == op]
        if outs:
            reachable_kinds.update(outs)
            prev_dst = outs[0] if len(outs) == 1 else None
            if len(outs) > 1:
                prev_dst = None  # a branching op: the next op must pick a kind
    return (not reasons), reasons


__all__ = [
    "REGISTRY",
    "ROUTE_EDGES",
    "ProcessSpec",
    "build_route_graph",
    "route_feasible",
]
