"""B-3 / V-11 pins (TZ-CORE-1-VARIANT-B §5.3, TZ-PHYSICAL-ENGINEERING-
REALISM §9.1, cycle 4 2026-12-35): the ore -> propellant MASS chemistry.

One contour per file (night-20 discipline). Every number is SOURCED or the
pinned degenerate of the historical class-C model:

- The stoichiometry: water 9:1 -> H2 (+ the exact 8:1 O2 complement), the
  engine side separately at the RS-25 catalog O/F 6.0 (propulsion.CHEM_STAGE_O_F
  -- one source for the caps, the debit split and these pins).
- The anchor discipline (the night-32 scout map): the uniform/storable path
  is the EXACT legacy 1:1 class-C convention -- the anchors (witness
  8904051c, golden 96215a83 real / 281935a4 legacy) never rotate; a body
  with NO measured chemistry keeps the same 1:1 degenerate for every kind
  (the pre-N26 assumption, the whole legacy battery replays on it).
- The honest refusals: a measured DRY crust (sol-earth 0.0 H2O) refuses
  no_water_in_ore for an LH2 bus; xenon refuses substance_not_mineable
  (0.1 ppm crustal -- recycling/transfers only). "A forbidden combination
  does not work" is the TZ §5.3 acceptance -- pinned here.
- The two-slot (LOX/LH2) stage: the O/F debit split lives in the ONE
  choke point (Ship._draw_tank), the effective stock read (stage_fuel_kg)
  is min(fuel-side, ox-side) so the booked-set coverage checks BOTH slots
  with zero consumer changes, and the lazy 3-R migration redistributes a
  one-slot stock into the pair bit-exactly.
"""

from __future__ import annotations

import pickle
from dataclasses import replace

import pytest

from vnp_sim.engineering.production import (
    SYNTH_REFUSAL_NO_WATER,
    SYNTH_REFUSAL_NOT_MINEABLE,
    synth_plan,
    synth_refusal,
)
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import CHEM_STAGE_O_F
from vnp_sim.universe.sim import SimState
from vnp_sim.world.geochem import (
    CERES_CHEMISTRY,
    EARTH_CHEMISTRY,
    water_wt,
)

SEED = 20261235
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


class _GWithLH2Bus(Genome):  # module scope: the 3-R pickles must resolve it
    """Retired with N37/B-5 (kept for the module-scope pickle note): the
    kinds are a REAL dataclass field now -- the helper below declares
    them the way the design channel does, no stub attrs left."""


# ---------------- the sourced stoichiometry ------------------------------------


def test_the_electrolysis_stoichiometry_is_exact() -> None:
    """2 H2O -> 2 H2 + O2: 9 kg water per kg H2, the 8 kg complement is
    the O2 byproduct (the molar math: 4.032 g H2 + 31.998 g O2 per
    36.03 g water). The ENGINE side is separate: the RS-25 burns at
    O/F 6.0 -- so full-water electrolysis VENTS the 2 kg excess per kg
    H2 into a LOX/LH2 stage (8 produced vs 6 burnable)."""
    from vnp_sim.engineering.production import (
        CHEM_BURN_O_F,
        STORAGE_O2_PER_H2_KG,
        STORAGE_WATER_PER_H2_KG,
    )

    assert STORAGE_WATER_PER_H2_KG == pytest.approx(9.0, abs=0.1)  # 8.903 exact
    assert STORAGE_O2_PER_H2_KG == pytest.approx(8.0, abs=0.1)  # 7.937 exact
    assert CHEM_BURN_O_F == CHEM_STAGE_O_F == 6.0  # the RS-25 catalog point


def test_water_wt_reads_measured_crusts() -> None:
    """Ceres 0.27 (Dawn VIR/GRaND), the measured dry crusts read 0.0,
    an EMPTY chemistry reads None (the class-C degenerate marker)."""
    assert water_wt(CERES_CHEMISTRY) == pytest.approx(0.27)
    assert water_wt(EARTH_CHEMISTRY) == 0.0
    assert water_wt(()) is None
    assert water_wt(None) is None


def test_synth_plan_table() -> None:
    """The full decision table of the seam helper.

    - storable (and ""): the 1:1 class-C share, whatever the crust;
    - LH2: product = water/9, O2 = the exact complement, per kg of ore;
    - LH2 on a measured DRY crust: None (no_water_in_ore);
    - xenon: None (substance_not_mineable) on every measured crust;
    - NO measured chemistry: 1:1 for EVERY kind (the pre-N26 degenerate).
    """
    # storable everywhere (the registered class-C share)
    for crust in (None, 0.0, 0.27):
        assert synth_plan("storable", crust) == (1.0, 0.0, "")
        assert synth_plan("", crust) == (1.0, 0.0, "")
    # LH2 on Ceres-class rock: the B-1 STAGED chain (2026-12-49, canon
    # §21; the dated rotation of the pre-B-1 single-conversion pins
    # prod=0.03 / o2=0.24). The tuple's yields are now the NET
    # deliverables after the NAMED stage losses (the purify reject, the
    # separation gas loss, the liquefaction flash); the GROSS 9:1 / 8:1
    # stoichiometry is UNCHANGED -- it lives on the CLEAN-water basis
    # inside the module and the closure below pins it.
    from vnp_sim.engineering.production import (
        STORAGE_O2_PER_H2_KG,
        STORAGE_WATER_PER_H2_KG,
    )
    from vnp_sim.engineering.prop_stages import staged_plan

    plan = staged_plan(0.27)
    prod, o2, _ = synth_plan("LH2", 0.27)
    assert prod == pytest.approx(plan.product_per_ore, rel=1e-12)
    assert o2 == pytest.approx(plan.lox_per_ore, rel=1e-12)
    assert prod < 0.03  # the losses honestly DROP the yield (never tuned)
    # the GROSS stoichiometry on the clean water reaching the stack:
    # 9:1 water->H2 (+ the 8:1 O2 complement), bit-exact by construction
    clean = 0.27 - plan.reject_per_ore
    assert clean == pytest.approx(
        clean / STORAGE_WATER_PER_H2_KG + plan.o2_gross_per_ore, rel=1e-12
    )  # clean water == gross H2 + gross O2 (the mass core)
    assert plan.o2_gross_per_ore == pytest.approx(
        clean * STORAGE_O2_PER_H2_KG / STORAGE_WATER_PER_H2_KG, rel=1e-12
    )
    # LH2 on a dry crust: the honest refusal
    assert synth_plan("LH2", 0.0) is None
    assert synth_refusal("LH2", 0.0) == SYNTH_REFUSAL_NO_WATER
    # xenon: never mineable (0.1 ppm crustal)
    assert synth_plan("xenon", 0.27) is None
    assert synth_refusal("xenon", 0.27) == SYNTH_REFUSAL_NOT_MINEABLE
    # the degenerate: no measured chemistry -> the pre-N26 1:1 for ANY kind
    for kind in ("storable", "LH2", "xenon"):
        assert synth_plan(kind, None) == (1.0, 0.0, "")
        assert synth_refusal(kind, None) == ""


# ---------------- scene staging -------------------------------------------------


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _designed(
    sim: SimState,
    ship_id: str,
    fams: tuple[str, ...] = (ION, NTP),
    fracs: tuple[float, ...] = (0.25, 0.75),
    fuel_frac: float = 2.0,
    dry: float = 260_000.0,
):
    """A designed two-stage stack (the B-2 staging pattern), spawned at
    a seeded world, orbiting, empty tanks -- the B-3 scenes fill them."""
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
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


def _crust(sim: SimState, planet_id: str, water_pct: float | None) -> None:
    """White-box the body's crust chemistry (the _light_worlds precedent:
    the scene world is the fixture, the chemistry is the test variable).
    None -> an empty tuple (a legacy body with no measured chemistry)."""
    planet = sim.planet(planet_id)
    if water_pct is None:
        object.__setattr__(planet, "chemistry", ())
    else:
        object.__setattr__(
            planet, "chemistry", (("SiO2", 40.0), ("H2O", float(water_pct)))
        )


def _lh2_bus(ship, lox: bool = False) -> None:
    """Declare the BUS stage's tank substances (the B-5 design-channel
    wiring will set these from the genome; the white-box staging is the
    same discipline as set_tanks)."""
    st = ship.stage_structs[ship.bus_stage_index]
    st.propellant_kind = "LH2"
    if lox:
        share = st.propellant_cap_kg + 0.0
        st.propellant_kind_2 = "LOX"
        st.propellant_cap_kg = share / (1.0 + CHEM_STAGE_O_F)
        st.propellant_cap_2_kg = share - st.propellant_cap_kg


# ---------------- the four seams: mass balance + refusals ----------------------


def test_refine_lh2_on_icy_ore_closes_the_material_balance() -> None:
    """THE material-balance acceptance (TZ §5.3; re-pinned 2026-12-49 for
    the B-1 staged chain, canon §21): hold loses the ORE batch; the tanks
    gain the product that SURVIVES the chain -- the named losses (purify
    reject -> tailings, separation gas, liquefaction flash, the S8 line
    chilldown) each carry mass, and the drawn ore closes EXACTLY against
    the full loss book (pin N48-B1 (a) at the seam). The vent is
    reported with an event + the additive o2_vented_kg book."""
    from vnp_sim.engineering import prop_stages

    sim = _sim()
    ship = _designed(sim, "B-1")
    _lh2_bus(ship)
    _crust(sim, ship.planet_id, 27.0)  # a Ceres-class crust
    ship.hold_kg = 90_000.0
    hold0 = ship.hold_kg
    tank0 = ship.fuel_kg
    ok = sim.refine("B-1")
    assert ok
    evs = sim.drain_events()
    ev = evs[-1]
    assert ev["event"] == "ISRU_REFINED"
    ore_exact = hold0 - ship.hold_kg
    prod_exact = ship.fuel_kg - tank0  # the S8-surviving tank gain
    assert prod_exact > 0.0
    chain = prop_stages.staged_plan(0.27)
    # the batch identity: the line's gross product sizes the ore feed
    # (the event's kg is rounded telemetry: the tolerance carries the
    # rounding amplified through the small staged yield)
    gross_product = ev["kg"]
    assert ore_exact == pytest.approx(
        gross_product / chain.product_per_ore, rel=2e-5
    )
    # S8: the tank receives (1 - ETA_FUEL) of the line's gross product
    assert prod_exact == pytest.approx(
        gross_product * (1.0 - prop_stages.ETA_FUEL), rel=2e-5
    )
    # a single-slot NTP bus: the whole net LOX vents (no LOX slot) -- the
    # vent carries the S8-surviving LOX, reported + BOOKED
    lox_kg = ev["lox_kg"]
    assert lox_kg == pytest.approx(ore_exact * chain.lox_per_ore, abs=0.01)
    assert ev["vented_o2_kg"] == pytest.approx(
        lox_kg * (1.0 - prop_stages.ETA_FUEL), abs=0.01
    )
    assert float(ship.o2_vented_kg) == pytest.approx(
        ev["vented_o2_kg"], abs=0.011
    )  # the additive book (canon §21.2)
    # the O2_VENTED event fired (never a silent default) -- the additive
    # book mirrors its payload exactly
    vent_evs = [e for e in evs if e["event"] == "O2_VENTED"]
    assert vent_evs, "the O2 vent must never be silent (canon §21.2)"
    assert vent_evs[0]["kg"] == pytest.approx(ev["vented_o2_kg"], abs=0.01)
    assert float(ship.o2_vented_kg) > 0.0
    # the FULL closure: drawn ore == rock tailings + reject + every gas
    # loss + the LH2 + the LOX (the module's own book, bit-consistent)
    book = prop_stages.chain_closure(ore_exact, 0.27)
    assert prop_stages.closure_residual(book) == pytest.approx(0.0, abs=1e-9)
    assert lox_kg == pytest.approx(book["lox_kg"], abs=0.01)
    assert ev["reject_kg"] == pytest.approx(book["purify_reject_kg"], abs=0.01)
    assert ev["o2_kg"] == pytest.approx(
        ore_exact * chain.o2_gross_per_ore, abs=0.01
    )
    # the rounded telemetry mirrors the books
    assert ev["ore_kg"] == pytest.approx(ore_exact, abs=0.01)
    assert ev["kg"] == pytest.approx(
        prod_exact / (1.0 - prop_stages.ETA_FUEL), abs=0.02
    )


def test_refine_lh2_on_a_dry_crust_refuses_and_moves_nothing() -> None:
    """sol-earth-class crust (0.0 H2O): the honest no_water_in_ore --
    NOTHING moves (the hold, the tanks, the window stamp)."""
    sim = _sim()
    ship = _designed(sim, "B-2")
    _lh2_bus(ship)
    _crust(sim, ship.planet_id, 0.0)
    ship.hold_kg = 50_000.0
    chain0 = ship.chain_tick
    assert not sim.refine("B-2")
    ev = sim.drain_events()[-1]
    assert ev["event"] == "ACTION_FAILED"
    assert ev["reason"] == SYNTH_REFUSAL_NO_WATER
    assert ship.hold_kg == 50_000.0
    assert ship.fuel_kg == 0.0
    assert ship.chain_tick == chain0  # refusals never stamp the window


def test_refine_lh2_on_a_legacy_body_keeps_the_1_1_degenerate() -> None:
    """The pre-N26 convention: an UNMEASURED crust converts 1:1 for every
    kind -- the degenerate the whole legacy battery replays on. (The V-13
    window still paces the batch: ore == product, the byproduct is 0.)"""
    sim = _sim()
    ship = _designed(sim, "B-3")
    _lh2_bus(ship)
    _crust(sim, ship.planet_id, None)  # no measured chemistry
    ship.hold_kg = 40_000.0
    hold0 = ship.hold_kg
    assert sim.refine("B-3")
    ev = sim.drain_events()[-1]
    assert ev["kg"] > 0.0
    assert ev["ore_kg"] == pytest.approx(ev["kg"], rel=1e-12)  # 1:1
    assert ev["o2_kg"] == 0.0
    assert ev["vented_o2_kg"] == 0.0
    assert ship.hold_kg == pytest.approx(hold0 - ev["kg"], abs=0.01)
    assert ship.fuel_kg == pytest.approx(ev["kg"], abs=0.01)


def test_refine_xenon_bus_refuses_not_mineable() -> None:
    """The scout's xenon hole closed: an ion-BUS design cannot mint xenon
    from rock (0.1 ppm crustal -- recycling and transfers only)."""
    sim = _sim()
    ship = _designed(sim, "B-4", fams=(NTP, ION))
    st = ship.stage_structs[ship.bus_stage_index]
    st.propellant_kind = "xenon"
    _crust(sim, ship.planet_id, 27.0)
    ship.hold_kg = 10_000.0
    assert not sim.refine("B-4")
    ev = sim.drain_events()[-1]
    assert ev["reason"] == SYNTH_REFUSAL_NOT_MINEABLE
    assert ship.fuel_kg == 0.0


def test_refine_storable_keeps_the_class_c_1_1_on_icy_crust() -> None:
    """The registered V-11 class-C share: a storable bus converts 1:1 even
    on a 27% water crust -- re-pricing the storable path rotates every
    uniform anchor and the N33 departure economy (owner-gated slice)."""
    sim = _sim()
    ship = _designed(sim, "B-5")
    _crust(sim, ship.planet_id, 27.0)
    ship.hold_kg = 30_000.0
    hold0 = ship.hold_kg
    assert sim.refine("B-5")
    ev = sim.drain_events()[-1]
    assert ev["kg"] > 0.0
    assert ev["ore_kg"] == pytest.approx(ev["kg"], rel=1e-12)
    assert ev["o2_kg"] == 0.0
    assert ship.hold_kg == pytest.approx(hold0 - ev["kg"], abs=0.01)
    assert ship.fuel_kg == pytest.approx(ev["kg"], abs=0.01)


def test_recall_fuel_line_synthesizes_the_pair_on_icy_ore() -> None:
    """Seam 3 (the recall depot line; re-pinned 2026-12-49 for the B-1
    staged chain, canon §21): an LH2+LOX chemical bus filling at ascent
    draws the ORE feed on the STAGED net yields, the line flashes the S8
    chilldown share, and the tanks place what SURVIVES -- the placed pair
    ratio shifts from the old 8:1 to 8 x (1-ETA_LIQ_O2)/(1-ETA_LIQ_H2)
    (the honest finding: H2 flashes harder than O2, the LOX:LH2 delivery
    ratio RISES), the LOX slot overflow vents with an event + the book.
    The LAUNCH itself may still refuse on the ticket (one open window
    cannot fill an ascent) -- the line's books are the pin."""
    from vnp_sim.engineering import prop_stages

    sim = _sim()
    ship = _designed(sim, "B-6", fams=(ION, CHEM), fracs=(0.25, 0.75))
    _lh2_bus(ship, lox=True)
    _crust(sim, ship.planet_id, 27.0)
    ship.state = "LANDED"
    ship.set_tanks(0.0)
    surface = sim.get_surface(ship.planet_id)
    surface.stored_kg["ore"] = 400_000.0
    sim.recall("B-6")  # the ticket may honestly refuse -- the line RAN
    ev = [e for e in sim.drain_events() if e["event"] == "DEPOT_LOADED"][-1]
    drawn = ev["drawn_ore_kg"]
    assert drawn > 0.0
    st = ship.stage_structs[ship.bus_stage_index]
    prod = st.propellant_kg
    o2_placed = st.propellant_2_kg
    placed = ev["fuel_kg"]
    assert placed == pytest.approx(prod + o2_placed, abs=0.01)
    chain = prop_stages.staged_plan(0.27)
    # the batch follows the ORE actually drawn, on the staged net yields
    assert ev["lox_kg"] == pytest.approx(drawn * chain.lox_per_ore, abs=0.01)
    # S8: both delivered fluids flash the line's chilldown share
    assert ev["chilldown_kg"] == pytest.approx(
        (drawn * chain.product_per_ore + drawn * chain.lox_per_ore)
        * prop_stages.ETA_FUEL,
        abs=0.02,
    )
    # the O2-side closure: net LOX == placed + vented (+ the line flash)
    assert drawn * chain.lox_per_ore == pytest.approx(
        o2_placed + ev["vented_o2_kg"] + ev["chilldown_kg"] * (
            chain.lox_per_ore
            / (chain.product_per_ore + chain.lox_per_ore)
        ),
        rel=1e-3,
    )
    # the placed pair ratio: the dated B-1 differential -- no longer the
    # old flat 8:1; the staged ratio (H2 flashes harder than O2)
    assert o2_placed == pytest.approx(
        prod
        * 8.0
        * (1.0 - prop_stages.ETA_LIQ_O2)
        / (1.0 - prop_stages.ETA_LIQ_H2),
        rel=1e-6,
    )
    # the pair holds its declared capacity ratio (the O/F 6:1 caps)
    assert st.propellant_cap_2_kg == pytest.approx(
        CHEM_STAGE_O_F * st.propellant_cap_kg, rel=1e-12
    )
    # the pool carries BOTH slots (the placed kg rides the ship books)
    assert ship.fuel_kg == pytest.approx(placed, abs=0.01)
    # the launch honestly refused: one window's worth cannot cover the
    # ascent ticket of a 600 t stack -- the mother synthesizes DURING
    # the stay (the pilot's load_depot + refine cycle, D-8)
    fails = [e for e in sim.drain_events() if e.get("event") == "ACTION_FAILED"]
    assert all(f.get("reason") == "not_enough_fuel" for f in fails[-1:])


def test_recall_on_a_dry_crust_flies_on_the_tank_it_has() -> None:
    """A refused plan synthesizes NOTHING on the line -- the recall is not
    refused (a full tank launches legally); an empty one is priced
    honestly at the ignition gate below (not_enough_fuel)."""
    sim = _sim()
    ship = _designed(sim, "B-7", fams=(ION, CHEM), fracs=(0.25, 0.75))
    _lh2_bus(ship, lox=True)
    _crust(sim, ship.planet_id, 0.0)
    ship.state = "LANDED"
    ship.set_tanks(0.0)
    surface = sim.get_surface(ship.planet_id)
    surface.stored_kg["ore"] = 400_000.0
    assert not sim.recall("B-7")  # empty tank + no synthesis = no launch
    ev = [e for e in sim.drain_events() if "event" in e][-1]
    assert ev["event"] == "ACTION_FAILED"
    # nothing was minted: the hold may carry the depot ore, the tank is dry
    assert ship.fuel_kg == 0.0


# ---------------- the O/F two-slot machinery ------------------------------------


def _chem_pair_ship(sim: SimState, ship_id: str):
    """A chemical LOX/LH2 two-slot bus via the genome seam (a declared
    LH2 kind on a chemical family -- the B-5 wiring's own path)."""
    genome = Genome(
        engine_name=ION,
        stages=2,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=(ION, CHEM),
        stage_fuel_frac=(0.25, 0.75),
        traits=dict(TRAITS),
    )
    # N37/B-5: the REAL field replaces the retired stub carrier -- the
    # declared LH2 kind rides the genome exactly the way the design
    # channel now wires it (the whole point of the slice).
    g2 = replace(genome, stage_tank_kinds=("", "LH2"))
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=g2)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    return ship


def test_the_genome_pair_declares_the_two_slot_caps() -> None:
    """A declared LH2 kind on a CHEMICAL family carries the second slot at
    the catalog O/F: cap_fuel = share/7, cap_ox = 6*share/7, the pair sums
    to the stage's declared share, and the shells price PER TANK (V-17)."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-1")
    st = ship.stage_structs[ship.bus_stage_index]
    share = 0.75 * float(ship.genome.fuel_cap_kg)
    assert st.propellant_kind == "LH2"
    assert st.propellant_kind_2 == "LOX"
    assert st.propellant_cap_kg == pytest.approx(share / 7.0, rel=1e-12)
    assert st.propellant_cap_2_kg == pytest.approx(share - share / 7.0, rel=1e-12)
    assert st.propellant_cap_kg + st.propellant_cap_2_kg == pytest.approx(
        share, abs=1e-9
    )
    # the dry-mass invariant survives the pair (the shells re-priced, the
    # sum still closes)
    from vnp_sim.universe.stages import structs_dry_kg

    assert structs_dry_kg(ship.stage_structs) == pytest.approx(
        float(ship.genome.dry_kg), abs=1e-6
    )
    # the undeclared stage keeps the degenerate single-slot path
    assert ship.stage_structs[0].propellant_kind == "storable"
    assert ship.stage_structs[0].propellant_kind_2 == ""


def test_the_effective_stock_reads_the_binding_slot() -> None:
    """stage_fuel_kg on a pair = min(fuel-side, ox-side) -- the booked-set
    coverage checks BOTH slots through the one read; an in-ratio stock
    reads EXACTLY its total (the B-2 number)."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-2")
    st = ship.stage_structs[ship.bus_stage_index]
    # an in-ratio 700 kg mixture: 100 fuel + 600 ox
    st.propellant_kg = 100.0
    st.propellant_2_kg = 600.0
    assert ship.stage_fuel_kg(ship.bus_stage_index) == pytest.approx(700.0)
    # the LOX side binds: 100 fuel can only burn 700; 300 ox burns 350
    st.propellant_2_kg = 300.0
    assert ship.stage_fuel_kg(ship.bus_stage_index) == pytest.approx(350.0)
    # the fuel side binds: 50 fuel burns 350 whatever the ox holds
    st.propellant_kg = 50.0
    st.propellant_2_kg = 600.0
    assert ship.stage_fuel_kg(ship.bus_stage_index) == pytest.approx(350.0)


def test_the_of_debit_split_lives_in_the_one_choke_point() -> None:
    """_draw_tank debits a pair by the O/F: fuel = kg/7, ox = the exact
    complement; the sum leaves the pair bit-exactly."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-3")
    j = ship.bus_stage_index
    st = ship.stage_structs[j]
    st.propellant_kg = 1_000.0
    st.propellant_2_kg = 6_000.0
    ship._sync_fuel_from_stocks()
    pool0 = ship.fuel_kg
    ship._draw_tank(j, 700.0)
    assert st.propellant_kg == pytest.approx(1_000.0 - 100.0)
    assert st.propellant_2_kg == pytest.approx(6_000.0 - 600.0)
    ship._sync_fuel_from_stocks()
    assert ship.fuel_kg == pytest.approx(pool0 - 700.0, abs=1e-9)


def test_booked_set_checks_both_slots_of_a_pair() -> None:
    """THE forbidden-combination acceptance (TZ §5.3): a chemical stage
    with a FULL fuel slot and an EMPTY oxidizer slot books NOTHING (the
    deficit rule drops it via the effective read -- the scout's 'the
    booked-set coverage must check BOTH slots')."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-4")
    j = ship.bus_stage_index
    st = ship.stage_structs[j]
    # N54 (dated scene tune): the founding endowment moved to FULL tanks
    # and the designed spawn now seeds EVERY stage cap (the old 0.75
    # fit exactly the pair's caps and left the cruise empty) -- the
    # pair-acceptance scene isolates the pair by emptying the cruise
    # stage's stock first.
    ship.stage_structs[0].propellant_kg = 0.0
    ship._sync_fuel_from_stocks()
    final_mass = ship.dry_kg + ship.hold_kg
    # the oxidizer slot EMPTY: the pair's effective stock is 0 -> the set
    # empties -> the burn cannot book
    st.propellant_kg = st.propellant_cap_kg
    st.propellant_2_kg = 0.0
    ship._sync_fuel_from_stocks()
    assert ship.fuel_kg > 0.0  # the pool HAS propellant...
    assert ship.book_cluster_burn(final_mass, 500.0, 1.0) is None  # ...but cannot book
    # in-ratio: the same mixture books
    st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    booked = ship.book_cluster_burn(final_mass, 500.0, 1.0)
    assert booked is not None


def test_the_mixture_fill_splits_the_pair_by_the_of() -> None:
    """fill_stage_tanks places MIXTURE into a pair by the burn ratio
    (fuel = m/7, ox = m - fuel); the fill room is the binding-slot room
    (in-ratio: exactly the stage's total room -- the B-2 number)."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-5")
    ship.set_tanks(0.0)  # empty the birth load -- the fill starts clean
    j = ship.bus_stage_index
    st = ship.stage_structs[j]
    placed = ship.fill_stage_tanks(7_000.0)
    assert placed == pytest.approx(7_000.0)
    assert st.propellant_kg == pytest.approx(1_000.0)
    assert st.propellant_2_kg == pytest.approx(6_000.0)
    assert st.propellant_kg + st.propellant_2_kg == pytest.approx(
        ship.stage_fuel_kg(j)
    )  # in-ratio: the effective read is the total
    # the in-ratio identity: the pair's mixture room equals the stage's
    # total room (share - stock) -- the B-2 number, both slots agreeing
    share = st.propellant_cap_kg + st.propellant_cap_2_kg
    assert ship._stage_mix_room_kg(j) == pytest.approx(
        share - 7_000.0, rel=1e-9
    )


def test_set_tanks_splits_the_pair_and_the_migration_preserves_the_stock() -> None:
    """set_tanks(per_stage) carries the MIXTURE convention on a pair;
    the lazy 3-R migration redistributes a B-2-ERA one-slot stock (the
    whole stage stock in the fuel field, no pair field) into the pair by
    the O/F -- the sum BIT-exact, no invented stock."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-6")
    j = ship.bus_stage_index
    ship.set_tanks(0.0, per_stage=(0.0, 7_000.0))
    st = ship.stage_structs[j]
    assert st.propellant_kg == pytest.approx(1_000.0)
    assert st.propellant_2_kg == pytest.approx(6_000.0)
    # a B-2-era pickle: the pair field ABSENT, the WHOLE stock in the
    # one field the old code knew (staged directly -- set_tanks in B-3
    # would split it, the old pickle did not)
    st.propellant_kg = 7_000.0
    st.__dict__.pop("propellant_2_kg", None)
    restored = pickle.loads(pickle.dumps(ship))
    st_r = restored.stage_structs[j]
    assert "propellant_2_kg" not in st_r.__dict__
    # the first read redistributes: 7000 one-slot -> 1000 + 6000
    eff = restored.stage_fuel_kg(j)
    assert eff == pytest.approx(7_000.0)
    assert st_r.propellant_kg == pytest.approx(1_000.0)
    assert st_r.propellant_2_kg == pytest.approx(6_000.0)
    assert st_r.propellant_kg + st_r.propellant_2_kg == pytest.approx(7_000.0)


def test_the_migration_seeds_a_two_slot_bus_from_the_pool() -> None:
    """A pre-B-2 pickle of a chemical-bus ship maps the pool onto the bus
    pair by the O/F (the B-2 'bus carries it' policy + the B-3 split):
    the sum preserved bit-exactly, the effective stock = the pool."""
    sim = _sim()
    ship = _chem_pair_ship(sim, "P-7")
    ship.set_tanks(0.0)
    ship.fuel_kg = 14_000.0  # the pre-B-2 pool field a pickle carries
    j = ship.bus_stage_index
    st = ship.stage_structs[j]
    st.__dict__.pop("propellant_kg", None)
    st.__dict__.pop("propellant_2_kg", None)
    assert ship.stage_fuel_kg(j) == pytest.approx(14_000.0)
    assert st.propellant_kg == pytest.approx(2_000.0)
    assert st.propellant_2_kg == pytest.approx(12_000.0)
    ship._sync_fuel_from_stocks()
    assert ship.fuel_kg == pytest.approx(14_000.0, abs=1e-9)


# ---------------- the rover depot plant (seam 4) ---------------------------------


def test_the_rover_plant_pays_the_water_stoichiometry() -> None:
    """Seam 4 (re-pinned 2026-12-49 for the B-1 staged chain, canon §21):
    the rover's Pewee (LH2) depot plant on a measured icy crust draws
    ore/YIELD per product kg on the STAGED net yield (a 50% crust with
    the named stage losses), the export books the drawn ore, the dry
    rock + the vented O2 leave with it, the planet's mass books stay
    balanced -- and the whole separated O2 stream VENTS AS GAS with a
    book (the rover has no oxidizer tank; the old SILENT discard of the
    byproduct is closed, canon §21.2)."""
    from vnp_sim.engineering import prop_stages

    sim = _sim()
    pid = "eps-eri-p1"
    _crust(sim, pid, 50.0)  # BEFORE the surface builds (the channel reads it)
    unit = sim.spawn_drone(pid)
    surface = sim.get_surface(pid)
    assert surface._crust_water_wt == pytest.approx(0.5)  # the channel carried
    surface.stored_kg["ore"] = 900_000.0  # seeded from outside the ledger
    for _ in range(200):
        sim.step(1, extra_active_planet=pid)
    gained = unit.fuel_kg
    drawn = 900_000.0 - surface.stored_kg.get("ore", 0.0)
    assert gained > 0.0
    # N44 (canon §15.3, the dated integration note): the honest boil rides
    # the tank between synthesis and measurement -- the plant's PRODUCT is
    # the gained kg PLUS what the surface climate vented through the tank
    # on the way (the same mass book test_world pins: produced = tank + vent).
    produced = gained + float(getattr(unit, "boiled_kg", 0.0))
    # B-1: the feed identity on the STAGED net yield -- the drawn ore =
    # produced / product_per_ore (the dated differential: the pre-B-1 pin
    # was produced * 9 / 0.5, the gross 9:1 with zero stage losses)
    chain = prop_stages.staged_plan(0.5, produce_lox=False)
    assert drawn == pytest.approx(produced / chain.product_per_ore, rel=1e-6)
    # B-1 (canon §21.2): the O2 book -- the whole separated O2 stream
    # vented as gas, booked on the additive counter (never silent)
    assert float(getattr(unit, "o2_vented_kg", 0.0)) == pytest.approx(
        drawn * chain.o2_gas_per_ore, rel=1e-6
    )
    # the battery pays the STAGED stage sum per kg product (V-10: the
    # rover's one book; the old flat 60 kWh/kg basis is the legacy path)
    assert unit.energy_out_kwh > 0.0
    # the planet's books: only the seed sits outside the export ledger
    assert surface.mass_balance_error == pytest.approx(900_000.0, abs=1.0)


def test_the_rover_plant_refuses_a_dry_crust_and_backs_off() -> None:
    """A measured DRY crust refuses the plant UP FRONT (no_water_in_ore);
    the one-shot result reaches the rover brain and the refuel_dry
    back-off engages (the no_ore discipline). The flag is cleared by the
    next MINE the rover stands on (mining re-opens the cycle) -- pinned
    with the unit parked on a barren cell so the back-off is observable."""
    sim = _sim()
    pid = "eps-eri-p1"
    _crust(sim, pid, 0.0)
    unit = sim.spawn_drone(pid)
    surface = sim.get_surface(pid)
    surface.stored_kg["ore"] = 400_000.0
    from vnp_sim.units.actions import Refuel

    ok = surface._start_action(unit, Refuel(), [])
    assert not ok
    assert unit.last_result == SYNTH_REFUSAL_NO_WATER
    assert unit.fuel_kg == 0.0
    # park on a BARREN cell (a deposit underfoot clears the flag -- the
    # mining cycle re-opens it -- so the back-off needs a dry cell)
    barren = None
    for y in range(0, surface.height, 3):
        for x in range(0, surface.width, 3):
            if float(surface.deposit_abundance[x, y]) <= 0.0:
                barren = (x, y)
                break
        if barren:
            break
    assert barren is not None
    unit.x, unit.y = barren
    obs = surface.snapshot_for(unit)  # delivers the one-shot result
    unit.brain.decide(obs)
    assert unit.brain.refuel_dry is True
    # the plant never started: no ore moved
    assert surface.stored_kg["ore"] == pytest.approx(400_000.0)


def test_the_rover_plant_keeps_1_1_on_a_legacy_crust() -> None:
    """The pre-N26 degenerate: an unmeasured crust converts 1:1 -- the
    exact arithmetic the legacy refuel pins (test_drone_flights) replay
    on; the draw equals the gain."""
    sim = _sim()
    pid = "eps-eri-p1"
    _crust(sim, pid, None)
    unit = sim.spawn_drone(pid)
    surface = sim.get_surface(pid)
    assert surface._crust_water_wt is None
    surface.stored_kg["ore"] = 400_000.0
    for _ in range(100):
        sim.step(1, extra_active_planet=pid)
    gained = unit.fuel_kg
    drawn = 400_000.0 - surface.stored_kg.get("ore", 0.0)
    assert gained > 0.0
    # N44 (canon §15.3, the dated note): the 1:1 degenerate still holds on
    # the PRODUCT side -- the drawn ore equals what the tank gained PLUS
    # what the honest boil vented through it on the way (the vent is part
    # of the product's mass path, not a chemistry change).
    assert drawn == pytest.approx(
        gained + float(getattr(unit, "boiled_kg", 0.0)), rel=1e-9
    )  # the 1:1 degenerate on the product book


# ---------------- the ISRU product placement ------------------------------------


def test_fill_stage_products_places_per_substance_bus_first() -> None:
    """The electrolysis products enter their OWN slots in the D-14 order
    (the bus first), each capped per slot; the substances never cross (a
    chemical cruise stage's FUEL slot gets nothing while the bus LH2 has
    room); the vented excess is the caller's honest report."""
    sim = _sim()
    ship = _designed(sim, "F-1", fams=(CHEM, NTP), fracs=(0.25, 0.75))
    # a chemical cruise stage + an NTP bus: both LH2 fuel slots, one LOX
    st0 = ship.stage_structs[0]
    st0.propellant_kind = "LH2"
    st0.propellant_kind_2 = "LOX"
    share = st0.propellant_cap_kg
    st0.propellant_cap_kg = share / 7.0
    st0.propellant_cap_2_kg = share - share / 7.0
    ship.stage_structs[1].propellant_kind = "LH2"
    ship.set_tanks(0.0)
    placed_f, placed_o = ship.fill_stage_products(2_000.0, 16_000.0)
    # the fuel: bus-first -- the whole 2 t into the bus LH2 slot; the
    # chemical cruise stage's FUEL slot got NOTHING (substances do not
    # cross, and the bus had room for all of it)
    assert placed_f == pytest.approx(2_000.0)
    assert ship.stage_structs[1].propellant_kg == pytest.approx(2_000.0)
    assert st0.propellant_kg == 0.0
    # the O2: only the chemical stage has a LOX slot -> all 16 t placed
    assert placed_o == pytest.approx(16_000.0)
    assert st0.propellant_2_kg == pytest.approx(16_000.0)
    # the cap-bound case: an offer beyond the LOX room places exactly the
    # room and the caller vents the rest (there is no O2 store aboard)
    room = st0.propellant_cap_2_kg - st0.propellant_2_kg
    _f2, placed_o2 = ship.fill_stage_products(0.0, room + 5_000.0)
    assert placed_o2 == pytest.approx(room, abs=1e-6)
    assert room + 5_000.0 - placed_o2 == pytest.approx(5_000.0, abs=1e-6)


def test_kind_room_never_sizes_a_batch_by_foreign_slots() -> None:
    """stage_kind_room_kg sizes the synthesis by the MATCHING slots only
    -- a xenon cruise stage's room cannot mint an LH2 batch (the scout's
    xenon seam, closed at the sizing seam as well)."""
    sim = _sim()
    ship = _designed(sim, "F-2")  # ION cruise + NTP bus
    ship.stage_structs[0].propellant_kind = "xenon"
    ship.stage_structs[1].propellant_kind = "LH2"
    ship.set_tanks(0.0)
    lh2_room = ship.stage_kind_room_kg("LH2")
    assert lh2_room == pytest.approx(
        ship.stage_structs[1].propellant_cap_kg
    )
    assert ship.stage_kind_room_kg("xenon") == pytest.approx(
        ship.stage_structs[0].propellant_cap_kg
    )
    # the LOX room of a stack with no pair slots is honestly zero
    assert ship.stage_kind_room_kg("LOX", second=True) == 0.0


# ---------------- the degenerate anchor discipline ------------------------------


def test_a_uniform_ship_keeps_the_exact_legacy_refine_path() -> None:
    """The anchor discipline: a UNIFORM ship (no structs, no kinds) on a
    27% water crust refines the EXACT legacy 1:1 numbers -- the pool
    arithmetic, the hold draw and the event fields unchanged. The
    witness/golden fleets are uniform: this is why they never rotate."""
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships["U-1"]
    _crust(sim, ship.planet_id, 27.0)
    ship.state = "ORBITING"
    # N54 (dated scene tune): the founding endowment moved to FULL tanks
    # and the synth chain refuses honestly on a full tank (no headroom
    # for the product); the scene places a 50 t headroom -- the legacy
    # 1:1 path itself (ore_kg == kg, the hold draw, o2 0.0) is unchanged.
    ship.fuel_kg = ship.fuel_cap_kg - 50_000.0
    ship.hold_kg = 25_000.0
    hold0, tank0 = ship.hold_kg, ship.fuel_kg
    assert sim.refine("U-1")
    ev = sim.drain_events()[-1]
    assert ev["event"] == "ISRU_REFINED"
    assert ev["ore_kg"] == pytest.approx(ev["kg"], rel=1e-12)
    assert ev["o2_kg"] == 0.0
    assert ship.hold_kg == pytest.approx(hold0 - ev["ore_kg"], abs=0.01)
    assert ship.fuel_kg == pytest.approx(tank0 + ev["kg"], abs=0.01)
