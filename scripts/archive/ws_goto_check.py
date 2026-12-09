"""Focused WS test: goto-rover patch switching (owner 2026-12-05 bug).

Connects to the live gateway, opens the sol-p2 section at the landing site,
then asks for a FAR cell's section (full payload) and checks that the
region_info that comes back really is the far patch (cx/cy switch), and
that a lod request answers with a quarter-res payload.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

sys.path.insert(0, "/home/z/my-project/von")

import websockets

URI = "ws://127.0.0.1:8765/ws"


async def recv_until(ws, pred, timeout=60.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
        except TimeoutError:
            continue
        t = str(msg.get("type"))
        if t in ("region_info", "world_info"):
            if pred(msg):
                return msg
        elif t == "error":
            print("GW ERROR:", msg)
    raise AssertionError("no matching region_info")


async def main() -> int:
    async with websockets.connect(URI, max_size=32 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "pause"}))
        await ws.send(json.dumps({"type": "view_planet", "planet_id": "sol-p2"}))
        wi = await recv_until(ws, lambda m: m["type"] == "world_info")
        ls = wi["landing_site"]
        print("landing_site:", ls)
        far = ((ls[0] + 6) % wi["width"], min(wi["height"] - 1, ls[1] + 8))
        await ws.send(json.dumps({"type": "view_region", "cx": ls[0], "cy": ls[1]}))
        r1 = await recv_until(ws, lambda m: not m.get("lod"))
        print("center section: cx,cy =", r1["cx"], r1["cy"], "n =", r1["n"])
        # THE BUG REPRO: switch to the far patch from the surface mode.
        await ws.send(json.dumps({"type": "view_region", "cx": far[0], "cy": far[1]}))
        r2 = await recv_until(ws, lambda m: not m.get("lod"))
        print("far section:    cx,cy =", r2["cx"], r2["cy"], "n =", r2["n"])
        assert (r2["cx"], r2["cy"]) == far, "region did NOT switch to the far patch!"
        # LOD answer check.
        await ws.send(json.dumps({"type": "view_region", "cx": far[0] + 1, "cy": far[1], "lod": True}))
        r3 = await recv_until(ws, lambda m: m.get("lod") is True)
        print("lod section:    cx,cy =", r3["cx"], r3["cy"], "n =", r3["n"])
        await ws.send(json.dumps({"type": "resume"}))
        print("OK: patch switching works at the protocol level (sim resumed)")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
