"""Gate-0 determinism tests (PLAN.md 7, Gate 0; invariant I-3)."""

import json

from vnp_sim import __version__
from vnp_sim.demo import run_demo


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
    lines = events.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 12  # episode_started + 10 ticks + episode_finished
    records = [json.loads(line) for line in lines]
    assert records[0]["kind"] == "episode_started"
    assert records[-1]["kind"] == "episode_finished"
    assert [r["tick"] for r in records[1:-1]] == list(range(1, 11))

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["simulation_version"] == __version__
    assert manifest["random_seed"] == 7
    assert manifest["ticks"] == 10
    assert manifest["event_log"] == "events.jsonl"
    assert manifest["settings_fingerprint"]
    # spec 17.5 fields present already at Phase 0.
    for key in ("episode_id", "experiment_id", "physics_version", "scenario_id"):
        assert manifest[key]
