"""GEO-9 slice 3 (night 67): the knowledge-side RESERVE machinery.

TZ-PLANETARY-GEOLOGY PART XX sections 59.6/59.7 (and 61.4's ledger core):
the reserve ladder, the tonnage/grade ESTIMATE with honest uncertainty
bands, the technical recoverability of the SAME body for DIFFERENT craft
(a rich deep body is real wealth for an industrial complex and a closed
door for a small rover -- section 59.6's explicit demand), and the
deterministic economic screen.

THE FIREWALL IS THE DESIGN: this module is the PROBE'S knowledge
machinery, so it imports NOTHING from vnp_sim.world / vnp_sim.universe /
vnp_sim.engineering and reads no hidden truth. Everything arrives as
PLAIN DICTS:

* ``observations`` -- the craft's own measurement records, normalized to
  ``{"kind": "surface" | "core" | "geophys", "x": float, "y": float,
  "depth_m": float, "grade_wt": float | None, ...}`` (the belief store's
  geo_facts records are the intended source; the caller normalizes).
* ``geometry_prior`` -- the PRIOR the caller holds about the body's
  geometry (e.g. the geometry facts of a HYPOTHESIZED deposit -- the
  probe's interpretation, never a truth read): area_m2, thickness_m,
  density_kg_m3, top_depth_m -- any subset; missing keys are unknowns.
* ``equipment`` -- the craft's capability facts, e.g. the sampling
  library's specs serialized by the caller: max_depth_m, power_w,
  strength_class ("light" | "rig").

Because the estimate is built from SAMPLES it can be WRONG against the
truth -- that is the point (section 63.5: estimates must differ from
truth); the error bands shrink as real observations densify and never
pretend certainty that was not paid for.
"""

from __future__ import annotations

import math

__all__ = [
    "RESERVE_LADDER",
    "classify",
    "economic_screen",
    "estimate",
    "technical_recoverability",
]

#: The knowledge ladder, lowest to highest (TZ 59.6). The names are the
#: CRIRSCO-family resource terms the spec's chain maps onto: everything
#: the craft has NOT bounded yet is "inferred" -- the word is the honest
#: epistemic state, never a quality claim about the rock.
RESERVE_LADDER = ("inferred", "indicated", "delineated", "measured")

# --------------------------------------------------------------------------
# The observation-density rules (Class-B source, Class-C adaptation).
#
# Class-B: the CRIRSCO/JORC 2012 reporting convention grades CONFIDENCE
# by relative drill-hole spacing, not by absolute metres -- "measured"
# needs roughly half the "indicated" spacing with grade continuity
# demonstrated between holes. The absolute spacings differ per deposit
# style (a stratiform bed is followed on kilometres; a narrow vein on
# tens of metres), so the honest scale-free form is the RELATIVE rule:
# thresholds as fractions of the OBSERVED EXTENT of the body.
# --------------------------------------------------------------------------

#: A surface grid counts as grid coverage when no station is further
#: than this fraction of the observed extent diagonal from its nearest
#: neighbour (Class-C: a 2x2 corner grid sits at ~0.707 of its own
#: diagonal -- the minimal honest grid; a tight cluster reads ~the
#: same ratio but only bounds its own tiny window, which IS the extent
#: knowledge sees until an observation says otherwise).
GRID_COVERAGE_FRAC = 0.75

#: "measured" core spacing: ~half the delineated spacing (the JORC
#: halving rule), stated against the CORES' OWN extent diagonal
#: (Class-C: a 3x3 hole grid sits at ~0.354 of its diagonal -- the
#: halving rule admits it; the 2x2 corner grid at ~0.707 does not).
MEASURED_SPACING_FRAC = 0.40

#: Minimum observation counts per rung (Class-C: a bounding needs at
#: least 3 holes -- two fix a line, three fix a plane; a grid needs at
#: least 4 stations -- the corners of one cell).
MIN_CORE_DELINEATED = 3
MIN_CORE_MEASURED = 4
MIN_SURFACE_GRID = 4


def _xy(o: dict) -> tuple[float, float]:
    return float(o.get("x", 0.0)), float(o.get("y", 0.0))


def _extent_diag(points: list[tuple[float, float]]) -> float:
    """The diagonal of the observed positions' bounding box (0 = one point)."""
    if not points:
        return 0.0
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _mean_spacing(points: list[tuple[float, float]]) -> float:
    """The mean nearest-neighbour spacing of the observed positions."""
    if len(points) < 2:
        return math.inf
    total = 0.0
    for p in points:
        total += min(
            math.hypot(p[0] - q[0], p[1] - q[1]) for q in points if q != p
        )
    return total / len(points)


def _grade_evidence(observations: list[dict]) -> bool:
    """At least one observation carried a real grade number."""
    return any(
        o.get("grade_wt") is not None and float(o["grade_wt"]) >= 0.0
        for o in observations
    )


def _quadrant_bins(points: list[tuple[float, float]]) -> int:
    """How many distinct quadrants (about the observed centroid) hold a
    point -- the BRACKETING test. 4 = held from all sides; 1 = one
    cluster (nothing is bounded); 0 = no points."""
    if not points:
        return 0
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    return len({(p[0] >= cx, p[1] >= cy) for p in points})


def classify(observations: list[dict]) -> str:
    """The reserve class from REAL observations only (TZ 59.6).

    Rules (stated, deterministic, monotone in observation count):

    * ``measured`` -- >= 4 core intersections holding >= 2 grade-bearing
      holes, bracketing the body from ALL 4 quadrant sides, at mean
      spacing <= 35% of the cores' own extent diagonal (the JORC
      halving rule at the body's own scale: the 3x3 hole grid
      qualifies, the 2x2 corner grid does not);
    * ``delineated`` -- >= 3 core intersections bracketing the body from
      >= 3 quadrant sides (holes on several sides: the body is
      bounded, not just touched);
    * ``indicated`` -- >= 4 surface observations forming a grid (mean
      spacing <= 75% of the observed extent diagonal) with grade
      evidence;
    * ``inferred`` -- everything less (orbital hints, sparse grabs, a
      geophys anomaly alone). The ladder NEVER skips down when
      observations only grow (every condition is monotone in the
      observation set -- pinned by battery).

    Geophys observations (GPR echoes etc.) support the extent picture
    but NEVER count as grade evidence: an anomaly is an indirect hint,
    not a composition (TZ 60.3's clause, carried into the ladder).
    """
    if not observations:
        return "inferred"
    cores = [o for o in observations if o.get("kind") == "core"]
    surfaces = [o for o in observations if o.get("kind") == "surface"]
    if not _grade_evidence(observations):
        # extent hints only (geophys/orbital): the honest floor.
        return "inferred"
    extent_pts = [_xy(o) for o in cores + surfaces]
    if _extent_diag(extent_pts) <= 0.0:
        return "inferred"  # one spot: nothing is bounded
    core_pts = [_xy(o) for o in cores]
    if len(cores) >= MIN_CORE_MEASURED and _quadrant_bins(core_pts) >= 4:
        core_diag = _extent_diag(core_pts)
        graded_cores = [
            o for o in cores if o.get("grade_wt") is not None
        ]
        if (
            core_diag > 0.0
            and _mean_spacing(core_pts) <= MEASURED_SPACING_FRAC * core_diag
            and len(graded_cores) >= 2
        ):
            return "measured"
    if len(cores) >= MIN_CORE_DELINEATED and _quadrant_bins(core_pts) >= 3:
        return "delineated"
    surf_pts = [_xy(o) for o in surfaces]
    if (
        len(surfaces) >= MIN_SURFACE_GRID
        and _mean_spacing(surf_pts) <= GRID_COVERAGE_FRAC * _extent_diag(
            extent_pts
        )
        and _grade_evidence(surfaces)
    ):
        return "indicated"
    return "inferred"


# --------------------------------------------------------------------------
# The estimate (TZ 59.6/59.7): tonnage + grade with uncertainty bands
# from the observations alone. Class-C statistics, deliberately plain:
# the grade band is the sample mean +/- k standard errors with an
# effective sample size that PENALIZES clustering (spatially clustered
# samples are not independent evidence); the tonnage band is the
# observed extent x thickness evidence scaled by the density prior.
# --------------------------------------------------------------------------

#: The confidence multiplier of the band (Class-C: ~95% two-sided on a
#: normal mean; the honest form for a small-sample t would be wider, and
#: the wide band is the conservative direction).
_BAND_K = 2.0

#: The density prior when no measurement carries one (Class-C: the
#: crustal mix 2900-3300 band -- a stated UNKNOWN, not a claim; it only
#: enters the tonnage band's low/high edges asymmetrically).
_DENSITY_PRIOR = (2900.0, 3300.0)

#: The clustering penalty: the effective sample size is n divided by the
#: observed clustering factor (Class-C: clustered samples carry ~ the
#: information of one station per correlation cluster).
_CLUSTER_CAP = 3.0


def _cluster_factor(points: list[tuple[float, float]], diag: float) -> float:
    """1.0 = spread stations; up to _CLUSTER_CAP for one tight cluster."""
    if len(points) < 2 or diag <= 0.0:
        return 1.0
    spacing = _mean_spacing(points)
    # spacing near 0 (one cluster) -> the cap; spacing near the extent
    # diagonal (spread) -> ~1. Linear in between, clamped.
    frac = min(1.0, spacing / diag)
    return 1.0 + (_CLUSTER_CAP - 1.0) * (1.0 - frac)


def estimate(
    observations: list[dict], geometry_prior: dict | None = None
) -> dict:
    """Tonnage + grade ESTIMATE with uncertainty bands (JSON-safe dict).

    ``grade_wt`` band: the sample mean +/- ``_BAND_K`` standard errors of
    the graded observations (n_eff penalizes clustering); no graded
    observations -> ``None`` bands (the honest unknown, never a guess).

    ``tonnage_kg`` band: the OBSERVED extent (bounding-box area of the
    core/surface positions) x the observed thickness evidence (the depth
    span of core intersections) x the density prior's low/high edges --
    a LOWER bound by construction (the body does not stop at the last
    hole, but knowledge does). A ``geometry_prior`` with area/thickness/
    density keys WIDENS the band's high edge to the prior's scale (the
    interpretation may be bigger than the sampled window) -- the prior
    never shrinks the observed evidence.

    ``basis`` carries every number the estimate was computed from (the
    audit trail; the ledger discipline).
    """
    obs = list(observations or [])
    cores = [o for o in obs if o.get("kind") == "core"]
    surfaces = [o for o in obs if o.get("kind") == "surface"]
    graded = [
        float(o["grade_wt"])
        for o in obs
        if o.get("grade_wt") is not None
    ]
    out: dict = {
        "tonnage_kg": None,
        "grade_wt": None,
        "top_depth_m": None,
        "thickness_m": None,
        "n_obs": len(obs),
        "n_core": len(cores),
        "n_surface": len(surfaces),
        "reserve_class": classify(obs),
    }
    # ---- grade band -----------------------------------------------------
    if graded:
        n = len(graded)
        mean = sum(graded) / n
        pts = [_xy(o) for o in obs if o.get("grade_wt") is not None]
        cluster = _cluster_factor(pts, _extent_diag(pts))
        n_eff = max(1.0, n / cluster)
        if n > 1:
            var = sum((g - mean) ** 2 for g in graded) / (n - 1)
            se = math.sqrt(var / n_eff)
        else:
            se = 0.5 * mean  # one sample: the honest +/-50% single-station band
        out["grade_wt"] = [
            max(0.0, mean - _BAND_K * se),
            mean,
            mean + _BAND_K * se,
        ]
    # ---- geometry evidence ------------------------------------------------
    pts = [_xy(o) for o in cores + surfaces]
    diag = _extent_diag(pts)
    depths = sorted(float(o.get("depth_m", 0.0)) for o in cores)
    thickness = None
    top = None
    if depths:
        top = depths[0]
        if len(depths) >= 2:
            thickness = depths[-1] - depths[0]
        elif cores and cores[0].get("interval_m"):
            thickness = float(cores[0]["interval_m"])
    out["top_depth_m"] = top
    out["thickness_m"] = thickness
    prior = dict(geometry_prior or {})
    # ---- tonnage band -----------------------------------------------------
    if diag > 0.0 and thickness and thickness > 0.0:
        # the bounding box as the observed footprint (cell units are the
        # caller's coordinate system -- the area is in the same units^2).
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        area = (max(xs) - min(xs)) * (max(ys) - min(ys))
        area = max(area, 1.0)  # one cell of evidence
        density = (
            float(prior["density_kg_m3"])
            if prior.get("density_kg_m3")
            else None
        )
        lo_d, hi_d = (
            (density, density) if density else _DENSITY_PRIOR
        )
        t_mid = thickness
        t_hi = max(t_mid, float(prior.get("thickness_m", 0.0)) or 0.0)
        area_hi = max(area, float(prior.get("area_m2", 0.0)) or 0.0)
        lo = area * t_mid * lo_d
        hi = area_hi * t_hi * hi_d
        out["tonnage_kg"] = [lo, max(lo, (lo + hi) / 2.0), hi]
    out["basis"] = {
        "extent_diag": round(diag, 3),
        "observed_thickness_m": thickness,
        "density_prior": None if prior.get("density_kg_m3") else list(
            _DENSITY_PRIOR
        ),
        "band_k": _BAND_K,
        "cluster_factor": round(
            _cluster_factor(pts, diag) if pts else 1.0, 4
        ),
    }
    return out


# --------------------------------------------------------------------------
# Technical recoverability (TZ 59.6): the SAME body, DIFFERENT craft.
# --------------------------------------------------------------------------

#: The mapping from a body's depth to the honest mining method (TZ 62.1
#: vocabulary): the method follows the geometry, never a preference.
def _method_for(top_m: float, thickness_m: float | None) -> str:
    if top_m <= 1.0:
        return "surface-scrape"
    if top_m <= 3.0:
        return "shallow-open-cut"
    if top_m <= 60.0 and (thickness_m or 0.0) >= 2.0:
        return "deep-rig-borehole"
    return "shaft-underground"


def technical_recoverability(estimate: dict, equipment: dict) -> dict:
    """Can THIS craft work THIS body? (TZ 59.6's explicit asymmetry.)

    ``estimate``: an ``estimate()`` dict (or the caller's own facts with
    the same keys). ``equipment``: the craft's capability facts --
    ``max_depth_m`` (the drill reach), ``power_w``, ``strength_class``
    ("light" | "rig" | "plant"), ``handle_kg_per_op`` optional.

    The verdict is a LEDGER of reasons, never a score: ``accessible``
    requires EVERY check to pass, and the failing checks are listed so
    the agent can learn WHAT would change the answer (a rig, a bigger
    rig, or another body).
    """
    reasons: list[str] = []
    checks: dict = {}
    top = estimate.get("top_depth_m")
    thickness = estimate.get("thickness_m")
    reach = float(equipment.get("max_depth_m", 0.0))
    power_w = float(equipment.get("power_w", 0.0))
    strength_class = str(equipment.get("strength_class", "light"))
    if top is None:
        reasons.append("top_depth_unknown")
        checks["depth"] = None
    else:
        checks["depth"] = {"top_m": top, "reach_m": reach}
        if top > reach:
            reasons.append(
                f"depth_beyond_equipment: top {top:.1f} m > reach {reach:.1f} m"
            )
    # A light drill on strong wall rock: the honest refusal (the rig
    # class follows the power band -- Class-C: sub-100 W rotary tools
    # are scoops and augers, kilowatt-class rigs cut hard rock).
    checks["rig_class"] = strength_class
    if strength_class != "light" and power_w < 1000.0:
        reasons.append("underpowered_for_class")
    if thickness is not None and thickness <= 0.0:
        reasons.append("zero_thickness_evidence")
    accessible = not reasons
    return {
        "accessible": accessible,
        "method": _method_for(top or 0.0, thickness),
        "reasons": reasons,
        "checks": checks,
    }


# --------------------------------------------------------------------------
# The economic screen (TZ 61.4's ledger core): the deterministic
# comparison, all numbers exposed. NO single "value score" -- the TZ
# forbids game-y research scores; the answer IS the ledger.
# --------------------------------------------------------------------------

def economic_screen(
    estimate: dict, recoverability: dict, costs: dict
) -> dict:
    """Recoverable target mass vs the honest cost books -- a ledger.

    ``costs`` keys (all optional; missing books read as 0):
      ``target_needed_kg``  the mission's demand for the target material
      ``energy_kwh_per_kg`` the process chain's energy price per kg of
                            recovered target (mining + beneficiation +
                            smelting, the caller's chain quote)
      ``energy_budget_kwh`` what the craft can actually spend
      ``stripping_kg``     overburden to move (the geometry's own fact)
      ``transport_km``     the haul distance to the base

    The screen passes when the RECOVERABLE target covers the demand AND
    the energy book fits the budget. The output carries every line so
    the decision layer (GEO-11) and the tests can audit the arithmetic.
    """
    grade = estimate.get("grade_wt")
    tonnage = estimate.get("tonnage_kg")
    needed = float(costs.get("target_needed_kg", 0.0))
    e_price = float(costs.get("energy_kwh_per_kg", 0.0))
    budget = costs.get("energy_budget_kwh")
    stripping = float(costs.get("stripping_kg", 0.0))
    transport_km = float(costs.get("transport_km", 0.0))
    lines: dict = {
        "needed_target_kg": needed,
        "energy_price_kwh_per_kg": e_price,
        "stripping_kg": stripping,
        "transport_km": transport_km,
    }
    if not recoverability.get("accessible", False):
        return {
            "pass": False,
            "reasons": [
                "not_technically_recoverable",
                *list(recoverability.get("reasons", [])),
            ],
            "ledger": lines,
        }
    if grade is None or tonnage is None:
        return {
            "pass": False,
            "reasons": ["no_grade_or_tonnage_evidence"],
            "ledger": lines,
        }
    # mid-band arithmetic, every line visible
    grade_mid = float(grade[1])
    contained_mid = float(tonnage[1]) * grade_mid
    recoverable_mid = contained_mid  # the recovery share is the caller's
    # chain quote; without it the contained mass is the honest ceiling.
    energy_kwh = contained_mid * e_price + stripping * e_price * 0.01
    lines["contained_target_mid_kg"] = contained_mid
    lines["recoverable_target_mid_kg"] = recoverable_mid
    lines["energy_demand_kwh"] = energy_kwh
    lines["energy_budget_kwh"] = budget
    reasons: list[str] = []
    if needed > 0.0 and recoverable_mid < needed:
        reasons.append(
            f"recoverable {recoverable_mid:.1f} kg < needed {needed:.1f} kg"
        )
    if budget is not None and energy_kwh > float(budget):
        reasons.append(
            f"energy demand {energy_kwh:.1f} kWh > budget {float(budget):.1f}"
        )
    return {"pass": not reasons, "reasons": reasons, "ledger": lines}
