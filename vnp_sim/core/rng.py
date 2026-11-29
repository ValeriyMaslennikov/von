"""Seeded RNG registry — the ONLY module allowed to touch numpy.random.

Implements PLAN.md section 4.2 (`rng("mining", episode_seed)`) and invariant
I-3: all randomness flows through named streams derived from the episode seed,
so the same seed reproduces byte-identical event logs (CI-enforced by
tests/test_no_random_outside_rng.py).

Stream derivation is SHA-256-based and therefore machine-independent and
version-stable; changing it breaks replay determinism of every saved run.
"""

from __future__ import annotations

import hashlib

import numpy as np


def stream_seed(episode_seed: int, stream: str) -> int:
    """Derive a stable 64-bit seed for a named RNG stream.

    Stability contract: the derivation MUST NOT change after runs are recorded
    (invariant I-3); any change requires an explicit corpus-version ticket.
    """
    digest = hashlib.sha256(f"vnp-rng:{episode_seed}:{stream}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


class RngRegistry:
    """Named-stream seeded RNG registry (PLAN.md section 4.2).

    Consumers draw from a named stream, e.g. `rngs.get("mining").random()`.
    Streams are cached per registry instance; two registries with the same
    episode seed produce identical sequences for the same stream names.
    """

    def __init__(self, episode_seed: int) -> None:
        self._episode_seed = int(episode_seed)
        self._generators: dict[str, np.random.Generator] = {}

    @property
    def episode_seed(self) -> int:
        return self._episode_seed

    def get(self, stream: str) -> np.random.Generator:
        """Return the (cached) generator for a named stream."""
        if stream not in self._generators:
            seed = stream_seed(self._episode_seed, stream)
            self._generators[stream] = np.random.default_rng(seed)
        return self._generators[stream]
