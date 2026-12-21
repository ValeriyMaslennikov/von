"""N24 (TZ-PROBE-BLUEPRINT): the engineering schematic card under test.

The card is the CLIENT's single data source (I-8): every mass must come
from the sim's own ledgers -- the stage structures, the engine catalog,
the genome -- with the uniform legacy abstraction published HONESTLY
(undecomposed mass flagged, never invented).
"""

from __future__ import annotations

import pytest

from vnp_sim.universe.propulsion import ENGINES
from vnp_sim.universe.sim import SimState

SEED = 20261212
ION = "electric-ion"
NTP = "nuclear-thermal"


def _uniform_sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("P-1", "sol", "sol-p1", is_bot=False)
    return sim


def _build_designed(sim: SimState, ship, design: dict) -> object:
    """The honest public build path (the retry is the mutation channel)."""
    ship.state = "ORBITING"
    for _ in range(400):
        ship.hold_kg = 2_000_000.0
        ship.set_tanks(ship.fuel_cap_kg)
        if sim.build_child(ship.id, design=dict(design)):
            return max(sim.ships.values(), key=lambda s: s.gen)
    raise AssertionError(f"design never built: {ship.last_result}")


def test_uniform_ship_publishes_one_honest_stage() -> None:
    sim = _uniform_sim()
    ship = sim.ships["P-1"]
    card = ship.to_view(0, sim)["blueprint"]
    assert len(card["stages"]) == 1
    st = card["stages"][0]
    assert st["role"] == "bus" and st["family"] == ship.engine_name
    # the cluster is catalog-honest; the rest is the UNDECOMPOSED genome mass
    n = max(1, ship.engines)
    assert st["cluster_mass_kg"] == pytest.approx(
        n * ENGINES[ship.engine_name].engine_mass_kg, abs=0.1
    )
    assert st["structure_kg"] == pytest.approx(
        ship.dry_kg - st["cluster_mass_kg"], abs=0.1
    )
    assert st["tank_shell_kg"] is None  # honestly unknown, not invented
    assert st["attribution"], "the uniform card must SAY it is undecomposed"
    assert card["totals"]["decomposed"] is False


def test_designed_stack_publishes_per_stage_masses_that_sum() -> None:
    sim = _uniform_sim()
    parent = sim.ships["P-1"]
    design = {
        "engine": ION,
        "stages": 3,
        "engines": 2,
        "dry_kg": 200000.0,
        "stage_engines": [ION, ION, NTP],
        "stage_fuel_frac": [0.6, 0.25, 0.15],
    }
    child = _build_designed(sim, parent, design)
    card = child.to_view(sim.tick, sim)["blueprint"]
    assert card["totals"]["decomposed"] is True
    stages = card["stages"]
    assert len(stages) == 3
    # the mutation channel may redraw families between build attempts: the
    # card must mirror the BUILT stack (the child's own stage truth), not
    # the input design -- I-1: the world decided, the card reports.
    fams = [st["family"] for st in stages]
    assert fams == list(child.stage_families[: child.attached_stages])
    # the per-stage decomposition closes to the ledger (structure+tank+cluster
    # == the stage's OWN dry mass; the mechanism rides INSIDE the structure)
    for st, struct in zip(stages, child.stage_structs, strict=True):
        total = st["cluster_mass_kg"] + st["tank_shell_kg"] + st["structure_kg"]
        assert total == pytest.approx(struct.dry_kg, abs=1.0)
        assert st["engines_n"] == struct.engines_n
        assert st["mechanism_kg"] == pytest.approx(
            struct.mechanism_kg, abs=0.1
        )
    # the WHOLE stack closes to the craft's dry mass (the §6.1 invariant)
    assert sum(st["cluster_mass_kg"] + st["tank_shell_kg"] + st["structure_kg"]
               for st in stages) == pytest.approx(child.dry_kg, abs=2.0)
    # the bus is the LAST stage of the stack
    assert stages[-1]["role"] == "bus"
    assert all(s["role"] == "booster" for s in stages[:-1])
    # modules_mounted is the SUM of the stages' clusters
    assert card["totals"]["modules_mounted"] == sum(
        s["engines_n"] for s in stages
    )


def test_bus_budget_lists_the_real_subsystems() -> None:
    sim = _uniform_sim()
    ship = sim.ships["P-1"]
    card = ship.to_view(0, sim)["blueprint"]
    bus = card["bus"]
    assert bus["rover_count"] == ship.genome.rover_count
    assert bus["tank_material"] == ship.genome.tank_material
    # TZ-COMMS: the telecom stack is bus equipment -- stated, Class-A
    assert bus["comms"]["dish_m"] == pytest.approx(3.66)
    assert bus["comms"]["tx_w"] == pytest.approx(23.0)
    assert bus["comms"]["band"] == "X"


def test_totals_match_the_telemetry_of_the_fleet_view() -> None:
    sim = _uniform_sim()
    ship = sim.ships["P-1"]
    view = ship.to_view(0, sim)
    card = view["blueprint"]
    assert card["totals"]["dry_kg"] == view["dry_kg"]
    assert card["totals"]["fuel_cap_kg"] == view["fuel_cap_kg"]
    assert card["totals"]["hold_cap_kg"] == view["hold_cap_kg"]
    assert card["totals"]["stages"] == view["stages"]


def test_stage_states_ride_the_card() -> None:
    """detach_stage flips the bottom stage to carried on the card too."""
    sim = _uniform_sim()
    parent = sim.ships["P-1"]
    design = {
        "engine": ION,
        "stages": 2,
        "engines": 2,
        "dry_kg": 200000.0,
        "stage_engines": [ION, NTP],
        "stage_fuel_frac": [0.7, 0.3],
    }
    child = _build_designed(sim, parent, design)
    assert sim.detach_stage(child.id)
    card = child.to_view(sim.tick, sim)["blueprint"]
    # the demounted stage is CARRIED mass -- still aboard, listed on the
    # card with its honest state (the stack LENGTH does not shrink: the
    # mass is passive, not gone)
    assert card["stages"][0]["state"] == "carried"
    assert card["stages"][1]["state"] == "attached"
    assert card["totals"]["stages_attached"] == child.stages
