"""MFG-1 section 5.1 (TZ-MANUFACTURING-SYSTEM.md, night 75): the production
material CATALOG battery.

Pins the honesty contract of engineering/materials.py CATALOG: the coverage
of the structural LIBRARY, the cross-consistency (every shared use-point
equals the LIBRARY value EXACTLY -- the catalog widens, never contradicts),
the band ordering, the balance-element declaration, the data-class
vocabulary, the brittle-material honesty (no fabricated ductility/yields),
and the frozen immutability.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from vnp_sim.engineering.materials import (
    CATALOG,
    CATALOG_KEYS,
    LIBRARY,
    Fact,
    MaterialSpec,
    catalog,
)


def test_coverage_both_directions() -> None:
    # The catalog covers EXACTLY the structural LIBRARY: no orphan either way.
    assert set(CATALOG) == set(LIBRARY)
    assert CATALOG_KEYS == tuple(sorted(CATALOG))
    assert len(CATALOG_KEYS) == 9


def test_lib_consistency_all_nine() -> None:
    # Every shared use-point equals the LIBRARY value EXACTLY: the catalog
    # is the widened view of the SAME truth, never a second opinion.
    for name, spec in CATALOG.items():
        lib = LIBRARY[name]
        assert spec.density.value == lib.density_kg_m3, name
        assert spec.yield_strength.value == lib.yield_mpa, name
        assert spec.ultimate_strength.value == lib.ult_mpa, name
        assert spec.melt.value == lib.melt_k, name
        assert spec.electrical.value == lib.iacs_pct, name


def test_band_ordering() -> None:
    # Every declared band is ordered lo <= value <= hi.
    for name, spec in CATALOG.items():
        for fact, what in (
            (spec.density, "density"),
            (spec.yield_strength, "yield"),
            (spec.ultimate_strength, "ult"),
            (spec.hardness_hb, "hardness"),
            (spec.elongation, "elongation"),
            (spec.melt, "melt"),
            (spec.electrical, "iacs"),
            (spec.workability[0], "machinability"),
        ):
            if fact.value is None:
                assert fact.lo is None and fact.hi is None, (name, what)
                assert fact.data_class == "unknown", (name, what)
            else:
                assert fact.lo is not None and fact.hi is not None, (name, what)
                assert fact.lo <= fact.value <= fact.hi, (name, what)


def test_composition_sums_with_balance() -> None:
    # A CONSISTENT composition exists inside the bands: sum(lo) <= 100 <=
    # sum(hi) (band feasibility -- SiC and its sintering aids are honest
    # ANTICORRELATED bands: SiC-at-max means aids-at-min). The balance
    # element is declared explicitly per alloy entry.
    for name, spec in CATALOG.items():
        rows = [
            row for row in spec.composition if row[0] != "repeat-unit"
        ]
        if not rows:
            continue  # a polymer honestly carries no elemental band
        lo_sum = sum(row[1] for row in rows)
        hi_sum = sum(row[2] for row in rows)
        assert lo_sum <= 100.5, (name, lo_sum)
        assert hi_sum >= 99.5, (name, hi_sum)
        # The BALANCE declaration is the ALLOY/METAL contract (a balance
        # metal absorbs the rest); oxide glasses and simulant mixes list
        # ALL components (traces complete them to 100 -- no balance metal
        # exists there, honestly).
        balances = [
            el
            for el, _lo, _hi, basis in spec.composition
            if "balance" in basis.lower()
        ]
        if name in (
            "Al-6061-T6", "Ti-6Al-4V", "Steel-304", "Copper-C110",
            "Si-monocrystal", "SiC-ceramic",
        ):
            assert len(balances) >= 1, name  # an alloy names its balance


def test_data_class_vocabulary() -> None:
    allowed = {"handbook-B", "sim-product-C", "unknown"}

    def _check(f: Fact) -> None:
        assert f.data_class in allowed, f

    for spec in CATALOG.values():
        for fact in (
            spec.density,
            spec.yield_strength,
            spec.ultimate_strength,
            spec.hardness_hb,
            spec.elongation,
            spec.melt,
            spec.electrical,
            spec.workability[0],
        ):
            _check(fact)
        assert spec.service_temp[2] in allowed


def test_brittle_honesty() -> None:
    # Brittle materials never fabricate ductility: Si/SiC/glass/regolith
    # carry no elongation and no Brinell; their "yield" is the declared
    # flexure/fracture class, honestly labelled. PEEK (a real polymer with
    # a tensile yield) DOES carry one.
    for brittle in ("Si-monocrystal", "SiC-ceramic", "Glass-borosilicate",
                    "Regolith-sinter"):
        spec = catalog(brittle)
        assert spec.elongation.value is None, brittle
        assert spec.hardness_hb.value is None, brittle
    peek = catalog("PEEK-polymer")
    assert peek.elongation.value is not None
    assert peek.yield_strength.value is not None


def test_frozen_immutability() -> None:
    spec = catalog("Steel-304")
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.phase = "martensitic"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.density.value = 1.0  # type: ignore[misc, union-attr]


def test_catalog_keyerror() -> None:
    # The hard-failure lookup: a typo must not silently certify a
    # nonexistent production material.
    with pytest.raises(KeyError):
        catalog("Steel-301")


def test_module_import_clean() -> None:
    # stdlib-only module (the layer contract: engineering imports nothing
    # from the upper layers; the source is the guard).
    import inspect

    import vnp_sim.engineering.materials as m

    src = inspect.getsource(m)
    assert "from vnp_sim.universe" not in src
    assert "from vnp_sim.world" not in src
    assert "import vnp_sim" not in src.replace("from vnp_sim.engineering", "")


def test_spec_json_safe_shape() -> None:
    # The MaterialSpec serializes losslessly through its tuple-of-tuples
    # composition (the save path pickles the ship state; a JSON-safe view
    # keeps the batch ledger round-trippable later).
    spec = catalog("Ti-6Al-4V")
    blob = json.dumps(
        {
            "name": spec.name,
            "composition": [list(row) for row in spec.composition],
            "phase": spec.phase,
        }
    )
    back = json.loads(blob)
    assert back["name"] == "Ti-6Al-4V"
    assert tuple(map(tuple, back["composition"])) == spec.composition


def test_regolith_is_sim_product_c() -> None:
    # The sim's OWN product honestly carries sim-product-C, never a
    # handbook class it cannot have.
    reg = catalog("Regolith-sinter")
    assert reg.density.data_class == "sim-product-C"
    assert reg.yield_strength.data_class == "sim-product-C"
    assert reg.corrosion[0] == "unknown"


def test_materialspec_type_shape() -> None:
    # The dataclass shape is pinned: the MFG-1 field list is the contract
    # the batch model (matbatch.py) and later stages build against.
    fields = {f.name for f in dataclasses.fields(MaterialSpec)}
    assert fields == {
        "name", "composition", "phase", "density", "yield_strength",
        "ultimate_strength", "hardness_hb", "elongation", "service_temp",
        "melt", "electrical", "corrosion", "vacuum_compat", "radiation",
        "workability", "note",
    }
