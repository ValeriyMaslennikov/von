"""The N49-B2 pin matrix (canon TZ-PHYSICAL-ENGINEERING-REALISM §22, the
contract FROZEN BEFORE CODE at commit d8bb407; the pair-bus slice 1 core
+ the audit pins of what already exists):

    (a) the PAIR-BUS birth endowment: the mixture grant draws BOTH halves
        from the parent's REAL stocks (LH2 out of the LH2 slots, LOX out
        of the LOX slots, the min-link sizing, the in-ratio draws and
        fill -- no substance is ever relabeled);
    (b) an ABSENT half refuses `substance_mismatch` before any book
        moves (never a silently incomplete pair); [the contract (a)
        refusal clause]
    (b-tickets) the pair stage's ticket paths (the landing gate, the
        ascent-kind reserve, the strand bus-reserve) read the MIN-LINK
        (stage_fuel_kg): a chemical pair holding m kg in-ratio and a
        chemical storable single-slot holding the same m kg are the
        SAME craft to every path -- bit-identical tickets, gates and
        refusals, and the destroyed-LOX pair reads exactly like the
        empty storable tank; [the contract's own pin (b)]
    (c) the pair child's transit cryo books BOTH slots at their OWN
        T_sat/h_vap schools (LH2 20.3 K the first limiter), the N43
        separation feeds the primary cooler first, and the pair's draw
        is the SUM of the two per-slot demands -- never one slot's
        book; [the contract's own pin (c)]
    (d) the kinded PUMP moves each slot by its own substance (the audit
        pin: the B-12 semantics exist and refuse mismatches);
    (e) the UNIFORM/storable births never enter the pair paths (the
        legacy byte-identity is structural, not incidental);
    (f) the MIXTURE draw caps at the MIN-LINK: a one-half shortage
        limits the burn (never substitutes one substance for another).

With (b-tickets) and (c) the N49-B2 matrix (a)-(f) of canon §22 is
FULLY landed: every remaining contract pin rides the corpus (the
min-link stock read, the O/F draw, the per-reagent cryo) -- the B-1
matrix (b1_chain) and the substance battery already pin them; this
file carries the pair-bus delta.

The N50 restoration record (2026-12-50, the honest finding of the
interrupted session's recovery -- the pins' physics unchanged):

- THE DRAFT WAS REVERTED, THE KERNEL WAS RIGHT. The interrupted
  session's uncommitted economy.py special-cased the pair birth as TWO
  separate kind stocks (an LH2 draw + a LOX draw, a min() over
  kind_stock('LH2') and kind_stock('LOX')). That model is false: LOX is
  NEVER a primary kind (the B-5 rule -- it rides only as the chemical
  pair's second slot), so kind_stock('LOX') reads 0.0 and the draft's
  min-link collapsed to zero on EVERY pair birth -- and its
  draw_tanks_ordered(..., 'LOX') would have raised the LOUD
  caller-contract ValueError the first time the gates let it through.
  The canon §22 audit's own words -- the min-link stage_fuel_kg, the
  O/F draw choke point, the kinded grants "verified at 22db24e, NEVER
  TO BE REINVENTED" -- are the true implementation: a chemical pair
  reads as ONE LH2-kind stock (kind_stock_kg sums stage_fuel_kg, the
  per-stage min-link), every kinded draw splits in-ratio inside
  _draw_tank (B-3), the kinded fill splits in-ratio inside _fill_tank,
  and a destroyed LOX half collapses stage_fuel_kg -- and so
  kind_stock('LH2') -- to exactly 0.0, which is the honest
  absent-half refusal through the EXISTING kinded-short semantics.
  Slice 1 therefore lands as: zero new economy code (the draft's four
  hunks reverted), the pins below prove the kernel's pair semantics at
  the birth seam, and the ONE new kernel line survives in
  Ship._draw_tank -- the raw-over-draw cap at the effective stock
  (pin (f): a booked kg never changes, an over-draw beyond the
  min-link limits the burn instead of silently spending an unburnable
  3:1 relabeled debit).
- The pair BIRTH pins (a)/(b) run at WOLF-359-P1, the legacy battery's
  gentlest world (v_orb 1879 m/s, g 2.123): the chemical landing
  ticket of a ~300 t child is ~171 t there -- a 200 t-mix parent can
  honestly feed it. eps-eri-p1 (the draft's own scene) prices the same
  ticket in megatons: no honest parent of this class feeds a pair child
  there, and the pin would measure the cradle's gravity, not the pair.
  The battery runs VON_SOLAR_LEGACY=1 (conftest), so the real-universe
  sol-ceres is not addressable here.
- HOLD_FEED_KG stays the draft's own 2,000,000 t: at that hold the
  parent is TOO HEAVY TO LAND (TWR 0.91 on wolf-359-p1) -- its own
  landing keep comes back None -> 0.0 (the kernel's honest
  unlandable-parent branch), freeing the whole min-link for the pair
  endowment. A LANDABLE parent (hold ~450 t) needs ~485 t of keep
  mixture: the feasibility-with-keep paths cannot produce a SUCCESS
  scene at the corpus' ship scale on any legacy world -- registered as
  the honest leftover (a dedicated keep-refusal pin is the next
  slice's candidate).
- The reference split is (0.6, 0.4): the validator's 20 km/s mission dv
  rides the ION share, and the child's mutated fuel_frac CLAMPS to
  <= 1.6 (Genome.FUEL_FRAC_MAX) -- at the draft's (0.25, 0.75) the
  mutated draw dips to ~19 km/s and the honest design_invalid buries
  the pair semantics the pins exist to measure.
- The pins use the corpus' honest-channel retry idiom (pin (e) below,
  and every bot birth in the wild): each refused attempt redraws the
  bounded mutation (build_attempts) with the books restored between
  attempts, and the pin asserts on the first PAIR-preserving draw that
  can pay for its own landing. A degraded draw either refuses honestly
  (kind-short/stranded) or builds WITHOUT a pair -- and then fails the
  pin's own pair asserts below: a polluted success can never pass
  silently.
"""

from __future__ import annotations

import pytest

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import CHEM_STAGE_O_F
from vnp_sim.universe.sim import SimState

SEED = 20261249
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
# the parent orbits TOO HEAVY TO LAND (2.3 Mt at TWR 0.91 on wolf-359-p1):
# its own landing keep is honestly None -> 0.0, so the min-link endowment
# and the top-up measure the PAIR stocks alone -- and the build cost has
# unlimited headroom. A landable parent (hold ~450 t) prices its own
# keep at ~485 t of mixture: no honest mix that fits the bus slots could
# ever feed both the keep and the child's 171 t landing on this world.
HOLD_FEED_KG = 2_000_000.0
PAIR_STAR = "wolf-359"
PAIR_WORLD = "wolf-359-p1"

# the reference pair-bus designed stack: the CHEM bus stage carries the
# LOX half (the family's struct), so kinds ("xenon", "LH2") + a chemical
# bus == a PAIR bus child
PAIR_FAMS = (ION, CHEM)
PAIR_KINDS = ("xenon", "LH2")


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _crust(sim: SimState, planet_id: str, water_pct: float) -> None:
    planet = sim.planet(planet_id)
    object.__setattr__(
        planet, "chemistry", (("SiO2", 40.0), ("H2O", float(water_pct)))
    )


def _pair_genome(fams=PAIR_FAMS, kinds=PAIR_KINDS) -> Genome:
    return Genome(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=tuple(fams),
        # the ion share carries the validator's 20 km/s mission dv
        # THROUGH the mutation clamp (fuel_frac -> <= 1.6, fracs +-10%);
        # the bus keeps ~290 t -- two orders above the Ceres landing
        # ticket the pair must hold
        stage_fuel_frac=(0.6, 0.4),
        stage_tank_kinds=tuple(kinds),
        traits=dict(TRAITS),
    )


def _pair_parent(sim: SimState, ship_id: str, mix_kg: float):
    """A designed PAIR-bus mother with a real mixture endowment: the
    chem bus pair filled in-ratio via the substance-honest fill."""
    sim.spawn_ship(
        ship_id, PAIR_STAR, PAIR_WORLD, is_bot=False, genome=_pair_genome()
    )
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    # fill the pair via the honest mixture fill (both slots in-ratio)
    ship.fill_stage_tanks(mix_kg, "LH2")
    return ship


def _pair_bus_struct(ship):
    return ship.stage_structs[ship.bus_stage_index]


# ---------------- (a) the pair endowment -----------------------------------------


def test_pin_a_the_pair_endowment_draws_both_halves_in_ratio() -> None:
    sim = _sim()
    _crust(sim, PAIR_WORLD, 27.0)
    parent = _pair_parent(sim, "P-1", mix_kg=200_000.0)
    st = _pair_bus_struct(parent)
    assert st.propellant_kind == "LH2" and st.propellant_kind_2 == "LOX"
    lh2_0 = float(st.propellant_kg)
    lox_0 = float(st.propellant_2_kg)
    pool_0 = float(parent.fuel_kg)
    # the honest channel retries: every refused attempt redraws the
    # bounded mutation and the M3 rollbacks below restore the books,
    # so the deltas this pin measures come from the ONE successful
    # pair draw (a degraded draw either refuses -- strand/kind-short --
    # or builds WITHOUT a pair and fails the child asserts below)
    built = False
    for _ in range(400):
        parent.hold_kg = HOLD_FEED_KG
        if sim.build_child("P-1", design=dict(_pair_genome().as_dict())):
            built = True
            break
    assert built
    child = sim.ships["P-1-c1"]
    cst = _pair_bus_struct(child)
    # the built child IS a pair bus: the draw kept the chemical LH2 bus
    assert cst.propellant_kind == "LH2" and cst.propellant_kind_2 == "LOX"
    # the child's pair holds BOTH halves, split in-ratio (the fill is the
    # honest mixture split; the endowment drew the same kg off the two
    # real stocks)
    assert cst.propellant_kg > 0.0
    assert cst.propellant_2_kg > 0.0
    assert cst.propellant_2_kg / cst.propellant_kg == pytest.approx(
        CHEM_STAGE_O_F, rel=1e-9
    )
    assert child.fuel_kg == pytest.approx(
        cst.propellant_kg + cst.propellant_2_kg, rel=1e-9
    )
    # the parent's REAL books: the LH2 slot lost its part, the LOX slot
    # lost its part -- no substance relabeled anywhere
    d_lh2 = lh2_0 - float(st.propellant_kg)
    d_lox = lox_0 - float(st.propellant_2_kg)
    assert d_lh2 > 0.0 and d_lox > 0.0
    assert d_lox / d_lh2 == pytest.approx(CHEM_STAGE_O_F, rel=1e-6)
    assert pool_0 - parent.fuel_kg == pytest.approx(d_lh2 + d_lox, rel=1e-6)
    # the endowment is capped by the parent's EFFECTIVE mixture (the
    # min-link): the child never receives more than the parent can burn
    assert child.fuel_kg <= pool_0 + 1e-6


# ---------------- (b) the absent half -------------------------------------------


def test_pin_b_an_absent_lox_half_refuses_before_any_book_moves() -> None:
    sim = _sim()
    _crust(sim, PAIR_WORLD, 27.0)
    parent = _pair_parent(sim, "P-2", mix_kg=200_000.0)
    st = _pair_bus_struct(parent)
    # destroy the LOX half: the parent carries LH2 it cannot BURN as a
    # pair (the min-link collapses to zero) -- a pair child must refuse
    st.propellant_2_kg = 0.0
    parent._sync_fuel_from_stocks()
    pool_0 = float(parent.fuel_kg)
    lh2_0 = float(st.propellant_kg)
    # the honest channel retries until the PAIR draw meets the absent
    # half: a degraded draw refuses honestly too (the thin 28.6 t pool
    # cannot buy the Ceres landing either way), and NO draw can BUILD
    # here -- the pair needs both halves, the degraded kinds cannot
    # afford the landing -- so the refusal below is the only exits
    saw_substance = False
    for _ in range(400):
        parent.hold_kg = HOLD_FEED_KG
        if not sim.build_child("P-2", design=dict(_pair_genome().as_dict())):
            if parent.last_result == "substance_mismatch":
                saw_substance = True
                break
    assert saw_substance
    # nothing moved: the rollback restored the pool and the partitions
    assert float(st.propellant_kg) == pytest.approx(lh2_0, rel=1e-9)
    assert float(st.propellant_2_kg) == 0.0
    assert parent.fuel_kg == pytest.approx(pool_0, rel=1e-9)
    assert "P-2-c1" not in sim.ships


# ---------------- (d) the kinded pump audit -------------------------------------


def test_pin_d_the_pump_moves_each_slot_by_its_own_substance() -> None:
    sim = _sim()
    parent = _pair_parent(sim, "P-3", mix_kg=150_000.0)
    st = _pair_bus_struct(parent)
    # the manifold claim rides the genome (the pump's hardware gate)
    from dataclasses import replace

    parent.genome = replace(parent.genome, cross_feed=True)
    parent.state = "LANDED"
    # slot=1 (LH2) pumps up to the ion cruise stage (a xenon tank): the
    # SUBSTANCES mismatch -- the refusal fires before any book moves
    lh2_0 = float(st.propellant_kg)
    assert not sim.pump_stage("P-3", parent.bus_stage_index, 0, 100.0, slot=1)
    assert float(st.propellant_kg) == pytest.approx(lh2_0, rel=1e-9)


# ---------------- (e) the uniform paths never enter -----------------------------


def test_pin_e_uniform_births_never_enter_the_pair_paths() -> None:
    sim = _sim()
    sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    parent = sim.ships["U-1"]
    parent.state = "ORBITING"
    parent.set_tanks(parent.fuel_cap_kg)
    pool_0 = float(parent.fuel_kg)
    parent.hold_kg = HOLD_FEED_KG
    # the plain UNIFORM child (no stage_engines): the kinded/pair blocks
    # are structurally unreachable -- the legacy float path verbatim
    # (the honest channel retries: the mutation redraws on refusal)
    built = False
    for _ in range(400):
        parent.hold_kg = HOLD_FEED_KG
        parent.set_tanks(parent.fuel_cap_kg)
        if sim.build_child("U-1", design={}):
            built = True
            break
    assert built
    child = sim.ships["U-1-c1"]
    assert child.genome.is_stage_designed is False
    assert child.fuel_kg == pytest.approx(pool_0 * 0.4, rel=1e-9)
    # the parent paid the endowment AND the bench's acceptance fire (the
    # uniform byte-identity itself is the corpus batteries' own ground)
    assert parent.fuel_kg < pool_0 * 0.6


# ---------------- (f) the min-link mixture draw ---------------------------------


def test_pin_f_the_mixture_draw_caps_at_the_min_link() -> None:
    sim = _sim()
    parent = _pair_parent(sim, "P-4", mix_kg=70_000.0)
    st = _pair_bus_struct(parent)
    # an ASYMMETRIC stock: the LOX half drained to 30 kg -- the effective
    # mixture collapses to min(lh2 x (1+OF), lox x (1+OF)/OF)
    st.propellant_2_kg = 30.0
    parent._sync_fuel_from_stocks()
    eff = min(
        float(st.propellant_kg) * (1.0 + CHEM_STAGE_O_F),
        float(st.propellant_2_kg) * (1.0 + CHEM_STAGE_O_F) / CHEM_STAGE_O_F,
    )
    lh2_0 = float(st.propellant_kg)
    lox_0 = float(st.propellant_2_kg)
    # a burn BEYOND the effective stock debits only the effective mix
    parent.draw_stage_fuel(parent.bus_stage_index, eff * 2.0)
    d_lh2 = lh2_0 - float(st.propellant_kg)
    d_lox = lox_0 - float(st.propellant_2_kg)
    assert d_lh2 == pytest.approx(eff / (1.0 + CHEM_STAGE_O_F), rel=1e-9)
    assert d_lox == pytest.approx(
        eff * CHEM_STAGE_O_F / (1.0 + CHEM_STAGE_O_F), rel=1e-9
    )
    # the shortage NEVER substitutes one substance for another: the LH2
    # slot keeps exactly what the O/F book says, the LOX side is spent
    assert float(st.propellant_2_kg) == pytest.approx(0.0, abs=1e-9)


# ---------------- (b-tickets) the three ticket paths ----------------------------

TICKET_STOCK_KG = 175_000.0


def _chem_single(sim: SimState, ship_id: str, kind: str, stock_kg: float):
    """A DESIGNED ion-cruise + chem-bus craft: with bus kind 'LH2' the
    kernel books the LOX pair (B-3) -- the PAIR stage; with an EXPLICIT
    'storable' bus the single-slot class-C degenerate (the honored
    explicit declaration, the conftest blueprint's own convention).
    Same hull, same families, same engines, same split: the ONLY
    difference is the bus tank's slot structure. (A one-stage designed
    stack is deliberately UNIFORM -- stage_structures returns () for
    n <= 1 -- so the pair rides a two-stage stack, the corpus' own
    convention.)"""
    g = Genome(
        engine_name=ION,
        stages=2,
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=(ION, CHEM),
        stage_fuel_frac=(0.6, 0.4),
        stage_tank_kinds=("xenon", kind),
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, PAIR_STAR, PAIR_WORLD, is_bot=False, genome=g)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    placed = ship.fill_stage_tanks(stock_kg, kind)
    assert placed == pytest.approx(stock_kg, rel=1e-9)
    return ship


def test_pin_b_the_pair_ticket_paths_read_the_min_link_bit_identically() -> None:
    sim = _sim()
    _crust(sim, PAIR_WORLD, 27.0)
    pair = _chem_single(sim, "T-P", "LH2", TICKET_STOCK_KG)
    single = _chem_single(sim, "T-S", "storable", TICKET_STOCK_KG)
    pst = pair.stage_structs[pair.bus_stage_index]
    sst = single.stage_structs[single.bus_stage_index]
    assert pst.propellant_kind_2 == "LOX"
    assert not sst.propellant_kind_2
    # the in-ratio pair holds 25,000 LH2 + 150,000 LOX: the min-link is
    # 175,000.0 EXACTLY on both float paths (25000*7 == 150000*7/6)
    assert float(pst.propellant_kg) == pytest.approx(25_000.0, rel=1e-9)
    # (1) THE ONE SEAM: every ticket path reads stage_fuel_kg -- the pair
    # and the single-slot craft expose THE SAME effective stock,
    # bit-identical (the min-link never spends the fuel slot alone)
    assert (
        pair.stage_fuel_kg(pair.bus_stage_index)
        == single.stage_fuel_kg(single.bus_stage_index)
        == TICKET_STOCK_KG
    )
    assert pair.fuel_kg == single.fuel_kg
    # (2) THE LANDING PATH (the strand gate's can_land mirror of
    # deploy's gates): same ticket, same verdict, same refusal
    v_p = sim._orbit_strand_state(pair)
    v_s = sim._orbit_strand_state(single)
    assert v_p["can_land"] is v_s["can_land"] is True
    assert v_p["landing_kg"] == v_s["landing_kg"]
    assert v_p["stranded"] is v_s["stranded"] is False
    # (3) THE ASCENT-KIND RESERVE PATH: the climb's own claim on the
    # tanks of one substance -- the pair books under its primary kind,
    # the single-slot under storable: the SAME bus phase share (0.4 of
    # the reversed walk), never a fuel-slot-only claim
    assert sim._ascent_kind_reserve_share(
        pair, 50_000.0, "LH2"
    ) == sim._ascent_kind_reserve_share(
        single, 50_000.0, "storable"
    ) == 20_000.0
    # (4) THE STRAND BUS-RESERVE PATH (the anti-strand predicate): the
    # same hypothetical arguments price the same shortage -- covered and
    # short cases -- through the same min-link read
    args_short = dict(
        fire=(pair.bus_stage_index,),
        theta=1.0,
        fuel_req=200_000.0,
        leak_dep=0.0,
        landing_fuel=100_000.0,
        leak_land=0.0,
    )
    args_ok = dict(args_short, fuel_req=50_000.0)
    assert pair._bus_reserve_shortage_at(
        pair.stage_fuel_kg(pair.bus_stage_index), **args_ok
    ) == single._bus_reserve_shortage_at(
        single.stage_fuel_kg(single.bus_stage_index), **args_ok
    ) == 0.0
    assert pair._bus_reserve_shortage_at(
        pair.stage_fuel_kg(pair.bus_stage_index), **args_short
    ) == single._bus_reserve_shortage_at(
        single.stage_fuel_kg(single.bus_stage_index), **args_short
    ) == pytest.approx(125_000.0, rel=1e-9)
    # (5) THE REFUSAL SYMMETRY: a destroyed LOX half collapses the pair's
    # effective stock to exactly the empty single-slot tank -- every
    # gate refuses the same way (the existing need_frac-class semantics,
    # no pair special rules anywhere)
    pst.propellant_2_kg = 0.0
    pair._sync_fuel_from_stocks()
    sst.propellant_kg = 0.0
    single._sync_fuel_from_stocks()
    assert pair.stage_fuel_kg(pair.bus_stage_index) == 0.0
    assert single.stage_fuel_kg(single.bus_stage_index) == 0.0
    d_p = sim._orbit_strand_state(pair)
    d_s = sim._orbit_strand_state(single)
    assert d_p["can_land"] is d_s["can_land"] is False
    # N51 (V-19, dated re-pin): the floors are NO LONGER equal -- the
    # destroyed-LOX pair still carries its ORPHANED primary (25 t LH2 in
    # the surviving slot) as REAL ignition mass, and the fly book prices
    # it (the craft is heavier than the emptied single). The old
    # "the ticket prices the craft, not the tank" premise WAS the V-19
    # defect; the honest floor now prices each craft as it stands.
    from vnp_sim.universe.orbits import (
        low_orbit_speed_ms,
        surface_gravity_ms2,
    )
    from vnp_sim.universe.propulsion import surface_burn_ticket_ignition

    _pl = sim._ship_planet(pair)
    _ue, _th, _st = pair.surface_burn_params()
    _tk_p = surface_burn_ticket_ignition(
        pair.dry_kg + pair.hold_kg + pair.fuel_kg,
        low_orbit_speed_ms(_pl), _th, surface_gravity_ms2(_pl),
        _ue, _st, phase="landing",
    )
    _tk_s = surface_burn_ticket_ignition(
        single.dry_kg + single.hold_kg + single.fuel_kg,
        low_orbit_speed_ms(_pl), _th, surface_gravity_ms2(_pl),
        _ue, _st, phase="landing",
    )
    assert d_p["landing_kg"] == pytest.approx(_tk_p[1], rel=1e-9)
    assert d_s["landing_kg"] == pytest.approx(_tk_s[1], rel=1e-9)
    assert d_p["landing_kg"] > d_s["landing_kg"], (
        "the orphaned primary rides as real mass -- the honest book "
        "prices it"
    )
    assert d_p["stranded"] is d_s["stranded"] is True
    # (6) THE DRAW SIDE: back at the full stock, the same booked burn
    # leaves the same pool, and the pair pays it in-ratio
    pst.propellant_2_kg = 150_000.0
    pair._sync_fuel_from_stocks()
    sst.propellant_kg = TICKET_STOCK_KG
    single._sync_fuel_from_stocks()
    burn = 100_000.0
    pair.draw_stage_fuel(pair.bus_stage_index, burn)
    single.draw_stage_fuel(single.bus_stage_index, burn)
    assert pair.fuel_kg == pytest.approx(single.fuel_kg, rel=1e-9)
    d_lox = 150_000.0 - float(pst.propellant_2_kg)
    d_lh2 = 25_000.0 - float(pst.propellant_kg)
    assert d_lox / d_lh2 == pytest.approx(CHEM_STAGE_O_F, rel=1e-9)


# ---------------- (c) the pair's transit ZBO booking ------------------------------


def test_pin_c_the_pair_transit_zbo_books_both_slots_at_their_own_schools() -> None:
    from vnp_sim.engineering.cryo import (
        CRYO_REAGENT,
        REAGENTS,
        drift_debits_after_zbo,
        ship_cryo_slots,
        tank_area_m2,
        tank_heat_w,
        transit_debits_at_flux,
        zbo_cop,
        zbo_watts,
    )

    sim = _sim()
    _crust(sim, PAIR_WORLD, 27.0)
    # the pair CHILD (the inherited kinds, canon 20) -- the honest
    # channel, the same retry idiom as pin (a)
    parent = _pair_parent(sim, "P-5", mix_kg=200_000.0)
    child = None
    for _ in range(400):
        parent.hold_kg = HOLD_FEED_KG
        if sim.build_child("P-5", design=dict(_pair_genome().as_dict())):
            cand = sim.ships["P-5-c1"]
            cst = cand.stage_structs[cand.bus_stage_index]
            if cst.propellant_kind == "LH2" and cst.propellant_kind_2 == "LOX":
                child = cand
                break
            # a degraded success cannot be the pair under test
            pytest.fail("the first P-5 draw built a non-pair child (fixture dice)")
    assert child is not None
    bus = child.bus_stage_index
    # (1) the LIVE cryo slots: BOTH halves of the pair, at their OWN
    # schools (the one source, CRYO_REAGENT); the xenon auxiliary is not
    # cryo and never lists
    slots = {
        kind: (j, cap, stock)
        for j, kind, cap, stock, _t, _h in ship_cryo_slots(child)
    }
    assert set(slots) == {"LH2", "LOX"}
    assert slots["LH2"][0] == slots["LOX"][0] == bus
    lh2_cap, lox_cap = slots["LH2"][1], slots["LOX"][1]
    assert slots["LH2"][2] > 0.0 and slots["LOX"][2] > 0.0
    # (2) the per-slot demands at the module's own primitives: the LH2
    # cooler is the FIRST LIMITER -- the 20.3 K school costs more watts
    # per intercepted watt (the Carnot book) AND its tank is the bigger
    # shell (rho 71 vs 1141 kg/m3 -> ~6x the area per kg of capacity)
    flux, node_k = 100.0, 280.0
    t_lh2, h_lh2 = CRYO_REAGENT["LH2"]
    t_lox, h_lox = CRYO_REAGENT["LOX"]
    heat_lh2 = tank_heat_w(
        tank_area_m2(lh2_cap, REAGENTS["LH2"].density_kg_m3), t_lh2, flux, node_k
    )
    heat_lox = tank_heat_w(
        tank_area_m2(lox_cap, REAGENTS["LOX"].density_kg_m3), t_lox, flux, node_k
    )
    dem_lh2 = zbo_watts(heat_lh2, t_lh2)
    dem_lox = zbo_watts(heat_lox, t_lox)
    assert t_lh2 < t_lox  # 20.3 K vs 90.2 K
    assert zbo_cop(t_lh2) < zbo_cop(t_lox)  # the colder school is dearer
    assert dem_lh2 > dem_lox  # the LH2 cooler is the binding first limiter
    # (3) the FULL-service booking: BOTH slots held at zero boil, the
    # pair's draw is the SUM of the two per-slot demands -- never one
    transit_s = 10.0 * 365.25 * 86_400.0
    debits, draw_ws = transit_debits_at_flux(
        child, transit_s, flux, reactor_w=dem_lh2 + dem_lox, bus_k=node_k
    )
    assert debits == ()
    assert draw_ws == pytest.approx((dem_lh2 + dem_lox) * transit_s, rel=1e-9)
    # (4) the N43 SEPARATION: a budget that serves exactly the primary
    # leaves the oxidizer boiling at its FULL rate (primary first,
    # never the other order); half the LOX demand halves its debit
    debits, _ = transit_debits_at_flux(
        child, transit_s, flux, reactor_w=dem_lh2, bus_k=node_k
    )
    assert [(j, w, k) for j, w, k, _m in debits] == [(bus, "oxidizer", "LOX")]
    assert debits[0][3] == pytest.approx(heat_lox / h_lox * transit_s, rel=1e-9)
    debits, _ = transit_debits_at_flux(
        child, transit_s, flux, reactor_w=dem_lh2 + dem_lox / 2.0, bus_k=node_k
    )
    assert debits[0][3] == pytest.approx(
        heat_lox / (2.0 * h_lox) * transit_s, rel=1e-9
    )
    # (5) the ZERO-service floor (a dead-man's transit): BOTH slots
    # boil at their own schools -- the pair's book is never one slot's
    debits, draw_ws = transit_debits_at_flux(
        child, transit_s, flux, reactor_w=0.0, bus_k=node_k
    )
    assert draw_ws == 0.0
    by_kind = {k: m for _j, _w, k, m in debits}
    assert set(by_kind) == {"LH2", "LOX"}
    assert by_kind["LH2"] == pytest.approx(heat_lh2 / h_lh2 * transit_s, rel=1e-9)
    assert by_kind["LOX"] == pytest.approx(heat_lox / h_lox * transit_s, rel=1e-9)
    # (6) the same machinery at the debits seam: the listing order feeds
    # the primary cooler first (the N43 discipline inside
    # drift_debits_after_zbo itself)
    rates, draw_w = drift_debits_after_zbo(child, flux, dem_lh2, node_k)
    assert [k for _j, _w, k, _r in rates] == ["LOX"]
    assert draw_w == pytest.approx(dem_lh2, rel=1e-9)


