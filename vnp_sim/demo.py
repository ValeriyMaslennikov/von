"""Gate-0/1 demo: tick a world headless and deterministically (PLAN.md Gates 0/1).

Usage:
    uv run python -m vnp_sim.demo --seed 42 --ticks 500
    uv run python -m vnp_sim.demo --seed 42 --ticks 500 --drone

Writes `runs/<episode_id>/events.jsonl` (the run corpus) and `manifest.json`
(spec 17.5 fields), then prints the event log's sha256 — two runs with the same
seed must produce the same hash (Gate 0/1 determinism evidence). `--drone`
spawns one scripted G0 unit at the landing site before the run (VIS-T03 demo).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

import structlog

from vnp_sim import __version__
from vnp_sim.config import Settings
from vnp_sim.core.clock import RealtimePacer, SimClock
from vnp_sim.core.engine import SimEngine
from vnp_sim.core.events import EventBus, JsonlEventSink
from vnp_sim.core.rng import RngRegistry
from vnp_sim.lineage.db import LineageRecorder
from vnp_sim.world.state import WorldState


def configure_logging(level: str = "INFO") -> None:
    """Operational logs: JSON lines on stderr (NOT part of the run corpus)."""
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper(), logging.INFO)
        ),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
    )


def build_world(settings: Settings) -> WorldState:
    """Deterministic world from the episode seed (P1-T01/T02/T04)."""
    return WorldState(
        RngRegistry(settings.EPISODE_SEED),
        width=settings.WORLD_SIZE,
        height=max(1, settings.WORLD_SIZE // 2),
    )


def run_demo(
    *,
    seed: int,
    ticks: int,
    runs_dir: str | Path,
    realtime_hz: float | None = None,
    drone: bool = False,
) -> tuple[Path, Path, str]:
    """Run the demo; returns (events_path, manifest_path, events_sha256)."""
    settings = Settings(EPISODE_SEED=seed)
    world = build_world(settings)
    if drone:
        world.spawn_unit()
    episode_id = f"ep-{settings.EPISODE_SEED:08d}-{world.scenario_id}"
    run_dir = Path(runs_dir) / episode_id
    run_dir.mkdir(parents=True, exist_ok=True)
    events_path = run_dir / "events.jsonl"
    manifest_path = run_dir / "manifest.json"

    clock = SimClock(RealtimePacer(realtime_hz)) if realtime_hz else SimClock()
    bus = EventBus()
    engine = SimEngine(
        settings=settings, world=world, bus=bus, clock=clock, episode_id=episode_id
    )
    lineage_path = run_dir / "lineage.db"
    with (
        JsonlEventSink(events_path) as sink,
        LineageRecorder(lineage_path) as lineage,
    ):
        bus.subscribe(sink)
        bus.subscribe(lineage)
        final_tick = engine.run(ticks)

    # spec 17.5: every run stores its full identification alongside the log.
    manifest = {
        "episode_id": episode_id,
        "experiment_id": "p0-gate-demo" if not drone else "vis-drone-demo",
        "simulation_version": __version__,
        "physics_version": world.scenario_id,
        "agent_version": "g0-scripted" if drone else "none",
        "model_identifier": "none",
        "random_seed": settings.EPISODE_SEED,
        "scenario_id": world.scenario_id,
        "initial_population": len(world.units),
        "ticks": final_tick,
        "settings_fingerprint": settings.fingerprint(),
        "event_log": events_path.name,
        "lineage_db": lineage_path.name,
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    sha256 = hashlib.sha256(events_path.read_bytes()).hexdigest()
    log = structlog.get_logger("vnp_sim.demo")
    log.info(
        "demo_finished",
        episode_id=episode_id,
        ticks=final_tick,
        events=str(events_path),
        events_sha256=sha256,
    )
    return events_path, manifest_path, sha256


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m vnp_sim.demo",
        description="Headless deterministic demo run (Gate 0/1 evidence).",
    )
    parser.add_argument("--seed", type=int, default=42, help="episode seed (default 42)")
    parser.add_argument("--ticks", type=int, default=500, help="ticks to run (default 500)")
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"), help="output root")
    parser.add_argument("--drone", action="store_true", help="spawn one scripted G0 drone")
    parser.add_argument(
        "--realtime",
        type=float,
        default=None,
        metavar="HZ",
        help="pace ticks to HZ against the wall clock (optional)",
    )
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)

    configure_logging(args.log_level)
    events_path, manifest_path, sha256 = run_demo(
        seed=args.seed,
        ticks=args.ticks,
        runs_dir=args.runs_dir,
        realtime_hz=args.realtime,
        drone=args.drone,
    )
    print(f"episode      : {events_path.parent.name}")
    print(f"event log    : {events_path}")
    print(f"manifest     : {manifest_path}")
    print(f"events sha256: {sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
