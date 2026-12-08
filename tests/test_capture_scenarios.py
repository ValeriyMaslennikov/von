"""Scenario runner tests (owner directive 2026-12-05): the sweep axes must
really change the STARTING CONDITIONS — fleet cap, richness (with intel
rebuilt so bots see the same environment), start planet, bot strategy —
while the physics stays untouched."""

from __future__ import annotations

import pytest  # noqa: F401  (pytest.raises больше не используется)

import vnp_sim.universe.sim as simmod
from scripts.capture_scenarios import Scenario, build_sim, scenario_list


@pytest.fixture(autouse=True)
def _restore_fleet_cap():
    """build_sim() patches simmod.MAX_SHIPS for the run's lifetime — restore
    it after every test so the (owner-decided) default None never leaks."""
    saved = simmod.MAX_SHIPS
    yield
    simmod.MAX_SHIPS = saved


def test_scenario_list_is_unique_and_wide() -> None:
    scs = scenario_list()
    ids = [s.id for s in scs]
    assert len(ids) == len(set(ids))
    assert len(scs) >= 12  # owner asked for a wide sweep
    axes = {(s.probes, s.fleet_cap, s.rich, s.bot) for s in scs}
    assert len(axes) >= 8  # probes, cap, rich, bot all vary


def test_build_sim_applies_fleet_cap() -> None:
    sc = Scenario("t", 42, 1, "best", 12, 1.0, "my")
    sim = build_sim(sc)
    assert simmod.MAX_SHIPS == 12
    assert len(sim.ships) == 1
    # spawn_ship сам лимит не проверяет — runner guard останавливает спавн
    # на cap (spawn_bot_ship поднимает RuntimeError, но фиксирует планету).
    for i in range(20):
        if len(sim.ships) >= 12:
            break
        sim.spawn_ship(f"x{i:02d}", "sol", "sol-p2", is_bot=True, bot_class=None)
    assert len(sim.ships) == 12


def test_build_sim_rich_multiplier_reaches_the_environment_and_intel() -> None:
    base = build_sim(Scenario("t", 42, 1, "best", 24, 1.0, "my"))
    rich = build_sim(Scenario("t", 42, 1, "best", 24, 2.0, "my"))
    ids = [p.id for ps in base.planets_by_star.values() for p in ps]
    for pid in ids[:5]:
        pb, pr = base.planet(pid), rich.planet(pid)
        assert pr.resource_rich == pytest.approx(pb.resource_rich * 2.0)
        # Bots must SEE the same environment they live in.
        intel_rich = {p["id"]: p["resource_rich"] for p in rich._intel["planets"]}
        assert intel_rich[pid] == pr.resource_rich


def test_build_sim_start_planet_and_bots() -> None:
    sim = build_sim(Scenario("t", 42, 2, "sol-p1", 24, 1.0, "my"))
    for s in sim.ships.values():
        assert s.planet_id == "sol-p1"
    sim2 = build_sim(Scenario("t", 42, 1, "best", 24, 1.0, "demo"))
    ship = next(iter(sim2.ships.values()))
    assert ship.planet_id == sim2.best_planet_of("sol").id
    assert ship.is_bot
