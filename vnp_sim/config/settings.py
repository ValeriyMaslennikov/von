"""Settings — every experiment-controllable knob in one place (PLAN.md P0-T03).

Knobs of plan sections 3-4: seeds, budget caps, decision cadence, provider
endpoints and tiers, zoo paths, batch parallelism, world/time scale. Overrides
come from environment variables or a git-ignored `.env` file (field names are
the env names, e.g. `EPISODE_SEED=7`), or from constructor kwargs in code/tests.

Secrets hygiene (invariant I-9): `LLM_API_KEY` is a SecretStr — never printed,
never included in `fingerprint()`, never committed. The key must be a standard
pay-as-you-go key from the z.ai console; Coding Plan subscription keys cannot
drive the simulation (docs/survey_2026-11.md section 2.1).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_batch_parallelism() -> int:
    """PLAN.md section 3.1: batch parallelism default `min(cpu_cores - 1, 4)`."""
    cpus = os.cpu_count() or 4
    return max(1, min(cpus - 1, 4))


class Settings(BaseSettings):
    """Global simulation settings; spec/plan references in comments (I-11)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Seeds and identity (PLAN.md 4.2: all randomness derives from this) ---
    EPISODE_SEED: int = 42

    # --- Time scale (spec 2/14: 1 tick = 1 sim-minute; 1 sol = 1440 ticks) ---
    SIM_SECONDS_PER_TICK: int = 60
    DAY_NIGHT_CYCLE_TICKS: int = 1440

    # --- World (PLAN.md 4.3; MVP scope freeze, invariant I-7) ---
    WORLD_SIZE: int = 256  # whole-sphere equirect grid width (height = width/2)

    # --- Agent decision cadence (PLAN.md 4.2, primary cost-control lever) ---
    # NOTE (cleanup 2026-12-17): these two knobs are the P4 brain-layer design
    # surface (PLAN.md 5: the future LLM cadence config). They are NOT read by
    # the live sim today: the LIVE cadence constant is core/si.py
    # DECIDE_EVERY_TICKS = 60 (1 sim-hour polls, BOT_AGENT_BRIEF §2); the
    # same-name constants are NOT the same knob -- do not "sync" them blindly.
    DECIDE_EVERY_TICKS: int = 20
    REFLECTION_EVERY_TICKS: int = 200

    # --- Client transport ---
    # N31-C (C2-11): SNAPSHOT_HZ (2.0) was a DEAD knob -- consumed nowhere
    # (the gateway's snapshot cadence is the beat clock, tps); deleted
    # per the repo's dead-knob rule rather than left to mislead.

    # --- Cloud LLM tier (PLAN.md 3.2, 4.5) ---
    # Pins verified 2026-11-29 (docs/survey_2026-11.md section 2); re-verify
    # exact model IDs at P4 start — the GLM-5.4 API launch was pending then.
    LLM_API_KEY: SecretStr = SecretStr("")
    LLM_BASE_URL: str = "https://api.z.ai/api/paas/v4/"
    LLM_STRONG_MODEL: str = "glm-5.3"
    LLM_CHEAP_MODEL: str = "glm-5.3-flash"
    LLM_FALLBACK_MODEL: str = "glm-4.7-flash"  # free tier; verify ID at P4 start
    LLM_STRONG_REASONING_EFFORT: str = "low"  # glm-5.3 default "max" is costly
    LLM_MONTHLY_BUDGET_USD: float = 20.0  # hard cap, enforced in code (I-9)
    EPISODE_COST_CAP_USD: float = 1.0
    LLM_HALLUCINATION_P: float = 0.0  # P4-T05 experimental knob; 0 in normal runs

    # --- Local zoo tier (PLAN.md 3.1: <=3 concurrent instances on 16 GB) ---
    ZOO_MAX_CONCURRENT_INSTANCES: int = 3
    ZOO_WEIGHTS_DIR: Path = Path("zoo/weights")
    LOCAL_BRAIN_BASE_URL: str = "http://127.0.0.1:8081"

    # --- Batch runs (PLAN.md 3.1) ---
    BATCH_EPISODE_PARALLELISM: int = Field(default_factory=_default_batch_parallelism)

    # --- Runtime and logging ---
    RUNS_DIR: Path = Path("runs")
    LOG_LEVEL: str = "INFO"

    def fingerprint(self) -> str:
        """Stable sha256 of the corpus-relevant settings (goes into manifests).

        Secrets are excluded (invariant I-9). I/O-only knobs (RUNS_DIR,
        LOG_LEVEL) are excluded too: they do not affect the event corpus, and
        two runs of the same experiment written to different directories must
        share a fingerprint. Serialization is sorted-key JSON, so identical
        configuration always yields an identical fingerprint.
        """
        payload = json.dumps(
            self.model_dump(mode="json", exclude={"LLM_API_KEY", "RUNS_DIR", "LOG_LEVEL"}),
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
