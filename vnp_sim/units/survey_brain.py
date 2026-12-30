"""GEO-11 slice 1 (TZ PART XX 61, night 67): the survey-routing brain.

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
    CellBelief,
    p_usable,
)
from vnp_sim.world import sampling, sensing
from vnp_sim.world.deposits import KIND_HARDNESS
from vnp_sim.world.ore_deposits import (
    DepositModel,
    Economics,
    TechnicalCaps,
    reserve_ledger,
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

    Order of business (each step a pure function of the snapshot):
    1. FREE THE RACK FIRST -- a racked sample with an un-run playbook
       method is analyzed before anything else: the analysis consumes
       mass and frees the finite rack, so the bot never buries itself
       in 'rack full' refusals (the mass cap is physics, the discipline
       is the routing's).
    2. The marginal ground UNDERFOOT: P(usable) inside the doubt band
       -> the contact check. Regolith (the scoopable kind by the
       published hardness table) gets DigSample; consolidated kinds, a
       GPR stratigraphic contact inside the drill's reach, or a
       magnetometer anomaly over a marginal surface reading get
       DrillCore (depth/lithology is the question). The energy budget
       gates both: below the survival reserve the craft WAITS -- a
       proposal that strands the prospector is a physics bug, not a
       plan.
    """
    here = (obs.unit.x, obs.unit.y)
    # 1. the rack discipline: analyze before any new take
    for entry in sorted(_rack_entries(obs), key=lambda e: str(e["sample_id"])):
        sample_id = str(entry["sample_id"])
        mass_kg = float(entry.get("mass_kg") or 0.0)
        site_cell = beliefs.cells.get(
            (int(entry.get("x", here[0])), int(entry.get("y", here[1])))
        )
        methods = sampling.SURVEY_PLAYBOOK.get(
            _KIND_QUESTION.get(site_cell.kind if site_cell else "unknown", "ore_grade"),
            ("XRF",),
        )
        for method in methods:
            if (sample_id, method) in lab_done:
                continue
            spec = _LAB_SPECS[method]
            if mass_kg + 1e-9 < float(spec.sample_mass_kg):
                continue  # this method physically cannot run on the rest
            if not _energy_ok(obs, float(spec.energy_kj)):
                return Wait(ticks=30)  # the physical budget: wait, do not dig a hole
            return AnalyzeSample(sample_id=sample_id, method=method)
    # 2. the marginal ground underfoot
    cell = beliefs.cells.get(here)
    if cell is None or cell.refuted or here in declined:
        return None
    p = p_usable(cell)
    if not (P_DOUBT_FLOOR <= p < P_COMMIT):
        return None
    if cell.kind == "unknown":
        return None  # no spectral claim to check: the mast owes us a window first
    if cell.kind == "regolith" and not _gpr_contact_here(obs) \
            and not _mag_anomaly_here(obs):
        # scoopable ground (the published hardness table's own loose
        # class): the scoop is the cheap contact check
        if not _energy_ok(obs, sampling.ROVER_SCOOP.op_energy_kj):
            return Wait(ticks=30)
        if _rack_kg(obs) + sampling.ROVER_SCOOP.sample_mass_kg > _rack_cap(obs):
            return None  # no room: the rack discipline above frees it first
        return DigSample(x=here[0], y=here[1], target_kg=sampling.ROVER_SCOOP.sample_mass_kg)
    # consolidated kinds, a stratigraphic contact inside the drill's
    # reach, or a deep anomaly with a marginal surface reading: the
    # question is depth/lithology -> the coring run
    if not _energy_ok(obs, _drill_energy_bound_kj()):
        return Wait(ticks=30)
    if _rack_kg(obs) + _CORE_MASS_BOUND_KG > _rack_cap(obs):
        return None
    return DrillCore(
        x=here[0], y=here[1],
        target_depth_m=sampling.ROVER_DRILL.max_depth_m, rig="rover",
    )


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
    caps = TechnicalCaps(
        rig_reach_m=sampling.ROVER_DRILL.max_depth_m,
        access_classes=("surface", "shallow"),
    )
    econ = Economics(
        max_depth_m=sampling.ROVER_DRILL.max_depth_m,
        max_strip_ratio=None,  # surface mining: stripping unpriced
        energy_intensity_kj_per_kg=None,  # unpriced: the honest unknown
        max_energy_kj_per_kg=None,
    )
    ledger = reserve_ledger(
        estimate_deposit(cell, belief, deep_top_m=deep_top),
        belief.grade,
        caps,
        econ,
    )
    if ledger.technically_recoverable_kg <= 1e-9:
        return False, "below rig reach"
    resource = max(ledger.mineral_resource_kg, 1e-9)
    if ledger.economically_extractable_kg / resource < ECON_SHARE_FLOOR:
        return False, "uneconomic by ledger"
    # route facts: a CONFIRMED carrier assemblage with no processing
    # consumer is unrefinable -- the drill does not chase it
    if belief.lab_seen.get("XRD") == "confirmed":
        seen: set[str] = set()
        for result in obs.lab_results:
            if str(result.get("method")) != "XRD":
                continue
            prov = " ".join(str(p) for p in result.get("provenance") or ())
            if f"site=({cell[0]},{cell[1]})" not in prov:
                continue
            seen.update((result.get("raw") or {}).get("phases_wt_pct") or {})
        if seen and not any(route_material(pid) for pid in seen):
            return False, "no processing route"
    return True, None
