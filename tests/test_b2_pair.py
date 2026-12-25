"""The N49-B2 pin matrix (canon TZ-PHYSICAL-ENGINEERING-REALISM §22, the
contract FROZEN BEFORE CODE at commit d8bb407; the pair-bus slice 1 core
+ the audit pins of what already exists):

    (a) the PAIR-BUS birth endowment: the mixture grant draws BOTH halves
        from the parent's REAL stocks (LH2 out of the LH2 slots, LOX out
        of the LOX slots, the min-link sizing, the in-ratio draws and
        fill -- no substance is ever relabeled);
    (b) an ABSENT half refuses `substance_mismatch` before any book
        moves (never a silently incomplete pair);
    (d) the kinded PUMP moves each slot by its own substance (the audit
        pin: the B-12 semantics exist and refuse mismatches);
    (e) the UNIFORM/storable births never enter the pair paths (the
        legacy byte-identity is structural, not incidental);
    (f) the MIXTURE draw caps at the MIN-LINK: a one-half shortage
        limits the burn (never substitutes one substance for another).

The remaining contract pins ride the corpus (the min-link stock read,
the O/F draw, the per-reagent cryo) -- the B-1 matrix (b1_chain) and the
substance battery already pin them; this file carries the pair-bus
delta.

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


