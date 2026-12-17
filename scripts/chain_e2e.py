"""PHASE 7 deeper e2e: the staged production chain under the demo bot.

Runs a small fleet of DEMO pilots (the reference implementation that knows
the chain actions) for several sim-years with VON_PROD_CHAIN=1 semantics
forced on, and reports the chain's event ledger + the partition invariant
of every ship. Not a golden-path test: a deterministic SMOKE that proves
the industry actually RUNS end-to-end (refine -> smelt -> fabricate ->
install), not just unit-passes.

    PYTHONPATH=. python scripts/chain_e2e.py [years]
"""

from __future__ import annotations

import sys

import vnp_sim.engineering.production as prod

prod.PROD_CHAIN = True  # the e2e semantics (env not needed in-process)

import vnp_sim.universe.sim as simmod  # noqa: E402
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot  # noqa: E402
from vnp_sim.universe.sim import SimState  # noqa: E402


def main() -> None:
    years = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    # The same warp budget knobs evo_headless.py uses: surfaces keep
    # advancing under warp strides (else the rovers would freeze and the
    # chain would starve of ore).
    # NOTE (cleanup 2026-12-17): WARP_MAX_SURFACE_STEPS/TICKS were dead knobs
    # the sim never read (night-14 class: dead references); the REAL bounded-work
    # knobs live in universe/sim.py (WARP_SURFACE_WINDOW/BUDGET/DUTY).

    simmod.WARP_MAX_DECIDE_ROUNDS = 4
    # PHASE 8 acceptance (§58.8.2): the AI runtime templates the demo
    # pilots' decisions into the thought ring on EVERY decision cycle.
    import vnp_sim.ai as ai_pkg

    ai_pkg.AI_RUNTIME = True
    sim = SimState.create(seed=20261210)
    # One ship per planet: a shared depot would let the first mover win
    # every load race (an honest behavior, but a poor smoke).
    sol_planets = [p["id"] for p in sim.intel["planets"] if p["star_id"] == "sol"]
    for i, pid in enumerate(sol_planets[:4]):
        ship = sim.spawn_ship(
            f"ind-{i + 1}", "sol", pid, is_bot=True, bot_class=DemoBot
        )
        # Seed the hold: the smoke tests the CHAIN, not the decades a solo
        # rover needs to fill a depot past the recall margin.
        ship.state = "LANDED"
        ship.hold_kg = 60_000.0
    ticks = int(years * 525_600)
    stride = 500_000
    while sim.tick < ticks:
        sim.step(min(stride, ticks - sim.tick))
    # The event stream is drained per step; re-count from the live fleet
    # instead: the partitions and the chain ledgers ARE the honest outcome.
    print(f"=== chain e2e: {years:.0f} sim-years, seed 20261210 ===")
    total_ok = 0
    for s in sim.ships.values():
        st = s.chain_stocks
        parts_total = (
            float(st.get("ore", 0.0))
            + float(st.get("feedstock", 0.0))
            + sum(st.get("materials", {}).values())
            + sum(st.get("spares", {}).values())
        )
        drift = abs(parts_total - s.hold_kg) > 1e-6
        total_ok += 0 if drift else 1
        print(
            f"{s.id:8s} {s.state:8s} wear={s.plant_wear:.3f} rigs={s.chain_rigs} "
            f"ore={st.get('ore', 0.0):9.0f} feed={st.get('feedstock', 0.0):8.0f} "
            f"mats={ {k: round(v) for k, v in st.get('materials', {}).items()} } "
            f"spares={ {k: round(v) for k, v in st.get('spares', {}).items()} } "
            f"q={ {k: round(v, 2) for k, v in s.chain_spare_q.items()} } "
            f"hold={s.hold_kg:9.0f} drift={drift} "
            f"thoughts={len(s.thoughts)} decisions={s.ai_counters.get('total', 0)}"
        )
    print(f"ships with consistent partitions: {total_ok}/{len(sim.ships)}")
    print(f"ticks={sim.tick} years={sim.years:.1f}")


if __name__ == "__main__":
    main()
