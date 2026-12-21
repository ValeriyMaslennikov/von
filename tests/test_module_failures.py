"""PHYS stage 12 (2026-12-07): local component failures (spec §15).

"Отказ должен затрагивать конкретный компонент и иметь последствия для всей
системы" -- a failure hits a SPECIFIC component with system consequences:

- the drive is a cluster of INDIVIDUAL modules, each with its own thrust-hours
  ledger; a dead module stops firing (cluster thrust and ue drop, the
  survivors bank longer burns), and only the LAST dead module grounds the
  craft;
- a leaking tank seal (bench-found, §16 герметичность) passes extra
  propellant on every burn -- vented mass, tracked in leaked_kg so the books
  close;
- the overhaul (refit) replaces exactly the components that are due and
  reseals the tank -- per-component pricing, not a magic full reset.
"""

from __future__ import annotations

import pytest

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    ENGINE_FAIL_FRACTION,
    ENGINE_SERVICE_FRACTION,
    ENGINES,
    TANK_LEAK_FRAC_MAX,
    TANK_LEAK_FRAC_MIN,
    bench_acceptance,
    bench_tank_defect_p,
    staged_fuel_for_dv,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    Ship,
    SimState,
    _engine_module_kg,
    _tank_kg_per_prop,
    hohmann,
    low_orbit_speed_ms,
    star_mu,
    surface_gravity_ms2,
)


def _sim() -> SimState:
    return SimState.create(42)


def _ship(sim: SimState, sid: str = "m1", engines: int = 1) -> Ship:
    planet = str(sim._intel["planets"][0]["id"])
    ship = sim.spawn_ship(sid, "sol", planet, is_bot=False)
    ship.engines = engines
    ship.module_s = [0.0] * engines
    return ship


def _fire(available: float, stream: str, tank_p: float = 0.0) -> dict:
    eng = ENGINES["nuclear-pulse"]
    return bench_acceptance(
        thrust_n=eng.thrust_kn * 1000.0,
        ue_ms=eng.exhaust_velocity_ms,
        rated_burn_s=eng.rated_burn_s,
        fuel_available_kg=available,
        defect_p=0.0,
        tank_defect_p=tank_p,
        rng=DeterministicRng(generator(stream_seed(42, stream))),
    )


# ---------------- the cluster dies module by module ----------------


def test_dead_module_stops_firing_and_thrust_drops() -> None:
    sim = _sim()
    ship = _ship(sim, engines=2)
    rated = ship.engine.rated_burn_s
    thrust_full = ship.thrust_n
    # Module 0 crossed the hard-failure line (the bench/ledger path); module
    # 1 stays fresh. Both fired together in life -- a per-module ledger is
    # seeded by the bench sample or a defect, not by uneven banking.
    ship.module_s[0] = ENGINE_FAIL_FRACTION * rated
    assert ship.alive_module_count() == 1
    assert ship.thrust_n == pytest.approx(thrust_full / 2.0)
    assert not ship.engine_worn_out  # one healthy module keeps the craft flying
    assert ship.engine_hours == pytest.approx(
        ENGINE_FAIL_FRACTION * rated / 3600.0
    )


def test_cluster_ue_is_the_alive_mean() -> None:
    sim = _sim()
    ship = _ship(sim, engines=2)
    rated = ship.engine.rated_burn_s
    ue_nom = ship.engine.exhaust_velocity_ms
    # Both modules halfway into the degradation ramp: the mean factor rules.
    ship.bank_burn(rated)  # each module banks the same burn seconds
    f = 1.0 - 0.08 * (rated / rated - 0.5)  # ue_degradation_factor at 1.0x
    assert ship.ue_ms == pytest.approx(ue_nom * f)
    # A refit swaps the worst module for a fresh one: the cluster ue is the
    # mean over the ALIVE modules -- it rises honestly towards nominal.
    ship.module_s[0] = 0.0
    assert ship.ue_ms == pytest.approx(ue_nom * (1.0 + f) / 2.0)
    assert ship.ue_ms > ue_nom * f


def test_survivors_bank_longer_burns() -> None:
    """A lamed cluster works its live modules harder (t = dv*m0/F)."""
    sim = _sim()
    twin = _ship(sim, "m-twin", engines=2)
    lame = _ship(sim, "m-lame", engines=2)
    rated = lame.engine.rated_burn_s
    lame.module_s[0] = ENGINE_FAIL_FRACTION * rated  # module 0 dead
    assert lame.alive_module_count() == 1
    dv = 5_000_000.0  # same dv for both
    fuel = 50_000.0
    t_twin = twin.burn_time_s(dv, fuel)
    t_lame = lame.burn_time_s(dv, fuel)
    assert t_lame > t_twin  # half the thrust: the same dv takes longer
    # The survivor's ledger grew faster: it fired the whole long burn.
    assert lame.module_s[1] == pytest.approx(t_lame)
    assert twin.module_s[1] == pytest.approx(t_twin)
    # The dead module stayed frozen at its death hours.
    assert lame.module_s[0] == pytest.approx(ENGINE_FAIL_FRACTION * rated)


def test_module_failure_event_emitted_once() -> None:
    sim = _sim()
    ship = _ship(sim, engines=2)
    rated = ship.engine.rated_burn_s
    ship.module_s[0] = ENGINE_FAIL_FRACTION * rated  # crossed during a burn
    sim._announce_module_failures(ship)
    sim._announce_module_failures(ship)  # a repeated check must not re-announce
    evs = [e for e in sim.drain_events() if e.get("event") == "ENGINE_MODULE_FAILED"]
    assert len(evs) == 1
    assert evs[0]["module_idx"] == 0
    assert evs[0]["alive_left"] == 1
    assert evs[0]["thrust_kn"] == pytest.approx(
        ship.engine.thrust_kn, rel=1e-6
    )


def test_last_dead_module_grounds_the_craft() -> None:
    sim = _sim()
    ship = _ship(sim, engines=2)
    rated = ship.engine.rated_burn_s
    ship.module_s[0] = ENGINE_FAIL_FRACTION * rated  # module 0 dead
    assert not ship.engine_worn_out
    ship.module_s[1] = ENGINE_FAIL_FRACTION * rated  # module 1 dead too
    assert ship.engine_worn_out
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    assert not sim.travel_to_planet(ship.id, others[0].id)
    assert ship.last_result == "engine_worn_out"


# ---------------- the overhaul touches only what is due ----------------


def test_refit_replaces_only_due_modules() -> None:
    sim = _sim()
    ship = _ship(sim, engines=2)
    rated = ship.engine.rated_burn_s
    ship.module_s[0] = ENGINE_FAIL_FRACTION * rated  # module 0 dead, 1 fresh
    module_mass = _engine_module_kg()[ship.engine_name]
    cost = module_mass * BUILD_LOSS_FACTOR
    ship.hold_kg = cost
    fuel0 = ship.fuel_kg
    assert sim.refit_drive(ship.id)
    ev = [e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"]
    assert ev and ev[0]["modules_replaced"] == 1
    # The survivor keeps its (zero) hours; the replaced module is benched.
    assert ship.module_s[1] == pytest.approx(0.0)
    assert 0.0 <= ship.module_s[0] <= 0.85 * rated
    assert ship.alive_module_count() == 2
    # Only ONE module's price left the hold, not the whole cluster's.
    assert ship.hold_kg == pytest.approx(0.0)
    assert fuel0 - ev[0]["bench_burn_kg"] == pytest.approx(ship.fuel_kg)


def test_proactive_refit_at_service_limit() -> None:
    """§16 planned overhaul: past the passport, before the hard failure."""
    sim = _sim()
    ship = _ship(sim)
    rated = ship.engine.rated_burn_s
    ship.bank_burn(0.5 * rated)  # fresh enough: nothing is due
    assert not sim.refit_drive(ship.id)
    assert ship.last_result == "drive_serviceable"
    ship.bank_burn(
        ENGINE_SERVICE_FRACTION * rated - 0.5 * rated + 1.0
    )  # >= 1.0x rated, still < 1.5x
    assert not ship.engine_worn_out
    ship.hold_kg = sim._refit_cost_kg(ship)
    assert sim.refit_drive(ship.id)


def test_refit_reseals_a_leaking_tank() -> None:
    sim = _sim()
    ship = _ship(sim)
    ship.tank_leak_frac = 0.03  # a bench-found defective seal
    seal_kit = _tank_kg_per_prop() * ship.fuel_cap_kg * 0.10
    cost = seal_kit * BUILD_LOSS_FACTOR
    assert sim._refit_cost_kg(ship) == pytest.approx(cost)
    ship.hold_kg = cost
    hours0 = ship.engine_hours
    assert sim.refit_drive(ship.id)
    ev = [e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"]
    assert ev and ev[0]["resealed_tank"] is True
    assert ev[0]["modules_replaced"] == 0
    assert ev[0]["bench_burn_kg"] == pytest.approx(0.0)  # no drive bench: nothing replaced
    assert ship.tank_leak_frac == pytest.approx(0.0)
    assert ship.engine_hours == pytest.approx(hours0)  # the drive was fine


# ---------------- the leaking seal (§15 утечка) ----------------


def test_bench_finds_a_measured_leak() -> None:
    reps = [
        _fire(available=1e9, stream=f"bench:tank{i}", tank_p=1.0) for i in range(50)
    ]
    assert all(r["tank_defect"] for r in reps)
    assert all(TANK_LEAK_FRAC_MIN <= r["leak_frac"] <= TANK_LEAK_FRAC_MAX for r in reps)
    # A clean seal draw leaves no leak, and the verdict is deterministic.
    assert _fire(available=1e9, stream="bench:tank-clean", tank_p=0.0)["leak_frac"] == 0.0
    a = _fire(available=1e9, stream="bench:tank-replay", tank_p=1.0)
    b = _fire(available=1e9, stream="bench:tank-replay", tank_p=1.0)
    assert a == b


def test_tank_defect_odds_scale_with_causes() -> None:
    assert bench_tank_defect_p(0, 2) == pytest.approx(0.06)
    assert bench_tank_defect_p(10, 2) > bench_tank_defect_p(0, 2)
    assert bench_tank_defect_p(0, 3) == pytest.approx(0.03)  # tech 3 halves


def test_leak_surcharge_is_charged_and_booked() -> None:
    sim = _sim()
    ship = _ship(sim)
    # family-agnostic mechanics (leak booking on a hop): pulse drive
    ship.engine_name = "nuclear-pulse"
    ship.tank_leak_frac = 0.04
    ship.set_tanks(ship.fuel_cap_kg)
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    fuel0 = ship.fuel_kg
    assert sim.travel_to_planet(ship.id, others[0].id)
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_DEPARTED"]
    spent = ev[0]["fuel_spent_kg"]
    leaked = ev[0]["leaked_kg"]
    assert leaked == pytest.approx(spent * 0.04, rel=1e-3)
    assert ship.leaked_kg == pytest.approx(leaked, rel=1e-3)
    assert ship.fuel_kg == pytest.approx(fuel0 - spent - leaked, rel=1e-3)


def test_landing_reserve_covers_the_leak() -> None:
    """A hop must leave the tank able to land THROUGH the leak surcharge."""
    sim = _sim()
    ship = _ship(sim)
    others = [p for p in sim.planets_by_star["sol"] if p.id != ship.planet_id]
    tgt = others[0]
    # Price the honest (sealed) ticket + landing reserve, then give exactly
    # that much fuel to a LEAKING craft: the honest answer is a refusal.
    dep = sim._ship_planet(ship)
    dv_ms, _ = hohmann(dep.a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    fuel_req = staged_fuel_for_dv(
        ship.dry_kg + ship.hold_kg, dv_ms, ship.ue_ms, ship.stages
    )
    land = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg,
        low_orbit_speed_ms(tgt),
        ship.thrust_n,
        surface_gravity_ms2(tgt),
        ship.ue_ms,
        ship.stages,
        phase="landing",
    )
    assert land is not None
    ship.tank_leak_frac = 0.10  # a bad seal
    ship.set_tanks(fuel_req + land[1])  # exact sealed price: no leak headroom
    assert not sim.travel_to_planet(ship.id, tgt.id)
    assert ship.last_result == "not_enough_fuel"


def test_menu_prices_carry_the_surcharge() -> None:
    sim = _sim()
    sealed = _ship(sim, "m-sealed")
    leaky = _ship(sim, "m-leaky")
    leaky.tank_leak_frac = 0.05
    a = {t["planet_id"]: t["fuel_kg"] for t in sim.reachable_targets(sealed)}
    b = {t["planet_id"]: t["fuel_kg"] for t in sim.reachable_targets(leaky)}
    assert a and b
    for pid in a:
        assert b[pid] == pytest.approx(a[pid] * 1.05, rel=1e-6)


# ---------------- the birth bench checks the tank too ----------------


def test_child_tank_condition_comes_from_the_bench() -> None:
    sim = _sim()
    parent = _ship(sim, "mother")
    parent.hold_kg = 1.1 * parent.dry_kg * BUILD_LOSS_FACTOR
    parent.set_tanks(parent.fuel_cap_kg)
    ok = False
    for _ in range(12):  # honest NTP mutations: refused drafts redraw
        if sim.build_child(parent.id):
            ok = True
            break
    assert ok
    child = sim.ships[f"{parent.id}-c1"]
    ev = [e for e in sim.drain_events() if e.get("event") == "SHIP_BUILT"]
    assert ev
    assert child.tank_leak_frac == pytest.approx(ev[0]["bench_leak_frac"])
    assert (child.tank_leak_frac > 0.0) == ev[0]["bench_tank_defect"]
    if ev[0]["bench_tank_defect"]:
        assert TANK_LEAK_FRAC_MIN <= child.tank_leak_frac <= TANK_LEAK_FRAC_MAX


def test_spawn_seeds_the_sampled_module_only() -> None:
    sim = _sim()
    planet = str(sim._intel["planets"][0]["id"])
    ship = sim.spawn_ship(
        "bench-batch", "sol", planet, is_bot=False, engine_s=1_000.0
    )
    ship.engines = 3
    ship.module_s = [1_000.0, 0.0, 0.0]  # the sampled unit of a 3-module batch
    assert ship.engine_hours == pytest.approx(1_000.0 / 3600.0)
    assert ship.alive_module_count() == 3
    assert ship.thrust_n == pytest.approx(ship.engine.thrust_n * 3)
