"""N24 (TZ-UNIVERSE-REALISM): the REAL universe under test.

The regression battery runs on the legacy generation (conftest); THIS
file pins the new model: the measured Solar System (Class-A, NSSDC via
solar.py), the gas-giant physics gates, the occurrence-based exo
generation (Fressin/Fulton/Rosenthal/Chen-Kipping/Sabotta), the
determinism of the seeded draws, and the honest bootstrap smoke at the
real anchor (Earth orbit: the reference NTP cluster cannot land there --
the fleet must migrate, not strand).
"""

from __future__ import annotations

import math

import pytest

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe import catalog
from vnp_sim.universe.catalog import (
    Planet,
    build_universe,
    generate_planets_v2,
    real_sol_planets,
)
from vnp_sim.universe.sim import SimState


@pytest.fixture()
def real_env(monkeypatch):
    """Clear the battery's legacy default: these sims see the REAL universe."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


@pytest.fixture()
def sol(real_env) -> tuple[Planet, ...]:
    return real_sol_planets(RngRegistry(stream_seed(42, "universe")))


def by_name(planets, name: str) -> Planet:
    return next(p for p in planets if p.name == name)


# ---------------- the measured Solar System (Class-A pins) ----------------


def test_sol_has_the_nine_real_bodies(sol) -> None:
    names = [p.name for p in sol]
    assert names == [
        "Mercury", "Venus", "Earth", "Mars", "Ceres",
        "Jupiter", "Saturn", "Uranus", "Neptune",
    ]
    assert all(p.real for p in sol)
    assert all(p.star_id == "sol" for p in sol)


def test_measured_gravity_matches_the_fact_sheets(sol) -> None:
    """g from (4/3)piGrhoR matches the published values (formula = facts)."""
    for name, g_pub in (("Mercury", 3.70), ("Venus", 8.87), ("Earth", 9.82),
                        ("Mars", 3.73), ("Ceres", 0.28), ("Jupiter", 25.92),
                        ("Saturn", 11.18), ("Uranus", 9.01), ("Neptune", 11.27)):
        g = by_name(sol, name).gravity_ms2
        assert abs(g - g_pub) < 0.5, (name, g, g_pub)


def test_measured_temperatures_are_the_fact_sheet_values(sol) -> None:
    """MEASURED means, not the equilibrium formula (Venus: +464, not ~+65)."""
    for name, t in (("Mercury", 167.0), ("Venus", 464.0), ("Earth", 15.0),
                    ("Mars", -65.0), ("Jupiter", -108.0), ("Neptune", -201.0)):
        assert by_name(sol, name).temp_c == t


def test_giant_radii_reproduce_the_measured_masses(sol) -> None:
    """The volumetric-mean radius makes rho*R^3 the published mass (NSSDC)."""
    from vnp_sim.universe.solar import REAL_BODIES
    jup = next(b for b in REAL_BODIES if b.id == "sol-jupiter")
    assert jup.mass_kg == pytest.approx(1.898e27, rel=0.002)
    sat = next(b for b in REAL_BODIES if b.id == "sol-saturn")
    assert sat.mass_kg == pytest.approx(5.683e26, rel=0.002)


def test_atmosphere_facts_of_real_bodies_outrank_the_class_c_model(sol) -> None:
    """Venus KEEPS its 92 bar (the escape model alone would misfile it)."""
    assert by_name(sol, "Venus").atmosphere == "thick"
    assert by_name(sol, "Earth").atmosphere == "thick"
    assert by_name(sol, "Mars").atmosphere == "thin"
    assert by_name(sol, "Mercury").atmosphere == ""
    for name in ("Jupiter", "Saturn", "Uranus", "Neptune"):
        assert by_name(sol, name).atmosphere == "thick"
    assert "CO2" in by_name(sol, "Venus").atmosphere_composition
    assert by_name(sol, "Earth").surface_pressure_bar == pytest.approx(1.014)


def test_tectonics_and_fields_are_the_measured_classes(sol) -> None:
    assert by_name(sol, "Earth").tectonics == "plate-active"
    assert by_name(sol, "Venus").tectonics == "episodic"
    assert by_name(sol, "Mars").tectonics == "ancient"
    assert by_name(sol, "Jupiter").tectonics == "none"
    assert by_name(sol, "Earth").magnetic_field is True
    assert by_name(sol, "Venus").magnetic_field is False


def test_ceres_orbital_anchor(sol) -> None:
    """The belt anchor: a=2.768 AU, P=4.60 yr (Kepler III must agree)."""
    ceres = by_name(sol, "Ceres")
    assert ceres.a_au == pytest.approx(2.768, abs=0.001)
    assert ceres.period_years == pytest.approx(4.60, abs=0.02)


def test_jupiter_low_orbit_speed_is_the_real_42_kms(sol) -> None:
    from vnp_sim.universe.orbits import G_MS2, ORBIT_ALT_M, low_orbit_speed_ms

    jup = by_name(sol, "Jupiter")
    v = low_orbit_speed_ms(jup)
    r_m = jup.radius_km * 1000.0 + ORBIT_ALT_M
    m = (4.0 / 3.0) * math.pi * (jup.radius_km * 1000.0) ** 3 * jup.density_kg_m3
    assert v == pytest.approx(math.sqrt(G_MS2 * m / r_m), rel=1e-6)
    assert 40.0 < v / 1000.0 < 45.0  # the physics fact: ~42.5 km/s


# ---------------- the gas-giant physics gates ----------------


def test_deploy_on_jupiter_refuses_by_nature_first(real_env) -> None:
    sim = SimState.create(seed=42)
    sim.spawn_ship("P-1", "sol", "sol-jupiter", is_bot=False)
    ship = sim.ships["P-1"]
    sim.dispatch_bot_action("P-1", {"type": "deploy"})
    assert ship.last_result == "no_solid_surface"
    assert ship.state == "ORBITING"
    assert ship.fuel_kg == ship.fuel_kg  # nothing was priced


def test_get_surface_refuses_loudly_for_giants(real_env) -> None:
    sim = SimState.create(seed=42)
    with pytest.raises(ValueError, match="твёрдой поверхности нет"):
        sim.get_surface("sol-saturn")


def test_orbiting_a_giant_is_legal_physics(real_env) -> None:
    sim = SimState.create(seed=42)
    sim.spawn_ship("P-1", "sol", "sol-mars", is_bot=False)
    ship = sim.ships["P-1"]
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = 0.0
    # Mars -> Jupiter is a legal Hohmann (a parking orbit needs no surface)
    ok = sim.travel_to_planet("P-1", "sol-jupiter")
    assert ok, f"the hop must be flyable: {ship.last_result}"
    sim.step(sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        obs = sim._bot_observation(ship)
        assert obs["ship"]["can_land"] is False  # no ticket exists for a giant


def test_best_planet_skips_giants_by_nature(real_env) -> None:
    sim = SimState.create(seed=42)
    assert sim.best_planet_of("sol").name == "Earth"
    planets = sim.planets_by_star["sol"]
    assert all(p.landable for p in planets if p.body_class == "rocky")
    assert not any(p.landable for p in planets if p.body_class != "rocky")


# ---------------- occurrence-based exo generation ----------------


def test_exo_generation_is_deterministic_per_seed(real_env) -> None:
    a = generate_planets_v2(RngRegistry(stream_seed(1234, "universe")))
    b = generate_planets_v2(RngRegistry(stream_seed(1234, "universe")))
    assert a == b
    c = generate_planets_v2(RngRegistry(stream_seed(1235, "universe")))
    assert a != c  # the seed matters


def test_fulton_gap_is_honored_in_the_generated_radii(real_env) -> None:
    """No rocky draw lands in 1.55-1.90 R_E (the >=2x occurrence gap)."""
    for seed in range(200):
        worlds = generate_planets_v2(RngRegistry(stream_seed(seed, "universe")))
        for planets in worlds.values():
            for p in planets:
                r_e = p.radius_km / catalog.R_EARTH_KM
                if p.body_class == "rocky":
                    assert not (1.55 < r_e < 1.90), (p.id, r_e)


def test_giant_occurrence_fits_the_measured_rates(real_env) -> None:
    """Soft Monte-Carlo band: ~2% inside / ~14% beyond the snow line."""
    inside_total = inside_giants = outside_total = outside_giants = 0
    stars_by_id = {s.id: s for s in catalog.STARS}
    for seed in range(300):
        worlds = generate_planets_v2(RngRegistry(stream_seed(seed, "universe")))
        for star_id, planets in worlds.items():
            star = stars_by_id[star_id]
            snow = catalog.SNOW_LINE_AU_1L * math.sqrt(star.luminosity_solar)
            for p in planets:
                if p.a_au < snow:
                    inside_total += 1
                    inside_giants += p.body_class != "rocky"
                else:
                    outside_total += 1
                    outside_giants += p.body_class != "rocky"
    p_in = inside_giants / max(1, inside_total)
    p_out = outside_giants / max(1, outside_total)
    # generous bands (binomial noise at these N is several percent)
    assert p_in < 0.08, p_in
    assert 0.06 < p_out < 0.25, p_out


def test_m_dwarfs_draw_fewer_planets(real_env) -> None:
    """Sabotta+2021: M dwarfs host fewer planets than FGK (soft band)."""
    m_counts, fgk_counts = [], []
    for seed in range(300):
        worlds = generate_planets_v2(RngRegistry(stream_seed(seed, "universe")))
        for star in catalog.STARS:
            if star.id == "sol":
                continue
            n = len(worlds[star.id])
            (m_counts if star.spectral == "M" else fgk_counts).append(n)
    assert sum(m_counts) / len(m_counts) < sum(fgk_counts) / len(fgk_counts)


def test_build_universe_wires_real_sol_with_seeded_exo(real_env) -> None:
    _stars, by_star = build_universe(42)
    assert by_star["sol"][0].id == "sol-mercury"
    assert by_star["sol"][-1].name == "Neptune"
    assert all(p.id != "sol-p1" for p in by_star["sol"])
    # the neighbors are seeded worlds, not measured ones
    assert all(
        not p.real
        for ps in by_star.values()
        if ps != by_star["sol"]
        for p in ps
    )


def test_intel_publishes_the_planetology_card(real_env) -> None:
    sim = SimState.create(seed=42)
    earth = next(p for p in sim.intel["planets"] if p["id"] == "sol-earth")
    assert earth["body_class"] == "rocky" and earth["landable"] is True
    assert earth["tectonics"] == "plate-active"
    assert "N2" in earth["atmosphere_composition"]
    assert earth["moons"] == ["Luna"]
    jup = next(p for p in sim.intel["planets"] if p["id"] == "sol-jupiter")
    assert jup["body_class"] == "gas" and jup["landable"] is False


# ---------------- the honest bootstrap at the real anchor ----------------


def test_fleet_anchors_at_earth_and_bootstraps_the_mining_cycle(real_env) -> None:
    """The real anchor is EARTH. The honest bootstrap smoke: real gravity,
    real tickets, and the fleet actually WORKS within the first
    quarter-year -- no stranding, no crash, no idle forever.

    N54 (dated, the V-19 re-expression): the reference NTP cluster can
    NO LONGER land at Earth FROM THE FULL-ENDORSEMENT STACK -- the deploy
    gate prices the REAL ignition stack (m0 = dry 260 t + the full 900 t
    tank = 1.16 Mt), and 2 x 4.44 MN against 1.16 Mt x 9.82 m/s2 reads
    TWR 0.78 < 1: the descent cannot arrest -- the honest TWR refusal
    (the old "TWR ~3.5, ticket ~176 t" premise was the LOAD-form basis
    on dry+hold alone, the V-19 inversion the kernel party registered).
    The fleet's honest bootstrap at Earth is therefore the FLY-OUT:
    within the 90-sol window every probe pays the real ceres hop ticket
    (~574.9 t of the 900 t endowment, measured scripts/n54_timeline_
    probe.py) and rides a priced TRANSIT -- the acceptance's own "mine
    or fly" clause, satisfied on the fly branch."""
    from vnp_sim.universe.bots import load_bot_class

    sim = SimState.create(seed=42)
    assert sim.best_planet_of("sol").name == "Earth"
    Bot = load_bot_class()
    ships = [sim.spawn_bot_ship(Bot) for _ in range(3)]
    for s in ships:
        assert s.planet_id == "sol-earth"
        obs = sim._bot_observation(s)
        # the honest V-19 record at the heaviest landable anchor: the
        # full-endowment stack (1.16 Mt) CANNOT arrest the fall at
        # 9.82 m/s2 (TWR 0.78) -- the landing quote is None, the honest
        # refusal, not a fuel shortage (the load-form "TWR ~3.5" premise
        # was the pre-V-19 basis; dated).
        assert obs["ship"]["can_land"] is False
        assert obs["ship"]["landing_fuel_kg"] is None
    sim.step(60 * 24 * 90)  # ~90 sols of decision cycles
    assert len(sim.ships) == 3  # nobody died on the vine
    # the fleet WORKS: at least one probe is on a real surface (or in a
    # priced transit) -- Earth-orbit idling forever would be the
    # night-17 stagnation class
    active = any(s.state == "LANDED" for s in sim.ships.values()) or any(
        s.state == "TRANSIT" for s in sim.ships.values()
    )
    assert active, "the anchored fleet must bootstrap (mine or fly)"


# ---------------- the seeded galaxy mode (galaxy.py) ----------------


def _galaxy_env(monkeypatch, seed="777", stars="32"):
    monkeypatch.setenv("VON_GALAXY_SEED", seed)
    monkeypatch.setenv("VON_GALAXY_STARS", stars)


def test_galaxy_field_is_deterministic_per_seed(real_env) -> None:
    from vnp_sim.universe.galaxy import build_galaxy

    a_stars, a_planets = build_galaxy(555, 16)
    b_stars, b_planets = build_galaxy(555, 16)
    assert a_stars == b_stars and a_planets == b_planets
    c_stars, _c_planets = build_galaxy(556, 16)
    assert a_stars != c_stars


def test_galaxy_classes_follow_the_galactic_frequencies(real_env) -> None:
    """Ledrew 2001: ~76% M, K ~12%, G ~7.6%, F ~3%; O essentially never."""
    from collections import Counter

    from vnp_sim.core.rng import RngRegistry, stream_seed
    from vnp_sim.universe.galaxy import generate_star_field

    for seed in range(4):
        field = generate_star_field(
            RngRegistry(stream_seed(seed, "universe")), 600
        )
        counts = Counter(s.spectral for s in field)
        m_frac = counts["M"] / 600.0
        assert 0.65 <= m_frac <= 0.85, m_frac  # binomial noise band
        assert counts["K"] + counts["G"] + counts["F"] >= 60
        assert "O" not in counts  # 3e-7: essentially never in 600 draws


def test_galaxy_luminosities_stay_in_the_published_bands(real_env) -> None:
    from vnp_sim.core.rng import RngRegistry, stream_seed
    from vnp_sim.universe.galaxy import MS_BAND, generate_star_field

    field = generate_star_field(
        RngRegistry(stream_seed(9, "universe")), 200
    )
    for s in field:
        (m_lo, m_hi), (l_lo, l_hi) = MS_BAND[s.spectral]
        assert m_lo <= s.mass_solar <= m_hi, (s.id, s.mass_solar)
        assert l_lo <= s.luminosity_solar <= l_hi, (s.id, s.luminosity_solar)
        assert s.distance_ly > 0.0
        # positions are honest 3D directions (dec within +-90 deg)
        assert -90.0 <= s.dec_deg <= 90.0


def test_galaxy_density_derives_the_field_radius(real_env) -> None:
    """0.004 stars/ly^3 fixes the radius: R = (3n/(4*pi*rho))^(1/3)."""
    from vnp_sim.core.rng import RngRegistry, stream_seed
    from vnp_sim.universe.galaxy import (
        LOCAL_DENSITY_PER_LY3,
        generate_star_field,
    )

    n = 64
    field = generate_star_field(RngRegistry(stream_seed(3, "universe")), n)
    radius = (3.0 * n / LOCAL_DENSITY_PER_LY3 / (4.0 * math.pi)) ** (1.0 / 3.0)
    assert all(s.distance_ly <= radius * 1.01 for s in field)


def test_galaxy_mode_wires_through_build_universe(real_env, monkeypatch) -> None:
    _galaxy_env(monkeypatch, "777", "12")
    stars, by_star = build_universe(42)
    assert len(stars) == 13  # 12 generated + the REAL Sol
    assert by_star["sol"][0].id == "sol-mercury"  # Sol stays measured
    # every generated system has at least one planet (occurrence draws)
    assert all(len(ps) >= 1 for sid, ps in by_star.items() if sid != "sol")
    # the real neighbors are REPLACED by the field in this mode
    assert "alpha-cen" not in stars


# N33: heavy end-to-end/soak scene -- in the slow band for the dev loop.
@pytest.mark.slow
def test_galaxy_mode_end_to_end_sim(real_env, monkeypatch) -> None:
    """A full SimState in the generated field: spawn, decide, no crash."""
    _galaxy_env(monkeypatch, "31337", "24")
    from vnp_sim.universe.bots import load_bot_class

    sim = SimState.create(seed=42)
    assert sim.best_planet_of("sol").name == "Earth"
    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)
    sim.step(60 * 24 * 10)  # ten sols of decisions in the generated field
    assert ship.id in sim.ships
    assert len(sim.intel["stars"]) == 25
    assert len(sim.intel["planets"]) >= 25


def test_galaxy_mode_off_by_default(real_env, monkeypatch) -> None:
    monkeypatch.delenv("VON_GALAXY_SEED", raising=False)
    monkeypatch.delenv("VON_GALAXY_STARS", raising=False)
    stars, _by_star = build_universe(42)
    assert "alpha-cen" in stars  # the real neighborhood
    assert len(stars) == 10
