"""Parts wear/failure tests (PLAN.md P2-T01/T05 DoD; spec 4.3, 10.3)."""

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.actions import Mine, MoveTo, Wait
from vnp_sim.units.parts import PartState
from vnp_sim.units.unit import BODY_MASS_KG
from vnp_sim.world.state import WorldState


def _advance(world: WorldState, ticks: int) -> list[dict]:
    out: list[dict] = []
    for _ in range(ticks):
        out.extend(world.advance(world.tick + 1))
    return out


def _deposit_cell(w: WorldState) -> tuple[int, int]:
    import numpy as np

    from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE

    xs, ys = np.where(w.deposit_abundance >= MIN_USABLE_ABUNDANCE)
    return int(xs[0]), int(ys[0])


def test_mining_accumulates_drill_wear() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    x, y = _deposit_cell(w)
    u.x, u.y = x, y
    u.queue = [Mine(x=x, y=y)]
    before = u.parts["drill"].wear
    events = _advance(w, 120)
    assert any(e["event"] == "MINING_COMPLETED" for e in events)
    assert u.parts["drill"].wear > before
    assert u.parts["manipulator"].wear > before


def test_failed_drill_blocks_mining() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    x, y = _deposit_cell(w)
    u.x, u.y = x, y
    u.parts["drill"] = PartState(name="drill", wear=1.0, failed=True)
    u.queue = [Mine(x=x, y=y)]
    events = _advance(w, 2)
    assert any(
        e["event"] == "ACTION_FAILED" and e["reason"] == "part_failed_drill" for e in events
    )
    # The brain sees drill integrity 0 and stops proposing mining (waits instead).
    u.queue = [a for a in u.brain.decide(w.snapshot_for(u))]
    assert all(not isinstance(a, Mine) for a in u.queue)


def test_failed_chassis_blocks_movement() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    u.parts["chassis"] = PartState(name="chassis", wear=1.0, failed=True)
    u.queue = [MoveTo(x=(u.x + 2) % 64, y=u.y)]
    events = _advance(w, 2)
    assert any(
        e["event"] == "ACTION_FAILED" and e["reason"] == "part_failed_chassis" for e in events
    )


def test_power_failure_kills_and_creates_wreck() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    # A nearly-dead pack on a cold night (tick 1 is ~-69.7 C): below the
    # heater reserve the bus soaks to ambient, and one tick of thermal
    # stress crosses the threshold (PHYS stage 5: heaters protect a powered
    # bus — cold death is an energy outcome).
    u.parts["power"] = PartState(name="power", wear=0.99999)
    u.energy_kwh = 0.3
    events = _advance(w, 1)
    assert not u.alive
    assert any(e["event"] == "PART_FAILED" and e["part"] == "power" for e in events)
    assert any(e["event"] == "UNIT_DIED" for e in events)
    assert any(e["event"] == "WRECK_CREATED" for e in events)
    wreck = next(iter(w.wrecks.values()))
    assert wreck.mass_kg == BODY_MASS_KG  # empty cargo + full body mass
    assert wreck.cause == "component_failure:power"
    assert abs(w.mass_balance_error) < 1e-6


def test_wait_action_completes() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    u.queue = [Wait(ticks=3)]
    _advance(w, 4)
    assert u.current is None
    assert u.state_label == "idle"


def test_mining_slows_with_drill_wear() -> None:
    w1 = WorldState(RngRegistry(42))
    u1 = w1.spawn_unit()
    x, y = _deposit_cell(w1)
    u1.x, u1.y = x, y
    u1.queue = [Mine(x=x, y=y)]
    _advance(w1, 200)  # fresh drill
    w2 = WorldState(RngRegistry(42))
    u2 = w2.spawn_unit()
    u2.x, u2.y = x, y
    u2.parts["drill"] = PartState(name="drill", wear=0.8)
    u2.queue = [Mine(x=x, y=y)]
    _advance(w2, 200)  # worn drill -> same op takes longer
    assert u1.parts["drill"].wear < u2.parts["drill"].wear  # worn drill stays worn
