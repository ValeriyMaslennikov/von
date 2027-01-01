"""N73 (h1dc1): the SLICE MERGE -- mechanical, records untouched.

The campaign's registered compute cap is 2 cores (prereg SS6/SS7), so each
arm is collected as two paired-parallel 3-seed slices (the N72-A sweep
precedent). Each slice appends its own incremental metrics.jsonl (canon
26.5); this script merges the slices into the arm's canonical
runs/h1dc1/<arm>/metrics.jsonl:

- records are read as JSON lines, sorted by manifest seed (stable);
- each output line is the record re-serialized with json.dumps(..,
  sort_keys=True) -- the SAME serialization the runner itself writes,
  so the merged bytes are identical to a sequential single-process run;
- summary.json is rebuilt with the runner's OWN campaign_summary
  (imported, never re-implemented).

No field of any record is edited. Usage (from the tree root):

    python scripts/h1dc1_merge.py designed A B
    # merges runs/h1dc1/designed_A + runs/h1dc1/designed_B
    # into runs/h1dc1/designed/
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from campaign_runs import campaign_summary


def merge(arm: str, slice_names: list[str]) -> int:
    root = Path("runs/h1dc1")
    records = []
    for s in slice_names:
        p = root / s / "metrics.jsonl"
        text = p.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.strip():
                records.append(json.loads(line))
    records.sort(key=lambda r: r["manifest"]["seed"])
    seen = set()
    for r in records:
        key = (r["manifest"]["arm"], r["manifest"]["seed"])
        if key in seen:
            raise SystemExit(f"duplicate (arm, seed) in slices: {key}")
        seen.add(key)
    out = root / arm
    out.mkdir(parents=True, exist_ok=True)
    with (out / "metrics.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    (out / "summary.json").write_text(
        json.dumps(campaign_summary(records), indent=2, sort_keys=True)
        + "\n", encoding="utf-8")
    print(f"merged {len(records)} records -> runs/h1dc1/{arm}/ "
          f"(seeds {sorted({r['manifest']['seed'] for r in records})})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("usage: h1dc1_merge.py <arm> <sliceA> <sliceB> ...")
    raise SystemExit(merge(sys.argv[1], sys.argv[2:]))
