"""Ship, class-C interstellar travel, multi-scale SimState (ASTRO A-T02/T03).

Physics of travel (spec 2.2, class-C "no details" per owner decision 16): a
brachistochrone transfer — accelerate half the way at constant proper thrust,
flip, decelerate. Real formulas, no trajectory integration, no propellant
bookkeeping yet:
    duration = 2*sqrt(d/a);  v_max = sqrt(a*d);  work = m*a*d (both burns).

Time model (spec 8.1, 22): interstellar transit is an event with a computed
duration. The global clock keeps ticking at 1 tick = 1 minute; while the ship
is IN_TRANSIT the gateway advances the clock in warp strides (surfaces are
frozen — nobody is on them, decision 16), so an in-flight phase is REAL sim
time passing (planets orbit visibly fast), not a display animation.

Surfaces: the P1/P2 WorldState, generated lazily per planet from
(episode_seed, planet_id) and frozen when unfocused. Resources stay on the
planet where they were mined; the ship hold is a separate mass pool (v1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.universe.catalog import (
    TICKS_PER_YEAR,
    Planet,
    Star,
    best_planet,
    build_universe,
    distance_ly,
)

# --- Ship + travel constants (class-C, spec 2.2) ---
SHIP_ID = "vnp-01"
SHIP_DRY_MASS_KG = 5000.0
ACCEL_MS2 = 9.81  # 1 g boost (departure and arrival burns)
LIGHT_YEAR_M = 9.4607e15
SPEED_OF_LIGHT_MS = 2.9979e8
YEAR_S = 3600.0 * 24.0 * 365.25
# Boost-cruise-boost profile: a pure 1 g brachistochrone would exceed c for
# multi-light-year hops (v = sqrt(a*d) -> 2.1c to Alpha Centauri), which the
# laws of physics forbid; spec 2.2 requires honoring relativity there. Class-C
# fix: cruise at a Newtonian-safe fraction of c (gamma ~ 1.02 at 0.2c, so
# special relativity is consciously approximated away — documented, not hidden).
CRUISE_V_FRAC_C = 0.20
# One gateway step = one month of sim time while in transit (spec 8.1: travel
# is an event with a computed duration; surfaces are frozen, decision 16).
WARP_TICKS_PER_STEP = 43_200
ROVER_ID = "rover-01"
ROVER_BODY_MASS_KG = 300.0  # must equal units.unit.BODY_MASS_KG


@dataclass(frozen=True)
class TravelPlan:
    """Computed boost-cruise-boost transfer between two star positions."""

    from_star_id: str
    to_star_id: str
    dist_ly: float
    duration_ticks: int
    duration_years: float
    v_max_kms: float
    energy_j: float


def plan_travel(from_star: Star, to_star: Star) -> TravelPlan:
    """Real physics, class-C detail level: 1 g boosts, 0.2 c cruise.

        t_boost = v/a;  d_boost = v^2/(2a);
        t_total = 2*t_boost + (d - 2*d_boost)/v;  E = m*v^2 (both burns).
    """
    dist_m = distance_ly(from_star.position_ly, to_star.position_ly) * LIGHT_YEAR_M
    v = CRUISE_V_FRAC_C * SPEED_OF_LIGHT_MS
    t_boost = v / ACCEL_MS2
    d_boost = v * v / (2.0 * ACCEL_MS2)
    d_cruise = max(0.0, dist_m - 2.0 * d_boost)
    t_total = 2.0 * t_boost + d_cruise / v
    years = t_total / YEAR_S
    return TravelPlan(
        from_star_id=from_star.id,
        to_star_id=to_star.id,
        dist_ly=dist_m / LIGHT_YEAR_M,
        duration_ticks=max(1, int(years * TICKS_PER_YEAR)),
        duration_years=years,
        v_max_kms=round(v / 1000.0, 1),
        energy_j=SHIP_DRY_MASS_KG * v * v,
    )


@dataclass
class Ship:
    """The interstellar probe. States: ORBITING -> TRANSIT -> ORBITING -> LANDED."""

    state: str = "ORBITING"  # ORBITING | TRANSIT | LANDED
    star_id: str = "sol"
    planet_id: str = ""
    hold_kg: float = 0.0  # resources hauled up from surfaces (separate pool, v1)
    rover_available: bool = True
    transit: TravelPlan | None = None
    depart_tick: int = 0
    arrival_tick: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "star_id": self.star_id,
            "planet_id": self.planet_id,
            "hold_kg": round(self.hold_kg, 3),
            "rover_available": self.rover_available,
            "depart_tick": self.depart_tick,
            "arrival_tick": self.arrival_tick,
            "transit": (
                {
                    "from_star_id": self.transit.from_star_id,
                    "to_star_id": self.transit.to_star_id,
                    "dist_ly": round(self.transit.dist_ly, 3),
                    "duration_years": round(self.transit.duration_years, 2),
                    "v_max_kms": self.transit.v_max_kms,
                }
                if self.transit
                else None
            ),
        }


@dataclass
class SimState:
    """Universe + ship + lazily-generated per-planet surfaces (decision 16)."""

    seed: int
    stars: dict[str, Star] = field(default_factory=dict)
    planets_by_star: dict[str, tuple[Planet, ...]] = field(default_factory=dict)
    ship: Ship = field(default_factory=Ship)
    tick: int = 0
    mode: str = "space"  # "space" | "surface"
    surfaces: dict[str, Any] = field(default_factory=dict)  # planet_id -> WorldState
    pending: list[dict[str, Any]] = field(default_factory=list)  # event payloads
    size: int = 64

    @classmethod
    def create(cls, seed: int, size: int = 64) -> SimState:
        stars, by_star = build_universe(seed)
        home = best_planet(by_star["sol"])
        return cls(
            seed=seed,
            stars=stars,
            planets_by_star=by_star,
            ship=Ship(star_id="sol", planet_id=home.id),
            size=size,
        )

    # ---------------- ephemeris (client-side-renderable, deterministic) -------
    def planet_angle(self, planet: Planet) -> float:
        """Orbital phase angle at the current global tick (Kepler mean motion)."""
        period_ticks = planet.period_years * TICKS_PER_YEAR
        return planet.phase0_rad + 2.0 * math.pi * (self.tick / period_ticks)

    def star_position(self, star_id: str) -> tuple[float, float, float]:
        return self.stars[star_id].position_ly

    def ship_position(self) -> tuple[float, float, float]:
        """Display position: in transit -> interpolate the brachistochrone line;
        in orbit -> beside the planet; LANDED -> at the planet."""
        ship = self.ship
        if ship.state == "TRANSIT" and ship.transit is not None:
            span = max(1, ship.arrival_tick - ship.depart_tick)
            frac = (self.tick - ship.depart_tick) / span
            a = self.star_position(ship.transit.from_star_id)
            b = self.star_position(ship.transit.to_star_id)
            return tuple(x + (y - x) * frac for x, y in zip(a, b, strict=True))
        planet = self._ship_planet()
        star = self.stars[ship.star_id]
        # Planet position on its circular orbit (display scale: AU -> units).
        angle = self.planet_angle(planet)
        r = planet.a_au * 0.15  # display-only scale (orbits not to scale)
        return (
            star.position_ly[0] + r * math.cos(angle),
            star.position_ly[1] + r * math.sin(angle),
            star.position_ly[2],
        )

    def _ship_planet(self) -> Planet:
        return self._planet(self.ship.planet_id)

    def _planet(self, planet_id: str) -> Planet:
        for planets in self.planets_by_star.values():
            for p in planets:
                if p.id == planet_id:
                    return p
        raise KeyError(planet_id)

    # ---------------- surfaces (lazy, frozen when unfocused) ----------------
    def get_surface(self, planet_id: str):
        """Lazy-build the planet's WorldState from (seed, planet_id) — P1/P2 sim."""
        if planet_id not in self.surfaces:
            from vnp_sim.world.state import WorldState

            rngs = RngRegistry(stream_seed(self.seed, f"surface:{planet_id}"))
            self.surfaces[planet_id] = WorldState(rngs, size=self.size)
        return self.surfaces[planet_id]

    # ---------------- ship actions (owner commands; G0 autopilot is Phase 4) --
    def deploy(self) -> bool:
        """Orbit -> landed: deploy the rover on the ship's planet (A-T03)."""
        ship = self.ship
        if ship.state != "ORBITING":
            self._emit("DEPLOY_FAILED", reason="not_in_orbit")
            return False
        if not ship.rover_available:
            self._emit("DEPLOY_FAILED", reason="no_rover_aboard")
            return False
        surface = self.get_surface(ship.planet_id)
        if ROVER_ID in surface.units and not surface.units[ROVER_ID].alive:
            # The old rover died here and became a wreck; none aboard anymore.
            self._emit("DEPLOY_FAILED", reason="no_rover_aboard")
            return False
        ship.state = "LANDED"
        self.mode = "surface"
        if ROVER_ID not in surface.units:
            surface.spawn_unit(unit_id=ROVER_ID)
            self._emit("ROVER_DEPLOYED", unit_id=ROVER_ID, planet_id=ship.planet_id)
        else:  # re-deploying the same parked rover on a revisited planet
            self._emit("ROVER_REDEPLOYED", unit_id=ROVER_ID, planet_id=ship.planet_id)
        self._emit(
            "SHIP_LANDED",
            star_id=ship.star_id,
            planet_id=ship.planet_id,
        )
        return True

    def recall(self) -> bool:
        """Landed -> orbit: the rover boards (its resources go to the ship hold)."""
        ship = self.ship
        if ship.state != "LANDED":
            self._emit("RECALL_FAILED", reason="not_landed")
            return False
        surface = self.get_surface(ship.planet_id)
        rover = surface.units.get(ROVER_ID)
        if rover is not None and rover.alive:
            cargo_kg = rover.cargo_kg
            surface.export_unit(ROVER_ID)  # planet books stay balanced (spec 17.1)
            ship.hold_kg += cargo_kg
            self._emit("ROVER_RECALLED", unit_id=ROVER_ID, cargo_kg=round(cargo_kg, 3))
        else:
            # Rover destroyed: the wreck stays on the planet; the ship departs
            # without it (I-2: no resurrection; a new rover must be BUILT, P3).
            ship.rover_available = False
            self._emit("ROVER_LOST", planet_id=ship.planet_id)
        ship.state = "ORBITING"
        self.mode = "space"
        self._emit("SHIP_ORBITING", star_id=ship.star_id, planet_id=ship.planet_id)
        return True

    def travel_to(self, star_id: str) -> bool:
        """Brachistochrone transfer to another star (class-C, spec 2.2/22)."""
        ship = self.ship
        if ship.state != "ORBITING":
            self._emit("TRAVEL_FAILED", reason="not_in_orbit")
            return False
        if star_id not in self.stars or star_id == ship.star_id:
            self._emit("TRAVEL_FAILED", reason="invalid_target")
            return False
        plan = plan_travel(self.stars[ship.star_id], self.stars[star_id])
        ship.state = "TRANSIT"
        ship.transit = plan
        ship.depart_tick = self.tick
        ship.arrival_tick = self.tick + plan.duration_ticks
        self.mode = "space"
        self._emit(
            "SHIP_DEPARTED",
            from_star=ship.star_id,
            to_star=star_id,
            dist_ly=round(plan.dist_ly, 3),
            duration_years=round(plan.duration_years, 2),
            v_max_kms=plan.v_max_kms,
            energy_j=f"{plan.energy_j:.3e}",
        )
        return True

    def _arrive(self) -> None:
        """Transit complete: insert into orbit of the target star's best planet."""
        ship = self.ship
        assert ship.transit is not None
        to_star = ship.transit.to_star_id
        planet = best_planet(self.planets_by_star[to_star])
        ship.state = "ORBITING"
        ship.star_id = to_star
        ship.planet_id = planet.id
        self._emit(
            "SHIP_ARRIVED",
            star_id=to_star,
            duration_years=round(ship.transit.duration_years, 2),
        )
        ship.transit = None
        self._emit("ORBIT_INSERTION", star_id=to_star, planet_id=planet.id)

    # ---------------- ticking ----------------
    def step(self, ticks: int = 1) -> None:
        """Advance the global clock; run the focused surface; complete transits.

        `ticks > 1` is the warp stride used by the gateway during transit
        (surfaces are frozen then — nobody is on them, decision 16).
        """
        for _ in range(ticks):
            self.tick += 1
            ship = self.ship
            if ship.state == "TRANSIT" and self.tick >= ship.arrival_tick:
                self.tick = ship.arrival_tick  # arrival events at the exact tick
                self._arrive()
                continue  # remaining stride ticks resume after arrival
            if ship.state == "LANDED":
                surface = self.get_surface(ship.planet_id)
                for payload in surface.advance(self.tick):
                    self.pending.append(payload)

    def _emit(self, event: str, **data: Any) -> None:
        self.pending.append({"event": event, "tick": self.tick, **data})

    def drain_events(self) -> list[dict[str, Any]]:
        out, self.pending = self.pending, []
        return out
