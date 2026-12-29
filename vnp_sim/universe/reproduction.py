"""Reproduction of the VON fleet: births, genomes, genealogy (P3-T3).

phase_plan_1_3.md P3-T3 (approved 2026-12-08): the birth/genome zone of the
sim.py monolith moved VERBATIM into this ReproductionMixin that SimState
inherits (move-don't-rewrite, golden-slice digest must be bit-identical):

- spawn_ship: the one true constructor of a probe. EVO-V1: the genome
  defines the vehicle (a >=100 t tonnage machine; the seed genome is the
  reference probe build); PHYS stage 10: the mounted engine cluster comes
  from the genome; PHYS stage 11/12: a bench-tested module starts with the
  hours its acceptance fire measured, the seeded hours go to the FIRST
  module of the batch (an honest batch is not uniformly defective);
- spawn_bot_ship: a first-generation autonomous probe at the Sol anchor;
- lineage_view: the full family tree of the run (viewer genealogy, I-8-safe
  -- live telemetry for the living, terminal records for the dead);
- apply_design: the firewall of inheritance (I-1: bots propose, the world
  decides) -- clamps a bot-proposed child blueprint into legal, buildable
  bounds capped by the earned technology level.

Move seams (the ONLY deviations from verbatim):
- START_FUEL_KG and SHIP_COLORS moved here from sim.py with their historical
  comments: spawn is their only consumer, and sim.py re-imports them so the
  historical import surface (tests read START_FUEL_KG from
  ``vnp_sim.universe.sim``) is unchanged;
- MAX_SHIPS stays in sim.py (scripts/capture_scenarios.py patches it at
  runtime) and is read through the late module binding _sim.MAX_SHIPS;
- ENGINES stays in sim.py as the historical roster COPY (``dict(ENGINE_
  ROSTER)``) and is read through _sim.ENGINES -- apply_design must referee
  against the same dict object it always did;
- the bot RNG seed and the DeterministicRng import stay lazy exactly where
  they were (universe.bots imports engineering -- a top-level import here
  would widen the import graph).

Pure fleet bookkeeping: no wall clocks (I-5); every random draw goes through
registry streams (I-3); no protocol change (PROTOCOL_VERSION stable).
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.universe.genome import (
    BUS_KW_MAX,
    BUS_KW_MIN,
    DRY_MAX,
    DRY_MIN,
    PANELS_M2_MAX,
    PANELS_M2_MIN,
    REACTOR_BLOCKS_MAX,
    STAGES_MAX,
    STAGES_MIN,
    TANK_MATERIAL_DEFAULT,
    TANK_MATERIALS,
    TRAIT_KEYS,
    Genome,
    tech_level,
)
from vnp_sim.universe.propulsion import (
    ENGINE_CLUSTER_MAX,
    engine,
    family_legal_kinds,
    normalize_fuel_fracs,
)
from vnp_sim.universe.stages import stage_structures

if TYPE_CHECKING:  # hints only: a runtime sim import here would be a cycle
    from vnp_sim.universe.sim import Ship

# --- fleet spawn constants (moved verbatim from sim.py, P3-T3) --------------
# N54 (V-19 re-derivation, dated): the FIRST GENERATION launches with
# FULL TANKS. The legacy "~3/4 fueled" (0.75 x cap = 675 t of the seed's
# 900 t) was a cheap-form-era tuning fraction that the honest V-19 book
# made physically non-viable: the earth landing alone prices 446,624.4 kg
# (the ignition form from the 935 t stack), the return ascent 422,483.3
# kg -- the land-mine-return bootstrap program needs 869.1 t > 675 t, the
# cheapest menu hop plus its mission leg exceeds it too, and the E-probe
# (scripts/n54_e_probe.py, pin (m) of canon 23.4) measured the honest
# DEADLOCK: 19 years, ZERO proposals, zero refusals, the bots never even
# try (scripts/n54_endowment_probe.py: 0.90 still stalls; at 1.00 the
# fleet boots, mines, refines and hops within the acceptance horizon
# with only the honest operational refusals). The doctrine (§23.5, the
# owner's "old numbers do not survive if physically wrong"): the
# founding population's endowment is a physical scene parameter -- the
# builder fills the tanks. The six anchors rotate with the same dated
# differential class as the N51 kernel rotation.
START_FUEL_KG = round(Genome.seed_genome().fuel_cap_kg)

SHIP_COLORS = (
    "#4fc3f7", "#ffb74d", "#81c784", "#f06292", "#9575cd",
    "#4db6ac", "#fff176", "#ff8a65",
)


class ReproductionMixin:
    """Births, genomes and genealogy methods of SimState."""

    def spawn_ship(
        self,
        ship_id: str,
        star_id: str,
        planet_id: str,
        *,
        is_bot: bool,
        bot_class: Any = None,
        gen: int = 1,
        fuel_kg: float = START_FUEL_KG,
        genome: Genome | None = None,
        parent_id: str = "",
        engine_s: float = 0.0,
        engine_s_stages: list[float] | None = None,
        fill_kind: str | None = None,
    ) -> Ship:
        if ship_id in self.ships:
            raise ValueError(f"duplicate ship id: {ship_id}")
        if _sim.MAX_SHIPS is not None and len(self.ships) >= _sim.MAX_SHIPS:
            raise RuntimeError("fleet limit reached")
        ship = _sim.Ship(
            id=ship_id,
            is_bot=is_bot,
            star_id=star_id,
            planet_id=planet_id,
            color=SHIP_COLORS[self._spawn_counter % len(SHIP_COLORS)],
            gen=gen,
        )
        # EVO-V1: the genome defines the vehicle (2026-12-04: a >=100 t
        # tonnage machine; the seed genome is the reference probe build).
        ship.genome = (genome or Genome.seed_genome()).clamp_to_tech(tech_level(self))
        ship.engine_name = ship.genome.engine_name
        ship.stages = ship.genome.stages
        ship.dry_kg = ship.genome.dry_kg
        ship.rover_slots = ship.genome.rover_count
        ship.fuel_cap_kg = ship.genome.fuel_cap_kg
        ship.hold_cap_kg = ship.genome.hold_cap_kg
        # PHYS stage 10: the mounted cluster comes from the genome too.
        ship.engines = max(1, min(ENGINE_CLUSTER_MAX, int(ship.genome.engines)))
        ship.fuel_kg = min(ship.fuel_cap_kg, max(0.0, fuel_kg))
        # Э9 (PHASE 3-S): the spawn station's orbital radius -- the flux
        # context of a SAIL stage's thrust (inverse square; other families
        # ignore it). Kept up to date at every arrival (fleet._arrive).
        try:
            ship.planet_a_au = float(self.planet(planet_id).a_au)
        except KeyError:
            ship.planet_a_au = 1.0
        # Э4: a fresh ship is fully attached (the runtime stack length starts
        # at the born stage count; jettison_stage/recycle_stage are the only
        # writers of `stages_attached`).
        ship.stages_attached = ship.stages
        # Э3 (TZ-MULTISTAGE-TECH §3.1): the per-stage stack truth mirrors the
        # genome. Uniform genomes: () -- every legacy path stays bit-identical.
        # Designed: stage j's family; the module-hour ledger is CONTIGUOUS
        # BLOCKS of `engines` modules per stage (stage j's block starts at
        # j*engines), each stage's first module seeded with its own bench
        # acceptance hours (Э5: every stage passes ITS family's bench).
        if ship.genome.is_stage_designed:
            ship.stage_families = ship.genome.stage_families()
            # TZ-STAGE-OBJECTS slice 2: the stage's EXPLICIT structure rides
            # with the family truth -- per-stage tank shell by fuel share,
            # engine cluster by the catalog masses, the hull remainder on the
            # bus stage. Pure function of the genome (no RNG). Uniform ships
            # (and this else-branch) keep the legacy abstract share untouched.
            ship.stage_structs = stage_structures(ship.genome)
            # TZ-STAGE-OBJECTS slice 3 (§6.2 п.5): the hours book lives IN
            # the stage objects -- ONE book. Stage j's FIRST module keeps
            # its Э5 bench acceptance hours (its own family's bench), the
            # exact legacy seeding, per object. The flat list is NOT
            # written for designed ships (uniform keeps it flat below).
            wears = engine_s_stages or []
            for j, st in enumerate(ship.stage_structs):
                w = float(wears[j]) if j < len(wears) else 0.0
                st.module_s = [0.0] * max(1, int(st.engines_n))
                if w > 0.0:
                    st.module_s[0] = w
                st.modules_announced = set()
            ship.module_s = []
            # B-2 (TZ-CORE-1-VARIANT-B §5.2): the spawn load is DISTRIBUTED
            # across the stage tanks at birth -- the fill policy (bus first,
            # the auxiliaries in ascending order, each tank capped at its
            # own design share). The bus-first order is the birth guarantee:
            # a child's LANDING ticket (Q1, the bus stage) is covered by the
            # bus tank BEFORE any auxiliary takes its share -- a newborn
            # that cannot land its own endowment was refused at the
            # child_stranded gate with the bus-cap term it can actually
            # honor. Uniform ships never enter (the pool is the one tank).
            # B-5b (§9 п.9): a KINDED birth fills ONLY the bus-kind tanks --
            # the endowment enters the tanks built for its substance, every
            # other-kind auxiliary starts empty (its plumbing is the
            # cross-feed class, B-4; the blueprint's endowment never leaks
            # across substances).
            ship.fill_stage_tanks(ship.fuel_kg, fill_kind)
        else:
            ship.stage_families = ()
            # PHYS stage 11: a bench-tested module starts with the hours its
            # acceptance fire measured (0.0 for a clean bench). PHYS stage 12:
            # the bench samples ONE unit of the batch -- the seeded hours go to
            # the first module, the rest start pristine (an honest batch is not
            # uniformly defective).
            bench_s = max(0.0, float(engine_s))
            ship.module_s = [bench_s] + [0.0] * (max(1, ship.engines) - 1)
        ship.modules_announced = set()
        # PHASE 3-R (TZ-SIM-DEEPENING §13): every booked reactor block starts
        # pristine -- the genome landed AFTER the Ship constructor ran, so the
        # ledger is sized here (the same reason module_s is rebuilt above).
        ship.reactor_s = [0.0] * max(
            0, int(getattr(ship.genome, "reactor_blocks", 0) or 0)
        )
        ship.reactor_announced = set()
        self._spawn_counter += 1
        if bot_class is not None:
            ship.bot_class = bot_class
            gen_rng = generator(stream_seed(self.seed, f"bot:{ship_id}"))
            from vnp_sim.universe.bots import DeterministicRng

            try:
                ship.bot = bot_class(
                    ship_id=ship_id,
                    intel=self.intel,
                    rng=DeterministicRng(gen_rng),
                    genome=ship.genome.copy(),
                )
            except TypeError:
                # Pre-EVO bot: still valid, it just cannot see its own genome.
                ship.bot = bot_class(
                    ship_id=ship_id,
                    intel=self.intel,
                    rng=DeterministicRng(gen_rng),
                )
        self.ships[ship_id] = ship
        # Э1 (TZ-MULTISTAGE-TECH §5.2): the birth feeds the historical
        # high-water marks -- the deepest generation EVER born and the star
        # the fleet now occupies. Monotone; the technology gate reads the
        # registry, so its credit survives the carriers' deaths.
        self.note_generation(gen)
        self.note_star_reached(star_id)
        # PHASE 6 (observability.py): a probe spawned ON a planet has mapped
        # its home world's deposits (fog-conditional event; gate-closed this
        # is bookkeeping only). GEO-5: the spawned ship records the home
        # world in its own knowledge map.
        self._mark_surveyed(planet_id, ship)
        # Lineage registry (viewer genealogy): record the birth BEFORE the
        # SHIP_SPAWNED event so the tree is never missing a shipped id.
        self.births[ship_id] = {
            "parent": parent_id,
            "gen": gen,
            "tick": self.tick,
            "engine": ship.engine_name,
            "stages": ship.stages,
            "dry_kg": ship.dry_kg,
            "fuel_cap_kg": ship.fuel_cap_kg,
            "star_id": star_id,
            "planet_id": planet_id,
            "is_bot": is_bot,
        }
        self._emit(
            "SHIP_SPAWNED", ship_id=ship_id, star_id=star_id, planet_id=planet_id, gen=gen
        )
        return ship

    def spawn_bot_ship(self, bot_class: Any, ship_id: str | None = None) -> Ship:
        """A first-generation autonomous probe at the Sol anchor."""
        if _sim.MAX_SHIPS is not None and len(self.ships) >= _sim.MAX_SHIPS:
            self._emit("SPAWN_BOT_FAILED", reason="fleet_limit")
            raise RuntimeError("fleet limit reached")
        # M1 (night 23): the id derives from the EVER-GROWN registry, not
        # the living count -- a dead bot freed its number, a respawn REUSED
        # it and silently overwrote the dead probe's birth record (the
        # family tree the lineage view must keep). Built children
        # ("<parent>-cN") never collide with the bare probe-NN pattern.
        n = 0
        for sid in self.births:
            if sid.startswith("probe-"):
                tail = sid[len("probe-"):]
                if tail.isdigit():
                    n = max(n, int(tail))
        sid = ship_id or f"probe-{n + 1:02d}"
        while sid in self.births or sid in self.deaths:
            n += 1
            sid = f"probe-{n + 1:02d}"
        anchor_star = "sol"
        anchor_planet = self.best_planet_of(anchor_star).id
        return self.spawn_ship(
            sid, anchor_star, anchor_planet, is_bot=True, bot_class=bot_class
        )

    def lineage_view(self) -> list[dict[str, Any]]:
        """The full family tree of the run (viewer-only data, I-8-safe).

        Every probe ever spawned/built: parent link ("" = first generation),
        birth tick, terminal record for the dead, and LIVE telemetry for the
        living (state, route, ETA) so the viewer's summary can answer "who
        flies where" without a second protocol message.
        """
        children_of: dict[str, list[str]] = {}
        for sid, b in self.births.items():
            children_of.setdefault(b["parent"], []).append(sid)
        out: list[dict[str, Any]] = []
        for sid, b in self.births.items():
            ship = self.ships.get(sid)
            death = self.deaths.get(sid)
            kids = sorted(children_of.get(sid, []))
            if ship is not None:
                live = {
                    "alive": True,
                    "state": ship.state,
                    "star_id": ship.star_id,
                    "planet_id": ship.planet_id,
                    "target_planet_id": ship.target_planet_id,
                    "depart_tick": ship.depart_tick if ship.state == "TRANSIT" else 0,
                    "arrival_tick": ship.arrival_tick if ship.state == "TRANSIT" else 0,
                    "fuel_kg": round(ship.fuel_kg, 1),
                    "hold_kg": round(ship.hold_kg, 1),
                    "visited_stars_n": len(ship.visited_stars),
                    "engine_worn": ship.engine_worn_out,
                    # PHYS stage 12 (§15): the tech passport shows the honest
                    # per-module drive state and the tank condition.
                    "modules_ok": ship.alive_module_count(),
                    "modules_mounted": max(1, ship.engines),
                    "tank_leak_pct": round(ship.tank_leak_frac * 100.0, 1),
                    "bus_wear": round(ship.bus_wear, 4),
                    "panel_health": round(ship.panel_health, 4),
                    "engine_hours": round(ship.engine_hours, 2),
                    # TZ-SIM-DEEPENING §21 p.4 (night 40): the LIVE stranded
                    # vigil -- additive keys ONLY while the episode lasts
                    # (the legacy lineage rows stay byte-identical). The
                    # deadline is the SIM's own constant (the client formats
                    # it, never recomputes -- I-8); the lazy import breaks
                    # the sim cycle the same way fleet.py's _sim seam does.
                    **(
                        {
                            "stranded_since_tick": ship.stranded_tick,
                            "stranded_deadline_tick": (
                                ship.stranded_tick
                                + _sim.STRAND_GRACE_TICKS
                            ),
                        }
                        if getattr(ship, "stranded_tick", None) is not None
                        else {}
                    ),
                }
            else:
                live = {
                    "alive": False,
                    "state": death["state"] if death else "",
                    "star_id": death["star_id"] if death else b["star_id"],
                    "planet_id": death["planet_id"] if death else b["planet_id"],
                    "target_planet_id": "",
                    "depart_tick": 0,
                    "arrival_tick": 0,
                    "fuel_kg": 0.0,
                    "hold_kg": 0.0,
                    "visited_stars_n": None,
                    "engine_worn": False,
                    "modules_ok": 0,
                    "modules_mounted": None,
                    "tank_leak_pct": None,
                    "bus_wear": 1.0,
                    "panel_health": None,
                    "engine_hours": None,
                }
            out.append(
                {
                    "id": sid,
                    "parent": b["parent"],
                    "gen": b["gen"],
                    "born_tick": b["tick"],
                    "engine": b["engine"],
                    "stages": b["stages"],
                    "dry_kg": b["dry_kg"],
                    "fuel_cap_kg": b["fuel_cap_kg"],
                    "birth_star_id": b["star_id"],
                    "is_bot": b["is_bot"],
                    "children": kids,
                    "death_tick": death["tick"] if death else None,
                    "death_cause": death["cause"] if death else None,
                    **live,
                }
            )
        return out

    def apply_design(self, ship: Ship, design: dict[str, Any]) -> Genome:
        """Clamp a bot-proposed child blueprint into legal, buildable bounds."""
        g = ship.genome
        tech = tech_level(self)
        name = str(design.get("engine", g.engine_name))
        # N31-C (C3-2): a CRAFT drive (mission_drive=False, the rover's
        # Pewee) must never surface as a probe's primary -- the V-12
        # registration's own wording, previously enforced on the mutation
        # ladders (genome.py) but NOT on this design channel (the audit
        # probe built a probe with ntp-pewee as primary AND as a stage).
        if (
            name not in _sim.ENGINES
            or engine(name).tier > tech
            or not engine(name).mission_drive
        ):
            name = g.engine_name  # unbuildable drive: keep the parent's
        try:
            stages = int(design.get("stages", g.stages))
        except (TypeError, ValueError):
            stages = g.stages
        # Night 23 (totality guard): the band the final genome enforces is
        # applied HERE too -- a PROVIDED stage_engines list with garbage
        # stages (<=0) indexed an empty range and crashed on fams[0] (only
        # the dispatch containment caught it); >STAGES_MAX produced a tuple
        # whose length disagreed with the parsed count. Every legal legacy
        # value sits inside the band bit-identically.
        stages = max(STAGES_MIN, min(STAGES_MAX, stages))
        try:
            dry = float(design.get("dry_kg", g.dry_kg))
        except (TypeError, ValueError):
            dry = g.dry_kg
        try:
            fuel_frac = float(design.get("fuel_frac", g.fuel_frac))
        except (TypeError, ValueError):
            fuel_frac = g.fuel_frac
        try:
            hold_frac = float(design.get("hold_frac", g.hold_frac))
        except (TypeError, ValueError):
            hold_frac = g.hold_frac
        traits = dict(g.traits)
        raw_traits = design.get("traits")
        if isinstance(raw_traits, dict):
            for k in TRAIT_KEYS:
                if k in raw_traits:
                    try:
                        traits[k] = min(1.0, max(0.0, float(raw_traits[k])))
                    except (TypeError, ValueError):
                        pass
        try:
            rover_count = int(design.get("rover_count", g.rover_count))
        except (TypeError, ValueError):
            rover_count = g.rover_count
        try:
            # PHYS stage 10: the cluster count is a design field too. It is
            # pure CONSTRUCTION (more identical modules, no new physics), so
            # it is not gated by the technology tier -- only by the hull
            # budget, which the validator referees.
            engines = int(design.get("engines", g.engines))
        except (TypeError, ValueError):
            engines = g.engines

        # --- Э3 (TZ-MULTISTAGE-TECH §3.1/§3.4.2): the per-stage fields ------
        # `stage_engines` opts a design INTO the multi-family stack: one
        # family per stage (length clamped to the stage count), every family
        # checked against the SAME legality rule as the primary (catalog
        # member with tier <= tech); an illegal family clamps to the
        # parent's family at that stage (the same discipline, per stage).
        # Omission (night 23, the contract this block always declared): the
        # stage fields follow the COMPONENT discipline below -- an omitted
        # `stage_engines` (absent, not a list/tuple, or an empty one)
        # INHERITS the parent's stage design, and a provided stack with an
        # omitted `stage_fuel_frac` inherits the parent's fuel shares. A
        # designed stack cannot map 1:1 onto a changed stage count, so the
        # inheritance resizes the way mutate() does (grow with the bus/last
        # entry, trim the tail) and renormalizes the shares; stage 0 stays
        # the primary (the invariant). A UNIFORM parent carries EMPTY tuples
        # -- its children stay uniform and the shares degrade to equal, so
        # the legacy path is bit-identical.
        stage_fams: tuple[str, ...] = ()
        stage_fracs: tuple[float, ...] = ()
        proposed = design.get("stage_engines")
        if isinstance(proposed, (list, tuple)) and len(proposed) > 0:
            parent_fams = g.stage_families()
            fams: list[str] = []
            for j in range(stages):
                fam = None
                raw_fam = proposed[j] if j < len(proposed) else None
                if isinstance(raw_fam, str):
                    fam = raw_fam
                    if (
                        fam not in _sim.ENGINES
                        or engine(fam).tier > tech
                        or not engine(fam).mission_drive  # N31-C (C3-2)
                    ):
                        fam = None  # unbuildable stage drive: keep the parent's
                fams.append(fam or parent_fams[min(j, len(parent_fams) - 1)])
            fams[0] = name  # the primary invariant: stage 0 == engine_name
            stage_fams = tuple(fams)
            raw_fracs = design.get("stage_fuel_frac")
            if isinstance(raw_fracs, (list, tuple)) and len(raw_fracs) > 0:
                vals: list[float] = []
                for j in range(stages):
                    try:
                        vals.append(float(raw_fracs[j]) if j < len(raw_fracs) else vals[-1])
                    except (TypeError, ValueError):
                        vals.append(1.0 / stages)
                stage_fracs = normalize_fuel_fracs(vals)
            elif g.stage_fuel_frac:
                # Provided stack, omitted shares: the parent's shares carry
                # over (the component discipline), resized to the stage
                # count this block just built the families for and
                # renormalized; a uniform parent's empty shares keep () --
                # equal shares downstream, exactly today's default.
                inherited = list(g.stage_fuel_frac)
                while len(inherited) < stages:
                    inherited.append(inherited[-1])
                stage_fracs = normalize_fuel_fracs(inherited[:stages])
        elif g.is_stage_designed:
            # Omitted stack: the parent's stage design carries over. The
            # resize target is the clamp the genome itself enforces below,
            # so a garbage `stages` proposal still yields a VALID designed
            # stack (len == stages; the provided path above shares only the
            # raw count, as it always has).
            n_stages = max(STAGES_MIN, min(STAGES_MAX, stages))
            fams = list(g.stage_engines)
            while len(fams) < n_stages:
                fams.append(fams[-1])
            fams = fams[:n_stages]
            fams[0] = name  # the primary invariant: stage 0 == engine_name
            stage_fams = tuple(fams)
            if g.stage_fuel_frac:
                inherited = list(g.stage_fuel_frac)
                while len(inherited) < n_stages:
                    inherited.append(inherited[-1])
                stage_fracs = normalize_fuel_fracs(inherited[:n_stages])

        # --- B-5 (TZ-CORE-1-VARIANT-B §9 п.3, cycle 6 2026-12-37): the
        # per-stage propellant SUBSTANCES --------------------------------
        # The design may declare each stage's tank kind (keys into
        # components.REAGENTS). The discipline is the stage fields' own:
        # a PROVIDED list re-validates per stage against the FAMILIES THIS
        # DESIGN JUST BUILT (the catalog's legal set, family_legal_kinds --
        # an LH2 tank feeding an ion stage is a bookkeeping error, not a
        # design; LOX is never a primary kind -- it rides only as the
        # chemical pair's second slot, which the kernel books itself);
        # an illegal entry keeps the PARENT's kind at that stage; an
        # omitted/empty field INHERITS the parent's kinds, resized exactly
        # like the families (grow: the last declared kind pads the new
        # landing-end stages; trim: the tail cuts). Kinds ride DESIGNED
        # stacks only: a uniform outcome (empty stage_fams) clamps to () --
        # the substance-blind legacy path, byte-identical.
        # B-1 (canon §21.4, 2026-12-49): NEW DESIGNS REQUIRE A SUBSTANCE --
        # the SILENT "storable" resolution for a designed stage whose
        # proposal declared no kind and whose parent carries none is the
        # auto-substitution the owner banned (TZ-LOX-LH2 §9 п.1/п.3). The
        # refusal lives at the BIRTH (economy.build_child's
        # design_requires_substance gate, reading the proposal vs the
        # parent's kinds): an explicit "storable" is honored (a deliberate
        # legacy choice), the uniform outcome and the inherited designed
        # lineage are untouched.
        stage_kinds: tuple[str, ...] = ()
        parent_kinds = list(getattr(g, "stage_tank_kinds", ()) or ())
        raw_kinds = design.get("stage_tank_kinds")
        if isinstance(raw_kinds, (list, tuple)) and len(raw_kinds) > 0:
            provided: list[Any] = list(raw_kinds)
        elif parent_kinds:
            provided = parent_kinds
        else:
            provided = []
        if stage_fams and provided:
            from vnp_sim.engineering.components import REAGENTS

            kinds: list[str] = []
            for j in range(len(stage_fams)):
                legal = family_legal_kinds(stage_fams[j])
                pk = (
                    parent_kinds[j]
                    if j < len(parent_kinds) and parent_kinds[j] in legal
                    else "storable"
                )
                raw = provided[j] if j < len(provided) else None
                cand = raw if isinstance(raw, str) else None
                if cand == "LOX" or cand not in REAGENTS:
                    cand = None  # LOX: the pair's second slot only; never primary
                resolved = cand if cand in legal else pk
                kinds.append(resolved)
            stage_kinds = tuple(kinds)

        # --- B-4 (TZ-CORE-1-VARIANT-B §10 п.2, cycle 7 2026-12-37/38): ---
        # the per-stage LOCAL power records. The provided list may be a
        # list of [panels_m2, reactor_blocks, bus_kw] records (or 3-lists);
        # every field clamps with the SAME bounds as the ship-level
        # component fields; the BUS stage (the LAST index) is FORCED to
        # zeros -- the ship's own farm/bus/reactor ARE its record (the
        # R2 architecture; a nonzero bus record would double-book them).
        # Omission inherits the parent's records, resized exactly like
        # the families (grow: zero records pad; trim: the tail cuts).
        # A uniform outcome clamps to () -- the ship bus feeds everything.
        stage_power: tuple[tuple[float, int, float], ...] = ()
        parent_power = list(getattr(g, "stage_power", ()) or ())
        raw_power = design.get("stage_power")
        if isinstance(raw_power, (list, tuple)) and len(raw_power) > 0:
            provided_p: list[Any] = list(raw_power)
        elif parent_power:
            provided_p = parent_power
        else:
            provided_p = []
        if stage_fams and provided_p:
            # (the bounds constants come from the module-level genome
            # import -- ONE source, the same names the ship-level
            # component fields clamp with)

            def _record(raw) -> tuple[float, int, float]:
                if isinstance(raw, (list, tuple)) and len(raw) == 3:
                    try:
                        p_area = float(raw[0])
                        blocks = int(raw[1])
                        p_bus = float(raw[2])
                    except (TypeError, ValueError):
                        return (0.0, 0, 0.0)
                else:
                    return (0.0, 0, 0.0)
                p_area = max(0.0, min(PANELS_M2_MAX, p_area))
                if 0.0 < p_area < PANELS_M2_MIN:
                    p_area = PANELS_M2_MIN  # below the band: the smallest real wing
                blocks = max(0, min(REACTOR_BLOCKS_MAX, blocks))
                p_bus = max(0.0, min(BUS_KW_MAX, p_bus))
                if 0.0 < p_bus < BUS_KW_MIN:
                    p_bus = BUS_KW_MIN
                return (p_area, blocks, p_bus)

            recs = [
                _record(provided_p[j] if j < len(provided_p) else None)
                for j in range(len(stage_fams))
            ]
            recs[-1] = (0.0, 0, 0.0)  # the bus stage: the ship's own fields ARE it
            stage_power = tuple(recs)

        # --- PHASE 10-4 (TZ-SIM-DEEPENING §3): the component fields --------
        # The bus hardware: the farm area, the PMAD rating and the tank
        # shell material. Omitting a field INHERITS the parent's hardware
        # (the same discipline as the stage fields); the clamp bounds are
        # the demonstrated-hardware bands from genome.py. The legality is
        # refereed down-stream by the assembly validator: an undersized
        # farm refuses (power_deficit -- the LIVE balance), a bus rated
        # above its farm refuses (bus_overrated), and the tank wall is
        # re-verified per material (tank_overpressure). A tank material
        # outside the catalog METALS keeps the parent's shell.
        parent_panels = float(getattr(g, "panels_m2", 0.0) or 0.0)
        panels = parent_panels
        if "panels_m2" in design:
            try:
                panels = float(design.get("panels_m2"))
            except (TypeError, ValueError):
                panels = parent_panels
            panels = max(0.0, min(PANELS_M2_MAX, panels))
            if 0.0 < panels < PANELS_M2_MIN:
                panels = PANELS_M2_MIN  # below the band: the smallest real farm
        parent_bus = float(getattr(g, "bus_kw", 0.0) or 0.0)
        bus = parent_bus
        if "bus_kw" in design:
            try:
                bus = float(design.get("bus_kw"))
            except (TypeError, ValueError):
                bus = parent_bus
            bus = max(0.0, min(BUS_KW_MAX, bus))
            if 0.0 < bus < BUS_KW_MIN:
                bus = BUS_KW_MIN
        parent_tank = str(getattr(g, "tank_material", TANK_MATERIAL_DEFAULT))
        tank_mat = parent_tank
        raw_mat = design.get("tank_material")
        if isinstance(raw_mat, str) and raw_mat in TANK_MATERIALS:
            tank_mat = raw_mat

        # --- PHASE 3-E (TZ-SIM-DEEPENING §11): the reactor blocks ---------
        # A fission block is a DISCRETE unit: the design books a whole
        # number of SP-100-class blocks (100 kWe / 3600 kg each). Omitting
        # the field inherits the parent's hardware (the same discipline as
        # the other component fields); garbage keeps the parent's; the clamp
        # is the demonstrated-hardware band (0 or 1..REACTOR_BLOCKS_MAX).
        parent_reactor = int(getattr(g, "reactor_blocks", 0) or 0)
        reactor = parent_reactor
        if "reactor_blocks" in design:
            try:
                reactor = int(design.get("reactor_blocks"))
            except (TypeError, ValueError):
                reactor = parent_reactor
            reactor = max(0, min(REACTOR_BLOCKS_MAX, reactor))

        # --- B-7 (TZ-CORE-1-VARIANT-B §11, cycle 9 2026-12-38): the -------
        # cross_feed manifold claim. Strict bool: anything that is not a
        # bool keeps the parent's claim (the design-channel discipline --
        # garbage never INVENTS hardware). The claim is NOT clamped here:
        # the birth validator refuses it on any stack with no inter-stage
        # plumbing to certify (cross_feed_unstacked -> design_invalid), so
        # a ghost claim never reaches a hull. Omission inherits the
        # parent's plumbing (a designed crossfeed lineage keeps it).
        parent_cf = bool(getattr(g, "cross_feed", False))
        cf = parent_cf
        raw_cf = design.get("cross_feed")
        if isinstance(raw_cf, bool):
            cf = raw_cf

        # --- N46 (Direction D-1, canon §17.4): the rover complement's ZBO ---
        # cooler blocks. A discrete count of designed 20-K units, the same
        # component discipline as the reactor blocks: omission inherits the
        # parent's hardware, non-coercible garbage keeps the parent's (the
        # design channel never invents from trash), a coercible value
        # clamps to the demonstrated band [0, DRONE_ZBO_MAX] -- the frame
        # budget and the rover's own power book honestly carry one.
        parent_rv_zbo = int(getattr(g, "rover_zbo_coolers", 0) or 0)
        rv_zbo = parent_rv_zbo
        if "rover_zbo_coolers" in design:
            try:
                rv_zbo = int(design.get("rover_zbo_coolers"))
            except (TypeError, ValueError):
                rv_zbo = parent_rv_zbo
            from vnp_sim.engineering.drone import DRONE_ZBO_MAX

            rv_zbo = max(0, min(DRONE_ZBO_MAX, rv_zbo))

        return replace(
            g,
            engine_name=name,
            stages=max(1, min(5, stages)),
            dry_kg=max(DRY_MIN, min(DRY_MAX, dry)),
            rover_count=max(1, min(4, rover_count)),
            fuel_frac=max(0.35, min(1.6, fuel_frac)),
            hold_frac=max(0.35, min(2.0, hold_frac)),
            engines=max(1, min(ENGINE_CLUSTER_MAX, engines)),
            stage_engines=stage_fams,
            stage_fuel_frac=stage_fracs,
            stage_tank_kinds=stage_kinds,
            stage_power=stage_power,
            cross_feed=cf,
            panels_m2=panels,
            bus_kw=bus,
            tank_material=tank_mat,
            reactor_blocks=reactor,
            rover_zbo_coolers=rv_zbo,
            traits=traits,
        ).clamp_to_tech(tech)


# --- late module binding (the namespace seam; see the module docstring) ------
import vnp_sim.universe.sim as _sim  # noqa: E402  (bottom: breaks the cycle)
