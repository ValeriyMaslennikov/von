"""P2-T1: Event Scheduler — chronological order, determinism, honesty.

Acceptance (phase_plan_1_3.md P2-T1): chronological release; priority then
FIFO tie-breaks; cancel/reschedule with lazy tombstones; deterministic double
runs; no wall clock in the module (I-5, style of test_no_random_outside_rng);
domain-agnostic core (the layer gate enforces the import direction).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vnp_sim.core.events import EventBus
from vnp_sim.core.scheduler import (
    EventBusBridge,
    EventScheduler,
    SimEventRecord,
    adaptive_step,
)

MODULE_SRC = (
    Path(__file__).resolve().parents[1] / "vnp_sim" / "core" / "scheduler.py"
).read_text(encoding="utf-8")


# ---------------- chronological order ----------------
def test_release_is_chronological() -> None:
    s = EventScheduler()
    for t in (500, 100, 300, 200, 400):
        s.schedule(t, 100, "test", "tick_x", {"t": t})
    released = s.advance_to(1000)
    assert [r.t_min for r in released] == [100, 200, 300, 400, 500]
    assert s.now == 1000
    assert len(s) == 0


def test_tie_break_priority_then_fifo() -> None:
    s = EventScheduler()
    a = s.schedule(10, 50, "test", "kind_a")
    b = s.schedule(10, 10, "test", "kind_b")
    c = s.schedule(10, 50, "test", "kind_c")
    d = s.schedule(10, 10, "test", "kind_d")
    released = s.advance_to(10)
    # time equal -> priority (smaller first) -> seq FIFO:
    assert [r.id for r in released] == [b, d, a, c]


def test_due_is_non_destructive() -> None:
    s = EventScheduler()
    s.schedule(5, 100, "test", "kind")
    s.schedule(15, 100, "test", "kind")
    first = s.due(10)
    second = s.due(10)
    assert [r.t_min for r in first] == [5]
    assert first == second  # peeking twice changes nothing
    assert len(s) == 2 and s.next_time() == 5
    released = s.advance_to(10)
    assert len(released) == 1 and s.next_time() == 15


def test_next_time_skips_cancelled() -> None:
    s = EventScheduler()
    dead = s.schedule(5, 100, "test", "kind")
    alive = s.schedule(9, 100, "test", "kind")
    s.cancel(dead)
    assert s.next_time() == 9
    released = s.advance_to(20)
    assert [r.id for r in released] == [alive]
    assert s._tombstones == set()  # lazily cleaned on release


# ---------------- cancel / reschedule (§6.3) ----------------
def test_cancel_removes_exactly_one_event() -> None:
    s = EventScheduler()
    keep = s.schedule(10, 100, "test", "kind")
    gone = s.schedule(20, 100, "test", "kind")
    s.cancel(gone)
    with pytest.raises(KeyError):
        s.cancel(gone)  # already cancelled
    released = s.advance_to(30)
    assert [r.id for r in released] == [keep]


def test_non_cancellable_event_is_physically_fixed() -> None:
    s = EventScheduler()
    fixed = s.schedule(10, 100, "test", "arrival", cancellable=False)
    with pytest.raises(ValueError, match="not cancellable"):
        s.cancel(fixed)
    with pytest.raises(ValueError, match="not reschedulable"):
        s.reschedule(fixed, 50)
    assert [r.id for r in s.advance_to(10)] == [fixed]


def test_reschedule_moves_and_keeps_fifo_seq() -> None:
    s = EventScheduler()
    moved = s.schedule(100, 100, "test", "kind")
    other = s.schedule(150, 100, "test", "kind")
    seq_before = s._records[moved].seq
    s.reschedule(moved, 150)
    record = s._records[moved]
    assert record.t_min == 150 and record.seq == seq_before
    # same (t, priority): the moved event releases by its ORIGINAL seq (FIFO
    # order preserved across the move):
    released = s.advance_to(200)
    assert [r.id for r in released] == [moved, other]


def test_reschedule_into_past_rejected() -> None:
    s = EventScheduler()
    eid = s.schedule(200, 100, "test", "kind")
    s.advance_to(120)  # the event stays live (t=200 > 120)
    with pytest.raises(ValueError, match="past"):
        s.reschedule(eid, 110)


def test_reschedule_to_same_time_is_a_noop() -> None:
    s = EventScheduler()
    eid = s.schedule(100, 100, "test", "kind")
    s.reschedule(eid, 100)
    assert len(s._heap) == 1  # no tombstoned duplicate entry


# ---------------- causality (§6.6) ----------------
def test_no_scheduling_in_the_past() -> None:
    s = EventScheduler()
    s.advance_to(500)
    with pytest.raises(ValueError, match="past"):
        s.schedule(499, 100, "test", "kind")
    # scheduling exactly at now is legal:
    assert s.schedule(500, 100, "test", "kind")


def test_time_never_moves_backwards() -> None:
    s = EventScheduler()
    s.advance_to(100)
    assert s.advance_to(50) == []
    assert s.now == 100


# ---------------- determinism (I-3) ----------------
def test_double_run_releases_identically() -> None:
    def run() -> list[tuple[str, int, int, str]]:
        s = EventScheduler()
        ids: dict[str, str] = {}
        for i, (t, p) in enumerate(
            [(10, 1), (10, 1), (10, 0), (30, 5), (20, 7), (10, 2), (30, 5)]
        ):
            ids[f"k{i}"] = s.schedule(t, p, "test", "kind", {"i": i})
        s.cancel(ids["k3"])
        s.reschedule(ids["k4"], 40)
        s.advance_to(15)  # releases t=10 events; t=20/25/30/40 stay live
        s.reschedule(ids["k6"], 25)
        return [(r.id, r.t_min, r.priority, r.kind) for r in s.advance_to(100)]

    assert run() == run()


def test_records_are_immutable_data() -> None:
    import dataclasses

    record = SimEventRecord("e", 5, 1, 0, "test", "kind")
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.t_min = 9  # type: ignore[misc]


# ---------------- processing rules (§6.3) ----------------
def test_handler_order_kind_then_catchall() -> None:
    s = EventScheduler()
    calls: list[str] = []
    s.register_handler("kind_a", lambda r: calls.append("a1"))
    s.register_handler("*", lambda r: calls.append(f"*:{r.kind}"))
    s.register_handler("kind_a", lambda r: calls.append("a2"))
    s.schedule(1, 100, "test", "kind_a")
    s.schedule(2, 100, "test", "kind_b")
    s.advance_to(10)
    assert calls == ["a1", "a2", "*:kind_a", "*:kind_b"]


# ---------------- EventBus bridge ----------------
def test_bridge_publishes_released_records_as_sim_events() -> None:
    scheduler = EventScheduler()
    bus = EventBus()
    seen: list[object] = []
    bus.subscribe(seen.append)
    EventBusBridge(scheduler, bus, episode_id="ep-1")
    scheduler.schedule(42, 100, "universe:warp", "DEPOSIT_CELL_DEPLETED", {"cell": 7})
    scheduler.advance_to(50)
    assert len(seen) == 1
    event = seen[0]
    assert event.kind == "DEPOSIT_CELL_DEPLETED"  # type: ignore[attr-defined]
    assert event.episode_id == "ep-1"  # type: ignore[attr-defined]
    assert event.tick == 42  # exact global time, not the advance window  # type: ignore[attr-defined]
    assert event.data["source"] == "universe:warp"  # type: ignore[attr-defined]


# ---------------- I-5: no wall clock in the module ----------------
def test_scheduler_has_no_wall_clock() -> None:
    for banned in ("time.time", "time.monotonic", "datetime", "perf_counter"):
        assert banned not in MODULE_SRC, f"I-5 violation: {banned} in scheduler"


# ---------------- adaptive step (§6.5; P2-T4) ----------------
def test_adaptive_step_lands_exactly_on_scheduled_event() -> None:
    assert adaptive_step(0, 10_000, 1_000) == 1_000
    # walking lands ON the event tick (never past it), then moves on:
    now, landings = 0, []
    while now < 10_000:
        h = adaptive_step(now, 10_000, 1_000)
        landings.append(h)
        now = h
    assert now == 10_000
    assert landings.count(1_000) == 1  # the event tick was a landing


def test_adaptive_step_shrinks_near_a_boundary() -> None:
    # a characteristic boundary (e.g. a sol phase change) sits 37 ticks away;
    # the stability limit allows 100: the step shrinks to 37 and lands ON the
    # discontinuity instead of crossing it (§6.5 "автоматически уменьшает").
    assert adaptive_step(1000, 10_000, None, (1037,), stability=100) == 1037
    # ...and after the boundary the walk returns to the capped stride:
    assert adaptive_step(1037, 10_000, None, (), stability=100) == 1137


def test_adaptive_step_respects_stability_cap() -> None:
    now = 0
    while now < 10_000:
        h = adaptive_step(now, 10_000, 999_999, stability=500)
        assert h - now <= 500  # never takes a numerically unstable leap
        now = h
    assert now == 10_000


def test_adaptive_step_ignores_stale_horizons_and_always_progresses() -> None:
    # horizons <= now are not bounds (an event due NOW must be RELEASED, not
    # planned around); the floor guarantees progress on degenerate inputs:
    assert adaptive_step(100, 10_000, 40) == 10_000  # scheduled stale -> target
    assert adaptive_step(100, 10_000, 40, (99,), stability=1) == 101
    assert adaptive_step(100, 10_000, None, (100, 90)) == 10_000
    assert adaptive_step(100, 200, None, (), stability=0) == 101  # cap floored
    with pytest.raises(ValueError):
        adaptive_step(100, 100, None)  # empty window is a caller bug


def test_walk_releases_every_event_at_its_own_tick() -> None:
    """§6.6 simultaneity scan: no significant event is ever crossed."""
    s = EventScheduler()
    ticks = [17, 40, 250, 251, 999, 1_000, 1_733, 5_000, 9_999, 10_000]
    for i, t in enumerate(ticks):
        s.schedule(t, i % 3, "test", "kind", {"t": t})
    now, landings = 0, []
    while now < 10_000:
        h = adaptive_step(now, 10_000, s.next_time(), stability=250)
        released = s.advance_to(h)
        for r in released:
            assert r.t_min == h  # released exactly AT its tick, never crossed
        landings.append(h)
        now = h
    assert now == 10_000
    assert set(ticks) <= set(landings)  # every event tick was a landing
    assert len(s) == 0


def test_universe_transits_ride_the_scheduler_and_arrive_exactly() -> None:
    """The analytic walk lands on a transit arrival exactly; no due events lag."""
    import vnp_sim.universe.sim as simmod
    from vnp_sim.universe.bots import load_bot_class
    from vnp_sim.universe.sim import SimState

    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    sim.spawn_bot_ship(Bot)
    ship = next(iter(sim.ships.values()))
    # family-agnostic mechanics: the earned pulse drive flies the Sol hop
    ship.engine_name = "nuclear-pulse"
    # N54 (dated scene tune): the kernel's founding endowment moved to
    # FULL tanks (reproduction.py -- the V-19 bootstrap re-derivation),
    # and the full-endowment bot's honest first move at the legacy anchor
    # is the HOP, not the landing -- this SCHEDULER-MECHANICS scene needs
    # the LANDED branch for its white-box ascend-then-hop program, so the
    # fixture pins the tank at the legacy 0.75 level (675 t of the 900 t
    # cap) the scene was reconciled on in N53; the founding flow itself
    # is pinned in test_first_departure/test_universe_real.
    ship.set_tanks(675_000.0)
    sim.step(ticks=2400)  # bench-style setup: the probe lands with its rover
    assert ship.state == "LANDED"
    # launch an honest transit through the public API: ascend first
    # (recall: depot load + ISRU top-off + the real ascent burn), then hop.
    # N53 (V-19, dated): the FULL tank strands the craft under the fly
    # book's post-climb verdict (the leftover covers neither the return
    # ticket nor a hop) -- the scene places the honest SELF-CONSISTENT
    # program tank first (the test_orbit_strand pin_b fixed point:
    # T = fly_ascent(dry + hold + T) + land x 1.08), then ascends.
    from vnp_sim.universe.propulsion import (
        surface_burn_ticket,
        surface_burn_ticket_ignition,
    )
    from vnp_sim.universe.sim import low_orbit_speed_ms, surface_gravity_ms2

    _planet = sim.planet(ship.planet_id)
    _ue, _thrust, _st = ship.surface_burn_params()
    _v = low_orbit_speed_ms(_planet)
    _g = surface_gravity_ms2(_planet)
    _land = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, _v, _thrust, _g, _ue, _st,
        phase="landing",
    )
    _post = _land[1] * (1.0 + ship.tank_leak_frac) * 1.08
    _t = 200_000.0
    for _ in range(80):
        _tk = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + _t, _v, _thrust, _g, _ue, _st,
            phase="ascent",
        )
        assert _tk is not None, "test setup: no honest ascent program"
        _new = _tk[1] * (1.0 + ship.tank_leak_frac) + _post
        if abs(_new - _t) < 1e-6:
            break
        _t = _new
    ship.set_tanks(_t)
    assert sim.recall(ship.id), "test setup: ascent refused"
    # N53 (V-19, dated): the program tank leaves the post-climb pool at
    # the return-reserve level -- NO row is affordable from it.  The
    # honest HOP program: the self-consistent loaded corner of the
    # cheapest priced row (T = fly_price(dry+hold+T) + the landing
    # reserve, iterated; measured: 173,043.5 kg for the sol-p1 row),
    # then the public scan below finds its transit.
    _theta = sim._burn_throttle(ship, None)
    _best = None
    for _p in sim._hop_candidates(ship):
        _tgt = sim.planet(_p["planet_id"])
        _lt = surface_burn_ticket(
            ship.dry_kg + ship.hold_kg, low_orbit_speed_ms(_tgt), _thrust,
            surface_gravity_ms2(_tgt), _ue, _st, phase="landing",
        )
        if _lt is None:
            continue
        _b = ship.book_cluster_burn(
            ship.dry_kg + ship.hold_kg + 200_000.0, _p["dv_ms"], _theta
        )
        if _b is None:
            continue
        _cand = (
            _b[1] * (1.0 + ship.tank_leak_frac)
            + _lt[1] * (1.0 + ship.tank_leak_frac)
        )
        if _best is None or _cand < _best[0]:
            _best = (_cand, _p)
    assert _best is not None, "test setup: no priced hop row"
    _th = 200_000.0
    for _ in range(80):
        _b = ship.book_cluster_burn(
            ship.dry_kg + ship.hold_kg + _th, _best[1]["dv_ms"], _theta
        )
        assert _b is not None, "test setup: the hop program exists"
        _tgt = sim.planet(_best[1]["planet_id"])
        _lt = surface_burn_ticket(
            ship.dry_kg + ship.hold_kg, low_orbit_speed_ms(_tgt), _thrust,
            surface_gravity_ms2(_tgt), _ue, _st, phase="landing",
        )
        _new = (
            _b[1] * (1.0 + ship.tank_leak_frac)
            + _lt[1] * (1.0 + ship.tank_leak_frac)
        )
        if abs(_new - _th) < 1e-6:
            break
        _th = _new
    ship.set_tanks(_th + 500.0)  # the honest corner + a hair
    launched = False
    for planets in sim.planets_by_star.values():
        for planet in planets:
            if planet.id == ship.planet_id:
                continue
            if sim.travel_to_planet(ship.id, planet.id):
                launched = True
                break
        if launched:
            break
    assert launched, "test setup: no affordable transit found"
    assert ship.state == "TRANSIT"
    assert len(sim.scheduler) == 1  # the launch registered its arrival
    record = next(iter(sim.scheduler._records.values()))
    assert record.t_min == ship.arrival_tick
    assert record.cancellable is False  # physically fixed (§6.3)
    # the fallback stride leaves the live record untouched:
    simmod.ANALYTIC_WARP = False  # explicit fallback (default is analytic, P2-T3)
    try:
        sim.step(ticks=600)
    finally:
        simmod.ANALYTIC_WARP = True  # the flipped default (P2-T3)
    assert ship.state == "TRANSIT" and len(sim.scheduler) == 1
    # the analytic warp walks TO the arrival and resolves it exactly
    # (True is the default since the flip; set explicitly for clarity):
    simmod.ANALYTIC_WARP = True
    sim.step(ticks=ship.arrival_tick - sim.tick)
    assert ship.state != "TRANSIT"
    # every live record is strictly future (§6.6: nothing due is unresolved):
    assert sim.scheduler.next_time() is None or sim.scheduler.next_time() > sim.tick


def test_scheduler_json_stable_for_equal_records() -> None:
    """Equal key sequences serialize identically (determinism smoke)."""
    s = EventScheduler()
    for t in (3, 1, 2):
        s.schedule(t, 100, "test", "kind")
    payload = [
        {"id": r.id, "t_min": r.t_min, "seq": r.seq, "kind": r.kind}
        for r in s.advance_to(10)
    ]
    assert json.dumps(payload, sort_keys=True) == json.dumps(
        [
            {"id": "ev-1", "t_min": 1, "seq": 1, "kind": "kind"},
            {"id": "ev-2", "t_min": 2, "seq": 2, "kind": "kind"},
            {"id": "ev-0", "t_min": 3, "seq": 0, "kind": "kind"},
        ],
        sort_keys=True,
    )
