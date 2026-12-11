"""CLIENT e2e of the §58.9 AI chat: the REAL Godot scene (main.tscn) against
a LIVE gateway with VON_AI_RUNTIME=1 (owner 2026-12-11: "проводи тесты
вручную, перед тем как выдать финальный результат").

    PYTHONPATH=. python scripts/e2e_client_ai_chat_check.py

Spawns the gateway on 8765, runs the headless harness scene
client_godot/ai_chat_e2e.tscn through the owner's Godot 4.x, then asserts:
  - the harness reports nfail=0;
  - Godot stderr carries NO "SCRIPT ERROR" (the set_tooltip class of bugs
    would abort handlers silently in the past).

The harness itself proves: agents tree rebuilds clean, chat opens without
an explicit selection, the prompt round trip puts a 4-8 KB package behind
the clipboard sentinel, the РЕЖИМ ИИ switch flips both ways, a non-JSON
reply gets the honest "не исполнено" bubble, and an empty package shows
the honest reason. Skipped (exit 0, message) when no Godot binary found.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def _find_godot() -> str | None:
    env = os.environ.get("VON_GODOT")
    if env and Path(env).is_file():
        return env
    for name in ("godot", "godot4"):
        exe = shutil.which(name)
        if exe:
            return exe
    tools = REPO.parent / "tools"
    if tools.is_dir():
        found = sorted(tools.glob("Godot_v4*"))
        if found:
            return str(found[0])
    return None


def _wait_health(url: str, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except Exception:
            time.sleep(0.5)
    raise TimeoutError(f"gateway health not ready: {url}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--timeout", type=float, default=240.0)
    args = ap.parse_args()

    godot = _find_godot()
    if godot is None:
        print("SKIP: no Godot binary (VON_GODOT or PATH); client e2e not run")
        return 0

    env = dict(os.environ)
    env["VON_AI_RUNTIME"] = "1"          # the §58.5 owner gate: chat ON
    env["PYTHONPATH"] = str(REPO)
    gw = subprocess.Popen(
        [sys.executable, "-m", "vnp_sim", "gateway", "--port", str(args.port)],
        cwd=str(REPO), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        _wait_health(f"http://127.0.0.1:{args.port}/api/health", 60.0)
        print("gateway: healthy (VON_AI_RUNTIME=1)")
        proc = subprocess.run(
            [godot, "--headless", "--path", str(REPO / "client_godot"),
             "res://ai_chat_e2e.tscn"],
            capture_output=True, text=True, timeout=args.timeout,
        )
        out = proc.stdout + proc.stderr
        print(out)
        if "SCRIPT ERROR" in out:
            print("FAIL: Godot printed SCRIPT ERROR (runtime bug class)")
            return 1
        if proc.returncode != 0:
            print(f"FAIL: harness exit code {proc.returncode}")
            return 1
        for line in out.splitlines():
            if line.startswith("FAIL:") or (
                    "nfail=" in line and "nfail=0" not in line
            ):
                print("FAIL: harness reported failures")
                return 1
        if "E2E DONE" not in out:
            print("FAIL: harness did not finish")
            return 1
        print("CLIENT AI-CHAT E2E: OK")
        return 0
    finally:
        gw.terminate()
        try:
            gw.wait(timeout=10)
        except subprocess.TimeoutExpired:
            gw.kill()


if __name__ == "__main__":
    raise SystemExit(main())
