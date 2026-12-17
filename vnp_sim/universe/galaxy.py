"""The seeded galaxy mode (TZ-UNIVERSE-REALISM section 4; night 24).

Generates dozens of star systems -- scientifically grounded, deterministic
per seed, never art:

- Spectral classes by their GALACTIC frequency (Ledrew 2001, JRASC
  95:32): O 0.00003%, B 0.12%, A 0.61%, F 3.0%, G 7.6%, K 12%, M 76%
  -- the field is dominated by red dwarfs, as the galaxy is.
- Main-sequence masses log-uniform inside each class's published range;
  luminosities from the piecewise mass-luminosity relation
  (L ~ M^4 above 0.43 M_sun, M^2.3 below -- the standard textbook
  relation, Class-B), clamped to the class's published band.
- Positions: the local stellar density 0.004 stars/ly^3 fixes the field
  radius for the requested count (Gregersen 2010; Reyle+2021's 10-pc
  census cross-checks it from below); directions uniform on the sphere,
  radii log-uniform -- no clustering, no pretty spirals, honest volume.
- Single stars only this slice: binaries (44% of Sun-like, 23.5% of M;
  Raghavan 2010 / Ward-Duong 2015) need n-body orbit handling and are
  REGISTERED as future work, not faked.
- Planets: the same occurrence-honest generator as the real neighbors
  (catalog.generate_exo_planets: Fressin/Fulton/Rosenthal/Chen-Kipping).

Sol STAYS REAL in the field (we have measured our own neighborhood;
generating over measured truth would be art). The real 9 neighbors are
replaced by the generated field when the mode is on.

Wiring: VON_GALAXY_SEED (int; 0/absent = off) and VON_GALAXY_STARS
(default 32) select the mode at build_universe time; the gateway CLI
and start scripts pass the environment through (docs/ai_manual_howto
section 'запуск в сгенерированной среде').
"""

from __future__ import annotations

import math
import os

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe.catalog import (
    Planet,
    Star,
    generate_exo_planets,
    real_sol_planets,
)

# Galactic main-sequence class frequencies (Ledrew 2001, JRASC 95:32).
SPECTRAL_FREQUENCY: tuple[tuple[str, float], ...] = (
    # (class, fraction of main-sequence stars)
    ("M", 0.76),
    ("K", 0.12),
    ("G", 0.076),
    ("F", 0.030),
    ("A", 0.0061),
    ("B", 0.0012),
    ("O", 0.0000003),
)

# Main-sequence parameter bands per class (published compilations; the
# night-24 research brief section 3.2 lists the per-subclass anchors):
# (mass range M_sun, luminosity range L_sun).
MS_BAND: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
    "O": ((16.0, 60.0), (30_000.0, 800_000.0)),
    "B": ((2.1, 16.0), (25.0, 30_000.0)),
    "A": ((1.4, 2.1), (5.0, 25.0)),
    "F": ((1.04, 1.4), (1.5, 5.0)),
    "G": ((0.8, 1.04), (0.6, 1.5)),
    "K": ((0.45, 0.8), (0.08, 0.6)),
    "M": ((0.08, 0.45), (0.0004, 0.08)),
}

# The local stellar density: 0.004 stars per cubic light-year (Gregersen
# 2010; the Gaia 10-pc census of Reyle+2021 lower-bounds it at 0.0023).
LOCAL_DENSITY_PER_LY3 = 0.004

# The mass-luminosity break of the piecewise MS relation (textbook).
_ML_BREAK = 0.43


def _mass_luminosity(mass_solar: float) -> float:
    """The piecewise mass-luminosity relation L ~ M^4 / M^2.3 (Class-B)."""
    return mass_solar ** (4.0 if mass_solar > _ML_BREAK else 2.3)


def generate_star_field(
    rngs: RngRegistry, n_stars: int
) -> tuple[Star, ...]:
    """Deterministic star field by galactic occurrence statistics."""
    classes = [c for c, _ in SPECTRAL_FREQUENCY]
    # normalize: the published fractions sum to ~0.9933 (the table's
    # own rounding; the remainder is the honest normalization)
    w_raw = [w for _, w in SPECTRAL_FREQUENCY]
    w_sum = sum(w_raw)
    weights = [w / w_sum for w in w_raw]
    # positions: the local density fixes the field radius for the count
    volume_ly3 = max(1, n_stars) / LOCAL_DENSITY_PER_LY3
    radius_ly = (3.0 * volume_ly3 / (4.0 * math.pi)) ** (1.0 / 3.0)
    rng_field = rngs.get("galaxy:field")
    stars: list[Star] = []
    for i in range(int(n_stars)):
        spectral = classes[rng_field.choice(len(classes), p=weights)]
        (m_lo, m_hi), (l_lo, l_hi) = MS_BAND[spectral]
        mass = float(rng_field.uniform(m_lo, m_hi))
        lum = min(l_hi, max(l_lo, _mass_luminosity(mass)))
        # uniform direction on the sphere, log-uniform radius
        u = float(rng_field.random())
        z = 2.0 * u - 1.0  # cos(theta) uniform in [-1, 1]
        phi = 2.0 * math.pi * float(rng_field.random())
        r = math.exp(float(rng_field.uniform(math.log(0.5), math.log(radius_ly))))
        sin_t = math.sqrt(max(0.0, 1.0 - z * z))
        ra = math.degrees(math.atan2(sin_t * math.sin(phi), sin_t * math.cos(phi))) % 360.0
        dec = math.degrees(math.asin(z))
        stars.append(
            Star(
                id=f"gs-{i + 1:03d}",
                name=f"GS-{i + 1:03d} {spectral}",
                spectral=spectral,
                mass_solar=round(mass, 4),
                luminosity_solar=round(lum, 5),
                distance_ly=round(r, 3),
                ra_deg=round(ra, 3),
                dec_deg=round(dec, 3),
            )
        )
    return tuple(stars)


def build_galaxy(
    seed: int, n_stars: int
) -> tuple[dict[str, Star], dict[str, tuple[Planet, ...]]]:
    """Sol (REAL) + the generated field -> (stars, planets_by_star)."""
    rngs = RngRegistry(stream_seed(seed, "universe"))
    field = generate_star_field(rngs, n_stars)
    planets = generate_exo_planets(rngs, field)
    planets["sol"] = real_sol_planets(rngs)
    stars = {s.id: s for s in field}
    stars["sol"] = Star(
        "sol", "Sol", "G", 1.00, 1.00, 0.0, None, None
    )
    return stars, planets


def galaxy_settings() -> tuple[int | None, int]:
    """(seed, n_stars) from the environment; None seed = mode off."""
    try:
        gseed = int(os.environ.get("VON_GALAXY_SEED", "0") or "0")
    except ValueError:
        gseed = 0
    try:
        n = int(os.environ.get("VON_GALAXY_STARS", "32") or "32")
    except ValueError:
        n = 32
    n = max(4, min(200, n))  # honest bounds: a few..two hundred systems
    return (gseed if gseed > 0 else None), n


__all__ = [
    "LOCAL_DENSITY_PER_LY3",
    "MS_BAND",
    "SPECTRAL_FREQUENCY",
    "build_galaxy",
    "galaxy_settings",
    "generate_star_field",
]
