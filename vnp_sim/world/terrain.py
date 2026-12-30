"""Sphere-native terrain generation (spec 2.3; PLAN.md P1-T01, sphere upgrade 2026-12-04).

A planet surface is an equirectangular lon/lat grid covering the WHOLE sphere
(`width` x `height`, 2:1), indexed [x, y] = [lon, lat] like the MVP grid it
replaces. Heights are sampled from 3D value noise on the unit sphere -- there
is no seam at the antimeridian and no pole pinch, the standard practice for
seamless planet textures (Gaia Sky's procedural planetary surfaces; spherical
simplex/perlin sampling). Relief is PHYSICAL, in kilometres, and scales with
surface gravity: mountains on a low-g world stand taller (Olympus Mons ~22 km
at 3.72 m/s^2 vs Everest 8.8 km at 9.81 m/s^2). Impact craters follow a
power-law size-frequency distribution (cumulative N(>D) ~ D^-2 near
equilibrium) with bowl + rim profiles: simple craters have depth/diameter
~1:5, larger craters are shallower (complex, gravity-driven collapse) above a
gravity-dependent transition diameter.

Hand-rolled seeded value noise in numpy (ADR-001: every Python noise library
is dead, archived, or has no wheels for our interpreter). All randomness flows
through the RngRegistry (invariant I-3), so the same episode seed always
yields the same planet.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from vnp_sim.core.rng import RngRegistry

# Terrain classes (spec 2.3: heightmap + surface composition).
TERRAIN_PLAINS = 0
TERRAIN_HILLS = 1
TERRAIN_ROCKS = 2
TERRAIN_CLIFF = 3  # impassable
TERRAIN_ICE = 4  # passable, slow (frost/ice fields of cold worlds)

TERRAIN_NAMES = ("plains", "hills", "rocks", "cliff", "ice")

# Movement cost in relative ticks per tile (PLAN.md P2-T03; terrain ->
# movement cost). These are PATHFINDING WEIGHTS, not calendar time: the
# calendar delay is derived from the tile's physical size and the rover's
# real speed (see ROVER_SPEED_KMH / move_delay_ticks). The order is what
# matters for the path search; the old fixed 3-8 min per 40-180 km tile
# implied 300-3600 km/h and was the dimension error the owner caught
# (2026-12-05: "роверы проезжают полпланеты за несколько дней").
MOVE_DELAY_TICKS = {
    TERRAIN_PLAINS: 3,
    TERRAIN_HILLS: 5,
    TERRAIN_ROCKS: 10,
    TERRAIN_ICE: 4,
}

MIN_MOVE_DELAY = min(MOVE_DELAY_TICKS.values())

# Real rover speeds on the terrain classes (km/h). Apollo LRV averaged ~6
# km/h on flat mare; a 6 t mining rover is slower on hills and much slower
# in rock fields. These turn the strategic grid (40-184 km cells) into
# honest travel times: a 136 km plains cell takes ~27 h, not 3 minutes.
ROVER_SPEED_KMH = {
    TERRAIN_PLAINS: 5.0,
    TERRAIN_HILLS: 3.0,
    TERRAIN_ROCKS: 1.5,
    TERRAIN_ICE: 4.0,
}
# Cliff is impassable; a finite value keeps the dict total for lookups.
ROVER_SPEED_KMH[TERRAIN_CLIFF] = 0.0


def move_delay_ticks(distance_km: float, terrain_code: int) -> int:
    """Calendar ticks (1 tick = 1 sim-minute) to cross ``distance_km``.

    The old fixed ``MOVE_DELAY_TICKS`` were 3-8 ticks for ANY tile, i.e.
    3-8 minutes for a 40-184 km cell (300-3600 km/h). The delay is now
    distance / speed; the terrain weights above stay the pathfinding
    costs. At least one tick so a zero-length step still advances.
    """
    speed = ROVER_SPEED_KMH.get(terrain_code, 0.0)
    if speed <= 0.0:
        return 10**9  # impassable: the graph never routes through it
    return max(1, round(distance_km / speed * 60.0))

# Rover traversability: slopes steeper than ~31 degrees are obstacles for a
# wheeled craft (class-C approximation of real planetary rover slope limits,
# ~25-35 degrees on MER/ExoMars-class vehicles).
_SLOPE_CLIFF = 0.60

# fBm octaves on the unit sphere: (lattice period, amplitude). SMALL period =
# LOW frequency (continent / province scale) and the LARGEST amplitude.
# Period 3 spans ~120 degrees of arc, period 48 ~7.5 degrees.
_OCTAVES = ((3, 1.00), (6, 0.50), (12, 0.25), (24, 0.12), (48, 0.06))

# Mare (basalt province) mask: a separate, even lower frequency channel; mare
# floors sit lower and smoother (lunar maria are lava plains). Metal ore
# prefers them (basalt is iron/titanium rich) -- see deposits.py.
_MARE_SCALE = 2
_MARE_SHARE = 0.28  # share of the surface covered by mare provinces
# Episodic-resurfacing worlds are MOSTLY volcanic plains: Magellan global
# mapping puts ~80% of Venus in volcanic/plain units (Ivanov & Head 2011,
# "Global geological map of Venus", Planet. Space Sci. 59; the TZ's
# episodic class IS the Venus analog) -- the plain share replaces the
# 28% lunar-style mare share for that tectonic class.
_EPISODIC_PLAIN_SHARE = 0.80

# Preserved-crater depletion by tectonic class (night 26, Class-B bands
# from the measured crater inventories):
#   ancient / unknown ("", the legacy default) -> 1.0: the model was
#     CALIBRATED on the ancient crusts (the Moon/Mercury/Mars record).
#   plate-active -> 0.03: Earth's confirmed impact inventory (~190
#     structures, ~70 of them >20 km) sits ~two orders of magnitude below
#     the lunar density -- plate subduction plus erosion erase the record
#     (Grieve & Shoemaker 1994, "The geological record of impacts").
#   episodic -> 0.08: Venus preserves ~940 craters >1.5 km planet-wide
#     (Herrick & Phillips 1994 inventory; global resurfacing ~0.3-1 Gyr
#     ago) -- roughly a hundredfold below the ancient crust.
_CRATER_DEPLETION = {"": 1.0, "ancient": 1.0, "plate-active": 0.03, "episodic": 0.08}
# Thick atmospheres erode bowls by aeolian infill even on an otherwise
# ancient crust (no plate recycling needed): Mars -- a THIN veil -- keeps
# its ancient saturation (depletion 1.0, the measured record), while a
# Titan/Venus-class thick veil fills craters over Gyr. Class-B band; the
# known thick-atmosphere rocky bodies (Venus, Titan) are NOT
# ancient-crust worlds, so the exact ancient+thick factor is unmeasured --
# a conservative half, flagged as an honest band estimate.
_THICK_AIR_EROSION = 0.5

# Regional roughness channel: the grid cell is 40-180 km wide, far too coarse
# for slope alone to decide trafficability (real 30-degree slopes live at
# 10 m - 1 km scale). Local relief over a 5x5-cell window (~200 km on the
# Moon: cratered highlands are rough, lava plains are smooth) stands in for
# the broken ground; crater rims add to it (ejecta blocks). The top band of
# the channel is the impassable "cliff" class, the next band is "rocks".
_ROUGH_WINDOW = 2
_ROUGH_NORM = 0.30  # local relief as a share of the gravity relief scale
_ROUGH_BOOST_RIM = 0.45

# Crater population (power law). Sizes in km (physical), converted per planet.
_CRATER_DMIN_KM = 25.0
_CRATER_DMAX_KM = 350.0
_CRATER_COUNT_REF = 240.0  # craters on a 256x128 grid at age 4.5 Gyr
_CRATER_AGE_REF_GYR = 4.5
_SIMPLE_DEPTH_RATIO = 0.20  # depth = D/5 (Pike 1980; simple-crater morphology)
_RIM_HEIGHT_RATIO = 0.04  # simple craters; complex rims grow ~D^0.3
# Gravity-dependent simple->complex transition: ~18 km on the Moon (1.62 m/s^2),
# ~3 km on Earth (9.81), ~8 km on Mars (3.72) -- roughly proportional to 1/g.
_COMPLEX_TRANSITION_KM_AT_MOON = 29.2  # x (1.62 / g) -> 29 km Moon, 4.8 km Earth

G_EARTH_MS2 = 9.81
EVEREST_KM = 8.8

# Default equirectangular resolution (2:1). 256x128 keeps the cell at ~50-180
# km on the catalog radii (1800-7500 km) and multiplies the scout-era 64x64
# patch area by 8 -- the honest way to give a tonnage fleet more ore.
DEFAULT_WIDTH = 256
DEFAULT_HEIGHT = 128


@dataclass(frozen=True)
class SurfaceParams:
    """Physical facts of one planet's surface (spec 2.3: h, T, P, g, R, C).

    Defaults model an Earth's-Moon-like airless body. The catalog builds one
    per planet from its radius, density and equilibrium temperature.

    Night 26 (TZ-UNIVERSE-REALISM): the planetology channels -- ``tectonics``
    ("plate-active" | "episodic" | "ancient" | "" for legacy/unknown),
    ``atmosphere`` (None = derive by the retention model; "" | "thin" |
    "thick" = a known class, measured for real bodies) and ``chemistry``
    (crust oxide wt% pairs, vnp_sim/world/geochem.py) -- parameterize the
    terrain synthesis, the survey palette and the deposit scaling. All
    three default to "unknown": a surface built without them is
    BYTE-IDENTICAL to the night-25 generator (the VON_SOLAR_LEGACY=1
    differential and every historical SurfaceParams() call shape).
    """

    radius_km: float = 1737.4
    gravity_ms2: float = 1.62
    temp_c: float = -20.0
    age_gyr: float = 4.5
    resource_rich: float = 1.0
    landscape: str = "rocky"  # "hot" | "rocky" | "icy"
    tectonics: str = ""  # "plate-active" | "episodic" | "ancient" | ""
    atmosphere: str | None = None  # None = derive; "" | "thin" | "thick"
    chemistry: tuple[tuple[str, float], ...] = ()  # (oxide, wt%) pairs
    # GEO-8 (night 66, VON_CAUSAL_GEO): the transient planet reference --
    # the derived-world seam. The WorldState constructor reads it to build
    # the typed geological stack (history -> provinces -> typed deposits)
    # and DERIVE the P1-T05 grid from it (deposits.derive_deposits -- one
    # geological truth). NEVER serialized (transient by contract): saves
    # carry the materialized grid, the typed map rebuilds from the seed.
    planet_ref: object | None = None

    @property
    def cell_km(self) -> tuple[float, float]:
        """(equatorial lon-cell width km, lat-cell height km) at default grid."""
        width_km = 2.0 * np.pi * self.radius_km
        return width_km / DEFAULT_WIDTH, width_km / 2.0 / DEFAULT_HEIGHT


def landscape_for_temp(temp_c: float) -> str:
    """Landscape class from equilibrium temperature (class-C banding).

    Water ice is stable against sublimation over geological time below roughly
    150 K (-123 C) in vacuum; Mars-class worlds (-60 C) keep polar caps only.
    """
    if temp_c > 150.0:
        return "hot"
    if temp_c < -110.0:
        return "icy"
    return "rocky"


def gravity_ms2(radius_km: float, density_kg_m3: float) -> float:
    """Surface gravity of a uniform-density sphere: g = (4/3) pi G rho R."""
    g_const = 6.674e-11  # m^3 kg^-1 s^-2
    return (4.0 / 3.0) * np.pi * g_const * density_kg_m3 * radius_km * 1000.0


def lat_of_col(y: int, height: int) -> float:
    """Latitude (deg) of a column's center: y = 0 is the north pole."""
    return 90.0 - (y + 0.5) / height * 180.0


def lon_of_row(x: int, width: int) -> float:
    """Longitude (deg) of a row's center: 0 at x = width/2."""
    return ((x + 0.5) / width * 360.0) - 180.0


def _fade(t: np.ndarray) -> np.ndarray:
    """Smoothstep fade (Perlin) for trilinear interpolation."""
    return t * t * (3.0 - 2.0 * t)


def _value_noise3(points: np.ndarray, scale: int, rng) -> np.ndarray:
    """3D value noise sampled at unit-sphere points, lattice period `scale`."""
    lattice = rng.random((2 * scale + 2, 2 * scale + 2, 2 * scale + 2)).astype(np.float32)
    q = points * scale + scale + 1.0  # -> [1, 2*scale+1]
    i = np.floor(q).astype(np.int32)
    f = q - i
    u = _fade(f[:, 0])
    v = _fade(f[:, 1])
    w = _fade(f[:, 2])

    def corner(dx: int, dy: int, dz: int) -> np.ndarray:
        return lattice[i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz]

    x00 = corner(0, 0, 0) * (1 - u) + corner(1, 0, 0) * u
    x10 = corner(0, 1, 0) * (1 - u) + corner(1, 1, 0) * u
    x01 = corner(0, 0, 1) * (1 - u) + corner(1, 0, 1) * u
    x11 = corner(0, 1, 1) * (1 - u) + corner(1, 1, 1) * u
    y0 = x00 * (1 - v) + x10 * v
    y1 = x01 * (1 - v) + x11 * v
    return y0 * (1 - w) + y1 * w


def _sphere_points(width: int, height: int) -> np.ndarray:
    """Unit-sphere Cartesian coordinates of every cell center, (W*H, 3)."""
    lon = (np.arange(width) + 0.5) / width * 2.0 * np.pi - np.pi
    lat = np.pi / 2.0 - (np.arange(height) + 0.5) / height * np.pi
    lon_g, lat_g = np.meshgrid(lon, lat, indexing="ij")  # (W, H)
    cos_lat = np.cos(lat_g)
    return np.stack(
        [cos_lat * np.cos(lon_g), np.sin(lat_g), cos_lat * np.sin(lon_g)], axis=-1
    ).reshape(-1, 3)


def relief_km_for(gravity: float) -> float:
    """Gravity-scaled relief: supportable mountain height ~ 1/g (capped)."""
    return float(np.clip(EVEREST_KM * G_EARTH_MS2 / gravity, 6.0, 20.0))


def generate_surface(
    rngs: RngRegistry, width: int, height: int, params: SurfaceParams
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[float, float, float]]]:
    """Whole-sphere surface -> (heights_km (W, H), mare bool, rough, craters).

    Deterministic per (seed, planet): the RNG streams are namespaced by the
    caller (RngRegistry of the planet's surface seed). Heights are kilometres
    above the mean level; the fBm is normalized to zero mean / unit spread and
    scaled by the gravity-dependent relief amplitude. The returned crater
    list lets the map/patch renderers re-draw the SAME impacts at their own
    resolution without consuming the stream again (invariant I-3).
    """
    points = _sphere_points(width, height)
    total_amp = sum(amp for _, amp in _OCTAVES)
    fbm = np.zeros(points.shape[0], dtype=np.float32)
    for octave, (scale, amp) in enumerate(_OCTAVES):
        fbm += (amp / total_amp) * _value_noise3(points, scale, rngs.get(f"terrain:oct{octave}"))
    # Normalize to zero mean, unit spread, then scale to physical relief.
    fbm -= fbm.mean()
    std = float(fbm.std())
    if std > 1e-9:
        fbm /= std
    heights = (fbm * relief_km_for(params.gravity_ms2) * 0.18).reshape(width, height)

    # Mare provinces: low, smooth lava plains. Their mask biases metal ore
    # (deposits.py) and darkens the viewer palette.
    # The mask is RELATIVE to the planet's own noise (top share): a fixed
    # threshold on a 6^3 lattice is unstable across seeds (sample mean drifts).
    # Night 26: an episodically resurfaced crust is MOSTLY volcanic plains
    # (Venus ~80%, Magellan; _EPISODIC_PLAIN_SHARE) -- the tectonic class
    # sets the share, unknown/ancient keeps the lunar-calibrated 28%.
    mare_noise = _value_noise3(points, _MARE_SCALE, rngs.get("terrain:mare"))
    plain_share = (
        _EPISODIC_PLAIN_SHARE if params.tectonics == "episodic" else _MARE_SHARE
    )
    mare = (mare_noise > np.quantile(mare_noise, 1.0 - plain_share)).reshape(width, height)
    heights[mare] -= 0.35  # km: mare floors sit below the highlands
    heights[mare] *= 0.82  # and are smoother

    # Night 26, plate-active crust: RIDGES. The one measured plate-active
    # body (Earth) reads as orogenic chains -- linear rough belts where the
    # plates meet -- on top of the generic fBm. A ridged-transform octave
    # (1 - |2n-1|)^2 is the standard ridged-multifractal construction
    # (Musgrave's "ridge noise", the textbook mountain-chain shape):
    # sharp crests, dead valleys, chain-like at the grid scale. Consumes
    # its OWN stream ("terrain:ridge") so only plate-active worlds pay.
    if params.tectonics == "plate-active":
        ridge_noise = _value_noise3(points, 12, rngs.get("terrain:ridge"))
        ridged = ((1.0 - np.abs(2.0 * ridge_noise - 1.0)) ** 2).reshape(width, height)
        # Orogenic belts stand ~1-3 km over their surroundings (the Andes/
        # Himalaya rise 2-5 km above the foreland plains): ~12% of the
        # gravity relief at this grid resolution reads as chains, not domes.
        heights += ridged * relief_km_for(params.gravity_ms2) * 0.12

    # Regional roughness: crater-rim boosts + local relief of the heightmap.
    rim = np.zeros((width, height), dtype=np.float32)
    craters = generate_craters(rngs, params, width, height)
    apply_craters(craters, heights, rim, params)
    norm = max(1e-6, _ROUGH_NORM * relief_km_for(params.gravity_ms2))
    rough = _local_relief_km(heights) / norm + rim
    return heights.astype(np.float32), mare, rough.astype(np.float32), craters


def crater_geometry(d_km: float, transition_km: float) -> tuple[float, float]:
    """(depth_km, rim_km) of one crater — Pike-style bowl + gravity collapse.

    Shared by the grid, the global map and the local 3D patch renderers so all
    three picture the SAME impact population at their own resolutions.
    """
    if d_km < transition_km:
        return _SIMPLE_DEPTH_RATIO * d_km, _RIM_HEIGHT_RATIO * d_km
    # Complex crater: shallower with size (gravity-driven collapse).
    depth_km = _SIMPLE_DEPTH_RATIO * transition_km * np.sqrt(transition_km / d_km)
    rim_km = _RIM_HEIGHT_RATIO * transition_km * (d_km / transition_km) ** 0.3
    return float(depth_km), float(rim_km)


def generate_craters(
    rngs: RngRegistry, params: SurfaceParams, width: int, height: int
) -> list[tuple[float, float, float]]:
    """Draw the impact population -> [(lat_rad, lon_rad, d_km), ...].

    The ONLY rng consumer of the "craters" stream (three draws per crater:
    position, position, size), so every renderer can re-draw the same list at
    its own resolution without touching the stream again (invariant I-3).

    Night 26: the PRESERVED population is tectonics-dependent (see
    _CRATER_DEPLETION) -- an active crust erases its record, the ancient
    crusts keep it. Legacy/unknown tectonics deplete by exactly 1.0, so
    every historical surface draws the identical list.
    """
    rng = rngs.get("craters")
    cell_lon_km, _cell_lat_km = params.cell_km
    area_factor = (width * height) / (DEFAULT_WIDTH * DEFAULT_HEIGHT)
    depletion = _CRATER_DEPLETION.get(params.tectonics, 1.0)
    if params.tectonics and params.atmosphere == "thick":
        # a thick veil erodes even an ancient crust (aeolian infill)
        depletion *= _THICK_AIR_EROSION
    n = int(
        _CRATER_COUNT_REF
        * area_factor
        * (0.5 + params.age_gyr / _CRATER_AGE_REF_GYR)
        * depletion
    )
    d_min_km = min(_CRATER_DMIN_KM, 0.5 * cell_lon_km)
    d_max_km = min(_CRATER_DMAX_KM, 3.0 * cell_lon_km)
    craters: list[tuple[float, float, float]] = []
    for _ in range(n):
        # Uniform on the sphere: sin(lat) uniform.
        lat_rad = float(np.arcsin(2.0 * rng.random() - 1.0))
        lon_rad = float(rng.random() * 2.0 * np.pi - np.pi)
        # Power-law diameter (km): pdf ~ D^-3 -> D = dmin / sqrt(1 - u).
        d_km = d_min_km / np.sqrt(max(1e-6, 1.0 - 0.985 * rng.random()))
        craters.append((lat_rad, lon_rad, float(min(d_km, d_max_km))))
    return craters


def apply_craters(
    craters: list[tuple[float, float, float]],
    heights: np.ndarray,
    rough: np.ndarray,
    params: SurfaceParams,
) -> None:
    """Overlay the crater population onto a cell grid (bowl + rim, wrap in x).

    `rough` (optional grid) receives the rim/ejecta roughness boost that feeds
    the trafficability classification. No rng draws (see generate_craters).
    """
    width, height = heights.shape
    cell_lon_km, cell_lat_km = params.cell_km
    transition_km = _COMPLEX_TRANSITION_KM_AT_MOON * 1.62 / params.gravity_ms2
    for lat_rad, lon_rad, d_km in craters:
        x = int((lon_rad + np.pi) / (2.0 * np.pi) * width) % width
        y = int(min(height - 1, max(0, (np.pi / 2.0 - lat_rad) / np.pi * height)))
        depth_km, rim_km = crater_geometry(d_km, transition_km)
        cos_lat = max(0.15, float(np.cos(lat_rad)))
        rx = max(0.7, d_km / 2.0 / (cell_lon_km * cos_lat))
        ry = max(0.7, d_km / 2.0 / cell_lat_km)
        x_span = int(np.ceil(rx * 1.7))
        y_span = int(np.ceil(ry * 1.7))
        for dy in range(-y_span, y_span + 1):
            yy = y + dy
            if not (0 <= yy < height):
                continue
            for dx in range(-x_span, x_span + 1):
                xx = (x + dx) % width
                r = np.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
                if r >= 1.7:
                    continue
                if r < 1.0:
                    dh = depth_km * (r * r - 1.0)  # parabolic bowl
                else:
                    dh = rim_km * np.exp(-(((r - 1.0) / 0.22) ** 2))
                    if 0.85 < r < 1.25 and rough is not None:
                        rough[xx, yy] += _ROUGH_BOOST_RIM * min(1.0, d_km / 100.0)
                heights[xx, yy] += dh


def _local_relief_km(heights: np.ndarray) -> np.ndarray:
    """Max-minus-min height over a (2w+1)^2 window; x wraps, poles edge-clamped."""
    hmax = heights.copy()
    hmin = heights.copy()
    for dx in range(-_ROUGH_WINDOW, _ROUGH_WINDOW + 1):
        for dy in range(-_ROUGH_WINDOW, _ROUGH_WINDOW + 1):
            if dx == 0 and dy == 0:
                continue
            shifted = np.roll(heights, (dx, dy), axis=(0, 1))
            if dy != 0:
                # do not wrap across the poles
                if dy > 0:
                    shifted[:, -dy:] = heights[:, -1:]
                else:
                    shifted[:, :-dy] = heights[:, :1]
            np.maximum(hmax, shifted, out=hmax)
            np.minimum(hmin, shifted, out=hmin)
    return hmax - hmin


def _slope_km_per_km(heights: np.ndarray, params: SurfaceParams) -> np.ndarray:
    """Max absolute height gradient in km/km (per-column lat width, x wraps)."""
    _, height = heights.shape
    cell_lon_km, cell_lat_km = params.cell_km
    lat_rad = np.pi / 2.0 - (np.arange(height) + 0.5) / height * np.pi
    lon_km = np.maximum(0.15, cell_lon_km * np.cos(lat_rad))  # (H,)
    left = np.roll(heights, 1, axis=0)
    right = np.roll(heights, -1, axis=0)
    up = np.concatenate([heights[:, :1], heights[:, :-1]], axis=1)
    down = np.concatenate([heights[:, 1:], heights[:, -1:]], axis=1)
    gx = np.maximum(np.abs(heights - left), np.abs(heights - right)) / lon_km[None, :]
    gy = np.maximum(np.abs(heights - up), np.abs(heights - down)) / cell_lat_km
    return np.maximum(gx, gy)


# Roughness trafficability bands (broken ground, local-relief units).
_ROUGH_CLIFF = 1.30
_ROUGH_ROCKS = 0.95
_ROUGH_HILLS = 0.55


def classify_terrain(
    heights_km: np.ndarray, rough: np.ndarray, params: SurfaceParams
) -> np.ndarray:
    """Height + slope + sub-cell roughness -> terrain class codes (uint8 (W, H))."""
    width, height = heights_km.shape
    relief_km = relief_km_for(params.gravity_ms2)
    # Gravity also smooths the fine scale: high-g worlds slump their rubble
    # (mass wasting), low-g worlds keep jagged ejecta blocks.
    rough = rough * float(np.clip((G_EARTH_MS2 / params.gravity_ms2) ** 0.25, 0.8, 1.3))
    hill_thr = 0.45 * relief_km
    rock_thr = 0.85 * relief_km
    terrain = np.full((width, height), TERRAIN_PLAINS, dtype=np.uint8)
    terrain[(heights_km >= hill_thr) | (rough >= _ROUGH_HILLS)] = TERRAIN_HILLS
    terrain[(heights_km >= rock_thr) | (rough >= _ROUGH_ROCKS)] = TERRAIN_ROCKS
    slope = _slope_km_per_km(heights_km, params)
    terrain[(slope > _SLOPE_CLIFF) | (rough >= _ROUGH_CLIFF)] = TERRAIN_CLIFF

    # Cold worlds: ice fields (passable, slow). Icy landscapes keep ice down
    # to +-55 deg latitude; Mars-class worlds only get polar caps.
    lat = np.array([lat_of_col(y, height) for y in range(height)])[None, :]
    if params.landscape == "icy":
        icy = np.abs(lat) > 55.0
    elif params.temp_c < -60.0:
        icy = np.abs(lat) > 78.0
    else:
        icy = np.zeros((1, height), dtype=bool)
    # Ice never overrides a cliff (a cliff is a cliff, frost or not).
    terrain[icy & (terrain != TERRAIN_CLIFF)] = TERRAIN_ICE
    return terrain


def passable_mask(terrain: np.ndarray) -> np.ndarray:
    """Cliff tiles are impassable (PLAN.md P2-T03 pathfinding)."""
    return terrain != TERRAIN_CLIFF


def _neighbors(x: int, y: int, width: int, height: int):
    """4-neighbors with antimeridian wrap (x) and clamped poles (y)."""
    yield (x + 1) % width, y
    yield (x - 1) % width, y
    if y > 0:
        yield x, y - 1
    if y < height - 1:
        yield x, y + 1


def largest_component(terrain: np.ndarray) -> set[tuple[int, int]]:
    """Largest 4-connected passable region (deterministic BFS flood fill)."""
    width, height = terrain.shape
    seen = np.zeros((width, height), dtype=bool)
    best: set[tuple[int, int]] = set()
    for sx in range(width):
        for sy in range(height):
            if seen[sx, sy] or terrain[sx, sy] == TERRAIN_CLIFF:
                continue
            component: set[tuple[int, int]] = set()
            queue: deque[tuple[int, int]] = deque([(sx, sy)])
            seen[sx, sy] = True
            while queue:
                cx, cy = queue.popleft()
                component.add((cx, cy))
                for nx_, ny_ in _neighbors(cx, cy, width, height):
                    if not seen[nx_, ny_] and terrain[nx_, ny_] != TERRAIN_CLIFF:
                        seen[nx_, ny_] = True
                        queue.append((nx_, ny_))
            if len(component) > len(best):
                best = component
    return best


def pick_landing_site(
    terrain: np.ndarray,
    heights_km: np.ndarray,
    abundance: np.ndarray | None = None,
) -> tuple[int, int]:
    """A plains tile in the largest connected region, preferring low latitudes
    and PROXIMITY TO SURVEYED ORE (orbital survey, 2026-12-06).

    Lower latitudes get more sun (power) and, on cold worlds, are warmer --
    an honest proxy for the ALHAT-style safe-site selection (spec 12.3).
    GEO-4 (night 62): with a survey map the score rewards cells near
    MEASURED anomalies -- the ship's one orbital pass (footprint-averaged,
    noisy, censored below the detection limit; world.sensing), never the
    raw seeded grid. A noisy pass may miss a field or chase a halo --
    the honest cost of prospecting from orbit; a battery rover's walkable
    radius is finite, and a base 130 cells from the nearest deposit
    cannot mine at all (the frozen-fleet diagnosis 2026-12-06: rovers
    starved on the road). The resource bonus is CAPPED below the plains
    penalty: safety dominates, ore only breaks ties among equally safe
    tiles. Falls back to the lowest-latitude passable tile of the
    region if the region has no plains.
    """
    width, height = terrain.shape
    region = largest_component(terrain)
    if not region:
        return width // 2, height // 2  # degenerate all-cliff world
    # Ore proximity proxy: a box-blurred (integral-image) sum of usable
    # abundance within a walkable radius, capped so it can never override
    # the terrain-safety terms. Threshold mirrors units.MIN_USABLE_ABUNDANCE
    # (kept local: the world layer must not import the unit layer).
    bonus = np.zeros((width, height), dtype=float)
    if abundance is not None:
        rich = np.where(abundance >= 50.0, np.minimum(abundance, 300.0), 0.0)
        # Separable box mean over a (2R+1)^2 window, R = 24 cells (~a rover
        # sol of walking), with edge clamping.
        radius = 24
        padded = np.pad(rich, ((radius, radius), (radius, radius)), mode="edge")
        csum = padded.cumsum(axis=0).cumsum(axis=1)
        csum = np.pad(csum, ((1, 0), (1, 0)), mode="constant")
        k = 2 * radius + 1
        s1 = csum[k:, k:] - csum[:-k, k:] - csum[k:, :-k] + csum[:-k, :-k]
        bonus = np.minimum(60.0, s1 * (0.01 / (k * k)))
    best: tuple[int, int] | None = None
    best_score = 1e18
    for x, y in sorted(region):
        lat = abs(lat_of_col(y, height))
        lon = abs(lon_of_row(x, width))
        score = lat + 0.25 * lon
        if terrain[x, y] != TERRAIN_PLAINS:
            score += 90.0  # prefer plains strongly
        score -= bonus[x, y]
        if score < best_score:
            best_score = score
            best = (x, y)
    assert best is not None
    return best
