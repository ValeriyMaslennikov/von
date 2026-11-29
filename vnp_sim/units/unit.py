"""Unit body: mutable per-unit state, owned by the world (PLAN.md P2-T01/T02; spec 4.3).

A Unit is a data holder (position, energy, cargo, wear, brain). It exposes NO
world-mutation methods: only the world package mutates units while executing
validated actions (ground-truth firewall, invariant I-1). Constants stand in for
the parts catalog until P2-T01/P3-T01 build it properly.
"""

from __future__ import annotations

from vnp_sim.units.actions import AnyAction, action_from_dict

# --- Body constants (catalog stub until P2-T01/P3-T01) ---
BATTERY_KWH = 12.0
SOLAR_M2 = 3.0
SOLAR_ETA = 0.40  # spec 5.1: P = eta * A * flux
CARGO_CAP_KG = 120.0
SENSOR_RADIUS = 12  # Chebyshev tiles; spec 2.3: "AI must not see the whole map"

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
        self.brain = brain

        # Action execution state (world-owned).
        self.queue: list[AnyAction] = []
        self.current: AnyAction | None = None
        self.action_ticks_left = 0
        self.path: list[tuple[int, int]] | None = None
        self.path_pos = 0
        self.move_delay_left = 0
        self.state_label = "idle"
        self.last_result: str | None = None  # one-shot action feedback (spec 9.2)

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
            "brain": self.brain.to_dict(),
            "queue": [a.model_dump() for a in self.queue],
            "current": self.current.model_dump() if self.current else None,
            "action_ticks_left": self.action_ticks_left,
            "path": self.path,
            "path_pos": self.path_pos,
            "move_delay_left": self.move_delay_left,
            "state_label": self.state_label,
            "last_result": self.last_result,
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
        unit.queue = [action_from_dict(a) for a in data["queue"]]
        unit.current = action_from_dict(data["current"]) if data["current"] else None
        unit.action_ticks_left = data["action_ticks_left"]
        unit.path = [tuple(p) for p in data["path"]] if data["path"] else None
        unit.path_pos = data["path_pos"]
        unit.move_delay_left = data["move_delay_left"]
        unit.state_label = data["state_label"]
        unit.last_result = data["last_result"]
        unit.energy_in_kwh = data["energy_in_kwh"]
        unit.energy_out_kwh = data["energy_out_kwh"]
        return unit
