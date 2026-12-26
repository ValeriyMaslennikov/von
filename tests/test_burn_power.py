"""Э8 (TZ-SIM-DEEPENING §4, PHASE 3-P) + PHASE 3-T (§12): electric burns
pay real kW -- and THROTTLE honestly when the supply cannot cover the wall.

The Э8 slice fixed the outright refusal ("insufficient_power"); PHASE 3-T
supersedes it with the throttle variant the TZ §4 п.3 authorized from the
start (theta = min(1, supply/demand): the booked electric thrust scales,
the duration banks 1/theta engine hours, telemetry publishes the drawn kW
and the additive `throttle` field). Only a ZERO supply refuses outright
now (a burn cannot start on zero watts).

Pinned here:
- the demand model: power_kw x alive modules of every ELECTRIC family that
  fires the burn; power_kw=0 families (chemical/NTR/pulse/fusion) demand
  nothing and keep the bit-identical paths (the witness hash proves it);
- the supply model: the craft's solar array at the LOCAL flux -- the SAME
  chain_power_w pacing the production chain uses (700 m2, eta 0.32, dry-mass
  scale, panel_health);
- the throttle branches: the Э8 pass branch is exactly theta = 1.0 (the
  burns that flew before book the same numbers); a zero supply is theta = 0
  and refuses; 0 < theta < 1 throttles;
- the fuel invariant: a ue-priced ticket (Tsiolkovsky) does not depend on
  thrust -- the throttled departure spends the EXACT staged price;
- the hours 1/theta: a throttled correction banks dv*m0/(F*theta) seconds
  (the honest price of a long weak burn);
- the honest refusal names: a uniform ion craft at a dim station now
  reaches the TWR gates and is refused by PHYSICS (landing_impossible),
  not by the power book -- thrust, not power, is its real limit;
- the ion-cruise + chemical-bus DESIGNED stack at a dim station FLIES
  throttled on the bus's honest landing ticket (the ion stage draws its
  throttled kW; the chem bus thrust never scales);
- the burn events carry burn_power_kw ONLY for electric burns (additive;
  `throttle` appears only when theta < 1).
"""

from __future__ import annotations

import math
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering.production import chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 20261212

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _ion_genome(stages: int = 1, bus: str | None = None, fuel_frac: float = 2.0) -> Genome:
    kwargs = dict(
        engine_name="electric-ion",
        stages=stages,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.7,
        engines=2,
        traits=dict(TRAITS),
    )
    if bus is not None:
        kwargs["stage_engines"] = ("electric-ion", bus)
        # B-2/N32 (dated reason, the mixed_stack_booking twin): with live
        # tanks the landing reserve rides the BUS tank -- 0.5/0.5 leaves
        # the bus 1.9 t short of its honest eps-eri reserve + departure
        # share. The ticket/ue pins are share-independent.
        kwargs["stage_fuel_frac"] = (0.3, 0.7)
    return Genome(**kwargs)


def _ion_ship(
    sim: SimState, ship_id: str, star: str, planet: str,
    bus: str | None = None, fuel_frac: float = 2.0,
):
    sim.spawn_ship(
        ship_id, star, planet, is_bot=False,
        genome=_ion_genome(2 if bus else 1, bus, fuel_frac),
    )
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


# --- the demand model ---------------------------------------------------------


def test_demand_zero_for_non_electric_families():
    sim = _sim()
    sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["C-1"]
    assert ship.engine.power_kw == 0.0  # NTR seed: no electric demand
    assert ship.electric_burn_demand_w(None) == 0.0
    assert ship.electric_burn_demand_w(0) == 0.0


def test_demand_counts_electric_modules():
    sim = _sim()
    ship = _ion_ship(sim, "I-1", "sol", "sol-p1")
    kw = ship.engine.power_kw
    assert kw > 0.0  # the ion family is the roster's electric family
    n = ship.alive_module_count()
    assert ship.electric_burn_demand_w(None) == kw * 1000.0 * n
    assert ship.electric_burn_demand_w(0) == kw * 1000.0 * n


def test_designed_mixed_stack_demands_only_electric_stages():
    sim = _sim()
    ship = _ion_ship(sim, "I-2", "sol", "sol-p1", bus="chemical")
    per_module = ship.engine.power_kw * 1000.0
    ion_modules = ship.stage_alive_modules(0)
    assert ion_modules > 0
    assert ship.electric_burn_demand_w(0) == per_module * ion_modules
    assert ship.electric_burn_demand_w(1) == 0.0  # the chemical bus pays no kW
    assert ship.electric_burn_demand_w(None) == per_module * ion_modules
    # a shed ion stage no longer demands (only the attached stack fires)
    ship.stages_attached = 1
    assert ship.electric_burn_demand_w(None) == per_module * ion_modules


# --- the honest refusals -------------------------------------------------------


def test_ion_departure_throttles_at_dim_flux_the_twr_gate_answers():
    sim = _sim()
    # eps-eri worlds sit far out: the array cannot cover one ion wall
    ship = _ion_ship(sim, "I-3", "eps-eri", "eps-eri-p1")
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    assert planets
    fuel_before = ship.fuel_kg
    # PHASE 3-T: the partial supply THROTTLES (the Э8 refusal is gone) --
    # the gate passes and the honest LANDING RESERVE at the dim target
    # (priced at the throttled electric thrust) answers: a uniform ion
    # craft cannot deorbit anywhere, bright or dim. Fuel untouched: the
    # reserve refuses BEFORE any fuel is booked.
    assert sim.travel_to_planet("I-3", planets[0].id) is False
    assert ship.last_result == "landing_impossible"
    assert ship.fuel_kg == fuel_before  # nothing was priced or spent
    # the throttle factor agrees with the honest model: supply < demand
    demand = ship.electric_burn_demand_w(None)
    supply = chain_power_w(ship, sim._chain_flux(ship))
    assert supply < demand
    assert ship.burn_throttle_factor(None, supply) == supply / demand


def test_power_gate_passes_where_the_array_is_strong():
    sim = _sim()
    ship = _ion_ship(sim, "I-4", "sol", "sol-p1")
    planets = [p for p in sim.planets_by_star["sol"] if p.id != "sol-p1"]
    assert sim.travel_to_planet("I-4", planets[0].id) is False
    # the POWER gate passed (the perihelion array covers the wall); the
    # next honest gate answered: a bare ion craft cannot land at the target
    assert ship.last_result == "landing_impossible"


def test_ion_cruise_with_chemical_bus_flies_and_books_service():
    # Night 23 (N23-2): the old p1->p2 flight was a stranding artifact --
    # the chemical bus cannot deorbit a probe-mass stack at p2's
    # g = 7.15 m/s2 and the old cruise-ue (ion) reserve waved the hop
    # through. The honest gate lands only on p3 (g = 1.91) and the LONG
    # route (dv ~11 km/s) needs the honest 1.8 Mt tank.
    sim = _sim()
    _ion_ship(sim, "I-5", "alpha-cen", "alpha-cen-p1", bus="chemical", fuel_frac=4.0)
    assert sim.travel_to_planet("I-5", "alpha-cen-p3") is True
    # the burn's families booked into the Э6 service ledger (both fired)
    assert sim.engine_service_record.get("electric-ion") == 1
    assert sim.engine_service_record.get("chemical") == 1


def test_degraded_panels_throttle_an_outer_system_ion_burn():
    sim = _sim()
    ship = _ion_ship(sim, "I-6", "sol", "sol-p2")  # 1.26 AU: a weaker array
    ship.panel_health = 0.1
    planets = [p for p in sim.planets_by_star["sol"] if p.id != "sol-p2"]
    # PHASE 3-T: the throttled gate passes; the honest reserve answers --
    # a bare ion craft cannot land at ANY target (the TWR limit).
    assert sim.travel_to_planet("I-6", planets[0].id) is False
    assert ship.last_result == "landing_impossible"


def test_ion_landing_refuses_on_throttled_twr_at_dim_stations():
    sim = _sim()
    ship = _ion_ship(sim, "I-7", "eps-eri", "eps-eri-p1")
    # PHASE 3-T: the partial supply no longer refuses -- the descent ticket
    # prices at the throttled electric thrust and the TWR gate answers with
    # the PHYSICS refusal (the ion wall can never arrest a fall).
    assert sim.deploy("I-7") is False
    assert ship.last_result == "landing_impossible"


# --- the telemetry is additive -------------------------------------------------


def test_departure_event_carries_power_only_for_electric_burns():
    # Night 23 (N23-2): bus flipped to NTP -- the honest landing gate no
    # longer lets a chemical bus fly the close pair (p2 g = 7.15); the
    # ion cruise's electric demand still publishes burn_power_kw.
    sim = _sim()
    ship = _ion_ship(sim, "I-8", "alpha-cen", "alpha-cen-p1", bus="nuclear-thermal")
    # N42 (V-18) re-pin 2026-12-24: the departure publishes the kW the
    # BOOKING drew AT IGNITION; on this scene the honest book makes the
    # hop a decades-long throttled ion burn and the ion modules honestly
    # fail MID-BURN (their 1.5x passport is far shorter than the burn) --
    # post-burn aliveness would read 0 and hide the draw (the Э8 doctrine
    # publishes what was drawn, so the aliveness is captured HERE).
    alive_at_ignition = ship.stage_alive_modules(0)
    assert alive_at_ignition > 0
    # N53 (V-19, dated route tune): the alpha-cen-p3 route (dv 11 km/s) is
    # past the honest (0, 1) book for this stack -- the NTP bus carries
    # ~the whole flow and its 0.7-share tank cannot cover 0.72 x m0 for
    # ANY tank (the same single-tank corner the sail suite measured); the
    # p2 route (dv 2.1 km/s, landable at the NTP bus's loaded TWR) books
    # and the burn_power_kw substance is route-independent.
    sim.travel_to_planet("I-8", "alpha-cen-p2")
    events = [e for e in sim.drain_events() if e.get("event") == "SHIP_DEPARTED"]
    assert events and "burn_power_kw" in events[-1]
    assert events[-1]["burn_power_kw"] == round(
        ship.engine.power_kw * alive_at_ignition, 1
    )
    # the NTR (power_kw=0) path publishes NO power field
    sim.spawn_ship("C-2", "alpha-cen", "alpha-cen-p1", is_bot=False)
    sim.ships["C-2"].set_tanks(sim.ships["C-2"].fuel_cap_kg)
    sim.travel_to_planet("C-2", "alpha-cen-p2")
    chem_events = [
        e
        for e in sim.drain_events()
        if e.get("event") == "SHIP_DEPARTED" and e.get("ship_id") == "C-2"
    ]
    assert chem_events and "burn_power_kw" not in chem_events[-1]


# --- PHASE 3-T: the throttle model (TZ-SIM-DEEPENING §12) ----------------------


def test_throttle_branches_are_pinned():
    """theta = min(1, supply/demand): the three branches, unit-pinned."""
    sim = _sim()
    ship = _ion_ship(sim, "T-1", "eps-eri", "eps-eri-p1")
    demand = ship.electric_burn_demand_w(None)
    assert demand > 0.0
    # the Э8 pass branch is EXACTLY 1.0 (the burns that flew before book
    # the same numbers -- the 1e-9 tolerance rides with the pass branch)
    assert ship.burn_throttle_factor(None, demand) == 1.0
    assert ship.burn_throttle_factor(None, demand - 1e-10) == 1.0
    # partial supply -> the honest fraction
    half = demand / 2.0
    assert ship.burn_throttle_factor(None, half) == 0.5
    # zero supply -> the kept Э8 refusal branch
    assert ship.burn_throttle_factor(None, 0.0) == 0.0
    # (Cleanup 2026-12-17: a duplicate of the refusal assert used to follow
    # here under a "non-electric demand" comment -- the REAL non-electric
    # pin is the T-2 NTR pair at the end of this test: demand 0 -> theta 1.0
    # regardless of the zero supply.)
    sim.spawn_ship("T-2", "sol", "sol-p1", is_bot=False)  # the NTR default
    craft = sim.ships["T-2"]
    assert craft.electric_burn_demand_w(None) == 0.0
    assert craft.burn_throttle_factor(None, 0.0) == 1.0


def test_throttled_departure_spends_the_exact_ue_ticket():
    """The fuel invariant: Tsiolkovsky does not care about thrust."""
    sim = _sim()
    # Night 23 (N23-2): bus flipped to NTP -- the chemical bus cannot
    # deorbit at eps-eri-p2's g = 9.03 (the old cruise-ue reserve hid
    # it). The ion cruise stage still throttles at the DIM station; the
    # mixture ticket is re-derived in-test either way.
    _ion_ship(sim, "T-3", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
    ship = sim.ships["T-3"]
    ship.set_tanks(ship.fuel_cap_kg)
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    assert sim.travel_to_planet("T-3", planets[0].id) is True
    events = [
        e for e in sim.drain_events()
        if e.get("event") == "SHIP_DEPARTED" and e.get("ship_id") == "T-3"
    ]
    assert events
    ev = events[-1]
    # the telemetry shows the THROTTLED draw and the additive field
    theta = ship.burn_throttle_factor(
        None, chain_power_w(ship, sim._chain_flux(ship))
    )
    assert 0.0 < theta < 1.0
    assert ev["throttle"] == round(theta, 3)
    demand_kw = ship.electric_burn_demand_w(None) / 1000.0
    assert ev["burn_power_kw"] == round(demand_kw * theta, 1)
    # the FUEL is the exact HONEST ATOMIC ticket priced by the FLOW MIXTURE
    # of the firing set (CORE-1 variant A re-pin 2026-12-16; N42/V-18 re-pin
    # 2026-12-24: the virtual-staging credit is gone -- the mixture
    # equation, the form the parallel flow-share debit delivers exactly;
    # closed-loop pinned by the unification matrix (b)).
    # Thrust-independent (theta enters only through the mixture's flow
    # weights).
    # N53 (V-19): the FLY form from the REAL stack at departure (the whole
    # tank rides the burn).
    from vnp_sim.universe.orbits import hohmann, star_mu
    from vnp_sim.universe.propulsion import ignition_burn_kg

    dep = sim.planet("eps-eri-p1")
    mu = star_mu(sim.stars[dep.star_id])
    dv_ms, _ = hohmann(dep.a_au, planets[0].a_au, mu)
    # the stack AT DEPARTURE: the full tank the gate booked from (the
    # post-flight pool is smaller by the paid ticket)
    ticket = ignition_burn_kg(
        ship.dry_kg + ship.hold_kg + ship.fuel_cap_kg, dv_ms,
        ship.burn_ue_eff_ms(None, theta),
    )
    assert ev["fuel_spent_kg"] == round(ticket, 1)


def test_throttled_correction_banks_one_over_theta_hours():
    """The duration honesty: t = dv*m0/F_eff = t_nominal/theta (3-T п.4)."""
    sim = _sim()
    import vnp_sim.universe.navigation as navigation
    from vnp_sim.universe.navigation import correction_dv_ms
    from vnp_sim.universe.propulsion import ignition_burn_kg

    navigation.NAV_UNCERTAINTY = True
    try:
        _ion_ship(sim, "T-4", "eps-eri", "eps-eri-p1", bus="chemical")
        ship = sim.ships["T-4"]
        assert ship.state == "ORBITING"
        ship.nav_eps = 0.002
        ship.nav_dv_ms = 5000.0
        theta = ship.burn_throttle_factor(
            0, chain_power_w(ship, sim._chain_flux(ship))
        )
        assert 0.0 < theta < 1.0
        hours_before = [list(st.module_s) for st in ship.stage_structs]
        fuel_before = ship.fuel_kg
        sim._nav_correction_burn(ship)
        # N42 (V-18, canon 12.3) re-pin 2026-12-24: the DESIGNED correction is
        # ONE ATOMIC CLUSTER BURN through the booking book -- the honest
        # parallel price on the firing set's mixture (fuel_for_dv), the
        # debit by FLOW shares, and the SET's real duration banked into
        # every alive firing module (the old walk priced a shed it never
        # flew and banked only stage 0's hours).
        fire = tuple(ship.burn_set_stages(None))
        ue_c = ship.set_ue_eff_ms(fire, theta)
        corr_dv = correction_dv_ms(5000.0, 0.002)
        # N53 (V-19): the FLY form from the REAL stack -- the whole riding
        # tank pays its own mass, and the hours bank dv*m0/F_eff on the
        # SAME stack.
        corr_fuel = ignition_burn_kg(
            ship.dry_kg + ship.hold_kg + fuel_before, corr_dv, ue_c
        )
        assert fuel_before - ship.fuel_kg == pytest.approx(corr_fuel)
        thrust_c = ship.set_thrust_eff_n(fire, theta)
        booked = (
            ship.stage_structs[0].module_s[0] - hours_before[0][0]
        )
        t_expected = corr_dv * (
            ship.dry_kg + ship.hold_kg + fuel_before
        ) / thrust_c
        assert booked == pytest.approx(t_expected, rel=1e-9)
        # the CHEMICAL bus fired too -- its modules bank the SAME seconds
        # (the whole-set hours, the B-2 doctrine every cruise burn uses)
        bus_booked = ship.stage_structs[1].module_s[0] - hours_before[1][0]
        assert bus_booked == pytest.approx(t_expected, rel=1e-9)
        # the correction event carries the drawn kW and the throttle
        evs = [
            e for e in sim.drain_events()
            if e.get("event") == "SHIP_CORRECTION_BURN"
        ]
        assert evs and evs[-1]["throttle"] == round(theta, 3)
        assert evs[-1]["burn_power_kw"] == round(
            ship.electric_burn_demand_w(0) / 1000.0 * theta, 1
        )
    finally:
        navigation.NAV_UNCERTAINTY = False


def test_gravity_losses_grow_as_theta_falls():
    """The monotonicity the slice rides on: lower thrust -> higher losses."""
    from vnp_sim.universe.propulsion import gravity_loss_dv_ms

    v_orb, mass, thrust, g = 900.0, 50_000.0, 120_000.0, 1.5
    full = gravity_loss_dv_ms(v_orb, mass, thrust, g)
    half = gravity_loss_dv_ms(v_orb, mass, thrust * 0.5, g)
    tenth = gravity_loss_dv_ms(v_orb, mass, thrust * 0.1, g)
    assert 0.0 < full < half < tenth
    # and below the hover ceiling the program honestly refuses
    assert gravity_loss_dv_ms(v_orb, mass, thrust * 0.0001, g) == math.inf


def test_fill_line_respects_the_throttled_thrust():
    """The fuel line tops up only to what the throttled cluster can lift."""
    from vnp_sim.universe.propulsion import safe_fill_cap_kg

    dry_hold, thrust, g = 30_000.0, 400_000.0, 1.5
    full = safe_fill_cap_kg(dry_hold, thrust, g)
    half = safe_fill_cap_kg(dry_hold, thrust * 0.5, g)
    assert 0.0 < half < full  # T = 1.15 on F_eff, not on the rated wall


def test_zero_supply_still_refuses_the_burn():
    """The kept Э8 branch: no farm light, no booked reactor -> no burn."""
    sim = _sim()
    ship = _ion_ship(sim, "T-5", "eps-eri", "eps-eri-p1")
    ship.panel_health = 0.0  # the array is dead: the supply is exactly 0
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    fuel_before = ship.fuel_kg
    assert sim.travel_to_planet("T-5", planets[0].id) is False
    assert ship.last_result == "insufficient_power"
    assert ship.fuel_kg == fuel_before
