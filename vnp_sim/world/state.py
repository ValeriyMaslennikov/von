"""WorldState v1: the single truth object (PLAN.md P1-T04, 4.10; spec 1.1, 2, 9).

Truth lives exactly here (invariant I-1): terrain, deposits, environment, unit
positions/energy/cargo. Units receive only frozen snapshots; brains return
proposals that THIS module validates and executes — agent-stated outcomes are
never trusted (spec 23). Only the world/ package may mutate any of this state.

Implements: P1-T01 (planet), P1-T02 (resources), P1-T04 (state + snapshots +
save/load with exact RNG stream positions), P1-T06 (environment cycles), and
the VIS-T03/P2 slice of unit actions (move/mine/return/unload/wait, brownout,
starvation death).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import networkx as nx
import numpy as np

from vnp_sim.core.rng import RngRegistry
from vnp_sim.protocol.models import ObservationSnapshot, UnitView, ViewerSnapshot
from vnp_sim.units import pathfinding
from vnp_sim.units.actions import (
    AnyAction,
    Mine,
    MoveTo,
    NoOp,
    ReturnHome,
    Unload,
    Wait,
)
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.units.unit import (
    BATTERY_KWH,
    CARGO_CAP_KG,
    IDLE_DRAIN_PER_TICK,
    MIN_USABLE_ABUNDANCE,
    MINE_BASE_TICKS,
    MINE_COST_PER_OP,
    MINE_OP_CAP_KG,
    MINE_TICKS_PER_HARDNESS,
    MOVE_COST_PER_TILE,
    SENSOR_RADIUS,
    SOLAR_ETA,
    SOLAR_M2,
    UNLOAD_COST,
    Unit,
)
from vnp_sim.world import deposits as deposits_mod
from vnp_sim.world import environment
from vnp_sim.world import terrain as terrain_mod

_WORLD_VERSION = 1


class WorldState:
    """Mutable world truth + action executor. Mutated only inside sim/world/."""

    scenario_id = "p1-planet-v1"

    def __init__(self, rngs: RngRegistry, size: int = 64) -> None:
        self._rngs = rngs
        self.size = int(size)
        self.tick = 0

        # Planet (P1-T01/T02).
        self.heights = terrain_mod.generate_heightmap(rngs, self.size)
        self.terrain = terrain_mod.classify_terrain(self.heights)
        self.landing_site = terrain_mod.pick_landing_site(self.terrain, self.heights)
        self.deposit_fields, self.deposit_ids, self.deposit_abundance = (
            deposits_mod.generate_deposits(rngs, self.terrain)
        )
        self._graph: nx.Graph = pathfinding.build_graph(self.terrain)

        # Environment (P1-T06).
        self.sun_flux, self.sun_angle_rad = environment.sun_state(0, 1440)
        self.temperature_c = environment.temperature_c(self.sun_flux)

        # Units and the base store (P2 slice).
        self.units: dict[str, Unit] = {}
        self.stored_kg: dict[str, float] = {k: 0.0 for k in deposits_mod.RESOURCE_KINDS}
        self._spawn_counter = 0
        self._initial_mass_kg = float(self.deposit_abundance.sum())

    # ---------------- Environment ----------------
    def _advance_environment(self, tick: int) -> None:
        self.tick = tick
        self.sun_flux, self.sun_angle_rad = environment.sun_state(tick, 1440)
        self.temperature_c = environment.temperature_c(self.sun_flux)

    # ---------------- Units ----------------
    def spawn_unit(self, unit_id: str | None = None) -> Unit:
        """Spawn a G0 scripted unit at the landing site (death is I-2 final)."""
        self._spawn_counter += 1
        uid = unit_id or f"u-{self._spawn_counter:03d}"
        if uid in self.units:
            raise ValueError(f"duplicate unit id: {uid}")
        unit = Unit(uid, self.landing_site[0], self.landing_site[1], ScriptedBrain())
        self.units[uid] = unit
        return unit

    def _unit_view(self, unit: Unit) -> UnitView:
        return UnitView(
            id=unit.id,
            x=unit.x,
            y=unit.y,
            alive=unit.alive,
            energy_kwh=round(unit.energy_kwh, 6),
            battery_kwh=BATTERY_KWH,
            cargo_kg=round(unit.cargo_kg, 6),
            cargo_cap_kg=CARGO_CAP_KG,
            wear=round(unit.wear, 6),
            state=unit.state_label,
            mined_total_kg=round(unit.mined_total_kg, 6),
            energy_in_kwh=round(unit.energy_in_kwh, 6),
            energy_out_kwh=round(unit.energy_out_kwh, 6),
        )

    def snapshot_for(self, unit: Unit) -> ObservationSnapshot:
        """Frozen sensor-bounded observation for one unit (spec 9.1)."""
        radius = SENSOR_RADIUS
        visible: list[tuple[int, int, str, float]] = []
        for x in range(max(0, unit.x - radius), min(self.size, unit.x + radius + 1)):
            for y in range(max(0, unit.y - radius), min(self.size, unit.y + radius + 1)):
                dep_id = int(self.deposit_ids[x, y])
                if dep_id < 0:
                    continue  # no deposit here at all
                # Depleted cells are REPORTED with their true low abundance:
                # the agent must be able to observe depletion and update its
                # beliefs (spec 6.2); hiding them would trap its memory forever.
                ab = float(self.deposit_abundance[x, y])
                kind = self.deposit_fields[dep_id].kind
                visible.append((x, y, kind, ab))  # raw value: brain and world must agree
        visible.sort(key=lambda v: (v[0], v[1]))
        last_result = unit.last_result
        unit.last_result = None  # one-shot feedback: delivered exactly once
        return ObservationSnapshot(
            tick=self.tick,
            sun_flux=self.sun_flux,
            temperature_c=self.temperature_c,
            landing_site=self.landing_site,
            unit=self._unit_view(unit),
            visible_deposits=tuple(visible[:256]),
            last_result=last_result,
        )

    def full_snapshot(self) -> ViewerSnapshot:
        """Frozen experiment-console view (spec 9.4) — never given to agents."""
        totals = []
        for field in self.deposit_fields:
            mask = self.deposit_ids == field.id
            totals.append((field.id, round(float(self.deposit_abundance[mask].sum()), 3)))
        return ViewerSnapshot(
            tick=self.tick,
            sun_flux=self.sun_flux,
            sun_angle_rad=self.sun_angle_rad,
            temperature_c=round(self.temperature_c, 2),
            landing_site=self.landing_site,
            units=tuple(self._unit_view(u) for u in self.units.values()),
            stored_kg=dict(sorted(self.stored_kg.items())),
            deposit_totals=tuple(sorted(totals)),
        )

    # ---------------- Tick advance (the only world mutation driver) ----------------
    def advance(self, tick: int) -> list[dict[str, Any]]:
        """Advance truth by one tick; returns event payload dicts.

        Event payloads carry an uppercase ``event`` kind (spec 8.2) that the
        engine publishes to the corpus.
        """
        self._advance_environment(tick)
        events: list[dict[str, Any]] = []
        # Charging + idle drain for every unit (spec 5.1/5.2).
        charge_kwh = self.sun_flux * SOLAR_M2 * SOLAR_ETA / 60.0
        for unit in self.units.values():
            if not unit.alive:
                continue
            unit.charge(charge_kwh)
            before = unit.energy_kwh
            unit.energy_kwh = max(0.0, unit.energy_kwh - IDLE_DRAIN_PER_TICK)
            unit.energy_out_kwh += before - unit.energy_kwh
            if unit.energy_kwh <= 0.0:
                self._die(unit, "energy_starvation", events)
        # Action execution.
        for unit in self.units.values():
            if not unit.alive:
                continue
            self._progress_unit(unit, events)
        return events

    def _die(self, unit: Unit, cause: str, events: list[dict[str, Any]]) -> None:
        """Irreversible death (invariant I-2): no respawn path exists."""
        unit.alive = False
        unit.state_label = "dead"
        unit.queue.clear()
        unit.current = None
        unit.path = None
        events.append({"event": "UNIT_DIED", "unit_id": unit.id, "cause": cause})

    def _fail(self, unit: Unit, reason: str, events: list[dict[str, Any]]) -> None:
        """Rejected proposal: corpus event + one-shot result feedback (spec 9.2)."""
        events.append({"event": "ACTION_FAILED", "unit_id": unit.id, "reason": reason})
        unit.last_result = reason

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
        if isinstance(action, Unload):
            return self._start_unload(unit, events)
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

    def _start_move(
        self, unit: Unit, tx: int, ty: int, label: str, events: list
    ) -> bool:
        if not (0 <= tx < self.size and 0 <= ty < self.size):
            self._fail(unit, "target_out_of_bounds", events)
            return False
        path = pathfinding.find_path(self._graph, (unit.x, unit.y), (tx, ty))
        if path is None or len(path) < 2:
            self._fail(unit, "unreachable", events)
            return False
        unit.path = [tuple(p) for p in path]
        unit.path_pos = 1
        unit.move_delay_left = terrain_mod.MOVE_DELAY_TICKS[int(self.terrain[path[1]])]
        unit.state_label = label
        unit.action_ticks_left = len(path) - 1
        return True

    def _start_mine(self, unit: Unit, action: Mine, events: list) -> bool:
        if (action.x, action.y) != (unit.x, unit.y):
            self._fail(unit, "not_on_target", events)
            return False
        dep_id = int(self.deposit_ids[action.x, action.y])
        ab = float(self.deposit_abundance[action.x, action.y])
        if dep_id < 0 or ab < MIN_USABLE_ABUNDANCE:
            self._fail(unit, "cell_depleted", events)
            return False
        if not unit.consume(MINE_COST_PER_OP):
            self._fail(unit, "brownout", events)
            return False
        hardness = self.deposit_fields[dep_id].hardness
        unit.action_ticks_left = int(MINE_BASE_TICKS + hardness * MINE_TICKS_PER_HARDNESS)
        unit.state_label = "mining"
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
            self.stored_kg[kind] += kg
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
                unit.path_pos += 1
                if unit.path_pos >= len(unit.path):
                    unit.current = None
                    unit.path = None
                    events.append(
                        {"event": "ARRIVED", "unit_id": unit.id, "x": unit.x, "y": unit.y}
                    )
                    return
                unit.move_delay_left += terrain_mod.MOVE_DELAY_TICKS[int(self.terrain[nxt])]
        elif isinstance(action, Mine):
            if unit.action_ticks_left <= 0:
                self._complete_action(unit, events)
                unit.current = None

    def _complete_action(self, unit: Unit, events: list) -> None:
        """Resolve a finished long action (currently: mining) — the only rng draw."""
        action = unit.current
        if isinstance(action, Mine):
            x, y = action.x, action.y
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
                self._fail(unit, "no_yield", events)
                return
            self.deposit_abundance[x, y] -= yield_kg
            unit.cargo[field.kind] = unit.cargo.get(field.kind, 0.0) + yield_kg
            unit.mined_total_kg += yield_kg
            unit.wear += 0.001
            events.append(
                {
                    "event": "MINING_COMPLETED",
                    "unit_id": unit.id,
                    "kind": field.kind,
                    "yield_kg": round(yield_kg, 3),
                    "x": x,
                    "y": y,
                }
            )
            if float(self.deposit_abundance[x, y]) < MIN_USABLE_ABUNDANCE:
                events.append(
                    {"event": "DEPOSIT_CELL_DEPLETED", "unit_id": unit.id, "x": x, "y": y}
                )

    # ---------------- Conservation & fingerprints (P1-T05 support) ----------------
    @property
    def mass_now_kg(self) -> float:
        deposits = float(self.deposit_abundance.sum())
        cargo = sum(u.cargo_kg for u in self.units.values())
        stored = sum(self.stored_kg.values())
        return deposits + cargo + stored

    @property
    def initial_mass_kg(self) -> float:
        return self._initial_mass_kg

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
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    # ---------------- Save/load (P1-T04) ----------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "world_version": _WORLD_VERSION,
            "scenario_id": self.scenario_id,
            "size": self.size,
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
            "rng_state": self._rngs.to_state(),
            "initial_mass_kg": self._initial_mass_kg,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorldState:
        if data["world_version"] != _WORLD_VERSION:
            raise ValueError(f"unsupported world version: {data['world_version']}")
        world = cls.__new__(cls)
        world._rngs = RngRegistry.from_state(data["rng_state"])
        world.size = int(data["size"])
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
        world.stored_kg = dict(data["stored_kg"])
        world.sun_flux = float(data["sun_flux"])
        world.sun_angle_rad = float(data["sun_angle_rad"])
        world.temperature_c = float(data["temperature_c"])
        world._initial_mass_kg = float(data["initial_mass_kg"])
        world._graph = pathfinding.build_graph(world.terrain)
        world.units = {u["id"]: Unit.from_dict(u, ScriptedBrain) for u in data["units"]}
        world._spawn_counter = len(world.units)
        return world
