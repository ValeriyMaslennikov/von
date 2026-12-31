"""The sim<->AI wire protocol (VON_AI_PROTOCOL = 1; instructions.md §58.3).

THREE message shapes, one source of truth:

1. OBSERVATION (sim -> AI, §58.3.1): only the observer's public facts --
   the same blocks the gateway shows the viewer (ship telemetry, genome,
   the travel menu, the fleet views, the PHASE 7 chain stock), plus the
   agent's own recent thoughts and long-term memory. No kernel privacy.
2. ACTION ENVELOPE (AI -> sim, §58.3.2): 1-4 thoughts (Russian, <= 200
   chars) + ONE action dict in the EXACT Bot-contract vocabulary. The sim
   validates like any bot decision; a refusal comes back as last_result.
3. THOUGHT RECORD (AI -> viewers, §58.3.3): the ring-buffer entry the
   summary panel renders (tick, kind, text, the optional action string).

Determinism (I-3/I-5): the runtime WRITES thoughts and counters under the
gate only; the sim kernel never reads them.
"""

from __future__ import annotations

from typing import Any

# Protocol version of the three schemas below (bump on a breaking change).
VON_AI_PROTOCOL = 1

# The thought ring capacity on every ship (§58.3.3: the panel stays
# readable; older entries fall off).
THOUGHT_LIMIT = 64

# The observation packet carries at most this many recent thoughts.
RECENT_THOUGHTS = 10

THOUGHT_KINDS = ("perceive", "plan", "act", "reflect")

# The exact action vocabulary the envelope may use -- EXACTLY the Bot
# contract's dispatcher (§58.3.2: the full list lives in the dispatcher
# code); anything else is refused (unknown action type). Night-2 fix: the
# vocabulary now names the REAL actions (drone_send, skim_belt,
# refine_propellant) -- the earlier dispatch_drone/drone_action names
# never existed in the Bot contract.
ACTION_TYPES = (
    "deploy",
    "recall",
    "travel_to_planet",
    "build",
    "refine",
    "refine_propellant",
    "load_depot",
    "jettison",
    # Э4 (TZ-MULTISTAGE-TECH §3.3): the pilot's stack decisions -- shed the
    # bottom stage overboard, or demount it into the hold (reusable stock).
    "jettison_stage",
    "recycle_stage",
    # TZ-STAGE-OBJECTS slices 5+6: the carried state -- detach keeps the
    # stage aboard as passive mass (it stops firing); reattach is the
    # LIFO mirror (the pilot's re-use choice, TZ §2 п.11).
    "detach_stage",
    "reattach_stage",
    # B-7 (TZ-CORE-1-VARIANT-B §11, cycle 9 2026-12-38): pump propellant UP
    # the coaxial stack through the DECLARED cross_feed manifold (the
    # design flag, not an invention): {"type": "pump_stage", "from_stage": j,
    # "to_stage": k>j, "kg": optional, "slot": 1|2 optional}. Bottom->up
    # only, the whole span attached, the two slot substances must match;
    # paced by the bus window, 2% of the moved mass vents.
    "pump_stage",
    "refit",
    "skim_belt",
    "overhaul_plant",
    "refine_ore",
    "smelt_materials",
    "fabricate_part",
    # PHASE 10-3 item 2 (TZ-SIM-DEEPENING section 14): the recycling
    # PROCESS -- structural scrap -> feedstock, opened by proven practice
    # (refine+smelt+fabricate each >= PROC_CHAIN_MIN).
    "recycle_scrap",
    "repair_panels",
    "reseal_tank",
    "drone_send",
    # N24 (TZ-COMMS): one radio frame to a peer probe -- the physics is
    # the sim's (light delay, link budget); the reply is the receiving
    # pilot's own decision, never the sim's.
    "transmit",
)

# The specialized-agent roles (§58.2: roles of ONE backend, not processes).
ROLES = ("engineer", "explorer", "quartermaster")


def ship_role(ship: Any) -> str:
    """Deterministic role selection from genome + telemetry (§58.2).

    engineer: the craft is industry-side (landed, or carrying chain stock);
    quartermaster: the tank is the binding constraint (< 30% fuel);
    explorer: everything else (cruising between worlds).
    """
    state = getattr(ship, "state", "")
    fuel = float(getattr(ship, "fuel_kg", 0.0))
    cap = float(getattr(ship, "fuel_cap_kg", 1.0)) or 1.0
    if fuel / cap < 0.30:
        return "quartermaster"
    if state == "LANDED" or getattr(ship, "chain_stocks", None):
        return "engineer"
    return "explorer"


def make_thought(
    tick: int,
    ship_id: str,
    kind: str,
    text: str,
    action_type: str | None = None,
) -> dict[str, Any]:
    """One thought record (§58.3.3). The panel renders these verbatim."""
    if kind not in THOUGHT_KINDS:
        raise ValueError(f"thought kind must be one of {THOUGHT_KINDS}: {kind!r}")
    text = str(text).strip()[:200]
    rec: dict[str, Any] = {
        "tick": int(tick),
        "ship_id": str(ship_id),
        "kind": kind,
        "text": text,
    }
    if action_type:
        rec["action_type"] = str(action_type)
    return rec


def push_thought(ship: Any, record: dict[str, Any]) -> None:
    """Append to the ship's ring buffer (oldest entries fall off)."""
    ring = getattr(ship, "thoughts", None)
    if ring is None:
        return
    ring.append(record)
    if len(ring) > THOUGHT_LIMIT:
        del ring[: len(ring) - THOUGHT_LIMIT]


def _sim_date(tick: int) -> str:
    """The mission calendar card: Y<year> SOL<sol> HH:MM (si conventions)."""
    from vnp_sim.core.si import TICKS_PER_YEAR

    year = tick // TICKS_PER_YEAR
    within = tick % TICKS_PER_YEAR
    sol = within // 1440
    within_sol = within % 1440
    return f"Y{year} SOL{sol:03d} {within_sol // 60:02d}:{within_sol % 60:02d}"


def build_observation(sim: Any, ship: Any) -> dict[str, Any]:
    """The §58.3.1 packet: the bot observation + the AI-only blocks.

    Reuses sim._bot_observation (the SAME public facts the bot contract
    gets -- nothing private leaks) and adds role / recent thoughts /
    memory. Under PLANET_FOG the intel stays the CURRENT estimate: the AI
    sees the survey error, not the truth.
    """
    obs = sim._bot_observation(ship)
    ring = list(getattr(ship, "thoughts", ()))[-RECENT_THOUGHTS:]
    obs["protocol"] = VON_AI_PROTOCOL
    # N24 (TZ-AI-MULTIAGENT section 1): the agent's CLOCK -- the answer to
    # "what time is it for ME". The sim can be accelerated for the viewer;
    # the AI plans by SIMULATION time only: tick/years, the tick's real
    # length, the calendar, and HOW LONG since the previous observation was
    # DELIVERED to this pilot (the dt is the AI layer's own delivery
    # history -- the kernel has none; first package -> 0). The note says
    # the same thing to the model in one line.
    tick = int(getattr(sim, "tick", 0))
    counters = getattr(ship, "ai_counters", None)
    if not isinstance(counters, dict):
        counters = {}
        ship.ai_counters = counters
    last_seen = counters.get("last_obs_tick")
    dt_ticks = tick - int(last_seen) if isinstance(last_seen, int) else 0
    counters["last_obs_tick"] = tick
    from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS, TICKS_PER_YEAR
    obs["clock"] = {
        "tick": tick,
        "years": round(tick / TICKS_PER_YEAR, 5),
        "tick_seconds": TICK_SECONDS,
        "ticks_per_year": TICKS_PER_YEAR,
        "decision_cadence_ticks": DECIDE_EVERY_TICKS,
        "sim_date": _sim_date(tick),
        "dt_ticks_since_last_observation": dt_ticks,
        "dt_years_since_last_observation": round(dt_ticks / TICKS_PER_YEAR, 5),
        "note": (
            "время симуляции; ускорение для наблюдателя НЕ меняет физику; "
            "планируй только по этим часам, а не по числу сообщений"
        ),
    }
    from vnp_sim.universe import sim as sim_mod

    # N25 (TZ-AI-MULTIAGENT section 6, gap 3): the p-smelter's TIME BATCH --
    # the honest state behind the ambiguous nothing_to_refine. V-13
    # (2026-12-28) re-priced the conversion: the smelter converts the OPEN
    # WINDOW energy budget (chain_budget_kg since the last chain work, at
    # the sourced 216 MJ/kg synthesis energy, panel health and the local
    # flux inside); a FRESH window first call HARVESTS the idle
    # accumulation (one decision period), a window already spent by a
    # chain sibling refuses plant_busy. The lab run of night 24 hit the
    # twice: with ore in the hold a pilot cannot tell "come back later"
    # from "there is genuinely nothing". Published ONLY where the smelter
    # can legally run (ORBITING/LANDED -- the Э3 conditional-field lesson:
    # unchanged scenarios keep their key sets), and it is the AI layer's
    # OWN view: the kernel is untouched (I-1) and the bot contract is
    # unchanged. The ready number mirrors the kernel's conv EXACTLY --
    # min(tank space, hold, rate x elapsed) -- because the observation and
    # the action fire in the same tick (no sim time passes between them).
    if str(getattr(ship, "state", "")) in ("ORBITING", "LANDED"):
        # V-13 (2026-12-28): the honest p-smelter model -- the pace is the
        # ship's REAL bus power at the local flux (health inside), and the
        # ready batch is the open bus WINDOW's energy (since the last chain
        # work) priced at the sourced PROP_SYNTH_J_PER_KG. The observable
        # mirrors the kernel's refine_propellant EXACTLY (same chain_budget
        # expression; the action fires in the same tick, no sim time passes).
        from vnp_sim.engineering.production import (
            PROP_SYNTH_J_PER_KG,
            chain_budget_kg,
        )

        flux = sim._chain_flux(ship)  # the kernel's own flux incl. weather
        ready = max(
            0.0,
            min(
                float(getattr(ship, "fuel_cap_kg", 0.0))
                - float(getattr(ship, "fuel_kg", 0.0)),
                float(getattr(ship, "hold_kg", 0.0)),
                chain_budget_kg(
                    ship, tick, PROP_SYNTH_J_PER_KG, flux
                ),
            ),
        )
        # N31-C (C4-1): the honest PER-TICK pace = the whole open window's
        # budget divided by the window's own LENGTH (tick - chain_tick), not
        # a hardcoded 60 -- the old expression conflated TICK_SECONDS with
        # the window size and was 60x off at the auto-pilot's 3600-tick
        # cadence and 1666x over on long idle windows (a fresh ship keeps
        # the same value: prev<0 prices one DECIDE_EVERY_TICKS window).
        budget = chain_budget_kg(
            ship, tick, PROP_SYNTH_J_PER_KG, flux
        )
        prev = getattr(ship, "chain_tick", -1)
        elapsed = (
            DECIDE_EVERY_TICKS
            if not isinstance(prev, int) or prev < 0
            else max(1, tick - prev)
        )
        rate = budget / max(1, elapsed)
        started = getattr(ship, "chain_tick", -1)
        started = int(started) if isinstance(started, int) and started >= 0 else None
        # B-5 (TZ-CORE-1-VARIANT-B §9 п.5, cycle 6 2026-12-37): the
        # SUBSTANCE context of the local synthesis -- the §8.8 observability
        # closure. The pilot sees WHAT the plant produces (the bus stage's
        # own declared kind, synth_product_kind -- the same function the
        # kernel's refine reads), the local crust's MEASURED H2O share
        # (None = the body carries no measured chemistry: the 1:1 class-C
        # degenerate; 0.0 = a measured DRY crust) and the honest VERDICT
        # the action would get right now ("" = ok; no_water_in_ore /
        # substance_not_mineable -- xenon is recycling/transfers only,
        # 0.1 ppm crustal). One truth: the same synth_refusal call the
        # kernel's refine_propulsion refuses with; the snapshot and the
        # action fire in the same tick, so there is nothing to diverge.
        bus_kind = str(getattr(ship, "synth_product_kind", lambda: "storable")())
        water = (
            sim.crust_water_wt(ship.planet_id)
            if ship.planet_id and hasattr(sim, "crust_water_wt")
            else None
        )
        from vnp_sim.engineering.production import synth_refusal

        obs["isru"] = {
            "refine_ready_kg": round(ready, 3),
            "rate_kg_per_tick": round(rate, 6),
            "batch_started_tick": started,
            # B-5: the substance context (additive keys; the storable
            # degenerate keeps every anchor replaying the same block).
            "bus_kind": bus_kind,
            "crust_water_wt": water,
            "refine_verdict": synth_refusal(bus_kind, water) or "ok",
            "note": (
                "refine_propellant конвертирует ровно refine_ready_kg за "
                "открытое окно энергосборы (окно начинается на "
                "batch_started_tick); 0 при руде в трюме = окно занято "
                "цепью/выжигом, жди следующего; скорость = реальная "
                "мощность шины на локальном потоке (износ панелей и "
                "реакторы внутри), 216 МДж/кг синтеза; bus_kind — вещество "
                "бака буса: LH2 требует воду в местной коре (9:1, излишек "
                "O2 вентится), ксенон синтезом не добывается — только "
                "рециклинг/перекачки; refine_verdict — вердикт, который "
                "вернёт refine_propellant прямо сейчас"
            ),
        }
    obs["role"] = ship_role(ship)
    obs["thoughts_recent"] = ring
    obs["memory"] = dict(getattr(ship, "ai_memory", {}) or {})
    # GEO-11 slice 3 (TZ PART XX 61.5): the GEOLOGICAL ADVICE block -- the
    # pilot's prompt context gains the survey_advice dict (the prospector's
    # own books, when the craft's rover is on the ground) and the
    # route-knowledge summary (the §61.5 six bullets). RIDES THE EXISTING
    # AI GATES (AI_RUNTIME + VKL -- the same gates the memory block rides;
    # gates closed = no key, the legacy packet byte-identical); the advice
    # is FACTS-ONLY and never requires VON_SURVEY_BRAIN (that gate governs
    # autonomous survey behavior, not knowledge publication). The content
    # is built on the SIM side (geo_advice_for -- the layer matrix lets the
    # universe reach the survey brain; the AI layer reads it off the sim
    # object exactly like _chain_flux/crust_water_wt) and is TRUTH-FREE by
    # key set (pinned by the battery: no truth symbol ever rides the block).
    # §60: the DESIGN GUIDE -- what a build action's `design` may propose
    # (the same fields/clamps reproduction.apply_design enforces), so a
    # technology EXPERIMENT is proposed inside the legal bounds. The
    # world still validates every field (I-1); this only tells the agent
    # what the vocabulary IS. The build cost itself is NOT knowable
    # before the validator runs -- the refusal is the honest feedback.
    from vnp_sim.ai import AI_RUNTIME as _air_gate
    from vnp_sim.ai import VKL as _vkl_gate
    from vnp_sim.universe.reproduction import ENGINE_CLUSTER_MAX, TRAIT_KEYS

    if _air_gate and _vkl_gate:
        _geo_advice = getattr(sim, "geo_advice_for", None)
        if callable(_geo_advice):
            _block = _geo_advice(ship)
            if isinstance(_block, dict) and _block:
                obs["geo_advice"] = _block
    obs["design_guide"] = {
        "can_build": str(getattr(ship, "state", "")) == "ORBITING",
        "last_verdict": getattr(ship, "last_result", None),
        "fields": {
            "engine": sorted(
                e.name for e in sim_mod.ENGINES.values()
                # N31-C (C3-2): mission drives only -- a CRAFT drive (the
                # rover's Pewee, mission_drive=False) is a legal catalog row
                # but must never surface as a probe design candidate.
                if e.tier <= _tech_level_of(sim) and e.mission_drive
            ),
            "stages": "1..5",
            # Cleanup 2026-12-17: the key was a typo ("dry_kg_kg") and the
            # range drifted from the canonical genome bounds (DRY_MAX=320 t,
            # genome.py); now it equals sim.design_limits, pinned by
            # test_repo_hygiene (mirror rule).
            "dry_kg": "100000..320000",
            "rover_count": "1..4",
            "fuel_frac": "0.35..1.6",
            "hold_frac": "0.35..2.0",
            "engines": f"1..{ENGINE_CLUSTER_MAX}",
            # Э3 (TZ-MULTISTAGE-TECH §3.8): the per-stage design vocabulary --
            # a build may carry a DIFFERENT drive family (and a fuel share)
            # per stage. Omitting both fields keeps the uniform stack.
            "stage_engines": (
                "optional list, one family per stage (len = stages); each "
                "family must be legal at the earned tier; omit = the "
                "parent's stage design (a uniform parent stays uniform)"
            ),
            "stage_fuel_frac": (
                "optional list of positive shares summing to ~1.0 (len = "
                "stages); omit = the parent's shares when a designed split "
                "exists, else equal shares"
            ),
            # B-5 (TZ-CORE-1-VARIANT-B §9 п.8, cycle 6 2026-12-37): the
            # per-stage propellant SUBSTANCES the design may declare. The
            # kernel prices the shells per reagent (V-17: LH2 71 kg/m3 @
            # 0.25 MPa ullage, xenon 1773 kg/m3 @ 13.79 MPa SCD, storable
            # 1000 @ 2.0 -- the class-C default), books the chemical LOX
            # pair itself at the catalog O/F 6:1 (caps 1/7 fuel : 6/7 LOX),
            # and the synthesis follows the BUS stage's own kind (LH2 needs
            # water in the local crust at 9:1 with the O2 byproduct venting;
            # xenon is NOT mineable -- recycling/transfers only). A declared
            # kind illegal for a stage's drive family clamps to the parent's
            # kind at that stage.
            "stage_tank_kinds": (
                "optional list, one substance per stage (len = stages): "
                "'storable' (default class-C water-like) | 'LH2' (chemical "
                "RS-25 / nuclear-thermal NERVA rows; the chemical stage "
                "auto-books its LOX pair at O/F 6.0) | 'xenon' "
                "(electric-ion NEXT row; synthesis refuses -- "
                "recycling/transfers only); legal kinds per family: "
                "chemical->LH2, nuclear-thermal->LH2, electric-ion->xenon, "
                "everything->storable; omit = the parent's kinds"
            ),
            # PHASE 10-4 (TZ-SIM-DEEPENING §3): the COMPONENT vocabulary --
            # the bus hardware a design may mount. Every default keeps the
            # legacy reference hardware; the assembly validator referees
            # the power balance (power_deficit) and the bus rating
            # (bus_overrated) -- an undersized farm is an honest refusal.
            "panels_m2": (
                "0 (=reference dry-scaled farm) or 100..2000 m2 of solar "
                "array; mass 2.2143 kg/m2; generation = A x 0.32 x 1361 W "
                "x panel health"
            ),
            "bus_kw": (
                "0 (uncapped) or 10..1000 kW PMAD rating; mass 5.08 kg/kW; "
                "the rating must not exceed the farm (bus_overrated) and "
                "caps the chain/burn power at min(farm, bus)"
            ),
            "tank_material": (
                "Ti-6Al-4V (default) | Al-6061-T6 | Steel-304 -- the tank "
                "shell class; heavier-wall metals cost hull margin"
            ),
            # B-7 (TZ-CORE-1-VARIANT-B §11 п.12, cycle 9): the EXPLICIT
            # inter-stage plumbing. Design-channel ONLY: apply_design is
            # the one way to set it (the blind mutation ladder never
            # invents hardware), True requires a REAL multi-stage stack
            # (a uniform/single-stage design is refused design_invalid),
            # and the mass (per-pair feed lines at the flown ET feedline
            # design flux + a bus-rated pump) charges the stage weights
            # BEFORE the hull remainder settles.
            "cross_feed": (
                "bool (default false): mount the inter-stage transfer "
                "manifold -- enables the pump_stage action (bottom->up, "
                "substance-checked, bus-window paced, 2% transfer loss); "
                "design-channel only (apply_design; mutations never "
                "invent it); requires a designed 2+ stage stack"
            ),
            "traits": {k: "0.0..1.0" for k in TRAIT_KEYS},
        },
    }
    # PHASE 10 slice 2 (TZ-SIM-DEEPENING §1): the technology ladder is now
    # EARNED -- a design study (pulse/fusion) opens only when the fleet's
    # industry has proven it can build to spec (successful designed builds).
    # The agent sees the same single-source numbers the viewer sees, so an
    # EXPERIMENT becomes a plannable activity: build designed children,
    # accumulate proven experiments, then the study families unlock.
    progress_of = getattr(sim, "tech_progress", None)
    if callable(progress_of):
        obs["design_guide"]["tech_progress"] = progress_of()
    return obs


def _tech_level_of(sim: Any) -> int:
    """The fleet's earned technology level (the design guide's drive cap)."""
    try:
        from vnp_sim.universe.reproduction import tech_level

        return int(tech_level(sim))
    except Exception:
        return 1


def parse_envelope(envelope: dict[str, Any], ship_id: str | None = None) -> dict[str, Any]:
    """Validate one §58.3.2 envelope -> (thoughts, action).

    Raises ValueError on a protocol breach (wrong protocol, unknown ship,
    missing/foreign action type, bad thought kind) -- the caller converts
    that into a reflect thought, never into a sim crash.
    """
    if not isinstance(envelope, dict):
        raise ValueError("envelope must be a JSON object")
    if int(envelope.get("protocol", -1)) != VON_AI_PROTOCOL:
        raise ValueError(f"protocol must be {VON_AI_PROTOCOL}")
    if ship_id is not None and str(envelope.get("ship_id", "")) != str(ship_id):
        raise ValueError(f"envelope.ship_id {envelope.get('ship_id')!r} != {ship_id!r}")
    thoughts = envelope.get("thoughts", [])
    if not isinstance(thoughts, list) or not (1 <= len(thoughts) <= 4):
        raise ValueError("envelope.thoughts must be 1..4 records")
    clean: list[dict[str, Any]] = []
    for t in thoughts:
        if not isinstance(t, dict) or t.get("kind") not in THOUGHT_KINDS:
            raise ValueError(f"thought kind must be one of {THOUGHT_KINDS}")
        clean.append(make_thought(0, "", t.get("kind"), t.get("text", "")))
    action = envelope.get("action")
    if action is None:
        # The explicit "hold course" marker: legal and honest (§58.3.2 --
        # the Bot contract's "no decision this cycle").
        return {"thoughts": clean, "action": None}
    if not isinstance(action, dict) or action.get("type") not in ACTION_TYPES:
        raise ValueError(f"action.type must be one of {ACTION_TYPES}")
    return {"thoughts": clean, "action": action}


def agent_view(ship: Any) -> dict[str, Any]:
    """The `agents` block of the gateway snapshot (§58.6; §59.3): view-only."""
    ring = list(getattr(ship, "thoughts", ()))
    counters = dict(getattr(ship, "ai_counters", {}) or {})
    last = ring[-1] if ring else None
    from vnp_sim.ai.memory import ai_fitness

    # Slice 3 (§59.6): the STABLE specialization (lineage label) wins over
    # the dynamic telemetry role when the agent has one; the telemetry
    # stays the fallback for unspecialized (gen-1) agents.
    mem_obj = getattr(ship, "ai_memory", {}) or {}
    specialized = mem_obj.get("role") if isinstance(mem_obj, dict) else None

    return {
        "ship_id": ship.id,
        "role": specialized if specialized else ship_role(ship),
        "state": ship.state,
        "current_thought": last,
        "thoughts": ring[-THOUGHT_LIMIT:],
        "counters": counters,
        # PHASE 9 (§59.3): the deterministic effectiveness verdict -- the
        # panel's health column and the future evolution's selection input.
        "ai_fitness": ai_fitness(ship),
    }


__all__ = [
    "ACTION_TYPES",
    "RECENT_THOUGHTS",
    "ROLES",
    "THOUGHT_KINDS",
    "THOUGHT_LIMIT",
    "VON_AI_PROTOCOL",
    "agent_view",
    "build_observation",
    "make_thought",
    "parse_envelope",
    "push_thought",
    "ship_role",
]
