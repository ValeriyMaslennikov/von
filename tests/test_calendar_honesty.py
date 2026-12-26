"""Physics calendar + landing-ticket pins (night 23, audit findings N23-1,
N23-2, N23-12, M5, M7a).

The triangle calendar / booked-hours / menu must be ONE physics:

- N23-1: the interstellar CALENDAR (arrival_tick) flies on the same thrust
  the hours book -- the firing SET's F_eff (the whole alive cluster on a
  uniform craft). The old calendar priced the boost leg on ONE module:
  a 2-pod ship dated its own arrival 2x late on the boost leg;
- N23-2: the hop's LANDING RESERVE is the ticket the deploy gate actually
  flies -- the BUS stage, non-staged (surface_burn_params, Q1). The old
  reserve priced the descent at the stage-0 CRUISE ue: an ion-cruise
  designed stack priced its landing at the ion's ue, a sail-cruise stack
  at ue=inf priced it at ZERO -- the exact stranding the reserve prevents;
- N23-12: the hop MENU's landing ticket mirrors the gate (bus basis, the
  throttle at the TARGET's flux) -- the menu the wallet cannot disagree
  with, restored for power-starved electric buses;
- M5: ONE calendar -- event duration_years run on the same 365-day year
  as the snapshot clock (tick / TICKS_PER_YEAR);
- M7a: the info card's boost/brake boundary flies on the craft's REAL
  (alive-module) cruise thrust, not a healthy single module's.
"""
from __future__ import annotations

import math

import pytest

from vnp_sim.core.si import TICKS_PER_YEAR
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import surface_burn_ticket
from vnp_sim.universe.sim import (
    AU_M,
    ENGINES,
    TICK_SECONDS,
    YEAR_S,
    SimState,
    hop_cruise_ms,
    hop_duration_s,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)

SEED = 20261212
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _uniform_ship(sim: SimState, ship_id: str, engines: int = 2):
    # N53 (V-19, dated scene tune): fuel_frac 1.6 -> 2.4.  The interstellar
    # ticket is the FLY book from the REAL stack (the whole tank rides the
    # boost): the old 720 t tank sat under the honest need (fly 861,778 +
    # the alpha-cen-p1 landing reserve 200,730 = 1,062,509 -- measured,
    # scripts/n53_stack_probe.py); the 1,080 t tank covers it and the
    # calendar substance (the cluster-vs-module basis) is unchanged.
    genome = Genome(
        engine_name="nuclear-thermal",
        stages=4,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.4,
        hold_frac=1.7,
        engines=engines,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "sol", "sol-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _mixed_ship(sim: SimState, ship_id: str, cruise: str, bus: str):
    """A designed two-stage craft: `cruise` stage 0 + `bus` landing stage."""
    genome = Genome(
        engine_name=cruise,
        stages=2,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=(cruise, bus),
        stage_fuel_frac=(0.5, 0.5),
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    assert ship.stage_families == (cruise, bus)
    return ship


def _inter_target(sim: SimState, ship):
    """The nearest OTHER-star planet from the ship's star."""
    here = ship.star_id
    for star_id, planets in sim.planets_by_star.items():
        if star_id != here and planets:
            return planets[0].id
    raise AssertionError("no interstellar target in the catalog")


# ---------------- N23-1: the calendar flies on the booked cluster -------------
def test_interstellar_calendar_uses_the_booked_cluster_thrust() -> None:
    sim = SimState.create(SEED)
    ship = _uniform_ship(sim, "C-1", engines=2)
    tgt = _inter_target(sim, ship)
    dep = sim.planet(ship.planet_id)
    tgt_p = sim.planet(tgt)

    # N53 (V-19): the REAL ignition stack, captured BEFORE the departure
    # debit (the post-flight tank is smaller by the ticket the boost paid).
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    assert sim.travel_to_planet(ship.id, tgt) is True
    departed = next(
        e for e in sim.drain_events() if e["event"] == "SHIP_DEPARTED"
    )
    duration_ticks = ship.arrival_tick - ship.depart_tick

    # Independent re-derivation of the honest legs.
    # N53 (V-19, canon 23.1 F2/F5, dated re-pin): the ticket is the FLY
    # book from the REAL ignition stack (the staged bisection), and the
    # calendar's boost leg reads the SAME stack -- accel = F_eff / m0
    # with m0 = dry + hold + T (the whole tank rides the boost; the old
    # dry + fuel_req form under-counted the riding tank).
    dist_m = math.dist(sim.planet_pos_au(dep), sim.planet_pos_au(tgt_p)) * AU_M
    v = hop_cruise_ms(dep.star_id, tgt_p.star_id, ship.engine_name)
    # the fly ticket from the REAL stack -- the scene guard the calendar
    # prices on (the full tank covers it by the fuel_frac tune)
    assert ship.book_cluster_burn(
        m0, 2.0 * v, sim._burn_throttle(ship, None)
    ) is not None
    f_cluster = ENGINES["nuclear-thermal"].thrust_n * 2  # 2 alive modules
    f_module = ENGINES["nuclear-thermal"].thrust_n
    ticks_cluster = max(1, int(hop_duration_s(dist_m, v, f_cluster / m0) / TICK_SECONDS))
    ticks_module = max(1, int(hop_duration_s(dist_m, v, f_module / m0) / TICK_SECONDS))

    assert duration_ticks == ticks_cluster  # N23-1: the cluster basis
    assert ticks_module > ticks_cluster  # the old single-module bug is gone
    assert departed["cruise_kms"] == pytest.approx(v / 1000.0, abs=0.1)


# ---------------- N23-2 + N23-12: the reserve is the bus-stage ticket ------
def test_hop_reserve_is_priced_by_the_landing_stage_not_the_cruise_ue() -> None:
    """A designed SAIL-cruise + CHEMICAL-bus craft: the old reserve priced
    this stack's landing at the sail's ue=inf -- ZERO fuel -- so the gate
    waved through any hop the bus could never deorbit from (the stranding
    the reserve exists to prevent). The honest gate brackets exactly at
    (hop fuel of the firing-set mixture) + (the BUS stage's landing
    ticket); the menu shows the same gram-for-gram (N23-12 mirror)."""
    sim = SimState.create(SEED)
    ship = _mixed_ship(sim, "M-32", "solar-sail", "chemical")
    tgt = "alpha-cen-p3"
    tgt_p = sim.planet(tgt)
    dep = sim.planet(ship.planet_id)

    # The honest legs, re-derived from the same primitives the gate uses.
    from vnp_sim.universe.propulsion import ignition_burn_kg

    v = hop_cruise_ms(dep.star_id, tgt_p.star_id, ship.engine_name)  # 0.5 km/s
    final_mass = ship.dry_kg + ship.hold_kg
    # The gate's own hop call: the firing set's FLOW MIXTURE ue (the sail
    # thrust contributes zero flow; the chemical bus burns real propellant
    # in the boost set -- the sail alone would price the hop at 0).
    # N42 (V-18, canon 12.1) re-pin 2026-12-24: the honest ATOMIC price is
    # the single-stage equation on the mixture -- no virtual-staging
    # credit; the flow-share debit delivers exactly this.
    # N53 (V-19, canon 23.1) re-pin: the FLY book from the REAL ignition
    # stack -- the whole tank rides the boost (measured: the full-tank row
    # is 234,873.1 + 124,601.2 = 359,474.3, the old load-corner mirror
    # read 177,245.2).
    theta_gate = sim._burn_throttle(ship, None)
    ue_mix = ship.burn_ue_eff_ms(None, theta_gate)
    hop_fuel = ignition_burn_kg(
        final_mass + ship.fuel_kg, 2.0 * v, ue_mix
    )
    ue_bus, thrust_bus, st_bus = ship.surface_burn_params()
    assert ue_bus == pytest.approx(
        ENGINES["chemical"].exhaust_velocity_ms
    )  # N23-2: the landing is priced at the BUS stage, never the cruise ue
    assert st_bus == 1  # the Q1 non-staged surface burn
    ticket = surface_burn_ticket(
        final_mass,
        low_orbit_speed_ms(tgt_p),
        thrust_bus,
        surface_gravity_ms2(tgt_p),
        ue_bus,
        st_bus,
        phase="landing",
    )
    assert ticket is not None
    reserve = ticket[1]
    assert reserve > 0.0  # the old ue=inf path priced this at exactly 0.0

    # The menu mirrors the gate gram-for-gram (N23-12).
    entry = {m["planet_id"]: m for m in sim.reachable_targets(ship)}[tgt]
    assert entry["fuel_kg"] == pytest.approx(hop_fuel + reserve, rel=1e-6)

    # The gate brackets at the honest ticket (leak-free craft).
    # N53 (V-19): under the fly book the edge is the SELF-CONSISTENT
    # loaded corner -- T = fly_price(dry + hold + T) + reserve (the
    # ticket grows sub-linearly in T; the fixed point converges from
    # the load-corner start).  The pin brackets the fixed point: one
    # kg short refuses, one kg over flies (measured: T* = 222,244.5).
    t_edge = hop_fuel + reserve
    for _ in range(80):
        t_new = ignition_burn_kg(
            final_mass + t_edge, 2.0 * v, ue_mix
        ) + reserve
        if abs(t_new - t_edge) < 1e-6:
            break
        t_edge = t_new
    ship.set_tanks(t_edge - 1.0)  # one kg short
    assert sim.travel_to_planet(ship.id, tgt) is False
    assert ship.last_result == "not_enough_fuel"

    ship.set_tanks(t_edge + 1.0)  # one kg over the honest corner
    assert sim.travel_to_planet(ship.id, tgt) is True
    assert ship.state == "TRANSIT"


def test_ion_bus_landing_is_honestly_impossible_everywhere() -> None:
    """CHEMICAL cruise + ION bus: an electric landing stage cannot land a
    probe-mass stack anywhere (3.3 N against hundreds of tonnes) -- the
    MENU must mirror the gate's landing_impossible verdict instead of the
    old full-thrust optimism (land_ok False, never affordable)."""
    sim = SimState.create(SEED)
    ship = _mixed_ship(sim, "M-33", "chemical", "electric-ion")
    menu = sim.reachable_targets(ship)
    inters = [m for m in menu if m.get("interstellar")]
    assert inters, "the menu must contain interstellar candidates"
    for entry in inters:
        assert entry["land_ok"] is False  # the bus honestly cannot land
        assert entry["affordable"] is False


# ---------------- M5: one calendar ---------------------------------------------
def test_event_durations_run_on_the_snapshot_clocks_year() -> None:
    """duration_years and the snapshot's `years` are the SAME year (the old
    365.25 constant published a second calendar 0.07% off the tick clock)."""
    assert YEAR_S == pytest.approx(TICKS_PER_YEAR * TICK_SECONDS)
    assert YEAR_S == pytest.approx(525_600 * 60.0)  # the 365-day convention
    sim = SimState.create(SEED)
    ship = _uniform_ship(sim, "C-2", engines=2)
    tgt = _inter_target(sim, ship)
    assert sim.travel_to_planet(ship.id, tgt) is True
    departed = next(e for e in sim.drain_events() if e["event"] == "SHIP_DEPARTED")
    # The two published clocks agree: duration_years * TICKS_PER_YEAR is the
    # same length as duration_days * 86400 (within the published rounding).
    assert departed["duration_years"] * TICKS_PER_YEAR * TICK_SECONDS == (
        pytest.approx(departed["duration_days"] * 86400.0, rel=2e-4)
    )


# ---------------- M7a: the card flies the real (alive) thrust ------------------
def test_speed_card_boost_boundary_uses_alive_modules() -> None:
    sim = SimState.create(SEED)
    ship = _uniform_ship(sim, "C-3", engines=4)
    tgt = _inter_target(sim, ship)
    assert sim.travel_to_planet(ship.id, tgt) is True

    # Kill half the cluster MID-FLIGHT (wear far past the rated hours): the
    # card's boost/brake boundary must track the craft's REAL thrust (2
    # alive modules), not a healthy 4-module cluster's.
    rated = ENGINES["nuclear-thermal"].rated_burn_s
    ship.module_s = [0.0, 0.0, rated * 10.0, rated * 10.0]
    ship.modules_announced = {2, 3}

    dep = sim.planet(ship.depart_planet_id)
    tgt_p = sim.planet(ship.target_planet_id)
    v = hop_cruise_ms(dep.star_id, tgt_p.star_id, ship.engine_name)
    m_now = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    f_alive2 = ENGINES["nuclear-thermal"].thrust_n * 2
    t_boost_alive = v / (f_alive2 / m_now)
    f_full4 = ENGINES["nuclear-thermal"].thrust_n * 4
    t_boost_full = v / (f_full4 / m_now)

    # A tick INSIDE the 2-module boost leg but PAST the 4-module boundary:
    # the old card (a healthy module's acceleration) would already say
    # "cruise"; the honest card holds "boost" until the alive cluster
    # actually finishes the leg.
    mid = 1.3 * t_boost_full
    assert t_boost_full < mid < t_boost_alive
    tick_mid = ship.depart_tick + int(mid / TICK_SECONDS)
    _spd, _ref, phase = ship._speed_kms(tick_mid, sim)
    assert phase == "boost"  # M7a: the degraded cluster's honest boundary
