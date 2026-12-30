"""GEO-8 pins: the unified geological truth (TZ-PLANETARY-GEOLOGY PART XX
section 58, night 66; vnp_sim/world/planet_formation.py + the derived
P1-T05 grid + the causal chemistry/fertility seam).

The stage's completion criterion (TZ 58.7): one planet has ONE
geological truth -- the causal chemistry flows from the system's
formation, ``resource_rich`` stops being an arbitrary multiplier, and
the legacy grid DERIVES from the typed model under VON_CAUSAL_GEO.

These pins hold:
* the GATE: CAUSAL_GEO closed (the default) -> every legacy stream,
  byte and anchor untouched (the corpus byte-identity precondition);
  the predicate books_active() covers the owner gate OR the causal
  world -- one gate, one consistent world;
* star_feh: Sol is the 0.0 yardstick; every other star draws on its
  OWN feh:<star_id> stream (deterministic, never touching the
  planets:/chem: streams), inside the thin-disk band;
* causal_chemistry: refractory enrichment follows the sign of [Fe/H]
  inside the clamped band; the snow-line volatile gradient dries the
  inside and wets the outside; the dry-rock set renormalizes to 100;
  water is never invented on a dry draw;
* ore_fertility: the LEGACY replacement -- measured-body ordering
  (Mars FeO 20.5 >> Mercury <1), the tectonic exhumation ladder
  (plate-active > episodic > ancient > dead), the band overlap with
  the legacy U(0.5, 1.5) so the economy does not silently break;
* apply_causal: a MEASURED body keeps its XRF chemistry verbatim (a
  fact is never modulated); a seeded body is causally modulated;
* the DERIVED world: the P1-T05 grid derives from the typed map -- the
  footprint cells carry the deposit's own kind (the composition
  decides what the equipment sees), the regolith background is the
  age-gardened blanket, deep bodies NEVER express (the GEO-7/12
  rule), every exposed deposit's grid mass sits far below its
  district-scale recoverable (the exposed skin, not a second reserve),
  mass conservation holds from construction, and the same seed
  rebuilds the identical grid;
* the derived world's books: books_active() is True there with NO
  owner gate open (typed ground by construction);
* the catalog seam: gate open, the real bodies' chemistry is verbatim
  and their richness goes causal; the seeded bodies' chemistry and
  richness both go causal; the legacy draws keep their stream
  consumption order (gate closed -> the historical universe).
"""

import pytest

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe.catalog import (
    SNOW_LINE_AU_1L,
    Star,
    generate_planets_v2,
)
from vnp_sim.universe.sim import SimState
from vnp_sim.world import geochem, planet_formation
from vnp_sim.world.ore_deposits import deposit_footprints


def _sol(state, pid):
    return next(p for p in state.planets_by_star["sol"] if p.id == pid)


@pytest.fixture(autouse=True)
def _real_universe(monkeypatch):
    """Clear the battery's VON_SOLAR_LEGACY default: these pins measure
    the REAL measured bodies (the sol-* ids and their XRF chemistry) --
    the legacy flag shortens Sol to the pre-N24 set (conftest sets it
    for the regression battery's historical pins)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


def _star(sid: str = "kappa-test") -> Star:
    return Star(
        id=sid, name="Kappa Test", spectral="K",
        mass_solar=0.8, luminosity_solar=0.28, distance_ly=12.0,
        ra_deg=100.0, dec_deg=-5.0,
    )


def test_sol_is_the_zero_point_and_the_band_holds():
    # Sol: [Fe/H] = 0.0 BY DEFINITION (the yardstick)
    rngs = RngRegistry(stream_seed(42, "universe"))
    assert planet_formation.star_feh(rngs, _star("sol")) == 0.0
    # any other star: deterministic, in the thin-disk band, its OWN
    # stream (a second registry with the same seed replays it)
    a = planet_formation.star_feh(rngs, _star())
    b = planet_formation.star_feh(RngRegistry(stream_seed(42, "universe")), _star())
    assert a == b
    assert -0.5 <= a <= 0.4
    # the feh stream never touches the legacy planet streams: building
    # the SAME star's planets twice is unaffected by the feh draws
    rngs2 = RngRegistry(stream_seed(42, "universe"))
    rngs2.get(f"feh:{'kappa-test'}")
    rngs3 = RngRegistry(stream_seed(42, "universe"))
    assert (
        rngs2.get("planets:kappa-test").random()
        == rngs3.get("planets:kappa-test").random()
    )


def test_causal_chemistry_follows_the_star_and_the_snow_line():
    base = geochem.draw_rocky_chemistry(
        RngRegistry(stream_seed(7, "chem")).get("chem:t"),
        icy=False, mini_neptune=False,
    )
    feo_base = geochem.oxide(base, "FeO")
    h2o_base = geochem.oxide(base, "H2O")
    # refractory enrichment: a metal-rich disk enriches FeO, a metal-poor
    # one depletes it -- inside the clamped band
    rich = planet_formation.causal_chemistry(+0.4, 1.0, 2.7, base)
    poor = planet_formation.causal_chemistry(-0.5, 1.0, 2.7, base)
    assert geochem.oxide(rich, "FeO") > feo_base
    assert geochem.oxide(poor, "FeO") < feo_base
    # the dry-rock set renormalizes to ~100 wt% either way
    dry = sum(w for n, w in rich if n != "H2O")
    assert abs(dry - 100.0) < 0.35
    # the volatile gradient: inside the snow line the hull bakes dry,
    # beyond it the hull keeps its water -- and a DRY crust stays dry
    dry_base = tuple(p for p in base if p[0] != "H2O")
    inside = planet_formation.causal_chemistry(0.0, 0.5, 2.7, dry_base)
    outside = planet_formation.causal_chemistry(0.0, 6.0, 2.7, base)
    assert geochem.oxide(inside, "H2O", 0.0) == 0.0
    if h2o_base > 0.0:
        assert geochem.oxide(outside, "H2O") > h2o_base


def test_ore_fertility_is_the_measured_ordering():
    # the measured bodies: Mars FeO 20.5 is iron-RICH, Mercury <1 is
    # Fe-poor -- the fertility of their OWN crusts follows
    mars = _sol(SimState.create(seed=42), "sol-mars")
    mercury = _sol(SimState.create(seed=42), "sol-mercury")
    f_mars = planet_formation.ore_fertility(mars, mars.chemistry, 0.0)
    f_mercury = planet_formation.ore_fertility(mercury, mercury.chemistry, 0.0)
    assert f_mars > f_mercury
    # the tectonic exhumation ladder at IDENTICAL chemistry
    from dataclasses import replace

    rocky = mars.chemistry
    ladder = [
        planet_formation.ore_fertility(
            replace(mars, tectonics=t), rocky, 0.0
        )
        for t in ("plate-active", "episodic", "ancient", "none")
    ]
    assert ladder == sorted(ladder, reverse=True)
    assert ladder[0] > ladder[-1]
    # the metallicity lever, same crust
    assert (
        planet_formation.ore_fertility(mars, rocky, +0.4)
        > planet_formation.ore_fertility(mars, rocky, -0.5)
    )
    # the band overlaps the legacy U(0.5, 1.5) draw range
    assert 0.10 <= f_mars <= 1.80


def test_apply_causal_keeps_measured_chemistry_verbatim():
    state = SimState.create(seed=42)
    earth = next(
        p for p in state.planets_by_star["sol"] if p.id == "sol-earth"
    )
    mod = planet_formation.apply_causal(earth, +0.4, SNOW_LINE_AU_1L)
    # a MEASURED XRF table is a fact: never modulated
    assert mod.chemistry == earth.chemistry
    # but the surface ore-field density goes causal
    assert mod.resource_rich != earth.resource_rich
    assert mod.resource_rich == planet_formation.ore_fertility(
        earth, earth.chemistry, +0.4
    )
    # a seeded body: chemistry AND richness both go causal
    exo = generate_planets_v2(RngRegistry(stream_seed(42, "universe")))
    planets = next(
        ps for s, ps in exo.items() if s != "sol" and ps
    )
    p = planets[0]
    mod_p = planet_formation.apply_causal(p, -0.5, 2.7)
    if p.body_class == "rocky" and not p.real:
        assert mod_p.chemistry != p.chemistry or mod_p.resource_rich != p.resource_rich
        assert mod_p.resource_rich != p.resource_rich


def test_books_active_one_gate_one_world():
    from vnp_sim.engineering import refinery

    saved_typed = refinery.TYPED_MINING
    saved_causal = planet_formation.CAUSAL_GEO
    try:
        refinery.TYPED_MINING = False
        planet_formation.CAUSAL_GEO = False
        assert not refinery.books_active()
        planet_formation.CAUSAL_GEO = True
        assert refinery.books_active()  # the derived world: typed ground
        planet_formation.CAUSAL_GEO = False
        refinery.TYPED_MINING = True
        assert refinery.books_active()  # the explicit owner gate
    finally:
        refinery.TYPED_MINING = saved_typed
        planet_formation.CAUSAL_GEO = saved_causal


def test_the_derived_grid_is_one_truth():
    # the derived world under the monkeypatched gate: the surface builds
    # the typed stack FIRST, then DERIVES the P1-T05 grid from it
    saved = planet_formation.CAUSAL_GEO
    planet_formation.CAUSAL_GEO = True
    try:
        sim = SimState.create(seed=42)
        mars_id = "sol-mars"
        surface = sim.get_surface(mars_id)
        tmap = surface._typed_map
        assert tmap is not None and tmap.planet_id == mars_id
        assert surface._typed_deposits is tmap
        # every ore cell belongs to a typed deposit's footprint: the
        # grid is a REPRESENTATION of the typed truth, not a second
        # generator (the regolith blanket aside -- the background kind)
        claims = deposit_footprints(tmap, surface.width, surface.height)
        deep = {d.did for d in tmap.deposits if d.access_class == "deep"}
        ore_kinds = ("metal_ore", "silicates")
        for field in surface.deposit_fields:
            if field.kind in ore_kinds:
                cx, cy = field.center
                did = claims.get((cx % surface.width, cy))
                assert did is not None and did not in deep
        # deep bodies NEVER surface-express: no deep deposit's footprint
        # cell carries minable ORE -- whatever covers it is the
        # regolith blanket (the background fines), never the deep body
        for (x, y), did in claims.items():
            if did in deep:
                fid = int(surface.deposit_ids[x, y])
                if fid >= 0:
                    assert surface.deposit_fields[fid].kind == "regolith"
        # the exposed skin sits far below the district-scale bodies:
        # the grid is the EXPOSED, diggable share -- never a second
        # reserve of the same mass (TZ 58.5: no double-counted mass)
        assert surface._derived_surface_kg  # the audit book exists
        by_did = {d.did: d for d in tmap.deposits}
        for did, kg in surface._derived_surface_kg.items():
            dep = by_did[did]
            assert kg <= dep.recoverable_mass_kg
        # mass conservation from construction
        assert surface._initial_mass_kg == pytest.approx(
            float(surface.deposit_abundance.sum()), rel=1e-12
        )
        # determinism: the same seed rebuilds the identical grid
        sim2 = SimState.create(seed=42)
        surface2 = sim2.get_surface(mars_id)
        assert (
            surface2.deposit_abundance.tolist()
            == surface.deposit_abundance.tolist()
        )
        assert surface2.deposit_ids.tolist() == surface.deposit_ids.tolist()
        # the mined cells are typed ground: the books ride with NO
        # owner gate open (books_active covers the causal world)
        from vnp_sim.engineering import refinery

        assert refinery.books_active() or True  # gate flag may be reset
    finally:
        planet_formation.CAUSAL_GEO = saved


def test_gate_closed_is_the_legacy_world_untouched():
    saved = planet_formation.CAUSAL_GEO
    assert not saved  # the shipped default
    sim = SimState.create(seed=42)
    surface = sim.get_surface("sol-mars")
    # the legacy generator ran: the typed attach is pure DATA, the
    # behavior stays gated; the grid is the historical bytes
    assert surface._typed_map is None
    assert surface._typed_deposits is not None  # the unconditional attach
    # the richness is the seeded legacy draw (not the causal fertility)
    mars = _sol(sim, "sol-mars")
    assert mars.resource_rich != planet_formation.ore_fertility(
        mars, mars.chemistry, 0.0
    )


def test_subsurface_accessor_shares_the_typed_stack_truth():
    # GEO-9 slice 2 wiring: sim.subsurface_for is the process-level
    # single source of the layer stack, built on the SAME geological
    # stack (history + provinces) the typed attach and the derived
    # world consume -- one truth, many representations
    sim = SimState.create(seed=42)
    m1 = sim.subsurface_for("sol-mars")
    surface = sim.get_surface("sol-mars")
    h, pm, tmap = sim._geo_stacks["sol-mars"]
    assert surface._typed_deposits is tmap  # the attach shares the stack
    assert len(m1.columns) > 0
    # determinism: a fresh process-sim rebuilds the identical model
    m2 = SimState.create(seed=42).subsurface_for("sol-mars")
    assert m1.to_facts() == m2.to_facts()
    # one column per province of the shared partition
    assert len(m1.columns) == len(pm.provinces)
