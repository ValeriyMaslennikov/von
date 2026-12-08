"""Viewer hop telemetry (owner 2026-12-08: rovers must DRIVE on the 3D
section, not teleport cell-to-cell).

The snapshot carries the sim's own path state as move_from/move_to/
move_progress/move_delay_total (server truth; the bot state already sees
the same fields, so this is no firewall change). The client interpolates
between snapshot ticks — these tests pin the SERVER side of that contract.
"""

import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.actions import MoveTo
from vnp_sim.world.state import WorldState


def _world(seed: int = 42) -> WorldState:
    return WorldState(RngRegistry(seed))


def _reachable_neighbour(w: WorldState, x: int, y: int) -> tuple[int, int]:
    """A passable cell adjacent to (x, y): a 1-hop path the rover can walk."""
    for dx in (-1, 1):
        nx = (x + dx) % w.width
        if int(w.terrain[nx, y]) != 3:  # 3 = cliff (unreachable flood)
            return (nx, y)
    for dy in (-1, 1):
        ny = y + dy
        if 0 <= ny < w.height and int(w.terrain[x, ny]) != 3:
            return (x, ny)
    pytest.skip("golden world has no passable neighbour cell")


def _snap_unit(w: WorldState, uid: str):
    snap = w.full_snapshot()
    for u in snap.units:
        if u.id == uid:
            return u
    raise AssertionError(f"{uid} missing from snapshot")


def test_idle_unit_reports_no_hop() -> None:
    w = _world(42)
    w.spawn_unit()
    u = _snap_unit(w, "u-001")
    assert u.move_from is None
    assert u.move_to is None
    assert u.move_progress == 1.0
    assert u.move_delay_total == 0


def test_moving_unit_reports_hop_progress() -> None:
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    tx, ty = _reachable_neighbour(w, unit.x, unit.y)
    unit.queue = [MoveTo(x=tx, y=ty)]
    # First tick: the move starts (path set, hop delay scheduled).
    w.advance(w.tick + 1)
    assert unit.state_label == "moving"
    assert unit.path is not None and unit.path_pos >= 1

    v = _snap_unit(w, unit.id)
    assert v.move_from == (unit.path[0][0], unit.path[0][1])
    assert v.move_to == (unit.path[1][0], unit.path[1][1])
    assert v.move_delay_total >= 1
    assert v.move_delay_total >= unit.move_delay_left
    # Progress and the underlying counters agree exactly (server truth).
    expected = 1.0 - unit.move_delay_left / max(1, unit.move_delay_total)
    assert v.move_progress == pytest.approx(expected, abs=1e-6)
    assert 0.0 <= v.move_progress < 1.0


def test_hop_progress_advances_monotonic() -> None:
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    tx, ty = _reachable_neighbour(w, unit.x, unit.y)
    unit.queue = [MoveTo(x=tx, y=ty)]
    w.advance(w.tick + 1)
    p0 = _snap_unit(w, unit.id).move_progress
    w.advance(w.tick + 1)
    p1 = _snap_unit(w, unit.id).move_progress
    assert p1 > p0


def test_arrived_unit_reports_no_hop() -> None:
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    tx, ty = _reachable_neighbour(w, unit.x, unit.y)
    unit.queue = [MoveTo(x=tx, y=ty)]
    w.advance(w.tick + 1)
    for _ in range(5000):
        if unit.state_label not in ("moving", "returning"):
            break
        w.advance(w.tick + 1)
    assert unit.state_label != "moving"
    v = _snap_unit(w, unit.id)
    assert v.move_from is None
    assert v.move_to is None
    assert v.move_progress == 1.0


def test_snapshot_telemetry_is_deterministic() -> None:
    """Two equal seeds must emit identical hop telemetry (I-3/I-5)."""
    a, b = _world(42), _world(42)
    for w in (a, b):
        w.spawn_unit()
        unit = w.units["u-001"]
        unit.queue = [MoveTo(x=unit.x + 1, y=unit.y)]
        w.advance(w.tick + 1)
    va, vb = _snap_unit(a, "u-001"), _snap_unit(b, "u-001")
    assert (va.move_from, va.move_to, va.move_progress, va.move_delay_total) == (
        vb.move_from, vb.move_to, vb.move_progress, vb.move_delay_total,
    )


def test_old_pickle_without_total_still_snaps() -> None:
    """Save/load round-trip: pre-telemetry pickles (no move_delay_total)
    must load and fall back to snap placement (progress 1.0), not crash."""
    w = _world(42)
    w.spawn_unit()
    data = w.units["u-001"].to_dict()
    data.pop("move_delay_total", None)
    from vnp_sim.units.unit import Unit

    unit = Unit.from_dict(data, type(w.units["u-001"].brain))
    assert unit.move_delay_total == 0
