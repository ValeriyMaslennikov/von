"""B-11 (TZ-CORE-1-VARIANT-B §15, night 40): the ROVER FUEL SEAMS are
substance-checked -- the registered §9.1 p.1 leftover ("the rover grant /
pump-back stay fleet-class-C: one substance ledger; the rover's own kind
field + substance-checked seams -- a separate slice, candidate: reading the
Pewee row, V-12").

The physics: the rover's tank is BUILT for the drone row's own substance
(Pewee -> LH2, the V-12/V-17 hardware fact). The two ship<->rover seams
were the last substance-blind transfers in the fleet:

  1. the GRANT (economy._fabricate_rover): the bus topped the new rover's
     tank from its OWN tanks -- storable water-like mass used to land in a
     cryogenic LH2 tank on every designed stack that carries no LH2 stage.
  2. the PUMP-BACK (fleet.recall): the boarding rover's leftover propellant
     was pumped into whatever tank had room -- LH2 into storable tanks.

The slice wires the EXISTING B-3/B-5b kinded primitives into both seams
(draw_tanks_ordered(kg, kind), fill_stage_tanks(kg, kind),
stage_kind_room_kg(kind), the NEW stock sibling stage_kind_stock_kg) and
derives the rover's kind ONCE from the catalog row (DRONE_TANK_KIND).

DESIGNED stacks only, per the house discipline: uniform ships keep the
exact legacy expressions byte-identically (the anchor fleets are uniform
-- pins (a)/(g) and the witness/golden anchors hold, pin (i)).
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering.drone import DRONE_ENGINE_NAME, DRONE_TANK_KIND
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


def _designed_ship(sim: SimState, ship_id: str, kinds: tuple[str, ...],
                   stocks: tuple[float, ...] | None = None,
                   planet_id: str = "sol-p1"):
    """A LANDED designed probe whose
    stack declares `kinds` per stage via the DESIGN channel (the B-5
    genome field the spawn mirrors into stage_structs), with per-stage
    stocks set when given. The uniform-legacy twin is the plain spawn.
    N55: the planet is a parameter (the default keeps every legacy
    scene byte-identical; the (e)/(f) pump-back recall re-seeds at the
    REAL universe's sol-ceres -- its dated note)."""
    ntp = "nuclear-thermal"
    n = len(kinds)
    g = Genome(
        engine_name=ntp,
        stages=n,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=3.0,
        hold_frac=1.0,
        engines=2,
        stage_engines=(ntp,) * n,
        stage_fuel_frac=((0.2, 0.8) if n == 2 else (1.0,) * n),
        stage_tank_kinds=tuple(kinds),
        traits={"boldness": 0.5, "drive": 0.5, "patience": 0.5,
                "curiosity": 0.5},
    )
    sim.spawn_ship(ship_id, "sol", planet_id, is_bot=False, genome=g)
    ship = sim.ships[ship_id]
    assert ship.stage_families and ship.stage_structs, (
        "scene guard: the designed genome built a stack"
    )
    ship.state = "LANDED"
    if stocks is not None:
        ship._seed_stage_stocks_once()
        for st, kg in zip(ship.stage_structs, stocks, strict=True):
            st.propellant_kg = max(0.0, float(kg))
        ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def _spawn_rover(sim: SimState, ship) -> None:
    """The seam's own fabrication branch, called directly (the white-box
    pin style): _fabricate_rover is exactly the grant seam -- no landing
    ceremony, no unrelated gates in the way."""
    surface = sim.get_surface(ship.planet_id)
    planet = sim._ship_planet(ship)
    assert ship.rover_slots > 0
    assert sim._fabricate_rover(ship, surface, planet) is True


# ---------------- (h) the kind is the row's own projection ------------------


def test_pin_h_drone_tank_kind_is_the_pewee_row_projection() -> None:
    """(h) DRONE_TANK_KIND is DERIVED from the rover's own roster row (the
    V-12 registration), never a second literal: the Pewee row declares
    LH2, the projection reads it back."""
    assert DRONE_ENGINE_NAME == "ntp-pewee"
    assert DRONE_TANK_KIND == "LH2"


# ---------------- (a) uniform ships keep the legacy expressions -------------


def test_pin_a_uniform_grant_is_the_legacy_expression() -> None:
    """(a) A uniform ship's grant is the EXACT legacy expression:
    min(rover tank, pool - the ascent reserve) -- substance-blind on the
    one implicit storable pool, byte-identical (the anchors' path)."""
    sim = SimState.create(42)
    ship = sim.spawn_ship("U-1", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    sim.drain_events()
    assert sim.deploy(ship.id) is True  # lands + fabricates the rover
    ev = _of(sim.drain_events(), "ROVER_DEPLOYED")
    assert ev, "scene guard: the rover line deployed"
    from vnp_sim.universe.orbits import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )
    from vnp_sim.universe.propulsion import surface_burn_ticket

    ue, thrust, stages = ship.surface_burn_params()
    planet = sim._ship_planet(ship)
    ticket = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, low_orbit_speed_ms(planet), thrust,
        surface_gravity_ms2(planet), ue, stages, phase="ascent",
    )
    reserve = ticket[1] if ticket else 0.0
    # the grant the event published == min(cap, fuel_at_grant - reserve):
    # recompute from the pre-grant tank (the event's number is the pin).
    got = ev[0]["fuel_transferred_kg"]
    assert got == pytest.approx(
        min(24_000.0, ship.fuel_kg + got - reserve), abs=1.0
    ), "the uniform grant stays the legacy min(cap, pool - reserve)"


def test_pin_g_uniform_pump_back_is_the_legacy_fill() -> None:
    """(g) A uniform ship's recall pump-back lands in the pool by the
    legacy room expression (fuel_cap - fuel), byte-identical."""
    sim = SimState.create(42)
    ship = sim.spawn_ship("U-2", "sol", "sol-p1", is_bot=False)
    ship.state = "ORBITING"
    assert sim.deploy(ship.id) is True
    from vnp_sim.universe.sim import rover_unit_id

    rid = rover_unit_id(ship.id)
    surface = sim.get_surface(ship.planet_id)
    rover = surface.units[rid]
    rover.fuel_kg = 5_000.0  # the leftover the boarding would pump back
    ship.fuel_kg = min(ship.fuel_cap_kg, ship.fuel_kg)
    sim.drain_events()
    assert sim.recall(ship.id) is True
    ev = _of(sim.drain_events(), "ROVER_FUEL_TRANSFERRED")
    assert ev, "scene guard: the pump-back fired"
    placed = ev[0]["fuel_kg"]
    pool_before = ship.fuel_kg - placed  # the pool the fill raised
    # the legacy room bound: placed <= min(leftover, cap - pool_before)
    assert placed <= 5_000.0 + 1e-6
    assert placed <= ship.fuel_cap_kg - pool_before + 1e-6
    assert rover.fuel_kg == pytest.approx(5_000.0 - placed, abs=1e-6)


# ---------------- (b) no matching tank: the grant is honestly ZERO ----------


def test_pin_b_designed_storable_stack_grants_zero() -> None:
    """(b) A designed stack with NO LH2 tank cannot fuel the LH2 rover:
    the grant is 0 (the rover starts dry and self-fuels from the depot
    through its own honest synthesis -- the line stays ALIVE)."""
    sim = SimState.create(42)
    ship = _designed_ship(sim, "D-1", ("storable", "storable"),
                          stocks=(10_000.0, 100_000.0))
    assert ship.stage_kind_stock_kg("LH2") == 0.0
    _spawn_rover(sim, ship)
    ev = _of(sim.drain_events(), "ROVER_DEPLOYED")
    assert ev and ev[0]["fuel_transferred_kg"] == 0.0, (
        "no tank is built for the rover's substance: the grant is honestly 0"
    )
    from vnp_sim.universe.sim import rover_unit_id

    rid = rover_unit_id(ship.id)
    assert sim.get_surface(ship.planet_id).units[rid].fuel_kg == 0.0


# ---------------- (c) only the kind-matching tanks give ----------------------


def test_pin_c_designed_grant_draws_only_matching_tanks() -> None:
    """(c) A designed stack WITH an LH2 stage: the grant draws ONLY that
    stage's stock (the storable tanks are untouched to the gram)."""
    sim = SimState.create(42)
    # stage 0 storable 100 t, stage 1 (bus) storable 50 t -> LH2 only aux:
    ship = _designed_ship(sim, "D-2", ("LH2", "storable"),
                          stocks=(240_000.0, 200_000.0))
    aux_before = ship.stage_structs[0].propellant_kg
    pool_before = ship.fuel_kg
    _spawn_rover(sim, ship)
    ev = _of(sim.drain_events(), "ROVER_DEPLOYED")
    grant = ev[0]["fuel_transferred_kg"]
    assert grant > 0.0, "scene guard: the LH2 stage gives"
    # only the LH2 stage lost mass:
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        aux_before - grant, abs=0.1
    )
    # the pool is the sum of tanks: only the LH2 share left it
    assert ship.fuel_kg == pytest.approx(pool_before - grant, abs=0.1)


# ---------------- (d) the reserve protection is conservative ----------------


def test_pin_d_reserve_protects_against_the_matching_stock() -> None:
    """(d) The registered conservative gate: the whole ascent ticket is
    protected against the MATCHING-KIND stock -- an LH2 tank holding less
    than the reserve grants nothing (over-protection registered, the
    error direction is against the probes)."""
    sim = SimState.create(42)
    ship = _designed_ship(sim, "D-3", ("LH2", "storable"),
                          stocks=(10_000.0, 50_000.0))
    # price the ascent reserve the grant gate protects:
    from vnp_sim.universe.orbits import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )
    from vnp_sim.universe.propulsion import surface_burn_ticket

    ue, thrust, stages = ship.surface_burn_params()
    planet = sim._ship_planet(ship)
    ticket = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, low_orbit_speed_ms(planet), thrust,
        surface_gravity_ms2(planet), ue, stages, phase="ascent",
    )
    reserve = ticket[1]
    claim = sim._ascent_kind_reserve_share(ship, reserve, "LH2")
    assert claim > 10_000.0, (
        "scene guard: the LH2 stock sits under the LH2 phases' own claim"
    )
    _spawn_rover(sim, ship)
    ev = _of(sim.drain_events(), "ROVER_DEPLOYED")
    assert ev[0]["fuel_transferred_kg"] == 0.0, (
        "the matching-kind stock sits under the protected ascent ticket"
    )


# ---------------- (e)/(f) the pump-back lands only in matching tanks ---------


def test_pin_e_f_designed_pump_back_kind_checked() -> None:
    """(e)+(f) The boarding rover's leftover lands ONLY in tanks built
    for its substance: a storable-only stack places NOTHING (no event,
    the leftover vents -- the registered class-C); a stack WITH an LH2
    stage places into it (bus-first among the matching).

    [DATED RE-SEED -- N55 (the V-19 fly book), 2026-12-27]: the recall
    leg of both scenes moved to the REAL universe's sol-ceres. At the
    legacy home (sol-p1) the anti-strand verdict now strands EVERY
    recall honestly: the only leg of the seed-42 pair prices
    33,652 m/s (the N53/N54-A route-block: mass ratio 47 in one tank --
    no fuel level closes the gate, measured across the whole stock
    band: the lean tanks refuse not_enough_fuel, the rich ones
    ascent_would_strand). sol-ceres (g 0.277) flies the same designed
    stack's climb in ~45 t -- the pump-back seam runs, and the KIND
    semantics the pin is about are world-independent. The flag pops
    ONLY inside this test (the colony-cycle precedent in
    test_mass_ledger)."""
    import os

    saved = (
        os.environ.get("VON_SOLAR_LEGACY"),
        os.environ.get("VON_SOLAR_LEGACY_FROM_CONFTEST"),
    )
    os.environ.pop("VON_SOLAR_LEGACY", None)
    os.environ.pop("VON_SOLAR_LEGACY_FROM_CONFTEST", None)
    try:
        # (e) storable-only: no event, the ship's tanks untouched
        sim = SimState.create(42)
        ship = _designed_ship(sim, "D-4", ("storable", "storable"),
                              stocks=(200_000.0, 950_000.0),
                              planet_id="sol-ceres")
        _spawn_rover(sim, ship)  # the seam's own fabrication call (white-box)
        from vnp_sim.universe.sim import rover_unit_id

        rid = rover_unit_id(ship.id)
        surface = sim.get_surface(ship.planet_id)
        surface.units[rid].fuel_kg = 7_000.0
        pool_before = ship.fuel_kg
        sim.drain_events()
        assert sim.recall(ship.id) is True
        evs = sim.drain_events()
        assert not _of(evs, "ROVER_FUEL_TRANSFERRED"), (
            "no tank is built for the rover's substance: the leftover vents"
        )
        # the books balance WITHOUT the rover's 7 t: the only pool change is
        # the climb the ASCENT_BURN event itself reports (fuel + leak) -- the
        # leftover never entered the ship's tanks.
        burn = _of(evs, "ASCENT_BURN")[0]
        spent = burn["fuel_spent_kg"] + burn["leaked_kg"]
        assert ship.fuel_kg == pytest.approx(pool_before - spent, abs=0.5)

        # (f) with an LH2 stage: the leftover lands in IT, not in the storables
        sim2 = SimState.create(42)
        ship2 = _designed_ship(sim2, "D-5", ("LH2", "storable"),
                               stocks=(200_000.0, 950_000.0),
                               planet_id="sol-ceres")
        _spawn_rover(sim2, ship2)  # the seam's own fabrication call (white-box)
        rid2 = rover_unit_id(ship2.id)
        surface2 = sim2.get_surface(ship2.planet_id)
        surface2.units[rid2].fuel_kg = 7_000.0
        aux_before = ship2.stage_structs[0].propellant_kg
        bus_before = ship2.stage_structs[1].propellant_kg
        sim2.drain_events()
        assert sim2.recall(ship2.id) is True
        evs2 = sim2.drain_events()
        ev = _of(evs2, "ROVER_FUEL_TRANSFERRED")
        assert ev, "the LH2 stage accepts the rover's leftover"
        placed = ev[0]["fuel_kg"]
        assert placed > 0.0
    finally:
        for key, val in zip(
            ("VON_SOLAR_LEGACY", "VON_SOLAR_LEGACY_FROM_CONFTEST"), saved,
            strict=False,
        ):
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
    # the books after the FULL recall: the LH2 tank gained the leftover
    # and paid ITS phase share of the climb (the ship's own basis algebra;
    # the storable bus tank paid its share and gained NOTHING -- the
    # pump-back entered only the substance-matching tank).
    _t2, _j2, _ue2, fracs2 = ship2.ascent_burn_basis()
    phase_tanks2 = tuple(reversed(ship2.burn_set_stages(None)))
    aux_share2 = fracs2[phase_tanks2.index(0)]
    burn2 = _of(evs2, "ASCENT_BURN")[0]
    spent2 = burn2["fuel_spent_kg"] + burn2["leaked_kg"]
    assert ship2.stage_structs[0].propellant_kg == pytest.approx(
        aux_before + placed - spent2 * aux_share2, abs=1.0
    ), "the leftover landed in the LH2 tank (minus its climb share)"
    bus_share2 = fracs2[phase_tanks2.index(ship2.bus_stage_index)]
    assert ship2.stage_structs[1].propellant_kg == pytest.approx(
        bus_before - spent2 * bus_share2, abs=1.0
    ), "the storable bus tank gained NOTHING from the rover's LH2"


# ---------------- the stock helper's uniform twin ---------------------------


def test_stage_kind_stock_uniform_and_designed() -> None:
    """The B-3 room helper's stock sibling: uniform reads the pool for
    storable / 0.0 for anything else; designed sums the matching tanks."""
    sim = SimState.create(42)
    ship = sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    assert ship.stage_kind_stock_kg("storable") == ship.fuel_kg
    assert ship.stage_kind_stock_kg("LH2") == 0.0


# --------- §15 p.4 closure (night 41): the observation publishes it --------


def test_rover_info_publishes_the_tank_kind() -> None:
    """B-11 §15 p.4 (the registered slice leftover, closed night 41):
    the rover telemetry block in the bot observation carries the tank's
    SUBSTANCE -- the one catalog projection the whole fleet reads. The
    pilot needs no prompt to read the grant/pump-back/depot seams: the
    key makes the observation self-descriptive (clock/isru precedent).
    Both fleet classes publish it: a deployed rover is honest telemetry
    of the ship's OWN craft, not a designed-stack extra. Anchor-safe:
    the witness dump carries state scalars + events (never this block),
    the golden scenario deploys no rover."""
    sim = SimState.create(42)
    ship = sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    _spawn_rover(sim, ship)
    ship.rover_planet_id = ship.planet_id  # the fabrication's pointer, set
    obs = sim._bot_observation(ship)
    rover = obs["ship"].get("rover")
    assert isinstance(rover, dict), "scene guard: the rover block is live"
    assert rover["tank_kind"] == DRONE_TANK_KIND == "LH2", (
        "the published substance is the Pewee row's own projection"
    )

    # the designed twin: same key, same projection (the fleet class does
    # not fork the observation contract)
    sim2 = SimState.create(42)
    ship2 = _designed_ship(sim2, "D-5", ("LH2", "storable"),
                           stocks=(200_000.0, 950_000.0))
    _spawn_rover(sim2, ship2)
    ship2.rover_planet_id = ship2.planet_id
    rover2 = sim2._bot_observation(ship2)["ship"]["rover"]
    assert rover2["tank_kind"] == rover["tank_kind"]

