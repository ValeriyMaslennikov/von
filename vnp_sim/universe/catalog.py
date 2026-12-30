"""Star catalog + seeded planet generation (ASTRO A-T01; spec 2.1).

Night 24 (TZ-UNIVERSE-REALISM): the universe model is now
OCCURRENCE-HONEST and the Solar System is REAL.

Stars: ~10 real nearby stars with real mass/luminosity/spectral class/
distance (rounded astronomy-reference values). Positions are computed
from real equatorial coordinates (RA/Dec + distance) into cartesian
light-years -- the layout is the true local neighborhood, not art.

Sol's planets: MEASURED bodies (NSSDC planetary fact sheets; the data
module is vnp_sim/universe/solar.py, every value Class-A). The gas/ice
giants carry body_class "gas"/"ice-giant": NO solid surface (NSSDC
surface-pressure field ">>1000 bar") -- landing is refused BY NATURE
(no_solid_surface), orbiting is legal.

Seeded exoplanets for the other real stars: drawn from MEASURED
distributions (Kepler/RV occurrence papers; the full source list in
docs/TZ-UNIVERSE-REALISM section 3 + the night-24 research brief):
- occurrence by size class (Fressin+2013 arXiv:1301.0842: 16.5% sub-
  Earths, 20.3% super-Earths, 19.9% mini-Neptunes among FGK hosts);
- the Fulton radius gap (arXiv:1703.10375): 1.55-1.9 R_E is
  occurrence-suppressed (one redraw -- the >=2x deficit);
- giants: ~2% close-in (Fressin), ~14% beyond the snow line at 2-8 AU
  (Rosenthal+2021 arXiv:2105.11584);
- densities from the Chen & Kipping (2017, arXiv:1603.08614) piecewise
  relations: Terran rho = 5514 * R^0.584 (R in Earth radii -- the
  R-M^0.279 forecaster inverted), Neptunian 800-2000 (Uranus 1270,
  Neptune 1638), Jovian 600-1400 (Saturn 687, Jupiter 1326);
- M dwarfs: fewer planets, giants rare (Sabotta+2021 arXiv:2107.03802)
  -- the count draw is per spectral class.

Class-C simplifications, all registered: planet COUNT per system is a
1..(3|5) draw (the papers count per-period-range hosts, not systems);
real bodies carry SEEDED orbital phases (the sim has no epoch
ephemeris) and SEEDED deposit richness (the deposit model does not yet
read the measured crustal abundances -- section 7 of the TZ).

Determinism: all randomness flows through the RngRegistry (I-3);
VON_SOLAR_LEGACY=1 restores the pre-night-24 generation byte-
identically (the differential-prove anchor of this slice).
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.core.si import TICKS_PER_YEAR as TICKS_PER_YEAR  # re-export (P1-T1)
from vnp_sim.universe import solar
from vnp_sim.world import geochem, terrain

AU_PER_LY = 63_241.077  # 1 light-year in astronomical units

# Equilibrium-temperature albedo for airless rocky bodies (class-C constant).
ALBEDO = 0.25

# Earth radius in km -- the size-distribution unit of the Kepler papers.
R_EARTH_KM = 6371.0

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

# The snow line (Class-B): the giant-occurrence break of Rosenthal+2021
# peaks at 2-8 AU for the Sun; scaled by sqrt(L) with the luminosity.
SNOW_LINE_AU_1L = 2.7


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
    """A planet: a real measured body (real=True) or a seeded exoplanet."""

    id: str
    star_id: str
    name: str
    a_au: float  # semi-major axis
    period_years: float  # Kepler III
    phase0_rad: float  # seeded orbital phase at tick 0 (ephemeris epoch)
    radius_km: float
    temp_c: float  # equilibrium temperature (seeded) or MEASURED mean (real)
    resource_rich: float  # seeded richness multiplier (deposit field density)
    density_kg_m3: float  # rocky density (Moon 3344 .. Earth 5514) or giant mean
    age_gyr: float  # geological age (crater population / measured)
    gravity_ms2: float  # g = (4/3) pi G rho R (uniform-density sphere)
    landscape: str  # "hot" | "rocky" | "icy" | "gas"

    # --- N24 (TZ-UNIVERSE-REALISM): the honest planetology fields ---------
    # body_class: "rocky" (landable) | "gas" | "ice-giant" (no solid
    #   surface -- NSSDC surface pressure ">>1000 bar"; deploy refuses
    #   BY NATURE).
    body_class: str = "rocky"
    # Measured composition/pressure for real bodies ("" on seeded worlds:
    #   remote sensing of a seeded system has not measured it).
    atmosphere_composition: str = ""
    surface_pressure_bar: float | None = None
    # Tectonic class: "plate-active" | "episodic" | "ancient" | "none"
    #   (measured for real bodies; "" = unknown for seeded worlds).
    tectonics: str = ""
    magnetic_field: bool = False
    moons: tuple[str, ...] = ()
    real: bool = False
    note: str = ""

    # --- N26 (TZ-UNIVERSE-REALISM, night 26): the crust chemistry channel --
    # (constituent, wt%) pairs -- measured tables for real bodies (geochem.
    # REAL_CHEMISTRY: NSSDC/CRC/JSC/MESSENGER/Venera/Dawn anchors), measured-
    # band draws for seeded worlds (geochem.draw_*). Empty = unknown/legacy:
    #   a body without chemistry keeps the flat night-25 behavior everywhere
    #   (deposits, palette, tint), byte-identical.
    chemistry: tuple[tuple[str, float], ...] = ()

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

        N24 (real bodies): MEASURED data outranks the class-C escape model
        -- Venus's 92 bar of CO2 is a fact (Venera), while the equilibrium-
        temperature escape model, calibrated for airless bodies, would
        misfile a 464 C surface. Real bodies classify from their measured
        surface_pressure_bar; seeded worlds keep the model.
        """
        if self.real:
            if self.body_class != "rocky":
                return "thick"  # a gas giant IS a thick atmosphere
            p_bar = self.surface_pressure_bar
            if p_bar is None or p_bar < 1e-4:
                return ""
            return "thick" if p_bar >= 0.1 else "thin"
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

    @property
    def landable(self) -> bool:
        """A solid surface exists to land ON (gas giants: no)."""
        return self.body_class == "rocky"

    @property
    def tint(self) -> str:
        """The body's telescopic color as '#rrggbb' ("" = unknown/legacy).

        DERIVED from the chemistry + atmosphere facts (geochem.body_tint):
        no stored field, no draws -- replays stay byte-identical. The
        thick-atmosphere veil, the CH4-blue envelopes and the measured
        giant deck colors all derive from the same table the deposits and
        the survey palette read. Presentation-only (the client ball/HUD).
        """
        if not self.chemistry:
            return ""
        return geochem.rgb_to_hex(
            geochem.body_tint(
                self.chemistry,
                self.landscape,
                self.atmosphere,
                self.body_class,
                self.atmosphere_composition,
            )
        )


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


# ------------------------- the REAL Solar System -------------------------


def real_sol_planets(rngs: RngRegistry) -> tuple[Planet, ...]:
    """The measured Solar System bodies as sim planets (solar.py, Class-A).

    Class-C (registered): phases are SEEDED per body (the sim carries no
    epoch ephemeris -- the true 2026 phases would be spurious precision
    at the sim's resolution); deposit richness stays the SEEDED unknown
    (the deposit model does not yet read measured crustal abundances).
    Measured surface ages (Gyr): Mercury/Mars/Ceres the ancient
    heavily-cratered regime; Earth's actively recycled crust reads young
    (craters are erased); Venus was globally resurfaced ~0.3-1 Gyr ago
    (the episodic class).

    Night 26: each measured body also carries its CRUST CHEMISTRY table
    (geochem.REAL_CHEMISTRY -- the TZ section 1 anchors: Mars JSC
    FeO 19-22/TiO2 0.8-0.9/Al2O3 6-7, Earth CRC oxide-converted, Mercury
    MESSENGER S/Mg-rich Fe-poor, Venus Venera 13/14 basalt, Ceres Dawn
    hydrated, the giants' NSSDC envelopes). Constants, NO draws: every
    phase/richness stream below replays byte-identically.
    """
    bodies = []
    for b in solar.REAL_BODIES:
        rng = rngs.get(f"planets:sol:{b.id}")
        period = kepler_period_years(b.a_au, 1.0)
        if b.body_class == "rocky":
            landscape = terrain.landscape_for_temp(b.mean_temp_c)
        else:
            landscape = "gas"
        age = {
            "sol-mercury": 4.4, "sol-venus": 0.7, "sol-earth": 0.5,
            "sol-mars": 4.3, "sol-ceres": 4.6,
        }.get(b.id, 4.5)
        bodies.append(
            Planet(
                id=b.id,
                star_id="sol",
                name=b.name,
                a_au=b.a_au,
                period_years=round(period, 4),
                phase0_rad=round(float(rng.random() * 2.0 * math.pi), 4),
                radius_km=b.radius_km,
                temp_c=b.mean_temp_c,
                resource_rich=round(float(rng.uniform(0.5, 1.5)), 3),
                density_kg_m3=b.density_kg_m3,
                age_gyr=age,
                gravity_ms2=round(terrain.gravity_ms2(
                    b.radius_km, b.density_kg_m3), 3),
                landscape=landscape,
                body_class=b.body_class,
                atmosphere_composition=b.atmosphere_composition,
                surface_pressure_bar=b.surface_pressure_bar,
                tectonics=b.tectonics,
                magnetic_field=b.magnetic_field,
                moons=b.moons,
                real=True,
                note=b.note,
                chemistry=geochem.REAL_CHEMISTRY[b.id],
            )
        )
    # GEO-8 (night 66, VON_CAUSAL_GEO): the causal ore-field density for
    # the REAL bodies too -- their chemistry is an XRF FACT and is never
    # modulated (apply_causal honors real=True), but the surface
    # ore-field density stops being the seeded U(0.5, 1.5) draw and
    # becomes the fertility of their OWN measured crust + tectonics.
    # Sol is the [Fe/H]=0.0 yardstick by definition.
    from vnp_sim.core import gates as _g

    if _g.CAUSAL_GEO:
        from vnp_sim.world import planet_formation as _pf

        bodies = [
            _pf.apply_causal(b, 0.0, SNOW_LINE_AU_1L) for b in bodies
        ]
    return tuple(bodies)


# ---------------------- occurrence-based exo generation ------------------
# Size-class weights (Fressin+2013, FGK close-in occurrence, Table 4);
# giants outside are Rosenthal+2021's 2-8 AU rate; the snow line splits
# the zones (a_snow ~ 2.7 AU * sqrt(L/L_sun), Class-B).
_W_SUB_EARTH = 0.165   # 0.8-1.25 R_E
_W_SUPER_EARTH = 0.203  # 1.25-2.0 R_E (the Fulton gap suppresses 1.55-1.9)
_W_MINI_NEPTUNE = 0.199  # 2-4 R_E
_P_GIANT_INSIDE = 0.02   # close-in giants (Fressin)
_P_GIANT_OUTSIDE = 0.14  # 2-8 AU giants (Rosenthal 14.1/100 stars)
_FULTON_LO = 1.55        # the radius-gap band (Fulton+2017: >=2x deficit)
_FULTON_HI = 1.90

# Per-class albedo bands (published bodies): rocky 0.068-0.40 (Mercury's
# 0.068, Mars 0.25, Earth 0.29 -- Venus's cloud-0.77 is a Venus-specific
# greenhouse artifact, not a rocky-surface albedo; clamped honest);
# giants 0.29-0.34 (Jupiter 0.343, Saturn 0.342, Uranus 0.30, Neptune 0.29).
_ALBEDO_ROCKY = (0.068, 0.40)
_ALBEDO_GIANT = (0.29, 0.34)


def _terran_density(r_earth: float) -> float:
    """Chen & Kipping (2017) Terran relation, density form (Class-B).

    R = M^0.279 (Earth units)  =>  rho = rho_E * R^0.584. Rocky worlds
    grow DENSER with radius (core compression) -- the forecaster's
    physics, clamped to the measured lunar..steel band.
    """
    rho = 5514.0 * r_earth**0.584
    return min(8000.0, max(3300.0, rho))


# Night 26: the seeded tectonic class model (Class-B, honest N=2 note: the
# only measured large rocky bodies with hot interiors are Earth (plate-
# active) and Venus (episodic); the small measured ones (Mars 3.73,
# Mercury 3.70 m/s2) are geologically dead). g >= 5 m/s2 -> one of the two
# active classes (50/50, the measured sample); below -> the ancient crust.
_TECTONIC_ACTIVE_G = 5.0


def _exo_tectonics(rng, gravity_ms2: float, body_class: str, r_earth: float) -> str:
    """The seeded tectonic class from the body's own physics.

    Giants/mini-Neptunes carry "none"/"ancient"-by-convention: no solid
    plate record exists through an envelope (their maps are refused by
    nature anyway, and the class never drives economy there).
    """
    if body_class != "rocky":
        return "none"
    if r_earth >= 2.0:
        return "ancient"  # a volatile hull: no plate machinery to model
    if gravity_ms2 >= _TECTONIC_ACTIVE_G:
        return "plate-active" if rng.random() < 0.5 else "episodic"
    return "ancient"


# The seeded surface pressures (Class-B bands from the measured veils):
# thin -> around the Mars archetype (0.0064 bar measured); thick -> the
# three measured thick rocky veils (Earth 1.014, Titan 1.45, Venus 92 bar)
# span two decades -- log-uniform inside that band.
_THIN_PRESSURE_BAR = (0.001, 0.08)
_THICK_PRESSURE_BAR = (0.3, 90.0)


def _draw_size_class(rng, a_au: float, snow_line_au: float) -> tuple[str, float, float]:
    """One planet's (class, radius_R_E, density) from the measured tables.

    Occurrence zones: giants are rare inside the snow line (2%), common
    beyond (14%); the small classes split by Fressin's measured shares.
    The Fulton gap: a draw landing in 1.55-1.9 R_E is redrawn ONCE (the
    >= 2x occurrence deficit, arXiv:1703.10375).
    """
    snow = a_au >= snow_line_au
    p_giant = _P_GIANT_OUTSIDE if snow else _P_GIANT_INSIDE
    if rng.random() < p_giant:
        r_e = float(rng.uniform(3.5, 12.0))
        # The measured giant ladder: ice giants (Uranus/Neptune ~3.9-4.0
        # R_E, densities 1270-1638) below ~7 R_E; gas giants
        # (Jupiter/Saturn ~9.4-11.2 R_E, densities 687-1326) above.
        if r_e >= 7.0:
            body_class = "gas"
            density = float(rng.uniform(687.0, 1400.0))
        else:
            body_class = "ice-giant"
            density = float(rng.uniform(1270.0, 1638.0))
        return body_class, r_e, density
    u = rng.random() * (_W_SUB_EARTH + _W_SUPER_EARTH + _W_MINI_NEPTUNE)
    if u < _W_SUB_EARTH:
        r_e = float(rng.uniform(0.8, 1.25))
        return "rocky", r_e, _terran_density(r_e)
    if u < _W_SUB_EARTH + _W_SUPER_EARTH:
        r_e = float(rng.uniform(1.25, 2.0))
        if _FULTON_LO < r_e < _FULTON_HI:
            r_e = float(rng.uniform(1.25, _FULTON_LO))  # the gap redraw
        return "rocky", r_e, _terran_density(r_e)
    r_e = float(rng.uniform(2.0, 4.0))
    # Mini-Neptunes: the Neptunian density regime (measured anchors:
    # Uranus 1270, Neptune 1638; the Kepler population spans ~800-2000,
    # Class-B).
    return "rocky", r_e, float(rng.uniform(900.0, 2000.0))


def generate_exo_planets(
    rngs: RngRegistry, stars: tuple[Star, ...]
) -> dict[str, tuple[Planet, ...]]:
    """Seeded exoplanets for the GIVEN stars, by occurrence.

    Counts: FGK hosts draw 1..5 (Kunimoto+2020: 0.89-2.56 planets/star
    by spectral class), M dwarfs 1..3 (Sabotta+2021: 1.32 of 1-10 M_E,
    P<100 d, giants rare). The count simplification is Class-C and
    registered in the TZ. Shared by the real-neighbor generation and
    the seeded galaxy mode (galaxy.py).

    Night 26: every seeded body also draws its planetology -- crust
    chemistry, atmosphere composition string, surface pressure and
    tectonic class -- from a SEPARATE named stream ``chem:<star id>``.
    The ``planets:<star>`` prefix (count/radius/phase/temperature/richness)
    is untouched: the night-24 draws replay byte-identically while the
    bodies gain their own measured-band composition (geochem.py).
    """
    from vnp_sim.world.mapgen import atmosphere_for

    by_star: dict[str, tuple[Planet, ...]] = {}
    for star in stars:
        if star.id == "sol":
            continue  # the real bodies own Sol
        rng = rngs.get(f"planets:{star.id}")
        crng = rngs.get(f"chem:{star.id}")  # N26 planetology stream
        if star.spectral == "M":
            n = int(rng.integers(1, 4))
        else:
            n = int(rng.integers(1, 6))
        a_min = 0.04 + 0.05 * math.sqrt(star.luminosity_solar)
        a_max = 30.0
        snow_line = SNOW_LINE_AU_1L * math.sqrt(star.luminosity_solar)
        a_values = sorted(
            set(
                round(min(a_max, max(a_min, math.exp(ln))), 3)
                for ln in rng.uniform(math.log(a_min), math.log(a_max), n)
            )
        )
        planets = []
        for i, a_au in enumerate(a_values):
            body_class, r_e, density = _draw_size_class(rng, a_au, snow_line)
            radius_km = round(r_e * R_EARTH_KM, 0)
            if body_class == "rocky":
                albedo = float(rng.uniform(*_ALBEDO_ROCKY))
                temp_c = round(
                    equilibrium_temp_c(a_au, star.luminosity_solar, albedo), 1)
                landscape = terrain.landscape_for_temp(temp_c)
            else:
                albedo = float(rng.uniform(*_ALBEDO_GIANT))
                temp_c = round(
                    equilibrium_temp_c(a_au, star.luminosity_solar, albedo), 1)
                landscape = "gas"
            gravity = round(terrain.gravity_ms2(radius_km, density), 3)
            # --- N26 planetology (the chem:<star> stream; fixed order) ---
            if body_class == "rocky":
                chem = geochem.draw_rocky_chemistry(
                    crng,
                    icy=(landscape == "icy"),
                    mini_neptune=(2.0 <= r_e < 4.0),
                )
                atm_class = atmosphere_for(radius_km, gravity, temp_c)
                composition = geochem.composition_string(chem, atm_class, crng)
                if atm_class == "thin":
                    pressure = round(float(crng.uniform(*_THIN_PRESSURE_BAR)), 4)
                elif atm_class == "thick":
                    pressure = round(
                        10.0 ** float(
                            crng.uniform(
                                math.log10(_THICK_PRESSURE_BAR[0]),
                                math.log10(_THICK_PRESSURE_BAR[1]),
                            )
                        ),
                        3,
                    )
                else:
                    pressure = None
                tectonics = _exo_tectonics(crng, gravity, body_class, r_e)
            else:
                chem = geochem.draw_gas_chemistry(crng, body_class)
                composition = geochem.composition_string(chem, "thick", crng)
                pressure = None
                tectonics = "none"
            planets.append(
                Planet(
                    id=f"{star.id}-p{i + 1}",
                    star_id=star.id,
                    name=f"{star.name} {'bcdef'[i]}",
                    a_au=a_au,
                    period_years=round(
                        kepler_period_years(a_au, star.mass_solar), 4),
                    phase0_rad=round(float(rng.random() * 2.0 * math.pi), 4),
                    radius_km=radius_km,
                    temp_c=temp_c,
                    resource_rich=round(float(rng.uniform(0.5, 1.5)), 3),
                    density_kg_m3=round(density, 0),
                    age_gyr=round(float(rng.uniform(1.5, 4.5)), 2),
                    gravity_ms2=gravity,
                    landscape=landscape,
                    body_class=body_class,
                    atmosphere_composition=composition,
                    surface_pressure_bar=pressure,
                    tectonics=tectonics,
                    chemistry=chem,
                )
            )
        # GEO-8 (night 66, VON_CAUSAL_GEO): the seeded bodies' chemistry
        # and ore-field density go CAUSAL -- modulated by the host star's
        # metallicity (its own feh:<star_id> stream -- the chem:<star>
        # precedent) and the snow line, with resource_rich REPLACED by
        # ore_fertility (the crust's own chemistry + tectonics + the
        # disk's metallicity). The legacy draws all happened ABOVE (the
        # planets:<star> stream keeps its exact consumption order), so
        # gate closed = the historical universe byte-identical.
        from vnp_sim.core import gates as _pf

        if _pf.CAUSAL_GEO:
            from vnp_sim.world import planet_formation as _pfl

            _feh = _pfl.star_feh(rngs, star)
            planets = [
                _pfl.apply_causal(p, _feh, snow_line) for p in planets
            ]
        by_star[star.id] = tuple(planets)
    return by_star


def generate_planets_v2(rngs: RngRegistry) -> dict[str, tuple[Planet, ...]]:
    """Seeded exoplanets for the REAL neighbor stars (the v2 default path)."""
    return generate_exo_planets(rngs, STARS)


# ------------------------------ legacy path ------------------------------

def generate_planets(rngs: RngRegistry) -> dict[str, tuple[Planet, ...]]:
    """Seed 2-4 planets per star (the pre-night-24 model; differential)."""
    by_star: dict[str, tuple[Planet, ...]] = {}
    for star in STARS:
        rng = rngs.get(f"planets:{star.id}")
        n = int(rng.integers(2, 5))  # 2..4
        a_min = 0.04 + 0.05 * math.sqrt(star.luminosity_solar)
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
                    period_years=round(
                        kepler_period_years(a_au, star.mass_solar), 4),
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


# The night-24 differential switch: legacy generation byte-identical.
# Read PER CALL (not at import): the regression battery pins its scenarios
# on the legacy universe via conftest, while dedicated real-universe tests
# and the witness/golden anchors construct SimState with the flag cleared
# in the same process (see tests/test_universe_real.py).
def _solar_legacy() -> bool:
    return os.environ.get("VON_SOLAR_LEGACY", "0") == "1"


def build_universe(
    seed: int,
    galaxy_seed: int | None = None,
    galaxy_stars: int | None = None,
) -> tuple[dict[str, Star], dict[str, tuple[Planet, ...]]]:
    """Stars (static real data) + planets -> (stars, by_star).

    Default: the REAL Solar System (solar.py) + occurrence-based exo
    worlds for the neighbors. VON_SOLAR_LEGACY=1 restores the pre-N24
    generation byte-identically (the differential anchor of the slice).

    N26-C (TZ-SIM-MENU): the galaxy mode may be selected by EXPLICIT
    parameters -- they OVERRIDE the VON_GALAXY_* environment when present
    and NEVER mutate it (galaxy_settings stays the env path of the CLI;
    os.environ is process-global and mutating it from a command would be
    dishonest). galaxy_seed None = no explicit directive (the env path
    decides, exactly as before); >0 = the seeded field with that seed;
    galaxy_stars is clamped to the same honest 4..200 bounds.
    """
    if not _solar_legacy():
        if galaxy_seed is not None and int(galaxy_seed) > 0:
            # N26-C: the explicit parameter wins over the environment.
            from vnp_sim.universe.galaxy import build_galaxy

            n = 32 if galaxy_stars is None else max(4, min(200, int(galaxy_stars)))
            return build_galaxy(int(galaxy_seed), n)
        # N24-G (galaxy.py, owner opt-in): a seeded generated field replaces
        # the real neighbors when VON_GALAXY_SEED is set (Sol stays real).
        from vnp_sim.universe.galaxy import galaxy_settings

        gseed, n_stars = galaxy_settings()
        if gseed is not None:
            from vnp_sim.universe.galaxy import build_galaxy

            return build_galaxy(gseed, n_stars)
    stars = {s.id: s for s in STARS}
    if _solar_legacy():
        by_star = generate_planets(RngRegistry(stream_seed(seed, "universe")))
        return stars, by_star
    rngs = RngRegistry(stream_seed(seed, "universe"))
    by_star = generate_planets_v2(rngs)
    by_star["sol"] = real_sol_planets(rngs)
    return stars, by_star


def best_planet(planets: tuple[Planet, ...]) -> Planet:
    """Most temperate LANDABLE planet of a star (the settlement criterion).

    N24: gas/ice giants are skipped BY NATURE -- a settlement criterion
    that can propose a world with no solid surface is not a criterion.
    """
    landable = [p for p in planets if p.body_class == "rocky"]
    pool = tuple(landable) if landable else planets
    return min(pool, key=lambda p: abs(p.temp_c - 15.0))


def distance_ly(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Euclidean distance between two positions in light-years."""
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b, strict=True)))


__all__ = [
    "ALBEDO",
    "AU_PER_LY",
    "R_EARTH_KM",
    "SNOW_LINE_AU_1L",
    "SPECTRAL_COLOR_HEX",
    "STARS",
    "Planet",
    "Star",
    "best_planet",
    "build_universe",
    "distance_ly",
    "equilibrium_temp_c",
    "generate_exo_planets",
    "generate_planets",
    "generate_planets_v2",
    "kepler_period_years",
    "real_sol_planets",
]
