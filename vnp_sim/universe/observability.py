"""PHASE 6 slice: partial observability of planet deposits (owner-gated).

instructions.md §26 PHASE 6, item "частичная наблюдаемость" (partial
observability -- the phase goal: exploring planets with incomplete
information). Today the bots' intel
prints every planet's ``resource_rich`` from tick 0: remote sensing cannot
see deposit richness, only the astrometric facts.

The class-B model (what is observable from afar vs what needs a visit):

- PUBLIC (astrometry + remote sensing -- stays in intel): orbit radius,
  period, phase, radius, equilibrium temperature, surface gravity, low-orbit
  speed. A telescope measures those.
- FOGGED (needs a probe ON SITE): ``resource_rich`` -- the seeded deposit
  richness. It leaves the intel dict for every planet no fleet ship has
  ORBITED or LANDED on yet; a low-orbit pass maps the deposits (class-B
  survey assumption, one pass is enough at this resolution).
- The bots' readers already degrade honestly: they read the key with
  ``p.get("resource_rich", 1.0)`` -- an unsurveyed world is priced with the
  neutral prior 1.0, exactly an uncertain estimate.

Determinism (I-3/I-5): no draws anywhere -- the survey set only grows when
a ship arrives. GEO-4/5 (nights 62/63) -- THE OWNER GATE DECIDED WITH
EVIDENCE, AND THE FLIP IS EXECUTED: the shipped default is now THE FOG
(the honest remote-sensing model this docstring always claimed; the
baseline audit's doc-vs-default contradiction closes). The arc, in
full: night 62 executed the flip in-process and REVERTED it on the
frozen-fleet evo regression (landings 0, gen 1 under the fog vs
89/gen 2 on the verbatim card -- the point-estimate bots had no policy
for uncertainty); night 63 built that policy (the GEO-5 belief
machinery: the fresh survey block makes the convergence live for a
piloted ship, unknown worlds rank by the survey ticket with a
round-trip budget, the world knowledge map rides the VKL ledger) and
the differential flipped: three 550-s windows on the protocol seed 42
under the fog -- landings 7/9/21, fuel 205->344 t, DEPOT_LOADED
83->152, zero deaths, zero bot errors, the growth accelerating (the
freeze is dead; the reproduction timeline honestly stretches -- the
cost of uncertainty is a RESULT, registered in the night-63 journal).
The legacy verbatim card stays available per run via
``VON_PLANET_FOG=0`` (the explicit differential harness).

N27-C (program stage 5, VON-NEUMANN-RESEARCH-PROGRAM §5): the second home
of this module is the AI-observation VIEW GLUE -- pure read-only helpers
the sim calls from ``_bot_observation`` (the one source the RULE bot and
the §58.3.1 AI packet both read). The stage-verb legality card, the
per-stage engineering extras and the maintenance card mirror the kernel's
OWN refusal predicates (fleet.py / economy.py) so a pilot can tell "this
verb is legal here" from "this verb is refused and WHY" without paying a
poll for the refusal. View-only: nothing here writes, nothing decides
(the ground-truth firewall -- the environment publishes, the AI decides).
"""

from __future__ import annotations

import os

# GEO-4/5 (nights 62/63): the shipped default is THE FOG -- the flip
# landed with GEO-5's belief-driven policy on the three-window evo
# differential (landings 7/9/21, fuel 205->344 t, zero deaths, growth
# accelerating; the verbatim card at the same seed: 89 landings/gen 2
# at y=331 -- the honest cost of uncertainty, registered). The legacy
# verbatim card stays the explicit per-run opt-out: VON_PLANET_FOG=0.
PLANET_FOG: bool = os.environ.get("VON_PLANET_FOG", "1") != "0"

# --- PHASE 6 completion: sensors with an effect (survey convergence) ------
# A survey is a MEASUREMENT, not a snapshot. The onboard sensor suite maps
# the deposits over time in system: the first low-orbit pass carries a
# ~30% relative error that decays with the days spent in the system (the
# suite revisits terrain, tracks extraction plumes, crosses calibration
# passes). The signed error factor is DETERMINISTIC -- it derives from the
# planet's own seeded ephemeris geometry (survey illumination/geometry),
# never from an RNG stream (I-3). After the band shrinks under 2% the
# exact seeded value is reported.
SURVEY_ERR0 = 0.30  # first-pass relative error
SURVEY_TAU_DAYS = 20.0  # convergence time constant, sols
SURVEY_EXACT_FRAC = 0.02  # below this the estimate snaps to the truth

# --- N27-C (program stage 5): the stage/maintenance legality view ------------
# Pure VIEW GLUE for _bot_observation (additive keys, designed stacks only --
# the slice-8 contract keeps the uniform observation byte-identical). Every
# predicate below MIRRORS the kernel's own refusal order so the published
# reason is the refusal the action would actually cost a poll for.


def _verb(ok: bool, reason: str | None, **extra):
    """One verb card: {ok, reason} + any honest extras (cost/stock)."""
    out = {"ok": bool(ok), "reason": None if ok else reason}
    out.update(extra)
    return out


# The state sets the kernel itself referees by (fleet._shed_stage /
# economy.recycle_scrap): the four stack verbs also work mid-flight, the
# process/repair verbs are parked-only.
_SHED_STATES = ("ORBITING", "TRANSIT", "LANDED")
_PROC_STATES = ("ORBITING", "LANDED")


def stage_book_extras(
    ship, flux_w_m2: float = 0.0, bus_k: float | None = None
) -> list[dict]:
    """Per attached stage: dry mass, fuel-share tank, mechanism mass, spent.

    N27-C additive keys for each `stage_books` entry of a DESIGNED stack
    (the uniform ship publishes no stage_books at all -- unchanged):

    - ``dry_kg`` -- the stage's EXPLICIT structural mass (slice 2 object);
      the mass a recycle_stage of THIS bottom stage would move into the hold;
    - ``propellant_cap_kg`` -- the stage's designed share of the tank
      (f_j x fuel_cap_kg; the design book, the same number the shell
      attribution and the sequential burn tickets read);
    - ``mechanism_kg`` -- the separation mechanism's attributed mass
      (SEPARATION_MECHANISM_FRACTION x dry_kg, the §6.5 p.2 property);
    - ``propellant_kg`` -- B-2: the stage's LIVE stock (its own tank's
      contents; lazy-seeded by the ship's 3-R migration on first read);
    - ``spent`` -- B-2 (N32): the honest read of the stage's OWN tank --
      a stage is spent when its live stock is empty (it cannot fire: the
      kernel's deficit rule drops it from every burn set, its structure
      is dead mass every later burn carries -- the pilot's
      recycle_stage/jettison_stage/keep decision). Pre-B-2 the predicate
      was DERIVED from the pool against the shares above j -- a number
      that lies under live tanks (a rich auxiliary could mask an empty
      bus share and vice versa).
    - B-5 (TZ-CORE-1-VARIANT-B §9 п.4, cycle 6 2026-12-37): the SUBSTANCES.
      ``propellant_kind`` on every entry, and for a stage whose design
      books the chemical pair the oxidizer's own live book:
      ``propellant_kind_2`` / ``propellant_cap_2_kg`` /
      ``propellant_2_kg``. This closes the §8.5 blindness: the RULE bot
      and the §58.3.1 AI packet now SEE what each tank holds -- the
      prerequisite the kernel needs before it may refuse a mismatched
      transfer without silently stranding the fleet (LESSONS §8). The
      live stocks read the canonical stage accessors (the lazy 3-R seed
      rides them exactly as for the primary slot).
    - B-8 (TZ-CORE-1-VARIANT-B §12 п.5, night 38): ``leak_pct`` -- the
      stage's OWN bench seal verdict in percent, ONLY when the struct
      carries a number (0.0 = benched clean; a None stage was never
      benched per-stage and publishes nothing -- the ship scalar stays
      its book). The kernel's debit/reseal/refit all read the same books,
      so the pilot sees the hole the surcharge actually passes through.
    - N43 (V-20, canon §14.9): ``drift_kg_day`` -- the stage's OWN passive
      boil-off rate at ``flux_w_m2`` (the caller's station context; the
      default 0.0 is the deep-space floor), ONLY on a stage with LIVE cryo
      tanks (a storable-only stage publishes NOTHING -- the early exit,
      not a zero row). Under VON_CRYO=0 nothing publishes at all.
    """
    from vnp_sim.engineering import cryo as _cryo_mod

    structs = tuple(getattr(ship, "stage_structs", ()) or ())
    attached = int(getattr(ship, "attached_stages", 0) or 0)
    books = list(structs[: max(0, attached)])
    caps = [float(getattr(s, "propellant_cap_kg", 0.0)) for s in books]
    out: list[dict] = []
    for j, st in enumerate(books):
        # B-2: read through the canonical accessor -- it lazily seeds a
        # pre-B-2 pickle's tanks on first read (the 3-R pattern) so the
        # observation never reports unseeded zeros against a fueled pool.
        stock = float(ship.stage_fuel_kg(j))
        entry = {
            "dry_kg": round(float(st.dry_kg), 1),
            "propellant_cap_kg": round(caps[j], 1),
            "mechanism_kg": round(float(getattr(st, "mechanism_kg", 0.0)), 1),
            "propellant_kg": round(stock, 1),
            "spent": bool(stock <= 1e-9),
            # B-5: the tank's own SUBSTANCE (the design-side key into
            # components.REAGENTS; the degenerate "storable" IS the
            # historical water-like class-C default).
            "propellant_kind": str(getattr(st, "propellant_kind", "storable") or "storable"),
        }
        # B-5: the chemical pair's SECOND slot publishes its own live book
        # (the oxidizer at the catalog O/F; only when the design books it).
        if getattr(st, "propellant_kind_2", ""):
            entry["propellant_kind_2"] = str(st.propellant_kind_2)
            entry["propellant_cap_2_kg"] = round(
                float(getattr(st, "propellant_cap_2_kg", 0.0)), 1
            )
            entry["propellant_2_kg"] = round(
                float(getattr(st, "propellant_2_kg", 0.0)), 1
            )
        # B-4 (TZ-CORE-1-VARIANT-B §10 п.6, cycle 7): the stage's OWN
        # power hardware -- only when the record books a source (the
        # 3-R accessor reads the class default on pre-slice pickles; a
        # no-source stage carries NO new keys, byte-identical).
        rec = st.stage_energy() if hasattr(st, "stage_energy") else None
        if rec is not None and rec.has_source:
            entry["has_source"] = True
            entry["local_panels_m2"] = round(float(rec.panels_m2), 1)
            entry["local_reactor_blocks"] = int(rec.reactor_blocks)
            entry["power_local_kw"] = round(float(rec.bus_kw), 1)
            # B-10 (TZ-CORE-1-VARIANT-B §14 п.5, night 39): the stage's OWN
            # local fission book -- ONLY when the design books local blocks
            # (a panels-only stage carries the B-4 card and NO ledger
            # keys); fresh blocks honestly publish 0.0 hours / 0 failed
            # (a None book has no age -- "no invented age"). Uniform stacks
            # publish no stage_books at all, byte-identical.
            if rec.reactor_blocks > 0:
                entry["local_reactor_hours"] = round(
                    float(st.stage_reactor_hours), 2
                )
                entry["local_reactor_failed"] = int(st.stage_reactor_failed)
        # B-8 (TZ-CORE-1-VARIANT-B §12 п.5, night 38): the stage's OWN
        # seal verdict -- ONLY when the struct carries a NUMBER (0.0 =
        # "benched, clean"; a None stage was never benched per-stage and
        # publishes NOTHING -- the ship scalar remains its book, the same
        # percent field the ship block publishes). Uniform stacks publish
        # no stage_books at all, byte-identical.
        leak = st.stage_leak_frac() if hasattr(st, "stage_leak_frac") else None
        if leak is not None:
            entry["leak_pct"] = round(float(leak) * 100.0, 2)
        # B-9 (TZ-CORE-1-VARIANT-B §13 п.5, night 38): the stage's OWN
        # wing book -- ONLY when the stage books a wing of its own (the
        # same condition the B-4 power keys use; a None book follows the
        # ship's one book and publishes NOTHING -- the ship chain block
        # stays its channel). Uniform stacks publish no stage_books at
        # all, byte-identical.
        own_h = getattr(st, "panel_health", None)
        if own_h is not None and float(getattr(rec, "panels_m2", 0.0) or 0.0) > 0.0:
            entry["panel_health"] = round(float(own_h), 4)
        # N43 (V-20, canon §14.9): the stage's OWN boil-off line -- additive
        # ONLY on a live cryo stage under the gate (a storable stage and
        # every uniform stack publish NOTHING, byte-identical).
        # N45 (canon §16.4): the line prices at the craft's ONE live bus
        # node when the caller hands it (the sim's observation path always
        # does -- bus_thermal.bus_k_for; the default None keeps the 280 K
        # project point of the pre-slice paths).
        if _cryo_mod.CRYO:
            if bus_k is None:
                bus_k = _cryo_mod.T_BUS_K
            _stage_rate = _cryo_mod.stage_drift_kg_day(st, flux_w_m2, bus_k)
            if _stage_rate > 0.0:
                entry["drift_kg_day"] = round(_stage_rate, 3)
        out.append(entry)
    return out


def stage_verb_legality(sim, ship) -> dict[str, dict]:
    """The five stack/recycling verbs: is each legal HERE and why not.

    Mirrors the kernel's own refusal STRINGS, in the kernel's own check
    order (fleet._shed_stage / fleet.detach_stage / fleet.reattach_stage /
    economy.recycle_scrap), from read-only public state only:

    - jettison_stage / recycle_stage: not_in_orbit | last_stage (the bus
      is the craft), recycle additionally no_hold_space (the stage's
      explicit dry_kg must fit the bay -- the hold cap referees).
      N28-B: the verdict prices the BOTTOM book structs[0] in EITHER
      mount state -- the kernel's _shed_stage never reads the struct's
      state, so a CARRIED (detached-but-kept) bottom stage recycles by
      the same card entry (the night-27 live probe's finding); the
      uniform path still computes and publishes nothing here;
    - detach_stage: not_in_orbit | last_stage (no attached stage under the
      bus to demount); reattach_stage: not_in_orbit | nothing_carried;
    - recycle_scrap: prod_chain_off | not_in_orbit | process_not_proven
      (the fleet's proven-practice gate: refine+smelt+fabricate >= 8 each)
      | no_scrap (neither the untyped scrap nor any typed alloy_scrap).
    The runtime power-pacing verdict (plant_busy) stays the action's own
    honest one-shot feedback -- the card does not pre-price the window.
    """
    state = str(getattr(ship, "state", ""))
    structs = tuple(getattr(ship, "stage_structs", ()) or ())
    families = tuple(getattr(ship, "stage_families", ()) or ())
    attached = int(getattr(ship, "attached_stages", 0) or 0)
    carried = int(ship._carried_n())

    # jettison_stage / recycle_stage (fleet._shed_stage): the bus never
    # sheds; a "designed" single-family stack is uniform (len <= 1 check).
    shed_ok = state in _SHED_STATES and attached > 1 and not (
        families and len(families) <= 1
    )
    if not shed_ok:
        if state not in _SHED_STATES:
            shed_reason = "not_in_orbit"
        else:
            shed_reason = "last_stage"
    else:
        shed_reason = None

    recycle_reason = shed_reason
    recycle_mass = 0.0
    if shed_ok and structs:
        recycle_mass = float(structs[0].dry_kg)
        if (
            float(getattr(ship, "hold_kg", 0.0)) + recycle_mass
            > float(getattr(ship, "hold_cap_kg", 0.0)) + 1e-9
        ):
            recycle_reason = "no_hold_space"

    # detach_stage (fleet.detach_stage): only the bottom ATTACHED stage
    # demounts, never the bus (the last index).
    bottom_attached = None
    for j, st in enumerate(structs[:attached]):
        if getattr(st, "state", "attached") == "attached":
            bottom_attached = j
            break
    if state not in _SHED_STATES:
        detach_reason = "not_in_orbit"
    elif not structs or bottom_attached is None or bottom_attached == len(structs) - 1:
        detach_reason = "last_stage"
    else:
        detach_reason = None

    # reattach_stage (fleet.reattach_stage): the LIFO mirror.
    if state not in _SHED_STATES:
        reattach_reason = "not_in_orbit"
    elif carried == 0:
        reattach_reason = "nothing_carried"
    else:
        reattach_reason = None

    # recycle_scrap (economy.recycle_scrap): the proven-practice process
    # gate, then the honest stock (untyped scrap OR any typed alloy).
    from vnp_sim.engineering import production as _prod

    scrap_reason = None
    if not _prod.PROD_CHAIN:
        scrap_reason = "prod_chain_off"
    elif state not in _PROC_STATES:
        scrap_reason = "not_in_orbit"
    elif not _prod.recycling_proven(getattr(sim, "chain_service_record", None)):
        scrap_reason = "process_not_proven"
    else:
        stocks = getattr(ship, "chain_stocks", None) or {}
        scrap = float(stocks.get("scrap", 0.0) or 0.0)
        alloy = {
            m: float(v)
            for m, v in (stocks.get("alloy_scrap", {}) or {}).items()
            if float(v) > 1e-9
        }
        if scrap <= 1e-9 and not alloy:
            scrap_reason = "no_scrap"

    return {
        "jettison_stage": _verb(shed_reason is None, shed_reason),
        "recycle_stage": _verb(recycle_reason is None, recycle_reason),
        "detach_stage": _verb(detach_reason is None, detach_reason),
        "reattach_stage": _verb(reattach_reason is None, reattach_reason),
        "recycle_scrap": _verb(scrap_reason is None, scrap_reason),
    }


def maintenance_legality(sim, ship) -> dict[str, dict]:
    """The three repair/maintenance verbs: honest availability + price.

    N27-C additive key inside the PROD_CHAIN-gated ``chain`` block (the
    chain-off observation stays byte-identical by construction). Mirrors
    economy.overhaul_plant / repair_panels / reseal_tank refusal orders and
    publishes the PRICE each verb would charge from the hold today, so a
    pilot can plan the stock before paying the poll:

    - overhaul_plant: plant_qc_off | not_in_orbit | plant_fresh |
      not_enough_mass; cost = OVERHAUL_ORE_FRACTION x dry_kg;
    - repair_panels: prod_chain_off | not_in_orbit | panels_healthy |
      no_spare_panel; cost = the panel lot for THIS craft's dry scale;
    - reseal_tank: prod_chain_off | not_in_orbit | tank_sealed |
      no_spare_seal_kit; cost = the tank's own seal-kit mass.
    """
    from vnp_sim.engineering import production as _prod
    from vnp_sim.engineering import quality as _qual

    state = str(getattr(ship, "state", ""))
    stocks = getattr(ship, "chain_stocks", None) or {}
    spares = stocks.get("spares", {}) or {}

    # overhaul_plant (PLANT_QC is its own owner gate, not the chain's).
    overhaul_cost = float(getattr(ship, "dry_kg", 0.0)) * _qual.OVERHAUL_ORE_FRACTION
    if not _qual.PLANT_QC:
        overhaul_reason = "plant_qc_off"
    elif state not in _PROC_STATES:
        overhaul_reason = "not_in_orbit"
    elif float(getattr(ship, "plant_wear", 0.0)) <= 1e-6:
        overhaul_reason = "plant_fresh"
    elif float(getattr(ship, "hold_kg", 0.0)) < overhaul_cost:
        overhaul_reason = "not_enough_mass"
    else:
        overhaul_reason = None

    # repair_panels: the fabricated lot EMBEDS its electronics share; the
    # panel mass scales with the craft (production.PANEL_PART_MASS_KG).
    panel_kg = _prod.PANEL_PART_MASS_KG * max(
        0.1, float(getattr(ship, "dry_kg", 0.0)) / _prod.SHIP_DRY_REF_KG
    )
    if not _prod.PROD_CHAIN:
        panel_reason = "prod_chain_off"
    elif state not in _PROC_STATES:
        panel_reason = "not_in_orbit"
    elif float(getattr(ship, "panel_health", 1.0)) >= 0.999:
        panel_reason = "panels_healthy"
    elif float(spares.get("panel_set", 0.0) or 0.0) + 1e-9 < panel_kg:
        panel_reason = "no_spare_panel"
    else:
        panel_reason = None

    # reseal_tank: the kit's mass is the tank's own (fleet._tank_seal_kit_kg).
    kit_kg = float(sim._tank_seal_kit_kg(ship))
    if not _prod.PROD_CHAIN:
        seal_reason = "prod_chain_off"
    elif state not in _PROC_STATES:
        seal_reason = "not_in_orbit"
    elif float(getattr(ship, "tank_leak_frac", 0.0)) <= 1e-12:
        seal_reason = "tank_sealed"
    elif float(spares.get("seal_kit", 0.0) or 0.0) + 1e-9 < kit_kg:
        seal_reason = "no_spare_seal_kit"
    else:
        seal_reason = None

    return {
        "overhaul_plant": _verb(
            overhaul_reason is None, overhaul_reason, cost_kg=round(overhaul_cost, 1)
        ),
        "repair_panels": _verb(
            panel_reason is None, panel_reason, cost_kg=round(panel_kg, 1)
        ),
        "reseal_tank": _verb(seal_reason is None, seal_reason, cost_kg=round(kit_kg, 1)),
    }

