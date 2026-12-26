"""Э9 (TZ-SIM-DEEPENING §5, PHASE 3-S): the solar sail as a stage family.

Pinned here:
- the catalog numbers are REAL hardware: one module = 10 IKAROS wings
  (1960 m2), thrust at 1 AU = 2*P*A*R/c with the measured reflectivity
  class R = 0.85, TRL 9 (flew: IKAROS 2010, NEA Scout 2022), tier 1;
- the sail carries NO reaction mass: every fuel formula returns exactly 0
  for its infinite ue (the ticket for a designed sail+cruise stack prices
  only the other stages' propellant);
- the thrust is the LOCAL photon pressure: it scales with the inverse
  square of the craft's station (planet_a_au) and every non-sail family
  keeps the exact legacy thrust (factor 1.0);
- the mutation ladder NEVER draws the sail (the wing lives in the design
  channel, TZ §5) -- 500 seeded mutations never produce it;
- the design channel CAN propose it: apply_design accepts a sail cruise
  stage, the child spawns, its bench (a deployment test) draws no
  propellant, and the mixed stack flies its hop;
- the refusal branches are honest: a sail bus cannot land (the surface
  ticket refuses) and the interstellar cruise is capped at the demonstrated
  0.5 km/s mission dv band;
- JSON safety: a sail ship's views publish null (not Infinity) for the
  ue/dv-budget fields; every finite field keeps the exact legacy number.
"""

from __future__ import annotations

import json
import math
import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    CRUISE_CAP_MS,
    SAIL_FAMILY,
    engine,
    fuel_for_dv,
    staged_fuel_for_dv_seq,
    surface_burn_ticket,
)
from vnp_sim.universe.sim import SimState

SEED = 20261212
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _sail_bus_genome(
    fuel_frac: float = 2.0, bus: str = "chemical"
) -> Genome:
    """A designed two-stage stack: sail cruise + a landing bus.

    Night 23 (N23-2): fuel_frac is a parameter -- the honest landing
    reserve (the BUS stage's ticket) showed the old close-pair flight was
    a stranding artifact pinned as success; the wings/mixture substance
    now flies the long route with an honest tank (see the S-5 pin).

    N53 (V-19, dated): the bus family is a parameter -- the CHEM bus can
    no longer fly ANY battery route under the fly book (measured): the
    p1 -> p3 route sits at x = dv/ue = 11,025/4,420 = 2.49 -- past the
    single-tank chemical corner (the self-consistent pool would need
    >= 15 Mt: 0.95T >= 0.9175 x (260k + T) + the reserve), and the
    p1 -> p2 route is refused by the honest landing TWR at p2's g = 7.15
    (the loaded-mass bar the old load-form ticket already refused).  The
    NTP bus keeps the whole wings/mixture substance (the sail's ZERO
    flow weight, the real-flow family paying the ticket) on the same
    route at x = 1.26 (the corner T ~ 1.33 Mt, fuel_frac 3.0)."""
    return Genome(
        engine_name=SAIL_FAMILY,
        stages=2,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.7,
        engines=2,
        stage_engines=(SAIL_FAMILY, bus),
        # B-2/N32 (dated reason): the sail has ZERO propellant flow (the
        # free-thrust family) -- under live tanks the ENTIRE mixture
        # ticket debits the CHEM BUS tank, so the bus must own nearly the
        # whole tank: (0.05, 0.95). The mixture/ue/hours pins are share-
        # independent; the honest deficit rule now refuses the old 0.5/0.5
        # split (the bus tank could never carry the ticket it alone pays).
        stage_fuel_frac=(0.05, 0.95),
        traits=dict(TRAITS),
    )


# --- the catalog is real hardware -----------------------------------------------


def test_catalog_numbers_come_from_the_photon_formula():
    sail = engine(SAIL_FAMILY)
    area_m2 = 10 * 196.0  # 10 IKAROS wings
    reflectivity = 0.85
    p_w_m2 = 1361.0  # the solar constant the TZ formula names
    c_ms = 2.99792458e8
    expected_n = 2.0 * p_w_m2 * area_m2 * reflectivity / c_ms
    assert abs(sail.thrust_n - expected_n) < 1e-4  # ~15.1 mN
    assert sail.trl == 9 and sail.buildable and sail.tier == 1
    assert sail.engine_mass_kg > 0.0  # the hull budget pays the wings
    assert sail.power_kw == 0.0  # Э8: no electric demand
    assert math.isinf(sail.exhaust_velocity_ms)  # no reaction mass at all
    assert sail.name in CRUISE_CAP_MS  # the demonstrated-band cap is set


def test_zero_propellant_in_every_fuel_formula():
    sail = engine(SAIL_FAMILY)
    assert fuel_for_dv(300_000.0, 8_000.0, sail.exhaust_velocity_ms) == 0.0
    # a designed sail-cruise + chemical-bus stack: the sequential ticket is
    # dominated by the sail's zero-propellant dv (the bus pays its share)
    fuel = staged_fuel_for_dv_seq(
        300_000.0,
        2_000.0,
        (sail.exhaust_velocity_ms, 4_420.0),
        (0.5, 0.5),
    )
    assert 0.0 <= fuel < 1.0  # bookkeeping dust, not propellant


# --- thrust f(r) ----------------------------------------------------------------


def test_sail_thrust_scales_with_the_station():
    sim = _sim()
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False, genome=_sail_bus_genome())
    ship = sim.ships["S-1"]
    assert SAIL_FAMILY in ship.stage_families
    ship.planet_a_au = 1.0
    t_1au = ship.stage_thrust_n(0)
    ship.planet_a_au = 0.5
    t_half_au = ship.stage_thrust_n(0)
    ship.planet_a_au = 2.0
    t_2au = ship.stage_thrust_n(0)
    assert abs(t_half_au / t_1au - 4.0) < 1e-9  # inverse square
    assert abs(t_2au / t_1au - 0.25) < 1e-9
    # the chemical bus stage is NEVER scaled (its factor is exactly 1.0)
    ship.planet_a_au = 2.0
    chem = engine("chemical")
    assert abs(
        ship.stage_thrust_n(1) / (chem.thrust_n * ship.stage_alive_modules(1)) - 1.0
    ) < 1e-12


def test_non_sail_families_keep_the_legacy_thrust():
    sim = _sim()
    sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["C-1"]
    ship.planet_a_au = 5.0  # even far out: a non-sail craft is unscaled
    chem = engine(ship.engine_name)
    assert ship.thrust_n == chem.thrust_n * ship.alive_module_count()
    assert ship.thrust_flux_factor() == 1.0


def test_station_radius_set_at_spawn_and_arrival():
    sim = _sim()
    sim.spawn_ship("S-2", "alpha-cen", "alpha-cen-p1", is_bot=False)
    a_spawn = sim.planet("alpha-cen-p1").a_au
    assert sim.ships["S-2"].planet_a_au == a_spawn
    sim.spawn_ship("S-3", "alpha-cen", "alpha-cen-p1", is_bot=False)
    sim.ships["S-3"].set_tanks(sim.ships["S-3"].fuel_cap_kg)
    sim.travel_to_planet("S-3", "alpha-cen-p2")
    sim._arrive(sim.ships["S-3"])  # the scheduled arrival callback
    assert sim.ships["S-3"].planet_a_au == sim.planet("alpha-cen-p2").a_au


# --- the design channel and the refusals ----------------------------------------


def test_mutation_never_draws_the_sail():
    import random

    from vnp_sim.universe.bots import DeterministicRng

    tech = 4  # everything unlocked: the ladder still refuses the sail
    rng = DeterministicRng(random.Random(SEED))
    parents = (
        Genome.seed_genome(),
        Genome(
            engine_name="nuclear-thermal",
            stages=2,
            dry_kg=260_000.0,
            rover_count=2,
            fuel_frac=2.0,
            hold_frac=1.7,
            engines=2,
            stage_engines=("nuclear-thermal", "chemical"),
            stage_fuel_frac=(0.5, 0.5),
            traits=dict(TRAITS),
        ),
    )
    for i in range(500):
        child = parents[i % 2].mutate(rng, tech)
        assert child.engine_name != SAIL_FAMILY
        assert SAIL_FAMILY not in child.stage_engines


def test_design_channel_proposes_the_sail_and_the_child_is_born():
    """The birth guarantee (as-built pricing) accepts a sail cruise stage
    with a chemical landing bus -- on a world the bus can honestly lift
    from (sol-p1, g 2.5). A heavy birth world (alpha-cen-p1, g 10.1)
    honestly refuses the same design (the guarantee's too_heavy branch) --
    the design channel must design FOR the birth world, exactly like a
    real launch provider."""
    sim = _sim()
    sim.spawn_ship("M-1", "sol", "sol-p1", is_bot=False)
    mother = sim.ships["M-1"]
    design = mother.genome.as_dict()
    design["engine"] = SAIL_FAMILY
    design["stages"] = 2
    design["stage_engines"] = [SAIL_FAMILY, "chemical"]
    # B-1 (canon 21.4, 2026-12-49): the deliberate legacy declaration -- a
    # kinds-less designed proposal refuses design_requires_substance now
    # (the sail burns nothing; the chemical bus declares storable explicitly)
    design["stage_tank_kinds"] = ["storable", "storable"]
    clamped = sim.apply_design(mother, design)
    assert clamped.stage_engines[0] == SAIL_FAMILY  # accepted at tier <= tech
    mother.hold_kg = mother.hold_cap_kg  # pay for the print honestly
    mother.set_tanks(mother.fuel_cap_kg)
    assert sim.build_child("M-1", design=design) is True
    kids = [s for s in sim.ships.values() if s.gen == mother.gen + 1]
    assert kids, "the designed sail stack was built"
    child = kids[-1]
    assert child.stage_families[0] == SAIL_FAMILY
    assert child.stage_families[1] == "chemical"
    built = [
        e
        for e in sim.drain_events()
        if e.get("event") == "SHIP_BUILT" and e.get("child_id") == child.id
    ]
    assert built and built[-1]["bench_complete"] is True
    # the experiment ledger: a NEW proven configuration (Э2) -- the sail
    # blueprint was never built before
    assert built[-1]["experiment_novel"] is True


def test_sail_cruise_stage_flies_and_spends_the_wings():
    """CORE-1 variant A re-pin (2026-12-16, TZ-SIM-DEEPENING §16): the
    whole attached cluster fires the hop (the Э6 credit pins below stay) --
    so the ticket prices by the FLOW MIXTURE of the firing set, not by the
    cruise family's ue alone. The old zero-propellant result for the MIXED
    stack was exactly the CORE-1 §2.4 contradiction ("the ue of ONE family
    draws the propellant TWO families burn"): the chem bus banked hours and
    took the service credit while paying nothing. The honest physics: the
    sail stage contributes thrust with ZERO flow (ue = inf -> zero flow
    weight), the chem bus contributes its real flow -- the mixture ue is
    ue_chem lifted by the sail's free-thrust share, and the hop costs the
    bus's honest propellant. The PURE-sail craft keeps the free hop (pinned
    by test_interstellar_cruise_capped_at_the_demonstrated_band: plan fuel
    0.0 -- zero flow weight, the ticket is zero). The honest class-C cost
    of the photon field stays thrust TIME, not other families' fuel."""
    # Night 23 (N23-2): the old flight to alpha-cen-p2 was a stranding
    # artifact -- the chemical bus cannot deorbit a probe-mass stack at
    # p2's g = 7.15 m/s2 and the old cruise-ue reserve (sail: ue=inf, ZERO
    # fuel) waved the hop through. The honest gate lands only on p3
    # (g = 1.91) and the LONG route (dv ~11 km/s) needs a 1.8 Mt tank --
    # the same wings/mixture substance on an honestly affordable flight.
    # N42 (V-18) re-pin 2026-12-24: the honest ATOMIC book ends the
    # virtual-staging discount -- the same route now needs ~2.9 Mt of bus
    # propellant (fuel_frac 6.0 -> 8.0; the ticket's own numbers are
    # fuel-frac-independent, the N32 note).
    # N53 (V-19, dated): the FLY book prices from the REAL stack -- the
    # chem bus's x = 2.49 is past the single-tank corner for ANY tank
    # (see _sail_bus_genome); the NTP bus flies the same route at frac 3.0
    # (measured: the ticket 1,155,280.6 kg, the mixture ue 8,720.0006).
    sim = _sim()
    sim.spawn_ship("S-5", "alpha-cen", "alpha-cen-p1", is_bot=False,
                   genome=_sail_bus_genome(
                       fuel_frac=3.0, bus="nuclear-thermal"
                   ))
    ship = sim.ships["S-5"]
    ship.set_tanks(ship.fuel_cap_kg)
    fuel_before = ship.fuel_kg
    # N42 (V-18) re-pin: the ticket is priced by the mixture AT IGNITION --
    # the honest 2.9-Mt burn ages the chem modules (ue degrades with the
    # banked hours), so a POST-flight mixture read is a DIFFERENT engine;
    # the booking priced the fresh one (the same discipline as the
    # alive-at-ignition power pin in test_burn_power).
    ue_at_ignition = ship.burn_ue_eff_ms(None, 1.0)
    assert sim.travel_to_planet("S-5", "alpha-cen-p3") is True
    # the sail's free-thrust share lifts the mixture ue above the bus ue:
    # ue_eff = (F_sail + F_bus) / (F_bus / ue_bus) exactly
    f_sail = ship.stage_thrust_n(0)
    f_bus = ship.stage_thrust_n(1)
    ue_bus = ship.stage_ue_ms(1)
    assert ship.burn_ue_eff_ms(None, 1.0) == pytest.approx(
        (f_sail + f_bus) / (f_bus / ue_bus), rel=1e-12
    )
    assert ship.burn_ue_eff_ms(None, 1.0) > ue_bus
    # the fuel spent is the honest mixture-priced ATOMIC ticket (N42/V-18
    # re-pin 2026-12-24: the mixture equation -- no virtual-staging
    # credit; the bus's flow share is the whole ticket, exactly what the
    # debit charges).  N53 (V-19): the FLY form from the REAL stack at
    # departure (the whole tank rides the burn; measured: 1,155,280.6 kg).
    from vnp_sim.universe.orbits import hohmann, star_mu
    from vnp_sim.universe.propulsion import ignition_burn_kg

    dep = sim.planet("alpha-cen-p1")
    mu = star_mu(sim.stars[dep.star_id])
    dv_ms, _ = hohmann(dep.a_au, sim.planet("alpha-cen-p3").a_au, mu)
    ticket = ignition_burn_kg(
        ship.dry_kg + ship.hold_kg + fuel_before, dv_ms, ue_at_ignition,
    )
    spent = fuel_before - ship.fuel_kg
    assert spent > 0.0  # the bus's firing is no longer free
    assert spent == pytest.approx(ticket, rel=1e-9)
    # the whole attached cluster fired the booked burn (Э6 ledger)
    assert sim.engine_service_record.get("nuclear-thermal", 0) >= 1
    assert sim.engine_service_record.get(SAIL_FAMILY, 0) >= 1


def test_sail_mixed_stack_long_hop_refuses_honest_fuel():
    """The honest counterpart of the old zero-fuel pin: the same sail+chem
    stack on the LONG route (p1 -> p3, dv 11 km/s) needs the bus's real
    propellant -- past the stock tank (0.9 Mt) -- and refuses
    not_enough_fuel instead of flying free. The photon field does not buy
    another family's propellant. [N42/V-18: the honest atomic price is
    ~2.9 Mt -- the refusal class only grew; the pin stands.]"""
    sim = _sim()
    sim.spawn_ship("S-6", "alpha-cen", "alpha-cen-p1", is_bot=False,
                   genome=_sail_bus_genome())
    ship = sim.ships["S-6"]
    ship.set_tanks(ship.fuel_cap_kg)
    assert sim.travel_to_planet("S-6", "alpha-cen-p3") is False
    assert ship.last_result == "not_enough_fuel"
    assert ship.fuel_kg == ship.fuel_cap_kg  # nothing burned on the refusal


def test_sail_bus_cannot_land_honest_refusal():
    sail = engine(SAIL_FAMILY)
    # any realistic world: the photon-pressure TWR cannot arrest the fall
    ticket = surface_burn_ticket(
        260_000.0, 300.0, sail.thrust_n * 3, 1.5, sail.exhaust_velocity_ms,
        1, phase="landing",
    )
    assert ticket is None  # the honest refusal branch (landing_impossible)


def test_interstellar_cruise_capped_at_the_demonstrated_band():
    from vnp_sim.universe.sim import hop_cruise_ms, plan_travel

    assert hop_cruise_ms("sol", "alpha-cen", SAIL_FAMILY) == 500.0
    sim = SimState.create(seed=SEED)
    sol = sim.stars["sol"]
    ac = sim.stars["alpha-cen"]
    plan = plan_travel(sol, ac, SAIL_FAMILY)
    assert plan.fuel_kg == 0.0  # no propellant, ever
    # and the honest research result: decades-centuries per hop at 0.5 km/s
    assert plan.duration_years > 1000.0


def test_sail_ship_views_are_json_safe():
    sim = _sim()
    sim.spawn_ship("S-4", "sol", "sol-p1", is_bot=False, genome=_sail_bus_genome())
    ship = sim.ships["S-4"]
    d = ship.genome.as_dict()
    assert d["exhaust_velocity_kms"] is None  # not Infinity
    view = ship.to_view(sim.tick, sim)
    assert view["exhaust_velocity_kms"] is None
    assert view["ue_effective_kms"] is None
    assert view["dv_budget_kms"] is None
    # the whole view serializes through a strict JSON round trip
    text = json.dumps(view)
    assert "Infinity" not in text and "NaN" not in text
