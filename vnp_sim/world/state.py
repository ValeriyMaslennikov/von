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

import dataclasses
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
    AnalyzeSample,
    AnyAction,
    DigSample,
    DrillCore,
    Mine,
    MoveTo,
    NoOp,
    Refuel,
    Repair,
    ReturnHome,
    Salvage,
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
from vnp_sim.world import environment, mine_panel, sensing, weather
from vnp_sim.world import sampling as survey_mod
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

# --- GEO-10 slice 2 (TZ PART XX 60.4-60.6, night 67): the survey runtime ---
# The sample RACK: the rover's investigation-scale core/sample store.
# 15 kg -- Class-C honest mid-band of the task's own 10-20 kg Class-B
# bracket (the Curiosity drill-sample precedent: each drill run
# delivered ~gram-to-50 g powder aliquots to CHIMRA/SAM; a prospector's
# core rack holds ~20 full 2 m x 12 mm runs ~0.7 kg each plus scoop
# bites -- 15 kg is the honest rack, NOT an ore hold; CARGO_CAP_KG is
# the industrial 12 t cart, a completely different store).
SAMPLE_RACK_CAP_KG = 15.0
# The bounded per-unit lab log (the snapshot's lab_results block): the
# most recent measurements the brain re-interprets (TZ 60.7); old lines
# fall off the tail -- the EVENTS keep the full history.
LAB_LOG_CAP = 8
# The registry stream the survey verbs draw from (the per-op run factor
# and the lab noise realizations -- one named stream, lazily created:
# legacy runs never propose a survey verb, so the stream -- and the
# byte-identity of every historical save -- is untouched by default).
SURVEY_STREAM = "survey"
# One world tick = 60 sim-seconds = one minute of wall-clock drilling:
# the sampling library books time in minutes, so the tick conversion is
# exact (ceil: a partial minute occupies the next tick).
_KJ_PER_KWH = 3600.0

# --- GEO-10/12 (TZ PART XX 62.2, night 67): deep mining through boreholes ---
# The hoisted batch is SMALLER than a surface bite and costs MORE: real
# vertical-hole extraction runs a winch/crusher cycle against surface
# scraping. Class-C multipliers on the EXISTING books (no second energy
# or time balance -- the same MINE_* constants, scaled).
DEEP_MINE_OP_CAP_KG = 600.0  # the hoisted batch vs the 1500 kg surface bite
DEEP_MINE_ENERGY_MULT = 2.5  # hoisting + primary crush from depth
DEEP_MINE_TIME_MULT = 1.8  # the winch cycle vs surface scraping
DEEP_MINE_DRILL_WEAR = 6e-3  # the drill head chewing hard rock at depth
DEEP_MINE_MANIP_WEAR = 2e-3  # the handling cycle of a 600 kg batch
# The deep body's remaining-rock floor: below it the borehole is spent
# (the honest 'deep body depleted' refusal; Class-C: the last recoverable
# stretch of a wireline hole).
_DEEP_MINE_FLOOR_KG = 1000.0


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
        # GEO-12 slice 3 (TZ PART XX 62.4, night 67 wave 2): the parcel
        # PROVENANCE books -- per kind, {deposit did: kg}: WHICH typed
        # body each kilogram of the depot's typed ore came from. The
        # beneficiation runtime verb re-derives the per-carrier rows from
        # the deposit's own truth through this book (stoichiometry stays
        # world-side; the CarrierSlice contract). Empty dicts = the
        # pre-GEO-12 legacy (the verb then refuses 'untyped batch
        # refuses beneficiation' -- an unprovenanced pile never invents
        # carriers). The cart half is keyed by unit id and merges into
        # the depot half at unload (the whole cart unloads, the B-1 rule).
        self.stored_parcel_dep_kg: dict[str, dict[str, float]] = {}
        self._cart_parcel_dep: dict[str, dict[str, dict[str, float]]] = {}
        # GEO-12 slice 3 (TZ 62.10): the parcel WATER CLASS books -- per
        # kind, {class: kg} in the refinery's classify vocabulary
        # (ice|liquid|structural|pore|adsorbed): the SAME free/structural
        # split the binary books carry, stated as EXPLICIT class rows
        # through the ONE classify_parcel_water machine (never a second
        # water machine; pore/adsorbed stay honest zeros today -- the
        # GEO-3 volatile truth registers no such split, the registered
        # remainder). Rides the cart/depot chain additively.
        self.stored_water_class_kg: dict[str, dict[str, float]] = {}
        self._cart_water_class: dict[str, dict[str, dict[str, float]]] = {}
        # GEO-8: the DERIVED world carries its typed map from construction
        # (the grid was derived FROM it) -- attach immediately so the
        # books' seams (_typed_deposit_at) see the same truth that shaped
        # the grid. The legacy world attaches from the sim's surface seam.
        if self._typed_map is not None:
            self.set_typed_deposits(self._typed_map)
        # GEO-10 slice 2 (night 67, TZ PART XX 60): the survey runtime's
        # stores. ALL FOUR are additive and ride the save only when
        # non-empty (the stored_book_kg idiom) -- a pre-GEO-10 save loads
        # with the exact historical dict.
        # The injected SUBSURFACE context (set_survey_context -- the
        # set_typed_deposits precedent; None = the survey verbs refuse
        # 'no subsurface context', NEVER inventing ground). NEVER
        # serialized: pure derived truth, re-attached by the sim.
        self._survey_context: object | None = None
        # Per-unit SAMPLE RACKS: unit_id -> [full-precision SampleRecord
        # maps...]. The rack is INVESTIGATION-SCALE provenance, off the
        # economic mass ledger BY DESIGN (documented at the verb): the
        # fuel-tank precedent -- sub-kg bites/cores come from the
        # stratigraphic column (the geological background the P1-T05 ore
        # grid does not model), never from the minable tonnage, and they
        # never enter the cargo/stored cycle. The tonnage path (deep
        # mining through a borehole) IS fully ledgered.
        self._sample_racks: dict[str, list[dict[str, Any]]] = {}
        # Per-unit bounded LAB LOG: unit_id -> [Measurement facts...]
        # (the snapshot's lab_results block; agent-facing knowledge, so
        # it rides the save -- a resumed brain keeps its measurements).
        self._lab_log: dict[str, list[dict[str, Any]]] = {}
        # Pending survey ops: unit_id -> the stashed outcome map (the
        # library ran at START with exact books; completion materializes
        # the stashed record). Full-precision maps -- a mid-op save/load
        # replays the completion bit-identically.
        self._survey_ops: dict[str, dict[str, Any]] = {}
        # Persistent CASED boreholes: (x, y) -> record map (the deep
        # rig's wireline holes -- progressive deepening, rig wear, the
        # mined-out book; TZ 62.2). The rover's 2 m auger holes are NOT
        # here: uncased granular ground closes behind the string.
        self._boreholes: dict[tuple[int, int], dict[str, Any]] = {}
        # GEO-9 slice 4 (TZ PART XX 59.6/59.8 + 62.1/62.3, night 68): the
        # block-panel mining runtime's stores -- all THREE additive, riding
        # the save only when non-empty (the stored_book_kg idiom; a
        # pre-slice save keeps the exact historical dict, and a legacy run
        # that never mines a typed panel body saves NOTHING here).
        # _panel_states: did -> live PanelState (the per-body depletion
        # book over the slice-3 BlockPanel; full-precision facts ride the
        # save and the closure is RE-VALIDATED on load -- rot raises).
        # _panel_overburden_kg: did -> the body's site overburden book,
        # derived ONCE at the first panel op from the SITE's stratigraphic
        # column at the actual mining cell (else the deposit's registered
        # GEO-3 nominal when no survey context is attached).
        # _waste_moved_kg: did -> the spoil heap's booked waste mass -- a
        # BOOKED FACT OFF the tracked mass identity (the overburden was
        # never in the P1-T05 ore grid, so the heap never enters
        # mass_now_kg; the registered position, stated in the module docs
        # of world/mine_panel.py).
        self._panel_states: dict[str, mine_panel.PanelState] = {}
        self._panel_overburden_kg: dict[str, float] = {}
        self._waste_moved_kg: dict[str, float] = {}
        self._spawn_counter = 0
        self._wreck_counter = 0
        self._last_draw: dict[str, float] = {}  # per-kind rollback record
        # GEO-6: the typed books' drawn companions (same rollback rule)
        self._last_draw_contained: dict[str, dict[str, float]] = {}
        self._last_draw_typed: dict[str, float] = {}
        self._last_draw_struct: dict[str, float] = {}
        # GEO-12 slice 3: the provenance + water-class drawn companions
        # (the same rollback rule; drain is proportional inside the kind)
        self._last_draw_dep: dict[str, dict[str, float]] = {}
        self._last_draw_class: dict[str, dict[str, float]] = {}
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

    def _typed_deep_body_at(self, x: int, y: int):
        """GEO-10/12 (TZ 62.2): the DEEP body under a cell (truth-side read).

        The deep twin of ``_typed_deposit_at``: returns the deposit ONLY
        when its access class is 'deep' (the surface twin returns only
        when it is not). Without the typed layer there is no deep truth
        and the read is None -- deep mining is a TYPED-world feature by
        construction (the borehole machinery below refuses honestly).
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

    def _typed_any_deposit_at(self, x: int, y: int):
        """GEO-10 (60.3): the typed body under a cell, ANY access class.

        The geophysical instruments read the cell's own PHYSICAL truth:
        the magnetometer's susceptibility contrast belongs to the body
        whether it expresses at the surface or sits on a deep band (the
        deep bands are exactly what the indirect method is FOR). Truth-
        side read -- what the instrument DOES with it is the method's
        own honest information content (sensing.magnetometer_reading).
        """
        if self._typed_deposits is None:
            return None
        did = self._typed_cells.get((int(x) % self.width, int(y)))
        if did is None:
            return None
        return self._typed_index.get(did)

    def set_survey_context(self, context) -> None:
        """GEO-10 slice 2 (night 67): attach the SUBSURFACE survey context.

        THE INJECTION SEAM (the ``set_typed_deposits`` precedent, and the
        same discipline): ``world`` never imports ``universe``, so the
        stratigraphic model the survey verbs need ARRIVES here as pure
        data, attached by the sim's surface seam. The sim side (NOT this
        module -- the orchestrator welds it at get_surface, right where
        ``set_typed_deposits`` is called):

            model = self.subsurface_for(planet_id)          # SubsurfaceModel
            _, provinces, _ = self._geo_stack_for(planet, surface)
            surface.set_survey_context(
                sampling.SurveyContext.from_stack(model, provinces)
            )

        ``context`` is a ``world/sampling.SurveyContext``: the body's
        planet id (it keys the SHA ground hashes -- jam/loss/dust --
        inside the operations), the province grid (the ProvinceMap's own
        (W, H) pid array) and the per-province stratigraphic columns.
        Pure derived truth (the ``geo:<pid>:subsurface`` episode stream):
        NEVER serialized -- a save/load replays it from the seed at the
        next attach, exactly like the typed map. Until the attach, every
        survey verb refuses with 'no subsurface context' -- the world
        NEVER invents ground (pinned).
        """
        self._survey_context = context

    def _survey_column_at(self, x: int, y: int):
        """The stratigraphic column under a cell, or None (honest refusal).

        Wraps x the antimeridian way and clamps y to the grid the same
        way ``_typed_deposit_at`` does; the context's own column_at does
        the rest. None without a context -- the caller refuses.
        """
        ctx = self._survey_context
        if ctx is None:
            return None
        yc = min(max(int(y), 0), self.height - 1)
        return ctx.column_at(int(x) % self.width, yc)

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
        # GEO-10 slice 2 (night 67): the survey channel. Three additive
        # blocks, all built from AGENT-FACING facts only -- the firewall
        # here is by KEY SET (pinned in tests/test_survey_verbs.py): the
        # lab block carries the measurement facts (raw + interpretation
        # + provenance), the rack listing carries the operational
        # provenance (id/site/depth/mass/method), and the geophysics
        # block carries anomaly contrasts. NO material, NO mineralogy,
        # NO truth key ever appears.
        lab_results = tuple(self._lab_log.get(unit.id, ()))
        rack_listing = [
            {
                "sample_id": e["record"]["sample_id"],
                "collected_by": e["record"]["collected_by"],
                "x": int(e["record"]["x"]),
                "y": int(e["record"]["y"]),
                "depth_m": round(float(e["record"]["depth_m"]), 3),
                "mass_kg": round(float(e["record"]["mass_kg"]), 4),
                "tick": int(e["record"]["tick"]),
            }
            for e in self._sample_racks.get(unit.id, ())
        ]
        boreholes_visible = [
            {
                "x": int(h["x"]),
                "y": int(h["y"]),
                "rig": str(h["rig"]),
                "cased": bool(h["cased"]),
                "depth_reached_m": round(float(h["depth_reached_m"]), 3),
                "wear": round(float(h["wear"]), 4),
            }
            for (hx, hy), h in sorted(self._boreholes.items())
            if max(abs(hx - unit.x), abs(hy - unit.y)) <= radius
        ]
        survey_state = (
            {
                "rack": rack_listing,
                "rack_kg": round(self._survey_rack_kg(unit), 4),
                "rack_cap_kg": SAMPLE_RACK_CAP_KG,
                "boreholes": boreholes_visible,
            }
            if (rack_listing or boreholes_visible)
            else None
        )
        geophys = self._geophys_facts(unit)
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
            lab_results=lab_results,
            survey_state=survey_state,
            geophysics=geophys,
        )

    def _geophys_facts(self, unit: Unit) -> tuple[dict, ...]:
        """The indirect instruments' per-window anomaly facts (TZ 60.3).

        Magnetometer: the typed body under the cell (any access class --
        the deep magnetic bands are the method's whole purpose), through
        ``sensing.magnetometer_reading``'s contrast model. GPR: the
        INJECTED column's dielectric reflectors within penetration. Both
        are per-(unit, window) SHA sub-streams (the sense:mast coherence
        precedent: the same window returns the same reading, the next
        window re-integrates) and award at most 'inferred' -- an
        ANOMALY, never a composition.
        """
        window = sensing.window_of(self.tick)
        facts: list[dict] = []
        mag = sensing.magnetometer_reading(
            self._rngs.episode_seed,
            window,
            unit.id,
            self._typed_any_deposit_at(unit.x, unit.y),
        )
        if mag is not None:
            facts.append(mag)
        gpr = sensing.gpr_reading(
            self._rngs.episode_seed,
            window,
            unit.id,
            self._survey_column_at(unit.x, unit.y),
        )
        if gpr is not None:
            facts.append(gpr)
        return tuple(facts)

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
        # GEO-10 slice 2: a corpse completes no survey op -- the pending
        # stash drops (the racked samples STAY as the wreck's provenance
        # archive; they are off-ledger records, so nothing moves).
        self._survey_ops.pop(unit.id, None)
        wreck = Wreck(
            id=self._wreck_counter,
            unit_id=unit.id,
            x=unit.x,
            y=unit.y,
            mass_kg=unit.cargo_kg + unit.body_mass_kg,
            died_tick=self.tick,
            cause=cause,
        )
        # The cargo physically transfers into the wreck: clear it on the corpse
        # so mass accounting cannot double-count (spec 17.1, 23).
        unit.cargo.clear()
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
        if isinstance(action, DigSample):
            return self._start_dig_sample(unit, action, events)
        if isinstance(action, DrillCore):
            return self._start_drill_core(unit, action, events)
        if isinstance(action, AnalyzeSample):
            return self._start_analyze_sample(unit, action, events)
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

    def _fail(self, unit: Unit, reason: str, events: list[dict[str, Any]]) -> None:
        """Rejected proposal: corpus event + one-shot result feedback (spec 9.2)."""
        events.append({"event": "ACTION_FAILED", "unit_id": unit.id, "reason": reason})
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
        # GEO-10/12 (TZ 62.2, night 67): the BOREHOLE dispatch hook. A
        # cell whose TYPED truth is a DEEP body mines ONLY through a
        # cased borehole that reaches the body (or refuses with the
        # pinned reason). Gate-closed worlds (the default corpus) never
        # enter the branch: the historical body below is verbatim.
        if self._deep_mine_mode():
            _deep = self._typed_deep_body_at(x, y)
            if _deep is not None:
                return self._mine_op_start_borehole(
                    unit, x, y, _deep, events, stamp_tick
                )
            # GEO-9 slice 4 (TZ PART XX 62.1/62.3, night 68): the
            # BLOCK-PANEL dispatch -- a typed SURFACE body carrying its
            # genetic geometry mines through the bench-panel runtime; a
            # geometryless record keeps the AGGREGATE legacy books (the
            # slice-3 contract: the panel is geometry-derived, never
            # fabricated); DEEP bodies never reach here (the borehole
            # branch above owns them -- no deep panel, by construction).
            _pdep, _pstate = self._panel_state_for(x, y)
            if _pstate is not None:
                return self._mine_op_start_panel(
                    unit, x, y, _pdep, _pstate, events, stamp_tick
                )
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
        # GEO-12 slice 3: the PROVENANCE and WATER CLASS books ride the
        # same whole-cart move (the deposit table merges did-wise; the
        # class table merges class-wise -- conservative mixing, the B-1
        # rule). The cart's halves clear with the rest of the books.
        for kind, _did_tbl in (
            self._cart_parcel_dep.get(unit.id) or {}
        ).items():
            _dep_tbl = self.stored_parcel_dep_kg.setdefault(kind, {})
            for _did, _kg in _did_tbl.items():
                if _kg > 0.0:
                    _dep_tbl[_did] = _dep_tbl.get(_did, 0.0) + _kg
        for kind, _cls_tbl in (
            self._cart_water_class.get(unit.id) or {}
        ).items():
            _store_tbl = self.stored_water_class_kg.setdefault(kind, {})
            for _cls, _kg in _cls_tbl.items():
                if _kg > 0.0:
                    _store_tbl[_cls] = _store_tbl.get(_cls, 0.0) + _kg
        self._cart_parcel_dep.pop(unit.id, None)
        self._cart_water_class.pop(unit.id, None)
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
        elif isinstance(
            action, (Mine, Salvage, DigSample, DrillCore, AnalyzeSample)
        ):
            if unit.action_ticks_left <= 0:
                self._complete_action(unit, events)
                unit.current = None
        elif isinstance(action, Refuel):
            self._tick_refuel(unit, events)
        elif isinstance(action, Repair):
            self._tick_repair(unit, events)
        elif isinstance(action, Wait):
            if unit.action_ticks_left <= 0:
                unit.current = None
                unit.state_label = "idle"

    def _complete_action(self, unit: Unit, events: list) -> None:
        """Resolve a finished long action — mining or salvage (the only rng draw)."""
        action = unit.current
        if isinstance(action, Mine):
            self._mine_op_complete(unit, action.x, action.y, events)
        elif isinstance(action, DigSample):
            self._complete_dig_sample(unit, events)
        elif isinstance(action, DrillCore):
            self._complete_drill_core(unit, events)
        elif isinstance(action, AnalyzeSample):
            self._complete_analyze_sample(unit, events)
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
        # GEO-10/12 (TZ 62.2): the completion twin of the start hook --
        # the mode is re-derived from the world state (a pure function:
        # boreholes never vanish mid-op), so the analytic catch-up path
        # chains borehole ops identically to the stepwise window.
        if self._deep_mine_mode():
            _deep = self._typed_deep_body_at(x, y)
            if _deep is not None:
                return self._mine_op_complete_borehole(
                    unit, x, y, _deep, events, stamp_tick
                )
            # GEO-9 slice 4: the panel completion twin -- the mode is
            # re-derived from the world state exactly like the borehole
            # twin (a pure function: panel states never vanish mid-op;
            # a mid-op save/load replays the completion identically, the
            # draw happens exactly once, at the completion).
            _pdep, _pstate = self._panel_state_for(x, y)
            if _pstate is not None:
                return self._mine_op_complete_panel(
                    unit, x, y, _pdep, _pstate, events, stamp_tick
                )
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
        _share = 0.0
        _dep = None
        from vnp_sim.engineering.refinery import books_active

        _books_on = books_active()
        if _books_on:
            _dep = self._typed_deposit_at(x, y)
            if _dep is not None and _mean_water is not None:
                # GEO-12 slice 3 (TZ 62.9): a borate-bearing basin's
                # parcel carries the facies' OWN structural water -- the
                # member displaces its share of the salt assemblage, the
                # borate's hydrate water joins the STRUCTURAL side (the
                # same GEO-6 re-banding arithmetic, one more member).
                _salt_vol = (
                    float(_dep.volatile_free_wt)
                    + float(_dep.volatile_structural_wt)
                )
                _m = 0.0
                _bw = 0.0
                _fac = getattr(_dep, "borate_facies", None)
                if _fac is not None:
                    from vnp_sim.world import mineralogy as _mn

                    _m = float(_fac.member_share)
                    _bw = _mn.phase_water_equivalent(_fac.phase)
                _vol = float(_dep.ore_share) * (
                    (1.0 - _m) * _salt_vol + _m * _bw
                )
                _mean_water = min(1.0, _vol)
                if _vol > 0.0:
                    _struct_part = (
                        (1.0 - _m) * float(_dep.volatile_structural_wt)
                        + _m * _bw
                    )
                    _struct_frac = _struct_part / (
                        (1.0 - _m) * _salt_vol + _m * _bw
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
            # GEO-12 slice 3 (TZ 62.9): the B2O3 FLUX row -- the borate
            # member's realized oxide mass rides the SAME composition
            # book as any routable carrier's content (the refinery's
            # B2O3_FLUX_KEY row: a FLUX, not a final material -- the
            # glass smelt consumes it stoichiometrically). The delivery
            # seam the engineering side's B2O3-flux row awaited.
            _b2o3 = _od.realized_b2o3_kg(_dep, yield_kg)
            if _b2o3 > 0.0:
                from vnp_sim.engineering.refinery import B2O3_FLUX_KEY

                _cont = dict(_cont)
                _cont[B2O3_FLUX_KEY] = (
                    float(_cont.get(B2O3_FLUX_KEY, 0.0)) + _b2o3
                )
            if _cont:
                from vnp_sim.engineering import refinery as _ref

                _ref.mix_contained(
                    unit.cargo_contained_kg.setdefault(field.kind, {}), _cont
                )
            unit.cargo_typed_kg[field.kind] = (
                unit.cargo_typed_kg.get(field.kind, 0.0) + yield_kg
            )
            # GEO-12 slice 3 (TZ 62.4): the PROVENANCE book -- the parcel's
            # kilograms name the typed body they came from; the
            # beneficiation runtime verb re-derives the per-carrier rows
            # from that body's own truth (never a second composition
            # truth; the book is the cart's, the depot's after unload).
            _cart_dep = self._cart_parcel_dep.setdefault(unit.id, {})
            _kind_dep = _cart_dep.setdefault(field.kind, {})
            _kind_dep[_dep.did] = _kind_dep.get(_dep.did, 0.0) + yield_kg
        if _books_on and _share > 0.0:
            # GEO-12 slice 3 (TZ 62.10): the WATER CLASS book -- the
            # parcel's booked water stated as EXPLICIT class rows through
            # the ONE classify machine (refinery.classify_parcel_water,
            # the T-gate included: the local temperature decides ice vs
            # liquid, never a guess). The free/structural split is the
            # SAME split the binary books booked (the typed carrier
            # mineralogy set it: ice -> free, the hydrous silicates ->
            # structural) -- no second water machine, the rows are the
            # data view of it.
            from vnp_sim.engineering import refinery as _ref

            _w_kg = yield_kg * _share
            # N70-B (night 70, the GEO-12 registered remainder): the
            # PORE/ADSORBED rows -- the finer Class-C conventions the
            # parcel's carriers physically imply (the smectite interlayer
            # + the dust monolayer, mineralogy.PHASE_*_WATER_WT). They
            # ride as PURE ADDITIVE data rows ONLY on the WET ground --
            # the parcels whose deposit truth already carries FREE water
            # (volatile_free_wt > 0: the dirty-ice/icy-regolith case
            # where the seam's own T-gate is live and the dust's held-
            # water conventions are registered facts). A body whose
            # registered truth is anhydrous-free (the h2o-structural
            # resource) keeps the binary rows VERBATIM -- its carriers'
            # H2O-equivalent IS its registered structural book, and no
            # pore column is invented for it (TZ 65: no invented
            # moisture; the anchor discipline). The rows never touch the
            # binary water books (the registered volatile truth's mass
            # stands; these are the data view's richer vocabulary).
            _pore_kg = 0.0
            _ads_kg = 0.0
            if _dep is not None and float(_dep.volatile_free_wt) > 0.0:
                from vnp_sim.world import mineralogy as _mn

                _fac2 = getattr(_dep, "borate_facies", None)
                _m2 = float(_fac2.member_share) if _fac2 is not None else 0.0
                _pw, _aw = _mn.carrier_pore_adsorbed_wt(_dep.carriers)
                _basis = yield_kg * float(_dep.ore_share) * (1.0 - _m2)
                _pore_kg = _basis * _pw
                _ads_kg = _basis * _aw
            _mix = _ref.classify_parcel_water(
                _w_kg * (1.0 - _struct_frac),
                _w_kg * _struct_frac,
                self.temperature_c,
                pore_kg=_pore_kg,
                adsorbed_kg=_ads_kg,
            )
            _tbl = self._cart_water_class.setdefault(unit.id, {}).setdefault(
                field.kind, {}
            )
            for _cls, _v in _mix.items():
                if _v > 0.0:
                    _tbl[_cls] = _tbl.get(_cls, 0.0) + _v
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
            if getattr(_dep, "borate_facies", None) is not None:
                # GEO-12 slice 3: the basin's borate member is a POST-
                # MINING fact too (the mined parcel carries its B2O3).
                _ev["borate_facies"] = _dep.borate_facies.to_facts()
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

    # ---------------- GEO-10 slice 2: the survey runtime verbs ----------------
    # (TZ PART XX 60.4-60.7, night 67 -- the state.py wiring over the
    # world/sampling.py library. Every verb: validate -> run the LIBRARY
    # op against the injected truth with the 'survey' stream -> pay the
    # EXACT books the library computed -> stash the outcome -> complete
    # by materializing the record. Every refusal is an ACTION_FAILED
    # event with the physical reason -- no silent drops.)

    def _survey_rack_kg(self, unit: Unit) -> float:
        """The racked sample mass on one unit (the investigation store)."""
        return sum(
            float(e["record"]["mass_kg"])
            for e in self._sample_racks.get(unit.id, ())
            if float(e["record"]["mass_kg"]) > 0.0
        )

    def _rack_add(self, unit: Unit, record) -> None:
        """Rack one composite sample record (full-precision map store)."""
        entry = {"record": dataclasses.asdict(record)}
        self._sample_racks.setdefault(unit.id, []).append(entry)

    def _rack_find(self, unit: Unit, sample_id: str) -> dict | None:
        """The rack entry holding ``sample_id`` (None = not on this rack)."""
        for entry in self._sample_racks.get(unit.id, ()):
            if entry["record"]["sample_id"] == sample_id:
                return entry
        return None

    def _start_dig_sample(
        self, unit: Unit, action: DigSample, events: list
    ) -> bool:
        """DigSample: validate, run the scoop op, pay its exact books.

        The scoop is the manipulator's blade (the salvage gate's own
        part); the bite comes from the shallowest layer of the INJECTED
        column -- no context, no dig (never invented ground). The take
        caps at the request; the rack must hold it whole; the battery
        pays the library's exact cycle energy. The run factor draw is
        the one 'survey' stream consumption of the op.
        """
        local: list[dict[str, Any]] = []
        if unit.parts["manipulator"].failed:
            self._fail(unit, "part_failed_manipulator", local)
            events.extend(local)
            return False
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", local)
            events.extend(local)
            return False
        column = self._survey_column_at(action.x, action.y)
        if column is None:
            self._fail(unit, "no subsurface context", local)
            events.extend(local)
            return False
        if not action.target_kg > 0.0:
            self._fail(unit, "target_kg must be > 0", local)
            events.extend(local)
            return False
        rng = self._rngs.get(SURVEY_STREAM)
        outcome = survey_mod.dig_sample(
            column, action.x, action.y, survey_mod.ROVER_SCOOP, self.tick, rng
        )
        if isinstance(outcome, str):
            self._fail(unit, outcome.removeprefix("refused: "), local)
            events.extend(local)
            return False
        take = min(outcome.mass_kg, float(action.target_kg))
        free = SAMPLE_RACK_CAP_KG - self._survey_rack_kg(unit)
        if take > free + 1e-9:
            self._fail(
                unit,
                f"sample_rack_full: {free:.3f} kg free < {take:.3f} kg take",
                local,
            )
            events.extend(local)
            return False
        record = dataclasses.replace(outcome, mass_kg=float(take))
        record = dataclasses.replace(record, sample_id=f"{record.sample_id}:{unit.id}")
        if not unit.consume(record.energy_kj / _KJ_PER_KWH):
            self._fail(unit, "brownout", local)
            events.extend(local)
            return False
        unit.action_ticks_left = max(1, math.ceil(record.time_min))
        unit.state_label = "digging"
        self._survey_ops[unit.id] = {
            "kind": "dig",
            "requested_kg": float(action.target_kg),
            "record": dataclasses.asdict(record),
        }
        events.extend(local)
        return True

    def _complete_dig_sample(self, unit: Unit, events: list) -> None:
        """Materialize the stashed scoop bite: rack it, publish the event."""
        op = self._survey_ops.pop(unit.id, None)
        if op is None or op.get("kind") != "dig":
            self._fail(unit, "survey op lost (save/load inconsistency)", events)
            return
        record = survey_mod.sample_record_from_map(op["record"])
        self._rack_add(unit, record)
        unit.state_label = "idle"
        events.append(
            {
                "event": "SAMPLE_COLLECTED",
                "unit_id": unit.id,
                "sample_id": record.sample_id,
                "collected_by": record.collected_by,
                "x": record.x,
                "y": record.y,
                "depth_m": round(record.depth_m, 3),
                "mass_kg": round(record.mass_kg, 4),
                "requested_kg": round(float(op["requested_kg"]), 4),
                "energy_kj": round(record.energy_kj, 2),
                "time_min": round(record.time_min, 2),
                "rack_kg": round(self._survey_rack_kg(unit), 4),
                "rack_cap_kg": SAMPLE_RACK_CAP_KG,
            }
        )

    def _start_drill_core(
        self, unit: Unit, action: DrillCore, events: list
    ) -> bool:
        """DrillCore: the rover drill or the base's deep rig, one run.

        The ROVER rig is the craft's own drill part (2 m equipment
        limit; a fresh hole from the surface). The DEEP rig is a landed
        50 m wireline installation AT THE BASE -- the ISRU-plant
        precedent for kilowatt-class plant (a rover bus cannot feed 3
        kW): away from the landing site the rig is not there and the op
        refuses. Deep runs DEEPEN the persistent cased borehole: the
        start depth is the hole's own reach, the bit life is what the
        hole's wear book says is left, and the recovered core racks as
        a representative composite sub-sample (what fits the rack; the
        shed archives the rest -- the hole is the primary product).
        """
        local: list[dict[str, Any]] = []
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", local)
            events.extend(local)
            return False
        column = self._survey_column_at(action.x, action.y)
        if column is None:
            self._fail(unit, "no subsurface context", local)
            events.extend(local)
            return False
        rng = self._rngs.get(SURVEY_STREAM)
        if action.rig == "rover":
            if unit.parts["drill"].failed:
                self._fail(unit, "part_failed_drill", local)
                events.extend(local)
                return False
            outcome = survey_mod.drill_core(
                column,
                action.x,
                action.y,
                survey_mod.ROVER_DRILL,
                float(action.target_depth_m),
                self.tick,
                rng,
            )
        else:
            if (action.x, action.y) != self.landing_site:
                self._fail(
                    unit,
                    "deep rig is a base installation (the landing site)",
                    local,
                )
                events.extend(local)
                return False
            hole = self._boreholes.get(
                (int(action.x) % self.width, int(action.y))
            )
            start_depth = 0.0 if hole is None else float(hole["depth_reached_m"])
            life_left = 1.0 if hole is None else max(
                0.0, 1.0 - float(hole["wear"])
            )
            if life_left <= 1e-6:
                self._fail(
                    unit,
                    "rig_bit_spent: the deep rig's bit is consumed "
                    "(replacement is the engineering slice's seam)",
                    local,
                )
                events.extend(local)
                return False
            if float(action.target_depth_m) <= start_depth + 1e-9:
                self._fail(
                    unit,
                    f"target_below_current_hole: the borehole already "
                    f"reaches {start_depth:.2f} m",
                    local,
                )
                events.extend(local)
                return False
            outcome = survey_mod.drill_core(
                column,
                action.x,
                action.y,
                survey_mod.DEEP_RIG,
                float(action.target_depth_m),
                self.tick,
                rng,
                start_depth_m=start_depth,
                bit_life_left=life_left,
            )
        if isinstance(outcome, str):
            self._fail(unit, outcome.removeprefix("refused: "), local)
            events.extend(local)
            return False
        recovered_kg = sum(
            iv.recovered_mass_kg for iv in outcome.intervals
        )
        free = SAMPLE_RACK_CAP_KG - self._survey_rack_kg(unit)
        if action.rig == "rover":
            if recovered_kg > free + 1e-9:
                self._fail(
                    unit,
                    f"sample_rack_full: {free:.3f} kg free < "
                    f"{recovered_kg:.3f} kg core",
                    local,
                )
                events.extend(local)
                return False
            retained_kg = float(recovered_kg)
        else:
            # The deep rig's run racks a REPRESENTATIVE composite: what
            # fits the rack; the shed archives the rest (the HOLE -- the
            # mining access -- is the primary product; retained 0 still
            # drills, the run just yields no lab sample).
            retained_kg = min(float(recovered_kg), max(0.0, free))
        if not unit.consume(outcome.energy_kj / _KJ_PER_KWH):
            self._fail(unit, "brownout", local)
            events.extend(local)
            return False
        unit.action_ticks_left = max(1, math.ceil(outcome.time_min))
        unit.state_label = "drilling"
        self._survey_ops[unit.id] = {
            "kind": "drill",
            "rig": action.rig,
            "record": dataclasses.asdict(outcome),
            "retained_kg": retained_kg,
        }
        events.extend(local)
        return True

    def _complete_drill_core(self, unit: Unit, events: list) -> None:
        """Materialize the stashed core: rack the composite, log the hole."""
        op = self._survey_ops.pop(unit.id, None)
        if op is None or op.get("kind") != "drill":
            self._fail(unit, "survey op lost (save/load inconsistency)", events)
            return
        core = survey_mod.core_record_from_map(op["record"])
        retained_kg = float(op["retained_kg"])
        deepest = max(
            (iv.to_m for iv in core.intervals), default=0.0
        )
        if core.jammed_at_m is not None:
            deepest = max(deepest, core.jammed_at_m)
        # The composite sub-sample the lab will consume (the recovered-
        # mass-weighted material; a deep run keeps only the retained part).
        if retained_kg > 0.0:
            composite = survey_mod.core_composite_material(core)
            record = survey_mod.SampleRecord(
                sample_id=f"{core.core_id}:{unit.id}:retained",
                collected_by="core",
                x=core.x,
                y=core.y,
                depth_m=deepest,
                mass_kg=retained_kg,
                contamination_frac=0.0,
                energy_kj=core.energy_kj,
                time_min=core.time_min,
                tick=core.tick,
                material=composite,
                refused=None,
            )
            self._rack_add(unit, record)
        # The driller's log: geometry + recovery + the lithology of the
        # core ACTUALLY RECOVERED (a lost/jammed interval is drilled but
        # never seen -- its lithology stays unclaimed, the honest censor).
        intervals = [
            {
                "from_m": round(iv.from_m, 3),
                "to_m": round(iv.to_m, 3),
                "recovered_frac": round(iv.recovered_frac, 4),
                "layer_kind": iv.layer_kind if iv.recovered_frac > 0.0 else None,
            }
            for iv in core.intervals
        ]
        ev: dict[str, Any] = {
            "event": "CORE_COMPLETED",
            "unit_id": unit.id,
            "core_id": core.core_id,
            "x": core.x,
            "y": core.y,
            "rig": op["rig"],
            "requested_depth_m": round(core.requested_depth, 3),
            "intervals": intervals,
            "recovered_m": round(core.recovered_m, 3),
            "wear_consumed": round(core.wear_consumed, 4),
            "jammed_at_m": (
                None if core.jammed_at_m is None else round(core.jammed_at_m, 3)
            ),
            "retained_kg": round(retained_kg, 4),
            "rack_kg": round(self._survey_rack_kg(unit), 4),
            "rack_cap_kg": SAMPLE_RACK_CAP_KG,
        }
        events.append(ev)
        if op["rig"] == "rover":
            # The drill mechanism wears per run (the bit is the library's
            # own consumable book; the PART is the craft's mechanism).
            self._apply_wear(unit, "drill", 2e-3, events)
        else:
            key = (core.x % self.width, core.y)
            hole = self._boreholes.get(key)
            if hole is None:
                hole = {
                    "x": key[0],
                    "y": key[1],
                    "depth_reached_m": 0.0,
                    "cased": True,
                    "rig": "deep",
                    "wear": 0.0,
                    "mined_kg": 0.0,
                    "created_tick": self.tick,
                }
                self._boreholes[key] = hole
            hole["depth_reached_m"] = max(
                float(hole["depth_reached_m"]), float(deepest)
            )
            hole["wear"] = float(hole["wear"]) + float(core.wear_consumed)
            events.append(
                {
                    "event": "BOREHOLE_UPDATED",
                    "unit_id": unit.id,
                    "x": key[0],
                    "y": key[1],
                    "rig": "deep",
                    "cased": True,
                    "depth_reached_m": round(float(hole["depth_reached_m"]), 3),
                    "wear": round(float(hole["wear"]), 4),
                    "mined_kg": round(float(hole["mined_kg"]), 3),
                }
            )
        unit.state_label = "idle"

    def _start_analyze_sample(
        self, unit: Unit, action: AnalyzeSample, events: list
    ) -> bool:
        """AnalyzeSample: the lab consumes a racked sample through its method.

        The method is a closed vocabulary (the pydantic Literal already
        rejects the rest at proposal time); the sample must sit on THIS
        unit's rack; the library refuses a source below the method's
        mass requirement. The instrument's noise realization is the
        'survey' stream; the battery pays the method's exact run energy;
        completion consumes the mass and publishes the measurement.
        """
        local: list[dict[str, Any]] = []
        if action.method not in survey_mod.LAB_METHODS:
            self._fail(
                unit,
                f"unknown method {action.method!r} "
                f"(known: {', '.join(survey_mod.LAB_METHODS)})",
                local,
            )
            events.extend(local)
            return False
        entry = self._rack_find(unit, action.sample_id)
        if entry is None:
            self._fail(
                unit,
                f"sample_not_in_rack: {action.sample_id!r} is not on "
                "this unit's sample rack",
                local,
            )
            events.extend(local)
            return False
        source = survey_mod.sample_record_from_map(entry["record"])
        spec = getattr(survey_mod, action.method)
        rng = self._rngs.get(SURVEY_STREAM)
        outcome = survey_mod.analyze_sample(
            source, action.method, spec, self.tick, rng
        )
        if isinstance(outcome, str):
            self._fail(unit, outcome.removeprefix("refused: "), local)
            events.extend(local)
            return False
        if not unit.consume(spec.energy_kj / _KJ_PER_KWH):
            self._fail(unit, "brownout", local)
            events.extend(local)
            return False
        unit.action_ticks_left = max(1, math.ceil(spec.time_min))
        unit.state_label = "analyzing"
        self._survey_ops[unit.id] = {
            "kind": "lab",
            "sample_id": action.sample_id,
            "consumed_kg": float(spec.sample_mass_kg),
            "measurement": dataclasses.asdict(outcome),
        }
        events.extend(local)
        return True

    def _complete_analyze_sample(self, unit: Unit, events: list) -> None:
        """Materialize the stashed measurement: consume mass, publish."""
        op = self._survey_ops.pop(unit.id, None)
        if op is None or op.get("kind") != "lab":
            self._fail(unit, "survey op lost (save/load inconsistency)", events)
            return
        measurement = survey_mod.Measurement(**op["measurement"])
        # The instrument physically consumed its aliquot: the rack's mass
        # book drops (a spent sample refuses further runs below the
        # method's requirement -- the library's own honest gate).
        entry = self._rack_find(unit, op["sample_id"])
        if entry is not None:
            entry["record"]["mass_kg"] = max(
                0.0, float(entry["record"]["mass_kg"]) - float(op["consumed_kg"])
            )
        facts = measurement.to_facts()
        log = self._lab_log.setdefault(unit.id, [])
        log.append(facts)
        while len(log) > LAB_LOG_CAP:
            log.pop(0)
        unit.state_label = "idle"
        ev = {"event": "LAB_MEASUREMENT", "unit_id": unit.id}
        ev.update(facts)
        events.append(ev)

    # ---------------- GEO-10/12: deep mining through boreholes (TZ 62.2) -------

    def _deep_mine_mode(self) -> bool:
        """The borehole dispatch's gate: the books' own single predicate.

        Deep bodies exist only in the TYPED truth, and the batch's
        composition books ride the books_active() machinery -- so the
        dispatch runs exactly when the typed world is behaviorally
        active (VON_TYPED_MINING or VON_CAUSAL_GEO: one gate, one
        world). Gates closed (the default corpus): the mine verb is
        byte-identical -- the dispatch is one cheap constant read away.
        """
        from vnp_sim.engineering.refinery import books_active

        return bool(books_active())

    def _mine_op_start_borehole(
        self,
        unit: Unit,
        x: int,
        y: int,
        deep,
        events: list,
        stamp_tick: int | None = None,
    ) -> bool:
        """Start one deep-borehole mining op (the Mine verb's deep branch).

        The pinned TZ rule: a deep body is reachable ONLY through a
        cased borehole whose reach meets the body's top -- no borehole,
        no mining ('deep body requires borehole'); a shallow hole
        refuses with its numbers; a spent body refuses 'deep body
        depleted'. Energy/time are the EXISTING mining books scaled by
        the deep multipliers (no second balance).
        """
        local: list[dict[str, Any]] = []
        hole = self._boreholes.get((int(x) % self.width, int(y)))
        if hole is None:
            self._fail(unit, "deep_body_requires_borehole", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        if float(hole["depth_reached_m"]) < float(deep.depth_top_m) - 1e-6:
            self._fail(
                unit,
                f"borehole_too_shallow: hole {float(hole['depth_reached_m']):.1f} m "
                f"< body top {float(deep.depth_top_m):.1f} m",
                local,
            )
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        remaining = float(deep.rock_mass_kg) - float(hole["mined_kg"])
        if remaining <= _DEEP_MINE_FLOOR_KG:
            self._fail(unit, "deep body depleted", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        kind = deposits_mod._TARGET_KIND.get(str(deep.target))
        if kind is None:
            self._fail(
                unit,
                f"deep body target {deep.target!r} is not equipment-mappable",
                local,
            )
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        if not unit.consume(MINE_COST_PER_OP * DEEP_MINE_ENERGY_MULT):
            self._fail(unit, "brownout", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        hardness = deposits_mod.KIND_HARDNESS[kind]
        duration = MINE_BASE_TICKS + hardness * MINE_TICKS_PER_HARDNESS
        duration *= 1.0 + 2.0 * unit.parts["drill"].wear
        duration *= DEEP_MINE_TIME_MULT
        unit.action_ticks_left = int(duration)
        unit.state_label = "deep_mining"
        self._stamp_and_extend(events, local, stamp_tick)
        return True

    def _mine_op_complete_borehole(
        self,
        unit: Unit,
        x: int,
        y: int,
        deep,
        events: list,
        stamp_tick: int | None = None,
    ) -> float:
        """Resolve one deep-borehole mining op; returns the extracted kg.

        The batch is boxed by the DEEP body's own composition (the B-1 /
        GEO-6 books machinery -- realized content, parcel water with the
        structural share -- the same seams the surface typed path uses).
        The body's rock mass lives OFF the P1-T05 ledger (the typed
        truth is not the grid), so lifting it INTO the economy books on
        the IMPORT side of the export ledger -- the same discipline that
        keeps ISRU's consumed ore honest, and ``mass_balance_error``
        stays ~0 (pinned).
        """
        local: list[dict[str, Any]] = []
        hole = self._boreholes.get((int(x) % self.width, int(y)))
        if hole is None or float(hole["depth_reached_m"]) < float(
            deep.depth_top_m
        ) - 1e-6:
            self._fail(unit, "deep_body_requires_borehole", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return 0.0
        kind = deposits_mod._TARGET_KIND.get(str(deep.target))
        if kind is None:
            self._fail(
                unit,
                f"deep body target {deep.target!r} is not equipment-mappable",
                local,
            )
            self._stamp_and_extend(events, local, stamp_tick)
            return 0.0
        rng = self._rngs.get("mining")
        factor = 0.75 + 0.5 * float(rng.random())
        remaining = max(
            0.0, float(deep.rock_mass_kg) - float(hole["mined_kg"])
        )
        space = CARGO_CAP_KG - unit.cargo_kg
        yield_kg = min(
            remaining * factor, DEEP_MINE_OP_CAP_KG, space, remaining
        )
        if yield_kg <= 0.0:
            self._fail(unit, "no_yield", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return 0.0
        hole["mined_kg"] = float(hole["mined_kg"]) + float(yield_kg)
        unit.cargo[kind] = unit.cargo.get(kind, 0.0) + yield_kg
        unit.mined_total_kg += yield_kg
        # The deep rock ARRIVES into the tracked economy from the
        # off-ledger geological background: the import book keeps the
        # conservation identity exact (spec 17.1).
        self._imported_kg += float(yield_kg)
        # The B-1/GEO-6 books, boxed by the deep body's own truth.
        from vnp_sim.world.geochem import parcel_water_wt

        _mean_water: float | None = None
        _struct_frac = 0.0
        _share = 0.0
        # GEO-12 slice 3: the deep twin folds the borate member the same
        # way (a deep evaporite body's parcel carries the facies' own
        # structural hydrate water on the structural side).
        _salt_vol = (
            float(deep.volatile_free_wt)
            + float(deep.volatile_structural_wt)
        )
        _m = 0.0
        _bw = 0.0
        _fac = getattr(deep, "borate_facies", None)
        if _fac is not None:
            from vnp_sim.world import mineralogy as _mn

            _m = float(_fac.member_share)
            _bw = _mn.phase_water_equivalent(_fac.phase)
        _vol = float(deep.ore_share) * (
            (1.0 - _m) * _salt_vol + _m * _bw
        )
        if _vol > 0.0:
            _mean_water = min(1.0, _vol)
            _struct_part = (
                (1.0 - _m) * float(deep.volatile_structural_wt) + _m * _bw
            )
            if _struct_part > 0.0:
                _struct_frac = _struct_part / (
                    (1.0 - _m) * _salt_vol + _m * _bw
                )
        if _mean_water is not None and _mean_water > 0.0:
            # The parcel jitter keyed on the body's own id hash (the
            # B-1 machinery needs an int key; the deep did is a string --
            # a stable sha-derived int, never Python's seeded hash()).
            _dep_int = int(
                hashlib.sha256(f"deep:{deep.did}".encode()).hexdigest()[:12], 16
            )
            _share = parcel_water_wt(
                self._rngs.episode_seed, _dep_int, int(x), int(y), _mean_water
            )
            unit.cargo_book_kg[kind] = (
                unit.cargo_book_kg.get(kind, 0.0) + yield_kg
            )
            unit.cargo_water_kg[kind] = (
                unit.cargo_water_kg.get(kind, 0.0) + yield_kg * _share
            )
            if _struct_frac > 0.0:
                unit.cargo_water_struct_kg[kind] = (
                    unit.cargo_water_struct_kg.get(kind, 0.0)
                    + yield_kg * _share * _struct_frac
                )
        from vnp_sim.world import ore_deposits as _od

        _cont = _od.realized_contained(
            deep.carriers, float(deep.ore_share), float(yield_kg)
        )
        _b2o3 = _od.realized_b2o3_kg(deep, float(yield_kg))
        if _b2o3 > 0.0:
            # GEO-12 slice 3: the deep twin books the borate flux row the
            # same way (a deep evaporite body's borehole parcel).
            from vnp_sim.engineering.refinery import B2O3_FLUX_KEY

            _cont = dict(_cont)
            _cont[B2O3_FLUX_KEY] = (
                float(_cont.get(B2O3_FLUX_KEY, 0.0)) + _b2o3
            )
        if _cont:
            from vnp_sim.engineering import refinery as _ref

            _ref.mix_contained(
                unit.cargo_contained_kg.setdefault(kind, {}), _cont
            )
        unit.cargo_typed_kg[kind] = (
            unit.cargo_typed_kg.get(kind, 0.0) + yield_kg
        )
        # GEO-12 slice 3: the PROVENANCE + WATER CLASS books, the deep
        # twin of the surface op's (same contracts, the deep body's own
        # truth; the borehole parcel rides the same cart->depot chain).
        _cart_dep = self._cart_parcel_dep.setdefault(unit.id, {})
        _kind_dep = _cart_dep.setdefault(kind, {})
        _kind_dep[deep.did] = _kind_dep.get(deep.did, 0.0) + yield_kg
        if _share > 0.0:
            from vnp_sim.engineering import refinery as _ref

            _w_kg = float(yield_kg) * _share
            # N70-B: the PORE/ADSORBED additive rows, the deep twin of
            # the surface op's (the wet-ground gate: the deep body's own
            # registered free-water truth; the held-water conventions of
            # its carriers -- never a second water machine, and never a
            # touch on the binary books).
            _pore_kg = 0.0
            _ads_kg = 0.0
            if float(deep.volatile_free_wt) > 0.0:
                from vnp_sim.world import mineralogy as _mn

                _pw, _aw = _mn.carrier_pore_adsorbed_wt(deep.carriers)
                _basis = float(yield_kg) * float(deep.ore_share) * (1.0 - _m)
                _pore_kg = _basis * _pw
                _ads_kg = _basis * _aw
            _mix = _ref.classify_parcel_water(
                _w_kg * (1.0 - _struct_frac),
                _w_kg * _struct_frac,
                self.temperature_c,
                pore_kg=_pore_kg,
                adsorbed_kg=_ads_kg,
            )
            _tbl = self._cart_water_class.setdefault(unit.id, {}).setdefault(
                kind, {}
            )
            for _cls, _v in _mix.items():
                if _v > 0.0:
                    _tbl[_cls] = _tbl.get(_cls, 0.0) + _v
        unit.wear += 0.001
        self._apply_wear(unit, "drill", DEEP_MINE_DRILL_WEAR, local)
        self._apply_wear(unit, "manipulator", DEEP_MINE_MANIP_WEAR, local)
        _ev: dict[str, Any] = {
            "event": "MINING_COMPLETED",
            "unit_id": unit.id,
            "kind": kind,
            "yield_kg": round(float(yield_kg), 3),
            "x": int(x),
            "y": int(y),
            # The borehole source: the operational facts of the hole the
            # batch came up (the deep body's dtype/target/booked content
            # ride the same GEO-6 post-mining convention -- the agent
            # MINED it; what the ground still hides stays hidden).
            "source": "borehole",
            "borehole_depth_m": round(float(hole["depth_reached_m"]), 3),
            "deposit_dtype": deep.dtype,
            "deposit_target": deep.target,
            "booked_content_kg": {
                m: round(v, 3)
                for m, v in sorted(
                    (unit.cargo_contained_kg.get(kind) or {}).items()
                )
            },
        }
        if getattr(deep, "borate_facies", None) is not None:
            # GEO-12 slice 3: the deep body's borate member (post-mining).
            _ev["borate_facies"] = deep.borate_facies.to_facts()
        local.append(_ev)
        self._stamp_and_extend(events, local, stamp_tick)
        return float(yield_kg)


    # ---------------- GEO-9 slice 4: the block-panel mining runtime ---------
    # (TZ PART XX 59.6/59.8 + 62.1/62.3, night 68 -- the PanelState depletion,
    # the bench bite, the strip pricing and the spoil book over the slice-3
    # BlockPanel; every seam behind books_active() -- the _deep_mine_mode
    # predicate -- so a gate-closed world NEVER enters the branch and stays
    # byte-identical to the plain legacy world. The library side is
    # world/mine_panel.py (pure, zero draws); this is the wiring.)

    def _panel_state_for(self, x: int, y: int):
        """(deposit, PanelState) at a mining cell -- the body's live book.

        The state is BUILT ONCE per body from its own record (PanelState.open
        over ore_deposits.block_panel -- the slice-3 pure builder, no stream
        ever touched) and cached by did; returns (None, None) when the cell
        carries no typed surface body, the body is DEEP (the borehole chain
        owns it), or the record has no genetic geometry (the slice-3 refusal
        -- the body keeps the AGGREGATE legacy books, never a fabricated
        panel).
        """
        dep = self._typed_deposit_at(x, y)
        if dep is None:
            return None, None
        state = self._panel_states.get(dep.did)
        if state is None:
            try:
                state = mine_panel.PanelState.open(dep)
            except ValueError:
                return None, None  # geometryless: the aggregate path
            self._panel_states[dep.did] = state
        return dep, state

    def _panel_overburden_for(self, dep, x: int, y: int) -> float:
        """The body's overburden book (TZ 62.3), derived ONCE per body.

        The WASTE above the deposit's top integrated over the SITE's own
        stratigraphic column (the survey context's column at the ACTUAL
        mining cell -- mine_panel.overburden_kg at the layers' catalog
        densities over the body's registered footprint); a column that
        cannot price the cover (short of the body's top, or a rockless
        interval) REFUSES loudly -- never a silent undercount, never the
        nominal decoy. With NO survey context attached there is no site
        column at all, and the honest fallback is the deposit's OWN
        registered GEO-3 nominal (overburden_kg -- the record's stated
        pre-stripping mass).
        """
        cached = self._panel_overburden_kg.get(dep.did)
        if cached is not None:
            return cached
        column = self._survey_column_at(x, y)
        if column is None:
            ob = float(dep.overburden_kg)  # the registered GEO-3 nominal
        else:
            ob = mine_panel.overburden_t(
                column, float(dep.depth_top_m), float(dep.area_km2) * 1.0e6
            )
        self._panel_overburden_kg[dep.did] = float(ob)
        return float(ob)

    def _panel_strip_ratio_for(self, dep, x: int, y: int) -> float:
        """The site's strip ratio: the overburden book : the body's rock."""
        return mine_panel.strip_ratio(
            self._panel_overburden_for(dep, x, y), float(dep.rock_mass_kg)
        )

    def _mine_op_start_panel(
        self,
        unit: Unit,
        x: int,
        y: int,
        dep,
        state: mine_panel.PanelState,
        events: list,
        stamp_tick: int | None = None,
    ) -> bool:
        """Start one block-panel mining op (the Mine verb's panel branch).

        TZ 62.1/62.3: the body's own panel governs the op -- a mined-out
        panel refuses 'typed body depleted' ATOMICALLY (before any energy,
        book or event moves); the legacy grid stays the minable-MASS
        carrier (a depleted cell refuses exactly as before -- the panel
        only TIGHTENS the bite, it never re-roots the mass); the site is
        prepared ONCE (the overburden book published, the first time, as
        the SITE_PREPARED fact); and the strip RATIO prices the op: the
        energy and the duration carry the (1 + SR) multiplier -- the
        DEEP_MINE_ENERGY_MULT/DEEP_MINE_TIME_MULT precedent (Class-C
        multipliers on the EXISTING books, never a second balance).
        """
        local: list[dict[str, Any]] = []
        if state.current_block is None:
            self._fail(unit, "typed body depleted", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        dep_id = int(self.deposit_ids[x, y])
        ab = float(self.deposit_abundance[x, y])
        if dep_id < 0 or ab < MIN_USABLE_ABUNDANCE:
            self._fail(unit, "cell_depleted", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        _first_site_prep = dep.did not in self._panel_overburden_kg
        try:
            sr = self._panel_strip_ratio_for(dep, x, y)
        except ValueError as exc:
            # the site's cover cannot be priced honestly (a short or
            # rockless column): the op refuses with the physical reason --
            # never a silent undercount of the stripping work.
            self._fail(unit, f"site_overburden_unpriceable: {exc}", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        if _first_site_prep:
            # TZ 62.3/59.8: the SITE PREP -- the overburden book published
            # ONCE per body, at its derivation (the column's integrated
            # waste at the site's own stratigraphy, or the registered GEO-3
            # nominal when no survey context is attached; the source is
            # stated so the two are never confused -- the nominal decoy is
            # NOT the column's book).
            local.append(
                {
                    "event": "SITE_PREPARED",
                    "unit_id": unit.id,
                    "did": dep.did,
                    "overburden_kg": round(self._panel_overburden_kg[dep.did], 3),
                    "overburden_source": (
                        "column" if self._survey_column_at(x, y) is not None
                        else "nominal"
                    ),
                }
            )
        if not unit.consume(MINE_COST_PER_OP * (1.0 + sr)):
            self._fail(unit, "brownout", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return False
        hardness = self.deposit_fields[dep_id].hardness
        duration = MINE_BASE_TICKS + hardness * MINE_TICKS_PER_HARDNESS
        duration *= 1.0 + 2.0 * unit.parts["drill"].wear
        duration *= min(1.0, max(0.12, ab / MINE_OP_CAP_KG))
        # TZ 62.3: the strip prices the op -- the DEEP_MINE_* precedent.
        duration *= 1.0 + sr
        unit.action_ticks_left = int(duration)
        unit.state_label = "mining"
        self._stamp_and_extend(events, local, stamp_tick)
        return True

    def _mine_op_complete_panel(
        self,
        unit: Unit,
        x: int,
        y: int,
        dep,
        state: mine_panel.PanelState,
        events: list,
        stamp_tick: int | None = None,
    ) -> float:
        """Resolve one block-panel mining op; returns the extracted kg.

        TZ 62.1: the bite is bounded by the CURRENT bench block (the front
        block of the bench descent -- a block below is unreachable until
        the block above is gone); the legacy grid (the P1-T05 mass
        carrier), the op cap and the cargo space still bind above it, and
        the grid drops EXACTLY the bite the panel drew (the two mass books
        never diverge). The per-op rng factor draw is the ONE 'mining'
        registry consumption -- identical to the legacy op (the stream
        positions stay identical gate on/off; the panel invents no draw).

        TZ 62.3: the waste moved to the spoil heap = the bite x SR -- a
        BOOKED FACT OFF the tracked mass identity (the overburden was
        never in the ore grid; the heap never enters mass_now_kg). The
        books below (B-1 water, GEO-6 composition, the GEO-12 provenance
        and water classes) are the legacy surface machinery with ONE
        texture: the block's grade multiplier scales the parcel's realized
        content basis (the panel TEXTURES the grade, it never re-grades
        the body -- the mass-weighted mean multiplier is exactly 1.0).
        Registered honest remainders, stated in mine_panel.py's docs: the
        single multiplier textures every routable row (the borate flux
        row is the ONE exception, never textured); metal volatiles are
        not textured (the narrow reading: the panel textures the TARGET
        grade -- a WATER-target body's parcel water mean IS textured).
        """
        local: list[dict[str, Any]] = []
        front = state.current_block
        if front is None:
            # the completion twin of the start's atomic refusal: nothing
            # drawn, no book moved.
            self._fail(unit, "typed body depleted", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return 0.0
        ix, iz = front
        _block_mass, mult, _useful = state.panel.block_at(ix, iz)
        block_remaining = state.remaining_at(ix, iz)
        dep_id = int(self.deposit_ids[x, y])
        field = self.deposit_fields[dep_id]
        rng = self._rngs.get("mining")
        factor = 0.75 + 0.5 * float(rng.random())
        space = CARGO_CAP_KG - unit.cargo_kg
        available = float(self.deposit_abundance[x, y])
        yield_kg = min(
            available * factor, MINE_OP_CAP_KG, space, available, block_remaining
        )
        if yield_kg <= 0:
            self._fail(unit, "no_yield", local)
            self._stamp_and_extend(events, local, stamp_tick)
            return 0.0
        sr = self._panel_strip_ratio_for(dep, x, y)  # the cached site book
        # the two mass books drop the SAME bite: the panel's frozen next
        # state first (the depletion book), then the legacy grid.
        self._panel_states[dep.did] = state.draw(yield_kg)
        self.deposit_abundance[x, y] -= yield_kg
        unit.cargo[field.kind] = unit.cargo.get(field.kind, 0.0) + yield_kg
        unit.mined_total_kg += yield_kg
        waste_kg = yield_kg * sr
        self._waste_moved_kg[dep.did] = (
            self._waste_moved_kg.get(dep.did, 0.0) + waste_kg
        )
        # -- the B-1/GEO-6/GEO-12 books: the legacy machinery, block-scaled -
        from vnp_sim.world.geochem import parcel_water_wt

        _mean_water = self._crust_water_wt
        _struct_frac = 0.0
        _share = 0.0
        _salt_vol = (
            float(dep.volatile_free_wt) + float(dep.volatile_structural_wt)
        )
        _m = 0.0
        _bw = 0.0
        _fac = getattr(dep, "borate_facies", None)
        if _fac is not None:
            from vnp_sim.world import mineralogy as _mn

            _m = float(_fac.member_share)
            _bw = _mn.phase_water_equivalent(_fac.phase)
        _vol = float(dep.ore_share) * (
            (1.0 - _m) * _salt_vol + _m * _bw
        )
        if _mean_water is not None and _vol > 0.0:
            if str(dep.target) == "H2O":
                # the WATER-target texture: the panel textures the TARGET
                # grade, and this body's target IS the water -- the same
                # parcel_water_wt machinery with the block's own mean.
                _vol = _vol * mult
            _mean_water = min(1.0, _vol)
            _struct_part = (
                (1.0 - _m) * float(dep.volatile_structural_wt) + _m * _bw
            )
            if _struct_part > 0.0:
                _struct_frac = _struct_part / (
                    (1.0 - _m) * _salt_vol + _m * _bw
                )
        if _mean_water is not None and _mean_water > 0.0:
            _share = parcel_water_wt(
                self._rngs.episode_seed, dep_id, x, y, _mean_water
            )
            unit.cargo_book_kg[field.kind] = (
                unit.cargo_book_kg.get(field.kind, 0.0) + yield_kg
            )
            unit.cargo_water_kg[field.kind] = (
                unit.cargo_water_kg.get(field.kind, 0.0) + yield_kg * _share
            )
            if _struct_frac > 0.0:
                unit.cargo_water_struct_kg[field.kind] = (
                    unit.cargo_water_struct_kg.get(field.kind, 0.0)
                    + yield_kg * _share * _struct_frac
                )
        from vnp_sim.world import ore_deposits as _od

        _cont = _od.realized_contained(
            dep.carriers, float(dep.ore_share), yield_kg * mult
        )
        _b2o3 = _od.realized_b2o3_kg(dep, yield_kg)
        if _b2o3 > 0.0:
            # the borate flux row rides UNSCALED (the registered
            # remainder: the single multiplier textures every ROUTABLE
            # row; the facies row is never textured).
            from vnp_sim.engineering.refinery import B2O3_FLUX_KEY

            _cont = dict(_cont)
            _cont[B2O3_FLUX_KEY] = (
                float(_cont.get(B2O3_FLUX_KEY, 0.0)) + _b2o3
            )
        if _cont:
            from vnp_sim.engineering import refinery as _ref

            _ref.mix_contained(
                unit.cargo_contained_kg.setdefault(field.kind, {}), _cont
            )
        unit.cargo_typed_kg[field.kind] = (
            unit.cargo_typed_kg.get(field.kind, 0.0) + yield_kg
        )
        _cart_dep = self._cart_parcel_dep.setdefault(unit.id, {})
        _kind_dep = _cart_dep.setdefault(field.kind, {})
        _kind_dep[dep.did] = _kind_dep.get(dep.did, 0.0) + yield_kg
        if _share > 0.0:
            from vnp_sim.engineering import refinery as _ref

            _w_kg = yield_kg * _share
            # N70-B: the PORE/ADSORBED additive rows, the panel twin of
            # the surface op's (the wet-ground gate on the body's own
            # registered free-water truth; the rows are the carriers'
            # composition facts at the untextured ore basis -- the block
            # grade multiplier textures the TARGET, never the dust's
            # held-water convention; never a second water machine, and
            # never a touch on the binary books).
            _pore_kg = 0.0
            _ads_kg = 0.0
            if float(dep.volatile_free_wt) > 0.0:
                from vnp_sim.world import mineralogy as _mn

                _pw, _aw = _mn.carrier_pore_adsorbed_wt(dep.carriers)
                _basis = yield_kg * float(dep.ore_share) * (1.0 - _m)
                _pore_kg = _basis * _pw
                _ads_kg = _basis * _aw
            _mix = _ref.classify_parcel_water(
                _w_kg * (1.0 - _struct_frac),
                _w_kg * _struct_frac,
                self.temperature_c,
                pore_kg=_pore_kg,
                adsorbed_kg=_ads_kg,
            )
            _tbl = self._cart_water_class.setdefault(unit.id, {}).setdefault(
                field.kind, {}
            )
            for _cls, _v in _mix.items():
                if _v > 0.0:
                    _tbl[_cls] = _tbl.get(_cls, 0.0) + _v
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
            "deposit_dtype": dep.dtype,
            "deposit_target": dep.target,
            # TZ 59.8: the panel's operational facts -- the bench block the
            # bite came from, its grade multiplier, the site's strip ratio
            # and the waste the op moved to the spoil heap.
            "panel_block": [int(ix), int(iz)],
            "block_grade_mult": mult,
            "strip_ratio": round(sr, 6),
            "waste_moved_kg": round(waste_kg, 3),
        }
        if getattr(dep, "borate_facies", None) is not None:
            _ev["borate_facies"] = dep.borate_facies.to_facts()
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

    def _panel_op_context(self, x: int, y: int) -> dict[str, Any] | None:
        """The per-op panel context (a GATED PURE read of the live books).

        ``mine_panel.op_context`` over the body's live state and the site's
        strip books; honest None absences (never invented facts): the books
        gate is closed, the cell carries no typed surface body, the body
        has no panel state (a geometryless aggregate, or never mined
        through the panel), the site's overburden book does not exist yet,
        or the panel is mined out. Pure: two reads return the same dict
        and NO store moves (the observability contract).
        """
        from vnp_sim.engineering.refinery import books_active

        if not books_active():
            return None
        dep = self._typed_deposit_at(x, y)
        if dep is None:
            return None
        state = self._panel_states.get(dep.did)
        if state is None:
            return None
        ob = self._panel_overburden_kg.get(dep.did)
        if ob is None:
            return None
        return mine_panel.op_context(
            state,
            strip_ratio=mine_panel.strip_ratio(ob, float(dep.rock_mass_kg)),
            overburden_kg=ob,
        )

    def panel_books(self, did: str) -> dict[str, Any] | None:
        """GEO-9 slice 4 (TZ 59.8): the body's panel observability book.

        A pure read (never a mutation): the panel facts, the depletion
        book, the strip books and the spoil heap's mass. The overburden is
        RE-DERIVED at the body's CENTER cell (the observability view --
        the per-op book uses the ACTUAL mining cell where the site was
        prepared; the two can differ when the footprint spans provinces):
        the survey column at the center cell, else the registered GEO-3
        nominal, an honest None + refusal note when the column cannot
        price the cover; after a LOAD before the typed truth is
        re-attached, the body's own cached SITE book is the honest
        fallback. None when the body has no live panel state.
        """
        state = self._panel_states.get(str(did))
        if state is None:
            return None
        out: dict[str, Any] = {
            "did": str(did),
            "panel": state.panel.to_facts(),
            "drawn_kg": float(state.drawn_kg),
            "remaining_kg": float(state.total_remaining_kg),
            "mined_out": bool(state.mined_out),
            "waste_moved_kg": float(self._waste_moved_kg.get(str(did), 0.0)),
        }
        ob: float | None = None
        dep = self._typed_index.get(str(did))
        if dep is not None:
            cx, cy = dep.center
            column = self._survey_column_at(cx, cy)
            if column is None:
                ob = float(dep.overburden_kg)
                out["overburden_source"] = "nominal"
            else:
                try:
                    ob = mine_panel.overburden_t(
                        column,
                        float(dep.depth_top_m),
                        float(dep.area_km2) * 1.0e6,
                    )
                    out["overburden_source"] = "column"
                except ValueError as exc:
                    out["overburden_refusal"] = str(exc)
        else:
            # no typed truth attached (a post-load read before the sim's
            # re-attach): the cached SITE book is the honest fallback.
            ob = self._panel_overburden_kg.get(str(did))
            if ob is not None:
                out["overburden_source"] = "site"
        if ob is not None:
            out["overburden_kg"] = float(ob)
            out["strip_ratio"] = mine_panel.strip_ratio(
                float(ob), float(state.panel.rock_mass_kg)
            )
        else:
            out["overburden_kg"] = None
            out["strip_ratio"] = None
        return out

    def panel_ledger(
        self,
        did: str,
        knowledge_grade: str,
        technical_caps,
        economics,
    ):
        """GEO-9 slice 4 (TZ 59.6): the body's reserve ledger re-derived
        from the DEPLETED panel -- ``mine_panel.ledger_of`` over a fresh
        caller-parameterized ``reserve_ledger`` (knowledge, equipment and
        economics stay the CALLER's: the world layer never awards itself a
        reserve class; the mining runtime only states the DRAWN fact).
        None when the body has no live panel state or no typed truth.
        """
        state = self._panel_states.get(str(did))
        dep = self._typed_index.get(str(did))
        if state is None or dep is None:
            return None
        from vnp_sim.world import ore_deposits as _od

        base = _od.reserve_ledger(
            dep, knowledge_grade, technical_caps, economics
        )
        return mine_panel.ledger_of(state, base)

    # ---------------- Conservation & fingerprints (P1-T05 support) ----------------
    @property
    def mass_now_kg(self) -> float:
        """Total tracked mass: deposits + cargo + stored + wrecks + alive bodies.

        Dead units' cargo lives inside their wreck (cleared at death), so only
        LIVING units' cargo is counted — a corpse carries nothing.
        """
        deposits = float(self.deposit_abundance.sum())
        cargo = sum(u.cargo_kg for u in self.units.values() if u.alive)
        stored = sum(self.stored_kg.values())
        wrecks = sum(w.mass_kg for w in self.wrecks.values())
        alive_bodies = sum(u.body_mass_kg for u in self.units.values() if u.alive)
        return deposits + cargo + stored + wrecks + alive_bodies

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
        """
        return self.mass_now_kg - (
            self.initial_mass_kg
            + self.spawned_body_mass_kg
            - self._exported_kg
            + self._imported_kg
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
            self._last_draw_dep = {}
            self._last_draw_class = {}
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
        dep_draw: dict[str, dict[str, float]] = {}
        class_draw: dict[str, dict[str, float]] = {}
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
                    # GEO-12 slice 3: the provenance + class books drain
                    # with the SAME proportional fraction (the drawn kg
                    # names its deposits; the drawn water names its
                    # classes -- the same shares, the data view).
                    _dep_tbl = self.stored_parcel_dep_kg.get(kind)
                    if _dep_tbl:
                        _frac_d = min(1.0, part / mass_k)
                        _drawn_dep = {
                            _did: _kg * _frac_d
                            for _did, _kg in sorted(_dep_tbl.items())
                            if _kg * _frac_d > 0.0
                        }
                        if _drawn_dep:
                            dep_draw[kind] = _drawn_dep
                            for _did in _drawn_dep:
                                _left = _dep_tbl.get(_did, 0.0) - _drawn_dep[_did]
                                if _left > 1e-12:
                                    _dep_tbl[_did] = _left
                                else:
                                    _dep_tbl.pop(_did, None)
                            if not _dep_tbl:
                                self.stored_parcel_dep_kg.pop(kind, None)
                    _cls_tbl = self.stored_water_class_kg.get(kind)
                    if _cls_tbl and d_water > 0.0 and water_k > 0.0:
                        _cw = min(1.0, d_water / water_k)
                        _drawn_cls = {
                            _cls: _kg * _cw
                            for _cls, _kg in sorted(_cls_tbl.items())
                            if _kg * _cw > 0.0
                        }
                        if _drawn_cls:
                            class_draw[kind] = _drawn_cls
                            for _cls in _drawn_cls:
                                _left = _cls_tbl.get(_cls, 0.0) - _drawn_cls[_cls]
                                if _left > 1e-12:
                                    _cls_tbl[_cls] = _left
                                else:
                                    _cls_tbl.pop(_cls, None)
                            if not _cls_tbl:
                                self.stored_water_class_kg.pop(kind, None)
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
        self._last_draw_dep = dep_draw
        self._last_draw_class = class_draw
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
        # GEO-12 slice 3: the provenance + class books return with it
        # (the same kinds, the same shares; the depot is the truth owner).
        for kind, tbl in (getattr(self, "_last_draw_dep", None) or {}).items():
            if tbl:
                _dep_tbl = self.stored_parcel_dep_kg.setdefault(kind, {})
                for _did, _kg in tbl.items():
                    if _kg > 0.0:
                        _dep_tbl[_did] = _dep_tbl.get(_did, 0.0) + _kg
        for kind, tbl in (getattr(self, "_last_draw_class", None) or {}).items():
            if tbl:
                _cls_tbl = self.stored_water_class_kg.setdefault(kind, {})
                for _cls, _kg in tbl.items():
                    if _kg > 0.0:
                        _cls_tbl[_cls] = _cls_tbl.get(_cls, 0.0) + _kg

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
        deps = getattr(self, "_last_draw_dep", None) or {}
        clss = getattr(self, "_last_draw_class", None) or {}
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
            fb2 = min(1.0, part / kind_drawn)
            if tbl or t > 0.0:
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
            # GEO-12 slice 3: the provenance + class books return the
            # same proportional share of THIS kind's drawn batch.
            dtbl = deps.get(kind)
            if dtbl:
                _dep_tbl = self.stored_parcel_dep_kg.setdefault(kind, {})
                for _did in sorted(dtbl):
                    _kg = float(dtbl[_did])
                    if _kg > 0.0:
                        _dep_tbl[_did] = _dep_tbl.get(_did, 0.0) + _kg * fb2
                deps[kind] = {_did: v * (1.0 - fb2)
                              for _did, v in dtbl.items()}
            ctbl = clss.get(kind)
            if ctbl:
                _cls_tbl = self.stored_water_class_kg.setdefault(kind, {})
                for _cls in sorted(ctbl):
                    _kg = float(ctbl[_cls])
                    if _kg > 0.0:
                        _cls_tbl[_cls] = _cls_tbl.get(_cls, 0.0) + _kg * fb2
                clss[kind] = {_cls: v * (1.0 - fb2) for _cls, v in ctbl.items()}
            draw[kind] = kind_drawn - part
            left -= part
            returned += part
        return returned

    def free_depot_water_kg(self) -> float:
        """GEO-12 slice 3 (TZ 62.4): the depot's FREE parcel water (kg).

        The pile's collected moisture MINUS the mineral-bound (structural)
        share -- the process-water reserve the beneficiation circuit may
        pump (the ISRU plant reads the same books for its electrolysis).
        Pure read; no mutation.
        """
        total = 0.0
        for kind in sorted(self.stored_kg):
            water_k = float(self.stored_water_kg.get(kind, 0.0) or 0.0)
            struct_k = float(self.stored_water_struct_kg.get(kind, 0.0) or 0.0)
            total += max(0.0, water_k - struct_k)
        return total

    def draw_depot_water(self, want_kg: float) -> float:
        """GEO-12 slice 3 (TZ 62.4): draw FREE parcel moisture as process
        water (the beneficiation circuit's slurry fund).

        The moisture is MASS of the piles: the drawn kg leaves the kind's
        mass, its water book and its booked basis together (a pile that
        gave up pure water runs a LOWER remaining moisture share -- the
        honest direction, never a renormalization). Proportional over the
        kinds' free shares; the structural share never moves (mineral-
        bound water is another machine's business -- the dehydration
        premium). Returns the mass actually drawn.
        """
        take = min(max(0.0, float(want_kg)), self.free_depot_water_kg())
        if take <= 0.0:
            return 0.0
        free: dict[str, float] = {}
        for kind in sorted(self.stored_kg):
            water_k = float(self.stored_water_kg.get(kind, 0.0) or 0.0)
            struct_k = float(self.stored_water_struct_kg.get(kind, 0.0) or 0.0)
            _f = max(0.0, water_k - struct_k)
            if _f > 0.0:
                free[kind] = _f
        total = sum(free.values())
        if total <= 0.0:
            return 0.0
        for kind, _f in free.items():
            w = take * (_f / total)
            self.stored_kg[kind] = max(0.0, float(self.stored_kg[kind]) - w)
            self.stored_water_kg[kind] = max(
                0.0, float(self.stored_water_kg.get(kind, 0.0)) - w
            )
            self.stored_book_kg[kind] = max(
                0.0, float(self.stored_book_kg.get(kind, 0.0)) - w
            )
        return take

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
        self._exported_kg += cargo_kg + unit.body_mass_kg
        # GEO-10 slice 2: the craft's investigation stores LEAVE with it
        # (the racked samples are off-ledger provenance records -- they
        # physically board the ship; the cross-planet rack transfer is
        # the fleet seam's honest remainder, registered in the commit).
        # An in-flight survey op is dropped: the op was interrupted by
        # the boarding and its outcome never materialized.
        self._sample_racks.pop(unit_id, None)
        self._lab_log.pop(unit_id, None)
        self._survey_ops.pop(unit_id, None)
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
        self._imported_kg += unit.cargo_kg + unit.body_mass_kg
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
            d["stored_typed_kg"] = {
                k: float(v) for k, v in sorted(self.stored_typed_kg.items())
            }
        # N70-B (night 70): the STRUCTURAL water companion rides under its
        # OWN non-empty check -- the GEO-6 idiom used to nest it inside the
        # contained-book block, so a water-bearing body with NO routable
        # VON content (the pure hydrated blanket: serpentine/smectite
        # carriers, zero routable elements) LOST its structural book on
        # save, and the reloaded free fund then counted the mineral-bound
        # water as free (exposed by this slice's save/load battery). The
        # key appears exactly when the struct book is non-empty (a strict
        # superset of the historical appearance; a pre-slice save loads
        # verbatim; the water family's draw discipline now survives the
        # round trip). The typed-mass basis' same coupling stays
        # registered in NOTES.md (outside the water seam).
        if self.stored_water_struct_kg:
            d["stored_water_struct_kg"] = {
                k: float(v)
                for k, v in sorted(self.stored_water_struct_kg.items())
            }
        # GEO-12 slice 3: the provenance + water-class depot books ride
        # under the same idiom (only when non-empty -- a pre-GEO-12 save
        # keeps the exact legacy dict; a legacy run that never mines a
        # typed cell saves NOTHING here).
        if self.stored_parcel_dep_kg:
            d["stored_parcel_dep_kg"] = {
                k: {did: float(x) for did, x in sorted(v.items())}
                for k, v in sorted(self.stored_parcel_dep_kg.items())
            }
        if self.stored_water_class_kg:
            d["stored_water_class_kg"] = {
                k: {cls: float(x) for cls, x in sorted(v.items())}
                for k, v in sorted(self.stored_water_class_kg.items())
            }
        if self._cart_parcel_dep:
            d["cart_parcel_dep_kg"] = {
                uid: {
                    k: {did: float(x) for did, x in sorted(v.items())}
                    for k, v in sorted(kinds.items())
                }
                for uid, kinds in sorted(self._cart_parcel_dep.items())
            }
        if self._cart_water_class:
            d["cart_water_class_kg"] = {
                uid: {
                    k: {cls: float(x) for cls, x in sorted(v.items())}
                    for k, v in sorted(kinds.items())
                }
                for uid, kinds in sorted(self._cart_water_class.items())
            }
        # GEO-10 slice 2 (night 67): the survey runtime's additive stores.
        # Each rides ONLY when non-empty (the stored_book_kg idiom) -- a
        # pre-GEO-10 save keeps the exact historical dict, and a legacy
        # run that never proposes a survey verb saves NOTHING here (the
        # byte-identity of the default corpus, pinned).
        if self._sample_racks:
            d["sample_racks"] = {
                uid: [dict(e["record"]) for e in entries]
                for uid, entries in sorted(self._sample_racks.items())
            }
        if self._lab_log:
            d["lab_log"] = {
                uid: list(entries) for uid, entries in sorted(self._lab_log.items())
            }
        if self._survey_ops:
            d["survey_ops"] = {
                uid: dict(op) for uid, op in sorted(self._survey_ops.items())
            }
        if self._boreholes:
            d["boreholes"] = [
                {
                    "x": int(h["x"]),
                    "y": int(h["y"]),
                    "depth_reached_m": float(h["depth_reached_m"]),
                    "cased": bool(h["cased"]),
                    "rig": str(h["rig"]),
                    "wear": float(h["wear"]),
                    "mined_kg": float(h["mined_kg"]),
                    "created_tick": int(h["created_tick"]),
                }
                for _, h in sorted(self._boreholes.items())
            ]
        # GEO-9 slice 4 (night 68): the panel runtime's additive stores.
        # Each rides ONLY when non-empty (the stored_book_kg idiom) -- a
        # pre-slice save keeps the exact historical dict, and a legacy run
        # that never mines a typed panel body saves NOTHING here (the
        # byte-identity of the default corpus, pinned). The depletion
        # books ride with FULL precision and the closure is re-validated
        # at the load (rot raises, never a silent clamp).
        if self._panel_states:
            d["panel_states"] = {
                did: st.to_facts()
                for did, st in sorted(self._panel_states.items())
            }
        if self._panel_overburden_kg:
            d["panel_overburden_kg"] = {
                did: float(v)
                for did, v in sorted(self._panel_overburden_kg.items())
            }
        if self._waste_moved_kg:
            d["panel_waste_moved_kg"] = {
                did: float(v)
                for did, v in sorted(self._waste_moved_kg.items())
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
        # GEO-10 slice 2 (night 67, the minimal honest fix a new pin
        # exposed): the derived cell dimensions were never rebuilt on
        # load -- a resumed world crashed with AttributeError on the
        # FIRST MoveTo (_move_delay_for reads cell_km_x). Pure derived
        # values (params/width/height), identical to __init__'s own
        # expressions; every existing save loads to the same numbers.
        world.cell_km_x = (
            2.0 * math.pi * world.params.radius_km / world.width
        )
        world.cell_km_y = math.pi * world.params.radius_km / world.height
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
        # GEO-12 slice 3: the provenance + water-class books (absent on
        # every pre-slice save -- the additive idiom).
        world.stored_parcel_dep_kg = {
            str(k): {str(did): float(x)
                     for did, x in dict(v).items()}
            for k, v in (data.get("stored_parcel_dep_kg") or {}).items()
        }
        world.stored_water_class_kg = {
            str(k): {str(cls): float(x) for cls, x in dict(v).items()}
            for k, v in (data.get("stored_water_class_kg") or {}).items()
        }
        world._cart_parcel_dep = {
            str(uid): {
                str(k): {str(did): float(x) for did, x in dict(v).items()}
                for k, v in dict(kinds).items()
            }
            for uid, kinds in (data.get("cart_parcel_dep_kg") or {}).items()
        }
        world._cart_water_class = {
            str(uid): {
                str(k): {str(cls): float(x) for cls, x in dict(v).items()}
                for k, v in dict(kinds).items()
            }
            for uid, kinds in (data.get("cart_water_class_kg") or {}).items()
        }
        world._typed_deposits = None
        world._typed_index = {}
        world._typed_cells = {}
        # B-3 defensive default (the __init__ value; the measured share is
        # never serialized -- the sim's surface seam re-attaches it): without
        # this line a restored world crashed on its first mine op.
        world._crust_water_wt = None
        # GEO-10 slice 2 (night 67): the survey runtime's stores resume;
        # a pre-GEO-10 save reads the honest empty dicts. The SURVEY
        # CONTEXT resets to None (pure derived truth -- the sim's seam
        # re-attaches it; until then the survey verbs refuse 'no
        # subsurface context', never inventing ground).
        world._survey_context = None
        world._sample_racks = {
            str(uid): [{"record": dict(e)} for e in entries]
            for uid, entries in (data.get("sample_racks") or {}).items()
        }
        world._lab_log = {
            str(uid): [dict(e) for e in entries]
            for uid, entries in (data.get("lab_log") or {}).items()
        }
        world._survey_ops = {
            str(uid): dict(op)
            for uid, op in (data.get("survey_ops") or {}).items()
        }
        world._boreholes = {
            (int(h["x"]), int(h["y"])): {
                "x": int(h["x"]),
                "y": int(h["y"]),
                "depth_reached_m": float(h["depth_reached_m"]),
                "cased": bool(h["cased"]),
                "rig": str(h["rig"]),
                "wear": float(h["wear"]),
                "mined_kg": float(h["mined_kg"]),
                "created_tick": int(h["created_tick"]),
            }
            for h in data.get("boreholes") or []
        }
        # GEO-9 slice 4 (night 68): the panel runtime's stores resume; a
        # pre-slice save reads the honest empty dicts. The depletion
        # books' closure is RE-VALIDATED here (a rotted save raises -- the
        # mass/chemistry rule holds on load exactly as on construction).
        world._panel_states = {
            str(did): mine_panel.PanelState.from_facts(facts)
            for did, facts in (data.get("panel_states") or {}).items()
        }
        world._panel_overburden_kg = {
            str(did): float(v)
            for did, v in (data.get("panel_overburden_kg") or {}).items()
        }
        world._waste_moved_kg = {
            str(did): float(v)
            for did, v in (data.get("panel_waste_moved_kg") or {}).items()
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
