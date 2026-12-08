"""P2-T2: analytic warp catch-up — equivalence, boundaries, honesty.

Acceptance (phase_plan_1_3.md P2-T2):
- equivalence: analytic(N) vs stepwise(N) on a fixed seed, explicit tolerance
  (resources exact through the shared helpers, energy in a stated tolerance);
- the mass ledger closes through catch-up (spec 17.1);
- determinism: double runs are identical;
- event boundaries fire at exact sim-ticks (depletion, part failure, death);
- ANALYTIC_WARP=False (set explicitly) stays the historical warp (pinned by
  the golden fingerprint test in test_warp_mining.py); WARP_MAX_* handles
  survive as the fallback budget source. Since the owner's acceptance
  (P2-T3, 2026-12-08) the DEFAULT is True.
"""

from __future__ import annotations

import collections

import numpy as np
import pytest

import vnp_sim.universe.sim as simmod
from vnp_sim.core.rng import stream_seed
from vnp_sim.units.actions import Mine
from vnp_sim.units.unit import (
    BATTERY_KWH,
    MIN_USABLE_ABUNDANCE,
    MINE_COST_PER_OP,
    MINE_OP_CAP_KG,
)
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import (
    DECIDE_EVERY_TICKS,
    WARP_MAX_DECIDE_ROUNDS,
    WARP_SURFACE_BUDGET,
    WARP_SURFACE_DUTY,
    WARP_SURFACE_WINDOW,
    SimState,
    rover_unit_id,
)
from vnp_sim.world.state import WorldState


# ---------------- harness: a controlled one-rover mining world ----------------
class _MineBrain:
    """Stub brain: keeps proposing Mine at the parked cell (never replans)."""

    def __init__(self, x: int, y: int) -> None:
        self.x, self.y = x, y

    def decide(self, obs: object) -> list[Mine]:
        return [Mine(x=self.x, y=self.y)]


def _mining_world(seed: int) -> tuple[WorldState, object, tuple[int, int]]:
    rngs = simmod.RngRegistry(stream_seed(seed, "surface:warp-test"))
    from vnp_sim.world.terrain import SurfaceParams

    ws = WorldState(rngs, SurfaceParams(), width=64, height=32)
    usable = (ws.deposit_ids >= 0) & (
        ws.deposit_abundance >= 2 * MIN_USABLE_ABUNDANCE
    )
    hits = np.argwhere(usable)
    assert len(hits) > 0, "test world must hold a usable deposit cell"
    # the richest usable cell keeps several full ops inside the test window:
    best = max(hits, key=lambda c: float(ws.deposit_abundance[c[0], c[1]]))
    x, y = int(best[0]), int(best[1])
    unit = ws.spawn_unit()
    unit.x, unit.y = x, y  # park on the cell
    unit.brain = _MineBrain(x, y)  # type: ignore[assignment]
    return ws, unit, (x, y)


def _mine_forever(ws: WorldState, n_ticks: int) -> None:
    for t in range(ws.tick + 1, ws.tick + n_ticks + 1):
        ws.advance(t)


# ---------------- equivalence (§6.7 core check) ----------------
def test_catch_up_matches_stepwise_mining_exactly() -> None:
    """The analytic complement reproduces the stepwise op chain: the same
    shared helpers consume the same rng stream in the same chronological
    order, so deposits/cargo/wear are EXACT; energy carries only the
    documented health-ordering tolerance. The run joins MID-OP (3 stepwise
    ticks first), which is exactly the warp-window hand-off situation."""
    n = 1200
    ws_a, unit_a, _ = _mining_world(2026)
    _mine_forever(ws_a, 3)  # the brain starts op 1 at tick 1 (stepwise)
    _mine_forever(ws_a, n - 3)

    ws_b, unit_b, _ = _mining_world(2026)
    _mine_forever(ws_b, 3)  # identical stepwise prefix
    report = ws_b.catch_up(n - 3, n)

    # Resources: exact (shared helpers, identical draw order):
    np.testing.assert_array_equal(ws_a.deposit_abundance, ws_b.deposit_abundance)
    assert dict(unit_a.cargo) == dict(unit_b.cargo)
    assert unit_a.mined_total_kg == pytest.approx(unit_b.mined_total_kg, abs=1e-9)
    assert unit_a.cargo_kg == pytest.approx(unit_b.cargo_kg, abs=1e-9)
    assert unit_a.parts["drill"].wear == pytest.approx(
        unit_b.parts["drill"].wear, abs=1e-12
    )
    assert report.mined_kg == pytest.approx(unit_b.mined_total_kg, abs=1e-9)
    # Panel dose: exact integral vs per-tick sum (float associativity only):
    assert unit_a.panel_dose == pytest.approx(unit_b.panel_dose, rel=1e-9)
    # Energy: the closed form integrates the heater clamp per INTERVAL while
    # the stepwise path clamps per TICK -- near the reserve floor the two
    # diverge by a fraction of a night budget (documented P2-T2 approximation;
    # the P2-T3 benchmark quantifies it). 3 kWh ~ 2.5% of the pack:
    assert unit_a.energy_kwh == pytest.approx(unit_b.energy_kwh, abs=3.0)
    # Nobody died, the ledger closed:
    assert unit_b.alive
    assert abs(report.mass_balance_error) < 1e-6


def test_catch_up_event_stream_is_stepwise_equal() -> None:
    """Resource events (mining/depletion) match the stepwise sequence exactly;
    ACTION_FAILED is deliberately excluded -- stepwise brains retry every tick
    while the analytic complement never consults brains (the §6.4 fallback
    keeps them in the stepwise windows)."""
    n = 900
    resource = ("MINING_COMPLETED", "DEPOSIT_CELL_DEPLETED")
    ws_a, _, _ = _mining_world(7)
    _mine_forever(ws_a, 3)
    a_kinds = [
        ev["event"]
        for t in range(4, n + 1)
        for ev in ws_a.advance(t)
        if ev["event"] in resource
    ]

    ws_b, _, _ = _mining_world(7)
    _mine_forever(ws_b, 3)
    report = ws_b.catch_up(n - 3, n)
    b_kinds = [ev["event"] for ev in report.events if ev["event"] in resource]
    assert b_kinds == a_kinds
    # every analytic event carries its exact sim-tick stamp (§6.3):
    stamps = [ev["tick"] for ev in report.events]
    assert stamps == sorted(stamps)  # chronological


# ---------------- mass ledger + determinism ----------------
def test_catch_up_closes_the_mass_ledger() -> None:
    ws, _, _ = _mining_world(11)
    report = ws.catch_up(3000, 3000)
    assert abs(ws.mass_balance_error) < 1e-6
    assert report.mined_kg >= 0.0
    assert report.wear_h >= 0.0


def test_catch_up_is_deterministic_double_run() -> None:
    def run() -> tuple[str, float]:
        ws, _, _ = _mining_world(13)
        report = ws.catch_up(1500, 1500, fingerprint=True)
        return report.state_hash, report.mined_kg

    assert run() == run()


def test_catch_up_rejects_inconsistent_span() -> None:
    ws, _, _ = _mining_world(5)
    with pytest.raises(ValueError):
        ws.catch_up(10, 5)  # end_tick - tick == 5, not 10


# ---------------- event boundaries at exact ticks ----------------
def test_part_failure_fires_at_the_exact_op_tick() -> None:
    ws, unit, (x, y) = _mining_world(21)
    unit.parts["drill"] = unit.parts["drill"].model_copy(update={"wear": 0.999})
    # the next completed op crosses 1.0
    # one full op: start it stepwise, then let the catch-up finish it
    unit.current = Mine(x=x, y=y)
    assert ws._mine_op_start(unit, x, y, [])
    # estimate the completion tick: the same formula _mine_op_start used
    dep_id = int(ws.deposit_ids[x, y])
    from vnp_sim.units.unit import MINE_BASE_TICKS, MINE_TICKS_PER_HARDNESS

    duration = MINE_BASE_TICKS + ws.deposit_fields[dep_id].hardness * MINE_TICKS_PER_HARDNESS
    duration *= 1.0 + 2.0 * unit.parts["drill"].wear
    duration *= min(1.0, max(0.12, float(ws.deposit_abundance[x, y]) / MINE_OP_CAP_KG))
    t_finish = ws.tick + int(duration)
    report = ws.catch_up(int(duration), t_finish)
    failures = [ev for ev in report.events if ev["event"] == "PART_FAILED"]
    assert failures and failures[0]["part"] == "drill"
    assert failures[0]["tick"] == t_finish  # the exact crossing moment
    assert unit.parts["drill"].failed


def test_deposit_depletion_fires_at_the_exact_op_tick() -> None:
    ws, unit, (x, y) = _mining_world(23)
    ws.deposit_abundance[x, y] = 60.0  # usable (>= 50), one op eats it below the floor
    unit.current = Mine(x=x, y=y)
    assert ws._mine_op_start(unit, x, y, [])
    dep_id = int(ws.deposit_ids[x, y])
    from vnp_sim.units.unit import MINE_BASE_TICKS, MINE_TICKS_PER_HARDNESS

    duration = MINE_BASE_TICKS + ws.deposit_fields[dep_id].hardness * MINE_TICKS_PER_HARDNESS
    duration *= 1.0 + 2.0 * unit.parts["drill"].wear
    duration *= min(1.0, max(0.12, float(ws.deposit_abundance[x, y]) / MINE_OP_CAP_KG))
    t_finish = ws.tick + int(duration)
    report = ws.catch_up(int(duration), t_finish)
    depleted = [ev for ev in report.events if ev["event"] == "DEPOSIT_CELL_DEPLETED"]
    assert depleted and depleted[0]["tick"] == t_finish


def test_energy_starvation_stops_accrual_at_the_boundary() -> None:
    ws, unit, _ = _mining_world(29)
    _mine_forever(ws, 720)  # dusk: tick 720 enters the night half of the sol
    unit.energy_kwh = 0.5  # cannot cover the night (idle drain 0.003/tick)
    unit.current = None
    n = 400  # 400 dark ticks: the pack hits 0 mid-span
    report = ws.catch_up(n, 720 + n)
    deaths = [ev for ev in report.events if ev["event"] == "UNIT_DIED"]
    assert deaths and deaths[0]["cause"] == "energy_starvation"
    assert deaths[0]["tick"] == 720 + n
    assert not unit.alive
    # the wreck keeps every gram (I-2): body mass only (cargo was emptied
    # into the wreck, cargo clear at death)
    assert len(ws.wrecks) == 1
    assert abs(ws.mass_balance_error) < 1e-6


# ---------------- warp integration (ANALYTIC_WARP=True) ----------------
def _landed_sim(seed: int) -> tuple[SimState, object]:
    Bot = load_bot_class()
    sim = SimState.create(seed=seed)
    sim.spawn_bot_ship(Bot)
    ship = next(iter(sim.ships.values()))
    sim.step(ticks=DECIDE_EVERY_TICKS * 40)
    if ship.state == "TRANSIT":
        sim.step(ticks=sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id), "test setup: deploy refused"
    assert ship.state == "LANDED"
    return sim, ship


def test_warp_with_analytic_catch_up_freezes_nothing() -> None:
    sim, ship = _landed_sim(42)
    surface = sim.get_surface(ship.planet_id)
    monkey = pytest.MonkeyPatch()
    monkey.setattr(simmod, "ANALYTIC_WARP", True)
    try:
        sim.step(ticks=2_000_000)
    finally:
        monkey.undo()
    # The class-C #4 signature is GONE: the surface's clock runs with sim time.
    assert surface.tick == sim.tick
    # Events flow with exact-tick stamps, chronological:
    counts: collections.Counter = collections.Counter()
    stamps: list[int] = []
    for ev in sim.drain_events():
        counts[str(ev.get("event"))] += 1
        if "tick" in ev:
            stamps.append(int(ev["tick"]))
    assert stamps == sorted(stamps) and all(s <= sim.tick for s in stamps)
    # The ledger survives the whole analytic stride:
    assert abs(surface.mass_balance_error) < 1e-6
    # A determinism double-run at the flag-on path:
    sim2, ship2 = _landed_sim(42)
    monkey.setattr(simmod, "ANALYTIC_WARP", True)
    try:
        sim2.step(ticks=2_000_000)
    finally:
        monkey.undo()
    surface2 = sim2.get_surface(ship2.planet_id)
    assert surface2.tick == sim2.tick
    assert surface.truth_fingerprint() == surface2.truth_fingerprint()


def test_analytic_warp_is_the_default_after_owner_acceptance() -> None:
    """P2-T3 owner-gated flip: the DEFAULT is the analytic catch-up."""
    sim, ship = _landed_sim(42)
    surface = sim.get_surface(ship.planet_id)
    assert simmod.ANALYTIC_WARP is True  # owner confirmation 2026-12-08
    sim.step(ticks=2_000_000)
    # class-C #4 is gone by default: the surface clock runs with sim time
    assert surface.tick == sim.tick


def test_fallback_warp_stays_frozen_when_selected() -> None:
    sim, ship = _landed_sim(42)
    surface = sim.get_surface(ship.planet_id)
    monkey = pytest.MonkeyPatch()
    monkey.setattr(simmod, "ANALYTIC_WARP", False)  # explicit fallback path
    try:
        sim.step(ticks=2_000_000)
    finally:
        monkey.undo()
    # class-C #4 intact on the fallback path: the surface lags its universe
    assert surface.tick < sim.tick


def test_warp_handles_survive_as_fallback_budget() -> None:
    # The spec: WARP_MAX_* handles stay the fallback budget source in both modes.
    assert WARP_SURFACE_WINDOW > 0 and WARP_SURFACE_WINDOW < 1440
    assert WARP_SURFACE_BUDGET > 0 and WARP_SURFACE_DUTY > 0
    assert WARP_MAX_DECIDE_ROUNDS > 0
    assert BATTERY_KWH > 0 and MINE_COST_PER_OP > 0  # import sanity


# ---------------- honest-ledger regression (found by the P2-T2 harness) ------
def test_fabrication_refusal_never_leaks_the_depot() -> None:
    """A refused build must not vanish the drawn depot mass off the books.

    The pre-P2-T2 code drew the depot BEFORE checking that the wreck
    recovery covers the remainder, so a refused fabrication (depot < cost,
    no wrecks) leaked the drawn mass: exported was never booked and the
    stock was already gone. The analytic warp makes dead rovers (and thus
    refused builds) frequent, which is what exposed it; the fix is
    mode-independent: NOTHING is drawn until every source is KNOWN
    sufficient.
    """
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    sim.spawn_bot_ship(Bot)
    ship = next(iter(sim.ships.values()))
    sim.step(ticks=DECIDE_EVERY_TICKS * 40)
    if ship.state == "TRANSIT":
        sim.step(ticks=sim.min_transit_remaining() or 1)
    if ship.state == "ORBITING":
        assert sim.deploy(ship.id), "test setup: deploy refused"
    surface = sim.get_surface(ship.planet_id)
    rid = rover_unit_id(ship.id)
    # The rover dies with an empty cargo: one wreck of body mass only.
    # (Direct _die: setting energy 0 is not lethal -- the next sun tick
    # recharges the pack.)
    scratch: list[dict[str, object]] = []
    surface._die(surface.units[rid], "energy_starvation", scratch)
    sim.drain_events()
    # The bay strips the wreck into the depot (honest wreck -> stored move).
    assert sim._recover_wreck_mass(surface, 1e18, ship.id, ship.planet_id) > 0.0
    assert not surface.wrecks
    ship.rover_slots = 0
    ship.hold_kg = 0.0
    stored_total = sum(float(v) for v in surface.stored_kg.values())
    assert stored_total < 7500.0, "test setup: the depot must NOT cover the cost"
    stored_before = dict(surface.stored_kg)
    ok = sim._fabricate_rover(ship, surface, sim.planet(ship.planet_id))
    assert ok is False  # the honest dead end: no hold, no depot, no wrecks
    assert dict(surface.stored_kg) == stored_before  # THE FIX: nothing drawn
    assert abs(surface.mass_balance_error) < 1e-6


# ---------------- analytic walk along a committed path (exact) ----------------
def _walk_world(seed: int) -> tuple[WorldState, object, tuple[int, int], tuple[int, int]]:
    """A unit mid-walk on a real pathfinding path (no rng involved)."""
    from vnp_sim.units import pathfinding
    from vnp_sim.units.actions import MoveTo

    ws, unit, (x, y) = _mining_world(seed)
    path = None
    target = (x, y)
    candidates = [
        (cx, cy)
        for radius in (2, 4, 6, 8)
        for cx, cy in ((x + radius, y), (x - radius, y), (x, y + radius), (x, y - radius))
        if 0 <= cx < ws.width and 0 <= cy < ws.height
    ]
    for cand in candidates:
        path = pathfinding.find_path(ws._graph, (x, y), cand)
        if path is not None and len(path) >= 2:
            target = cand
            break
    assert path is not None and len(path) >= 2, "test world must allow a walk"
    target = (int(path[-1][0]), int(path[-1][1]))
    unit.path = [tuple(p) for p in path]
    unit.path_pos = 1
    unit.move_delay_left = ws._move_delay_for(unit, unit.path[1])
    unit.current = MoveTo(x=target[0], y=target[1])
    unit.action_ticks_left = len(path) - 1
    return ws, unit, (x, y), target


def _walk_state(unit: object) -> tuple:
    return (
        unit.x,
        unit.y,
        unit.path_pos,
        int(unit.move_delay_left),
        unit.path is None,
        unit.current is None,
        round(float(unit.parts["chassis"].wear), 12),
    )


def test_catch_up_walk_matches_stepwise_exactly() -> None:
    """The analytic walk reproduces the stepwise walk exactly (no rng):
    same cells entered at the same ticks, same wear, same end state."""
    n = 600
    ws_a, unit_a, _, _ = _walk_world(37)
    _mine_forever(ws_a, 2)  # both walks start identically, join mid-delay
    a0 = _walk_state(unit_a)

    ws_b, unit_b, _, _ = _walk_world(37)
    _mine_forever(ws_b, 2)
    assert _walk_state(unit_b) == a0

    _mine_forever(ws_a, n - 2)
    ws_b.catch_up(n - 2, n)
    assert _walk_state(unit_a) == _walk_state(unit_b)
    assert abs(unit_a.energy_kwh - unit_b.energy_kwh) < 3.0  # accrual tolerance
    assert abs(ws_a.mass_balance_error) < 1e-6
    assert abs(ws_b.mass_balance_error) < 1e-6


def test_catch_up_walk_arrives_with_exact_stamp() -> None:
    ws, unit, _start_xy, target = _walk_world(37)
    # generous window: cell delays run ~1000+ ticks; the whole walk fits
    report = ws.catch_up(20000, 20000)
    assert (unit.x, unit.y) == target
    assert unit.path is None and unit.current is None
    arrivals = [ev for ev in report.events if ev["event"] == "ARRIVED"]
    assert arrivals and arrivals[0]["x"] == target[0] and arrivals[0]["y"] == target[1]
    assert arrivals[0]["tick"] <= 20000
    assert abs(ws.mass_balance_error) < 1e-6


def test_catch_up_walk_brownout_stops_the_walk() -> None:
    from vnp_sim.units.unit import MOVE_COST_PER_TILE

    ws, unit, _, _ = _walk_world(41)
    # less than one tile of energy; the first entry lands one tick out, so
    # the interval accrual cannot recharge the pack in between
    unit.move_delay_left = 1
    unit.energy_kwh = MOVE_COST_PER_TILE * 0.9
    report = ws.catch_up(30000, 30000)
    failures = [ev for ev in report.events if ev["event"] == "ACTION_FAILED"]
    assert failures and failures[0]["reason"] == "brownout"
    assert failures[0]["tick"] <= 30000
    assert unit.path is None and unit.current is None
    assert abs(ws.mass_balance_error) < 1e-6
