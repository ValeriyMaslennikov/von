"""Scripted G0 baseline brain (PLAN.md P2-T06 partial, VIS-T03; spec 6.3, 9.1).

A deterministic rule-based agent: explore -> travel -> mine -> return -> unload.
It receives ONLY a frozen ObservationSnapshot (sensor-bounded, spec 9.1/9.2/6.2)
and returns action PROPOSALS; the world validates and executes them
(ground-truth firewall). This is the plan's G0 scripted agent that keeps the
project unblocked regardless of LLM capability (PLAN.md section 9 fallback).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vnp_sim.units.actions import (
    Action,
    Mine,
    MoveTo,
    NoOp,
    Refuel,
    ReturnHome,
    Salvage,
    Unload,
    Wait,
)
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE

if TYPE_CHECKING:
    from vnp_sim.world.state import ObservationSnapshot

# Deterministic exploration: expanding rings of waypoints around the map center,
# visited in order. Clamped to the MVP-frozen 64x64 grid (invariant I-7); out-of-
# range proposals are harmlessly rejected by the world if size ever changes.
_EXPLORE_POINTS: list[tuple[int, int]] = list(
    dict.fromkeys(
        (
            (min(max(int(32 + r * dx), 0), 63), min(max(int(32 + r * dy), 0), 63))
            for r in (8, 16, 24, 32, 40, 48, 56)
            for dx, dy in ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
        )
    )
)
# Action-result failures after which the current target is abandoned (spec 9.2).
_ABANDON_ON = {"unreachable", "target_out_of_bounds"}


class ScriptedBrain:
    """G0 rule-based agent. Memory: discovered deposit cells + exploration index.

    Memory cells are BELIEFS, not truth (spec 6.2): an out-of-range cell is
    assumed usable until re-observed; an in-range cell observed depleted is
    forgotten. Targets proven unreachable (via last_result feedback) are
    blacklisted for routing — cliffs are static in the MVP. The world remains
    the only verifier.
    """

    def __init__(
        self,
        known_deposits: tuple[tuple[int, int], ...] = (),
        explore_index: int = 0,
        target: tuple[int, int] | None = None,
        failed_targets: tuple[tuple[int, int], ...] = (),
        refuel_dry: bool = False,
    ) -> None:
        self.known_deposits = set(known_deposits)
        self.explore_index = explore_index
        self.target = target
        self.failed_targets = set(failed_targets)
        # DRONE-F: set when the depot had no ore for the ISRU plant; cleared
        # on the next successful unload (new ore arrived at the base).
        self.refuel_dry = refuel_dry

    def decide(self, obs: ObservationSnapshot) -> tuple[Action, ...]:
        """Pure function of the observation + own memory; never touches the world."""
        if not obs.unit.alive:
            return (NoOp(),)

        # Action-result feedback (spec 9.2): abandon targets proven unreachable.
        if obs.last_result in _ABANDON_ON and self.target is not None:
            self.failed_targets.add(self.target)
            self.target = None
        # The depot was empty last time we tried: stop re-proposing refuel
        # every poll until new ore actually reaches the base.
        if obs.last_result == "no_ore":
            self.refuel_dry = True
        if obs.last_result == "tank_full":
            self.refuel_dry = True

        # Sensor merge (spec 9.1): learn visible cells, forget re-observed depleted ones.
        visible = {(x, y): ab for x, y, _kind, ab in obs.visible_deposits}
        for cell, ab in visible.items():
            if ab >= MIN_USABLE_ABUNDANCE:
                self.known_deposits.add(cell)
        self.known_deposits = {
            cell
            for cell in self.known_deposits
            if cell not in visible or visible[cell] >= MIN_USABLE_ABUNDANCE
        }
        wrecks = {(wx, wy): m for wx, wy, m in obs.visible_wrecks if m > 0}

        home = obs.landing_site
        ux, uy = obs.unit.x, obs.unit.y
        at_home = (ux, uy) == home
        parts = obs.unit.parts_integrity
        drill_ok = parts.get("drill", 1.0) > 0.05
        chassis_ok = parts.get("chassis", 1.0) > 0.05

        # 0. Immobility: a failed chassis means no more travelling (spec 4.3).
        if not chassis_ok:
            return (Wait(ticks=30),)

        # 1. Survival: low battery -> go home and wait for daylight charging.
        if obs.unit.energy_kwh < 0.25 * obs.unit.battery_kwh:
            if not at_home:
                return (ReturnHome(),)
            return (Wait(ticks=60),)

        # 2. Cargo full -> return and unload at the base.
        if obs.unit.cargo_kg >= obs.unit.cargo_cap_kg - 1e-6:
            if at_home:
                return (Unload(),)
            return (ReturnHome(),)

        # 2.5 DRONE-F: standing idle at the base with tank room -> run the ISRU
        #     plant. The world decides how much ore actually converts (it may
        #     answer no_ore — then we go mining instead of spinning wheels).
        #     A full tank is the prerequisite for any interplanetary hop.
        if at_home and not self.refuel_dry and obs.unit.fuel_kg < obs.unit.fuel_cap_kg - 1e-6:
            return (Refuel(),)

        # 3. Standing on a usable deposit cell -> mine it (needs a working drill).
        if drill_ok and visible.get((ux, uy), 0.0) >= MIN_USABLE_ABUNDANCE:
            self.target = (ux, uy)
            self.refuel_dry = False
            return (Mine(x=ux, y=uy),)

        # 3.5. Standing on a wreck with cargo space -> salvage it (spec 10.4 spirit:
        #      dead units' mass is a resource, and scrapping beats idle travel).
        if (ux, uy) in wrecks:
            return (Salvage(x=ux, y=uy),)

        # 4. Head to the nearest usable deposit cell (in-range verified usable,
        #    out-of-range remembered, never blacklisted). Ties deterministic.
        candidates = []
        if drill_ok:
            for (x, y) in sorted(self.known_deposits):
                if (x, y) in self.failed_targets:
                    continue
                if (x, y) in visible and visible[(x, y)] < MIN_USABLE_ABUNDANCE:
                    continue
                candidates.append((abs(x - ux) + abs(y - uy), x, y))
        if candidates:
            candidates.sort()
            _, tx, ty = candidates[0]
            if (tx, ty) == (ux, uy):
                return (Mine(x=ux, y=uy),)
            self.target = (tx, ty)
            return (MoveTo(x=tx, y=ty),)

        # 4.5. No usable deposits in memory -> nearest visible wreck is free mass.
        if wrecks:
            wreck_list = sorted(
                (abs(x - ux) + abs(y - uy), x, y) for (x, y) in wrecks
            )
            _, tx, ty = wreck_list[0]
            if (tx, ty) == (ux, uy):
                return (Salvage(x=ux, y=uy),)
            self.target = (tx, ty)
            return (MoveTo(x=tx, y=ty),)

        # 5. Nothing known in range -> explore the next ring waypoint.
        while self.explore_index < len(_EXPLORE_POINTS):
            wx, wy = _EXPLORE_POINTS[self.explore_index]
            self.explore_index += 1
            if (wx, wy) != (ux, uy):
                self.target = (wx, wy)
                return (MoveTo(x=wx, y=wy),)
        # Rings exhausted: hold position, wait for daylight.
        return (Wait(ticks=30),)

    def on_relocate(self) -> None:
        """Interplanetary hop: memory of the old surface is meaningless now.

        Deposit beliefs are planet-local coordinates (spec 6.2 beliefs). They
        are RESET on arrival, not carried: walking to remembered cells of
        another planet would be a beliefs bug, not inheritance. The explore
        ring index is kept (deterministic exploration restarts from the
        centre on every world, which is the G0 contract anyway).
        """
        self.known_deposits = set()
        self.target = None
        self.failed_targets = set()
        self.refuel_dry = False

    # --- Save/load ---
    def to_dict(self) -> dict[str, Any]:
        return {
            "known_deposits": sorted(self.known_deposits),
            "explore_index": self.explore_index,
            "target": self.target,
            "failed_targets": sorted(self.failed_targets),
            "refuel_dry": self.refuel_dry,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScriptedBrain:
        return cls(
            known_deposits=tuple(tuple(c) for c in data["known_deposits"]),
            explore_index=data["explore_index"],
            target=tuple(data["target"]) if data["target"] else None,
            failed_targets=tuple(tuple(c) for c in data["failed_targets"]),
            refuel_dry=bool(data.get("refuel_dry", False)),
        )
