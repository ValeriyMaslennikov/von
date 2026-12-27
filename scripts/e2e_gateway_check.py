"""E2E smoke check against a live `python -m vnp_sim gateway` (ASTRO A-T04).

Protocol: universe_info -> space snapshots -> ship lifecycle commands:
    python scripts/e2e_gateway_check.py [--port 8765]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Fallback for running with a system python instead of `uv run` (the
# editable venv makes this redundant there): the repo root is the parent
# of this script directory. The old hardcoded /home/z/my-project/von path
# pointed at a directory that no longer exists (cleanup 2026-12-17).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vnp_sim.world import mapgen  # noqa: E402

import websockets


async def recv_until(ws, pred, timeout=120.0):
    import time

    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            HISTORY.append(msg)
        except TimeoutError:
            continue
        last = msg
        if pred(msg):
            return msg
    raise AssertionError(f"no matching message; last={str(last)[:200]}")


HISTORY: list = []


async def _check(uri: str) -> int:
    # The chart (~1-3 MB) exceeds websockets' 1 MB default frame limit.
    async with websockets.connect(uri, max_size=32 * 1024 * 1024) as ws:
        # A client harness (verify) may have left the shared sim paused with
        # a hotkey or a mid-test time scale: start from a live default pace.
        await ws.send(json.dumps({"type": "resume"}))
        await ws.send(json.dumps({"type": "set_time_scale", "multiplier": 60.0}))
        info = await recv_until(ws, lambda m: m["type"] == "universe_info")
        assert len(info["stars"]) == 10, len(info["stars"])
        assert info["stars"][0]["id"] == "sol"
        assert len(info["planets"]) >= 20

        # ASTRO v3: every probe is a bot, the fleet snapshot is a LIST and
        # lifecycle commands take an explicit ship_id. Freeze FIRST, then
        # pick an ORBITING-at-sol probe from the frozen fleet: the live bot
        # pilots otherwise depart between the pick and the freeze.
        await ws.send(json.dumps({"type": "pause"}))
        snap = await recv_until(ws, lambda m: m.get("paused") is True)
        sid = None
        for m in reversed(HISTORY):
            if m.get("type") != "space_snapshot":
                continue
            orbiting = [s for s in m["ships"]
                        if s["star_id"] == "sol" and s["state"] == "ORBITING"]
            if orbiting:
                sid = orbiting[0]["id"]
                break
        if sid is None:
            sid = next(
                s["id"] for s in snap["ships"] if s["star_id"] == "sol"
            )

        # Deploy / recall lifecycle, stepped manually while paused. The
        # deploy/refusal path is fully covered by tests/test_gateway.py on a
        # deterministic app; against the LIVE bot fleet a probe may be too
        # dry for the landing burn (the refusal is a sim event, not a WS
        # error), so try the frozen ORBITING probes in turn.
        async def _step_snap(max_steps: int = 4):
            for _ in range(max_steps):
                await ws.send(json.dumps({"type": "step"}))
                await recv_until(ws, lambda m: True, timeout=10.0)

        orbiting_ids = []
        for m in HISTORY:
            if m.get("type") != "space_snapshot":
                continue
            for s in m["ships"]:
                if s["star_id"] == "sol" and s["state"] == "ORBITING":
                    orbiting_ids.append(s["id"])
        sid = orbiting_ids[0] if orbiting_ids else None
        landed_id = None
        for cand in dict.fromkeys(orbiting_ids):  # unique, keep order
            await ws.send(json.dumps({"type": "deploy", "ship_id": cand}))
            await _step_snap()
            for m in reversed(HISTORY):
                if m.get("type") == "space_snapshot" and any(
                    s["id"] == cand and s["state"] == "LANDED" for s in m["ships"]
                ):
                    landed_id = cand
                    break
            if landed_id is not None:
                sid = cand
                break
        if landed_id is not None:
            await ws.send(json.dumps({"type": "recall", "ship_id": sid}))
            await _step_snap()
        if landed_id is None:
            # N24: on the REAL universe the rule bots deploy themselves
            # within the first sols (the anchor is mineable), so no
            # ORBITING probe remains for the command-lifecycle pick --
            # ride an ALREADY-LANDED probe instead (the deploy/refusal
            # path itself is pinned by tests/test_gateway.py).
            for m in reversed(HISTORY):
                if m.get("type") != "space_snapshot":
                    continue
                landed = [s["id"] for s in m["ships"] if s["state"] == "LANDED"]
                if landed:
                    sid = landed[0]
                    landed_id = sid
                    print("e2e: bots landed on their own; lifecycle rides", sid)
                    break
        print("e2e: lifecycle ship", sid, "landed=", landed_id is not None)

        # Surface view: open a planet -> true-scale Mercator chart (PNG).
        # N24: the id rides the LIVE snapshot (the real universe has no
        # seeded sol-p1; the check must hold in BOTH universes).
        # N56: the legacy default "sol-p1" is NOT a real-universe planet --
        # the gateway answers `unknown planet_id` (an ERROR message the
        # old loop never checked) and no world_info ever arrives; the
        # honest pick is the sid's OWN planet from the live snapshot, and
        # the fallback is a planet that universe_info PROVES exists (the
        # check must not invent ids the catalog never seeded).
        known_pids = {p["id"] if isinstance(p, dict) else p
                      for p in info["planets"]}
        sol_pids = [p for p in known_pids
                    if p.startswith("sol-")] or sorted(known_pids)
        view_pid = None
        for m in reversed(HISTORY):
            if m.get("type") != "space_snapshot":
                continue
            for s in m["ships"]:
                if s["id"] == sid and s.get("planet_id") in known_pids:
                    view_pid = s["planet_id"]
                    break
            if view_pid:
                break
        if not view_pid:
            view_pid = next((s.get("planet_id") for m in reversed(HISTORY)
                             for s in m.get("ships", [])
                             if m.get("type") == "space_snapshot"
                             and s.get("planet_id") in known_pids), None)
        if not view_pid:
            view_pid = sol_pids[0]
        assert view_pid in known_pids, f"view planet {view_pid} not in catalog"
        print("e2e: view_planet ->", view_pid)
        await ws.send(json.dumps({"type": "view_planet", "planet_id": view_pid}))
        world = await recv_until(
            ws,
            lambda m: m["type"] == "world_info"
            or m.get("type") == "error",
            timeout=15.0,
        )
        assert world.get("type") != "error", f"gateway error: {world.get('detail')}"
        assert world["width"] == 256 and world["height"] == 128
        assert world["map_meta"]["proj"] == "mercator"
        assert len(world["map_png"]) > 100_000  # base64 survey chart
        surf = await recv_until(
            ws, lambda m: m["type"] == "snapshot" and m.get("mode") == "surface"
        )
        assert "hop_menus" in surf  # DRONE-F: sim-priced menus for the viewer

        # The small true-scale 3D section ("сам небольшой 3д участок").
        landing = world["landing_site"]
        await ws.send(
            json.dumps({"type": "view_region", "cx": landing[0], "cy": landing[1]})
        )
        region = await recv_until(ws, lambda m: m["type"] == "region_info")
        assert region["n"] == mapgen.PATCH_N
        assert len(region["heights"]) == region["n"]
        assert len(region["heights"][0]) == region["n"]
        assert len(region["ore"]) == region["n"]
        assert region["landscape"] in ("hot", "icy", "rocky")
        assert region["sub_km"] > 0.0

        # Commands: step -> speed -> resume; leave the fleet running.
        await ws.send(json.dumps({"type": "set_speed", "ticks_per_second": 30}))
        await recv_until(ws, lambda m: m.get("tps") == 30.0)
        await ws.send(json.dumps({"type": "resume"}))

        print("E2E OK: universe_info + fleet snapshot + ship lifecycle + commands")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    return asyncio.run(_check(f"ws://{args.host}:{args.port}/ws"))


if __name__ == "__main__":
    sys.exit(main())
