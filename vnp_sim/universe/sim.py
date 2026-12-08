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
from dataclasses import dataclass, field, replace
from typing import Any

from vnp_sim.core.contract import SurfaceLease
from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.core.scheduler import (
    EventScheduler,
    SimEventRecord,
    adaptive_step,
)
from vnp_sim.core.si import DECIDE_EVERY_TICKS
from vnp_sim.units.unit import (
    BODY_MASS_KG,
    DRONE_BURN_SOAK_J_PER_KG,
    DRONE_BURN_WEAR,
    DRONE_BUS_CP_J_K,
    DRONE_COOL_FLOOR_C,
    DRONE_COOL_K_PER_TICK,
    DRONE_ENGINE_NAME,
    DRONE_ENGINE_WEAR_PER_DV_KMS,
    DRONE_HOT_CLAMP_C,
    DRONE_HOT_WEAR_PARTS,
    DRONE_HOT_WEAR_PER_TICK,
    DROP_TANK_CAP_KG,
    DROP_TANK_MAX,
    DROP_TANK_SHELL_KG,
    panel_health_of_dose,
)
from vnp_sim.universe.catalog import (
    TICKS_PER_YEAR,
    Planet,
    Star,
    best_planet,
    build_universe,
    distance_ly,
)
from vnp_sim.universe.genome import (
    TRAIT_KEYS,
    Genome,
    best_genome,
    fitness,
    tech_level,
)
from vnp_sim.universe.orbits import (
    AU_M,
    G_MS2,
    fuel_for_dv,
    hohmann,
    hop_duration_s,
    low_orbit_speed_ms,
    planet_mass_kg,
    speed_at,
    star_mu,
    surface_gravity_ms2,
)
from vnp_sim.universe.orbits import (
    planet_angle as planet_angle_orbit,
)
from vnp_sim.universe.orbits import (
    planet_pos_au as planet_pos_orbit,
)
from vnp_sim.universe.orbits import (
    window_wait_ticks as window_ticks_orbit,
)
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    BUS_WEAR_PER_DV_KMS,
    CRUISE_CAP_MS,
    ENGINE_CLUSTER_MAX,
    ENGINE_FAIL_FRACTION,
    ENGINE_SERVICE_FRACTION,
    FUEL_CAP_KG,
    HOLD_CAP_KG,
    SHIP_DRY_KG,
    Engine,
    ascent_dv_ms,
    bench_acceptance,
    bench_defect_p,
    bench_tank_defect_p,
    burn_time_s,
    drop_tank_fuel_for_dv,
    drop_tank_walk,
    engine,
    landing_dv_ms,
    safe_fill_cap_kg,
    staged_delta_v_kms,
    staged_fuel_for_dv,
    surface_burn_ticket,
    ue_degradation_factor,
)
from vnp_sim.universe.propulsion import ENGINES as ENGINE_ROSTER
from vnp_sim.world import terrain as terrain_mod

# --- Physical constants (SI) ---
# The celestial constants (G_MS2, SOLAR_MASS_KG, AU_M, ORBIT_ALT_M) moved to
# universe/orbits.py (P3-T1, move-don't-rewrite) and are re-imported above:
# orbits.py is their single home now. Time-frame constants stay here.
LIGHT_YEAR_M = 9.4607e15
YEAR_S = 3600.0 * 24.0 * 365.25
TICK_SECONDS = 60.0  # 1 tick = 1 sim minute (PLAN.md 4.2)
# --- Surface-burn loss models (PHYS stage 9/10) -----------------------------
# PHYS stage 10 (2026-12-07, honesty audit): BOTH surface burns are priced by
# the honest Meshchersky model with the craft's REAL stack (mass at ignition,
# cluster thrust, local gravity):
#   ascent  = propulsion.surface_burn_ticket(..., phase="ascent")  -- K ~ 0.2
#   landing = propulsion.surface_burn_ticket(..., phase="landing") -- K ~ 0.25
# The old constants below were blind multipliers: LOSS_LANDING = 1.0 was the
# T->infinity ideal (optimistic -- real descents pay gravity losses, Apollo LM
# paid ~1.16x), LOSS_ASCENT = 1.3 was a guess that MASKED an unlaunchable
# stack (T = 0.55-0.84, reports/STAGE-LAUNCH-PHYS9.md). They are kept only as
# legacy references for tests/telemetry comparisons.
LOSS_LANDING = 1.0
LOSS_ASCENT = 1.3


def _engine_module_kg() -> dict[str, float]:
    """Per-family mass of ONE drive module (PHYS stage 10 design facts)."""
    from vnp_sim.engineering.probe import ENGINE_MODULE_KG

    return dict(ENGINE_MODULE_KG)


def _bus_ref_total_kg() -> float:
    """Reference replicator-bus mass the hull closure scales (public fact)."""
    from vnp_sim.engineering.probe import _REF_BUS_TOTAL

    return float(_REF_BUS_TOTAL)


def _tank_kg_per_prop() -> float:
    """Tank shell mass per kg of propellant (hoop-stress sized, linear fit)."""
    from vnp_sim.engineering.components import tank_component
    from vnp_sim.engineering.materials import material
    from vnp_sim.engineering.probe import PROBE_PROPELLANT_KG, PROBE_TANK_PRESSURE_MPA

    ref = tank_component(
        "ref-tank", PROBE_PROPELLANT_KG, PROBE_TANK_PRESSURE_MPA,
        material("Ti-6Al-4V"),
    )
    return ref.mass_kg / PROBE_PROPELLANT_KG


def _explore_points_count(brain: Any) -> int:
    """How many ring waypoints the rover's brain can still walk (telemetry)."""
    from vnp_sim.units.brain import _explore_points

    return len(_explore_points(256, 128, (0, 0)))


# star_mu / planet_mass_kg / low_orbit_speed_ms / surface_gravity_ms2 /
# hohmann / mean_motion_rad_s moved to universe/orbits.py (P3-T1) and are
# re-imported at the top -- the historical import surface is preserved.


# PHYS-V2: EngineSpec is now a real alias of propulsion.Engine, so the roster
# (chemical, NTP, pulse, fusion) lives in exactly one place and every consumer
# gets the same cruise_ms()/thrust_kn behaviour. The old import surface
# (`from vnp_sim.universe.sim import ENGINES, EngineSpec`) is preserved.
EngineSpec = Engine

ENGINES: dict[str, EngineSpec] = dict(ENGINE_ROSTER)

# --- Ship + travel economy ---
SHIP_ID = "vnp-01"
# SHIP_DRY_KG / HOLD_CAP_KG / FUEL_CAP_KG live in propulsion.py (single
# source, 2026-12-04 tonnage rework: 120 t bus, 200 t hold, 450 t tank).
from vnp_sim.universe.propulsion import CHILD_FUEL_SHARE  # noqa: E402

START_FUEL_KG = 340_000.0  # first generation launches ~3/4 fueled
# Owner directive 2026-12-03: 12 slots dead-locked reproduction (3 roots + 9
# children -> builds stop, grandchildren never exist, half the catalog stars
# never get a probe). 24 slots give the colonization wave redundant coverage
# of the 10-star neighborhood (see reports/GALAXY_CONQUEST.md).
MAX_SHIPS = 24
# Ship ISRU pacing (2026-12-06): the probe carries its own refinery (the
# p-smelter component of engineering/probe.py). Solar farm ~305 kW at 1 AU,
# ~20 kWh/kg for oxide reduction + electrolysis + liquefaction -> ~15 kg/h
# = 0.25 kg per sim minute. The conversion runs CONTINUOUSLY between pilot
# decisions; a refine action harvests what accumulated since the last one
# (warp-honest: a kyr stride refines the whole batch, real-time refines kg).
SHIP_ISRU_KG_PER_TICK = 0.25

# PHYS stage 8 (spec §14): radiation ageing of the photovoltaic surface.
# The dose is measured in "1-AU years" of full flux: dose += flux * dt,
# where flux ~ 1/a^2 is the same inverse-square normalization the surface
# sun_flux and the solar charge use. The saturating BOL->EOL curve
# (health = 1 - EOL_LOSS*(1-exp(-dose/D0))) lives in units/unit.py -- single
# source for both the surface tick and the fleet-level stride accrual.
# Ship-side accrual is ANALYTIC per stride (warp-honest): dose = rate * ticks.
# Transits spend centuries between stars; class-C: a cruising probe accrues
# at the 1-AU rate (its panels keep facing the sun; the mean system radius
# effect is folded into D0's calibration).
INTRA_CRUISE_MS = 8_000.0  # hops within a star system: months
INTER_CRUISE_MS = 30_000.0  # star-to-star: tens of thousands of years


# PHYS-V2: per-drive interstellar cruise caps (you must be able to brake with
# the propellant you kept, so cruise scales with ue).
ENGINE_CRUISE_MS = dict(CRUISE_CAP_MS)

# DECIDE_EVERY_TICKS (bot poll cadence, 1 sim hour) is imported from core.si (P1-T1).
WARP_FAST_THRESHOLD = 600  # strides above this take the bounded-work path
# Owner directive 2026-12-01: warp must NOT stop the simulation. These cap how
# much work a single huge stride is allowed to do, so millions of years per
# second stay cheap while bots keep deciding and rovers keep digging.
WARP_MAX_DECIDE_ROUNDS = 8
# A rover is a tick-wise state machine (energy gates every action, path
# following is stepwise), so warp cannot multiply its production by dt — it
# has to sub-step. Two hard bounds keep the sub-step honest AND the rover
# ALIVE (bug fix 2026-12-04):
#   - WINDOW: one surface sub-step advances at most WARP_SURFACE_WINDOW
#     sim-minutes (< half a sol). At v3 the 6000-tick windows could land a
#     waiting pack inside one long dark stretch — more drain than a whole
#     battery — and rovers died of energy_starvation at warp, after which
#     the fleet mined nothing.
#   - BUDGET: one warp stride gives each active surface at most
#     WARP_SURFACE_BUDGET ticks of rover work (spread as window-sized steps
#     across the stride), so multi-million-tick strides stay cheap while the
#     depot keeps growing. Small strides run at full speed (budget >= stride);
#     huge strides hold a 1-in-WARP_SURFACE_DUTY sampling duty, the documented
#     class-C warp artifact (spec 11.3).
WARP_SURFACE_WINDOW = 720
WARP_SURFACE_BUDGET = 720
WARP_SURFACE_DUTY = 64
WARP_SURFACE_BUDGET_MAX = 30_000
# P2-T2/P2-T3 (§6.4-6.7): the analytic warp catch-up. Owner-gated flip
# (spec P2-T3: a separate commit after the owner's benchmark acceptance):
# the owner confirmed 2026-12-08 on bf40b9d, so True is now the DEFAULT --
# every active surface advances its RESOURCE layer analytically over the
# complement of the stepwise windows: mining op chains, panel doses, energy
# and thermal stress integrate in closed form with exact-tick events
# (WorldState.catch_up); the rover state machine keeps its stepwise windows
# (§6.4 fallback). With False, _step_fast is bit-identical to the historical
# warp -- the surfaces stay bounded-work frozen between windows (the
# fallback path, class-C #4). WARP_SURFACE_* handles stay the budget source
# in both modes.
ANALYTIC_WARP = True

# P2-T4 (§6.3): scheduler event kinds owned by the universe. Priority 10
# releases arrivals before default-priority work at the same tick. Both are
# physically fixed at launch (cancellable=False, §6.3): a coasting ship
# cannot recall itself, so the analytic walk lands on every arrival exactly.
SHIP_TRANSIT_ARRIVAL = "SHIP_TRANSIT_ARRIVAL"
DRONE_TRANSIT_ARRIVAL = "DRONE_TRANSIT_ARRIVAL"

ROVER_BODY_MASS_KG = 300.0  # must equal units.unit.BODY_MASS_KG

SHIP_COLORS = (
    "#4fc3f7", "#ffb74d", "#81c784", "#f06292", "#9575cd",
    "#4db6ac", "#fff176", "#ff8a65",
)


def rover_unit_id(ship_id: str) -> str:
    return f"{ship_id}-rover"


# ---------------- Мещерский / Циолковский (real formulas) ----------------
# fuel_for_dv / hop_duration_s / speed_at moved to universe/orbits.py (P3-T1)
# and are re-imported at the top -- bodies unchanged, callers unchanged.
def hop_cruise_ms(dep_star_id: str, tgt_star_id: str, engine_name: str = "nuclear-pulse") -> float:
    """Cruise speed: slower inside a system, capped by the drive between stars.

    PHYS-V2: the interstellar cap is per engine family (fusion cruises far
    faster than a pulse drive), which is what finally lets a probe leave Sol.
    """
    if dep_star_id == tgt_star_id:
        return INTRA_CRUISE_MS
    return ENGINE_CRUISE_MS.get(engine_name, INTER_CRUISE_MS)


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


def plan_travel(from_star: Star, to_star: Star, engine_name: str = "nuclear-pulse") -> TravelPlan:
    """Interstellar transfer numbers under the real rocket equation."""
    eng = ENGINES[engine_name]
    dist_m = distance_ly(from_star.position_ly, to_star.position_ly) * LIGHT_YEAR_M
    v = eng.cruise_ms(True)
    total_s = hop_duration_s(dist_m, v, eng.thrust_n / SHIP_DRY_KG)
    years = total_s / YEAR_S
    return TravelPlan(
        from_star_id=from_star.id,
        to_star_id=to_star.id,
        dist_ly=dist_m / LIGHT_YEAR_M,
        duration_ticks=max(1, int(years * TICKS_PER_YEAR)),
        duration_years=years,
        v_max_kms=round(v / 1000.0, 1),
        fuel_kg=fuel_for_dv(SHIP_DRY_KG, 2.0 * v, eng.exhaust_velocity_ms),
    )


# ---------------- DRONE-F: interplanetary drone hops (2026-12) ----------------
# A surface drone (rover-class craft) is a small rocket of its own: nuclear-
# pulse engine module, own tank (ISRU-fed from the depot), body + cargo. Its
# hops mirror the ship mechanics exactly, one class-C level up in honesty:
# three sequential burns (ascent, Hohmann transfer, landing), each priced by
# Tsiolkovsky with the SAME residual mass (body+cargo) because every gram of
# flight propellant is spent before arrival. Intra-system only: a 300 kg rover
# with a 600 kg tank cannot reach another star, and pretending otherwise would
# be fictitious physics (owner instruction "не создавай фиктивную физику").


@dataclass(frozen=True)
class DroneHopPlan:
    """Physics numbers of one drone hop (all SI unless suffixed).

    PHYS stage 3: the propellant is split per burn (ascent / transfer /
    landing, the exact telescoped sequence) -- the split prices the heat each
    burn soaks into the bus and keeps the per-burn accounting auditable.
    """

    from_planet_id: str
    to_planet_id: str
    dv_ascent_kms: float
    dv_transfer_kms: float
    dv_landing_kms: float
    fuel_kg: float
    fuel_ascent_kg: float = 0.0
    fuel_transfer_kg: float = 0.0
    fuel_landing_kg: float = 0.0
    wait_ticks: int = 0
    duration_ticks: int = 1
    duration_days: float = 0.0
    # PHYS stage 9 (spec §7): drop-tank flight record. `fuel_kg` is the WHOLE
    # pool the flight assumes (drop tanks full + core share); the shells of
    # the emptied tanks are shed mid-flight and never reach the arrival books.
    drop_tanks: int = 0
    shells_shed_kg: float = 0.0


@dataclass
class DroneFlight:
    """A drone in transit between two planets of one star system.

    The unit object is frozen aboard (no surface owns it during the coast);
    its brain state, parts wear and cargo survive the hop — only the deposit
    beliefs are reset on arrival (planet-local knowledge).
    """

    unit_id: str
    unit: Any
    from_planet_id: str
    to_planet_id: str
    depart_tick: int
    arrival_tick: int
    wait_ticks: int
    fuel_spent_kg: float
    fuel_left_kg: float
    dv_ascent_kms: float
    dv_transfer_kms: float
    dv_landing_kms: float
    # PHYS stage 3: bus temperature right after the departure burns (deg C);
    # the transit cooldown to the cruise-heater floor is resolved at arrival.
    temp_depart_c: float = 20.0
    temp_landing_kg: float = 0.0  # landing-burn propellant (arrival heat price)
    is_rover_of: str = ""  # ship id when this unit is a ship's rover
    shells_shed_kg: float = 0.0  # PHYS stage 9: drop-tank shells left in space

    def to_view(self, tick: int) -> dict[str, Any]:
        span = max(1, self.arrival_tick - self.depart_tick)
        return {
            "unit_id": self.unit_id,
            "from_planet_id": self.from_planet_id,
            "to_planet_id": self.to_planet_id,
            "depart_tick": self.depart_tick,
            "arrival_tick": self.arrival_tick,
            "progress": min(1.0, max(0.0, (tick - self.depart_tick) / span)),
            "in_window_wait": tick - self.depart_tick < self.wait_ticks,
            "fuel_left_kg": round(self.fuel_left_kg, 1),
            "cargo_kg": round(self.unit.cargo_kg, 2),
            "is_rover_of": self.is_rover_of,
        }


def rover_owner_id(unit_id: str) -> str:
    """Ship id of a ship's rover ("probe-01-c1-rover" -> "probe-01-c1")."""
    suffix = "-rover"
    return unit_id[: -len(suffix)] if unit_id.endswith(suffix) else ""


@dataclass
class Ship:
    """A ship: ORBITING -> TRANSIT -> ORBITING -> LANDED -> ORBITING.

    Propellant (fuel_kg) is spent per Tsiolkovsky on every hop and refilled
    from mined ore on recall (ISRU). Generation (gen) counts lineage depth.

    EVO-V1: every probe carries a GENOME (engine, stages, mass split, traits).
    A child inherits a mutated copy, so generation N+1 is a different vehicle
    and a different pilot policy — that is the von Neumann evolution loop.
    Tank and bay sizes are per-ship now (they come from the genome).

    DRONE-F: the rover is no longer only a passenger. `rover_planet_id` tracks
    where the rover craft currently works ("" = aboard): a rover may be
    dispatched on an interplanetary hop of its own, and the ship reunites with
    it by landing on that planet later.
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
    rover_slots: int = 2  # 2026-12-04: rover complement still owned (aboard)
    rover_planet_id: str = ""  # DRONE-F: where the rover works ("" = aboard)
    build_attempts: int = 0  # every build attempt draws a fresh mutation
    children: int = 0
    last_result: str | None = None  # one-shot action feedback (spec 9.2)
    engine_name: str = "nuclear-pulse"
    genome: Genome = None  # type: ignore[assignment]  # set by spawn_ship
    dry_kg: float = SHIP_DRY_KG
    fuel_cap_kg: float = FUEL_CAP_KG
    hold_cap_kg: float = HOLD_CAP_KG
    stages: int = 1
    # PHYS stage 10: drive modules mounted (cluster). Thrust is additive:
    # the honest liftoff becomes a function of the genome, not a constant.
    engines: int = 1
    hops: int = 0
    # PHYS stage 12 (spec §15 "отказ затрагивает конкретный компонент"): the
    # drive is a CLUSTER of individual modules, each with its own thrust-hours
    # ledger. Every burn banks t into every ALIVE module (they fire together);
    # a module past ENGINE_FAIL_FRACTION x rated is DEAD: it stops firing, the
    # cluster thrust and ue drop, the survivors bank longer burns. The craft is
    # grounded only when the LAST module dies. `engine_s` (the telemetry age
    # of the drive) is derived as the most-worn module's ledger.
    module_s: list[float] = field(default_factory=list)
    # Module indices whose ENGINE_MODULE_FAILED event was emitted already
    # (event bookkeeping; the live truth is module_s vs the fail threshold).
    modules_announced: set[int] = field(default_factory=set)
    # PHYS stage 12 (§15 "утечки"): share of every priced burn that seeps
    # past a defective tank seal (0.0 = sealed). Found by the bench (§16
    # герметичность), fixed by refit. `leaked_kg` is the vented-propellant
    # counter so the mass books close visibly.
    tank_leak_frac: float = 0.0
    leaked_kg: float = 0.0
    # PHYS stage 7 (spec §10.3): irreparable burn-heat fatigue of the bus
    # systems (D(t)+kΔt, spec §4). Grows with every km/s of burn dv; at 1.0
    # the probe is lost (level 4, terminal). Never resets -- the drive can be
    # overhauled, the hull/power/computers age.
    bus_wear: float = 0.0
    # Last tick the onboard ISRU harvested accumulated output (refine).
    refine_tick: int = -1
    # PHYS stage 8 (§14): photovoltaic ageing. panel_dose is "1-AU years"
    # of accumulated flux; health saturates toward the EOL output.
    panel_dose: float = 0.0
    panel_health: float = 1.0
    visited_stars: tuple[str, ...] = ()
    bot: Any = None
    bot_class: Any = None

    def __post_init__(self) -> None:
        if self.genome is None:
            self.genome = Genome.seed_genome()
        if not self.visited_stars:
            self.visited_stars = (self.star_id,)
        if len(self.module_s) != max(1, self.engines):
            # A fresh/legacy construction: every module starts pristine.
            self.module_s = [0.0] * max(1, self.engines)

    @property
    def engine(self) -> EngineSpec:
        return ENGINES.get(self.engine_name, ENGINES["nuclear-pulse"])

    # --- PHYS stage 12: per-module drive ledger (§15) ---------------------
    @property
    def engine_s(self) -> float:
        """Drive age: the most-worn module's thrust seconds (PHYS stage 12).

        The aggregate the ue-degradation telemetry and the §16 service
        decision read. Derived, never stale: banking grows the live modules,
        refit resets the replaced ones, and this follows.
        """
        return max(self.module_s) if self.module_s else 0.0

    @engine_s.setter
    def engine_s(self, value: float) -> None:
        # Legacy/test shim: sets EVERY module (a real ledger edit goes
        # through bank_burn/replace). With the seed's 1-module cluster this
        # is exactly the old single-counter semantics.
        v = max(0.0, float(value))
        if len(self.module_s) != max(1, self.engines):
            self.module_s = [v] * max(1, self.engines)
        else:
            self.module_s = [v] * len(self.module_s)

    def _module_fail_s(self) -> float:
        return ENGINE_FAIL_FRACTION * self.engine.rated_burn_s

    def alive_module_count(self) -> int:
        """Modules still under the hard-failure threshold (they fire)."""
        thr = self._module_fail_s()
        return sum(1 for s in self.module_s if s < thr)

    def bank_burn(self, t: float) -> None:
        """Bank t seconds of thrust into every ALIVE module (§15).

        Modules fire together; the seconds are real thrust time, so the burn
        duration computed on the REDUCED alive cluster is banked into the
        survivors (a lamed cluster works its live modules harder). A module
        that crosses the fail threshold during this burn still banked it --
        it fired -- and is dead for the NEXT burn (class-C: no mid-burn
        thrust transients).
        """
        thr = self._module_fail_s()
        for i, s in enumerate(self.module_s):
            if s < thr:
                self.module_s[i] = s + max(0.0, float(t))

    @property
    def ue_ms(self) -> float:
        """Effective exhaust velocity of the ALIVE cluster (§6 degradation).

        Each module degrades by its OWN hours; the cluster's ue is their
        mean (identical modules, thrust-weighted = arithmetic mean). A bench
        defect or a refit survivor honestly shifts the mean. Grounded (all
        dead): the floor value -- nothing flies on it anyway.
        """
        nominal = self.engine.exhaust_velocity_ms
        thr = self._module_fail_s()
        alive = [s for s in self.module_s if s < thr]
        if not alive:
            alive = list(self.module_s) or [0.0]
        rated = self.engine.rated_burn_s
        mean_factor = sum(
            ue_degradation_factor(s, rated) for s in alive
        ) / len(alive)
        return nominal * mean_factor

    @property
    def engine_hours(self) -> float:
        """Cumulative burn time of the most-worn module, in hours."""
        return self.engine_s / 3600.0

    def burn_time_s(self, dv_ms: float, fuel_burned_kg: float) -> float:
        """Impulsive-burn duration at ignition mass; ALSO banks engine hours.

        t = dv * m0 / F with m0 = dry + hold + propellant (class-C constant
        start mass). The ALIVE modules accumulate the returned seconds (the
        dead ones stopped firing -- stage 12), and the bus banks its
        heat-cycling fatigue (PHYS stage 7, spec §10.3).
        """
        t = burn_time_s(dv_ms, self.thrust_n, self.dry_kg + self.hold_kg + fuel_burned_kg)
        self.bank_burn(t)
        self.bus_wear += BUS_WEAR_PER_DV_KMS * (dv_ms / 1000.0)
        return t

    @property
    def engine_worn_out(self) -> bool:
        """PHYS stage 7/12: the drive resource is spent -- hard failure (§6).

        A module past ENGINE_FAIL_FRACTION of its rated time is dead (it no
        longer fires, the cluster loses its thrust -- stage 12 §15). The
        craft is grounded only when the LAST module is gone; a grounded
        craft can still assemble children in orbit and mine through its
        rovers -- only its own burns are gone.
        """
        return self.alive_module_count() == 0

    @property
    def thrust_n(self) -> float:
        """Cluster thrust: the family thrust times the ALIVE modules (stage 12)."""
        return self.engine.thrust_n * self.alive_module_count()

    def dv_budget_kms(self) -> float:
        """Staged Δv the ship could spend with everything it carries now."""
        return staged_delta_v_kms(
            self.dry_kg + self.hold_kg, self.fuel_kg, self.stages, self.ue_ms / 1_000.0
        )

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
            "hold_cap_kg": round(self.hold_cap_kg, 2),
            "fuel_kg": round(self.fuel_kg, 1),
            "fuel_cap_kg": round(self.fuel_cap_kg, 1),
            # PHYS stage 10: the mounted cluster size (the honest cluster
            # thrust is reported below, next to the drive telemetry).
            "engines": max(1, self.engines),
            "rover_available": self.rover_available,
            "is_bot": self.is_bot,
            "children": self.children,
            "gen": self.gen,
            # Selection channel (EVO-V2): how many stars this ship has
            # actually reached -- the observable fitness its design is
            # judged by, both by other pilots and by the viewer's HUD.
            "visited_stars_n": len(self.visited_stars),
            "color": self.color,
            "engine": self.engine_name,
            "stages": self.stages,
            "dry_kg": round(self.dry_kg, 1),
            "exhaust_velocity_kms": round(self.engine.exhaust_velocity_ms / 1000.0, 1),
            "ue_effective_kms": round(self.ue_ms / 1000.0, 2),
            "engine_hours": round(self.engine_hours, 2),
            "engine_rated_hours": round(self.engine.rated_burn_s / 3600.0, 1),
            "engine_worn": self.engine_worn_out,
            # PHYS stage 12 (§15): the drive is a cluster of individual
            # modules -- the viewer/pilot see how many still fire.
            "modules_ok": self.alive_module_count(),
            "modules_mounted": max(1, self.engines),
            "tank_leak_pct": round(self.tank_leak_frac * 100.0, 1),
            "leaked_kg": round(self.leaked_kg, 1),
            "bus_wear": round(self.bus_wear, 4),
            "panel_health": round(self.panel_health, 4),
            # PHYS stage 10: the honest CLUSTER thrust (modules x family).
            "thrust_kn": round(self.thrust_n / 1000.0, 1),
            "dv_budget_kms": round(self.dv_budget_kms(), 1),
            "speed_kms": round(speed_kms, 2),
            "speed_reference": speed_ref,
            "phase": phase,
            "mass_kg": round(self.dry_kg + self.hold_kg + self.fuel_kg, 1),
            "traits": self.genome.traits,
            "tech": tech_level(sim),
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
            total_s = (self.arrival_tick - self.depart_tick) * TICK_SECONDS
            t_since = (tick - self.depart_tick) * TICK_SECONDS
            if dep_star == tgt_star:
                # Intra-system: the craft is ON the Hohmann transfer
                # ellipse — vis-viva gives the true speed (2026-12-04:
                # this replaces the fictitious 8 km/s cruise cap).
                dep = sim.planet(self.depart_planet_id)
                tgt = sim.planet(self.target_planet_id)
                mu = star_mu(sim.stars[dep_star])
                r1 = dep.a_au * AU_M
                r2 = tgt.a_au * AU_M
                a_t = 0.5 * (r1 + r2)
                ecc = abs(r2 - r1) / (r1 + r2)
                f = (t_since - self.wait_ticks * TICK_SECONDS) / max(
                    1.0, total_s - self.wait_ticks * TICK_SECONDS
                )
                f = min(1.0, max(0.0, f))
                # Kepler: M = pi*f on the transfer half-orbit, Newton for E.
                mean_a = math.pi * f
                ex_anom = mean_a
                for _ in range(4):
                    ex_anom -= (ex_anom - ecc * math.sin(ex_anom) - mean_a) / (
                        1.0 - ecc * math.cos(ex_anom)
                    )
                r_now = a_t * (1.0 - ecc * math.cos(ex_anom))
                spd = math.sqrt(mu * (2.0 / r_now - 1.0 / a_t))
                phase = "boost" if f < 0.02 else ("braking" if f > 0.98 else "coast")
                return spd / 1000.0, "star frame (Hohmann)", phase
            v = hop_cruise_ms(dep_star, tgt_star, self.engine_name)
            a = engine.thrust_n / max(1.0, self.dry_kg + self.hold_kg + self.fuel_kg)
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
        m_planet = planet_mass_kg(planet)
        v_local_ms = math.sqrt(G_MS2 * m_planet / r_m)
        v_total = math.hypot(v_star_ms, v_local_ms)
        ref = f"orbit of {planet.name}"
        phase = f"v★={v_star_ms / 1000.0:.1f} + v⊕={v_local_ms / 1000.0:.2f} km/s"
        return v_total / 1000.0, ref, phase



class SimState:
    """Universe + fleet + lazily-generated per-planet surfaces (decision 16)."""

    scenario_id = "astro-v3"

    def __init__(self, seed: int, size: int = terrain_mod.DEFAULT_WIDTH) -> None:
        self.seed = int(seed)
        self.size = int(size)
        self.tick = 0  # epoch: the first-generation launch (owner directive)
        self.stars, self.planets_by_star = build_universe(seed)
        self.ships: dict[str, Ship] = {}
        self.surfaces: dict[str, Any] = {}
        # P1-T3: the boundary contract's lease registry. A lease REGISTERS the
        # parameters a surface was built from (the seed it names is validated
        # against the derived one); it never alters construction (behavior
        # unchanged, phase_plan_1_3.md P1-T3).
        self.leases: dict[str, SurfaceLease] = {}
        # P2-T4 (§6.5): the universe's future-event clock. Every transit
        # launch registers its physically-fixed arrival; the analytic warp
        # plans each jump with adaptive_step() from the scheduler's horizon
        # so no significant event is ever crossed (§6.6). The fallback warp
        # keeps the historical arrival scan (byte-identical, ANALYTIC_WARP
        # stays False until the P2-T3 owner gate).
        self.scheduler = EventScheduler(start_time=0)
        self.pending: list[dict[str, Any]] = []
        self._spawn_counter = 0
        self._drone_counter = 0  # DRONE-F: globally unique standalone drone ids
        self.drone_flights: dict[str, DroneFlight] = {}  # unit_id -> in transit
        # 2026-12-04: fleet-level production waste (§9.2 swarf/slag; vented
        # in orbit like jettisoned cargo, and counted so a test can pin
        # ore_in == hardware_out + waste).
        self.production_waste_kg = 0.0
        # Viewer genealogy (2026-12-06): every probe ever spawned or built,
        # with its parent link, and every terminal record. `ships` holds only
        # the living (a death deletes the entry); the family tree of the run
        # is history and must survive the ship it describes. View-only data:
        # nothing in the physics reads it (firewall I-1 stays intact).
        self.births: dict[str, dict[str, Any]] = {}
        self.deaths: dict[str, dict[str, Any]] = {}
        self._intel = self._build_intel()

    @classmethod
    def create(cls, seed: int, size: int = terrain_mod.DEFAULT_WIDTH) -> SimState:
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
                # PHYS stage 10 (design-for-mission): surface gravity and the
                # low-orbit speed are PUBLIC world facts the same way periods
                # and temperatures are -- a mother probe prices a child's
                # honest liftoff against them (the sim still validates every
                # blueprint -- firewall I-1).
                "gravity_ms2": round(surface_gravity_ms2(p), 3),
                "v_orb_ms": round(low_orbit_speed_ms(p), 1),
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
        """Keplerian phase (P3-T1: the math lives in universe.orbits)."""
        return planet_angle_orbit(
            planet, self.tick if tick is None else tick
        )

    def planet_pos_au(self, planet: Planet, tick: int | None = None) -> tuple[float, float, float]:
        """Position in galactic AU coordinates (orbital plane = XY)."""
        return planet_pos_orbit(
            self.stars[planet.star_id], planet, self.tick if tick is None else tick
        )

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
        genome: Genome | None = None,
        parent_id: str = "",
        engine_s: float = 0.0,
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
        )
        # EVO-V1: the genome defines the vehicle (2026-12-04: a >=100 t
        # tonnage machine; the seed genome is the reference probe build).
        ship.genome = (genome or Genome.seed_genome()).clamp_to_tech(tech_level(self))
        ship.engine_name = ship.genome.engine_name
        ship.stages = ship.genome.stages
        ship.dry_kg = ship.genome.dry_kg
        ship.rover_slots = ship.genome.rover_count
        ship.fuel_cap_kg = ship.genome.fuel_cap_kg
        ship.hold_cap_kg = ship.genome.hold_cap_kg
        # PHYS stage 10: the mounted cluster comes from the genome too.
        ship.engines = max(1, min(ENGINE_CLUSTER_MAX, int(ship.genome.engines)))
        ship.fuel_kg = min(ship.fuel_cap_kg, max(0.0, fuel_kg))
        # PHYS stage 11: a bench-tested module starts with the hours its
        # acceptance fire measured (0.0 for a clean bench). PHYS stage 12:
        # the bench samples ONE unit of the batch -- the seeded hours go to
        # the first module, the rest start pristine (an honest batch is not
        # uniformly defective).
        bench_s = max(0.0, float(engine_s))
        ship.module_s = [bench_s] + [0.0] * (max(1, ship.engines) - 1)
        ship.modules_announced = set()
        self._spawn_counter += 1
        if bot_class is not None:
            ship.bot_class = bot_class
            gen_rng = generator(stream_seed(self.seed, f"bot:{ship_id}"))
            from vnp_sim.universe.bots import DeterministicRng

            try:
                ship.bot = bot_class(
                    ship_id=ship_id,
                    intel=self._intel,
                    rng=DeterministicRng(gen_rng),
                    genome=ship.genome,
                )
            except TypeError:
                # Pre-EVO bot: still valid, it just cannot see its own genome.
                ship.bot = bot_class(
                    ship_id=ship_id,
                    intel=self._intel,
                    rng=DeterministicRng(gen_rng),
                )
        self.ships[ship_id] = ship
        # Lineage registry (viewer genealogy): record the birth BEFORE the
        # SHIP_SPAWNED event so the tree is never missing a shipped id.
        self.births[ship_id] = {
            "parent": parent_id,
            "gen": gen,
            "tick": self.tick,
            "engine": ship.engine_name,
            "stages": ship.stages,
            "dry_kg": ship.dry_kg,
            "fuel_cap_kg": ship.fuel_cap_kg,
            "star_id": star_id,
            "planet_id": planet_id,
            "is_bot": is_bot,
        }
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

    def lineage_view(self) -> list[dict[str, Any]]:
        """The full family tree of the run (viewer-only data, I-8-safe).

        Every probe ever spawned/built: parent link ("" = first generation),
        birth tick, terminal record for the dead, and LIVE telemetry for the
        living (state, route, ETA) so the viewer's summary can answer "who
        flies where" without a second protocol message.
        """
        children_of: dict[str, list[str]] = {}
        for sid, b in self.births.items():
            children_of.setdefault(b["parent"], []).append(sid)
        out: list[dict[str, Any]] = []
        for sid, b in self.births.items():
            ship = self.ships.get(sid)
            death = self.deaths.get(sid)
            kids = sorted(children_of.get(sid, []))
            if ship is not None:
                live = {
                    "alive": True,
                    "state": ship.state,
                    "star_id": ship.star_id,
                    "planet_id": ship.planet_id,
                    "target_planet_id": ship.target_planet_id,
                    "depart_tick": ship.depart_tick if ship.state == "TRANSIT" else 0,
                    "arrival_tick": ship.arrival_tick if ship.state == "TRANSIT" else 0,
                    "fuel_kg": round(ship.fuel_kg, 1),
                    "hold_kg": round(ship.hold_kg, 1),
                    "visited_stars_n": len(ship.visited_stars),
                    "engine_worn": ship.engine_worn_out,
                    # PHYS stage 12 (§15): the tech passport shows the honest
                    # per-module drive state and the tank condition.
                    "modules_ok": ship.alive_module_count(),
                    "modules_mounted": max(1, ship.engines),
                    "tank_leak_pct": round(ship.tank_leak_frac * 100.0, 1),
                    "bus_wear": round(ship.bus_wear, 4),
                    "panel_health": round(ship.panel_health, 4),
                    "engine_hours": round(ship.engine_hours, 2),
                }
            else:
                live = {
                    "alive": False,
                    "state": death["state"] if death else "",
                    "star_id": death["star_id"] if death else b["star_id"],
                    "planet_id": death["planet_id"] if death else b["planet_id"],
                    "target_planet_id": "",
                    "depart_tick": 0,
                    "arrival_tick": 0,
                    "fuel_kg": 0.0,
                    "hold_kg": 0.0,
                    "visited_stars_n": None,
                    "engine_worn": False,
                    "modules_ok": 0,
                    "modules_mounted": None,
                    "tank_leak_pct": None,
                    "bus_wear": 1.0,
                    "panel_health": None,
                    "engine_hours": None,
                }
            out.append(
                {
                    "id": sid,
                    "parent": b["parent"],
                    "gen": b["gen"],
                    "born_tick": b["tick"],
                    "engine": b["engine"],
                    "stages": b["stages"],
                    "dry_kg": b["dry_kg"],
                    "fuel_cap_kg": b["fuel_cap_kg"],
                    "birth_star_id": b["star_id"],
                    "is_bot": b["is_bot"],
                    "children": kids,
                    "death_tick": death["tick"] if death else None,
                    "death_cause": death["cause"] if death else None,
                    **live,
                }
            )
        return out

    # ---------------- PHYS stage 8: panel ageing (§14) ----------------
    def _age_ship_panels(self, ship: Ship, n_ticks: int) -> None:
        """Accrue n sim-minutes of radiation dose on the ship's panels.

        Flux factor by mission phase (class-C, documented): LANDED/ORBITING
        pay by their planet's orbital radius (1/a^2, the same inverse-square
        law the surface's sun_flux obeys); TRANSIT pays the 1-AU rate -- the
        cruise decades dominate fleet age, and the calibration of D0 already
        assumes full-flux exposure.
        """
        if n_ticks <= 0 or ship.panel_health is None:
            return
        if ship.state == "TRANSIT" or not ship.planet_id:
            flux_factor = 1.0
        else:
            try:
                a_au = self.planet(ship.planet_id).a_au
            except KeyError:
                flux_factor = 1.0
            else:
                flux_factor = 1.0 / max(0.05, a_au * a_au)
        dose = flux_factor * (n_ticks / TICKS_PER_YEAR)
        ship.panel_dose += dose
        ship.panel_health = panel_health_of_dose(ship.panel_dose)

    # ---------------- surfaces (lazy, frozen when inactive) ----------------
    def get_surface(self, planet_id: str, lease: SurfaceLease | None = None):
        """Lazy-build the planet's WorldState from (seed, planet_id).

        P1-T3: an optional `SurfaceLease` attaches the boundary contract to
        the attach seam. The lease REGISTERS the truth parameters -- it is
        validated against the seed the surface is actually derived from and
        stored in `self.leases`; it never alters the construction. `lease=None`
        (and the pre-lease call shape) is bit-identical to the historical
        behavior.
        """
        if lease is not None:
            if lease.planet_id != planet_id:
                raise ValueError(
                    f"lease is for {lease.planet_id!r}, not {planet_id!r}"
                )
            derived = stream_seed(self.seed, f"surface:{planet_id}")
            if lease.landscape_seed != derived:
                raise ValueError(
                    f"lease names landscape_seed={lease.landscape_seed}, but the "
                    f"surface of {planet_id!r} derives {derived} (the lease "
                    "registers truth parameters, it cannot rewrite them)"
                )
            self.leases[planet_id] = lease
        if planet_id not in self.surfaces:
            from vnp_sim.world.state import WorldState

            planet = self.planet(planet_id)
            rngs = RngRegistry(stream_seed(self.seed, f"surface:{planet_id}"))
            self.surfaces[planet_id] = WorldState(
                rngs,
                terrain_mod.SurfaceParams(
                    radius_km=planet.radius_km,
                    gravity_ms2=planet.gravity_ms2,
                    temp_c=planet.temp_c,
                    age_gyr=planet.age_gyr,
                    resource_rich=planet.resource_rich,
                    landscape=planet.landscape,
                ),
                width=self.size,
                height=max(1, self.size // 2),
            )
        return self.surfaces[planet_id]

    # ---------------- viewer imagery (survey map + local 3D patch) ----------
    def get_map_png(self, planet_id: str) -> tuple[bytes, dict[str, Any]]:
        """The planet's whole-surface survey chart, cached per session.

        One-time generation cost of a few seconds per planet; the result is
        presentation truth (the same crater population, heights and masks the
        simulation runs on) and never touches the surface's rng streams.
        """
        cache: dict[str, tuple[bytes, dict[str, Any]]] = getattr(
            self, "_map_cache", None
        ) or {}
        self._map_cache = cache
        if planet_id not in cache:
            from vnp_sim.world import mapgen

            cache[planet_id] = mapgen.generate_map(
                self.get_surface(planet_id), self.seed, planet_id
            )
        return cache[planet_id]

    def region_patch(self, planet_id: str, cx: int, cy: int, lod: bool = False) -> dict[str, Any]:
        """Small true-scale 3D terrain section (mapgen.region_patch wrapper).

        lod=True: a quarter-resolution neighbour patch for the client's
        streaming ring (no horizon ring, a fraction of the JSON).
        """
        from vnp_sim.world import mapgen

        return mapgen.region_patch(
            self.get_surface(planet_id), self.seed, planet_id, cx, cy, lod=lod
        )

    def _ship_planet(self, ship: Ship) -> Planet:
        return self.planet(ship.planet_id)

    # ---------------- ship actions (validated by the sim, firewall I-1) ----
    def _window_wait_ticks(self, dep: Planet, tgt: Planet) -> int | None:
        """Ticks until the Hohmann departure window opens (closed form).

        P3-T1: the O(1) phase solver lives in universe.orbits; this delegate
        supplies the star, the two bodies and the current epoch.
        """
        return window_ticks_orbit(
            self.stars[dep.star_id], dep, tgt, self.tick
        )

    def travel_to_planet(self, ship_id: str, planet_id: str) -> bool:
        """A hop under real mechanics: Hohmann burn + capture (intra-system)
        or boost-cruise-brake (interstellar). Fuel is spent, or refusal."""
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if ship.engine_worn_out:
            # PHYS stage 7: a spent drive refuses ignition BEFORE any fuel
            # is booked (spec §10.3 level 3: loss of the main equipment).
            return self._fail(ship, "engine_worn_out")
        try:
            target = self.planet(planet_id)
        except KeyError:
            return self._fail(ship, "invalid_target")
        if planet_id == ship.planet_id:
            return self._fail(ship, "already_there")
        dep = self._ship_planet(ship)
        engine = ship.engine
        final_mass = ship.dry_kg + ship.hold_kg
        # A trip must leave the ship able to DEORBIT at the destination, not
        # just to reach it: a probe that arrives in orbit with no landing fuel
        # is stranded (it can mine nothing and can neither build nor leave).
        # PHYS stage 10: the landing reserve is the HONEST descent ticket at
        # the TARGET world (its gravity, the ship's cluster thrust). A craft
        # that physically cannot land there refuses the hop before burning
        # anything -- honest, instead of stranding it in a new orbit.
        landing_ticket = surface_burn_ticket(
            final_mass,
            low_orbit_speed_ms(target),
            ship.thrust_n,
            surface_gravity_ms2(target),
            ship.ue_ms,
            ship.stages,
            phase="landing",
        )
        if landing_ticket is None:
            return self._fail(ship, "landing_impossible")
        landing_fuel = landing_ticket[1]

        if dep.star_id == target.star_id:
            # --- Intra-system: classic Hohmann between circular orbits ---
            mu = star_mu(self.stars[dep.star_id])
            dv_ms, t_h_s = hohmann(dep.a_au, target.a_au, mu)
            wait_ticks = self._window_wait_ticks(dep, target)
            if wait_ticks is None:
                return self._fail(ship, "no_transfer_window")
            # PHYS stage 4: the stack pays by the STAGED inverse -- a designed
            # multi-module probe sheds spent modules instead of hauling them
            # as dead mass. stages == 1 reduces to the textbook equation.
            fuel_req = staged_fuel_for_dv(
                final_mass, dv_ms, ship.ue_ms, ship.stages
            )
            # PHYS stage 12 (§15): a leaking seal passes extra propellant on
            # every burn -- the departure surcharge AND the honest landing
            # reserve (the arrival descent leaks too) ride in the tank.
            leak_dep = self._leak_kg(ship, fuel_req)
            leak_land = self._leak_kg(ship, landing_fuel)
            if ship.fuel_kg + 1e-9 < fuel_req + leak_dep + landing_fuel + leak_land:
                return self._fail(ship, "not_enough_fuel")
            total_s = wait_ticks * TICK_SECONDS + t_h_s
            duration_ticks = max(1, int(total_s / TICK_SECONDS))
            ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
            # PHYS stage 3: the departure burn runs on the ship's own drive.
            ship.burn_time_s(dv_ms, fuel_req)
            leak = self._charge_leak(ship, fuel_req)
            self._announce_module_failures(ship)
            ship.state = "TRANSIT"
            ship.depart_planet_id = dep.id
            ship.target_planet_id = planet_id
            ship.depart_tick = self.tick
            ship.wait_ticks = wait_ticks
            ship.arrival_tick = self.tick + duration_ticks
            # P2-T4: the arrival is physically fixed once launched -- the
            # scheduler holds it as a non-cancellable horizon the analytic
            # walk lands on exactly (§6.6: never cross a significant event).
            self.scheduler.schedule(
                ship.arrival_tick,
                priority=10,
                source="universe:transit",
                kind=SHIP_TRANSIT_ARRIVAL,
                params={"ship_id": ship.id},
                cancellable=False,
            )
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
                leaked_kg=round(leak, 1),
                transfer="hohmann",
            )
            return True

        # --- Interstellar: 1 g boosts + 0.2 c-capped cruise (class-C) ---
        from_pos = self.planet_pos_au(dep)
        to_pos = self.planet_pos_au(target)
        dist_m = math.dist(from_pos, to_pos) * AU_M
        v = hop_cruise_ms(dep.star_id, target.star_id, ship.engine_name)
        dv = 2.0 * v
        # PHYS stage 4: interstellar ticket priced by the staged inverse too
        # (see the intra-system branch); the landing reserve below stays on
        # the non-staged equation, which is conservative for the bus.
        fuel_req = staged_fuel_for_dv(final_mass, dv, ship.ue_ms, ship.stages)
        # PHYS stage 12 (§15): the leak surcharge rides with the ticket and
        # the landing reserve, exactly like the intra-system branch.
        leak_dep = self._leak_kg(ship, fuel_req)
        leak_land = self._leak_kg(ship, landing_fuel)
        if ship.fuel_kg + 1e-9 < fuel_req + leak_dep + landing_fuel + leak_land:
            return self._fail(ship, "not_enough_fuel")
        accel = engine.thrust_n / (final_mass + fuel_req)
        total_s = hop_duration_s(dist_m, v, accel)
        duration_ticks = max(1, int(total_s / TICK_SECONDS))
        ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
        # PHYS stage 3: boost + brake both run this drive (dv = out and back).
        ship.burn_time_s(dv, fuel_req)
        leak = self._charge_leak(ship, fuel_req)
        self._announce_module_failures(ship)
        ship.state = "TRANSIT"
        ship.depart_planet_id = dep.id
        ship.target_planet_id = planet_id
        ship.depart_tick = self.tick
        ship.wait_ticks = 0
        ship.arrival_tick = self.tick + duration_ticks
        # P2-T4: same registration as the intra-system branch above.
        self.scheduler.schedule(
            ship.arrival_tick,
            priority=10,
            source="universe:transit",
            kind=SHIP_TRANSIT_ARRIVAL,
            params={"ship_id": ship.id},
            cancellable=False,
        )
        self._emit(
            "SHIP_DEPARTED",
            ship_id=ship_id,
            from_planet=dep.id,
            to_planet=planet_id,
            duration_years=round(total_s / YEAR_S, 4),
            duration_days=round(total_s / 86400.0, 2),
            dist_au=round(dist_m / AU_M, 3),
            fuel_spent_kg=round(fuel_req, 1),
            leaked_kg=round(leak, 1),
            cruise_kms=round(v / 1000.0, 1),
            transfer="boost-cruise-brake",
        )
        return True

    def travel_to(self, ship_id: str, star_id: str) -> bool:
        """Convenience: fly to a star's most temperate planet."""
        if star_id not in self.stars:
            return self._fail(self.ships[ship_id], "invalid_target")
        return self.travel_to_planet(ship_id, self.best_planet_of(star_id).id)

    # ---------------- DRONE-F: interplanetary drone hops ----------------
    def drone_hop_plan(
        self, dep: Planet, tgt: Planet, unit: Any, out: dict[str, str] | None = None
    ) -> DroneHopPlan | None:
        """Physics of a drone hop: honest ascent + Hohmann + honest landing.

        PHYS stage 9 (spec §7/§8/§11.2): the ascent dv is the HONEST
        Meshchersky launch (`ascent_dv_ms`) -- gravity losses priced from the
        craft's REAL ignition stack (body incl. drop-tank shells + cargo + the
        whole loaded pool -- every gram aboard lifts off) and the drive's real
        thrust; refused (math.inf) when the stack's TWR cannot climb. PHYS
        stage 10: the LANDING is honest now too (`landing_dv_ms`) -- the old
        1.0 x v_orb was the T->infinity ideal (optimistic physics, honesty
        audit 2026-12-07); a descent that cannot arrest the fall is refused
        ("landing_impossible").

        The plan prices the STANDARD flight (spec §7): the craft loads exactly
        what the flight burns (pool = ticket, dry arrival), so the plan is
        INDEPENDENT of the current tank state -- menus stay stable while the
        tank is empty, and the dispatcher demands the ticket with a plain
        `fuel_now >= ticket` check. The ticket is a fixed point (the honest
        ascent dv depends on the loaded pool, the pool on the ascent dv;
        monotone, converged by iteration). A pilot who flies with MORE than
        the ticket carries reserve -- the ascent of the actual (heavier)
        stack is then slightly pricier than priced, the same documented
        class-C undercharge the legacy model had.

        Returns None when the transfer window never opens (degenerate orbits).
        Physics refusals (honest ascent/landing impossible / target
        unreachable) come back as None with `out["refusal"]` set
        ("too_heavy_to_lift" / "landing_impossible" / "unreachable") -- the
        dispatcher turns them into ACTION_FAILED events.
        """
        eng = ENGINES.get(getattr(unit, "engine_name", ""), ENGINES[DRONE_ENGINE_NAME])
        # PHYS stage 3: a worn drive pays MORE (effective ue, §6).
        ue = getattr(unit, "effective_ue_ms", None) or eng.exhaust_velocity_ms
        n_tanks = int(getattr(unit, "drop_tanks", 0) or 0)
        shell = DROP_TANK_SHELL_KG
        core_body = unit.body_mass_kg - n_tanks * shell  # shells ride in body
        cargo = unit.cargo_kg
        base = core_body + cargo  # the residual that must survive the flight
        mu = star_mu(self.stars[dep.star_id])
        dv_hoh_ms, t_h_s = hohmann(dep.a_au, tgt.a_au, mu)
        wait = self._window_wait_ticks(dep, tgt)
        if wait is None:
            return None
        v_orb_dep = low_orbit_speed_ms(dep)
        g_dep = surface_gravity_ms2(dep)
        thrust = eng.thrust_n
        v_orb_tgt = low_orbit_speed_ms(tgt)
        g_tgt = surface_gravity_ms2(tgt)

        # JOINT fixed point (PHYS stage 10): the honest ascent, the honest
        # landing and the ticket pool close on EACH OTHER. The flight starts
        # with the lift-off, so a stack that cannot climb reports
        # too_heavy_to_lift first; a stack that cannot arrest the descent
        # reports landing_impossible. Every dv is priced from the plan's OWN
        # stacks: the ascent from base + shells + the priced pool, the
        # landing from base + the plan's own landing-phase share (the
        # standard flight arrives with exactly that fuel aboard), and the
        # pool buys the whole dv_total through the drop-tank sequence.
        # Monotone maps, converged to float precision (audit tests re-derive
        # the plan at rel 1e-9 from these very formulas).
        land_fuel = fuel_for_dv(base, LOSS_LANDING * v_orb_tgt, ue)
        pool = fuel_for_dv(base, dv_hoh_ms + LOSS_LANDING * v_orb_tgt, ue)
        dv_asc = dv_land = math.inf
        for _ in range(200):
            # The ascent is priced first inside each pass: its refusal is the
            # flight's honest FIRST answer (the lift-off starts the flight).
            dv_asc = ascent_dv_ms(
                v_orb_dep, base + n_tanks * shell + pool, thrust, g_dep
            )
            if math.isinf(dv_asc):
                if out is not None:
                    out["refusal"] = "too_heavy_to_lift"
                return None  # honest refusal: this stack cannot climb here
            dv_land = landing_dv_ms(v_orb_tgt, base + land_fuel, thrust, g_tgt)
            if math.isinf(dv_land):
                if out is not None:
                    out["refusal"] = "landing_impossible"
                return None  # honest refusal: this stack cannot land there
            dv_total = dv_asc + dv_hoh_ms + dv_land
            new_pool = drop_tank_fuel_for_dv(
                core_body, cargo, n_tanks, shell, DROP_TANK_CAP_KG, dv_total, ue
            )
            if math.isinf(new_pool):
                if out is not None:
                    out["refusal"] = "unreachable"
                return None  # unreachable even in theory with this drive
            walk = drop_tank_walk(
                core_body, cargo, n_tanks, shell, DROP_TANK_CAP_KG,
                new_pool, ue, (dv_asc, dv_hoh_ms, dv_land),
            )
            new_land = walk["fuel_by_phase"][2]
            if (
                abs(new_pool - pool) < 1e-9
                and abs(new_land - land_fuel) < 1e-9
            ):
                pool = new_pool
                land_fuel = new_land
                break
            pool = new_pool
            land_fuel = new_land
        else:
            if out is not None:
                out["refusal"] = "unreachable"
            return None  # the fixed point did not settle: refuse (honest)
        # Exact closure: both dv's are re-derived from the plan's OWN stacks.
        dv_asc = ascent_dv_ms(
            v_orb_dep, base + n_tanks * shell + pool, thrust, g_dep
        )
        dv_land = landing_dv_ms(v_orb_tgt, base + land_fuel, thrust, g_tgt)
        if math.isinf(dv_asc):
            if out is not None:
                out["refusal"] = "too_heavy_to_lift"
            return None
        if math.isinf(dv_land):
            if out is not None:
                out["refusal"] = "landing_impossible"
            return None
        dv_total = dv_asc + dv_hoh_ms + dv_land
        # Per-burn split + shed accounting of the STANDARD flight (pool =
        # ticket, dry arrival): tanks fill from the ticket in feed order and
        # a tank the ticket empties sheds its shell.
        walk = drop_tank_walk(
            core_body,
            cargo,
            n_tanks,
            shell,
            DROP_TANK_CAP_KG,
            pool,
            ue,
            (dv_asc, dv_hoh_ms, dv_land),
        )
        f_asc, f_hoh, f_land = walk["fuel_by_phase"]
        total_s = wait * TICK_SECONDS + t_h_s
        return DroneHopPlan(
            from_planet_id=dep.id,
            to_planet_id=tgt.id,
            dv_ascent_kms=round(dv_asc / 1000.0, 2),
            dv_transfer_kms=round(dv_hoh_ms / 1000.0, 2),
            dv_landing_kms=round(dv_land / 1000.0, 2),
            fuel_kg=pool,
            fuel_ascent_kg=f_asc,
            fuel_transfer_kg=f_hoh,
            fuel_landing_kg=f_land,
            wait_ticks=wait,
            duration_ticks=max(1, int(total_s / TICK_SECONDS)),
            duration_days=round(total_s / 86400.0, 2),
            drop_tanks=n_tanks,
            shells_shed_kg=walk["shells_shed_kg"],
        )

    def drone_travel_to_planet(self, planet_id: str, unit_id: str, target_planet_id: str) -> bool:
        """Dispatch a surface drone on an intra-system hop (DRONE-F).

        Validation is the sim's (firewall I-1): alive drone, same star,
        transfer window, tank range, exact Tsiolkovsky fuel. On success the
        origin surface exports the body+cargo (ledger), the unit object goes
        aboard DroneFlight, and the ship pairing (if any) follows the rover.
        Refusals become ACTION_FAILED events with one-shot unit feedback.
        """
        surface = self.get_surface(planet_id)
        unit = surface.units.get(unit_id)
        try:
            dep = self.planet(planet_id)
            tgt = self.planet(target_planet_id)
        except KeyError:
            if unit is not None:
                unit.last_result = "invalid_target"
            self._emit("ACTION_FAILED", unit_id=unit_id, reason="invalid_target")
            return False
        if unit is None or not unit.alive:
            self._emit("ACTION_FAILED", unit_id=unit_id, reason="no_such_drone")
            return False
        if getattr(unit, "engine_worn_out", False):
            # PHYS stage 3 (§6): a failed drive is a grounded craft. The rover
            # can still drive and mine; it just cannot fly between planets.
            unit.last_result = "engine_worn_out"
            self._emit("ACTION_FAILED", unit_id=unit_id, reason="engine_worn_out")
            return False
        if unit_id in self.drone_flights:
            unit.last_result = "drone_in_flight"
            self._emit("ACTION_FAILED", unit_id=unit_id, reason="drone_in_flight")
            return False
        if target_planet_id == planet_id:
            unit.last_result = "already_there"
            self._emit("ACTION_FAILED", unit_id=unit_id, reason="already_there")
            return False
        if tgt.star_id != dep.star_id:
            unit.last_result = "interstellar_unsupported"
            self._emit(
                "ACTION_FAILED", unit_id=unit_id, reason="interstellar_unsupported"
            )
            return False
        refusal: dict[str, str] = {}
        plan = self.drone_hop_plan(dep, tgt, unit, refusal)
        if plan is None:
            # PHYS stage 9: a physics refusal (honest ascent impossible /
            # target unreachable) reports its own reason; only a degenerate
            # orbit pair keeps the legacy window reason.
            reason = refusal.get("refusal", "no_transfer_window")
            unit.last_result = reason
            self._emit("ACTION_FAILED", unit_id=unit_id, reason=reason)
            return False
        if unit.fuel_kg + 1e-9 < plan.fuel_kg:
            unit.last_result = "not_enough_fuel"
            self._emit(
                "ACTION_FAILED",
                unit_id=unit_id,
                reason="not_enough_fuel",
                fuel_needed_kg=round(plan.fuel_kg, 1),
                fuel_has_kg=round(unit.fuel_kg, 1),
            )
            return False
        fuel_left = max(0.0, unit.fuel_kg - plan.fuel_kg)
        # The launch/landing burns stress the chassis (class-C wear event).
        surface._apply_wear(unit, "chassis", DRONE_BURN_WEAR, surface._pending)
        # PHYS stage 3 (§6): the drive itself takes its resource wear, priced
        # by the dv the hop delivers (pulse-plate / chamber fatigue).
        dv_total_kms = (
            plan.dv_ascent_kms + plan.dv_transfer_kms + plan.dv_landing_kms
        )
        surface._apply_wear(
            unit,
            "engine",
            DRONE_ENGINE_WEAR_PER_DV_KMS * dv_total_kms,
            surface._pending,
        )
        # PHYS stage 3 (§13): ascent + departure burns soak heat into the bus
        # (lumped node). The hours above the tightest component limit wear the
        # hot parts -- priced exactly here from the radiator cool rate, because
        # the unit leaves the surface's tick loop for the coast.
        heat_j = (plan.fuel_ascent_kg + plan.fuel_transfer_kg) * DRONE_BURN_SOAK_J_PER_KG
        unit.temp_c += heat_j / DRONE_BUS_CP_J_K
        if unit.temp_c > DRONE_HOT_CLAMP_C:
            hot_ticks = (unit.temp_c - DRONE_HOT_CLAMP_C) / DRONE_COOL_K_PER_TICK
            hot_wear = DRONE_HOT_WEAR_PER_TICK * hot_ticks
            for part in DRONE_HOT_WEAR_PARTS:
                surface._apply_wear(unit, part, hot_wear, surface._pending)
        surface.export_unit(unit_id)  # body + cargo leave the origin's books
        # PHYS stage 9 (spec §7): the emptied drop tanks shed their shells
        # mid-flight. The books follow the ACTUAL load (a pilot may carry
        # reserve above the ticket): the shed count is the walk over the real
        # pool with the same ticket. Menu and flight agree whenever the pilot
        # loads exactly the ticket (the standard flight, the common case --
        # the drones refuel to the ticket before dispatching).
        shed_kg = plan.shells_shed_kg
        if plan.drop_tanks and abs(unit.fuel_kg - plan.fuel_kg) > 1e-6:
            shed_kg = drop_tank_walk(
                unit.body_mass_kg - plan.drop_tanks * DROP_TANK_SHELL_KG,
                unit.cargo_kg,
                plan.drop_tanks,
                DROP_TANK_SHELL_KG,
                DROP_TANK_CAP_KG,
                unit.fuel_kg,
                1.0,  # ue is irrelevant to the shed accounting (content vs burn)
                (),
                plan.fuel_kg,
            )["shells_shed_kg"]
        if shed_kg > 0.0:
            unit.body_mass_kg = max(1.0, unit.body_mass_kg - shed_kg)
        unit.fuel_kg = fuel_left
        unit.hops += 1
        ship_id = rover_owner_id(unit_id)
        is_rover = bool(ship_id and ship_id in self.ships)
        if is_rover:
            self.ships[ship_id].rover_planet_id = target_planet_id
            self._emit(
                "ROVER_DISPATCHED",
                ship_id=ship_id,
                unit_id=unit_id,
                from_planet=planet_id,
                to_planet=target_planet_id,
            )
        self.drone_flights[unit_id] = DroneFlight(
            unit_id=unit_id,
            unit=unit,
            from_planet_id=planet_id,
            to_planet_id=target_planet_id,
            depart_tick=self.tick,
            arrival_tick=self.tick + plan.duration_ticks,
            wait_ticks=plan.wait_ticks,
            fuel_spent_kg=plan.fuel_kg,
            fuel_left_kg=fuel_left,
            dv_ascent_kms=plan.dv_ascent_kms,
            dv_transfer_kms=plan.dv_transfer_kms,
            dv_landing_kms=plan.dv_landing_kms,
            temp_depart_c=unit.temp_c,
            temp_landing_kg=plan.fuel_landing_kg,
            is_rover_of=ship_id if is_rover else "",
            shells_shed_kg=shed_kg,
        )
        # P2-T4: register the drone arrival the same way (physically fixed,
        # non-cancellable; the analytic walk lands on it exactly).
        self.scheduler.schedule(
            self.drone_flights[unit_id].arrival_tick,
            priority=10,
            source="universe:transit",
            kind=DRONE_TRANSIT_ARRIVAL,
            params={"unit_id": unit_id},
            cancellable=False,
        )
        self._emit(
            "DRONE_DEPARTED",
            unit_id=unit_id,
            from_planet=planet_id,
            to_planet=target_planet_id,
            transfer="hohmann",
            window_wait_days=round(plan.wait_ticks * TICK_SECONDS / 86400.0, 1),
            duration_days=plan.duration_days,
            dv_ascent_kms=plan.dv_ascent_kms,
            dv_transfer_kms=plan.dv_transfer_kms,
            dv_landing_kms=plan.dv_landing_kms,
            fuel_spent_kg=round(plan.fuel_kg, 1),
            fuel_left_kg=round(fuel_left, 1),
            cargo_kg=round(unit.cargo_kg, 1),
            peak_temp_c=round(unit.temp_c, 1),
            engine_wear=round(unit.parts["engine"].wear, 4),
            drop_tanks=plan.drop_tanks,
            shells_shed_kg=round(shed_kg, 1),
            is_rover_of=ship_id if is_rover else "",
        )
        return True

    def drone_hop_menu(self, planet_id: str, unit_id: str) -> list[dict[str, Any]]:
        """Scored hop menu for ONE drone: what this craft can afford, and why.

        The environment half of the drone API (mirrors `reachable_targets`):
        same-star candidates only, priced with the drone's own engine and
        current mass, `affordable` is the sim's verdict.
        """
        surface = self.get_surface(planet_id)
        unit = surface.units.get(unit_id)
        if unit is None or not unit.alive:
            return []
        if getattr(unit, "engine_worn_out", False):
            return []  # a grounded craft has no hop menu (PHYS stage 3)
        dep = self.planet(planet_id)
        out: list[dict[str, Any]] = []
        for p in self.planets_by_star[dep.star_id]:
            if p.id == planet_id:
                continue
            plan = self.drone_hop_plan(dep, p, unit)
            if plan is None:
                continue
            out.append(
                {
                    "planet_id": p.id,
                    "name": p.name,
                    "dv_kms": round(
                        plan.dv_ascent_kms + plan.dv_transfer_kms + plan.dv_landing_kms, 2
                    ),
                    "fuel_kg": round(plan.fuel_kg, 1),
                    "days": plan.duration_days,
                    "window_wait_days": round(
                        plan.wait_ticks * TICK_SECONDS / 86400.0, 1
                    ),
                    "affordable": unit.fuel_kg + 1e-9 >= plan.fuel_kg,
                }
            )
        out.sort(key=lambda t: (not t["affordable"], t["days"], t["planet_id"]))
        return out

    def spawn_drone(self, planet_id: str, drop_tanks: int = 0) -> Any:
        """A standalone research drone with a globally unique id (DRONE-F).

        Surface-level `u-NNN` ids can collide across planets; a drone that
        flies must be unique in the whole sim, hence the sim-level counter.
        PHYS stage 9 (spec §7): `drop_tanks` (0..DROP_TANK_MAX) attaches
        jettisonable propellant modules for long hops -- the shells enter the
        craft's bookable dry mass right here (no mass out of nothing).
        """
        surface = self.get_surface(planet_id)
        self._drone_counter += 1
        uid = f"drone-{self._drone_counter:03d}"
        n = max(0, min(DROP_TANK_MAX, int(drop_tanks)))
        unit = surface.spawn_unit(
            unit_id=uid,
            body_mass_kg=BODY_MASS_KG + n * DROP_TANK_SHELL_KG,
            drop_tanks=n,
        )
        self._stamp_fresh_surface_event(surface)
        self._emit(
            "DRONE_SPAWNED",
            unit_id=uid,
            planet_id=planet_id,
            drop_tanks=n,
            body_mass_kg=round(unit.body_mass_kg, 3),
        )
        return unit

    def drones_in_transit(self) -> list[dict[str, Any]]:
        """In-flight drones for the space snapshot (viewer markers)."""
        return [f.to_view(self.tick) for f in self.drone_flights.values()]

    def _drone_arrive(self, flight: DroneFlight) -> None:
        """Resolve a drone hop: the unit is reborn on the target surface.

        PHYS stage 3 (§13): during the coast the radiators pull the bus down
        to the cruise-heater floor (exact exponential in the transit ticks);
        the landing burn then soaks its own heat in.
        """
        del self.drone_flights[flight.unit_id]
        # Exact transit cooldown: T = floor + (T_depart - floor) * k^n.
        n = max(0, flight.arrival_tick - flight.depart_tick)
        decay = (1.0 - min(0.999, DRONE_COOL_K_PER_TICK)) ** n
        t_arr = DRONE_COOL_FLOOR_C + (flight.temp_depart_c - DRONE_COOL_FLOOR_C) * decay
        # The landing burn adds its own soak (priced by its propellant).
        t_arr += flight.temp_landing_kg * DRONE_BURN_SOAK_J_PER_KG / DRONE_BUS_CP_J_K
        flight.unit.temp_c = t_arr
        surface = self.get_surface(flight.to_planet_id)
        surface.import_unit(flight.unit, flight.fuel_left_kg)
        # Import/arrival events must reach the corpus even when the target
        # surface never advances (no ship landed there): drain them now.
        self.pending.extend(surface.drain_pending())
        tgt = self.planet(flight.to_planet_id)
        self._emit(
            "DRONE_ARRIVED",
            unit_id=flight.unit_id,
            planet_id=flight.to_planet_id,
            star_id=tgt.star_id,
            fuel_left_kg=round(flight.fuel_left_kg, 1),
            cargo_kg=round(flight.unit.cargo_kg, 1),
            hops=flight.unit.hops,
            body_mass_kg=round(flight.unit.body_mass_kg, 3),
            shells_shed_kg=round(flight.shells_shed_kg, 1),
            duration_days=round(
                (flight.arrival_tick - flight.depart_tick) * TICK_SECONDS / 86400.0, 1
            ),
            is_rover_of=flight.is_rover_of,
        )

    def _fail(self, ship: Ship, reason: str) -> bool:
        """Rejected proposal: event + one-shot feedback (spec 9.2)."""
        self._emit("ACTION_FAILED", ship_id=ship.id, reason=reason)
        ship.last_result = reason
        return False

    def deploy(self, ship_id: str) -> bool:
        """ORBITING -> LANDED; the descent costs fuel (deorbit + landing burn).

        PHYS stage 10: delta-v is the HONEST powered-landing ticket
        (propulsion.surface_burn_ticket, phase="landing"): gravity losses
        from the craft's real stack and cluster thrust on top of the orbital
        speed (airless body: propulsive descent, no aerobraking). The same
        family of formulas the owner's launch_vehicle.cpp integrates.

        DRONE-F: the rover may be away on a hop of its own. Then the probe bus
        lands WITHOUT it (the rover keeps working on its planet) — deploy is
        the ship's landing, not the rover's spawn, and they reunite when the
        ship lands where the rover already works.
        """
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if ship.engine_worn_out:
            return self._fail(ship, "engine_worn_out")
        if not ship.rover_available:
            return self._fail(ship, "no_rover_aboard")
        surface = self.get_surface(ship.planet_id)
        rid = rover_unit_id(ship_id)
        # DRONE-F: the rover is an independent craft and it can DIE on its own
        # (energy starvation, a failed part). A dead rover is LOST wherever it
        # lies -- the wreck keeps its body mass (I-2) -- and the bus fabricates
        # a replacement on this landing: the probe is a self-replicating
        # factory, the same ledger path as the first deploy. Before this rule a
        # single rover accident permanently grounded a healthy starship.
        if ship.rover_planet_id not in ("", ship.planet_id):
            away = self.get_surface(ship.rover_planet_id)
            rover = away.units.get(rid)
            in_flight = rid in self.drone_flights
            lost = (rover is not None and not rover.alive) or (
                rover is None and not in_flight
            )
            if lost:
                self._emit(
                    "ROVER_LOST", ship_id=ship_id, planet_id=ship.rover_planet_id
                )
                ship.rover_planet_id = ""
        else:
            rover = surface.units.get(rid)
            if rover is not None and not rover.alive and ship.rover_planet_id:
                # The bus believed its rover was working here: report the loss
                # once. A known loss (rover_planet_id already "") stays silent.
                self._emit("ROVER_LOST", ship_id=ship_id, planet_id=ship.planet_id)
            if rover is not None and not rover.alive:
                ship.rover_planet_id = ""
        rover_away = ship.rover_planet_id not in ("", ship.planet_id)
        # 2026-12-04: a rover is HARDWARE the ship owns, not free mass. A
        # spare rolls off the ship's books (the surface books an IMPORT);
        # with no spares left the replicator bay fabricates a replacement
        # from hold stock at component-sum x loss — never out of nothing.
        planet = self._ship_planet(ship)
        # PHYS stage 10: the descent is priced by the HONEST powered-landing
        # model (gravity losses from the REAL stack and cluster thrust; the
        # old 1.0 x v_orb was the T->infinity ideal -- optimistic physics the
        # honesty audit replaced). A craft whose TWR cannot arrest the fall
        # (landing_dv_ms refuses) stays in orbit -- it must not fly here.
        ticket = surface_burn_ticket(
            ship.dry_kg + ship.hold_kg,
            low_orbit_speed_ms(planet),
            ship.thrust_n,
            surface_gravity_ms2(planet),
            ship.ue_ms,
            ship.stages,
            phase="landing",
        )
        if ticket is None:
            return self._fail(ship, "landing_impossible")
        dv_ms, fuel_req = ticket
        # The ship burns AS DESIGNED: a staged stack pays the staged
        # (sequential) price for the landing too -- same physics as hops.
        # PHYS stage 12 (§15): the leaking seal passes its share during the
        # descent as well -- the tank must cover priced + surcharge.
        leak = self._leak_kg(ship, fuel_req)
        if ship.fuel_kg + 1e-9 < fuel_req + leak:
            return self._fail(ship, "not_enough_fuel")
        ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
        ship.burn_time_s(dv_ms, fuel_req)  # PHYS stage 3: landing-burn hours
        leak = self._charge_leak(ship, fuel_req)
        self._announce_module_failures(ship)
        ship.state = "LANDED"
        self._emit(
            "LANDING_BURN",
            ship_id=ship_id,
            dv_kms=round(dv_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
            leaked_kg=round(leak, 1),
        )
        if rover_away or rid in self.drone_flights:
            # The rover works on another planet -- or is IN FLIGHT toward this
            # one (a duplicate fabrication here would collide with the import
            # at arrival). The bus lands alone either way.
            self._emit(
                "ROVER_AWAY",
                ship_id=ship_id,
                unit_id=rid,
                rover_planet_id=ship.rover_planet_id,
            )
        elif rid in surface.units and surface.units[rid].alive:
            ship.rover_planet_id = ship.planet_id
            self._emit(
                "ROVER_REDEPLOYED", ship_id=ship_id, unit_id=rid, planet_id=ship.planet_id
            )
        else:
            if rid in surface.units:
                # A dead corpse on this planet: drop the stale entry (the mass
                # is already in the wreck, the corpse carries nothing).
                del surface.units[rid]
            ship.rover_planet_id = ship.planet_id
            if not self._fabricate_rover(ship, surface, planet):
                return self._fail(ship, "no_rover_aboard")
        self._emit("SHIP_LANDED", ship_id=ship_id, planet_id=ship.planet_id)
        return True

    def _take_stored(self, surface, kg: float) -> None:
        """Draw `kg` of stored mass from a planet depot (fab feedstock).

        Order matters only for bookkeeping taste: metal ore first, then
        salvaged scrap, then the rest. The depot is the base store the
        landed bus is parked next to -- taking feedstock from it is the
        same honest ledger as taking it from the hold.
        """
        remaining = float(kg)
        for kind in ("metal_ore", "scrap", "silicates", "regolith"):
            if remaining <= 1e-9:
                break
            have = float(surface.stored_kg.get(kind, 0.0))
            take = min(have, remaining)
            if take > 0.0:
                surface.stored_kg[kind] = have - take
                remaining -= take

    def _recover_wreck_mass(self, surface, kg: float, ship_id: str, planet_id: str) -> float:
        """Strip up to `kg` of body mass from wrecks into "scrap".

        The replicator bay is a factory with manipulators: when the hold AND
        the depot both fall short, it strips the heaviest dead machines on
        this planet -- the very machines this bay once built -- for
        feedstock (EVO-V2 2026-12-05: dead hardware feeds the next
        generation). The recovered mass lands in the depot as "scrap"
        (exactly what a rover salvage produces), so a partial recovery
        never leaks: whatever was stripped stays on the planet's books.
        Returns the mass actually recovered; an emptied wreck is cleared.
        """
        remaining = float(kg)
        recovered = 0.0
        for wid in sorted(
            surface.wrecks.keys(), key=lambda w: (-float(surface.wrecks[w].mass_kg), w)
        ):
            if remaining <= 1e-9:
                break
            wr = surface.wrecks[wid]
            take = min(float(wr.mass_kg), remaining)
            if take <= 0.0:
                continue
            left = float(wr.mass_kg) - take
            if left <= 1e-9:
                del surface.wrecks[wid]
            else:
                surface.wrecks[wid] = wr._replace(mass_kg=left)
            remaining -= take
            recovered += take
            self._emit(
                "WRECK_RECOVERED",
                ship_id=ship_id,
                planet_id=planet_id,
                wreck_id=int(wid),
                unit_id=str(wr.unit_id),
                mass_kg=round(take, 1),
            )
        if recovered > 0.0:
            surface.stored_kg["scrap"] = surface.stored_kg.get("scrap", 0.0) + recovered
        return recovered

    def _fabricate_rover(self, ship: Ship, surface, planet: Planet) -> bool:
        """Put a working rover on `surface` -- the replicator bay at work.

        The honest ledger path shared by deploy() and maintain_rovers(): a
        spare rolls off the hull budget; with no spares left the bay builds
        one from hold stock at component sum x loss -- never out of nothing.
        2026-12-05 (owner: "зонды всё же покидают планету"): when the hold
        is short, the bay finishes the job from the PLANET DEPOT the bus is
        parked on -- the mass the rovers hauled to the base, including
        salvaged scrap of the machines this very bay replaces. Without this
        a landed bus with an empty hold and a dead rover was a permanent
        dead slot: mining income zero, no replacement ever possible, the
        whole fleet frozen (diag 2026-12-05: 7 ships, holds 0-6 kg, depot
        6 t of scrap 50 m away, refusals forever). Refusal only when the
        whole base cannot pay either -- the honest dead end.
        """
        rid = rover_unit_id(ship.id)
        if ship.rover_slots > 0:
            ship.rover_slots -= 1
            ship.dry_kg -= BODY_MASS_KG  # the hull budget carried it
        else:
            from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG

            fab_cost = DRONE_TOTAL_DRY_KG * BUILD_LOSS_FACTOR
            from_hold = min(max(0.0, ship.hold_kg), fab_cost)
            need = fab_cost - from_hold
            from_depot = 0.0
            from_wrecks = 0.0
            if need > 1e-9:
                # Second source: the PLANET DEPOT the bus is parked on -- the
                # mass the rovers hauled to the base, including salvaged
                # scrap of the machines this very bay replaces. 2026-12-05
                # (owner: "зонды всё же покидают планету"). Without it a
                # landed bus with an empty hold and a dead rover was a
                # permanent dead slot.
                depot_total = sum(float(v) for v in surface.stored_kg.values())
                from_depot = min(depot_total, need)
                need_wrecks = need - from_depot
                # Last honest source: strip the dead machines lying on this
                # very planet (the bus is a factory; a casualty is feedstock).
                # The mass flows through "scrap" into the depot, so a partial
                # recovery stays on the books and simply feeds the next try.
                if need_wrecks > 1e-9:
                    recovered = self._recover_wreck_mass(
                        surface, need_wrecks, ship.id, ship.planet_id
                    )
                    if recovered + 1e-9 < need_wrecks:
                        # Still short: NOTHING has been drawn (the fix
                        # 2026-12-08: the depot draw used to happen before
                        # this check, so a refused build vanished the drawn
                        # depot mass off the books -- found by the P2-T2
                        # analytic-warp harness, where dead rovers make
                        # refused builds frequent). The recovered scrap
                        # waits in the depot and feeds the next try.
                        return False
                    from_wrecks = need_wrecks
                # All sources are now KNOWN sufficient: draw the depot once
                # (the recovered scrap is already in it).
                self._take_stored(surface, from_depot + from_wrecks)
                need = 0.0
            if from_hold > 0.0:
                ship.hold_kg -= from_hold
            if from_depot + from_wrecks > 0.0:
                # The feedstock left the planet's books into the ship's bay:
                # book it as an export, or the conservation residual drifts by
                # the drawn mass (the rover's own body arrives as an import).
                surface.export_mass(from_depot + from_wrecks)
            self.production_waste_kg += fab_cost - DRONE_TOTAL_DRY_KG
            self._emit(
                "ROVER_FABRICATED",
                ship_id=ship.id,
                planet_id=ship.planet_id,
                cost_kg=round(fab_cost, 1),
                from_hold_kg=round(from_hold, 1),
                from_depot_kg=round(from_depot, 1),
                from_wrecks_kg=round(from_wrecks, 1),
            )
        surface.spawn_unit(unit_id=rid, source="fleet")
        self._stamp_fresh_surface_event(surface)
        # The bus tops the rover's tank up from its own before landing ops
        # end (a fuel line, not magic): the rover must never be stranded
        # with an empty tank, and the ship keeps its own ascent reserve.
        # PHYS stage 10: the reserve is the honest ascent ticket of THIS
        # stack (real cluster thrust, gravity losses); a stack that cannot
        # lift at all keeps no reserve (it is grounded either way).
        reserve_ticket = surface_burn_ticket(
            ship.dry_kg + ship.hold_kg,
            low_orbit_speed_ms(planet),
            ship.thrust_n,
            surface_gravity_ms2(planet),
            ship.ue_ms,
            ship.stages,
            phase="ascent",
        )
        reserve = reserve_ticket[1] if reserve_ticket is not None else 0.0
        grant = max(0.0, min(surface.units[rid].fuel_cap_kg, ship.fuel_kg - reserve))
        ship.fuel_kg -= grant
        surface.units[rid].fuel_kg = grant
        self._emit(
            "ROVER_DEPLOYED",
            ship_id=ship.id,
            unit_id=rid,
            planet_id=ship.planet_id,
            fuel_transferred_kg=round(grant, 1),
        )
        return True

    def maintain_rovers(self) -> None:
        """The replicator bay keeps a LANDED probe's rover working (2026-12-04).

        Bug: a rover that died on the planet where its bus stood LANDED was
        replaced only on the NEXT landing (deploy runs from orbit only). The
        depot froze and the fleet's mining output went to zero while the
        pilot sat there -- the owner's "drones mine nothing". Now the bus
        fabricates a replacement on the spot, through the same ledger path
        as deploy(): no mass out of nothing, refusal when the hold is short.

        PHYS stage 7 follow-up (2026-12-06, frozen-fleet diagnosis): two
        more holes starved the fleet to a 16-kyr standstill --
        (1) a LANDED bus with an EMPTY rover pointer (fabrication failed at
        landing, or the pointer was cleared elsewhere) was skipped forever;
        (2) a stale pointer to a rover that DIED on its away planet was
        never resolved, so the bus waited for a reunion that would never
        happen and could not rebuild the local mining economy. The bay now
        resolves the rover's fate honestly (ROVER_LOST for the dead one)
        and fabricates a replacement on the surface it stands on.
        """
        for ship in self.ships.values():
            if ship.state != "LANDED":
                continue
            rid = rover_unit_id(ship.id)
            if rid in self.drone_flights:
                continue
            if ship.rover_planet_id not in ("", ship.planet_id):
                # The bus believes its rover works on another planet. Verify:
                # a dead or missing rover must not block the local economy.
                away = self.get_surface(ship.rover_planet_id).units.get(rid)
                if away is not None and away.alive:
                    continue  # really working there -- the bus stays alone
                self._emit(
                    "ROVER_LOST", ship_id=ship.id, planet_id=ship.rover_planet_id
                )
                ship.rover_planet_id = ""
            surface = self.get_surface(ship.planet_id)
            rover = surface.units.get(rid)
            if rover is not None and rover.alive:
                ship.rover_planet_id = ship.planet_id  # repair a stale pointer
                continue
            if rover is not None and not rover.alive:
                del surface.units[rid]
            if self._fabricate_rover(ship, surface, self._ship_planet(ship)):
                ship.rover_planet_id = ship.planet_id

    def recall(self, ship_id: str, hold_kg: float | None = None) -> bool:
        """LANDED -> ORBITING: rover boards (if here); hold loads ore; ISRU.

        `hold_kg` (optional): how much ore the pilot actually wants in the
        hold for this trip (0 .. hold_cap - hold). The default fills the bay
        to capacity. A pioneer that needs no balast loads nothing and buys a
        much cheaper ticket; a builder loads exactly the child's ore price
        (the old unconditional fill-to-cap made every ascent heavier and
        every ticket bigger than the plan -- bug fix 2026-12-04).

        DRONE-F: the rover is an independent craft. If it is away on its own
        hop, the probe bus ascends WITHOUT it (the rover keeps working on its
        planet; the ship reunites with it by landing there later). A rover
        that died on THIS surface is lost, as before.
        """
        ship = self.ships[ship_id]
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        if ship.engine_worn_out:
            # PHYS stage 7: no ascent with a spent drive. The ore stays on
            # the depot (nothing was loaded yet) -- the craft mines on and
            # pays for its overhaul (refit) instead.
            return self._fail(ship, "engine_worn_out")
        surface = self.get_surface(ship.planet_id)
        rid = rover_unit_id(ship_id)
        rover = surface.units.get(rid)
        if rover is not None and rover.alive:
            for kind, kg in sorted(rover.cargo.items()):
                surface.stored_kg[kind] = surface.stored_kg.get(kind, 0.0) + kg
            rover.cargo.clear()
            # The rover's leftover propellant is pumped back into the bus (the
            # same substance, one fuel line): the ISRU work it did on the
            # surface must not vanish with the boarding unit. Overflow beyond
            # the ship's tank vents (propellant is fleet-level, off-ledger).
            moved = min(rover.fuel_kg, max(0.0, ship.fuel_cap_kg - ship.fuel_kg))
            if moved > 0:
                ship.fuel_kg += moved
                rover.fuel_kg -= moved
                self._emit(
                    "ROVER_FUEL_TRANSFERRED",
                    ship_id=ship_id,
                    unit_id=rid,
                    fuel_kg=round(moved, 1),
                )
            boarded = surface.units[rid]
            surface.export_unit(rid)  # body mass leaves the planet's books
            # 2026-12-04: the boarding rover is hardware AGAIN — its mass
            # returns to the ship's dry books (it left them at deploy).
            ship.dry_kg += boarded.body_mass_kg
            ship.rover_slots += 1
            ship.rover_planet_id = ""  # the rover is aboard again
            self._emit("ROVER_RECALLED", ship_id=ship_id, unit_id=rid)
        elif ship.rover_planet_id not in ("", ship.planet_id):
            away = self.get_surface(ship.rover_planet_id)
            away_rover = away.units.get(rid)
            if away_rover is not None and not away_rover.alive:
                # The rover craft died where it worked: it is lost, and the
                # next deploy will fabricate a replacement (see deploy()).
                self._emit(
                    "ROVER_LOST", ship_id=ship_id, planet_id=ship.rover_planet_id
                )
                ship.rover_planet_id = ""
            else:
                # Working on another planet of this system: it stays there.
                self._emit(
                    "ROVER_AWAY",
                    ship_id=ship_id,
                    unit_id=rid,
                    rover_planet_id=ship.rover_planet_id,
                )
        else:
            # The rover died on this planet (or was never aboard): the loss
            # is reported ONCE (when the corpse is actually here) -- the
            # NEXT LANDING FABRICATES A REPLACEMENT (the probe is a self-
            # replicating factory). rover_available stays True -- a rover
            # accident must not permanently ground the ship. The event used
            # to fire on every recall attempt (48x in 11 sim years in the
            # frozen-fleet diagnosis): now only a real corpse reports.
            ship.rover_planet_id = ""
            corpse = surface.units.get(rid)
            if corpse is not None and not corpse.alive:
                self._emit("ROVER_LOST", ship_id=ship_id, planet_id=ship.planet_id)
        # 1) Cargo: depot ore -> hold (the pilot's planned load, capped by the bay).
        hold_space = max(0.0, ship.hold_cap_kg - ship.hold_kg)
        want_hold = hold_space if hold_kg is None else max(0.0, min(float(hold_kg), hold_space))
        hold_load = self._take_from_depot(surface, want_hold)
        ship.hold_kg += hold_load
        # 2) ISRU: depot ore -> propellant, pumped into the tanks BEFORE
        #    ignition (you fill up on the surface, then launch). PHYS stage 10:
        #    the FUEL LINE tops the tank only to the fill the stack can still
        #    LIFT (safe_fill_cap_kg: T = ASCENT_TWR_FILL_MIN on dry + hold +
        #    fuel) -- a real launch vehicle is fueled to its liftoff margin,
        #    not to a number a blind constant used to mask. A stack that
        #    cannot reach the margin even dry simply gets no fuel here and is
        #    refused honestly at ignition below.
        planet = self._ship_planet(ship)
        g_ms2 = surface_gravity_ms2(planet)
        fill_cap = safe_fill_cap_kg(
            ship.dry_kg + ship.hold_kg, ship.thrust_n, g_ms2
        )
        fuel_load = self._take_from_depot(
            surface, min(ship.fuel_cap_kg - ship.fuel_kg, max(0.0, fill_cap - ship.fuel_kg))
        )
        ship.fuel_kg += fuel_load
        if hold_load > 0 or fuel_load > 0:
            surface.export_mass(hold_load + fuel_load)
            self._emit(
                "DEPOT_LOADED",
                ship_id=ship_id,
                ore_kg=round(hold_load, 3),
                fuel_kg=round(fuel_load, 3),
            )
        # 3) Ascent burn -- HONEST Meshchersky launch (PHYS stage 10): the
        #    gravity losses are priced from the craft's REAL ignition stack
        #    (dry + hold + the loaded pool) and its REAL cluster thrust; the
        #    ticket is the fixed point "pool -> stack -> dv -> pool" exactly
        #    like the drone hop plan (PHYS stage 9). The old 1.3x constant
        #    masked unlaunchable stacks (T = 0.55-0.84 on catalog worlds).
        ticket = surface_burn_ticket(
            ship.dry_kg + ship.hold_kg,
            low_orbit_speed_ms(planet),
            ship.thrust_n,
            g_ms2,
            ship.ue_ms,
            ship.stages,
            phase="ascent",
        )
        if ticket is None:
            # No pitch program of this class can lift this stack here: the
            # honest answer is more thrust (a refit/bigger cluster) or less
            # mass (jettison the ballast, refine less). Stay LANDED.
            return self._fail(ship, "too_heavy_to_lift")
        dv_ms, fuel_req = ticket
        # PHYS stage 12 (§15): the ascent leak surcharge rides the ticket --
        # the tank must cover priced + surcharge at ignition.
        leak = self._leak_kg(ship, fuel_req)
        if ship.fuel_kg + 1e-9 < fuel_req + leak:
            # Not enough propellant even after pumping: stay LANDED, keep
            # mining (the depot grows). No teleport to orbit, ever.
            return self._fail(ship, "not_enough_fuel")
        ship.fuel_kg = max(0.0, ship.fuel_kg - fuel_req)
        ship.burn_time_s(dv_ms, fuel_req)  # PHYS stage 3: ascent-burn hours
        leak = self._charge_leak(ship, fuel_req)
        self._announce_module_failures(ship)
        ship.state = "ORBITING"
        self._emit(
            "ASCENT_BURN",
            ship_id=ship_id,
            dv_kms=round(dv_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
            leaked_kg=round(leak, 1),
        )
        self._emit("SHIP_ORBITING", ship_id=ship_id, planet_id=ship.planet_id)
        return True

    @staticmethod
    def _take_from_depot(surface, want_kg: float) -> float:
        """Move up to want_kg out of the depot (proportional across kinds)."""
        return surface.draw_depot(want_kg)

    def jettison(self, ship_id: str, kg: float | None = None) -> bool:
        """Drop hold cargo overboard (owner bug 2026-12-03: the cargo lock).

        A pioneer with a hold full of ore and a full fleet used to deadlock
        forever: no build slot to unload the ore into, no action to drop the
        ballast, and an interstellar ticket priced for dry + cargo that never
        fit the tank. Now the pilot may vent cargo.

        Honest ledger: the mass LEAVES the books -- vented ore disperses into
        space (or mixes into the regolith on the surface) and is not delivered
        to any depot. It is not 'free mass destruction' for gain: the ship pays
        the mining work and the propellant it burned to lift that ore, and the
        cargo is simply gone. Only a real mass-dump, never an ore->fuel trick.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        try:
            want = ship.hold_kg if kg is None else min(
                max(0.0, float(kg)), ship.hold_kg
            )
        except (TypeError, ValueError):
            return self._fail(ship, "invalid_target")
        if want <= 1e-9:
            return self._fail(ship, "nothing_to_jettison")
        ship.hold_kg -= want
        self._emit(
            "CARGO_JETTISONED", ship_id=ship_id, kg=round(want, 3),
            state=ship.state,
        )
        return True

    # ---------------- PHYS stage 12: local component failures (§15) ----

    def _announce_module_failures(self, ship: Ship) -> None:
        """Emit ENGINE_MODULE_FAILED once per module that just died (§15).

        Called after every burn: a module's hours crossed the hard-failure
        threshold during it. The consequence is PHYSICAL, not a stat: the
        cluster thrust and ue drop (the Ship properties derive from the
        alive count), the survivors bank longer burns, the liftoff margin
        shrinks. The pilot sees the event and the telemetry and decides
        (§10.4/§16): refit the module or fly lamed.
        """
        thr = ship._module_fail_s()
        for i, s in enumerate(ship.module_s):
            if s >= thr and i not in ship.modules_announced:
                ship.modules_announced.add(i)
                self._emit(
                    "ENGINE_MODULE_FAILED",
                    ship_id=ship.id,
                    module_idx=i,
                    hours=round(s / 3600.0, 2),
                    alive_left=ship.alive_module_count(),
                    thrust_kn=round(ship.thrust_n / 1000.0, 1),
                )

    def _leak_kg(self, ship: Ship, priced_fuel_kg: float) -> float:
        """Extra propellant a leaking seal passes during THIS burn (§15).

        The leak is proportional to the priced burn (hot pressurized feed
        past the closure); the seeped mass produces no thrust and vents
        overboard -- tracked in ship.leaked_kg so the mass books close.
        """
        return ship.tank_leak_frac * max(0.0, priced_fuel_kg)

    def _charge_leak(self, ship: Ship, priced_fuel_kg: float) -> float:
        """Deduct the leak surcharge for a burn already priced at fuel_kg.

        Returns the leaked mass. The caller has ALREADY checked the tank
        covers priced + leak (the sufficiency checks include the surcharge).
        """
        leak = self._leak_kg(ship, priced_fuel_kg)
        if leak > 0.0:
            ship.fuel_kg = max(0.0, ship.fuel_kg - leak)
            ship.leaked_kg += leak
        return leak

    # ---------------- PHYS stage 7: overhaul of a spent drive (§10.4) ----

    def _refit_cost_kg(self, ship: Ship) -> float:
        """Hold-mass price of the overhaul THIS craft currently needs.

        PHYS stage 12: per-component pricing (§15 -- the failure hits a
        specific module): every module at/past the SERVICE limit (1.0x rated,
        §16 planned overhaul) or dead (1.5x) is replaced at ITS module mass;
        a leaking tank adds the seal kit. All prices carry the §9.2
        production loss -- the same ledger a child's build pays.
        """
        module_mass = _engine_module_kg().get(ship.engine_name, 0.0)
        rated = ship.engine.rated_burn_s
        service = ENGINE_SERVICE_FRACTION * rated
        k = sum(1 for s in ship.module_s if s >= service)
        cost = k * module_mass * BUILD_LOSS_FACTOR
        if ship.tank_leak_frac > 1e-12:
            cost += self._tank_seal_kit_kg(ship) * BUILD_LOSS_FACTOR
        return cost

    def _tank_seal_kit_kg(self, ship: Ship) -> float:
        """Mass of the tank seal kit: 10% of the hoop-stress tank shell."""
        return _tank_kg_per_prop() * ship.fuel_cap_kg * 0.10

    def refit_drive(self, ship_id: str) -> bool:
        """Overhaul the components that are due: dead/worn drive modules and
        a leaking tank seal (§10.4, §15, §16).

        The replicator bay machine-shops replacements from cargo stock; the
        worn hardware is scrapped into the production waste (no mass is
        conjured). Replaced modules pass the SAME bench acceptance fire
        (stage 11; its propellant from this craft's own tank) -- a defect
        found here seeds the new ledger, refit is honest, not a magic reset.
        Healthy modules keep their hours. The BUS wear does NOT reset: hull/
        power/computers age permanently, that is the mortality clock behind
        every overhaul. Refusals: drive_serviceable (nothing due),
        not_enough_mass. Works in orbit and on the surface.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        rated = ship.engine.rated_burn_s
        service_s = ENGINE_SERVICE_FRACTION * rated
        replace = [i for i, s in enumerate(ship.module_s) if s >= service_s]
        leaky = ship.tank_leak_frac > 1e-12
        if not replace and not leaky:
            return self._fail(ship, "drive_serviceable")
        cost = self._refit_cost_kg(ship)
        if ship.hold_kg < cost:
            return self._fail(ship, "not_enough_mass")
        ship.hold_kg -= cost
        new_mass = cost / BUILD_LOSS_FACTOR
        self.production_waste_kg += cost - new_mass
        # The replacement batch passes the bench acceptance fire (§16): the
        # batch burns at its own rated thrust -- the replaced module count
        # times the family thrust (for the seed's 1-module craft this is
        # exactly the old whole-cluster fire). Propellant from own tank.
        bench_burn_kg = 0.0
        bench_hours_s = 0.0
        bench_complete = False
        bench_defect = False
        if replace:
            bench, bench_hours_s = self._bench_new_drive(
                stream=f"bench-refit:{ship_id}:{self.tick}",
                thrust_n=ship.engine.thrust_n * len(replace),
                engine_name=ship.engine_name,
                novelty=0,
                fuel_available_kg=ship.fuel_kg,
            )
            bench_burn_kg = bench["burn_kg"]
            bench_complete = bench["complete"]
            bench_defect = bench["defect"]
            ship.fuel_kg = max(0.0, ship.fuel_kg - bench_burn_kg)
            # The bench samples ONE unit of the batch: the defect hours go
            # to the first replaced module, the rest start pristine.
            for j, idx in enumerate(replace):
                ship.module_s[idx] = bench_hours_s if j == 0 else 0.0
                ship.modules_announced.discard(idx)
        if leaky:
            # The seal kit is pressure-tested as part of the kit's own
            # acceptance (§16): a reseal is not a fresh defect source.
            ship.tank_leak_frac = 0.0
        self._emit(
            "ENGINE_REFIT",
            ship_id=ship_id,
            engine=ship.engine_name,
            cost_kg=round(cost, 1),
            modules_replaced=len(replace),
            resealed_tank=leaky,
            bench_burn_kg=round(bench_burn_kg, 1),
            bench_complete=bench_complete,
            bench_defect=bench_defect,
            bench_hours=round(bench_hours_s / 3600.0, 2),
            bus_wear=round(ship.bus_wear, 4),
        )
        return True

    def _check_fleet_mortality(self) -> None:
        """PHYS stage 7 (spec §10.3 level 4, PLAN 4.8): bus death is terminal.

        The burn-heat fatigue of the bus is irreparable; at D >= 1.0 the
        probe is lost -- hard, irreversible, its fleet slot frees for the
        next generation (this is the turnover that keeps the evolution
        running under MAX_SHIPS). A derelict in deep space is unrecoverable
        (class-C); rovers already on a surface keep working under their own
        wear system and die their own deaths.
        """
        for ship in list(self.ships.values()):
            if ship.bus_wear >= 1.0:
                self._emit(
                    "SHIP_LOST",
                    ship_id=ship.id,
                    cause="bus_wear_exhausted",
                    state=ship.state,
                    gen=ship.gen,
                    hops=ship.hops,
                    stars=len(ship.visited_stars),
                    children=ship.children,
                    engine_hours=round(ship.engine_hours, 2),
                )
                # The family tree remembers the dead (PLAN 4.8: death is
                # terminal -- and visible in the viewer's genealogy).
                self.deaths[ship.id] = {
                    "tick": self.tick,
                    "cause": "bus_wear_exhausted",
                    "state": ship.state,
                    "star_id": ship.star_id,
                    "planet_id": ship.planet_id,
                    "gen": ship.gen,
                }
                del self.ships[ship.id]

    def refine_propellant(self, ship_id: str) -> bool:
        """Onboard ISRU: hold ore -> propellant, 1:1 (the p-smelter at work).

        The frozen-fleet diagnosis (2026-12-06) showed probes starving for
        fuel WITH ore in the hold: the refinery lived only on the surface
        (depot plant), so an orbiting bus could not convert its own cargo
        and could not afford the landing that starts the mining loop. The
        probe's own furnace (engineering/probe.py p-smelter) closes that
        loop honestly: the same 1:1 conversion the depot plant performs,
        paced by the solar power budget (SHIP_ISRU_KG_PER_TICK, continuous
        between decisions). Mass is conserved: hold -= X, fuel += X -- both
        fleet-level books, no planet ledger involved.
        Refusals: tank_full, nothing_to_refine.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        space = ship.fuel_cap_kg - ship.fuel_kg
        if space <= 1e-9:
            return self._fail(ship, "tank_full")
        if ship.hold_kg <= 1e-9:
            return self._fail(ship, "nothing_to_refine")
        if ship.refine_tick < 0:
            ship.refine_tick = self.tick
        elapsed = max(0, self.tick - ship.refine_tick)
        # PHYS stage 8 (§14): the p-smelter runs on the AGED panels -- an old
        # probe refines slower (the honest consequence of photovoltaic EOL).
        conv = min(
            space,
            ship.hold_kg,
            SHIP_ISRU_KG_PER_TICK * ship.panel_health * elapsed,
        )
        if conv <= 1e-9:
            return self._fail(ship, "nothing_to_refine")  # nothing accumulated yet
        ship.hold_kg -= conv
        ship.fuel_kg += conv
        ship.refine_tick = self.tick
        self._emit(
            "SHIP_ISRU", ship_id=ship_id, kg=round(conv, 1), state=ship.state
        )
        return True

    def _bench_new_drive(
        self,
        *,
        stream: str,
        thrust_n: float,
        engine_name: str,
        novelty: int,
        fuel_available_kg: float,
        tank_defect_p: float = 0.0,
    ) -> tuple[dict[str, Any], float]:
        """PHYS stage 11 (spec §16): bench acceptance fire of a fresh stack.

        Real propellant (F/ue · BENCH_BURN_S) drawn from `fuel_available_kg`;
        the verdict is deterministic through `stream`. Returns (report, the
        worn hours the bench leaves in the new module's ledger). A defect is
        MEASURED at the bench -- never invented mid-flight -- and the
        controller decides (§16): refit the module or accept degraded ue.
        PHYS stage 12: with tank_defect_p > 0 the bench also checks the
        TANK seal (§16 герметичность); a found leak sets the craft's
        tank_leak_frac -- the caller applies it from the report.
        """
        from vnp_sim.universe.bots import DeterministicRng

        eng: Engine = ENGINE_ROSTER[engine_name]
        rng = DeterministicRng(generator(stream_seed(self.seed, stream)))
        report = bench_acceptance(
            thrust_n=thrust_n,
            ue_ms=eng.exhaust_velocity_ms,
            rated_burn_s=eng.rated_burn_s,
            fuel_available_kg=max(0.0, fuel_available_kg),
            defect_p=bench_defect_p(novelty, tech_level(self)),
            rng=rng,
            tank_defect_p=tank_defect_p,
        )
        return report, report["wear_s"]

    def build_child(self, ship_id: str, design: dict[str, Any] | None = None) -> bool:
        """ORBITING + hold >= cost -> a child probe with a MUTATED genome.

        EVO-V1: the child is not a photocopy. Its blueprint (drive family,
        stage count, mass split) and its behaviour traits are a bounded
        mutation of the parent's, capped by the technology the fleet has
        actually earned (tech_level). Propellant is transferred, never created.
        """
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if len(self.ships) >= MAX_SHIPS:
            return self._fail(ship, "fleet_limit")
        child_id = f"{ship.id}-c{ship.children + 1}"
        from vnp_sim.universe.bots import DeterministicRng

        # Every ATTEMPT draws a fresh mutation (build_attempts): a refused
        # blueprint (an unbuildable mutation) must not lock the parent onto
        # the same dead draw forever -- the next attempt redraws.
        ship.build_attempts += 1
        mut_rng = DeterministicRng(
            generator(
                stream_seed(self.seed, f"genome:{child_id}a{ship.build_attempts}")
            )
        )
        # A pilot may steer the blueprint; replication noise is applied on top,
        # so even a designed child is not an exact copy (that is the evolution).
        base = self.apply_design(ship, design) if design else ship.genome
        child_genome = base.mutate(mut_rng, tech_level(self))
        # 2026-12-04: the price is the ACTUAL child's component sum (the
        # assembly in engineering/probe.py; dry == sum of its components)
        # times the §9.2 production loss — replacing the flat 240 kg that
        # conjured a 500 kg bus + a free rover out of nothing. The blueprint
        # must also be ASSEMBLABLE: a mutation whose budget does not close
        # (hull <= 0) or whose power does not balance is honestly unbuildable
        # (spec 20: mutations may make production impossible).
        from vnp_sim.engineering.probe import build_vn_probe

        design_build = build_vn_probe(
            child_genome.dry_kg,
            child_genome.engine_name,
            child_genome.rover_count,
            child_genome.fuel_cap_kg,
            child_genome.stages,
            child_genome.engines,
        )
        violations = design_build.validate()
        if violations:
            return self._fail(
                ship,
                "design_invalid:" + ",".join(v.code for v in violations),
            )
        cost = design_build.dry_mass_kg * BUILD_LOSS_FACTOR
        if ship.hold_kg < cost:
            return self._fail(ship, "not_enough_mass")
        ship.hold_kg -= cost
        self.production_waste_kg += cost - design_build.dry_mass_kg
        ship.children += 1
        # Fuel: the 40% endowment, then a viability top-up. A child that cannot
        # even afford the deorbit burn is a permanently dead fleet slot (it can
        # neither mine nor build from orbit), so the parent feeds it up to at
        # least its own landing cost. Conservation holds: this is transferred,
        # never created, and capped by the parent's remaining tank.
        child_fuel = ship.fuel_kg * CHILD_FUEL_SHARE
        child_stranded = False
        try:
            planet = self.planet(ship.planet_id)
            v_orb = low_orbit_speed_ms(planet)
            g_ms2 = surface_gravity_ms2(planet)
            child_thrust = child_genome.thrust_kn * 1000.0
            child_ue_ms = child_genome.ue_kms * 1000.0
            # 2026-12-04: viability is LAND + ASCEND. A child that can land
            # but never take off again (a heavy low-ue mutation) is a dead
            # fleet slot that squats on the depot -- the top-up must cover the
            # full round trip, not just the deorbit burn. PHYS stage 10: both
            # tickets are the HONEST surface burns priced on the CHILD's own
            # cluster thrust and local gravity, and the BIRTH GUARANTEE
            # (owner decision 2026-12-07) refuses a blueprint that is
            # physically unlaunchable here (too_heavy) or that the parent
            # cannot feed up to a landable+ascendable tank (stranded).
            land_ticket = surface_burn_ticket(
                child_genome.dry_kg, v_orb, child_thrust, g_ms2,
                child_ue_ms, child_genome.stages, phase="landing",
            )
            asc_ticket = surface_burn_ticket(
                child_genome.dry_kg, v_orb, child_thrust, g_ms2,
                child_ue_ms, child_genome.stages, phase="ascent",
            )
            if land_ticket is None or asc_ticket is None:
                child_stranded = True  # physically dead here: refuse the print
            else:
                need_land = land_ticket[1] + asc_ticket[1]
                # Reserve the parent's own landing fuel: the top-up may never
                # strand the builder to feed the child.
                parent_keep_ticket = surface_burn_ticket(
                    ship.dry_kg + ship.hold_kg, v_orb, ship.thrust_n, g_ms2,
                    ship.ue_ms, ship.stages, phase="landing",
                )
                parent_keep = (
                    parent_keep_ticket[1] if parent_keep_ticket else 0.0
                )
                spare = max(0.0, ship.fuel_kg - child_fuel - parent_keep)
                headroom = min(spare, child_genome.fuel_cap_kg - child_fuel, need_land - child_fuel)
                if headroom > 0.0:
                    child_fuel += headroom
                if child_fuel + 1e-9 < need_land:
                    child_stranded = True  # fed to the cap and still cannot land+ascend
        except KeyError:
            pass
        if child_stranded:
            ship.children -= 1  # the blueprint was refused: no slot consumed
            ship.hold_kg += cost  # the ore is not spent on a stillborn build
            self.production_waste_kg -= cost - design_build.dry_mass_kg
            return self._fail(
                ship,
                "child_stranded" if asc_ticket is not None else "too_heavy_to_lift",
            )
        # PHYS stage 11 (§16): the fresh stack passes a bench acceptance fire
        # BEFORE entering service. Propellant is the builder's spare tank
        # (the child's endowment is already earmarked); a defect found here
        # seeds the child's engine-hours ledger -- the pilot sees honest
        # telemetry (engine_hours > 0 at birth) and decides: refit or accept.
        _HW_FIELDS = (
            "engine_name", "stages", "dry_kg", "engines",
            "fuel_frac", "hold_frac", "rover_count",
        )
        base_d = base.as_dict()
        novelty = sum(
            1 for k in _HW_FIELDS if base_d.get(k) != child_genome.as_dict().get(k)
        )
        bench, bench_wear_s = self._bench_new_drive(
            stream=f"bench:{child_id}a{ship.build_attempts}",
            thrust_n=child_genome.thrust_kn * 1000.0,
            engine_name=child_genome.engine_name,
            novelty=novelty,
            fuel_available_kg=ship.fuel_kg - child_fuel,
            tank_defect_p=bench_tank_defect_p(novelty, tech_level(self)),
        )
        ship.fuel_kg = max(0.0, ship.fuel_kg - bench["burn_kg"])
        ship.fuel_kg -= child_fuel
        self.spawn_ship(
            child_id,
            ship.star_id,
            ship.planet_id,
            is_bot=ship.is_bot,
            bot_class=ship.bot_class,
            gen=ship.gen + 1,
            fuel_kg=child_fuel,
            genome=child_genome,
            parent_id=ship.id,
            engine_s=bench_wear_s,
        )
        # PHYS stage 12 (§16 герметичность): the bench's seal check decides
        # the child's tank condition -- a found leak starts the craft's life
        # with a measurable tank_leak_frac (the pilot sees it in telemetry
        # and decides: refit the seal or fly with the surcharge).
        child = self.ships[child_id]
        child.tank_leak_frac = float(bench["leak_frac"])
        self._emit(
            "SHIP_BUILT",
            parent_id=ship_id,
            child_id=child_id,
            cost_kg=round(cost, 1),
            waste_kg=round(cost - design_build.dry_mass_kg, 1),
            child_fuel_kg=round(child_fuel, 1),
            child_gen=ship.gen + 1,
            bench_burn_kg=round(bench["burn_kg"], 1),
            bench_complete=bench["complete"],
            bench_defect=bench["defect"],
            bench_hours=round(bench_wear_s / 3600.0, 2),
            bench_tank_defect=bench["tank_defect"],
            bench_leak_frac=round(bench["leak_frac"], 4),
            parent_genome=ship.genome.as_dict(),
            child_genome=child_genome.as_dict(),
            evolved=(child_genome.as_dict() != ship.genome.as_dict()),
        )
        return True

    # ---------------- bot runner (external pilots are untrusted code) -------
    def reachable_targets(self, ship: Ship) -> list[dict[str, Any]]:
        """Pre-computed hop menu: what this ship can actually afford, and why.

        This is the environment half of the bot API (owner directive
        2026-12-01): an external agent should not have to re-derive the rocket
        equation to decide where to fly. Every candidate is scored with the
        ship's own staged Δv budget; `affordable` is the sim's verdict, so the
        bot can plan around real physics instead of guessing.
        """
        here = self.planet(ship.planet_id)
        dry = ship.dry_kg + ship.hold_kg
        out: list[dict[str, Any]] = []
        for p in self._intel["planets"]:
            pid = str(p["id"])
            if pid == ship.planet_id:
                continue
            tgt = self.planet(pid)
            inter = tgt.star_id != here.star_id
            try:
                from_pos = self.planet_pos_au(here)
                to_pos = self.planet_pos_au(tgt)
                dist_m = math.dist(from_pos, to_pos) * AU_M
                v = hop_cruise_ms(here.star_id, tgt.star_id, ship.engine_name)
                if inter:
                    dv_ms = 2.0 * v
                    wait = 0
                    total_s = hop_duration_s(
                        dist_m, v, ship.thrust_n / (dry + ship.fuel_kg)
                    )
                else:
                    mu = star_mu(self.stars[here.star_id])
                    dv_ms, t_h_s = hohmann(here.a_au, tgt.a_au, mu)
                    wait = self._window_wait_ticks(here, tgt) or 0
                    total_s = wait * TICK_SECONDS + t_h_s
                # PHYS stage 4: menu prices match what travel_to_planet
                # charges (staged inverse for the hop) -- a menu the wallet
                # cannot disagree with.
                fuel_req = staged_fuel_for_dv(
                    dry, dv_ms, ship.ue_ms, ship.stages
                )
                # Reserve the deorbit burn at the target: a hop must leave the
                # ship able to land, not merely to arrive in orbit. PHYS
                # stage 10: the honest descent ticket at the TARGET world
                # (its gravity, this ship's cluster thrust); a craft that
                # physically cannot land there is marked land_ok=False and
                # never counted affordable.
                landing_ticket = surface_burn_ticket(
                    dry,
                    low_orbit_speed_ms(tgt),
                    ship.thrust_n,
                    surface_gravity_ms2(tgt),
                    ship.ue_ms,
                    ship.stages,
                    phase="landing",
                )
                land_ok = landing_ticket is not None
                land_req = landing_ticket[1] if land_ok else float("inf")
                fuel_req += land_req
                # PHYS stage 12 (§15): a leaking seal's surcharge is part of
                # the honest ticket (the menu the wallet cannot disagree
                # with -- travel_to_planet charges priced + surcharge).
                fuel_req *= 1.0 + ship.tank_leak_frac
            except (KeyError, ValueError, OverflowError):
                continue
            years = total_s / YEAR_S
            out.append(
                {
                    "planet_id": pid,
                    "star_id": p["star_id"],
                    "name": p["name"],
                    "interstellar": inter,
                    "dist_ly": round(dist_m / LIGHT_YEAR_M, 3),
                    "dv_kms": round(dv_ms / 1000.0, 2),
                    "fuel_kg": round(fuel_req, 1),
                    "years": round(years, 2),
                    "window_wait_days": round(wait * TICK_SECONDS / 86400.0, 1),
                    # PHYS stage 10: whether this craft can physically land
                    # there at all (its cluster thrust vs the target gravity).
                    "land_ok": land_ok,
                    "affordable": land_ok and ship.fuel_kg + 1e-9 >= fuel_req,
                }
            )
        out.sort(key=lambda t: (not t["affordable"], t["years"], t["planet_id"]))
        return out

    def _bot_observation(self, ship: Ship) -> dict[str, Any]:
        depot_kg = 0.0
        if ship.state == "LANDED":
            surface = self.get_surface(ship.planet_id)
            depot_kg = sum(surface.stored_kg.values())
        last_result = ship.last_result
        ship.last_result = None  # one-shot feedback, delivered exactly once
        tech = tech_level(self)
        # --- DRONE-F: rover telemetry (the pilot's own asset) ---------------
        # A deployed rover is the ship's craft; its status is honest fleet
        # telemetry (not foreign truth). The hop menu lets the pilot dispatch
        # it without re-deriving the rocket equation.
        rover_info: dict[str, Any] | None = None
        if ship.rover_planet_id:
            try:
                rover_surface = self.get_surface(ship.rover_planet_id)
                rover_unit = rover_surface.units.get(rover_unit_id(ship.id))
                if rover_unit is not None and rover_unit.alive:
                    rover_info = {
                        "unit_id": rover_unit.id,
                        "planet_id": ship.rover_planet_id,
                        "fuel_kg": round(rover_unit.fuel_kg, 1),
                        "fuel_cap_kg": round(rover_unit.fuel_cap_kg, 1),
                        "cargo_kg": round(rover_unit.cargo_kg, 1),
                        "depot_kg": round(sum(rover_surface.stored_kg.values()), 1),
                        # PHYS stage 3: a grounded rover (worn drive) must not
                        # be offered hops -- and the pilot must know why.
                        "engine_worn": bool(rover_unit.engine_worn_out),
                        "engine_wear": round(rover_unit.parts["engine"].wear, 4),
                        "temp_c": round(rover_unit.temp_c, 1),
                        "hops": self.drone_hop_menu(ship.rover_planet_id, rover_unit.id),
                        # Honest telemetry from the ship's own craft: the
                        # rover's BELIEF that nothing is left to mine (its
                        # memory holds no usable deposit). Not world truth --
                        # the pilot decides what to do with it.
                        "deposits_known": len(rover_unit.brain.known_deposits),
                        "exploring": rover_unit.brain.explore_index
                        < _explore_points_count(rover_unit.brain),
                    }
            except KeyError:
                rover_info = None
        # --- Surface-access budget (bot API, owner directive f) -------------
        # The pilot cannot see planet radii, so the sim tells it what a landing
        # and an ascent would cost right now. Without this a heavy child born
        # with a low-ue drive keeps proposing deploys it can never pay for.
        # PHYS stage 10: both tickets are the HONEST surface burns (gravity
        # losses from the real stack and cluster thrust); when the burn is
        # physically impossible (the stack's TWR cannot climb / arrest the
        # fall) the ticket is None and can_land/can_ascend come back False --
        # the physics refusal, not a fuel shortage.
        landing_fuel = ascent_fuel = None
        can_land = can_ascend = None
        if ship.state in ("ORBITING", "LANDED"):
            planet = self._ship_planet(ship)
            v_orb = low_orbit_speed_ms(planet)
            g_ms2 = surface_gravity_ms2(planet)
            ue = ship.ue_ms  # effective: an old drive pays more (PHYS stage 3)
            landing_ticket = surface_burn_ticket(
                ship.dry_kg + ship.hold_kg, v_orb, ship.thrust_n, g_ms2,
                ue, ship.stages, phase="landing",
            )
            landing_fuel = landing_ticket[1] if landing_ticket else None
            # Ascent is quoted worst-case: return with a full cargo bay aboard.
            ascent_ticket = surface_burn_ticket(
                ship.dry_kg + ship.hold_cap_kg, v_orb, ship.thrust_n, g_ms2,
                ue, ship.stages, phase="ascent",
            )
            ascent_fuel = ascent_ticket[1] if ascent_ticket else None
            # PHYS stage 12 (§15): the quoted tickets carry the leak
            # surcharge (deploy/recall check priced + surcharge).
            if landing_fuel is not None:
                landing_fuel *= 1.0 + ship.tank_leak_frac
            if ascent_fuel is not None:
                ascent_fuel *= 1.0 + ship.tank_leak_frac
            can_land = (
                landing_ticket is not None and ship.fuel_kg + 1e-9 >= landing_fuel
            )
            can_ascend = (
                ascent_ticket is not None and ship.fuel_kg + 1e-9 >= ascent_fuel
            )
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
                "hold_cap_kg": round(ship.hold_cap_kg, 3),
                "fuel_kg": round(ship.fuel_kg, 3),
                "fuel_cap_kg": round(ship.fuel_cap_kg, 3),
                # PHYS stage 10: mounted cluster + honest cluster thrust.
                "engines": max(1, ship.engines),
                "thrust_kn": round(ship.thrust_n / 1000.0, 1),
                "rover_available": ship.rover_available,
                "rover_planet_id": ship.rover_planet_id,
                "rover": rover_info,
                "depot_kg": round(depot_kg, 3),
                "children": ship.children,
                "gen": ship.gen,
                "engine": ship.engine_name,
                "engine_hours": round(ship.engine_hours, 2),
                "engine_rated_hours": round(ship.engine.rated_burn_s / 3600.0, 1),
                "engine_worn": ship.engine_worn_out,
                # PHYS stage 12 (§15): the pilot sees the per-module state and
                # the tank condition -- the §16 detect-and-decide loop needs
                # honest telemetry to act on.
                "modules_ok": ship.alive_module_count(),
                "modules_mounted": max(1, ship.engines),
                "tank_leak_pct": round(ship.tank_leak_frac * 100.0, 1),
                "leaked_kg": round(ship.leaked_kg, 1),
                "bus_wear": round(ship.bus_wear, 4),
                "refit_cost_kg": round(self._refit_cost_kg(ship), 1),
                "ue_effective_kms": round(ship.ue_ms / 1000.0, 2),
                "hops": ship.hops,
                "visited_stars": list(ship.visited_stars),
                "dv_budget_kms": round(ship.dv_budget_kms(), 2),
                "landing_fuel_kg": None if landing_fuel is None else round(landing_fuel, 1),
                "ascent_fuel_kg": None if ascent_fuel is None else round(ascent_fuel, 1),
                "can_land": can_land,
                "can_ascend": can_ascend,
            },
            # --- EVO-V1: the design channel (bot may propose a child build) ---
            "genome": ship.genome.as_dict(),
            "tech_level": tech,
            "tech_unlocked": {
                "chemical": 0 <= tech,
                "nuclear-thermal": 1 <= tech,
                "nuclear-pulse": 2 <= tech,
                "fusion": 3 <= tech,
            },
            "design_limits": {
                "stages": [1, 5],
                "dry_kg": [100_000.0, 400_000.0],  # >=100 t (directive)
                "rover_count": [1, 4],
                "fuel_frac": [0.35, 1.6],
                "hold_frac": [0.35, 2.0],
                # PHYS stage 10: the cluster space + the public closure
                # constants a mother probe needs to design a child that both
                # fits its dry target (hull budget) and lifts off honestly.
                "engines": [1, ENGINE_CLUSTER_MAX],
                "engine_module_kg": dict(_engine_module_kg()),
                "cluster_ref": {
                    "bus_ref_total_kg": _bus_ref_total_kg(),
                    "ref_dry_kg": SHIP_DRY_KG,
                    "ref_rover_kg": 2 * 6_000.0,  # 2 x research-drone build
                    "tank_kg_per_prop_kg": _tank_kg_per_prop(),
                },
            },
            # --- environment menu, scored with THIS ship's physics ---
            "targets": self.reachable_targets(ship) if ship.state == "ORBITING" else [],
            "fleet": [s.to_view(self.tick, self) for s in self.ships.values()],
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
                self.recall(ship.id, action.get("hold_kg"))
            elif atype == "drone_send":
                # DRONE-F: dispatch THIS ship's rover on an intra-system hop.
                # The environment validates fuel/window; refusals come back as
                # ACTION_FAILED with one-shot feedback like every other action.
                target_pid = str(action.get("planet_id", ""))
                if not ship.rover_planet_id:
                    self._emit(
                        "ACTION_FAILED", ship_id=ship.id, reason="rover_not_deployed"
                    )
                    ship.last_result = "rover_not_deployed"
                else:
                    ok = self.drone_travel_to_planet(
                        ship.rover_planet_id, rover_unit_id(ship.id), target_pid
                    )
                    if not ok:
                        # The pilot must learn the refusal too (its own
                        # one-shot feedback), not just the drone.
                        ship.last_result = "drone_refused"
            elif atype == "build":
                # EVO-V1: the pilot may propose the child's blueprint. The sim
                # validates every field and clamps it to the earned technology
                # level (firewall I-1: bots propose, the world decides).
                design = action.get("design")
                self.build_child(ship.id, design=design if isinstance(design, dict) else None)
            elif atype == "refine":
                self.refine(ship.id, action.get("kg"))
            elif atype == "load_depot":
                self.load_depot(ship.id, action.get("kg"))
            elif atype == "jettison":
                # Owner bug 2026-12-03: vent cargo that strands the probe.
                # The sim clamps the amount and keeps the ledger honest.
                self.jettison(ship.id, action.get("kg"))
            elif atype == "refit":
                # PHYS stage 7 (§10.4): overhaul a spent drive from hold stock.
                self.refit_drive(ship.id)
            elif atype == "refine":
                # Onboard ISRU: hold ore -> propellant (p-smelter, 2026-12-06).
                self.refine_propellant(ship.id)
            else:
                self._emit("BOT_ERROR", ship_id=ship.id, error=f"unknown action type: {atype}")

    def refine(self, ship_id: str, kg: float | None = None) -> bool:
        """Bus ISRU plant: HOLD ORE -> PROPellant, in orbit or on the ground.

        The bus carries the same 1:1 refining plant its rovers use (it built
        them; recall() has always converted depot ore into the tank at
        ascent). Refining needs no planet -- the limiting resource is the
        ore itself, not plumbing. 2026-12-05 (owner: fleet freeze diag):
        without this a bus that ascended and then spent its tank (child
        endowment, a hop) starved in orbit with a FULL hold -- unable to
        land, unable to refuel, a dead slot forever (5/7 ships were
        orbiting with 3-21 t fuel and 36-80 t holds, not_enough_fuel x773).

        `kg` clamps to [0, min(hold, tank space)]; None = as much as fits.
        Mass moves hold -> tank (one substance ledger, never created).
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        space = ship.fuel_cap_kg - ship.fuel_kg
        want = ship.hold_kg if kg is None else min(float(kg), ship.hold_kg)
        conv = max(0.0, min(want, space))
        if conv <= 1e-9:
            return self._fail(ship, "nothing_to_refine")
        ship.hold_kg -= conv
        ship.fuel_kg += conv
        self._emit(
            "ISRU_REFINED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            kg=round(conv, 3),
            fuel_kg=round(ship.fuel_kg, 1),
        )
        return True

    def load_depot(self, ship_id: str, kg: float | None = None) -> bool:
        """LANDED housekeeping: move depot stock into the hold.

        The landed bus is parked AT the landing site -- the depot pile is
        the base store. recall() has always loaded the hold from the depot
        at ascent; but a mother that needs 125 t for a child while the
        trickle-fed depot only ever held it in slices could never afford
        the ascent that came bundled with the only loading path. This is
        the same ledger without the rocket attached.
        """
        ship = self.ships[ship_id]
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        surface = self.get_surface(ship.planet_id)
        space = ship.hold_cap_kg - ship.hold_kg
        depot_total = sum(surface.stored_kg.values())
        want = depot_total if kg is None else min(float(kg), depot_total)
        load = max(0.0, min(want, space))
        if load <= 1e-9:
            return self._fail(ship, "nothing_to_load")
        got = surface.draw_depot(load)
        if got <= 1e-9:
            return self._fail(ship, "nothing_to_load")
        ship.hold_kg += got
        surface.export_mass(got)
        self._emit(
            "DEPOT_LOADED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            kg=round(got, 3),
            hold_kg=round(ship.hold_kg, 1),
        )
        return True

    def apply_design(self, ship: Ship, design: dict[str, Any]) -> Genome:
        """Clamp a bot-proposed child blueprint into legal, buildable bounds."""
        g = ship.genome
        tech = tech_level(self)
        name = str(design.get("engine", g.engine_name))
        if name not in ENGINES or engine(name).tier > tech:
            name = g.engine_name  # unbuildable drive: keep the parent's
        try:
            stages = int(design.get("stages", g.stages))
        except (TypeError, ValueError):
            stages = g.stages
        try:
            dry = float(design.get("dry_kg", g.dry_kg))
        except (TypeError, ValueError):
            dry = g.dry_kg
        try:
            fuel_frac = float(design.get("fuel_frac", g.fuel_frac))
        except (TypeError, ValueError):
            fuel_frac = g.fuel_frac
        try:
            hold_frac = float(design.get("hold_frac", g.hold_frac))
        except (TypeError, ValueError):
            hold_frac = g.hold_frac
        traits = dict(g.traits)
        raw_traits = design.get("traits")
        if isinstance(raw_traits, dict):
            for k in TRAIT_KEYS:
                if k in raw_traits:
                    try:
                        traits[k] = min(1.0, max(0.0, float(raw_traits[k])))
                    except (TypeError, ValueError):
                        pass
        try:
            rover_count = int(design.get("rover_count", g.rover_count))
        except (TypeError, ValueError):
            rover_count = g.rover_count
        try:
            # PHYS stage 10: the cluster count is a design field too. It is
            # pure CONSTRUCTION (more identical modules, no new physics), so
            # it is not gated by the technology tier -- only by the hull
            # budget, which the validator referees.
            engines = int(design.get("engines", g.engines))
        except (TypeError, ValueError):
            engines = g.engines
        return replace(
            g,
            engine_name=name,
            stages=max(1, min(5, stages)),
            dry_kg=max(100_000.0, min(400_000.0, dry)),
            rover_count=max(1, min(4, rover_count)),
            fuel_frac=max(0.35, min(1.6, fuel_frac)),
            hold_frac=max(0.35, min(2.0, hold_frac)),
            engines=max(1, min(ENGINE_CLUSTER_MAX, engines)),
            traits=traits,
        ).clamp_to_tech(tech)

    # ---------------- ticking ----------------
    def step(self, ticks: int = 1, extra_active_planet: str | None = None) -> None:
        """Advance the clock; arrivals always, surfaces/bots when not warping."""
        if ticks > WARP_FAST_THRESHOLD:
            self._step_fast(ticks, extra_active_planet)
            return
        for _ in range(ticks):
            self.tick += 1
            for ship in self.ships.values():
                self._age_ship_panels(ship, 1)
                if ship.state == "TRANSIT" and self.tick >= ship.arrival_tick:
                    self._arrive(ship)
            for flight in list(self.drone_flights.values()):
                if self.tick >= flight.arrival_tick:
                    self._drone_arrive(flight)
            if self.tick % DECIDE_EVERY_TICKS == 0:
                self._run_bot_decisions()
                self.maintain_rovers()
                self._check_fleet_mortality()
            active = {s.planet_id for s in self.ships.values() if s.state == "LANDED"}
            if extra_active_planet:
                active.add(extra_active_planet)
            for pid in sorted(active):
                self._advance_surface(pid, 1, self.tick)

    def _advance_surface(self, planet_id: str, n_ticks: int, end_tick: int) -> None:
        """Run n_ticks of rover work ending at end_tick (the warp sub-step).

        The rover state machine cannot be integrated analytically (energy gates
        each action, path following is stepwise, the mining rng is drawn per
        completed op), so warp sub-steps it: n_ticks real ticks of work, ending
        on the tick the environment should be sampled at. n_ticks = 1 is exactly
        the per-tick slow path.
        """
        surface = self.get_surface(planet_id)
        start = max(0, end_tick - max(1, int(n_ticks)) + 1)
        for t in range(start, end_tick + 1):
            for payload in surface.advance(t):
                self.pending.append(payload)

    def _step_fast(self, ticks: int, extra_active_planet: str | None = None) -> None:
        """Warp stride: flights AND bot logic keep running (owner directive).

        EVO-V2 (2026-12-01): the v3 warp froze surfaces and never polled a bot,
        so at high speed the fleet stopped evolving and probes sat idle on
        planets forever. Now the stride is split into bounded work units:

          - every arrival in the stride is still resolved exactly (the flight
            simulation is never approximated);
          - bots are polled on a coarsened grid, at most WARP_MAX_DECIDE_ROUNDS
            times per call, so a million-year step costs a bounded number of
            decisions instead of one per sim hour;
          - active surfaces advance a bounded, proportional budget per stride
            (window-sized sub-sol steps spread evenly), so mining/rover life
            keeps pace with wall time at any multiplier and no sampled window
            can drain a pack through an unnatural night.
        """
        target = self.tick + ticks
        if target <= self.tick:
            return
        # P2-T2: read at call time so tests/owners can flip the mode per run;
        # False keeps this method byte-identical to the historical warp.
        analytic = ANALYTIC_WARP
        decide_every = max(
            DECIDE_EVERY_TICKS, ticks // max(1, WARP_MAX_DECIDE_ROUNDS)
        )
        # Surface work budget for the whole stride: full speed when the stride
        # is small, a 1-in-DUTY sampling when it is huge (window-capped).
        budget = min(ticks, max(WARP_SURFACE_BUDGET, ticks // WARP_SURFACE_DUTY))
        n_surface_steps = max(1, -(-budget // WARP_SURFACE_WINDOW))  # ceil
        step_ticks = max(
            1, min(WARP_SURFACE_WINDOW, -(-budget // n_surface_steps))  # ceil
        )
        surface_every = max(1, ticks // n_surface_steps)
        # 2026-12-05 (owner: "почему зонды не покидают планету"): the raw
        # quotient samples the sol with a near-one-sol step, so the window's
        # time-of-day crawls by only ~15 min per window. A rover at the base
        # over a night band then catches dozens of NIGHT windows in a row --
        # the pack drains (idle + heaters) before a single DAY window ever
        # recharges it, the miner dies of energy_starvation, the bay builds
        # a replacement from its wreck, which dies the same night: the fleet
        # ate itself to zero mass in ~365 years (diag 2026-12-05: 46
        # energy_starvation deaths per stride, wrecks->fab->wreck churn).
        # Snap the interval to half-sol offsets: window k lands at phase k/2
        # of the sol, day and night windows strictly alternate, the sampled
        # duty matches the real 50/50 sol split, and the average cadence
        # (surface ticks per stride) stays the same -- no pace tuning.
        _sol = 1440  # ticks per sol (world/environment.sun_state cycle)
        _half = _sol // 2
        if surface_every > _sol:
            # m whole sols + exactly half a sol: window k lands at phase k/2
            # of the sol, so day and night windows strictly alternate.
            m = max(1, (surface_every - _half) // _sol)
            surface_every = m * _sol + _half
        next_decide = ((self.tick // decide_every) + 1) * decide_every
        next_surface = self.tick + surface_every
        while self.tick < target:
            if analytic:
                # P2-T4 (§6.5): the jump is planned by the adaptive step --
                # the scheduler's next significant event (transit arrivals)
                # plus the characteristic times (bot decision grid, surface
                # sub-cadence). The walk LANDS exactly on every horizon, so
                # nothing significant is ever crossed (§6.6); near a
                # boundary the step shrinks to boundary - now automatically.
                jump = adaptive_step(
                    self.tick,
                    target,
                    scheduled=self.scheduler.next_time(),
                    characteristic=(next_decide, next_surface),
                )
                released = self.scheduler.advance_to(jump)
            else:
                # Fallback (byte-identical): the historical arrival scan.
                arrivals = [
                    s.arrival_tick
                    for s in self.ships.values()
                    if s.state == "TRANSIT" and s.arrival_tick > self.tick
                ]
                arrivals += [
                    f.arrival_tick
                    for f in self.drone_flights.values()
                    if f.arrival_tick > self.tick
                ]
                jump = min(
                    target, next_decide, next_surface, *(arrivals or [target])
                )
                released = ()
            prev_tick = self.tick
            self.tick = jump
            # PHYS stage 8 (§14): panel ageing accrues ANALYTICALLY for the
            # whole jumped span (one exp() per ship per jump) -- warp-honest,
            # the dose is paid by sim time, not by the number of jump steps.
            span = jump - prev_tick
            if span > 0:
                for ship in self.ships.values():
                    self._age_ship_panels(ship, span)
            for ship in self.ships.values():
                if ship.state == "TRANSIT" and self.tick >= ship.arrival_tick:
                    self._arrive(ship)
            for flight in list(self.drone_flights.values()):
                if self.tick >= flight.arrival_tick:
                    self._drone_arrive(flight)
            if analytic and released:
                self._assert_transits_released(released)
            if self.tick >= next_decide:
                self._run_bot_decisions()
                self.maintain_rovers()
                self._check_fleet_mortality()
                next_decide = ((self.tick // decide_every) + 1) * decide_every
            if self.tick >= next_surface:
                active = {
                    s.planet_id for s in self.ships.values() if s.state == "LANDED"
                }
                if extra_active_planet:
                    active.add(extra_active_planet)
                # Sub-step the rover state machine: step_ticks (< half a sol)
                # of real work per surface step, spread evenly across the
                # stride (see WARP_SURFACE_WINDOW / WARP_SURFACE_DUTY).
                for pid in sorted(active):
                    if analytic:
                        # P2-T2: the complement BEFORE the window is advanced
                        # analytically (resources only), so the surface's
                        # clock runs with sim time instead of freezing.
                        self._catch_up_surface_to(pid, self.tick - step_ticks)
                    self._advance_surface(pid, step_ticks, self.tick)
                next_surface += surface_every
        if analytic:
            # P2-T2 tail: the last window may end before the stride does --
            # bring every still-active surface up to the exact stride end.
            active = {s.planet_id for s in self.ships.values() if s.state == "LANDED"}
            if extra_active_planet:
                active.add(extra_active_planet)
            for pid in sorted(active):
                self._catch_up_surface_to(pid, target)
        else:
            # P2-T4: the fallback never consults the scheduler mid-stride;
            # release whatever it holds up to the stride end so the live set
            # stays exact (no handlers registered -- the scan was the jump
            # authority on this path).
            self.scheduler.advance_to(target)

    def _assert_transits_released(self, released: list[SimEventRecord]) -> None:
        """P2-T4 belt (§6.6): every scheduler-released arrival is resolved.

        The scan and the scheduler are two independent sources of the same
        truth; if they ever disagree, the corpus skipped or duplicated a
        significant event -- fail loud instead of drifting silently.
        """
        for record in released:
            if record.kind == SHIP_TRANSIT_ARRIVAL:
                ship = self.ships.get(record.params.get("ship_id", ""))
                if ship is not None and ship.state == "TRANSIT":
                    raise AssertionError(
                        f"§6.6: scheduler released {record.id} at "
                        f"{record.t_min} but ship {ship.id} is still TRANSIT "
                        f"(arrival {ship.arrival_tick})"
                    )
            elif record.kind == DRONE_TRANSIT_ARRIVAL:
                unit_id = record.params.get("unit_id", "")
                flight = self.drone_flights.get(unit_id)
                if flight is not None and flight.arrival_tick <= self.tick:
                    raise AssertionError(
                        f"§6.6: scheduler released {record.id} at "
                        f"{record.t_min} but drone flight {unit_id} is still "
                        f"airborne (arrival {flight.arrival_tick})"
                    )

    def _catch_up_surface_to(self, planet_id: str, end_tick: int) -> None:
        """Analytic resource catch-up of one surface to ``end_tick`` (P2-T2).

        Calls WorldState.catch_up for the complement span and moves the
        exact-tick event payloads into the universe's pending stream (the
        same channel the stepwise windows drain into). No-op when the
        surface is already at/past the target.
        """
        surface = self.get_surface(planet_id)
        gap = int(end_tick) - surface.tick
        if gap <= 0:
            return
        surface.catch_up(gap, int(end_tick))
        for payload in surface.drain_pending():
            self._emit_payload_chronological(payload)

    def _emit_payload_chronological(self, payload: dict[str, Any]) -> None:
        """Append an event payload keeping the pending stream tick-ordered.

        The complement events describe the span BEFORE the current jump
        tick, but they are produced after that jump's bot-decision events
        (which carry the jump tick). §6.6: the corpus must stay
        chronological, so a stamped payload is inserted before any
        already-queued stamped event with a LATER tick; unstamped payloads
        (stepwise window events, stamped by the corpus sink) keep their
        queue position.
        """
        tick = payload.get("tick")
        if tick is None:
            self.pending.append(payload)
            return
        idx = len(self.pending)
        while idx > 0:
            prev_tick = self.pending[idx - 1].get("tick")
            if prev_tick is not None and prev_tick > tick:
                idx -= 1
            else:
                break
        self.pending.insert(idx, payload)

    def _stamp_fresh_surface_event(self, surface: Any) -> None:
        """P2-T2: stamp the just-raised spawn/boarding event (analytic only).

        ``WorldState.spawn_unit`` raises its UNIT_LANDED/UNIT_SPAWNED event
        without a tick (the stepwise convention: the corpus sink anchors it).
        During an analytic warp the complement inserts stamped events into
        the pending stream and anchors on unstamped window events -- a
        decide-round spawn is NEWER than the complement target, so it must
        carry the universe tick or it would mis-anchor the insert. Gated on
        ANALYTIC_WARP: the fallback corpus stays byte-identical.
        """
        if ANALYTIC_WARP and surface._pending:
            last = surface._pending[-1]
            if "tick" not in last:
                last["tick"] = self.tick

    def _arrive(self, ship: Ship) -> None:
        target = self.planet(ship.target_planet_id)
        ship.state = "ORBITING"
        ship.star_id = target.star_id
        ship.planet_id = target.id
        ship.target_planet_id = ""
        ship.wait_ticks = 0
        ship.hops += 1
        if target.star_id not in ship.visited_stars:
            ship.visited_stars = (*ship.visited_stars, target.star_id)
        try:
            inter = self.planet(ship.depart_planet_id).star_id != target.star_id
        except KeyError:
            inter = False
        self._emit(
            "SHIP_ARRIVED",
            ship_id=ship.id,
            planet_id=target.id,
            star_id=target.star_id,
            gen=ship.gen,
            hops=ship.hops,
            stars_visited=len(ship.visited_stars),
            interstellar=inter,
        )

    def _emit(self, event: str, **data: Any) -> None:
        self.pending.append({"event": event, "tick": self.tick, **data})

    def drain_events(self) -> list[dict[str, Any]]:
        out, self.pending = self.pending, []
        return out

    # ---------------- display helpers (viewer/gateway) ----------------
    def evolution_report(self) -> dict[str, Any]:
        """Lineage state for the viewer / an external agent's selection loop.

        `best` is the genome of the fittest living probe: an agent that wants to
        run its own evolution over the API reads this, mutates it on its side
        and hands the result back through the build action's `design`.
        """
        ranked = sorted(self.ships.values(), key=fitness, reverse=True)
        best = best_genome(self)
        return {
            "tick": self.tick,
            "years": round(self.years, 3),
            "tech_level": tech_level(self),
            "generations": max((s.gen for s in self.ships.values()), default=1),
            "stars_reached": sorted({sid for s in self.ships.values() for sid in s.visited_stars}),
            "engines": sorted({s.engine_name for s in self.ships.values()}),
            "best": best.as_dict() if best else None,
            "lineage": [
                {
                    "id": s.id,
                    "gen": s.gen,
                    "fitness": round(fitness(s), 2),
                    "hops": s.hops,
                    "stars": len(s.visited_stars),
                    "children": s.children,
                    "genome": s.genome.as_dict(),
                }
                for s in ranked[:8]
            ],
        }

    def any_transit(self) -> bool:
        return any(s.state == "TRANSIT" for s in self.ships.values())

    def min_transit_remaining(self) -> int | None:
        remain = [
            s.arrival_tick - self.tick for s in self.ships.values() if s.state == "TRANSIT"
        ]
        remain += [f.arrival_tick - self.tick for f in self.drone_flights.values()]
        remain = [r for r in remain if r > 0]
        return min(remain) if remain else None

    def any_ship_active(self) -> bool:
        """True when some ship is LANDED or idle-orbiting (needs slow ticks)."""
        return any(s.state != "TRANSIT" for s in self.ships.values())
