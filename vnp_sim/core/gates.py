"""Cross-layer feature gates (night 66, GEO-8).

The VON_CAUSAL_GEO flag is read by BOTH the world layer (catalog/state/
sim -- the derived construction) and the engineering layer
(refinery.books_active -- the composition books' predicate), but the
layer contract (phase_plan_1_3.md P1 rules, enforced by
tests/test_layer_contracts.py) forbids engineering -> world imports.
The flag therefore lives HERE, in core -- the one layer every package
may import -- as the SINGLE canonical binding.

Module-level like refinery.TYPED_MINING (the established flip
convention); readers access it LAZILY (``gates.CAUSAL_GEO`` at call
time, never ``from ... import CAUSAL_GEO``) so the tests' monkeypatch
pattern keeps working.
"""

from __future__ import annotations

import os

#: TZ PART XX 57.1/58: ONE gate = ONE consistent world. Open ->
#: the causal chemistry/fertility, the DERIVED P1-T05 grid, the
#: always-on composition books. Closed (the default) -> every legacy
#: stream, byte and anchor untouched.
CAUSAL_GEO: bool = os.environ.get("VON_CAUSAL_GEO", "0") == "1"
