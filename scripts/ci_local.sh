#!/usr/bin/env bash
# Local equivalent of .github/workflows/ci.yml (PLAN.md P0-T02). The GitHub
# remote is deferred by owner decision (2026-11-29) — run this before commits.
# CLIENT-1 (TZ-SIM-DEEPENING §8): the headless runtime check of the real
# client runs whenever a Godot binary is discoverable (VON_GODOT, PATH,
# ../tools/); the runner skips gracefully on machines without one.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run ruff check .
uv run pytest
uv run python scripts/client_check.py
