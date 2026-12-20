"""PHYS stage 9: honest Meshchersky ascent + drop tanks (spec §7/§8/§11.2).

The ascent dv is no longer a blind 1.3x constant for drones: gravity losses
are priced from the craft's REAL stack (ignition mass, thrust, local gravity).
Drop tanks (отстрел баков) let a loaded rover buy long hops: the modules burn
first and shed their shells at exhaustion, honestly, through the ledger.
"""

from __future__ import annotations

import math

import pytest

from vnp_sim.units.unit import (
    BODY_MASS_KG,
    DRONE_FUEL_CAP_KG,
    DROP_TANK_CAP_KG,
    DROP_TANK_MAX,
    DROP_TANK_SHELL_KG,
)
from vnp_sim.universe.propulsion import (
    ASCENT_DV_MAX_MULT,
    ASCENT_K_BASE,
    ENGINES,
    ascent_dv_ms,
    drop_tank_fuel_for_dv,
    drop_tank_walk,
    fuel_for_dv,
)
from vnp_sim.universe.sim import (
    LOSS_LANDING,
    SimState,
    hohmann,
    low_orbit_speed_ms,
    star_mu,
    surface_gravity_ms2,
)

# PHASE 3-D: the hop-carrying seed -- a CLOSE Sol pair an honest NTP rover
# can fly (Hohmann 3.83 km/s; the dearest pairs refuse, see test_drone_flights).
_HOP_SEED = 100


def _light_worlds(sim, pids, g_ms2=1.62):
    """V-12 fixture (2026-12-29): the Pewee rover lifts only from
    small-g worlds and no generated seed world is that light -- the
    hop scenes white-box the density to Luna-like moons (the full
    note lives in tests/test_drone_flights.py)."""
    for pid in pids:
        p = sim.planet(pid)
        object.__setattr__(
            p, "density_kg_m3", p.density_kg_m3 * (g_ms2 / surface_gravity_ms2(p))
        )
        object.__setattr__(p, "gravity_ms2", g_ms2)


# ---------------- honest ascent (Meshchersky gravity losses) ----------------
def test_ascent_tends_to_the_orbital_speed_for_astrong_drive() -> None:
    """T -> infinity: gravity losses vanish, dv -> v_orb (from above)."""
    v_orb = 5_000.0
    dv = ascent_dv_ms(v_orb, 30_000.0, 3_000_000.0, 6.25)  # TWR ~ 16
    assert dv > v_orb  # losses are a tax, never a discount
    assert dv == pytest.approx(v_orb * (1.0 + ASCENT_K_BASE / 16.0), rel=1e-3)


def test_ascent_is_monotone_in_stack_mass() -> None:
    """A heavier stack lifts with a lower TWR and pays more gravity tax."""
    v_orb, thrust, g = 5_000.0, 3_000_000.0, 6.25
    light = ascent_dv_ms(v_orb, 20_000.0, thrust, g)
    heavy = ascent_dv_ms(v_orb, 60_000.0, thrust, g)
    assert heavy > light


def test_ascent_refuses_a_stack_that_cannot_climb() -> None:
    """K(T) >= T (or the program-class cap): no honest pitch program exists."""
    v_orb, thrust, g = 5_000.0, 3_000_000.0, 6.25
    # TWR 0.3: below the hover blend ceiling -- the craft cannot climb.
    assert math.isinf(ascent_dv_ms(v_orb, 1_600_000.0, thrust, g))
    # The multiplier is capped: a marginal stack pays at most the program cap.
    twr = 1.05
    m0 = thrust / (twr * g)
    mult = twr / (twr - ASCENT_K_BASE)
    assert mult <= ASCENT_DV_MAX_MULT
    assert ascent_dv_ms(v_orb, m0, thrust, g) == pytest.approx(v_orb * mult, rel=1e-12)


# ---------------- drop-tank walk (spec §7 sequential model) ----------------
def test_walk_without_tanks_is_the_textbook_flight() -> None:
    """n=0: the walk burns the pool dry and equals Tsiolkovsky exactly."""
    core, cargo, ue = 6_000.0, 500.0, 40_000.0
    pool = 12_000.0
    walk = drop_tank_walk(core, cargo, 0, DROP_TANK_SHELL_KG, DROP_TANK_CAP_KG, pool, ue)
    dv_expected = ue * math.log((core + cargo + pool) / (core + cargo))
    assert walk["dv_ms"] == pytest.approx(dv_expected, rel=1e-12)
    assert walk["shells_shed_kg"] == 0.0
    # The inverse collapses to the textbook dry-tank price.
    dv = 20_000.0
    assert drop_tank_fuel_for_dv(core, cargo, 0, 0.0, 0.0, dv, ue) == pytest.approx(
        fuel_for_dv(core + cargo, dv, ue), rel=1e-12
    )


def test_walk_sheds_only_emptied_tanks() -> None:
    """A tank the burn empties sheds its shell; a partially burned one stays."""
    core, cargo, ue = 6_000.0, 0.0, 40_000.0
    pool = 2 * DROP_TANK_CAP_KG  # both modules full
    # Burn exactly one tank's content: its shell sheds, the other stays.
    walk = drop_tank_walk(
        core, cargo, 2, DROP_TANK_SHELL_KG, DROP_TANK_CAP_KG, pool, ue,
        burn_kg=DROP_TANK_CAP_KG,
    )
    assert walk["shells_shed_kg"] == pytest.approx(DROP_TANK_SHELL_KG)
    assert walk["shells_left_kg"] == pytest.approx(DROP_TANK_SHELL_KG)
    # Burn everything: both shells are gone.
    full = drop_tank_walk(
        core, cargo, 2, DROP_TANK_SHELL_KG, DROP_TANK_CAP_KG, pool, ue
    )
    assert full["shells_shed_kg"] == pytest.approx(2 * DROP_TANK_SHELL_KG)
    assert full["shells_left_kg"] == 0.0


def test_walk_phase_split_is_the_exact_forward_chain() -> None:
    """The per-phase shares sum to the burn and follow the telescoped algebra
    across a shed boundary (the ascent empties the module mid-phase, sheds,
    and finishes on the lighter stack)."""
    core, cargo, ue = 6_000.0, 2_000.0, 40_000.0
    pool = DROP_TANK_CAP_KG + 9_000.0
    m0 = core + DROP_TANK_SHELL_KG + cargo + pool
    dv_tank = ue * math.log(m0 / (m0 - DROP_TANK_CAP_KG))  # the module's dv
    m1 = m0 - DROP_TANK_CAP_KG - DROP_TANK_SHELL_KG  # shed at exhaustion
    dv_core = ue * math.log(m1 / (m1 - 9_000.0))
    dv_total = dv_tank + dv_core
    # The ascent CROSSES the shed boundary (it buys more dv than the module
    # holds and finishes on the lighter stack); transfer and landing follow.
    dv_a = dv_tank + 7_000.0
    dv_h = dv_total - dv_a - 5_000.0
    dv_l = 5_000.0
    walk = drop_tank_walk(
        core, cargo, 1, DROP_TANK_SHELL_KG, DROP_TANK_CAP_KG, pool, ue,
        (dv_a, dv_h, dv_l),
    )
    fa, fh, fl = walk["fuel_by_phase"]
    # Exact expectations: the ascent = module content + the core remainder.
    fa_exact = DROP_TANK_CAP_KG + m1 * (1.0 - math.exp(-7_000.0 / ue))
    m2 = m1 - (fa_exact - DROP_TANK_CAP_KG)
    fh_exact = m2 * (1.0 - math.exp(-dv_h / ue))
    m3 = m2 - fh_exact
    fl_exact = m3 * (1.0 - math.exp(-dv_l / ue))
    assert fa == pytest.approx(fa_exact, rel=1e-12)
    assert fh == pytest.approx(fh_exact, rel=1e-12)
    assert fl == pytest.approx(fl_exact, rel=1e-12)
    assert fa + fh + fl == pytest.approx(pool, rel=1e-12)
    assert walk["shells_shed_kg"] == pytest.approx(DROP_TANK_SHELL_KG)


# ---------------- the capability: loaded hops with drop tanks ----------------
def test_drop_tanks_enable_the_loaded_sol_hop() -> None:
    """A full bay cannot cross the p1->p2 pair on the core tank; two modules can.

    THE stage-9 capability: not a discount (the shells must be lifted), but
    an honest range extension -- the modules add propellant capacity and
    shed their (hoop-stress sized) shells when empty. PHASE 3-D: the flight
    runs on a CLOSE pair (seed 100, Hohmann 3.83 km/s) -- the NTP rover's
    honest range; the DEAREST pairs refuse outright regardless of tanks.
    V-12 (2026-12-29): on the Luna-like fixture the tanked craft honestly
    CARRIES the full 12 t bay (the old heavy-world note -- a full bay out
    of even the tanked range -- was the borrowed quad's pricing; the
    real-seed heavy worlds still refuse the lift outright, pinned in
    test_drone_flights and below).
    """
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    dep, tgt = sim.planet("sol-p1"), sim.planet("sol-p2")
    out: dict[str, str] = {}
    bare = sim.spawn_drone("sol-p1")
    bare.cargo["ore"] = 12_000.0
    bare_plan = sim.drone_hop_plan(dep, tgt, bare, out)
    assert bare_plan is not None
    assert bare_plan.fuel_kg > DRONE_FUEL_CAP_KG, (
        "a loaded hop must be honestly out of the core tank's range"
    )
    # The modules carry the full bay: the range extension is real (the
    # ticket fits the 48 t tanked capacity; the shells still ride and shed).
    tanked = sim.spawn_drone("sol-p1", drop_tanks=DROP_TANK_MAX)
    tanked.cargo["ore"] = 12_000.0
    tanked_plan = sim.drone_hop_plan(dep, tgt, tanked, out)
    assert tanked_plan is not None
    assert tanked_plan.fuel_kg <= tanked.fuel_cap_kg, (
        "two modules must honestly carry the full-bay hop here"
    )
    # A HALF bay fits with headroom: the extension is not a discount --
    # the shells are lifted and shed at exhaustion.
    tanked.cargo["ore"] = 6_000.0
    half_plan = sim.drone_hop_plan(dep, tgt, tanked, out)
    assert half_plan is not None
    assert half_plan.fuel_kg <= tanked.fuel_cap_kg, (
        "two modules must honestly carry the half-bay hop"
    )
    assert half_plan.drop_tanks == DROP_TANK_MAX
    assert half_plan.shells_shed_kg == pytest.approx(
        DROP_TANK_MAX * DROP_TANK_SHELL_KG
    )


def test_tanked_drone_flight_ledger_stays_consistent() -> None:
    """Departure exports the full body (shells aboard); arrival books the
    lighter craft; the difference is exactly the shed shells (debris).

    A LIGHT flight only empties the modules it needs: the seed-100 p1->p2
    ticket fills and burns ONLY drop tank 1 -- exactly ONE
    shell sheds and tank 2 arrives attached but unfilled (honest books, not
    a blanket shed).
    """
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src, drop_tanks=2)
    unit.fuel_kg = unit.fuel_cap_kg
    body_at_pad = unit.body_mass_kg
    assert body_at_pad == pytest.approx(BODY_MASS_KG + 2 * DROP_TANK_SHELL_KG)
    origin_exported_before = sim.get_surface(src)._exported_kg
    assert sim.drone_travel_to_planet(src, unit.id, dst) is True
    flight = sim.drone_flights[unit.id]
    assert flight.shells_shed_kg == pytest.approx(DROP_TANK_SHELL_KG)
    assert flight.unit.body_mass_kg == pytest.approx(
        body_at_pad - DROP_TANK_SHELL_KG
    )
    # The origin exported the FULL body (shells aboard) + nothing else moved.
    assert sim.get_surface(src)._exported_kg == pytest.approx(
        origin_exported_before + body_at_pad, rel=1e-9
    )
    # Resolve the hop: the arrival books the lighter craft.
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=src)
    arrived = sim.get_surface(dst).units[unit.id]
    assert arrived.body_mass_kg == pytest.approx(
        BODY_MASS_KG + DROP_TANK_SHELL_KG
    )
    assert arrived.fuel_kg == pytest.approx(flight.fuel_left_kg)


def test_spawn_with_drop_tanks_books_the_mass_and_capacity() -> None:
    sim = SimState.create(42)
    unit = sim.spawn_drone("sol-p1", drop_tanks=2)
    assert unit.drop_tanks == 2
    assert unit.body_mass_kg == pytest.approx(BODY_MASS_KG + 2 * DROP_TANK_SHELL_KG)
    assert unit.fuel_cap_kg == pytest.approx(DRONE_FUEL_CAP_KG + 2 * DROP_TANK_CAP_KG)
    # The spawn event books the real mass (no mass out of nothing).
    spawned = [e for e in sim.pending if e.get("event") == "DRONE_SPAWNED"]
    assert spawned and spawned[-1]["body_mass_kg"] == pytest.approx(unit.body_mass_kg)
    # The surface snapshot carries the telemetry for the viewer.
    views = {v.id: v for v in sim.get_surface("sol-p1").full_snapshot().units}
    assert views[unit.id].drop_tanks == 2
    assert views[unit.id].body_mass_kg == pytest.approx(unit.body_mass_kg)


def test_too_heavy_drone_refused_with_honest_reason() -> None:
    """A stack that cannot climb refuses with `too_heavy_to_lift` (both the
    plan and the dispatcher, as an ACTION_FAILED event)."""
    sim = SimState.create(42)
    dep, tgt = sim.planet("sol-p1"), sim.planet("sol-p2")
    unit = sim.spawn_drone("sol-p1")
    # ~5 t t on the NTP pod (4.44 MN) over this world's 6.25 m/s2: TWR ~ 0.14
    # is below the hover floor K(T) -- no climb program exists: grounded.
    unit.body_mass_kg = 5_000_000.0
    out: dict[str, str] = {}
    assert sim.drone_hop_plan(dep, tgt, unit, out) is None
    assert out["refusal"] == "too_heavy_to_lift"
    sim.step(1, extra_active_planet="sol-p1")
    assert sim.drone_travel_to_planet("sol-p1", unit.id, "sol-p2") is False
    failed = [e for e in sim.pending if e.get("event") == "ACTION_FAILED"]
    assert failed and failed[-1]["reason"] == "too_heavy_to_lift"
    assert unit.last_result == "too_heavy_to_lift"


def test_honest_ascent_is_cheaper_than_the_legacy_constant() -> None:
    """The 1.3x constant was a blind guess; the honest Meshchersky ascent
    pays only the real gravity losses of the drive it flies. V-12
    (2026-12-29): the rover's own Pewee (111 kN, TWR ~2.3 wet on the
    Luna-like fixture) pays a REAL but modest loss -- still far under
    the old 30% blanket (the legacy pod's TWR ~100+ note was the
    borrowed quad's, retired with V-12)."""
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    dep = sim.planet("sol-p1")
    unit = sim.spawn_drone("sol-p1")
    plan = sim.drone_hop_plan(dep, sim.planet("sol-p2"), unit)
    assert plan is not None
    legacy = 1.3 * low_orbit_speed_ms(dep)
    assert plan.dv_ascent_kms * 1000.0 < legacy
    # ...and the ticket is correspondingly lighter than the legacy one.
    from vnp_sim.units.unit import DRONE_ENGINE_NAME

    ue = ENGINES[DRONE_ENGINE_NAME].exhaust_velocity_ms
    dv_land = LOSS_LANDING * low_orbit_speed_ms(sim.planet("sol-p2"))
    dv_hoh, _ = hohmann(dep.a_au, sim.planet("sol-p2").a_au, star_mu(sim.stars["sol"]))
    legacy_ticket = fuel_for_dv(
        BODY_MASS_KG, legacy + dv_hoh + dv_land, ue
    )
    assert plan.fuel_kg < legacy_ticket
