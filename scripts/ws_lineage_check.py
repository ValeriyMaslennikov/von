"""E2E check (2026-12-06): the summary-menu protocol channel.

Starts the gateway with 1 bot, connects a WS client, sends `view_lineage`
and asserts:
  - `lineage_info` arrives with the root probe (parent "", alive, gen 1);
  - `sim_event` packets arrive while the sim runs;
  - after a SHIP_LOST (bus_wear forced to 1.0 via a second client? no --
    the registry is checked in unit tests; here we verify the wire format).
Run: python scripts/ws_lineage_check.py
"""

import asyncio
import json

import websockets


async def main() -> None:
    import subprocess
    import time

    port = 8791
    proc = subprocess.Popen(
        [
            "python", "-m", "vnp_sim", "gateway",
            "--seed", "42", "--tps", "20", "--bots", "2", "--port", str(port),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        await asyncio.sleep(6.0)
        uri = f"ws://127.0.0.1:{port}/ws"
        async with websockets.connect(uri, max_size=64 * 1024 * 1024) as ws:
            await ws.send(json.dumps({"type": "view_lineage"}))
            lineage = None
            events = []
            space = None
            deadline = time.time() + 8.0
            while time.time() < deadline and (lineage is None or len(events) < 2):
                raw = await asyncio.wait_for(ws.recv(), timeout=4.0)
                msg = json.loads(raw)
                if msg.get("type") == "lineage_info":
                    lineage = msg
                elif msg.get("type") == "sim_event":
                    events.append(msg)
                elif msg.get("type") == "space_snapshot":
                    space = msg
            assert lineage is not None, "no lineage_info received"
            ships = lineage["ships"]
            ids = {s["id"] for s in ships}
            print("lineage ships:", sorted(ids))
            assert "probe-01" in ids and "probe-02" in ids
            root = next(s for s in ships if s["id"] == "probe-01")
            assert root["parent"] == "" and root["gen"] == 1
            assert root["alive"] is True
            assert "panel_health" in root and root["panel_health"] is not None
            assert "children" in root
            assert events, "no sim_event packets received"
            kinds = {e["kind"] for e in events}
            print("sim_event kinds (sample):", sorted(kinds)[:8])
            assert space is not None, "no space_snapshot received"
            print("E2E OK: lineage_info + sim_event + space_snapshot on the wire")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    asyncio.run(main())
