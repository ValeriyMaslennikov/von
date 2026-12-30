"""Fleet lifecycle of the VON probes: deploy, recall, refit, death (P3-T5).

phase_plan_1_3.md P3-T5 (approved 2026-12-08): the ship-lifecycle zone of
the sim.py monolith moved VERBATIM into this FleetMixin that SimState
inherits (move-don't-rewrite, golden-slice digest must be bit-identical):

- deploy / recall: the powered descent and the honest Meshchersky ascent
  (PHYS stage 10 surface_burn_ticket), rover hardware bookkeeping (DRONE-F:
  the rover is an independent craft that can die on its own; the next
  landing fabricates a replacement), depot loading (2026-12-04: the pilot
  chooses the ore load), the PHYS stage 12 leak surcharge riding the ticket;
- jettison: the 2026-12-03 cargo lock fix -- a real mass-dump, never an
  ore->fuel trick, the mass leaves the books;
- _announce_module_failures / _leak_kg / _charge_leak: the PHYS stage 12
  per-component failure emission and the seal-leak ledger;
- _refit_cost_kg / _tank_seal_kit_kg / refit_drive: the PHYS stage 7
  overhaul priced per module at its own mass, with the PHYS stage 11 bench
  acceptance fire for every replaced module (a defect found here seeds the
  new ledger -- refit is honest, not a magic reset; bus wear never resets);
- _check_fleet_mortality: the PHYS stage 7 terminal bus death (death is
  terminal and visible in the viewer's genealogy, PLAN 4.8);
- _bench_new_drive: the PHYS stage 11 acceptance fire (real propellant,
  deterministic verdict through a registry stream, I-3);
- _arrive: the arrival resolution (orbit insertion, hops, visited stars).

Move seams (the ONLY deviations from verbatim, each a count-checked
rewrite): the sim.py namespace seam -- _sim.rover_unit_id, _sim.
_engine_module_kg, _sim._tank_kg_per_prop stay in sim.py because staying
code (bot observation, travel) uses them too and runtime patching of
sim.py attributes must keep working; ENGINE_ROSTER is imported from
propulsion (the historical sim.ENGINE_ROSTER name IS this object, imported
un-copied); the DeterministicRng import stays lazy exactly where it was.

Pure fleet bookkeeping: no wall clocks (I-5); every random draw goes
through registry streams (I-3); no protocol change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS
from vnp_sim.universe import navigation
from vnp_sim.universe.catalog import TICKS_PER_YEAR
from vnp_sim.universe.genome import tech_level
from vnp_sim.universe.navigation import correction_dv_ms
from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    ENGINE_SERVICE_FRACTION,
    REACTOR_FAIL_FRACTION,
    REACTOR_RATED_S,
    Engine,
    bench_acceptance,
    bench_defect_p,
    family_defect_factor,
    hop_duration_s,
    ignition_burn_kg,
    reactor_alive_blocks,
    reactor_supply_w,
    safe_fill_cap_kg,
    staged_burn_from_ignition,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
    surface_burn_ticket_seq_ignition,
)
from vnp_sim.universe.propulsion import (
    ENGINES as ENGINE_ROSTER,
)

if TYPE_CHECKING:  # hints only: a runtime sim import here would be a cycle
    from vnp_sim.universe.sim import Ship


class FleetMixin:
    """Ship lifecycle methods of SimState (deploy/recall/refit/death)."""

    def deploy(self, ship_id: str) -> bool:
        """ORBITING -> LANDED; the descent costs fuel (deorbit + landing burn).

        PHYS stage 10: delta-v is the HONEST powered-landing ticket
        (propulsion.surface_burn_ticket, phase="landing"): gravity losses
        from the craft's real stack and cluster thrust on top of the orbital
        speed (airless body: propulsive descent, no aerobraking). The same
        family of formulas the owner's launch_vehicle.cpp integrates.

        DRONE-F: the rover may be away on a hop of its own. Then the probe bus
        lands WITHOUT it (the rover keeps working on its planet) — deploy is
        the ship's landing, not the rover's spawn, and they reunite when the
        ship lands where the rover already works.
        """
        ship = self.ships[ship_id]
        if ship.state != "ORBITING":
            return self._fail(ship, "not_in_orbit")
        if ship.engine_worn_out:
            return self._fail(ship, "engine_worn_out")
        # N24 (TZ-UNIVERSE-REALISM section 2): gas/ice giants have NO solid
        # surface (NSSDC surface pressure ">>1000 bar" -- the atmosphere
        # thickens into the fluid interior; the Galileo probe died at 22
        # bar). The refusal comes BEFORE any fuel pricing: it is the
        # world's nature, not the craft's budget. Orbiting stays legal.
        planet = self._ship_planet(ship)
        if not planet.landable:
            return self._fail(ship, "no_solid_surface")
        # Э8 -> PHASE 3-T -> CORE-1 variant A (TZ-SIM-DEEPENING §16 п.2):
        # an electric bus pays the burn's kW before it prices anything (the
        # array at THIS world's flux -- the honest first answer). The demand
        # is the BUS stage's own: the landing fires the bus engines only
        # (the Q1 semantics) -- a power-starved ion cruise stage does not
        # gate a chemical landing anymore, and an all-electric stack pays
        # only the firing stage's demand. A zero supply refuses outright; a
        # partial supply THROTTLES: the booked electric descent thrust scales
        # by theta and the honest landing ticket re-prices (gravity losses
        # rise) -- the TWR answer where thrust, not power, is the real limit.
        # Uniform craft: the demand is index-independent (bit-identical).
        theta = self._burn_throttle(ship, ship.bus_stage_index)
        if theta <= 0.0:
            return self._fail(ship, "insufficient_power")
        # N45 (C-No.2, canon 16.3): the burn-window thermal gate -- the
        # landing fires the BUS stage alone, and a bus past its radiator
        # rating (333.15 K, the bank's own 60 C temp_max) refuses BEFORE
        # any pricing. An all-chemical/NTR firing set reads waste exactly
        # 0.0 and the gate is provably inert (the demand-zero fast path).
        from vnp_sim.engineering import bus_thermal

        if bus_thermal.burn_overhot(
            ship, ship.bus_stage_index, theta, self._chain_flux(ship)
        ):
            return self._fail(ship, "bus_overtemp")
        if not ship.rover_available:
            return self._fail(ship, "no_rover_aboard")
        surface = self.get_surface(ship.planet_id)
        rid = _sim.rover_unit_id(ship_id)
        # DRONE-F: the rover is an independent craft and it can DIE on its own
        # (energy starvation, a failed part). A dead rover is LOST wherever it
        # lies -- the wreck keeps its body mass (I-2) -- and the bus fabricates
        # a replacement on this landing: the probe is a self-replicating
        # factory, the same ledger path as the first deploy. Before this rule a
        # single rover accident permanently grounded a healthy starship.
        if ship.rover_planet_id not in ("", ship.planet_id):
            away = self.get_surface(ship.rover_planet_id)
            rover = away.units.get(rid)
            in_flight = rid in self.drone_flights
            lost = (rover is not None and not rover.alive) or (
                rover is None and not in_flight
            )
            if lost:
                self._emit(
                    "ROVER_LOST", ship_id=ship_id, planet_id=ship.rover_planet_id
                )
                ship.rover_planet_id = ""
        else:
            rover = surface.units.get(rid)
            if rover is not None and not rover.alive and ship.rover_planet_id:
                # The bus believed its rover was working here: report the loss
                # once. A known loss (rover_planet_id already "") stays silent.
                self._emit("ROVER_LOST", ship_id=ship_id, planet_id=ship.planet_id)
            if rover is not None and not rover.alive:
                ship.rover_planet_id = ""
        rover_away = ship.rover_planet_id not in ("", ship.planet_id)
        # 2026-12-04: a rover is HARDWARE the ship owns, not free mass. A
        # spare rolls off the ship's books (the surface books an IMPORT);
        # with no spares left the replicator bay fabricates a replacement
        # from hold stock at component-sum x loss — never out of nothing.
        planet = self._ship_planet(ship)
        # PHYS stage 10: the descent is priced by the HONEST powered-landing
        # model (gravity losses from the REAL stack and cluster thrust; the
        # old 1.0 x v_orb was the T->infinity ideal -- optimistic physics the
        # honesty audit replaced). Э3 facade: uniform ships keep the legacy
        # arguments; designed ships price the descent on their BUS stage
        # (surface_burn_params).
        # N51 (V-19, canon 23.1 Ф3): the FLY book -- the descent prices from
        # the REAL ignition stack (the whole tank rides down; the extra
        # content is dead mass the braking burn must arrest too). The old
        # pool-loaded form assumed the tank arrives empty at the target.
        ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
        # PHASE 3-T: the descent flies at the throttled electric thrust when
        # the array cannot cover the wall (the ticket re-prices with F_eff;
        # a non-electric booked family never scales -- bit-identical).
        if theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
            thrust_sur *= theta
        ticket = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + ship.fuel_kg,
            low_orbit_speed_ms(planet),
            thrust_sur,
            surface_gravity_ms2(planet),
            ue_sur,
            stages_sur,
            phase="landing",
        )
        if ticket is None:
            return self._fail(ship, "landing_impossible")
        dv_ms, fuel_req = ticket
        # The ship burns AS DESIGNED: a staged stack pays the staged
        # (sequential) price for the landing too -- same physics as hops.
        # PHYS stage 12 (§15): the leaking seal passes its share during the
        # descent as well -- the tank must cover priced + surcharge.
        leak = self._leak_kg(ship, fuel_req)
        if ship.fuel_kg + 1e-9 < fuel_req + leak:
            return self._fail(ship, "not_enough_fuel")
        # B-2: the landing fires the BUS stage only (Q1), so the ticket
        # must be covered by the BUS tank -- a rich auxiliary tank cannot
        # rescue a poor bus (no cross-feed exists, the independence rule).
        # Uniform: bus_stage_index 0 reads the pool itself -- bit-identical.
        if (
            ship.stage_families
            and ship.stage_fuel_kg(ship.bus_stage_index) + 1e-9 < fuel_req + leak
        ):
            return self._fail(ship, "not_enough_fuel")
        # N59 (canon §27.1): the hours' mass basis is captured BEFORE the
        # draw -- the SAME ignition stack the ticket priced (V-19's one
        # book: price == booking == debit == execution == hours). The old
        # call read ship.fuel_kg AFTER the draw and banked the descent on
        # the POST-LANDING mass (measured: 617.36 s instead of 777.06 s,
        # -20.6% under-aging -- the N55 comment/code divergence class).
        _ign_land = ship.dry_kg + ship.hold_kg + ship.fuel_kg
        ship.draw_stage_fuel(ship.bus_stage_index, fuel_req)
        # PHASE 3-T: the throttled electric booking banks the REAL duration
        # (t = dv*m0/F_eff = t_nominal/theta -- the 1/theta engine hours).
        # V-8b (TZ-SIM-DEEPENING §18): the descent draws the BUS stage's OWN
        # demand at ignition (the Q1 semantics -- the same number the
        # LANDING_BURN event publishes below); a chemical bus books exactly
        # 0.0 (the witness anchor).
        draw_demand_w = ship.electric_burn_demand_w(ship.bus_stage_index)
        # Slice 4 (TZ-STAGE-OBJECTS §6.3): the descent FIRES the BUS stage
        # only (its thrust, its ue, its demand since CORE-1 A) -- the hours
        # bank into THE BUS STAGE'S OWN book and the E6 credit names the bus
        # family. The old call banked every attached stage's book (the cruise
        # stage aged from burns it never performed -- the wrong-books class).
        # Uniform craft: bus_stage_index = 0 resolves to the legacy flat-book
        # whole-cluster branch (`not self.stage_families`) -- byte-identical.
        t_land = ship.burn_time_s(
            dv_ms,
            fuel_req,
            thrust_sur
            if theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index)
            else None,
            stage=ship.bus_stage_index,
            # N51 (V-19) + N59 (§27.1): the descent pushed the REAL stack
            # (the whole tank rode down -- the same m0 the ticket priced,
            # captured BEFORE the draw).
            ignition_mass_kg=_ign_land,
        )  # PHYS stage 3: landing-burn hours
        ship.book_burn_draw(theta, draw_demand_w, t_land)
        self._note_engine_service(
            ship, ship.bus_stage_index
        )  # Э6: the landing flew (no refusal)
        leak = self._charge_leak(ship, fuel_req, (ship.bus_stage_index,), (1.0,))
        self._announce_module_failures(ship)
        ship.state = "LANDED"
        # Э8 -> 3-T -> CORE-1 variant A (§16 п.2): the landing publishes the
        # kW it DREW -- the BUS stage's demand (theta x demand when
        # throttled, plus the additive `throttle` field; the unthrottled
        # event stream is byte-stable).
        burn_kw = ship.electric_burn_demand_w(ship.bus_stage_index) / 1000.0
        power_fields: dict[str, Any] = {}
        if burn_kw > 0.0:
            if theta < 1.0:
                power_fields["burn_power_kw"] = round(burn_kw * theta, 1)
                power_fields["throttle"] = round(theta, 3)
            else:
                power_fields["burn_power_kw"] = round(burn_kw, 1)
        self._emit(
            "LANDING_BURN",
            ship_id=ship_id,
            dv_kms=round(dv_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
            leaked_kg=round(leak, 1),
            **power_fields,
        )
        rover_verdict: str | None = None
        if rover_away or rid in self.drone_flights:
            # The rover works on another planet -- or is IN FLIGHT toward this
            # one (a duplicate fabrication here would collide with the import
            # at arrival). The bus lands alone either way.
            self._emit(
                "ROVER_AWAY",
                ship_id=ship_id,
                unit_id=rid,
                rover_planet_id=ship.rover_planet_id,
            )
        elif rid in surface.units and surface.units[rid].alive:
            ship.rover_planet_id = ship.planet_id
            self._emit(
                "ROVER_REDEPLOYED", ship_id=ship_id, unit_id=rid, planet_id=ship.planet_id
            )
        else:
            if rid in surface.units:
                # A dead corpse on this planet: drop the stale entry (the mass
                # is already in the wreck, the corpse carries nothing).
                del surface.units[rid]
            ship.rover_planet_id = ship.planet_id
            # TZ-SIM-DEEPENING §19 п.6: the rover line's GATE refusal
            # surfaces with its REASON (process_not_proven -- the same
            # string the recycling/wafer gates publish): the pilot learns
            # WHY the bay cannot build (proven machine-building practice
            # missing), not just that no rover appeared. The gate covers
            # ONLY the fabrication branch (no hull spare left -- a spare
            # deployment is not production work, the birth guarantee);
            # the other build refusals (mass sources, plant_busy) keep
            # no_rover_aboard.
            from vnp_sim.engineering.production import (
                PROD_CHAIN,
                rover_process_proven,
            )

            if (
                ship.rover_slots <= 0
                and PROD_CHAIN
                and not rover_process_proven(
                    getattr(self, "chain_service_record", None)
                )
            ):
                rover_verdict = "process_not_proven"
            elif not self._fabricate_rover(ship, surface, planet):
                # TZ §19 п.6: an ACCRUED build is a machine under
                # construction -- the honest "wait" verdict (the maintain
                # loop finishes it without pilot actions); the other build
                # refusals keep the legacy no_rover_aboard.
                if PROD_CHAIN and (
                    float(
                        getattr(ship, "rover_build_progress_kg", 0.0) or 0.0
                    )
                    > 1e-9
                ):
                    rover_verdict = "rover_in_build"
                else:
                    rover_verdict = "no_rover_aboard"
        if rover_verdict is not None:
            # H2 (night 23): once the wheels are down the landing is DONE and
            # irreversible -- state is LANDED, LANDING_BURN published, fuel
            # spent. The old `return self._fail(...)` told the pilot the
            # ACTION failed while the world had physically landed (verdict
            # contradicting the state; a pilot trusting it re-proposed deploy
            # and burned polls on not_in_orbit). The action now always
            # succeeds; the fabrication verdict travels in last_result +
            # ROVER_FAB_FAILED so the pilot can still branch on the cause.
            ship.last_result = rover_verdict
            self._emit(
                "ROVER_FAB_FAILED",
                ship_id=ship_id,
                unit_id=rid,
                reason=rover_verdict,
            )
        self._emit("SHIP_LANDED", ship_id=ship_id, planet_id=ship.planet_id)
        return True

    def recall(self, ship_id: str, hold_kg: float | None = None) -> bool:
        """LANDED -> ORBITING: rover boards (if here); hold loads ore; ISRU.

        `hold_kg` (optional): how much ore the pilot actually wants in the
        hold for this trip (0 .. hold_cap - hold). The default fills the bay
        to capacity. A pioneer that needs no balast loads nothing and buys a
        much cheaper ticket; a builder loads exactly the child's ore price
        (the old unconditional fill-to-cap made every ascent heavier and
        every ticket bigger than the plan -- bug fix 2026-12-04).

        DRONE-F: the rover is an independent craft. If it is away on its own
        hop, the probe bus ascends WITHOUT it (the rover keeps working on its
        planet; the ship reunites with it by landing there later). A rover
        that died on THIS surface is lost, as before.
        """
        ship = self.ships[ship_id]
        if ship.state != "LANDED":
            return self._fail(ship, "not_landed")
        if ship.engine_worn_out:
            # PHYS stage 7: no ascent with a spent drive. The ore stays on
            # the depot (nothing was loaded yet) -- the craft mines on and
            # pays for its overhaul (refit) instead.
            return self._fail(ship, "engine_worn_out")
        # Э8 -> PHASE 3-T -> CORE-1 variant A (§16 п.2): the ascent of an
        # electric bus pays the kW first (the array at THIS world's flux);
        # the demand is the BUS stage's own (the climb fires the bus engines
        # only -- a power-starved ion cruise stage does not gate the
        # ascent). A zero supply refuses outright, a partial supply
        # throttles the booked electric climb thrust (the fill line and the
        # ticket below honestly re-price with F_eff).
        theta = self._burn_throttle(ship, ship.bus_stage_index)
        if theta <= 0.0:
            return self._fail(ship, "insufficient_power")
        # N45 (C-No.2, canon 16.3): the ascent's burn-window thermal gate --
        # the climb fires the BUS stage alone; a bus past its radiator
        # rating refuses BEFORE the rover boards or any ore loads. An
        # all-chemical/NTR bus reads waste exactly 0.0: the gate is inert
        # (the demand-zero fast path -- the legacy paths bit-identical).
        from vnp_sim.engineering import bus_thermal

        if bus_thermal.burn_overhot(
            ship, ship.bus_stage_index, theta, self._chain_flux(ship)
        ):
            return self._fail(ship, "bus_overtemp")
        surface = self.get_surface(ship.planet_id)
        rid = _sim.rover_unit_id(ship_id)
        rover = surface.units.get(rid)
        if rover is not None and rover.alive:
            for kind, kg in sorted(rover.cargo.items()):
                surface.stored_kg[kind] = surface.stored_kg.get(kind, 0.0) + kg
            rover.cargo.clear()
            # The rover's leftover propellant is pumped back into the bus (the
            # same substance, one fuel line): the ISRU work it did on the
            # surface must not vanish with the boarding unit. Overflow beyond
            # the ship's tank vents (propellant is fleet-level, off-ledger).
            # B-11 (TZ-CORE-1-VARIANT-B §15, night 40 -- the registered §9.1
            # п.1 leftover): on a DESIGNED stack the pump-back is
            # SUBSTANCE-CHECKED. The rover's tank holds the drone row's own
            # kind (DRONE_TANK_KIND, the Pewee LH2); its leftover propellant
            # can only enter tanks BUILT for that substance (the B-3 room /
            # B-5b kined fill pair the synthesis itself uses). A
            # storable-only stack places nothing (room 0 -> no event; the
            # leftover vents at boarding -- the registered fleet-propellant
            # class-C, the comment below stands). Uniform ships keep the
            # exact legacy expressions, byte-identical (the anchors).
            from vnp_sim.engineering.drone import DRONE_TANK_KIND

            if ship.stage_families and getattr(ship, "stage_structs", ()):
                room = ship.stage_kind_room_kg(DRONE_TANK_KIND)
                moved = min(rover.fuel_kg, room)
                if moved > 0:
                    placed = ship.fill_stage_tanks(moved, kind=DRONE_TANK_KIND)
                    rover.fuel_kg -= placed
                    self._emit(
                        "ROVER_FUEL_TRANSFERRED",
                        ship_id=ship_id,
                        unit_id=rid,
                        fuel_kg=round(placed, 1),
                    )
            else:
                room = max(0.0, ship.fuel_cap_kg - ship.fuel_kg)
                moved = min(rover.fuel_kg, room)
                if moved > 0:
                    placed = ship.fill_stage_tanks(moved)
                    rover.fuel_kg -= placed
                    self._emit(
                        "ROVER_FUEL_TRANSFERRED",
                        ship_id=ship_id,
                        unit_id=rid,
                        fuel_kg=round(placed, 1),
                    )
            boarded = surface.units[rid]
            surface.export_unit(rid)  # body mass leaves the planet's books
            # 2026-12-04: the boarding rover is hardware AGAIN — its mass
            # returns to the ship's dry books (it left them at deploy).
            ship.dry_kg += boarded.body_mass_kg
            # TZ-STAGE-OBJECTS slice 2: on a DESIGNED ship the rover rides the
            # BUS stage (the hull's component bay lives there per R2) -- the
            # sum-of-structures invariant holds to the gram.
            structs = getattr(ship, "stage_structs", ())
            if structs:
                structs[-1].dry_kg += boarded.body_mass_kg
            ship.rover_slots += 1
            ship.rover_planet_id = ""  # the rover is aboard again
            self._emit("ROVER_RECALLED", ship_id=ship_id, unit_id=rid)
        elif ship.rover_planet_id not in ("", ship.planet_id):
            away = self.get_surface(ship.rover_planet_id)
            away_rover = away.units.get(rid)
            if away_rover is not None and not away_rover.alive:
                # The rover craft died where it worked: it is lost, and the
                # next deploy will fabricate a replacement (see deploy()).
                self._emit(
                    "ROVER_LOST", ship_id=ship_id, planet_id=ship.rover_planet_id
                )
                ship.rover_planet_id = ""
            else:
                # Working on another planet of this system: it stays there.
                self._emit(
                    "ROVER_AWAY",
                    ship_id=ship_id,
                    unit_id=rid,
                    rover_planet_id=ship.rover_planet_id,
                )
        else:
            # The rover died on this planet (or was never aboard): the loss
            # is reported ONCE (when the corpse is actually here) -- the
            # NEXT LANDING FABRICATES A REPLACEMENT (the probe is a self-
            # replicating factory). rover_available stays True -- a rover
            # accident must not permanently ground the ship. The event used
            # to fire on every recall attempt (48x in 11 sim years in the
            # frozen-fleet diagnosis): now only a real corpse reports.
            ship.rover_planet_id = ""
            corpse = surface.units.get(rid)
            if corpse is not None and not corpse.alive:
                self._emit("ROVER_LOST", ship_id=ship_id, planet_id=ship.planet_id)
        # 1) Cargo: depot ore -> hold (the pilot's planned load, capped by the bay).
        hold_space = max(0.0, ship.hold_cap_kg - ship.hold_kg)
        want_hold = hold_space if hold_kg is None else max(0.0, min(float(hold_kg), hold_space))
        hold_load = self._take_from_depot(surface, want_hold)
        ship.hold_kg += hold_load
        # PHASE 7 deeper: depot mass enters the ONE hold as raw ore.
        # B-1 (canon §21.3): the PARCEL WATER BOOKS ride the depot -> hold
        # move (the drawn batch's booked parts; the unbooked share keeps
        # the body's registered fallback).
        # GEO-6: the drawn batch's COMPOSITION table and STRUCTURAL water
        # ride the same move (the B-1 pattern extended; no-ops empty).
        from vnp_sim.engineering import refinery as _ref
        from vnp_sim.engineering.production import add_ore

        _hb = getattr(surface, "_last_draw_book", None) or {}
        _hc = getattr(surface, "_last_draw_contained", None) or {}
        _ht = getattr(surface, "_last_draw_typed", None) or {}
        _hs = getattr(surface, "_last_draw_struct", None) or {}
        _cont_total: dict[str, float] = {}
        for _tbl in _hc.values():
            _ref.mix_contained(_cont_total, _tbl)
        add_ore(
            ship,
            hold_load,
            sum(b for b, _ in _hb.values()),
            sum(w for _, w in _hb.values()),
            water_struct_kg=sum(_hs.values()),
            contained=(_cont_total or None),
            typed_kg=sum(_ht.values()),
        )
        # 2) ISRU: depot ore -> propellant, pumped into the tanks BEFORE
        #    ignition (you fill up on the surface, then launch). PHYS stage 10:
        #    the FUEL LINE tops the tank only to the fill the stack can still
        #    LIFT (safe_fill_cap_kg: T = ASCENT_TWR_FILL_MIN on dry + hold +
        #    fuel) -- a real launch vehicle is fueled to its liftoff margin,
        #    not to a number a blind constant used to mask. A stack that
        #    cannot reach the margin even dry simply gets no fuel here and is
        #    refused honestly at ignition below.
        planet = self._ship_planet(ship)
        g_ms2 = surface_gravity_ms2(planet)
        # PHASE 3-T: the fuel line tops up only to what the THROTTLED
        # cluster can still lift (T = 1.15 on F_eff) -- an electric bus on
        # partial power cannot fill past its throttled liftoff margin.
        fill_thrust = ship.thrust_n
        if theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
            fill_thrust *= theta
        fill_cap = safe_fill_cap_kg(
            ship.dry_kg + ship.hold_kg, fill_thrust, g_ms2
        )
        # V-13 closed (TZ-PHYSICAL-ENGINEERING-REALISM §7.4/D-8, 2026-12-28):
        # the fuel line no longer converts the WHOLE depot instantaneously --
        # ore -> propellant pays the sourced synthesis energy (216 MJ/kg)
        # out of the SAME bus window every chain action paces with. The
        # launch line tops off ONE open window's worth (the ship's plant
        # has been synthesizing the bulk DURING the stay: the pilot's
        # load_depot + refine cycle; see D-8 in the master program doc).
        # What the window cannot synthesize stays honest ore in the depot.
        from vnp_sim.engineering.production import (
            PROP_SYNTH_J_PER_KG,
            chain_budget_kg,
            synth_plan,
        )

        # B-1 (canon §21): the kind/water read BEFORE the window budget so
        # the LH2-measured launch line pays the SUM of the named stage
        # energies (S1..S6) out of the SAME ONE window (V-10) -- every
        # legacy degenerate keeps the registered PROP_SYNTH basis
        # bit-identical.
        kind = ship.synth_product_kind()
        water = self.crust_water_wt(ship.planet_id)
        # B-1 (canon §21.3): the DEPOT MIX share for the projection (the
        # mined parcels carry their own share; the unbooked pile keeps
        # the body's registered fallback).
        if water is not None:
            water = surface.depot_water_share(water)
        if kind == "LH2" and water is not None and water > 0.0:
            from vnp_sim.engineering.prop_stages import stage_energy_j_per_kg

            synth_j_per_kg = stage_energy_j_per_kg(water)
            # GEO-6 (gated): the structural-water premium rides the same
            # window basis (the booked parcel water's mineral-bound
            # share; the staged module stays VERBATIM -- TZ 29.1).
            from vnp_sim.engineering.refinery import (
                books_active as _TM,
            )
            from vnp_sim.engineering.refinery import (
                structural_premium_j_per_kg_h2o as _prem,
            )

            if _TM():
                from vnp_sim.engineering.production import hold_ore_struct_share

                _sf = hold_ore_struct_share(ship)
                if _sf > 0.0:
                    from vnp_sim.engineering.prop_stages import staged_plan

                    _ppr = staged_plan(water).product_per_ore
                    if _ppr > 0.0:
                        synth_j_per_kg += _prem(_sf) * (
                            (1.0 / _ppr) * float(water)
                        )
        else:
            synth_j_per_kg = PROP_SYNTH_J_PER_KG
        synth_cap = chain_budget_kg(
            ship, self.tick, synth_j_per_kg, self._chain_flux(ship)
        )
        # B-3 / V-11 (cycle 4 2026-12-35): the fuel line is SUBSTANCE-AWARE
        # like every other conversion seam -- the product kind is the bus
        # stage's declared tank kind; a refused plan (dry crust for an LH2
        # bus, xenon) synthesizes NOTHING here and the honest ascent gate
        # below prices the launch on the tank the ship actually has.
        plan = synth_plan(kind, water)
        staged_books: dict[str, Any] | None = None
        # B-2: the tanks take only what the FILL POLICY can still place
        # (bus first, auxiliaries in ascending order; carried tanks hold).
        # Uniform: the room IS the pool headroom -- the exact legacy min()
        # and the same depot draw. Designed: what the tanks cannot take
        # stays honest ore in the depot.
        if plan is not None and (kind in ("", "storable") or water is None):
            # the exact legacy terms -- byte-identical (ore == product; an
            # unmeasured crust keeps the 1:1 degenerate for every kind).
            headroom = (
                ship.stage_fill_room_kg()
                if ship.stage_families
                else min(
                    ship.fuel_cap_kg - ship.fuel_kg,
                    max(0.0, fill_cap - ship.fuel_kg),
                    synth_cap,
                )
            )
            fuel_load = self._take_from_depot(
                surface,
                min(
                    ship.fuel_cap_kg - ship.fuel_kg,
                    max(0.0, fill_cap - ship.fuel_kg),
                    synth_cap,
                    headroom,
                ),
            )
            placed_fuel = fuel_load
            drawn_ore = fuel_load
            vented_o2 = 0.0
            ship.fill_stage_tanks(fuel_load)  # the B-2 fill policy (verbatim)
        elif plan is not None:
            # B-1 (canon §21): the STAGED batch -- the pool/TWR terms stay
            # POOL terms (the stack must still LIFT what the line places),
            # the batch sizes in PRODUCT kg on the NET staged yields and
            # the depot gives the ORE feed; S8 flashes the line at the
            # placement (chilldown, booked); the O2 byproduct (NET LOX)
            # places into the LOX slots within the pool headroom, the
            # excess VENTS with an event + the additive o2_vented_kg book.
            from vnp_sim.engineering import prop_stages

            chain = prop_stages.staged_plan(water)
            pool_room = min(
                ship.fuel_cap_kg - ship.fuel_kg,
                max(0.0, fill_cap - ship.fuel_kg),
            )
            product = min(
                pool_room, synth_cap, ship.stage_kind_room_kg(kind)
            )
            drawn_ore = 0.0
            placed_fuel = 0.0
            vented_o2 = 0.0
            staged_books = None
            if product > 0.0:
                drawn_ore = self._take_from_depot(
                    surface, product / chain.product_per_ore
                )
                if drawn_ore > 0.0:
                    # B-1 (canon §21.3): the batch follows the ORE it
                    # actually drew, re-priced on the ACTUAL drawn mix
                    # (the sequential drain is not the pile's average);
                    # the window's energy re-caps the product at the
                    # ACTUAL stage sum, the unprocessed ore RETURNS to
                    # the depot with its books (put_depot_part -- never
                    # a silent overdraw, never a silent mass loss).
                    _actual = surface.last_draw_water_share(
                        self.crust_water_wt(ship.planet_id)
                    )
                    if _actual <= 0.0:
                        surface.put_depot_exact()
                        drawn_ore = 0.0
                    else:
                        chain = prop_stages.staged_plan(_actual)
                        product = drawn_ore * chain.product_per_ore
                        _window_j = synth_cap * synth_j_per_kg
                        _cap_product = (
                            _window_j / chain.energy_j_per_kg_product
                            if chain.energy_j_per_kg_product > 0.0
                            else product
                        )
                        if product > _cap_product:
                            _processed = _cap_product / chain.product_per_ore
                            surface.put_depot_part(drawn_ore - _processed)
                            drawn_ore = _processed
                            product = _cap_product
                    if drawn_ore > 0.0:
                        lox_kg = drawn_ore * chain.lox_per_ore
                        reject_kg = drawn_ore * chain.reject_per_ore
                        o2_kg = drawn_ore * chain.o2_gross_per_ore
                        chill_f = prop_stages.chilldown_kg(product)
                        chill_o = prop_stages.chilldown_kg(lox_kg)
                        # the pool/TWR terms stay POOL terms: place the
                        # product FIRST (its slot caps it), then the O2
                        # by the pool headroom the PLACED product actually
                        # consumed (a full LH2 slot frees the whole pool
                        # room for the LOX -- the stack still lifts only
                        # what entered the tanks)
                        placed_f, _partial = ship.fill_stage_products(
                            product - chill_f, 0.0
                        )
                        o2_room = max(0.0, pool_room - placed_f)
                        _, placed_o2 = ship.fill_stage_products(
                            0.0, min(lox_kg - chill_o, o2_room)
                        )
                        placed_fuel = placed_f + placed_o2
                        vented_o2 = (lox_kg - chill_o) - placed_o2
                        if vented_o2 > 0.0:
                            ship.o2_vented_kg = (
                                float(getattr(ship, "o2_vented_kg", 0.0)) + vented_o2
                            )
                            self._emit(
                                "O2_VENTED", ship_id=ship_id, kg=round(vented_o2, 3)
                            )
                        staged_books = {
                            "lox_kg": round(lox_kg, 3),
                            "o2_gross_kg": round(o2_kg, 3),
                            "reject_kg": round(reject_kg, 3),
                            "chilldown_kg": round(chill_f + chill_o, 3),
                        }
        else:
            # a refused plan: no conversion on this body (the honest
            # reason reaches the bot through the refine seams; the launch
            # itself is priced below on the tank the ship actually has).
            fuel_load = 0.0
            drawn_ore = 0.0
            placed_fuel = 0.0
            vented_o2 = 0.0
        if drawn_ore > 0.0:
            # The synth IS chain-class bus work: bank + stamp the window
            # (3-R pattern; the reactor aged while producing this energy).
            self._bank_reactor_chain_work(ship)
            ship.chain_tick = self.tick
            ship.burn_draw_w_s = 0.0
            ship.zbo_draw_w_s = 0.0  # N43: the coolers' window closes with it
        if hold_load > 0 or drawn_ore > 0:
            surface.export_mass(hold_load + drawn_ore)
            self._emit(
                "DEPOT_LOADED",
                ship_id=ship_id,
                ore_kg=round(hold_load, 3),
                fuel_kg=round(placed_fuel, 3),
                # B-3 additive: the ORE the line consumed and the vented
                # byproduct (the storable path: drawn == placed, vent 0).
                drawn_ore_kg=round(drawn_ore, 3),
                vented_o2_kg=round(vented_o2, 3),
                # B-1 additive, ONLY on the staged path (the class-C
                # payload is byte-identical).
                **(staged_books or {}),
            )
        # 3) Ascent burn -- HONEST Meshchersky launch (PHYS stage 10): the
        #    gravity losses are priced from the craft's REAL ignition stack
        #    (dry + hold + the loaded pool) and its REAL cluster thrust; the
        #    ticket is the fixed point "pool -> stack -> dv -> pool" exactly
        #    like the drone hop plan (PHYS stage 9). The old 1.3x constant
        #    masked unlaunchable stacks (T = 0.55-0.84 on catalog worlds).
        # Night 25 (owner directive: "staging -- Earth is not a bad
        # cradle"): a DESIGNED stack lifts off BOTTOM-UP like a real
        # launch vehicle -- the liftoff stage's thrust prices the climb's
        # gravity losses, the fuel side walks the per-stage sequence
        # (surface_burn_ticket_seq). Uniform ships keep the legacy
        # single-family ticket bit-identically.
        # N51 (V-19, canon 23.1 Ф3): the FLY book -- the climb prices from the
        # REAL ignition stack (dry + hold_loaded + the tank AFTER the fuel
        # line topped it): every kilogram that survives the climb to orbit
        # is dead mass the liftoff must carry. The pool-loaded form priced
        # only the burn's own pool.
        basis = ship.ascent_burn_basis()
        if basis is not None:
            thrust_lift, j_lift, ue_seq, fracs = basis
            # PHASE 3-T (the liftoff stage's own family): the climb runs
            # at the throttled electric thrust -- T <= K(T) honestly
            # answers too_heavy_to_lift where thrust, not power, limits.
            if theta < 1.0 and ship.stage_family_electric(j_lift):
                thrust_lift *= theta
            ticket = surface_burn_ticket_seq_ignition(
                ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                low_orbit_speed_ms(planet),
                thrust_lift,
                g_ms2,
                ue_seq,
                fracs,
                phase="ascent",
            )
        else:
            ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
            # PHASE 3-T: the climb runs at the throttled electric thrust (the
            # ticket re-prices with F_eff; T <= K(T) honestly answers
            # too_heavy_to_lift where thrust, not power, is the real limit).
            if theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
                thrust_sur *= theta
            ticket = surface_burn_ticket_ignition(
                ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                low_orbit_speed_ms(planet),
                thrust_sur,
                g_ms2,
                ue_sur,
                stages_sur,
                phase="ascent",
            )
        if ticket is None:
            # No pitch program of this class can lift this stack here: the
            # honest answer is more thrust (a refit/bigger cluster) or less
            # mass (jettison the ballast, refine less). Stay LANDED.
            return self._fail(ship, "too_heavy_to_lift")
        dv_ms, fuel_req = ticket
        # PHYS stage 12 (§15): the ascent leak surcharge rides the ticket --
        # the tank must cover priced + surcharge at ignition.
        leak = self._leak_kg(ship, fuel_req)
        if ship.fuel_kg + 1e-9 < fuel_req + leak:
            # Not enough propellant even after pumping: stay LANDED, keep
            # mining (the depot grows). No teleport to orbit, ever.
            return self._fail(ship, "not_enough_fuel")
        # B-2 (the designed sequential climb): the walk's PHASE sequence --
        # the firing suffix read REVERSED, bus igniting first, exactly the
        # ue_seq/fracs pair the ticket priced by. Phase k burns its share
        # fuel_req*fracs[k] OUT OF ITS OWN TANK: a phase whose tank cannot
        # cover its share aborts the launch (the profile cannot re-price --
        # the bottom stage must fire first; honest not_enough_fuel, the
        # craft stays LANDED). Uniform ships never enter the branch (their
        # single-family ticket debits the pool below, bit-identically).
        phase_tanks: tuple[int, ...] = ()
        phase_shares: tuple[float, ...] | None = None
        if ship.stage_families and basis is not None:
            firing = ship.burn_set_stages(None)
            phase_tanks = tuple(reversed(firing))
            n_ph = len(phase_tanks)
            phase_shares = (
                fracs
                if fracs is not None and len(fracs) == n_ph
                else (1.0 / n_ph,) * n_ph
            )
            for k, jj in enumerate(phase_tanks):
                if ship.stage_fuel_kg(jj) + 1e-9 < fuel_req * phase_shares[k]:
                    return self._fail(ship, "not_enough_fuel")
        # TZ-SIM-DEEPENING §21 p.2 (night 40, the owner's live complaint
        # "the probe ascends, then hangs in orbit waiting"): the RETURN-
        # PROGRAM gate. The hop has carried an anti-strand reserve since
        # PHYS stage 10 (the landing ticket at the target must ride the
        # tank); the ascent had NO symmetric rule -- a craft could burn
        # its way to a parking orbit it can neither leave nor come home
        # from, and hang there forever. The gate prices the POST-ASCENT
        # state (pool and bus tank after the priced climb + leak) through
        # the SAME honest predicate the mortality scan uses and refuses
        # the launch when that state is stranded: the craft stays LANDED
        # with its loads (the same semantics as the not_enough_fuel
        # refusal above) and keeps mining/refining -- the honest mission
        # review, not a rescue. The pilot sees the verdict BEFORE
        # proposing (the launch_plan block), and the loads it just made
        # are real (the next attempt is cheaper to close).
        fuel_post, bus_post = self._post_ascent_levels(ship, fuel_req, leak)
        if self._orbit_strand_state(
            ship, fuel_kg=fuel_post, bus_fuel_kg=bus_post
        )["stranded"]:
            return self._fail(ship, "ascent_would_strand")
        # N59 (canon §27.1): the hours' mass basis is captured BEFORE the
        # phase draws -- the ignition stack the ticket priced (the old
        # call read the tank after the draws and under-banked the climb's
        # hours by the ticket/tank ratio; measured -15.3%).
        _ign_lift = ship.dry_kg + ship.hold_kg + ship.fuel_kg
        if ship.stage_families and basis is not None:
            for k, jj in enumerate(phase_tanks):
                ship.draw_stage_fuel(jj, fuel_req * phase_shares[k])
        else:
            ship.draw_stage_fuel(ship.bus_stage_index, fuel_req)
        # PHASE 3-T: the throttled booking banks the REAL duration
        # (t = dv*m0/F_eff = t_nominal/theta -- the 1/theta engine hours).
        # V-8b (TZ-SIM-DEEPENING §18): the ascent draws the BUS stage's OWN
        # demand at ignition (the Q1 semantics; chemical bus = 0.0 exactly).
        draw_demand_w = ship.electric_burn_demand_w(ship.bus_stage_index)
        # Slice 4 (TZ-STAGE-OBJECTS §6.3): the ascent FIRES the BUS stage
        # only -- the same bus-scoped hours booking and E6 credit as the
        # landing (the uniform path stays byte-identical). N32-C fix: the
        # designed branch banks ITS throttled liftoff thrust (thrust_lift
        # was priced above but thrust_sur read below only on the uniform
        # branch -- an electric-bus designed stack at theta < 1 raised
        # UnboundLocalError before this fix; the audit's latent D2 hazard).
        if basis is not None:
            booked_lift = (
                thrust_lift
                if theta < 1.0 and ship.stage_family_electric(j_lift)
                else None
            )
        else:
            booked_lift = (
                thrust_sur
                if theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index)
                else None
            )
        t_lift = ship.burn_time_s(
            dv_ms,
            fuel_req,
            booked_lift,
            stage=ship.bus_stage_index,
            # N51 (V-19) + N59 (§27.1): the climb pushed the REAL stack
            # (captured BEFORE the phase draws -- the same m0 the ticket
            # priced).
            ignition_mass_kg=_ign_lift,
        )  # PHYS stage 3: ascent-burn hours
        ship.book_burn_draw(theta, draw_demand_w, t_lift)
        self._note_engine_service(
            ship, ship.bus_stage_index
        )  # Э6: the ascent flew (no refusal)
        if phase_tanks:
            leak = self._charge_leak(ship, fuel_req, phase_tanks, phase_shares)
        else:
            leak = self._charge_leak(
                ship, fuel_req, (ship.bus_stage_index,), (1.0,)
            )
        self._announce_module_failures(ship)
        ship.state = "ORBITING"
        # Э8 -> 3-T -> CORE-1 variant A (§16 п.2): the ascent publishes the
        # kW it DREW -- the BUS stage's demand (theta x demand when
        # throttled, plus the additive `throttle` field).
        burn_kw = ship.electric_burn_demand_w(ship.bus_stage_index) / 1000.0
        power_fields: dict[str, Any] = {}
        if burn_kw > 0.0:
            if theta < 1.0:
                power_fields["burn_power_kw"] = round(burn_kw * theta, 1)
                power_fields["throttle"] = round(theta, 3)
            else:
                power_fields["burn_power_kw"] = round(burn_kw, 1)
        self._emit(
            "ASCENT_BURN",
            ship_id=ship_id,
            dv_kms=round(dv_ms / 1000.0, 2),
            fuel_spent_kg=round(fuel_req, 1),
            leaked_kg=round(leak, 1),
            **power_fields,
        )
        self._emit("SHIP_ORBITING", ship_id=ship_id, planet_id=ship.planet_id)
        return True

    @staticmethod
    def _take_from_depot(surface, want_kg: float) -> float:
        """Move up to want_kg out of the depot (the surface's deterministic
        sequential drain order, see Surface.draw_depot -- not proportional)."""
        return surface.draw_depot(want_kg)

    def jettison(self, ship_id: str, kg: float | None = None) -> bool:
        """Drop hold cargo overboard (owner bug 2026-12-03: the cargo lock).

        A pioneer with a hold full of ore and a full fleet used to deadlock
        forever: no build slot to unload the ore into, no action to drop the
        ballast, and an interstellar ticket priced for dry + cargo that never
        fit the tank. Now the pilot may vent cargo.

        Honest ledger: the mass LEAVES the books -- vented ore disperses into
        space (or mixes into the regolith on the surface) and is not delivered
        to any depot. It is not 'free mass destruction' for gain: the ship pays
        the mining work and the propellant it burned to lift that ore, and the
        cargo is simply gone. Only a real mass-dump, never an ore->fuel trick.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        try:
            want = ship.hold_kg if kg is None else min(
                max(0.0, float(kg)), ship.hold_kg
            )
        except (TypeError, ValueError):
            return self._fail(ship, "invalid_target")
        if want <= 1e-9:
            return self._fail(ship, "nothing_to_jettison")
        ship.hold_kg -= want
        # PHASE 7 deeper: the vented cargo leaves the partitions ore-first.
        from vnp_sim.engineering.production import rebalance_after_take

        rebalance_after_take(ship, want)
        self._emit(
            "CARGO_JETTISONED", ship_id=ship_id, kg=round(want, 3),
            state=ship.state,
        )
        return True

    # --- Э4 (TZ-MULTISTAGE-TECH §3.3): the pilot owns the stack --------------
    def _shed_stage(self, ship: Ship, into_hold: bool) -> tuple[float, str] | None:
        """Common honest shed of the BOTTOM (spent-first) stage.

        The per-stage structural share s = dry_kg / attached_stages leaves
        the stack. UNIFORM ships keep the pool doctrine: the fuel is one
        pool and does NOT move (byte-identical legacy). DESIGNED stacks
        (B-2, TZ-CORE-1-VARIANT-B §1.1): the stage OWNS its tank -- the
        object leaves the tuple WITH its remaining live stock, and the
        ship's pool drops by exactly that stock. Without cross-feed
        hardware (§4, B-4) there is no honest plumbing to pump the tank
        into the survivors first; the propellant vents with the stage
        (recycling credits the STRUCTURE's alloys only -- the honest
        price of shedding a tank that is not empty). `into_hold` False:
        the structure LEAVES the books (debris, like vented cargo -- the
        §9.2 ledger stays closed through the logged event mass). True:
        the structure moves INTO the hold (reusable stock; the hold cap
        referees -- no free space, no free mass). Designed stacks: the
        stage's family and its module-hour block leave with it; the next
        stage becomes the primary (its family keys the cruise cap from
        now on -- the honest consequence of having shed the cruise
        stage). The bus never sheds.
        """
        if ship.state not in ("ORBITING", "TRANSIT", "LANDED"):
            return None
        attached = ship.attached_stages
        if attached <= 1:
            return None  # the bus is the craft: nothing left to shed
        if ship.stage_families and len(ship.stage_families) <= 1:
            return None
        # TZ-STAGE-OBJECTS slice 2: a DESIGNED ship sheds its stage's EXPLICIT
        # structural mass (the stage object's own books); the abstract equal
        # division stays only for the uniform legacy ships (byte-identical).
        structs = getattr(ship, "stage_structs", ())
        has_books = (
            bool(structs)
            and bool(ship.stage_families)
            and len(structs) == attached
        )
        if has_books:
            share = structs[0].dry_kg
        else:
            share = ship.dry_kg / attached
        if into_hold and ship.hold_kg + share > ship.hold_cap_kg + 1e-9:
            return None
        family = ship.stage_families[0] if ship.stage_families else ship.engine_name
        ship.dry_kg = max(1.0, ship.dry_kg - share)
        if into_hold:
            ship.hold_kg += share
            # PHASE 10-3 item 2 (TZ-SIM-DEEPENING section 14, fix V-1): the
            # demounted structure is structural ALLOY -- it books as SCRAP,
            # not as generic ore. Gate closed / no split yet: a strict no-op
            # (every historical path byte-identical); gate open, the booking
            # restores the partition invariant partitions_total == hold_kg
            # (before this booking the recycled mass sat OUTSIDE the
            # partition view and could never be re-smelted).
            # TZ-STAGE-OBJECTS slice 7 (§6.6 п.2): a DESIGNED stage carries
            # its KNOWN per-alloy composition -- the clean alloys book into
            # the typed alloy_scrap table (the honest per-alloy remelt
            # closes V-6), the mixed share (the separation mechanism + the
            # tank's feed/insulation + the bus remainder) rides the UNTYPED
            # legacy scrap slot. A uniform ship (or a structless genome)
            # keeps the pre-slice untyped booking byte-identically.
            if has_books:
                from vnp_sim.engineering.production import add_alloy_scrap
                from vnp_sim.universe.stages import STAGE_MIXED, stage_composition

                comp = stage_composition(
                    structs[0], getattr(ship, "genome", None)
                )
                add_alloy_scrap(
                    ship,
                    {
                        m: kg
                        for m, kg in comp.items()
                        if m != STAGE_MIXED
                    },
                    comp.get(STAGE_MIXED, 0.0),
                )
            else:
                from vnp_sim.engineering.production import add_scrap

                add_scrap(ship, share)
        # B-2 (the seeding ORDER matters here): the lazy migration must map
        # the pool onto the tanks BEFORE the struct leaves the tuple -- a
        # pre-B-2 pickle's shed would otherwise resync the pool onto
        # unseeded (0.0) survivors and silently destroy the propellant.
        if ship.stage_families:
            ship._seed_stage_stocks_once()
        if ship.stage_families:
            if not has_books:
                per = max(1, len(ship.module_s) // len(ship.stage_families))
                ship.module_s = ship.module_s[per:]
            # has_books (slice 3): NO flat book to slice -- a designed ship
            # keeps its hours in the objects only; a pre-slice-3 pickle's
            # flat bytes are dead legacy data, never read again.
            ship.stage_families = ship.stage_families[1:]
            ship.stages = len(ship.stage_families)
            ship.stage_structs = getattr(ship, "stage_structs", ())[1:] \
                if getattr(ship, "stage_structs", ()) else ()
            # Slices 5+6: the primary is the FIRST FIRING stage (a carried
            # bottom stage never fires -- engine_name keys the cruise
            # pricing fallbacks; plain stacks: stage_families[0], unchanged).
            ship.engine_name = next(
                (
                    fam
                    for fam, st in zip(
                        ship.stage_families,
                        getattr(ship, "stage_structs", ()),
                        strict=False,
                    )
                    if getattr(st, "state", "attached") == "attached"
                ),
                ship.stage_families[0],
            )
        else:
            ship.stages = attached - 1
        ship.stages_attached = ship.stages
        # The structure object leaves the tuple in step with the family
        # tuples -- slice 3: WITH its hours book (its finality is the
        # STAGE_JETTISONED/STAGE_RECYCLED event; the detached-state enum is
        # slice 5 of the TZ).
        # B-2: the struct left WITH its live stock (the stage owns its
        # tank) -- the ship's pool resyncs to the survivors, dropping by
        # exactly the shed tank's remaining propellant (vented with the
        # stage; no cross-feed exists to pump it aboard first). Uniform
        # ships never enter: no structs, the pool does not move.
        if ship.stage_families and getattr(ship, "stage_structs", ()):
            ship._sync_fuel_from_stocks()
        return share, family

    def jettison_stage(self, ship_id: str) -> bool:
        """Drop the BOTTOM stack stage overboard (Э4, the pilot's decision).

        The spent-first stage's structural mass leaves the ship (debris --
        the event logs the exact kg, §9.2 closed); every later ticket prices
        the lighter stack with one fewer stage. Refusals: the bus is the
        last stage attached (last_stage), the craft is not flying.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "TRANSIT", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        shed = self._shed_stage(ship, into_hold=False)
        if shed is None:
            return self._fail(
                ship, "last_stage" if ship.attached_stages <= 1 else "not_in_orbit"
            )
        share, family = shed
        self._emit(
            "STAGE_JETTISONED",
            ship_id=ship_id,
            stage_family=family,
            jettisoned_kg=round(share, 1),
            stages_attached=ship.attached_stages,
            state=ship.state,
        )
        return True

    def recycle_stage(self, ship_id: str) -> bool:
        """Demount the BOTTOM stack stage INTO the hold (Э4, approved Q4).

        The structural mass (and its drive modules) becomes hold stock --
        real mass the production line can re-smelt (the reinstallation of
        engines between stages is the future PHASE 5 slice, TZ §10.3). The
        hold cap referees: no free space, no free mass. Mass conservation is
        INSIDE the ship's books here: dry_kg down, hold_kg up the same kg.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "TRANSIT", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        shed = self._shed_stage(ship, into_hold=True)
        if shed is None:
            reason = (
                "last_stage"
                if ship.attached_stages <= 1
                else "no_hold_space"
            )
            return self._fail(ship, reason)
        share, family = shed
        self._emit(
            "STAGE_RECYCLED",
            ship_id=ship_id,
            stage_family=family,
            recycled_kg=round(share, 1),
            stages_attached=ship.attached_stages,
            hold_kg=round(ship.hold_kg, 1),
            state=ship.state,
        )
        return True

    # ---------------- TZ-STAGE-OBJECTS slices 5+6: the carried state ----

    def detach_stage(self, ship_id: str) -> bool:
        """Demount the BOTTOM attached stage WITHOUT dropping it (§6.5 п.3).

        The stage keeps its index, its books and its mass (passive mass in
        the stack, §2 п.8) but never fires again until re-attached: the
        firing set, the hours banking, the E6 credit and the demand all
        skip it (the night-18 wrong-books class, closed). The serial chain
        rules: only the BOTTOM attached stage can detach; the bus never
        detaches (the last stage is the craft itself).
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "TRANSIT", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        structs = getattr(ship, "stage_structs", ())
        if not ship._has_stage_books() or not structs:
            return self._fail(ship, "not_designed")  # uniform stacks carry none
        bottom = None
        for j, st in enumerate(structs[: ship.attached_stages]):
            if getattr(st, "state", "attached") == "attached":
                bottom = j
                break
        if bottom is None or bottom == len(structs) - 1:
            return self._fail(ship, "last_stage")  # only the bus attached
        st = structs[bottom]
        st.state = "carried"
        # The primary re-keys to the first FIRING stage (the cruise pricing
        # fallbacks read engine_name; a carried bottom never fires).
        ship.engine_name = next(
            (
                fam
                for fam, stx in zip(ship.stage_families, structs, strict=False)
                if getattr(stx, "state", "attached") == "attached"
            ),
            ship.engine_name,
        )
        carried = ship._carried_n()
        self._emit(
            "STAGE_DETACHED",
            ship_id=ship_id,
            stage_family=st.family,
            stage_kg=round(st.dry_kg, 1),
            mechanism_kg=round(st.mechanism_kg, 1),
            stages_attached=ship.attached_stages - carried,
            stages_carried=carried,
            state=ship.state,
        )
        return True

    def reattach_stage(self, ship_id: str) -> bool:
        """Re-mount the TOP carried stage (LIFO -- the detach mirror, п.6.5 п.3).

        Re-use is the pilot's engineering choice (§2 п.11): the object
        returns to the firing set with its hours, its modules and its mass
        exactly as they were. Refusals: nothing carried; the bus must never
        be carried (the chain invariant holds by construction).
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "TRANSIT", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        structs = getattr(ship, "stage_structs", ())
        if not structs or ship._carried_n() == 0:
            return self._fail(ship, "nothing_carried")
        # LIFO: the highest carried stage directly under the attached prefix
        top = None
        for j, st in enumerate(structs[: ship.attached_stages]):
            if getattr(st, "state", "attached") == "carried":
                top = j
        if top is None:
            return self._fail(ship, "nothing_carried")
        st = structs[top]
        st.state = "attached"
        ship.engine_name = ship.stage_families[
            next(
                (
                    j
                    for j, stx in enumerate(structs)
                    if getattr(stx, "state", "attached") == "attached"
                ),
                0,
            )
        ]
        carried = ship._carried_n()
        self._emit(
            "STAGE_REATTACHED",
            ship_id=ship_id,
            stage_family=st.family,
            stage_kg=round(st.dry_kg, 1),
            mechanism_kg=round(st.mechanism_kg, 1),
            stages_attached=ship.attached_stages - carried,
            stages_carried=carried,
            state=ship.state,
        )
        return True

    # ------- B-7 (TZ-CORE-1-VARIANT-B §11, cycle 9 2026-12-38) -------------

    def pump_stage(
        self,
        ship_id: str,
        from_stage: Any = None,
        to_stage: Any = None,
        kg: Any = None,
        slot: Any = 1,
    ) -> bool:
        """Pump propellant UP the coaxial stack through the declared
        cross_feed manifold (§4/§11): the ONLY way mass moves between
        stage tanks (D-14/D-15 still rule fills and external draws).

        The hardware is a DESIGN claim (Genome.cross_feed, apply_design
        only): without it the tanks are sealed from each other and the
        verb refuses `no_cross_feed`. Geometry: bottom->up only (k > j).
        B-12 (§16, night 41): the DONOR may be carried -- the demounted
        stage rides aboard as dead iron and an umbilical feed line (the
        Shuttle-ET class, the same pipe -- no length surcharge, no new
        constants) reaches the one severed joint below it; the RECEIVER
        and every INTERIOR stage of (j..k] must stay attached (D-14: a
        passive tank takes no fill; §4: no teleportation through
        passive mass). Substances: the two slot kinds must match (the
        B-5 discipline; slot=1 primary, slot=2 the LOX pair half); a
        mismatch refuses BEFORE any book moves. Pacing: the pump is the
        THIRD chain customer -- `chain_budget_kg(ship, tick, E_kg, flux)`
        with E_kg = p_recv/(rho*eta_pump) pays out of the SAME bus
        window (V-8b/V-13: one bus, one book), and the call stamps
        chain_tick exactly like refine_propellant. Loss: 2% of the moved
        mass vents overboard into `leaked_kg` (§4, class-B registered).
        The STAGE_PUMPED event carries the additive `from_carried: True`
        key ONLY on the umbilical path (§16.3). Uniform ships never
        carry the flag -- their paths stay byte-identical.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        if not bool(getattr(ship.genome, "cross_feed", False)):
            return self._fail(ship, "no_cross_feed")
        structs = getattr(ship, "stage_structs", ())
        if not ship.stage_families or not structs:
            # The validator refuses a cross_feed claim without a real
            # per-stage stack; a structless read here is a ghost -- refuse.
            return self._fail(ship, "bad_stage")
        # §11 п.9: `from == to` / out of range / NON-INT -> bad_stage (a
        # sloppy wire payload refuses; Python's int() would happily eat
        # "0" and 0.0 -- the contract demands real ints, bools excluded).
        if (
            not isinstance(from_stage, int)
            or isinstance(from_stage, bool)
            or not isinstance(to_stage, int)
            or isinstance(to_stage, bool)
        ):
            return self._fail(ship, "bad_stage")
        j = from_stage
        k = to_stage
        n = len(structs)
        if not (0 <= j < n) or not (0 <= k < n) or j == k:
            return self._fail(ship, "bad_stage")
        if k <= j:
            return self._fail(ship, "wrong_direction")  # bottom->up only (§4)
        # B-12 (§16.1, night 41): the DONOR may be carried -- the umbilical
        # case. Every stage ABOVE the donor inside the span -- the interiors
        # (j+1..k-1) and the receiver k -- must stay ATTACHED: a passive
        # tank takes no fill (D-14) and no mass teleports through passive
        # iron (§4). The rule reads the STATE, not the carried-prefix
        # invariant (a staged interior still refuses even though the
        # public detach alone could never stage it there).
        for idx in range(j + 1, k + 1):
            if getattr(structs[idx], "state", "attached") != "attached":
                return self._fail(ship, "stage_carried")  # coax run broken
        if int(slot) not in (1, 2):
            return self._fail(ship, "bad_stage")
        slot_i = int(slot)
        st_d = structs[j]
        st_r = structs[k]
        donor_kind = st_d.propellant_kind if slot_i == 1 else st_d.propellant_kind_2
        recv_kind = st_r.propellant_kind if slot_i == 1 else st_r.propellant_kind_2
        if slot_i == 2 and not (donor_kind and recv_kind) and donor_kind != recv_kind:
            # One end has no pair half at all: by the §11 п.8 letter the
            # slot KINDS disagree (a substance vs no such tank) -- the
            # same verdict the B-5b birth gate gives a parent that does
            # not carry the child's substance.
            return self._fail(ship, "substance_mismatch")
        if (donor_kind or "storable") != (recv_kind or "storable"):
            # BEFORE any book moves (§11 п.8): nothing was charged, the
            # M3 rollback needs nothing.
            return self._fail(ship, "substance_mismatch")
        ship._seed_stage_stocks_once()  # the lazy 3-R books must exist
        donor_stock = st_d.propellant_kg if slot_i == 1 else st_d.propellant_2_kg
        if donor_stock <= 1e-9:
            return self._fail(ship, "donor_empty")
        recv_room = (
            (st_r.propellant_cap_kg - st_r.propellant_kg)
            if slot_i == 1
            else (st_r.propellant_cap_2_kg - st_r.propellant_2_kg)
        )
        if recv_room <= 1e-9:
            # Includes the transitional over-full bus (a pre-B-2 save's
            # pool mapped onto the bus tank above its design cap): it
            # drains by burns, never fills until under the cap.
            return self._fail(ship, "tank_full")
        want = donor_stock
        if kg is not None:
            try:
                want = max(0.0, float(kg))
            except (TypeError, ValueError):
                want = donor_stock
        from vnp_sim.engineering.components import (
            CROSSFEED_PUMP_ETA,
            CROSSFEED_TRANSFER_LOSS,
            REAGENTS,
        )
        from vnp_sim.engineering.production import chain_budget_kg

        spec = REAGENTS[recv_kind or "storable"]
        e_kg = (
            spec.storage_pressure_mpa * 1e6
            / (spec.density_kg_m3 * CROSSFEED_PUMP_ETA)
        )
        budget = chain_budget_kg(ship, self.tick, e_kg, self._chain_flux(ship))
        moved = min(want, donor_stock, recv_room, budget)
        if moved <= 1e-9:
            # The window is drained (plant_busy, the refine discipline) or
            # the pilot asked for zero (nothing to move).
            return self._fail(ship, "plant_busy" if budget <= 1e-9 else "donor_empty")
        loss = moved * CROSSFEED_TRANSFER_LOSS
        if slot_i == 1:
            st_d.propellant_kg = max(0.0, float(st_d.propellant_kg) - (moved + loss))
            st_r.propellant_kg = float(st_r.propellant_kg) + moved
        else:
            st_d.propellant_2_kg = max(
                0.0, float(st_d.propellant_2_kg) - (moved + loss)
            )
            st_r.propellant_2_kg = float(st_r.propellant_2_kg) + moved
        ship.leaked_kg += loss  # the 2% vents overboard (mass conserved)
        ship.chain_tick = self.tick  # the window is spent (the refine stamp)
        ship._sync_fuel_from_stocks()  # pool == sum invariant (B-2)
        # B-12 (§16.3, night 41): the additive carried key rides the event
        # ONLY on the umbilical path (the donor IS carried); every legacy
        # path -- all-attached spans, uniform hulls that never own the
        # manifold -- keeps the exact B-7 event, byte-identical.
        _umbilical = {"from_carried": True} if (
            getattr(st_d, "state", "attached") == "carried"
        ) else {}
        self._emit(
            "STAGE_PUMPED",
            ship_id=ship_id,
            from_stage=j,
            to_stage=k,
            slot=slot_i,
            moved_kg=round(moved, 3),
            lost_kg=round(loss, 3),
            **_umbilical,
        )
        return True

    # ---------------- PHYS stage 12: local component failures (§15) ----

    def _announce_module_failures(self, ship: Ship) -> None:
        """Emit ENGINE_MODULE_FAILED / REACTOR_BLOCK_FAILED once per part (§15).

        Called after every burn AND after every successful chain action: a
        module's or block's hours crossed the hard-failure threshold during
        it. The consequence is PHYSICAL, not a stat: the drive cluster loses
        its thrust and ue (the Ship properties derive from the alive count);
        a dead reactor block drops its 100 kWe from the craft's power supply
        (the chain paces slower, the burn theta deepens -- 3-R). The pilot
        sees the event and the telemetry and decides (§10.4/§16): refit the
        module -- or, for a reactor block, plan the craft's succession (a
        refit restores the DRIVE, never the reactor or the bus).

        The engine scan at a chain-action site is a no-op in practice (no
        engine hours bank there): the scan is threshold + announced-set, so
        the combined call is safe and keeps one announcement point per event
        origin.

        Slice 3 (TZ-STAGE-OBJECTS §6.2 п.3): a DESIGNED stack is scanned
        over the stages' OWN books -- each module is judged by ITS family's
        rating (the flat scan applied the stage-0 family threshold to every
        module, the wrong-threshold class the move closed). The event keeps
        the FLAT module index (stage j, local i -> j*engines_n + i, viewer
        compatibility) and adds the stage index ADDITIVELY. Uniform ships:
        the flat scan (byte-identical).
        """
        if ship._has_stage_books():
            for j in range(
                min(len(ship.stage_structs), len(ship.stage_families))
            ):
                st = ship.stage_structs[j]
                thr = ship._module_fail_s(ship.stage_families[j])
                book = ship._stage_ledger(j)
                for i, s in enumerate(book):
                    if s >= thr and i not in st.modules_announced:
                        st.modules_announced.add(i)
                        self._emit(
                            "ENGINE_MODULE_FAILED",
                            ship_id=ship.id,
                            module_idx=j * max(1, int(st.engines_n)) + i,
                            stage=j,
                            hours=round(s / 3600.0, 2),
                            alive_left=ship.alive_module_count(),
                            thrust_kn=round(ship.thrust_n / 1000.0, 1),
                        )
        else:
            thr = ship._module_fail_s()
            for i, s in enumerate(ship.module_s):
                if s >= thr and i not in ship.modules_announced:
                    ship.modules_announced.add(i)
                    self._emit(
                        "ENGINE_MODULE_FAILED",
                        ship_id=ship.id,
                        module_idx=i,
                        hours=round(s / 3600.0, 2),
                        alive_left=ship.alive_module_count(),
                        thrust_kn=round(ship.thrust_n / 1000.0, 1),
                    )
        # PHASE 3-R: the reactor blocks' own failure book (additive: a craft
        # without booked fission blocks carries an empty ledger -- no events,
        # the legacy event stream stays byte-identical).
        rthr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
        announced = getattr(ship, "reactor_announced", None)
        if announced is None:
            announced = set()
            ship.reactor_announced = announced
        for i, s in enumerate(getattr(ship, "reactor_s", []) or []):
            if s >= rthr and i not in announced:
                announced.add(i)
                self._emit(
                    "REACTOR_BLOCK_FAILED",
                    ship_id=ship.id,
                    block_idx=i,
                    hours=round(s / 3600.0, 2),
                    alive_left=reactor_alive_blocks(ship),
                    supply_kw=round(reactor_supply_w(ship) / 1000.0, 1),
                )
        # B-10 (TZ-CORE-1-VARIANT-B §14 п.4, cycle 10, night 39): the STAGES'
        # OWN local ledgers walk the same announcement point -- designed
        # stacks only, the FIXED ascending-j order (determinism), the once-
        # emission discipline per stage book. The event carries the LOCAL
        # block index and the ADDITIVE `stage` key (its ABSENCE keeps the
        # ship-ledger card byte-identical -- the uniform stream never
        # rotates); alive_left = THAT stage's own live blocks, alive_ship =
        # the ship-ledger live count (whose ledger is which). A stage
        # without a book (None -- fresh blocks, pre-B-10 pickle) is skipped
        # exactly like an empty one: nothing has crossed.
        if ship._has_stage_books():
            structs = getattr(ship, "stage_structs", ())
            for j in range(min(len(structs), len(ship.stage_families))):
                st = structs[j]
                ledger = getattr(st, "reactor_s", None)
                if not ledger:
                    continue
                st_ann = getattr(st, "reactor_announced", None)
                if st_ann is None:
                    st_ann = set()
                    st.reactor_announced = st_ann
                alive_local = sum(1 for s in ledger if s < rthr)
                for i, s in enumerate(ledger):
                    if s >= rthr and i not in st_ann:
                        st_ann.add(i)
                        self._emit(
                            "REACTOR_BLOCK_FAILED",
                            ship_id=ship.id,
                            block_idx=i,
                            stage=j,
                            hours=round(s / 3600.0, 2),
                            alive_left=alive_local,
                            alive_ship=reactor_alive_blocks(ship),
                        )

    def _leak_kg(self, ship: Ship, priced_fuel_kg: float) -> float:
        """Extra propellant a leaking seal passes during THIS burn (§15).

        The leak is proportional to the priced burn (hot pressurized feed
        past the closure); the seeped mass produces no thrust and vents
        overboard -- tracked in ship.leaked_kg so the mass books close.
        """
        return ship.tank_leak_frac * max(0.0, priced_fuel_kg)

    def _charge_leak(
        self,
        ship: Ship,
        priced_fuel_kg: float,
        tanks: tuple[int, ...] = (),
        shares: tuple[float, ...] | None = None,
    ) -> float:
        """Deduct the leak surcharge for a burn already priced at fuel_kg.

        Returns the leaked mass. The caller has ALREADY checked the tank
        covers priced + leak (the sufficiency checks include the surcharge).

        B-2: the seeped mass passes the FIRING tanks' seals, so the debit
        splits over the burn's stages exactly like the burn itself -- each
        tank loses leak x share (the flow shares of a cluster burn, the
        phase fracs of a sequential ticket, the bus alone for a surface
        ticket). Uniform ships: the single-pool subtraction bit-identically
        (tanks=() never splits -- the pool IS the one implicit bus tank).

        B-8 (TZ-CORE-1-VARIANT-B §12 п.2, night 38): the stage's OWN seal
        book prices the surcharge. Firing set all-None (every uniform ship,
        every pre-B-8 designed pickle) -> the exact legacy scalar total
        (frac * priced) split by the shares, bit-identical. At least one
        stage carrying a NUMBER -> the per-stage sum
        sum_j(frac_j * w_j * priced): the seepage each leaking tank passes
        of ITS OWN flow share; a None stage in the mixed set reads the ship
        scalar (benched pre-B-8 in the aggregate). The scalar-total vs
        per-stage-sum IEEE difference is the registered honest
        designed-change; the TZ §7 p.2 acceptance: a leaky auxiliary over
        a sealed bus pays ONLY the auxiliary's share.
        """
        if ship.stage_families and getattr(ship, "stage_structs", ()):
            ship._seed_stage_stocks_once()
            js = tuple(tanks) or ship.burn_set_stages(None)
            if shares is None:
                n = len(js)
                shares = (1.0 / n,) * n if n else ()
            structs = ship.stage_structs
            own = tuple(
                structs[max(0, min(j, len(structs) - 1))].stage_leak_frac()
                for j in js
            )
            if all(f is None for f in own):
                # the exact legacy scalar total, split by the burn shares
                leak = self._leak_kg(ship, priced_fuel_kg)
                if leak > 0.0:
                    for j, w in zip(js, shares, strict=True):
                        ship._draw_tank(j, leak * w)
                    ship.leaked_kg += leak
                    ship._sync_fuel_from_stocks()
                return leak
            base = max(0.0, priced_fuel_kg)
            per = tuple(
                (f if f is not None else ship.tank_leak_frac) * w * base
                for f, w in zip(own, shares, strict=True)
            )
            leak = sum(per)
            if leak > 0.0:
                for j, kg in zip(js, per, strict=True):
                    if kg > 0.0:
                        ship._draw_tank(j, kg)
                ship.leaked_kg += leak
                ship._sync_fuel_from_stocks()
            return leak
        leak = self._leak_kg(ship, priced_fuel_kg)
        if leak > 0.0:
            ship.fuel_kg = max(0.0, ship.fuel_kg - leak)
            ship.leaked_kg += leak
        return leak

    # ---------------- PHYS stage 7: overhaul of a spent drive (§10.4) ----

    def _refit_cost_kg(self, ship: Ship) -> float:
        """Hold-mass price of the overhaul THIS craft currently needs.

        PHYS stage 12: per-component pricing (§15 -- the failure hits a
        specific module): every module at/past the SERVICE limit (1.0x rated,
        §16 planned overhaul) or dead (1.5x) is replaced at ITS module mass;
        a leaking tank adds the seal kit. All prices carry the §9.2
        production loss -- the same ledger a child's build pays.

        Slice 3 (TZ-STAGE-OBJECTS §6.2 п.7): a DESIGNED stack prices per
        stage -- each stage's worn modules cost THEIR family's module mass
        (the catalog table the assembly pays), judged by THEIR family's
        service limit. Uniform ships: the flat pricing (byte-identical).
        """
        if ship._has_stage_books():
            from vnp_sim.engineering.probe import ENGINE_MODULE_KG

            cost = 0.0
            for j in range(
                min(len(ship.stage_structs), len(ship.stage_families))
            ):
                fam = ship.stage_families[j]
                fam_service = (
                    ENGINE_SERVICE_FRACTION
                    * ENGINE_ROSTER.get(fam, ship.engine).rated_burn_s
                )
                k = sum(1 for s in ship._stage_ledger(j) if s >= fam_service)
                cost += (
                    k
                    * float(ENGINE_MODULE_KG.get(fam, 18_000.0))
                    * BUILD_LOSS_FACTOR
                )
            if ship.tank_leak_frac > 1e-12:
                # B-8 (TZ §12 п.4): a DESIGNED stack pays one kit per
                # CURRENTLY-LEAKING stage (10% of each stage's own V-17
                # shell; a None stage reads the aggregate scalar -- the
                # degenerate storable stack's kits sum to the legacy
                # whole-tank price through the sphere identity).
                cost += self._tank_seal_kits_kg(ship) * BUILD_LOSS_FACTOR
            return cost
        module_mass = _sim._engine_module_kg().get(ship.engine_name, 0.0)
        rated = ship.engine.rated_burn_s
        service = ENGINE_SERVICE_FRACTION * rated
        k = sum(1 for s in ship.module_s if s >= service)
        cost = k * module_mass * BUILD_LOSS_FACTOR
        if ship.tank_leak_frac > 1e-12:
            cost += self._tank_seal_kit_kg(ship) * BUILD_LOSS_FACTOR
        return cost

    def _tank_seal_kit_kg(self, ship: Ship) -> float:
        """Mass of the tank seal kit: 10% of the hoop-stress tank shell.

        PHASE 10-4: the shell MATERIAL is the tank class the design chose
        (the genome's `tank_material`) -- a heavier-wall class carries a
        proportionally heavier spare kit. Legacy genomes (the default Ti)
        rate exactly the legacy number.
        """
        mat = str(getattr(ship.genome, "tank_material", "Ti-6Al-4V") or "Ti-6Al-4V")
        return _sim._tank_kg_per_prop(mat) * ship.fuel_cap_kg * 0.10

    def _tank_seal_kits_kg(self, ship: Ship) -> float:
        """B-8 (TZ-CORE-1-VARIANT-B §12 п.4, night 38): the seal-kit mass
        the craft's CURRENT leaks need.

        A DESIGNED stack books ONE kit per currently-leaking stage --
        kit_j = 10% of the stage's own V-17 tank shell (the shell is
        already substance-priced, so the kit follows its tank); a stage
        without its own bench number reads the ship scalar (the pre-B-8
        aggregate verdict -- the same "None follows the scalar" rule the
        debit uses; a degenerate storable stack's per-stage kits sum to
        the legacy whole-tank price through the sphere identity). Uniform
        ships keep the legacy single-kit semantics verbatim.
        """
        if not ship._has_stage_books():
            return self._tank_seal_kit_kg(ship)
        from vnp_sim.universe.stages import stage_effective_leak

        need = 0.0
        for st in ship.stage_structs:
            if stage_effective_leak(st, ship.tank_leak_frac) > 1e-12:
                need += 0.10 * float(st.tank_shell_kg)
        return need

    def refit_drive(self, ship_id: str) -> bool:
        """Overhaul the components that are due: dead/worn drive modules and
        a leaking tank seal (§10.4, §15, §16).

        The replicator bay machine-shops replacements from cargo stock; the
        worn hardware is scrapped into the production waste (no mass is
        conjured). Replaced modules pass the SAME bench acceptance fire
        (stage 11; its propellant from this craft's own tank) -- a defect
        found here seeds the new ledger, refit is honest, not a magic reset.
        Healthy modules keep their hours. The BUS wear does NOT reset: hull/
        power/computers age permanently, that is the mortality clock behind
        every overhaul. Refusals: drive_serviceable (nothing due),
        not_enough_mass. Works in orbit and on the surface.
        """
        ship = self.ships[ship_id]
        if ship.state not in ("ORBITING", "LANDED"):
            return self._fail(ship, "not_in_orbit")
        rated = ship.engine.rated_burn_s
        service_s = ENGINE_SERVICE_FRACTION * rated
        # TZ-STAGE-OBJECTS slice 3 (§6.2 п.7): a DESIGNED stack scans its
        # stages' OWN books -- each stage's modules are due at THEIR
        # family's service limit; the replacement plan is per stage and the
        # bench fires per family. Uniform ships: the flat scan (the exact
        # legacy path below).
        stage_books: list[tuple[int, str, list[int]]] = []
        if ship._has_stage_books():
            for j in range(
                min(len(ship.stage_structs), len(ship.stage_families))
            ):
                fam = ship.stage_families[j]
                fam_service = (
                    ENGINE_SERVICE_FRACTION
                    * ENGINE_ROSTER.get(fam, ship.engine).rated_burn_s
                )
                idxs = [
                    i for i, s in enumerate(ship._stage_ledger(j))
                    if s >= fam_service
                ]
                if idxs:
                    stage_books.append((j, fam, idxs))
            replace: list[int] = []  # a designed ship keeps NO flat book
        else:
            replace = [i for i, s in enumerate(ship.module_s) if s >= service_s]
        replace_count = (
            sum(len(idxs) for _, _, idxs in stage_books)
            if stage_books
            else len(replace)
        )
        leaky = ship.tank_leak_frac > 1e-12
        if not replace_count and not leaky:
            return self._fail(ship, "drive_serviceable")
        cost = self._refit_cost_kg(ship)
        # The replacement mass the drive spares must cover: a designed stack
        # mixes families, so the need is the sum over the plan's families at
        # THEIR catalog module masses (uniform: one family, the same
        # len(replace) x module_mass number).
        if stage_books:
            from vnp_sim.engineering.probe import ENGINE_MODULE_KG

            need_modules_kg = sum(
                len(idxs) * float(ENGINE_MODULE_KG.get(fam, 18_000.0))
                for _, fam, idxs in stage_books
            )
        else:
            need_modules_kg = len(replace) * _sim._engine_module_kg().get(
                ship.engine_name, 0.0
            )
        # PHASE 7 deeper (engineering/production.py, owner gate PROD_CHAIN):
        # the bay prefers a FABRICATED spare over emergency machining from
        # raw ore. A fabricated part is a FINISHED GOOD (no BUILD_LOSS swarf;
        # its lot quality is the refined feedstock's REFINED_PURITY, paid at
        # fabrication time); the emergency path is the historical raw-ore
        # machine shop and inherits the crust's own purity x plant condition.
        # Gate closed: source stays "emergency", lot_q 1.0 -- byte-identical.
        # REALISM 2026-12-12: the mass gate prices the EFFECTIVE charge --
        # a finished spare leaves the hold at its stocked mass, so a mother
        # holding the spare but less than the with-loss cost is not refused
        # for mass she does not need (the spare path charges need_modules).
        from vnp_sim.engineering.production import (
            PROD_CHAIN,
            REFINED_PURITY,
            _sanitize,
            ensure_stocks,
            rebalance_after_take,
        )

        effective_cost = cost
        if PROD_CHAIN:
            # B-8: a designed stack's kit need is the PER-STAGE total
            # (uniform: the legacy single kit -- the helper's own branch).
            kit_kg = self._tank_seal_kits_kg(ship)
            spare_take_preview: dict[str, float] = {}
            stocks_preview = ensure_stocks(ship)
            spares_tbl = stocks_preview.get("spares", {})
            has_drive = (not replace_count) or float(
                spares_tbl.get("drive_module", 0.0)
            ) + 1e-9 >= need_modules_kg
            has_kit = (not leaky) or (
                float(spares_tbl.get("seal_kit", 0.0)) + 1e-9 >= kit_kg
            )
            if has_drive and has_kit and (replace_count or leaky):
                if replace_count:
                    spare_take_preview["drive_module"] = need_modules_kg
                if leaky:
                    spare_take_preview["seal_kit"] = kit_kg
                effective_cost = sum(spare_take_preview.values())
        if ship.hold_kg < effective_cost:
            return self._fail(ship, "not_enough_mass")

        source = "emergency"
        lot_q = 1.0
        spare_take: dict[str, float] = {}
        stocks: dict[str, Any] | None = None
        if PROD_CHAIN:
            from vnp_sim.engineering.quality import geology_purity

            stocks = ensure_stocks(ship)
            spares_tbl = stocks.get("spares", {})
            # B-8: the same per-stage kit total the preview priced.
            kit_kg = self._tank_seal_kits_kg(ship)
            need_modules = need_modules_kg
            has_drive = (not replace_count) or float(
                spares_tbl.get("drive_module", 0.0)
            ) + 1e-9 >= need_modules
            has_kit = (not leaky) or (
                float(spares_tbl.get("seal_kit", 0.0)) + 1e-9 >= kit_kg
            )
            if has_drive and has_kit and (replace_count or leaky):
                source = "spare"
                if replace_count:
                    spare_take["drive_module"] = need_modules
                    lot_q = ship.chain_spare_q.get("drive_module", REFINED_PURITY)
                if leaky:
                    spare_take["seal_kit"] = kit_kg
                    if not replace:
                        lot_q = ship.chain_spare_q.get("seal_kit", REFINED_PURITY)
            else:
                planet = self.planet(ship.planet_id)
                lot_q = geology_purity(planet.geology) * (1.0 - 0.5 * ship.plant_wear)
        if source == "spare" and stocks is not None:
            # Finished goods leave the hold at their stocked mass: no swarf,
            # no loss multiplier -- the production loss was paid upstream.
            for kind, kg in spare_take.items():
                stocks.setdefault("spares", {})[kind] = (
                    float(stocks["spares"].get(kind, 0.0)) - kg
                )
                ship.hold_kg = max(0.0, ship.hold_kg - kg)
            _sanitize(stocks)
            new_mass = sum(spare_take.values())
        else:
            ship.hold_kg -= cost
            rebalance_after_take(ship, cost)
            new_mass = cost / BUILD_LOSS_FACTOR
            self.production_waste_kg += cost - new_mass
        # The replacement batch passes the bench acceptance fire (§16): the
        # batch burns at its own rated thrust -- the replaced module count
        # times the family thrust (for the seed's 1-module craft this is
        # exactly the old whole-cluster fire). Propellant from own tank. The
        # lot quality scales the defect odds (failure_rate_factor): a scrap
        # emergency lot doubles them, a refined spare keeps the baseline.
        # Slice 3 (§6.2 п.7): a DESIGNED stack benches PER FAMILY -- each
        # family's batch fires at ITS thrust and ue from its own
        # deterministic stream (`...:<fam>`); the bench samples ONE unit per
        # batch (the defect hours go to that batch's first replaced module).
        # The event aggregates: burn sum, worst new-module hours, all
        # batches complete, any defect. Uniform craft: the single-batch
        # fire, byte-identical.
        bench_burn_kg = 0.0
        bench_hours_s = 0.0
        bench_complete = False
        bench_defect = False
        if stage_books:
            completes: list[bool] = []
            defects: list[bool] = []
            for j, fam, idxs in stage_books:
                st = ship.stage_structs[j]
                # B-2: the test stand of stage j's cluster is fed by stage
                # j's OWN tank (its engine, its tank); the acceptance fire
                # clamps at that tank's live stock -- a stage whose tank is
                # empty benches an incomplete (blind) batch honestly.
                bench, hours_s = self._bench_new_drive(
                    stream=f"bench-refit:{ship_id}:{self.tick}:{fam}",
                    thrust_n=(
                        ENGINE_ROSTER.get(fam, ship.engine).thrust_n * len(idxs)
                    ),
                    engine_name=fam,
                    novelty=0,
                    fuel_available_kg=ship.stage_fuel_kg(j),
                    quality=lot_q,
                )
                bench_burn_kg += bench["burn_kg"]
                bench_hours_s = max(bench_hours_s, hours_s)
                completes.append(bool(bench["complete"]))
                defects.append(bool(bench["defect"]))
                ship.draw_stage_fuel(j, bench["burn_kg"])
                # The bench samples ONE unit of the batch: the defect hours
                # go to the batch's first replaced module, the rest start
                # pristine (the flat book's semantics, per stage object).
                for k, local in enumerate(idxs):
                    st.module_s[local] = hours_s if k == 0 else 0.0
                    st.modules_announced.discard(local)
            bench_complete = all(completes)
            bench_defect = any(defects)
        elif replace:
            bench, bench_hours_s = self._bench_new_drive(
                stream=f"bench-refit:{ship_id}:{self.tick}",
                thrust_n=ship.engine.thrust_n * len(replace),
                engine_name=ship.engine_name,
                novelty=0,
                fuel_available_kg=ship.fuel_kg,
                quality=lot_q,
            )
            bench_burn_kg = bench["burn_kg"]
            bench_complete = bench["complete"]
            bench_defect = bench["defect"]
            # Uniform: the one implicit bus tank IS the pool -- the exact
            # legacy single subtraction (byte-identical).
            ship.fuel_kg = max(0.0, ship.fuel_kg - bench_burn_kg)
            # The bench samples ONE unit of the batch: the defect hours go
            # to the first replaced module, the rest start pristine.
            for j, idx in enumerate(replace):
                ship.module_s[idx] = bench_hours_s if j == 0 else 0.0
                ship.modules_announced.discard(idx)
        if leaky:
            # The seal kit is pressure-tested as part of the kit's own
            # acceptance (§16): a reseal is not a fresh defect source.
            # B-8 (TZ §12 п.4): the overhaul's reseal resets EVERY leaking
            # stage's own book (the designed stack paid one kit per stage
            # above) -- the unresealable case does not exist here, the
            # has_kit gate priced the full per-stage total. A numbered
            # stage writes its NUMBER 0.0 (known clean); a None stage
            # keeps following the scalar, which the next line zeroes.
            # Uniform: the scalar reset verbatim.
            if ship._has_stage_books():
                for st in ship.stage_structs:
                    own = st.stage_leak_frac()
                    if own is not None and own > 1e-12:
                        st.leak_frac = 0.0
            ship.tank_leak_frac = 0.0
        # PHASE 7 deeper: WHERE the hardware came from and the lot quality
        # the bench honestly priced (spare = refined lot, emergency =
        # raw-ore machine shop). Fields only under the gate: the closed-gate
        # event payload stays byte-identical (the golden slice reads it).
        refit_extra: dict[str, Any] = (
            {"source": source, "lot_q": round(lot_q, 3)} if PROD_CHAIN else {}
        )
        # Night 18 (the TZ-STAGE-OBJECTS honest remainder): the benches fired
        # PER FAMILY on a designed stack, but the event printed only the
        # stage-0 family in `engine` -- the refitted families were invisible
        # in telemetry. Additive: a DESIGNED stack publishes the family ->
        # replaced-modules map; the uniform (flat-book) payload stays
        # byte-identical (the golden slice reads it).
        refit_families: dict[str, int] = {}
        if stage_books:
            for _j, fam, idxs in stage_books:
                refit_families[fam] = refit_families.get(fam, 0) + len(idxs)
        self._emit(
            "ENGINE_REFIT",
            ship_id=ship_id,
            engine=ship.engine_name,
            cost_kg=round(cost, 1),
            modules_replaced=replace_count,
            resealed_tank=leaky,
            bench_burn_kg=round(bench_burn_kg, 1),
            bench_complete=bench_complete,
            bench_defect=bench_defect,
            bench_hours=round(bench_hours_s / 3600.0, 2),
            bus_wear=round(ship.bus_wear, 4),
            **({"refit_families": dict(refit_families)} if refit_families else {}),
            **refit_extra,
        )
        return True

    def _post_ascent_levels(
        self, ship: Ship, fuel_req: float, leak: float
    ) -> tuple[float, float]:
        """TZ-SIM-DEEPENING §21 p.2 (night 40): the pool and BUS tank levels
        AFTER the priced ascent climb (fuel_req + leak paid, nothing drawn
        yet) -- the recall gate and the launch_plan block judge the
        POST-ASCENT state through the same honest predicate without
        mutating anything.

        The draw split mirrors the recall gate's own (the phase walk):
        designed stacks pay (fuel_req + leak) x share per phase tank (the
        firing suffix read REVERSED, bus first -- the same phase_tanks /
        phase_shares pair recall debits by); a uniform craft's pool IS its
        one implicit bus tank, so both levels coincide bit-exactly.
        """
        fuel_post = ship.fuel_kg - fuel_req - leak
        if ship.stage_families and getattr(ship, "stage_structs", ()):
            basis = ship.ascent_burn_basis()
            if basis is not None:
                _t_lift, _j_lift, _ue_seq, fracs = basis
                phase_tanks = tuple(reversed(ship.burn_set_stages(None)))
                n_ph = len(phase_tanks)
                shares = (
                    fracs
                    if fracs is not None and len(fracs) == n_ph
                    else (1.0 / n_ph,) * n_ph
                )
                share_bus = 0.0
                if ship.bus_stage_index in phase_tanks:
                    share_bus = shares[phase_tanks.index(ship.bus_stage_index)]
                bus_post = (
                    ship.stage_fuel_kg(ship.bus_stage_index)
                    - (fuel_req + leak) * share_bus
                )
                return fuel_post, bus_post
        # uniform (and a designed stack without the seq basis): the whole
        # climb debits the one bus tank -- the pool for a uniform craft.
        return fuel_post, ship.stage_fuel_kg(ship.bus_stage_index) - fuel_req - leak

    def _ascent_kind_reserve_share(
        self, ship: Ship, reserve: float, kind: str
    ) -> float:
        """B-11 (TZ-CORE-1-VARIANT-B §15, night 40): the ascent's OWN claim on
        the tanks of ONE substance -- reserve x the matching phases' shares
        (the same phase walk recall debits by; a matching stage outside the
        firing set claims nothing -- the climb never burns it). The rover
        GRANT gate protects exactly THIS against the matching-kind stock:
        an LH2 auxiliary keeps its own 0.3 share of the ticket, not the
        whole climb (a whole-ticket gate would zero every grant on stacks
        whose matching tank is smaller than the full ascent)."""
        if not (ship.stage_families and getattr(ship, "stage_structs", ())):
            return 0.0
        basis = ship.ascent_burn_basis()
        structs = ship.stage_structs
        if basis is None:
            # the designed-no-basis edge: the whole climb debits the bus
            st_bus = structs[ship.bus_stage_index]
            if (st_bus.propellant_kind or "storable") == kind:
                return max(0.0, float(reserve))
            return 0.0
        _t, _j, _ue_seq, fracs = basis
        phase_tanks = tuple(reversed(ship.burn_set_stages(None)))
        n_ph = len(phase_tanks)
        shares = (
            fracs
            if fracs is not None and len(fracs) == n_ph
            else (1.0 / n_ph,) * n_ph
        )
        share = 0.0
        for k, j in enumerate(phase_tanks):
            if (structs[j].propellant_kind or "storable") == kind:
                share += shares[k]
        return max(0.0, float(reserve)) * share

    def _orbit_strand_state(
        self,
        ship: Ship,
        *,
        fuel_kg: float | None = None,
        bus_fuel_kg: float | None = None,
    ) -> dict[str, Any]:
        """TZ-SIM-DEEPENING §21 p.1 (night 40): the honest capability
        verdict of an ORBITING craft -- ONE truth shared by the recall
        return-program gate, the fleet-mortality strand scan and the
        observability blocks (no mirror drift).

        The verdict answers the owner's live question -- "CAN this probe go
        anywhere after reaching orbit?" -- from the craft's own telemetry
        with the environment's own gate expressions, each mirrored VERBATIM:

        - can_land: deploy()'s gates -- the planet is landable, the bus
          throttle at the LOCAL flux is positive, the honest landing ticket
          exists (TWR can arrest the fall), and the pool AND the BUS TANK
          cover ticket + leak surcharge (B-2: the landing fires the bus
          alone, no cross-feed exists);
        - can_hop: travel_to_planet()'s gates per menu candidate -- land_ok
          at the target, the deficit-filtered booking is not None, the pool
          covers departure + leak + the target's landing reserve + its
          leak, and the bus tank carries its own flow share plus the riding
          reserve (bus_reserve_shortage_at <= 0);
        - can_refine: economy.refine()'s gates -- ore in the hold, tank
          space, an open chain-energy window and a legal substance plan
          (the same min-chain refine would convert THIS period);
        - can_skim: skim_belt()'s gates under the owner's SMALL_BODIES gate.

        stranded = not (can_land or can_hop or can_refine or can_skim): the
        craft has no executable program left in orbit. fuel_kg /
        bus_fuel_kg override the CURRENT reads so the recall gate can price
        the post-climb state; None reads the live tank.

        Pure: no mutation, no RNG draws, no wall clock (I-3/I-5); the
        tickets/bookings are the kernel's own planning functions (never
        draw -- the callers do). NOT a rescue: this is the physics of a
        dead-stick orbit, not help for the probes (§2 p.1).
        """
        fuel = ship.fuel_kg if fuel_kg is None else float(fuel_kg)
        bus = (
            ship.stage_fuel_kg(ship.bus_stage_index)
            if bus_fuel_kg is None
            else float(bus_fuel_kg)
        )
        verdict: dict[str, Any] = {
            "can_land": False,
            "landing_kg": None,
            "can_hop": False,
            "hop_min_kg": None,
            "hop_drift_kg": 0.0,
            "can_refine": False,
            "refine_ready_kg": 0.0,
            "can_skim": False,
            "stranded": False,
            # N44 (E-witness 42-(1), canon §15.4): the min-candidate's OWN
            # clock -- the seconds the booking will bank on the firing
            # modules (hop_burn_s: the impulsive t = dv*m0/F_eff over the
            # deficit-filtered set -- the decades-killer of an ion cruise,
            # dv counts out AND back on the interstellar legs) and the
            # transit calendar (hop_transit_s: the menu row's own basis).
            # Pure arithmetic of the walk that already ran -- published by
            # the launch plan and the stranded block on the DESIGNED path
            # (uniform craft keep the exact legacy verdict keys).
            "landing_burn_s": None,
            "hop_transit_s": None,
            "hop_burn_s": None,
        }
        planet = self._ship_planet(ship)
        worn = bool(ship.engine_worn_out)
        # N45 (C-No.2, canon 16.3): the burn-window thermal gate, mirrored
        # VERBATIM -- the verdict's doctrine (each gate expression mirrors
        # the entry points). An overhot firing set denies its burns the
        # SAME way travel/deploy/recall refuse: the row still prices (the
        # honest floor publishes), it just does not count as executable.
        # The craft KEEPS its local program (refine/skim live on) -- the
        # honest waiting state, never a strand by itself.
        from vnp_sim.engineering import bus_thermal

        # (1) can_land -- deploy()'s own gates, verbatim order.
        if planet.landable and not worn:
            theta_land = self._burn_throttle(ship, ship.bus_stage_index)
            if theta_land > 0.0:
                land_gated = bus_thermal.burn_overhot(
                    ship, ship.bus_stage_index, theta_land,
                    self._chain_flux(ship),
                )
                ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
                if theta_land < 1.0 and ship.stage_family_electric(
                    ship.bus_stage_index
                ):
                    thrust_sur *= theta_land
                # N51 (V-19, canon 23.1 Ф3): the FLY book -- the verdict
                # answers "can I land NOW" about the state it is ASKED
                # about (the RESOLVED fuel level: the live tank for the
                # orbiting verdict, the hypothetical post-ascent tank when
                # the launch plan projects), exactly like the deploy gate.
                ticket = surface_burn_ticket_ignition(
                    ship.dry_kg + ship.hold_kg + fuel,
                    low_orbit_speed_ms(planet),
                    thrust_sur,
                    surface_gravity_ms2(planet),
                    ue_sur,
                    stages_sur,
                    phase="landing",
                )
                if ticket is not None:
                    land_need = ticket[1] + self._leak_kg(ship, ticket[1])
                    verdict["landing_kg"] = land_need
                    # N44 (canon §15.4): the return ticket's own impulsive
                    # duration at the ticket's ignition mass on the SAME
                    # (theta-scaled) thrust the ticket was priced with --
                    # the plan publishes it as return_burn_s.
                    # N51 (V-19): the descent's seconds on the SAME
                    # resolved stack the ticket priced.
                    verdict["landing_burn_s"] = (
                        ticket[0]
                        * (ship.dry_kg + ship.hold_kg + fuel)
                        / thrust_sur
                    )
                    verdict["can_land"] = (
                        fuel + 1e-9 >= land_need
                        and bus + 1e-9 >= land_need
                        and not land_gated
                    )
        # (2) can_hop -- travel_to_planet()'s gates on the shared walk.
        # NO early break: hop_min_kg is the honest floor over EVERY priced
        # candidate (the menu's own row set), and the walk that finds an
        # affordable hop still completes it (the same work the menu does
        # every observation; the tickets are memoized pure functions).
        if not worn:
            theta = self._burn_throttle(ship, None)
            if theta > 0.0:
                hop_gated = bus_thermal.burn_overhot(
                    ship, None, theta, self._chain_flux(ship)
                )
                for parts in self._hop_candidates(ship):
                    tgt = self.planet(parts["planet_id"])
                    m_star = self.stars.get(tgt.star_id)
                    from vnp_sim.engineering.fleet_design import local_flux_w_m2

                    m_theta = self._burn_throttle_at(
                        ship,
                        ship.bus_stage_index,
                        local_flux_w_m2(
                            m_star.luminosity_solar if m_star else 1.0,
                            tgt.a_au,
                        ),
                    )
                    m_ue, m_thrust, m_stages = ship.surface_burn_params()
                    if m_theta < 1.0 and ship.stage_family_electric(
                        ship.bus_stage_index
                    ):
                        m_thrust *= m_theta
                    landing_ticket = surface_burn_ticket(
                        ship.dry_kg + ship.hold_kg,
                        low_orbit_speed_ms(tgt),
                        m_thrust,
                        surface_gravity_ms2(tgt),
                        m_ue,
                        m_stages,
                        phase="landing",
                    )
                    if landing_ticket is None:
                        continue  # land_ok=False: the gate refuses this row
                    landing_fuel = landing_ticket[1]
                    leak_land = self._leak_kg(ship, landing_fuel)
                    # hop_min_kg: the menu row's full price (dep + reserve,
                    # leak-scaled) over ALL priced candidates -- the honest
                    # observability floor (None when nothing prices at all).
                    # N42 (V-18, canon 12.4): the floor reads THE ONE BOOK --
                    # the same booking can_hop judges by (uniform craft: the
                    # booking IS the legacy staged_fuel_for_dv expression
                    # bit-identically; an unbookable row has no honest
                    # price and leaves the floor to the survivors).
                    # N51 (V-19, canon 23.1): the FLY book -- the floor
                    # reads the same ignition basis the menu row and the
                    # gate booking price from (the whole tank rides).
                    booking = ship.book_cluster_burn(
                        parts.get(
                            "ignition_kg",
                            ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                        ),
                        parts["dv_ms"],
                        theta,
                    )
                    if booking is None:
                        continue
                    fire, fuel_req_dep, _ue_m, th_m, _dm_m = booking
                    # N43 (V-20, canon §14.8): the drift rides the SAME walk --
                    # the atomic quote the menu published for this candidate
                    # is the projection the predicate subtracts (one book:
                    # menu row == strand projection == booking debit). The
                    # hop-min floor carries it so the pilot sees the price the
                    # booking pays; uniform craft add the exact 0.0.
                    _dr_p, drift_p_kg, bus_drift_p_kg, _zbo_p, _casc_p_n46 = (
                        self._hop_transit_drift(
                            ship, parts, tgt, fuel_req_dep, theta
                        )
                    )
                    row_price = (
                        fuel_req_dep + landing_fuel
                    ) * (1.0 + ship.tank_leak_frac) + drift_p_kg
                    if (
                        verdict["hop_min_kg"] is None
                        or row_price < verdict["hop_min_kg"]
                    ):
                        verdict["hop_min_kg"] = row_price
                        verdict["hop_drift_kg"] = drift_p_kg
                        # N46-II (canon 18.4): the CHEAPEST row's cascade
                        # count rides the same min row -- additive, only
                        # when blocks die inside the row's window.
                        if _casc_p_n46[0]:
                            verdict["hop_block_deaths_n"] = int(
                                _casc_p_n46[0]
                            )
                        elif "hop_block_deaths_n" in verdict:
                            del verdict["hop_block_deaths_n"]
                        # N44 (canon §15.4): the CHEAPEST candidate's clock
                        # rides the same min row -- the burn seconds the
                        # booking will bank on the firing modules (both
                        # travel branches bank exactly t = dv*m0/F_eff with
                        # F_eff = th_m, the booking's own thrust basis) and
                        # the transit seconds of the row's own calendar
                        # (intra: the Hohmann window; interstellar: the menu
                        # basis -- cruise cap over the eff-thrust accel).
                        # N51 (V-19): the booking's own ignition stack
                        # (the whole tank rides the departure burn).
                        verdict["hop_burn_s"] = parts["dv_ms"] * parts.get(
                            "ignition_kg",
                            (ship.dry_kg + ship.hold_kg + ship.fuel_kg),
                        ) / th_m
                        if parts["interstellar"]:
                            # The cruise cap lives in the sim module (the
                            # staged Tsiolkovsky budget) -- a runtime import
                            # keeps the module graph acyclic (the same lazy
                            # idiom as local_flux_w_m2 above).
                            from vnp_sim.universe.sim import hop_cruise_ms

                            _v_hop = hop_cruise_ms(
                                planet.star_id, tgt.star_id, ship.engine_name
                            )
                            # N51 (V-19, Ф5): the transit calendar on the
                            # REAL ignition stack (the menu's own basis).
                            _accel_hop = ship.burn_eff_thrust_n(
                                None, theta
                            ) / parts.get(
                                "ignition_kg",
                                (ship.dry_kg + ship.hold_kg + ship.fuel_kg),
                            )
                            verdict["hop_transit_s"] = hop_duration_s(
                                parts["dist_m"], _v_hop, _accel_hop
                            )
                        else:
                            verdict["hop_transit_s"] = parts["total_s"]
                    leak_dep = self._leak_kg(ship, fuel_req_dep)
                    if (
                        fuel + 1e-9
                        < fuel_req_dep + leak_dep + landing_fuel + leak_land
                        + drift_p_kg
                    ):
                        continue
                    if ship._bus_reserve_shortage_at(
                        bus, fire, theta, fuel_req_dep, leak_dep,
                        landing_fuel, leak_land, bus_drift_p_kg,
                    ) > 0.0:
                        continue
                    if not hop_gated:
                        verdict["can_hop"] = True
        # (3) can_refine -- economy.refine()'s own gates, verbatim, with ONE
        # honest generalization: the chain-energy window is evaluated at
        # the NEXT decision boundary (tick + DECIDE_EVERY_TICKS), never at
        # the instant the caller runs. A window spent THIS tick (the
        # recall's own launch synthesis stamps it) reopens one decision
        # period later -- a BOUNDED wait is a live program, not a strand;
        # reading the instant budget made the recall gate refuse ascents
        # whose orbit program (hold ore -> propellant) opens one window
        # later (the night-40 batch catch: recall_loads_ore_and_refuels_isru).
        from vnp_sim.engineering.production import (
            PROP_SYNTH_J_PER_KG,
            chain_budget_kg,
            synth_plan,
        )
        space = ship.fuel_cap_kg - fuel
        want = ship.hold_kg
        # B-1 (canon §21.4/V-18): the can_refine projection pays the SAME
        # stage book the refine action pays -- the staged Σ for the
        # LH2-measured path, the registered PROP_SYNTH basis for every
        # legacy degenerate. §21.3: the SAME parcel-mix share (the hold's
        # ore book; the unbooked fallback keeps the body's share).
        kind = ship.synth_product_kind()
        water = self.crust_water_wt(ship.planet_id) if ship.planet_id else None
        from vnp_sim.engineering.production import hold_ore_water_share

        water = hold_ore_water_share(ship, water)
        if kind == "LH2" and water is not None and water > 0.0:
            from vnp_sim.engineering.prop_stages import stage_energy_j_per_kg

            synth_j_per_kg = stage_energy_j_per_kg(water)
            # GEO-6 (gated): the readiness projection pays the SAME
            # structural premium the action seam pays (the mineral-bound
            # share of the booked water -- the projection must never be
            # cheaper than the act it green-lights).
            from vnp_sim.engineering.production import hold_ore_struct_share
            from vnp_sim.engineering.refinery import (
                books_active as _TM,
            )
            from vnp_sim.engineering.refinery import (
                structural_premium_j_per_kg_h2o as _prem,
            )

            if _TM():
                _sf = hold_ore_struct_share(ship)
                if _sf > 0.0:
                    from vnp_sim.engineering.prop_stages import staged_plan

                    _ppr = staged_plan(water).product_per_ore
                    if _ppr > 0.0:
                        synth_j_per_kg += _prem(_sf) * (
                            (1.0 / _ppr) * float(water)
                        )
        else:
            synth_j_per_kg = PROP_SYNTH_J_PER_KG
        budget = chain_budget_kg(
            ship,
            self.tick + DECIDE_EVERY_TICKS,
            synth_j_per_kg,
            self._chain_flux(ship),
        )
        plan = synth_plan(kind, water)
        ready = 0.0
        if want > 1e-9 and space > 1e-9 and budget > 1e-9 and plan is not None:
            if kind in ("", "storable") or water is None:
                conv = max(0.0, min(want, space, budget))
                if ship.stage_families:
                    conv = min(conv, ship.stage_fill_room_kg())
                ready = conv
            else:
                # B-1: the staged NET yields project the readiness (the
                # staged_plan call mirrors the refine action's books)
                from vnp_sim.engineering import prop_stages

                chain = prop_stages.staged_plan(water)
                room_kg = ship.stage_kind_room_kg(kind)
                ready = max(
                    0.0,
                    min(
                        want * chain.product_per_ore,
                        space,
                        budget,
                        room_kg,
                    ),
                )
        verdict["refine_ready_kg"] = ready
        verdict["can_refine"] = ready > 1e-9
        # (4) can_skim -- skim_belt()'s own gates under the owner gate.
        from vnp_sim.universe.minor import SKIM_DV_KMS, SMALL_BODIES

        if SMALL_BODIES and not worn:
            belt = next(
                (
                    b
                    for b in self.minor_bodies.get(ship.star_id, ())
                    if self.belt_mass_left.get(b.id, 0.0) > 1.0
                ),
                None,
            )
            if belt is not None and ship.hold_cap_kg - ship.hold_kg > 1e-9:
                # N42 (V-18, canon 12.4): the skim gate mirrors the ACTION's
                # book -- designed craft price the atomic cluster burn
                # (booking, deficit fixed point included); uniform craft
                # keep the legacy single-stage expression bit-identically.
                # N51 (V-19, canon 23.1): the FLY book -- the skim burn
                # prices from the REAL ignition stack (the tank rides).
                if ship.stage_families:
                    skim_booking = ship.book_cluster_burn(
                        ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                        SKIM_DV_KMS * 1000.0,
                        1.0,
                    )
                    burn_kg = (
                        skim_booking[1] if skim_booking is not None
                        else float("inf")
                    )
                else:
                    burn_kg = staged_burn_from_ignition(
                        ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                        SKIM_DV_KMS * 1000.0,
                        ship.ue_ms,
                        ship._firing_stages_n(),
                    )
                verdict["can_skim"] = fuel + 1e-9 >= burn_kg
        verdict["stranded"] = not (
            verdict["can_land"]
            or verdict["can_hop"]
            or verdict["can_refine"]
            or verdict["can_skim"]
        )
        return verdict

    def _check_fleet_mortality(self) -> None:
        """PHYS stage 7 (spec §10.3 level 4, PLAN 4.8): bus death is terminal.

        The burn-heat fatigue of the bus is irreparable; at D >= 1.0 the
        probe is lost -- hard, irreversible, its fleet slot frees for the
        next generation (this is the turnover that keeps the evolution
        running under MAX_SHIPS). A derelict in deep space is unrecoverable
        (class-C); rovers already on a surface keep working under their own
        wear system and die their own deaths.

        TZ-SIM-DEEPENING §21 p.3 (night 40): the STRANDED ORBIT joins bus
        wear as a terminal state -- the owner's live directive: a probe that
        reached orbit with no program left (no hop, no landing, no refine)
        must DIE after a bounded vigil, not hang "waiting" forever. The
        episode is observable (SHIP_STRANDED once + the stranded telemetry
        block with its deadline); any recovery (the pilot refines, a hop
        becomes affordable) resets the vigil honestly; at STRAND_GRACE_TICKS
        of CONTINUOUS stranding the probe is LOST, irreversibly (I-2).
        """
        for ship in list(self.ships.values()):
            if ship.bus_wear >= 1.0:
                self._emit(
                    "SHIP_LOST",
                    ship_id=ship.id,
                    cause="bus_wear_exhausted",
                    state=ship.state,
                    gen=ship.gen,
                    hops=ship.hops,
                    stars=len(ship.visited_stars),
                    children=ship.children,
                    engine_hours=round(ship.engine_hours, 2),
                )
                # The family tree remembers the dead (PLAN 4.8: death is
                # terminal -- and visible in the viewer's genealogy).
                self.deaths[ship.id] = {
                    "tick": self.tick,
                    "cause": "bus_wear_exhausted",
                    "state": ship.state,
                    "star_id": ship.star_id,
                    "planet_id": ship.planet_id,
                    "gen": ship.gen,
                }
                del self.ships[ship.id]
        # --- §21: the stranded-orbit vigil (the scan runs on the SAME decide
        # grid that polls the bots and maintains the rovers, so a pilot has
        # a full decision period to act between the announcement and any
        # later re-check; recovery paths refine the tank or open a hop).
        for ship in list(self.ships.values()):
            if ship.state != "ORBITING":
                if ship.stranded_tick is not None:
                    # Departure/landing/reset: the craft is not in the
                    # stranded state -- the vigil is over (honest reset).
                    ship.stranded_tick = None
                continue
            verdict = self._orbit_strand_state(ship)
            if not verdict["stranded"]:
                if ship.stranded_tick is not None:
                    # The pilot acted (a refine closed the gap) or a window
                    # opened: the episode ends without a loss.
                    ship.stranded_tick = None
                continue
            if ship.stranded_tick is None:
                ship.stranded_tick = self.tick
                self._emit(
                    "SHIP_STRANDED",
                    ship_id=ship.id,
                    planet_id=ship.planet_id,
                    fuel_kg=round(ship.fuel_kg, 1),
                    hop_min_kg=(
                        None
                        if verdict["hop_min_kg"] is None
                        else round(verdict["hop_min_kg"], 1)
                    ),
                    landing_kg=(
                        None
                        if verdict["landing_kg"] is None
                        else round(verdict["landing_kg"], 1)
                    ),
                    refine_ready_kg=round(verdict["refine_ready_kg"], 1),
                    deadline_tick=self.tick + _sim.STRAND_GRACE_TICKS,
                )
            elif self.tick - ship.stranded_tick >= _sim.STRAND_GRACE_TICKS:
                years = (self.tick - ship.stranded_tick) / TICKS_PER_YEAR
                self._emit(
                    "SHIP_LOST",
                    ship_id=ship.id,
                    cause="stranded_in_orbit",
                    state=ship.state,
                    gen=ship.gen,
                    hops=ship.hops,
                    stars=len(ship.visited_stars),
                    children=ship.children,
                    engine_hours=round(ship.engine_hours, 2),
                    stranded_for_years=round(years, 2),
                )
                self.deaths[ship.id] = {
                    "tick": self.tick,
                    "cause": "stranded_in_orbit",
                    "state": ship.state,
                    "star_id": ship.star_id,
                    "planet_id": ship.planet_id,
                    "gen": ship.gen,
                }
                del self.ships[ship.id]

    # --- N43 (V-20 "CRYO DRIFT", canon §14.5): the boil-off book ----------

    def _emit_cryo_drift_once(self, ship: Ship, rate_kg_day: float,
                              zbo_w: float, lh2_kg: float, lox_kg: float) -> None:
        """The ONE CRYO_DRIFT event of the craft's life (the once-guard
        pattern of SHIP_STRANDED/modules_announced): the first scan that
        finds boiled propellant announces the state with the cumulative
        counter; the live numbers keep flowing through the observation's
        ``cryo`` block, the event never repeats."""
        if getattr(ship, "cryo_announced", False):
            return
        ship.cryo_announced = True
        self._emit(
            "CRYO_DRIFT",
            ship_id=ship.id,
            boiled_kg=round(float(getattr(ship, "boiled_kg", 0.0)), 1),
            rate_kg_day=round(rate_kg_day, 3),
            zbo_w=round(zbo_w, 1),
            lh2_kg=round(lh2_kg, 1),
            lox_kg=round(lox_kg, 1),
        )

    def _debit_cryo_drift(
        self, ship: Ship, debits, zbo_w_s: float, transit_s: float = 0.0
    ) -> None:
        """Apply the per-slot boil-off debits (the scan's station chunk and
        the booking's ATOMIC transit stream share this one writer).

        Each (stage, which, kind, kg) clamps at its OWN slot's stock (an
        empty tank cannot go negative; the clamped remainder simply never
        happened -- the vent is bounded by the liquid that exists), the
        ship-level pool mirror resyncs, ``boiled_kg`` grows by the actual
        debited mass and the ZBO window ledger books the coolers' draw.

        N46-II (canon §18.4): ``transit_s`` -- the booking's own window --
        ALSO banks the cruise into the reactor blocks' ledger (the exact
        death cap, ``reactor_bank_transit``) and announces the crossed
        blocks through the EXISTING point (once per block). The aging
        keys on the LEDGER, not the cryo slots: a blocked STORABLE stack
        ages through its cruise too (the blocks run the bus either way).
        Default 0.0 = the station scan's chunk: no aging, today's exact
        behavior.
        """
        if not debits and zbo_w_s <= 0.0 and transit_s <= 0.0:
            return
        # N46-II (canon §18.4): the cruise ages the blocks FIRST -- the
        # aging is the cruise's OWN book, independent of the tanks (a
        # blocked STORABLE stack ages through its cruise too: the blocks
        # run the bus either way). The exact death cap, the announcement
        # through the EXISTING point (once per block, idempotent). The
        # no-ledger read is a pure [] -- the legacy booking's behavior is
        # unchanged statement-for-statement. UNDER THE VON_CRYO GATE
        # (§18.7(f), the §14.11 differential hatch): "0" reproduces the
        # pre-slice tree -- the cascade is a cryo-branch feature, so a
        # gate-off run never ages (the anchor matrix keeps every gate-off
        # tree byte-identical to the pre-N43 state).
        if transit_s > 0.0:
            from vnp_sim.engineering.cryo import CRYO
            from vnp_sim.universe.propulsion import reactor_bank_transit

            if CRYO and reactor_bank_transit(ship, transit_s):
                self._announce_module_failures(ship)
        if not debits and zbo_w_s <= 0.0:
            return
        ship._seed_stage_stocks_once()
        structs = ship.stage_structs
        vented = 0.0
        for j, which, _kind, kg in debits:
            if kg <= 0.0:
                continue
            jj = max(0, min(int(j), len(structs) - 1))
            st = structs[jj]
            if which == "oxidizer":
                stock = float(st.propellant_2_kg)
                take = min(kg, stock)
                st.propellant_2_kg = stock - take
            else:
                stock = float(st.propellant_kg)
                take = min(kg, stock)
                st.propellant_kg = stock - take
            vented += take
        if vented > 0.0:
            ship.boiled_kg = float(getattr(ship, "boiled_kg", 0.0)) + vented
            ship._sync_fuel_from_stocks()
        if zbo_w_s > 0.0:
            ship.zbo_draw_w_s = float(getattr(ship, "zbo_draw_w_s", 0.0)) + zbo_w_s
        if vented > 0.0:
            # The one-event guard reads the LIVE state (not the caller's
            # estimate): both the station scan and the atomic transit debit
            # announce through here with the same contract.
            flux = self._chain_flux(ship) if ship.state != "TRANSIT" else 0.0
            state = self._live_cryo_view(ship, flux)
            self._emit_cryo_drift_once(
                ship, state["rate_kg_day"], state["zbo_w"],
                state["lh2_kg"], state["lox_kg"],
            )

    def _live_cryo_view(self, ship: Ship, flux_w_m2: float) -> dict:
        """The observation view of the drift state (canon §14.9): the live
        passive rate, the coolers' demand, the cumulative vent and the
        per-substance stocks -- all from the ONE physics module, no mirrors.
        N45 (canon §16.4): the parasitic term prices at the LIVE bus node
        (the caller's station flux)."""
        from vnp_sim.engineering import bus_thermal, cryo

        st = cryo.ship_drift_state(
            ship, flux_w_m2, bus_thermal.bus_k_for(ship, flux_w_m2)
        )
        return {
            "rate_kg_day": st["rate_kg_s"] * 86400.0,
            "zbo_w": st["zbo_w"],
            "boiled_kg": float(getattr(ship, "boiled_kg", 0.0)),
            "lh2_kg": st["lh2_kg"],
            "lox_kg": st["lox_kg"],
        }

    def _cryo_drift_scan(self) -> None:
        """The DECIDE-grid boil-off scan (canon §14.5; the SAME lattice the
        mortality scan runs on -- a pilot has a full decision period between
        the announcement and the next re-check).

        Station states (ORBITING/LANDED) debit continuously: dt is the
        elapsed grid time since the last stamp (the warp path lands on the
        same lattice), the flux is the craft's own weather-aware station
        flux (_chain_flux, ENV-1), the ZBO interception draws on the FULL
        chain_power_w book (farm + aged reactors + PMAD cap -- the one
        power source every energy consumer reads) and books its draw into
        the chain window (chain_budget_kg shares the joules with the ISRU
        line, the V-8b idiom). TRANSIT ships are SKIPPED: their drift was
        debited ATOMICALLY at departure (the impulsive doctrine, canon
        §14.8) -- the scan only re-stamps the clock so the first station
        period after arrival starts from the grid. Ships without cryo
        slots exit before ANY state mutation: the uniform fleet's anchors
        stay byte-identical, and the gate VON_CRYO=0 keeps even the
        designed cryo stacks on the exact pre-slice paths."""
        from vnp_sim.engineering import cryo

        if not cryo.CRYO:
            return
        for ship in list(self.ships.values()):
            if not cryo.ship_cryo_slots(ship):
                continue
            if ship.state == "TRANSIT":
                if getattr(ship, "cryo_tick", -1) != self.tick:
                    ship.cryo_tick = self.tick
                continue
            prev = int(getattr(ship, "cryo_tick", -1))
            if prev < 0:
                # The honest resume: a fresh/pre-slice craft stamps without
                # debiting -- no retroactive losses (the 3-R doctrine).
                ship.cryo_tick = self.tick
                continue
            elapsed = self.tick - prev
            if elapsed <= 0:
                continue
            ship.cryo_tick = self.tick
            dt_s = elapsed * TICK_SECONDS
            flux = self._chain_flux(ship)
            from vnp_sim.engineering.production import chain_power_w

            surplus = chain_power_w(ship, flux)
            # N45 (C-No.2, canon 16.4): the window prices its parasitic
            # term at the LIVE bus node -- the craft's own steady state at
            # this station (the thermostat holds 280 K wherever the ONE
            # power book can feed the heaters: a fission craft holds
            # anywhere, a farm craft only in the light; a cold bus is the
            # honest CHEAPER drift). The gate-closed path reads the exact
            # pre-slice constant through bus_k_for's own default.
            from vnp_sim.engineering import bus_thermal

            bus_k = bus_thermal.bus_k_for(ship, flux)
            rates, draw_w = cryo.drift_debits_after_zbo(
                ship, flux, surplus, bus_k
            )
            if not rates and draw_w <= 0.0:
                continue
            # N44 (C-№4, canon §15.2): the powered window's REACTOR-HOURS.
            # The station ZBO feeds from the ONE chain book (farm + the
            # craft's BOOKED blocks + PMAD); the booked blocks that ran the
            # coolers age on the window's wall-clock -- the same class-B
            # simplification the burns make (a burn at theta < 1 banks the
            # full t: load-fraction aging is not modeled). A window whose
            # coolers drew nothing (draw_w == 0: no demand, or no surplus)
            # banks nothing; a craft without booked blocks no-ops inside
            # bank_reactor_s (the empty ledger) and the stages' LOCAL blocks
            # stay untouched (B-4: the chain feeds from the SHIP bus, a
            # local section feeds only its own burns). The transit's
            # millennia-ZBO stays unbanked -- the registered class-B
            # leftover of §14.11. A block crossing its threshold on this
            # bank announces through the ONE existing idempotent emitter.
            if draw_w > 0.0:
                ship.bank_reactor_s(dt_s)
                self._announce_module_failures(ship)
            debits = tuple(
                (j, which, kind, rate * dt_s)
                for j, which, kind, rate in rates
            )
            self._debit_cryo_drift(ship, debits, draw_w * dt_s)

    def _family_experience(self, family: str) -> int:
        """Proven practice of one drive family (Э6; PHASE 10-3 single input).

        engine_maturity[family] (what the industry PRODUCED, Э2/Э3) plus
        engine_service_record[family] (the operations the family's engines
        actually flew, Э6). Both ledgers are lazy-compatible: a missing entry
        is 0 -- pre-Э6 pickles read 0 experience (their benches keep the
        exact historical odds until the fleet earns practice from now on;
        the maturity half of the ledger they already carry).
        """
        maturity = int((getattr(self, "engine_maturity", {}) or {}).get(family, 0))
        service = int(
            (getattr(self, "engine_service_record", {}) or {}).get(family, 0)
        )
        return maturity + service

    def _note_engine_service(self, ship: Ship, stage: int | None = None) -> None:
        """Book one successful operating burn into the families' ledger (Э6).

        Called at the burn EXECUTION points only -- after the fuel was priced
        and paid and burn_time_s banked the real seconds: a refused burn
        (not_enough_fuel / landing_impossible / engine_worn_out) never reaches
        a booking line, so the record counts operations performed WITHOUT
        refusal (the honest "experience" of TZ §4.1.3). Core state, no event
        emitted (the witness event stream is untouched); the record is
        monotone (operations do not un-happen) and pickle-compatible.
        """
        rec = getattr(self, "engine_service_record", None)
        if not isinstance(rec, dict):
            rec = {}
            self.engine_service_record = rec
        for fam in ship.burn_families(stage):
            rec[fam] = int(rec.get(fam, 0)) + 1

    def _burn_throttle(self, ship: Ship, stage: int | None) -> float:
        """PHASE 3-T (TZ-SIM-DEEPENING §12): the burn's throttle factor.

        SUPERSEDES the Э8 outright refusal (PHASE 3-P): the TZ §4 п.3
        authorized BOTH variants ("честный отказ ... или дросселирование"),
        Э8 fixed refusal for its slice, and PLAN §6.5 / PROPULSION_REALISM
        §3 п.6 recorded throttling as the documented future slice -- set in
        motion by the owner directive 2026-12-15 ("переходи к следующему
        рекомендуемому шагу"). theta = min(1, supply/demand): the electric
        modules fire at the fraction of rated power the craft's power system
        can draw; the booked electric thrust scales by theta (the tickets
        re-price honestly -- gravity losses rise), the duration banks
        1/theta engine hours (the honest price of a long weak burn), the
        telemetry publishes the drawn kW and the additive `throttle` field.
        theta = 1.0 is the EXACT Э8 pass branch (bit-identical); theta = 0
        (zero supply -- no farm light, no booked reactor) keeps the Э8
        refusal (`insufficient_power`): a burn cannot start on zero watts,
        and reverting to the Э8 variant is one threshold line here.

        The SUPPLY is the craft's power system at the LOCAL station -- the
        SAME honest pacing the production chain uses (chain_power_w: the
        farm 700 m2 x eta 0.32 x the local flux, scaled with dry mass,
        degraded by panel_health, PLUS the design's BOOKED fission blocks --
        PHASE 3-E, TZ-SIM-DEEPENING §11: SP-100-class units, 100 kWe each,
        a source INDEPENDENT of the solar flux; a booked reactor makes the
        electric families the honest ALL-SYSTEM class, real NEP hardware).
        Class-B simplification, stated in PROPULSION_REALISM §1/§6: the ion
        module's OWN SP-100-class fission block is part of its reference
        MASS/TRL story, but stays UNBOOKED in the bus ledger -- ignoring an
        unbooked source is the conservative direction (it can only throttle
        harder; a design that wants nuclear burns BOOKS an explicit reactor
        component with its full mass). A craft far from the star (array ~0)
        without a booked reactor honestly throttles to nothing -- theta 0
        refuses the burn outright.
        """
        demand_w = ship.electric_burn_demand_w(stage)
        if demand_w <= 0.0:
            return 1.0  # non-electric burns are bit-identical (witness safe)
        from vnp_sim.engineering.production import chain_power_w

        supply = chain_power_w(ship, self._chain_flux(ship))
        # B-4 (TZ-CORE-1-VARIANT-B §10 п.3/п.4, cycle 7): the FIRING
        # stage's LOCAL sources supplement the SHIP-BUS supply for ITS OWN
        # theta only -- the ship bus feeds every attached stage (the R2
        # architecture: the hull IS the bus stage), and a stage's own
        # wing/blocks feed nobody else (no routing without the explicit
        # cross_feed hardware, §4). The supplement is a PURE additive
        # term on the same supply the demand shares: an all-zero record
        # (every uniform ship, every pre-B-4 designed stack) adds EXACTLY
        # 0.0 W and the float sum stays bit-identical (IEEE: x + 0.0 = x).
        supply += ship.stage_local_supply_w(stage, self._chain_flux(ship))
        return ship.burn_throttle_factor(stage, supply)

    def _burn_throttle_at(self, ship: Ship, stage: int | None, flux_w_m2: float) -> float:
        """PHASE 3-T: the throttle factor at an ARBITRARY station's flux.

        The departure's landing reserve prices the TARGET world's clear-sky
        supply (`local_flux_w_m2` of the target's star and orbit): the
        guarantee "the craft can still deorbit at the destination" must hold
        under the throttle it will actually fly there. The REAL landing
        re-checks at the deploy gate with the local weather (ENV-1) -- the
        arrival's own theta.
        """
        from vnp_sim.engineering.production import chain_power_w

        # B-4: the stage-local supplement at the ARBITRARY station's flux
        # (the departure's landing reserve prices the TARGET world's sky).
        supply = chain_power_w(ship, flux_w_m2)
        supply += ship.stage_local_supply_w(stage, flux_w_m2)
        return ship.burn_throttle_factor(stage, supply)

    def _bench_new_drive(
        self,
        *,
        stream: str,
        thrust_n: float,
        engine_name: str,
        novelty: int,
        fuel_available_kg: float,
        tank_defect_p: float = 0.0,
        quality: float = 1.0,
    ) -> tuple[dict[str, Any], float]:
        """PHYS stage 11 (spec §16): bench acceptance fire of a fresh stack.

        Real propellant (F/ue · BENCH_BURN_S) drawn from `fuel_available_kg`;
        the verdict is deterministic through `stream`. Returns (report, the
        worn hours the bench leaves in the new module's ledger). A defect is
        MEASURED at the bench -- never invented mid-flight -- and the
        controller decides (§16): refit the module or accept degraded ue.
        PHYS stage 12: with tank_defect_p > 0 the bench also checks the
        TANK seal (§16 герметичность); a found leak sets the craft's
        tank_leak_frac -- the caller applies it from the report.
        PHASE 7 deeper: `quality` is the LOT quality of the batch (the QC
        bridge, quality.py failure_rate_factor: a scrap emergency lot doubles
        the odds, a refined spare keeps the baseline). 1.0 is the historical
        behavior -- the same stream, the same draw, bit-identical.
        """
        from vnp_sim.universe.bots import DeterministicRng

        eng: Engine = ENGINE_ROSTER[engine_name]
        rng = DeterministicRng(generator(stream_seed(self.seed, stream)))
        from vnp_sim.engineering.quality import failure_rate_factor

        defect_p = (
            bench_defect_p(novelty, tech_level(self))
            * failure_rate_factor(quality)
            # Э6 (TZ-MULTISTAGE-TECH §4.3): the family's proven practice
            # (proven builds + successful operations) lowers the defect odds
            # by the saturating factor; experience 0 = exactly 1.0 (legacy).
            * family_defect_factor(self._family_experience(engine_name))
        )
        report = bench_acceptance(
            thrust_n=thrust_n,
            ue_ms=eng.exhaust_velocity_ms,
            rated_burn_s=eng.rated_burn_s,
            fuel_available_kg=max(0.0, fuel_available_kg),
            defect_p=defect_p,
            rng=rng,
            tank_defect_p=tank_defect_p,
        )
        return report, report["wear_s"]

    def _nav_correction_burn(self, ship: Ship) -> None:
        """PHASE 4: pay the arrival correction for the class-B burn error.

        The departure burn executed with a relative error (navigation.py,
        owner-gated): the residual dv is linearized as |eps| x dv and is
        paid HERE, at the arrival apsis, from the ship's own tank -- priced
        by the staged inverse (same as every burn) and charging drive hours.
        An unaffordable correction stays UNPAID: the deficit is visible in
        fuel_kg and in the NAV_CORRECTION_DEFICIT event, and the existing
        honest reserve mechanics refuse the next priced action. Fields reset
        in both branches (one correction per hop).
        """
        if (not navigation.NAV_UNCERTAINTY
                or ship.nav_eps == 0.0 or ship.nav_dv_ms <= 0.0):
            ship.nav_eps = 0.0
            ship.nav_dv_ms = 0.0
            return
        corr_dv = correction_dv_ms(ship.nav_dv_ms, ship.nav_eps)
        # Э8 -> PHASE 3-T: the correction is a real burn of the cruise set
        # -- a zero supply leaves it UNPAID (the honest deficit branch below,
        # the same answer as no fuel); a partial supply throttles it: the
        # correction banks 1/theta hours on the throttled thrust and the
        # event publishes the drawn kW + `throttle`.
        theta_corr = self._burn_throttle(ship, 0)
        # N42 (V-18, canon 12.3 F-3): the DESIGNED correction is ONE ATOMIC
        # CLUSTER BURN through the booking book -- the price the parallel
        # flow-share debit delivers EXACTLY, the deficit fixed point (a
        # stage whose tank cannot cover its share drops out, the ticket
        # re-prices on the survivors), the whole-set hours and the set
        # demand (the same numbers every cruise burn books). The unbookable
        # correction stays UNPAID and the deficit event quotes the honest
        # full-set atomic price (what the tanks WOULD need to cover their
        # flow shares -- the same F-1 formula, no fixed point). Uniform
        # craft: the legacy single-pool walk bit-identically (the
        # staged_fuel facade price, the pool subtraction, stage-0 hours).
        nav_fire: tuple[int, ...] = ()
        shares_nav: tuple[float, ...] | None = None
        thrust_nav: float | None = None
        demand_nav: float | None = None
        # N51 (V-19, canon 23.1): the FLY book -- the correction prices
        # from the REAL ignition stack (the whole tank rides the burn).
        nav_ignition = ship.dry_kg + ship.hold_kg + ship.fuel_kg
        if ship.stage_families:
            booking = ship.book_cluster_burn(nav_ignition, corr_dv, theta_corr)
            if booking is not None:
                nav_fire, corr_fuel, _ue_nav, thrust_nav, demand_nav = booking
                shares_nav = ship.cluster_flow_shares(nav_fire, theta_corr)
            else:
                fire_all = ship.burn_set_stages(None)
                ue_all = (
                    ship.set_ue_eff_ms(fire_all, theta_corr)
                    if fire_all
                    else ship.ue_ms
                )
                corr_fuel = ignition_burn_kg(nav_ignition, corr_dv, ue_all)
        else:
            corr_fuel = staged_burn_from_ignition(
                nav_ignition, corr_dv, ship.ue_ms, ship._firing_stages_n()
            )
        leak = self._leak_kg(ship, corr_fuel) if corr_fuel > 0.0 else 0.0
        # B-2: the debit follows the book that priced it -- the designed
        # correction draws the FIRING tanks by their flow shares (inside
        # draw_cluster_fuel), the uniform ship draws the single pool
        # bit-identically.
        if (
            ship.fuel_kg + 1e-9 >= corr_fuel + leak
            and theta_corr > 0.0
            and (not ship.stage_families or nav_fire)
        ):
            if nav_fire:
                # N51 (V-19): the correction's duration pushes the REAL
                # stack (captured before the draw).
                _ign_corr = ship.dry_kg + ship.hold_kg + ship.fuel_kg
                ship.draw_cluster_fuel(nav_fire, theta_corr, corr_fuel)
                t_corr = ship.burn_time_s(
                    corr_dv, corr_fuel, thrust_nav, fire=nav_fire,
                    ignition_mass_kg=_ign_corr,
                )
                draw_demand_w = demand_nav
            else:
                # N51 (V-19): the uniform correction pushes the REAL stack
                # too (captured before the pool subtraction).
                _ign_corr_u = ship.dry_kg + ship.hold_kg + ship.fuel_kg
                ship.fuel_kg = max(0.0, ship.fuel_kg - corr_fuel)
                corr_thrust = ship.cruise_thrust_n
                # V-8b (§18): the correction draws the CRUISE stage's demand
                # at ignition (stage 0); both branches book theta_corr x
                # demand x t (the unthrottled branch's theta_corr is
                # exactly 1.0 -- or the stage is non-electric and the
                # demand is 0.0 anyway).
                draw_demand_w = ship.electric_burn_demand_w(0)
                if theta_corr < 1.0 and ship.stage_family_electric(0):
                    corr_thrust *= theta_corr
                    t_corr = ship.burn_time_s(
                        corr_dv, corr_fuel, corr_thrust, stage=0,
                        ignition_mass_kg=_ign_corr_u,
                    )
                else:
                    t_corr = ship.burn_time_s(
                        corr_dv, corr_fuel, ship.cruise_thrust_n, stage=0,
                        ignition_mass_kg=_ign_corr_u,
                    )
            ship.book_burn_draw(theta_corr, draw_demand_w, t_corr)
            self._note_engine_service(ship, 0)  # Э6: the correction flew
            leak = self._charge_leak(
                ship, corr_fuel, nav_fire, shares_nav
            )
            corr_kw = ship.electric_burn_demand_w(0) / 1000.0
            corr_power: dict[str, Any] = {}
            if corr_kw > 0.0:
                if theta_corr < 1.0:
                    corr_power["burn_power_kw"] = round(corr_kw * theta_corr, 1)
                    corr_power["throttle"] = round(theta_corr, 3)
                else:
                    corr_power["burn_power_kw"] = round(corr_kw, 1)
            self._emit(
                "SHIP_CORRECTION_BURN",
                ship_id=ship.id,
                planet_id=ship.planet_id,
                residual_dv_kms=round(corr_dv / 1000.0, 4),
                fuel_kg=round(corr_fuel, 1),
                leaked_kg=round(leak, 1),
                eps=round(ship.nav_eps, 6),
                burn_no=ship.nav_burn_no,
                # Э8/3-T: the correction's kW, only for electric burns.
                **corr_power,
            )
        else:
            self._emit(
                "NAV_CORRECTION_DEFICIT",
                ship_id=ship.id,
                planet_id=ship.planet_id,
                residual_dv_kms=round(corr_dv / 1000.0, 4),
                needed_kg=round(corr_fuel + leak, 1),
                have_kg=round(ship.fuel_kg, 1),
                eps=round(ship.nav_eps, 6),
                burn_no=ship.nav_burn_no,
            )
        ship.nav_eps = 0.0
        ship.nav_dv_ms = 0.0

    def _resolve_flyby(self, ship: Ship) -> None:
        """PHASE 4 completion: the scheduled gravity-assist crossing.

        Gravity does the work, so the books change by NOTHING here (no fuel,
        no drive hours -- the pump gain is baked into the ticket priced at
        launch). This is honest telemetry: the fleet's history shows WHERE
        and HOW BIG the assist was. One-shot (flyby_done guards, §6.3); the
        fields reset at arrival.
        """
        if ship.state != "TRANSIT" or ship.flyby_done:
            return
        ship.flyby_done = True
        self._emit(
            "SHIP_FLYBY",
            ship_id=ship.id,
            assist_id=ship.flyby_assist_id,
            pump_dv_kms=round(ship.flyby_pump_dv_ms / 1000.0, 3),
        )

    def _arrive(self, ship: Ship) -> None:
        target = self.planet(ship.target_planet_id)
        ship.state = "ORBITING"
        ship.star_id = target.star_id
        ship.planet_id = target.id
        # Э9 (PHASE 3-S): the sail stage's thrust context follows the craft
        # -- the photon pressure at the NEW station (inverse square).
        ship.planet_a_au = float(target.a_au)
        ship.target_planet_id = ""
        ship.wait_ticks = 0
        ship.hops += 1
        # PHASE 6 (observability.py): a probe in low orbit maps the deposits
        # (class-B survey assumption -- one pass is enough at this
        # resolution). Gate-closed this is bookkeeping only.
        # GEO-5: the ARRIVING ship records the world in its knowledge map.
        self._mark_surveyed(target.id, ship)
        # PHASE 4 completion: the assist is behind the ship now -- the fields
        # reset with the hop. (A flyby released in the same work unit as the
        # arrival was resolved BEFORE this call: the belt only checks ships
        # still in TRANSIT, so the cleared flyby_done here is safe.)
        ship.flyby_tick = 0
        ship.flyby_assist_id = ""
        ship.flyby_pump_dv_ms = 0.0
        ship.flyby_done = False
        self._nav_correction_burn(ship)
        if target.star_id not in ship.visited_stars:
            ship.visited_stars = (*ship.visited_stars, target.star_id)
        # Э1 (TZ-MULTISTAGE-TECH §5.2): the arrival feeds the historical
        # high-water registry (the gate's monotone input) -- the visited_stars
        # tuple above dies with the ship, the registry does not.
        self.note_star_reached(target.star_id)
        try:
            inter = self.planet(ship.depart_planet_id).star_id != target.star_id
        except KeyError:
            inter = False
        self._emit(
            "SHIP_ARRIVED",
            ship_id=ship.id,
            planet_id=target.id,
            star_id=target.star_id,
            gen=ship.gen,
            hops=ship.hops,
            stars_visited=len(ship.visited_stars),
            interstellar=inter,
        )


# --- late module binding (the namespace seam; see the module docstring) ------
import vnp_sim.universe.sim as _sim  # noqa: E402  (bottom: breaks the cycle)
