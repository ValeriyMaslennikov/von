"""Unit body: mutable per-unit state, owned by the world (PLAN.md P2-T01/T02; spec 4.3).

A Unit is a data holder (position, energy, cargo, wear, brain). It exposes NO
world-mutation methods: only the world package mutates units while executing
validated actions (ground-truth firewall, invariant I-1). Constants stand in for
the parts catalog until P2-T01/P3-T01 build it properly.
"""

from __future__ import annotations

from vnp_sim.units.actions import AnyAction, action_from_dict
from vnp_sim.units.parts import PART_NAMES, PartState

# --- Body constants (catalog stub until P2-T01/P3-T01) ---
BODY_MASS_KG = 300.0  # full dry mass; becomes a wreck on death (mass conserved)
BATTERY_KWH = 12.0
SOLAR_M2 = 3.0
SOLAR_ETA = 0.40  # spec 5.1: P = eta * A * flux
CARGO_CAP_KG = 120.0
SENSOR_RADIUS = 12  # Chebyshev tiles; spec 2.3: "AI must not see the whole map"

# --- DRONE-F (2026-12): a drone is a rocket too ---
# The hop math lives at the universe level (sim.drone_travel_to_planet); these
# are the craft's own parameters, derived from the reference assembly in
# vnp_sim/engineering/drone.py (components, materials, wall thickness).
# Tank: an UNLOADED drone (300 kg residual) affords the dearest intra-Sol
# Hohmann hop (p1->p2 ~46 km/s total dv => ~650 kg); a LOADED drone honestly
# cannot (~911 kg > tank) — it flies light after unloading at the base.
DRONE_FUEL_CAP_KG = 800.0
DRONE_ENGINE_NAME = "nuclear-pulse"  # propulsion.ENGINES roster (ue 40 km/s)
# ISRU propellant plant: rate and specific energy (class-C engineering
# approximation of electrolysis + liquefaction; documented in the roadmap).
DRONE_REFUEL_KG_PER_TICK = 2.0
DRONE_REFUEL_KWH_PER_KG = 0.02
# Launch/landing burns stress the structure (chassis wear per burn event).
DRONE_BURN_WEAR = 0.002

# --- Energy costs (kWh) ---
MOVE_COST_PER_TILE = 0.015
MINE_COST_PER_OP = 0.08
UNLOAD_COST = 0.02
IDLE_DRAIN_PER_TICK = 0.0003  # heaters/avionics

# --- Mining tuning ---
MINE_BASE_TICKS = 20.0
MINE_TICKS_PER_HARDNESS = 8.0
MINE_OP_CAP_KG = 30.0
MIN_USABLE_ABUNDANCE = 5.0  # below this a cell is not worth mining


class Unit:
    """Mutable unit state + current action progress. Mutated only by the world."""

    def __init__(self, unit_id: str, x: int, y: int, brain) -> None:
        self.id = unit_id
        self.x = x
        self.y = y
        self.alive = True
        self.energy_kwh = BATTERY_KWH
        self.cargo: dict[str, float] = {}
        self.wear = 0.0
        self.mined_total_kg = 0.0
        self.salvaged_total_kg = 0.0
        self.brain = brain
        # Per-part wear/failure state (P2-T01; spec 4.3). Only the world mutates.
        self.parts: dict[str, PartState] = {name: PartState(name=name) for name in PART_NAMES}

        # Action execution state (world-owned).
        self.queue: list[AnyAction] = []
        self.current: AnyAction | None = None
        self.action_ticks_left = 0
        self.path: list[tuple[int, int]] | None = None
        self.path_pos = 0
        self.move_delay_left = 0
        self.state_label = "idle"
        self.last_result: str | None = None  # one-shot action feedback (spec 9.2)

        # DRONE-F: own propellant (ISRU-refilled from the depot; burned per
        # Tsiolkovsky on interplanetary hops). The tank is fleet-level mass:
        # like a ship's tank it is NOT part of any surface's mass ledger.
        self.fuel_kg = 0.0
        self.fuel_cap_kg = DRONE_FUEL_CAP_KG
        self.engine_name = DRONE_ENGINE_NAME
        self.hops = 0  # completed interplanetary hops

        # Energy bookkeeping (firewall conservation test reads these).
        self.energy_in_kwh = 0.0
        self.energy_out_kwh = 0.0

    @property
    def cargo_kg(self) -> float:
        return sum(self.cargo.values())

    def charge(self, kwh: float) -> None:
        """Store solar energy (overflow is wasted, not stored) — spec 5.1/5.2."""
        added = min(BATTERY_KWH - self.energy_kwh, kwh)
        if added > 0:
            self.energy_kwh += added
            self.energy_in_kwh += added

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
        if part.failed:
            return
        self.parts[name] = part.model_copy(update={"wear": min(1.0, part.wear + amount)})

    # --- Save/load ---
    def to_dict(self) -> dict:
        return {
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
            "state_label": self.state_label,
            "last_result": self.last_result,
            "fuel_kg": self.fuel_kg,
            "fuel_cap_kg": self.fuel_cap_kg,
            "engine_name": self.engine_name,
            "hops": self.hops,
            "energy_in_kwh": self.energy_in_kwh,
            "energy_out_kwh": self.energy_out_kwh,
        }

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
        unit.queue = [action_from_dict(a) for a in data["queue"]]
        unit.current = action_from_dict(data["current"]) if data["current"] else None
        unit.action_ticks_left = data["action_ticks_left"]
        unit.path = [tuple(p) for p in data["path"]] if data["path"] else None
        unit.path_pos = data["path_pos"]
        unit.move_delay_left = data["move_delay_left"]
        unit.state_label = data["state_label"]
        unit.last_result = data["last_result"]
        unit.fuel_kg = float(data.get("fuel_kg", 0.0))
        unit.fuel_cap_kg = float(data.get("fuel_cap_kg", DRONE_FUEL_CAP_KG))
        unit.engine_name = str(data.get("engine_name", DRONE_ENGINE_NAME))
        unit.hops = int(data.get("hops", 0))
        unit.energy_in_kwh = data["energy_in_kwh"]
        unit.energy_out_kwh = data["energy_out_kwh"]
        return unit
