"""Unit body: mutable per-unit state, owned by the world (PLAN.md P2-T01/T02; spec 4.3).

A Unit is a data holder (position, energy, cargo, wear, brain). It exposes NO
world-mutation methods: only the world package mutates units while executing
validated actions (ground-truth firewall, invariant I-1). Constants stand in for
the parts catalog until P2-T01/P3-T01 build it properly.
"""

from __future__ import annotations

import math

from vnp_sim.core.si import SIGMA
from vnp_sim.engineering.components import tank_component
from vnp_sim.engineering.drone import (
    DRONE_ENGINE_NAME as DRONE_ENGINE_NAME_BUILD,
)

# B-11 (night 40): the PEP 484 `as`-re-export convention (ruff F401 never
# strips it) -- world/state.py reads the rover's tank substance from HERE,
# the units layer's own import surface (the DRONE_ENGINE_NAME pattern).
from vnp_sim.engineering.drone import (
    DRONE_TANK_KIND as DRONE_TANK_KIND,
)
from vnp_sim.engineering.drone import (
    DRONE_ZBO_MAX,
    build_research_drone,
)
from vnp_sim.engineering.materials import material
from vnp_sim.engineering.production import PROP_SYNTH_KWH_PER_KG
from vnp_sim.units.actions import AnyAction, action_from_dict
from vnp_sim.units.parts import PART_NAMES, PartState
from vnp_sim.universe.propulsion import ENGINES

# --- Body constants (catalog stub until P2-T01/P3-T01) ---
# Owner directive 2026-12-04: the rover complement of a >=100 t probe
# is an industrial 3 t miner (the engineering build in
# vnp_sim/engineering/drone.py closes at this figure).
BODY_MASS_KG = 6_000.0  # full dry mass; becomes a wreck on death (mass conserved)
BATTERY_KWH = 120.0
SOLAR_M2 = 24.0
SOLAR_ETA = 0.40  # spec 5.1: P = eta * A * flux
CARGO_CAP_KG = 12_000.0
SENSOR_RADIUS = 12  # Chebyshev tiles; spec 2.3: "AI must not see the whole map"

# --- DRONE-F (2026-12): a drone is a rocket too ---
# The hop math lives at the universe level (sim.drone_travel_to_planet); these
# are the craft's own parameters, derived from the reference assembly in
# vnp_sim/engineering/drone.py (components, materials, wall thickness).
# Tank: 24 t on a 6 t dry body -- V-12 (2026-12-29) gave the rover the
# honest Pewee drive (ntp-pewee: 111 kN, Isp 845 s -> ue 8,286.62 m/s):
# the single-stage range is ue*ln((dry+prop)/dry) = 8.287*ln(5) ~= 13.3
# km/s (tests/test_pewee_rover.py pins 13.34): light Luna-like pairs fly,
# heavy worlds honestly refuse (too_heavy_to_lift -- the generator's g
# band 4.4+ lifts nothing); the old pulse 40 km/s exhaust was a TRL-3
# study the starting fleet never owned.
DRONE_FUEL_CAP_KG = 24_000.0
# PHASE 3-D (owner directive «существующие технологии»): the rover flies
# nuclear-thermal -- the top EXISTING family (NERVA-class, TRL 6), the same
# family the seed probes fly. nuclear-pulse is a paper study (TRL 3). The
# literal lives ONCE in the craft's build (engineering/drone.py, which this
# module already imports); the flight model reads the same name.
# V-12 (cycle 2 2026-12-29): the craft's own roster row is PEWEE -- the
# small NTR that ran (111 kN / Isp 845 s) -- no longer the family's
# ship-scale quad pod (4.44 MN); the drone_hop_plan reads this name.
DRONE_ENGINE_NAME = DRONE_ENGINE_NAME_BUILD  # == engineering.drone's build row
# B-11 (TZ-CORE-1-VARIANT-B §15, night 40): the rover's TANK SUBSTANCE --
# engineering.drone's own catalog projection (the Pewee row -> LH2),
# re-exported by the import block above so the refuel plant (world/state.py)
# and the two ship fuel seams (economy grant / fleet pump-back) read ONE
# source everywhere.
# ISRU propellant plant: the mechanical rate cap is a class-C
# approximation; the SPECIFIC ENERGY is the single-sourced honest number
# (V-13 closed 2026-12-28: electrolysis 39.4 kWh/kg HHV min / ~72% stack
# + liquefaction 10-13 kWh/kg -> 60; the old 0.02 kWh/kg was a 1000x
# understatement -- a 120 kWh battery synthesized 6000 kg of propellant
# per charge, and the rover refilled its 24 t tank for the energy of two
# laptop charges). The battery honestly limits each batch now.
DRONE_REFUEL_KG_PER_TICK = 40.0
DRONE_REFUEL_KWH_PER_KG = PROP_SYNTH_KWH_PER_KG  # == 60.0, single source
# Launch/landing burns stress the structure (chassis wear per burn event).
DRONE_BURN_WEAR = 0.002

# --- PHYS stage 3: the drone drive is a real engine with a resource (§6) ---
# Wear per hop is priced by the dv it delivers (pulse-plate/chamber fatigue);
# DRONE_BURN_WEAR stays the CHASSIS structural share of the same burn event.
DRONE_ENGINE_WEAR_PER_DV_KMS = 2e-4
# A worn drive is less efficient: -10% ue once the engine part is at wear 1.0,
# linear from wear 0.5 (chamber erosion degrades Isp gradually, §6).
DRONE_UE_LOSS_MAX = 0.10

# --- PHYS stage 3: burn overheating (§13, lumped-capacity class-C model) ---
# The bus is one thermal node: burn heat soaks into the structure, radiators
# shed it afterwards. Jet power itself is NOT modelled (the exhaust carries
# it away; a first-principles number for a nuclear drive would vaporize any
# structure) -- instead the soak is priced per kilogram of propellant burned,
# calibrated so the dearest intra-Sol hop (46 km/s, ~6.5 t) overheats the
# reference bus ~65-70 K above the surface ambient: hours above the tightest
# component limit, i.e. real accelerated wear (§13 consequences).
# 2026-12-04 tonnage rework: recalibrated for the 6 t industrial rover (the
# dearest intra-Sol departure burn is ~9 t of propellant on a 4.2 MJ/K bus,
# so ~32 kJ/kg keeps the reference craft in the same ~69 K soak regime).
DRONE_BURN_SOAK_J_PER_KG = 32_000.0
DRONE_BUS_CP_J_K = BODY_MASS_KG * 700.0  # 4.2 MJ/K: Al/Ti structural mix
# (night 23: the old "210 kJ/K" comment survived the 2026-12-04 tonnage
# rework -- it belonged to the 300 kg rover; the VALUE was always right)
# Radiators of the reference assembly reject (Stefan-Boltzmann, both sides):
REF_DRONE = build_research_drone()
REF_RAD_AREA_M2 = sum(
    c.area_m2 for c in REF_DRONE.components if c.kind == "radiator"
)
DRONE_COOL_POWER_W = round(
    2.0 * 0.92 * SIGMA * REF_RAD_AREA_M2 * 300.0**4, 1
)  # SIGMA from core/si.py (single home, cleanup 2026-12-17)
# 1 tick = 1 sim minute (sim.TICK_SECONDS); dT per tick from P*dt/C.
DRONE_COOL_K_PER_TICK = DRONE_COOL_POWER_W * 60.0 / DRONE_BUS_CP_J_K
# Overheating starts at the tightest component limit of the reference build
# (the battery's 45 C) -- a test pins the equality, so designs and physics
# cannot drift apart silently (same practice as the dry-mass/tank pins).
DRONE_HOT_CLAMP_C = float(REF_DRONE.temperature_clamp_c()[1])
# While above the clamp these parts take accelerated wear per tick.
DRONE_HOT_WEAR_PER_TICK = 5e-5
DRONE_HOT_WEAR_PARTS = ("chassis", "engine", "power")
# Cruise heaters: a powered bus never soaks below the coldest component's
# limit in transit (spacecraft thermal control; keeps arrivals out of the
# deep-cold regime the surface night-wear constant was never tuned for).
DRONE_COOL_FLOOR_C = float(REF_DRONE.temperature_clamp_c()[0])

# --- PHYS stage 5 (§3.7/§13): bus thermal control (surface nights) ---
# The reference assembly carries bus heaters (§3.7): while the pack holds a
# reserve, they keep the power bus above the cold-stress threshold and the
# unit rides the night out with no cold wear. When the pack is at/below the
# floor the heaters quit, the bus soaks to ambient and the power part takes
# the cold wear again — death from cold becomes an ENERGY-economy outcome
# (no energy -> no thermal control), not an automatic timer.
HEATER_KWH_PER_TICK = 0.02  # ~12% of the daily solar income over a full night
HEATER_ENERGY_FLOOR_KWH = 5.0  # heaters quit at/below this: survival reserve

# --- PHYS stage 6 (§15/§16): the repair economy ---
# A workshop visit at the depot restores a worn part: depot stock is drawn
# (through the export ledger — the fresh material becomes part of the body;
# BODY_MASS_KG is a catalog stub until P3-T01 grows real part mass) and shop
# energy is spent. Rates are class-C engineering approximations, documented.
REPAIR_WEAR_PER_TICK = 0.01  # shop speed: wear removed per tick (~100 ticks/half-wear)
REPAIR_ORE_KG_PER_WEAR = 40.0  # depot stock per 1.0 wear (a 6 t machine's spares)
REPAIR_KWH_PER_WEAR = 50.0  # workshop energy per 1.0 wear (remelt + refit)

# --- PHYS stage 8 (§14): radiation ageing of the photovoltaic surface ---
# The dose is measured in "1-AU years" of full flux: dose += flux * dt (the
# surface sun_flux is normalized so 1 AU midday ~ 1.0 -- the same scale the
# solar charge uses). The loss SATURATES: a real panel approaches its
# end-of-life output, it never goes to zero.
# Calibration (class-C, documented): D0 = 60 "1-AU years" of full flux; the
# floor is -45% output (EOL). A rover at 1 AU loses ~28% after a century.
PANEL_EOL_LOSS = 0.45
PANEL_DOSE_SCALE_YEARS = 60.0  # "1-AU years" of full flux for the 1-1/e point


# --- PHYS stage 9 (spec §7): drop tanks — jettisonable propellant modules ---
# A rover may carry up to DROP_TANK_MAX add-on tank modules for LONG hops: each
# holds DROP_TANK_CAP_KG of propellant, burns FIRST in the flight sequence and
# is SHED (отстрел баков) the moment it runs empty. The shell mass is the honest
# hoop-stress sizing of the same vessel class as the core tank (Ti-6Al-4V,
# 2 MPa -- engineering.components.tank_component); the shells ARE part of the
# craft's bookable dry mass (spawn/export/import all book the real mass), and
# the shed shells leave the books mid-flight like jettisoned cargo (spec 17.1:
# mass is relocated to debris, never destroyed for gain).
DROP_TANK_MAX = 2
DROP_TANK_CAP_KG = 12_000.0
DROP_TANK_PRESSURE_MPA = 2.0  # the core tank's rating (same design language)
DROP_TANK_SHELL_KG = round(
    tank_component(
        "drop-tank",
        DROP_TANK_CAP_KG,
        DROP_TANK_PRESSURE_MPA,
        material("Ti-6Al-4V"),
    ).mass_kg,
    3,
)


_MATH_EXP = math.exp  # performance: bound once (called per unit per tick)


def panel_health_of_dose(dose_years_1au: float) -> float:
    """Saturating BOL->EOL output of a photovoltaic array (PHYS stage 8).

    health = 1 - EOL_LOSS * (1 - exp(-dose/D0)); dose in "1-AU years" of
    full flux. Fresh array = 1.0, EOL floor = 1 - PANEL_EOL_LOSS = 0.55.
    """
    return 1.0 - PANEL_EOL_LOSS * (
        1.0 - _MATH_EXP(
            -max(0.0, dose_years_1au) / PANEL_DOSE_SCALE_YEARS
        )
    )


# --- Energy costs (kWh) ---
MOVE_COST_PER_TILE = 0.1
MINE_COST_PER_OP = 1.6
UNLOAD_COST = 0.4
IDLE_DRAIN_PER_TICK = 0.003  # heaters/avionics

# --- Mining tuning ---
MINE_BASE_TICKS = 20.0
MINE_TICKS_PER_HARDNESS = 8.0
MINE_OP_CAP_KG = 6_000.0  # industrial drill head: one op fills the ore bay
MIN_USABLE_ABUNDANCE = 50.0  # below this a cell is not worth one drill op


class Unit:
    """Mutable unit state + current action progress. Mutated only by the world."""

    def __init__(
        self,
        unit_id: str,
        x: int,
        y: int,
        brain,
        body_mass_kg: float = BODY_MASS_KG,
        drop_tanks: int = 0,
        zbo_coolers: int = 0,
    ) -> None:
        self.id = unit_id
        # Owner directive 2026-12-04: body mass is PER-UNIT (the craft is
        # heritable hardware; a rover may be heavier or lighter than the
        # catalog reference). The surface ledger books THIS value, not the
        # global, so mass conservation holds for any generation.
        self.body_mass_kg = float(body_mass_kg)
        self.x = x
        self.y = y
        self.alive = True
        self.energy_kwh = BATTERY_KWH
        self.cargo: dict[str, float] = {}
        # B-1 (canon §21.3, 2026-12-49): the PARCEL WATER BOOKS -- the
        # cart's ore carries ITS OWN water share (the per-cell seeded
        # draw at the mining op), not the body's mean. (book kg, water
        # kg) per ore kind; mixing is mass-weighted and conservative
        # through every container move. Salvage books DRY (structural
        # scrap is metal, not crust). Empty dicts = the pre-B-1 legacy
        # (no provenance: the seams fall back to the body's registered
        # share, byte-identical).
        self.cargo_book_kg: dict[str, float] = {}
        self.cargo_water_kg: dict[str, float] = {}
        # GEO-6 (night 64): the typed COMPOSITION book rides the same
        # B-1 provenance pattern -- per ore kind, {VON material: realized
        # kg} priced at the demonstrated route share (refinery.py). The
        # water targets never land here (the parcel books own water,
        # TZ 29.1). The companion STRUCTURAL share of the booked water
        # (the hydrate fraction of the drawn parcel) prices the
        # dehydration premium at the seams. Empty = the pre-GEO-6 legacy
        # (the CRUST_FRACTION fallback, byte-identical).
        self.cargo_contained_kg: dict[str, dict[str, float]] = {}
        self.cargo_water_struct_kg: dict[str, float] = {}
        # GEO-6: the typed parcels' OWN mass basis -- the composition table
        # rides THIS, never the water book (a DRY deposit books no water
        # [TZ 29.1] and its metal content must still flow; the pin that
        # caught the wrong piggyback: the criterion chain's dry magnetite).
        self.cargo_typed_kg: dict[str, float] = {}
        self.wear = 0.0
        self.mined_total_kg = 0.0
        self.salvaged_total_kg = 0.0
        self.brain = brain
        # Per-part wear/failure state (P2-T01; spec 4.3). Only the world mutates.
        self.parts: dict[str, PartState] = {name: PartState(name=name) for name in PART_NAMES}
        # Performance guard (2026-12-12, instructions.md #35): False is correct
        # for fresh parts (wear 0, nothing unannounced). Every wear mutation
        # path (add_wear / repair_wear / from_dict / world import) sets it
        # True, so the world's per-tick failure net can skip clean units
        # without ever missing a crossing.
        self.parts_dirty = False

        # Action execution state (world-owned).
        self.queue: list[AnyAction] = []
        self.current: AnyAction | None = None
        self.action_ticks_left = 0
        self.path: list[tuple[int, int]] | None = None
        self.path_pos = 0
        self.move_delay_left = 0
        # Total ticks of the CURRENT hop (set when the hop is scheduled;
        # viewer telemetry derives move_progress from left/total — spec 9.4).
        self.move_delay_total = 0
        self.state_label = "idle"
        self.last_result: str | None = None  # one-shot action feedback (spec 9.2)

        # DRONE-F: own propellant (ISRU-refilled from the depot; burned per
        # Tsiolkovsky on interplanetary hops). The tank is fleet-level mass:
        # like a ship's tank it is NOT part of any surface's mass ledger.
        self.fuel_kg = 0.0
        self.fuel_cap_kg = DRONE_FUEL_CAP_KG
        self.engine_name = DRONE_ENGINE_NAME
        self.hops = 0  # completed interplanetary hops
        # PHYS stage 9 (spec §7): attached drop-tank modules (0..DROP_TANK_MAX).
        # Each adds DROP_TANK_CAP_KG to the tank capacity; the shells ride in
        # body_mass_kg (the caller books them there at spawn).
        self.drop_tanks = max(0, min(DROP_TANK_MAX, int(drop_tanks)))
        if self.drop_tanks:
            self.fuel_cap_kg += self.drop_tanks * DROP_TANK_CAP_KG

        # N46 (Direction D-1, canon §17.3/§17.5): the DESIGNED ZBO cooler
        # blocks this craft carries -- heritable hardware the way drop
        # tanks are, booked INSIDE the pinned 6000 kg frame budget (the
        # design's hull closes around the block, so body_mass_kg is the
        # same 6000 either way -- the mass-margin allocation practice).
        # 0 = the pre-slice craft: no cooler, the tank vents passively
        # (canon §15.3). The runtime readers are getattr-guarded (3-R);
        # the clamp is the drop_tanks idiom.
        self.zbo_coolers = max(0, min(DRONE_ZBO_MAX, int(zbo_coolers)))

        # PHYS stage 3: bus temperature of the lumped thermal node (deg C).
        # Burn soaks raise it; radiators pull it back (world.advance per tick,
        # sim resolves the transit cooldown exactly at arrival).
        self.temp_c = 20.0

        # PHYS stage 6: in-progress workshop job (world-owned bookkeeping).
        self.repair_part: str | None = None
        self.repair_wear_before = 0.0
        self.repair_ore_kg = 0.0
        self.repair_kwh = 0.0

        # PHYS stage 8 (§14): photovoltaic ageing of the solar array.
        # panel_dose is "1-AU years" of accumulated flux; health saturates
        # toward the EOL output (never below) -- an old rover charges slower,
        # which shrinks its work budget (honest ageing, like the bus wear).
        self.panel_dose = 0.0
        self.panel_health = 1.0

        # Energy bookkeeping (firewall conservation test reads these).
        self.energy_in_kwh = 0.0
        self.energy_out_kwh = 0.0

        # N44 (V-20 leftover, canon §15.3): the cryo boil-off counter -- the
        # vented-propellant book of the craft's own LH2 tank (the
        # `leaked_kg`/`boiled_kg` ship-side prototype: the mass books close
        # visibly). 3-R lazy: pre-slice pickles/serialized saves resume
        # WITHOUT the attribute and every reader is getattr-guarded (the
        # honest zero -- "no invented age", never a retroactive debit).
        self.boiled_kg = 0.0
        # B-1 (canon §21.2): the additive O2-VENT book -- every kg of
        # electrolysis-byproduct oxygen that left this craft's books
        # without a consumer (the rover has NO oxidizer tank: the whole
        # separated O2 stream vents as gas after S4). Published in
        # FUEL_SYNTHESIZED ONLY when > 0 (the additive-key rule).
        self.o2_vented_kg = 0.0

        # GEO-10 slice 2 (night 67, TZ-PLANETARY-GEOLOGY 60.4/60.5): the
        # craft's curated SAMPLE STORE -- {id: the JSON-safe to_facts() of
        # the library's SampleRecord/CoreRecord} -- the physical rack of
        # material the scoop/drill actually took, with its provenance.
        # WORLD-OWNED bookkeeping: the brain never sees it through the
        # snapshot seam (the agent-facing view of any curated material is
        # a Measurement through the ANALYZE action, never this store).
        # Empty = the pre-slice craft (old saves resume empty).
        self.samples: dict[str, dict] = {}
        # GEO-10 slice 2: the in-flight survey-op book (the computed
        # record + the per-tick draw of the running op; serialized so a
        # mid-op save/load replays the run factor exactly). None = idle.
        self.geo_job: dict | None = None

    @property
    def cargo_kg(self) -> float:
        return sum(self.cargo.values())

    @property
    def samples_mass_kg(self) -> float:
        """GEO-10: the curated sample rack's mass (the ledger's term).

        The REMAINING mass of each entry: the take's own mass (a scoop's
        ``mass_kg``; a core's summed recovered intervals) minus the
        aliquots laboratory analyses have consumed
        (``consumed_mass_kg``, additive). The entry's own record fields
        stay the provenance of the take and are never mutated.
        (Shape mirror of world/sampling.facts_remaining_mass -- the ONE
        source; units keeps its own copy because the layers must not
        import the world truth home.)
        """
        total = 0.0
        for s in getattr(self, "samples", {}).values():
            if "core_id" in s:
                base = sum(
                    float(iv.get("recovered_mass_kg", 0.0))
                    for iv in s.get("intervals") or ()
                )
            else:
                base = float(s.get("mass_kg", 0.0))
            total += max(0.0, base - float(s.get("consumed_mass_kg", 0.0)))
        return total

    # NOTE (cleanup 2026-12-17): a `Unit.charge()` method used to live here;
    # it was dead code -- the solar top-up is inlined in world/state.py:~810
    # (the hot loop), no caller remained. Git history keeps it.
    def consume(self, kwh: float) -> bool:
        """Draw energy; False = brownout (action cannot run) — spec 5.2."""
        if self.energy_kwh < kwh:
            return False
        self.energy_kwh -= kwh
        self.energy_out_kwh += kwh
        return True

    # --- Parts (P2-T01): data-holder helpers; the world decides semantics ---
    def part_integrity(self, name: str) -> float:
        """1.0 = pristine, 0.0 = failed (integrity = 1 - wear)."""
        return max(0.0, 1.0 - self.parts[name].wear)

    def add_wear(self, name: str, amount: float) -> None:
        """Accumulate part damage; clamped at 1.0 (failed). World checks crossing."""
        part = self.parts[name]
        self.parts_dirty = True
        if part.failed:
            return
        self.parts[name] = part.model_copy(update={"wear": min(1.0, part.wear + amount)})

    def repair_wear(self, name: str, amount: float) -> None:
        """Remove part damage (workshop, PHYS stage 6); may restore a failed part.

        Only the world calls this, from the Repair action. A failed
        NON-critical part (e.g. the worn-out drive that grounded the craft)
        is restorable — that is the repair economy's point. Failed critical
        parts never reach this code: they kill the unit outright (spec 10.3).
        """
        part = self.parts[name]
        self.parts_dirty = True
        wear = max(0.0, min(1.0, part.wear - amount))
        failed = part.failed and wear >= 1.0
        self.parts[name] = part.model_copy(update={"wear": wear, "failed": failed})

    # --- PHYS stage 3: the worn drive flies worse (§6 потери эффективности) ---
    @property
    def effective_ue_ms(self) -> float:
        """Exhaust velocity after chamber erosion: nominal, then -10% at wear 1."""
        eng = ENGINES.get(self.engine_name)
        base = eng.exhaust_velocity_ms if eng is not None else 0.0
        if base <= 0.0:
            return 0.0
        wear = self.parts["engine"].wear
        x = (wear - 0.5) / 0.5
        return base * (1.0 - DRONE_UE_LOSS_MAX * min(1.0, max(0.0, x)))

    @property
    def engine_worn_out(self) -> bool:
        """A failed engine part grounds the craft (hops refused)."""
        return self.parts["engine"].failed or self.parts["engine"].wear >= 1.0

    # --- Save/load ---
    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "x": self.x,
            "y": self.y,
            "alive": self.alive,
            "energy_kwh": self.energy_kwh,
            "cargo": dict(sorted(self.cargo.items())),
            "wear": self.wear,
            "mined_total_kg": self.mined_total_kg,
            "salvaged_total_kg": self.salvaged_total_kg,
            "parts": {name: part.model_dump() for name, part in self.parts.items()},
            "brain": self.brain.to_dict(),
            "queue": [a.model_dump() for a in self.queue],
            "current": self.current.model_dump() if self.current else None,
            "action_ticks_left": self.action_ticks_left,
            "path": self.path,
            "path_pos": self.path_pos,
            "move_delay_left": self.move_delay_left,
            "move_delay_total": self.move_delay_total,
            "state_label": self.state_label,
            "last_result": self.last_result,
            "fuel_kg": self.fuel_kg,
            "fuel_cap_kg": self.fuel_cap_kg,
            "drop_tanks": self.drop_tanks,
            "engine_name": self.engine_name,
            "hops": self.hops,
            "body_mass_kg": round(self.body_mass_kg, 3),
            "temp_c": round(self.temp_c, 3),
            "repair_part": self.repair_part,
            "repair_wear_before": self.repair_wear_before,
            "repair_ore_kg": self.repair_ore_kg,
            "repair_kwh": self.repair_kwh,
            "energy_in_kwh": self.energy_in_kwh,
            "energy_out_kwh": self.energy_out_kwh,
            # N44 (canon §15.3): the boil-off counter rides the save.
            "boiled_kg": self.boiled_kg,
        }
        # N46 (canon §17.4/3-R): the cooler count rides the save ONLY when
        # the craft carries one -- every pre-slice save and every
        # cooler-less rover keeps the exact legacy dict (byte-identical
        # save path, the reactor_blocks/as_dict idiom).
        if self.zbo_coolers:
            d["zbo_coolers"] = int(self.zbo_coolers)
        # B-1 (canon §21.2): the O2-VENT book rides the save only when
        # the craft ever vented (the same 3-R additive idiom).
        if self.o2_vented_kg:
            d["o2_vented_kg"] = float(self.o2_vented_kg)
        # B-1 (canon §21.3): the parcel water books ride the save only
        # when the cart carries provenance (the 3-R additive idiom; a
        # pre-slice save keeps the exact legacy dict).
        if self.cargo_book_kg:
            d["cargo_book_kg"] = {
                k: float(v) for k, v in sorted(self.cargo_book_kg.items())
            }
            d["cargo_water_kg"] = {
                k: float(v) for k, v in sorted(self.cargo_water_kg.items())
            }
        # GEO-6: the typed composition books ride only when the cart
        # carries typed provenance (the same 3-R additive idiom).
        if self.cargo_contained_kg:
            d["cargo_contained_kg"] = {
                k: {m: float(x) for m, x in sorted(v.items())}
                for k, v in sorted(self.cargo_contained_kg.items())
            }
            d["cargo_water_struct_kg"] = {
                k: float(v)
                for k, v in sorted(self.cargo_water_struct_kg.items())
            }
            d["cargo_typed_kg"] = {
                k: float(v) for k, v in sorted(self.cargo_typed_kg.items())
            }
        # GEO-10 slice 2: the curated sample store and the in-flight
        # survey-op book ride only when they exist (the 3-R additive
        # idiom; a pre-slice save keeps the exact legacy dict).
        if self.samples:
            d["samples"] = dict(sorted(self.samples.items()))
        if self.geo_job is not None:
            d["geo_job"] = dict(self.geo_job)
        return d

    @classmethod
    def from_dict(cls, data: dict, brain_cls) -> Unit:
        unit = cls(data["id"], data["x"], data["y"], brain_cls.from_dict(data["brain"]))
        unit.alive = data["alive"]
        unit.energy_kwh = data["energy_kwh"]
        unit.cargo = dict(data["cargo"])
        unit.wear = data["wear"]
        unit.mined_total_kg = data["mined_total_kg"]
        unit.salvaged_total_kg = data.get("salvaged_total_kg", 0.0)
        unit.parts = {name: PartState.model_validate(p) for name, p in data["parts"].items()}
        # A restored unit may carry arbitrary wear -- run the failure net.
        unit.parts_dirty = True
        # A save from before PHYS stage 3 has no engine part: fill it pristine.
        for missing in (n for n in PART_NAMES if n not in unit.parts):
            unit.parts[missing] = PartState(name=missing)
        unit.queue = [action_from_dict(a) for a in data["queue"]]
        unit.current = action_from_dict(data["current"]) if data["current"] else None
        unit.action_ticks_left = data["action_ticks_left"]
        unit.path = [tuple(p) for p in data["path"]] if data["path"] else None
        unit.path_pos = data["path_pos"]
        unit.move_delay_left = data["move_delay_left"]
        # Old pickles predate the field: 0 -> progress falls back to 1.0
        # (snap placement, no interpolation) until the next hop starts.
        unit.move_delay_total = int(data.get("move_delay_total", 0))
        unit.state_label = data["state_label"]
        unit.last_result = data["last_result"]
        unit.fuel_kg = float(data.get("fuel_kg", 0.0))
        unit.fuel_cap_kg = float(data.get("fuel_cap_kg", DRONE_FUEL_CAP_KG))
        # N44: the attached drop-tank MODULES were never serialized -- the
        # restored fuel_cap_kg silently encoded them while drop_tanks read
        # 0, so a reloaded craft under-priced its hop capacity and (with the
        # N44 boil geometry) its liquid-carrying shell area. The honest
        # repair: serialize and restore the module count; a pre-slice save
        # (no key) keeps the historical 0 -- the fuel_cap it already carries
        # is what it flew with.
        unit.drop_tanks = max(0, int(data.get("drop_tanks", 0)))
        unit.engine_name = str(data.get("engine_name", DRONE_ENGINE_NAME))
        unit.hops = int(data.get("hops", 0))
        unit.body_mass_kg = float(data.get("body_mass_kg", BODY_MASS_KG))
        unit.temp_c = float(data.get("temp_c", 20.0))
        unit.repair_part = data.get("repair_part")
        unit.repair_wear_before = float(data.get("repair_wear_before", 0.0))
        unit.repair_ore_kg = float(data.get("repair_ore_kg", 0.0))
        unit.repair_kwh = float(data.get("repair_kwh", 0.0))
        unit.energy_in_kwh = data["energy_in_kwh"]
        unit.energy_out_kwh = data["energy_out_kwh"]
        # N44 (canon §15.3): the boil-off counter resumes without an
        # invented age (a pre-slice save reads the honest 0.0).
        unit.boiled_kg = float(data.get("boiled_kg", 0.0))
        # N46 (canon §17.4): the cooler blocks resume the same way -- a
        # pre-slice save (no key) reads the honest 0: the craft it saved
        # carried none, and no hardware is invented backwards.
        unit.zbo_coolers = max(0, min(DRONE_ZBO_MAX, int(data.get("zbo_coolers", 0) or 0)))
        # B-1 (canon §21.2): the vent book resumes the same way -- a
        # pre-slice save (no key) reads the honest 0.0: the craft it
        # saved never vented oxygen.
        unit.o2_vented_kg = float(data.get("o2_vented_kg", 0.0) or 0.0)
        # B-1 (canon §21.3): the parcel books resume (a pre-slice save
        # reads empty dicts -- the honest no-provenance resume).
        unit.cargo_book_kg = {
            str(k): float(v) for k, v in (data.get("cargo_book_kg") or {}).items()
        }
        unit.cargo_water_kg = {
            str(k): float(v) for k, v in (data.get("cargo_water_kg") or {}).items()
        }
        # GEO-6: the typed composition books resume (a pre-GEO-6 save
        # reads empty dicts -- the honest untyped resume).
        unit.cargo_contained_kg = {
            str(k): {str(m): float(x) for m, x in (v or {}).items()}
            for k, v in (data.get("cargo_contained_kg") or {}).items()
        }
        unit.cargo_water_struct_kg = {
            str(k): float(v)
            for k, v in (data.get("cargo_water_struct_kg") or {}).items()
        }
        unit.cargo_typed_kg = {
            str(k): float(v) for k, v in (data.get("cargo_typed_kg") or {}).items()
        }
        # GEO-10 slice 2: the curated sample store resumes (a pre-slice
        # save reads the honest empty rack -- no invented material); the
        # in-flight survey-op book resumes with it (a mid-op save replays
        # the op's exact run factor; None = idle).
        unit.samples = {
            str(k): dict(v) for k, v in (data.get("samples") or {}).items()
        }
        _job = data.get("geo_job")
        unit.geo_job = dict(_job) if _job else None
        return unit
