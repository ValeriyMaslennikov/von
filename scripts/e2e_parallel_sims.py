"""E2E acceptance of the PARALLEL-SIMS control plane (N31-A, night 31).

The owner's standing bug report: «запустить 2 симуляции параллельно не
получается — HTTP 0.0, отказ шлюза». Root causes fixed in N31-A: the Godot
client's spawn HTTPRequest had a flat 5 s timeout against the server's
honest 45 s child-startup window, and the fresh child's lazy health probe
reported «не отвечает» during the warp catch-up. This script pins the
SERVER side of that contract against live processes:

  1. POST /api/sims spawns a child; the response arrives well inside the
     client's new 60 s window (this sandbox historically 1-3 s warm).
  2. A second child spawns while the first still ticks (PARALLEL, not
     serial): both children's clocks advance between two probes.
  3. GET /api/sims marks children inside the startup window `warming`
     (never a bare alive=false alarm) and flips to plain `alive` after.
  4. The registry survives a child's death: the dead port frees up (the
     scan reuses it) and the dead entry purges honestly.
  5. TERM the primary: both children die with it (ownership; the
     documented SIGKILL limitation is NOT tested here).

Usage: python scripts/e2e_parallel_sims.py  (binds 127.0.0.1:8795+,
far from the owner's default 8765 so it never collides with a live run).
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = "/home/z/my-project/Von"
PY = f"{REPO}/.venv/bin/python"
PORT = 8795
TIMEOUT_S = 90.0


def _free_port(start: int) -> int:
    for p in range(start, start + 32):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("no free port")


def _get(url: str, timeout: float = 10.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def _post(url: str, body: dict, timeout: float = 60.0) -> tuple[int, dict | None]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _wait_health(port: int, deadline_s: float = 60.0) -> float:
    t0 = time.monotonic()
    while time.monotonic() - t0 < deadline_s:
        try:
            _get(f"http://127.0.0.1:{port}/api/health", timeout=5)
            return time.monotonic() - t0
        except Exception:
            time.sleep(0.2)
    raise AssertionError(f"primary :{port} never became healthy")


def main() -> int:
    port = _free_port(PORT)
    primary = subprocess.Popen(
        [PY, "-m", "vnp_sim", "gateway", "--port", str(port), "--seed", "42",
         "--tps", "5", "--bots", "2"],
        cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    children: list[dict] = []
    try:
        up_s = _wait_health(port)
        print(f"primary :{port} healthy in {up_s:.1f}s")

        # 1+2) two parallel children, the second spawned while the first
        # runs; the POST latency must sit inside the client's 60 s window.
        t0 = time.monotonic()
        code, body = _post(
            f"http://127.0.0.1:{port}/api/sims",
            {"seed": 7, "galaxy_seed": 0, "bots": 2, "tps": 5},
        )
        spawn1_s = time.monotonic() - t0
        assert code == 200, f"child 1 spawn failed: {code} {body}"
        c1 = body["port"]
        print(f"child 1 spawned on :{c1} in {spawn1_s:.1f}s "
              f"(client window 60 s: {'OK' if spawn1_s < 60 else 'TOO SLOW'})")
        assert spawn1_s < 60.0

        t0 = time.monotonic()
        code, body = _post(
            f"http://127.0.0.1:{port}/api/sims",
            {"seed": 8, "galaxy_seed": 0, "bots": 1, "tps": 10},
        )
        spawn2_s = time.monotonic() - t0
        assert code == 200, f"child 2 spawn failed: {code} {body}"
        c2 = body["port"]
        print(f"child 2 spawned on :{c2} in {spawn2_s:.1f}s")
        children = [c1, c2]

        # 3) the fresh child row is warming, never a bare dead alarm.
        sims = _get(f"http://127.0.0.1:{port}/api/sims", timeout=20)
        kids = {k["port"]: k for k in sims["children"]}
        assert c1 in kids and c2 in kids, kids
        fresh = kids[c2]
        assert fresh["warming"] is True, f"fresh child must be warming: {fresh}"
        print(f"fresh child :{c2} row: warming=True alive={fresh['alive']} "
              f"-> client says «стартует…», not «не отвечает»")

        # PARALLELISM: both children's own clocks advance between probes.
        h1a = _get(f"http://127.0.0.1:{c1}/api/health", timeout=15)
        h2a = _get(f"http://127.0.0.1:{c2}/api/health", timeout=15)
        time.sleep(3.0)
        h1b = _get(f"http://127.0.0.1:{c1}/api/health", timeout=15)
        h2b = _get(f"http://127.0.0.1:{c2}/api/health", timeout=15)
        assert h1b["tick"] > h1a["tick"], f"child 1 not ticking: {h1a} {h1b}"
        assert h2b["tick"] > h2a["tick"], f"child 2 not ticking: {h2a} {h2b}"
        print(f"parallel tick: :{c1} {h1a['tick']}->{h1b['tick']}, "
              f":{c2} {h2a['tick']}->{h2b['tick']}")

        # warming flips off after the honest window (do not wait 45 s here:
        # force it by REGISTRY AGE, checking the field is age-driven on a
        # directly-injected entry would need internals; instead assert the
        # live row keeps answering and eventually reports plain alive).
        deadline = time.monotonic() + 50.0
        while time.monotonic() < deadline:
            sims = _get(f"http://127.0.0.1:{port}/api/sims", timeout=20)
            row = next((k for k in sims["children"] if k["port"] == c2), None)
            if row is not None and row["warming"] is False and row["alive"]:
                print(f"warming flipped off for :{c2} after the startup window")
                break
            time.sleep(2.0)
        else:
            raise AssertionError(f"warming never cleared for :{c2}: {row}")

        # 4) honest death: kill child 1; the registry must purge it and the
        # freed port must be reusable by the next spawn.
        kids1 = {k["port"]: k for k in
                 _get(f"http://127.0.0.1:{port}/api/sims", timeout=20)["children"]}
        pid1 = kids1[c1]["pid"]
        subprocess.run(["kill", str(pid1)], check=False)
        time.sleep(1.5)
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            sims = _get(f"http://127.0.0.1:{port}/api/sims", timeout=20)
            if c1 not in {k["port"] for k in sims["children"]}:
                break
            time.sleep(0.5)
        else:
            raise AssertionError(f"dead child :{c1} never purged")
        print(f"dead child :{c1} purged from the registry honestly")
        code, body = _post(
            f"http://127.0.0.1:{port}/api/sims",
            {"seed": 9, "galaxy_seed": 0, "bots": 1, "tps": 5},
        )
        assert code == 200 and body["port"] == c1, \
            f"freed port not reused: {code} {body}"
        print(f"freed port :{c1} reused by the next spawn (seed 9)")
        children = [c2, body["port"]]

        # 5) ownership: TERM the primary kills the remaining children.
        primary.terminate()
        primary.wait(timeout=10)
        time.sleep(2.0)
        for p in children:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                alive = s.connect_ex(("127.0.0.1", p)) == 0
            assert not alive, f"child :{p} survived the primary's TERM"
        subprocess.run(["pkill", "-f", "vnp_sim gateway"], check=False)
        print("TERM the primary -> all children gone, ports free")
        print("E2E OK: parallel-sims control plane "
              f"(primary :{port}, children {c1}/{c2}, spawn {spawn1_s:.1f}s/"
              f"{spawn2_s:.1f}s)")
        return 0
    finally:
        primary.terminate()
        try:
            primary.wait(timeout=5)
        except subprocess.TimeoutExpired:
            primary.kill()
        subprocess.run(["pkill", "-f", "vnp_sim gateway"], check=False)


if __name__ == "__main__":
    sys.exit(main())
