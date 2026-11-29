"""Gate-0/1 determinism tests (PLAN.md 7, Gate 1; invariant I-3)."""

import json

from vnp_sim import __version__
from vnp_sim.demo import run_demo
from vnp_sim.world.state import WorldState


def test_same_seed_identical_event_log(tmp_path) -> None:
    events_a, manifest_a, sha_a = run_demo(seed=42, ticks=200, runs_dir=tmp_path / "a")
    events_b, manifest_b, sha_b = run_demo(seed=42, ticks=200, runs_dir=tmp_path / "b")
    assert sha_a == sha_b
    assert events_a.read_bytes() == events_b.read_bytes()
    assert manifest_a.read_bytes() == manifest_b.read_bytes()


def test_different_seed_different_event_log(tmp_path) -> None:
    _, _, sha_a = run_demo(seed=42, ticks=50, runs_dir=tmp_path / "a")
    _, _, sha_b = run_demo(seed=43, ticks=50, runs_dir=tmp_path / "b")
    assert sha_a != sha_b


def test_event_log_shape(tmp_path) -> None:
    events, manifest_path, _ = run_demo(seed=7, ticks=10, runs_dir=tmp_path)
    # episode_started + 10 ticks + 4 arrival stub events + episode_finished
    lines = events.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert records[0]["kind"] == "episode_started"
    assert records[-1]["kind"] == "episode_finished"
    ticks = [r for r in records if r["kind"] == "tick"]
    assert [r["tick"] for r in ticks] == list(range(1, 11))
    arrivals = [r["kind"] for r in records if r["kind"].isupper()]
    assert arrivals == [
        "ARRIVAL_AT_SYSTEM",
        "ORBIT_INSERTION",
        "LANDING_SITE_SELECTED",
        "LANDING_COMPLETED",
    ]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["simulation_version"] == __version__
    assert manifest["random_seed"] == 7
    assert manifest["ticks"] == 10
    assert manifest["event_log"] == "events.jsonl"
    assert manifest["settings_fingerprint"]
    assert manifest["physics_version"] == WorldState.scenario_id
    assert manifest["agent_version"] == "none"
    assert manifest["lineage_db"] == "lineage.db"
    for key in ("episode_id", "experiment_id", "scenario_id"):
        assert manifest[key]


def test_drone_demo_agent_version(tmp_path) -> None:
    _, manifest_path, _ = run_demo(seed=42, ticks=20, drone=True, runs_dir=tmp_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["agent_version"] == "g0-scripted"
    assert manifest["initial_population"] == 1


def test_gate1_10k_tick_determinism(tmp_path) -> None:
    """Gate 1 evidence: a 10k-tick run with a drone is byte-identical per seed."""
    _, _, sha_a = run_demo(seed=42, ticks=10_000, drone=True, runs_dir=tmp_path / "a")
    _, _, sha_b = run_demo(seed=42, ticks=10_000, drone=True, runs_dir=tmp_path / "b")
    assert sha_a == sha_b
