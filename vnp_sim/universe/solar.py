"""The REAL Solar System (TZ-UNIVERSE-REALISM, night 24; Class-A).

Every value below is NASA NSSDC Planetary Fact Sheet data (D.R. Williams),
rounded as published; sources per body in the night-24 research brief
(subagent N24-R2, 2026-12-17 -- URLs cited there, all fetched live):
https://nssdc.gsfc.nasa.gov/planetary/factsheet/{mercury,venus,earth,
mars,jupiter,saturn,uranus,neptune}fact.html and .../asteroidfact.html.

Physics conventions of the sim stay UNCHANGED and stay honest with these
values: mass = (4/3)*pi*R^3*rho reproduces the measured masses from the
published mean densities (Jupiter 1326 kg/m3 -> 1.898e27 kg; Saturn 687 ->
5.68e26; Earth 5514 -> 5.972e24), gravity and low-orbit speeds derive by
the existing formulas, Kepler periods use the published a and M_star=1.

The gas/ice giants have NO solid surface (NSSDC surface pressure field:
">>1000 bar" -- the atmosphere thickens smoothly into the fluid interior;
the "radius" IS the 1-bar level by convention). Landing is therefore
refused BY NATURE (deploy: no_solid_surface), not by fuel. The Galileo
probe survived to 22 bar and died there (registered as the honest descent
hazard class in TZ-UNIVERSE-REALISM section 2).

Temperatures are the MEASURED mean surface / 1-bar temperatures (not the
equilibrium formula the seeded worlds use) -- Class-A facts. Atmosphere
compositions and pressures are measured (Venera/Viking/Galileo/Voyager).
Tectonic classes: Earth -- active plate tectonics; Venus -- episodic
resurfacing volcanism, no plate tectonics; Mercury/Mars -- ancient
crust, geologically dead to first order; giants -- not applicable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class RealBody:
    """One measured Solar System body (NSSDC fact-sheet values)."""

    id: str
    name: str
    a_au: float
    radius_km: float
    density_kg_m3: float
    mean_temp_c: float
    bond_albedo: float
    rotation_h: float  # sidereal rotation (negative = retrograde)
    axial_tilt_deg: float
    body_class: str  # "rocky" | "gas" | "ice-giant"
    atmosphere_composition: str
    surface_pressure_bar: float | None  # None = trace/exosphere
    tectonics: str  # "plate-active" | "episodic" | "ancient" | "none"
    magnetic_field: bool
    moons: tuple[str, ...] = ()  # major moons (display fact)
    note: str = ""

    @property
    def gravity_ms2(self) -> float:
        """g = (4/3) pi G rho R (the sim's one gravity source)."""
        return (4.0 / 3.0) * math.pi * 6.674e-11 * self.density_kg_m3 * (
            self.radius_km * 1000.0
        )

    @property
    def mass_kg(self) -> float:
        r_m = self.radius_km * 1000.0
        return (4.0 / 3.0) * math.pi * r_m**3 * self.density_kg_m3


# NSSDC planetary fact sheets (Class-A; see the brief for per-body URLs).
# Rocky: radius = volumetric mean; temp = measured mean surface temp.
# Giants: radius = NSSDC VOLUMETRIC MEAN (the sphere-model-consistent
# choice: the formula mass then reproduces the measured masses exactly --
# Jupiter 1.898e27 kg, Saturn 5.68e26; the 1-bar equatorial radii stay in
# the notes); temp = 1-bar temperature; "surface pressure" >>1000 bar
# (no surface) -> None.
REAL_BODIES: tuple[RealBody, ...] = (
    RealBody(
        id="sol-mercury", name="Mercury", a_au=0.387, radius_km=2439.7,
        density_kg_m3=5429.0, mean_temp_c=167.0, bond_albedo=0.068,
        rotation_h=1407.6, axial_tilt_deg=0.034, body_class="rocky",
        atmosphere_composition="экзосфера: Na, Mg, O, H, K",
        surface_pressure_bar=None, tectonics="ancient", magnetic_field=True,
        note="ядро ~85% радиуса; кора Fe-бедная, S/Mg-богатая (MESSENGER)",
    ),
    RealBody(
        id="sol-venus", name="Venus", a_au=0.723, radius_km=6051.8,
        density_kg_m3=5243.0, mean_temp_c=464.0, bond_albedo=0.77,
        rotation_h=-5832.6, axial_tilt_deg=177.36, body_class="rocky",
        atmosphere_composition="96.5% CO2, 3.5% N2 (облака серной к-ты)",
        surface_pressure_bar=92.0, tectonics="episodic", magnetic_field=False,
        note="враждебная поверхность: 92 бар, +464 C",
    ),
    RealBody(
        id="sol-earth", name="Earth", a_au=1.000, radius_km=6371.0,
        density_kg_m3=5514.0, mean_temp_c=15.0, bond_albedo=0.294,
        rotation_h=23.9345, axial_tilt_deg=23.44, body_class="rocky",
        atmosphere_composition="78% N2, 21% O2",
        surface_pressure_bar=1.014, tectonics="plate-active",
        magnetic_field=True,
        moons=("Luna",),
        note="кора: O 46.1/Si 28.2/Al 8.23/Fe 5.63/Ti 0.565%, Cu 60 ppm (CRC)",
    ),
    RealBody(
        id="sol-mars", name="Mars", a_au=1.524, radius_km=3389.5,
        density_kg_m3=3934.0, mean_temp_c=-65.0, bond_albedo=0.250,
        rotation_h=24.6229, axial_tilt_deg=25.19, body_class="rocky",
        atmosphere_composition="95.1% CO2, 2.6% N2, 1.9% Ar",
        surface_pressure_bar=0.0064, tectonics="ancient", magnetic_field=False,
        moons=("Phobos", "Deimos"),
        note="пыльная базальтовая пустыня; FeO ~19-22%, TiO2 ~0.8-0.9%",
    ),
    RealBody(
        id="sol-ceres", name="Ceres", a_au=2.768, radius_km=476.0,
        density_kg_m3=2080.0, mean_temp_c=-105.0, bond_albedo=0.09,
        rotation_h=9.074, axial_tilt_deg=4.0, body_class="rocky",
        atmosphere_composition="следовая (водяной пар)",
        surface_pressure_bar=None, tectonics="ancient", magnetic_field=False,
        note="карликовая планета, якорь пояса; спектральный класс C (NSSDC)",
    ),
    RealBody(
        id="sol-jupiter", name="Jupiter", a_au=5.204, radius_km=69911.0,
        density_kg_m3=1326.0, mean_temp_c=-108.0, bond_albedo=0.343,
        rotation_h=9.9250, axial_tilt_deg=3.13, body_class="gas",
        atmosphere_composition="89.8% H2, 10.2% He; CH4 3000 ppm",
        surface_pressure_bar=None, tectonics="none", magnetic_field=True,
        moons=("Io", "Europa", "Ganymede", "Callisto"),
        note="объёмный средний радиус (экв. 1 бар 71492); посадка невозможна",
    ),
    RealBody(
        id="sol-saturn", name="Saturn", a_au=9.573, radius_km=58232.0,
        density_kg_m3=687.0, mean_temp_c=-139.0, bond_albedo=0.342,
        rotation_h=10.656, axial_tilt_deg=26.73, body_class="gas",
        atmosphere_composition="96.3% H2, 3.25% He; CH4 4500 ppm",
        surface_pressure_bar=None, tectonics="none", magnetic_field=True,
        moons=("Titan", "Rhea", "Iapetus", "Dione", "Tethys",
               "Enceladus", "Mimas"),
        note="объёмный средний радиус (экв. 1 бар 60268); посадка невозможна",
    ),
    RealBody(
        id="sol-uranus", name="Uranus", a_au=19.165, radius_km=25362.0,
        density_kg_m3=1270.0, mean_temp_c=-197.0, bond_albedo=0.300,
        rotation_h=-17.24, axial_tilt_deg=97.77, body_class="ice-giant",
        atmosphere_composition="82.5% H2, 15.2% He, 2.3% CH4",
        surface_pressure_bar=None, tectonics="none", magnetic_field=True,
        moons=("Titania", "Oberon", "Umbriel", "Ariel", "Miranda"),
        note="лёдяной гигант (объёмный средний радиус); посадка невозможна",
    ),
    RealBody(
        id="sol-neptune", name="Neptune", a_au=30.178, radius_km=24622.0,
        density_kg_m3=1638.0, mean_temp_c=-201.0, bond_albedo=0.290,
        rotation_h=16.11, axial_tilt_deg=28.32, body_class="ice-giant",
        atmosphere_composition="80% H2, 19% He, 1.5% CH4",
        surface_pressure_bar=None, tectonics="none", magnetic_field=True,
        moons=("Triton", "Proteus", "Nereid"),
        note="объёмный средний радиус; ветра до 580 м/с; посадка невозможна",
    ),
)

# The Sun (NSSDC sunfact): G2 V, the catalog's "sol" entry matches.
SUN_MASS_KG = 1.9884e30
SUN_LUMINOSITY_W = 3.828e26


def landable(body: RealBody) -> bool:
    """A solid surface exists to land ON (the honest deploy predicate)."""
    return body.body_class == "rocky"


__all__ = [
    "REAL_BODIES",
    "SUN_LUMINOSITY_W",
    "SUN_MASS_KG",
    "RealBody",
    "landable",
]
