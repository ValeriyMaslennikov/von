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
    # ASTRO: where this surface lives
    star_name: str = ""
    planet_name: str = ""
    planet_id: str = ""


class Command(_Frozen):
    """Client -> simulator command. The client commands; it never simulates (I-8)."""

    type: Literal[
        "pause",
        "resume",
        "step",
        "restart",
        "spawn",
        "set_speed",
        # ASTRO (decision 16): star-scale lifecycle control
        "travel_to",
        "deploy",
        "recall",
    ]
    seed: int | None = None
    ticks_per_second: float | None = None
    star_id: str | None = None


class StarView(_Frozen):
    """A real star for the map (static; positions in light-years)."""

    id: str
    name: str
    spectral: str
    color: str
    mass_solar: float
    luminosity_solar: float
    distance_ly: float
    position: tuple[float, float, float]


class PlanetView(_Frozen):
    """A seeded planet with client-renderable ephemeris (ASTRO A-T01)."""

    id: str
    star_id: str
    name: str
    a_au: float
    period_years: float
    phase0_rad: float
    orbit_r: float  # display radius (AU -> map units; not to scale)
    radius_km: float
    temp_c: float
    resource_rich: float


class UniverseInfo(_Frozen):
    """Sent once per universe: real stars + seeded planets + the ship."""

    type: Literal["universe_info"] = "universe_info"
    protocol_version: int = PROTOCOL_VERSION
    home_star_id: str
    stars: tuple[StarView, ...]
    planets: tuple[PlanetView, ...]


class ShipView(_Frozen):
    """Live ship state for space-mode snapshots (ASTRO A-T02)."""

    id: str
    state: str  # ORBITING | TRANSIT | LANDED
    star_id: str
    planet_id: str
    hold_kg: float
    rover_available: bool
    position: tuple[float, float, float]
    transit_dist_ly: float | None = None
    transit_years: float | None = None
    transit_v_max_kms: float | None = None
    arrival_tick: int | None = None


class SpaceSnapshot(_Frozen):
    """Space-mode snapshot: ship + time; planets' phases are client-computed."""

    type: Literal["space_snapshot"] = "space_snapshot"
    protocol_version: int = PROTOCOL_VERSION
    tick: int
    years: float
    paused: bool
    tps: float
    ship: ShipView
