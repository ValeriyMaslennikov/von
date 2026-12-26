"""N53 probe 3 (the V-19 reconciliation of tests/test_transit_cascade_seams.py,
class A suite 5): measures the cascade scenes BEFORE any test edit.

Scenes:
  A) the natural cascade (eps-eri-p2 LANDED, fresh 1-block stack): the min
     row from the REAL ignition basis (is p3 still the cheapest priced
     row?), the window, the two-segment quote;
  B) the seeded short-window scene (sol-mars): why travel refuses, the
     honest seeded pool level;
  C) the wallet knife edge on the cascade price;
  E) the uniform anchor: the intra hop fuel movement on the fly book.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, ".")

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import REACTOR_FAIL_FRACTION, REACTOR_RATED_S
from vnp_sim.universe.sim import SimState

os.environ["VON_SOLAR_LEGACY"] = "1"
os.environ["VON_SOLAR_LEGACY_FROM_CONFTEST"] = "1"

SEED = 42  # the cascade file seed (its own legacy universe)
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
EPS = "eps-eri"
EPS_P2 = "eps-eri-p2"
EPS_P3 = "eps-eri-p3"
MARS = "sol-mars"
_THR = REACTOR_FAIL_FRACTION * REACTOR_RATED_S


def hdr(t):
    print(f"\n{'=' * 72}\n{t}\n{'=' * 72}")


def _designed(sim, ship_id, kinds, *, star, planet, blocks=0, state="ORBITING"):
    n = len(kinds)
    genome = Genome(
        engine_name=NTP, stages=n, dry_kg=400_000.0, rover_count=2,
        fuel_frac=3.0, hold_frac=1.0, engines=2,
        stage_engines=(NTP,) * n, stage_fuel_frac=(0.6, 0.4),
        stage_tank_kinds=tuple(kinds), reactor_blocks=blocks,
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


def _menu_land_ticket(sim, ship, tgt):
    from vnp_sim.engineering.fleet_design import local_flux_w_m2
    from vnp_sim.universe.propulsion import surface_burn_ticket
    from vnp_sim.universe.sim import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )

    m_star = sim.stars.get(tgt.star_id)
    m_theta = sim._burn_throttle_at(
        ship, ship.bus_stage_index,
        local_flux_w_m2(m_star.luminosity_solar if m_star else 1.0, tgt.a_au),
    )
    m_ue, m_thrust, m_stages = ship.surface_burn_params()
    if m_theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
        m_thrust *= m_theta
    return surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, low_orbit_speed_ms(tgt), m_thrust,
        surface_gravity_ms2(tgt), m_ue, m_stages, phase="landing",
    )


def _min_hop(sim, ship, ignition_basis: str):
    theta = sim._burn_throttle(ship, None)
    best = None
    for parts in sim._hop_candidates(ship):
        tgt = sim.planet(parts["planet_id"])
        land = _menu_land_ticket(sim, ship, tgt)
        if land is None:
            continue
        if ignition_basis == "real":
            booking = ship.book_cluster_burn(
                ship.dry_kg + ship.hold_kg + ship.fuel_kg,
                parts["dv_ms"], theta,
            )
        else:
            booking = ship.book_cluster_burn(
                ship.dry_kg + ship.hold_kg, parts["dv_ms"], theta
            )
        if booking is None:
            continue
        q = sim._hop_transit_drift(ship, parts, tgt, booking[1], theta)
        price = (booking[1] + land[1]) * (1.0 + ship.tank_leak_frac) + q[1]
        tag = ""
        if best is None or price < best[0]:
            best = (price, parts["planet_id"], parts, tgt, booking, land)
            tag = " <-- new best"
        print(f"  [{ignition_basis}] {parts['planet_id']}: price={price:.1f} "
              f"dep={booking[1]:.1f} land={land[1]:.1f} drift={q[1]:.1f} "
              f"deaths={q[4][0]} window_y={parts['total_s'] / 3.156e7:.2f}{tag}")
    return best


# ------------------------------------------------- A) the natural cascade
hdr("A) the p2 -> p3 natural cascade: the min row on both bases")
sim = SimState.create(SEED)
ship = _designed(
    sim, "A-1", ("LH2", "storable"), star=EPS, planet=EPS_P2,
    blocks=1, state="LANDED",
)
print(f"pool={ship.fuel_kg:.1f} dry+hold={ship.dry_kg + ship.hold_kg:.1f} "
      f"leak={ship.tank_leak_frac}")
best_old = _min_hop(sim, ship, "legacy")
best_new = _min_hop(sim, ship, "real")
if best_new:
    parts = best_new[2]
    tgt = best_new[3]
    booking = best_new[4]
    print(f"\nREAL min row: {best_new[1]} price={best_new[0]:.1f} "
          f"window_s={parts['total_s']:.4e} ({parts['total_s'] / 3.156e7:.2f} y) "
          f"thr={_THR:.3e}")
    q = sim._hop_transit_drift(
        ship, parts, tgt, booking[1], sim._burn_throttle(ship, None)
    )
    print(f"the ONE quote: total={q[1]:.1f} deaths={q[4][0]} "
          f"alive_s={q[4][1]:.3e}")

# ------------------------------------------------- B) the seeded sol-mars
hdr("B) the seeded short-window scene: why travel refuses (the REAL env)")
os.environ.pop("VON_SOLAR_LEGACY", None)
os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEST", None)
sim = SimState.create(SEED)
ship = _designed(
    sim, "B-2", ("LH2", "storable"), star="sol", planet="sol-earth",
    blocks=2, state="ORBITING",
)
theta = sim._burn_throttle(ship, None)
parts = next(p for p in sim._hop_candidates(ship) if p["planet_id"] == MARS)
tgt = sim.planet(MARS)
print(f"pool={ship.fuel_kg:.1f} window_s={parts['total_s']:.4e} "
      f"({parts['total_s'] / 3.156e7:.3f} y) thr_y={_THR / 3.156e7:.1f}")
booking_full = ship.book_cluster_burn(
    ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
)
land = _menu_land_ticket(sim, ship, tgt)
print(f"full-tank fly booking: fire={booking_full[0]} "
      f"price={booking_full[1]:.1f} land={land[1]:.1f} dv={parts['dv_ms']:.1f}")
q = sim._hop_transit_drift(ship, parts, tgt, booking_full[1], theta)
print(f"drift={q[1]:.1f} bus_drift={q[2]:.1f} deaths={q[4][0]}")
leak = sim._leak_kg(ship, booking_full[1])
leak_l = sim._leak_kg(ship, land[1])
need = booking_full[1] + leak + land[1] + leak_l + q[1]
print(f"need={need:.1f} pool={ship.fuel_kg:.1f} covers={ship.fuel_kg >= need}")
bus_short = ship.bus_reserve_shortage_kg(
    booking_full[0], theta, booking_full[1], leak, land[1], leak_l, q[2]
)
print(f"bus_reserve_shortage={bus_short:.1f} (bus tank "
      f"{ship.stage_fuel_kg(ship.bus_stage_index):.1f})")
r = sim.travel_to_planet(ship.id, MARS)
print(f"travel on full tank: {r} last_result={ship.last_result}")

# the (0.4, 0.6) split: the bus carries its share + the reserve
hdr("B2) the split retune: stage_fuel_frac (0.4, 0.6) -- the bus 810 t")
sim = SimState.create(SEED)
genome_b = Genome(
    engine_name=NTP, stages=2, dry_kg=400_000.0, rover_count=2,
    fuel_frac=3.0, hold_frac=1.0, engines=2,
    stage_engines=(NTP, NTP), stage_fuel_frac=(0.4, 0.6),
    stage_tank_kinds=("LH2", "storable"), reactor_blocks=2,
    traits=dict(TRAITS),
)
sim.spawn_ship("B-2r", "sol", "sol-earth", is_bot=False, genome=genome_b)
ship = sim.ships["B-2r"]
ship.state = "ORBITING"
ship._seed_stage_stocks_once()
for st in ship.stage_structs:
    st.propellant_kg = st.propellant_cap_kg
ship._sync_fuel_from_stocks()
theta = sim._burn_throttle(ship, None)
parts = next(p for p in sim._hop_candidates(ship) if p["planet_id"] == MARS)
booking_b = ship.book_cluster_burn(
    ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
)
land_b = _menu_land_ticket(sim, ship, sim.planet(MARS))
print(f"caps={[st.propellant_cap_kg for st in ship.stage_structs]} "
      f"booking fire={booking_b[0]} price={booking_b[1]:.1f} "
      f"land={land_b[1]:.1f}")
leak = sim._leak_kg(ship, booking_b[1])
leak_l = sim._leak_kg(ship, land_b[1])
bus_short = ship.bus_reserve_shortage_kg(
    booking_b[0], theta, booking_b[1], leak, land_b[1], leak_l, 0.0
)
print(f"bus shortage: {bus_short:.1f}")
r2 = sim.travel_to_planet(ship.id, MARS)
print(f"travel: {r2} state={ship.state} last_result={ship.last_result}")
if r2:
    # the white-box arrival + the second booking (the only priced row?)
    ship.state = "ORBITING"
    ship.planet_id = MARS
    sim.tick = ship.arrival_tick if ship.arrival_tick else sim.tick
    print("rows at mars (real basis):")
    for p2c in sim._hop_candidates(ship):
        t2 = sim.planet(p2c["planet_id"])
        l2 = _menu_land_ticket(sim, ship, t2)
        if l2 is None:
            continue
        b2c = ship.book_cluster_burn(
            ship.dry_kg + ship.hold_kg + ship.fuel_kg, p2c["dv_ms"], theta
        )
        if b2c is None:
            continue
        print(f"  {p2c['planet_id']}: price={(b2c[1] + l2[1]):.1f} "
              f"window_y={p2c['total_s'] / 3.156e7:.3f}")

# ------------------------------------------------- D) which rows price
hdr("D) the D-1 scene at eps-eri-p3: the rows under the real basis")
os.environ["VON_SOLAR_LEGACY"] = "1"
os.environ["VON_SOLAR_LEGACY_FROM_CONFTEST"] = "1"
sim = SimState.create(SEED)
ship = _designed(
    sim, "D-1", ("LH2", "storable"), star=EPS, planet=EPS_P3, blocks=2,
)
theta = sim._burn_throttle(ship, None)
print(f"pool={ship.fuel_kg:.1f}")
for p2c in sim._hop_candidates(ship):
    t2 = sim.planet(p2c["planet_id"])
    l2 = _menu_land_ticket(sim, ship, t2)
    b2c = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, p2c["dv_ms"], theta
    )
    tag = "" if (l2 and b2c) else "  (land=None)" if l2 is None else (
        "  (booking=None)"
    )
    print(f"  {p2c['planet_id']}: land={'ok' if l2 else None} "
          f"booking={'ok' if b2c else None} "
          f"price={(b2c[1] + l2[1]) if (l2 and b2c) else '-'} "
          f"window_y={p2c['total_s'] / 3.156e7:.2f}{tag}")
    if l2 is None and b2c is not None:
        print("      (the row prices but cannot land: land_ok=False "
              "-- the menu still publishes it)")

# ------------------------------------------------- A consumers on p1
hdr("A2) the natural cascade consumers on the p1 row (the real basis)")
sim = SimState.create(SEED)
ship = _designed(
    sim, "A-1", ("LH2", "storable"), star=EPS, planet=EPS_P2,
    blocks=1, state="LANDED",
)
theta = sim._burn_throttle(ship, None)
parts = next(
    p for p in sim._hop_candidates(ship) if p["planet_id"] == "eps-eri-p1"
)
tgt = sim.planet("eps-eri-p1")
booking = ship.book_cluster_burn(
    ship.dry_kg + ship.hold_kg + ship.fuel_kg, parts["dv_ms"], theta
)
print(f"p1 row: fire={booking[0]} price={booking[1]:.1f} "
      f"dv={parts['dv_ms']:.1f} window_y={parts['total_s'] / 3.156e7:.2f}")
land = _menu_land_ticket(sim, ship, tgt)
q = sim._hop_transit_drift(ship, parts, tgt, booking[1], theta)
print(f"land={land[1]:.1f} drift={q[1]:.1f} deaths={q[4][0]}")
# the legacy quote (constant supply, no cascade) -- should stay 0.0
import vnp_sim.engineering.cryo as cryo_mod  # noqa: E402
from vnp_sim.engineering import bus_thermal  # noqa: E402
from vnp_sim.engineering.production import (  # noqa: E402
    reactor_supply_w,
)

dep = sim._ship_planet(ship)
lum = sim.stars[dep.star_id].luminosity_solar
mean_flux = cryo_mod.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
_legacy = cryo_mod.transit_debits_at_flux(
    ship, parts["total_s"], mean_flux, reactor_supply_w(ship),
    bus_k=bus_thermal.bus_k_for(ship, mean_flux),
)
print(f"legacy quote (constant supply): {sum(kg for _j, _w, _k, kg in _legacy[0]):.1f}")
# the two-segment hand form
node = bus_thermal.bus_node(ship, mean_flux)
seg0, _d0 = cryo_mod.drift_debits_after_zbo(
    ship, mean_flux, reactor_supply_w(ship),
    bus_thermal.bus_k_for(ship, mean_flux),
)
seg1, _d1 = cryo_mod.drift_debits_after_zbo(
    ship, mean_flux, 0.0, node.t_natural_k,
)
hand_tail = sum(r for _j, _w, _k, r in seg1) * (parts["total_s"] - _THR)
print(f"seg0={sum(r for _j, _w, _k, r in seg0):.6f} "
      f"hand_tail={hand_tail:.1f} vs quote={q[1]:.1f}")
# the consumers
menu = sim.reachable_targets(ship)
row = next((r for r in menu if r["planet_id"] == "eps-eri-p1"), None)
print(f"menu row p1: {row['transit_drift_kg'] if row else 'ABSENT'} "
      f"deaths={row.get('block_deaths_n') if row else '-'} "
      f"affordable={row['affordable'] if row else '-'}")
verdict = sim._orbit_strand_state(ship)
print(f"predicate: hop_drift={verdict['hop_drift_kg']} "
      f"hop_min={verdict['hop_min_kg']}")
plan = sim._bot_observation(ship)["ship"].get("launch_plan")
print(f"plan: drift={plan.get('transit_drift_kg') if plan else '-'} "
      f"deaths={plan.get('transit_block_deaths_n') if plan else '-'}")
