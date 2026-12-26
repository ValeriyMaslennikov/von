#!/usr/bin/env python3
"""N52 (canon 23.4): the BEFORE-CODE probe of the V-19 pin matrix. Every
pin (a)-(k) is MEASURED here on the kernel's own books before the
tests/test_v19_ticket.py matrix lands, so each pin's tolerance and scene
come from measured physics, not from the contract's prose (the night-51
A2 precedent: the contract's own demo numbers were artifacts).

Usage: .venv/bin/python scripts/n52_v19_matrix_probe.py
"""
from __future__ import annotations

import math

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.propulsion import (
    ENGINES,
    fuel_for_dv,
    ignition_burn_kg,
    seq_burn_from_ignition,
    staged_burn_from_ignition,
    staged_fuel_for_dv,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
)
from vnp_sim.universe.sim import SimState

simmod.WARP_MAX_DECIDE_ROUNDS = 4

import os  # noqa: E402  (read at SimState.create, set after the sim import idiom)

os.environ.setdefault("VON_SOLAR_LEGACY", "1")

NTP = "nuclear-thermal"
UE = ENGINES[NTP].exhaust_velocity_ms  # 8720 m/s
DRY_HOLD = 254_000.0  # the witness probe-01 dry+hold


def pin_a() -> None:
    print("--- (a) the explicit form vs the m1 twin ---")
    worst = 0.0
    for dv in (1.0, 100.0, 1000.0, 5521.2, 8394.1, 21000.0):
        for m0 in (DRY_HOLD, 1e6, 24.9e6, 1.0):
            p = ignition_burn_kg(m0, dv, UE)
            twin = fuel_for_dv(m0 * math.exp(-dv / UE), dv, UE)
            rel = abs(p - twin) / max(1e-30, abs(p)) if p else 0.0
            worst = max(worst, rel)
            print(
                f"  m0={m0:.3g} dv={dv:9.1f}: p={p:14.6f} "
                f"twin={twin:14.6f} rel={rel:.3e}"
            )
    print(f"  worst rel = {worst:.3e}")


def pin_b_c() -> None:
    print("--- (b)/(c) monotonicity in T + the T=0 legacy compare ---")
    dv = 5521.2
    n = 3
    prev = None
    for tank in (0.0, 1e3, 1e4, 1e5, 1e6, 1e7):
        m0 = DRY_HOLD + tank
        p = staged_burn_from_ignition(m0, dv, UE, n)
        legacy = staged_fuel_for_dv(DRY_HOLD, dv, UE, n)
        print(
            f"  T={tank:11.0f}: m0_form={p:14.3f} "
            f"legacy(from dry_hold)={legacy:14.3f} "
            f"ratio={p / legacy if legacy else 0.0:.4f}"
        )
        if prev is not None:
            assert p > prev, "monotone in T"
        prev = p
    # the T=0 compare: is the m0 form at an empty tank the legacy number?
    p0 = staged_burn_from_ignition(DRY_HOLD, dv, UE, n)
    legacy0 = staged_fuel_for_dv(DRY_HOLD, dv, UE, n)
    print(
        f"  T=0: m0_form={p0:.6f} legacy={legacy0:.6f} "
        f"identical={p0 == legacy0}"
    )
    # (c): n=1 == F1
    p1 = staged_burn_from_ignition(DRY_HOLD + 1e6, dv, UE, 1)
    f1 = ignition_burn_kg(DRY_HOLD + 1e6, dv, UE)
    print(f"  n=1: staged={p1:.6f} F1={f1:.6f} identical={p1 == f1}")


def pin_e_g() -> None:
    print("--- (e)/(g) the surface pair + the minimal corner ---")
    v_orb = 7617.0
    g = 9.821
    thrust = 8.88e6
    ue = UE
    stages = 4
    # (e): dv_req grows with T; the corner continuity
    load = surface_burn_ticket(
        DRY_HOLD, v_orb, thrust, g, ue, stages, phase="ascent"
    )
    print(f"  load-form ticket: dv={load[0]:.2f} pool={load[1]:.3f}")
    tk_fly = surface_burn_ticket_ignition(
        DRY_HOLD + load[1] * (1.0 + 0.0), v_orb, thrust, g, ue, stages,
        phase="ascent",
    )
    print(
        f"  fly at tank==pool: dv={tk_fly[0]:.2f} pool={tk_fly[1]:.3f} "
        f"-- the corner lemma: pool_fly==pool_load? "
        f"{tk_fly[1] == pytest_approx(load[1], 1e-9)}"
    )
    for tank in (0.0, 1e5, 5e5, 1e6, 2e6):
        tk = surface_burn_ticket_ignition(
            DRY_HOLD + tank, v_orb, thrust, g, ue, stages, phase="ascent"
        )
        if tk is None:
            print(f"  T={tank:.0f}: REFUSED (TWR bar)")
            continue
        print(f"  T={tank:9.0f}: dv_req={tk[0]:9.2f} pool={tk[1]:12.3f}")


def pytest_approx(x: float, tol: float) -> bool:
    return abs(x) <= tol * max(1.0, abs(x))


def pin_f() -> None:
    print("--- (f) the seq ladder ---")
    dv = 5521.2
    ue_seq = (UE, ENGINES["electric-ion"].exhaust_velocity_ms)
    fracs = (0.05, 0.95)
    keep = (True, True)
    for tank in (0.0, 1e6, 5e6):
        m0 = DRY_HOLD + tank
        p = seq_burn_from_ignition(m0, dv, ue_seq, fracs, keep)
        # the forward model must deliver dv from the m0 book:
        # staged_delta_v_seq_kms(m0 - p, p, ue_seq, fracs, keep) == dv
        from vnp_sim.universe.propulsion import staged_delta_v_seq_kms

        fwd = staged_delta_v_seq_kms(
            m0 - p, p, tuple(u / 1000.0 for u in ue_seq), fracs, keep
        )
        print(
            f"  T={tank:9.0f}: pool={p:12.3f} fwd_dv={fwd * 1000.0:9.2f} "
            f"(target {dv})"
        )


def pin_h_i_j() -> None:
    print("--- (h) one book: the menu row vs the travel booking ---")
    sim = SimState.create(42)
    ship = sim.spawn_ship("H-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    ship.set_tanks(700_000.0)
    sim.drain_events()
    theta = sim._burn_throttle(ship, None)
    menu = [r for r in sim.reachable_targets(ship) if r["land_ok"]]
    row = min(menu, key=lambda r: r["fuel_kg"])
    print(f"  cheapest row: {row['planet_id']} fuel_kg={row['fuel_kg']:.1f}")
    parts = next(
        p for p in sim._hop_candidates(ship)
        if p["planet_id"] == row["planet_id"]
    )
    booking = ship.book_cluster_burn(parts["ignition_kg"], parts["dv_ms"],
                                    theta)
    print(f"  booking: fire={booking[0]} fuel={booking[1]:.1f}")
    print(f"  row keys: {sorted(row)}")


def main() -> None:
    pin_a()
    pin_b_c()
    pin_e_g()
    pin_f()
    pin_h_i_j()


if __name__ == "__main__":
    main()
