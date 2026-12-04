"""SQLite lineage store (PLAN.md section 4.8; P5-T06 schema seed).

"Written to from day one (P2 onwards: unit table)" per the plan. The recorder is
an EventBus subscriber: it turns corpus events into durable rows next to the
event log. Deterministic note: the DB is DERIVED state — corpus determinism is
defined on the JSONL event log (invariant I-3); the DB is rebuilt from events.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from vnp_sim.core.events import SimEvent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS units (
    episode_id   TEXT NOT NULL,
    id          TEXT NOT NULL,
    born_tick   INTEGER NOT NULL,
    died_tick   INTEGER,
    death_cause TEXT,
    mined_total_kg  REAL NOT NULL DEFAULT 0,
    salvaged_total_kg REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (episode_id, id)
);
CREATE TABLE IF NOT EXISTS wrecks (
    episode_id TEXT NOT NULL,
    id         INTEGER NOT NULL,
    unit_id    TEXT NOT NULL,
    tick       INTEGER NOT NULL,
    x          INTEGER NOT NULL,
    y          INTEGER NOT NULL,
    mass_kg    REAL NOT NULL,
    cause      TEXT,
    PRIMARY KEY (episode_id, id)
);
"""


class LineageRecorder:
    """Event-bus subscriber persisting lineage rows to SQLite."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def __call__(self, event: SimEvent) -> None:
        kind = event.kind
        if kind == "UNIT_SPAWNED":
            self._conn.execute(
                "INSERT OR REPLACE INTO units (episode_id, id, born_tick, mined_total_kg,"
                " salvaged_total_kg) VALUES (?, ?, ?, 0, 0)",
                (event.episode_id, event.data["unit_id"], event.tick),
            )
        elif kind == "UNIT_DIED":
            self._conn.execute(
                "UPDATE units SET died_tick = ?, death_cause = ?, mined_total_kg = ?,"
                " salvaged_total_kg = ? WHERE episode_id = ? AND id = ?",
                (
                    event.tick,
                    event.data.get("cause"),
                    float(event.data.get("mined_total_kg", 0.0)),
                    float(event.data.get("salvaged_total_kg", 0.0)),
                    event.episode_id,
                    event.data["unit_id"],
                ),
            )
        elif kind == "WRECK_CREATED":
            self._conn.execute(
                "INSERT OR REPLACE INTO wrecks (episode_id, id, unit_id, tick, x, y, mass_kg,"
                " cause) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event.episode_id,
                    event.data["wreck_id"],
                    event.data["unit_id"],
                    event.tick,
                    event.data["x"],
                    event.data["y"],
                    float(event.data["mass_kg"]),
                    event.data.get("cause"),
                ),
            )
        elif kind == "WRECK_CLEARED":
            self._conn.execute(
                "UPDATE wrecks SET mass_kg = 0 WHERE episode_id = ? AND id = ?",
                (event.episode_id, event.data["wreck_id"]),
            )
        else:
            return
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> LineageRecorder:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
