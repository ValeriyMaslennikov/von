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


def test_depleted_own_cell_is_blacklisted_after_first_refusal() -> None:
    """Regression (evo_headless y=65890, barnard-p3, 2026-12-06).

    The 256-cell sensor cut (SENSOR_RADIUS=12 -> a 625-cell window) can hide
    the rover's OWN column in a dense field. A rover standing on a dead cell
    that survived in memory as "known" then mined it EVERY tick: the direct
    mine from memory proposed without setting brain.target, so the refusal
    feedback branch (`and self.target is not None`) never blacklisted it --
    320k cell_depleted refusals in one chunk. The world's verdict must reach
    the blacklist through ANY mine proposal.
    """
    from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE, SENSOR_RADIUS

    world = WorldState(RngRegistry(11))
    unit = world.spawn_unit()
    ux, uy = unit.x, unit.y
    assert world.deposit_fields, "generated world must have deposit fields"

    # A dense dead field around the rover: every in-window cell is reported
    # (dep_id >= 0) with honest abundance below the usable floor, so the
    # sensor list exceeds the 256 cut and drops the rover's own column --
    # exactly the traced barnard-p3 geometry.
    r = SENSOR_RADIUS
    dep_id = 0
    for x in range(ux - r, ux + r + 1):
        xw = x % world.width
        for y in range(max(0, uy - r), min(world.height, uy + r + 1)):
            world.deposit_ids[xw, y] = dep_id
            world.deposit_abundance[xw, y] = 0.0

    # Stale memory: the rover still "knows" its own (now dead) cell.
    unit.brain.known_deposits = {(ux, uy)}
    unit.brain.failed_targets = set()
    unit.brain.target = None
    unit.brain.proposal = None
    unit.brain.cool_polls = 0

    refusals = 0
    for _ in range(60):
        for ev in world.advance(world.tick + 1):
            if ev.get("reason") == "cell_depleted" and ev.get("unit_id") == unit.id:
                refusals += 1
    # The first proposal is refused once; the verdict must blacklist the cell
    # (old code re-proposed it every tick: ~60 refusals in this window).
    # GEO-6 (night 64): the geological verdict's SINGLE record is the belief
    # map's refuted cell (the map CREATES the entry on a first contact with
    # an unmeasured cell -- the dropped-verdict hole the merge closed);
    # the brain-local failed_targets keeps only navigation verdicts.
    assert 1 <= refusals <= 2
    _dead_belief = unit.brain.beliefs.cells.get((ux, uy))
    assert _dead_belief is not None and _dead_belief.refuted
    assert (ux, uy) not in unit.brain.known_deposits
    assert MIN_USABLE_ABUNDANCE > 0.0  # sanity: the floor is the honest cut

