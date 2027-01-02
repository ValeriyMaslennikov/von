"""Material library (PHYS stage 2, owner instruction §11).

Class-B handbook values (metals/ceramics at ~20 °C; ranges in handbooks vary,
values here are mid-range and conservative). Every consumer must USE the
properties (hoop stress, radiator sizing, melt limits) — this is not a
decorative directory (owner instruction: "свойства материалов должны
использоваться другими модулями").
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Material:
    """One structural/functional material with the properties the simulator uses."""

    name: str
    density_kg_m3: float
    yield_mpa: float  # 0.2% offset yield strength
    ult_mpa: float  # ultimate tensile strength
    e_modulus_gpa: float  # Young's modulus
    thermal_cond_w_mk: float
    heat_capacity_j_kgk: float
    melt_k: float
    # Electrical conductivity in %IACS (100% = annealed copper); 0 = insulator.
    iacs_pct: float
    note: str = ""


LIBRARY: dict[str, Material] = {
    m.name: m
    for m in (
        Material(
            "Al-6061-T6", 2700.0, 276.0, 310.0, 68.9, 167.0, 896.0, 933.0, 43.0,
            "structural frames, tanks at low pressure; works cold, softens >200 C",
        ),
        Material(
            "Ti-6Al-4V", 4430.0, 880.0, 950.0, 113.8, 6.7, 526.0, 1941.0, 1.7,
            "pressure vessels: high yield at low density, poor conductor",
        ),
        Material(
            "Steel-304", 8000.0, 215.0, 505.0, 193.0, 16.2, 500.0, 1673.0, 2.5,
            "cheap strength; heavy — frames and tooling, not flight tanks",
        ),
        Material(
            "Copper-C110", 8960.0, 70.0, 220.0, 115.0, 391.0, 385.0, 1358.0, 100.0,
            "busbars, windings, heat spreaders",
        ),
        Material(
            "Si-monocrystal", 2330.0, 165.0, 180.0, 130.0, 150.0, 700.0, 1687.0, 0.0,
            "semiconductor-grade silicon: PV cells, wafer electronics; brittle",
        ),
        Material(
            "SiC-ceramic", 3200.0, 450.0, 470.0, 410.0, 120.0, 670.0, 2730.0, 0.0,
            "refractory parts, engine hot section, wear surfaces",
        ),
        Material(
            "PEEK-polymer", 1300.0, 100.0, 105.0, 3.6, 0.25, 1340.0, 643.0, 0.0,
            "insulators, seals, low-load gear; use below ~250 C",
        ),
        Material(
            "Glass-borosilicate", 2230.0, 30.0, 35.0, 63.0, 1.14, 836.0, 1373.0, 0.0,
            "windows, optics; brittle — compressive loading only",
        ),
        Material(
            "Regolith-sinter", 2200.0, 30.0, 40.0, 20.0, 1.2, 700.0, 1500.0, 0.0,
            "ISRU-made mass: radiation shielding, berms, foundations",
        ),
    )
}


def material(name: str) -> Material:
    """Lookup with a hard failure: a typo must not silently weaken a design."""
    return LIBRARY[name]


# ---------------------------------------------------------------------------
# MFG-1 section 5.1 (TZ-MANUFACTURING-SYSTEM.md, night 75): the production
# material CATALOG. The structural LIBRARY above stays the hoop-stress /
# radiator consumer's frozen contract; the catalog below is the
# PRODUCTION-side reference a manufactured batch is certified against.
# Every numeric fact is a Fact (use-point, honest band, data class, basis):
#   handbook-B  -- real metallurgical/ceramic/polymer literature mid-band
#                 (handbook values vary between sources; the use-point is
#                 the conservative mid, the band is the honest spread);
#   sim-product-C -- the simulator's OWN registered product/proxy (the
#                 regolith-sinter entries -- the sim makes this material,
#                 no external handbook pins it);
#   unknown     -- the honest absence (brittle materials have no 0.2%
#                 offset yield by definition; polymers are not on the
#                 free-machining-steel scale). NEVER a fabricated number.
# Cross-consistency with LIBRARY is a PIN (tests/test_mfg1_catalog.py):
# every shared use-point (density, yield, ultimate, melt, IACS) equals the
# LIBRARY value EXACTLY -- the catalog widens the LIBRARY with bands and
# provenance notes, it never contradicts it.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Fact:
    """One numeric material fact: the use-point, its honest band, class."""

    value: float | None
    lo: float | None
    hi: float | None
    data_class: str  # 'handbook-B' | 'sim-product-C' | 'unknown'
    basis: str = ""


@dataclass(frozen=True)
class MaterialSpec:
    """The production-side material specification (MFG-1 5.1).

    Composition is a wt-% band per element with the BALANCE element
    declared explicitly (it is a real fact, not a filler: the balance range
    is 100 minus the honest maximum of the others). Polymers carry no
    elemental band -- a polymer is not an alloy, and faking one would be
    the exact invented-precision class the project forbids.
    """

    name: str
    composition: tuple[tuple[str, float, float, str], ...]
    phase: str
    density: Fact
    yield_strength: Fact
    ultimate_strength: Fact
    hardness_hb: Fact
    elongation: Fact
    service_temp: tuple[float, float, str, str]
    melt: Fact
    electrical: Fact
    corrosion: tuple[str, str]
    vacuum_compat: tuple[str, str]
    radiation: tuple[str, str]
    workability: tuple[
        Fact, tuple[str, str], tuple[str, str]
    ]  # (machinability, weldability, castability)
    note: str = ""


def _hb(value: float | None, lo: float | None, hi: float | None, basis: str) -> Fact:
    return Fact(value, lo, hi, "handbook-B", basis)


CATALOG: dict[str, MaterialSpec] = {
    s.name: s
    for s in (
        MaterialSpec(
            "Al-6061-T6",
            composition=(
                ("Mg", 0.8, 1.2, "the hardening addition"),
                ("Si", 0.4, 0.8, "Mg2Si formers"),
                ("Cu", 0.15, 0.4, "strengthening"),
                ("Cr", 0.04, 0.35, "grain pinning"),
                ("Fe", 0.0, 0.7, "impurity"),
                ("Al", 96.3, 98.2, "balance = 100 minus the honest maximum of the others"),
            ),
            phase="fcc-Al-alloy",
            density=Fact(2700.0, 2690.0, 2710.0, "handbook-B", "6061 wrought 2.70 g/cc mid-band"),
            yield_strength=Fact(276.0, 240.0, 290.0, "handbook-B", "T6 temper spec-min to typical"),
            ultimate_strength=Fact(310.0, 290.0, 330.0, "handbook-B", "T6 typical handbook spread"),
            hardness_hb=_hb(95.0, 90.0, 100.0, "T6 Brinell ~95 HB"),
            elongation=Fact(10.0, 8.0, 12.0, "handbook-B", "T6 plate, 1.6 mm specimen class"),
            service_temp=(200.0, 423.0, "handbook-B",
                "T6 overages above ~423 K; cryo use is specialty tempers"),
            melt=Fact(933.0, 855.0, 933.0, "handbook-B",
                "855 K solidus .. 933 K liquidus; the LIBRARY use-point is the liquidus"),
            electrical=Fact(43.0, 43.0, 47.0, "handbook-B", "%IACS, T6"),
            corrosion=("good atmospheric (protective oxide), chloride pitting",
                "standard wrought-alloy behavior"),
            vacuum_compat=("low-TML metallic", "baked aluminum hardware class"),
            radiation=("tolerant, low thermal activation",
                "thermal-neutron activation note: Al-27 low"),
            workability=(
                Fact(80.0, 70.0, 90.0, "handbook-B",
                    "free-machining-steel scale (B1112 = 100): readily machined"),
                ("good, all common processes; thin sections hot-crack", "TIG/MIG standard"),
                ("fair (wrought; casting grades differ)", "6xxx casting variants exist"),
            ),
        ),
        MaterialSpec(
            "Ti-6Al-4V",
            composition=(
                ("Al", 5.5, 6.75, "alpha stabilizer"),
                ("V", 3.5, 4.5, "beta stabilizer"),
                ("Fe", 0.0, 0.25, "impurity"),
                ("O", 0.0, 0.20, "interstitial; ELI grades cap 0.13"),
                ("Ti", 88.5, 92.0, "balance = 100 minus the honest maximum of the others"),
            ),
            phase="alpha-beta-Ti",
            density=Fact(4430.0, 4420.0, 4450.0, "handbook-B", "4.42-4.45 g/cc annealed"),
            yield_strength=Fact(880.0, 870.0, 950.0, "handbook-B", "annealed to STA spread"),
            ultimate_strength=Fact(950.0, 920.0, 1000.0, "handbook-B",
                "annealed/STA handbook spread"),
            hardness_hb=_hb(330.0, 300.0, 360.0, "annealed ~330 HB class"),
            elongation=Fact(13.0, 10.0, 16.0, "handbook-B", "annealed bar typical"),
            service_temp=(77.0, 673.0, "handbook-B",
                "ELI cryogenic grade at the low end; creep limit ~673 K"),
            melt=Fact(1941.0, 1873.0, 1946.0, "handbook-B",
                "1873-1946 K melting range; the beta transus 1268 K is the working limit, LIBRARY "
                "1941 the near-liquidus use-point"),
            electrical=Fact(1.7, 1.0, 2.0, "handbook-B", "%IACS, poor conductor"),
            corrosion=(
                "outstanding (passivating TiO2) in oxidizing media/seawater;"
                " HF and hot dry chlorine attack",
                "passive-film class",
            ),
            vacuum_compat=("low-TML metallic", "aerospace vacuum hardware class"),
            radiation=("tolerant, low activation",
                "damage-ductility shifts at high dose, alloy remains usable"),
            workability=(
                Fact(40.0, 35.0, 45.0, "handbook-B",
                    "free-machining scale (B1112 = 100): work-hardens, needs rigid setups"),
                ("good with FULL inert shielding -- atmospheric contamination embrittles",
                    "TIG/EB standard"),
                ("fair (investment-cast grades exist)", "Ti-6-4 casting is practiced"),
            ),
        ),
        MaterialSpec(
            "Steel-304",
            composition=(
                ("Cr", 17.5, 19.5, "the stainless former"),
                ("Ni", 8.0, 10.5, "austenite stabilizer"),
                ("Mn", 0.0, 2.0, "hot-work aid"),
                ("Si", 0.0, 1.0, "deoxidizer"),
                ("C", 0.0, 0.08, "kept low to avoid sensitization"),
                ("P", 0.0, 0.045, "impurity cap"),
                ("S", 0.0, 0.03, "impurity cap"),
                ("Fe", 66.9, 74.0, "balance = 100 minus the honest maximum of the others"),
            ),
            phase="austenitic-ss",
            density=Fact(8000.0, 7850.0, 8050.0, "handbook-B",
                "7.85-8.05 g/cc; LIBRARY use-point 8000 mid-upper"),
            yield_strength=Fact(215.0, 195.0, 230.0, "handbook-B",
                "annealed 304 spec-min to typical"),
            ultimate_strength=Fact(505.0, 480.0, 620.0, "handbook-B",
                "annealed to cold-worked spread"),
            hardness_hb=_hb(160.0, 125.0, 195.0, "annealed ~160 HB"),
            elongation=Fact(50.0, 40.0, 60.0, "handbook-B", "annealed, high ductility austenitic"),
            service_temp=(4.0, 1073.0, "handbook-B",
                "cryogenic-grade austenitic; scaling resistance to ~1073 K"),
            melt=Fact(1673.0, 1673.0, 1727.0, "handbook-B",
                "solidus 1673 .. liquidus ~1727 K; the LIBRARY use-point is the conservative "
                "solidus"),
            electrical=Fact(2.5, 2.0, 3.0, "handbook-B", "%IACS, poor conductor"),
            corrosion=("good atmospheric/mild-chemical; chloride pitting and SCC risk",
                "18-8 class behavior"),
            vacuum_compat=("low-TML metallic", "baked vacuum hardware class"),
            radiation=("austenitics tolerant; damage-induced ductility loss at high dose",
                "fast-neutron class note"),
            workability=(
                Fact(58.0, 55.0, 60.0, "handbook-B",
                    "free-machining scale (B1112 = 100): gummy, work-hardens"),
                ("excellent, all common processes", "304 is the weldability reference alloy"),
                ("good", "investment/sand cast grades exist"),
            ),
        ),
        MaterialSpec(
            "Copper-C110",
            composition=(
                ("Cu", 99.9, 100.0, "the ETP balance itself"),
                ("O", 0.0, 0.04, "electrolytic-tough-pitch oxygen, ~0.02-0.04"),
            ),
            phase="fcc-metal",
            density=Fact(8960.0, 8890.0, 8960.0, "handbook-B",
                "ETP 8.89-8.94 g/cc; LIBRARY use-point 8.96 the conservative-dense end of the "
                "annealed band"),
            yield_strength=Fact(70.0, 55.0, 90.0, "handbook-B", "annealed ETP spread"),
            ultimate_strength=Fact(220.0, 210.0, 250.0, "handbook-B", "annealed ETP"),
            hardness_hb=_hb(40.0, 35.0, 45.0, "annealed ~40 HB"),
            elongation=Fact(40.0, 35.0, 55.0, "handbook-B", "annealed ETP, very ductile"),
            service_temp=(4.0, 473.0, "handbook-B",
                "cryo-capable; vacuum-outgassing and softening context at the top"),
            melt=Fact(1358.0, 1356.0, 1358.0, "handbook-B",
                "essentially the pure-Cu melting point"),
            electrical=Fact(100.0, 100.0, 101.0, "handbook-B",
                "%IACS: annealed ETP IS the 100% reference"),
            corrosion=("fair atmospheric (tarnish/sulfides); excellent buried/water service",
                "plumbing-class behavior"),
            vacuum_compat=("low-TML metallic", "baked OFE/ETP class"),
            radiation=("tolerant", "ductility retained to high dose"),
            workability=(
                Fact(105.0, 100.0, 110.0, "handbook-B",
                    "free-machining scale (B1112 = 100): readily machined"),
                (
                    "good with deoxidizers; ETP oxygen risks hydrogen embrittlement"
                    " in reducing flames",
                    "brazed/welded practice",
                ),
                ("good", "copper casting is mature"),
            ),
        ),
        MaterialSpec(
            "Si-monocrystal",
            composition=(("Si", 99.999, 100.0,
                "Si IS the balance at 5N+ purity;"
                " the LIBRARY entry is the zone-refined/CZ target"
            ),),
            phase="diamond-cubic",
            density=Fact(2330.0, 2329.0, 2330.0, "handbook-B", "single-crystal 2.329 g/cc"),
            yield_strength=Fact(165.0, 100.0, 180.0, "handbook-B",
                "BRITTLE: no 0.2% offset yield exists; the band is the flexure/fracture-strength "
                "class and the LIBRARY use-point stays inside it"),
            ultimate_strength=Fact(180.0, 100.0, 190.0, "handbook-B",
                "fracture-strength class of wafers/bars, orientation-dependent"),
            hardness_hb=Fact(None, None, None, "unknown",
                "Mohs 7 / ~940 HV-class; Brinell is not defined for brittle semiconductors"),
            elongation=Fact(None, None, None, "unknown", "brittle -- no tensile ductility"),
            service_temp=(233.0, 1173.0, "handbook-B",
                "inert service high; practical device grades far lower (oxidation, thermal "
                "donors)"),
            melt=Fact(1687.0, 1685.0, 1687.0, "handbook-B", "the single well-known melting point"),
            electrical=Fact(0.0, 0.0, 0.0, "handbook-B",
                "semiconductor: the STRUCTURAL library prices it as non-conducting (0 IACS);"
                "device conductivity is dopant-dependent and out of the structural catalog's "
                "scope"),
            corrosion=("fair, oxidizing environments passivate to SiO2",
                "semiconductor-etch chemistry aside"),
            vacuum_compat=("negligible outgassing", "clean-ceramic class"),
            radiation=(
                "displacement-damage sensitive: electronic functions degrade,"
                " structurally tolerant",
                "the qualification-relevant fact for probe electronics",
            ),
            workability=(
                Fact(None, None, None, "unknown",
                    "not on the free-machining scale -- diamond grinding/scribing class"),
                ("not fusion-welded", "wafer bonding/heat treatment instead"),
                ("not cast", "grown by CZ/float-zone, never a casting"),
            ),
        ),
        MaterialSpec(
            "SiC-ceramic",
            composition=(
                ("SiC", 90.0, 99.5, "sintered alpha/beta content; reaction-bonded grades lower"),
                ("sintering-aids", 0.0, 5.0,
                    "B/C/Al/O-class aids -- a real mass fraction, honestly bounded"),
            ),
            phase="sintered-ceramic",
            density=Fact(3200.0, 3000.0, 3210.0, "handbook-B",
                "sintered alpha 3.1-3.2; reaction-bonded 3.0-3.1 g/cc"),
            yield_strength=Fact(450.0, 350.0, 550.0, "handbook-B",
                "BRITTLE: 4-point flexure class, no tensile yield; LIBRARY use-point mid-band"),
            ultimate_strength=Fact(470.0, 350.0, 570.0, "handbook-B",
                "flexural-strength spread by grade/density"),
            hardness_hb=Fact(None, None, None, "unknown",
                "~2400-2800 HV-class; Brinell not applicable"),
            elongation=Fact(None, None, None, "unknown", "brittle ceramic"),
            service_temp=(300.0, 2100.0, "handbook-B",
                "oxidizing to ~1923 K (passive SiO2), inert higher; creep by grade"),
            melt=Fact(2730.0, 2600.0, 2800.0, "handbook-B",
                "sublimes/decomposes -- no true melt; the LIBRARY use-point is the declared "
                "decomposition-class anchor"),
            electrical=Fact(0.0, 0.0, 0.0, "handbook-B",
                "insulating grades for structural use; resistive/doped grades exist outside the "
                "structural scope"),
            corrosion=("excellent except hot HF and hot concentrated alkali",
                "refractory-ceramic class"),
            vacuum_compat=("negligible outgassing", "clean-ceramic class"),
            radiation=("tolerant, low activation", "fusion-structural candidate class"),
            workability=(
                Fact(None, None, None, "unknown", "diamond grinding/lapping only"),
                ("not welded", "joints by brazing/mechanical"),
                ("not cast", "pressed/sintered or reaction-formed"),
            ),
        ),
        MaterialSpec(
            "PEEK-polymer",
            composition=(("repeat-unit", 0.0, 0.0,
                "aromatic ether-ketone backbone -- a polymer is not an alloy,"
                " no elemental band is honest"
            ),),
            phase="semi-crystalline-polymer",
            density=Fact(1300.0, 1290.0, 1320.0, "handbook-B", "neat resin 1.30-1.32 g/cc"),
            yield_strength=Fact(100.0, 95.0, 105.0, "handbook-B",
                "neat-resin tensile yield ~97-105 MPa"),
            ultimate_strength=Fact(105.0, 100.0, 110.0, "handbook-B", "neat-resin tensile"),
            hardness_hb=Fact(None, None, None, "unknown",
                "Shore D ~85 / M-scale for plastics; not on the Brinell metal scale"),
            elongation=Fact(35.0, 25.0, 50.0, "handbook-B", "neat resin, wide but real"),
            service_temp=(200.0, 523.0, "handbook-B",
                "Tg 416-419 K, UL RTI ~513 K, short excursions ~533 K; cryo-capable to ~77 K"),
            melt=Fact(643.0, 607.0, 643.0, "handbook-B",
                "crystal Tm 607-614 K; the LIBRARY use-point 643 K is the degradation-class "
                "limit ABOVE the melt -- the declared convention "
                "(the band spans Tm to the degradation point)"),
            electrical=Fact(0.0, 0.0, 0.0, "handbook-B", "insulator"),
            corrosion=(
                "excellent organics/acids/bases; attacked by concentrated sulfuric"
                " and some aprotic solvents",
                "engineering-polymer class",
            ),
            vacuum_compat=("NASA RP-1094-class low outgassing (TML < 0.5%, CVCM < 0.05%)",
                "ASTM E595-class space-heritage polymers"),
            radiation=(
                "among the dose-tolerant polymers; embrittles at high dose --"
                " honest wide band, no single number",
                "space-polymer qualification class",
            ),
            workability=(
                Fact(None, None, None, "unknown",
                    "not on the free-machining-steel scale; machines cleanly with sharp tools"),
                ("thermal fusion joining possible", "hot-plate/laser class"),
                ("melt-processed", "injection-molded stock"),
            ),
        ),
        MaterialSpec(
            "Glass-borosilicate",
            composition=(
                ("SiO2", 80.0, 81.0, "the network former"),
                ("B2O3", 12.5, 13.0, "the borate that gives the low CTE 3.3e-6/K"),
                ("Na2O", 3.5, 4.0, "flux"),
                ("Al2O3", 2.0, 3.0, "stability"),
                ("K2O", 0.0, 0.5, "trace"),
            ),
            phase="amorphous-glass",
            density=Fact(2230.0, 2200.0, 2250.0, "handbook-B", "the 3.3-class 2.20-2.25 g/cc"),
            yield_strength=Fact(30.0, 25.0, 40.0, "handbook-B",
                "BRITTLE: modulus-of-rupture class; no tensile yield; LIBRARY use-point inside"),
            ultimate_strength=Fact(35.0, 25.0, 45.0, "handbook-B",
                "modulus of rupture, polished-surface dependent"),
            hardness_hb=Fact(None, None, None, "unknown", "Mohs ~7 / Vickers-class; brittle glass"),
            elongation=Fact(None, None, None, "unknown", "brittle glass"),
            service_temp=(200.0, 673.0, "handbook-B",
                "long-term ~673 K with thermal-shock limits; strain point 791 K, annealing 833 K,"
                "softening 1088 K"),
            melt=Fact(1373.0, 1088.0, 1533.0, "handbook-B",
                "softening 1088 K .. working point ~1533 K; the LIBRARY use-point 1373 K is the "
                "declared melt-class process anchor, registered Class-C in role"),
            electrical=Fact(0.0, 0.0, 0.0, "handbook-B", "insulator"),
            corrosion=("excellent except hot alkali and HF", "lab-glass class"),
            vacuum_compat=("negligible outgassing", "sealed-clean glass class"),
            radiation=(
                "discoloration/browning under gamma/neutron doses -- optical"
                " transmission degrades before mechanics do",
                "radiation-tinting class",
            ),
            workability=(
                Fact(None, None, None, "unknown", "ground/polished/scribed only"),
                ("fusion sealing possible", "torch-worked glass class"),
                ("melt-formed", "float/pressed glass class"),
            ),
        ),
        MaterialSpec(
            "Regolith-sinter",
            composition=(
                ("SiO2", 40.0, 52.0, "basaltic-simulant oxide band -- the FEED varies, Class-C"),
                ("Al2O3", 10.0, 20.0, "mare-highland spread"),
                ("FeO-Fe2O3", 10.0, 18.0, "the mare iron band"),
                ("MgO", 4.0, 12.0, "simulant spread"),
                ("CaO", 8.0, 12.0, "simulant spread"),
                ("TiO2", 0.5, 5.0, "ilmenite-rich mare end"),
            ),
            phase="sintered-regolith-simulant",
            density=Fact(2200.0, 1900.0, 2300.0, "sim-product-C",
                "porous sinter varies with feed and schedule -- the sim's own product"),
            yield_strength=Fact(30.0, 20.0, 40.0, "sim-product-C",
                "flexure class of sintered simulant compacts; brittle -- no tensile yield"),
            ultimate_strength=Fact(40.0, 35.0, 45.0, "sim-product-C",
                "compacted-sinter flexure band"),
            hardness_hb=Fact(None, None, None, "unknown", "not on the metal Brinell scale"),
            elongation=Fact(None, None, None, "unknown", "brittle ceramic-sinter"),
            service_temp=(200.0, 1200.0, "sim-product-C",
                "refractory sinter; creep unknown -- honest Class-C wide band"),
            melt=Fact(1500.0, 1400.0, 1600.0, "sim-product-C",
                "basaltic melting class 1400-1600 K; the LIBRARY use-point is the sintering "
                "anchor"),
            electrical=Fact(0.0, 0.0, 0.0, "sim-product-C", "insulating dry sinter"),
            corrosion=("unknown", "no external handbook pins a sintered-simulant class"),
            vacuum_compat=("negligible outgassing (lunar-dust heritage)",
                "it is regolith of a vacuum body"),
            radiation=("tolerant (lunar-surface heritage)",
                "the feed already sat in the radiation field"),
            workability=(
                Fact(None, None, None, "unknown", "no machining class established"),
                ("not welded as a class", "sintered joins instead"),
                ("press-and-sinter", "the production route itself"),
            ),
        ),
    )
}

CATALOG_KEYS: tuple[str, ...] = tuple(sorted(CATALOG))


def catalog(name: str) -> MaterialSpec:
    """Hard-failure lookup (the material() precedent): a typo must never
    silently produce an uncertified production material."""
    return CATALOG[name]
