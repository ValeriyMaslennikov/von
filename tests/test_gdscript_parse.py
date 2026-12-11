"""Godot client parse gate (owner incident 2026-12-11).

A cross-line implicit string concat inside a call argument list
(``"a"\n\t"b"`` with no operator) reached GitHub in main.gd:5210 and broke
the owner's Godot 4.7.2 startup with ``Parse Error: Expected closing ")"
after call arguments`` — the Python-side suite never compiles GDScript, so
the break sailed through 533 green tests. Two layers now:

1. static scan (runs everywhere, no Godot needed): a line that ends with a
   string literal must not be followed by a line that starts with one,
   unless the next line is a ``match`` case label (ends with ``:``);
2. Godot ``--check-only`` on every client .gd file when a binary is
   discoverable (VON_GODOT env, PATH, or the sandbox tools/ directory) —
   skipped, not failed, on machines without Godot.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GD_DIR = REPO / "client_godot"


def _gd_files() -> list[Path]:
    return sorted(
        p
        for p in GD_DIR.rglob("*.gd")
        if ".godot" not in p.parts
    )


def _find_godot() -> str | None:
    env = os.environ.get("VON_GODOT")
    if env and Path(env).is_file():
        return env
    for name in ("godot", "godot4"):
        exe = shutil.which(name)
        if exe:
            return exe
    sandbox_tools = REPO.parent / "tools"
    if sandbox_tools.is_dir():
        found = sorted(sandbox_tools.glob("Godot_v4*"))
        if found:
            return str(found[0])
    return None


def test_no_cross_line_implicit_string_concat() -> None:
    """GDScript rejects adjacent string literals on separate lines."""
    bad: list[str] = []
    for gd in _gd_files():
        prev = ""
        for lineno, raw in enumerate(
            gd.read_text(encoding="utf-8").split("\n"), start=1
        ):
            cur = raw.strip()
            if not cur:
                continue
            if (
                prev.endswith('"')
                and not prev.startswith("#")
                and cur.startswith('"')
                and not cur.endswith(":")
            ):
                bad.append(
                    f"{gd.relative_to(REPO)}:{lineno} continues "
                    f"{prev[:60]!r} with no operator"
                )
            prev = cur
    assert not bad, (
        "Cross-line implicit string concat breaks Godot parsing:\n"
        + "\n".join(bad)
    )


@pytest.mark.parametrize(
    "gd", _gd_files(), ids=lambda p: str(p.relative_to(GD_DIR))
)
def test_godot_check_only(gd: Path) -> None:
    """Every client script must compile under the owner's Godot 4.x."""
    exe = _find_godot()
    if exe is None:
        pytest.skip("Godot binary not found (VON_GODOT or PATH)")
        return  # pragma: no cover
    proc = subprocess.run(
        [exe, "--headless", "--path", str(GD_DIR), "--check-only", "--script", gd.name],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(GD_DIR),
    )
    assert proc.returncode == 0, (
        f"{gd.name} failed Godot --check-only:\n"
        f"{proc.stderr.strip() or proc.stdout.strip()}"
    )
