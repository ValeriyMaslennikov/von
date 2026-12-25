"""PHYS stage 4 staged-fuel pins: the staged inverse matches the
textbook single stage, a staged stack pays less for the same
interstellar hop, and the jettison vents the hold honestly
(split from test_universe.py, night 20 -- one file per contour)."""


import pytest

from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.propulsion import (
    staged_fuel_for_dv,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import (
    ENGINES,
    SimState,
    fuel_for_dv,
    hohmann,
    hop_cruise_ms,
    low_orbit_speed_ms,
    star_mu,
    surface_gravity_ms2,
)


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim



# ---------------- PHYS stage 4: staged fuel spend ----------------
def test_staged_fuel_inverse_matches_textbook_for_one_stage() -> None:

    ue = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    for mass in (380.0, 500.0, 833.0):
        for dv in (8_000.0, 60_000.0):
            assert staged_fuel_for_dv(mass, dv, ue, 1) == pytest.approx(
                fuel_for_dv(mass, dv, ue), rel=1e-9
            )


def test_staged_ship_pays_less_for_the_same_interstellar_hop() -> None:
    """PHYS stage 4 (spec §7): a designed multi-stage stack sheds spent
    modules, so its ticket is honestly cheaper -- and the sim must CHARGE
    that price, not the single-stage one."""

    sim = _sim(bots=0)
    planet = str(sim._intel["planets"][0]["id"])
    single = sim.spawn_ship("s1", "sol", planet, is_bot=False)
    single.stages = 1  # the textbook arm (the seed design is 3-stage now)
    staged = sim.spawn_ship("s5", "sol", planet, is_bot=False)
    staged.stages = 5
    # REALISM: this test compares STAGED vs SINGLE pricing for the same
    # ticket -- family-agnostic mechanics. Both ships fly the earned pulse
    # study drive so the textbook algebra stays exact; the honest NTP
    # behavior is pinned by the default-family tests.
    single.engine_name = "nuclear-pulse"
    staged.engine_name = "nuclear-pulse"
    menu1 = {t["planet_id"]: t for t in sim.reachable_targets(single)
             if t["interstellar"]}
    menu5 = {t["planet_id"]: t for t in sim.reachable_targets(staged)
             if t["interstellar"]}
    assert menu5["alpha-cen-p1"]["fuel_kg"] < menu1["alpha-cen-p1"]["fuel_kg"]
    # The menu price must be exactly what the flight will charge: the staged
    # hop + the HONEST landing reserve at the target (PHYS stage 10) -- the
    # reserve is a required check, the charge itself is the hop fuel only
    # (the landing fuel stays in the tank for the arrival burn).
    staged.set_tanks(staged.fuel_cap_kg)
    staged.hold_kg = 0.0
    final_mass = staged.dry_kg
    landing = surface_burn_ticket(
        final_mass, low_orbit_speed_ms(sim.planet("alpha-cen-p1")),
        staged.thrust_n, surface_gravity_ms2(sim.planet("alpha-cen-p1")),
        staged.ue_ms, 5, phase="landing",
    )
    # N51 (V-19, dated re-pin -- the ONE-BOOK doctrine): the charge is the
    # kernel's own ignition booking for the REAL full tank (the whole tank
    # rides the boost; the old staged inverse from dry+hold under-counted
    # the 900 t of propellant standing in the tanks).
    hop5 = staged.book_cluster_burn(
        final_mass + staged.fuel_cap_kg,
        2.0 * hop_cruise_ms("sol", "alpha-cen", staged.engine_name),
        1.0,
    )[1]
    assert staged.fuel_cap_kg >= hop5 + landing[1]  # the flight is honestly payable
    expected = hop5
    assert sim.travel_to_planet("s5", "alpha-cen-p1")
    assert staged.state == "TRANSIT"
    assert staged.fuel_kg == pytest.approx(staged.fuel_cap_kg - expected, abs=0.1)
    # Single stage still pays the textbook price on an intra-system hop
    # (the v3 algebra; its interstellar ticket honestly exceeds the tank of
    # the 160 t seed -- the refusal is pinned in the interstellar test).
    tgt = sim.planet("sol-p2")
    dv_ms, _t = hohmann(sim.planet(planet).a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    single.set_tanks(single.fuel_cap_kg)
    single.hold_kg = 0.0
    # N51 (V-19, dated re-pin -- the ONE-BOOK doctrine): the single-stage
    # intra charge is the kernel's ignition booking from the REAL full tank
    # (the whole tank rides the burn; the textbook inverse from dry+hold
    # under-counted it).
    expected1 = single.book_cluster_burn(
        single.dry_kg + single.hold_kg + single.fuel_cap_kg, dv_ms, 1.0
    )[1]
    assert sim.travel_to_planet("s1", tgt.id)
    assert single.state == "TRANSIT"
    assert single.fuel_kg == pytest.approx(single.fuel_cap_kg - expected1, abs=0.1)


def test_jettison_vents_hold_honestly() -> None:
    """Owner bug 2026-12-03 (cargo lock): a pioneer with a full hold and a
    full fleet used to deadlock forever. jettison vents cargo with honest
    ledger: the mass leaves, nothing appears anywhere else."""
    sim = _sim(bots=0)
    planet = str(sim._intel["planets"][0]["id"])
    ship = sim.spawn_ship("j1", "sol", planet, is_bot=False)
    ship.hold_kg = 137.5
    surface = sim.get_surface(ship.planet_id)
    depot_before = sum(surface.stored_kg.values())
    assert sim.jettison(ship.id)
    assert ship.hold_kg == pytest.approx(0.0)
    assert ship.last_result is None
    ev = [e for e in sim.drain_events() if e.get("event") == "CARGO_JETTISONED"]
    assert ev and ev[0]["kg"] == pytest.approx(137.5)
    # No mass teleported to the depot (vented cargo is gone for good).
    assert sum(surface.stored_kg.values()) == pytest.approx(depot_before)
    # Partial amount is clamped, empty hold refuses honestly.
    assert sim.jettison(ship.id, 50.0) is False
    assert ship.last_result == "nothing_to_jettison"
