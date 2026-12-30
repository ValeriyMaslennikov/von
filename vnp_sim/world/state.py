"""WorldState v1: the single truth object (PLAN.md P1-T04, 4.10, P2-T05; spec 1.1, 2, 9, 10).

Truth lives exactly here (invariant I-1): terrain, deposits, environment, unit
positions/energy/cargo/parts, wrecks. Units receive only frozen snapshots; brains
return proposals that THIS module validates and executes — agent-stated outcomes
are never trusted (spec 23). Only the world/ package may mutate any of this state.

Implements: P1-T01/T02/T04/T06 (planet, resources, save/load, cycles), the
VIS-T03/P2 action slice (move/mine/salvage/return/unload/wait, brownout,
starvation), P2-T01 (per-part wear/failure records), P2-T05 (damage model:
impact/thermal wear; irreversible death -> wreck + salvage mass; lineage events).

Mass conservation (P1-T05, spec 17.1): deposits + cargo + stored + wrecks +
alive-unit bodies is invariant across ticks; `mass_balance_error` must stay ~0.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import math
from typing import Any

import networkx as nx
import numpy as np

from vnp_sim.core.contract import SurfaceReport
from vnp_sim.core.rng import RngRegistry
from vnp_sim.core.si import (
    TICK_SECONDS as WORLD_TICK_S,  # the world's own tick = 60 sim-seconds (the cryo home's dt)
)
from vnp_sim.core.si import TICKS_PER_YEAR  # P1-T1 single home; dose priced in sim years (§14)
from vnp_sim.protocol.models import ObservationSnapshot, UnitView, ViewerSnapshot
from vnp_sim.units import beliefs, pathfinding
from vnp_sim.units.actions import (
    Analyze,
    AnyAction,
    Dig,
    Drill,
    GprScan,
    Mine,
    MoveTo,
    NoOp,
    Refuel,
    Repair,
    ReturnHome,
    Salvage,
    Survey,
    Unload,
    Wait,
)
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.units.parts import CRITICAL_PARTS
from vnp_sim.units.unit import (
    _MATH_EXP,
    BATTERY_KWH,
    BODY_MASS_KG,
    CARGO_CAP_KG,
    DRONE_BUS_CP_J_K,
    DRONE_COOL_FLOOR_C,
    DRONE_COOL_K_PER_TICK,
    DRONE_HOT_CLAMP_C,
    DRONE_HOT_WEAR_PARTS,
    DRONE_HOT_WEAR_PER_TICK,
    DRONE_REFUEL_KG_PER_TICK,
    DRONE_REFUEL_KWH_PER_KG,
    # B-11 (TZ-CORE-1-VARIANT-B §15, night 40): the ONE source of the
    # rover's tank substance -- the drone row's own catalog projection.
    DRONE_TANK_KIND,
    HEATER_ENERGY_FLOOR_KWH,
    HEATER_KWH_PER_TICK,
    IDLE_DRAIN_PER_TICK,
    MIN_USABLE_ABUNDANCE,
    MINE_BASE_TICKS,
    MINE_COST_PER_OP,
    MINE_OP_CAP_KG,
    MINE_TICKS_PER_HARDNESS,
    MOVE_COST_PER_TILE,
    PANEL_DOSE_SCALE_YEARS,
    PANEL_EOL_LOSS,
    REPAIR_KWH_PER_WEAR,
    REPAIR_ORE_KG_PER_WEAR,
    REPAIR_WEAR_PER_TICK,
    SENSOR_RADIUS,
    SOLAR_ETA,
    SOLAR_M2,
    UNLOAD_COST,
    Unit,
    panel_health_of_dose,
)
from vnp_sim.world import deposits as deposits_mod
from vnp_sim.world import environment, sensing, weather
from vnp_sim.world import sampling as sampling_mod
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.wrecks import Wreck

_WORLD_VERSION = 4  # 4: shared crater list kept on the world (map/patch renderers)

# --- Wear model (spec 4.3 D(t+dt)=D(t)+k*dt; class-C constants, P2-T01/T05) ---
THERMAL_WEAR_PER_TICK = 5e-5  # power stress while the bus is colder than THERMAL_COLD_C
THERMAL_COLD_C = -65.0
# P2-T2: the flux at which the environment crosses the cold-stress threshold
# (temperature_c(flux) < THERMAL_COLD_C  <=>  flux < (THERMAL_COLD_C + 70)/60).
# Derived, so the analytic catch-up shares ONE definition with the stepwise path.
COLD_FLUX_MAX = (THERMAL_COLD_C + 70.0) / 60.0  # == 1/12
# P2-T2: per-tick energy constants folded for the closed-form integration:
CHARGE_KWH_PER_FLUX_TICK = SOLAR_M2 * SOLAR_ETA / 60.0  # charge at flux 1.0
# Chassis wear per tile entered (PHYS: ice fields of cold worlds are smooth —
# found by the seed-2026 sweep when a rover crossed TERRAIN_ICE; before that
# the dict only held the codes warm worlds produce).
MOVE_WEAR_BY_TERRAIN = {0: 1e-5, 1: 5e-5, 2: 2e-4, 4: 3e-6}  # chassis per tile entered
MINE_DRILL_WEAR = 3e-3  # drill per completed mining op
MINE_MANIP_WEAR = 1e-3  # manipulator per mining op
SALVAGE_MANIP_WEAR = 1e-3  # manipulator per salvage op

# --- GEO-10 slice 2 (night 67): the survey-operations runtime books ---
# The curated-material capacity of the craft's sample rack: 40 kg
# (Class-C: a 6-ton-class prospector rover caches ~40 kg of curated
# geological material -- real lander sample-return allocations are tens
# of kg; beyond this the rover must deliver, and the sample-delivery
# seam is a registered later slice).
SAMPLE_STORE_CAP_KG = 40.0
# The manipulator wear of one scoop bite (Class-C: a 0.5 kg dig-and-dump
# arm cycle strains the manipulator an order below the tonne-scale
# salvage pull -- the existing SALVAGE_MANIP_WEAR book is the anchor).
DIG_MANIP_WEAR = 2e-4
# The registry stream the GEO-10 survey operations draw their per-run
# factors and lab noise from (a NEW named stream -- lazily created from
# the episode seed the first time a survey op runs, so every legacy
# run's existing stream positions are untouched, I-3).
_GEO_RNG_STREAM = "geo_survey"

# --- Salvage (P2-T05) ---
# 2026-12-04: the manipulator is industrial-scale (6 t craft): one
# salvage op strips what a 60 kg op stripped on the scout.
SALVAGE_TICKS = 25
SALVAGE_COST_KWH = 1.2
SALVAGE_OP_CAP_KG = 1_200.0

# ISRU power gate (bug fix, 2026-12-03): the propellant plant may spend this
# tick's solar income and may draw the battery down to the SAME survival
# reserve the rover brain uses for going home (25% of the pack). Drawing past
# the reserve killed rovers outright (energy_starvation) the first night they
# synthesized fuel -- the fleet lost its miners and froze.
REFUEL_RESERVE_KWH = 0.25 * BATTERY_KWH


class WorldState:
    """Mutable world truth + action executor. Mutated only inside sim/world/."""

    scenario_id = "p4-planet-realmap"  # 4: crater list + true-scale map renderers

    def __init__(
        self,
        rngs: RngRegistry,
        params: terrain_mod.SurfaceParams | None = None,
        width: int = terrain_mod.DEFAULT_WIDTH,
        height: int = terrain_mod.DEFAULT_HEIGHT,
        env_seed: int | None = None,
    ) -> None:
        self._rngs = rngs
        self.params = params or terrain_mod.SurfaceParams()
        self.width = int(width)
        self.height = int(height)
        self.tick = 0
        # ENV-1 (TZ-SIM-DEEPENING §7): the deterministic weather ledger over
        # the registered `env:<planet_id>` stream of the EPISODE seed (a
        # stream independent of `surface:<pid>` -- the weather never consumes
        # the terrain/unit draws). Gate closed (or no env seed passed -- every
        # historical call shape): the ledger is None and NOTHING changes
        # (the witness hash pins the closed-gate bytes). The period comes
        # from the planet's own data when the caller supplies it.
        self._env_seed = env_seed
        self._weather = None  # lazy: WeatherLedger once the period is known
        self._weather_period_days: float | None = None
        self._weather_planet_id: str | None = None
        # Night 26: the body's own atmosphere facts (set_weather_period);
        # None/"" keep the martian-analog ledger of the historical shapes.
        self._weather_atmosphere: str | None = None
        self._weather_composition: str = ""
        self._weather_pressure_bar: float | None = None
        # B-3 / V-11 (cycle 4 2026-12-35): the crust's H2O mass share the
        # depot plant electrolyzes (None = no measured chemistry -> the
        # pre-N26 class-C 1:1 conversion every legacy world replays on;
        # 0.0 = a measured DRY crust -> the plant refuses honestly).
        # Attached by the sim's get_surface (the set_weather_period
        # pattern); direct WorldState constructions keep None.
        self._crust_water_wt: float | None = None
        # Physical size of one grid cell (km). The equirectangular grid is
        # 2:1 (width = 2*height), so x and y cells match at the equator.
        # Rover travel time is distance / speed, not a fixed number of
        # ticks per tile: a 136 km cell at 5 km/h is ~27 h, not 3 min
        # (owner 2026-12-05: check the dimensions).
        self.cell_km_x = 2.0 * math.pi * self.params.radius_km / self.width
        self.cell_km_y = math.pi * self.params.radius_km / self.height

        # Planet (P1-T01/T02): the WHOLE sphere as an equirectangular grid
        # [x=lon, y=lat]; physical relief scales with gravity (spec 2.3).
        # `craters` is the shared impact population: the survey map and the
        # local 3D patch re-render it at their own resolution (mapgen.py,
        # invariant I-3: no extra draws from the surface's rng streams).
        self.heights, self.mare, self.rough, self.craters = (
            terrain_mod.generate_surface(rngs, self.width, self.height, self.params)
        )
        self.terrain = terrain_mod.classify_terrain(self.heights, self.rough, self.params)
        # Deposits BEFORE the site pick (2026-12-06): the landing site is
        # chosen by ORBITAL SURVEY -- safety first, then proximity to usable
        # ore (a base 130 cells from the nearest deposit cannot mine; the
        # frozen-fleet diagnosis). The site stays fixed afterwards.
        #
        # GEO-8 (night 66, VON_CAUSAL_GEO): the DERIVED world. When the
        # transient planet_ref is present AND the causal gate is open,
        # the P1-T05 grid is no longer an independent generator: the
        # typed geological stack (history -> provinces -> typed deposits)
        # builds FIRST, and the grid DERIVES from it
        # (deposits.derive_deposits) -- one geological truth per planet
        # (TZ PART XX 57.1/58). Gate closed, or no planet_ref (every
        # historical call shape, tests, scenario harnesses): the legacy
        # generator verbatim, byte-identical.
        self._derived_surface_kg: dict[str, float] = {}
        self._typed_map: object | None = None
        _planet = getattr(self.params, "planet_ref", None)
        _causal = False
        if _planet is not None:
            from vnp_sim.core import gates as gates_mod

            _causal = bool(gates_mod.CAUSAL_GEO)
        if _causal:
            from vnp_sim.world import geology as geo_mod
            from vnp_sim.world import ore_deposits as od_mod

            _h = geo_mod.geological_history(_planet, self._rngs.episode_seed)
            _pm = geo_mod.partition_provinces(
                _planet,
                _h,
                heights_km=self.heights,
                mare=self.mare,
                terrain_classes=self.terrain,
                episode_seed=self._rngs.episode_seed,
                craters=tuple(self.craters),
            )
            _tmap = od_mod.generate_typed_deposits(
                _planet, _h, _pm, episode_seed=self._rngs.episode_seed
            )
            (
                self.deposit_fields,
                self.deposit_ids,
                self.deposit_abundance,
                self._derived_surface_kg,
            ) = deposits_mod.derive_deposits(
                self._rngs,
                self.terrain,
                self.mare,
                _tmap,
                self.params.chemistry,
                self.params.age_gyr,
            )
            self._typed_map = _tmap
        else:
            self.deposit_fields, self.deposit_ids, self.deposit_abundance = (
                deposits_mod.generate_deposits(
                    rngs,
                    self.terrain,
                    mare=self.mare,
                    resource_rich=self.params.resource_rich,
                    # Night 26: the body's own crust chemistry scales ore mass
                    # (empty tuple on every legacy/unknown body -> scale 1.0,
                    # byte-identical grid).
                    chemistry=self.params.chemistry,
                )
            )
        # GEO-4 (night 62): the landing site is chosen off the ORBITAL
        # SURVEY map -- the ship's one measured pass (footprint averaging,
        # counting noise, censoring below the detection limit), never the
        # raw ore grid. The baseline audit's leak (1.6/9: the "orbital
        # survey" read the seeded truth verbatim) closes here; safety
        # still dominates the score, the survey only breaks ties.
        self._sense_cache: tuple | None = None  # per-window derived state
        self._sense_kinds: np.ndarray | None = None  # derived id->kind table
        self.landing_site = terrain_mod.pick_landing_site(
            self.terrain,
            self.heights,
            sensing.orbital_survey_map(
                self.deposit_abundance, self._rngs.episode_seed
            ),
        )
        self._graph: nx.Graph = pathfinding.build_graph(self.terrain)

        # Environment (P1-T06).
        self.sun_flux, self.sun_angle_rad = environment.sun_state(0, 1440)
        self.temperature_c = environment.temperature_c(self.sun_flux)

        # Units, wrecks and the base store (P2 slice).
        self.units: dict[str, Unit] = {}
        self.wrecks: dict[int, Wreck] = {}
        self.stored_kg: dict[str, float] = {k: 0.0 for k in deposits_mod.RESOURCE_KINDS}
        # B-1 (canon §21.3, 2026-12-49): the DEPOT's parcel water books --
        # (booked mass, water kg) per ore kind; the mined parcels carry
        # their OWN water share, mixing is mass-weighted and conservative;
        # the unbooked mass (legacy ore, test seeds) keeps the body's
        # registered share (the documented fallback). Empty dicts = the
        # pre-B-1 legacy (byte-identical).
        self.stored_book_kg: dict[str, float] = {}
        self.stored_water_kg: dict[str, float] = {}
        # GEO-6 (night 64, gated VON_TYPED_MINING): the DEPOT's typed
        # COMPOSITION books -- per ore kind, {VON material: realized kg}
        # priced at the demonstrated route share (engineering/refinery.py)
        # -- and the STRUCTURAL share of the booked water (the hydrate
        # fraction of the parcel: prices the dehydration premium at the
        # seams). The same B-1 provenance pattern, extended; empty dicts =
        # the pre-GEO-6 legacy (the CRUST_FRACTION fallback).
        self.stored_contained_kg: dict[str, dict[str, float]] = {}
        self.stored_water_struct_kg: dict[str, float] = {}
        # GEO-6: the typed parcels' OWN mass basis per kind (the composition
        # rides it; the water book is NOT the basis -- dry deposits carry
        # metal too).
        self.stored_typed_kg: dict[str, float] = {}
        # GEO-6: the TYPED truth attach (set_typed_deposits -- the sim
        # calls it under the gate; None = no typed layer, the background
        # composition everywhere, byte-identical legacy behavior).
        self._typed_deposits = None
        self._typed_index: dict[str, Any] = {}
        self._typed_cells: dict[tuple[int, int], str] = {}
        # GEO-10 slice 2 (night 67): the stratigraphic truth attach (the
        # set_typed_deposits idiom -- pure data, NEVER serialized, the
        # sim re-attaches from the seed at the next get_surface; None =
        # no subsurface truth -> every survey verb refuses
        # `no_subsurface_model` honestly). The cell->column resolver
        # (the province grid) rides with it.
        self._subsurface: Any = None
        self._subsurface_grid: Any = None
        # GEO-10 slice 2: the curated-geology mass books. The material
        # the scoop/drill recovers comes from the UNTRACKED geological
        # column (the ore GRID is the extractable-mass carrier the Mine
        # op consumes; a science bite is background geology), so the
        # ledger needs the same credit the spawned-unit bodies use:
        # curated kg booked IN at the take, lab-consumed kg booked OUT at
        # the analysis. Both 0.0 on every legacy path (float-exact).
        self._curated_geology_kg = 0.0
        self._lab_consumed_kg = 0.0
        # GEO-12 slice 2b (night 67): the DEEP-MINING books. Deep typed
        # bodies (access_class 'deep') never express in the legacy grid
        # (the GEO-8 pin) -- they are an UNTRACKED geological reservoir
        # until a deep rig physically extracts rock. The depletion
        # ledger {did: drawn ore kg} and the drilled-hole book
        # {hole_key: drilled depth} are WORLD STATE (they persist; the
        # drawn ore is a fact of history -- the typed map itself stays
        # the pure rebuilt-from-seed truth, only the LEDGER rides the
        # save). Both empty on every legacy path (the additive idiom).
        self._typed_drawn_kg: dict[str, float] = {}
        self._deep_holes: dict[str, dict] = {}
        # GEO-8: the DERIVED world carries its typed map from construction
        # (the grid was derived FROM it) -- attach immediately so the
        # books' seams (_typed_deposit_at) see the same truth that shaped
        # the grid. The legacy world attaches from the sim's surface seam.
        if self._typed_map is not None:
            self.set_typed_deposits(self._typed_map)
        self._spawn_counter = 0
        self._wreck_counter = 0
        self._last_draw: dict[str, float] = {}  # per-kind rollback record
        # GEO-6: the typed books' drawn companions (same rollback rule)
        self._last_draw_contained: dict[str, dict[str, float]] = {}
        self._last_draw_typed: dict[str, float] = {}
        self._last_draw_struct: dict[str, float] = {}
        self._spawned_bodies = 0
        self._spawned_body_mass = 0.0  # mass credited to scripted G0 units
        self._exported_kg = 0.0  # mass that left this surface (e.g. rover boarding)
        self._imported_kg = 0.0  # mass that arrived living (DRONE-F hop arrival)
        self._pending: list[dict[str, Any]] = []  # events raised outside advance()
        self._initial_mass_kg = float(self.deposit_abundance.sum())

    # ---------------- Environment ----------------
    def _advance_environment(self, tick: int) -> None:
        self.tick = tick
        # Performance (2026-12-12): precomputed sol table -- identical floats
        # to environment.sun_state(tick, 1440) (the table is that formula),
        # without the per-tick trig (instructions.md #35).
        self.sun_flux, self.sun_angle_rad = environment.sun_state_sol(tick)
        self.temperature_c = environment.temperature_c(self.sun_flux)
        # ENV-1: the gate-open weather (a dust storm dims the insolation, a
        # cold wave shifts the temperature). Gate closed: the ledger is None
        # and these lines do not exist -- byte-identical.
        self._ensure_weather()
        if self._weather is not None:
            w = self._weather.at(tick // weather.SOL_TICKS)
            if w.flux_mult != 1.0:
                self.sun_flux = self.sun_flux * w.flux_mult
            if w.temp_delta_c != 0.0:
                self.temperature_c = self.temperature_c + w.temp_delta_c

    def _ensure_weather(self) -> None:
        """Build the weather ledger lazily (ENV-1; gate + env seed + period).

        The ledger is forward-only and replays deterministically from sol 0,
        so rebuilding it on LOAD (or at any later tick) reproduces the exact
        draw sequence -- a save/resume is byte-identical without persisting
        the RNG state.
        """
        if self._weather is not None:
            return
        if not weather.ENV_STOCH or self._env_seed is None:
            return
        if self._weather_period_days is None or self._weather_planet_id is None:
            return
        self._weather = weather.WeatherLedger(
            self._env_seed,
            self._weather_planet_id,
            self._weather_period_days,
            atmosphere=self._weather_atmosphere,
            composition=self._weather_composition,
            pressure_bar=self._weather_pressure_bar,
        )

    def set_crust_water_wt(self, water_wt: float | None) -> None:
        """Attach the body's measured H2O crust share (B-3 / V-11).

        None (and every historical call shape that never reaches this
        method) keeps the class-C 1:1 ore->propellant convention; a
        measured share (including 0.0 -- a dry crust) switches the
        depot plant onto the honest electrolysis stoichiometry. Pure
        data: no streams, no RNG, no behavior outside the refuel seam.
        """
        self._crust_water_wt = (
            None if water_wt is None else max(0.0, float(water_wt))
        )

    def set_typed_deposits(self, tmap) -> None:
        """GEO-6 (night 64): attach the body's TYPED deposit map (truth side).

        Called by the sim's surface seam under the VON_TYPED_MINING gate:
        the map was drawn from ``geo:<planet_id>:deposits`` of the EPISODE
        seed (ore_deposits.generate_typed_deposits -- no surface stream
        ever consumed), so the attach itself is PURE DATA. The cell->deposit
        footprint index derives by the fixed geometric rule
        (ore_deposits.deposit_footprints -- a deterministic BFS from the
        deposits' own center/area facts, nothing new is drawn, nothing
        needs persisting: a pickled world keeps the attach, a
        JSON-restored world rebuilds it at the next attach). The legacy
        abundance grid -- the P1-T05 mass carrier -- is untouched.
        """
        if tmap is None:
            self._typed_deposits = None
            self._typed_index = {}
            self._typed_cells = {}
            return
        from vnp_sim.world import ore_deposits as od

        self._typed_deposits = tmap
        self._typed_index = {d.did: d for d in tmap.deposits}
        self._typed_cells = od.deposit_footprints(tmap, self.width, self.height)

    def set_subsurface(self, model, province_grid=None) -> None:
        """GEO-10 slice 2 (night 67): attach the body's stratigraphic model.

        The set_typed_deposits idiom: PURE DATA -- the sim's
        ``subsurface_for`` derives the model from the EPISODE seed's
        ``geo:`` streams plus the geo-stack cache (no surface stream
        ever consumed), so the attach itself changes nothing else; it is
        NEVER serialized (a save/load world keeps the honest None until
        the next attach, exactly like the typed layer). ``model=None``
        detaches (every survey verb then refuses
        ``no_subsurface_model`` -- the honest no-truth answer).

        ``province_grid`` is the cell->column resolver: the
        ``geology.ProvinceMap.grid`` array of the SAME partition the
        model's columns were built from (a column's ``province_pid`` IS
        that grid's value); without it the model cannot be resolved
        per cell and the verbs refuse just as honestly.
        """
        self._subsurface = model
        self._subsurface_grid = (
            None if province_grid is None else np.asarray(province_grid)
        )

    def _geo_column(self, x: int, y: int):
        """The stratigraphic column under a cell (None = no model attached)."""
        if self._subsurface is None or self._subsurface_grid is None:
            return None
        grid = self._subsurface_grid
        return self._subsurface.column_at(
            int(grid[int(x) % self.width, int(y)])
        )

    def _typed_deposit_at(self, x: int, y: int):
        """The typed deposit EXPRESSING at a cell (truth-side read; None = background).

        A DEEP deposit (access_class 'deep' -- top of the body below the
        scoop's reach) does NOT express in the surface-near mass the
        legacy grid carries: the cell keeps the background composition
        and the deep body stays the registered GEO-7 deep-drill
        extension. The footprint index clips/wraps the coordinates the
        same way the grid does (x antimeridian wrap).
        """
        if self._typed_deposits is None:
            return None
        did = self._typed_cells.get((int(x) % self.width, int(y)))
        if did is None:
            return None
        d = self._typed_index.get(did)
        if d is not None and d.access_class != "deep":
            return d
        return None

    def typed_deep_at(self, x: int, y: int):
        """GEO-12 slice 2b: the DEEP typed body under a cell (None = none).

        The deliberate twin of ``_typed_deposit_at``: where the surface
        seam EXCLUDES deep bodies (they never express in the grid -- the
        GEO-8 pin), the deep-mining seam resolves EXACTLY those. A deep
        body is reachable ONLY through this seam: the probe's knowledge
        of it comes from the GPR anomaly echo (GEO-10) and the rig's
        own bit, never from the abundance grid.
        """
        if self._typed_deposits is None:
            return None
        did = self._typed_cells.get((int(x) % self.width, int(y)))
        if did is None:
            return None
        d = self._typed_index.get(did)
        if d is not None and d.access_class == "deep":
            return d
        return None

    def deep_hole_key(self, x: int, y: int, did: str) -> str:
        """The drilled-hole book's key: one hole per (cell, body) pair."""
        return f"{did}@{int(x) % self.width},{int(y)}"

    def deep_hole_depth(self, x: int, y: int, did: str) -> float:
        """The drilled depth of the hole at (cell, body); 0.0 = no hole."""
        hole = self._deep_holes.get(self.deep_hole_key(x, y, did))
        return float(hole["depth_m"]) if hole else 0.0

    def open_deep_hole(self, x: int, y: int, did: str, depth_m: float) -> None:
        """Record a drilled hole (world state; rides the save)."""
        if depth_m <= 0.0:
            return
        self._deep_holes[self.deep_hole_key(x, y, did)] = {
            "x": int(x) % self.width, "y": int(y),
            "did": str(did), "depth_m": float(depth_m),
        }

    def overburden_drill_minutes(self, x: int, y: int, depth_m: float) -> float:
        """The honest drilling time through the overburden (minutes).

        The library's own penetration model over the REAL stratigraphic
        column (the batch-A subsurface attach): every layer above the
        body contributes thickness / penetration_rate(strength, power).
        Without an attached model the honest Class-C hard-rock floor
        (150 MPa, the library's own band) -- the refusal would hide
        physics, the estimate never does.
        """
        from vnp_sim.world import sampling as sampling_mod

        column = self._geo_column(x, y)
        minutes = 0.0
        depth_left = float(depth_m)
        if column is not None:
            for layer in column.layers:
                if depth_left <= 0.0:
                    break
                thick = min(layer.bottom_m - layer.top_m, depth_left)
                rate = sampling_mod.penetration_rate_m_per_min(
                    layer.strength_mpa, sampling_mod.DEEP_RIG.power_w
                )
                minutes += thick / rate if rate > 0.0 else float("inf")
                depth_left -= thick
            if depth_left <= 0.0:
                return minutes
        # no model (or the column shallower than the body -- the deep
        # basement below the modeled column): the Class-C hard-rock rate
        rate = sampling_mod.penetration_rate_m_per_min(
            150.0, sampling_mod.DEEP_RIG.power_w
        )
        return minutes + depth_left / rate

    def draw_typed_deep(self, did: str, kg: float) -> dict | None:
        """GEO-12 slice 2b: draw ore rock from a DEEP typed body.

        The depletion ledger's ONE choke point: the take is clamped to
        the body's REMAINING ore mass (drawn book vs the drawn ore_mass
        truth -- a depleted body refuses honestly at zero, never a
        negative reservoir), and the parcel's realized content is the
        GEO-3 stoichiometry (realized_contained -- the same pure
        function the surface mining seam consumes). The drawn mass
        leaves the UNTRACKED geological reservoir for the caller's
        container (the ship's hold books it; the surface mass ledger is
        untouched -- the body was never in it). Returns None for an
        unknown or non-deep body.
        """
        d = self._typed_index.get(did)
        if d is None or d.access_class != "deep":
            return None
        drawn = float(self._typed_drawn_kg.get(did, 0.0))
        remaining = max(0.0, d.ore_mass_kg - drawn)
        take = min(max(0.0, float(kg)), remaining)
        if take <= 0.0:
            return {
                "drawn_kg": 0.0,
                "remaining_kg": 0.0,
                "exhausted": True,
                "deposit": d,
                "contained": {},
            }
        from vnp_sim.world.ore_deposits import realized_contained

        self._typed_drawn_kg[did] = drawn + take
        return {
            "drawn_kg": take,
            "remaining_kg": remaining - take,
            "exhausted": remaining - take <= 0.0,
            "deposit": d,
            "contained": realized_contained(d.carriers, d.ore_share, take),
        }

    def depot_struct_frac(self) -> float:
        """GEO-6: the booked water's STRUCTURAL share (the mix read).

        The fraction of the depot's BOOKED parcel water that is
        mineral-bound (drawn from hydrated carriers) -- the dehydration
        premium's basis at the seams. 0.0 for an empty book; the UNBOOKED
        pile's crust water has an unknown mineral state and is NEVER
        invented (the honest floor -- the premium prices only the
        parcels whose geology the world knows).
        """
        water = sum(self.stored_water_kg.values())
        if water <= 1e-12:
            return 0.0
        struct = sum(max(0.0, float(v)) for v in self.stored_water_struct_kg.values())
        return min(1.0, struct / water)

    def set_weather_period(
        self,
        planet_id: str,
        period_days: float,
        atmosphere: str | None = None,
        composition: str = "",
        pressure_bar: float | None = None,
    ) -> None:
        """Attach the planet's local year (ENV-1); builds the ledger lazily.

        Called by the fleet's surface seam (get_surface) which knows the
        planet's orbital period. Gate closed: nothing is built, the method
        is a no-op (every historical run stays byte-identical).

        Night 26: the optional planetology channel (``atmosphere`` = the
        retained-atmosphere class, ``composition`` = the fact string,
        ``pressure_bar`` = measured/derived surface pressure) selects the
        ledger's HAZARD PROFILE (weather.py). None keeps the original
        martian-analog behavior for every legacy call shape -- the pinned
        env streams of the battery's legacy worlds replay byte-identically.
        """
        if not weather.ENV_STOCH or self._env_seed is None:
            return
        self._weather_period_days = float(period_days)
        self._weather_planet_id = str(planet_id)
        # Planetology of the SAME body (stored before the ledger builds).
        self._weather_atmosphere = atmosphere
        self._weather_composition = composition
        self._weather_pressure_bar = pressure_bar
        self._ensure_weather()

    def weather_now(self) -> weather.WeatherState | None:
        """The weather state at the current tick (None = the gate is closed)."""
        self._ensure_weather()
        if self._weather is None:
            return None
        return self._weather.at(self.tick // weather.SOL_TICKS)

    # ---------------- Analytic resource catch-up (P2-T2, §6.4-6.6) ----------------
    # The warp complement: resource processes advance in closed form over the
    # span between stepwise windows, so a multi-year stride no longer freezes
    # the surface (class-C #4 lift). Everything analytic shares helpers and
    # rng streams with the stepwise path (I-3); everything without an exact
    # analytic form (movement, brains, unload/refuel/repair/salvage) stays
    # with the stepwise windows per §6.4's fallback rule.
    def _sol_tables(self) -> tuple[list[float], list[int]]:
        """Prefix sums of flux and cold-tick counts over one sol (1440 ticks).

        The environment is a pure function of the tick (world/environment,
        invariant I-5), so any window's flux integral and cold-tick count are
        exact O(1) lookups once the one-sol prefix tables exist.
        """
        cached: tuple[list[float], list[int]] | None = getattr(self, "_sol_cache", None)
        if cached is None:
            n = 1440
            flux_pref = [0.0] * (n + 1)
            cold_pref = [0] * (n + 1)
            for t in range(n):
                flux = environment._SOL_FLUX[t]
                flux_pref[t + 1] = flux_pref[t] + flux
                cold_pref[t + 1] = cold_pref[t] + (1 if flux < COLD_FLUX_MAX else 0)
            cached = (flux_pref, cold_pref)
            self._sol_cache = cached
        return cached

    def _flux_sum(self, t0: int, t1: int) -> float:
        """Exact sum of sun flux over the half-open tick interval [t0, t1)."""
        if t1 <= t0:
            return 0.0
        flux_pref, _ = self._sol_tables()
        n = 1440
        cycles, r = divmod(t1 - t0, n)
        p = t0 % n
        s = cycles * flux_pref[n]
        if p + r <= n:
            s += flux_pref[p + r] - flux_pref[p]
        else:
            s += (flux_pref[n] - flux_pref[p]) + flux_pref[p + r - n]
        return s

    def _cold_ticks(self, t0: int, t1: int) -> int:
        """Exact count of cold-stress ticks (flux < COLD_FLUX_MAX) in [t0, t1)."""
        if t1 <= t0:
            return 0
        _, cold_pref = self._sol_tables()
        n = 1440
        cycles, r = divmod(t1 - t0, n)
        p = t0 % n
        c = cycles * cold_pref[n]
        if p + r <= n:
            c += cold_pref[p + r] - cold_pref[p]
        else:
            c += (cold_pref[n] - cold_pref[p]) + cold_pref[p + r - n]
        return c

    def _catch_up_unit_interval(
        self,
        unit: Unit,
        t_from: int,
        t_to: int,
        events: list[dict[str, Any]],
        stamp_tick: int | None,
    ) -> float:
        """Closed-form per-unit resource accrual over ticks (t_from, t_to].

        Exact integrals of the per-tick stepwise terms: panel dose (flux
        integral / TICKS_PER_YEAR, §14), solar charge (the same integral
        times the post-dose panel health), idle drain, heater draw vs cold
        stress (the cold-tick count is exact; the reserve-floor clamp is a
        documented approximation), bus temperature relaxation.

        The interval is integrated per SOL-ALIGNED segment: charge and drain
        do not commute across nights -- the battery must refill through
        every day cycle before the night draws on it, exactly like the
        stepwise path does. One big charge-then-drain block over a
        multi-sol interval would book the day's income against the whole
        interval's heater bill and starve packs that never starve stepwise
        (found by the P2-T3 benchmark: power wear from phantom starvation).
        Returns the wear applied by this interval.
        """
        if t_to <= t_from:
            return 0.0
        wear = 0.0
        seg = t_from + 1
        while seg <= t_to:
            # integrate one sol-aligned chunk [seg, seg_end]
            seg_end = min(t_to, (seg // 1440) * 1440 + 1440)
            n = seg_end - seg + 1
            flux_sum = self._flux_sum(seg, seg_end + 1)
            unit.panel_dose += flux_sum / TICKS_PER_YEAR
            unit.panel_health = panel_health_of_dose(unit.panel_dose)
            unit.energy_kwh = min(
                BATTERY_KWH,
                unit.energy_kwh
                + flux_sum * CHARGE_KWH_PER_FLUX_TICK * unit.panel_health,
            )
            unit.energy_kwh = max(
                0.0, unit.energy_kwh - IDLE_DRAIN_PER_TICK * n
            )
            cold = self._cold_ticks(seg, seg_end + 1)
            if cold > 0:
                want = HEATER_KWH_PER_TICK * cold
                reserve = unit.energy_kwh - HEATER_ENERGY_FLOOR_KWH
                fed = min(want, max(0.0, reserve))
                unit.energy_kwh -= fed
                if fed < want - 1e-12:
                    # Heaters starved for part of the cold stretch: the
                    # power part takes the cold wear (the stepwise rule,
                    # clamped form).
                    starved_ticks = (want - fed) / HEATER_KWH_PER_TICK
                    amount = THERMAL_WEAR_PER_TICK * starved_ticks
                    local: list[dict[str, Any]] = []
                    self._apply_wear(unit, "power", amount, local)
                    self._stamp_and_extend(events, local, stamp_tick)
                    wear += amount
            # Bus temperature relaxes toward the environment (linear clamp
            # form; env sampled at the segment end -- approximation).
            target_c = max(DRONE_COOL_FLOOR_C, self.temperature_c)
            gap_c = target_c - unit.temp_c
            step_c = max(
                -DRONE_COOL_K_PER_TICK * n, min(DRONE_COOL_K_PER_TICK * n, gap_c)
            )
            unit.temp_c += step_c
            seg = seg_end + 1
        return wear

    def _catch_up_move_step(
        self,
        unit: Unit,
        events: list[dict[str, Any]],
        t: int,
        end: int,
        heap: list[tuple[int, int, str]],
    ) -> float:
        """One analytic cell entry at tick ``t`` (exact: movement has no rng).

        Mirrors the stepwise ``_tick_action`` move branch: pay the tile
        energy (brownout stops the walk exactly like the stepwise gate),
        enter the cell, take the terrain impact wear, and either arrive
        (path cleared, ARRIVED event) or schedule the next cell entry at
        ``t + delay``. When the next entry falls past the window, the
        remaining delay is left on the unit for the stepwise window to
        continue. Returns the wear applied.
        """
        local: list[dict[str, Any]] = []
        nxt = unit.path[unit.path_pos]
        if not unit.consume(MOVE_COST_PER_TILE):
            self._fail(unit, "brownout", local)
            unit.queue.clear()
            unit.current = None
            unit.path = None
            self._stamp_and_extend(events, local, t)
            return 0.0
        unit.x, unit.y = int(nxt[0]), int(nxt[1])
        wear = MOVE_WEAR_BY_TERRAIN[int(self.terrain[nxt])]
        self._apply_wear(unit, "chassis", wear, local)
        unit.path_pos += 1
        if unit.path_pos >= len(unit.path):
            unit.current = None
            unit.path = None
            unit.action_ticks_left = 0
            local.append(
                {"event": "ARRIVED", "unit_id": unit.id, "x": unit.x, "y": unit.y}
            )
            self._stamp_and_extend(events, local, t)
            return wear
        unit.move_delay_left = self._move_delay_for(unit, unit.path[unit.path_pos])
        unit.move_delay_total = max(1, int(unit.move_delay_left))
        t_next = t + int(unit.move_delay_left)
        if t_next <= end:
            heapq.heappush(heap, (t_next, 0, unit.id))
        else:
            # mid-delay at the window edge: leave the remaining ticks
            unit.move_delay_left = t_next - end
            unit.move_delay_total = max(1, int(unit.move_delay_left))
        self._stamp_and_extend(events, local, t)
        return wear

    def catch_up(
        self, n_ticks: int, end_tick: int, *, fingerprint: bool = False
    ) -> SurfaceReport:
        """Advance the surface's resource layer analytically to ``end_tick``.

        P2-T2 (instructions §6.4-6.6; approved spec 2026-12-08): instead of
        per-tick stepping, the resource processes integrate in closed form
        over the span. Exact forms run through the SAME shared helpers and
        rng streams the stepwise path uses (invariant I-3): mining op
        chains, panel doses, energy between boundaries, thermal stress, AND
        the walk along an already-committed path (movement is a linear
        process: deterministic per-cell delays, per-tile energy and terrain
        wear -- no rng, exact). Event boundaries are honored (§6.6):
        depletion/completion/failure/arrival events fire at their exact
        sim-ticks (stamped ``tick``), death stops all accrual for the unit,
        deposits never go negative, mass stays on the ledger.

        NOT accelerated (§6.4 fallback: "if a model does not support an
        equivalent accelerated computation, it explicitly falls back to the
        detailed calculation"): brain decisions and NEW action starts --
        unload/refuel/repair/salvage ops and fresh path choices stay with
        the stepwise warp windows; the P2-T3 benchmark quantifies the gap.

        Args:
            n_ticks: ticks to advance (must equal ``end_tick - self.tick``).
            end_tick: global tick to catch up to (inclusive).
            fingerprint: compute the expensive full truth hash; warp calls
                leave it off and get ``state_hash=""``.

        Returns:
            SurfaceReport with the period's deltas, exact-tick events, the
            mass ledger residual and (optionally) the truth hash.
        """
        start = self.tick
        end = int(end_tick)
        span = end - start
        if int(n_ticks) != span:
            raise ValueError(f"n_ticks {n_ticks} != end_tick - tick ({span})")
        events_out: list[dict[str, Any]] = []
        if span <= 0:
            return SurfaceReport(mass_balance_error=self.mass_balance_error)
        mined_total = 0.0
        wear_total = 0.0
        # One chronological boundary queue for the whole surface: action
        # events (mining op completions, path cell entries, wait ends --
        # phase 0) plus a tail accrual at end_tick (phase 1). Ties break by
        # unit id (the wreck-id order may differ from the stepwise insertion
        # order for simultaneous deaths -- documented).
        heap: list[tuple[int, int, str]] = []  # (t, phase, uid)
        move_seed: dict[str, int] = {}  # uid -> the seeded next-entry tick
        for uid in sorted(self.units):
            unit = self.units[uid]
            if not unit.alive:
                continue
            action = unit.current
            if isinstance(action, (MoveTo, ReturnHome)) and unit.path is not None:
                # the next cell entry lands after move_delay_left ticks
                t_next = start + max(1, int(unit.move_delay_left))
                move_seed[uid] = t_next
                if t_next <= end:
                    heapq.heappush(heap, (t_next, 0, uid))
            elif isinstance(action, Wait) and unit.action_ticks_left > 0:
                t_wait_end = start + int(unit.action_ticks_left)
                if t_wait_end <= end:
                    heapq.heappush(heap, (t_wait_end, 0, uid))
            elif (
                isinstance(action, Mine)
                and unit.action_ticks_left > 0
                and start + unit.action_ticks_left <= end
            ):
                heapq.heappush(heap, (start + unit.action_ticks_left, 0, uid))
            heapq.heappush(heap, (end, 1, uid))
        last: dict[str, int] = {}
        while heap:
            t, phase, uid = heapq.heappop(heap)
            unit = self.units.get(uid)
            if unit is None or not unit.alive:
                continue  # died at an earlier boundary (I-2: no resurrection)
            t_prev = last.get(uid, start)
            if t < t_prev:
                continue  # stale boundary of a chained op
            if (
                phase == 1
                and t_prev == start
                and uid in move_seed
                and move_seed[uid] > end
                and isinstance(unit.current, (MoveTo, ReturnHome))
            ):
                # no cell entry inside the window: the walk is mid-delay --
                # hand the remaining ticks to the stepwise window
                unit.move_delay_left = move_seed[uid] - end
            self._advance_environment(t)
            wear_total += self._catch_up_unit_interval(unit, t_prev, t, events_out, t)
            last[uid] = t
            if unit.alive and unit.energy_kwh <= 0.0:
                local: list[dict[str, Any]] = []
                self._die(unit, "energy_starvation", local)
                self._stamp_and_extend(events_out, local, t)
                continue
            action = unit.current
            if phase == 0 and isinstance(action, (MoveTo, ReturnHome)):
                if unit.path is not None:
                    wear_total += self._catch_up_move_step(
                        unit, events_out, t, end, heap
                    )
            elif phase == 0 and isinstance(action, Wait):
                unit.current = None
                unit.state_label = "idle"
                unit.action_ticks_left = 0
            elif phase == 0 and isinstance(action, Mine):
                mined_total += self._mine_op_complete(
                    unit, action.x, action.y, events_out, t
                )
                if not unit.alive:
                    continue  # a critical failure resolved with the op (I-2)
                # Chain straight into the next op (same tick -- the stepwise
                # loop chains the same way). The start validation is the
                # honest gate: dead drill, depleted cell, brownout -> idle.
                if self._mine_op_start(unit, action.x, action.y, events_out, t):
                    t_finish = t + int(unit.action_ticks_left)
                    if t_finish <= end:
                        heapq.heappush(heap, (t_finish, 0, uid))
                    else:
                        # The op runs past the window: leave the remainder
                        # for the next stepwise window to continue mid-op.
                        unit.action_ticks_left = t_finish - end
                else:
                    unit.current = None
                    unit.state_label = "idle"
                    unit.action_ticks_left = 0
        self._advance_environment(end)
        self._pending.extend(events_out)
        return SurfaceReport(
            mined_kg=mined_total,
            refined_kg=0.0,
            built=0,
            wear_h=wear_total,
            leaked_kg=0.0,
            events=events_out,
            mass_balance_error=self.mass_balance_error,
            state_hash=self.truth_fingerprint() if fingerprint else "",
        )

    # ---------------- Units ----------------
    def spawn_unit(
        self,
        unit_id: str | None = None,
        body_mass_kg: float = BODY_MASS_KG,
        *,
        source: str = "spawn",
        drop_tanks: int = 0,
        zbo_coolers: int = 0,
    ) -> Unit:
        """Spawn a unit at the landing site (death is I-2 final).

        source="spawn" (a G0 scripted unit): the body mass is credited
        on the SPAWN side of the ledger (the world created it).
        source="fleet" (a rover rolling off its mothership, or a
        replacement fabricated from the ship's hold stock): the body
        is booked on the IMPORT side -- the mass came from off-world
        hardware, and creating it here would double-count (directive
        2026-12-04: no mass out of nothing).
        PHYS stage 9 (spec §7): `drop_tanks` attaches jettisonable
        propellant modules; their shells ride in body_mass_kg (the caller
        books the real mass) and each module extends the tank capacity.
        N46 (canon §17.3): `zbo_coolers` books the DESIGNED 20-K ZBO block(s)
        INSIDE the same frame budget (the design's hull closes around
        them -- body_mass_kg is the caller's book and does not move); the
        count clamps to DRONE_ZBO_MAX the drop_tanks way. 0 = the legacy
        craft: the tank vents passively, byte-identical (canon §15.3).
        """
        self._spawn_counter += 1
        uid = unit_id or f"u-{self._spawn_counter:03d}"
        if uid in self.units:
            raise ValueError(f"duplicate unit id: {uid}")
        # GEO-5 (night 63): the craft's OWN orbital survey rides down
        # with the lander -- the ship measured the anomalies from orbit
        # before committing to this site (GEO-4), and the knowledge map
        # starts SEEDED with that measurement (coarse-to-fine: the 7x7
        # footprint sees blobs, the mast resolves them on approach).
        # Grade 'indicated' (a remote detection, never confirmed); wide
        # honest variance (the sub-footprint spread); the map NEVER
        # reads the raw grid -- only the same measured pass the landing
        # site consumed (deterministic: a pure function of the world).
        _orbital = sensing.orbital_survey_map(
            self.deposit_abundance, self._rngs.episode_seed
        )
        # The DISTILLATION: the orbital pass reports every anomaly above
        # its detection limit (a rich world: tens of thousands of cells),
        # but the ship PUBLISHES a catalogue -- the strongest K anomalies
        # ranked by measured value (a real survey publication, not a
        # pixel dump; the full map stays in the ship's archive). The
        # lander carries the catalogue down; the working memory starts
        # with the actionable beliefs (posterior P(usable) >= P_OPEN).
        _cand = []
        for x in range(self.width):
            for y in range(self.height):
                v = float(_orbital[x, y])
                if v <= 0.0:
                    continue
                _b = beliefs.seed_orbital(v)
                if beliefs.p_usable(_b) < beliefs.P_OPEN:
                    continue
                _cand.append((v, x, y, _b))
        _cand.sort(key=lambda r: (-r[0], r[1], r[2]))
        _seeded: dict[str, dict] = {}
        for _v, x, y, _b in _cand[: beliefs.ORBITAL_CATALOGUE]:
            _seeded[f"{x},{y}"] = _b.to_dict()
        _brain = ScriptedBrain(
            beliefs_raw={
                "cells": _seeded,
                "hypotheses": [],
                "confirmed_total": 0,
                "refuted_total": 0,
            }
        )
        unit = Unit(
            uid,
            self.landing_site[0],
            self.landing_site[1],
            _brain,
            body_mass_kg=body_mass_kg,
            drop_tanks=drop_tanks,
            zbo_coolers=zbo_coolers,
        )
        # PHYS stage 3: the bus starts soaked to the local environment.
        unit.temp_c = self.temperature_c
        self.units[uid] = unit
        if source == "fleet":
            self._imported_kg += unit.body_mass_kg
            self._pending.append(
                {
                    "event": "UNIT_LANDED",
                    "unit_id": uid,
                    "x": unit.x,
                    "y": unit.y,
                    "body_mass_kg": round(unit.body_mass_kg, 3),
                    "source": "fleet",
                }
            )
        else:
            self._spawned_bodies += 1
            self._spawned_body_mass += unit.body_mass_kg
            self._pending.append(
                {"event": "UNIT_SPAWNED", "unit_id": uid, "x": unit.x, "y": unit.y}
            )
        return unit

    def _unit_view(self, unit: Unit) -> UnitView:
        # Viewer hop progress (owner 2026-12-08: rovers must DRIVE on the
        # 3D section, not teleport cell-to-cell). The sim's own path state
        # is the truth; the bot state (to_state) already exposes the same
        # fields, so this is no new leak (I-1).
        move_from = None
        move_to = None
        move_progress = 1.0
        move_total = 0
        if (
            unit.path is not None
            and unit.state_label in ("moving", "returning")
            and 0 < unit.path_pos < len(unit.path)
        ):
            move_from = (int(unit.path[unit.path_pos - 1][0]), int(unit.path[unit.path_pos - 1][1]))
            move_to = (int(unit.path[unit.path_pos][0]), int(unit.path[unit.path_pos][1]))
            move_total = int(unit.move_delay_total)
            move_progress = min(1.0, max(
                0.0, 1.0 - unit.move_delay_left / max(1, unit.move_delay_total)))
        # N44 (canon §15.3): the rover's LIVE cryo drift -- the passive rate
        # at the craft's CURRENT surface climate (the same two-term home the
        # boil debit and the ship-side rover_info read; an empty tank reads
        # the honest 0.0 -- no liquid to boil) and the cumulative vented
        # counter. Optional additive fields: an old client ignores them; a
        # gate-off run publishes None (the legacy JSON stays identical).
        drift_kg_day = None
        boiled_kg = None
        # N46 (canon §17.6): the DESIGNED ZBO block's additive lines --
        # rated lift/draw and the duty state DERIVED at observation time
        # by the same one-source helper the tick debits (no stored state,
        # 3-R: a resumed craft re-derives at its first read). None = no
        # block or the gate is off; a cooler-less rover keeps the exact N44
        # JSON (byte-identity fence).
        zbo_lift_w = None
        zbo_draw_w = None
        cooler_on = None
        if unit.alive:
            from vnp_sim.engineering import cryo as _cryo_view_n44

            if (
                _cryo_view_n44.CRYO
                and DRONE_TANK_KIND in _cryo_view_n44.CRYO_REAGENT
            ):
                from vnp_sim.engineering.components import (
                    REAGENTS as _REAGENTS_V_N44,
                )
                from vnp_sim.units.unit import (
                    DRONE_FUEL_CAP_KG as _RV_CORE_V_N44,
                )
                from vnp_sim.units.unit import (
                    DROP_TANK_CAP_KG as _RV_DROP_V_N44,
                )

                _ts_v, _hv_v = _cryo_view_n44.CRYO_REAGENT[DRONE_TANK_KIND]
                _a_v = _cryo_view_n44.pool_tank_area_m2(
                    _RV_CORE_V_N44,
                    unit.drop_tanks,
                    _RV_DROP_V_N44,
                    unit.fuel_kg,
                    _REAGENTS_V_N44[DRONE_TANK_KIND].density_kg_m3,
                )
                _q_v = _cryo_view_n44.surface_tank_heat_w(
                    _a_v,
                    _ts_v,
                    self.temperature_c + 273.15,
                    unit.temp_c + 273.15,
                )
                # N46 (canon §17.6): a craft with a booked block publishes
                # the NET rate (the same cut the tick debits -- V-18) plus
                # the block's rated pair and the duty state read off the
                # CURRENT pack. The lift comes from the design home (one
                # source), the floor from the units home.
                if getattr(unit, "zbo_coolers", 0) > 0:
                    from vnp_sim.engineering.drone import (
                        DRONE_ZBO_LIFT_W as _RV_LIFT_V_N46,
                    )

                    _rv_n_v = int(unit.zbo_coolers)
                    _rv_lift_v = _rv_n_v * _RV_LIFT_V_N46
                    (
                        _q_v,
                        _rv_draw_w_v_n46,
                        _rv_draw_kwh_v_n46,
                        _rv_on_v_n46,
                    ) = _cryo_view_n44.rover_cooler_tick(
                        _q_v,
                        _rv_lift_v,
                        _ts_v,
                        unit.energy_kwh,
                        HEATER_ENERGY_FLOOR_KWH,
                        WORLD_TICK_S,
                    )
                    # The RATED pair is the design's static fact (the
                    # machine's appetite), read from the COP school
                    # directly -- the helper's draw is the booked debit
                    # and reads 0.0 whenever the machine is paused.
                    zbo_lift_w = round(_rv_lift_v, 1)
                    zbo_draw_w = round(
                        _cryo_view_n44.zbo_watts(
                            _rv_lift_v, _ts_v
                        ),
                        1,
                    )
                    cooler_on = bool(_rv_on_v_n46)
                drift_kg_day = round(_q_v / _hv_v * 86400.0, 3)
                boiled_kg = round(
                    float(getattr(unit, "boiled_kg", 0.0)), 1
                )
        return UnitView(
            id=unit.id,
            x=unit.x,
            y=unit.y,
            alive=unit.alive,
            energy_kwh=round(unit.energy_kwh, 6),
            battery_kwh=BATTERY_KWH,
            cargo_kg=round(unit.cargo_kg, 6),
            cargo_cap_kg=CARGO_CAP_KG,
            fuel_kg=round(unit.fuel_kg, 3),
            fuel_cap_kg=round(unit.fuel_cap_kg, 3),
            drop_tanks=unit.drop_tanks,
            body_mass_kg=round(unit.body_mass_kg, 3),
            temp_c=round(unit.temp_c, 2),
            panel_health=round(unit.panel_health, 4),
            wear=round(unit.wear, 6),
            state=unit.state_label,
            mined_total_kg=round(unit.mined_total_kg, 6),
            salvaged_total_kg=round(unit.salvaged_total_kg, 6),
            energy_in_kwh=round(unit.energy_in_kwh, 6),
            energy_out_kwh=round(unit.energy_out_kwh, 6),
            parts_integrity={
                name: round(unit.part_integrity(name), 4) for name in unit.parts
            },
            move_from=move_from,
            move_to=move_to,
            move_progress=round(move_progress, 4),
            move_delay_total=move_total,
            # N44 (canon §15.3): the rover's cryo drift lines (the client
            # prints them in the surface telemetry; None = gate off).
            drift_kg_day=drift_kg_day,
            boiled_kg=boiled_kg,
            # N46 (canon §17.6): the ZBO block's lines (None = no block or
            # gate off; additive -- old clients ignore them).
            zbo_lift_w=zbo_lift_w,
            zbo_draw_w=zbo_draw_w,
            cooler_on=cooler_on,
            # B-1 (canon §21.2): the additive O2-VENT book (None = never
            # vented -- the legacy JSON stays identical).
            o2_vented_kg=(
                round(float(getattr(unit, "o2_vented_kg", 0.0)), 1)
                if float(getattr(unit, "o2_vented_kg", 0.0)) > 0.0
                else None
            ),
        )

    def _sense_window(self) -> tuple[int, np.ndarray, np.ndarray]:
        """The mast spectrometer's derived state for the current window.

        Cached per coherence window (sensing.SENSE_COHERENCE_TICKS): a
        pure function of (truth, ids, episode seed, tick). Nothing
        derived ever rides the save -- a load rebuilds the identical
        state from the same inputs (the registry's episode seed rides
        the save since tonight's core.rng fix).
        """
        window = sensing.window_of(self.tick)
        cache = self._sense_cache
        if cache is not None and cache[0] == window:
            return cache
        if self._sense_kinds is None:
            self._sense_kinds = sensing.id_kind_index_table(self.deposit_fields)
        state = sensing.mast_window_state(
            self.deposit_abundance,
            self.deposit_ids,
            self._sense_kinds,
            self._rngs.episode_seed,
            self.tick,
        )
        self._sense_cache = state
        return state

    def snapshot_for(self, unit: Unit) -> ObservationSnapshot:
        """Frozen sensor-bounded observation for one unit (spec 9.1).

        GEO-4 (night 62): the mast spectrometer's MEASUREMENT replaces
        the verbatim truth scan -- the audit's observability leak
        (1.6/9) closes. The reading is the footprint-blurred truth plus
        the integration window's counting noise; a cell below MAST_LOD
        is censored (published as nothing); the kind carries the
        spectral classification error; a depleted cell reads its fallen
        signal (spec 6.2 preserved THROUGH the instrument). Same scan
        order (x ascending with antimeridian wrap, y ascending
        clamped), same 256-cell cap, same rounding: the wire shape is
        unchanged; the semantics change rides PROTOCOL_VERSION 5.
        """
        radius = SENSOR_RADIUS
        width = self.width
        height = self.height
        _window, measured, kind_idx = self._sense_window()
        # x window with the same floor-mod wrap; numpy "%" matches Python's.
        xs = np.arange(unit.x - radius, unit.x + radius + 1) % width
        y0 = unit.y - radius
        if y0 < 0:
            y0 = 0
        y1 = unit.y + radius + 1
        if y1 > height:
            y1 = height
        cols = np.arange(y0, y1)
        mw = measured[np.ix_(xs, cols)]
        kw = kind_idx[np.ix_(xs, cols)]
        rows, c_cols = np.nonzero(mw >= sensing.MAST_LOD)
        visible: list[tuple[int, int, str, float]] = []
        append = visible.append
        for r_i, c_i in zip(rows.tolist(), c_cols.tolist(), strict=True):
            xw = int(xs[r_i])
            y = y0 + c_i
            append(
                (
                    xw,
                    y,
                    sensing.kind_name(int(kw[r_i, c_i])),
                    round(float(mw[r_i, c_i]), 1),
                )
            )
        # np.nonzero is row-major: x ascending, y ascending -- exactly the
        # scan order, so the stable sort below is a no-op as before.
        visible.sort(key=lambda v: (v[0], v[1]))
        wrecks = [
            (w.x, w.y, w.mass_kg)
            for w in self.wrecks.values()
            if w.mass_kg > 0 and max(abs(w.x - unit.x), abs(w.y - unit.y)) <= radius
        ]
        wrecks.sort(key=lambda v: (v[0], v[1]))
        last_result = unit.last_result
        unit.last_result = None  # one-shot feedback: delivered exactly once
        return ObservationSnapshot(
            tick=self.tick,
            sun_flux=self.sun_flux,
            temperature_c=self.temperature_c,
            landing_site=self.landing_site,
            unit=self._unit_view(unit),
            grid_width=self.width,
            grid_height=self.height,
            visible_deposits=tuple(visible[:256]),
            visible_wrecks=tuple((x, y, round(m, 3)) for x, y, m in wrecks[:64]),
            last_result=last_result,
        )

    def full_snapshot(self) -> ViewerSnapshot:
        """Frozen experiment-console view (spec 9.4) — never given to agents."""
        totals = []
        for field in self.deposit_fields:
            mask = self.deposit_ids == field.id
            totals.append((field.id, round(float(self.deposit_abundance[mask].sum()), 3)))
        wrecks = [
            (w.x, w.y, round(w.mass_kg, 3)) for _, w in sorted(self.wrecks.items())
        ]
        return ViewerSnapshot(
            tick=self.tick,
            sun_flux=self.sun_flux,
            sun_angle_rad=self.sun_angle_rad,
            temperature_c=round(self.temperature_c, 2),
            landing_site=self.landing_site,
            units=tuple(self._unit_view(u) for u in self.units.values()),
            stored_kg=dict(sorted(self.stored_kg.items())),
            deposit_totals=tuple(sorted(totals)),
            wrecks=tuple(wrecks),
        )

    # ---------------- Tick advance (the only world mutation driver) ----------------
    def advance(self, tick: int) -> list[dict[str, Any]]:
        """Advance truth by one tick; returns event payload dicts (spec 8.2)."""
        events: list[dict[str, Any]] = list(self._pending)
        self._pending.clear()
        self._advance_environment(tick)

        # Energy: solar charge + idle drain + thermal wear (spec 5.1/5.2, 11.2).
        # PHYS stage 8 (§14): the same flux that charges the pack also ages
        # the photovoltaic surface -- dose accrues per tick under the CURRENT
        # flux (an average over a sol integrates to the honest dose), and the
        # panel's degraded output feeds the charge from this tick on.
        charge_kwh_base = self.sun_flux * SOLAR_M2 * SOLAR_ETA / 60.0
        # Dose in "1-AU years": the sun_flux normalization is shared with the
        # solar charge, so 1.0 flux over TICKS_PER_YEAR ticks = 1 dose unit.
        dose_per_tick = self.sun_flux / TICKS_PER_YEAR
        # Performance (2026-12-12, instructions.md #35): the environment does
        # not change inside this loop, so it is read once; the health curve
        # and the charge/drain arithmetic are inlined with the SAME float
        # operations and evaluation order as the helpers they replace
        # (Unit.charge / Unit.consume / max-min clamps) -- byte-identical.
        temp_c = self.temperature_c
        eol_loss = PANEL_EOL_LOSS
        dose_scale = PANEL_DOSE_SCALE_YEARS
        _exp = _MATH_EXP
        battery_kwh = BATTERY_KWH
        idle_drain = IDLE_DRAIN_PER_TICK
        heater_floor = HEATER_ENERGY_FLOOR_KWH
        heater_kwh_tick = HEATER_KWH_PER_TICK
        apply_wear = self._apply_wear
        cool_floor_c = DRONE_COOL_FLOOR_C
        cool_k_tick = DRONE_COOL_K_PER_TICK
        hot_clamp_c = DRONE_HOT_CLAMP_C
        cold_c = THERMAL_COLD_C
        # N44 (V-20 leftover, canon §15.3): the rover-craft cryo tank rides
        # the surface's own climate. The config is built ONCE per advance:
        # the lazy import keeps the module graph cycle-free (the cryo home
        # imports the universe kernel), the gate read is the home's own
        # module constant (VON_CRYO, default ON), and the constants come from
        # the ONE catalog row (DRONE_TANK_KIND -> CRYO_REAGENT/REAGENTS). A
        # gate-off run (or a hypothetical non-cryo tank row) reads None and
        # the per-unit block below adds ZERO statements on the legacy path --
        # every historical surface replay stays byte-identical.
        cryo_cfg_n44 = None
        from vnp_sim.engineering import cryo as _cryo_mod_n44
        if (
            _cryo_mod_n44.CRYO
            and DRONE_TANK_KIND in _cryo_mod_n44.CRYO_REAGENT
        ):
            from vnp_sim.engineering.components import REAGENTS as _REAGENTS_N44
            from vnp_sim.engineering.drone import (
                DRONE_ZBO_LIFT_W as _RV_ZBO_LIFT_N46,
            )
            from vnp_sim.units.unit import (
                DRONE_FUEL_CAP_KG as _RV_CORE_CAP_N44,
            )
            from vnp_sim.units.unit import (
                DROP_TANK_CAP_KG as _RV_DROP_CAP_N44,
            )

            _rv_tsat_n44, _rv_hvap_n44 = _cryo_mod_n44.CRYO_REAGENT[
                DRONE_TANK_KIND
            ]
            # NB: the rover's boil is PASSIVE-ONLY for a craft that books no
            # cooler (the dated integration amendment below) -- the
            # ship-side ZBO keeps its own reactor-fed interception (canon
            # §14.6). N46 (canon §17.5) amends the amendment: a craft whose
            # DESIGN books the 20-K block (Unit.zbo_coolers > 0) cuts its
            # own ingress from its own pack, the per-block lift riding THIS
            # config (one import, one source).
            cryo_cfg_n44 = (
                _rv_tsat_n44,
                _rv_hvap_n44,
                _REAGENTS_N44[DRONE_TANK_KIND].density_kg_m3,
                _RV_CORE_CAP_N44,
                _RV_DROP_CAP_N44,
                _cryo_mod_n44.pool_tank_area_m2,
                _cryo_mod_n44.surface_tank_heat_w,
                _RV_ZBO_LIFT_N46,
            )
        for unit in self.units.values():
            if not unit.alive:
                continue
            dose_now = unit.panel_dose + dose_per_tick
            unit.panel_dose = dose_now
            # panel_health_of_dose(dose), inlined with the same float
            # expression and evaluation order (byte-identical):
            # 1 - EOL_LOSS * (1 - exp(-max(0, dose) / D0)).
            if dose_now < 0.0:
                dose_now = 0.0
            unit.panel_health = 1.0 - eol_loss * (
                1.0 - _exp(-dose_now / dose_scale)
            )
            # Unit.charge(charge_kwh_base * unit.panel_health), inlined:
            # added = min(BATTERY_KWH - energy, kwh); store if positive.
            energy = unit.energy_kwh
            room = battery_kwh - energy
            added = charge_kwh_base * unit.panel_health
            if added >= room:
                added = room
            if added > 0:
                energy = energy + added
                unit.energy_in_kwh += added
            # Idle drain: energy = max(0.0, energy - IDLE_DRAIN_PER_TICK);
            # energy_out += before - after (the same subtraction as before).
            drained = energy - idle_drain
            if drained > 0.0:
                after = drained
            else:
                after = 0.0
            unit.energy_out_kwh += energy - after
            unit.energy_kwh = after
            energy = after
            # PHYS stage 5 (§3.7/§13): bus thermal control. The bus heaters
            # hold the craft above the cold-stress threshold while the pack
            # keeps a reserve; a pack at/below the floor quits and the bus
            # soaks to ambient — the power part takes the cold wear again.
            # Cold death is an ENERGY outcome (no power -> no thermal
            # control), not an automatic timer.
            if temp_c < cold_c:
                if energy > heater_floor:
                    # Heaters run: draw the pack down to the floor at worst.
                    # Unit.consume(min(HEATER_KWH_PER_TICK, energy - floor)).
                    draw = energy - heater_floor
                    if heater_kwh_tick < draw:
                        draw = heater_kwh_tick
                    if energy >= draw:
                        unit.energy_kwh = energy - draw
                        unit.energy_out_kwh += draw
                        energy = unit.energy_kwh
                else:
                    # Pack at/below the reserve: the heaters quit, the bus
                    # soaks to ambient and the power part takes cold wear.
                    apply_wear(unit, "power", THERMAL_WEAR_PER_TICK, events)
            if unit.alive and unit.energy_kwh <= 0.0:
                self._die(unit, "energy_starvation", events)
                continue  # a corpse no longer thermally cycles

            # PHYS stage 3 (§13): the bus is a lumped thermal node. Radiators
            # pull it toward the environment; while it is hotter than the
            # tightest component limit, the hot soak wears parts faster.
            # (Cruise floor kept in sim: in flight the heaters hold the floor.)
            target_c = temp_c if temp_c > cool_floor_c else cool_floor_c
            gap_c = target_c - unit.temp_c
            if gap_c < -cool_k_tick:
                step_c = -cool_k_tick
            elif gap_c > cool_k_tick:
                step_c = cool_k_tick
            else:
                step_c = gap_c
            unit.temp_c += step_c
            if unit.temp_c > hot_clamp_c:
                for part in DRONE_HOT_WEAR_PARTS:
                    apply_wear(
                        unit, part, DRONE_HOT_WEAR_PER_TICK, events
                    )
            # N44 (V-20 leftover, canon §15.3, amended in integration): the
            # rover's OWN cryo tank boils PASSIVELY on the surface's own
            # climate -- the two-term school of the cryo home (canon §14.4),
            # the environment being THIS loop's own climate value (the sol
            # curve + weather already folded sky/sun/ground into temp_c;
            # re-deriving the shell's radiative balance here would
            # double-count), the bus term fed by the LIVE thermal node
            # updated one statement above (the §14.11 unification: "its
            # temp_c physics already exists").
            # NO ZBO on this craft -- the honest hardware discipline the
            # whole design channel obeys (PROPULSION_REALISM §1: "a design
            # that wants X BOOKS an explicit component with its full mass"):
            # build_research_drone books NO cryo-cooler, so there is no
            # cooler to feed. The first draft of the contract let the
            # battery power an unbooked cooler -- the integration trace
            # (test_world's mining quota) caught it draining the work
            # cycle for a 4-9 kW demand the 120 kWh pack can never hold;
            # the dated amendment: PASSIVE-ONLY until a cooler component
            # exists in the build (the registered future hardware slice).
            # The vent is modest (13-80 kg/sol against the 24 t tank) and
            # the depot refuel plant compensates -- long surface stays on
            # LH2 are a REAL logistics problem, modeled honestly. The
            # counter books the CLAMPED stock (a tank vents what it
            # HOLDS, never a negative fuel); an empty tank never boils
            # (no liquid); the battery is NEVER touched by the boil.
            if cryo_cfg_n44 is not None and unit.fuel_kg > 0.0:
                (
                    cryo_tsat, cryo_hvap, cryo_rho, cryo_core_cap,
                    cryo_drop_cap, cryo_area_fn, cryo_heat_fn,
                    rv_zbo_lift_n46,
                ) = cryo_cfg_n44
                cryo_area = cryo_area_fn(
                    cryo_core_cap, unit.drop_tanks, cryo_drop_cap,
                    unit.fuel_kg, cryo_rho,
                )
                cryo_heat = cryo_heat_fn(
                    cryo_area, cryo_tsat,
                    temp_c + 273.15, unit.temp_c + 273.15,
                )
                # N46 (D-1, canon §17.5): the DESIGNED ZBO block cuts this
                # tick's ingress -- the night-45 registered hardware slice,
                # now real iron: the fixed-speed unit runs ONE FULL priced
                # turn iff the pack holds the whole draw ABOVE the heater
                # floor (the same §3.7 survival reserve -- a pack at the
                # floor freezes the cooler out, so the night-44
                # phantom-demand failure mode is impossible by
                # construction), and the intercept is the block's rated
                # lift (heat <= lift is the full ZBO moment). The warm
                # side lands in THIS craft's bus node below (draw -> +dT:
                # the energy conservation is on the books); the one-tick
                # q_par lag is the documented discretization -- the
                # passive heat above already read the pre-injection bus
                # temperature. Legacy craft (no block booked, or the gate
                # closed above) never enter these statements.
                rv_coolers_n46 = getattr(unit, "zbo_coolers", 0)
                if rv_coolers_n46 > 0:
                    (
                        cryo_heat,
                        _rv_draw_w_n46,
                        _rv_draw_kwh_n46,
                        _rv_on_n46,
                    ) = _cryo_mod_n44.rover_cooler_tick(
                        cryo_heat,
                        rv_coolers_n46 * rv_zbo_lift_n46,
                        cryo_tsat,
                        unit.energy_kwh,
                        heater_floor,
                        WORLD_TICK_S,
                    )
                    if _rv_on_n46:
                        unit.energy_kwh = unit.energy_kwh - _rv_draw_kwh_n46
                        unit.energy_out_kwh += _rv_draw_kwh_n46
                        unit.temp_c += (
                            _rv_draw_w_n46 * WORLD_TICK_S / DRONE_BUS_CP_J_K
                        )
                cryo_boil = 0.0
                if cryo_heat > 1e-9:
                    cryo_boil = cryo_heat / cryo_hvap * WORLD_TICK_S
                if cryo_boil > 0.0:
                    if cryo_boil > unit.fuel_kg:
                        cryo_boil = unit.fuel_kg
                    unit.fuel_kg = unit.fuel_kg - cryo_boil
                    unit.boiled_kg = (
                        float(getattr(unit, "boiled_kg", 0.0)) + cryo_boil
                    )

        # Part failures may kill critical parts (spec 10.3: D_power or D_compute).
        for unit in self.units.values():
            if unit.alive:
                self._check_failures(unit, events)

        # Action execution.
        for unit in self.units.values():
            if unit.alive:
                self._progress_unit(unit, events)
        return events

    def _apply_wear(
        self, unit: Unit, part: str, amount: float, events: list[dict[str, Any]]
    ) -> None:
        """Accumulate part damage; emits PART_FAILED once at the crossing (P2-T01).

        Critical parts (power/compute) kill immediately on failure — death =
        D_energy or D_computation (spec 10.3), irreversible (I-2).
        """
        before = unit.parts[part].wear
        unit.add_wear(part, amount)
        after = unit.parts[part].wear
        if before < 1.0 <= after:
            failed_part = unit.parts[part].model_copy(update={"failed": True})
            unit.parts[part] = failed_part
            events.append({"event": "PART_FAILED", "unit_id": unit.id, "part": part})
            if part in CRITICAL_PARTS:
                self._die(unit, f"component_failure:{part}", events)

    def _check_failures(self, unit: Unit, events: list[dict[str, Any]]) -> None:
        """A part at wear >= 1 that has not been announced yet -> failure now.

        Covers parts that arrive at wear 1.0 from outside the wear helpers
        (e.g. load/rebirth paths in later phases). Critical parts kill (I-2):
        death = D_power or D_compute (spec 10.3).

        Performance (2026-12-12, instructions.md #35): every wear mutation
        (add_wear / repair_wear / restore / import) sets unit.parts_dirty,
        so a unit whose parts were not touched since the last sweep cannot
        have gained an unannounced crossing -- skip it (byte-identical:
        the sweep found nothing for such units anyway). Units from older
        pickles without the attribute default to a full sweep.
        """
        if not getattr(unit, "parts_dirty", True):
            return
        unit.parts_dirty = False
        # Direct iteration: the loop only ever REPLACES values of existing
        # keys (no resize), so no defensive copy is needed.
        for name, part in unit.parts.items():
            if part.wear >= 1.0 and not part.failed:
                unit.parts[name] = part.model_copy(update={"failed": True})
                events.append({"event": "PART_FAILED", "unit_id": unit.id, "part": name})
                if name in CRITICAL_PARTS:
                    self._die(unit, f"component_failure:{name}", events)

    def _die(self, unit: Unit, cause: str, events: list[dict[str, Any]]) -> None:
        """Irreversible death (invariant I-2) -> wreck holds ALL remaining mass."""
        unit.alive = False
        unit.state_label = "dead"
        unit.queue.clear()
        unit.current = None
        unit.path = None
        wreck = Wreck(
            id=self._wreck_counter,
            unit_id=unit.id,
            x=unit.x,
            y=unit.y,
            # GEO-10 slice 2: the curated sample rack rides the wreck's
            # mass too (the rack is part of the craft's body; the corpse's
            # store is cleared below so the ledger never double-counts).
            mass_kg=unit.cargo_kg + unit.body_mass_kg + unit.samples_mass_kg,
            died_tick=self.tick,
            cause=cause,
        )
        # The cargo physically transfers into the wreck: clear it on the corpse
        # so mass accounting cannot double-count (spec 17.1, 23).
        unit.cargo.clear()
        # GEO-10 slice 2: the curated rack transferred with the wreck; a
        # dead craft's samples are scrap mass to salvage, not a curation
        # store anymore (the in-flight op book dies with the action).
        _samples = getattr(unit, "samples", None)
        if _samples is not None:
            _samples.clear()
        _job = getattr(unit, "geo_job", None)
        if _job is not None:
            unit.geo_job = None
        self._wreck_counter += 1
        self.wrecks[wreck.id] = wreck
        events.append(
            {
                "event": "UNIT_DIED",
                "unit_id": unit.id,
                "cause": cause,
                "mined_total_kg": round(unit.mined_total_kg, 3),
                "salvaged_total_kg": round(unit.salvaged_total_kg, 3),
            }
        )
        events.append(
            {
                "event": "WRECK_CREATED",
                "wreck_id": wreck.id,
                "unit_id": unit.id,
                "x": wreck.x,
                "y": wreck.y,
                "mass_kg": round(wreck.mass_kg, 3),
                "cause": cause,
            }
        )

    def _progress_unit(self, unit: Unit, events: list[dict[str, Any]]) -> None:
        """Start/progress one unit's current action (loop-bounded per tick)."""
        for _ in range(8):  # bounded: several instant actions may chain per tick
            if not unit.alive:
                return
            if unit.current is None:
                if not unit.queue:
                    proposals = unit.brain.decide(self.snapshot_for(unit))
                    unit.queue = list(proposals)
                unit.current = unit.queue.pop(0)
                if not self._start_action(unit, unit.current, events):
                    unit.current = None
                    unit.queue.clear()  # failed proposal: brain replans next tick
                    return
                if unit.current is None or self._action_finished(unit):
                    if unit.current is not None:
                        self._complete_action(unit, events)
                        unit.current = None
                    continue
                return  # long action running
            # Long action in progress.
            self._tick_action(unit, events)
            return

    # Action lifecycle helpers ---
    def _action_finished(self, unit: Unit) -> bool:
        return unit.action_ticks_left <= 0 and unit.current is not None

    def _start_action(self, unit: Unit, action: AnyAction, events: list) -> bool:
        """Validate a proposal and start it; False = rejected (firewall I-1)."""
        if isinstance(action, MoveTo):
            return self._start_move(unit, action.x, action.y, "moving", events)
        if isinstance(action, ReturnHome):
            return self._start_move(
                unit, self.landing_site[0], self.landing_site[1], "returning", events
            )
        if isinstance(action, Mine):
            return self._start_mine(unit, action, events)
        if isinstance(action, Salvage):
            return self._start_salvage(unit, action, events)
        if isinstance(action, Unload):
            return self._start_unload(unit, events)
        if isinstance(action, Refuel):
            return self._start_refuel(unit, events)
        if isinstance(action, Repair):
            return self._start_repair(unit, action, events)
        if isinstance(action, Survey):
            return self._start_survey(unit, action, events)
        if isinstance(action, Dig):
            return self._start_dig(unit, action, events)
        if isinstance(action, Drill):
            return self._start_drill(unit, action, events)
        if isinstance(action, GprScan):
            return self._start_gpr(unit, action, events)
        if isinstance(action, Analyze):
            return self._start_analyze(unit, action, events)
        if isinstance(action, Wait):
            unit.action_ticks_left = max(1, action.ticks)
            unit.state_label = "waiting"
            return True
        if isinstance(action, NoOp):
            unit.state_label = "idle"
            unit.action_ticks_left = 0
            return True
        self._fail(unit, "unknown_action", events)
        return False

    def _fail(
        self, unit: Unit, reason: str, events: list[dict[str, Any]],
        detail: str | None = None,
    ) -> None:
        """Rejected proposal: corpus event + one-shot result feedback (spec 9.2).

        GEO-10 slice 2: ``detail`` (optional, never used by the legacy
        refusals) carries the honest full sentence a library refusal
        already wrote -- the short reason stays the one-shot feedback
        vocabulary, the detail rides the corpus event for the log.
        """
        ev: dict[str, Any] = {"event": "ACTION_FAILED", "unit_id": unit.id, "reason": reason}
        if detail is not None:
            ev["detail"] = detail
        events.append(ev)
        unit.last_result = reason

    def _move_delay_for(self, unit: Unit, nxt: tuple[int, int] | list[int]) -> int:
        """Calendar ticks to enter ``nxt`` from the unit's current cell.

        Distance is measured between cell centres on the sphere (the
        antimeridian wraps); speed is the terrain's real rover speed.
        """
        dx = int(nxt[0]) - unit.x
        dy = int(nxt[1]) - unit.y
        if dx > self.width // 2:
            dx -= self.width
        elif dx < -(self.width // 2):
            dx += self.width
        dist_km = math.hypot(dx * self.cell_km_x, dy * self.cell_km_y)
        return terrain_mod.move_delay_ticks(dist_km, int(self.terrain[nxt]))

    def _start_move(
        self, unit: Unit, tx: int, ty: int, label: str, events: list
    ) -> bool:
        if unit.parts["chassis"].failed:
            self._fail(unit, "part_failed_chassis", events)
            return False
        if not (0 <= ty < self.height):
            self._fail(unit, "target_out_of_bounds", events)
            return False
        tx %= self.width  # antimeridian wrap
        path = pathfinding.find_path(self._graph, (unit.x, unit.y), (tx, ty))
        if path is None or len(path) < 2:
            self._fail(unit, "unreachable", events)
            return False
        unit.path = [tuple(p) for p in path]
        unit.path_pos = 1
        unit.move_delay_left = self._move_delay_for(unit, path[1])
        unit.move_delay_total = max(1, int(unit.move_delay_left))
        unit.state_label = label
        unit.action_ticks_left = len(path) - 1
        return True

    def _start_mine(self, unit: Unit, action: Mine, events: list) -> bool:
        return self._mine_op_start(unit, action.x, action.y, events)

    def _mine_op_start(
        self,
        unit: Unit,
        x: int,
        y: int,
        events: list,
        stamp_tick: int | None = None,
    ) -> bool:
        """Validate and start one mining op (stepwise + analytic shared, P2-T2).

        The exact historical ``_start_mine`` body. ``stamp_tick`` (analytic
        catch-up only) stamps every emitted event dict with the op's EXACT
        sim-tick; stepwise callers pass None and get byte-identical events.
        """
        local: list[dict[str, Any]] = []
        if unit.parts["drill"].failed or unit.parts["manipulator"].failed:
            self._fail(unit, "part_failed_drill", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        if (x, y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        dep_id = int(self.deposit_ids[x, y])
        ab = float(self.deposit_abundance[x, y])
        if dep_id < 0 or ab < MIN_USABLE_ABUNDANCE:
            self._fail(unit, "cell_depleted", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        if not unit.consume(MINE_COST_PER_OP):
            self._fail(unit, "brownout", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        hardness = self.deposit_fields[dep_id].hardness
        # A worn drill takes longer (class-C degradation; spec 4.3).
        duration = MINE_BASE_TICKS + hardness * MINE_TICKS_PER_HARDNESS
        duration *= 1.0 + 2.0 * unit.parts["drill"].wear
        # The op time scales with the mass actually extracted: the nominal
        # duration is for a full MINE_OP_CAP bite; a small cell is eaten
        # proportionally faster (drill rate, not per-cell ritual).
        duration *= min(1.0, max(0.12, ab / MINE_OP_CAP_KG))
        unit.action_ticks_left = int(duration)
        unit.state_label = "mining"
        self._stamp_and_extend(events, local, stamp_tick)
        return True

    @staticmethod
    def _stamp_and_extend(
        events: list[dict[str, Any]],
        local: list[dict[str, Any]],
        stamp_tick: int | None,
    ) -> None:
        """Append helper events, stamping them with the exact tick when analytic."""
        if stamp_tick is not None:
            for ev in local:
                ev["tick"] = stamp_tick
        events.extend(local)

    def _wreck_at(self, x: int, y: int) -> Wreck | None:
        for wreck in self.wrecks.values():
            if (wreck.x, wreck.y) == (x, y) and wreck.mass_kg > 0:
                return wreck
        return None

    def _start_salvage(self, unit: Unit, action: Salvage, events: list) -> bool:
        if unit.parts["manipulator"].failed:
            self._fail(unit, "part_failed_manipulator", events)
            return False
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", events)
            return False
        if self._wreck_at(action.x, action.y) is None:
            self._fail(unit, "wreck_gone", events)
            return False
        if unit.cargo_kg >= CARGO_CAP_KG - 1e-6:
            self._fail(unit, "no_space", events)
            return False
        if not unit.consume(SALVAGE_COST_KWH):
            self._fail(unit, "brownout", events)
            return False
        unit.action_ticks_left = SALVAGE_TICKS
        unit.state_label = "salvaging"
        return True

    def _start_unload(self, unit: Unit, events: list) -> bool:
        if (unit.x, unit.y) != self.landing_site:
            self._fail(unit, "not_at_base", events)
            return False
        if unit.cargo_kg <= 0:
            unit.state_label = "idle"
            unit.action_ticks_left = 0
            return True
        if not unit.consume(UNLOAD_COST):
            self._fail(unit, "brownout", events)
            return False
        for kind, kg in sorted(unit.cargo.items()):
            self.stored_kg[kind] = self.stored_kg.get(kind, 0.0) + kg
            # B-1 (canon §21.3): the parcel books move WITH the cargo
            # (the whole cart unloads; conservative mixing).
            self.stored_book_kg[kind] = (
                self.stored_book_kg.get(kind, 0.0)
                + unit.cargo_book_kg.get(kind, 0.0)
            )
            self.stored_water_kg[kind] = (
                self.stored_water_kg.get(kind, 0.0)
                + unit.cargo_water_kg.get(kind, 0.0)
            )
            # GEO-6: the typed books ride the same move (the composition
            # table merges material-wise; the structural water and the
            # typed-mass basis add).
            _ct = unit.cargo_contained_kg.get(kind)
            if _ct:
                from vnp_sim.engineering import refinery

                refinery.mix_contained(
                    self.stored_contained_kg.setdefault(kind, {}), _ct
                )
            _tk = float(unit.cargo_typed_kg.get(kind, 0.0) or 0.0)
            if _tk > 0.0:
                self.stored_typed_kg[kind] = (
                    float(self.stored_typed_kg.get(kind, 0.0)) + _tk
                )
            _ws = float(unit.cargo_water_struct_kg.get(kind, 0.0) or 0.0)
            if _ws > 0.0:
                self.stored_water_struct_kg[kind] = (
                    float(self.stored_water_struct_kg.get(kind, 0.0)) + _ws
                )
        # B-1: the cart's books unload in full (the cart is empty).
        unit.cargo_book_kg.clear()
        unit.cargo_water_kg.clear()
        unit.cargo_contained_kg.clear()
        unit.cargo_water_struct_kg.clear()
        unit.cargo_typed_kg.clear()
        events.append(
            {
                "event": "CARGO_UNLOADED",
                "unit_id": unit.id,
                "cargo": dict(sorted(unit.cargo.items())),
            }
        )
        unit.cargo.clear()
        unit.state_label = "idle"
        unit.action_ticks_left = 0
        return True

    def _start_refuel(self, unit: Unit, events: list) -> bool:
        """ISRU plant start-up: depot ore -> own propellant (DRONE-F).

        Preconditions are the physical ones: at the depot (the landing site),
        tank room, ore in the pile. Duration is recomputed every tick from
        the remaining tank space, so a partial night simply slows the plant.

        B-3 / V-11 (cycle 4 2026-12-35): the rover's drive is the Pewee
        small NTR (the V-12 catalog row, propellant LH2) -- on a body with
        MEASURED chemistry the plant pays the honest electrolysis:
        only the ore's WATER fraction converts (9 kg water per kg H2,
        the O2 byproduct vents -- the rover has no oxidizer tank). A
        MEASURED DRY crust (water 0.0 -- sol-earth/mercury/mars, inner
        draws) refuses `no_water_in_ore` up front: hydrogen cannot be
        mined where the rock carries none. No measured chemistry (every
        legacy world) keeps the pre-N26 class-C 1:1 conversion.
        """
        if (unit.x, unit.y) != self.landing_site:
            self._fail(unit, "not_at_base", events)
            return False
        if unit.fuel_kg >= unit.fuel_cap_kg - 1e-6:
            self._fail(unit, "tank_full", events)
            return False
        if sum(self.stored_kg.values()) <= 0.0:
            self._fail(unit, "no_ore", events)
            return False
        from vnp_sim.engineering.production import (
            SYNTH_REFUSAL_NO_WATER,
            synth_refusal,
        )

        if (
            synth_refusal(DRONE_TANK_KIND, self._crust_water_wt)
            == SYNTH_REFUSAL_NO_WATER
        ):
            self._fail(unit, SYNTH_REFUSAL_NO_WATER, events)
            return False
        need_kg = unit.fuel_cap_kg - unit.fuel_kg
        unit.action_ticks_left = max(1, int(-(-need_kg // DRONE_REFUEL_KG_PER_TICK)))
        unit.state_label = "refueling"
        return True

    def _tick_refuel(self, unit: Unit, events: list) -> None:
        """One tick of propellant synthesis: rate-limited and power-limited.

        The conversion draws stored ore into the tank (mass conserved via
        the export ledger) and pays the per-kg energy price below. A low
        battery throttles the plant to the solar input instead of failing:
        electrolysis does not spoil because the sun set.

        B-3 / V-11: the PRODUCT is the kg the tank gains -- the ore drawn
        is the product divided by the local yield (the class-C 1:1 on
        unmeasured crusts; the water 9:1 electrolysis on measured ones,
        the dry rock + the vented O2 leaving with the drawn ore's export).
        The energy price stays per kg of PRODUCT -- the STAGED sum of the
        named stage energies on a measured wet crust (B-1, canon §21);
        the legacy degenerate keeps V-13's own 60 kWh/kg basis.
        """
        space_kg = unit.fuel_cap_kg - unit.fuel_kg
        want_kg = min(DRONE_REFUEL_KG_PER_TICK, space_kg)
        if want_kg <= 0.0:
            self._complete_refuel(unit, events)
            return
        # B-1 (canon §21): the rover line runs the STAGED chain on a
        # measured wet crust -- with produce_lox=False: the rover has NO
        # oxidizer tank, the O2 byproduct vents as gas after S4 (booked,
        # the additive o2_vented_kg counter -- the old silent discard of
        # plan[1] is closed), and the chain never pays the S6 LOX
        # liquefaction duty for a fluid nobody stores. The battery pays
        # the SUM of the named stage energies (S1..S5) per kg product.
        # Every legacy degenerate (unmeasured crust, dry refusal) keeps
        # the registered DRONE_REFUEL_KWH_PER_KG basis bit-identically.
        from vnp_sim.engineering import prop_stages

        # B-1 (canon §21.3): the DEPOT MIX share -- the mined parcels carry
        # their OWN water share; the unbooked pile keeps the body's
        # registered share (the fallback). The plant prices the batch on
        # the mix, then re-prices on the ACTUAL drawn batch below (the
        # sequential drain is not the pile's average).
        _mix = self._crust_water_wt
        if _mix is not None and _mix > 0.0:
            _mix = self.depot_water_share(_mix)
        _staged = None
        if _mix is not None and _mix > 0.0:
            _staged = prop_stages.staged_plan(_mix, produce_lox=False)
        _kwh_per_kg = (
            _staged.energy_j_per_kg_product / 3.6e6
            if _staged is not None
            else DRONE_REFUEL_KWH_PER_KG
        )
        # GEO-6 (gated): the STRUCTURAL-water premium -- the mineral-bound
        # share of the drawn water pays the dehydration band on top of the
        # staged chain (PHASE_TARGETS' registered "priced in GEO-6"
        # promise). The prop_stages module itself stays VERBATIM (the
        # LOX/LH2 chain untouched, TZ 29.1); the premium prices the
        # PARCEL's own structural fact on the SEAM. The estimate draws on
        # the pile mix share; the actual re-price below uses the DRAWN
        # batch's share. Unknown crust water (unbooked) never pays --
        # the honest floor.
        from vnp_sim.engineering.refinery import (
            books_active as _TM,
        )
        from vnp_sim.engineering.refinery import (
            structural_premium_j_per_kg_h2o as _prem,
        )

        if _staged is not None and _TM():
            _sf = self.depot_struct_frac()
            if _sf > 0.0:
                _h2o_per_kg_product = (
                    (1.0 / _staged.product_per_ore) * max(0.0, float(_mix or 0.0))
                )
                _kwh_per_kg += (
                    _prem(_sf) * _h2o_per_kg_product / 3.6e6
                )
        # Power gate: the plant may draw the battery down to the survival
        # reserve -- never past it. Past the reserve the rover dies of
        # energy_starvation the same night and the fleet loses its miner.
        affordable_kg = (
            max(0.0, unit.energy_kwh - REFUEL_RESERVE_KWH) / _kwh_per_kg
        )
        converted = min(want_kg, max(0.0, affordable_kg))
        if converted <= 1e-9:
            unit.action_ticks_left += 1  # stall: waiting for daylight
            return
        # B-3: the ore feed per kg of product (1:1 class-C when the crust
        # is unmeasured; the staged NET water share when it is).
        # B-11: the substance itself is the drone row's own kind (one source).
        from vnp_sim.engineering.production import synth_plan

        plan = synth_plan(DRONE_TANK_KIND, _mix)
        if plan is None:
            self._fail(unit, "no_water_in_ore", events)
            self._complete_refuel(unit, events)
            return
        yield_per_ore = plan[0]
        ore_need = converted / yield_per_ore if yield_per_ore > 0.0 else converted
        taken = self.draw_depot(ore_need)
        if taken <= 1e-9:
            self._complete_refuel(unit, events)
            return
        if _staged is not None:
            # B-1 (canon §21.3): the batch re-prices on the ACTUAL drawn
            # mix (kind-heterogeneous sequential drain); the battery
            # affordability re-caps the product at the ACTUAL stage sum,
            # the unprocessed ore RETURNS to the depot with its books
            # (put_depot_part -- never a silent overdraw past the
            # survival reserve, never a silent mass loss).
            _actual = self.last_draw_water_share(self._crust_water_wt)
            if _actual <= 0.0:
                self.put_depot_exact()
                self._fail(unit, "no_water_in_ore", events)
                self._complete_refuel(unit, events)
                return
            _staged = prop_stages.staged_plan(_actual, produce_lox=False)
            product = taken * _staged.product_per_ore
            _kwh_actual = _staged.energy_j_per_kg_product / 3.6e6
            # GEO-6: the ACTUAL drawn batch's structural premium (the
            # sequential drain's honest re-price extends to the premium's
            # own basis -- the drawn struct share, not the pile's mix).
            if _TM:
                _sfa = self.last_draw_struct_frac()
                if _sfa > 0.0:
                    _h2o_actual = (1.0 / _staged.product_per_ore) * max(0.0, _actual)
                    _kwh_actual += _prem(_sfa) * _h2o_actual / 3.6e6
            _affordable_product = (
                max(0.0, unit.energy_kwh - REFUEL_RESERVE_KWH) / _kwh_actual
            )
            if product > _affordable_product:
                _processed_ore = _affordable_product / _staged.product_per_ore
                self.put_depot_part(taken - _processed_ore)
                taken = _processed_ore
                product = _affordable_product
            if not unit.consume(product * _kwh_actual):
                self.put_depot_exact()
                unit.action_ticks_left += 1
                return
        else:
            product = taken * yield_per_ore
            if not unit.consume(product * _kwh_per_kg):
                # Rounding edge: put the ore back (world is the truth-owner).
                self.put_depot_exact()
                unit.action_ticks_left += 1
                return
        unit.fuel_kg += product
        # B-1 (canon §21.2): the O2 byproduct of the staged line -- the
        # rover has NO oxidizer slot, so the whole SEPARATED O2 stream
        # (after S4) vents as gas: booked on the additive counter, never
        # a silent default. The legacy degenerate books nothing (plan[1]
        # is 0 there; the counter never publishes).
        if _staged is not None:
            _vented_o2 = taken * _staged.o2_gas_per_ore
            if _vented_o2 > 0.0:
                unit.o2_vented_kg = (
                    float(getattr(unit, "o2_vented_kg", 0.0)) + _vented_o2
                )
        # the drawn ore leaves the planet's books in full: the tank keeps
        # the product, the dry rock and the vented O2 go overboard.
        self.export_mass(taken)
        # Note: _tick_action already decremented the counter once this tick;
        # the counter is only a stall bound — completion is physical (tank
        # full / depot dry), never the number itself.
        if unit.fuel_kg >= unit.fuel_cap_kg - 1e-6 or unit.action_ticks_left <= 0:
            self._complete_refuel(unit, events)

    def _complete_refuel(self, unit: Unit, events: list) -> None:
        unit.current = None
        unit.state_label = "idle"
        unit.action_ticks_left = 0
        # B-1 (canon §21.2): the additive vent book publishes ONLY when
        # the craft ever vented (never a silent default; the legacy
        # degenerate keeps the exact legacy payload).
        _vent = float(getattr(unit, "o2_vented_kg", 0.0))
        payload: dict[str, Any] = {
            "event": "FUEL_SYNTHESIZED",
            "unit_id": unit.id,
            "fuel_kg": round(unit.fuel_kg, 3),
        }
        if _vent > 0.0:
            payload["o2_vented_kg"] = round(_vent, 3)
        events.append(payload)

    def _start_repair(
        self, unit: Unit, action: Repair, events: list
    ) -> bool:
        """Workshop visit (PHYS stage 6): only at the depot, part must be worn.

        The world decides whether the depot can feed the shop (checked per
        tick, like the ISRU plant) and how long the job takes.
        """
        if (unit.x, unit.y) != self.landing_site:
            self._fail(unit, "not_at_base", events)
            return False
        if action.part not in unit.parts:
            self._fail(unit, "bad_part", events)
            return False
        wear = unit.parts[action.part].wear
        if wear <= 1e-9:
            self._fail(unit, "nothing_to_repair", events)
            return False
        unit.action_ticks_left = max(1, int(-(-wear // REPAIR_WEAR_PER_TICK)))
        unit.state_label = "repairing"
        unit.repair_part = action.part
        unit.repair_wear_before = wear
        unit.repair_ore_kg = 0.0
        unit.repair_kwh = 0.0
        return True

    def _tick_repair(self, unit: Unit, events: list) -> None:
        """One tick of workshop work: stock-limited, energy-limited, wear-limited.

        Depot stock leaves the books through the export ledger (the fresh
        material becomes part of the unit body; BODY_MASS_KG is a catalog
        stub — same convention as the ISRU plant, spec 17.1).
        """
        part_name = getattr(unit, "repair_part", None)
        if part_name is None or part_name not in unit.parts:
            self._complete_repair(unit, events)
            return
        wear = unit.parts[part_name].wear
        if wear <= 1e-9:
            self._complete_repair(unit, events)
            return
        # Shop energy first (consume cannot push the battery below zero).
        fix = min(REPAIR_WEAR_PER_TICK, wear)
        shop_kwh = fix * REPAIR_KWH_PER_WEAR
        if not unit.consume(shop_kwh):
            unit.action_ticks_left += 1  # stall: waiting for daylight
            return
        taken = self.draw_depot(fix * REPAIR_ORE_KG_PER_WEAR)
        if taken <= 1e-9:
            # Depot dry: hand the energy back, finish with one-shot feedback.
            unit.energy_kwh += shop_kwh
            self._complete_repair(unit, events)
            self._fail(unit, "no_ore", events)
            return
        share = taken / (fix * REPAIR_ORE_KG_PER_WEAR)  # stock may be short
        unit.repair_wear(part_name, fix * share)
        unit.repair_ore_kg += taken
        unit.repair_kwh += shop_kwh * share
        self.export_mass(taken)
        # _tick_action already decremented the counter; completion is physical
        # (the part is restored), the counter is only a stall bound (refuel).
        if unit.parts[part_name].wear <= 1e-9 or unit.action_ticks_left <= 0:
            self._complete_repair(unit, events)

    def _complete_repair(self, unit: Unit, events: list) -> None:
        part_name = getattr(unit, "repair_part", None)
        unit.current = None
        unit.state_label = "idle"
        unit.action_ticks_left = 0
        if part_name is None:
            return
        removed = max(
            0.0, getattr(unit, "repair_wear_before", 0.0) - unit.parts[part_name].wear
        )
        unit.repair_part = None
        if removed > 1e-9:
            events.append(
                {
                    "event": "PART_REPAIRED",
                    "unit_id": unit.id,
                    "part": part_name,
                    "wear_removed": round(removed, 4),
                    "wear_left": round(unit.parts[part_name].wear, 4),
                    "ore_kg": round(getattr(unit, "repair_ore_kg", 0.0), 3),
                    "kwh": round(getattr(unit, "repair_kwh", 0.0), 3),
                }
            )

    # ---------------- GEO-10 slice 2: the survey-operations actions ----------------
    # The runtime verbs over the pure survey-operations library
    # (world/sampling.py, built night 66): validate -> compute the
    # record AT START through the library (the per-tick energy draw then
    # matches the record the op will book) -> consume per tick -> fire
    # the honest event with the library's to_facts() at completion.
    # Legacy brains never propose these, so every legacy run is
    # byte-identical (no draws, no events, no state moves).

    def _geo_op_plan(
        self, unit: Unit, kind: str, record: dict, events: list, label: str
    ) -> bool:
        """Book one validated survey op's duration/draw and start it.

        Ticks come from the record's own ``time_min`` (1 tick = 1 sim
        minute); the energy draw is the record's ``energy_kj`` spread
        evenly over the op's ticks -- the completed op's books equal the
        library record exactly. The upfront feasibility gate refuses
        when the battery cannot cover the whole op. The booked figures
        stay RAW (no rounding): the completion event's kwh equals the
        in-flight ticket EXACTLY (a mid-op save replays the same book;
        the per-tick consume ledger is the same raw stream everywhere).
        """
        ticks = max(1, math.ceil(float(record["time_min"])))
        total_kwh = float(record["energy_kj"]) / 3600.0
        if unit.energy_kwh < total_kwh:
            self._fail(unit, "insufficient_energy_reserve", events)
            return False
        unit.geo_job = {
            "kind": kind,
            "record": record,
            "ticks": ticks,
            "kwh_per_tick": total_kwh / ticks,
            "total_kwh": total_kwh,
        }
        unit.action_ticks_left = ticks
        unit.state_label = label
        return True

    def _start_survey(self, unit: Unit, action: Survey, events: list) -> bool:
        """Validate and start one contact-survey station (TZ 60.2)."""
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", events)
            return False
        column = self._geo_column(action.x, action.y)
        if column is None:
            self._fail(unit, "no_subsurface_model", events)
            return False
        rec = sampling_mod.survey_site(
            column,
            action.x,
            action.y,
            sampling_mod.ROVER_SURVEY,
            self.tick,
            self._rngs.get(_GEO_RNG_STREAM),
        )
        if isinstance(rec, str):  # defensive: the column always has a surface
            self._fail(unit, "survey_refused", events, detail=rec)
            return False
        return self._geo_op_plan(unit, "survey", rec.to_facts(), events, "surveying")

    def _start_dig(self, unit: Unit, action: Dig, events: list) -> bool:
        """Validate and start one scoop bite (TZ 60.4)."""
        if unit.parts["manipulator"].failed:
            self._fail(unit, "part_failed_manipulator", events)
            return False
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", events)
            return False
        column = self._geo_column(action.x, action.y)
        if column is None:
            self._fail(unit, "no_subsurface_model", events)
            return False
        if (
            unit.samples_mass_kg + sampling_mod.ROVER_SCOOP.sample_mass_kg
            > SAMPLE_STORE_CAP_KG
        ):
            # the honest worst-case gate: the nominal full bite is the
            # upper bound of what the op can put on the rack.
            self._fail(unit, "sample_store_full", events)
            return False
        rec = sampling_mod.dig_sample(
            column,
            action.x,
            action.y,
            sampling_mod.ROVER_SCOOP,
            self.tick,
            self._rngs.get(_GEO_RNG_STREAM),
        )
        if isinstance(rec, str):
            # the library's honest refusal (consolidated ground beyond
            # the blade's cutting limit) surfaces as the runtime event.
            self._fail(unit, "scoop_cannot_cut", events, detail=rec)
            return False
        return self._geo_op_plan(unit, "dig", rec.to_facts(), events, "digging")

    def _start_drill(self, unit: Unit, action: Drill, events: list) -> bool:
        """Validate and start one coring run (TZ 60.5)."""
        if unit.parts["drill"].failed:
            self._fail(unit, "part_failed_drill", events)
            return False
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", events)
            return False
        column = self._geo_column(action.x, action.y)
        if column is None:
            self._fail(unit, "no_subsurface_model", events)
            return False
        depth = float(action.depth_m)
        if not depth > 0.0:
            self._fail(unit, "bad_depth", events)
            return False
        if depth > sampling_mod.ROVER_DRILL.max_depth_m:
            # the EQUIPMENT's own cap (TZ 60.5) -- a refusal, never a
            # silent clamp; the library's own cap (pinned in the
            # sampling battery) holds the same line.
            self._fail(
                unit,
                "depth_beyond_equipment",
                events,
                detail=(
                    f"requested depth {depth:.1f} m exceeds the drill's "
                    f"equipment limit {sampling_mod.ROVER_DRILL.max_depth_m:.1f} m "
                    "(TZ 60.5: depth is bounded by the equipment, not by a code cap)"
                ),
            )
            return False
        rec = sampling_mod.drill_core(
            column,
            action.x,
            action.y,
            sampling_mod.ROVER_DRILL,
            depth,
            self.tick,
            self._rngs.get(_GEO_RNG_STREAM),
        )
        if isinstance(rec, str):  # defensive: the caps were pre-checked
            self._fail(unit, "drill_refused", events, detail=rec)
            return False
        facts = rec.to_facts()
        core_mass = sum(
            float(iv["recovered_mass_kg"]) for iv in facts["intervals"]
        )
        if unit.samples_mass_kg + core_mass > SAMPLE_STORE_CAP_KG:
            self._fail(unit, "sample_store_full", events)
            return False
        return self._geo_op_plan(unit, "drill", facts, events, "drilling")

    def _start_gpr(self, unit: Unit, action: GprScan, events: list) -> bool:
        """Validate and start one GPR profile (TZ 60.3)."""
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", events)
            return False
        column = self._geo_column(action.x, action.y)
        if column is None:
            self._fail(unit, "no_subsurface_model", events)
            return False
        # The DEEP-body hint: a typed deposit of access class 'deep'
        # under the cell is a massive dielectric body -- the radar may
        # see an echo. The GEOMETRY (its top depth) is the ONLY fact
        # that crosses into the method: never the type, never the
        # composition (TZ 60.3's indirect-anomaly clause).
        anomaly_top: float | None = None
        did = self._typed_cells.get((int(action.x) % self.width, int(action.y)))
        if did is not None:
            dep = self._typed_index.get(did)
            if dep is not None and dep.access_class == "deep":
                anomaly_top = float(dep.depth_top_m)
        rec = sampling_mod.gpr_scan(
            column,
            action.x,
            action.y,
            sampling_mod.ROVER_GPR,
            self.tick,
            self._rngs.get(_GEO_RNG_STREAM),
            anomaly_top_m=anomaly_top,
        )
        if isinstance(rec, str):  # defensive: gpr_scan has no refusal path
            self._fail(unit, "gpr_refused", events, detail=rec)
            return False
        return self._geo_op_plan(unit, "gpr", rec.to_facts(), events, "scanning")

    @staticmethod
    def _stored_remaining_mass(entry: dict) -> float:
        """The curated entry's REMAINING mass -- the library's own shape
        read (sampling.facts_remaining_mass, the ONE source)."""
        return sampling_mod.facts_remaining_mass(entry)

    def _start_analyze(self, unit: Unit, action: Analyze, events: list) -> bool:
        """Validate and start one onboard-lab analysis (TZ 60.6).

        The lab methods are the closed preset vocabulary
        (sampling.LAB_PRESETS); the sample must be the unit's own curated
        material with enough REMAINING mass for the method's aliquot; the
        compute part must be operational (the instruments are
        compute-bound -- the APXS/CheMin-class payload is part of the
        prospector complement this rover class books by design).
        """
        spec = sampling_mod.LAB_PRESETS.get(action.method)
        if spec is None:
            self._fail(unit, "bad_method", events)
            return False
        if unit.parts["compute"].failed:
            self._fail(unit, "part_failed_compute", events)
            return False
        entry = unit.samples.get(action.sample_id)
        if entry is None:
            self._fail(unit, "unknown_sample", events)
            return False
        try:
            remaining = self._stored_remaining_mass(entry)
        except (TypeError, ValueError):
            self._fail(
                unit, "sample_corrupt", events, detail="malformed store entry"
            )
            return False
        if remaining < spec.sample_mass_kg:
            self._fail(
                unit,
                "sample_exhausted",
                events,
                detail=(
                    f"source mass {remaining:.4f} kg is below {action.method}'s "
                    f"{spec.sample_mass_kg:.4f} kg sample requirement"
                ),
            )
            return False
        ticks = max(1, math.ceil(spec.time_min))
        total_kwh = spec.energy_kj / 3600.0  # raw (see _geo_op_plan)
        if unit.energy_kwh < total_kwh:
            self._fail(unit, "insufficient_energy_reserve", events)
            return False
        unit.geo_job = {
            "kind": "analyze",
            "sample_id": action.sample_id,
            "method": action.method,
            "ticks": ticks,
            "kwh_per_tick": total_kwh / ticks,
            "total_kwh": total_kwh,
        }
        unit.action_ticks_left = ticks
        unit.state_label = "analyzing"
        return True

    def _tick_geo_op(self, unit: Unit, events: list) -> None:
        """One tick of a survey operation: pay the draw, maybe complete."""
        job = getattr(unit, "geo_job", None)
        if job is None:
            # a foreign/lost start (defensive): nothing to progress
            unit.current = None
            unit.state_label = "idle"
            return
        if not unit.consume(float(job["kwh_per_tick"])):
            # The battery died mid-op: the op FAILS honestly -- the bite
            # never happened / the barrel was never pulled, so nothing is
            # curated and nothing is booked but the energy already spent.
            self._fail(unit, "brownout", events)
            unit.queue.clear()
            unit.current = None
            unit.geo_job = None
            unit.state_label = "idle"
            return
        if unit.action_ticks_left <= 0:
            self._complete_geo_op(unit, events)
            unit.current = None
            unit.state_label = "idle"

    def _ingest_geo_beliefs(
        self, unit: Unit, cell: tuple[int, int], facts: dict
    ) -> None:
        """Feed one measurement's facts to the unit's belief store (GEO-10).

        The epistemic seam: ONLY the facts dict crosses (raw numbers +
        the explicitly-labeled interpretation + provenance -- beliefs
        never read truth, and the survey facts are field observations
        by construction). Brains without a belief store (or with a
        foreign one) are skipped politely -- the getattr discipline.
        """
        store = getattr(unit.brain, "beliefs", None)
        ingest = getattr(store, "ingest_geo_facts", None)
        if callable(ingest):
            ingest(cell, facts, self.tick)

    def _complete_geo_op(self, unit: Unit, events: list) -> None:
        """Resolve one finished survey operation (GEO-10 slice 2).

        The books: the dig/drill take enters the unit's curated store
        and the world's curated-geology credit (the material left the
        UNTRACKED geological column, not the minable ore grid); the
        drill's bit wear lands on the drill part (the library's
        bit-wear model IS the honest rate); the events carry the
        library's to_facts() payloads; the SURVEY/GPR/ANALYSIS facts
        additionally reach the unit's belief store as revisable
        knowledge (the dig/drill records are physical-take provenance,
        not agent-facing knowledge -- the agent-facing view of any
        curated material is a laboratory Measurement, never the take).
        """
        job = unit.geo_job
        unit.geo_job = None
        if job is None:  # defensive
            return
        kind = job["kind"]
        record = job.get("record")
        if kind == "survey":
            x, y = int(record["x"]), int(record["y"])
            events.append(
                {
                    "event": "SURVEY_DONE",
                    "unit_id": unit.id,
                    "x": x,
                    "y": y,
                    "kwh": job["total_kwh"],
                    "facts": record,
                }
            )
            self._ingest_geo_beliefs(unit, (x, y), record)
        elif kind == "dig":
            x, y = int(record["x"]), int(record["y"])
            sample_id = record["sample_id"]
            unit.samples[sample_id] = record
            self._curated_geology_kg += float(record["mass_kg"])
            self._apply_wear(unit, "manipulator", DIG_MANIP_WEAR, events)
            events.append(
                {
                    "event": "SAMPLE_TAKEN",
                    "unit_id": unit.id,
                    "x": x,
                    "y": y,
                    "sample_id": sample_id,
                    "kwh": job["total_kwh"],
                    "facts": record,
                }
            )
        elif kind == "drill":
            x, y = int(record["x"]), int(record["y"])
            core_id = record["core_id"]
            core_mass = sum(
                float(iv["recovered_mass_kg"]) for iv in record["intervals"]
            )
            if core_mass > 0.0:
                # only what physically came up is curated (a jammed or
                # fully lost run stores nothing -- the loss stays visible
                # in the event's facts, never a phantom rack entry).
                unit.samples[core_id] = record
                self._curated_geology_kg += core_mass
            self._apply_wear(
                unit, "drill", float(record["wear_consumed"]), events
            )
            events.append(
                {
                    "event": "CORE_RECOVERED",
                    "unit_id": unit.id,
                    "x": x,
                    "y": y,
                    "core_id": core_id,
                    "recovered_m": record["recovered_m"],
                    "kwh": job["total_kwh"],
                    "facts": record,
                }
            )
        elif kind == "gpr":
            x, y = int(record["x"]), int(record["y"])
            events.append(
                {
                    "event": "GPR_SCANNED",
                    "unit_id": unit.id,
                    "x": x,
                    "y": y,
                    "kwh": job["total_kwh"],
                    "facts": record,
                }
            )
            self._ingest_geo_beliefs(unit, (x, y), record)
        elif kind == "analyze":
            self._complete_geo_analyze(unit, job, events)

    def _complete_geo_analyze(
        self, unit: Unit, job: dict, events: list
    ) -> None:
        """Resolve one finished laboratory analysis (TZ 60.6)."""
        entry = unit.samples.get(job["sample_id"])
        if entry is None:  # defensive: the start validated it
            self._fail(unit, "unknown_sample", events)
            return
        spec = sampling_mod.LAB_PRESETS.get(job["method"])
        if spec is None:  # defensive
            self._fail(unit, "bad_method", events)
            return
        try:
            record = sampling_mod.record_from_facts(entry)
        except ValueError as exc:
            self._fail(unit, "sample_corrupt", events, detail=str(exc))
            return
        result = sampling_mod.analyze_sample(
            record,
            job["method"],
            spec,
            self.tick,
            self._rngs.get(_GEO_RNG_STREAM),
        )
        if isinstance(result, str):
            # the honest lab refusal (defensive: the start pre-checked
            # the aliquot mass; the curated record stays untouched).
            self._fail(unit, "sample_exhausted", events, detail=result)
            return
        facts = result.to_facts()
        # The aliquot physically leaves the rack into the oven/chamber:
        # consumed_mass_kg is ADDITIVE on the entry (the record's own
        # mass fields stay the provenance of the take), the world's
        # lab-consumed book mirrors it for the mass ledger.
        entry["consumed_mass_kg"] = round(
            float(entry.get("consumed_mass_kg", 0.0)) + spec.sample_mass_kg, 6
        )
        self._lab_consumed_kg += spec.sample_mass_kg
        events.append(
            {
                "event": "ANALYSIS_DONE",
                "unit_id": unit.id,
                "sample_id": job["sample_id"],
                "method": job["method"],
                "kwh": job["total_kwh"],
                "facts": facts,
            }
        )
        # the measurement reaches the belief store at the sample's site
        self._ingest_geo_beliefs(
            unit, (int(record.x), int(record.y)), facts
        )

    def _tick_action(self, unit: Unit, events: list) -> None:
        """One tick of progress on the unit's current long action."""
        action = unit.current
        unit.action_ticks_left -= 1
        if isinstance(action, (MoveTo, ReturnHome)):
            unit.move_delay_left -= 1
            while unit.move_delay_left <= 0:
                nxt = unit.path[unit.path_pos]
                if not unit.consume(MOVE_COST_PER_TILE):
                    self._fail(unit, "brownout", events)
                    unit.queue.clear()
                    unit.current = None
                    unit.path = None
                    return
                unit.x, unit.y = int(nxt[0]), int(nxt[1])
                # Impact wear: rough terrain is harder on the chassis (spec 4.3).
                self._apply_wear(
                    unit, "chassis", MOVE_WEAR_BY_TERRAIN[int(self.terrain[nxt])], events
                )
                unit.path_pos += 1
                if unit.path_pos >= len(unit.path):
                    unit.current = None
                    unit.path = None
                    events.append(
                        {"event": "ARRIVED", "unit_id": unit.id, "x": unit.x, "y": unit.y}
                    )
                    return
                unit.move_delay_left += self._move_delay_for(unit, nxt)
                unit.move_delay_total = max(1, int(unit.move_delay_left))
        elif isinstance(action, (Mine, Salvage)):
            if unit.action_ticks_left <= 0:
                self._complete_action(unit, events)
                unit.current = None
        elif isinstance(action, Refuel):
            self._tick_refuel(unit, events)
        elif isinstance(action, Repair):
            self._tick_repair(unit, events)
        elif isinstance(action, (Survey, Dig, Drill, GprScan, Analyze)):
            self._tick_geo_op(unit, events)
        elif isinstance(action, Wait):
            if unit.action_ticks_left <= 0:
                unit.current = None
                unit.state_label = "idle"

    def _complete_action(self, unit: Unit, events: list) -> None:
        """Resolve a finished long action — mining or salvage (the only rng draw)."""
        action = unit.current
        if isinstance(action, Mine):
            self._mine_op_complete(unit, action.x, action.y, events)
        elif isinstance(action, Salvage):
            wreck = self._wreck_at(action.x, action.y)
            if wreck is None:
                self._fail(unit, "wreck_gone", events)
                return
            take = min(
                wreck.mass_kg,
                SALVAGE_OP_CAP_KG,
                CARGO_CAP_KG - unit.cargo_kg,
            )
            if take <= 0:
                self._fail(unit, "no_space", events)
                return
            self.wrecks[wreck.id] = wreck._replace(mass_kg=wreck.mass_kg - take)
            unit.cargo["scrap"] = unit.cargo.get("scrap", 0.0) + take
            unit.salvaged_total_kg += take
            # B-1 (canon §21.3): salvaged structural mass is BOOKED DRY
            # (metal, not crust) -- the parcel book prevents the wreck's
            # steel from claiming the crust's water at the seams. Only a
            # measured WET body's books are consumed downstream (a dry
            # body's fallback share is already 0.0 -- the same number);
            # the other scenes keep the exact legacy books.
            if self._crust_water_wt is not None and self._crust_water_wt > 0.0:
                unit.cargo_book_kg["scrap"] = (
                    unit.cargo_book_kg.get("scrap", 0.0) + take
                )
                unit.cargo_water_kg["scrap"] = (
                    unit.cargo_water_kg.get("scrap", 0.0) + 0.0
                )
            self._apply_wear(unit, "manipulator", SALVAGE_MANIP_WEAR, events)
            events.append(
                {
                    "event": "SALVAGE_COMPLETED",
                    "unit_id": unit.id,
                    "wreck_id": wreck.id,
                    "mass_kg": round(take, 3),
                }
            )
            if self.wrecks[wreck.id].mass_kg <= 1e-6:
                del self.wrecks[wreck.id]
                events.append(
                    {
                        "event": "WRECK_CLEARED",
                        "wreck_id": wreck.id,
                        "x": wreck.x,
                        "y": wreck.y,
                    }
                )

    def _mine_op_complete(
        self,
        unit: Unit,
        x: int,
        y: int,
        events: list,
        stamp_tick: int | None = None,
    ) -> float:
        """Resolve one finished mining op; returns the extracted mass (kg).

        The exact historical Mine branch of ``_complete_action`` (shared by
        the stepwise path and the analytic catch-up, P2-T2): the per-op rng
        factor draw stays in the "mining" registry stream (I-3), the yield
        can never exceed the ground or the cargo space (spec 23), wear goes
        through ``_apply_wear`` (PART_FAILED once at the crossing).
        ``stamp_tick`` stamps every event with the op's exact sim-tick.
        """
        local: list[dict[str, Any]] = []
        dep_id = int(self.deposit_ids[x, y])
        field = self.deposit_fields[dep_id]
        rng = self._rngs.get("mining")
        factor = 0.75 + 0.5 * float(rng.random())
        space = CARGO_CAP_KG - unit.cargo_kg
        available = float(self.deposit_abundance[x, y])
        # Yield can never exceed what the ground actually holds (spec 23:
        # no matter from nothing) nor the cargo space.
        yield_kg = min(available * factor, MINE_OP_CAP_KG, space, available)
        if yield_kg <= 0:
            self._fail(unit, "no_yield", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return 0.0
        self.deposit_abundance[x, y] -= yield_kg
        unit.cargo[field.kind] = unit.cargo.get(field.kind, 0.0) + yield_kg
        unit.mined_total_kg += yield_kg
        # B-1 (canon §21.3, 2026-12-49): the parcel provenance -- the
        # mined ore carries ITS OWN water share, a per-cell deterministic
        # draw from the body's registered band (mean-preserving; NO rng
        # stream consumed -- the mining stream stays bit-identical). The
        # books ride the cart and survive every container move below
        # (unload -> depot -> hold -> the conversion seams). A dry or
        # unmeasured crust books NOTHING (the legacy fallback keeps the
        # body's registered share, byte-identical).
        #
        # GEO-6 (night 64, gated VON_TYPED_MINING): under the gate the
        # draw MEAN re-bands to the TYPED deposit's own volatile truth
        # (ore_share x free+structural water of ITS carriers) -- the
        # same parcel_water_wt machinery, the same per-cell jitter, a
        # MORE honest mean: an ice lens books ice water, a dry deposit
        # books NOTHING even on a wet body. The B-1 function and the
        # books' mechanics are untouched (TZ 29.1: extend, never
        # replace); an unmeasured body (None) keeps the class-C
        # degenerate -- a typed mean is never invented for it. The
        # STRUCTURAL share of the booked water rides the companion book
        # and prices the dehydration premium at the seams.
        from vnp_sim.world.geochem import parcel_water_wt

        _mean_water = self._crust_water_wt
        _struct_frac = 0.0
        _dep = None
        from vnp_sim.engineering.refinery import books_active

        if books_active():
            _dep = self._typed_deposit_at(x, y)
            if _dep is not None and _mean_water is not None:
                _vol = float(_dep.ore_share) * (
                    float(_dep.volatile_free_wt)
                    + float(_dep.volatile_structural_wt)
                )
                _mean_water = min(1.0, _vol)
                if _vol > 0.0:
                    _struct_frac = float(_dep.volatile_structural_wt) / (
                        float(_dep.volatile_free_wt)
                        + float(_dep.volatile_structural_wt)
                    )
        if _mean_water is not None and _mean_water > 0.0:
            _share = parcel_water_wt(self._rngs.episode_seed, dep_id, x, y, _mean_water)
            unit.cargo_book_kg[field.kind] = (
                unit.cargo_book_kg.get(field.kind, 0.0) + yield_kg
            )
            unit.cargo_water_kg[field.kind] = (
                unit.cargo_water_kg.get(field.kind, 0.0) + yield_kg * _share
            )
            if _struct_frac > 0.0:
                # GEO-6: the mineral-bound share of THIS parcel's water
                unit.cargo_water_struct_kg[field.kind] = (
                    unit.cargo_water_struct_kg.get(field.kind, 0.0)
                    + yield_kg * _share * _struct_frac
                )
        if _dep is not None:
            # GEO-6: the COMPOSITION book -- the parcel's realized content
            # of the VON materials (exact stoichiometry x the route
            # table, ore_deposits.realized_contained -- the WORLD side of
            # the GEO-6 routing; the layer direction runs world ->
            # engineering, never the reverse). Rides the SAME kind key
            # the mass books ride, on its OWN typed-mass basis (the
            # water book is NOT the basis -- dry deposits carry metal);
            # the smelt seam reads the mix.
            from vnp_sim.world import ore_deposits as _od

            _cont = _od.realized_contained(
                _dep.carriers, float(_dep.ore_share), yield_kg
            )
            if _cont:
                from vnp_sim.engineering import refinery as _ref

                _ref.mix_contained(
                    unit.cargo_contained_kg.setdefault(field.kind, {}), _cont
                )
            unit.cargo_typed_kg[field.kind] = (
                unit.cargo_typed_kg.get(field.kind, 0.0) + yield_kg
            )
        unit.wear += 0.001
        self._apply_wear(unit, "drill", MINE_DRILL_WEAR, local)
        self._apply_wear(unit, "manipulator", MINE_MANIP_WEAR, local)
        _ev: dict[str, Any] = {
            "event": "MINING_COMPLETED",
            "unit_id": unit.id,
            "kind": field.kind,
            "yield_kg": round(yield_kg, 3),
            "x": x,
            "y": y,
        }
        if _dep is not None:
            # GEO-6 (gated): the POST-MINING facts only -- the deposit's
            # type and what the parcel BOOKED (the plant's realized
            # content). What the ground still hides stays hidden: no
            # reserves, no depth, no impurity table rides the event.
            _ev["deposit_dtype"] = _dep.dtype
            _ev["deposit_target"] = _dep.target
            _tbl = unit.cargo_contained_kg.get(field.kind) or {}
            _ev["booked_content_kg"] = {
                m: round(v, 3) for m, v in sorted(_tbl.items())
            }
        local.append(_ev)
        if float(self.deposit_abundance[x, y]) < MIN_USABLE_ABUNDANCE:
            local.append(
                {"event": "DEPOSIT_CELL_DEPLETED", "unit_id": unit.id, "x": x, "y": y}
            )
        self._stamp_and_extend(events, local, stamp_tick)
        return float(yield_kg)

    # ---------------- Conservation & fingerprints (P1-T05 support) ----------------
    @property
    def mass_now_kg(self) -> float:
        """Total tracked mass: deposits + cargo + stored + wrecks + alive bodies.

        Dead units' cargo lives inside their wreck (cleared at death), so only
        LIVING units' cargo is counted — a corpse carries nothing. GEO-10
        slice 2: the same holds for the living units' curated sample racks
        (dead racks ride their wreck; the term is 0.0 on every legacy path,
        float-exact).
        """
        deposits = float(self.deposit_abundance.sum())
        cargo = sum(u.cargo_kg for u in self.units.values() if u.alive)
        samples = sum(
            u.samples_mass_kg for u in self.units.values() if u.alive
        )
        stored = sum(self.stored_kg.values())
        wrecks = sum(w.mass_kg for w in self.wrecks.values())
        alive_bodies = sum(u.body_mass_kg for u in self.units.values() if u.alive)
        return deposits + cargo + stored + wrecks + alive_bodies + samples

    @property
    def initial_mass_kg(self) -> float:
        return self._initial_mass_kg

    @property
    def spawned_body_mass_kg(self) -> float:
        """Mass credited to units this world CREATED (scripted G0 units).
        Fleet-delivered rovers book on the IMPORT side instead -- a
        deploy must never conjure mass out of nothing (directive 2026-12-04).
        """
        return self._spawned_body_mass

    @property
    def mass_balance_error(self) -> float:
        """Conservation residual: must stay ~0 forever (spec 17.1, I-1 tests).

        Mass may leave (exported: boarding, ISRU loads, propellant synthesis)
        and arrive (imported: a living drone landing after an interplanetary
        hop); both flows are in the ledger, so the residual still cancels.
        GEO-10 slice 2: the curated geological material is off-ledger
        ground (the ore grid is the minable-mass carrier; a science bite
        is background geology), so it credits in the same spirit as the
        spawned unit bodies -- curated kg booked at the take, lab-
        consumed kg booked when an analysis burns its aliquot. Both
        terms are 0.0 on every legacy path (float-exact).
        """
        return self.mass_now_kg - (
            self.initial_mass_kg
            + self.spawned_body_mass_kg
            - self._exported_kg
            + self._imported_kg
            + self._curated_geology_kg
            - self._lab_consumed_kg
        )

    def export_mass(self, kg: float) -> None:
        """Mass that left this surface into a ship's hold (spec 17.1 ledger)."""
        if kg < 0:
            raise ValueError("negative export")
        self._exported_kg += kg

    def drain_pending(self) -> list[dict[str, Any]]:
        """Events raised outside advance() (export/import); flushes them now."""
        out, self._pending = self._pending, []
        return out

    def draw_depot(self, want_kg: float) -> float:
        """Move up to want_kg out of the depot (deterministic drain order:
        a sequential first-fit over sorted kinds -- NOT a proportional
        split; the drain order IS the intended semantics, this note exists
        so the next slice does not calibrate against the wrong model).

        Shared by the drone's ISRU plant and the ship's recall loading — the
        depot is one physical pile, so one draw routine owns it. The per-kind
        breakdown stays in `_last_draw` so a refused/rolled-back draw can be
        put back EXACTLY (bug fix 2026-12-05: the old refund wrote into a
        phantom "ore" key that does not exist in stored_kg, quietly leaking
        the mass out of the depot's books on every brownout refund).

        B-1 (canon §21.3): the PARCEL WATER BOOKS drain WITH the mass,
        proportionally inside each kind (the booked part of the drawn kg
        carries its own water share; the unbooked part carries none -- the
        consumer's fallback applies there). The drawn book parts land in
        `_last_draw_book` for the rollback and for the consumer's
        effective-share read (last_draw_water_share).
        """
        depot = sum(self.stored_kg.values())
        take = min(max(0.0, want_kg), depot)
        if take <= 0:
            self._last_draw = {}
            self._last_draw_book = {}
            self._last_draw_contained = {}
            self._last_draw_typed = {}
            self._last_draw_struct = {}
            return 0.0
        remaining = take
        breakdown: dict[str, float] = {}
        book_draw: dict[str, tuple[float, float]] = {}
        # GEO-6: the typed books' drawn companions (the same rollback
        # discipline as _last_draw_book -- the composition table, its OWN
        # typed mass basis and the structural water must be put back
        # EXACTLY on a refund).
        cont_draw: dict[str, dict[str, float]] = {}
        typed_draw: dict[str, float] = {}
        struct_draw: dict[str, float] = {}
        from vnp_sim.engineering.refinery import books_active

        for kind in sorted(self.stored_kg):
            part = min(self.stored_kg[kind], remaining)
            if part > 0.0:
                mass_k = float(self.stored_kg[kind])
                book_k = float(self.stored_book_kg.get(kind, 0.0))
                water_k = float(self.stored_water_kg.get(kind, 0.0))
                # proportional inside the kind: the drawn kg splits the
                # booked/unbooked shares exactly as the pile holds them
                if mass_k > 0.0 and book_k > 0.0:
                    frac = min(1.0, part / mass_k)
                    d_book = book_k * frac
                    d_water = water_k * frac
                else:
                    d_book = 0.0
                    d_water = 0.0
                if d_book > 0.0:
                    self.stored_book_kg[kind] = book_k - d_book
                    self.stored_water_kg[kind] = water_k - d_water
                    book_draw[kind] = (d_book, d_water)
                    if self.stored_book_kg[kind] <= 1e-12:
                        # the kind's provenance drained fully: clean the
                        # zero rows (the additive-save rule)
                        self.stored_book_kg.pop(kind, None)
                        self.stored_water_kg.pop(kind, None)
                if books_active() and mass_k > 0.0 and part > 0.0:
                    # GEO-6: the typed books drain with the SAME
                    # proportional fraction. The composition rides the
                    # TYPED mass basis (its own book -- never the water
                    # book: a dry deposit carries metal too); the struct
                    # water rides the water book.
                    from vnp_sim.engineering import refinery

                    _typed_k = float(self.stored_typed_kg.get(kind, 0.0) or 0.0)
                    _tbl = self.stored_contained_kg.get(kind)
                    if _tbl and _typed_k > 0.0:
                        _frac_t = min(1.0, part / mass_k)
                        _d_typed = _typed_k * _frac_t
                        _drawn = refinery.drain_contained(_tbl, _typed_k, _d_typed)
                        if _drawn:
                            cont_draw[kind] = _drawn
                            typed_draw[kind] = _d_typed
                            self.stored_typed_kg[kind] = max(
                                0.0, _typed_k - _d_typed
                            )
                            if self.stored_typed_kg[kind] <= 1e-12:
                                self.stored_typed_kg.pop(kind, None)
                        if not _tbl:
                            self.stored_contained_kg.pop(kind, None)
                    _struct = float(self.stored_water_struct_kg.get(kind, 0.0) or 0.0)
                    if _struct > 0.0 and d_water > 0.0 and water_k > 0.0:
                        _ds = _struct * (d_water / water_k)
                        self.stored_water_struct_kg[kind] = max(0.0, _struct - _ds)
                        if _ds > 0.0:
                            struct_draw[kind] = _ds
                        if self.stored_water_struct_kg.get(kind, 0.0) <= 1e-12:
                            self.stored_water_struct_kg.pop(kind, None)
            self.stored_kg[kind] -= part
            remaining -= part
            if part > 0.0:
                breakdown[kind] = part
            if remaining <= 0:
                break
        self._last_draw = breakdown
        self._last_draw_book = book_draw
        self._last_draw_contained = cont_draw
        self._last_draw_typed = typed_draw
        self._last_draw_struct = struct_draw
        return take

    def put_depot_exact(self) -> None:
        """Roll back the last draw_depot() call, kind by kind.

        The paired undo for the ISRU plant's power-gate refund: mass returns
        to the SAME kinds it came from (the depot is the truth owner) -- B-1:
        the PARCEL BOOKS return with it (the same kinds, the same shares).
        """
        for kind, kg in (self._last_draw or {}).items():
            self.stored_kg[kind] = self.stored_kg.get(kind, 0.0) + kg
        for kind, (b, w) in (getattr(self, "_last_draw_book", None) or {}).items():
            self.stored_book_kg[kind] = self.stored_book_kg.get(kind, 0.0) + b
            self.stored_water_kg[kind] = self.stored_water_kg.get(kind, 0.0) + w
        # GEO-6: the typed books return with it (the same kinds, the
        # same content; the depot is the truth owner).
        from vnp_sim.engineering import refinery as _ref

        for kind, tbl in (getattr(self, "_last_draw_contained", None) or {}).items():
            if tbl:
                _ref.mix_contained(self.stored_contained_kg.setdefault(kind, {}), tbl)
        for kind, t in (getattr(self, "_last_draw_typed", None) or {}).items():
            if t > 0.0:
                self.stored_typed_kg[kind] = (
                    float(self.stored_typed_kg.get(kind, 0.0)) + t
                )
        for kind, s in (getattr(self, "_last_draw_struct", None) or {}).items():
            if s > 0.0:
                self.stored_water_struct_kg[kind] = (
                    float(self.stored_water_struct_kg.get(kind, 0.0)) + s
                )

    def put_depot_part(self, kg: float) -> float:
        """B-1 (canon §21.3): return PART of the last draw_depot() batch.

        The parcel seams draw on the pile's MIX share estimate, then
        re-price the batch on the ACTUAL drawn mix (the sequential drain
        takes kinds in order -- the drawn batch is not the pile's
        average). When the window/battery cannot process the whole draw,
        the unprocessed ORE returns here with its proportional parcel
        books, kinds in REVERSE drain order (the last-drawn kind returns
        first -- the pile's composition stays honest). The remaining draw
        stays in `_last_draw`/`_last_draw_book`, so a later
        put_depot_exact still returns exactly what is left. Returns the
        mass actually returned.
        """
        draw = self._last_draw or {}
        left = max(0.0, float(kg))
        if left <= 0.0 or not draw:
            return 0.0
        books = getattr(self, "_last_draw_book", None) or {}
        conts = getattr(self, "_last_draw_contained", None) or {}
        typeds = getattr(self, "_last_draw_typed", None) or {}
        structs = getattr(self, "_last_draw_struct", None) or {}
        from vnp_sim.engineering import refinery as _ref

        returned = 0.0
        for kind in reversed(list(draw)):
            kind_drawn = float(draw[kind])
            if kind_drawn <= 0.0 or left <= 0.0:
                continue
            part = min(kind_drawn, left)
            self.stored_kg[kind] = self.stored_kg.get(kind, 0.0) + part
            b, w = books.get(kind, (0.0, 0.0))
            if b > 0.0 and kind_drawn > 0.0:
                fb = part / kind_drawn
                self.stored_book_kg[kind] = (
                    self.stored_book_kg.get(kind, 0.0) + b * fb
                )
                self.stored_water_kg[kind] = (
                    self.stored_water_kg.get(kind, 0.0) + w * fb
                )
                books[kind] = (b * (1.0 - fb), w * (1.0 - fb))
                s = float(structs.get(kind, 0.0) or 0.0)
                if s > 0.0:
                    self.stored_water_struct_kg[kind] = (
                        float(self.stored_water_struct_kg.get(kind, 0.0)) + s * fb
                    )
                    structs[kind] = s * (1.0 - fb)
            # GEO-6: the typed mass + content return the same proportional
            # share of THIS kind's drawn batch (the remaining draw keeps
            # its content for a later exact put-back).
            tbl = conts.get(kind)
            t = float(typeds.get(kind, 0.0) or 0.0)
            if tbl or t > 0.0:
                fb2 = min(1.0, part / kind_drawn)
                if tbl:
                    _ref.mix_contained(
                        self.stored_contained_kg.setdefault(kind, {}),
                        {m: v * fb2 for m, v in tbl.items()},
                    )
                    conts[kind] = {m: v * (1.0 - fb2) for m, v in tbl.items()}
                if t > 0.0:
                    self.stored_typed_kg[kind] = (
                        float(self.stored_typed_kg.get(kind, 0.0)) + t * fb2
                    )
                    typeds[kind] = t * (1.0 - fb2)
            draw[kind] = kind_drawn - part
            left -= part
            returned += part
        return returned

    def depot_water_share(self, body_share: float | None) -> float:
        """The whole-depot effective water share (the pre-draw mix read).

        B-1 (canon §21.3): the booked mass carries ITS OWN parcel share;
        the UNBOOKED mass (legacy ore, test seeds, pre-slice saves) keeps
        the body's registered share -- the documented fallback. Returns
        0.0 for an empty pile; the degenerate (None) bodies never call.
        """
        total = sum(self.stored_kg.values())
        if total <= 0.0 or body_share is None:
            return max(0.0, body_share or 0.0)
        water = 0.0
        for kind, mass_k in self.stored_kg.items():
            if mass_k <= 0.0:
                continue
            book_k = float(self.stored_book_kg.get(kind, 0.0))
            water_k = float(self.stored_water_kg.get(kind, 0.0))
            unbooked = max(0.0, mass_k - book_k)
            water += water_k + unbooked * float(body_share)
        return min(1.0, water / total)

    def last_draw_water_share(self, body_share: float | None) -> float:
        """The effective water share of the batch the LAST draw_depot
        returned (the kind-heterogeneous honest read: the sequential
        drain takes kinds in order, the drawn mix is NOT the pile's
        average -- the consumer's batch sizes on THIS number)."""
        draw = self._last_draw or {}
        if not draw:
            return 0.0
        total = sum(draw.values())
        if total <= 0.0 or body_share is None:
            return max(0.0, body_share or 0.0)
        books = getattr(self, "_last_draw_book", None) or {}
        water = 0.0
        for kind, part in draw.items():
            b, w = books.get(kind, (0.0, 0.0))
            water += w + max(0.0, part - b) * float(body_share)
        return min(1.0, water / total)

    def last_draw_struct_frac(self) -> float:
        """GEO-6: the STRUCTURAL share of the water in the batch the LAST
        draw_depot returned (the dehydration premium's basis: the
        mineral-bound fraction of the drawn parcel water; the unbooked
        crust water's mineral state is unknown and never invented)."""
        books = getattr(self, "_last_draw_book", None) or {}
        structs = getattr(self, "_last_draw_struct", None) or {}
        water = sum(w for _, w in books.values())
        if water <= 1e-12:
            return 0.0
        struct = sum(max(0.0, float(v)) for v in structs.values())
        return min(1.0, struct / water)

    def export_unit(self, unit_id: str) -> float:
        """A LIVING unit leaves this surface (boards a ship) — A-T03.

        Its cargo and body mass leave the planet's books via the export ledger
        (spec 17.1: mass is never destroyed, only relocated). Returns the
        exported cargo kg (the body boards the ship, whose hold tracks cargo).
        """
        unit = self.units[unit_id]
        if not unit.alive:
            raise ValueError(f"cannot export a dead unit: {unit_id}")
        cargo_kg = unit.cargo_kg
        # GEO-10 slice 2: the curated rack boards with the craft (its mass
        # leaves this surface's books through the export ledger).
        self._exported_kg += (
            cargo_kg + unit.body_mass_kg + unit.samples_mass_kg
        )
        del self.units[unit_id]
        self._pending.append(
            {
                "event": "UNIT_EXPORTED",
                "unit_id": unit_id,
                "cargo_kg": round(cargo_kg, 3),
                "body_mass_kg": round(unit.body_mass_kg, 3),
            }
        )
        return cargo_kg

    def import_unit(self, unit: Unit, fuel_kg: float) -> None:
        """A LIVING unit arrives from another planet (DRONE-F hop arrival).

        Body + cargo re-enter this planet's books through the IMPORT side of
        the export ledger (spec 17.1: mass is never destroyed, only relocated).
        Propellant stays fleet-level (a ship's tank is not on any surface's
        books either). Deposit beliefs are planet-local, so the brain is asked
        to forget them (spec 6.2 beliefs bug guard).
        """
        existing = self.units.get(unit.id)
        if existing is not None:
            if existing.alive:
                raise ValueError(f"duplicate unit id on arrival: {unit.id}")
            # A DEAD corpse with the same id: this is the replacement rover
            # the ship fabricated after the loss, arriving to the planet where
            # the old rover died. The corpse's body mass is already inside the
            # wreck; the dict entry is stale bookkeeping -- replace it.
            # (Bug fix 2026-12-03: the stale corpse used to crash the arrival.)
            del self.units[unit.id]
        if not unit.alive:
            raise ValueError(f"cannot import a dead unit: {unit.id}")
        # The landing burn puts the craft down at the designated landing zone
        # (the same safe-site selection ships use) — NOT at whatever tile
        # coordinates it happened to occupy on the PREVIOUS planet. Before
        # this rule an arrival could strand the unit on a cliff tile of the
        # new terrain — an impassable graph node: every MoveTo/ReturnHome
        # then answered `unreachable` forever (~400k refusals per long run).
        unit.x, unit.y = self.landing_site
        unit.fuel_kg = max(0.0, float(fuel_kg))
        unit.queue.clear()
        unit.current = None
        unit.action_ticks_left = 0
        unit.path = None
        unit.path_pos = 0
        unit.move_delay_left = 0
        unit.state_label = "idle"
        relocate = getattr(unit.brain, "on_relocate", None)
        if callable(relocate):
            relocate()
        # The body + cargo enter this planet's books through the IMPORT side of
        # the ledger (they were exported by the origin planet, spec 17.1); a
        # fresh-spawn body credit would double-count them.
        self._imported_kg += (
            unit.cargo_kg + unit.body_mass_kg + unit.samples_mass_kg
        )
        # An imported body carries wear history from the origin planet --
        # run the failure net on its first tick here.
        unit.parts_dirty = True
        self.units[unit.id] = unit
        self._pending.append(
            {
                "event": "UNIT_IMPORTED",
                "unit_id": unit.id,
                "cargo_kg": round(unit.cargo_kg, 3),
                "body_mass_kg": round(unit.body_mass_kg, 3),
                "fuel_kg": round(unit.fuel_kg, 3),
                "hops": unit.hops,
            }
        )

    def truth_fingerprint(self) -> str:
        """sha256 over world TRUTH only (units excluded) — firewall tests use it."""

        def _arr(a: np.ndarray) -> list:
            return np.asarray(a).tolist()

        payload = {
            "tick": self.tick,
            "heights": _arr(self.heights),
            "terrain": _arr(self.terrain),
            "deposit_ids": _arr(self.deposit_ids),
            "deposit_abundance": _arr(self.deposit_abundance),
            "stored_kg": dict(sorted(self.stored_kg.items())),
            "wrecks": sorted(
                (w.x, w.y, round(w.mass_kg, 6), w.died_tick) for w in self.wrecks.values()
            ),
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    # ---------------- Save/load (P1-T04) ----------------
    def to_dict(self) -> dict[str, Any]:
        d = {
            "world_version": _WORLD_VERSION,
            "scenario_id": self.scenario_id,
            "width": self.width,
            "height": self.height,
            "params": {
                "radius_km": self.params.radius_km,
                "gravity_ms2": self.params.gravity_ms2,
                "temp_c": self.params.temp_c,
                "age_gyr": self.params.age_gyr,
                "resource_rich": self.params.resource_rich,
                "landscape": self.params.landscape,
                # Night 26 planetology channels (absent in old saves ->
                # the SurfaceParams defaults -> byte-identical replay).
                "tectonics": self.params.tectonics,
                "atmosphere": self.params.atmosphere,
                "chemistry": [list(pair) for pair in self.params.chemistry],
            },
            "mare": self.mare.tolist(),
            "rough": self.rough.tolist(),
            "craters": [
                [round(lat, 6), round(lon, 6), round(d, 3)]
                for lat, lon, d in self.craters
            ],
            "tick": self.tick,
            "heights": self.heights.tolist(),
            "terrain": self.terrain.tolist(),
            "deposit_ids": self.deposit_ids.tolist(),
            "deposit_abundance": self.deposit_abundance.tolist(),
            "deposit_fields": [
                {
                    "id": f.id,
                    "kind": f.kind,
                    "center": [f.center[0], f.center[1]],
                    "hardness": f.hardness,
                    "concentration": f.concentration,
                }
                for f in self.deposit_fields
            ],
            "landing_site": list(self.landing_site),
            "stored_kg": dict(sorted(self.stored_kg.items())),
            "sun_flux": self.sun_flux,
            "sun_angle_rad": self.sun_angle_rad,
            "temperature_c": self.temperature_c,
            "units": [u.to_dict() for u in self.units.values()],
            "wrecks": [
                {
                    "id": w.id,
                    "unit_id": w.unit_id,
                    "x": w.x,
                    "y": w.y,
                    "mass_kg": w.mass_kg,
                    "died_tick": w.died_tick,
                    "cause": w.cause,
                }
                for _, w in sorted(self.wrecks.items())
            ],
            "rng_state": self._rngs.to_state(),
            "initial_mass_kg": self._initial_mass_kg,
            "spawn_counter": self._spawn_counter,
            "wreck_counter": self._wreck_counter,
            "spawned_bodies": self._spawned_bodies,
            "spawned_body_mass_kg": self._spawned_body_mass,
            "exported_kg": self._exported_kg,
            "imported_kg": self._imported_kg,
        }
        # ENV-1: the weather parameters ride ONLY when a ledger exists (the
        # gate-open path) -- a gate-closed save stays byte-identical. The
        # ledger itself is rebuilt on load (it replays deterministically).
        # N26: the body's own hazard-profile inputs (atmosphere class /
        # composition / pressure) ride the same block -- a reloaded ledger
        # must replay the SAME profile, not fall back to the martian analog.
        if getattr(self, "_weather", None) is not None:
            d["weather"] = {
                "env_seed": self._env_seed,
                "planet_id": self._weather_planet_id,
                "period_days": self._weather_period_days,
                "atmosphere": self._weather_atmosphere,
                "composition": self._weather_composition,
                "pressure_bar": self._weather_pressure_bar,
            }
        # B-1 (canon §21.3): the depot's parcel water books ride the save
        # ONLY when the pile carries provenance (the 3-R additive idiom;
        # a pre-slice save keeps the exact legacy dict).
        if self.stored_book_kg:
            d["stored_book_kg"] = {
                k: float(v) for k, v in sorted(self.stored_book_kg.items())
            }
            d["stored_water_kg"] = {
                k: float(v) for k, v in sorted(self.stored_water_kg.items())
            }
        # GEO-6: the typed depot books ride under the same idiom (a
        # pre-GEO-6 save keeps the exact legacy dict). The typed TRUTH
        # attach never rides: it is pure data derived from the episode
        # seed (set_typed_deposits rebuilds it at the next attach).
        if self.stored_contained_kg:
            d["stored_contained_kg"] = {
                k: {m: float(x) for m, x in sorted(v.items())}
                for k, v in sorted(self.stored_contained_kg.items())
            }
            d["stored_water_struct_kg"] = {
                k: float(v)
                for k, v in sorted(self.stored_water_struct_kg.items())
            }
            d["stored_typed_kg"] = {
                k: float(v) for k, v in sorted(self.stored_typed_kg.items())
            }
        # GEO-10 slice 2: the curated-geology mass books ride the save
        # ONLY when material was ever taken/analyzed (the 3-R additive
        # idiom; a pre-slice save keeps the exact legacy dict).
        if self._curated_geology_kg > 0.0:
            d["curated_geology_kg"] = float(self._curated_geology_kg)
        if self._lab_consumed_kg > 0.0:
            d["lab_consumed_kg"] = float(self._lab_consumed_kg)
        # GEO-12 slice 2b: the deep-mining state rides the save ONLY
        # when deep rock was ever drawn (the additive idiom; the hole
        # book carries the drilled depth + the cell, the depletion
        # ledger the drawn ore kg per body -- both JSON-safe).
        if self._typed_drawn_kg:
            d["typed_drawn_kg"] = {
                k: float(v) for k, v in sorted(self._typed_drawn_kg.items())
            }
        if self._deep_holes:
            d["deep_holes"] = {
                k: dict(v) for k, v in sorted(self._deep_holes.items())
            }
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorldState:
        if data["world_version"] != _WORLD_VERSION:
            raise ValueError(f"unsupported world version: {data['world_version']}")
        world = cls.__new__(cls)
        world._rngs = RngRegistry.from_state(data["rng_state"])
        params = dict(data["params"])
        # Night 26: JSON brings the chemistry back as lists of lists; the
        # frozen dataclass wants tuple pairs (old saves lack the key ->
        # the default () -> byte-identical replay).
        params["chemistry"] = tuple(
            (str(pair[0]), float(pair[1])) for pair in params.get("chemistry", [])
        )
        world.params = terrain_mod.SurfaceParams(**params)
        world.width = int(data["width"])
        world.height = int(data["height"])
        world.mare = np.asarray(data["mare"], dtype=bool)
        world.rough = np.asarray(data["rough"], dtype=np.float32)
        world.craters = [
            (float(c[0]), float(c[1]), float(c[2])) for c in data.get("craters", [])
        ]
        world.tick = int(data["tick"])
        world.heights = np.asarray(data["heights"], dtype=np.float32)
        world.terrain = np.asarray(data["terrain"], dtype=np.uint8)
        world.deposit_ids = np.asarray(data["deposit_ids"], dtype=np.int16)
        world.deposit_abundance = np.asarray(data["deposit_abundance"], dtype=np.float64)
        world.deposit_fields = [
            deposits_mod.DepositField(
                id=int(f["id"]),
                kind=f["kind"],
                center=(int(f["center"][0]), int(f["center"][1])),
                hardness=float(f["hardness"]),
                concentration=float(f["concentration"]),
            )
            for f in data["deposit_fields"]
        ]
        world.landing_site = (int(data["landing_site"][0]), int(data["landing_site"][1]))
        # GEO-4 (night 62): the sensing caches are DERIVED state (pure
        # functions of truth/ids/seed/tick) -- never saved, rebuilt on
        # the first snapshot after the load, replay-identical.
        world._sense_cache = None
        world._sense_kinds = None
        world.stored_kg = dict(data["stored_kg"])
        # B-1 (canon §21.3): the parcel books resume (a pre-slice save
        # reads empty dicts -- the honest no-provenance resume).
        world.stored_book_kg = {
            str(k): float(v)
            for k, v in (data.get("stored_book_kg") or {}).items()
        }
        world.stored_water_kg = {
            str(k): float(v)
            for k, v in (data.get("stored_water_kg") or {}).items()
        }
        # GEO-6: the typed depot books resume (a pre-GEO-6 save reads
        # empty dicts); the typed truth attach resets to the honest
        # None (no typed layer until the next set_typed_deposits -- the
        # background composition, never an invented map).
        world.stored_contained_kg = {
            str(k): {str(m): float(x) for m, x in (v or {}).items()}
            for k, v in (data.get("stored_contained_kg") or {}).items()
        }
        world.stored_water_struct_kg = {
            str(k): float(v)
            for k, v in (data.get("stored_water_struct_kg") or {}).items()
        }
        world.stored_typed_kg = {
            str(k): float(v) for k, v in (data.get("stored_typed_kg") or {}).items()
        }
        world._typed_deposits = None
        world._typed_index = {}
        world._typed_cells = {}
        # GEO-10 slice 2: the curated-geology mass books resume (a
        # pre-slice save reads the honest 0.0 -- no invented material);
        # the stratigraphic truth attach NEVER rides the save (pure
        # derived data -- the sim re-attaches at the next get_surface,
        # the set_typed_deposits semantics; a direct from_dict keeps the
        # honest None -> every survey verb refuses no_subsurface_model).
        world._subsurface = None
        world._subsurface_grid = None
        world._curated_geology_kg = float(data.get("curated_geology_kg", 0.0))
        world._lab_consumed_kg = float(data.get("lab_consumed_kg", 0.0))
        # GEO-12 slice 2b: the deep-mining books resume (a pre-slice
        # save reads the honest empty ledgers -- no invented depletion)
        world._typed_drawn_kg = {
            str(k): float(v)
            for k, v in (data.get("typed_drawn_kg") or {}).items()
        }
        world._deep_holes = {
            str(k): dict(v)
            for k, v in (data.get("deep_holes") or {}).items()
        }
        # GEO-8: the derived-world transients (the typed map rebuilds on
        # the next attach; the surface audit book resumes empty -- the
        # grid itself is the persisted truth).
        world._typed_map = None
        world._derived_surface_kg = {}
        world.sun_flux = float(data["sun_flux"])
        world.sun_angle_rad = float(data["sun_angle_rad"])
        world.temperature_c = float(data["temperature_c"])
        world._initial_mass_kg = float(data["initial_mass_kg"])
        world._graph = pathfinding.build_graph(world.terrain)
        world.units = {u["id"]: Unit.from_dict(u, ScriptedBrain) for u in data["units"]}
        world.wrecks = {
            int(w["id"]): Wreck(
                id=int(w["id"]),
                unit_id=w["unit_id"],
                x=int(w["x"]),
                y=int(w["y"]),
                mass_kg=float(w["mass_kg"]),
                died_tick=int(w["died_tick"]),
                cause=w["cause"],
            )
            for w in data["wrecks"]
        }
        world._spawn_counter = int(data["spawn_counter"])
        world._wreck_counter = int(data["wreck_counter"])
        world._spawned_bodies = int(data["spawned_bodies"])
        world._spawned_body_mass = float(data.get("spawned_body_mass_kg", 0.0))
        world._exported_kg = float(data.get("exported_kg", 0.0))
        world._imported_kg = float(data.get("imported_kg", 0.0))
        world._pending = []
        # ENV-1: the pre-ENV-1 saves (and gate-closed saves) carry no weather
        # block -- the attributes still EXIST (the defensive defaults), the
        # ledger rebuilds lazily when a saved block names its parameters.
        wdata = data.get("weather")
        world._env_seed = wdata.get("env_seed") if wdata else None
        world._weather = None
        world._weather_period_days = wdata.get("period_days") if wdata else None
        world._weather_planet_id = wdata.get("planet_id") if wdata else None
        # Night 26: the hazard-profile inputs (absent in pre-N26 saves ->
        # the defensive martian-analog defaults -- the historical shape).
        world._weather_atmosphere = wdata.get("atmosphere") if wdata else None
        world._weather_composition = (
            str(wdata.get("composition", "")) if wdata else ""
        )
        world._weather_pressure_bar = wdata.get("pressure_bar") if wdata else None
        return world
