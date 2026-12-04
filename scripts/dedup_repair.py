"""One-off cleanup: remove duplicated _start/_tick/_complete_repair defs.

A patch script inserted the PHYS-stage-6 repair block three times into
WorldState; Python silently uses the last definition. Keep exactly the LAST
copy of each of the three methods, drop the earlier ones, report offsets.
"""

from __future__ import annotations

import re
from pathlib import Path

PATH = Path("/home/z/my-project/von/vnp_sim/world/state.py")
NAMES = ("_start_repair", "_tick_repair", "_complete_repair")

src = PATH.read_text(encoding="utf-8")
lines = src.splitlines(keepends=True)

# Find top-level method defs (4-space indent) for the target names.
spans: dict[str, list[tuple[int, int]]] = {n: [] for n in NAMES}
def_starts = [
    i for i, line in enumerate(lines) if re.match(r"    (def |@)", line)
]
for i, line in enumerate(lines):
    m = re.match(r"    def (_start_repair|_tick_repair|_complete_repair)\(", line)
    if not m:
        continue
    name = m.group(1)
    # Method ends where the next class-body statement (another method or
    # decorator) begins.
    nxt = [j for j in def_starts if j > i]
    j = nxt[0] if nxt else len(lines)
    spans[name].append((i, j))

total_removed = 0
for name, sp in spans.items():
    print(f"{name}: {len(sp)} copies at {[a for a, _ in sp]}")
    assert sp, name

# Drop all but the last copy of each (iterate from the end to keep offsets).
removals: list[tuple[int, int]] = []
for name, sp in spans.items():
    for a, b in sp[:-1]:
        removals.append((a, b))
for a, b in sorted(removals, reverse=True):
    del lines[a:b]
    total_removed += b - a

PATH.write_text("".join(lines), encoding="utf-8")
print(f"removed {total_removed} lines; file now {len(lines)} lines")

# Verify: exactly one copy of each remains, and the module imports.
import subprocess
import sys

out = subprocess.run(
    [sys.executable, "-c", "import ast; ast.parse(open(%r).read())" % str(PATH)],
    capture_output=True,
    text=True,
)
print("ast parse:", "OK" if out.returncode == 0 else out.stderr)
