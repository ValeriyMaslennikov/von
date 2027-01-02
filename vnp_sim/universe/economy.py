"""Fleet-side economy: feedstock, fabrication, ISRU, replication (P3-T2).

phase_plan_1_3.md P3-T2 (approved 2026-12-08): the honest economy ledger of
the replicator probe moved VERBATIM out of the sim.py monolith into this
EconomyMixin that SimState inherits (~500 lines, move-don't-rewrite):

- feedstock helpers: _take_stored (depot draw, ore-first order) and
  _recover_wreck_mass (the replicator bay strips dead machines into "scrap",
  EVO-V2 2026-12-05: dead hardware feeds the next generation);
- _fabricate_rover + maintain_rovers: the rover fabrication path shared by
  deploy() and the maintenance loop (hold -> depot -> wreck salvage, never
  out of nothing; the 2026-12-08 refusal-leak fix is mode-independent);
- refine_propellant + refine: onboard ISRU (the p-smelter 2026-12-06 paced
  by the aged panels + the bus plant 2026-12-05) -- hold ore -> propellant
  1:1, never created;
- load_depot: landed housekeeping without the rocket attached;
- build_child: EVO-V1 replication (bounded mutation capped by earned tech,
  birth guarantee 2026-12-07: too_heavy_to_lift / child_stranded) with the
  PHYS-11 bench acceptance and the PHYS-12 tank seal;
- _fail: the one-shot rejection taxonomy of the bot API (spec 9.2).

Move-don't-rewrite seams (the ONLY deviations from verbatim, each a
count-checked rewrite): sim.py globals that STAY in sim.py because staying
code uses them too and runtime patching must keep working
(scripts/capture_scenarios.py patches ``simmod.MAX_SHIPS``) are read through
the late module binding at the bottom of this file: _sim.MAX_SHIPS,
_sim.SHIP_ISRU_KG_PER_TICK, _sim.rover_unit_id. Heavy engineering imports
remain lazy exactly where they were (engineering.drone, engineering.probe,
universe.bots.DeterministicRng).

Pure fleet-side bookkeeping: no wall clocks (I-5); every random draw goes
through registry streams (I-3); the historical import surface of sim.py is
unchanged and there is no protocol change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.units.unit import BODY_MASS_KG
from vnp_sim.universe.genome import design_fingerprint, tech_level
from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    CHILD_FUEL_SHARE,
    bench_tank_defect_p,
    engine,
    family_defect_factor,
    fuel_for_dv,
    reactor_bank_chain,
    surface_burn_ticket,
    surface_burn_ticket_seq,
)
from vnp_sim.universe.stages import stage_structures

if TYPE_CHECKING:  # hints only: a runtime sim import here would be a cycle
    from vnp_sim.universe.catalog import Planet
    from vnp_sim.universe.sim import Ship


class EconomyMixin:
    """Feedstock, fabrication, ISRU and replication methods of SimState."""


    def _take_stored(self, surface, kg: float) -> None:
        """Draw `kg` of stored mass from a planet depot (fab feedstock).

        Order matters only for bookkeeping taste: metal ore first, then
        salvaged scrap, then the rest. The depot is the base store the
        landed bus is parked next to -- taking feedstock from it is the
        same honest ledger as taking it from the hold.
        """
        remaining = float(kg)
        for kind in ("metal_ore", "scrap", "silicates", "regolith"):
            if remaining <= 1e-9:
                break
            have = float(surface.stored_kg.get(kind, 0.0))
            take = min(have, remaining)
            if take > 0.0:
                surface.stored_kg[kind] = have - take
                remaining -= take

    def _recover_wreck_mass(self, surface, kg: float, ship_id: str, planet_id: str) -> float:
        """Strip up to `kg` of body mass from wrecks into "scrap".

        The replicator bay is a factory with manipulators: when the hold AND
        the depot both fall short, it strips the heaviest dead machines on
        this planet -- the very machines this bay once built -- for
        feedstock (EVO-V2 2026-12-05: dead hardware feeds the next
        generation). The recovered mass lands in the depot as "scrap"
        (exactly what a rover salvage produces), so a partial recovery
        never leaks: whatever was stripped stays on the planet's books.
        Returns the mass actually recovered; an emptied wreck is cleared.
        """
        remaining = float(kg)
        recovered = 0.0
        for wid in sorted(
            surface.wrecks.keys(), key=lambda w: (-float(surface.wrecks[w].mass_kg), w)
        ):
            if remaining <= 1e-9:
                break
            wr = surface.wrecks[wid]
            take = min(float(wr.mass_kg), remaining)
            if take <= 0.0:
                continue
            left = float(wr.mass_kg) - take
            if left <= 1e-9:
                del surface.wrecks[wid]
            else:
                surface.wrecks[wid] = wr._replace(mass_kg=left)
            remaining -= take
            recovered += take
            self._emit(
                "WRECK_RECOVERED",
                ship_id=ship_id,
                planet_id=planet_id,
                wreck_id=int(wid),
                unit_id=str(wr.unit_id),
                mass_kg=round(take, 1),
            )
        if recovered > 0.0:
            surface.stored_kg["scrap"] = surface.stored_kg.get("scrap", 0.0) + recovered
        return recovered

    def _rover_mass_sources(self, ship: Ship, surface, fab_cost: float, draw: bool):
        """The rover build's mass sources: hold -> depot -> wrecks.

        ``draw=False``: the PURE sufficiency probe -- no mutation anywhere
        (the pre-accrual check: never machine material the base cannot pay
        for). ``draw=True``: the ATOMIC completion book -- nothing is drawn
        until every source is known sufficient (the 2026-12-08 fix, kept
        verbatim: a refused build must not vanish drawn mass off the
        books); the depot draw lands with the hold draw and the surface
        export. Returns (from_hold, from_depot, from_wrecks) or None when
        the whole base cannot pay -- the honest dead end (the recovered
        scrap waits in the depot and feeds the next try).
        """
        from_hold = min(max(0.0, ship.hold_kg), fab_cost)
        need = fab_cost - from_hold
        from_depot = 0.0
        from_wrecks = 0.0
        if need > 1e-9:
            # Second source: the PLANET DEPOT the bus is parked on -- the
            # mass the rovers hauled to the base, including salvaged scrap
            # of the machines this very bay replaces. 2026-12-05 (owner:
            # "зонды всё же покидают планету"). Without it a landed bus
            # with an empty hold and a dead rover was a permanent dead
            # slot.
            depot_total = sum(float(v) for v in surface.stored_kg.values())
            from_depot = min(depot_total, need)
            need_wrecks = need - from_depot
            if need_wrecks > 1e-9:
                if not draw:
                    # Pure probe: the wrecks' recoverable total, no mutation.
                    wreck_total = sum(
                        float(w.mass_kg) for w in surface.wrecks.values()
                    )
                    if from_depot + wreck_total + 1e-9 < need:
                        return None
                    from_wrecks = need_wrecks
                else:
                    # Last honest source: strip the dead machines lying on
                    # this very planet (the bus is a factory; a casualty is
                    # feedstock). The mass flows through "scrap" into the
                    # depot, so a partial recovery stays on the books and
                    # simply feeds the next try.
                    recovered = self._recover_wreck_mass(
                        surface, need_wrecks, ship.id, ship.planet_id
                    )
                    if recovered + 1e-9 < need_wrecks:
                        return None
                    from_wrecks = need_wrecks
            if draw:
                # All sources are KNOWN sufficient: draw the depot once
                # (the recovered scrap is already in it).
                self._take_stored(surface, from_depot + from_wrecks)
        if not draw:
            return (from_hold, from_depot, from_wrecks)
        if from_hold > 0.0:
            ship.hold_kg -= from_hold
            # PHASE 7 deeper: drain the chain's cargo partitions the same
            # way (ore-first; no-op unless the split exists -- PROD_CHAIN).
            from vnp_sim.engineering.production import rebalance_after_take

            rebalance_after_take(ship, from_hold)
        if from_depot + from_wrecks > 0.0:
            # The feedstock left the planet's books into the ship's bay:
            # book it as an export, or the conservation residual drifts by
            # the drawn mass (the rover's own body arrives as an import).
            surface.export_mass(from_depot + from_wrecks)
        return (from_hold, from_depot, from_wrecks)

    def _fabricate_rover(self, ship: Ship, surface, planet: Planet) -> bool:
        """Put a working rover on `surface` -- the replicator bay at work.

        The honest ledger path shared by deploy() and maintain_rovers(): a
        spare rolls off the hull budget; with no spares left the bay builds
        one from hold stock at component sum x loss -- never out of nothing.
        2026-12-05 (owner: "зонды всё же покидают планету"): when the hold
        is short, the bay finishes the job from the PLANET DEPOT the bus is
        parked on -- the mass the rovers hauled to the base, including
        salvaged scrap of the machines this very bay replaces. Without this
        a landed bus with an empty hold and a dead rover was a permanent
        dead slot: mining income zero, no replacement ever possible, the
        whole fleet frozen (diag 2026-12-05: 7 ships, holds 0-6 kg, depot
        6 t of scrap 50 m away, refusals forever). Refusal only when the
        whole base cannot pay either -- the honest dead end.

        TZ-SIM-DEEPENING §19 (PHASE 10-3 item 4, process #3): under the
        chain the rover line is a DISCOVERABLE PRODUCTION PROCESS --
        proven machine-building practice opens it (the gate refuses before
        ANY accounting), the bay's work is power-paced across decision
        periods (a 6-t machine does not fit one period's ~4.3 t of
        throughput: the MULTI-PERIOD build accrues rover_build_progress_kg,
        the mass book executes ATOMICALLY at completion), the plant wears
        per processed kg, and every accrual stamps the chain window (the
        bay DID work it: the reactor banks the elapsed V-9-style, the V-8b
        burn draw resets). The PROVEN PRACTICE records at COMPLETION only
        (a finished rover is the operation; partial work is not). The
        SPARE branch above is NOT production work (the factory built the
        spare) -- ungated, byte-identical; the birth guarantee (owner
        decision 2026-12-07) is preserved. Chain OFF: the whole contour is
        the legacy path (the recycle/electronics precedent).
        """
        rid = _sim.rover_unit_id(ship.id)
        if ship.rover_slots > 0:
            ship.rover_slots -= 1
            ship.dry_kg -= BODY_MASS_KG  # the hull budget carried it
            # TZ-STAGE-OBJECTS slice 2: the rover rode the BUS stage's books
            # (the hull's component bay, R2) -- the spare rolls off the same
            # stage, the sum-of-structures invariant holds.
            structs = getattr(ship, "stage_structs", ())
            if structs:
                structs[-1].dry_kg -= BODY_MASS_KG
        else:
            from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG
            from vnp_sim.engineering.production import (
                PROD_CHAIN,
                SHIP_DRY_REF_KG,
                chain_budget_kg,
                rover_fab_energy_j,
                rover_process_proven,
            )
            from vnp_sim.engineering.quality import (
                BUILD_WEAR_PER_CHILD,
                SMELTER_WEAR_PER_KG,
            )

            if PROD_CHAIN and not rover_process_proven(
                getattr(self, "chain_service_record", None)
            ):
                return False  # the gate refuses BEFORE any accounting
            fab_cost = DRONE_TOTAL_DRY_KG * BUILD_LOSS_FACTOR
            if PROD_CHAIN:
                # TZ §19 п.2 (the feasibility correction, session 13): the
                # MULTI-PERIOD build. A pure sufficiency probe first (no
                # mutation): never machine material the base cannot pay for.
                if (
                    self._rover_mass_sources(ship, surface, fab_cost, draw=False)
                    is None
                ):
                    return False
                budget = chain_budget_kg(
                    ship,
                    self.tick,
                    rover_fab_energy_j() / DRONE_TOTAL_DRY_KG,
                    self._chain_flux(ship),
                )
                if budget <= 0.0:
                    # The busy window (after the V-8b slice the budget
                    # already respects the booked burn draw): no power-time,
                    # no accrual, no stamp -- the bay waits honestly.
                    return False
                progress = float(
                    getattr(ship, "rover_build_progress_kg", 0.0) or 0.0
                )
                kg = min(budget, DRONE_TOTAL_DRY_KG - progress)
                progress += kg
                # TZ §19 п.3: the plant wears per PROCESSED kg (the same
                # two rates the fabricate action pays); at completion the
                # accrued sum equals the one-shot full-rover formula.
                ship.plant_wear = min(
                    1.0,
                    ship.plant_wear
                    + kg
                    * (
                        BUILD_WEAR_PER_CHILD / SHIP_DRY_REF_KG
                        + SMELTER_WEAR_PER_KG
                    ),
                )
                # The bay WORKED this window: bank -> stamp -> the V-8b
                # draw reset (one bookkeeping; skipping the stamp would
                # double-book the window's budget -- the V-8b class).
                self._bank_reactor_chain_work(ship)
                ship.chain_tick = self.tick
                ship.burn_draw_w_s = 0.0
                ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
                if progress + 1e-9 < DRONE_TOTAL_DRY_KG:
                    ship.rover_build_progress_kg = progress
                    return False  # rover_in_build (deploy surfaces; maintain continues)
                # COMPLETION: the ATOMIC mass book (the 2026-12-08
                # discipline, kept verbatim), THEN the proven practice.
                src = self._rover_mass_sources(ship, surface, fab_cost, draw=True)
                if src is None:
                    # The honest dead end; the accrued progress KEEPS
                    # waiting (a half-printed rover is real work).
                    return False
                from_hold, from_depot, from_wrecks = src
                ship.rover_build_progress_kg = 0.0
                self._record_chain_op("rover")
                self.production_waste_kg += fab_cost - DRONE_TOTAL_DRY_KG
                wear_total = DRONE_TOTAL_DRY_KG * (
                    BUILD_WEAR_PER_CHILD / SHIP_DRY_REF_KG + SMELTER_WEAR_PER_KG
                )
                self._emit(
                    "ROVER_FABRICATED",
                    ship_id=ship.id,
                    planet_id=ship.planet_id,
                    cost_kg=round(fab_cost, 1),
                    from_hold_kg=round(from_hold, 1),
                    from_depot_kg=round(from_depot, 1),
                    from_wrecks_kg=round(from_wrecks, 1),
                    wear=round(wear_total, 6),
                    recorded=True,
                )
            else:
                # Chain OFF: the legacy one-shot path (byte-identical).
                src = self._rover_mass_sources(ship, surface, fab_cost, draw=True)
                if src is None:
                    return False
                from_hold, from_depot, from_wrecks = src
                self.production_waste_kg += fab_cost - DRONE_TOTAL_DRY_KG
                self._emit(
                    "ROVER_FABRICATED",
                    ship_id=ship.id,
                    planet_id=ship.planet_id,
                    cost_kg=round(fab_cost, 1),
                    from_hold_kg=round(from_hold, 1),
                    from_depot_kg=round(from_depot, 1),
                    from_wrecks_kg=round(from_wrecks, 1),
                )
        # N46 (Direction D-1, canon §17.4): the rolled-off rover carries the
        # COMPLEMENT's designed ZBO blocks -- the count comes from the ship's
        # genome (the design channel's own claim; the blind mutation ladder
        # can never set it). The block rides INSIDE the pinned 6000 kg frame
        # budget (canon §17.3), so the mass books above stay byte-identical
        # for both the spare and the fabricated branches. A legacy genome
        # (0) books nothing -- the passive-vent path of canon §15.3.
        surface.spawn_unit(
            unit_id=rid,
            source="fleet",
            zbo_coolers=int(
                getattr(
                    getattr(ship, "genome", None), "rover_zbo_coolers", 0
                )
                or 0
            ),
        )
        self._stamp_fresh_surface_event(surface)
        # The bus tops the rover's tank up from its own before landing ops
        # end (a fuel line, not magic): the rover must never be stranded
        # with an empty tank, and the ship keeps its own ascent reserve.
        # PHYS stage 10: the reserve is the honest ascent ticket of THIS
        # stack (real cluster thrust, gravity losses); a stack that cannot
        # lift at all keeps no reserve (it is grounded either way).
        # Э3 facade: uniform ships keep the legacy args. Night 25: a
        # DESIGNED stack prices its ascent BOTTOM-UP (the liftoff stage,
        # surface_burn_ticket_seq) -- this reserve mirrors the ascend GATE
        # to the gram, the same discipline the hop menu already carries.
        basis = ship.ascent_burn_basis()
        if basis is not None:
            thrust_lift, _j_lift, ue_seq, fracs = basis
            reserve_ticket = surface_burn_ticket_seq(
                ship.dry_kg + ship.hold_kg,
                low_orbit_speed_ms(planet),
                thrust_lift,
                surface_gravity_ms2(planet),
                ue_seq,
                fracs,
                phase="ascent",
            )
        else:
            ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
            reserve_ticket = surface_burn_ticket(
                ship.dry_kg + ship.hold_kg,
                low_orbit_speed_ms(planet),
                thrust_sur,
                surface_gravity_ms2(planet),
                ue_sur,
                stages_sur,
                phase="ascent",
            )
        reserve = reserve_ticket[1] if reserve_ticket is not None else 0.0
        # B-11 (TZ-CORE-1-VARIANT-B §15, night 40 -- the registered §9.1 п.1
        # leftover): the grant is SUBSTANCE-CHECKED on a DESIGNED stack.
        # The rover's tank holds the drone row's own kind (DRONE_TANK_KIND,
        # the Pewee LH2): only tanks BUILT for that substance may give
        # (draw_tanks_ordered's B-5b kinded draw). The reserve protection
        # is EXACT per phase shares -- the climb burns each tank by ITS
        # share (the same phase walk recall debits by), so the matching
        # tanks keep exactly their OWN claim on the ascent ticket
        # (_ascent_kind_reserve_share), never the whole climb. No
        # kind-matching tank -> grant 0: the rover starts dry and fuels
        # itself from the depot through its own honest synthesis
        # (_tick_refuel). Uniform ships keep the exact legacy expression
        # and the substance-blind draw, byte-identical (the anchors).
        from vnp_sim.engineering.drone import DRONE_TANK_KIND

        if ship.stage_families and getattr(ship, "stage_structs", ()):
            claim = self._ascent_kind_reserve_share(
                ship, reserve, DRONE_TANK_KIND
            )
            grant = max(
                0.0,
                min(
                    surface.units[rid].fuel_cap_kg,
                    ship.stage_kind_stock_kg(DRONE_TANK_KIND) - claim,
                ),
            )
            ship.draw_tanks_ordered(grant, kind=DRONE_TANK_KIND)
        else:
            grant = max(
                0.0, min(surface.units[rid].fuel_cap_kg, ship.fuel_kg - reserve)
            )
            ship.draw_tanks_ordered(grant)
        surface.units[rid].fuel_kg = grant
        self._emit(
            "ROVER_DEPLOYED",
            ship_id=ship.id,
            unit_id=rid,
            planet_id=ship.planet_id,
            fuel_transferred_kg=round(grant, 1),
        )
        return True

    def maintain_rovers(self) -> None:
        """The replicator bay keeps a LANDED probe's rover working (2026-12-04).

        Bug: a rover that died on the planet where its bus stood LANDED was
        replaced only on the NEXT landing (deploy runs from orbit only). The
        depot froze and the fleet's mining output went to zero while the
        pilot sat there -- the owner's "drones mine nothing". Now the bus
        fabricates a replacement on the spot, through the same ledger path
        as deploy(): no mass out of nothing, refusal when the hold is short.

        PHYS stage 7 follow-up (2026-12-06, frozen-fleet diagnosis): two
        more holes starved the fleet to a 16-kyr standstill --
        (1) a LANDED bus with an EMPTY rover pointer (fabrication failed at
        landing, or the pointer was cleared elsewhere) was skipped forever;
        (2) a stale pointer to a rover that DIED on its away planet was
        never resolved, so the bus waited for a reunion that would never
        happen and could not rebuild the local mining economy. The bay now
        resolves the rover's fate honestly (ROVER_LOST for the dead one)
        and fabricates a replacement on the surface it stands on.
        """
        for ship in self.ships.values():
            if ship.state != "LANDED":
                continue
            rid = _sim.rover_unit_id(ship.id)
            if rid in self.drone_flights:
                continue
            if ship.rover_planet_id not in ("", ship.planet_id):
                # The bus believes its rover works on another planet. Verify:
                # a dead or missing rover must not block the local economy.
                away = self.get_surface(ship.rover_planet_id).units.get(rid)
                if away is not None and away.alive:
                    continue  # really working there -- the bus stays alone
                self._emit(
                    "ROVER_LOST", ship_id=ship.id, planet_id=ship.rover_planet_id
                )
                ship.rover_planet_id = ""
            surface = self.get_surface(ship.planet_id)
            rover = surface.units.get(rid)
            if rover is not None and rover.alive:
                ship.rover_planet_id = ship.planet_id  # repair a stale pointer
                continue
            if rover is not None and not rover.alive:
                del surface.units[rid]
            if self._fabricate_rover(ship, surface, self._ship_planet(ship)):
                ship.rover_planet_id = ship.planet_id

    def _fail(self, ship: Ship, reason: str) -> bool:
        """Rejected proposal: event + one-shot feedback (spec 9.2)."""
        self._emit("ACTION_FAILED", ship_id=ship.id, reason=reason)
        ship.last_result = reason
        return False

    def _bank_reactor_chain_work(self, ship: Ship) -> None:
        """PHASE 3-R (TZ-SIM-DEEPENING §13): the chain work just EXECUTED
        drew the bus -- the mounted reactor blocks bank the same elapsed
        period the chain budget paced with (one energy bookkeeping, the
        budget IS power x elapsed). Called ONLY at the success stamps
        (refine/smelt/fabricate -- right where chain_tick is set); refusals
        never reach it. Any block that crossed the hard-failure threshold
        publishes REACTOR_BLOCK_FAILED (the same announcement point pattern
        the burns use). Additive: a craft without booked blocks banks
        nothing -- the legacy event stream stays byte-identical.
        """
        if reactor_bank_chain(ship, self.tick):
            self._announce_module_failures(ship)

    def _record_chain_op(self, op: str) -> None:
        """PHASE 10-3 item 2 (TZ-SIM-DEEPENING §14): record ONE successful
        chain operation in the fleet's proven-practice ledger.

        ``sim.chain_service_record[op] += 1`` -- the same single accounting
        point that stamps ``chain_tick`` and banks the reactor work (3-R):
        success stamps only, refusals NEVER record. The ledger is the
        recycling PROCESS gate input (recycling_proven) and the honest
        "what this industry actually did" observable. getattr-safe
        normalization: pre-slice pickles read an empty dict (nothing was
        counted before the slice existed). No RNG draws (pure bookkeeping).
        """
        rec = getattr(self, "chain_service_record", None)
        if not isinstance(rec, dict):
            rec = {}
            self.chain_service_record = rec
        rec[op] = int(rec.get(op, 0)) + 1

    def skim_belt(self, ship_id: str) -> bool:
        """PHASE 6 completion (universe/minor.py, owner-gated SMALL_BODIES):
        one pass of belt skimming -- rendezvous with the rubble, collect,
        return.

        The low delta-v ticket: a belt costs SKIM_DV_KMS per operation
        against the ship's OWN exhaust velocity (no gravity well), and the
        collector brings SKIM_KG_PER_OP x panel_health of rock aboard.
        Mass is CONSERVED twice: the belt ledger (belt_mass_left) drops by
        exactly what the hold gains, and the fuel the maneuver burns is
        gone from the tank. Refusals: belt_mining_off (gate), not_in_orbit,
        no_belt_here, hold_full, not_enough_fuel.
        """
        from vnp_sim.universe.minor import SKIM_DV_KMS, SKIM_KG_PER_OP, SMALL_BODIES

        ship = self.ships[ship_id]
        if not SMALL_BODIES:
            return self._fail(ship, "belt_mining_off")
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        belt = next(
            (
                b
                for b in self.minor_bodies.get(ship.star_id, ())
                if self.belt_mass_left.get(b.id, 0.0) > 1.0
            ),
            None,
        )
        if belt is None:
            return self._fail(ship, "no_belt_here")
        space = ship.hold_cap_kg - ship.hold_kg
        if space <= 1e-9:
            return self._fail(ship, "hold_full")
        dv_ms = SKIM_DV_KMS * 1000.0
        burn_kg = fuel_for_dv(ship.dry_kg + ship.hold_kg, dv_ms, ship.ue_ms)
        # N32-C: the guard-epsilon alignment -- every other fuel gate in the
        # kernel compares with `+ 1e-9` on the have-side; the missing
        # epsilon here let a sub-1e-9 shortfall pass and debit the pool
        # negative-safe-but-drifting (and the debit had no clamp either).
        # SMALL_BODIES is owner-gated closed: the anchor paths never skim.
        if ship.fuel_kg + 1e-9 < burn_kg:
            return self._fail(ship, "not_enough_fuel")
        # H3 (night 23): the yield is clamped to the LEDGER first -- a belt
        # holding its last 500 kg hands over exactly 500 kg (the docstring
        # promise "the belt ledger drops by exactly what the hold gains" now
        # holds; the old code minted the difference from nothing).
        kg = min(
            space,
            SKIM_KG_PER_OP * ship.panel_health,
            self.belt_mass_left[belt.id],
        )
        ship.draw_stage_fuel(ship.bus_stage_index, burn_kg)
        ship.hold_kg += kg
        # PHASE 7 deeper: belt mass enters the ONE hold as raw ore.
        from vnp_sim.engineering.production import add_ore

        add_ore(ship, kg)
        self.belt_mass_left[belt.id] = max(0.0, self.belt_mass_left[belt.id] - kg)
        self._emit(
            "BELT_SKIMMED",
            ship_id=ship_id,
            belt_id=belt.id,
            kg=round(kg, 1),
            fuel_kg=round(burn_kg, 1),
        )
        return True

    def overhaul_plant(self, ship_id: str) -> bool:
        """PHASE 7 slice (quality.py, owner-gated PLANT_QC): a plant
        OVERHAUL -- fresh wear surfaces, recalibrated metrology.

        Costs feedstock: OVERHAUL_ORE_FRACTION of the dry mass out of the
        HOLD (real mass, conserved into the production-waste books), and
        leaves OVERHAUL_RESET of the wear in place -- a plant never returns
        to factory zero. Refusals: plant_qc_off (gate), not_in_orbit
        (ORBITING/LANDED accepted like the refinery), plant_fresh (nothing
        to overhaul), not_enough_mass.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.quality import (
            OVERHAUL_ORE_FRACTION,
            OVERHAUL_RESET,
            PLANT_QC,
        )

        if not PLANT_QC:
            return self._fail(ship, "plant_qc_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if ship.plant_wear <= 1e-6:
            return self._fail(ship, "plant_fresh")
        ore_kg = ship.dry_kg * OVERHAUL_ORE_FRACTION
        if ship.hold_kg < ore_kg:
            return self._fail(ship, "not_enough_mass")
        ship.hold_kg -= ore_kg
        # PHASE 7 deeper: the overhaul feeds on the partitions ore-first.
        from vnp_sim.engineering.production import rebalance_after_take

        rebalance_after_take(ship, ore_kg)
        self.production_waste_kg += ore_kg  # parts eaten by the rebuild
        ship.plant_wear = ship.plant_wear * OVERHAUL_RESET
        self._emit(
            "PLANT_OVERHAULED",
            ship_id=ship_id,
            ore_kg=round(ore_kg, 1),
            wear_before=round(ship.plant_wear / OVERHAUL_RESET, 3),
            wear_after=round(ship.plant_wear, 3),
        )
        return True

    # --- PHASE 7 deeper: the staged production chain (production.py) -------
    # Five plant actions: refine_ore, smelt_materials, fabricate_part,
    # repair_panels, reseal_tank. All owner-gated (VON_PROD_CHAIN); all
    # mass-conserving; the rate is power-paced at the LOCAL flux; the wear
    # lands on the ONE plant ledger (quality.py).

    def _chain_flux(self, ship: Ship) -> float:
        """Local solar flux of the craft's current station (1361 x L / a^2).

        ENV-1 (TZ-SIM-DEEPENING §7, gate VON_ENV_STOCH): a ship STATIONED at
        a planet (LANDED / ORBITING) sees the planet's WEATHER -- a dust
        storm dims the insolation, so the production-chain pacing and the
        Э8 burn supply honestly sag. TRANSIT ships carry no local weather.
        Gate closed: no ledger exists and this is the exact legacy formula
        (byte-identical, witness-pinned).
        """
        from vnp_sim.engineering.fleet_design import local_flux_w_m2

        planet = self.planet(ship.planet_id)
        star = self.stars.get(planet.star_id)
        flux = local_flux_w_m2(
            star.luminosity_solar if star else 1.0, planet.a_au
        )
        if getattr(ship, "state", "") == "TRANSIT":
            return flux
        from vnp_sim.world import weather as weather_mod

        if not weather_mod.ENV_STOCH:
            return flux
        w = self._env_ledger(ship.planet_id).at(self.tick // weather_mod.SOL_TICKS)
        return flux * w.flux_mult

    def _env_ledger(self, planet_id: str):
        """The sim-cached weather ledger of a planet (ENV-1; gate-aware).

        Lives in the UNIVERSE layer on purpose: the local year derives from
        the planet's orbital period (catalog.kepler_period_years) -- a
        world-layer import of vnp_sim.universe would violate the P1 layer
        contract. Gate closed: the caller never reaches this helper.

        N26 (TZ-UNIVERSE-REALISM): the ledger carries the body's own hazard
        PROFILE (atmosphere class / composition / pressure -- the same facts
        get_surface passes the surface world), so the fleet's chain-flux
        weather and the surface units' weather are the SAME physical ledger
        of the SAME body: a 92-bar CO2 deck dims the flux permanently here
        too, not only on the ground. A body without a measured composition
        (every legacy world) passes the historical martian-analog shape.
        """
        from vnp_sim.universe.catalog import kepler_period_years
        from vnp_sim.world import weather as weather_mod

        cache = getattr(self, "_env_weather", None)
        if cache is None:
            cache = self._env_weather = {}
        led = cache.get(planet_id)
        if led is None:
            planet = self.planet(planet_id)
            star = self.stars.get(planet.star_id)
            years = kepler_period_years(
                planet.a_au, star.mass_solar if star else 1.0
            )
            led = weather_mod.WeatherLedger(
                self.seed,
                planet_id,
                years * 365.25,
                atmosphere=(
                    planet.atmosphere
                    if planet.atmosphere_composition != ""
                    else None
                ),
                composition=planet.atmosphere_composition,
                pressure_bar=planet.surface_pressure_bar,
            )
            cache[planet_id] = led
        return led

    def refine_ore(self, ship_id: str, kg: float | None = None) -> bool:
        """PHASE 7 deeper (production.py, owner-gated PROD_CHAIN): HOLD ORE
        -> REFINED FEEDSTOCK at the crust's purity; the slag goes overboard.

        One power-paced batch per call (the furnace budget that accrued
        since the last chain work -- the p-smelter and this line share the
        plant's wear ledger but run on separate time budgets). Refusals:
        prod_chain_off, not_in_orbit, nothing_to_refine, plant_busy.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.production import (
            PROD_CHAIN,
            REFINE_J_PER_KG,
            REFINED_PURITY,
            chain_budget_kg,
            ensure_stocks,
            refine_split,
        )
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        stocks = ensure_stocks(ship)
        ore = float(stocks.get("ore", 0.0))
        if ore <= 1e-9:
            return self._fail(ship, "nothing_to_refine")
        budget = chain_budget_kg(ship, self.tick, REFINE_J_PER_KG, self._chain_flux(ship))
        if budget <= 1e-9:
            return self._fail(ship, "plant_busy")
        want = budget if kg is None else min(float(kg), budget)
        batch = min(want, ore)
        if batch <= 1e-9:
            return self._fail(ship, "nothing_to_refine")
        try:
            from vnp_sim.engineering.quality import geology_purity

            crust = geology_purity(self.planet(ship.planet_id).geology)
        except KeyError:
            # M2 (night 23): a build site missing from the catalog is not a
            # legal state -- refuse honestly. The old blanket except priced
            # the batch at a FORGED purity 1.0 and hid real model errors
            # (the silent-swallow class, LESSONS §8).
            return self._fail(ship, "invalid_target")
        # Yield = the crust's own usable fraction (a young crust refines
        # richer); the FEED itself comes out at REFINED_PURITY -- that is
        # what the yield loss physically bought.
        yield_frac = crust
        feed, slag = refine_split(batch, yield_frac)
        # GEO-6 (night 64, gated): the drawn share's COMPOSITION books
        # move ore -> feedstock (gangue-first on the yield loss -- the
        # legacy mass split is untouched; a no-op without a book).
        from vnp_sim.engineering.refinery import refine_move_contained

        refine_move_contained(ship, batch, ore, yield_frac)
        stocks["ore"] = ore - batch
        stocks["feedstock"] = float(stocks.get("feedstock", 0.0)) + feed
        ship.hold_kg = max(0.0, ship.hold_kg - slag)
        ship.plant_wear = min(1.0, ship.plant_wear + batch * SMELTER_WEAR_PER_KG)
        # V-9 fix (session 10): the reactor banks the SAME elapsed the budget
        # paced with -- which is the OLD chain_tick. The stamp must land
        # AFTER the banking (the 3-R single-energy-bookkeeping invariant).
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (TZ-SIM-DEEPENING §18): the new accrual window starts clean
        # -- the previous window's burn draw is funded.
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("refine")  # PHASE 10-3 item 2: proven practice
        self._emit(
            "ORE_REFINED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            ore_kg=round(batch, 1),
            feed_kg=round(feed, 1),
            slag_kg=round(slag, 1),
            purity=round(REFINED_PURITY, 3),
            wear=round(ship.plant_wear, 4),
        )
        return True

    def smelt_materials(self, ship_id: str, material: str, kg: float | None = None) -> bool:
        """PHASE 7 deeper: one SELECTIVE extraction pass over the feedstock.

        Produces the target material at its crustal fraction; the tailings
        (the other refined oxides) RETURN to the feedstock stock, only the
        fused slag (2% of the pass) leaves the ship. Refusals: prod_chain_off,
        not_in_orbit, unknown_material, non_producible (polymers), no_feeds­tock,
        plant_busy.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.production import (
            CRUST_FRACTION,
            NON_PRODUCIBLE,
            PROD_CHAIN,
            SMELT_E_J_PER_KG,
            chain_budget_kg,
            ensure_stocks,
            smelt_pass,
        )
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if material in NON_PRODUCIBLE or material not in SMELT_E_J_PER_KG:
            return self._fail(ship, "unknown_material")
        stocks = ensure_stocks(ship)
        feed = float(stocks.get("feedstock", 0.0))
        if feed <= 1e-9:
            return self._fail(ship, "no_feedstock")
        budget = chain_budget_kg(
            ship, self.tick, SMELT_E_J_PER_KG[material], self._chain_flux(ship)
        )
        if budget <= 1e-9:
            return self._fail(ship, "plant_busy")
        want = budget if kg is None else min(float(kg), budget)
        # GEO-6 (night 64, gated): the typed seam -- the pass's realized
        # fraction is the PILE'S OWN (booked content + the crust fallback
        # on the unbooked share, refinery.smelt_mix), never the flat
        # table; the want caps at what the pile physically carries. Gate
        # closed: the historical smelt_pass verbatim (frac=None).
        from vnp_sim.engineering.refinery import books_active, smelt_books, smelt_mix

        _frac_eff = None
        if books_active():
            _frac_eff, _cap_kg = smelt_mix(
                ship, feed, material, CRUST_FRACTION[material]
            )
            want = min(want, max(0.0, _cap_kg))
        produced, slag, tailings = smelt_pass(feed, material, want, frac=_frac_eff)
        if produced <= 1e-9:
            return self._fail(ship, "no_feedstock")
        feed_used = produced / (
            CRUST_FRACTION[material] if _frac_eff is None else _frac_eff
        )
        # GEO-12 slice 2 (TZ 62.7, gated): a TYPED pass books its
        # returned tails as a per-heap TailingsBook and routes the mass
        # to the TAILINGS POND -- never back to the feedstock line (the
        # re-mill is the pond's own campaign; the drawn share's books
        # LEAVE the live feedstock book with the heap, the per-heap book
        # is the one authority). The heap lands EXACTLY on the pass's
        # returned tailings mass (book_from_smelt's balance guarantees
        # it; the fused clinker books inside the heap's gangue -- the
        # documented slice-1 convention). An untyped pass (no drawn
        # rows) keeps the historical return VERBATIM -- slice 1's
        # honest degradation: the re-mill refuses such heaps anyway.
        _books_on = books_active()
        _heap_book = None
        _pond = False
        if _books_on:
            from vnp_sim.engineering import tailings as _tl
            from vnp_sim.engineering.refinery import b2o3_consumed_kg

            _fbook = getattr(ship, "feed_contained_kg", None) or {}
            _d = min(1.0, feed_used / feed) if feed > 0.0 else 0.0
            _drawn = {
                str(m): float(v) * _d
                for m, v in sorted(_fbook.items())
                if float(v) * _d > 0.0
            }
            if material == "Glass-borosilicate" and _drawn:
                # TZ 62.9: the drawn B2O3 FLUX share rides the glass
                # product OUT of the drawn book (the heap never claims
                # boron that left in the melt).
                _flux_used = b2o3_consumed_kg(_fbook, _d, produced)
                if _flux_used > 0.0:
                    _left = _drawn.get("B2O3-flux", 0.0) - _flux_used
                    if _left > 1e-12:
                        _drawn["B2O3-flux"] = _left
                    else:
                        _drawn.pop("B2O3-flux", None)
            _frac_heap = (
                float(_frac_eff) if _frac_eff is not None
                else float(CRUST_FRACTION[material])
            )
            _heap_book = _tl.book_from_smelt(
                feed_used - slag, produced, _drawn, _frac_heap, 0.0,
                f"{ship_id}:{self.tick}:{material}", self.tick,
                material=material,
            )
            _pond = bool(_drawn)
        smelt_books(
            ship, feed, feed_used, produced, material, slag,
            to_tailings_pond=_pond,
        )
        _heap_id = ""
        if _pond:
            from vnp_sim.engineering.production import store_tailings_heap

            _heap_id = store_tailings_heap(ship, _heap_book.to_dict())
            stocks["feedstock"] = feed - feed_used
            stocks["tailings"] = (
                max(0.0, float(stocks.get("tailings", 0.0))) + tailings
            )
        else:
            stocks["feedstock"] = feed - feed_used + tailings
        stocks.setdefault("materials", {})[material] = (
            float(stocks["materials"].get(material, 0.0)) + produced
        )
        # MFG-1 (night 75, TZ-MANUFACTURING-SYSTEM section 5.2/5.3): the
        # produced mass becomes a material BATCH -- its own provenance
        # record with the drawn share's DEPOSIT origin, the booked
        # product mass and the honest realized purity. Gate closed: no
        # key is ever created (the anonymous pool stays the only truth,
        # byte-identical). The batches ride chain_stocks (a provenance
        # VIEW of the materials mass -- never a second mass ledger; the
        # invariant sum(batch masses) <= materials[material] is pinned).
        _batch_id = ""
        if books_active():
            from vnp_sim.engineering import matbatch as _mb

            _fdep = getattr(ship, "feed_dep_kg", None) or {}
            _dd2 = min(1.0, feed_used / feed) if feed > 0.0 else 0.0
            _drawn_dep = {
                _d0: v * _dd2
                for _d0, v in sorted(_fdep.items())
                if v * _dd2 > 0.0
            }
            if _drawn_dep:
                for _d0, v in _drawn_dep.items():
                    _fdep[_d0] = max(0.0, _fdep.get(_d0, 0.0) - v)
                for _d0 in [k for k, v in _fdep.items() if v <= 1e-12]:
                    _fdep.pop(_d0, None)
                ship.feed_dep_kg = _fdep
            _fbk = getattr(ship, "feed_contained_kg", None) or {}
            # the drawn product's booked share: the PRE-DRAIN book's drawn
            # row (smelt_books above already took the product's booked
            # contribution OUT of the live book -- the drawn dict computed
            # before it is the one authority)
            _prod_booked = min(
                max(0.0, float(_drawn.get(material, 0.0))), produced
            )
            _purity = (
                max(0.0, min(1.0, _prod_booked / produced))
                if produced > 0.0 else 0.0
            )
            _store = stocks.setdefault("mat_batches", [])
            _seq = sum(1 for b in _store if b.get("material") == material)
            _batch = _mb.create_batch(
                bid=_mb.next_bid(ship_id, self.tick, material, _seq),
                material=material,
                mass_kg=produced,
                planet_id=ship.planet_id,
                deposits=_drawn_dep,
                booked_product_kg=_prod_booked,
                purity=_purity,
                purity_class=(
                    "realized-book-B" if _prod_booked > 0.0 else "proxy-crust-C"
                ),
                phase="bulk-ingot",
                # the ATTESTED stages only: the dep rows attest the mined
                # parcels and the depot draw, the verb attests itself; the
                # intermediate op (refine vs beneficiate) is not carried
                # per-kg by the feed book yet -- the registered boundary
                # (the process graph is MFG-2's slice).
                route=["mined-parcel", "depot-draw", "smelt"],
                tick=self.tick,
            )
            _store.append(_batch)
            _mb.consolidate(
                _store, material,
                bid=_mb.next_bid(ship_id, self.tick, material, _seq + 1),
                tick=self.tick,
            )
            _batch_id = str(_batch.get("bid", ""))
        ship.hold_kg = max(0.0, ship.hold_kg - slag)
        ship.plant_wear = min(1.0, ship.plant_wear + feed_used * SMELTER_WEAR_PER_KG)
        # V-9 fix (see refine_ore): bank BEFORE the stamp.
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (§18): the new window starts clean (one bookkeeping).
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("smelt")  # PHASE 10-3 item 2: proven practice
        _payload = {
            "ship_id": ship_id,
            "planet_id": ship.planet_id,
            "material": material,
            "produced_kg": round(produced, 1),
            "feed_used_kg": round(feed_used, 1),
            "tailings_kg": round(tailings, 1),
            "slag_kg": round(slag, 1),
            "wear": round(ship.plant_wear, 4),
        }
        if books_active() and _frac_eff is not None:
            # GEO-6 additive: the plant's realized mix fraction (a
            # post-processing fact -- what the drawn feed actually
            # carried; never the ground's hidden truth).
            _payload["mix_frac"] = round(_frac_eff, 4)
        if _pond and _heap_book is not None:
            # GEO-12 slice 2 additive: the pass's TAILINGS BOOK (the
            # per-heap record of what the pond received -- JSON-safe;
            # consumers tolerate the key's absence: every pre-slice
            # payload loads unchanged, the backward-compatible rule).
            _payload["tailings_heap_id"] = _heap_id
            _payload["tailings_book"] = _heap_book.to_dict()
        if books_active() and _batch_id:
            # MFG-1 additive: the batch's identity, the drawn share's
            # deposit provenance and the honest realized purity (the
            # booked product share of the produced mass). JSON-safe;
            # consumers tolerate the keys' absence (the
            # backward-compatible rule).
            _payload["batch_id"] = _batch_id
            _payload["batch_purity"] = round(_purity, 4)
            if _drawn_dep:
                _payload["batch_deposits"] = {
                    str(d): round(v, 3) for d, v in sorted(_drawn_dep.items())
                }
        self._emit("MATERIALS_SMELTED", **_payload)
        return True

    def beneficiate_ore(
        self, ship_id: str, method: str | None = None, kg: float | None = None
    ) -> bool:
        """GEO-12 slice 3 (TZ PART XX 62.4): the RUNTIME BENEFICIATION
        campaign -- one typed depot batch -> CONCENTRATE + a TAILINGS HEAP.

        The mine -> beneficiate -> load_concentrate wiring the slice-2
        library awaited: the verb draws a batch from the BASE DEPOT (the
        parcels' provenance book names the typed body every kilogram came
        from; ``ore_deposits.parcel_carrier_rows`` re-derives the
        per-carrier rows from that body's own truth -- the CarrierSlice
        contract, stoichiometry world-side), runs the physical-separation
        circuit (``beneficiation.beneficiation_plan`` /
        ``apply_beneficiation`` -- the method EXPLICIT or the honest
        auto-pick: every applicable method planned, the winner by
        recovered content, ties by energy then the method order; NEVER a
        universal coefficient), funds the process water from the depot's
        FREE parcel moisture (the ISRU precedent's books; the structural
        share never moves), pays the plant's energy window / wear / the
        reactor banking exactly like refine_ore, files the heap into the
        TAILINGS POND (the night-67 store -- re-millable by
        ``reprocess_tailings``), and loads the concentrate through
        ``load_concentrate`` into the EXISTING smelt seam (the books ride;
        the smelt reads the pile's own carrying, never the crust
        fallback). The dried vapor of the DRY route is a booked
        off-stream (vented, the slag precedent).

        Refusals: prod_chain_off, not_landed, books_off,
        nothing_to_beneficiate, 'untyped batch refuses beneficiation'
        (a legacy/foreign draw with no provenance -- the honest refusal
        the TZ demands, never a crust-fallback smelt of untyped rock),
        the plan's own refusal names (unknown_method, carrier_not_amenable,
        no_amenable_content, no_reagent_circuit), no_water, plant_busy,
        hold_full. Gates closed: the verb refuses ``books_off`` before
        one book moves -- the default corpus is byte-identical.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering import beneficiation as bf
        from vnp_sim.engineering import reagents as rg
        from vnp_sim.engineering.production import (
            PROD_CHAIN,
            chain_budget_kg,
            ensure_stocks,
            store_tailings_heap,
        )
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG
        from vnp_sim.engineering.refinery import books_active
        from vnp_sim.world import ore_deposits as _od

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        if not books_active():
            # the circuit is a TYPED-books consumer by construction: the
            # carrier rows, the parcel water classes and the concentrate
            # books all ride the typed seams; a closed gate leaves the
            # verb refusing before one book moves (the reprocess rule).
            return self._fail(ship, "books_off")
        surface = self.get_surface(ship.planet_id)
        depot_ore = sum(
            sum(tbl.values()) for tbl in surface.stored_parcel_dep_kg.values()
        )
        if depot_ore <= 1e-9:
            return self._fail(ship, "nothing_to_beneficiate")
        space = ship.hold_cap_kg - ship.hold_kg
        if space <= 1e-9:
            return self._fail(ship, "hold_full")
        want = depot_ore if kg is None else min(float(kg), depot_ore)
        batch = min(want, space)
        if batch <= 1e-9 or surface.draw_depot(batch) <= 1e-9:
            return self._fail(ship, "nothing_to_beneficiate")

        def _refund(reason: str) -> bool:
            surface.put_depot_exact()
            return self._fail(ship, reason)

        def _rows_and_water():
            """The CURRENT draw's carrier rows + water companions (the
            draw's own books; re-read after any partial return)."""
            dep_draw = getattr(surface, "_last_draw_dep", None) or {}
            book_draw = getattr(surface, "_last_draw_book", None) or {}
            struct_draw = getattr(surface, "_last_draw_struct", None) or {}
            parcel = sum(sum(t.values()) for t in dep_draw.values())
            water = sum(w for _, w in book_draw.values())
            struct = sum(struct_draw.values())
            merged: dict[str, list] = {}
            for kind in sorted(dep_draw):
                for did in sorted(dep_draw[kind]):
                    dep = surface._typed_index.get(did)
                    if dep is None:
                        # a provenance row naming no attached body: the
                        # typed truth detached (gate flip mid-run) --
                        # the honest refusal, never invented carriers.
                        return None, 0.0, 0.0, 0.0
                    rows = _od.parcel_carrier_rows(
                        dep, float(dep_draw[kind][did])
                    )
                    for pid, ore_kg, content in rows:
                        row = merged.setdefault(pid, [0.0, {}])
                        row[0] += ore_kg
                        for m, v in content.items():
                            row[1][m] = row[1].get(m, 0.0) + v
            carriers = tuple(
                bf.CarrierSlice(pid, row[0], dict(row[1]))
                for pid, row in sorted(merged.items())
                if row[0] > 0.0
            )
            return carriers, parcel, water, struct

        carriers, drawn, water_kg, struct_kg = _rows_and_water()
        # every kilogram of the drawn batch must name a typed body (a
        # legacy/foreign share in the draw is the honest refusal -- the
        # circuit never runs on untyped rock).
        if carriers is None or drawn < sum(
            getattr(surface, "_last_draw", {}).values()
        ) - 1e-6:
            return _refund("untyped batch refuses beneficiation")
        if drawn <= 1e-9 or not carriers:
            return _refund("no_amenable_content")

        # GEO-12 slice 4 (TZ 62.4): the LEACH route's own gate -- the
        # plant's CURRENT acid mass (the tank row is the one authority;
        # an empty tank keeps the registered no_reagent_circuit verdict
        # whatever the carriers carry, and the auto-pick then skips the
        # method exactly as before -- the honest differential).
        _acid_kg = rg.acid_mass_kg(ship)

        def _plan_for(parcel: float, meth: str) -> bf.BeneficiationPlan:
            if parcel >= drawn - 1e-12:
                rows, wfree, wstruct = carriers, water_kg, struct_kg
            else:
                f = parcel / drawn
                rows = tuple(
                    bf.CarrierSlice(
                        c.phase, c.ore_kg * f,
                        {m: v * f for m, v in c.content.items()},
                    ) for c in carriers
                )
                wfree, wstruct = water_kg * f, struct_kg * f
            return bf.beneficiation_plan(
                parcel, rows, meth,
                parcel_water_free_kg=wfree,
                parcel_water_struct_kg=wstruct,
                temp_c=surface.temperature_c,
                acid_available_kg=_acid_kg,
            )

        # the method: EXPLICIT, or the honest auto-pick over the plan
        # table (the best recovered content; ties by energy, then order).
        if method is not None:
            plan = _plan_for(drawn, str(method))
            if not plan.applicable:
                return _refund(plan.refusal)
        else:
            best: bf.BeneficiationPlan | None = None
            best_key: tuple | None = None
            for i, meth in enumerate(bf.METHODS):
                cand = _plan_for(drawn, meth)
                if not cand.applicable:
                    continue
                key = (
                    -sum(cand.concentrate_content.values()),
                    cand.energy_j,
                    i,
                )
                if best_key is None or key < best_key:
                    best, best_key = cand, key
            if best is None:
                return _refund("carrier_not_amenable")
            plan = best
        # the power window paces the batch (the plan's own energy per kg;
        # the excess draw returns with its books and the remainder
        # re-plans -- the ISRU put_depot_part precedent).
        j_per_kg = plan.energy_j / drawn
        budget = chain_budget_kg(ship, self.tick, j_per_kg, self._chain_flux(ship))
        if budget <= 1e-9:
            return _refund("plant_busy")
        if budget + 1e-9 < drawn:
            back = surface.put_depot_part(drawn - budget)
            if back <= 1e-9:
                return _refund("plant_busy")
            carriers, drawn, water_kg, struct_kg = _rows_and_water()
            if not carriers or drawn <= 1e-9:
                return _refund("nothing_to_beneficiate")
            plan = _plan_for(drawn, plan.method)
            if not plan.applicable:
                return _refund(plan.refusal)
        # the process water: the depot's FREE parcel moisture funds the
        # demand (the ISRU precedent's books); the heap books it.
        avail = surface.free_depot_water_kg()
        if plan.water_demand_kg > avail + 1e-9:
            return _refund("no_water")
        if plan.water_demand_kg > 0.0:
            surface.draw_depot_water(plan.water_demand_kg)
        # execute: the concentrate out, the heap left behind (the TZ
        # 62.6 balance closes inside apply_beneficiation or RAISES).
        try:
            outcome = bf.apply_beneficiation(
                plan,
                heap_id=f"{ship_id}:{self.tick}:{plan.method}",
                tick=self.tick,
                source_id=f"{ship_id}:{self.tick}",
                water_available_kg=plan.water_demand_kg,
            )
        except ValueError as exc:
            return _refund(f"beneficiation_refused: {exc}")
        # the concentrate boards the ship through the EXISTING smelt seam
        # (load_concentrate owns the books; the caller owns the hold
        # ledger -- the concentrate's mass enters the hold here).
        if not bf.load_concentrate(ship, outcome.concentrate):
            return _refund("books_off")
        # GEO-12 slice 4 (TZ 62.6): the LEACH route's acid DEBIT -- the
        # reagent row leaves the tank (the campaign consumed it into the
        # spent solution that rides the heap). The plan already gated the
        # demand against this same tank row, so the debit cannot over-draw
        # (the tank row is the one authority; the stocks partition mirrors
        # it, the tailings-store rule).
        if plan.acid_demand_kg > 0.0:
            rg.acid_withdraw(
                ship,
                plan.acid_demand_kg,
                self.tick,
                campaign=f"{ship_id}:{self.tick}",
            )
        stocks = ensure_stocks(ship)
        if plan.acid_demand_kg > 0.0:
            stocks.setdefault("reagents", {})[rg.ACID_KEY] = rg.acid_mass_kg(
                ship
            )
        ship.hold_kg += outcome.concentrate.mass_kg
        # the heap files into the pond; the partition IS the store. A
        # LEACH campaign's heap carries the SPENT ACID's mass -- acid that
        # was already aboard -- so the hold gains the heap MINUS the acid
        # it absorbed (the reagent mass never double-counts).
        heap_id = store_tailings_heap(ship, outcome.tailings.to_dict())
        stocks["tailings"] = (
            max(0.0, float(stocks.get("tailings", 0.0)))
            + outcome.tailings.tailings_kg
        )
        ship.hold_kg += outcome.tailings.tailings_kg - plan.acid_demand_kg
        # the drawn mass left the surface: the concentrate and the heap
        # boarded the ship, the DRY route's vapor / the LEACH route's
        # calcination steam vented at the plant (the booked off-stream,
        # the slag precedent -- it never boards, but it DID leave the
        # surface's tracked mass). The 17.1 ledger closes exactly: for
        # the physical methods conc + heap + vapor == parcel + process
        # water; for the LEACH route conc + heap + steam - acid == parcel
        # + water (the acid came from the ship's own tank, and its mass
        # rides the heap home -- never a second surface export).
        surface.export_mass(
            outcome.concentrate.mass_kg
            + outcome.tailings.tailings_kg
            + plan.dried_vapor_kg
            - plan.acid_demand_kg
        )
        ship.plant_wear = min(
            1.0, ship.plant_wear + plan.parcel_kg * SMELTER_WEAR_PER_KG
        )
        # V-9 fix (see refine_ore): bank BEFORE the stamp.
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (TZ-SIM-DEEPENING §18): the new window starts clean.
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("beneficiate")  # the proven-practice ledger
        self._emit(
            "ORE_BENEFICIATED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            method=plan.method,
            parcel_kg=round(plan.parcel_kg, 1),
            concentrate_kg=round(outcome.concentrate.mass_kg, 1),
            concentrate_grade_wt=round(outcome.concentrate.grade_wt, 4),
            concentrate_content_kg={
                m: round(v, 3)
                for m, v in sorted(outcome.concentrate.content.items())
            },
            tailings_kg=round(outcome.tailings.tailings_kg, 1),
            tailings_heap_id=heap_id,
            tailings_book=outcome.tailings.to_dict(),
            energy_j=round(plan.energy_j, 1),
            grind_energy_j=round(plan.grind_energy_j, 1),
            sep_energy_j=round(plan.sep_energy_j, 1),
            drying_energy_j=round(plan.drying_energy_j, 1),
            water_demand_kg=round(plan.water_demand_kg, 1),
            dried_vapor_kg=round(plan.dried_vapor_kg, 1),
            wear=round(ship.plant_wear, 4),
            # GEO-12 slice 4 additive: the LEACH route's reagent row -- the
            # acid the campaign consumed (the tank's debit) + the tank row
            # it left; consumers tolerate the keys' absence (the
            # backward-compatible rule, every pre-slice payload loads).
            acid_consumed_kg=round(plan.acid_demand_kg, 3),
            acid_tank=rg.acid_book(ship).to_dict(),
        )
        return True

    def produce_reagent(self, ship_id: str, kg: float | None = None) -> bool:
        """GEO-12 slice 4 (TZ PART XX 62.5/62.6): the ACID PLANT -- one
        sulfide parcel -> the H2SO4 reagent BOOK + the Fe2O3 slag heap +
        the H2 vent (the circuit behind the leaching seam).

        The refine_ore-shaped verb the pure roast library awaited: it
        draws a provenanced batch from the BASE DEPOT (the same
        ``draw_depot`` discipline; the carrier rows re-derived from the
        provenance book's typed bodies), roasts the parcel's
        PYRITE/TROILITE rows (``reagents.roast_plan`` -- chalcopyrite
        refuses honestly: its roast would slag its copper; the smelt
        route owns that carrier), electrolyzes the O2 out of the depot's
        FREE parcel moisture (the ISRU fund -- the S3 band prices it),
        books the acid into the plant's TANK (the AcidBook row -- JSON
        safe, additive; the stocks partition mirrors it), files the
        Fe2O3-slag heap into the TAILINGS POND, vents the H2 co-product
        with an additive counter (the o2_vented precedent -- no capture
        stage in the acid plant; the staged LH2 line is the future
        consumer seam), and pays the plant's energy window / wear / the
        reactor banking exactly like refine_ore. The TZ 62.6 balance
        closes inside ``apply_roast`` (parcel + water == acid + slag
        heap + H2 vent, to 1e-9 or RAISES); the surface's 17.1 identity
        stays exact through the export.

        Refusals (each ATOMIC -- every draw refunded with its books):
        prod_chain_off, not_landed, books_off, nothing_to_roast,
        'untyped batch refuses the acid plant', no_roastable_sulfide,
        no_water, plant_busy, hold_full.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering import beneficiation as bf
        from vnp_sim.engineering import reagents as rg
        from vnp_sim.engineering.production import (
            PROD_CHAIN,
            chain_budget_kg,
            ensure_stocks,
            store_tailings_heap,
        )
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG
        from vnp_sim.engineering.refinery import books_active
        from vnp_sim.world import ore_deposits as _od

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        if not books_active():
            # the acid plant is a TYPED-books consumer by construction:
            # the parcel provenance, the acid book and the slag heap all
            # ride the typed seams; a closed gate leaves the verb
            # refusing before one book moves (the beneficiate rule).
            return self._fail(ship, "books_off")
        surface = self.get_surface(ship.planet_id)
        depot_ore = sum(
            sum(tbl.values()) for tbl in surface.stored_parcel_dep_kg.values()
        )
        if depot_ore <= 1e-9:
            return self._fail(ship, "nothing_to_roast")
        space = ship.hold_cap_kg - ship.hold_kg
        if space <= 1e-9:
            return self._fail(ship, "hold_full")
        want = depot_ore if kg is None else min(float(kg), depot_ore)
        batch = min(want, space)
        if batch <= 1e-9 or surface.draw_depot(batch) <= 1e-9:
            return self._fail(ship, "nothing_to_roast")

        def _refund(reason: str) -> bool:
            surface.put_depot_exact()
            return self._fail(ship, reason)

        def _rows_and_water():
            """The CURRENT draw's carrier rows + water companions (the
            draw's own books; re-read after any partial return)."""
            dep_draw = getattr(surface, "_last_draw_dep", None) or {}
            book_draw = getattr(surface, "_last_draw_book", None) or {}
            parcel = sum(sum(t.values()) for t in dep_draw.values())
            water = sum(w for _, w in book_draw.values())
            merged: dict[str, list] = {}
            for kind in sorted(dep_draw):
                for did in sorted(dep_draw[kind]):
                    dep = surface._typed_index.get(did)
                    if dep is None:
                        # a provenance row naming no attached body: the
                        # typed truth detached -- the honest refusal.
                        return None, 0.0, 0.0
                    rows = _od.parcel_carrier_rows(
                        dep, float(dep_draw[kind][did])
                    )
                    for pid, ore_kg, content in rows:
                        row = merged.setdefault(pid, [0.0, {}])
                        row[0] += ore_kg
                        for m, v in content.items():
                            row[1][m] = row[1].get(m, 0.0) + v
            carriers = tuple(
                bf.CarrierSlice(pid, row[0], dict(row[1]))
                for pid, row in sorted(merged.items())
                if row[0] > 0.0
            )
            return carriers, parcel, water

        carriers, drawn, water_kg = _rows_and_water()
        # every kilogram of the drawn batch must name a typed body (the
        # beneficiate discipline: the plant never runs on untyped rock).
        if carriers is None or drawn < sum(
            getattr(surface, "_last_draw", {}).values()
        ) - 1e-6:
            return _refund("untyped batch refuses the acid plant")
        if drawn <= 1e-9 or not carriers:
            return _refund("no_roastable_sulfide")

        def _plan_for(parcel: float) -> rg.RoastPlan:
            if parcel >= drawn - 1e-12:
                rows, water = carriers, water_kg
            else:
                f = parcel / drawn
                rows = tuple(
                    bf.CarrierSlice(
                        c.phase, c.ore_kg * f,
                        {m: v * f for m, v in c.content.items()},
                    ) for c in carriers
                )
                water = water_kg * f
            return rg.roast_plan(parcel, rows, parcel_water_kg=water)

        plan = _plan_for(drawn)
        if not plan.applicable:
            return _refund(plan.refusal)
        # the process water (the contact step + the electrolysis feed)
        # draws from the depot's FREE parcel moisture (the ISRU fund).
        avail = surface.free_depot_water_kg()
        if plan.water_demand_kg > avail + 1e-9:
            return _refund("no_water")
        # the power window paces the batch (the plan's own energy per kg;
        # the excess draw returns with its books -- the beneficiate rule).
        j_per_kg = plan.energy_j / drawn
        budget = chain_budget_kg(ship, self.tick, j_per_kg, self._chain_flux(ship))
        if budget <= 1e-9:
            return _refund("plant_busy")
        if budget + 1e-9 < drawn:
            back = surface.put_depot_part(drawn - budget)
            if back <= 1e-9:
                return _refund("plant_busy")
            carriers, drawn, water_kg = _rows_and_water()
            if not carriers or drawn <= 1e-9:
                return _refund("nothing_to_roast")
            plan = _plan_for(drawn)
            if not plan.applicable:
                return _refund(plan.refusal)
        # execute: the acid out, the slag heap left (the TZ 62.6 balance
        # closes inside apply_roast or RAISES -- the water draw follows:
        # a raising plan never drinks the fund).
        try:
            outcome = rg.apply_roast(
                plan,
                heap_id=f"{ship_id}:{self.tick}:roast",
                tick=self.tick,
                source_id=f"{ship_id}:{self.tick}",
            )
        except ValueError as exc:
            return _refund(f"roast_refused: {exc}")
        if plan.water_demand_kg > 0.0:
            surface.draw_depot_water(plan.water_demand_kg)
        # the acid boards the TANK (the book; the stocks partition mirrors
        # the row -- the tailings-store one-ledger rule).
        rg.acid_deposit(
            ship, outcome.acid_kg, self.tick, campaign=f"{ship_id}:{self.tick}"
        )
        stocks = ensure_stocks(ship)
        stocks.setdefault("reagents", {})[rg.ACID_KEY] = rg.acid_mass_kg(ship)
        ship.hold_kg += outcome.acid_kg
        # the H2 co-product vents at the plant (the additive counter, the
        # o2_vented precedent -- a booked fact, never a silent discard).
        if outcome.h2_vented_kg > 0.0:
            ship.h2_vented_kg = (
                float(getattr(ship, "h2_vented_kg", 0.0) or 0.0)
                + outcome.h2_vented_kg
            )
        # the slag heap files into the pond; the partition IS the store
        heap_id = store_tailings_heap(ship, outcome.tailings.to_dict())
        stocks["tailings"] = (
            max(0.0, float(stocks.get("tailings", 0.0)))
            + outcome.tailings.tailings_kg
        )
        ship.hold_kg += outcome.tailings.tailings_kg
        # the drawn mass left the surface: the acid and the heap boarded,
        # the H2 vented at the plant -- the 17.1 ledger closes exactly
        # (acid + heap + H2 == parcel + the drawn process water).
        surface.export_mass(
            outcome.acid_kg
            + outcome.tailings.tailings_kg
            + outcome.h2_vented_kg
        )
        ship.plant_wear = min(
            1.0, ship.plant_wear + plan.parcel_kg * SMELTER_WEAR_PER_KG
        )
        # V-9 fix (see refine_ore): bank BEFORE the stamp.
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (TZ-SIM-DEEPENING §18): the new window starts clean.
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("produce_reagent")  # the proven-practice ledger
        self._emit(
            "REAGENT_PRODUCED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            parcel_kg=round(plan.parcel_kg, 1),
            sulfide_kg=round(plan.sulfide_kg, 1),
            acid_kg=round(outcome.acid_kg, 1),
            fe2o3_slag_kg=round(outcome.fe2o3_kg, 1),
            o2_kg=round(plan.o2_kg, 1),
            h2_vented_kg=round(outcome.h2_vented_kg, 1),
            water_demand_kg=round(plan.water_demand_kg, 1),
            roast_energy_j=round(plan.roast_energy_j, 1),
            electro_energy_j=round(plan.electro_energy_j, 1),
            energy_j=round(plan.energy_j, 1),
            acid_tank=rg.acid_book(ship).to_dict(),
            tailings_heap_id=heap_id,
            tailings_book=outcome.tailings.to_dict(),
            wear=round(ship.plant_wear, 4),
        )
        return True

    def reprocess_tailings(self, ship_id: str, heap_id: str | None = None) -> bool:
        """GEO-12 slice 2 (TZ PART XX 62.7): the RE-MILL campaign -- one
        stored tailings heap -> product + a LEANER second heap.

        The heap books ride the smelt seam (a TYPED pass's tails route to
        the pond, never back to the line); this verb is their consumer --
        re-processing as its OWN process (``tailings.reprocess_plan``:
        the 0.003 regrade floor, the 1000 kg campaign floor, the
        routable target; the second-pass recovery shares sit STRICTLY
        below the first-pass route shares -- the easy grains are gone;
        the energy is the primary smelt band x the 2.0 regrind
        multiplier per kg of product). The product lands in the
        MATERIALS stock -- the SAME stock the smelt seam fills; the
        fused share (the production ledger's own 2%) leaves the ship;
        the LEANER second heap replaces the first in the pond (never
        zero -- the TZ forbids "everything vanished"). One campaign per
        call, the WHOLE heap (the batch floor is the plan's own gate).
        Refusals: prod_chain_off, not_in_orbit, books_off, no_tailings,
        heap_missing, nothing_reprocessable, tailings_consumed,
        plant_busy.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering import tailings as tl
        from vnp_sim.engineering.production import (
            PROD_CHAIN,
            chain_budget_kg,
            drop_tailings_heap,
            ensure_stocks,
            store_tailings_heap,
            tailings_store,
        )
        from vnp_sim.engineering.refinery import books_active

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if not books_active():
            # the heaps only ever book under the typed gates; a flipped-
            # off gate leaves the store dead data -- refuse honestly.
            return self._fail(ship, "books_off")
        store = tailings_store(ship)
        if not store:
            return self._fail(ship, "no_tailings")
        plan = None
        book = None
        chosen = str(heap_id) if heap_id is not None else None
        if chosen is not None:
            row = store.get(chosen)
            if row is None:
                return self._fail(ship, "heap_missing")
            book = tl.TailingsBook.from_dict(row)
            plan = tl.reprocess_plan(book)
        else:
            # the deterministic default: the first re-millable plan in
            # the store's id order (richest-first is the AI layer's
            # choice to make, not the verb's)
            for hid in sorted(store):
                cand = tl.TailingsBook.from_dict(store[hid])
                cand_plan = tl.reprocess_plan(cand)
                if cand_plan is not None:
                    book, plan, chosen = cand, cand_plan, hid
                    break
        if plan is None or book is None or chosen is None:
            return self._fail(ship, "nothing_reprocessable")
        stocks = ensure_stocks(ship)
        pond_kg = max(0.0, float(stocks.get("tailings", 0.0)))
        if pond_kg + 1e-9 < book.tailings_kg:
            # the pond no longer holds this heap's mass (a foreign draw
            # ate the partition) -- the record's campaign cannot run.
            return self._fail(ship, "tailings_consumed")
        # the regrind band over the ONE power window, priced per kg of
        # product exactly the way the plan energy books it
        budget = chain_budget_kg(
            ship,
            self.tick,
            plan.energy_kj * 1000.0 / max(plan.yield_kg, 1e-9),
            self._chain_flux(ship),
        )
        if budget + 1e-9 < plan.yield_kg:
            return self._fail(ship, "plant_busy")
        outcome = tl.apply_reprocess(book, plan)
        drop_tailings_heap(ship, chosen)
        new_id = store_tailings_heap(ship, outcome.tailings.to_dict())
        stocks["tailings"] = max(
            0.0,
            pond_kg - book.tailings_kg + outcome.tailings.tailings_kg,
        )
        stock_mats = stocks.setdefault("materials", {})
        stock_mats[plan.target_material] = (
            float(stock_mats.get(plan.target_material, 0.0))
            + outcome.produced_kg
        )
        ship.hold_kg = max(0.0, ship.hold_kg - outcome.fused_kg)
        ship.plant_wear = min(1.0, ship.plant_wear + plan.wear)
        # V-9 fix (see refine_ore): bank BEFORE the stamp.
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (§18): the new window starts clean (one bookkeeping).
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("reprocess")  # the proven-practice ledger
        # the through balance (TZ 62.6, pinned): heap_before == produced
        # + fused + heap_after, exact to the books' own 1e-9.
        self._emit(
            "TAILINGS_REPROCESSED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            heap_id=chosen,
            new_heap_id=new_id,
            material=plan.target_material,
            produced_kg=round(outcome.produced_kg, 1),
            fused_kg=round(outcome.fused_kg, 1),
            energy_kj=round(outcome.energy_kj, 1),
            time_min=round(outcome.time_min, 1),
            wear=round(ship.plant_wear, 4),
            grade_residual_wt=round(book.grade_residual_wt, 6),
            tailings_book=outcome.tailings.to_dict(),
        )
        return True

    def fabricate_part(self, ship_id: str, kind: str) -> bool:
        """PHASE 7 deeper: machine ONE named spare part (or an industrial
        rig) out of the separated materials.

        The materials mix is priced at the CURRENT production waste factor;
        the waste leaves the ship overboard. Energy of the whole print must
        fit the furnace budget accrued since the last chain work -- a big
        part needs the line to itself for a while (or more rigs). Kinds:
        drive_module (engine-family module), panel_set, seal_kit,
        electronics, smelter_rig (INSTALLS a parallel line, RIGS_MAX cap).
        The "electronics" kind IS the wafer line -- a DISCOVERABLE process
        (PHASE 10-3 item 3, TZ-SIM-DEEPENING §15): it refuses
        process_not_proven until the fleet proved fabricate >= PROC_CHAIN_MIN
        (mechanical prints accrue the same ledger). Refusals: prod_chain_off,
        not_in_orbit, unknown_part, process_not_proven, short_materials,
        plant_busy, rigs_max.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.production import (
            FAB_SPECS,
            PROD_CHAIN,
            REFINED_PURITY,
            RIGS_MAX,
            chain_budget_kg,
            consume_materials,
            electronics_proven,
            ensure_stocks,
            fab_energy_j,
            fab_needs,
            materials_available,
            part_mass,
        )
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG
        from vnp_sim.engineering.refinery import books_active

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if kind not in FAB_SPECS:
            return self._fail(ship, "unknown_part")
        # PHASE 10-3 item 3 (TZ-SIM-DEEPENING §15): the WAFER LINE (the
        # packaged-electronics process) is a DISCOVERABLE process -- it opens
        # only on PROVEN precision-fabrication practice (the fleet ledger
        # shows fabricate >= PROC_CHAIN_MIN; mechanical prints accrue the
        # same ledger). The refusal lands BEFORE any bookkeeping: no
        # materials move, no energy is budgeted, no wear accrues, nothing is
        # stamped -- the same gate-before-accounting order as recycle_scrap.
        # Every OTHER kind is NOT gated: consuming an EXISTING electronics
        # stock (panel_set/rig shares, panel repair) is inventory -- a fact,
        # not knowledge; the discoverable knowledge is the PRODUCTION
        # process (the V-1 scrap principle, §14 item 1).
        if kind == "electronics" and not electronics_proven(
            getattr(self, "chain_service_record", None)
        ):
            return self._fail(ship, "process_not_proven")
        if kind == "smelter_rig" and ship.chain_rigs >= RIGS_MAX:
            return self._fail(ship, "rigs_max")
        stocks = ensure_stocks(ship)
        from vnp_sim.engineering.probe import ENGINE_MODULE_KG

        mass = part_mass(
            kind,
            ship.dry_kg,
            engine_module_kg=ENGINE_MODULE_KG.get(ship.engine_name, 18_000.0),
            tank_kit_kg=self._tank_seal_kit_kg(ship),
        )
        if mass <= 1e-9:
            return self._fail(ship, "unknown_part")
        # Materials FIRST: a shortage is a definitive verdict (the bot can
        # go mine); the energy budget refusal (plant_busy) only means WAIT.
        # N31-C (C3-1, night 31): the whole take is now ATOMIC -- the old
        # code consumed the metals mix, THEN refused on short_electronics
        # or plant_busy and never refunded: the partitions invariant
        # (partitions_total == hold_kg) broke PERMANENTLY and the
        # materials vanished from every ledger (a silent mass leak on the
        # flagship PROD_CHAIN path -- every panel_set/rig attempt before
        # the wafer line is proven used to leak its whole metals share).
        # Same discipline as refine_ore/recycle_scrap: gate EVERYTHING
        # before accounting, then take.
        mix, electronics, waste, wear_delta = fab_needs(kind, mass, ship.plant_wear)
        if not materials_available(stocks, mix):
            return self._fail(ship, "short_materials")
        spares_tbl = stocks.setdefault("spares", {})
        if electronics > 1e-9:
            # Packaged electronics is a FABRICATED GOOD: consumed as-is from
            # the spares stock (the wafer line already paid its losses).
            if float(spares_tbl.get("electronics", 0.0)) + 1e-9 < electronics:
                return self._fail(ship, "short_electronics")
        budget = chain_budget_kg(
            ship, self.tick, fab_energy_j(kind, mass) / max(mass, 1e-9), self._chain_flux(ship)
        )
        if budget + 1e-9 < mass:
            return self._fail(ship, "plant_busy")
        # All gates passed: NOW take, exactly once, nothing can refuse below.
        assert consume_materials(stocks, mix)
        # MFG-1 (night 75, TZ 5.2/5.3): the consumed mass's BATCH ledger
        # drains with the same mix, FIFO -- the part's material
        # consumption is now a per-batch fact (the drawn batches'
        # identities and deposits ride the payload). Gate closed: the
        # ledger key never existed -- byte-identical. A ledger short of
        # the mix just runs dry (the unbooked share never had batch
        # identity -- the honest boundary, pinned).
        _fab_batches: list[str] = []
        _fab_deposits: dict[str, float] = {}
        if books_active():
            from vnp_sim.engineering import matbatch as _mb

            _store = stocks.setdefault("mat_batches", [])
            for _m, _need in sorted(mix.items()):
                if _need <= 1e-9:
                    continue
                _r = _mb.draw_batches(_store, _m, float(_need), tick=self.tick)
                _fab_batches.extend(_r.get("bids", []))
                for _d0, _kg in sorted(_r.get("deposits", {}).items()):
                    _fab_deposits[_d0] = _fab_deposits.get(_d0, 0.0) + float(_kg)
        if electronics > 1e-9:
            spares_tbl["electronics"] = float(spares_tbl.get("electronics", 0.0)) - electronics
        ship.hold_kg = max(0.0, ship.hold_kg - waste)
        ship.plant_wear = min(1.0, ship.plant_wear + wear_delta + mass * SMELTER_WEAR_PER_KG)
        # V-9 fix (see refine_ore): bank BEFORE the stamp.
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (§18): the new window starts clean (one bookkeeping).
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("fabricate")  # PHASE 10-3 item 2: proven practice
        ship.chain_spare_q[kind] = REFINED_PURITY
        if kind == "smelter_rig":
            ship.chain_rigs += 1
            self._emit(
                "RIG_INSTALLED",
                ship_id=ship_id,
                rig_no=ship.chain_rigs,
                mass_kg=round(mass, 1),
                waste_kg=round(waste, 1),
                wear=round(ship.plant_wear, 4),
                **(
                    {
                        "batches": _fab_batches,
                        **({
                            "batch_deposits": {
                                str(d): round(v, 3)
                                for d, v in sorted(_fab_deposits.items())
                            }
                        } if _fab_deposits else {})
                    }
                    if (books_active() and _fab_batches)
                    else {}
                ),
            )
            return True
        spares_tbl[kind] = float(spares_tbl.get(kind, 0.0)) + mass
        self._emit(
            "PART_FABRICATED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            kind=kind,
            mass_kg=round(mass, 1),
            waste_kg=round(waste, 1),
            wear=round(ship.plant_wear, 4),
            **(
                {
                    "batches": _fab_batches,
                    **({
                        "batch_deposits": {
                            str(d): round(v, 3)
                            for d, v in sorted(_fab_deposits.items())
                        }
                    } if _fab_deposits else {})
                }
                if (books_active() and _fab_batches)
                else {}
            ),
        )
        return True

    def recycle_scrap(
        self,
        ship_id: str,
        kg: float | None = None,
        material: str | None = None,
    ) -> bool:
        """PHASE 10-3 item 2 (TZ-SIM-DEEPENING §14): STRUCTURAL SCRAP ->
        REFINED FEEDSTOCK -- the recycling PROCESS, opened by proven
        practice (variant A of the program's stage 4: the fleet explores
        new combinations of the operations it already proved).

        Scrap skips mining and ore beneficiation (it is alloy, not rock):
        the prep pass costs RECYCLE_PREP_J_PER_KG (0.6 MJ/kg -- an order
        below the 2.5 MJ/kg ore path) and loses RECYCLE_LOSS_FRACTION
        (3 %: dross/oxidation, overboard -- the 9.2 ledger closes through
        the logged event). The output joins the FEEDSTOCK stock at
        REFINED_PURITY -- the same stock smelt_pass consumes. The price
        stays honestly CONSERVATIVE: the crustal-fraction dilution still
        applies to scrap-derived feedstock (the sim does not know the
        stage's material composition -- TZ-STAGE-OBJECTS gives it; an
        over-price, never an under-price).

        TZ-STAGE-OBJECTS slice 7 (§6.6 п.3): with `material` set the call
        is the PER-ALLOY REMELT of the typed alloy_scrap the designed
        recycle books -- alloy_scrap[m] -> materials[m] with NO crustal
        dilution (the batch IS that alloy, not rock; closing V-6 removes
        the over-price, never a discount), at the derived per-alloy
        remelt energy (remelt_prep_j_per_kg: the primary-energy ratio,
        floored at unity -- no alloy cheaper than today's number) and
        the same 3 % dross loss. The gate, the wear, the reactor banking
        and the ledger stamp are the SAME process class as the untyped
        path; the event is the additive ALLOY_REMELTED mirror.

        Refusals: prod_chain_off, not_in_orbit, process_not_proven,
        no_scrap (or nothing of THAT alloy), unknown_material (a
        non-catalog name), plant_busy.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.materials import LIBRARY
        from vnp_sim.engineering.production import (
            PROC_CHAIN_MIN,
            PROD_CHAIN,
            RECYCLE_LOSS_FRACTION,
            RECYCLE_PREP_J_PER_KG,
            chain_budget_kg,
            ensure_stocks,
            recycling_proven,
            remelt_prep_j_per_kg,
        )
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG
        from vnp_sim.engineering.refinery import books_active

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if not recycling_proven(getattr(self, "chain_service_record", None)):
            return self._fail(ship, "process_not_proven")
        stocks = ensure_stocks(ship)
        if material is not None:
            # Slice 7: the per-alloy remelt of the typed alloy scrap.
            if material not in LIBRARY:
                return self._fail(ship, "unknown_material")
            have = float(stocks.get("alloy_scrap", {}).get(material, 0.0))
            if have <= 1e-9:
                return self._fail(ship, "no_scrap")
            budget = chain_budget_kg(
                ship,
                self.tick,
                remelt_prep_j_per_kg(material),
                self._chain_flux(ship),
            )
            if budget <= 1e-9:
                return self._fail(ship, "plant_busy")
            want = budget if kg is None else min(float(kg), budget)
            batch = min(want, have)
            if batch <= 1e-9:
                return self._fail(ship, "no_scrap")
            produced = batch * (1.0 - RECYCLE_LOSS_FRACTION)
            loss = batch - produced
            stocks["alloy_scrap"][material] = have - batch
            mtl = stocks.setdefault("materials", {})
            mtl[material] = float(mtl.get(material, 0.0)) + produced
            # MFG-1 (night 75, TZ 5.2/5.3): the REMELT batch -- the same
            # material as a mined batch but a DIFFERENT origin (the TZ's
            # own rule: two batches of one material are never
            # automatically identical). Route 'scrap-remelt', NO deposit
            # rows (the alloy scrap's own origin book is the honest
            # registered gap -- the scrap table carries mass only), purity
            # 1.0 'remelt-alloy-B' (the remelt output IS the alloy, no
            # crustal dilution -- closing V-6's own words).
            _rbid = ""
            if books_active():
                from vnp_sim.engineering import matbatch as _mb

                _store = stocks.setdefault("mat_batches", [])
                _seq = sum(1 for b in _store if b.get("material") == material)
                _rbatch = _mb.create_batch(
                    bid=_mb.next_bid(ship_id, self.tick, material, _seq),
                    material=material,
                    mass_kg=produced,
                    planet_id=ship.planet_id,
                    deposits={},
                    booked_product_kg=produced,
                    purity=1.0,
                    purity_class="remelt-alloy-B",
                    phase="bulk-ingot",
                    route=["scrap-remelt"],
                    tick=self.tick,
                )
                _store.append(_rbatch)
                _mb.consolidate(
                    _store, material,
                    bid=_mb.next_bid(ship_id, self.tick, material, _seq + 1),
                    tick=self.tick,
                )
                _rbid = str(_rbatch.get("bid", ""))
            ship.hold_kg = max(0.0, ship.hold_kg - loss)
            ship.plant_wear = min(1.0, ship.plant_wear + batch * SMELTER_WEAR_PER_KG)
            # V-9 (see refine_ore): bank BEFORE the stamp.
            self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
            ship.chain_tick = self.tick
            # V-8b (§18): the new window starts clean (one bookkeeping).
            ship.burn_draw_w_s = 0.0
            ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
            self._record_chain_op("recycle")  # the proven process is used
            self._emit(
                "ALLOY_REMELTED",
                ship_id=ship_id,
                planet_id=ship.planet_id,
                material=material,
                scrap_kg=round(batch, 1),
                produced_kg=round(produced, 1),
                loss_kg=round(loss, 1),
                wear=round(ship.plant_wear, 4),
                proc_min=PROC_CHAIN_MIN,
                **({"batch_id": _rbid} if (books_active() and _rbid) else {}),
            )
            return True
        scrap = float(stocks.get("scrap", 0.0))
        if scrap <= 1e-9:
            return self._fail(ship, "no_scrap")
        budget = chain_budget_kg(
            ship, self.tick, RECYCLE_PREP_J_PER_KG, self._chain_flux(ship)
        )
        if budget <= 1e-9:
            return self._fail(ship, "plant_busy")
        want = budget if kg is None else min(float(kg), budget)
        batch = min(want, scrap)
        if batch <= 1e-9:
            return self._fail(ship, "no_scrap")
        feed = batch * (1.0 - RECYCLE_LOSS_FRACTION)
        loss = batch - feed
        stocks["scrap"] = scrap - batch
        stocks["feedstock"] = float(stocks.get("feedstock", 0.0)) + feed
        ship.hold_kg = max(0.0, ship.hold_kg - loss)
        ship.plant_wear = min(1.0, ship.plant_wear + batch * SMELTER_WEAR_PER_KG)
        # V-9 fix (see refine_ore): bank BEFORE the stamp.
        self._bank_reactor_chain_work(ship)  # PHASE 3-R: the bus worked
        ship.chain_tick = self.tick
        # V-8b (§18): the new window starts clean (one bookkeeping).
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        self._record_chain_op("recycle")  # the proven process is used
        self._emit(
            "SCRAP_RECYCLED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            scrap_kg=round(batch, 1),
            feed_kg=round(feed, 1),
            loss_kg=round(loss, 1),
            wear=round(ship.plant_wear, 4),
            proc_min=PROC_CHAIN_MIN,
        )
        return True

    def repair_panels(self, ship_id: str) -> bool:
        """PHASE 7 deeper (ремонт): replace the aged photovoltaic farm with
        the fabricated panel set + an electronics lot.

        The PHYS 8 dose ledger resets (new cells), the honest way panel
        replacement works. Consumes spares["panel_set"] and
        spares["electronics"] (0.3 kg per kg of panels). Refusals:
        prod_chain_off, not_in_orbit, panels_healthy, no_spare_panel,
        no_spare_electronics.
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.production import (
            PANEL_PART_MASS_KG,
            PROD_CHAIN,
            SHIP_DRY_REF_KG,
            ensure_stocks,
        )

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        # B-9 (TZ-CORE-1-VARIANT-B §13 п.4, night 38): the refusal gate
        # reads the WHOLE farm -- a designed stack's own wing books can
        # be degraded while the ship book reads fresh (a previous repair
        # reset the ship book alone; the per-stage books are the §10.1
        # p.3 remainder this slice closed). One lot = the FULL overhaul.
        worst = float(getattr(ship, "panel_health", 1.0))
        for st in getattr(ship, "stage_structs", ()) or ():
            own = getattr(st, "panel_health", None)
            if own is not None and own < worst:
                worst = float(own)
        if worst >= 0.999:
            return self._fail(ship, "panels_healthy")
        stocks = ensure_stocks(ship)
        scale = max(0.1, ship.dry_kg / SHIP_DRY_REF_KG)
        panel_kg = PANEL_PART_MASS_KG * scale
        # The fabricated panel set EMBEDS its electronics share: one stock
        # entry covers the whole replacement.
        if float(stocks.get("spares", {}).get("panel_set", 0.0)) + 1e-9 < panel_kg:
            return self._fail(ship, "no_spare_panel")
        spares = stocks.setdefault("spares", {})
        spares["panel_set"] = float(spares.get("panel_set", 0.0)) - panel_kg
        from vnp_sim.engineering.production import _sanitize

        _sanitize(stocks)
        ship.hold_kg = max(0.0, ship.hold_kg - panel_kg)
        ship.panel_health = 1.0
        ship.panel_dose = 0.0
        # B-9 (§13 п.4): the full-farm overhaul -- every stage's OWN wing
        # book resets with the ship's (class-C: the one lot covers all the
        # wings the craft flies; the price is unchanged, registered).
        # None stages carry no book (they follow the ship's) -- nothing to
        # reset on them.
        for st in getattr(ship, "stage_structs", ()) or ():
            if getattr(st, "panel_health", None) is not None:
                st.panel_health = 1.0
                st.panel_dose = 0.0
        self._emit(
            "PANELS_REPAIRED",
            ship_id=ship_id,
            panel_kg=round(panel_kg, 1),
            hold_kg=round(ship.hold_kg, 1),
        )
        return True

    def reseal_tank(self, ship_id: str) -> bool:
        """PHASE 7 deeper (ремонт): install the fabricated tank seal kit.

        The kit's own acceptance is part of its fabrication (the §16 bench
        fire a refit performs stays the integrated path); a reseal here is
        not a fresh defect source. Refusals: prod_chain_off, not_in_orbit,
        tank_sealed, no_spare_seal_kit.

        B-8 (TZ-CORE-1-VARIANT-B §12 п.4, night 38): a DESIGNED stack pays
        ONE kit per CURRENTLY-LEAKING stage -- kit_j = 10% of the stage's
        own V-17 tank shell (the shell is already substance-priced, so the
        kit follows its tank) -- resealing in DESCENDING leak order while
        spares["seal_kit"] lasts: the first uncovered kit STOPS the walk
        (the worst leak is never skipped for an easier one), the stages it
        covered write the NUMBER 0.0 (known clean), the scalar recomputes
        to the worst REMAINING stage (an unresealed None stage keeps the
        aggregate verdict it reads). Zero resealed stages with a live leak
        -> no_spare_seal_kit. A stage without its own number reads the
        ship scalar (the pre-B-8 aggregate pickle -- the same
        "None follows the scalar" rule the debit uses; its per-stage kits
        sum to the legacy whole-tank price through the sphere identity on
        the degenerate storable stack). Uniform ships: the legacy single
        kit, take and scalar reset VERBATIM. The event's `leak_before`
        reads the scalar BEFORE the reset -- the old order zeroed first and
        published 0.0 (the telemetry bug this slice closes).
        """
        ship = self.ships[ship_id]
        from vnp_sim.engineering.production import (
            PROD_CHAIN,
            ensure_stocks,
        )

        if not PROD_CHAIN:
            return self._fail(ship, "prod_chain_off")
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if ship.tank_leak_frac <= 1e-12:
            return self._fail(ship, "tank_sealed")
        # B-8: the telemetry fix -- the pre-repair scalar read BEFORE any
        # reset (the event below used to publish the already-zeroed 0.0).
        leak_before = ship.tank_leak_frac
        stocks = ensure_stocks(ship)
        if ship._has_stage_books():
            from vnp_sim.universe.stages import stage_effective_leak

            # the reseal plan: every currently-leaking stage, worst first
            plan = [
                (j, stage_effective_leak(st, leak_before),
                 0.10 * float(st.tank_shell_kg))
                for j, st in enumerate(ship.stage_structs)
            ]
            plan = [(j, f, k) for j, f, k in plan if f > 1e-12]
            plan.sort(key=lambda t: (-t[1], t[0]))
            if not plan:
                return self._fail(ship, "tank_sealed")
            spares = stocks.setdefault("spares", {})
            avail = float(spares.get("seal_kit", 0.0))
            kit_total = 0.0
            for j, _f, kit_j in plan:
                if avail + 1e-9 < kit_j:
                    break  # descending order: never skip a worse leak
                avail -= kit_j
                ship.stage_structs[j].leak_frac = 0.0
                kit_total += kit_j
            if kit_total <= 0.0:
                return self._fail(ship, "no_spare_seal_kit")
            spares["seal_kit"] = float(spares.get("seal_kit", 0.0)) - kit_total
            from vnp_sim.engineering.production import _sanitize

            _sanitize(stocks)
            ship.hold_kg = max(0.0, ship.hold_kg - kit_total)
            # the scalar recomputes: the worst REMAINING stage (an
            # unresealed None stage keeps the aggregate verdict it reads;
            # the resealed ones now carry the number 0.0).
            remaining = 0.0
            for st in ship.stage_structs:
                f = st.stage_leak_frac()
                if f is None:
                    f = leak_before
                if f > remaining:
                    remaining = f
            ship.tank_leak_frac = remaining
            self._emit(
                "TANK_RESEALED",
                ship_id=ship_id,
                kit_kg=round(kit_total, 1),
                leak_before=round(leak_before, 4),
            )
            return True
        kit_kg = self._tank_seal_kit_kg(ship)
        if float(stocks.get("spares", {}).get("seal_kit", 0.0)) + 1e-9 < kit_kg:
            return self._fail(ship, "no_spare_seal_kit")
        spares = stocks.setdefault("spares", {})
        spares["seal_kit"] = float(spares.get("seal_kit", 0.0)) - kit_kg
        from vnp_sim.engineering.production import _sanitize

        _sanitize(stocks)
        ship.hold_kg = max(0.0, ship.hold_kg - kit_kg)
        ship.tank_leak_frac = 0.0
        self._emit(
            "TANK_RESEALED",
            ship_id=ship_id,
            kit_kg=round(kit_kg, 1),
            leak_before=round(leak_before, 4),
        )
        return True

    def refine_propellant(self, ship_id: str) -> bool:
        """Onboard ISRU: hold ore -> propellant (the p-smelter at work).

        The frozen-fleet diagnosis (2026-12-06) showed probes starving for
        fuel WITH ore in the hold: the refinery lived only on the surface
        (depot plant), so an orbiting bus could not convert its own cargo
        and could not afford the landing that starts the mining loop. The
        probe's own furnace (engineering/probe.py p-smelter) closes that
        loop honestly: the same mass conversion the depot plant performs
        -- but V-13 (2026-12-28) prices every kilogram at the sourced
        PROP_SYNTH_KWH_PER_KG out of the bus energy, so the conversion
        runs in OPEN-WINDOW batches (chain_budget_kg over the ticks since
        the last chain work; a fresh ship's window carries one decision
        period of idle accumulation -- the first call HARVESTS). Mass is
        conserved: the hold loses the ORE batch, the tanks gain the
        PRODUCT (+ the placed O2 byproduct) -- fleet-level books, no
        planet ledger involved.

        B-3 / V-11 (cycle 4): substance-aware exactly like refine() --
        the bus kind x the local crust (storable 1:1 class-C verbatim;
        LH2 water 9:1 + O2 8:1 into the LOX slots; dry crust ->
        no_water_in_ore; xenon -> substance_not_mineable; unmeasured
        crust -> the pre-N26 1:1 degenerate).
        Refusals: tank_full, nothing_to_refine, plant_busy (a chain
        sibling already spent the window).
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        space = ship.fuel_cap_kg - ship.fuel_kg
        if space <= 1e-9:
            return self._fail(ship, "tank_full")
        if ship.hold_kg <= 1e-9:
            return self._fail(ship, "nothing_to_refine")
        # V-13 closed (2026-12-28): the pace is the ship's REAL power at
        # the local flux over the open bus window (chain_budget_kg with the
        # sourced PROP_SYNTH_J_PER_KG = 216 MJ/kg). The old 0.25 kg/tick
        # implied ~20 kWh/kg with NO ledger -- and diverged 1000x from the
        # rover plant. panel_health is inside chain_power_w (the farm
        # term), so an old probe still refines slower (PHYS stage 8 §14).
        from vnp_sim.engineering.production import (
            PROP_SYNTH_J_PER_KG,
            chain_budget_kg,
            synth_plan,
            synth_refusal,
        )

        # B-3: the substance plan BEFORE sizing (refuse before books).
        kind = ship.synth_product_kind()
        water = self.crust_water_wt(ship.planet_id) if ship.planet_id else None
        # B-1 (canon §21.3): the HOLD's ORE-MIX share -- the mined parcels
        # carry their OWN per-cell water share; the unbooked ore keeps the
        # body's registered fallback. A booked DRY mix refuses separately
        # from the body (the honest no_water_in_ore on the PARCEL).
        from vnp_sim.engineering.production import hold_ore_water_share

        water = hold_ore_water_share(ship, water)
        plan = synth_plan(kind, water)
        if plan is None:
            return self._fail(ship, synth_refusal(kind, water))
        staged_books: dict[str, Any] | None = None
        if kind in ("", "storable") or water is None:
            # B-2: the tanks take what the FILL POLICY can place (bus first,
            # then the auxiliaries) -- the conversion clamps at the placeable
            # amount and the unplaced ore stays in the hold (uniform: the room
            # IS the pool headroom, the exact legacy min()). The unmeasured
            # crust keeps the 1:1 degenerate for every kind.
            conv = min(
                space,
                ship.hold_kg,
                chain_budget_kg(
                    ship, self.tick, PROP_SYNTH_J_PER_KG, self._chain_flux(ship)
                ),
                (
                    ship.stage_fill_room_kg()
                    if ship.stage_families
                    else float("inf")
                ),
            )
            if conv <= 1e-9:
                return self._fail(ship, "plant_busy")  # window drained/busy
            ship.hold_kg -= conv
            ship.fill_stage_tanks(conv)
            ore_kg = conv
        else:
            # B-1 (canon §21): the STAGED chain -- the batch sizes on the
            # staged NET yields and pays the SUM of the named stage
            # energies (S1..S6, prop_stages) out of the SAME ONE window
            # (V-10: the per-kg price never depends on rigs/batch); the
            # O2 byproduct is the NET LOX after the separation and
            # liquefaction losses; S8 flashes the transfer line at the
            # placement (chilldown loss, booked); the LOX slot overflow
            # VENTS with an event + the additive o2_vented_kg book.
            from vnp_sim.engineering import prop_stages

            chain = prop_stages.staged_plan(water)
            # GEO-6 (night 64, gated): the STRUCTURAL-water premium rides
            # the window budget basis (the mineral-bound share of the
            # booked water pays the dehydration band; prop_stages stays
            # VERBATIM -- the premium prices the PARCEL's own structural
            # fact on the seam, TZ 29.1).
            _j_per_kg_product = chain.energy_j_per_kg_product
            from vnp_sim.engineering.refinery import (
                books_active as _TM,
            )
            from vnp_sim.engineering.refinery import (
                ship_water_class_mix as _wclasses,
            )
            from vnp_sim.engineering.refinery import (
                water_class_premium_j_per_kg_h2o as _wprem,
            )

            if _TM():
                # GEO-12 slice 2 (TZ 62.10): the water-CLASS premium --
                # the class generalization of the GEO-6 structural
                # premium. The structural share pays the SAME 2.2 MJ/kg
                # dehydration band (ONE mechanism, the exact reduction
                # pinned); the additive PORE/ADSORBED classes pay their
                # own routes the flat S2 never covered -- zero until the
                # state-side books carry them (the registered seam).
                _pl = self.planet(ship.planet_id) if ship.planet_id else None
                _temp = getattr(_pl, "temp_c", None) if _pl is not None else None
                _prem_j = _wprem(_wclasses(ship, _temp))
                if _prem_j > 0.0 and chain.product_per_ore > 0.0:
                    _h2o_per_kg = (1.0 / chain.product_per_ore) * float(water)
                    _j_per_kg_product += _prem_j * _h2o_per_kg
            conv = min(
                space,
                ship.hold_kg * chain.product_per_ore,
                chain_budget_kg(
                    ship,
                    self.tick,
                    _j_per_kg_product,
                    self._chain_flux(ship),
                ),
                ship.stage_kind_room_kg(kind),
            )
            if conv <= 1e-9:
                return self._fail(ship, "plant_busy")  # window drained/busy
            ore_kg = conv / chain.product_per_ore
            ship.hold_kg -= ore_kg
            lox_kg = ore_kg * chain.lox_per_ore
            reject_kg = ore_kg * chain.reject_per_ore
            chill_f = prop_stages.chilldown_kg(conv)
            chill_o = prop_stages.chilldown_kg(lox_kg)
            _placed_f, placed_o2 = ship.fill_stage_products(
                conv - chill_f, lox_kg - chill_o
            )
            vented_o2 = (lox_kg - chill_o) - placed_o2
            if vented_o2 > 0.0:
                ship.o2_vented_kg = (
                    float(getattr(ship, "o2_vented_kg", 0.0)) + vented_o2
                )
                self._emit("O2_VENTED", ship_id=ship_id, kg=round(vented_o2, 3))
            staged_books = {
                "ore_kg": round(ore_kg, 3),
                "lox_kg": round(lox_kg, 3),
                "reject_kg": round(reject_kg, 3),
                "chilldown_kg": round(chill_f + chill_o, 3),
                "o2_vented_kg": round(vented_o2, 3),
            }
        # M3 (night 23): the p-smelter draws the partitions ore-first too --
        # the same rebalance_after_take the chain refine performs (a no-op
        # unless the split exists); the phantom-ore class is closed.
        from vnp_sim.engineering.production import rebalance_after_take

        rebalance_after_take(ship, ore_kg)
        # The synth IS chain-class bus work: bank the reactor window and
        # stamp (3-R pattern). refine_tick stays as telemetry only.
        self._bank_reactor_chain_work(ship)
        ship.chain_tick = self.tick
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        ship.refine_tick = self.tick
        # PHASE 7 slice (engineering/quality.py): the smelter WEARS with the
        # tonnes it refines (ungated ledger accrual; consumers are gated).
        # B-3: the wear follows the ORE processed (the rock is the feed;
        # on the class-C path ore == conv -- unchanged).
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG

        ship.plant_wear = min(1.0, ship.plant_wear + ore_kg * SMELTER_WEAR_PER_KG)
        # B-1: the staged batch publishes its honest books (ore feed, net
        # LOX, the tailings return, the line flash, the vent) -- additive
        # keys, ONLY on the substance path (the class-C path's payload
        # stays byte-identical: ore == kg, no byproduct keys).
        self._emit(
            "SHIP_ISRU",
            ship_id=ship_id,
            kg=round(conv, 1),
            state=ship.state,
            **(staged_books or {}),
        )
        return True

    def _geo_pack_parent(self, ship: Ship) -> None:
        """GEO-11 slice 3 (TZ PART XX 61.6): pack the parent's OWN
        geological knowledge into the ship-level geo record.

        The six-way inheritance consumes the SHIP's geo record
        (ai_memory["geo_worlds"]); the real books -- the deployed rover's
        belief map (cells/hypotheses with their costs) and the
        mine/decline economic memory -- live on the SURFACE unit's brain.
        This pack reads them out (pure reads of the agent's own state;
        the truth firewall holds -- nothing here touches the world's
        grid) and writes the classified rows through the ai-memory
        writers, bounded by the record caps, in deterministic sorted
        order. A no-op with no live rover: the world-survey richness row
        (the slice-1 record) is then the whole record and the inheritance
        still applies the six-way policy to it. Called from build_child
        ONLY under the AI gates, right before inherit_vkl.
        """
        from vnp_sim.ai import memory as _mem_mod

        mem = _mem_mod.ensure_memory(ship)
        if not ship.rover_planet_id:
            return
        try:
            surface = self.get_surface(ship.rover_planet_id)
        except KeyError:
            return
        rover = surface.units.get(_sim.rover_unit_id(ship.id))
        if rover is None or not getattr(rover, "alive", False):
            return
        brain = getattr(rover, "brain", None)
        beliefs = getattr(brain, "beliefs", None)
        if beliefs is None:
            return
        pid = str(ship.rover_planet_id)
        # (a) the science citation: the record CITES the code-level
        #     constants (which published route phases exist) -- never a
        #     copy of the science.
        from vnp_sim.world.ore_deposits import PHASE_TARGETS

        _mem_mod.geo_note_science(
            mem, pid, {"route_phases": len(PHASE_TARGETS)}
        )
        # (b) the measured cells, priority: the lessons (confirmed /
        #     refuted) and the commit-grade ground first, then the rest
        #     (deterministic sort; capped).
        from vnp_sim.units.beliefs import P_COMMIT, p_usable

        rows = []
        for cell, c in sorted(beliefs.cells.items()):
            if c.grade == "confirmed" or c.refuted:
                pri = 0
            elif p_usable(c) >= P_COMMIT:
                pri = 1
            else:
                pri = 2
            rows.append((pri, cell, c))
        for _pri, cell, c in sorted(rows, key=lambda r: (r[0], r[1]))[
            : _mem_mod.GEO_MEASUREMENTS_CAP
        ]:
            if c.refuted:
                # the drill's one-shot verdict at a site is a
                # DEPOSIT-SPECIFIC fact (d) -- the world's words at that
                # ground, keyed by planet; the reason string is not
                # carried on the cell (the verdict IS the fact).
                _mem_mod.geo_note_deposit_fact(mem, pid, cell, "refuted", "")
                continue
            _mem_mod.geo_note_measurement(
                mem, pid, cell, c.mean, c.var, c.grade, int(self.tick)
            )
        # (c)/(e) the structure book: the hypothesis states with their
        #     spent-ops prices (a refuted row keeps its cost forever).
        for h in beliefs.hypotheses[: _mem_mod.GEO_HYPOTHESES_CAP]:
            _mem_mod.geo_note_hypothesis(
                mem, pid, h.cells, h.state, h.spent_kj, h.spent_ops
            )
        # (d) the deposit-specific economic memory: the declined cells'
        #     recorded reasons (the ledger's own words).
        declined = getattr(brain, "declined", None)
        if isinstance(declined, dict):
            for cell, reason in sorted(declined.items()):
                _mem_mod.geo_note_deposit_fact(
                    mem, pid, cell, "decline", reason
                )

    def build_child(self, ship_id: str, design: dict[str, Any] | None = None) -> bool:
        """ORBITING + hold >= cost -> a child probe with a MUTATED genome.

        EVO-V1: the child is not a photocopy. Its blueprint (drive family,
        stage count, mass split) and its behaviour traits are a bounded
        mutation of the parent's, capped by the technology the fleet has
        actually earned (tech_level). Propellant is transferred, never created.
        """
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if _sim.MAX_SHIPS is not None and len(self.ships) >= _sim.MAX_SHIPS:
            return self._fail(ship, "fleet_limit")
        child_id = f"{ship.id}-c{ship.children + 1}"
        from vnp_sim.universe.bots import DeterministicRng

        # Every ATTEMPT draws a fresh mutation (build_attempts): a refused
        # blueprint (an unbuildable mutation) must not lock the parent onto
        # the same dead draw forever -- the next attempt redraws.
        ship.build_attempts += 1
        mut_rng = DeterministicRng(
            generator(
                stream_seed(self.seed, f"genome:{child_id}a{ship.build_attempts}")
            )
        )
        # A pilot may steer the blueprint; replication noise is applied on top,
        # so even a designed child is not an exact copy (that is the evolution).
        base = self.apply_design(ship, design) if design else ship.genome
        # B-1 (canon §21.4, 2026-12-49): the SUBSTANCE gate -- a DESIGNED
        # proposal that never NAMES a tank kind refuses the birth with
        # `design_requires_substance`: the historical silent "storable"
        # fallback for new constructions was the auto-substitution the
        # owner banned (TZ-LOX-LH2 §9 п.1/п.3). An EXPLICIT "storable"
        # declaration is honored (a deliberate legacy choice), and a
        # parent carrying ANY declared kinds (storable included -- the
        # explicit LINEAGE propagates, that is provenance, not
        # substitution) inherits as before (the designed lineage).
        if design and base.is_stage_designed:
            _explicit = design.get("stage_tank_kinds")
            _parent_kinds = (
                getattr(ship.genome, "stage_tank_kinds", ()) or ()
            )
            if not (isinstance(_explicit, (list, tuple)) and len(_explicit) > 0):
                if not any(k for k in _parent_kinds):
                    return self._fail(ship, "design_requires_substance")
        child_genome = base.mutate(mut_rng, tech_level(self))
        # 2026-12-04: the price is the ACTUAL child's component sum (the
        # assembly in engineering/probe.py; dry == sum of its components)
        # times the §9.2 production loss — replacing the flat 240 kg that
        # conjured a 500 kg bus + a free rover out of nothing. The blueprint
        # must also be ASSEMBLABLE: a mutation whose budget does not close
        # (hull <= 0) or whose power does not balance is honestly unbuildable
        # (spec 20: mutations may make production impossible).
        from vnp_sim.engineering.probe import build_vn_probe

        design_build = build_vn_probe(
            child_genome.dry_kg,
            child_genome.engine_name,
            child_genome.rover_count,
            child_genome.fuel_cap_kg,
            child_genome.stages,
            child_genome.engines,
            child_genome.stage_engines,
            child_genome.stage_fuel_frac,
            # PHASE 10-4: the design's own bus hardware rides to the
            # assembly -- the validator referees the LIVE power balance
            # (a small farm on a big hull honestly refuses) and the bus
            # rating (bus_overrated); legacy genomes pass the defaults.
            panels_m2=float(getattr(child_genome, "panels_m2", 0.0) or 0.0),
            bus_kw=float(getattr(child_genome, "bus_kw", 0.0) or 0.0),
            tank_material=str(getattr(child_genome, "tank_material", "Ti-6Al-4V")),
            # PHASE 3-E: the design's BOOKED fission blocks ride to the
            # assembly -- the validator referees the SUM (farm + reactor)
            # and the hull pays the full block mass; legacy genomes pass 0.
            reactor_blocks=int(getattr(child_genome, "reactor_blocks", 0) or 0),
            # B-7 (§11 п.4): the declared manifold rides to the assembly
            # -- the hull budget pays its lines+pump (a design that cannot
            # afford its plumbing gets a negative hull -> design_invalid);
            # getattr 3-R: a pre-B-7 pickle's genome reads False (no
            # component, the legacy blueprint byte-identical).
            cross_feed=bool(getattr(child_genome, "cross_feed", False)),
            stage_tank_kinds=tuple(
                getattr(child_genome, "stage_tank_kinds", ()) or ()
            ),
        )
        violations = design_build.validate()
        if violations:
            return self._fail(
                ship,
                "design_invalid:" + ",".join(v.code for v in violations),
            )
        # PHASE 5 completion (engineering/fleet_design.py, owner-gated
        # VEHICLE_CHECKS) + PHASE 7 slice (quality.py, owner-gated PLANT_QC):
        # with a gate open the blueprint ALSO passes the hierarchy-level
        # firewall the assembly cannot run -- engine life against the drive
        # resource, the reliability budget (spares), the thermal network at
        # the LOCAL flux where this child will work. Under PLANT_QC the
        # reliability budget is priced with the PARENT PLANT'S lot quality
        # (material purity of the crust x machine wear) -- a worn plant on
        # an ancient crust prints children the constructor honestly refuses.
        # Gates closed (default): nothing here runs or changes (golden).
        from vnp_sim.engineering.fleet_design import VEHICLE_CHECKS
        from vnp_sim.engineering.quality import PLANT_QC

        if VEHICLE_CHECKS or PLANT_QC:
            from vnp_sim.engineering.fleet_design import (
                fleet_design_verdict,
                local_flux_w_m2,
            )

            planet = self.planet(ship.planet_id)
            star = self.stars.get(planet.star_id)
            flux = local_flux_w_m2(
                star.luminosity_solar if star else 1.0, planet.a_au
            )
            quality = 1.0
            if PLANT_QC:
                from vnp_sim.engineering.quality import (
                    geology_purity,
                    lot_quality,
                )

                quality = lot_quality(
                    geology_purity(planet.geology), ship.plant_wear
                )
            verdict = fleet_design_verdict(
                child_genome,
                surface_gravity_ms2(planet),
                flux,
                quality=quality,
            )
            if verdict:
                return self._fail(
                    ship,
                    "design_invalid:" + ",".join(v.code for v in verdict),
                )
        # PHASE 7 slice: a worn plant loses more to swarf/slag/failed prints
        # (production_waste_factor) -- gated, so the closed-gate price is
        # the historical BUILD_LOSS x dry to the last gram.
        cost = design_build.dry_mass_kg * BUILD_LOSS_FACTOR
        if PLANT_QC:
            from vnp_sim.engineering.quality import production_waste_factor

            cost *= production_waste_factor(ship.plant_wear)
        if ship.hold_kg < cost:
            return self._fail(ship, "not_enough_mass")
        ship.hold_kg -= cost
        # PHASE 7 deeper: the build draws the hold's chain partitions too
        # (ore-first; a no-op unless the split exists).
        from vnp_sim.engineering.production import rebalance_after_take

        rebalance_after_take(ship, cost)
        self.production_waste_kg += cost - design_build.dry_mass_kg
        ship.children += 1
        # B-5b (TZ-CORE-1-VARIANT-B §9 п.9, cycle 6 2026-12-37): the KINDED
        # birth map -- the child's per-stage SUBSTANCES, computed BEFORE the
        # fuel books open. A child whose attached tanks declare a non-storable
        # substance takes the kind-aware endowment/bench/fill path below;
        # every storable birth (the whole live uniform fleet, and any
        # designed child whose tanks are all class-C storable) keeps the
        # EXACT legacy float path verbatim -- the same draws, the same
        # fills, the same numbers, byte-identical.
        _child_structs = (
            stage_structures(child_genome) if child_genome.is_stage_designed else ()
        )
        _child_kinds = tuple(
            (st.propellant_kind or "storable") for st in _child_structs
        )
        _kinded = any(k != "storable" for k in _child_kinds)
        _bus_kind = _child_kinds[-1] if _child_kinds else "storable"
        # Fuel: the 40% endowment, then a viability top-up. A child that cannot
        # even afford the deorbit burn is a permanently dead fleet slot (it can
        # neither mine nor build from orbit), so the parent feeds it up to at
        # least its own landing cost. Conservation holds: this is transferred,
        # never created, and capped by the parent's remaining tank.
        # B-5b: a KINDED birth's endowment is a share of the parent's stock
        # of THE SUBSTANCE the child's bus tank carries (the parent cannot
        # give what it does not hold); every storable birth keeps the exact
        # legacy pool share verbatim.
        child_fuel = (
            ship.kind_stock_kg(_bus_kind) * CHILD_FUEL_SHARE
            if _kinded
            else ship.fuel_kg * CHILD_FUEL_SHARE
        )
        child_stranded = False
        # B-5b: the kinded birth's own honest refusal flag (consulted BEFORE
        # child_stranded so a zero-stock parent reports the CAUSE -- the
        # missing substance -- not the symptom -- a child that cannot land).
        child_kind_short = False
        try:
            planet = self.planet(ship.planet_id)
            v_orb = low_orbit_speed_ms(planet)
            g_ms2 = surface_gravity_ms2(planet)
            # Э3/Э5 (TZ §3.7, Q1 approved conservative): the guarantee prices
            # the configuration the child is BORN in ("as built"). The LANDING
            # stays Q1: the BUS stage must land the FULL stack, non-staged.
            # The ASCENT is night-25 physics (owner directive 2026-12-18:
            # "staging -- Earth is not a bad cradle"): a DESIGNED child lifts
            # off BOTTOM-UP like a real launch vehicle -- the liftoff stage
            # (stage 0, fresh at birth) prices the climb's gravity losses,
            # the fuel side walks the per-stage family sequence. Uniform
            # genomes: the legacy single-family pricing (bit-identical).
            child_is_designed = bool(child_genome.is_stage_designed)
            if child_is_designed:
                bus_spec = engine(child_genome.stage_engines[-1])
                child_thrust = bus_spec.thrust_n * child_genome.engines
                child_ue_ms = bus_spec.exhaust_velocity_ms
                child_stages = 1  # the bus lands non-staged on the full stack
            else:
                child_thrust = child_genome.thrust_kn * 1000.0
                child_ue_ms = child_genome.ue_kms * 1000.0
                child_stages = child_genome.stages
            # 2026-12-04: viability is LAND + ASCEND. A child that can land
            # but never take off again (a heavy low-ue mutation) is a dead
            # fleet slot that squats on the depot -- the top-up must cover the
            # full round trip, not just the deorbit burn. PHYS stage 10: both
            # tickets are the HONEST surface burns priced on the CHILD's own
            # cluster thrust and local gravity, and the BIRTH GUARANTEE
            # (owner decision 2026-12-07) refuses a blueprint that is
            # physically unlaunchable here (too_heavy) or that the parent
            # cannot feed up to a landable+ascendable tank (stranded).
            land_ticket = surface_burn_ticket(
                child_genome.dry_kg, v_orb, child_thrust, g_ms2,
                child_ue_ms, child_stages, phase="landing",
            )
            if child_is_designed:
                # The launch-vehicle launch pricing (night 25): the fresh
                # child's SURFACE stage -- the bus, the leg carrier (the
                # landing stage per Q1; no wear yet -- the catalog ue) --
                # ignites first and prices the climb's gravity losses;
                # the fuel side walks the family sequence REVERSED (bus
                # first) with the genome's tank shares -- the same book
                # the cruise burns walk, read in the stack's own geometry.
                lift_spec = engine(child_genome.stage_engines[-1])
                child_lift_thrust = lift_spec.thrust_n * child_genome.engines
                child_ue_seq = tuple(
                    engine(f).exhaust_velocity_ms
                    for f in reversed(child_genome.stage_engines)
                )
                asc_ticket = surface_burn_ticket_seq(
                    child_genome.dry_kg, v_orb, child_lift_thrust, g_ms2,
                    child_ue_seq, child_genome.stage_fractions(),
                    phase="ascent",
                )
            else:
                asc_ticket = surface_burn_ticket(
                    child_genome.dry_kg, v_orb, child_thrust, g_ms2,
                    child_ue_ms, child_stages, phase="ascent",
                )
            if land_ticket is None or asc_ticket is None:
                child_stranded = True  # physically dead here: refuse the print
            elif (
                land_ticket[1] + 1e-9 > child_genome.fuel_cap_kg
                or asc_ticket[1] + 1e-9 > child_genome.fuel_cap_kg
            ):
                # Night 25 (owner directive 2026-12-18: "staging, more fuel
                # -- Earth is not a bad cradle"): the round trip is now the
                # ISRU REFILL doctrine, not a single-tank demand -- but each
                # BURN must still fit the child's own tank: a landing pool
                # (or an ascent pool, once refilled from the surface depot)
                # that cannot be held at all is a physically dead blueprint.
                child_stranded = True
            elif (
                child_is_designed
                and land_ticket[1] + 1e-9
                > child_genome.stage_fractions()[-1] * child_genome.fuel_cap_kg
            ):
                # B-2 (N32): the designed child LANDS on its BUS stage only
                # (Q1), and with live per-stage tanks the landing pool must
                # physically RIDE the bus tank -- a blueprint whose bus
                # share cannot hold its own landing ticket is a fleet slot
                # born dead (it would orbit forever: no cross-feed exists
                # to move the endowment from an auxiliary tank into the
                # bus). Uniform children never enter (their pool IS the
                # bus tank).
                child_stranded = True
            else:
                # Night 25: the parent endows the LANDING burn (the child is
                # born in orbit; the landing pool + nothing more must be
                # aboard at arrival). The ASCENT pool is refilled from the
                # birth world's own depot -- the fleet's ISRU doctrine, the
                # exact cycle every bot runs at every depot (mine -> refine
                # -> lift); no real Earth launch vehicle holds its round trip
                # in one tank either (the 2026-12-07 land+ascend single-tank
                # reading priced an Earth birth at ~925 t against a 720 t
                # tank -- unbuildable by ANY honest design; the night-24
                # "Earth is a bad cradle" verdict was this contract, not
                # physics).
                need_land = land_ticket[1]
                # Reserve the parent's own landing fuel: the top-up may never
                # strand the builder to feed the child.
                ue_p, thrust_p, stages_p = ship.surface_burn_params()
                parent_keep_ticket = surface_burn_ticket(
                    ship.dry_kg + ship.hold_kg, v_orb, thrust_p, g_ms2,
                    ue_p, stages_p, phase="landing",
                )
                parent_keep = (
                    parent_keep_ticket[1] if parent_keep_ticket else 0.0
                )
                # B-5b: the kinded top-up's spare is the PARENT'S OWN STOCK of
                # the child's bus substance, minus the endowment and minus
                # the parent's own landing reserve when that reserve rides
                # the SAME substance (a parent whose bus carries a different
                # substance keeps its reserve in ITS tank -- the kinded
                # draw cannot eat it). The legacy pool expression stays
                # verbatim for every storable birth.
                if _kinded:
                    spare = max(
                        0.0,
                        ship.kind_stock_kg(_bus_kind)
                        - child_fuel
                        - (
                            parent_keep
                            if ship.bus_tank_kind() == _bus_kind
                            else 0.0
                        ),
                    )
                else:
                    spare = max(0.0, ship.fuel_kg - child_fuel - parent_keep)
                headroom = min(
                    spare, child_genome.fuel_cap_kg - child_fuel, need_land - child_fuel
                )
                if headroom > 0.0:
                    child_fuel += headroom
                if child_fuel + 1e-9 < need_land:
                    child_stranded = True  # fed to the cap and still cannot land
                # B-5b: the kinded feasibility -- the parent must PHYSICALLY
                # hold the child's landing endowment in its own attached
                # tanks of that substance, beyond the same-substance reserve.
                # The ZERO-stock case fires FIRST and on its own: the 40%
                # share of an absent substance collapses to a 0 kg endowment,
                # and without this clause the refusal would masquerade as
                # child_stranded -- the SYMPTOM -- while the CAUSE (the
                # parent carries none of what this bus tank drinks) stays
                # invisible (the §8.8 observability class). A storable parent
                # proposing a cryo child gets the honest refusal (the bot
                # saw both stacks' kinds since §9 п.4); the blueprint never
                # reaches the draws, no slot consumed.
                if _kinded and (
                    ship.kind_stock_kg(_bus_kind) <= 1e-9
                    or ship.kind_stock_kg(_bus_kind) + 1e-9
                    < child_fuel
                    + (
                        parent_keep if ship.bus_tank_kind() == _bus_kind else 0.0
                    )
                ):
                    child_kind_short = True
        except KeyError:
            # M2 (night 23): the birth guarantee (owner decision 2026-12-07)
            # must never be silently skipped: an unresolvable build site
            # refuses the print honestly (the sim never helps probes).
            ship.children -= 1
            from vnp_sim.engineering.production import add_ore

            ship.hold_kg += cost
            add_ore(ship, cost)
            self.production_waste_kg -= cost - design_build.dry_mass_kg
            return self._fail(ship, "invalid_target")
        if child_kind_short:
            # B-5b (TZ-CORE-1-VARIANT-B §9 п.9): the substance mismatch
            # refusal -- the same M3 rollback as the stranded gate (no slot
            # consumed, the partitions restored), and the honest CAUSE in
            # the pilot's last_result: the parent does not carry what this
            # blueprint's bus tank drinks. The RULE bot and the §58.3.1
            # packet have seen BOTH stacks' kinds since §9 п.4, so an LLM
            # pilot can propose a design it can actually fuel.
            ship.children -= 1
            from vnp_sim.engineering.production import add_ore

            ship.hold_kg += cost
            add_ore(ship, cost)
            self.production_waste_kg -= cost - design_build.dry_mass_kg
            return self._fail(ship, "substance_mismatch")
        if child_stranded:
            ship.children -= 1  # the blueprint was refused: no slot consumed
            # M3 (night 23): the refund restores the PARTITIONS too (the
            # take drained them via rebalance_after_take; add_ore books the
            # refund back -- a no-op with the gate closed).
            from vnp_sim.engineering.production import add_ore

            ship.hold_kg += cost  # the ore is not spent on a stillborn build
            add_ore(ship, cost)
            self.production_waste_kg -= cost - design_build.dry_mass_kg
            return self._fail(
                ship,
                "child_stranded" if asc_ticket is not None else "too_heavy_to_lift",
            )
        # PHYS stage 11 (§16): the fresh stack passes a bench acceptance fire
        # BEFORE entering service. Propellant is the builder's spare tank
        # (the child's endowment is already earmarked); a defect found here
        # seeds the child's engine-hours ledger -- the pilot sees honest
        # telemetry (engine_hours > 0 at birth) and decides: refit or accept.
        _HW_FIELDS = (
            "engine_name", "stages", "dry_kg", "engines",
            "fuel_frac", "hold_frac", "rover_count",
        )
        base_d = base.as_dict()
        novelty = sum(
            1 for k in _HW_FIELDS if base_d.get(k) != child_genome.as_dict().get(k)
        )
        # Э6 (TZ-MULTISTAGE-TECH §4.3): the TANK is the landing (bus) stage's
        # hardware -- its seal odds price the landing family's proven practice.
        landing_fam = (
            child_genome.stage_families()[-1]
            if child_genome.is_stage_designed
            else child_genome.engine_name
        )
        tank_p = bench_tank_defect_p(novelty, tech_level(self)) * family_defect_factor(
            self._family_experience(landing_fam)
        )
        if child_genome.is_stage_designed:
            # Э5 (TZ §3.5): every designed stage passes acceptance of ITS
            # family -- a separate deterministic stream per stage, the fuel
            # drawn in stage order. The aggregate telemetry keeps the legacy
            # keys (a defective ANY stage is a defective bench).
            # B-2: `avail` stays the POOL-level spare (the endowment
            # earmarked away) -- the clamp semantics of the acceptance fire
            # are unchanged; the DEBIT drains the parent's tanks through the
            # transfer policy (auxiliaries first, bus last) right below.
            # B-5b: a KINDED birth's per-stage clamp is the SUBSTANCE-scoped
            # spare (the parent's stock of THAT stage's kind, the endowment
            # earmarked away on the bus kind) -- the same partial-fire
            # semantics per substance: a starved acceptance fire is an
            # honest incomplete bench, never a cross-substitute draw.
            bench_stages: list[dict[str, Any]] = []
            avail = ship.fuel_kg - child_fuel
            _kind_avail: dict[str, float] = {}
            if _kinded:
                for _k in set(_child_kinds):
                    _kind_avail[_k] = ship.kind_stock_kg(_k) - (
                        child_fuel if _k == _bus_kind else 0.0
                    )
            for j, fam in enumerate(child_genome.stage_engines):
                spec = engine(fam)
                b_j, w_j = self._bench_new_drive(
                    stream=f"bench:{child_id}a{ship.build_attempts}s{j}",
                    thrust_n=spec.thrust_n * child_genome.engines,
                    engine_name=fam,
                    novelty=novelty,
                    fuel_available_kg=(
                        max(0.0, _kind_avail[_child_kinds[j]])
                        if _kinded
                        else avail
                    ),
                    tank_defect_p=tank_p,
                )
                if _kinded:
                    _kind_avail[_child_kinds[j]] -= b_j["burn_kg"]
                else:
                    avail -= b_j["burn_kg"]
                b_j["wear_s"] = w_j
                bench_stages.append(b_j)
            bench_wear_s = sum(b["wear_s"] for b in bench_stages)
            bench = {
                "burn_kg": sum(b["burn_kg"] for b in bench_stages),
                "requested_kg": sum(b["requested_kg"] for b in bench_stages),
                "complete": all(b["complete"] for b in bench_stages),
                "defect": any(b["defect"] for b in bench_stages),
                "wear_s": bench_wear_s,
                "tank_defect": any(b["tank_defect"] for b in bench_stages),
                "leak_frac": max(b["leak_frac"] for b in bench_stages),
            }
            bench_wear_stages = [b["wear_s"] for b in bench_stages]
            # B-8 (TZ-CORE-1-VARIANT-B §12 п.1, night 38): stop THROWING
            # AWAY which stage's seal failed -- the per-stage verdicts ride
            # to the child below (each onto ITS own struct).
            bench_leak_stages: list[float] | None = [
                float(b["leak_frac"]) for b in bench_stages
            ]
        else:
            bench, bench_wear_s = self._bench_new_drive(
                stream=f"bench:{child_id}a{ship.build_attempts}",
                thrust_n=child_genome.thrust_kn * 1000.0,
                engine_name=child_genome.engine_name,
                novelty=novelty,
                fuel_available_kg=ship.fuel_kg - child_fuel,
                tank_defect_p=tank_p,
            )
            bench_wear_stages = None
            bench_leak_stages = None
        # B-2: the builder pays the acceptance fire and the endowment out of
        # its tanks through the transfer policy (auxiliaries first, the bus
        # LAST -- the parent's own landing reserve rides the bus tank and
        # the child_stranded gate above guarantees the pool covers
        # bench + endowment + parent_keep, so the bus keeps its reserve by
        # the drain order). Uniform ships: the exact legacy pair of float
        # operations on the pool (the max-clamp selects the same float;
        # the child draw is non-negative by the same gate).
        # B-5b: a KINDED birth debits per STAGE SUBSTANCE -- each acceptance
        # fire burns the kind its stage drinks, the endowment draws the
        # child's bus kind; the loud short-draw contract in
        # draw_tanks_ordered makes any accounting hole impossible to miss.
        if _kinded:
            for j, b_j in enumerate(bench_stages):
                ship.draw_tanks_ordered(b_j["burn_kg"], _child_kinds[j])
            ship.draw_tanks_ordered(child_fuel, _bus_kind)
        else:
            ship.draw_tanks_ordered(bench["burn_kg"])
            ship.draw_tanks_ordered(child_fuel)
        self.spawn_ship(
            child_id,
            ship.star_id,
            ship.planet_id,
            is_bot=ship.is_bot,
            bot_class=ship.bot_class,
            gen=ship.gen + 1,
            fuel_kg=child_fuel,
            genome=child_genome,
            parent_id=ship.id,
            engine_s=bench_wear_s,
            engine_s_stages=bench_wear_stages,
            # B-5b: the KINDED birth fill -- the endowment may only enter
            # the child's own bus-kind tanks (other-kind auxiliaries start
            # empty; their plumbing is the cross-feed class, B-4).
            fill_kind=(_bus_kind if _kinded else None),
        )
        # PHYS stage 12 (§16 герметичность): the bench's seal check decides
        # the child's tank condition -- a found leak starts the craft's life
        # with a measurable tank_leak_frac (the pilot sees it in telemetry
        # and decides: refit the seal or fly with the surcharge).
        child = self.ships[child_id]
        child.tank_leak_frac = float(bench["leak_frac"])
        # B-8 (TZ-CORE-1-VARIANT-B §12 п.1, night 38): the bench ALREADY
        # measured each designed stage's seal on its own stream -- the
        # verdict lands on ITS struct now: the defect's measured band share
        # (0.01..0.05, propulsion.py), or the NUMBER 0.0 = "benched,
        # clean" (None stays the pre-slice "never benched per-stage" the
        # 3-R class default reads). The ship scalar above keeps the legacy
        # aggregate-max semantics -- the menus/telemetry stay
        # uniform-compatible, the stream verdicts are untouched.
        if bench_leak_stages is not None:
            for j, st in enumerate(
                child.stage_structs[: len(bench_leak_stages)]
            ):
                st.leak_frac = bench_leak_stages[j]
        # PHASE 7 slice: the print WEARS the parent's plant; the child
        # INHERITS a fraction of that wear (a worn plant builds a worn
        # plant). Reproduction of production capacity is now an honest
        # quality loop: refine wears, print wears, child starts pre-worn,
        # the overhaul action restores (all consumers gated).
        from vnp_sim.engineering.quality import (
            BUILD_WEAR_PER_CHILD,
            QC_INHERITED_FRACTION,
        )

        ship.plant_wear = min(1.0, ship.plant_wear + BUILD_WEAR_PER_CHILD)
        child.plant_wear = ship.plant_wear * QC_INHERITED_FRACTION
        # PHASE 9 slice (§59.1/§59.5, owner gate VON_AI_RUNTIME): the child's
        # AI memory is a PRUNED, MUTATED inheritance of the parent's -- the
        # learned refusals, visited worlds and recent notes transfer (only
        # what the parent actually SAW), goals start empty. Slice 2 draws
        # the memory mutation from the REGISTERED stream
        # `genome:<child_id>mem` (the same named-stream family as the
        # genome mutation `genome:<child_id>a<n>`, invariant I-3), so the
        # same seed rebuilds byte-identical memories. Gate closed = no
        # ai_memory at all: the fleet path stays byte-identical.
        from vnp_sim.ai import AI_RUNTIME, VKL
        from vnp_sim.ai.memory import inherit_memory, inherit_vkl

        if AI_RUNTIME:
            mem_rng = DeterministicRng(
                generator(stream_seed(self.seed, f"genome:{child_id}mem"))
            )
            if VKL:
                # GEO-11 slice 3 (TZ PART XX 61.6): pack the parent's OWN
                # geological knowledge (the deployed rover's belief map +
                # the mine/decline economic memory) into the ship-level geo
                # record BEFORE the inheritance, so the six-way policy
                # consumes the REAL books (the world-survey richness row
                # alone is the slice-1 fallback record). A pure read of
                # the agent's own state (the belief map is the AGENT'S
                # measurements, never the world's grid); deterministic
                # (sorted order, no draws); a no-op with no live rover.
                self._geo_pack_parent(ship)
                # N60-B (canon §29.2): the POLICY-AWARE inheritance (the
                # H2 axis). The event is LOGGED (P5-T04: "inheritance
                # events logged") into sim.vkl_log -- the K(g) source.
                # The gate CLOSED keeps the exact slice-2 call below.
                event = inherit_vkl(ship, child, rng=mem_rng)
                log = getattr(self, "vkl_log", None)
                if not isinstance(log, list):
                    log = []
                    self.vkl_log = log
                log.append(event)
            else:
                inherit_memory(ship, child, rng=mem_rng)
        # PHASE 10 slice 2 (TZ-SIM-DEEPENING §1): a SUCCESSFUL designed build
        # is one PROVEN technology experiment -- the world validated the
        # blueprint and the industry paid to produce hardware that passed
        # validate() + the TWR/dv verdicts above. Core state (the technology
        # gate genome.tech_level reads it under any backend); a refused
        # blueprint never reaches this line, and design=None is a photocopy,
        # not an experiment. engine_maturity keys the family the CHILD
        # actually flew (post-clamp/mutation): what was really produced.
        # Э2 (TZ-MULTISTAGE-TECH §4.2): the EXPERIMENT is the blueprint being
        # NEW -- the clamped design (apply_design output, before the
        # replication noise) canonizes to a fingerprint; one already in
        # sim.proven_designs is a PRODUCTION RUN of a proven configuration:
        # maturity grows either way, the experiment ledger only on novelty.
        # Repeating one blueprint can no longer farm the technology gate.
        design_novel = False
        if design is not None:
            fp = design_fingerprint(base)
            proven = getattr(self, "proven_designs", None)
            if not isinstance(proven, set):
                # A pre-Э2 pickle: the per-blueprint ledger never existed --
                # start empty (honest default), the first designed build
                # counts as the experiment it physically was.
                proven = set()
                self.proven_designs = proven
            design_novel = fp not in proven
            if design_novel:
                proven.add(fp)
                self.tech_experiments = int(getattr(self, "tech_experiments", 0)) + 1
            # Э3 (TZ §4.3): on a designed stack the industry produced EVERY
            # stage's family -- the maturity ledger keys each unique stage
            # family of the child that actually flew (post-clamp/mutation).
            fams = (
                child_genome.stage_families()
                if child_genome.is_stage_designed
                else (child_genome.engine_name,)
            )
            maturity = dict(getattr(self, "engine_maturity", {}) or {})
            for fam in dict.fromkeys(fams):
                maturity[fam] = int(maturity.get(fam, 0)) + 1
            self.engine_maturity = maturity
        self._emit(
            "SHIP_BUILT",
            parent_id=ship_id,
            child_id=child_id,
            cost_kg=round(cost, 1),
            waste_kg=round(cost - design_build.dry_mass_kg, 1),
            child_fuel_kg=round(child_fuel, 1),
            child_gen=ship.gen + 1,
            experiment=design is not None,
            experiment_novel=design_novel,
            bench_burn_kg=round(bench["burn_kg"], 1),
            bench_complete=bench["complete"],
            bench_defect=bench["defect"],
            bench_hours=round(bench_wear_s / 3600.0, 2),
            bench_tank_defect=bench["tank_defect"],
            bench_leak_frac=round(bench["leak_frac"], 4),
            parent_genome=ship.genome.as_dict(),
            child_genome=child_genome.as_dict(),
            evolved=(child_genome.as_dict() != ship.genome.as_dict()),
        )
        return True

    def refine(self, ship_id: str, kg: float | None = None) -> bool:
        """Bus ISRU plant: HOLD ORE -> PROPellant, in orbit or on the ground.

        The bus carries the same refining plant its rovers use (it built
        them; recall() has always converted depot ore into the tank at
        ascent). Refining needs no planet -- the limiting resource is the
        ore itself, not plumbing. 2026-12-05 (owner: fleet freeze diag):
        without this a bus that ascended and then spent its tank (child
        endowment, a hop) starved in orbit with a FULL hold -- unable to
        land, unable to refuel, a dead slot forever (5/7 ships were
        orbiting with 3-21 t fuel and 36-80 t holds, not_enough_fuel x773).

        `kg` clamps to [0, min(hold, tank space)]; None = as much as fits.
        Mass moves hold -> tank (one substance ledger, never created).

        B-3 / V-11 (cycle 4 2026-12-35): the conversion is SUBSTANCE-AWARE
        -- the product kind is the BUS stage's declared tank kind
        (synth_product_kind). "storable" (every uniform ship, every
        undeclared design) keeps the exact legacy 1:1 class-C path
        byte-identical. A declared "LH2" bus electrolyzes the ore's WATER
        (9:1, +8:1 O2 byproduct into the LOX slots, the excess vented);
        a measured DRY crust refuses `no_water_in_ore`; a declared
        "xenon" bus refuses `substance_not_mineable` (0.1 ppm crustal:
        recycling/transfers only); a body with NO measured chemistry
        keeps the pre-N26 1:1 degenerate. The plant wear follows the
        ORE processed (the rock is the physical feed); the energy budget
        stays per kg of PRODUCT (V-13's own 60 kWh/kg).
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        space = ship.fuel_cap_kg - ship.fuel_kg
        want = ship.hold_kg if kg is None else min(float(kg), ship.hold_kg)
        # V-13 closed (TZ-PHYSICAL-ENGINEERING-REALISM §7.4, 2026-12-28):
        # the conversion is no longer an INSTANT unbounded hand-wave -- the
        # p-smelter pays the SOURCED synthesis energy (PROP_SYNTH_J_PER_KG
        # = 216 MJ/kg) out of the SAME bus window the chain paces with
        # (chain_budget_kg: one energy bookkeeping, first-come per window;
        # the reactor banks the window like every chain action, 3-R). The
        # 2026-12-05 freeze-diag AVAILABILITY is kept: a bus with a full
        # hold still refines in orbit -- now at the honest rate. A pilot
        # calls refine per decision period; a kyr warp stride harvests the
        # whole accumulated window (warp-honest as before).
        from vnp_sim.engineering.production import (
            PROP_SYNTH_J_PER_KG,
            chain_budget_kg,
            synth_plan,
            synth_refusal,
        )

        # An empty hold/bay is the more fundamental refusal -- it stays
        # "nothing_to_refine" whatever the window state is (the honest
        # disambiguation the bot contract pins).
        if want <= 1e-9 or space <= 1e-9:
            return self._fail(ship, "nothing_to_refine")
        # B-1 (canon §21): the KIND and the WATER are read BEFORE the
        # budget so the LH2-measured window pays the SUM of the named
        # stage energies (S1..S6) -- the same ONE window, the honest
        # per-kg price (V-10). Every legacy degenerate (storable,
        # unmeasured crust, dry refusal) keeps the registered
        # PROP_SYNTH_J_PER_KG basis -- byte-identical books.
        kind = ship.synth_product_kind()
        water = self.crust_water_wt(ship.planet_id) if ship.planet_id else None
        # B-1 (canon §21.3): the HOLD's ORE-MIX share (the parcel books;
        # the unbooked ore keeps the body's registered fallback).
        from vnp_sim.engineering.production import hold_ore_water_share

        water = hold_ore_water_share(ship, water)
        if kind == "LH2" and water is not None and water > 0.0:
            from vnp_sim.engineering.prop_stages import stage_energy_j_per_kg

            synth_j_per_kg = stage_energy_j_per_kg(water)
            # GEO-6 (gated): the structural-water premium rides the SAME
            # window basis (the mineral-bound share of the booked water;
            # the staged module stays VERBATIM -- TZ 29.1).
            from vnp_sim.engineering.refinery import (
                books_active as _TM,
            )
            from vnp_sim.engineering.refinery import (
                ship_water_class_mix as _wclasses,
            )
            from vnp_sim.engineering.refinery import (
                water_class_premium_j_per_kg_h2o as _wprem,
            )

            if _TM():
                # GEO-12 slice 2 (TZ 62.10): the water-CLASS premium
                # (see refine_propellant -- the exact reduction to the
                # GEO-6 binary premium for today's books, pinned).
                _pl = self.planet(ship.planet_id) if ship.planet_id else None
                _temp = getattr(_pl, "temp_c", None) if _pl is not None else None
                _prem_j = _wprem(_wclasses(ship, _temp))
                if _prem_j > 0.0 and water > 0.0:
                    from vnp_sim.engineering.prop_stages import staged_plan

                    _ppr = staged_plan(water).product_per_ore
                    if _ppr > 0.0:
                        synth_j_per_kg += _prem_j * (
                            (1.0 / _ppr) * float(water)
                        )
        else:
            synth_j_per_kg = PROP_SYNTH_J_PER_KG
        budget = chain_budget_kg(
            ship, self.tick, synth_j_per_kg, self._chain_flux(ship)
        )
        if budget <= 1e-9:
            return self._fail(ship, "plant_busy")
        # B-3: the substance plan (the bus kind x the local crust).
        plan = synth_plan(kind, water)
        if plan is None:
            # the honest refusal BEFORE any book moves (dry crust / not
            # mineable); refusals never stamp the window (3-R).
            return self._fail(ship, synth_refusal(kind, water))
        staged_books: dict[str, Any] | None = None
        if kind in ("", "storable") or water is None:
            # the exact legacy class-C path (1:1) -- byte-identical. An
            # UNMEASURED crust keeps the same 1:1 degenerate for EVERY
            # kind (the pre-N26 convention: the conversion does not
            # depend on a chemistry the body never declared).
            conv = max(0.0, min(want, space, budget))
            # B-2: as above -- the conversion cannot exceed what the tanks
            # can still place; the difference stays honest ore in the hold.
            if ship.stage_families:
                conv = min(conv, ship.stage_fill_room_kg())
            if conv <= 1e-9:
                return self._fail(ship, "nothing_to_refine")
            ship.hold_kg -= conv
            ship.fill_stage_tanks(conv)
            ore_kg = conv
            o2_kg = 0.0
            vented_o2 = 0.0
        else:
            # B-1 (canon §21): the STAGED chain -- the batch sizes on the
            # NET yields (the eta chain NEVER tuned back to the old 9:1);
            # the O2 book splits honestly: o2_kg is the GROSS
            # electrolyzer byproduct, lox_kg the NET deliverable after
            # the separation/liquefaction losses; S8 flashes the line at
            # the placement (chilldown, booked); the LOX slot overflow
            # VENTS with an event + the additive o2_vented_kg book.
            from vnp_sim.engineering import prop_stages

            chain = prop_stages.staged_plan(water)
            room_kg = ship.stage_kind_room_kg(kind)
            conv = max(0.0, min(want * chain.product_per_ore, space, budget, room_kg))
            if conv <= 1e-9:
                return self._fail(ship, "nothing_to_refine")
            ore_kg = conv / chain.product_per_ore
            lox_kg = ore_kg * chain.lox_per_ore
            o2_kg = ore_kg * chain.o2_gross_per_ore
            reject_kg = ore_kg * chain.reject_per_ore
            chill_f = prop_stages.chilldown_kg(conv)
            chill_o = prop_stages.chilldown_kg(lox_kg)
            ship.hold_kg -= ore_kg
            _placed_f, placed_o2 = ship.fill_stage_products(
                conv - chill_f, lox_kg - chill_o
            )
            vented_o2 = (lox_kg - chill_o) - placed_o2
            if vented_o2 > 0.0:
                ship.o2_vented_kg = (
                    float(getattr(ship, "o2_vented_kg", 0.0)) + vented_o2
                )
                self._emit("O2_VENTED", ship_id=ship_id, kg=round(vented_o2, 3))
            staged_books = {
                "lox_kg": round(lox_kg, 3),
                "reject_kg": round(reject_kg, 3),
                "chilldown_kg": round(chill_f + chill_o, 3),
            }
        # PHASE 7 deeper: the p-smelter draws the partitions ore-first too
        # (the honest feed order; a no-op unless the split exists).
        from vnp_sim.engineering.production import rebalance_after_take

        rebalance_after_take(ship, ore_kg)
        # PHASE 7 slice: the same smelter WEARS here too (one plant, one
        # ledger; accrual ungated, consumers gated). B-3: the wear follows
        # the ORE processed (the rock is the physical feed).
        from vnp_sim.engineering.quality import SMELTER_WEAR_PER_KG

        ship.plant_wear = min(1.0, ship.plant_wear + ore_kg * SMELTER_WEAR_PER_KG)
        # The synth IS chain-class bus work: bank the reactor window and
        # stamp (the 3-R single-bookkeeping pattern; refusals never stamp).
        self._bank_reactor_chain_work(ship)
        ship.chain_tick = self.tick
        ship.burn_draw_w_s = 0.0
        ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        ship.refine_tick = self.tick  # telemetry: the last synth harvest
        self._emit(
            "ISRU_REFINED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            kg=round(conv, 3),
            fuel_kg=round(ship.fuel_kg, 1),
            # B-3 additive fields (the class-C path keeps the same numbers:
            # ore == kg, zero byproduct).
            ore_kg=round(ore_kg, 3),
            o2_kg=round(o2_kg, 3),
            vented_o2_kg=round(vented_o2, 3),
            # B-1 additive fields, ONLY on the staged path (the class-C
            # payload is byte-identical): the net LOX deliverable, the
            # purify reject return, the S8 line flash.
            **(staged_books or {}),
        )
        return True

    def load_depot(self, ship_id: str, kg: float | None = None) -> bool:
        """LANDED housekeeping: move depot stock into the hold.

        The landed bus is parked AT the landing site -- the depot pile is
        the base store. recall() has always loaded the hold from the depot
        at ascent; but a mother that needs 125 t for a child while the
        trickle-fed depot only ever held it in slices could never afford
        the ascent that came bundled with the only loading path. This is
        the same ledger without the rocket attached.
        """
        ship = self.ships[ship_id]
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        surface = self.get_surface(ship.planet_id)
        space = ship.hold_cap_kg - ship.hold_kg
        depot_total = sum(surface.stored_kg.values())
        want = depot_total if kg is None else min(float(kg), depot_total)
        load = max(0.0, min(want, space))
        if load <= 1e-9:
            return self._fail(ship, "nothing_to_load")
        got = surface.draw_depot(load)
        if got <= 1e-9:
            return self._fail(ship, "nothing_to_load")
        ship.hold_kg += got
        # PHASE 7 deeper: depot mass enters the ONE hold as raw ore.
        # B-1 (canon §21.3): the PARCEL WATER BOOKS ride the depot -> hold
        # move (the drawn batch's booked parts).
        # GEO-6: the drawn batch's COMPOSITION table and STRUCTURAL water
        # ride the same move (the B-1 pattern extended; no-ops empty).
        from vnp_sim.engineering import refinery as _ref
        from vnp_sim.engineering.production import add_ore

        _hb = getattr(surface, "_last_draw_book", None) or {}
        _hc = getattr(surface, "_last_draw_contained", None) or {}
        _ht = getattr(surface, "_last_draw_typed", None) or {}
        _hs = getattr(surface, "_last_draw_struct", None) or {}
        _hd = getattr(surface, "_last_draw_dep", None) or {}
        _cont_total: dict[str, float] = {}
        for _tbl in _hc.values():
            _ref.mix_contained(_cont_total, _tbl)
        # MFG-1 (night 75, TZ 5.3): the drawn batch's DEPOSIT provenance
        # ({deposit id: kg}, aggregated over the drawn kinds -- the GEO-12
        # parcel-provenance chain's ship-side continuation).
        _dep_total: dict[str, float] = {}
        for _tbl in _hd.values():
            for _did, _kg in sorted(_tbl.items()):
                _dep_total[_did] = _dep_total.get(_did, 0.0) + float(_kg)
        add_ore(
            ship,
            got,
            sum(b for b, _ in _hb.values()),
            sum(w for _, w in _hb.values()),
            water_struct_kg=sum(_hs.values()),
            contained=(_cont_total or None),
            typed_kg=sum(_ht.values()),
            dep=(_dep_total or None),
        )
        surface.export_mass(got)
        self._emit(
            "DEPOT_LOADED",
            ship_id=ship_id,
            planet_id=ship.planet_id,
            kg=round(got, 3),
            hold_kg=round(ship.hold_kg, 1),
        )
        return True

# --- late module binding (the namespace seam; see the module docstring) ------
import vnp_sim.universe.sim as _sim  # noqa: E402  (bottom: breaks the cycle)
