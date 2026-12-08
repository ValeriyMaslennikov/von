"""Spec 17.4 inheritance tests: the mutation machinery pinned.

docs/spec_ru.md 17.4 requires tests for:
- exact genome transfer without mutations (spawn path);
- correct application of mutations (bounds of every mutable field);
- no random change of immutable components (the parent genome and its
  traits dict are never aliased into a child);
- preservation of each descendant's lineage (covered by test_lineage.py);
- correct knowledge-base transfer (VKL -- Phase 5 of PLAN.md, N/A yet).

Every draw below goes through the registry streams (I-3): DeterministicRng
over generator(stream_seed(...)), exactly the way build_child draws.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import (
    CLUSTER_MAX,
    DRY_MAX,
    DRY_MIN,
    FUEL_FRAC_MAX,
    FUEL_FRAC_MIN,
    HOLD_FRAC_MAX,
    HOLD_FRAC_MIN,
    ROVER_MAX,
    ROVER_MIN,
    STAGES_MAX,
    STAGES_MIN,
    Genome,
)
from vnp_sim.universe.propulsion import DEFAULT_ENGINE, ENGINES, engine
from vnp_sim.universe.sim import SimState


def _rng(seed: str, attempt: int = 0) -> DeterministicRng:
    return DeterministicRng(
        generator(stream_seed(20261208, f"{seed}:{attempt}"))
    )


def _sim() -> SimState:
    sim = SimState.create(seed=20261208)
    return sim


# ---- exact transfer without mutations (17.4 #1) --------------------------
def test_spawn_ship_transfers_genome_exactly() -> None:
    sim = _sim()
    g = Genome(
        engine_name=DEFAULT_ENGINE,
        stages=3,
        dry_kg=180_000.0,
        rover_count=3,
        fuel_frac=1.2,
        hold_frac=0.8,
        engines=2,
        traits={"boldness": 0.7, "drive": 0.3, "patience": 0.9, "curiosity": 0.1},
    )
    ship = sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False, genome=g)
    assert ship.genome == g, "spawn must not silently mutate the blueprint"
    # the derived design follows the genome, not a constant
    assert ship.engine_name == g.engine_name
    assert ship.stages == g.stages
    assert ship.dry_kg == g.dry_kg
    assert ship.rover_slots == g.rover_count
    assert ship.fuel_cap_kg == pytest.approx(g.fuel_cap_kg)
    assert ship.hold_cap_kg == pytest.approx(g.hold_cap_kg)
    assert ship.engines == g.engines


def test_spawned_child_is_never_the_parent_object() -> None:
    sim = _sim()
    g = Genome.seed_genome()
    ship = sim.spawn_ship("X-2", "sol", "sol-p1", is_bot=False, genome=g)
    assert ship.genome is not g, "the ship must own its genome, not alias it"
    # mutating the ship's traits must not touch the passed-in genome
    ship.genome.traits["boldness"] = 0.123
    assert g.traits.get("boldness", 0.5) == 0.5


# ---- correct application of mutations (17.4 #2) --------------------------
N_DRAWS = 400


def _children(parent: Genome, tech: int) -> list[Genome]:
    return [parent.mutate(_rng("mut", i), tech) for i in range(N_DRAWS)]


def test_mutation_stays_inside_every_design_bound() -> None:
    parent = Genome.seed_genome()
    for child in _children(parent, tech=2):
        assert STAGES_MIN <= child.stages <= STAGES_MAX
        assert ROVER_MIN <= child.rover_count <= ROVER_MAX
        assert CLUSTER_MAX >= child.engines >= 1
        assert DRY_MIN <= child.dry_kg <= DRY_MAX
        assert FUEL_FRAC_MIN <= child.fuel_frac <= FUEL_FRAC_MAX
        assert HOLD_FRAC_MIN <= child.hold_frac <= HOLD_FRAC_MAX
        assert child.engine_name in ENGINES
        assert set(child.traits) == set(parent.traits), (
            "mutation must not invent or drop trait keys"
        )
        for v in child.traits.values():
            assert 0.0 <= v <= 1.0


def test_mutation_respects_the_technology_gate() -> None:
    parent = Genome.seed_genome()  # nuclear-pulse: tier 2
    tech2_tiers = {e.tier for e in ENGINES.values() if e.tier <= 2}
    for child in _children(parent, tech=2):
        assert engine(child.engine_name).tier in tech2_tiers, (
            "a tech-2 fleet cannot imagine a tier-3 drive"
        )
    # at tech 3 the fusion family is reachable
    kids = _children(parent, tech=3)
    assert any(engine(c.engine_name).tier == 3 for c in kids)


def test_mutation_actually_explores_the_design_space() -> None:
    # EVO-V1 (owner directive 2026-12-01): generation N+1 must differ from N.
    parent = Genome.seed_genome()
    kids = _children(parent, tech=2)
    assert any(k != parent for k in kids), "no-copy rule: children must drift"
    for field in ("stages", "dry_kg", "engines", "fuel_frac", "hold_frac"):
        assert any(getattr(k, field) != getattr(parent, field) for k in kids), (
            f"{field} never mutated in {N_DRAWS} draws"
        )
    assert any(k.traits != parent.traits for k in kids)


# ---- no random change of immutable components (17.4 #3) -------------------
def test_mutate_never_touches_the_parent_genome() -> None:
    parent = Genome.seed_genome()
    snapshot = dict(parent.traits)
    for i in range(N_DRAWS):
        parent.mutate(_rng("immut", i), tech=2)
    assert parent.traits == snapshot, "parent traits were aliased/mutated"
    assert parent == Genome.seed_genome(), "parent genome drifted"


def test_mutate_is_deterministic_per_seed() -> None:
    parent = Genome.seed_genome()
    a = parent.mutate(_rng("det"), tech=2)
    b = parent.mutate(_rng("det"), tech=2)
    assert a == b, "same seed must replay the same child (I-3)"


# ---- clamp_to_tech (the validator referee) --------------------------------
def test_clamp_to_tech_demotes_an_unearned_drive() -> None:
    tier3 = [e.name for e in ENGINES.values() if e.tier == 3]
    assert tier3, "the catalog must have a tier-3 family (fusion)"
    g = Genome(engine_name=tier3[0], stages=2, engines=2)
    clamped = g.clamp_to_tech(tech=2)
    assert engine(clamped.engine_name).tier <= 2
    assert clamped.engine_name != g.engine_name
    # everything else survives the demotion
    assert clamped.stages == g.stages
    assert clamped.engines == g.engines
    # and the earned tier passes through untouched
    assert g.clamp_to_tech(tech=3).engine_name == g.engine_name


def test_child_engine_via_apply_design_is_clamped_by_tech() -> None:
    sim = _sim()
    ship = sim.spawn_ship("X-3", "sol", "sol-p1", is_bot=False)
    tier3 = next(e.name for e in ENGINES.values() if e.tier == 3)
    child_genome = sim.apply_design(ship, {"engine": tier3})
    assert engine(child_genome.engine_name).tier <= 2, (
        "the I-1 firewall must clamp a tier-3 proposal at tech 2"
    )
