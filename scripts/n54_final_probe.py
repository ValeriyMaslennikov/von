"""N54 probe, part 5 (final): the last two cells before the edit.

  F1  the throttled anchor at sol-earth with the FAMILY-CONSISTENT layout
      (0.5, 0.5) frac 3.0 -> sol-ceres (measured before at (0.75, 0.25));
  F2  re-verify the exact fixture shapes I will pin: the 3-module
      (0.5,0.5) frac 3.0 mercury->ceres and the 174 t frac 4.0 twin,
      the (e)-craft (0.5,0.5) frac 4.0 drain/hold verdicts, the craft B
      (ION,ION) (0.25,0.75) verdict, and the (d)-travel craft A
      (0.25,0.75) refusal books.
"""

from __future__ import annotations

import os

os.environ.pop("VON_SOLAR_LEGACY", None)
os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEXT", None)

import vnp_sim.engineering.bus_thermal as bt
from vnp_sim.core.si import SIGMA
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 42
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"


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


def gate_stack(sim, sid, *, engines=4, dry=120_000.0, planet="sol-mercury",
               fams=(ION, NTP), fuel_frac=3.0, shares=(0.25, 0.75),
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


print("--- F1: the throttled anchor, family layout (0.5,0.5) frac 3.0 ---")
sim = SimState.create(SEED)
sT = gate_stack(sim, "D-G2", planet="sol-earth", shares=(0.5, 0.5))
th = sim._burn_throttle(sT, None)
print(f"earth theta={th:.4f} win={win_t(sT, th, 4):.2f}K under="
      f"{win_t(sT, th, 4) < bt.BUS_HOT_K}")
ok = sim.travel_to_planet("D-G2", "sol-ceres")
print(f"earth->ceres travel={ok} last={sT.last_result}")

print("\n--- F2: the exact pin shapes ---")
# 3-module (0.5,0.5) frac 3.0 mercury->ceres
sim3 = SimState.create(SEED)
s3 = gate_stack(sim3, "D-G3", engines=3, shares=(0.5, 0.5))
ok3 = sim3.travel_to_planet("D-G3", "sol-ceres")
print(f"3mod (0.5,0.5) mercury->ceres: {ok3} win(theta1,3)="
      f"{win_t(s3, 1.0, 3):.2f}")
# 174 t frac 4.0
sim15 = SimState.create(SEED)
s15 = gate_stack(sim15, "D-G15", dry=174_000.0, fuel_frac=4.0, shares=(0.5, 0.5))
ok15 = sim15.travel_to_planet("D-G15", "sol-ceres")
print(f"174t frac4.0 mercury->ceres: {ok15} win(theta1,4)="
      f"{win_t(s15, 1.0, 4):.2f} scale="
      f"{max(0.0, s15.dry_kg - 12_000) / 108_000}")
# the (e) craft (0.5,0.5) frac 4.0 drain/hold: menu + verdict
simE = SimState.create(SEED)
sE = gate_stack(simE, "E-1", shares=(0.5, 0.5), fuel_frac=4.0,
                drain_kg=75_000.0, hold_kg=50_000.0)
rows = simE.reachable_targets(sE)
row = next((r for r in rows if r["planet_id"] == "sol-ceres"), None)
print(f"e-menu rows={len(rows)} ceres row: fuel={row['fuel_kg'] if row else None} "
      f"land_ok={row['land_ok'] if row else None} "
      f"affordable={row['affordable'] if row else None}")
print(f"all affordable False: {all(r['affordable'] is False for r in rows)}")
v = simE._orbit_strand_state(sE)
print("e-verdict: " + str(
    {k: v[k] for k in
     ("can_hop", "hop_min_kg", "can_land", "can_refine", "stranded")}))
# craft B (ION,ION) (0.25,0.75) frac 3.0 verdict
simB = SimState.create(SEED)
sB = gate_stack(simB, "E-3", fams=(ION, ION))
vB = simB._orbit_strand_state(sB)
print(f"B verdict can_land={vB['can_land']}")
# the (d)-travel craft A (0.25,0.75) frac 3.0: the refusal books
simD = SimState.create(SEED)
sD = gate_stack(simD, "D-A")  # the default (0.25,0.75) frac 3.0
books_pre = (sD.fuel_kg, sD.state)
okD = simD.travel_to_planet("D-A", "sol-ceres")
print(f"craft A mercury->ceres travel={okD} last={sD.last_result} "
      f"books_untouched={books_pre == (sD.fuel_kg, sD.state)} "
      f"events={[(e.get('event'), e.get('reason')) for e in simD.drain_events()]}")
# the all-electric (ION,ION) refusals (the default layout)
simB2 = SimState.create(SEED)
sB2 = gate_stack(simB2, "D-B", fams=(ION, ION))
dep = simB2.deploy("D-B")
sB2.state = "LANDED"
rec = simB2.recall("D-B")
print(f"all-electric deploy={dep} last={sB2.last_result}; "
      f"recall={rec} last={sB2.last_result}")
print("probe done", flush=True)
