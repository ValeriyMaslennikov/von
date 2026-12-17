"""SI registry: sim-time constants and the class-C assumption register (P1-T1).

Single home of the time constants (phase_plan_1_3.md P1-T1, approved 2026-12-08).
Before this module the sim year lived in three places at once: the definition in
``universe/catalog.py``, an inter-domain import in ``world/state.py`` (the only
world->universe edge, burned down by P1-T4) and a literal copy in
``units/my_bot.py``. Every domain now imports from here; ``universe.catalog``
re-exports the year for compatibility with existing call sites.

Provenance (calendar convention of the simulation, spec 2/14, PLAN.md 4.2):
1 tick = 60 sim-seconds (1 sim-minute); the sim year is 365 days of 24 hours;
one sol (day/night cycle of the surface environment) is 1440 ticks.
Therefore TICKS_PER_YEAR = 365 * 24 * 60 = 525600 -- derived, not typed twice.

Pure data module: no rng, no clocks, no vnp_sim imports (invariants I-3/I-5 by
construction; the layer gate tests/test_layer_contracts.py enforces the rest).
"""

from __future__ import annotations

# --- Time base (audit §3 item 6: 1 tick = 1 sim-minute) ---
TICK_SECONDS = 60  # one sim tick is 60 sim-seconds (class-C resolution floor)
YEAR_DAYS = 365  # calendar convention: the sim year is 365 days
SOL_TICKS = 1440  # one sol = 24 h * 60 min (world/environment.sun_state cycle)

# The sim year, derived from the calendar convention above (never retype 525600):
TICKS_PER_YEAR = YEAR_DAYS * 24 * 60  # == 525_600

# Bot decision cadence of the universe domain (sim.py poll grid; 1 sim-hour).
DECIDE_EVERY_TICKS = 60

# Stefan-Boltzmann constant, W/(m2 K4) -- the single home of the radiative
# constant (cleanup 2026-12-17: it used to be typed in three places --
# engineering/thermal.py, engineering/components.py and inline in
# units/unit.py -- all identical literals, but three homes is the drift
# channel the night-14 rules close; consumers import from here now).
SIGMA = 5.670374419e-8


# --- Class-C assumption register (reports/architecture_audit.md §3) ---
# Every documented class-C physics simplification with its audit entry. The
# register is the single place a reviewer checks WHICH simplifications the
# numbers on the screen are currently paying for; new class-C entries must be
# added here together with the audit reference.
CLASS_C_REGISTER: dict[str, str] = {
    "brachistochrone-time-jump": (
        "hop calendar time comes from the analytic boost-cruise-brake profile "
        "(sim.hop_duration_s); mode switches inside a burn are instant "
        "(audit §3, item 1)"
    ),
    "focused-planet-only": (
        "environment/terrain are simulated only on surfaces of ships that are "
        "LANDED there; every other surface stays lazy (audit §3, item 2; "
        "owner decision 16)"
    ),
    "circular-orbits": (
        "circular Kepler orbits: phase = phase0_rad + 2*pi*t/(period_years * "
        "TICKS_PER_YEAR); no eccentricity/progression (audit §3, item 3)"
    ),
    "warp-freeze": (
        "warp strides bound surface work through WARP_SURFACE_* handles; "
        "resource processes were frozen between windows (audit §3, item 4) -- "
        "lifted by the ANALYTIC_WARP catch-up (PHASE 2, P2-T2), which is the "
        "default since the owner's acceptance (P2-T3, 2026-12-08); the "
        "frozen fallback survives behind ANALYTIC_WARP=False"
    ),
    "ship-stack-config": (
        "the drive stack is fixed per blueprint at construction; refit swaps "
        "whole modules, no mid-flight reconfiguration (audit §3, item 5)"
    ),
    "tick-minute-resolution": (
        "1 tick = 60 s of sim time; no sub-minute resolution anywhere "
        "(audit §3, item 6)"
    ),
}
