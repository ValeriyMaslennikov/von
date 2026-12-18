"""Real-scale planetary survey map + local 3D terrain patch (owner directive
2026-12-04: "карта должна быть как настоящая... сама карта — просто плоскость").

The planet map is a FLAT, true-scale chart of the WHOLE surface — a web-
Mercator square rendered by the sim (the client only displays it, I-8). Its
resolution is geographic (MAP_WIDTH px around the equator: ~5.5-23 km/px for
the catalog radii), not the mining grid's 256x128 cells: the survey chart is
what a probe's orbital imagery would look like.

Everything the map shows is the WORLD's own truth, re-rendered at a higher
resolution:
  - heights: the sim grid bilinearly upsampled + one finer noise octave +
    the planet's own crater population drawn at pixel scale;
  - terrain classes: the sim's classification, upsampled;
  - mare provinces and deposits: the sim's masks/fields, softly tinted;
  - hillshade: analytic slope shading (a real survey-map look).

The local 3D patch (`region_patch`) is the "3D section" shown on a map
click: PATCH_KM kilometres of true-scale landscape (PATCH_N samples per
side), true-aspect kilometre heights, the same craters, per-subcell terrain
codes, and the patch-local kilometre offsets of deposits/units. It is
PRESENTATION of the same truth: the rover state machine still lives on the
coarse mining grid (documented class-C, spec 11.3).

Array convention (both renderers): (axis0 = east / x, axis1 = north / y),
matching the sim grid [x=lon, y=lat].

RNG discipline (invariant I-3): both renderers own their RngRegistry
(stream_seed(seed, "map:<planet>") / "region:<planet>:<cx>:<cy>") and NEVER
draw from the surface's registry -- generating a map or a patch must not
perturb the simulation's determinism (tested by tests/test_mapgen.py).
"""

from __future__ import annotations

import struct
import zlib
from typing import Any

import numpy as np

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.world import deposits as deposits_mod
from vnp_sim.world import geochem as geochem_mod
from vnp_sim.world import terrain as terrain_mod

# --- Map geometry (web Mercator square, like every slippy-map viewer) ---
MAP_WIDTH = 2048  # square side; equator resolution = circumference / MAP_WIDTH
MAP_LAT_CAP_DEG = 85.0511  # web-Mercator latitude cap (EPSG:3857)

# --- Local 3D patch geometry ---
# The section must read as a real landscape, not a floating tile: a fixed
# kilometre span (independent of the mining-grid cell size) so a ground-level
# camera sees terrain run to the horizon, with the detail noise tapered to
# zero at the edges (a smooth, fog-friendly rim).
PATCH_KM = 160.0  # across the section (±80 km from the clicked point)
PATCH_N = 384  # height samples per side -> ~417 m subcells (256 left the
# close-up ground reading as smooth bilinear sheets between the craters)
# --- Far ring: coarse terrain continuing the section out to the horizon ---
# Owner directive 2026-12-05: the section must not read as a plate floating
# in the void — the games hide the plate edge with an LOD ring that runs to
# the horizon and haze. The ring is the SAME truth as the section (bilinear
# sim grid + the planet's own craters + coarse detail), just sampled on a
# polar grid; the curvature drop (R - sqrt(R^2 - d^2)) is applied by the
# client, which knows the planet radius.
FAR_SECTORS = 96
FAR_RING_MULTS = (0.98, 1.8, 2.6, 3.6, 5.0)  # of PATCH_KM/2 -> ~400 km outer

# --- Atmosphere model (presentation truth, documented class-C) ---
# Presence of a retained atmosphere is NOT derivable from mass/temperature
# alone (Mars kept a veil, Titan kept a thick one, the Moon lost everything),
# but RETENTION is a physics inequality: a body holds N2 if its escape
# velocity dominates the thermal speed of the gas at its equilibrium
# temperature. The model:
#   temp > +120 C            -> baked/scorched, no volatiles;
#   v_esc < 7 v_rms(N2)      -> airless;
#   v_esc < 14 v_rms(N2)     -> thin, else thick,  v_esc = sqrt(2 g R).
# Calibration against Solar-System bodies: Moon ratio 5.0 -> airless (real:
# airless), Mars 11.6 -> thin (real: thin), Earth 22 -> thick (real: thick),
# Titan 9.1 -> thin (real: thick — a documented model error: Titan's veil is
# photochemistry, not retention).
_BOLTZ = 1.380649e-23
_AMU = 1.66053906660e-27
_M_N2 = 28.0 * _AMU


def atmosphere_for(radius_km: float, gravity_ms2: float, temp_c: float) -> str:
    """Physical retention model (documented class-C, see the block above).

    Returns "" (airless), "thin" or "thick" — the client paints the sky
    from it (black + stars when airless); the rover economy never reads it.
    """
    if temp_c > 120.0:
        return ""  # scorched: volatiles baked off
    t_k = temp_c + 273.15
    v_esc = float(np.sqrt(2.0 * float(gravity_ms2) * float(radius_km) * 1000.0))
    v_rms = float(np.sqrt(3.0 * _BOLTZ * t_k / _M_N2))
    ratio = v_esc / max(v_rms, 1e-6)
    if ratio < 7.0:
        return ""
    if ratio < 14.0:
        return "thin"
    return "thick"


# Detail octaves on the local tangent plane: (frequency, amplitude share).
# Fractal-like: enough high-frequency energy that the section reads as real
# broken ground (slopes of 10-25 deg in the highlands) instead of a smooth
# swell — the old share table put almost all energy into the 80 km octave
# and every normal came out straight up ("поверхность плоская").
# 3D fix (owner 2026-12-07, "the surface view is still hideous"): shift the
# energy share into the MIDDLE octaves (4..16 cells per patch = 8-34 km
# waves) -- exactly the band visible from the working camera height and the
# section framing. "Lakes" fix (owner 2026-12-08b): even the middle octaves
# left a smooth dome (residual roughness at the ~2 km scale is just +-20-30 m;
# the von_lakes_top screenshots read the basins as flat "lakes"). The energy
# moved further down the spectrum: 2-17 km waves now carry ~55% of the relief
# instead of ~26%. The shares' sum grew, but they divide ONE amplitude
# (roughness-driven), so the total relief height is unchanged; the height
# range tests (+-4 km against the sim grid) still pass.
_PATCH_OCTAVES = (
    (2, 0.42), (4, 0.50), (8, 0.58), (16, 0.55), (32, 0.38), (64, 0.24), (128, 0.14),
)
# Sub-cell relief amplitude: the sim's roughness channel (broken-ground
# units) times this factor, km. Highlands (~rough 1.0-2.5) get ~0.75-1.9 km
# of relief; lava-smooth plains (~rough 0.2) stay gentle.
_PATCH_AMP_KM = 0.75
# Fine-crater cap: just under the sim population's own D_MIN (25 km), so the
# section's small impacts never double-draw one the sim grid already holds.
_FINE_CRATER_MAX_KM = 24.0

# --- Survey-map palette (single source; the client displays, never computes) ---
# Per landscape, 5 terrain classes: plains, hills, rocks, cliff, ice.
_PALETTES: dict[str, list[tuple[float, float, float]]] = {
    "hot": [
        (0.76, 0.60, 0.42), (0.63, 0.45, 0.29), (0.49, 0.35, 0.27),
        (0.20, 0.14, 0.12), (0.85, 0.88, 0.92),
    ],
    "icy": [
        (0.73, 0.76, 0.80), (0.58, 0.63, 0.69), (0.43, 0.48, 0.55),
        (0.14, 0.15, 0.18), (0.93, 0.96, 1.00),
    ],
    "rocky": [
        (0.72, 0.66, 0.53), (0.56, 0.48, 0.33), (0.43, 0.41, 0.38),
        (0.18, 0.17, 0.19), (0.87, 0.91, 0.95),
    ],
}
_MARE_DIM = np.array([0.82, 0.82, 0.88])  # basalt provinces render darker
_DEPOSIT_BLEND = 0.50  # survey tint weight of the ore kind over the base color


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    """'#rrggbb' -> (r, g, b) in 0..1."""
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


_KIND_RGB: dict[str, tuple[float, float, float]] = {
    kind: _hex_to_rgb01(code) for kind, code in deposits_mod.KIND_COLOR_HEX.items()
}


def merc_y(lat_deg: float) -> float:
    """Web-Mercator ordinate y = ln(tan(45 deg + lat/2))."""
    rad = np.deg2rad(lat_deg)
    return float(np.log(np.tan(np.pi / 4.0 + rad / 2.0)))


# ---------------- PNG encoding (stdlib zlib; no new dependencies) ------------
def encode_png_rgb(rgb: np.ndarray, level: int = 9) -> bytes:
    """Minimal RGB8 PNG writer: Up-filtered scanlines (compresses smooth
    shaded relief 2-3x better than raw), zlib IDAT."""
    h, w, _ = rgb.shape
    prev = np.zeros_like(rgb[0])
    rows: list[bytes] = []
    for y in range(h):
        filt = (rgb[y].astype(np.int16) - prev.astype(np.int16)) % 256
        rows.append(b"\x02" + filt.astype(np.uint8).tobytes())  # 2 = Up filter
        prev = rgb[y]
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        head = struct.pack(">I", len(data)) + tag + data
        return head + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level))
        + chunk(b"IEND", b"")
    )


# ---------------- shared sampling helpers ----------------
def _sphere_points(width: int, height: int) -> np.ndarray:
    """Unit-sphere Cartesian coordinates of every equirect pixel, (W*H, 3) f32."""
    lon = (np.arange(width) + 0.5) / width * 2.0 * np.pi - np.pi
    lat = np.pi / 2.0 - (np.arange(height) + 0.5) / height * np.pi
    lon_g, lat_g = np.meshgrid(lon, lat, indexing="ij")
    cos_lat = np.cos(lat_g)
    pts = np.stack(
        [cos_lat * np.cos(lon_g), np.sin(lat_g), cos_lat * np.sin(lon_g)], axis=-1
    ).reshape(-1, 3)
    return pts.astype(np.float32)


def _value_noise3(points: np.ndarray, scale: int, rng) -> np.ndarray:
    """3D value noise on unit-sphere points (same construction as terrain.py)."""
    lattice = rng.random((2 * scale + 2, 2 * scale + 2, 2 * scale + 2)).astype(np.float32)
    q = points * scale + scale + 1.0
    i = np.floor(q).astype(np.int32)
    f = q - i
    u = terrain_mod._fade(f[:, 0])
    v = terrain_mod._fade(f[:, 1])
    w = terrain_mod._fade(f[:, 2])

    def corner(dx: int, dy: int, dz: int) -> np.ndarray:
        return lattice[i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz]

    x00 = corner(0, 0, 0) * (1 - u) + corner(1, 0, 0) * u
    x10 = corner(0, 1, 0) * (1 - u) + corner(1, 1, 0) * u
    x01 = corner(0, 0, 1) * (1 - u) + corner(1, 0, 1) * u
    x11 = corner(0, 1, 1) * (1 - u) + corner(1, 1, 1) * u
    y0 = x00 * (1 - v) + x10 * v
    y1 = x01 * (1 - v) + x11 * v
    return (y0 * (1 - w) + y1 * w).astype(np.float32)


def _value_noise2(points: np.ndarray, scale: int, rng) -> np.ndarray:
    """2D value noise for points in [1, 2*scale+1]^2, (P,) float32."""
    lattice = rng.random((2 * scale + 2, 2 * scale + 2)).astype(np.float32)
    i = np.floor(points).astype(np.int32)
    f = points - i
    u = terrain_mod._fade(f[:, 0])
    v = terrain_mod._fade(f[:, 1])
    x00 = lattice[i[:, 0], i[:, 1]]
    x10 = lattice[i[:, 0] + 1, i[:, 1]]
    x01 = lattice[i[:, 0], i[:, 1] + 1]
    x11 = lattice[i[:, 0] + 1, i[:, 1] + 1]
    y0 = x00 * (1 - u) + x10 * u
    y1 = x01 * (1 - u) + x11 * u
    return (y0 * (1 - v) + y1 * v).astype(np.float32)


def _upsample_xwrap(field: np.ndarray, width: int, height: int) -> np.ndarray:
    """Bilinear upsample of a (W, H) grid to (width, height); x wraps, y clamps.

    Sample positions are pixel centers; the antimeridian is seamless (the
    neighbor across x=0 is x=W-1), poles clamp to the edge rows.
    """
    sw, sh = field.shape
    fx = (np.arange(width) + 0.5) / width * sw - 0.5
    fy = (np.arange(height) + 0.5) / height * sh - 0.5
    x0 = np.floor(fx).astype(np.int64)
    y0 = np.floor(fy).astype(np.int64)
    tx = (fx - x0)[:, None]
    ty = (fy - y0)[None, :]
    x0w = x0 % sw
    x1w = (x0 + 1) % sw
    y0c = np.clip(y0, 0, sh - 1)
    y1c = np.clip(y0 + 1, 0, sh - 1)
    a = field[np.ix_(x0w, y0c)]  # (width, height)
    b = field[np.ix_(x1w, y0c)]
    c = field[np.ix_(x0w, y1c)]
    d = field[np.ix_(x1w, y1c)]
    out = a * (1 - tx) * (1 - ty) + b * tx * (1 - ty) + c * (1 - tx) * ty + d * tx * ty
    return out.astype(np.float32)


def _hillshade(heights: np.ndarray, km_per_px_y: float, km_per_px_x: np.ndarray) -> np.ndarray:
    """Analytic slope shading, light from WNW; x wraps, poles clamp."""
    left = np.roll(heights, 1, axis=0)
    right = np.roll(heights, -1, axis=0)
    up = np.concatenate([heights[:, :1], heights[:, :-1]], axis=1)
    down = np.concatenate([heights[:, 1:], heights[:, -1:]], axis=1)
    gx = (right - left) / (2.0 * km_per_px_x)[None, :]
    gy = (down - up) / (2.0 * km_per_px_y)
    slope = np.sqrt(gx * gx + gy * gy)
    return np.clip(0.72 + 3.0 * (-gx * 0.6 - gy * 0.5) - 0.15 * slope, 0.42, 1.22)


def _crater_splat_equirect(
    heights: np.ndarray,
    craters: list[tuple[float, float, float]],
    params: terrain_mod.SurfaceParams,
) -> None:
    """Render the shared crater population into a map-resolution grid (km).

    Per-crater numpy windows (km-sized) keep this fast: a 350 km crater
    touches ~90x90 px, not the whole 2048x1024 plate. x wraps, poles clamp.
    """
    radius_m = params.radius_km
    width, height = heights.shape
    circumference = 2.0 * np.pi * radius_m
    px_lon_km = circumference / width
    px_lat_km = circumference / 2.0 / height
    lon_deg = (np.arange(width) + 0.5) / width * 360.0 - 180.0
    lat_deg = 90.0 - (np.arange(height) + 0.5) / height * 180.0
    transition_km = terrain_mod._COMPLEX_TRANSITION_KM_AT_MOON * 1.62 / params.gravity_ms2
    for lat_c, lon_c, d_km in craters:
        depth_km, rim_km = terrain_mod.crater_geometry(d_km, transition_km)
        cos_lat = max(0.12, float(np.cos(np.deg2rad(lat_c))))
        rx_km = max(px_lon_km, d_km / 2.0 / cos_lat)
        ry_km = max(px_lat_km, d_km / 2.0)
        span_lat = ry_km * 1.75 / radius_m
        lo_y = max(0, int((90.0 - lat_c - span_lat) / 180.0 * height) - 1)
        hi_y = min(height, int((90.0 - lat_c + span_lat) / 180.0 * height) + 2)
        if lo_y >= hi_y:
            continue
        # Local window: rows x ALL columns (x wrap is free with np.roll-free
        # indexing via modular arithmetic on a column-index vector).
        dy_km = (lat_deg[lo_y:hi_y] - lat_c) * radius_m
        ok_rows = np.abs(dy_km) <= ry_km * 1.75
        if not np.any(ok_rows):
            continue
        # Column window (with wrap): dlon in degrees around the center.
        span_lon = rx_km * 1.75 / (radius_m * cos_lat)
        lo_x = int(np.floor((lon_c - span_lon + 180.0) / 360.0 * width)) - 1
        n_x = int(np.ceil((span_lon * 2.0) / 360.0 * width)) + 3
        n_x = min(n_x, width)
        cols = (lo_x + np.arange(n_x)) % width
        dlon_deg = lon_deg[cols] - lon_c
        dlon_deg -= 360.0 * np.round(dlon_deg / 360.0)
        dx_km = dlon_deg * radius_m * cos_lat
        r = np.sqrt(
            (dx_km[:, None] / rx_km) ** 2 + (dy_km[None, :] / ry_km) ** 2
        )
        dh = np.where(
            r < 1.0,
            depth_km * (r * r - 1.0),
            np.where(r < 1.7, rim_km * np.exp(-(((r - 1.0) / 0.22) ** 2)), 0.0),
        )
        heights[np.ix_(cols, np.arange(lo_y, hi_y)[ok_rows])] += dh[
            :, ok_rows
        ].astype(np.float32)


def _deposit_tint_equirect(
    rgb: np.ndarray,
    fields: list,
    params: terrain_mod.SurfaceParams,
) -> None:
    """Soft ore-province tint (survey-chart style), from the fields' centers.

    One numpy window per field; x wraps, poles clamp.
    """
    if not fields:
        return
    radius_m = params.radius_km
    width, height, _ = rgb.shape
    lon_deg = (np.arange(width) + 0.5) / width * 360.0 - 180.0
    lat_deg = 90.0 - (np.arange(height) + 0.5) / height * 180.0
    blob_km = deposits_mod._BLOB_RADIUS * (2.0 * np.pi * radius_m / terrain_mod.DEFAULT_WIDTH)
    for field in fields:
        lat_c = 90.0 - (field.center[1] + 0.5) / terrain_mod.DEFAULT_HEIGHT * 180.0
        lon_c = (field.center[0] + 0.5) / terrain_mod.DEFAULT_WIDTH * 360.0 - 180.0
        cos_lat = max(0.12, float(np.cos(np.deg2rad(lat_c))))
        span_lat = blob_km * 1.4 / radius_m
        lo_y = max(0, int((90.0 - lat_c - span_lat) / 180.0 * height) - 1)
        hi_y = min(height, int((90.0 - lat_c + span_lat) / 180.0 * height) + 2)
        if lo_y >= hi_y:
            continue
        dy_km = (lat_deg[lo_y:hi_y] - lat_c) * radius_m
        span_lon = blob_km * 1.4 / (radius_m * cos_lat)
        lo_x = int(np.floor((lon_c - span_lon + 180.0) / 360.0 * width)) - 1
        n_x = min(width, int(np.ceil((span_lon * 2.0) / 360.0 * width)) + 3)
        cols = (lo_x + np.arange(n_x)) % width
        dlon_deg = lon_deg[cols] - lon_c
        dlon_deg -= 360.0 * np.round(dlon_deg / 360.0)
        dx_km = dlon_deg * radius_m * cos_lat
        r = np.sqrt(
            (dx_km[:, None] / blob_km) ** 2 + (dy_km[None, :] / blob_km) ** 2
        )
        w = (np.clip(1.0 - r, 0.0, 1.0) ** 1.5 * _DEPOSIT_BLEND)[..., None]
        col = np.array(_KIND_RGB[field.kind], dtype=np.float32) * 255.0
        target = rgb[np.ix_(cols, np.arange(lo_y, hi_y))].astype(np.float32)
        rgb[np.ix_(cols, np.arange(lo_y, hi_y))] = (
            target * (1.0 - w[None, :, :]) + col[None, None, :] * w[None, :, :]
        ).astype(np.uint8)


def _palette_stops_for(params: terrain_mod.SurfaceParams) -> np.ndarray:
    """The survey-chart color stops for THIS body (N26: chemistry-driven).

    A body that carries its crust chemistry (real bodies: Class-A tables;
    seeded worlds: measured-band draws, geochem.py) paints in its OWN hues
    -- the oxides blend into the mineral endmembers, so an FeO-rich dust
    reads rust-red and an Al2O3-rich crust reads light feldspathic gray.
    Every legacy/unknown body (empty chemistry) keeps the fixed per-
    landscape palettes byte-identically.
    """
    if params.chemistry:
        return np.array(
            geochem_mod.palette_stops(params.chemistry, params.landscape),
            dtype=np.float32,
        )
    return np.array(
        _PALETTES.get(params.landscape, _PALETTES["rocky"]), dtype=np.float32
    )


def _terrain_rgb(
    heights: np.ndarray,
    shade: np.ndarray,
    mare_f: np.ndarray,
    params: terrain_mod.SurfaceParams,
) -> np.ndarray:
    """Hypsometric survey coloring: continuous height ramp over the planet's
    own relief range, slope-darkened escarpments, polar ice, darker mare
    floors. No per-cell class boundaries: the chart reads as physiography,
    not as the mining grid (classes stay in the patch and the HUD).
    """
    stops = _palette_stops_for(params)
    width, height = heights.shape
    h_lo = float(heights.min())
    h_span = max(1e-6, float(heights.max()) - h_lo)
    h_norm = np.clip((heights - h_lo) / h_span, 0.0, 1.0)
    xp = np.linspace(0.0, 1.0, len(stops))
    col = np.stack(
        [np.interp(h_norm, xp, stops[:, c]) for c in range(3)], axis=-1
    )  # (W, H, 3) continuous ramp
    # Steep escarpments darken (rocks -> cliff); hillshade adds the light.
    left = np.roll(heights, 1, axis=0)
    right = np.roll(heights, -1, axis=0)
    up = np.concatenate([heights[:, :1], heights[:, :-1]], axis=1)
    down = np.concatenate([heights[:, 1:], heights[:, -1:]], axis=1)
    circumference = 2.0 * np.pi * params.radius_km
    km_x = np.maximum(
        0.2, circumference / width * np.cos(np.deg2rad(lat_deg_rows(height)))
    )
    gx = (right - left) / (2.0 * km_x)[None, :]
    gy = (down - up) / (2.0 * circumference / 2.0 / height)
    slope = np.sqrt(gx * gx + gy * gy)
    rock_w = np.clip((slope - 0.35) / 0.25, 0.0, 1.0) * 0.30
    cliff_w = np.clip((slope - terrain_mod._SLOPE_CLIFF) / 0.2, 0.0, 1.0) * 0.45
    dark = 1.0 - np.clip(rock_w + cliff_w, 0.0, 0.6)
    col = col * dark[..., None]
    # Polar ice (physiographic: the same latitude rules as classify_terrain).
    lat = lat_deg_rows(height)[None, :]
    if params.landscape == "icy":
        icy = np.abs(lat) > 55.0
    elif params.temp_c < -60.0:
        icy = np.abs(lat) > 78.0
    else:
        icy = np.zeros((1, height), dtype=bool)
    ice_col = np.array(stops[4], dtype=np.float32)
    icy_w = np.broadcast_to(icy.astype(np.float32), (width, height))[..., None]
    icy_f = icy_w * 0.75  # (W, H, 1)
    col = col * (1.0 - icy_f) + ice_col[None, None, :] * icy_f
    # Mare floors darken (soft mask, so province edges stay smooth).
    dim = 1.0 - (1.0 - _MARE_DIM)[None, None, :] * mare_f[..., None]
    col = col * dim
    col = col * (0.72 + 0.48 * h_norm[..., None]) * shade[..., None]
    return np.clip(col * 255.0, 0, 255).astype(np.uint8)


def lat_deg_rows(height: int) -> np.ndarray:
    """Center latitude (deg) of every equirect row."""
    return 90.0 - (np.arange(height) + 0.5) / height * 180.0


def generate_map(
    surface,  # WorldState (duck-typed: heights/mare/rough/terrain/craters/...)
    seed: int,
    planet_id: str,
) -> tuple[bytes, dict[str, Any]]:
    """Whole-planet web-Mercator survey chart -> (png_bytes, meta).

    Deterministic per (seed, planet); consumes only its own rng streams
    ("map:<planet>": fine detail). One-time cost of a few seconds per planet,
    cached by the gateway for the session.
    """
    params: terrain_mod.SurfaceParams = surface.params
    width = MAP_WIDTH
    height = MAP_WIDTH // 2
    rngs = RngRegistry(stream_seed(seed, f"map:{planet_id}"))

    # 1) Base field: the sim grid (the TRUTH) bilinearly upsampled.
    heights = _upsample_xwrap(surface.heights, width, height)
    # 2) One finer octave the mining grid cannot resolve (~60-240 km features).
    pts = _sphere_points(width, height)
    detail = _value_noise3(pts, 96, rngs.get("map:detail")).reshape(width, height)
    detail -= detail.mean()
    std = float(detail.std())
    if std > 1e-9:
        detail /= std
    heights += detail * terrain_mod.relief_km_for(params.gravity_ms2) * 0.018
    del pts
    # 3) The planet's OWN craters at pixel scale (no rng draws, I-3).
    _crater_splat_equirect(heights, surface.craters, params)

    # 4) Shading + hypsometric survey colors (continuous, physiographic).
    circumference = 2.0 * np.pi * params.radius_km
    px_lon_km = circumference / width
    px_lat_km = circumference / 2.0 / height
    lat_deg_rows = 90.0 - (np.arange(height) + 0.5) / height * 180.0
    km_per_px_x = np.maximum(0.2, px_lon_km * np.cos(np.deg2rad(lat_deg_rows)))
    shade = _hillshade(heights, px_lat_km, km_per_px_x)
    mare_f = _upsample_xwrap(surface.mare.astype(np.float32), width, height)
    rgb = _terrain_rgb(heights, shade, mare_f, params)
    # 5) Soft ore-province tint on top (survey-chart convention).
    _deposit_tint_equirect(rgb, list(surface.deposit_fields), params)

    # 6) Equirect -> web-Mercator square (bilinear row blend; columns 1:1).
    y_top = merc_y(MAP_LAT_CAP_DEG)
    dest = (np.arange(MAP_WIDTH) + 0.5) / MAP_WIDTH
    my = y_top * (1.0 - 2.0 * dest)
    lat = np.degrees(2.0 * np.arctan(np.exp(my)) - np.pi / 2.0)
    src = np.clip((90.0 - lat) / 180.0 * height, 0.0, height - 1.0)
    r0 = np.floor(src).astype(np.int64)
    r1 = np.clip(r0 + 1, 0, height - 1)
    t = (src - r0)[None, :, None]
    blended = rgb[:, r0, :] * (1.0 - t) + rgb[:, r1, :] * t  # (W, MAP_W, 3)
    img = np.transpose(blended, (1, 0, 2))  # (rows=MAP_W, cols=W, 3)

    png = encode_png_rgb(np.ascontiguousarray(img))
    meta = {
        "proj": "mercator",
        "lat_cap_deg": MAP_LAT_CAP_DEG,
        "map_w": MAP_WIDTH,
        "map_h": MAP_WIDTH,
        "km_per_px": round(circumference / MAP_WIDTH, 3),
        "radius_km": params.radius_km,
    }
    return png, meta


# ---------------- the local 3D patch ----------------
def region_far_ring(
    surface,
    seed: int,
    planet_id: str,
    cx: int,
    cy: int,
) -> dict[str, Any]:
    """Coarse terrain continuing the section to the horizon (owner 2026-12-05).

    A polar grid around the clicked cell: FAR_RING_MULTS * (PATCH_KM/2)
    radii x FAR_SECTORS sectors. Same truth as the section — bilinear sim
    grid + the planet's own craters — plus coarse detail noise that ramps
    in from the seam (the section's own detail tapers to zero at its rim,
    so the two meshes meet continuously). The client drops every vertex by
    the sphere-cap curvature (R - sqrt(R^2 - d^2)); heights here are the
    tangent-plane km values, like the section's.

    Own rng stream "region-far:<planet>:<cx>:<cy>" (invariant I-3).
    """
    params: terrain_mod.SurfaceParams = surface.params
    width, height = surface.width, surface.height
    cx = int(cx) % width
    cy = int(cy) % height
    # One section per mining cell (owner 2026-12-05: streaming must tile).
    # The old fixed 160 km section did not match the 40-184 km mining cells:
    # a neighbour at cell+1 was drawn 160 km away instead of cell_km, so the
    # ring overlapped/gapped and never lined up with the camera's cell.
    circumference = 2.0 * np.pi * params.radius_km
    cell_km = circumference / width
    patch_km = round(cell_km, 3)
    half_km = patch_km / 2.0
    radii_km = [half_km * m for m in FAR_RING_MULTS]
    rngs = RngRegistry(stream_seed(seed, f"region-far:{planet_id}:{cx}:{cy}"))

    cell_km = circumference / width

    # Vertex local-tangent offsets (+east, +north), km — (rings, sectors).
    ang = (np.arange(FAR_SECTORS) + 0.5) / FAR_SECTORS * 2.0 * np.pi
    r = np.array(radii_km)[:, None]
    east = (np.cos(ang)[None, :] * r)
    north = (np.sin(ang)[None, :] * r)

    # Continuous sim-grid coordinates (x wraps, y clamps) — same as the patch.
    fx = ((cx + 0.5) + east / cell_km) % width
    fy = np.clip((cy + 0.5) - north / cell_km, 0.0, height - 1.0)
    ix = np.floor(fx).astype(np.int64)
    tx = (fx - ix).astype(np.float32)
    ix1 = (ix + 1) % width
    iy = np.floor(fy).astype(np.int64)
    ty = (fy - iy).astype(np.float32)
    iy1 = np.clip(iy + 1, 0, height - 1)

    def _bilinear(field: np.ndarray) -> np.ndarray:
        # Pairwise fancy indexing: every (ring, sector) vertex is one sample.
        txr, tyr = tx.ravel(), ty.ravel()
        h00 = field[ix.ravel(), iy.ravel()]
        h10 = field[ix1.ravel(), iy.ravel()]
        h01 = field[ix.ravel(), iy1.ravel()]
        h11 = field[ix1.ravel(), iy1.ravel()]
        flat = (
            h00 * (1 - txr) * (1 - tyr)
            + h10 * txr * (1 - tyr)
            + h01 * (1 - txr) * tyr
            + h11 * txr * tyr
        )
        return flat.reshape(east.shape).astype(np.float32)

    heights = _bilinear(surface.heights)
    rough = _bilinear(surface.rough)

    # Coarse detail: two value-noise octaves anchored to the ring uv (~100 km
    # and ~25 km wavelengths), ramping in over 40 km from the seam where the
    # section's own detail fades out. Std-normalised like the patch's detail.
    far_km = radii_km[-1]
    amp = rough.clip(0.15, 2.5) * _PATCH_AMP_KM * 0.5
    ramp = np.clip((r - half_km) / 40.0, 0.0, 1.0)
    detail = np.zeros_like(heights)
    u = ((east / far_km + 1.0) * 0.5).astype(np.float32)
    v = ((north / far_km + 1.0) * 0.5).astype(np.float32)
    for oi, (sc, share) in enumerate(((3, 0.6), (12, 0.4))):
        q = np.stack(
            [(u * sc + sc + 1.0).ravel(), (v * sc + sc + 1.0).ravel()],
            axis=-1,
        )
        n2 = _value_noise2(q, sc, rngs.get(f"far:oct{oi}")).reshape(heights.shape)
        detail += share * n2
    std = float(detail.std())
    if std > 1e-9:
        detail = detail / std
    heights = heights + detail * amp * ramp

    # The planet's own craters (same model as the section, full strength —
    # craters are large-scale and never tapered).
    lat0 = 90.0 - (cy + 0.5) / height * 180.0
    lon0 = (cx + 0.5) / width * 360.0 - 180.0
    cos_lat0 = max(0.12, float(np.cos(np.deg2rad(lat0))))
    transition_km = terrain_mod._COMPLEX_TRANSITION_KM_AT_MOON * 1.62 / params.gravity_ms2
    for lat_c, lon_c, d_km in surface.craters:
        dlon = lon_c - lon0
        dlon -= 360.0 * round(dlon / 360.0)
        px = dlon * params.radius_km * cos_lat0
        py = (lat_c - lat0) * params.radius_km
        depth_km, rim_km_c = terrain_mod.crater_geometry(d_km, transition_km)
        rx = max(1.0, d_km / 2.0 / max(0.12, float(np.cos(np.deg2rad(lat_c)))))
        ry = max(1.0, d_km / 2.0)
        if abs(px) > far_km + 1.7 * rx or abs(py) > far_km + 1.7 * ry:
            continue
        rr = np.sqrt(((east - px) / rx) ** 2 + ((north - py) / ry) ** 2)
        heights += np.where(rr < 1.0, depth_km * (rr * rr - 1.0), 0.0)
        heights += np.where(
            (rr >= 1.0) & (rr < 1.7), rim_km_c * np.exp(-(((rr - 1.0) / 0.22) ** 2)), 0.0
        )

    # Terrain codes: slope from the polar grid (radial + tangential steps) +
    # the roughness class, mirroring the section's thresholds.
    dr = np.diff(np.array([0.0, *radii_km]))[:, None]  # radial step per ring
    dt = 2.0 * np.pi * r / FAR_SECTORS  # tangential step per ring
    slope = np.zeros_like(heights)
    slope[:-1, :] = np.maximum(
        slope[:-1, :], np.abs(np.diff(heights, axis=0)) / np.maximum(dr[1:], 0.5)
    )
    slope[:, :-1] = np.maximum(
        slope[:, :-1], np.abs(np.diff(heights, axis=1)) / np.maximum(dt, 0.5)
    )
    codes = np.zeros(heights.shape, dtype=np.uint8)
    codes[(slope > 0.15) | (rough >= terrain_mod._ROUGH_HILLS)] = terrain_mod.TERRAIN_HILLS
    codes[(slope > 0.35) | (rough >= terrain_mod._ROUGH_ROCKS)] = terrain_mod.TERRAIN_ROCKS
    codes[slope > terrain_mod._SLOPE_CLIFF] = terrain_mod.TERRAIN_CLIFF
    if params.landscape == "icy":
        lat_rows = 90.0 - (fy / height) * 180.0
        cold = np.abs(lat_rows) > 55.0
        codes[cold & (codes != terrain_mod.TERRAIN_CLIFF)] = terrain_mod.TERRAIN_ICE

    return {
        "sectors": FAR_SECTORS,
        "radii_km": [round(float(v), 2) for v in radii_km],
        "heights": [[round(float(v), 3) for v in row] for row in heights],
        "codes": codes.tolist(),
    }


def region_patch(
    surface,
    seed: int,
    planet_id: str,
    cx: int,
    cy: int,
    lod: bool = False,
) -> dict[str, Any]:
    """True-scale 3D terrain section around sim cell (cx, cy).

    The section is a real landscape, not a tile: PATCH_KM kilometres across
    (a ground-level camera sees terrain run to the horizon), PATCH_N height
    samples per side (~625 m subcells), heights in kilometres on a
    true-aspect grid so the client renders them WITHOUT vertical
    exaggeration. Deterministic per (seed, planet, cell); owns its rng
    streams and never touches the surface's (invariant I-3). Arrays are
    [i=east][j=north] like the sim grid; the fine detail fades to zero at
    the rim so the mesh edge stays smooth under fog.

    lod=True (2026-12-05): a NEIGHBOUR patch for the client's streaming ring
    -- quarter resolution, no horizon ring. The heights still come from the
    SAME base field, so a lod patch meets the full patch edge within the
    interpolation tolerance and the client hides the seam with skirts.
    """
    params: terrain_mod.SurfaceParams = surface.params
    width, height = surface.width, surface.height
    cx = int(cx) % width
    cy = int(cy) % height
    n = PATCH_N // 4 if lod else PATCH_N
    rngs = RngRegistry(stream_seed(seed, f"region:{planet_id}:{cx}:{cy}"))

    circumference = 2.0 * np.pi * params.radius_km
    cell_km = circumference / width  # equatorial cell size (lat cells match)
    # One section per mining cell: the streamed ring tiles exactly. The old
    # fixed 160 km section was 24 km wider than this planet's 136 km cell,
    # so neighbour patches were placed 160 km apart and left a gap/overlap.
    patch_km = round(cell_km, 3)
    sub_km = patch_km / n
    half_km = patch_km / 2.0

    # Sample offsets from the clicked cell's centre, km (+east, +north).
    east_km = (np.arange(n) + 0.5 - n / 2.0) * sub_km
    north_km = (n / 2.0 - np.arange(n) - 0.5) * sub_km
    # Continuous sim-grid coordinates of every sample (x wraps, y clamps).
    fx = ((cx + 0.5) + east_km / cell_km) % width
    fy = np.clip((cy + 0.5) - north_km / cell_km, 0.0, height - 1.0)

    # --- base: bilinear sample of the sim grid at subcell centres ---
    ix = np.floor(fx).astype(np.int64)
    tx = (fx - ix).astype(np.float32)
    ix1 = (ix + 1) % width
    iy = np.floor(fy).astype(np.int64)
    ty = (fy - iy).astype(np.float32)
    iy1 = np.clip(iy + 1, 0, height - 1)

    def _bilinear(field: np.ndarray) -> np.ndarray:
        return (
            field[np.ix_(ix, iy)] * (1 - tx[:, None]) * (1 - ty[None, :])
            + field[np.ix_(ix1, iy)] * tx[:, None] * (1 - ty[None, :])
            + field[np.ix_(ix, iy1)] * (1 - tx[:, None]) * ty[None, :]
            + field[np.ix_(ix1, iy1)] * tx[:, None] * ty[None, :]
        ).astype(np.float32)

    base = _bilinear(surface.heights)  # (n east, n north)

    # --- detail: local-tangent 2D value noise; amplitude comes from the sim's
    #     own roughness channel (broken ground shows as broken relief).
    rough_sub = _bilinear(surface.rough)
    amp = rough_sub.clip(0.15, 2.5) * _PATCH_AMP_KM
    u = (np.arange(n) + 0.5) / n
    gu, gv = np.meshgrid(u, u, indexing="ij")  # (east, north)
    detail = np.zeros((n, n), dtype=np.float32)
    total = sum(a for _, a in _PATCH_OCTAVES)
    for oi, (scale, share) in enumerate(_PATCH_OCTAVES):
        q = np.stack(
            [gu * scale + scale + 1.0, gv * scale + scale + 1.0], axis=-1
        ).reshape(-1, 2)
        detail += (share / total) * _value_noise2(
            q, scale, rngs.get(f"region:oct{oi}")
        ).reshape(n, n)
    std = float(detail.std())
    if std > 1e-9:
        detail /= std
    # Taper the fine relief to zero at the rim (smooth mesh edge under fog).
    rim_km = half_km - np.maximum(np.abs(east_km), np.abs(north_km)[:, None])
    taper = np.clip(rim_km / (patch_km * 0.22), 0.0, 1.0)
    taper = taper * taper * (3.0 - 2.0 * taper)  # smoothstep
    heights = base + detail * amp * taper

    # --- the planet's own craters, rendered in the local tangent frame ---
    lat0 = 90.0 - (cy + 0.5) / height * 180.0
    lon0 = (cx + 0.5) / width * 360.0 - 180.0
    cos_lat0 = max(0.12, float(np.cos(np.deg2rad(lat0))))
    transition_km = terrain_mod._COMPLEX_TRANSITION_KM_AT_MOON * 1.62 / params.gravity_ms2

    # Ночной бенч 2026-12-09: полный патч стоил 578 мс — ~185 штампов
    # кратеров, каждый строил полносеточные numpy-временники (~6 МБ на
    # штамп на сетке 384x384). Поддержка Pike-штампа — r < 1.7 (гауссов
    # вал умирает раньше), поэтому вне окна 1.7-радиусов старый код
    # прибавлял ровный 0.0. Штамп теперь режет ТОЛЬКО свой bounding-box
    # в индексном пространстве — payload бит-идентичен (см. скрипт
    # night_patch_fixture), стоимость падает в ~40 раз.
    def _stamp(
        px: float,
        py: float,
        rx: float,
        ry: float,
        depth_km: float,
        rim_km: float,
        use_taper: bool,
    ) -> None:
        i_lo = max(0, int(np.ceil((px - 1.7 * rx) / sub_km + n * 0.5 - 0.5)))
        i_hi = min(n, int(np.floor((px + 1.7 * rx) / sub_km + n * 0.5 - 0.5)) + 1)
        # north_km decreases with j: index = n/2 - 0.5 - north_km/sub.
        j_lo = max(0, int(np.ceil(n * 0.5 - 0.5 - (py + 1.7 * ry) / sub_km)))
        j_hi = min(n, int(np.floor(n * 0.5 - 0.5 - (py - 1.7 * ry) / sub_km)) + 1)
        if i_lo >= i_hi or j_lo >= j_hi:
            return
        ex = east_km[i_lo:i_hi]
        ny = north_km[j_lo:j_hi]
        r = np.sqrt(
            ((ex[:, None] - px) / rx) ** 2 + ((ny[None, :] - py) / ry) ** 2
        )
        bowl = np.where(r < 1.0, depth_km * (r * r - 1.0), 0.0)
        rim = np.where(
            (r >= 1.0) & (r < 1.7),
            rim_km * np.exp(-(((r - 1.0) / 0.22) ** 2)),
            0.0,
        )
        add = bowl + rim
        if use_taper:
            add = add * taper[i_lo:i_hi, j_lo:j_hi]
        heights[i_lo:i_hi, j_lo:j_hi] += add

    for lat_c, lon_c, d_km in surface.craters:
        dlon = lon_c - lon0
        dlon -= 360.0 * round(dlon / 360.0)
        px = dlon * params.radius_km * cos_lat0
        py = (lat_c - lat0) * params.radius_km
        depth_km, rim_km_c = terrain_mod.crater_geometry(d_km, transition_km)
        rx = max(sub_km, d_km / 2.0 / max(0.12, float(np.cos(np.deg2rad(lat_c)))))
        ry = max(sub_km, d_km / 2.0)
        # Skip only craters whose whole rim (1.7 radii) misses the section:
        # a 350 km basin centred 100 km away still shapes the visible ground.
        if (
            abs(px) > half_km + 1.7 * rx
            or abs(py) > half_km + 1.7 * ry
        ):
            continue
        _stamp(px, py, rx, ry, depth_km, rim_km_c, use_taper=False)

    # --- fine-crater population of the section (owner 2026-12-08b, "озёра"):
    #     the sim's crater list starts at 25 km (the 136 km sim grid cannot
    #     hold smaller impacts), so a 354 m section showed a smooth swell --
    #     depressions read as flat "lakes" (screenshot von_lakes_top). Real
    #     regolith carries the SAME power law (pdf ~ D^-3, terrain.py) down
    #     to small scales: N(D >= 1.5 km) ~ 240 x (25/1.5)^2 x
    #     (patch_area / planet_area) ~ 30 per 136 km cell. These bowls are
    #     drawn PER SECTION from the section's own rng stream (invariant
    #     I-3), in the section's local km frame, with the section's Pike
    #     geometry (crater_geometry) and the rim taper (the patch edge stays
    #     smooth for tiling). Viewer-grade truth: the sim grid (rovers,
    #     trafficability) is untouched, exactly like the detail noise.
    frng = rngs.get("region:finecrat")
    fine_dmin_km = 1.5
    fine_dmax_km = min(_FINE_CRATER_MAX_KM, patch_km * 0.2)
    fine_n = 24 + int(frng.random() * 20)
    for _ in range(fine_n):
        fx_c = (frng.random() - 0.5) * patch_km
        fy_c = (frng.random() - 0.5) * patch_km
        fd = fine_dmin_km / np.sqrt(max(1e-6, 1.0 - 0.985 * frng.random()))
        fd = float(min(fd, fine_dmax_km))
        fdepth, frim = terrain_mod.crater_geometry(fd, transition_km)
        frx = max(sub_km, fd / 2.0)
        _stamp(fx_c, fy_c, frx, frx, fdepth, frim, use_taper=True)

    # Tier 2 (full-res patches only): the power law continues DOWN — real
    # regolith is crater-saturated at small scales. D in [0.7, 1.5) km:
    # N ~ 240 x (25/0.7)^2 x patch/planet area ~ 150 per 136 km cell. These
    # are 2-4 subcells wide (354 m subcells) — the pockmark texture that
    # reads from the ceiling and breaks the "flat lake" foreground at
    # grazing angles. Lod patches (1.4 km subcells) skip the tier: a 1-km
    # bowl is under one cell there and would only alias.
    if not lod:
        fine2_n = 120 + int(frng.random() * 60)
        for _ in range(fine2_n):
            fx_c = (frng.random() - 0.5) * patch_km
            fy_c = (frng.random() - 0.5) * patch_km
            fd = 0.7 / np.sqrt(max(1e-6, 1.0 - 0.985 * frng.random()))
            fd = float(min(fd, 1.5))
            fdepth, frim = terrain_mod.crater_geometry(fd, transition_km)
            frx = max(sub_km, fd / 2.0)
            _stamp(fx_c, fy_c, frx, frx, fdepth, frim, use_taper=True)

    # --- per-subcell terrain codes (slope + the roughness class) ---
    gx_grad = np.gradient(heights, sub_km, axis=0)  # east gradient
    gy_grad = np.gradient(heights, sub_km, axis=1)  # north gradient
    slope = np.sqrt(gx_grad * gx_grad + gy_grad * gy_grad)
    codes = np.zeros((n, n), dtype=np.uint8)  # plains
    codes[(slope > 0.15) | (rough_sub >= terrain_mod._ROUGH_HILLS)] = terrain_mod.TERRAIN_HILLS
    codes[(slope > 0.35) | (rough_sub >= terrain_mod._ROUGH_ROCKS)] = terrain_mod.TERRAIN_ROCKS
    codes[(slope > terrain_mod._SLOPE_CLIFF) | (rough_sub >= terrain_mod._ROUGH_CLIFF)] = (
        terrain_mod.TERRAIN_CLIFF
    )
    if params.landscape == "icy":
        lat_rows = 90.0 - (fy / height) * 180.0  # per north subcell
        cold = np.abs(lat_rows)[None, :] > 55.0
        codes[cold & (codes != terrain_mod.TERRAIN_CLIFF)] = terrain_mod.TERRAIN_ICE

    # --- per-subcell ore presence (the sim's own deposit grid, nearest cell):
    #     the ground shows the ore province where it really is, not a marker
    #     at a cell centre. -1 = barren, else the deposit field id.
    ore = surface.deposit_ids[np.ix_(ix, iy)].astype(np.int16)

    # Night 26: a body with KNOWN planetology (params.atmosphere is not
    # None) publishes its OWN retained-atmosphere class -- the measured
    # fact outranks the class-C escape model exactly where they disagree
    # (a 92-bar CO2 deck is "thick", whatever its 464 C equilibrium says).
    # None (every legacy/unknown body) keeps the model, byte-identical.
    atmosphere_class = (
        params.atmosphere
        if params.atmosphere is not None
        else atmosphere_for(
            params.radius_km, params.gravity_ms2, float(params.temp_c)
        )
    )
    return {
        "planet_id": planet_id,
        "cx": int(cx),
        "cy": int(cy),
        "n": n,
        "patch_km": patch_km,
        "cell_km": round(cell_km, 3),
        "sub_km": round(sub_km, 4),
        "radius_km": params.radius_km,
        "gravity_ms2": params.gravity_ms2,
        "landscape": params.landscape,
        "atmosphere": atmosphere_class,
        # N26: the body's own palette + tectonic class ride the payload
        # (additive keys -- the client paints ONLY what the sim publishes,
        # I-8; a legacy payload without chemistry omits them and the
        # client falls back to its per-landscape mirror).
        "tectonics": params.tectonics,
        "palette": [geochem_mod.rgb_to_hex(s) for s in _palette_stops_for(params)]
        if params.chemistry
        else None,
        # Marker for the client's stream router (lod payloads are neighbours,
        # not the camera's centre section).
        "lod": bool(lod),
        # lod patches skip the horizon ring: the client draws it only around
        # the full-resolution centre patch (neighbours fill out to ~240 km).
        "far_ring": None if lod else region_far_ring(surface, seed, planet_id, cx, cy),
        # Ночной бенч 2026-12-09: питонов цикл round() по 147k значений
        # стоил ~41 мс на патч. Векторизованное округление в float64 —
        # тот же round-half-even, что и round(float(v), 3); фиксации
        # night_patch_fixture подтверждают бит-идентичность JSON.
        "heights": np.round(heights.astype(np.float64), 3).tolist(),
        "terrain": codes.tolist(),
        "ore": ore.tolist(),
        "landing_site": [int(surface.landing_site[0]), int(surface.landing_site[1])],
    }
