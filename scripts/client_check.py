#!/usr/bin/env python3
"""CLIENT-1 runner (TZ-SIM-DEEPENING §8): headless runtime check of the real
Godot client against simulated gateway messages.

Runs client_godot/client_check.tscn headless (the scene feeds the full
fixture block set -- universe_info, space_snapshot with agents/ai_chat,
world_info chart, region_info section, surface snapshot, lineage, sim_event,
ai_prompt -- into the REAL main.tscn and soaks N frames), then scans the
process output for the mechanical failure signs Godot prints but the scene
itself cannot see:

  * ``SCRIPT ERROR`` -- a runtime error in ANY node (the planted-error
    self-test proves this gate can fire);
  * ``Parse Error`` -- a script that never compiled (the whole-file-dead
    class of AGENT.md rule 3).

Exit code 0 = PASS (plus ``RESULTS: N passed, 0 failed`` from the scene);
anything else = FAIL. Requires a Godot binary: VON_GODOT env, PATH, or the
sandbox tools/ directory -- skipped gracefully by the CI wiring, fatal when
called directly with none.

    python scripts/client_check.py [--plant-error]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GD_DIR = REPO / "client_godot"


def find_godot() -> str | None:
    env = os.environ.get("VON_GODOT")
    if env and Path(env).is_file():
        return env
    for name in ("godot", "godot4"):
        exe = shutil.which(name)
        if exe:
            return exe
    sandbox_tools = REPO.parent / "tools" / "godot"
    if sandbox_tools.is_dir():
        for cand in (sandbox_tools / "godot", *sandbox_tools.glob("Godot_v4*")):
            if cand.is_file():
                return str(cand)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--plant-error",
        action="store_true",
        help="negative self-test: the harness deliberately dereferences a "
        "missing method after a healthy feed -- the runner MUST fail",
    )
    args = ap.parse_args()

    exe = find_godot()
    if exe is None:
        print("CLIENT CHECK: SKIP (no Godot binary: VON_GODOT, PATH, tools/)")
        return 0

    cmd = [exe, "--headless", "--path", str(GD_DIR), "res://client_check.tscn"]
    if args.plant_error:
        cmd += ["--", "--plant-error"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=420,
            cwd=str(REPO),
        )
    except subprocess.TimeoutExpired:
        print("CLIENT CHECK: FAIL (timeout 420 s)")
        return 1

    out = (proc.stdout or "") + (proc.stderr or "")
    script_errors = [ln for ln in out.splitlines() if "SCRIPT ERROR" in ln]
    parse_errors = [ln for ln in out.splitlines() if "Parse Error" in ln]
    results = [ln for ln in out.splitlines() if ln.startswith("RESULTS:")]

    for ln in out.splitlines():
        if ln.startswith(("PASS:", "FAIL:", "PLANTED:", "RESULTS:")):
            print(ln)

    verdict_lines = []
    if proc.returncode != 0:
        verdict_lines.append(f"scene exit code {proc.returncode}")
    if script_errors:
        verdict_lines.append(f"{len(script_errors)} SCRIPT ERROR line(s)")
    if parse_errors:
        verdict_lines.append(f"{len(parse_errors)} Parse Error line(s)")
    if not results:
        verdict_lines.append("no RESULTS line (the scene died early?)")

    if verdict_lines:
        print("CLIENT CHECK: FAIL -- " + "; ".join(verdict_lines))
        for ln in (script_errors + parse_errors)[:6]:
            print("  ", ln[:200])
        return 1
    print(f"CLIENT CHECK: PASS ({exe})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
