"""WorldState tests: determinism, firewall, conservation, death, save/load
(PLAN.md P1-T04/T05, P2 slice, VIS-T03 DoD)."""

import json

import pytest
from pydantic import ValidationError

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.actions import MoveTo
from vnp_sim.units.unit import BATTERY_KWH
from vnp_sim.world.state import WorldState


def _world(seed: int = 42) -> WorldState:
    return WorldState(RngRegistry(seed))


def _advance(world: WorldState, ticks: int) -> None:
    for _ in range(ticks):
        world.advance(world.tick + 1)


# ---------------- P1-T01/T02/T04: generation & determinism ----------------
def test_world_deterministic_per_seed() -> None:
    a, b = _world(42), _world(42)
    assert a.truth_fingerprint() == b.truth_fingerprint()
    assert _world(43).truth_fingerprint() != a.truth_fingerprint()


def test_world_has_deposits_of_all_kinds() -> None:
    w = _world(42)
    kinds = {f.kind for f in w.deposit_fields}
    assert kinds == {"regolith", "metal_ore", "silicates"}
    assert float(w.deposit_abundance.sum()) > 0.0


def test_snapshot_is_frozen_and_sensor_bounded() -> None:
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    unit.x, unit.y = 5, 5
    snap = w.snapshot_for(unit)
    with pytest.raises(ValidationError):
        snap.tick = 99  # type: ignore[misc]
    # Every visible deposit cell lies within the sensor radius (spec 9.1);
    # x distances wrap across the antimeridian.
    for x, y, _kind, _ab in snap.visible_deposits:
        dx = min(abs(x - unit.x), w.width - abs(x - unit.x))
        assert max(dx, abs(y - unit.y)) <= 12


# ---------------- Firewall (I-1): proposals are validated ----------------
def test_move_into_cliff_rejected() -> None:
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    # Find any cliff cell.
    cliffs = [
        (x, y)
        for x in range(w.width)
        for y in range(w.height)
        if w.terrain[x, y] == 3
    ]
    if not cliffs:
        pytest.skip("golden world has no cliffs")
    cx, cy = cliffs[0]
    unit.queue = [MoveTo(x=cx, y=cy)]
    events = w.advance(w.tick + 1)
    assert any(e["event"] == "ACTION_FAILED" and e["reason"] == "unreachable" for e in events)
    assert unit.queue == []  # rejected: brain must replan


def test_mass_is_conserved_while_mining() -> None:
    w = _world(42)
    w.spawn_unit()
    _advance(w, 2000)
    assert abs(w.mass_balance_error) < 1e-6


def test_mass_is_conserved_while_refueling() -> None:
    """DRONE-F: ISRU propellant synthesis must not create or destroy mass.

    Depot ore 1:1 becomes tank propellant and leaves the planet's books via
    the export ledger (the tank is fleet-level, like a ship's tank).

    N44 (canon §15.3, the dated integration note): under the honest cryo
    gate the tank's NET can read zero on a venting world even though the
    plant ran its shift -- the battery-paced trickle (<=1.6 kg per charge
    at the sourced 60 kWh/kg) is honest prey for the boil over a long
    window. The plant's RUN is proven by the PRODUCT's book: the drawn ore
    left the depot and the tank + the vent counter hold the net between
    them; the conservation asserts are unchanged (the export ledger closes
    whatever was taken).
    """
    w = _world(42)
    w.spawn_unit()
    w.stored_kg["ore"] = 500.0
    w.stored_kg["silicates"] = 500.0
    unit = next(iter(w.units.values()))
    unit.energy_kwh = BATTERY_KWH
    _advance(w, 2000)
    assert unit.fuel_kg + float(getattr(unit, "boiled_kg", 0.0)) > 0.0, (
        "ISRU plant never ran"
    )
    # Every converted kg left the books; the residual must still cancel
    # (the seeded 1000 kg are an outside gift, hence the tolerance).
    seeded = 1000.0
    assert abs(w.mass_balance_error - seeded) < 1e-6
    # Nothing from nothing: the tank may hold the seed PLUS the ore the
    # rover itself mined during the advance (deposits are industrial-scale
    # now, so the scripted brain digs while it refuels). The vented share
    # sits in the counter -- the books close between the two.
    assert (
        unit.fuel_kg + float(getattr(unit, "boiled_kg", 0.0))
        <= seeded + unit.mined_total_kg + 1e-6
    )


# ---------------- Scripted G0 ladder (VIS-T03, Gate-2 preview) ----------------
def test_scripted_drone_mines_on_golden_seed() -> None:
    w = _world(42)
    w.spawn_unit()
    _advance(w, 5000)
    unit = w.units["u-001"]
    assert unit.mined_total_kg > 0.0, "G0 drone never mined on the golden seed"
    assert abs(w.mass_balance_error) < 1e-6


def test_gate2_mining_quota_on_golden_seed() -> None:
    """Gate 2 (PLAN.md 7): scripted unit completes a mining quota.

    The drone spawns with a FULL tank: the quota measures mining output, not
    the ISRU plant. A dry-tank drone legitimately spends its first ~day
    synthesizing propellant (DRONE-F) before the depot starts growing.
    """
    w = _world(42)
    unit = w.spawn_unit()
    unit.fuel_kg = unit.fuel_cap_kg  # ISRU out of the measured window
    _advance(w, 4000)
    assert sum(w.stored_kg.values()) >= 200.0, "quota not met within 4000 ticks"
    assert abs(w.mass_balance_error) < 1e-6


# ---------------- Death is irreversible (I-2) ----------------
def test_starvation_death_is_final() -> None:
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    unit.energy_kwh = 0.0  # force the starvation branch
    events = w.advance(w.tick + 1)
    assert not unit.alive
    assert any(e["event"] == "UNIT_DIED" and e["cause"] == "energy_starvation" for e in events)
    # Dead units never act again; no event ever mentions them afterwards.
    followup = w.advance(w.tick + 1) + w.advance(w.tick + 1)
    assert not any(e.get("unit_id") == unit.id for e in followup)
    assert not unit.alive  # no resurrection path exists


# ---------------- Save/load round trip (P1-T04) ----------------
def test_save_load_round_trip_identity() -> None:
    w = _world(42)
    w.spawn_unit()
    _advance(w, 300)
    saved = json.loads(json.dumps(w.to_dict()))  # full JSON round trip
    w2 = WorldState.from_dict(json.loads(json.dumps(saved)))
    assert json.loads(json.dumps(w2.to_dict())) == saved  # JSON-level identity

    # Continue both worlds identically -> still identical (RNG positions restored).
    for _ in range(100):
        w.advance(w.tick + 1)
        w2.advance(w2.tick + 1)
    assert json.loads(json.dumps(w.to_dict())) == json.loads(json.dumps(w2.to_dict()))
