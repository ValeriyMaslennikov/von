"""CORE-1 variant A "booked-set" (TZ-SIM-DEEPENING §16, TZ-CORE-1 §3):
the mixed multi-stage stack's burn booking becomes a SET.

The removed class-C (V-2, TZ-PHYSICS-FIDELITY §6): theta = clamp(supply /
demand) was computed over the WHOLE burn's electric demand, but scaled only
the BOOKED family's thrust -- a power-starved ion stage booked full rated
thrust next to a full-throttle chemical stage, and the hop ticket drew the
propellant at ONE family's ue while TWO families burned. The sign of the
error depended on the stack composition (an uncontrolled bias -- the worst
kind for a research simulator).

The variant-A model, pinned here:
- the burn set S(stage): None = every attached stage (uniform craft: the
  legacy cluster), j = the ticket's stage;
- the per-set demand: surface tickets read the BUS stage's own demand (the
  landing fires the bus engines only -- the Q1 semantics; a power-starved
  ion cruise stage does not gate a chemical landing);
- the proportional theta: every electric stage of the set gets the SAME
  fraction of its rated power (theta_j = theta), non-electric families
  never scale;
- the booked thrust F_eff = sum(F_j * theta_j) -- the honest set sum;
- the flow mixture ue_eff = F_eff / sum(F_j*theta_j/ue_j) -- the
  thrust-weighted harmonic mean over the ACTUAL flows; the hop ticket and
  the menu price by the mixture (an all-electric set is theta-invariant;
  a sail stage's zero flow lifts the mixture above the pure-chem ue);
- the hours bank the REAL whole-set duration t = dv*m0/F_eff into every
  alive module (they fire together one real time); the reactor banks the
  same seconds exactly once (the 3-R one-bookkeeping rule);
- the theta=0 refusal branch is kept (the owner's revert point).

Bit-identity anchors: uniform stacks resolve to the legacy cluster numbers
on every method (the demand is index-independent; x*1.0 is IEEE-exact) --
the witness `d8e097c9...` stays byte-identical.
"""

from __future__ import annotations

import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS
from vnp_sim.engineering.production import add_ore, chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.orbits import hohmann, star_mu
from vnp_sim.universe.propulsion import (
    fuel_for_dv,
    ignition_burn_kg,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
)
from vnp_sim.universe.sim import SimState, low_orbit_speed_ms, surface_gravity_ms2

SEED = 20261212

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _ion_genome(
    stages: int = 1, bus: str | None = None, reactor_blocks: int = 0
) -> Genome:
    kwargs = dict(
        engine_name="electric-ion",
        stages=stages,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )
    if bus is not None:
        kwargs["stage_engines"] = ("electric-ion", bus)
        # B-2/N32 (dated reason): the shares moved 0.5/0.5 -> 0.3/0.7. With
        # LIVE per-stage tanks the LANDING reserve physically rides the BUS
        # tank (Q1: the landing fires the bus only; no cross-feed exists to
        # feed it from the ion stage's tank) -- at 0.5/0.5 the bus cap
        # (450 t) sits 1.9 t under its honest eps-eri reserve + departure
        # share and the hop refuses not_enough_fuel (the new honest physics,
        # the exact scenario the pool abstraction used to wave through).
        # The MIXTURE pins (theta, ue_eff, F_eff, the hours) are share-
        # independent -- every pinned number below is unchanged.
        kwargs["stage_fuel_frac"] = (0.3, 0.7)
    return Genome(**kwargs)


def _ion_ship(
    sim: SimState, ship_id: str, star: str, planet: str, bus: str | None = None
):
    sim.spawn_ship(
        ship_id, star, planet, is_bot=False, genome=_ion_genome(2 if bus else 1, bus)
    )
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


# --- the burn set ---------------------------------------------------------------


def test_uniform_stack_burn_set_is_the_legacy_cluster():
    sim = _sim()
    ship = _ion_ship(sim, "U-1", "sol", "sol-p1")
    assert ship.stage_families == ()
    assert ship.burn_set_stages(None) == ()
    assert ship.burn_set_stages(0) == ()


def test_designed_stack_burn_set_follows_attachment():
    sim = _sim()
    ship = _ion_ship(sim, "M-1", "sol", "sol-p1", bus="chemical")
    assert ship.stage_families == ("electric-ion", "chemical")
    assert ship.burn_set_stages(None) == (0, 1)
    assert ship.burn_set_stages(0) == (0,)
    assert ship.burn_set_stages(1) == (1,)
    # the whole-cluster set always follows the ATTACHED count (the Э4 shed
    # path rebuilds stage_families in lockstep -- jettison drops the bottom
    # stage and the tuple shrinks with it)
    assert ship.burn_set_stages(None) == tuple(range(ship.attached_stages))


# --- uniform bit-identity (the witness anchor) -----------------------------------


def test_uniform_stacks_resolve_to_the_legacy_cluster_booking():
    sim = _sim()
    ship = _ion_ship(sim, "U-2", "sol", "sol-p1")
    # the demand is index-independent on a uniform craft
    assert ship.electric_burn_demand_w(None) == ship.electric_burn_demand_w(
        ship.bus_stage_index
    )
    demand = ship.electric_burn_demand_w(None)
    assert demand > 0.0
    half = demand / 2.0
    # F_eff: the legacy cluster booking (thrust * theta when electric)
    assert ship.burn_eff_thrust_n(None, half) == ship.thrust_n * half
    assert ship.burn_eff_thrust_n(None, 1.0) == ship.thrust_n  # x*1.0 exact
    # the mixture degenerates to ue_ms for one family (any theta)
    assert ship.burn_ue_eff_ms(None, half) == ship.ue_ms
    assert ship.burn_ue_eff_ms(None, 1.0) == ship.ue_ms


def test_uniform_non_electric_booking_is_exact_thrust():
    sim = _sim()
    sim.spawn_ship("U-3", "sol", "sol-p1", is_bot=False)  # the NTR default
    craft = sim.ships["U-3"]
    assert craft.engine.power_kw == 0.0
    # a non-electric family never scales -- even at theta < 1
    assert craft.burn_eff_thrust_n(None, 0.3) == craft.thrust_n
    assert craft.burn_ue_eff_ms(None, 0.3) == craft.ue_ms


# --- the per-set theta allocation -------------------------------------------------


def test_theta_scales_only_electric_families():
    sim = _sim()
    ship = _ion_ship(sim, "M-2", "sol", "sol-p1", bus="chemical")
    f0 = ship.stage_thrust_n(0)
    f1 = ship.stage_thrust_n(1)
    assert ship.stage_thrust_eff_n(0, 0.5) == f0 * 0.5  # electric scales
    assert ship.stage_thrust_eff_n(1, 0.5) == f1  # chemical never scales


def test_whole_cluster_booked_thrust_is_the_set_sum():
    sim = _sim()
    ship = _ion_ship(sim, "M-3", "eps-eri", "eps-eri-p1", bus="chemical")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    assert 0.0 < theta < 1.0  # the dim station throttles
    f_eff = ship.burn_eff_thrust_n(None, theta)
    assert f_eff == ship.stage_thrust_n(0) * theta + ship.stage_thrust_n(1)
    # monotone in theta: a deeper deficit books less thrust, an unthrottled
    # burn books the full set thrust
    assert ship.burn_eff_thrust_n(None, theta / 2.0) < f_eff
    assert f_eff < ship.burn_eff_thrust_n(None, 1.0)


# --- the flow mixture ------------------------------------------------------------


def test_flow_mixture_ue_is_the_thrust_weighted_harmonic():
    sim = _sim()
    ship = _ion_ship(sim, "M-4", "sol", "sol-p1", bus="chemical")
    theta = 0.5
    f0 = ship.stage_thrust_n(0) * theta
    f1 = ship.stage_thrust_n(1)
    ue0 = ship.stage_ue_ms(0)
    ue1 = ship.stage_ue_ms(1)
    expected = (f0 + f1) / (f0 / ue0 + f1 / ue1)
    assert ship.burn_ue_eff_ms(None, theta) == pytest.approx(expected, rel=1e-12)
    # the mixture sits BETWEEN the two families' ue (the flow weights)
    assert ue1 < expected < ue0


def test_all_electric_set_mixture_is_theta_invariant():
    sim = _sim()
    ship = _ion_ship(sim, "M-5", "sol", "sol-p1", bus="electric-ion")
    assert ship.burn_ue_eff_ms(None, 0.3) == ship.burn_ue_eff_ms(None, 1.0)


# --- the surface tickets read the BUS stage's demand ------------------------------


def test_surface_demand_is_the_bus_stage_only():
    sim = _sim()
    # ion cruise + chem bus: the landing demand is ZERO (the bus draws no
    # PPU power) while the whole-stack demand is the cruise stage's
    ship = _ion_ship(sim, "M-6", "eps-eri", "eps-eri-p1", bus="chemical")
    assert ship.electric_burn_demand_w(ship.bus_stage_index) == 0.0
    assert ship.electric_burn_demand_w(None) > 0.0
    # ion cruise + ion bus: the landing demand is the BUS stage's modules
    # only -- the cruise stage's modules do not fire the descent
    ship2 = _ion_ship(sim, "M-7", "eps-eri", "eps-eri-p1", bus="electric-ion")
    d_all = ship2.electric_burn_demand_w(None)
    d_bus = ship2.electric_burn_demand_w(ship2.bus_stage_index)
    assert 0.0 < d_bus < d_all
    # the landing gate at exactly the bus demand passes bit-identically
    assert ship2.burn_throttle_factor(ship2.bus_stage_index, d_bus) == 1.0


def test_chem_bus_landing_draws_no_ppu_power_telemetry():
    """The LANDING_BURN event of a mixed stack's chem landing publishes no
    electric draw: the old model published the IDLE cruise stage's demand
    (the ion 'paid' kW for a burn its engines did not fire).

    N53 (V-19, dated scene tune): the landing is priced from the REAL
    ignition stack (the whole tank rides the descent) -- the FULL 900 t
    tank makes the chem bus honest-refuse (landing_impossible at that
    TWR), so the scene places the SELF-CONSISTENT landing program (the
    fly-ticket fixed point + the honest margin): the minimal loaded
    corner the reserve logic itself uses."""
    sim = _sim()
    ship = _ion_ship(sim, "M-8", "eps-eri", "eps-eri-p1", bus="chemical")
    # the honest landing program: T = fly_landing_ticket(dry + hold + T)
    # (the fixed point converges: the ticket grows sub-linearly in T)
    planet = sim._ship_planet(ship)
    ue_l, thrust_l, st_l = ship.surface_burn_params()
    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    t_land = 200_000.0
    for _ in range(80):
        tk = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + t_land, v_orb, thrust_l, g,
            ue_l, st_l, phase="landing",
        )
        assert tk is not None, "scene guard: the landing program exists"
        if abs(tk[1] - t_land) < 1e-6:
            break
        t_land = tk[1]
    ship.set_tanks(t_land + 10.0)  # the honest margin over the corner
    assert sim.deploy(ship.id) is True
    events = [
        e for e in sim.drain_events()
        if e.get("event") == "LANDING_BURN" and e.get("ship_id") == ship.id
    ]
    assert events and "burn_power_kw" not in events[-1]
    assert "throttle" not in events[-1]


def test_ion_bus_landing_reaches_the_physics_gate_not_the_power_book():
    """The all-electric stack's landing at the dim world: the gate reads the
    BUS stage's own demand (the honest theta is larger than the old
    whole-stack one) -- and the craft reaches the TWR gate, refused by
    PHYSICS (landing_impossible), never by the power book. The 3-T
    flipped-pin precedent, now honest for the designed stack too."""
    sim = _sim()
    ship = _ion_ship(sim, "M-9", "eps-eri", "eps-eri-p1", bus="electric-ion")
    theta_bus = sim._burn_throttle(ship, ship.bus_stage_index)
    theta_stack = ship.burn_throttle_factor(
        None, chain_power_w(ship, sim._chain_flux(ship))
    )
    assert 0.0 < theta_bus < 1.0
    assert theta_bus > theta_stack  # the honest demand is the firing stage's
    assert sim.deploy(ship.id) is False
    assert ship.last_result == "landing_impossible"  # thrust, not power


def test_landing_reserve_reads_the_bus_demand_at_the_target():
    """The departure's landing reserve prices the LANDING burn -- its theta
    is the bus stage's own at the target's clear-sky flux (a chem bus never
    scales: the reserve reads full thrust whatever the cruise deficit)."""
    sim = _sim()
    ship = _ion_ship(sim, "M-10", "eps-eri", "eps-eri-p1", bus="chemical")
    # a chem bus at ANY flux: demand 0 -> theta exactly 1.0
    assert sim._burn_throttle_at(ship, ship.bus_stage_index, 0.0) == 1.0
    assert sim._burn_throttle_at(ship, ship.bus_stage_index, 1000.0) == 1.0


# --- the hop: the set booking, the hours, the mixture ticket ----------------------


def test_hop_books_the_set_thrust_and_the_honest_hours():
    # Night 23 (N23-2): the landing reserve is the BUS stage's ticket now.
    # A CHEMICAL bus cannot deorbit a probe-mass stack on eps-eri-p2
    # (g = 9.03 m/s2) -- the old cruise-ue reserve waved these hops through
    # and pinned a stranding scenario as success. The honest bus for a 9-g
    # world is NTP; the mixed-flow substance of this test is unchanged (the
    # ion cruise still throttles, the flow mixture still prices the hop).
    sim = _sim()
    ship = _ion_ship(sim, "M-11", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    assert 0.0 < theta < 1.0
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, planets[0].a_au,
        star_mu(sim.stars["eps-eri"]),
    )
    ue_eff = ship.burn_ue_eff_ms(None, theta)
    f_eff = ship.burn_eff_thrust_n(None, theta)
    # N42 (V-18, canon 12.1) re-pin 2026-12-24: the ticket is the HONEST
    # ATOMIC price -- the single-stage equation on the flow mixture
    # (fuel_for_dv), no virtual-staging credit; the debit by flow shares
    # delivers exactly this dv (the closed-loop pin (b) of the unification
    # matrix). The old staged_fuel_for_dv(mix, stages) form priced a shed
    # the executor never flew.
    # N53 (V-19, canon 23.1) re-pin: the FLY book -- the price from the
    # REAL ignition stack (the whole tank rides the burn): p =
    # ignition_burn_kg(dry + hold + T, dv, ue_mix) and the hours t =
    # dv * (dry + hold + T) / F_eff on the SAME stack.  The stack is
    # captured BEFORE the departure debit (the post-flight tank is
    # smaller by the ticket the burn paid).
    ignition = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    assert ignition_burn_kg(ignition, dv_ms, ue_eff) <= ship.fuel_kg, (
        "scene guard: the full tank covers the fly ticket"
    )
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    # every alive module banked the SAME real seconds: t = dv*m0/F_eff
    # (slice 3: the books live in the stage objects).
    t_expected = dv_ms * ignition / f_eff
    for st in ship.stage_structs:
        for s in st.module_s:
            assert s == pytest.approx(t_expected, rel=1e-9)


def test_hop_ticket_is_the_flow_mixture_price():
    sim = _sim()
    ship = _ion_ship(sim, "M-12", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, planets[0].a_au,
        star_mu(sim.stars["eps-eri"]),
    )
    # N42 (V-18) re-pin 2026-12-24: the honest ATOMIC price on the flow
    # mixture (fuel_for_dv, no virtual-staging credit) -- the deficit rule
    # keeps the full set bookable on this scene.
    # N53 (V-19, canon 23.1) re-pin: the FLY book from the REAL ignition
    # stack (the whole tank rides) -- the same basis the departure debit
    # books (price == debit == execution).
    fuel_req = ignition_burn_kg(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, dv_ms,
        ship.burn_ue_eff_ms(None, theta),
    )
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    events = [
        e for e in sim.drain_events()
        if e.get("event") == "SHIP_DEPARTED" and e.get("ship_id") == ship.id
    ]
    assert events
    assert events[-1]["fuel_spent_kg"] == round(fuel_req, 1)


def test_menu_prices_the_same_mixture():
    # Night 23 (N23-2/N23-12): the landing ticket the menu carries is the
    # BUS stage's basis now (surface_burn_params + the throttle at the
    # target's flux); a CHEMICAL bus cannot deorbit a probe-mass stack on
    # eps-eri-p2 (g = 9.03) and the old cruise-ue reserve hid that. The
    # honest bus for the 9-g world is NTP; the mixture substance (the hop
    # part) is unchanged.
    sim = _sim()
    ship = _ion_ship(sim, "M-13", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
    theta_menu = sim._burn_throttle(ship, None)
    ue_eff = ship.burn_ue_eff_ms(None, theta_menu)
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    tgt = planets[0]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, tgt.a_au, star_mu(sim.stars["eps-eri"])
    )
    # N42 (V-18) re-pin + N53 (V-19, canon 23.1): the hop part is the FLY
    # book from the REAL ignition stack (the whole tank rides); the
    # landing part stays the BUS stage's load-form ticket at the target's
    # throttle (the corner lemma: thresholds keep the load form).
    hop_fuel = ignition_burn_kg(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, dv_ms, ue_eff
    )
    menu = sim.reachable_targets(ship)
    entry = next(e for e in menu if e["planet_id"] == tgt.id)
    # the menu's fuel = (hop mixture price + the landing reserve) x the seal
    # surcharge -- the mixture ue is inside the hop part; the landing part
    # is the BUS stage's ticket at the target's throttle (night 23: the
    # same basis travel_to_planet gates -- the mirror rule)
    from vnp_sim.engineering.fleet_design import local_flux_w_m2

    ue_bus, thrust_bus, st_bus = ship.surface_burn_params()
    t_star = sim.stars.get(tgt.star_id)
    theta_tgt = sim._burn_throttle_at(
        ship, ship.bus_stage_index,
        local_flux_w_m2(t_star.luminosity_solar if t_star else 1.0, tgt.a_au),
    )
    if theta_tgt < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
        thrust_bus *= theta_tgt
    land_ticket = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg,
        low_orbit_speed_ms(tgt),
        thrust_bus,
        surface_gravity_ms2(tgt),
        ue_bus,
        st_bus,
        phase="landing",
    )
    assert land_ticket is not None
    expected = (hop_fuel + land_ticket[1]) * (1.0 + ship.tank_leak_frac)
    assert entry["fuel_kg"] == round(expected, 1)


def test_reactor_banks_the_set_seconds_once():
    sim = _sim()
    sim.spawn_ship(
        "M-14", "eps-eri", "eps-eri-p1", is_bot=False,
        genome=_ion_genome(2, bus="nuclear-thermal", reactor_blocks=1),
    )
    ship = sim.ships["M-14"]
    ship.set_tanks(ship.fuel_cap_kg)
    assert ship.reactor_s == [0.0]
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    dv_ms, _ = hohmann(
        sim.planet("eps-eri-p1").a_au, planets[0].a_au,
        star_mu(sim.stars["eps-eri"]),
    )
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    fuel_req = fuel_for_dv(
        ship.dry_kg + ship.hold_kg, dv_ms,
        ship.burn_ue_eff_ms(None, theta),
    )
    sim.drain_events()
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    t_expected = dv_ms * (ship.dry_kg + ship.hold_kg + fuel_req) / (
        ship.burn_eff_thrust_n(None, theta)
    )
    # The burn banks the SAME real seconds the engines bank, exactly once
    # (3-R) -- and N46-II (canon 18.3/18.4, the dated re-pin) adds the
    # CRUISE: a blocked STORABLE stack ages through its transit too (the
    # blocks run the bus either way -- the night-45 node's own finding),
    # capped at the block's exact death. The eps-eri p1 -> p2 window
    # (decades) outruns a fresh block's 15-year hard-fail, so the ledger
    # reads EXACTLY thr and the crossing announces once.
    from vnp_sim.universe.propulsion import (
        REACTOR_FAIL_FRACTION,
        REACTOR_RATED_S,
    )

    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    assert ship.reactor_s[0] == pytest.approx(
        min(thr, t_expected + _hop_window_s(sim, ship, planets[0].id)),
        rel=1e-9,
    ), "the burn seconds plus the cruise, capped at the exact death"
    assert ship.reactor_s[0] == thr, (
        "the window outruns the block: the death cap binds (the cascade)"
    )
    failed = [
        e for e in sim.drain_events()
        if e.get("event") == "REACTOR_BLOCK_FAILED"
    ]
    assert len(failed) == 1 and failed[0]["block_idx"] == 0, (
        "the in-cruise death announces exactly once through the existing "
        "point (the atomic departure stream, canon 18.4)"
    )


def _hop_window_s(sim, ship, planet_id: str) -> float:
    """The booked hop's own window (the menu's candidate walk, one source)."""
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == planet_id
    )
    return float(parts["total_s"])


# --- the kept refusal branch + the V-8 contention probe ---------------------------


def test_zero_supply_refusal_branch_kept():
    sim = _sim()
    ship = _ion_ship(sim, "M-15", "eps-eri", "eps-eri-p1", bus="chemical")
    assert ship.burn_throttle_factor(None, 0.0) == 0.0
    assert ship.burn_eff_thrust_n(None, 0.0) == ship.stage_thrust_n(1)


def test_burn_and_chain_read_the_same_supply_in_one_period():
    """V-8b, the busy-power booking (TZ-SIM-DEEPENING §18; the session-12
    probe pin REWRITTEN HONESTLY -- the slice landed, the probe's old claim
    'no busy-power reservation exists' is no longer the model).

    The honest one-sided resolution (in favor of THRUST): the burn's theta
    gate STILL reads the full supply at ignition -- a chain stamp does not
    throttle a departure (propulsion is mission-critical; the theta=0
    refusal stays the owner's revert point). What PAYS is the CHAIN: its
    budget of a window that contains the burn loses the burn's booked
    energy theta*demand*t -- 'the chain is paced by the supply minus the
    period's burn draw' (registry TZ-PHYSICS-FIDELITY §6 V-8b, closed).
    """
    sim = _sim()
    ship = _ion_ship(sim, "M-16", "eps-eri", "eps-eri-p1", bus="chemical")
    flux = sim._chain_flux(ship)
    supply = chain_power_w(ship, flux)
    assert supply > 0.0
    from vnp_sim.engineering.production import REFINE_J_PER_KG, chain_budget_kg

    # the CLEAN window's budget paces at the FULL supply (the legacy
    # expression, byte-identical)
    clean_budget = chain_budget_kg(ship, sim.tick, REFINE_J_PER_KG, flux)
    elapsed = DECIDE_EVERY_TICKS  # a fresh ship: one decision period
    assert clean_budget == pytest.approx(
        supply / REFINE_J_PER_KG * elapsed * TICK_SECONDS, rel=1e-12
    )
    # the burn's theta reads the SAME full supply and STAYS the same after
    # a chain stamp (the thrust priority -- unchanged by the slice)
    theta = ship.burn_throttle_factor(None, supply)
    demand = ship.electric_burn_demand_w(None)
    assert demand > 0.0
    assert theta == pytest.approx(min(1.0, supply / demand))
    ship.chain_tick = sim.tick
    assert ship.burn_throttle_factor(None, supply) == theta
    # THE HONEST BOOK: a window carrying a booked draw loses exactly that
    # energy -- one P can no longer fund both the chain's pacing and the burn
    energy_clean = supply * elapsed * TICK_SECONDS
    draw_j = theta * demand * 1000.0
    ship.burn_draw_w_s = draw_j
    drawn_budget = chain_budget_kg(ship, sim.tick + elapsed, REFINE_J_PER_KG, flux)
    assert drawn_budget == pytest.approx(
        (energy_clean - draw_j) / REFINE_J_PER_KG, rel=1e-9
    )
    assert drawn_budget < clean_budget  # the busy power is paid, not free
    # monotone in the draw; the overload clamps to 0 (plant_busy territory)
    ship.burn_draw_w_s = 2.0 * draw_j
    assert chain_budget_kg(
        ship, sim.tick + elapsed, REFINE_J_PER_KG, flux
    ) == pytest.approx((energy_clean - 2.0 * draw_j) / REFINE_J_PER_KG, rel=1e-9)
    ship.burn_draw_w_s = energy_clean + 1.0
    assert chain_budget_kg(ship, sim.tick + elapsed, REFINE_J_PER_KG, flux) == 0.0


def test_hop_books_theta_demand_t_into_the_window():
    """V-8b (§18 п.2): a mixed-stack hop departure books the SET demand at
    ignition x the gate theta x the honest duration t -- the same numbers
    the SHIP_DEPARTED event publishes (burn_power_kw = theta*demand)."""
    sim = _sim()
    ship = _ion_ship(sim, "B-1", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    theta = ship.burn_throttle_factor(None, supply)
    assert 0.0 < theta < 1.0
    demand = ship.electric_burn_demand_w(None)
    assert demand > 0.0
    assert ship.burn_draw_w_s == 0.0
    planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
    assert sim.travel_to_planet(ship.id, planets[0].id) is True
    # the hours the whole set banked ARE the honest duration t
    # (slice 3: stage 0's own book)
    t_dep = ship.stage_structs[0].module_s[0]
    assert t_dep > 0.0
    # the booked draw = theta * demand * t (the hand example)
    assert ship.burn_draw_w_s == pytest.approx(theta * demand * t_dep, rel=1e-9)


def test_landing_books_the_bus_stage_own_demand():
    """V-8b (§18 п.2, the Q1 semantics): a SURFACE ticket's draw is the BUS
    stage's own demand -- an ion cruise stage neither fires nor draws kW
    during a chemical landing (ion+chem books exactly 0.0, the witness
    anchor); an all-electric stack's landing books the honest bus share."""
    sim = _sim()
    ship = _ion_ship(sim, "B-2", "sol", "sol-p1", bus="chemical")
    assert ship.electric_burn_demand_w(ship.bus_stage_index) == 0.0
    hours_before = [list(st.module_s) for st in ship.stage_structs]
    assert sim.deploy(ship.id) is True  # the bus landed
    # the descent burned the CHEMICAL bus: zero electrical draw booked
    assert ship.burn_draw_w_s == 0.0
    # the Q1 DISTINCTION on the SAME craft: the descent DID burn (the bus
    # stage's modules banked real seconds) yet booked 0.0 -- the zero comes
    # from the bus demand semantics, not from a skipped burn. The hop (B-1)
    # books the SET demand (> 0) for the same stack: hop != surface.
    assert any(
        s2 - s1 > 0.0
        for st, before in zip(ship.stage_structs, hours_before, strict=True)
        for s1, s2 in zip(before, st.module_s, strict=True)
    )


def test_nav_correction_books_stage_zero_demand(monkeypatch):
    """V-8b (§18 п.2): the nav-correction burn books the CRUISE stage's own
    demand (stage 0) -- the mid-flight draw hits the same window ledger."""
    import vnp_sim.universe.navigation as navigation

    monkeypatch.setattr(navigation, "NAV_UNCERTAINTY", True)
    sim = _sim()
    ship = _ion_ship(sim, "B-4", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
    ship.nav_eps = 0.01
    ship.nav_dv_ms = 1_000_000.0
    demand0 = ship.electric_burn_demand_w(0)
    assert demand0 > 0.0
    theta_corr = sim._burn_throttle(ship, 0)
    assert theta_corr > 0.0
    # slice 3: the cruise stage's OWN book banks the correction's seconds
    hours_before = list(ship.stage_structs[0].module_s)
    sim._nav_correction_burn(ship)
    t_corr = ship.stage_structs[0].module_s[0] - hours_before[0]
    assert t_corr > 0.0
    assert ship.burn_draw_w_s == pytest.approx(
        theta_corr * demand0 * t_corr, rel=1e-9
    )


def test_chem_cycle_books_zero_draw_bit_identical(monkeypatch):
    """V-8b (§18 anchor): the witness-class craft (chem bus, electric
    demand 0) passes a full deploy->recall->refine cycle with the draw
    ledger at EXACTLY 0.0 -- the chain budget rides the legacy expression.

    N53 (V-19, dated scene tune): the ascent is the SEQ fly book from the
    REAL stack (the whole tank rides the climb) and the post-ascent state
    must carry a program -- the FULL 900 t tank makes the post-climb
    verdict strand (the leftover covers neither the return ticket nor a
    hop).  The scene places the HONEST per-phase program before recall:
    each phase tank carries its own SEQ share, the F4 return reserve
    (the landing ticket x 1.08) rides the BUS tank (the landing fires
    the bus, Q1) -- the same fixed-point idiom the reconciled
    test_orbit_strand pin_b uses (scripts/n53_stack_probe.py measured
    it BEFORE this pin: ion 30,959.8 + bus 286,589.9)."""
    from vnp_sim.engineering import production as prod
    from vnp_sim.engineering.production import REFINE_J_PER_KG, chain_budget_kg
    from vnp_sim.universe.propulsion import (
        surface_burn_ticket_seq_ignition as _seq_ign,
    )

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    ship = _ion_ship(sim, "B-5", "sol", "sol-p1", bus="chemical")
    assert sim.deploy(ship.id) is True
    # the honest per-phase ascent program (the kernel's own SEQ book):
    # pool share per phase + the F4 return reserve on the bus
    planet = sim._ship_planet(ship)
    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    ue_bus, thrust_bus, st_bus = ship.surface_burn_params()
    land_ret = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, v_orb, thrust_bus, g, ue_bus, st_bus,
        phase="landing",
    )
    assert land_ret is not None, "scene guard: the return ticket exists"
    post = land_ret[1] * (1.0 + ship.tank_leak_frac) * 1.08
    basis = ship.ascent_burn_basis()
    assert basis is not None, "scene guard: the designed SEQ ladder"
    firing = ship.burn_set_stages(None)
    phase_tanks = tuple(reversed(firing))
    fr = basis[3]
    n_ph = len(phase_tanks)
    shares = fr if (fr is not None and len(fr) == n_ph) else (
        1.0 / n_ph,
    ) * n_ph
    thrust_seq = basis[0]
    theta_r = sim._burn_throttle(ship, None)
    if theta_r < 1.0 and ship.stage_family_electric(basis[1]):
        thrust_seq *= theta_r

    def _seq_ticket(t: float):
        return _seq_ign(
            ship.dry_kg + ship.hold_kg + t, v_orb, thrust_seq, g,
            basis[2], basis[3], phase="ascent",
        )

    ion_t = shares[1] * _seq_ticket(300_000.0)[1] + 5_000.0
    bus_t = shares[0] * _seq_ticket(300_000.0)[1] + post
    for _ in range(60):
        tk = _seq_ticket(ion_t + bus_t)
        assert tk is not None, "scene guard: the ascent program exists"
        new_ion = shares[1] * tk[1] + 5_000.0
        new_bus = shares[0] * tk[1] + post
        if abs(new_ion - ion_t) < 1e-6 and abs(new_bus - bus_t) < 1e-6:
            break
        ion_t, bus_t = new_ion, new_bus
    # the explicit per-stage placement: the fill policy (bus first) would
    # leave the ion phase's tank empty -- each phase burns its OWN tank
    ship.set_tanks(ion_t + bus_t, per_stage=(ion_t, bus_t))
    assert sim.recall(ship.id) is True
    add_ore(ship, 1000.0)
    assert sim.refine_ore(ship.id) is True
    assert ship.burn_draw_w_s == 0.0  # exact
    # the NEXT window (one decision period later) paces at the full supply
    # (the legacy expression; the same tick as the stamp paces 0 elapsed)
    flux = sim._chain_flux(ship)
    assert chain_budget_kg(
        ship, sim.tick + DECIDE_EVERY_TICKS, REFINE_J_PER_KG, flux
    ) == pytest.approx(
        chain_power_w(ship, flux) / REFINE_J_PER_KG
        * DECIDE_EVERY_TICKS
        * TICK_SECONDS,
        rel=1e-12,
    )


def test_chain_stamp_resets_the_draw(monkeypatch):
    """V-8b (§18 п.4): a successful chain stamp funds the window's burn
    draw -- the next window starts clean (bank -> stamp -> reset)."""
    from vnp_sim.engineering import production as prod

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    ship = _ion_ship(sim, "B-6", "sol", "sol-p1", bus="chemical")
    ship.burn_draw_w_s = 123456.0
    add_ore(ship, 1000.0)
    assert sim.refine_ore(ship.id) is True
    assert ship.burn_draw_w_s == 0.0
    assert ship.chain_tick == sim.tick


def test_overloaded_window_refuses_plant_busy_end_to_end(monkeypatch):
    """V-8b (§18 п.3 clamp, e2e through the public protocol): a window whose
    booked burn draw exceeds its bus energy leaves the line honestly WITHOUT
    budget -- refine refuses plant_busy (the bus funded the burn, not the
    line)."""
    from vnp_sim.engineering import production as prod

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    ship = _ion_ship(sim, "B-7", "sol", "sol-p1", bus="chemical")
    supply = chain_power_w(ship, sim._chain_flux(ship))
    ship.burn_draw_w_s = supply * DECIDE_EVERY_TICKS * TICK_SECONDS + 1.0
    add_ore(ship, 1000.0)
    assert sim.refine_ore(ship.id) is False
    assert ship.last_result == "plant_busy"


def test_burn_draw_kwh_telemetry_additive(monkeypatch):
    """V-8b (§18 telemetry): the chain block publishes the CURRENT window's
    booked draw in kWh (additive; the chain-off observation is untouched)."""
    from vnp_sim.engineering import production as prod

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    ship = _ion_ship(sim, "B-8", "sol", "sol-p1", bus="chemical")
    ship.burn_draw_w_s = 3.6e9  # exactly 1000 kWh
    obs = sim._bot_observation(ship)
    assert (obs.get("chain") or {}).get("burn_draw_kwh") == 1000.0
