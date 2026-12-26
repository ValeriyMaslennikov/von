"""PHASE 7 slice: quality control of the replicator plant
(engineering/quality.py + the owner-gated PLANT_QC consumers in
universe/economy.py + the demo bot's maintenance loop).

The plant is a MACHINE: refining wears it, printing wears it, a child
inherits part of the wear, an overhaul restores most of it -- and the
constructor prices all of it through the lot quality. The wear LEDGER
accrues ungated (nothing reads it while the gate is closed -> golden
safe); every BEHAVIORAL consumer is gated.
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering import quality as qc
from vnp_sim.engineering.fleet_design import SPARES_FLEET_FRACTION
from vnp_sim.universe import sim as sim_mod

# ---------------- the QC model itself ----------------


def test_lot_quality_bounds_and_monotonicity() -> None:
    assert qc.lot_quality(1.0, 0.0) == pytest.approx(1.0)
    # More wear -> worse lot; worse purity -> worse lot.
    assert qc.lot_quality(0.9, 0.5) < qc.lot_quality(0.9, 0.0)
    assert qc.lot_quality(0.6, 0.5) < qc.lot_quality(0.9, 0.5)
    # The clamp: a plant never ships below QC_MIN, even at full wear.
    assert qc.lot_quality(0.5, 1.0) == qc.QC_MIN


def test_production_waste_grows_with_wear() -> None:
    assert qc.production_waste_factor(0.0) == pytest.approx(1.0)
    assert qc.production_waste_factor(1.0) == pytest.approx(
        1.0 + qc.QC_WASTE_SLOPE
    )


def test_failure_rate_factor_bridges_to_the_constructor() -> None:
    """One bridge: Vehicle.reliability_at(quality=...) consumes 1/q (clamped)."""
    assert qc.failure_rate_factor(1.0) == pytest.approx(1.0)
    assert qc.failure_rate_factor(0.75) == pytest.approx(1 / 0.75)
    assert qc.failure_rate_factor(0.1) == qc.FAILURE_RATE_MAX  # scrap clamp
    # The bridge lands: the vehicle's reliability takes the same parameter.
    from vnp_sim.engineering.vehicle import build_two_stage_survey_vehicle

    v = build_two_stage_survey_vehicle()
    assert v.reliability_at(1.0, quality=0.75) < v.reliability_at(1.0)


def test_geology_purity_mapping() -> None:
    assert qc.geology_purity("young") > qc.geology_purity("mature")
    assert qc.geology_purity("mature") > qc.geology_purity("ancient")
    assert qc.geology_purity("whatever") == qc.GEOLOGY_PURITY_DEFAULT


def test_parts_room_gives_qc_headroom() -> None:
    """The 10% parts room keeps a FRESH plant clear on any crust (the QC
    gate must not sterilize the fleet), while the worn worst case trips."""
    q_best = qc.lot_quality(qc.geology_purity("young"), 0.0)
    q_worst = qc.lot_quality(qc.geology_purity("ancient"), 1.0)
    assert q_best > 0.8  # fresh young crust: nearly handbook lots
    assert q_worst == qc.QC_MIN  # the absolute worst hits the clamp
    assert SPARES_FLEET_FRACTION >= 0.10


# ---------------- the wear ledger (ungated accrual) ----------------


def test_refining_wears_the_plant_ungated() -> None:
    """The ledger accrues while the gate is closed, exactly conv x rate.

    N54 (dated scene tune): the founding endowment moved to FULL tanks
    (reproduction.py -- the V-19 bootstrap re-derivation), and the
    synth chain refuses honestly on a FULL tank (no headroom for the
    product); the scene places a 10 t headroom -- the substance (the
    wear accrual, conv x rate) is unchanged."""
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("Q-1", "sol", "sol-p1", is_bot=False)
    assert ship.plant_wear == pytest.approx(0.0)
    ship.fuel_kg = ship.fuel_cap_kg - 10_000.0  # headroom for the product
    ship.hold_kg = 10_000.0
    assert sim.refine(ship.id) is True
    conv = 10_000.0 - ship.hold_kg
    assert conv > 0.0
    assert ship.plant_wear == pytest.approx(conv * qc.SMELTER_WEAR_PER_KG)
    # Linearity: another identical smelt doubles the wear. V-13: the
    # second batch needs a FRESH bus window (the first call stamped).
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    ship.hold_kg = conv  # exactly the first window's share again
    sim.tick += DECIDE_EVERY_TICKS
    assert sim.refine(ship.id) is True
    assert ship.hold_kg == pytest.approx(0.0)  # the same-sized window took it all
    assert ship.plant_wear == pytest.approx(2.0 * conv * qc.SMELTER_WEAR_PER_KG)


def test_plant_qc_gate_defaults_off() -> None:
    assert qc.PLANT_QC is False


# ---------------- gated consumers ----------------


def test_overhaul_requires_the_gate_and_feedstock(monkeypatch) -> None:
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("Q-3", "sol", "sol-p1", is_bot=False)
    ship.plant_wear = 0.8
    assert sim.overhaul_plant(ship.id) is False  # gate closed
    assert ship.last_result == "plant_qc_off"
    assert ship.plant_wear == pytest.approx(0.8)

    monkeypatch.setattr(qc, "PLANT_QC", True)
    ship.plant_wear = 0.0
    assert sim.overhaul_plant(ship.id) is False  # nothing to overhaul
    ship.plant_wear = 0.8
    ship.hold_kg = 1.0  # not enough feedstock
    assert sim.overhaul_plant(ship.id) is False
    assert ship.last_result == "not_enough_mass"

    ship.hold_kg = ship.dry_kg  # plenty
    hold0 = ship.hold_kg
    assert sim.overhaul_plant(ship.id) is True
    assert ship.plant_wear == pytest.approx(0.8 * qc.OVERHAUL_RESET)
    assert ship.hold_kg == pytest.approx(
        hold0 - ship.dry_kg * qc.OVERHAUL_ORE_FRACTION
    )
    assert any(e["event"] == "PLANT_OVERHAULED" for e in sim.drain_events())


def test_build_under_qc_wears_and_the_child_inherits(monkeypatch) -> None:
    """A successful print under the gate: parent wears, child pre-worn."""
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("Q-4", "sol", "sol-p1", is_bot=False)
    ship.hold_kg = 1_000_000.0
    ok = any(sim.build_child(ship.id) for _ in range(15))
    assert ok is True
    child_id = f"{ship.id}-c{ship.children}"
    child = sim.ships[child_id]
    assert ship.plant_wear == pytest.approx(qc.BUILD_WEAR_PER_CHILD)
    assert child.plant_wear == pytest.approx(
        qc.BUILD_WEAR_PER_CHILD * qc.QC_INHERITED_FRACTION
    )


def test_worn_plant_raises_the_qc_bar(monkeypatch) -> None:
    """The QC floor bites the HEAVY lots: a fully worn plant's lots fail
    factor 1/q >= 2, and the big-genome prints are refused with
    reliability_low; LEAN mutations still clear the bar (honest selection
    pressure toward reliable designs). An overhaul drops the refusal
    rate -- the maintenance loop works."""
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("Q-5", "sol", "sol-p1", is_bot=False)
    ship.plant_wear = 1.0
    ship.hold_kg = 10_000_000.0
    monkeypatch.setattr(qc, "PLANT_QC", True)
    worn_refusals, worn_builds = 0, 0
    for _ in range(20):
        hold0 = ship.hold_kg
        if sim.build_child(ship.id):
            worn_builds += 1
        else:
            ship.hold_kg = hold0
            if "reliability_low" in str(ship.last_result):
                worn_refusals += 1
    assert worn_refusals > 0  # the worn plant honestly refuses some lots

    # The maintenance loop: overhaul (feedstock from the hold) restores the
    # plant and the SAME budget builds again.
    ship.plant_wear = 1.0
    ship.hold_kg = 10_000_000.0
    assert sim.overhaul_plant(ship.id) is True
    fresh_builds = 0
    for _ in range(20):
        hold0 = ship.hold_kg
        if sim.build_child(ship.id):
            fresh_builds += 1
        else:
            ship.hold_kg = hold0
    assert fresh_builds > worn_builds  # restored plant builds more


def test_bot_overhauls_after_a_qc_refusal(monkeypatch) -> None:
    """The pilot's maintenance loop: last_result = ...reliability_low ->
    the bot returns the overhaul action (gate open only)."""
    from vnp_sim.core.rng import RngRegistry, stream_seed
    from vnp_sim.universe.bots.demo_bot import Bot

    monkeypatch.setattr(qc, "PLANT_QC", True)
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("Q-6", "sol", "sol-p1", is_bot=False)
    bot = Bot(
        ship.id,
        sim.intel,
        RngRegistry(stream_seed(sim.seed, f"bot:{ship.id}")),
        ship.genome.as_dict(),
    )
    sim.ships["Q-6"].last_result = "design_invalid:reliability_low"
    obs = sim._bot_observation(ship)
    action = bot.decide(obs)
    assert action == {"type": "overhaul_plant"}

    monkeypatch.setattr(qc, "PLANT_QC", False)
    sim.ships["Q-6"].last_result = "design_invalid:reliability_low"
    obs = sim._bot_observation(ship)
    assert bot.decide(obs) != {"type": "overhaul_plant"}
