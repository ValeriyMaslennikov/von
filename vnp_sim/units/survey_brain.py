"""GEO-11 slices 1-3 + the N70-A remainders (TZ PART XX 61, nights 67-70).

GEO-11 SLICE 2 (night 67 wave 2, task N67-F) adds the EV SURVEY
PLANNING (TZ 61.2), the STRUCTURE-level hypothesis consumption and the
LLM advice seam (TZ 61.5) -- see the slice-2 sections below.

GEO-11 REMAINDERS (night 70, task N70-A -- the two REGISTERED gaps the
night-67/68 journals carried, closed here): (1) the ENERGY-STATE
RE-DECLINE -- a decline is a function of the state it was made in, so
the book entry carries its energy context and a poll that observes a
materially different state re-opens it for re-evaluation by the EXISTING
decide path; (2) the CROSS-WORLD DEEP EV SEARCH -- when the surface's
prospects are exhausted/declined, a pure EV ranking of the NEXT world
over the ship's geo_worlds records, priced with the honest round-trip
ticket. Both ride the VON_SURVEY_BRAIN gate where behavior is wired and
stay pure facts elsewhere.

The PROSPECTOR'S OWN survey loop, wired into ScriptedBrain.decide under
the VON_SURVEY_BRAIN gate (default 0 = the legacy corpus byte-identical;
the gate differential is the evidence battery, tests/test_geo11_routing).
Everything here is a PURE function of the observation snapshot + the
agent's own belief map: the truth firewall is absolute -- the only
inputs are the snapshot's published blocks (lab_results, survey_state,
geophysics, visible_deposits) and BeliefStore (the agent's measurements).
No world state is ever read; no world truth is ever imported.

The cycle (TZ 61.1, the ground half): a marginal cell -- P(usable)
inside the doubt band, below the commit bar but above the noise floor,
exactly where the legacy prospector re-measured by waiting out the
mast window -- is promoted to a CONTACT check instead: DigSample where
the spectral kind is scoopable regolith, DrillCore where lithology /
depth is the question (consolidated kinds, a GPR stratigraphic contact,
a magnetometer anomaly with a marginal surface reading), then
AnalyzeSample with the method chosen by the KNOWLEDGE DEFICIT (which
component of the claim is still unconfirmed -- the published survey
playbook's own order). The physical budgets decide, never a score:
energy below the survival/return reserve means WAIT, not a proposal
(the op would strand the craft); the sample rack is finite, so the
analysis (which consumes mass and frees the rack) always runs BEFORE
a new take -- the bot never buries itself in 'rack full' refusals.

The MINE-OR-DECLINE evaluation (TZ 61.4/61.5): a commit-grade cell is
dressed through world.ore_deposits.reserve_ledger with the AGENT'S OWN
parameters -- the knowledge grade the map actually holds (never the
truth's class), the rover's own rig reach, the agent's energy-derived
economics -- and the ledger's verdict decides: the economic share of
the agent's own resource estimate clears the policy floor, or the cell
is declined with the recorded reason ('uneconomic by ledger', 'below
rig reach' -- a deep magnetic body with a barren surface contact is
beyond the rover's 2 m rig by the agent's own estimate, exactly the
books-gate honesty). route_facts() is the second gate: a target whose
CONFIRMED mineral carriers have no processing consumer is declined
('no processing route') -- published engineering knowledge refusing to
let the drill chase an unrefinable body.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from vnp_sim.units.actions import (
    Action,
    AnalyzeSample,
    DigSample,
    DrillCore,
    Wait,
)
from vnp_sim.units.beliefs import (
    KIND_CLAIM,
    LAB_METHOD_SIGHT,
    P_COMMIT,
    SHARE_PRIOR_MEAN,
    SHARE_PRIOR_VAR,
    CellBelief,
    observation_value,
    p_above,
    p_usable,
    truncated_mean,
    window_resolution,
)
from vnp_sim.world import sampling, sensing
from vnp_sim.world.deposits import KIND_HARDNESS
from vnp_sim.world.ore_deposits import (
    KNOWLEDGE_DRESSING,
    PHASE_TARGETS,
    DepositModel,
    Economics,
    TechnicalCaps,
    reserve_ledger,
    route_abrasiveness,
    route_facts,
    route_material,
)

if TYPE_CHECKING:
    from vnp_sim.units.beliefs import BeliefStore
    from vnp_sim.world.state import ObservationSnapshot


def survey_brain_active() -> bool:
    """The GEO-11 behavior gate (read LAZILY -- the monkeypatch seam).

    VON_SURVEY_BRAIN=1 turns the prospector into the survey agent; the
    default 0 keeps the legacy corpus byte-identical (the one-gate
    convention: the flag flip is the owner's verdict, the differential
    is this stage's evidence).
    """
    return os.environ.get("VON_SURVEY_BRAIN", "0") == "1"


# The doubt band's floor: the legacy marginal band (brain.decide's own
# 0.35 in-range re-measure rule) -- below it a cell is noise, not a
# prospect; inside [floor, P_COMMIT) it is EXACTLY the case where a
# contact sample is worth more than another remote window.
P_DOUBT_FLOOR = 0.35

# The survival/return energy reserve (the SURVIVAL bar branch 1 of
# decide() already enforces): no survey op may start if it would push
# the tank below the level the craft needs to reach the base. This is
# a physical budget, not a score -- a stranded prospector mines
# nothing.
ENERGY_RESERVE_FRAC = 0.25

# The prospector's ore-share prior WITHOUT laboratory evidence: the
# published deposit-type registry's own lower ore-share band (the
# honest conservative floor -- the agent assumes the leanest documented
# ore until its own lab says otherwise, never the reverse).
ORE_SHARE_FLOOR = 0.02

# The mine-commitment policy floor: the ledger's economically
# extractable share of the agent's OWN resource estimate must clear
# half -- a cell whose knowledge/equipment/economics chain eats more
# than half the believed resource is not worth an op cycle.
ECON_SHARE_FLOOR = 0.5

# The kind's survey QUESTION (the published playbook, sampling's own
# question->methods table; the choice is a pure function of the claim's
# deficit -- which component is still unconfirmed).
_KIND_QUESTION: dict[str, str] = {
    "metal_ore": "ore_grade",
    "silicates": "mineral_assemblage",
    "regolith": "extractable_water",
}


# ---------------- GEO-11 slice 2 (TZ 61.2): the EV planning policy ----------------
#
# The honest value-of-information currency: the agent's OWN booked
# economically-extractable kg (the reserve ledger the mine decision
# already reads). Every option's VALUE is the expected absolute swing
# of that book under the option's outcome distribution (detection vs
# censoring, with the probabilities from the map's own posteriors) --
# never a game score, never a universal bonus: a measurement is worth
# exactly what the decision it serves can lose or gain by it. The
# COST side is the physical budgets (energy at the published spec
# sheets, the clock, the jam-risk premium on drilling) plus the
# opportunity baseline: the FREE mast window already resolves a share
# of the kg-doubt (beliefs.window_resolution) -- a paid option must
# beat what the free instrument gives, or the honest verdict is
# wait/route-on ('there is nothing worth paying for here' is a
# physical-budget verdict, not a penalty).
#
# The Class-C policy constants (the agent's own trade weights, the
# P_COMMIT/ECON_SHARE_FLOOR precedent -- every one derived from a
# published spec sheet or an honest band, never tuned to a seed):

#: The clock's opportunity price (kJ/min): the rover's own mean op
#: draw from the published spec sheets (~50 W: the scoop cycle's own
#: 90 kJ / 30 min). A preference weight in the cost DENOMINATOR, never
#: a physical debit (the op's energy_kj already IS its power x time).
TIME_ENERGY_KJ_PER_MIN = 3.0

#: The contact check's decision relevance: a base half plus the
#: commit doubt 4*p*(1-p) -- the take is worth the most where the
#: commit decision is most in doubt (P_COMMIT's own doubt band logic).
RELEVANCE_BASE = 0.5
RELEVANCE_DOUBT = 2.0

#: The carrier/route question's share of the book at risk: a confirmed
#: elemental claim whose carriers are unknown can die whole at the
#: route verdict ('no processing route') -- ROUTE_RISK is the honest
#: pre-measurement uncertainty band on the assemblage being routable
#: (Class-C: unknown mineralogy, no invented optimism).
ROUTE_RISK = 0.5

#: The structural-split gain (TGA after the free water is confirmed):
#: the structural band is REAL resource for a crushing/extraction
#: route, but only reachable at higher cost -- a discounted share of
#: the current book (Class-C band).
SPLIT_GAIN = 0.3

#: The cross-check catch value: a re-run/secondary look can only catch
#: a laboratory error; its catch value decays with the component's
#: residual uncertainty (a tight confirmed posterior has nothing left
#: to catch -- the residual factor, below).
CROSS_GAIN = 0.05

#: The take's viability epsilon (kg of expected book swing): paid
#: options must clear the FREE window's value by more than this.
NET_EPS_KG = 1e-6

_LAB_SPECS: dict[str, Any] = {
    "XRF": sampling.XRF,
    "XRD": sampling.XRD,
    "TGA": sampling.TGA,
    "MOISTURE": sampling.MOISTURE,
    "DENSITY": sampling.DENSITY,
}


def _drill_energy_bound_kj() -> float:
    """The rover drill's CONSERVATIVE worst-case energy (competent rock).

    Priced from the published spec sheet at the hardest documented
    crust strength -- the estimate over-budgets, never under: a
    proposal refused by the world's own books is a plan bug, a proposal
    that strands the craft is a physics bug.
    """
    rate = sampling.penetration_rate_m_per_min(150.0, sampling.ROVER_DRILL.power_w)
    if rate <= 1e-9:
        return float(sampling.ROVER_DRILL.power_w * 60.0)
    minutes = sampling.ROVER_DRILL.max_depth_m / rate
    return sampling.ROVER_DRILL.power_w * minutes * 60.0 / 1000.0


def _energy_ok(obs: ObservationSnapshot, energy_kj: float) -> bool:
    """The physical budget gate: keep the survival reserve intact."""
    reserve = ENERGY_RESERVE_FRAC * obs.unit.battery_kwh
    return obs.unit.energy_kwh - energy_kj / 3600.0 >= reserve


# ---------------- GEO-11 remainder 1 (N70-A, night 70): the energy re-decline --
#
# The night-67/68 registration: «повторная проверка при изменении
# энергосостояния». A decline verdict is a function of the state it was
# made in (the TZ 61 honesty rule); the energy context of that state is
# the tank's own fraction of the battery, and the MATERIALITY line is
# the shipped seam's own survival bar -- ENERGY_RESERVE_FRAC, the same
# line decide()'s branch 1 and SurveyBudget.from_obs read (never a new
# constant, never a new unit).


def decline_energy_frac(obs: ObservationSnapshot) -> float:
    """The poll's energy state: the tank's own fraction of the battery.

    The shipped seam's own battery fraction -- the honest scalar the
    decline's energy context records and every later poll re-reads.
    """
    cap = float(obs.unit.battery_kwh)
    if cap <= 1e-9:
        return 0.0
    return max(0.0, float(obs.unit.energy_kwh)) / cap


def decline_energy_marginal(frac: float) -> bool:
    """The energy context's CLASS: below the survival reserve line.

    A decline made below the line was made by a craft in survival mode
    -- the state in which no op budget exists at all; above the line
    the craft is operational (the line is the shipped band, and the
    class crossing IS the hysteresis: noise on one side never fires).
    """
    return frac < ENERGY_RESERVE_FRAC


def reopen_declined(
    energy_book: dict[tuple[int, int], float], frac: float
) -> tuple[tuple[int, int], ...]:
    """The decline entries the poll's energy state RE-OPENS (N70-A).

    A decline whose RECORDED context sat below the survival line (the
    marginal state: the craft could afford nothing when the books said
    no) is re-opened when the poll reads AT/ABOVE the line -- the
    recovery events the registration names (battery refueled / reactor
    recovered / solar season changed) are exactly the state changes that
    can make a marginal-state decline wrong. Every other combination
    stays closed: a healthy-context decline ignores ANY later healthy
    state (noise or swing -- the wired recorder sits behind the
    survival bar, so its own entries are healthy-context by
    construction and this seam never fires on them), and an entry
    without a context (a pre-N70-A save -- the old book's rows never
    carried one) is not in the energy book at all and reads healthy:
    never re-opened. The verdict itself is NEVER re-derived here -- the
    entry simply leaves the book so the EXISTING decide path re-runs
    mine_or_decline on the next pass (nothing is ever auto-committed).
    """
    return tuple(
        cell
        for cell in sorted(energy_book)
        if decline_energy_marginal(float(energy_book[cell]))
        and not decline_energy_marginal(frac)
    )


def choose_method(cell: CellBelief) -> str:
    """The lab method chosen by the KNOWLEDGE DEFICIT (TZ 61.2's spirit).

    The claim's component comes from the spectral kind (KIND_CLAIM);
    the published playbook orders the methods that can honestly answer
    the kind's question; the FIRST method whose own contact run is not
    yet confirmed on the map is the deficit (the ladder is per-method:
    a confirmed MOISTURE screen does not substitute for TGA's
    free-vs-structural split -- the bands are different measurands).
    All confirmed -> the playbook's head method (a cross-check on a
    fresh aliquot is never wasted: the rack must be freed anyway).
    """
    question = _KIND_QUESTION.get(cell.kind, "ore_grade")
    methods = sampling.SURVEY_PLAYBOOK.get(question, ("XRF",))
    for method in methods:
        if cell.lab_seen.get(method) != "confirmed":
            return method
    return methods[0]


def _rack_entries(obs: ObservationSnapshot) -> list[dict]:
    if obs.survey_state is None:
        return []
    return list(obs.survey_state.get("rack") or ())


def _rack_kg(obs: ObservationSnapshot) -> float:
    if obs.survey_state is None:
        return 0.0
    return float(obs.survey_state.get("rack_kg") or 0.0)


def _mag_anomaly_here(obs: ObservationSnapshot) -> bool:
    """A magnetometer anomaly at the craft's own site (the deep cue)."""
    for fact in obs.geophysics:
        if fact.get("reading") == "magnetic_anomaly":
            return True
    return False


def _gpr_contact_here(obs: ObservationSnapshot) -> bool:
    """A GPR dielectric reflector within the rover drill's reach."""
    for fact in obs.geophysics:
        if fact.get("reading") != "dielectric_reflectors":
            continue
        for depth in fact.get("reflectors_m") or ():
            if float(depth) <= sampling.ROVER_DRILL.max_depth_m:
                return True
    return False


def survey_step(
    obs: ObservationSnapshot,
    beliefs: BeliefStore,
    lab_done: set[tuple[str, str]],
    declined: set[tuple[int, int]],
) -> Action | None:
    """One poll of the survey cycle; None = 'not my case, route on'.

    GEO-11 slice 2 (TZ 61.2): the choice is the EV PLAN's, no longer
    the playbook's fixed order -- survey_step is now a thin mapper:
    build the candidate list (the ground underfoot), read the physical
    budgets off the snapshot, run survey_plan (the pure ranking) and
    translate the verdict:

    * "act" -- the best-ranked paid option (a rack analysis or a
      contact take; the rack discipline survives INSIDE the ranking:
      an analysis on a racked sample and a fresh take target the same
      deficit, and the analysis wins it at strictly lower cost -- the
      finite rack keeps turning over, never a 'rack full' burial);
    * "wait_budget" -- a worthwhile op the ENERGY budget refuses:
      Wait (the tank recharges; a proposal that strands the craft is
      a physics bug, not a plan);
    * "route_on" -- nothing clears the net: None (the free mast
      window and the mine/travel routing own the cell -- 'there is
      nothing worth paying for here' is the honest verdict).
    """
    here = (obs.unit.x, obs.unit.y)
    plan = survey_plan(
        beliefs,
        (here,),
        obs,
        SurveyBudget.from_obs(obs),
        lab_done=lab_done,
        declined=declined,
    )
    if plan.verdict == "act" and plan.best is not None:
        return plan.best.action
    if plan.verdict == "wait_budget":
        return Wait(ticks=30)
    return None


#: The rover core's conservative rack take (47 mm... 12 mm dia x 2 m at
#: crust density, rounded up -- the honest bound the routing reserves
#: room for).
_CORE_MASS_BOUND_KG = 1.0


def _rack_cap(obs: ObservationSnapshot) -> float:
    if obs.survey_state is None:
        return 15.0  # no rack block = the rack is empty; the bite fits
    return float(obs.survey_state.get("rack_cap_kg") or 15.0)


def estimate_deposit(
    cell: tuple[int, int],
    belief: CellBelief,
    *,
    deep_top_m: float | None = None,
) -> DepositModel:
    """The AGENT'S OWN deposit estimate -- never the world's record.

    Built ONLY from the map's beliefs: the believed usable kg (the mast
    posterior's mean) is the RESOURCE estimate; the ore share comes
    from the lab share posterior when the claim's component was
    measured, else the published conservative floor; the geometry is
    the honest surface-mining slab (top 0, thickness the rig's own
    reach) -- EXCEPT the deep case: a magnetometer anomaly with a
    barren surface contact puts the body's estimated top at/beyond the
    GPR penetration band (the deepest the indirect instruments
    resolve), which no rover rig reaches. Every 'unknown' field is
    labeled unknown -- the estimate never invents a value the agent has
    no measurement for.
    """
    claim = KIND_CLAIM.get(belief.kind, "")
    share_pair = belief.lab_share.get(claim)
    if share_pair is not None and share_pair[0] > 0.0:
        share_est = max(share_pair[0] / 100.0, ORE_SHARE_FLOOR)
    else:
        share_est = ORE_SHARE_FLOOR
    resource_kg = max(belief.mean, 1e-6)
    geological = resource_kg / share_est
    thickness = sampling.ROVER_DRILL.max_depth_m
    top = 0.0 if deep_top_m is None else float(deep_top_m)
    if deep_top_m is not None:
        thickness = max(1.0, float(deep_top_m))
    return DepositModel(
        did=f"belief#{cell[0]},{cell[1]}",
        dtype="believed-cell",  # the causal type is unknown to the agent
        province_pid=-1,
        province_kind="unknown",
        origin_process="unknown",
        host_rock="unknown",
        carriers=(),  # no carrier claim without confirmed XRD phases
        ore_share=share_est,
        target_kind="unknown",
        target="unknown",
        grade_wt=share_est,
        grade_oxide_wt=share_est,
        impurities=(),
        volatile_free_wt=0.0,
        volatile_structural_wt=0.0,
        center=cell,
        area_cells=1,
        area_km2=0.0,  # unknown to the agent; the ledger does not read it
        shape="cell",
        depth_top_m=top,
        thickness_m=thickness,
        depth_center_m=top + thickness / 2.0,
        heterogeneity=0.5,
        structure="unknown",
        density_kg_m3=2900.0,  # the conservative crust placeholder
        mohs_effective=float(KIND_HARDNESS.get(belief.kind, 6.0)),
        porosity=0.0,
        abrasiveness=0.5,
        wall_stability="unknown",
        permeability="unknown",
        rock_mass_kg=geological,
        ore_mass_kg=geological * share_est,
        contained_mass_kg=resource_kg,
        recoverable_mass_kg=resource_kg * 0.5,  # unknown route: the honest half
        reserve_class="inferred",  # the agent never awards itself a class
        uncertainty_pct=50.0,
        access_class="surface",  # the mine verb works surface cells
        dip="unknown",
        surface_state="exposed" if top <= 0.0 else "buried",
        drill_class="shallow-drill" if top <= 0.0 else "deep-drill",
        overburden_kg=0.0,  # surface mining: no stripping priced
        hazard="unknown",
        note="GEO-11 agent estimate: believed kg x lab share, never truth",
    )


def _agent_caps() -> TechnicalCaps:
    """The rover's OWN equipment reach (the mine path's one pair)."""
    return TechnicalCaps(
        rig_reach_m=sampling.ROVER_DRILL.max_depth_m,
        access_classes=("surface", "shallow"),
    )


def _agent_econ() -> Economics:
    """The rover's OWN economic cutoffs (the unpriced honest unknowns)."""
    return Economics(
        max_depth_m=sampling.ROVER_DRILL.max_depth_m,
        max_strip_ratio=None,  # surface mining: stripping unpriced
        energy_intensity_kj_per_kg=None,  # unpriced: the honest unknown
        max_energy_kj_per_kg=None,
    )


def _xrd_phases_at(
    obs: ObservationSnapshot, cell: tuple[int, int]
) -> set[str]:
    """The XRD phase names the lab log reports AT one site (published facts)."""
    seen: set[str] = set()
    for result in obs.lab_results:
        if str(result.get("method")) != "XRD":
            continue
        prov = " ".join(str(p) for p in result.get("provenance") or ())
        if f"site=({cell[0]},{cell[1]})" not in prov:
            continue
        seen.update((result.get("raw") or {}).get("phases_wt_pct") or {})
    return seen


def mine_or_decline(
    beliefs: BeliefStore,
    cell: tuple[int, int],
    obs: ObservationSnapshot,
) -> tuple[bool, str | None]:
    """The ledger-dressed mine decision (TZ 61.4): the agent's own books.

    knowledge_grade = what the MAP holds (the agent's own measurement
    ladder, never the world's class); technical_caps = the rover's own
    rig (2 m reach, surface/shallow access); economics = the depth the
    craft can actually work. Verdicts:
    * the economic share of the believed resource clears the floor ->
      mine;
    * the technical share is zero (the estimated top sits at/beyond the
      GPR band with a barren surface contact: 'below rig reach') ->
      decline -- the same honesty as the world's own books gate;
    * the knowledge/equipment/economics chain eats the case ->
      'uneconomic by ledger';
    * the CONFIRMED mineral carriers have no processing consumer
      (route_facts: published engineering knowledge) -> 'no processing
      route'.
    A cell with NO map entry mines (never an invented decline); the
    reasons are recorded by the caller (the brain's economic memory).
    """
    belief = beliefs.cells.get(cell)
    if belief is None or belief.refuted:
        return True, None
    claim = KIND_CLAIM.get(belief.kind, "")
    claim_methods = [
        m for m, sight in LAB_METHOD_SIGHT.items() if claim in sight
    ]
    surface_confirmed = (
        any(belief.lab_seen.get(m) == "confirmed" for m in claim_methods)
        or belief.grade == sensing.KNOWLEDGE_CONFIRMED
    )
    deep_top = None
    if _mag_anomaly_here(obs) and cell == (obs.unit.x, obs.unit.y) \
            and not surface_confirmed:
        # a buried magnetic source under a contact-barren surface: the
        # agent's own estimate puts its top at the GPR band's floor --
        # beyond the rover rig by the published numbers themselves
        deep_top = sensing.GPR_PENETRATION_M
    ledger = reserve_ledger(
        estimate_deposit(cell, belief, deep_top_m=deep_top),
        belief.grade,
        _agent_caps(),
        _agent_econ(),
    )
    if ledger.technically_recoverable_kg <= 1e-9:
        return False, "below rig reach"
    resource = max(ledger.mineral_resource_kg, 1e-9)
    if ledger.economically_extractable_kg / resource < ECON_SHARE_FLOOR:
        return False, "uneconomic by ledger"
    # route facts: a CONFIRMED carrier assemblage with no processing
    # consumer is unrefinable -- the drill does not chase it
    if belief.lab_seen.get("XRD") == "confirmed":
        seen = _xrd_phases_at(obs, cell)
        if seen and not any(route_material(pid) for pid in seen):
            return False, "no processing route"
    return True, None


# ===========================================================================
# GEO-11 slice 2 (TZ PART XX 61.2, night 67 wave 2, task N67-F):
# the EV SURVEY PLANNER -- a PURE function of (belief map, candidates,
# observation snapshot, budget). Firewall: not one symbol of world
# truth, not one random draw anywhere (the routing is deterministic).
# ===========================================================================


@dataclass(frozen=True)
class SurveyBudget:
    """The physical budgets a survey op must fit (parameters, not scores).

    ``energy_kj`` -- the craft's own tank ABOVE the survival/return
    reserve (the ENERGY_RESERVE_FRAC bar the slice-1 gate already
    enforces; an op that would breach it strands the craft -- a
    physics bug, not a plan). ``rack_kg_free`` -- the sample rack's
    free mass (the finite rack is a physical cap on takes).
    """

    energy_kj: float
    rack_kg_free: float

    @classmethod
    def from_obs(cls, obs: ObservationSnapshot) -> SurveyBudget:
        reserve = ENERGY_RESERVE_FRAC * obs.unit.battery_kwh
        energy_kj = max(0.0, (obs.unit.energy_kwh - reserve) * 3600.0)
        return cls(
            energy_kj=energy_kj,
            rack_kg_free=max(0.0, _rack_cap(obs) - _rack_kg(obs)),
        )


def _book_kg(
    cell: tuple[int, int],
    belief: CellBelief,
    *,
    grade: str | None = None,
    share_wt_pct: float | None = None,
) -> float:
    """The agent's own booked economically-extractable kg -- the VALUE currency.

    The current books by default; a HYPOTHETICAL books under an outcome
    (the planner's detect/censor scenarios): the grade the map would
    hold and the claim component's share it would measure. Everything
    else is the belief as-is -- the estimate never invents a value the
    agent has no measurement for (the estimate_deposit contract).
    """
    b = belief
    if grade is not None or share_wt_pct is not None:
        claim = KIND_CLAIM.get(belief.kind, "")
        lab_share = dict(belief.lab_share)
        if share_wt_pct is not None:
            lab_share[claim] = (float(share_wt_pct), 1e-6)
        b = CellBelief(
            mean=belief.mean,
            var=belief.var,
            n_meas=belief.n_meas,
            kind=belief.kind,
            grade=(grade if grade is not None else belief.grade),
            lab_share=lab_share,
        )
    ledger = reserve_ledger(
        estimate_deposit(cell, b), b.grade, _agent_caps(), _agent_econ()
    )
    return max(0.0, ledger.economically_extractable_kg)


def _residual(belief: CellBelief, component: str) -> float:
    """The component's residual uncertainty fraction (1 = never measured).

    share_var / (share_var + SHARE_PRIOR_VAR): the honest decay of a
    cross-check's catch value -- a wide fresh posterior has everything
    left to catch, a tight confirmed one nothing (the deficit-driven
    value: the method is chosen by WHICH component still carries
    sigma, TZ 61.2's own criterion).
    """
    pair = belief.lab_share.get(component)
    var = float(pair[1]) if pair is not None else SHARE_PRIOR_VAR
    return var / (var + SHARE_PRIOR_VAR)


def _method_value(
    belief: CellBelief,
    cell: tuple[int, int],
    method: str,
    runnable: tuple[str, ...],
) -> tuple[float, str]:
    """(value kg, value class) of one laboratory method on one cell.

    The two-outcome book swing, in the agent's own kg -- the honest
    'expected value of information weighted by the probability the
    decision changes' (TZ 61.2):

    * CLAIM -- the first unconfirmed playbook method that sees the
      kind's claim component: a DETECTION (probability q from the
      share posterior vs the method's own LOD) books the truncated
      mean at the confirmed grade; a CENSOR either flags the
      recheck-suspension (the cell leaves the commit set -- the
      avoided wrong commit, the same predicate update_from_lab uses)
      or changes nothing. value = q*|B_detect - B_now| +
      (1-q)*|B_censor - B_now|.
    * ROUTE -- the carrier question on a confirmed elemental claim
      (XRD after XRF): the assemblage can die whole at the route
      verdict; value = q * ROUTE_RISK * B_now * residual(mineralogy).
    * SPLIT -- TGA's structural band after the free water is
      confirmed: real resource at a discounted share.
    * CROSS -- a re-run/secondary look: the laboratory-error catch,
      decaying with the component's residual uncertainty.

    The class labels ride the option (the plan's reason strings and
    the LLM advice publish them -- facts, never scores).
    """
    if belief.refuted:
        return 0.0, "refuted cell"
    spec = _LAB_SPECS[method]
    sight = LAB_METHOD_SIGHT.get(method, ())
    component = sight[0] if sight else "bulk"
    lod = float(spec.lod_wt_pct or 0.0)
    b_now = _book_kg(cell, belief)
    if b_now <= 1e-9:
        return 0.0, "no book at stake"
    claim = KIND_CLAIM.get(belief.kind, "")
    question = _KIND_QUESTION.get(belief.kind, "ore_grade")
    playbook = sampling.SURVEY_PLAYBOOK.get(question, ("XRF",))
    claim_sight = tuple(
        m for m in playbook if claim in LAB_METHOD_SIGHT.get(m, ())
    )
    claim_confirmed = any(
        belief.lab_seen.get(m) == "confirmed" for m in claim_sight
    )
    if component == claim and claim in sight:
        first_unconfirmed = next(
            (
                m
                for m in claim_sight
                if m in runnable
                and belief.lab_seen.get(m) != "confirmed"
            ),
            None,
        )
        if not claim_confirmed and method == first_unconfirmed:
            pair = belief.lab_share.get(component,
                                        (SHARE_PRIOR_MEAN, SHARE_PRIOR_VAR))
            q = p_above(pair[0], pair[1], lod)
            b_detect = _book_kg(
                cell, belief,
                grade="confirmed",
                share_wt_pct=truncated_mean(pair[0], pair[1], lod),
            )
            suspends = (
                p_usable(belief) >= P_COMMIT
                and pair[0] >= 2.0 * max(lod, 1.0)
            )
            b_censor = 0.0 if suspends else b_now
            return (
                q * abs(b_detect - b_now) + (1.0 - q) * abs(b_censor - b_now),
                "claim deficit",
            )
        if claim_confirmed:
            if method == "TGA":
                pair = belief.lab_share.get(component,
                                            (SHARE_PRIOR_MEAN, SHARE_PRIOR_VAR))
                q = p_above(pair[0], pair[1], lod)
                return q * SPLIT_GAIN * b_now, "structural split"
            pair = belief.lab_share.get(component,
                                        (SHARE_PRIOR_MEAN, SHARE_PRIOR_VAR))
            q = p_above(pair[0], pair[1], lod)
            return (
                q * CROSS_GAIN * b_now * _residual(belief, component),
                "cross-check",
            )
        # a later claim-sight method before the claim is confirmed:
        # redundant with the first (the claim carrier carries the value)
        return 0.0, "redundant before the claim method"
    if component == "mineralogy" and claim == "elements" and claim_confirmed:
        pair = belief.lab_share.get("mineralogy",
                                    (SHARE_PRIOR_MEAN, SHARE_PRIOR_VAR))
        q = p_above(pair[0], pair[1], lod)
        return (
            q * ROUTE_RISK * b_now * _residual(belief, "mineralogy"),
            "carrier/route question",
        )
    # bulk properties / an unrelated component: the cross-check class
    pair = belief.lab_share.get(component,
                                (SHARE_PRIOR_MEAN, SHARE_PRIOR_VAR))
    q = p_above(pair[0], pair[1], max(lod, 1e-6))
    return (
        q * CROSS_GAIN * b_now * _residual(belief, component),
        "cross-check",
    )


def _window_value(belief: CellBelief, cell: tuple[int, int]) -> float:
    """The FREE alternative's value: one more mast window on the cell.

    4*p*(1-p) (the commit doubt, normalized to peak 1) x the current
    book x beliefs.window_resolution (the share of the remaining
    kg-doubt one window actually resolves). The paid contact options
    must beat THIS -- the free instrument's honest baseline.
    """
    p = p_usable(belief)
    return 4.0 * p * (1.0 - p) * _book_kg(cell, belief) * window_resolution(belief)


# ---------------- the plan (pure data; the caller maps it to actions) --------


@dataclass(frozen=True)
class SurveyOption:
    """One ranked candidate investigation (facts + prices, never scores).

    ``value_kg`` -- the expected book swing (the agent's own kg);
    ``net_kg`` -- the value MINUS the free window alternative on the
    same target (the honest marginal worth of PAYING for the
    information); ``energy_kj`` -- the physical debit against the
    budget; ``cost_kj`` -- the preference denominator (energy + the
    clock's opportunity weight + the drill's jam premium);
    ``blocked`` -- None | 'energy' | 'rack' (WHICH physical budget
    cut the option, when it did).
    """

    verb: str  # "analyze" | "dig" | "drill"
    action: Action
    target: tuple[int, int]
    method: str | None
    value_kg: float
    net_kg: float
    energy_kj: float
    cost_kj: float
    rack_kg: float
    value_class: str
    blocked: str | None = None

    @property
    def score(self) -> float:
        return self.value_kg / max(self.cost_kj, 1.0)

    def sort_key(self) -> tuple:
        return (
            0 if self.blocked is None else 1,
            -self.score,
            self.cost_kj,
            self.verb,
            self.target,
            self.method or "",
        )


@dataclass(frozen=True)
class SurveyPlan:
    """The ranked survey verdict (one poll of the cycle).

    ``verdict``:
      * "act" -- a paid option clears its net and its budgets: the
        best action is proposed;
      * "wait_budget" -- a paid option would be worth it but the
        ENERGY budget cannot afford it: wait (the tank recharges; the
        physics decides when);
      * "route_on" -- nothing clears the net (every candidate's
        marginal value over the free instrument is ~zero or negative,
        or the block is the RACK, which waiting does not free): the
        survey declines to spend -- the routing (the free window, the
        mine/travel ladder) takes over. 'There is nothing worth
        paying for here' is the honest verdict, not a penalty.
    """

    verdict: str
    ranked: tuple[SurveyOption, ...]
    best: SurveyOption | None


def _analyze_options(
    beliefs: BeliefStore,
    obs: ObservationSnapshot,
    lab_done: set[tuple[str, str]],
) -> list[SurveyOption]:
    """Every runnable laboratory analysis on the racked samples.

    Deterministic: the rack in sample_id order, the methods in the
    playbook's own order. The mass filter is physics (an instrument
    cannot run on a sample smaller than its own preparation needs);
    the (sample, method) exactly-once filter is the brain's lab_done
    bookkeeping. The analysis consumes rack mass and frees the finite
    rack -- its rack debit is zero.
    """
    here = (obs.unit.x, obs.unit.y)
    out: list[SurveyOption] = []
    for entry in sorted(_rack_entries(obs), key=lambda e: str(e["sample_id"])):
        sample_id = str(entry["sample_id"])
        mass_kg = float(entry.get("mass_kg") or 0.0)
        site = (
            int(entry.get("x", here[0])),
            int(entry.get("y", here[1])),
        )
        belief = beliefs.cells.get(site)
        kind = belief.kind if belief is not None else "unknown"
        question = _KIND_QUESTION.get(kind, "ore_grade")
        playbook = sampling.SURVEY_PLAYBOOK.get(question, ("XRF",))
        runnable = tuple(
            m for m in playbook
            if mass_kg + 1e-9 >= float(_LAB_SPECS[m].sample_mass_kg)
            and (sample_id, m) not in lab_done
        )
        for method in runnable:
            spec = _LAB_SPECS[method]
            belief = beliefs.cells.get(site)
            if belief is None:
                value, vclass = 0.0, "no map entry"
            else:
                value, vclass = _method_value(belief, site, method, runnable)
            cost = float(spec.energy_kj) + TIME_ENERGY_KJ_PER_MIN * float(
                spec.time_min
            )
            out.append(SurveyOption(
                verb="analyze",
                action=AnalyzeSample(sample_id=sample_id, method=method),
                target=site,
                method=method,
                value_kg=value,
                net_kg=value,  # the mast cannot see the bench: no free alt
                energy_kj=float(spec.energy_kj),
                cost_kj=cost,
                rack_kg=0.0,
                value_class=vclass,
            ))
    return out


def _drill_time_bound_min() -> float:
    """The rover drill's conservative wall-clock bound (competent rock)."""
    rate = sampling.penetration_rate_m_per_min(150.0, sampling.ROVER_DRILL.power_w)
    if rate <= 1e-9:
        return 60.0
    return sampling.ROVER_DRILL.max_depth_m / rate


def _take_options(
    beliefs: BeliefStore,
    candidates,
    obs: ObservationSnapshot,
    declined: set[tuple[int, int]],
) -> list[SurveyOption]:
    """The contact-check options on the doubt-band candidate cells.

    Eligibility is the slice-1 physics: P(usable) inside the doubt
    band, a spectral kind to check, not declined, not refuted. The
    VERB is physics too (the scoop on loose ground, the coring run on
    consolidated kinds / a GPR contact / a magnetic anomaly). The
    VALUE is the chain the take enables (the deficit analysis the
    sample makes possible) weighted by the commit-doubt relevance;
    the COST prices the whole chain up front (the take PLUS the
    analysis it exists for -- a myopic one-step EV that never lets a
    take free-ride), plus the drill's published jam-risk premium.
    The NET subtracts the free window's value on the same cell: the
    paid contact must teach more than the mast already would.
    """
    out: list[SurveyOption] = []
    for cell in sorted(set(candidates)):
        belief = beliefs.cells.get(cell)
        if belief is None or belief.refuted or cell in declined:
            continue
        p = p_usable(belief)
        if not (P_DOUBT_FLOOR <= p < P_COMMIT):
            continue
        if belief.kind == "unknown":
            continue
        question = _KIND_QUESTION.get(belief.kind, "ore_grade")
        playbook = sampling.SURVEY_PLAYBOOK.get(question, ("XRF",))
        chain_method = choose_method(belief)
        chain_spec = _LAB_SPECS[chain_method]
        chain_value, vclass = _method_value(belief, cell, chain_method, playbook)
        relevance = RELEVANCE_BASE + RELEVANCE_DOUBT * p * (1.0 - p)
        value = chain_value * relevance
        net = value - _window_value(belief, cell)
        if belief.kind == "regolith" and not _gpr_contact_here(obs) \
                and not _mag_anomaly_here(obs):
            energy = float(sampling.ROVER_SCOOP.op_energy_kj) + float(
                chain_spec.energy_kj
            )
            cost = energy + TIME_ENERGY_KJ_PER_MIN * (
                float(sampling.ROVER_SCOOP.op_time_min) + float(chain_spec.time_min)
            )
            out.append(SurveyOption(
                verb="dig",
                action=DigSample(
                    x=cell[0], y=cell[1],
                    target_kg=sampling.ROVER_SCOOP.sample_mass_kg,
                ),
                target=cell,
                method=chain_method,
                value_kg=value,
                net_kg=net,
                energy_kj=energy,
                cost_kj=cost,
                rack_kg=float(sampling.ROVER_SCOOP.sample_mass_kg),
                value_class=vclass,
            ))
            continue
        energy = _drill_energy_bound_kj() + float(chain_spec.energy_kj)
        # the jam-risk premium: the published per-interval base rate x
        # the op energy (the expected redo share -- a spec-sheet risk,
        # never a random draw)
        energy *= 1.0 + sampling.ROVER_DRILL.jam_base_rate
        cost = energy + TIME_ENERGY_KJ_PER_MIN * (
            _drill_time_bound_min() + float(chain_spec.time_min)
        )
        out.append(SurveyOption(
            verb="drill",
            action=DrillCore(
                x=cell[0], y=cell[1],
                target_depth_m=sampling.ROVER_DRILL.max_depth_m, rig="rover",
            ),
            target=cell,
            method=chain_method,
            value_kg=value,
            net_kg=net,
            energy_kj=energy,
            cost_kj=cost,
            rack_kg=_CORE_MASS_BOUND_KG,
            value_class=vclass,
        ))
    return out


def survey_plan(
    beliefs: BeliefStore,
    candidates,
    obs: ObservationSnapshot,
    budget: SurveyBudget,
    *,
    lab_done: set[tuple[str, str]] = frozenset(),
    declined: set[tuple[int, int]] = frozenset(),
) -> SurveyPlan:
    """The EV-ranked choice of the NEXT investigation (TZ 61.2).

    A PURE function of (map, candidates, snapshot, budgets): enumerate
    every feasible option (analyze the racked samples / take the
    doubt-band candidates), price each in the agent's own books
    (expected swing, kg) against its physical cost (energy + clock +
    risk), subtract the FREE instrument's value from the paid options
    (the mast window already resolves part of the doubt -- the paid
    contact must beat it or the honest verdict is to not pay), cut
    every option the physical budgets refuse (the survival energy
    reserve, the finite rack), and rank by value per cost.

    Truthfulness: the nets can be ~zero or negative for EVERY
    candidate -- then the plan says so ('route_on': there is nothing
    here worth spending physical budget on; the free window and the
    routing own the cell) or 'wait_budget' (the option is worth it,
    the tank is not -- the physics decides when, not a penalty). No
    game score is computed anywhere: every number is a mass, an
    energy, a time or a probability from the map's own posteriors.
    """
    options = _analyze_options(beliefs, obs, set(lab_done))
    options += _take_options(beliefs, candidates, obs, set(declined))
    viable: list[SurveyOption] = []
    for op in options:
        if op.net_kg <= NET_EPS_KG:
            continue
        if op.energy_kj > budget.energy_kj + 1e-9:
            viable.append(
                SurveyOption(
                    verb=op.verb, action=op.action, target=op.target,
                    method=op.method, value_kg=op.value_kg, net_kg=op.net_kg,
                    energy_kj=op.energy_kj, cost_kj=op.cost_kj,
                    rack_kg=op.rack_kg, value_class=op.value_class,
                    blocked="energy",
                )
            )
            continue
        if op.rack_kg > budget.rack_kg_free + 1e-9:
            viable.append(
                SurveyOption(
                    verb=op.verb, action=op.action, target=op.target,
                    method=op.method, value_kg=op.value_kg, net_kg=op.net_kg,
                    energy_kj=op.energy_kj, cost_kj=op.cost_kj,
                    rack_kg=op.rack_kg, value_class=op.value_class,
                    blocked="rack",
                )
            )
            continue
        viable.append(op)
    ranked = tuple(sorted(viable, key=SurveyOption.sort_key))
    if ranked and ranked[0].blocked is None:
        return SurveyPlan(verdict="act", ranked=ranked, best=ranked[0])
    if any(op.blocked == "energy" for op in ranked):
        # the tank recharges: the op is worth it, the physics is not
        # there yet -- wait, do not dig a hole the craft cannot climb
        return SurveyPlan(verdict="wait_budget", ranked=ranked, best=None)
    # nothing worth paying for (or only rack-blocked takes: waiting
    # does not free a spent rack) -- the survey declines to spend
    return SurveyPlan(verdict="route_on", ranked=ranked, best=None)


# ------- GEO-11 remainder 2 (N70-A, night 70): the cross-world deep EV search --
#
# The night-67/68 registration: «глубокий EV-поиск между мирами». The
# shipped survey_plan is the INTRA-WORLD optimum (pinned, untouched);
# the registered gap is the NEXT-WORLD ranking -- when the surface's
# prospects are exhausted/declined, which measured world maximizes the
# expected value of the NEXT survey campaign. A PURE function of the
# ship's own books (the ai_memory geo_worlds records -- own-measured or
# second-hand inherited, with their confidence/provenance grades), the
# current surface's residual state and the environment's own hop-menu
# tickets: observations + books in, a ranked decision out; no truth
# symbol, no random draw anywhere (the survey_plan discipline).

#: The honest survey ticket's ROUND-TRIP factor: outbound + the same
#: back (the my_bot survey-jump precedent, night 63 -- a prospector
#: never flies one-way into a fuel trap on a guess). The one-way price
#: is the ship's own hop-menu quote (the environment's row the fleet
#: survey policy itself prices); the round trip is that ticket DOUBLED
#: -- the same arithmetic my_bot's unmeasured-tour policy runs
#: (2.0 x ticket x margin). Class-C registration: the brain-level seam
#: publishes facts and carries NO adaptive margin (a margin is a
#: policy actor's learned state; the brain is a fact engine).
SURVEY_ROUND_TRIP = 2.0

#: The advice's next-world rows cap (the advice's own bounded style:
#: the cells cap at 8, the ledger at 4 -- the LLM context stays
#: bounded; the full menu stays in the pilot's own hop-menu quote).
NEXT_WORLD_ROWS = 8


@dataclass(frozen=True)
class WorldOption:
    """One ranked NEXT-WORLD candidate (facts + prices, never scores).

    ``world_class``: "measured" -- the record holds LIVE measured
    cells (a kg book the EV can price); "surveyed" -- a record exists
    but no live cell book (the first-pass richness row only, or every
    measured cell dead by the record's own facts -- known, never
    unknown, but unpriceable in the EV currency); "unknown" -- no
    record at all (the never-known class; nothing about that body's
    deposits is knowable from this ledger). ``expected_kg`` -- the
    record's live measured cells, each dressed by its own knowledge
    grade (the ledger's own KNOWLEDGE_DRESSING table), times the
    record-level confidence (own 1.0, inherited degraded per
    generation); ``round_trip_kg`` -- the honest survey ticket
    (SURVEY_ROUND_TRIP x the menu's one-way quote); ``score`` -- the
    value-per-cost the ranking reads (the SurveyOption.score
    precedent); ``affordable`` -- the round-trip ticket against the
    craft's own tank (None = the tank was not priced -- the honest
    unpriced-unknown doctrine, never a silent pass or fail).
    """

    planet_id: str
    world_class: str
    provenance: str
    measured_cells: int
    live_cells: int
    confidence: float
    expected_kg: float
    one_way_kg: float
    round_trip_kg: float
    score: float
    affordable: bool | None

    def sort_key(self) -> tuple:
        """The ranking: measured worlds by EV score, then the bookless
        worlds by the honest price of the look (the my_bot tour rule:
        the unknown is ranked by the COST of asking, never by a
        guess), ties break deterministically by planet id."""
        if self.world_class == "measured":
            return (0, -self.score, self.round_trip_kg, self.planet_id)
        order = 1 if self.world_class == "surveyed" else 2
        return (order, self.round_trip_kg, self.planet_id)


def _record_live_rows(rec: dict) -> list[dict]:
    """The record's LIVE measured rows: the measured cells its own
    deposit-facts do not mark dead.

    A cell the record's facts verdict 'refuted' (the world's one-shot
    depletion) or 'decline' (the ledger verdict the measuring state
    recorded) is not a live prospect for the book it rides -- the
    wrong-hypothesis cost and the economic refusal stay recorded facts.
    The verdicts themselves ride verbatim (an inherited record keeps
    them at the record's confidence -- the values are the parent's
    own words, never re-derived).
    """
    facts = rec.get("deposit_facts") or {}
    dead = {
        str(k)
        for k, v in facts.items()
        if isinstance(v, dict) and str(v.get("verdict")) in ("refuted", "decline")
    }
    live = []
    for row in rec.get("measured") or ():
        site = row.get("site")
        if not isinstance(site, (list, tuple)) or len(site) != 2:
            continue  # not a site row the packer ever wrote: skipped
        try:
            key = f"{int(site[0])},{int(site[1])}"
        except (TypeError, ValueError):
            continue  # never guessed onto a cell (the beliefs doctrine)
        if key in dead:
            continue
        live.append(row)
    return live


def world_survey_plan(
    geo_worlds: dict | None,
    here_pid: str,
    tickets: dict,
    *,
    fuel_kg: float | None = None,
) -> tuple[WorldOption, ...]:
    """The cross-world deep EV ranking (N70-A): the NEXT campaign's world.

    PURE: the ship's geo_worlds records + the hop menu's one-way
    tickets in; the ranked candidates out (identical inputs -> the
    identical ranking; no truth symbol, no draw -- the audit battery
    re-derives the ranking from the books). A world without a finite
    menu ticket is not a candidate at all (no honest price, no
    flight -- the menu's own not-published doctrine); the CURRENT
    world never ranks (the ranking is for the NEXT campaign). The
    ranking rule (the my_bot fleet precedent at the BRAIN level):
    measured worlds by the EV score (the live book x confidence over
    the round-trip ticket), the bookless after them by the price of
    the look -- the unknown NEVER outranks a measured world on a
    guess.
    """
    records = geo_worlds if isinstance(geo_worlds, dict) else {}
    out: list[WorldOption] = []
    for pid in sorted(tickets):
        if str(pid) == str(here_pid):
            continue  # the current world: the ranking is for the NEXT one
        try:
            one_way = float(tickets[pid])
        except (TypeError, ValueError):
            continue
        if one_way != one_way or one_way <= 0.0:  # NaN / a free lunch: no honest price
            continue
        rec = records.get(str(pid))
        if not isinstance(rec, dict):
            rec = None
        if rec is None:
            out.append(WorldOption(
                planet_id=str(pid),
                world_class="unknown",
                provenance="",
                measured_cells=0,
                live_cells=0,
                confidence=0.0,
                expected_kg=0.0,
                one_way_kg=one_way,
                round_trip_kg=SURVEY_ROUND_TRIP * one_way,
                score=0.0,
                affordable=_affordable(fuel_kg, SURVEY_ROUND_TRIP * one_way),
            ))
            continue
        confidence = float(rec.get("confidence", 1.0) or 0.0)
        measured = [r for r in (rec.get("measured") or ())
                    if isinstance(r, dict) and isinstance(r.get("site"), (list, tuple))]
        live = _record_live_rows(rec)
        book = 0.0
        for row in live:
            grade = str(row.get("grade", ""))
            book += float(row.get("mean", 0.0) or 0.0) * KNOWLEDGE_DRESSING.get(grade, 0.0)
        expected = confidence * book
        round_trip = SURVEY_ROUND_TRIP * one_way
        out.append(WorldOption(
            planet_id=str(pid),
            world_class="measured" if live else "surveyed",
            provenance=str(rec.get("provenance", "")),
            measured_cells=len(measured),
            live_cells=len(live),
            confidence=confidence,
            expected_kg=expected,
            one_way_kg=one_way,
            round_trip_kg=round_trip,
            score=expected / max(round_trip, 1.0),
            affordable=_affordable(fuel_kg, round_trip),
        ))
    return tuple(sorted(out, key=WorldOption.sort_key))


def _affordable(fuel_kg: float | None, round_trip_kg: float) -> bool | None:
    """The round-trip ticket against the craft's own tank.

    The my_bot affordability arithmetic at the brain level (the tank
    covers the round trip, the same comparison the fleet survey
    policy runs); None = the tank was not priced -- the honest
    unpriced unknown, never a silent verdict.
    """
    if fuel_kg is None:
        return None
    return fuel_kg + 1e-9 >= round_trip_kg


def surface_residual(
    beliefs: BeliefStore, declined: object = None
) -> dict:
    """The current surface's residual prospect state (the trigger facts).

    ``live_prospects`` -- the map's non-refuted cells at/above the
    doubt-band floor (the smallest honest prospect line: below it a
    cell is noise, not a prospect); ``exhausted`` -- measurements
    exist and NONE is a live prospect (an unmeasured map is NOT
    exhausted -- the survey has not started); ``declined`` -- the
    brain's economic memory count. These are the facts the deep EV
    search's registered trigger reads (the surface's prospects
    exhausted/declined -> the NEXT-world ranking is the live
    question); published as facts, never as a hidden switch.
    """
    live = 0
    refuted = 0
    for cell in beliefs.cells.values():
        if cell.refuted:
            refuted += 1
        elif p_usable(cell) >= P_DOUBT_FLOOR:
            live += 1
    try:
        declined_n = len(declined or ())
    except TypeError:
        declined_n = 0
    return {
        "live_prospects": live,
        "refuted": refuted,
        "declined": declined_n,
        "exhausted": bool(beliefs.cells) and live == 0,
    }


# ---------------- the LLM-pilot advice seam (TZ 61.5, GEO-11 slice 2) --------


def survey_advice(
    beliefs: BeliefStore,
    obs: ObservationSnapshot,
    *,
    geo_worlds: dict | None = None,
    here_pid: str = "",
    tickets: dict | None = None,
    fuel_kg: float | None = None,
    declined: object = None,
) -> dict:
    """The compact factual survey summary for an LLM pilot's context.

    N70-A (night 70): the optional keyword block feeds the CROSS-WORLD
    deep EV search -- the ship's geo_worlds records, the hop menu's
    one-way tickets, the craft's tank and the brain's declined book
    (the surface's residual flags). Additive contract: the two-argument
    call publishes EXACTLY the pre-N70-A keys (the next_worlds key
    rides only when the world inputs are provided -- the advice adds
    keys, never changes one).

    EVERYTHING the pilot needs to consume the route knowledge and the
    agent's own books, and NOTHING else: the belief rows (the map's
    own posteriors + lab ladder), the STRUCTURE book (states,
    probabilities, anomalies, the spent-ops prices, the revision
    method where a conflict stands), the ledger verdicts on the
    commit candidates (mine_or_decline's own reasons), the ROUTE
    verdicts for the confirmed carriers (published engineering
    knowledge: which phases carry a routable VON material), the
    physical budgets, and the recent measurement log with its
    provenance. JSON-safe, deterministic, and TRUTH-FREE by key set
    (pinned): no world state, no composition, no typed-map accessor
    ever rides it -- the same public facts the snapshot blocks carry.

    THE SEAM (registered for the orchestrator -- foreign files are
    NOT touched here): publish exactly where the existing geo blocks
    ride -- universe/sim.py _bot_observation's rover_info block (the
    world_survey / memory.geo_worlds precedent, additive key, gated
    VON_SURVEY_BRAIN so the closed-gate observation stays
    byte-identical):

        if survey_brain_active() and rover_unit is not None:
            rover_info["survey_advice"] = survey_brain.survey_advice(
                rover_unit.brain.beliefs, <the rover's latest snapshot>)

    The snapshot argument is the rover's OWN ObservationSnapshot (the
    same public blocks survey_step reads); on the ship's observation
    the rover's snapshot is the poll the surface builds -- the sim's
    rover telemetry path already touches both ends (the beliefs live
    on rover_unit.brain, the snapshot on the surface's observation
    builder), so the wiring is one additive call at that seam.
    """
    here = (obs.unit.x, obs.unit.y)
    # -- the belief rows: the decision-relevant cells (the top by
    #    observation value -- where the doubt is), the underfoot cell
    #    always included, bounded to 8 rows.
    ranked_cells = sorted(
        beliefs.cells.items(),
        key=lambda kv: (-observation_value(kv[1]), kv[0]),
    )[:8]
    if here in beliefs.cells and here not in [c for c, _ in ranked_cells]:
        ranked_cells.append((here, beliefs.cells[here]))
    cells = []
    for cell, c in sorted(ranked_cells):
        cells.append({
            "site": [int(cell[0]), int(cell[1])],
            "spectral_kind": str(c.kind),
            "p_usable": round(p_usable(c), 3),
            "believed_kg": round(float(c.mean), 1),
            "grade": str(c.grade),
            "lab_seen": dict(sorted(c.lab_seen.items())),
            "recheck": bool(c.recheck),
            "refuted": bool(c.refuted),
        })
    # -- the ledger verdicts on the commit candidates (cap 4, sorted)
    ledger = []
    for cell in beliefs.commit_candidates()[:4]:
        ok, reason = mine_or_decline(beliefs, cell, obs)
        ledger.append({
            "site": [int(cell[0]), int(cell[1])],
            "verdict": "mine" if ok else "decline",
            "reason": reason or "",
        })
    # -- the route verdicts: the lab log's confirmed XRD phases and
    #    the VON material each carries (published engineering facts)
    phases: dict[str, str] = {}
    for cell, c in sorted(beliefs.cells.items()):
        if c.lab_seen.get("XRD") != "confirmed":
            continue
        for pid in sorted(_xrd_phases_at(obs, cell)):
            phases[pid] = route_material(pid) or ""
    budget = SurveyBudget.from_obs(obs)
    out = {
        "cells": cells,
        "structures": beliefs.structure_rows(cap=8),
        "ledger": ledger,
        "route": phases,
        "budget": {
            "energy_above_reserve_kj": round(budget.energy_kj, 1),
            "rack_free_kg": round(budget.rack_kg_free, 2),
        },
        "measurements": [dict(rec) for rec in beliefs.log[-8:]],
        "note": (
            "the prospector's OWN beliefs and books (never ground "
            "truth); route = which confirmed carriers process to a "
            "VON material; structures = the hypothesis book with its "
            "spent-ops price (wrong hypotheses stay recorded)"
        ),
    }
    if geo_worlds is not None:
        # N70-A: the cross-world deep EV search rides the advice (the
        # ranked NEXT-world candidates + the current surface's residual
        # flags -- additive keys only, gated on the caller providing
        # the world inputs).
        ranked = world_survey_plan(
            geo_worlds, here_pid, tickets or {}, fuel_kg=fuel_kg
        )
        out["next_worlds"] = {
            "here_residual": surface_residual(beliefs, declined),
            "candidates": [
                {
                    "planet_id": o.planet_id,
                    "class": o.world_class,
                    "provenance": o.provenance,
                    "measured_cells": o.measured_cells,
                    "live_cells": o.live_cells,
                    "confidence": round(o.confidence, 4),
                    "expected_kg": round(o.expected_kg, 1),
                    "one_way_kg": round(o.one_way_kg, 1),
                    "round_trip_kg": round(o.round_trip_kg, 1),
                    "score": round(o.score, 6),
                    "affordable": o.affordable,
                }
                for o in ranked[:NEXT_WORLD_ROWS]
            ],
            "note": (
                "the cross-world deep EV ranking (N70-A): each world's "
                "LIVE measured book x its record confidence over the "
                "honest round-trip ticket (outbound + the same back); "
                "a bookless world ranks by the price of the look, "
                "never by a guess -- the unknown never outranks a "
                "measured one"
            ),
        }
    return out


# ---------------- the route-knowledge summary (TZ 61.5, GEO-11 slice 3) ------


def route_knowledge() -> dict:
    """The §61.5 engineering-knowledge summary for the AI pilot context.

    TZ PART XX 61.5 -- the AI must KNOW: which minerals CARRY the needed
    elements; which PROCESSES extract them; which BYPRODUCTS arise; which
    IMPURITIES interfere with processing; which operations the AVAILABLE
    equipment cannot do; which materials cannot be obtained with current
    technologies. Everything below is PUBLISHED ENGINEERING KNOWLEDGE
    (the plant's spec sheet): composed from the existing facts tables --
    ore_deposits.route_facts (the carriers), beneficiation.method_facts
    (the physical-separation methods with their honest limitations --
    the leaching refusal is a first-class fact), refinery.water_class_facts
    (the distinct water routes and duties) and CARRIER_VENT (the
    mandatory byproduct gases) -- never from planet state: carrying it
    leaks no deposit; the agent must still MEASURE which carriers the
    ground holds (GEO-4/5) before any of it becomes actionable.
    Deterministic, JSON-safe, facts-only.
    """
    from vnp_sim.engineering.beneficiation import method_facts
    from vnp_sim.engineering.refinery import (
        CARRIER_VENT,
        water_class_facts,
    )

    caps = _agent_caps()
    rows = route_facts()
    # (1) carriers: which minerals hold which needed element and the VON
    #     material each routes to, at which demonstrated recovery.
    carriers = [
        {
            "phase": r["phase"],
            "target_kind": r["target_kind"],
            "target": r["target"],
            "material": r["material"],
            "recovery": r["recovery"],
            "vent": r["vent"],
        }
        for r in rows
    ]
    # (2) processes: the extraction routes -- which carriers feed each VON
    #     material, the physical-separation methods with their limitations,
    #     and the distinct water-class routes with their duties.
    materials: dict[str, list[str]] = {}
    for r in rows:
        if r["material"]:
            materials.setdefault(r["material"], []).append(r["phase"])
    # (3) byproducts: the mandatory route vents (CO2 calcination, SO2
    #     sulfide roast -- the gases the plant must handle, never store).
    # (4) impurity interference: the sulfide hosts (the SO2 roast
    #     penalty) and the abrasive phases that grind the bits (>= 0.5 on
    #     the published 0-1 scale -- the free-silica rule).
    interference = {
        "sulfide_roast_so2": sorted(
            pid for pid, vent in CARRIER_VENT.items() if vent == "so2"
        ),
        "abrasive_phases": {
            pid: round(route_abrasiveness(pid), 2)
            for pid in sorted(PHASE_TARGETS)
            if route_abrasiveness(pid) >= 0.5
        },
    }
    # (5) equipment-limited: the rover's own rig -- the depth classes its
    #     equipment cannot open and the reach it cannot drill past; the
    #     beneficiation limits (the leaching refusal, the collectorless
    #     flotation band) are carried by the method facts themselves.
    equipment = {
        "rig_reach_m": caps.rig_reach_m,
        "access_classes": list(caps.access_classes),
        "cannot_open": [
            cls for cls in ("surface", "shallow", "deep")
            if cls not in caps.access_classes
        ],
    }
    # (6) unobtainable: the target elements with NO VON material (the
    #     honest gangue -- registered gaps, never fake materials).
    unobtainable = sorted(
        {
            r["target"]
            for r in rows
            if r["target_kind"] == "element" and not r["material"]
        }
    )
    return {
        "carriers": carriers,
        "processes": {
            "materials": materials,
            "methods": method_facts(),
            "water_classes": water_class_facts(),
        },
        "byproducts": {pid: vent for pid, vent in sorted(CARRIER_VENT.items())},
        "impurity_interference": interference,
        "equipment_limits": equipment,
        "unobtainable_elements": unobtainable,
        "note": (
            "engineering knowledge (the plant's spec sheet), never planet "
            "truth: which carriers process to which VON material at which "
            "recovery, with which mandatory byproduct; the methods carry "
            "their own honest limitations (leaching is REFUSED -- no acid "
            "circuit); the water classes are distinct routes; deep-access "
            "bodies and depth beyond rig reach are beyond the rover's "
            "equipment; the unobtainable elements are the registered "
            "honest gaps"
        ),
    }
