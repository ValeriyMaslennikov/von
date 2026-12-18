"""Mineral deposits: kinds, generation, depletion (PLAN.md P1-T02; spec 2.4).

Spec 2.4 requires per-field structure (kind, concentration, hardness, mass,
uncertainty). MVP keeps a per-cell abundance grid per deposit: mining a tile
reduces exactly that cell, giving exact mass conservation (firewall test P1-T05).
The deposit grid + abundance are TRUTH (spec 6.2): agents see only what their
sensors reach (see world.snapshot_for); the viewer sees everything (spec 9.4 —
the Experiment API view).
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from vnp_sim.core.rng import RngRegistry
from vnp_sim.world import geochem
from vnp_sim.world.terrain import passable_mask

# The three MVP resource kinds (PLAN.md 4.3; names aligned with spec 2.4).
RESOURCE_KINDS = ("regolith", "metal_ore", "silicates")

# Spec 2.4-style factual properties per kind (hardness drives mining time).
KIND_HARDNESS = {"regolith": 2.0, "metal_ore": 6.0, "silicates": 5.0}
KIND_CONCENTRATION = {"regolith": 0.18, "metal_ore": 0.32, "silicates": 0.24}

# Viewer colors (hex) per kind — presentation only, never logic.
KIND_COLOR_HEX = {"regolith": "#8a7f6a", "metal_ore": "#4f83c2", "silicates": "#5da05b"}

# How many deposit fields to generate per kind on a 64x64 reference patch.
# The whole-sphere grid is larger, so the count scales with area (the surface
# DENSITY of fields -- and the per-cell abundance -- stay unchanged: a bigger
# map honestly holds more ore, the deposits themselves are not inflated).
_FIELDS_PER_KIND = {"regolith": 5, "metal_ore": 3, "silicates": 4}
_REFERENCE_CELLS = 64 * 64
_MARE_METAL_BIAS = 0.72  # share of metal fields that prefer mare provinces

# Blob shape: abundance falls off with Chebyshev distance from the center.
_BLOB_RADIUS = 6
_BLOB_FLOOR = 5.0  # kg per cell below which a cell is "depleted" for agents
# 2026-12-05: the old 150-300 kg per cell was tuned for the old 3-8 MINUTE
# tile crossing (300-3600 km/h). With the real 5 km/h speed a 40-180 km tile
# is a 9-27 h trip, so the ground holds a real load: a 12 t bay fills in a
# handful of cells (a day or two of driving), not 150 cells. This keeps the
# mine -> refinery -> starship chain alive without teleporting rovers.
_BASE_ABUNDANCE = {"regolith": 1500.0, "metal_ore": 3000.0, "silicates": 2200.0}

# Night 26 (TZ-UNIVERSE-REALISM): the per-BODY chemistry channel. The
# constants above were one flat value for every world -- implicitly
# calibrated at a median basaltic crust. The measured spread (Mercury
# FeO <1 .. Mars FeO ~20.5 wt%, TZ section 1) says ore mass must scale
# with the body's own crust (geochem.metal_scale / silicate_scale):
# a Mars-class dust is iron-RICH, a Mercury-class S/Mg crust is
# Fe-poor. An empty chemistry (every legacy/unknown body) keeps the
# scale at exactly 1.0 -> the pre-N26 grid, byte-identical (the
# VON_SOLAR_LEGACY=1 differential and all historical call shapes).
def _kind_scale(kind: str, chemistry: tuple[tuple[str, float], ...]) -> float:
    if not chemistry:
        return 1.0
    if kind == "metal_ore":
        return geochem.metal_scale(chemistry)
    if kind == "silicates":
        return geochem.silicate_scale(chemistry)
    return 1.0  # regolith: fines blanket every landable body


def _kind_concentration(kind: str, chemistry: tuple[tuple[str, float], ...]) -> float:
    """Ore share in the rock, from the crust's own oxide share (clamped)."""
    base = KIND_CONCENTRATION[kind]
    scale = _kind_scale(kind, chemistry)
    if kind == "metal_ore":
        return float(np.clip(base * scale, 0.02, 0.85))
    if kind == "silicates":
        return float(np.clip(base * scale, 0.02, 0.60))
    return base


class DepositField(NamedTuple):
    """Scalar facts of one deposit field; abundance lives in the grid."""

    id: int
    kind: str
    center: tuple[int, int]
    hardness: float
    concentration: float


def generate_deposits(
    rngs: RngRegistry,
    terrain: np.ndarray,
    mare: np.ndarray | None = None,
    resource_rich: float = 1.0,
    chemistry: tuple[tuple[str, float], ...] = (),
) -> tuple[list[DepositField], np.ndarray, np.ndarray]:
    """Generate deposit fields -> (fields, id_grid, abundance_grid).

    `id_grid[x, y]` is the deposit id covering that cell (-1 = none);
    `abundance_grid[x, y]` is the remaining kg in that cell. The grid is the
    whole sphere [x=lon, y=lat]: blobs wrap across the antimeridian, and
    metal ore prefers mare basalt provinces (lunar maria are iron/titanium
    rich). `resource_rich` scales the number of fields (a rich planet has
    more deposits, not denser ones). Night 26: `chemistry` (crust oxide
    pairs) scales the per-kind mass and concentration with the body's own
    measured/derived crust (see _kind_scale); empty -> the flat legacy
    values, byte-identical.
    """
    width, height = terrain.shape
    id_grid = np.full((width, height), -1, dtype=np.int16)
    # float64: mass conservation is a firewall-tested invariant (P1-T05);
    # float32 accumulation noise would blur it over long runs.
    abundance = np.zeros((width, height), dtype=np.float64)
    passable = passable_mask(terrain)
    mare_cells = (
        np.argwhere(mare & passable) if mare is not None else np.zeros((0, 2), dtype=int)
    )
    area_scale = (width * height) / _REFERENCE_CELLS * max(0.25, resource_rich)
    fields: list[DepositField] = []

    rng = rngs.get("deposits")
    next_id = 0
    for kind in RESOURCE_KINDS:
        scale = _kind_scale(kind, chemistry)
        conc = _kind_concentration(kind, chemistry)
        target = max(1, round(_FIELDS_PER_KIND[kind] * area_scale))
        placed = 0
        attempts = 0
        while placed < target and attempts < 40 * target:
            attempts += 1
            if kind == "metal_ore" and len(mare_cells) > 0 and rng.random() < _MARE_METAL_BIAS:
                cx, cy = (int(v) for v in mare_cells[int(rng.integers(len(mare_cells)))])
            else:
                cx = int(rng.integers(0, width))
                cy = int(rng.integers(_BLOB_RADIUS, height - _BLOB_RADIUS))
            if not passable[cx, cy]:
                continue
            field = DepositField(
                id=next_id,
                kind=kind,
                center=(cx, cy),
                hardness=KIND_HARDNESS[kind],
                concentration=conc,
            )
            for dx in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
                for dy in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
                    x, y = (cx + dx) % width, cy + dy
                    if not (0 <= y < height) or not passable[x, y]:
                        continue
                    if id_grid[x, y] != -1:
                        continue
                    dist = max(abs(dx), abs(dy))
                    frac = 1.0 - dist / (_BLOB_RADIUS + 1.0)
                    if frac <= 0.0:
                        continue
                    jitter = 0.75 + 0.5 * float(rng.random())
                    kg = _BASE_ABUNDANCE[kind] * scale * frac * jitter
                    if kg < _BLOB_FLOOR:
                        continue
                    id_grid[x, y] = next_id
                    abundance[x, y] = kg
            fields.append(field)
            next_id += 1
            placed += 1
    return fields, id_grid, abundance
