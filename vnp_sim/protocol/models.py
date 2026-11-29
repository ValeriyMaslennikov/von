"""Protocol models: pydantic -> JSON Schema for the gateway/client (PLAN.md 4.9).

Single source of truth for the wire format between the simulator and the Godot
viewer. Every message carries `protocol_version` (PLAN.md section 9: protocol
drift containment). Observations and viewer snapshots are FROZEN: consumers can
never mutate world truth through them (ground-truth firewall, invariant I-1).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

PROTOCOL_VERSION = 1


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class UnitView(_Frozen):
    """One unit as seen by the viewer/experiment console (spec 9.4)."""

    id: str
    x: int
    y: int
    alive: bool
    energy_kwh: float
    battery_kwh: float
    cargo_kg: float
    cargo_cap_kg: float
    wear: float
    state: str
    mined_total_kg: float
    salvaged_total_kg: float = 0.0
    energy_in_kwh: float
    energy_out_kwh: float
    parts_integrity: dict[str, float] = {}


class ObservationSnapshot(_Frozen):
    """What ONE unit's sensors see (spec 9.1) — never full world truth."""

    tick: int
    sun_flux: float
    temperature_c: float
    landing_site: tuple[int, int]
    unit: UnitView
    visible_deposits: tuple[tuple[int, int, str, float], ...]
    visible_wrecks: tuple[tuple[int, int, float], ...] = ()  # (x, y, mass_kg)
    last_result: str | None = None  # action-result feedback (spec 9.2)


class ViewerSnapshot(_Frozen):
    """Full world state for the viewer / Experiment API (spec 9.4)."""

    tick: int
    sun_flux: float
    sun_angle_rad: float
    temperature_c: float
    landing_site: tuple[int, int]
    units: tuple[UnitView, ...]
    stored_kg: dict[str, float]
    deposit_totals: tuple[tuple[int, float], ...]
    wrecks: tuple[tuple[int, int, float], ...] = ()  # (x, y, mass_kg)


class Command(_Frozen):
    """Client -> simulator command. The client commands; it never simulates (I-8)."""

    type: Literal["pause", "resume", "step", "restart", "spawn", "set_speed"]
    seed: int | None = None
    ticks_per_second: float | None = None
