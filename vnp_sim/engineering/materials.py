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
