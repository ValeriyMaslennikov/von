"""Night-69 orchestrator profiling pass: the post-fix landscape.

The REGISTERED next candidate is the evidence MATERIALIZATION in
refresh (dict copies + sort). Relative costs are what matter here;
VON_SURVEY_BRAIN gate-on cost.

Runs the same protocol window as the night-67 evo differential but under
cProfile, dumping the top cumulative functions. Purpose: pin the two
REGISTERED candidates for the remaining ~3x gated-vs-ungated cost
(the O(LOG_CAP) log trim on every append; the ingest_snapshot cost)
BEFORE any owner-gate flip decision. Relative costs are what matters
here; the absolute y/s window is re-run on a quiet box after the corpus.

Usage: VON_SURVEY_BRAIN=1 .venv/bin/python scripts/n69_profile.py
"""

from __future__ import annotations

import cProfile
import io
import os
import pstats
import sys

# must be set before vnp_sim import
os.environ["VON_SURVEY_BRAIN"] = "1"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))

import evo_headless  # the established window harness

WALL_S = float(os.environ.get("N69_PROF_WALL_S", "150"))

prof = cProfile.Profile()
prof.enable()
rc = evo_headless.main()
prof.disable()

s = io.StringIO()
ps = pstats.Stats(prof, stream=s).sort_stats("cumulative")
ps.print_stats(28)
out = os.environ.get("N69_PROF_OUT", "/home/z/my-project/scripts_n69_profile.log")
with open(out, "w") as f:
    f.write(f"evo_headless rc={rc} wall={WALL_S}s VON_SURVEY_BRAIN=1\n")
    f.write(s.getvalue())
print(f"rc={rc}; profile -> {out}")
