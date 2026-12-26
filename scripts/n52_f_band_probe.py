#!/usr/bin/env python3
"""N52 (V-19 reconciliation, pin f): the booking_duration::f band probe.

The scene contract (tests/test_booking_duration.py::test_f): a DESIGNED
stack at a small-v_orb world whose ASCENT admits (the full-tank TWR clears
the ascent program-class bar, mult <= 3) while the LANDING from the
POST-ASCENT state refuses (the post-ascent TWR sits under the descent bar,
mult <= 2) -- then the plan publishes ascent_burn_s + the hop keys but NOT
return_burn_s.

The T-band arithmetic (both books price the bus cluster's own thrust):
  ascent admits  iff TWR_full  >= ~0.6818   (K_asc = 1.0-0.8T <= 2T/3)
  landing admits iff TWR_post  >= ~0.8077   (K_land = 1.05-0.8T <= T/2)
The post-ascent stack is LIGHTER (the climb burned fuel), so TWR_post >
TWR_full: the window closes when the climb burns a big share of the stack.
A pure-NTP climb burns 1-exp(-mult*v_orb/8720) -- ~49% at the smallest
landable v_orb (1985 m/s): unreachable.  The MIXED ladder (an ion cruise
stage riding 95% of the climb pool at ue 41.1 km/s) burns ~14% and opens
the window. This probe MEASURES the kernel's own numbers per candidate
scene through the test's own hand oracles, so the reconciliation fixture
is grown from measured physics, not guessed.

Usage: .venv/bin/python scripts/n52_f_band_probe.py
"""
from __future__ import annotations

import os

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.orbits import (
    low_orbit_speed_ms,
    surface_gravity_ms2,
)
from vnp_sim.universe.sim import SimState

# conftest parity: the battery default universe (the flag is read at
# SimState.create -- catalog._solar_legacy -- so setting it after the
# imports is safe).
os.environ.setdefault("VON_SOLAR_LEGACY", "1")

simmod.WARP_MAX_DECIDE_ROUNDS = 4

SEED = 42
NTP = "nuclear-thermal"
ION = "electric-ion"


def main() -> None:
    """Scan engines x fuel_frac at shares (0.95, 0.05), alpha-cen-p2."""
    import sys

    sys.path.insert(0, "tests")
    import test_booking_duration as tbd

    print("scan: engines x fuel_frac at shares (0.95, 0.05), alpha-cen-p2")
    for engines in (9, 10, 11, 12):
        for frac in (40.0, 45.0, 50.0, 55.0, 60.0, 70.0):
            sim = SimState.create(SEED)
            ship = tbd._designed(
                sim, "F-1", "alpha-cen", "alpha-cen-p2",
                ("storable", "storable"), (ION, NTP),
                fuel_frac=frac, shares=(0.95, 0.05), hold_frac=40.0,
                engines=engines,
            )
            ship.hold_kg = 2_000_000.0
            planet = sim._ship_planet(ship)
            g = surface_gravity_ms2(planet)
            v_orb = low_orbit_speed_ms(planet)
            asc_s, asc_ticket = tbd._hand_ascent_s(sim, ship)
            del asc_s  # the guard's fact, not a number the scan prints
            ret_s = None
            if asc_ticket is not None:
                ret_s = tbd._hand_return_s(sim, ship, asc_ticket)
            best = tbd._hand_hop_min(sim, ship)
            basis = ship.ascent_burn_basis()
            m0 = ship.dry_kg + ship.hold_kg + ship.fuel_kg
            twr = basis[0] / (m0 * g)
            if asc_ticket is None:
                print(f"  eng={engines} frac={frac}: T={twr:.4f} asc:refuse")
                continue
            mult = asc_ticket[0] / v_orb
            leak = sim._leak_kg(ship, asc_ticket[1])
            m0_post = (
                ship.dry_kg + ship.hold_kg
                + max(0.0, ship.fuel_kg - asc_ticket[1] - leak)
            )
            twr_post = basis[0] / (m0_post * g)
            verdict = "REFUSE" if ret_s is None else "admit"
            print(
                f"  eng={engines} frac={frac}: T={twr:.4f} mult={mult:.4f} "
                f"pool={asc_ticket[1] / 1e6:.3f}Mt T_post={twr_post:.4f} "
                f"ret:{verdict} hop={best[4] if best else None}"
            )


if __name__ == "__main__":
    main()
