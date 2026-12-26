"""N54 probe, part 3: the residual verdicts before the edit.

  R1  the (e)-strand craft B (all-electric (ION, ION)) at sol-mercury:
      can_land must read False (the bus stage's own overhot branch);
  R2  the (f)-gate-off ship2 (drain/hold craft, BUS off): can_hop True;
  R3  the seed-42 legacy (0.75, 0.25) transit-books-but-does-it-FLY twin
      (the honest correction of the ledger's "NO configuration" claim):
      with the bus gate OFF, does the mercury-less legacy route
      sol-p1->sol-p2 fully travel (transit + landing reserve) or refuse?
  R4  the (a) scene at sol-p1: the exact ASCENT_BURN deltas to pin.
"""

from __future__ import annotations

import os

os.environ.pop("VON_SOLAR_LEGACY", None)
os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEXT", None)

import vnp_sim.engineering.bus_thermal as bt
import vnp_sim.engineering.cryo as cryo
from vnp_sim.core.si import DECIDE_EVERY_TICKS
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 42
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"


def _designed(sim, sid, kinds, *, fams, star, planet, engines=2,
              dry=100_000.0, fuel_frac=3.0, shares=None):
    n = len(kinds)
    genome = Genome(
        engine_name=fams[0], stages=n, dry_kg=dry, rover_count=2,
        fuel_frac=fuel_frac, hold_frac=1.0, engines=engines,
        stage_engines=tuple(fams), stage_fuel_frac=tuple(shares or (1.0 / n,) * n),
        stage_tank_kinds=tuple(kinds), reactor_blocks=0, traits=dict(TRAITS),
    )
    sim.spawn_ship(sid, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[sid]
    ship.state = "ORBITING"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def gate_stack(sim, sid, *, engines=4, dry=120_000.0, star="sol",
               planet="sol-mercury", fams=(ION, NTP), fuel_frac=3.0,
               shares=(0.5, 0.5), drain_kg=0.0, hold_kg=0.0):
    s = _designed(sim, sid, ("storable", "storable"), fams=fams, star=star,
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


print("--- R1: the all-electric strand verdict at sol-mercury ---")
sim = SimState.create(SEED)
sB = gate_stack(sim, "E-3", fams=(ION, ION))
v = sim._orbit_strand_state(sB)
print({k: v[k] for k in ("can_hop", "hop_min_kg", "can_land", "can_refine",
                         "stranded")})

print("\n--- R2: the gate-off can_hop verdict (drain/hold craft) ---")
saved = bt.BUS_THERM
bt.BUS_THERM = False
try:
    sim2 = SimState.create(SEED)
    sF = gate_stack(sim2, "F-5", fuel_frac=4.0, drain_kg=75_000.0,
                    hold_kg=50_000.0)
    v2 = sim2._orbit_strand_state(sF)
    print({k: v2[k] for k in ("can_hop", "hop_min_kg", "can_land",
                              "can_refine", "stranded")})
finally:
    bt.BUS_THERM = saved

print("\n--- R3: seed-42 legacy (0.75, 0.25) -- the ledger correction twin ---")
os.environ["VON_SOLAR_LEGACY"] = "1"
saved2 = bt.BUS_THERM
bt.BUS_THERM = False  # the gate would refuse first; we want the fuel verdict
try:
    sim3 = SimState.create(SEED)
    sL = gate_stack(sim3, "L-x", star="sol", planet="sol-p1",
                    shares=(0.75, 0.25), fuel_frac=3.0)
    ok = sim3.travel_to_planet("L-x", "sol-p2")
    print(f"(0.75,0.25) frac3.0 legacy sol-p1->sol-p2: travel={ok} "
          f"last={sL.last_result}")
    sim4 = SimState.create(SEED)
    sL2 = gate_stack(sim4, "L-y", star="sol", planet="sol-p1",
                     shares=(0.75, 0.25), fuel_frac=4.5)
    ok2 = sim4.travel_to_planet("L-y", "sol-p2")
    print(f"(0.75,0.25) frac4.5 legacy sol-p1->sol-p2: travel={ok2} "
          f"last={sL2.last_result}")
    rows = sim4.reachable_targets(sL2)
    print("frac4.5 rows:", [(r["planet_id"], round(r["fuel_kg"], 1),
                             r["land_ok"]) for r in rows])
finally:
    bt.BUS_THERM = saved2
os.environ.pop("VON_SOLAR_LEGACY", None)

print("\n--- R4: the (a) ASCENT_BURN deltas at sol-p1 (legacy) ---")


def a_scene():
    s2 = SimState.create(SEED)
    s2.spawn_ship("A-U2", "sol", "sol-p1", is_bot=False)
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
print(f"pump-back: on={tr_on['fuel_kg']} off={tr_off['fuel_kg']} "
      f"delta={tr_off['fuel_kg'] - tr_on['fuel_kg']}")
print(f"ascent fuel_spent: on={asc_on['fuel_spent_kg']} "
      f"off={asc_off['fuel_spent_kg']} "
      f"delta={round(asc_off['fuel_spent_kg'] - asc_on['fuel_spent_kg'], 6)}")
other_eq = (asc_on["dv_kms"] == asc_off["dv_kms"]
            and asc_on["leaked_kg"] == asc_off["leaked_kg"]
            and asc_on["tick"] == asc_off["tick"])
print(f"ascent other fields equal: {other_eq}")
rest_on = [e for e in evs_on if e.get("event") not in
           ("ROVER_FUEL_TRANSFERRED", "ASCENT_BURN")]
rest_off = [e for e in evs_off if e.get("event") not in
            ("ROVER_FUEL_TRANSFERRED", "ASCENT_BURN")]
print(f"all other events byte-identical: {rest_on == rest_off}")
print(f"ship fuel after: on={ship_on.fuel_kg} off={ship_off.fuel_kg}")
print("probe done", flush=True)
