"""GEO-1 pins: the mineralogical & geochemical foundation (night 59).

TZ-PLANETARY-GEOLOGY sections 9-11 + 14; the GEO-1 completion criterion
(TZ section 15): a rock's composition is describable through minerals and
elements WITHOUT violating mass balance. Every mass balance here is checked
to 1e-9 (float64 exactness of the stoichiometric arithmetic), matching the
P1-T05 mass-ledger discipline of the surface stack.

The module is pure data + pure functions: no RNG stream, no wall clock, no
generation rewiring -- the golden anchors of the world stack are untouched
by design (asserted by the full corpus, not here).
"""

from __future__ import annotations

import pytest

from vnp_sim.world import geochem
from vnp_sim.world import mineralogy as mn

# ---------------------------------------------------------------------------
# Catalog sanity
# ---------------------------------------------------------------------------


def test_catalog_sizes_and_groups() -> None:
    """The catalog is exactly the registered scope: 34+7+5 minerals, 20+9
    rocks (GEO-1 scope + the documented GEO-3 extension: smectite/chlorite
    end members, natrite, opal-CT, ferrihydrite; the glass/breccia/dust/
    clay rocks; + the GEO-12 boron carriers of TZ 62.9: borax, kernite,
    colemanite, dravite, schorl). The counts are pinned so silent
    additions are impossible."""
    assert len(mn.MINERALS) == 46
    assert len(mn.ROCKS) == 29
    assert len(mn.AMORPHOUS) == 3
    rock_groups = {r.group for r in mn.ROCKS.values()}
    assert rock_groups == {"IGNEOUS", "SEDIMENTARY", "METAMORPHIC", "SURFACE"}
    # the five GEO-1 gaps are CLOSED by GEO-3; what stays open is explicit
    assert set(mn.ROCK_GAPS) == {"amphibolite", "f_cl_apatite_bearing"}
    # the reporting classes cover the honest paths
    anions = {m.anion for m in mn.MINERALS.values()}
    assert anions == {"oxide", "sulfate", "sulfide", "halide", "native", "ice"}


def test_every_element_has_a_mineral_carrier() -> None:
    """No dead elements: every ATOMIC_WEIGHTS entry occurs in some formula."""
    carried: set[str] = set()
    for m in mn.MINERALS.values():
        carried.update(mn.parse_formula(m.formula))
    assert carried == set(mn.ATOMIC_WEIGHTS)
    # the exclusions are registered, with reasons
    assert {name for name, _reason in mn.EXCLUDED_ELEMENTS} == {"N", "Co", "V", "Mn", "REE"}


def test_mineral_and_rock_records_are_frozen() -> None:
    """Catalog entries are immutable (firewall discipline: data is truth)."""
    with pytest.raises(Exception):  # noqa: B017 -- frozen dataclass contract
        mn.MINERALS["quartz"].density_kg_m3 = 1.0  # type: ignore[misc]
    with pytest.raises(Exception):  # noqa: B017
        mn.ROCKS["basalt"].density_kg_m3 = 1.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Formula parser (Class-A arithmetic)
# ---------------------------------------------------------------------------


def test_parse_formula_counts() -> None:
    """Nested groups and hydrate dots parse to exact atom counts."""
    assert mn.parse_formula("Fe3O4") == {"Fe": 3, "O": 4}
    assert mn.parse_formula("KAl2(AlSi3O10)(OH)2") == {"K": 1, "Al": 3, "Si": 3, "O": 12, "H": 2}
    assert mn.parse_formula("CaSO4·2H2O") == {"Ca": 1, "S": 1, "O": 6, "H": 4}
    assert mn.parse_formula("Ca5(PO4)3(OH)") == {"Ca": 5, "P": 3, "O": 13, "H": 1}
    assert mn.parse_formula("CaMg(CO3)2") == {"Ca": 1, "Mg": 1, "C": 2, "O": 6}
    assert mn.parse_formula("Ni3Fe") == {"Ni": 3, "Fe": 1}


def test_parse_formula_rejects_malformed_input() -> None:
    with pytest.raises(ValueError, match="unknown element"):
        mn.parse_formula("Xx3O")
    with pytest.raises(ValueError, match="unbalanced"):
        mn.parse_formula("Ca(SO4")
    with pytest.raises(ValueError, match="nothing"):
        mn.parse_formula("()")
    with pytest.raises(ValueError, match="empty hydrate"):
        mn.parse_formula("CaSO4·")
    with pytest.raises(ValueError, match="empty hydrate"):
        mn.parse_formula("·")


def test_element_mass_fractions_spot_values() -> None:
    """Textbook anchors: Fe3O4 is 72.36 wt% Fe; H2O is 11.19 wt% H."""
    fe3o4 = dict(mn.element_mass_fractions("Fe3O4"))
    assert fe3o4["Fe"] == pytest.approx(
        (3 * 55.845) / (3 * 55.845 + 4 * 15.999), rel=1e-12
    )
    assert fe3o4["Fe"] == pytest.approx(0.7235964083, rel=1e-9)
    assert fe3o4["O"] == pytest.approx(0.2764035917, rel=1e-9)
    assert mn.element_mass_fractions("Fe3O4")[0][0] == "Fe"  # sorted by share
    h2o = dict(mn.element_mass_fractions("H2O"))
    assert h2o["H"] == pytest.approx(2.016 / 18.015, rel=1e-9)
    # determinism: same call, same order, same values
    assert mn.element_mass_fractions("Mg3Si2O5(OH)4") == mn.element_mass_fractions("Mg3Si2O5(OH)4")


# ---------------------------------------------------------------------------
# Mass balance: minerals -> elements -> oxides (the GEO-1 criterion)
# ---------------------------------------------------------------------------


def test_every_mineral_element_mass_balance() -> None:
    for mid in mn.MINERALS:
        total = mn.composition_total(mn.mineral_element_fractions(mid))
        assert total == pytest.approx(1.0, abs=1e-9), (mid, total)


def test_every_mineral_oxide_report_balances() -> None:
    for mid in mn.MINERALS:
        total = mn.composition_total(mn.mineral_oxide_report(mid))
        assert total == pytest.approx(1.0, abs=1e-9), (mid, total)


def test_oxide_report_never_invents_oxygen() -> None:
    """Sulfides/natives/halides report ELEMENT buckets -- no fake FeO for troilite.

    TZ section 14: element content and oxide content are never mixed. The
    classic >100% XRF-total error (Fe as FeO + S as S for FeS) is impossible
    by construction here.
    """
    troilite = dict(mn.mineral_oxide_report("troilite"))
    assert set(troilite) == {"Fe", "S"}
    assert troilite["Fe"] == pytest.approx(55.845 / 87.905, rel=1e-9)
    assert troilite["S"] == pytest.approx(32.06 / 87.905, rel=1e-9)
    halite = dict(mn.mineral_oxide_report("halite"))
    assert set(halite) == {"Na", "Cl"}  # never Na2O -- halite carries no oxide O
    awaruite = dict(mn.mineral_oxide_report("awaruite"))
    assert set(awaruite) == {"Ni", "Fe"}
    ice = dict(mn.mineral_oxide_report("water_ice"))
    assert ice == {"H2O": 1.0}


def test_oxide_report_mixed_valence_and_self_reporting() -> None:
    """Magnetite reports the exact 1:1 molar FeO+Fe2O3 split; hematite itself."""
    report = dict(mn.mineral_oxide_report("magnetite"))
    feo = mn.formula_mass("FeO") / mn.formula_mass("Fe3O4")
    assert report["FeO"] == pytest.approx(feo, rel=1e-12)
    assert report["Fe2O3"] == pytest.approx(1.0 - feo, rel=1e-12)
    assert mn.mineral_oxide_report("hematite") == (("Fe2O3", 1.0),)


def test_oxide_report_hydrate_and_sulfate_paths() -> None:
    """Gypsum decomposes exactly: 32.57% CaO + 46.50% SO3 + 20.93% H2O."""
    report = dict(mn.mineral_oxide_report("gypsum"))
    assert report["CaO"] == pytest.approx(0.3257185, rel=1e-6)
    assert report["SO3"] == pytest.approx(0.4650043, rel=1e-6)
    assert report["H2O"] == pytest.approx(0.2092772, rel=1e-6)
    assert set(report) == {"CaO", "SO3", "H2O"}
    anhydrite = dict(mn.mineral_oxide_report("anhydrite"))
    assert set(anhydrite) == {"CaO", "SO3"}  # anhydrous: no H2O bucket


def test_oxide_factors_match_stoichiometry_and_the_geochem_precedent() -> None:
    """Factors are computed, never hand-typed; they match geochem.py:54-57."""
    f = mn.ELEMENT_TO_OXIDE_FACTOR
    assert f["SiO2"]["Si"] == pytest.approx(mn.formula_mass("SiO2") / 28.085, rel=1e-12)
    assert f["Al2O3"]["Al"] == pytest.approx(mn.formula_mass("Al2O3") / (2 * 26.982), rel=1e-12)
    # the documented geochem conversion ratios (Earth CRC, geochem.py:54-57):
    # SiO2 x2.139, Al2O3 x1.889 -- bit-level agreement; FeO comment "x1.287"
    # and TiO2 comment "x1.668" are the same ratios rounded to 4 resp. 3 s.f.
    assert round(f["SiO2"]["Si"], 3) == 2.139
    assert round(f["Al2O3"]["Al"], 3) == 1.889
    assert abs(f["FeO"]["Fe"] - 1.28649) < 2e-4
    assert abs(f["TiO2"]["Ti"] - 1.66866) < 2e-4
    # every mapped cation resolves through the same stoichiometric machinery
    for el, oxide in {
        "Si": "SiO2", "Ti": "TiO2", "Al": "Al2O3", "Fe": "FeO", "Mg": "MgO",
        "Ca": "CaO", "Na": "Na2O", "K": "K2O", "P": "P2O5", "Cr": "Cr2O3",
        "Ni": "NiO", "Cu": "CuO", "C": "CO2",
    }.items():
        assert el in f[oxide]


# ---------------------------------------------------------------------------
# Mass balance: rocks (modal -> elements -> oxides)
# ---------------------------------------------------------------------------


def test_every_rock_modal_sum_is_one() -> None:
    for rid in mn.ROCKS:
        total = sum(frac for _mid, frac in mn.rock_mineral_fractions(rid))
        assert total == pytest.approx(1.0, abs=1e-9), (rid, total)


def test_every_rock_element_and_oxide_balance() -> None:
    for rid in mn.ROCKS:
        els = mn.rock_element_fractions(rid)
        assert mn.composition_total(els) == pytest.approx(1.0, abs=1e-9), (rid, els)
        report = mn.rock_oxide_report(rid)
        assert mn.composition_total(report) == pytest.approx(1.0, abs=1e-9), (rid, report)


def test_basalt_report_is_a_plausible_basalt() -> None:
    """The nominal basalt sits inside the published basalt bands."""
    report = dict(mn.rock_oxide_report("basalt"))
    assert 0.45 <= report["SiO2"] <= 0.52  # basalt SiO2 45-52 wt%
    assert 0.10 <= report["Al2O3"] <= 0.17
    fe_total_as_feo = report.get("FeO", 0.0) + report.get("Fe2O3", 0.0) * (2 * 55.845) / (
        2 * 55.845 + 3 * 15.999
    )
    assert 0.05 <= fe_total_as_feo <= 0.15  # total Fe as FeO 5-15 wt%
    assert 0.04 <= report["MgO"] <= 0.14
    # lunar-style Ti carrier present (the ilmenite entry)
    assert report["TiO2"] > 0.0


def test_regolith_report_carries_the_meteoritic_component() -> None:
    """Troilite + native iron report as ELEMENT Fe/S buckets (honest, no fake oxides)."""
    report = dict(mn.rock_oxide_report("regolith"))
    assert report["S"] > 0.0
    assert report["Fe"] > 0.0  # native_iron + troilite, never as FeO
    els = dict(mn.rock_element_fractions("regolith"))
    assert els["Fe"] > els["Ti"]


def test_limestone_is_carbonate_dominated() -> None:
    report = dict(mn.rock_oxide_report("limestone"))
    assert report["CaO"] + report["CO2"] >= 0.90
    assert report["CO2"] > 0.30


# ---------------------------------------------------------------------------
# Free vs structural water (TZ section 9.2: dry vs hydrated basis)
# ---------------------------------------------------------------------------


def test_free_and_structural_water_are_separate_quantities() -> None:
    """Ice is free water; serpentine/gypsum OH is structural; never merged."""
    assert mn.rock_free_water_wt("ice_deposit") == pytest.approx(0.97, rel=1e-12)
    assert mn.rock_structural_water_wt("ice_deposit") == 0.0
    assert mn.rock_free_water_wt("serpentinite") == 0.0
    assert mn.rock_structural_water_wt("serpentinite") == pytest.approx(
        0.85 * (2 * 18.015 / (3 * 24.305 + 2 * 28.085 + 9 * 15.999 + 4 * 1.008)),
        rel=1e-9,
    )
    # evaporite: gypsum 20 wt% carries the only structural water
    gypsum_eq = mn.mineral_water_equivalent("gypsum")
    assert mn.rock_structural_water_wt("evaporite") == pytest.approx(0.20 * gypsum_eq, rel=1e-9)
    assert mn.rock_free_water_wt("evaporite") == 0.0
    # regolith is essentially dry: only the trace apatite OH
    assert mn.rock_free_water_wt("regolith") == 0.0
    assert 1e-4 < mn.rock_structural_water_wt("regolith") < 3e-4
    # anhydrous minerals carry no water at all
    assert mn.mineral_water_equivalent("quartz") == 0.0
    assert mn.mineral_water_equivalent("calcite") == 0.0


# ---------------------------------------------------------------------------
# The geochem seam + the normalization closure
# ---------------------------------------------------------------------------


def test_normalize_wt_percent_closes_the_audit_finding() -> None:
    """GEO-0 audit section 4.7: drawn chemistries can sum past 100 wt%.

    normalize_wt_percent closes any (constituent, wt) tuple to exactly 100,
    preserving order -- the PURE helper for the GEO-2 wiring decision.
    """
    hot = (("SiO2", 52.3), ("FeO", 21.0), ("H2O", 31.0))  # sums to 104.3
    closed = mn.normalize_wt_percent(hot)
    assert [name for name, _ in closed] == ["SiO2", "FeO", "H2O"]
    assert sum(frac for _, frac in closed) == pytest.approx(100.0, abs=1e-9)
    # an already-closed composition is unchanged up to rounding
    ok = (("SiO2", 50.0), ("FeO", 20.0), ("H2O", 30.0))
    renorm = mn.normalize_wt_percent(ok)
    assert [name for name, _ in renorm] == [name for name, _ in ok]
    for (_n, was), (_name, now) in zip(ok, renorm, strict=True):
        assert now == pytest.approx(was, abs=1e-9)
    with pytest.raises(ValueError):
        mn.normalize_wt_percent((("SiO2", 0.0),))
    with pytest.raises(ValueError):
        mn.normalize_wt_percent(())


def test_bucket_vocabulary_covers_the_geochem_oxides() -> None:
    """Reports reuse the geochem OXIDES names where they overlap (the seam)."""
    used: set[str] = set()
    for rid in mn.ROCKS:
        used.update(name for name, _frac in mn.rock_oxide_report(rid))
    for oxide in geochem.OXIDES:
        assert oxide in used, f"geochem oxide {oxide} never appears in rock reports"


# ---------------------------------------------------------------------------
# Catalog invariants (the acceptance machinery)
# ---------------------------------------------------------------------------


def test_assert_catalog_invariants_is_clean() -> None:
    assert mn.assert_catalog_invariants() == []


def test_host_rocks_derived_view() -> None:
    anorthite_hosts = mn.host_rocks("anorthite")
    assert "anorthosite" in anorthite_hosts
    assert "basalt" in anorthite_hosts
    assert "gabbro" in anorthite_hosts
    # ore minerals enter through typed deposits (GEO-3), not nominal rocks
    assert mn.host_rocks("chalcopyrite") == ()
    assert mn.host_rocks("native_copper") == ()
    # pyrite gained exactly ONE nominal host in GEO-3: the argillic cap
    assert mn.host_rocks("pyrite") == ("argillic_cap",)
    # every phase referenced by a rock resolves (mineral OR amorphous)
    for rid in mn.ROCKS:
        for mid, _frac in mn.rock_mineral_fractions(rid):
            assert mid in mn.PHASE_IDS
