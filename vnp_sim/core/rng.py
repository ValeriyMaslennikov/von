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


def generator(seed: int) -> np.random.Generator:
    """Standalone seeded generator (the ONLY factory allowed outside this module).

    Used by consumers that need their own Generator instance (e.g. bot pilots)
    rather than a shared named stream — still flows through this module, so the
    CI gate (no `numpy.random` elsewhere) keeps invariant I-3 enforceable.
    """
    return np.random.default_rng(int(seed))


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

    # --- Save/load (P1-T04: resume must reproduce exact stream positions) ---
    def to_state(self) -> dict[str, dict]:
        """Export full stream positions (JSON-safe ints) for world save files."""
        out: dict[str, dict] = {}
        # GEO-4 (night 62): the episode seed rides the save as the reserved
        # "_episode_seed" key. from_state historically rebuilt the registry
        # with seed 0 -- the restored STREAMS replayed exactly, but any
        # stream FIRST created after a load derived from seed 0 (a latent
        # replay divergence the sensing windows exposed: their fields
        # derive from the registry's own episode seed). Additive: pre-GEO-4
        # saves carry no key and load exactly as before.
        out["_episode_seed"] = {"seed": int(self._episode_seed)}
        for stream, gen in self._generators.items():
            state = gen.bit_generator.state
            out[stream] = {
                "bit_generator": str(state["bit_generator"]),
                "state": {k: int(v) for k, v in state["state"].items()},
                "has_uint32": int(state.get("has_uint32", 0)),
                "uinteger": int(state.get("uinteger", 0)),
            }
        return out

    @classmethod
    def from_state(cls, state: dict[str, dict]) -> RngRegistry:
        """Restore a registry with exact stream positions (replay-identical).

        GEO-4 (night 62): the reserved "_episode_seed" key (when present)
        restores the registry's OWN seed so streams first created after a
        load derive exactly as they would have pre-save. Pre-GEO-4 saves
        carry no key and keep the historical seed-0 behavior.
        """
        seed_rec = state.get("_episode_seed")
        seed = int(seed_rec["seed"]) if isinstance(seed_rec, dict) else 0
        registry = cls(seed)
        for stream, bit_state in state.items():
            if stream == "_episode_seed" or not isinstance(bit_state, dict):
                continue
            gen = np.random.default_rng(0)
            gen.bit_generator.state = bit_state
            registry._generators[stream] = gen
        return registry
