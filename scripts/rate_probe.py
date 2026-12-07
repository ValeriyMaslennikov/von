"""Probe: force heavy warp and verify the gateway reports the honest rate.

Owner directive 2026-12-07: "честные n лет за секунду" -- when the PC cannot
hold the requested pace, the snapshot must say so (real_tps / overloaded).
"""

from __future__ import annotations

import asyncio
import json
import sys

sys.path.insert(0, "/home/z/my-project/von")

import websockets

URI = "ws://127.0.0.1:8765/ws"


async def main() -> None:
    async with websockets.connect(URI, max_size=32 * 1024 * 1024) as ws:
        # A previous harness may have left the shared session in surface view
        # (its broadcasts are "snapshot", not "space_snapshot").
        await ws.send(json.dumps({"type": "view_planet", "planet_id": None}))
        await ws.send(json.dumps({"type": "resume"}))
        await ws.send(json.dumps({"type": "set_time_scale", "multiplier": 600.0}))
        t0 = asyncio.get_event_loop().time()
        worst_ratio = 1e9
        saw_overload = False
        while asyncio.get_event_loop().time() - t0 < 8.0:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if msg.get("type") != "space_snapshot":
                continue
            ratio = float(msg["real_tps"]) / float(msg["tps"])
            worst_ratio = min(worst_ratio, ratio)
            saw_overload = saw_overload or bool(msg.get("overloaded"))
            if asyncio.get_event_loop().time() - t0 > 8.0:
                break
        await ws.send(json.dumps({"type": "set_time_scale", "multiplier": 60.0}))
        print(f"requested tps=20 worst real/req ratio={worst_ratio:.3f} "
              f"overloaded_seen={saw_overload}")


asyncio.run(main())
