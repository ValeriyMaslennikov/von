"""Э3 (TZ-MULTISTAGE-TECH §3.1-3.5): per-stage genomes and honest physics.

Pinned here:
- BIT-COMPATIBILITY: a uniform genome (the seed and every evolved one) keeps
  the exact legacy numbers -- dv budgets, staged tickets, mutation replay;
  the witness hash stays byte-identical, so the general per-stage physics
  NEVER touches the uniform path;
- a DESIGNED stack carries a family and a fuel share per stage (invariant:
  stage_engines[0] == engine_name); the sequential per-stage model prices
  mixed-family architectures that the old single-ue model refused
  (ion cruise + chemical landing is the classic real architecture);
- the I-1 legality rule is PER STAGE (an illegal family clamps to the
  parent's stage family); the assembly validator allows different families
  BETWEEN stages but refuses two families inside one stage;
- the OMITTED stage fields INHERIT the parent's stage design (night 23):
  a designed mother's plain blueprints raise designed children (the
  night-22 E7 finding -- omitted fields silently destroyed her stack --
  closed), a uniform parent's children stay uniform (the legacy path is
  bit-identical), a provided stack keeps the per-stage clamp discipline,
  and a provided stack without shares inherits the parent's fuel split;
- the cost is the component sum: a designed stack honestly pays for every
  per-stage module (the hull budget closes or the validator refuses);
- the birth guarantee (owner decision 2026-12-07, unchanged) prices the
  BUS stage on the full "as built" stack: a chemical bus honestly refuses
  to lift a 300 t stack on a heavy world, an NTP bus passes;
- the maturity ledger keys EVERY unique stage family the industry produced;
- the bench fires per stage (its own deterministic stream per family);
  uniform stacks keep the ONE legacy bench stream;
- save/load round trip preserves the stage design and the module-hour blocks.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.universe.genome import Genome, design_fingerprint
from vnp_sim.universe.propulsion import (
    engine,
    normalize_fuel_fracs,
    staged_delta_v_kms,
    staged_delta_v_seq_kms,
    staged_fuel_for_dv,
    staged_fuel_for_dv_seq,
)
from vnp_sim.universe.sim import SimState

SEED = 20261212

ION = "electric-ion"
CHEM = "chemical"
NTP = "nuclear-thermal"


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


# ---------------- the general physics vs the legacy model ----------------

def test_general_physics_agrees_with_legacy_on_uniform_args() -> None:
    dry, fuel, n, ue = 260_000.0, 900_000.0, 4, 8.72
    assert staged_delta_v_seq_kms(dry, fuel, (ue,) * n) == pytest.approx(
        staged_delta_v_kms(dry, fuel, n, ue), rel=1e-12
    )
    fwd = staged_fuel_for_dv(260_000.0, 20_000.0, 8_720.0, n)
    seq = staged_fuel_for_dv_seq(260_000.0, 20_000.0, (8_720.0,) * n)
    assert seq == pytest.approx(fwd, rel=1e-12)


def test_mixed_stack_prices_its_honest_capacity() -> None:
    """Ion cruise + NTP landing: the capacity the old single-ue model hid."""
    dry, fuel = 300_000.0, 900_000.0
    uniform = staged_delta_v_kms(dry, fuel, 2, 8.72)
    mixed = staged_delta_v_seq_kms(
        dry, fuel, (41.1, 8.72), (0.85, 0.15)
    )
    assert mixed > uniform, (
        "a 41 km/s cruise stage on 85% of the tank must out-carry uniform NTP"
    )


def test_ship_facade_keeps_the_legacy_numbers_for_uniform_ships() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    final = ship.dry_kg + ship.hold_kg
    assert ship.staged_fuel(final, 16_000.0) == staged_fuel_for_dv(
        final, 16_000.0, ship.ue_ms, ship.stages
    )
    ue_s, thrust_s, stages_s = ship.surface_burn_params()
    assert (ue_s, thrust_s, stages_s) == (ship.ue_ms, ship.thrust_n, ship.stages)
    assert ship.stage_families == ()
    assert ship.cruise_thrust_n == ship.thrust_n


# ---------------- the designed genome lifecycle ----------------

def test_apply_design_builds_a_legal_mixed_stack() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    g = sim.apply_design(ship, {
        "engine": ION, "stages": 2, "engines": 1,
        "stage_engines": [ION, CHEM], "stage_fuel_frac": [0.8, 0.2],
    })
    assert g.is_stage_designed
    assert g.stage_engines == (ION, CHEM)
    assert g.stage_engines[0] == g.engine_name  # the primary invariant
    assert g.stage_fuel_frac == pytest.approx((0.8, 0.2))
    assert g.stage_ue_kms_seq() == pytest.approx((41.1, 4.42))


def test_apply_design_clamps_an_illegal_stage_family_to_the_parents() -> None:
    """The I-1 rule is PER STAGE: a pulse stage proposal at tech 2 clamps."""
    sim = _sim()
    ship = sim.ships["X-1"]
    g = sim.apply_design(ship, {
        "engine": NTP, "stages": 3,
        "stage_engines": [NTP, "nuclear-pulse", CHEM],
    })
    assert g.stage_engines[0] == NTP
    assert g.stage_engines[1] == NTP, "a TRL-3 study stage clamps at tech 2"
    assert g.stage_engines[2] == CHEM  # the legal chemical stage stays


# ---------------- Э3 omission discipline (night 23) -------------------------
# The contract this function always declared is now the code: omitted stage
# fields behave like the component fields -- they INHERIT the parent's stage
# design. Only a UNIFORM parent raises uniform children (its stored stage
# tuples are the EMPTY ones, so the legacy path is bit-identical); a
# designed stack resizes the way mutate() does when the blueprint changes
# the stage count, and stage 0 stays the primary (the invariant).


def _make_designed_parent(sim: SimState, ship_id: str = "X-1"):
    """A parent carrying the standard ion-cruise + NTP-bus design."""
    ship = sim.ships[ship_id]
    ship.genome = sim.apply_design(ship, {
        "engine": ION, "stages": 2, "engines": 2,
        "stage_engines": [ION, NTP], "stage_fuel_frac": [0.85, 0.15],
    })
    return ship


def test_omitted_stage_engines_inherits_the_designed_parents_stack() -> None:
    """Pin (a): a designed parent + a blueprint omitting `stage_engines`
    raises a DESIGNED child on the parent's exact stack and fuel split
    (pre-fix: a uniform child on the blueprint's primary family)."""
    sim = _sim()
    ship = _make_designed_parent(sim)
    g = sim.apply_design(ship, {"engine": ION, "dry_kg": 310_000.0})
    assert g.is_stage_designed
    assert g.stage_engines == (ION, NTP)  # the inheritance is real
    assert g.stage_fuel_frac == pytest.approx((0.85, 0.15))
    assert g.stage_engines[0] == g.engine_name  # the primary invariant
    # Absent, None, an empty list and garbage are the SAME omission class.
    for omit in (None, [], "garbage"):
        g2 = sim.apply_design(ship, {"stage_engines": omit})
        assert g2.is_stage_designed
        assert g2.stage_engines == (ION, NTP)
        assert g2.stage_fuel_frac == pytest.approx((0.85, 0.15))


def test_omitted_stack_resizes_like_mutate_when_stages_change() -> None:
    """A designed stack cannot map 1:1 onto a changed stage count: the
    inheritance grows with the bus (last) family and trims the tail, the
    mutate() discipline; the shares follow and renormalize to 1.0."""
    sim = _sim()
    ship = _make_designed_parent(sim)
    g_up = sim.apply_design(ship, {"stages": 4})
    assert g_up.stage_engines == (ION, NTP, NTP, NTP)  # grow at the landing end
    assert len(g_up.stage_fuel_frac) == 4
    assert sum(g_up.stage_fuel_frac) == pytest.approx(1.0)
    assert g_up.stage_fuel_frac == normalize_fuel_fracs((0.85, 0.15, 0.15, 0.15))
    g_down = sim.apply_design(ship, {"stages": 1})
    assert g_down.stage_engines == (ION,)  # trim the tail
    assert g_down.stage_fuel_frac == (1.0,)
    # A garbage stage count still yields a VALID designed stack (len ==
    # the clamped count the genome itself enforces).
    g_zero = sim.apply_design(ship, {"stages": 0})
    assert g_zero.stages == 1 and g_zero.stage_engines == (ION,)
    g_big = sim.apply_design(ship, {"stages": 9})
    assert g_big.stages == 5 and len(g_big.stage_engines) == 5


def test_omitted_stage_engines_keeps_uniform_children_uniform() -> None:
    """Pin (b): the UNIFORM parent path is bit-identical -- its stored stage
    tuples are empty, so every omission class keeps the child uniform and
    the shares degrade to equal (the witness/golden scenarios live here)."""
    sim = _sim()
    ship = sim.ships["X-1"]  # the uniform seed genome
    omissions = (
        {"engine": ION, "stages": 5, "engines": 3},
        {"stage_engines": []},
        {"stage_engines": None},
        {"stage_engines": "garbage"},
        {"stage_engines": [], "stage_fuel_frac": [0.9, 0.1]},
    )
    for design in omissions:
        g = sim.apply_design(ship, design)
        assert not g.is_stage_designed, design
        assert g.stage_engines == () and g.stage_fuel_frac == ()
        assert len(g.stage_families()) == g.stages


def test_provided_stack_on_a_designed_parent_keeps_the_clamp_discipline() -> None:
    """Pin (c): a PROVIDED stack behaves exactly as before the fix -- the
    per-stage legality clamp reads the PARENT's family at that stage, stage 0
    is the (possibly new, legal) primary -- and omitted shares now inherit
    the parent's split, resized to the provided stage count."""
    sim = _sim()
    ship = _make_designed_parent(sim)
    g = sim.apply_design(ship, {
        "engine": ION, "stages": 3,
        "stage_engines": [ION, "nuclear-pulse", CHEM],
    })
    assert g.stage_engines == (ION, NTP, CHEM), (
        "the TRL-3 study stage clamps to the parent's family at that stage"
    )
    assert g.stage_engines[0] == g.engine_name
    assert g.stage_fuel_frac == normalize_fuel_fracs((0.85, 0.15, 0.15))
    # A legal new primary drives stage 0 (the primary invariant, unchanged).
    g2 = sim.apply_design(ship, {"engine": NTP, "stages": 2,
                                 "stage_engines": [ION, CHEM]})
    assert g2.stage_engines == (NTP, CHEM)


def test_provided_stack_without_shares_inherits_only_a_designed_split() -> None:
    """Pin (d): `stage_fuel_frac` omitted while the stack is provided
    inherits the parent's shares ONLY when the parent carries a designed
    split; a uniform parent (or a designed parent without explicit shares)
    keeps the empty tuple -- equal shares downstream, exactly today's
    default for a designed stack."""
    sim = _sim()
    ship = sim.ships["X-1"]  # uniform parent
    g = sim.apply_design(ship, {"engine": NTP, "stages": 3,
                                "stage_engines": [NTP, CHEM]})
    assert g.is_stage_designed
    assert g.stage_fuel_frac == ()
    assert g.stage_fractions() == (1.0 / 3.0,) * 3
    # A designed parent WITHOUT explicit shares has nothing to hand down.
    ship.genome = sim.apply_design(ship, {"engine": NTP, "stages": 2,
                                          "stage_engines": [NTP, CHEM]})
    assert ship.genome.is_stage_designed and ship.genome.stage_fuel_frac == ()
    g2 = sim.apply_design(ship, {"stage_engines": [NTP, CHEM]})
    assert g2.stage_engines == (NTP, CHEM)
    assert g2.stage_fuel_frac == ()
    assert g2.stage_fractions() == (0.5, 0.5)  # equal shares, the same default


def test_designed_mutation_stays_designed_and_uniform_mutation_stays_uniform() -> None:
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng

    sim = _sim()
    ship = sim.ships["X-1"]
    parent = sim.apply_design(ship, {
        "engine": ION, "stages": 2,
        "stage_engines": [ION, NTP], "stage_fuel_frac": [0.8, 0.2],
    })
    child = parent.mutate(
        DeterministicRng(generator(stream_seed(SEED, "genome:t1"))), 2
    )
    assert child.is_stage_designed
    assert len(child.stage_engines) == child.stages
    assert child.stage_engines[0] == child.engine_name
    assert abs(sum(child.stage_fuel_frac) - 1.0) < 1e-9
    assert min(child.stage_fuel_frac) >= 0.02
    # A uniform parent's children are uniform (and the witness replays).
    seed_g = Genome.seed_genome()
    child_u = seed_g.mutate(
        DeterministicRng(generator(stream_seed(SEED, "genome:t2"))), 2
    )
    assert not child_u.is_stage_designed


def test_designed_build_is_honest_end_to_end(designed_child) -> None:
    """ion cruise + NTP bus: builds, carries the stage plan, prices 40 km/s
    class capacity, keys the maturity of BOTH families, and round-trips.

    Night 25 note: the bus-first launch pricing (the surface stage ignites
    first and the fuel walk runs REVERSED, bus->cruise) is what lets this
    CLASS fly at all -- the redraw chain accepts the reference draw at
    attempt 2 (the pre-fix chain accepted it via the bus-priced non-staged
    ascent; the numbers below are the honest chain's own product)."""
    sim = _sim()
    child = designed_child(sim, "X-1")
    assert child.stage_families == (ION, NTP)
    # TZ-STAGE-OBJECTS slice 3: the hours books live IN the stage objects --
    # engines_n modules per stage; the flat list of a designed ship stays
    # empty (one book, not two).
    assert child.module_s == []
    assert all(
        len(st.module_s) == child.engines for st in child.stage_structs
    )
    assert child.ue_ms == pytest.approx(41_100.0, rel=0.01)  # cruise ue
    assert child.surface_ue_ms == pytest.approx(8_720.0, rel=0.01)  # bus ue
    assert child.thrust_n == pytest.approx(8.88e6, rel=0.01)  # 2 NERVA pods
    # The designed stack's capacity at the born fuel beats the uniform NTP
    # equivalent (the ion cruise stage on 85% of the tank carries more dv).
    uniform_equiv = staged_delta_v_kms(
        child.dry_kg + child.hold_kg, child.fuel_kg, child.stages, 8.72
    )
    assert child.dv_budget_kms() > uniform_equiv
    # The industry produced BOTH stage families (TZ §4.3).
    assert sim.engine_maturity.get(ION) == 1
    assert sim.engine_maturity.get(NTP) == 1
    assert sim.tech_experiments == 1
    # The cost is the component sum x the production loss (per-stage modules
    # paid honestly -- 2 stages x 2 modules of real hardware).
    assert child.dry_kg == pytest.approx(
        child.genome.dry_kg, rel=1e-6
    )
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    c2 = loaded.ships["X-1-c1"]
    assert c2.stage_families == (ION, NTP)
    # The per-stage hours books round-trip bit-for-bit (slice 3).
    assert [list(st.module_s) for st in c2.stage_structs] == [
        list(st.module_s) for st in child.stage_structs
    ]


def test_designed_mother_raises_designed_children_through_plain_designs(designed_child) -> None:
    """Pin (e), end-to-end through the PUBLIC build path: a plain,
    stage-less blueprint (the bot's D0 vocabulary) of a DESIGNED mother
    no longer destroys her stack -- apply_design hands it down, mutate
    continues the designed lineage, the birth guarantee prices the born
    child by the BUS and the ship facade mirrors the genome. Pre-fix the
    child came out uniform on the blueprint's primary family (the
    night-22 E7 execution finding)."""
    sim = _sim()
    mother = designed_child(sim, "X-1")
    assert mother.genome.is_stage_designed
    mother.state = "ORBITING"
    plain = {"engine": ION, "stages": 2, "dry_kg": 300_000.0, "engines": 2}
    child = None
    for _ in range(400):  # the honest channel: mutation redraws on refusal
        mother.hold_kg = 2_000_000.0
        mother.set_tanks(mother.fuel_cap_kg)
        if sim.build_child(mother.id, design=dict(plain)):
            child = sim.ships["X-1-c1-c1"]
            break
    assert child is not None, "the designed mother's plain child must build"
    assert child.genome.is_stage_designed, "the stack was inherited, not zeroed"
    assert len(child.genome.stage_engines) == child.genome.stages
    assert child.genome.stage_engines[0] == child.genome.engine_name
    assert sum(child.genome.stage_fuel_frac) == pytest.approx(1.0)
    assert child.stage_families == child.genome.stage_families()
    # The environment priced the child by the BUS family of her inherited
    # stack (stages=1), not by the blueprint's primary -- the designed-child
    # basis of economy.build_child's birth guarantee. Night 25: the bus-first
    # launch keeps the redraw chain on the reference draws (the grandchild
    # is (ION, NTP), engines 2, stages 2, a fresh bus).
    bus = child.genome.stage_engines[-1]
    assert child.surface_ue_ms == pytest.approx(
        engine(bus).ue_kms * 1000.0, rel=1e-9
    )


def test_chemical_bus_honestly_refuses_a_heavy_stack_on_a_heavy_world() -> None:
    """The birth guarantee prices the BUS stage on the full "as built" stack:
    one RS-25 cannot lift a 300 t dry probe plus its landing pool off a
    6.25 m/s^2 world -- the honest refusal the old single-ue model never
    surfaced (it priced landing with the CRUISE family's exhaust)."""
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    design = {
        "engine": ION, "stages": 2, "dry_kg": 300_000.0, "engines": 1,
        "stage_engines": [ION, CHEM], "stage_fuel_frac": [0.85, 0.15],
        # B-1 (canon 21.4, 2026-12-49): the deliberate legacy declaration
        # -- lets the heavy-stack verdict under test fire as pinned
        "stage_tank_kinds": ["storable", "storable"],
    }
    refusals = 0
    for _ in range(120):
        ship.hold_kg = 2_000_000.0
        ship.set_tanks(ship.fuel_cap_kg)
        if not sim.build_child(ship.id, design=dict(design)):
            refusals += 1
    assert refusals > 0, "the chem bus must honestly refuse sometimes"
    assert ship.last_result in ("too_heavy_to_lift", "child_stranded",
                                "design_invalid:delta_v_short")


def test_assembly_refuses_two_families_inside_one_stage() -> None:
    from vnp_sim.engineering.probe import build_vn_probe

    b = build_vn_probe(300_000.0, NTP, 2, 450_000.0, 2, 1,
                       (ION, CHEM), (0.85, 0.15))
    assert b.validate() == []  # between-stage mixing is legal
    # Forge one unattributed component: the validator refuses it honestly.
    from vnp_sim.engineering.components import engine_component

    rogue = engine_component("rogue", CHEM, 3_525.0)  # no stage_index
    b.components.append(rogue)
    codes = [v.code for v in b.validate()]
    assert "engine_ambiguous" in codes


def test_designed_blueprint_fingerprints_differ_by_stage_plan() -> None:
    sim = _sim()
    ship = sim.ships["X-1"]
    g1 = sim.apply_design(ship, {"engine": ION, "stages": 2,
                                 "stage_engines": [ION, NTP]})
    g2 = sim.apply_design(ship, {"engine": ION, "stages": 2,
                                 "stage_engines": [ION, CHEM]})
    g3 = sim.apply_design(ship, {"engine": ION, "stages": 2,
                                 "stage_engines": [ION, NTP],
                                 "stage_fuel_frac": [0.9, 0.1]})
    assert design_fingerprint(g1) != design_fingerprint(g2)
    assert design_fingerprint(g1) != design_fingerprint(g3), (
        "the fuel split is part of the proven configuration"
    )


def test_uniform_genome_dict_stays_byte_identical() -> None:
    """The legacy as_dict keys (witness pins the event payloads)."""
    g = Genome.seed_genome()
    d = g.as_dict()
    assert "stage_engines" not in d and "stage_fuel_frac" not in d
    designed = Genome(seed_genome_defaults(), stages=2, stage_engines=(NTP, CHEM))
    dd = designed.as_dict()
    assert dd["stage_engines"] == [NTP, CHEM]


def seed_genome_defaults() -> float:
    return Genome.seed_genome().dry_kg


def test_provided_stack_with_garbage_stages_is_total() -> None:
    """Night 23 (F6 totality guard): the stages clamp (STAGES_MIN..MAX)
    applies to the PROVIDED path too -- a design carrying stage_engines
    with stages <= 0 crashed on fams[0] and stages > STAGES_MAX produced a
    tuple disagreeing with its own count. apply_design is TOTAL: garbage
    clamps into the band, no exception escapes."""
    from vnp_sim.universe.genome import STAGES_MAX, STAGES_MIN
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=20261212)
    mom = sim.spawn_ship("G-1", "sol", "sol-p1", is_bot=False)
    for garbage in (0, -3, 99):
        design = {
            "engine": "nuclear-thermal",
            "stages": garbage,
            "stage_engines": ["nuclear-thermal", "chemical"],
        }
        child = sim.apply_design(mom, design)  # must not raise
        assert STAGES_MIN <= child.stages <= STAGES_MAX
        assert len(child.stage_engines) == child.stages if child.is_stage_designed else True
