"""TZ-STAGE-OBJECTS slice 4 (program stage 3): the burn SEQUENCE of the
stage objects -- the surface burns obey the firing contract.

The formulas were fixed BEFORE the code (TZ §6.3, commit 32189d5). The
audit found the wrong-books class: the landing/ascent points did NOT pass
the stage to `burn_time_s`, so `bank_burn(t, None)` banked the descent
hours into EVERY attached stage's book and the E6 service credit went to
ALL families -- while only the BUS stage fired (its thrust, its ue, its
demand have been bus-scoped since CORE-1 variant A). The cruise stage aged
from burns it never performed.

Pinned here:
- a designed stack's landing banks the hours ONLY into the bus stage's
  own book (the cruise book is byte-untouched) and the E6 credit names
  the bus family only;
- the same for the ascent (recall);
- the uniform bit-identity: `bank_burn(t, 0)` / `burn_families(0)` on a
  flat-book craft resolve to the legacy whole-cluster paths exactly;
- the hop departure keeps the whole-set banking (covered by the slice-3
  pin test_hop_books_the_set_thrust_and_the_honest_hours in
  tests/test_mixed_stack_booking.py -- not duplicated here).
"""

from __future__ import annotations

import math
import sys

sys.path.insert(0, ".")

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 20261212

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _mixed_ship(sim: SimState, ship_id: str, cruise: str, bus: str):
    """A designed two-stage craft: `cruise` stage 0 + `bus` landing stage."""
    # N40 (TZ-SIM-DEEPENING §21): fuel_frac sized for the honest ROUND trip
    # at eps-eri-p1 -- the recall gate requires the post-ascent state to
    # carry a return program (the landing-back ticket on the bus tank),
    # and the old 2.0 tank could not hold landing + ascent + the return
    # ticket. The burn-hours books this file pins are tank-size-free.
    genome = Genome(
        engine_name=cruise,
        stages=2,
        dry_kg=260_000.0,
        rover_count=2,
        # N51 (V-19, dated): the honest surface burns price the REAL tank
        # (the whole tank rides every climb/descent) -- the 3.5-frac tank
        # of the N40 era cannot cover the honest landing+ascent+return
        # program on this heavy world; the fixture design grows to 6.0.
        fuel_frac=6.0,
        hold_frac=1.7,
        engines=4,
        stage_engines=(cruise, bus),
        # N40 (§21): the split carries the ROUND trip -- BOTH surface burns
        # fire the BUS tank alone (Q1), so the bus must hold the landing
        # ticket + its climb share + the landing-back program; the equal
        # split stranded the craft on this heavy world (the §21 gate
        # caught what the pre-slice world silently allowed: an ascent
        # with no return program). A lander-honest 0.1/0.9 split closes it.
        stage_fuel_frac=(0.1, 0.9),
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    # N51 (V-19, dated re-pin): the honest deploy prices the descent from
    # the REAL ignition stack (the whole tank rides down) -- a FULL 3.5-frac
    # tank prices beyond the bus stage's own cover and the gate honestly
    # refuses. The fixture loads the F4 self-consistent landing threshold
    # (+10%, rescaled over the 0.9 bus share) instead of filling: the
    # hours-book partition this file pins is tank-size-free.
    from vnp_sim.universe.orbits import low_orbit_speed_ms, surface_gravity_ms2
    from vnp_sim.universe.propulsion import reserve_surface_kg

    planet = sim.planet("eps-eri-p1")
    ue_bus, thrust_bus, stages_bus = ship.surface_burn_params()
    dry_hold = ship.dry_kg + ship.hold_kg
    t_land = reserve_surface_kg(
        dry_hold, low_orbit_speed_ms(planet), thrust_bus,
        surface_gravity_ms2(planet), ue_bus, stages_bus,
        ship.tank_leak_frac, phase="landing",
    )
    assert math.isfinite(t_land)
    ship.set_tanks(min(ship.fuel_cap_kg, t_land / 0.9 * 1.10))
    assert ship.stage_families == (cruise, bus)
    return ship


# --- the landing: only the bus book ages ---------------------------------


def test_designed_landing_banks_only_the_bus_book() -> None:
    """Ion cruise + chemical bus lands at eps-eri-p1: the descent's hours
    go into the CHEMICAL stage's book; the ion cruise book is untouched
    (the old model aged the cruise modules from a burn they never fired)
    and the E6 service credit names the bus family only."""
    sim = _sim()
    ship = _mixed_ship(sim, "M-21", "electric-ion", "chemical")
    cruise_before = list(ship.stage_structs[0].module_s)
    assert all(s == 0.0 for s in cruise_before)
    assert sim.deploy(ship.id) is True
    cruise_after = list(ship.stage_structs[0].module_s)
    bus_after = list(ship.stage_structs[1].module_s)
    # The bus modules banked the REAL descent duration (positive hours).
    assert all(s > 0.0 for s in bus_after)
    # The cruise book is byte-identical to the pre-landing snapshot.
    assert cruise_after == cruise_before
    # The E6 credit: the bus family earned the landing, the cruise family
    # did NOT (the old model credited every attached family).
    rec = sim.engine_service_record
    assert rec.get("chemical") == 1
    assert "electric-ion" not in rec


def test_designed_ascent_banks_only_the_bus_book() -> None:
    """The same contract for the ascent (recall): the climb's hours go into
    the bus stage's book only; the cruise book stays untouched; the bus
    family earns the second E6 operation."""
    sim = _sim()
    ship = _mixed_ship(sim, "M-22", "electric-ion", "chemical")
    assert sim.deploy(ship.id) is True
    cruise_after_landing = list(ship.stage_structs[0].module_s)
    bus_after_landing = list(ship.stage_structs[1].module_s)
    # N51 (V-19, dated re-pin): the honest climb prices the REAL tank (the
    # whole tank rides the ladder); the post-descent leftovers cannot cover
    # it, so the fixture reloads the honest program level -- a white-box
    # ladder over tank levels until the kernel's own recall gate accepts
    # (refusals are side-effect-free). The hours-book partition this test
    # pins is tank-size-free.
    _loaded = False
    _t = ship.fuel_kg
    while _t < ship.fuel_cap_kg:
        _t = min(ship.fuel_cap_kg, _t * 1.25 + 1_000.0)
        ship.set_tanks(_t)
        if sim.recall(ship.id) is True:
            _loaded = True
            break
    assert _loaded, "no honest tank level flies the climb+return program"
    ship = sim.ships[ship.id]
    cruise_after_ascent = list(ship.stage_structs[0].module_s)
    bus_after_ascent = list(ship.stage_structs[1].module_s)
    # The cruise book did not move through BOTH surface burns.
    assert cruise_after_ascent == cruise_after_landing
    # The bus book grew again (the climb banked its own real duration).
    assert all(
        b > a for b, a in zip(bus_after_ascent, bus_after_landing, strict=True)
    )
    rec = sim.engine_service_record
    assert rec.get("chemical") == 2
    assert "electric-ion" not in rec


# --- the uniform bit-identity (the witness anchor) ------------------------


def test_uniform_surface_booking_bit_identical() -> None:
    """On a flat-book (uniform) craft the explicit bus index 0 resolves to
    the legacy whole-cluster paths EXACTLY: bank_burn(t, 0) banks the flat
    book like bank_burn(t, None), burn_families(0) == burn_families(None).
    This is the byte-identity argument behind the witness anchor."""
    sim = _sim()
    ship_a = sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    ship_a.module_s = [100.0, 200.0, 300.0]
    ship_a.bank_burn(50.0, 0)
    book_indexed = list(ship_a.module_s)

    ship_b = sim.spawn_ship("U-2", "eps-eri", "eps-eri-p1", is_bot=False)
    ship_b.module_s = [100.0, 200.0, 300.0]
    ship_b.bank_burn(50.0, None)
    assert book_indexed == list(ship_b.module_s)
    # The E6 credit names the same single family either way.
    assert ship_a.burn_families(0) == ship_b.burn_families(None)
    assert ship_a.burn_families(0) == (ship_a.engine_name,)
    # And the bus index of a uniform craft is 0 by definition.
    assert ship_a.bus_stage_index == 0


# --- the designed refit event carries the families (night-17 remainder) ---


def test_refit_event_families_additive_on_designed() -> None:
    """The refit benches fire PER FAMILY; the event now publishes the map
    (the uniform payload gains no key -- pinned in test_stage_resources)."""
    sim = _sim()
    ship = _mixed_ship(sim, "M-23", "electric-ion", "chemical")
    ship.state = "ORBITING"
    # Age the bus modules past the CHEMICAL family's service limit: the
    # ion cruise modules stay pristine -- only the chemical batch is due.
    from vnp_sim.engineering.probe import ENGINES as ENGINE_ROSTER
    from vnp_sim.universe.propulsion import ENGINE_SERVICE_FRACTION

    chem_stage = sim.ships["M-23"].stage_structs[1]
    rated = ENGINE_ROSTER["chemical"].rated_burn_s
    chem_stage.module_s[0] = ENGINE_SERVICE_FRACTION * rated
    chem_stage.module_s[1] = ENGINE_SERVICE_FRACTION * rated
    cost = sim._refit_cost_kg(ship)
    ship.hold_kg = max(ship.hold_kg, cost + 1_000.0)
    assert sim.refit_drive(ship.id) is True
    refits = [
        e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"
    ]
    assert refits
    ev = refits[-1]
    assert ev["refit_families"] == {"chemical": 2}
    assert ev["engine"] == "electric-ion"  # the legacy stage-0 field
    assert ev["modules_replaced"] == 2
