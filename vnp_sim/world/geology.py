"""Planetary geological history and provinces -- TZ-PLANETARY-GEOLOGY levels A/B.

This is the GEO-2 batch: the causal layer ABOVE the existing surface generator
(``world/terrain.py``, untouched) and BELOW the mineral catalog of GEO-1
(``world/mineralogy.py``, read-only here). The baseline audit
(reports/PLANETARY-GEOLOGY-BASELINE-AUDIT.md section 12) fixed the shape:

* Level A -- ``GeologicalHistory``: a deterministic PRECOMPUTE of the body's
  formation history as ordered ``Episode`` records (differentiation ->
  magmatism -> tectonics -> hydrothermal -> sediments -> weathering).
* Level B -- ``partition_provinces``: a partition of the EXISTING surface grid
  (the same (W, H) arrays ``WorldState`` carries: heights, mare mask, terrain
  classes, the shared crater population) into coarse provinces; each province
  carries a crust type, the processes that may have acted on it, a rock
  ensemble drawn from the GEO-1 catalog, and the deposit classes GEO-3 will
  be allowed to place there.

Causality chain (TZ section 15 GEO-2 completion criterion): planet parameters
-> history (episodes) -> allowed province archetypes -> per-province processes
-> rock ensemble -> admissible deposit classes. Two rocky planets of the same
size class therefore differ BECAUSE their seeded histories differ (TZ 18.1),
never by an arbitrary bonus.

Stream discipline
-----------------
The seeded parts draw from the module's OWN named streams, derived exactly the
way the weather ledger does (``weather.py:143``):

    generator(stream_seed(episode_seed, f"geo:{planet_id}"))          # history
    generator(stream_seed(episode_seed, f"geo:{planet_id}:provinces"))  # partition

No ``RngRegistry`` of any surface is received, held or consumed: the terrain,
deposit and crater streams stay byte-identical by construction (the audit's
"legacy anchor untouchable" rule). Real bodies (``planet.real``) draw NOTHING:
their histories are hand-anchored literature records, the ``REAL_CHEMISTRY``
precedent (constants, no draws).

Time scales (TZ section 8.2 -- every modeled process documents its scale)
------------------------------------------------------------------------
``PROCESS_TIME_SCALES`` states the physical characteristic time of each
process and how the model's 0.05-1 Gyr episode grid represents it. The model
is a STATIC precompute: nothing in this module mutates any world state, and
the geological history of a body does not change during the simulation. That
is the honest statement the TZ demands -- geological dynamics during the run
would require a mechanism that does not exist yet (GEO-3+ territory).

Chemical normalization (the audit section 4.7 defect, closed in THIS layer)
---------------------------------------------------------------------------
Province oxide reports go through ``mineralogy.normalize_wt_percent`` and
close to 100 wt% by construction. The legacy seeded draws of
``geochem.draw_rocky_chemistry`` stay untouched: rewiring THEM changes every
seeded planet's chemistry, metal/silicate scaling and deposit grid -- a
generation change with its own anchor differential, registered as an honest
leftover for the owner (see the night-60 journal), NOT silently done here.

Gas and ice giants (TZ section 17)
----------------------------------
A giant has no accessible solid surface: ``geological_history`` returns an
honest record with ``accessible_surface=False`` (atmospheric composition is
NOT a solid deposit), and ``partition_provinces`` refuses loudly -- the same
contract as ``sim.get_surface``. Atmospheric extraction would be a separate
technology with its own physics (out of scope, registered).

Layering note: ``Planet`` never crosses this boundary as an import -- the
world package must not depend on the universe package (the layer rule,
tests/test_layer_contracts.py; ``atmosphere_for``-in-the-renderer stays a
REGISTERED anomaly, not a precedent). ``PlanetFacts`` (a structural
Protocol below) is the whole surface geology sees of a planet: the
universe layer owns the bodies and passes them down.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.world import geochem, mineralogy
from vnp_sim.world.terrain import TERRAIN_CLIFF, TERRAIN_ICE, TERRAIN_ROCKS


class PlanetFacts(Protocol):
    """The structural slice of ``universe.catalog.Planet`` that geology reads.

    Layer rule (tests/test_layer_contracts.py): the world package must not
    import the universe package -- the dependency runs the OTHER way (the
    universe layer OWNS planets and passes them down). Every function below
    takes this protocol; the real ``Planet`` satisfies it structurally, so
    the type contract stays checkable without a single universe import.
    """

    id: str
    name: str
    real: bool
    landscape: str
    temp_c: float
    age_gyr: float
    tectonics: str
    chemistry: tuple[tuple[str, float], ...]
    density_kg_m3: float
    radius_km: float
    body_class: str

    @property
    def landable(self) -> bool: ...

    @property
    def atmosphere(self) -> str: ...


# --------------------------------------------------------------------------
# Section 1. Process time scales (TZ section 8.2: document every model's scale)
# --------------------------------------------------------------------------

PROCESS_TIME_SCALES: dict[str, str] = {
    "differentiation": (
        "core segregation finishes ~30 Myr after accretion (Hf-W chronometry, "
        "Kleine et al. 2002) -- far below the episode grid, emitted as the "
        "formation-edge episode [formation, formation-0.1]"
    ),
    "magmatism": (
        "magma-ocean solidification and primary-crust growth: 10-200 Myr "
        "(Class-B) -- emitted as the formation-edge episode"
    ),
    "impact": (
        "terminal-cataclysm window 4.1-3.8 Gya in the Solar System (Tera et "
        "al. 1974; debated -- Ryder 1990); procedural bodies instead get an "
        "early-system bombardment 0.05-0.4 Gyr after formation"
    ),
    "tectonics": (
        "plate regimes operate continuously over Gyr; episodic resurfacing "
        "windows are 0.1-1 Gyr (the Venus record, McKinnon et al. 1997); "
        "stagnant-lid strain (global contraction) runs from crust formation "
        "to the present at low intensity"
    ),
    "volcanism": (
        "flood-basalt provinces emplace over 0.01-1 Gyr; the Gyr grid MERGES "
        "the pulses into one episode (documented merge, not a claim of one "
        "eruption)"
    ),
    "hydrothermal": (
        "systems recharge over 1-100 Myr (ridge circulation); the episode "
        "keeps the volcanism-water OVERLAP window at the Gyr grid"
    ),
    "sedimentation": (
        "basins fill over 0.01-1 Gyr; the episode keeps the basin-lifetime "
        "window"
    ),
    "metamorphism": (
        "burial/orogenic heating episodes are 1-100 Myr; the episode keeps "
        "the orogen window (co-registered with tectonics)"
    ),
    "space-weathering": (
        "regolith gardening and micrometeorite reworking over 1-1000 Myr -- "
        "continuous since the crust formed; the episode is the whole "
        "surface lifetime"
    ),
    "chemical-weathering": (
        "atmospheric/aqueous alteration over 1-1000 Myr -- continuous while "
        "the atmosphere holds; clipped at the surviving surface age"
    ),
    "aqueous": (
        "surface-water windows are 0.01-1 Gyr (martian valley networks "
        "~0.3 Gyr, Fassett & Head 2008)"
    ),
    "cryovolcanism": (
        "Ma-scale brine eruptions (Ahuna Mons class, Ruesch et al. 2016); "
        "the episode keeps the recent window"
    ),
    "volatile-deposition": (
        "polar cold-trap sequestration over 10 Myr-1 Gyr; the episode keeps "
        "the cold-trap lifetime window"
    ),
}

_PROCESS_KINDS = frozenset(PROCESS_TIME_SCALES)


# --------------------------------------------------------------------------
# Section 2. The TZ section-8 fact registry (the four mandated classes)
# --------------------------------------------------------------------------
# TZ section 8: for each listed characteristic the model must state whether it
# (1) really exists in the model, (2) is derived from other parameters,
# (3) is a Class-B approximation, (4) is not yet known. The value is the
# DOMINANT class across bodies; per-body exceptions are in the comments and in
# the real-body anchor table below.

FACT_EXISTS = "exists-in-model"
FACT_DERIVED = "derived"
FACT_APPROXIMATED = "class-B"
FACT_UNKNOWN = "unknown"

_FACT_CLASSES = (FACT_EXISTS, FACT_DERIVED, FACT_APPROXIMATED, FACT_UNKNOWN)

HISTORY_FACT_REGISTRY: dict[str, str] = {
    # TZ "age of formation": real bodies carry chronology anchors (CAI 4.567,
    # Amelin et al. 2002; accretion complete ~4.5 Gyr). Procedural bodies
    # extend the measured surface age by a Class-B band (see below).
    "formation_age_gyr": FACT_EXISTS,
    # TZ "age of the surface": the catalog age_gyr -- measured crater
    # retention for real bodies, the seeded draw for procedural ones.
    "surface_age_gyr": FACT_EXISTS,
    # TZ "degree of differentiation of the interior": inferred from
    # density/gravity bands (no seismology except Earth); Earth's documented
    # differentiation is the physics anchor, everything else is Class-B.
    "differentiation": FACT_APPROXIMATED,
    # TZ "composition of the primary material": DERIVED from the measured
    # crust chemistry (oxide ratios) -- the bulk mantle is not observed.
    "primary_composition": FACT_DERIVED,
    # TZ "thermal history": episode precompute, Class-B bands throughout.
    "thermal_history": FACT_APPROXIMATED,
    # TZ "internal heat flow": measured ONLY on Earth (87 mW/m2 global mean,
    # Davies & Davies 2010). Every other body honestly returns None.
    "heat_flow_mw_m2": FACT_UNKNOWN,
    # TZ "presence and state of the core": density + magnetic-field inference;
    # Juno's dilute-core result (Wahl et al. 2017) shows even Jupiter's is
    # Class-B.
    "core_state": FACT_APPROXIMATED,
    # TZ "tectonic activity": measured for real bodies (the catalog tectonics
    # class), Class-B bands for procedural bodies.
    "thermal_regime": FACT_EXISTS,
    # TZ "volcanic activity": literature assessments for real bodies
    # (documented in the anchor table); Class-B bands for procedural bodies.
    "volcanic": FACT_EXISTS,
    # TZ "history of large impacts": DERIVED from the crater-retention age and
    # the tectonic depletion precedent (terrain._CRATER_DEPLETION).
    "impact_history": FACT_DERIVED,
    # TZ "history of aqueous activity": Class-B bands from crust H2O,
    # temperature and atmosphere; real bodies carry documented episodes.
    "water_history": FACT_APPROXIMATED,
    # TZ "degree of erosion and weathering": Class-B band from atmosphere +
    # water history.
    "weathering": FACT_APPROXIMATED,
    # TZ "history of atmospheric influence": the same channel as weathering
    # (the atmosphere class is the input), episodes carry the window.
    "atmosphere_history": FACT_APPROXIMATED,
    # TZ "history of crust formation": Class-B from the tectonic regime and
    # composition class.
    "crust_mode": FACT_APPROXIMATED,
    # TZ "presence and intensity of metamorphism": Class-B (regional grades
    # co-registered with the plate regime).
    "metamorphic_grade": FACT_APPROXIMATED,
}

_TZ_FACT_COUNT = 15


# --------------------------------------------------------------------------
# Section 3. Episodes and the history record
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Episode:
    """One geological process window, in Gyr BEFORE PRESENT.

    ``start_gyr_ago >= end_gyr_ago >= 0``; the grid resolution is 0.05 Gyr
    (sub-grid events -- core segregation, single eruptions -- are emitted as
    edge episodes and say so in their notes). ``intensity`` is the normalized
    0-1 strength; it ranks provinces and drives rock-ensemble spread, it is
    NOT a physical flux.
    """

    process: str
    start_gyr_ago: float
    end_gyr_ago: float
    intensity: float
    note: str = ""


@dataclass(frozen=True)
class GeologicalHistory:
    """Level A: the causal precompute of one body's geological development.

    All string fields carry CLOSED vocabularies (documented below); the
    record is frozen and carries no arrays, so histories compare by value --
    real bodies replay identical for any episode seed (pinned).
    """

    planet_id: str
    accessible_surface: bool  # False for gas/ice giants (TZ section 17)
    formation_age_gyr: float  # accretion complete (chronology anchor)
    surface_age_gyr: float  # the catalog age_gyr (crater retention)
    differentiation: str  # "differentiated" | "partial" | "undifferentiated"
    core_state: str  # "metallic-core" | "rock-ice" | "uncertain" | "unknown"
    primary_composition: str  # oxide-ratio class of the crust (see below)
    thermal_regime: str  # the tectonic class, in geological vocabulary
    heat_flow_mw_m2: float | None  # measured only (Earth); None = unknown
    volcanic: str  # "active" | "waning" | "ceased" | "none"
    volcanic_style: str  # "flood-basalt" | "shield" | "mixed" | "none"
    impact_history: str  # "saturated" | "heavy" | "depleted" | "erased"
    water_history: str  # "persistent" | "transient-ancient" | "ice-dominated"
    weathering: str  # "space-only" | "water-driven" | "chemical-thick" | ...
    crust_mode: str  # "primary-floatation" | "recycled" | ...
    metamorphic_grade: str  # "none" | "low" | "regional"
    episodes: tuple[Episode, ...]
    caveat: str = ""  # honest uncertainty note (mini-Neptune shell, debates)

    def processes(self) -> frozenset[str]:
        """The realized process set -- provinces may only claim subsets."""
        return frozenset(e.process for e in self.episodes)

    def has_episode(self, process: str) -> bool:
        return any(e.process == process for e in self.episodes)

    def invariants(self) -> list[str]:
        """Structural self-check -> list of violations (empty = valid)."""
        bad: list[str] = []
        if self.formation_age_gyr < self.surface_age_gyr - 1e-9:
            bad.append(f"surface {self.surface_age_gyr} older than body "
                       f"{self.formation_age_gyr}")
        for e in self.episodes:
            if e.process not in _PROCESS_KINDS:
                bad.append(f"unknown process kind {e.process!r}")
            if e.end_gyr_ago > e.start_gyr_ago + 1e-9:
                bad.append(f"{e.process}: end after start")
            if e.start_gyr_ago > self.formation_age_gyr + 1e-9:
                bad.append(f"{e.process}: starts before formation")
            if e.end_gyr_ago < -1e-9:
                bad.append(f"{e.process}: ends before present")
            if not (0.0 - 1e-9 <= e.intensity <= 1.0 + 1e-9):
                bad.append(f"{e.process}: intensity out of [0, 1]")
        if not self.accessible_surface and self.episodes:
            bad.append("no solid surface but episodes exist")
        return bad


# --------------------------------------------------------------------------
# Section 4. Real-body anchors (Class-A/B literature records, NO draws)
# --------------------------------------------------------------------------
# The formation anchors: CAI 4.567 Gyr (Amelin et al. 2002), accretion
# essentially complete by ~4.5 Gyr -- one documented constant per body in
# the anchor table below (Earth carries the Hf-W-refined 4.54, Ceres the
# CAI-anchored 4.57); per-body chronology follows the episodes.

_EARTH_HEAT_FLOW_MW_M2 = 87.0  # Davies & Davies 2010, the global mean

# Episode windows are the literature consensus at the model's 0.05-1 Gyr
# resolution. Sources per body are inline; where the community genuinely
# disagrees the caveat says so (the model never invents precision).
_REAL_ANCHORS: dict[str, dict] = {
    # --- Mercury: the ancient, thin, iron-poor crust (MESSENGER) ----------
    "sol-mercury": dict(
        formation_age_gyr=4.50,
        differentiation="differentiated",
        core_state="metallic-core",
        primary_composition="mafic",
        thermal_regime="stagnant-lid",
        heat_flow_mw_m2=None,  # no measurement (honest)
        volcanic="ceased",
        volcanic_style="flood-basalt",
        impact_history="saturated",
        water_history="cold-traps",
        weathering="space-only",
        crust_mode="primitive",
        metamorphic_grade="none",
        caveat=(
            "core ~85% of the radius (solar.py note; MESSENGER); polar "
            "volatiles are microclimate cold traps, not a water cycle"
        ),
        episodes=(
            Episode("differentiation", 4.5, 4.45, 1.0,
                    "large metallic core; Hf-W sub-grid"),
            Episode("magmatism", 4.5, 4.1, 0.8,
                    "primary crust + intercrater plains (Strom & Neukum "
                    "chronologies)"),
            Episode("impact", 4.1, 3.8, 0.9,
                    "terminal-cataclysm window (debated, Ryder 1990)"),
            Episode("volcanism", 3.9, 3.5, 0.6,
                    "smooth-plains flood basalts, then cessation"),
            Episode("tectonics", 3.8, 0.0, 0.15,
                    "global contraction: lobate scarps, ongoing"),
            Episode("volatile-deposition", 0.2, 0.0, 0.3,
                    "polar cold traps (MESSENGER; Neumann et al. 2013)"),
            Episode("space-weathering", 4.4, 0.0, 0.8,
                    "regolith gardening, continuous"),
        ),
    ),
    # --- Venus: the episodic resurfaced basalt world (Magellan) ----------
    "sol-venus": dict(
        formation_age_gyr=4.50,
        differentiation="differentiated",
        core_state="metallic-core",
        primary_composition="mafic",  # Venera 13/14 basalt (Surkov 1983/84)
        thermal_regime="episodic-resurfacing",
        heat_flow_mw_m2=None,  # no measurement (honest)
        volcanic="active",
        volcanic_style="flood-basalt",
        impact_history="erased",
        water_history="none",
        weathering="chemical-thick",
        crust_mode="volcanic-resurfaced",
        metamorphic_grade="low",
        caveat=(
            "global resurfacing 0.3-1 Gyr ago (Herrick & Phillips 1994; "
            "McKinnon et al. 1997; ~80% volcanic plains -- Ivanov & Head "
            "2011); an early transient ocean is UNRESOLVED; no eruption has "
            "been observed directly -- the 'active' class is Class-B"
        ),
        episodes=(
            Episode("differentiation", 4.5, 4.45, 1.0, ""),
            Episode("magmatism", 4.5, 4.2, 0.8, "primary basaltic crust"),
            Episode("volcanism", 1.0, 0.3, 1.0,
                    "global volcanic resurfacing; the Gyr grid merges the "
                    "plains-forming pulses"),
            Episode("tectonics", 1.0, 0.2, 0.5,
                    "wrinkle-ridge deformation, tesserae, coronae"),
            Episode("chemical-weathering", 0.7, 0.0, 0.7,
                    "basalt-CO2 reaction at 460 C, 92 bar (experimental "
                    "basis: Fegley et al. 1995)"),
            Episode("impact", 0.7, 0.0, 0.15,
                    "post-resurfacing retention only (~940 craters >1.5 km)"),
        ),
    ),
    # --- Earth: the one plate-active, water-bearing body -------------------
    "sol-earth": dict(
        formation_age_gyr=4.54,  # CAI 4.567 + ~30 Myr accretion (Hf-W)
        differentiation="differentiated",
        core_state="metallic-core",
        primary_composition="mixed",  # mafic oceanic + felsic continental
        thermal_regime="plate-active",
        heat_flow_mw_m2=_EARTH_HEAT_FLOW_MW_M2,  # Davies & Davies 2010
        volcanic="active",
        volcanic_style="mixed",  # arc + flood + hotspot
        impact_history="erased",  # depletion 0.03 (Grieve & Shoemaker 1994)
        water_history="persistent",
        weathering="water-driven",
        crust_mode="recycled",
        metamorphic_grade="regional",
        caveat=(
            "oldest surviving crust 4.03 Ga (Acasta gneiss, Bowring et al. "
            "1999); zircon H2O evidence to ~4.4 Ga (Valley et al. 2005)"
        ),
        episodes=(
            Episode("differentiation", 4.54, 4.50, 1.0,
                    "core segregation ~30 Myr (Hf-W, Kleine et al. 2002)"),
            Episode("magmatism", 4.5, 4.0, 0.9, "primary crust; Jack Hills "
                    "zircons survive from 4.4 Ga"),
            Episode("volcanism", 4.5, 0.0, 0.8,
                    "continuous at the Gyr grid -- pulses merge"),
            Episode("tectonics", 3.0, 0.0, 0.9,
                    "unambiguous plate evidence >=3.0 Gyr; origin debated "
                    "4.4-2.7 (Class-B)"),
            Episode("hydrothermal", 3.0, 0.0, 0.7,
                    "ridge circulation follows the plate regime"),
            Episode("aqueous", 4.4, 0.0, 1.0, "persistent surface water"),
            Episode("sedimentation", 4.0, 0.0, 0.8, "basins continuously"),
            Episode("metamorphism", 3.0, 0.0, 0.6,
                    "regional grades at the plate boundaries"),
            Episode("chemical-weathering", 4.0, 0.0, 0.8,
                    "water-driven alteration"),
        ),
    ),
    # --- Mars: the ancient, once-wet, stagnant-lid basalt world -----------
    "sol-mars": dict(
        formation_age_gyr=4.50,
        differentiation="differentiated",
        core_state="metallic-core",
        primary_composition="mafic",  # JSC Mars-1 / Shergotty; FeO 19-22%
        thermal_regime="stagnant-lid",
        heat_flow_mw_m2=None,  # InSight HP3 did not reach design depth
        volcanic="waning",
        volcanic_style="shield",  # Tharsis montes
        impact_history="saturated",
        water_history="transient-ancient",
        weathering="aeolian-thin",
        crust_mode="primitive",
        metamorphic_grade="none",
        caveat=(
            "Tharsis construction Noachian into Amazonian; young flows "
            "(Ma-100 Ma scale) in Tharsis/Elysium mean present low-level "
            "activity cannot be ruled out (Class-B)"
        ),
        episodes=(
            Episode("differentiation", 4.5, 4.45, 1.0,
                    "core formation early (martian meteorite chronology)"),
            Episode("magmatism", 4.5, 4.0, 0.8, "primary basaltic crust"),
            Episode("impact", 4.1, 3.8, 0.9, "southern-highlands saturation"),
            Episode("volcanism", 3.9, 1.5, 0.6,
                    "Tharsis + Elysium construction, waning"),
            Episode("aqueous", 3.8, 3.5, 0.8,
                    "valley networks (Fassett & Head 2008)"),
            Episode("sedimentation", 3.5, 3.0, 0.6,
                    "Hesperian sulfate beds (Bibring et al. 2006 'sulfate "
                    "era')"),
            Episode("volatile-deposition", 1.0, 0.0, 0.3,
                    "polar layered deposits (Amazonian)"),
            Episode("space-weathering", 4.3, 0.0, 0.7,
                    "regolith + dust, continuous"),
        ),
    ),
    # --- Ceres: the partially differentiated, briny ice-rock body (Dawn) --
    "sol-ceres": dict(
        formation_age_gyr=4.60,  # primordial crust as old as the body: the
        # catalog surface age (4.6, Class-A saturation) dates the crust;
        # CAI 4.567 + accretion sits just under the rounded value
        differentiation="partial",
        core_state="rock-ice",
        primary_composition="hydrated",  # carbonates + serpentine (Dawn)
        thermal_regime="stagnant-lid",
        heat_flow_mw_m2=None,  # no measurement (honest)
        volcanic="none",  # silicate volcanism: none; cryo is its own process
        volcanic_style="none",
        impact_history="saturated",
        water_history="ice-dominated",
        weathering="space-only",
        crust_mode="primitive",
        metamorphic_grade="none",
        caveat=(
            "crust: ice + rock + salts (De Sanctis et al. 2015; Prettyman "
            "et al. 2017); brine activity is recent but the interior "
            "structure below the crust is interpretation, not measurement"
        ),
        episodes=(
            Episode("differentiation", 4.57, 4.3, 0.7,
                    "ice-rock separation; deep brine reservoir"),
            Episode("impact", 4.1, 3.8, 0.7, "heavy early record"),
            Episode("cryovolcanism", 0.2, 0.0, 0.4,
                    "Ahuna Mons (Ruesch et al. 2016); Occator faculae -- "
                    "Ma-scale brine activity"),
            Episode("space-weathering", 4.6, 0.0, 0.6,
                    "regolith gardening, continuous"),
        ),
    ),
}

# The four giants: honest no-solid-surface records (TZ section 17). Their
# atmospheres are NOT deposits; landing is refused by nature; atmospheric
# extraction would be a separate technology (registered, out of scope).
_GIANT_ANCHOR: dict[str, dict] = dict(
    formation_age_gyr=4.56,
    differentiation="differentiated",
    core_state="uncertain",  # Juno: Jupiter's core is dilute (Wahl 2017)
    primary_composition="gaseous-envelope",
    thermal_regime="dead",
    heat_flow_mw_m2=None,
    volcanic="none",
    volcanic_style="none",
    impact_history="none",  # no geological record on a fluid envelope
    water_history="unknown",  # Jupiter's water is deep, not a surface fact
    weathering="none",
    crust_mode="none",
    metamorphic_grade="none",
    caveat=(
        "TZ section 17: atmospheric composition is not an accessible solid "
        "deposit; no solid surface exists; landing is refused by nature; "
        "atmospheric extraction is a separate technology (out of scope)"
    ),
    # NO episodes: episodes describe the crust's process windows, and a
    # fluid envelope keeps no geological record (the invariants check
    # pins this). The differentiation FIELD stays -- interior state is
    # not a surface record.
    episodes=(),
)


def _real_history(planet: PlanetFacts) -> GeologicalHistory:
    """Build the hand-anchored record -- constants, zero draws."""
    if planet.body_class != "rocky":
        facts = _GIANT_ANCHOR
        surface_age = 0.0  # sentinel: undefined on a fluid envelope
    else:
        facts = _REAL_ANCHORS[planet.id]
        surface_age = planet.age_gyr
    return GeologicalHistory(
        planet_id=planet.id,
        accessible_surface=planet.body_class == "rocky",
        formation_age_gyr=facts["formation_age_gyr"],
        surface_age_gyr=surface_age,
        differentiation=facts["differentiation"],
        core_state=facts["core_state"],
        primary_composition=facts["primary_composition"],
        thermal_regime=facts["thermal_regime"],
        heat_flow_mw_m2=facts["heat_flow_mw_m2"],
        volcanic=facts["volcanic"],
        volcanic_style=facts["volcanic_style"],
        impact_history=facts["impact_history"],
        water_history=facts["water_history"],
        weathering=facts["weathering"],
        crust_mode=facts["crust_mode"],
        metamorphic_grade=facts["metamorphic_grade"],
        episodes=facts["episodes"],
        caveat=facts["caveat"],
    )


# --------------------------------------------------------------------------
# Section 5. Procedural histories (Class-B bands; the geo:<pid> stream)
# --------------------------------------------------------------------------

_R_EARTH_KM = 6371.0  # the catalog R_EARTH_KM value (same constant, local)


def _composition_class(chem: tuple[tuple[str, float], ...],
                       landscape: str) -> str:
    """Oxide-ratio class of the crust (derived; the mantle is not observed).

    ``geochem.water_wt`` returns the H2O MASS FRACTION (0-1, the ISRU
    convention), so the bands below are fractions, not wt%.
    """
    if not chem:
        return "unknown"
    water = geochem.water_wt(chem)
    if water is not None and water >= 0.25:
        return "icy"  # a volatile-dominated shell (mini-Neptune class)
    if water is not None and water >= 0.03:
        return "hydrated"
    sio2 = geochem.oxide(chem, "SiO2")
    al2o3 = geochem.oxide(chem, "Al2O3")
    feo = geochem.oxide(chem, "FeO")
    if al2o3 >= 15.0 and feo <= 8.0:
        return "anorthositic"
    if sio2 >= 58.0:
        return "felsic"
    if sio2 >= 45.0:
        return "mafic"
    return "ultramafic"


def _procedural_history(planet: PlanetFacts, rng) -> GeologicalHistory:
    """Class-B derivation from the body's own parameters (TZ section 18).

    Every band encodes a formation-physics scaling, never a per-body bonus:
    differences between two same-class bodies come from the seeded draws of
    THIS stream (TZ 18.1 -- differences follow from generation).
    """
    landable = planet.body_class == "rocky"
    surf = float(planet.age_gyr)
    # Registered assumption: a procedural body formed 0.3-1.5 Gyr before its
    # oldest SURVIVING surface (the true formation age is not observable at
    # the sim's resolution); the surface can never predate the body.
    formation = round(min(9.0, surf + rng.uniform(0.3, 1.5)), 2)
    dense = planet.density_kg_m3
    icy = planet.landscape == "icy"
    if not landable:
        differentiation = "differentiated"
        core_state = "uncertain"
        composition = "gaseous-envelope"
    elif dense >= 3000.0:
        differentiation = "differentiated"
        core_state = "metallic-core"
    elif dense >= 2000.0 or icy:
        differentiation = "partial"
        core_state = "rock-ice"
    else:
        differentiation = "undifferentiated"
        core_state = "unknown"
    if landable:
        composition = _composition_class(planet.chemistry, planet.landscape)
    else:
        composition = "gaseous-envelope"

    # Tectonic vocabulary (the catalog class is the measured channel).
    tect = planet.tectonics
    if not landable:
        regime = "dead"
    elif tect == "plate-active":
        regime = "plate-active"
    elif tect == "episodic":
        regime = "episodic-resurfacing"
    elif tect == "ancient":
        regime = "stagnant-lid"
    else:
        regime = "unknown"  # legacy/unknown tectonics -- honestly unknown

    # Heat flow: radiogenic inventory scales with volume, flux with R; young
    # bodies run hotter. 65 mW/m2 is the Earth-band normalization. Only
    # procedural bodies use the scaling; measured values stay with real ones.
    if landable:
        heat = round(float(np.clip(
            65.0 * (planet.radius_km / _R_EARTH_KM) * (4.5 / formation),
            1.5, 150.0)), 1)
    else:
        heat = None

    # Volcanism from the regime + surface age (craters date the last pulse).
    if not landable:
        volcanic, style = "none", "none"
    elif regime in ("plate-active", "episodic-resurfacing"):
        volcanic, style = "active", "flood-basalt"
    elif regime == "stagnant-lid" and surf < 3.0:
        volcanic, style = "waning", "shield"
    elif regime == "stagnant-lid":
        volcanic, style = "ceased", "none"
    elif surf < 2.5:
        volcanic, style = "waning", "shield"  # unknown regime, young surface
    else:
        volcanic, style = "ceased", "none"

    atm = planet.atmosphere  # "" | "thin" | "thick" (the derived class)
    impact = _impact_class(regime, atm, surf)
    water, caveat = _water_class(planet, composition)
    weathering = _weathering_class(atm, water, landable)

    if not landable:
        crust_mode = "none"
    elif regime == "plate-active":
        crust_mode = "recycled"
    elif regime == "episodic-resurfacing":
        crust_mode = "volcanic-resurfaced"
    elif composition == "anorthositic":
        crust_mode = "primary-floatation"
    else:
        crust_mode = "primitive"

    if regime == "plate-active":
        metamorphic = "regional"
    elif regime == "episodic-resurfacing":
        metamorphic = "low"
    else:
        metamorphic = "none"

    episodes = (
        _procedural_episodes(planet, regime, volcanic, water, atm,
                             formation, surf, rng)
        if landable else ()
    )  # no solid surface -> no crustal process windows (the giant contract)
    return GeologicalHistory(
        planet_id=planet.id,
        accessible_surface=landable,
        formation_age_gyr=formation,
        surface_age_gyr=surf,
        differentiation=differentiation,
        core_state=core_state,
        primary_composition=composition,
        thermal_regime=regime,
        heat_flow_mw_m2=heat,
        volcanic=volcanic,
        volcanic_style=style,
        impact_history=impact,
        water_history=water,
        weathering=weathering,
        crust_mode=crust_mode,
        metamorphic_grade=metamorphic,
        episodes=tuple(episodes),
        caveat=caveat,
    )


def _impact_class(regime: str, atm: str, surf_age: float) -> str:
    """Crater retention from the terrain.py depletion precedent (derived)."""
    if regime in ("plate-active", "dead"):
        return "erased"
    if regime == "episodic-resurfacing":
        return "depleted"
    if atm == "thick":
        return "depleted"  # aeolian infill halves even an ancient record
    if surf_age >= 3.5:
        return "saturated"
    return "heavy"


def _water_class(planet: PlanetFacts,
                 composition: str) -> tuple[str, str]:
    """Crust-H2O + temperature + atmosphere -> the water-history class.

    ``geochem.water_wt`` is the H2O mass FRACTION (0-1): the mini-Neptune
    hull band is 0.25-0.65 (geochem._MINI_ICE_*), the hydrated band sits
    at 0.03 and above (Ceres-class), the transient band at 0.005.
    """
    caveat = ""
    water = geochem.water_wt(planet.chemistry)
    if water is None:
        return "unknown", caveat
    if water >= 0.25:
        caveat = (
            "volatile shell dominant; landing on the solid interior is "
            "questionable -- the registered owner question (mini-Neptune "
            "class, TZ-UNIVERSE-REALISM section 7.11)"
        )
        return "ice-dominated", caveat
    if water >= 0.03 and (planet.landscape == "icy" or planet.temp_c < -40.0):
        return "ice-dominated", caveat
    if water >= 0.03:
        return "persistent", caveat
    if water >= 0.005:
        return "transient-ancient", caveat
    return "none", caveat


def _weathering_class(atm: str, water: str, landable: bool) -> str:
    if not landable or atm == "":
        return "space-only"
    if atm == "thick":
        return "water-driven" if water == "persistent" else "chemical-thick"
    return "water-driven" if water == "persistent" else "aeolian-thin"


def _procedural_episodes(planet: PlanetFacts, regime: str, volcanic: str,
                         water: str, atm: str, formation: float,
                         surf: float, rng) -> list[Episode]:
    """Ordered Class-B windows; every draw is a documented band."""
    eps: list[Episode] = []
    eps.append(Episode("differentiation", formation, round(formation - 0.1, 2),
                       1.0, "core segregation; Hf-W sub-grid"))
    eps.append(Episode("magmatism", formation, round(formation - 0.25, 2),
                       0.9, "primary crust"))
    if formation >= 4.2:
        eps.append(Episode("impact", 4.1, 3.8, round(rng.uniform(0.5, 1.0), 2),
                           "terminal-cataclysm window (Solar-anchored; "
                           "debated, Ryder 1990)"))
    else:
        eps.append(Episode(
            "impact", round(formation - 0.05, 2), round(formation - 0.4, 2),
            round(rng.uniform(0.4, 0.9), 2), "early-system bombardment"))
    if volcanic == "active":
        eps.append(Episode("volcanism", round(formation - 0.5, 2), 0.0,
                           round(rng.uniform(0.6, 1.0), 2),
                           "continuous at the Gyr grid -- pulses merge"))
        volc_start = formation - 0.5
    elif volcanic == "waning":
        volc_start = formation - 0.6
        eps.append(Episode("volcanism", round(volc_start, 2),
                           round(max(0.5, formation - 3.0), 2),
                           round(rng.uniform(0.4, 0.7), 2),
                           "shield construction, waning"))
    else:
        # Ceased volcanism still LEFT its record: the mare mask every rocky
        # surface carries IS the fossil volcanic-plains map -- the episode
        # exists so provinces over mare can causally claim volcanism.
        volc_start = None
        eps.append(Episode("volcanism", round(formation - 0.6, 2),
                           round(max(0.0, formation - 2.5), 2), 0.4,
                           "fossil volcanic plains; the mare mask is "
                           "their record"))
    if regime == "plate-active":
        eps.append(Episode("tectonics", round(max(0.5, formation - 1.5), 2),
                           0.0, round(rng.uniform(0.7, 1.0), 2),
                           "plate regime; origin age is Class-B"))
        if water in ("persistent", "transient-ancient"):
            eps.append(Episode("hydrothermal", round(formation - 1.5, 2),
                               0.0, 0.6, "ridge circulation follows plates"))
            eps.append(Episode("metamorphism", round(formation - 1.5, 2),
                               0.0, 0.6, "regional grades at boundaries"))
    elif regime == "episodic-resurfacing":
        eps.append(Episode("tectonics", round(surf + 0.2, 2),
                           round(max(0.0, surf - 0.4), 2), 0.5,
                           "wrinkle-ridge deformation with the resurfacing"))
    elif regime == "stagnant-lid":
        eps.append(Episode("tectonics", round(formation - 0.5, 2), 0.0,
                           round(rng.uniform(0.08, 0.2), 2),
                           "stagnant-lid strain (contraction/ridges)"))
    if water == "persistent":
        eps.append(Episode("aqueous", round(formation - 0.9, 2), 0.0,
                           round(rng.uniform(0.6, 1.0), 2), "persistent "
                           "surface water"))
        eps.append(Episode("sedimentation", round(formation - 1.0, 2), 0.0,
                           0.7, "basins continuously"))
    elif water == "transient-ancient":
        eps.append(Episode("aqueous", round(formation - 0.7, 2),
                           round(formation - 1.2, 2),
                           round(rng.uniform(0.4, 0.8), 2),
                           "early surface-water window"))
        eps.append(Episode("sedimentation", round(formation - 0.7, 2),
                           round(formation - 1.5, 2), 0.5,
                           "evaporitic/sulfate beds in closing basins"))
    if volcanic in ("active", "waning") and water == "persistent" \
            and regime != "plate-active":
        eps.append(Episode("hydrothermal", round(volc_start, 2), 0.0, 0.5,
                           "volcanic-hydrothermal circulation"))
    if planet.landscape == "icy" and water in ("ice-dominated", "persistent"):
        eps.append(Episode("cryovolcanism", 0.5, 0.0,
                           round(rng.uniform(0.2, 0.5), 2),
                           "brine eruptions; Ma-scale (Ahuna-class)"))
    if atm in ("", "thin") and planet.temp_c < -40.0:
        eps.append(Episode("volatile-deposition", 1.0, 0.0, 0.4,
                           "polar cold traps"))
    if atm == "":
        eps.append(Episode("space-weathering", round(surf, 2), 0.0,
                           round(0.3 + 0.5 * min(1.0, surf / 4.5), 2),
                           "regolith gardening, continuous"))
    elif atm in ("thin", "thick"):
        eps.append(Episode("chemical-weathering", round(surf, 2), 0.0,
                           round(rng.uniform(0.4, 0.8), 2),
                           "atmospheric alteration; clipped at the "
                           "surviving surface"))
    eps.sort(key=lambda e: (-e.start_gyr_ago, e.process))
    return eps


# --------------------------------------------------------------------------
# Section 6. The public history entry point
# --------------------------------------------------------------------------


def geological_history(planet: PlanetFacts, episode_seed: int) -> GeologicalHistory:
    """Level A entry: the body's history, deterministic in (id, seed).

    Real bodies replay the literature anchors for ANY episode seed (no
    draws); procedural bodies draw from the ``geo:<planet_id>`` stream of
    the EPISODE seed -- the weather-ledger pattern, so no surface stream is
    ever consumed.
    """
    if planet.real:
        return _real_history(planet)  # constants, no draws (pinned)
    rng = generator(stream_seed(int(episode_seed), f"geo:{planet.id}"))
    return _procedural_history(planet, rng)


# --------------------------------------------------------------------------
# Section 7. Province archetypes (Level B vocabulary)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Archetype:
    """One province archetype: crust, processes, rock ensemble, deposits.

    ``processes`` is the TEMPLATE: a province only keeps the processes its
    body actually realized (the causality pin -- provinces never claim what
    the history never did). ``rocks`` are nominal weights over the GEO-1
    catalog; the per-province ensemble re-weights them by the body's
    chemistry affinity and a seeded Dirichlet spread (both documented).
    """

    kind: str
    crust_type: str
    processes: tuple[str, ...]
    rocks: tuple[tuple[str, float], ...]
    deposit_classes: tuple[str, ...]
    description: str


_ARCHETYPES: dict[str, _Archetype] = {
    "volcanic-plains": _Archetype(
        "volcanic-plains", "secondary-volcanic (mafic)",
        ("magmatism", "volcanism", "space-weathering"),
        (("basalt", 0.62), ("gabbro", 0.25), ("pyroxenite", 0.08),
         ("regolith", 0.05)),
        ("magmatic-segregation", "volcanic-hosted", "regolith-concentrate"),
        "mare/plains: flood basalts over the primary crust (lunar maria, "
        "venusian plains, martian northern lowlands)",
    ),
    "volcanic-province": _Archetype(
        "volcanic-province", "constructional volcanic",
        ("magmatism", "volcanism", "space-weathering"),
        (("basalt", 0.45), ("gabbro", 0.30), ("pyroxenite", 0.15),
         ("peridotite", 0.10)),
        ("magmatic-segregation", "volcanic-hosted"),
        "shield/complex volcanism stands above its surroundings (Tharsis "
        "class)",
    ),
    "primordial-highlands": _Archetype(
        "primordial-highlands", "primordial (anorthositic/gabbroic)",
        ("magmatism", "impact", "space-weathering"),
        (("anorthosite", 0.50), ("gabbro", 0.35), ("pyroxenite", 0.10),
         ("regolith", 0.05)),
        ("primordial-crust", "regolith-concentrate"),
        "old, dead, high-standing crust that kept the early record "
        "(lunar/mercurian highlands)",
    ),
    "impact-basin": _Archetype(
        "impact-basin", "impact-reworked",
        ("impact", "space-weathering"),
        (("regolith", 0.45), ("anorthosite", 0.20), ("basalt", 0.20),
         ("gabbro", 0.15)),
        ("impact-reworked", "regolith-concentrate"),
        "the densest surviving crater record; breccias/impact melts are a "
        "REGISTERED GEO-1 gap (amorphous phases come with GEO-3), so the "
        "ensemble keeps regolith + country rocks",
    ),
    "orogenic-belt": _Archetype(
        "orogenic-belt", "recycled continental",
        ("tectonics", "metamorphism", "magmatism"),
        (("gneiss", 0.30), ("schist", 0.20), ("granite", 0.20),
         ("diorite", 0.15), ("quartzite", 0.10), ("marble", 0.05)),
        ("hydrothermal-vein", "metamorphic-hosted", "orogenic-magmatic"),
        "plate-boundary chains: ridged rough belts (terrain.py ridge noise "
        "is the plate-active surface expression)",
    ),
    "stable-shield": _Archetype(
        "stable-shield", "recycled cratonic",
        ("tectonics", "metamorphism", "sedimentation"),
        (("granite", 0.35), ("gneiss", 0.25), ("sandstone", 0.15),
         ("quartzite", 0.10), ("diorite", 0.15)),
        ("placer", "metamorphic-hosted", "regolith-concentrate"),
        "ancient cratons with sedimentary covers (the plate-active body's "
        "default high ground)",
    ),
    "sedimentary-basin": _Archetype(
        "sedimentary-basin", "sedimentary cover",
        ("sedimentation", "aqueous"),
        (("sandstone", 0.35), ("argillite", 0.30), ("limestone", 0.20),
         ("dolostone", 0.15)),
        ("sedimentary", "placer", "diagenetic"),
        "water-worked lowlands: clastics + carbonates where the water "
        "history allows",
    ),
    "evaporite-basin": _Archetype(
        "evaporite-basin", "evaporitic cover",
        ("sedimentation", "aqueous"),
        (("evaporite", 0.35), ("sulfate_bed", 0.35), ("sandstone", 0.20),
         ("argillite", 0.10)),
        ("evaporite", "diagenetic"),
        "closing-basin salts (the martian sulfate-era analog)",
    ),
    "hydrothermal-district": _Archetype(
        "hydrothermal-district", "altered mafic",
        ("hydrothermal", "volcanism", "aqueous"),
        (("basalt", 0.40), ("serpentinite", 0.25), ("gabbro", 0.25),
         ("quartzite", 0.10)),
        ("hydrothermal-vein", "seafloor-massive-sulfide"),
        "volcanic + liquid water overlap: veins and altered mafics",
    ),
    "polar-volatiles": _Archetype(
        "polar-volatiles", "volatile cover",
        ("volatile-deposition", "space-weathering"),
        (("ice_deposit", 0.80), ("regolith", 0.20)),
        ("cryogenic", "regolith-concentrate"),
        "cold-trap deposits: terrain.py already classes the polar cells as "
        "ice; the province claims only what the temperature allows",
    ),
    "cryo-hydrated-plains": _Archetype(
        "cryo-hydrated-plains", "icy hydrated",
        ("cryovolcanism", "differentiation", "space-weathering"),
        (("regolith", 0.35), ("serpentinite", 0.30), ("ice_deposit", 0.20),
         ("dolostone", 0.15)),
        ("cryogenic", "hydrated", "brine-derived"),
        "ice-rock bodies: hydrated minerals + carbonates + ice (the Ceres "
        "record, Dawn)",
    ),
    "regolith-mantle": _Archetype(
        "regolith-mantle", "regolith over mafic",
        ("space-weathering", "impact"),
        (("regolith", 0.55), ("basalt", 0.25), ("gabbro", 0.20)),
        ("regolith-concentrate",),
        "mature gardening on an airless mafic crust",
    ),
    "primitive-crust": _Archetype(
        "primitive-crust", "primitive mafic/ultramafic",
        ("magmatism",),
        (("peridotite", 0.40), ("pyroxenite", 0.30), ("gabbro", 0.30)),
        ("magmatic-segregation",),
        "fallback for bodies whose record does not resolve further (the "
        "honest 'unknown detail' province)",
    ),
}

_ARCHETYPE_ORDER = tuple(_ARCHETYPES)


# --------------------------------------------------------------------------
# Section 8. Province records, chemistry affinity, oxide reports
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ProvinceModel:
    """Level B: one province and its causal content."""

    pid: int  # index into ProvinceMap.provinces
    kind: str  # the archetype kind (closed vocabulary)
    crust_type: str
    processes: tuple[str, ...]  # subset of the history's realized processes
    rocks: tuple[tuple[str, float], ...]  # (GEO-1 rock id, share); sum = 1
    deposit_classes: tuple[str, ...]  # GEO-3 forward link (names only)
    note: str = ""

    def rock_shares_total(self) -> float:
        return math.fsum(w for _, w in self.rocks)


@dataclass(frozen=True)
class ProvinceMap:
    """The partition of one body's grid into provinces.

    ``grid`` is int16 with shape (W, H) -- the SAME shape as the WorldState
    height/mare arrays; values index into ``provinces``. Every cell belongs
    to exactly one province (a true partition, pinned).
    """

    planet_id: str
    provinces: tuple[ProvinceModel, ...]
    grid: np.ndarray
    block_shape: tuple[int, int]  # the coarse (bx, by) block grid

    def province_at(self, x: int, y: int) -> ProvinceModel:
        return self.provinces[int(self.grid[x, y])]

    def area_shares(self) -> tuple[float, ...]:
        """Cell-count share of each province (sums to 1)."""
        counts = np.bincount(self.grid.ravel(),
                             minlength=len(self.provinces))
        total = float(counts.sum())
        return tuple(float(c) / total for c in counts)


_KEY_OXIDES = ("SiO2", "Al2O3", "FeO", "MgO")
_DIRICHLET_KAPPA = 15.0  # ensemble spread around the affinity-weighted point


def _rock_oxide_vector(rid: str) -> list[float]:
    rep = dict(mineralogy.rock_oxide_report(rid))
    vals = [rep.get(o, 0.0) for o in _KEY_OXIDES]
    total = math.fsum(vals)
    if total <= 1e-12:
        return [0.25, 0.25, 0.25, 0.25]
    return [v / total for v in vals]


def _chem_affinity(rid: str, chem: tuple[tuple[str, float], ...]) -> float:
    """Closeness of a rock's key-oxide makeup to the body's crust chemistry.

    Returns 1.0 for a body without measured chemistry (no bias, the legacy
    behavior). The affinity RE-WEIGHTS the archetype's nominal ensemble; it
    never introduces rocks the archetype did not name.
    """
    if not chem:
        return 1.0
    vals = [geochem.oxide(chem, o) for o in _KEY_OXIDES]
    total = math.fsum(vals)
    if total <= 1e-12:
        return 1.0
    planet_vec = [v / total for v in vals]
    rock_vec = _rock_oxide_vector(rid)
    dist = math.fsum(abs(p - r)
                    for p, r in zip(planet_vec, rock_vec, strict=True))
    return 1.0 / (1.0 + 2.0 * dist)


def _ensemble(archetype: _Archetype,
              chem: tuple[tuple[str, float], ...], rng) -> tuple:
    """Affinity-weighted, seeded Dirichlet ensemble over the archetype rocks.

    Shares sum to 1.0 by construction (renormalized after the draw); the
    Dirichlet concentration kappa=15 keeps the spread inside the archetype's
    literature meaning while letting two same-class bodies differ (TZ 18.1).
    """
    weights = np.array([
        nominal * _chem_affinity(rid, chem) for rid, nominal in archetype.rocks
    ], dtype=np.float64)
    weights = np.maximum(weights, 1e-6)
    shares = rng.dirichlet(_DIRICHLET_KAPPA * weights)
    shares = shares / shares.sum()
    return tuple(
        (rid, float(w))
        for (rid, _), w in zip(archetype.rocks, shares, strict=True)
    )


def province_oxide_report(model: ProvinceModel) -> tuple[tuple[str, float], ...]:
    """Weighted oxide report of a province's rock ensemble, CLOSED to 100 wt%.

    This is where the audit section 4.7 normalization defect is closed in the
    NEW layer: the weighted sum of GEO-1 rock reports passes through
    ``mineralogy.normalize_wt_percent`` and totals 100 by construction.
    """
    acc: dict[str, float] = {}
    for rid, share in model.rocks:
        for oxide, wt in mineralogy.rock_oxide_report(rid):
            acc[oxide] = acc.get(oxide, 0.0) + share * wt
    pairs = tuple(acc.items())
    return mineralogy.normalize_wt_percent(pairs, decimals=4)


# --------------------------------------------------------------------------
# Section 9. The partition (Level B over the EXISTING grid)
# --------------------------------------------------------------------------

_BLOCK_TARGET = 16  # cells per block edge: 256x128 grid -> 16x8 = 128 blocks
_POLAR_LAT_DEG = 60.0  # cold-trap province boundary (absolute latitude)


def _block_dims(width: int, height: int) -> tuple[int, int]:
    bx = max(1, width // _BLOCK_TARGET)
    by = max(1, height // _BLOCK_TARGET)
    return bx, by


def _gates(planet: PlanetFacts, history: GeologicalHistory) -> dict[str, bool]:
    """Causal gates: what this body's history ALLOWS (never a bonus)."""
    return {
        "volcanic": history.has_episode("volcanism"),
        "water": history.water_history in ("persistent", "transient-ancient"),
        "plate": history.thermal_regime == "plate-active",
        "icy": (
            planet.landscape == "icy"
            or history.primary_composition in ("icy", "hydrated")
            or history.water_history == "ice-dominated"
        ),
        "cold": planet.temp_c < -40.0,
        "evaporite": history.water_history == "transient-ancient",
        "impact_heavy": history.impact_history in ("saturated", "heavy"),
        "anorthositic": history.primary_composition == "anorthositic",
        "primordial": (
            history.thermal_regime == "stagnant-lid"
            and history.volcanic == "ceased"
        ),
        "hydrothermal": history.has_episode("hydrothermal"),
    }


_MIN_PROVINCES = 4
_MAX_PROVINCES = 24


def _block_neighbors(b: int, bx: int, by: int) -> list[int]:
    """4-adjacency on the block grid; longitude wraps, latitude clamps."""
    i, j = divmod(b, by)
    out = []
    for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ni = (i + di) % bx
        nj = j + dj
        if 0 <= nj < by:
            out.append(ni * by + nj)
    return out


def _block_components(bx: int, by: int, kinds: list[str]) -> np.ndarray:
    """Connected components of same-kind blocks (flood fill, deterministic)."""
    comp = np.full(bx * by, -1, dtype=np.int64)
    cid = 0
    for start in range(bx * by):
        if comp[start] != -1:
            continue
        comp[start] = cid
        stack = [start]
        while stack:
            b = stack.pop()
            for nb in _block_neighbors(int(b), bx, by):
                if comp[nb] == -1 and kinds[nb] == kinds[start]:
                    comp[nb] = cid
                    stack.append(nb)
        cid += 1
    return comp


def _merge_once(comp: np.ndarray, bx: int, by: int,
                candidates: list[int]) -> bool:
    """Merge one candidate component into its best neighbor (border vote).

    'Best' = most shared border edges, ties by the neighbor's size then its
    id -- every step is deterministic. Returns True when a merge happened.
    """
    n = int(comp.max()) + 1
    sizes = np.bincount(comp, minlength=n)
    edges: dict[tuple[int, int], int] = {}
    for b in range(comp.size):
        for nb in _block_neighbors(b, bx, by):
            if comp[nb] != comp[b]:
                key = tuple(sorted((int(comp[b]), int(comp[nb]))))
                edges[key] = edges.get(key, 0) + 1
    pool = [c for c in candidates if sizes[c] > 0]
    if not pool:
        return False
    c = min(pool, key=lambda c: (sizes[c], c))
    votes: dict[int, int] = {}
    for (a, o), w in edges.items():
        if a == c:
            votes[o] = votes.get(o, 0) + w
        elif o == c:
            votes[a] = votes.get(a, 0) + w
    if not votes:
        return False
    best = max(sorted(votes), key=lambda o: (votes[o], sizes[o], -o))
    comp[comp == c] = best
    return True


def _absorb_and_cap(comp: np.ndarray, bx: int, by: int, min_size: int,
                    max_comps: int) -> np.ndarray:
    """Absorb speckle components below min_size; cap count at max_comps.

    Counts DISTINCT ids: absorption leaves dead component numbers behind,
    so max()+1 would overestimate the province count (the Venus-class
    uniform body would then never reach the split floor).
    """
    while True:
        present = np.unique(comp)
        n = int(present.size)
        if n <= 1:
            return comp
        sizes = np.bincount(comp, minlength=int(comp.max()) + 1)
        small = [int(c) for c in present if 0 < sizes[c] < min_size]
        if n <= max_comps and not small:
            return comp
        if small:
            merged = _merge_once(comp, bx, by, small)
        else:
            merged = _merge_once(
                comp, bx, by, [int(c) for c in present if sizes[c] > 0])
        if not merged:
            return comp


def _split_for_floor(comp: np.ndarray, bx: int, by: int, rng,
                     min_comps: int) -> np.ndarray:
    """Split the largest component (seeded Voronoi INSIDE it) up to the floor.

    The uniform-body path: a globally uniform crust (Venus-class plains)
    would otherwise collapse into one province -- the split subdivides it
    spatially so GEO-3 can still vary deposits by province; every piece
    keeps the component's kind. Counts DISTINCT ids (dead ids from the
    absorption phase must not inflate the province count).
    """
    while True:
        present = np.unique(comp)
        n = int(present.size)
        if n >= min_comps:
            return comp
        sizes = np.bincount(comp, minlength=int(comp.max()) + 1)
        c = max((int(v) for v in present), key=lambda c: (sizes[c], -c))
        blocks = np.nonzero(comp == c)[0]
        if blocks.size < 2:
            return comp  # nothing splittable left
        parts = int(min(blocks.size,
                        max(min_comps - n + 1, min(6, blocks.size // 8))))
        parts = max(2, parts)
        seed_arr = np.sort(rng.choice(blocks, size=parts, replace=False))
        seed_list = [int(s) for s in seed_arr]
        next_id = int(comp.max()) + 1
        seed_ids = {seed_list[0]: c}
        for s in seed_list[1:]:
            seed_ids[s] = next_id
            next_id += 1
        for b in blocks:
            b = int(b)
            if b in seed_ids:
                comp[b] = seed_ids[b]
                continue
            bi, bj = divmod(b, by)
            best, best_d = seed_list[0], None
            for s in seed_list:
                si, sj = divmod(s, by)
                dx = abs(bi - si)
                dx = min(dx, bx - dx)
                d = dx * dx + (bj - sj) * (bj - sj)
                if best_d is None or d < best_d:
                    best, best_d = s, d
            comp[b] = seed_ids[best]


def _renumber(comp: np.ndarray) -> np.ndarray:
    """Stable province numbering: size desc, then lowest block id asc.

    Handles sparse ids: absorption leaves dead component numbers behind,
    so the walk is over the PRESENT ids, not range(max+1).
    """
    present = sorted(int(c) for c in np.unique(comp))
    sizes = np.bincount(comp, minlength=int(comp.max()) + 1)
    first_block: dict[int, int] = {}
    for b in range(comp.size):
        first_block.setdefault(int(comp[b]), b)
    order = sorted(present, key=lambda c: (-sizes[c], first_block[c]))
    remap = {c: k for k, c in enumerate(order)}
    out = np.empty_like(comp)
    for b in range(comp.size):
        out[b] = remap[int(comp[b])]
    return out


def _classify_block(stats: dict, gates: dict[str, bool],
                    crater_top: bool) -> str:
    """Ordered, documented block decision -- no per-block randomness.

    The order encodes geological dominance: polar cold traps and mare
    plains are unambiguous; impact basins need the record; orogenic belts
    need plates AND rough ground; basins need water and lows; the
    cryo/hydrothermal districts need their overlap processes; the
    primordial/regolith fallbacks close the chain. Blocks classify on
    their OWN statistics (a mare blob is a mare blob even when the
    province around it averages it away); the province then takes the
    MAJORITY kind of its blocks -- robust against Voronoi geometry.
    """
    if (gates["cold"] and stats["lat"] >= _POLAR_LAT_DEG
            and stats["ice_frac"] > 0.02):
        return "polar-volatiles"
    if stats["mare_frac"] >= 0.35 and gates["volcanic"]:
        return "volcanic-plains"
    if crater_top and gates["impact_heavy"] and stats["mare_frac"] < 0.35:
        return "impact-basin"
    if gates["plate"] and stats["rough_frac"] >= 0.25:
        return "orogenic-belt"
    if gates["water"] and stats["mean_z"] <= -0.25:
        return "evaporite-basin" if gates["evaporite"] else "sedimentary-basin"
    if gates["plate"]:
        return "stable-shield"
    if (gates["hydrothermal"] and 0.15 <= stats["mare_frac"] < 0.35
            and stats["mean_z"] < 0.0):
        return "hydrothermal-district"
    if gates["volcanic"] and stats["mean_z"] >= 0.5:
        return "volcanic-province"
    if gates["icy"]:
        return "cryo-hydrated-plains"
    if (gates["anorthositic"] or gates["primordial"]) and stats["mean_z"] >= 0.0:
        return "primordial-highlands"
    if gates["impact_heavy"]:
        return "impact-basin"  # saturated record outside the top quartile
    return "regolith-mantle"


def _majority_kind(kinds: list[str]) -> str:
    """Mode of the block kinds; ties break by the archetype order."""
    counts: dict[str, int] = {}
    for k in kinds:
        counts[k] = counts.get(k, 0) + 1
    return max(counts, key=lambda k: (counts[k], -_ARCHETYPE_ORDER.index(k)))


def _crater_block_density(craters, width: int, height: int,
                          block_of_cell: np.ndarray, bx: int, by: int,
                          cell_counts: np.ndarray) -> np.ndarray:
    """Craters per grid cell, aggregated per block (the shared population)."""
    dens = np.zeros(bx * by, dtype=np.float64)
    if not craters or not cell_counts.size:
        return dens
    for lat_rad, lon_rad, _d_km in craters:
        x = int((lon_rad + math.pi) / (2.0 * math.pi) * width)
        y = int((math.pi / 2.0 - lat_rad) / math.pi * height)
        x = min(width - 1, max(0, x))
        y = min(height - 1, max(0, y))
        dens[block_of_cell[x, y]] += 1.0
    per_block = dens / np.maximum(cell_counts, 1.0)
    return per_block


def partition_provinces(
    planet: PlanetFacts,
    history: GeologicalHistory,
    *,
    heights_km: np.ndarray,
    mare: np.ndarray,
    terrain_classes: np.ndarray,
    episode_seed: int,
    craters: tuple = (),
) -> ProvinceMap:
    """Partition the EXISTING surface grid into causal provinces.

    Inputs are the arrays ``WorldState`` already carries (heights, mare
    mask, terrain classes, the shared crater list) -- the surface is NOT
    regenerated and no surface stream is consumed; the seeded part draws
    from ``geo:<planet_id>:provinces`` of the EPISODE seed. The result is a
    pure value: nothing in the world is mutated.

    Refuses, loudly, on a body with no solid surface (the sim.get_surface
    contract): a gas giant's atmosphere is not a province grid.
    """
    if not planet.landable or not history.accessible_surface:
        raise ValueError(
            f"{planet.name}: no solid surface ({planet.body_class}) -- "
            "a province partition is impossible (TZ section 17)"
        )
    if history.planet_id != planet.id:
        raise ValueError(
            f"history is for {history.planet_id!r}, not {planet.id!r}"
        )
    width, height = heights_km.shape
    if mare.shape != (width, height) or terrain_classes.shape != (width, height):
        raise ValueError("surface arrays must share one (W, H) shape")

    bx, by = _block_dims(width, height)
    n_blocks = bx * by
    xb = (np.arange(width) * bx) // width
    yb = (np.arange(height) * by) // height
    block_of_cell = xb[:, None] * by + yb[None, :]
    cells_per_block = np.bincount(block_of_cell.ravel(), minlength=n_blocks)
    row_counts = np.bincount(yb, minlength=by)

    flat = block_of_cell.ravel()
    mare_frac = np.bincount(flat, weights=mare.ravel().astype(np.float64),
                            minlength=n_blocks) / cells_per_block
    heights_mean = np.bincount(flat, weights=heights_km.ravel().astype(np.float64),
                               minlength=n_blocks) / cells_per_block
    ice_mask = (terrain_classes == TERRAIN_ICE).ravel()
    ice_frac = np.bincount(flat, weights=ice_mask.astype(np.float64),
                           minlength=n_blocks) / cells_per_block
    rough_mask = ((terrain_classes == TERRAIN_ROCKS)
                  | (terrain_classes == TERRAIN_CLIFF)).ravel()
    rough_frac = np.bincount(flat, weights=rough_mask.astype(np.float64),
                             minlength=n_blocks) / cells_per_block
    row_lat = np.abs(90.0 - (np.arange(height) + 0.5) / height * 180.0)
    block_lat = (np.bincount(yb, weights=row_lat, minlength=by)
                 / np.maximum(row_counts, 1))
    lat_of_block = np.zeros(n_blocks)
    lat_of_block.reshape(bx, by)[:] = block_lat[np.newaxis, :]
    crater_dens = _crater_block_density(craters, width, height,
                                        block_of_cell, bx, by,
                                        cells_per_block)

    global_mean = float(heights_km.mean())
    global_std = max(1e-9, float(heights_km.std()))
    block_z = (heights_mean - global_mean) / global_std

    gates = _gates(planet, history)
    rng = generator(stream_seed(int(episode_seed),
                                f"geo:{planet.id}:provinces"))

    # Block-level classification (each block on its OWN statistics).
    dens_cut = float(np.quantile(crater_dens, 0.75))
    block_kinds = [
        _classify_block(
            {
                "mare_frac": float(mare_frac[b]),
                "ice_frac": float(ice_frac[b]),
                "rough_frac": float(rough_frac[b]),
                "mean_z": float(block_z[b]),
                "lat": float(lat_of_block[b]),
                "crater_dens": float(crater_dens[b]),
            },
            gates,
            crater_top=(float(crater_dens[b]) >= dens_cut and dens_cut > 0.0),
        )
        for b in range(n_blocks)
    ]

    # Provinces = connected regions of one block kind, then cleanup: absorb
    # speckle below the floor size, cap the count, split uniform bodies up
    # to the province floor, renumber stably. The province count is not a
    # knob -- it FOLLOWS the geology (a plate-active body's chains and
    # basins give more components; a global-plains body splits spatially).
    comp = _block_components(bx, by, block_kinds)
    comp = _absorb_and_cap(comp, bx, by, max(2, n_blocks // 24),
                           _MAX_PROVINCES)
    comp = _split_for_floor(comp, bx, by, rng, _MIN_PROVINCES)
    comp = _renumber(comp)

    # Province-level aggregation: majority of block kinds + mean drivers.
    realized = history.processes()
    n_comp = int(comp.max()) + 1
    provinces: list[ProvinceModel] = []
    for k in range(n_comp):
        sel = np.nonzero(comp == k)[0]
        if sel.size == 0:  # impossible by construction; guarded anyway
            continue
        kind = _majority_kind([block_kinds[b] for b in sel])
        stats = {
            "mare_frac": float(mare_frac[sel].mean()),
            "ice_frac": float(ice_frac[sel].mean()),
            "rough_frac": float(rough_frac[sel].mean()),
            "mean_z": float(block_z[sel].mean()),
            "crater_dens": float(crater_dens[sel].mean()),
        }
        arch = _ARCHETYPES[kind]
        processes = tuple(p for p in arch.processes if p in realized)
        ensemble = _ensemble(arch, planet.chemistry, rng)
        provinces.append(ProvinceModel(
            pid=k,
            kind=kind,
            crust_type=arch.crust_type,
            processes=processes,
            rocks=ensemble,
            deposit_classes=arch.deposit_classes,
            note=(
                f"{arch.description}; drivers: mare={stats['mare_frac']:.2f}, "
                f"z={stats['mean_z']:+.2f}, ice={stats['ice_frac']:.2f}, "
                f"rough={stats['rough_frac']:.2f}, "
                f"craters/cell={stats['crater_dens']:.4f}"
            ),
        ))

    # Grid: every cell -> its block's province (int16, a true partition).
    grid = comp[block_of_cell].astype(np.int16)
    return ProvinceMap(
        planet_id=planet.id,
        provinces=tuple(provinces),
        grid=grid,
        block_shape=(bx, by),
    )


__all__ = [
    "FACT_APPROXIMATED",
    "FACT_DERIVED",
    "FACT_EXISTS",
    "FACT_UNKNOWN",
    "HISTORY_FACT_REGISTRY",
    "PROCESS_TIME_SCALES",
    "Episode",
    "GeologicalHistory",
    "ProvinceMap",
    "ProvinceModel",
    "geological_history",
    "partition_provinces",
    "province_oxide_report",
]
