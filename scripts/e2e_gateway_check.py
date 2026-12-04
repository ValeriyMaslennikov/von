"""E2E smoke check against a live `python -m vnp_sim gateway` (ASTRO A-T04).

Protocol: universe_info -> space snapshots -> ship lifecycle commands:
    python scripts/e2e_gateway_check.py [--port 8765]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import websockets


async def recv_until(ws, pred, timeout=120.0):
    import time

    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
        except TimeoutError:
            continue
        last = msg
        if pred(msg):
            return msg
    raise AssertionError(f"no matching message; last={str(last)[:200]}")


async def _check(uri: str) -> int:
    # The chart (~1-3 MB) exceeds websockets' 1 MB default frame limit.
    async with websockets.connect(uri, max_size=32 * 1024 * 1024) as ws:
        info = await recv_until(ws, lambda m: m["type"] == "universe_info")
        assert len(info["stars"]) == 10, len(info["stars"])
        assert info["stars"][0]["id"] == "sol"
        assert len(info["planets"]) >= 20

        # ASTRO v3: every probe is a bot, the fleet snapshot is a LIST and
        # lifecycle commands take an explicit ship_id. The sim runs live at an
        # adaptive warp, so wait for a probe that happens to be orbiting Sol
        # instead of asserting on the very first snapshot.
        def _orbiting_sol(m: dict) -> bool:
            if m.get("type") != "space_snapshot":
                return False
            return any(
                s["star_id"] == "sol" and s["state"] == "ORBITING" for s in m["ships"]
            )

        snap = await recv_until(ws, _orbiting_sol)
        ship = next(s for s in snap["ships"] if s["star_id"] == "sol" and s["state"] == "ORBITING")
        sid = ship["id"]

        # Freeze the sim so the pilot's own decisions cannot race the check.
        await ws.send(json.dumps({"type": "pause"}))
        await recv_until(ws, lambda m: m.get("paused") is True)

        # Deploy / recall lifecycle, stepped manually while paused.
        await ws.send(json.dumps({"type": "deploy", "ship_id": sid}))
        await ws.send(json.dumps({"type": "step"}))
        await recv_until(
            ws,
            lambda m: m["type"] == "space_snapshot"
            and any(s["id"] == sid and s["state"] == "LANDED" for s in m["ships"]),
        )
        await ws.send(json.dumps({"type": "recall", "ship_id": sid}))
        await ws.send(json.dumps({"type": "step"}))
        await recv_until(
            ws,
            lambda m: m["type"] == "space_snapshot"
            and any(s["id"] == sid and s["state"] == "ORBITING" for s in m["ships"]),
        )

        # Surface view: open a planet -> true-scale Mercator chart (PNG).
        await ws.send(json.dumps({"type": "view_planet", "planet_id": "sol-p1"}))
        world = await recv_until(ws, lambda m: m["type"] == "world_info")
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
        assert region["n"] == region["span"] * region["sub"]
        assert len(region["heights"]) == region["n"]
        assert len(region["heights"][0]) == region["n"]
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
