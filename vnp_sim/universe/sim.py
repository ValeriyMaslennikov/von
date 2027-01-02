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
from dataclasses import dataclass, field
from typing import Any

from vnp_sim.core.contract import SurfaceLease
from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.core.scheduler import (
    EventScheduler,
    SimEventRecord,
    adaptive_step,
)
from vnp_sim.core.si import DECIDE_EVERY_TICKS
from vnp_sim.engineering.drone import (
    DRONE_ZBO_MAX,
)
from vnp_sim.engineering.production import PROP_SYNTH_J_PER_KG as _PROP_SYNTH_J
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
    # P3-T4 re-export: tests read panel_health_of_dose from sim
    # (historical import surface); the curve itself stays in
    # units/unit.py (single home).
    panel_health_of_dose,  # noqa: F401
)
from vnp_sim.universe import navigation
from vnp_sim.universe.assists import FlybyRoute, plan_flyby_route
from vnp_sim.universe.catalog import (
    TICKS_PER_YEAR,
    Planet,
    Star,
    best_planet,
    build_universe,
    distance_ly,
)
from vnp_sim.universe.comms import (
    MAX_TEXT_CHARS,
    MIN_RATE_BPS,
    distance_m_between,
    frame_ticks,
    light_delay_ticks,
    rate_bps_closed,
)
from vnp_sim.universe.economy import EconomyMixin
from vnp_sim.universe.fleet import FleetMixin

# Э1 (TZ-MULTISTAGE-TECH §5): the living-population scan (population_now in
# tech_progress). Private by convention -- the public gate input is the
# monotone registry (fleet_milestones).
from vnp_sim.universe.genome import (
    DRY_MAX,
    DRY_MIN,
    TECH_EXP_T3,
    TECH_EXP_T4,
    Genome,
    _living_milestones,
    best_genome,
    fitness,
    fleet_milestones,
    tech_level,
)
from vnp_sim.universe.minor import MinorBody, generate_minor_bodies
from vnp_sim.universe.observability import (
    PLANET_FOG,
    SURVEY_ERR0,
    SURVEY_EXACT_FRAC,
    SURVEY_TAU_DAYS,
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
from vnp_sim.universe.panels import PanelsMixin
from vnp_sim.universe.propulsion import (
    BUS_WEAR_PER_DV_KMS,
    CRUISE_CAP_MS,
    DEFAULT_ENGINE,
    ENGINE_CLUSTER_MAX,
    ENGINE_FAIL_FRACTION,
    FUEL_CAP_KG,
    HOLD_CAP_KG,
    REACTOR_RATED_S,
    SAIL_FAMILY,
    SHIP_DRY_KG,
    Engine,
    ascent_dv_ms,
    burn_time_s,
    drop_tank_fuel_for_dv,
    drop_tank_walk,
    ignition_burn_kg,
    landing_dv_ms,
    reactor_alive_blocks,
    reactor_bank_seconds,
    reactor_supply_w,
    staged_burn_from_ignition,
    staged_delta_v_kms,
    staged_delta_v_seq_kms,
    staged_fuel_for_dv,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
    surface_burn_ticket_seq,
    surface_burn_ticket_seq_ignition,
    ue_degradation_factor,
)
from vnp_sim.universe.propulsion import ENGINES as ENGINE_ROSTER
from vnp_sim.universe.reproduction import ReproductionMixin
from vnp_sim.universe.stages import StageStructure
from vnp_sim.world import terrain as terrain_mod

# --- Physical constants (SI) ---
# The celestial constants (G_MS2, SOLAR_MASS_KG, AU_M, ORBIT_ALT_M) moved to
# universe/orbits.py (P3-T1, move-don't-rewrite) and are re-imported above:
# orbits.py is their single home now. Time-frame constants stay here.
LIGHT_YEAR_M = 9.4607e15
TICK_SECONDS = 60.0  # 1 tick = 1 sim minute (PLAN.md 4.2)
# M5 (night 23): ONE calendar for the whole sim. The old 365.25-day
# constant published event duration_years in a year the snapshot clock
# does not run (tick / TICKS_PER_YEAR is the 365-day convention of
# core/si.py). Derived from the single source -- never retyped.
YEAR_S = TICKS_PER_YEAR * TICK_SECONDS
# --- Surface-burn loss models (PHYS stage 9/10) -----------------------------
# PHYS stage 10 (2026-12-07, honesty audit): BOTH surface burns are priced by
# the honest Meshchersky model with the craft's REAL stack (mass at ignition,
# cluster thrust, local gravity):
#   ascent  = propulsion.surface_burn_ticket(..., phase="ascent")  -- K ~ 0.2
#   landing = propulsion.surface_burn_ticket(..., phase="landing") -- K ~ 0.25
# The old constants below were blind multipliers: LOSS_LANDING = 1.0 was the
# T->infinity ideal (optimistic -- real descents pay gravity losses, Apollo LM
# paid ~1.16x), LOSS_ASCENT = 1.3 was a guess that MASKED an unlaunchable
# stack (T = 0.55-0.84, reports/STAGE-LAUNCH-PHYS9.md). LOSS_LANDING stays:
# tests/test_engine_wear.py and tests/test_honest_launch.py pin telemetry
# against it. LOSS_ASCENT had zero consumers and was removed (cleanup
# 2026-12-17; demo_bot keeps its own stdlib-only copy).
LOSS_LANDING = 1.0


def _engine_module_kg() -> dict[str, float]:
    """Per-family mass of ONE drive module (PHYS stage 10 design facts)."""
    from vnp_sim.engineering.probe import ENGINE_MODULE_KG

    return dict(ENGINE_MODULE_KG)


def _bus_ref_total_kg() -> float:
    """Reference replicator-bus mass the hull closure scales (public fact)."""
    from vnp_sim.engineering.probe import _REF_BUS_TOTAL

    return float(_REF_BUS_TOTAL)


def _tank_kg_per_prop(tank_material: str = "Ti-6Al-4V") -> float:
    """Tank shell mass per kg of propellant (hoop-stress sized, linear fit).

    PHASE 10-4 (TZ-SIM-DEEPENING §3): the shell MATERIAL is the tank class
    a design chose -- the per-prop rate follows the material's yield through
    the same hoop-stress sizing (a heavier-wall Al shell rates higher). The
    default keeps the legacy Ti number bit-identical.
    """
    from vnp_sim.engineering.components import tank_component
    from vnp_sim.engineering.materials import material
    from vnp_sim.engineering.probe import PROBE_PROPELLANT_KG, PROBE_TANK_PRESSURE_MPA

    ref = tank_component(
        "ref-tank", PROBE_PROPELLANT_KG, PROBE_TANK_PRESSURE_MPA,
        material(tank_material),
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
# source, 2026-12-04 tonnage rework: 120 t bus, 200 t hold, 450 t tank);
# CHILD_FUEL_SHARE / BUILD_LOSS_FACTOR moved to economy.py with P3-T2.

# START_FUEL_KG moved to reproduction.py with P3-T3 (spawn is its only
# consumer); re-imported here so the historical import surface is unchanged.
from vnp_sim.universe.reproduction import START_FUEL_KG  # noqa: E402

# Owner decision 2026-12-08 (base 7091ddc, closes EVO-CHECK decision #1):
# the population ceiling is REMOVED entirely — «максимальное количество
# кораблей вообще не ограничено». The fleet is bounded by physics only
# (propellant, mortality, depleted cells), not by a slot count. The knob
# stays patchable at runtime (capture_scenarios.py pins a finite fleet_cap
# per scenario; tests may pin it to exercise the clamp mechanism).
# None = unlimited. Read through the late binding _sim.MAX_SHIPS.
MAX_SHIPS: int | None = None


def _json_kms(value_kms: float, digits: int) -> float | None:
    """Round a km/s value for a JSON view; non-finite -> None (Э9).

    The sail family carries ue = inf and an unbounded dv budget (zero
    propellant): publishing Infinity would break every strict JSON consumer
    downstream (the gateway snapshot, the Godot client). Every finite value
    keeps the exact legacy rounding -- bit-identical for all existing ships.
    """
    return round(value_kms, digits) if math.isfinite(value_kms) else None
# Ship ISRU pacing (2026-12-06; V-13 closed 2026-12-28): the probe carries
# its own refinery (the p-smelter component of engineering/probe.py).
# The HONEST specific energy is the single-sourced PROP_SYNTH_J_PER_KG
# (216 MJ/kg = 60 kWh/kg: electrolysis 39.4 min / ~72% stack + liquefaction
# 10-13 -- see engineering/production.py); the old "~20 kWh/kg -> 0.25
# kg/tick" pace existed only as this comment and never drew any ledger.
# This constant is now the DERIVED REFERENCE RATE at the reference farm
# (700 m2 x 0.32 x 1361 W/m2 = 304,942 W at 1 AU): P*60s/216 MJ/kg. The
# LIVE per-ship rate is power-derived (chain_power_w at the local flux,
# health and bus caps included) -- actions and observables read that.

REF_CHAIN_POWER_W = 700.0 * 0.32 * 1361.0  # the reference farm at 1 AU
SHIP_ISRU_KG_PER_TICK = REF_CHAIN_POWER_W * 60.0 / _PROP_SYNTH_J  # ~0.0847

# PHYS stage 8 (spec §14) panel ageing moved to universe/panels.py with
# P3-T4 (move-don't-rewrite): the accrual policy arrives with the
# PanelsMixin SimState inherits below; units/unit.py keeps the BOL->EOL
# curve as the single source.
INTRA_CRUISE_MS = 8_000.0  # hops within a star system: months
INTER_CRUISE_MS = 30_000.0  # star-to-star: tens of thousands of years


# PHYS-V2: per-drive interstellar cruise caps (you must be able to brake with
# the propellant you kept, so cruise scales with ue). DERIVED values live in
# propulsion.CRUISE_CAP_MS (docs/PROPULSION_REALISM.md §2) -- this mirror is
# re-copied at import so older readers of sim.ENGINE_CRUISE_MS stay honest.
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
# PHASE 4 completion (universe/assists.py, owner-gated GRAV_ASSISTS): the
# scheduled telemetry point of a gravity-assist transit -- the tick the ship
# crosses the assist body's orbit and the flyby pump happens. Physically
# fixed at launch (cancellable=False), exactly like the arrival horizon.
SHIP_FLYBY = "SHIP_FLYBY"

# NOTE (cleanup 2026-12-17): a dead `ROVER_BODY_MASS_KG = 300.0` constant
# lived here with a false comment ("must equal units.unit.BODY_MASS_KG" --
# that one is 6_000.0). Zero consumers; removed. Git history keeps it.

# SHIP_COLORS moved to reproduction.py with P3-T3 (spawn is its only
# consumer; nothing else imported it from sim).


def rover_unit_id(ship_id: str) -> str:
    return f"{ship_id}-rover"


# ---------------- Мещерский / Циолковский (real formulas) ----------------
# fuel_for_dv / hop_duration_s / speed_at moved to universe/orbits.py (P3-T1)
# and are re-imported at the top -- bodies unchanged, callers unchanged.
def hop_cruise_ms(dep_star_id: str, tgt_star_id: str, engine_name: str = DEFAULT_ENGINE) -> float:
    """Cruise speed: slower inside a system, capped by the drive between stars.

    PHYS-V2: the interstellar cap is per engine family and DERIVED from the
    staged Tsiolkovsky budget of the reference stack
    (docs/PROPULSION_REALISM.md §2) -- not a design wish.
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


def plan_travel(from_star: Star, to_star: Star, engine_name: str = DEFAULT_ENGINE) -> TravelPlan:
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


# B-4 (§10 п.3): the SP-100 block rating, resolved lazily (genome.py
# imports this module -- a module-level edge would be a cycle; the same
# lazy discipline reactor_supply_w uses).
def _reactor_block_kw_w() -> float:
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    return REACTOR_BLOCK_KW * 1000.0


# TZ-SIM-DEEPENING §21 p.3 (night 40, the owner's live complaint: a probe
# ascends, strands in orbit and "waits" forever): the continuous-stranding
# vigil before the probe is LOST (cause="stranded_in_orbit"). Class-B
# mission-operations bound, REGISTERED as such (not a physical derivation):
# attitude/thermal/station-keeping reserves at maintenance draw -- the
# SP-100 10-year full-load book (PHASE 3-R) bounds the reactor hardware,
# but the operations doctrine writes a dead-stick craft off after 5
# continuous stranded years (real safe-mode analogs are shorter by an
# order of magnitude; 5 years is the generous reading of the owner's
# directive "die after some time"). One number to change for the owner.
STRAND_GRACE_TICKS = int(5.0 * TICKS_PER_YEAR)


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
    # PHASE 3-D consistency: the field DEFAULT tracks the roster's top
    # EXISTING family (spawn_ship always overrides it from the genome; the
    # old pulse default was a leftover of the pre-realism era).
    engine_name: str = DEFAULT_ENGINE
    genome: Genome = None  # type: ignore[assignment]  # set by spawn_ship
    dry_kg: float = SHIP_DRY_KG
    fuel_cap_kg: float = FUEL_CAP_KG
    hold_cap_kg: float = HOLD_CAP_KG
    stages: int = 1
    # Э3 (TZ-MULTISTAGE-TECH §3.1): the per-stage stack truth, mirrored from
    # the genome at spawn. Empty tuple = the UNIFORM legacy ship (every
    # number below keeps the exact legacy code path); non-empty = stage j's
    # family, len == stages. The bus (LAST) stage performs the surface
    # burns; stage 0 (the primary/interstellar family) performs the cruise
    # burns -- the honest mission-stage split of the approved TZ.
    stage_families: tuple[str, ...] = ()
    # TZ-STAGE-OBJECTS slice 2 (program stage 3): the stage as an explicit
    # engineering OBJECT. Empty tuple = the UNIFORM legacy ship (the genome's
    # own EMPTY-TUPLES pattern): every legacy number keeps the byte-identical
    # path, the structural share stays the abstract `dry_kg / attached`.
    # Non-empty (designed genomes only): one StageStructure per stage with
    # its EXPLICIT structural mass (tank shell by fuel share + engine cluster
    # by the catalog masses + the bus remainder on the LAST stage); the sum
    # of the attached structures' masses IS the craft's dry_kg (invariant
    # pinned per operation). Hours are NOT duplicated (module_s stays the one
    # book); the state enum arrives with slice 5; getattr-safe reads keep
    # pre-slice pickles on the legacy path (the 3-R migration pattern).
    stage_structs: tuple[StageStructure, ...] = ()
    # Э4 (TZ-MULTISTAGE-TECH §3.3): the RUNTIME stack length -- how many
    # stages are still attached to the hull. 0 = "all attached" (the lazy
    # legacy default: every pre-Э4 pickle and every fresh spawn reads
    # `attached_stages` == ship.stages). jettison_stage/recycle_stage are
    # PILOT decisions that shrink it; the bus (the last stage) never sheds.
    stages_attached: int = 0
    # PHYS stage 10: drive modules mounted (cluster). Thrust is additive:
    # the honest liftoff becomes a function of the genome, not a constant.
    engines: int = 1
    hops: int = 0
    # PHASE 4 (navigation.py, owner-gated NAV_UNCERTAINTY=False): the drawn
    # relative error of the last major burn and its executed dv. Zero unless
    # the owner opens the gate; the correction burn is charged at arrival
    # (fleet._arrive) and the fields reset there.
    nav_eps: float = 0.0
    nav_dv_ms: float = 0.0
    nav_burn_no: int = 0
    # PHASE 4 completion (universe/assists.py, owner-gated GRAV_ASSISTS): a
    # transit booked on a gravity-assist route carries the scheduled flyby
    # tick (0 = no flyby), the assist body and the pump gain for the
    # SHIP_FLYBY telemetry event. flyby_done guards the one-shot resolution;
    # all fields reset at arrival (fleet._arrive).
    flyby_tick: int = 0
    flyby_assist_id: str = ""
    flyby_pump_dv_ms: float = 0.0
    flyby_done: bool = False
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
    # PHASE 3-R (TZ-SIM-DEEPENING §13): the reactor blocks' OPERATING-hours
    # ledger (SP-100 class hardware). One entry per booked block
    # (genome.reactor_blocks); every ELECTRIC burn banks the burn's real
    # seconds (the same t the engines bank), every SUCCESSFUL chain action
    # banks the elapsed the chain budget paced with -- the reactor's share of
    # the same energy bookkeeping. A block past REACTOR_FAIL_FRACTION x
    # REACTOR_RATED_S is DEAD hardware: it delivers 0 W (the craft loses its
    # power honestly: the chain paces slower, theta deepens). Fresh ship:
    # zeros; pre-3-R pickles read zeros too (until the slice the lifetime was
    # not modeled -- no invented age). Refit does NOT reset it (the bus_wear
    # pattern: the power hardware ages irreparably; a fresh block = a fresh
    # build).
    reactor_s: list[float] = field(default_factory=list)
    # Block indices whose REACTOR_BLOCK_FAILED event was emitted already
    # (event bookkeeping; the live truth is reactor_s vs the fail threshold).
    reactor_announced: set[int] = field(default_factory=set)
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
    # TZ-SIM-DEEPENING §21 (night 40): the tick this craft's orbit episode
    # became STRANDED (None = not stranded). Set by the fleet mortality scan
    # when the honest predicate sees no executable program left (no
    # affordable hop, no landing ticket, no refine, no skim); any state
    # change or recovery resets it honestly. At STRAND_GRACE_TICKS of
    # continuous stranding the probe is LOST -- the dead mission gets its
    # terminal state instead of an eternal "I will wait". 3-R lazy: a
    # pre-slice pickle reads None (no episode existed), no migration.
    stranded_tick: int | None = None
    # N43 (V-20 "CRYO DRIFT", TZ-PHYSICAL-ENGINEERING-REALISM §14): the
    # cryogenic boil-off book. `cryo_tick` is the last DECIDE-grid stamp the
    # drift scan ran (-1 = never: a fresh ship and every pre-slice pickle
    # resume WITHOUT retroactive losses -- "no invented age", the 3-R
    # pattern). `boiled_kg` is the vented-propellant counter (the
    # `leaked_kg` prototype: the mass book closes visibly). `zbo_draw_w_s`
    # is the zero-boil-off coolers' draw inside the CURRENT chain accrual
    # window (the V-8b window idiom: chain_budget_kg subtracts it on par
    # with burn_draw_w_s; every chain stamp resets it). `cryo_announced`
    # guards the ONE CRYO_DRIFT event per ship. Uniform ships (storable
    # tanks) never walk past the early exit: the fields keep their defaults
    # and every legacy path stays byte-identical under any gate state.
    cryo_tick: int = -1
    boiled_kg: float = 0.0
    zbo_draw_w_s: float = 0.0
    cryo_announced: bool = False
    # Last tick the onboard ISRU harvested accumulated output (refine).
    refine_tick: int = -1
    # Э9 (PHASE 3-S): the orbital radius (a, AU) of the craft's CURRENT
    # station -- the flux context of a SAIL stage's thrust (inverse square;
    # every non-sail family ignores it, factor 1.0). Set at spawn and kept
    # up to date at every arrival; pre-Э9 pickles default to 1 AU.
    planet_a_au: float = 1.0
    # PHYS stage 8 (§14): photovoltaic ageing. panel_dose is "1-AU years"
    # of accumulated flux; health saturates toward the EOL output.
    panel_dose: float = 0.0
    panel_health: float = 1.0
    # PHASE 7 slice (engineering/quality.py): the replicator plant's wear
    # ledger in [0, 1]. Accrues with every smelted tonne and every printed
    # child; a child INHERITS a fraction of the parent's wear (a worn plant
    # builds a worn plant). The ledger accrues ungated; every BEHAVIORAL
    # consumer (build waste, QC verdict, overhaul) reads it only under the
    # owner gate PLANT_QC (VON_PLANT_QC=1).
    plant_wear: float = 0.0
    # PHASE 7 deeper (engineering/production.py, owner gate VON_PROD_CHAIN):
    # the staged ISRU chain's cargo partitions -- which portion of the ONE
    # hold ledger is ore / refined feedstock / separated materials /
    # fabricated spares. Empty dict = legacy all-ore hold (the gate-closed
    # and historical paths never create it; burns still price hold_kg).
    chain_stocks: dict[str, Any] = field(default_factory=dict)
    # Lot quality (REFINED_PURITY) of the LAST fabricated unit of
    # each spare kind -- the quality the bench verdict of a spare-first refit
    # honestly inherits (quality.py failure_rate_factor).
    chain_spare_q: dict[str, float] = field(default_factory=dict)
    # Last sim-tick the industrial line did ANY chain work (the power-paced
    # budget accrues from it; see production.chain_budget_kg). -1 = idle.
    chain_tick: int = -1
    # Parallel industrial lines (rigs are fabricated goods: reproducing the
    # production capacity is itself a production act). Starts with the one
    # onboard replicator line.
    chain_rigs: int = 1
    # V-8b (TZ-SIM-DEEPENING §18): the electrical energy (W*s = J) the
    # craft's burns BOOKED from the shared bus inside the CURRENT chain
    # accrual window (since the last chain stamp). Read by
    # production.chain_budget_kg (the chain cannot spend joules the bus
    # already promised to a burn) and reset by every successful chain
    # stamp. getattr-guard: a pre-slice pickle resumes without the
    # attribute (zeros -- the honest resume, the 3-R pattern).
    burn_draw_w_s: float = 0.0
    # TZ-SIM-DEEPENING §19 (PHASE 10-3 item 4): the rover line's
    # MULTI-PERIOD build progress (kg of bay-throughput accrued toward
    # DRONE_TOTAL_DRY_KG). A 6-t machine does not fit one decision's
    # power-time budget (~4.3 t/period at the reference fleet) -- the bay
    # machines it across shifts, the mass book executes ATOMICALLY at
    # completion (the 2026-12-08 discipline). getattr-guard: a pre-slice
    # pickle resumes without the attribute (zeros -- nothing was accrued
    # before the slice existed, the honest resume).
    rover_build_progress_kg: float = 0.0
    # PHASE 8 (vnp_sim/ai, owner gate VON_AI_RUNTIME): the agent's thought
    # ring (64 records), long-term memory and effectiveness counters.
    # Written ONLY by the AI runtime under the gate; the kernel never reads
    # them -- with the gate closed these stay empty (golden byte-identical).
    thoughts: list[dict[str, Any]] = field(default_factory=list)
    ai_memory: dict[str, Any] = field(default_factory=dict)
    ai_counters: dict[str, Any] = field(default_factory=dict)
    # N24 (TZ-COMMS): the inbound radio-frame queue -- messages the sim has
    # DELIVERED (light delay elapsed) but the pilot has not yet READ. Drained
    # into the observation at the next decision cycle (the last_result
    # one-shot pattern); the kernel never writes thoughts here, and the
    # rule pilots simply do not read the radio (their honest silence).
    # Pre-N24 pickles resume without the attribute -- every reader is
    # getattr-guarded (the 3-R pattern).
    inbox: list[dict[str, Any]] = field(default_factory=list)
    # B-1 (canon §21.2): the cumulative additive O2-VENT book -- every kg
    # of electrolysis-byproduct oxygen that ever left this craft's books
    # without a consumer (the LOX slot overflow at the placement seams;
    # the vent-side line flash has its own loss entry). Published only
    # when > 0 (the additive-key rule -- never a silent default); the
    # legacy/storable paths never move it. Pre-B-1 pickles resume
    # without the attribute (0.0 -- the 3-R getattr pattern).
    o2_vented_kg: float = 0.0
    # B-1 (canon §21.3, 2026-12-49): the HOLD's parcel water books -- the
    # (booked mass, water kg) of the ORE partition's PARCELLED share (the
    # mined ore carries its own per-cell water share; the unbooked ore
    # keeps the body's registered share -- the documented fallback). All
    # readers getattr-guarded; empty books = the pre-B-1 legacy
    # (byte-identical). Drained by production.drain_ore_book at the ONE
    # typed-draw choke point (rebalance_after_take / refine_ore).
    hold_ore_book_kg: float = 0.0
    hold_ore_water_kg: float = 0.0
    # GEO-6 (night 64, gated VON_TYPED_MINING): the HOLD's typed books --
    # the TYPED parcels' own mass basis (the composition rides THIS,
    # never the water book: dry deposits carry metal too) with the
    # booked realized {VON material: kg}, the STRUCTURAL share of the
    # booked water, and the FEEDSTOCK's own basis pair (the refine moves
    # the ore books into it, mass-weighted, gangue-first on the yield
    # loss). All readers getattr-guarded; empty/0 = the pre-GEO-6
    # legacy (byte-identical).
    hold_ore_typed_kg: float = 0.0
    hold_ore_contained_kg: dict[str, float] = field(default_factory=dict)
    hold_ore_water_struct_kg: float = 0.0
    feed_typed_kg: float = 0.0
    feed_contained_kg: dict[str, float] = field(default_factory=dict)
    # MFG-1 (night 75, TZ-MANUFACTURING-SYSTEM section 5.3): the DEPOSIT
    # provenance books -- the hold's ORE partition carries its per-DEPOSIT
    # mass ({deposit id: kg}, the GEO-12 parcel-provenance chain extended
    # past the depot -> hold move) and the FEEDSTOCK carries its own (the
    # refine moves the drawn share in, the smelt consumes it into the
    # MATERIAL BATCH -- engineering/matbatch.py). All readers
    # getattr-guarded; empty books = the pre-MFG-1 legacy (byte-identical
    # -- the books only move under the typed composition world).
    hold_ore_dep_kg: dict[str, float] = field(default_factory=dict)
    feed_dep_kg: dict[str, float] = field(default_factory=dict)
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
        # PHASE 3-R: every booked reactor block starts pristine (zeros).
        # getattr-guard: a pre-3-R pickle resumes without the attribute and
        # the ledger normalizes lazily in the propulsion helpers.
        blocks = int(getattr(self.genome, "reactor_blocks", 0) or 0)
        ledger = getattr(self, "reactor_s", None)
        if not isinstance(ledger, list) or len(ledger) != max(0, blocks):
            self.reactor_s = [0.0] * max(0, blocks)
        # V-8b: the draw ledger is a non-negative scalar (a corrupt/negative
        # resume normalizes to the honest zero).
        draw = getattr(self, "burn_draw_w_s", 0.0)
        if not isinstance(draw, (int, float)) or draw < 0.0:
            self.burn_draw_w_s = 0.0
        # N43 (V-20): the coolers' window ledger is the same non-negative
        # scalar (the same resume guard).
        zbo = getattr(self, "zbo_draw_w_s", 0.0)
        if not isinstance(zbo, (int, float)) or zbo < 0.0:
            self.zbo_draw_w_s = 0.0
        # §19: the build progress is a non-negative scalar (same pattern).
        prog = getattr(self, "rover_build_progress_kg", 0.0)
        if not isinstance(prog, (int, float)) or prog < 0.0:
            self.rover_build_progress_kg = 0.0

    @property
    def engine(self) -> EngineSpec:
        return ENGINES.get(self.engine_name, ENGINES[DEFAULT_ENGINE])

    # --- PHYS stage 12: per-module drive ledger (§15) ---------------------
    @property
    def engine_s(self) -> float:
        """Drive age: the most-worn module's thrust seconds (PHYS stage 12).

        The aggregate the ue-degradation telemetry and the §16 service
        decision read. Derived, never stale: banking grows the live modules,
        refit resets the replaced ones, and this follows.
        """
        if self._has_stage_books():
            hours = [
                s
                for j in range(
                    min(len(self.stage_structs), len(self.stage_families))
                )
                for s in self._stage_ledger(j)
            ]
            return max(hours) if hours else 0.0
        return max(self.module_s) if self.module_s else 0.0

    @engine_s.setter
    def engine_s(self, value: float) -> None:
        # Legacy/test shim: sets EVERY module (a real ledger edit goes
        # through bank_burn/replace). Designed stacks (slice 3): every
        # module of every attached stage's OWN book. With the seed's
        # 1-module cluster this is exactly the old single-counter semantics.
        v = max(0.0, float(value))
        if self._has_stage_books():
            for j in range(
                min(len(self.stage_structs), len(self.stage_families))
            ):
                book = self._stage_ledger(j)
                for i in range(len(book)):
                    book[i] = v
            return
        if len(self.module_s) != max(1, self.engines):
            self.module_s = [v] * max(1, self.engines)
        else:
            self.module_s = [v] * len(self.module_s)

    def _module_fail_s(self, family: str | None = None) -> float:
        if family is None:
            return ENGINE_FAIL_FRACTION * self.engine.rated_burn_s
        return ENGINE_FAIL_FRACTION * ENGINES.get(family, self.engine).rated_burn_s

    # --- TZ-STAGE-OBJECTS slice 3: the per-stage hours books -------------
    def _carried_n(self) -> int:
        """In-tuple CARRIED stages (the detached-but-kept prefix, §6.5 p.3).

        getattr-safe (3-R): a pre-slice pickle's structs read "attached",
        uniform ships have no structs -- both resolve to 0.
        """
        structs = getattr(self, "stage_structs", ())
        n = 0
        for st in structs[: self.attached_stages]:
            if getattr(st, "state", "attached") == "carried":
                n += 1
        return n

    def _firing_stages_n(self) -> int:
        """The rocket-equation stage count: ATTACHED stages only (§6.5 p.6).

        A carried stage is payload mass inside dry_kg, not a stage: the
        sequential shedding during a burn includes the firing stages only.
        Uniform ships: the legacy `stages` bit-identically.
        """
        if not self._has_stage_books():
            return self.stages
        return max(1, len(self.stage_families) - self._carried_n())

    def _has_stage_books(self) -> bool:
        """Whether the stage OBJECTS are the craft's hours book (designed).

        Designed stacks carry one hours book per stage object (TZ §6.2);
        uniform ships keep the flat `module_s` (byte-identical legacy).
        getattr-safe: a pre-slice pickle reads as "no books".
        """
        structs = getattr(self, "stage_structs", ())
        return bool(structs) and bool(self.stage_families)

    def _stage_ledger(self, j: int) -> list[float]:
        """THE hours book of attached stage j (designed stacks, slice 3).

        Lazy migration (the 3-R pattern, TZ §6.2 п.4): a pre-slice-3 pickle
        carries the hours in the FLAT `module_s` (blocks of `engines` per
        stage) and the structs WITHOUT per-stage ledgers (the class default
        reads empty). The first read seeds stage j's book from its flat
        block -- the hours move with NO invented age -- and maps the flat
        announced indexes onto local ones. After the transfer the flat list
        of a designed ship is dead legacy bytes, never read again (one
        book). Fresh slice-3 spawn writes the books directly, so the
        migration fires only on genuine pre-slice pickles.
        """
        st = self.stage_structs[j]
        # getattr-safe (the 3-R pattern): a pre-slice-3 pickle carries NO
        # module_s attribute at all -- a dataclass field with a default
        # FACTORY has no class attribute to fall back to, so the read must
        # not assume one (AttributeError, not the empty list).
        book = getattr(st, "module_s", None)
        if not isinstance(book, list) or len(book) != st.engines_n:
            n = max(1, int(st.engines_n))
            per = max(1, int(self.engines))
            flat = list(getattr(self, "module_s", ()) or ())
            lo = j * per
            block = [max(0.0, float(s)) for s in flat[lo:lo + per]]
            if len(block) < n:
                block += [0.0] * (n - len(block))
            st.module_s = block[:n]
            # Best-effort event-book migration: the flat announced indexes
            # of THIS stage's block map to local ones (a pre-slice shed
            # shifted the flat indexes without re-mapping the set -- the
            # legacy bookkeeping; announced is dedup only, the live truth
            # is the hours vs the threshold).
            ann = getattr(self, "modules_announced", None) or set()
            st.modules_announced = {
                f - lo for f in ann if lo <= f < lo + per and 0 <= f - lo < n
            }
        return st.module_s

    def _stage_alive_n(self, j: int) -> int:
        """Alive modules of stage j: hours under ITS OWN family's fail point."""
        thr = self._module_fail_s(self.stage_families[j])
        return sum(1 for s in self._stage_ledger(j) if s < thr)

    def _stage_bank(self, j: int, t: float) -> None:
        """Bank t thrust-seconds into stage j's ALIVE modules (its own book)."""
        thr = self._module_fail_s(self.stage_families[j])
        book = self._stage_ledger(j)
        for i, s in enumerate(book):
            if s < thr:
                book[i] = s + max(0.0, float(t))

    def alive_module_count(self) -> int:
        """Modules still under the hard-failure threshold (they fire).

        Designed stacks (slice 3): the sum over the attached stages' OWN
        books -- each module judged by ITS family's rating (the flat scan
        applied the stage-0 family threshold to every module, the
        wrong-threshold class the move closed). Uniform ships: the flat
        book (byte-identical).
        """
        if self._has_stage_books():
            return sum(
                self._stage_alive_n(j)
                for j in range(
                    min(len(self.stage_structs), len(self.stage_families))
                )
            )
        thr = self._module_fail_s()
        return sum(1 for s in self.module_s if s < thr)

    def bank_burn(
        self, t: float, stage: int | None = None, fire: tuple[int, ...] | None = None
    ) -> None:
        """Bank t seconds of thrust into every ALIVE module (§15).

        Modules fire together; the seconds are real thrust time, so the burn
        duration computed on the REDUCED alive cluster is banked into the
        survivors (a lamed cluster works its live modules harder). A module
        that crosses the fail threshold during this burn still banked it --
        it fired -- and is dead for the NEXT burn (class-C: no mid-burn
        thrust transients).

        Э3: `stage` attributes the burn to one stack stage (its modules
        bank the hours; the others did not fire). None = the whole cluster
        (the uniform legacy path).

        Slice 3 (TZ §6.2): a DESIGNED stack banks into the firing stages'
        OWN books -- each stage's modules alive by their OWN family rating
        (the flat book applied the stage-0 family threshold to every
        module, the wrong-threshold class the move closed). The firing set
        is exactly burn_set_stages(stage): None -> every attached stage,
        j -> stage j. Uniform ships: the flat book (byte-identical).

        B-2 `fire`: an EXPLICIT firing subset (the deficit-filtered set of
        a live-tank booking, book_cluster_burn) -- a stage whose tank
        could not cover its flow share did not fire, so it banks no hours.
        None (default) keeps the burn_set_stages(stage) semantics exactly;
        a designed ship never passes fire=() here (an empty booking is a
        refusal, not a burn).
        """
        if self._has_stage_books():
            if fire is not None:
                for j in fire:
                    self._stage_bank(j, t)
                return
            for j in self.burn_set_stages(stage):
                self._stage_bank(j, t)
            return
        if stage is None or not self.stage_families:
            thr = self._module_fail_s()
            for i, s in enumerate(self.module_s):
                if s < thr:
                    self.module_s[i] = s + max(0.0, float(t))
            return
        lo, hi = self._stage_range(stage)
        fam = self.stage_families[stage]
        thr = self._module_fail_s(fam)
        for i in range(lo, hi):
            if self.module_s[i] < thr:
                self.module_s[i] += max(0.0, float(t))

    @property
    def ue_ms(self) -> float:
        """Effective exhaust velocity of the ALIVE cluster (§6 degradation).

        Each module degrades by its OWN hours; the cluster's ue is their
        mean (identical modules, thrust-weighted = arithmetic mean). A bench
        defect or a refit survivor honestly shifts the mean. Grounded (all
        dead): the floor value -- nothing flies on it anyway.

        Э3: on a DESIGNED stack this is stage 0's effective ue (the cruise
        family -- the ue the interstellar tickets price); the surface
        tickets read `surface_ue_ms` (the bus stage's own ue).
        """
        if self.stage_families:
            return self.stage_ue_ms(0)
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

    def burn_time_s(
        self,
        dv_ms: float,
        fuel_burned_kg: float,
        thrust_n: float | None = None,
        stage: int | None = None,
        fire: tuple[int, ...] | None = None,
        ignition_mass_kg: float | None = None,
    ) -> float:
        """Impulsive-burn duration at ignition mass; ALSO banks engine hours.

        t = dv * m0 / F with m0 = dry + hold + propellant (class-C constant
        start mass). The ALIVE modules accumulate the returned seconds (the
        dead ones stopped firing -- stage 12), and the bus banks its
        heat-cycling fatigue (PHYS stage 7, spec §10.3).

        Э3: on a DESIGNED stack the caller passes the ACTIVE stage's thrust
        and stage index (cruise burns -> stage 0, surface burns -> the bus);
        `None` keeps the legacy whole-cluster semantics (uniform ships are
        bit-identical: the defaults resolve to the same numbers).

        N51 (V-19, canon 23.1 -- the ONE-BOOK calendar): an EXPLICIT
        `ignition_mass_kg` prices the duration on the REAL stack the
        ticket priced (dry + hold + the whole tank at ignition) -- the
        riding content is dead mass the burn must push, so the honest
        seconds are longer than the pool-loaded legacy form. The booking
        paths pass it; the None default keeps the legacy expression for
        the pure unit callsites.
        """
        # PHASE 3-R (TZ-SIM-DEEPENING §13): the burn's electric demand is the
        # AT-IGNITION draw (the modules that actually fired) -- read it BEFORE
        # bank_burn retires any module that crosses its fail threshold during
        # this very burn. Non-electric families (demand = 0) and blockless
        # craft bank nothing: bit-identical paths.
        # B-2: an EXPLICIT firing subset prices the demand over the subset
        # only (a deficit-dropped stage neither banks hours nor loads the
        # bus); fire=None keeps the legacy demand exactly.
        reactor_load_w = (
            self.set_demand_w(fire)
            if fire is not None and self._has_stage_books()
            else self.electric_burn_demand_w(stage)
        )
        t = burn_time_s(
            dv_ms,
            self.thrust_n if thrust_n is None else thrust_n,
            (self.dry_kg + self.hold_kg + fuel_burned_kg)
            if ignition_mass_kg is None
            else ignition_mass_kg,
        )
        self.bank_burn(t, stage, fire)
        # The mounted reactor blocks bank the SAME real seconds the engines
        # bank (the 3-T throttle already stretched t to t_nominal/theta
        # through the reduced thrust).
        if reactor_load_w > 0.0:
            self.bank_reactor_s(t)
            # B-10 (TZ-CORE-1-VARIANT-B §14 п.2, night 39): the FIRING
            # stages' OWN local blocks bank the same electric-burn seconds
            # (in the FIXED ascending-j order; chains never touch them --
            # the ship bus feeds chains, a local section feeds only its
            # own burns). A designed burn without local blocks and every
            # uniform ship bank exactly nothing (the early return below).
            self._bank_stage_reactor_s(t, fire, stage)
        self.bus_wear += BUS_WEAR_PER_DV_KMS * (dv_ms / 1000.0)
        return t

    def _bank_stage_reactor_s(
        self,
        seconds: float,
        fire: tuple[int, ...] | None,
        stage: int | None,
    ) -> None:
        """B-10 (TZ-CORE-1-VARIANT-B §14 п.2, cycle 10, night 39): the
        FIRING stages' own LOCAL reactor blocks bank the electric burn's
        real seconds -- the same t the ship ledger and the engine modules
        bank, one clock, no second time base.

        The firing set: the explicit `fire` subset when given (a cluster
        burn's dropped stages neither fire nor bank), else the single
        `stage` the caller booked (a cruise/surface burn's own ignition
        configuration), else the whole attached range (the whole-cluster
        semantics of stage_local_supply_w(stage=None)) -- always walked in
        the FIXED ascending order (the determinism rule). Only stages whose
        booked family is ELECTRIC bank: a chemical/NTR stage draws no
        power, its local section never feeds the burn, so its blocks stay
        idle (the explicit-manifold doctrine, B-4 п.2).

        Uniform ships (no stage_families) and stages without local blocks
        bank EXACTLY nothing -- the early returns keep every legacy path
        bit-identical. Chains never reach this helper (the ship bus feeds
        chains; a local section feeds only its own burns).
        """
        if not self.stage_families:
            return
        structs = getattr(self, "stage_structs", ())
        if not structs:
            return
        if fire is not None:
            indexes = sorted({int(j) for j in fire})
        elif stage is not None:
            indexes = (int(stage),)
        else:
            indexes = range(self.attached_stages)
        for j in indexes:
            if j < 0 or j >= len(structs):
                continue
            st = structs[j]
            if st.stage_energy().reactor_blocks <= 0:
                continue
            if not self.stage_family_electric(j):
                continue
            st.stage_reactor_bank(seconds)

    def book_burn_draw(self, theta: float, demand_w: float, t_s: float) -> None:
        """V-8b (TZ-SIM-DEEPENING §18): book the electrical energy this burn
        drew from the shared bus into the CURRENT chain accrual window.

        E = theta * demand_w * t_s (Joules = W*s): the electric modules
        fired at the fraction theta of their rated demand D for the honest
        duration t (the 1/theta stretch through the reduced booked thrust).
        Called at the EXECUTION points only -- after the fuel was priced and
        paid and the hours banked -- with the AT-IGNITION demand (read
        before bank_burn retires a module, the 3-R discipline): a refused
        burn never reaches a booking line. Non-electric burns (D = 0) book
        exactly 0.0 -- the witness path bit-identical. The ledger feeds
        production.chain_budget_kg (the chain cannot spend joules the bus
        already promised to a burn) and every successful chain stamp resets
        it -- ONE energy bookkeeping, no second clock. Pure arithmetic:
        no RNG draws, no events; the numbers match the events'
        burn_power_kw = theta * demand by construction.
        """
        if demand_w > 0.0 and theta > 0.0 and t_s > 0.0:
            self.burn_draw_w_s = float(getattr(self, "burn_draw_w_s", 0.0)) + (
                float(theta) * float(demand_w) * float(t_s)
            )

    def bank_reactor_s(self, seconds: float) -> list[int]:
        """PHASE 3-R: bank operating seconds into every ALIVE reactor block.

        Returns the block indices that crossed the hard-failure threshold
        during THIS bank (the caller emits REACTOR_BLOCK_FAILED once per
        block). Bookkeeping only: no RNG draws, no events here.
        """
        return reactor_bank_seconds(self, seconds)

    @property
    def reactor_hours(self) -> float:
        """Operating hours of the MOST-WORN reactor block (0.0 = no blocks)."""
        ledger = getattr(self, "reactor_s", None)
        return (max(ledger) / 3600.0) if ledger else 0.0

    @property
    def reactor_alive(self) -> int:
        """Reactor blocks still delivering power (below the hard-fail point)."""
        return reactor_alive_blocks(self)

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

    def thrust_flux_factor(self) -> float:
        """Solar-flux thrust factor of the craft's CURRENT station (Э9).

        A SAIL stage's thrust is the real photon pressure: it falls with the
        inverse square of the distance (the same ledger every solar consumer
        uses) and vanishes without a star. Every OTHER family returns exactly
        1.0 -- their paths stay bit-identical. (In TRANSIT the craft keeps
        the departure station's factor: the class-C impulsive model books the
        whole burn at the departure apsis.)
        """
        fams = self.stage_families or (self.engine_name,)
        if SAIL_FAMILY not in fams:
            return 1.0
        a = max(1e-6, float(self.planet_a_au))
        return 1.0 / max(0.05, a * a)

    @property
    def thrust_n(self) -> float:
        """Cluster thrust: the family thrust times the ALIVE modules (stage 12).

        Э3: on a DESIGNED stack this is the BUS stage's cluster thrust (the
        stage that performs the surface burns -- what every TWR gate on this
        ship prices). The cruise-stage thrust for the interstellar tickets
        is `cruise_thrust_n`. Э9: a sail stage is flux-scaled here.
        """
        if self.stage_families:
            return self.stage_thrust_n(self.bus_stage_index)
        thr = self.engine.thrust_n * self.alive_module_count()
        return thr * self.thrust_flux_factor()

    @property
    def cruise_thrust_n(self) -> float:
        """Thrust of stage 0 (the primary/interstellar family), Э3."""
        if self.stage_families:
            return self.stage_thrust_n(0)
        thr = self.engine.thrust_n * self.alive_module_count()
        return thr * self.thrust_flux_factor()

    @property
    def surface_ue_ms(self) -> float:
        """Effective ue of the BUS stage -- what the surface tickets price (Э3)."""
        if self.stage_families:
            return self.stage_ue_ms(self.bus_stage_index)
        return self.ue_ms

    @property
    def bus_stage_index(self) -> int:
        return max(0, len(self.stage_families) - 1)

    @property
    def attached_stages(self) -> int:
        """How many stages are still on the stack (Э4; legacy default: all)."""
        if self.stages_attached <= 0:
            return max(1, int(self.stages))
        return min(max(1, int(self.stages)), int(self.stages_attached))

    def stage_struct_view(self) -> tuple[dict[str, Any], ...]:
        """Read-only per-stage structure view (TZ-STAGE-OBJECTS slice 2).

        Empty for a uniform ship (no explicit structures exist). The gateway
        / AI-protocol wiring is slice 8; until then this is the pinned
        observation surface for tests and manual inspection. getattr-safe:
        a pre-slice pickle reads as "no structures" (the honest legacy).

        Slice 3 adds the stage's own resource snapshot ADDITIVELY
        (modules_alive / hours_max_s) -- the per-stage hours books the
        objects carry since slice 3 (TZ §6.2 п.8).

        Slice 7 (§6.6 п.5) adds the stage's per-alloy COMPOSITION
        additively (the recyclable alloys vs the mixed share; the pilot
        sees what a demounted stage is WORTH before deciding between
        jettison, carry and recycle). genome-None ships degrade to the
        all-mixed view (the honest pre-slice composition: unknown).
        """
        from vnp_sim.universe.stages import stage_composition

        return tuple(
            {
                "family": s.family,
                "dry_kg": round(s.dry_kg, 1),
                "tank_shell_kg": round(s.tank_shell_kg, 1),
                "propellant_cap_kg": round(s.propellant_cap_kg, 1),
                # B-2 (N32, additive): the stage's LIVE stock -- its own
                # tank's contents (designed stacks only; uniform ships have
                # no structures to publish, byte-identical).
                "propellant_kg": round(self.stage_fuel_kg(j), 1),
                "engines_n": s.engines_n,
                # Slice 3 (additive): the stage's own resource snapshot.
                "modules_alive": self._stage_alive_n(j),
                "hours_max_s": round(max(self._stage_ledger(j), default=0.0), 1),
                # Slices 5+6 (§6.5 п.8, additive): the carried state and the
                # separation mechanism's attributed mass.
                "state": getattr(s, "state", "attached"),
                "mechanism_kg": round(s.mechanism_kg, 1),
                # Slice 7 (§6.6 п.5, additive): the per-alloy composition.
                "composition": {
                    m: round(kg, 1)
                    for m, kg in stage_composition(
                        s, getattr(self, "genome", None)
                    ).items()
                },
            }
            for j, s in enumerate(getattr(self, "stage_structs", ()))
        )

    def burn_families(self, stage: int | None) -> tuple[str, ...]:
        """Families whose engines actually fire this burn (Э6 service credit).

        stage=None (the legacy whole-cluster path): on a uniform ship the one
        family; on a DESIGNED stack every ATTACHED stage fired (bank_burn
        banks the whole alive cluster) -- each gets the credit. An explicit
        stage index credits that stage's family only. Unique, in stage order.
        """
        if not self.stage_families:
            return (self.engine_name,)
        if stage is None:
            # Slices 5+6: the E6 credit follows the FIRING set (carried
            # stages did not burn -- no service credit; §6.5 p.4).
            fams = tuple(
                self.stage_families[j] for j in self.burn_set_stages(None)
            )
        else:
            j = max(0, min(int(stage), len(self.stage_families) - 1))
            fams = (self.stage_families[j],)
        return tuple(dict.fromkeys(fams))

    def _stage_range(self, stage: int) -> tuple[int, int]:
        """module_s slice owned by `stage` (designed stacks: contiguous blocks)."""
        n_st = max(1, len(self.stage_families))
        per = max(1, len(self.module_s) // n_st)
        lo = min(stage, n_st - 1) * per
        return lo, min(lo + per, len(self.module_s))

    def stage_thrust_n(self, stage: int) -> float:
        """Cluster thrust of one stack stage: its family thrust x its ALIVE modules.

        Э9: a SAIL stage's thrust carries the local-flux factor (1/r^2 of the
        craft's station); every other family is unscaled (bit-identical).
        """
        if not self.stage_families:
            thr = self.engine.thrust_n * self.alive_module_count()
            return thr * self.thrust_flux_factor()
        fam = self.stage_families[stage]
        if self._has_stage_books():
            alive = self._stage_alive_n(stage)
        else:
            lo, hi = self._stage_range(stage)
            thr = self._module_fail_s(fam)
            alive = sum(1 for s in self.module_s[lo:hi] if s < thr)
        base = ENGINES.get(fam, self.engine).thrust_n * alive
        return base * (self.thrust_flux_factor() if fam == SAIL_FAMILY else 1.0)

    def stage_alive_modules(self, stage: int) -> int:
        """Modules of one stack stage that still fire (Э8's power demand).

        Uniform ships: the whole mounted cluster (the legacy semantics).
        """
        if not self.stage_families:
            return self.alive_module_count()
        j = max(0, min(int(stage), len(self.stage_families) - 1))
        if self._has_stage_books():
            return self._stage_alive_n(j)
        lo, hi = self._stage_range(j)
        thr = self._module_fail_s(self.stage_families[j])
        return sum(1 for s in self.module_s[lo:hi] if s < thr)

    def electric_burn_demand_w(self, stage: int | None) -> float:
        """Bus power the burn's ELECTRIC modules demand (Э8, PHASE 3-P).

        `power_kw x modules` of every electric family that fires this burn
        (the catalog's PPU budget, e.g. NEXT-C 96.6 kW/module). Families
        with power_kw = 0 (chemical / NTR / pulse / fusion) demand nothing:
        their paths stay bit-identical. stage=None = the whole-cluster burn
        (every attached stage fires, the same semantics burn_families uses).
        """
        if not self.stage_families:
            spec = self.engine
            if spec.power_kw <= 0.0:
                return 0.0
            return spec.power_kw * 1000.0 * self.alive_module_count()
        if stage is None:
            indexes = range(self.attached_stages)
        else:
            indexes = (max(0, min(int(stage), len(self.stage_families) - 1)),)
        demand = 0.0
        for j in indexes:
            spec = ENGINES.get(self.stage_families[j], self.engine)
            if spec.power_kw > 0.0:
                demand += spec.power_kw * 1000.0 * self.stage_alive_modules(j)
        return demand

    def burn_throttle_factor(self, stage: int | None, supply_w: float) -> float:
        """Fraction of the burn's rated electric power the bus can draw (3-T).

        PHASE 3-T (TZ-SIM-DEEPENING §12): theta = min(1, supply / demand) of
        the burn's ELECTRIC demand (Э8). The Э8 pass branch is pinned
        bit-identical: `supply + 1e-9 >= demand` -> exactly 1.0 (the burns
        that flew before book the same numbers). demand = 0 (non-electric
        families) -> 1.0 without even reading the supply. supply <= 0 with a
        live demand -> 0.0: the burn cannot start on zero watts (the kept
        Э8 refusal branch). 0 < theta < 1 -- the honest throttle: the
        electric modules fire at the fraction of rated power the craft's
        power system actually supplies; the booked electric thrust scales by
        theta, the duration banks 1/theta engine hours, the telemetry
        publishes the drawn kW and the additive `throttle` field.
        """
        demand_w = self.electric_burn_demand_w(stage)
        if demand_w <= 0.0:
            return 1.0
        if supply_w + 1e-9 >= demand_w:
            return 1.0
        if supply_w <= 0.0:
            return 0.0
        return supply_w / demand_w

    def stage_local_supply_w(self, stage: int | None, flux_w_m2: float) -> float:
        """B-4 (TZ-CORE-1-VARIANT-B §10 п.3, cycle 7 2026-12-37/38): the
        LOCAL power the FIRING stages' own hardware delivers, to THEM.

        The R2 architecture keeps the 10-4 components on the hull -- the
        bus stage IS the ship's bus, and `chain_power_w` (farm + PMAD +
        the fission ledger) feeds every attached stage exactly as before.
        This supplement reads the FIRING stages' `StageEnergy` records:
        a stage's own panel wing (exact area x eta x the local flux x
        the stage's OWN degradation book -- B-9 closed the §10.1 p.3
        remainder: a wing that carries its own book ages by it, a None
        book follows the ONE ship-level panel_health, byte-identical for
        every pre-B-9 stack and every uniform ship) plus its own fission
        blocks at their constant rating (fresh blocks read factor 1.0;
        per-stage ledgers of operating HOURS are the registered next-cycle
        remainder -- the stage books whole units exactly as the ship
        does), capped by the record's OWN local PMAD section (bus_kw
        clamps only the local feed, never the ship bus). stage=None sums
        over the whole FIRING set (the whole-cluster burns) -- a stage's
        locals feed only its own share.

        Zero records (every uniform ship, every pre-B-4 pickle) add
        EXACTLY 0.0 W: the float sum x + 0.0 = x keeps every legacy
        theta bit-identical (the empty-tuples pattern; the anchors are
        uniform fleets).
        """
        structs = getattr(self, "stage_structs", ())
        if not structs or not self.stage_families:
            return 0.0
        if stage is None:
            indexes = tuple(range(self.attached_stages))
        else:
            j = max(0, min(int(stage), len(structs) - 1))
            indexes = (j,)
        total = 0.0
        from vnp_sim.engineering.production import ARRAY_ETA

        for j in indexes:
            rec = structs[j].stage_energy()
            if not rec.has_source:
                continue
            w = (
                float(rec.panels_m2) * ARRAY_ETA * max(0.0, flux_w_m2)
                * structs[j].stage_panel_health(
                    float(getattr(self, "panel_health", 1.0))
                )
                # B-10 (§14 п.3, night 39): the fission term counts the
                # stage's LIVE local blocks (a dead block delivers 0 W --
                # the ship-ledger chain_power_w discipline). No book
                # (None) = every booked block fresh/alive -- the exact
                # pre-B-10 factor-1.0 arithmetic, bit-identical.
                + structs[j].stage_reactor_alive() * _reactor_block_kw_w()
            )
            if rec.bus_kw > 0.0:
                w = min(w, rec.bus_kw * 1000.0)
            total += w
        return total

    def stage_family_electric(self, stage: int) -> bool:
        """Whether the BOOKED thrust family of a burn is electric (3-T).

        The gate scales the thrust the booking already uses -- nothing else:
        surface tickets and burn-duration banking book the BUS stage's family
        on designed stacks (the one engine family on uniform craft), the
        nav-correction and the interstellar accel book stage 0 / the primary
        (= engine_name). Non-electric families (chemical / NTR / pulse /
        fusion / sail) never scale -- their paths stay bit-identical.
        """
        if not self.stage_families:
            return self.engine.power_kw > 0.0
        j = max(0, min(int(stage), len(self.stage_families) - 1))
        spec = ENGINES.get(self.stage_families[j], self.engine)
        return spec.power_kw > 0.0

    # --- CORE-1 variant A: the burn SET booking (TZ-SIM-DEEPENING §16) ----

    def burn_set_stages(self, stage: int | None) -> tuple[int, ...]:
        """The burn's firing stage indexes (CORE-1 variant A, §16 п.1).

        stage=None (the whole-cluster burn -- hop departures / assists):
        every ATTACHED stage fires; a uniform craft resolves to () and the
        callers' legacy cluster paths handle it (the methods below branch on
        `not self.stage_families` -- the firing semantics of burn_families
        and bank_burn(None) are UNCHANGED). stage=j (a ticket burn): only
        stage j. The variant-A change is the BOOKING arithmetic over this
        set, not the set of firing engines.
        """
        if not self.stage_families:
            return ()
        if stage is None:
            # Slices 5+6 (§6.5 p.4): only ATTACHED stages fire. A carried
            # stage rides as passive mass -- never banks hours, never joins
            # the demand, never earns the E6 credit (the night-18
            # wrong-books class). Pre-slice pickles read "attached" (3-R),
            # legacy stacks resolve to the full range -- bit-identical.
            structs = getattr(self, "stage_structs", ())
            return tuple(
                j for j in range(self.attached_stages)
                if j >= len(structs)
                or getattr(structs[j], "state", "attached") == "attached"
            )
        return (max(0, min(int(stage), len(self.stage_families) - 1)),)

    def stage_thrust_eff_n(self, stage: int, theta: float) -> float:
        """Effective thrust of one burn-set stage: F_j * theta_j (§16 п.3-4).

        theta_j = theta for the ELECTRIC families (the proportional share of
        the shared supply -- CORE-1 §3: every electric stage of the set gets
        the SAME fraction of its rated power), 1.0 otherwise (chemical /
        NTR / pulse / fusion / sail never throttle -- the
        stage_family_electric predicate). A sail stage's 1/r^2 factor is
        already inside stage_thrust_n.
        """
        thr = self.stage_thrust_n(stage)
        return thr * (theta if self.stage_family_electric(stage) else 1.0)

    def burn_eff_thrust_n(self, stage: int | None, theta: float) -> float:
        """The booked effective thrust of the whole burn set (§16 п.4).

        F_eff = sum_j F_j * theta_j over the burn set. Uniform craft: the
        legacy cluster booking `thrust_n * theta` when the family is
        electric (bit-identical: theta >= 1 and non-electric branches
        multiply by exactly 1.0 -- IEEE-exact, the same number). Designed
        whole-cluster burns: the honest SET SUM -- every attached stage's
        family scales by its own theta_j, so a power-starved electric stage
        no longer books full rated thrust next to a full-throttle chemical
        stage (the V-2 removal: the sign of the old error depended on the
        stack composition).

        Mixed single-stage set (stage=j): degenerates to that stage's
        F_j * theta_j -- the 3-T booking of the surface tickets.
        """
        if not self.stage_families:
            return self.thrust_n * (theta if self.stage_family_electric(0) else 1.0)
        return sum(
            self.stage_thrust_eff_n(j, theta) for j in self.burn_set_stages(stage)
        )

    def burn_ue_eff_ms(self, stage: int | None, theta: float) -> float:
        """Flow-mixture effective ue of the burn set (§16 п.5, п.7).

        ue_eff = F_eff / sum_j(F_j * theta_j / ue_j): the thrust-weighted
        harmonic mean over the ACTUAL propellant flows (a throttled electric
        stage passes less flow per newton than a full-throttle chemical one,
        so the mixture's effective exhaust velocity shifts with the throttle
        pattern -- the CORE-1 §1 flow mixture). Uniform craft: degenerates to
        `ue_ms` bit-identically (one family: the harmonic mean of identical
        numbers is the number). Designed stacks: the honest mixture replaces
        the stage-0-only ue pricing of the hop tickets -- "the ue of ONE
        family draws the propellant TWO families burn" was the CORE-1 §2.4
        contradiction; closed PARTIALLY here (the fuel stays one pool --
        fully with the per-stage tanks, stage 3). An all-electric set is
        theta-INVARIANT (theta cancels in both numerator and denominator).
        """
        if not self.stage_families:
            return self.ue_ms
        f_eff = 0.0
        flow_total = 0.0
        for j in self.burn_set_stages(stage):
            f_j = self.stage_thrust_eff_n(j, theta)
            f_eff += f_j
            flow_total += f_j / self.stage_ue_ms(j)
        if flow_total <= 0.0 or f_eff <= 0.0:
            return self.ue_ms
        return f_eff / flow_total

    # --- CORE-1 variant B / B-2: the LIVE per-stage propellant stocks ----
    # (TZ-CORE-1-VARIANT-B §1.1/§2, cycle 3 2026-12-31). The stage OWNS its
    # tank: every burn debits the FIRING stages' own stocks, every fill
    # fills the tanks in the documented order, transfers out drain the
    # auxiliaries first so the bus (the landing/ascent stage, Q1) keeps the
    # surface reserve. `fuel_kg` stays the stored ship-level field -- the
    # SUM of the attached (and carried) stocks, resynced by every primitive
    # -- so every legacy reader (telemetry, guards, hashes) keeps the same
    # number. UNIFORM ships (`stage_families == ()`, no structs) never
    # materialize tanks at all: the pool IS the one implicit bus tank and
    # every primitive below takes the exact legacy single-float branch --
    # byte-identical by construction (the discipline every prior slice
    # followed; the anchors' fleets are uniform).

    def _seed_stage_stocks_once(self) -> None:
        """B-2 lazy migration (the 3-R pattern): map the pre-slice pool
        onto the stage tanks on the FIRST tank read.

        A pre-B-2 pickle of a DESIGNED ship carries structs WITHOUT the
        `propellant_kg` instance attribute (the class default reads 0.0).
        The documented migration policy (the spec's own words): the pool
        reads as "the BUS tank carries it, the others are empty" -- no
        invented stock, the sum preserved bit-exactly. The bus may
        legitimately sit ABOVE its design cap in this one transitional
        read (an old save's pool was never per-tank clamped): an over-full
        tank drains by burns and never fills again until it is under the
        cap -- the honest transitional state, documented rather than
        silently destroyed propellant. Fresh B-2 spawns write the stocks
        directly (spawn_ship); uniform ships never enter here.

        B-3 (cycle 4): a TWO-SLOT (LOX/LH2, O/F 6.0) stage additionally
        REDISTRIBUTES its existing one-slot stock into the pair by the
        burn ratio on the first read -- the stage's own mass, split
        bit-exactly (ox = stock - stock/(1+O/F)), so the effective
        burnable stock the B-2 arithmetic read is preserved verbatim and
        "no invented stock" still holds. Single-slot stages never touch
        the second field.
        """
        structs = getattr(self, "stage_structs", ())
        if not structs or not self.stage_families:
            return
        if all(
            "propellant_kg" in st.__dict__
            and (not st.propellant_kind_2 or "propellant_2_kg" in st.__dict__)
            for st in structs
        ):
            return  # already migrated / natively written
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        bus = self.bus_stage_index
        for j, st in enumerate(structs):
            # 1) the B-2 pool seeding: a pre-B-2 struct carries no stock
            #    field -- the pool maps onto the BUS tank, the rest read 0.
            if "propellant_kg" not in st.__dict__:
                st.propellant_kg = float(self.fuel_kg) if j == bus else 0.0
            # 2) the B-3 pair redistribution: a stage that OWNS an
            #    oxidizer slot but carries no pair field splits its
            #    one-slot stock by the burn O/F (the sum bit-exact: the
            #    complement) -- a pre-B-2 BUS seeds the pool first, then
            #    splits it here in the SAME pass (the ordering the
            #    two-step version got wrong).
            if st.propellant_kind_2 and "propellant_2_kg" not in st.__dict__:
                total = float(st.propellant_kg)
                st.propellant_kg = total / (1.0 + CHEM_STAGE_O_F)
                st.propellant_2_kg = total - st.propellant_kg

    def stage_fuel_kg(self, stage: int) -> float:
        """The stage's EFFECTIVE burnable mixture stock (B-2 read; B-3
        two-slot aware).

        A LOX/LH2 stage burns mixture M only with BOTH slots holding
        their shares (M/(1+O/F) fuel + M*O/F/(1+O/F) oxidizer), so the
        effective stock is min(M*(1+O/F) fuel-side, M*(1+O/F)/O_F
        oxidizer-side). For an in-ratio stock this reads EXACTLY the
        stored total (the B-2 number); single-slot stages read their one
        field verbatim. Every consumer that sizes or gates a burn
        (book_cluster_burn's deficit filter, the reserve gates, the
        bench clamps) reads THIS -- one seam, so the B-3 pair needs zero
        changes in any consumer.
        """
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            return self.fuel_kg  # uniform: the pool IS the implicit bus tank
        self._seed_stage_stocks_once()
        structs = self.stage_structs
        j = max(0, min(int(stage), len(structs) - 1))
        st = structs[j]
        if not st.propellant_kind_2:
            return float(st.propellant_kg)
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        return min(
            float(st.propellant_kg) * (1.0 + CHEM_STAGE_O_F),
            float(st.propellant_2_kg) * (1.0 + CHEM_STAGE_O_F) / CHEM_STAGE_O_F,
        )

    def stage_fuel_cap_kg(self, stage: int) -> float:
        """The stage tank's design capacity (f_j x fuel_cap_kg; B-2 read;
        B-3: a two-slot stage's capacity is the PAIR -- its declared share
        split by the O/F, so the effective capacity reads exactly the
        stage's share, the number the birth gate and the benches gate on)."""
        structs = getattr(self, "stage_structs", ())
        if not structs or not self.stage_families:
            return self.fuel_cap_kg  # uniform: one implicit bus tank
        j = max(0, min(int(stage), len(structs) - 1))
        st = structs[j]
        if st.propellant_kind_2:
            return float(st.propellant_cap_kg) + float(st.propellant_cap_2_kg)
        return float(st.propellant_cap_kg)

    def _sync_fuel_from_stocks(self) -> None:
        """Resync the ship-level pool to the tanks' sum (fixed ascending
        index order -- deterministic float order; every struct rides the
        books, carried tanks included: their mass is aboard; B-3: a
        two-slot stage's SECOND slot rides the same pool -- it is mass
        aboard exactly like the first)."""
        structs = getattr(self, "stage_structs", ())
        if not structs or not self.stage_families:
            return
        total = 0.0
        for st in structs:
            total += float(st.propellant_kg)
            if st.propellant_kind_2:
                total += float(st.propellant_2_kg)
        self.fuel_kg = total

    def _fill_tank(self, stage: int, kg: float) -> float:
        """Credit one stage's tank as MIXTURE (capped at its design
        capacity; the amount actually placed).

        B-3: a two-slot stage places the mixture into BOTH slots by the
        burn ratio (fuel = m/(1+O/F), oxidizer = m - fuel -- the split is
        mass-conserving by construction); single-slot stages take the
        exact B-2 float path.
        """
        structs = self.stage_structs
        j = max(0, min(int(stage), len(structs) - 1))
        st = structs[j]
        if not st.propellant_kind_2:
            room = max(0.0, float(st.propellant_cap_kg) - float(st.propellant_kg))
            take = min(max(0.0, float(kg)), room)
            st.propellant_kg = float(st.propellant_kg) + take
            return take
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        # the mixture room: both slots must hold their shares of m
        lh2_room = max(0.0, float(st.propellant_cap_kg) - float(st.propellant_kg))
        lox_room = max(
            0.0, float(st.propellant_cap_2_kg) - float(st.propellant_2_kg)
        )
        room = min(
            lh2_room * (1.0 + CHEM_STAGE_O_F),
            lox_room * (1.0 + CHEM_STAGE_O_F) / CHEM_STAGE_O_F,
        )
        take = min(max(0.0, float(kg)), room)
        fuel = take / (1.0 + CHEM_STAGE_O_F)
        st.propellant_kg = float(st.propellant_kg) + fuel
        st.propellant_2_kg = float(st.propellant_2_kg) + (take - fuel)
        return take

    def fill_stage_tanks(self, kg: float, kind: str | None = None) -> float:
        """Fill the tanks from an EXTERNAL source (depot / ISRU / rover
        pump-back), the B-2 fill policy (D-14): the BUS tank first (the
        surface stage, the tank the landing and ascent tickets fire), then
        the remaining ATTACHED stages in ascending index order, each
        capped at its own design capacity. Carried tanks receive nothing
        (their plumbing is the cross-feed class, B-4). Returns the placed
        kg; the caller keeps the unplaced remainder in its own ledger.

        Uniform ships: the implicit bus tank IS the pool -- the caller's
        clamp (`fuel_cap_kg - fuel_kg`) already sized the load, so the fill
        is the exact legacy `+=` (byte-identical float op).

        B-5b (TZ-CORE-1-VARIANT-B §9 п.9, cycle 6 2026-12-37): `kind`
        restricts the placement to the tanks whose OWN declared substance
        matches -- the KINDED birth fill. A substance may only enter the
        tank built for it: an LH2 endowment must never leak into a xenon
        auxiliary through the old substance-blind policy (the §8.5
        stranding class); other-kind tanks simply receive nothing (no
        cross-feed exists to route them, B-4). kind=None keeps the exact
        B-2 policy verbatim -- every legacy caller and every uniform ship.
        """
        kg = max(0.0, float(kg))
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            self.fuel_kg = self.fuel_kg + kg
            return kg
        self._seed_stage_stocks_once()
        left = kg
        bus = self.bus_stage_index
        if kind is None or (
            self.stage_structs[bus].propellant_kind or "storable"
        ) == kind:
            left -= self._fill_tank(bus, left)
        # The auxiliary order is the ATTACHED-STATE firing set (never a
        # bare range: after a detach_stage the bottom index is a CARRIED
        # stage whose tank holds by D-14 -- no fill reaches it, ever).
        for j in self.burn_set_stages(None):
            if j == bus or left <= 0.0:
                continue
            if kind is not None and (
                self.stage_structs[j].propellant_kind or "storable"
            ) != kind:
                continue
            left -= self._fill_tank(j, left)
        self._sync_fuel_from_stocks()
        return kg - left

    def stage_fill_room_kg(self) -> float:
        """How much MIXTURE the fill policy can still place (B-2): the
        bus tank first, then the attached auxiliaries -- carried tanks
        excluded. B-3: a two-slot stage's mixture room is the
        binding-slot room (both slots must hold their share of m); for
        an in-ratio stock this is EXACTLY the stage's total room -- the
        B-2 number. Uniform: exactly the legacy headroom expression."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            return self.fuel_cap_kg - self.fuel_kg
        self._seed_stage_stocks_once()
        bus = self.bus_stage_index
        room = max(0.0, self._stage_mix_room_kg(bus))
        # The attached-state set again (D-14: carried tanks hold).
        for j in self.burn_set_stages(None):
            if j == bus:
                continue
            room += max(0.0, self._stage_mix_room_kg(j))
        return room

    def _stage_mix_room_kg(self, stage: int) -> float:
        """One stage's room for MIXTURE mass (single-slot: cap - stock;
        two-slot: the binding-slot room, exactly the total room in-ratio)."""
        structs = self.stage_structs
        j = max(0, min(int(stage), len(structs) - 1))
        st = structs[j]
        if not st.propellant_kind_2:
            return float(st.propellant_cap_kg) - float(st.propellant_kg)
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        lh2_room = max(0.0, float(st.propellant_cap_kg) - float(st.propellant_kg))
        lox_room = max(
            0.0, float(st.propellant_cap_2_kg) - float(st.propellant_2_kg)
        )
        return min(
            lh2_room * (1.0 + CHEM_STAGE_O_F),
            lox_room * (1.0 + CHEM_STAGE_O_F) / CHEM_STAGE_O_F,
        )

    def _draw_tank(self, stage: int, kg: float) -> None:
        """Debit one stage's own tank (never another's -- the B-2
        independence rule; no cross-feed exists to borrow through).

        B-3 / V-11 (the scout map's ONE choke point): a two-slot
        LOX/LH2 stage debits the O/F SPLIT -- fuel = kg/(1+O/F),
        oxidizer = kg - fuel (the complement, mass-conserving
        bit-exactly). The booking that priced the burn read the stage's
        EFFECTIVE stock (stage_fuel_kg), so a booked kg never overdraws
        either slot. Single-slot stages keep the exact B-2 subtraction.

        B-2 (canon §22, 2026-12-49): the MIN-LINK cap lives HERE too --
        the engine burns the MIXTURE at O/F, so a shortage of one half
        LIMITS the burn (the effective stock), never substitutes one
        substance for another and never leaves the pair out of ratio.
        Every booked kg is bit-identical (the bookings read stage_fuel_kg
        -- the same number -- so min(kg, eff) == kg); the cap only bites
        a raw over-draw (the asymmetric-stock pin), which used to
        overdraw the long half (a physically unburnable 3:1 debit)."""
        structs = self.stage_structs
        j = max(0, min(int(stage), len(structs) - 1))
        st = structs[j]
        if not st.propellant_kind_2:
            st.propellant_kg = max(0.0, float(st.propellant_kg) - max(0.0, float(kg)))
            return
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        kg = max(0.0, float(kg))
        eff = min(
            float(st.propellant_kg) * (1.0 + CHEM_STAGE_O_F),
            float(st.propellant_2_kg) * (1.0 + CHEM_STAGE_O_F) / CHEM_STAGE_O_F,
        )
        kg = min(kg, eff)
        fuel = kg / (1.0 + CHEM_STAGE_O_F)
        st.propellant_kg = max(0.0, float(st.propellant_kg) - fuel)
        st.propellant_2_kg = max(0.0, float(st.propellant_2_kg) - (kg - fuel))

    def draw_stage_fuel(self, stage: int, kg: float) -> None:
        """Debit ONE stage's tank (the bus tickets and the per-stage bench
        fires). Uniform: the exact legacy single-pool subtraction."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            self.fuel_kg = max(0.0, self.fuel_kg - kg)
            return
        self._seed_stage_stocks_once()
        self._draw_tank(stage, kg)
        self._sync_fuel_from_stocks()

    def draw_tanks_ordered(self, kg: float, kind: str | None = None) -> None:
        """Debit for an EXTERNAL consumer (the child endowment, the rover
        grant, the builder's bench): the AUXILIARIES first (ascending
        index), the BUS tank LAST (D-15). The existing pool-level gates
        (parent_keep / the ascent reserve) then imply the bus tank keeps
        the reserve: pool - draw >= reserve and the draw drained every
        auxiliary before touching the bus, so bus_after = pool - draw
        whenever the auxiliaries were too small to cover it. Uniform: the
        exact legacy single-pool subtraction.

        B-5b (TZ-CORE-1-VARIANT-B §9 п.9, cycle 6 2026-12-37): `kind`
        restricts the debit to the tanks whose OWN declared substance
        matches -- the KINDED birth draw. A substance the parent does not
        carry cannot feed a child built for it: the caller's kind-scoped
        gates refuse BEFORE this draw ever comes up short, so a KINDED
        endowment/bench never silently strands a newborn. kind=None keeps
        the exact D-15 order verbatim -- every legacy caller, every
        uniform ship.
        """
        kg = max(0.0, float(kg))
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            if kind is not None and kind != "storable":
                # The uniform pool IS the one storable tank; a draw of any
                # other substance is a caller-contract breach -- LOUD
                # (LESSONS §8), never a silent under-draw that mints mass
                # in the receiver.
                raise ValueError(
                    f"a uniform craft carries no {kind!r}: the caller's "
                    "gate must refuse first"
                )
            self.fuel_kg = max(0.0, self.fuel_kg - kg)
            return
        self._seed_stage_stocks_once()
        bus = self.bus_stage_index
        # The attached-state set again (D-14: a carried tank's stock is
        # frozen -- it never feeds a transfer).
        for j in self.burn_set_stages(None):
            if j == bus:
                continue
            if kind is not None and (
                self.stage_structs[j].propellant_kind or "storable"
            ) != kind:
                continue
            take = min(kg, self.stage_fuel_kg(j))
            if take > 0.0:
                self._draw_tank(j, take)
                kg -= take
            if kg <= 0.0:
                break
        if kg > 0.0:
            if kind is not None and (
                self.stage_structs[bus].propellant_kind or "storable"
            ) != kind:
                # The caller's kind gate GUARANTEES the matching stock; a
                # short kind-restricted draw would either cross substances
                # (the §8.5 stranding class) or silently mint mass in the
                # child. Fail LOUD (LESSONS §8) instead of either.
                raise ValueError(
                    f"kind-restricted draw short by {kg:.3f} kg of "
                    f"{kind!r}: the caller's gate must refuse first"
                )
            if kind is not None and self.stage_fuel_kg(bus) + 1e-9 < kg:
                # The SAME-kind shortfall: the matching tanks (the bus last,
                # the auxiliaries already drained above) cannot cover the
                # request -- the receiver would be credited mass the giver
                # never lost. Same LOUD contract.
                raise ValueError(
                    f"kind-restricted draw short by {kg:.3f} kg of "
                    f"{kind!r}: the caller's gate must refuse first"
                )
            self._draw_tank(bus, kg)
        self._sync_fuel_from_stocks()

    def bus_tank_kind(self) -> str:
        """B-5b (TZ-CORE-1-VARIANT-B §9 п.9): the substance of the craft's
        OWN bus (landing) tank.

        The kind the parent's landing reserve rides -- a KINDED birth's
        top-up must respect it when parent and child share the substance.
        Uniform ships read "storable": the one implicit tank of the
        historical class-C pool.
        """
        structs = getattr(self, "stage_structs", ())
        if not structs or not self.stage_families:
            return "storable"
        st = structs[self.bus_stage_index]
        return st.propellant_kind or "storable"

    def kind_stock_kg(self, kind: str) -> float:
        """B-5b: the live stock of the ATTACHED tanks carrying `kind`.

        The substance-scoped pool view the kinded birth gates read: the
        sum of the EFFECTIVE stocks (stage_fuel_kg -- the lazy 3-R seed
        rides inside; a chemical pair's mixture reads as ONE stock) over
        the attached firing set's tanks whose declared primary substance
        matches. Carried tanks are frozen (D-14) and excluded. Uniform
        ships: "storable" IS the pool (the one implicit tank); any other
        substance reads 0.0 -- a uniform parent physically carries none
        of it, which is exactly what the birth gate must refuse on.
        """
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            return self.fuel_kg if kind == "storable" else 0.0
        self._seed_stage_stocks_once()
        total = 0.0
        for j in self.burn_set_stages(None):
            st = self.stage_structs[j]
            if (st.propellant_kind or "storable") == kind:
                total += self.stage_fuel_kg(j)
        return total

    def set_tanks(
        self, kg: float, per_stage: tuple[float, ...] | None = None
    ) -> None:
        """White-box/test/founder seam (the engine_s setter's discipline):
        set the craft's propellant state DIRECTLY.

        Designed stacks: `per_stage=None` zeroes every tank then runs the
        FILL POLICY for `kg` (the bus-first order, each tank capped --
        what a fresh spawn would hold); an explicit `per_stage` tuple sets
        each attached tank's stock verbatim (a leftover shorter than the
        tuple reads 0.0), then the pool resyncs. Uniform ships: the pool
        assignment itself (their one implicit bus tank IS the pool).
        PRODUCTION CODE NEVER CALLS THIS -- the tank primitives above are
        the only sanctioned mutation path, and the write-site whitelist is
        pinned by the hygiene gate; this seam exists so white-box tests
        (and a founder's manual probe) can stage a scene without silently
        desyncing the pool from the tanks."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            self.fuel_kg = float(kg)
            return
        self._seed_stage_stocks_once()
        structs = self.stage_structs
        from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

        if per_stage is None:
            for st in structs:
                st.propellant_kg = 0.0
                if st.propellant_kind_2:
                    st.propellant_2_kg = 0.0
            self.fill_stage_tanks(float(kg))
            return
        for j, st in enumerate(structs):
            m = max(0.0, float(per_stage[j])) if j < len(per_stage) else 0.0
            if st.propellant_kind_2:
                # the white-box mixture convention: an in-ratio pair
                fuel = m / (1.0 + CHEM_STAGE_O_F)
                st.propellant_kg = fuel
                st.propellant_2_kg = m - fuel
            else:
                st.propellant_kg = m
        self._sync_fuel_from_stocks()

    # ---------------- B-3 / V-11: the substance-aware ISRU seams --------------
    def synth_product_kind(self) -> str:
        """The SUBSTANCE the onboard synthesis produces (B-3): the BUS
        stage's own declared kind (the D-14 bus-first doctrine extended
        to substances -- the landing/ascent tickets fire the bus tank).
        Uniform ships and undeclared stages read "storable" -- the
        historical class-C default every anchor replays on."""
        structs = getattr(self, "stage_structs", ())
        if not structs or not self.stage_families:
            return "storable"
        st = structs[self.bus_stage_index]
        return st.propellant_kind or "storable"

    def stage_kind_room_kg(self, kind: str, second: bool = False) -> float:
        """The PRODUCT-side room of one SUBSTANCE's slots over the
        ATTACHED set (B-3): the sum of (cap - stock) per slot whose kind
        matches (the primary slot when second=False, the oxidizer slot of
        the matching pair when second=True). The synthesis sizes its
        batch by THIS (never the total room: a xenon cruise stage's room
        cannot size an LH2 batch). For an all-storable stack with
        kind="storable" this is exactly stage_fill_room_kg()."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            return self.fuel_cap_kg - self.fuel_kg  # uniform: the pool room
        self._seed_stage_stocks_once()
        structs = self.stage_structs
        room = 0.0
        for j in self.burn_set_stages(None):
            st = structs[j]
            if second:
                if st.propellant_kind_2 == kind:
                    room += max(
                        0.0,
                        float(st.propellant_cap_2_kg) - float(st.propellant_2_kg),
                    )
            elif (st.propellant_kind or "storable") == kind:
                room += max(
                    0.0, float(st.propellant_cap_kg) - float(st.propellant_kg)
                )
        return room

    def stage_kind_stock_kg(self, kind: str) -> float:
        """The EFFECTIVE burnable stock held by one SUBSTANCE's tanks over
        the ATTACHED set (B-11, TZ-CORE-1-VARIANT-B §15): the sum of
        stage_fuel_kg(j) per ATTACHED stage whose PRIMARY slot's declared
        kind matches. The B-3 room helper's stock sibling -- the rover
        GRANT gate sizes the substance-checked transfer by THIS (a tank
        built for LH2 is the only thing that may give an LH2 rover
        propellant). Uniform: the pool IS the one implicit tank -- for
        kind="storable" exactly fuel_kg, for anything else 0.0 (a uniform
        ship declares no other substance)."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            return self.fuel_kg if kind == "storable" else 0.0
        self._seed_stage_stocks_once()
        structs = self.stage_structs
        stock = 0.0
        for j in self.burn_set_stages(None):
            st = structs[j]
            if (st.propellant_kind or "storable") == kind:
                stock += max(0.0, self.stage_fuel_kg(j))
        return stock

    def fill_stage_products(self, fuel_kg: float, o2_kg: float) -> tuple[float, float]:
        """Place the ISRU SYNTHESIS PRODUCTS per substance (B-3): the
        fuel (LH2) into the fuel slots of the attached pair-bearing
        stages, the O2 byproduct into the oxidizer slots -- the D-14
        order (bus first, then auxiliaries ascending), each slot capped
        at its own capacity. Returns (fuel_placed, o2_placed); the CALLER
        owns the unplaced byproduct (the vent) and reports it honestly.
        This is NOT the mixture fill (fill_stage_tanks): the electrolysis
        ratio (8:1) deliberately differs from the engine's O/F (6:1), so
        the products enter their own slots and the pair finds its burn
        ratio only at the caps."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            # uniform: there are no pair slots; the caller's kind is
            # storable (never this path) -- defensive honest zero.
            return (0.0, 0.0)
        self._seed_stage_stocks_once()
        structs = self.stage_structs
        bus = self.bus_stage_index
        left_f = max(0.0, float(fuel_kg))
        left_o = max(0.0, float(o2_kg))
        placed_f = 0.0
        placed_o = 0.0
        order = [bus] + [j for j in self.burn_set_stages(None) if j != bus]
        for j in order:
            if left_f <= 0.0 and left_o <= 0.0:
                break
            st = structs[j]
            if left_f > 0.0 and st.propellant_kind == "LH2":
                room = max(
                    0.0, float(st.propellant_cap_kg) - float(st.propellant_kg)
                )
                take = min(left_f, room)
                st.propellant_kg = float(st.propellant_kg) + take
                left_f -= take
                placed_f += take
            if left_o > 0.0 and st.propellant_kind_2 == "LOX":
                room = max(
                    0.0,
                    float(st.propellant_cap_2_kg) - float(st.propellant_2_kg),
                )
                take = min(left_o, room)
                st.propellant_2_kg = float(st.propellant_2_kg) + take
                left_o -= take
                placed_o += take
        self._sync_fuel_from_stocks()
        return (placed_f, placed_o)

    def cluster_flow_shares(
        self, fire: tuple[int, ...], theta: float
    ) -> tuple[float, ...]:
        """Per-stage PROPELLANT FLOW shares w_j of a firing set (B-2):
        w_j = (F_j*theta_j/ue_j) / sum_k(F_k*theta_k/ue_k) -- the actual
        mass-flow fractions of the parallel burn (a throttled electric
        stage passes less flow per newton). The shares sum to 1 (within
        the last float ulp) and the debit fuel_req*w_j reproduces the
        mixture's exact total. A sail stage (ue = inf) flows nothing."""
        flows = []
        for j in fire:
            f_j = self.stage_thrust_eff_n(j, theta)
            ue_j = self.stage_ue_ms(j)
            flows.append((f_j / ue_j) if ue_j > 0.0 else 0.0)
        total = sum(flows)
        if total <= 0.0:
            return (0.0,) * len(fire)
        return tuple(f / total for f in flows)

    def set_thrust_eff_n(self, fire: tuple[int, ...], theta: float) -> float:
        """The booked set thrust over an EXPLICIT firing subset (B-2:
        deficit-dropped stages contribute nothing -- their theta_j is 0 by
        the empty-tank rule). Uniform callers never pass a set."""
        return sum(self.stage_thrust_eff_n(j, theta) for j in fire)

    def set_ue_eff_ms(self, fire: tuple[int, ...], theta: float) -> float:
        """The flow mixture over an EXPLICIT firing subset (B-2)."""
        f_eff = 0.0
        flow_total = 0.0
        for j in fire:
            f_j = self.stage_thrust_eff_n(j, theta)
            f_eff += f_j
            ue_j = self.stage_ue_ms(j)
            if ue_j > 0.0:
                flow_total += f_j / ue_j
        if flow_total <= 0.0 or f_eff <= 0.0:
            return self.ue_ms
        return f_eff / flow_total

    def set_demand_w(self, fire: tuple[int, ...]) -> float:
        """The electric demand of an EXPLICIT firing subset (B-2: a
        deficit-dropped stage draws no power -- it did not fire)."""
        demand = 0.0
        for j in fire:
            spec = ENGINES.get(self.stage_families[j], self.engine)
            if spec.power_kw > 0.0:
                demand += spec.power_kw * 1000.0 * self.stage_alive_modules(j)
        return demand

    def draw_cluster_fuel(
        self, fire: tuple[int, ...], theta: float, fuel_req: float
    ) -> None:
        """Debit a whole-cluster burn by its FLOW SHARES (B-2): each firing
        stage's own tank loses fuel_req*w_j -- the physical parallel-flow
        split of the priced ticket (the pricing stays the registered
        staged/mixture convention, C3-3). Uniform: the exact legacy
        single-pool subtraction."""
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            self.fuel_kg = max(0.0, self.fuel_kg - fuel_req)
            return
        self._seed_stage_stocks_once()
        shares = self.cluster_flow_shares(fire, theta)
        for j, w_j in zip(fire, shares, strict=True):
            self._draw_tank(j, fuel_req * w_j)
        self._sync_fuel_from_stocks()

    def book_cluster_burn(
        self, ignition_mass_kg: float, dv_ms: float, theta: float
    ) -> tuple[tuple[int, ...], float, float, float, float] | None:
        """B-2 + N42/V-18 + N51/V-19: the whole-cluster booking with LIVE
        tanks -- the booked-set fixed point (the deficit rule, TZ §2:
        "дефицит вещества ступени = её theta_j = 0") on the HONEST ATOMIC
        PARALLEL price FROM THE REAL IGNITION STACK.

        N51 (V-19, canon 23.1): the price is the ignition form -- the burn
        that leaves m0 - p riding (the surviving tank content is mass the
        maneuver must carry, never free acceleration). Designed sets: F1,
        p = m0*(1-exp(-dv/ue_mix)) -- NO virtual-staging credit (the
        configuration is FIXED during the maneuver; the debit below burns
        the stages in PARALLEL from their own tanks, so the priced kg
        deliver the sold dv EXACTLY). Uniform craft: F2, the C3-3 virtual
        walk self-consistent in the riding tank (the bisection form; T = 0
        keeps the legacy load-form quotes for the minimal-load corner --
        thresholds keep calling Ship.staged_fuel). The deficit fixed point
        is UNCHANGED: iterate on the current set's flow mixture, split by
        the flow shares, DROP every stage whose own tank cannot cover its
        share, re-price on the smaller set -- m0 stays the caller's stack
        across rounds (a dropped stage's tank RIDES as mass). None when no
        subset can book the dv (the uniform caller never reaches that: it
        keeps the legacy pool arithmetic).

        Returns (fire, fuel_req, ue_eff_ms, thrust_eff_n, demand_w) -- the
        SAME numbers every downstream booking line uses (thrust, hours,
        power draw, the leak split), so a deficit stage never banks hours
        or bus power for a burn it did not perform.
        """
        if not self.stage_families:
            ue = self.burn_ue_eff_ms(None, theta)
            return (
                (),
                staged_burn_from_ignition(
                    ignition_mass_kg, dv_ms, ue, self._firing_stages_n()
                ),
                ue,
                self.burn_eff_thrust_n(None, theta),
                self.electric_burn_demand_w(None),
            )
        self._seed_stage_stocks_once()
        fire = list(self.burn_set_stages(None))
        for _ in range(len(fire) + 1):
            if not fire:
                return None
            shares = self.cluster_flow_shares(tuple(fire), theta)
            if sum(shares) <= 0.0:
                # The DEGENERATE set: no member burns propellant (a pure
                # sail remnant). The impulsive model cannot book a burn on
                # photon thrust alone -- staged_fuel_for_dv at ue=inf
                # collapses the ticket to ~0 and the calendar would bank
                # dv*m0/F_sail of "hours" onto a free Hohmann. Honest
                # refusal: the deficit rule may not mint a free ride by
                # dropping the set's last real engine (the pure-sail
                # UNIFORM craft keeps its established free-ticket doctrine
                # -- this guard lives only on the designed live-tank path).
                return None
            ue = self.set_ue_eff_ms(tuple(fire), theta)
            fuel_req = ignition_burn_kg(ignition_mass_kg, dv_ms, ue)
            if math.isinf(fuel_req):
                return None
            short = [
                j
                for j, w_j in zip(fire, shares, strict=True)
                if self.stage_fuel_kg(j) + 1e-9 < fuel_req * w_j
            ]
            if not short:
                return (
                    tuple(fire),
                    fuel_req,
                    ue,
                    self.set_thrust_eff_n(tuple(fire), theta),
                    self.set_demand_w(tuple(fire)),
                )
            short_set = set(short)
            fire = [j for j in fire if j not in short_set]
        return None  # pragma: no cover - the loop always settles

    def _bus_reserve_shortage_at(
        self,
        bus_fuel_kg: float,
        fire: tuple[int, ...],
        theta: float,
        fuel_req: float,
        leak_dep: float,
        landing_fuel: float,
        leak_land: float,
        bus_drift_kg: float = 0.0,
    ) -> float:
        """bus_reserve_shortage_kg with the bus tank level as an ARGUMENT.

        TZ-SIM-DEEPENING §21 p.1 (night 40): the anti-strand predicate prices
        a HYPOTHETICAL post-burn state (the recall gate judges the craft
        AFTER the priced climb) without mutating anything. The expression
        below is the historical one verbatim, only the tank read is the
        caller's argument.

        N43 (V-20, canon §14.8): ``bus_drift_kg`` is the ATOMIC transit drift
        the bus tank itself will vent during the hop -- the honest
        projection reads the tank AFTER the coolers' losses. Uniform ships
        (and every storable designed stack) pass exactly 0.0 and keep the
        historical arithmetic bit-identically.
        """
        if not self.stage_families or not getattr(self, "stage_structs", ()):
            return 0.0
        bus = self.bus_stage_index
        share = 0.0
        if bus in fire:
            shares = self.cluster_flow_shares(fire, theta)
            share = shares[fire.index(bus)]
        need = (fuel_req + leak_dep) * share + landing_fuel + leak_land
        have = bus_fuel_kg - (bus_drift_kg if bus_drift_kg > 0.0 else 0.0)
        return max(0.0, need - (have + 1e-9))

    def bus_reserve_shortage_kg(
        self,
        fire: tuple[int, ...],
        theta: float,
        fuel_req: float,
        leak_dep: float,
        landing_fuel: float,
        leak_land: float,
        bus_drift_kg: float = 0.0,
    ) -> float:
        """B-2: how far the BUS tank falls short of what it must carry
        through a hop -- its own departure flow share (with the departure
        leak riding it) PLUS the landing/exit reserve, which physically
        rides the bus tank from departure (the landing fires the bus, Q1;
        no cross-feed exists to top it up in flight). 0.0 when covered.
        Uniform: 0.0 always (the pool check IS the check).

        §21: the arithmetic lives in _bus_reserve_shortage_at so the
        anti-strand predicate can pass a hypothetical tank level; this
        wrapper keeps the historical signature and behavior bit-identical
        (N43's bus_drift_kg defaults to the exact pre-slice arithmetic).
        """
        return self._bus_reserve_shortage_at(
            self.stage_fuel_kg(self.bus_stage_index),
            fire,
            theta,
            fuel_req,
            leak_dep,
            landing_fuel,
            leak_land,
            bus_drift_kg,
        )

    def stage_ue_ms(self, stage: int) -> float:
        """Effective ue of one stack stage: its family's nominal ue degraded
        by the mean of ITS modules' hours (the same §6 discipline, per stage)."""
        if not self.stage_families:
            return self.ue_ms
        spec = ENGINES.get(self.stage_families[stage], self.engine)
        thr = self._module_fail_s(spec.name)
        if self._has_stage_books():
            hours = list(self._stage_ledger(stage))
        else:
            lo, hi = self._stage_range(stage)
            hours = list(self.module_s[lo:hi])
        alive = [s for s in hours if s < thr]
        if not alive:
            alive = hours or [0.0]
        mean_factor = sum(
            ue_degradation_factor(s, spec.rated_burn_s) for s in alive
        ) / len(alive)
        return spec.exhaust_velocity_ms * mean_factor

    def surface_burn_params(self) -> tuple[float, float, int]:
        """(ue_ms, thrust_n, n_stages) the surface tickets price with (Э3).

        Uniform ships: the legacy triple (ship.ue_ms, ship.thrust_n,
        ship.stages) -- bit-identical. Designed ships: the BUS stage performs
        the LANDING burn on the full attached stack in NON-staged mode
        (stages=1 -- the approved Q1 semantics: the landing stage's own
        exhaust and thrust, the whole stack's mass honestly carried).
        The night-25 ASCENT split (launch vehicles fly bottom-up) lives in
        ascent_burn_basis(); this method stays the LANDING basis and the
        uniform legacy facade, bit-identically for both.
        """
        if self.stage_families:
            bus = self.bus_stage_index
            return (self.stage_ue_ms(bus), self.stage_thrust_n(bus), 1)
        return (self.ue_ms, self.thrust_n, self.attached_stages)

    def ascent_burn_basis(
        self,
    ) -> tuple[float, int, tuple[float, ...], tuple[float, ...] | None] | None:
        """(thrust_liftoff_n, liftoff_stage_j, ue_seq_ms, fracs) the ASCENT
        ticket prices with -- night 25 (owner directive 2026-12-18:
        "staging, more powerful rockets -- Earth is NOT a bad cradle").

        DESIGNED stacks only (uniform ships keep the legacy
        surface_burn_params path bit-identically). The stack's own
        geometry: the LANDING is flown by the BUS (the approved Q1
        semantics -- the bus is the surface stage, the stage that
        carries the legs and touches the ground; the repo's classic
        architecture is "cruise family + surface bus"). The honest
        ASCENT of the same stack therefore ignites THE SAME surface
        stage first and burns UP the stack, shedding spent stages --
        the launch-vehicle sequence read in the stack's own geometry:
          - the LIFTOFF stage is the BUS (the highest attached index):
            its cluster thrust prices the whole climb's gravity losses
            (class-C CONSERVATIVE: shedding only raises T from the
            liftoff T, see surface_burn_ticket_seq);
          - the fuel side walks the per-stage ue sequence of the
            ATTACHED set in REVERSED order (bus first) with the genome's
            fuel shares renormalized over it -- the same per-stage book
            the cruise burns walk (Ship.staged_fuel), reversed.
        None when the stack has no designed firing set (the caller keeps
        the legacy path for uniform ships).
        """
        if not self.stage_families:
            return None
        firing = self.burn_set_stages(None)
        if not firing:
            return None
        j0 = int(firing[-1])  # the surface stage: the bus, the leg carrier
        thrust = self.stage_thrust_n(j0)
        ue_seq = tuple(self.stage_ue_ms(j) for j in reversed(firing))
        fracs = None
        all_fracs = self.genome.stage_fractions() if self.genome else None
        if all_fracs:
            picked = [all_fracs[j] for j in firing if j < len(all_fracs)]
            total = sum(picked)
            if total > 0.0:
                fracs = tuple(f / total for f in reversed(picked))
        return (thrust, j0, ue_seq, fracs)

    def cruise_walk_shares(self) -> tuple[tuple[int, ...], tuple[float, ...] | None]:
        """(firing suffix, renormalized shares) of the cruise book (B-2 read
        helper). The SAME walk `staged_fuel`/`dv_budget_kms` price by (the
        firing sequence, the genome shares renormalized over it) -- exposed
        so the DEBIT side (the nav correction's per-stage draw, the leak
        split) can split a priced ticket exactly the way it was walked,
        without re-deriving the arithmetic (one source, no mirror drift).
        Uniform ships: ((), None).
        """
        if not self.stage_families:
            return (), None
        firing = self.burn_set_stages(None)
        all_fracs = self.genome.stage_fractions() if self.genome else None
        fracs = None
        if all_fracs:
            picked = [all_fracs[j] for j in firing if j < len(all_fracs)]
            total = sum(picked)
            if total > 0.0:
                fracs = tuple(f / total for f in picked)
        return firing, fracs

    def staged_fuel(self, final_mass_kg: float, dv_ms: float) -> float:
        """The LOAD-FORM cruise facade (the minimal self-consistent corner,
        N51/V-19 canon 23.1 Ф4): the pool that rides and burns to the end
        mass -- the HONEST THRESHOLD for reserve quotes and load planning.
        The FLY book (what a burn costs from the tank the ship actually
        holds) is book_cluster_burn -- never mix the two books.

        N42 (V-18, canon 12.1): a designed cruise burn is ONE ATOMIC
        PARALLEL event -- the flow mixture at full throttle over the firing
        set, the single-stage equation, no virtual-staging credit
        (fuel_for_dv(m, dv, ue_mix)). The old seq walk priced a shed the
        executor never flew. Uniform ships: `staged_fuel_for_dv` with the
        legacy arguments (the exact pre-Э3 number -- the virtual-staging
        doctrine of the anchor fleets, byte-identical).
        """
        if self.stage_families:
            firing, _fracs = self.cruise_walk_shares()
            if firing:
                ue = self.set_ue_eff_ms(firing, 1.0)
                return fuel_for_dv(final_mass_kg, dv_ms, ue)
            return fuel_for_dv(final_mass_kg, dv_ms, self.ue_ms)
        return staged_fuel_for_dv(
            final_mass_kg, dv_ms, self.ue_ms, self.attached_stages
        )

    def dv_budget_kms(self) -> float:
        """Staged Δv POTENTIAL of everything the ship carries now.

        N42 self-description (canon 12.5): this is the ceiling of the
        serial-jettison doctrine -- the pilot burns each firing stage's
        tank in turn and SHEDS the spent structure between the maneuvers
        (keep=False, the historical default of staged_delta_v_seq_kms).
        It is NOT the price of one maneuver: a single atomic cluster burn
        delivers less (no mass leaves mid-burn) -- that honest number is
        the booking book (book_cluster_burn) and the published
        dv_burn_kms. Uniform ships: the legacy virtual-staging budget.
        """
        if self.stage_families:
            # Slices 5+6: the dv budget prices the FIRING suffix only
            # (renormalized shares, the same renormalization as staged_fuel).
            firing = self.burn_set_stages(None)
            all_fracs = self.genome.stage_fractions() if self.genome else None
            ue_seq = tuple(
                self.stage_ue_ms(j) / 1_000.0 for j in firing
            )
            fracs = None
            if all_fracs:
                picked = [all_fracs[j] for j in firing if j < len(all_fracs)]
                total = sum(picked)
                if total > 0.0:
                    fracs = tuple(f / total for f in picked)
            return staged_delta_v_seq_kms(
                self.dry_kg + self.hold_kg, self.fuel_kg, ue_seq, fracs
            )
        return staged_delta_v_kms(
            self.dry_kg + self.hold_kg, self.fuel_kg, self.attached_stages,
            self.ue_ms / 1_000.0,
        )

    def dv_burn_kms(self) -> float:
        """N42 (V-18, canon 12.5): the ATOMIC cluster burn dv the stack can
        buy RIGHT NOW -- one parallel maneuver of the firing set at the
        live tank stocks, no stage shedding mid-burn:

            dv = ue_mix * ln((dry + hold + fuel_firing) / (dry + hold))

        ue_mix is the flow mixture at FULL THROTTLE (the reservations'
        convention: the booking re-prices at the live theta). This is the
        self-describing companion of dv_budget_kms (the serial-jettison
        POTENTIAL): the budget assumes the pilot sheds spent stages
        between maneuvers, the burn does not. Designed ships only -- the
        uniform fleets keep their published surface byte-identical (the
        anchors' fleets). A sail-only set books no rocket burn: 0.0.
        """
        if not self.stage_families:
            return 0.0
        firing = self.burn_set_stages(None)
        if not firing:
            return 0.0
        ue = self.set_ue_eff_ms(firing, 1.0)
        if not math.isfinite(ue) or ue <= 0.0:
            return 0.0
        m = self.dry_kg + self.hold_kg
        if m <= 0.0:
            return 0.0
        fuel = sum(self.stage_fuel_kg(j) for j in firing)
        if fuel <= 0.0:
            return 0.0
        return ue * math.log((m + fuel) / m) / 1_000.0

    def blueprint_view(self, sim: SimState | None = None) -> dict[str, Any]:
        """The ENGINEERING blueprint card (TZ-PROBE-BLUEPRINT, night 24).

        The client's schematic renders THIS and nothing else: the stage
        stack bottom-up with each stage's OWN masses (tank shell, engine
        cluster by the catalog, structure, separation mechanism), the bus
        subsystem budget, and the totals.

        N36 (owner directive: «всё ещё нельзя посмотреть полную информацию
        в чертеже ступеней»): the card now carries the FULL engineering
        record of every stage -- the live per-tank propellant stocks with
        their SUBSTANCES (the B-1..B-3 StageStructure fields), the per-module
        hours book (sum/max/failed), the per-family catalog spec (ue,
        thrust), the stage's own dry mass -- and the totals add the design
        Δv budget, the Δv remaining at the current tanks and the liftoff
        TWR at the current world. Uniform ships publish the burn model's
        own stage plan HONESTLY: the sequential model burns/sheds exactly
        1/N shares, so a multi-stage uniform craft shows its N model
        stages (the cluster on the bottom ignition stage, the flat hours
        book there, the pool NOT split per stage), every undecomposed
        mass still flagged, never invented. Zero new physics: the dv
        numbers are the kernel's own ticket functions (staged_delta_v_kms
        / staged_delta_v_seq_kms), the TWR is the liftoff cluster's
        thrust over the current attached mass at the world's g.
        """
        stages: list[dict[str, Any]] = []
        structs = getattr(self, "stage_structs", ())
        attached = list(structs[: self.attached_stages])
        bus_idx = self.bus_stage_index if self.stage_families else 0
        # N43 (V-20, canon §14.9): the blueprint card's per-stage drift line
        # -- the craft's LOCAL flux when a sim context exists (a TRANSIT
        # craft honestly reads the deep floor: its drift was vented
        # atomically at departure), never computed under a closed gate.
        from vnp_sim.engineering import bus_thermal as _bus_mod
        from vnp_sim.engineering import cryo as _cryo_mod

        _bp_cryo = _cryo_mod.CRYO
        _bp_flux = 0.0
        if _bp_cryo and sim is not None and self.state != "TRANSIT":
            _bp_flux = sim._chain_flux(self)
        # N45 (canon §16.4): the blueprint's per-stage drift lines price at
        # the craft's ONE live bus node (the same node the scan and the
        # observations read; a TRANSIT craft reads the deep context --
        # the node is honest about "now", the drift was debited at
        # departure). The gate-closed path keeps the 280 K point.
        _bp_bus_k = _bus_mod.bus_k_for(self, _bp_flux)
        if attached and self._has_stage_books():
            for j, st in enumerate(attached):
                spec = ENGINES.get(st.family, None)
                cluster_kg = st.engines_n * (
                    spec.engine_mass_kg if spec else 0.0
                )
                struct_kg = st.dry_kg - st.tank_shell_kg - cluster_kg
                hours_list = list(st.module_s) if st.module_s else []
                hours = sum(hours_list)
                _bp_drift = (
                    _cryo_mod.stage_drift_kg_day(st, _bp_flux, _bp_bus_k)
                    if _bp_cryo
                    else 0.0
                )
                stages.append({
                    "index": j,
                    "role": "bus" if j == bus_idx else "booster",
                    "family": st.family,
                    "engines_n": st.engines_n,
                    "cluster_mass_kg": round(cluster_kg, 1),
                    "tank_shell_kg": round(st.tank_shell_kg, 1),
                    "propellant_cap_kg": round(st.propellant_cap_kg, 1),
                    "structure_kg": round(struct_kg, 1),
                    "mechanism_kg": round(st.mechanism_kg, 1),
                    "engine_hours_avg": round(
                        hours / max(1, st.engines_n) / 3600.0, 2
                    ),
                    "state": st.state,
                    # --- N36: the full engineering record -----------------------
                    "dry_kg": round(st.dry_kg, 1),
                    "propellant_kind": st.propellant_kind,
                    "propellant_kg": round(st.propellant_kg, 1),
                    "propellant_kind_2": (
                        st.propellant_kind_2 or None
                    ),
                    "propellant_cap_2_kg": (
                        round(st.propellant_cap_2_kg, 1)
                        if st.propellant_cap_2_kg > 0.0 else None
                    ),
                    "propellant_2_kg": (
                        round(st.propellant_2_kg, 1)
                        if st.propellant_cap_2_kg > 0.0 else None
                    ),
                    "module_hours_total": round(hours / 3600.0, 2),
                    "module_hours_max": round(
                        max([*hours_list, 0.0]) / 3600.0, 2
                    ),
                    "modules_failed": len(st.modules_announced),
                    # _json_kms (Э9): the sail family's catalog ue is inf
                    # (no rocket-equation budget) -- None, never Infinity.
                    "engine_ue_kms": (
                        _json_kms(spec.ue_kms, 2) if spec else None
                    ),
                    "engine_thrust_n": (
                        _json_kms(float(spec.thrust_n), 1) if spec else None
                    ),
                    # B-10 (TZ-CORE-1-VARIANT-B §14 п.5, night 39): the
                    # stage's OWN local fission books -- additive ONLY when
                    # the design books local blocks (the B-4 record); a
                    # blockless stage and every uniform row carry NO keys
                    # (the uniform block stays byte-identical).
                    **(
                        {
                            "local_reactor_blocks": int(
                                st.stage_energy().reactor_blocks
                            ),
                            "local_reactor_hours": round(
                                st.stage_reactor_hours, 2
                            ),
                            "local_reactor_failed": st.stage_reactor_failed,
                        }
                        if st.stage_energy().reactor_blocks > 0
                        else {}
                    ),
                    # N43 (V-20): the stage's own boil-off rate at the
                    # craft's local flux -- additive ONLY on a live cryo
                    # stage under the gate (storable rows and every uniform
                    # row keep the exact legacy key set).
                    **(
                        {"drift_kg_day": round(_bp_drift, 3)}
                        if _bp_drift > 0.0
                        else {}
                    ),
                })
        else:
            # Uniform legacy stack: the burn MODEL's own stage plan. The
            # sequential model burns fuel/n per stage and sheds dry/n per
            # stage (staged_delta_v_kms -- the exact plan the physics
            # runs), so an N-stage uniform craft shows N model stages.
            # The engine cluster is shown ON THE BOTTOM stage (the
            # liftoff ignition configuration of the surface tickets); the
            # flat module-hours book is the cluster's and rides there;
            # the live propellant POOL is not split per stage (it is one
            # book) -- the rows carry None and the totals carry the pool.
            # Undecomposed masses are flagged, never invented.
            n = max(1, self.stages)
            cluster_n = max(1, self.engines)
            cluster_kg = cluster_n * self.engine.engine_mass_kg
            share_struct = self.dry_kg / n
            share_cap = self.fuel_cap_kg / n
            hours_list = list(self.module_s) if self.module_s else []
            hours = sum(hours_list)
            for j in range(n):
                bottom = j == 0
                stages.append({
                    "index": j,
                    "role": "bus" if j == n - 1 else "booster",
                    "family": self.engine_name,
                    "engines_n": cluster_n if bottom else 0,
                    "cluster_mass_kg": round(cluster_kg, 1) if bottom else 0.0,
                    "tank_shell_kg": None,
                    "propellant_cap_kg": round(share_cap, 1),
                    "structure_kg": round(share_struct, 1),
                    "mechanism_kg": 0.0,
                    "engine_hours_avg": round(
                        hours / max(1, cluster_n) / 3600.0, 2
                    ) if bottom else 0.0,
                    "state": "attached",
                    # --- N36: the record, uniform-honest --------------------
                    "dry_kg": round(share_struct, 1),
                    "propellant_kind": "storable",
                    "propellant_kg": None,
                    "propellant_kind_2": None,
                    "propellant_cap_2_kg": None,
                    "propellant_2_kg": None,
                    "module_hours_total": round(hours / 3600.0, 2)
                    if bottom else 0.0,
                    "module_hours_max": round(
                        max([*hours_list, 0.0]) / 3600.0, 2
                    ) if bottom else 0.0,
                    "modules_failed": (
                        len(getattr(self, "modules_announced", ()) or ())
                        if bottom else 0
                    ),
                    "engine_ue_kms": _json_kms(self.engine.ue_kms, 2)
                    if bottom else None,
                    "engine_thrust_n": _json_kms(float(self.thrust_n), 1)
                    if bottom else None,
                    "attribution": (
                        "uniform: модель выжига — последовательные доли 1/N; "
                        "масса не разложена (легаси-геном); кластер — "
                        "нижняя ступень (конфигурация зажигания)"
                    ) if bottom else (
                        "uniform: модель выжига — последовательные доли 1/N; "
                        "масса не разложена (легаси-геном)"
                    ),
                })
            if n == 1:
                # The historical single-row shape stays recognizable: one
                # stage, the cluster attributed, the same fields.
                stages[0]["attribution"] = (
                    "uniform: масса не разложена (легаси-геном)"
                )
        g = self.genome
        bus = {
            "panels_m2": round(float(getattr(g, "panels_m2", 0.0) or 0.0), 1),
            "bus_kw": round(float(getattr(g, "bus_kw", 0.0) or 0.0), 1),
            "tank_material": str(getattr(g, "tank_material", "") or ""),
            "rover_count": int(getattr(g, "rover_count", 0) or 0),
            "reactor_blocks": int(getattr(g, "reactor_blocks", 0) or 0),
            # TZ-COMMS: the telecom stack is part of the bus (as on Voyager:
            # 33.7% of the craft's mass, NTRS 19880009400). The sim carries
            # it inside dry_kg; the card states the REAL hardware class.
            "comms": {
                "dish_m": 3.66,
                "tx_w": 23.0,
                "band": "X",
                "note": "телем-стек в составе шины (Voyager-class, Class-A)",
            },
        }
        return {
            "stages": stages,
            "bus": bus,
            "totals": {
                "dry_kg": round(self.dry_kg, 1),
                "fuel_cap_kg": round(self.fuel_cap_kg, 1),
                "hold_cap_kg": round(self.hold_cap_kg, 1),
                "stages": self.stages,
                "stages_attached": self.attached_stages,
                "modules_mounted": sum(s["engines_n"] for s in stages),
                "decomposed": bool(attached) and self._has_stage_books(),
                # B-7 (TZ-CORE-1-VARIANT-B §11 п.12, cycle 9): the declared
                # cross_feed manifold -- additive ONLY when the design
                # carries the hardware (the owner's schematic shows the
                # plumbing; a fieldless designed stack and every uniform
                # ship keep the dict byte-identical, the anchors' fleets).
                **(
                    {"cross_feed": True}
                    if bool(getattr(self.genome, "cross_feed", False))
                    else {}
                ),
                # --- N36: the full card's verdict numbers -------------------
                # The live pool (uniform: the one book; designed: the sum of
                # the per-tank stocks) against the capacity.
                "fuel_kg": round(self.fuel_kg, 1),
                # _json_kms semantics (Э9): the sail family carries ue = inf
                # and an UNBOUNDED dv -- publish None, never Infinity (the
                # whole view must survive a strict JSON round trip).
                "dv_budget_kms": self._blueprint_dv_rounded(True, False),
                "dv_remaining_kms": self._blueprint_dv_rounded(False, True),
                # N42 (V-18, canon 12.5): the atomic cluster burn dv at the
                # live tanks -- additive, DESIGNED ONLY (the uniform totals
                # stay byte-identical, the anchors' fleets).
                **(
                    {"dv_burn_kms": round(self.dv_burn_kms(), 3)}
                    if self.stage_families
                    else {}
                ),
                "twr_surface": self._blueprint_twr(sim),
            },
        }

    def _blueprint_dv_rounded(self, at_full: bool, with_hold: bool) -> float | None:
        """The totals' JSON-safe Δv (N36): None for a drive without a
        finite budget (the sail family -- the Э9 _json_kms rule), else the
        km/s value rounded for the view."""
        v = self._blueprint_dv(at_full, with_hold)
        if v is None or not math.isfinite(v):
            return None
        return round(v, 3)

    def _blueprint_dv(self, at_full: bool, with_hold: bool) -> float | None:
        """The card's Δv (km/s), by the kernel's own ticket model (N36).

        Returns None for a drive without a finite ue (the sail family:
        momentum transfer, not a rocket-equation budget — the Э9
        _json_kms rule; the caller publishes it as None, never inf).

        `at_full=True` prices the DESIGN budget: every firing tank at its
        capacity, no cargo. `at_full=False` prices the craft's REAL
        capability now: the firing stages' own EFFECTIVE live stocks
        (stage_fuel_kg -- the same min() read every burn gate uses) with
        the current cargo as dead weight. The designed stack walks ITS
        per-family ue sequence and shares (staged_delta_v_seq_kms, the
        cruise tickets' own function), the CARRIED attached stages riding
        as passive mass (dry + their live stock); the uniform facade keeps
        the legacy equal-share walk (staged_delta_v_kms). View-only: a
        pure function of published books, zero new physics, zero writes.
        """
        hold_kg = max(0.0, self.hold_kg) if with_hold else 0.0
        if self.stage_families:
            firing = self.burn_set_stages(None)
            if not firing:
                return 0.0
            stock = sum(
                (
                    self.stage_structs[j].propellant_cap_kg
                    if at_full else self.stage_fuel_kg(j)
                )
                for j in firing
            )
            if stock <= 0.0:
                return 0.0
            ue_seq = tuple(self.stage_ue_ms(j) / 1000.0 for j in firing)
            if not all(math.isfinite(u) for u in ue_seq):
                return None  # a sail stage: no rocket-equation budget
            fracs = tuple(
                self.stage_structs[j].propellant_cap_kg for j in firing
            )
            # A CARRIED attached stage never fires: its dry mass AND its
            # own tank stock ride every later burn as dead weight (the
            # honest price of keeping, the same book the mass walk carries).
            passive = sum(
                self.stage_structs[j].dry_kg
                + (
                    self.stage_structs[j].propellant_cap_kg
                    if at_full else self.stage_fuel_kg(j)
                )
                for j in range(self.attached_stages)
                if j not in firing
            )
            dv = staged_delta_v_seq_kms(
                sum(self.stage_structs[j].dry_kg for j in firing)
                + passive + hold_kg,
                stock,
                ue_seq,
                fracs,
            )
            return dv if math.isfinite(dv) else None
        fuel_kg = self.fuel_cap_kg if at_full else self.fuel_kg
        if fuel_kg <= 0.0:
            return 0.0
        if not math.isfinite(self.ue_ms):
            return None  # the sail family: no rocket-equation budget
        dv = staged_delta_v_kms(
            self.dry_kg + hold_kg, fuel_kg,
            self.attached_stages, self.ue_ms / 1000.0,
        )
        return dv if math.isfinite(dv) else None

    def _blueprint_twr(self, sim: SimState | None) -> float | None:
        """The liftoff TWR at the craft's CURRENT world (N36): the liftoff
        cluster's thrust over the attached stack's current mass at the
        local g. None off-world (no planet) or where g is 0. The thrust
        basis is the surface tickets' own: the uniform cluster / the
        designed bus stage (the liftoff stage per ascent_burn_basis)."""
        if sim is None or self.state not in ("LANDED", "ORBITING"):
            return None
        if not self.planet_id:
            return None
        try:
            planet = sim.planet(self.planet_id)
        except KeyError:
            return None
        g_ms2 = surface_gravity_ms2(planet)
        if g_ms2 <= 0.0:
            return None
        if self.stage_families:
            # the landing/ascent basis: the DESIGNED bus stage, non-staged
            # (surface_burn_params Q1 semantics -- the liftoff cluster is
            # the bus's own)
            thrust_n = self.stage_thrust_n(self.bus_stage_index)
        else:
            thrust_n = self.thrust_n
        mass_kg = (
            self.dry_kg + self.fuel_kg + max(0.0, self.hold_kg)
        )
        if mass_kg <= 0.0 or thrust_n <= 0.0:
            return None
        return round(thrust_n / (mass_kg * g_ms2), 3)

    def to_view(self, tick: int, sim: SimState) -> dict[str, Any]:
        progress = None
        if self.state == "TRANSIT":
            span = max(1, self.arrival_tick - self.depart_tick)
            progress = min(1.0, max(0.0, (tick - self.depart_tick) / span))
        speed_kms, speed_ref, phase = self._speed_kms(tick, sim)
        in_window_wait = (
            self.state == "TRANSIT" and tick - self.depart_tick < self.wait_ticks
        )
        # §21 p.4: the stranded-episode breakdown (computed ONLY while a
        # vigil is live -- a healthy craft's snapshot pays nothing for it).
        _st_v = (
            sim._orbit_strand_state(self)
            if self.stranded_tick is not None and self.state == "ORBITING"
            else None
        )
        # N43 (V-20, canon §14.9): the cryo drift telemetry -- computed ONLY
        # on a craft with live cryo tanks under the gate (uniform ships and
        # every storable stack pay nothing, gain no key). A TRANSIT craft's
        # drift was debited atomically at departure; its live rate reads the
        # deep-space context (the physically honest "now").
        _cryo_view: dict[str, Any] | None = None
        # N45 (C-No.2, canon §16.5): the LIVE bus node's observation line --
        # additive keys on craft with live cryo slots OR an electric family
        # in the stack (the node's two consumer classes: the cryo parasitic
        # and the burn gate). The uniform golden fleet is neither: no keys,
        # the digest fence holds (canon 16.6).
        _bus_view: dict[str, Any] | None = None
        from vnp_sim.engineering import bus_thermal as _bus_mod
        from vnp_sim.engineering import cryo as _cryo_mod

        _bus_flux = (
            0.0 if self.state == "TRANSIT" else sim._chain_flux(self)
        )
        _has_cryo_slots = bool(_cryo_mod.ship_cryo_slots(self))
        _has_electric_family = (
            self.engine.power_kw > 0.0
            if not self.stage_families
            else any(
                ENGINE_ROSTER.get(fam).power_kw > 0.0
                for fam in self.stage_families[: self.attached_stages]
                if fam in ENGINE_ROSTER
            )
        )
        if _bus_mod.BUS_THERM and (_has_cryo_slots or _has_electric_family):
            _node = _bus_mod.bus_node(self, _bus_flux)
            _bus_view = {
                "bus_temp_c": round(_node.t_bus_k - 273.15, 1),
                "bus_hot": bool(_node.overhot),
                "bus_heat_w": round(_node.heat_w, 1),
            }
        if _cryo_mod.CRYO and _cryo_mod.ship_cryo_slots(self):
            _st_drift = _cryo_mod.ship_drift_state(
                self,
                _bus_flux,
                _bus_mod.bus_k_for(self, _bus_flux) if _bus_mod.BUS_THERM
                else _cryo_mod.T_BUS_K,
            )
            _cryo_view = {
                "rate_kg_day": round(_st_drift["rate_kg_s"] * 86400.0, 3),
                "zbo_w": round(_st_drift["zbo_w"], 1),
                "boiled_kg": round(float(getattr(self, "boiled_kg", 0.0)), 1),
                "lh2_kg": round(_st_drift["lh2_kg"], 1),
                "lox_kg": round(_st_drift["lox_kg"], 1),
            }
        return {
            "id": self.id,
            "state": self.state,
            "star_id": self.star_id,
            "planet_id": self.planet_id,
            "target_planet_id": self.target_planet_id,
            "depart_planet_id": self.depart_planet_id,
            # N24 (TZ-PROBE-BLUEPRINT): the engineering schematic card --
            # unconditional (uniform ships carry the honest legacy block),
            # all masses from the sim ledgers, zero client physics.
            "blueprint": self.blueprint_view(sim),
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
            # Night 23 (subagent D follow-up): the hop count rides the same
            # fleet view -- the EVO-V2 scoring's second observed outcome.
            "hops": self.hops,
            "color": self.color,
            "engine": self.engine_name,
            "stages": self.stages,
            # Э3 additive telemetry: the per-stage stack plan of a DESIGNED
            # ship (uniform ships keep the legacy view byte-identical).
            **({"stage_families": list(self.stage_families)}
               if self.stage_families else {}),
            # B-5 (TZ-CORE-1-VARIANT-B §9 п.6, cycle 6 2026-12-37): the
            # stack's propellant SUBSTANCES -- the sorted distinct kinds of
            # the ATTACHED stages' tanks. Published ONLY on a designed stack
            # (a uniform ship gains NO key: the anchor fleets are uniform,
            # to_view/evolution_report stay byte-identical); a chemical
            # LOX/LH2 pair publishes as its LH2 stage -- the per-slot detail
            # (kind_2/cap_2/live stock_2) lives in the blueprint block N36
            # already publishes. The client prints the substance next to
            # the fuel line of the ship card.
            **(
                {"fuel_kinds": sorted({
                    (st.propellant_kind or "storable")
                    for st in getattr(self, "stage_structs", ())[
                        : max(0, self.attached_stages)
                    ]
                })}
                if self._has_stage_books()
                and getattr(self, "stage_structs", ())
                else {}
            ),
            "stages_attached": self.attached_stages,
            "dry_kg": round(self.dry_kg, 1),
            # Э9: the sail family has no exhaust velocity / an unbounded dv
            # budget (zero propellant) -- non-finite numbers publish as null
            # (JSON safe; finite values keep the exact legacy numbers).
            "exhaust_velocity_kms": _json_kms(self.engine.exhaust_velocity_ms / 1000.0, 1),
            "ue_effective_kms": _json_kms(self.ue_ms / 1000.0, 2),
            "engine_hours": round(self.engine_hours, 2),
            "engine_rated_hours": round(self.engine.rated_burn_s / 3600.0, 1),
            "engine_worn": self.engine_worn_out,
            # PHYS stage 12 (§15): the drive is a cluster of individual
            # modules -- the viewer/pilot see how many still fire. Slice 3:
            # a designed stack's mounted count is the SUM of its stages'
            # clusters (today it printed ONE stage's cluster -- telemetry
            # below the live truth); uniform ships print the same number
            # as before (one stage = the whole mounted cluster).
            "modules_ok": self.alive_module_count(),
            "modules_mounted": (
                sum(
                    s.engines_n
                    for s in getattr(self, "stage_structs", ())[
                        : self.attached_stages
                    ]
                )
                if self._has_stage_books()
                else max(1, self.engines)
            ),
            # Slices 5+6 (§6.5 п.8): the carried prefix count -- designed
            # stacks only (uniform ships gain NO key, byte-identical).
            **(
                {"stages_carried": self._carried_n()}
                if self._has_stage_books() and self._carried_n() > 0
                else {}
            ),
            "tank_leak_pct": round(self.tank_leak_frac * 100.0, 1),
            "leaked_kg": round(self.leaked_kg, 1),
            "bus_wear": round(self.bus_wear, 4),
            "panel_health": round(self.panel_health, 4),
            # TZ-SIM-DEEPENING §21 p.4 (night 40): the STRANDED episode --
            # additive ONLY while the episode lasts (legacy views and every
            # healthy craft stay byte-identical, no key). The FULL §21
            # breakdown (the pilot's WHY: the tickets that cannot close and
            # the one refine could still make) -- the predicate runs ONLY
            # for a live episode, so the healthy snapshot pays nothing.
            **(
                {
                    "stranded": {
                        "since_tick": self.stranded_tick,
                        "deadline_tick": self.stranded_tick
                        + STRAND_GRACE_TICKS,
                        "years_left": round(
                            max(
                                0.0,
                                (
                                    self.stranded_tick
                                    + STRAND_GRACE_TICKS
                                    - tick
                                )
                                / TICKS_PER_YEAR,
                            ),
                            3,
                        ),
                        **(
                            {
                                "landing_kg": (
                                    None
                                    if _st_v["landing_kg"] is None
                                    else round(_st_v["landing_kg"], 1)
                                ),
                                "hop_min_kg": (
                                    None
                                    if _st_v["hop_min_kg"] is None
                                    else round(_st_v["hop_min_kg"], 1)
                                ),
                                "refine_ready_kg": round(
                                    _st_v["refine_ready_kg"], 1
                                ),
                            }
                            if _st_v is not None
                            else {}
                        ),
                    }
                }
                if self.stranded_tick is not None
                and self.state == "ORBITING"
                else {}
            ),
            # PHASE 3-R (TZ-SIM-DEEPENING §13): the reactor blocks' resource
            # -- additive ONLY when the craft books fission blocks (the
            # legacy dicts stay byte-identical). reactor_kw is the ACTUAL
            # fission generation now (degraded + dead blocks excluded).
            **(
                {
                    "reactor_blocks": int(
                        getattr(self.genome, "reactor_blocks", 0) or 0
                    ),
                    "reactor_alive": self.reactor_alive,
                    "reactor_hours": round(self.reactor_hours, 2),
                    "reactor_rated_hours": round(REACTOR_RATED_S / 3600.0, 1),
                    "reactor_kw": round(reactor_supply_w(self) / 1000.0, 1),
                }
                if int(getattr(self.genome, "reactor_blocks", 0) or 0) > 0
                else {}
            ),
            # N43 (V-20): the drift block -- additive ONLY on a cryo craft.
            **(
                {"cryo": _cryo_view}
                if _cryo_view is not None
                else {}
            ),
            # N45 (C-No.2, canon §16.5): the bus line -- additive ONLY on the
            # node's consumer classes (live cryo slots or an electric
            # family in the stack); the uniform golden fleet gains no key.
            # Three self-describing keys: the live temperature, the overheat
            # verdict and the node's own dissipation book (the AI prompt is
            # NOT touched -- the one-time consolidation directive).
            **(
                _bus_view
                if _bus_view is not None
                else {}
            ),
            # PHYS stage 10: the honest CLUSTER thrust (modules x family).
            "thrust_kn": round(self.thrust_n / 1000.0, 1),
            "dv_budget_kms": _json_kms(self.dv_budget_kms(), 1),
            "speed_kms": round(speed_kms, 2),
            "speed_reference": speed_ref,
            "phase": phase,
            "mass_kg": round(self.dry_kg + self.hold_kg + self.fuel_kg, 1),
            "traits": self.genome.traits,
            "tech": tech_level(sim),
        }

    def _speed_kms(self, tick: int, sim: SimState) -> tuple[float, str, str]:
        """Physical speed for the info card, with its reference frame."""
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
            # M7a (night 23): the boost/brake legs fly on the craft's REAL
            # cruise thrust (alive modules, Э9 flux for sails) -- the card no
            # longer reports a healthy single module's acceleration for a
            # degraded cluster; the phase boundary v/a tracks the booked set.
            a = self.cruise_thrust_n / max(
                1.0, self.dry_kg + self.hold_kg + self.fuel_kg
            )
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
        # N31-C (C3-6f): the SAME parking altitude constant the speed card
        # and the tickets share (orbits.ORBIT_ALT_M) -- a second 500 km
        # literal here silently disagreed if the constant ever moved.
        from vnp_sim.universe.orbits import ORBIT_ALT_M

        r_m = (planet.radius_km + ORBIT_ALT_M / 1000.0) * 1000.0
        m_planet = planet_mass_kg(planet)
        v_local_ms = math.sqrt(G_MS2 * m_planet / r_m)
        v_total = math.hypot(v_star_ms, v_local_ms)
        ref = f"orbit of {planet.name}"
        phase = f"v★={v_star_ms / 1000.0:.1f} + v⊕={v_local_ms / 1000.0:.2f} km/s"
        return v_total / 1000.0, ref, phase



class SimState(EconomyMixin, ReproductionMixin, PanelsMixin, FleetMixin):
    """Universe + fleet + lazily-generated per-planet surfaces (decision 16)."""

    scenario_id = "astro-v3"

    def __init__(
        self,
        seed: int,
        size: int = terrain_mod.DEFAULT_WIDTH,
        galaxy_seed: int | None = None,
        galaxy_stars: int | None = None,
        universe: tuple[dict[str, Any], dict[str, tuple[Any, ...]]] | None = None,
    ) -> None:
        self.seed = int(seed)
        self.size = int(size)
        self.tick = 0  # epoch: the first-generation launch (owner directive)
        # N26-C (TZ-SIM-MENU): the universe is built by EXPLICIT parameters
        # when given (overriding the VON_GALAXY_* env, never mutating it);
        # None falls through to the env path exactly as before.
        # GEO-7 (night 65, TZ-PLANETARY-GEOLOGY stage 7): `universe` is the
        # last stop of the same doctrine -- an EXPLICIT (stars, planets_by_star)
        # pair REPLACES the generated universe outright (the scenario
        # experiment worlds of world/geo_scenarios.py: one pinned body per
        # through experiment, the causal generator's own output). It is a
        # construction-time override, never a mutation of any env path or
        # of a live sim; the default None keeps the generated flow
        # byte-identically (no stream, no rng, no behavior change).
        if universe is not None:
            self.stars, self.planets_by_star = universe
        else:
            self.stars, self.planets_by_star = build_universe(
                seed, galaxy_seed=galaxy_seed, galaxy_stars=galaxy_stars
            )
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
        # PHASE 6 completion (universe/minor.py): asteroid belts per star.
        # Astrometry is public; the ledger below is the MUTABLE mass budget
        # the gated skim draws down (mass conservation: the belt loses what
        # the ship gains). Generated BEFORE _build_intel, which publishes
        # the belt astrometry.
        self.minor_bodies: dict[str, tuple[MinorBody, ...]] = (
            generate_minor_bodies(
                RngRegistry(stream_seed(self.seed, "universe")),
                self.planets_by_star,
            )
        )
        self.belt_mass_left: dict[str, float] = {
            b.id: b.mass_kg
            for belts in self.minor_bodies.values()
            for b in belts
        }
        self._intel = self._build_intel()
        # PHASE 10 slice 2 (TZ-SIM-DEEPENING §1): the fleet's ledger of PROVEN
        # technology experiments -- successful world-validated designed builds
        # -- and the per-engine-family maturity of that record. CORE physical
        # state: the technology gate (genome.tech_level) reads it under any
        # backend, because a design build is a physical act whatever pilot
        # proposed it (I-1 intact: the world still decides what is buildable).
        # The AI layer only OBSERVES it (additive, gate-gated blocks).
        self.tech_experiments = 0
        self.engine_maturity: dict[str, int] = {}
        # Э6 (TZ-MULTISTAGE-TECH §4.1.3, PHASE 10-3): per-family ledger of
        # SUCCESSFUL operating burns (landings / ascents / hop departures /
        # corrections the family's engines actually flew -- booked only at
        # burn execution, refusals never book). The operational-experience
        # half of the family's proven practice: the PHASE 10-3 defect-odds
        # input (_family_experience = maturity + service). NOT a gate input
        # at this stage. Pre-Э6 pickles lazily default to an empty ledger
        # (their families read 0 service experience; maturity they carry).
        self.engine_service_record: dict[str, int] = {}
        # PHASE 10-3 item 2 (TZ-SIM-DEEPENING section 14): the fleet's
        # proven-practice ledger of SUCCESSFUL PRODUCTION-CHAIN operations
        # (refine / smelt / fabricate / recycle -- booked ONLY at the
        # success stamps, right where chain_tick is set and the reactor
        # work banks; refusals never record). CORE physical state: the
        # recycling PROCESS gate (production.recycling_proven) reads it
        # under any backend -- running a process is a physical act whatever
        # pilot proposed it (I-1 intact). The AI layer only OBSERVES it
        # (additive keys in tech_progress). Pre-slice pickles lazily
        # default to an empty ledger (nothing was counted before the slice
        # existed -- the honest resume invents no age).
        self.chain_service_record: dict[str, int] = {}
        # Э1 (TZ-MULTISTAGE-TECH §5.2): the fleet's HISTORICAL high-water
        # marks -- every star EVER reached, the deepest generation EVER born.
        # Monotone by construction (note_star_reached / note_generation are
        # the only writers): the technology gate reads this registry, so a
        # fleet's earned credit survives the death or departure of the
        # carriers. A pickle saved before this slice has no attribute --
        # `genome.fleet_milestones` falls back to the living-population scan
        # (the pre-Э1 semantics) and the registry bootstraps itself from the
        # same scan on the first note_* touch, then stays monotone forever.
        self.milestones_high: dict[str, Any] = {"stars": set(), "generations": 1}
        # Э2 (TZ-MULTISTAGE-TECH §4.2): the registry of PROVEN CONFIGURATIONS
        # -- canonical fingerprints (genome.design_fingerprint) of every
        # blueprint the industry has already built successfully. A repeat
        # build of a fingerprint already here is a PRODUCTION RUN: maturity
        # grows, `tech_experiments` does not (the gate can no longer be
        # farmed by serial copies of one blueprint).
        self.proven_designs: set[str] = set()
        # PHASE 6 (observability.py, owner-gated PLANET_FOG): planets whose
        # deposit richness a fleet ship has measured (a visit = a survey,
        # class-B). Grows forever; with the gate closed it stays empty and
        # nothing reads it. _survey_at is the survey EPOCH of each visited
        # world (the sensor suite converges its estimate over time in
        # system -- the sensors' effect, PHASE 6 completion).
        self._surveyed: set[str] = set()
        self._survey_at: dict[str, int] = {}
        # N24 (TZ-COMMS): radio frames IN FLIGHT -- sent, still crossing
        # the light delay. Each entry: {from, to, text, sent_tick,
        # arrive_tick, rate_bps, distance_au}. Delivered (into the
        # receiver's ship inbox) on the first tick >= arrive_tick the loop
        # passes; in warp the loop boundaries are hours, the event carries
        # the TRUE arrive tick. Pre-N24 pickles lazily default to empty
        # (nothing was ever in flight -- the honest resume).
        self.inbound: list[dict[str, Any]] = []

    @classmethod
    def create(
        cls,
        seed: int,
        size: int = terrain_mod.DEFAULT_WIDTH,
        galaxy_seed: int | None = None,
        galaxy_stars: int | None = None,
        universe: tuple[dict[str, Any], dict[str, tuple[Any, ...]]] | None = None,
    ) -> SimState:
        return cls(
            seed,
            size,
            galaxy_seed=galaxy_seed,
            galaxy_stars=galaxy_stars,
            universe=universe,
        )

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
                # PHASE 6 completion: derived planetology, PUBLIC facts.
                # Atmosphere: transit spectroscopy reads it from afar (the
                # SAME retention model the surface renderer paints skies
                # with -- one source of truth). Geology: crater-statistics
                # age class of the seeded world. Neither changes bot
                # behavior (readers are explicit); both feed PHASE 8
                # percepts and the gateway views.
                "atmosphere": p.atmosphere,
                "geology": p.geology,
                # N24 (TZ-UNIVERSE-REALISM): the honest planetology card --
                # measured facts for real bodies (composition/pressure/
                # tectonics/field/moons), the body class for the client's
                # paint and the landing gates. All public astrometry.
                "body_class": p.body_class,
                "landable": p.landable,
                "atmosphere_composition": p.atmosphere_composition,
                "surface_pressure_bar": p.surface_pressure_bar,
                "tectonics": p.tectonics,
                "magnetic_field": p.magnetic_field,
                "moons": list(p.moons),
                "real": p.real,
                "note": p.note,
                # N26 (TZ-UNIVERSE-REALISM): the crust chemistry (public
                # spectroscopy) and the derived telescopic tint. Additive
                # keys -- legacy worlds carry [] / "" and no reader breaks.
                "chemistry": [[name, wt] for name, wt in p.chemistry],
                "tint": p.tint,
            }
            for planets in self.planets_by_star.values()
            for p in planets
        ]
        # PHASE 6 completion (universe/minor.py): belt ASTROMETRY is public
        # (a telescope resolves the band); the skimming interaction itself
        # is owner-gated (SMALL_BODIES).
        belts = [
            {
                "id": b.id,
                "star_id": b.star_id,
                "inner_au": b.inner_au,
                "outer_au": b.outer_au,
                "mass_kg": b.mass_kg,
            }
            for belts_ in self.minor_bodies.values()
            for b in belts_
        ]
        return {"stars": stars, "planets": planets, "belts": belts}

    @property
    def intel(self) -> dict[str, Any]:
        """The 'minimal scouting data' every bot receives at construction.

        PHASE 6 (observability.py, owner-gated PLANET_FOG): with the gate
        open, ``resource_rich`` is visible ONLY for surveyed planets (a
        fleet ship has orbited/landed there); unsurveyed worlds drop the
        key and the bots' readers fall back to the neutral prior 1.0.
        Astrometric facts stay public -- a telescope measures them.

        PHASE 6 completion (sensors with an effect): a survey is not a
        snapshot. The onboard suite maps deposits over TIME in system: the
        reported richness carries a relative error that decays with the
        days since the first survey (deterministic: the error's sign comes
        from the planet's own seeded ephemeris geometry, no draws -- I-3).
        Below SURVEY_EXACT_FRAC the estimate is the exact truth.
        """
        if not PLANET_FOG:
            return self._intel
        planets = []
        for row in self._intel["planets"]:
            if row["id"] in self._surveyed:
                planets.append(self._survey_estimate(row))
                continue
            planets.append(
                {k: v for k, v in row.items() if k != "resource_rich"}
            )
        return {
            "stars": self._intel["stars"],
            "planets": planets,
            "belts": self._intel["belts"],
        }

    def _survey_estimate(self, row: dict[str, Any]) -> dict[str, Any]:
        """The sensor suite's CURRENT richness estimate for one world.

        err(d) = ERR0 x s / (1 + d / TAU); s is a signed geometry factor
        from the planet's own seeded phase and radius (no RNG streams),
        TAU the convergence time constant, ERR0 the first-pass error. When
        the band falls under SURVEY_EXACT_FRAC the exact value is shown.
        """
        true_rich = row["resource_rich"]
        surveyed_tick = self._survey_at.get(row["id"], self.tick)
        days = max(0.0, (self.tick - surveyed_tick) / 1440.0)
        geom = (
            math.sin(row["phase0_rad"] * 7.0 + row["radius_km"] * 0.0001)
            if row.get("phase0_rad") is not None
            else 0.0
        )
        err = (
            SURVEY_ERR0
            * geom
            / (1.0 + days / SURVEY_TAU_DAYS)
        )
        if abs(err) < SURVEY_EXACT_FRAC:
            return row
        out = dict(row)
        out["resource_rich"] = round(max(0.05, true_rich * (1.0 + err)), 3)
        return out

    def _mark_surveyed(self, planet_id: str, ship: Any = None) -> None:
        """PHASE 6: a ship reached the planet -- its deposits are mapped.

        First survey emits PLANET_SURVEYED (telemetry only, gate-conditional
        so the closed-gate event stream stays byte-identical). The survey
        EPOCH starts the sensor suite's convergence clock (PHASE 6
        completion): the reported richness is an estimate that sharpens
        with time in system.
        GEO-5 (night 63): the arriving ship's KNOWLEDGE MAP records the
        world -- its own first-pass estimate (an unverified BELIEF for
        the VKL ledger: the applicability check is the planet-id key;
        the live converging estimate reaches the pilot through the
        world_survey observation block, this is the inheritance record).
        """
        if planet_id in self._surveyed:
            return
        self._surveyed.add(planet_id)
        self._survey_at.setdefault(planet_id, self.tick)
        if PLANET_FOG:
            self._emit("PLANET_SURVEYED", planet_id=planet_id)
        if ship is not None:
            try:
                row = next(
                    r for r in self._intel["planets"] if r["id"] == planet_id
                )
            except StopIteration:
                row = None
            if row is not None:
                from vnp_sim.ai import memory as _mem_mod

                mem = _mem_mod.ensure_memory(ship)
                est_row = self._survey_estimate(row)
                est = est_row.get("resource_rich", row.get("resource_rich"))
                if est is not None:
                    geo = mem.setdefault("geo_worlds", {})
                    geo[planet_id] = {
                        "rich": round(float(est), 3),
                        "tick": int(self.tick),
                    }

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

    def crust_water_wt(self, planet_id: str) -> float | None:
        """The body's H2O crust share (B-3 / V-11) -- None = the body
        carries no measured chemistry (the class-C 1:1 degenerate);
        0.0 = a measured DRY crust (sol-earth/mercury/mars, inner draws).
        The single read the four conversion seams size their batches by."""
        from vnp_sim.world.geochem import water_wt as geochem_water_wt

        return geochem_water_wt(self.planet(planet_id).chemistry)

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

    # --- N43 (V-20 "CRYO DRIFT", canon §14.7/§14.8): the transit geometry ---

    def _star_chord_au(self, a_id: str, b_id: str) -> float:
        """The star-to-star chord in AU (the one geometry home: the same
        ``position_ly`` the intel publishes -- ra/dec/distance spheres,
        light-years; LY_AU is the cryo module's single conversion)."""
        sa = self.stars.get(a_id)
        sb = self.stars.get(b_id)
        if sa is None or sb is None:
            return 0.0
        from vnp_sim.engineering.cryo import LY_AU

        return math.dist(sa.position_ly, sb.position_ly) * LY_AU

    def _hop_transit_drift(self, ship: Ship, parts: dict, tgt: Planet,
                           fuel_dep: float, theta: float) -> tuple:
        """(debits, total_kg, bus_kg, zbo_w_s, cascade): the ATOMIC transit
        drift of one hop candidate -- the ONE quote every consumer reads
        (the V-18 doctrine extended to the drift: menu row == strand
        projection == booking debit).

        The transit seconds are the MENU's own basis (interstellar: the
        booked-set accel over dry+fuel_dep at the family's cruise cap;
        intra: the Hohmann window). The mean flux is the closed form of
        canon §14.7 (chord piecewise / intra orbit product), the ZBO
        interception draws on the reactor book alone (canon §14.8), and the
        per-slot debits split over the craft's own cryo tanks. Uniform
        ships and storable stacks read the empty tuple with exact zeros --
        the early exit that keeps every legacy row bit-identical.

        N46-II (canon §18.4): ``cascade = (deaths_n, zbo_alive_s)`` -- the
        block-death count inside the priced window and the seconds the
        ZBO had live block supply. Legacy scenes read (0, total_s): the
        same one-source helper (``transit_block_deaths``) the cascade
        quote prices with. The dead-tail bus node rides
        ``transit_debits_at_flux(dead_bus_k=...)`` from the SAME
        ``bus_node`` that priced ``bus_k`` -- one node, one book.
        """
        from vnp_sim.engineering import cryo

        if not cryo.CRYO:
            return ((), 0.0, 0.0, 0.0, (0, 0.0))
        if not cryo.ship_cryo_slots(ship):
            return ((), 0.0, 0.0, 0.0, (0, 0.0))
        dep = self._ship_planet(ship)
        if parts["interstellar"]:
            v = hop_cruise_ms(
                parts["dep_star_id"], tgt.star_id, ship.engine_name
            )
            # N51 (V-19, canon 23.1 Ф5): the drift calendar's seconds ride
            # the REAL ignition stack (falling back to the caller's legacy
            # "dry" basis -- the strand projections' hypothetical states).
            # The fallback is evaluated LAZILY: the hand-built travel dicts
            # carry ignition_kg and no "dry" key, and dict.get evaluates its
            # default EAGERLY -- the V-19 sweep's one-expression form raised
            # KeyError on the interstellar travel branch (caught by the N53
            # probe before any test edit; every menu/predicate caller passes
            # the full _hop_candidates parts and never reaches the fallback).
            _ign = parts.get("ignition_kg")
            if _ign is None:
                _ign = parts["dry"] + fuel_dep
            accel = ship.burn_eff_thrust_n(None, theta) / _ign
            total_s = hop_duration_s(parts["dist_m"], v, accel)
            s_dep = self.stars.get(dep.star_id)
            s_tgt = self.stars.get(tgt.star_id)
            mean_flux = cryo.route_mean_flux_w_m2(
                s_dep.luminosity_solar if s_dep else 1.0,
                s_tgt.luminosity_solar if s_tgt else 1.0,
                self._star_chord_au(dep.star_id, tgt.star_id),
                dep.a_au,
                tgt.a_au,
            )
        else:
            total_s = parts["total_s"]
            s_dep = self.stars.get(dep.star_id)
            l_dep = s_dep.luminosity_solar if s_dep else 1.0
            # N44 (C-№5, canon §15.1): the intra-system leg rides the CLOSED
            # linear radius sweep -- <F> = L*S/(a_dep*a_tgt) (the harmonic
            # mean of the transfer's own bounds; at either endpoint it reads
            # the endpoint's own flux). The night-43 degenerate chord window
            # priced the whole leg at the MAX endpoint bound -- the honest
            # CONSERVATIVE direction, now replaced by the honest MEAN the
            # contract always named "the registered C-№5 refinement, never
            # the batch's own shortcut". One point: the menu row, the strand
            # projection and the booking debit all read THIS quote (V-18).
            mean_flux = cryo.intra_mean_flux_w_m2(l_dep, dep.a_au, tgt.a_au)
        # N45 (C-No.2, canon 16.4): the transit prices its parasitic term
        # at the LIVE bus node of the SAME mean flux the MLI term reads
        # -- one book: the menu row == the strand projection == the
        # booking debit (V-18). A fission craft holds the 280 K point
        # through the whole cruise (the reactor feeds the heaters); a
        # farm-only craft rides its cold natural in deep space -- the
        # honest CHEAPER cruise (canon 16.6).
        # N46-II (canon 18.4): the SAME node's t_natural arms the
        # millennia cascade -- the dead tail's bus (after the last block
        # dies the heaters die with it, the bus soaks to its own
        # equilibrium; the deaths themselves come from the one-source
        # helper the quote prices with).
        from vnp_sim.engineering import bus_thermal
        from vnp_sim.engineering.production import reactor_supply_w

        bus_k = bus_thermal.bus_k_for(ship, mean_flux)
        deaths_n46 = cryo.transit_block_deaths(ship, total_s)
        deaths_count_n46 = cryo.transit_block_death_n(ship, total_s)
        if bus_thermal.BUS_THERM:
            dead_bus_k_n46 = bus_thermal.bus_node(
                ship, mean_flux
            ).t_natural_k
        else:
            dead_bus_k_n46 = None
        if not deaths_n46:
            dead_bus_k_n46 = None
        debits, zbo_w_s = cryo.transit_debits_at_flux(
            ship, total_s, mean_flux, reactor_supply_w(ship), bus_k,
            dead_bus_k=dead_bus_k_n46,
        )
        total = sum(kg for _j, _w, _k, kg in debits)
        bus = sum(
            kg for j, _w, _k, kg in debits if j == ship.bus_stage_index
        )
        # N46-II: the cascade info rides the same quote -- the DYING BLOCK
        # COUNT (canon §18.4: "the number of blocks", not the collapsed
        # death-time set -- five fresh blocks read one time and five
        # blocks) and the alive-window seconds (the ZBO had live supply up
        # to the LAST death; no deaths == the whole window).
        if deaths_n46:
            cascade_n46 = (
                deaths_count_n46,
                max(deaths_n46) if deaths_n46 else total_s,
            )
        else:
            cascade_n46 = (0, total_s)
        return (debits, total, bus, zbo_w_s, cascade_n46)

    # ---------------- ships ----------------
    # spawn_ship / spawn_bot_ship / lineage_view moved to universe/
    # reproduction.py (P3-T3, move-don't-rewrite): they arrive with the
    # ReproductionMixin SimState inherits below; bodies verbatim.
    # _age_ship_panels (the dose ledger) moved to universe/panels.py
    # (P3-T3/T4): it arrives with the PanelsMixin.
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
            # N24: a gas/ice giant has no solid surface to generate a map
            # for -- refuse LOUDLY (the caller surfaces the reason to the
            # viewer; a silent empty map is the LESSONS section 8 class).
            if not planet.landable:
                raise ValueError(
                    f"{planet.name}: твёрдой поверхности нет "
                    f"({planet.body_class}) — карта невозможна"
                )
            rngs = RngRegistry(stream_seed(self.seed, f"surface:{planet_id}"))
            from vnp_sim.core import gates as _g

            surface = WorldState(
                rngs,
                terrain_mod.SurfaceParams(
                    radius_km=planet.radius_km,
                    gravity_ms2=planet.gravity_ms2,
                    temp_c=planet.temp_c,
                    age_gyr=planet.age_gyr,
                    resource_rich=planet.resource_rich,
                    landscape=planet.landscape,
                    # N26 (TZ-UNIVERSE-REALISM): the planetology channels --
                    # tectonics drives the terrain synthesis (crater
                    # preservation, ridges, volcanic-plains share), chemistry
                    # drives the palette + deposit scaling, and a KNOWN
                    # atmosphere class (real bodies + seeded worlds carry a
                    # composition fact) outranks the class-C escape model
                    # in the region payload (a 92-bar deck is "thick").
                    # Legacy/unknown bodies (composition "", chemistry ())
                    # pass the defaults -> byte-identical surfaces (the
                    # VON_SOLAR_LEGACY=1 differential).
                    tectonics=planet.tectonics,
                    atmosphere=(
                        planet.atmosphere
                        if planet.atmosphere_composition != ""
                        else None
                    ),
                    chemistry=planet.chemistry,
                    # GEO-8 (night 66, VON_CAUSAL_GEO): the transient
                    # planet reference -- the DERIVED-world seam. Gate
                    # open: the WorldState builds the typed stack (history
                    # -> provinces -> typed deposits) and DERIVES the
                    # P1-T05 grid from it (one geological truth, TZ 57.1).
                    # Gate closed: the legacy generator, byte-identical.
                    planet_ref=(planet if _g.CAUSAL_GEO else None),
                ),
                width=self.size,
                height=max(1, self.size // 2),
                # ENV-1 (TZ-SIM-DEEPENING §7): the weather ledger draws from
                # the registered `env:<planet_id>` stream of the EPISODE seed
                # (independent of the surface stream -- no terrain draw is
                # consumed). Gate closed: the ledger is never built and the
                # weather never exists (byte-identical).
                env_seed=self.seed,
            )
            from vnp_sim.world import weather as weather_mod

            if weather_mod.ENV_STOCH:
                from vnp_sim.universe.catalog import kepler_period_years

                star = self.stars.get(planet.star_id)
                years = kepler_period_years(
                    planet.a_au, star.mass_solar if star else 1.0
                )
                # N26: the hazard PROFILE follows the body's own atmosphere
                # (airless calm / martian thin dust / cloudy thick /
                # venusian permanent deck) -- measured for real bodies,
                # drawn for seeded ones; None keeps the martian-analog
                # default of every legacy world (byte-identical streams).
                surface.set_weather_period(
                    planet_id,
                    years * 365.25,
                    atmosphere=(
                        planet.atmosphere
                        if planet.atmosphere_composition != ""
                        else None
                    ),
                    composition=planet.atmosphere_composition,
                    pressure_bar=planet.surface_pressure_bar,
                )
            # B-3 / V-11 (cycle 4 2026-12-35): the crust's H2O share for
            # the rover's depot plant (state._tick_refuel). None keeps the
            # pre-N26 class-C 1:1 convention for every legacy call shape;
            # a stored float is pure data (no streams, no behavior until
            # a declared-kind synthesis reads it).
            surface.set_crust_water_wt(self.crust_water_wt(planet_id))
            # GEO-6 (night 64): the typed attach. GEO-8 (night 66) promotes
            # it UNCONDITIONAL in the legacy world too: the attach is PURE
            # DATA (geo:<pid>:deposits episode streams, never a surface
            # stream -- the byte-identity is pinned in the ore-deposits
            # battery), and the typed map is the geological TRUTH the
            # representations derive from -- it must exist even where the
            # behavior seams (books) stay gated. The BEHAVIOR stays behind
            # refinery.books_active() (VON_TYPED_MINING or VON_CAUSAL_GEO).
            # The DERIVED world attached its own map at construction.
            if surface._typed_deposits is None:
                surface.set_typed_deposits(self._typed_map_for(planet, surface))
            self.surfaces[planet_id] = surface
            # GEO-10 slice 2 (night 67): the SURVEY CONTEXT WELD -- the
            # seam the runtime verbs document (state.set_survey_context
            # docstring): the sim is the only layer allowed to build the
            # stack (universe -> world is the legal direction), and the
            # attach rides the SAME construction path as the typed map
            # so every surface is survey-capable from birth. PURE
            # DERIVED TRUTH (the geo:<pid>:subsurface episode stream,
            # never a surface stream) attached as pure data: NO behavior
            # until a survey verb is proposed (legacy bots never propose
            # one -- the default corpus is untouched by construction;
            # until an attach the verbs refuse 'no subsurface context'
            # and the world never invents ground, pinned) and NEVER
            # serialized (a save/load replays it from the seed at the
            # next attach, exactly like the typed map). Placed AFTER the
            # surfaces[] assignment: subsurface_for -> get_surface must
            # find the cached surface, not recurse into construction.
            from vnp_sim.world import sampling as _sampling

            _h, _pm, _tmap = self._geo_stack_for(planet, surface)
            surface.set_survey_context(
                _sampling.SurveyContext.from_stack(
                    self.subsurface_for(planet_id), _pm
                )
            )
        return self.surfaces[planet_id]

    def _typed_map_for(self, planet, surface):
        """GEO-6 (gated): the body's typed deposit map, cached per process.

        history + provinces + the typed deposits all derive from the
        EPISODE seed's ``geo:`` streams (deterministic in (id, seed)), so
        the map is pure truth data: built once per planet on first need,
        rebuilt identically after any load. The province partition reads
        the arrays of the JUST-BUILT surface (heights/mare/terrain/
        craters -- the exact inputs the night-60 convention pinned; the
        surface is NOT regenerated and no surface stream is consumed).
        GEO-9 (night 66): delegates to the full geological stack cache
        (_geo_stack_for) -- the history/provinces pair is the shared
        truth the subsurface model (world/subsurface.py) and every
        later GEO-10..12 consumer reads.
        """
        return self._geo_stack_for(planet, surface)[2]

    def _geo_stack_for(self, planet, surface):
        """GEO-9 (night 66): the body's full geological truth stack.

        ``(history, provinces, typed_map)`` cached per process -- pure
        data derived from the EPISODE seed's geo: streams + the surface
        arrays, deterministic in (planet, seed), rebuilt identically
        after any load. The DERIVED world (VON_CAUSAL_GEO) built the
        same stack at construction (state.py); this cache is the
        process-level single source for the layer consumers
        (world/subsurface.py, the GEO-10 survey ops, the GEO-12
        deep-mining extension).
        """
        cache: dict = getattr(self, "_geo_stacks", None) or {}
        self._geo_stacks = cache
        pid = planet.id
        if pid not in cache:
            from vnp_sim.world import geology as geo_mod
            from vnp_sim.world import ore_deposits as od

            h = geo_mod.geological_history(planet, self.seed)
            pm = geo_mod.partition_provinces(
                planet,
                h,
                heights_km=surface.heights,
                mare=surface.mare,
                terrain_classes=surface.terrain,
                episode_seed=self.seed,
                craters=tuple(surface.craters),
            )
            cache[pid] = (h, pm, od.generate_typed_deposits(
                planet, h, pm, episode_seed=self.seed
            ))
        return cache[pid]

    def subsurface_for(self, planet_id: str):
        """GEO-9 (night 66): the body's stratigraphic subsurface model.

        One column per geological province (world/subsurface.py --
        the lithological layer stack with the physical properties the
        GEO-10 drilling/lab ops and the GEO-12 deep-mining extension
        consume). Pure derived truth, cached per process, deterministic
        in (planet, seed); NEVER serialized (rebuilt from the seed).
        """
        cache: dict = getattr(self, "_subsurfaces", None) or {}
        self._subsurfaces = cache
        if planet_id not in cache:
            from vnp_sim.world import subsurface as ss_mod

            planet = self.planet(planet_id)
            surface = self.get_surface(planet_id)
            h, pm, _tmap = self._geo_stack_for(planet, surface)
            cache[planet_id] = ss_mod.build_subsurface(
                planet, h, pm, episode_seed=self.seed
            )
        return cache[planet_id]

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

    def _giant_exit_fuel(
        self, ship: Ship, giant: Planet, final_mass: float
    ) -> float | None:
        """The anti-stranding reserve for a NON-LANDABLE target (N24).

        The cheapest Hohmann from the giant's orbit to a landable world of
        the SAME star, priced with the craft's own stack at the giant's
        flux (the same staged inverse every intra-system hop uses). None
        when the star system has no landable world at all.
        """
        candidates = [
            q for q in self.planets_by_star[giant.star_id] if q.landable
        ]
        if not candidates:
            return None
        mu = star_mu(self.stars[giant.star_id])
        t_star = self.stars.get(giant.star_id)
        from vnp_sim.engineering.fleet_design import local_flux_w_m2

        theta_exit = self._burn_throttle_at(
            ship,
            ship.bus_stage_index,
            local_flux_w_m2(
                t_star.luminosity_solar if t_star else 1.0, giant.a_au
            ),
        )
        best: float | None = None
        for q in candidates:
            dv_ms, _t = hohmann(giant.a_au, q.a_au, mu)
            # N42 (V-18, canon 12.4): the giant-exit reserve reads THE ONE
            # BOOK (the deficit fixed point included). N51 (V-19, canon
            # 23.1 Ф4 -- the corner-collapse lemma): the THRESHOLD is the
            # minimal-load book: pool_load rides and burns to the end
            # mass, so the honest ignition form from the LOADED corner
            # (final_mass + pool_load) returns exactly pool_load when the
            # full set books (the bisection root and the load-form agree
            # at the corner), and the deficit's survivor price when a
            # stage drops -- never the meaningless "fly quote from an
            # empty tank" the raw m0-form would give. A candidate no
            # subset can book has no honest price and leaves the floor to
            # the survivors.
            pool_load = ship.staged_fuel(final_mass, dv_ms)
            if math.isinf(pool_load):
                continue
            booking = ship.book_cluster_burn(
                final_mass + pool_load, dv_ms, theta_exit
            )
            if booking is None:
                continue
            fuel = booking[1]
            if best is None or fuel < best:
                best = fuel
        return best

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
        # Э8 -> PHASE 3-T: the departure burn of an electric craft pays its kW
        # BEFORE anything is priced (the array at the departure world's flux
        # -- the honest first answer, like the TWR refusals below). A zero
        # supply refuses outright; a partial supply throttles the booked
        # electric thrust (the reserve and the executions below scale).
        theta = self._burn_throttle(ship, None)
        if theta <= 0.0:
            return self._fail(ship, "insufficient_power")
        # N45 (C-No.2, canon 16.3): the departure's burn-window thermal
        # gate -- the whole attached cluster fires, and a firing set whose
        # waste rides the bus past the radiator rating (333.15 K, the
        # bank's own 60 C temp_max) refuses BEFORE any fuel is priced
        # (the same class as the TWR refusals below). An all-chemical/NTR
        # cluster reads waste exactly 0.0: the demand-zero fast path keeps
        # every legacy departure bit-identical under any gate state.
        from vnp_sim.engineering import bus_thermal

        if bus_thermal.burn_overhot(
            ship, None, theta, self._chain_flux(ship)
        ):
            return self._fail(ship, "bus_overtemp")
        final_mass = ship.dry_kg + ship.hold_kg
        # N51 (V-19, canon 23.1): the REAL ignition stack -- the whole tank
        # rides (firing and non-firing stages alike); every FLY booking,
        # the calendar accel and the drift seconds read THIS mass. The
        # reserve thresholds below keep the load-form basis (final_mass).
        ignition_mass = final_mass + ship.fuel_kg
        # A trip must leave the ship able to DEORBIT at the destination, not
        # just to reach it: a probe that arrives in orbit with no landing fuel
        # is stranded (it can mine nothing and can neither build nor leave).
        # PHYS stage 10: the landing reserve is the HONEST descent ticket at
        # the TARGET world (its gravity, the ship's cluster thrust). A craft
        # that physically cannot land there refuses the hop before burning
        # anything -- honest, instead of stranding it in a new orbit.
        # PHASE 3-T: the reserve is priced at the throttle the craft will
        # actually fly at the target (its clear-sky supply -- the REAL
        # landing re-checks at the deploy gate with the local weather); a
        # zero supply there refuses the hop honestly (landing_impossible).
        from vnp_sim.engineering.fleet_design import local_flux_w_m2

        t_star = self.stars.get(target.star_id)
        # CORE-1 variant A (§16 п.8): the reserve prices the LANDING burn,
        # which fires the BUS stage -- its throttle reads the BUS stage's own
        # electric demand (a power-starved ion cruise stage does not gate a
        # chemical landing). Uniform craft: the demand is index-independent
        # (bit-identical).
        theta_land = self._burn_throttle_at(
            ship,
            ship.bus_stage_index,
            local_flux_w_m2(
                t_star.luminosity_solar if t_star else 1.0, target.a_au
            ),
        )
        # N23-2 (night 23): the reserve is priced by the SAME basis the
        # deploy gate actually flies (Q1 semantics, surface_burn_params):
        # the BUS stage's ue, the BUS stage's thrust, NON-staged (stages=1)
        # on the full attached stack. The old code priced the descent with
        # the stage-0 CRUISE ue and the FIRING stage count -- an ion-cruise
        # designed stack priced its own landing at the ion's ue, and a
        # sail-cruise stack at ue=inf priced it at ZERO fuel, exactly the
        # stranding the reserve exists to prevent. Uniform craft without
        # shedding: surface_burn_params is the legacy triple bit-identically.
        if target.landable:
            ue_land, thrust_land, stages_land = ship.surface_burn_params()
            reserve_thrust = thrust_land
            if theta_land < 1.0 and ship.stage_family_electric(
                ship.bus_stage_index
            ):
                reserve_thrust *= theta_land
            landing_ticket = surface_burn_ticket(
                final_mass,
                low_orbit_speed_ms(target),
                reserve_thrust,
                surface_gravity_ms2(target),
                ue_land,
                stages_land,
                phase="landing",
            )
            if landing_ticket is None:
                return self._fail(ship, "landing_impossible")
            landing_fuel = landing_ticket[1]
        else:
            # N24 (TZ-UNIVERSE-REALISM section 2): a gas/ice giant has no
            # solid surface -- there IS no landing ticket. The anti-stranding
            # reserve becomes the honest EXIT ticket: the Hohmann from the
            # giant's orbit to the NEAREST landable world of the same star
            # (a giant's orbit mines nothing; a probe that can still reach
            # a mineable world is not stranded). A giant-only system has
            # no such world: the hop refuses honestly.
            landing_fuel = self._giant_exit_fuel(ship, target, final_mass)
            if landing_fuel is None:
                return self._fail(ship, "no_landable_world_in_system")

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
            # CORE-1 variant A (§16 п.7): the whole-cluster burn prices its
            # propellant by the FLOW MIXTURE of the firing set (uniform craft:
            # ue_eff is ue_ms bit-identically; the all-electric set is
            # theta-invariant -- theta cancels).
            # CORE-1 variant B / B-2: the booking runs over the LIVE tanks --
            # a stage whose tank cannot cover its flow share drops out of
            # the set (its theta_j is 0) and the ticket RE-PRICES on the
            # survivors; no bookable subset refuses the hop (not_enough_fuel).
            # Uniform craft: the booking IS the legacy expression pair
            # byte-identically (book_cluster_burn's uniform branch).
            booking = ship.book_cluster_burn(ignition_mass, dv_ms, theta)
            if booking is None:
                return self._fail(ship, "not_enough_fuel")
            fire, fuel_req, _ue_eff_dep, thrust_eff_dep, draw_demand_w = booking
            # PHYS stage 12 (§15): a leaking seal passes extra propellant on
            # every burn -- the departure surcharge AND the honest landing
            # reserve (the arrival descent leaks too) ride in the tank.
            leak_dep = self._leak_kg(ship, fuel_req)
            leak_land = self._leak_kg(ship, landing_fuel)
            # N43 (V-20, canon §14.8): the ATOMIC transit drift quote -- the
            # same closed form the menu row and the strand projection
            # published for this candidate (price == debit == execution).
            # Uniform craft and storable stacks read exact zeros: the early
            # exit keeps every legacy check bit-identical.
            _dr_debits, drift_kg, bus_drift_kg, zbo_w_s, _casc_n46 = self._hop_transit_drift(
                ship,
                {
                    "interstellar": False,
                    "total_s": wait_ticks * TICK_SECONDS + t_h_s,
                    "ignition_kg": ignition_mass,
                    "dep_star_id": dep.star_id,
                    "dist_m": 0.0,
                },
                target,
                fuel_req,
                theta,
            )
            if ship.fuel_kg + 1e-9 < (
                fuel_req + leak_dep + landing_fuel + leak_land + drift_kg
            ):
                # PHASE 4 completion (universe/assists.py, owner-gated
                # GRAV_ASSISTS): a refused OUTBOUND hop gets one honest
                # second chance -- a gravity-assist route whose departure
                # burn is cheaper (the flyby pump supplies the energy gap at
                # a close pass of the heaviest body between the orbits). No
                # feasible route -> the original refusal stands.
                if navigation.GRAV_ASSISTS and target.a_au > dep.a_au:
                    route = self._plan_assist_route(dep, target)
                    if route is not None:
                        # CORE-1 variant A/B-2: the assist ticket prices by
                        # the same live-tank booking at the same theta.
                        fb_booking = ship.book_cluster_burn(
                            ignition_mass, route.dv_total_ms, theta
                        )
                        if fb_booking is not None:
                            fire_fb, fuel_fb, _ue_fb, _th_fb, _dm_fb = fb_booking
                            leak_fb = self._leak_kg(ship, fuel_fb)
                            if (
                                ship.fuel_kg + 1e-9 >= fuel_fb + leak_fb
                                + landing_fuel + leak_land
                                and ship.bus_reserve_shortage_kg(
                                    fire_fb, theta, fuel_fb, leak_fb,
                                    landing_fuel, leak_land,
                                ) <= 0.0
                            ):
                                return self._book_assist_transit(
                                    ship, dep, target, route, wait_ticks,
                                    fb_booking, landing_fuel, leak_land,
                                )
                return self._fail(ship, "not_enough_fuel")
            # B-2: the landing/exit reserve physically rides the BUS tank
            # from departure (the landing fires the bus, Q1; no cross-feed
            # exists to top it up mid-flight) -- a rich auxiliary tank
            # cannot cover a poor bus (the independence rule). Uniform: the
            # pool check above already decided.
            if ship.bus_reserve_shortage_kg(
                fire, theta, fuel_req, leak_dep, landing_fuel, leak_land,
                bus_drift_kg,
            ) > 0.0:
                return self._fail(ship, "not_enough_fuel")
            total_s = wait_ticks * TICK_SECONDS + t_h_s
            duration_ticks = max(1, int(total_s / TICK_SECONDS))
            # N51 (V-19): the duration's m0 -- captured BEFORE the draw
            # (the stack the ticket priced: dry + hold + the whole tank).
            _ign_dep = ship.dry_kg + ship.hold_kg + ship.fuel_kg
            ship.draw_cluster_fuel(fire, theta, fuel_req)
            # PHYS stage 3: the departure burn runs on the ship's own drive.
            # PHASE 3-T -> CORE-1 variant A (§16 п.6) -> B-2: the burn books
            # the BOOKED SET's thrust F_eff over the deficit-filtered firing
            # subset (dropped stages contributed no thrust, bank no hours,
            # draw no bus power). Uniform craft: the legacy cluster booking
            # bit-identically.
            # V-8b (§18): the SET demand is read AT IGNITION (the 3-R
            # discipline) and the burn books theta x demand x t from the
            # shared bus -- the same numbers the departure event publishes
            # (burn_power_kw = theta*demand).
            t_dep = ship.burn_time_s(
                dv_ms,
                fuel_req,
                thrust_eff_dep,
                fire=fire,
                ignition_mass_kg=_ign_dep,
            )
            ship.book_burn_draw(theta, draw_demand_w, t_dep)
            self._note_engine_service(ship)  # Э6: the hop flew (no refusal)
            # PHASE 4 (navigation.py): the burn EXECUTES with a class-B error
            # (owner-gated; no draw while NAV_UNCERTAINTY is False). The
            # ticket stays priced as planned -- the residual surfaces at
            # arrival as a correction the ship pays from its own tank.
            ship.nav_burn_no += 1
            ship.nav_eps = navigation.draw_burn_error(self.seed, ship.id,
                                                      ship.nav_burn_no)
            ship.nav_dv_ms = dv_ms if ship.nav_eps else 0.0
            # B-8 (TZ-CORE-1-VARIANT-B §12 п.3, night 38): the hop used to
            # pass the scalar THETA as the leak `shares` -- a float is not
            # iterable, so a DESIGNED+leaky craft TypeError'd on every hop
            # and stood grounded on BOT_ERROR (the latent crash the slice
            # closes). The split is the FIRING SET's flow shares -- the SAME
            # tuple draw_cluster_fuel split this very burn by (or None for
            # the uniform 1/n fallback).
            leak = self._charge_leak(
                ship, fuel_req, fire, ship.cluster_flow_shares(fire, theta)
            )
            # N43 (V-20, canon §14.8): the tanks vent the transit's boil-off
            # ATOMICALLY at departure -- the impulsive doctrine of the burn
            # class, one book with the menu's own quote. Uniform: the empty
            # debits tuple no-ops exactly. N46-II: the SAME window ages the
            # reactor blocks (the cascade's own bank, canon §18.4).
            self._debit_cryo_drift(
                ship, _dr_debits, zbo_w_s,
                transit_s=wait_ticks * TICK_SECONDS + t_h_s,
            )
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
                # N43 (V-20): the transit's atomic boil-off rides the
                # departure telemetry -- additive-only (a cryo craft's
                # number; uniform craft keep the exact legacy key set).
                **(
                    {"boiled_transit_kg": round(drift_kg, 1)}
                    if drift_kg > 0.0
                    else {}
                ),
                # Э8 -> 3-T -> N42 (V-18, canon 12.1): the departure publishes
                # the kW the BOOKING drew at ignition -- the firing set's own
                # demand (a deficit-dropped stage drew nothing; a module that
                # failed MID-BURN still drew its power for the hours it
                # lived -- re-reading post-burn aliveness would hide the
                # draw). Uniform craft: draw_demand_w IS
                # electric_burn_demand_w(None) bit-identically (the booking's
                # uniform branch) -- the anchors keep their telemetry.
                **(
                    {
                        "burn_power_kw": round(
                            draw_demand_w * theta / 1000.0, 1
                        ),
                        "throttle": round(theta, 3),
                    }
                    if draw_demand_w > 0.0 and theta < 1.0
                    else (
                        {
                            "burn_power_kw": round(draw_demand_w / 1000.0, 1)
                        }
                        if draw_demand_w > 0.0
                        else {}
                    )
                ),
            )
            return True

        # --- Interstellar: boost-cruise-brake; the cruise speed is the
        # family cap (DERIVED from the staged Tsiolkovsky budget, see
        # CRUISE_CAP_MS), and the boost/brake legs run at the real cluster
        # acceleration -- no invented "1 g / 0.2 c" shortcuts.
        from_pos = self.planet_pos_au(dep)
        to_pos = self.planet_pos_au(target)
        dist_m = math.dist(from_pos, to_pos) * AU_M
        v = hop_cruise_ms(dep.star_id, target.star_id, ship.engine_name)
        dv = 2.0 * v
        # PHYS stage 4: interstellar ticket priced by the staged inverse too
        # (see the intra-system branch); the landing reserve below stays on
        # the non-staged equation, which is conservative for the bus.
        # CORE-1 variant A (§16 п.7) -> B-2: the live-tank booking -- the
        # deficit rule drops fuel-short stages, the ticket re-prices on the
        # survivors; uniform craft: the legacy expressions bit-identically.
        booking = ship.book_cluster_burn(ignition_mass, dv, theta)
        if booking is None:
            return self._fail(ship, "not_enough_fuel")
        fire, fuel_req, _ue_dep, thrust_eff_dep, draw_demand_w = booking
        # PHYS stage 12 (§15): the leak surcharge rides with the ticket and
        # the landing reserve, exactly like the intra-system branch.
        leak_dep = self._leak_kg(ship, fuel_req)
        leak_land = self._leak_kg(ship, landing_fuel)
        # N23-1 (night 23): the calendar acceleration is the SAME booked
        # thrust the engine-hours ledger banks -- the firing SET's F_eff
        # over the deficit-filtered subset (uniform craft: the whole ALIVE
        # cluster, the exact legacy number). The old calendar priced the
        # boost leg on ONE module's thrust while the same burn's hours
        # banked the cluster: a 2-module ship dated its own arrival 2x late
        # (calendar, menu and books disagreed with each other). Sails: the
        # set thrust already carries the departure-station flux.
        # N51 (V-19, canon 23.1 Ф5): the calendar acceleration reads the
        # REAL ignition stack (the whole tank rides the boost).
        accel = thrust_eff_dep / ignition_mass
        total_s = hop_duration_s(dist_m, v, accel)
        # N43 (V-20, canon §14.8): the ATOMIC transit drift quote for THIS
        # booking's own calendar -- the same closed form the menu row and
        # the strand projection published (price == debit == execution).
        # Uniform craft and storable stacks read exact zeros.
        _dr_debits, drift_kg, bus_drift_kg, zbo_w_s, _casc_n46 = self._hop_transit_drift(
            ship,
            {
                "interstellar": True,
                "total_s": 0.0,
                "ignition_kg": ignition_mass,
                "dep_star_id": dep.star_id,
                "dist_m": dist_m,
            },
            target,
            fuel_req,
            theta,
        )
        if ship.fuel_kg + 1e-9 < (
            fuel_req + leak_dep + landing_fuel + leak_land + drift_kg
        ):
            return self._fail(ship, "not_enough_fuel")
        # B-2: the landing/exit reserve rides the BUS tank (see the intra
        # branch). Uniform: the pool check above already decided. N43: the
        # bus tank's own drift share is projected off it (canon §14.8).
        if ship.bus_reserve_shortage_kg(
            fire, theta, fuel_req, leak_dep, landing_fuel, leak_land,
            bus_drift_kg,
        ) > 0.0:
            return self._fail(ship, "not_enough_fuel")
        duration_ticks = max(1, int(total_s / TICK_SECONDS))
        _ign_inter = ship.dry_kg + ship.hold_kg + ship.fuel_kg
        ship.draw_cluster_fuel(fire, theta, fuel_req)
        # PHYS stage 3: boost + brake both run this drive (dv = out and back).
        # PHASE 3-T -> CORE-1 variant A (§16 п.6) -> B-2: the booked thrust,
        # hours and power draw all read the SAME deficit-filtered subset.
        # V-8b (§18): the SET demand at ignition; the draw books
        # theta x demand x t (the honest boost+brake bus load).
        t_dep = ship.burn_time_s(
            dv,
            fuel_req,
            thrust_eff_dep,
            fire=fire,
            ignition_mass_kg=_ign_inter,
        )
        ship.book_burn_draw(theta, draw_demand_w, t_dep)
        self._note_engine_service(ship)  # Э6: the interstellar hop flew
        # B-8 (TZ §12 п.3): the flow-shares split (the theta-as-shares
        # TypeError the slice closes -- see the intra-system branch).
        leak = self._charge_leak(
            ship, fuel_req, fire, ship.cluster_flow_shares(fire, theta)
        )
        # N43 (V-20, canon §14.8): the tanks vent the cruise's boil-off
        # ATOMICALLY at departure -- one book with the menu's own quote.
        # Uniform: the empty debits tuple no-ops exactly. N46-II: the SAME
        # window ages the reactor blocks (the cascade's own bank).
        self._debit_cryo_drift(
            ship, _dr_debits, zbo_w_s, transit_s=total_s
        )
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
            # N43 (V-20): the cruise's atomic boil-off rides the departure
            # telemetry -- additive-only (a cryo craft's number; uniform
            # craft keep the exact legacy key set).
            **(
                {"boiled_transit_kg": round(drift_kg, 1)}
                if drift_kg > 0.0
                else {}
            ),
        )
        return True

    def _plan_assist_route(self, dep: Planet, target: Planet) -> FlybyRoute | None:
        """PHASE 4 completion: the assist body is the heaviest planet strictly
        between the two orbits (deterministic: descending mass). Pure orbital
        geometry -- no draws, no wall clock (I-3/I-5)."""
        mu = star_mu(self.stars[dep.star_id])
        candidates = [
            p for p in self.planets_by_star[dep.star_id]
            if dep.a_au < p.a_au < target.a_au
        ]
        for p in sorted(candidates, key=lambda q: -planet_mass_kg(q)):
            route = plan_flyby_route(
                dep.a_au,
                target.a_au,
                p.a_au,
                p.id,
                p.radius_km * 1000.0,
                mu,
                G_MS2 * planet_mass_kg(p),
            )
            if route is not None:
                return route  # heaviest feasible assist wins
        return None

    def _book_assist_transit(
        self,
        ship: Ship,
        dep: Planet,
        target: Planet,
        route: FlybyRoute,
        wait_ticks: int,
        booking: tuple[tuple[int, ...], float, float, float, float],
        landing_fuel: float,
        leak_land: float,
    ) -> bool:
        """Book the gravity-assist hop (PHASE 4 completion, owner-gated).

        Same honest books as the direct ticket: the staged inverse prices the
        WHOLE ticket dv (the pump gain is gravity's work -- the ship burns
        only its own departure dv onto E0 plus the unchanged capture burn),
        the leak surcharge rides with the ticket, the landing reserve stays
        in the tank, the drive banks its motoseconds. B-2: `booking` is the
        caller's live-tank booking (fire, fuel_req, ue, thrust, demand) --
        the debit, the hours, the power draw and the leak split all read
        the SAME deficit-filtered subset (uniform: the legacy numbers
        bit-identically). The class-B burn-error draw (NAV_UNCERTAINTY)
        applies to the executed burn exactly like the direct ticket's, and
        the arrival correction still happens at the arrival apsis
        (fleet._arrive). The flyby is scheduled as a non-cancellable
        telemetry horizon (SHIP_FLYBY, §6.3) -- gravity cannot be cancelled.
        """
        fire, fuel_req, _ue_fb, thrust_eff_dep, draw_demand_w = booking
        total_s = wait_ticks * TICK_SECONDS + route.t_leg1_s + route.t_leg2_s
        # N43 (V-20, canon §14.8): the assist legs boil the same tanks --
        # the intra-system closed form over THIS calendar. The caller's
        # cheap pre-check is drift-blind by design; THIS booking's own gate
        # carries the honest price (the wallet cannot disagree with the
        # booking that actually debits). Uniform: exact zeros.
        _dr_debits, drift_kg, bus_drift_kg, zbo_w_s, _casc_n46 = self._hop_transit_drift(
            ship,
            {
                "interstellar": False,
                "total_s": total_s,
                "dry": ship.dry_kg + ship.hold_kg,
                # N51 (V-19, Ф5): the assist calendar rides the REAL
                # ignition stack (the booking's own basis).
                "ignition_kg": ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                "dep_star_id": dep.star_id,
                "dist_m": 0.0,
            },
            target,
            fuel_req,
            theta_a := self._burn_throttle(ship, None),
        )
        if ship.fuel_kg + 1e-9 < (
            fuel_req + self._leak_kg(ship, fuel_req) + landing_fuel
            + leak_land + drift_kg
        ):
            return self._fail(ship, "not_enough_fuel")
        if ship.bus_reserve_shortage_kg(
            fire, theta_a, fuel_req, self._leak_kg(ship, fuel_req),
            landing_fuel, leak_land, bus_drift_kg,
        ) > 0.0:
            return self._fail(ship, "not_enough_fuel")
        duration_ticks = max(2, int(total_s / TICK_SECONDS))
        flyby_tick = self.tick + wait_ticks + max(
            1, int(route.t_leg1_s / TICK_SECONDS)
        )
        flyby_tick = min(flyby_tick, self.tick + duration_ticks - 1)
        # PHYS stage 3: the departure burn onto E0 runs on the ship's drive.
        # PHASE 3-T: the throttled electric booking banks the REAL duration
        # (theta recomputed at the same station -- the same deterministic
        # value the travel gate used). B-2: thrust/hours/demand read the
        # booking's subset.
        theta_a = self._burn_throttle(ship, None)
        # N59 (canon §27.1): the hours' mass basis is captured BEFORE the
        # draw -- the ignition stack the assist ticket priced (the None
        # default read the POST-DRAW tank and under-banked the flyby burn's
        # hours; measured on the earth->saturn jupiter-assist route:
        # 1391.62 s instead of 1641.5 s, -15.2%). The other five burn
        # classes already pass the explicit ignition mass (V-19).
        _ign_assist = ship.dry_kg + ship.hold_kg + ship.fuel_kg
        ship.draw_cluster_fuel(fire, theta_a, fuel_req)
        t_dep = ship.burn_time_s(
            route.dv_total_ms,
            fuel_req,
            thrust_eff_dep,
            fire=fire,
            ignition_mass_kg=_ign_assist,
        )
        ship.book_burn_draw(theta_a, draw_demand_w, t_dep)
        self._note_engine_service(ship)  # Э6: the assist hop flew
        ship.nav_burn_no += 1
        ship.nav_eps = navigation.draw_burn_error(
            self.seed, ship.id, ship.nav_burn_no
        )
        ship.nav_dv_ms = route.dv_total_ms if ship.nav_eps else 0.0
        # B-8 (TZ §12 п.3): the flow-shares split (the theta-as-shares
        # TypeError the slice closes -- see the intra-system branch).
        leak = self._charge_leak(
            ship, fuel_req, fire, ship.cluster_flow_shares(fire, theta_a)
        )
        # N43 (V-20): the assist legs' boil-off vents atomically here --
        # the same one book as the direct tickets (canon §14.8). N46-II:
        # the SAME window ages the reactor blocks (the cascade's bank).
        self._debit_cryo_drift(
            ship, _dr_debits, zbo_w_s, transit_s=total_s
        )
        self._announce_module_failures(ship)
        ship.state = "TRANSIT"
        ship.depart_planet_id = dep.id
        ship.target_planet_id = target.id
        ship.depart_tick = self.tick
        ship.wait_ticks = wait_ticks
        ship.arrival_tick = self.tick + duration_ticks
        ship.flyby_tick = flyby_tick
        ship.flyby_assist_id = route.assist_id
        ship.flyby_pump_dv_ms = route.pump_dv_ms
        ship.flyby_done = False
        self.scheduler.schedule(
            flyby_tick,
            priority=10,
            source="universe:transit",
            kind=SHIP_FLYBY,
            params={"ship_id": ship.id},
            cancellable=False,
        )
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
            ship_id=ship.id,
            from_planet=dep.id,
            to_planet=target.id,
            duration_years=round(total_s / YEAR_S, 4),
            duration_days=round(total_s / 86400.0, 2),
            window_wait_days=round(wait_ticks * TICK_SECONDS / 86400.0, 1),
            dv_kms=round(route.dv_total_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
            leaked_kg=round(leak, 1),
            transfer="hohmann+flyby",
            # Э8: the departure's kW, published only for electric burns
            # (additive field, absent for power_kw=0 families).
            **(
                {
                    "burn_power_kw": round(
                        ship.electric_burn_demand_w(None) / 1000.0, 1
                    )
                }
                if ship.electric_burn_demand_w(None) > 0.0
                else {}
            ),
            assist_id=route.assist_id,
            assist_saving_kms=round(route.saving_ms / 1000.0, 2),
            assist_v_inf_kms=round(route.v_inf_ms / 1000.0, 2),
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
        if not unit.alive:
            # H1 (night 23): the departure soak can kill a rover whose power
            # part was already at the edge (_apply_wear -> _die on a critical
            # crossing). Death is final (I-2): the body never boards the
            # flight; the surface events (UNIT_DIED / WRECK_CREATED) must
            # still reach the corpus (the drain pattern from _drone_arrive)
            # -- export_unit would raise on a dead unit and kill the run.
            self.pending.extend(surface.drain_pending())
            self._emit(
                "ACTION_FAILED", unit_id=unit_id, reason="drone_lost_on_departure"
            )
            return False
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
            # N24: a rover hops between SURFACES; a gas/ice giant has none.
            if not p.landable:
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

    def spawn_drone(
        self, planet_id: str, drop_tanks: int = 0, zbo_coolers: int = 0
    ) -> Any:
        """A standalone research drone with a globally unique id (DRONE-F).

        Surface-level `u-NNN` ids can collide across planets; a drone that
        flies must be unique in the whole sim, hence the sim-level counter.
        PHYS stage 9 (spec §7): `drop_tanks` (0..DROP_TANK_MAX) attaches
        jettisonable propellant modules for long hops -- the shells enter the
        craft's bookable dry mass right here (no mass out of nothing).
        N46 (canon §17.3): `zbo_coolers` books the DESIGNED 20-K ZBO block
        inside the same pinned frame budget (0 = the legacy passive-vent
        craft of canon §15.3; the count clamps to DRONE_ZBO_MAX).
        """
        surface = self.get_surface(planet_id)
        self._drone_counter += 1
        uid = f"drone-{self._drone_counter:03d}"
        n = max(0, min(DROP_TANK_MAX, int(drop_tanks)))
        unit = surface.spawn_unit(
            unit_id=uid,
            body_mass_kg=BODY_MASS_KG + n * DROP_TANK_SHELL_KG,
            drop_tanks=n,
            zbo_coolers=zbo_coolers,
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

    # deploy / recall / jettison / module failures / leak ledger / refit /
    # fleet mortality / bench acceptance moved to universe/fleet.py
    # (P3-T5, move-don't-rewrite): they arrive with the FleetMixin that
    # SimState inherits below; bodies verbatim.
    # ---------------- bot runner (external pilots are untrusted code) -------
    def _hop_candidates(self, ship: Ship):
        """TZ-SIM-DEEPENING §21 p.1 (night 40): ONE pricing walk shared by the
        hop menu (reachable_targets) and the anti-strand predicate
        (fleet._orbit_strand_state) -- one truth, no mirror drift (the
        N23-12 lesson: "the menu the wallet cannot disagree with"). The
        expressions are the historical menu's, moved verbatim.

        Yields one dict per candidate planet:
          {planet_id, star_id, name, interstellar, dist_m, dv_ms,
           fuel_dep (the pre-leak departure price), landing_fuel (the
           pre-leak reserve at the target), land_ok, wait_ticks, total_s}.
        Pure: no mutation, no RNG, no clock reads; the tickets are the
        module's own memoized pure functions.
        """
        here = self.planet(ship.planet_id)
        dry = ship.dry_kg + ship.hold_kg
        # N51 (V-19, canon 23.1): the REAL ignition stack the FLY rows price
        # from (the whole current tank rides; "dry" stays the load-form
        # basis for the reserve thresholds).
        ignition = dry + ship.fuel_kg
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
                    total_s = 0.0  # interstellar calendar: priced by the menu (hop_duration_s)
                else:
                    mu = star_mu(self.stars[here.star_id])
                    dv_ms, t_h_s = hohmann(here.a_au, tgt.a_au, mu)
                    wait = self._window_wait_ticks(here, tgt) or 0
                    total_s = wait * TICK_SECONDS + t_h_s
            except (KeyError, ValueError, OverflowError):
                continue
            yield {
                "planet_id": pid,
                "star_id": p["star_id"],
                "name": p["name"],
                "interstellar": inter,
                "dist_m": dist_m,
                "dv_ms": dv_ms,
                "wait_ticks": wait,
                "total_s": total_s,
                "dry": dry,
                "ignition_kg": ignition,
                "dep_star_id": here.star_id,
            }

    def reachable_targets(self, ship: Ship) -> list[dict[str, Any]]:
        """Pre-computed hop menu: what this ship can actually afford, and why.

        This is the environment half of the bot API (owner directive
        2026-12-01): an external agent should not have to re-derive the rocket
        equation to decide where to fly. Every candidate is scored with the
        ship's own staged Δv budget; `affordable` is the sim's verdict, so the
        bot can plan around real physics instead of guessing.

        §21 (night 40): the per-target pricing walk lives in _hop_candidates
        (shared with the anti-strand predicate); every number below is the
        historical expression on that walk's output, byte-identical rows.
        """
        # CORE-1 variant A (§16 п.7): the menu prices the hop fuel with the
        # same flow mixture the ticket will use at THIS station (the station,
        # not the target, sets the supply). Uniform craft: ue_eff == ue_ms.
        theta_menu = self._burn_throttle(ship, None)
        # N45 (C-No.2, canon §16.3): the departure's burn-window thermal
        # gate, mirrored VERBATIM into the affordable flag (the menu the
        # wallet cannot disagree with): a row the gate will refuse still
        # PRICES (land_ok, the honest floor) but does not count as
        # executable. Non-electric clusters read waste exactly 0.0 and
        # every legacy row keeps its verdict bit-identically.
        from vnp_sim.engineering import bus_thermal

        menu_gated = bus_thermal.burn_overhot(
            ship, None, theta_menu, self._chain_flux(ship)
        )
        out: list[dict[str, Any]] = []
        for parts in self._hop_candidates(ship):
            pid = parts["planet_id"]
            tgt = self.planet(pid)
            inter = parts["interstellar"]
            dry = parts["dry"]
            dist_m = parts["dist_m"]
            dv_ms = parts["dv_ms"]
            wait = parts["wait_ticks"]
            try:
                # N42 (V-18, canon 12.4): every menu price reads THE ONE BOOK
                # -- the same booking travel_to_planet will charge,
                # book_cluster_burn, the deficit fixed point included. A
                # row no subset can book has nothing honest to quote: it is
                # not published (the strand block explains the state).
                # Uniform craft: the booking IS the legacy staged_fuel_for_dv
                # expression bit-identically (burn_ue_eff_ms is ue_ms
                # IEEE-exactly; _firing_stages_n is the legacy count).
                booking_menu = ship.book_cluster_burn(
                    parts["ignition_kg"], dv_ms, theta_menu
                )
                if booking_menu is None:
                    continue
                fuel_dep = booking_menu[1]
                # N43 (V-20, canon §14.8): the ATOMIC transit drift of THIS
                # row -- the same closed form the booking will debit at
                # departure and the strand predicate projects (one quote:
                # price == debit == execution). Uniform/storable rows read
                # the exact 0.0 and every legacy verdict stays bit-identical.
                _dr_m, drift_row_kg, bus_drift_row_kg, _zbo_m, _casc_row_n46 = (
                    self._hop_transit_drift(
                        ship, parts, tgt, fuel_dep, theta_menu
                    )
                )
                if inter:
                    v = hop_cruise_ms(
                        parts["dep_star_id"], tgt.star_id, ship.engine_name
                    )
                    # N23-1 companion (night 23) + N51/V-19 (Ф5): the menu's
                    # years fly on the same basis the ticket books -- the
                    # firing SET's F_eff at this station's theta over the
                    # REAL ignition stack (the whole tank rides the boost;
                    # the old dry+fuel_dep basis under-counted riders).
                    menu_accel = ship.burn_eff_thrust_n(None, theta_menu) / (
                        parts["ignition_kg"]
                    )
                    years = hop_duration_s(dist_m, v, menu_accel) / YEAR_S
                else:
                    years = parts["total_s"] / YEAR_S
                # Reserve the deorbit burn at the target: a hop must leave the
                # ship able to land, not merely to arrive in orbit. PHYS
                # stage 10: the honest descent ticket at the TARGET world
                # (its gravity, this ship's cluster thrust); a craft that
                # physically cannot land there is marked land_ok=False and
                # never counted affordable.
                # N23-12 (night 23): the menu's landing ticket mirrors the
                # gate EXACTLY -- the bus-stage basis (surface_burn_params)
                # at the throttle the craft will actually face at the
                # TARGET's flux. The old menu priced the reserve at the
                # cruise ue with unthrottled full thrust, so a power-starved
                # electric bus showed affordable hops the gate refused
                # (the menu the wallet cannot disagree with, restored).
                m_star = self.stars.get(tgt.star_id)
                from vnp_sim.engineering.fleet_design import local_flux_w_m2

                m_theta = self._burn_throttle_at(
                    ship,
                    ship.bus_stage_index,
                    local_flux_w_m2(
                        m_star.luminosity_solar if m_star else 1.0, tgt.a_au
                    ),
                )
                m_ue, m_thrust, m_stages = ship.surface_burn_params()
                if m_theta < 1.0 and ship.stage_family_electric(
                    ship.bus_stage_index
                ):
                    m_thrust *= m_theta
                landing_ticket = surface_burn_ticket(
                    dry,
                    low_orbit_speed_ms(tgt),
                    m_thrust,
                    surface_gravity_ms2(tgt),
                    m_ue,
                    m_stages,
                    phase="landing",
                )
                land_ok = landing_ticket is not None
                land_req = landing_ticket[1] if land_ok else float("inf")
                fuel_req = fuel_dep + land_req
                # PHYS stage 12 (§15): a leaking seal's surcharge is part of
                # the honest ticket (the menu the wallet cannot disagree
                # with -- travel_to_planet charges priced + surcharge).
                fuel_req *= 1.0 + ship.tank_leak_frac
                # N42 (V-18, canon 12.4): the affordable flag mirrors THE
                # GATE completely -- including the BUS-RESERVE rule (D-15:
                # the landing reserve physically rides the BUS tank; a rich
                # auxiliary cannot cover a poor bus). The honest atomic
                # price is bigger than the old virtual-staging discount,
                # so this edge now binds on real scenes (the leak-regression
                # pin caught the menu-vs-gate gap). Uniform craft: the
                # shortage is identically 0.0 -- the rows stay identical.
                _bus_short_m = ship.bus_reserve_shortage_kg(
                    booking_menu[0],
                    theta_menu,
                    fuel_dep,
                    self._leak_kg(ship, fuel_dep),
                    land_req if land_ok else 0.0,
                    self._leak_kg(ship, land_req) if land_ok else 0.0,
                    bus_drift_row_kg,
                )
            except (KeyError, ValueError, OverflowError):
                continue
            out.append(
                {
                    "planet_id": pid,
                    "star_id": parts["star_id"],
                    "name": parts["name"],
                    "interstellar": inter,
                    "dist_ly": round(dist_m / LIGHT_YEAR_M, 3),
                    "dv_kms": round(dv_ms / 1000.0, 2),
                    "fuel_kg": round(fuel_req, 1),
                    # N43 (V-20): the transit's boil-off the tanks will vent
                    # en route -- a separate honest line (the burn ticket is
                    # its own number); affordable requires the stock to cover
                    # BOTH. 0.0 for every storable row.
                    "transit_drift_kg": round(drift_row_kg, 1),
                    # N46-II (canon 18.4): the additive cascade line --
                    # reactor blocks dying inside THIS row's window (the
                    # menu the wallet cannot disagree with includes their
                    # price; the key exists only when it happens).
                    **(
                        {"block_deaths_n": int(_casc_row_n46[0])}
                        if _casc_row_n46[0]
                        else {}
                    ),
                    "years": round(years, 2),
                    "window_wait_days": round(wait * TICK_SECONDS / 86400.0, 1),
                    # PHYS stage 10: whether this craft can physically land
                    # there at all (its cluster thrust vs the target gravity).
                    "land_ok": land_ok,
                    # N42 (V-18): the full gate mirror -- the pool covers the
                    # ticket AND the bus tank can carry the landing reserve
                    # (D-15); uniform rows keep their legacy verdict exactly.
                    "affordable": (
                        land_ok
                        and ship.fuel_kg + 1e-9 >= fuel_req + drift_row_kg
                        and _bus_short_m <= 0.0
                        and not menu_gated
                    ),
                }
            )
        out.sort(key=lambda t: (not t["affordable"], t["years"], t["planet_id"]))
        return out

    def geo_advice_for(self, ship: Ship) -> dict[str, Any]:
        """GEO-11 slice 3 (TZ PART XX 61.5): the pilot's geological advice.

        The ROUTE-KNOWLEDGE summary (the §61.5 six bullets -- carriers,
        processes, byproducts, impurity interference, equipment limits,
        unobtainable materials; published engineering facts, never planet
        truth) plus, when the craft's own rover is on the ground, the
        PROSPECTOR'S survey advice (the agent's own belief map and books
        summarized -- the same facts-only dict survey_brain.survey_advice
        publishes). Called by the AI layer's observation builder under
        the existing AI gates; the content is facts-only and NEVER
        requires the VON_SURVEY_BRAIN behavior gate (that gate governs
        autonomous survey behavior, not knowledge publication). The
        rover's snapshot is the surface's own frozen sensor view
        (deterministic, per-window cached -- the same public blocks the
        survey loop reads).
        """
        from vnp_sim.units import survey_brain as _sb

        block: dict[str, Any] = {"route": _sb.route_knowledge()}
        if ship.rover_planet_id:
            try:
                rover_surface = self.get_surface(ship.rover_planet_id)
                rover_unit = rover_surface.units.get(
                    rover_unit_id(ship.id)
                )
                if rover_unit is not None and rover_unit.alive:
                    snapshot = rover_surface.snapshot_for(rover_unit)
                    # GEO-11 remainder 2 (N70-A, night 70): the
                    # CROSS-WORLD deep EV search rides the advice -- the
                    # ship's own geo_worlds records, the hop menu's own
                    # one-way tickets (the environment's quote the
                    # fleet survey policy itself prices), the craft's
                    # own tank and the brain's declined book (the
                    # surface's residual flags). Additive keyword feed:
                    # the two-argument advice shape is unchanged and the
                    # ranked next-world rows ride the dict as new keys.
                    _mem = getattr(ship, "ai_memory", None)
                    _geo = (
                        _mem.get("geo_worlds")
                        if isinstance(_mem, dict) else None
                    )
                    _tickets: dict[str, float] = {}
                    try:
                        _tickets = {
                            str(row["planet_id"]): float(row["fuel_kg"])
                            for row in self.reachable_targets(ship)
                        }
                    except (KeyError, TypeError, ValueError, OverflowError):
                        _tickets = {}  # no honest quote: no ranking input
                    block["survey"] = _sb.survey_advice(
                        rover_unit.brain.beliefs, snapshot,
                        geo_worlds=(dict(_geo) if _geo is not None else {}),
                        here_pid=str(ship.planet_id),
                        tickets=_tickets,
                        fuel_kg=float(getattr(ship, "fuel_kg", 0.0) or 0.0),
                        declined=set(
                            getattr(rover_unit.brain, "declined", None) or {}
                        ),
                    )
            except KeyError:
                pass  # the rover's surface is gone: route knowledge only
        return block

    def _bot_observation(self, ship: Ship) -> dict[str, Any]:
        depot_kg = 0.0
        if ship.state == "LANDED":
            surface = self.get_surface(ship.planet_id)
            depot_kg = sum(surface.stored_kg.values())
        last_result = ship.last_result
        ship.last_result = None  # one-shot feedback, delivered exactly once
        tech = tech_level(self)
        # N27-C (program stage 5): the designed stack's engineering view
        # glue (additive-only; the uniform path computes nothing, publishes
        # nothing new -- the observation stays byte-identical).
        _stage_extras: list[dict[str, Any]] = []
        _stage_verbs: dict[str, Any] = {}
        # N43 (V-20): the cryo drift block -- computed ONLY on a craft with
        # live cryo tanks under the gate (the uniform path computes nothing,
        # publishes nothing new; the observation stays byte-identical).
        _cryo_block: dict[str, Any] | None = None
        from vnp_sim.engineering import bus_thermal as _bus_mod
        from vnp_sim.engineering import cryo as _cryo_mod

        _obs_flux = (
            0.0 if ship.state == "TRANSIT" else self._chain_flux(ship)
        )
        _cryo_live = (
            _cryo_mod.CRYO and bool(_cryo_mod.ship_cryo_slots(ship))
        )
        # N45 (C-No.2, canon §16.5): the bus node's observation keys -- the
        # SAME three-key line to_view publishes, on the SAME condition (live
        # cryo slots OR an electric family in the stack): the pilot SEES the
        # node that refuses its burns before the refusal lands.
        _bus_keys: dict[str, Any] = {}
        _has_electric_family = (
            ship.engine.power_kw > 0.0
            if not ship.stage_families
            else any(
                ENGINE_ROSTER.get(fam).power_kw > 0.0
                for fam in ship.stage_families[: ship.attached_stages]
                if fam in ENGINE_ROSTER
            )
        )
        if (
            _bus_mod.BUS_THERM
            and (_cryo_live or _has_electric_family)
        ):
            _node = _bus_mod.bus_node(ship, _obs_flux)
            _bus_keys = {
                "bus_temp_c": round(_node.t_bus_k - 273.15, 1),
                "bus_hot": bool(_node.overhot),
                "bus_heat_w": round(_node.heat_w, 1),
            }
        if _cryo_live:
            # N45 (canon §16.4): the observation's drift prices at the LIVE
            # bus node (the same one-book line to_view reads).
            _cryo_st = _cryo_mod.ship_drift_state(
                ship,
                _obs_flux,
                _bus_mod.bus_k_for(ship, _obs_flux),
            )
            _cryo_block = {
                "rate_kg_day": round(_cryo_st["rate_kg_s"] * 86400.0, 3),
                "zbo_w": round(_cryo_st["zbo_w"], 1),
                "boiled_kg": round(
                    float(getattr(ship, "boiled_kg", 0.0)), 1
                ),
                "lh2_kg": round(_cryo_st["lh2_kg"], 1),
                "lox_kg": round(_cryo_st["lox_kg"], 1),
            }
        if ship._has_stage_books():
            from vnp_sim.universe.observability import (
                stage_book_extras,
                stage_verb_legality,
            )

            _stage_extras = stage_book_extras(
                ship,
                _obs_flux,
                # N45 (canon §16.4): the per-stage drift lines price at the
                # craft's ONE live bus node (the bus is one node).
                bus_k=_bus_mod.bus_k_for(ship, _obs_flux),
            )
            _stage_verbs = stage_verb_legality(self, ship)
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
                    # B-11 §15 p.4 closure (night 41): the tank's SUBSTANCE,
                    # published from the ONE catalog projection the whole
                    # fleet reads (DRONE_TANK_KIND -- the Pewee row's own
                    # propellant, the V-12/V-17 hardware fact). The pilot
                    # needs no prompt to read it: the grant/pump-back seams
                    # are substance-checked against THIS kind, and the
                    # depot refuel synthesizes THIS kind from water -- the
                    # key makes the observation self-descriptive (the
                    # clock/isru precedent; the AI prompt stays untouched,
                    # the owner directive "assemble the tools at the end").
                    # Anchor-honest: the witness dump carries state scalars
                    # + events (never this block), the golden scenario
                    # deploys no rover -- both digests are untouched.
                    from vnp_sim.engineering.drone import DRONE_TANK_KIND

                    rover_info = {
                        "unit_id": rover_unit.id,
                        "planet_id": ship.rover_planet_id,
                        "tank_kind": DRONE_TANK_KIND,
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
                    # N44 (V-20 leftover, canon §15.3): the rover's own cryo
                    # drift -- the LIVE passive rate at the craft's CURRENT
                    # surface climate (the same two-term school, the
                    # environment being the surface's own climate book, the
                    # bus term the craft's LIVE temp_c node) and the
                    # cumulative vented counter. The tank is ALWAYS cryo by
                    # the one catalog projection (DRONE_TANK_KIND); a
                    # hypothetical non-cryo row reads no keys. Under the
                    # VON_CRYO gate -- "0" publishes nothing (legacy-
                    # identical). Additive keys: scenes with deployed
                    # rovers rotate their observation by exactly these (the
                    # registered differential); the anchor fleets are
                    # rover-less.
                    if (
                        _cryo_mod.CRYO
                        and DRONE_TANK_KIND in _cryo_mod.CRYO_REAGENT
                    ):
                        from vnp_sim.engineering.components import (
                            REAGENTS as _REAGENTS,
                        )
                        from vnp_sim.units.unit import (
                            DRONE_FUEL_CAP_KG as _RV_CORE_CAP_KG,
                        )
                        from vnp_sim.units.unit import (
                            DROP_TANK_CAP_KG as _RV_DROP_CAP_KG,
                        )

                        _rv_tsat, _rv_hvap = _cryo_mod.CRYO_REAGENT[
                            DRONE_TANK_KIND
                        ]
                        _rv_area = _cryo_mod.pool_tank_area_m2(
                            _RV_CORE_CAP_KG,
                            rover_unit.drop_tanks,
                            _RV_DROP_CAP_KG,
                            rover_unit.fuel_kg,
                            _REAGENTS[DRONE_TANK_KIND].density_kg_m3,
                        )
                        _rv_heat = _cryo_mod.surface_tank_heat_w(
                            _rv_area,
                            _rv_tsat,
                            rover_surface.temperature_c + 273.15,
                            rover_unit.temp_c + 273.15,
                        )
                        # N46 (canon §17.6): a rover whose DESIGN booked the
                        # 20-K block publishes the NET rate (the same
                        # one-source cut the surface tick debits -- V-18)
                        # plus the block's rated pair and the duty state
                        # derived from the CURRENT pack. Additive keys: a
                        # cooler-less rover keeps the exact N44 rover_info.
                        if getattr(rover_unit, "zbo_coolers", 0) > 0:
                            from vnp_sim.core.si import (
                                TICK_SECONDS as _RV_TICK_S_N46,
                            )
                            from vnp_sim.engineering.drone import (
                                DRONE_ZBO_LIFT_W as _RV_LIFT_N46,
                            )
                            from vnp_sim.units.unit import (
                                HEATER_ENERGY_FLOOR_KWH as _RV_HEATER_FLOOR_N46,
                            )

                            _rv_n_n46 = int(rover_unit.zbo_coolers)
                            _rv_lift_n46 = _rv_n_n46 * _RV_LIFT_N46
                            (
                                _rv_heat,
                                _rv_draw_w_n46,
                                _rv_draw_kwh_n46,
                                _rv_on_n46,
                            ) = _cryo_mod.rover_cooler_tick(
                                _rv_heat,
                                _rv_lift_n46,
                                _rv_tsat,
                                rover_unit.energy_kwh,
                                _RV_HEATER_FLOOR_N46,
                                _RV_TICK_S_N46,
                            )
                            # The RATED pair is the design's static fact --
                            # the COP school directly (the helper's draw is
                            # the booked debit and reads 0.0 while paused).
                            rover_info["zbo_lift_w"] = round(_rv_lift_n46, 1)
                            rover_info["zbo_draw_w"] = round(
                                _cryo_mod.zbo_watts(
                                    _rv_lift_n46, _rv_tsat
                                ),
                                1,
                            )
                            rover_info["cooler_on"] = bool(_rv_on_n46)
                        rover_info["drift_kg_day"] = round(
                            _rv_heat / _rv_hvap * 86400.0, 3
                        )
                        rover_info["boiled_kg"] = round(
                            float(
                                getattr(rover_unit, "boiled_kg", 0.0)
                            ),
                            1,
                        )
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
        # N25 (gap 4): the current-hold ascent ticket (None in TRANSIT --
        # the same convention as the neighbor fields).
        ascent_fuel_now = None
        can_ascend_now = None
        if ship.state in ("ORBITING", "LANDED"):
            planet = self._ship_planet(ship)
            if not planet.landable:
                # N24: no surface, no ticket, no promise -- the pilot's
                # honest view at a gas/ice giant (deploy's no_solid_surface
                # twin, visible BEFORE the refusal is paid for).
                can_land = False
            v_orb = low_orbit_speed_ms(planet)
            g_ms2 = surface_gravity_ms2(planet)
            # Э3 facade: uniform ships keep the legacy arguments; designed
            # ships quote the BUS stage (the stage that will fly the burn).
            ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
            # N51 (V-19, canon 23.1 Ф3): the FLY book -- the descent the
            # ship could fly NOW prices the REAL tank (everything aboard
            # rides down; the can_land verdict the gates enforce).
            landing_ticket = surface_burn_ticket_ignition(
                ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb, thrust_sur,
                g_ms2, ue_sur, stages_sur, phase="landing",
            )
            landing_fuel = landing_ticket[1] if landing_ticket else None
            # Ascent is quoted worst-case: return with a full cargo bay aboard.
            # Night 25: a DESIGNED stack quotes the BOTTOM-UP launch ticket
            # (the liftoff stage's thrust, the per-stage sequence) -- the
            # same basis the ascend gate flies; uniform ships keep the
            # legacy single-family quote bit-identically.
            _ascent_basis = ship.ascent_burn_basis()
            if _ascent_basis is not None:
                _t_lift, _j0, _ue_seq, _fracs = _ascent_basis
                ascent_ticket = surface_burn_ticket_seq(
                    ship.dry_kg + ship.hold_cap_kg, v_orb, _t_lift, g_ms2,
                    _ue_seq, _fracs, phase="ascent",
                )
            else:
                ascent_ticket = surface_burn_ticket(
                    ship.dry_kg + ship.hold_cap_kg, v_orb, thrust_sur, g_ms2,
                    ue_sur, stages_sur, phase="ascent",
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
            # N25 (TZ-AI-MULTIAGENT section 6, gap 4): the SAME climb priced
            # at the hold aboard RIGHT NOW. The kernel's recall() burns the
            # ACTUAL stack (dry + hold at ignition, fleet.py) while the
            # ticket above quotes the worst case (full bay) -- the night-24
            # lab pilots could not tell "shed mass / fly light" from
            # "stranded forever" and burned a thinking cycle on the fear.
            # Same leak surcharge convention as the neighbor tickets; the
            # old fields keep their names and semantics (additive only).
            # N51 (V-19, canon 23.1 Ф3): the FLY book for the NOW climb --
            # the real tank at the current hold (the ticket the recall gate
            # will actually charge).
            if _ascent_basis is not None:
                _t_lift, _j0, _ue_seq, _fracs = _ascent_basis
                ascent_now_ticket = surface_burn_ticket_seq_ignition(
                    ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb, _t_lift,
                    g_ms2, _ue_seq, _fracs, phase="ascent",
                )
            else:
                ascent_now_ticket = surface_burn_ticket_ignition(
                    ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb,
                    thrust_sur, g_ms2, ue_sur, stages_sur, phase="ascent",
                )
            ascent_fuel_now = ascent_now_ticket[1] if ascent_now_ticket else None
            if ascent_fuel_now is not None:
                ascent_fuel_now *= 1.0 + ship.tank_leak_frac
            can_ascend_now = (
                ascent_now_ticket is not None
                and ship.fuel_kg + 1e-9 >= ascent_fuel_now
            )
        # --- TZ-SIM-DEEPENING §21 p.4 (night 40): the honest LAUNCH PLAN and
        # the STRANDED episode -- the anti-strand verdicts the kernel itself
        # enforces, published to EVERY pilot inside the ship block (where
        # can_land/landing_fuel live; the my_bot mirrors and the §21 test
        # matrix read them there). LANDED-only / episode-only keys: every
        # legacy observation stays byte-identical (the isru-precedent
        # additive discipline). The launch_plan prices the CURRENT tank at
        # the CURRENT hold: the recall fuel line tops off from the depot
        # first (the chain window's worth), so the real gate can only see a
        # BETTER state than this block -- would_strand=true here is the
        # honest conservative "keep mining/refining first".
        _launch_plan_block: dict[str, Any] | None = None
        _stranded_block: dict[str, Any] | None = None
        if ship.state == "LANDED":
            planet_lp = self._ship_planet(ship)
            v_orb_lp = low_orbit_speed_ms(planet_lp)
            g_lp = surface_gravity_ms2(planet_lp)
            theta_lp = self._burn_throttle(ship, ship.bus_stage_index)
            basis_lp = ship.ascent_burn_basis()
            # N51 (V-19, canon 23.1 Ф3): the FLY book -- the plan prices
            # the CURRENT tank (the recall line can only top it further, so
            # the plan is the honest conservative floor of the gate price).
            if basis_lp is not None:
                thrust_lift_lp, j_lift_lp, ue_seq_lp, fracs_lp = basis_lp
                if theta_lp < 1.0 and ship.stage_family_electric(j_lift_lp):
                    thrust_lift_lp *= theta_lp
                ticket_lp = surface_burn_ticket_seq_ignition(
                    ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb_lp,
                    thrust_lift_lp, g_lp, ue_seq_lp, fracs_lp, phase="ascent",
                )
            else:
                ue_sur_lp, thrust_sur_lp, stages_sur_lp = (
                    ship.surface_burn_params()
                )
                if theta_lp < 1.0 and ship.stage_family_electric(
                    ship.bus_stage_index
                ):
                    thrust_sur_lp *= theta_lp
                ticket_lp = surface_burn_ticket_ignition(
                    ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb_lp,
                    thrust_sur_lp, g_lp, ue_sur_lp, stages_sur_lp,
                    phase="ascent",
                )
            if ticket_lp is None:
                # Too heavy to lift at all: the existing too_heavy_to_lift
                # refusal owns the launch; the plan says so honestly.
                _launch_plan_block = {
                    "ascent_fuel_kg": None,
                    "return_fuel_kg": None,
                    "hop_min_fuel_kg": None,
                    "would_strand": True,
                    "note": (
                        "стек не поднимается с этой планеты "
                        "(too_heavy_to_lift): нужен другой чертёж, меньше "
                        "груза или больше тяги"
                    ),
                }
            else:
                fuel_req_lp = ticket_lp[1]
                leak_lp = self._leak_kg(ship, fuel_req_lp)
                fuel_post_lp, bus_post_lp = self._post_ascent_levels(
                    ship, fuel_req_lp, leak_lp
                )
                verdict_lp = self._orbit_strand_state(
                    ship, fuel_kg=fuel_post_lp, bus_fuel_kg=bus_post_lp
                )
                _launch_plan_block = {
                    "ascent_fuel_kg": round(fuel_req_lp + leak_lp, 1),
                    # N51 (V-19, dated note): the verdict_lp call above runs with the
                    # POST-ASCENT fuel levels, so its landing_kg IS the
                    # honest post-state return quote (the fly book prices
                    # the state it is asked about).
                    "return_fuel_kg": (
                        None
                        if verdict_lp["landing_kg"] is None
                        else round(verdict_lp["landing_kg"], 1)
                    ),
"hop_min_fuel_kg": (
                        None
                        if verdict_lp["hop_min_kg"] is None
                        else round(verdict_lp["hop_min_kg"], 1)
                    ),
                    "would_strand": bool(verdict_lp["stranded"]),
                    "note": (
                        "план взлёта: подъём стоит ascent_fuel_kg, после "
                        "него в баке останется "
                        f"{round(max(0.0, fuel_post_lp), 1)} кг; "
                        "return_fuel_kg — билет возврата (посадка сюда же), "
                        "hop_min_fuel_kg — самый дешёвый перелёт из меню "
                        "(включая transit_drift_kg — выкипание криобаков за "
                        "перелёт, отдельной строкой в меню); would_strand=true "
                        "значит среда ОТКАЖЕТ взлёту "
                        "(ascent_would_strand): после орбиты нечем ни "
                        "вернуться, ни улететь — копи/синтезируй топливо, "
                        "сбрось балласт или перебалансируй трюм; линия "
                        "заправки recall доливает бак из депо (окном цепи), "
                        "вердикт от этого только улучшается"
                    ),
                }
                # N44 (E-witness 42-(1), canon §15.4): the BOOKING DURATIONS
                # -- the plan's own honest clock. DESIGNED stacks only (the
                # ascent basis the seq ticket flew on; uniform craft keep
                # the exact legacy block -- the anchor fence); the keys are
                # UNROUNDED seconds (the closed forms the tickets produced,
                # published raw so the arithmetic pins exactly). The school
                # is the impulsive form t = dv*m0/F the EXECUTION banks
                # (burn_time_s) -- the seq executor's per-phase real time is
                # SHORTER when stages shed (the plan errs LONG: the honest
                # conservative direction for the module-death routing it
                # serves). A burn longer than the firing modules' remaining
                # rated time retires them mid-burn (the impulsive doctrine
                # delivers the dv; the drive lands dead) -- the number the
                # design channel routes on, the witness this key closes.
                if basis_lp is not None:
                    # N51 (V-19): the climb's seconds on the REAL stack
                    # (the tank at ignition -- the same m0 the recall gate
                    # banks).
                    _launch_plan_block["ascent_burn_s"] = (
                        ticket_lp[0]
                        * (ship.dry_kg + ship.hold_kg + ship.fuel_kg)
                        / thrust_lift_lp
                    )
                    if verdict_lp.get("landing_burn_s") is not None:
                        _launch_plan_block["return_burn_s"] = (
                            verdict_lp["landing_burn_s"]
                        )
                    if verdict_lp.get("hop_transit_s") is not None:
                        _launch_plan_block["hop_min_transit_s"] = (
                            verdict_lp["hop_transit_s"]
                        )
                        _launch_plan_block["hop_min_burn_s"] = (
                            verdict_lp["hop_burn_s"]
                        )
                    # The note names the new keys the way the N43 drift
                    # line did -- the observation is self-describing, the
                    # AI prompt is NOT touched (the owner's one-time
                    # consolidation directive).
                    _launch_plan_block["note"] = (
                        _launch_plan_block["note"]
                        + "; ascent_burn_s/return_burn_s/hop_min_burn_s — "
                        "секунды, которые выжиг запишет на модули "
                        "(значение больше остатка rated_burn_s — модуль "
                        "умрёт в выжиге, импульсная доктрина доставит "
                        "дельта-вэ, привод приземлится мёртвым), "
                        "hop_min_transit_s — календарная длительность "
                        "того же перелёта"
                    )
                # N43 (V-20, canon §14.9): the plan's own hop-min drift -- the
                # boil-off the cheapest hop's tanks will vent; additive-only
                # (a cryo craft's key; uniform craft keep the exact legacy
                # block, the +0.0 sums change nothing).
                _hop_drift_lp = float(verdict_lp.get("hop_drift_kg", 0.0) or 0.0)
                if _hop_drift_lp > 0.0:
                    _launch_plan_block["transit_drift_kg"] = round(
                        _hop_drift_lp, 1
                    )
                # N46-II (canon §18.4): the plan's cascade line -- blocks of
                # the cheapest hop dying inside its window; additive-only,
                # with the self-describing phrase (the §15.4 idiom).
                _deaths_lp_n46 = int(
                    verdict_lp.get("hop_block_deaths_n", 0) or 0
                )
                if _deaths_lp_n46 > 0:
                    _launch_plan_block["transit_block_deaths_n"] = (
                        _deaths_lp_n46
                    )
                    _launch_plan_block["note"] = (
                        _launch_plan_block["note"]
                        + "; transit_block_deaths_n — реакторные блоки, "
                        "которые умрут внутри окна того же перелёта "
                        "(после их смерти ZBO мёртв и шина остывает — "
                        "каскад уже в цене transit_drift_kg)"
                    )
        elif ship.state == "ORBITING" and ship.stranded_tick is not None:
            verdict_st = self._orbit_strand_state(ship)
            _stranded_block = {
                "since_tick": ship.stranded_tick,
                "deadline_tick": ship.stranded_tick + STRAND_GRACE_TICKS,
                "years_left": round(
                    max(
                        0.0,
                        (
                            ship.stranded_tick + STRAND_GRACE_TICKS - self.tick
                        )
                        / TICKS_PER_YEAR,
                    ),
                    3,
                ),
                "landing_kg": (
                    None
                    if verdict_st["landing_kg"] is None
                    else round(verdict_st["landing_kg"], 1)
                ),
                "hop_min_kg": (
                    None
                    if verdict_st["hop_min_kg"] is None
                    else round(verdict_st["hop_min_kg"], 1)
                ),
                "refine_ready_kg": round(verdict_st["refine_ready_kg"], 1),
                "note": (
                    "аппарат застрял на орбите: после дедлайна погибнет "
                    "(stranded_in_orbit); refine_ready_kg > 0 — "
                    "единственный честный выход (руда в трюме -> топливо), "
                    "иначе действуй чем угодно, что изменит вердикт"
                ),
            }
            # N43 (V-20): the strand verdict carries the hop-min drift share
            # -- the part of the floor the cryo tanks will vent en route
            # (additive-only; a storable craft's block stays identical, and
            # a cryo craft's note explains the drift line by name).
            _hop_drift_st = float(verdict_st.get("hop_drift_kg", 0.0) or 0.0)
            if _hop_drift_st > 0.0:
                _stranded_block["transit_drift_kg"] = round(_hop_drift_st, 1)
                _stranded_block["note"] = (
                    "аппарат застрял на орбите: после дедлайна погибнет "
                    "(stranded_in_orbit); hop_min_kg уже включает "
                    "transit_drift_kg — выкипание криобаков за перелёт "
                    "(транзит списывается атомарно при отбытии); "
                    "refine_ready_kg > 0 — единственный честный выход "
                    "(руда в трюме -> топливо), иначе действуй чем угодно, "
                    "что изменит вердикт"
                )
            # N46-II (canon §18.4): the stranded episode's cascade line --
            # additive-only, the SAME verdict the block already reads; the
            # key follows the block's own transit_* family (the matrix's
            # dated reconciliation: transit_drift_kg's twin).
            _deaths_st_n46 = int(
                verdict_st.get("hop_block_deaths_n", 0) or 0
            )
            if _deaths_st_n46 > 0:
                _stranded_block["transit_block_deaths_n"] = _deaths_st_n46
            # N44 (E-witness 42-(1), canon §15.4): the stranded episode's
            # own clock -- the cheapest hop's burn seconds (the modules'
            # price of the escape) and its calendar, from the SAME verdict
            # the block already reads (one source: the predicate). DESIGNED
            # stacks only -- the uniform legacy block stays byte-identical;
            # the unrounded seconds keep the arithmetic pins exact.
            if (
                ship.stage_families
                and verdict_st.get("hop_transit_s") is not None
            ):
                _stranded_block["hop_min_transit_s"] = (
                    verdict_st["hop_transit_s"]
                )
                _stranded_block["hop_min_burn_s"] = verdict_st["hop_burn_s"]
                # The note names the escape's own clock the way the N43
                # drift line did -- the episode is self-describing, the AI
                # prompt is NOT touched (the one-time consolidation
                # directive).
                _stranded_block["note"] = (
                    _stranded_block["note"]
                    + "; hop_min_burn_s — секунды, которые выживный "
                    "перелёт запишет на модули (больше остатка "
                    "rated_burn_s — модуль умрёт в выжиге, привод "
                    "приземлится мёртвым), hop_min_transit_s — календарь "
                    "того же перелёта"
                )
        obs: dict[str, Any] = {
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
                # Slice 8 (TZ-STAGE-OBJECTS §6.4, additive): a DESIGNED
                # stack publishes its per-stage state -- the families in
                # stage order and each stage's OWN book against ITS family's
                # passport (the environment scanner's 1.0x criterion). The
                # uniform ship block gains NO key (byte-identical; the
                # evo fleets are uniform).
                # N27-C (program stage 5): each book also carries its
                # engineering mass (dry_kg / propellant_cap_kg /
                # mechanism_kg / spent), the stack counts (attached /
                # carried / firing) and the stage-verb legality card with
                # the kernel's own honest refusal reasons -- still ONLY on
                # a designed stack, still zero uniform keys (view glue:
                # vnp_sim/universe/observability.py, read-only).
                **(
                    {
                        "stage_families": list(
                            ship.stage_families[: ship.attached_stages]
                        ),
                        "stage_books": [
                            {
                                "family": fam,
                                "state": getattr(st, "state", "attached"),
                                "modules_mounted": int(st.engines_n),
                                "modules_alive": ship._stage_alive_n(j),
                                "hours_max_h": round(
                                    max(ship._stage_ledger(j), default=0.0)
                                    / 3600.0,
                                    4,
                                ),
                                "rated_hours_h": round(
                                    ENGINE_ROSTER.get(fam, ship.engine)
                                    .rated_burn_s
                                    / 3600.0,
                                    1,
                                ),
                                **_stage_extras[j],
                            }
                            for j, (st, fam) in enumerate(
                                zip(
                                    ship.stage_structs[: ship.attached_stages],
                                    ship.stage_families[: ship.attached_stages],
                                    strict=False,
                                )
                            )
                        ],
                        "stages_attached": ship.attached_stages,
                        "stages_carried": ship._carried_n(),
                        "stages_firing": ship._firing_stages_n(),
                        "stage_verbs": _stage_verbs,
                    }
                    if ship._has_stage_books()
                    else {}
                ),
                # B-7 (TZ-CORE-1-VARIANT-B §11 п.12, cycle 9): the declared
                # cross_feed manifold -- additive ONLY when the design
                # carries the hardware (the pilot must SEE the plumbing to
                # propose pumping; uniform/legacy observations stay
                # byte-identical, the anchors' fleets read no new key).
                **(
                    {"cross_feed": True}
                    if bool(getattr(ship.genome, "cross_feed", False))
                    else {}
                ),
                # PHYS stage 12 (§15): the pilot sees the per-module state and
                # the tank condition -- the §16 detect-and-decide loop needs
                # honest telemetry to act on. Slice 8: a designed stack's
                # mounted count is the SUM of its stages' clusters (the
                # honest number to_view has published since slice 3;
                # uniform: one stage == the whole mounted cluster).
                "modules_ok": ship.alive_module_count(),
                "modules_mounted": (
                    sum(
                        s.engines_n
                        for s in getattr(ship, "stage_structs", ())[
                            : ship.attached_stages
                        ]
                    )
                    if ship._has_stage_books()
                    else max(1, ship.engines)
                ),
                "tank_leak_pct": round(ship.tank_leak_frac * 100.0, 1),
                "leaked_kg": round(ship.leaked_kg, 1),
                "bus_wear": round(ship.bus_wear, 4),
                # PHASE 3-R (TZ-SIM-DEEPENING §13): the reactor blocks'
                # resource -- additive ONLY when the craft books fission
                # blocks (the legacy observation stays byte-identical).
                **(
                    {
                        "reactor_blocks": int(
                            getattr(ship.genome, "reactor_blocks", 0) or 0
                        ),
                        "reactor_alive": ship.reactor_alive,
                        "reactor_hours": round(ship.reactor_hours, 2),
                        "reactor_rated_hours": round(REACTOR_RATED_S / 3600.0, 1),
                        "reactor_kw": round(reactor_supply_w(ship) / 1000.0, 1),
                    }
                    if int(getattr(ship.genome, "reactor_blocks", 0) or 0) > 0
                    else {}
                ),
                "refit_cost_kg": round(self._refit_cost_kg(ship), 1),
                "ue_effective_kms": _json_kms(ship.ue_ms / 1000.0, 2),
                "hops": ship.hops,
                "visited_stars": list(ship.visited_stars),
                "dv_budget_kms": _json_kms(ship.dv_budget_kms(), 2),
                # N42 (V-18, canon 12.5): the atomic cluster burn dv at the
                # live tanks (the budget's self-describing companion: the
                # budget assumes pilot jettisons between maneuvers, the
                # burn does not shed) -- additive, DESIGNED ONLY (uniform
                # observations stay byte-identical, the anchors' fleets).
                **(
                    {"dv_burn_kms": _json_kms(ship.dv_burn_kms(), 2)}
                    if ship.stage_families
                    else {}
                ),
                # N43 (V-20, canon §14.9): the cryo drift block -- additive
                # ONLY on a craft with live cryo tanks (uniform ships and
                # storable stacks keep the exact legacy observation).
                **(
                    {"cryo": _cryo_block}
                    if _cryo_block is not None
                    else {}
                ),
                # B-1 (canon §21.2): the additive O2-VENT book -- published
                # ONLY when the craft ever vented byproduct oxygen (the
                # LOX slot overflow at the placement seams); the legacy and
                # storable fleets keep the exact legacy observation.
                **(
                    {"o2_vented_kg": round(float(ship.o2_vented_kg), 1)}
                    if float(getattr(ship, "o2_vented_kg", 0.0)) > 0.0
                    else {}
                ),
                # N45 (canon §16.5): the bus line mirrors to_view's three
                # keys (additive; the uniform fleet gains nothing).
                **_bus_keys,
                "landing_fuel_kg": None if landing_fuel is None else round(landing_fuel, 1),
                "ascent_fuel_kg": None if ascent_fuel is None else round(ascent_fuel, 1),
                "can_land": can_land,
                "can_ascend": can_ascend,
                # N25 (gap 4): the ascent priced at the CURRENT hold (the
                # kernel's recall with no extra load) -- additive; can_ascend
                # above stays the worst-case verdict (a full bay aboard).
                "ascent_fuel_partial_kg": (
                    None if ascent_fuel_now is None else round(ascent_fuel_now, 1)
                ),
                "can_ascend_partial": can_ascend_now,
                # §21 p.4 (night 40): the anti-strand verdicts -- additive
                # keys inside the ship block, ONLY where they apply (the
                # can_land/landing_fuel neighborhood); every legacy
                # observation stays byte-identical.
                **(
                    {"launch_plan": _launch_plan_block}
                    if _launch_plan_block is not None
                    else {}
                ),
                **(
                    {"stranded": _stranded_block}
                    if _stranded_block is not None
                    else {}
                ),
            },
            # --- EVO-V1: the design channel (bot may propose a child build) ---
            "genome": ship.genome.as_dict(),
            "tech_level": tech,
            # REALISM tier map (2026-12-12): 0 chemical, 1 electric-ion,
            # 2 nuclear-thermal (baseline: EXISTING tech only), 3 nuclear-pulse
            # (Orion study, earned), 4 fusion (earned deeper).
            "tech_unlocked": {
                "chemical": 0 <= tech,
                "electric-ion": 1 <= tech,
                "nuclear-thermal": 2 <= tech,
                "nuclear-pulse": 3 <= tech,
                "fusion": 4 <= tech,
            },
            "design_limits": {
                "stages": [1, 5],
                # Mirror rule (cleanup 2026-12-17): the published bounds
                # MUST equal the canonical genome bounds (DRY_MIN/DRY_MAX,
                # derived: max-hold parent 400 t must pay dry x 1.25), not
                # hand-copied literals -- pinned by test_repo_hygiene.
                "dry_kg": [DRY_MIN, DRY_MAX],
                "rover_count": [1, 4],
                "fuel_frac": [0.35, 1.6],
                "hold_frac": [0.35, 2.0],
                # N46 (canon §17.4): the complement's ZBO cooler band -- the
                # design channel's discrete hardware count, mirrored by
                # the bot's own table (the dry_kg mirror rule; dated note
                # in test_repo_hygiene).
                "rover_zbo_coolers": [0, int(DRONE_ZBO_MAX)],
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
        # GEO-5 (night 63): the FRESH survey block -- the converging
        # richness estimates for the worlds the fleet has surveyed
        # (the PHASE-6 sensor convergence finally LIVE for an in-flight
        # pilot: the construction-time intel was a snapshot; a
        # belief-driven policy reads THIS block every poll).
        # FOG-GATED: the legacy verbatim card publishes NO key (every
        # historical observation byte-identical); under the fog the
        # rows carry the current estimate and the convergence clock.
        if PLANET_FOG and self._surveyed:
            obs["world_survey"] = [
                {
                    "id": row["id"],
                    "resource_rich": row["resource_rich"],
                    "survey_days": round(
                        max(
                            0.0,
                            (self.tick - self._survey_at.get(row["id"], self.tick))
                            / 1440.0,
                        ),
                        1,
                    ),
                }
                for row in self.intel["planets"]
                if row["id"] in self._surveyed and "resource_rich" in row
            ]
        # N60-B (canon §29.3): the VKL memory block -- the ship's OWN
        # ledger (inherited + accumulated), additive and GATED (AI_RUNTIME
        # and VKL): the gates closed publish NO key (every legacy path
        # byte-identical). RULE/LLM parity: the same block the LLM
        # observation family carries; the kernel remains the sole truth
        # source -- inherited entries are beliefs the kernel still
        # validates on every action.
        from vnp_sim.ai import AI_RUNTIME as _AIR
        from vnp_sim.ai import VKL as _VKL

        if _AIR and _VKL:
            _mem = getattr(ship, "ai_memory", None)
            if isinstance(_mem, dict) and _mem:
                _scars = _mem.get("world_scars") or {}
                obs[
                    "memory"
                ] = {
                    "visited": [str(x) for x in (_mem.get("visited") or [])],
                    "refusals": {
                        str(k): round(float(v), 3)
                        for k, v in (_mem.get("refusals") or {}).items()
                    },
                    "notes": [str(x) for x in (_mem.get("notes") or [])],
                    "experiments": [
                        {
                            "tick": int(e.get("tick", 0)),
                            "design": dict(e.get("design") or {}),
                            "verdict": e.get("verdict"),
                        }
                        for e in (_mem.get("experiments") or [])
                    ],
                    "role": _mem.get("role"),
                    "degraded": bool(_mem.get("degraded", False)),
                    "world_scars": {
                        "dead_wells": [
                            str(w) for w in (_scars.get("dead_wells") or [])
                        ],
                        "refused_at": {
                            str(w): {
                                str(k): round(float(v), 3)
                                for k, v in (reasons or {}).items()
                            }
                            for w, reasons in
                            (_scars.get("refused_at") or {}).items()
                        },
                    },
                }
                # GEO-5 (night 63): the geological knowledge map -- the
                # worlds this craft measured (unverified beliefs; the
                # applicability check is the planet-id key). Additive key
                # inside the gated memory block.
                if _mem.get("geo_worlds"):
                    obs["memory"]["geo_worlds"] = {
                        str(pid): dict(rec)
                        for pid, rec in sorted(
                            (_mem.get("geo_worlds") or {}).items()
                        )
                    }
        # PHASE 7 deeper (production.py, owner gate PROD_CHAIN): the pilot
        # sees its own industrial stock. Gated: the closed-gate observation
        # is byte-identical (the golden slice digests it).
        from vnp_sim.engineering.production import PROD_CHAIN
        from vnp_sim.engineering.production import (
            electronics_proven as _electronics_proven,
        )
        from vnp_sim.engineering.production import (
            recycling_proven as _recycling_proven,
        )

        if PROD_CHAIN:
            # No split yet = the legacy all-ore hold (production.py
            # ensure_stocks semantics): the pilot must SEE its real stock.
            _st = ship.chain_stocks
            _has_split = bool(_st)
            obs["chain"] = {
                "ore_kg": round(
                    _st.get("ore", ship.hold_kg if not _has_split else 0.0), 1
                ),
                "feedstock_kg": round(_st.get("feedstock", 0.0), 1),
                "materials_kg": {
                    k: round(v, 1)
                    for k, v in sorted(ship.chain_stocks.get("materials", {}).items())
                },
                "spares_kg": {
                    k: round(v, 1)
                    for k, v in sorted(ship.chain_stocks.get("spares", {}).items())
                },
                "rigs": ship.chain_rigs,
                # V-8b (TZ-SIM-DEEPENING §18): the CURRENT window's booked
                # burn draw (kWh) -- the burn/chain power contention is
                # visible to the pilot and the owner (additive field; the
                # legacy chain-off observation stays byte-identical by
                # construction).
                "burn_draw_kwh": round(
                    float(getattr(ship, "burn_draw_w_s", 0.0) or 0.0) / 3.6e6, 2
                ),
                "plant_wear": round(ship.plant_wear, 4),
                "panel_health": round(ship.panel_health, 4),
                # PHASE 10-3 item 3 (§15): the pilot reads the SAME published
                # fleet facts the AI design_guide sees (one source): which
                # production processes are proven. Inside the chain block --
                # the legacy (chain-off) observation stays byte-identical by
                # construction.
                "processes_proven": {
                    "recycling": _recycling_proven(
                        getattr(self, "chain_service_record", None)
                    ),
                    "electronics": _electronics_proven(
                        getattr(self, "chain_service_record", None)
                    ),
                    # PHASE 10-3 item 4 (TZ-SIM-DEEPENING §19): the rover
                    # line's OWN proven-practice count (the third
                    # discoverable process; additive key -- the pilot sees
                    # what the bay actually built, refusals never record).
                    "rover_builds": int(
                        (getattr(self, "chain_service_record", None) or {}).get(
                            "rover", 0
                        )
                    ),
                },
            }
            # PHASE 10-3 item 2 (§14): the scrap partition is published ONLY
            # when the craft actually carries recycled structure (the
            # additive-when-nonzero pattern; the legacy chain dict stays
            # byte-identical otherwise).
            _scrap = float(_st.get("scrap", 0.0))
            if _scrap > 1e-9:
                obs["chain"]["scrap_kg"] = round(_scrap, 1)
            # TZ-STAGE-OBJECTS slice 7 (§6.6 п.5): the per-alloy typed scrap
            # table, published ONLY when the craft carries recycled KNOWN
            # alloys (the additive-when-nonzero pattern; the uniform chain
            # dict stays byte-identical otherwise).
            _alloy = {
                m: round(float(v), 1)
                for m, v in (_st.get("alloy_scrap", {}) or {}).items()
                if float(v) > 1e-9
            }
            if _alloy:
                obs["chain"]["alloy_scrap"] = _alloy
            # PHASE 10-3 item 4 (TZ-SIM-DEEPENING §19): the rover line's
            # ACTIVE build progress, published ONLY while a build is
            # underway (the same additive-when-nonzero pattern) -- the
            # pilot sees the machine taking shape across shifts.
            _rbuild = float(
                getattr(ship, "rover_build_progress_kg", 0.0) or 0.0
            )
            if _rbuild > 1e-9:
                obs["chain"]["rover_build_kg"] = round(_rbuild, 1)
            # N27-C (program stage 5): the MAINTENANCE card -- the three
            # repair verbs' honest availability, refusal reason and price
            # (overhaul_plant / repair_panels / reseal_tank), the same
            # predicates economy itself referees by. Additive key inside
            # the chain-gated dict; the chain-off observation stays
            # byte-identical by construction.
            from vnp_sim.universe.observability import maintenance_legality

            obs["chain"]["maintenance"] = maintenance_legality(self, ship)
        # --- N24 (TZ-COMMS): the radio. OWN hardware card, the per-peer
        # link table (physics-computed: distance/light delay/closed rate
        # -- never "intel"), and the ONE-SHOT inbox: frames delivered by
        # the sim that this pilot has not read yet. Reading = draining
        # into the observation (the last_result pattern); the rule pilots
        # do not answer, an answering AI is its own decision.
        from vnp_sim.universe import comms as comms_mod
        obs["comms"] = {
            "hardware": comms_mod.hardware_card(),
            "peers": [
                {
                    "ship_id": other.id,
                    "state": other.state,
                    **comms_mod.link_report(
                        self._comms_distance_m(ship, other)
                    ),
                }
                for other in self.ships.values()
                if other.id != ship.id
            ],
        }
        box = self._ship_inbox(ship)
        if box:
            obs["inbox"] = [
                {k: f[k] for k in ("from", "text", "sent_years",
                                  "arrive_tick", "rate_bps", "distance_au")}
                for f in box
            ]
            box.clear()
        return obs

    # ---------------- N24: inter-probe radio (TZ-COMMS) -------------------
    def _inbound_queue(self) -> list[dict[str, Any]]:
        """The in-flight frame list, lazily created for pre-N24 pickles."""
        q = getattr(self, "inbound", None)
        if not isinstance(q, list):
            q = []
            self.inbound = q
        return q

    @staticmethod
    def _ship_inbox(ship: Ship) -> list[dict[str, Any]]:
        """A ship's delivered-but-unread frames (getattr-guarded)."""
        box = getattr(ship, "inbox", None)
        if not isinstance(box, list):
            box = []
            ship.inbox = box
        return box

    def _deliver_inbound_into(self, inbound: list[dict[str, Any]],
                              tick_now: int) -> None:
        """Move every frame whose light delay has ELAPSED to the receiver.

        No FTL, no loss: a frame lands exactly once; a dead receiver's
        frame is honestly announced (nobody to hear it). Event order is
        list order (sorted by arrive_tick at send time).
        """
        for i, msg in enumerate(inbound):
            if msg["arrive_tick"] > tick_now:
                continue
            receiver = self.ships.get(msg["to"])
            if receiver is None:
                self._emit("MESSAGE_LOST", ship_id=msg["to"], **{
                    k: msg[k] for k in ("from", "sent_tick", "arrive_tick")})
                inbound[i] = None
                continue
            self._ship_inbox(receiver).append({
                "from": msg["from"],
                "text": msg["text"],
                "sent_tick": msg["sent_tick"],
                "sent_years": msg["sent_years"],
                "arrive_tick": msg["arrive_tick"],
                "rate_bps": msg["rate_bps"],
                "distance_au": msg["distance_au"],
            })
            self._emit("MESSAGE_INBOUND", ship_id=receiver.id, **{
                k: msg[k] for k in ("from", "text", "arrive_tick")})
            inbound[i] = None
        inbound[:] = [m for m in inbound if m is not None]

    def _comms_distance_m(self, a: Ship, b: Ship) -> float:
        """Planet-to-planet light path in metres (AU-cartesian positions)."""
        pa = self.planet_pos_au(self._ship_planet(a), self.tick)
        pb = self.planet_pos_au(self._ship_planet(b), self.tick)
        return distance_m_between(pa, pb)

    def transmit_message(self, ship_id: str, to_ship_id: str, text: str) -> None:
        """Send ONE radio frame to another probe (TZ-COMMS section 3).

        Physics first, feelings never: the link must CLOSE (>= 1 bps at the
        design margin) on the CURRENT light path; the frame then crosses
        the real light delay (+ its own airtime at the closed rate) before
        it lands in the receiver's inbox. Whether the receiver ANSWERS is
        nobody's business but its own AI -- the sim never replies.
        Refusals are honest and one-shot (last_result), like every action.
        """
        ship = self.ships.get(ship_id)
        target = self.ships.get(to_ship_id)
        text = str(text or "").strip()
        if ship is None or target is None:
            if ship is not None:
                ship.last_result = "no_such_ship"
                self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                           reason="no_such_ship")
            return
        if ship.id == target.id:
            ship.last_result = "self_address"
            self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                       reason="self_address")
            return
        if len(text) > MAX_TEXT_CHARS:
            ship.last_result = "text_too_long"
            self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                       reason="text_too_long")
            return
        if not text:
            ship.last_result = "text_empty"
            self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                       reason="text_empty")
            return
        # HGA pointing: the dish must be free to slew at the target. In
        # TRANSIT it is committed to the navigation burn -- honest Class-C
        # limit (TZ-COMMS section 4), no new state.
        if ship.state == "TRANSIT":
            ship.last_result = "antenna_busy"
            self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                       reason="antenna_busy")
            return
        if target.state == "TRANSIT":
            ship.last_result = "target_in_transit"
            self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                       reason="target_in_transit")
            return
        d_m = self._comms_distance_m(ship, target)
        rate = rate_bps_closed(d_m)
        if rate < MIN_RATE_BPS:
            # The honest wall: interstellar P2P is DEAD at this hardware
            # (TZ-COMMS section 1: ~66 dB short at 4.37 ly). Not a bug.
            ship.last_result = "link_too_long"
            self._emit("MESSAGE_REFUSED", ship_id=ship.id,
                       reason="link_too_long",
                       distance_au=round(d_m / AU_M, 4))
            return
        arrive = self.tick + light_delay_ticks(d_m) + frame_ticks(text, rate)
        frame = {
            "from": ship.id,
            "to": target.id,
            "text": text,
            "sent_tick": self.tick,
            "sent_years": round(self.tick / TICKS_PER_YEAR, 4),
            "arrive_tick": arrive,
            "rate_bps": float(f"{rate:.3g}"),
            "distance_au": round(d_m / AU_M, 4),
        }
        self._inbound_queue().append(frame)
        ship.last_result = None  # success: the receipt is the event
        self._emit("MESSAGE_SENT", ship_id=ship.id, to=target.id,
                   arrive_tick=arrive, rate_bps=frame["rate_bps"],
                   distance_au=frame["distance_au"])

    def dispatch_bot_action(self, ship_id: str, action: Any) -> None:
        """The PUBLIC one execution path for bot/AI actions (§58: RULE and
        MANUAL share it -- no second physics).

        `action` is the Bot-contract dict: every vocabulary entry resolves
        to the SAME public method the fleet pilots always used; refusals
        come back as the sim's own verdicts (last_result / ACTION_FAILED),
        never as kernel errors. PHASE 8 night-2 fix: `refine_propellant`
        and `skim_belt` are now reachable (they were shadowed/missing in
        the inline dispatcher), and the AI protocol's action vocabulary
        matches the REAL Bot contract (`drone_send`).
        """
        ship = self.ships.get(ship_id) if isinstance(ship_id, str) else None
        if not isinstance(action, dict) or "type" not in action:
            self._emit("BOT_ERROR", ship_id=ship_id, error=f"bad action: {action!r}")
            return
        if ship is None:
            self._emit("BOT_ERROR", ship_id=ship_id, error="no such ship")
            return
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
        elif atype == "refine_propellant":
            # Onboard ISRU: hold ore -> propellant (p-smelter, 2026-12-06).
            self.refine_propellant(ship.id)
        elif atype == "load_depot":
            self.load_depot(ship.id, action.get("kg"))
        elif atype == "jettison":
            # Owner bug 2026-12-03: vent cargo that strands the probe.
            # The sim clamps the amount and keeps the ledger honest.
            self.jettison(ship.id, action.get("kg"))
        elif atype == "jettison_stage":
            # Э4 (TZ §3.3): shed the bottom stack stage (the pilot's stack
            # decision; the bus never sheds -- the sim validates it).
            self.jettison_stage(ship.id)
        elif atype == "recycle_stage":
            # Э4 (TZ §3.3, Q4 approved): demount the bottom stage into the
            # hold (real mass moves dry -> hold; the hold cap referees).
            self.recycle_stage(ship.id)
        elif atype == "detach_stage":
            # TZ-STAGE-OBJECTS slices 5+6 (§6.5 п.7): demount the bottom
            # attached stage into the CARRIED state -- passive mass, its
            # books and its mass stay aboard, it stops firing.
            self.detach_stage(ship.id)
        elif atype == "reattach_stage":
            # The LIFO mirror: the top carried stage returns to firing.
            self.reattach_stage(ship.id)
        elif atype == "pump_stage":
            # B-7 (TZ-CORE-1-VARIANT-B §11): pump propellant UP the
            # coaxial stack through the declared cross_feed manifold --
            # the pilot's fuel-management move (bottom->up, substance-
            # checked, bus-window paced, 2% loss). Refusals come back
            # as ACTION_FAILED verdicts like every other action.
            self.pump_stage(
                ship.id,
                action.get("from_stage"),
                action.get("to_stage"),
                action.get("kg"),
                action.get("slot", 1),
            )
        elif atype == "recycle_scrap":
            # PHASE 10-3 item 2 (TZ-SIM-DEEPENING section 14): the recycling
            # PROCESS -- structural scrap -> feedstock, opened by proven
            # practice (the gate reads the fleet's chain_service_record).
            # TZ-STAGE-OBJECTS slice 7: the optional `material` selects the
            # PER-ALLOY remelt of the typed alloy_scrap (no crustal
            # dilution -- the batch IS that alloy); without it the legacy
            # untyped path runs byte-identically.
            self.recycle_scrap(
                ship.id, action.get("kg"), action.get("material")
            )
        elif atype == "refit":
            # PHYS stage 7 (§10.4): overhaul a spent drive from hold stock.
            self.refit_drive(ship.id)
        elif atype == "skim_belt":
            # VON_SMALL_BODIES: rendezvous priced with the ship's OWN exhaust.
            self.skim_belt(ship.id)
        elif atype == "overhaul_plant":
            # PHASE 7 slice: QC maintenance -- rebuild the replicator
            # plant when its lot quality no longer clears the R floor.
            self.overhaul_plant(ship.id)
        elif atype == "refine_ore":
            # PHASE 7 deeper (production.py): ore -> refined feedstock.
            self.refine_ore(ship.id, action.get("kg"))
        elif atype == "smelt_materials":
            # PHASE 7 deeper: one selective extraction pass.
            self.smelt_materials(ship.id, str(action.get("material", "")), action.get("kg"))
        elif atype == "fabricate_part":
            # PHASE 7 deeper: machine a named spare part / rig.
            self.fabricate_part(ship.id, str(action.get("kind", "")))
        elif atype == "repair_panels":
            # PHASE 7 deeper (ремонт): new panels from fabricated spares.
            self.repair_panels(ship.id)
        elif atype == "reseal_tank":
            # PHASE 7 deeper (ремонт): fabricated tank seal kit.
            self.reseal_tank(ship.id)
        elif atype == "transmit":
            # N24 (TZ-COMMS): one radio frame to a peer probe. The sim
            # carries the physics (light delay, link budget); the ANSWER
            # is the receiving pilot's own decision, never the sim's.
            self.transmit_message(
                ship.id, str(action.get("to_ship", "")),
                str(action.get("text", "")),
            )
        else:
            self._emit("BOT_ERROR", ship_id=ship.id, error=f"unknown action type: {atype}")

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
            # PHASE 8 (vnp_sim/ai, gate AI_RUNTIME): the deterministic
            # pilot's decision is TEMPLATED into the agent's thought ring
            # and the effectiveness counters. The action itself is not
            # touched -- the fleet path stays byte-identical.
            from vnp_sim.ai import AI_RUNTIME
            from vnp_sim.ai.runtime import record_decision

            if AI_RUNTIME:
                record_decision(self, ship, obs, action)
            if not action:
                continue
            try:
                self.dispatch_bot_action(ship.id, action)
            except Exception as exc:
                # H1 (night 23): a bot action must never kill the kernel
                # (the module's containment promise); decide() already had
                # its quarantine -- the dispatch path has it too now.
                self._emit("BOT_ERROR", ship_id=ship.id, error=str(exc))

    # apply_design (the inheritance firewall) moved to universe/
    # reproduction.py (P3-T3): it arrives with the ReproductionMixin.
    # ---------------- ticking ----------------
    def step(self, ticks: int = 1, extra_active_planet: str | None = None) -> None:
        """Advance the clock; arrivals always, surfaces/bots when not warping."""
        if ticks > WARP_FAST_THRESHOLD:
            self._step_fast(ticks, extra_active_planet)
            return
        # Performance (2026-12-12, instructions.md #35): attribute lookups
        # hoisted out of the per-tick loop; the drone scan is skipped when
        # no drone is in flight (empty dict iterates zero times anyway --
        # semantics untouched). Every expression kept in the same order so
        # float results stay byte-identical.
        age_panels = self._age_ship_panels
        resolve_flyby = self._resolve_flyby
        arrive = self._arrive
        drone_arrive = self._drone_arrive
        ships = self.ships
        # N24: in-flight frames land the tick their light delay elapses.
        inbound = self._inbound_queue()
        for _ in range(ticks):
            tick_now = self.tick = self.tick + 1
            for ship in ships.values():
                age_panels(ship, 1)
                if (ship.state == "TRANSIT" and ship.flyby_tick
                        and not ship.flyby_done
                        and tick_now >= ship.flyby_tick):
                    resolve_flyby(ship)
                if ship.state == "TRANSIT" and tick_now >= ship.arrival_tick:
                    arrive(ship)
            if self.drone_flights:
                for flight in list(self.drone_flights.values()):
                    if tick_now >= flight.arrival_tick:
                        drone_arrive(flight)
            if inbound:
                self._deliver_inbound_into(inbound, tick_now)
            if tick_now % DECIDE_EVERY_TICKS == 0:
                self._run_bot_decisions()
                self.maintain_rovers()
                self._cryo_drift_scan()
                self._check_fleet_mortality()
            active = {s.planet_id for s in ships.values() if s.state == "LANDED"}
            if extra_active_planet:
                active.add(extra_active_planet)
            for pid in sorted(active):
                self._advance_surface(pid, 1, tick_now)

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
        inbound = self._inbound_queue()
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
                # PHASE 4 completion: a flyby is a physically fixed horizon
                # too -- the fallback walk must land on it exactly (§6.6).
                arrivals += [
                    s.flyby_tick
                    for s in self.ships.values()
                    if s.state == "TRANSIT" and s.flyby_tick
                    and not s.flyby_done and s.flyby_tick > self.tick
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
                if (ship.state == "TRANSIT" and ship.flyby_tick
                        and not ship.flyby_done
                        and self.tick >= ship.flyby_tick):
                    self._resolve_flyby(ship)
                if ship.state == "TRANSIT" and self.tick >= ship.arrival_tick:
                    self._arrive(ship)
            for flight in list(self.drone_flights.values()):
                if self.tick >= flight.arrival_tick:
                    self._drone_arrive(flight)
            if inbound:
                self._deliver_inbound_into(inbound, self.tick)
            if analytic and released:
                self._assert_transits_released(released)
            if self.tick >= next_decide:
                self._run_bot_decisions()
                self.maintain_rovers()
                self._cryo_drift_scan()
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
            elif record.kind == SHIP_FLYBY:
                ship = self.ships.get(record.params.get("ship_id", ""))
                if (ship is not None and ship.state == "TRANSIT"
                        and not ship.flyby_done):
                    raise AssertionError(
                        f"§6.6: scheduler released {record.id} at "
                        f"{record.t_min} but ship {ship.id} has not flown "
                        f"its assist (flyby {ship.flyby_tick})"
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

    # _arrive (arrival resolution) moved to universe/fleet.py (P3-T5):
    # it arrives with the FleetMixin.
    def _emit(self, event: str, **data: Any) -> None:
        self.pending.append({"event": event, "tick": self.tick, **data})

    def drain_events(self) -> list[dict[str, Any]]:
        out, self.pending = self.pending, []
        return out

    # ---------------- historical high-water marks (Э1, TZ §5.2) ----------------
    def _hwm_registry(self) -> dict[str, Any]:
        """The milestones_high registry, bootstrapping legacy pickles once.

        A sim unpickled from a pre-Э1 save carries no registry: this
        bootstraps it from the CURRENT living-population scan (the same
        numbers the gate would have read pre-Э1) and from then on the
        registry is the sole monotone truth.
        """
        hwm = getattr(self, "milestones_high", None)
        if not isinstance(hwm, dict) or "stars" not in hwm:
            stars, gens = _living_milestones(self)
            hwm = {"stars": set(stars), "generations": int(gens)}
            self.milestones_high = hwm
        return hwm

    def note_star_reached(self, star_id: str) -> None:
        """Record a reached star in the historical registry (monotone, Э1).

        Called by FleetMixin._arrive (the physical arrival) and by spawn
        (a probe born at a star is a fleet presence there). Never decreases.
        """
        hwm = self._hwm_registry()
        hwm["stars"].add(str(star_id))

    def note_generation(self, gen: int) -> None:
        """Record a born generation in the historical registry (monotone, Э1)."""
        hwm = self._hwm_registry()
        hwm["generations"] = max(int(hwm.get("generations") or 1), int(gen))

    # ---------------- display helpers (viewer/gateway) ----------------
    def tech_progress(self) -> dict[str, Any]:
        """The fleet's technology-ladder status (PHASE 10 slice 2; TZ §1).

        ONE source for the numbers every consumer shows: evolution_report,
        the gateway snapshot (additive block) and the gated AI design_guide.
        Public facts only (I-1/I-8: the viewer and the agent observe, the
        world decides): the earned tier, the proven-experiment ledger against
        the named thresholds, the per-family proven-build maturity and the
        milestones the gate still needs.

        Э1 (TZ-MULTISTAGE-TECH §5.2): `milestones` are the HISTORICAL
        high-water marks the gate actually reads (a fleet keeps its credit
        when carriers die); `population_now` is the LIVING spread. Before
        this slice the single "milestones" block showed the living numbers
        under historical-sounding names -- both are published now, and the
        gate input is the monotone registry.
        """
        stars_now, gens_now = _living_milestones(self)
        stars_hwm, gens_hwm = fleet_milestones(self)
        from vnp_sim.engineering.production import electronics_proven, recycling_proven

        return {
            "tier": tech_level(self),
            "experiments_proven": int(getattr(self, "tech_experiments", 0)),
            "experiments_required": {"tier_3": TECH_EXP_T3, "tier_4": TECH_EXP_T4},
            "milestones": {"stars_reached": len(stars_hwm), "generations": gens_hwm},
            "population_now": {"stars": len(stars_now), "generations": gens_now},
            "engine_maturity": dict(getattr(self, "engine_maturity", {}) or {}),
            # Э6 (PHASE 10-3): the successful-operation ledger per family --
            # the operational-experience half of the family's proven practice
            # (the defect-odds input; NOT a gate input at this stage).
            "engine_service_record": dict(
                getattr(self, "engine_service_record", {}) or {}
            ),
            # PHASE 10-3 item 2 (TZ-SIM-DEEPENING §14): the production-chain
            # proven-practice ledger + the PROCESS gates it opens (additive;
            # legacy consumers see the old keys byte-identical).
            "chain_service_record": dict(
                getattr(self, "chain_service_record", {}) or {}
            ),
            "processes_proven": {
                "recycling": recycling_proven(
                    getattr(self, "chain_service_record", None)
                ),
                # PHASE 10-3 item 3 (TZ-SIM-DEEPENING §15): the SECOND
                # discoverable process -- the wafer line. Additive key in
                # the additive dict (the §14 consumers read "recycling"
                # unchanged).
                "electronics": electronics_proven(
                    getattr(self, "chain_service_record", None)
                ),
                # PHASE 10-3 item 4 (§19): the rover line's own count
                # (additive key).
                "rover_builds": int(
                    (getattr(self, "chain_service_record", None) or {}).get(
                        "rover", 0
                    )
                ),
            },
        }

    def evolution_report(self) -> dict[str, Any]:
        """Lineage state for the viewer / an external agent's selection loop.

        `best` is the genome of the fittest living probe: an agent that wants to
        run its own evolution over the API reads this, mutates it on its side
        and hands the result back through the build action's `design`.
        """
        ranked = sorted(self.ships.values(), key=fitness, reverse=True)
        best = best_genome(self)
        # Э1 (TZ-MULTISTAGE-TECH §5.2): the HISTORICAL milestones the gate
        # reads, plus the honest POPULATION-NOW spread. The legacy
        # `stars_reached`/`generations` keys stay exactly what they were
        # (a scan of the LIVING ships -- additive compatibility for the
        # existing viewers); the monotone credit lives under `milestones`.
        stars_hwm, gens_hwm = fleet_milestones(self)
        stars_now, gens_now = _living_milestones(self)
        from vnp_sim.engineering.production import (
            electronics_proven,
            recycling_proven,
        )

        report = {
            "tick": self.tick,
            "years": round(self.years, 3),
            "tech_level": tech_level(self),
            # PHASE 10 slice 2: the proven-experiment ledger behind the tier
            # (TZ-SIM-DEEPENING §1) -- the selection loop sees WHY a study
            # drive is (not) buildable yet.
            "tech_experiments": int(getattr(self, "tech_experiments", 0)),
            "engine_maturity": dict(getattr(self, "engine_maturity", {}) or {}),
            # Э6 (PHASE 10-3): the families' successful-operation ledger
            # (additive observability of the defect-odds experience input).
            "engine_service_record": dict(
                getattr(self, "engine_service_record", {}) or {}
            ),
            # PHASE 10-3 item 2 (§14): additive chain ledger + process gates.
            "chain_service_record": dict(
                getattr(self, "chain_service_record", {}) or {}
            ),
            "processes_proven": {
                "recycling": recycling_proven(
                    getattr(self, "chain_service_record", None)
                ),
                # PHASE 10-3 item 3 (§15): the wafer line gate (additive).
                "electronics": electronics_proven(
                    getattr(self, "chain_service_record", None)
                ),
                # PHASE 10-3 item 4 (§19): the rover line's own count
                # (additive key).
                "rover_builds": int(
                    (getattr(self, "chain_service_record", None) or {}).get(
                        "rover", 0
                    )
                ),
            },
            "generations": max((s.gen for s in self.ships.values()), default=1),
            "stars_reached": sorted({sid for s in self.ships.values() for sid in s.visited_stars}),
            # Э1: historical high-water marks (monotone) vs the living fleet.
            "milestones": {"stars_reached": len(stars_hwm), "generations": gens_hwm},
            "population_now": {"stars": len(stars_now), "generations": gens_now},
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
        # PHASE 9 (§59.4-5 acceptance evidence; owner gate): the MEMORY
        # evolution verdicts in the same report -- additive `ai` key, so a
        # closed gate leaves the dict byte-identical (the golden contract).
        from vnp_sim.ai import AI_RUNTIME
        from vnp_sim.ai.memory import ai_fitness

        if AI_RUNTIME:
            mem_ships = [
                s
                for s in self.ships.values()
                if isinstance(getattr(s, "ai_memory", None), dict) and s.ai_memory
            ]
            spec: dict[str, int] = {}
            degraded = 0
            for s in mem_ships:
                role = s.ai_memory.get("role")
                if role:
                    spec[role] = spec.get(role, 0) + 1
                if s.ai_memory.get("degraded"):
                    degraded += 1
            fits = sorted(mem_ships, key=ai_fitness, reverse=True)
            report["ai"] = {
                "agents": len(mem_ships),
                "degraded": degraded,
                "specialization": spec,
                "fitness_best": ai_fitness(fits[0]) if fits else None,
                "fitness_avg": (
                    round(sum(ai_fitness(s) for s in fits) / len(fits), 1) if fits else None
                ),
                "lineage": [
                    {
                        "id": s.id,
                        "gen": s.gen,
                        "ai_fitness": ai_fitness(s),
                        "children": s.children,
                        "refusal_weight": round(
                            float(sum(s.ai_memory.get("refusals", {}).values())), 2
                        ),
                        "role": s.ai_memory.get("role"),
                        "inherited_from": s.ai_memory.get("inherited_from"),
                    }
                    for s in fits[:8]
                ],
            }
        return report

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
