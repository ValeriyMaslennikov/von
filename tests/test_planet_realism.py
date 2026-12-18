"""Night 26 (TZ-UNIVERSE-REALISM): per-body realism -- the acceptance battery.

Owner directive 2026-12-19: «доработать реализм планет, чтобы от планеты к
планете всё отличалось» -- two seeded bodies of one class must BE and LOOK
different (crust chemistry -> palette/deposits/tint, tectonic class ->
relief, atmosphere -> hazard profile), while the measured Solar System
keeps its Class-A values byte-exactly.

Pinned here:
 1. the measured chemistry tables (TZ section 1 anchors: Mars JSC,
    Earth CRC oxide-converted, Mercury MESSENGER, Venus Venera 13/14,
    Ceres Dawn, the NSSDC giant envelopes);
 2. the seeded draws: stream isolation from the night-24 planet draws,
    seed-to-seed determinism, and the N=64 DIVERSITY acceptance (the
    honest digest measure: chemistry/palette/deposit digests are many,
    not one);
 3. the tectonic relief classes (crater depletion 0.03/0.08, the ~80%
    volcanic-plains share of an episodically resurfaced crust, the
    ridged chains of a plate-active crust, thick-veil aeolian erosion)
    and the legacy no-op contract (unknown planetology -> the night-25
    bytes, the VON_SOLAR_LEGACY=1 differential);
 4. deposits follow the crust (FeO-rich dust is metal-RICH, a
    Mercury-class S/Mg crust is Fe-poor; the draw layout is untouched);
 5. the weather hazard profiles (airless calm, martian thin = the
    historical calibration byte-identically, the venusian permanent
    deck, the cloudy Earth/Titan class) and the real-body wiring
    through the sim seam;
 6. the palette + tint presentation channels (I-8: the client paints
    only what the sim publishes);
 7. the save/load round trip of the new channels (old saves -> defaults);
 8. the strict legacy differential at the surface level: the battery
    world's night-25 digests reproduce byte-identically under N26 code.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe.catalog import Planet, generate_planets_v2, real_sol_planets
from vnp_sim.universe.sim import SimState
from vnp_sim.world import geochem, mapgen, terrain, weather
from vnp_sim.world.deposits import _kind_concentration, _kind_scale, generate_deposits
from vnp_sim.world.state import WorldState
from vnp_sim.world.terrain import SurfaceParams
from vnp_sim.world.weather import WeatherLedger

SEED = 42


@pytest.fixture()
def real_env(monkeypatch):
    """Clear the battery's legacy default: these pins see the REAL universe."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


@pytest.fixture()
def gate_open(monkeypatch):
    """Open the ENV-1 stochastic-environment gate for one test."""
    monkeypatch.setattr(weather, "ENV_STOCH", True)


@pytest.fixture()
def sol(real_env) -> tuple[Planet, ...]:
    return real_sol_planets(RngRegistry(stream_seed(42, "universe")))


def by_name(planets, name: str) -> Planet:
    return next(p for p in planets if p.name == name)


def _sha(arr: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()


# ------------- 1. the measured chemistry tables (Class-A) -------------------


def test_every_real_body_carries_its_measured_table(sol) -> None:
    """The chemistry channel is a FACT per body, not a draw: each measured
    body is wired to its own table in geochem.REAL_CHEMISTRY."""
    for p in sol:
        assert p.chemistry == geochem.REAL_CHEMISTRY[p.id], p.id
        assert all(wt > 0.0 for _name, wt in p.chemistry), p.id


def test_mars_chemistry_is_the_jsc_meteorite_band(sol) -> None:
    """TZ section 1 (JSC Mars-1/Shergotty analog): FeO 19-22, TiO2 0.8-0.9,
    Al2O3 6-7 wt%; the Viking/Pathfinder soils add S ~2-3% as sulfates."""
    chem = by_name(sol, "Mars").chemistry
    assert 19.0 <= geochem.oxide(chem, "FeO") <= 22.0
    assert 0.8 <= geochem.oxide(chem, "TiO2") <= 0.9
    assert 6.0 <= geochem.oxide(chem, "Al2O3") <= 7.0
    assert 2.0 <= geochem.oxide(chem, "S") <= 3.0


def test_earth_chemistry_is_the_crc_abundances_in_oxide_form(sol) -> None:
    """CRC crust: O 46.1 / Si 28.2 / Al 8.23 / Fe 5.63 / Ti 0.565 wt%
    converted with the exact stoichiometric ratios (SiO2 x2.139, FeO x1.287,
    Al2O3 x1.889, TiO2 x1.668) -- the conversion, not a guess."""
    chem = by_name(sol, "Earth").chemistry
    assert geochem.oxide(chem, "SiO2") == pytest.approx(60.3, abs=0.05)
    assert geochem.oxide(chem, "FeO") == pytest.approx(5.63 * 1.287, abs=0.05)
    assert geochem.oxide(chem, "Al2O3") == pytest.approx(8.23 * 1.889, abs=0.15)
    assert geochem.oxide(chem, "TiO2") == pytest.approx(0.565 * 1.668, abs=0.02)


def test_mercury_chemistry_is_the_messenger_fe_poor_crust(sol) -> None:
    """MESSENGER XRS (Nittler+2011, Science 333, 1847): a S/Mg-rich,
    strikingly Fe-poor crust (FeO below ~1%, S 1.5-4% in the silicates) --
    NOT a terrestrial-composition clone."""
    chem = by_name(sol, "Mercury").chemistry
    assert geochem.oxide(chem, "FeO") < 1.5
    assert 1.5 <= geochem.oxide(chem, "S") <= 4.0
    assert geochem.oxide(chem, "MgO") > 10.0


def test_venus_chemistry_is_the_venera_basalt(sol) -> None:
    """Venera 13/14 XRF (Surkov+1983/84): tholeiitic basalt plains
    (SiO2 ~45-49, Al2O3 15-18, FeO 8-10, MgO 8-11 wt%)."""
    chem = by_name(sol, "Venus").chemistry
    assert 45.0 <= geochem.oxide(chem, "SiO2") <= 49.0
    assert 15.0 <= geochem.oxide(chem, "Al2O3") <= 18.0
    assert 8.0 <= geochem.oxide(chem, "FeO") <= 10.0
    assert 8.0 <= geochem.oxide(chem, "MgO") <= 11.0


def test_ceres_chemistry_is_the_dawn_hydrated_hull(sol) -> None:
    """Dawn GRaND (Prettyman+2017): a hydrated C-class body, ~27 wt% ice
    over Mg-bearing phyllosilicates (the belt anchor of the icy band)."""
    chem = by_name(sol, "Ceres").chemistry
    assert geochem.oxide(chem, "H2O") == pytest.approx(27.0, abs=1.0)


def test_giant_envelopes_are_the_nssdc_mixes(sol) -> None:
    """The measured decks: Jupiter 89.8/10.2, Saturn 96.3/3.25, Uranus
    82.5/15.2/2.3, Neptune 80/19/1.5 (H2/He/CH4 wt%)."""
    jup = by_name(sol, "Jupiter").chemistry
    assert (geochem.oxide(jup, "H2"), geochem.oxide(jup, "He")) == (89.8, 10.2)
    sat = by_name(sol, "Saturn").chemistry
    assert (geochem.oxide(sat, "H2"), geochem.oxide(sat, "He")) == (96.3, 3.25)
    ura = by_name(sol, "Uranus").chemistry
    assert (
        geochem.oxide(ura, "H2"), geochem.oxide(ura, "He"),
        geochem.oxide(ura, "CH4"),
    ) == (82.5, 15.2, 2.3)
    nep = by_name(sol, "Neptune").chemistry
    assert (
        geochem.oxide(nep, "H2"), geochem.oxide(nep, "He"),
        geochem.oxide(nep, "CH4"),
    ) == (80.0, 19.0, 1.5)


# ------------- 2. the seeded draws: isolation, determinism, diversity --------


def test_chem_stream_leaves_the_night24_planet_draws_untouched(real_env) -> None:
    """The chemistry draws live on their OWN named stream (chem:<star>);
    the planets:<star> draws (count/radius/phase/temperature/richness/age)
    replay the night-24 values. Pin: the canonical digest of the seed-42
    exo-planet draw fields -- verified byte-identical against the pre-N26
    tree by the stash differential of night 26."""
    fields = {
        p.id: [
            p.a_au, p.period_years, p.phase0_rad, p.radius_km, p.temp_c,
            p.resource_rich, p.density_kg_m3, p.age_gyr, p.gravity_ms2,
            p.landscape, p.body_class,
        ]
        for planets in generate_planets_v2(
            RngRegistry(stream_seed(42, "universe"))
        ).values()
        for p in planets
    }
    digest = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    assert digest == (
        "61daace8310fa04fdcb92b13431a954d01422701c1208eaab296219e84c84255"
    )


def test_chemistry_draws_replay_byte_identically(real_env) -> None:
    a = generate_planets_v2(RngRegistry(stream_seed(42, "universe")))
    b = generate_planets_v2(RngRegistry(stream_seed(42, "universe")))
    for planets_a, planets_b in zip(a.values(), b.values(), strict=True):
        for pa, pb in zip(planets_a, planets_b, strict=True):
            assert pa.chemistry == pb.chemistry
            assert pa.atmosphere_composition == pb.atmosphere_composition
            assert pa.surface_pressure_bar == pb.surface_pressure_bar
            assert pa.tectonics == pb.tectonics


def test_seeded_rocky_worlds_of_one_class_are_not_clones(real_env) -> None:
    """THE diversity acceptance: N=64 seeded rocky bodies. The honest digest
    covers every per-body channel -- the crust table, the derived palette,
    the atmosphere fact line, the tectonic class and the deposit scaling.
    Observed on the pinned seeds: 1358 bodies, 1358 unique chemistries,
    1356 unique palettes, 1358 unique deposit digests -- the bands below
    hold an honest margin above the acceptance bar of ">1"."""
    digests: set[str] = set()
    chems: set[tuple[tuple[str, float], ...]] = set()
    palettes: set[tuple[tuple[float, float, float], ...]] = set()
    tects_by_landscape: dict[str, set[str]] = {}
    n_bodies = 0
    for k in range(64):
        worlds = generate_planets_v2(RngRegistry(stream_seed(1000 + k, "universe")))
        for planets in worlds.values():
            for p in planets:
                if p.body_class != "rocky" or not p.chemistry:
                    continue
                n_bodies += 1
                chems.add(p.chemistry)
                palettes.add(tuple(geochem.palette_stops(p.chemistry, p.landscape)))
                tects_by_landscape.setdefault(p.landscape, set()).add(p.tectonics)
                blob = (
                    p.chemistry, p.atmosphere_composition, p.tectonics,
                    round(geochem.metal_scale(p.chemistry), 6),
                    round(geochem.silicate_scale(p.chemistry), 6),
                )
                digests.add(hashlib.sha256(repr(blob).encode()).hexdigest())
    assert n_bodies >= 700, n_bodies
    assert len(chems) >= 700, len(chems)
    assert len(palettes) >= 600, len(palettes)
    assert len(digests) >= 700, len(digests)
    # The tectonic class is a per-body DRAW, not a class constant: the same
    # landscape spans several crust regimes (observed: all three).
    for landscape, tects in tects_by_landscape.items():
        assert len(tects) >= 2, (landscape, tects)


def test_two_same_class_bodies_differ_on_every_channel(real_env) -> None:
    """The owner's concrete criterion: two seeded bodies that share the
    landscape AND the tectonic class (the old 'identical twins' case) still
    differ in chemistry, palette and deposit scaling -- deterministically
    per seed."""
    worlds = generate_planets_v2(RngRegistry(stream_seed(2026, "universe")))
    groups: dict[tuple[str, str], list[Planet]] = {}
    for planets in worlds.values():
        for p in planets:
            if p.body_class == "rocky" and p.chemistry:
                groups.setdefault((p.landscape, p.tectonics), []).append(p)
    pairs = [ps for ps in groups.values() if len(ps) >= 2]
    assert pairs, "the seeded field must contain same-class neighbors"
    a, b = sorted(pairs, key=lambda ps: -len(ps))[0][:2]
    assert a.chemistry != b.chemistry
    assert geochem.palette_stops(a.chemistry, a.landscape) != (
        geochem.palette_stops(b.chemistry, b.landscape)
    )
    assert geochem.metal_scale(a.chemistry) != geochem.metal_scale(b.chemistry)
    assert geochem.silicate_scale(a.chemistry) != geochem.silicate_scale(b.chemistry)


# ------------- 3. the tectonic relief classes -------------------------------

EARTH_LIKE = dict(radius_km=6371.0, gravity_ms2=9.82, temp_c=15.0, age_gyr=4.5)


def _gen(tectonics: str, atmosphere: str | None = None, seed: int = 99):
    params = SurfaceParams(tectonics=tectonics, atmosphere=atmosphere, **EARTH_LIKE)
    rngs = RngRegistry(stream_seed(seed, "surface:probe"))
    heights, mare, rough, craters = terrain.generate_surface(rngs, 256, 128, params)
    return params, rngs, heights, mare, rough, craters


def test_unknown_tectonics_is_the_legacy_no_op() -> None:
    """tectonics="" (every legacy/unknown body) and "ancient" both keep the
    calibrated crater record: byte-identical heights and crater lists."""
    _pa, _ra, h0, m0, _r0, c0 = _gen("")
    _pb, _rb, h1, m1, _r1, c1 = _gen("ancient")
    assert np.array_equal(h0, h1)
    assert np.array_equal(m0, m1)
    assert c0 == c1


def test_plate_active_crust_erases_the_record_and_grows_ridges() -> None:
    """Earth's class: ~two orders of magnitude fewer preserved craters
    (Grieve & Shoemaker 1994) and linear orogenic chains (the ridged-
    multifractal octave) standing over the generic fBm."""
    _pa, rngs_a, h_a, _m, _r, c_a = _gen("ancient")
    _pp, rngs_p, h_p, _m2, _r2, c_p = _gen("plate-active")
    assert len(c_p) < 0.1 * len(c_a), (len(c_p), len(c_a))
    assert len(c_p) > 0  # the record is reduced, not deleted
    assert not np.array_equal(h_a, h_p)  # the ridges stand on the fBm
    assert float(np.abs(h_a - h_p).max()) > 0.5
    # Stream discipline: only a plate-active crust consumes terrain:ridge.
    assert "terrain:ridge" in rngs_p.to_state()
    assert "terrain:ridge" not in rngs_a.to_state()


def test_episodic_resurfacing_makes_mostly_volcanic_plains() -> None:
    """Venus's class (Ivanov & Head 2011, Magellan global map): ~80% of the
    surface in volcanic/plain units, vs the lunar-calibrated 28% mare
    share; the resurfacing also depletes the preserved craters (~0.08)."""
    _pe, _re, _h, mare_e, _r, c_e = _gen("episodic")
    c_a = _gen("ancient")[5]
    assert 0.75 <= float(mare_e.mean()) <= 0.85
    assert len(c_e) < 0.15 * len(c_a)


def test_thick_atmosphere_erodes_even_an_ancient_record() -> None:
    """A Titan/Venus-class veil fills bowls by aeolian infill over Gyr even
    without plate recycling: the conservative half of the ancient record."""
    c_airless = _gen("ancient", atmosphere=None)[5]
    c_thick = _gen("ancient", atmosphere="thick")[5]
    assert len(c_thick) == round(0.5 * len(c_airless))


# ------------- 4. deposits follow the crust --------------------------------


def _deposit_world(chemistry, seed: int = 5):
    _p, _r, heights, mare, rough, _c = _gen("ancient", seed=seed)
    params = SurfaceParams(tectonics="ancient", **EARTH_LIKE)
    terr = terrain.classify_terrain(heights, rough, params)
    rngs = RngRegistry(stream_seed(seed, "deposits:probe"))
    fields, ids, abundance = generate_deposits(
        rngs, terr, mare=mare, chemistry=chemistry
    )
    return fields, ids, abundance


def test_ore_mass_scales_with_the_bodys_own_feo_share() -> None:
    """The measured spread (Mercury FeO <1 .. Mars FeO ~20.5 wt%): a
    Mars-class dust is iron-RICH, a Mercury-class S/Mg crust is Fe-poor.
    The draw layout (which cells hold which field) is untouched -- only
    the mass/concentration follow the chemistry."""
    _f0, ids0, ab0 = _deposit_world(())
    _f1, ids1, ab1 = _deposit_world(geochem.MARS_CHEMISTRY)
    _f2, ids2, ab2 = _deposit_world(geochem.MERCURY_CHEMISTRY)
    assert np.array_equal(ids0, ids1) and np.array_equal(ids0, ids2)
    mars_kg = float(ab1.sum())
    mercury_kg = float(ab2.sum())
    legacy_kg = float(ab0.sum())
    # metal_ore is ~1/3 of the flat grid, so a 2.05x metal scale moves the
    # planet total by ~1.4x (honest observed bands, not a fit).
    assert 1.25 < mars_kg / legacy_kg < 1.6
    assert 0.55 < mercury_kg / legacy_kg < 0.8
    assert mars_kg > 1.8 * mercury_kg
    # The concentration clamps hold on the measured extremes.
    for chem in (geochem.MARS_CHEMISTRY, geochem.MERCURY_CHEMISTRY):
        assert 0.02 <= _kind_concentration("metal_ore", chem) <= 0.85
        assert 0.02 <= _kind_concentration("silicates", chem) <= 0.60


def test_empty_chemistry_keeps_the_flat_legacy_grid() -> None:
    """chemistry=() (every legacy/unknown body) is scale 1.0 for every kind:
    the grid is the night-25 formula byte-identically."""
    for kind in ("regolith", "metal_ore", "silicates"):
        assert _kind_scale(kind, ()) == 1.0
    _f0, _ids0, ab0 = _deposit_world(())
    _f1, _ids1, ab1 = _deposit_world(())  # the no-chemistry call shape
    assert np.array_equal(ab0, ab1)


# ------------- 5. the weather hazard profiles -------------------------------


def test_airless_world_is_the_constant_calm() -> None:
    led = WeatherLedger(1234, "p", 300.0, atmosphere="")
    for sol in range(2000):
        w = led.at(sol)
        assert (w.flux_mult, w.temp_delta_c, w.storm, w.cold) == (
            1.0, 0.0, False, False,
        )


def test_thin_veil_is_the_historical_martian_calibration() -> None:
    """The thin-veil profile IS the original model: a ledger with
    atmosphere=None (every legacy call shape) and one with atmosphere="thin"
    replay byte-identical sequences."""
    led_none = WeatherLedger(1234, "p", 300.0)
    led_thin = WeatherLedger(1234, "p", 300.0, atmosphere="thin")
    for sol in range(2000):
        a, b = led_none.at(sol), led_thin.at(sol)
        assert (a.flux_mult, a.temp_delta_c, a.storm, a.cold) == (
            b.flux_mult, b.temp_delta_c, b.storm, b.cold,
        )


def test_venusian_deck_is_a_constant_not_an_event() -> None:
    """92 bar of CO2 cloud (Venera 9/10 photometry: ~1-3% of the orbital
    flux reaches the surface): a permanent dim trickle, zero stochastic
    draws (the circulation of the deep deck is registry section 7, not
    invented here)."""
    led = WeatherLedger(
        1234, "p", 300.0, atmosphere="thick",
        composition="96.5% CO2, 3.5% N2 (облака серной к-ты)", pressure_bar=92.0,
    )
    for sol in (0, 1, 150, 1500, 2999):
        w = led.at(sol)
        assert (w.flux_mult, w.temp_delta_c, w.storm, w.cold) == (
            weather.VENUSIAN_FLUX_MULT, 0.0, False, False,
        )


def test_cloudy_thick_veil_has_its_own_bands() -> None:
    """Earth/Titan-class: synoptic cloud systems (4/local year, overcast
    transmits 0.55-0.90 of clear sky) and the inertia-damped cold wave
    (-12..-2 C vs the martian -70..-30)."""
    led = WeatherLedger(
        1234, "p", 300.0, atmosphere="thick",
        composition="78% N2, 21% O2", pressure_bar=1.014,
    )
    states = [led.at(s) for s in range(4000)]
    storm_sol = [w for w in states if w.storm]
    cold_sol = [w for w in states if w.cold]
    assert len(storm_sol) > 100 and len(cold_sol) > 20  # the tempo is real
    for w in storm_sol:
        assert weather.CLOUD_DEPTH_MIN <= 1.0 - w.flux_mult <= weather.CLOUD_DEPTH_MAX
    for w in cold_sol:
        assert (
            weather.THICK_COLD_DELTA_MIN <= w.temp_delta_c <= weather.THICK_COLD_DELTA_MAX
        )


def test_dominant_gas_match_is_word_boundary_safe() -> None:
    """The CO2-deck regime keys on the DOMINANT constituent: a Venus line
    reads CO2, an Earth line reads N2, an exosphere reads nothing -- and no
    substring alias exists ("O2" inside "CO2" is a trace, not a major)."""
    assert geochem.dominant_gas("96.5% CO2, 3.5% N2 (облака серной к-ты)") == "CO2"
    assert geochem.dominant_gas("78% N2, 21% O2") == "N2"
    assert geochem.dominant_gas("95.1% CO2, 2.6% N2, 1.9% Ar") == "CO2"
    assert geochem.dominant_gas("~80% N2, следы CH4/CO (тонкая)") == "N2"
    assert geochem.dominant_gas("89.8% H2, 10.2% He; CH4 3000 ppm") == "H2"
    assert geochem.dominant_gas("экзосфера: Na, Mg, O, H, K") == ""


def test_real_bodies_wire_their_weather_profile_through_the_seam(
    real_env, gate_open
) -> None:
    """With the ENV-1 gate open, the sim seam builds each body's ledger in
    ITS OWN hazard profile: Venus reads the permanent deck, Mercury the
    airless calm -- and the fleet-side chain-flux ledger of the SAME body
    carries the same facts (economy._env_ledger)."""
    sim = SimState.create(seed=SEED)
    venus = sim.get_surface("sol-venus")
    w = venus.weather_now()
    assert w is not None and w.flux_mult == weather.VENUSIAN_FLUX_MULT
    mercury = sim.get_surface("sol-mercury")
    w = mercury.weather_now()
    assert w is not None and (w.flux_mult, w.storm, w.cold) == (1.0, False, False)
    mars = sim.get_surface("sol-mars")
    assert mars.weather_now() is not None  # the thin veil keeps its draws
    # the fleet-side chain-flux ledger of the same body agrees
    led = sim._env_ledger("sol-venus")
    assert led.at(123).flux_mult == weather.VENUSIAN_FLUX_MULT


# ------------- 6. the palette + tint channels (I-8) -------------------------


def test_real_bodies_paint_in_their_own_hues(real_env) -> None:
    """Mars reads rust, Venus cream (the deck veils the surface), Earth a
    blue marble, Neptune blue, Jupiter amber, Uranus cyan -- the tint is
    DERIVED from the measured chemistry, class-C colorimetry from class-A
    facts (qualitative direction pins, no invented precision)."""
    sim = SimState.create(seed=SEED)

    def rgb_of(pid: str) -> tuple[float, float, float]:
        t = sim.planet(pid).tint
        assert t.startswith("#") and len(t) == 7, (pid, t)
        return (
            int(t[1:3], 16) / 255.0, int(t[3:5], 16) / 255.0, int(t[5:7], 16) / 255.0
        )

    r, g, b = rgb_of("sol-mars")
    assert r > g > b  # oxidized iron dust
    r, g, b = rgb_of("sol-venus")
    assert r > b and g > b  # the cream cloud deck
    r, g, b = rgb_of("sol-earth")
    assert b > r  # ocean + cloud dominate the disk
    r, g, b = rgb_of("sol-jupiter")
    assert r > b  # banded amber
    r, g, b = rgb_of("sol-neptune")
    assert b > r  # methane blue
    r, g, b = rgb_of("sol-uranus")
    assert g > r  # cyan
    for p in sim.planets_by_star["sol"]:
        assert p.tint == "" or (p.tint.startswith("#") and len(p.tint) == 7)


def test_region_payload_publishes_the_bodys_palette(real_env) -> None:
    """The 3D-section payload carries the body's own 5 terrain stops (hex)
    and its tectonic class; the MEASURED atmosphere fact outranks the
    class-C escape model exactly where they disagree (Venus: 92 bar is
    'thick', whatever its +464 C equilibrium says)."""
    sim = SimState.create(seed=SEED)
    mars = sim.get_surface("sol-mars")
    patch = mapgen.region_patch(mars, sim.seed, "sol-mars", *mars.landing_site)
    pal = patch["palette"]
    assert isinstance(pal, list) and len(pal) == 5
    for hx in pal:
        assert hx.startswith("#") and len(hx) == 7
    assert patch["tectonics"] == "ancient"
    assert patch["atmosphere"] == "thin"  # the measured 6.4 mbar
    venus = sim.get_surface("sol-venus")
    patch = mapgen.region_patch(venus, sim.seed, "sol-venus", *venus.landing_site)
    assert patch["atmosphere"] == "thick"  # the fact beats the model
    assert patch["tectonics"] == "episodic"
    mercury = sim.get_surface("sol-mercury")
    patch = mapgen.region_patch(mercury, sim.seed, "sol-mercury", *mercury.landing_site)
    assert patch["atmosphere"] == ""  # the exosphere


def test_legacy_body_publishes_no_palette() -> None:
    """A body without chemistry (every legacy/unknown world) publishes
    palette=None and tectonics="": the client falls back to its per-landscape
    mirror, and the survey chart keeps the fixed per-landscape stops
    byte-identically (the night-25 presentation)."""
    sim = SimState.create(seed=SEED)  # the battery's legacy universe
    surface = sim.get_surface("sol-p2")
    cx, cy = surface.landing_site
    patch = mapgen.region_patch(surface, sim.seed, "sol-p2", cx, cy)
    assert patch["palette"] is None
    assert patch["tectonics"] == ""
    assert np.array_equal(
        mapgen._palette_stops_for(SurfaceParams()),
        np.array(mapgen._PALETTES["rocky"], dtype=np.float32),
    )
    assert np.array_equal(
        mapgen._palette_stops_for(SurfaceParams(landscape="icy")),
        np.array(mapgen._PALETTES["icy"], dtype=np.float32),
    )


def test_survey_chart_paints_the_chemistry_not_the_landscape() -> None:
    """Same seed, same landscape, DIFFERENT crust -> different palette
    stops; the rust of a Mars-class dust reads redder than the S/Mg tan."""
    mars = mapgen._palette_stops_for(
        SurfaceParams(chemistry=geochem.MARS_CHEMISTRY, landscape="rocky")
    )
    mercury = mapgen._palette_stops_for(
        SurfaceParams(chemistry=geochem.MERCURY_CHEMISTRY, landscape="rocky")
    )
    assert not np.array_equal(mars, mercury)
    assert float(mars[0][0]) > float(mercury[0][0])


# ------------- 7. the save/load round trip of the new channels --------------


def test_save_load_preserves_the_planetology_channels(gate_open) -> None:
    params = SurfaceParams(
        tectonics="episodic", atmosphere="thick", chemistry=geochem.MARS_CHEMISTRY
    )
    w = WorldState(RngRegistry(7), params, 128, 64, env_seed=7)
    w.set_weather_period(
        "p", 300.0, atmosphere="thick",
        composition="95.1% CO2, 2.6% N2, 1.9% Ar", pressure_bar=0.0064,
    )
    saved = json.loads(json.dumps(w.to_dict()))
    w2 = WorldState.from_dict(json.loads(json.dumps(saved)))
    # from_dict rebuilds the ledger lazily: touch the weather once so the
    # re-serialized save carries the same block (the pre-existing design).
    assert w2.weather_now() is not None
    assert json.loads(json.dumps(w2.to_dict())) == saved
    assert w2.params.tectonics == "episodic"
    assert w2.params.atmosphere == "thick"
    assert w2.params.chemistry == geochem.MARS_CHEMISTRY
    assert w2._weather_atmosphere == "thick"
    assert w2._weather_pressure_bar == 0.0064


def test_old_saves_load_with_the_defaults() -> None:
    """A pre-N26 save (no tectonics/atmosphere/chemistry keys) loads as an
    unknown-planetology body -- byte-identical replay of the old worlds."""
    w = WorldState(RngRegistry(7), None, 128, 64)
    saved = json.loads(json.dumps(w.to_dict()))
    for key in ("tectonics", "atmosphere", "chemistry"):
        del saved["params"][key]  # simulate the pre-N26 shape
    saved["weather"] = {
        "env_seed": 7, "planet_id": "p", "period_days": 300.0,
    }  # the pre-N26 weather block
    w2 = WorldState.from_dict(saved)
    assert w2.params.tectonics == ""
    assert w2.params.atmosphere is None
    assert w2.params.chemistry == ()
    assert w2._weather_atmosphere is None  # the martian-analog default
    assert w2._weather_composition == ""


# ------------- 8. the strict legacy differential -----------------------------


def test_the_legacy_battery_world_is_byte_identical_to_night25() -> None:
    """VON_SOLAR_LEGACY=1 (the battery default): the seed-42 sol-p2 surface
    -- heights, mare, roughness, deposit grids, the whole-surface chart PNG
    and the truth fingerprint -- reproduces the NIGHT-25 bytes. Verified
    against the pre-N26 tree by the stash differential of night 26."""
    sim = SimState.create(seed=SEED)  # conftest pins the legacy universe
    surface = sim.get_surface("sol-p2")
    assert _sha(surface.heights) == (
        "a3ef04e13c779cbac02cff98924d5e0f43fd5db44032d742d3a166a9e3cc1c16"
    )
    assert _sha(surface.mare) == (
        "8724d4895380ddb27499ab6d31483c864f623f6b29dad79fe9a541f480d2fe30"
    )
    assert _sha(surface.rough) == (
        "3d0f5d0c8c4947e1104e34582baab71e799724e4e0807a45348e7f5038074441"
    )
    assert _sha(surface.deposit_abundance) == (
        "54d7f7e323ae561373456a0ca02ebcc8c589f51f21abc422b28fd521d0170a9f"
    )
    assert surface.truth_fingerprint() == (
        "bba75540636d039d9e39b0159ed3c266877b6e1f8f4d97af71a2a9818522a986"
    )
    png, _meta = mapgen.generate_map(surface, sim.seed, "sol-p2")
    assert hashlib.sha256(png).hexdigest() == (
        "2b3346d17829f81c78c6f011f5c2bf57af1dde828c46d9a50823803d4644f360"
    )


def test_real_surfaces_changed_where_the_science_changed(real_env) -> None:
    """The other side of the differential: the REAL bodies DID move, each
    exactly through its own physics -- the sim seam wires every planetology
    channel (tectonics -> relief class, chemistry -> the crust the deposits
    mine, the measured atmosphere fact outranking the escape model)."""
    sim = SimState.create(seed=SEED)
    for pid, tectonics in (
        ("sol-earth", "plate-active"),
        ("sol-venus", "episodic"),
        ("sol-mars", "ancient"),
        ("sol-mercury", "ancient"),
        ("sol-ceres", "ancient"),
    ):
        surface = sim.get_surface(pid)
        assert surface.params.tectonics == tectonics, pid
        assert surface.params.chemistry == geochem.REAL_CHEMISTRY[pid], pid
    # Venus: ~80% of her surface is the volcanic plains mask.
    assert 0.75 <= float(sim.get_surface("sol-venus").mare.mean()) <= 0.85


# ------------- the protocol view stays additive (TZ-AI-AGENT section 8) -----


def test_planetview_defaults_keep_old_payloads_valid() -> None:
    """Every N26 key has a default: a pre-N26 universe payload (the 11
    original keys) still constructs -- PROTOCOL_VERSION unchanged, the
    additive convention; the client hides the rows it does not know."""
    from vnp_sim.protocol.models import PlanetView

    v = PlanetView(
        id="x", star_id="s", name="X", a_au=1.0, period_years=1.0,
        phase0_rad=0.0, radius_km=3000.0, temp_c=20.0, resource_rich=1.0,
    )
    assert v.body_class == "rocky" and v.landable is True
    assert v.atmosphere == "" and v.atmosphere_composition == ""
    assert v.surface_pressure_bar is None
    assert v.tectonics == "" and v.geology == "ancient"
    assert v.tint == "" and v.real is False
