"""PHASE 5 completion: the live fleet design through the constructor
(engineering/fleet_design.py + the owner-gated VEHICLE_CHECKS integration
in universe/economy.py build_child).

The seed fleet blueprint must pass the hierarchy firewall at its birth
world; mutations that cannot live where they are replicated are refused
under the open gate; the closed gate changes nothing.
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering.fleet_design import (
    fleet_design_verdict,
    fleet_vehicle,
    local_flux_w_m2,
)
from vnp_sim.universe.genome import Genome


def test_seed_genome_vehicle_validates_at_home() -> None:
    """Generation 1's own blueprint passes the constructor at its birth
    world's REAL gravity (sol-p1, 5.28 m/s2) and 1 AU-equivalent flux."""
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=20261207)
    g = sim.planet("sol-p1").gravity_ms2
    v = fleet_vehicle(Genome.seed_genome())
    assert len(v.stages) == 1 and not v.stages[0].jettisoned
    codes = [
        viol.code
        for viol in v.validate(gravity_ms2=g, flux_w_m2=1361.0)
    ]
    assert codes == [], f"seed blueprint must be clean: {codes}"


def test_fleet_design_verdict_local_physics() -> None:
    """The verdict runs at the child's OWN world: a heavy mutation on a
    heavy world is refused (twr family), the same design on a light
    world passes the TWR gate."""
    heavy = Genome(
        engine_name="nuclear-pulse",
        stages=1,
        dry_kg=160_000.0,
        rover_count=2,
        fuel_frac=1.0,
        hold_frac=1.0,
        engines=1,
    )
    light_world = fleet_design_verdict(heavy, 1.0, 1361.0)
    heavy_world = fleet_design_verdict(heavy, 12.0, 1361.0)
    assert any("twr" in v.code for v in heavy_world) and not any(
        "twr" in v.code for v in light_world
    )


def test_local_flux_inverse_square() -> None:
    assert local_flux_w_m2(1.0, 1.0) == pytest.approx(1361.0)
    assert local_flux_w_m2(1.0, 2.0) == pytest.approx(1361.0 / 4.0)


def test_engine_life_bites_on_the_mission_ticket() -> None:
    """The fleet design life prices the mission dv against the drive
    resource: a fatigued drive component is refused."""
    v = fleet_vehicle(Genome.seed_genome())
    eng = next(
        c for c in v.stages[0].assembly.components if c.kind == "engine"
    )
    object.__setattr__(
        eng,
        "extra",
        {"engine_name": eng.extra.get("engine_name", "?"), "rated_burn_s": 1.0},
    )
    codes = [viol.code for viol in v.validate()]
    assert any("engine_life" in c for c in codes)


def test_gate_closed_changes_nothing() -> None:
    """The shipped default: the verdict module exists but the fleet path
    must not read it (VEHICLE_CHECKS False)."""
    from vnp_sim.engineering import fleet_design as fd

    assert fd.VEHICLE_CHECKS is False


def test_build_child_gate_open_refuses_unbuildable_worlds(monkeypatch) -> None:
    """Under VON_VEHICLE_CHECKS=1 a child replicated on a heavy world is
    refused with the verdict codes; the closed gate behaves as before.

    Every attempt redraws the mutation (the fleet's own rule), so both
    loops retry: the closed gate must SUCCEED within a bounded number of
    attempts, the open heavy-world gate must produce a verdict refusal
    (twr_*) at least once within the same budget.
    """
    from vnp_sim.universe import sim as sim_mod

    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("P-1", "sol", "sol-p1", is_bot=False)
    ship.hold_kg = 1_000_000.0
    ok = any(sim.build_child(ship.id) for _ in range(15))
    assert ok is True  # closed gate: the baseline behavior stands

    monkeypatch.setattr(
        "vnp_sim.engineering.fleet_design.VEHICLE_CHECKS", True
    )
    # A heavy world: the same mutation cannot honestly lift off there.
    monkeypatch.setattr(
        "vnp_sim.universe.economy.surface_gravity_ms2", lambda p: 12.0
    )
    sim.spawn_ship("P-2", "sol", "sol-p1", is_bot=False)
    sim.ships["P-2"].hold_kg = 1_000_000.0
    verdict_hits = 0
    for _ in range(15):
        if sim.build_child("P-2"):
            continue
        if "twr" in str(sim.ships["P-2"].last_result):
            verdict_hits += 1
    assert verdict_hits > 0, (
        "open gate must refuse heavy-world blueprints, got "
        f"{sim.ships['P-2'].last_result}"
    )
