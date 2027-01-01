"""Benchmark: mode A (fixed-step) vs mode B (event-driven analytic warp), §6.7.

P2-T3 (phase_plan_1_3.md; approved spec 2026-12-08). Two runs from IDENTICAL
initial conditions (same seed, same deploy), one window of sim time:

  mode A -- fixed-step: every tick computed stepwise (the §6.2 reference);
  mode B -- event-driven accelerated: warp strides with the analytic
            resource catch-up (ANALYTIC_WARP=True, P2-T2).

Compares the 8 §6.7 points that exist in today's scope (final state, resource
spend, produced components, equipment state, trajectories/population) and
prints the divergence table. The 100-year acceptance window of the spec is a
long run: mode A costs ~39 s of wall time per sim-year on the reference
sandbox, so the default window here is 3 years (chunk the 100-year run on the
owner's machine:  python scripts/bench_time_modes.py 100).

Usage:  python scripts/bench_time_modes.py [window_years] [seed]
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import DECIDE_EVERY_TICKS, SimState

TICKS_PER_YEAR = 525_600
WARP_FAST_THRESHOLD = 600


def _landed_sim(seed: int) -> tuple[SimState, Any]:
    """Identical starting point for both modes: a probe landed with a rover."""
    Bot = load_bot_class()
    sim = SimState.create(seed=seed)
    sim.spawn_bot_ship(Bot)
    ship = next(iter(sim.ships.values()))
    sim.step(ticks=DECIDE_EVERY_TICKS * 40)
    if ship.state == "TRANSIT":
        sim.step(ticks=sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id), "bench setup: deploy refused"
    return sim, ship


def _snapshot(sim: SimState) -> dict[str, Any]:
    """The §6.7 comparison points that exist in today's scope."""
    ships = sorted(sim.ships.values(), key=lambda s: s.id)
    out: dict[str, Any] = {
        "tick": sim.tick,
        "years": round(sim.tick / TICKS_PER_YEAR, 4),
        "ships": len(ships),
        "fleet_dry_kg": round(sum(s.dry_kg for s in ships), 3),
        "fleet_fuel_kg": round(sum(s.fuel_kg for s in ships), 3),
        "fleet_hold_kg": round(sum(s.hold_kg for s in ships), 3),
        "ship_bus_wear": round(sum(s.bus_wear for s in ships), 6),
        "ship_engine_hours": round(sum(s.engine_hours for s in ships), 4),
        "generations": max((s.gen for s in ships), default=1),
        "ledger_errors": {},
        "surfaces": {},
    }
    for pid in sorted(sim.surfaces):
        surface = sim.surfaces[pid]
        units = [u for u in surface.units.values() if u.alive]
        out["ledger_errors"][pid] = round(surface.mass_balance_error, 9)
        out["surfaces"][pid] = {
            "surface_tick": surface.tick,
            "stored_kg": round(sum(float(v) for v in surface.stored_kg.values()), 3),
            "deposits_left_kg": round(float(surface.deposit_abundance.sum()), 3),
            "wrecks": len(surface.wrecks),
            "wreck_kg": round(sum(w.mass_kg for w in surface.wrecks.values()), 3),
            "alive_units": len(units),
            "mined_total_kg": round(sum(u.mined_total_kg for u in units), 3),
            "panel_dose": round(sum(u.panel_dose for u in units), 6),
            "energy_kwh": round(sum(u.energy_kwh for u in units), 4),
            "drill_wear": round(
                sum(float(u.parts["drill"].wear) for u in units), 6
            ),
            "power_wear": round(
                sum(float(u.parts["power"].wear) for u in units), 6
            ),
        }
    return out


def _run_mode_a(target: int) -> tuple[SimState, float]:
    sim, _ship = _landed_sim(42)
    t0 = time.time()
    while sim.tick < target:
        sim.step(ticks=min(WARP_FAST_THRESHOLD, target - sim.tick))
        sim.drain_events()
    return sim, time.time() - t0


def _run_mode_b(target: int, stride: int = 500_000) -> tuple[SimState, float]:
    # ISOLATION FIX (night 73, caught by the corpus chunk-composition shift):
    # the finally used to hardcode ``ANALYTIC_WARP = False`` -- but the
    # SHIPPED default in vnp_sim/universe/sim.py is True, so every pytest
    # process that ran this bench left the whole sim module in STEPWISE
    # mode, corrupting any later test in the same chunk (the geo7 battery
    # under a bench_tolerances+geo7_integration composition). The save/
    # restore of the ORIGINAL value is the night-68 WARP_MAX_DECIDE_ROUNDS
    # fix's pattern: never hardcode the restore target.
    saved_warp = simmod.ANALYTIC_WARP
    simmod.ANALYTIC_WARP = True
    try:
        sim, _ship = _landed_sim(42)
        t0 = time.time()
        while sim.tick < target:
            sim.step(ticks=min(stride, target - sim.tick))
            sim.drain_events()
    finally:
        simmod.ANALYTIC_WARP = saved_warp
    return sim, time.time() - t0


def _divergence(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    """Human-readable §6.7 divergence table (mode A is the reference)."""
    lines: list[str] = []
    for key in ("years", "ships", "fleet_dry_kg", "fleet_fuel_kg", "fleet_hold_kg",
                "ship_bus_wear", "ship_engine_hours", "generations"):
        va, vb = a[key], b[key]
        lines.append(f"  {key:20s} A={va!r:14} B={vb!r:14}")
    for pid in sorted(a["surfaces"]):
        sa, sb = a["surfaces"][pid], b["surfaces"].get(pid, {})
        for key in ("stored_kg", "deposits_left_kg", "wreck_kg", "mined_total_kg",
                    "panel_dose", "energy_kwh", "drill_wear", "power_wear",
                    "alive_units", "wrecks", "surface_tick"):
            va, vb = sa.get(key), sb.get(key)
            if isinstance(va, (int, float)) and va:
                pct = (vb - va) / abs(va) * 100.0
                lines.append(
                    f"  {pid}:{key:18s} A={va:14.4f} B={vb:14.4f} ({pct:+.2f}%)"
                )
            else:
                lines.append(f"  {pid}:{key:18s} A={va!r:14} B={vb!r:14}")
    for pid in sorted(a["ledger_errors"]):
        lines.append(
            f"  ledger[{pid}] A={a['ledger_errors'][pid]} B="
            f"{b['ledger_errors'].get(pid)}"
        )
    return lines


def main() -> int:
    window_years = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 42
    target = int(window_years * TICKS_PER_YEAR)
    print(f"bench_time_modes: window {window_years}y = {target} ticks, seed {seed}")

    sim_a, wall_a = _run_mode_a(target)
    a = _snapshot(sim_a)
    sim_b, wall_b = _run_mode_b(target)
    b = _snapshot(sim_b)

    print(f"mode A (fixed-step):  wall {wall_a:.1f}s  ({target / wall_a:.0f} ticks/s)")
    print(f"mode B (analytic warp): wall {wall_b:.1f}s  "
          f"({wall_a / max(wall_b, 1e-9):.1f}x faster)")
    print("divergence (§6.7):")
    for line in _divergence(a, b):
        print(line)

    with open("/tmp/bench_time_modes.json", "w", encoding="utf-8") as fh:
        json.dump({"window_years": window_years, "seed": seed, "mode_a": a,
                   "mode_b": b, "wall_a": wall_a, "wall_b": wall_b}, fh, indent=2)
    print("snapshots -> /tmp/bench_time_modes.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
