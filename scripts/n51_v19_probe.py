#!/usr/bin/env python3
"""N51 (V-19 contract): the BEFORE-CODE numeric probe.

Freezes the legacy-vs-honest ticket prices on ONE concrete witness-class
stack so the canon section 23 contract can carry exact numbers (the night-42
precedent: the 4.6x three-books demo). Read-only: prices tickets through the
CURRENT kernel expressions and through the to-be-frozen m0-ignition forms
side by side. No kernel state is modified.

Usage: uv run python scripts/n51_v19_probe.py
"""

from __future__ import annotations

import math
import os

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_DECIDE_ROUNDS = 4


def show(tag: str, **kw: float) -> None:
    parts = [f"{k}={v:,.1f}" for k, v in kw.items()]
    print(f"{tag:34s} " + "  ".join(parts))


def main() -> None:
    sim = SimState.create(seed=42)
    from vnp_sim.universe.bots import load_bot_class

    Bot = load_bot_class()
    for _ in range(3):
        sim.spawn_bot_ship(Bot)
    sim.step(200)
    sim.step(60 * 40)
    ships = list(sim.ships.values())
    ship = ships[0]
    planet = sim._ship_planet(ship)
    T = ship.fuel_kg
    print(
        f"ship={ship.id} state={ship.state} dry={ship.dry_kg:,.0f} "
        f"hold={ship.hold_kg:,.0f} fuel={T:,.1f} "
        f"ue={ship.ue_ms:,.0f} stages={ship._firing_stages_n()}"
    )
    # --- the intra-system hop this ship actually flies (legacy book) ---
    cands = sim._hop_candidates(ship)
    intra = [c for c in cands if not c["interstellar"]]
    c = intra[0]
    dv = c["dv_ms"]
    dry_hold = ship.dry_kg + ship.hold_kg

    ue = ship.ue_ms
    # legacy: staged inverse from m1 = dry+hold (the V-19 defect basis)
    legacy_pool = ship.staged_fuel(dry_hold, dv)
    # honest m0-ignition: pool = staged_fuel_for_dv(m0 - pool, ...) fixed point
    pool = legacy_pool
    for _ in range(50):
        m1 = dry_hold + (T - pool)
        new = ship.staged_fuel(m1, dv)
        if abs(new - pool) < 1e-9:
            pool = new
            break
        pool = new
    honest_pool = pool
    # the explicit single-stage comparison (n=1 algebra)
    m0 = dry_hold + T
    explicit = m0 * -math.expm1(-dv / ue)
    show(
        "HOP",
        dv_ms=dv,
        tank_kg=T,
        legacy_kg=legacy_pool,
        honest_kg=honest_pool,
        delta_pct=100.0 * (honest_pool / legacy_pool - 1.0),
        explicit_n1_kg=explicit,
    )

    # --- the launch this ship would fly from its world (worst-case bay) ---
    from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
    from vnp_sim.universe.propulsion import (
        ascent_dv_ms,
        fuel_for_dv,
        staged_fuel_for_dv,
    )

    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    thrust = ship.burn_eff_thrust_n(None, 1.0)
    # legacy: pool==ticket fixed point from m1 = dry+hold (full bay)
    basis = dry_hold + ship.hold_cap_kg
    pool_l = fuel_for_dv(basis, v_orb, ue)
    for _ in range(80):
        dv_l = ascent_dv_ms(v_orb, basis + pool_l, thrust, g)
        if math.isinf(dv_l):
            pool_l = math.inf
            break
        new = staged_fuel_for_dv(basis, dv_l, ue, 1)
        if abs(new - pool_l) < 1e-6:
            pool_l = new
            break
        pool_l = new
    # honest: m0 = dry + hold + tank at ignition (the SAME tank T as the hop)
    m0_launch = dry_hold + T
    dv_h = ascent_dv_ms(v_orb, m0_launch, thrust, g)
    pool_h = m0_launch * -math.expm1(-dv_h / ue)
    print(f"LAUNCH v_orb={v_orb:,.0f} m/s  g={g:,.2f}  TWR(real m0)={thrust / (m0_launch * g):.3f}")
    if math.isfinite(dv_h) and math.isfinite(pool_h) and math.isfinite(pool_l):
        show(
            "LAUNCH",
            legacy_dv=ascent_dv_ms(v_orb, basis + pool_l, thrust, g),
            legacy_kg=pool_l,
            honest_dv=dv_h,
            honest_kg=pool_h,
            delta_pct=100.0 * (pool_h / pool_l - 1.0),
        )
    else:
        print(f"LAUNCH honest: dv={dv_h} pool={pool_h} legacy_pool={pool_l}")

    # --- the landing reserve the hop must keep (reserve-on-itself fixed pt) ---
    land_tgt = sim.planet(c["planet_id"])

    ue_land, thrust_land, stages_land = ship.surface_burn_params()
    v_land = low_orbit_speed_ms(land_tgt)
    g_land = surface_gravity_ms2(land_tgt)
    from vnp_sim.universe.propulsion import surface_burn_ticket

    legacy_land = surface_burn_ticket(
        dry_hold, v_land, thrust_land, g_land, ue_land, stages_land, phase="landing"
    )
    if legacy_land is not None:
        r = legacy_land[1]
        # honest reserve: R must cover burn(dry+hold+R) and its own leak
        leak = ship.tank_leak_frac
        from vnp_sim.universe.propulsion import landing_dv_ms

        for _ in range(80):
            m0_r = dry_hold + r
            dv_r = landing_dv_ms(v_land, m0_r, thrust_land, g_land)
            if math.isinf(dv_r):
                r = math.inf
                break
            burn = m0_r * -math.expm1(-dv_r / ue_land)
            new = burn * (1.0 + leak)
            if abs(new - r) < 1e-9:
                r = new
                break
            r = new
        show(
            "LAND RESERVE",
            legacy_kg=legacy_land[1],
            legacy_dv=legacy_land[0],
            honest_kg=r,
            delta_pct=100.0 * (r / legacy_land[1] - 1.0),
        )


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    main()
