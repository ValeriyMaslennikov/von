"""Demo bot: a deliberately primitive pilot (to be REPLACED by external bots).

Kept minimal on purpose — it exists so the system demonstrably works (ships
fly planet-to-planet on real rocket fuel, mine, and build copies) while the
real primitive bots are written by an external agent against
docs/BOT_AGENT_BRIEF.md. This file is also the reference implementation of the
Bot contract.

Strategy (no cleverness, deterministic, no rng use):
- LANDED -> RECALL once the local depot holds >= 200 kg (ore + ISRU fuel load).
- ORBITING + last feedback "not_enough_fuel" -> DEPLOY (mine propellant first).
- ORBITING with enough hold AND fleet room -> BUILD a copy of ourselves.
- ORBITING at a planet we have not harvested -> DEPLOY the rover.
- Otherwise -> fly to the nearest unharvested planet (same star first, then
  any star; ties broken by id for determinism).
"""

from __future__ import annotations

from typing import Any

DEPOT_TARGET_KG = 200.0
BUILD_COST_KG = 240.0
FLEET_LIMIT = 12


class Bot:
    """Reference pilot implementing the Bot contract (see the agent brief)."""

    def __init__(self, ship_id: str, intel: dict, rng: Any) -> None:
        self.ship_id = ship_id
        self.rng = rng
        self.planets: list[dict] = intel["planets"]
        self.harvested: set[str] = set()

    # -- helpers -------------------------------------------------------------
    def _nearest_unharvested(self, obs: dict) -> dict | None:
        ship = obs["ship"]
        here = self._find_planet(ship["planet_id"])
        if here is None:
            return None
        candidates = [p for p in self.planets if p["id"] not in self.harvested]
        if not candidates:
            # Every planet harvested once: re-visit them (they regenerate slow,
            # but the fleet must keep moving — this is a demo, not a thesis).
            candidates = self.planets
        same_star = [p for p in candidates if p["star_id"] == ship["star_id"]]

        def rank(p: dict) -> tuple[float, str]:
            return (abs(p["a_au"] - here["a_au"]), p["id"])

        pool = same_star or candidates
        pool = sorted(pool, key=rank)
        return pool[0] if pool else None

    def _find_planet(self, planet_id: str) -> dict | None:
        for p in self.planets:
            if p["id"] == planet_id:
                return p
        return None

    # -- the decision --------------------------------------------------------
    def decide(self, obs: dict) -> dict | None:
        ship = obs["ship"]
        state = ship["state"]

        if state == "LANDED":
            if ship["depot_kg"] >= DEPOT_TARGET_KG:
                return {"type": "recall"}
            return None  # the rover keeps working; come back later

        if state != "ORBITING":
            return None  # in transit: nothing to decide

        # The sim refused our last hop because the tanks are dry: go mine.
        if obs.get("last_result") == "not_enough_fuel" and ship["rover_available"]:
            return {"type": "deploy"}

        # Build a copy when we can afford one AND the fleet has room (the sim
        # enforces the cap; ships_total lets us avoid a livelock where a
        # full-hold ship retries `build` forever and never flies).
        if ship["hold_kg"] >= BUILD_COST_KG and obs.get("ships_total", 0) < FLEET_LIMIT:
            return {"type": "build"}

        planet = ship["planet_id"]
        if planet not in self.harvested and ship["rover_available"]:
            self.harvested.add(planet)
            return {"type": "deploy"}

        target = self._nearest_unharvested(obs)
        if target is not None and target["id"] != planet:
            return {"type": "travel_to_planet", "planet_id": target["id"]}
        return None
