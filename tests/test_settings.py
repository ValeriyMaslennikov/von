"""Settings module tests (PLAN.md P0-T03 DoD)."""

from pathlib import Path

from vnp_sim.config import Settings


def test_defaults_match_plan() -> None:
    s = Settings()
    assert s.EPISODE_SEED == 42
    assert s.SIM_SECONDS_PER_TICK == 60
    assert s.DAY_NIGHT_CYCLE_TICKS == 1440
    assert s.WORLD_SIZE == 256  # whole-sphere equirect grid (2026-12-04)
    assert s.DECIDE_EVERY_TICKS == 20
    assert s.REFLECTION_EVERY_TICKS == 200
    # N31-C (C2-11): SNAPSHOT_HZ deleted -- a dead knob consumed nowhere
    # (the gateway's cadence is the tps beat clock); nothing may re-add it
    # without a consumer.
    assert not hasattr(s, "SNAPSHOT_HZ")
    assert s.LLM_BASE_URL == "https://api.z.ai/api/paas/v4/"
    assert s.LLM_STRONG_MODEL == "glm-5.3"
    assert s.LLM_CHEAP_MODEL == "glm-5.3-flash"
    assert s.LLM_FALLBACK_MODEL == "glm-4.7-flash"
    assert s.LLM_MONTHLY_BUDGET_USD == 20.0
    assert s.EPISODE_COST_CAP_USD == 1.0
    assert s.LLM_HALLUCINATION_P == 0.0
    assert s.ZOO_MAX_CONCURRENT_INSTANCES == 3
    assert s.BATCH_EPISODE_PARALLELISM >= 1
    assert s.RUNS_DIR == Path("runs")


def test_env_override(monkeypatch) -> None:
    monkeypatch.setenv("EPISODE_SEED", "7")
    monkeypatch.setenv("DECIDE_EVERY_TICKS", "5")
    s = Settings()
    assert s.EPISODE_SEED == 7
    assert s.DECIDE_EVERY_TICKS == 5


def test_kwargs_override_env(monkeypatch) -> None:
    monkeypatch.setenv("EPISODE_SEED", "7")
    assert Settings(EPISODE_SEED=9).EPISODE_SEED == 9


def test_secret_never_leaks() -> None:
    s = Settings(LLM_API_KEY="sk-test-secret-value")
    assert "sk-test-secret-value" not in repr(s)
    assert "sk-test-secret-value" not in s.fingerprint()
    assert "sk-test-secret-value" not in s.model_dump_json(exclude={"LLM_API_KEY"})


def test_fingerprint_stable_and_seed_sensitive() -> None:
    assert Settings().fingerprint() == Settings().fingerprint()
    assert Settings(EPISODE_SEED=1).fingerprint() != Settings(EPISODE_SEED=2).fingerprint()


def test_fingerprint_ignores_output_location() -> None:
    # Two runs of the same experiment written to different dirs share a fingerprint.
    assert (
        Settings(RUNS_DIR=Path("runs-a")).fingerprint()
        == Settings(RUNS_DIR=Path("runs-b")).fingerprint()
    )
