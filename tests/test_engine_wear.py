"""PHYS stage 3 tests: engine resource (§6) and burn overheating (§13).

The drive is a real engine now: ships bank burn seconds and lose efficiency
past half the rated resource; drones take engine-part wear per hop, refuse to
fly when the drive is worn out, and pay real thermal consequences for their
burns (heat soak -> hours above the tightest component limit -> accelerated
wear). Fresh engines are exact: every pre-existing number holds at zero hours.
"""

import math

import pytest

from vnp_sim.engineering.assembly import Assembly
from vnp_sim.engineering.components import (
    ComponentSpec,
    radiator_capacity_w,
    tank_component,
)
from vnp_sim.engineering.drone import build_research_drone
from vnp_sim.engineering.materials import material
from vnp_sim.units.unit import (
    BODY_MASS_KG,
    DRONE_BURN_SOAK_J_PER_KG,
    DRONE_BUS_CP_J_K,
    DRONE_COOL_K_PER_TICK,
    DRONE_COOL_POWER_W,
    DRONE_ENGINE_WEAR_PER_DV_KMS,
    DRONE_FUEL_CAP_KG,
    DRONE_HOT_CLAMP_C,
    DRONE_HOT_WEAR_PARTS,
    DRONE_HOT_WEAR_PER_TICK,
    DRONE_UE_LOSS_MAX,
)
from vnp_sim.universe.propulsion import (
    ENGINES,
    UE_LOSS_MAX,
    ascent_dv_ms,
    burn_time_s,
    fuel_for_dv,
    landing_dv_ms,
    surface_burn_ticket_ignition,
    ue_degradation_factor,
)
from vnp_sim.universe.sim import (
    LOSS_LANDING,
    SimState,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)

# PHASE 3-D: the hop-carrying seed -- a CLOSE Sol pair an honest NTP rover
# can fly (Hohmann 3.83 km/s); the dearest pairs refuse (see test_drone_flights).
_HOP_SEED = 100


def _light_worlds(sim: SimState, pids: tuple[str, ...], g_ms2: float = 1.62) -> None:
    """V-12 fixture (2026-12-29): the honest Pewee rover drive (111 kN)
    lifts only from small-g worlds, and NO generated seed world is that
    light -- the hop scenes white-box the density down to Luna-like moons
    (the full note lives in tests/test_drone_flights.py)."""
    for pid in pids:
        p = sim.planet(pid)
        object.__setattr__(
            p, "density_kg_m3", p.density_kg_m3 * (g_ms2 / surface_gravity_ms2(p))
        )
        object.__setattr__(p, "gravity_ms2", g_ms2)


def _seed_depot(sim: SimState, planet_id: str, kg: float = 30_000.0) -> None:
    surface = sim.get_surface(planet_id)
    surface.stored_kg["ore"] = kg
    surface.stored_kg["silicates"] = kg


def _refuel_full(sim: SimState, planet_id: str, unit_id: str) -> float:
    """V-13 honest tank prep (2026-12-28), same as test_drone_flights:
    the rover's own depot plant is a 60 kWh/kg TRICKLE (a 24 t tank is a
    ~15-year solo project), so flight-prep tests endow the tank the way
    fleet logistics do -- the SHIP's line: a white-box grant that draws
    the depot 1:1 and books the export (the transfer semantics).
    """
    surface = sim.get_surface(planet_id)
    unit = surface.units[unit_id]
    need = unit.fuel_cap_kg - unit.fuel_kg
    stored = surface.stored_kg.get("ore", 0.0)
    take = max(0.0, min(need, stored))
    surface.stored_kg["ore"] = stored - take
    unit.fuel_kg += take
    surface.export_mass(take)
    return unit.fuel_kg

# ---------------- the resource model itself (§6) ----------------
def test_degradation_factor_is_exact_at_the_knots() -> None:
    rated = ENGINES["nuclear-pulse"].rated_burn_s
    assert ue_degradation_factor(0.0, rated) == 1.0
    assert ue_degradation_factor(0.5 * rated, rated) == pytest.approx(1.0)
    assert ue_degradation_factor(1.5 * rated, rated) == pytest.approx(1.0 - UE_LOSS_MAX)
    # Saturates: no infinite decay for an ancient drive.
    assert ue_degradation_factor(10.0 * rated, rated) == pytest.approx(1.0 - UE_LOSS_MAX)
    # Degenerate resource never divides by zero.
    assert ue_degradation_factor(1e9, 0.0) == 1.0


def test_burn_time_s_is_impulse_over_thrust() -> None:
    # t = dv * m0 / F: 10 km/s on 1100 kg at 15 kN.
    assert burn_time_s(10_000.0, 15_000.0, 1_100.0) == pytest.approx(
        10_000.0 * 1_100.0 / 15_000.0
    )
    assert burn_time_s(10_000.0, 0.0, 1_100.0) == 0.0


def test_ship_burn_hours_accumulate_on_every_burn() -> None:
    sim = SimState.create(42)
    sim.spawn_ship("probe-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["probe-1"]
    # the burn-hour ledger is family-agnostic: fly the pulse family explicitly
    ship.engine_name = "nuclear-pulse"
    ue_nom = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    assert ship.engine_s == 0.0 and ship.ue_ms == pytest.approx(ue_nom)
    stack = ship.dry_kg + ship.hold_kg
    planet = sim.planet(ship.planet_id)
    # [DATED RE-PIN -- N59 (canon §27.1, the hours' ONE-BOOK completion),
    # 2026-12-57]. History: N55 (2026-12-27) pinned the hours on the
    # POST-DRAW stack (t = dv*(m0-f)/F, t_land 1876.8553 s bit-exact) --
    # the honest mirror of what the kernel ACTUALLY banked then, with the
    # comment/code divergence registered as the N55 leftover. The N58
    # audit (scripts_n57/n58_burn_audit.py) measured the divergence on
    # every burn class: the landing under-banked -20.6%, the ascent
    # -15.3%, the flyby -15.2% against the V-19 doctrine (price ==
    # booking == debit == execution == hours == calendar on ONE ignition
    # basis). N59 moved the three diverging sites (deploy/recall/
    # _book_assist_transit) to capture the ignition mass BEFORE the draw;
    # the other classes were already ignition-based. The oracle now
    # reconstructs the DOCTRINE: t = dv * m0_ignition / F (the same m0
    # the ticket priced).
    ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
    m0_land = stack + ship.fuel_kg
    land_ticket = surface_burn_ticket_ignition(
        m0_land, low_orbit_speed_ms(planet), thrust_sur,
        surface_gravity_ms2(planet), ue_sur, stages_sur, phase="landing",
    )
    dv_land, _f_land = land_ticket  # the pool is not part of the hours form
    t_land = dv_land * m0_land / ship.thrust_n
    assert sim.deploy("probe-1") is True  # landing burn
    assert ship.engine_s == pytest.approx(t_land)
    # the rover craft took its transfer at deploy (a fuel line, not hours)
    transfer = next(
        e["fuel_transferred_kg"] for e in sim.drain_events()
        if e.get("event") == "ROVER_DEPLOYED"
    )
    # the recall boards the rover (its body mass rides again) and pumps
    # its tank back -- both ride the ascent's ignition stack; the depot
    # is empty in this scene, so the hold load and the ISRU line are 0.
    m0_asc = ship.dry_kg + BODY_MASS_KG + ship.hold_kg + ship.fuel_kg + transfer
    asc_ticket = surface_burn_ticket_ignition(
        m0_asc, low_orbit_speed_ms(planet), thrust_sur,
        surface_gravity_ms2(planet), ue_sur, stages_sur, phase="ascent",
    )
    dv_asc, _f_asc = asc_ticket  # N59: the ignition form
    t_asc = dv_asc * m0_asc / ship.thrust_n  # N59: the ignition form
    assert sim.recall("probe-1") is True  # ascent burn on top
    assert ship.engine_s == pytest.approx(t_land + t_asc)
    assert ship.engine_hours > 0.0


def test_worn_ship_drive_pays_more_for_the_same_hop() -> None:
    sim = SimState.create(42)
    sim.spawn_ship("probe-2", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["probe-2"]
    dry = ship.dry_kg + ship.hold_kg
    dv = 10_000.0
    fresh = ship.dv_budget_kms()
    # Push the drive past its resource: same tank, less delta-v, pricier burns.
    ship.engine_s = 1.5 * ship.engine.rated_burn_s
    worn = ship.dv_budget_kms()
    assert worn < fresh
    ue_nom = ENGINES["nuclear-pulse"].exhaust_velocity_ms
    assert fuel_for_dv(dry, dv, ship.ue_ms) > fuel_for_dv(dry, dv, ue_nom)


# ---------------- drone engine wear (§6) ----------------
def test_drone_hop_refused_when_engine_is_worn_out() -> None:
    sim = SimState.create(42)
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    unit.fuel_kg = DRONE_FUEL_CAP_KG
    part = unit.parts["engine"]
    unit.parts["engine"] = part.model_copy(update={"wear": 1.0, "failed": True})
    assert unit.engine_worn_out is True
    assert sim.drone_travel_to_planet(src, unit.id, dst) is False
    assert unit.last_result == "engine_worn_out"
    failed = [e for e in sim.drain_events() if e["event"] == "ACTION_FAILED"]
    assert failed and failed[0]["reason"] == "engine_worn_out"
    # No menu either: a grounded craft has nothing to choose from.
    assert sim.drone_hop_menu(src, unit.id) == []


def test_drone_effective_ue_degrades_with_engine_wear() -> None:
    sim = SimState.create(42)
    unit = sim.spawn_drone("sol-p1")
    # V-12 (2026-12-29): the rover's own roster row is Pewee (the ue the
    # degraded drive multiplies) -- no longer the ship-scale NERVA quad.
    from vnp_sim.units.unit import DRONE_ENGINE_NAME

    ue_nom = ENGINES[DRONE_ENGINE_NAME].exhaust_velocity_ms
    assert unit.effective_ue_ms == pytest.approx(ue_nom)
    part = unit.parts["engine"]
    unit.parts["engine"] = part.model_copy(update={"wear": 0.5})
    assert unit.effective_ue_ms == pytest.approx(ue_nom)
    unit.parts["engine"] = part.model_copy(update={"wear": 0.75})
    assert unit.effective_ue_ms == pytest.approx(ue_nom * (1.0 - 0.5 * DRONE_UE_LOSS_MAX))
    unit.parts["engine"] = part.model_copy(update={"wear": 1.0})
    assert unit.effective_ue_ms == pytest.approx(ue_nom * (1.0 - DRONE_UE_LOSS_MAX))


def test_drone_hop_prices_with_the_degraded_ue() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    dep = sim.planet("sol-p1")
    tgt = sim.planet("sol-p2")
    unit = sim.spawn_drone("sol-p1")
    fresh = sim.drone_hop_plan(dep, tgt, unit)
    part = unit.parts["engine"]
    unit.parts["engine"] = part.model_copy(update={"wear": 0.9})
    worn = sim.drone_hop_plan(dep, tgt, unit)
    assert fresh is not None and worn is not None
    assert worn.fuel_kg > fresh.fuel_kg


def test_drone_hop_banks_engine_wear_and_soaks_heat() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    _seed_depot(sim, src)
    _refuel_full(sim, src, unit.id)
    _unload_to_depot(sim, src, unit)  # fly light (the G0 loop mined on the way)
    unit.cargo["ore"] = 25.0
    # The bus tracks the heated envelope (floor..ambient), so the departure
    # temperature is whatever the pad loop left it at: capture it directly.
    t_before = unit.temp_c
    assert sim.drone_travel_to_planet(src, unit.id, dst) is True
    plan = sim.drone_hop_plan(sim.planet(src), sim.planet(dst), unit)
    flight = sim.drone_flights[unit.id]
    # Departure burns soaked the ascent+transfer heat into the bus.
    burned_departure_kg = plan.fuel_ascent_kg + plan.fuel_transfer_kg
    soak_k = burned_departure_kg * DRONE_BURN_SOAK_J_PER_KG / DRONE_BUS_CP_J_K
    assert flight.temp_depart_c == pytest.approx(t_before + soak_k, abs=2.0)
    assert flight.temp_depart_c > t_before + 40.0  # a real heat spike
    # Engine wear priced by the delivered dv (+ any hot soak on the drive).
    dv_kms = plan.dv_ascent_kms + plan.dv_transfer_kms + plan.dv_landing_kms
    assert unit.parts["engine"].wear >= DRONE_ENGINE_WEAR_PER_DV_KMS * dv_kms
    # Upper bound is structural: dv share + the hot-ticks share priced from
    # the ACTUAL departure temperature (the hotter the pad, the longer the
    # bus rides above the clamp -> the hot-wear part of the same event).
    hot_ticks = max(0.0, flight.temp_depart_c - DRONE_HOT_CLAMP_C) / DRONE_COOL_K_PER_TICK
    assert unit.parts["engine"].wear <= (
        DRONE_ENGINE_WEAR_PER_DV_KMS * dv_kms
        + hot_ticks * DRONE_HOT_WEAR_PER_TICK
        + 1e-9
    )
    # The arrival is resolved exactly: cooled to the cruise floor, plus the
    # landing burn's own soak (months of coast -> decay ~ 0).
    while sim.drone_flights:
        sim.step(5000, extra_active_planet=src)
    arrived = sim.get_surface(dst).units[unit.id]
    landing_k = flight.temp_landing_kg * DRONE_BURN_SOAK_J_PER_KG / DRONE_BUS_CP_J_K
    floor = build_research_drone().temperature_clamp_c()[0]
    assert arrived.temp_c == pytest.approx(floor + landing_k, abs=2.0)


def _unload_to_depot(sim: SimState, planet_id: str, unit) -> None:
    """Park the mined cargo at the depot (ledger-exact manual unload)."""
    surface = sim.get_surface(planet_id)
    for kind, kg in sorted(unit.cargo.items()):
        surface.stored_kg[kind] = surface.stored_kg.get(kind, 0.0) + kg
    unit.cargo.clear()


def test_hot_soak_wear_is_priced_by_the_hours_above_the_clamp() -> None:
    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    src, dst = "sol-p1", "sol-p2"
    unit = sim.spawn_drone(src)
    _seed_depot(sim, src)
    _refuel_full(sim, src, unit.id)
    # A daytime departure: ambient near its maximum (-10 C), so the ~60 K
    # spike pushes the bus above the 45 C clamp for a while. Noon is the tick
    # congruent to 360 mod 1440 -- walk there one tick at a time (a big warp
    # stride would leave the surface's own clock behind sim's).
    while sim.tick % 1440 != 360:
        sim.step(1, extra_active_planet=src)
    assert sim.get_surface(src).temperature_c == pytest.approx(-10.0)
    _unload_to_depot(sim, src, unit)  # fly light: the G0 loop mined on the way
    unit.temp_c = sim.get_surface(src).temperature_c
    before = {p: unit.parts[p].wear for p in DRONE_HOT_WEAR_PARTS}
    assert sim.drone_travel_to_planet(src, unit.id, dst) is True
    plan = sim.drone_hop_plan(sim.planet(src), sim.planet(dst), unit)
    peak = unit.temp_c
    excess = max(0.0, peak - DRONE_HOT_CLAMP_C)
    hot = DRONE_HOT_WEAR_PER_TICK * excess / DRONE_COOL_K_PER_TICK
    dv_kms = plan.dv_ascent_kms + plan.dv_transfer_kms + plan.dv_landing_kms

    def tol(x):
        return pytest.approx(x, abs=x * 0.05 + 1e-9)

    # chassis: burn wear + hot soak; engine: dv wear + hot soak; power: hot only.
    assert unit.parts["chassis"].wear - before["chassis"] == tol(0.002 + hot)
    assert unit.parts["engine"].wear - before["engine"] == tol(
        DRONE_ENGINE_WEAR_PER_DV_KMS * dv_kms + hot
    )
    assert unit.parts["power"].wear - before["power"] == tol(hot)
    assert excess > 0.0 and hot > 0.0  # warm-ground departures really overheat


# ---------------- surface thermal loop (§13) ----------------
def test_hop_fuel_split_matches_the_forward_burn_sequence() -> None:
    """The backward-telescoped shares equal the forward per-burn consumptions.

    Independent check: starting from the loaded stack, each burn consumes
    m_before*(1 - e^(-dv/ue)); the three forward consumptions must sum to the
    telescoped total and match the plan's shares (the heat attribution and
    the wear pricing both hang off these shares).
    """
    from vnp_sim.universe.sim import hohmann, star_mu

    sim = SimState.create(_HOP_SEED)
    _light_worlds(sim, ("sol-p1", "sol-p2"))
    dep, tgt = sim.planet("sol-p1"), sim.planet("sol-p2")
    unit = sim.spawn_drone("sol-p1")
    plan = sim.drone_hop_plan(dep, tgt, unit)
    from vnp_sim.units.unit import DRONE_ENGINE_NAME

    ue = ENGINES[DRONE_ENGINE_NAME].exhaust_velocity_ms
    thrust = ENGINES[DRONE_ENGINE_NAME].thrust_n
    m1 = BODY_MASS_KG
    dv_hoh, _ = hohmann(dep.a_au, tgt.a_au, star_mu(sim.stars["sol"]))
    # PHYS stage 10: the honest LANDING of the arrival stack (m1 + land_fuel,
    # the plan's own fixed point -- the descent happens LAST).
    land_fuel = m1 * math.expm1(LOSS_LANDING * low_orbit_speed_ms(tgt) / ue)
    for _ in range(200):
        dv_land = landing_dv_ms(
            low_orbit_speed_ms(tgt), m1 + land_fuel, thrust, surface_gravity_ms2(tgt)
        )
        new_lf = m1 * math.expm1(dv_land / ue)
        if abs(new_lf - land_fuel) < 1e-9:
            land_fuel = new_lf
            break
        land_fuel = new_lf
    dv_land = landing_dv_ms(
        low_orbit_speed_ms(tgt), m1 + land_fuel, thrust, surface_gravity_ms2(tgt)
    )
    # PHYS stage 9: the honest ascent of the stack the plan itself loads
    # (the fixed point must close on the plan's own ticket).
    dv_asc = ascent_dv_ms(
        low_orbit_speed_ms(dep),
        m1 + plan.fuel_kg,
        ENGINES[DRONE_ENGINE_NAME].thrust_n,
        surface_gravity_ms2(dep),
    )
    big_m = m1 + plan.fuel_kg  # the stack at the pad
    f_asc = big_m * (1.0 - math.exp(-dv_asc / ue))
    f_hoh = (big_m - f_asc) * (1.0 - math.exp(-dv_hoh / ue))
    f_land = (big_m - f_asc - f_hoh) * (1.0 - math.exp(-dv_land / ue))
    assert plan.fuel_ascent_kg == pytest.approx(f_asc, rel=1e-9)
    assert plan.fuel_transfer_kg == pytest.approx(f_hoh, rel=1e-9)
    assert plan.fuel_landing_kg == pytest.approx(f_land, rel=1e-9)
    assert f_asc + f_hoh + f_land == pytest.approx(plan.fuel_kg, rel=1e-9)
    # The ascent burns the heaviest stack: its share is the DV-smallest burn
    # but NOT the cheapest in propellant if evaluated at m1 (the old bug).
    assert plan.fuel_ascent_kg > m1 * math.expm1(dv_asc / ue)


def test_surface_cools_hot_bus_and_wears_it_while_above_the_clamp() -> None:
    sim = SimState.create(42)
    pid = "sol-p1"
    surface = sim.get_surface(pid)
    unit = sim.spawn_drone(pid)
    unit.temp_c = 80.0
    temps = []
    for _ in range(1200):
        surface.advance(surface.tick + 1)
        temps.append(unit.temp_c)
    # The bus cooled from 80 C down into the heated envelope (floor -20 C;
    # the pad target is max(floor, ambient) in [-20, -10]).
    assert temps[0] > temps[-1]
    assert temps[-1] == pytest.approx(-20.0, abs=0.5)
    # It took hot-soak wear on the way down (started 35 K above the clamp).
    assert unit.parts["chassis"].wear > 0.0
    # No new THERMAL wear once below the clamp: park the rover (a Wait
    # action) so only thermal physics acts during the measured window --
    # driving around would add legitimate chassis movement wear.
    from vnp_sim.units.actions import Wait

    unit.queue = []
    unit.current = Wait(ticks=150)
    unit.action_ticks_left = 150
    chassis = unit.parts["chassis"].wear
    for _ in range(100):
        surface.advance(surface.tick + 1)
    assert unit.parts["chassis"].wear == pytest.approx(chassis, abs=1e-12)


def test_thermal_constants_come_from_the_reference_assembly() -> None:
    ref = build_research_drone()
    _lo, hi = ref.temperature_clamp_c()
    assert DRONE_HOT_CLAMP_C == pytest.approx(hi)
    rad_area = sum(c.area_m2 for c in ref.components if c.kind == "radiator")
    assert DRONE_COOL_POWER_W == pytest.approx(radiator_capacity_w(rad_area), rel=1e-3)
    assert DRONE_BUS_CP_J_K == pytest.approx(6_000.0 * 700.0)
    # Sanity: the dearest hop must actually overheat the bus in warm weather
    # (the 6 t reference craft burns ~9 t of propellant departing p1->p2).
    soak = 9_000.0 * DRONE_BURN_SOAK_J_PER_KG / DRONE_BUS_CP_J_K
    assert soak > 60.0  # ~69 K over ambient: past the 45 C clamp on warm ground


# ---------------- mission compatibility (§5, stage 2 cont.) ----------------
def _drone_without(kind: str) -> Assembly:
    ref = build_research_drone()
    comps = [c for c in ref.components if c.kind != kind]
    # Keep the mass budget closed: hand the freed mass to the hull.
    delta = ref.dry_mass_kg - sum(c.mass_kg for c in comps)
    comps = [
        (
            ComponentSpec(
                cid=c.cid, kind=c.kind, label=c.label, material=c.material,
                mass_kg=c.mass_kg + delta, power_draw_w=c.power_draw_w,
                heat_w=c.heat_w, temp_min_c=c.temp_min_c, temp_max_c=c.temp_max_c,
                thrust_n=c.thrust_n, exhaust_velocity_ms=c.exhaust_velocity_ms,
                propellant_capacity_kg=c.propellant_capacity_kg,
                rated_pressure_mpa=c.rated_pressure_mpa, area_m2=c.area_m2,
                efficiency=c.efficiency, capacity_kwh=c.capacity_kwh,
                cargo_cap_kg=c.cargo_cap_kg, extra=dict(c.extra),
            )
            if c.kind == "hull"
            else c
        )
        for c in comps
    ]
    return Assembly(
        name="stripped-drone",
        components=comps,
        mission_dv_kms=ref.mission_dv_kms,
        propellant_kg=ref.propellant_kg,
        extra_checks=dict(ref.extra_checks),
    )


def test_reference_drone_carries_antenna_and_heat_shield() -> None:
    ref = build_research_drone()
    kinds = {c.kind for c in ref.components}
    assert "antenna" in kinds and "heatshield" in kinds
    assert ref.validate() == []
    # The pinned craft numbers survive the new components (hull closes budget).
    assert ref.dry_mass_kg == pytest.approx(6_000.0)
    assert ref.propellant_capacity_kg == pytest.approx(24_000.0)


def test_validator_demands_heat_shield_for_landing_missions() -> None:
    v = _drone_without("heatshield").validate()
    codes = {x.code for x in v}
    assert "no_heatshield" in codes


def test_validator_demands_antenna_for_comms() -> None:
    v = _drone_without("antenna").validate()
    assert {x.code for x in v} >= {"no_antenna"}


def test_validator_demands_star_tracker_for_interstellar() -> None:
    ref = build_research_drone()
    stripped = Assembly(
        name="deep-space",
        components=ref.components,
        mission_dv_kms=ref.mission_dv_kms,
        propellant_kg=ref.propellant_kg,
        extra_checks={"interstellar": True, "landing": False, "comms": False},
    )
    assert {x.code for x in stripped.validate()} >= {"no_sensor"}


def test_compatibility_flags_default_off_for_legacy_designs() -> None:
    """A plain tank+frame assembly (no flags) validates without new demands."""
    a = Assembly(
        name="bare",
        components=[
            tank_component("t", 100.0, 1.0, material("Ti-6Al-4V")),
        ],
        mission_dv_kms=0.0,
    )
    codes = {x.code for x in a.validate()}
    assert "no_heatshield" not in codes and "no_antenna" not in codes
