"""PHASE 4 slice: navigational uncertainty (class-B) -- owner-gated flag.

instructions.md §26 PHASE 4 item «коррекция траекторий / навигационная
неопределённость». Proposal put to the owner in the night-2 journal
(reports/night-2026-12-09-2.md, morning question 3) and continued under the
owner's blanket night directive «делай больше заданий согласно
instructions.md» (2026-12-10).

The class-B model (a real deep-space burn accuracy class, deliberately NOT
class-C «без подробностей» and NOT the spec §2.2 «точный режим»):

- Every MAJOR burn (the Hohmann departure of an intra-system ticket)
  executes with a relative error ``eps ~ N(0, NAV_BURN_SIGMA)``. 0.2% is the
  honest accuracy of a mid-cruise correction-capable probe fleet.
- The departure ticket is still PRICED AND CHARGED as planned -- the pilot
  bought that ticket from the environment (the firewall stays intact: the
  mis-execution is nature's draw, not a price change).
- The mis-targeting surfaces at ARRIVAL: the residual dv the craft must
  correct is linearized as ``|eps| x dv_burn`` (first order of the Hohmann
  sensitivity; the check module proves the analytic ticket lands within
  2e-10 of the apsis, so the first order dominates for eps ~ 1e-3).
- The correction burn is paid at arrival from the ship's OWN tank via the
  staged inverse (same pricing as every other burn, PHYS stage 4) and
  charges drive hours (burn_time_s) -- no free burns, books balance.
- If the tank cannot cover the correction, the deficit stays UNPAID: the
  ship arrives with fuel_kg below what it planned, and the EXISTING honest
  mechanics bite on the next action (the landing ticket refuses, the next
  hop refuses) -- no stranding code path is added, the shortage is visible
  in fuel_kg and in the NAV_CORRECTION_DEFICIT event.

Determinism (I-3/I-5): the draw comes from ``generator(stream_seed(seed,
"nav:{ship_id}"))`` -- the same pattern as bench acceptance -- with a
per-ship burn counter; no wall clock, no global RNG.

NAV_UNCERTAINTY = False by default: zero draws, zero behavior change; the
golden slice stays bit-identical (04c0e8f6...) until the owner flips the
flag in a dedicated decision (the run-scoped override is VON_NAV_UNCERTAINTY=1).
The same gating home also carries GRAV_ASSISTS (VON_GRAV_ASSISTS=1) -- the
gravity-assist route fallback of universe/assists.py.
"""

from __future__ import annotations

import os

from vnp_sim.core.rng import generator, stream_seed


# Owner gates (PHASE 4). Both default OFF so the shipped physics and the
# golden slice are untouched. The environment override lets the owner open a
# gate for ONE RUN (evidence, evolution experiments) without a code commit;
# a permanent default flip remains a dedicated owner decision (the golden
# digest 04c0e8f6... is the approved baseline until re-baselined).
#   VON_NAV_UNCERTAINTY=1  -> class-B burn execution error + arrival correction
#   VON_GRAV_ASSISTS=1     -> gravity-assist fallback for refused outbound hops
def _env_gate(name: str) -> bool:
    return os.environ.get(name, "0") == "1"


NAV_UNCERTAINTY: bool = _env_gate("VON_NAV_UNCERTAINTY")
GRAV_ASSISTS: bool = _env_gate("VON_GRAV_ASSISTS")

# Class-B burn execution accuracy: sigma of the relative dv error.
NAV_BURN_SIGMA = 0.002

# The correction happens at the arrival apsis with the drive still mounted;
# clamp absurd draws so a 5-sigma fluke cannot hand a probe a free transfer.
NAV_EPS_CLAMP = 6.0


def draw_burn_error(seed: int, ship_id: str, burn_no: int) -> float:
    """One honest draw of the relative burn-execution error (class-B).

    Deterministic per (seed, ship_id, burn_no): replaying the same episode
    replays the same mis-executions. Returns 0.0 unless the owner gate is
    open.
    """
    if not NAV_UNCERTAINTY:
        return 0.0
    rng = generator(stream_seed(seed, f"nav:{ship_id}"))
    for _ in range(burn_no):
        rng.standard_normal()
    eps = float(rng.standard_normal()) * NAV_BURN_SIGMA
    return max(-NAV_EPS_CLAMP * NAV_BURN_SIGMA,
               min(NAV_EPS_CLAMP * NAV_BURN_SIGMA, eps))


def correction_dv_ms(executed_dv_ms: float, eps: float) -> float:
    """Residual dv at arrival for a departure burn executed with error eps.

    First-order linearization of the Hohmann sensitivity: a relative dv
    miss of eps misses the target apsis by ~eps of the burn dv (transfer_check
    proves the analytic apsis is exact, so the miss is the burn's own error).
    """
    return abs(float(executed_dv_ms) * float(eps))


# N42 (V-18, canon 12.7 / honest leftovers): the legacy
# `correction_fuel_kg(mass, corr_dv, ue, stages)` helper was RETIRED --
# it had no live callers since B-2 (the correction books through the
# ship's own book_cluster_burn / staged_fuel facade) and it carried the
# shared-pool virtual-staging convention the unification removed from
# the designed paths. Registered in CHANGELOG (night 42); the pin that
# tested it was retired with it (a dead convention's pin, not coverage).
