"""Stage structures: the stage as an explicit engineering object (TZ-STAGE-OBJECTS
slices 2-3, program stage 3, owner-agreed architecture R2 2026-12-16).

Until slice 2 a stage existed only as a SHARE: the runtime stack carried
families/hour-blocks (Э3/Э4) and the structure divided `dry_kg / attached`
equally at shed time -- an abstract mass with no composition. Slice 2 gave
every DESIGNED stage its own explicit structural mass, its tank shell and
its propellant share; the sum of the attached stages' masses IS the craft's
dry mass (the mass invariant is pinned per operation).

Slice 3 (§6.2) gave the object ITS RESOURCES: `StageStructure.module_s` is
the per-module hours book of the stage's OWN cluster and the structs tuple
is THE hours book of a DESIGNED ship (each module judged by ITS family's
rating -- the flat book applied the stage-0 family threshold to every
module, the wrong-threshold class the move closed). Uniform ships keep the
flat `Ship.module_s` byte-identically.

The attribution decomposes mass the design ALREADY pays -- no new constants
(the program's rule: every coefficient has a source, §2 п.4):

1. tank shell of stage j:   t_j = f_j * T   where f_j is the stage's
   normalized fuel share and T is the WHOLE tank's shell mass from the
   existing hoop-stress formula (components.tank_component at the genome's
   tank material and the probe's tank pressure). The sphere makes this
   attribution EXACT, not approximate: sigma = p*r/(2t) => t proportional
   to r, shell mass = 4*pi*r^2*t*rho*feed = const(p, rho, sigma, feed)*r^3,
   and r^3 is proportional to the volume, i.e. to the propellant mass.
   So the per-stage shells sum to the whole-tank mass bit-for-bit
   (numerically pinned: Ti-6Al-4V, 900 t -> 47572.1590909091 == the sum
   of the per-frac parts). The design keeps paying ONE tank; this only
   splits the already-paid mass across the stages.
2. engine cluster of stage j: e_j = engines * ENGINE_MODULE_KG[family_j] --
   the same module-mass table the assembly pays (engineering/probe.py;
   ENGINE_MODULE_KG is the catalog `engine_mass_kg` of the reference
   hardware, PROPULSION_REALISM §1-2).
3. the remainder R = dry_kg - sum(t_j + e_j) rides the BUS stage (the LAST
   index -- the landing/ascent stage the birth guarantee reads): hull,
   the 10-4 bus components (farm/PMAD/battery/radiator/computer) and the
   rovers stay on the hull per the agreed architecture (R2 п.1: components
   on the bus; the per-stage component migration is a later slice of this
   TZ).
4. R < 0 (a blueprint whose catalog hardware outweighs its own dry mass --
   the extreme-mutation class that never passes the build validator's
   `nonpositive_mass`) falls back to a proportional split: the bus gets no
   privileged remainder, every stage mass stays positive, the sum still
   equals dry_kg.

Uniform genomes (stage_engines empty) produce NO structures: empty tuple =
the uniform legacy ship, every legacy number stays byte-identical (the
genome's own EMPTY-TUPLES pattern).

Determinism: the attribution is a pure function of the genome -- zero new
RNG draws (witness `d8e097c9…` and golden `ee5fdcf4…` byte-identical by
construction; the seed genome is uniform and the live my_bot fleet builds
uniform children only).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from vnp_sim.universe.genome import TANK_MATERIAL_DEFAULT, TANK_MATERIALS

if TYPE_CHECKING:  # pragma: no cover - typing only
    from vnp_sim.universe.genome import Genome


@dataclass
class StageStructure:
    """One attached stage as a physical object (TZ-STAGE-OBJECTS §2 п.1-п.4).

    `dry_kg` is the stage's explicit structural mass (structure + the bus
    components' share riding the bus stage).

    Slice 3 (§6.2): the stage owns ITS engine-hours book -- `module_s` is
    the per-module thrust-seconds ledger of THIS stage's own cluster
    (len == engines_n), and `modules_announced` holds the LOCAL indexes
    whose ENGINE_MODULE_FAILED event was emitted already (the same event
    bookkeeping pattern as the ship-level set of a uniform ship). For a
    DESIGNED ship the structs tuple is THE hours book (the flat
    `Ship.module_s` stays the one book only on uniform ships); a pre-slice-3
    pickle reads the class defaults (empty ledger) and the ship-level lazy
    migration seeds the books from the legacy flat blocks -- the hours move
    with NO invented age (Ship._stage_ledger). The per-object state enum
    (attached / jettisoned-debris / recycled-to-stock / ...) arrives with
    slice 5 when detached states exist -- until then a shed stage leaves
    the tuple WITH its hours and its finality lives in the
    STAGE_JETTISONED/STAGE_RECYCLED event.
    """

    family: str  # the stage's engine family (== stage_families[j])
    dry_kg: float  # explicit structural mass (t_j + e_j [+ R on the bus])
    tank_shell_kg: float  # t_j = f_j * T (the attribution above)
    propellant_cap_kg: float  # the stage's fuel share f_j * fuel_cap_kg
    engines_n: int  # modules mounted on this stage (the genome's cluster)
    # Slice 3: the stage's OWN engine-hours book (§6.2 п.1). Empty on a
    # pre-slice-3 pickle (the class default) -- the ship migrates lazily.
    module_s: list[float] = field(default_factory=list)
    # Local module indexes whose ENGINE_MODULE_FAILED was emitted already.
    modules_announced: set[int] = field(default_factory=set)
    # Slices 5+6 (§6.5 п.1): the in-tuple state enum. "attached" = fires,
    # ages, demands; "carried" = demounted, riding as PASSIVE mass (never
    # fires -- the bottom of the chain detached without jettison). The
    # terminal states (jettisoned-debris / recycled-to-stock) are EVENTS:
    # the object leaves the tuple, its finality lives in the event (one
    # book -- dead objects are not kept). 3-R: a pre-slice pickle reads
    # the dataclass default "attached" -- legacy stacks stay all-attached.
    state: str = "attached"

    @property
    def mechanism_kg(self) -> float:
        """The separation mechanism's attributed mass (§6.5 п.2).

        A property, NOT a stored field: computed from dry_kg, so pre-slice
        pickles read it without any migration (zero new stored state).
        """
        return SEPARATION_MECHANISM_FRACTION * float(self.dry_kg)


# §6.5 п.2 (R3: Class-B upper bound, conservative): the separation
# mechanism's share of the stage's OWN structural mass. Clamp-band (Marman)
# separation systems hold ~50-100x their own mass; 2% as an upper bound
# covers the clamps + actuators + separation springs. An ATTRIBUTION of
# mass the design already pays (the §6.1 p.1 pattern -- it decomposes, it
# does not add); conservative in that the mechanism is NOT clean
# structural alloy (the per-alloy composition accounts for it in slice 7).
SEPARATION_MECHANISM_FRACTION = 0.02


def stage_structures(genome: Genome) -> tuple[StageStructure, ...]:
    """Attribute the craft's dry mass across its DESIGNED stages.

    Pure function of the genome (deterministic, no RNG). Empty tuple for a
    uniform genome -- including a uniform MULTI-stage stack (the seed flies
    four uniform NTR stages: `is_stage_designed` is False even though
    stage_families() repeats its one family n times) -- the callers keep the
    legacy byte-identical path.
    """
    if not genome.is_stage_designed:
        return ()  # uniform legacy (any stage count): the abstract share stays
    families = genome.stage_families()
    n = len(families)
    if n <= 1:
        return ()  # defensive: a "designed" single-stage stack is uniform
    fracs = genome.stage_fractions()

    # The whole-tank shell mass from the EXISTING hoop-stress formula (one
    # constant = one place: the pressure lives in probe.py, the materials in
    # the genome catalog; both are imported, never repeated).
    from vnp_sim.engineering.components import material, tank_component
    from vnp_sim.engineering.probe import (
        ENGINE_MODULE_KG,
        PROBE_TANK_PRESSURE_MPA,
    )

    mat_name = (
        genome.tank_material
        if genome.tank_material in TANK_MATERIALS
        else TANK_MATERIAL_DEFAULT
    )
    tank_total_kg = tank_component(
        "stage-attribution",
        float(genome.fuel_cap_kg),
        PROBE_TANK_PRESSURE_MPA,
        material(mat_name),
    ).mass_kg

    engines_n = max(1, int(genome.engines))
    dry_kg = float(genome.dry_kg)
    shells = tuple(f * tank_total_kg for f in fracs)
    clusters = tuple(
        engines_n * float(ENGINE_MODULE_KG.get(fam, 18_000.0)) for fam in families
    )
    weights = tuple(s + c for s, c in zip(shells, clusters, strict=True))
    total_w = sum(weights)

    def _struct(fam: str, mass: float, shell: float, frac: float) -> StageStructure:
        return StageStructure(
            family=fam,
            dry_kg=mass,
            tank_shell_kg=shell,
            propellant_cap_kg=frac * float(genome.fuel_cap_kg),
            engines_n=engines_n,
        )

    if total_w > 0.0 and dry_kg - total_w >= 0.0:
        # The honest decomposition: stages pay their tank shells and their
        # clusters, the bus stage carries the hull + bus components + rovers
        # remainder (R >= 0), the sum equals dry_kg exactly by construction.
        remainder = dry_kg - total_w
        structs = [
            _struct(fam, w, s, f)
            for fam, w, s, f in zip(families, weights, shells, fracs, strict=True)
        ]
        structs[-1] = replace(structs[-1], dry_kg=structs[-1].dry_kg + remainder)
        return tuple(structs)
    # R < 0 fallback (out-of-validator genomes): proportional split by the
    # hardware weight -- positive masses, the bus keeps no privileged share,
    # the sum still closes on dry_kg.
    if total_w <= 0.0:
        equal = dry_kg / n
        return tuple(
            _struct(fam, equal, s, f)
            for fam, s, f in zip(families, shells, fracs, strict=True)
        )
    return tuple(
        _struct(fam, dry_kg * w / total_w, s, f)
        for fam, w, s, f in zip(families, weights, shells, fracs, strict=True)
    )


def structs_dry_kg(structs: tuple[StageStructure, ...]) -> float:
    """Sum of the attached structures' explicit masses (the invariant view)."""
    return sum(s.dry_kg for s in structs)
