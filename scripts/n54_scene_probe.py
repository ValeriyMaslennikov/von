"""N54 probe, part 2: the REAL-universe gate scene matrix.

Measures EVERY moved scene's numbers on the real kernel before any pin
edit (the N51-A2 discipline: measure BEFORE pinning):

  S1  the overhot refusal scenes at sol-mercury (theta guard 1.0, the
      342 K window, the refusal BEFORE fuel pricing, the all-electric
      deploy/recall refusals);
  S2  the d-green anchor ladder: 3-module -> ceres, 174 t hull -> ceres,
      the throttled earth -> ceres, the mixed deploy/recall at mercury;
  S3  the e-menu scene: craft A (drain/hold) at mercury, the menu rows
      (fuel, land_ok, affordable, menu_gated), the strand verdict fields;
  S4  the f-gate-off twin: BUS off, the overhot craft flies mercury->ceres;
  S5  booking physics traces: fire sets, ue_eff, flow shares, caps, prices.

The real universe comes from clearing VON_SOLAR_LEGACY (the file's own
real_env idiom).  The bus gate is toggled through the module attribute
(the tests' own _set_bus_gate helper idiom).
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
              fuel_frac=3.0, shares=None, blocks=0):
    n = len(kinds)
    genome = Genome(
        engine_name=fams[0], stages=n, dry_kg=dry, rover_count=2,
        fuel_frac=fuel_frac, hold_frac=1.0, engines=engines,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(shares or (1.0 / n,) * n),
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=blocks, traits=dict(TRAITS),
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
               fams=(ION, NTP), fuel_frac=3.0, shares=(0.5, 0.5),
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


def win_t(ship, theta, modules, held_280=False):
    scale = max(0.0, ship.dry_kg - 2 * 6000.0) / (120_000.0 - 2 * 6000.0)
    area = 100.0 * scale
    heat = (600.0 + 77_000.0 * 0.35) * scale + modules * 28_785.0 * max(0.0, min(1.0, theta))
    t = (heat / (2.0 * 0.92 * SIGMA * area)) ** 0.25
    return max(t, 280.0) if held_280 else t


def scene(tag, fn):
    print(f"\n--- {tag} ---")
    fn()


# ------------------------------------------------------------------ S1
def s1():
    sim = SimState.create(SEED)
    sA = gate_stack(sim, "D-A", engines=4)
    th = sim._burn_throttle(sA, None)
    node = bt.bus_node(sA, sim._chain_flux(sA),
                       live_draw_w=bt.burn_waste_w(sA, None) * th)
    print(f"mercury theta={th} guard(==1.0): {th == 1.0}")
    print(f"4-module window: node={node.t_bus_k:.2f}K hand={win_t(sA, th, 4):.2f}K "
          f"overhot={node.overhot} canon(342.0 +-0.3): "
          f"{abs(win_t(sA, th, 4) - 342.0) <= 0.3}")
    b_pre = (sA.fuel_kg, sA.state)
    ok = sim.travel_to_planet("D-A", "sol-ceres")
    print(f"travel mercury->ceres: {ok} last={sA.last_result} "
          f"books_untouched={b_pre == (sA.fuel_kg, sA.state)}")
    evs = sim.drain_events()
    print("events:", [(e.get('event'), e.get('reason')) for e in evs])
    # the all-electric twin
    sim2 = SimState.create(SEED)
    sB = gate_stack(sim2, "D-B", fams=(ION, ION))
    th_b = sim2._burn_throttle(sB, sB.bus_stage_index)
    print(f"all-electric bus theta={th_b}")
    dep = sim2.deploy("D-B")
    print(f"deploy={dep} last={sB.last_result}")
    sB.state = "LANDED"
    rec = sim2.recall("D-B")
    print(f"recall={rec} last={sB.last_result}")
    evs = sim2.drain_events()
    print("events:", [(e.get('event'), e.get('reason')) for e in evs])


scene("S1: the overhot refusal scenes at sol-mercury", s1)


# ------------------------------------------------------------------ S2
def s2():
    # the 3-module cluster flies mercury->ceres (0.5,0.5) frac 3.0
    sim3 = SimState.create(SEED)
    s3 = gate_stack(sim3, "D-G3", engines=3)
    th3 = sim3._burn_throttle(s3, None)
    print(f"3mod theta={th3} win={win_t(s3, th3, 3):.2f}K "
          f"canon(323.2 +-0.3): {abs(win_t(s3, th3, 3) - 323.2) <= 0.3} "
          f"under_bar={win_t(s3, th3, 3) < bt.BUS_HOT_K}")
    ok3 = sim3.travel_to_planet("D-G3", "sol-ceres")
    print(f"3mod travel mercury->ceres: {ok3} last={s3.last_result}")
    # the 174 t hull flies (node scale 1.5) at frac 4.0
    sim15 = SimState.create(SEED)
    s15 = gate_stack(sim15, "D-G15", dry=174_000.0, fuel_frac=4.0)
    scale15 = max(0.0, s15.dry_kg - 12_000.0) / 108_000.0
    t15 = win_t(s15, 1.0, 4)
    print(f"174t scale={scale15} (==1.5: {scale15 == 1.5}) "
          f"win={t15:.2f}K canon(316.2 +-0.3): {abs(t15 - 316.2) <= 0.3}")
    ok15 = sim15.travel_to_planet("D-G15", "sol-ceres")
    print(f"174t travel mercury->ceres frac4.0: {ok15} last={s15.last_result}")
    # frac 3.0 comparison (the honest growth measure)
    sim15b = SimState.create(SEED)
    s15b = gate_stack(sim15b, "D-G15b", dry=174_000.0, fuel_frac=3.0)
    ok15b = sim15b.travel_to_planet("D-G15b", "sol-ceres")
    print(f"174t travel mercury->ceres frac3.0: {ok15b} last={s15b.last_result}")
    # the throttled anchor: earth -> ceres
    sim2 = SimState.create(SEED)
    s2e = gate_stack(sim2, "D-G2", planet="sol-earth", shares=(0.75, 0.25))
    th2 = sim2._burn_throttle(s2e, None)
    t2 = win_t(s2e, th2, 4)
    print(f"earth theta={th2:.4f} win={t2:.2f}K under_bar={t2 < bt.BUS_HOT_K} "
          f"old_canon(300.5): {abs(t2 - 300.5) <= 0.3}")
    ok2 = sim2.travel_to_planet("D-G2", "sol-ceres")
    print(f"throttled travel earth->ceres: {ok2} last={s2e.last_result}")
    # the mixed craft lands + ascends at mercury (0.25,0.75) frac 3.0
    simm = SimState.create(SEED)
    sm = gate_stack(simm, "D-GM", shares=(0.25, 0.75))
    dep = simm.deploy("D-GM")
    rec = simm.recall("D-GM") if dep else None
    print(f"mixed deploy={dep} recall={rec} last={sm.last_result} "
          f"state={sm.state}")


scene("S2: the d-green anchor ladder", s2)


# ------------------------------------------------------------------ S3
def s3():
    sim = SimState.create(SEED)
    sE = gate_stack(sim, "E-1", fuel_frac=4.0, drain_kg=75_000.0,
                    hold_kg=50_000.0)
    theta = sim._burn_throttle(sE, None)
    print(f"E-1 theta={theta} frac4.0 caps="
          f"{[round(st.propellant_cap_kg, 1) for st in sE.stage_structs]}")
    rows = sim.reachable_targets(sE)
    print(f"menu rows: {len(rows)}")
    for r in rows:
        print(f"  {r['planet_id']:14s} fuel={r.get('fuel_kg')} "
              f"land_ok={r.get('land_ok')} affordable={r.get('affordable')}")
    v = sim._orbit_strand_state(sE)
    print("strand verdict:", {k: v[k] for k in
          ("can_hop", "hop_min_kg", "can_land", "can_refine", "stranded")})
    # the frac 3.0 twin for comparison (does the ceres row survive?)
    sim3 = SimState.create(SEED)
    sE3 = gate_stack(sim3, "E-1b", fuel_frac=3.0, drain_kg=75_000.0,
                     hold_kg=50_000.0)
    rows3 = sim3.reachable_targets(sE3)
    print(f"frac3.0 rows: {len(rows3)}")
    for r in rows3:
        print(f"  {r['planet_id']:14s} fuel={r.get('fuel_kg')} "
              f"land_ok={r.get('land_ok')} affordable={r.get('affordable')}")
    v3 = sim3._orbit_strand_state(sE3)
    print("frac3.0 verdict:", {k: v3[k] for k in
          ("can_hop", "hop_min_kg", "can_land", "can_refine", "stranded")})


scene("S3: the e-menu + strand verdict scenes at mercury", s3)


# ------------------------------------------------------------------ S4
def s4():
    saved = bt.BUS_THERM
    try:
        bt.BUS_THERM = False
        sim = SimState.create(SEED)
        sF = gate_stack(sim, "F-4", fuel_frac=4.0, drain_kg=75_000.0,
                        hold_kg=50_000.0)
        view = sF.to_view(sim.tick, sim)
        keys = [k for k in ("bus_temp_c", "bus_hot", "bus_heat_w") if k in view]
        print(f"gate off: published keys on the electric stack: {keys}")
        ok = sim.travel_to_planet("F-4", "sol-ceres")
        print(f"gate off: mercury->ceres travel={ok} last={sF.last_result}")
        # the (0.5,0.5) frac 3.0 twin (no drain/hold -- the (d) craft)
        sim5 = SimState.create(SEED)
        sF5 = gate_stack(sim5, "F-5")
        ok5 = sim5.travel_to_planet("F-5", "sol-ceres")
        print(f"gate off: plain craft frac3.0 travel={ok5} "
              f"last={sF5.last_result}")
    finally:
        bt.BUS_THERM = saved


scene("S4: the f-gate-off differential hatch", s4)


# ------------------------------------------------------------------ S5
def s5():
    sim = SimState.create(SEED)
    s = gate_stack(sim, "S5", fuel_frac=4.0)
    for tgt in ("sol-venus", "sol-earth", "sol-mars", "sol-ceres"):
        cand = next(c for c in sim._hop_candidates(s)
                    if c["planet_id"] == tgt)
        theta = sim._burn_throttle(s, None)
        b = s.book_cluster_burn(cand["ignition_kg"], cand["dv_ms"], theta)
        print(f"mercury->{tgt}: dv={cand['dv_ms']:.1f} "
              f"fire={None if b is None else b[0]} "
              f"fuel={None if b is None else round(b[1], 1)} "
              f"ue_eff={None if b is None else round(b[2], 1)} "
              f"thrust={None if b is None else round(b[3], 2)}")
    flows = s.cluster_flow_shares(s.burn_set_stages(None),
                                  sim._burn_throttle(s, None))
    print(f"flow shares (ion, NTP): {[round(f, 4) for f in flows]}")
    caps = [round(st.propellant_cap_kg, 1) for st in s.stage_structs]
    print(f"caps frac4.0 (0.5,0.5): {caps}")


scene("S5: the booking physics traces", s5)

print("\nprobe done", flush=True)
