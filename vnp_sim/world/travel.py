"""Class-C interstellar transfer stubs (PLAN.md P1-T03; spec 2.2, 11.3, 22).

The MVP freezes interstellar transfer, orbital ops and landing to class-C stubs
(invariant I-7): a scripted arrival event sequence replaces real mechanics. The
stub emits the same events the future physical model will emit, so nothing
upstream depends on the stub being a stub. Replaceable wholesale at Phase 8+
without touching the pipeline.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vnp_sim.world.state import WorldState


def arrival_sequence(world: WorldState) -> list[dict[str, Any]]:
    """Scripted arrival: system reached -> orbit -> landing site picked -> landed."""
    site = world.landing_site
    return [
        {"event": "ARRIVAL_AT_SYSTEM", "system": "mvp-star-system-1"},
        {
            "event": "ORBIT_INSERTION",
            "orbit": "low",
            "note": "class-C stub (spec 11.3) - no orbital mechanics in MVP",
        },
        {"event": "LANDING_SITE_SELECTED", "site": [site[0], site[1]]},
        {"event": "LANDING_COMPLETED", "site": [site[0], site[1]]},
    ]
