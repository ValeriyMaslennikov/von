"""Debug: drive recall+travel_to_planet against a live gateway and print
every refusal, to find why the traj harness ships stay LANDED.
Run: python scripts/probe_harness_cmds.py [--port 8765]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

sys.path.insert(0, "/home/z/my-project/von")

import websockets


async def main(port: int) -> int:
    uri = f"ws://127.0.0.1:{port}/ws"
    async with websockets.connect(uri) as ws:
        # collect until a space snapshot with ships
        snap = None
        for _ in range(50):
            msg = json.loads(await asyncio.wait_for(ws.recv(), 30))
            if msg.get("type") == "space_snapshot" and msg.get("ships"):
                snap = msg
                break
        if snap is None:
            print("no space snapshot with ships")
            return 1
        print("ships:", [(s["id"], s["state"], s.get("planet_id"))
                         for s in snap["ships"]])
        # pick a LANDED ship
        landed = [s for s in snap["ships"] if s["state"] == "LANDED"]
        if not landed:
            print("no LANDED ship")
            return 1
        ship = landed[0]
        print("driving", ship["id"], "on", ship.get("planet_id"))
        # planet catalog via universe_info? send travel to another planet
        await ws.send(json.dumps({"type": "resume"}))
        await ws.send(json.dumps({"type": "set_time_scale", "multiplier": 6000.0}))
        await ws.send(json.dumps({"type": "recall", "ship_id": ship["id"]}))
        # read events for a few seconds
        for _ in range(20):
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 6))
            except TimeoutError:
                break
            t = msg.get("type")
            if t == "action_result" or t == "event" or t == "command_result":
                print("CMD RESP:", json.dumps(msg, ensure_ascii=False)[:300])
            if t == "space_snapshot":
                for s in msg["ships"]:
                    if s["id"] == ship["id"]:
                        print("ship now:", s["state"], s.get("planet_id"))
        # if now ORBITING, order travel
        await ws.send(json.dumps({
            "type": "travel_to_planet",
            "ship_id": ship["id"],
            "planet_id": "sol-p2",
        }))
        for _ in range(10):
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 6))
            except TimeoutError:
                break
            t = msg.get("type")
            if t not in ("space_snapshot",):
                print("RESP:", json.dumps(msg, ensure_ascii=False)[:300])
            if t == "space_snapshot":
                for s in msg["ships"]:
                    if s["id"] == ship["id"]:
                        print("ship now:", s["state"],
                              "wait:", s.get("in_window_wait"),
                              "dep:", s.get("depart_planet_id"),
                              "tgt:", s.get("target_planet_id"))
        return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    raise SystemExit(asyncio.run(main(ap.parse_args().port)))
