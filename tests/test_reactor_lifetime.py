"""PHASE 3-R (TZ-SIM-DEEPENING §13, 2026-12-15): the reactor block RESOURCE.

Closes the 3-E class-B simplification "the block lifetime is not modeled":

- the SP-100-class block carries a rated operating resource (10 years of FULL
  load; AIAA 1991-3588: "full rated power over a period of ten years",
  "over 90% of initial power after 13 years in space") and each ALIVE block
  accrues OPERATING hours -- an electric burn banks the same real seconds the
  engines bank, a successful chain action banks the elapsed the chain budget
  paced with (one energy bookkeeping, no second clock);
- the aged block delivers a DEGRADED share of its 100 kWe (1.0 below 50% of
  the resource, linear to 0.90 at 150%, saturates) and a block past 1.5x the
  resource is DEAD hardware: 0 W, the craft honestly loses the power (the
  chain paces slower, the burn theta deepens) but does NOT die;
- legacy craft and pre-3-R pickles read zeros -- the exact 3-E numbers, the
  witness stream byte-identical; refit restores the DRIVE, never the reactor.
"""

from __future__ import annotations

import pickle
import sys
from itertools import pairwise

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering.production import chain_power_w
from vnp_sim.universe.propulsion import (
    ENGINE_FAIL_FRACTION,
    REACTOR_FAIL_FRACTION,
    REACTOR_LOSS_MAX,
    REACTOR_RATED_S,
    reactor_alive_blocks,
    reactor_bank_chain,
    reactor_bank_seconds,
    reactor_power_factor,
    reactor_supply_w,
)
from vnp_sim.universe.sim import Ship, SimState

# The Э8 file's seed: eps-eri-p1 sits at 3.673 AU around L=0.34 -- the DIM
# station (flux 34.3 W/m2) where the honest power deficit lives.
SEED = 20261212
ION = "electric-ion"
NTP = "nuclear-thermal"
DIM = 34.3  # the eps-eri class station (W/m2)

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    sim = SimState.create(SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def _ion_genome(engines: int, reactor_blocks: int = 0) -> object:
    from vnp_sim.universe.genome import Genome

    return Genome(
        engine_name=ION,
        stages=1,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=engines,
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )


def _chem_genome(reactor_blocks: int = 0) -> object:
    from vnp_sim.universe.genome import Genome

    return Genome(
        engine_name=NTP,
        stages=1,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )


def _ship(sim: SimState, sid: str, genome) -> Ship:
    sim.spawn_ship(sid, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[sid]
    ship.fuel_kg = ship.fuel_cap_kg
    return ship


# --- the constants: the SP-100 design goal -------------------------------------


def test_reactor_lifetime_constants():
    # ten years of FULL-LOAD operation on the sim's own calendar
    # (core/si.py YEAR_DAYS = 365): 10 x 365 x 86400 s = 87,600 h.
    assert REACTOR_RATED_S == 315_360_000.0
    assert REACTOR_RATED_S == 10 * 365 * 86_400.0
    assert REACTOR_RATED_S / 3600.0 == pytest.approx(87_600.0)
    # thermoelectric fade band: -10% of the electric output at 150%
    assert REACTOR_LOSS_MAX == 0.10
    # the hard end of life: the same threshold class as the drive's
    assert REACTOR_FAIL_FRACTION == 1.5 == ENGINE_FAIL_FRACTION


def test_power_factor_shape_and_the_13_year_anchor():
    R = REACTOR_RATED_S
    # fresh and half-spent: exact
    assert reactor_power_factor(0.0) == 1.0
    assert reactor_power_factor(0.5 * R) == 1.0
    # linear in between: -0.10 per full resource past the half
    assert reactor_power_factor(1.0 * R) == pytest.approx(0.95)
    # THE ANCHOR: 13 years of full load = 1.3x the resource -> 0.92, i.e.
    # "over 90% of initial power after 13 years in space" holds honestly
    f13 = reactor_power_factor(1.3 * R)
    assert f13 == pytest.approx(0.92)
    assert f13 >= 0.90
    # the saturation at 150% -- and beyond it the fade stops
    assert reactor_power_factor(1.5 * R) == pytest.approx(1.0 - REACTOR_LOSS_MAX)
    assert reactor_power_factor(2.0 * R) == pytest.approx(1.0 - REACTOR_LOSS_MAX)
    # monotone non-increasing
    xs = [i / 20.0 * 2.0 for i in range(41)]
    fs = [reactor_power_factor(x * R) for x in xs]
    assert all(b <= a + 1e-12 for a, b in pairwise(fs))


# --- the fresh/legacy identity: the 3-E numbers are bit-identical ---------------


def test_fresh_ship_ledger_and_supply_bit_identical_3e():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    assert ship.reactor_s == [0.0, 0.0]
    assert ship.reactor_alive == 2
    assert ship.reactor_hours == 0.0
    # fresh blocks read factor 1.0: the exact 3-E sum (integer-valued floats)
    assert reactor_supply_w(ship) == 200_000.0
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW, Genome

    g0 = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.7, engines=2, reactor_blocks=0,
        traits=dict(TRAITS),
    )
    blockless = _ship(sim, "I-0", g0)
    # chain_power_w on the dim station: farm + the fresh reactor, bit-identical
    assert chain_power_w(ship, DIM) == pytest.approx(
        chain_power_w(blockless, DIM) + 2 * REACTOR_BLOCK_KW * 1000.0
    )


def test_legacy_pickle_reads_zeros_and_supply_unchanged():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    # a pre-3-R save predates the ledger attributes: strip them and the ship
    # reads PRISTINE zeros (no invented age) with the exact 3-E supply.
    del ship.__dict__["reactor_s"]
    del ship.__dict__["reactor_announced"]
    assert reactor_supply_w(ship) == 200_000.0
    assert reactor_alive_blocks(ship) == 2
    assert ship.reactor_hours == 0.0
    # the first bank normalizes the ledger honestly
    assert reactor_bank_seconds(ship, 3600.0) == []
    assert ship.reactor_s == [3600.0, 3600.0]


# --- the operating-hours banks ---------------------------------------------------


def test_electric_burn_banks_the_real_seconds():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    dv, fuel = 2_000.0, 1_000.0
    t = ship.burn_time_s(dv, fuel)
    assert t > 0.0
    # every ALIVE block banked the SAME real seconds the engines banked
    assert ship.reactor_s == [pytest.approx(t), pytest.approx(t)]
    assert ship.reactor_hours == pytest.approx(t / 3600.0)


def test_non_electric_burn_banks_nothing():
    sim = _sim()
    ship = _ship(sim, "N-1", _chem_genome(reactor_blocks=1))
    assert ship.engine.power_kw == 0.0
    ship.burn_time_s(2_000.0, 1_000.0)
    # the reactor is hardware of the BUS, not of the drive: a chem burn
    # draws no electric demand and banks nothing
    assert ship.reactor_s == [0.0]
    assert ship.reactor_hours == 0.0


def test_throttled_burn_banks_the_1_over_theta_seconds():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    dv, fuel = 2_000.0, 1_000.0
    t_full = ship.burn_time_s(dv, fuel)
    ship.reactor_s = [0.0, 0.0]
    # the 3-T booking: the caller passes the REDUCED thrust (F x theta) --
    # the real duration stretches to t_nominal/theta and the reactor banks
    # the same stretched seconds (a weak burn works the block LONGER).
    theta = 0.5
    t_throttled = ship.burn_time_s(dv, fuel, thrust_n=ship.thrust_n * theta)
    assert t_throttled == pytest.approx(t_full / theta)
    assert ship.reactor_s[0] == pytest.approx(t_throttled)


def test_dead_block_stays_frozen():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.reactor_s = [REACTOR_FAIL_FRACTION * REACTOR_RATED_S, 0.0]
    crossed = reactor_bank_seconds(ship, 3600.0)
    # the dead block does not operate; the survivor banks the full period
    assert crossed == []
    assert ship.reactor_s[0] == pytest.approx(REACTOR_FAIL_FRACTION * REACTOR_RATED_S)
    assert ship.reactor_s[1] == pytest.approx(3600.0)


def test_chain_work_banks_the_budget_elapsed():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS

    # first action: ONE decision period of accumulation (what chain_budget
    # paces with) -- the same seconds hit the reactor
    assert reactor_bank_chain(ship, 600) == []
    assert ship.reactor_s == [
        pytest.approx(DECIDE_EVERY_TICKS * TICK_SECONDS),
        pytest.approx(DECIDE_EVERY_TICKS * TICK_SECONDS),
    ]
    # the next action after 60 more ticks banks the elapsed again
    assert reactor_bank_chain(ship, 660) == []
    assert ship.reactor_s[0] == pytest.approx(2 * DECIDE_EVERY_TICKS * TICK_SECONDS)
    # a blockless craft banks nothing at all
    from vnp_sim.universe.genome import Genome

    g0 = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.7, engines=2, reactor_blocks=0,
        traits=dict(TRAITS),
    )
    blockless = _ship(sim, "I-0", g0)
    assert reactor_bank_chain(blockless, 600) == []
    assert blockless.reactor_s == []


def test_chain_refusal_stamps_and_banks_nothing(monkeypatch):
    # the chain line is owner-gated (VON_PROD_CHAIN); open it for this pin
    monkeypatch.setattr("vnp_sim.engineering.production.PROD_CHAIN", True)
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.hold_kg = 0.0
    assert not sim.refine_ore("I-1")  # nothing_to_refine
    assert ship.last_result == "nothing_to_refine"
    # no successful stamp: no elapsed bookkeeping, no operating hours
    assert ship.chain_tick == -1
    assert ship.reactor_s == [0.0, 0.0]


# --- the aged supply and the honest consequences ---------------------------------


def test_degraded_block_supply_exact(monkeypatch):
    monkeypatch.setattr("vnp_sim.engineering.production.PROD_CHAIN", True)
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.reactor_s = [0.6 * REACTOR_RATED_S, 0.6 * REACTOR_RATED_S]
    # factor at 60% = 1 - 0.10 x 0.1 = 0.99; each block delivers its share
    f = reactor_power_factor(0.6 * REACTOR_RATED_S)
    assert reactor_supply_w(ship) == pytest.approx(2 * 100_000.0 * f)
    # the SAME single-source supply paces the chain: the farm exactly as a
    # blockless craft sees it, plus the AGED reactor
    from vnp_sim.universe.genome import Genome

    g0 = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.7, engines=2, reactor_blocks=0,
        traits=dict(TRAITS),
    )
    blockless = _ship(sim, "I-0", g0)
    assert chain_power_w(ship, DIM) == pytest.approx(
        chain_power_w(blockless, DIM) + 2 * 100_000.0 * f
    )


def test_dead_block_drops_its_kilowatts_craft_survives():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=1))
    fresh_theta = sim._burn_throttle(ship, None)
    ship.reactor_s = [REACTOR_FAIL_FRACTION * REACTOR_RATED_S + 1.0]
    assert reactor_alive_blocks(ship) == 0
    assert reactor_supply_w(ship) == 0.0
    assert ship.reactor_alive == 0
    # the craft is NOT grounded (the engines are fine) -- it lost POWER
    assert not ship.engine_worn_out
    # the supply honestly falls to the farm-only value of a blockless craft
    from vnp_sim.universe.genome import Genome

    g0 = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=2.0, hold_frac=1.7, engines=2, reactor_blocks=0,
        traits=dict(TRAITS),
    )
    blockless = _ship(sim, "I-0", g0)
    assert chain_power_w(ship, DIM) == pytest.approx(chain_power_w(blockless, DIM))
    # the burn gate answers with a deeper throttle (or a refusal at 0):
    # the same single-source supply, now farm-only, over the same demand
    aged_theta = sim._burn_throttle(ship, None)
    assert aged_theta <= fresh_theta
    assert aged_theta == pytest.approx(
        chain_power_w(blockless, sim._chain_flux(ship))
        / ship.electric_burn_demand_w(None)
    )


def test_reactor_block_failed_event_emitted_once():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.reactor_s[0] = REACTOR_FAIL_FRACTION * REACTOR_RATED_S + 1.0
    sim._announce_module_failures(ship)
    sim._announce_module_failures(ship)  # a repeated check must not re-announce
    evs = [e for e in sim.drain_events() if e.get("event") == "REACTOR_BLOCK_FAILED"]
    assert len(evs) == 1
    assert evs[0]["block_idx"] == 0
    assert evs[0]["hours"] == pytest.approx(
        (REACTOR_FAIL_FRACTION * REACTOR_RATED_S + 1.0) / 3600.0, rel=1e-6
    )
    assert evs[0]["alive_left"] == 1
    assert evs[0]["supply_kw"] == pytest.approx(100.0)  # the survivor's share


def test_blockless_craft_publishes_no_reactor_events_or_fields():
    sim = _sim()
    ship = _ship(sim, "N-1", _chem_genome(reactor_blocks=0))
    sim._announce_module_failures(ship)
    assert [e for e in sim.drain_events() if e.get("event") == "REACTOR_BLOCK_FAILED"] == []
    # the additive telemetry keys exist ONLY when the craft books blocks
    card = ship.to_view(0, sim)
    assert "reactor_blocks" not in card
    obs = sim._bot_observation(ship)
    assert "reactor_blocks" not in obs["ship"]


def test_reactor_telemetry_additive_fields():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=3))
    ship.reactor_s = [0.0, 0.5 * REACTOR_RATED_S, 0.9 * REACTOR_RATED_S]
    card = ship.to_view(0, sim)
    assert card["reactor_blocks"] == 3
    assert card["reactor_alive"] == 3
    assert card["reactor_hours"] == pytest.approx(0.9 * REACTOR_RATED_S / 3600.0)
    assert card["reactor_rated_hours"] == pytest.approx(87_600.0)
    assert card["reactor_kw"] == pytest.approx(reactor_supply_w(ship) / 1000.0)
    obs = sim._bot_observation(ship)
    assert obs["ship"]["reactor_blocks"] == 3
    assert obs["ship"]["reactor_hours"] == card["reactor_hours"]


# --- the refit / inheritance / save-load discipline -------------------------------


def test_refit_does_not_reset_the_reactor_ledger():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.reactor_s = [0.7 * REACTOR_RATED_S, 0.2 * REACTOR_RATED_S]
    # make the drive due for overhaul (past the service fraction)
    rated = ship.engine.rated_burn_s
    ship.bank_burn(1.1 * rated)
    ship.hold_kg = sim._refit_cost_kg(ship)
    assert sim.refit_drive(ship.id)
    # the overhauled DRIVE is benched fresh -- the reactor is NOT the drive:
    # the power hardware ages irreparably (the bus_wear pattern)
    assert ship.reactor_s == [pytest.approx(0.7 * REACTOR_RATED_S),
                              pytest.approx(0.2 * REACTOR_RATED_S)]


def test_pickle_round_trip_preserves_the_ledger():
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.reactor_s = [1.0e8, 2.0e8]
    sim._announce_module_failures(ship)  # no crossings yet: empty book
    ship2 = pickle.loads(pickle.dumps(ship))
    assert ship2.reactor_s == [pytest.approx(1.0e8), pytest.approx(2.0e8)]
    assert ship2.reactor_alive == 2
    assert reactor_supply_w(ship2) == pytest.approx(
        100_000.0 * reactor_power_factor(1.0e8)
        + 100_000.0 * reactor_power_factor(2.0e8)
    )


def test_pre_3r_ship_object_loads_honestly():
    # a pre-3-R Ship pickle carries no reactor attributes: build the object
    # the way pickle would (bare __new__ + the old __dict__)
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    legacy = Ship.__new__(Ship)
    legacy.__dict__.update({k: v for k, v in ship.__dict__.items()
                            if k not in ("reactor_s", "reactor_announced")})
    # reads pristine zeros (the honest resume) with the exact 3-E supply
    assert reactor_supply_w(legacy) == 200_000.0
    assert legacy.reactor_hours == 0.0
    assert reactor_alive_blocks(legacy) == 2


# --- the end-to-end observable on the child ----------------------------------------


def test_born_child_starts_with_a_fresh_ledger():
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    # the PROVEN coherent NEP design of test_reactor_power.py (buildable)
    design = {
        "engine": ION, "stages": 2, "dry_kg": 300_000.0, "engines": 2,
        "stage_engines": [ION, NTP], "stage_fuel_frac": [0.85, 0.15],
        "panels_m2": 2000.0, "bus_kw": 700.0, "reactor_blocks": 2,
    }
    built = False
    for _ in range(400):
        ship.hold_kg = 2_000_000.0
        ship.fuel_kg = ship.fuel_cap_kg
        if sim.build_child(ship.id, design=dict(design)):
            built = True
            break
    assert built, "the coherent reactor design must be buildable"
    child = sim.ships["X-1-c1"]
    assert child.genome.reactor_blocks == 2
    # new hardware: zero hours, full output, nothing announced
    assert child.reactor_s == [0.0, 0.0]
    assert child.reactor_hours == 0.0
    assert reactor_supply_w(child) == 200_000.0
    assert child.reactor_alive == 2
    # the child's first electric burn banks its real seconds (3-R live)
    child.fuel_kg = child.fuel_cap_kg
    t = child.burn_time_s(2_000.0, 1_000.0)
    assert child.reactor_s == [pytest.approx(t), pytest.approx(t)]


def test_chain_work_banks_through_the_economy_path(monkeypatch):
    """V-9 fix (session 10, TZ-SIM-DEEPENING section 14): the successful
    chain action banks the SAME elapsed the budget paced with -- through
    the REAL economy path (refine_ore), not only the direct helper.

    The stamp discipline: chain_tick lands AFTER the banking (the budget
    paced with the OLD chain_tick; the bank must read the same one). The
    probe before the fix: chain_tick was stamped first, the bank read
    elapsed 0 and the blocks never aged through any chain work.
    """
    monkeypatch.setattr("vnp_sim.engineering.production.PROD_CHAIN", True)
    sim = _sim()
    ship = _ship(sim, "I-1", _ion_genome(engines=2, reactor_blocks=2))
    ship.state = "LANDED"
    ship.hold_kg = 100_000.0
    assert ship.chain_tick == -1
    assert sim.refine_ore(ship.id) is True
    from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS

    # the first action: ONE decision period, the same one the budget paced
    assert ship.reactor_s == [
        pytest.approx(DECIDE_EVERY_TICKS * TICK_SECONDS),
        pytest.approx(DECIDE_EVERY_TICKS * TICK_SECONDS),
    ]
    assert ship.chain_tick == sim.tick
    # the next action after real elapsed banks the real elapsed
    sim.tick += 120
    ship.hold_kg = 100_000.0
    assert sim.refine_ore(ship.id) is True
    assert ship.reactor_s[0] == pytest.approx(
        (DECIDE_EVERY_TICKS + 120) * TICK_SECONDS
    )
