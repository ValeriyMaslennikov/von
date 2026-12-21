"""PHYS stage 11 (2026-12-07): bench acceptance tests of fresh drive stacks.

spec §16 ("Испытания и контроль качества"): a component passes tests BEFORE
installation; the outcome is NOT guaranteed; the controller can detect the
defect (telemetry) and decide -- refit a new module or accept the degraded
one. The defect is MEASURED at the bench (worn hours on a fresh module),
never invented mid-flight; the bench propellant is real mass (Meshchersky
F/ue * t); the verdict is deterministic through the seed-derived rng stream
(invariant I-4, replay test 15).
"""

from __future__ import annotations

import pytest

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.propulsion import (
    BENCH_BURN_S,
    BENCH_DEFECT_NOVELTY,
    BENCH_DEFECT_P_BASE,
    BENCH_P_CAP,
    BENCH_WEAR_MAX,
    BENCH_WEAR_MIN,
    BUILD_LOSS_FACTOR,
    ENGINE_FAIL_FRACTION,
    ENGINES,
    bench_acceptance,
    bench_defect_p,
)
from vnp_sim.universe.sim import SimState

# enough hold stock for any mutated child's honest build price (the same
# margin the fleet-limit test uses: 1.7 x the seed bus, x the build loss)
# REALISM: covers the 260 t seed blueprint (325 t price) + 10% jitter
CHILD_STOCK_KG = 1.1 * 260_000.0 * BUILD_LOSS_FACTOR


def _rng(stream: str) -> DeterministicRng:
    return DeterministicRng(generator(stream_seed(42, stream)))


def _fire(available: float, stream: str = "bench:test") -> dict:
    eng = ENGINES["nuclear-pulse"]
    return bench_acceptance(
        thrust_n=eng.thrust_kn * 1000.0,
        ue_ms=eng.exhaust_velocity_ms,
        rated_burn_s=eng.rated_burn_s,
        fuel_available_kg=available,
        defect_p=bench_defect_p(0, 2),
        rng=_rng(stream),
    )


# ---------------- the burn is honest physics ----------------

def test_bench_burn_is_meshchersky_propellant() -> None:
    eng = ENGINES["nuclear-pulse"]
    requested = eng.thrust_kn * 1000.0 / eng.exhaust_velocity_ms * BENCH_BURN_S
    rep = _fire(available=1e9)
    assert rep["requested_kg"] == pytest.approx(requested)
    assert rep["burn_kg"] == pytest.approx(requested)
    assert rep["complete"]


def test_short_tank_means_incomplete_bench() -> None:
    rep = _fire(available=10.0)  # far below the requested static fire
    assert rep["burn_kg"] == pytest.approx(10.0)
    assert not rep["complete"]


def test_same_seed_same_verdict() -> None:
    a = _fire(available=1e9, stream="bench:replay")
    b = _fire(available=1e9, stream="bench:replay")
    assert a == b


# ---------------- the defect is bounded and measured ----------------

def test_defect_wear_bounded_below_hard_failure() -> None:
    rated = ENGINES["nuclear-pulse"].rated_burn_s
    seen_defect = False
    for i in range(400):
        rep = _fire(available=1e9, stream=f"bench:bounds{i}")
        if rep["defect"]:
            seen_defect = True
            assert BENCH_WEAR_MIN * rated <= rep["wear_s"] <= BENCH_WEAR_MAX * rated
        else:
            assert rep["wear_s"] == 0.0
        # a bench-defective module still passes the hard-failure line: it can
        # enter service degraded (the controller decides per spec §16)
        assert rep["wear_s"] < ENGINE_FAIL_FRACTION * rated
    assert seen_defect  # over 400 draws the ~10% odds must hit at least once


def test_defect_probability_from_causes_not_dice() -> None:
    # baseline at tech 2, zero novelty
    assert bench_defect_p(0, 2) == pytest.approx(BENCH_DEFECT_P_BASE)
    # every mutated design field raises the odds measurably
    assert bench_defect_p(10, 2) == pytest.approx(
        BENCH_DEFECT_P_BASE * (1.0 + BENCH_DEFECT_NOVELTY * 10)
    )
    # industry above the seed baseline (tech 3) halves them
    assert bench_defect_p(0, 3) == pytest.approx(BENCH_DEFECT_P_BASE / 2.0)
    # the odds are capped: the bench may be unlucky, never rigged
    assert bench_defect_p(10_000, 2) == pytest.approx(BENCH_P_CAP)


def test_incomplete_bench_doubles_the_odds() -> None:
    """A blind (fuel-starved) bench is worth less than a full one (§16)."""
    eng = ENGINES["nuclear-pulse"]
    hits_full = 0
    hits_partial = 0
    for i in range(400):
        full = bench_acceptance(
            thrust_n=eng.thrust_kn * 1000.0,
            ue_ms=eng.exhaust_velocity_ms,
            rated_burn_s=eng.rated_burn_s,
            fuel_available_kg=1e9,
            defect_p=0.25,
            rng=_rng(f"bench:partial-a{i}"),
        )
        partial = bench_acceptance(
            thrust_n=eng.thrust_kn * 1000.0,
            ue_ms=eng.exhaust_velocity_ms,
            rated_burn_s=eng.rated_burn_s,
            fuel_available_kg=1.0,  # tank nearly dry: the fire is cut short
            defect_p=0.25,
            rng=_rng(f"bench:partial-b{i}"),
        )
        hits_full += int(full["defect"])
        hits_partial += int(partial["defect"])
    # the same p=0.25 doubled to 0.5 on the partial bench: the defect rate
    # roughly doubles (statistical assertion over paired draws, ~3sigma gap)
    assert hits_partial > hits_full + 40


# ---------------- the sim runs the bench at birth and at refit ----------------

def _sim() -> SimState:
    return SimState.create(42)


def _ship(sim: SimState, sid: str = "b1"):
    planet = str(sim._intel["planets"][0]["id"])
    return sim.spawn_ship(sid, "sol", planet, is_bot=False)


def test_built_child_carries_bench_hours() -> None:
    sim = _sim()
    parent = _ship(sim, "mother")
    parent.hold_kg = CHILD_STOCK_KG
    parent.set_tanks(parent.fuel_cap_kg)
    ok = False
    for _ in range(12):  # honest NTP mutations: refused drafts redraw
        if sim.build_child(parent.id):
            ok = True
            break
    assert ok
    child = sim.ships[f"{parent.id}-c1"]
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
    assert ev and ev[0]["child_id"] == child.id
    data = ev[0]
    assert data["bench_burn_kg"] > 0.0
    assert data["bench_complete"]
    rated = child.engine.rated_burn_s
    if data["bench_defect"]:
        assert BENCH_WEAR_MIN * rated <= child.engine_s <= BENCH_WEAR_MAX * rated
        assert data["bench_hours"] == pytest.approx(child.engine_hours, rel=1e-6)
    else:
        assert child.engine_s == pytest.approx(0.0)
    # the child's pilot sees the defect in honest telemetry (§16: detect)
    view = child.to_view(sim.tick, sim)
    assert view["engine_hours"] == pytest.approx(child.engine_hours, rel=1e-6)
    assert view["engine_rated_hours"] > 0.0


def test_bench_burn_is_deterministic_per_child() -> None:
    """Replay (spec test 15): same seed -> the same bench verdict."""
    burn_a: list[float] = []
    wear_a: list[float] = []
    for _run in range(2):
        sim = _sim()
        parent = _ship(sim, "mother")
        parent.hold_kg = CHILD_STOCK_KG
        parent.set_tanks(parent.fuel_cap_kg)
        ok = False
        for _ in range(12):  # honest NTP mutations: refused drafts redraw
            if sim.build_child(parent.id):
                ok = True
                break
        assert ok
        ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
        burn_a.append(float(ev[0]["bench_burn_kg"]))
        wear_a.append(float(ev[0]["bench_hours"]))
    assert burn_a[0] == pytest.approx(burn_a[1])
    assert wear_a[0] == pytest.approx(wear_a[1])


def test_refit_module_is_benched_too() -> None:
    sim = _sim()
    ship = _ship(sim, "r1")
    rated = ENGINES[ship.engine_name].rated_burn_s
    ship.engine_s = ENGINE_FAIL_FRACTION * rated
    ship.hold_kg = sim._refit_cost_kg(ship)
    fuel0 = ship.fuel_kg
    assert sim.refit_drive(ship.id)
    ev = [e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"]
    assert ev and ev[0]["bench_burn_kg"] > 0.0
    assert ship.fuel_kg == pytest.approx(fuel0 - ev[0]["bench_burn_kg"])
    assert ship.engine_s == pytest.approx(ev[0]["bench_hours"] * 3600.0)
    assert not ship.engine_worn_out  # a bench defect never grounds on birth
