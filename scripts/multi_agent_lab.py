#!/usr/bin/env python3
"""N24-A3 (TZ-AI-MULTIAGENT section 3): the multi-agent laboratory.

Runs a fleet where EVERY ship is driven by an EXTERNAL agent brain
(NOT the rule bot): is_bot=False ships, observations written to
runs/lab/<ship>/observation.json, the agent's envelope read from
runs/lab/<ship>/decision.json. The lab never invents decisions: if a
brain does not answer within the timeout, the ship honestly holds
course (action=null) and the cycle logs the silence.

The sim kernel stays view-only for the agents (firewall I-1): every
returned envelope goes through the ONE public dispatch
(dispatch_bot_action) -- the same physics the rule bots use.

Modes (the first positional argument):
    host   -- the sim side of the loop: advance, observe, WAIT for
              decisions, execute. The brain side (an LLM, a subagent
              runner, a replay) writes the decision files.
    smoke  -- a scripted SMOKE brain (deterministic, stdlib only):
              refuel discipline first (refine/depot), then travel.
              Proves the loop mechanics end to end; NOT the agent
              test itself.

Bridge freshness protocol (N25, TZ-AI-MULTIAGENT section 6 gap 5): every
observation package carries `lab_cycle` -- the lab's decision-cycle number
(0 = the pre-loop package, 1..N = the cycles). The host writes observations
ship-by-ship sequentially, so an external brain may catch a PREVIOUS
cycle's file; the brain tells fresh from stale by that number and is
asked to ECHO it in the envelope (`lab_cycle`). A mismatched echo is a
decision made on an older observation: the lab does NOT execute it (hold
course, the cycle logs the staleness). A missing echo is the pre-N25
format and still executes -- the protocol is additive.

Usage:
    python scripts/multi_agent_lab.py host --ships 3 --cycles 4 --stride 1440
    python scripts/multi_agent_lab.py smoke --ships 2 --cycles 6
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, ".")

from vnp_sim.ai.protocol import build_observation, parse_envelope
from vnp_sim.universe.sim import SimState

LAB_DIR = Path(os.environ.get("LAB_DIR", "runs/lab"))
DECIDE_TIMEOUT_S = float(os.environ.get("LAB_DECIDE_TIMEOUT_S", "600"))


class FileBrain:
    """The file-bridge policy backend (the MANUAL path, agent-driven)."""

    def __init__(self, ship_id: str, prompt_path: Path) -> None:
        self.ship_id = ship_id
        self.obs_path = LAB_DIR / ship_id / "observation.json"
        self.dec_path = LAB_DIR / ship_id / "decision.json"
        self.obs_path.parent.mkdir(parents=True, exist_ok=True)
        self.prompt_path = prompt_path
        self.served = 0
        self.answered = 0

    def write_observation(self, obs: dict) -> None:
        self.obs_path.write_text(
            json.dumps(obs, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        self.served += 1

    def read_decision(self, timeout_s: float = DECIDE_TIMEOUT_S) -> dict | None:
        """Poll the decision file until it changes (or timeout -> None)."""
        stamp0 = self.dec_path.stat().st_mtime if self.dec_path.exists() else 0.0
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.dec_path.exists():
                if self.dec_path.stat().st_mtime > stamp0:
                    try:
                        raw = json.loads(
                            self.dec_path.read_text(encoding="utf-8")
                        )
                    except json.JSONDecodeError:
                        continue
                    if isinstance(raw, dict) and raw.get("ship_id") == self.ship_id:
                        self.answered += 1
                        return raw
            time.sleep(0.5)
        return None


class ScriptedSmokeBrain:
    """A deterministic smoke brain: refuel discipline, then a hop.

    NOT intelligence -- a mechanics probe: it exercises refine/depot/
    travel through the FULL protocol path (envelope validation,
    dispatch, last_result feedback) so the lab's plumbing is proven
    before real agent brains are attached.
    """

    def __init__(self, ship_id: str) -> None:
        self.ship_id = ship_id
        self.cycle = 0

    def write_observation(self, obs: dict) -> None:
        self.obs = obs  # the smoke brain answers in-memory

    def read_decision(self, timeout_s: float = 0.0) -> dict | None:
        self.cycle += 1
        obs = getattr(self, "obs", {})
        ship = obs.get("ship", {})
        # 1) top up the tank from the local depot if there is one
        if ship.get("state") == "LANDED" and ship.get("depot_kg", 0) > 1000:
            if ship.get("fuel_kg", 0) < 0.9 * ship.get("fuel_cap_kg", 1):
                return self._env("load_depot")
        # 2) surface ISRU: refine ore -> propellant while landed
        if ship.get("state") == "LANDED":
            return self._env("refine_propellant")
        # 3) on orbit with a full-ish tank: take the cheapest affordable hop
        if ship.get("state") == "ORBITING" and self.cycle >= 4:
            targets = obs.get("targets", [])
            affordable = [
                t for t in targets
                if t.get("affordable") and t.get("planet_id")
                != ship.get("planet_id")
            ]
            if affordable:
                best = min(affordable, key=lambda t: t.get("fuel_kg", 1e18))
                return self._env("travel_to_planet", planet_id=best["planet_id"])
        return self._env(None)

    def _env(self, atype: str | None, **args) -> dict:
        action = {"type": atype} if atype else None
        if action and args:
            action.update(args)
        # N25 (gap 5): a CORRECT external brain echoes the observation's
        # lab_cycle back -- the smoke brain models one, so the freshness
        # check runs in the smoke path too (and proves the happy path).
        echo = getattr(self, "obs", {}).get("lab_cycle")
        env = {
            "protocol": 1,
            "ship_id": self.ship_id,
            "thoughts": [
                {"kind": "plan", "text": f"дымовой цикл {self.cycle}: {atype}"}
            ],
            "action": action,
        }
        if echo is not None:
            env["lab_cycle"] = echo
        return env


def stamp_cycle(obs: dict, cycle: int) -> dict:
    """N25 (gap 5): the bridge cycle number in the observation package.

    The lab numbers its decision cycles (0 = the pre-loop package); the
    external brain compares the number with its own count to tell a FRESH
    observation from a stale file (the host writes them sequentially).
    """
    obs["lab_cycle"] = int(cycle)
    return obs


def stale_decision(envelope: dict, served_cycle: int) -> bool:
    """N25 (gap 5): the freshness check on the brain's answer.

    A brain that echoes the observation's lab_cycle can be verified: a
    mismatched echo means the answer was made on an OLDER observation
    (the sequential file bridge can serve a slow brain the previous
    cycle's file -- the night-24 pilots caught it twice). Such a decision
    is NOT executed. A missing echo is the pre-N25 format: executed as
    before (additive). A malformed echo cannot be proven fresh: stale.
    """
    echo = (envelope or {}).get("lab_cycle")
    if echo is None:
        return False
    try:
        return int(echo) != int(served_cycle)
    except (TypeError, ValueError):
        return True


def build_fleet(sim: SimState, n: int) -> list[str]:
    """N pilot ships (is_bot=False) spread over the anchor system."""
    anchor = sim.best_planet_of("sol")
    ids = []
    for i in range(n):
        sid = f"agent-{i + 1:02d}"
        sim.spawn_ship(sid, "sol", anchor.id, is_bot=False)
        ids.append(sid)
    return ids


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("host", "smoke"))
    ap.add_argument("--ships", type=int, default=3)
    ap.add_argument("--cycles", type=int, default=4)
    ap.add_argument("--stride", type=int, default=1440,
                    help="sim ticks between decision cycles (default 1 sol)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--state", default=None,
                    help="lab pickle to resume (runs/lab/state.pkl)")
    args = ap.parse_args()

    LAB_DIR.mkdir(parents=True, exist_ok=True)
    brains = {}
    state_path = Path(args.state) if args.state else LAB_DIR / "state.pkl"
    if args.mode == "host" and state_path.exists():
        import pickle

        with open(state_path, "rb") as f:
            sim = pickle.load(f)
        print(f"resumed {state_path} at tick {sim.tick}")
    else:
        sim = SimState.create(seed=args.seed)
    ships = list(sim.ships.keys()) or build_fleet(sim, args.ships)
    if not sim.ships:
        ships = build_fleet(sim, args.ships)

    if args.mode == "smoke":
        brains = {sid: ScriptedSmokeBrain(sid) for sid in ships}
    else:
        brains = {
            sid: FileBrain(sid, LAB_DIR / sid / "prompt.txt") for sid in ships
        }
        # the paste-ready prompt package for every brain (compact variant
        # unless LAB_PROMPT=full)
        from vnp_sim.ai.manual import build_prompt_package, load_system_prompt

        prompt = load_system_prompt(variant=os.environ.get("LAB_PROMPT", "full"))
        for sid in ships:
            brain = brains[sid]
            obs = build_observation(sim, sim.ships[sid])
            stamp_cycle(obs, 0)  # N25 (gap 5): the pre-loop package = cycle 0
            brain.prompt_path.write_text(
                build_prompt_package(prompt, obs), encoding="utf-8"
            )
            brain.write_observation(obs)

    log: list[dict] = []
    silent = 0
    executed = 0
    stale = 0
    for cycle in range(1, args.cycles + 1):
        if args.stride:
            sim.step(args.stride)
        print(f"[cycle {cycle}] tick={sim.tick} years={sim.tick/525600:.2f}")
        for sid in ships:
            ship = sim.ships.get(sid)
            if ship is None:
                continue  # honest death: the brain of a dead ship is silent
            obs = build_observation(sim, ship)
            stamp_cycle(obs, cycle)  # N25 (gap 5): the bridge cycle number
            brain = brains[sid]
            brain.write_observation(obs)
            envelope = brain.read_decision()
            if envelope is None:
                silent += 1
                print(f"  {sid}: silence (no decision file) -- hold course")
                continue
            if stale_decision(envelope, cycle):
                stale += 1
                print(
                    f"  {sid}: STALE decision (lab_cycle "
                    f"{envelope.get('lab_cycle')!r} != {cycle}) -- hold course"
                )
                log.append({
                    "cycle": cycle, "ship": sid,
                    "stale_echo": envelope.get("lab_cycle"),
                })
                continue
            try:
                parsed = parse_envelope(envelope, ship_id=sid)
            except ValueError as exc:
                print(f"  {sid}: PROTOCOL BREACH: {exc}")
                log.append({"cycle": cycle, "ship": sid, "breach": str(exc)})
                continue
            action = parsed["action"]
            atype = (action or {}).get("type")
            if action is None:
                # N25 (found while wiring lab_cycle): action=null is the
                # protocol's LEGAL hold-course marker (§58.3.2) -- it must
                # not reach dispatch_bot_action (the dispatcher would log
                # a fake BOT_ERROR "bad action" into the kernel's event
                # ledger). The gateway guards with `if action:`; so does
                # the lab now. The decision is still logged honestly.
                print(f"  {sid} -> hold course (action=null)")
                log.append({
                    "cycle": cycle, "ship": sid, "action": None,
                    "verdict": None, "clock": obs.get("clock", {}),
                })
                continue
            sim.dispatch_bot_action(sid, action)
            executed += 1
            print(f"  {sid} -> {atype} | last_result={ship.last_result!r}")
            log.append({
                "cycle": cycle, "ship": sid, "action": atype,
                "verdict": ship.last_result,
                "clock": obs.get("clock", {}),
            })

    import pickle

    with open(state_path, "wb") as f:
        pickle.dump(sim, f)
    report = {
        "tick": sim.tick,
        "years": round(sim.tick / 525600, 3),
        "ships_alive": len(sim.ships),
        "executed": executed,
        "silent_cycles": silent,
        "stale_decisions": stale,
        "decisions": log,
    }
    (LAB_DIR / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "decisions"},
                     ensure_ascii=False))
    print(f"state saved -> {state_path}")
    print(f"report -> {LAB_DIR / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
