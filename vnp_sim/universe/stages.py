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
class StageEnergy:
    """B-4 (TZ-CORE-1-VARIANT-B §10 п.1, cycle 7 2026-12-37/38): the
    stage's OWN local power sources (the Э-3-E pattern at the stage
    scale).

    The R2 architecture (night 16) keeps the 10-4 bus components on the
    HULL -- which IS the bus stage: the ship's farm/PMAD/fission ledger
    ride the bus stage's own fields (the genome's panels_m2/bus_kw/
    reactor_blocks). This record exists ONLY for the NON-BUS stages that
    carry their own local hardware: a boost stage with its own panel
    wing, a cruise stage with its own fission blocks. All fields default
    zero -- a pre-B-4 pickle reads the class defaults and the stage
    burns off the ship bus exactly as it always did (the 3-R pattern,
    zero migration, byte-identical).

    `panels_m2` -- the stage's own solar wing at the exact area (the
    10-4 exact-area precedent; the assembly already paid its mass);
    `reactor_blocks` -- discrete SP-100-class units booked into the
    stage (the ship-level 3-E discipline; the stage's own ledger --
    its operating hours bank alongside the ship's, one book per stage);
    `bus_kw` -- the LOCAL PMAD section rating: it caps only what the
    stage's own sources deliver to the stage (the ship bus is a
    SEPARATE feed and never routes through a stage's local section).
    A stage's local sources NEVER feed another stage: without the
    explicit cross_feed hardware (§4) there is no routing -- the
    doctrine "the manifold is explicit equipment".
    """

    panels_m2: float = 0.0
    reactor_blocks: int = 0
    bus_kw: float = 0.0

    @property
    def has_source(self) -> bool:
        """Whether the stage books any local source at all."""
        return bool(self.panels_m2) or bool(self.reactor_blocks)


# B-4 (§10 п.1): the sentinel for "no local sources" -- the class default
# every pre-slice pickle reads through the getattr-3-R path.
STAGE_ENERGY_NONE = StageEnergy()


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
    # B-1 / V-17 (TZ-CORE-1-VARIANT-B §5.1, TZ-PHYSICAL-ENGINEERING-REALISM
    # §9.2, cycle 2 2026-12-29): the stage's propellant SUBSTANCES --
    # design-side keys into components.REAGENTS. The primary default
    # "storable" IS the historical water-like model (the degenerate case:
    # every existing design, every pickle, every uniform stack stays
    # byte-identical). A chemical stage carries TWO tanks -- the second
    # slot ("propellant_kind_2" + "propellant_cap_2_kg", the oxidizer at
    # the catalog O/F 6:1) stays EMPTY until the B-3 chemistry slice
    # populates it; the LIVE per-stage stocks arrive with B-2. 3-R: an old
    # pickle reads the class defaults below, no migration, no invented age.
    propellant_kind: str = "storable"
    propellant_kind_2: str = ""
    propellant_cap_2_kg: float = 0.0
    # B-2 (TZ-CORE-1-VARIANT-B §1.1/§5.2, cycle 3 2026-12-31): the stage's
    # LIVE propellant stock -- the tank the stage OWNS (variant A kept one
    # ship-level pool; variant B makes the burn debits per-tank). Fresh
    # spawns are filled bus-first by ReproductionMixin.spawn_ship (the
    # documented fill order); a pre-B-2 pickle carries NO instance
    # attribute and the ship-level lazy migration seeds the books ONCE on
    # the first tank read -- the pool maps to the BUS tank, every other
    # stage reads 0.0 ("no invented stock", the spec's own migration
    # policy; the sum is preserved bit-exactly). Uniform ships never grow
    # stage structs, so their pool IS the one implicit bus tank -- every
    # legacy number stays byte-identical.
    propellant_kg: float = 0.0
    # B-3 / V-11 (TZ-CORE-1-VARIANT-B §5.3, cycle 4 2026-12-35): the LIVE
    # stock of the stage's SECOND slot (the oxidizer of a LOX/LH2 chemical
    # stage, O/F 6.0 per the RS-25 catalog row). 3-R: a pre-B-3 pickle
    # reads the class default 0.0 and the ship-level lazy migration
    # REDISTRIBUTES an existing one-slot stock into the pair by the O/F on
    # the first tank read (the sum preserved bit-exactly, "no invented
    # stock"); single-slot stages never touch the field.
    propellant_2_kg: float = 0.0
    # B-4 (TZ-CORE-1-VARIANT-B §10 п.1, cycle 7 2026-12-37/38): the
    # stage's OWN local power sources. None = the pre-B-4 default (no
    # local hardware, the stage burns off the ship bus -- the exact
    # legacy path); the accessor `stage_energy()` resolves the 3-R lazy
    # default so a pre-slice pickle never migrates, it just reads.
    energy: StageEnergy | None = None
    # B-8 (TZ-CORE-1-VARIANT-B §12 п.1, cycle 9, night 38 2026-12-38): the
    # stage's OWN bench seal verdict (a STATE, not a design -- the leak is
    # FOUND by the birth bench, the blind mutation ladder never invents
    # defects, Э9; the design fingerprint does not rotate). None = the
    # pre-B-8 default the old pickle reads through the class attribute:
    # "never benched per-stage" -- the stage FOLLOWS THE SHIP SCALAR (the
    # aggregate verdict is its book; no migration, no invented verdict).
    # A NUMBER 0.0 is "benched, clean" -- the honest distinction the
    # observability keys on. The birth bench writes every stage's own
    # verdict onto its struct; the ship scalar `tank_leak_frac` keeps the
    # aggregate-max semantics (menus/telemetry stay uniform-compatible).
    leak_frac: float | None = None
    # B-9 (TZ-CORE-1-VARIANT-B §13 п.1, cycle 9, night 38 2026-12-38): the
    # stage's OWN wing degradation books. None = the class default every
    # pre-B-9 pickle reads through the class attribute: the stage has no
    # own book -- its wing (if any) follows the ONE ship-level
    # panel_dose/panel_health book (the exact pre-B-4/pre-B-9 behavior,
    # byte-identical; no migration, NO INVENTED AGE). A NUMBER = the stage
    # keeps its own dose/health pair, aged by the same flux factor and
    # the same curve (PANEL_EOL_LOSS/PANEL_DOSE_SCALE_YEARS -- no new
    # constant), written only by _age_ship_panels (the aging driver) and
    # repair_panels (the full-farm overhaul resets them). The BUS stage
    # never books its own (R2: the hull's farm IS the ship's book).
    panel_dose: float | None = None
    panel_health: float | None = None
    # B-10 (TZ-CORE-1-VARIANT-B §14 п.1, cycle 10, night 39 2026-12-23): the
    # stage's OWN local reactor-block OPERATING-HOUR ledger (the registered
    # §13 п.6 remainder -- "the same mechanics as the ship 3-R ledger").
    # None = the class default every pre-B-10 pickle reads through the
    # class attribute: the stage keeps NO book -- its booked blocks are
    # FRESH (factor 1.0 in stage_local_supply_w, no invented age, no
    # migration). The FIRST bank materializes [0.0] * reactor_blocks and
    # accrues into it (reactor_bank_seconds semantics: alive entries only,
    # a dead block rests). Threshold/rating are the ONE ship-level source
    # (propulsion.py REACTOR_RATED_S / REACTOR_FAIL_FRACTION -- the same
    # SP-100-class hardware, a second table is forbidden). The BUS stage
    # never books its own (R2: the hull's blocks ARE the ship ledger).
    reactor_s: list[float] | None = None
    # Block indices whose REACTOR_BLOCK_FAILED event was emitted already
    # (the once-emission book, the modules_announced pattern).
    reactor_announced: set[int] = field(default_factory=set)

    def stage_energy(self) -> StageEnergy:
        """B-4: the stage's local power record (3-R lazy, never raises)."""
        e = self.energy
        return e if e is not None else STAGE_ENERGY_NONE

    def stage_leak_frac(self) -> float | None:
        """B-8 (TZ-CORE-1-VARIANT-B §12 п.1): the stage's own bench seal
        verdict -- None | number, read lazily (a pre-slice pickle reads the
        class default None and follows the ship scalar; never migrates)."""
        return self.leak_frac

    def stage_panel_health(self, ship_health: float) -> float:
        """B-9 (TZ-CORE-1-VARIANT-B §13 п.1/п.3): the health the stage's
        OWN wing delivers at -- its own book when it carries one, else the
        ONE ship-level book (the None-sentinel fallback; never raises)."""
        h = self.panel_health
        return float(h) if h is not None else float(ship_health)

    def stage_reactor_bank(self, seconds: float) -> list[int]:
        """B-10 (TZ-CORE-1-VARIANT-B §14 п.1/п.2): bank operating seconds
        into every ALIVE local block; return the LOCAL indices that crossed
        the hard-failure threshold during THIS bank.

        The None sentinel with booked blocks MATERIALIZES the ledger
        [0.0] * reactor_blocks on the first bank (fresh blocks start from
        zeros -- no invented age). A dead block banks nothing -- it does
        not operate. Pure bookkeeping: NO RNG draws, the caller owns the
        event emission. The empty/absent ledger banks nothing (a stage
        without local blocks never grows a book).
        """
        booked = self.stage_energy().reactor_blocks
        if booked <= 0 or seconds <= 0.0:
            return []
        ledger = self.reactor_s
        if ledger is None or len(ledger) != booked:
            # the 3-R lazy materialization: fresh blocks, zeros
            ledger = [0.0] * booked
            self.reactor_s = ledger
        from vnp_sim.universe.propulsion import (
            REACTOR_FAIL_FRACTION,
            REACTOR_RATED_S,
        )

        thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
        crossed: list[int] = []
        for i, s in enumerate(ledger):
            if s >= thr:
                continue
            ns = s + float(seconds)
            ledger[i] = ns
            if ns >= thr:
                crossed.append(i)
        return crossed

    def stage_reactor_alive(self) -> int:
        """B-10 (§14 п.3): live local blocks below the hard-fail threshold.

        No book (None) = every booked block is fresh and alive -- the exact
        pre-B-10 factor-1.0 arithmetic (never raises)."""
        booked = self.stage_energy().reactor_blocks
        if booked <= 0:
            return 0
        ledger = self.reactor_s
        if ledger is None:
            return booked
        from vnp_sim.universe.propulsion import (
            REACTOR_FAIL_FRACTION,
            REACTOR_RATED_S,
        )

        thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
        return sum(1 for s in ledger if s < thr)

    @property
    def stage_reactor_hours(self) -> float:
        """B-10 (§14 п.5): operating hours of the MOST-WORN local block
        (0.0 = no blocks / no book -- the honest fresh reading)."""
        ledger = self.reactor_s
        return (max(ledger) / 3600.0) if ledger else 0.0

    @property
    def stage_reactor_failed(self) -> int:
        """B-10 (§14 п.5): local blocks past the hard-fail point (0 when
        the stage keeps no book -- fresh blocks never read as failed)."""
        ledger = self.reactor_s
        if not ledger:
            return 0
        from vnp_sim.universe.propulsion import (
            REACTOR_FAIL_FRACTION,
            REACTOR_RATED_S,
        )

        thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
        return sum(1 for s in ledger if s >= thr)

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

# Slice 7 (§6.6 п.1): the sentinel for the NOT-clean-alloy mass of the
# composition (the mechanism share + the tank's feed/insulation share +
# the bus remainder). It books as the UNTYPED mixed slot -- the
# conservative pre-slice path (crust dilution included); never a
# catalog material, so it can never collide with one.
STAGE_MIXED = "mixed"


def stage_effective_leak(struct: StageStructure, ship_leak_frac: float) -> float:
    """B-8 (TZ-CORE-1-VARIANT-B §12 п.2/п.4, night 38): the stage's CURRENT
    leak fraction -- its OWN bench verdict when the struct carries a
    number, else the ship scalar.

    One rule, three consumers (the debit, the reseal plan, the refit
    price): a None stage was benched pre-B-8 in the AGGREGATE -- its tank
    seal reads whatever the ship scalar says (the "None follows the
    scalar" doctrine; no invented verdict, no invented cleanliness).
    """
    own = struct.leak_frac
    return float(own) if own is not None else float(ship_leak_frac)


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
    # B-1 / V-17 seam (cycle 2 2026-12-29): the per-stage propellant
    # SUBSTANCES. Read via getattr: no Genome carries the field yet (the
    # design-channel wiring is the B-2/B-5 slices), so every live design
    # takes the DEGENERATE path below -- the f_j * T attribution verbatim,
    # byte-identical (the sphere identity makes it exact; the uniform-Ti/
    # 900 t pin 47572.1590909091 holds). The moment a genome declares a
    # non-storable kind the shells are priced PER TANK on the reagent's
    # real density and storage pressure (components.REAGENTS) -- the
    # honest V-17 cryo/xenon shells. (The sphere identity breaks across
    # substances: shell % is scale-invariant per reagent but NOT equal
    # across reagents -- LH2 ~9.3% vs storable ~5.3% of the propellant
    # at Ti -- so the per-tank path is the only honest pricing.)
    kinds = tuple(
        (getattr(genome, "stage_tank_kinds", ()) or ()) or ()
    )[:n]
    per_tank = any(k and k != "storable" for k in kinds)
    # B-3 / V-11 (cycle 4 2026-12-35): a declared LH2 stage on a CHEMICAL
    # family carries the SECOND (oxidizer) slot at the RS-25 catalog O/F
    # 6:1 -- the engine's own propellant row ("RS-25 vacuum (LOX/LH2)")
    # forces the pair; the fuel slot keeps 1/7 and the LOX slot 6/7 of
    # the stage's declared share (the pinned test_reagent_tanks invariant
    # sum). No genome declares kinds yet (the design-channel wiring is
    # B-5), so every live stack keeps the degenerate single-slot path.
    _kinds = tuple(
        kinds[j] if j < len(kinds) and kinds[j] else "storable"
        for j in range(n)
    )
    chem_pair = tuple(
        _kinds[j] == "LH2" and families[j] == "chemical"
        for j in range(n)
    )
    if not per_tank:
        shells = tuple(f * tank_total_kg for f in fracs)
    else:
        from vnp_sim.engineering.components import REAGENTS

        _shells = []
        for j, f in enumerate(fracs):
            share = f * float(genome.fuel_cap_kg)
            if chem_pair[j]:
                # the pair prices BOTH tanks at their own reagent rows
                # (LH2 71 kg/m3 @ 0.25 MPa + LOX 1141 @ 0.25 -- V-17).
                from vnp_sim.universe.propulsion import (
                    CHEM_STAGE_O_F,
                )  # the catalog O/F (6.0)

                fuel_cap = share / (1.0 + CHEM_STAGE_O_F)
                _shells.append(
                    tank_component(
                        f"stage-tank-{j}-fuel",
                        fuel_cap,
                        REAGENTS["LH2"].storage_pressure_mpa,
                        material(mat_name),
                        reagent="LH2",
                    ).mass_kg
                    + tank_component(
                        f"stage-tank-{j}-ox",
                        share - fuel_cap,
                        REAGENTS["LOX"].storage_pressure_mpa,
                        material(mat_name),
                        reagent="LOX",
                    ).mass_kg
                )
            else:
                _shells.append(
                    tank_component(
                        f"stage-tank-{j}",
                        share,
                        REAGENTS[_kinds[j]].storage_pressure_mpa,
                        material(mat_name),
                        reagent=_kinds[j],
                    ).mass_kg
                )
        shells = tuple(_shells)
    clusters = tuple(
        engines_n * float(ENGINE_MODULE_KG.get(fam, 18_000.0)) for fam in families
    )
    weights = tuple(s + c for s, c in zip(shells, clusters, strict=True))
    total_w = sum(weights)

    def _struct(
        fam: str,
        mass: float,
        shell: float,
        frac: float,
        kind: str = "storable",
        pair: bool = False,
        power: tuple[float, int, float] | None = None,
    ) -> StageStructure:
        share = frac * float(genome.fuel_cap_kg)
        if pair:
            from vnp_sim.universe.propulsion import CHEM_STAGE_O_F

            fuel_cap = share / (1.0 + CHEM_STAGE_O_F)
            _pair_rec = StageEnergy(*power) if power is not None else None
            _pair_dose = 0.0 if (_pair_rec and float(_pair_rec.panels_m2) > 0.0) else None
            return StageStructure(
                family=fam,
                dry_kg=mass,
                tank_shell_kg=shell,
                propellant_cap_kg=fuel_cap,
                engines_n=engines_n,
                propellant_kind=kind,
                propellant_kind_2="LOX",
                propellant_cap_2_kg=share - fuel_cap,
                energy=_pair_rec,
                # B-9: the pair stage's own wing books seed the same way
                # (a chemical booster may carry its own wing).
                panel_dose=_pair_dose,
                panel_health=(1.0 if _pair_dose is not None else None),
            )
        energy_rec = (
            StageEnergy(*power) if power is not None else None
        )
        # B-9 (§13 п.1/п.2): a stage born with its OWN wing starts its own
        # degradation books at zero -- a genuinely NEW wing (no invented
        # age: 0.0/1.0 is the honest birth state, exactly what the ship's
        # own books read at spawn). Wingless stages (and every pre-B-9
        # pickle) keep None = "follow the ship's one book" (the sentinel).
        own_dose = None
        own_health = None
        if energy_rec is not None and float(energy_rec.panels_m2) > 0.0:
            own_dose = 0.0
            own_health = 1.0
        return StageStructure(
            family=fam,
            dry_kg=mass,
            tank_shell_kg=shell,
            propellant_cap_kg=share,
            engines_n=engines_n,
            propellant_kind=kind,
            energy=energy_rec,
            panel_dose=own_dose,
            panel_health=own_health,
        )

    _pairs = tuple(chem_pair[j] for j in range(n)) if per_tank else (False,) * n

    # B-4 (§10 п.2): the per-stage LOCAL power hardware joins the stage's
    # WEIGHT before the bus remainder R settles -- a stage that carries
    # its own wing/blocks/local-bus PAYS their mass into its own dry
    # share (the same source tables the ship-level assembly pays:
    # SOLAR_KG_PER_M2 / REACTOR_BLOCK_KG / BUS_KG_PER_KW). Pure function
    # of the genome, zero RNG; empty stage_power = the weights stay the
    # exact pre-B-4 numbers (byte-identical, the empty-tuples pattern).
    _power = tuple(
        getattr(genome, "stage_power", ()) or ()
    )[:n]
    if _power:
        from vnp_sim.engineering.probe import (
            BUS_KG_PER_KW,
            REACTOR_BLOCK_KG,
            SOLAR_KG_PER_M2,
        )

        _pw = []
        for j, w in enumerate(weights):
            if j < len(_power) and (j < n - 1):  # the bus stage books nothing local
                area, blocks, pbus = _power[j]
                w += (
                    float(area) * SOLAR_KG_PER_M2
                    + int(blocks) * REACTOR_BLOCK_KG
                    + float(pbus) * BUS_KG_PER_KW
                )
            _pw.append(w)
        weights = tuple(_pw)
        total_w = sum(weights)

    # B-7 (TZ-CORE-1-VARIANT-B §11 п.1/п.3, cycle 9 2026-12-38): the
    # cross_feed manifold's mass joins the stage weights the SAME way --
    # one helper = one source (probe.py prints the SAME numbers into the
    # p-crossfeed blueprint component; here they settle into the stages
    # BEFORE the bus remainder R). Segments charge their DONOR stage (the
    # line feeding stage j's tank upward rides it); the pump charges the
    # BUS stage (R2: the bus stage IS the hull -- bus-powered hardware
    # rides it). getattr 3-R: a pre-B-7 genome reads False -> no charge,
    # the weights stay the exact pre-B-7 numbers (byte-identical).
    if getattr(genome, "cross_feed", False) and n >= 2:
        from vnp_sim.engineering.components import crossfeed_kit

        _cf_caps = tuple(f * float(genome.fuel_cap_kg) for f in fracs)
        _cf_segs, _cf_pump = crossfeed_kit(
            families,
            engines_n,
            tuple(_kinds),
            _cf_caps,
            material(mat_name),
            float(getattr(genome, "bus_kw", 0.0) or 0.0),
        )
        _w = list(weights)
        for _j, _seg in enumerate(_cf_segs):
            _w[_j] += _seg  # the donor stage carries its own run of pipe
        _w[n - 1] += _cf_pump  # the pump rides the bus stage (the hull)
        weights = tuple(_w)
        total_w = sum(weights)

    if total_w > 0.0 and dry_kg - total_w >= 0.0:
        # The honest decomposition: stages pay their tank shells and their
        # clusters, the bus stage carries the hull + bus components + rovers
        # remainder (R >= 0), the sum equals dry_kg exactly by construction.
        remainder = dry_kg - total_w
        _power_recs = tuple(
            (_power[j] if j < len(_power) else None)
            for j in range(n)
        ) if _power else (None,) * n
        structs = [
            _struct(fam, w, s, f, k, p, pw)
            for fam, w, s, f, k, p, pw in zip(
                families, weights, shells, fracs, _kinds, _pairs,
                _power_recs, strict=True,
            )
        ]
        structs[-1] = replace(structs[-1], dry_kg=structs[-1].dry_kg + remainder)
        return tuple(structs)
    # R < 0 fallback (out-of-validator genomes): proportional split by the
    # hardware weight -- positive masses, the bus keeps no privileged share,
    # the sum still closes on dry_kg.
    if total_w <= 0.0:
        equal = dry_kg / n
        return tuple(
            _struct(fam, equal, s, f, k, p)
            for fam, s, f, k, p in zip(
                families, shells, fracs, _kinds, _pairs, strict=True
            )
        )
    return tuple(
        _struct(fam, dry_kg * w / total_w, s, f, k, p)
        for fam, w, s, f, k, p in zip(
            families, weights, shells, fracs, _kinds, _pairs, strict=True
        )
    )


def structs_dry_kg(structs: tuple[StageStructure, ...]) -> float:
    """Sum of the attached structures' explicit masses (the invariant view)."""
    return sum(s.dry_kg for s in structs)


def stage_composition(
    struct: StageStructure, genome: Genome | None
) -> dict[str, float]:
    """The stage's per-alloy composition in kg (TZ-STAGE-OBJECTS §6.6 п.1).

    Slice 7 closes TZ-PHYSICS-FIDELITY V-6: a demounted DESIGNED stage
    carries mass with a KNOWN composition, so the recycler credits the
    alloys instead of dumping everything into the untyped scrap pool
    (whose crustal-dilution path returned ~1.2% of a known Ti shell).

    Pure function of the EXISTING books -- zero new stored state (pre-slice
    pickles read it without migration), zero RNG draws:

    - tank shell `t_j` -> the genome's tank material (the CATALOG is the
      one source: tank_component carries material(shell)). The shell's
      FEED share (TANK_FEED_FACTOR = 1.75: insulation, baffles, plumbing
      per the constructor's declaration) is NOT clean alloy -- it books
      as mixed, conservatively (an over-price: the mixed slot rides the
      crust-diluted legacy path).
    - engine cluster `e_j` (engines_n * ENGINE_MODULE_KG[family], the
      §6.1 p.2 formula) -> the FAB_SPECS["drive_module"] MIX the refit
      PAYS to build a module (Ti 45% / SiC 20% / Al 30% / Steel 5%).
      The anti-amplification rule: the recycle credit must mirror the
      build price -- crediting 100% catalog SiC (the hot-section
      declaration, not the module's composition) would mint SiC from
      nothing through the remelt->refit cycle.
    - the bus remainder R (hull + components + rovers) -> mixed: the bus
      never sheds, its remainder is never recycled; crediting the
      catalog's hull aluminium would be a composition claim this slice
      does not need -- conservative = over-priced as mixed.
    - the mechanism share mu = SEPARATION_MECHANISM_FRACTION of the whole
      stage (§6.5 p.2: NOT clean alloy) -> mixed, carved out first so
      the clean parts scale by (1 - mu).

    The sum of the composition == struct.dry_kg EXACTLY by construction:
    (t_j + e_j + R) * (1 - mu) + dry_kg * mu == dry_kg (pinned).

    `genome is None` (a ship outside spawn carrying structs) or a
    non-catalog tank name degrades HONESTLY: the composition is unknown
    -- the caller books the whole mass as mixed (the pre-slice untyped
    path, never an invented mix).
    """
    from vnp_sim.engineering.components import TANK_FEED_FACTOR
    from vnp_sim.engineering.probe import ENGINE_MODULE_KG
    from vnp_sim.engineering.production import FAB_SPECS

    dry_kg = float(struct.dry_kg)
    mu = SEPARATION_MECHANISM_FRACTION
    mixed = dry_kg * mu
    clean_share = 1.0 - mu

    tank_mat = (
        getattr(genome, "tank_material", None)
        if genome is not None
        else None
    )
    if genome is None or tank_mat not in TANK_MATERIALS:
        # Unknown design -> unknown composition: the honest pre-slice view.
        return {STAGE_MIXED: dry_kg}
    if dry_kg <= 0.0:
        return {STAGE_MIXED: 0.0}

    shell = float(struct.tank_shell_kg)
    e_cluster = struct.engines_n * float(
        ENGINE_MODULE_KG.get(struct.family, 18_000.0)
    )
    # The R < 0 fallback class (§6.1 п.5: a blueprint whose catalog hardware
    # outweighs its own dry mass, reachable only via direct Genome paths --
    # build_child's validator refuses it) rescales the clean parts by the
    # SAME proportional rule, so the composition still closes on dry_kg
    # exactly (the §6.1 п.5 pattern mirrored, never a negative share).
    scale = dry_kg / (shell + e_cluster) if shell + e_cluster > dry_kg else 1.0
    shell *= scale
    e_cluster *= scale

    comp: dict[str, float] = {}
    # Tank shell: the clean wall is the hoop-stress shell share of the
    # component's mass (the feed factor covers insulation/baffles/feeds).
    comp[tank_mat] = shell * clean_share / TANK_FEED_FACTOR
    mixed += shell * clean_share * (1.0 - 1.0 / TANK_FEED_FACTOR)

    # Engine cluster: the module mix the fleet's own industry pays.
    for mat, frac in FAB_SPECS["drive_module"]["mix"].items():
        comp[mat] = comp.get(mat, 0.0) + e_cluster * clean_share * float(frac)

    # The bus remainder (>= 0 only on the bus stage; the bus never sheds).
    rest = dry_kg - shell - e_cluster
    if rest > 0.0:
        mixed += rest * clean_share

    comp[STAGE_MIXED] = comp.get(STAGE_MIXED, 0.0) + mixed
    return comp
