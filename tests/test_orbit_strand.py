"""N40-S1 (night 40, TZ-SIM-DEEPENING §21): the ANTI-STRAND slice test matrix.

The owner's live complaint (night 40): a probe reaches orbit and idles forever
("not enough fuel, will wait") although waiting cannot help -- propellant does
not appear in orbit. The §21 slice closes the two honest gaps:

  1. the ASYMMETRY: a hop must carry its landing reserve at the target
     (PHYS stage 10), but `recall` let a craft burn its tank down to a
     bare ascent ticket and strand itself in orbit. The new gate refuses
     `ascent_would_strand` when the POST-ASCENT state has no program.
  2. the NON-TERMINAL DERELICT: a craft that can neither leave, land,
     refuel nor skim hung in orbit forever. The mortality scan now opens
     a SHIP_STRANDED episode and, after STRAND_GRACE_TICKS (5 years,
     class-B), kills the craft with SHIP_LOST cause="stranded_in_orbit".

THE MATRIX IS RED BY DESIGN: it pins the kernel contract (the names below)
BEFORE the implementation lands. Every pin must fail against the current
kernel for its EXPECTED reason (AttributeError: no `stranded_tick` / no
`_orbit_strand_state`; KeyError: no `launch_plan`/`stranded` block; the
missing `ascent_would_strand` refusal; the missing SHIP_STRANDED/SHIP_LOST
events) -- never for an import/syntax error of this file. The pinned names
(docs/TZ-SIM-DEEPENING.md §21, the formulas-before-code contract):

  - Ship field          `stranded_tick: int | None = None`      (3-R lazy)
  - module constant     `STRAND_GRACE_TICKS = int(5.0 * TICKS_PER_YEAR)`
  - SimState predicate  `_orbit_strand_state(ship, *, fuel_kg=None,
                        bus_fuel_kg=None) -> dict` with EXACTLY the keys
                        {can_land, landing_kg, can_hop, hop_min_kg,
                        can_refine, refine_ready_kg, can_skim, stranded}
  - recall() gate       `_fail(ship, "ascent_would_strand")` AFTER the fuel
                        sufficiency checks, BEFORE any draw; the depot loads
                        that already happened stay
  - the mortality scan  SHIP_STRANDED (once per episode) -> SHIP_LOST
                        (cause="stranded_in_orbit") -> the deaths registry
                        entry with the SAME keys as the bus_wear entry
  - observability       `_bot_observation["ship"]["launch_plan"]` (LANDED),
                        `"stranded"` block (a stranded episode) in
                        `_bot_observation["ship"]` AND `Ship.to_view`;
                        byte-identical legacy shapes otherwise
  - my_bot mirrors      FAILURES + "ascent_would_strand" (fuel
                        mobilization), `_recall_ready` reading
                        launch_plan (return_fuel_kg leg floor, not the
                        MIN_FUEL_KG fallback), `_validate` eating the
                        doomed recall, `_when_orbiting` silent in a true
                        strand

Scene discipline (the battery's conventions): every test builds its own sim
(deterministic seeds, no RNG in the kernel paths exercised), prices every
ticket with the kernel's OWN pure functions (no re-derived algebra), and
white-boxes only state the tests own (tank levels, hold contents, tick,
planet density never touched here). The universe split follows the battery
default: the pins that need the MEASURED solar system (giants, the dry
Earth crust, the Mars window) use the `real_env` fixture of
tests/test_first_departure.py; the pure strand mechanics run on the legacy
generation the conftest battery default selects.
"""

from __future__ import annotations

import math
import pickle

import pytest

import vnp_sim.universe.minor as minor
import vnp_sim.universe.sim as simmod
from vnp_sim.core.si import DECIDE_EVERY_TICKS
from vnp_sim.engineering.production import (
    PROP_SYNTH_J_PER_KG,
    chain_budget_kg,
    synth_plan,
)
from vnp_sim.units.my_bot import MIN_FUEL_KG, Bot
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    fuel_for_dv,
    reserve_surface_kg,
    surface_burn_ticket,
    surface_burn_ticket_ignition,
    surface_burn_ticket_seq,
)
from vnp_sim.universe.sim import (
    TICKS_PER_YEAR,
    SimState,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)

# NOTE (RED discipline): `STRAND_GRACE_TICKS` and `_orbit_strand_state` are
# NEW kernel names -- they are touched ONLY through `simmod.` / instance
# calls inside the tests so the file imports cleanly against the pre-slice
# kernel and every pin fails for its expected AttributeError, never an
# ImportError of this file.

LEGACY_SEED = 42
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
# The canonical strand staging: a pool below the return ticket, below every
# menu hop, below the belt-skimming pass and with an empty hold -- no
# program exists. 5 t is below all of them on every scene world here.
STRAND_FUEL_KG = 5_000.0


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_first_departure.py contract: these sims see the REAL
    measured universe (the battery default is the legacy generation)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


# ---------------- scene helpers (the kernel's own pricing, no algebra) ------


def _legacy_sim() -> SimState:
    """A fresh legacy-generation sim (the conftest battery default)."""
    return SimState.create(LEGACY_SEED)


def _spawn(sim: SimState, ship_id: str, planet_id: str) -> simmod.Ship:
    """A non-bot probe at `planet_id` with a drained event log."""
    ship = sim.spawn_ship(ship_id, "sol", planet_id, is_bot=False)
    sim.drain_events()
    return ship


def _tickets(sim: SimState, ship: simmod.Ship) -> tuple[tuple[float, float], tuple[float, float]]:
    """(ascent, landing): the EXACT uniform recall()/deploy() standard
    tickets on the craft's current dry+hold -- the same pure calls both
    gates price by (fleet.py), so the test never re-derives physics."""
    planet = sim._ship_planet(ship)
    ue, thrust, stages = ship.surface_burn_params()
    m = ship.dry_kg + ship.hold_kg
    v = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    asc = surface_burn_ticket(m, v, thrust, g, ue, stages, phase="ascent")
    land = surface_burn_ticket(m, v, thrust, g, ue, stages, phase="landing")
    assert asc is not None, "scene guard: the anchor world must admit the ascent"
    assert land is not None, "scene guard: the anchor world must admit the landing"
    return asc, land


def _landing_kg(ship: simmod.Ship, land: tuple[float, float]) -> float:
    """The return ticket WITH its PHYS-stage-12 leak surcharge -- the
    predicate's `landing_kg` (deploy() prices ticket + leak the same way)."""
    return land[1] * (1.0 + ship.tank_leak_frac)


def _ascent_kg(ship: simmod.Ship, asc: tuple[float, float]) -> float:
    """The ascent ticket with its leak surcharge (recall()'s own terms)."""
    return asc[1] * (1.0 + ship.tank_leak_frac)


def _hop_min(sim: SimState, ship: simmod.Ship) -> float | None:
    """The cheapest land_ok menu price (the predicate's `hop_min_kg`; the
    menu prices do not depend on the current tank)."""
    prices = [r["fuel_kg"] for r in sim.reachable_targets(ship) if r["land_ok"]]
    return min(prices) if prices else None


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


def _honest_staged(
    sim: SimState, ship: simmod.Ship, asc: tuple[float, float], post_pool: float
) -> float | None:
    """N51 (V-19, dated): the SELF-CONSISTENT program tank. The honest
    recall prices the WHOLE staged tank (the fly form from dry + hold + T,
    everything rides the climb), so the staging solves

        T = fly_ascent_ticket(dry + hold + T) * (1 + leak) + post_pool

    (the minimal loaded corner -- the same fixed point the kernel's
    reserve logic uses; monotone from the load-form start). None = no
    honest program of this class exists."""
    from vnp_sim.universe.propulsion import surface_burn_ticket_ignition

    planet = sim._ship_planet(ship)
    ue, thrust, stages = ship.surface_burn_params()
    v = low_orbit_speed_ms(planet)
    g = surface_gravity_ms2(planet)
    t = _ascent_kg(ship, asc) + post_pool
    for _ in range(80):
        tk = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + t, v, thrust, g, ue, stages,
            phase="ascent",
        )
        if tk is None:
            return None
        new = tk[1] * (1.0 + ship.tank_leak_frac) + post_pool
        if abs(new - t) < 1e-6:
            return new
        t = new
    return t


# ---------------- (a) the ascent_would_strand refusal -----------------------


def test_pin_a_ascent_would_strand_refusal_and_honest_loads(real_env) -> None:
    """(a) §21.5: post-fuel < the return ticket AND no hop affordable ->
    recall refuses `ascent_would_strand`, the craft stays LANDED, and the
    depot loads that already happened stay honestly done."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "P-1", "sol-earth")
    ship.state = "LANDED"
    assert sum(sim.get_surface("sol-earth").stored_kg.values()) == 0.0
    asc, land = _tickets(sim, ship)
    hop = _hop_min(sim, ship)
    # the stranded staging: the post-ascent pool covers NOTHING
    post_pool = 10_000.0
    assert _landing_kg(ship, land) > post_pool, "scene guard: no return program"
    assert hop is None or hop > post_pool, "scene guard: no affordable mission"
    staged = _honest_staged(sim, ship, asc, post_pool)
    assert staged is not None, "scene guard: the honest program exists"
    ship.set_tanks(staged)
    sim.drain_events()

    ok = sim.recall(ship.id)
    assert ok is False, (
        "the ascent must refuse: the post-ascent pool covers neither the "
        "return ticket nor any menu hop (the flight-director program)"
    )
    assert ship.last_result == "ascent_would_strand"
    assert ship.state == "LANDED"
    assert ship.fuel_kg == staged, "a refused ascent debits nothing"
    ev = sim.drain_events()
    assert [e["event"] for e in ev] == ["ACTION_FAILED"], (
        "no burn may fire on a refused ascent"
    )
    assert ev[0]["reason"] == "ascent_would_strand"

    # the loads-stay-honest half: BOTH depot loads happen BEFORE the gate
    # (the same semantics as the not_enough_fuel refusal) and STAY -- mass
    # already in the hold AND in the tank. The depot keeps ore PAST the
    # hold request, so the ISRU fuel line tops the tank with ONE window's
    # worth and SPENDS the chain window. NIGHT-40 CORRECTION (the batch
    # catch: recall_loads_ore_and_refuels_isru): a spent window is a
    # BOUNDED wait, not a dead program -- the predicate reads the chain
    # window at the NEXT decision boundary, so a craft whose hold carries
    # ORE has a live refine program and the ascent is LEGAL. The honest
    # refused staging is therefore the ore-free one: the pilot asks for
    # an EMPTY hold (hold_kg=0), the fuel line still spends its window
    # on the tank, and the post-ascent craft has neither a landing
    # program, nor a hop, nor any ore to refine -- the verdict is stranded
    # whatever the window state reads, and the loads stay honestly done.
    surface = sim.get_surface("sol-earth")
    surface.stored_kg["metal_ore"] = 12_000.0
    budget = chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship)
    )
    assert budget > 0.0, "scene guard: the launch line has an open window"
    # (i) the ORE-LOADED ascent is LEGAL now: the hold load (5 t of ore)
    # IS the orbit program -- one window later the plant converts it.
    ok_ore = sim.recall(ship.id, hold_kg=5_000.0)
    assert ok_ore is True, (
        "the loaded craft has a live refine program (the window reopens): "
        "the gate must NOT refuse this ascent"
    )
    assert ship.state == "ORBITING"
    sim.drain_events()
    # land back for the refused staging (the honest free return is the
    # covered ticket; reuse the same craft on the surface)
    ship.state = "LANDED"
    ship.hold_kg = 0.0
    # (ii) the ORE-FREE staging: the tank again exactly the climb, the
    # fuel line spends the window, the hold stays EMPTY -> the post state
    # has no program -> the refusal fires and the loads stay.
    ship.set_tanks(staged)
    sim.tick += DECIDE_EVERY_TICKS  # one full window reopens for the line
    surface.stored_kg["metal_ore"] = 12_000.0
    budget2 = chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship)
    )
    assert budget2 > 0.0, "scene guard: the line's own window reopened"
    ok2 = sim.recall(ship.id, hold_kg=0.0)
    assert ok2 is False
    assert ship.last_result == "ascent_would_strand"
    assert ship.state == "LANDED"
    assert ship.hold_kg == pytest.approx(0.0), "the pilot asked for an empty hold"
    assert ship.fuel_kg == pytest.approx(staged + budget2), (
        "the ISRU window batch the fuel line placed STAYED -- and no debit"
    )
    ev2 = sim.drain_events()
    assert ev2[-1]["event"] == "ACTION_FAILED"
    assert ev2[-1]["reason"] == "ascent_would_strand"


# ---------------- (b) the return program makes the ascent legal -------------


def test_pin_b_return_program_makes_the_ascent_legal(real_env) -> None:
    """(b) §21.5: post-fuel >= the return ticket (no hop needed) -> the
    ascent is LEGAL (the return program exists) and the path stays legacy."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "B-1", "sol-earth")
    ship.state = "LANDED"
    asc, land = _tickets(sim, ship)
    post = _landing_kg(ship, land) * 1.08
    # N51 (V-19, dated): the honest recall prices the WHOLE staged tank
    # (everything rides) -- the staging is the self-consistent program
    # level: fly_ticket(dry+hold+T) + post == T (the loaded corner).
    staged = _honest_staged(sim, ship, asc, post)
    assert staged is not None, "scene guard: the honest program exists"
    ship.set_tanks(staged)
    sim.drain_events()

    assert sim.recall(ship.id) is True
    assert ship.state == "ORBITING"
    # the honest leftover: the staged tank minus the FLY ticket it paid
    from vnp_sim.universe.propulsion import surface_burn_ticket_ignition

    _pl = sim._ship_planet(ship)
    _ue, _th, _st = ship.surface_burn_params()
    _tk = surface_burn_ticket_ignition(
        staged + ship.dry_kg + ship.hold_kg - ship.fuel_kg
        - (staged + ship.dry_kg + ship.hold_kg - ship.fuel_kg)
        + (ship.dry_kg + ship.hold_kg + staged),
        low_orbit_speed_ms(_pl), _th, surface_gravity_ms2(_pl),
        _ue, _st, phase="ascent",
    )
    assert ship.fuel_kg == pytest.approx(
        staged - _tk[1] * (1.0 + ship.tank_leak_frac), rel=1e-6
    )
    sim._check_fleet_mortality()
    ev = sim.drain_events()
    assert not _of(ev, "SHIP_STRANDED"), "a covered return program is no strand"
    assert not _of(ev, "SHIP_LOST")
    assert ship.id in sim.ships
    assert ship.stranded_tick is None  # (RED pre-slice: AttributeError)


# ---------------- (c) the hop mission makes the ascent legal ----------------


def test_pin_c_hop_mission_makes_the_ascent_legal(real_env) -> None:
    """(c) §21.5: post-fuel < the return ticket BUT an affordable hop exists
    -> the ascent is LEGAL (the mission exists). The real solar system gives
    the honest window: the Earth return ticket (176 t) costs more than the
    cheapest menu hop (Mars, 155 t)."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "C-1", "sol-earth")
    # N51 (V-19, dated): the honest climb prices the WHOLE staged tank
    # (everything rides) -- the 2-module seed cannot lift the honest
    # program tank on this world; the cluster grows (white-box, the same
    # way the fixtures grow fuel_frac).
    # N52 (V-19 reconciliation, dated): the cluster growth must touch
    # BOTH faces -- `engines` is the label, module_s is the FLAT BOOK
    # alive_module_count (and so thrust_n) reads; engines alone never
    # reached the physics and the program fixed point diverged to
    # None. With the honest 8-module book the measured Earth program
    # converges: staged 678.0 kt (climb + the hop floor x1.03), recall
    # flies, the verdict publishes can_hop AND can_land -- no strand
    # (scripts/n52_c_program_scan.py, the engines x cap band map).
    ship.engines = 8  # thrust_n is the derived property
    ship.module_s = [0.0] * 8
    # the honest hop-mission program needs a bigger tank (the seed 900 t
    # cannot lift climb + hop floor from Earth) -- the design grows.
    ship.fuel_cap_kg = 2_000_000.0
    ship.state = "LANDED"
    asc, _land = _tickets(sim, ship)
    hop = _hop_min(sim, ship)
    # N51 (V-19, dated re-pin): under the honest book the sol-earth menu
    # reorders -- the cheapest hop (314.8 t from the real tank) is now
    # DEARER than the Earth return ticket (176 t): the (c) window is the
    # hop program being the STRICTER floor the plan must still cover.
    assert hop is not None, "scene guard: the menu still prices a hop"
    post = hop * 1.03
    _staged_h = _honest_staged(sim, ship, asc, post)
    assert _staged_h is not None, "scene guard: the honest program exists"
    ship.set_tanks(_staged_h)
    sim.drain_events()

    assert sim.recall(ship.id) is True
    assert ship.state == "ORBITING"
    sim._check_fleet_mortality()
    assert not _of(sim.drain_events(), "SHIP_STRANDED")
    # one truth: the verdict the scan used is the predicate's own
    v = sim._orbit_strand_state(ship)  # (RED pre-slice: AttributeError)
    assert v["can_hop"] is True
    # N51 (V-19, dated): the honest reorder -- the Earth return is now the
    # CHEAPER program, so a hop-covering pool covers both (the hop-only
    # window of the legacy book no longer exists on this stack; the
    # hop-covering staging is the SUFFICIENT one and still not a strand).
    assert v["can_land"] is True
    assert v["stranded"] is False


# ---------------- (d) the Q1 bus-tank branch on a designed stack ------------


def test_pin_d_designed_pool_covers_but_bus_tank_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(d) §21.5 (Q1): a DESIGNED stack whose post-ascent POOL covers the
    return ticket while its BUS TANK cannot -> the refusal. The landing
    burns the bus tank alone (B-2: no cross-feed exists) -- a rich ion
    cruise stage must not mask a poor bus."""
    # belt mining is a foreign owner gate (VON_SMALL_BODIES); this pin
    # isolates the Q1 branch -- the gate is pinned closed at call time the
    # same way economy.skim_belt reads it.
    monkeypatch.setattr(minor, "SMALL_BODIES", False)
    sim = _legacy_sim()
    genome = Genome(
        engine_name="electric-ion",
        stages=2,
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=("electric-ion", "nuclear-thermal"),
        stage_fuel_frac=(0.25, 0.75),
        traits=dict(TRAITS),
    )
    ship = sim.spawn_ship("D-1", "sol", "sol-p1", is_bot=False, genome=genome)
    ship.state = "LANDED"
    sim.drain_events()
    planet = sim._ship_planet(ship)
    g = surface_gravity_ms2(planet)
    v = low_orbit_speed_ms(planet)
    basis = ship.ascent_burn_basis()
    assert basis is not None, "scene guard: a designed stack prices bottom-up"
    thrust_lift, _j_lift, ue_seq, fracs = basis
    ticket = surface_burn_ticket_seq(
        ship.dry_kg + ship.hold_kg, v, thrust_lift, g, ue_seq, fracs, phase="ascent"
    )
    assert ticket is not None
    fuel_req = ticket[1]
    # recall()'s own phase walk: bus ignites first, the shares are the
    # ticket's fracs over the reversed firing set
    phase_tanks = tuple(reversed(ship.burn_set_stages(None)))
    n = len(phase_tanks)
    shares = fracs if fracs is not None and len(fracs) == n else (1.0 / n,) * n
    bus = ship.bus_stage_index
    bus_share = shares[phase_tanks.index(bus)]
    ue_l, thrust_l, stages_l = ship.surface_burn_params()
    land = surface_burn_ticket(
        ship.dry_kg + ship.hold_kg, v, thrust_l, g, ue_l, stages_l, phase="landing"
    )
    assert land is not None
    return_kg = land[1] * (1.0 + ship.tank_leak_frac)
    # the Q1 staging: every phase tank covers its share (the ascent prices),
    # the post POOL covers the return, the post BUS TANK cannot. The cruise
    # tank rides at its full 225 t design cap (25%), the bus at 300 t of its
    # 675 t cap (75%) -- enough for its own ascent phase, nothing for the
    # return the POOL can still cover.
    bus_pre, cruise_pre = 300_000.0, 225_000.0
    ship.set_tanks(bus_pre + cruise_pre, per_stage=(cruise_pre, bus_pre))
    assert bus_pre >= fuel_req * bus_share + 1e-9, "scene guard: the bus phase prices"
    assert cruise_pre >= fuel_req * (1.0 - bus_share) + 1e-9
    bus_post = bus_pre - fuel_req * bus_share
    pool_post = bus_pre + cruise_pre - fuel_req
    assert pool_post >= return_kg, "scene guard: the POOL covers the return"
    assert bus_post < return_kg, "scene guard: the BUS TANK does not (Q1)"
    stocks0 = [ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))]

    ok = sim.recall(ship.id)
    assert ok is False, (
        "the designed ascent must refuse: only the pool covers the return -- "
        "the landing burns the bus tank alone (Q1)"
    )
    assert ship.last_result == "ascent_would_strand"
    assert ship.state == "LANDED"
    assert [ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))] == stocks0, (
        "a refused ascent debits no phase tank"
    )


# ---------------- (e) giants in the menu do not break the return gate -------


def test_pin_e_giant_menu_rows_do_not_break_the_return_gate(real_env) -> None:
    """(e) §21.5: a gas giant in the target system keeps the menu honest
    (land_ok=False rows, no inf leaking into hop_min) and the return gate
    on one's own landable body still works; a craft AT the giant is judged
    by its honest exit hop."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "E-1", "sol-earth")
    # N52 (V-19 reconciliation, dated): the night-51 "cluster grows" note
    # was WRONG for this scene -- the engines=8 label was a no-op
    # (module_s is the flat book thrust_n reads) and the honest program
    # measured CONVERGENT at the seed 2-module cluster itself: TWR 1.156
    # at the 522.2 kt program tank, mult 1.105 -- comfortably inside the
    # ascent class. The label is deleted (a lying label is worse than
    # none); the tank headroom line stays (the design-growth fixture).
    ship.fuel_cap_kg = 2_000_000.0
    ship.state = "ORBITING"
    menu = sim.reachable_targets(ship)
    giants = {
        r["planet_id"]
        for r in menu
        if not sim.planet(r["planet_id"]).landable
    }
    assert "sol-jupiter" in giants, "scene guard: the measured Sol carries a giant"
    for row in menu:
        if row["planet_id"] in giants:
            # the honest menu row: no solid surface, no landing promise
            assert row["land_ok"] is False
            assert math.isinf(row["fuel_kg"])
            assert row["affordable"] is False

    # the return gate on the OWN landable body is untouched by the giants
    ship.state = "LANDED"
    asc, land = _tickets(sim, ship)
    hop = _hop_min(sim, ship)
    # N51 (V-19, dated): the honest reorder -- the hop floor may exceed
    # the return ticket; the giants scene only needs the row to PRICE.
    assert hop is not None
    _staged_h = _honest_staged(
        sim, ship, asc, _landing_kg(ship, land) * 1.08
    )
    assert _staged_h is not None, "scene guard: the honest program exists"
    ship.set_tanks(_staged_h)
    sim.drain_events()
    assert sim.recall(ship.id) is True
    assert ship.state == "ORBITING"
    v = sim._orbit_strand_state(ship)  # (RED pre-slice: AttributeError)
    # N52 (V-19, dated re-pin): the verdict prices the RESOLVED state --
    # the post-climb tank RIDES the descent (the fly book, canon 23.1
    # "the verdict prices the state it is ASKED about"), so the landing
    # quote is the ignition form from the CURRENT level, strictly dearer
    # than the tank-independent load corner (which stays the gate's
    # threshold). Measured: 182.3 t fly vs 176.0 t corner on this scene.
    planet_e = sim._ship_planet(ship)
    ue_le, thrust_le, stages_le = ship.surface_burn_params()
    tk_e = surface_burn_ticket_ignition(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg,
        low_orbit_speed_ms(planet_e), thrust_le,
        surface_gravity_ms2(planet_e), ue_le, stages_le, phase="landing",
    )
    assert tk_e is not None, "scene guard: the fly landing ticket exists"
    assert v["landing_kg"] == pytest.approx(
        tk_e[1] * (1.0 + ship.tank_leak_frac), rel=1e-9
    )
    assert v["landing_kg"] > _landing_kg(ship, land), (
        "the residual tank rides the descent (never free acceleration)"
    )
    # the hop minimum: the SAME menu walk on the SAME post-climb state
    # (the menu re-prices from the current tank under V-19 -- the
    # pre-climb walk priced the heavier spawn tank) -- one truth.
    hop_now = _hop_min(sim, ship)
    assert hop_now is not None and math.isfinite(hop_now)
    assert v["hop_min_kg"] is not None and math.isfinite(v["hop_min_kg"]), (
        "the giant rows' inf must never leak into the hop minimum"
    )
    # the menu row is ROUNDED to 0.1 kg at publication; the predicate's
    # hop_min is the same raw price (rounded only where blocks publish).
    assert v["hop_min_kg"] == pytest.approx(hop_now, abs=0.05)
    assert v["stranded"] is False

    # a craft parked at the giant: the honest exit-hop verdicts
    j = _spawn(sim, "J-1", "sol-jupiter")
    j.state = "ORBITING"
    vj = sim._orbit_strand_state(j)
    assert vj["can_land"] is False and vj["landing_kg"] is None, (
        "no solid surface: no landing ticket, no promise"
    )
    hj = _hop_min(sim, j)
    assert hj is not None
    j.set_tanks(hj * 1.2)  # the exit hop affordable
    vj2 = sim._orbit_strand_state(j)
    assert vj2["can_hop"] is True and vj2["stranded"] is False, (
        "a giant with an affordable exit hop is not a death trap"
    )
    j.set_tanks(STRAND_FUEL_KG * 2.0)  # below the exit hop AND the skim pass
    assert j.fuel_kg < hj
    vj3 = sim._orbit_strand_state(j)
    assert vj3["stranded"] is True, "the honest derelict at the giant"


# ---------------- (f) the predicate's four program verdicts -----------------


def test_pin_f1_refine_program_prevents_strand() -> None:
    """(f) §21.5: ore + an open chain window -> can_refine=True, the craft
    is NOT stranded; refine_ready_kg is the same min-chain quantity the
    ISRU block will publish."""
    sim = _legacy_sim()
    ship = _spawn(sim, "C-1", "sol-p1")
    ship.state = "ORBITING"
    ship.hold_kg = 50_000.0
    ship.set_tanks(20_000.0)
    v = sim._orbit_strand_state(ship)  # (RED pre-slice: AttributeError)
    assert v["can_refine"] is True
    budget = chain_budget_kg(ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship))
    assert budget > 0.0
    expected = min(ship.hold_kg, ship.fuel_cap_kg - ship.fuel_kg, budget)
    assert v["refine_ready_kg"] == pytest.approx(expected, rel=1e-6)
    assert v["stranded"] is False


def test_pin_f2_unmineable_substances_strand_honestly(
    real_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(f) §21.5: a xenon bus (0.1 ppm crustal: not mineable) and an LH2
    bus over the MEASURED DRY Earth crust (no water: no hydrogen) strand
    honestly even with ore in the hold; the storable twin at the same dry
    crust still refines (the class-C 1:1 line) and does not strand."""
    # the belt gate is foreign to this pin; the real Sol carries belts, so
    # pin it closed to isolate the SUBSTANCE branch
    monkeypatch.setattr(minor, "SMALL_BODIES", False)
    sim = SimState.create(LEGACY_SEED)
    water = sim.crust_water_wt("sol-earth")
    assert water == 0.0, "scene guard: the measured Earth crust is dry"
    # the xenon-bus twin: an NTP cruise stage over an ION bus declaring xenon
    gx = Genome(
        engine_name="nuclear-thermal",
        stages=2,
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=("nuclear-thermal", "electric-ion"),
        stage_fuel_frac=(0.25, 0.30),
        stage_tank_kinds=("storable", "xenon"),
        traits=dict(TRAITS),
    )
    x = sim.spawn_ship("X-1", "sol", "sol-earth", is_bot=False, genome=gx)
    x.state = "ORBITING"
    assert x.synth_product_kind() == "xenon", "scene guard: the declared bus kind"
    assert synth_plan("xenon", water) is None, "xenon is recycling/transfers only"
    x.hold_kg = 50_000.0
    x.set_tanks(10_000.0)
    v = sim._orbit_strand_state(x)  # (RED pre-slice: AttributeError)
    assert v["can_refine"] is False
    assert v["can_land"] is False and v["landing_kg"] is None, (
        "the 6.6 N ion bus cannot arrest the fall at Earth g"
    )
    assert v["can_hop"] is False
    assert v["hop_min_kg"] is None, "no land_ok row exists for this stack"
    assert v["stranded"] is True

    # the LH2 twin over the dry crust: hydrogen cannot be mined from rock
    # that carries none (the honest ISRU geography)
    gh = Genome(
        engine_name="electric-ion",
        stages=2,
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=("electric-ion", "nuclear-thermal"),
        stage_fuel_frac=(0.25, 0.30),
        stage_tank_kinds=("storable", "LH2"),
        traits=dict(TRAITS),
    )
    h = sim.spawn_ship("H-1", "sol", "sol-earth", is_bot=False, genome=gh)
    h.state = "ORBITING"
    assert h.synth_product_kind() == "LH2"
    assert synth_plan("LH2", water) is None
    h.hold_kg = 50_000.0
    h.set_tanks(10_000.0)
    vh = sim._orbit_strand_state(h)
    assert vh["can_refine"] is False and vh["stranded"] is True

    # the storable twin: the same dry crust, the class-C 1:1 line -- no strand
    s = _spawn(sim, "S-1", "sol-earth")
    s.state = "ORBITING"
    s.hold_kg = 50_000.0
    s.set_tanks(10_000.0)
    vs = sim._orbit_strand_state(s)
    assert vs["can_refine"] is True and vs["stranded"] is False


def test_pin_f3_the_skim_gate_is_the_owner_controlled_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(f) §21.5: can_skim is true ONLY under the open owner gate
    (VON_SMALL_BODIES): with the rubble pass affordable but the return
    ticket not, the gate decides between a program and a strand."""
    sim = _legacy_sim()
    ship = _spawn(sim, "K-1", "sol-p1")
    ship.state = "ORBITING"
    assert sim.minor_bodies.get("sol"), "scene guard: the legacy Sol carries a belt"
    skim_kg = fuel_for_dv(
        ship.dry_kg + ship.hold_kg, minor.SKIM_DV_KMS * 1000.0, ship.ue_ms
    )
    ship.set_tanks(skim_kg * 1.3)  # the belt pass is affordable...
    _asc, land = _tickets(sim, ship)
    assert ship.fuel_kg < _landing_kg(ship, land), "...but the landing is not"
    assert (_hop_min(sim, ship) or math.inf) > ship.fuel_kg

    monkeypatch.setattr(minor, "SMALL_BODIES", False)
    v = sim._orbit_strand_state(ship)  # (RED pre-slice: AttributeError)
    assert v["can_skim"] is False
    assert v["stranded"] is True, "the closed gate leaves no program"

    monkeypatch.setattr(minor, "SMALL_BODIES", True)
    v2 = sim._orbit_strand_state(ship)
    assert v2["can_skim"] is True
    assert v2["stranded"] is False, "the open gate IS the program"


# ---------------- (g) the episode: once, deadline, recovery -----------------


def test_pin_g_ship_stranded_emits_once_deadline_and_recovers() -> None:
    """(g) §21.5: the scan opens the episode with SHIP_STRANDED exactly
    ONCE (deadline = stranded_tick + STRAND_GRACE_TICKS), the recovery
    (refine) resets the counter honestly, and a re-strand opens a NEW
    episode with a shifted deadline."""
    sim = _legacy_sim()
    ship = _spawn(sim, "G-1", "sol-p1")
    ship.state = "ORBITING"
    ship.set_tanks(STRAND_FUEL_KG)
    sim.tick = 2_000
    sim.drain_events()

    sim._check_fleet_mortality()
    ev = _of(sim.drain_events(), "SHIP_STRANDED")
    assert ev, "the mortality scan must open the stranded episode"  # RED: no event
    assert len(ev) == 1, "the episode event fires exactly once"
    e = ev[0]
    assert set(e) == {
        "event", "tick", "ship_id", "planet_id", "fuel_kg",
        "hop_min_kg", "landing_kg", "refine_ready_kg", "deadline_tick",
    }
    assert e["ship_id"] == ship.id and e["planet_id"] == "sol-p1"
    grace = int(5.0 * TICKS_PER_YEAR)
    assert ship.stranded_tick == 2_000
    assert e["deadline_tick"] == 2_000 + grace
    assert e["fuel_kg"] == pytest.approx(STRAND_FUEL_KG, abs=1.0)

    # once-only: further scans stay silent while the episode continues
    for _ in range(3):
        sim.tick += DECIDE_EVERY_TICKS
        sim._check_fleet_mortality()
    assert not _of(sim.drain_events(), "SHIP_STRANDED")

    # the viewer sees the deadline (§21.4: to_view gains the block)
    view = ship.to_view(sim.tick, sim)
    assert set(view["stranded"]) == {
        "since_tick", "deadline_tick", "years_left",
        "landing_kg", "hop_min_kg", "refine_ready_kg",
    }
    assert view["stranded"]["since_tick"] == 2_000
    assert view["stranded"]["deadline_tick"] == 2_000 + grace
    assert view["stranded"]["years_left"] == pytest.approx(5.0, abs=0.05)

    # the recovery: ISRU closes the return program -> the scan RESETS
    ship.hold_kg = 200_000.0
    for _ in range(60):
        planet = sim._ship_planet(ship)
        ue, thrust, stages = ship.surface_burn_params()
        m = ship.dry_kg + ship.hold_kg
        land_now = surface_burn_ticket(
            m, low_orbit_speed_ms(planet), thrust,
            surface_gravity_ms2(planet), ue, stages, phase="landing",
        )
        assert land_now is not None
        if ship.fuel_kg + 1e-9 >= land_now[1] * (1.0 + ship.tank_leak_frac):
            break
        sim.tick += TICKS_PER_YEAR  # one open window of bus time
        assert sim.refine(ship.id) is True
    else:
        pytest.fail("the recovery never closed the return program")
    sim._check_fleet_mortality()
    assert ship.stranded_tick is None, "the honest reset (refine recovered the craft)"
    assert not _of(sim.drain_events(), "SHIP_STRANDED")

    # the re-strand: a NEW episode, a fresh event, a shifted deadline
    ship.hold_kg = 0.0
    ship.set_tanks(STRAND_FUEL_KG)
    sim.tick += 100_000
    sim._check_fleet_mortality()
    ev2 = _of(sim.drain_events(), "SHIP_STRANDED")
    assert len(ev2) == 1, "the second episode emits exactly once more"
    assert ship.stranded_tick == sim.tick
    assert ev2[0]["deadline_tick"] == sim.tick + grace


# ---------------- (h) the terminal death after the grace -------------------


def test_pin_h_five_years_of_continuous_strand_lose_the_ship() -> None:
    """(h) §21.5: 5 years of continuous strand -> SHIP_LOST
    cause="stranded_in_orbit", the deaths registry entry with the SAME keys
    as the bus_wear entry, and the removal is irreversible (I-2)."""
    # the registered class-B boundary: one owner number, derived not typed
    assert simmod.STRAND_GRACE_TICKS == int(5.0 * TICKS_PER_YEAR)  # RED: AttributeError
    grace = simmod.STRAND_GRACE_TICKS

    sim = _legacy_sim()
    ship = _spawn(sim, "T-1", "sol-p1")
    ship.state = "ORBITING"
    ship.set_tanks(STRAND_FUEL_KG)
    sim.tick = 1_000
    sim.drain_events()
    sim._check_fleet_mortality()
    assert ship.stranded_tick == 1_000  # the episode is open

    # a co-resident bus_wear ship keeps its OWN death in the same scan
    w = sim.spawn_ship("W-1", "sol", "sol-p1", is_bot=False)
    w.bus_wear = 1.0
    sim.drain_events()

    # one tick short of the deadline: alive, episode intact
    sim.tick = 1_000 + grace - 1
    sim._check_fleet_mortality()
    ev = sim.drain_events()
    assert not [e for e in _of(ev, "SHIP_LOST") if e.get("ship_id") == ship.id]
    assert ship.id in sim.ships and ship.stranded_tick == 1_000
    assert _of(ev, "SHIP_LOST") and _of(ev, "SHIP_LOST")[0]["ship_id"] == w.id

    # the boundary itself: the grace elapsed -> the terminal death
    sim.tick = 1_000 + grace
    sim._check_fleet_mortality()
    lost = [e for e in _of(sim.drain_events(), "SHIP_LOST") if e.get("ship_id") == ship.id]
    assert lost, "the grace elapsed: the derelict must die"  # RED: no event
    e = lost[0]
    assert e["cause"] == "stranded_in_orbit"
    assert set(e) == {
        "event", "tick", "ship_id", "cause", "state", "gen", "hops",
        "stars", "children", "engine_hours", "stranded_for_years",
    }, "the bus_wear fields plus the additive stranded_for_years"
    assert e["state"] == "ORBITING"
    assert e["stranded_for_years"] == pytest.approx(5.0, abs=0.05)
    d = sim.deaths[ship.id]
    assert set(d) == {"tick", "cause", "state", "star_id", "planet_id", "gen"}, (
        "the SAME keys as the bus_wear entry -- nothing new"
    )
    assert d["cause"] == "stranded_in_orbit"
    assert d["planet_id"] == "sol-p1" and d["state"] == "ORBITING"
    assert d["tick"] == 1_000 + grace
    # irreversible (I-2): no resurrection, no second death
    assert ship.id not in sim.ships
    sim._check_fleet_mortality()
    sim._check_fleet_mortality()
    assert not [
        e for e in _of(sim.drain_events(), "SHIP_LOST") if e.get("ship_id") == ship.id
    ]


# ---------------- (i) uniform byte-identity on the legal path --------------


def test_pin_i_legal_recall_is_byte_identical_legacy() -> None:
    """(i) §21.5: a legally covered recall (post fuel >= the return ticket)
    produces the EXACT legacy event sequence and telemetry -- the gate is
    silent, no new observation/to_view keys appear.

    N52 (V-19, dated re-pin): the byte-identity this pin guards is the
    SCHEMA -- the event sequence, the field set, the absence of every
    additive key on the legal path. The NUMBERS are the fly book's own
    (canon 23.1: the climb prices the REAL ignition stack -- the same
    call recall itself makes), mirrored here argument-for-argument; the
    pre-V-19 load-form numbers were the tank-independent corner the
    executed climb no longer flies."""
    sim = _legacy_sim()
    ship = _spawn(sim, "I-1", "sol-p1")
    # N52 (V-19 reconciliation, dated): the night-51 engines=8 label was
    # a NO-OP here (module_s is the flat book thrust_n reads; the scene
    # measured convergent at the seed 2-module cluster -- the fly climb
    # 172.8 t + the 120 t post pool on the 294.6 kt program tank) and is
    # deleted; the cap-growth line was unused headroom (the program sits
    # far under the seed cap) and is deleted with it. The plain seed
    # craft IS the honest scene on this world.
    ship.state = "LANDED"
    asc, land = _tickets(sim, ship)
    post = 120_000.0
    assert post >= _landing_kg(ship, land), "scene guard: the return is covered"
    _staged_h = _honest_staged(sim, ship, asc, post)
    assert _staged_h is not None, "scene guard: the honest program exists"
    ship.set_tanks(_staged_h)
    sim.drain_events()
    # the ignition state BEFORE the gate mutates anything -- the same
    # basis recall's own uniform branch prices from
    planet_i = sim._ship_planet(ship)
    m0_ign = ship.dry_kg + ship.hold_kg + ship.fuel_kg
    ue_i, thrust_i, stages_i = ship.surface_burn_params()
    tk_i = surface_burn_ticket_ignition(
        m0_ign, low_orbit_speed_ms(planet_i), thrust_i,
        surface_gravity_ms2(planet_i), ue_i, stages_i, phase="ascent",
    )
    assert tk_i is not None, "scene guard: the fly climb admits this stack"
    fly_dv, fly_pool = tk_i
    fly_leak = ship.tank_leak_frac * fly_pool

    assert sim.recall(ship.id) is True
    ev = sim.drain_events()
    assert [e["event"] for e in ev] == ["ASCENT_BURN", "SHIP_ORBITING"], (
        "the exact legacy event sequence -- nothing added on the legal path"
    )
    assert ev[0] == {
        "event": "ASCENT_BURN",
        "tick": sim.tick,
        "ship_id": "I-1",
        "dv_kms": round(fly_dv / 1000.0, 2),
        "fuel_spent_kg": round(fly_pool, 1),
        "leaked_kg": round(fly_leak, 1),
    }
    assert ev[1] == {
        "event": "SHIP_ORBITING",
        "tick": sim.tick,
        "ship_id": "I-1",
        "planet_id": "sol-p1",
    }
    assert ship.fuel_kg == pytest.approx(post)
    # the additive keys are ABSENT outside their episodes (byte-identity)
    obs = sim._bot_observation(ship)
    assert "launch_plan" not in obs["ship"], "launch_plan is LANDED-only"
    assert "stranded" not in obs["ship"]
    view = ship.to_view(sim.tick, sim)
    assert "stranded" not in view
    # the gate stays silent on the healthy craft
    sim._check_fleet_mortality()
    assert sim.drain_events() == []
    assert ship.stranded_tick is None
    v = sim._orbit_strand_state(ship)  # (RED pre-slice: AttributeError)
    assert v["stranded"] is False and v["can_land"] is True


# ---------------- (j) 3-R: the episode marker rides the pickle ---------------


def test_pin_j_stranded_tick_survives_pickle_and_pre_slice_reads_none() -> None:
    """(j) §21.5: `stranded_tick` survives the pickle round trip, and a
    PRE-SLICE pickle (no instance key -- no craft was ever in a strand)
    reads the class default None: no migration, no invented date."""
    sim = _legacy_sim()
    ship = _spawn(sim, "J-1", "sol-p1")
    assert ship.stranded_tick is None  # the fresh default (RED: AttributeError)

    ship.stranded_tick = 123_456
    restored = pickle.loads(pickle.dumps(sim))
    assert restored.ships["J-1"].stranded_tick == 123_456, (
        "the open-episode marker rides the save"
    )
    # the pre-slice byte shape: an old archive carries NO instance key
    ship.__dict__.pop("stranded_tick", None)
    again = pickle.loads(pickle.dumps(sim))
    assert again.ships["J-1"].stranded_tick is None, (
        "the lazy class default answers -- no invented episode"
    )


# ---------------- (k) launch_plan: the gate's own verdict -------------------


def test_pin_k_launch_plan_is_the_gates_own_verdict(real_env) -> None:
    """(k) §21.5: the LANDED observation's launch_plan block carries the
    (a)-(c) stagings with would_strand EXACTLY agreeing with the predicate
    on the same hypothetical post-ascent tank (one truth).

    N52 (V-19, dated re-pin): the plan's numbers are the fly book's own
    -- the climb priced from the REAL ignition stack (the tank the craft
    actually holds), the verdict called on the POST-ASCENT state --
    mirrored here argument-for-argument (the kernel's _launch_plan_block
    basis). The pre-V-19 identities were the load-form corners the plan
    no longer prices. The staging tanks grow through the honest fixed
    points: _honest_staged (the self-consistent program tank), the F4
    reserve for the return leg (the minimal post tank covering its own
    descent), and the hop row's own contraction (the dep's m0
    sensitivity is the mass-ratio (1-exp(-dv/ue)) < 1, so the cover
    loop converges geometrically)."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "K-1", "sol-earth")
    # the stagings' program tanks grow past the seed cap -- the same
    # design-growth headroom the (c)/(e) pins use. N52 (V-19, dated):
    # the (c) hop-mission program DIVERGED at the seed 2-module thrust
    # (the fly cover of a 493 t start tank is 318 t, the iteration walks
    # the TWR bar to None at m0 1.44 Mt) -- the cluster grows through
    # BOTH faces (engines AND module_s, the flat book thrust_n reads;
    # the night-51 label-only growth was a no-op).
    ship.fuel_cap_kg = 2_000_000.0
    ship.engines = 8
    ship.module_s = [0.0] * 8
    ship.state = "LANDED"
    asc, _land = _tickets(sim, ship)
    hop = _hop_min(sim, ship)
    assert hop is not None
    planet_k = sim._ship_planet(ship)
    v_orb_k = low_orbit_speed_ms(planet_k)
    g_k = surface_gravity_ms2(planet_k)
    ue_k, thrust_k, stages_k = ship.surface_burn_params()

    def _launch_plan(fuel: float) -> dict:
        ship.set_tanks(fuel)
        obs = sim._bot_observation(ship)
        return obs["ship"]["launch_plan"]  # (RED pre-slice: KeyError)

    def _plan_mirror(fuel: float) -> dict:
        """The kernel's own plan basis, hand-mirrored: the fly cover from
        the CURRENT tank, the verdict from the post-ascent state (the
        same _orbit_strand_state call _launch_plan_block makes)."""
        ship.set_tanks(fuel)
        tk_m = surface_burn_ticket_ignition(
            ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb_k, thrust_k,
            g_k, ue_k, stages_k, phase="ascent",
        )
        assert tk_m is not None, "scene guard: the fly climb admits the tank"
        cover_m = tk_m[1] * (1.0 + ship.tank_leak_frac)
        post_m = ship.fuel_kg - cover_m
        verdict_m = sim._orbit_strand_state(
            ship, fuel_kg=post_m, bus_fuel_kg=post_m
        )
        return {"cover": cover_m, "post": post_m, "verdict": verdict_m}

    # the (a) staging: the climb covered, NO return program, no mission
    fuel_a = _honest_staged(sim, ship, asc, 10_000.0)
    assert fuel_a is not None, "scene guard: the honest program exists"
    lp_a = _launch_plan(fuel_a)
    mir_a = _plan_mirror(fuel_a)
    v_a = mir_a["verdict"]
    assert set(lp_a) == {
        "ascent_fuel_kg", "return_fuel_kg", "hop_min_fuel_kg",
        "would_strand", "note",
    }
    assert lp_a["ascent_fuel_kg"] == pytest.approx(mir_a["cover"], abs=0.5), (
        "the plan's climb quote is the fly cover of the tank it holds"
    )
    assert v_a["landing_kg"] is not None, (
        "scene guard: the post state still PRICES the return (the cover is "
        "the fuel question, not the program)"
    )
    assert lp_a["return_fuel_kg"] == pytest.approx(v_a["landing_kg"], abs=0.5)
    assert lp_a["hop_min_fuel_kg"] == pytest.approx(
        v_a["hop_min_kg"], abs=0.1
    )
    assert lp_a["would_strand"] is True
    assert isinstance(lp_a["note"], str) and lp_a["note"]
    # one truth: the predicate on the same post-ascent tank agrees
    assert v_a["stranded"] is True
    assert lp_a["would_strand"] is v_a["stranded"]

    # the (b) staging: the return program covers -- the post tank must
    # cover the FLY landing from the POST state (F4: the minimal tank
    # covering its own descent + leak; x1.08 keeps the honest margin)
    post_b = reserve_surface_kg(
        ship.dry_kg + ship.hold_kg, v_orb_k, thrust_k, g_k, ue_k,
        stages_k, ship.tank_leak_frac, phase="landing",
    )
    assert math.isfinite(post_b), "scene guard: a finite return program"
    fuel_b = _honest_staged(sim, ship, asc, post_b * 1.08)
    assert fuel_b is not None, "scene guard: the honest program exists"
    lp_b = _launch_plan(fuel_b)
    mir_b = _plan_mirror(fuel_b)
    v_b = mir_b["verdict"]
    assert lp_b["would_strand"] is False
    assert v_b["stranded"] is False
    assert lp_b["would_strand"] is v_b["stranded"]

    # the (c) staging: the hop mission covers -- the row's own full need
    # (dep + the target's landing reserve, leak- and drift-scaled) priced
    # from the tank it departs; the monotone contraction re-prices until
    # the cover is self-consistent
    post_c = hop * 1.03
    fuel_c = mir_c = v_c = None
    for _ in range(80):
        fuel_c = _honest_staged(sim, ship, asc, post_c)
        assert fuel_c is not None, "scene guard: the honest program exists"
        mir_c = _plan_mirror(fuel_c)
        v_c = mir_c["verdict"]
        need_c = v_c["hop_min_kg"]
        assert need_c is not None and math.isfinite(need_c)
        new_c = need_c * 1.03
        if abs(new_c - post_c) < 1.0:
            break
        post_c = new_c
    lp_c = _launch_plan(fuel_c)
    assert lp_c["would_strand"] is False
    assert v_c["stranded"] is False
    assert v_c["can_hop"] is True, "scene guard: the hop mission really covers"
    assert lp_c["would_strand"] is v_c["stranded"]


# ---------------- (l) the my_bot mirrors -----------------------------------


def test_pin_l1_recall_ready_refuses_the_doomed_ascent(real_env) -> None:
    """(l) §21.5: `_recall_ready` must not propose a would-strand recall --
    the launch_plan's return_fuel_kg is the honest leg floor, closing the
    MIN_FUEL_KG hole of night 33 (a fresh bot with no cached menu quotes
    falls back to the 70 t constant and would lift into the dead orbit)."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "L-1", "sol-earth")
    ship.state = "LANDED"
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    assert not bot.targets, "scene guard: no cached quotes -> the fallback leg"
    o0 = bot._norm(sim._bot_observation(ship))
    mirror_asc = bot._ascent_with_cargo_kg(o0, 0.0)
    assert mirror_asc is not None
    # the night-33 hole staging: the tank covers the mirror ascent + the
    # MIN_FUEL_KG fallback -- but no honest program exists
    ship.set_tanks(mirror_asc + MIN_FUEL_KG + 1_000.0)
    asc, land = _tickets(sim, ship)
    hop = _hop_min(sim, ship)
    assert ship.fuel_kg - asc[1] < _landing_kg(ship, land), "no return program"
    assert hop is not None and ship.fuel_kg - asc[1] < hop, "no mission either"
    o = bot._norm(sim._bot_observation(ship))
    assert bot._recall_ready(o) is None, (  # RED: the pre-slice gate proposes
        "the mission gate must refuse the ascent the kernel would strand"
    )
    assert bot._validate({"type": "recall"}, o) is None, (  # RED: pre-slice passes
        "the validator must eat the doomed recall silently"
    )


def test_pin_l2_when_orbiting_stays_silent_in_a_true_strand() -> None:
    """(l) §21.5: in a TRUE strand (nothing legal) `_when_orbiting` returns
    None -- no spam; the observation's `stranded` block is what it reads.
    The rescue branches still run FIRST when they are real: a hold that
    CAN close the gap still gets the refine rescue."""
    sim = _legacy_sim()
    ship = _spawn(sim, "O-1", "sol-p1")
    ship.state = "ORBITING"
    ship.set_tanks(STRAND_FUEL_KG)
    sim.tick = 4_000
    sim.drain_events()
    sim._check_fleet_mortality()
    raw = sim._bot_observation(ship)
    block = raw["ship"]["stranded"]  # (RED pre-slice: KeyError)
    # the house style (the clock/isru precedent): the block carries a
    # self-descriptive note for promptless pilots (the AI prompt is NOT
    # touched this cycle, per the owner's directive).
    assert set(block) == {
        "since_tick", "deadline_tick", "years_left",
        "landing_kg", "hop_min_kg", "refine_ready_kg", "note",
    }
    assert block["since_tick"] == ship.stranded_tick == 4_000
    assert block["deadline_tick"] == 4_000 + int(5.0 * TICKS_PER_YEAR)
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    o = bot._norm(raw)
    assert bot._when_orbiting(o) is None, (  # nothing is legal: no proposals
        "a truly stranded craft must not spam doomed proposals"
    )
    # the rescue branch runs FIRST when it is real: the hold can close the gap
    ship.hold_kg = 200_000.0
    o2 = bot._norm(sim._bot_observation(ship))
    act = bot._when_orbiting(o2)
    assert isinstance(act, dict) and act["type"] == "refine" and act["kg"] > 0.0, (
        "the ISRU rescue must keep running before any strand silence"
    )


def test_pin_l3_ascent_would_strand_registers_as_fuel_mobilization(real_env) -> None:
    """(l) §21.5: `ascent_would_strand` joins FAILURES and registers as a
    FUEL mobilization (fuel_blocked + the margin bump like not_enough_fuel):
    the pilot digs/synthesizes its way out, it does not retry the doomed
    ascent."""
    sim = SimState.create(LEGACY_SEED)
    ship = _spawn(sim, "F-1", "sol-earth")
    ship.state = "LANDED"
    bot = Bot(ship_id=ship.id, intel=sim._intel, rng=None, genome=None)
    # the bot-side mechanics, staged through the one-shot feedback channel
    ship.last_result = "ascent_would_strand"
    bot.last_action = {"type": "recall"}
    raw = sim._bot_observation(ship)  # consumes last_result into the payload
    assert raw["last_result"] == "ascent_would_strand"
    fail = bot._failure(raw)
    assert fail == "ascent_would_strand", (  # RED: not in FAILURES pre-slice
        "the mirror must recognize the kernel's new refusal code"
    )
    margin0 = bot.margin
    bot._register_failure(fail, raw)
    assert bot.fuel_blocked is True, "the fuel-mobilization class, like not_enough_fuel"
    assert bot.margin == pytest.approx(min(1.6, margin0 + 0.1))
    # end-to-end: the kernel's own refusal delivers the same code
    asc, _land = _tickets(sim, ship)
    ship.set_tanks(_ascent_kg(ship, asc) + 10_000.0)
    assert sim.recall(ship.id) is False
    raw2 = sim._bot_observation(ship)
    assert raw2["last_result"] == "ascent_would_strand"
    assert bot._failure(raw2) == "ascent_would_strand"


# ---------------- (m) purity and determinism --------------------------------


def test_pin_m_predicate_is_pure_and_the_episode_is_deterministic() -> None:
    """(m) §21.5: the predicate is pure (no events, no debits, idempotent)
    and two identical scenes produce identical verdicts and identical
    one-shot emissions."""
    def _scene() -> tuple[SimState, simmod.Ship]:
        s = _legacy_sim()
        sh = _spawn(s, "M-1", "sol-p1")
        sh.state = "ORBITING"
        sh.set_tanks(STRAND_FUEL_KG)
        s.tick = 3_000
        return s, sh

    sim1, ship1 = _scene()
    sim2, ship2 = _scene()
    fuel0 = ship1.fuel_kg
    v1 = sim1._orbit_strand_state(ship1)  # (RED pre-slice: AttributeError)
    assert sim1.drain_events() == [], "a pure predicate emits nothing"
    assert ship1.fuel_kg == fuel0, "...and debits nothing"
    assert sim1._orbit_strand_state(ship1) == v1, "idempotent on the same state"
    v2 = sim2._orbit_strand_state(ship2)
    assert v1 == v2, "two identical scenes, one verdict"

    sim1._check_fleet_mortality()
    sim2._check_fleet_mortality()
    ev1 = sim1.drain_events()
    ev2 = sim2.drain_events()
    assert ev1 == ev2, "the emission stream is deterministic"
    assert len(_of(ev1, "SHIP_STRANDED")) == 1, "exactly one episode event"


# ---------------- (n) the anchors: legacy scenes never strand ---------------


def test_pin_n_legacy_anchor_scenes_never_strand() -> None:
    """(n) §21.5 (witness/golden guard): the battery's canonical scenes are
    NEVER in a strand, the gate stays silent, the additive keys stay
    absent -- and the scan's non-ORBITING branch resets the marker."""
    sim = _legacy_sim()
    ship = _spawn(sim, "N-1", "sol-p1")  # the fresh anchor: ORBITING, full tank
    v = sim._orbit_strand_state(ship)  # (RED pre-slice: AttributeError)
    assert v["stranded"] is False and v["can_land"] is True
    sim._check_fleet_mortality()
    assert sim.drain_events() == []
    obs = sim._bot_observation(ship)
    assert "stranded" not in obs["ship"] and "launch_plan" not in obs["ship"]
    assert "stranded" not in ship.to_view(sim.tick, sim)

    # the rich-tank anchor: a topped-off craft has every program
    ship.set_tanks(ship.fuel_cap_kg)
    v2 = sim._orbit_strand_state(ship)
    assert v2["stranded"] is False
    sim._check_fleet_mortality()
    assert not [
        e for e in sim.drain_events() if e["event"] in ("SHIP_STRANDED", "SHIP_LOST")
    ]
    assert ship.id in sim.ships and ship.stranded_tick is None

    # the scan's state branch: leaving orbit (a landing/departure) resets
    # the episode marker honestly; a return to the strand opens a NEW one
    ship.set_tanks(STRAND_FUEL_KG)
    sim.tick = 5_000
    sim._check_fleet_mortality()
    assert ship.stranded_tick == 5_000
    assert _of(sim.drain_events(), "SHIP_STRANDED"), "the episode opened"
    ship.state = "LANDED"  # the craft works the surface: not in a strand
    sim.tick += DECIDE_EVERY_TICKS
    sim._check_fleet_mortality()
    assert ship.stranded_tick is None, "the non-ORBITING branch resets"
    assert not _of(sim.drain_events(), "SHIP_STRANDED")
    ship.state = "ORBITING"  # back in the dead orbit: a NEW episode opens
    sim.tick += DECIDE_EVERY_TICKS
    sim._check_fleet_mortality()
    ev = _of(sim.drain_events(), "SHIP_STRANDED")
    assert len(ev) == 1 and ship.stranded_tick == sim.tick
    assert ev[0]["deadline_tick"] == sim.tick + int(5.0 * TICKS_PER_YEAR)
