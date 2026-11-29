#!/usr/bin/env bash
# Local equivalent of .github/workflows/ci.yml (PLAN.md P0-T02). The GitHub
# remote is deferred by owner decision (2026-11-29) — run this before commits.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run ruff check .
uv run pytest
