#!/usr/bin/env python3
"""N52 (V-19 reconciliation, pin f): the world scan for the honest
no-return band.  For every legacy-universe world: is there a designed
2-stage scene (hold 2 Mt) where the ASCENT admits from the full tank while
the POST-ASCENT landing ticket refuses?  The band map is printed per world
(v_orb / g / landable) and the fixed NTP 11-module scene is measured where
it admits -- the honest evidence the scene must move to the smallest-v_orb
landable world with a high-ue cruise stage (the band probe).

Usage: .venv/bin/python scripts/n52_f_world_scan.py
"""
from __future__ import annotations

import os

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.orbits import (
    low_orbit_speed_ms,
    surface_gravity_ms2,
)
from vnp_sim.universe.sim import SimState

# conftest parity (read at SimState.create -- catalog._solar_legacy).
os.environ.setdefault("VON_SOLAR_LEGACY", "1")

simmod.WARP_MAX_DECIDE_ROUNDS = 4

SEED = 42
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"


def build(sim: SimState, star: str, world: str, fuel_frac: float, shares,
          engines: int, hold: float):
    """The DESIGNED 2-stage NTP stack through the genome design channel."""
    from vnp_sim.universe.genome import Genome

    genome = Genome(
        engine_name=NTP, stages=2, dry_kg=400_000.0, rover_count=2,
        fuel_frac=fuel_frac, hold_frac=40.0, engines=engines,
        stage_engines=(NTP, NTP), stage_fuel_frac=tuple(shares),
        stage_tank_kinds=("storable", "storable"), reactor_blocks=0,
        traits=dict(TRAITS),
    )
    sim.spawn_ship("P", star, world, is_bot=False, genome=genome)
    ship = sim.ships["P"]
    ship.state = "LANDED"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    ship.hold_kg = hold
    sim.drain_events()
    return ship


def scene(sim: SimState, ship) -> dict:
    """The ascent/landing pair on the kernel's own books."""
    from vnp_sim.universe.propulsion import (
        surface_burn_ticket_ignition,
        surface_burn_ticket_seq_ignition,
    )

    planet = sim._ship_planet(ship)
    if not planet.landable:
        return {"landable": False}
    v_orb = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    theta = sim._burn_throttle(ship, ship.bus_stage_index)
    basis = ship.ascent_burn_basis()
    if basis is None:
        return {"landable": True, "basis": None}
    thrust_lift, j_lift, ue_seq, fracs = basis
    if theta < 1.0 and ship.stage_family_electric(j_lift):
        thrust_lift *= theta
    m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    asc = surface_burn_ticket_seq_ignition(
        m0, v_orb, thrust_lift, g, ue_seq, fracs, phase="ascent")
    if asc is None:
        return {"landable": True, "asc": None}
    leak = sim._leak_kg(ship, asc[1])
    fuel_post, _bus_post = sim._post_ascent_levels(ship, asc[1], leak)
    m0_post = ship.dry_kg + ship.hold_kg + max(0.0, fuel_post)
    ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
    if theta < 1.0 and ship.stage_family_electric(ship.bus_stage_index):
        thrust_sur *= theta
    ret = surface_burn_ticket_ignition(
        m0_post, v_orb, thrust_sur, g, ue_sur, stages_sur, phase="landing")
    return {
        "landable": True, "v_orb": v_orb, "g": g, "m0": m0,
        "asc": asc, "ret": ret, "fuel_post": fuel_post,
    }


def main() -> None:
    sim = SimState.create(SEED)
    names = []
    for star_id, plist in sim.planets_by_star.items():
        for p in plist:
            names.append((star_id, p.id))
    names.sort()
    print(f"{len(names)} worlds in the legacy seed-{SEED} universe")
    print("--- all worlds: v_orb / g / landable ---")
    for star, pid in names:
        p = sim.planet(pid)
        try:
            v_orb = low_orbit_speed_ms(p)
            g = surface_gravity_ms2(p)
        except Exception:
            print(f"{star}-{pid}: no surface (gas?)")
            continue
        print(
            f"{star}-{pid}: v_orb={v_orb:7.1f} g={g:6.3f} "
            f"landable={p.landable} class={p.body_class}"
        )
    print("--- the fixed NTP 11-module scene where it admits ---")
    for star, pid in names:
        sim2 = SimState.create(SEED)
        try:
            ship = build(sim2, star, pid, 50.0, (0.95, 0.05), 11,
                         2_000_000.0)
        except Exception:
            continue
        m = scene(sim2, ship)
        if not m.get("landable") or m.get("asc") is None:
            continue
        print(
            f"{star}-{pid}: v_orb={m['v_orb']:.0f} g={m['g']:.2f} "
            f"dv_asc={m['asc'][0]:.0f} "
            f"landing={'ADMIT' if m['ret'] is not None else 'REFUSE'}"
        )


if __name__ == "__main__":
    main()
