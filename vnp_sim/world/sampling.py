"""GEO-10 (TZ-PLANETARY-GEOLOGY PART XX section 60): real survey operations.

Spec reference: docs/TZ-PLANETARY-GEOLOGY.md PART XX, section 60 -- real
geological research operations, not presentations of them:

* 60.4 surface sampling -- ``dig_sample``: a scoop BITE of the shallowest
  layer, physically tied to (x, y, depth), with mass, contamination,
  time, energy and an honest refusal when the surface is consolidated
  beyond the scoop's cutting limit.
* 60.5 drilling and core -- ``drill_core``: layer-by-layer advance through
  the stratigraphic stack (``world/subsurface.py``), penetration slowing
  with strength, bit wear accumulating, duty-cycling when the rig's power
  draw exceeds its cooling limit, per-interval jamming and core loss
  (REAL drilling loses intervals), and DEPTH CAPPED BY THE EQUIPMENT --
  TZ 60.5's own clause: "the drilling depth must be limited by the real
  capabilities of the equipment, not by an arbitrary code limit" -- so
  asking the 2 m rover drill for 10 m is a REFUSAL, never a silent clamp.
* 60.6 laboratory analysis -- ``analyze_sample``: THE INFORMATION CONTENT
  IS METHOD-DEPENDENT (the TZ's core demand). XRF reports ELEMENTAL
  OXIDES with an LOD and a noise band and makes NO mineralogical claim;
  XRD reports the CRYSTALLINE phase list with modal estimates, is blind
  to amorphous phases, censors phases below its modal detection limit
  and makes NO element quantification; TGA reports FREE-vs-STRUCTURAL
  water release bands named by TEMPERATURE, never by element or phase;
  MOISTURE reports free/adsorbed water only; DENSITY reports bulk density
  and porosity. Every value derives from the truth (modal shares, oxide
  stoichiometry, water equivalents) PASSED THROUGH the method's noise and
  censoring -- never the raw truth, and a deep body the drill never
  reached never appears because the analysis only sees what the operation
  actually recovered.
* 60.7 provenance -- frozen records with JSON-safe ``to_facts()``: the
  raw instrument numbers stay SEPARATE from the explicitly-labeled
  interpretation (an agent may re-interpret later), each measurement
  carries instrument, method, site, depth, mass consumed, detection
  limit, error band and a provenance chain.

Randomness discipline (I-3, and the geochem.parcel_water_wt precedent):

* GROUND properties -- the jamming character of an interval, the core
  loss of a run, the fines contamination of a surface bite -- are SHA
  hashes of (planet id, x, y, depth) via core.rng's stream_seed/generator
  with a FIXED anchor seed: properties of the ground, so a save/load
  replay reproduces them byte-identically with no registry state and no
  rng position to carry.
* PER-RUN and PER-INSTRUMENT noise -- the operational run factor of an
  op and the lab instrument's noise realization -- are drawn from the
  caller-supplied ``rng`` generator (a core.rng factory product --
  ``generator``/``RngRegistry.get``; never a registry stream inside this
  module). Identical inputs + identical rng state -> identical records;
  that is the module's whole determinism contract.

PURE LIBRARY, NO RUNTIME WIRING YET: this is the truth-side engine for
stage GEO-10. The state.py/sim.py runtime verbs (rover actions, sample
storage, belief updates) are a LATER batch by the integrator -- every
operation here is a pure function of its arguments.

Honesty rules (the repo convention, enforced): every physical constant
carries its Class letter and a one-line justification; honestly unknown
values are ``None`` with a docstring note, never a convenient silent
constant; ``knowledge_grade`` is imported from ``world/sensing.py`` (the
single vocabulary) -- a recovered sample is CONTACT evidence.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from vnp_sim.core.rng import generator as _generator
from vnp_sim.core.rng import stream_seed as _stream_seed
from vnp_sim.world.mineralogy import (
    AMORPHOUS,
    MINERALS,
    formula_mass,
    phase_density_kg_m3,
    phase_is_ice,
    phase_oxide_report,
    phase_water_equivalent,
)
from vnp_sim.world.sensing import knowledge_grade

if TYPE_CHECKING:  # annotations only -- no runtime coupling to the model types
    from vnp_sim.world.subsurface import (
        StratigraphicLayer,
        SubsurfaceColumn,
    )

__all__ = [
    "CONTACT_KNOWLEDGE_GRADE",
    "DEEP_RIG",
    "DENSITY",
    "LAB_PRESETS",
    "MOISTURE",
    "ROVER_DRILL",
    "ROVER_SCOOP",
    "SURVEY_PLAYBOOK",
    "TGA",
    "XRD",
    "XRF",
    "CoreInterval",
    "CoreRecord",
    "DrillSpec",
    "GprBoundary",
    "GprRecord",
    "GprSpec",
    "LabSpec",
    "Measurement",
    "SampleMaterial",
    "SampleRecord",
    "ScoopSpec",
    "SurveyRecord",
    "SurveySpec",
    "analyze_sample",
    "core_from_facts",
    "dig_sample",
    "drill_core",
    "gpr_scan",
    "material_from_facts",
    "material_from_mineralogy",
    "penetration_rate_m_per_min",
    "record_from_facts",
    "sample_from_facts",
    "survey_site",
]


# ---------------------------------------------------------------------------
# Section 0. Shared honesty markers
# ---------------------------------------------------------------------------

#: The knowledge class a RECOVERED sample awards (TZ-12 via sensing.py's
#: single vocabulary -- contact evidence; never re-defined locally).
CONTACT_KNOWLEDGE_GRADE = knowledge_grade("contact")


# ---------------------------------------------------------------------------
# Section 1. Equipment (TZ 60.4/60.5/60.6 -- rover-scale reality, not arbitrary)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScoopSpec:
    """The prospector rover's scoop (TZ 60.4's extraction method).

    ``max_depth_m``
        The bite depth the arm can reach below the surface.
    ``sample_mass_kg``
        The nominal full-bite mass the scoop delivers.
    ``max_cut_mpa``
        The unconfined compressive strength ceiling the scoop can cut:
        loose granular soils are < ~1 MPa UCS, and a scoop is a steel
        blade on an arm, not a drill -- consolidated ground refuses.
    ``op_time_min`` / ``op_energy_kj``
        One dig-and-dump cycle's nominal cost.
    """

    max_depth_m: float
    sample_mass_kg: float
    op_time_min: float
    op_energy_kj: float
    max_cut_mpa: float = 1.0


#: The prospector rover's scoop preset.
#: max_depth 0.30 m -- Class-B: Phoenix's arm trenches reached ~18-25 cm and
#:   0.3 m is the honest upper reach of a prospector-class arm.
#: sample_mass 0.5 kg -- Class-C: above any flown scoop (Curiosity's CHIMRA
#:   handled ~0.1 kg aliquots); a bulk-sampler prospector design.
#: op_time 30 min -- Class-C: one dig-and-dump cycle inside a single
#:   robotic-arm session.
#: op_energy 90 kJ -- Class-C: ~50 W mean over the cycle.
ROVER_SCOOP = ScoopSpec(
    max_depth_m=0.30,
    sample_mass_kg=0.5,
    op_time_min=30.0,
    op_energy_kj=90.0,
    max_cut_mpa=1.0,
)


@dataclass(frozen=True)
class DrillSpec:
    """One coring drill's equipment envelope (TZ 60.5).

    ``max_depth_m``
        The equipment's depth limit -- TZ 60.5's clause: the drilling
        depth is bounded by what the equipment can really do, so a
        request beyond it is a REFUSAL (never a silent clamp).
    ``power_w``
        Continuous electrical draw at full cutting load.
    ``bit_wear_per_m``
        Fractional bit life consumed per metre of COMPETENT rock
        (granular ground wears a bit an order less -- see below).
    ``cooling_limit_w``
        The continuous heat the rig can reject while drilling; when the
        load draw exceeds it the rig duty-cycles and the wall-clock time
        stretches (energy per metre is unchanged -- a duty cycle throttles
        power, it does not repeal thermodynamics).
    ``core_diameter_m``
        The recovered core's diameter (sets the recovered mass).
    ``core_loss_frac``
        The (low, high) fractional core-loss band per run interval:
        competent core comes up nearly whole, porous/fractured and
        unconsolidated ground loses chunks.
    ``jam_base_rate``
        The per-interval base jam probability in competent ground; loose
        and porous ground multiplies it (running ground sticks the string).
    """

    max_depth_m: float
    power_w: float
    bit_wear_per_m: float
    cooling_limit_w: float
    core_diameter_m: float
    core_loss_frac: tuple[float, float]
    jam_base_rate: float


#: The rover's rotary-percussive drill.
#: max_depth 2.0 m -- Class-B for the first metre: Honeybee's rotary-
#:   percussive Mars drill demonstrations reached ~1 m at tens of watts;
#:   the second metre is an honest Class-C extrapolation of the same design.
#: power 80 W -- Class-B: tens of watts continuous (Curiosity's drill drew
#:   ~100-150 W peak in short bursts).
#: bit_wear 1.0/m -- Class-C: roughly one fresh percussive bit per metre of
#:   hard basalt (Curiosity's bits completed a handful of 6.5 cm holes).
#: cooling 60 W -- Class-C: a small rover radiator; real rovers drill in
#:   short bursts precisely to stay inside such a limit.
#: core diameter 12 mm -- Class-B: Curiosity's drill holes were 1.6 cm.
#: core loss (0.05, 0.35) -- Class-C: small-diameter augering through loose
#:   or porous ground loses runs; competent rock nearly whole.
#: jam base 0.08 per interval -- Class-C: field augers refuse/bridge in
#:   running ground regularly; competent rock far less.
ROVER_DRILL = DrillSpec(
    max_depth_m=2.0,
    power_w=80.0,
    bit_wear_per_m=1.0,
    cooling_limit_w=60.0,
    core_diameter_m=0.012,
    core_loss_frac=(0.05, 0.35),
    jam_base_rate=0.08,
)

#: A landed deep coring rig -- far beyond any flown rover.
#: max_depth 50 m -- Class-C: proposed landed deep-drill concepts span
#:   10-100 m; 50 m is far beyond any rover ever flown, which is the point.
#: power 3000 W -- Class-C: a kilowatt-scale landed rig with its own
#:   power source (a rover bus cannot feed it).
#: bit_wear 0.02/m -- Class-C: wireline rigs change bits by design; ~50 m
#:   of design bit life.
#: cooling 1200 W -- Class-C: well below the 3 kW draw at full load, so
#:   hard rock duty-cycles the rig (the honest cooling signature).
#: core diameter 47 mm -- Class-B: the terrestrial NQ wireline standard.
#: core loss (0.02, 0.15) -- Class-C: wireline coring recovers far better
#:   than a rover auger, still loses fractured intervals.
#: jam base 0.02 -- Class-C: casing and drilling fluid manage running
#:   ground that would strand a rover string.
DEEP_RIG = DrillSpec(
    max_depth_m=50.0,
    power_w=3000.0,
    bit_wear_per_m=0.02,
    cooling_limit_w=1200.0,
    core_diameter_m=0.047,
    core_loss_frac=(0.02, 0.15),
    jam_base_rate=0.02,
)


@dataclass(frozen=True)
class LabSpec:
    """One laboratory method's envelope (TZ 60.6).

    ``method``
        The closed method name (``LAB_METHODS``).
    ``instrument``
        The instrument label reported in provenance.
    ``lod_wt_pct``
        The head-line limit of detection in wt% (``None`` where no wt%
        detection limit applies -- DENSITY -- never a fake zero).
    ``error_band_pct``
        The relative 1-sigma-style error band on prepared samples.
    ``sample_mass_kg``
        The sample mass the method consumes (incl. preparation loss).
    ``time_min`` / ``energy_kj``
        One analysis run's cost.
    """

    method: str
    instrument: str
    lod_wt_pct: float | None
    error_band_pct: float
    sample_mass_kg: float
    time_min: float
    energy_kj: float


#: The closed laboratory-method vocabulary (the playbook's values).
LAB_METHODS: tuple[str, ...] = ("XRF", "XRD", "TGA", "MOISTURE", "DENSITY")

#: XRF: elemental oxides.
#: LOD 0.1 wt% majors -- Class-B: APXS-class XRF reports major oxides at
#:   ~0.1 wt% (Curiosity/Perseverance APXS).
#: error +/-8% rel -- Class-B: prepared-sample XRF majors carry 5-10%.
#: mass 5 g / 60 min / 20 kJ -- Class-B/C: an APXS-class integration is an
#:   hour of low-power counting.
XRF = LabSpec(
    method="XRF",
    instrument="APXS-class XRF spectrometer",
    lod_wt_pct=0.1,
    error_band_pct=8.0,
    sample_mass_kg=0.005,
    time_min=60.0,
    energy_kj=20.0,
)

#: XRD: crystalline phases (amorphous phases are invisible to diffraction).
#: LOD 2 wt% modal -- Class-B: CheMin-class XRD detects crystalline phases
#:   at ~1-3 wt% modal; 2 is the honest mid-band.
#: error +/-20% rel -- Class-B: Rietveld modal estimates on minor phases
#:   carry 10-30% relative.
#: mass 10 g crushed+sieved / overnight (600 min) / ~150 kJ -- Class-B/C:
#:   the CheMin precedent (a few watts over many hours).
XRD = LabSpec(
    method="XRD",
    instrument="CheMin-class XRD diffractometer",
    lod_wt_pct=2.0,
    error_band_pct=20.0,
    sample_mass_kg=0.01,
    time_min=600.0,
    energy_kj=150.0,
)

#: TGA: thermal mass-loss bands (free vs structural water).
#: LOD 0.1 wt% per band / error +/-15% -- Class-C: evolved-gas analysis
#:   bands are run-dependent; the separation free(<150C) vs structural is
#:   the coarse honest literature convention (see _TGA_BANDS).
#: mass 50 g / 90 min ramp / 500 kJ -- Class-C: oven heating is the most
#:   power-hungry lab step on any landed payload (the SAM precedent).
TGA = LabSpec(
    method="TGA",
    instrument="SAM-class thermal analysis oven",
    lod_wt_pct=0.1,
    error_band_pct=15.0,
    sample_mass_kg=0.05,
    time_min=90.0,
    energy_kj=500.0,
)

#: MOISTURE: free/adsorbed water only (a 150 C bake-out + balance).
#: LOD 0.05 wt% / error +/-10% -- Class-C: a balance-based bake-out is
#:   simple and precise on the water it can see; structural water needs TGA.
MOISTURE = LabSpec(
    method="MOISTURE",
    instrument="bake-out moisture balance",
    lod_wt_pct=0.05,
    error_band_pct=10.0,
    sample_mass_kg=0.05,
    time_min=45.0,
    energy_kj=150.0,
)

#: DENSITY: bulk density + porosity (geometry + pycnometry).
#: LOD None -- no wt% detection limit applies (documented absence, not 0.0).
#: error +/-2% -- Class-B: pycnometry and dimensional methods are precise.
DENSITY = LabSpec(
    method="DENSITY",
    instrument="pycnometer + geometry bench",
    lod_wt_pct=None,
    error_band_pct=2.0,
    sample_mass_kg=0.02,
    time_min=40.0,
    energy_kj=50.0,
)


#: The survey playbook: question -> suggested methods (DATA ONLY; the
#: runtime/AI chooses -- this dict never executes anything). TZ 60.6:
#: different methods carry different information content, so a question
#: maps to the method set that can honestly answer it.
SURVEY_PLAYBOOK: dict[str, tuple[str, ...]] = {
    "ore_grade": ("XRF", "XRD"),  # elemental grade + the mineral that carries it
    "extractable_water": ("MOISTURE", "TGA"),  # free water first, then structural bands
    "mineral_assemblage": ("XRD",),  # crystalline phases and their modal shares
    "volatile_speciation": ("TGA",),  # free vs structural release bands
    "bulk_properties": ("DENSITY",),  # bulk density + porosity
    "lithology": ("XRD", "DENSITY"),  # phases plus the physical rock properties
    "surface_water_screen": ("MOISTURE",),  # the cheap first pass before TGA
}


# ---------------------------------------------------------------------------
# Section 2. Records and provenance (TZ 60.4/60.5/60.7)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SampleMaterial:
    """The TRUTH-side composition of recovered material (what left the ground).

    ``mineralogy`` -- (catalog phase id, modal mass share) pairs, the
    material as the layer/deposit actually carries it; ``grain_density_kg_m3``
    is the modal-weighted catalog density; ``porosity`` is the layer's
    honest value (``None`` stays unknown); ``free_water_wt`` is the
    share of free-water phases (the ISRU-extractable ice) and
    ``structural_water_wt`` the H2O-equivalent of the hydrous phases
    (computed from stoichiometry -- ``mineralogy.phase_water_equivalent``).

    This record is TRUTH-side provenance, not an agent-facing reading: the
    agent-facing view of any of it is always a ``Measurement`` (raw numbers
    + a labeled interpretation), never this object.
    """

    mineralogy: tuple[tuple[str, float], ...]
    grain_density_kg_m3: float
    porosity: float | None
    free_water_wt: float
    structural_water_wt: float

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (tuples -> lists, rounded floats)."""
        return {
            "mineralogy": [
                [pid, _r(share, 6)] for pid, share in self.mineralogy
            ],
            "grain_density_kg_m3": _r(self.grain_density_kg_m3, 1),
            "porosity": None if self.porosity is None else _r(self.porosity, 4),
            "free_water_wt": _r(self.free_water_wt, 6),
            "structural_water_wt": _r(self.structural_water_wt, 6),
        }


@dataclass(frozen=True)
class SampleRecord:
    """One scoop sample: the physical take + its provenance (TZ 60.4).

    ``collected_by`` is the extraction method ("scoop");
    ``depth_m`` is the bite depth actually reached; ``mass_kg`` the mass
    recovered; ``contamination_frac`` the surface-fines fraction of the
    bite (a ground property of the site -- SHA-derived, not drawn from
    the op rng); ``energy_kj``/``time_min`` the op cost; ``material`` the
    truth-side take (see ``SampleMaterial``); ``refused`` is ``None`` on
    success -- the refusal path returns the honest ``str`` directly, and
    the field exists so a future log store can carry refusal markers
    uniformly.
    """

    sample_id: str
    collected_by: str
    x: int
    y: int
    depth_m: float
    mass_kg: float
    contamination_frac: float
    energy_kj: float
    time_min: float
    tick: int
    material: SampleMaterial
    refused: str | None = None

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (tuples -> lists, rounded floats)."""
        return {
            "sample_id": self.sample_id,
            "collected_by": self.collected_by,
            "x": self.x,
            "y": self.y,
            "depth_m": _r(self.depth_m, 3),
            "mass_kg": _r(self.mass_kg, 4),
            "contamination_frac": _r(self.contamination_frac, 4),
            "energy_kj": _r(self.energy_kj, 2),
            "time_min": _r(self.time_min, 2),
            "tick": self.tick,
            "material": self.material.to_facts(),
            "refused": self.refused,
        }


@dataclass(frozen=True)
class CoreInterval:
    """One recovered core interval (TZ 60.5 -- real drilling loses intervals).

    ``from_m``/``to_m`` delimit the DRILLED span; ``recovered_frac`` is the
    fraction of that span that actually came up (``0.0`` for a lost/jammed
    run -- the loss stays visible in the record, never silently dropped);
    ``layer_kind`` is the stratigraphic kind drilled; ``material`` the
    interval's truth-side composition; ``recovered_mass_kg`` the weighed
    core mass of the interval.
    """

    from_m: float
    to_m: float
    recovered_frac: float
    layer_kind: str
    material: SampleMaterial
    recovered_mass_kg: float

    def to_facts(self) -> dict:
        """The JSON-safe snapshot."""
        return {
            "from_m": _r(self.from_m, 3),
            "to_m": _r(self.to_m, 3),
            "recovered_frac": _r(self.recovered_frac, 4),
            "layer_kind": self.layer_kind,
            "material": self.material.to_facts(),
            "recovered_mass_kg": _r(self.recovered_mass_kg, 4),
        }


@dataclass(frozen=True)
class CoreRecord:
    """One drilling operation's outcome (TZ 60.5).

    ``requested_depth`` is what was ASKED (kept even when the run jammed
    or exhausted the bit short of it); ``intervals`` is the tuple of
    drilled spans with their recovery fractions; ``recovered_m`` the
    total recovered core length; ``wear_consumed`` the fractional bit
    life consumed (``>= 1.0`` means the bit is spent); ``jammed_at_m``
    the depth where the string jammed (``None`` if it never did);
    ``energy_kj``/``time_min`` the op cost; ``tick`` the operation tick.
    """

    core_id: str
    x: int
    y: int
    requested_depth: float
    intervals: tuple[CoreInterval, ...]
    recovered_m: float
    wear_consumed: float
    jammed_at_m: float | None
    energy_kj: float
    time_min: float
    tick: int

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (tuples -> lists, rounded floats)."""
        return {
            "core_id": self.core_id,
            "x": self.x,
            "y": self.y,
            "requested_depth": _r(self.requested_depth, 3),
            "intervals": [iv.to_facts() for iv in self.intervals],
            "recovered_m": _r(self.recovered_m, 3),
            "wear_consumed": _r(self.wear_consumed, 4),
            "jammed_at_m": None if self.jammed_at_m is None else _r(self.jammed_at_m, 3),
            "energy_kj": _r(self.energy_kj, 2),
            "time_min": _r(self.time_min, 2),
            "tick": self.tick,
        }


@dataclass(frozen=True)
class Measurement:
    """One laboratory analysis of recovered material (TZ 60.6/60.7).

    ``raw`` is THE INSTRUMENT'S NUMBERS ONLY (what the method physically
    measures, already noise+LOD-censored -- never the raw truth);
    ``interpretation`` is the explicitly-labeled derived summary (e.g.
    "total Fe ~13.6 wt% (+/- 8% rel)") -- kept SEPARATE so an agent may
    re-interpret the raw numbers later (TZ 60.7's revision clause);
    ``detection_limit`` the method's head-line LOD (``None`` where no
    wt% LOD applies); ``error_band_pct`` the relative error band;
    ``provenance`` the audit chain (source, site, depth, instrument,
    method, mass consumed, processing, the knowledge class the contact
    evidence awards).
    """

    measurement_id: str
    sample_id: str  # the analyzed source's id (sample, core or interval)
    instrument: str
    method: str
    tick: int
    raw: dict
    interpretation: dict
    detection_limit: float | None
    error_band_pct: float
    provenance: tuple[str, ...]

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (tuples -> lists)."""
        return {
            "measurement_id": self.measurement_id,
            "sample_id": self.sample_id,
            "instrument": self.instrument,
            "method": self.method,
            "tick": self.tick,
            "raw": self.raw,
            "interpretation": self.interpretation,
            "detection_limit": self.detection_limit,
            "error_band_pct": self.error_band_pct,
            "provenance": list(self.provenance),
        }


# ---------------------------------------------------------------------------
# Section 3. Deterministic derivations (pure; SHA ground hashes + physics)
# ---------------------------------------------------------------------------

#: The ground-hash anchor seed. FIXED (0): the hash is a property of the
#: COORDINATES, not of the run -- a save/load replay reproduces the jam/
#: loss/dust draws byte-identically with no rng position to carry (the
#: geochem.parcel_water_wt precedent, minus the episode-seed argument).
_ANCHOR_SEED = 0


def _ground_u(planet_id: str, x: int, y: int, depth_m: float, salt: str) -> float:
    """One U(0,1) hash of a ground property at (planet, x, y, depth).

    Derived through core.rng's own factories (invariant I-3) keyed by the
    coordinates and the property salt: the same ground always yields the
    same draw, whatever the rng state is -- jams replay identically.
    """
    gen = _generator(
        _stream_seed(
            _ANCHOR_SEED,
            f"geo10:{planet_id}:{int(x)}:{int(y)}:{salt}:{float(depth_m):.2f}",
        )
    )
    return float(gen.random())


#: The granular penetration rate per 100 W of rig power (m/min): loose
#: ground is conveying-limited, not cutting-limited. Class-B: Honeybee's
#: 1 m-class rotary drill breadboards fed regolith simulant at roughly
#: 0.02-0.05 m/min at tens of watts.
_GRANULAR_RATE_PER_100W_M_MIN = 0.05

#: The strength where the inverse law meets the granular rate (MPa).
#: Class-C calibration anchor: weak sedimentary rock (UCS ~10 MPa) drills
#: about as easily as dense soil for a rotary-percussive rig.
_STRENGTH_REF_MPA = 10.0

#: The inverse law's strength floor (MPa): weaker ground is drilled at
#: the capped rate, not unboundedly fast (Class-C: the cap is the rig's
#: conveying/handling limit, not a property of the ground).
_STRENGTH_FLOOR_MPA = 0.5


def penetration_rate_m_per_min(strength_mpa: float | None, power_w: float) -> float:
    """The penetration rate (m/min) at a strength, for a rig's power.

    TZ 60.5's rate law, an honest Class-C band with two anchors:
    granular ground (``strength_mpa is None``: no unconfined value
    exists -- the subsurface model's own convention) feeds at the
    conveying rate; consolidated ground goes as INVERSE strength
    (specific energy ~ strength), scaled by the rig's power (a kilowatt
    rig legitimately cuts faster than an 80 W rover -- and consumes the
    same specific energy per metre, which is why the two rigs' energy
    per metre agree). rate(150 MPa, 80 W) ~ 2.7 mm/min -- the Curiosity-
    class reality of ~ a 6.5 cm hole per drilling campaign.
    """
    rate = _GRANULAR_RATE_PER_100W_M_MIN * (float(power_w) / 100.0)
    if strength_mpa is None:
        return rate
    strength = max(float(strength_mpa), _STRENGTH_FLOOR_MPA)
    return rate * _STRENGTH_REF_MPA / strength


#: The electrical load fraction in granular ground: conveying, not
#: cutting, dominates (Class-C: an auger's motor load in soil is a
#: fraction of its hard-rock draw).
_GRANULAR_LOAD_FRAC = 0.25

#: The strength at/above which the rig draws full power (MPa). Class-C:
#: at basalt UCS (~100+ MPa) the bit is loaded to the rig's ceiling.
_FULL_LOAD_MPA = 100.0


def _load_fraction(strength_mpa: float | None) -> float:
    """The rig's electrical load fraction while cutting this layer."""
    if strength_mpa is None:
        return _GRANULAR_LOAD_FRAC
    return _GRANULAR_LOAD_FRAC + (1.0 - _GRANULAR_LOAD_FRAC) * min(
        1.0, float(strength_mpa) / _FULL_LOAD_MPA
    )


#: The jam-probability gain per unit porosity (Class-C: porous, running
#: ground bridges the string; the gain is the field heuristic).
_JAM_POROSITY_GAIN = 2.0

#: The extra jam multiplier for UNCONSOLIDATED ground (strength None):
#: running soil with no cohesion sticks a string far more than porous
#: rock (Class-C field band).
_JAM_UNCONSOLIDATED_MULT = 1.5


def _jam_probability(layer: StratigraphicLayer, spec: DrillSpec) -> float:
    """The per-interval jam probability for this layer and rig.

    Porosity ``None`` (honestly unknown) contributes NO inflation -- the
    unknown is never silently replaced by a convenient value; the interval
    then jams at the rig's base rate only.
    """
    porosity = 0.0 if layer.porosity is None else min(float(layer.porosity), 1.0)
    prob = spec.jam_base_rate * (1.0 + _JAM_POROSITY_GAIN * porosity)
    if layer.strength_mpa is None:
        prob *= _JAM_UNCONSOLIDATED_MULT
    return prob


def _core_recovered_frac(layer: StratigraphicLayer, spec: DrillSpec, u: float) -> float:
    """The recovered fraction of one run interval (ground-hashed).

    Competent low-porosity rock comes up nearly whole (loss uniform in
    [0, lo]); porous/fractured rock loses toward the band's high edge;
    UNCONSOLIDATED ground (strength None) loses the most -- a scoop-auger
    slurry. Porosity ``None`` keeps the flat band (the honest middle:
    neither the porous worst case nor the competent best case is assumed
    for an unknown). All Class-C recovery bands; the equipment spec
    carries the (low, high) band per rig class.
    """
    lo, hi = spec.core_loss_frac
    if layer.strength_mpa is None:
        loss = lo + (hi - lo) * (1.0 - u * u)  # skewed to the high edge
    elif layer.porosity is None:
        loss = lo + (hi - lo) * u  # unknown porosity: the flat band
    elif float(layer.porosity) >= 0.25:
        loss = lo + (hi - lo) * math.sqrt(u)  # porous/fractured: skewed high
    else:
        loss = lo * u  # competent: nearly whole
    return float(min(max(1.0 - loss, 0.0), 1.0))


#: Granular ground wears a bit an order less than competent rock
#: (Class-C: soil abrasion is dust on carbide, not rock on carbide).
_GRANULAR_WEAR_FRAC = 0.1

#: The plan-vs-actual run variance of one operation (Class-C: field ops
#: land within ~+/-10% of the planned duration/energy; drawn from the
#: caller's rng -- the one per-op draw, everything ground-side is hashed).
_RUN_VARIATION = 0.10


def _run_factor(rng) -> float:
    """The op's run factor (1 +/- _RUN_VARIATION), from the caller's rng."""
    return 1.0 + _RUN_VARIATION * (2.0 * float(rng.random()) - 1.0)


#: The surface-fines contamination band of a scoop bite: dust coatings are
#: a known sampler reality (APXS needed a dust-removal tool on Mars);
#: 2-12 wt% of the bite (Class-C field band), hashed per (planet, x, y).
_DUST_FRAC_BAND = (0.02, 0.12)


def material_from_mineralogy(
    mineralogy: tuple[tuple[str, float], ...], porosity: float | None = None
) -> SampleMaterial:
    """The truth-side material of a modal assemblage (pure catalog math).

    Free water is the free-water phases' share (the ISRU-extractable
    ice), structural water the H2O-equivalent of the hydrous phases --
    both computed from the catalog's exact stoichiometry (Class-A via
    ``mineralogy.phase_water_equivalent``). ``porosity`` is passed by the
    caller (the layer's honest value; ``None`` stays unknown). The
    runtime may call this for a DEPOSIT blend (host modal + ore
    carriers) -- the same math, one vocabulary.
    """
    if not mineralogy:
        raise ValueError("material_from_mineralogy: empty modal assemblage")
    grain = 0.0
    free = 0.0
    structural = 0.0
    for pid, share in mineralogy:
        grain += share * phase_density_kg_m3(pid)
        if phase_is_ice(pid):
            free += share
        else:
            structural += share * phase_water_equivalent(pid)
    return SampleMaterial(
        mineralogy=tuple(mineralogy),
        grain_density_kg_m3=float(grain),
        porosity=None if porosity is None else float(porosity),
        free_water_wt=float(free),
        structural_water_wt=float(structural),
    )


def _material_of_layer(layer: StratigraphicLayer) -> SampleMaterial:
    """The layer's truth-side material (its modal assemblage)."""
    return material_from_mineralogy(layer.mineralogy, layer.porosity)


def _r(value: float, digits: int = 4) -> float:
    """Round for JSON facts (finite floats only, no numpy scalars)."""
    return round(float(value), digits)


# ---------------------------------------------------------------------------
# Section 4. Operation 1 -- the surface scoop (TZ 60.4)
# ---------------------------------------------------------------------------


def dig_sample(
    column: SubsurfaceColumn,
    x: int,
    y: int,
    scoop: ScoopSpec,
    tick: int,
    rng,
) -> SampleRecord | str:
    """One scoop bite at (x, y): the shallowest layer or an honest refusal.

    The scoop reads the SHALLOWEST layer: granular ground (no unconfined
    strength -- the subsurface model's convention for soils) is the easy
    path; consolidated ground beyond ``scoop.max_cut_mpa`` (hard volcanic/
    basement rock, or polycrystalline ice at 1-12 MPa -- Schulson's lab
    band, beyond any scoop's cutting capability; Phoenix needed a rotary
    rasp for cemented ground) is REFUSED -- the honest string, no sample.

    Mass/depth come from the spec (a thin loose layer yields a partial
    bite); time/energy scale with strength; the surface-fines
    contamination is a GROUND property (SHA per planet/x/y); the one
    rng draw is the op's run factor. Deterministic given inputs+rng.
    """
    layer = column.layer_at(0.0)
    if layer is None:
        return f"refused: no surface layer at ({int(x)}, {int(y)}) to sample"
    strength = layer.strength_mpa
    if strength is not None and float(strength) > scoop.max_cut_mpa:
        return (
            f"refused: scoop cannot cut surface layer {layer.name!r} "
            f"(kind {layer.kind!r}, UCS {float(strength):.1f} MPa > "
            f"{scoop.max_cut_mpa:.1f} MPa cutting limit) -- a drill is required"
        )
    depth = min(scoop.max_depth_m, layer.bottom_m - layer.top_m)
    mass = scoop.sample_mass_kg * min(1.0, depth / scoop.max_depth_m)
    # The effort factor: granular is the nominal cycle; every MPa of
    # cuttable-but-consolidated ground (up to the limit) adds its share.
    effort = 1.0 if strength is None else 1.0 + float(strength) / scoop.max_cut_mpa
    run = _run_factor(rng)
    dust_lo, dust_hi = _DUST_FRAC_BAND
    contamination = dust_lo + (dust_hi - dust_lo) * _ground_u(
        column.planet_id, x, y, 0.0, "dust"
    )
    return SampleRecord(
        sample_id=f"{column.planet_id}:scoop:{int(x)}:{int(y)}:{int(tick)}",
        collected_by="scoop",
        x=int(x),
        y=int(y),
        depth_m=float(depth),
        mass_kg=float(mass),
        contamination_frac=float(contamination),
        energy_kj=scoop.op_energy_kj * effort * run,
        time_min=scoop.op_time_min * effort * run,
        tick=int(tick),
        material=_material_of_layer(layer),
        refused=None,
    )


# ---------------------------------------------------------------------------
# Section 5. Operation 2 -- drilling and core (TZ 60.5)
# ---------------------------------------------------------------------------


def drill_core(
    column: SubsurfaceColumn,
    x: int,
    y: int,
    spec: DrillSpec,
    target_depth_m: float,
    tick: int,
    rng,
) -> CoreRecord | str:
    """One coring run at (x, y) down to ``target_depth_m`` (or refusal).

    Layer-by-layer advance via ``column.layer_at`` (the drilling
    convention: the deeper unit owns a contact). Physics per interval:
    penetration rate ~ inverse strength (``penetration_rate_m_per_min``);
    the rig's electrical load grows with strength and DUTY-CYCLES against
    ``cooling_limit_w`` (wall-clock stretches, energy per metre does
    not); bit wear accumulates per metre (granular ground an order
    less) and the run STOPS when the bit's life is spent; jamming is
    drawn per interval from the ground hash (deterministic per
    (planet, x, y, depth) -- a save/load replay jams identically) with
    the position hashed from the same ground key; core recovery per
    interval follows the rig's loss band on the ground's porosity and
    consolidation. DEPTH IS CAPPED BY THE EQUIPMENT (TZ 60.5): a target
    beyond ``spec.max_depth_m`` is a REFUSAL -- never a silent clamp.
    The one rng draw is the op's run factor on total time/energy.
    """
    target = float(target_depth_m)
    if not target > 0.0:
        return "refused: target_depth_m must be > 0"
    if target > spec.max_depth_m:
        return (
            f"refused: requested depth {target:.1f} m exceeds the drill's "
            f"equipment limit {spec.max_depth_m:.1f} m (TZ 60.5: depth is "
            "bounded by the equipment, not by a code cap)"
        )
    # The bounded modelled stack: the column closes at its own bottom, and
    # the drill cannot express an opinion below the modelled truth.
    target = min(target, column.total_depth_m)
    intervals: list[CoreInterval] = []
    time_min = 0.0
    energy_kj = 0.0
    wear = 0.0
    jammed_at: float | None = None
    depth = 0.0
    core_area = math.pi * (spec.core_diameter_m / 2.0) ** 2
    while depth < target - 1e-9:
        layer = column.layer_at(depth)
        if layer is None:  # defensive: the column is contiguous by contract
            break
        span_end = min(layer.bottom_m, target)
        span = span_end - depth
        if span <= 0.0:
            break
        # The bit's remaining life caps how far this run can still go: a
        # spent bit stops the run MID-interval (wear_consumed >= 1.0 tells
        # the runtime why it stopped short of the request).
        wear_factor = _GRANULAR_WEAR_FRAC if layer.strength_mpa is None else 1.0
        wear_per_m = spec.bit_wear_per_m * wear_factor
        budget = span if wear_per_m <= 0.0 else (1.0 - wear) / wear_per_m
        reach = min(span, budget)
        if reach <= 0.0:
            break  # the bit is already spent: no new interval starts
        rate = penetration_rate_m_per_min(layer.strength_mpa, spec.power_w)
        load_w = spec.power_w * _load_fraction(layer.strength_mpa)
        duty = min(1.0, spec.cooling_limit_w / load_w) if load_w > 0.0 else 1.0
        cut_min = reach / rate  # bit-on-rock time for what this run can reach
        # The ground decides whether this run bridges/jams -- deterministic
        # per (planet, x, y, interval start), so replays jam identically.
        u_jam = _ground_u(column.planet_id, x, y, depth, "jam")
        if u_jam < _jam_probability(layer, spec):
            pos = depth + _ground_u(column.planet_id, x, y, depth, "jampos") * reach
            done = (pos - depth) / reach
            time_min += (cut_min * done) / duty
            energy_kj += load_w * (cut_min * done) * 60.0 / 1000.0
            wear += spec.bit_wear_per_m * (pos - depth) * wear_factor
            if pos - depth > 1e-9:
                # The jammed run is recorded as DRILLED BUT LOST: the core
                # barrel was stripped -- real drilling loses intervals.
                intervals.append(
                    CoreInterval(
                        from_m=depth,
                        to_m=pos,
                        recovered_frac=0.0,
                        layer_kind=layer.kind,
                        material=_material_of_layer(layer),
                        recovered_mass_kg=0.0,
                    )
                )
            jammed_at = pos
            break
        time_min += cut_min / duty
        energy_kj += load_w * cut_min * 60.0 / 1000.0
        wear += spec.bit_wear_per_m * reach * wear_factor
        frac = _core_recovered_frac(
            layer, spec, _ground_u(column.planet_id, x, y, depth, "loss")
        )
        mass = core_area * reach * frac * layer.density_kg_m3
        intervals.append(
            CoreInterval(
                from_m=depth,
                to_m=depth + reach,
                recovered_frac=frac,
                layer_kind=layer.kind,
                material=_material_of_layer(layer),
                recovered_mass_kg=float(mass),
            )
        )
        depth += reach
        if reach < span:
            # The bit's life was spent inside this interval: the recorded
            # interval stands, the rest of the span never starts.
            break
    run = _run_factor(rng)
    recovered_m = sum((iv.to_m - iv.from_m) * iv.recovered_frac for iv in intervals)
    return CoreRecord(
        core_id=f"{column.planet_id}:core:{int(x)}:{int(y)}:{int(tick)}",
        x=int(x),
        y=int(y),
        requested_depth=float(target_depth_m),
        intervals=tuple(intervals),
        recovered_m=float(recovered_m),
        wear_consumed=float(wear),
        jammed_at_m=jammed_at,
        energy_kj=energy_kj * run,
        time_min=time_min * run,
        tick=int(tick),
    )


# ---------------------------------------------------------------------------
# Section 6. Operation 3 -- laboratory analysis (TZ 60.6)
# ---------------------------------------------------------------------------

#: Total iron from the FeO / Fe2O3 / Fe reporting buckets: computed from
#: stoichiometry at import (the mineralogy._factor precedent -- no
#: hand-typed conversion numbers).
_FE_IN_FEO = formula_mass("Fe") / formula_mass("FeO")
_FE_IN_FE2O3 = (2.0 * formula_mass("Fe")) / formula_mass("Fe2O3")

#: The TGA release-band map (coarse honest Class-B bands, TZ 60.6's list):
#: free/adsorbed water leaves below ~150 C; smectite/gypsum/opal-class
#: structural water near 100-250 C; serpentine/chlorite-class dehydroxy-
#: lation near 500-700 C (the mission's band); the refractory OH carriers
#: (muscovite dehydroxylates ~700-900 C, apatite even later) beyond 700 C.
#: The keys are TEMPERATURE BANDS -- TGA never claims elements or phases.
_TGA_BANDS: dict[str, str] = {
    "water_ice": "free_lt150C",
    "montmorillonite": "structural_100_250C",
    "nontronite": "structural_100_250C",
    "gypsum": "structural_100_250C",
    "opal": "structural_100_250C",
    "ferrihydrite": "structural_100_250C",
    "palagonite": "structural_100_250C",
    "antigorite": "structural_500_700C",
    "clinochlore": "structural_500_700C",
    "chamosite": "structural_500_700C",
    "kaolinite": "structural_500_700C",
    "muscovite": "structural_gt700C",
    "hydroxylapatite": "structural_gt700C",
}
_TGA_BAND_ORDER: tuple[str, ...] = (
    "free_lt150C",
    "structural_100_250C",
    "structural_500_700C",
    "structural_gt700C",
)


def _resolve_source(
    source: SampleRecord | CoreRecord | CoreInterval,
) -> tuple[str, SampleMaterial, float, str, str] | str:
    """(source_id, material, mass_kg, depth_label, site_label) or refusal.

    The information content of any analysis is bounded by what the
    operation RECOVERED: a whole core analyzes as its recovered-mass
    composite (lost intervals contribute nothing -- a deep body the
    drill never reached never appears), an interval analyzes alone,
    a sample as its take. Returns the honest refusal string for a
    refused record or an empty take.
    """
    if isinstance(source, SampleRecord):
        if source.refused is not None:
            return f"refused: source sample {source.sample_id!r} is a refusal record"
        return (
            source.sample_id,
            source.material,
            source.mass_kg,
            f"{source.depth_m:.2f}",
            f"({source.x},{source.y})",
        )
    if isinstance(source, CoreInterval):
        return (
            f"interval:{source.from_m:.2f}-{source.to_m:.2f}",
            source.material,
            source.recovered_mass_kg,
            f"{source.from_m:.2f}-{source.to_m:.2f}",
            "(interval; core record holds the site)",
        )
    if isinstance(source, CoreRecord):
        total = sum(iv.recovered_mass_kg for iv in source.intervals)
        if total <= 0.0:
            return f"refused: core {source.core_id!r} recovered no material"
        deepest = max((iv.to_m for iv in source.intervals), default=0.0)
        return (
            source.core_id,
            _composite_material(source),
            total,
            f"0.00-{deepest:.2f}",
            f"({source.x},{source.y})",
        )
    return f"refused: unknown source type {type(source).__name__}"


def _composite_material(core: CoreRecord) -> SampleMaterial:
    """The recovered-mass-weighted composite of a core's intervals.

    Lost intervals (recovered_frac 0.0) contribute nothing -- the
    composite is what physically sits in the core rack.
    """
    mineral: dict[str, float] = {}
    grain = 0.0
    free = 0.0
    structural = 0.0
    porosity_w = 0.0
    porosity_mass = 0.0
    total = 0.0
    for iv in core.intervals:
        w = iv.recovered_mass_kg
        if w <= 0.0:
            continue
        total += w
        for pid, share in iv.material.mineralogy:
            mineral[pid] = mineral.get(pid, 0.0) + w * share
        grain += w * iv.material.grain_density_kg_m3
        free += w * iv.material.free_water_wt
        structural += w * iv.material.structural_water_wt
        if iv.material.porosity is not None:
            porosity_w += w * iv.material.porosity
            porosity_mass += w
    if total <= 0.0:  # defensive: _resolve_source already refuses this
        raise ValueError("core composite of an empty core")
    merged = tuple(sorted(mineral.items(), key=lambda kv: (-kv[1], kv[0])))
    return SampleMaterial(
        mineralogy=merged,
        grain_density_kg_m3=grain / total,
        porosity=(porosity_w / porosity_mass) if porosity_mass > 0.0 else None,
        free_water_wt=free / total,
        structural_water_wt=structural / total,
    )


def _noise(measured: float, spec: LabSpec, rng) -> float:
    """One measurement through the method's relative error band."""
    return measured * (1.0 + (spec.error_band_pct / 100.0) * float(rng.standard_normal()))


def _clamp_wt(wt_pct: float) -> float:
    """Clamp a wt% reading into [0, 100] (the normalized-table reality).

    A real XRF/EGA table is normalized: a noisy major oxide or modal
    share cannot be reported at 115 wt%. The clamp is the instrument's
    own presentation honesty (Class-C), applied AFTER the noise and
    BEFORE the LOD censoring -- never instead of them.
    """
    return min(max(wt_pct, 0.0), 100.0)


def _analyze_xrf(
    material: SampleMaterial, spec: LabSpec, rng
) -> tuple[dict, dict]:
    """XRF: elemental OXIDES with LOD censoring -- no mineralogical claim.

    The truth is the modal assemblage's oxide report (the catalog's own
    reporting buckets, oxide OR element where the carrier is a native/
    sulfide/halide -- never a fake oxide); each bucket is measured
    through the +/-8% band and censored below the 0.1 wt% LOD. The raw
    numbers are ELEMENTS/oxides only: no phase id ever appears.
    """
    truth: dict[str, float] = {}
    for pid, share in material.mineralogy:
        for bucket, frac in phase_oxide_report(pid):
            truth[bucket] = truth.get(bucket, 0.0) + share * frac * 100.0
    reported: dict[str, float] = {}
    censored: list[str] = []
    for bucket, wt in sorted(truth.items(), key=lambda kv: (-kv[1], kv[0])):
        measured = _clamp_wt(_noise(wt, spec, rng))
        if measured >= float(spec.lod_wt_pct):
            reported[bucket] = _r(measured, 2)
        else:
            censored.append(bucket)
    fe_total = (
        reported.get("FeO", 0.0) * _FE_IN_FEO
        + reported.get("Fe2O3", 0.0) * _FE_IN_FE2O3
        + reported.get("Fe", 0.0)
    )
    raw = {"oxides_wt_pct": reported, "censored": censored}
    interpretation = {
        "fe_total_wt_pct": None if fe_total <= 0.0 else _r(fe_total, 2),
        "fe_total_band": f"+/- {spec.error_band_pct:.0f}% rel",
        "summary": (
            f"elemental oxides reported; total Fe ~{fe_total:.1f} wt% "
            f"(+/- {spec.error_band_pct:.0f}% rel)" if fe_total > 0.0
            else "elemental oxides reported; no iron reported above the LOD"
        ),
        "note": "XRF quantifies ELEMENTS/oxides only -- NO mineralogical claim",
    }
    return raw, interpretation


def _analyze_xrd(
    material: SampleMaterial, spec: LabSpec, rng
) -> tuple[dict, dict]:
    """XRD: the CRYSTALLINE phase list -- amorphous phases are invisible.

    Diffraction sees periodic lattices only: amorphous phases
    (basaltic/impact glass, palagonite) are MISSED ENTIRELY -- not
    reported, not estimated -- and phases whose measured modal share
    falls below the ~2 wt% detection limit are censored. The raw
    numbers are modal PHASE shares only: no element quantification.
    """
    reported: dict[str, float] = {}
    censored: list[str] = []
    for pid, share in material.mineralogy:
        if pid in AMORPHOUS:
            # INVISIBLE to the method: not reported, not estimated, and
            # the truth-side share is deliberately not even accumulated --
            # the instrument cannot know what it cannot see.
            continue
        measured = _clamp_wt(_noise(share * 100.0, spec, rng))
        if measured >= float(spec.lod_wt_pct):
            reported[pid] = _r(measured, 2)
        else:
            censored.append(pid)
    total = _r(sum(reported.values()), 2)
    dominant = max(reported, key=lambda p: reported[p]) if reported else None
    raw = {
        "phases_wt_pct": reported,
        "censored": censored,
        "crystalline_reported_total_wt_pct": total,
    }
    interpretation = {
        "dominant_phase": dominant,
        "dominant_phase_name": MINERALS[dominant].name if dominant else None,
        "n_reported": len(reported),
        "summary": (
            f"XRD: {len(reported)} crystalline phases reported "
            f"(total {total:.1f} wt% of the sample)"
            if reported
            else "XRD: no crystalline phase above the detection limit"
        ),
        "note": (
            "crystalline phases only -- amorphous material is INVISIBLE to "
            "XRD (the unreported remainder is unclaimed) and NO element "
            "quantification is made"
        ),
    }
    return raw, interpretation


def _analyze_tga(
    material: SampleMaterial, spec: LabSpec, rng
) -> tuple[dict, dict]:
    """TGA: free-vs-structural water release BANDS (temperature names).

    Each hydrous phase's stoichiometric water equivalent lands in its
    release band (the coarse honest bands of _TGA_BANDS); bands are
    measured through the error band and censored below the LOD. The
    raw numbers are MASS-LOSS bands keyed by TEMPERATURE -- no element
    and no phase is ever named.
    """
    bands: dict[str, float] = {name: 0.0 for name in _TGA_BAND_ORDER}
    for pid, share in material.mineralogy:
        water = phase_water_equivalent(pid)
        if water <= 0.0:
            continue
        if pid not in _TGA_BANDS:
            # The catalog gained a hydrous phase: the band map must grow
            # with it -- refusing beats guessing a convenient temperature.
            raise AssertionError(
                f"hydrous phase {pid!r} has no TGA release band -- extend _TGA_BANDS"
            )
        bands[_TGA_BANDS[pid]] += share * water * 100.0
    reported: dict[str, float] = {}
    censored: list[str] = []
    for name in _TGA_BAND_ORDER:
        measured = _clamp_wt(_noise(bands[name], spec, rng))
        if measured >= float(spec.lod_wt_pct):
            reported[name] = _r(measured, 3)
        else:
            censored.append(name)
    free = reported.get("free_lt150C", 0.0)
    structural = sum(
        reported.get(name, 0.0) for name in _TGA_BAND_ORDER if name != "free_lt150C"
    )
    raw = {
        "bands_wt_pct": reported,
        "censored": censored,
        "residue_wt_pct": _r(max(0.0, 100.0 - sum(reported.values())), 3),
    }
    interpretation = {
        "free_water_wt_pct": _r(free, 3),
        "structural_water_wt_pct": _r(structural, 3),
        "summary": (
            f"TGA: free water ~{free:.2f} wt%, structural water "
            f"~{structural:.2f} wt% (H2O-equivalent mass loss by band)"
        ),
        "note": "thermal mass-loss BANDS only -- no element or phase claim",
    }
    return raw, interpretation


def _analyze_moisture(
    material: SampleMaterial, spec: LabSpec, rng
) -> tuple[dict, dict]:
    """MOISTURE: free/adsorbed water only (the 150 C bake-out).

    The bake-out releases free/adsorbed water; STRUCTURAL water stays in
    the lattice and is NOT measured by this method (TGA's bands are the
    method that sees it). Adsorbed water on fines is honestly unknown in
    this model -- never invented: the reported number is the free-water
    phases' share.
    """
    measured = _clamp_wt(_noise(material.free_water_wt * 100.0, spec, rng))
    reported = measured >= float(spec.lod_wt_pct)
    raw = {
        "free_adsorbed_water_wt_pct": _r(measured, 3) if reported else None,
        "censored": [] if reported else ["free_adsorbed_water"],
    }
    interpretation = {
        "free_water_wt_pct": _r(measured, 3) if reported else None,
        "summary": (
            f"MOISTURE: free/adsorbed water ~{measured:.2f} wt%"
            if reported
            else "MOISTURE: free/adsorbed water below the detection limit"
        ),
        "note": (
            "free/adsorbed water only -- STRUCTURAL water is not measured "
            "by this method (use TGA); adsorbed water on fines is unknown "
            "in the truth model and never invented"
        ),
    }
    return raw, interpretation


def _analyze_density(
    material: SampleMaterial, spec: LabSpec, rng
) -> tuple[dict, dict]:
    """DENSITY: bulk density + porosity (geometry + pycnometry).

    Grain density comes from the catalog's modal densities; BULK density
    is grain x (1 - porosity) -- honest only where the layer's porosity
    is known: porosity ``None`` is REPORTED AS ``None`` (the unknown is
    never silently replaced, and bulk density then stays unreported
    with it: bulk = grain x (1 - unknown) is not a measurement).
    """
    grain = _noise(material.grain_density_kg_m3, spec, rng)
    if material.porosity is None:
        bulk: float | None = None
        porosity: float | None = None
    else:
        porosity = _noise(material.porosity * 100.0, spec, rng) / 100.0
        bulk = grain * (1.0 - porosity)
    raw = {
        "grain_density_kg_m3": _r(grain, 1),
        "bulk_density_kg_m3": None if bulk is None else _r(bulk, 1),
        "porosity": None if porosity is None else _r(porosity, 4),
    }
    interpretation = {
        "bulk_density_kg_m3": None if bulk is None else _r(bulk, 1),
        "porosity": None if porosity is None else _r(porosity, 4),
        "summary": (
            f"DENSITY: bulk ~{bulk:.0f} kg/m3, porosity ~{porosity * 100:.1f}%"
            if bulk is not None
            else "DENSITY: grain density measured; porosity UNKNOWN "
            "(not present in the truth model for this material)"
        ),
        "note": "physical properties only -- no composition claim",
    }
    return raw, interpretation


#: The method -> analysis dispatch (one function per method: the TZ's
#: demand that information content is METHOD-dependent is the code's
#: own shape -- XRF never phases, XRD never elements, TGA never names).
_ANALYZERS = {
    "XRF": _analyze_xrf,
    "XRD": _analyze_xrd,
    "TGA": _analyze_tga,
    "MOISTURE": _analyze_moisture,
    "DENSITY": _analyze_density,
}


def analyze_sample(
    source: SampleRecord | CoreRecord | CoreInterval,
    method: str,
    spec: LabSpec,
    tick: int,
    rng,
) -> Measurement | str:
    """One laboratory analysis of recovered material -- or a refusal.

    THE INFORMATION CONTENT IS THE METHOD'S (TZ 60.6's core demand):
    XRF -> elemental oxides (LOD-censored, no mineralogy claim);
    XRD -> crystalline phases (amorphous missed, trace phases censored,
    no element quantification); TGA -> free/structural water bands (no
    element or phase claim); MOISTURE -> free/adsorbed water only;
    DENSITY -> bulk density + porosity. Values derive from the truth of
    what the operation RECOVERED, passed through the method's noise and
    censoring -- never the raw truth; the noise realization is the
    caller's rng draw sequence (identical inputs+rng -> identical raw).

    Refusals: unknown method; a spec that is not the method's own; a
    refused source; no recovered mass; a source smaller than the
    method's sample requirement (the method physically consumes it).
    """
    if method not in LAB_METHODS:
        return (
            f"refused: unknown method {method!r} "
            f"(known: {', '.join(LAB_METHODS)})"
        )
    if spec.method != method:
        return (
            f"refused: spec is {spec.method!r} but method is {method!r} "
            "-- each method runs on its own calibrated instrument"
        )
    resolved = _resolve_source(source)
    if isinstance(resolved, str):
        return resolved
    source_id, material, mass_kg, depth_label, site_label = resolved
    if mass_kg < spec.sample_mass_kg:
        return (
            f"refused: source mass {mass_kg:.4f} kg is below {method}'s "
            f"{spec.sample_mass_kg:.4f} kg sample requirement"
        )
    analyzer = _ANALYZERS[method]
    raw, interpretation = analyzer(material, spec, rng)
    return Measurement(
        measurement_id=f"{source_id}:{method}:{int(tick)}",
        sample_id=source_id,
        instrument=spec.instrument,
        method=method,
        tick=int(tick),
        raw=raw,
        interpretation=interpretation,
        detection_limit=spec.lod_wt_pct,
        error_band_pct=spec.error_band_pct,
        provenance=(
            f"source={source_id}",
            f"site={site_label}",
            f"depth_m={depth_label}",
            f"instrument={spec.instrument}",
            f"method={method}",
            f"consumed_mass_kg={spec.sample_mass_kg}",
            f"error_band_rel_pct={spec.error_band_pct}",
            f"detection_limit_wt_pct={spec.lod_wt_pct}",
            "processing=truth -> method noise + LOD censoring",
            f"knowledge={CONTACT_KNOWLEDGE_GRADE} (contact sample)",
        ),
    )


# ---------------------------------------------------------------------------
# Section 7. Operation 4 -- the local contact survey (TZ 60.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SurveySpec:
    """One field-survey station's cost envelope (TZ 60.2).

    ``op_time_min`` / ``op_energy_kj`` -- one imaging + contact survey
    session at one station.
    """

    op_time_min: float
    op_energy_kj: float


#: The prospector rover's field-survey station preset.
#: op_time 90 min -- Class-C: a mast-camera + hand-instrument contact
#:   survey session at one station (the Curiosity approach-science
#:   imaging sessions ran ~1-2 h per stop).
#: op_energy 30 kJ -- Class-C: ~5.5 W mean over the session (cameras,
#:   a hand spectrometer and the arm's touch contacts).
ROVER_SURVEY = SurveySpec(
    op_time_min=90.0,
    op_energy_kj=30.0,
)

#: The field strength-class boundaries a geologist's hammer test can
#: honestly separate (Class-C: field UCS classes -- "granular" is the
#: model's own no-unconfined-value convention for soils, the rest are
#: the coarse bands of the hammer/scratch test, never a MPa number).
_STRENGTH_CLASSES: tuple[tuple[float | None, str], ...] = (
    (None, "granular"),
    (10.0, "weak"),
    (70.0, "moderate"),
)


def _strength_class(strength_mpa: float | None) -> str:
    """The field class of an unconfined strength (a band, never a number)."""
    if strength_mpa is None:
        return "granular"
    for bound, name in _STRENGTH_CLASSES[1:]:
        if float(strength_mpa) < bound:
            return name
    return "strong"


#: The contact-depth pacing error of a field survey (Class-C: a contact
#: picked across an outcrop face or trench wall lands within ~+/-20%).
_SURVEY_DEPTH_VARIATION = 0.20


@dataclass(frozen=True)
class SurveyRecord:
    """One local contact survey's outcome (TZ 60.2 -- spatial facts).

    The survey is a FIELD observation of the cell's surface geology:
    the surface unit's lithological class and field label, whether the
    ground is consolidated (an outcrop) or loose cover, the first
    lithological contact's depth (``None`` -- no contact observed
    within the survey's reach), and the surface strength as a coarse
    FIELD CLASS. It carries NO modal assemblage, NO elements and NO
    abundance -- a survey is the method that tells the agent WHERE to
    sample and WHICH extraction method can cut the ground, not what
    the ground is made of (that is the laboratory's job, TZ 60.6).
    """

    survey_id: str
    x: int
    y: int
    tick: int
    surface_kind: str
    surface_layer: str
    consolidated: bool
    strength_class: str
    contact_depth_m: float | None
    energy_kj: float
    time_min: float

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (tuples -> lists, rounded floats)."""
        return {
            "survey_id": self.survey_id,
            "x": self.x,
            "y": self.y,
            "tick": self.tick,
            "surface_kind": self.surface_kind,
            "surface_layer": self.surface_layer,
            "consolidated": self.consolidated,
            "strength_class": self.strength_class,
            "contact_depth_m": (
                None if self.contact_depth_m is None
                else _r(self.contact_depth_m, 3)
            ),
            "energy_kj": _r(self.energy_kj, 2),
            "time_min": _r(self.time_min, 2),
            "knowledge": CONTACT_KNOWLEDGE_GRADE,
            "note": (
                "field contact observations only -- lithological class, "
                "consolidation and the first contact; no composition"
            ),
        }


def survey_site(
    column: SubsurfaceColumn,
    x: int,
    y: int,
    spec: SurveySpec,
    tick: int,
    rng,
) -> SurveyRecord | str:
    """One contact survey of the cell at (x, y) (TZ 60.2).

    The observable is the SURFACE UNIT: its stratigraphic kind (the
    field lithological class a walking surveyor maps), its layer name,
    whether it is consolidated ground (an outcrop -- any layer with a
    measured unconfined strength) or loose cover, and the depth of the
    first lithological contact (the layer's base, as picked across a
    trench/outcrop face -- the one rng draw is the +/-20% pacing error;
    ``None`` when the column holds no second unit to contact). The
    strength is reported as the coarse field class only. Deterministic
    given inputs+rng.
    """
    surface = column.layer_at(0.0)
    if surface is None:
        return f"refused: no surface layer at ({int(x)}, {int(y)}) to survey"
    run = _run_factor(rng)
    if len(column.layers) > 1:
        # the contact's pacing error: a contact picked across an
        # outcrop/trench face lands within the +/-20% band (one draw).
        u_depth = float(rng.random())
        depth = float(surface.bottom_m) * (
            1.0 + _SURVEY_DEPTH_VARIATION * (2.0 * u_depth - 1.0)
        )
        contact: float | None = max(0.0, depth)
    else:
        contact = None  # no second unit anywhere in the modelled stack
    return SurveyRecord(
        survey_id=f"{column.planet_id}:survey:{int(x)}:{int(y)}:{int(tick)}",
        x=int(x),
        y=int(y),
        tick=int(tick),
        surface_kind=str(surface.kind),
        surface_layer=str(surface.name),
        consolidated=surface.strength_mpa is not None,
        strength_class=_strength_class(surface.strength_mpa),
        contact_depth_m=contact,
        energy_kj=spec.op_energy_kj * run,
        time_min=spec.op_time_min * run,
    )


# ---------------------------------------------------------------------------
# Section 8. Operation 5 -- the ground-penetrating-radar profile (TZ 60.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GprSpec:
    """One GPR instrument's envelope (TZ 60.3).

    ``instrument`` -- the provenance label; ``frequency_mhz`` -- the
    centre frequency (reported in provenance; the honest penetration
    physics is the per-kind loss table below); ``op_time_min`` /
    ``op_energy_kj`` -- one profile's cost.
    """

    instrument: str
    frequency_mhz: float
    op_time_min: float
    op_energy_kj: float


#: The rover's GPR preset: a wheeled antenna stack dragged along the
#: traverse, pulser + console.
#: 250 MHz centre -- Class-B: the mid band of commercial/planetary GPR
#:   (Chang'e's LPR channel 2 ~250-500 MHz; field geophysics units
#:   100-400 MHz are the standard shallow-subsurface pick).
#: op_time 45 min -- Class-C: one stacked profile over a station's
#:   local transect (tens of traces at 64-128 stacks).
#: op_energy 25 kJ -- Class-C: ~9 W mean (pulsers are spiky but
#:   low-average; the console dominates).
ROVER_GPR = GprSpec(
    instrument="wheeled 250 MHz GPR antenna stack",
    frequency_mhz=250.0,
    op_time_min=45.0,
    op_energy_kj=25.0,
)

#: The speed of light in vacuum (m/ns) -- Class-A: the CODATA value the
#: two-way-time arithmetic needs (the radar's clock unit).
_C_M_PER_NS = 0.299792458

#: Relative permittivity per layer kind (Class-B dielectric-constant
#: anchors: dry granular regolith/soil 2.5-3.5, water ice ~3.2 (the
#: radio-glaciology value), sandstone/shale 4-6, basalt 5.5-8, granite/
#: gabbro and dry crystalline basement 6-9, hydrated clay-bearing units
#: toward the water side of the band). The dielectric contrast between
#: adjacent layers IS the reflector GPR sees -- nothing else.
_EPS_R_BY_KIND: dict[str, float] = {
    "regolith": 3.0,
    "megaregolith": 3.5,
    "volcanic": 7.0,
    "intrusive": 8.0,
    "sedimentary": 5.0,
    "metamorphic": 7.0,
    "ice": 3.2,
    "hydrated": 6.0,
    "crust": 8.0,
}

#: One-way power attenuation per layer kind (dB/m at a rover GPR's mid
#: band). Class-B/C anchors: dry granular ground 0.1-1 dB/m (the reason
#: GPR penetrates ~tens of metres on dry regolith); cold water ice is
#: nearly transparent (radio-glaciology images ice sheets at km scales
#: -- 0.05 is the honest cold-ice floor); wet/clayey/conductive ground
#: is the classic GPR killer (several dB/m -- collapse to a few m of
#: penetration); competent rock 1-2.5 dB/m.
_LOSS_DB_PER_M_BY_KIND: dict[str, float] = {
    "regolith": 0.3,
    "megaregolith": 0.5,
    "volcanic": 1.5,
    "intrusive": 2.0,
    "sedimentary": 1.5,
    "metamorphic": 2.0,
    "ice": 0.05,
    "hydrated": 3.0,
    "crust": 2.5,
}

#: The water-content loss gain of NON-ICE layers: liquid/adsorbed water
#: dominates dielectric loss (Class-B: the GPR literature's first
#:-order rule -- every wt% of water raises attenuation steeply; wet
#: ground collapses penetration to metres). ICE is exempt: its water is
#: frozen and cold ice is low-loss.
_WATER_LOSS_GAIN_PER_WT = 30.0

#: The volatile wt% above which the water-loss gain engages (Class-C:
#: the few-percent onset of the water-loss regime; drier ground is
#: honestly "dry" to the instrument).
_WATER_LOSS_ONSET_WT = 0.02

#: The two-way dynamic range a rover GPR can spend before a reflector
#: sinks into the noise floor (Class-C: 60 dB recoverable two-way range
#: at good S/N for a mid-band commercial unit -- the conservative end).
_GPR_DYNAMIC_RANGE_DB = 60.0

#: The detection floor as a relative echo amplitude: 10^(-range/20).
_GPR_DETECT_FLOOR = 10.0 ** (-_GPR_DYNAMIC_RANGE_DB / 20.0)

#: The permittivity the instrument ASSUMES when converting two-way time
#: to depth (Class-B: the dry-regolith mid band 3-4; the true velocity
#: is unknown to the instrument, which is exactly why the depth carries
#: the wide band below).
_GPR_ASSUMED_EPS_R = 3.5

#: The honest velocity-model depth band: +/-35% (Class-C: without a
#: CMP/walk-away calibration, published GPR depth conversions carry
#: 10-50% velocity-model error -- the wide honest band).
_GPR_DEPTH_BAND = 0.35

#: The assumed reflectivity of a massive deep body's echo (Class-C: the
#: strong dielectric/conductive contrast of a dense massive body vs its
#: host sits around 0.2-0.5; the method cannot know which -- the value
#: is the honest mid and the echo is an ANOMALY, not a fact).
_ANOMALY_REFLECTIVITY = 0.35

#: Reflector-strength classes on the measured amplitude (Class-C
#: presentation bands, the field convention for picked reflectors).
_REFLECTOR_BANDS: tuple[tuple[float, str], ...] = (
    (0.30, "strong"),
    (0.15, "moderate"),
)


def _loss_db_per_m(layer: StratigraphicLayer) -> float:
    """The one-way attenuation of one layer (kind base x water gain)."""
    base = _LOSS_DB_PER_M_BY_KIND.get(str(layer.kind), 1.5)
    if str(layer.kind) == "ice":
        return base
    vol = layer.volatile_wt
    if vol is not None and float(vol) > _WATER_LOSS_ONSET_WT:
        base *= 1.0 + _WATER_LOSS_GAIN_PER_WT * min(float(vol), 0.3)
    return base


def _eps_r(layer: StratigraphicLayer) -> float:
    """The relative permittivity of one layer (the kind's band midpoint)."""
    return _EPS_R_BY_KIND.get(str(layer.kind), 5.0)


def _depth_band(est_m: float) -> tuple[float, float]:
    """The honest velocity-model band of one depth estimate."""
    return (max(0.0, est_m * (1.0 - _GPR_DEPTH_BAND)),
            est_m * (1.0 + _GPR_DEPTH_BAND))


@dataclass(frozen=True)
class GprBoundary:
    """One detected dielectric interface (a reflector, nothing more).

    ``two_way_time_ns`` is the measured quantity (the instrument's own
    clock); ``est_depth_m`` the velocity-model conversion of it;
    ``depth_band_m`` the honest +/-35% band; ``reflector`` the strength
    class of the measured echo amplitude. NO lithology and NO
    composition is claimed -- the method sees dielectric contrast.
    """

    two_way_time_ns: float
    est_depth_m: float
    depth_band_m: tuple[float, float]
    reflector: str

    def to_facts(self) -> dict:
        """The JSON-safe snapshot."""
        return {
            "two_way_time_ns": _r(self.two_way_time_ns, 2),
            "est_depth_m": _r(self.est_depth_m, 3),
            "depth_band_m": [_r(self.depth_band_m[0], 3), _r(self.depth_band_m[1], 3)],
            "reflector": self.reflector,
        }


@dataclass(frozen=True)
class GprAnomaly:
    """A discrete deep-body echo: an indirect ANOMALY, not a fact.

    The caller (the runtime, which owns the truth) passes only the TOP
    DEPTH of a deep body under the site; the radar reports an ECHO --
    two-way time, the velocity-model depth estimate and its band, and
    the decaying echo amplitude. It NEVER names or implies the body's
    composition (TZ 60.3: a geophysical method must not hand out the
    deposit's unique composition when it only sees an indirect anomaly).
    """

    two_way_time_ns: float
    est_depth_m: float
    depth_band_m: tuple[float, float]
    echo_amplitude: float

    def to_facts(self) -> dict:
        """The JSON-safe snapshot."""
        return {
            "two_way_time_ns": _r(self.two_way_time_ns, 2),
            "est_depth_m": _r(self.est_depth_m, 3),
            "depth_band_m": [_r(self.depth_band_m[0], 3), _r(self.depth_band_m[1], 3)],
            "echo_amplitude": _r(self.echo_amplitude, 4),
            "note": (
                "a discrete reflector ANOMALY -- an echo, not a mapped "
                "layer boundary; composition unconstrained by the method"
            ),
        }


@dataclass(frozen=True)
class GprRecord:
    """One GPR profile's outcome (TZ 60.3 -- one honest geophysical pick).

    ``penetration_m`` is the depth the stack's cumulative attenuation
    let the instrument reach AT THIS SITE (dry ground: tens of metres;
    wet/clayey/cold-ice ground: very different -- the honest
    site-dependence, never a fixed spec number); ``boundaries`` the
    detected dielectric interfaces within it; ``anomaly`` the deep-body
    echo (``None`` when no body was passed or none lay within reach).
    """

    scan_id: str
    x: int
    y: int
    tick: int
    instrument: str
    frequency_mhz: float
    penetration_m: float
    boundaries: tuple[GprBoundary, ...]
    anomaly: GprAnomaly | None
    energy_kj: float
    time_min: float

    def to_facts(self) -> dict:
        """The JSON-safe snapshot (tuples -> lists)."""
        return {
            "scan_id": self.scan_id,
            "x": self.x,
            "y": self.y,
            "tick": self.tick,
            "instrument": self.instrument,
            "frequency_mhz": _r(self.frequency_mhz, 1),
            "penetration_m": _r(self.penetration_m, 3),
            "boundaries": [b.to_facts() for b in self.boundaries],
            "anomaly": None if self.anomaly is None else self.anomaly.to_facts(),
            "energy_kj": _r(self.energy_kj, 2),
            "time_min": _r(self.time_min, 2),
            "note": (
                "dielectric echoes only -- boundaries and one anomaly "
                "depth; NO composition is measured or implied"
            ),
        }


def _gpr_stack_walk(
    column: SubsurfaceColumn, stop_depth_m: float
) -> tuple[float, float, float]:
    """(two-way loss dB, two-way time ns, depth actually walked) to a depth.

    Pure forward integration through the column: the loss and the
    travel time accumulate over the layers above ``stop_depth_m``
    (clipped at the modelled stack's own bottom -- the instrument
    cannot express an opinion below the modelled truth).
    """
    loss_db = 0.0
    time_ns = 0.0
    depth = 0.0
    stop = min(float(stop_depth_m), float(column.total_depth_m))
    for layer in column.layers:
        if depth >= stop - 1e-9:
            break
        end = min(layer.bottom_m, stop)
        span = end - depth
        if span <= 0.0:
            continue
        loss_db += 2.0 * _loss_db_per_m(layer) * span
        v = _C_M_PER_NS / math.sqrt(_eps_r(layer))
        time_ns += 2.0 * span / v
        depth = end
    return loss_db, time_ns, depth


def gpr_scan(
    column: SubsurfaceColumn,
    x: int,
    y: int,
    spec: GprSpec,
    tick: int,
    rng,
    anomaly_top_m: float | None = None,
) -> GprRecord | str:
    """One GPR profile at (x, y) (TZ 60.3 -- the honest geophysical pick).

    Dielectric-contrast detection: layer boundaries within the achieved
    penetration appear as reflectors (measured two-way time -> the
    velocity-model depth estimate +/-35% -- the instrument's assumed
    permittivity is NOT the ground's true one, which is the honest
    uncertainty); boundaries below the cumulative-attenuation floor are
    NOT reported (a silence, never a guessed reflector). The DEEP-BODY
    HINT: the caller (the truth-side runtime) may pass the top depth of
    a massive body under the site; if its echo stands above the noise
    floor after the stack's attenuation (amplitude decaying with depth
    and with conductive/water-rich layers), the record carries ONE
    anomaly echo at that depth -- an INDIRECT ANOMALY whose composition
    the method cannot know and never claims (TZ 60.3's own clause).
    ``anomaly_top_m`` is a GEOMETRY fact only; passing it never leaks
    what the body is. The one rng draw is the op's run factor.
    """
    # The honest site penetration: the depth where the two-way loss
    # spends the instrument's dynamic range (bounded by the modelled
    # stack -- no opinion below the modelled truth).
    penetration = float(column.total_depth_m)
    for layer in column.layers:
        span = layer.bottom_m - layer.top_m
        if span <= 0.0:
            continue
        loss_m = 2.0 * _loss_db_per_m(layer)
        if loss_m > 1e-12:
            reach = _GPR_DYNAMIC_RANGE_DB / loss_m
        else:
            reach = span
        if layer.top_m + reach >= penetration:
            continue
        penetration = layer.top_m + reach
        if reach < span:
            break
    boundaries: list[GprBoundary] = []
    for i in range(len(column.layers) - 1):
        b = column.layers[i].bottom_m
        if b > penetration + 1e-9:
            break
        loss_db, time_ns, _ = _gpr_stack_walk(column, b)
        e1 = _eps_r(column.layers[i])
        e2 = _eps_r(column.layers[i + 1])
        refl = abs(
            (math.sqrt(e2) - math.sqrt(e1)) / (math.sqrt(e2) + math.sqrt(e1))
        )
        amp = refl * 10.0 ** (-loss_db / 20.0)
        if amp < _GPR_DETECT_FLOOR:
            continue
        est = (_C_M_PER_NS / math.sqrt(_GPR_ASSUMED_EPS_R)) * time_ns / 2.0
        label = "weak"
        for bound, name in _REFLECTOR_BANDS:
            if amp >= bound:
                label = name
                break
        boundaries.append(
            GprBoundary(
                two_way_time_ns=float(time_ns),
                est_depth_m=float(est),
                depth_band_m=_depth_band(float(est)),
                reflector=label,
            )
        )
    anomaly: GprAnomaly | None = None
    if anomaly_top_m is not None and float(anomaly_top_m) > 0.0:
        top = float(anomaly_top_m)
        loss_db, time_ns, walked = _gpr_stack_walk(column, top)
        amp = _ANOMALY_REFLECTIVITY * 10.0 ** (-loss_db / 20.0)
        if amp >= _GPR_DETECT_FLOOR and walked >= top - 1e-9:
            est = (_C_M_PER_NS / math.sqrt(_GPR_ASSUMED_EPS_R)) * time_ns / 2.0
            anomaly = GprAnomaly(
                two_way_time_ns=float(time_ns),
                est_depth_m=float(est),
                depth_band_m=_depth_band(float(est)),
                echo_amplitude=float(amp),
            )
    run = _run_factor(rng)
    return GprRecord(
        scan_id=f"{column.planet_id}:gpr:{int(x)}:{int(y)}:{int(tick)}",
        x=int(x),
        y=int(y),
        tick=int(tick),
        instrument=spec.instrument,
        frequency_mhz=spec.frequency_mhz,
        penetration_m=float(penetration),
        boundaries=tuple(boundaries),
        anomaly=anomaly,
        energy_kj=spec.op_energy_kj * run,
        time_min=spec.op_time_min * run,
    )


#: The closed laboratory-preset dispatch (method -> its own calibrated
#: instrument; the runtime's validator reads the keys, the analysis reads
#: the spec -- one source, never restated at the seam).
LAB_PRESETS: dict[str, LabSpec] = {
    "XRF": XRF,
    "XRD": XRD,
    "TGA": TGA,
    "MOISTURE": MOISTURE,
    "DENSITY": DENSITY,
}


# ---------------------------------------------------------------------------
# Section 9. Save-side reconstructors (the curation store's facts -> records)
# ---------------------------------------------------------------------------


def material_from_facts(facts: dict) -> SampleMaterial:
    """Rebuild the truth-side material from its JSON-safe facts.

    The runtime's curation store persists ``to_facts()`` snapshots
    (JSON-safe, save/load-stable); the ANALYZE path needs the record
    object back. Pure inverse of ``SampleMaterial.to_facts`` -- raises
    loudly on junk (the store is the world's own book, never agent
    input; a malformed entry must not pass silently).
    """
    try:
        mineralogy = tuple(
            (str(pid), float(share)) for pid, share in facts["mineralogy"]
        )
        return SampleMaterial(
            mineralogy=mineralogy,
            grain_density_kg_m3=float(facts["grain_density_kg_m3"]),
            porosity=(
                None if facts.get("porosity") is None
                else float(facts["porosity"])
            ),
            free_water_wt=float(facts["free_water_wt"]),
            structural_water_wt=float(facts["structural_water_wt"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"material_from_facts: malformed facts: {exc}") from exc


def _interval_from_facts(facts: dict) -> CoreInterval:
    return CoreInterval(
        from_m=float(facts["from_m"]),
        to_m=float(facts["to_m"]),
        recovered_frac=float(facts["recovered_frac"]),
        layer_kind=str(facts["layer_kind"]),
        material=material_from_facts(facts["material"]),
        recovered_mass_kg=float(facts["recovered_mass_kg"]),
    )


def sample_from_facts(facts: dict) -> SampleRecord:
    """Rebuild a SampleRecord from its curation-store facts (the inverse
    of ``SampleRecord.to_facts``; raises loudly on junk)."""
    try:
        return SampleRecord(
            sample_id=str(facts["sample_id"]),
            collected_by=str(facts["collected_by"]),
            x=int(facts["x"]),
            y=int(facts["y"]),
            depth_m=float(facts["depth_m"]),
            mass_kg=float(facts["mass_kg"]),
            contamination_frac=float(facts["contamination_frac"]),
            energy_kj=float(facts["energy_kj"]),
            time_min=float(facts["time_min"]),
            tick=int(facts["tick"]),
            material=material_from_facts(facts["material"]),
            refused=facts.get("refused"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"sample_from_facts: malformed facts: {exc}") from exc


def core_from_facts(facts: dict) -> CoreRecord:
    """Rebuild a CoreRecord from its curation-store facts (the inverse of
    ``CoreRecord.to_facts``; raises loudly on junk)."""
    try:
        jam = facts.get("jammed_at_m")
        return CoreRecord(
            core_id=str(facts["core_id"]),
            x=int(facts["x"]),
            y=int(facts["y"]),
            requested_depth=float(facts["requested_depth"]),
            intervals=tuple(
                _interval_from_facts(iv) for iv in facts["intervals"]
            ),
            recovered_m=float(facts["recovered_m"]),
            wear_consumed=float(facts["wear_consumed"]),
            jammed_at_m=None if jam is None else float(jam),
            energy_kj=float(facts["energy_kj"]),
            time_min=float(facts["time_min"]),
            tick=int(facts["tick"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"core_from_facts: malformed facts: {exc}") from exc


def record_from_facts(facts: dict) -> SampleRecord | CoreRecord:
    """Dispatch one curation-store entry back to its record type.

    The store's entries are untyped dicts by design (JSON-safe, one
    vocabulary); the sample/core distinction is carried by the entry's
    own keys (``sample_id`` vs ``core_id``) -- the library's shapes, not
    a tag invented at the seam.
    """
    if "core_id" in facts:
        return core_from_facts(facts)
    return sample_from_facts(facts)


def facts_remaining_mass(entry: dict) -> float:
    """The REMAINING physical mass of one curation-store entry (kg).

    The take's own mass (a scoop's ``mass_kg``; a core's summed
    recovered intervals) minus the aliquots laboratory analyses have
    consumed (``consumed_mass_kg``, the ADDITIVE consumption book the
    runtime writes -- the record's own mass fields stay the provenance
    of the take and are never mutated). One source for the runtime's
    feasibility gate, the unit's rack-mass read and the mass ledger.
    """
    if "core_id" in entry:
        base = sum(
            float(iv.get("recovered_mass_kg", 0.0))
            for iv in entry.get("intervals") or ()
        )
    else:
        base = float(entry.get("mass_kg", 0.0))
    return max(0.0, base - float(entry.get("consumed_mass_kg", 0.0)))
