#!/usr/bin/env python3
"""N51 (V-19): the BEFORE-CODE numeric probe, v2 (methodology corrected).

v1's honest numbers were artifacts (a naive iteration of a DECREASING map --
oscillation; and the reserve fixed point used a burn form the gate never
flies). v2 prices every class with the kernel's OWN books:

- the legacy gate booking: book_cluster_burn(final, dv, theta) -- exactly
  what travel_to_planet charges today (the deficit fixed point included);
- the honest gate booking: the SAME deficit fixed point with the canon-23
  ignition forms (F1 for designed sets, F2 for uniform virtual staging),
  m0 = dry + hold + T -- replicated here from the propulsion primitives
  before the kernel change lands.

Usage: uv run python scripts/n51_v19_probe.py
"""
from __future__ import annotations

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.propulsion import (
    ignition_burn_kg,
    seq_burn_from_ignition,
    staged_burn_from_ignition,
    staged_fuel_for_dv_seq,
    surface_burn_ticket,
    surface_burn_ticket_seq,
)
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_DECIDE_ROUNDS = 4


def honest_cluster_booking(ship, m0: float, dv_ms: float, theta: float):
    """The canon-23 booking: the deficit fixed point with ignition forms.

    Uniform craft: F2 (the C3-3 virtual walk self-consistent in the riding
    tank). Designed craft: F1 (the atomic parallel burn, the V-18 doctrine,
    from the real m0 -- dropped stages' tanks keep riding as mass).
    Returns (fire, fuel_req, ue_eff) or None.
    """
    if not ship.stage_families:
        ue = ship.burn_ue_eff_ms(None, theta)
        n = ship._firing_stages_n()
        pool = staged_burn_from_ignition(m0, dv_ms, ue, n)
        return ((), pool, ue)
    fire = list(ship.burn_set_stages(None))
    for _ in range(len(fire) + 1):
        if not fire:
            return None
        shares = ship.cluster_flow_shares(tuple(fire), theta)
        if sum(shares) <= 0.0:
            return None
        ue = ship.set_ue_eff_ms(tuple(fire), theta)
        fuel_req = ignition_burn_kg(m0, dv_ms, ue)
        short = [
            j
            for j, w_j in zip(fire, shares, strict=True)
            if ship.stage_fuel_kg(j) + 1e-9 < fuel_req * w_j
        ]
        if not short:
            return (tuple(fire), fuel_req, ue)
        short_set = set(short)
        fire = [j for j in fire if j not in short_set]
    return None


def main() -> None:
    sim = SimState.create(seed=42)
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class()
    for _ in range(3):
        sim.spawn_bot_ship(Bot)
    founders = list(sim.ships.values())
    f0 = founders[0]
    # ---- the UNIFORM FOUNDER at spawn (probe-01, ORBITING, T=675,000) ----
    print(
        f"FOUNDER {f0.id} dry={f0.dry_kg:,.0f} hold={f0.hold_kg:,.0f} "
        f"fuel={f0.fuel_kg:,.1f} ue={f0.ue_ms:,.0f} "
        f"stages={f0._firing_stages_n()} designed={bool(f0.stage_families)}"
    )
    cands = sim._hop_candidates(f0)
    intra = [c for c in cands if not c["interstellar"]]
    c = intra[0]
    dv = c["dv_ms"]
    dh = f0.dry_kg + f0.hold_kg
    m0 = dh + f0.fuel_kg
    theta = sim._burn_throttle(f0, None)
    legacy = f0.book_cluster_burn(dh, dv, theta)
    honest = honest_cluster_booking(f0, m0, dv, theta)
    print(
        f"  HOP dv={dv:,.1f}  legacy={legacy[1]:,.1f}  "
        f"honest={honest[1]:,.1f}  "
        f"delta={100.0 * (honest[1] / legacy[1] - 1.0):+.1f}%  "
        f"tank={f0.fuel_kg:,.1f}"
    )
    # the landing reserve the hop must keep (the MINIMAL self-consistent
    # load -- the legacy load-form IS the honest minimum, canon 23.2)
    tgt = sim.planet(c["planet_id"])
    from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
    from vnp_sim.universe.propulsion import landing_dv_ms

    ue_l, thrust_l, stages_l = f0.surface_burn_params()
    v_l = low_orbit_speed_ms(tgt)
    g_l = surface_gravity_ms2(tgt)
    leg_land = surface_burn_ticket(
        dh, v_l, thrust_l, g_l, ue_l, stages_l, phase="landing"
    )
    print(
        f"  RESERVE(minimal, load-form) dv={leg_land[0]:,.1f} "
        f"pool={leg_land[1]:,.1f} leak={f0.tank_leak_frac:.4f}"
    )

    # ---- the DESIGNED CHILD (probe-01 at t~2600, LANDED) ----
    sim.step(200)
    sim.step(60 * 40)
    ship = list(sim.ships.values())[0]
    print(
        f"CHILD   {ship.id} dry={ship.dry_kg:,.0f} hold={ship.hold_kg:,.0f} "
        f"fuel={ship.fuel_kg:,.1f} designed={bool(ship.stage_families)} "
        f"stages={ship._firing_stages_n()}"
    )
    cands2 = sim._hop_candidates(ship)
    intra2 = [c for c in cands2 if not c["interstellar"]]
    c2 = intra2[0]
    dv2 = c2["dv_ms"]
    dh2 = ship.dry_kg + ship.hold_kg
    m02 = dh2 + ship.fuel_kg
    theta2 = sim._burn_throttle(ship, None)
    legacy2 = ship.book_cluster_burn(dh2, dv2, theta2)
    honest2 = honest_cluster_booking(ship, m02, dv2, theta2)
    print(
        f"  HOP dv={dv2:,.1f}  legacy={legacy2[1]:,.1f} "
        f"honest={honest2[1]:,.1f}  "
        f"delta={100.0 * (honest2[1] / legacy2[1] - 1.0):+.1f}%  "
        f"tank={ship.fuel_kg:,.1f}"
    )

    # ---- the LAUNCH the child would fly (the ASCEND gate's own basis) ----
    planet = sim._ship_planet(ship)
    from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2

    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    basis = ship.ascent_burn_basis()
    theta_a = sim._burn_throttle(ship, ship.bus_stage_index)
    if basis is not None:
        thrust_lift, j_lift, ue_seq, fracs = basis
        if theta_a < 1.0 and ship.stage_family_electric(j_lift):
            thrust_lift *= theta_a
        # legacy: the pool-loaded seq ticket from final = dry + hold
        legacy_launch = surface_burn_ticket_seq(
            dh2, v_orb, thrust_lift, g, ue_seq, fracs, phase="ascent"
        )
        # honest: the same ladder from the REAL ignition stack
        from vnp_sim.universe.propulsion import ascent_dv_ms

        dv_req = ascent_dv_ms(v_orb, m02, thrust_lift, g)
        honest_pool = seq_burn_from_ignition(
            m02, dv_req, ue_seq, fracs, (True,) * len(ue_seq)
        )
        print(
            f"  LAUNCH(seq) v_orb={v_orb:,.0f} m0={m02:,.1f} "
            f"legacy={legacy_launch[1] if legacy_launch else float('inf'):,.1f} "
            f"honest={honest_pool:,.1f} tank={ship.fuel_kg:,.1f}"
        )
    else:
        ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
        if theta_a < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
            thrust_sur *= theta_a
        legacy_launch = surface_burn_ticket(
            dh2, v_orb, thrust_sur, g, ue_sur, stages_sur, phase="ascent"
        )
        from vnp_sim.universe.propulsion import ascent_dv_ms, staged_burn_from_ignition as _sbi

        dv_req = ascent_dv_ms(v_orb, m02, thrust_sur, g)
        honest_pool = _sbi(m02, dv_req, ue_sur, stages_sur)
        print(
            f"  LAUNCH(non-seq) v_orb={v_orb:,.0f} m0={m02:,.1f} "
            f"legacy={legacy_launch[1] if legacy_launch else float('inf'):,.1f} "
            f"honest={honest_pool:,.1f} tank={ship.fuel_kg:,.1f} "
            f"dv_legacy={legacy_launch[0] if legacy_launch else float('inf'):,.1f} "
            f"dv_honest={dv_req:,.1f}"
        )
    # the landing the child could fly now (the DEPLOY gate basis, real tank)
    ue_s, thrust_s, stages_s = ship.surface_burn_params()
    from vnp_sim.universe.propulsion import landing_dv_ms as _ldv

    dv_land_now = _ldv(v_orb, m02, thrust_s, g)
    honest_land = staged_burn_from_ignition(m02, dv_land_now, ue_s, stages_s)
    leg_land_now = surface_burn_ticket(
        dh2, v_orb, thrust_s, g, ue_s, stages_s, phase="landing"
    )
    print(
        f"  LAND-now(real tank) legacy={leg_land_now[1]:,.1f} "
        f"honest={honest_land:,.1f} tank={ship.fuel_kg:,.1f}"
    )
    _ = staged_fuel_for_dv_seq  # reference check


if __name__ == "__main__":
    main()
