"""Probe genomes: inheritable ship design + behaviour, mutated per generation
(EVO-V1, owner directive 2026-12-01).

A von Neumann fleet is only interesting if generation N+1 differs from N. The
v3 build made an exact copy (`build_child` cloned the parent), so the fleet
drifted nowhere. Here every probe carries a GENOME — the blueprints it will
print into its children — and a child is born from a MUTATED copy of it.

Two halves, both heritable and both visible to the pilot bot:

  hardware  engine family, stage count, dry mass, fuel fraction, cargo fraction
  behaviour traits: boldness, drive, patience, curiosity (0..1)

Hardware mutations are bounded by a TECHNOLOGY LEVEL the fleet unlocks as it
spreads (see `tech_level`): a probe cannot imagine a drive its Factories have
never refined. That is what makes "modify offspring within current
technologies" (owner's words) a rule instead of a wish.

Fitness is measured, not assumed: stars reached, systems colonised, hops
flown, propellant still in the tank, generations descended. The fittest genome
is what the next wave of mutation should copy, and it is exported through the
bot API so an external agent can run its own selection on it.

Determinism: mutation draws only from the ship's own Rng stream
(`bot:<ship_id>`), so replays are bit-identical.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any

from vnp_sim.universe.propulsion import (
    DEFAULT_ENGINE,
    ENGINES,
    FUEL_CAP_KG,
    HOLD_CAP_KG,
    SHIP_DRY_KG,
    engine,
)

# --- Bounds of the design space (class-B: plausible, not optimized) ---
STAGES_MIN, STAGES_MAX = 1, 5
DRY_MIN, DRY_MAX = 380.0, 1_400.0  # kg: a lean scout vs a heavy hauler
FUEL_FRAC_MIN, FUEL_FRAC_MAX = 0.35, 1.6  # x FUEL_CAP_KG
HOLD_FRAC_MIN, HOLD_FRAC_MAX = 0.35, 2.0  # x HOLD_CAP_KG
BUILD_COST_BASE_KG = 240.0  # ore needed to print the seed bus

TRAIT_KEYS = ("boldness", "drive", "patience", "curiosity")
TRAIT_MUTATION_SIGMA = 0.12
HARDWARE_MUTATION_SIGMA = 0.10


@dataclass(frozen=True)
class Genome:
    """Everything inherited by a child probe."""

    engine_name: str = DEFAULT_ENGINE
    stages: int = 1
    dry_kg: float = SHIP_DRY_KG
    fuel_frac: float = 1.0
    hold_frac: float = 1.0
    traits: dict[str, float] = field(default_factory=dict)

    # ---------------- derived design ----------------
    @property
    def ue_kms(self) -> float:
        return engine(self.engine_name).ue_kms

    @property
    def thrust_kn(self) -> float:
        return engine(self.engine_name).thrust_kn

    @property
    def fuel_cap_kg(self) -> float:
        return FUEL_CAP_KG * self.fuel_frac

    @property
    def hold_cap_kg(self) -> float:
        return HOLD_CAP_KG * self.hold_frac

    @property
    def build_cost_kg(self) -> float:
        """Printing a child costs mass proportional to its dry bus."""
        return BUILD_COST_BASE_KG * (self.dry_kg / SHIP_DRY_KG)

    @property
    def tier(self) -> int:
        return engine(self.engine_name).tier

    def trait(self, name: str, default: float = 0.5) -> float:
        return float(self.traits.get(name, default))

    def as_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine_name,
            "stages": self.stages,
            "dry_kg": round(self.dry_kg, 1),
            "fuel_cap_kg": round(self.fuel_cap_kg, 1),
            "hold_cap_kg": round(self.hold_cap_kg, 1),
            "exhaust_velocity_kms": round(self.ue_kms, 1),
            "thrust_kn": round(self.thrust_kn, 1),
            "tier": self.tier,
            "traits": {k: round(v, 3) for k, v in sorted(self.traits.items())},
        }

    # ---------------- evolution ----------------
    @staticmethod
    def seed_genome() -> Genome:
        """Generation 1: exactly the v3 probe (keeps the physics tests true)."""
        return Genome(
            engine_name=DEFAULT_ENGINE,
            stages=1,
            dry_kg=SHIP_DRY_KG,
            fuel_frac=1.0,
            hold_frac=1.0,
            traits={
                "boldness": 0.5,
                "drive": 0.5,
                "patience": 0.5,
                "curiosity": 0.5,
            },
        )

    def mutate(self, rng: Any, tech: int) -> Genome:
        """Child genome: jitter hardware, drift traits, maybe change the drive.

        `rng` is the ship's DeterministicRng (stdlib-random-like API), so this
        stays replayable. `tech` caps which engine family is reachable.
        """
        name = self.engine_name
        # Engine swap: one tier up or down, bounded by the unlocked level.
        roll = rng.random()
        if roll < 0.30:
            order = sorted(ENGINES.values(), key=lambda e: e.tier)
            idx = next((i for i, e in enumerate(order) if e.name == name), 2)
            step = 1 if rng.random() < 0.6 else -1
            idx = max(0, min(len(order) - 1, idx + step))
            candidate = order[idx]
            if candidate.tier <= tech:
                name = candidate.name

        stages = int(
            max(STAGES_MIN, min(STAGES_MAX, self.stages + (1 if rng.random() < 0.28 else 0)))
        )
        dry = self._jitter(rng, self.dry_kg, HARDWARE_MUTATION_SIGMA, DRY_MIN, DRY_MAX)
        fuel = self._jitter(
            rng, self.fuel_frac, HARDWARE_MUTATION_SIGMA, FUEL_FRAC_MIN, FUEL_FRAC_MAX
        )
        hold = self._jitter(
            rng, self.hold_frac, HARDWARE_MUTATION_SIGMA, HOLD_FRAC_MIN, HOLD_FRAC_MAX
        )
        traits = dict(self.traits)
        for k in TRAIT_KEYS:
            base = float(traits.get(k, 0.5))
            traits[k] = round(
                min(1.0, max(0.0, base + rng.uniform(-TRAIT_MUTATION_SIGMA, TRAIT_MUTATION_SIGMA))),
                4,
            )
        return replace(self, engine_name=name, stages=stages, dry_kg=dry,
                       fuel_frac=fuel, hold_frac=hold, traits=traits)

    def clamp_to_tech(self, tech: int) -> Genome:
        """Never let a genome claim a drive the fleet cannot build yet."""
        if engine(self.engine_name).tier > tech:
            best = max(
                (e for e in ENGINES.values() if e.tier <= tech),
                key=lambda e: e.tier,
                default=ENGINES[DEFAULT_ENGINE],
            )
            return replace(self, engine_name=best.name)
        return self

    @staticmethod
    def _jitter(rng: Any, value: float, sigma: float, lo: float, hi: float) -> float:
        delta = rng.uniform(-sigma, sigma) * abs(value) if value else rng.uniform(-sigma, sigma)
        return round(min(hi, max(lo, value + delta)), 4)


def tech_level(sim: Any) -> int:
    """Highest engine tier the fleet may build, from what it has actually done.

    Baseline is tier 2: the seed probes were built with Orion-class pulse
    drives by the launching civilisation, so that technology is available from
    generation 1 (and every cheaper tier below it, trivially). Tier 3 (fusion)
    must be *earned*: it needs interstellar industry, which the fleet only
    proves once it has reached a second star or pushed deep down its own
    lineage. This gate is what keeps "modify the offspring within current
    technologies" a rule instead of a wish.
    """
    stars = set()
    gens = 1
    for ship in sim.ships.values():
        stars.add(ship.star_id)
        if ship.state == "TRANSIT" and ship.depart_planet_id and ship.target_planet_id:
            try:
                stars.add(sim.planet(ship.target_planet_id).star_id)
            except KeyError:
                pass
        gens = max(gens, ship.gen)
    if len(stars) >= 3 or gens >= 6:
        return 3
    return 2


def fitness(ship: Any) -> float:
    """Reproductive + exploratory success, used to pick mutation parents.

    Stars reached dominates: a probe that only duplicates inside Sol is not a
    von Neumann fleet, it is a photocopy machine.
    """
    stars = len(getattr(ship, "visited_stars", {ship.star_id}) or {ship.star_id})
    children = int(getattr(ship, "children", 0))
    hops = int(getattr(ship, "hops", 0))
    fuel_left = float(getattr(ship, "fuel_kg", 0.0))
    gen = int(getattr(ship, "gen", 1))
    return (
        10.0 * stars
        + 6.0 * children
        + 1.5 * hops
        + 0.004 * fuel_left
        + 2.0 * gen
    )


def best_genome(sim: Any) -> Genome | None:
    """Genome of the fittest living probe (external agents may select on this)."""
    best: tuple[float, Genome] | None = None
    for ship in sim.ships.values():
        g = getattr(ship, "genome", None)
        if g is None:
            continue
        score = fitness(ship)
        if best is None or score > best[0]:
            best = (score, g)
    return best[1] if best else None


__all__ = [
    "TRAIT_KEYS",
    "Genome",
    "best_genome",
    "fitness",
    "math",
    "tech_level",
]
