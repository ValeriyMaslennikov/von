"""GEO-7 (TZ-PLANETARY-GEOLOGY stage 7, night 65): the long integration check.

The stage's completion criterion (TZ section 28): a REPRODUCIBLE end-to-end
experiment exists -- from ARRIVAL, through the geological survey, the
mining, the refining, to the INDUSTRIAL USE of the raw material -- on
SEVEN scenario worlds whose actual conditions differ, and the probes'
decisions differ with them (TZ section 45: every link of the chain --
geology -> observation -> hypothesis -> action -> drill -> map -> deposit
choice -> mining -> depot -> refining -> material -> component ->
reproduction -- plus the LOX/LH2 parcel provenance apart).

What this module owns
---------------------
* The SEVEN scenario bodies of the TZ stage list -- iron-rich, icy-water,
  dry basalt, hydrothermal, barren-surface-with-deep-ores,
  multi-province, insufficient-for-reproduction. Each is a PINNED set of
  planet facts (radius, density, temperature, age, tectonics, crust
  chemistry) run through the SAME causal generator the real bodies use
  (``geology.geological_history`` -> ``partition_provinces`` ->
  ``ore_deposits.generate_typed_deposits``). Nothing is hand-placed: the
  scenario's character is what the generator DERIVES from the facts, and
  ``build_world`` refuses any world whose typed map violates the
  acceptance invariants (``deposit_invariants`` must be empty).
* The THROUGH experiment driver ``run_experiment``: a real ``SimState``
  on a single-body universe (the explicit-``universe`` construction seam
  of night 65 -- one pinned world; the probe arrives with the program
  endowment), a REAL ``my_bot`` probe deciding alone (the autonomous
  phase: survey, landing commit, rover prospecting, mining, depot
  hauling -- the bot never reads truth; GEO-4/5 own that firewall), then
  the OPERATOR completion protocol: the experiment console drives the
  sim's OWN validated plant verbs (load_depot / refine_ore /
  smelt_materials / fabricate_part / refine / recall / build_child) in a
  fixed order and records every verdict -- success AND refusal -- because
  the operator can only propose; the world still decides (firewall I-1
  holds for scripted calls exactly as it does for bot proposals).
* The RECORD: a distilled, deterministic summary of the experiment's
  OBSERVABLE outcome (events + the fleet's public ledgers). It is the
  same data an owner watching the run would see -- no truth-side reads
  ever enter it. Same (scenario, seed, profile) -> the same record, to
  the last float (determinism pinned by the battery).

The gates (the registered owner decisions, night 64)
----------------------------------------------------
The default profile runs the SHIPPED defaults (VON_TYPED_MINING=0,
VON_PROD_CHAIN=0): the plant chain verbs refuse ``prod_chain_off`` and
that refusal is ITSELF an honest recorded verdict. The ``typed`` /
``chain`` / ``full`` profiles flip the module gates the way the
night-64 battery did (monkeypatched module state inside the harness,
never the process environment) and exist as the owner-gate evidence:
the same worlds, the same seeds, the composition books open -- the
material verdicts differ by the world's own geology.

Layer note: the harness lives in the UNIVERSE package (the experiment
drives SimState + my_bot); the world construction reuses the world
package's public entries exactly the way ``sim._typed_map_for`` does.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.core.si import TICKS_PER_YEAR
from vnp_sim.universe.catalog import Planet, Star, kepler_period_years
from vnp_sim.universe.orbits import G_MS2
from vnp_sim.world import geochem, geology, ore_deposits
from vnp_sim.world import terrain as terrain_mod

# ---------------------------------------------------------------------------
# Section 1. The scenario bodies (TZ stage list; pinned facts, no hand-placed
# geology -- the character is what the causal generator derives)
# ---------------------------------------------------------------------------

#: The seven scenarios in the TZ's own order (stage section, items 1..7).
SCENARIOS: tuple[str, ...] = (
    "iron-rich",
    "icy-water",
    "dry-basalt",
    "hydrothermal",
    "barren-deep",
    "multi-province",
    "insufficient",
)

#: The experiment episode seed (pinned; any seed is legal -- the battery
#: pins THIS one and the record is a pure function of (scenario, seed)).
SCENARIO_SEED = 65


def _pairs(*values: float, h2o: float | None = None) -> tuple[tuple[str, float], ...]:
    """A crust chemistry in the catalog's XRF report format.

    The same fixed oxide order ``geochem.OXIDES`` uses; ``h2o`` appends
    the H2O volatile constituent the way the measured Ceres anchor does.
    """
    chem = [
        (name, round(v, 2))
        for name, v in zip(geochem.OXIDES, values, strict=True)
    ]
    if h2o is not None:
        chem.append(("H2O", round(h2o, 2)))
    return tuple(chem)


def _gravity(density_kg_m3: float, radius_km: float) -> float:
    """g = (4/3) pi G rho R -- the catalog's own uniform-sphere formula,
    so the facts field agrees with ``orbits.surface_gravity_ms2`` to the
    last digit (one source of truth, never two)."""
    r_m = radius_km * 1000.0
    return round(G_MS2 * (4.0 / 3.0) * math.pi * density_kg_m3 * r_m, 3)


def _planet(
    pid: str,
    *,
    radius_km: float,
    density_kg_m3: float,
    temp_c: float,
    age_gyr: float,
    resource_rich: float,
    tectonics: str,
    landscape: str,
    chemistry: tuple[tuple[str, float], ...],
    a_au: float,
    note: str,
) -> Planet:
    """One scenario body: every field pinned, every pin documented at the
    call site; the orbit sits in a solar-flux-sane band (the experiment
    is geological, not a solar-flux study -- but the panels and the
    weather still read it)."""
    return Planet(
        id=pid,
        star_id="sol",
        name=pid,
        a_au=a_au,
        period_years=round(kepler_period_years(a_au, 1.0), 4),
        phase0_rad=0.0,
        radius_km=radius_km,
        temp_c=temp_c,
        resource_rich=resource_rich,
        density_kg_m3=density_kg_m3,
        age_gyr=age_gyr,
        gravity_ms2=_gravity(density_kg_m3, radius_km),
        landscape=landscape,
        tectonics=tectonics,
        chemistry=chemistry,
        note=note,
    )


def scenario_planet(name: str) -> Planet:
    """The pinned facts of one scenario body (the premise, not the result).

    The premises state CLASS-anchored numbers (the same measured bands
    the real bodies carry); what the world then HOLDS is derived by the
    generator and pinned by the battery -- a premise the generator
    refutes is a bug to fix here, never a deposit to plant.
    """
    if name == "iron-rich":
        # TZ item 1 -- an iron-oxide-rich volcanic world with a transient
        # ancient water record (the "Mars that kept its permafrost"):
        # FeO 20.5 wt% (the Shergotty band's top, JSC), TiO2 1.8 (the
        # Fe-Ti oxide story), crust H2O 0.6% (the permafrost band's low
        # edge -- enough for the ISRU chain, never an ocean). Cold but
        # ABOVE the -40 C cold-trap gate: no cryogenic cap dilutes the
        # metal story. Ancient stagnant lid: the fossil volcanic plains
        # carry the Fe-Ti deposits; the saturated impact record keeps
        # the impact-reworked class legal.
        return _planet(
            "geo7-iron",
            radius_km=2900.0,
            density_kg_m3=4000.0,
            temp_c=-30.0,
            age_gyr=4.0,
            resource_rich=1.25,
            tectonics="ancient",
            landscape="rocky",
            chemistry=_pairs(
                48.0, 1.8, 8.0, 20.5, 7.0, 6.0, 1.0, 1.5, h2o=0.6
            ),
            a_au=1.45,
            note="GEO-7 scenario 1: the iron-rich volcanic world "
                 "(FeO 20.5 wt%, TiO2 1.8, transient-ancient water 0.6%)",
        )
    if name == "icy-water":
        # TZ item 2 -- the icy water body (the Ceres class): a
        # carbonaceous hydrated crust at 27 wt% H2O (Dawn GRaND),
        # landscape icy -> cryovolcanism, cold + airless -> the
        # volatile-deposition (cold-trap) episode. The ice cap, the
        # hydrated blanket and the brine salts all derive.
        return _planet(
            "geo7-icy",
            radius_km=470.0,
            density_kg_m3=2100.0,
            temp_c=-105.0,
            age_gyr=4.5,
            resource_rich=1.0,
            tectonics="ancient",
            landscape="icy",
            chemistry=_pairs(
                38.0, 0.4, 4.5, 8.0, 12.0, 3.0, 1.5, 0.6, h2o=27.0
            ),
            a_au=2.8,
            note="GEO-7 scenario 7->2: the icy water body (Ceres class, "
                 "27 wt% crust H2O, cryovolcanic)",
        )
    if name == "dry-basalt":
        # TZ item 3 -- the dry basalt world (the Moon-Mercury hybrid):
        # a basaltic XRF set with NO H2O constituent (measured-dry --
        # hydrogen cannot be mined), airless (ancient regolith +
        # saturated impact record). Metal is present (FeO 5) but LEAN
        # of the iron-rich band: the differentiation axis is the WATER
        # -- propellant is impossible here, whatever the metal story.
        return _planet(
            "geo7-basalt",
            radius_km=1700.0,
            density_kg_m3=3300.0,
            temp_c=-10.0,
            age_gyr=4.4,
            resource_rich=0.9,
            tectonics="ancient",
            landscape="rocky",
            chemistry=_pairs(45.0, 0.4, 8.0, 5.0, 8.0, 6.0, 0.1, 0.3),
            a_au=1.05,
            note="GEO-7 scenario 3: the dry basalt world (measured-dry "
                 "crust, airless, ancient)",
        )
    if name == "hydrothermal":
        # TZ item 4 -- the hydrothermal world (the Earth class): plate
        # tectonics + persistent water drive the ridge-circulation
        # episode; the thick atmosphere erases the impact record. The
        # crust chemistry is the CRC terrestrial set (the anchor the
        # real Earth uses); the sulfide veins and the VMS mounds derive.
        return _planet(
            "geo7-hydro",
            radius_km=2850.0,
            density_kg_m3=5000.0,
            temp_c=15.0,
            age_gyr=4.54,
            resource_rich=1.0,
            tectonics="plate-active",
            landscape="rocky",
            chemistry=_pairs(
                60.3, 0.94, 15.5, 7.2, 3.9, 5.8, 0.06, 3.2, h2o=3.2
            ),
            a_au=1.0,
            note="GEO-7 scenario 4: the hydrothermal world (plate-active, "
                 "persistent water in an altered 3.2 wt% crust, orogenic "
                 "belts + veins; 0.46 g -- the seed probe's round trip is "
                 "flyable, the Earth-class well is not [the n55 TWR "
                 "doctrine])",
        )
    if name == "barren-deep":
        # TZ item 5 -- poor surface rocks over DEEP ore bodies: a
        # Mercury-lean crust (FeO 0.8, the MESSENGER band) on a big
        # differentiated body, so the magmatic segregations sit at
        # depth (the type's own 500-8000 m band -> access_class 'deep')
        # while the surface-near mass stays background. The legacy
        # abundance grid is lean (resource_rich 0.35): prospecting
        # finds scraps, the deep bodies never express (GEO-6's honest
        # rule), and the registered deep-drill extension is what the
        # world would need -- it is NOT built tonight.
        return _planet(
            "geo7-deep",
            radius_km=2400.0,
            density_kg_m3=5200.0,
            temp_c=-5.0,
            age_gyr=4.3,
            resource_rich=0.35,
            tectonics="ancient",
            landscape="rocky",
            chemistry=_pairs(50.0, 0.35, 6.0, 0.8, 16.0, 6.0, 3.0, 2.5),
            a_au=1.2,
            note="GEO-7 scenario 5: barren surface over deep ore "
                 "(Mercury-lean crust, magmatic segregations at depth)",
        )
    if name == "multi-province":
        # TZ item 6 -- several geological provinces: an old wet shield
        # world -- persistent water (H2O 1.0) on an ancient stagnant
        # lid with waning-shield volcanism, so the surface carries
        # cratered highlands AND mare AND sedimentary basins at once
        # (the province partition splits along those blocks) and the
        # water-worked deposit classes (placer, sedimentary,
        # diagenetic) open next to the volcanic and impact ones.
        # Hydrothermal derives from the volcanic + persistent-water
        # rule (the non-plate circulation episode). 0.47 g: the seed
        # probe must be able to land AND cycle (the Earth-class well
        # strands the fleet after one hop -- the n55 TWR doctrine; the
        # scenario's subject is the GEOLOGY, not the well).
        return _planet(
            "geo7-multi",
            radius_km=2500.0,
            density_kg_m3=4600.0,
            temp_c=5.0,
            age_gyr=4.2,
            resource_rich=1.1,
            tectonics="ancient",
            landscape="rocky",
            chemistry=_pairs(
                49.0, 0.9, 10.0, 12.0, 8.0, 7.0, 0.5, 1.8, h2o=1.0
            ),
            a_au=1.3,
            note="GEO-7 scenario 6: the multi-province shield world "
                 "(old wet crust, cratered + mare + sedimentary blocks)",
        )
    if name == "insufficient":
        # TZ item 7 -- the body whose resources cannot close a
        # reproduction: a small dry regolith world (the big-asteroid
        # class), measured-dry, ancient, with the LEANEST abundance
        # grid the generator accepts (resource_rich 0.15). The lean
        # regolith concentrate (the type's own "always LEAN, never a
        # rich ore" note) is the best ground there is; no water, no
        # metal bodies worth a smelt. The honest expected verdict: no
        # bootstrap, the program never pays for a child here.
        return _planet(
            "geo7-poor",
            radius_km=700.0,
            density_kg_m3=2800.0,
            temp_c=-20.0,
            age_gyr=4.5,
            resource_rich=0.15,
            tectonics="ancient",
            landscape="rocky",
            chemistry=_pairs(42.0, 0.3, 3.0, 2.0, 4.0, 2.0, 0.2, 0.2),
            a_au=1.6,
            note="GEO-7 scenario 7: the insufficient-for-reproduction "
                 "body (small, dry, lean regolith)",
        )
    raise KeyError(f"unknown scenario {name!r} (SCENARIOS: {SCENARIOS})")


# ---------------------------------------------------------------------------
# Section 2. The world build (the causal stack, invariants enforced)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScenarioWorld:
    """One scenario body's full causal stack (pure truth-side data)."""

    name: str
    planet: Planet
    history: Any  # geology.GeologicalHistory
    surface: Any  # world.state.WorldState
    provinces: Any  # geology.ProvinceMap
    typed: Any  # ore_deposits.TypedDepositMap
    invariants: tuple[str, ...] = ()


def build_world(name: str, episode_seed: int = SCENARIO_SEED) -> ScenarioWorld:
    """The scenario's world: history -> surface -> provinces -> deposits.

    Exactly the ``sim.get_surface`` construction order (the night-60
    convention: the province partition reads the JUST-BUILT surface
    arrays, no surface stream is consumed twice). The deposit
    invariants MUST hold -- a scenario world that violates its own
    causality is a construction bug, refused loudly by the caller
    (``ScenarioWorld.invariants`` stays in the record; the battery
    fails it if non-empty).
    """
    from vnp_sim.world.state import WorldState

    planet = scenario_planet(name)
    h = geology.geological_history(planet, episode_seed)
    rngs = RngRegistry(stream_seed(episode_seed, f"surface:{planet.id}"))
    surface = WorldState(
        rngs,
        terrain_mod.SurfaceParams(
            radius_km=planet.radius_km,
            gravity_ms2=planet.gravity_ms2,
            temp_c=planet.temp_c,
            age_gyr=planet.age_gyr,
            resource_rich=planet.resource_rich,
            landscape=planet.landscape,
            tectonics=planet.tectonics,
            atmosphere=(
                planet.atmosphere if planet.atmosphere_composition != "" else None
            ),
            chemistry=planet.chemistry,
        ),
        env_seed=episode_seed,
    )
    pm = geology.partition_provinces(
        planet,
        h,
        heights_km=surface.heights,
        mare=surface.mare,
        terrain_classes=surface.terrain,
        episode_seed=episode_seed,
        craters=tuple(surface.craters),
    )
    dm = ore_deposits.generate_typed_deposits(
        planet, h, pm, episode_seed=episode_seed
    )
    bad = tuple(ore_deposits.deposit_invariants(planet, h, pm, dm))
    return ScenarioWorld(
        name=name,
        planet=planet,
        history=h,
        surface=surface,
        provinces=pm,
        typed=dm,
        invariants=bad,
    )


def scenario_universe(
    world: ScenarioWorld,
) -> tuple[dict[str, Star], dict[str, Any]]:
    """The single-body universe for the through experiment (the explicit
    ``universe`` construction seam of night 65): the real Sol anchor +
    the scenario body alone, so the probe's decision space is exactly
    this world (nowhere to fly: the differentiations the battery pins
    are the WORLD's conditions, not a menu accident)."""
    star = Star("sol", "Sol", "G", 1.00, 1.00, 0.0, None, None)
    return {star.id: star}, {"sol": (world.planet,)}


def world_character(world: ScenarioWorld) -> dict[str, Any]:
    """The TRUTH-side character summary (the physicist's audit view --
    never shown to agents; the battery pins the premise from it)."""
    tmap = world.typed
    by_type: dict[str, int] = {}
    deep_kg = 0.0
    surface_kg = 0.0
    for d in tmap.deposits:
        by_type[d.dtype] = by_type.get(d.dtype, 0) + 1
        if d.access_class == "deep":
            deep_kg += d.recoverable_mass_kg
        else:
            surface_kg += d.recoverable_mass_kg
    grid = world.surface.deposit_abundance
    return {
        "scenario": world.name,
        "planet_id": world.planet.id,
        "water_history": world.history.water_history,
        "impact_history": world.history.impact_history,
        "processes": sorted(world.history.processes()),
        "province_kinds": sorted({p.kind for p in world.provinces.provinces}),
        "province_n": len(world.provinces.provinces),
        "deposit_types": dict(sorted(by_type.items())),
        "deep_recoverable_kg": round(deep_kg, 1),
        "surface_recoverable_kg": round(surface_kg, 1),
        "crust_water_wt": geochem.water_wt(world.planet.chemistry),
        "usable_cells": int((grid >= 50.0).sum()),
        "grid_max": round(float(grid.max()), 1),
    }


# ---------------------------------------------------------------------------
# Section 3. The through experiment (arrival -> ... -> industrial use)
# ---------------------------------------------------------------------------

#: The autonomous-phase horizon (sim years) per scenario. MEASURED on
#: the pinned seeds: the seed probe commits, lands and cycles in the
#: FIRST years -- the tank burns on the cheap wells' cycle loop and the
#: decades after add nothing (the orbit-parked fleet is the honest
#: fog-era restlessness the record pins). The horizons are therefore
#: short -- the experiment's unit is the DECISION SEQUENCE, not idle
#: years; the battery stays test-affordable on seven worlds.
AUTONOMOUS_YEARS: dict[str, float] = {
    "iron-rich": 10.0,
    "icy-water": 10.0,
    "dry-basalt": 10.0,
    "hydrothermal": 10.0,
    "barren-deep": 10.0,
    "multi-province": 10.0,
    "insufficient": 10.0,
}

#: The operator-completion budget (sim years): the plant chain is
#: window-paced; a warp stride harvests the accrued window, so a few
#: years close every batch the mined ore can pay for.
OPERATOR_YEARS = 10.0

#: The driver stride, ticks (~= one month: fine enough to catch every
#: decision, coarse enough to stay fast; warp handles the long hops).
_STRIDE_TICKS = 40_000


@dataclass(frozen=True)
class ScenarioRecord:
    """The distilled OBSERVABLE outcome of one through experiment.

    Every field is public-run data (events + the fleet's ledgers): the
    truth grid, the typed map and the history NEVER enter it. Same
    (scenario, seed, profile) -> the same record, to the last float.
    """

    scenario: str
    seed: int
    profile: str
    years: float
    # the autonomous phase (the bot alone) -- spans the whole run
    landings: int           # SHIP_LANDED events (the bot's deploy(s))
    rover_deployed: bool   # UNIT_LANDED (the rover rolled off)
    died: bool              # the probe is gone by the end (honest outcome)
    death_causes: dict[str, int]   # the SHIP_LOST causes, counted
    mined_ops: int          # MINING_COMPLETED events
    mined_kg: float         # the sum of the ops' yield_kg
    mined_kinds: dict[str, float]   # by the KIND the world reported
    mined_dtypes: dict[str, int]    # by the TYPED deposit class (gated)
    depot_kg: float         # the world depot's ore pile at the end
    depot_water_kg: float   # the depot's booked parcel water (B-1)
    refusals: dict[str, int]        # the world's honest refusals, counted
    # the operator completion (the sim's own validated verbs)
    verb_calls: dict[str, int]      # every operator call, counted
    verb_failures: dict[str, int]   # every operator refusal, counted
    hold_kg: float          # the ship's hold ore at the end
    feed_kg: float          # the feedstock stock at the end
    materials: dict[str, float]     # MATERIALS_SMELTED products by name
    parts: dict[str, int]           # PART_FABRICATED components
    propellant_kg: float    # ISRU_REFINED propellant over the run
    rover_fuel_ops: int     # FUEL_SYNTHESIZED (the rover's LH2 plant runs)
    o2_vented_kg: float     # the booked O2 vent (the LOX line's book)
    children: int           # SHIP_BUILT events (the reproduction verdict)
    notes: tuple[str, ...] = field(default=())


def _tally(events: list[dict[str, Any]], kind: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in events:
        if e.get("event") == kind:
            r = str(e.get("reason", "?"))
            out[r] = out.get(r, 0) + 1
    return out


def run_experiment(
    name: str,
    episode_seed: int = SCENARIO_SEED,
    *,
    profile: str = "default",
    autonomous_years: float | None = None,
    operator_years: float | None = OPERATOR_YEARS,
) -> ScenarioRecord:
    """One reproducible through experiment on one scenario world.

    Phases (one event log; the battery reads them apart by kind):
    1. AUTONOMOUS: a real bot probe arrives with the program endowment
       and decides alone for ``autonomous_years`` -- the survey, the
       landing commit, the rover's prospecting, the mining, the depot
       hauls. The harness NEVER proposes here.
    2. OPERATOR: the experiment console drives the sim's own plant
       verbs in a fixed protocol (the §45 links the G0 bot menu does
       not carry: material and component production, and the build
       verdict), one battery of calls per stride, recording every
       verdict -- success AND refusal. The sim validates every call:
       a scripted proposal is still a proposal (firewall I-1), and the
       refusals (prod_chain_off / no_water_in_ore / no_feedstock /
       not_enough_mass...) are themselves the honest outcome pins.

    ``profile`` selects the registered owner gates (night 64):
    "default" = the shipped defaults; "typed" flips VON_TYPED_MINING's
    module state; "chain" flips PROD_CHAIN; "full" flips both. The
    flips are module-state only (the battery's established pattern --
    never the process environment) and are restored on exit.
    """
    if profile not in ("default", "typed", "chain", "full"):
        raise ValueError(f"unknown profile {profile!r}")
    from vnp_sim.engineering import production as prod_mod
    from vnp_sim.engineering import refinery as ref_mod
    from vnp_sim.units.my_bot import Bot
    from vnp_sim.universe.sim import SimState

    world = build_world(name, episode_seed)
    horizon = AUTONOMOUS_YEARS[name] if autonomous_years is None else autonomous_years
    if operator_years is None:
        operator_years = 0.0

    flip_typed = profile in ("typed", "full")
    flip_chain = profile in ("chain", "full")
    saved_typed, saved_chain = ref_mod.TYPED_MINING, prod_mod.PROD_CHAIN
    if flip_typed:
        ref_mod.TYPED_MINING = True
    if flip_chain:
        prod_mod.PROD_CHAIN = True
    try:
        sim = SimState.create(
            seed=episode_seed, universe=scenario_universe(world)
        )
        # The probe ARRIVES at the scenario body (the experiment's
        # premise: arrival already happened; the founding endowment is
        # the program tank -- the N54 doctrine). The spawn marks the
        # world surveyed the way a real arrival does (the GEO-5 hook in
        # spawn_ship); intel fog stays whatever the run's default is.
        ship = sim.spawn_ship(
            "probe-01", "sol", world.planet.id, is_bot=True, bot_class=Bot,
        )
        sid = ship.id

        # -- phase 1: the autonomous arc --------------------------------
        limit = int(horizon * TICKS_PER_YEAR)
        while sim.tick < limit:
            sim.step(_STRIDE_TICKS)

        # -- phase 2: the operator completion protocol -------------------
        # One verb battery per stride; the chain window accrues per
        # stride, so each round converts exactly what the ore paid for.
        # Every call's verdict is counted (a scripted proposal is still
        # a proposal -- the world decides, firewall I-1; the refusal
        # counts ARE the honest outcome data).
        calls: dict[str, int] = {}
        fails: dict[str, int] = {}

        def _try(verb: str, fn) -> bool:
            calls[verb] = calls.get(verb, 0) + 1
            ok = bool(fn())
            if not ok:
                fails[verb] = fails.get(verb, 0) + 1
            return ok

        from vnp_sim.engineering.production import FAB_SPECS, SMELT_E_J_PER_KG

        op_limit = sim.tick + int(operator_years * TICKS_PER_YEAR)
        while sim.tick < op_limit:
            sim.step(_STRIDE_TICKS)
            if sid not in sim.ships:
                break  # the probe DIED mid-experiment (an honest outcome)
            sh = sim.ships[sid]
            # 1) bring the mined ore aboard (depot -> hold) while down
            if sh.state == "LANDED":
                _try("load_depot", lambda: sim.load_depot(sid))
            # 2) the staged chain: ore -> feedstock -> materials
            _try("refine_ore", lambda: sim.refine_ore(sid))
            for _mat in sorted(SMELT_E_J_PER_KG):
                _try(
                    f"smelt:{_mat}",
                    lambda m=_mat: sim.smelt_materials(sid, m),
                )
            for _pk in sorted(FAB_SPECS):
                _try(
                    f"fabricate:{_pk}",
                    lambda k=_pk: sim.fabricate_part(sid, k),
                )
            # 3) propellant: hold ore -> tank (the ship's own plant; the
            #    call is window-paced by the chain budget, so it converts
            #    only what the accrued reactor window paid for)
            _try("refine", lambda: sim.refine(sid))
            # 4) the reproduction verdict: the birth needs ORBIT and the
            #    child's ORE PRICE in the hold. The operator flies the
            #    ascent ONLY when the hold actually carries the honest
            #    mass floor (the parent's own dry x BUILD_LOSS -- the
            #    same price build_child will charge): lifting empty to
            #    be refused is not a mission plan, it is a treadmill.
            #    The autonomous bot above keeps working the ground while
            #    the mass accumulates (its own recall gate follows the
            #    same doctrine).
            sh = sim.ships.get(sid)
            if sh is None:
                break
            from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR

            child_price_kg = float(sh.genome.dry_kg) * BUILD_LOSS_FACTOR
            if sh.state == "LANDED" and sh.hold_kg >= child_price_kg:
                if _try("recall", lambda: sim.recall(sid)):
                    _try("build_child", lambda: sim.build_child(sid))
                    if sim.ships.get(sid) is not None and sim.ships[
                        sid
                    ].state == "ORBITING":
                        # the birth failed on this mass (the honest
                        # refusal is recorded); the working depot
                        # below warrants the return leg
                        surf = sim.surfaces.get(world.planet.id)
                        if surf is not None and sum(
                            surf.stored_kg.values()
                        ) > 1.0:
                            _try("deploy", lambda: sim.deploy(sid))

        # -- the distillation (events + public ledgers only) --------------
        events = sim.drain_events()
        mined_kg = 0.0
        mined_kinds: dict[str, float] = {}
        mined_dtypes: dict[str, int] = {}
        propellant_kg = 0.0
        rover_fuel_ops = 0
        materials: dict[str, float] = {}
        parts: dict[str, int] = {}
        o2_vented_kg = 0.0
        for e in events:
            ev = e.get("event")
            if ev == "MINING_COMPLETED":
                kg = float(e.get("yield_kg", 0.0))
                mined_kg += kg
                k = str(e.get("kind", "?"))
                mined_kinds[k] = round(mined_kinds.get(k, 0.0) + kg, 3)
                dt = e.get("deposit_dtype")
                if dt:
                    mined_dtypes[dt] = mined_dtypes.get(dt, 0) + 1
            elif ev == "ISRU_REFINED":
                propellant_kg += float(e.get("kg", 0.0))
            elif ev == "FUEL_SYNTHESIZED":
                rover_fuel_ops += 1
                o2_vented_kg += float(e.get("o2_vented_kg", 0.0))
            elif ev == "MATERIALS_SMELTED":
                m = str(e.get("material", "?"))
                materials[m] = round(
                    materials.get(m, 0.0) + float(e.get("produced_kg", 0.0)), 3
                )
            elif ev == "PART_FABRICATED":
                pk = str(e.get("kind", "?"))
                parts[pk] = parts.get(pk, 0) + 1
            elif ev == "O2_VENTED":
                o2_vented_kg += float(e.get("kg", 0.0))
        sh = sim.ships.get(sid)
        surface = sim.surfaces.get(world.planet.id)
        depot_kg = 0.0
        depot_water_kg = 0.0
        if surface is not None:
            depot_kg = round(sum(surface.stored_kg.values()), 3)
            depot_water_kg = round(
                sum(surface.stored_water_kg.values()), 3
            )
        from vnp_sim.engineering.production import ensure_stocks

        stocks = ensure_stocks(sh) if sh is not None else {}
        return ScenarioRecord(
            scenario=name,
            seed=episode_seed,
            profile=profile,
            years=round(sim.tick / TICKS_PER_YEAR, 2),
            landings=sum(1 for e in events if e.get("event") == "SHIP_LANDED"),
            rover_deployed=any(
                e.get("event") == "UNIT_LANDED" for e in events
            ),
            died=sid not in sim.ships,
            death_causes=dict(sorted(_tally(events, "SHIP_LOST").items())),
            mined_ops=sum(1 for e in events if e.get("event") == "MINING_COMPLETED"),
            mined_kg=round(mined_kg, 3),
            mined_kinds=dict(sorted(mined_kinds.items())),
            mined_dtypes=dict(sorted(mined_dtypes.items())),
            depot_kg=depot_kg,
            depot_water_kg=depot_water_kg,
            refusals=dict(sorted(_tally(events, "ACTION_FAILED").items())),
            verb_calls=dict(sorted(calls.items())),
            verb_failures=dict(sorted(fails.items())),
            hold_kg=round(float(getattr(sh, "hold_kg", 0.0)), 3),
            feed_kg=round(float(stocks.get("feedstock", 0.0)), 3),
            materials=dict(sorted(materials.items())),
            parts=dict(sorted(parts.items())),
            propellant_kg=round(propellant_kg, 3),
            rover_fuel_ops=rover_fuel_ops,
            o2_vented_kg=round(o2_vented_kg, 3),
            children=sum(1 for e in events if e.get("event") == "SHIP_BUILT"),
        )
    finally:
        ref_mod.TYPED_MINING = saved_typed
        prod_mod.PROD_CHAIN = saved_chain


__all__ = [
    "AUTONOMOUS_YEARS",
    "OPERATOR_YEARS",
    "SCENARIOS",
    "SCENARIO_SEED",
    "ScenarioRecord",
    "ScenarioWorld",
    "build_world",
    "run_experiment",
    "scenario_planet",
    "scenario_universe",
    "world_character",
]
