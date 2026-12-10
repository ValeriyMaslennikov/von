"""PHASE 6 slice: partial observability of planet deposits (owner-gated).

instructions.md §26 PHASE 6, item "частичная наблюдаемость" (partial
observability -- the phase goal: exploring planets with incomplete
information). Today the bots' intel
prints every planet's ``resource_rich`` from tick 0: remote sensing cannot
see deposit richness, only the astrometric facts.

The class-B model (what is observable from afar vs what needs a visit):

- PUBLIC (astrometry + remote sensing -- stays in intel): orbit radius,
  period, phase, radius, equilibrium temperature, surface gravity, low-orbit
  speed. A telescope measures those.
- FOGGED (needs a probe ON SITE): ``resource_rich`` -- the seeded deposit
  richness. It leaves the intel dict for every planet no fleet ship has
  ORBITED or LANDED on yet; a low-orbit pass maps the deposits (class-B
  survey assumption, one pass is enough at this resolution).
- The bots' readers already degrade honestly: they read the key with
  ``p.get("resource_rich", 1.0)`` -- an unsurveyed world is priced with the
  neutral prior 1.0, exactly an uncertain estimate.

Determinism (I-3/I-5): no draws anywhere -- the survey set only grows when
a ship arrives. The gate: ``VON_PLANET_FOG=1`` for one run; shipped default
OFF so the golden slice and today's intel shape are untouched. A permanent
flip stays a dedicated owner decision.
"""

from __future__ import annotations

import os

# Owner gate (PHASE 6): flip per run via VON_PLANET_FOG=1.
PLANET_FOG: bool = os.environ.get("VON_PLANET_FOG", "0") == "1"

# --- PHASE 6 completion: sensors with an effect (survey convergence) ------
# A survey is a MEASUREMENT, not a snapshot. The onboard sensor suite maps
# the deposits over time in system: the first low-orbit pass carries a
# ~30% relative error that decays with the days spent in the system (the
# suite revisits terrain, tracks extraction plumes, crosses calibration
# passes). The signed error factor is DETERMINISTIC -- it derives from the
# planet's own seeded ephemeris geometry (survey illumination/geometry),
# never from an RNG stream (I-3). After the band shrinks under 2% the
# exact seeded value is reported.
SURVEY_ERR0 = 0.30  # first-pass relative error
SURVEY_TAU_DAYS = 20.0  # convergence time constant, sols
SURVEY_EXACT_FRAC = 0.02  # below this the estimate snaps to the truth
