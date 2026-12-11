"""The LIVE chat-bridge e2e (§58.9): a real gateway, a real WebSocket, the
owner's round trip without files.

    PYTHONPATH=. python scripts/e2e_ai_chat_check.py --port 8899

1. pick a ship from the space snapshot;
2. ai_mode on -> the snapshot's ai_chat block shows mode=true;
3. ai_prompt -> the dedicated ai_prompt message carries the package
   (prompt + observation, 4-8 KB);
4. ai_chat with a FENCED envelope (markdown around the JSON, like a real
   external chat) -> the log shows owner/sim entries, the action ran
   through dispatch_bot_action (the ship's thoughts grew);
5. ai_chat with GARBAGE -> the honest "не исполнено" line, no crash.
"""

from __future__ import annotations

import argparse
import asyncio
import json

import websockets


async def _recv_until(ws, want_type: str, timeout_s: float = 8.0) -> dict:
    """Read messages until `want_type` arrives (snapshots keep flowing)."""
    deadline = asyncio.get_event_loop().time() + timeout_s
    got = await asyncio.wait_for(ws.recv(), timeout=timeout_s)
    while asyncio.get_event_loop().time() < deadline:
        d = json.loads(got)
        if d.get("type") == want_type:
            return d
        left = max(0.5, deadline - asyncio.get_event_loop().time())
        got = await asyncio.wait_for(ws.recv(), timeout=left)
    raise TimeoutError(f"no {want_type} message")


async def _check(url: str) -> int:
    async with websockets.connect(url, max_size=64 * 1024 * 1024) as ws:
        info = json.loads(await ws.recv())
        assert info["type"] == "universe_info", info["type"]
        # The gateway may open on a surface view; the chat needs SPACE mode
        # (the space snapshot carries the ships).
        await ws.send(json.dumps({"type": "view_planet", "planet_id": None}))
        ship_id = None
        for _ in range(30):
            d = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
            if d.get("type") == "space_snapshot" and d.get("ships"):
                ship_id = d["ships"][0]["id"]
                break
        assert ship_id, "no ship in space snapshots"
        print(f"chat e2e: ship={ship_id}")

        await ws.send(json.dumps({"type": "ai_mode", "ship_id": ship_id, "on": True}))
        block = None
        for _ in range(10):
            d = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
            if d.get("type") in ("space_snapshot", "snapshot") and d.get("ai_chat"):
                b = [x for x in d["ai_chat"] if x["ship_id"] == ship_id]
                if b and b[0]["mode"]:
                    block = b[0]
                    break
        assert block is not None, "no ai_chat block after ai_mode on"
        print("ai_mode: block mode=true OK")

        await ws.send(json.dumps({"type": "ai_prompt", "ship_id": ship_id}))
        prompt = await _recv_until(ws, "ai_prompt")
        assert len(prompt["package"]) > 1000 and ship_id in prompt["package"]
        print(f"ai_prompt: package={len(prompt['package'])} chars OK")

        envelope = {
            "protocol": 1,
            "ship_id": ship_id,
            "thoughts": [{"kind": "plan", "text": "Живой чат-тест: держу курс"}],
            "action": {"type": "deploy"},
        }
        paste = (
            "Ответ внешней нейросети:\n```json\n"
            + json.dumps(envelope, ensure_ascii=False)
            + "\n```"
        )
        await ws.send(json.dumps({"type": "ai_chat", "ship_id": ship_id, "text": paste}))
        ok_exec = False
        for _ in range(12):
            d = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
            if d.get("type") in ("space_snapshot", "snapshot"):
                b = [x for x in d.get("ai_chat", []) if x["ship_id"] == ship_id]
                if b and any("действие: deploy" in e["text"] for e in b[0]["log"]):
                    ok_exec = True
                    break
        assert ok_exec, "the fenced envelope was not executed"
        print("ai_chat valid envelope: executed via dispatch_bot_action OK")

        await ws.send(json.dumps({"type": "ai_chat", "ship_id": ship_id, "text": "проза без JSON"}))
        ok_hold = False
        for _ in range(12):
            d = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
            if d.get("type") in ("space_snapshot", "snapshot"):
                b = [x for x in d.get("ai_chat", []) if x["ship_id"] == ship_id]
                if b and any("не исполнено" in e["text"] for e in b[0]["log"]):
                    ok_hold = True
                    break
        assert ok_hold, "the garbage reply was not honestly reported"
        print("ai_chat garbage: honest hold line OK")

        print("AI-CHAT E2E OK")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    return asyncio.run(_check(f"ws://{args.host}:{args.port}/ws"))


if __name__ == "__main__":
    import sys

    sys.exit(main())
