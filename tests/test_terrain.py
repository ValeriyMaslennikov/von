"""Sphere terrain generation tests (spec 2.3; PLAN.md P1-T01 sphere upgrade)."""

import numpy as np

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.pathfinding import build_graph, find_path
from vnp_sim.world import terrain
from vnp_sim.world.terrain import SurfaceParams

MOON = SurfaceParams()  # 1737 km, 1.62 m/s^2, -20 C, rocky


def _surface(seed: int, params: SurfaceParams = MOON):
    heights, mare, rough, _craters = terrain.generate_surface(
        RngRegistry(seed), 256, 128, params
    )
    return heights, mare, rough


def test_surface_deterministic_per_seed() -> None:
    a, _, _ = _surface(11)
    b, _, _ = _surface(11)
    c, _, _ = _surface(12)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_heights_are_physical_kilometres() -> None:
    h, mare, _rough = _surface(7)
    assert h.shape == (256, 128)  # [x=lon, y=lat]
    assert mare.shape == (256, 128)
    # Moon-class relief: real range is about -9..+11 km; the generator may
    # overshoot a little on crater rims but never by orders of magnitude.
    assert -25.0 < float(h.min()) < -2.0
    assert 2.0 < float(h.max()) < 25.0
    assert 0.08 < float(mare.mean()) < 0.45  # mare provinces exist, not everywhere


def test_no_seam_at_the_antimeridian() -> None:
    """The 3D-on-sphere sampling leaves no wrap discontinuity.

    The height step across the seam (x=0 vs x=255) must be statistically the
    same as a typical interior neighbor step -- a 2D-noise map would show a
    cliff-like jump there.
    """
    h, _, _ = _surface(42)
    seam = np.abs(h[0, :] - h[-1, :])
    interior = np.abs(h[1:-1, :] - h[2:, :])
    assert float(seam.mean()) < 2.0 * float(interior.mean()) + 1e-6


def test_gravity_scales_relief() -> None:
    """Low-g worlds keep taller mountains (Everest 8.8 km vs Olympus 22 km)."""
    moon_h, _, _ = _surface(5, SurfaceParams(gravity_ms2=1.62))
    earth_h, _, _ = _surface(5, SurfaceParams(radius_km=6371, gravity_ms2=9.81, temp_c=15))
    assert float(moon_h.max()) > 1.8 * float(earth_h.max())


def test_craters_leave_bowls_and_rims() -> None:
    """An old surface is cratered: bowls (negative) below the fBm floor."""
    young, _, _ = _surface(9, SurfaceParams(age_gyr=0.4))
    old, _, _ = _surface(9, SurfaceParams(age_gyr=4.5))
    assert float(old.min()) < float(young.min())  # more craters, deeper bowls
    # The roughness channel sees the rims: cratered worlds are rougher.
    _, _, young_r = _surface(9, SurfaceParams(age_gyr=0.4))
    _, _, old_r = _surface(9, SurfaceParams(age_gyr=4.5))
    assert float(old_r.mean()) > float(young_r.mean())


def test_terrain_codes_and_passable_mask() -> None:
    h, _, rough = _surface(7)
    t = terrain.classify_terrain(h, rough, MOON)
    assert t.shape == (256, 128)
    assert set(np.unique(t)) <= {0, 1, 2, 3, 4}
    passable = terrain.passable_mask(t)
    assert np.array_equal(passable, t != terrain.TERRAIN_CLIFF)
    assert passable.any()


def test_icy_worlds_have_polar_ice() -> None:
    icy = SurfaceParams(temp_c=-150, landscape="icy", gravity_ms2=2.6, radius_km=1800)
    h, _, rough = _surface(3, icy)
    t = terrain.classify_terrain(h, rough, icy)
    assert (t == terrain.TERRAIN_ICE).mean() > 0.2
    # Ice is passable but slow.
    assert terrain.MOVE_DELAY_TICKS[terrain.TERRAIN_ICE] > terrain.MIN_MOVE_DELAY


def test_rover_travel_time_is_distance_over_speed() -> None:
    """The owner's dimension check (2026-12-05): no more half a planet in days.

    A 136 km cell at 5 km/h must take ~27 h, not the old 3 minutes; the
    delay scales with the cell size, and rock fields are slower than plains.
    """
    plains_136 = terrain.move_delay_ticks(136.0, terrain.TERRAIN_PLAINS)
    assert plains_136 == round(136.0 / 5.0 * 60.0)  # 1632 ticks = 27.2 h
    assert terrain.move_delay_ticks(42.6, terrain.TERRAIN_PLAINS) < plains_136
    rocks = terrain.move_delay_ticks(136.0, terrain.TERRAIN_ROCKS)
    assert rocks > plains_136
    # Half a Moon-like planet (128 cells of 42.6 km) is months, not days.
    half_planet_h = 128 * 42.6 / 5.0
    assert half_planet_h > 24 * 30


def test_hot_worlds_have_no_ice() -> None:
    hot = SurfaceParams(temp_c=300, landscape="hot")
    h, _, rough = _surface(3, hot)
    t = terrain.classify_terrain(h, rough, hot)
    assert not (t == terrain.TERRAIN_ICE).any()


def test_landing_site_is_low_latitude_plains_in_main_region() -> None:
    h, _, rough = _surface(7)
    t = terrain.classify_terrain(h, rough, MOON)
    x, y = terrain.pick_landing_site(t, h)
    assert 0 <= x < 256 and 0 <= y < 128
    assert t[x, y] == terrain.TERRAIN_PLAINS
    assert (x, y) in terrain.largest_component(t)
    # Prefers the sun-rich equatorial band.
    assert abs(terrain.lat_of_col(y, 128)) < 45.0


def test_world_maps_have_dominant_region() -> None:
    for seed in (42, 43, 7):
        h, _, rough = _surface(seed)
        t = terrain.classify_terrain(h, rough, MOON)
        region = terrain.largest_component(t)
        passable = int((t != terrain.TERRAIN_CLIFF).sum())
        assert passable > 0.5 * t.size  # not shredded into pockets
        assert len(region) >= 0.6 * passable  # one dominant connected region


def test_pathfinding_wraps_across_the_antimeridian() -> None:
    """The wrap is a road, not a wall: x=255 and x=0 are direct neighbors."""
    h, _, rough = _surface(42)
    t = terrain.classify_terrain(h, rough, MOON)
    graph = build_graph(t)
    wrap_edges = [
        (y, x0, x1)
        for y in range(t.shape[1])
        for x0, x1 in ((255, 0),)
        if (x0, y) in graph and (x1, y) in graph and graph.has_edge((x0, y), (x1, y))
    ]
    assert wrap_edges, "no passable crossing at the antimeridian"
    y, _, _ = wrap_edges[0]
    path = find_path(graph, (255, y), (0, y))
    assert path == [(255, y), (0, y)]  # one step across the seam


def test_sphere_points_are_unit_vectors() -> None:
    pts = terrain._sphere_points(8, 4)
    assert pts.shape == (32, 3)
    assert np.allclose(np.linalg.norm(pts, axis=1), 1.0)
