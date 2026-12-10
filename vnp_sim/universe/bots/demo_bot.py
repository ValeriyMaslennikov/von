"""Demo bot: a deliberately primitive pilot (to be REPLACED by external bots).

Kept minimal on purpose — it exists so the system demonstrably works (probes
fly Hohmann transfers with launch windows, land on real landing burns, mine,
refuel via ISRU, and build copies) while the real primitive bots are written
by an external agent against docs/BOT_AGENT_BRIEF.md. This file is also the
reference implementation of the Bot contract.

v3.1 economics (the agent brief has the same tables):
- Hohmann hops: dv = dv1+dv2 between circular orbits; fuel = m*(e^(dv/ue)-1).
- Landing costs LOSS_LANDING x v_orbit; ascent costs LOSS_ASCENT x v_orbit.
- The bot estimates every cost from INTEL ALONE (star mass, a_au, radius_km)
  — the sim still re-validates and refuses (last_result) if it is wrong.

Strategy (deterministic, no rng): land -> mine until the depot covers the
ascent + a refuel margin -> recall -> build a copy when possible -> hop to the
nearest planet whose total trip cost fits the tank.
"""

from __future__ import annotations

import math
from typing import Any

DEPOT_TARGET_KG = 300_000.0  # one ascent + ISRU margin on an Earth-class body
BUILD_LOSS = 1.25  # published world rule: child = component sum x production loss
FLEET_LIMIT = 1000  # owner directive 2026-12-10: resource-bound ceiling, not policy
DEFAULT_DRY_KG = 120_000.0  # published world rule: the >=100 t probe class
HOLD_CAP_KG = 200_000.0

# Physics constants mirrored from the brief (bots may hardcode these: they
# are part of the published world rules, not secrets).
G_MS2 = 6.674e-11
SOLAR_MASS_KG = 1.989e30
AU_M = 1.495978707e11
PLANET_DENSITY_KG_M3 = 5500.0
ORBIT_ALT_M = 500_000.0
UE_MS = 40_000.0  # nuclear-pulse exhaust velocity
LOSS_LANDING = 1.0
LOSS_ASCENT = 1.3


def _fuel_for(dry_kg: float, dv_ms: float, stages: int = 1) -> float:
    """Tsiolkovsky fuel for the ship AS DESIGNED (published world rule).

    stages == 1 is the textbook equation; a staged stack sheds spent modules
    (each stage burns fuel/n and drops dry/n of structure), so the same ticket
    costs LESS propellant. The demo pilot plans with its own blueprint's stage
    count -- the sim re-validates and charges the same formula.
    """
    if stages <= 1:
        return dry_kg * (math.expm1(dv_ms / UE_MS))
    # The SEQUENTIAL staged model the sim flies (PHYS stage 4): a stage
    # burns its propellant share on the CURRENT stack, and only then sheds
    # its structure -- jettison never enters the rocket equation.
    n = float(stages)
    lo, hi = 0.0, max(1.0, dry_kg) * 10.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        per_fuel = mid / n
        per_struct = dry_kg / n
        mass = dry_kg + mid
        total = 0.0
        for _j in range(stages - 1):
            total += UE_MS * math.log(mass / (mass - per_fuel))
            mass -= per_fuel + per_struct
        total += UE_MS * math.log(mass / (mass - per_fuel))
        if total < dv_ms:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _v_orbit_ms(radius_km: float) -> float:
    r_m = radius_km * 1000.0
    m = (4.0 / 3.0) * math.pi * r_m**3 * PLANET_DENSITY_KG_M3
    return math.sqrt(G_MS2 * m / (r_m + ORBIT_ALT_M))


def _hohmann_dv(a1: float, a2: float, mu: float) -> float:
    r1 = a1 * AU_M
    r2 = a2 * AU_M
    v1 = math.sqrt(mu / r1)
    v2 = math.sqrt(mu / r2)
    dv1 = v1 * abs(1.0 - math.sqrt(2.0 * r2 / (r1 + r2)))
    dv2 = v2 * abs(1.0 - math.sqrt(2.0 * r1 / (r1 + r2)))
    return dv1 + dv2


class Bot:
    """Reference pilot implementing the Bot contract (see the agent brief).

    v4: receives the ship's genome in `__init__` and the full target menu in
    each `decide()` call. The agent may inspect genome traits (boldness, drive)
    to steer decisions. An external agent can also call the sim's apply_design
    to reconfigure the child's blueprint before build.
    """

    def __init__(
        self,
        ship_id: str,
        intel: dict,
        rng: Any,
        genome: dict | None = None,
    ) -> None:
        self.ship_id = ship_id
        self.rng = rng
        self.planets: list[dict] = intel["planets"]
        self.star_mass: dict[str, float] = {
            s["id"]: float(s["mass_solar"]) for s in intel["stars"]
        }
        self.harvested: set[str] = set()
        self.genome = genome or {}  # may be absent on pre-EVO bots
        # The pilot plans with the blueprint it actually flies (stages matter:
        # a staged stack flies cheaper than the textbook single stage). The
        # constructor receives a Genome object (or a dict snapshot, or None).
        self.stages = 1
        stg = getattr(self.genome, "stages", None)
        if stg is None and isinstance(self.genome, dict):
            try:
                stg = self.genome.get("stages", 1)
            except AttributeError:
                stg = 1
        try:
            self.stages = max(1, int(stg or 1))
        except (TypeError, ValueError):
            self.stages = 1

    # -- cost model (from intel alone; the sim re-validates) ----------------
    def hop_fuel(self, p_from: dict, p_to: dict, dry_kg: float) -> float:
        if p_from["star_id"] == p_to["star_id"]:
            mu = G_MS2 * self.star_mass[p_from["star_id"]] * SOLAR_MASS_KG
            dv = _hohmann_dv(float(p_from["a_au"]), float(p_to["a_au"]), mu)
        else:
            dv = 2.0 * (30_000.0 if p_from["star_id"] != p_to["star_id"] else 8_000.0)
        return _fuel_for(dry_kg, dv, self.stages)

    def landing_fuel(self, planet: dict, dry_kg: float) -> float:
        return _fuel_for(dry_kg, LOSS_LANDING * _v_orbit_ms(float(planet["radius_km"])), self.stages)

    def ascent_fuel(self, planet: dict, dry_kg: float) -> float:
        return _fuel_for(dry_kg, LOSS_ASCENT * _v_orbit_ms(float(planet["radius_km"])), self.stages)

    def _find_planet(self, planet_id: str) -> dict | None:
        for p in self.planets:
            if p["id"] == planet_id:
                return p
        return None

    # -- the decision --------------------------------------------------------
    def decide(self, obs: dict) -> dict | None:
        ship = obs["ship"]
        state = ship["state"]
        here = self._find_planet(ship["planet_id"])
        # The design the pilot flies NOW (the observed blueprint, not a guess):
        # dry mass + stage count come from the genome the sim reports.
        g = obs.get("genome", {})
        try:
            self.stages = max(1, int(g.get("stages", self.stages)))
        except (TypeError, ValueError):
            pass
        dry = float(g.get("dry_kg", DEFAULT_DRY_KG)) + ship["hold_kg"]
        land_here = self.landing_fuel(here, dry) if here else 1e9
        ascend_here = self.ascent_fuel(here, dry) if here else 1e9

        if state == "LANDED":
            # Mine until the depot can BOTH refill the hold AND FILL THE TANK
            # (2026-12-04): tonnage-scale hops cost hundreds of tonnes, so an
            # "ascent-only" surplus is a fuel-poverty loop -- the probe would
            # orbit, build a child, give away 40% of its tank and land again,
            # forever. The depot target is hold + full tank + landing margin.
            tank_short = max(0.0, ship["fuel_cap_kg"] - ship["fuel_kg"])
            need = HOLD_CAP_KG + tank_short + land_here
            if ship["depot_kg"] >= max(DEPOT_TARGET_KG, need):
                return {"type": "recall"}
            return None  # the rover keeps working

        if state != "ORBITING":
            return None  # in transit: nothing to decide

        # A refusal told us the tanks are too dry for the last move: land and
        # mine propellant (ISRU) if the landing burn is still affordable.
        if obs.get("last_result") == "not_enough_fuel":
            if ship["rover_available"] and ship["fuel_kg"] >= land_here:
                return {"type": "deploy"}
            return None  # stranded in orbit: no fuel even to land (a real end)

        # PHASE 7 slice (engineering/quality.py, owner-gated PLANT_QC): the
        # maintenance loop. A build refused with reliability_low means the
        # plant's lot quality no longer clears the R floor -- the honest
        # pilot OVERHAULS the plant (feedstock from the hold) before it
        # retries anything else (a broken plant blocks reproduction, so
        # this outranks even the harvest claim). Gate closed: never fires.
        from vnp_sim.engineering.quality import PLANT_QC

        last = obs.get("last_result") or ""
        if PLANT_QC and "reliability_low" in last:
            return {"type": "overhaul_plant"}

        # Claim an unharvested planet first (resources before travel).
        planet_id = ship["planet_id"]
        if planet_id not in self.harvested and ship["rover_available"]:
            if ship["fuel_kg"] >= land_here:
                self.harvested.add(planet_id)
                return {"type": "deploy"}
            return None  # cannot afford the landing burn: do not strand

        # Nearest hop we can actually reach (keeping the landing burn there).
        best = None
        for target in sorted(
            self.planets, key=lambda p: (abs(p["a_au"] - float(here["a_au"])), p["id"])
        ):
            if target["id"] == planet_id:
                continue
            hop = self.hop_fuel(here, target, dry)
            land = self.landing_fuel(target, dry)
            if ship["fuel_kg"] >= hop + land:
                best = (target, hop + land)
                break

        # Build a copy only if we can still afford the next hop AFTER giving
        # the child its 40% fuel endowment (never strand yourself to breed).
        # The price is the OBSERVED genome's component sum x loss (the sim
        # re-derives it from the child's actual blueprint and refuses if the
        # hold is short).
        build_cost = float(obs.get("genome", {}).get("build_cost_kg", DEFAULT_DRY_KG * BUILD_LOSS))
        can_build = (
            ship["hold_kg"] >= build_cost
            and obs.get("ships_total", 0) < FLEET_LIMIT
        )
        if best is not None and can_build and ship["fuel_kg"] * 0.6 >= best[1]:
            return {"type": "build"}
        if best is not None:
            return {"type": "travel_to_planet", "planet_id": best[0]["id"]}
        if can_build:
            return {"type": "build"}
        # Nothing reachable and nothing to build: go back down and mine
        # propellant for the big hop (probes do not idle when they can dig).
        if ship["rover_available"] and ship["fuel_kg"] >= land_here:
            return {"type": "deploy"}
        return None
