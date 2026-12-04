"""Lineage DB tests (PLAN.md 4.8, P5-T06 seed; spec 17.5)."""

import sqlite3

from vnp_sim.config import Settings
from vnp_sim.core.clock import SimClock
from vnp_sim.core.engine import SimEngine
from vnp_sim.core.events import EventBus
from vnp_sim.core.rng import RngRegistry
from vnp_sim.lineage.db import LineageRecorder
from vnp_sim.world.state import WorldState


def _episode(db_path, seed: int, kill_at_dusk: bool):
    settings = Settings(EPISODE_SEED=seed)
    world = WorldState(RngRegistry(seed))
    world.spawn_unit()
    bus = EventBus()
    engine = SimEngine(
        settings=settings, world=world, bus=bus, clock=SimClock(), episode_id="test-ep"
    )
    with LineageRecorder(db_path) as lineage:
        bus.subscribe(lineage)
        if kill_at_dusk:
            # Run into the night (no solar charge), then starve: death is the
            # only outcome (spec 10.3) — at dawn the unit would recharge.
            engine.run(860)
            world.units["u-001"].energy_kwh = 0.0
            engine.run(3)
        else:
            engine.run(3)


def test_lineage_records_spawn_and_death(tmp_path) -> None:
    db = tmp_path / "lineage.db"
    _episode(db, seed=1, kill_at_dusk=True)
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT id, born_tick, died_tick, death_cause FROM units ORDER BY id"
    ).fetchall()
    assert rows == [("u-001", 1, 861, "energy_starvation")]
    wrecks = conn.execute("SELECT unit_id, mass_kg, cause FROM wrecks").fetchall()
    assert len(wrecks) == 1
    assert wrecks[0][0] == "u-001"
    assert wrecks[0][1] > 0  # body mass became a wreck
    conn.close()


def test_lineage_living_unit_has_null_death(tmp_path) -> None:
    db = tmp_path / "lineage.db"
    _episode(db, seed=2, kill_at_dusk=False)
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT died_tick, death_cause FROM units").fetchall()
    assert rows == [(None, None)]
    assert conn.execute("SELECT COUNT(*) FROM wrecks").fetchone()[0] == 0
    conn.close()
