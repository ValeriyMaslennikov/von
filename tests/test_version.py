"""Version discipline tests (PLAN.md P0-T06 DoD; spec 17.5)."""

import tomllib
from pathlib import Path

import vnp_sim


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with pyproject.open("rb") as fh:
        data = tomllib.load(fh)
    assert data["project"]["version"] == vnp_sim.__version__


def test_version_is_pre_mvp() -> None:
    # 0.0.x during Phases 0-7; 0.1.0 is reserved for Gate 5 (MVP done).
    # Update this test at Gate 5 together with docs/VERSIONING.md.
    major, minor, _patch = vnp_sim.__version__.split(".")
    assert major == "0"
    assert minor == "0"
