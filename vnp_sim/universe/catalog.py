"""Star catalog + seeded planet generation (ASTRO A-T01; spec 2.1).

Stars: ~10 real nearby stars with real mass/luminosity/spectral class/distance
(rounded astronomy-reference values). Positions are computed from real
equatorial coordinates (RA/Dec + distance) into cartesian light-years — the
layout is the true local neighborhood, not art.

Planets: seeded per star (episode seed -> named stream), with orbital mechanics
and climate computed from REAL formulas (class-C, spec 11.2):
- Kepler's third law: P_years = sqrt(a_AU^3 / M_star)          (spec 2.1)
- Equilibrium temperature: T_eq = 278.6K * L^0.25 * (1-A)^0.25 / sqrt(a_AU)
All randomness flows through the RngRegistry (invariant I-3).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.core.si import TICKS_PER_YEAR as TICKS_PER_YEAR  # re-export (P1-T1)
from vnp_sim.world import terrain

AU_PER_LY = 63_241.077  # 1 light-year in astronomical units

# Equilibrium-temperature albedo for airless rocky bodies (class-C constant).
ALBEDO = 0.25

# Brightness reference for viewer star sizing (display only).
SPECTRAL_COLOR_HEX = {
    "O": "#a8c0ff",
    "B": "#aabfff",
    "A": "#cfe0ff",
    "F": "#f5f3ff",
    "G": "#fff2d8",
    "K": "#ffd9a6",
    "M": "#ffb59a",
}


@dataclass(frozen=True)
class Star:
    """A real nearby star (values rounded from astronomy references)."""

    id: str
    name: str
    spectral: str  # spectral class letter (drives viewer color)
    mass_solar: float
    luminosity_solar: float
    distance_ly: float
    ra_deg: float | None  # None only for Sol (the origin)
    dec_deg: float | None

    @property
    def position_ly(self) -> tuple[float, float, float]:
        """Cartesian light-years from real equatorial coordinates."""
        if self.ra_deg is None:
            return (0.0, 0.0, 0.0)
        ra = math.radians(self.ra_deg)
        dec = math.radians(self.dec_deg)
        d = self.distance_ly
        cos_dec = math.cos(dec)
        return (
            d * cos_dec * math.cos(ra),
            d * cos_dec * math.sin(ra),
            d * math.sin(dec),
        )


@dataclass(frozen=True)
class Planet:
    """A seeded exoplanet with Kepler-III period and equilibrium climate."""

    id: str
    star_id: str
    name: str
    a_au: float  # semi-major axis
    period_years: float  # Kepler III
    phase0_rad: float  # seeded orbital phase at tick 0 (ephemeris epoch)
    radius_km: float
    temp_c: float  # equilibrium temperature (real formula, class-C)
    resource_rich: float  # seeded richness multiplier (deposit field density)
    density_kg_m3: float  # seeded rocky density (Moon 3344 .. Earth 5514)
    age_gyr: float  # seeded geological age (crater population)
    gravity_ms2: float  # g = (4/3) pi G rho R (uniform-density sphere)
    landscape: str  # "hot" | "rocky" | "icy" from the equilibrium temperature

    # ---------------- PHASE 6 completion: derived planetology ----------------
    # Both are DERIVED (no stored field, no draw): the fingerprint and every
    # replay stay byte-identical, the facts compute from the seeded data.
    @property
    def atmosphere(self) -> str:
        """Retained-atmosphere class: "" | "thin" | "thick".

        ONE source of truth: the same physical retention model the surface
        renderer paints skies with (mapgen.atmosphere_for; calibration
        block there). REMOTELY OBSERVABLE (transit spectroscopy) -- this is
        a public intel fact, unlike deposit richness.
        """
        from vnp_sim.world.mapgen import atmosphere_for

        return atmosphere_for(self.radius_km, self.gravity_ms2, self.temp_c)

    @property
    def geology(self) -> str:
        """Surface-age class from the seeded geological age (crater count).

        Class-B crater-retention bands: < 2 Gyr resurfaced/active crust
        ("young"), < 3.5 Gyr the mature regime, beyond that the ancient
        heavily-cratered provinces where old metal sits deep. Reads from
        orbit (crater statistics) once a probe arrives.
        """
        if self.age_gyr < 2.0:
            return "young"
        if self.age_gyr < 3.5:
            return "mature"
        return "ancient"


# Real nearby stars (masses/luminosities/distances rounded; RA/Dec approximate).
STARS: tuple[Star, ...] = (
    Star("sol", "Sol", "G", 1.00, 1.00, 0.0, None, None),
    Star("alpha-cen", "Alpha Centauri A", "G", 1.10, 1.52, 4.37, 220.0, -60.8),
    Star("barnard", "Barnard's Star", "M", 0.144, 0.0035, 5.96, 269.5, 4.7),
    Star("wolf-359", "Wolf 359", "M", 0.09, 0.0011, 7.86, 164.1, 7.0),
    Star("lalande", "Lalande 21185", "M", 0.39, 0.0257, 8.31, 165.9, 35.9),
    Star("sirius", "Sirius A", "A", 2.06, 25.4, 8.60, 101.3, -16.7),
    Star("eps-eri", "Epsilon Eridani", "K", 0.82, 0.34, 10.5, 53.2, -9.5),
    Star("ross-128", "Ross 128", "M", 0.134, 0.0036, 11.0, 176.8, 0.8),
    Star("procyon", "Procyon A", "F", 1.42, 6.93, 11.46, 114.8, 5.2),
    Star("tau-ceti", "Tau Ceti", "G", 0.78, 0.52, 11.9, 26.0, -15.9),
)


def kepler_period_years(a_au: float, star_mass_solar: float) -> float:
    """Kepler's third law: P^2 = a^3 / M (years, AU, solar masses) — real physics."""
    return math.sqrt(a_au**3 / star_mass_solar)


def equilibrium_temp_c(
    a_au: float, luminosity_solar: float, albedo: float = ALBEDO
) -> float:
    """Radiative equilibrium: T = 278.6K * L^(1/4) * (1-A)^(1/4) / sqrt(a)."""
    t_k = 278.6 * (luminosity_solar**0.25) * ((1.0 - albedo) ** 0.25) / math.sqrt(a_au)
    return t_k - 273.15


def generate_planets(rngs: RngRegistry) -> dict[str, tuple[Planet, ...]]:
    """Seed 2-4 planets per star; deterministic per (episode_seed, star)."""
    by_star: dict[str, tuple[Planet, ...]] = {}
    for star in STARS:
        rng = rngs.get(f"planets:{star.id}")
        n = int(rng.integers(2, 5))  # 2..4
        # Inner edge scales with luminosity (hot zone), outer edge ~6 AU.
        a_min = 0.04 + 0.05 * math.sqrt(star.luminosity_solar)
        # Log-uniform semi-major axes, clamped to the physically sane band.
        a_values = sorted(
            set(
                round(min(6.0, max(a_min, math.exp(ln))), 3)
                for ln in rng.uniform(math.log(a_min), math.log(6.0), n)
            )
        )
        planets = []
        for i, a_au in enumerate(a_values):
            radius_km = round(float(rng.uniform(1800.0, 7500.0)), 0)
            temp_c = round(equilibrium_temp_c(a_au, star.luminosity_solar), 1)
            density = round(float(rng.uniform(3300.0, 5500.0)), 0)
            gravity = round(terrain.gravity_ms2(radius_km, density), 3)
            planets.append(
                Planet(
                    id=f"{star.id}-p{i + 1}",
                    star_id=star.id,
                    name=f"{star.name} {'bcde'[i]}",
                    a_au=a_au,
                    period_years=round(kepler_period_years(a_au, star.mass_solar), 4),
                    phase0_rad=round(float(rng.random() * 2.0 * math.pi), 4),
                    radius_km=radius_km,
                    temp_c=temp_c,
                    resource_rich=round(float(rng.uniform(0.5, 1.5)), 3),
                    density_kg_m3=density,
                    age_gyr=round(float(rng.uniform(1.5, 4.5)), 2),
                    gravity_ms2=gravity,
                    landscape=terrain.landscape_for_temp(temp_c),
                )
            )
        by_star[star.id] = tuple(planets)
    return by_star


def build_universe(seed: int) -> tuple[dict[str, Star], dict[str, tuple[Planet, ...]]]:
    """Stars (static real data) + planets (seeded per episode) -> (stars, by_star)."""
    stars = {s.id: s for s in STARS}
    by_star = generate_planets(RngRegistry(stream_seed(seed, "universe")))
    return stars, by_star


def best_planet(planets: tuple[Planet, ...]) -> Planet:
    """Most temperate planet of a star (approximate settlement criterion)."""
    return min(planets, key=lambda p: abs(p.temp_c - 15.0))


def distance_ly(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Euclidean distance between two positions in light-years."""
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b, strict=True)))
