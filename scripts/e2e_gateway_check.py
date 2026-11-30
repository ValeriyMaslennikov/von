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
    async with websockets.connect(uri) as ws:
        info = await recv_until(ws, lambda m: m["type"] == "universe_info")
        assert len(info["stars"]) == 10, len(info["stars"])
        assert info["stars"][0]["id"] == "sol"
        assert len(info["planets"]) >= 20

        snap = await recv_until(ws, lambda m: m["type"] == "space_snapshot")
        assert snap["ship"]["state"] == "ORBITING"
        assert snap["ship"]["star_id"] == "sol"

        # Surface session: deploy -> terrain + rover snapshots.
        await ws.send(json.dumps({"type": "deploy"}))
        world = await recv_until(ws, lambda m: m["type"] == "world_info")
        assert world["size"] == 64
        surf = await recv_until(
            ws, lambda m: m["type"] == "snapshot" and m.get("mode") == "surface"
        )
        assert any(u["id"] == "rover-01" for u in surf["units"])

        # Commands: pause -> step -> speed -> resume.
        await ws.send(json.dumps({"type": "pause"}))
        await recv_until(ws, lambda m: m.get("paused") is True)
        await ws.send(json.dumps({"type": "step"}))
        await ws.send(json.dumps({"type": "set_speed", "ticks_per_second": 30}))
        await recv_until(ws, lambda m: m.get("tps") == 30.0)
        await ws.send(json.dumps({"type": "resume"}))

        # Recall -> back to the star map.
        await ws.send(json.dumps({"type": "recall"}))
        await recv_until(
            ws,
            lambda m: m["type"] == "space_snapshot"
            and m["ship"]["state"] == "ORBITING",
        )
        print("E2E OK: universe_info + ship lifecycle + commands all verified")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    return asyncio.run(_check(f"ws://{args.host}:{args.port}/ws"))


if __name__ == "__main__":
    sys.exit(main())
