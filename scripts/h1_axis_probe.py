#!/usr/bin/env python3
"""N28-C (stage-6 pilot): is the prod_chain axis LIVE for a fleet class?

The H1-pilot campaign (reports/EXP-H1-PILOT.md) found the two arms
byte-identical on every seed. This probe separates "the batch gate flip
does not reach the runtime" (a platform bug) from "the axis is inert for
THIS fleet class" (a design finding). Three short runs of the SAME seed
and horizon:

  A) default (gate off, fresh values, this process);
  B) the batch platform's in-process setattr flip (batch_runs._GATES'
     own path, restored after);
  C) a fresh process with VON_PROD_CHAIN=1 in the environment (the
     intended CLI path).

Verdict table:
  B == C        -> the flip reaches the runtime exactly like the env var;
  A == B == C   -> the axis is INERT for this fleet class (the finding of
                   the night-28 pilot: legacy-uniform RULE-bot fleets
                   never enter the chain-differentiated paths);
  B != A        -> the axis is live and the campaign's identical arms
                   would mean something else entirely.

Run: uv run python scripts/h1_axis_probe.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import os
import subprocess

from batch_runs import run_one

YEARS = 200.0
SEED = 2026


def canon(rec: dict) -> str:
    r = dict(rec)
    r.pop("config", None)  # the only legitimate difference
    return json.dumps(r, sort_keys=True, separators=(",", ":"))


# A) default
rec_a = run_one(SEED, YEARS, {})

# B) the platform's own in-process flip (undo-restored)
import importlib  # noqa: E402

prod = importlib.import_module("vnp_sim.engineering.production")
before = prod.PROD_CHAIN
prod.PROD_CHAIN = True
try:
    rec_b = run_one(SEED, YEARS, {"prod_chain": True})
finally:
    prod.PROD_CHAIN = before
assert prod.PROD_CHAIN == before, "gate flip leaked"

# C) a fresh process with the env gate (the intended CLI path)
env = dict(os.environ)
env["VON_PROD_CHAIN"] = "1"
env.setdefault("VON_SOLAR_LEGACY", "1")
code = (
    "import sys, json; sys.path.insert(0, '.'); "
    "sys.path.insert(0, 'scripts'); "
    "from batch_runs import run_one; "
    "print(json.dumps(run_one(" + str(SEED) + ", " + str(YEARS) + ", {})))"
)
out = subprocess.run([sys.executable, "-c", code], env=env,
                     capture_output=True, text=True,
                     cwd=str(Path(__file__).resolve().parents[1]))
rec_c = json.loads(out.stdout.strip().splitlines()[-1])

a, b, c = canon(rec_a), canon(rec_b), canon(rec_c)
print("A (gate off)            :", a[:96])
print("B (in-process flip on)  :", b[:96])
print("C (fresh env VON_..=1)  :", c[:96])
print("flip reaches runtime (B == C):", b == c)
print("axis inert here (A == B):", a == b)
print("axis inert via env too (A == C):", a == c)
print("rover dispatches A/B/C:",
      rec_a["builds"].get("ROVER_DISPATCHED", 0),
      rec_b["builds"].get("ROVER_DISPATCHED", 0),
      rec_c["builds"].get("ROVER_DISPATCHED", 0))
