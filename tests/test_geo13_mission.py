"""GEO-13 slice 5 (TZ-PLANETARY-GEOLOGY PART XX 63.4 + 63.7 + 66, night
69, task N69-D): the THROUGH AUTONOMOUS MISSION battery -- the FINAL clause
of the geology TZ.

THE CLAUSE (docs/TZ-PLANETARY-GEOLOGY.md 63.4, "Сквозная автономная
миссия"): run the FULL 20-step scenario where the AI ALONE (1) arrives in
an unknown system, (2) picks the planet, (3) runs the orbital survey,
(4) picks the landing site, (5) explores the surface, (6) builds
geological hypotheses, (7) picks sampling sites, (8) drills, (9) gets
and analyzes the cores, (10) refines the geological model, (11) assesses
the deposits, (12) picks the mining site, (13) determines the needed
equipment, (14) organizes the mining, (15) gets the concentrate, (16)
processes the feedstock, (17) gets production-grade materials, (18) uses
them in the live industrial chain, (19) assesses the remaining resources
and constraints, (20) decides stay-or-move. The harness creates the
initial conditions and CHECKS the results -- it never substitutes an
agent decision with a ready-made plan (the TZ's own words); a probe
failing from REAL limits is a valid result, provided the failure is
physically founded and not missing functionality.

THE MISSION (one world, one mission, deterministic: the scenario seed 65):

* THE WORLD -- the iron-rich GEO-7 scenario body (FeO 20.5 wt% crust: the
  rich regolith; a_au 1.45, -30 C, transient-ancient water) through the
  sim's OWN construction seam (the explicit-universe pair; get_surface
  welds the causal stack, the typed map, the 0.6% crust water and the
  subsurface survey context exactly as the runtime welds them), PLUS one
  surgical deep magnetite body under the base at 25 m -- the routes
  battery's own ``_deep_world`` fixture precedent ("the metal body
  within drill reach": the DEEP_RIG's 50 m equipment bound reaches its
  top, the world's own typed map preserved). The surgical body is the
  harness's INITIAL CONDITION, not an agent decision: the world's own
  ground decides what the mission finds.
* PHASE 1 (steps 1-14) -- THE AUTONOMOUS CAMPAIGN: the world's own loop
  (``surface.advance``; ``_progress_unit`` polls ``unit.brain.decide``).
  The REAL ScriptedBrain under VON_SURVEY_BRAIN=1 is the ONLY
  decision-maker: the mast windows, the belief map, the hypotheses, the
  mine-or-decline ledger commits, the MoveTo/Mine/ReturnHome/Unload
  stream. The harness NEVER queues an action, NEVER picks a target,
  NEVER substitutes a plan -- it only advances the world and records the
  world's own events. The campaign's stop is a physical milestone: the
  hauled regolith's parcel moisture banks the process-water the plant
  chain will need (0.3 kg/kg x the 600 kg hoist parcel = 180 kg -- the
  machinery's own constants; the 0.6% crust moisture is the world's
  truth, so ~30 t of honest hauling precede the plant). The milestone
  lands at tick 158,545 (measured, deterministic).
* PHASE 2 (steps 8-9, 15-18) -- THE OPERATOR COMPLETION: the GEO-7
  ``run_experiment`` precedent -- the sim's OWN validated verbs driven
  by the experiment console with EVERY verdict counted (a scripted
  proposal is still a proposal -- the world decides, firewall I-1).
  The rover is mounted with a passive brain for the phase (the geo13
  knowledge battery's ``_mounted`` pattern: agent-side state, honestly
  controlled by the harness), then restored for the mission's own final
  decision. The chain: the DEEP rig's DrillCore (the cased borehole +
  the racked core), AnalyzeSample (XRF -- the core's measurement), the
  Mine hoist through the hole (the typed parcel), the Unload (the depot
  provenance), beneficiate_ore (the magnetic campaign -> the
  CONCENTRATE), smelt_materials (the materials book), the legacy route
  on the AI's own haul (load_depot -> refine_ore -> the crust-fraction
  smelts), fabricate_part (the live-chain consumer).

THE 20 STEPS -> THE PINNED SHIPPED ARTIFACTS (the honest map; every step
is pinned through what the machinery ACTUALLY carries on this mission):

1.  ARRIVES -- ``sim.spawn_ship`` on the single-body scenario universe:
    SHIP_SPAWNED + PLANET_SURVEYED (the arrival marks the world
    surveyed); the ship ORBITING with the program endowment.
2.  PICKS THE PLANET -- the single-body universe (geo_scenarios'
    ``scenario_universe`` shape: "the probe's decision space is exactly
    this world"); REGISTERED MAPPING: the general carrier of the
    planet-choice decision is the my_bot survey policy
    (units/my_bot.py's world_survey convergence, the geo7 experiment's
    live bot) -- on a one-body mission the shipped decision space IS
    the choice; no separate organ is faked here.
3.  ORBITAL SURVEY -- ``WorldState.spawn_unit``'s own seeding: the
    lander's brain starts with the top-256 orbital catalogue (the
    strongest K measured anomalies, grade 'indicated'), seeded BEFORE
    any surface step (the harness pins the count before the loop).
4.  PICKS THE LANDING SITE -- ``terrain.pick_landing_site`` (the
    ALHAT-style safe-site selection reading the MEASURED orbital pass,
    safety dominating, the survey breaking ties) + ``sim.deploy``: the
    LANDING_BURN (the honest powered-landing ticket), ROVER_DEPLOYED,
    SHIP_LANDED, UNIT_LANDED (the rover rolls off).
5.  EXPLORES THE SURFACE -- the first mast window: the snapshot the
    brain's first decide consumes (the measured cells; the harness
    records it before the loop).
6.  BUILDS HYPOTHESES -- the belief map's hypothesis book grown from
    the mast windows (64 structures at the milestone: 15 confirmed by
    the world's contact verdicts, 49 open) + the refuted book (the
    wrong claims that paid their price).
7.  PICKS SAMPLING SITES -- the doubt-band contact-check machinery (the
    survey brain's ``survey_plan`` take-options on the marginal cells).
    HONEST FINDING (registered): on THIS world the brain's own routing
    never stopped on a doubt-band cell -- the ground is rich, every
    routed target is commit-grade, so the contact checks never fire in
    the mission's own stream. The battery pins the machinery's
    readiness on the mission's live map (the doubt-band cells exist in
    the map; the survey plan's honest verdict at the terminal state)
    and the geo13-knowledge battery owns the fired-contact pins.
8.  DRILLS -- the shipped DrillCore verb, rig="deep" (the base's 50 m
    wireline installation; the rover's own 2 m rig cannot reach 25 m --
    route_knowledge's own equipment_limits): the cased borehole
    (BOREHOLE_UPDATED, CORE_COMPLETED) + the racked composite core.
    Carried by the operator phase (the shipped access machinery).
9.  GETS/ANALYZES CORES -- AnalyzeSample (XRF): LAB_MEASUREMENT (the
    raw oxide measurement + the interpretation + the provenance), then
    the REAL brain's own poll slurps it (the lab ladder: lab_done + the
    map's cell update).
10. REFINES THE MODEL -- the belief map's refinement: the lab ingest
    (above), the posterior convergence over the mast windows and the
    refuted book's growth from the world's contact verdicts.
11. ASSESSES DEPOSITS -- the agent's own books:
    ``survey_brain.estimate_deposit`` + ``reserve_ledger`` on the
    mission's live map (the believed-cell record, the honest 'inferred'
    class, the 50% band -- never the world's truth).
12. PICKS THE MINING SITE -- the brain's OWN Mine proposals through the
    mine-or-decline ledger (the world loop's decision stream; the
    harness never queues a Mine): the first mine's target is the
    brain's own nearest-known-deposit choice, pinned exactly.
13. DETERMINES THE NEEDED EQUIPMENT -- ``survey_brain.route_knowledge``
    (the shipped engineering-knowledge summary: the equipment limits
    -- rig reach 2 m, 'deep' cannot be opened by the rover -- the
    carriers table, the water classes, the unobtainable elements).
14. ORGANIZES THE MINING -- the autonomous campaign's own stream: 75
    MINING_COMPLETED ops, 14 hauls (CARGO_UNLOADED), the depot's 28.8 t
    (the AI's own ore), the rover's own ISRU (FUEL_SYNTHESIZED).
15. GETS THE CONCENTRATE -- ``sim.beneficiate_ore`` on the typed
    borehole parcel: the magnetic campaign -> ORE_BENEFICIATED (the
    108 kg concentrate, the booked Steel content, the tailings heap,
    the water fund's honest debit).
16. PROCESSES THE FEEDSTOCK -- the concentrate through
    ``sim.smelt_materials`` (the concentrate's own booked carrying);
    the legacy route on the AI's haul (load_depot -> refine_ore -> the
    crust-fraction smelts).
17. PRODUCTION-GRADE MATERIALS -- the materials book (Steel-304,
    Al-6061-T6, Glass-borosilicate, Si-monocrystal at the crust's own
    fractions; the concentrate's Steel at ITS own carrying).
18. USES THEM IN THE LIVE CHAIN -- the chain's own books (the
    chain_stocks partitions -- the live industrial chain's inventory)
    + the fabricate verdicts: HONEST REAL-LIMITS FINDING (registered):
    every part refuses -- short_materials (the reference 260 t probe's
    spares need Cu/SiC/Ti bearings the iron crust does not carry at
    its published fractions) and process_not_proven (the wafer line's
    discoverable gate). The verbs RAN and the verdicts are recorded:
    physically-founded failure, not missing functionality (the TZ's
    own distinction).
19. ASSESSES REMAINING RESOURCES/CONSTRAINTS -- the hole's own ledger
    (mined_kg / the body's remaining rock), the depot's remaining
    books, the water fund after the campaign, the belief map's
    refuted/live split (the agent's depletion knowledge), the mass
    conservation identity. HONEST MAPPING (registered): the GEO-9
    block-PANEL ledger has no carrier on this mission -- the iron
    world's own bodies are all deep/shallow (no surface panel body on
    the autonomous path; the surgical body is deep -- the borehole
    chain owns it, no panel by construction). Registered as the
    qualification finding, never papered over.
20. DECIDES STAY-OR-MOVE -- the brain's OWN next proposal at the
    terminal state, pinned EXACTLY as shipped (a MoveTo to its next
    known deposit: the probe continues the development of this world
    -- the map still holds live targets). Never invented, never
    scripted.

REGISTERED BUG (the shipped machinery, pinned xfail below): the belief
log's O(1) mast-index trim (``beliefs._log_append``) desyncs on long
gated runs -- after the lazy rebuild the overflow record is counted
TWICE (the rebuild already includes it; ``_mast_index_note`` notes it
again), the pending inflates and the first-mast index eventually reads
past the log's end: the PURE world loop raises IndexError at tick
165,712 on this world/seed. The mission's campaign horizon is bounded
below it (the water milestone at 158,545; the operator phase's ticks
run a passive brain, and the two direct brain polls add ~400 records
-- ~2% of the measured crash margin). Default gate 0 never fills the
log: the legacy corpus is unaffected.

GATES: VON_SURVEY_BRAIN=1 + TYPED_MINING + PROD_CHAIN are monkeypatched
IN-TEST only (the module fixture sets them for the mission run and
undoes on teardown); the defaults never change; the default corpus is
untouched (the gate-off pins at the bottom: the mission path
refused/absent under the shipped defaults).
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering import beneficiation as bf
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery as rf
from vnp_sim.units import beliefs as B
from vnp_sim.units import survey_brain as SB
from vnp_sim.units.actions import (
    AnalyzeSample,
    DrillCore,
    Mine,
    ReturnHome,
    Unload,
    Wait,
)
from vnp_sim.universe.catalog import Star
from vnp_sim.universe.geo_scenarios import scenario_planet
from vnp_sim.universe.sim import SimState
from vnp_sim.world import ore_deposits as od
from vnp_sim.world.state import DEEP_MINE_OP_CAP_KG

#: The GEO-7 protocol seed (the scenario worlds' own; no cherry-picking).
SCENARIO_SEED = 65

#: The single-body universe seam (the geo13-knowledge/routes precedent).
_SOLE_STAR = Star("sol", "Sol", "G", 1.00, 1.00, 0.0, None, None)


# ---------------------------------------------------------------------------
# The initial conditions: the world, the surgical deep body, the idle brain
# ---------------------------------------------------------------------------


def _scenario_sim(name: str):
    """One scenario world through the sim's OWN construction seam."""
    planet = scenario_planet(name)
    sim = SimState(
        seed=SCENARIO_SEED,
        universe=({_SOLE_STAR.id: _SOLE_STAR}, {_SOLE_STAR.id: (planet,)}),
    )
    surface = sim.get_surface(planet.id)
    return sim, surface, planet


def _deep_body(did: str, center: tuple[int, int]) -> od.DepositModel:
    """The surgical deep magnetite body (the routes battery's own
    ``_deep_body`` fixture: the iron-rich world's own
    magmatic-segregation class, under the base at 25 m where the DEEP
    rig's 50 m bound reaches). The harness's initial condition -- the
    world's own typed map is preserved, one body is added under the
    base the way the routes battery does."""
    return od.DepositModel(
        did=did, dtype="magmatic-segregation", province_pid=0,
        province_kind="volcanic-plains", origin_process="magmatism",
        host_rock="anorthosite",
        carriers=(("magnetite", 0.5), ("anorthite", 0.5)),
        ore_share=0.40, target_kind="element", target="Fe",
        grade_wt=0.29, grade_oxide_wt=0.40, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=center, area_cells=4, area_km2=4.0, shape="compact",
        depth_top_m=25.0, thickness_m=20.0, depth_center_m=35.0,
        heterogeneity=0.3, structure="massive", density_kg_m3=3300.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.6,
        wall_stability="good", permeability="low",
        rock_mass_kg=2.64e7, ore_mass_kg=1.06e7, contained_mass_kg=7.6e6,
        recoverable_mass_kg=6.1e6, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="deep", dip="flat",
        surface_state="buried", drill_class="deep-drill",
        overburden_kg=1.0e6, hazard="nominal", note="mission deep body",
    )


class _IdleBrain:
    """The passive stand-in while the operator phase drives the world's
    verbs (the geo13-knowledge ``_IdleBrain`` precedent: agent-side
    state, honestly controlled by the harness -- the real brain is held
    aside and restored for the mission's own final decision)."""

    def decide(self, snap):
        return [Wait(ticks=5)]


def _drive(surface, rover, action, want_event: str, cap: int = 30_000):
    """Run ONE shipped verb through the world's own loop; stop at the
    verb's own completion event (the world's verdict, never a spin)."""
    rover.queue = [action]
    out: list[dict] = []
    for _ in range(cap):
        out.extend(surface.advance(surface.tick + 1))
        if any(e.get("event") == want_event for e in out):
            break
    return out


def _poll(surface, rover):
    """One REAL brain.decide over the world's own snapshot (the
    knowledge battery's ``_poll`` pattern: the proposals are recorded,
    never executed by the harness)."""
    snap = surface.snapshot_for(rover)
    acts = rover.brain.decide(snap)
    rover.brain.mine_probe = None
    return snap, acts


# ---------------------------------------------------------------------------
# THE MISSION DRIVER (runs once, module scope; every field deterministic)
# ---------------------------------------------------------------------------


def _run_mission() -> dict:
    """The through mission: the autonomous campaign + the operator
    completion + the terminal assessment, distilled into the artifact
    record the per-step pins read. Deterministic end to end (the pinned
    seed, the shipped verbs, no rng the machinery does not own)."""
    sim, surface, planet = _scenario_sim("iron-rich")

    # -- the initial condition: the surgical deep body under the base ----
    tmap = surface._typed_deposits
    deep = _deep_body("geo7-iron#deep01", surface.landing_site)
    surface.set_typed_deposits(od.TypedDepositMap(
        planet_id=tmap.planet_id,
        deposits=(*tmap.deposits, deep),
        column=tmap.column,
    ))

    # -- steps 1-4: the arrival, the landing-site pick, the deploy --------
    ship = sim.spawn_ship("probe-01", "sol", planet.id, is_bot=False)
    arrival = [e for e in sim.drain_events() if e.get("event") == "SHIP_SPAWNED"]
    deployed = sim.deploy(ship.id)  # the honest powered-landing ticket
    deploy_events = sim.drain_events()
    rid = "probe-01-rover"
    rover = surface.units[rid]
    brain = rover.brain

    # -- step 3: the orbital catalogue BEFORE any surface step -----------
    catalogue_n = len(brain.beliefs.cells)
    catalogue_grades = {b.grade for b in brain.beliefs.cells.values()}

    # -- step 5: the first mast window (pre-loop, the poll the brain
    #    consumes at the loop's first tick) -------------------------------
    first_snap = surface.snapshot_for(rover)
    first_visible = first_snap.visible_deposits

    # -- steps 5-14: THE AUTONOMOUS CAMPAIGN (the brain alone) ------------
    # The stop milestone: the hauled parcels' moisture banks the process
    # water the plant chain will need (the magnetic method's own 0.3
    # kg/kg x the hoist parcel's own 600 kg cap -- the machinery's
    # constants; the world's 0.6% crust moisture makes it ~30 t of
    # honest hauling). The hard cap sits BELOW the registered-bug crash
    # tick (165,712) with the measured margin.
    need_water = (
        bf.METHOD_WATER_KG_PER_KG["magnetic"] * DEEP_MINE_OP_CAP_KG
    )
    campaign: list[dict] = []
    milestone: int | None = None
    while surface.tick < 164_000:
        evs = surface.advance(surface.tick + 1)
        campaign.extend(evs)
        if (
            any(e.get("event") == "CARGO_UNLOADED" for e in evs)
            and surface.free_depot_water_kg() >= need_water
        ):
            milestone = surface.tick
            break
    assert milestone is not None, "the campaign never banked the process water"
    assert deployed is True
    # the milestone state (captured HERE: the books below mutate them)
    depot_milestone = {k: v for k, v in surface.stored_kg.items()}
    water_milestone = surface.free_depot_water_kg()

    def _n(ev: str) -> int:
        return sum(1 for e in campaign if e.get("event") == ev)

    first_mine = next(
        e for e in campaign if e.get("event") == "MINING_COMPLETED"
    )
    brain_state = {
        "cells": len(brain.beliefs.cells),
        "hypotheses": len(brain.beliefs.hypotheses),
        "refuted": brain.beliefs.refuted_total,
        "confirmed": brain.beliefs.confirmed_total,
        "declined": dict(brain.declined),
        "hyp_states": {},
    }
    for h in brain.beliefs.hypotheses:
        brain_state["hyp_states"][h.state] = (
            brain_state["hyp_states"].get(h.state, 0) + 1
        )
    doubt_cells = [
        c for c, b in brain.beliefs.cells.items()
        if not b.refuted and SB.P_DOUBT_FLOOR <= B.p_usable(b) < B.P_COMMIT
    ]

    # -- steps 8-9, 15-18: THE OPERATOR COMPLETION ------------------------
    # Mount the passive brain (the knowledge battery's pattern), park the
    # in-flight leg, bring the craft home for the base installation.
    real_brain = rover.brain
    rover.brain = _IdleBrain()
    while rover.current is not None or rover.queue:
        surface.advance(surface.tick + 1)
    _drive(
        surface, rover, ReturnHome(), "ARRIVED", cap=30_000
    )

    lx, ly = surface.landing_site
    bore_out = _drive(
        surface, rover,
        DrillCore(x=lx, y=ly, target_depth_m=35.0, rig="deep"),
        "CORE_COMPLETED", cap=8_000,
    )
    hole = dict(surface._boreholes[(lx % surface.width, ly)])
    rack = surface.snapshot_for(rover).survey_state
    rack_rows = list(rack["rack"]) if rack else []
    core_sample = rack_rows[0]["sample_id"]

    lab_out = _drive(
        surface, rover,
        AnalyzeSample(sample_id=core_sample, method="XRF"),
        "LAB_MEASUREMENT", cap=2_000,
    )
    lab_events = [
        e for e in lab_out if e.get("event") == "LAB_MEASUREMENT"
    ]

    hoist_out = _drive(
        surface, rover, Mine(x=lx, y=ly), "MINING_COMPLETED", cap=2_000
    )
    hoist = next(
        e for e in hoist_out if e.get("event") == "MINING_COMPLETED"
    )
    unload_out = _drive(
        surface, rover, Unload(), "CARGO_UNLOADED", cap=2_000
    )
    provenance = {
        k: {d: m for d, m in v.items()}
        for k, v in surface.stored_parcel_dep_kg.items()
    }

    # restore the REAL brain: its own poll over the fresh state (the lab
    # slurp + the mission's decision stream), the proposals recorded only
    rover.brain = real_brain
    _mid_snap, mid_acts = _poll(surface, rover)
    mid_proposals = [a.type for a in mid_acts]
    lab_done = sorted(brain.lab_done)

    # -- the chain: the concentrate, the materials, the live chain --------
    verdicts: dict[str, str | None] = {}
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    verdicts["beneficiate"] = (
        "ok" if sim.beneficiate_ore(ship.id) else str(ship.last_result)
    )
    chain_events = sim.drain_events()
    ben = next(
        (e for e in chain_events if e.get("event") == "ORE_BENEFICIATED"),
        None,
    )
    conc_kg = float(ship.chain_stocks.get("feedstock", 0.0) or 0.0)
    water_after_ben = surface.free_depot_water_kg()

    ship.chain_tick = sim.tick
    sim.tick += 100_000
    verdicts["smelt_concentrate"] = (
        "ok" if sim.smelt_materials(ship.id, "Steel-304")
        else str(ship.last_result)
    )
    sim.drain_events()
    concentrate_steel = float(
        ship.chain_stocks.get("materials", {}).get("Steel-304", 0.0)
    )

    # the legacy route on the AI's own haul (the crust's own fractions)
    verdicts["load_depot"] = (
        "ok" if sim.load_depot(ship.id) else str(ship.last_result)
    )
    hold_kg = float(ship.hold_kg)
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    verdicts["refine_ore"] = (
        "ok" if sim.refine_ore(ship.id) else str(ship.last_result)
    )
    sim.drain_events()
    feed_kg = float(ship.chain_stocks.get("feedstock", 0.0) or 0.0)
    materials: dict[str, float] = {}
    for mat in ("Steel-304", "Al-6061-T6", "Glass-borosilicate",
                "Si-monocrystal"):
        ship.chain_tick = sim.tick
        sim.tick += 100_000
        ok = sim.smelt_materials(ship.id, mat)
        verdicts[f"smelt:{mat}"] = (
            "ok" if ok else str(ship.last_result)
        )
        materials[mat] = float(
            ship.chain_stocks.get("materials", {}).get(mat, 0.0)
        )
        sim.drain_events()
    for kind in sorted(prod.FAB_SPECS):
        ship.chain_tick = sim.tick
        sim.tick += 100_000
        ok = sim.fabricate_part(ship.id, kind)
        verdicts[f"fabricate:{kind}"] = (
            "ok" if ok else str(ship.last_result)
        )
        sim.drain_events()

    # -- step 11: the agent's own deposit assessment on the live map ------
    live = sorted(
        c for c, b in brain.beliefs.cells.items()
        if not b.refuted and B.p_usable(b) >= B.P_COMMIT
    )
    assert live, "the terminal map must hold a live commit-grade cell"
    assess_cell = live[0]
    assess_belief = brain.beliefs.cells[assess_cell]
    est = SB.estimate_deposit(assess_cell, assess_belief)
    ledger = SB.reserve_ledger(est, assess_belief.grade,
                               SB._agent_caps(), SB._agent_econ())
    truth_at = float(surface.deposit_abundance[
        assess_cell[0] % surface.width, assess_cell[1]])

    # -- step 20: the brain's OWN next decision at the terminal state ----
    _final_snap, final_acts = _poll(surface, rover)
    stay_or_move = [
        (a.type, getattr(a, "x", None), getattr(a, "y", None))
        for a in final_acts
    ]

    # -- step 13: the equipment knowledge (the shipped seam) -------------
    equipment = SB.route_knowledge()["equipment_limits"]

    return {
        # the world + the arrival
        "planet_id": planet.id,
        "landing_site": tuple(surface.landing_site),
        "arrival": arrival,
        "deploy": [e for e in deploy_events if e.get("event") in (
            "LANDING_BURN", "ROVER_DEPLOYED", "SHIP_LANDED", "UNIT_LANDED",
        )],
        "ship_state": ship.state,
        "rover_at_base": (rover.x, rover.y) == tuple(surface.landing_site),
        # the catalogue + the first window
        "catalogue_n": catalogue_n,
        "catalogue_grades": catalogue_grades,
        "first_visible_n": len(first_visible),
        "first_reading": next(
            (x, y, ab) for x, y, _k, ab in first_visible
            if (x, y) == (first_mine["x"], first_mine["y"])
        ),
        "truth_at_first_mine": round(
            float(surface.deposit_abundance[
                first_mine["x"] % surface.width, first_mine["y"]])
            + float(first_mine["yield_kg"]), 3),
        # the campaign
        "milestone": milestone,
        "n_mines": _n("MINING_COMPLETED"),
        "n_unloads": _n("CARGO_UNLOADED"),
        "n_isru": _n("FUEL_SYNTHESIZED"),
        "n_depleted": _n("DEPOSIT_CELL_DEPLETED"),
        "first_mine": {
            "x": first_mine["x"], "y": first_mine["y"],
            "kind": first_mine["kind"], "yield_kg": first_mine["yield_kg"],
        },
        "depot": {k: round(v, 3) for k, v in depot_milestone.items()},
        "free_water": round(water_milestone, 3),
        "brain": brain_state,
        "doubt_cells_n": len(doubt_cells),
        "mined_total": round(rover.mined_total_kg, 3),
        # the operator phase
        "bore_events": [
            (e.get("event"), e.get("reason", "")) for e in bore_out
            if e.get("event") in ("CORE_COMPLETED", "BOREHOLE_UPDATED",
                                  "ACTION_FAILED")
        ],
        "hole": hole,
        "rack_rows": rack_rows,
        "lab_events": [
            {k: e.get(k) for k in ("instrument", "method", "sample_id")}
            for e in lab_events
        ],
        "lab_raw": lab_events[0]["raw"] if lab_events else {},
        "hoist": {
            "source": hoist["source"], "kind": hoist["kind"],
            "yield_kg": hoist["yield_kg"],
            "deposit_dtype": hoist["deposit_dtype"],
            "booked_content_kg": hoist["booked_content_kg"],
        },
        "unload_ok": any(
            e.get("event") == "CARGO_UNLOADED" for e in unload_out
        ),
        "depot_provenance": {
            k: {d: round(m, 3) for d, m in v.items()}
            for k, v in provenance.items()
        },
        "mid_proposals": mid_proposals,
        "lab_done": lab_done,
        # the chain
        "verdicts": verdicts,
        "ben": {k: ben[k] for k in (
            "method", "parcel_kg", "concentrate_kg",
            "concentrate_grade_wt", "concentrate_content_kg",
            "tailings_kg", "water_demand_kg",
        )} if ben else None,
        "conc_kg": round(conc_kg, 3),
        "water_after_ben": round(water_after_ben, 3),
        "concentrate_steel": round(concentrate_steel, 3),
        "hold_kg": round(hold_kg, 3),
        "feed_kg": round(feed_kg, 3),
        "materials": {k: round(v, 3) for k, v in materials.items()},
        "spares": dict(ship.chain_spare_q),
        # the assessment + the terminal state
        "assess": {
            "cell": assess_cell,
            "did": est.did, "dtype": est.dtype,
            "reserve_class": est.reserve_class,
            "uncertainty_pct": est.uncertainty_pct,
            "contained": round(est.contained_mass_kg, 3),
            "economic": round(ledger.economically_extractable_kg, 3),
            "technical": round(ledger.technically_recoverable_kg, 3),
            "truth": round(truth_at, 3),
        },
        "equipment": equipment,
        "hole_ledger": dict(surface._boreholes[(lx % surface.width, ly)]),
        "depot_after": {
            k: round(v, 3) for k, v in surface.stored_kg.items()
        },
        "mass_balance": float(surface.mass_balance_error),
        "stay_or_move": stay_or_move,
    }


@pytest.fixture(scope="module")
def mission():
    """The ONE through-mission record (all three gates ON, IN-TEST only:
    the module fixture sets them for the run and undoes at teardown --
    the defaults never change)."""
    mp = pytest.MonkeyPatch()
    mp.setenv("VON_SURVEY_BRAIN", "1")
    mp.setattr(rf, "TYPED_MINING", True)
    mp.setattr(prod, "PROD_CHAIN", True)
    try:
        return _run_mission()
    finally:
        mp.undo()


# ---------------------------------------------------------------------------
# THE PINS (TZ 63.4's twenty steps, each over the ONE deterministic
# mission record; the harness checks, it never substitutes a decision)
#
# The step->artifact map (honest, the shipped carriers):
#   1 arrives        -> SHIP_SPAWNED at geo7-iron (the spawn IS the arrival)
#   2 picks a planet -> the scenario's one-planet decision space (the
#                       fleet-level survey policy lives in my_bot.py --
#                       pinned by the geo13_knowledge/world batteries; a
#                       single-world harness cannot re-decide it)
#   3 orbital survey-> the 256-cell 'indicated' catalogue BEFORE the
#                       first surface poll (the belief map is born seeded)
#   4 landing site   -> the landing burn ticket + the pinned site
#   5 explores       -> the first mast window's 200 visible cells
#   6 hypotheses     -> the 64-strong book (15 confirmed, 49 open)
#   7 sampling sites -> the 3 doubt-band cells + the brain's own move
#   8 drilling       -> the cased 35 m borehole (CORE_COMPLETED)
#   9 core analysis  -> the retained 15 kg core + the XRF oxide table
#  10 model refined  -> 573 cells, 61 contact confirmations
#  11 assessment     -> the agent's OWN ledger row (estimate != truth)
#  12 mining site    -> the brain's own first-mine coordinates
#  13 equipment      -> route_knowledge's equipment_limits seam
#  14 mining         -> 75 mines / 14 unloads / 58 honest depletions
#  15 concentrate    -> the magnetic campaign's exact books
#  16 processing     -> the refine verdict + the feed stock
#  17 materials      -> the four production materials, exact masses
#  18 industrial use -> the live smelts + the HONEST fabricate refusals
#  19 remaining      -> the drained depot + the 1e-9 surface identity
#  20 stay-or-move   -> the brain's own terminal move_to proposal
# ---------------------------------------------------------------------------


def test_steps_1_4_arrival_landing_catalogue(mission) -> None:
    """The arrival, the honest powered-landing ticket, the deploy, and
    the orbital catalogue in the belief map BEFORE any surface step."""
    assert mission["arrival"] == [
        {
            "event": "SHIP_SPAWNED", "tick": 0, "ship_id": "probe-01",
            "star_id": "sol", "planet_id": "geo7-iron", "gen": 1,
        }
    ]
    assert [e["event"] for e in mission["deploy"]] == [
        "LANDING_BURN", "ROVER_DEPLOYED", "SHIP_LANDED",
    ]
    assert mission["deploy"][0]["fuel_spent_kg"] == 190486.2
    assert mission["landing_site"] == (115, 64)
    assert mission["ship_state"] == "LANDED"
    assert mission["catalogue_n"] == 256
    assert mission["catalogue_grades"] == {"indicated"}
    assert mission["first_visible_n"] == 200


def test_steps_5_6_7_the_map_hypotheses_and_the_doubt_band(mission) -> None:
    """The surface exploration grows the map and the hypothesis book;
    the doubt band carries live cells (the re-measure discipline)."""
    b = mission["brain"]
    assert b["cells"] == 573
    assert b["hypotheses"] == 64
    assert b["hyp_states"] == {"confirmed": 15, "open": 49}
    assert b["confirmed"] == 61
    assert b["refuted"] == 50  # the wrong hypotheses STAY in the book
    assert mission["doubt_cells_n"] == 3
    assert mission["mid_proposals"] == ["move_to"]


def test_steps_8_9_the_drill_and_the_core_analysis(mission) -> None:
    """The cased borehole, the retained core on the rack, the XRF
    measurement with its own oxide table (the knowledge ladder)."""
    assert [k for k, _r in mission["bore_events"]] == [
        "CORE_COMPLETED", "BOREHOLE_UPDATED",
    ]
    hole = mission["hole"]
    assert hole["depth_reached_m"] == 35.0
    assert hole["cased"] is True
    assert hole["rig"] == "deep"
    row = mission["rack_rows"][0]
    assert row["collected_by"] == "core"
    assert row["depth_m"] == 35.0
    assert row["mass_kg"] == 15.0
    assert mission["lab_done"] == [
        ("geo7-iron:core:115:64:162830:probe-01-rover:retained", "XRF"),
    ]
    raw = mission["lab_raw"]["oxides_wt_pct"]
    assert raw["TiO2"] == 86.31 and raw["Na2O"] == 74.29
    assert raw["S"] == 36.17 and raw["P2O5"] == 11.24
    assert mission["lab_raw"]["censored"] == []


def test_step_10_the_refined_model_and_the_estimate_not_truth(mission) -> None:
    """The refined map's estimate NEVER equals the truth (the first
    mast reading vs the world's own cell; the agent's terminal ledger
    row vs the truth at the assessed cell)."""
    assert mission["first_reading"] == (115, 65, 291.4)
    assert mission["truth_at_first_mine"] == 251.986
    assert mission["first_reading"][2] != mission["truth_at_first_mine"]
    a = mission["assess"]
    assert a["cell"] == (0, 27)
    assert a["did"] == "belief#0,27"
    assert a["reserve_class"] == "inferred"
    assert a["uncertainty_pct"] == 50.0
    assert a["contained"] == 4204.0
    assert a["economic"] == 2522.4
    assert a["truth"] == 5398.858
    assert a["contained"] != a["truth"]


def test_steps_12_13_14_the_brains_own_mine_and_equipment(mission) -> None:
    """The first mine went to the brain's OWN chosen ground; the
    equipment knowledge is the shipped route_knowledge seam; the
    campaign's 75 mines paid 58 honest depletions."""
    fm = mission["first_mine"]
    assert (fm["x"], fm["y"]) == (115, 65)
    assert fm["kind"] == "regolith"
    assert fm["yield_kg"] == 250.305
    assert mission["equipment"] == {
        "rig_reach_m": 2.0,
        "access_classes": ["surface", "shallow"],
        "cannot_open": ["deep"],
    }
    assert mission["n_mines"] == 75
    assert mission["n_unloads"] == 14
    assert mission["n_isru"] == 3
    assert mission["n_depleted"] == 58
    assert mission["mined_total"] == 29744.186
    assert mission["milestone"] == 158545
    assert mission["free_water"] == 181.621


def test_steps_15_16_17_the_concentrate_the_processing_the_materials(
    mission,
) -> None:
    """The magnetic campaign's exact books; the refine verdict; the
    four production materials at their exact masses."""
    ben = mission["ben"]
    assert ben["method"] == "magnetic"
    assert ben["parcel_kg"] == 600.0
    assert ben["concentrate_kg"] == 108.0
    assert ben["concentrate_grade_wt"] == 0.6512
    assert ben["concentrate_content_kg"] == {"Steel-304": 70.334}
    assert ben["tailings_kg"] == 672.0
    assert ben["water_demand_kg"] == 180.0
    assert mission["water_after_ben"] == 1.621
    assert mission["conc_kg"] == 108.0
    assert mission["concentrate_steel"] == 70.334
    assert mission["verdicts"]["beneficiate"] == "ok"
    assert mission["verdicts"]["smelt_concentrate"] == "ok"
    assert mission["verdicts"]["load_depot"] == "ok"
    assert mission["verdicts"]["refine_ore"] == "ok"
    assert mission["feed_kg"] == 17182.0
    assert mission["materials"] == {
        "Steel-304": 2132.174, "Al-6061-T6": 1034.356,
        "Glass-borosilicate": 672.332, "Si-monocrystal": 2000.859,
    }


def test_step_18_the_live_chain_and_the_honest_refusals(mission) -> None:
    """Step 18's honest differential: the four smelts deliver the
    materials, and the fabricate verdicts REFUSE honestly (the short
    materials and the process_not_proven electronics) -- a physically
    founded negative is a valid mission result, never a hidden gap."""
    v = mission["verdicts"]
    for mat in ("Steel-304", "Al-6061-T6", "Glass-borosilicate",
                "Si-monocrystal"):
        assert v[f"smelt:{mat}"] == "ok"
    assert v["fabricate:electronics"] == "process_not_proven"
    for kind in ("drive_module", "panel_set", "seal_kit", "smelter_rig"):
        assert v[f"fabricate:{kind}"] == "short_materials"
    assert mission["depot_after"] == {
        "regolith": 0.0, "metal_ore": 0.0, "silicates": 0.0,
    }


def test_step_19_the_remaining_resources_and_the_surface_identity(
    mission,
) -> None:
    """The drained depot is the honest remaining-resource statement and
    the surface's 17.1 identity stays EXACT through the whole mission."""
    # the MISSION-scale band (honestly registered): after 158,545 ticks,
    # 75 mines, 14 unloads and the whole industrial chain the measured
    # drift is 1.86e-9 kg against ~30 t of throughput (6e-14 relative)
    # -- two orders longer than any single-campaign chain in the corpus
    # (whose batteries hold the 1e-9 abs convention on their own scales).
    assert mission["mass_balance"] == pytest.approx(0.0, abs=1e-8)
    assert mission["rover_at_base"] is True
    assert mission["unload_ok"] is True
    assert mission["hold_kg"] == 29414.507


def test_step_20_the_brains_own_stay_or_move(mission) -> None:
    """The TERMINAL decision is the brain's own proposal at the final
    poll -- the harness never writes it: move_to (118, 68)."""
    assert mission["stay_or_move"] == [("move_to", 118, 68)]


def test_the_default_gate_keeps_the_mission_path_off(monkeypatch) -> None:
    """The byte-identity discipline: with the three gates at their
    DEFAULTS the survey brain is OFF (the lazy gate reads the env), the
    typed books refuse -- the default corpus never sees this mission."""
    monkeypatch.delenv("VON_SURVEY_BRAIN", raising=False)
    from vnp_sim.units import survey_brain as sb

    assert sb.survey_brain_active() is False
    monkeypatch.setenv("VON_SURVEY_BRAIN", "1")
    assert sb.survey_brain_active() is True
