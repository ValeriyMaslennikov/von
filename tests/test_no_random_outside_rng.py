"""CI gate: no random APIs outside core/rng.py (invariant I-3, PLAN.md section 6).

Scans every module of the vnp_sim package (the simulator; tests may use their
own tooling) for direct use of random APIs. The only permitted home for
randomness is vnp_sim/core/rng.py — everything else must draw from the
RngRegistry.
"""

import re
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "vnp_sim"
ALLOWED = PKG / "core" / "rng.py"

PATTERNS = [
    re.compile(r"\bimport\s+random\b"),
    re.compile(r"\bfrom\s+random\s+import\b"),
    re.compile(r"\bnp\.random\."),
    re.compile(r"\bnumpy\.random\b"),
    re.compile(r"\brandom\.\w+\("),
]


def test_no_random_outside_rng_registry() -> None:
    offenders: list[str] = []
    for path in sorted(PKG.rglob("*.py")):
        if path.resolve() == ALLOWED.resolve():
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in PATTERNS:
            for match in pattern.finditer(text):
                offenders.append(f"{path.relative_to(PKG)}: {match.group(0)!r}")
    assert not offenders, (
        "random API used outside core/rng.py (invariant I-3 — use RngRegistry): "
        + "; ".join(offenders)
    )
