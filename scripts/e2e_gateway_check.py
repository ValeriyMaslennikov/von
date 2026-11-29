"""Gateway E2E smoke check against a live `python -m vnp_sim gateway` (VIS-T01).

Run the gateway first, then:
    python scripts/e2e_gateway_check.py [--port 8765]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import websockets


async def _check(uri: str) -> int:
    async with websockets.connect(uri) as ws:
        world_info = json.loads(await asyncio.wait_for(ws.recv(), 5))
        assert world_info["type"] == "world_info", world_info["type"]
        assert world_info["size"] == 64
        assert world_info["terrain"] and world_info["deposit_fields"]

        snap = json.loads(await asyncio.wait_for(ws.recv(), 5))
        assert snap["type"] == "snapshot", snap["type"]
        units_before = len(snap["units"])

        async def send_and_expect(cmd: dict, predicate, tries: int = 40) -> dict:
            await ws.send(json.dumps(cmd))
            for _ in range(tries):
                msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
                if msg["type"] == "snapshot" and predicate(msg):
                    return msg
            raise AssertionError(f"no matching snapshot for {cmd}")

        await send_and_expect({"type": "pause"}, lambda m: m["paused"] is True)
        await send_and_expect({"type": "spawn"}, lambda m: len(m["units"]) == units_before + 1)
        await send_and_expect(
            {"type": "set_speed", "ticks_per_second": 30},
            lambda m: m["tps"] == 30.0,
        )
        await send_and_expect({"type": "resume"}, lambda m: m["paused"] is False)
        # Sim keeps ticking after resume.
        msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
        assert msg["type"] == "snapshot"
        print("E2E OK: world_info + snapshots + commands all verified")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    return asyncio.run(_check(f"ws://{args.host}:{args.port}/ws"))


if __name__ == "__main__":
    sys.exit(main())
