"""N53 probe 2 (the V-19 reconciliation of tests/test_mixed_stack_booking.py
and tests/test_calendar_honesty.py, class A suites 3-4): measures every red
scene BEFORE any test edit -- the n52 discipline (each scene measured, then
pinned).

Scenes:
  C-1/C-2/C-3) the uniform NTP interstellar full-tank refusal + the honest
    programmatic tank (the minimal-corner fixed point) + the F5 calendar
    basis of the departure ticks;
  M-32) the sail+chem designed row: the fly book from the full tank, the
    knife-edge fixed point of the gate bracket;
  M-8) the chem-bus landing at eps-eri-p1: why deploy refuses on the full
    tank, what honest tank lands;
  M-11/M-12) the mixed hop hours: the module_s basis under V-19;
  M-13) the menu row on the real stack;
  B-5) the chem cycle deploy->recall: why recall refuses, the honest
    staged program tank for the ascent.
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, ".")

from vnp_sim.core.si import TICK_SECONDS
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    ENGINES,
    ignition_burn_kg,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    AU_M,
    SimState,
    hop_cruise_ms,
    hop_duration_s,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)

os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEST", "1")

SEED = 20261212
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def hdr(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def _uniform_ship(sim, ship_id, engines=2):
    genome = Genome(
        engine_name="nuclear-thermal", stages=4, dry_kg=260_000.0,
        rover_count=2, fuel_frac=1.6, hold_frac=1.7, engines=engines,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "sol", "sol-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _mixed_ship(sim, ship_id, cruise, bus, star="eps-eri", planet="eps-eri-p1"):
    genome = Genome(
        engine_name=cruise, stages=2, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.7, engines=2,
        stage_engines=(cruise, bus), stage_fuel_frac=(0.5, 0.5),
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _ion_genome(stages=1, bus=None, reactor_blocks=0):
    kwargs = dict(
        engine_name="electric-ion", stages=stages, dry_kg=260_000.0,
        rover_count=2, fuel_frac=2.0, hold_frac=1.7, engines=2,
        reactor_blocks=reactor_blocks, traits=dict(TRAITS),
    )
    if bus is not None:
        kwargs["stage_engines"] = ("electric-ion", bus)
        kwargs["stage_fuel_frac"] = (0.3, 0.7)
    return Genome(**kwargs)


def _ion_ship(sim, ship_id, star, planet, bus=None):
    sim.spawn_ship(
        ship_id, star, planet, is_bot=False,
        genome=_ion_genome(2 if bus else 1, bus),
    )
    ship = sim.ships[ship_id]
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _inter_target(sim, ship):
    here = ship.star_id
    for star_id, planets in sim.planets_by_star.items():
        if star_id != here and planets:
            return planets[0].id
    raise AssertionError("no interstellar target")


def _menu_land_ticket(sim, ship, tgt):
    from vnp_sim.engineering.fleet_design import local_flux_w_m2

    m_star = sim.stars.get(tgt.star_id)
    m_theta = sim._burn_throttle_at(
        ship, ship.bus_stage_index,
        local_flux_w_m2(m_star.luminosity_solar if m_star else 1.0, tgt.a_au),
    )
    m_ue, m_thrust, m_stages = ship.surface_burn_params()
    if m_theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
        m_thrust *= m_theta
    return surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, low_orbit_speed_ms(tgt),
        m_thrust, surface_gravity_ms2(tgt), m_ue, m_stages, phase="landing",
    )


# ------------------------------------------------------ C: the uniform inter
hdr("C) uniform NTP interstellar: fuel_frac 2.4 -- the full tank flies")
sim = SimState.create(SEED)
genome_c = Genome(
    engine_name="nuclear-thermal", stages=4, dry_kg=260_000.0,
    rover_count=2, fuel_frac=2.4, hold_frac=1.7, engines=2,
    traits=dict(TRAITS),
)
sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False, genome=genome_c)
ship = sim.ships["C-1"]
ship.set_tanks(ship.fuel_cap_kg)
tgt = _inter_target(sim, ship)
dep = sim.planet(ship.planet_id)
tgt_p = sim.planet(tgt)
dry_hold = ship.dry_kg + ship.hold_kg
v = hop_cruise_ms(dep.star_id, tgt_p.star_id, ship.engine_name)
dv = 2.0 * v
theta = sim._burn_throttle(ship, None)
print(f"cap={ship.fuel_cap_kg:.1f} dry+hold={dry_hold:.1f} v={v:.1f} dv={dv:.1f} "
      f"stages={ship.stages} ue={ship.ue_ms} leak={ship.tank_leak_frac}")
booking_full = ship.book_cluster_burn(dry_hold + ship.fuel_kg, dv, theta)
land = _menu_land_ticket(sim, ship, tgt_p)
need_full = booking_full[1] * (1 + ship.tank_leak_frac) + land[1] * (
    1 + ship.tank_leak_frac
)
print(f"full-tank fly price: {booking_full[1]:.1f} land={land[1]:.1f} "
      f"need={need_full:.1f} cap={ship.fuel_kg:.1f} covered="
      f"{ship.fuel_kg >= need_full}")
res = sim.travel_to_planet(ship.id, tgt)
print(f"travel on full tank: {res} last_result={ship.last_result}")
departed = next(
    (e for e in sim.drain_events() if e["event"] == "SHIP_DEPARTED"), None
)
if departed:
    duration_ticks = ship.arrival_tick - ship.depart_tick
    dist_m = math.dist(sim.planet_pos_au(dep), sim.planet_pos_au(tgt_p)) * AU_M
    m0_dep = dry_hold + ship.fuel_cap_kg  # the placed full tank
    f_cluster = ENGINES["nuclear-thermal"].thrust_n * 2
    ticks_cluster = max(
        1, int(hop_duration_s(dist_m, v, f_cluster / m0_dep) / TICK_SECONDS)
    )
    print(f"duration_ticks={duration_ticks} mirror={ticks_cluster} "
          f"m0_dep={m0_dep:.1f} match={duration_ticks == ticks_cluster}")
    print(f"cruise_kms={departed['cruise_kms']} v/1000={v / 1000:.3f}")

# ---------------------------------------------------------------- M-32 row
hdr("M-32) sail+chem: the fly row and the knife-edge fixed point")
sim = SimState.create(SEED)
ship = _mixed_ship(sim, "M-32", "solar-sail", "chemical")
tgt = "alpha-cen-p3"
tgt_p = sim.planet(tgt)
dep = sim.planet(ship.planet_id)
v = hop_cruise_ms(dep.star_id, tgt_p.star_id, ship.engine_name)
theta = sim._burn_throttle(ship, None)
ue_mix = ship.burn_ue_eff_ms(None, theta)
final_mass = ship.dry_kg + ship.hold_kg
print(f"v={v} ue_mix={ue_mix:.1f} pool={ship.fuel_kg:.1f} dry+hold={final_mass:.1f}")
p_full = ignition_burn_kg(final_mass + ship.fuel_kg, 2.0 * v, ue_mix)
p_load = ignition_burn_kg(final_mass, 2.0 * v, ue_mix)  # the old question
ticket = _menu_land_ticket(sim, ship, tgt_p)
reserve = ticket[1]
print(f"fly(full)={p_full:.1f} load-corner={p_load:.1f} reserve={reserve:.1f}")
entry = {m["planet_id"]: m for m in sim.reachable_targets(ship)}[tgt]
print(f"row fuel={entry['fuel_kg']} mirror(fly+res)={round(p_full + reserve, 1)} "
      f"old(load+res)={round(p_load + reserve, 1)}")
# the fixed-point bracket
t_edge = p_load + reserve
for _i in range(80):
    p_t = ignition_burn_kg(final_mass + t_edge, 2.0 * v, ue_mix)
    new = p_t + reserve
    if abs(new - t_edge) < 1e-6:
        break
    t_edge = new
print(f"knife-edge tank T*={t_edge:.3f}")
# the fixed-point bracket with the honest margins
ship.set_tanks(t_edge - 1.0)
r1 = sim.travel_to_planet(ship.id, tgt)
print(f"bracket T*-1: {r1} last_result={ship.last_result}")
ship.set_tanks(t_edge + 1.0)
r2 = sim.travel_to_planet(ship.id, tgt)
print(f"bracket T*+1:   {r2} state={ship.state}")
ship.set_tanks(t_edge + 1.0)
sim2m = SimState.create(SEED)
ship = _mixed_ship(sim2m, "M-32b", "solar-sail", "chemical")
ship.set_tanks(t_edge + 1.0)
r3 = sim2m.travel_to_planet(ship.id, tgt)
print(f"fresh-scene bracket T*+1: {r3} state={ship.state}")

# ------------------------------------------------ M-8: the chem-bus landing
hdr("M-8) chem-bus landing at eps-eri-p1: the full-tank refusal")
sim = SimState.create(SEED)
ship = _ion_ship(sim, "M-8", "eps-eri", "eps-eri-p1", bus="chemical")
planet = sim._ship_planet(ship)
print(f"bus_stage={ship.bus_stage_index} pool={ship.fuel_kg:.1f} "
      f"cap={ship.fuel_cap_kg:.1f} dry={ship.dry_kg:.1f} hold={ship.hold_kg:.1f}")
theta_bus = sim._burn_throttle(ship, ship.bus_stage_index)
ue, thrust, st = ship.surface_burn_params()
v_orb = low_orbit_speed_ms(planet)
g = surface_gravity_ms2(planet)
tk_full = surface_burn_ticket(
    ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb, thrust, g, ue, st,
    phase="landing",
)
print(f"landing from FULL stack: {tk_full}")
print(f"bus tank: {ship.stage_fuel_kg(ship.bus_stage_index):.1f}")
r = sim.deploy(ship.id)
print(f"deploy: {r} last_result={ship.last_result}")
# what tank lands? T = land_fly(dry+hold+T) -- the F3 ignition form
from vnp_sim.universe.propulsion import (  # noqa: E402
    surface_burn_ticket_ignition,
)

t_land = 400_000.0
for _i in range(80):
    tk = surface_burn_ticket_ignition(
        ship.dry_kg + ship.hold_kg + t_land, v_orb, thrust, g, ue, st,
        phase="landing",
    )
    if tk is None:
        print(f"no honest landing at T={t_land:.1f} (TWR bar)")
        t_land += 50_000.0
        if t_land > ship.fuel_cap_kg:
            break
        continue
    new = tk[1]
    if abs(new - t_land) < 1e-6:
        break
    t_land = new
print(f"honest landing tank: {t_land:.1f} (tk={tk[1] if tk else None})")
ship.set_tanks(t_land)
r2 = sim.deploy(ship.id)
print(f"deploy on honest tank: {r2} state={ship.state}")
evs = [
    e for e in sim.drain_events()
    if e.get("event") == "LANDING_BURN" and e.get("ship_id") == ship.id
]
if evs:
    print(f"LANDING_BURN keys: {sorted(evs[-1].keys())}")
    print(f"  burn_power_kw in event: {'burn_power_kw' in evs[-1]}")

# ------------------------------------------- M-11/M-12: the hop hours basis
hdr("M-11/M-12) the mixed hop: the fly price and the module hours")
sim = SimState.create(SEED)
ship = _ion_ship(sim, "M-11", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
from vnp_sim.engineering.production import (  # noqa: E402
    chain_power_w,
)
from vnp_sim.universe.orbits import hohmann, star_mu  # noqa: E402

supply = chain_power_w(ship, sim._chain_flux(ship))
theta = ship.burn_throttle_factor(None, supply)
planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
dv_ms, _ = hohmann(
    sim.planet("eps-eri-p1").a_au, planets[0].a_au,
    star_mu(sim.stars["eps-eri"]),
)
ue_eff = ship.burn_ue_eff_ms(None, theta)
f_eff = ship.burn_eff_thrust_n(None, theta)
ign = ship.dry_kg + ship.hold_kg + ship.fuel_kg
p_fly = ignition_burn_kg(ign, dv_ms, ue_eff)
print(f"dv={dv_ms:.1f} ue_eff={ue_eff:.1f} f_eff={f_eff:.1f} "
      f"ign={ign:.1f} fly price={p_fly:.1f}")
r = sim.travel_to_planet(ship.id, planets[0].id)
print(f"travel: {r} last_result={ship.last_result}")
if r:
    evs = [
        e for e in sim.drain_events()
        if e.get("event") == "SHIP_DEPARTED" and e.get("ship_id") == ship.id
    ]
    print(f"event fuel_spent_kg={evs[-1]['fuel_spent_kg']} "
          f"mirror={round(p_fly, 1)}")
    t_m0 = dv_ms * ign / f_eff
    t_old = dv_ms * (ship.dry_kg + ship.hold_kg + p_fly) / f_eff
    for st_ in ship.stage_structs:
        got = st_.module_s[0] if st_.module_s else None
        print(f"  module_s={got} t(m0 real)={t_m0:.4f} "
              f"t(old basis)={t_old:.4f}")

# ------------------------------------------------- M-13: the menu row basis
hdr("M-13) the menu row on the real stack")
sim = SimState.create(SEED)
ship = _ion_ship(sim, "M-13", "eps-eri", "eps-eri-p1", bus="nuclear-thermal")
theta_menu = sim._burn_throttle(ship, None)
ue_eff = ship.burn_ue_eff_ms(None, theta_menu)
planets = [p for p in sim.planets_by_star["eps-eri"] if p.id != "eps-eri-p1"]
tgt2 = planets[0]
dv_ms, _ = hohmann(
    sim.planet("eps-eri-p1").a_au, tgt2.a_au, star_mu(sim.stars["eps-eri"])
)
hop_fly = ignition_burn_kg(
    ship.dry_kg + ship.hold_kg + ship.fuel_kg, dv_ms, ue_eff
)
land2 = _menu_land_ticket(sim, ship, tgt2)
print(f"fly={hop_fly:.1f} land={land2[1]:.1f}")
menu = sim.reachable_targets(ship)
entry = next(e for e in menu if e["planet_id"] == tgt2.id)
expected = (hop_fly + land2[1]) * (1.0 + ship.tank_leak_frac)
print(f"row={entry['fuel_kg']} mirror={round(expected, 1)}")

# ------------------------------------------------ B-5: the chem cycle recall
hdr("B-5) chem cycle: the deploy->recall on the full tank")
from vnp_sim.engineering import production as prod  # noqa: E402

prod.PROD_CHAIN = True
sim = SimState.create(SEED)
ship = _ion_ship(sim, "B-5", "sol", "sol-p1", bus="chemical")
print(f"pool={ship.fuel_kg:.1f} cap={ship.fuel_cap_kg:.1f}")
r_dep = sim.deploy(ship.id)
print(f"deploy: {r_dep} state={ship.state} last_result={ship.last_result}")
if r_dep:
    print(f"post-landing pool={ship.fuel_kg:.1f}")
    r_rec = sim.recall(ship.id)
    print(f"recall: {r_rec} last_result={ship.last_result}")
    # the honest staged program tank for the ascent -- the kernel's OWN
    # SEQ book (ascent_burn_basis: the bus lifts, the phases burn their own
    # tanks), post = the return landing ticket x 1.08 (the F4 reserve)
    from vnp_sim.universe.propulsion import (
        surface_burn_ticket_ignition,
        surface_burn_ticket_seq_ignition,
    )

    planet = sim._ship_planet(ship)
    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    ue_a, thrust_a, st_a = ship.surface_burn_params()
    land_ret = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, v_orb, thrust_a, g, ue_a, st_a,
        phase="landing",
    )
    post = land_ret[1] * (1.0 + ship.tank_leak_frac) * 1.08
    basis = ship.ascent_burn_basis()
    print(f"ascent basis: thrust_lift={basis[0]:.1f} j_lift={basis[1]} "
          f"ue_seq={basis[2]} fracs={basis[3]}")
    theta_r = sim._burn_throttle(ship, None)
    thrust_seq = basis[0]
    if theta_r < 1.0 and ship.stage_family_electric(basis[1]):
        thrust_seq *= theta_r

    def seq_ticket(t: float):
        return surface_burn_ticket_seq_ignition(
            ship.dry_kg + ship.hold_kg + t, v_orb, thrust_seq, g,
            basis[2], basis[3], phase="ascent",
        )

    t_asc = 400_000.0
    for _i in range(80):
        tk = seq_ticket(t_asc)
        if tk is None:
            print(f"no honest ascent at T={t_asc:.1f}")
            break
        new = tk[1] * (1.0 + ship.tank_leak_frac) + post
        if abs(new - t_asc) < 1e-6:
            break
        t_asc = new
    tk = seq_ticket(t_asc)
    print(f"SEQ honest program tank: {t_asc:.1f} "
          f"(tk={tk[1]:.1f} post={post:.1f})")
    # the per-phase placement: EACH phase tank covers its own share, the
    # F4 return reserve rides the BUS (the landing fires the bus)
    firing = ship.burn_set_stages(None)
    phase_tanks = tuple(reversed(firing))
    fr = basis[3]
    n_ph = len(phase_tanks)
    shares = fr if (fr is not None and len(fr) == n_ph) else (1.0 / n_ph,) * n_ph
    ion_t = shares[1] * tk[1] + 5_000.0
    bus_t = shares[0] * tk[1] + post
    for _i2 in range(60):
        tk2 = seq_ticket(ion_t + bus_t)
        if tk2 is None:
            print(f"no honest ascent at pool {ion_t + bus_t:.1f}")
            break
        new_ion = shares[1] * tk2[1] + 5_000.0
        new_bus = shares[0] * tk2[1] + post
        if abs(new_ion - ion_t) < 1e-6 and abs(new_bus - bus_t) < 1e-6:
            break
        ion_t, bus_t = new_ion, new_bus
    tk2 = seq_ticket(ion_t + bus_t)
    print(f"per-phase program: ion={ion_t:.1f} bus={bus_t:.1f} "
          f"pool={ion_t + bus_t:.1f} (tk={tk2[1]:.1f})")
    ship.set_tanks(ion_t + bus_t, per_stage=(ion_t, bus_t))
    for k, jj in enumerate(phase_tanks):
        print(f"  phase {k}: tank {jj} has {ship.stage_fuel_kg(jj):.1f} "
              f"needs {tk2[1] * shares[k]:.1f}")
    r_rec2 = sim.recall(ship.id)
    print(f"recall on per-phase program: {r_rec2} state={ship.state} "
          f"last_result={ship.last_result}")
    if r_rec2:
        print(f"burn_draw_w_s={ship.burn_draw_w_s}")
        from vnp_sim.engineering.production import add_ore

        add_ore(ship, 1000.0)
        r_ref = sim.refine_ore(ship.id)
        print(f"refine after cycle: {r_ref} draw={ship.burn_draw_w_s}")
print("\nprobe2 done")
