"""GEO-9 slice 1: the stratigraphic (layer-stack) subsurface model.

Spec reference: docs/TZ-PLANETARY-GEOLOGY.md PART XX, section 59 (GEO-9),
sub-section 59.1 "lithological structure" -- the model must distinguish the
surface regolith, sedimentary fills, volcanic covers, intrusives, country
rock, metamorphic complexes, the crust, and ice/volatile horizons where they
apply, as an ordered stack of layers with physically meaningful properties
(depth, thickness, density, mineralogy, porosity, strength, thermal
conductivity, volatile content). Section 59.1's honesty clause is binding:
properties that are not honestly known are ``None`` -- missing values are
NEVER silently replaced with convenient constants.

What this slice is
------------------
``build_subsurface`` refines the ALREADY-causal geology stack (GEO-2
``history`` + ``provinces``, read-only here) into one ``SubsurfaceColumn``
per province: a top-down stack of ``StratigraphicLayer`` records whose
existence, thickness, lithology and physical properties follow from the
body's realized history (episodes), the province's kind, the measured
crust chemistry and the GEO-1 catalog. The bounded depth interval is the
one ``ore_deposits.subsurface_column`` already states (TZ 15.4's bounded
discretization -- one truth, never contradicted): every column closes at
exactly the deposit column's bottom, so every typed deposit depth sits
inside its province's stratigraphic column.

Causality (the layer gates, all documented inline)
--------------------------------------------------
volcanic-plains/province/regolith-mantle provinces get a VOLCANIC cover
scaled to the volcanism episode; basin kinds get SEDIMENTARY fill only when
the water history really ran (never fabricated on a dry body); orogenic /
stable-shield kinds get a METAMORPHIC basement only where the plate regime
produced one; icy bodies get an ICE shell scaled by temperature and the
measured H2O share; cold-trap provinces get an ICE cap when a deposition
window existed; ancient airless saturated bodies grow a km-scale
megaregolith; every rocky column closes on the primary crust, every icy
column on the hydrated silicate mantle (the Dawn-era Ceres interpretation).

Stream discipline
-----------------
The seeded bands draw from the module's OWN stream, derived exactly the
GEO-2/GEO-3 way (``weather.py:143`` precedent)::

    generator(stream_seed(episode_seed, f"geo:{planet_id}:subsurface"))

The generator is created INSIDE ``build_subsurface`` and never stored: no
registry of any surface is received, held or consumed, so every
surface stream stays byte-identical (the legacy-anchor rule). Same
(planet, history, provinces, episode seed) -> bit-identical model; no wall
clock, no dict-iteration dependence (sets are sorted on output), no caches.

Honesty classes
---------------
Every band and constant below carries an inline marker:

* Class A -- measured (real-body samples / exact physical constants);
* Class B -- literature approximation (sample statistics, debated bands);
* Class C -- heuristic band (endpoints anchored, no closed-form law; the
  model says so instead of inventing a scaling).

Where no honest value exists at all (unconfined strength of granular
units, layer volatiles on a body without measured chemistry) the field is
``None`` and the docstring says why.

Pure library: nothing here is imported by the runtime yet -- the
``world/state.py`` wiring is a separate later batch with its own protocol
bump, exactly like the GEO-3 overlay was wired.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.world import geochem, mineralogy
from vnp_sim.world.geology import (
    GeologicalHistory,
    PlanetFacts,
    ProvinceMap,
    ProvinceModel,
)
from vnp_sim.world.ore_deposits import DEPOSIT_TYPES, subsurface_column

# ---------------------------------------------------------------------------
# Section 1. Vocabulary: fidelity classes, layer kinds, uncertainty records
# ---------------------------------------------------------------------------

#: Class A -- measured (real-body samples / exact physical constants).
CLASS_A = "A"
#: Class B -- literature approximation (sample/lab statistics, debated bands).
CLASS_B = "B"
#: Class C -- heuristic band: endpoints anchored, no closed-form law stated.
CLASS_C = "C"

#: The closed layer-kind vocabulary (TZ 59.1's list, this model's naming):
#: regolith -- fine unconsolidated gardening/soil zone at the surface;
#: megaregolith -- the km-scale brecciated/fractured basement of ancient
#:   airless bodies (the lunar-highlands concept);
#: volcanic -- extrusive flow stacks (covers);
#: intrusive -- the plutonic plumbing beneath volcanic covers;
#: sedimentary -- water-worked basin fills;
#: metamorphic -- orogenic/cratonic basement;
#: ice -- free-water horizons (cold-trap caps, icy-body shells);
#: hydrated -- hydrated-silicate units (alteration haloes, icy mantles);
#: crust -- the closing primary/lower crust of rocky columns.
LAYER_KINDS: tuple[str, ...] = (
    "regolith",
    "megaregolith",
    "volcanic",
    "intrusive",
    "sedimentary",
    "metamorphic",
    "ice",
    "hydrated",
    "crust",
)
_LAYER_KIND_SET = frozenset(LAYER_KINDS)


@dataclass(frozen=True)
class LayerUncertainty:
    """The per-layer honesty marker (the repo's Class-A/B/C convention).

    ``class_letter`` is one of ``CLASS_A``/``CLASS_B``/``CLASS_C`` above and
    states the DOMINANT class of the layer's thickness/property bands;
    ``plus_minus_pct`` is the honest 1-sigma-style estimate band of the
    thickness (a Class-B literature spread where one exists, a wider
    heuristic band where it does not).
    """

    class_letter: str
    plus_minus_pct: float


#: Per-kind uncertainty records (the thickness bands' honesty statement).
#: regolith: the gardening law is heuristic (age x impact factors) -- C, 70%.
#: megaregolith: km-scale highlands breccia, lunar anchor only -- B, 80%.
#: volcanic: flow stacks are mapped on the Moon/Venus, thickness debated -- B, 50%.
#: sedimentary: basin fills measured on Earth, unknown on other bodies -- B, 70%.
#: hydrated: alteration haloes / icy mantles, no off-Earth measurement -- C, 80%.
#: intrusive: pluton geometry is inferred, never mapped at depth -- C, 85%.
#: metamorphic: basement sections measured in shields -- B, 60%.
#: crust: crustal thickness from gravity/seismology, Earth+Moon only -- B, 50%.
_UNCERTAINTY: dict[str, LayerUncertainty] = {
    "regolith": LayerUncertainty(CLASS_C, 70.0),
    "megaregolith": LayerUncertainty(CLASS_B, 80.0),
    "volcanic": LayerUncertainty(CLASS_B, 50.0),
    "sedimentary": LayerUncertainty(CLASS_B, 70.0),
    "hydrated": LayerUncertainty(CLASS_C, 80.0),
    "intrusive": LayerUncertainty(CLASS_C, 85.0),
    "metamorphic": LayerUncertainty(CLASS_B, 60.0),
    "crust": LayerUncertainty(CLASS_B, 50.0),
}
#: The cold-trap cap: radar-bounded polar layered deposits (Mars) -- B, 60%.
_ICE_CAP_UNC = LayerUncertainty(CLASS_B, 60.0)
#: The icy-body shell: NO direct shell measurement exists anywhere -- C, 90%.
_ICE_SHELL_UNC = LayerUncertainty(CLASS_C, 90.0)


# ---------------------------------------------------------------------------
# Section 2. Physical anchor bands (every entry cites its class)
# ---------------------------------------------------------------------------

#: Unconfined compressive-strength bands (MPa). ``None`` = honestly unknown:
#: granular and brecciated units have no sample-backed unconfined value
#: anywhere off Earth, and the TZ forbids inventing one.
_STRENGTH_MPA: dict[str, tuple[float, float] | None] = {
    # Apollo mare basalts 93-380 MPa, terrestrial basalt 100-350 -- Class-B.
    "volcanic": (100.0, 300.0),
    # gabbro/diorite/peridotite sample statistics -- Class-B.
    "intrusive": (100.0, 250.0),
    # sandstone 20-170, evaporite salts 5-25, carbonates 10-250: the wide
    # Class-B sedimentary spread; the seed picks inside it.
    "sedimentary": (5.0, 170.0),
    # gneiss/schist/quartzite sample ranges 50-250 -- Class-B.
    "metamorphic": (50.0, 250.0),
    # polycrystalline ice at polar temperatures, 1-12 MPa (lab statistics,
    # Schulson 2001) -- Class-B.
    "ice": (1.0, 12.0),
    # clay/hydrated-silicate-bearing rock is weakened; no off-Earth sample
    # of a hydrated mantle exists -- honest Class-C band.
    "hydrated": (5.0, 100.0),
    # competent-sample statistics extrapolated downward; deep confinement is
    # not modeled -- Class-C at depth.
    "crust": (100.0, 300.0),
    # granular: a soil, not a rock -- no unconfined strength to state.
    "regolith": None,
    # brecciated/fractured basement: no sample-backed value -- honest None.
    "megaregolith": None,
}

#: Thermal-conductivity bands (W/m/K).
_CONDUCTIVITY_W_MK: dict[str, tuple[float, float] | None] = {
    # Apollo 15/17 heat-flow experiments: the fine gardening zone is a
    # thermal blanket, ~1e-2 W/mK at the surface (Langsetth et al. 1976) --
    # Class-A measurement, the famous regolith insulator.
    "regolith": (0.01, 0.10),
    # fractured rock between the blanket and competent crust -- Class-C
    # interpolation (no direct measurement).
    "megaregolith": (0.10, 1.00),
    # basalt 1.7-2.5 -- Class-B.
    "volcanic": (1.5, 2.5),
    # gabbroic intrusives 2.0-2.5 -- Class-B.
    "intrusive": (1.8, 2.8),
    # the sandstone/shale/evaporite spread -- Class-B.
    "sedimentary": (1.0, 4.5),
    # gneissic basement 2.5-4 -- Class-B.
    "metamorphic": (2.0, 4.5),
    # pure water ice Ih: 2.2 W/mK near melting, rising toward ~3 at 100 K --
    # Class-A physical property.
    "ice": (2.2, 3.0),
    # serpentinite 2.0-2.6 in the hydrated mixture -- Class-C band.
    "hydrated": (1.5, 3.0),
    # mafic lower crust 2-3.5 (ultramafic higher) -- Class-B/C.
    "crust": (2.0, 4.0),
}

#: Pure water ice Ih density at the catalog's own anchor (Class-A: the
#: ``mineralogy.water_ice`` phase carries exactly this value).
_ICE_DENSITY_KG_M3 = 917.0

#: The Ceres crust H2O share (Dawn, Class-A: geochem.CERES_CHEMISTRY 27 wt%)
#: -- the normalization of the ice-shell thickness heuristic.
_CERES_WATER_SHARE = 0.27

#: The allowance on top of the MEASURED crust water share when a rock
#: layer's catalog-derived water exceeds it (Class-C: XRF tables omit LOI;
#: pore/cement water sits below their resolution). 5 wt% of the rock mass.
_VOLATILE_ALLOWANCE = 0.05

#: Minimum closing-layer thickness (m). The primary crust keeps >= 5 km
#: (measured crusts are tens of km: GRAIL lunar 34-43 km Class-B, Earth
#: seismics 30-50 km Class-A -- the floor is the conservative low edge);
#: the hydrated silicate interior keeps >= 2 km (a body that is not all
#: shell: the Dawn brine-reservoir interpretation requires km of rock).
_CLOSING_FLOOR_M: dict[str, float] = {"crust": 5000.0, "hydrated": 2000.0}


# ---------------------------------------------------------------------------
# Section 3. Lithology: admissible catalog rocks per kind, nominal fallbacks
# ---------------------------------------------------------------------------
# A layer's rock mix is the province ensemble FILTERED to the kind's
# admissible rocks (the GEO-2 tie), renormalized; where the ensemble carries
# none, the kind's documented NOMINAL mix is used (the lithologic meaning of
# the unit -- catalog rocks with Class-B modal points, never invented
# composition). Rock ids are GEO-1/3 catalog ids (mineralogy.ROCKS).

_ADMISSIBLE: dict[str, frozenset[str]] = {
    "regolith": frozenset({
        "regolith", "regolith_breccia", "breccia", "dust_deposit",
        "mixed_loose",
    }),
    "megaregolith": frozenset({"regolith_breccia", "breccia"}),
    "volcanic": frozenset({"basalt", "volcanic_glass", "gabbro", "pyroxenite"}),
    "intrusive": frozenset({"gabbro", "diorite", "peridotite", "pyroxenite"}),
    "sedimentary": frozenset({
        "sandstone", "argillite", "limestone", "dolostone", "evaporite",
        "sulfate_bed", "smectite_claystone",
    }),
    "metamorphic": frozenset({
        "gneiss", "schist", "quartzite", "marble", "chlorite_schist",
    }),
    "hydrated": frozenset({
        "serpentinite", "smectite_claystone", "argillic_cap",
        "chlorite_schist", "dolostone", "argillite",
    }),
}

#: Nominal fallback mixes (share-weighted, documented Class-B points).
_NOMINAL_LITHOLOGY: dict[str, tuple[tuple[str, float], ...]] = {
    # the mature polymict gardening zone (lunar/mercurian analog)
    "regolith": (("regolith", 0.55), ("regolith_breccia", 0.25),
                 ("breccia", 0.20)),
    # brecciated basement grading to country rock (compact with depth)
    "megaregolith": (("regolith_breccia", 0.45), ("breccia", 0.45),
                     ("regolith", 0.10)),
    # a basalt flow stack with its glassy flow tops and minor cumulates
    "volcanic": (("basalt", 0.62), ("volcanic_glass", 0.18),
                 ("gabbro", 0.12), ("pyroxenite", 0.08)),
    # the plumbing: sheeted gabbros, dioritic margins, ultramafic cumulates
    "intrusive": (("gabbro", 0.45), ("diorite", 0.25),
                  ("peridotite", 0.20), ("pyroxenite", 0.10)),
    # a mixed clastic/carbonate/evaporite basin fill
    "sedimentary": (("sandstone", 0.30), ("argillite", 0.25),
                    ("limestone", 0.20), ("dolostone", 0.25)),
    # the altered halo: hydrated silicates over the heat engine
    "hydrated": (("serpentinite", 0.40), ("smectite_claystone", 0.30),
                 ("argillic_cap", 0.30)),
}

#: The closing primary-crust lithology per oxide-ratio class of the body
#: (body-level causal fact -- provinces vary in the COVER, not in the plate;
#: nominal Class-B modal points). Compositions "icy"/"hydrated" never reach
#: this table: those bodies close on the hydrated mantle below.
_PRIMARY_CRUST_LITHOLOGY: dict[str, tuple[tuple[str, float], ...]] = {
    # the solar-system default mafic crust (Mercury/Mars/Venus analogs)
    "mafic": (("basalt", 0.45), ("gabbro", 0.40), ("pyroxenite", 0.15)),
    # primitive mantle residues (bulk chemistry ultramafic)
    "ultramafic": (("peridotite", 0.45), ("pyroxenite", 0.30),
                   ("gabbro", 0.25)),
    # evolved felsic columns
    "felsic": (("granite", 0.50), ("diorite", 0.30), ("gabbro", 0.20)),
    # lunar-style plagioclase floatation highlands
    "anorthositic": (("anorthosite", 0.70), ("gabbro", 0.30)),
    # Earth's dual crust: continental felsic + oceanic mafic (Class-A/XRF)
    "mixed": (("granite", 0.40), ("gabbro", 0.35), ("basalt", 0.25)),
    # no measured class: the honest solar-system-default mafic band, stated
    "unknown": (("basalt", 0.45), ("gabbro", 0.40), ("pyroxenite", 0.15)),
}

#: The closing hydrated silicate mantle of icy columns (the Dawn-era Ceres
#: interpretation: Mg-phyllosilicates + carbonates + salts, Class-B).
_HYDRATED_MANTLE_LITHOLOGY: tuple[tuple[str, float], ...] = (
    ("serpentinite", 0.40), ("smectite_claystone", 0.30),
    ("dolostone", 0.15), ("chlorite_schist", 0.15),
)

#: Closing-layer names per crust mode (the GEO-2 crust vocabulary).
_CRUST_NAMES: dict[str, str] = {
    "primitive": "primordial crust",
    "recycled": "lower crust",
    "primary-floatation": "floatation crust",
    "volcanic-resurfaced": "resurfaced crust",
}


# ---------------------------------------------------------------------------
# Section 4. The records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StratigraphicLayer:
    """One depth interval of the stratigraphic stack (TZ 59.1).

    ``top_m``/``bottom_m`` are depths below the surface (m; 0 = surface),
    ordered top-down and non-overlapping. Fields:

    * ``kind`` -- one of ``LAYER_KINDS`` (the closed vocabulary);
    * ``density_kg_m3`` -- mass-weighted bulk density of the layer's rock
      mix from the GEO-1/3 catalog (Class-B per-rock anchors);
    * ``porosity`` -- mass-weighted midpoint of the catalog rock-porosity
      bands (Class-B); ``None`` never happens for rock layers (the catalog
      carries a band for every rock), but the field keeps the option open
      for honest gaps;
    * ``strength_mpa`` -- unconfined compressive strength drawn inside the
      per-kind documented band, ``None`` where no honest value exists
      (granular/brecciated units);
    * ``conductivity_w_mk`` -- thermal conductivity, same convention;
    * ``volatile_wt`` -- the layer's own water+volatile mass fraction.
      ``None`` on a body without measured chemistry (the crust volatile
      channel is then unknown). For rock layers it is the catalog-derived
      free+structural water of the rock mix, CLAMPED to the measured crust
      water share plus the 5% Class-C allowance (the XRF basis is the only
      measured channel). ICE layers are exempt from the clamp: they are the
      concentration mechanism itself (cold traps hold >95% water ice even
      on a body whose mean crust is dry -- Mars), so they carry their own
      free-water share by construction;
    * ``mineralogy`` -- (catalog phase id, modal mass share) pairs summing
      to 1.0: the modal merge of the layer's rock mix; only catalog names;
    * ``grade_hint`` -- the GEO-3 deposit classes whose type depth band
      intersects this layer (the forward cross-reference; may be empty);
    * ``uncertainty`` -- the ``LayerUncertainty`` honesty record;
    * ``derived_from`` -- the realized history processes that justify the
      layer (causality traceability; always a subset of the history's
      realized processes).
    """

    name: str
    kind: str
    top_m: float
    bottom_m: float
    density_kg_m3: float
    porosity: float | None
    strength_mpa: float | None
    conductivity_w_mk: float | None
    volatile_wt: float | None
    mineralogy: tuple[tuple[str, float], ...]
    grade_hint: tuple[str, ...]
    uncertainty: LayerUncertainty
    derived_from: tuple[str, ...]


@dataclass(frozen=True)
class SubsurfaceColumn:
    """One province's top-down stratigraphic stack.

    ``layers`` is ordered top-down, contiguous (``layers[i+1].top_m`` ==
    ``layers[i].bottom_m``), the first layer starts at 0.0 m and the last
    closes at ``total_depth_m`` -- which equals the deposit column bottom of
    ``ore_deposits.subsurface_column`` for the body (the TZ 15.4 bounded
    interval; the stack refines it, never contradicts it).
    """

    planet_id: str
    province_pid: int
    province_kind: str
    layers: tuple[StratigraphicLayer, ...]
    total_depth_m: float

    def layer_at(self, depth_m: float) -> StratigraphicLayer | None:
        """The layer containing ``depth_m``, or ``None`` outside [0, total].

        Intervals are half-open ``[top, bottom)`` top-down, so the contact
        depth between two layers belongs to the DEEPER unit (the drilling
        convention: at the contact you have entered the next unit); the
        LAST layer closes at ``total_depth_m`` inclusively.
        """
        depth = float(depth_m)
        if depth < 0.0 or depth > self.total_depth_m:
            return None
        last = len(self.layers) - 1
        for i, layer in enumerate(self.layers):
            if layer.top_m <= depth < layer.bottom_m:
                return layer
            if i == last and depth == layer.bottom_m:
                return layer
        return None  # unreachable for a well-formed column (defensive)


@dataclass(frozen=True)
class SubsurfaceModel:
    """The stratigraphic layer of one body: one column per province."""

    planet_id: str
    columns: tuple[SubsurfaceColumn, ...]

    def column_at(self, province_index: int) -> SubsurfaceColumn:
        """The column of province ``province_index`` (by province pid)."""
        for col in self.columns:
            if col.province_pid == int(province_index):
                return col
        raise ValueError(
            f"no subsurface column for province index {province_index!r} "
            f"of {self.planet_id!r}"
        )

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (rounded floats, no numpy, tuples->lists).

        The ONLY public serialization -- kept small on purpose: per column
        the province kind, layer count, total depth and per-layer summaries
        (name, kind, depth interval, the physical properties, the dominant
        mineral, the uncertainty record, the causal citations and the
        GEO-3 class cross-references). Modal lists stay on the model object.
        """
        return {
            "planet_id": self.planet_id,
            "n_columns": len(self.columns),
            "columns": [
                {
                    "province": col.province_pid,
                    "kind": col.province_kind,
                    "n_layers": len(col.layers),
                    "total_depth_m": col.total_depth_m,
                    "layers": [
                        {
                            "name": lay.name,
                            "kind": lay.kind,
                            "top_m": lay.top_m,
                            "bottom_m": lay.bottom_m,
                            "density_kg_m3": lay.density_kg_m3,
                            "porosity": lay.porosity,
                            "strength_mpa": lay.strength_mpa,
                            "conductivity_w_mk": lay.conductivity_w_mk,
                            "volatile_wt": lay.volatile_wt,
                            "dominant_mineral": lay.mineralogy[0][0],
                            "uncertainty_class": lay.uncertainty.class_letter,
                            "uncertainty_pct": lay.uncertainty.plus_minus_pct,
                            "derived_from": list(lay.derived_from),
                            "grade_hint": list(lay.grade_hint),
                        }
                        for lay in col.layers
                    ],
                }
                for col in self.columns
            ],
        }


# ---------------------------------------------------------------------------
# Section 5. Lithology and property derivations (pure catalog arithmetic)
# ---------------------------------------------------------------------------


def _lithology_of(province: ProvinceModel,
                  kind: str) -> tuple[tuple[str, float], ...]:
    """The province ensemble filtered to the kind's admissible rocks.

    Shares renormalize (fsum); the kind's documented nominal mix is the
    fallback when the ensemble carries no admissible rock (the GEO-2 tie
    holds WHERE POSSIBLE, the lithologic meaning where it does not).
    """
    adm = _ADMISSIBLE[kind]
    picked = [(rid, share) for rid, share in province.rocks if rid in adm]
    if not picked:
        return _NOMINAL_LITHOLOGY[kind]
    total = math.fsum(share for _, share in picked)
    return tuple((rid, share / total) for rid, share in picked)


def _merged_mineralogy(rock_shares: tuple[tuple[str, float], ...]
                       ) -> tuple[tuple[str, float], ...]:
    """Modal merge of a rock mix into catalog phases (sums to 1.0).

    Output sorted by descending share, ties by name -- the order never
    depends on dict iteration (determinism pin).
    """
    acc: dict[str, float] = {}
    for rid, share in rock_shares:
        for mid, modal in mineralogy.rock_mineral_fractions(rid):
            acc[mid] = acc.get(mid, 0.0) + share * modal
    total = math.fsum(acc.values())
    pairs = [(mid, w / total) for mid, w in acc.items()]
    pairs.sort(key=lambda kv: (-kv[1], kv[0]))
    return tuple(pairs)


def _rock_density(rock_shares: tuple[tuple[str, float], ...]) -> float:
    """Mass-weighted catalog bulk density of a rock mix (Class-B anchors)."""
    return math.fsum(
        share * mineralogy.ROCKS[rid].density_kg_m3 for rid, share in rock_shares
    )


def _rock_porosity(rock_shares: tuple[tuple[str, float], ...]) -> float | None:
    """Mass-weighted midpoint of the catalog porosity bands (Class-B)."""
    acc = 0.0
    for rid, share in rock_shares:
        lo, hi = mineralogy.ROCKS[rid].porosity
        acc += share * 0.5 * (lo + hi)
    if acc <= 0.0:
        return None  # defensive: an all-zero band would be an honest None
    return round(acc, 4)


def _rock_water(rock_shares: tuple[tuple[str, float], ...]) -> float:
    """Free + structural water of a rock mix (the GEO-1 separation kept)."""
    return math.fsum(
        share * (mineralogy.rock_free_water_wt(rid)
                 + mineralogy.rock_structural_water_wt(rid))
        for rid, share in rock_shares
    )


def _episode_intensity(history: GeologicalHistory, process: str) -> float:
    """Max realized intensity of one process (0.0 when never realized)."""
    values = [e.intensity for e in history.episodes if e.process == process]
    return max(values) if values else 0.0


def _icy_body(planet: PlanetFacts, history: GeologicalHistory) -> bool:
    """The SAME icy gate GEO-2 and ore_deposits use (one truth).

    Restated here because the deposit module's helper is private; the
    depth-echo test pins the agreement: if this gate disagreed with
    ``ore_deposits.subsurface_column``'s choice, the columns would close at
    the wrong bounded bottom and the echo pin would fail.
    """
    return (
        planet.landscape == "icy"
        or history.primary_composition in ("icy", "hydrated")
        or history.water_history == "ice-dominated"
    )


def _grade_hint(province: ProvinceModel, top_m: float, bottom_m: float,
                deposit_column) -> tuple[str, ...]:
    """GEO-3 deposit classes whose type band intersects this depth interval.

    The type registry states each class's named deposit-column layer and
    its depth band; the class's admissible interval is their intersection
    (with ore_deposits' degenerate-sliver convention, ``hi = lo + 1`` when
    the intersection is empty). A pure cross-reference -- no new truth.
    """
    zones = {
        layer.name: (layer.top_m, layer.top_m + layer.thickness_m)
        for layer in deposit_column
    }
    out: set[str] = set()
    for cls in province.deposit_classes:
        spec = DEPOSIT_TYPES.get(cls)
        if spec is None:
            continue  # defensive: the vocabulary is closed (pinned in GEO-3)
        zone_lo, zone_hi = zones.get(spec.layer_name, (0.0, 0.0))
        lo = max(spec.depth_band_m[0], zone_lo)
        hi = min(spec.depth_band_m[1], zone_hi)
        if hi <= lo:
            hi = lo + 1.0
        if lo < bottom_m and hi > top_m:
            out.add(cls)
    return tuple(sorted(out))


def _fit(drawn_m: float, top_m: float, bottom_m: float, floor_m: float,
         min_m: float) -> float:
    """Clip a drawn thickness into the space above the closing floor.

    Returns 0.0 (the layer is DROPPED, never squeezed) when even the
    documented minimum no longer fits -- the floor is causal: the closing
    crust/mantle unit keeps its documented minimum thickness.
    """
    available = bottom_m - floor_m - top_m
    thickness = min(drawn_m, available)
    if thickness < min_m:
        return 0.0
    return thickness


def _draw_strength(kind: str, rng) -> float | None:
    band = _STRENGTH_MPA[kind]
    return float(rng.uniform(*band)) if band else None


def _draw_conductivity(kind: str, rng) -> float | None:
    band = _CONDUCTIVITY_W_MK[kind]
    return float(rng.uniform(*band)) if band else None


# ---------------------------------------------------------------------------
# Section 6. Layer constructors (the draw order is FIXED: thickness is drawn
# by the caller, then -- inside the constructor -- ice share if ice-kind,
# strength, conductivity. Same inputs -> same draws, bit-identical.)
# ---------------------------------------------------------------------------


def _rock_layer(name: str, kind: str, top_m: float, thickness_m: float,
                province: ProvinceModel, water_share: float | None,
                deposit_column, rng) -> StratigraphicLayer:
    bottom = round(top_m + thickness_m, 1)
    rocks = _lithology_of(province, kind)
    strength = _draw_strength(kind, rng)
    conductivity = _draw_conductivity(kind, rng)
    raw_volatile = _rock_water(rocks)
    if water_share is None:
        volatile = None  # the crust volatile channel is unmeasured (honest)
    else:
        volatile = round(
            min(raw_volatile, water_share + _VOLATILE_ALLOWANCE), 4)
    return StratigraphicLayer(
        name=name,
        kind=kind,
        top_m=top_m,
        bottom_m=bottom,
        density_kg_m3=round(_rock_density(rocks), 1),
        porosity=_rock_porosity(rocks),
        strength_mpa=None if strength is None else round(strength, 1),
        conductivity_w_mk=(None if conductivity is None
                           else round(conductivity, 2)),
        volatile_wt=volatile,
        mineralogy=_merged_mineralogy(rocks),
        grade_hint=_grade_hint(province, top_m, bottom, deposit_column),
        uncertainty=_UNCERTAINTY[kind],
        derived_from=(),  # filled by the caller (the causal citations)
    )


def _ice_layer(name: str, kind: str, top_m: float, thickness_m: float,
               province: ProvinceModel, lag_kind: str,
               uncertainty: LayerUncertainty, cited: tuple[str, ...],
               deposit_column, rng) -> StratigraphicLayer:
    """A free-water horizon: water_ice + a small rocky lag.

    The water share is drawn in [0.96, 0.99]: the catalog's own
    ``ice_deposit`` modal point is 0.97 water_ice (a documented Class-B
    dust-lagged cap rock), so the band brackets that anchor. The lag's
    lithology follows the province ensemble filtered to ``lag_kind``
    (polar caps lag with the local fines, icy shells with the hydrated
    Ceres-record set) -- the same GEO-2 tie as every rock layer.
    """
    bottom = round(top_m + thickness_m, 1)
    water_share = float(rng.uniform(0.96, 0.99))
    lag = 1.0 - water_share
    lag_rocks = _lithology_of(province, lag_kind)
    strength = float(rng.uniform(*_STRENGTH_MPA[kind]))
    conductivity = float(rng.uniform(*_CONDUCTIVITY_W_MK[kind]))
    lag_mineral = _merged_mineralogy(lag_rocks)
    modal = (("water_ice", water_share),)
    modal += tuple((mid, lag * share) for mid, share in lag_mineral)
    # pure-ice anchor 917 (Class-A) mixed with the lag rock's catalog bulk
    density = water_share * _ICE_DENSITY_KG_M3 + lag * _rock_density(lag_rocks)
    # firn/crack porosity of the catalog cap-rock band midpoint (Class-B)
    por_lo, por_hi = mineralogy.ROCKS["ice_deposit"].porosity
    porosity = round(0.5 * (por_lo + por_hi), 4)
    # the volatile content is the layer's OWN free water (ice layers are
    # the concentration mechanism -- exempt from the crust-mean clamp; see
    # the StratigraphicLayer docstring)
    volatile = round(water_share + lag * _rock_water(lag_rocks), 4)
    return StratigraphicLayer(
        name=name,
        kind=kind,
        top_m=top_m,
        bottom_m=bottom,
        density_kg_m3=round(density, 1),
        porosity=porosity,
        strength_mpa=round(strength, 1),
        conductivity_w_mk=round(conductivity, 2),
        volatile_wt=volatile,
        mineralogy=modal,
        grade_hint=_grade_hint(province, top_m, bottom, deposit_column),
        uncertainty=uncertainty,
        derived_from=cited,
    )


# ---------------------------------------------------------------------------
# Section 7. Thickness bands (Class-A/B/C anchored per entry)
# ---------------------------------------------------------------------------

#: Impact-record -> gardening-rate factor (Class-C heuristic: saturated
#: ancient surfaces are reworked fastest, thick atmospheres erase the
#: gardening record; the endpoints bracket the measured airless bodies).
_IMPACT_REGOLITH_SCALE: dict[str, float] = {
    "saturated": 2.0,
    "heavy": 1.5,
    "depleted": 0.8,
    "erased": 0.4,
    "none": 0.4,
}


def _regolith_thickness_m(planet: PlanetFacts,
                          history: GeologicalHistory, rng) -> float:
    """The fine gardening-zone band.

    Class-C band, stated as such: no closed-form regolith-production law
    exists across the Solar System. The endpoints are honest: Apollo core
    depths 4-15 m on a 4+ Gyr airless surface (Class-B) and meters on
    young surfaces; the band scales monotonically with surface age and the
    impact record, ceiling 60 m. Thin atmospheres get the aeolian soil
    band 1-30 m instead (InSight's meters-thick regolith on Mars -- the
    only direct off-Earth soil-depth measurement, Class-B).
    """
    if planet.atmosphere == "":
        age_scale = min(history.surface_age_gyr, 4.5) / 4.5
        impact = _IMPACT_REGOLITH_SCALE.get(history.impact_history, 1.0)
        drawn = 4.0 * age_scale * impact * float(rng.uniform(0.6, 1.4))
        return min(max(drawn, 2.0), 60.0)
    return min(max(float(rng.uniform(1.0, 30.0)), 1.0), 30.0)


#: Megaregolith band (Class-B): lunar-highlands fractured/brecciated crust
#: to km depths (Horz et al. 1991: ~1-10 km in the highlands); the band
#: keeps the partially consolidated low end and a conservative 5 km ceiling.
_MEGA_MIN_M, _MEGA_MAX_M = 1000.0, 5000.0
#: The gardening-exposure age a saturated airless surface needs before a
#: km-scale fracture zone is honest (Gyr; the ancient-highlands record).
_MEGA_AGE_GYR = 3.5


def _volcanic_thickness_m(history: GeologicalHistory, rng) -> float:
    """The flow-stack band, scaled by the volcanism episode intensity.

    Class-B: lunar mare fill stacks reach ~1-2 km (DeHon 1979, revised
    lower since), venusian plains a few hundred metres, terrestrial flood
    basalt provinces ~1 km -- the 150-2500 m band bracketed by the mapped
    cases; the fossil-plains intensity (0.4 in GEO-2) shrinks it honestly.
    """
    intensity = _episode_intensity(history, "volcanism")
    drawn = (150.0 + 2350.0 * intensity) * float(rng.uniform(0.7, 1.3))
    return min(max(drawn, 100.0), 2500.0)


def _sedimentary_thickness_m(history: GeologicalHistory, evaporite: bool,
                             rng) -> float:
    """The basin-fill band, scaled by the sedimentation episode intensity.

    Class-B for basin fills: terrestrial basins accumulate 1-15 km
    (Michigan ~5 km, the Gulf coast >10 km); the 300-5000 m band is the
    conservative spread. Evaporitic closing-basin salts are thinner
    (Class-C: the martian sulfate beds are 100s of m) -- 100-1500 m.
    """
    intensity = _episode_intensity(history, "sedimentation")
    if evaporite:
        drawn = (120.0 + 1380.0 * intensity) * float(rng.uniform(0.6, 1.4))
        return min(max(drawn, 100.0), 1500.0)
    drawn = (400.0 + 4600.0 * intensity) * float(rng.uniform(0.6, 1.4))
    return min(max(drawn, 300.0), 5000.0)


#: The hydrothermal alteration halo (Class-C: terrestrial haloes are 100s
#: of m around vein systems; the seafloor palagonite stacks are the best
#: analog) -- 150-1500 m.
_HALO_MIN_M, _HALO_MAX_M = 150.0, 1500.0

#: The plutonic plumbing band (Class-B anchored at the top end: the
#: Bushveld layered intrusion is ~7-9 km thick, the only well-mapped
#: example; typical chambers are far smaller) -- 1000-8000 m.
_INTRUSIVE_MIN_M, _INTRUSIVE_MAX_M = 1000.0, 8000.0

#: The orogenic/cratonic basement band (Class-B: exposed shield sections
#: resolve 10-30 km of metamorphic basement) -- 5000-20000 m.
_METAMORPHIC_MIN_M, _METAMORPHIC_MAX_M = 5000.0, 20000.0

#: The cold-trap cap band (Class-B: Mars' polar layered deposits are
#: ~2-3 km at Planum Boreum/Borealis; smaller caps exist too), scaled by
#: the deposition/cryo episode intensity -- 100-3000 m.
_CAP_MIN_M, _CAP_MAX_M = 100.0, 3000.0


def _cap_thickness_m(history: GeologicalHistory, rng) -> float:
    intensity = max(
        _episode_intensity(history, "volatile-deposition"),
        _episode_intensity(history, "cryovolcanism"),
    )
    drawn = (200.0 + 2800.0 * intensity) * float(rng.uniform(0.5, 1.5))
    return min(max(drawn, _CAP_MIN_M), _CAP_MAX_M)


#: The icy-body shell band (Class-C, stated as such: NO direct shell
#: thickness measurement exists for any body -- Europa's 15-25 km is the
#: only Class-B magnitude anchor). The heuristic scales the measured crust
#: H2O share (Ceres 0.27, Dawn Class-A) and the ice-stability temperature
#: into a 0.2-20 km horizon: colder and wetter -> thicker.
_SHELL_MIN_M, _SHELL_MAX_M = 200.0, 20000.0


def _shell_thickness_m(planet: PlanetFacts, water_share: float | None,
                       rng) -> float:
    if water_share is None:
        # no measured share: the band centers on the Ceres normalization
        # (documented Class-C default, NOT a convenient bonus -- the
        # landscape/ice-dominated gate above is the causal claim)
        water_factor = 1.0
    else:
        water_factor = min(max(water_share / _CERES_WATER_SHARE, 0.05), 2.5)
    cold_factor = min(max((40.0 - planet.temp_c) / 100.0, 0.3), 3.0)
    drawn = 4000.0 * water_factor * cold_factor * float(rng.uniform(0.6, 1.4))
    return min(max(drawn, _SHELL_MIN_M), _SHELL_MAX_M)


# ---------------------------------------------------------------------------
# Section 8. The per-province stack (the causal gates, in stack order)
# ---------------------------------------------------------------------------


def _build_column(planet: PlanetFacts, history: GeologicalHistory,
                  province: ProvinceModel, bottom_m: float, icy: bool,
                  water_share: float | None, deposit_column, rng
                  ) -> SubsurfaceColumn:
    """Assemble one province's stack top-down (fixed gate order)."""
    realized = history.processes()
    atm = planet.atmosphere
    closing_kind = "hydrated" if icy else "crust"
    floor = _CLOSING_FLOOR_M[closing_kind]
    layers: list[StratigraphicLayer] = []
    top = 0.0

    # (1) ICE CAP -- the polar cold-trap cover. Gate: the partition only
    # forms polar-volatiles provinces on a cold body with icy terrain, and
    # a cap needs a REAL deposition/cryo window in the history (the
    # episode built it; never fabricated).
    if province.kind == "polar-volatiles" and (
            "volatile-deposition" in realized or "cryovolcanism" in realized):
        drawn = _cap_thickness_m(history, rng)
        thickness = _fit(drawn, top, bottom_m, floor, _CAP_MIN_M)
        if thickness > 0.0:
            cited = tuple(p for p in ("volatile-deposition", "cryovolcanism")
                          if p in realized)
            layers.append(_ice_layer(
                "ice cap", "ice", top, thickness, province, "regolith",
                _ICE_CAP_UNC, cited, deposit_column, rng))
            top = layers[-1].bottom_m

    # (2) REGOLITH -- the fine gardening zone. Gate: body-level (gardening
    # acts everywhere on an airless body; the province process subset
    # follows the archetype's own emphasis and is NOT inherited here -- the
    # realized history is the one truth). Thick atmospheres grow no
    # unconsolidated regolith (chemically weathered rock in place -- the
    # Venus record); thin atmospheres grow the aeolian soil band. Where a
    # cap already sits at the surface, the cap's own dust lag is the
    # surface unit (the buried soil is below the model's resolution).
    cap_present = bool(layers)
    if not cap_present and atm == "" and "space-weathering" in realized:
        drawn = _regolith_thickness_m(planet, history, rng)
        thickness = _fit(drawn, top, bottom_m, floor, 2.0)
        if thickness > 0.0:
            layer = _rock_layer("regolith", "regolith", top, thickness,
                                province, water_share, deposit_column, rng)
            layers.append(
                _with_derived(layer, ("space-weathering",)))
            top = layers[-1].bottom_m
    elif not cap_present and atm == "thin":
        cited = tuple(p for p in ("chemical-weathering", "space-weathering")
                      if p in realized)
        if cited:
            drawn = _regolith_thickness_m(planet, history, rng)
            thickness = _fit(drawn, top, bottom_m, floor, 1.0)
            if thickness > 0.0:
                layer = _rock_layer("aeolian soil", "regolith", top,
                                   thickness, province, water_share,
                                   deposit_column, rng)
                layers.append(_with_derived(layer, cited))
                top = layers[-1].bottom_m

    # (3) MEGAREGOLITH -- the km-scale brecciated basement of ancient
    # airless bodies (lunar-highlands concept). Gate: airless + saturated
    # impact record + a >= 3.5 Gyr gardening exposure, and NOT icy (the
    # icy crust's gardening zone is carried by the ice shell). Sits under
    # the fine regolith, over the country rock.
    if (not cap_present and atm == "" and not icy
            and history.impact_history == "saturated"
            and history.surface_age_gyr >= _MEGA_AGE_GYR
            and "impact" in realized and "space-weathering" in realized):
        drawn = float(rng.uniform(_MEGA_MIN_M, _MEGA_MAX_M))
        thickness = _fit(drawn, top, bottom_m, floor, _MEGA_MIN_M)
        if thickness > 0.0:
            layer = _rock_layer("megaregolith", "megaregolith", top,
                               thickness, province, water_share,
                               deposit_column, rng)
            layers.append(_with_derived(
                layer, ("impact", "space-weathering")))
            top = layers[-1].bottom_m

    # (4) ICE SHELL -- the icy body's volatile-rich outer crust. Gate: the
    # same icy gate ore_deposits uses (one truth); sits UNDER the cap on
    # polar provinces, OVER every rock unit (whatever erupted, erupted
    # through it).
    if icy:
        cited = tuple(p for p in ("differentiation", "cryovolcanism",
                                  "volatile-deposition") if p in realized)
        if cited:
            drawn = _shell_thickness_m(planet, water_share, rng)
            thickness = _fit(drawn, top, bottom_m, floor, _SHELL_MIN_M)
            if thickness > 0.0:
                layers.append(_ice_layer(
                    "ice shell", "ice", top, thickness, province, "hydrated",
                    _ICE_SHELL_UNC, cited, deposit_column, rng))
                top = layers[-1].bottom_m

    # (5) VOLCANIC COVER -- the flow stack. Gate: the mare/mafic-record
    # provinces (volcanic-plains / volcanic-province / regolith-mantle --
    # the three archetypes whose own rock ensembles carry the basalt
    # record) AND a realized volcanism window (the fossil-plains episode
    # counts: the mare mask IS the record).
    if (province.kind in ("volcanic-plains", "volcanic-province",
                          "regolith-mantle")
            and "volcanism" in realized):
        drawn = _volcanic_thickness_m(history, rng)
        thickness = _fit(drawn, top, bottom_m, floor, 100.0)
        if thickness > 0.0:
            layer = _rock_layer("volcanic cover", "volcanic", top,
                               thickness, province, water_share,
                               deposit_column, rng)
            layers.append(_with_derived(layer, ("volcanism",)))
            top = layers[-1].bottom_m

    # (6) SEDIMENTARY FILL -- basin kinds only, and NEVER fabricated: the
    # water history must have run (the same two classes the GEO-2 gates
    # use) and a sedimentation window must exist in the history.
    if (province.kind in ("sedimentary-basin", "evaporite-basin")
            and history.water_history in ("persistent", "transient-ancient")
            and "sedimentation" in realized):
        drawn = _sedimentary_thickness_m(
            history, province.kind == "evaporite-basin", rng)
        thickness = _fit(drawn, top, bottom_m, floor, 100.0)
        if thickness > 0.0:
            layer = _rock_layer("sedimentary fill", "sedimentary", top,
                               thickness, province, water_share,
                               deposit_column, rng)
            cited = tuple(p for p in ("sedimentation", "aqueous")
                          if p in realized)
            layers.append(_with_derived(layer, cited))
            top = layers[-1].bottom_m

    # (7) HYDRATED HALO -- the hydrothermal alteration halo. Gate: the
    # hydrothermal-district kind (volcanism + water overlap in GEO-2) with
    # a realized hydrothermal window.
    if province.kind == "hydrothermal-district" and \
            "hydrothermal" in realized:
        drawn = float(rng.uniform(_HALO_MIN_M, _HALO_MAX_M))
        thickness = _fit(drawn, top, bottom_m, floor, _HALO_MIN_M)
        if thickness > 0.0:
            layer = _rock_layer("altered halo", "hydrated", top,
                                thickness, province, water_share,
                                deposit_column, rng)
            layers.append(_with_derived(layer, ("hydrothermal",)))
            top = layers[-1].bottom_m

    # (8) INTRUSIVE COMPLEX -- the plumbing under magmatic covers. Gate:
    # the volcanic/hydrothermal kinds with a realized magmatism window
    # (the formation-edge episode every rocky history carries).
    if (province.kind in ("volcanic-plains", "volcanic-province",
                          "regolith-mantle", "hydrothermal-district")
            and "magmatism" in realized):
        drawn = float(rng.uniform(_INTRUSIVE_MIN_M, _INTRUSIVE_MAX_M))
        thickness = _fit(drawn, top, bottom_m, floor, _INTRUSIVE_MIN_M)
        if thickness > 0.0:
            layer = _rock_layer("intrusive complex", "intrusive", top,
                                thickness, province, water_share,
                                deposit_column, rng)
            cited = tuple(p for p in ("magmatism", "volcanism")
                          if p in realized)
            layers.append(_with_derived(layer, cited))
            top = layers[-1].bottom_m

    # (9) METAMORPHIC BASEMENT -- orogenic/cratonic kinds only, and only
    # where the plate regime really produced grades (GEO-2's own grade
    # vocabulary) with a realized metamorphism window.
    if (province.kind in ("orogenic-belt", "stable-shield")
            and history.metamorphic_grade in ("low", "regional")
            and "metamorphism" in realized):
        drawn = float(rng.uniform(_METAMORPHIC_MIN_M, _METAMORPHIC_MAX_M))
        thickness = _fit(drawn, top, bottom_m, floor, _METAMORPHIC_MIN_M)
        if thickness > 0.0:
            layer = _rock_layer("metamorphic basement", "metamorphic", top,
                               thickness, province, water_share,
                               deposit_column, rng)
            cited = tuple(p for p in ("metamorphism", "tectonics")
                          if p in realized)
            layers.append(_with_derived(layer, cited))
            top = layers[-1].bottom_m

    # (10) THE CLOSING UNIT. Rocky columns close on the primary/lower crust
    # (the body's own oxide-ratio class, a body-level causal fact); icy
    # columns close on the hydrated silicate mantle (the Dawn-era Ceres
    # interpretation). The unit takes the column remainder and by
    # construction keeps its documented floor (the _fit clips above).
    closing_thickness = round(bottom_m - top, 1)
    assert closing_thickness >= floor - 0.05  # the _fit contract
    if closing_kind == "hydrated":
        layer = _closing_hydrated(
            planet, history, province, top, closing_thickness, water_share,
            deposit_column, rng, realized)
    else:
        layer = _closing_crust(
            history, province, top, closing_thickness, water_share,
            deposit_column, rng, realized)
    layers.append(layer)

    return SubsurfaceColumn(
        planet_id=planet.id,
        province_pid=province.pid,
        province_kind=province.kind,
        layers=tuple(layers),
        total_depth_m=layers[-1].bottom_m,
    )


def _with_derived(layer: StratigraphicLayer,
                  derived: tuple[str, ...]) -> StratigraphicLayer:
    """Same layer, with its causal citations filled in (frozen rebuild)."""
    return StratigraphicLayer(
        name=layer.name,
        kind=layer.kind,
        top_m=layer.top_m,
        bottom_m=layer.bottom_m,
        density_kg_m3=layer.density_kg_m3,
        porosity=layer.porosity,
        strength_mpa=layer.strength_mpa,
        conductivity_w_mk=layer.conductivity_w_mk,
        volatile_wt=layer.volatile_wt,
        mineralogy=layer.mineralogy,
        grade_hint=layer.grade_hint,
        uncertainty=layer.uncertainty,
        derived_from=derived,
    )


def _closing_crust(history: GeologicalHistory, province: ProvinceModel,
                   top_m: float, thickness_m: float,
                   water_share: float | None, deposit_column, rng,
                   realized: frozenset[str]) -> StratigraphicLayer:
    rocks = _PRIMARY_CRUST_LITHOLOGY.get(
        history.primary_composition, _PRIMARY_CRUST_LITHOLOGY["unknown"])
    strength = _draw_strength("crust", rng)
    conductivity = _draw_conductivity("crust", rng)
    if water_share is None:
        volatile = None
    else:
        volatile = round(
            min(_rock_water(rocks), water_share + _VOLATILE_ALLOWANCE), 4)
    name = _CRUST_NAMES.get(history.crust_mode, "primary crust")
    # the primary crust is the magmatism record; differentiation is the
    # fallback citation for a hand-built history that carries no magmatism
    # window (none of the real/procedural bodies do -- defensive only)
    if "magmatism" in realized:
        cited = ("magmatism",)
    elif "differentiation" in realized:
        cited = ("differentiation",)
    else:
        cited = ()
    bottom = round(top_m + thickness_m, 1)
    return StratigraphicLayer(
        name=name,
        kind="crust",
        top_m=top_m,
        bottom_m=bottom,
        density_kg_m3=round(_rock_density(rocks), 1),
        porosity=_rock_porosity(rocks),
        strength_mpa=None if strength is None else round(strength, 1),
        conductivity_w_mk=(None if conductivity is None
                           else round(conductivity, 2)),
        volatile_wt=volatile,
        mineralogy=_merged_mineralogy(rocks),
        grade_hint=_grade_hint(province, top_m, bottom, deposit_column),
        uncertainty=_UNCERTAINTY["crust"],
        derived_from=cited,
    )


def _closing_hydrated(planet: PlanetFacts, history: GeologicalHistory,
                      province: ProvinceModel, top_m: float,
                      thickness_m: float, water_share: float | None,
                      deposit_column, rng,
                      realized: frozenset[str]) -> StratigraphicLayer:
    rocks = _HYDRATED_MANTLE_LITHOLOGY
    strength = _draw_strength("hydrated", rng)
    conductivity = _draw_conductivity("hydrated", rng)
    if water_share is None:
        volatile = None
    else:
        volatile = round(
            min(_rock_water(rocks), water_share + _VOLATILE_ALLOWANCE), 4)
    cited = tuple(p for p in ("differentiation", "magmatism",
                              "cryovolcanism", "volatile-deposition")
                  if p in realized)
    bottom = round(top_m + thickness_m, 1)
    return StratigraphicLayer(
        name="hydrated silicate mantle",
        kind="hydrated",
        top_m=top_m,
        bottom_m=bottom,
        density_kg_m3=round(_rock_density(rocks), 1),
        porosity=_rock_porosity(rocks),
        strength_mpa=None if strength is None else round(strength, 1),
        conductivity_w_mk=(None if conductivity is None
                           else round(conductivity, 2)),
        volatile_wt=volatile,
        mineralogy=_merged_mineralogy(rocks),
        grade_hint=_grade_hint(province, top_m, bottom, deposit_column),
        uncertainty=_UNCERTAINTY["hydrated"],
        derived_from=cited,
    )


# ---------------------------------------------------------------------------
# Section 9. The public entry point
# ---------------------------------------------------------------------------


def build_subsurface(
    planet: PlanetFacts,
    history: GeologicalHistory,
    provinces: ProvinceMap,
    episode_seed: int,
) -> SubsurfaceModel:
    """One ``SubsurfaceColumn`` per province, deterministic in the inputs.

    The stacks derive CAUSALLY from the body's realized history episodes,
    the province kinds of the existing partition, the measured crust
    chemistry and the GEO-1 catalog -- never from a per-body bonus. The
    seeded bands draw from ``geo:<planet_id>:subsurface`` of the EPISODE
    seed (the generator lives in this call and nowhere else), so no surface
    stream is consumed and the legacy anchors stay byte-identical.

    Refuses loudly on a body with no solid surface (the sim.get_surface
    contract, TZ section 17) and on mismatched planet/history/provinces.
    """
    if not planet.landable or not history.accessible_surface:
        raise ValueError(
            f"{planet.name}: no solid surface ({planet.body_class}) -- "
            "a stratigraphic column is impossible (TZ section 17)"
        )
    if history.planet_id != planet.id:
        raise ValueError(
            f"history is for {history.planet_id!r}, not {planet.id!r}"
        )
    if provinces.planet_id != planet.id:
        raise ValueError(
            f"province map is for {provinces.planet_id!r}, not {planet.id!r}"
        )
    rng = generator(stream_seed(int(episode_seed),
                                f"geo:{planet.id}:subsurface"))
    # the bounded depth interval: the deposit module's own documented
    # column (one truth -- the stack refines it, never contradicts it)
    deposit_column = subsurface_column(planet, history)
    bottom = float(deposit_column[-1].top_m
                   + deposit_column[-1].thickness_m)
    icy = _icy_body(planet, history)
    water_share = geochem.water_wt(planet.chemistry)
    columns = tuple(
        _build_column(planet, history, province, bottom, icy, water_share,
                      deposit_column, rng)
        for province in provinces.provinces
    )
    return SubsurfaceModel(planet_id=planet.id, columns=columns)


__all__ = [
    "CLASS_A",
    "CLASS_B",
    "CLASS_C",
    "LAYER_KINDS",
    "LayerUncertainty",
    "StratigraphicLayer",
    "SubsurfaceColumn",
    "SubsurfaceModel",
    "build_subsurface",
]
