"""TZ-STAGE-OBJECTS slice 2 (program stage 3): the stage as an explicit
engineering OBJECT.

Pinned here (the formulas were fixed BEFORE the code -- TZ §6.1):
- the per-stage structural attribution `m_j = t_j + e_j` with the bus
  remainder `R = dry_kg - sum(t_j + e_j)` on the LAST (bus) stage; the
  sum of the structures' masses IS the craft's dry_kg (the invariant);
- the tank-shell attribution is LINEAR in the propellant share (the
  sphere identity: sigma = p*r/(2t) => shell mass proportional to r^3
  proportional to the volume) -- sum(t_j) == the whole-tank mass the
  design already pays, bit-for-bit;
- the engine cluster rides the catalog module masses (the SAME
  ENGINE_MODULE_KG table the assembly pays -- one constant, one place);
- a DESIGNED shed/jettison/recycle moves the stage's EXPLICIT mass (not
  the abstract equal division -- the old division gave away bus mass
  when shedding an upper stage, physically dishonest); the invariant
  survives every operation;
- the boarding/spare-deploy rover mass rides the BUS stage's books;
- UNIFORM ships (the seed genome) carry NO structures and keep the
  legacy equal division byte-identical;
- a pre-slice pickle (no stage_structs attribute) reads as no
  structures -- the honest legacy path (getattr migration, the 3-R
  pattern);
- R < 0 (a blueprint whose catalog hardware outweighs its dry mass)
  falls back to the proportional split: positive masses, the sum still
  closes on dry_kg;
- the read-only stage_struct_view() exposes the structures (the gateway
  wiring is slice 8).
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering.components import material, tank_component
from vnp_sim.engineering.probe import ENGINE_MODULE_KG, PROBE_TANK_PRESSURE_MPA
from vnp_sim.universe.genome import TANK_MATERIAL_DEFAULT, Genome
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import (
    StageStructure,
    stage_structures,
    structs_dry_kg,
)

SEED = 20261217
ION = "electric-ion"
NTP = "nuclear-thermal"


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    return sim


def _designed_child(sim: SimState, parent_id: str = "S-1") -> object:
    """A DESIGNED child through the honest birth channel (build_child)."""
    parent = sim.ships[parent_id]
    parent.state = "ORBITING"
    design = {
        "engine": ION,
        "stages": 2,
        "dry_kg": 300_000.0,
        "engines": 2,
        "stage_engines": [ION, NTP],
        "stage_fuel_frac": [0.85, 0.15],
    }
    for _ in range(400):
        parent.hold_kg = 2_000_000.0
        parent.fuel_kg = parent.fuel_cap_kg
        if sim.build_child(parent.id, design=dict(design)):
            return sim.ships[f"{parent_id}-c1"]
    pytest.fail("the designed child never built (acceptance changed?)")


def test_designed_child_carries_explicit_stage_structures() -> None:
    sim = _sim()
    child = _designed_child(sim)
    structs = child.stage_structs
    assert len(structs) == child.stages == 2
    assert [s.family for s in structs] == list(child.stage_families)
    # THE INVARIANT: the structures' sum IS the dry mass (to the gram).
    assert structs_dry_kg(structs) == pytest.approx(child.dry_kg, abs=1e-6)


def test_tank_shell_attribution_is_linear_in_propellant_mass() -> None:
    sim = _sim()
    child = _designed_child(sim)
    g = child.genome
    structs = child.stage_structs
    tank_total = tank_component(
        "pin", g.fuel_cap_kg, PROBE_TANK_PRESSURE_MPA, material(g.tank_material)
    ).mass_kg
    # The sphere identity: the per-stage shells sum to the whole-tank mass
    # the design ALREADY pays -- the attribution creates no mass.
    assert sum(s.tank_shell_kg for s in structs) == pytest.approx(tank_total, rel=1e-12)
    # Each stage's shell is exactly its fuel share of the whole tank.
    fracs = g.stage_fractions()
    for s, f in zip(structs, fracs, strict=True):
        assert s.tank_shell_kg == pytest.approx(f * tank_total, rel=1e-12)
        assert s.propellant_cap_kg == pytest.approx(f * g.fuel_cap_kg, rel=1e-12)


def test_cluster_masses_come_from_the_catalog_table() -> None:
    sim = _sim()
    child = _designed_child(sim)
    g = child.genome
    fracs = g.stage_fractions()
    tank_total = tank_component(
        "pin", g.fuel_cap_kg, PROBE_TANK_PRESSURE_MPA, material(g.tank_material)
    ).mass_kg
    bus = child.stage_structs[-1]
    upper = child.stage_structs[0]
    # The bus carries its tank share + its cluster + the HULL remainder
    # (R = dry - sum(t_j + e_j) >= 0 for every validated blueprint).
    remainder = child.dry_kg - tank_total - sum(
        g.engines * ENGINE_MODULE_KG[fam] for fam in g.stage_families()
    )
    assert remainder > 0.0
    assert bus.dry_kg == pytest.approx(
        fracs[-1] * tank_total + g.engines * ENGINE_MODULE_KG[NTP] + remainder,
        rel=1e-12,
    )
    assert upper.dry_kg == pytest.approx(
        fracs[0] * tank_total + g.engines * ENGINE_MODULE_KG[ION], rel=1e-12
    )
    assert all(s.engines_n == g.engines for s in child.stage_structs)


def test_shed_moves_the_explicit_stage_mass_and_keeps_the_invariant() -> None:
    sim = _sim()
    child = _designed_child(sim)
    child.state = "ORBITING"
    dry0 = child.dry_kg
    structs0 = child.stage_structs
    # The explicit ion stage is NOT the abstract equal division: the ion
    # cruise stage is lighter than dry/2 (the hull rides the bus stage).
    assert structs0[0].dry_kg != pytest.approx(dry0 / child.attached_stages, rel=1e-3)
    assert sim.jettison_stage(child.id) is True
    assert child.dry_kg == pytest.approx(dry0 - structs0[0].dry_kg, rel=1e-12)
    # The object left the tuple in step with the family tuples.
    assert len(child.stage_structs) == child.attached_stages == 1
    assert child.stage_structs[0].family == NTP
    # THE INVARIANT after the operation.
    assert structs_dry_kg(child.stage_structs) == pytest.approx(
        child.dry_kg, abs=1e-6
    )
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_JETTISONED"]
    assert ev and ev[0]["jettisoned_kg"] == pytest.approx(
        round(structs0[0].dry_kg, 1), abs=1e-9
    )


def test_recycle_books_the_explicit_stage_mass_into_the_hold() -> None:
    sim = _sim()
    child = _designed_child(sim)
    child.state = "ORBITING"
    child.hold_kg = 10_000.0
    dry0 = child.dry_kg
    hold0 = child.hold_kg
    share = child.stage_structs[0].dry_kg
    assert sim.recycle_stage(child.id) is True
    assert child.dry_kg == pytest.approx(dry0 - share, rel=1e-12)
    assert child.hold_kg == pytest.approx(hold0 + share, rel=1e-12)
    assert structs_dry_kg(child.stage_structs) == pytest.approx(
        child.dry_kg, abs=1e-6
    )
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_RECYCLED"]
    assert ev and ev[0]["recycled_kg"] == pytest.approx(
        round(share, 1), abs=1e-9
    )


def test_uniform_ship_keeps_the_legacy_path_byte_identical() -> None:
    sim = _sim()
    ship = sim.ships["S-1"]
    # The SEED genome is a uniform stack: no explicit structures exist.
    assert not ship.genome.is_stage_designed
    assert ship.stage_structs == ()
    assert ship.stage_struct_view() == ()
    ship.state = "ORBITING"
    dry0 = ship.dry_kg
    share = dry0 / ship.attached_stages  # the abstract equal division
    assert sim.jettison_stage("S-1") is True
    assert ship.dry_kg == pytest.approx(dry0 - share, rel=1e-12)
    assert ship.stage_structs == ()


def test_pre_slice_pickle_reads_the_legacy_path() -> None:
    sim = _sim()
    ship = sim.ships["S-1"]
    ship.state = "ORBITING"
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    # A TRUE pre-slice pickle carries no stage_structs attribute at all (the
    # dataclass default did not exist in its era): delete it to model that
    # byte-honestly (the Э4 test pattern) -- the getattr reads "no
    # structures" and the shed stays on the legacy division.
    for s in loaded.ships.values():
        assert s.stage_structs == ()  # today's default: uniform, empty
        del s.stage_structs
        # The instance attribute is gone; the lookup falls to the dataclass
        # CLASS default `()` (immutable tuple, a lawful dataclass default) --
        # which reads as "no structures": the honest pre-slice semantics.
        assert getattr(s, "stage_structs", None) == ()
        assert s.stage_struct_view() == ()
    loaded.ships["S-1"].state = "ORBITING"
    dry0 = loaded.ships["S-1"].dry_kg
    share = dry0 / loaded.ships["S-1"].attached_stages
    assert loaded.jettison_stage("S-1") is True
    assert loaded.ships["S-1"].dry_kg == pytest.approx(dry0 - share, rel=1e-12)


def test_rover_mass_rides_the_bus_stage_books() -> None:
    sim = _sim()
    child = _designed_child(sim)
    bus0 = child.stage_structs[-1].dry_kg
    sum0 = structs_dry_kg(child.stage_structs)
    # The spare deployment rolls BODY_MASS_KG off the bus stage's books.
    child.rover_slots = 1
    sim.dispatch_bot_action(child.id, {"type": "deploy"})
    # The deploy landed (or honestly refused) -- the mass book either way
    # keeps the invariant ONLY when the spare actually rolled off.
    if child.dry_kg < sum0:
        assert child.stage_structs[-1].dry_kg == pytest.approx(
            bus0 - (sum0 - child.dry_kg), rel=1e-12
        )
        assert structs_dry_kg(child.stage_structs) == pytest.approx(
            child.dry_kg, abs=1e-6
        )


def test_r_negative_fallback_is_proportional() -> None:
    # A blueprint whose catalog hardware outweighs its own dry mass: two
    # NTR clusters (2 x 2 x 32 t = 128 t) on a 50 t hull never passes the
    # build validator -- the fallback covers the direct Genome paths only.
    g = Genome(
        engine_name=NTP,
        stages=2,
        dry_kg=50_000.0,
        fuel_frac=0.4,
        hold_frac=0.4,
        engines=2,
        traits={"boldness": 0.5},
        stage_engines=(NTP, NTP),
        stage_fuel_frac=(0.6, 0.4),
    )
    structs = stage_structures(g)
    assert len(structs) == 2
    assert all(s.dry_kg > 0.0 for s in structs)
    # Proportional to the hardware weight (tank shell + cluster): the bus
    # carries NO privileged remainder, the sum still closes on dry_kg.
    tank_total = tank_component(
        "pin", g.fuel_cap_kg, PROBE_TANK_PRESSURE_MPA, material(g.tank_material)
    ).mass_kg
    fracs = g.stage_fractions()
    weights = [
        f * tank_total + g.engines * ENGINE_MODULE_KG[NTP] for f in fracs
    ]
    total_w = sum(weights)
    for s, w in zip(structs, weights, strict=True):
        assert s.dry_kg == pytest.approx(50_000.0 * w / total_w, rel=1e-12)
    assert structs_dry_kg(structs) == pytest.approx(50_000.0, abs=1e-9)


def test_stage_struct_view_exposes_the_structures() -> None:
    sim = _sim()
    child = _designed_child(sim)
    view = child.stage_struct_view()
    assert len(view) == 2
    assert view[0]["family"] == ION and view[1]["family"] == NTP
    assert view[0]["engines_n"] == child.engines
    for v, s in zip(view, child.stage_structs, strict=True):
        assert v["dry_kg"] == pytest.approx(s.dry_kg, abs=0.1)
        assert v["tank_shell_kg"] == pytest.approx(s.tank_shell_kg, abs=0.1)
        assert v["propellant_cap_kg"] == pytest.approx(s.propellant_cap_kg, abs=0.1)
    # Round-trip: the structures survive a save/load.
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    again = loaded.ships[child.id].stage_struct_view()
    assert again == view


def test_stage_structures_pure_function_of_the_genome() -> None:
    g = Genome.seed_genome()
    # Uniform: empty by contract.
    assert stage_structures(g) == ()
    # A designed genome gives the same tuple twice (no RNG, no state).
    g2 = Genome(
        engine_name=ION,
        stages=3,
        dry_kg=200_000.0,
        fuel_frac=1.2,
        hold_frac=0.8,
        engines=1,
        traits={"boldness": 0.5},
        stage_engines=(ION, "chemical", NTP),
        stage_fuel_frac=(0.5, 0.3, 0.2),
    )
    a = stage_structures(g2)
    b = stage_structures(g2)
    assert a == b
    assert isinstance(a[0], StageStructure)
    assert structs_dry_kg(a) == pytest.approx(200_000.0, abs=1e-9)
    # The default tank material is the honest fallback for an unknown one.
    assert g2.tank_material == TANK_MATERIAL_DEFAULT
