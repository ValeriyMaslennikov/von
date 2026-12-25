"""N24 (TZ-PROBE-BLUEPRINT): the engineering schematic card under test.

The card is the CLIENT's single data source (I-8): every mass must come
from the sim's own ledgers -- the stage structures, the engine catalog,
the genome -- with the uniform legacy abstraction published HONESTLY
(undecomposed mass flagged, never invented).

N36 (owner directive: «всё ещё нельзя посмотреть полную информацию в
чертеже ступеней»): the card carries the FULL per-stage engineering
record -- live per-tank stocks with substances, the hours book, the
catalog spec, the Δv budget/remaining and the liftoff TWR -- and a
multi-stage UNIFORM craft publishes its burn model's own N-stage plan
(the sequential model burns/sheds exactly 1/N shares; the cluster on the
bottom ignition stage; the pool not split per stage). These pins hold
every number to the sim's own books.
"""

from __future__ import annotations

import pytest

from vnp_sim.universe.orbits import surface_gravity_ms2
from vnp_sim.universe.propulsion import ENGINES, staged_delta_v_kms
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


def test_uniform_ship_publishes_its_burn_model_stages() -> None:
    """N36: a multi-stage UNIFORM craft shows the burn model's own plan.

    The sequential model burns fuel/n and sheds dry/n per stage
    (staged_delta_v_kms -- the exact plan the physics runs), so the seed
    craft (4 uniform NTP stages) publishes 4 rows: equal structure and
    capacity shares, the cluster and the flat hours book on the BOTTOM
    ignition stage, the live pool NOT split per stage (None in the rows,
    the pool in the totals), every undecomposed mass flagged."""
    sim = _uniform_sim()
    ship = sim.ships["P-1"]
    card = ship.to_view(0, sim)["blueprint"]
    n = max(1, ship.stages)
    assert n == 4  # the seed genome's reference stack
    rows = card["stages"]
    assert len(rows) == n
    # The burn model's equal shares, straight from the craft's books.
    for j, st in enumerate(rows):
        assert st["index"] == j
        assert st["propellant_cap_kg"] == pytest.approx(
            ship.fuel_cap_kg / n, abs=0.2
        )
        assert st["structure_kg"] == pytest.approx(
            ship.dry_kg / n, abs=0.2
        )
        assert st["tank_shell_kg"] is None  # honestly unknown, not invented
        assert st["state"] == "attached"
        assert st["attribution"], "every uniform row must SAY it is undecomposed"
        if j == 0:
            # the ignition configuration: the cluster, its book, its spec
            cluster = max(1, ship.engines) * ENGINES[ship.engine_name].engine_mass_kg
            assert st["engines_n"] == max(1, ship.engines)
            assert st["cluster_mass_kg"] == pytest.approx(cluster, abs=0.1)
            assert st["engine_ue_kms"] == pytest.approx(
                ship.engine.ue_kms, abs=0.01
            )
            assert st["engine_thrust_n"] == pytest.approx(
                ship.thrust_n, rel=0.01
            )
            assert st["module_hours_total"] == pytest.approx(
                sum(ship.module_s) / 3600.0, abs=0.02
            )
            # the pool is one book: rows carry None, the totals carry it
            assert st["propellant_kg"] is None
        else:
            assert st["engines_n"] == 0
            assert st["cluster_mass_kg"] == 0.0
    # the roles: boosters below, the bus (the kept structure) on top
    assert rows[-1]["role"] == "bus"
    assert all(r["role"] == "booster" for r in rows[:-1])
    # the STACK closes to the craft: N equal structure shares == dry
    assert sum(r["structure_kg"] for r in rows) == pytest.approx(
        ship.dry_kg, abs=1.0
    )
    # the capacity plan closes to the tank
    assert sum(r["propellant_cap_kg"] for r in rows) == pytest.approx(
        ship.fuel_cap_kg, abs=1.0
    )
    # modules_mounted is the one real cluster (the bottom row's)
    assert card["totals"]["modules_mounted"] == max(1, ship.engines)
    assert card["totals"]["decomposed"] is False


def test_uniform_single_stage_card_keeps_the_historical_shape() -> None:
    """A one-stage uniform craft (n=1) still reads as the historical single
    bus row with the cluster attributed and the honest attribution line."""
    from vnp_sim.universe.genome import Genome

    sim = _uniform_sim()
    sim.spawn_ship(
        "P-2", "sol", "sol-p1", is_bot=False,
        genome=Genome(engine_name=NTP, stages=1, dry_kg=120_000.0),
    )
    ship = sim.ships["P-2"]
    assert ship.stages == 1
    card = ship.to_view(0, sim)["blueprint"]
    rows = card["stages"]
    assert len(rows) == 1
    assert rows[0]["role"] == "bus"
    assert rows[0]["engines_n"] == max(1, ship.engines)
    assert "не разложена" in rows[0]["attribution"]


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
        # B-1 (canon 21.4, 2026-12-49): the deliberate legacy declaration --
        # a kinds-less designed proposal refuses design_requires_substance now
        "stage_tank_kinds": ["storable", "storable", "storable"],
    }
    child = _build_desired_or_designed(sim, parent, design)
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


def _build_desired_or_designed(sim, parent, design):
    """The honest public build path (the retry is the mutation channel)."""
    parent.state = "ORBITING"
    for _ in range(400):
        parent.hold_kg = 2_000_000.0
        parent.set_tanks(parent.fuel_cap_kg)
        if sim.build_child(parent.id, design=dict(design)):
            return max(sim.ships.values(), key=lambda s: s.gen)
    raise AssertionError(f"design never built: {parent.last_result}")


def test_designed_stack_publishes_the_full_engineering_record() -> None:
    """N36: every designed stage row mirrors its StageStructure books
    verbatim -- the dry mass, the live per-tank stocks with their
    substances (the B-3 LOX pair when the slot exists), the hours book
    (sum/max), the failed-module count and the catalog spec."""
    sim = _uniform_sim()
    parent = sim.ships["P-1"]
    design = {
        "engine": NTP,
        "stages": 3,
        "engines": 2,
        "dry_kg": 200000.0,
        "stage_engines": [NTP, NTP, ION],
        "stage_fuel_frac": [0.6, 0.25, 0.15],
        # B-1 (canon 21.4): the deliberate legacy declaration (see above)
        "stage_tank_kinds": ["storable", "storable", "storable"],
    }
    child = _build_desired_or_designed(sim, parent, design)
    card = child.to_view(sim.tick, sim)["blueprint"]
    for st, struct in zip(card["stages"], child.stage_structs, strict=True):
        assert st["dry_kg"] == pytest.approx(struct.dry_kg, abs=0.2)
        assert st["propellant_kind"] == struct.propellant_kind
        assert st["propellant_kg"] == pytest.approx(
            struct.propellant_kg, abs=0.2
        )
        # the second slot is published exactly when the design books it
        if struct.propellant_cap_2_kg > 0.0:
            assert st["propellant_kind_2"] == struct.propellant_kind_2
            assert st["propellant_cap_2_kg"] == pytest.approx(
                struct.propellant_cap_2_kg, abs=0.2
            )
            assert st["propellant_2_kg"] == pytest.approx(
                struct.propellant_2_kg, abs=0.2
            )
        else:
            assert st["propellant_kind_2"] is None
            assert st["propellant_cap_2_kg"] is None
            assert st["propellant_2_kg"] is None
        hours = sum(struct.module_s) if struct.module_s else 0.0
        assert st["module_hours_total"] == pytest.approx(
            hours / 3600.0, abs=0.02
        )
        assert st["modules_failed"] == len(struct.modules_announced)
        spec = ENGINES[struct.family]
        assert st["engine_ue_kms"] == pytest.approx(spec.ue_kms, abs=0.01)
        assert st["engine_thrust_n"] == pytest.approx(
            float(spec.thrust_n), rel=0.01
        )


def test_totals_carry_the_verdict_numbers() -> None:
    """N36: the totals' Δv budget/remaining are the kernel's own ticket
    functions on the craft's own books; the TWR at the current world is
    the liftoff cluster's thrust over the current attached mass."""
    sim = _uniform_sim()
    ship = sim.ships["P-1"]
    ship.state = "LANDED"
    card = ship.to_view(0, sim)["blueprint"]
    totals = card["totals"]
    assert totals["fuel_kg"] == pytest.approx(ship.fuel_kg, abs=0.2)
    # the design budget: full tanks, no cargo, the equal-share walk
    assert totals["dv_budget_kms"] == pytest.approx(
        staged_delta_v_kms(
            ship.dry_kg, ship.fuel_cap_kg,
            ship.attached_stages, ship.ue_ms / 1000.0,
        ), abs=0.01
    )
    # the capability NOW: current tanks with the cargo as dead weight
    assert totals["dv_remaining_kms"] == pytest.approx(
        staged_delta_v_kms(
            ship.dry_kg + ship.hold_kg, ship.fuel_kg,
            ship.attached_stages, ship.ue_ms / 1000.0,
        ), abs=0.01
    )
    # the liftoff TWR at sol-p1: the cluster against the loaded craft
    planet = sim.planet(ship.planet_id)
    g = surface_gravity_ms2(planet)
    mass = ship.dry_kg + ship.fuel_kg + max(0.0, ship.hold_kg)
    assert totals["twr_surface"] == pytest.approx(
        ship.thrust_n / (mass * g), abs=0.005
    )
    # off-world the TWR is honestly None
    ship.state = "TRANSIT"
    ship.planet_id = ""
    card2 = ship.to_view(0, sim)["blueprint"]
    assert card2["totals"]["twr_surface"] is None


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
        # B-1 (canon 21.4): the deliberate legacy declaration (see above)
        "stage_tank_kinds": ["storable", "storable"],
    }
    child = _build_desired_or_designed(sim, parent, design)
    assert sim.detach_stage(child.id)
    card = child.to_view(sim.tick, sim)["blueprint"]
    # the demounted stage is CARRIED mass -- still aboard, listed on the
    # card with its honest state (the stack LENGTH does not shrink: the
    # mass is passive, not gone)
    assert card["stages"][0]["state"] == "carried"
    assert card["stages"][1]["state"] == "attached"
    assert card["totals"]["stages_attached"] == child.stages
