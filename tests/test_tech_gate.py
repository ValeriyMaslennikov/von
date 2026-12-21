"""PHASE 10 slice 2 (TZ-SIM-DEEPENING §1, PROPULSION_REALISM.md §5): the
technology gate EARNED from PROVEN experiments.

Pinned here: milestones alone no longer open a design-study drive (the
Orion pulse study needs stars/generations AND a proven experimental track
record); a successful world-validated designed build is the ONLY thing that
counts as one proven experiment (refused blueprints and design-less
photocopies do not); the per-family maturity ledger follows what the
industry actually produced; the ladder is observable (evolution_report,
gated design_guide.tech_progress) without leaking into the kernel
observation.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import vnp_sim.ai as ai_pkg
from vnp_sim.universe.genome import TECH_EXP_T3, TECH_EXP_T4, tech_level
from vnp_sim.universe.propulsion import ENGINES, engine
from vnp_sim.universe.sim import SimState

SEED = 20261212

PULSE = "nuclear-pulse"  # the tier-3 Orion STUDY (TRL 3)
FUSION = next(e.name for e in ENGINES.values() if e.tier == 4)


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def _milestones(sim: SimState, stars: int = 3, gens: int = 6) -> None:
    """Give the fleet its STARS/GENERATIONS milestones (the gate's first leg).

    tech_level counts the stars the fleet is CURRENTLY spread across (each
    ship's star_id, the same public fact the gateway shows) and the deepest
    generation, so the harness spawns one ship per star. Nothing else is
    touched: the ONLY difference between the paired assertions below is the
    proven-experiment ledger.
    """
    catalog = [s.id for s in sim.stars.values()]
    need = stars - 1
    for i in range(need):
        sid = catalog[i + 1]  # skip the home star (already occupied)
        sim.spawn_ship(f"X-m{i}", sid, f"{sid}-p1", is_bot=False)
    for s in sim.ships.values():
        s.gen = gens


def _prove(sim: SimState, n: int, design: dict | None = None) -> None:
    """Perform n SUCCESSFUL designed builds from an orbiting, stocked parent.

    Each attempt draws a fresh mutation (build_attempts), so an attempt may
    honestly refuse (design_invalid:*): the harness retries and the counter
    must move ONLY on the successes (that is pinned by construction here --
    and asserted explicitly in the dedicated refusal test below).

    Э2 (TZ-MULTISTAGE-TECH §4.2): an EXPERIMENT is a NEW proven
    configuration, so the harness varies the blueprint per success (dry
    step inside the buildable band, keyed by the children count so retries
    never repeat a proven fingerprint). The tests' intent is unchanged:
    n successful builds == n proven experiments.
    """
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    if design is None:
        design = {"stages": 4, "dry_kg": 260000.0, "engines": 2}
    successes = 0
    for _ in range(600):
        if successes >= n:
            return
        ship.hold_kg = 2_000_000.0  # keep the industry stocked
        ship.set_tanks(ship.fuel_cap_kg)  # ...and the tank full (children
        # are endowed 40% of the parent's fuel per build)
        varied = dict(design)
        varied["dry_kg"] = float(varied.get("dry_kg", 260000.0)) + 1000.0 * (
            ship.children % 40
        )
        if sim.build_child(ship.id, design=varied):
            successes += 1
    raise AssertionError(f"only {successes}/{n} builds landed in 600 attempts")


# ---------------- the gate itself ----------------


def test_milestones_alone_do_not_open_the_pulse_study() -> None:
    sim = _sim()
    _milestones(sim, stars=3, gens=6)
    assert tech_level(sim) == 2, (
        "stars+generations are NECESSARY but not SUFFICIENT: no proven "
        "experiments, no study drive"
    )
    ship = next(iter(sim.ships.values()))
    g = sim.apply_design(ship, {"engine": PULSE})
    assert engine(g.engine_name).tier <= 2, (
        "the I-1 firewall clamps a pulse proposal at an unproven tier 2"
    )


def test_tier3_opens_on_milestones_plus_proven_experiments() -> None:
    sim = _sim()
    _milestones(sim, stars=3, gens=6)
    _prove(sim, TECH_EXP_T3 - 1)
    assert tech_level(sim) == 2, "one experiment short of the threshold"
    _prove(sim, 1)
    assert sim.tech_experiments == TECH_EXP_T3
    assert tech_level(sim) == 3, "milestones + a proven record open the study"
    ship = next(iter(sim.ships.values()))
    g = sim.apply_design(ship, {"engine": PULSE})
    assert g.engine_name == PULSE, "an EARNED study drive passes the clamp"
    # END-TO-END: the fleet can now actually PRINT a pulse child (a pulse
    # design closes the 20 km/s mission with its 40 km/s exhaust and lifts
    # on its 6 MN cluster).
    ship.state = "ORBITING"
    ok = False
    for _ in range(200):
        ship.hold_kg = 2_000_000.0
        if sim.build_child(ship.id, design={"engine": PULSE, "stages": 4,
                                            "dry_kg": 260000.0, "engines": 2}):
            ok = True
            break
    assert ok, "an earned study drive must be printable end-to-end"
    child = sim.ships[f"{ship.id}-c{ship.children}"]
    assert engine(child.engine_name).tier == 3, (
        "the industry produced what was designed: a tier-3 study craft"
    )
    assert sim.engine_maturity.get(PULSE) == 1


def test_tier4_needs_its_own_deeper_record() -> None:
    sim = _sim()
    _milestones(sim, stars=5, gens=12)
    _prove(sim, TECH_EXP_T3)
    assert tech_level(sim) == 3, "the tier-3 record does not carry into tier 4"
    _prove(sim, TECH_EXP_T4 - TECH_EXP_T3)
    assert tech_level(sim) == 4
    ship = next(iter(sim.ships.values()))
    g = sim.apply_design(ship, {"engine": FUSION})
    assert g.engine_name == FUSION


def test_experiments_short_of_threshold_keep_tier4_locked() -> None:
    sim = _sim()
    _milestones(sim, stars=5, gens=12)
    _prove(sim, TECH_EXP_T3 + 8)
    assert tech_level(sim) == 3, (
        "a tier-3-sized record is not a tier-4 record (32 required)"
    )


# ---------------- what counts as a proven experiment ----------------


def test_refused_blueprint_is_not_an_experiment() -> None:
    sim = _sim()
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    # A deliberately unbuildable blueprint (the hull budget cannot close).
    bad = {"dry_kg": 100000.0, "engines": 8, "stages": 5,
           "rover_count": 4, "hold_frac": 2.0, "fuel_frac": 1.6}
    ship.hold_kg = 2_000_000.0
    assert not sim.build_child(ship.id, design=dict(bad))
    assert ship.last_result.startswith("design_invalid")
    assert sim.tech_experiments == 0, "a refusal produced no hardware"
    assert sim.engine_maturity == {}


def test_designless_build_is_a_photocopy_not_an_experiment() -> None:
    sim = _sim()
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    ship.hold_kg = 2_000_000.0
    successes = 0
    for _ in range(200):
        ship.hold_kg = 2_000_000.0
        if sim.build_child(ship.id, design=None):
            successes += 1
            break
    assert successes == 1, "a plain seed-like build must land"
    assert sim.tech_experiments == 0, "no blueprint, no experiment"


def test_engine_maturity_follows_the_childs_family() -> None:
    sim = _sim()
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    _prove(sim, 3, design={"engine": "nuclear-thermal", "stages": 4,
                           "dry_kg": 260000.0, "engines": 2})
    assert sim.tech_experiments == 3
    # The ledger keys what the industry ACTUALLY produced (the child's
    # post-clamp/mutation family, which may legitimately differ from the
    # proposed one -- replication noise redraws the drive 30% of the time).
    assert sum(sim.engine_maturity.values()) == 3
    assert all(k in ENGINES for k in sim.engine_maturity)
    assert tech_level(sim) == 2  # milestones untouched: baseline builds alone


def test_ion_birth_needs_a_stocked_parent_and_refusals_do_not_count() -> None:
    """The birth guarantee (owner decision 2026-12-07: viability = land +
    ascend) prices the ion child's honest tickets: a NEXT-C cluster lifts a
    260 t stack only with a full propellant load, so a STOCKED parent can
    print an ion child while a DRAINED one is honestly refused -- and the
    refusal produces no hardware for the technology ledger.
    """
    sim = _sim()
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    ion_design = {"engine": "electric-ion", "stages": 4,
                  "dry_kg": 260000.0, "engines": 2}
    # 1. the honest refusal branch: a drained parent cannot feed the child.
    ship.hold_kg = 2_000_000.0
    ship.set_tanks(10_000.0)
    assert not sim.build_child(ship.id, design=dict(ion_design))
    assert ship.last_result in ("too_heavy_to_lift", "child_stranded")
    assert sim.tech_experiments == 0
    assert sim.engine_maturity == {}
    # 2. the stocked branch: an ion-DESIGN child prints, and the ledger keys
    # the family that was actually produced (mutation may redraw the drive
    # within the EXISTING set -- a tier-2 fleet never produces a study drive).
    ok = False
    for _ in range(400):
        ship.hold_kg = 2_000_000.0
        ship.set_tanks(ship.fuel_cap_kg)
        if sim.build_child(ship.id, design=dict(ion_design)):
            ok = True
            break
    assert ok, "a stocked industry must be able to print an ion-design child"
    assert sim.tech_experiments == 1
    assert sum(sim.engine_maturity.values()) == 1
    produced = next(iter(sim.engine_maturity))
    assert engine(produced).tier <= 2, (
        "mutation stays inside the earned technology (I-1 through mutate)"
    )


# ---------------- observability (viewer / gateway / gated AI) ----------------


def test_tech_progress_view_matches_the_gate() -> None:
    sim = _sim()
    _milestones(sim, stars=3, gens=6)
    _prove(sim, TECH_EXP_T3)
    tp = sim.tech_progress()
    assert tp["tier"] == 3
    assert tp["experiments_proven"] == TECH_EXP_T3
    assert tp["experiments_required"]["tier_3"] == TECH_EXP_T3
    assert tp["experiments_required"]["tier_4"] == TECH_EXP_T4
    assert tp["milestones"]["generations"] >= 6
    assert set(tp["engine_maturity"]) <= set(ENGINES.keys())
    # the evolution report carries the same single-source numbers
    rep = sim.evolution_report()
    assert rep["tech_experiments"] == TECH_EXP_T3
    assert rep["tech_level"] == 3


def test_design_guide_tech_progress_is_gated(monkeypatch) -> None:
    monkeypatch.setattr(ai_pkg, "AI_RUNTIME", True)
    from vnp_sim.ai.protocol import build_observation

    sim = _sim()
    ship = next(iter(sim.ships.values()))
    ship.ai_memory = {}
    obs = build_observation(sim, ship)
    tp = obs["design_guide"]["tech_progress"]
    assert tp["tier"] == 2 and tp["experiments_proven"] == 0
    # the KERNEL observation never carries it (gate discipline, §58.8)
    assert "design_guide" not in sim._bot_observation(ship)


def test_ship_built_event_flags_experiments() -> None:
    sim = _sim()
    ship = next(iter(sim.ships.values()))
    ship.state = "ORBITING"
    _prove(sim, 1)  # one successful designed build (retries past refusals)
    ship.hold_kg = 2_000_000.0
    successes = 0
    for _ in range(200):
        ship.hold_kg = 2_000_000.0
        if sim.build_child(ship.id, design=None):
            successes += 1
            break
    assert successes == 1
    built = [e for e in sim.drain_events() if e["event"] == "SHIP_BUILT"]
    assert [e["experiment"] for e in built] == [True, False]


# ---------------- witness-scale honesty ----------------


def test_fresh_fleet_gate_is_unchanged() -> None:
    """A fresh fleet (no milestones, no experiments) stays at baseline tier 2
    -- the witness scenario never crosses the gate, so its determinism hash
    is untouched by this slice."""
    sim = _sim()
    assert sim.tech_experiments == 0
    assert tech_level(sim) == 2
