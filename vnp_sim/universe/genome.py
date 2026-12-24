"""Probe genomes: inheritable ship design + behaviour, mutated per generation
(EVO-V1, owner directive 2026-12-01).

A von Neumann fleet is only interesting if generation N+1 differs from N. The
v3 build made an exact copy (`build_child` cloned the parent), so the fleet
drifted nowhere. Here every probe carries a GENOME — the blueprints it will
print into its children — and a child is born from a MUTATED copy of it.

Two halves, both heritable and both visible to the pilot bot:

  hardware  engine family, stage count, dry mass, fuel fraction, cargo fraction
  behaviour traits: boldness, drive, patience, curiosity (0..1)

Hardware mutations are bounded by a TECHNOLOGY LEVEL the fleet unlocks as it
spreads (see `tech_level`): a probe cannot imagine a drive its Factories have
never refined. That is what makes "modify offspring within current
technologies" (owner's words) a rule instead of a wish.

Fitness is measured, not assumed: stars reached, systems colonised, hops
flown, propellant still in the tank, generations descended. The fittest genome
is what the next wave of mutation should copy, and it is exported through the
bot API so an external agent can run its own selection on it.

Determinism: mutation draws only from the ship's own Rng stream
(`bot:<ship_id>`), so replays are bit-identical.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from typing import Any

from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    DEFAULT_ENGINE,
    ENGINE_CLUSTER_MAX,
    ENGINES,
    FUEL_CAP_KG,
    HOLD_CAP_KG,
    SAIL_FAMILY,
    SHIP_DRY_KG,
    engine,
    family_legal_kinds,
    normalize_fuel_fracs,
)

# --- Bounds of the design space (class-B: plausible, not optimized) ---
# Owner directive 2026-12-04: a von Neumann probe is a >=100 t DRY machine
# (replicator bay + rover complement + power plant; engineering/probe.py).
STAGES_MIN, STAGES_MAX = 1, 5
# Dry range coherence: the max-hold parent (200 t x hold_frac 2.0 = 400 t of
# stock) must be able to PAY for a max-dry child (dry x 1.25), so the ceiling
# is 400/1.25 = 320 t -- a design no parent could ever feed is not a design.
DRY_MIN, DRY_MAX = 100_000.0, 320_000.0  # kg: >=100 t per directive; buildable
ROVER_MIN, ROVER_MAX = 1, 4  # working rovers aboard (part of the dry mass)
FUEL_FRAC_MIN, FUEL_FRAC_MAX = 0.35, 1.6  # x FUEL_CAP_KG
HOLD_FRAC_MIN, HOLD_FRAC_MAX = 0.35, 2.0  # x HOLD_CAP_KG
# PHYS stage 10 (owner decision 2026-12-07, "A. Clusters"): the genome may
# mount 1..ENGINE_CLUSTER_MAX identical drive modules. Thrust is additive,
# every module is printed and PAID for (engineering/probe.py), so the TWR
# becomes a heritable DESIGN VARIABLE: a mother on a heavy world lays a
# 3-module child that can honestly lift off, a mother on a light world lays
# a lean 1-module tanker. The hull budget closes the mass (a cluster that
# does not fit the dry target is design_invalid -- the validator refuses).
CLUSTER_MIN, CLUSTER_MAX = 1, ENGINE_CLUSTER_MAX
CLUSTER_MUTATION_PROB = 0.22

TRAIT_KEYS = ("boldness", "drive", "patience", "curiosity")
TRAIT_MUTATION_SIGMA = 0.12
HARDWARE_MUTATION_SIGMA = 0.10

# --- PHASE 10-4 (TZ-SIM-DEEPENING §3): the COMPONENT design fields --------
# The design channel proposes the BUS HARDWARE, not just the hull totals:
# the solar farm (area), the PMAD bus (rated routing power) and the tank
# shell class (material). Every default is the EXACT legacy behavior (0.0
# fields = the dry-scaled reference hardware), so every fleet number ever
# produced stays bit-identical (the witness hash pins the streams).
# Formulas were FIXED BEFORE CODE -- docs/TZ-SIM-DEEPENING §3 (2026-12-14).
# Panels: the farm area. Mass 2.2143 kg/m2 is the single source
# (_REF_BUS_KG["solar"] / ARRAY_AREA_REF_M2, engineering/probe.py);
# generation = A x 0.32 x 1361 W x panel_health. Bounds: ISS-class farms
# reach ~2500 m2, NEA Scout flew 86 m2 -- the band is demonstrated
# hardware, not a wish.
PANELS_M2_MIN, PANELS_M2_MAX = 100.0, 2000.0
# Bus: the PMAD rating (kW). Mass = kW x 5.08 -- the conservative fork:
# the kg/kW of the REFERENCE farm itself (1550 kg / 304.9 kW); power
# management is never lighter than its share of generation, so the
# constant over-prices rather than invents optimism. A design that rates
# the bus above its farm is refused (bus_overrated -- the validator).
BUS_KW_MIN, BUS_KW_MAX = 10.0, 1000.0
# Tank class: the shell MATERIAL from the engineering catalog (metals only
# -- pressure vessels are metal; SiC-ceramic is excluded on purpose). The
# hoop-stress sizing in tank_component prices the wall per material: the
# Al shell is heavier than Ti at the same volume (yield 276 vs 880 MPa).
TANK_MATERIAL_DEFAULT = "Ti-6Al-4V"
TANK_MATERIALS: tuple[str, ...] = (
    "Ti-6Al-4V",
    "Al-6061-T6",
    "Steel-304",
)
# Reactor: the fission power BLOCKS a design BOOKS into the bus ledger
# (PHASE 3-E, TZ-SIM-DEEPENING §11 -- formulas FIXED BEFORE CODE). A
# reactor is a DISCRETE unit, not an area: the field counts SP-100-class
# blocks (0 = none -- the legacy craft, bit-identical; 1..REACTOR_BLOCKS_MAX).
# One block = 100 kWe / 3600 kg: the CONSERVATIVE end of the SP-100 mass
# estimate band (2770 kg from the Dean 1985 shield share 790 kg = 28.5% of
# the system, ~3600 kg from the system-definition study, the 1983 program
# requirement was < 3000 kg) -- the sim over-prices the block, never under-
# prices it. Fission power is INDEPENDENT of the solar flux (no 1/r^2, no
# panel_health): the honest all-system electric supply, ground-demonstrated
# hardware class (SP-100 GES reports, 1990s; the NERVA-XE rule of 0.2).
REACTOR_BLOCKS_MAX = 5
REACTOR_BLOCK_KW = 100.0
REACTOR_BLOCK_KG = 3600.0

# --- The technology gate's EXPERIMENTAL track record (PHASE 10 slice 2) ------
# TZ-SIM-DEEPENING §1 / docs/PROPULSION_REALISM.md §5 (single source): a
# design-study drive (catalog TRL < 6) opens only when the fleet's industry
# has PROVEN it can build to spec. One successful world-validated designed
# build = one proven technology experiment (sim.tech_experiments). The
# thresholds are proportionate to how far the study climbs from proven
# engineering: 8 proven builds to attempt the Orion-class study (TRL 3 --
# substantial but engineering-continuous with NTP hardware), 32 = 4x for the
# gas-core fusion study (TRL 2 -- a deeper climb from the same industrial
# base). Milestones alone (stars/generations, kept unchanged) are NECESSARY
# but no longer SUFFICIENT.
TECH_EXP_T3 = 8
TECH_EXP_T4 = 32


@dataclass(frozen=True)
class Genome:
    """Everything inherited by a child probe."""

    engine_name: str = DEFAULT_ENGINE
    stages: int = 1
    dry_kg: float = SHIP_DRY_KG
    rover_count: int = 2
    fuel_frac: float = 1.0
    hold_frac: float = 1.0
    engines: int = 1  # PHYS stage 10: drive modules mounted (cluster)
    traits: dict[str, float] = field(default_factory=dict)
    # --- Э3 (TZ-MULTISTAGE-TECH §3.1): the per-stage design ---------------
    # A DESIGNED multi-family stack carries one drive family (and a fuel
    # share) per stage: `stage_engines[j]` is stage j's family, and
    # `stage_fuel_frac` sums to 1.0. EMPTY TUPLES = the UNIFORM legacy
    # design: every stage flies `engine_name` with equal fuel shares, and
    # every number the fleet ever produced stays bit-identical (the pin
    # tests; the ship facade routes uniform genomes to the legacy physics).
    # Invariant for designed genomes: stage_engines[0] == engine_name (the
    # primary/interstellar family keys the cruise cap and the telemetry),
    # len(stage_engines) == len(stage_fuel_frac) == stages.
    stage_engines: tuple[str, ...] = ()
    stage_fuel_frac: tuple[float, ...] = ()
    # B-5 (TZ-CORE-1-VARIANT-B §9 п.1, cycle 6 2026-12-37): the per-stage
    # propellant SUBSTANCES -- design-side keys into components.REAGENTS
    # (storable/LH2/xenon; LOX rides only as the chemical pair's second
    # slot, booked by the kernel at O/F 6:1). EMPTY TUPLES = the UNIFORM
    # legacy design: every stage flies the water-like class-C "storable"
    # degenerate and every existing number stays byte-identical. The blind
    # mutation ladder never INVENTS kinds (the Э9/10-4 precedent) -- children
    # inherit via replace() unchanged and only the design channel proposes;
    # the mutation/clamp paths only RESIZE/RE-VALIDATE the declared kinds
    # against the (possibly drawn/clamped) families -- a clamp, never a draw.
    # stage_structures() already prices the per-reagent shells and books the
    # chemical LOX pair from this field (B-1/B-3); the field switches that
    # existing path on from the design channel.
    stage_tank_kinds: tuple[str, ...] = ()
    # B-4 (TZ-CORE-1-VARIANT-B §10 п.2, cycle 7 2026-12-37/38): the
    # per-stage LOCAL power hardware -- (panels_m2, reactor_blocks,
    # bus_kw) per stage in stack order. EMPTY TUPLES = the legacy design
    # (no stage carries local sources; the ship bus feeds everything --
    # byte-identical). Design-channel only: the blind mutation ladder
    # never invents hardware (Э9/10-4); mutate/clamp only RESIZE the
    # tuple (tail-pad with zero records); apply_design validates every
    # record with the SAME clamps as the ship-level fields
    # (PANELS_M2_MIN..MAX / REACTOR_BLOCKS_MAX / BUS_KW_MIN..MAX). The
    # BUS stage's record stays (0, 0, 0) -- the ship's own farm/bus/
    # reactor ARE its record (the R2 architecture: the hull IS the bus
    # stage); a nonzero bus record would double-book the ship's own
    # fields, so apply_design clamps it to zeros.
    stage_power: tuple[tuple[float, int, float], ...] = ()
    # B-7 (TZ-CORE-1-VARIANT-B §11, cycle 9 2026-12-38): the EXPLICIT
    # cross_feed manifold (§4) -- inter-stage propellant lines + pump.
    # False (the default) = NO hardware: the stages own their tanks and
    # nothing moves between them (the legacy semantics, byte-identical).
    # Design-channel ONLY (the Э9/10-4 discipline): the blind mutation
    # ladder NEVER invents hardware -- mutate/clamp_to_tech do not touch
    # the field AT ALL, children inherit via replace() unchanged, and
    # only apply_design can set it (a design is the ONLY proven way to
    # certify plumbing); True on a NON-designed genome is refused
    # (no structures -- no manifold to certify). Published/as_dict only
    # when True (legacy dicts stay byte-identical); design_fingerprint
    # rotates when True (plumbing IS a proven configuration).
    cross_feed: bool = False
    # --- PHASE 10-4 (TZ-SIM-DEEPENING §3): the component hardware --------
    # 0.0 / the default material = the LEGACY reference hardware: the farm
    # scales with dry mass (700 m2 x dry/120 t), the bus is unrated and the
    # tank shell is Ti. A DESIGN carries explicit values; the blind
    # mutation ladder never invents hardware (the design-channel discipline,
    # the Э9 sail precedent) -- children inherit the fields unchanged via
    # replace() and only the design channel proposes new ones.
    panels_m2: float = 0.0
    bus_kw: float = 0.0
    tank_material: str = TANK_MATERIAL_DEFAULT
    # PHASE 3-E (TZ-SIM-DEEPENING §11): the REACTOR blocks the design BOOKS
    # into the bus ledger. 0 = the legacy craft (bit-identical everywhere);
    # 1..REACTOR_BLOCKS_MAX SP-100-class blocks (100 kWe / 3600 kg each).
    # A fission block does NOT scale with the solar flux -- the honest
    # all-system supply the Э8 model lacked. Design-channel only (the blind
    # mutation ladder never invents hardware, the Э9/10-4 precedent);
    # pre-3-E pickles read the class default 0.
    reactor_blocks: int = 0
    # N46 (Direction D-1, canon §17.4): the ZBO cooler blocks the design
    # books into the ROVER COMPLEMENT -- 0 = the legacy craft (every number
    # bit-identical, the tank vents passively, canon §15.3); 1..DRONE_ZBO_MAX
    # books the 20-K turbo-Brayton block inside each rover's pinned frame
    # budget (canon §17.3). Design-channel ONLY, the Э9/10-4 discipline: the
    # blind mutation ladder NEVER invents hardware -- mutate() does not
    # touch the field at all, children inherit via replace() unchanged,
    # and only apply_design can set it (a design is the only proven way to
    # certify cryo plumbing). Pre-slice pickles read the class default 0.
    rover_zbo_coolers: int = 0

    # ---------------- derived design ----------------
    @property
    def ue_kms(self) -> float:
        return engine(self.engine_name).ue_kms

    @property
    def is_stage_designed(self) -> bool:
        """True when the genome carries an explicit per-stage design."""
        return bool(self.stage_engines)

    @property
    def is_component_designed(self) -> bool:
        """True when the genome carries explicit BUS/ROVER hardware (10-4/N46).

        A design carries a farm area, a bus rating, a reactor block count,
        a non-default tank material, or (N46) a ZBO cooler block in the
        rover complement. Legacy genomes (and every pickle predating
        PHASE 10-4 / PHASE 3-E / N46) carry the class defaults, so every
        legacy number is bit-identical.
        """
        return (
            bool(self.panels_m2)
            or bool(self.bus_kw)
            or bool(self.reactor_blocks)
            or bool(self.rover_zbo_coolers)
            or self.tank_material != TANK_MATERIAL_DEFAULT
        )

    def stage_families(self) -> tuple[str, ...]:
        """Family of every stage (uniform genomes repeat the primary)."""
        if self.is_stage_designed:
            return tuple(self.stage_engines)
        return (self.engine_name,) * max(1, int(self.stages))

    def stage_fractions(self) -> tuple[float, ...]:
        """Normalized per-stage fuel shares (uniform: equal 1/n shares)."""
        n = max(1, int(self.stages))
        if self.is_stage_designed and len(self.stage_fuel_frac) == n:
            return normalize_fuel_fracs(self.stage_fuel_frac)
        return (1.0 / n,) * n

    def stage_ue_kms_seq(self) -> tuple[float, ...]:
        """Exhaust velocity (km/s) of each stage's family."""
        return tuple(engine(f).ue_kms for f in self.stage_families())

    @property
    def thrust_kn(self) -> float:
        """Cluster thrust: the family thrust times the module count (stage 10).

        The count is the cluster of ONE stage for designed stacks (each stage
        mounts `engines` modules of its own family -- the hull budget pays
        for every module); for uniform stacks it is the whole mounted cluster
        (the legacy semantics, unchanged).
        """
        return engine(self.engine_name).thrust_kn * self.engines

    @property
    def fuel_cap_kg(self) -> float:
        return FUEL_CAP_KG * self.fuel_frac

    @property
    def hold_cap_kg(self) -> float:
        return HOLD_CAP_KG * self.hold_frac

    @property
    def build_cost_kg(self) -> float:
        """Ore price of printing this design: component sum x production loss.

        The Assembly in engineering/probe.py guarantees dry == component sum
        (the hull closes the budget), so dry_kg x BUILD_LOSS_FACTOR IS the
        sum-of-components x loss price; a test pins the two together. It
        replaces the old flat 240 kg that conjured a 500 kg bus + a free
        rover out of nowhere (owner directive 2026-12-04).
        """
        return self.dry_kg * BUILD_LOSS_FACTOR

    @property
    def tier(self) -> int:
        return engine(self.engine_name).tier

    def as_dict(self) -> dict[str, Any]:
        d = {
            "engine": self.engine_name,
            "stages": self.stages,
            "dry_kg": round(self.dry_kg, 1),
            "rover_count": self.rover_count,
            "engines": self.engines,
            "fuel_cap_kg": round(self.fuel_cap_kg, 1),
            "hold_cap_kg": round(self.hold_cap_kg, 1),
            "build_cost_kg": round(self.build_cost_kg, 1),
            # Э9: the sail family has NO exhaust velocity (external photons,
            # no reaction mass) -- a non-finite ue publishes as null (JSON
            # safe; every finite value keeps the exact legacy number).
            "exhaust_velocity_kms": (
                round(self.ue_kms, 1) if math.isfinite(self.ue_kms) else None
            ),
            "thrust_kn": round(self.thrust_kn, 1),
            "tier": self.tier,
            "traits": {k: round(v, 3) for k, v in sorted(self.traits.items())},
        }
        # Э3: the per-stage design is ADDITIVE telemetry -- uniform genomes
        # keep the legacy dict BYTE-identical (the witness hash pins the
        # event payloads), designed genomes publish their stage plan.
        if self.is_stage_designed:
            d["stage_engines"] = list(self.stage_engines)
            d["stage_fuel_frac"] = [round(x, 4) for x in self.stage_fractions()]
            # B-5: the declared substances are part of the designed stack's
            # telemetry (empty kinds = the storable degenerate: no key, the
            # legacy dict stays byte-identical -- the witness pins payloads).
            if self.stage_tank_kinds:
                d["stage_tank_kinds"] = [
                    (k or "storable") for k in self.stage_tank_kinds
                ]
            # B-4: the per-stage local power hardware is additive
            # telemetry the same way (empty = no key, byte-identical).
            if self.stage_power:
                d["stage_power"] = [
                    [round(float(r[0]), 1), int(r[1]), round(float(r[2]), 1)]
                    for r in self.stage_power
                ]
            # B-7: the cross_feed manifold is additive telemetry the same
            # way -- published ONLY when the design carries the hardware.
            if self.cross_feed:
                d["cross_feed"] = True
        # PHASE 10-4: the component hardware is ADDITIVE telemetry the same
        # way -- a legacy genome keeps the dict byte-identical, a designed
        # one publishes the bus hardware it carries.
        if self.is_component_designed:
            if self.panels_m2:
                d["panels_m2"] = round(self.panels_m2, 1)
            if self.bus_kw:
                d["bus_kw"] = round(self.bus_kw, 1)
            if self.tank_material != TANK_MATERIAL_DEFAULT:
                d["tank_material"] = self.tank_material
            if self.reactor_blocks:
                d["reactor_blocks"] = int(self.reactor_blocks)
            # N46 (canon §17.4): the complement's ZBO blocks are additive
            # telemetry the same way -- published ONLY when the design
            # carries them, so every legacy dict stays byte-identical.
            if self.rover_zbo_coolers:
                d["rover_zbo_coolers"] = int(self.rover_zbo_coolers)
        return d

    # ---------------- evolution ----------------
    @staticmethod
    def seed_genome() -> Genome:
        """Generation 1: the reference probe build (engineering/probe.py).

        REALISM (owner directive 2026-12-12): the seed probe flies the
        EXISTING nuclear-thermal family (NERVA quad pods, Isp 889 s
        demonstrated). With ue = 8.72 km/s (not the old pulse 40 km/s) the
        20 km/s class mission and the REPLICATION ECONOMICS honestly cost
        hardware: a DESIGNED four-stage, 260 t dry stack carrying 2.0 fuel
        fractions (900 t) and 1.7 hold fractions (340 t >= the 325 t child
        price) -- staged capacity 21.8 km/s, validated by
        engineering/probe.py (hull closes, delta-v passes). The old
        two-stage 160 t pulse-era blueprint no longer closes under real
        hardware numbers: two NERVA pods cannot lift a loaded mother off the
        heavy Sol worlds AND feed a viable child (the birth guarantee
        refuses the print). The launching civilisation designed accordingly.
        """
        return Genome(
            engine_name=DEFAULT_ENGINE,
            stages=4,
            dry_kg=260_000.0,
            rover_count=2,
            fuel_frac=2.0,
            hold_frac=1.7,
            engines=2,
            traits={
                "boldness": 0.5,
                "drive": 0.5,
                "patience": 0.5,
                "curiosity": 0.5,
            },
        )

    def mutate(self, rng: Any, tech: int) -> Genome:
        """Child genome: jitter hardware, drift traits, maybe change the drive.

        `rng` is the ship's DeterministicRng (stdlib-random-like API), so this
        stays replayable. `tech` caps which engine family is reachable.

        Э3: a DESIGNED parent stays designed -- the primary swap roll below
        drives stage 0 (the invariant stage_engines[0] == engine_name), the
        remaining stages draw their own ±1-tier steps and the fuel shares
        jitter with renormalization. A UNIFORM parent never takes the
        per-stage draws: its children are uniform too, with the exact legacy
        draw order (the witness replays byte-identically).
        """
        name = self.engine_name
        # Engine swap: one tier up or down, bounded by the unlocked level.
        # Э9: the ladder is the MISSION-DRIVE families ONLY -- the solar sail
        # is a design-channel wing (TZ-SIM-DEEPENING §5: "крыло в
        # design-канале"), never a blind mutation draw. Excluding it keeps
        # the historical +-1 tier order of the five mission families exactly
        # as it was (the witness replays byte-identically).
        roll = rng.random()
        if roll < 0.30:
            # V-12 (2026-12-29): mission-drive families ONLY -- a CRAFT row
            # (the rover's Pewee, mission_drive=False) must never surface as
            # a probe's blind draw; the order stays the historical five.
            order = sorted(
                (e for e in ENGINES.values()
                 if e.name != SAIL_FAMILY and e.mission_drive),
                key=lambda e: e.tier,
            )
            idx = next((i for i, e in enumerate(order) if e.name == name), 2)
            step = 1 if rng.random() < 0.6 else -1
            idx = max(0, min(len(order) - 1, idx + step))
            candidate = order[idx]
            if candidate.tier <= tech:
                name = candidate.name

        stages = int(
            max(STAGES_MIN, min(STAGES_MAX, self.stages + (1 if rng.random() < 0.28 else 0)))
        )
        # PHYS stage 10: the cluster count mutates in whole modules (an extra
        # pusher is a whole module, half of one does not exist). The hull
        # budget is the referee: a mutation that does not fit the dry target
        # is refused by the validator (design_invalid) -- that failure mode is
        # the measured cost of an ambitious cluster.
        engines = self.engines
        if rng.random() < CLUSTER_MUTATION_PROB:
            engines += 1 if rng.random() < 0.5 else -1
        engines = int(max(CLUSTER_MIN, min(CLUSTER_MAX, engines)))
        dry = self._jitter(rng, self.dry_kg, HARDWARE_MUTATION_SIGMA, DRY_MIN, DRY_MAX)
        # Rover complement mutates in whole units: a heavier complement is a
        # bigger part of the dry mass (the hull budget closes around it).
        rover_step = -1 if rng.random() < 0.18 else (1 if rng.random() < 0.18 else 0)
        rover_count = int(
            max(ROVER_MIN, min(ROVER_MAX, self.rover_count + rover_step))
        )
        fuel = self._jitter(
            rng, self.fuel_frac, HARDWARE_MUTATION_SIGMA, FUEL_FRAC_MIN, FUEL_FRAC_MAX
        )
        hold = self._jitter(
            rng, self.hold_frac, HARDWARE_MUTATION_SIGMA, HOLD_FRAC_MIN, HOLD_FRAC_MAX
        )
        traits = dict(self.traits)
        for k in TRAIT_KEYS:
            base = float(traits.get(k, 0.5))
            traits[k] = round(
                min(1.0, max(0.0, base + rng.uniform(-TRAIT_MUTATION_SIGMA, TRAIT_MUTATION_SIGMA))),
                4,
            )
        child = replace(self, engine_name=name, stages=stages, dry_kg=dry,
                        rover_count=rover_count, fuel_frac=fuel, hold_frac=hold,
                        engines=engines, traits=traits)
        if not self.is_stage_designed:
            return child
        # --- Э3: the per-stage continuation of a DESIGNED lineage ----------
        families = list(self.stage_engines)
        # The stages roll above may have resized the stack: grow with the
        # bus stage's family (the new stages join the landing end), or trim
        # the tail; the fuel shares re-normalize either way.
        while len(families) < child.stages:
            families.append(families[-1])
        families = families[: child.stages]
        families[0] = child.engine_name  # the primary swap drove stage 0
        # V-12: the stage ladder is the mission families only (see the
        # primary-swap note above) -- the historical five, bit-identical.
        order = sorted(
            (e for e in ENGINES.values()
             if e.name != SAIL_FAMILY and e.mission_drive),
            key=lambda e: e.tier,
        )
        for j in range(1, len(families)):
            if rng.random() < 0.30:
                idx = next((i for i, e in enumerate(order) if e.name == families[j]), 2)
                step = 1 if rng.random() < 0.6 else -1
                idx = max(0, min(len(order) - 1, idx + step))
                candidate = order[idx]
                if candidate.tier <= tech:
                    families[j] = candidate.name
        fracs = list(self.stage_fuel_frac)
        while len(fracs) < child.stages:
            fracs.append(fracs[-1] if fracs else 1.0)
        fracs = fracs[: child.stages]
        for j in range(len(fracs)):
            fracs[j] = max(
                0.02,
                fracs[j] * (1.0 + rng.uniform(-HARDWARE_MUTATION_SIGMA, HARDWARE_MUTATION_SIGMA)),
            )
        # B-5 (§9 п.1/п.2): the declared kinds ride the designed lineage --
        # RESIZED with the families (grow: the new stages join the landing
        # end, padding the last declared kind; trim: the tail cuts, exactly
        # the families' own resize rule) and RE-VALIDATED against the drawn
        # families (an LH2 kind on a stage whose family draw made it
        # electric degrades to the storable surrogate). A clamp, never a
        # draw: the blind ladder never invents substances (Э9); zero new
        # rng streams; empty kinds stay empty -- uniform paths byte-identical.
        kinds = list(self.stage_tank_kinds)
        if kinds:
            while len(kinds) < child.stages:
                kinds.append(kinds[-1])
            kinds = kinds[: child.stages]
            for j, fam in enumerate(families):
                if kinds[j] not in family_legal_kinds(fam):
                    kinds[j] = "storable"
        # B-4 (§10 п.2): the local power records ride the designed lineage
        # -- RESIZED with the stack only (grow: zero records pad the new
        # landing-end stages; trim: the tail cuts; the drawn families
        # never invalidate power hardware). The ladder never invents
        # hardware (Э9): a record exists ONLY if the parent booked it.
        power = list(self.stage_power)
        if power:
            while len(power) < child.stages:
                power.append((0.0, 0, 0.0))
            power = power[: child.stages]
        return replace(
            child,
            stage_engines=tuple(families),
            stage_fuel_frac=normalize_fuel_fracs(fracs),
            stage_tank_kinds=tuple(kinds) if kinds else (),
            stage_power=tuple(power) if power else (),
        )

    def copy(self) -> Genome:
        """A value-identical clone that OWNS its traits dict (17.4 #3).

        The frozen dataclass protects the scalar fields, but the traits dict
        is mutable and must not be shared with a bot or an external holder:
        every hand-off of a genome across the truth boundary goes through
        this (spawn_ship's bot constructor argument).
        """
        return replace(self, traits=dict(self.traits))

    def clamp_to_tech(self, tech: int) -> Genome:
        """Never let a genome claim a drive the fleet cannot build yet.

        ALWAYS returns a fresh instance with a fresh traits dict (spec 17.4
        "no random change of immutable components"): the historical
        pass-through branch returned ``self``, which aliased the mutable
        traits dict between the caller's object, the ship and the bot that
        receives ``genome=ship.genome`` at construction -- a bot writing
        into its own genome object would silently rewrite the sim's truth
        (I-1 firewall). Values are bit-identical either way; only the
        object identity and dict ownership change.

        Э3: the clamp is PER STAGE -- each designed stage claiming a family
        above the earned tier is clamped to the best legal family (the same
        discipline as the primary), and the invariant
        stage_engines[0] == engine_name is re-asserted after the primary
        clamp. Uniform genomes clamp exactly as before.
        """
        if engine(self.engine_name).tier > tech:
            best = max(
                (e for e in ENGINES.values()
                 if e.tier <= tech and e.mission_drive),
                key=lambda e: e.tier,
                default=ENGINES[DEFAULT_ENGINE],
            )
            clamped = replace(self, engine_name=best.name, traits=dict(self.traits))
        else:
            clamped = replace(self, traits=dict(self.traits))
        if not clamped.is_stage_designed:
            return clamped
        best = max(
            (e for e in ENGINES.values()
                 if e.tier <= tech and e.mission_drive),
            key=lambda e: e.tier,
            default=ENGINES[DEFAULT_ENGINE],
        )
        families = list(clamped.stage_engines)
        for j, fam in enumerate(families):
            if engine(fam).tier > tech:
                families[j] = best.name
        families[0] = clamped.engine_name  # re-assert the primary invariant
        # B-5 (§9 п.2): a family the tech clamp REPLACED may burn a different
        # substance than the stage's declared kind -- a stage that was
        # chemical last tier and clamps to an electric family cannot keep an
        # LH2 tank. The kind degrades to the storable surrogate (the
        # always-legal legacy degenerate): a CLAMP, never a draw (the Э9
        # rule); empty kinds stay empty -- uniform paths byte-identical.
        kinds = list(clamped.stage_tank_kinds)
        if kinds:
            for j in range(len(kinds)):
                fam = families[j] if j < len(families) else clamped.engine_name
                if kinds[j] not in family_legal_kinds(fam):
                    kinds[j] = "storable"
        # B-4: the local power records carry through the clamp verbatim
        # (power hardware never contradicts a family; the record tuple
        # is already the child's own -- replace() copies it whole).
        return replace(
            clamped,
            stage_engines=tuple(families),
            stage_tank_kinds=tuple(kinds) if kinds else (),
            stage_power=clamped.stage_power,
            traits=dict(clamped.traits),
        )

    @staticmethod
    def _jitter(rng: Any, value: float, sigma: float, lo: float, hi: float) -> float:
        delta = rng.uniform(-sigma, sigma) * abs(value) if value else rng.uniform(-sigma, sigma)
        return round(min(hi, max(lo, value + delta)), 4)


def design_fingerprint(g: Genome) -> str:
    """Canonical fingerprint of a CLAMPED blueprint (Э2, TZ-MULTISTAGE-TECH §4.2).

    The proven-EXPERIMENT claim is the blueprint itself (the apply_design
    output, BEFORE the replication noise mutates it): the same design dict
    canonizes to the same string, so repeating it is a PRODUCTION RUN of an
    already-proven configuration -- maturity grows, the experiment ledger
    does not. Different hardware claims (any of the fields below) differ.
    Traits are BEHAVIOUR, not hardware -- they are not part of the proven
    configuration and never make a copy novel (a "novelty >= k fields"
    rule would reward meaningless jitter: noise is not knowledge).
    """
    payload = {
        "engine": g.engine_name,
        "stages": int(g.stages),
        "dry_kg": round(g.dry_kg, 1),
        "rover_count": int(g.rover_count),
        "engines": int(g.engines),
        "fuel_frac": round(g.fuel_frac, 4),
        "hold_frac": round(g.hold_frac, 4),
    }
    # Э3: the per-stage plan IS part of the proven configuration -- two
    # stacks with the same totals but different stage families (or fuel
    # splits) are different hardware claims.
    if g.is_stage_designed:
        payload["stage_engines"] = list(g.stage_engines)
        payload["stage_fuel_frac"] = [round(x, 4) for x in g.stage_fractions()]
        # B-5: the substances ARE the hardware claim -- an LH2 stage prices
        # its cryo shells (V-17) and books the LOX pair (O/F 6:1), so the
        # same stack with different kinds is a different proven configuration.
        if g.stage_tank_kinds:
            payload["stage_tank_kinds"] = [
                (k or "storable") for k in g.stage_tank_kinds
            ]
        # B-4: the per-stage local power hardware IS the hardware claim --
        # a stage with its own wing/blocks is a different proven
        # configuration (its mass, its theta, its components differ).
        if g.stage_power:
            payload["stage_power"] = [
                [round(float(r[0]), 1), int(r[1]), round(float(r[2]), 1)]
                for r in g.stage_power
            ]
        # B-7: the cross_feed manifold IS a hardware claim -- a stack that
        # can pump between its stages is a different proven configuration
        # (its mass budget, its components, its reachable menu differ).
        if g.cross_feed:
            payload["cross_feed"] = True
    # PHASE 10-4: the BUS hardware is hardware too -- a different farm,
    # bus rating or tank material is a different proven configuration.
    if g.is_component_designed:
        if g.panels_m2:
            payload["panels_m2"] = round(g.panels_m2, 1)
        if g.bus_kw:
            payload["bus_kw"] = round(g.bus_kw, 1)
        if g.tank_material != TANK_MATERIAL_DEFAULT:
            payload["tank_material"] = g.tank_material
        if g.reactor_blocks:
            payload["reactor_blocks"] = int(g.reactor_blocks)
        # N46 (canon §17.4): the complement's ZBO blocks ARE a hardware
        # claim -- a rover line that cuts its own boil from its own pack is
        # a different proven configuration (the fingerprint rotates for the
        # design that carries it; legacy fingerprints never move).
        if g.rover_zbo_coolers:
            payload["rover_zbo_coolers"] = int(g.rover_zbo_coolers)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _living_milestones(sim: Any) -> tuple[set[str], int]:
    """(stars, generations) of the LIVING population -- what the sim sees now.

    Stars = every star a living ship sits at or flies toward; generations =
    the deepest living gen. This is the POPULATION-NOW metric (Э1,
    TZ-MULTISTAGE-TECH §5): it legitimately shrinks when carriers die or
    leave -- the historical registry (`milestones_high`) is what must not.
    """
    stars: set[str] = set()
    gens = 1
    for ship in sim.ships.values():
        stars.add(ship.star_id)
        if ship.state == "TRANSIT" and ship.depart_planet_id and ship.target_planet_id:
            try:
                stars.add(sim.planet(ship.target_planet_id).star_id)
            except KeyError:
                pass
        gens = max(gens, ship.gen)
    return stars, gens


def fleet_milestones(sim: Any) -> tuple[set[str], int]:
    """(stars, generations) the technology gate reads (Э1, TZ §5.2).

    The HIGH-WATER registry (``sim.milestones_high``) is authoritative when
    present: every star the fleet has EVER reached and the deepest
    generation EVER born -- monotone, survives fleet deaths (the gate can
    only move forward). A sim saved before Э1 (a pickle without the
    attribute) falls back to the LIVING-population scan -- exactly the
    pre-Э1 semantics -- and the registry bootstraps itself from that same
    scan on the first arrival/birth touch (SimState.note_star_reached /
    note_generation), then stays monotone forever.
    """
    hwm = getattr(sim, "milestones_high", None)
    if isinstance(hwm, dict) and "stars" in hwm:
        stars = {str(s) for s in hwm["stars"]}
        gens = max(1, int(hwm.get("generations") or 1))
        return stars, gens
    return _living_milestones(sim)


def tech_level(sim: Any) -> int:
    """Highest engine tier the fleet may build, from what it has actually done.

    REALISM (owner directive 2026-12-12: «зонды обходились существующими
    технологиями пока что»). Baseline is tier 2 = EXISTING TECHNOLOGIES ONLY:
    chemical (TRL 9), electric-ion (TRL 6) and nuclear-thermal (TRL 6) -- the
    families with real built hardware behind them (docs/PROPULSION_REALISM.md).
    Tiers above that are DESIGN STUDIES the fleet must EARN with its own
    industry, never inherit from the catalog: tier 3 (nuclear-pulse, the Orion
    study) requires proven interstellar industry -- a third star reached or a
    lineage deep enough to prove the drive chain -- AND a proven experimental
    track record; tier 4 (fusion) requires multi-system maturity AND a much
    longer proven record. This gate is what keeps "modify the offspring within
    current technologies" a rule instead of a wish.

    PHASE 10 slice 2 (TZ-SIM-DEEPENING §1, honest technology discovery from
    experiments): the milestone (stars/generations) alone no longer unlocks a
    design study. The fleet's industry must also have PROVEN it can build to
    spec -- a successful world-validated designed build (``build_child`` with
    a design blueprint; the EVO-V1 channel RULE bots and chat agents both use)
    counts as one proven technology experiment, ``sim.tech_experiments``. A
    refused blueprint (design_invalid:*) produced no hardware and counts for
    nothing; a plain genome-copy build without a design is a photocopy, not
    an experiment. The TRL linkage is explicit: families with catalog
    TRL >= 6 are existing tech (always inside baseline tier 2); families with
    TRL < 6 (pulse TRL 3, fusion TRL 2) are studies that open ONLY through
    this gate -- docs/PROPULSION_REALISM.md §5 is the single source.

    Э1 (TZ-MULTISTAGE-TECH §5.2): the milestones are HISTORICAL high-water
    marks (`fleet_milestones`) -- a fleet that reached three systems keeps
    that credit when the carriers die; the living spread is published
    separately as population_now (tech_progress), so the names stop lying.
    """
    stars, gens = fleet_milestones(sim)
    # Proven experiments (core physical state; getattr keeps foreign/saved
    # sim objects at 0 = "no proven industry", the honest default).
    exp = int(getattr(sim, "tech_experiments", 0) or 0)
    if len(stars) >= 5 and gens >= 12 and exp >= TECH_EXP_T4:
        return 4
    if (len(stars) >= 3 or gens >= 6) and exp >= TECH_EXP_T3:
        return 3
    return 2


def fitness(ship: Any) -> float:
    """Reproductive + exploratory success, used to pick mutation parents.

    Stars reached dominates: a probe that only duplicates inside Sol is not a
    von Neumann fleet, it is a photocopy machine.
    """
    stars = len(getattr(ship, "visited_stars", {ship.star_id}) or {ship.star_id})
    children = int(getattr(ship, "children", 0))
    hops = int(getattr(ship, "hops", 0))
    fuel_left = float(getattr(ship, "fuel_kg", 0.0))
    gen = int(getattr(ship, "gen", 1))
    # Fuel term scaled to the tonnage tank (2026-12-04): ~9 points at a full
    # 450 t tank, the same weight the old 2 t tank carried at 0.004/kg.
    return (
        10.0 * stars
        + 6.0 * children
        + 1.5 * hops
        + 2.0e-5 * fuel_left
        + 2.0 * gen
    )


def best_genome(sim: Any) -> Genome | None:
    """Genome of the fittest living probe (external agents may select on this)."""
    best: tuple[float, Genome] | None = None
    for ship in sim.ships.values():
        g = getattr(ship, "genome", None)
        if g is None:
            continue
        score = fitness(ship)
        if best is None or score > best[0]:
            best = (score, g)
    return best[1] if best else None


__all__ = [
    "BUS_KW_MAX",
    "BUS_KW_MIN",
    "PANELS_M2_MAX",
    "PANELS_M2_MIN",
    "REACTOR_BLOCKS_MAX",
    "REACTOR_BLOCK_KG",
    "REACTOR_BLOCK_KW",
    "TANK_MATERIALS",
    "TANK_MATERIAL_DEFAULT",
    "TECH_EXP_T3",
    "TECH_EXP_T4",
    "TRAIT_KEYS",
    "Genome",
    "best_genome",
    "design_fingerprint",
    "fitness",
    "fleet_milestones",
    "tech_level",
]
