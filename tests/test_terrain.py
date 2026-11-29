"""Terrain generation tests (PLAN.md P1-T01 DoD)."""

import numpy as np

from vnp_sim.core.rng import RngRegistry
from vnp_sim.world import terrain


def test_heightmap_deterministic_per_seed() -> None:
    a = terrain.generate_heightmap(RngRegistry(11), 64)
    b = terrain.generate_heightmap(RngRegistry(11), 64)
    c = terrain.generate_heightmap(RngRegistry(12), 64)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_heightmap_normalized() -> None:
    h = terrain.generate_heightmap(RngRegistry(7), 64)
    assert h.shape == (64, 64)
    assert float(h.min()) >= 0.0
    assert float(h.max()) <= 1.0
    assert float(h.max()) > 0.5  # not a flat degenerate world


def test_terrain_codes_and_passable_mask() -> None:
    h = terrain.generate_heightmap(RngRegistry(7), 64)
    t = terrain.classify_terrain(h)
    assert t.shape == (64, 64)
    assert set(np.unique(t)) <= {0, 1, 2, 3}
    passable = terrain.passable_mask(t)
    assert np.array_equal(passable, t != terrain.TERRAIN_CLIFF)
    assert passable.any()  # a fully impassable world would be unusable


def test_landing_site_is_passable_plains() -> None:
    h = terrain.generate_heightmap(RngRegistry(7), 64)
    t = terrain.classify_terrain(h)
    x, y = terrain.pick_landing_site(t, h)
    assert 0 <= x < 64 and 0 <= y < 64
    assert t[x, y] == terrain.TERRAIN_PLAINS


def test_landing_site_in_largest_component() -> None:
    h = terrain.generate_heightmap(RngRegistry(42), 64)
    t = terrain.classify_terrain(h)
    x, y = terrain.pick_landing_site(t, h)
    assert (x, y) in terrain.largest_component(t)


def test_world_maps_have_dominant_region() -> None:
    for seed in (42, 43, 7):
        h = terrain.generate_heightmap(RngRegistry(seed), 64)
        t = terrain.classify_terrain(h)
        region = terrain.largest_component(t)
        passable = int((t != terrain.TERRAIN_CLIFF).sum())
        assert passable > 2000  # not shredded into pockets
        assert len(region) >= 0.85 * passable  # one dominant connected region
