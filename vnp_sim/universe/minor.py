"""PHASE 6 completion: minor bodies -- asteroid belts per star (class-B).

instructions.md §26 PHASE 6 items "малые тела" and "месторождения" at the
interstellar level: not every system's wealth sits on planets. A belt is
seeded ASTROMETRY (public: a telescope resolves a dust band) placed in the
gaps between the star's seeded planets; its mass is real mass -- skimming
DECREMENTS the belt (the same firewall the surface deposits obey).

Interaction is owner-gated VON_SMALL_BODIES (default OFF, the closed gate
is byte-identical): an ORBITING ship may skim belt rock without landing --
belt mining is the LOW delta-v ticket (rendezvous with a rubble pile, not
a gravity well), priced as a small dv per operation against the ship's own
exhaust velocity. No draws: the skim yield is deterministic
(per-op capacity x panel health), the belt budget is a plain float ledger.

Bots do not call the action yet -- wiring opportunistic refuels into the
pilot policy is a separate behavior change that stays with the gate open.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from vnp_sim.core.rng import RngRegistry

# Owner gate (PHASE 6): flip per run via VON_SMALL_BODIES=1.
SMALL_BODIES: bool = os.environ.get("VON_SMALL_BODIES", "0") == "1"

# Belt placement: a gap wide enough to seed a band (a_{i+1} / a_i).
GAP_RATIO_MIN = 1.6
# Mass scale: Ceres is ~9.4e20 kg; a seeded belt is a fraction of that
# (the Solar-System belt sums to ~4% of the Moon -- belts are SPREAD thin).
CERES_MASS_KG = 9.4e20
BELT_MASS_MAX_KG = 0.05 * CERES_MASS_KG

# Skim economics (class-B, per operation):
SKIM_DV_KMS = 0.5  # match velocity with a rubble pile and return
SKIM_KG_PER_OP = 4_000.0  # one pass of the collector per op (healthy panels)
BELT_DEPOSIT_KINDS = ("metal_ore", "silicates", "regolith")


@dataclass(frozen=True)
class MinorBody:
    """One asteroid belt: a public band of small bodies around a star."""

    id: str
    star_id: str
    inner_au: float
    outer_au: float
    mass_kg: float
    resource_rich: float


def generate_minor_bodies(
    rngs: RngRegistry,
    planets_by_star: dict[str, tuple],
) -> dict[str, tuple[MinorBody, ...]]:
    """Seed 0..1 belts per star in the gaps between its planets.

    Deterministic per (episode seed, star) via the registry stream
    "belts:<star>" -- independent of the planets' streams, so the planet
    generation draw order (and every replay) is untouched. A belt's
    resource_rich uses the same seeded family as planets (0.5..1.5).
    """
    out: dict[str, tuple[MinorBody, ...]] = {}
    for star_id, planets in planets_by_star.items():
        rng = rngs.get(f"belts:{star_id}")
        belts: list[MinorBody] = []
        for i in range(len(planets) - 1):
            a_lo, a_hi = planets[i].a_au, planets[i + 1].a_au
            if a_hi / max(a_lo, 1e-6) < GAP_RATIO_MIN:
                continue
            if rng.random() < 0.45:  # not every gap carries a belt
                continue
            inner = round(a_lo + 0.25 * (a_hi - a_lo), 3)
            outer = round(a_lo + 0.75 * (a_hi - a_lo), 3)
            belts.append(
                MinorBody(
                    id=f"{star_id}-belt-{i + 1}",
                    star_id=star_id,
                    inner_au=inner,
                    outer_au=outer,
                    mass_kg=round(
                        float(rng.uniform(0.2, 1.0)) * BELT_MASS_MAX_KG, 0
                    ),
                    resource_rich=round(float(rng.uniform(0.5, 1.5)), 3),
                )
            )
        out[star_id] = tuple(belts)
    return out


__all__ = [
    "BELT_DEPOSIT_KINDS",
    "BELT_MASS_MAX_KG",
    "CERES_MASS_KG",
    "GAP_RATIO_MIN",
    "SKIM_DV_KMS",
    "SKIM_KG_PER_OP",
    "SMALL_BODIES",
    "MinorBody",
    "generate_minor_bodies",
]
