"""Terrain generation: seeded heightmap + terrain classes (PLAN.md P1-T01; spec 2.3).

Hand-rolled seeded value noise + fBm in numpy (ADR-001: every Python noise library
is dead, archived, or has no wheels for our interpreter; a 64x64 grid is 4096
samples). All randomness flows through the RngRegistry (invariant I-3), so the
same episode seed always yields the same planet.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from vnp_sim.core.rng import RngRegistry

# Terrain classes (spec 2.3: heightmap + surface composition).
TERRAIN_PLAINS = 0
TERRAIN_HILLS = 1
TERRAIN_ROCKS = 2
TERRAIN_CLIFF = 3  # impassable

TERRAIN_NAMES = ("plains", "hills", "rocks", "cliff")

# Movement cost in ticks per tile (PLAN.md P2-T03; terrain -> movement cost).
MOVE_DELAY_TICKS = {TERRAIN_PLAINS: 3, TERRAIN_HILLS: 5, TERRAIN_ROCKS: 8}

MIN_MOVE_DELAY = min(MOVE_DELAY_TICKS.values())

# Height thresholds for classification (tuned for a mid-size airless body).
_ROCK_HEIGHT = 0.66
_HILL_HEIGHT = 0.33
_CLIFF_SLOPE = 0.045

# fBm octaves: (lattice period, amplitude). SMALL period = LOW frequency
# (continent-scale shape) and carries the LARGEST amplitude; high-frequency
# octaves carry small amplitudes so per-tile slopes stay below the cliff
# threshold except along ridge lines. Spectrum calibrated 2026-11-29 across
# seeds 42/43/7: ~33-42% cliffs, one dominant connected region.
_OCTAVES = ((4, 0.55), (8, 0.27), (16, 0.13), (32, 0.05))


def _bilinear(lat: np.ndarray, size: int) -> np.ndarray:
    """Upsample a lattice to (size, size) with bilinear interpolation."""
    p = lat.shape[0] - 1
    xs = np.linspace(0.0, p, size, endpoint=False)
    x0 = xs.astype(int)
    fx = xs - x0
    a = lat[np.ix_(x0, x0)]
    b = lat[np.ix_(x0 + 1, x0)]
    c = lat[np.ix_(x0, x0 + 1)]
    d = lat[np.ix_(x0 + 1, x0 + 1)]
    top = a * (1 - fx)[:, None] + b * fx[:, None]
    bot = c * (1 - fx)[:, None] + d * fx[:, None]
    return top * (1 - fx)[None, :] + bot * fx[None, :]


def generate_heightmap(rngs: RngRegistry, size: int) -> np.ndarray:
    """fBm value noise in [0, 1]; deterministic per (seed, "terrain" streams)."""
    heights = np.zeros((size, size), dtype=np.float32)
    total_amp = sum(amp for _, amp in _OCTAVES)
    for octave, (period, amp) in enumerate(_OCTAVES):
        lattice = rngs.get(f"terrain:oct{octave}").random((period + 1, period + 1))
        heights += (amp / total_amp) * _bilinear(lattice, size).astype(np.float32)
    lo, hi = float(heights.min()), float(heights.max())
    if hi > lo:
        heights = (heights - lo) / (hi - lo)
    return heights


def _slope(heights: np.ndarray) -> np.ndarray:
    """Max absolute height difference to the 4 neighbors."""
    padded = np.pad(heights, 1, mode="edge")
    diffs = [
        np.abs(padded[1:-1, 1:-1] - padded[1:-1, 0:-2]),
        np.abs(padded[1:-1, 1:-1] - padded[1:-1, 2:]),
        np.abs(padded[1:-1, 1:-1] - padded[0:-2, 1:-1]),
        np.abs(padded[1:-1, 1:-1] - padded[2:, 1:-1]),
    ]
    return np.maximum.reduce(diffs)


def classify_terrain(heights: np.ndarray) -> np.ndarray:
    """Height + slope -> terrain class codes (uint8 grid)."""
    size = heights.shape[0]
    slope = _slope(heights)
    terrain = np.full((size, size), TERRAIN_PLAINS, dtype=np.uint8)
    terrain[heights >= _HILL_HEIGHT] = TERRAIN_HILLS
    terrain[heights >= _ROCK_HEIGHT] = TERRAIN_ROCKS
    terrain[slope > _CLIFF_SLOPE] = TERRAIN_CLIFF
    return terrain


def passable_mask(terrain: np.ndarray) -> np.ndarray:
    """Cliff tiles are impassable (PLAN.md P2-T03 pathfinding)."""
    return terrain != TERRAIN_CLIFF


def largest_component(terrain: np.ndarray) -> set[tuple[int, int]]:
    """Largest 4-connected passable region (deterministic BFS flood fill)."""
    size = terrain.shape[0]
    seen = np.zeros((size, size), dtype=bool)
    best: set[tuple[int, int]] = set()
    for sx in range(size):
        for sy in range(size):
            if seen[sx, sy] or terrain[sx, sy] == TERRAIN_CLIFF:
                continue
            component: set[tuple[int, int]] = set()
            queue: deque[tuple[int, int]] = deque([(sx, sy)])
            seen[sx, sy] = True
            while queue:
                cx, cy = queue.popleft()
                component.add((cx, cy))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx_, ny_ = cx + dx, cy + dy
                    if (
                        0 <= nx_ < size
                        and 0 <= ny_ < size
                        and not seen[nx_, ny_]
                        and terrain[nx_, ny_] != TERRAIN_CLIFF
                    ):
                        seen[nx_, ny_] = True
                        queue.append((nx_, ny_))
            if len(component) > len(best):
                best = component
    return best


def pick_landing_site(terrain: np.ndarray, heights: np.ndarray) -> tuple[int, int]:
    """Nearest plains tile to the grid center WITHIN the largest component.

    A real mission lands in a safe region connected to the bulk of the terrain
    (ALHAT-inspired, spec 12.3): guarantees the base is not walled in. Falls
    back to the region tile nearest the center if the component has no plains.
    """
    size = terrain.shape[0]
    cx, cy = size // 2, size // 2
    region = largest_component(terrain)
    if not region:
        return cx, cy  # degenerate all-cliff world
    best: tuple[int, int] | None = None
    best_dist: int | None = None
    for x, y in sorted(region):
        if terrain[x, y] != TERRAIN_PLAINS:
            continue
        dist = abs(x - cx) + abs(y - cy)
        if best_dist is None or dist < best_dist:
            best, best_dist = (x, y), dist
    if best is None:
        best = min(sorted(region), key=lambda p: abs(p[0] - cx) + abs(p[1] - cy))
    return best
