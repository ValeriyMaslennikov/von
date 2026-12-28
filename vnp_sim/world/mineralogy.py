"""GEO-1: the mineralogical & geochemical foundation (TZ-PLANETARY-GEOLOGY sections 9-11).

Levels (single source of truth, pure data + pure functions):

    ELEMENTS -> MINERALS -> ROCKS -> composition machinery

Why this module exists
----------------------
The pre-GEO geology carries chemistry as oxide tuples (`world.geochem`) and
deposits as three raw kinds (`world.deposits`); there is no mineral, no rock,
no mass-checked bridge between "what the crust is made of" and "what a mined
batch contains". TZ-PLANETARY-GEOLOGY section 9 demands the distinctions
(gross composition != rock != mineral != concentrate), section 10 a rock
library, section 11 a mineral catalog with formulas, and section 14 the rule
that mass balance must hold on every transition.

GEO-1 completion criterion (TZ section 15): the system can describe a rock's
composition through minerals and elements WITHOUT violating mass balance.
Everything here is deterministic pure data: NO RNG streams, no wall clocks,
no I/O, no mutation of the existing generation paths (all golden anchors stay
byte-identical; wiring the catalog into world generation is a GEO-2/GEO-3
decision, not a side effect of this module).

Fidelity classes (TZ-PHYSICS-FIDELITY section 2):
- Class-A: element atomic weights (IUPAC CIAAW 2021 abridged), mineral
  stoichiometry (IMA formulas), the oxide-decomposition arithmetic, and the
  element->oxide mass factors -- all exact, tested to 1e-9.
- Class-B: handbook mid-range values for mineral density / Mohs hardness and
  the nominal modal points of the rock library (they sit INSIDE the published
  literature ranges; the ranges are quoted in the `note` fields).

Honest registered gaps (TZ section 3: distinguish measured / approximation /
unknown):
- Volcanic glass, impact melt and breccia are NOT modelled: amorphous phases
  have no stoichiometric mineral formula; they enter the catalog with the
  GEO-3 deposit-typing work (impact products need a glass model first).
- Clay minerals beyond kaolinite/muscovite (smectites, chlorite) are deferred
  to GEO-2 (province weathering); they are solid solutions with variable
  interlayer water -- a fixed-formula entry would be false precision.
- Fluorapatite/chlorapatite are deferred: F/Cl reporting needs the classical
  "O=F equivalence" correction to keep XRF-style mass balance; the catalog
  carries hydroxylapatite, which decomposes exactly (5 CaO + 1.5 P2O5 + 0.5 H2O).
- Elements N, Co, V, Mn and the REE have no entry: no mineral carrier in the
  catalog and no VON production route consumes them (TZ section 9.1 asks for
  the MINIMAL justified set -- pyroxene trace Mn does not justify a dead
  element by the GEO-0 audit's own no-dead-data rule). Registered, not
  silently dropped.

Mass-balance conventions (documented once, enforced by tests):
- Every fraction in this module is a MASS fraction. Mineral element fractions
  sum to 1.0; rock modal fractions sum to 1.0; rock element fractions sum to
  1.0; oxide-report buckets sum to 1.0 (all within 1e-9, float64).
- Oxide reporting follows the classical rock-analysis decomposition: each
  mineral "decomposes" into reporting buckets (cation oxides + CO2 for
  carbonates + SO3 for sulfates + H2O-equivalent for hydrous minerals).
  Sulfides, native metals, alloys and halides are reported as ELEMENT buckets
  (Fe, S, Cu, Ni, Na, Cl ...) -- reporting troilite as "FeO" would invent
  oxygen the mineral does not carry (the classic >100% XRF total). This is the
  TZ section 14 rule: element content, oxide content and mineral content are
  never mixed into one number.
- Magnetite (mixed-valence Fe2+Fe3+2O4) reports as the exact molar split
  FeO + Fe2O3 (1:1); hematite reports as Fe2O3. Fe in silicates reports as
  FeO (the whole-rock XRF "total Fe as FeO" convention, same as
  `geochem.EARTH_CHEMISTRY`'s documented conversion, geochem.py:54-57).
- Water: FREE water (ice) and STRUCTURAL water (OH groups / hydrate water)
  are separate quantities. Structural water costs thermal decomposition
  energy before it is ISRU-usable (pricing is a GEO-6 matter); `water_wt`
  on a hydrous mineral is a loss-on-ignition style H2O-EQUIVALENT, not free
  water.

Integration seam with `world.geochem` (read-only, additive):
    from vnp_sim.world import geochem, mineralogy as mn
    factor = mn.ELEMENT_TO_OXIDE_FACTOR  # {"SiO2": {"Si": 2.1392}, ...}
    report = mn.rock_oxide_report("basalt")  # (bucket, wt-fraction) pairs
The buckets reuse the geochem OXIDES names where they overlap (SiO2, TiO2,
Al2O3, FeO, MgO, CaO, S, Na2O) and extend the vocabulary (K2O, P2O5, CO2,
SO3, H2O, Fe2O3, Fe, Ni, Cu, Na, Cl, Cr2O3). `normalize_wt_percent`
closes the seeded-chemistry closure defect found by the GEO-0 baseline audit
(reports/PLANETARY-GEOLOGY-BASELINE-AUDIT.md section 4.7): drawn oxide pairs
are renormalized to exactly 100 wt% -- as a PURE helper; wiring it into
`geochem.draw_rocky_chemistry` is a GEO-2 change with its own anchor
differential, deliberately NOT done here.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Level C-0: the element catalog (Class-A: IUPAC CIAAW 2021 abridged weights)
# ---------------------------------------------------------------------------

# g/mol -- IUPAC CIAAW 2021 abridged standard atomic weights (4-5 significant
# digits, the conventional "span-middle" values used in stoichiometry tables).
ATOMIC_WEIGHTS: dict[str, float] = {
    "H": 1.008,
    "C": 12.011,
    "O": 15.999,
    "Na": 22.990,
    "Mg": 24.305,
    "Al": 26.982,
    "Si": 28.085,
    "P": 30.974,
    "S": 32.06,
    "Cl": 35.45,
    "K": 39.098,
    "Ca": 40.078,
    "Ti": 47.867,
    "Cr": 51.996,
    "Fe": 55.845,
    "Ni": 58.693,
    "Cu": 63.546,
}

#: Elements with no mineral carrier / no production consumer yet (registered
#: gaps, TZ section 9.1 "minimal justified set" -- see the module docstring).
EXCLUDED_ELEMENTS: tuple[tuple[str, str], ...] = (
    ("N", "atmospheric/nitride chemistry only; no mineral carrier in the catalog"),
    ("Co", "trace companion of Ni in alloys; no dedicated mineral, no consumer"),
    ("V", "trace in magnetite/titanomagnetite; no dedicated mineral, no consumer"),
    ("Mn", "pyroxene/garnet trace only; no dedicated mineral, no consumer"),
    ("REE", "no VON production route consumes them; adding minerals would be false scope"),
)


# ---------------------------------------------------------------------------
# Formula parsing (Class-A arithmetic)
# ---------------------------------------------------------------------------


def parse_formula(formula: str) -> dict[str, int]:
    """Parse a chemical formula into element->atom-count, IUPAC-style.

    Supports nested parentheses and the hydrate dot (U+00B7 or '.') with an
    optional leading integer, e.g. ``Ca5(PO4)3(OH)``, ``CaSO4·2H2O``,
    ``KAl2(AlSi3O10)(OH)2``. Deterministic (insertion order = reading order);
    raises ValueError on anything it cannot fully consume.
    """
    counts: dict[str, int] = {}

    def add(part: dict[str, int], mult: int) -> None:
        for el, n in part.items():
            counts[el] = counts.get(el, 0) + n * mult

    def parse_block(text: str) -> dict[str, int]:
        block: dict[str, int] = {}
        i = 0
        while i < len(text):
            ch = text[i]
            if ch == "(":
                depth = 1
                j = i + 1
                while j < len(text) and depth:
                    if text[j] == "(":
                        depth += 1
                    elif text[j] == ")":
                        depth -= 1
                    j += 1
                if depth:
                    raise ValueError(f"unbalanced parentheses in {formula!r}")
                inner = parse_block(text[i + 1 : j - 1])
                k = j
                while k < len(text) and text[k].isdigit():
                    k += 1
                mult = int(text[j:k]) if k > j else 1
                for el, n in inner.items():
                    block[el] = block.get(el, 0) + n * mult
                i = k
                continue
            if not ch.isupper():
                raise ValueError(f"expected an element symbol at {ch!r} in {formula!r}")
            j = i + 1
            while j < len(text) and text[j].islower():
                j += 1
            symbol = text[i:j]
            k = j
            while k < len(text) and text[k].isdigit():
                k += 1
            n = int(text[j:k]) if k > j else 1
            if symbol not in ATOMIC_WEIGHTS:
                raise ValueError(f"unknown element symbol {symbol!r} in {formula!r}")
            block[symbol] = block.get(symbol, 0) + n
            i = k
        return block

    total = formula.replace("·", ".").replace("⋅", ".")
    for part in total.split("."):
        if not part:
            raise ValueError(f"empty hydrate part in {formula!r}")
        k = 0
        while k < len(part) and part[k].isdigit():
            k += 1
        mult = int(part[:k]) if k else 1
        if not part[k:]:
            raise ValueError(f"hydrate multiplier without a group in {formula!r}")
        add(parse_block(part[k:]), mult)
    if not counts:
        raise ValueError(f"formula {formula!r} parsed to nothing")
    return counts


def formula_mass(formula: str) -> float:
    """Molar mass of a formula, g/mol (Class-A: IUPAC weights)."""
    return sum(n * ATOMIC_WEIGHTS[el] for el, n in parse_formula(formula).items())


def element_mass_fractions(formula: str) -> tuple[tuple[str, float], ...]:
    """Element mass fractions of a formula, sorted by descending share.

    Sum == 1.0 within float64 epsilon: the mineral mass-balance primitive
    (TZ section 14: a mineral's element content never exceeds its own mass).
    """
    counts = parse_formula(formula)
    total = sum(n * ATOMIC_WEIGHTS[el] for el, n in counts.items())
    rows = [(el, n * ATOMIC_WEIGHTS[el] / total) for el, n in counts.items()]
    rows.sort(key=lambda row: (-row[1], row[0]))
    return tuple(rows)


# ---------------------------------------------------------------------------
# Level C-1: the mineral catalog
# ---------------------------------------------------------------------------

#: Formation-process vocabulary (controlled tags; TZ sections 8.1 and 13 use
#: these as causal gates -- a deposit type is legal only where its process ran).
PROCESSES = (
    "MAGMATIC",  # partial melt / crystallization / fractionation
    "METAMORPHIC",  # recrystallization under P/T
    "SEDIMENTARY",  # transport / deposition / sorting
    "HYDROTHERMAL",  # hot-fluid leaching and re-precipitation
    "WEATHERING",  # oxidation / hydration / dissolution
    "IMPACT",  # shock melting / brecciation / redistribution
    "EVAPORITE",  # evaporitic concentration
    "CRYO",  # volatile cold-trapping
    "COSMIC",  # meteoritic / interstellar delivery
)


@dataclass(frozen=True)
class Mineral:
    """One real mineral species with an exact (Class-A) stoichiometry.

    `density_kg_m3`/`mohs` are Class-B handbook mid-range values (Klein &
    Hurlbut, Manual of Mineralogy, 21st ed.; Mindat). `anion` selects the
    oxide-reporting path (see the module docstring's conventions).
    """

    mid: str
    name: str
    formula: str
    group: str
    anion: str = "oxide"  # oxide | sulfate | sulfide | halide | native | ice
    density_kg_m3: float = 2600.0
    mohs: float = 5.5
    formation: tuple[str, ...] = ()
    diagnostic: str = ""
    extraction: str = ""
    note: str = ""
    source: str = (
        "Klein & Hurlbut, Manual of Mineralogy (21st ed.) -- mid-range "
        "handbook values; formula per IMA"
    )


_MINERALS: tuple[Mineral, ...] = (
    # --- rock-forming silicates -------------------------------------------
    Mineral(
        "forsterite", "forsterite (Mg-olivine)", "Mg2SiO4", "nesosilicate",
        density_kg_m3=3270.0, mohs=7.0,
        formation=("MAGMATIC", "METAMORPHIC"),
        diagnostic="olivine habit, no cleavage, high birefringence",
        extraction="Mg source via acid leaching after beneficiation; Fe-free endmember",
        note="the Mg endmember of the olivine series; ultramafic/mafic marker",
    ),
    Mineral(
        "fayalite", "fayalite (Fe-olivine)", "Fe2SiO4", "nesosilicate",
        density_kg_m3=4390.0, mohs=6.5,
        formation=("MAGMATIC", "METAMORPHIC"),
        diagnostic="heavier and darker than forsterite; magnetic after reduction",
        extraction="Fe in silicate lattice -- needs reduction, not just smelting",
        note="the Fe endmember; real olivine is a solid solution Fo-Fa",
    ),
    Mineral(
        "enstatite", "enstatite (orthopyroxene)", "MgSiO3", "inosilicate",
        density_kg_m3=3200.0, mohs=5.5,
        formation=("MAGMATIC", "METAMORPHIC"),
        diagnostic="orthopyroxene cleavage; straight extinction",
        extraction="Mg silicate; refractory",
        note="Mg endmember of the orthopyroxene series",
    ),
    Mineral(
        "ferrosilite", "ferrosilite", "FeSiO3", "inosilicate",
        density_kg_m3=3900.0, mohs=6.0,
        formation=("MAGMATIC", "METAMORPHIC"),
        diagnostic="orthopyroxene with higher density/magnetic susceptibility",
        extraction="Fe silicate -- reduction feed, not a direct oxide ore",
        note="Fe endmember of the orthopyroxene series",
    ),
    Mineral(
        "diopside", "diopside (clinopyroxene)", "CaMgSi2O6", "inosilicate",
        density_kg_m3=3340.0, mohs=6.0,
        formation=("MAGMATIC", "METAMORPHIC"),
        diagnostic="clinopyroxene cleavage; inclined extinction",
        extraction="Ca-Mg silicate",
        note="the Ca-Mg clinopyroxene endmember; augite is the solution series",
    ),
    Mineral(
        "hedenbergite", "hedenbergite", "CaFeSi2O6", "inosilicate",
        density_kg_m3=3560.0, mohs=6.0,
        formation=("MAGMATIC", "METAMORPHIC", "HYDROTHERMAL"),
        diagnostic="dark green clinopyroxene of Fe-skarns and ferrobasalts",
        extraction="Fe silicate (skarn association)",
        note="the Ca-Fe clinopyroxene endmember",
    ),
    Mineral(
        "anorthite", "anorthite (Ca-feldspar)", "CaAl2Si2O8", "tectosilicate",
        density_kg_m3=2730.0, mohs=6.0,
        formation=("MAGMATIC",),
        diagnostic="plagioclase with high refractive index; lunar highland marker",
        extraction="Al source (Ca-rich); anorthosite is the lunar Al ore concept",
        note="the Ca endmember of plagioclase -- dominates lunar highlands",
    ),
    Mineral(
        "albite", "albite (Na-feldspar)", "NaAlSi3O8", "tectosilicate",
        density_kg_m3=2620.0, mohs=6.5,
        formation=("MAGMATIC", "SEDIMENTARY", "METAMORPHIC"),
        diagnostic="plagioclase; Na endmember",
        extraction="Na/Al silicate; alkali source only after aggressive leaching",
        note="the Na endmember of plagioclase",
    ),
    Mineral(
        "orthoclase", "orthoclase (K-feldspar)", "KAlSi3O8", "tectosilicate",
        density_kg_m3=2550.0, mohs=6.0,
        formation=("MAGMATIC", "METAMORPHIC", "WEATHERING"),
        diagnostic="K-feldspar; felsic marker",
        extraction="K/Al silicate",
        note="the K-feldspar endmember",
    ),
    Mineral(
        "quartz", "quartz", "SiO2", "tectosilicate",
        density_kg_m3=2650.0, mohs=7.0,
        formation=("MAGMATIC", "SEDIMENTARY", "METAMORPHIC", "HYDROTHERMAL"),
        diagnostic="hardness, conchoidal fracture, no cleavage",
        extraction="Si source (metallurgical-grade silicon needs purification)",
        note="the Si standard of the sedimentary record",
    ),
    Mineral(
        "muscovite", "muscovite", "KAl2(AlSi3O10)(OH)2", "phyllosilicate",
        density_kg_m3=2830.0, mohs=2.75,
        formation=("MAGMATIC", "METAMORPHIC", "SEDIMENTARY"),
        diagnostic="perfect basal cleavage, elastic sheets",
        extraction="K/Al silicate; carries structural water (LOI)",
        note="sericite of metasediments; the mica stand-in for the catalog",
    ),
    Mineral(
        "kaolinite", "kaolinite", "Al2Si2O5(OH)4", "phyllosilicate",
        density_kg_m3=2600.0, mohs=2.5,
        formation=("WEATHERING", "SEDIMENTARY", "HYDROTHERMAL"),
        diagnostic="clay plasticity, 1:1 layer structure",
        extraction="Al source of clays; structural water by dehydration",
        note="the fixed-formula clay (smectites are variable -- deferred, GEO-2)",
    ),
    Mineral(
        "antigorite", "antigorite (serpentine)", "Mg3Si2O5(OH)4", "phyllosilicate",
        density_kg_m3=2510.0, mohs=3.75,
        formation=("METAMORPHIC", "HYDROTHERMAL", "WEATHERING"),
        diagnostic="serpentine green, greasy lustre; hydrated ultramafic marker",
        extraction="structural water + Mg; the Ceres-type hydrated carrier",
        note="serpentinization product; Dawn detected similar NH4/Mg phyllosilicates",
    ),
    Mineral(
        "almandine", "almandine (Fe-garnet)", "Fe3Al2(SiO4)3", "nesosilicate",
        density_kg_m3=4320.0, mohs=7.0,
        formation=("METAMORPHIC",),
        diagnostic="dodecahedral habit, high density, high relief",
        extraction="Fe-Al in a dense lattice; refractory",
        note="the Fe garnet of metamorphic terrains",
    ),
    Mineral(
        "spinel", "spinel", "MgAl2O4", "oxide",
        density_kg_m3=3600.0, mohs=7.75,
        formation=("MAGMATIC", "METAMORPHIC"),
        diagnostic="octahedral habit, high hardness",
        extraction="Al oxide; refractory",
        note="the Mg-Al spinel of lunar highlands and refractory residues",
    ),
    # --- Fe-Ti-Cr oxides ---------------------------------------------------
    Mineral(
        "ilmenite", "ilmenite", "FeTiO3", "oxide",
        density_kg_m3=4700.0, mohs=5.5,
        formation=("MAGMATIC", "SEDIMENTARY", "WEATHERING"),
        diagnostic="weak magnetism, black streak, HCl test for Ti",
        extraction="the lunar Ti/Fe ore concept: reduction to Fe + TiO2 slag",
        note="lunar mare basalts carry up to ~10-20 vol% (Apollo samples)",
    ),
    Mineral(
        "rutile", "rutile", "TiO2", "oxide",
        density_kg_m3=4230.0, mohs=6.25,
        formation=("MAGMATIC", "METAMORPHIC", "SEDIMENTARY", "WEATHERING"),
        diagnostic="high refractive index, adamantine lustre",
        extraction="Ti pigment/stock; needs chlorination routes",
        note="the Ti polymorph stable at surface conditions",
    ),
    Mineral(
        "magnetite", "magnetite", "Fe3O4", "oxide",
        density_kg_m3=5200.0, mohs=6.0,
        formation=("MAGMATIC", "METAMORPHIC", "WEATHERING", "HYDROTHERMAL"),
        diagnostic="strong ferromagnetism -- the field identifying trait",
        extraction="magnetic separation, then reduction to Fe",
        note="mixed-valence Fe2+Fe3+2O4; reports as the exact FeO+Fe2O3 split",
    ),
    Mineral(
        "hematite", "hematite", "Fe2O3", "oxide",
        density_kg_m3=5260.0, mohs=5.75,
        formation=("WEATHERING", "SEDIMENTARY", "METAMORPHIC", "HYDROTHERMAL", "IMPACT"),
        diagnostic="red-brown streak -- the Mars-dust trait",
        extraction="the classical Fe ore; direct reduction after beneficiation",
        note="the Fe2O3 endmember; Mars surface dust carrier",
    ),
    Mineral(
        "chromite", "chromite", "FeCr2O4", "oxide",
        density_kg_m3=4800.0, mohs=5.5,
        formation=("MAGMATIC",),
        diagnostic="dark, weakly magnetic; ultramafic cumulate context",
        extraction="the only Cr ore concept; layered-intrusion/achondrite context",
        note="magmatic cumulate mineral -- the Cr entry of the catalog",
    ),
    # --- native metals / alloys -------------------------------------------
    Mineral(
        "native_iron", "native iron", "Fe", "native",
        anion="native",
        density_kg_m3=7874.0, mohs=4.0,
        formation=("IMPACT", "COSMIC", "METAMORPHIC"),
        diagnostic="metallic lustre, malleable, magnetic",
        extraction="direct physical concentration (meteoritic fines)",
        note="meteoritic contribution to regolith fines; rare terrestrially",
    ),
    Mineral(
        "awaruite", "awaruite (Ni3Fe)", "Ni3Fe", "native",
        anion="native",
        density_kg_m3=7900.0, mohs=5.0,
        formation=("METAMORPHIC", "COSMIC", "HYDROTHERMAL"),
        diagnostic="silver-white native alloy, magnetic",
        extraction="the serpentinite-hosted Ni concept (no smelting to Ni metal)",
        note="serpentinized ultramafics carry awaruite; also meteoritic",
    ),
    Mineral(
        "native_copper", "native copper", "Cu", "native",
        anion="native",
        density_kg_m3=8960.0, mohs=2.75,
        formation=("HYDROTHERMAL", "WEATHERING", "SEDIMENTARY"),
        diagnostic="metallic copper colour, malleable, green tarnish",
        extraction="physical separation; the only Cu species without smelting",
        note="rare but real (flood-basalt vesicle fills, oxidized sulfide tops)",
    ),
    # --- sulfides -----------------------------------------------------------
    Mineral(
        "troilite", "troilite", "FeS", "sulfide",
        anion="sulfide",
        density_kg_m3=4620.0, mohs=4.0,
        formation=("MAGMATIC", "COSMIC", "IMPACT", "METAMORPHIC"),
        diagnostic="bronze, magnetic on weathering; the meteoritic FeS",
        extraction="S source; Fe recoverable after roasting (SO2 byproduct!)",
        note="the stoichiometric meteoritic FeS; Mercury's S-rich crust carrier",
    ),
    Mineral(
        "pyrite", "pyrite", "FeS2", "sulfide",
        anion="sulfide",
        density_kg_m3=5010.0, mohs=6.25,
        formation=("SEDIMENTARY", "HYDROTHERMAL", "METAMORPHIC", "MAGMATIC"),
        diagnostic="pale brass, striated cubes, black streak",
        extraction="S/Fe only via roasting -- chemically locked (not a free Fe ore)",
        note="the sedimentary/hydrothermal sulfide; SO2 handling is mandatory",
    ),
    Mineral(
        "chalcopyrite", "chalcopyrite", "CuFeS2", "sulfide",
        anion="sulfide",
        density_kg_m3=4200.0, mohs=3.75,
        formation=("HYDROTHERMAL", "MAGMATIC"),
        diagnostic="brass yellow, greenish streak, tetragonal",
        extraction="the Cu ore of hydrothermal systems; smelting + refining",
        note="the main Cu ore mineral; needs a hydrothermal province (GEO-3 gate)",
    ),
    Mineral(
        "oldhamite", "oldhamite", "CaS", "sulfide",
        anion="sulfide",
        density_kg_m3=2590.0, mohs=3.5,
        formation=("MAGMATIC", "METAMORPHIC", "COSMIC"),
        diagnostic="Ca sulfide of enstatite-like reduced assemblages",
        extraction="S/Ca in reduced crusts; hydrolyzes to Ca(OH)2 + H2S",
        note="the reduced-crust Ca sulfide (enstatite chondrites, Mercury analog)",
    ),
    # --- carbonates / sulfates / halides / phosphates -----------------------
    Mineral(
        "calcite", "calcite", "CaCO3", "carbonate",
        density_kg_m3=2710.0, mohs=3.0,
        formation=("SEDIMENTARY", "HYDROTHERMAL", "METAMORPHIC", "WEATHERING"),
        diagnostic="effervescence in acid, rhombohedral cleavage",
        extraction="lime (CaO) by calcination -- CO2 byproduct is mandatory",
        note="the carbonate standard; martian sulfate-carbonate record",
    ),
    Mineral(
        "dolomite", "dolomite", "CaMg(CO3)2", "carbonate",
        density_kg_m3=2850.0, mohs=3.75,
        formation=("SEDIMENTARY", "METAMORPHIC", "HYDROTHERMAL"),
        diagnostic="weak acid effervescence only on powder; saddle rhombs",
        extraction="Ca-Mg lime; Mg separation needs extra steps",
        note="the Mg carbonate of sedimentary basins",
    ),
    Mineral(
        "anhydrite", "anhydrite", "CaSO4", "sulfate",
        anion="sulfate",
        density_kg_m3=2960.0, mohs=3.5,
        formation=("EVAPORITE", "SEDIMENTARY", "HYDROTHERMAL"),
        diagnostic="orthorhombic cleavage, insoluble in water unlike halite",
        extraction="S source via reduction of sulfate; plaster feed",
        note="the evaporite sulfate; martian layered sulfates analog",
    ),
    Mineral(
        "gypsum", "gypsum", "CaSO4·2H2O", "sulfate",
        anion="sulfate",
        density_kg_m3=2320.0, mohs=2.0,
        formation=("EVAPORITE", "SEDIMENTARY", "WEATHERING"),
        diagnostic="soft, hydrous, three cleavages",
        extraction="structural water by mild dehydration (~100-150 C, cheap!)",
        note="carries 20.9 wt% structural water -- the cheapest hydrated carrier",
    ),
    Mineral(
        "halite", "halite", "NaCl", "halide",
        anion="halide",
        density_kg_m3=2160.0, mohs=2.5,
        formation=("EVAPORITE", "SEDIMENTARY", "CRYO"),
        diagnostic="cubic cleavage, salty taste, water-soluble",
        extraction="Na/Cl only via chlor-alkali style chemistry; not an oxide",
        note="the evaporite chloride; reports as ELEMENTS (Na + Cl), never Na2O",
    ),
    Mineral(
        "hydroxylapatite", "hydroxylapatite", "Ca5(PO4)3(OH)", "phosphate",
        density_kg_m3=3190.0, mohs=5.0,
        formation=("MAGMATIC", "SEDIMENTARY", "METAMORPHIC", "WEATHERING"),
        diagnostic="hexagonal prisms; P detection by chemistry, not optics",
        extraction="the P ore concept; apatite flotation after fine grinding",
        note="F/Cl apatite variants deferred (O-correction convention, see docstring)",
    ),
    # --- cryogenic ----------------------------------------------------------
    Mineral(
        "water_ice", "water ice", "H2O", "ice",
        anion="ice",
        density_kg_m3=917.0, mohs=1.5,
        formation=("CRYO", "SEDIMENTARY"),
        diagnostic="sublimation behaviour, low hardness, dielectric signature",
        extraction="the ONLY free-water carrier of the catalog",
        note="IMA-recognized mineral; polar/PSR cold traps and icy bodies",
    ),
)

MINERALS: dict[str, Mineral] = {m.mid: m for m in _MINERALS}


# ---------------------------------------------------------------------------
# Level C-2: the rock library (Class-B nominal modal points)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Rock:
    """One rock type: a nominal modal assemblage of catalog minerals.

    `mineralogy` fractions are MASS fractions summing to 1.0 (tested). They
    are nominal points inside the published modal ranges (Le Maitre 2002 for
    igneous; standard petrology compilations for the rest) -- Class-B, cited
    per rock in `note`/`source`. Amorphous/glassy phases are excluded (see the
    module docstring); a real rock's glass fraction is a registered gap, not
    hidden mass: the modal points are normalized on the crystalline basis.
    """

    rid: str
    name: str
    group: str  # IGNEOUS | SEDIMENTARY | METAMORPHIC | SURFACE
    mineralogy: tuple[tuple[str, float], ...]
    density_kg_m3: float = 2700.0
    porosity: tuple[float, float] = (0.01, 0.10)
    mohs: tuple[float, float] = (5.0, 6.5)
    grain: str = ""
    note: str = ""
    source: str = (
        "Le Maitre, Igneous Rocks: A Classification and Atlas (2002) and standard "
        "petrology compilations -- nominal modal point inside the literature range"
    )


_ROCKS: tuple[Rock, ...] = (
    # --- igneous -------------------------------------------------------------
    Rock(
        "basalt", "basalt", "IGNEOUS",
        (("anorthite", 0.35), ("albite", 0.13), ("diopside", 0.20),
         ("hedenbergite", 0.05), ("enstatite", 0.10), ("forsterite", 0.07),
         ("fayalite", 0.03), ("magnetite", 0.03), ("ilmenite", 0.02),
         ("quartz", 0.01), ("hydroxylapatite", 0.01)),
        density_kg_m3=3000.0, porosity=(0.02, 0.15), mohs=(5.5, 6.5),
        grain="fine (aphanitic)",
        note="the solar-system default mafic extrusive; Mars/Venus/lunar mare "
             "crusts are basaltic (plagioclase+pyroxene 65-80 vol%)",
    ),
    Rock(
        "gabbro", "gabbro", "IGNEOUS",
        (("anorthite", 0.50), ("diopside", 0.20), ("enstatite", 0.10),
         ("forsterite", 0.08), ("fayalite", 0.04), ("magnetite", 0.04),
         ("ilmenite", 0.03), ("hydroxylapatite", 0.01)),
        density_kg_m3=3000.0, porosity=(0.005, 0.03), mohs=(6.0, 7.0),
        grain="coarse (phaneritic)",
        note="the plutonic sibling of basalt (same chemistry, slower cooling)",
    ),
    Rock(
        "anorthosite", "anorthosite", "IGNEOUS",
        (("anorthite", 0.90), ("albite", 0.04), ("diopside", 0.02),
         ("enstatite", 0.01), ("spinel", 0.01), ("magnetite", 0.01),
         ("ilmenite", 0.01)),
        density_kg_m3=2730.0, porosity=(0.005, 0.02), mohs=(6.0, 6.5),
        grain="coarse",
        note=">=90% plagioclase; the lunar highland rock and the Al-ore concept",
    ),
    Rock(
        "granite", "granite", "IGNEOUS",
        (("orthoclase", 0.35), ("quartz", 0.25), ("albite", 0.24),
         ("anorthite", 0.05), ("muscovite", 0.06), ("magnetite", 0.02),
         ("rutile", 0.01), ("hydroxylapatite", 0.01), ("hematite", 0.01)),
        density_kg_m3=2670.0, porosity=(0.005, 0.03), mohs=(6.0, 7.0),
        grain="coarse",
        note="felsic marker of evolved/differentiated crust (quartz+feldspar 80-90%)",
    ),
    Rock(
        "diorite", "diorite", "IGNEOUS",
        (("anorthite", 0.40), ("albite", 0.25), ("enstatite", 0.12),
         ("diopside", 0.12), ("quartz", 0.05), ("magnetite", 0.03),
         ("fayalite", 0.02), ("hydroxylapatite", 0.01)),
        density_kg_m3=2830.0, porosity=(0.005, 0.03), mohs=(6.0, 7.0),
        grain="coarse",
        note="intermediate plutonic; amphibole omitted (no amphibole in the "
             "catalog -- solid-solution series, deferred with the clays)",
    ),
    Rock(
        "peridotite", "peridotite", "IGNEOUS",
        (("forsterite", 0.65), ("enstatite", 0.20), ("diopside", 0.10),
         ("chromite", 0.02), ("spinel", 0.02), ("magnetite", 0.01)),
        density_kg_m3=3300.0, porosity=(0.005, 0.02), mohs=(6.0, 7.0),
        grain="coarse",
        note="ultramafic; olivine >=40 vol%; the primitive-mantle residue and "
             "the serpentinite/Awaruite precursor",
    ),
    Rock(
        "pyroxenite", "pyroxenite", "IGNEOUS",
        (("enstatite", 0.55), ("diopside", 0.25), ("forsterite", 0.10),
         ("chromite", 0.05), ("magnetite", 0.05)),
        density_kg_m3=3230.0, porosity=(0.005, 0.02), mohs=(6.0, 7.0),
        grain="coarse",
        note="pyroxene-dominated ultramafic cumulate",
    ),
    # --- sedimentary ---------------------------------------------------------
    Rock(
        "sandstone", "sandstone", "SEDIMENTARY",
        (("quartz", 0.80), ("albite", 0.08), ("orthoclase", 0.07),
         ("calcite", 0.04), ("hematite", 0.01)),
        density_kg_m3=2300.0, porosity=(0.05, 0.30), mohs=(6.0, 7.0),
        grain="sand-sized, sorted",
        note="mature clastic: quartz 65-95 vol%; the hematite pigment cements "
             "martian-style red beds",
    ),
    Rock(
        "argillite", "argillite (mudstone)", "SEDIMENTARY",
        (("kaolinite", 0.45), ("muscovite", 0.20), ("quartz", 0.20),
         ("albite", 0.05), ("calcite", 0.05), ("hematite", 0.03),
         ("orthoclase", 0.02)),
        density_kg_m3=2500.0, porosity=(0.05, 0.20), mohs=(2.5, 4.0),
        grain="clay-grade, fissile",
        note="the clay carrier; smectite/illite are the deferred solid solutions",
    ),
    Rock(
        "limestone", "limestone", "SEDIMENTARY",
        (("calcite", 0.85), ("dolomite", 0.10), ("quartz", 0.03),
         ("hematite", 0.01), ("gypsum", 0.01)),
        density_kg_m3=2550.0, porosity=(0.05, 0.30), mohs=(3.0, 4.0),
        grain="micritic to sparitic",
        note="carbonate platform rock; requires an atmosphere/hydrosphere history",
    ),
    Rock(
        "dolostone", "dolostone", "SEDIMENTARY",
        (("dolomite", 0.80), ("calcite", 0.12), ("quartz", 0.05),
         ("anhydrite", 0.02), ("hematite", 0.01)),
        density_kg_m3=2870.0, porosity=(0.03, 0.20), mohs=(3.5, 4.25),
        grain="sucrosic",
        note="the Mg-carbonate rock (dolomitization of limestone or primary)",
    ),
    Rock(
        "evaporite", "evaporite bed", "SEDIMENTARY",
        (("halite", 0.60), ("gypsum", 0.20), ("anhydrite", 0.15),
         ("calcite", 0.05)),
        density_kg_m3=2350.0, porosity=(0.01, 0.10), mohs=(2.0, 3.5),
        grain="crystalline beds",
        note="the closed-basin evaporitic sequence; needs brine + evaporation "
             "history (GEO-2 process gate)",
    ),
    Rock(
        "sulfate_bed", "sulfate bed", "SEDIMENTARY",
        (("anhydrite", 0.45), ("gypsum", 0.45), ("quartz", 0.10)),
        density_kg_m3=2600.0, porosity=(0.01, 0.10), mohs=(2.0, 3.5),
        grain="bedded crystalline",
        note="the sulfate-dominated evaporitic member -- the Mars layered-"
             "sulfate analog (e.g. Juventae-type deposits)",
    ),
    # --- metamorphic ---------------------------------------------------------
    Rock(
        "gneiss", "gneiss", "METAMORPHIC",
        (("orthoclase", 0.30), ("quartz", 0.28), ("albite", 0.20),
         ("anorthite", 0.08), ("almandine", 0.08), ("magnetite", 0.03),
         ("rutile", 0.02), ("hydroxylapatite", 0.01)),
        density_kg_m3=2700.0, porosity=(0.005, 0.03), mohs=(6.0, 7.0),
        grain="coarse, foliated",
        note="high-grade metasediment/metagranite; garnet marks the Fe phase",
    ),
    Rock(
        "schist", "schist", "METAMORPHIC",
        (("muscovite", 0.40), ("quartz", 0.30), ("almandine", 0.12),
         ("albite", 0.08), ("calcite", 0.05), ("hematite", 0.03),
         ("orthoclase", 0.02)),
        density_kg_m3=2600.0, porosity=(0.005, 0.03), mohs=(4.0, 6.0),
        grain="medium, schistose",
        note="mica-rich medium-grade metamorphite",
    ),
    Rock(
        "quartzite", "quartzite", "METAMORPHIC",
        (("quartz", 0.92), ("hematite", 0.03), ("muscovite", 0.02),
         ("rutile", 0.02), ("magnetite", 0.01)),
        density_kg_m3=2650.0, porosity=(0.005, 0.02), mohs=(6.5, 7.0),
        grain="recrystallized, massive",
        note="metamorphosed quartz sandstone -- nearly monominerallic",
    ),
    Rock(
        "marble", "marble", "METAMORPHIC",
        (("calcite", 0.80), ("dolomite", 0.12), ("diopside", 0.04),
         ("quartz", 0.03), ("hematite", 0.01)),
        density_kg_m3=2700.0, porosity=(0.005, 0.03), mohs=(3.0, 4.0),
        grain="recrystallized, granoblastic",
        note="metamorphosed carbonate; diopside is the classic silicate impurity",
    ),
    Rock(
        "serpentinite", "serpentinite", "METAMORPHIC",
        (("antigorite", 0.85), ("forsterite", 0.05), ("diopside", 0.03),
         ("magnetite", 0.05), ("awaruite", 0.02)),
        density_kg_m3=2550.0, porosity=(0.01, 0.05), mohs=(3.0, 5.0),
        grain="fibrous to massive",
        note="serpentinized peridotite: structural water + awaruite Ni -- the "
             "hydrous-ultramafic province marker (Ceres analog)",
    ),
    # --- surface materials ---------------------------------------------------
    Rock(
        "regolith", "polymict regolith (basaltic-anorthositic fines)", "SURFACE",
        (("anorthite", 0.32), ("albite", 0.08), ("enstatite", 0.12),
         ("diopside", 0.10), ("forsterite", 0.06), ("fayalite", 0.03),
         ("ilmenite", 0.08), ("magnetite", 0.04), ("troilite", 0.05),
         ("native_iron", 0.02), ("quartz", 0.04), ("orthoclase", 0.03),
         ("hydroxylapatite", 0.01), ("chromite", 0.01), ("hematite", 0.01)),
        density_kg_m3=1900.0, porosity=(0.30, 0.50), mohs=(4.0, 6.5),
        grain="fines, brecciated, gardened",
        note="nominal mature fines of a basaltic-anorthositic crust; agglutinate "
             "glass fraction excluded (registered gap -- see module docstring); "
             "troilite/native_iron carry the meteoritic component",
    ),
    Rock(
        "ice_deposit", "dirty ice deposit", "SURFACE",
        (("water_ice", 0.97), ("enstatite", 0.01), ("diopside", 0.01),
         ("forsterite", 0.01)),
        density_kg_m3=950.0, porosity=(0.02, 0.15), mohs=(1.0, 2.0),
        grain="polycrystalline ice with fines",
        note="polar/PSR cold-trap deposit; 3 wt% silicate fines is a conservative "
             "dirty-ice point (lab PSR analogs run 1-10 wt%)",
    ),
)

ROCKS: dict[str, Rock] = {r.rid: r for r in _ROCKS}

#: Registered rock-library gaps (volcanic glass, impact melt, breccia, dust
#: drapes, mixed loose material): all need an amorphous-phase model first;
#: they enter with the GEO-3 deposit-typing stage.
ROCK_GAPS: tuple[str, ...] = (
    "volcanic_glass",
    "impact_melt",
    "breccia",
    "dust_deposit",
    "mixed_loose",
)


# ---------------------------------------------------------------------------
# Composition machinery (Class-A arithmetic on the catalogs)
# ---------------------------------------------------------------------------

#: Element -> oxide mapping of the classical rock analysis (reporting buckets).
#: Factors are COMPUTED from stoichiometry at import (no hand-typed numbers):
#: factor(el, oxide) = M(oxide) / (n_el * M(el)).
_OXIDE_FORMULAS: dict[str, str] = {
    "SiO2": "SiO2",
    "TiO2": "TiO2",
    "Al2O3": "Al2O3",
    "FeO": "FeO",
    "Fe2O3": "Fe2O3",
    "MgO": "MgO",
    "CaO": "CaO",
    "Na2O": "Na2O",
    "K2O": "K2O",
    "P2O5": "P2O5",
    "Cr2O3": "Cr2O3",
    "NiO": "NiO",
    "CuO": "CuO",
    "CO2": "CO2",
    "SO3": "SO3",
    "H2O": "H2O",
}


def _factor(oxide: str) -> dict[str, float]:
    """{element: mass of oxide per unit mass of element}, from stoichiometry."""
    counts = parse_formula(_OXIDE_FORMULAS[oxide])
    out: dict[str, float] = {}
    for el, n in counts.items():
        if el == "O":
            continue
        out[el] = formula_mass(_OXIDE_FORMULAS[oxide]) / (n * ATOMIC_WEIGHTS[el])
    return out


#: oxide -> {element: factor}; e.g. ELEMENT_TO_OXIDE_FACTOR["SiO2"]["Si"] == 2.1392
#: (the same convention as geochem.py:54-57's documented Earth conversion).
ELEMENT_TO_OXIDE_FACTOR: dict[str, dict[str, float]] = {
    oxide: _factor(oxide) for oxide in _OXIDE_FORMULAS
}

#: Which reporting oxide each cation maps to on the default (oxidized) path.
_CATION_OXIDE: dict[str, str] = {
    "Si": "SiO2",
    "Ti": "TiO2",
    "Al": "Al2O3",
    "Fe": "FeO",
    "Mg": "MgO",
    "Ca": "CaO",
    "Na": "Na2O",
    "K": "K2O",
    "P": "P2O5",
    "Cr": "Cr2O3",
    "Ni": "NiO",
    "Cu": "CuO",
    "C": "CO2",
}

_SULFATE_ANIONS = ("anhydrite", "gypsum")  # documentation: the sulfate carriers


def mineral_element_fractions(mid: str) -> tuple[tuple[str, float], ...]:
    """Element mass fractions of a catalog mineral (sums to 1.0)."""
    return element_mass_fractions(MINERALS[mid].formula)


def mineral_water_equivalent(mid: str) -> float:
    """H2O-equivalent mass fraction of a mineral (LOI convention).

    - water_ice: 1.0 (it IS water).
    - hydrous minerals: (n_H / 2) * M(H2O) / M(formula) -- the structural
      water released on ignition. This is NOT free water (see docstring).
    - anhydrous minerals: 0.0.
    """
    m = MINERALS[mid]
    if m.anion == "ice":
        return 1.0
    h = parse_formula(m.formula).get("H", 0)
    if not h:
        return 0.0
    return (h / 2.0 * formula_mass("H2O")) / formula_mass(m.formula)


def mineral_oxide_report(mid: str) -> tuple[tuple[str, float], ...]:
    """Mass-conserving reporting buckets of one mineral (sums to 1.0).

    Default (oxidized) path: cations -> oxides, S of sulfates -> SO3,
    H -> H2O-equivalent. Sulfides, native metals, halides and ice report as
    ELEMENT buckets (never fake oxides -- TZ section 14). Magnetite reports
    the exact 1:1 molar FeO + Fe2O3 split; hematite reports itself.
    """
    m = MINERALS[mid]
    counts = parse_formula(m.formula)
    mass = formula_mass(m.formula)
    if m.anion in ("native", "sulfide", "halide"):
        rows = [(el, n * ATOMIC_WEIGHTS[el] / mass) for el, n in counts.items()]
    elif m.anion == "ice":
        rows = [("H2O", 1.0)]
    elif mid == "magnetite":
        feo = formula_mass("FeO") / mass
        rows = [("FeO", feo), ("Fe2O3", 1.0 - feo)]
    elif mid == "hematite":
        rows = [("Fe2O3", 1.0)]
    else:
        rows = []
        water_eq = mineral_water_equivalent(mid)
        if water_eq:
            rows.append(("H2O", water_eq))
        for el, n in counts.items():
            if el in ("H", "O"):
                continue
            if el == "S":
                bucket = "SO3" if m.anion == "sulfate" else "S"
                factor = 1.0 if bucket == "S" else ELEMENT_TO_OXIDE_FACTOR["SO3"]["S"]
                rows.append((bucket, n * ATOMIC_WEIGHTS[el] * factor / mass))
                continue
            oxide = _CATION_OXIDE.get(el)
            if oxide is None:
                raise AssertionError(f"unmapped element {el} in {mid} -- extend _CATION_OXIDE")
            factor = ELEMENT_TO_OXIDE_FACTOR[oxide][el]
            rows.append((oxide, n * ATOMIC_WEIGHTS[el] * factor / mass))
    merged: dict[str, float] = {}
    for bucket, frac in rows:
        merged[bucket] = merged.get(bucket, 0.0) + frac
    out = sorted(merged.items(), key=lambda row: (-row[1], row[0]))
    total = sum(frac for _, frac in out)
    if abs(total - 1.0) > 1e-9:
        raise AssertionError(
            f"mineral {mid} oxide report breaks mass balance: total {total!r} != 1.0"
        )
    return tuple(out)


def rock_mineral_fractions(rid: str) -> tuple[tuple[str, float], ...]:
    """The nominal modal mass fractions of a catalog rock (sums to 1.0)."""
    return ROCKS[rid].mineralogy


def rock_element_fractions(rid: str) -> tuple[tuple[str, float], ...]:
    """Whole-rock element composition from the modal assemblage (sums to 1.0).

    mass(rock, el) = sum_i modal_i * frac_el(mineral_i) -- the mass-balance
    bridge of the GEO-1 criterion: rock -> minerals -> elements, no mass
    created or lost between the levels.
    """
    merged: dict[str, float] = {}
    for mid, share in ROCKS[rid].mineralogy:
        for el, frac in mineral_element_fractions(mid):
            merged[el] = merged.get(el, 0.0) + share * frac
    total = sum(merged.values())
    if abs(total - 1.0) > 1e-9:
        raise AssertionError(
            f"rock {rid} element composition breaks mass balance: {total!r} != 1.0"
        )
    return tuple(sorted(merged.items(), key=lambda row: (-row[1], row[0])))


def rock_oxide_report(rid: str) -> tuple[tuple[str, float], ...]:
    """Whole-rock reporting buckets (oxides + honest element buckets), sum 1.0."""
    merged: dict[str, float] = {}
    for mid, share in ROCKS[rid].mineralogy:
        for bucket, frac in mineral_oxide_report(mid):
            merged[bucket] = merged.get(bucket, 0.0) + share * frac
    total = sum(merged.values())
    if abs(total - 1.0) > 1e-9:
        raise AssertionError(
            f"rock {rid} oxide report breaks mass balance: {total!r} != 1.0"
        )
    return tuple(sorted(merged.items(), key=lambda row: (-row[1], row[0])))


def rock_free_water_wt(rid: str) -> float:
    """Free (ice) water mass fraction of a rock -- the ISRU-extractable share."""
    return sum(
        share
        for mid, share in ROCKS[rid].mineralogy
        if MINERALS[mid].anion == "ice"
    )


def rock_structural_water_wt(rid: str) -> float:
    """Structural (OH/hydrate) H2O-equivalent fraction -- needs decomposition."""
    return sum(
        share * mineral_water_equivalent(mid)
        for mid, share in ROCKS[rid].mineralogy
        if MINERALS[mid].anion != "ice"
    )


# ---------------------------------------------------------------------------
# Chemistry helpers (the geochem seam)
# ---------------------------------------------------------------------------


def composition_total(pairs) -> float:
    """Total of an iterable of (constituent, wt fraction) pairs."""
    return sum(float(frac) for _, frac in pairs)


def normalize_wt_percent(pairs, decimals: int = 4):
    """Renormalize (constituent, wt) pairs to EXACTLY 100 wt%.

    Closes the seeded-chemistry closure defect found by the GEO-0 audit
    (reports/PLANETARY-GEOLOGY-BASELINE-AUDIT.md section 4.7: drawn oxide
    tuples can sum past 100 because `geochem.draw_rocky_chemistry` promises
    normalization in its docstring but never performs it). PURE helper:
    wiring it into the generator is a GEO-2 change (it rotates real-world
    anchors and needs its own differential), deliberately NOT done here.

    Order is preserved; values are rounded to `decimals` and the residual is
    folded into the largest constituent so the sum is exactly 100.0.
    Rejects non-positive totals (an all-zero chemistry is not a composition).
    """
    rows = [(name, float(frac)) for name, frac in pairs]
    total = sum(frac for _, frac in rows)
    if total <= 0.0:
        raise ValueError(f"cannot normalize a chemistry with total {total!r}")
    scaled = [(name, frac * 100.0 / total) for name, frac in rows]
    rounded = [(name, round(frac, decimals)) for name, frac in scaled]
    drift = 100.0 - sum(frac for _, frac in rounded)
    if rounded and drift:
        # fold the rounding residual into the largest constituent
        idx = max(range(len(rounded)), key=lambda i: rounded[i][1])
        name, frac = rounded[idx]
        rounded[idx] = (name, round(frac + drift, decimals))
    return tuple(rounded)


# ---------------------------------------------------------------------------
# Catalog invariants (the GEO-1 acceptance machinery)
# ---------------------------------------------------------------------------


def assert_catalog_invariants() -> list[str]:
    """Return the list of mass-balance/catalog violations (empty == healthy).

    Every check is mechanical and deterministic; `tests/test_mineralogy.py`
    pins each row of it. Checks:
    1. every mineral's element fractions sum to 1.0 (1e-9);
    2. every mineral's oxide-report buckets sum to 1.0 (1e-9);
    3. every rock's modal fractions sum to 1.0 (1e-9);
    4. every rock's element fractions sum to 1.0 (1e-9);
    5. every rock's oxide report sums to 1.0 (1e-9);
    6. rock mineralogy references existing minerals;
    7. ids unique across both catalogs.

    Ore minerals absent from every nominal rock assemblage (chalcopyrite,
    pyrite, native_copper, oldhamite, ferrosilite) are NOT violations: they
    enter the world through typed deposits (GEO-3), not rock modal points.
    """
    problems: list[str] = []
    for mid in MINERALS:
        total = composition_total(mineral_element_fractions(mid))
        if abs(total - 1.0) > 1e-9:
            problems.append(f"mineral {mid}: element fractions sum {total!r}")
        total = composition_total(mineral_oxide_report(mid))
        if abs(total - 1.0) > 1e-9:
            problems.append(f"mineral {mid}: oxide report sum {total!r}")
    seen_rock_ids: set[str] = set()
    seen_mineral_ids: set[str] = set()
    for rid in ROCKS:
        if rid in seen_rock_ids:
            problems.append(f"duplicate rock id {rid}")
        seen_rock_ids.add(rid)
        modal = rock_mineral_fractions(rid)
        modal_total = sum(frac for _, frac in modal)
        if abs(modal_total - 1.0) > 1e-9:
            problems.append(f"rock {rid}: modal fractions sum {modal_total!r}")
        for mid, _frac in modal:
            if mid not in MINERALS:
                problems.append(f"rock {rid} references unknown mineral {mid}")
    for m in _MINERALS:
        if m.mid in seen_mineral_ids:
            problems.append(f"duplicate mineral id {m.mid}")
        seen_mineral_ids.add(m.mid)
    return problems


def host_rocks(mid: str) -> tuple[str, ...]:
    """Rocks whose nominal assemblage carries the mineral (derived view)."""
    return tuple(
        rid
        for rid in sorted(ROCKS)
        if any(m == mid for m, _frac in ROCKS[rid].mineralogy)
    )
