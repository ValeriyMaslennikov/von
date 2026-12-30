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


class Survey(Action):
    """GEO-10 slice 2 (TZ-PLANETARY-GEOLOGY 60.2): the local contact
    survey of the cell the rover stands on -- field lithological facts
    (surface unit class, consolidation, the first contact's depth),
    never a composition. The brain PROPOSES the station; the world
    validates adjacency/equipment/energy and computes the outcome
    from the attached subsurface truth (firewall I-1)."""

    type: Literal["survey"] = "survey"
    x: int
    y: int


class Dig(Action):
    """GEO-10 slice 2 (TZ 60.4): one surface scoop bite of the
    shallowest layer at the rover's cell (the ROVER_SCOOP envelope:
    depth, mass, contamination, cost -- and the honest refusal on
    consolidated ground beyond the blade's cutting limit)."""

    type: Literal["dig"] = "dig"
    x: int
    y: int


class Drill(Action):
    """GEO-10 slice 2 (TZ 60.5): one coring run at the rover's cell via
    the ROVER_DRILL -- layer-by-layer advance with per-interval
    recovery/loss, jamming, bit wear and the depth CAPPED BY THE
    EQUIPMENT (a request beyond the 2 m reach is a refusal, never a
    silent clamp)."""

    type: Literal["drill"] = "drill"
    x: int
    y: int
    depth_m: float


class GprScan(Action):
    """GEO-10 slice 2 (TZ 60.3): one ground-penetrating-radar profile of
    the rover's cell -- dielectric layer boundaries within the site's
    achieved penetration plus at most ONE deep-body anomaly ECHO (an
    indirect anomaly: depth and amplitude, never a composition)."""

    type: Literal["gpr_scan"] = "gpr_scan"
    x: int
    y: int


class Analyze(Action):
    """GEO-10 slice 2 (TZ 60.6): one onboard-laboratory analysis of a
    CURATED sample (the store's own id) by one of the closed lab
    presets (XRF/XRD/TGA/MOISTURE/DENSITY). The information content
    is the METHOD's -- the measurement consumes aliquot mass and
    reports what the instrument can honestly see."""

    type: Literal["analyze"] = "analyze"
    sample_id: str
    method: str


AnyAction = (
    MoveTo
    | Mine
    | Salvage
    | ReturnHome
    | Unload
    | Refuel
    | Repair
    | Wait
    | NoOp
    | Survey
    | Dig
    | Drill
    | GprScan
    | Analyze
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
    "survey": Survey,
    "dig": Dig,
    "drill": Drill,
    "gpr_scan": GprScan,
    "analyze": Analyze,
}


def action_from_dict(data: dict) -> AnyAction:
    """Deserialize an action from its model_dump form (save/load)."""
    action_type = _ACTION_TYPES[data["type"]]
    return action_type.model_validate(data)  # type: ignore[return-value]
