"""Ground-truth firewall property tests (PLAN.md P1-T05, 4.10; spec 17.1, 23).

The firewall is a tested property, not a slogan: (1) mass is conserved for any
scripted run and any seed; (2) identical seeds give identical truth; (3) brain
decisions NEVER mutate world truth (agents propose, the world disposes).
"""

from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from vnp_sim.core.rng import RngRegistry
from vnp_sim.world.state import WorldState


def _run(world: WorldState, ticks: int) -> None:
    for _ in range(ticks):
        world.advance(world.tick + 1)


@hypothesis_settings(max_examples=15, deadline=None)
@given(
    seed=st.integers(min_value=0, max_value=100_000),
    ticks=st.sampled_from([50, 300, 1200]),
)
def test_scripted_runs_conserve_mass(seed: int, ticks: int) -> None:
    world = WorldState(RngRegistry(seed))
    world.spawn_unit()
    _run(world, ticks)
    assert abs(world.mass_balance_error) < 1e-6


@hypothesis_settings(max_examples=10, deadline=None)
@given(
    seed=st.integers(min_value=0, max_value=100_000),
    ticks=st.sampled_from([100, 700]),
)
def test_identical_seeds_identical_truth(seed: int, ticks: int) -> None:
    a = WorldState(RngRegistry(seed))
    a.spawn_unit()
    _run(a, ticks)
    b = WorldState(RngRegistry(seed))
    b.spawn_unit()
    _run(b, ticks)
    assert a.truth_fingerprint() == b.truth_fingerprint()
    assert abs(a.mass_now_kg - b.mass_now_kg) < 1e-6


def test_brain_decisions_never_mutate_truth() -> None:
    """Any number of decide() calls must leave world truth untouched (I-1)."""
    world = WorldState(RngRegistry(9))
    unit = world.spawn_unit()
    fingerprint = world.truth_fingerprint()
    for _ in range(50):
        snapshot = world.snapshot_for(unit)
        unit.brain.decide(snapshot)  # proposals only; no world writes
    assert world.truth_fingerprint() == fingerprint


def test_actions_cannot_create_mass() -> None:
    """Long mining/salvage/unload churn: conservation holds throughout."""
    world = WorldState(RngRegistry(77))
    world.spawn_unit()
    for _ in range(1500):
        world.advance(world.tick + 1)
        assert abs(world.mass_balance_error) < 1e-6
