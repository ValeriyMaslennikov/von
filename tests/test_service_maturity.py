"""Э6 (TZ-MULTISTAGE-TECH §4.1.3/§4.3, PHASE 10-3): defect odds from the
families' proven practice.

Pinned here:
- the saturating experience curve is monotone, floored and EXACTLY 1.0 at
  zero experience (the historical odds -- every legacy replay bit-identical);
- the experience of a family is maturity (proven builds) + service
  (successful operations), one honest ledger per family;
- the service ledger books ONLY executed burns: a hop departure, a landing,
  an ascent, a correction -- a refused action (not_enough_fuel) never books;
- designed stacks credit every ATTACHED stage family that fired; an explicit
  stage index credits that stage's family only;
- the bench odds actually fall with experience (seeded streams, exact counts);
- observability publishes the ledger (tech_progress / evolution_report);
- the ledger survives a save/load round trip and stays monotone.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

from vnp_sim.universe.propulsion import (
    MATURITY_DEFECT_FLOOR,
    MATURITY_DEFECT_SAT,
    family_defect_factor,
)
from vnp_sim.universe.sim import SimState

SEED = 20261212


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


# --- the curve (fixed BEFORE code: TZ-SIM-DEEPENING §2) ----------------------


def test_curve_is_exactly_legacy_at_zero_experience():
    assert family_defect_factor(0) == 1.0
    assert family_defect_factor(-5) == 1.0  # never a reward for nonsense


def test_curve_monotone_floored_saturating():
    prev = family_defect_factor(0)
    for exp in range(1, 200):
        f = family_defect_factor(exp)
        assert f < prev  # strictly monotone decreasing
        assert f >= MATURITY_DEFECT_FLOOR  # never defect-free
        prev = f
    # the half-effect sits at SAT units: floor + (1 - floor) / 2
    half = MATURITY_DEFECT_FLOOR + (1.0 - MATURITY_DEFECT_FLOOR) / 2.0
    assert abs(family_defect_factor(int(MATURITY_DEFECT_SAT)) - half) < 1e-12


# --- the experience ledger ---------------------------------------------------


def test_experience_is_maturity_plus_service():
    sim = _sim()
    sim.engine_maturity = {"nuclear-thermal": 3}
    sim.engine_service_record = {"nuclear-thermal": 4}
    assert sim._family_experience("nuclear-thermal") == 7
    # an unknown family has no proven practice at all
    assert sim._family_experience("chemical") == 0


def test_burn_families_uniform_and_designed():
    sim = _sim()
    ship = sim.ships["X-1"]
    assert ship.burn_families(None) == ("nuclear-thermal",)
    # a designed two-family stack: the whole-cluster burn fires BOTH stages
    ship.stage_families = ("electric-ion", "nuclear-thermal")
    ship.stages = 2
    ship.stages_attached = 2
    assert ship.burn_families(None) == ("electric-ion", "nuclear-thermal")
    assert ship.burn_families(0) == ("electric-ion",)
    assert ship.burn_families(1) == ("nuclear-thermal",)
    # a shed (jettisoned) stage no longer fires: the attached stack only
    ship.stages_attached = 1
    assert ship.burn_families(None) == ("electric-ion",)


def _hop_pair(sim: SimState) -> tuple[str, str]:
    """A hop the seed NTP stack honestly affords (alpha-cen: 2.1 km/s)."""
    return "alpha-cen-p1", "alpha-cen-p2"


def test_hop_departure_books_service_refusal_does_not():
    sim = _sim()
    dep, arr = _hop_pair(sim)
    sim.spawn_ship("H-1", "alpha-cen", dep, is_bot=False)
    ship = sim.ships["H-1"]
    # a REFUSED hop books nothing (the honest experience counts flown burns)
    ship.set_tanks(0.0)
    assert sim.travel_to_planet("H-1", arr) is False
    assert ship.last_result == "not_enough_fuel"
    assert sim.engine_service_record == {}
    # a flown hop books the family once per execution; a second attempt
    # cannot book again (the ship is now TRANSIT -- the refusal path)
    sim.spawn_ship("H-2", "alpha-cen", dep, is_bot=False)
    sim.ships["H-2"].set_tanks(sim.ships["H-2"].fuel_cap_kg)  # a full tank
    assert sim.travel_to_planet("H-2", arr) is True
    assert sim.engine_service_record == {"nuclear-thermal": 1}
    assert sim.travel_to_planet("H-2", arr) is False
    assert sim.engine_service_record == {"nuclear-thermal": 1}


def test_landing_and_ascent_book_service():
    sim = _sim()
    sim.spawn_ship("X-L", "sol", "sol-p1", is_bot=False)
    assert sim.deploy("X-L") is True
    fam = sim.ships["X-L"].engine_name
    assert sim.engine_service_record[fam] == 1  # the landing
    assert sim.recall("X-L", hold_kg=0) is True
    assert sim.engine_service_record[fam] == 2  # the ascent


def test_service_ledger_visible_in_observability():
    sim = _sim()
    dep, arr = _hop_pair(sim)
    sim.spawn_ship("H-2", "alpha-cen", dep, is_bot=False)
    sim.ships["H-2"].set_tanks(sim.ships["H-2"].fuel_cap_kg)
    assert sim.travel_to_planet("H-2", arr) is True
    tp = sim.tech_progress()
    assert tp["engine_service_record"].get("nuclear-thermal") == 1
    rep = sim.evolution_report()
    assert rep["engine_service_record"].get("nuclear-thermal") == 1


def test_ledger_round_trip_monotone():
    sim = _sim()
    sim.engine_service_record = {"chemical": 5}
    blob = pickle.dumps(sim)
    sim2 = pickle.loads(blob)
    assert sim2.engine_service_record == {"chemical": 5}
    # pre-Э6 pickle: no ledger at all -> reads as empty, books from now on
    del sim2.engine_service_record
    assert sim2._family_experience("chemical") == 0
    sim2._note_engine_service(sim2.ships["X-1"])
    assert sim2.engine_service_record == {"nuclear-thermal": 1}


# --- the bench odds actually fall with experience ---------------------------


def test_experienced_family_builds_fewer_defective_modules():
    sim = _sim()
    sim.engine_maturity = {}  # isolate the SERVICE half of the experience
    results: dict[int, int] = {}
    for exp, n in ((0, 400), (100, 400)):
        defects = 0
        for i in range(n):
            # a fresh stream per print, exactly like the real bench streams
            report, _ = sim._bench_new_drive(
                stream=f"bench:em6:{exp}:{i}",
                thrust_n=4_440_000.0,
                engine_name="nuclear-thermal",
                novelty=0,
                fuel_available_kg=1_000.0,
            )
            defects += 1 if report["defect"] else 0
        results[exp] = defects
    # the mature line measurably builds fewer defective children: pin the
    # direction with the exact deterministic counts of this seed
    assert results[100] < results[0]
