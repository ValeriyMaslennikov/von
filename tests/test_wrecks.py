"""Wreck & salvage tests (PLAN.md P2-T05 DoD; spec 10.3/10.4 spirit)."""

from vnp_sim.core.rng import RngRegistry
from vnp_sim.units.actions import Salvage, Unload
from vnp_sim.units.unit import BODY_MASS_KG, CARGO_CAP_KG
from vnp_sim.world.state import WorldState


def _advance(world: WorldState, ticks: int) -> list[dict]:
    out: list[dict] = []
    for _ in range(ticks):
        out.extend(world.advance(world.tick + 1))
    return out


def test_starvation_creates_wreck_with_full_mass() -> None:
    w = WorldState(RngRegistry(42))
    u = w.spawn_unit()
    u.cargo["metal_ore"] = 42.5  # dying with cargo: the wreck keeps it
    u.energy_kwh = 0.0
    events = _advance(w, 1)
    assert any(e["event"] == "WRECK_CREATED" for e in events)
    wreck = next(iter(w.wrecks.values()))
    assert abs(wreck.mass_kg - (42.5 + BODY_MASS_KG)) < 1e-6
    assert u.cargo == {}  # cargo transferred into the wreck, not duplicated
    # The 42.5 kg was injected by the test itself (not mined), so the tracked
    # total is initial + bodies + the injected amount — nothing else appeared.
    assert abs(w.mass_now_kg - (w.initial_mass_kg + w.spawned_body_mass_kg + 42.5)) < 1e-6


def test_salvage_moves_wreck_mass_to_cargo() -> None:
    w = WorldState(RngRegistry(42))
    dead = w.spawn_unit("u-dead")
    dead.energy_kwh = 0.0
    _advance(w, 1)
    wreck = next(iter(w.wrecks.values()))

    salvager = w.spawn_unit("u-salv")
    salvager.x, salvager.y = wreck.x, wreck.y
    salvager.queue = [Salvage(x=wreck.x, y=wreck.y)]
    events = _advance(w, 30)
    assert any(e["event"] == "SALVAGE_COMPLETED" for e in events)
    # The salvager stands at the base here (the wreck died on the landing
    # site), so its brain unloads the scrap to the depot right away.
    assert salvager.cargo.get("scrap", 0.0) + w.stored_kg.get("scrap", 0.0) > 0
    assert abs(w.mass_balance_error) < 1e-6

    # Repeated salvage eventually clears the wreck (mass is finite).
    for _ in range(40):
        if not w.wrecks:
            break
        salvager.queue = [Salvage(x=wreck.x, y=wreck.y)]
        _advance(w, 30)
    assert any(e["event"] == "WRECK_CLEARED" for e in events) or not w.wrecks


def test_salvage_rejected_away_from_wreck() -> None:
    w = WorldState(RngRegistry(42))
    w.spawn_unit()
    u = w.spawn_unit("u-2")
    u.queue = [Salvage(x=u.x, y=u.y)]  # no wreck here
    events = _advance(w, 2)
    assert any(
        e["event"] == "ACTION_FAILED" and e["reason"] == "wreck_gone" for e in events
    )


def test_scrap_is_storable_at_base() -> None:
    w = WorldState(RngRegistry(42))
    dead = w.spawn_unit("u-dead")
    dead.energy_kwh = 0.0
    _advance(w, 1)
    wreck = next(iter(w.wrecks.values()))
    salvager = w.spawn_unit("u-salv")
    salvager.x, salvager.y = wreck.x, wreck.y
    salvager.queue = [Salvage(x=wreck.x, y=wreck.y)]
    _advance(w, 30)
    # Teleport-ish white-box move home (movement is covered elsewhere).
    salvager.current = None  # abort any action the brain started meanwhile
    salvager.path = None
    salvager.x, salvager.y = w.landing_site
    salvager.queue = [Unload()]
    _advance(w, 2)
    assert w.stored_kg.get("scrap", 0.0) > 0
    assert abs(w.mass_balance_error) < 1e-6


def test_salvage_respects_cargo_capacity() -> None:
    w = WorldState(RngRegistry(42))
    dead = w.spawn_unit("u-dead")
    dead.energy_kwh = 0.0
    _advance(w, 1)
    wreck = next(iter(w.wrecks.values()))
    salvager = w.spawn_unit("u-salv")
    salvager.x, salvager.y = wreck.x, wreck.y
    salvager.queue = [Salvage(x=wreck.x, y=wreck.y)]
    _advance(w, 30)
    assert salvager.cargo_kg <= CARGO_CAP_KG + 1e-9
    assert abs(w.mass_balance_error) < 1e-6
