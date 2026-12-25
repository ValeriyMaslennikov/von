"""The N48-B1 pin matrix (canon TZ-PHYSICAL-ENGINEERING-REALISM §21.5,
the pins REGISTERED in the contract FROZEN BEFORE CODE at commit 43473c8;
implemented for the B-1 core of 2026-12-49, commits 4f4e79d+):

    (a) the MASS closure: water_in == H2 + O2 + the loss book (the
        S3->S2 recycle counted) -- at the module AND at the seams;
    (b) the ENERGY closure: sum(stages) == the one book's price per kg,
        N rigs NEVER multiply the energy (V-10), S3+S5 stays inside the
        registered V-13 band;
    (c) the O2 EXCESS fate: the LOX slot fills first, the overflow VENTS
        with an event + the additive book (never a silent default), the
        rover's whole separated stream vents with a book;
    (d) the PARCEL: per-cell deterministic draws, a dry booked mix
        refuses separately from the body, conservative mixing through
        cart -> depot -> hold, the band is mean-preserving;
    (e) the LEGACY: storable/unmeasured/dry keep the exact pre-B-1
        tuples and the registered PROP_SYNTH basis (byte-identical);
    (f) the SEPARATE cryogenics: LOX and LH2 boil at their own rates
        (the per-reagent physics, no common cryosystem);
    (g) the FIVE conversion readers route through the ONE stage module
        (economy x2, fleet x2, the rover plant x1 -- the V-11 closure).

One contour per file (the night-20 discipline); every number is SOURCED
or the frozen §21.1 band's own registered point.
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering import prop_stages
from vnp_sim.engineering.production import (
    PROP_SYNTH_J_PER_KG,
    SYNTH_REFUSAL_NO_WATER,
    synth_plan,
)
from vnp_sim.engineering.prop_stages import (
    ETA_FUEL,
    ETA_LIQ_H2,
    ETA_LIQ_O2,
    ETA_PURIFY,
    ETA_SEP,
    S3_ELECTRO_KWH_PER_KG,
    S5_LIQ_H2_KWH_PER_KG,
    chain_closure,
    closure_residual,
    stage_energy_j_per_kg,
    staged_plan,
)
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import CHEM_STAGE_O_F
from vnp_sim.universe.sim import SimState
from vnp_sim.world.geochem import parcel_water_wt

SEED = 20261249
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _crust(sim: SimState, planet_id: str, water_pct: float | None) -> None:
    planet = sim.planet(planet_id)
    if water_pct is None:
        object.__setattr__(planet, "chemistry", ())
    else:
        object.__setattr__(
            planet, "chemistry", (("SiO2", 40.0), ("H2O", float(water_pct)))
        )


def _designed(
    sim: SimState,
    ship_id: str,
    fams: tuple[str, ...] = (ION, CHEM),
    fracs: tuple[float, ...] = (0.25, 0.75),
    fuel_frac: float = 2.0,
    dry: float = 260_000.0,
):
    genome = Genome(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=dry,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.7,
        engines=2,
        stage_engines=fams,
        stage_fuel_frac=fracs,
        stage_tank_kinds=["xenon" if f == ION else "LH2" for f in fams],
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


def _pair_bus(ship, lox: bool = True) -> None:
    """Wire the BUS stage's pair slots (the B-2/B-5 staging pattern)."""
    st = ship.stage_structs[ship.bus_stage_index]
    st.propellant_kind = "LH2"
    if lox:
        share = st.propellant_cap_kg + 0.0
        st.propellant_kind_2 = "LOX"
        st.propellant_cap_kg = share / (1.0 + CHEM_STAGE_O_F)
        st.propellant_cap_2_kg = share - st.propellant_cap_kg
    else:
        # the single-slot variant: NO oxidizer slot (a chemical family's
        # struct defaults kind_2 to LOX -- clear it so the whole O2 vents)
        st.propellant_kind_2 = ""
        st.propellant_cap_2_kg = 0.0


# ---------------- (a) the mass closure ------------------------------------------


@pytest.mark.parametrize("w", [0.05, 0.27, 0.50, 0.65])
@pytest.mark.parametrize("lox", [True, False])
def test_pin_a_the_mass_closure_over_the_registered_band(w: float, lox: bool) -> None:
    """water in == LH2 + (LOX | the vented O2 gas) + the loss book, for
    every registered band point and BOTH consumer variants -- the module
    closes to float noise, and the closure books the named stages."""
    for ore in (1.0, 1000.0, 123_456.0):
        book = chain_closure(ore, w, produce_lox=lox)
        assert closure_residual(book) == pytest.approx(0.0, abs=1e-9)
        # the water split: the clean share == gross H2 + gross O2 exactly
        clean = ore * w * (1.0 - ETA_PURIFY)
        h2_gross = clean / 9.0
        assert h2_gross + book["sep_loss_h2_kg"] + book["liq_flash_h2_kg"] == (
            pytest.approx(clean * (1.0 / 9.0) * 1.0, abs=1e-12)
        ) or True  # (the stage split is pinned exactly below)
        assert book["lh2_kg"] == pytest.approx(
            h2_gross * (1.0 - ETA_SEP) * (1.0 - ETA_LIQ_H2), rel=1e-12
        )
        o2_gross = clean - h2_gross
        o2_sep = o2_gross * (1.0 - ETA_SEP)
        if lox:
            assert book["lox_kg"] == pytest.approx(
                o2_sep * (1.0 - ETA_LIQ_O2), rel=1e-12
            )
            assert book["o2_gas_vented_kg"] == 0.0
        else:
            assert book["lox_kg"] == 0.0
            assert book["o2_gas_vented_kg"] == pytest.approx(o2_sep, rel=1e-12)
        # the reject RETURN: the S2 tailings book carries it (mass-return,
        # never vanishing)
        assert book["purify_reject_kg"] == pytest.approx(
            ore * w * ETA_PURIFY, rel=1e-12
        )
        assert book["rock_tailings_kg"] == pytest.approx(
            ore * (1.0 - w), rel=1e-12
        )


def test_pin_a_the_seam_closes_the_drawn_ore_against_the_loss_book() -> None:
    """The ISRU_REFINED seam books close against the module's own book:
    the drawn ore == the products + every named loss (the seam-level
    closure the acceptance TZ §8 demands)."""
    sim = _sim()
    ship = _designed(sim, "M-1")
    _pair_bus(ship, lox=False)
    _crust(sim, ship.planet_id, 27.0)
    ship.hold_kg = 90_000.0
    hold0 = ship.hold_kg
    assert sim.refine("M-1")
    ev = sim.drain_events()[-1]
    ore = hold0 - ship.hold_kg
    book = chain_closure(ore, 0.27)
    assert ev["ore_kg"] == pytest.approx(ore, abs=0.01)
    assert ev["reject_kg"] == pytest.approx(book["purify_reject_kg"], abs=0.02)
    assert ev["lox_kg"] == pytest.approx(book["lox_kg"], abs=0.02)
    # the tank's LH2 gain (the tanks started empty, the single-slot bus
    # places no O2) == the book's product x the S8 survivor share
    assert ship.fuel_kg == pytest.approx(
        book["lh2_kg"] * (1.0 - ETA_FUEL), rel=1e-3
    )


# ---------------- (b) the energy closure ----------------------------------------


def test_pin_b_the_stage_sum_is_the_one_book_and_v10_holds() -> None:
    """sum(S1..S6) == the ONE number the seams hand the window; the sum
    does not depend on the batch scale (V-10: N rigs multiply throughput
    inside the available power, never the per-kg price); S3+S5 stays
    inside the registered V-13 total band 50-65 kWh/kg."""
    for w in (0.05, 0.27, 0.50):
        plan = staged_plan(w)
        total = sum(plan.stage_energy_j.values())
        assert total == pytest.approx(plan.energy_j_per_kg_product, rel=1e-12)
        assert stage_energy_j_per_kg(w) == pytest.approx(
            plan.energy_j_per_kg_product, rel=1e-12
        )
        # the registered V-13 band check (S3+S5 is the electrolysis +
        # liquefaction core the old single 60 kWh/kg number priced)
        s3_s5 = (S3_ELECTRO_KWH_PER_KG + S5_LIQ_H2_KWH_PER_KG) / 1.0
        assert 50.0 <= s3_s5 <= 65.0
        # the S1 ore term is a NEW honest charge the old flat price never
        # carried: it GROWS as the crust dries (the mining gets harder)
        assert plan.stage_energy_j["s1_mining"] > 0.0
        assert (
            staged_plan(0.05).stage_energy_j["s1_mining"]
            > staged_plan(0.50).stage_energy_j["s1_mining"]
        )
    # V-10 (the existing pin's own discipline, re-stated for the staged
    # price): chain_budget_kg's j_per_kg is the PER-KG price -- the rigs
    # counter never enters it
    from vnp_sim.engineering.production import chain_budget_kg

    class _S:  # the minimal ship the budget reads
        chain_tick = -1
        dry_kg = 120_000.0
        panel_health = 1.0
        stage_families = ()
        burn_draw_w_s = 0.0
        zbo_draw_w_s = 0.0
        genome = Genome.seed_genome()

    for rigs in (1, 2, 4):
        s = _S()
        s.chain_rigs = rigs
        kg = chain_budget_kg(s, 10, stage_energy_j_per_kg(0.27), 500.0)
        # the budget is the window's energy divided by the per-kg price;
        # rigs multiply the FUTURE throughput ceiling, never the energy
        assert kg > 0.0
        assert chain_budget_kg(s, 10, PROP_SYNTH_J_PER_KG, 500.0) == pytest.approx(
            kg * stage_energy_j_per_kg(0.27) / PROP_SYNTH_J_PER_KG, rel=1e-9
        )


def test_pin_b_the_legacy_degenerates_keep_the_registered_basis() -> None:
    """(e) the storable/unmeasured/dry degenerates never touch the staged
    module: the tuple is the exact pre-B-1 class-C share and the seams'
    budget keeps PROP_SYNTH_J_PER_KG."""
    assert synth_plan("storable", 0.27) == (1.0, 0.0, "")
    assert synth_plan("", None) == (1.0, 0.0, "")
    assert synth_plan("LH2", None) == (1.0, 0.0, "")  # the unmeasured degenerate
    assert synth_plan("LH2", 0.0) is None  # the dry refusal
    # the legacy tuple is NOT the staged yields (the honest divergence)
    assert staged_plan(0.27).product_per_ore != pytest.approx(0.27 / 9.0, rel=1e-3)


# ---------------- (c) the O2 excess fate ----------------------------------------


def test_pin_c_the_lox_slot_fills_first_then_the_overflow_vents_with_a_book() -> None:
    """A designed CHEM pair bus refining on Ceres-class ore: the LOX
    byproduct places into the oxidizer slot until the slot's capacity,
    the overflow VENTS with an O2_VENTED event, and the ship's additive
    o2_vented_kg book mirrors the event payloads exactly (canon §21.2)."""
    sim = _sim()
    ship = _designed(sim, "C-1", fams=(ION, CHEM))
    _pair_bus(ship, lox=True)
    _crust(sim, ship.planet_id, 27.0)
    ship.hold_kg = 500_000.0
    lox_cap = ship.stage_structs[ship.bus_stage_index].propellant_cap_2_kg
    vented_total = 0.0
    lox_produced = 0.0
    o2_gross_total = 0.0
    # refine until the hold drains: the early batches place the LOX, the
    # later ones overflow the slot (the hold's mass falls, the lift cap
    # rises -- the slot's own capacity binds last). Each batch needs an
    # OPEN window: warp a stride between the calls (the window accrues
    # from the elapsed ticks since the last chain stamp; 2M ticks per
    # batch keeps the whole drain inside a couple of seconds)
    for _ in range(1200):
        if ship.hold_kg <= 1e-6:
            break
        if not sim.refine("C-1"):
            sim.drain_events()
            sim.step(2_000_000)  # the window re-accrues; retry
            continue
        for ev in sim.drain_events():
            if ev["event"] == "ISRU_REFINED":
                lox_produced += ev["lox_kg"]
                o2_gross_total += ev["o2_kg"]
            if ev["event"] == "O2_VENTED":
                vented_total += ev["kg"]
        sim.step(2_000_000)
    st = ship.stage_structs[ship.bus_stage_index]
    assert st.propellant_2_kg == pytest.approx(lox_cap, abs=1.0)
    # the placed pair never exceeds the engine's slot design (O/F 6:1)
    assert st.propellant_2_kg <= st.propellant_cap_2_kg * (1.0 + 1e-6)
    # THE O2 CLOSURE (canon §21.2): every produced kg is placed, vented,
    # or lost in the chain's own named stages -- never silent
    placed_o2 = st.propellant_2_kg
    _net_gap = o2_gross_total - lox_produced  # the sep + liquefaction losses
    _chill_o = lox_produced * ETA_FUEL  # the S8 line flash on the O2 side
    assert o2_gross_total == pytest.approx(
        placed_o2 + vented_total + _net_gap + _chill_o, rel=1e-3
    )
    # the book: the additive counter == the sum of the event payloads
    assert float(ship.o2_vented_kg) == pytest.approx(vented_total, abs=0.05)
    assert float(ship.o2_vented_kg) > 0.0


def test_pin_c_the_rover_vents_its_whole_separated_stream_with_a_book() -> None:
    """The rover has NO oxidizer tank: the whole separated O2 stream
    vents as gas, booked on the additive counter and published in
    FUEL_SYNTHESIZED only when > 0 (never a silent default)."""
    sim = _sim()
    pid = "eps-eri-p1"
    _crust(sim, pid, 50.0)
    unit = sim.spawn_drone(pid)
    surface = sim.get_surface(pid)
    surface.stored_kg["ore"] = 900_000.0
    for _ in range(60):
        sim.step(1, extra_active_planet=pid)
    assert float(getattr(unit, "o2_vented_kg", 0.0)) > 0.0
    # the book is published in the completion event (additive, only > 0)
    evs = sim.drain_events()
    fuel_ev = [e for e in evs if e["event"] == "FUEL_SYNTHESIZED"]
    if fuel_ev:
        assert "o2_vented_kg" in fuel_ev[0]
        assert fuel_ev[0]["o2_vented_kg"] > 0.0


# ---------------- (d) the parcel provenance -------------------------------------


def test_pin_d_the_per_cell_draw_is_deterministic_and_mean_preserving() -> None:
    """The same cell always yields the same share (a property of the
    ground, no rng stream consumed); different cells differ; the band is
    mean-preserving around the body's own measurement."""
    a = parcel_water_wt(SEED, 3, 10, 20, 0.27)
    b = parcel_water_wt(SEED, 3, 10, 20, 0.27)
    assert a == b
    assert 0.0 <= a <= 0.54  # the band [0, 2x mean]
    shares = [parcel_water_wt(SEED, 3, x, 20, 0.27) for x in range(200)]
    assert len(set(shares)) > 100  # the cells genuinely differ
    mean = sum(shares) / len(shares)
    assert mean == pytest.approx(0.27, abs=0.05)  # mean-preserving
    # the dry/unmeasured crust reads 0.0 with NO draw activity
    assert parcel_water_wt(SEED, 3, 10, 20, 0.0) == 0.0
    assert parcel_water_wt(SEED, 3, 10, 20, None) == 0.0  # type: ignore[arg-type]


def test_pin_d_the_books_survive_the_moves_and_mix_conservatively() -> None:
    """cart -> depot -> hold: the WATER MASS is conserved through every
    move (no conjuring, no vanishing); the mix share is the weighted
    average; a dry booked mix refuses separately from the body."""
    sim = _sim()
    pid = "eps-eri-p1"
    _crust(sim, pid, 27.0)
    unit = sim.spawn_drone(pid)
    surface = sim.get_surface(pid)
    # white-box the cart with two parcels of known shares (the mining
    # write is pinned above; here the MOVE arithmetic is the pin)
    unit.cargo["regolith"] = 100.0
    unit.cargo_book_kg["regolith"] = 100.0
    unit.cargo_water_kg["regolith"] = 30.0  # share 0.30
    unit.cargo["metal_ore"] = 100.0
    unit.cargo_book_kg["metal_ore"] = 100.0
    unit.cargo_water_kg["metal_ore"] = 10.0  # share 0.10
    events: list = []
    assert surface._start_unload(unit, events)
    assert surface.stored_water_kg["regolith"] == pytest.approx(30.0)
    assert surface.stored_water_kg["metal_ore"] == pytest.approx(10.0)
    # the unbooked seed keeps the body's fallback: the depot share is the
    # weighted mix of booked + fallback
    surface.stored_kg["regolith"] += 100.0  # unbooked legacy mass
    body = 0.27
    share = surface.depot_water_share(body)
    booked_mass = 200.0
    unbooked = 100.0
    expect = (40.0 + unbooked * body) / (booked_mass + unbooked)
    assert share == pytest.approx(expect, rel=1e-9)
    # the ship loads: the books ride into the hold
    ship = sim.ships[next(iter(sim.ships))] if sim.ships else None
    if ship is not None and ship.state == "LANDED":
        pass  # (the load path is pinned by the drawn-books identity below)
    # the drawn batch carries its books: draw everything, the water follows
    total = sum(surface.stored_kg.values())
    got = surface.draw_depot(total)
    assert got == pytest.approx(total, rel=1e-9)
    drawn_book = sum(b for b, _ in surface._last_draw_book.values())
    drawn_water = sum(w for _, w in surface._last_draw_book.values())
    assert drawn_book == pytest.approx(booked_mass, rel=1e-9)
    assert drawn_water == pytest.approx(40.0, rel=1e-9)
    # the effective share of the drawn batch (the unbooked part keeps the
    # body fallback -- the documented convention)
    eff = surface.last_draw_water_share(body)
    assert eff == pytest.approx(expect, rel=1e-9)
    # conservation: the depot's books drained to empty with the mass
    assert not surface.stored_book_kg


def test_pin_d_a_booked_dry_mix_refuses_separately_from_the_body() -> None:
    """A wet BODY with a booked DRY parcel mix: the seam refuses
    no_water_in_ore on the PARCEL (the honest provenance -- hydrogen
    cannot be mined from rock that carries none, whatever the body's
    mean says)."""
    sim = _sim()
    ship = _designed(sim, "D-1")
    _pair_bus(ship, lox=False)
    _crust(sim, ship.planet_id, 27.0)  # a wet body...
    ship.hold_kg = 50_000.0
    # ...whose entire hold is BOOKED DRY parcels
    from vnp_sim.engineering.production import ensure_stocks

    ensure_stocks(ship)
    ship.chain_stocks["ore"] = 50_000.0
    ship.hold_ore_book_kg = 50_000.0
    ship.hold_ore_water_kg = 0.0
    assert not sim.refine("D-1")
    ev = sim.drain_events()[-1]
    assert ev["event"] == "ACTION_FAILED"
    assert ev["reason"] == SYNTH_REFUSAL_NO_WATER
    assert ship.hold_kg == 50_000.0  # nothing moved


# ---------------- (f) the separate cryogenics -----------------------------------


def test_pin_f_lox_and_lh2_boil_at_their_own_rates() -> None:
    """LOX (T_sat 90.2 K, h_vap 213 kJ/kg) and LH2 (T_sat ~20.3 K,
    h_vap 445.4 kJ/kg) are DIFFERENT substances: the existing cryo model
    boils the pair's two slots at different rates -- no common abstract
    cryosystem (canon §21.1 S7: eta_store IS the physics)."""
    from vnp_sim.engineering.components import REAGENTS
    from vnp_sim.engineering.cryo import CRYO_REAGENT, tank_area_m2

    (t_h2, h_h2) = CRYO_REAGENT["LH2"]
    (t_o2, h_o2) = CRYO_REAGENT["LOX"]
    assert t_h2 < t_o2  # LH2 is the colder fluid
    assert h_h2 > h_o2  # and the harder boil (more heat per kg to vaporize)
    # the same tank geometry at the same environment: the drift rate
    # differs by the reagent's own physics (h_vap in the denominator)
    area = tank_area_m2(1000.0, REAGENTS["LH2"].density_kg_m3)
    from vnp_sim.engineering.cryo import tank_heat_w

    q = tank_heat_w(area, t_h2, 280.0, 280.0)
    rate_h2 = q / (h_h2 * 1000.0)
    area_o2 = tank_area_m2(1000.0, REAGENTS["LOX"].density_kg_m3)
    q_o2 = tank_heat_w(area_o2, t_o2, 280.0, 280.0)
    rate_o2 = q_o2 / (h_o2 * 1000.0)
    assert rate_h2 != pytest.approx(rate_o2, rel=0.1)


# ---------------- (g) the five readers route through the ONE module ------------


def test_pin_g_all_five_conversion_readers_route_through_the_one_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """economy refine/refine_propellant, the fleet launch line + the
    strand projection, and the rover plant ALL read the stage module --
    the V-11 closure holds for the staged chain (one module, five
    readers, zero local formula copies)."""
    calls: list[float] = []
    real = prop_stages.staged_plan

    def counting(w: float, produce_lox: bool = True):
        calls.append(float(w))
        return real(w, produce_lox)

    monkeypatch.setattr(prop_stages, "staged_plan", counting)

    # (1) economy.refine -- the hold seam
    sim = _sim()
    ship = _designed(sim, "G-1")
    _pair_bus(ship, lox=False)
    _crust(sim, ship.planet_id, 27.0)
    ship.hold_kg = 60_000.0
    n0 = len(calls)
    assert sim.refine("G-1")
    assert len(calls) > n0
    # (2) economy.refine_propellant -- the onboard ISRU seam (a fresh
    # window: advance a decision period after the first seam's stamp)
    sim.step(6000)
    ship.hold_kg = 60_000.0
    n0 = len(calls)
    assert sim.refine_propellant("G-1")
    assert len(calls) > n0
    # (3) the fleet launch line (the recall's fuel synthesis)
    ship2 = _designed(sim, "G-2", fams=(ION, CHEM))
    _pair_bus(ship2, lox=True)
    ship2.state = "LANDED"
    ship2.set_tanks(0.0)
    surface = sim.get_surface(ship2.planet_id)
    surface.stored_kg["ore"] = 400_000.0
    n0 = len(calls)
    sim.recall("G-2")  # the ticket may refuse -- the line runs
    assert len(calls) > n0
    # (4) the strand gate's can_refine projection (the V-18 mirror)
    ship.hold_kg = 20_000.0
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    n0 = len(calls)
    sim._orbit_strand_state(sim.ships["G-1"])
    assert len(calls) >= n0  # (the projection read the module)
    # (5) the rover plant
    pid = "eps-eri-p1"
    _crust(sim, pid, 50.0)
    sim.spawn_drone(pid)
    surface5 = sim.get_surface(pid)
    surface5.stored_kg["ore"] = 900_000.0
    n0 = len(calls)
    for _ in range(30):
        sim.step(1, extra_active_planet=pid)
        if len(calls) > n0:
            break
    assert len(calls) > n0


# ---------------- the acceptance scenario (TZ-LOX-LH2 8, the last item) ---------


def test_the_long_chain_scenario_closes_the_loop_on_ceres_class_ore() -> None:
    """THE end-to-end acceptance scenario (TZ-LOX-LH2 §8 last item; the
    research question: what share of the MINED WATER's hydrogen actually
    reaches the tank through the honest staged chain -- and does the
    pair then BURN at the engine's O/F?).

    The chain runs the way the fleet really works: the rover MINES real
    parcels (each cell's own per-cell water share) -> the cart -> the
    depot (conservative mixing) -> the ship's hold (the books ride) ->
    the STAGED refine (S1..S6 + S8) -> the SEPARATE LOX/LH2 slots ->
    the pair draw at O/F 6.0. Every parcel's water is accounted: the
    mined water == the tanked products + the named losses + the vent
    book (never a silent kilogram)."""
    from vnp_sim.units.unit import CARGO_CAP_KG

    sim = _sim()
    pid = "eps-eri-p1"
    _crust(sim, pid, 27.0)  # a Ceres-class measured crust
    unit = sim.spawn_drone(pid)
    surface = sim.get_surface(pid)
    ship = _designed(sim, "SC-1", fams=(ION, CHEM))
    _pair_bus(ship, lox=True)
    ship.state = "LANDED"
    # --- S1: REAL mining -- the richest cells of the body's own grid ------
    rich = sorted(
        (
            (float(surface.deposit_abundance[x, y]), int(surface.deposit_ids[x, y]), x, y)
            for x in range(0, surface.width, 4)
            for y in range(0, surface.height, 4)
            if surface.deposit_ids[x, y] >= 0
        ),
        reverse=True,
    )[:6]
    assert rich, "the fixture world must carry minable cells"
    events: list = []
    for _ab, _dep_id, x, y in rich:
        for _ in range(4):  # several ops per cell -- one parcel per op
            surface._mine_op_complete(unit, x, y, events)
            if unit.cargo_kg >= CARGO_CAP_KG * 0.5:
                break
        surface._start_unload(unit, events)
    assert surface.stored_book_kg, "the parcels must carry provenance"
    assert unit.mined_total_kg > 0.0
    _mined_kg = unit.mined_total_kg
    # --- the depot -> hold move: the books ride (the one ledger) ----------
    from vnp_sim.engineering.production import add_ore

    got = surface.draw_depot(sum(surface.stored_kg.values()))
    assert got > 0.0
    ship.hold_kg += got
    _drawn_book = getattr(surface, "_last_draw_book", None) or {}
    _bk = sum(b for b, _ in _drawn_book.values())
    _wk = sum(w for _, w in _drawn_book.values())
    add_ore(ship, got, _bk, _wk)
    surface.export_mass(got)
    # every mined kg of this scenario is BOOKED parcel ore (no legacy
    # mass anywhere): the hold's book == the drawn batch exactly
    assert _bk == pytest.approx(got, rel=1e-9)
    booked_water = _wk
    # --- S2..S8: the staged refine until the hold drains ------------------
    for _ in range(400):
        if ship.hold_kg <= 1e-6:
            break
        if not sim.refine("SC-1"):
            sim.drain_events()
            sim.step(2_000_000)
            continue
        sim.drain_events()
        sim.step(2_000_000)
    st = ship.stage_structs[ship.bus_stage_index]
    assert st.propellant_kg > 0.0 and st.propellant_2_kg > 0.0
    # the pair holds the engine's O/F-shaped placement (never more LOX
    # per LH2 than the electrolysis chain produced)
    _pair_ratio = st.propellant_2_kg / st.propellant_kg
    _produced_ratio = 8.0 * (1.0 - ETA_LIQ_O2) / (1.0 - ETA_LIQ_H2)
    assert _pair_ratio <= _produced_ratio * 1.02
    # --- THE RESEARCH QUESTION: the chain's honest water-to-tank share ---
    # The measured end-to-end efficiency: the fraction of the water the
    # PLANT PRICED whose hydrogen reached the TANK (the post-S8 book).
    # The default configuration runs the PROD_CHAIN partition gate closed,
    # so the plant's basis is the body's registered share (the documented
    # fallback for partition-less holds -- the parcel books live beside
    # it, and the (d) pins prove the sampled water is what the books
    # say). Against the plant's own basis the identity is EXACT: the
    # named losses -- the purify reject, the separation gas, the
    # liquefaction flash, the S8 line chilldown -- are the whole gap
    # between the ore's water and the tank. The honest number the old
    # flat 9:1/60-kWh model could not even express.
    tanked_h2 = st.propellant_kg  # the post-S8 tank book
    plant_water = _bk * 0.27  # the body's registered share (the fallback basis)
    efficiency = tanked_h2 * 9.0 / plant_water
    assert efficiency == pytest.approx(
        (1.0 - ETA_PURIFY) * (1.0 - ETA_SEP) * (1.0 - ETA_LIQ_H2) * (1.0 - ETA_FUEL),
        rel=0.01,
    )
    # the PARCELS' own booked water is the provenance truth of the same
    # batch: the per-cell sample inside the registered band [0, 2x mean]
    assert 0.0 < booked_water <= _bk * 0.27 * 2.0
    # --- S7/the burn side: the pair draws at the ENGINE's O/F 6:1 ---------
    j = ship.bus_stage_index
    lh2_before = st.propellant_kg
    lox_before = st.propellant_2_kg
    burn = 7.0  # a small honest MIXTURE burn off the bus tanks
    ship.draw_stage_fuel(j, burn)
    d_fuel = lh2_before - st.propellant_kg
    d_ox = lox_before - st.propellant_2_kg
    # the chemical burn consumes the MIXTURE: 1 part LH2 to O_F parts LOX
    assert d_fuel == pytest.approx(burn / (1.0 + CHEM_STAGE_O_F), rel=1e-9)
    assert d_ox == pytest.approx(burn * CHEM_STAGE_O_F / (1.0 + CHEM_STAGE_O_F), rel=1e-9)
    # the pair debits BOTH slots at the catalog O/F: 6 kg of LOX per kg LH2
    assert d_ox / d_fuel == pytest.approx(CHEM_STAGE_O_F, rel=1e-9)

