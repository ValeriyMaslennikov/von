"""N54 probe: the bus_consumers s2 ROUTE-BLOCK audit + the honest reseed scan.

Three questions, all measured on the REAL kernel (no painted numbers):

1. ROUTE-BLOCK VALIDATION (the N53 ledger claim): is the seed-42 legacy
   sol-p1 <-> sol-p2 route (dv 33,652 m/s) really beyond ANY tank layout of
   the (ION, NTP) storable gate stack under the V-19 flying book?  Sweep
   stage_fuel_frac shares x fuel_frac and print the booking verdicts.

2. THE (a) CROSS-CRYO EVENT DIFF: the N53 red test_s2_a -- what exactly
   differs between the two event streams beyond ROVER_FUEL_TRANSFERRED.

3. THE HONEST RESEED CANDIDATES:
   (3a) the REAL universe (real_env idiom): the theta ladder at
        mercury/venus/earth/ceres/mars + the window pins of the gate family
        (4-module 342 K / 3-module 323.2 K / 174 t hull 316.2 K -- all
        theta-1-invariant) + the throttled anchor candidates + the bookable
        routes (transit + landing + reserve) for the gate stack layouts;
   (3b) legacy seeds 2..400: print every sol system whose p1/p2 pair could
        host the theta-1/throttled ladder with a small intra dv.

Oracle discipline: the kernel's own calls only (book_cluster_burn,
_hop_candidates, travel_to_planet, reachable_targets, deploy, recall,
_burn_throttle, bus_node/burn_overhot); the hand window form is the test
file's own canon 16.7 oracle retyped here for cross-checking.
"""

from __future__ import annotations

import os

# the battery-default legacy universe, like conftest
os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEXT", "1")

from vnp_sim.core.si import DECIDE_EVERY_TICKS, SIGMA
from vnp_sim.engineering.bus_thermal import (
    burn_waste_w,
    bus_node,
)
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 42
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"
_ION_WASTE_W = 28_785.0
_BUS_EMISS = 0.92
_BUS_SINK_K = 2.7
_T_HOLD_K = 280.0


def _designed(sim, ship_id, kinds, *, fams=None, star, planet,
              engines=2, dry=100_000.0, fuel_frac=3.0, shares=None,
              reactor_blocks=0):
    n = len(kinds)
    fams = fams or (NTP,) * n
    genome = Genome(
        engine_name=fams[0], stages=n, dry_kg=dry, rover_count=2,
        fuel_frac=fuel_frac, hold_frac=1.0, engines=engines,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(shares or (1.0 / n,) * n),
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=reactor_blocks, traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def _gate_stack(sim, sid, *, engines=4, dry=120_000.0, star="sol",
                planet="sol-p1", fams=(ION, NTP), fuel_frac=3.0,
                shares=(0.25, 0.75), drain_kg=0.0, hold_kg=0.0):
    ship = _designed(sim, sid, ("storable", "storable"), fams=fams,
                     star=star, planet=planet, engines=engines, dry=dry,
                     fuel_frac=fuel_frac, shares=shares)
    if drain_kg > 0.0:
        for st in ship.stage_structs:
            st.propellant_kg = st.propellant_cap_kg - drain_kg
        ship._sync_fuel_from_stocks()
    if hold_kg > 0.0:
        ship.hold_kg = hold_kg
        from vnp_sim.engineering.production import ensure_stocks
        ensure_stocks(ship)
    sim.drain_events()
    return ship


def _win_t(ship, theta, modules, flux):
    """The test file's canon 16.7 hand window (cross-check oracle)."""
    scale = max(0.0, ship.dry_kg - 2 * 6000.0) / (120_000.0 - 2 * 6000.0)
    area = 100.0 * scale
    heat = (600.0 + 77_000.0 * 0.35) * scale + modules * _ION_WASTE_W * max(0.0, min(1.0, theta))
    return (heat / (2.0 * _BUS_EMISS * SIGMA * area)) ** 0.25


def _booking_trace(sim, ship, target_pid):
    """The full menu verdict for one candidate, kernel's own books."""
    sim.planet(ship.planet_id)
    sim.planet(target_pid)
    theta = sim._burn_throttle(ship, None)
    node = bus_node(ship, sim._chain_flux(ship),
                    live_draw_w=burn_waste_w(ship, None) * theta)
    cand = next((c for c in sim._hop_candidates(ship)
                 if c["planet_id"] == target_pid), None)
    if cand is None:
        return None
    b = ship.book_cluster_burn(cand["ignition_kg"], cand["dv_ms"], theta)
    return {
        "dv_ms": round(cand["dv_ms"], 1),
        "theta": round(theta, 4),
        "node_t_k": round(node.t_bus_k, 2),
        "overhot": node.overhot,
        "ignition_kg": round(cand["ignition_kg"], 1),
        "fire": None if b is None else b[0],
        "fuel_req": None if b is None else round(b[1], 1),
        "ue_eff": None if b is None else round(b[2], 1),
        "caps": [round(s.propellant_cap_kg, 1) for s in ship.stage_structs],
        "flows": [round(f * 100, 2) for f in ship.cluster_flow_shares(
            ship.burn_set_stages(None), theta)] if ship.stage_families else [],
    }


def section(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}", flush=True)


# ---------------------------------------------------------------------------
section("Q1: seed-42 legacy route-block validation (sweep)")

sim = SimState.create(SEED)
sol = sim.planets_by_star["sol"]
print("legacy sol:", [(p.id, round(p.a_au, 3), p.landable) for p in sol])
for share in ((0.25, 0.75), (0.5, 0.5), (0.75, 0.25), (0.4, 0.6)):
    for frac in (3.0, 4.0, 4.5):
        s = _gate_stack(sim, f"S-{share[0]}-{frac}", shares=share,
                        fuel_frac=frac)
        tr = _booking_trace(sim, s, "sol-p2")
        ok = sim.travel_to_planet(s.id, "sol-p2")
        print(f"shares={share} frac={frac}: dv={tr['dv_ms']} "
              f"fire={tr['fire']} fuel_req={tr['fuel_req']} "
              f"caps={tr['caps']} ue_eff={tr['ue_eff']} "
              f"travel={ok} last={s.last_result}")
        sim.remove_ship(s.id) if hasattr(sim, "remove_ship") else None
        # re-create fresh for the next config
        sim = SimState.create(SEED)

# ---------------------------------------------------------------------------
section("Q2: the (a) cross-cryo event diff (the N53 red)")


def _a_scene():
    s2 = SimState.create(SEED)
    ship = _gate_stack(s2, "A-U2", fams=(NTP, NTP), engines=2)
    # the uniform-idiom: actually mirror the test exactly (uniform ship)
    from vnp_sim.universe.sim import SimState as _S
    s2 = _S.create(SEED)
    # the test's _uniform: spawn the legacy uniform ship
    s2.spawn_ship("A-U2", "sol", "sol-p1", is_bot=False)
    ship = s2.ships["A-U2"]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    s2.drain_events()
    assert s2.deploy(ship.id) is True
    s2.step(DECIDE_EVERY_TICKS)
    assert s2.recall(ship.id) is True
    books = (ship.state, ship.fuel_kg, ship.hold_kg, ship.hops)
    return ship, books, s2.drain_events()


import vnp_sim.engineering.cryo as cryo  # noqa: E402

saved = cryo.CRYO
try:
    cryo.CRYO = True
    ship_on, books_on, evs_on = _a_scene()
    cryo.CRYO = False
    ship_off, books_off, evs_off = _a_scene()
finally:
    cryo.CRYO = saved

print("events ON :", [e.get("event") for e in evs_on])
print("events OFF:", [e.get("event") for e in evs_off])
for e_on, e_off in zip(evs_on, evs_off, strict=False):
    if e_on != e_off:
        print("\nDIFF:")
        print("  ON :", e_on)
        print("  OFF:", e_off)
tr_on = [e for e in evs_on if e.get("event") == "ROVER_FUEL_TRANSFERRED"]
tr_off = [e for e in evs_off if e.get("event") == "ROVER_FUEL_TRANSFERRED"]
print("\npump-back ON :", tr_on)
print("pump-back OFF:", tr_off)

# ---------------------------------------------------------------------------
section("Q3a: the REAL universe candidates (theta ladder + routes)")

for _env_flag in (None,):
    pass

os.environ.pop("VON_SOLAR_LEGACY", None)
os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEXT", None)

rsim = SimState.create(SEED)
print("real sol:", [(p.id, round(p.a_au, 3), p.landable) for p in
                    rsim.planets_by_star["sol"]])

WORLDS = ["sol-mercury", "sol-venus", "sol-earth", "sol-mars",
          "sol-ceres"]
print("\n-- the theta/window ladder per station (craft A, 4 ion modules) --")
for w in WORLDS:
    simr = SimState.create(SEED)
    sA = _gate_stack(simr, "LA", planet=w)
    th = simr._burn_throttle(sA, None)
    node = bus_node(sA, simr._chain_flux(sA),
                    live_draw_w=burn_waste_w(sA, None) * th)
    hand = _win_t(sA, th, 4, simr._chain_flux(sA))
    s3 = _gate_stack(simr, "L3", engines=3, planet=w)
    th3 = simr._burn_throttle(sA, None)
    s15 = _gate_stack(simr, "L15", dry=174_000.0, planet=w)
    hand15 = _win_t(s15, 1.0, 4, simr._chain_flux(s15))
    print(f"{w:14s} theta={th:6.3f} node={node.t_bus_k:7.2f}K "
          f"hand={hand:7.2f}K overhot={node.overhot!s:5s} "
          f"| 3mod@th1={_win_t(s3, 1.0, 3, 0):7.2f}K "
          f"174t@th1={hand15:7.2f}K")

print("\n-- routes from the overhot stations (theta-1 family) --")
for station in ("sol-mercury", "sol-venus"):
    for target in ("sol-venus", "sol-earth", "sol-ceres"):
        for share, frac in (((0.25, 0.75), 3.0), ((0.5, 0.5), 3.0),
                            ((0.75, 0.25), 3.0), ((0.75, 0.25), 4.5)):
            simr = SimState.create(SEED)
            sH = _gate_stack(simr, "LH", planet=station, shares=share,
                             fuel_frac=frac)
            tr = _booking_trace(simr, sH, target)
            ok = simr.travel_to_planet(sH.id, target)
            print(f"{station}->{target} shares={share} frac={frac}: "
                  f"dv={tr['dv_ms']:>8} theta={tr['theta']} "
                  f"node={tr['node_t_k']}K oh={tr['overhot']!s:5s} "
                  f"fire={tr['fire']} fuel={tr['fuel_req']} "
                  f"caps={tr['caps']} travel={ok} last={sH.last_result}")

print("\n-- the throttled anchor candidates (small station theta<0.877) --")
for station in ("sol-earth", "sol-mars", "sol-ceres"):
    for target in ("sol-venus", "sol-ceres", "sol-earth", "sol-mars"):
        if station == target:
            continue
        simr = SimState.create(SEED)
        sT = _gate_stack(simr, "LT", planet=station, shares=(0.75, 0.25))
        tr = _booking_trace(simr, sT, target)
        ok = simr.travel_to_planet(sT.id, target)
        print(f"{station}->{target}: dv={tr['dv_ms']:>8} "
              f"theta={tr['theta']} node={tr['node_t_k']}K "
              f"oh={tr['overhot']!s:5s} fire={tr['fire']} "
              f"fuel={tr['fuel_req']} travel={ok} last={sT.last_result}")

print("\n-- the mixed craft deploy/recall ladder (cold bus stage) --")
for w in WORLDS:
    for share, frac in (((0.25, 0.75), 3.0), ((0.75, 0.25), 3.0)):
        simr = SimState.create(SEED)
        sD = _gate_stack(simr, "LD", planet=w, shares=share, fuel_frac=frac)
        dep = simr.deploy(sD.id)
        rec = simr.recall(sD.id) if dep else None
        print(f"{w:14s} shares={share} frac={frac}: deploy={dep} "
              f"recall={rec} last={sD.last_result}")

# ---------------------------------------------------------------------------
section("Q3b: legacy seed scan (sol pairs fit for the gate family)")

good = []
for seed in range(2, 400):
    os.environ["VON_SOLAR_LEGACY"] = "1"
    try:
        s2 = SimState.create(seed)
    except Exception:
        continue
    sol2 = s2.planets_by_star.get("sol", ())
    if len(sol2) < 2:
        continue
    a1 = sol2[0].a_au
    a2 = sol2[1].a_au
    if a1 <= 0.888 and 0.95 <= a2 <= 4.0:
        good.append((seed, [(p.id, round(p.a_au, 3), p.landable)
                            for p in sol2]))
    if len(good) >= 12:
        break
os.environ.pop("VON_SOLAR_LEGACY", None)
for g in good:
    print(g)
print("scan done", flush=True)
