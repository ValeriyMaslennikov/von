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
from vnp_sim.world.terrain import passable_mask

# The three MVP resource kinds (PLAN.md 4.3; names aligned with spec 2.4).
RESOURCE_KINDS = ("regolith", "metal_ore", "silicates")

# Spec 2.4-style factual properties per kind (hardness drives mining time).
KIND_HARDNESS = {"regolith": 2.0, "metal_ore": 6.0, "silicates": 5.0}
KIND_CONCENTRATION = {"regolith": 0.18, "metal_ore": 0.32, "silicates": 0.24}

# Viewer colors (hex) per kind — presentation only, never logic.
KIND_COLOR_HEX = {"regolith": "#8a7f6a", "metal_ore": "#4f83c2", "silicates": "#5da05b"}

# How many deposit fields to generate per kind.
_FIELDS_PER_KIND = {"regolith": 5, "metal_ore": 3, "silicates": 4}

# Blob shape: abundance falls off with Chebyshev distance from the center.
_BLOB_RADIUS = 6
_BLOB_FLOOR = 5.0  # kg per cell below which a cell is "depleted" for agents
_BASE_ABUNDANCE = {"regolith": 150.0, "metal_ore": 300.0, "silicates": 220.0}


class DepositField(NamedTuple):
    """Scalar facts of one deposit field; abundance lives in the grid."""

    id: int
    kind: str
    center: tuple[int, int]
    hardness: float
    concentration: float


def generate_deposits(
    rngs: RngRegistry, terrain: np.ndarray
) -> tuple[list[DepositField], np.ndarray, np.ndarray]:
    """Generate deposit fields -> (fields, id_grid, abundance_grid).

    `id_grid[x, y]` is the deposit id covering that cell (-1 = none);
    `abundance_grid[x, y]` is the remaining kg in that cell.
    """
    size = terrain.shape[0]
    id_grid = np.full((size, size), -1, dtype=np.int16)
    # float64: mass conservation is a firewall-tested invariant (P1-T05);
    # float32 accumulation noise would blur it over long runs.
    abundance = np.zeros((size, size), dtype=np.float64)
    passable = passable_mask(terrain)
    fields: list[DepositField] = []

    rng = rngs.get("deposits")
    next_id = 0
    for kind in RESOURCE_KINDS:
        placed = 0
        attempts = 0
        while placed < _FIELDS_PER_KIND[kind] and attempts < 200:
            attempts += 1
            cx = int(rng.integers(_BLOB_RADIUS, size - _BLOB_RADIUS))
            cy = int(rng.integers(_BLOB_RADIUS, size - _BLOB_RADIUS))
            if not passable[cx, cy]:
                continue
            field = DepositField(
                id=next_id,
                kind=kind,
                center=(cx, cy),
                hardness=KIND_HARDNESS[kind],
                concentration=KIND_CONCENTRATION[kind],
            )
            for dx in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
                for dy in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
                    x, y = cx + dx, cy + dy
                    if not (0 <= x < size and 0 <= y < size) or not passable[x, y]:
                        continue
                    if id_grid[x, y] != -1:
                        continue
                    dist = max(abs(dx), abs(dy))
                    frac = 1.0 - dist / (_BLOB_RADIUS + 1.0)
                    if frac <= 0.0:
                        continue
                    jitter = 0.75 + 0.5 * float(rng.random())
                    kg = _BASE_ABUNDANCE[kind] * frac * jitter
                    if kg < _BLOB_FLOOR:
                        continue
                    id_grid[x, y] = next_id
                    abundance[x, y] = kg
            fields.append(field)
            next_id += 1
            placed += 1
    return fields, id_grid, abundance
