#!/usr/bin/env python3
"""N39-A owner-bug probe: dump the REAL blueprint blocks the gateway
publishes for the live fleet (the exact dict the client card renders).

Connects to a running `python -m vnp_sim gateway --seed 42 --tps 20
--bots 3`, freezes the sim, pulls one space snapshot and prints every
ship's `blueprint` block (and the summary-side fields the card header
uses). Nothing is modified.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import websockets  # noqa: E402


async def main(uri: str) -> int:
    async with websockets.connect(uri, max_size=64 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "pause"}))
        snap = None
        for _ in range(40):
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5.0))
            if msg.get("type") == "space_snapshot" and msg.get("paused"):
                snap = msg
                break
        if snap is None:
            print("NO PAUSED SNAPSHOT")
            return 1
        ships = snap.get("ships", [])
        print(f"snapshot tick={snap.get('tick')} ships={len(ships)}")
        for i, sh in enumerate(ships):
            data = sh.get("data", sh)
            print("=" * 72)
            print(
                f"[{i}] id={sh.get('id')} name={data.get('id')} "
                f"state={data.get('state')} engine={data.get('engine')} "
                f"stages={data.get('stages')} gen={data.get('gen')}"
            )
            bp = data.get("blueprint")
            if bp is None:
                print("    NO BLUEPRINT BLOCK")
                continue
            print(json.dumps(bp, ensure_ascii=False, indent=1)[:4000])
        return 0


if __name__ == "__main__":
    uri = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8765/ws"
    raise SystemExit(asyncio.run(main(uri)))
