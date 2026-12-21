"""PHASE 10-3 item 4 (TZ-SIM-DEEPENING §19): the ROVER LINE -- the third
discoverable production process (variant A, program stage 4).

The session-11/12 delegation found the rover fabrication honest but
INVISIBLE to the technological-evolution model: no power pacing, no
proven-practice gate, no registry entry, no plant wear, no window stamp
-- one production work accrued proven practice, another did not. The
slice closes the observability hole with the SAME philosophy as the
recycling (§14) and wafer-line (§15) gates.

The model, pinned here:
- the gate: PROVEN MACHINE-BUILDING PRACTICE -- fleet chain_service_record
  ["fabricate"] >= PROC_CHAIN_MIN (the SAME threshold class, no new
  numbers, the 8/32 family thresholds untouched); the gate covers ONLY
  the fabrication branch -- a hull-spare deployment is NOT production
  work (the factory's practice at the probe's assembly): the birth
  guarantee (owner decision 2026-12-07) preserved word-for-word;
- the energy pacing: the heavy-machinery reference WITHOUT invented
  numbers -- fab_energy_j("drive_module", m_rover) / m_rover; a 6-t
  machine does NOT fit one decision period (~4.3 t of throughput at the
  reference fleet) -- the MULTI-PERIOD build accrues
  rover_build_progress_kg across shifts, the mass book executes
  ATOMICALLY at completion (the 2026-12-08 discipline kept verbatim);
- the window stamp at EVERY accrual (the bay DID work it -- skipping the
  stamp would double-book the window's budget, the V-8b class); the
  PROVEN PRACTICE records at COMPLETION only (a finished rover is the
  operation; partial work is not);
- the plant wear per PROCESSED kg (the same two rates the fabricate
  action pays; the accrued sum equals the one-shot full-rover formula);
- the refusal surfaces: process_not_proven (the failed gate),
  rover_in_build (an accrued machine under construction);
- chain OFF: the whole contour is the legacy one-shot path
  (byte-identical books, no gate, no wear, no record).
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering import production as prod
from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG
from vnp_sim.universe import sim as sim_mod
from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR

SEED = 20261215  # the pinned multi-period regime (period ~4.3 t < the 6-t machine)


@pytest.fixture()
def chain_sim(monkeypatch):
    """The chain ON, one landed-capable craft, the ledger empty."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    sim.spawn_ship("V-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["V-1"]
    ship.rover_slots = 0  # the fabrication branch will run
    ship.set_tanks(ship.fuel_cap_kg)
    return sim, ship


def _prove_fabricate(sim: sim_mod.SimState, n: int) -> None:
    """Fill the ledger directly: the gate reads what the industry did."""
    rec = sim.chain_service_record
    rec["fabricate"] = rec.get("fabricate", 0) + n


def _give_budget(sim: sim_mod.SimState, ticks: int = 60) -> None:
    """Advance one decision period (the accrual windows are tick-paced)."""
    sim.tick += ticks


# ---------------- constants and their honest relations ----------------


def test_constants_and_the_heavy_machinery_anchor() -> None:
    """The formulas fixed BEFORE code (TZ §19 items 1-2): no new numbers."""
    from vnp_sim.engineering.production import (
        PROC_CHAIN_MIN,
        fab_energy_j,
        rover_fab_energy_j,
    )

    assert PROC_CHAIN_MIN == 8  # the 8/32 family thresholds untouched
    assert prod.rover_process_proven({"fabricate": 8}) is True
    assert prod.rover_process_proven({"fabricate": 7}) is False
    assert prod.rover_process_proven({}) is False
    assert prod.rover_process_proven(None) is False
    # the anchor: the heavy-machinery reference over the rover's mass
    assert rover_fab_energy_j() == fab_energy_j("drive_module", DRONE_TOTAL_DRY_KG)
    # the drive_module carries no electronics share: pure machining rate
    assert rover_fab_energy_j() / DRONE_TOTAL_DRY_KG == pytest.approx(1.5e6)
    # the mass book is the legacy loss factor over the drone body
    assert DRONE_TOTAL_DRY_KG * BUILD_LOSS_FACTOR == 7500.0


def test_gate_reads_the_same_ledger_as_the_other_processes() -> None:
    """One fleet ledger, three gates: recycling (refine+smelt+fabricate),
    the wafer line (fabricate), the rover line (fabricate) -- no new
    thresholds anywhere."""
    from vnp_sim.engineering.production import (
        electronics_proven,
        recycling_proven,
    )

    rec = {"refine": 8, "smelt": 8, "fabricate": 8}
    assert recycling_proven(rec) is True
    assert electronics_proven(rec) is True
    assert prod.rover_process_proven(rec) is True
    rec2 = {"refine": 8, "smelt": 8, "fabricate": 7}
    assert recycling_proven(rec2) is False
    assert electronics_proven(rec2) is False
    assert prod.rover_process_proven(rec2) is False


# ---------------- the birth guarantee: the spare branch ----------------


def test_spare_branch_is_not_production_work_birth_guarantee(monkeypatch) -> None:
    """A hull-budget spare deploys with an EMPTY ledger (chain ON): the
    spare is hardware the factory built -- the gate does not apply, the
    owner decision 2026-12-07 (the child lands and works its rover)
    stands word-for-word. No proven practice is recorded for it."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    sim.spawn_ship("V-2", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["V-2"]
    assert ship.rover_slots > 0  # the hull carries a spare
    ship.set_tanks(ship.fuel_cap_kg)
    assert sim.chain_service_record == {}
    slots_before = ship.rover_slots
    assert sim.deploy(ship.id) is True
    assert ship.rover_slots == slots_before - 1  # the spare was consumed
    # the spare deployment recorded NOTHING (not production work)
    assert sim.chain_service_record.get("rover", 0) == 0


# ---------------- the gate and its refusal surfaces ----------------


def test_gate_refuses_before_any_accounting(chain_sim) -> None:
    """No spare + fabricate < 8: process_not_proven BEFORE any accounting
    -- no mass drawn, no wear, no record, no progress, no stamp."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN - 1)
    ship.hold_kg = 20_000.0
    hold_before = ship.hold_kg
    # Night 23 (H2): the ship LANDS (state=LANDED, LANDING_BURN paid);
    # the fabrication verdict rides last_result + ROVER_FAB_FAILED --
    # the old False contradicted the world.
    assert sim.deploy(ship.id) is True
    assert ship.state == "LANDED"
    assert ship.last_result == "process_not_proven"
    fab = [e for e in sim.drain_events() if e.get("event") == "ROVER_FAB_FAILED"]
    assert fab and fab[0]["reason"] == "process_not_proven"
    assert ship.hold_kg == hold_before  # nothing drawn for the rover
    assert ship.plant_wear == 0.0
    assert ship.rover_build_progress_kg == 0.0
    assert sim.chain_service_record.get("rover", 0) == 0
    assert ship.chain_tick == -1  # the window untouched


def test_gate_opens_at_the_proven_practice(chain_sim) -> None:
    """fabricate >= 8: the line opens and the multi-period build starts."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    # Night 23 (H2): the ship lands; the bay's verdict rides last_result.
    assert sim.deploy(ship.id) is True  # landed -- not built yet...
    assert ship.last_result == "rover_in_build"
    # ...but the bay STARTED the machine honestly
    assert 0.0 < ship.rover_build_progress_kg < DRONE_TOTAL_DRY_KG
    assert ship.chain_tick == sim.tick  # the accrual stamped the window


def test_deploy_surfaces_rover_in_build_and_completion(chain_sim) -> None:
    """The refusal surface contract: rover_in_build while the machine is
    under construction; the completion (via the maintain accruals) puts
    the rover on the surface."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    # Night 23 (H2): the ship lands; the bay's verdict rides last_result.
    assert sim.deploy(ship.id) is True
    assert ship.last_result == "rover_in_build"
    # the maintain loop accrues the rest without pilot actions
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    calls = 0
    while ship.rover_build_progress_kg > 1e-9 and calls < 10:
        _give_budget(sim)
        assert sim._fabricate_rover(ship, surface, planet) is True
        calls += 1
    assert calls >= 1  # the build finished in ONE more period (17xx kg left)
    rid = sim_mod.rover_unit_id(ship.id)
    assert rid in surface.units and surface.units[rid].alive


# ---------------- the multi-period accrual ----------------


def test_multi_period_accrual_mass_book_atomic_at_completion(chain_sim) -> None:
    """The build accrues across periods; the mass book executes ATOMICALLY
    at completion with the EXACT legacy numbers; the proven practice
    records at completion only."""
    from vnp_sim.engineering.production import chain_budget_kg, rover_fab_energy_j

    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    flux = sim._chain_flux(ship)
    j_rover = rover_fab_energy_j() / DRONE_TOTAL_DRY_KG
    period_kg = chain_budget_kg(ship, sim.tick, j_rover, flux)
    # the feasibility fact that FORCED the multi-period model: one period
    # is NOT enough for the 6-t machine (TZ §19 п.2 correction)
    assert period_kg + 1e-9 < DRONE_TOTAL_DRY_KG

    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    hold_before = ship.hold_kg
    # period 1: accrue, nothing drawn yet
    assert sim._fabricate_rover(ship, surface, planet) is False
    p1 = ship.rover_build_progress_kg
    assert p1 == pytest.approx(period_kg, rel=1e-9)
    assert ship.hold_kg == hold_before  # the mass book waits for completion
    assert ship.chain_tick == sim.tick  # the accrual stamped the window
    assert ship.burn_draw_w_s == 0.0  # the V-8b reset ran
    assert sim.chain_service_record.get("rover", 0) == 0  # not yet a success
    # period 2: the remaining mass fits the fresh window
    _give_budget(sim)
    budget2 = chain_budget_kg(ship, sim.tick, j_rover, flux)
    assert budget2 + 1e-9 >= DRONE_TOTAL_DRY_KG - p1
    assert sim._fabricate_rover(ship, surface, planet) is True
    # the completion: the progress is spent, the rover exists
    assert ship.rover_build_progress_kg == 0.0
    rid = sim_mod.rover_unit_id(ship.id)
    assert rid in surface.units and surface.units[rid].alive
    # the ATOMIC mass book == the legacy one-shot numbers
    assert ship.hold_kg == pytest.approx(hold_before - 7500.0, rel=1e-9)
    # the proven practice recorded EXACTLY ONCE (at completion)
    assert sim.chain_service_record.get("rover", 0) == 1


def test_plant_wear_accrues_per_processed_kg(chain_sim) -> None:
    """The wear lands per processed kg (the same two rates as printing);
    the accrued sum over the periods equals the one-shot full-rover
    formula."""
    from vnp_sim.engineering.production import SHIP_DRY_REF_KG
    from vnp_sim.engineering.quality import BUILD_WEAR_PER_CHILD, SMELTER_WEAR_PER_KG

    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    assert ship.plant_wear == 0.0
    assert sim._fabricate_rover(ship, surface, planet) is False
    w1 = ship.plant_wear
    assert w1 > 0.0
    _give_budget(sim)
    assert sim._fabricate_rover(ship, surface, planet) is True
    wear_total = ship.plant_wear
    # the telescoping sum == the one-shot full-rover wear
    expected = DRONE_TOTAL_DRY_KG * (
        BUILD_WEAR_PER_CHILD / SHIP_DRY_REF_KG + SMELTER_WEAR_PER_KG
    )
    assert wear_total == pytest.approx(expected, rel=1e-9)


def test_busy_window_waits_without_accrual_or_stamp(chain_sim) -> None:
    """A zero budget (the window's bus energy went to burns after the V-8b
    slice): the bay waits HONESTLY -- no accrual, no stamp, no wear."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    supply = prod.chain_power_w(ship, sim._chain_flux(ship))
    ship.burn_draw_w_s = supply * 60 * 60 + 1.0  # the overloaded window
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    assert sim._fabricate_rover(ship, surface, planet) is False
    assert ship.rover_build_progress_kg == 0.0
    assert ship.chain_tick == -1  # the window NOT stamped (nothing happened)
    assert ship.plant_wear == 0.0
    assert ship.hold_kg == 20_000.0


def test_mass_dead_end_refuses_before_accrual(chain_sim) -> None:
    """The pure sufficiency probe: a base that cannot pay refuses BEFORE
    any accrual (never machine material that does not exist)."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 0.0  # no hold, no depot (an empty surface), no wrecks
    ship.state = "ORBITING"
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    assert sim._fabricate_rover(ship, surface, planet) is False
    assert ship.rover_build_progress_kg == 0.0  # nothing accrued
    assert ship.chain_tick == -1  # no stamp
    assert ship.plant_wear == 0.0


# ---------------- telemetry ----------------


def test_telemetry_rover_build_and_record_additive(chain_sim) -> None:
    """rover_build_kg is published ONLY while a build is underway; the
    rover_builds count rides processes_proven in all three consumers."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    obs = sim._bot_observation(ship)
    assert "rover_build_kg" not in (obs.get("chain") or {})
    assert sim.tech_progress()["processes_proven"]["rover_builds"] == 0
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    assert sim._fabricate_rover(ship, surface, planet) is False
    obs = sim._bot_observation(ship)
    assert (obs.get("chain") or {}).get("rover_build_kg") == round(
        ship.rover_build_progress_kg, 1
    )
    assert sim.tech_progress()["processes_proven"]["rover_builds"] == 0
    _give_budget(sim)
    assert sim._fabricate_rover(ship, surface, planet) is True
    obs = sim._bot_observation(ship)
    assert "rover_build_kg" not in (obs.get("chain") or {})  # spent
    assert sim.tech_progress()["processes_proven"]["rover_builds"] == 1
    assert sim.evolution_report()["processes_proven"]["rover_builds"] == 1


def test_rover_fabricated_event_gains_the_wear_fields(chain_sim) -> None:
    """ROVER_FABRICATED (chain ON) carries the total wear + the recorded
    flag; the completion event is emitted exactly once."""
    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    sim._fabricate_rover(ship, surface, planet)
    sim.drain_events()
    _give_budget(sim)
    assert sim._fabricate_rover(ship, surface, planet) is True
    events = [
        e for e in sim.drain_events() if e.get("event") == "ROVER_FABRICATED"
    ]
    assert len(events) == 1
    assert events[0]["recorded"] is True
    assert events[0]["wear"] > 0.0
    assert events[0]["cost_kg"] == 7500.0


# ---------------- the chain-off legacy path ----------------


def test_chain_off_path_is_the_legacy_one_shot(monkeypatch) -> None:
    """Chain OFF: no gate, no pacing, no wear, no record -- the instant
    one-shot build with the byte-identical legacy event (no wear/recorded
    fields)."""
    assert prod.PROD_CHAIN is False  # the shipped default
    sim = sim_mod.SimState.create(seed=SEED)
    sim.spawn_ship("V-9", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["V-9"]
    ship.rover_slots = 0  # the fabrication branch, ungated
    ship.set_tanks(ship.fuel_cap_kg)
    ship.state = "ORBITING"
    ship.hold_kg = 20_000.0  # the hold carries the cost
    assert sim.deploy(ship.id) is True  # one-shot: the rover appears NOW
    assert ship.hold_kg == pytest.approx(20_000.0 - 7500.0, rel=1e-9)
    rid = sim_mod.rover_unit_id(ship.id)
    surface = sim.get_surface(ship.planet_id)
    assert rid in surface.units and surface.units[rid].alive
    assert ship.rover_build_progress_kg == 0.0  # no accrual state
    assert sim.chain_service_record == {}  # no record (chain off)
    events = [
        e for e in sim.drain_events() if e.get("event") == "ROVER_FABRICATED"
    ]
    assert len(events) == 1
    assert "wear" not in events[0]  # the legacy event byte-identical
    assert "recorded" not in events[0]


def test_pickle_round_trip_and_preslice_resume(chain_sim) -> None:
    """The additive state survives the round trip; a pre-slice pickle (no
    attributes) resumes honestly at zeros (the 3-R pattern)."""
    import pickle

    sim, ship = chain_sim
    _prove_fabricate(sim, prod.PROC_CHAIN_MIN)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    planet = sim._ship_planet(ship)
    surface = sim.get_surface(ship.planet_id)
    sim._fabricate_rover(ship, surface, planet)  # accrue a partial build
    blob = pickle.dumps(sim)
    sim2 = pickle.loads(blob)
    ship2 = sim2.ships[ship.id]
    assert ship2.rover_build_progress_kg == pytest.approx(
        ship.rover_build_progress_kg, rel=1e-12
    )
    assert ship2.burn_draw_w_s == 0.0
    # a pre-slice pickle: the attribute is absent, the resume is zeros
    old = pickle.loads(pickle.dumps(sim))
    old_ship = old.ships[ship.id]
    del old_ship.__dict__["rover_build_progress_kg"]
    del old_ship.__dict__["burn_draw_w_s"]
    assert float(getattr(old_ship, "rover_build_progress_kg", 0.0) or 0.0) == 0.0
    assert float(getattr(old_ship, "burn_draw_w_s", 0.0) or 0.0) == 0.0
