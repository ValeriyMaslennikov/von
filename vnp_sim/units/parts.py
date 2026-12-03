"""Unit body parts with per-part wear (PLAN.md P2-T01; spec 4.3, 11.2).

Parts catalog stub until P3-T01. Each part accumulates damage D(t) per spec 4.3
(D(t+dt) = D(t) + k(T, sigma, omega) dt); wear in [0, 1] and wear >= 1 means the
part has FAILED (integrity 0). Hidden-defect record fields are DATA ONLY here —
insertion mechanics arrive with P3-T05b ("fields now, mechanics later").

Only the world package mutates parts (invariant I-1); brains see integrity
through snapshots and must plan around failures.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

# MVP body parts (spec 4.3 ComponentState, reduced; P3-T01 grows this).
# PHYS stage 3 (§6): the drive is a real part now -- hop burns accumulate
# engine wear (resource) and hot-soak wear, and a failed engine grounds the
# craft (no interplanetary hops until repair arrives with PHYS stage 6).
PART_NAMES = ("chassis", "engine", "drill", "manipulator", "power", "compute")

# Part -> which capability it gates (checked by the world, not by agents).
CRITICAL_PARTS = ("power", "compute")  # failure of these = death (spec 10.3)


class PartState(BaseModel):
    """Frozen per-part record; the world replaces it via model_copy on wear."""

    model_config = ConfigDict(frozen=True)

    name: str
    wear: float = 0.0  # accumulated damage, 1.0 = failed
    failed: bool = False  # set once when wear crosses 1.0 (event emitted once)
    # Hidden-defect record (DATA ONLY in Phase 2; fires in P3-T05b, spec 4.3):
    defect_prob: float = 0.0
    inserted_defect: bool = False
    origin_generation: int = 0
