"""Protocol models: pydantic -> JSON Schema for the gateway/client (PLAN.md 4.9).

Single source of truth for the wire format between the simulator and the Godot
viewer. Every message carries `protocol_version` (PLAN.md section 9: protocol
drift containment). Observations and viewer snapshots are FROZEN: consumers can
never mutate world truth through them (ground-truth firewall, invariant I-1).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

# B-5 (TZ-CORE-1-VARIANT-B §9 п.7, cycle 6 2026-12-37): PROTOCOL_VERSION 4
# -- the additive substances rotation. The wire stays backward-compatible
# by the established N26 convention (every new key carries a default so
# older payloads -- and the regression fixtures -- construct): ShipView
# gains the per-stage stack facts the kernel already publishes on the
# wire (`stage_families` since Э3, `fuel_kinds` the B-5 substances), and
# the AI-side observation carries the stage substances (stage_books
# entries: propellant_kind / the chemical pair's own second-slot book;
# isru: bus_kind / crust_water_wt / refine_verdict). A breaking rename or
# a semantic change of an EXISTING key is what actually bumps a consumer
# -- none here. The client's expected version moves in the SAME commit
# (LESSONS §7: mirrors never drift); an older gateway still parses -- the
# client prints the visible drift warning and keeps reading.
# GEO-4 (night 62, the sensing rotation): the rover snapshot's
# visible_deposits carries INSTRUMENT MEASUREMENTS (footprint-blurred,
# noisy, censored below the limit of detection, kinds classified with a
# spectral error) instead of the verbatim truth scan; the landing site
# derives from the orbital survey map. Rotation history: 4 = substances.
PROTOCOL_VERSION = 5


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Command(_Frozen):
    """Client -> simulator command. The client commands; it never simulates (I-8)."""

    type: Literal[
        "pause",
        "resume",
        "step",
        "restart",
        "spawn",  # extra surface drone (surface view)
        "set_speed",
        "set_time_scale",  # sim-minute stride per gateway step (owner: slider)
        # ASTRO v3: programmatic fleet control (bots/tests; NOT user UI)
        "travel_to",
        "travel_to_planet",
        "deploy",
        "recall",
        "build",
        "spawn_bot",
        "view_planet",  # open a planet's surface map (null planet = back to space)
        "view_region",  # open a small true-scale 3D section of the viewed planet
        "view_lineage",  # viewer summary/genealogy menu: the full family tree
        # DRONE-F: interplanetary drone hops (manual/researcher control)
        "drone_travel",
        # §58.9: the AI chat bridge (the owner's chat with an external LLM
        # from the Godot summary). Still view-only I-8: the text becomes a
        # validated §58.3.2 envelope executed through dispatch_bot_action.
        "ai_mode",  # {ship_id, on} -- toggle the chat mode for an agent
        "ai_prompt",  # {ship_id} -- build the fresh paste-ready package
        "ai_chat",  # {ship_id, text} -- the owner's pasted reply
        # N25 (TZ-AI-API): named API keys + per-probe bindings -- the
        # gateway itself calls the bound provider (the auto-pilot loop).
        # The key VALUE rides the command ONCE and lives in session memory
        # only; only the NAME is ever published back (I-9).
        "api_key_set",  # {name, key, base_url?, model?, prompt_variant?}
        "api_key_remove",  # {name} -- unbinds its ships honestly
        "api_key_bind",  # {ship_id, name} -- auto-pilot for that probe
        "api_key_unbind",  # {ship_id} -- release the probe back to manual
    ]
    seed: int | None = None
    ticks_per_second: float | None = None
    multiplier: float | None = None  # for set_time_scale
    # spawn (PHYS stage 9, spec §7): drop-tank modules on the new drone
    # (0..DROP_TANK_MAX, clamped by the sim; shells enter the dry mass)
    drop_tanks: int | None = None
    star_id: str | None = None
    planet_id: str | None = None
    ship_id: str | None = None  # programmatic control target
    unit_id: str | None = None  # DRONE-F: drone control target
    # view_region: sim-grid cell (col=lon index, row=lat index) clicked on the map
    cx: int | None = None
    cy: int | None = None
    # view_region: streaming LOD request (2026-12-05) — a NEIGHBOUR patch, not
    # the section the camera opens: quarter resolution, no horizon ring. The
    # client prefetches these around the camera for the 3x3/5x5 stream.
    lod: bool = False
    # §58.9 ai_chat: the RAW pasted external-LLM reply (markdown fences and
    # prose tolerated -- extract_envelope pulls the JSON envelope out).
    text: str | None = None
    # §58.9 ai_mode: toggle the chat mode for one agent.
    on: bool | None = None
    # N25 api_key_set: the NAMED key record. `key` is the secret value --
    # it must NEVER be echoed back in any snapshot/chat/event (I-9);
    # base_url/model/prompt_variant default to the z.ai registry profile.
    name: str | None = None
    key: str | None = None
    base_url: str | None = None
    model: str | None = None
    prompt_variant: str | None = None  # "full" (default) | "compact"
    # N26-C (TZ-SIM-MENU): restart may carry explicit UNIVERSE parameters.
    # galaxy_seed: None = not specified (the session keeps its current
    # universe mode); 0 = the honest OFF default (the real neighborhood,
    # overriding any env); >0 = the seeded galaxy mode with that seed.
    # galaxy_stars: how many systems to generate, the same honest 4..200
    # bounds as galaxy.py (clamped server-side, never a pydantic 422:
    # an out-of-range value is CLAMPED like galaxy_settings, not rejected).
    galaxy_seed: int | None = None
    galaxy_stars: int | None = None


class SimSpawnRequest(_Frozen):
    """N26-C (TZ-SIM-MENU): the POST /api/sims body -- spawn a PARALLEL sim.

    The gateway the client is connected to is the CONTROL PLANE: it spawns
    a child gateway process on a free port (>= 8766) and keeps its registry.
    The client is still a remote control (I-8): it never simulates, it asks.
    The galaxy fields follow the Command.restart semantics (0 = the honest
    OFF default, >0 = ON); None = not specified: the child inherits the
    parent's OWN environment mode (VON_GALAXY_*, the CLI installation
    default the primary itself resolved at startup) -- pinned in
    tests/test_sim_control.py. The Godot form never sends None (it always
    resolves the checkbox to an explicit 0 or seed).
    """

    seed: int | None = None
    galaxy_seed: int | None = None
    galaxy_stars: int | None = None
    bots: int | None = None
    tps: float | None = None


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
    """A seeded planet with client-renderable ephemeris (ASTRO A-T01).

    N26 (TZ-UNIVERSE-REALISM) additive planetology keys: every one has a
    default so older payloads (and the regression fixtures) stay valid --
    the established additive convention (PROTOCOL_VERSION unchanged; see
    the gateway's universe_info builder, the live source of this shape).
    ``tint`` is the body's own telescopic color ('#rrggbb', "" = unknown)
    -- the client paints the system-view ball from it instead of a
    temperature bucket; ``atmosphere`` is the retained-atmosphere class,
    ``tectonics``/``geology`` the crust classes, the composition/pressure
    the measured-or-derived atmosphere facts.
    """

    id: str
    star_id: str
    name: str
    a_au: float
    period_years: float
    phase0_rad: float
    radius_km: float
    temp_c: float
    resource_rich: float
    body_class: str = "rocky"  # "rocky" | "gas" | "ice-giant"
    landable: bool = True
    atmosphere: str = ""  # "" | "thin" | "thick"
    atmosphere_composition: str = ""
    surface_pressure_bar: float | None = None
    tectonics: str = ""  # "plate-active" | "episodic" | "ancient" | "none"
    geology: str = "ancient"  # crater-statistics age class
    landscape: str = "rocky"
    tint: str = ""  # '#rrggbb' of the body's disk ("" = unknown/legacy)
    real: bool = False  # a measured Solar-System body


class UniverseInfo(_Frozen):
    """Sent once per universe: real stars + seeded planets."""

    type: Literal["universe_info"] = "universe_info"
    protocol_version: int = PROTOCOL_VERSION
    home_star_id: str
    stars: tuple[StarView, ...]
    planets: tuple[PlanetView, ...]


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
    fuel_kg: float = 0.0  # DRONE-F: own propellant (ISRU-fed, hop budget)
    fuel_cap_kg: float = 0.0
    drop_tanks: int = 0  # PHYS stage 9 (spec §7): attached jettisonable modules
    body_mass_kg: float = 0.0  # PHYS stage 9: shells included when tanked
    temp_c: float = 20.0  # PHYS stage 3: bus temperature of the thermal node
    panel_health: float = 1.0  # PHYS stage 8 (§14): photovoltaic BOL->EOL
    wear: float
    state: str
    mined_total_kg: float
    salvaged_total_kg: float = 0.0
    energy_in_kwh: float
    energy_out_kwh: float
    parts_integrity: dict[str, float] = {}

    # Viewer hop progress (owner 2026-12-08: smooth rover driving on the
    # 3D section). Server truth from the unit's own path state; None/1.0
    # when the machine is not mid-hop. Additive — old clients ignore it.
    move_from: tuple[int, int] | None = None
    move_to: tuple[int, int] | None = None
    move_progress: float = 1.0
    move_delay_total: int = 0

    # N44 (V-20 leftover, canon §15.3): the rover-craft cryo drift -- the
    # LIVE passive boil rate (kg/day) at the craft's current surface
    # climate and the cumulative vented counter. Optional additive fields:
    # None = the VON_CRYO gate is off (the legacy JSON stays identical);
    # old clients ignore them, new ones print the surface telemetry line.
    drift_kg_day: float | None = None
    boiled_kg: float | None = None
    # N46 (Direction D-1, canon §17.6): the DESIGNED ZBO cooler's lines --
    # the block's rated lift and draw plus the duty state DERIVED at
    # observation time (no stored state, 3-R). None = the craft carries no
    # block or the gate is off; a cooler-less rover keeps the exact N44
    # JSON. When the keys exist, drift_kg_day above is the NET rate (the
    # same one-source cut the tick debits -- V-18).
    zbo_lift_w: float | None = None
    zbo_draw_w: float | None = None
    cooler_on: bool | None = None
    # B-1 (canon §21.2): the additive O2-VENT book of the ISRU line --
    # every kg of electrolysis-byproduct oxygen that left this craft's
    # books without a consumer (the rover vents its whole separated O2
    # stream as gas: there is no oxidizer tank aboard). None = the craft
    # never vented (the legacy JSON stays identical); additive -- old
    # clients ignore the key.
    o2_vented_kg: float | None = None


class ObservationSnapshot(_Frozen):
    """What ONE unit's sensors see (spec 9.1) — never full world truth."""

    tick: int
    sun_flux: float
    temperature_c: float
    landing_site: tuple[int, int]
    unit: UnitView
    # The grid extents are part of the observation: the rover plans its own
    # exploration rings from them (the sphere wraps in x, clamps in y).
    grid_width: int = 64
    grid_height: int = 64
    visible_deposits: tuple[tuple[int, int, str, float], ...]
    visible_wrecks: tuple[tuple[int, int, float], ...] = ()  # (x, y, mass_kg)
    last_result: str | None = None  # action-result feedback (spec 9.2)
    # GEO-10 (TZ PART XX 60.4-60.7, night 67): the survey channel --
    # three ADDITIVE optional blocks under the established additive
    # convention (PROTOCOL_VERSION unchanged, the PlanetView precedent).
    # ``lab_results`` -- the bounded log of the unit's LABORATORY
    #   measurements: method-filtered raw + the labeled interpretation +
    #   provenance (the measurement facts of world/sampling.py; a raw
    #   instrument number, never ground truth).
    # ``survey_state`` -- the unit's OWN operational facts: the sample
    #   rack listing (provenance only -- id, site, depth, mass, method)
    #   and the boreholes within sensor radius (depth/wear). No
    #   composition ever rides it.
    # ``geophysics`` -- the indirect instruments' anomaly facts
    #   (magnetometer, GPR: contrasts only, grade 'inferred').
    # Default-empty tuples / None: every pre-GEO-10 payload and every
    # legacy client keeps the exact historical shape.
    lab_results: tuple[dict, ...] = ()
    survey_state: dict | None = None
    geophysics: tuple[dict, ...] = ()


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


class ShipView(_Frozen):
    """One fleet ship with the full info-card dataset (owner directive)."""

    id: str
    state: str  # ORBITING | TRANSIT | LANDED
    star_id: str
    planet_id: str
    target_planet_id: str
    depart_planet_id: str
    depart_tick: int
    arrival_tick: int
    progress: float | None
    hold_kg: float
    hold_cap_kg: float
    fuel_kg: float
    fuel_cap_kg: float
    rover_available: bool
    is_bot: bool
    children: int
    gen: int
    color: str
    engine: str
    exhaust_velocity_kms: float
    thrust_kn: float
    speed_kms: float
    speed_reference: str
    phase: str
    mass_kg: float
    # Э3 (additive on the wire since the multi-family stacks): the
    # designed stack's per-stage families -- the raw dicts carry it since
    # the Э3 telemetry; the model pins the fact (default keeps older
    # payloads and the regression fixtures valid).
    stage_families: tuple[str, ...] = ()
    # B-5 (cycle 6 2026-12-37): the stack's propellant SUBSTANCES -- the
    # sorted distinct kinds of the attached stages' tanks (designed stacks
    # only; uniform ships gain no key on the wire, the model default ()
    # covers them). A chemical LOX/LH2 pair publishes as its LH2 stage;
    # the per-slot detail lives in the blueprint block.
    fuel_kinds: tuple[str, ...] = ()


class SpaceSnapshot(_Frozen):
    """Space-mode snapshot: the fleet; planets' phases are client-computed."""

    type: Literal["space_snapshot"] = "space_snapshot"
    protocol_version: int = PROTOCOL_VERSION
    tick: int
    years: float
    paused: bool
    tps: float
    multiplier: float = 60.0
    ships: tuple[ShipView, ...]
    # DRONE-F: drones on intra-system hops (viewer markers, no truth access)
    drones_in_transit: tuple[dict, ...] = ()
