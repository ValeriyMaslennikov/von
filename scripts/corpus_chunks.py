"""The FULL-CORPUS runner -- the 8-chunk acceptance battery (the
multi-shift discipline: one full run per large batch, canon 26.4).

Splits the test corpus (tests/test_*.py, conftest excluded) into 8
chunks by file count, runs each chunk as a SEPARATE pytest process
(the chunk isolation catches cross-file import side effects -- the
night-68 WARP_MAX_DECIDE_ROUNDS leak precedent), and reports one rc per
chunk. Exit code 0 iff every chunk rc=0 and no failures.

Usage:
    python scripts/corpus_chunks.py            # prints the per-chunk table
    python scripts/corpus_chunks.py > log 2>&1 # the acceptance log
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

N_CHUNKS = 8
PY = sys.executable


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    files = sorted((root / "tests").glob("test_*.py"))
    if not files:
        print("no test files found")
        return 2
    chunks = [files[i::N_CHUNKS] for i in range(N_CHUNKS)]
    fail = 0
    for k, chunk in enumerate(chunks, 1):
        rel = [str(f.relative_to(root)) for f in chunk]
        proc = subprocess.run(
            [PY, "-m", "pytest", "-q", *rel],
            cwd=root, capture_output=True, text=True)
        tail = (proc.stdout or "").strip().splitlines()
        last = tail[-1] if tail else ""
        print(f"chunk {k}: {len(chunk)} files, rc={proc.returncode}, "
              f"{last[:110]}", flush=True)
        if proc.returncode != 0:
            fail += 1
    total = sum(len(c) for c in chunks)
    print(f"CORPUS: {total} files, {N_CHUNKS} chunks, "
          f"failed_chunks={fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
