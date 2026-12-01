"""Ship fleet, class-C travel with REAL rocket mechanics, bot pilots (ASTRO v3).

Owner directive (2026-11-30): the universe must obey Мещерский's equation and
the rocket (Tsiolkovsky) consequence; ships consume propellant; speeds are
km/s, not fractions of c; interstellar flights last tens of thousands of years
and all time is reported in years since the first-generation launch.

Mechanics implemented (class-C, spec 2.2 — impulsive approximation of the
Мещерский integration, the same model the owner's launch_vehicle.cpp integrates
step-by-step for atmospheric ascent):
- Engine: thrust F, exhaust velocity ue. Mass flow ṁ = F/ue (Мещерский).
- Δv budget of a hop: burn to cruise v, coast, flip, burn to rest at the target.
- Tsiolkovsky: m0/m1 = e^(dv/ue)  ->  fuel = (dry + cargo)*(e^(dv/ue) - 1).
  Fuel is SPENT on departure and must be mined beforehand (ISRU: depot ore is
  converted into propellant 1:1 on recall) — no propellant from nothing.
- Hop profile: boost | cruise | brake. With F=15 kN on a ~500 kg probe the
  boost to 8-30 km/s takes minutes and ~100-375 kg of the Tsiolkovsky budget;
  the coast dominates the calendar time (months intra-system, ~44 kyr to
  Alpha Centauri at 30 km/s cruise).
- Speed reporting is physical: boost v = a·t, cruise v = v_hop, brake v
  decreasing; while orbiting a planet the ship shares the planet's Keplerian
  orbital speed around its star plus its own low circular orbit speed.

Bots are polled every DECIDE_EVERY_TICKS while their ship is ORBITING/LANDED;
bot code is untrusted (exceptions become BOT_ERROR events). Action results are
fed back one-shot via obs["last_result"] (spec 9.2). Warp strides above
WARP_FAST_THRESHOLD freeze surfaces (class-C warp artifact, documented).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.universe.catalog import (
    AU_PER_LY,
    TICKS_PER_YEAR,
    Planet,
    Star,
    best_planet,
    build_universe,
    distance_ly,
)

# --- Physical constants (SI) ---
G_MS2 = 6.674e-11
SOLAR_MASS_KG = 1.989e30
AU_M = 1.495978707e11
LIGHT_YEAR_M = 9.4607e15
YEAR_S = 3600.0 * 24.0 * 365.25
PLANET_DENSITY_KG_M3 = 5500.0  # rocky-body assumption for local orbit speeds
TICK_SECONDS = 60.0  # 1 tick = 1 sim minute (PLAN.md 4.2)
# Landing burns kill the orbital velocity exactly (airless bodies, propulsive);
# ascent pays gravity/steering losses on top (class-B margin consistent with
# the owner's launch_vehicle.cpp integrator: real launches spend ~1.2-1.4x
# the ideal orbital delta-v).
LOSS_LANDING = 1.0
LOSS_ASCENT = 1.3
ORBIT_ALT_M = 500_000.0  # low parking orbit altitude for deploy/recall burns


def star_mu(star: Star) -> float:
    """Gravitational parameter of a star (SI, m^3/s^2)."""
    return G_MS2 * star.mass_solar * SOLAR_MASS_KG


def planet_mass_kg(planet: Planet) -> float:
    """Rocky-body mass from radius (uniform density assumption, class-B)."""
    r_m = planet.radius_km * 1000.0
    return (4.0 / 3.0) * math.pi * r_m**3 * PLANET_DENSITY_KG_M3


def low_orbit_speed_ms(planet: Planet) -> float:
    """Circular speed of the ship's parking orbit around the planet."""
    r_m = planet.radius_km * 1000.0 + ORBIT_ALT_M
    return math.sqrt(G_MS2 * planet_mass_kg(planet) / r_m)


def hohmann(a1_au: float, a2_au: float, mu: float) -> tuple[float, float]:
    """Classic Hohmann transfer between circular orbits (real mechanics).

    Returns (total_dv_ms, transfer_time_s). dv = departure burn + capture burn;
    time = half the period of the transfer ellipse.
    """
    r1 = a1_au * AU_M
    r2 = a2_au * AU_M
    # Both burns are absolute: inward transfers slow down at departure and
    # speed... no — they slow down at ARRIVAL circularization; either way a
    # retrograde burn costs propellant exactly like a prograde one.
    v1 = math.sqrt(mu / r1)
    v2 = math.sqrt(mu / r2)
    dv1 = v1 * abs(1.0 - math.sqrt(2.0 * r2 / (r1 + r2)))
    dv2 = v2 * abs(1.0 - math.sqrt(2.0 * r1 / (r1 + r2)))
    t_s = math.pi * math.sqrt(((r1 + r2) / 2.0) ** 3 / mu)
    return dv1 + dv2, t_s


def mean_motion_rad_s(a_au: float, mu: float) -> float:
    """Keplerian angular rate of a circular orbit (rad/s)."""
    return math.sqrt(mu / (a_au * AU_M) ** 3)


@dataclass(frozen=True)
class EngineSpec:
    """A propulsion unit. Мещерский: m dv/dt = F - losses; mdot = F/ue."""

    name: str
    exhaust_velocity_ms: float  # ue (rocket equation exponent scale)
    thrust_n: float  # F


ENGINES: dict[str, EngineSpec] = {
    # Nuclear pulse (Orion-family): ue ~ 40 km/s is the documented range for
    # small fission-pulse units; thrust sized for a ~500 kg probe (3 g).
    "nuclear-pulse": EngineSpec("nuclear-pulse", 40_000.0, 15_000.0),
}

# --- Ship + travel economy ---
SHIP_ID = "vnp-01"
SHIP_DRY_KG = 500.0  # a von Neumann seed is small by design
HOLD_CAP_KG = 300.0
FUEL_CAP_KG = 2000.0
SHIP_BUILD_COST_KG = 240.0  # ore from the hold
CHILD_FUEL_SHARE = 0.4  # parent endows a child with 40% of its propellant
START_FUEL_KG = 1500.0  # first generation launches fully fueled
MAX_SHIPS = 12
INTRA_CRUISE_MS = 8_000.0  # hops within a star system: months
INTER_CRUISE_MS = 30_000.0  # star-to-star: tens of thousands of years

DECIDE_EVERY_TICKS = 60  # bot poll cadence (1 sim hour)
WARP_FAST_THRESHOLD = 600  # strides above this freeze surfaces (documented)

ROVER_BODY_MASS_KG = 300.0  # must equal units.unit.BODY_MASS_KG

SHIP_COLORS = (
    "#4fc3f7", "#ffb74d", "#81c784", "#f06292", "#9575cd",
    "#4db6ac", "#fff176", "#ff8a65",
)


def rover_unit_id(ship_id: str) -> str:
    return f"{ship_id}-rover"


# ---------------- Мещерский / Циолковский (real formulas) ----------------
def fuel_for_dv(final_mass_kg: float, dv_ms: float, ue_ms: float) -> float:
    """Tsiolkovsky inverse: propellant to add Δv to a given final mass.

    m0/m1 = e^(dv/ue)  =>  fuel = m1*(e^(dv/ue) - 1).  The final mass is the
    ship dry mass + cargo (what remains when the tanks are empty).
    """
    return final_mass_kg * (math.expm1(dv_ms / ue_ms))


def hop_cruise_ms(dep_star_id: str, tgt_star_id: str) -> float:
    """Cruise speed: slower inside a system, faster between stars."""
    return INTER_CRUISE_MS if dep_star_id != tgt_star_id else INTRA_CRUISE_MS


def hop_duration_s(dist_m: float, v_ms: float, accel_ms2: float) -> float:
    """Boost-cruise-brake calendar time (exact for the 3-phase profile)."""
    d_boost = v_ms * v_ms / (2.0 * accel_ms2)
    if dist_m <= 2.0 * d_boost:
        # No cruise segment: symmetric brachistochrone at constant thrust.
        return 2.0 * math.sqrt(dist_m / accel_ms2)
    return 2.0 * (v_ms / accel_ms2) + (dist_m - 2.0 * d_boost) / v_ms


def speed_at(t_since_dep_s: float, total_s: float, v_ms: float, a_ms2: float) -> float:
    """Physical speed during the hop profile (for reporting)."""
    t_boost = v_ms / a_ms2
    if t_since_dep_s <= t_boost:
        return a_ms2 * t_since_dep_s
    if t_since_dep_s >= total_s - t_boost:
        return max(0.0, v_ms - a_ms2 * (t_since_dep_s - (total_s - t_boost)))
    return v_ms


@dataclass(frozen=True)
class TravelPlan:
    """Star-to-star transfer numbers (kept for API/tests; physics is shared)."""

    from_star_id: str
    to_star_id: str
    dist_ly: float
    duration_ticks: int
    duration_years: float
    v_max_kms: float
    fuel_kg: float


def plan_travel(from_star: Star, to_star: Star) -> TravelPlan:
    """Interstellar transfer numbers under the real rocket equation."""
    engine = ENGINES["nuclear-pulse"]
    dist_m = distance_ly(from_star.position_ly, to_star.position_ly) * LIGHT_YEAR_M
    v = hop_cruise_ms(from_star.id, to_star.id)
    total_s = hop_duration_s(dist_m, v, engine.thrust_n / SHIP_DRY_KG)
    years = total_s / YEAR_S
    return TravelPlan(
        from_star_id=from_star.id,
        to_star_id=to_star.id,
        dist_ly=dist_m / LIGHT_YEAR_M,
        duration_ticks=max(1, int(years * TICKS_PER_YEAR)),
        duration_years=years,
        v_max_kms=round(v / 1000.0, 1),
        fuel_kg=fuel_for_dv(SHIP_DRY_KG, 2.0 * v, engine.exhaust_velocity_ms),
    )


@dataclass
class Ship:
    """A ship: ORBITING -> TRANSIT -> ORBITING -> LANDED -> ORBITING.

    Propellant (fuel_kg) is spent per Tsiolkovsky on every hop and refilled
    from mined ore on recall (ISRU). Generation (gen) counts lineage depth.
    """

    id: str
    is_bot: bool
    star_id: str
    planet_id: str
    color: str
    gen: int = 1
    state: str = "ORBITING"  # ORBITING | TRANSIT | LANDED
    target_planet_id: str = ""
    depart_planet_id: str = ""
    depart_tick: int = 0
    arrival_tick: int = 0
    wait_ticks: int = 0  # launch-window wait before the transfer burn
    hold_kg: float = 0.0
    fuel_kg: float = START_FUEL_KG
    rover_available: bool = True
    children: int = 0
    last_result: str | None = None  # one-shot action feedback (spec 9.2)
    engine_name: str = "nuclear-pulse"
    bot: Any = None
    bot_class: Any = None

    @property
    def engine(self) -> EngineSpec:
        return ENGINES[self.engine_name]

    def to_view(self, tick: int, sim: SimState) -> dict[str, Any]:
        progress = None
        if self.state == "TRANSIT":
            span = max(1, self.arrival_tick - self.depart_tick)
            progress = min(1.0, max(0.0, (tick - self.depart_tick) / span))
        speed_kms, speed_ref, phase = self._speed_kms(tick, sim)
        in_window_wait = (
            self.state == "TRANSIT" and tick - self.depart_tick < self.wait_ticks
        )
        return {
            "id": self.id,
            "state": self.state,
            "star_id": self.star_id,
            "planet_id": self.planet_id,
            "target_planet_id": self.target_planet_id,
            "depart_planet_id": self.depart_planet_id,
            "depart_tick": self.depart_tick,
            "arrival_tick": self.arrival_tick,
            "progress": progress,
            "wait_ticks": self.wait_ticks,
            "in_window_wait": in_window_wait,
            "hold_kg": round(self.hold_kg, 2),
            "hold_cap_kg": HOLD_CAP_KG,
            "fuel_kg": round(self.fuel_kg, 1),
            "fuel_cap_kg": FUEL_CAP_KG,
            "rover_available": self.rover_available,
            "is_bot": self.is_bot,
            "children": self.children,
            "gen": self.gen,
            "color": self.color,
            "engine": self.engine_name,
            "exhaust_velocity_kms": round(self.engine.exhaust_velocity_ms / 1000.0, 1),
            "thrust_kn": round(self.engine.thrust_n / 1000.0, 1),
            "speed_kms": round(speed_kms, 2),
            "speed_reference": speed_ref,
            "phase": phase,
            "mass_kg": round(SHIP_DRY_KG + self.hold_kg + self.fuel_kg, 1),
        }

    def _speed_kms(self, tick: int, sim: SimState) -> tuple[float, str, str]:
        """Physical speed for the info card, with its reference frame."""
        engine = self.engine
        if self.state == "TRANSIT":
            try:
                dep_star = sim.planet(self.depart_planet_id).star_id
                tgt_star = sim.planet(self.target_planet_id).star_id
            except KeyError:
                return 0.0, "", ""
            if tick - self.depart_tick < self.wait_ticks:
                # Coasting in orbit, waiting for the Hohmann window: the ship
                # shares its planet's Keplerian speed around the star.
                dep = sim.planet(self.depart_planet_id)
                v_star_ms = (
                    2.0 * math.pi * dep.a_au * AU_M / (dep.period_years * YEAR_S)
                )
                return (
                    v_star_ms / 1000.0,
                    f"parking orbit of {dep.name}",
                    "window wait",
                )
            v = hop_cruise_ms(dep_star, tgt_star)
            a = engine.thrust_n / max(1.0, SHIP_DRY_KG + self.hold_kg + self.fuel_kg)
            total_s = (self.arrival_tick - self.depart_tick) * TICK_SECONDS
            t_since = (tick - self.depart_tick) * TICK_SECONDS
            spd = speed_at(t_since, total_s, v, a)
            t_boost = v / a
            if t_since < t_boost:
                phase = "boost"
            elif t_since > total_s - t_boost:
                phase = "braking"
            else:
                phase = "cruise"
            return spd / 1000.0, "star frame (flight)", phase
        if self.state == "LANDED":
            return 0.0, "on surface", "landed"
        # Orbiting: shares the planet's Keplerian speed around its star, plus
        # its own low circular orbit around the planet.
        planet = sim.planet(self.planet_id)
        v_star_ms = 2.0 * math.pi * planet.a_au * AU_M / (planet.period_years * YEAR_S)
        r_m = (planet.radius_km + 500.0) * 1000.0
        m_planet = (
            (4.0 / 3.0) * math.pi * (planet.radius_km * 1000.0) ** 3 * PLANET_DENSITY_KG_M3
        )
        v_local_ms = math.sqrt(G_MS2 * m_planet / r_m)
        v_total = math.hypot(v_star_ms, v_local_ms)
        ref = f"orbit of {planet.name}"
        phase = f"v★={v_star_ms / 1000.0:.1f} + v⊕={v_local_ms / 1000.0:.2f} km/s"
        return v_total / 1000.0, ref, phase


class SimState:
    """Universe + fleet + lazily-generated per-planet surfaces (decision 16)."""

    scenario_id = "astro-v3"

    def __init__(self, seed: int, size: int = 64) -> None:
        self.seed = int(seed)
        self.size = int(size)
        self.tick = 0  # epoch: the first-generation launch (owner directive)
        self.stars, self.planets_by_star = build_universe(seed)
        self.ships: dict[str, Ship] = {}
        self.surfaces: dict[str, Any] = {}
        self.pending: list[dict[str, Any]] = []
        self._spawn_counter = 0
        self._intel = self._build_intel()

    @classmethod
    def create(cls, seed: int, size: int = 64) -> SimState:
        return cls(seed, size)

    # ---------------- intel (the bots' starting scouting data) ----------------
    def _build_intel(self) -> dict[str, Any]:
        stars = [
            {
                "id": s.id,
                "name": s.name,
                "spectral": s.spectral,
                "mass_solar": s.mass_solar,
                "luminosity_solar": s.luminosity_solar,
                "distance_ly": s.distance_ly,
                "position": list(s.position_ly),
            }
            for s in self.stars.values()
        ]
        planets = [
            {
                "id": p.id,
                "star_id": p.star_id,
                "name": p.name,
                "a_au": p.a_au,
                "period_years": p.period_years,
                "phase0_rad": p.phase0_rad,
                "radius_km": p.radius_km,
                "temp_c": p.temp_c,
                "resource_rich": p.resource_rich,
            }
            for planets in self.planets_by_star.values()
            for p in planets
        ]
        return {"stars": stars, "planets": planets}

    @property
    def intel(self) -> dict[str, Any]:
        """The 'minimal scouting data' every bot receives at construction."""
        return self._intel

    @property
    def years(self) -> float:
        """Years since the first-generation launch (owner directive)."""
        return self.tick / TICKS_PER_YEAR

    # ---------------- ephemerides (deterministic, pure functions) ----------
    def planet(self, planet_id: str) -> Planet:
        for planets in self.planets_by_star.values():
            for p in planets:
                if p.id == planet_id:
                    return p
        raise KeyError(planet_id)

    def planet_angle(self, planet: Planet, tick: int | None = None) -> float:
        t = self.tick if tick is None else tick
        return planet.phase0_rad + 2.0 * math.pi * (t / (planet.period_years * TICKS_PER_YEAR))

    def planet_pos_au(self, planet: Planet, tick: int | None = None) -> tuple[float, float, float]:
        """Position in galactic AU coordinates (orbital plane = XY)."""
        star = self.stars[planet.star_id]
        sx, sy, sz = (c * AU_PER_LY for c in star.position_ly)
        ang = self.planet_angle(planet, tick)
        return (sx + planet.a_au * math.cos(ang), sy + planet.a_au * math.sin(ang), sz)

    def best_planet_of(self, star_id: str) -> Planet:
        return best_planet(self.planets_by_star[star_id])

    # ---------------- ships ----------------
    def spawn_ship(
        self,
        ship_id: str,
        star_id: str,
        planet_id: str,
        *,
        is_bot: bool,
        bot_class: Any = None,
        gen: int = 1,
        fuel_kg: float = START_FUEL_KG,
    ) -> Ship:
        if ship_id in self.ships:
            raise ValueError(f"duplicate ship id: {ship_id}")
        if len(self.ships) >= MAX_SHIPS:
            raise RuntimeError("fleet limit reached")
        ship = Ship(
            id=ship_id,
            is_bot=is_bot,
            star_id=star_id,
            planet_id=planet_id,
            color=SHIP_COLORS[self._spawn_counter % len(SHIP_COLORS)],
            gen=gen,
            fuel_kg=min(FUEL_CAP_KG, max(0.0, fuel_kg)),
        )
        self._spawn_counter += 1
        if bot_class is not None:
            ship.bot_class = bot_class
            gen_rng = generator(stream_seed(self.seed, f"bot:{ship_id}"))
            from vnp_sim.universe.bots import DeterministicRng

            ship.bot = bot_class(
                ship_id=ship_id,
                intel=self._intel,
                rng=DeterministicRng(gen_rng),
            )
        self.ships[ship_id] = ship
        self._emit(
            "SHIP_SPAWNED", ship_id=ship_id, star_id=star_id, planet_id=planet_id, gen=gen
        )
        return ship

    def spawn_bot_ship(self, bot_class: Any, ship_id: str | None = None) -> Ship:
        """A first-generation autonomous probe at the Sol anchor."""
        if len(self.ships) >= MAX_SHIPS:
            self._emit("SPAWN_BOT_FAILED", reason="fleet_limit")
            raise RuntimeError("fleet limit reached")
        n = sum(1 for s in self.ships.values() if s.is_bot)
        sid = ship_id or f"probe-{n + 1:02d}"
        anchor_star = "sol"
        anchor_planet = self.best_planet_of(anchor_star).id
        return self.spawn_ship(
            sid, anchor_star, anchor_planet, is_bot=True, bot_class=bot_class
        )

    # ---------------- surfaces (lazy, frozen when inactive) ----------------
    def get_surface(self, planet_id: str):
        """Lazy-build the planet's WorldState from (seed, planet_id)."""
        if planet_id not in self.surfaces:
            from vnp_sim.world.state import WorldState

            rngs = RngRegistry(stream_seed(self.seed, f"surface:{planet_id}"))
            self.surfaces[planet_id] = WorldState(rngs, size=self.size)
        return self.surfaces[planet_id]

    def _ship_planet(self, ship: Ship) -> Planet:
        return self.planet(ship.planet_id)

    # ---------------- ship actions (validated by the sim, firewall I-1) ----
    def _window_wait_ticks(self, dep: Planet, tgt: Planet) -> int | None:
        """Ticks until the Hohmann departure window opens (closed form).

        The transfer burns at the departure planet's position and arrives
        diametrically opposite (theta_dep + pi) after t_h; the target must sit
        there at arrival, which fixes the required lead angle
            lead_req = pi - n_tgt * t_h   (mod 2*pi).
        The lead evolves at rate n_tgt - n_dep, so the wait is the first time
        the current lead hits lead_req. Deterministic, O(1), no scanning.
        Returns None when the orbits are near-degenerate (no window).
        """
        mu = star_mu(self.stars[dep.star_id])
        _dv_ms, t_h_s = hohmann(dep.a_au, tgt.a_au, mu)
        n_dep = mean_motion_rad_s(dep.a_au, mu)
        n_tgt = mean_motion_rad_s(tgt.a_au, mu)
        omega = n_tgt - n_dep
        if abs(omega) < 1e-14:
            return None
        lead_req = (math.pi - n_tgt * t_h_s) % (2.0 * math.pi)
        lead_now = (self.planet_angle(tgt) - self.planet_angle(dep)) % (2.0 * math.pi)
        if omega > 0.0:
            t_wait_s = ((lead_req - lead_now) % (2.0 * math.pi)) / omega
        else:
            t_wait_s = ((lead_now - lead_req) % (2.0 * math.pi)) / (-omega)
        return max(0, int(t_wait_s / TICK_SECONDS))

    def travel_to_planet(self, ship_id: str, planet_id: str) -> bool:
        """A hop under real mechanics: Hohmann burn + capture (intra-system)
        or boost-cruise-brake (interstellar). Fuel is spent, or refusal."""
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        try:
            target = self.planet(planet_id)
        except KeyError:
            return self._fail(ship, "invalid_target")
        if planet_id == ship.planet_id:
            return self._fail(ship, "already_there")
        dep = self._ship_planet(ship)
        engine = ship.engine
        final_mass = SHIP_DRY_KG + ship.hold_kg

        if dep.star_id == target.star_id:
            # --- Intra-system: classic Hohmann between circular orbits ---
            mu = star_mu(self.stars[dep.star_id])
            dv_ms, t_h_s = hohmann(dep.a_au, target.a_au, mu)
            wait_ticks = self._window_wait_ticks(dep, target)
            if wait_ticks is None:
                return self._fail(ship, "no_transfer_window")
            fuel_req = fuel_for_dv(final_mass, dv_ms, engine.exhaust_velocity_ms)
            if ship.fuel_kg + 1e-9 < fuel_req:
                return self._fail(ship, "not_enough_fuel")
            total_s = wait_ticks * TICK_SECONDS + t_h_s
            duration_ticks = max(1, int(total_s / TICK_SECONDS))
            ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
            ship.state = "TRANSIT"
            ship.depart_planet_id = dep.id
            ship.target_planet_id = planet_id
            ship.depart_tick = self.tick
            ship.wait_ticks = wait_ticks
            ship.arrival_tick = self.tick + duration_ticks
            self._emit(
                "SHIP_DEPARTED",
                ship_id=ship_id,
                from_planet=dep.id,
                to_planet=planet_id,
                duration_years=round(total_s / YEAR_S, 4),
                duration_days=round(total_s / 86400.0, 2),
                window_wait_days=round(wait_ticks * TICK_SECONDS / 86400.0, 1),
                dv_kms=round(dv_ms / 1000.0, 2),
                fuel_spent_kg=round(fuel_req, 1),
                transfer="hohmann",
            )
            return True

        # --- Interstellar: 1 g boosts + 0.2 c-capped cruise (class-C) ---
        from_pos = self.planet_pos_au(dep)
        to_pos = self.planet_pos_au(target)
        dist_m = math.dist(from_pos, to_pos) * AU_M
        v = hop_cruise_ms(dep.star_id, target.star_id)
        dv = 2.0 * v
        fuel_req = fuel_for_dv(final_mass, dv, engine.exhaust_velocity_ms)
        if ship.fuel_kg + 1e-9 < fuel_req:
            return self._fail(ship, "not_enough_fuel")
        accel = engine.thrust_n / (final_mass + fuel_req)
        total_s = hop_duration_s(dist_m, v, accel)
        duration_ticks = max(1, int(total_s / TICK_SECONDS))
        ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
        ship.state = "TRANSIT"
        ship.depart_planet_id = dep.id
        ship.target_planet_id = planet_id
        ship.depart_tick = self.tick
        ship.wait_ticks = 0
        ship.arrival_tick = self.tick + duration_ticks
        self._emit(
            "SHIP_DEPARTED",
            ship_id=ship_id,
            from_planet=dep.id,
            to_planet=planet_id,
            duration_years=round(total_s / YEAR_S, 4),
            duration_days=round(total_s / 86400.0, 2),
            dist_au=round(dist_m / AU_M, 3),
            fuel_spent_kg=round(fuel_req, 1),
            cruise_kms=round(v / 1000.0, 1),
            transfer="boost-cruise-brake",
        )
        return True

    def travel_to(self, ship_id: str, star_id: str) -> bool:
        """Convenience: fly to a star's most temperate planet."""
        if star_id not in self.stars:
            return self._fail(self.ships[ship_id], "invalid_target")
        return self.travel_to_planet(ship_id, self.best_planet_of(star_id).id)

    def _fail(self, ship: Ship, reason: str) -> bool:
        """Rejected proposal: event + one-shot feedback (spec 9.2)."""
        self._emit("ACTION_FAILED", ship_id=ship.id, reason=reason)
        ship.last_result = reason
        return False

    def deploy(self, ship_id: str) -> bool:
        """ORBITING -> LANDED; the descent costs fuel (deorbit + landing burn).

        Delta-v = LOSS_LANDING x low-orbit speed (airless body: the landing
        burn must kill the orbital velocity; no aerobraking). Real mechanics,
        the same family as the owner's launch_vehicle.cpp ascent integrator.
        """
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if not ship.rover_available:
            return self._fail(ship, "no_rover_aboard")
        surface = self.get_surface(ship.planet_id)
        rid = rover_unit_id(ship_id)
        if rid in surface.units and not surface.units[rid].alive:
            return self._fail(ship, "no_rover_aboard")
        planet = self._ship_planet(ship)
        dv_ms = LOSS_LANDING * low_orbit_speed_ms(planet)
        fuel_req = fuel_for_dv(
            SHIP_DRY_KG + ship.hold_kg, dv_ms, ship.engine.exhaust_velocity_ms
        )
        if ship.fuel_kg + 1e-9 < fuel_req:
            return self._fail(ship, "not_enough_fuel")
        ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
        ship.state = "LANDED"
        self._emit(
            "LANDING_BURN",
            ship_id=ship_id,
            dv_kms=round(dv_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
        )
        if rid not in surface.units:
            surface.spawn_unit(unit_id=rid)
            self._emit("ROVER_DEPLOYED", ship_id=ship_id, unit_id=rid, planet_id=ship.planet_id)
        else:
            self._emit(
                "ROVER_REDEPLOYED", ship_id=ship_id, unit_id=rid, planet_id=ship.planet_id
            )
        self._emit("SHIP_LANDED", ship_id=ship_id, planet_id=ship.planet_id)
        return True

    def recall(self, ship_id: str) -> bool:
        """LANDED -> ORBITING: rover boards; hold loads ore; tanks refuel (ISRU)."""
        ship = self.ships[ship_id]
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        surface = self.get_surface(ship.planet_id)
        rid = rover_unit_id(ship_id)
        rover = surface.units.get(rid)
        if rover is not None and rover.alive:
            for kind, kg in sorted(rover.cargo.items()):
                surface.stored_kg[kind] = surface.stored_kg.get(kind, 0.0) + kg
            rover.cargo.clear()
            surface.export_unit(rid)  # body mass leaves the planet's books
            self._emit("ROVER_RECALLED", ship_id=ship_id, unit_id=rid)
        else:
            ship.rover_available = False
            self._emit("ROVER_LOST", ship_id=ship_id, planet_id=ship.planet_id)
        # 1) Cargo: depot ore -> hold.
        hold_load = self._take_from_depot(surface, HOLD_CAP_KG - ship.hold_kg)
        ship.hold_kg += hold_load
        # 2) ISRU: depot ore -> propellant, pumped into the tanks BEFORE
        #    ignition (you fill up on the surface, then launch).
        fuel_load = self._take_from_depot(surface, FUEL_CAP_KG - ship.fuel_kg)
        ship.fuel_kg += fuel_load
        if hold_load > 0 or fuel_load > 0:
            surface.export_mass(hold_load + fuel_load)
            self._emit(
                "DEPOT_LOADED",
                ship_id=ship_id,
                ore_kg=round(hold_load, 3),
                fuel_kg=round(fuel_load, 3),
            )
        # 3) Ascent burn: delta-v = LOSS_ASCENT x low-orbit speed (gravity
        #    and steering losses on top of the ideal orbital speed — the same
        #    loss family the owner's launch_vehicle.cpp integrates step by
        #    step for atmospheric ascents; airless bodies pay somewhat less).
        planet = self._ship_planet(ship)
        dv_ms = LOSS_ASCENT * low_orbit_speed_ms(planet)
        fuel_req = fuel_for_dv(
            SHIP_DRY_KG + ship.hold_kg, dv_ms, ship.engine.exhaust_velocity_ms
        )
        if ship.fuel_kg + 1e-9 < fuel_req:
            # Not enough propellant even after pumping: stay LANDED, keep
            # mining (the depot grows). No teleport to orbit, ever.
            return self._fail(ship, "not_enough_fuel")
        ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
        ship.state = "ORBITING"
        self._emit(
            "ASCENT_BURN",
            ship_id=ship_id,
            dv_kms=round(dv_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
        )
        self._emit("SHIP_ORBITING", ship_id=ship_id, planet_id=ship.planet_id)
        return True

    @staticmethod
    def _take_from_depot(surface, want_kg: float) -> float:
        """Move up to want_kg out of the depot (proportional across kinds)."""
        depot = sum(surface.stored_kg.values())
        take = min(max(0.0, want_kg), depot)
        if take <= 0:
            return 0.0
        remaining = take
        for kind in sorted(surface.stored_kg):
            part = min(surface.stored_kg[kind], remaining)
            surface.stored_kg[kind] -= part
            remaining -= part
            if remaining <= 0:
                break
        return take

    def build_child(self, ship_id: str) -> bool:
        """ORBITING + hold >= cost -> a child ship (a copy) in the same orbit."""
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if ship.hold_kg < SHIP_BUILD_COST_KG:
            return self._fail(ship, "not_enough_mass")
        if len(self.ships) >= MAX_SHIPS:
            return self._fail(ship, "fleet_limit")
        ship.hold_kg -= SHIP_BUILD_COST_KG
        child_fuel = ship.fuel_kg * CHILD_FUEL_SHARE  # fuel conservation: transferred
        ship.fuel_kg -= child_fuel
        ship.children += 1
        child_id = f"{ship.id}-c{ship.children}"
        self.spawn_ship(
            child_id,
            ship.star_id,
            ship.planet_id,
            is_bot=ship.is_bot,
            bot_class=ship.bot_class,
            gen=ship.gen + 1,
            fuel_kg=child_fuel,
        )
        self._emit(
            "SHIP_BUILT",
            parent_id=ship_id,
            child_id=child_id,
            cost_kg=SHIP_BUILD_COST_KG,
            child_fuel_kg=round(child_fuel, 1),
            child_gen=ship.gen + 1,
        )
        return True

    # ---------------- bot runner (external pilots are untrusted code) -------
    def _bot_observation(self, ship: Ship) -> dict[str, Any]:
        depot_kg = 0.0
        if ship.state == "LANDED":
            surface = self.get_surface(ship.planet_id)
            depot_kg = sum(surface.stored_kg.values())
        last_result = ship.last_result
        ship.last_result = None  # one-shot feedback, delivered exactly once
        return {
            "tick": self.tick,
            "years": self.years,
            "ship": {
                "id": ship.id,
                "state": ship.state,
                "star_id": ship.star_id,
                "planet_id": ship.planet_id,
                "target_planet_id": ship.target_planet_id,
                "hold_kg": round(ship.hold_kg, 3),
                "hold_cap_kg": HOLD_CAP_KG,
                "fuel_kg": round(ship.fuel_kg, 3),
                "fuel_cap_kg": FUEL_CAP_KG,
                "rover_available": ship.rover_available,
                "depot_kg": round(depot_kg, 3),
                "children": ship.children,
                "gen": ship.gen,
                "engine": ship.engine_name,
            },
            "ships_total": len(self.ships),
            "last_result": last_result,
        }

    def _run_bot_decisions(self) -> None:
        for ship in list(self.ships.values()):
            if not ship.is_bot or ship.bot is None:
                continue
            if ship.state not in ("ORBITING", "LANDED"):
                continue
            obs = self._bot_observation(ship)
            try:
                action = ship.bot.decide(obs)
            except Exception as exc:
                self._emit("BOT_ERROR", ship_id=ship.id, error=str(exc))
                continue
            if not action:
                continue
            if not isinstance(action, dict) or "type" not in action:
                self._emit("BOT_ERROR", ship_id=ship.id, error=f"bad action: {action!r}")
                continue
            atype = action["type"]
            if atype == "travel_to_planet":
                self.travel_to_planet(ship.id, str(action.get("planet_id", "")))
            elif atype == "deploy":
                self.deploy(ship.id)
            elif atype == "recall":
                self.recall(ship.id)
            elif atype == "build":
                self.build_child(ship.id)
            else:
                self._emit("BOT_ERROR", ship_id=ship.id, error=f"unknown action type: {atype}")

    # ---------------- ticking ----------------
    def step(self, ticks: int = 1, extra_active_planet: str | None = None) -> None:
        """Advance the clock; arrivals always, surfaces/bots when not warping."""
        if ticks > WARP_FAST_THRESHOLD:
            self._step_fast(ticks)
            return
        for _ in range(ticks):
            self.tick += 1
            for ship in self.ships.values():
                if ship.state == "TRANSIT" and self.tick >= ship.arrival_tick:
                    self._arrive(ship)
            if self.tick % DECIDE_EVERY_TICKS == 0:
                self._run_bot_decisions()
            active = {s.planet_id for s in self.ships.values() if s.state == "LANDED"}
            if extra_active_planet:
                active.add(extra_active_planet)
            for pid in sorted(active):
                for payload in self.get_surface(pid).advance(self.tick):
                    self.pending.append(payload)

    def _step_fast(self, ticks: int) -> None:
        """Interstellar warp: bulk clock + arrivals only (surfaces frozen)."""
        target = self.tick + ticks
        while self.tick < target:
            next_arrival = min(
                (s.arrival_tick for s in self.ships.values() if s.state == "TRANSIT"),
                default=target,
            )
            if next_arrival > target:
                self.tick = target
                break
            self.tick = next_arrival
            for ship in self.ships.values():
                if ship.state == "TRANSIT" and self.tick >= ship.arrival_tick:
                    self._arrive(ship)

    def _arrive(self, ship: Ship) -> None:
        target = self.planet(ship.target_planet_id)
        ship.state = "ORBITING"
        ship.star_id = target.star_id
        ship.planet_id = target.id
        ship.target_planet_id = ""
        ship.wait_ticks = 0
        self._emit(
            "SHIP_ARRIVED",
            ship_id=ship.id,
            planet_id=target.id,
            star_id=target.star_id,
            gen=ship.gen,
        )

    def _emit(self, event: str, **data: Any) -> None:
        self.pending.append({"event": event, "tick": self.tick, **data})

    def drain_events(self) -> list[dict[str, Any]]:
        out, self.pending = self.pending, []
        return out

    # ---------------- display helpers (viewer/gateway) ----------------
    def any_transit(self) -> bool:
        return any(s.state == "TRANSIT" for s in self.ships.values())

    def min_transit_remaining(self) -> int | None:
        remain = [
            s.arrival_tick - self.tick for s in self.ships.values() if s.state == "TRANSIT"
        ]
        return min(remain) if remain else None

    def any_ship_active(self) -> bool:
        """True when some ship is LANDED or idle-orbiting (needs slow ticks)."""
        return any(s.state != "TRANSIT" for s in self.ships.values())
