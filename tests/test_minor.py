"""PHASE 6 completion: derived planetology + minor bodies (universe/minor.py).

Atmosphere and geology are DERIVED properties on the seeded Planet (no
stored field -> replays and fingerprints are byte-identical). Belts are
seeded public astrometry; the skim interaction is owner-gated and
mass-conserving (the belt ledger drops by exactly what the hold gains).
"""

from __future__ import annotations

import pytest

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe import minor as minor_mod
from vnp_sim.universe.catalog import build_universe
from vnp_sim.universe.minor import MinorBody, generate_minor_bodies


@pytest.fixture()
def universe():
    return build_universe(2026)


def test_atmosphere_matches_the_retention_model(universe) -> None:
    """The derived class is the SAME physics the surface renderer paints."""
    from vnp_sim.world.mapgen import atmosphere_for

    _, by_star = universe
    checked = 0
    for planets in by_star.values():
        for p in planets:
            assert p.atmosphere == atmosphere_for(
                p.radius_km, p.gravity_ms2, p.temp_c
            )
            checked += 1
    assert checked >= 10


def test_atmosphere_calibration_bodies() -> None:
    """Moon-like worlds keep nothing; an Earth-twin keeps a thick veil."""
    from dataclasses import replace

    _, by_star = build_universe(2026)
    base = next(p for ps in by_star.values() for p in ps)
    moon = replace(base, radius_km=1737.0, gravity_ms2=1.62, temp_c=-20.0)
    earth = replace(base, radius_km=6371.0, gravity_ms2=9.81, temp_c=15.0)
    assert moon.atmosphere == ""
    assert earth.atmosphere == "thick"


def test_geology_age_classes(universe) -> None:
    _, by_star = universe
    seen = {p.geology for ps in by_star.values() for p in ps}
    assert seen <= {"young", "mature", "ancient"}
    assert seen  # at least one class is present in the seeded universe


def test_belts_are_deterministic_and_in_gaps() -> None:
    """Same seed -> same belts; a belt sits between two seeded planets."""
    _, by_star = build_universe(20261207)

    def gen() -> dict:
        return generate_minor_bodies(
            RngRegistry(stream_seed(20261207, "universe")), by_star
        )

    assert gen() == gen()
    for star_id, belts in gen().items():
        planets = sorted(by_star[star_id], key=lambda p: p.a_au)
        for belt in belts:
            inside = [p for p in planets if belt.inner_au > p.a_au]
            outside = [p for p in planets if p.a_au > belt.outer_au]
            assert inside and outside  # the band straddles a real gap


def test_belt_astrometry_is_public_intel() -> None:
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=20261207)
    rows = sim.intel["belts"]
    assert isinstance(rows, list)
    for row in rows:
        assert {"id", "star_id", "inner_au", "outer_au", "mass_kg"} <= set(row)


def test_skim_gate_closed_refused() -> None:
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=20261207)
    ship = sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    assert minor_mod.SMALL_BODIES is False
    assert sim.skim_belt(ship.id) is False
    assert ship.last_result == "belt_mining_off"


def _with_belt(sim, star_id: str = "sol", mass_kg: float = 5.0e19) -> MinorBody:
    belt = MinorBody(
        id=f"{star_id}-belt-test", star_id=star_id,
        inner_au=2.0, outer_au=3.0, mass_kg=mass_kg, resource_rich=1.0,
    )
    sim.minor_bodies[star_id] = (belt,)
    sim.belt_mass_left[belt.id] = belt.mass_kg
    return belt


def test_skim_is_mass_conserving(monkeypatch) -> None:
    """Belt ledger drops by exactly what the hold gains; fuel pays the dv."""
    from vnp_sim.universe.sim import SimState

    monkeypatch.setattr(minor_mod, "SMALL_BODIES", True)
    sim = SimState.create(seed=20261207)
    ship = sim.spawn_ship("S-2", "sol", "sol-p1", is_bot=False)
    belt = _with_belt(sim)
    fuel0, hold0, ledger0 = ship.fuel_kg, ship.hold_kg, sim.belt_mass_left[belt.id]
    assert sim.skim_belt(ship.id) is True
    assert ship.hold_kg == pytest.approx(hold0 + 4000.0 * ship.panel_health)
    assert ship.fuel_kg < fuel0
    assert sim.belt_mass_left[belt.id] == pytest.approx(
        ledger0 - (ship.hold_kg - hold0)
    )
    assert any(e["event"] == "BELT_SKIMMED" for e in sim.drain_events())


def test_skim_exhausts_the_belt(monkeypatch) -> None:
    """The belt is finite: a drained ledger refuses further skims."""
    from vnp_sim.universe.sim import SimState

    monkeypatch.setattr(minor_mod, "SMALL_BODIES", True)
    sim = SimState.create(seed=20261207)
    ship = sim.spawn_ship("S-3", "sol", "sol-p1", is_bot=False)
    belt = _with_belt(sim, mass_kg=1000.0)
    sim.belt_mass_left[belt.id] = 0.0  # exhausted
    assert sim.skim_belt(ship.id) is False
    assert ship.last_result == "no_belt_here"
    assert "BELT_SKIMMED" not in [e["event"] for e in sim.drain_events()]


def test_skim_without_a_belt_refuses(monkeypatch) -> None:
    from vnp_sim.universe.sim import SimState

    monkeypatch.setattr(minor_mod, "SMALL_BODIES", True)
    sim = SimState.create(seed=20261207)
    ship = sim.spawn_ship("S-4", "sol", "sol-p1", is_bot=False)
    if any(sim.minor_bodies.get("sol", ())):
        del sim.minor_bodies["sol"]
    assert sim.skim_belt(ship.id) is False
    assert ship.last_result == "no_belt_here"


def test_skim_gate_module_constant_is_the_only_switch(monkeypatch) -> None:
    """The gate module constant is the ONLY switch for the INTERACTION (no
    hidden env reads at call time): monkeypatching flips behavior for the
    same process. The old version of this test asserted `bool in (True,
    False)` twice -- a pure tautology that could never fail (cleanup
    2026-12-17). Real pin now: gate OFF + a REAL belt next door -> the skim
    refuses with the gate reason (belt_mining_off). Belt ASTROMETRY is
    public either way (generation is NOT gated -- README PHASE 6)."""
    from vnp_sim.universe.sim import SimState

    monkeypatch.setattr(minor_mod, "SMALL_BODIES", False)
    sim = SimState.create(seed=20261207)
    ship = sim.spawn_ship("S-5", "sol", "sol-p1", is_bot=False)
    belt = _with_belt(sim, mass_kg=1000.0)  # a live belt RIGHT THERE
    assert sim.belt_mass_left[belt.id] == 1000.0
    assert sim.skim_belt(ship.id) is False
    assert ship.last_result == "belt_mining_off"
    assert "BELT_SKIMMED" not in [e["event"] for e in sim.drain_events()]
