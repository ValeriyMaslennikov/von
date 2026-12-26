"""N54 probe, part 4: the MIN-1 repair matrix -- keep the seed-42 legacy
worlds, grow the gate stacks' ION share to (0.75, 0.25) (the 9fa167b
cluster_burn_unification (d)/(e) precedent: "the design grows the ION tank
share ... and the row books on the cruise alone (fire == (0,))").

The question matrix, every cell measured on the real kernel:

  M1  (e)-menu/strand: craft A (drain 75k, hold 50k) at sol-p1,
      (0.75, 0.25) frac 3.0 -- the p2 menu row (fuel, land_ok,
      affordable/menu_gated), the strand verdict (can_hop False overhot,
      hop_min not None, can_land True, can_refine True, stranded False);
  M2  (d)-green anchors: the 3-module cluster, the 174 t hull (frac 3.0
      and 4.0), the throttled sol-p2 craft, the mixed (0.25, 0.75)
      deploy/recall at sol-p1;
  M3  (f)-gate-off: BUS off -- the (e) craft flies p1->p2, can_hop True;
  M4  (e)-strand craft B (all-electric) at sol-p1: can_land False;
  M5  the booking physics traces + the p1/p2 landing tickets;
  M6  the (a) ASCENT_BURN deltas (the V-19 real-stack propagation).
"""

from __future__ import annotations

import os

os.environ.setdefault("VON_SOLAR_LEGACY", "1")
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEXT", "1")

import vnp_sim.engineering.bus_thermal as bt
import vnp_sim.engineering.cryo as cryo
from vnp_sim.core.si import DECIDE_EVERY_TICKS, SIGMA
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 42
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"
P1 = "sol-p1"
P2 = "sol-p2"


def _designed(sim, sid, kinds, *, fams, planet, engines=2, dry=100_000.0,
              fuel_frac=3.0, shares=None):
    n = len(kinds)
    genome = Genome(
        engine_name=fams[0], stages=n, dry_kg=dry, rover_count=2,
        fuel_frac=fuel_frac, hold_frac=1.0, engines=engines,
        stage_engines=tuple(fams), stage_fuel_frac=tuple(shares or (1.0 / n,) * n),
        stage_tank_kinds=tuple(kinds), reactor_blocks=0, traits=dict(TRAITS),
    )
    sim.spawn_ship(sid, "sol", planet, is_bot=False, genome=genome)
    ship = sim.sims_ship if False else sim.ships[sid]
    ship.state = "ORBITING"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def gate_stack(sim, sid, *, engines=4, dry=120_000.0, planet=P1,
               fams=(ION, NTP), fuel_frac=3.0, shares=(0.75, 0.25),
               drain_kg=0.0, hold_kg=0.0):
    s = _designed(sim, sid, ("storable", "storable"), fams=fams,
                  planet=planet, engines=engines, dry=dry,
                  fuel_frac=fuel_frac, shares=shares)
    if drain_kg > 0.0:
        for st in s.stage_structs:
            st.propellant_kg = st.propellant_cap_kg - drain_kg
        s._sync_fuel_from_stocks()
    if hold_kg > 0.0:
        s.hold_kg = hold_kg
        from vnp_sim.engineering.production import ensure_stocks
        ensure_stocks(s)
    sim.drain_events()
    return s


def win_t(ship, theta, modules):
    scale = max(0.0, ship.dry_kg - 2 * 6000.0) / (120_000.0 - 2 * 6000.0)
    area = 100.0 * scale
    heat = (600.0 + 77_000.0 * 0.35) * scale + modules * 28_785.0 * max(0.0, min(1.0, theta))
    return (heat / (2.0 * 0.92 * SIGMA * area)) ** 0.25


def verdict(sim, s, tag):
    v = sim._orbit_strand_state(s)
    print(f"{tag}: " + str({k: v[k] for k in ("can_hop", "hop_min_kg",
                                               "can_land", "can_refine",
                                               "stranded")}))


print("--- M1: the (e)-menu/strand scene at sol-p1, (0.75,0.25) frac 3.0 ---")
sim = SimState.create(SEED)
sE = gate_stack(sim, "E-1", shares=(0.75, 0.25), fuel_frac=3.0,
                drain_kg=75_000.0, hold_kg=50_000.0)
rows = sim.reachable_targets(sE)
print(f"rows: {len(rows)}")
for r in rows:
    print(f"  {r['planet_id']:8s} fuel={r.get('fuel_kg')} "
          f"land_ok={r.get('land_ok')} affordable={r.get('affordable')}")
verdict(sim, sE, "E-1 verdict")
# the frac 4.0 twin (in case the row needs the bigger ion tank)
sim1b = SimState.create(SEED)
sEb = gate_stack(sim1b, "E-1b", shares=(0.75, 0.25), fuel_frac=4.0,
                 drain_kg=75_000.0, hold_kg=50_000.0)
rowsb = sim1b.reachable_targets(sEb)
print(f"frac4.0 rows: {len(rows)} -> {len(rowsb)}")
for r in rowsb:
    print(f"  {r['planet_id']:8s} fuel={r.get('fuel_kg')} "
          f"land_ok={r.get('land_ok')} affordable={r.get('affordable')}")
verdict(sim1b, sEb, "E-1b verdict")

print("\n--- M2: the d-green anchor ladder ---")
# 3-module cluster (0.75,0.25) frac 3.0 -> p2
sim3 = SimState.create(SEED)
s3 = gate_stack(sim3, "D-G3", engines=3)
print(f"3mod win(theta1)={win_t(s3, 1.0, 3):.2f}K "
      f"canon(323.2): {abs(win_t(s3, 1.0, 3) - 323.2) <= 0.3}")
ok3 = sim3.travel_to_planet("D-G3", P2)
print(f"3mod p1->p2 travel={ok3} last={s3.last_result}")
# 174 t hull (0.75,0.25) frac 3.0 and 4.0 -> p2
for frac in (3.0, 4.0):
    sim15 = SimState.create(SEED)
    s15 = gate_stack(sim15, f"D-G15-{frac}", dry=174_000.0, fuel_frac=frac)
    ok15 = sim15.travel_to_planet(f"D-G15-{frac}", P2)
    print(f"174t frac{frac} p1->p2 travel={ok15} last={s15.last_result} "
          f"win={win_t(s15, 1.0, 4):.2f}K canon(316.2): "
          f"{abs(win_t(s15, 1.0, 4) - 316.2) <= 0.3}")
# the throttled anchor at p2 (0.75,0.25) -> p1
sim2 = SimState.create(SEED)
s2e = gate_stack(sim2, "D-G2", planet=P2)
th2 = sim2._burn_throttle(s2e, None)
print(f"p2 theta={th2:.4f} win={win_t(s2e, th2, 4):.2f}K "
      f"canon(300.5): {abs(win_t(s2e, th2, 4) - 300.5) <= 0.3} "
      f"throttle_rel(0.5, 5%): {abs(th2 - 0.5) / 0.5 <= 0.05}")
ok2 = sim2.travel_to_planet("D-G2", P1)
print(f"throttled p2->p1 travel={ok2} last={s2e.last_result}")
# the mixed craft (0.25,0.75) deploy/recall at p1
simm = SimState.create(SEED)
sm = gate_stack(simm, "D-GM", shares=(0.25, 0.75))
dep = simm.deploy("D-GM")
rec = simm.recall("D-GM") if dep else None
print(f"mixed (0.25,0.75) deploy={dep} recall={rec} last={sm.last_result}")
# ...and the ion-dominant twin (does IT also land at p1?)
simm2 = SimState.create(SEED)
sm2 = gate_stack(simm2, "D-GM2", shares=(0.75, 0.25))
dep2 = simm2.deploy("D-GM2")
rec2 = simm2.recall("D-GM2") if dep2 else None
print(f"mixed (0.75,0.25) deploy={dep2} recall={rec2} last={sm2.last_result}")

print("\n--- M3: the f-gate-off hatch ---")
saved = bt.BUS_THERM
bt.BUS_THERM = False
try:
    sim4 = SimState.create(SEED)
    sF = gate_stack(sim4, "F-4", drain_kg=75_000.0, hold_kg=50_000.0)
    view = sF.to_view(sim4.tick, sim4)
    keys = [k for k in ("bus_temp_c", "bus_hot", "bus_heat_w") if k in view]
    okF = sim4.travel_to_planet("F-4", P2)
    vF = sim4._orbit_strand_state(sF)
    print(f"gate off: keys={keys} travel={okF} can_hop={vF['can_hop']}")
finally:
    bt.BUS_THERM = saved

print("\n--- M4: the all-electric strand verdict at p1 ---")
sim5 = SimState.create(SEED)
sB = gate_stack(sim5, "E-3", fams=(ION, ION))
verdict(sim5, sB, "B (ION,ION)")

print("\n--- M5: the booking physics traces ---")
sim6 = SimState.create(SEED)
s6 = gate_stack(sim6, "S5", drain_kg=75_000.0, hold_kg=50_000.0)
cand = next(c for c in sim6._hop_candidates(s6) if c["planet_id"] == P2)
theta = sim6._burn_throttle(s6, None)
b = s6.book_cluster_burn(cand["ignition_kg"], cand["dv_ms"], theta)
print(f"p1->p2: dv={cand['dv_ms']} theta={theta} "
      f"ignition={cand['ignition_kg']:.1f} fire={b[0]} fuel={b[1]:.1f} "
      f"ue_eff={b[2]} thrust={b[3]:.2f}")
print(f"caps={[round(st.propellant_cap_kg, 1) for st in s6.stage_structs]}")
print(f"flows={[round(f, 6) for f in s6.cluster_flow_shares(s6.burn_set_stages(None), theta)]}")
flows_full = s6.cluster_flow_shares((0, 1), theta)
print(f"full-set flows (ion, NTP): {[round(f, 6) for f in flows_full]}")
print(f"full-set ue_mix={s6.set_ue_eff_ms((0, 1), theta)}")

print("\n--- M6: the (a) ASCENT_BURN deltas ---")


def a_scene():
    s2 = SimState.create(SEED)
    s2.spawn_ship("A-U2", "sol", P1, is_bot=False)
    ship = s2.ships["A-U2"]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    s2.drain_events()
    assert s2.deploy(ship.id) is True
    s2.step(DECIDE_EVERY_TICKS)
    assert s2.recall(ship.id) is True
    return ship, s2.drain_events()


saved_c = cryo.CRYO
try:
    cryo.CRYO = True
    ship_on, evs_on = a_scene()
    cryo.CRYO = False
    ship_off, evs_off = a_scene()
finally:
    cryo.CRYO = saved_c

asc_on = next(e for e in evs_on if e.get("event") == "ASCENT_BURN")
asc_off = next(e for e in evs_off if e.get("event") == "ASCENT_BURN")
tr_on = next(e for e in evs_on if e.get("event") == "ROVER_FUEL_TRANSFERRED")
tr_off = next(e for e in evs_off if e.get("event") == "ROVER_FUEL_TRANSFERRED")
print(f"pump-back on={tr_on['fuel_kg']} off={tr_off['fuel_kg']}")
print(f"ascent on={asc_on['fuel_spent_kg']} off={asc_off['fuel_spent_kg']} "
      f"delta={round(asc_off['fuel_spent_kg'] - asc_on['fuel_spent_kg'], 6)}")
print(f"ascent fields: dv={asc_on['dv_kms']}/{asc_off['dv_kms']} "
      f"leak={asc_on['leaked_kg']}/{asc_off['leaked_kg']} "
      f"tick={asc_on['tick']}/{asc_off['tick']}")
rest_on = [e for e in evs_on if e.get("event") not in
           ("ROVER_FUEL_TRANSFERRED", "ASCENT_BURN")]
rest_off = [e for e in evs_off if e.get("event") not in
            ("ROVER_FUEL_TRANSFERRED", "ASCENT_BURN")]
print(f"other events identical: {rest_on == rest_off}")
print(f"final fuel on={ship_on.fuel_kg} off={ship_off.fuel_kg}")
print("probe done", flush=True)
