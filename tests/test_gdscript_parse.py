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
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GD_DIR = REPO / "client_godot"

# CLIENT-1 (TZ-SIM-DEEPENING §8): the Godot 3 -> 4 API drift checklist. A
# runtime error of this class (the set_tooltip precedent: the parse check
# was green, the OWNER's editor showed a dead script) must never reach
# GitHub again. Every entry: (banned pattern, the Godot 4 form, reason).
GODOT3_API_BANS: tuple[tuple[str, str, str], ...] = (
    (".set_tooltip(", "tooltip_text = ", "Control.set_tooltip removed in 4.x"),
    ("yield(", "await ", "GDScript yield() removed in 4.x"),
    (".instance()", ".instantiate()", "PackedScene.instance renamed in 4.x"),
    ("OS.get_ticks_msec(", "Time.get_ticks_msec(", "clock moved to Time in 4.x"),
    ("OS.get_ticks_usec(", "Time.get_ticks_usec(", "clock moved to Time in 4.x"),
    ("onready var ", "@onready var ", "4.x annotations need the @ prefix"),
    ("export var ", "@export var ", "4.x annotations need the @ prefix"),
    ('.connect("', ".connect(", 'string-based signal connect removed in 4.x'),
)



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
        # N33 (coverage gap found by the suite audit): the sandbox ships the
        # binary as tools/godot/godot (lowercase, one directory deeper) --
        # the historical Godot_v4* pattern never matched it and all 14
        # client gates silently skipped HERE while running on the owner's
        # layout. Both patterns now stand; VON_GODOT still wins outright.
        found = sorted(sandbox_tools.glob("Godot_v4*"))
        if not found:
            found = sorted(sandbox_tools.glob("godot/godot*")) or sorted(
                p for p in sandbox_tools.glob("godot/*") if p.is_file()
            )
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


def _gateway_live() -> bool:
    """A live sim on 8765 races the CLIENT-1 fixtures (the harness asserts
    exact fed values; the gateway pushes real snapshots between frames).
    The §53 step and the runtime tests require the gateway STOPPED -- the
    tests skip (never fail) when the owner's simulation is running."""
    import urllib.request

    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:8765/api/health", timeout=2
        ) as r:
            return r.status == 200
    except OSError:
        return False


@pytest.mark.parametrize(
    "gd", _gd_files(), ids=lambda p: str(p.relative_to(GD_DIR))
)
def test_godot_check_only(gd: Path) -> None:
    """Every client script must compile under the owner's Godot 4.x."""
    exe = _find_godot()
    if exe is None:
        pytest.skip("Godot binary not found (VON_GODOT or PATH)")
        return  # pragma: no cover
    if _gateway_live():
        pytest.skip("a live gateway is running on :8765 -- stop it first "
                    "(its real snapshots race the CLIENT-1 fixtures)")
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


def test_no_godot3_api_drift() -> None:
    """CLIENT-1 checklist: the Godot 3-era API surface is banned.

    The set_tooltip precedent: a runtime API error passes every parse
    check and only dies on the owner's machine (LESSONS §2).
    """
    bad: list[str] = []
    for gd in _gd_files():
        text = gd.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.split("\n"), start=1):
            for pattern, modern, reason in GODOT3_API_BANS:
                if pattern in line:
                    bad.append(
                        f"{gd.relative_to(GD_DIR)}:{lineno} uses "
                        f"{pattern!r} ({reason}; the 4.x form: {modern})"
                    )
    assert not bad, "Godot 3 API drift:\n" + "\n".join(bad)


def test_client_check_fixtures_are_complete() -> None:
    """The CLIENT-1 fixture file parses and carries every message block."""
    import json

    fx = GD_DIR / "client_check_fixtures.json"
    data = json.loads(fx.read_text(encoding="utf-8"))
    required = {
        "universe_info", "space_snapshot", "world_info", "region_info",
        "snapshot", "lineage_info", "sim_event", "ai_prompt",
        # N25: the blueprint-baked snapshot the summary-button step feeds
        # (a real gateway-shaped message, not a runtime injection).
        "space_snapshot_blueprint",
    }
    missing = required - set(data)
    assert not missing, f"fixture blocks missing: {sorted(missing)}"
    snap = data["space_snapshot"]
    assert snap.get("agents"), "agents blocks must ride space_snapshot"
    assert "ai_chat" in snap, "ai_chat blocks must ride space_snapshot"
    region = data["region_info"]
    assert int(region["n"]) == len(region["heights"]) > 0, (
        "the decimated section must stay n x n"
    )
    assert data["ai_prompt"].get("package"), "the 58.3.1 package must be full"


def test_client_check_runtime_green() -> None:
    """CLIENT-1: the real main.tscn flies on simulated messages, 0 errors.

    The full §8 acceptance made mechanical: runs scripts/client_check.py
    (11 in-scene pins + the SCRIPT ERROR/Parse Error scan). Skipped without
    a Godot binary; run with the simulation gateway STOPPED (a live one
    races the fixtures).
    """
    exe = _find_godot()
    if exe is None:
        pytest.skip("Godot binary not found (VON_GODOT or PATH)")
        return  # pragma: no cover
    if _gateway_live():
        pytest.skip("a live gateway is running on :8765 -- stop it first "
                    "(its real snapshots race the CLIENT-1 fixtures)")
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "client_check.py")],
        capture_output=True,
        text=True,
        timeout=480,
        cwd=str(REPO),
        env={**os.environ, "VON_GODOT": exe},
    )
    assert proc.returncode == 0, (
        "client_check.py FAILED (the headless runtime gate):\n"
        + (proc.stdout + proc.stderr)[-2000:]
    )
    # N24: the gate grew two blueprint-card steps (11 -> 13 in-scene pins).
    # N25-C: +3 chat full-response steps. N25-B: +6 more (the system-view
    # star hiding/restoration pin, the summary row buttons, the 3D stack
    # shape, the star-ball sizing pin r = min(0.35, 0.16*innermost orbit),
    # the close paths) -- the base gate pinned 22 in-scene checks.
    # N26-A (blueprint overhaul): +5 -- own_world_3d isolation, the stage
    # menu hide-toggle translucency cycle, Esc closing ONLY the card, the
    # closed render target DISABLED, the unified blueprint glyph.
    # N26-D (process menu): +4 -- the process-menu button present, the
    # overlay opening, the sections rendered from the fed telemetry, the
    # Esc closing ONLY the menu.
    # N26-C (TZ-SIM-MENU): +8 sim-menu pins (the summary button, the form
    # fields, the me-block card, the spawn-request builder, the restart
    # command builder, the peer hot-swap + client-state reset, the re-fed
    # universe_info rebuild, the Esc chain). The merged tree re-derives
    # the count in ONE gate run -> 39 in-scene checks.
    # N27-B (night 27): +9 per-body planetology pins -- the tint ball +
    # its legacy temperature-bin fallback, the HUD planetology lines
    # (venusian/martian) + the fmt_sig3 bands + the no-key silence, the
    # region palette section stops + the derived sky and both legacy
    # fallbacks -> 48 in-scene checks.
    # N27 (night 27, the merged tree): +4 model pins (N27-A: the rebuilt
    # stack's exact stage shapes, the family module classes, the drawn eye
    # icon, the uniform legacy build), +9 planetology pins (N27-B: the
    # tint ball + fallbacks, the HUD planetology lines, fmt_sig3 bands,
    # the region palette + the per-body sky + both legacy branches),
    # +5 process pins (N27-D: the paused run, the events_history tape
    # seeding + dedupe + the absent-key silence) -> 57 in-scene checks.
    # N31-A (night 31): +10 honest-sims/notice pins (the warming row vs the
    # cold dead row, the spawn timeout + cant-connect cause texts, the
    # busy guard + the busy/button release on a menu-closed completion,
    # the restart tape/chat reset, the visible gateway error, the protocol
    # drift warning, the dead-socket _send honesty, the dropped-connection
    # HUD announcement) -> 67 in-scene checks.
    # N39 (night 39): +4 blueprint-card LAYOUT pins (the 3D viewport
    # floor >= 240, the container floor >= 300, the menu column cap
    # <= 400, and the anchor-rect/floors two-branch contract -- the
    # collapsed-viewport bug class) -> 71 in-scene checks.
    # N41 (night 41): +2 strand pins (the live vigil countdown
    # "СТРАНД, гибель через ..." and the passed-deadline line, fed by
    # the lineage_info_strand fixture -- the N40 registered client
    # leftover) -> 73 in-scene checks.
    assert "RESULTS: 73 passed, 0 failed" in proc.stdout, proc.stdout[-2000:]


def test_client_check_catches_a_planted_error() -> None:
    """CLIENT-1 negative acceptance: the gate must be ABLE to fail.

    The harness plants a missing-method call after a healthy feed; the
    runner must exit 1 and name the SCRIPT ERROR (a gate that cannot
    fail guards nothing).
    """
    exe = _find_godot()
    if exe is None:
        pytest.skip("Godot binary not found (VON_GODOT or PATH)")
        return  # pragma: no cover
    if _gateway_live():
        pytest.skip("a live gateway is running on :8765 -- stop it first "
                    "(its real snapshots race the CLIENT-1 fixtures)")
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts" / "client_check.py"),
            "--plant-error",
        ],
        capture_output=True,
        text=True,
        timeout=480,
        cwd=str(REPO),
        env={**os.environ, "VON_GODOT": exe},
    )
    assert proc.returncode == 1, (
        "the planted SCRIPT ERROR was NOT caught:\n" + proc.stdout[-2000:]
    )
    assert "SCRIPT ERROR" in proc.stdout, proc.stdout[-2000:]
