"""GEO-5 (TZ-PLANETARY-GEOLOGY): the geological memory and hypotheses.

The agent's KNOWLEDGE MAP: what the craft BELIEVES about the ground,
built and refined ONLY from its own measurements (the stage's
completion criterion: the AI autonomously builds and refines a
geological model from its own measurements). The layer- truth firewall
is absolute: nothing here ever reads world state; the inputs are the
GEO-4 observation stream (a measurement or its absence) and the
world's one-shot CONTACT verdicts (spec 9.2 -- the drill's own words,
delivered as last_result feedback). Every belief carries its
provenance grade through sensing.knowledge_grade().

The statistics (all closed-form, no sampling, no RNG):

- MEASUREMENT UPDATE: Normal-Normal conjugacy. The GEO-4 mast model
  (sensing.mast_window_state) says reading | true ~ N(true_blur, s_i)
  with s_i^2 = (SIGMA_REL * reading)^2 + SIGMA_ABS^2 (the relative
  counting noise + the dark floor). The belief is about the cell's
  OWN truth; the footprint's neighbor-mixing (the 0.05/0.90/0.05
  halo, both axes) is carried as ONE extra variance term
  MIST_SIGMA_FRAC -- the honest conservative inflation (the neighbors
  are unknowns the blur drags in). Posterior precision weighting,
  mean clamped at >= 0: an abundance is a nonnegative quantity.
- CENSORING (a cell in range NOT reported): the classic
  below-detection-limit treatment of analytical chemistry -- a
  left-censored observation is filled at HALF the limit with an
  INFLATED variance (the conventional LOD/2 substitution, stated as
  the crude but standard moment estimator for censored geochemical
  data). A censored cell whose prior sat well ABOVE the limit is a
  CONTRADICTION (an expected detection that did not fire): the mean
  drops by the fill, the variance is widened further and the cell is
  flagged for a RE-MEASUREMENT -- the belief does not silently eat
  the conflict.
- P-USABLE: the posterior probability the cell's own truth clears the
  economic line (MIN_USABLE_ABUNDANCE) -- THE decision quantity. The
  prospector commits to travel at P >= P_COMMIT and re-measures in
  place inside the doubt band: it does not walk to noise.
- HYPOTHESES: a deposit-extent hypothesis is a CONNECTED cluster of
  cells whose P-usable clears P_OPEN -- the prospector's own claim
  about where a field lies. A hypothesis is OPEN until the world
  speaks: a successful drill op CONFIRMS it, a contact refusal
  (cell_depleted / no_yield on the target) REFUTES that cell (and the
  hypothesis when every member is refuted). A refuted hypothesis is
  recorded and its cells blacklisted -- the wrong-hypothesis cost is
  the wasted trip the world charged (TZ section 43: a wrong
  hypothesis must be able to lead to failure -- and it does).
- EXPLORATION VALUE: the expected information gain of observing a
  cell scales with its POSTERIOR VARIANCE and with how close its mean
  sits to the decision line (the value of a measurement is highest
  where the decision is most doubtful): EV = var * p(1-p) -- the
  Bernoulli variance of the commit decision itself, the honest
  scalar value-of-information proxy.

VKL (canon 29): beliefs and hypotheses are UNVERIFIED knowledge (the
craft's own estimates, never the world's words); contact verdicts
are VERIFIED (the world said them); visited worlds are OBSERVED. The
ship-level knowledge map (worlds' richness estimates) rides
ai_memory["geo_worlds"] and inherits ONLY through the policy-aware
VKL channel (verified_only drops it; all_with_mutation mutates it) --
knowledge about one planet never transfers as generic knowledge to
another body (TZ 43: the entry's key IS the applicability check).

Determinism (I-3/I-5): pure functions over (store, observation) -- no
RNG, no clocks; the same observation sequence builds the identical
store; to_dict/from_dict are JSON-safe (the save rides the brain).
"""

from __future__ import annotations

import math
import os
from collections import deque
from dataclasses import dataclass, field

from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.world import sensing
from vnp_sim.world.ore_deposits import PHASE_TARGETS

# The neighbor-mixing share of the mast footprint (0.05 + 0.05 halo on
# each separable axis, both directions -- a conservative bound on how
# much a reading is the NEIGHBORS' signal rather than the cell's own).
MIST_SIGMA_FRAC = 0.20

# The half-LOD fill's variance inflation: a censored reading carries
# LESS information than a real number (the analytical-chemistry
# convention uses LOD/2 as the point fill; the 2x band is the honest
# uncertainty of that substitution).
CENSOR_VAR_MULT = 2.0

# The prior a fresh cell carries before any measurement: uninformative
# on the abundance scale (mean 0, variance wide) -- no invented ore.
PRIOR_MEAN = 0.0
PRIOR_VAR = (4.0 * sensing.MAST_LOD) ** 2  # wide: covers the reportable band

# The decision quantities (the prospector's policy, not magic):
P_COMMIT = 0.60  # travel/standing-mine bar on P(usable)
P_OPEN = 0.50  # a cell joins a hypothesis at this P(usable)
RECHECK_VAR = 4.0  # the contradiction-widened variance floor

# Hypothesis bookkeeping caps (the knowledge map stays bounded).
MAX_HYPOTHESES = 64
MAX_CELLS = 4096
# GEO-11 slice 2 (night 67): the bounded MEASUREMENT LOG -- the store's
# own record of the observations that BUILT it (mast windows on the
# decision-relevant cells, laboratory runs, contact verdicts, geophysics
# anomalies), each entry a compact provenance-carrying dict. The log is
# the EVIDENCE BASE the structure-level hypotheses cite (TZ 61.3: a
# hypothesis must carry its proof, not just a probability) and the
# source the LLM advice seam publishes (TZ 61.5).
LOG_CAP = 128
#: Evidence records cited per hypothesis (the most recent; bounded).
EVIDENCE_CAP = 24
#: Anomaly labels attached per structure (deduped by label; bounded).
ANOMALY_CAP = 8
# The orbital survey's PUBLISHED catalogue size: the strongest K
# anomalies the pass reports (a real survey publishes a ranked catalogue,
# not every pixel above the detection limit -- the full pixel map stays
# in the ship's archive; the prospector's working memory carries the
# catalogue).
ORBITAL_CATALOGUE = 256

# ---------------- GEO-11 slice 1: the laboratory evidence ladder ----------------
#
# TZ 61 (night 67): the LABORATORY results are observations too -- a
# recovered sample is CONTACT-class ground truth OF ITS OWN KIND (the
# scoop/drill touched the ground; GEO-4/5's ladder: only contact awards
# 'confirmed'), but the contact is METHOD-BOUNDED: an instrument cannot
# confirm what it cannot see. The per-method sight table is the honest
# ladder -- XRF quantifies ELEMENTS/oxides and makes NO mineralogical
# claim, XRD sees CRYSTALLINE phases (amorphous material is invisible,
# no element quantification), TGA/MOISTURE see WATER release bands,
# DENSITY sees bulk physical properties. A method's result therefore
# confirms the cell's claim ONLY when the claim is ABOUT a component
# the method sees.
LAB_METHOD_SIGHT: dict[str, tuple[str, ...]] = {
    "XRF": ("elements",),
    "XRD": ("mineralogy",),
    "TGA": ("water",),
    "MOISTURE": ("water",),
    "DENSITY": ("bulk",),
}

#: What each spectral kind's USABILITY claim is ABOUT, and therefore
#: which evidence component can confirm it (the per-method ladder's
#: decision half: a metal-ore claim is elemental -> only XRF confirms
#: it; a silicates claim is mineralogical -> only XRD; the regolith's
#: useful component is its extractable water -> TGA/MOISTURE).
KIND_CLAIM: dict[str, str] = {
    "metal_ore": "elements",
    "silicates": "mineralogy",
    "regolith": "water",
}

#: The prior on a component's SHARE (wt% of the sample): uninformative
#: on the wt% scale -- no invented ore (the lab share posterior is kept
#: SEPARATE from the mast's kg posterior: a share and a mass are two
#: different measurands, never mixed into one number).
SHARE_PRIOR_MEAN = 0.0
SHARE_PRIOR_VAR = 50.0 ** 2  # wide: covers the whole 0-100 wt% band


def _routed_phases() -> frozenset[str]:
    """The phases the PUBLISHED route table marks as ore carriers.

    Engineering knowledge (world/ore_deposits.PHASE_TARGETS -- the
    plant's spec sheet, published facts): which minerals CARRY a
    target is process knowledge, never a planet's secret.
    """
    return frozenset(PHASE_TARGETS)


def _site_of(result: dict) -> tuple[int, int] | None:
    """The measurement's site cell, parsed from its OWN provenance.

    The provenance chain carries ``site=(x,y)`` (sampling.py's site
    label); a record without a parseable site is skipped -- never
    guessed onto a cell.
    """
    for entry in result.get("provenance") or ():
        tag = str(entry)
        if not tag.startswith("site="):
            continue
        body = tag[5:].strip("()")
        parts = body.split(",")
        if len(parts) == 2:
            try:
                return (int(parts[0]), int(parts[1]))
            except ValueError:
                return None
    return None


def _component_reading(result: dict) -> tuple[str, float, bool]:
    """(component, share reading wt%, censored?) of one lab result.

    The reading is the instrument's OWN published number (the raw /
    interpretation blocks), never a re-derivation from truth:
    XRF -> the published total-Fe head line (the elemental claim's
       quantifier; a None reading = no metal above the LOD -> censored);
    XRD -> the sum of the reported phases the ROUTE TABLE marks as ore
       carriers (which minerals carry a target is published engineering
       knowledge); a sample whose crystalline total is EMPTY is amorphous
       blind -- censored, never read as barren;
    TGA -> the sum of the reported water bands (free + structural);
    MOISTURE -> the free-water bake-out number;
    DENSITY -> no share claim at all (bulk properties only).
    """
    method = str(result.get("method", ""))
    raw = result.get("raw") or {}
    interp = result.get("interpretation") or {}
    if method == "XRF":
        fe = interp.get("fe_total_wt_pct")
        if fe is None or float(fe) <= 0.0:
            return "elements", 0.0, True
        return "elements", float(fe), False
    if method == "XRD":
        phases = raw.get("phases_wt_pct") or {}
        total = float(raw.get("crystalline_reported_total_wt_pct") or 0.0)
        if total <= 0.0 and not phases:
            # amorphous blindness: the unreported remainder is UNCLAIMED
            return "mineralogy", 0.0, True
        routed = _routed_phases()
        share = sum(float(v) for pid, v in phases.items() if pid in routed)
        return "mineralogy", share, False
    if method == "TGA":
        bands = raw.get("bands_wt_pct") or {}
        if not bands:
            return "water", 0.0, True
        free = float(interp.get("free_water_wt_pct") or 0.0)
        structural = float(interp.get("structural_water_wt_pct") or 0.0)
        return "water", max(0.0, free + structural), False
    if method == "MOISTURE":
        free = interp.get("free_water_wt_pct")
        if free is None:
            return "water", 0.0, True
        return "water", float(free), False
    return "bulk", 0.0, True


@dataclass
class CellBelief:
    """One cell's posterior: what the craft believes about one tile."""

    mean: float = PRIOR_MEAN
    var: float = PRIOR_VAR
    n_meas: int = 0
    last_window: int = -1  # the last integration window that UPDATED it
    grade: str = sensing.KNOWLEDGE_INFERRED
    recheck: bool = False  # a contradiction awaits a fresh measurement
    kind: str = "unknown"  # the last reported spectral kind
    refuted: bool = False  # the world's drill verdict blacklisted it
    # GEO-11 slice 1 (night 67): the LABORATORY evidence -- a recovered
    # sample's contact knowledge, kept per COMPONENT (the method ladder:
    # XRF's elements, XRD's mineralogy, TGA's water never cross-confirm).
    # ``lab_share`` -- component -> (share mean wt%, var); ``lab_seen`` --
    # METHOD -> the best grade that method's contact evidence reached
    # ('confirmed' = a real detection; 'censored' = the method looked and
    # its own LOD hid everything) -- the ladder is PER-METHOD, so the
    # bookkeeping is too; ``lab_window`` -- the last ingested result's
    # tick (the exactly-once guard, the mast window's analog).
    # Additive: an old pickle resumes with empty lab fields.
    lab_share: dict[str, tuple[float, float]] = field(default_factory=dict)
    lab_seen: dict[str, str] = field(default_factory=dict)
    lab_window: int = -1

    def to_dict(self) -> dict:
        return {
            "mean": round(self.mean, 3),
            "var": round(self.var, 6),
            "n_meas": self.n_meas,
            "last_window": self.last_window,
            "grade": self.grade,
            "recheck": self.recheck,
            "kind": self.kind,
            "refuted": self.refuted,
            # GEO-11: the lab evidence (JSON-safe: tuples -> lists).
            "lab_share": {
                k: [round(v[0], 4), round(v[1], 6)]
                for k, v in sorted(self.lab_share.items())
            },
            "lab_seen": dict(sorted(self.lab_seen.items())),
            "lab_window": self.lab_window,
        }

    @classmethod
    def from_dict(cls, d: dict) -> CellBelief:
        lab_share: dict[str, tuple[float, float]] = {}
        for key, pair in (d.get("lab_share") or {}).items():
            try:
                lab_share[str(key)] = (float(pair[0]), max(1e-6, float(pair[1])))
            except (TypeError, ValueError, IndexError):
                continue
        return cls(
            mean=float(d.get("mean", PRIOR_MEAN)),
            var=max(1e-6, float(d.get("var", PRIOR_VAR))),
            n_meas=int(d.get("n_meas", 0)),
            last_window=int(d.get("last_window", -1)),
            grade=str(d.get("grade", sensing.KNOWLEDGE_INFERRED)),
            recheck=bool(d.get("recheck", False)),
            kind=str(d.get("kind", "unknown")),
            refuted=bool(d.get("refuted", False)),
            lab_share=lab_share,
            lab_seen={
                str(k): str(v) for k, v in (d.get("lab_seen") or {}).items()
            },
            lab_window=int(d.get("lab_window", -1)),
        )


def update_from_lab(
    belief: CellBelief, result: dict, tick: int
) -> CellBelief:
    """One LABORATORY result as a contact observation (GEO-11, TZ 61).

    The update runs in the spirit of the mast rules: a Normal-Normal
    precision-weighted step on the component's SHARE posterior with the
    instrument's OWN published error band as the measurement sigma, a
    censored reading filled at LOD/2 with the inflated variance, the
    mean clamped at >= 0 -- but the KNOWLEDGE LADDER is per-method: the
    sample is contact-class ONLY for the components the method SEES
    (LAB_METHOD_SIGHT); a detection confirms the cell's claim when the
    claim is ABOUT a seen component (KIND_CLAIM), and a censoring of
    the claim's component on a confidently-usable cell is a
    CONTRADICTION -> the recheck flag (the map arbitrates, it never
    silently eats the conflict -- and a censored spot sample is NEVER
    a refutation: one below-LOD aliquot does not kill a cell only the
    world's drill verdict can).
    """
    rtick = int(result.get("tick", tick))
    if rtick <= belief.lab_window or belief.refuted:
        return belief
    method = str(result.get("method", ""))
    sight = LAB_METHOD_SIGHT.get(method, ())
    component, reading, censored = _component_reading(result)
    belief.lab_window = rtick
    if component not in sight and component != "bulk":
        # defensive: the reading's component must be inside the method's
        # own sight table (a mismatch is a caller bug -- skip, never
        # invent evidence the instrument does not carry)
        return belief
    lod = float(result.get("detection_limit") or 0.0)
    band = abs(float(result.get("error_band_pct") or 10.0)) / 100.0
    if component == "bulk":
        # GEO-11 slice 2: a bulk-properties run (DENSITY: bulk density +
        # porosity) is REAL contact evidence -- the method's run is
        # recorded so the revision machinery sees it -- but it carries
        # NO wt% share claim, so the share conjugate never fires (a
        # density and a modal share are different measurands, the
        # mast-vs-lab discipline). The label stays the conservative
        # 'censored': the map holds no share evidence from it.
        belief.lab_seen[method] = "censored"
        return belief
    if component in sight:
        share = belief.lab_share.get(component, (SHARE_PRIOR_MEAN, SHARE_PRIOR_VAR))
        claim = KIND_CLAIM.get(belief.kind)
        if censored:
            fill = 0.5 * lod
            v_fill = max((fill * band) ** 2, (0.5 * lod) ** 2, 1e-6) \
                * CENSOR_VAR_MULT
            w_prior = 1.0 / share[1]
            w_fill = 1.0 / v_fill
            mean = (w_prior * share[0] + w_fill * fill) / (w_prior + w_fill)
            var = 1.0 / (w_prior + w_fill)
            # The contradiction rule (update_censored's analog): the
            # claim's component came back below the LOD while the cell
            # is confidently usable and the share prior sat well above
            # the limit -> flag, never swallow.
            if component == claim and p_usable(belief) >= P_COMMIT \
                    and share[0] >= 2.0 * max(lod, 1.0):
                belief.recheck = True
            belief.lab_share[component] = (max(0.0, mean), max(1e-6, var))
            belief.lab_seen[method] = "censored"
        else:
            v_meas = max((reading * band) ** 2, (0.5 * lod) ** 2, 1e-6)
            w_prior = 1.0 / share[1]
            w_meas = 1.0 / v_meas
            mean = (w_prior * share[0] + w_meas * reading) / (w_prior + w_meas)
            var = 1.0 / (w_prior + w_meas)
            belief.lab_share[component] = (max(0.0, mean), max(1e-6, var))
            # A DETECTION is contact-class for what the method sees: the
            # method's evidence is 'confirmed'... and it confirms the
            # CELL's claim only when the claim is about a component the
            # method sees (the per-method ladder -- XRF never confirms a
            # mineralogy claim, XRD never quantifies an elemental one).
            belief.lab_seen[method] = sensing.KNOWLEDGE_CONFIRMED
            if component == claim and belief.grade != sensing.KNOWLEDGE_CONFIRMED:
                belief.grade = sensing.KNOWLEDGE_CONFIRMED
    return belief


@dataclass
class Hypothesis:
    """The prospector's claim: a connected cluster of believed ore.

    GEO-11 slice 2 (night 67, TZ 61.3) -- the STRUCTURE level, an
    additive extension of the slice-1 record (the cell-level verdict
    fields and their semantics are untouched; the slice-1 states
    open/confirmed/refuted keep their exactly-one meaning, the new
    partial/contradictory statuses only ever get DERIVED, never
    overwrite a refutation):

    ``anomalies``
        The indirect-instrument anomaly labels attached to this
        structure (magnetometer / GPR at its cells) -- the coherent
        anomaly evidence that opened or reinforced the claim.
    ``spent_kj`` / ``spent_ops``
        The agent's OWN estimated price of the operations the map's
        record shows were spent on this structure (laboratory runs at
        their published spec energies + contact verdicts at the
        conservative ground-op bound). A REFUTED hypothesis keeps this
        price forever: the wrong-hypothesis cost is the record itself
        (TZ 61.3 -- wrong hypotheses are never deleted).
    ``evidence``
        The measurement records (from the store's bounded log) whose
        sites lie inside the structure -- the proof base, derived at
        every hypothesis refresh, capped at EVIDENCE_CAP.
    """

    cells: tuple[tuple[int, int], ...]
    born_window: int
    state: str = "open"  # open | confirmed | refuted | partial | contradictory
    confirmed: tuple[tuple[int, int], ...] = ()
    refuted: tuple[tuple[int, int], ...] = ()
    # GEO-11 slice 2 (additive; old pickles resume with the defaults):
    anomalies: tuple[str, ...] = ()
    spent_kj: float = 0.0
    spent_ops: int = 0
    evidence: tuple[dict, ...] = ()

    def to_dict(self) -> dict:
        return {
            "cells": [list(c) for c in self.cells],
            "born_window": self.born_window,
            "state": self.state,
            "confirmed": [list(c) for c in self.confirmed],
            "refuted": [list(c) for c in self.refuted],
            # GEO-11 slice 2: the structure-level book (additive).
            "anomalies": list(self.anomalies),
            "spent_kj": round(self.spent_kj, 3),
            "spent_ops": int(self.spent_ops),
        }

    @classmethod
    def from_dict(cls, d: dict) -> Hypothesis:
        return cls(
            cells=tuple(tuple(c) for c in d.get("cells", ())),
            born_window=int(d.get("born_window", 0)),
            state=str(d.get("state", "open")),
            confirmed=tuple(tuple(c) for c in d.get("confirmed", ())),
            refuted=tuple(tuple(c) for c in d.get("refuted", ())),
            anomalies=tuple(str(a) for a in d.get("anomalies", ())),
            spent_kj=max(0.0, float(d.get("spent_kj", 0.0))),
            spent_ops=max(0, int(d.get("spent_ops", 0))),
        )


def contact_energy_bound_kj() -> float:
    """The CONSERVATIVE energy estimate of one ground-contact op.

    The same published-spec arithmetic the survey brain prices its
    drill proposals with (the rover drill at the hardest documented
    crust strength; the estimate over-budgets, never under). The
    structure book uses it to price the CONTACT verdicts a hypothesis
    cost the agent -- the wrong-hypothesis price is measured in the
    operations the map's own record shows were spent on it (TZ 61.3:
    a refuted hypothesis must stay in the book WITH its cost, never
    a silent delete). Mast windows are passive and price zero.
    """
    from vnp_sim.world import sampling

    rate = sampling.penetration_rate_m_per_min(150.0, sampling.ROVER_DRILL.power_w)
    if rate <= 1e-9:
        return float(sampling.ROVER_DRILL.power_w * 60.0)
    minutes = sampling.ROVER_DRILL.max_depth_m / rate
    return sampling.ROVER_DRILL.power_w * minutes * 60.0 / 1000.0


# ---------------- The statistics (pure functions) ----------------


def _instrument_var(reading: float) -> float:
    """The mast's measurement variance around one reading.

    The relative counting noise on the signal + the dark floor + the
    neighbor-mixing share (the halo the footprint drags in -- the
    cell's own truth is not the whole reading).
    """
    sig = sensing.MAST_SIGMA_REL * abs(reading)
    return sig * sig + sensing.MAST_SIGMA_ABS * sensing.MAST_SIGMA_ABS


def _mix_var(mean: float) -> float:
    """The neighbor-mixing variance around the belief's mean."""
    sig = MIST_SIGMA_FRAC * abs(mean)
    return sig * sig


def p_usable(belief: CellBelief, threshold: float = MIN_USABLE_ABUNDANCE) -> float:
    """P(the cell's OWN truth >= threshold) under the Normal posterior."""
    if belief.refuted:
        return 0.0
    sd = math.sqrt(belief.var)
    if sd <= 1e-12:
        return 1.0 if belief.mean >= threshold else 0.0
    z = (belief.mean - threshold) / sd
    # Phi(z) via erf (machine-stable scalar form).
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def update_from_reading(
    belief: CellBelief, reading: float, window: int, kind: str | None = None
) -> CellBelief:
    """One integration window's MEASURED reading (Normal-Normal conjugate).

    Coherence (GEO-4): repeated looks inside the SAME window are one
    integration -- the update fires once per window (last_window is
    the guard; a same-window call is a no-op). The conjugate step is
    precision weighting; the instrument variance uses the READING
    (the noise model scales with the signal) plus the mixing term.
    """
    if window == belief.last_window or belief.refuted:
        return belief
    v_meas = _instrument_var(reading) + _mix_var(belief.mean)
    w_prior = 1.0 / belief.var
    w_meas = 1.0 / v_meas
    mean = (w_prior * belief.mean + w_meas * reading) / (w_prior + w_meas)
    var = 1.0 / (w_prior + w_meas)
    belief.mean = max(0.0, mean)
    belief.var = max(1e-6, var)
    belief.n_meas += 1
    belief.last_window = window
    belief.recheck = False  # a fresh measurement answered the doubt
    if kind is not None:
        belief.kind = str(kind)
    # A detection is REMOTE evidence: the grade may rise to 'indicated'
    # (sensing.knowledge_grade -- never 'confirmed'; only contact does).
    if belief.grade == sensing.KNOWLEDGE_INFERRED:
        belief.grade = sensing.knowledge_grade("mast")
    return belief


def update_censored(belief: CellBelief, window: int) -> CellBelief:
    """One integration window's SILENCE: the cell was in range, not reported.

    The below-detection-limit convention: fill at LOD/2 with the
    inflated variance (a censored point is weaker evidence than a
    number). A prior that sat clearly ABOVE the limit is a
    CONTRADICTION (an expected detection did not fire): the variance
    is widened to the recheck floor and the cell is flagged -- the
    next window's measurement must arbitrate, the store never
    silently eats the conflict.
    """
    if window == belief.last_window or belief.refuted:
        return belief
    fill = 0.5 * sensing.MAST_LOD
    v_fill = _instrument_var(fill) * CENSOR_VAR_MULT + _mix_var(belief.mean)
    expected = p_usable(belief, sensing.MAST_LOD)
    contradiction = expected >= 0.9 and belief.n_meas > 0
    w_prior = 1.0 / belief.var
    w_fill = 1.0 / v_fill
    mean = (w_prior * belief.mean + w_fill * fill) / (w_prior + w_fill)
    var = 1.0 / (w_prior + w_fill)
    belief.mean = max(0.0, mean)
    belief.var = max(RECHECK_VAR if contradiction else 1e-6, var)
    belief.n_meas += 1
    belief.last_window = window
    belief.recheck = contradiction
    return belief


def seed_orbital(reading: float) -> CellBelief:
    """A cell seeded from the craft's OWN orbital survey (coarse-to-fine).

    The ship measured the planet from orbit before committing to the
    landing site (GEO-4); the lander carried that map down. The
    footprint is 7x7 cells -- one orbital reading smears 49 tiles, so
    the seeded mean is the box value and the variance is the
    orbital noise PLUS an honest wide term for the sub-footprint
    spread (the core-vs-margin structure the box cannot resolve).
    Grade 'indicated': a remote detection, never confirmed.
    """
    sig_o = sensing.ORBITAL_SIGMA_REL * reading + sensing.ORBITAL_SIGMA_ABS
    sig_o += 0.75 * max(reading, sensing.ORBITAL_LOD)  # the sub-footprint spread
    return CellBelief(
        mean=max(0.0, float(reading)),
        var=max(1.0, sig_o * sig_o),
        n_meas=0,
        last_window=-1,
        grade=sensing.knowledge_grade("orbital"),
        recheck=False,
        kind="unknown",
        refuted=False,
    )


def observation_value(belief: CellBelief) -> float:
    """The expected information gain of measuring this cell once more.

    var * p(1-p): the posterior uncertainty TIMES the Bernoulli
    variance of the commit decision at the current belief -- a
    measurement is worth the most where the decision is most in
    doubt (a cell believed surely-usable or surely-barren teaches
    nothing; a marginal one can flip the plan).
    """
    p = p_usable(belief)
    return belief.var * p * (1.0 - p)


# ---------------- GEO-11 slice 2 (night 67): the closed-form VOI pieces ----------------
#
# TZ 61.2: the planner needs the expected uncertainty reduction of ONE
# MORE observation in decision-relevant terms. Three pure closed forms
# (no sampling, no RNG -- the same discipline as the rest of the map):


def window_resolution(belief: CellBelief) -> float:
    """The share of the cell's remaining kg-doubt one more mast window resolves.

    The conjugate expectation: one more integration window lands a
    measurement with variance v = instrument(mean) + neighbor-mixing,
    collapsing var -> var*v/(var+v); the resolved share is therefore
    var/(var+v). A fresh wide cell learns almost everything from one
    window; a cell already tighter than the mast's own noise model is
    WINDOW-SATURATED (the remote instrument has nothing left to say;
    only contact evidence can move it). This is the honest FREE
    alternative every paid survey option must beat (TZ 61.2: the paid
    measurement is weighed against what the free instrument already
    resolves -- 'investigate nothing' can be the honest verdict).
    """
    v = _instrument_var(belief.mean) + _mix_var(belief.mean)
    return belief.var / (belief.var + v)


def p_above(mean: float, var: float, lod: float) -> float:
    """P(a Normal quantity sits above the limit) -- the detection probability.

    Used on a component's SHARE posterior against a method's own
    published LOD: the honest probability the next analysis run
    DETECTS rather than censors (the two outcomes price differently
    in the planner's books -- a detection confirms, a censor flags or
    suspends).
    """
    sd = math.sqrt(max(var, 1e-12))
    z = (mean - lod) / sd
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def truncated_mean(mean: float, var: float, lod: float) -> float:
    """E[quantity | quantity > lod] under the Normal posterior.

    The planner's DETECT-outcome book: conditional on the method
    seeing something, this is the honest expected reading (the
    truncated-normal mean; a wide uninformative prior honestly books
    a wide optimistic band -- the ANALYSIS is what narrows it, which
    is exactly why the analysis carries value).
    """
    sd = math.sqrt(max(var, 1e-12))
    z = (lod - mean) / sd
    tail = 0.5 * (1.0 - math.erf(z / math.sqrt(2.0)))
    if tail < 1e-12:
        return max(mean, lod)
    phi = math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)
    return mean + sd * phi / tail


def lab_conflict(belief: CellBelief) -> bool:
    """The per-cell LABORATORY contradiction (TZ 61.3's 'contradictory
    measurements').

    The honest one-rule pattern: the claim component has a REAL
    contact detection (XRF quantified the metal) while the phase that
    must PHYSICALLY host it came back censored (XRD reports no
    crystalline carrier -- amorphous-blind, the unreported remainder
    unclaimed). The metal is seen; its mineral host is not: an
    internally conflicting composition claim. The map never silently
    eats it -- the structure book flags the conflict and the revision
    machinery prices the cheap disambiguating look.
    """
    if belief.refuted:
        return False
    if KIND_CLAIM.get(belief.kind) != "elements":
        return False  # the conflict is the elemental-claim/carrier pattern
    return (
        belief.lab_seen.get("XRF") == "confirmed"
        and belief.lab_seen.get("XRD") == "censored"
    )


# ---------------- The knowledge map ----------------


@dataclass
class BeliefStore:
    """The craft's geological knowledge map: cells + hypotheses.

    PURE data + pure functions: no world access, no RNG, no clocks.
    The rover brain owns one store per surface; the save rides the
    brain dict (to_dict/from_dict, JSON-safe).
    """

    cells: dict[tuple[int, int], CellBelief] = field(default_factory=dict)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    # The contact-verdict counters (the drill's words, VKL-verified).
    confirmed_total: int = 0
    refuted_total: int = 0
    # GEO-11 slice 2 (night 67, additive; old pickles resume empty):
    # ``log`` -- the bounded MEASUREMENT LOG (the evidence base, TZ
    # 61.3/61.5); ``mast_log_window`` / ``geophys_window`` -- the
    # exactly-once guards for the high-volume passive streams (the
    # coherence precedent: one record per integration window, never
    # per poll).
    log: list[dict] = field(default_factory=list)
    mast_log_window: int = -1
    geophys_window: int = -1
    # PERF (night 68, the orchestrator's fix): the mast-index over the
    # bounded log -- a deque of per-mast "non-mast records before me"
    # gaps so the LOG_CAP trim finds the earliest mast in O(1) instead
    # of rebuilding the whole list on every overflowing append (the
    # 12-31 profile: 1.4M appends x the O(LOG_CAP) rebuild = ~80 s of
    # a 150 s gated window, 183M list.append calls). DERIVED state:
    # never serialized, rebuilt lazily (old pickles resume, then the
    # first gated append rebuilds in O(len(log))); invalidated (set
    # None) whenever the front of the log shifts wholesale (the
    # all-scarce fallback trim). ``_mast_pending`` -- the non-mast
    # records appended since the last mast (the next mast's gap).
    _mast_gaps: deque[int] | None = field(
        default=None, compare=False, repr=False
    )
    _mast_pending: int = field(default=0, compare=False, repr=False)
    # Set when a real update landed (a new-window measurement, a
    # censoring, a contact verdict) -- refresh_hypotheses only runs
    # when the map actually changed, never per poll.
    dirty: bool = field(default=False, compare=False)

    # -- ingestion ---------------------------------------------------

    def _log_append(self, record: dict) -> None:
        """Append one measurement record to the bounded evidence log.

        GATED (VON_SURVEY_BRAIN, the lazy env read -- the canonical
        helper is survey_brain.survey_brain_active; duplicated here
        only because survey_brain imports THIS module, and read lazily
        so tests monkeypatch the env exactly like the gate they
        already know): the default-off runtime corpus never fills the
        log, so the legacy saves and trajectories stay byte-identical
        (the additive to_dict keys ride empty, the slice-1 'declined'/
        'lab_done' precedent).

        The log is the store's OWN memory of what it measured (the
        provenance the structure hypotheses cite and the LLM advice
        seam publishes). Bounded: at the cap the OLDEST 'mast' records
        go first (the passive stream is high-volume and re-derivable
        from the map; laboratory runs, contact verdicts and geophysics
        anomalies are the scarce decision evidence and survive the
        trim). Deterministic: the trim scans in list order.
        """
        self._log_extend((record,))

    def _log_extend(self, records: tuple[dict, ...] | list[dict]) -> None:
        """Append a BATCH of measurement records; ONE trim pass after.

        PERF (night 70, the orchestrator's fix -- the registered
        volume candidate, the night-67/68/69 precedent): the mast
        stream's integration window appends a LOG_CAP-scale batch per
        poll (measured 5,106,562 _log_append calls = 26.5 s of the
        150-s gated window; the store itself holds only LOG_CAP=128
        records -- virtually every append was ALSO a trim). The batch
        form does the same selection ONCE: the end state is IDENTICAL
        to the per-record loop (proven over all three regimes -- the
        mast-sufficient case drops exactly the first ``overflow``
        masts in list order, exactly the masts the per-record loop
        dropped one per overflowing append; the scarce case keeps the
        last LOG_CAP after the same mast-first exhaustion; the
        no-trim case notes the index per record in the same order).
        Nothing reads the log between one batch's records (the mast
        block is one code path; the readers -- the refresh, the advice
        seam, save -- all run after it returns), so the intermediate
        states were never observable. The derived mast index shifts
        with every drop: invalidated once per batch, rebuilt lazily
        on the next trim (the existing night-68 mechanism).
        """
        if os.environ.get("VON_SURVEY_BRAIN", "0") != "1":
            return  # the default-off corpus never fills the log
        self.log.extend(records)
        overflow = len(self.log) - LOG_CAP
        if overflow <= 0:
            for rec in records:
                self._mast_index_note(rec)
            return
        # ONE trim pass: the earliest ``overflow`` masts in list order
        # go first (the per-record loop's own selection, computed once).
        kept: list[dict] = []
        dropped = 0
        for rec in self.log:
            if dropped < overflow and rec.get("kind") == "mast":
                dropped += 1
                continue
            kept.append(rec)
        if len(kept) > LOG_CAP:
            # still over (a log short of masts): the wholesale fallback
            # keeps the LAST LOG_CAP -- exactly the per-record loop's
            # own ``del log[:len-LOG_CAP]`` after its mast exhaustion.
            kept = kept[-LOG_CAP:]
        self.log[:] = kept
        # the positions shifted: the index invalidates and rebuilds
        # lazily on the next trim (the wholesale-drop precedent).
        self._mast_gaps = None
        self._mast_pending = 0

    def _mast_index_note(self, record: dict) -> None:
        """Maintain the mast index across one append (O(1))."""
        if record.get("kind") != "mast":
            # a non-mast record: it widens the gap after the last mast
            self._mast_pending += 1
            return
        if self._mast_gaps is not None:
            self._mast_gaps.append(self._mast_pending)
        self._mast_pending = 0

    def _rebuild_mast_index(self) -> None:
        """Rebuild the derived mast index from the log (O(len(log)))."""
        gaps: deque[int] = deque()
        pending = 0
        for rec in self.log:
            if rec.get("kind") == "mast":
                gaps.append(pending)
                pending = 0
            else:
                pending += 1
        self._mast_gaps = gaps
        self._mast_pending = pending

    def _evict_for(self, cell: tuple[int, int]) -> None:
        """Make room for one new cell at the rank cap.

        Eviction is by VALUE, never by arrival: the lowest-P(usable)
        belief without a lesson on it goes first (refuted cells -- the
        expensive lessons -- and unresolved conflicts and confirmed
        contacts are never evicted). Evicts down to the cap boundary;
        a map of ONLY lessons and strong claims refuses politely rather
        than drop knowledge.
        """
        if cell in self.cells:
            return
        while len(self.cells) >= MAX_CELLS:
            worst = None
            worst_p = 2.0
            for c, b in self.cells.items():
                if b.refuted or b.recheck or b.grade == sensing.KNOWLEDGE_CONFIRMED:
                    continue
                p = p_usable(b)
                if p < worst_p:
                    worst_p = p
                    worst = c
            if worst is None:
                return  # nothing evictable: refuse politely
            del self.cells[worst]

    def ingest_snapshot(
        self,
        visible: tuple[tuple[int, int, str, float], ...],
        tick: int,
        in_range: tuple[tuple[int, int], ...] | None = None,
    ) -> None:
        """Ingest one snapshot's measurements AND its silences.

        'visible' -- the snapshot's reported cells (measurements);
        'in_range' -- the cells the sensor COVERED this poll (the
        sensor's window geometry): a covered cell absent from the
        report is CENSORED (below the LOD -- a silence, not an
        absence of evidence). Coherence: one update per window.
        """
        window = sensing.window_of(tick)
        seen = {(x, y) for x, y, _k, _ab in visible}
        n_before = len(self.cells)
        for x, y, kind, ab in visible:
            c = self.cells.get((x, y))
            if c is None:
                self._evict_for((x, y))
                if len(self.cells) >= MAX_CELLS:
                    continue
                c = CellBelief()
                self.cells[(x, y)] = c
            before = (c.mean, c.var, c.n_meas)
            update_from_reading(c, float(ab), window, kind)
            if (c.mean, c.var, c.n_meas) != before:
                self.dirty = True
        if in_range is not None:
            for cell in in_range:
                if cell in seen:
                    continue
                c = self.cells.get(cell)
                if c is not None:
                    before = (c.mean, c.var, c.n_meas)
                    update_censored(c, window)
                    if (c.mean, c.var, c.n_meas) != before:
                        self.dirty = True
        if len(self.cells) != n_before:
            self.dirty = True
        # GEO-11 slice 2: the DECISION-RELEVANT mast readings ride the
        # evidence log -- one record per integration window (the
        # exactly-once guard; a poll inside the same window adds
        # nothing), only the cells a hypothesis could cite (P(usable)
        # >= P_OPEN, or a lesson: confirmed / recheck / refuted). The
        # full pixel stream stays in the map's own posteriors -- the
        # log is the bounded proof base, not a mirror of the sensor.
        if window != self.mast_log_window:
            self.mast_log_window = window
            records: list[dict] = []
            for (x, y), c in sorted(self.cells.items()):
                if not (
                    p_usable(c) >= P_OPEN
                    or c.recheck
                    or c.grade == sensing.KNOWLEDGE_CONFIRMED
                ):
                    continue
                records.append({
                    "kind": "mast",
                    "window": int(window),
                    "site": [int(x), int(y)],
                    "spectral_kind": str(c.kind),
                    "abundance": round(float(c.mean), 3),
                    "grade": str(c.grade),
                })
            self._log_extend(records)

    def ingest_lab(self, lab_results: tuple[dict, ...], tick: int) -> None:
        """Slurp the snapshot's lab_results block into the map (GEO-11).

        Each measurement lands on its OWN site cell (the provenance's
        site label); the exactly-once guard is the cell's lab_window
        (the log re-rides every snapshot -- a result ingested once is
        never double-counted). A lab result on an unmeasured cell
        CREATES the cell (the apply_contact precedent: the scoop
        touched the ground -- the contact is knowledge even where the
        mast never reported). The dirty flag drives the hypothesis
        refresh exactly like the mast path.
        """
        if not lab_results:
            return
        for result in sorted(lab_results, key=lambda r: int(r.get("tick", 0))):
            site = _site_of(result)
            if site is None:
                continue
            cell = self.cells.get(site)
            if cell is None:
                self._evict_for(site)
                if len(self.cells) >= MAX_CELLS:
                    continue
                cell = CellBelief()
                self.cells[site] = cell
                self.dirty = True
            before = (cell.mean, cell.var, cell.n_meas, cell.grade, cell.recheck)
            update_from_lab(cell, result, tick)
            if (cell.mean, cell.var, cell.n_meas, cell.grade, cell.recheck) != before:
                self.dirty = True
            # GEO-11 slice 2: the laboratory run rides the evidence log
            # (the structure book's proof: WHICH method, WHAT reading,
            # from WHICH site -- provenance only, exactly the published
            # facts the snapshot carried).
            method = str(result.get("method", ""))
            _comp, reading, censored = _component_reading(result)
            self._log_append({
                "kind": "lab",
                "tick": int(result.get("tick", tick)),
                "site": [int(site[0]), int(site[1])],
                "method": method,
                "reading_wt_pct": round(float(reading), 4),
                "censored": bool(censored),
            })

    def apply_contact(
        self, cell: tuple[int, int], verdict: str, tick: int
    ) -> None:
        """The world's one-shot CONTACT verdict on a drilled cell.

        'cell_depleted' / 'no_yield' -- the drill's own ground truth:
        the cell is REFUTED (blacklisted; the belief's p drops to 0 by
        construction, never a silent delete -- the map records the
        world's words). A successful op is the CONFIRMATION event:
        the cell's grade is 'confirmed' (only contact awards it --
        sensing.knowledge_grade). The verdicts feed the hypotheses.

        GEO-6 (night 64, the night-63 double-bookkeeping merge): the
        contact verdict is knowledge even where the map held NO
        measurement yet -- the drill TOUCHED the ground and the world
        SPOKE. Without this creation a first-contact refusal on an
        unmeasured cell would be silently dropped and the dead cell
        re-proposed forever (the 39k-refusals class); the map is now
        the SINGLE record of geological verdicts (the brain-local
        blacklist keeps only NAVIGATION verdicts, which say nothing
        about the ground). A created entry is a LESSON -- it never
        evicts (the distillation rule).
        """
        c = self.cells.get(cell)
        if c is None:
            # the world's own gate prices the created belief: a
            # REFUTED cell is proven dead (mean 0); a CONFIRMED cell
            # was minable at contact (mean at the usable floor the
            # world's own gate enforces); both with the honest
            # recheck-floor uncertainty of a single contact event.
            c = CellBelief(
                mean=(0.0 if verdict in ("cell_depleted", "no_yield")
                      else MIN_USABLE_ABUNDANCE),
                var=RECHECK_VAR,
                n_meas=1,
                grade=sensing.KNOWLEDGE_CONFIRMED,
            )
            self.cells[cell] = c
            self.dirty = True
        # GEO-11 slice 2: the world's one-shot contact verdict rides the
        # evidence log (the heaviest proof a structure can carry -- the
        # ground itself spoke at this site).
        self._log_append({
            "kind": "contact",
            "tick": int(tick),
            "site": [int(cell[0]), int(cell[1])],
            "verdict": ("refuted" if verdict in ("cell_depleted", "no_yield")
                        else "confirmed"),
        })
        if verdict in ("cell_depleted", "no_yield"):
            if c.refuted:
                return
            c.refuted = True
            c.grade = sensing.KNOWLEDGE_CONFIRMED  # the world DID speak
            self.refuted_total += 1
            self.dirty = True
            for h in self.hypotheses:
                if cell in h.cells and cell not in h.refuted:
                    h.refuted = (*h.refuted, cell)
                    if set(h.refuted) >= set(h.cells):
                        h.state = "refuted"
        else:
            if c.grade != sensing.KNOWLEDGE_CONFIRMED:
                self.confirmed_total += 1
                self.dirty = True
            c.grade = sensing.KNOWLEDGE_CONFIRMED
            for h in self.hypotheses:
                if cell in h.cells and cell not in h.confirmed:
                    h.confirmed = (*h.confirmed, cell)
                    if h.state == "open":
                        h.state = "confirmed"

    def ingest_geophysics(
        self,
        facts: tuple[dict, ...],
        site: tuple[int, int],
        tick: int,
    ) -> None:
        """The indirect instruments' anomaly facts, attached to the STRUCTURE
        book (GEO-11 slice 2, TZ 61.3).

        The magnetometer / GPR anomalies are published at the CRAFT'S
        OWN site (the snapshot's geophysics block carries no x/y --
        the fact IS the site reading), so the caller passes the site.
        Coherence: the facts re-ride every snapshot inside one
        integration window -- one ingest per window (the geophys_window
        guard). An anomaly whose site lies inside an existing
        hypothesis ATTACHES to it (the coherent-anomaly reinforcement:
        a magnetic source under a spectral cluster is one more line of
        evidence for the SAME structure); an anomaly over unclustered
        ground OPENS a structure candidate of its own (a magnetic body
        with no surface expression is a real deposit candidate -- the
        whole purpose of the deep instruments) with NO invented belief
        (the probability honestly reads unknown until a measurement
        lands; the anomaly alone never creates ore).
        """
        if not facts:
            return
        window = sensing.window_of(tick)
        if window == self.geophys_window:
            return
        self.geophys_window = window
        for fact in sorted(
            facts, key=lambda f: (str(f.get("reading")), str(f.get("instrument")))
        ):
            reading = str(fact.get("reading"))
            if reading not in ("magnetic_anomaly", "dielectric_reflectors"):
                continue  # not an anomaly fact the structure book cites
            label = f"{reading}@{site[0]},{site[1]}"
            record = {
                "kind": "geophys",
                "window": int(window),
                "site": [int(site[0]), int(site[1])],
                "reading": reading,
            }
            if fact.get("anomaly_nt") is not None:
                record["anomaly_nt"] = round(float(fact["anomaly_nt"]), 1)
            if fact.get("reflectors_m") is not None:
                record["reflectors_m"] = [
                    round(float(d), 2) for d in fact["reflectors_m"]
                ]
            if fact.get("ice_table_m") is not None:
                record["ice_table_m"] = round(float(fact["ice_table_m"]), 2)
            self._log_append(record)
            covering = sorted(
                (h for h in self.hypotheses if site in h.cells),
                key=lambda h: (h.born_window, h.cells),
            )
            if covering:
                target = covering[0]
                if label not in target.anomalies:
                    target.anomalies = (*target.anomalies, label)[:ANOMALY_CAP]
                self.dirty = True
                continue
            # an anomaly over unclustered ground: the structure
            # candidate opens ON THE ANOMALY (no cell belief invented)
            if len(self.hypotheses) >= MAX_HYPOTHESES:
                for i, h in enumerate(self.hypotheses):
                    if h.state == "open":
                        self.hypotheses.pop(i)
                        break
                else:
                    self.hypotheses.pop(0)
            self.hypotheses.append(
                Hypothesis(
                    cells=(site,),
                    born_window=int(window),
                    anomalies=(label,),
                )
            )
            self.dirty = True

    def refresh_hypotheses(self, tick: int, force: bool = False) -> None:
        """Re-derive the deposit-extent hypotheses from the cells.

        Runs ONLY when the map is dirty (a measurement, a censoring or
        a contact verdict landed since the last refresh) -- never per
        poll; ``force`` re-derives unconditionally (the seam for maps
        built outside the ingest path -- tests, seeds, migrations).
        Clusters = connected components (4-neighborhood) of cells with
        P(usable) >= P_OPEN and not refuted. A cluster JOINING an
        existing hypothesis's cells keeps its record (born_window,
        verdicts -- the map's history is not rewritten by geometry);
        a genuinely new cluster is a new OPEN hypothesis. Refuted
        hypotheses stay in the book (the wrong-hypothesis cost is the
        record itself). Bounded by MAX_HYPOTHESES (oldest open first).
        """
        if not self.dirty and not force:
            return
        self.dirty = False
        # PERF (night 69, the orchestrator's fix): ONE p_usable pass per
        # refresh -- the live set and the distillation keep-set both asked
        # the SAME pure function per cell (the map's cells are not mutated
        # between the two passes; p_usable(CellBelief) is pure), so each
        # cell's probability is derived once and both decisions reuse it
        # (15.5M p_usable calls in the profiled 150 s window halved).
        live: set = set()
        keep: set = set()
        for cell, c in self.cells.items():
            pu = p_usable(c)
            if not c.refuted and pu >= P_OPEN:
                live.add(cell)
            if (
                c.refuted
                or c.recheck
                or c.grade == sensing.KNOWLEDGE_CONFIRMED
                or pu >= P_OPEN
            ):
                keep.add(cell)
        clusters: list[set[tuple[int, int]]] = []
        while live:
            seed = next(iter(live))
            comp = {seed}
            live.discard(seed)
            stack = [seed]
            while stack:
                cx, cy = stack.pop()
                for nb in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if nb in live:
                        comp.add(nb)
                        live.discard(nb)
                        stack.append(nb)
            clusters.append(comp)
        known: set[frozenset] = set()
        for h in self.hypotheses:
            known.add(frozenset(h.cells))
        for comp in sorted(clusters, key=lambda s: (-len(s), sorted(s)[0])):
            fs = frozenset(comp)
            if fs in known:
                continue
            # GEO-11 slice 2: the ABSORPTION -- a spectral cluster that
            # grows over anomaly-seeded structure candidates merges
            # them (the magnetic body under the now-measured ground is
            # the SAME structure, not a duplicate record). The oldest
            # seed keeps the book: the grown extent, the union of the
            # anomaly labels and the cell verdicts; the younger seeds
            # retire (a MERGE, never a delete of a wrong hypothesis --
            # their evidence rides on in the absorbed record).
            seeds = sorted(
                (
                    h
                    for h in self.hypotheses
                    if h.anomalies
                    and set(h.cells) < set(comp)
                ),
                key=lambda h: (h.born_window, h.cells),
            )
            if seeds:
                target = seeds[0]
                target.cells = tuple(sorted(comp))
                for other in seeds[1:]:
                    for label in other.anomalies:
                        if label not in target.anomalies:
                            target.anomalies = (
                                *target.anomalies, label
                            )[:ANOMALY_CAP]
                    for cell in other.confirmed:
                        if cell not in target.confirmed:
                            target.confirmed = (*target.confirmed, cell)
                    for cell in other.refuted:
                        if cell not in target.refuted:
                            target.refuted = (*target.refuted, cell)
                    self.hypotheses.remove(other)
                self.dirty = True
                known.add(fs)
                continue
            if len(self.hypotheses) >= MAX_HYPOTHESES:
                # Bounded book: drop the OLDEST still-open claim.
                for i, h in enumerate(self.hypotheses):
                    if h.state == "open":
                        self.hypotheses.pop(i)
                        break
                else:
                    self.hypotheses.pop(0)
            self.hypotheses.append(
                Hypothesis(cells=tuple(sorted(comp)), born_window=sensing.window_of(tick))
            )
            known.add(fs)
        # The DISTILLATION (the working memory, not the archive): a cell
        # that is neither refuted (the blacklist memory the prospector
        # must keep), nor recheck-flagged (an unresolved conflict), nor
        # a live/open hypothesis member TEACHES NOTHING -- the mast
        # re-reports it every window it is observed. Dropped from the
        # map; it re-enters through the next measurement. This bounds
        # the store to the actionable knowledge (the seed pass and
        # every ingest respect the same rule by construction).
        #    PERF (night 69, the orchestrator's fix): the single early
        #    pass above computed `keep` together with `live` -- the map
        #    is not mutated between the two passes (the hypothesis blocks
        #    touch only self.hypotheses), so the kept set is identical.
        if len(keep) != len(self.cells):
            self.cells = {cell: self.cells[cell] for cell in keep}
        # GEO-11 slice 2 (TZ 61.3): the STRUCTURE-level maintenance --
        # every existing hypothesis gets its derived status refreshed,
        # its evidence base re-cited from the log and its spent-ops
        # price re-accounted (the wrong-hypothesis cost stays recorded
        # even after refutation -- the book never deletes the lesson).
        # PERF (night 68, the orchestrator's fix): the evidence base
        # scan is now a ONE-PER-REFRESH shared site index built over
        # the log (O(LOG_CAP) once), consumed per hypothesis at O(its
        # members) -- the per-hypothesis full-log scan (64 hypotheses
        # x LOG_CAP records x every dirty refresh) was ~13% of the
        # gated window. IDENTICAL semantics: the index preserves the
        # log order within each site bucket and the (window, kind,
        # site) sort key is unique per record (the exactly-once window
        # guards), so the sorted evidence equals the scanned version.
        if self.hypotheses:
            ev_index: dict[tuple[int, int], list[dict]] = {}
            for rec in self.log:
                site = rec.get("site")
                if isinstance(site, (list, tuple)) and len(site) == 2:
                    ev_index.setdefault((site[0], site[1]), []).append(rec)
        else:
            ev_index = {}
        # PERF (night 69, the orchestrator's fix): the shared per-refresh
        # conflict cache -- the 64-hypothesis book overlaps its member
        # cells heavily and lab_conflict(CellBelief) is PURE (reads the
        # record only, never mutates), so each cell's verdict is derived
        # ONCE per refresh instead of once per hypothesis member pass
        # (the 13.2M generator steps of the status `any` were ~13% of
        # the profiled gated window).
        conflict: dict[tuple[int, int], bool] = {}
        for h in self.hypotheses:
            self._maintain_structure(h, ev_index, conflict)

    # -- the structure book (GEO-11 slice 2, TZ 61.3) -------------------

    def _maintain_structure(
        self, h: Hypothesis, ev_index: dict | None = None,
        conflict: dict | None = None,
    ) -> None:
        """Derive one hypothesis's structure-level fields from the map.

        PURE derivation, idempotent, deterministic (the refresh calls
        it on every pass): the status from the member cells' own
        records (never downgrading a slice-1 refutation), the evidence
        base from the bounded log, the spent-ops price from the map's
        own operation record. Nothing here invents a belief -- an
        anomaly-seeded candidate whose cells carry no measurement
        keeps probability unknown and evidence only its anomalies.
        """
        members = set(h.cells)
        # -- the status (the slice-1 states keep their meaning; the new
        #    statuses only ever get derived on top) ----------------------
        #    PERF (night 69): the `any` consumes the shared per-refresh
        #    conflict cache (built by refresh_hypotheses); the None caller
        #    (direct/test use) computes per member exactly as before --
        #    identical verdicts either way, lab_conflict is pure.
        all_refuted = bool(h.cells) and members <= set(h.refuted)
        if all_refuted:
            h.state = "refuted"
        elif any(self._conflict_of(m, conflict) for m in members):
            h.state = "contradictory"
        elif (
            h.confirmed
            and h.refuted
            and members <= set(h.confirmed) | set(h.refuted)
        ):
            h.state = "partial"
        elif h.confirmed and h.state not in ("refuted",):
            # slice-1 semantics: the first contact confirm stands while
            # any member is still open (the confirmed core is real)
            if h.state == "open":
                h.state = "confirmed"
        # -- the evidence base: the log records whose sites lie inside.
        #    PERF (night 67, the orchestrator's fix): the original
        #    ``site in ([m[0], m[1]] for m in members)`` was a
        #    per-record O(members) generator scan -- with 64 hypotheses
        #    x LOG_CAP records x every dirty refresh it evaluated ~175M
        #    generator steps per 3 evo strides (62% of the whole run,
        #    caught by the gate-on evo differential: y=53 vs y=316). A
        #    precomputed tuple SET makes the test O(1) per record with
        #    IDENTICAL semantics (2-sequence equality; non-sequence
        #    sites -- None, a scalar -- never matched before and still
        #    never match).
        #    PERF (night 68, the orchestrator's fix): the shared
        #    per-refresh site index (``ev_index`` from
        #    refresh_hypotheses) replaces the whole-log scan per
        #    hypothesis; a None caller (direct/test use) builds the
        #    scan exactly as before -- the two paths select the same
        #    records for unique (window, kind, site) keys (the
        #    exactly-once window guards), and the (window, kind, site)
        #    sort key is unique per record, so the sorted evidence is
        #    identical either way.
        if ev_index is not None:
            recs = [
                rec
                for m in members
                for rec in ev_index.get((m[0], m[1]), ())
            ]
        else:
            member_sites = {(m[0], m[1]) for m in members}
            recs = [
                rec
                for rec in self.log
                if isinstance(rec.get("site"), (list, tuple))
                and len(rec["site"]) == 2
                and (rec["site"][0], rec["site"][1]) in member_sites
            ]
        #    PERF (night 69, the orchestrator's fix): the evidence list
        #    holds REFERENCES through the sort and only the RETAINED
        #    tail (the last EVIDENCE_CAP after the sort) is copied into
        #    the book. The sort key reads the same values either way
        #    (a dict(rec) copy compares equal to rec itself), the tail
        #    records are the same copies as before, and the transient
        #    non-retained copies were never observable outside this
        #    method -- identical semantics, the dict-copy storm of the
        #    profiled window (580k _maintain calls) is gone.
        recs.sort(key=lambda r: (
            int(r.get("window", r.get("tick", 0))),
            str(r.get("kind")),
            r.get("site"),
        ))
        h.evidence = tuple(dict(rec) for rec in recs[-EVIDENCE_CAP:])
        # -- the spent-ops price (the agent's own estimate; the
        #    wrong-hypothesis cost is this record, kept forever)
        #    PERF (night 69): the sampling import hoisted OUT of the
        #    per-member loop (a package subimport inside the loop cost
        #    13.4M _handle_fromlist calls in the profiled window); the
        #    binding is the identical module object, resolved once per
        #    call instead of once per member.
        spent_kj = 0.0
        spent_ops = 0
        contact_kj = contact_energy_bound_kj()
        spent_ops += len(h.confirmed) + len(h.refuted)
        spent_kj += (len(h.confirmed) + len(h.refuted)) * contact_kj
        from vnp_sim.world import sampling as _sampling

        for member in members:
            c = self.cells.get(member)
            if c is None:
                continue
            for method in sorted(c.lab_seen):
                spec = getattr(_sampling, method, None)
                if spec is not None:
                    spent_kj += float(spec.energy_kj)
                    spent_ops += 1
        h.spent_kj = round(spent_kj, 3)
        h.spent_ops = spent_ops

    def _conflict_of(self, m: tuple[int, int], cache: dict | None) -> bool:
        """One member cell's lab_conflict verdict, cache-shared per refresh.

        The refresh caller passes the shared per-refresh cache; a None
        cache (direct/test use of _maintain_structure) computes per member
        exactly as the original inline generator did. Identical verdicts:
        ``lab_conflict`` is pure and the map's cells are not mutated
        inside one refresh pass.
        """
        if cache is not None:
            v = cache.get(m)
            if v is not None:
                return v
        c = self.cells.get(m)
        v = lab_conflict(c) if c else False
        if cache is not None:
            cache[m] = v
        return v

    def structure_probability(self, h: Hypothesis) -> float | None:
        """The structure's probability from its member cells' evidence.

        The honest scalar for the claim 'this claimed extent is minable
        ground': the MEAN member term over the MEASURED members (the
        expected workable fraction of the claimed extent, every member
        weighted equally -- Class-C aggregate, a cluster is an
        extent hypothesis, not a single Bernoulli). The per-member
        term is the EVIDENCE state, not just the mast posterior:

        * a member whose claim is CONTACT-confirmed (grade
          'confirmed' -- the laboratory ladder or the drill spoke)
          contributes 1.0: proven ground, the strongest term the map
          holds (which is why the probability RISES with every
          confirming laboratory run -- TZ 61.3's 'change of
          confidence');
        * a REFUTED member contributes 0.0 (the dead share of the
          claim is smeared into the number, not hidden in a status);
        * an open member contributes its own P(usable).

        Members with no map entry (the unmeasured fringe of an
        anomaly-grown structure) are EXCLUDED from the mean -- an
        unmeasured cell is unknown, never a convenient zero; None
        when NO member carries a measurement (an anomaly-only
        candidate: the map never invents the number the anomaly
        alone cannot give).
        """
        members = set(h.cells)
        terms: list[float] = []
        for member in sorted(members):
            c = self.cells.get(member)
            if c is None:
                continue
            if c.refuted:
                terms.append(0.0)
            elif c.grade == sensing.KNOWLEDGE_CONFIRMED:
                terms.append(1.0)
            else:
                terms.append(p_usable(c))
        if not terms:
            return None
        return sum(terms) / len(terms)

    def structure_revision(self, h: Hypothesis) -> str | None:
        """The CHEAP DISAMBIGUATING method for a contradictory structure.

        TZ 61.3's 'revision priority': the conflict (metal seen, no
        crystalline carrier) is settled cheapest by the one unsighted
        bulk-property look -- DENSITY (50 kJ / 40 min, the cheapest
        bench run): a dense massive-metal carrier and barren amorphous
        dust sit in different bulk-density bands, so the pycnometer
        arbitrates without a re-drill. If DENSITY already ran on the
        conflicting cell the contradiction stands recorded -- the next
        honest step is a fresh take at depth (the planner's take
        options, not a lab method). Deterministic: the first
        conflicting member in sort order decides.
        """
        for member in sorted(h.cells):
            c = self.cells.get(member)
            if c is None or not lab_conflict(c):
                continue
            if c.lab_seen.get("DENSITY") not in ("confirmed", "censored"):
                return "DENSITY"
            return None
        return None

    def structure_rows(self, cap: int = 8) -> list[dict]:
        """The structure book as JSON-safe rows (the advice seam, TZ 61.5).

        One row per hypothesis (the most recent first, bounded): the
        claimed extent, the status, the probability (None = honestly
        unmeasured), the anomaly labels, the spent-ops price and the
        revision method where the book carries a conflict.
        """
        rows = []
        for h in sorted(
            self.hypotheses,
            key=lambda x: (x.born_window, x.cells),
        )[-cap:]:
            rows.append({
                "cells": [list(c) for c in h.cells],
                "state": str(h.state),
                "probability": (
                    round(self.structure_probability(h), 3)
                    if self.structure_probability(h) is not None
                    else None
                ),
                "anomalies": list(h.anomalies),
                "spent_kj": round(float(h.spent_kj), 1),
                "spent_ops": int(h.spent_ops),
                "evidence_n": len(h.evidence),
                "revision": self.structure_revision(h),
            })
        return rows

    # -- queries -----------------------------------------------------

    def commit_candidates(self) -> list[tuple[int, int]]:
        """Cells the prospector may COMMIT to: P(usable) >= P_COMMIT."""
        out = [
            cell
            for cell, c in self.cells.items()
            if not c.refuted and p_usable(c) >= P_COMMIT
        ]
        return sorted(out)

    def recheck_cells(self) -> list[tuple[int, int]]:
        """Contradiction-flagged cells: measure again before acting."""
        return sorted(
            cell for cell, c in self.cells.items() if c.recheck and not c.refuted
        )

    def frontier_value(
        self, near: tuple[int, int], width: int
    ) -> list[tuple[float, tuple[int, int]]]:
        """Observation value, ordered for exploration planning.

        Every non-refuted cell sorted by its EV score (desc), then by
        wrapped distance from 'near' (asc): the prospector walks the
        high-information cells first, ties by reach.
        """
        rows = []
        for cell, c in self.cells.items():
            if c.refuted:
                continue
            ev = observation_value(c)
            if ev <= 1e-9:
                continue
            dx = min(abs(cell[0] - near[0]), width - abs(cell[0] - near[0]))
            rows.append((-ev, dx, abs(cell[1] - near[1]), cell))
        rows.sort()
        return [(-r[0], r[3]) for r in rows]

    # -- save/load -----------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "cells": {
                f"{x},{y}": c.to_dict() for (x, y), c in sorted(self.cells.items())
            },
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "confirmed_total": self.confirmed_total,
            "refuted_total": self.refuted_total,
            # GEO-11 slice 2 (additive): the bounded measurement log
            # (the evidence base) + the exactly-once window guards.
            "log": [dict(rec) for rec in self.log],
            "mast_log_window": int(self.mast_log_window),
            "geophys_window": int(self.geophys_window),
        }

    @classmethod
    def from_dict(cls, d: dict | None) -> BeliefStore:
        store = cls()
        if not isinstance(d, dict):
            return store
        for key, cd in (d.get("cells") or {}).items():
            try:
                x_s, y_s = str(key).split(",")
                store.cells[(int(x_s), int(y_s))] = CellBelief.from_dict(cd)
            except (ValueError, TypeError):
                continue
        for hd in d.get("hypotheses") or []:
            try:
                store.hypotheses.append(Hypothesis.from_dict(hd))
            except (ValueError, TypeError):
                continue
        store.confirmed_total = int(d.get("confirmed_total", 0))
        store.refuted_total = int(d.get("refuted_total", 0))
        # GEO-11 slice 2: the log + the window guards resume additively
        # (an old pickle resumes with the empty log -- the evidence
        # base re-grows from the next measurements, never invented).
        for rec in d.get("log") or []:
            if isinstance(rec, dict):
                store.log.append(dict(rec))
        store.mast_log_window = int(d.get("mast_log_window", -1))
        store.geophys_window = int(d.get("geophys_window", -1))
        # A loaded map re-derives once on the next refresh (the seam for
        # direct-construction paths; the runtime's own ingest marks
        # dirty anyway -- this guarantees the first decide settles it).
        store.dirty = True
        return store


# ---------------- VKL classification (canon 29) ----------------
# The ship-level knowledge map (world richness beliefs) is classified
# UNVERIFIED: the craft's own estimate, never the world's verdict.
# Contact verdicts (drill refusals) are VERIFIED; visited worlds are
# OBSERVED. The classifier extension lives in ai/memory.py (the ai
# layer owns the VKL taxonomy); this constant is the contract both
# sides pin.
VKL_KIND_GEO = "geo_worlds"
