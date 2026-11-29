"""P0 empty-world stub (PLAN.md 4.3; superseded by the P1-T04 WorldState).

Truth lives in exactly one place: WorldState (invariant I-1). This Phase-0
stub carries only the logical tick and one seeded placeholder observable
(`solar_flux`, drawn from the "environment" RNG stream) so that the full
event pipeline — engine -> bus -> JSONL corpus — is verifiably deterministic
before Phase 1 builds the real planet (heightmap, deposits, day/night and
thermal cycles: P1-T01, P1-T02, P1-T06).
"""

from __future__ import annotations

from typing import ClassVar

from vnp_sim.core.rng import RngRegistry


class WorldState:
    """Mutable world truth; units never hold world state (PLAN.md 4.3)."""

    scenario_id: ClassVar[str] = "p0-empty-world"

    def __init__(self) -> None:
        self._tick: int = 0
        self._solar_flux: float = 0.0

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def solar_flux(self) -> float:
        """Placeholder observable; replaced by the P1-T06 environment cycle."""
        return self._solar_flux

    def advance(self, tick: int, rngs: RngRegistry) -> None:
        """Advance truth by one tick. Only `sim/world/` may mutate this state."""
        self._tick = tick
        self._solar_flux = float(rngs.get("environment").random())
