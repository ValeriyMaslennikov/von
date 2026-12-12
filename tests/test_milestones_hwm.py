"""Э1 (TZ-MULTISTAGE-TECH §5.2): historical high-water milestones.

Pinned here:
- the technology gate reads the MONOTONE registry (`milestones_high`), so
  the fleet's earned credit (stars/generations) survives the death or the
  departure of the carriers -- tech_level can no longer REGRESS;
- the living spread is published separately (population_now), so the
  historical-sounding names stop lying about which numbers they show;
- legacy saves (a pickle without the registry) keep the pre-Э1 semantics
  (the gate reads the living scan) and the registry bootstraps itself from
  that scan on the first arrival/birth touch;
- the registry survives a save/load round trip and stays monotone.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

from vnp_sim.universe.genome import fleet_milestones, tech_level
from vnp_sim.universe.sim import SimState

SEED = 20261212


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def _spread(sim: SimState, stars: int = 3, gens: int = 6) -> None:
    """Give the fleet its milestones the way the pre-Э1 gate saw them."""
    catalog = [s.id for s in sim.stars.values()]
    for i in range(stars - 1):
        sid = catalog[i + 1]
        sim.spawn_ship(f"X-m{i}", sid, f"{sid}-p1", is_bot=False)
    for s in sim.ships.values():
        s.gen = gens
    for s in sim.ships.values():
        sim.note_generation(s.gen)
    sim.note_generation(gens)


def test_gate_keeps_credit_after_fleet_death():
    """A fleet that reached 3 systems does NOT lose the tier when they die."""
    sim = _sim()
    _spread(sim, stars=3, gens=6)
    # The experiments ledger: give the fleet its proven record directly
    # (core state -- the harness is not testing Э2's fingerprint rules here).
    sim.tech_experiments = 8
    assert tech_level(sim) == 3
    hwm_stars, hwm_gens = fleet_milestones(sim)
    assert len(hwm_stars) >= 3 and hwm_gens >= 6
    # The carriers die / leave (everything that made the living spread).
    sim.ships.clear()
    # Old semantics would regress to tier 2 (no living carrier anywhere).
    # The registry is monotone: the tier STAYS.
    assert tech_level(sim) == 3
    assert fleet_milestones(sim) == (hwm_stars, hwm_gens)


def test_population_now_is_honest_about_the_living():
    sim = _sim()
    _spread(sim, stars=3, gens=6)
    assert sim.tech_progress()["milestones"]["stars_reached"] >= 3
    assert sim.tech_progress()["population_now"]["stars"] >= 3
    sim.ships.clear()
    tp = sim.tech_progress()
    assert tp["milestones"]["stars_reached"] >= 3  # history keeps it
    assert tp["population_now"]["stars"] == 0      # the living truth
    assert tp["population_now"]["generations"] == 1  # scan floor


def test_registry_is_monotone():
    sim = _sim()
    sim.note_generation(4)
    sim.note_generation(2)  # an older gen arriving later: never regresses
    assert sim.milestones_high["generations"] == 4
    sim.note_star_reached("alpha")
    sim.note_star_reached("alpha")  # duplicate arrival: idempotent
    assert sim.milestones_high["stars"] == {"alpha", "sol"}  # sol bootstrapped


def test_spawn_and_arrive_feed_the_registry():
    sim = SimState.create(seed=SEED)
    # A bare sim has an empty registry; the first spawn bootstraps it.
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    assert sim.milestones_high["stars"] == {"sol"}
    assert sim.milestones_high["generations"] == 1
    # A second-generation birth raises the registry.
    sim.spawn_ship("X-2", "sol", "sol-p2", is_bot=False, gen=5)
    assert sim.milestones_high["generations"] == 5
    # The physical arrival records the star forever.
    sim.note_star_reached("beta")
    assert "beta" in sim.milestones_high["stars"]


def test_legacy_pickle_keeps_pre_e1_semantics_then_bootstraps():
    sim = _sim()
    _spread(sim, stars=3, gens=6)
    sim.tech_experiments = 8
    assert tech_level(sim) == 3
    # Simulate a pre-Э1 save: no registry attribute at all.
    del sim.milestones_high
    assert not hasattr(sim, "milestones_high")
    # The gate falls back to the LIVING scan -- exactly the old numbers,
    # so the tier is still 3 while the carriers are alive.
    assert tech_level(sim) == 3
    stars_now, gens_now = fleet_milestones(sim)
    assert len(stars_now) >= 3 and gens_now >= 6
    # The first touch after a legacy load bootstraps the registry ONCE from
    # the same living scan, then it is monotone forever.
    sim.note_star_reached("far-star")
    assert "far-star" in sim.milestones_high["stars"]
    assert len(sim.milestones_high["stars"]) >= len(stars_now)
    # From here the fleet can lose every carrier without losing the tier.
    sim.ships.clear()
    assert tech_level(sim) == 3


def test_round_trip_preserves_and_stays_monotone():
    sim = _sim()
    _spread(sim, stars=3, gens=6)
    sim.tech_experiments = 8
    assert tech_level(sim) == 3
    before = (
        set(sim.milestones_high["stars"]),
        sim.milestones_high["generations"],
    )
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    assert (set(loaded.milestones_high["stars"]), loaded.milestones_high["generations"]) == before
    # The gate survives the round trip...
    assert tech_level(loaded) == 3
    # ...and the registry keeps growing monotonically afterwards.
    loaded.ships.clear()
    assert tech_level(loaded) == 3
    loaded.note_generation(30)
    assert loaded.milestones_high["generations"] == 30


def test_evolution_report_publishes_both_blocks():
    sim = _sim()
    _spread(sim, stars=3, gens=6)
    rep = sim.evolution_report()
    assert rep["milestones"]["stars_reached"] >= 3
    assert rep["population_now"]["stars"] >= 3
    # Legacy keys unchanged (additive slice): still the living scan.
    assert len(rep["stars_reached"]) >= 3
    assert rep["generations"] >= 6
