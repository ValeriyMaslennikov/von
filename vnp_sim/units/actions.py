"""Unit action contracts (PLAN.md P2-T03/T04; spec 6.4, 9.2 Action API).

Brains only ever PROPOSE actions as frozen pydantic models; the world validates
them against physics/catalog/energy and computes outcomes (ground-truth
firewall, invariant I-1). Serializable via `model_dump()` for save/load.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Action(BaseModel):
    """Base: frozen proposal — the world decides what actually happens."""

    model_config = ConfigDict(frozen=True)


class MoveTo(Action):
    type: Literal["move_to"] = "move_to"
    x: int
    y: int


class Mine(Action):
    type: Literal["mine"] = "mine"
    x: int
    y: int


class Salvage(Action):
    type: Literal["salvage"] = "salvage"
    x: int
    y: int


class ReturnHome(Action):
    type: Literal["return_home"] = "return_home"


class Unload(Action):
    type: Literal["unload"] = "unload"


class Refuel(Action):
    """ISRU propellant synthesis: depot ore -> the unit's own tank.

    DRONE-F (2026-12): a drone is a rocket too. It can only propose the
    conversion — the world decides how much ore the depot actually yields,
    how fast the power-limited plant runs, and when the tank is full.
    """

    type: Literal["refuel"] = "refuel"


class Repair(Action):
    """Workshop visit: depot stock + energy -> worn part restored.

    PHYS stage 6 (§15/§16): wear is a fact of the machine, not a sentence.
    The brain can only PROPOSE the overhaul; the world decides whether the
    depot has stock, how fast the shop runs and when the part is like new.
    A failed non-critical part (e.g. the drive that grounded the craft) may
    be restored here — repair, not resurrection: failed critical parts kill
    the unit outright (spec 10.3), so there is nothing left to repair.
    """

    type: Literal["repair"] = "repair"
    part: str


class Wait(Action):
    type: Literal["wait"] = "wait"
    ticks: int


class NoOp(Action):
    type: Literal["no_op"] = "no_op"


AnyAction = (
    MoveTo | Mine | Salvage | ReturnHome | Unload | Refuel | Repair | Wait | NoOp
)


_ACTION_TYPES: dict[str, type[Action]] = {
    "move_to": MoveTo,
    "mine": Mine,
    "salvage": Salvage,
    "return_home": ReturnHome,
    "unload": Unload,
    "refuel": Refuel,
    "repair": Repair,
    "wait": Wait,
    "no_op": NoOp,
}


def action_from_dict(data: dict) -> AnyAction:
    """Deserialize an action from its model_dump form (save/load)."""
    action_type = _ACTION_TYPES[data["type"]]
    return action_type.model_validate(data)  # type: ignore[return-value]
