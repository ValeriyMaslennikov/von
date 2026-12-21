"""Э2 (TZ-MULTISTAGE-TECH §4.2): experiment novelty -- the anti-farming gate.

Pinned here:
- a successful build of a blueprint the industry has ALREADY proven is a
  PRODUCTION RUN: `engine_maturity` grows, `tech_experiments` does not --
  repeating one design dict can no longer farm the technology thresholds
  (TECH_EXP_T3=8 / T4=32 now mean "8/32 DIFFERENT proven configurations");
- a genuinely NEW configuration (any hardware field differs after the
  clamp) is one experiment; the ledger keys the blueprint (apply_design
  output), not the replication noise the mutation draws on top;
- refusals and design-less photocopies never count (unchanged, re-pinned);
- the SHIP_BUILT event carries the honest `experiment_novel` flag;
- the registry is core state: pickle round-trip preserves it; a pre-Э2
  sim without the attribute lazily initializes (first designed build
  counts as the experiment it physically was).
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

from vnp_sim.universe.genome import design_fingerprint, tech_level
from vnp_sim.universe.sim import SimState

SEED = 20261212


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def _orbiting(sim: SimState):
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    return ship


def _build(sim: SimState, ship, design: dict) -> bool:
    ship.hold_kg = 2_000_000.0
    ship.set_tanks(ship.fuel_cap_kg)
    return sim.build_child(ship.id, design=dict(design))


def _build_until(sim: SimState, ship, design: dict, n: int = 1) -> int:
    """Successful builds of a blueprint, retrying mutation-noise refusals.

    Refusals (design_invalid:*) redraw a fresh mutation each attempt and
    never touch the ledgers; the caller asserts on the SUCCESS count.
    """
    successes = 0
    for _ in range(300):
        if successes >= n:
            break
        if _build(sim, ship, design):
            successes += 1
    assert successes == n, f"only {successes}/{n} builds landed"
    return successes


def test_repeating_one_blueprint_is_a_production_run_not_experiments():
    """The farm scenario: 10 successful builds of the SAME design dict.

    tech_experiments must move EXACTLY once (the first proof); the maturity
    ledger counts every honest production run.
    """
    sim = _sim()
    ship = _orbiting(sim)
    design = {"stages": 4, "dry_kg": 260000.0, "engines": 2}
    _build_until(sim, ship, design, n=10)
    assert sim.tech_experiments == 1, (
        "a serial copy of a proven configuration is production, not research"
    )
    assert sum(sim.engine_maturity.values()) == 10, (
        "the industry really produced 10 stacks: maturity counts them all"
    )
    assert len(sim.proven_designs) == 1
    assert tech_level(sim) == 2  # 1 experiment: far short of TECH_EXP_T3=8


def test_a_new_configuration_is_one_experiment():
    sim = _sim()
    ship = _orbiting(sim)
    _build_until(sim, ship, {"stages": 4, "dry_kg": 260000.0, "engines": 2})
    assert sim.tech_experiments == 1
    # Any hardware change (post-clamp) is a NEW claim: 261 t, not 260 t.
    _build_until(sim, ship, {"stages": 4, "dry_kg": 261000.0, "engines": 2})
    assert sim.tech_experiments == 2
    # Traits are behaviour, not hardware: the SAME blueprint with different
    # traits is the same configuration (noise is not knowledge).
    _build_until(sim, ship, {
        "stages": 4, "dry_kg": 260000.0, "engines": 2, "boldness": 0.9,
    })
    assert sim.tech_experiments == 2, "a trait jitter is not a new machine"
    assert sum(sim.engine_maturity.values()) == 3


def test_fingerprint_is_canonical_and_covers_hardware():
    sim = _sim()
    ship = next(iter(sim.ships.values()))
    d1 = sim.apply_design(ship, {"stages": 4, "dry_kg": 260000.0})
    d2 = sim.apply_design(ship, {"stages": 4, "dry_kg": 260000.0})
    assert design_fingerprint(d1) == design_fingerprint(d2), (
        "the same design dict canonizes identically (reproducible farm check)"
    )
    d3 = sim.apply_design(ship, {"stages": 4, "dry_kg": 260000.0, "engines": 3})
    assert design_fingerprint(d1) != design_fingerprint(d3)
    d4 = sim.apply_design(ship, {"stages": 3, "dry_kg": 260000.0})
    assert design_fingerprint(d1) != design_fingerprint(d4)
    d5 = sim.apply_design(ship, {"stages": 4, "dry_kg": 260000.0, "curiosity": 1.0})
    assert design_fingerprint(d1) == design_fingerprint(d5)


def test_refusals_and_photocopies_never_count():
    sim = _sim()
    ship = _orbiting(sim)
    # A refused blueprint: no hardware, no experiment, no fingerprint.
    ship.set_tanks(10_000.0)  # drained parent -> the birth guarantee refuses
    ship.hold_kg = 2_000_000.0
    assert not sim.build_child(ship.id, design={"stages": 4, "dry_kg": 260000.0,
                                                "engines": 2})
    assert sim.tech_experiments == 0
    assert sim.proven_designs == set()
    # A design-less build prints hardware but proves no blueprint (a plain
    # genome-copy build may still refuse on mutation noise: retry).
    ship.set_tanks(ship.fuel_cap_kg)
    for _ in range(300):
        ship.hold_kg = 2_000_000.0
        ship.set_tanks(ship.fuel_cap_kg)
        if sim.build_child(ship.id, design=None):
            break
    else:
        raise AssertionError("no design-less build landed in 300 attempts")
    assert sim.tech_experiments == 0
    assert sim.proven_designs == set()
    assert sum(sim.engine_maturity.values()) == 0, (
        "a photocopy is not industry maturity either (unchanged from slice 2)"
    )


def test_ship_built_event_carries_the_novel_flag():
    sim = _sim()
    ship = _orbiting(sim)
    design = {"stages": 4, "dry_kg": 260000.0, "engines": 2}
    _build_until(sim, ship, design)  # novel: experiment
    _build_until(sim, ship, design)  # same blueprint: production run
    built = [e for e in sim.drain_events() if e["event"] == "SHIP_BUILT"]
    assert len(built) == 2
    assert [e["experiment"] for e in built] == [True, True]
    assert [e["experiment_novel"] for e in built] == [True, False]


def test_registry_survives_round_trip_and_legacy_lazy_init():
    sim = _sim()
    ship = _orbiting(sim)
    _build_until(sim, ship, {"stages": 4, "dry_kg": 260000.0, "engines": 2})
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    assert len(loaded.proven_designs) == 1
    ship2 = next(iter(loaded.ships.values()))
    ship2.state = "ORBITING"
    _build_until(loaded, ship2, {"stages": 4, "dry_kg": 260000.0, "engines": 2})
    assert loaded.tech_experiments == 1, "round trip keeps the anti-farm memory"
    # A pre-Э2 pickle has no attribute: lazy init, first design counts.
    del loaded.proven_designs
    ship3 = next(iter(loaded.ships.values()))
    ship3.state = "ORBITING"
    _build_until(loaded, ship3, {"stages": 4, "dry_kg": 262000.0, "engines": 2})
    assert loaded.tech_experiments == 2, (
        "the first build after a legacy load counts as the experiment it was"
    )
