"""Wrecks: the only afterlife of a dead unit (PLAN.md P2-T05, 4.8; spec 10.3).

Death is irreversible (invariant I-2): the unit becomes a wreck entity holding
its cargo plus the full body mass — mass is never destroyed, only relocated.
Wrecks are salvable: a live unit standing on the tile may propose Salvage; the
world moves mass from the wreck into cargo ("scrap" kind). A wreck with no mass
left is cleared from the world.
"""

from __future__ import annotations

from typing import NamedTuple


class Wreck(NamedTuple):
    """Immutable record; salvage replaces it via _replace(mass_kg=...)."""

    id: int
    unit_id: str
    x: int
    y: int
    mass_kg: float
    died_tick: int
    cause: str
