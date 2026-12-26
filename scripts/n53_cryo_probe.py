"""N53 probe (the V-19 reconciliation of tests/test_cryo_drift.py, class A
suite 2): measures EVERY scene the 5 red pins sit on BEFORE any test edit --
the n52_v19_matrix_probe.py discipline (each scene measured, then pinned).

For each scene the probe answers:
  A) the uniform menu: the booking from the REAL ignition stack vs the
     staged_burn_from_ignition mirror; the row composition;
  I-intra) the designed LH2/storable row at sol-saturn -> sol-ceres: the
     booking basis, the row, the short-pool state (the reduced-basis price,
     the drift invariance, the affordable flip), the atomic debit of
     travel_to_planet vs the shares mirror;
  I-inter) the pulse interstellar row alpha-cen-p1 -> sol-p1: the fuel-alone
     coverage under the fly book, the F5 calendar basis, the drift size, the
     reactor twin;
  J) the knife-edge pool: the full-tank ticket/drift, the old placement, the
     reduced-state verdict numbers (does the knife still cut?);
  M) the gate-off twins: the LH2 vs storable menu rows, the booking fire set,
     the travel debit vs the mirror.
"""

from __future__ import annotations

import math
import os

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    staged_burn_from_ignition,
    staged_fuel_for_dv,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    AU_M,
    SimState,
    hop_cruise_ms,
    hop_duration_s,
    low_orbit_speed_ms,
    reactor_supply_w,
    surface_gravity_ms2,
)


def _env_real():
    """The real_env fixture: the REAL measured universe."""
    os.environ.pop("VON_SOLAR_LEGACY", None)
    os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEXT", None)


def _env_legacy():
    """The battery default (tests/conftest.py sets VON_SOLAR_LEGACY=1)."""
    os.environ["VON_SOLAR_LEGACY"] = "1"
    os.environ["VON_SOLAR_LEGACY_FROM_CONFTEXT"] = "1"

SEED = 42
SEED_MENU = 20261212
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
PULSE = "nuclear-pulse"
DRIFT_STAR = "sol"
DRIFT_BOOK_PLANET = "sol-saturn"
DRIFT_BOOK_TARGET = "sol-ceres"
DRIFT_BOIL_PLANET = "sol-neptune"
INTER_STAR = "alpha-cen"
INTER_PLANET = "alpha-cen-p1"
INTER_TARGET = "sol-p1"


def _uniform(sim, ship_id, star, planet):
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    return ship


def _designed(
    sim, ship_id, kinds, *, star, planet, engines=None, fuel_frac=3.0,
    shares=(0.6, 0.4), reactor_blocks=0, state="ORBITING",
):
    n = len(kinds)
    fams = engines or (NTP,) * n
    genome = Genome(
        engine_name=fams[0], stages=n, dry_kg=400_000.0, rover_count=2,
        fuel_frac=fuel_frac, hold_frac=1.0, engines=2,
        stage_engines=tuple(fams), stage_fuel_frac=tuple(shares),
        stage_tank_kinds=tuple(kinds), reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = state
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def _set_pool(ship, pool_kg, bus_floor):
    ship._seed_stage_stocks_once()
    structs = ship.stage_structs
    bus = ship.bus_stage_index
    structs[bus].propellant_kg = float(bus_floor)
    rest = float(pool_kg) - float(bus_floor)
    for j in [j for j in range(len(structs)) if j != bus]:
        room = structs[j].propellant_cap_kg
        take = min(max(0.0, rest), room)
        structs[j].propellant_kg = take
        rest -= take
    ship._sync_fuel_from_stocks()


def _menu_landing_ticket(sim, ship, tgt):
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


def _intra_drift_quote(cryo, ship, total_s, lum, dep, tgt):
    from vnp_sim.engineering import bus_thermal

    _mean_flux = cryo.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
    debits, zbo_w_s = cryo.transit_debits_at_flux(
        ship, total_s, _mean_flux, reactor_supply_w(ship),
        bus_k=bus_thermal.bus_k_for(ship, _mean_flux),
    )
    return (sum(kg for _j, _w, _k, kg in debits), zbo_w_s)


def hdr(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


# ---------------------------------------------------------------- scene A
hdr("A) the uniform menu: the fly book from the REAL ignition stack")
_env_legacy()  # test_a runs WITHOUT real_env: the legacy universe
sim = SimState.create(SEED)
ship = _uniform(sim, "A-U1", "sol", "sol-p1")
theta_menu = sim._burn_throttle(ship, None)
menu = sim.reachable_targets(ship)
dry = ship.dry_kg + ship.hold_kg
ign = dry + ship.fuel_kg
print(f"uniform: dry={dry:.1f} fuel={ship.fuel_kg:.1f} ignition={ign:.1f} "
      f"ue={ship.ue_ms} stages={ship.stages} leak={ship.tank_leak_frac}")
by_pid = {r["planet_id"]: r for r in menu}
n_ok = 0
for cand in sim._hop_candidates(ship):
    pid = cand["planet_id"]
    row = by_pid.get(pid)
    if row is None:
        continue
    booking = ship.book_cluster_burn(ign, cand["dv_ms"], theta_menu)
    fly = staged_burn_from_ignition(
        ign, cand["dv_ms"], ship.ue_ms, ship.stages
    )
    legacy = staged_fuel_for_dv(dry, cand["dv_ms"], ship.ue_ms, ship.stages)
    ok = booking is not None and booking[1] == fly
    land = _menu_landing_ticket(sim, ship, sim.planet(pid))
    if land is not None:
        fuel_req = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac)
        row_ok = row["fuel_kg"] == round(fuel_req, 1)
        aff_ok = row["affordable"] == (
            row["land_ok"] and ship.fuel_kg + 1e-9 >= fuel_req
        )
    else:
        row_ok = math.isinf(row["fuel_kg"]) and row["land_ok"] is False
        aff_ok = True
    n_ok += 1 if (ok and row_ok and aff_ok) else 0
    if not (ok and row_ok and aff_ok):
        print(f"  {pid}: fly_ok={ok} row_ok={row_ok} aff_ok={aff_ok} "
              f"booking={booking[1] if booking else None} fly={fly:.1f} "
              f"legacy={legacy:.1f} row_fuel={row['fuel_kg']}")
print(f"A: {n_ok} rows fully reconciled on the fly book")

# ------------------------------------------------------------ scene I-intra
hdr("I-intra) the designed row sol-saturn -> sol-ceres + the atomic debit")
_env_real()  # test_i_intra uses real_env
sim = SimState.create(SEED)
ship = _designed(
    sim, "I-1", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_BOOK_PLANET,
)
import vnp_sim.engineering.cryo as cryo  # noqa: E402  (mid-file: the env gate)

theta = sim._burn_throttle(ship, None)
parts = next(
    p for p in sim._hop_candidates(ship) if p["planet_id"] == DRIFT_BOOK_TARGET
)
dep = sim._ship_planet(ship)
tgt = sim.planet(DRIFT_BOOK_TARGET)
lum = sim.stars[dep.star_id].luminosity_solar
drift_exp, _draw = _intra_drift_quote(
    cryo, ship, parts["total_s"], lum, dep, tgt
)
ign = ship.dry_kg + ship.hold_kg + ship.fuel_kg
booking = ship.book_cluster_burn(ign, parts["dv_ms"], theta)
print(f"ignition={ign:.1f} dv={parts['dv_ms']:.1f} fire={booking[0]} "
      f"price={booking[1]:.1f}")
print(f"drift={drift_exp:.3f} kg  (pool={ship.fuel_kg:.1f})")
land = _menu_landing_ticket(sim, ship, tgt)
menu = sim.reachable_targets(ship)
row = next(r for r in menu if r["planet_id"] == DRIFT_BOOK_TARGET)
fuel_req = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac)
print(f"row fuel_kg={row['fuel_kg']} mirror={round(fuel_req, 1)} "
      f"row_drift={row['transit_drift_kg']} affordable={row['affordable']}")
print(f"pool covers fuel+drift? {ship.fuel_kg:.1f} >= "
      f"{row['fuel_kg'] + row['transit_drift_kg']:.1f}")

# the short pool: the old margin idiom on the NEW basis
shares = ship.cluster_flow_shares(booking[0], theta)
short = 540_000.0 + shares[0] * booking[1] + 5_000.0
print(f"\nshort pool (old idiom, new basis) = {short:.1f}")
_set_pool(ship, short, 540_000.0)
ign2 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
booking2 = ship.book_cluster_burn(ign2, parts["dv_ms"], theta)
print(f"reduced ignition={ign2:.1f} fire={booking2[0]} price={booking2[1]:.1f}")
land2 = _menu_landing_ticket(sim, ship, tgt)
fuel_req2 = (booking2[1] + land2[1]) * (1.0 + ship.tank_leak_frac)
menu2 = sim.reachable_targets(ship)
row2 = next(r for r in menu2 if r["planet_id"] == DRIFT_BOOK_TARGET)
print(f"row2 fuel_kg={row2['fuel_kg']} mirror2={round(fuel_req2, 1)} "
      f"row2_drift={row2['transit_drift_kg']} affordable={row2['affordable']}")
drift_short, _d2 = _intra_drift_quote(
    cryo, ship, parts["total_s"], lum, dep, tgt
)
print(f"drift from the reduced state = {drift_short:.3f} (was {drift_exp:.3f})")
print(f"knife edge: pool {short:.1f} vs price2+drift "
      f"{fuel_req2 + drift_short:.1f} vs price2 alone {fuel_req2:.1f}")

# the atomic debit mirror from the corrected basis
sim2 = SimState.create(SEED)  # real env still in place
ship2 = _designed(
    sim2, "I-2", ("LH2", "storable"), star=DRIFT_STAR,
    planet=DRIFT_BOOK_PLANET,
)
pre = [st.propellant_kg for st in ship2.stage_structs]
ignB = ship2.dry_kg + ship2.hold_kg + ship2.fuel_kg
bookingB = ship2.book_cluster_burn(ignB, parts["dv_ms"], theta)
print(f"\natomic scene: ignition={ignB:.1f} fire={bookingB[0]} "
      f"price={bookingB[1]:.1f}")
leak_dep = sim2._leak_kg(ship2, bookingB[1])
driftB, _ = _intra_drift_quote(cryo, ship2, parts["total_s"], lum, dep, tgt)
sim2.drain_events()
ok = sim2.travel_to_planet(ship2.id, DRIFT_BOOK_TARGET)
print(f"travel ok={ok} state={ship2.state}")
sharesB = ship2.cluster_flow_shares(bookingB[0], theta)
after = [st.propellant_kg for st in ship2.stage_structs]
for j in (0, 1):
    expected = pre[j] - sharesB[j] * bookingB[1] - leak_dep * sharesB[j]
    if j == 0:
        expected -= driftB
    print(f"stage {j}: after={after[j]:.4f} expected={expected:.4f} "
          f"diff={after[j] - expected:.3e}")

# ------------------------------------------------------------ scene I-inter
hdr("I-inter) the pulse interstellar row alpha-cen-p1 -> sol-p1")
_env_legacy()  # test_i_interstellar runs WITHOUT real_env
sim = SimState.create(SEED_MENU)
ship = _designed(
    sim, "I-3", ("LH2", "storable"), star=INTER_STAR, planet=INTER_PLANET,
    engines=(PULSE, PULSE), fuel_frac=8.0, shares=(0.5, 0.5),
)
theta = sim._burn_throttle(ship, None)
parts = next(
    p for p in sim._hop_candidates(ship) if p["planet_id"] == INTER_TARGET
)
dep = sim._ship_planet(ship)
tgt = sim.planet(INTER_TARGET)
l_dep = sim.stars[dep.star_id].luminosity_solar
l_tgt = sim.stars[tgt.star_id].luminosity_solar
d_au = math.dist(
    sim.stars[dep.star_id].position_ly, sim.stars[tgt.star_id].position_ly
) * cryo.LY_AU
ign = ship.dry_kg + ship.hold_kg + ship.fuel_kg
booking = ship.book_cluster_burn(ign, parts["dv_ms"], theta)
if booking is None:
    # the honest diagnosis: replicate the deficit loop by hand
    ue0 = ship.set_ue_eff_ms((0, 1), theta)
    from vnp_sim.universe.propulsion import ignition_burn_kg

    p01 = ignition_burn_kg(ign, parts["dv_ms"], ue0)
    shares01 = ship.cluster_flow_shares((0, 1), theta)
    print(f"booking=None DIAG: dv={parts['dv_ms']:.1f} ue_mix={ue0:.1f} "
          f"dv/ue={parts['dv_ms'] / ue0:.3f}")
    print(f"  p(full set)={p01:.1f} shares={shares01} "
          f"tanks={[ship.stage_fuel_kg(j) for j in (0, 1)]}")
    for j, w in enumerate(shares01):
        print(f"  stage {j}: needs {p01 * w:.1f} has "
              f"{ship.stage_fuel_kg(j):.1f} -> "
              f"{'OK' if ship.stage_fuel_kg(j) + 1e-9 >= p01 * w else 'SHORT'}")
    ue_solo = ship.set_ue_eff_ms((0,), theta)
    ue_solo1 = ship.set_ue_eff_ms((1,), theta)
    print(f"  solo ue: stage0={ue_solo:.1f} stage1={ue_solo1:.1f}")
    print(f"  p(solo 0)={ignition_burn_kg(ign, parts['dv_ms'], ue_solo):.1f} "
          f"p(solo 1)={ignition_burn_kg(ign, parts['dv_ms'], ue_solo1):.1f}")
    v_dbg = hop_cruise_ms(dep.star_id, tgt.star_id, ship.engine_name)
    print(f"  cruise v={v_dbg:.1f} m/s dv=2v={2 * v_dbg:.1f}")
    raise SystemExit(0)
print(f"ignition={ign:.1f} dv={parts['dv_ms']:.1f} fire={booking[0]} "
      f"price={booking[1]:.1f} pool={ship.fuel_kg:.1f}")
land = _menu_landing_ticket(sim, ship, tgt)
alone = booking[1] + sim._leak_kg(ship, booking[1]) + land[1] + sim._leak_kg(
    ship, land[1]
)
print(f"fuel-alone need={alone:.1f} pool covers alone? "
      f"{ship.fuel_kg + 1e-9 >= alone}")
# the F5 calendar on the REAL stack (the menu's own basis)
v = hop_cruise_ms(dep.star_id, tgt.star_id, ship.engine_name)
accel = ship.burn_eff_thrust_n(None, theta) / ign
dist_m = math.dist(sim.planet_pos_au(dep), sim.planet_pos_au(tgt)) * AU_M
transit_s = hop_duration_s(dist_m, v, accel)
drift_exp, _draw_exp = cryo.transit_drift_kg(
    ship, transit_s, l_dep, l_tgt, d_au, dep.a_au, tgt.a_au,
    reactor_supply_w(ship),
    bus_k=cryo.route_mean_flux_w_m2(
        l_dep, l_tgt, d_au, dep.a_au, tgt.a_au
    ) and __import__(
        "vnp_sim.engineering.bus_thermal", fromlist=["bus_k_for"]
    ).bus_k_for(
        ship,
        cryo.route_mean_flux_w_m2(l_dep, l_tgt, d_au, dep.a_au, tgt.a_au),
    ),
)
print(f"accel={accel:.6e} transit_s={transit_s:.4e} "
      f"({transit_s / 3.156e7:.1f} y) drift={drift_exp:.3e} > pool "
      f"{ship.fuel_kg:.3e}? {drift_exp > ship.fuel_kg}")
menu = sim.reachable_targets(ship)
row = next(r for r in menu if r["planet_id"] == INTER_TARGET)
print(f"row drift={row['transit_drift_kg']} affordable={row['affordable']} "
      f"mirror rel={abs(row['transit_drift_kg'] - drift_exp) / max(drift_exp, 1e-9):.2e}")
sim.drain_events()
res = sim.travel_to_planet(ship.id, INTER_TARGET)
print(f"travel refused={res is False} last_result={ship.last_result}")

# the reactor twin
sim2 = SimState.create(SEED_MENU)
zbo = _designed(
    sim2, "I-4", ("LH2", "storable"), star=INTER_STAR, planet=INTER_PLANET,
    engines=(PULSE, PULSE), fuel_frac=8.0, shares=(0.5, 0.5),
    reactor_blocks=5,
)
theta_z = sim2._burn_throttle(zbo, None)
parts_z = next(
    p for p in sim2._hop_candidates(zbo) if p["planet_id"] == INTER_TARGET
)
ign_z = zbo.dry_kg + zbo.hold_kg + zbo.fuel_kg
booking_z = zbo.book_cluster_burn(ign_z, parts_z["dv_ms"], theta_z)
accel_z = zbo.burn_eff_thrust_n(None, theta_z) / ign_z
transit_z = hop_duration_s(dist_m, v, accel_z)
drift_z, draw_z = cryo.transit_drift_kg(
    zbo, transit_z, l_dep, l_tgt, d_au, dep.a_au, tgt.a_au,
    reactor_supply_w(zbo),
)
print(f"\nreactor twin: ignition={ign_z:.1f} fire={booking_z[0]} "
      f"price={booking_z[1]:.1f}")
print(f"accel_z={accel_z:.6e} transit_z={transit_z:.4e} drift_z={drift_z} "
      f"supply={reactor_supply_w(zbo):.1f}")
_q = sim2._hop_transit_drift(
    zbo, parts_z, tgt, booking_z[1], theta_z
)
print(f"kernel cascade quote: deaths={_q[4][0]} drift={_q[1]:.1f}")
from vnp_sim.universe.propulsion import (  # noqa: E402
    REACTOR_FAIL_FRACTION as _RF,
)
from vnp_sim.universe.propulsion import (  # noqa: E402
    REACTOR_RATED_S as _RS,
)

print(f"cascade threshold s={_RF * _RS:.3e} transit_z={transit_z:.3e} "
      f"outruns={transit_z > _RF * _RS}")

# ------------------------------------------------------------------ scene J
hdr("J) the knife-edge pool: the strand predicate on the reduced state")
_env_real()  # test_j_strand uses real_env
sim = SimState.create(SEED)
ship = _designed(
    sim, "J-1", ("LH2", "storable"), star=DRIFT_STAR, planet=DRIFT_BOOK_PLANET,
)
theta = sim._burn_throttle(ship, None)
parts = next(
    p for p in sim._hop_candidates(ship) if p["planet_id"] == DRIFT_BOOK_TARGET
)
dep = sim._ship_planet(ship)
tgt = sim.planet(DRIFT_BOOK_TARGET)
lum = sim.stars[dep.star_id].luminosity_solar
ign_full = ship.dry_kg + ship.hold_kg + ship.fuel_kg
booking_full = ship.book_cluster_burn(ign_full, parts["dv_ms"], theta)
land = _menu_landing_ticket(sim, ship, tgt)
ticket_full = (booking_full[1] + land[1]) * (1.0 + ship.tank_leak_frac)
drift_exp, _ = _intra_drift_quote(
    cryo, ship, parts["total_s"], lum, dep, tgt
)
print(f"full: ignition={ign_full:.1f} price={booking_full[1]:.1f} "
      f"ticket={ticket_full:.1f} drift={drift_exp:.3f}")
print(f"bus_stage_index={ship.bus_stage_index} "
      f"shares={ship.cluster_flow_shares(booking_full[0], theta)}")

pool_old = ticket_full + 0.5 * drift_exp
print(f"\nOLD placement pool={pool_old:.1f}")
shares_full = ship.cluster_flow_shares(booking_full[0], theta)
bus_j = ship.bus_stage_index
share_bus = (
    shares_full[booking_full[0].index(bus_j)] if bus_j in booking_full[0] else 0.0
)
bus_floor = share_bus * booking_full[1] + land[1] + 5_000.0
print(f"caps={[st.propellant_cap_kg for st in ship.stage_structs]} "
      f"bus_floor={bus_floor:.1f} (bus cap "
      f"{ship.stage_structs[bus_j].propellant_cap_kg:.1f})")
fits = (
    bus_floor <= ship.stage_structs[bus_j].propellant_cap_kg
    and pool_old - bus_floor
    <= ship.stage_structs[0 if bus_j else 1].propellant_cap_kg
)
print(f"placement fits the caps: {fits}")
_set_pool(ship, pool_old, bus_floor)
print(f"placed pool={ship.fuel_kg:.1f} (target {pool_old:.1f})")
v1 = sim._orbit_strand_state(ship)
print(f"verdict on placed pool: can_hop={v1['can_hop']} "
      f"hop_min={v1['hop_min_kg']} stranded={v1['stranded']} "
      f"can_land={v1['can_land']} landing_kg={v1['landing_kg']}")
ign_r = ship.dry_kg + ship.hold_kg + ship.fuel_kg
booking_r = ship.book_cluster_burn(ign_r, parts["dv_ms"], theta)
print(f"reduced booking: ignition={ign_r:.1f} fire={booking_r[0]} "
      f"price={booking_r[1]:.1f} (full was {booking_full[1]:.1f})")
drift_r, _ = _intra_drift_quote(cryo, ship, parts["total_s"], lum, dep, tgt)
ticket_r = (booking_r[1] + land[1]) * (1.0 + ship.tank_leak_frac)
print(f"reduced ticket={ticket_r:.1f} drift_r={drift_r:.3f} "
      f"sum={ticket_r + drift_r:.1f} vs pool={ship.fuel_kg:.1f}")
print(f"knife: covers ticket alone? {ship.fuel_kg + 1e-9 >= ticket_r} "
      f"covers ticket+drift? "
      f"{ship.fuel_kg + 1e-9 >= ticket_r + drift_r}")
# which candidate wins the min? (the test pins THIS row's numbers)
theta_w = sim._burn_throttle(ship, None)
for p2 in sim._hop_candidates(ship):
    t2 = sim.planet(p2["planet_id"])
    l2 = _menu_landing_ticket(sim, ship, t2)
    if l2 is None:
        continue
    b2 = ship.book_cluster_burn(p2["ignition_kg"], p2["dv_ms"], theta_w)
    if b2 is None:
        continue
    _d, dr2, _bd, _z, _c = sim._hop_transit_drift(
        ship, p2, t2, b2[1], theta_w
    )
    price2 = (b2[1] + l2[1]) * (1.0 + ship.tank_leak_frac) + dr2
    mark = " <-- THE ROW" if p2["planet_id"] == DRIFT_BOOK_TARGET else ""
    print(f"  cand {p2['planet_id']}: price={price2:.1f} drift={dr2:.1f}{mark}")

# ------------------------------------------------------------------ scene M
hdr("M) gate off: the twins and the debit mirror")
_env_real()  # test_m uses real_env
sim = SimState.create(SEED)
ship = _designed(
    sim, "M-1", ("LH2", "storable"), star=DRIFT_STAR,
    planet=DRIFT_BOOK_PLANET,
)
twin = _designed(
    sim, "M-2", ("storable", "storable"), star=DRIFT_STAR,
    planet=DRIFT_BOOK_PLANET,
)
import vnp_sim.engineering.bus_thermal  # noqa: E402,F401 -- keep import style
import vnp_sim.engineering.cryo as _c  # noqa: E402

_c.CRYO = False
rows_l = {r["planet_id"]: r for r in sim.reachable_targets(ship)}
rows_t = {r["planet_id"]: r for r in sim.reachable_targets(twin)}
print(f"row sets equal: {rows_l.keys() == rows_t.keys()}")
diffs = [pid for pid in rows_l if rows_l[pid] != rows_t[pid]]
print(f"row diffs: {diffs}")
for pid in diffs[:3]:
    print(f"  LH2 {rows_l[pid]}")
    print(f"  ST  {rows_t[pid]}")
print(f"dry: LH2={ship.dry_kg:.1f} ST={twin.dry_kg:.1f} "
      f"hold: {ship.hold_kg:.1f}/{twin.hold_kg:.1f} "
      f"caps: {[st.propellant_cap_kg for st in ship.stage_structs]} / "
      f"{[st.propellant_cap_kg for st in twin.stage_structs]}")

parts = next(
    p for p in sim._hop_candidates(ship) if p["planet_id"] == DRIFT_BOOK_TARGET
)
theta = sim._burn_throttle(ship, None)
ign = ship.dry_kg + ship.hold_kg + ship.fuel_kg
booking = ship.book_cluster_burn(ign, parts["dv_ms"], theta)
print(f"\nbooking: ignition={ign:.1f} fire={booking[0]} price={booking[1]:.1f}")
pre = [st.propellant_kg for st in ship.stage_structs]
sim.drain_events()
ok = sim.travel_to_planet(ship.id, DRIFT_BOOK_TARGET)
print(f"travel ok={ok} state={ship.state}")
shares = ship.cluster_flow_shares(booking[0], theta)
leak_dep = sim._leak_kg(ship, booking[1])
after = [st.propellant_kg for st in ship.stage_structs]
for j in (0, 1):
    expected = pre[j] - shares[j] * booking[1] - leak_dep * shares[j]
    print(f"stage {j}: after={after[j]:.4f} expected={expected:.4f} "
          f"diff={after[j] - expected:.3e}")
_c.CRYO = True
print("\nprobe done")
