"""N60-A (canon §28) pins: the min-table completion — the learned dead
wells + the pre-flight destination-well check. Closes the registered
acceptance leftover (EXP-E3-ACCEPTANCE-N57 §8.1): the seed-7 venus trap
(the fleet revisited a world its own gate had already refused, then froze
below every ticket price).

The measured defect chain (the night-58 trace, seed 7): hop earth->venus
(900 t) -> arrival 598 716 kg, the well closure is short by 447 868.7 kg
(the landing program EXISTS at that mass, quote 356 607.6) -> wait ->
honest leave -> hop earth->venus AGAIN at 375 683 kg (slow_planet
knowledge was RESET on departure) -> 210 579 kg trapped in venus orbit
where the landing program NO LONGER EXISTS (quote None at 464.6 t), 13+
no-action polls, no affordable row (mars 278 673.9 > 210 579).

The fix (canon §28.2): (a) the persistent ``dead_wells`` set — the
"no landing program" verdict survives departure (only a live LANDED
clears it); a FINITE closure deficit is a tank state, not a dead well;
(b) ``_dest_row_trap`` — the pre-flight comparison of the menu row
against the destination landing mirror on public intel facts (this is
what refuses the revisit at 375 683 kg AND routes the first leave to
ceres: the earth row's mirror ticket exceeds the post-row budget).
"""

from __future__ import annotations

import pytest

import vnp_sim.universe.sim as simmod
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState


@pytest.fixture(autouse=True)
def _corpus_idiom_warp():
    """The corpus idiom (no decide loops) -- set FOR THIS MODULE'S OWN
    tests and RESTORED after (the night-68/73 interaction-bug class: a
    bare module-level flip leaked into every battery sharing the pytest
    process; caught in the night-74 chunk-5 composition by the GEO-C3
    natural-mission battery, whose autonomous campaign legitimately
    depends on the shipped decide-rounds value)."""
    saved = simmod.WARP_MAX_DECIDE_ROUNDS
    simmod.WARP_MAX_DECIDE_ROUNDS = 4
    yield
    simmod.WARP_MAX_DECIDE_ROUNDS = saved

STRIDE = 2_000_000
VENUS_ARRIVAL_FUEL = 598_716.0   # the measured visit-1 tank state
VENUS_TRAP_FUEL = 210_579.0      # the measured revisit/trap tank state


@pytest.fixture()
def real_env(monkeypatch):
    """The REAL universe in-process (the catalog flag is read PER CALL --
    the test_universe_real.py precedent; the battery's conftest default
    is legacy, these scenes need the real sol worlds).

    GEO-4 (night 62): the mintable scenes ALSO pin the bot's world
    CHOICES (earth dead-well -> venus finite deficit -> the ceres
    escape), which the shipped intel FOG honestly re-prices (every
    unsurveyed world reads the neutral prior 1.0). The tank-state
    mechanics these tests pin are orthogonal to the fog, so the scenes
    run under the EXPLICIT LEGACY CARD (VON_PLANET_FOG=0, the
    test_observability nofog precedent): the fog's own behavioral
    consequences are pinned in test_observability, the gateway fleet
    milestone and the evo acceptance."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)
    import vnp_sim.universe.observability as _obs

    monkeypatch.setattr(_obs, "PLANET_FOG", False)
    monkeypatch.setattr(simmod, "PLANET_FOG", False)


@pytest.fixture()
def sim(real_env) -> SimState:
    return SimState.create(seed=7)


def _bot_ship(sim: SimState):
    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _at(sim: SimState, planet_id: str, fuel: float):
    Bot = load_bot_class()
    ship = sim.spawn_ship("probe-01", "sol", planet_id, is_bot=True,
                          bot_class=Bot, fuel_kg=fuel)
    ship.state = "ORBITING"
    return ship


# --- section 28.2(b): the pre-flight destination-well check ---------------------------


def test_dest_row_trap_passes_rows_at_full_tank_and_never_refuses_fog(sim) -> None:
    """The measured seed-7 numbers at the 900 t earth departure: the venus
    row passes by the honest mirror margin (post 444 792.4 >= ticket
    429 670.6 — the fogged first visit is LEGAL: the mirror has no
    arrival-mass knowledge yet); the cheap-well rows (mars/ceres) pass;
    a world without a finite quote is never refused (honest fog)."""
    ship = _bot_ship(sim)
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    assert bot.targets.get("sol-venus") is not None
    assert bot._dest_row_trap(o, "sol-venus") is False
    assert bot._dest_row_trap(o, "sol-mars") is False
    assert bot._dest_row_trap(o, "sol-ceres") is False
    # no finite quote -> no refusal (the bot never forbids what it cannot
    # price; jupiter's row is inf in this scene)
    assert bot._dest_row_trap(o, "sol-jupiter") is False


def test_dest_row_trap_refuses_heavy_rows_the_landing_cannot_cover(sim) -> None:
    """A row that leaves less landing budget than the destination mirror
    demands is a trap, not a leave option. White-box: the venus quote at
    a drained tank (the revisit class); the mobilizable hold is part of
    the landing budget (the ISRU 1:1 doctrine, the same fuel+hold the
    well gates use)."""
    ship = _bot_ship(sim)
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    venus = bot.targets["sol-venus"]
    # drain to just above the row price: post goes to ~0 -> trap
    ship.set_tanks(venus["fuel"] + 1_000.0)
    o = bot._norm(sim._bot_observation(ship))
    assert bot._dest_row_trap(o, "sol-venus") is True
    # a fat hold is a fuel reserve (the orbit refinery converts 1:1):
    # the same row stops being a trap
    ship.hold_kg = 450_000.0
    o = bot._norm(sim._bot_observation(ship))
    assert bot._dest_row_trap(o, "sol-venus") is False


# --- section 28.2(a): the learned dead wells ------------------------------------------


def test_the_finite_deficit_is_a_tank_state_not_a_dead_well(sim) -> None:
    """The founders' honest history, measured on the seed-7 scene: poll 1
    at the earth anchor learns the birth well DEAD (no landing program at
    the full tank); the flight to venus (the harness teleports what the
    physics flew) arrives at 598 716 kg where the closure deficit is
    FINITE — the N59 honest-wait fires (slow_planet), venus is NOT
    learned-dead, and the next poll escapes to a mirror-cleared world:
    earth is excluded by the LEARNED ban (the staged load-form mirror
    alone would pass it — ticket 175 980 <= post 199 704, the registered
    §28.3 mirror gap), so the leave goes to the cheap well (ceres)."""
    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)  # the anchor: sol-earth, full tank
    ship.state = "ORBITING"
    bot = ship.bot
    act = bot.decide(sim._bot_observation(ship))
    assert act is None
    assert "sol-earth" in bot.dead_wells  # learned at poll 1 (the spawn state)
    # the flight to venus -> the arrival state
    ship.planet_id = "sol-venus"
    ship.set_tanks(VENUS_ARRIVAL_FUEL)
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    need = bot._well_closure_need_kg(o)
    assert need is not None and need > 0.0  # a finite deficit, not a dead class
    act = bot.decide(obs)
    assert act is None
    assert bot.slow_planet == "sol-venus"
    assert "sol-venus" not in bot.dead_wells
    act = bot.decide(sim._bot_observation(ship))
    assert act is not None and act.get("type") == "travel_to_planet"
    assert act.get("planet_id") == "sol-ceres"


def test_dead_well_is_learned_at_the_no_landing_program_state(sim) -> None:
    """The measured spawn state (the seed-7 founders at the earth anchor,
    full 900 t tank): the kernel publishes NO landing program at that
    mass (can_land=False, quote -1) -> need=None -> the birth world is
    learned-dead at poll 1 (this is why the founders leave home at all).
    The knowledge survives departure (slow_planet resets, dead_wells
    does not) and clears only on a live landing there."""
    Bot = load_bot_class()
    ship = sim.spawn_bot_ship(Bot)  # the anchor: sol-earth, full tank
    ship.state = "ORBITING"
    bot = ship.bot
    o = bot._norm(sim._bot_observation(ship))
    assert o["ship"].get("can_land") is False
    assert bot._well_closure_need_kg(o) is None
    act = bot.decide(sim._bot_observation(ship))
    assert act is None
    assert "sol-earth" in bot.dead_wells
    assert bot.slow_planet == "sol-earth"
    # departure: slow_planet resets, the learned dead well persists
    ship.planet_id = "sol-ceres"
    ship.state = "ORBITING"
    bot.decide(sim._bot_observation(ship))
    assert bot.slow_planet is None
    assert "sol-earth" in bot.dead_wells
    # a live landing elsewhere does NOT clear another world's ban...
    ship.state = "LANDED"
    bot.decide(sim._bot_observation(ship))
    assert "sol-earth" in bot.dead_wells
    # ...only landing on the world itself clears it (observations beat priors)
    ship.planet_id = "sol-earth"
    bot.decide(sim._bot_observation(ship))
    assert "sol-earth" not in bot.dead_wells


# --- the scene pin: the seed-7 trap is gone -----------------------------------


@pytest.mark.slow
def test_seed7_fleet_escapes_the_venus_trap_and_mines_ceres(real_env) -> None:
    """The 19-year seed-7 scene (the acceptance's honest-0 seed): BASE
    froze three founders in venus orbit at 210 579 kg below every ticket
    price (digest f419b820…). With canon §28 the revisit never happens
    (the pre-check refuses the venus row at the 375 683 kg state), the
    fleet escapes after ONE fogged visit and mines the cheap well:
    every founder LANDED at sol-ceres, zero BOT_ERROR."""
    sim = SimState.create(seed=7)
    Bot = load_bot_class()
    for _ in range(3):
        sim.spawn_bot_ship(Bot)
    errors = 0
    while sim.years < 19.0:
        sim.step(ticks=STRIDE)
        for ev in sim.drain_events():
            if ev.get("event") == "BOT_ERROR":
                errors += 1
    assert errors == 0
    ships = list(sim.ships.values())
    assert len(ships) == 3
    for sh in ships:
        assert sh.state == "LANDED"
        assert sh.planet_id == "sol-ceres"
        assert sh.hold_kg > 0.0 or sh.fuel_kg > 50_000.0
        # the birth world's well was learned dead at spawn (the measured
        # founders cannot open earth's well at the full tank) — and the
        # knowledge persisted through the whole flight
        assert "sol-earth" in sh.bot.dead_wells
        assert "sol-venus" not in sh.bot.dead_wells  # finite deficit ≠ dead class
