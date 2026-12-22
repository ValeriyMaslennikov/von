"""CORE-1 variant B / B-9: the PER-STAGE degradation books (TZ-CORE-1-
VARIANT-B §13, cycle 9, night 38).

The §10.1 p.3 remainder closed: a DESIGNED stack's non-bus stages keep
their OWN wing degradation books (panel_dose / panel_health), aged by
the same flux factor and the same curve as the ship's -- no new
constant. The 3-R discipline: None (the class default) = "no own book" --
the stage's wing follows the ONE ship-level book (every pre-B-9 pickle
and every uniform ship read exactly that; no migration, NO INVENTED
AGE); a NUMBER = the stage's own pair, written only by the aging driver
(_age_ship_panels) and the full-farm overhaul (repair_panels). The
θ-supplement reads the stage's OWN health (None -> the ship's,
byte-identical for every pre-slice stack); the bus stage never books
its own (R2: the hull's farm IS the ship's book). Pinned:

- the birth seeding (a stage born with its own wing starts at 0.0/1.0,
  a genuinely NEW wing; wingless and bus stages stay None);
- the aging driver: the own dose accrues at the SAME flux as the ship
  book, the ship book's sequence untouched (the witness hashes uniform
  fleets' panel_health -- their paths are the anchors');
- warp == many small steps for the own book (the ship-book pin's
  discipline, tests/test_panel_degradation.py);
- the θ honesty: an aged own wing delivers less, a repaired wing
  recovers, a None book follows the ship's, zero-wing stages +0.0 W;
- repair_panels: the refusal gate reads the WHOLE farm and one lot is
  the FULL overhaul (the ship book + every own book reset; the price
  unchanged -- class-C registered);
- observability: panel_health rides stage_books ONLY for own-wing
  stages (uniform stacks publish no stage_books at all);
- the uniform byte-identity: the ship book ages exactly as before and
  no stage key ever appears.
"""

from __future__ import annotations

import pickle
import sys

import pytest

sys.path.insert(0, ".")

from tests.test_stage_power import _power_genome, _sim, _spawn

from vnp_sim.core.si import TICKS_PER_YEAR
from vnp_sim.units.unit import panel_health_of_dose
from vnp_sim.universe.sim import SimState

ION = "electric-ion"
NTP = "nuclear-thermal"
# The reference local wing of the B-4 tests: 300 m2 on the cruise stage,
# zero records on the bus (apply_design forces the bus record to zeros).
WING = [[300.0, 0, 0.0], [0.0, 0, 0.0]]


def _winged(sim: SimState, ship_id: str = "P-1"):
    """The standard ion-cruise + NTP-bus child with a 300 m2 wing on the
    cruise stage (the test_stage_power idiom; the bus books nothing)."""
    ship = _spawn(sim, ship_id, _power_genome(WING))
    assert ship.stage_structs[0].stage_energy().panels_m2 == 300.0
    return ship


def _age(sim: SimState, ship, n_ticks: int) -> None:
    """The aging driver through its ONE call site (the per-tick path):
    TRANSIT pins flux_factor to exactly 1.0 (the class-C cruise rate)."""
    ship.state = "TRANSIT"
    sim._age_ship_panels(ship, n_ticks)


# ---------------- §13 п.1: the fields + the birth seeding ---------------------


def test_own_wing_books_seed_at_birth_wingless_stay_none() -> None:
    sim = _sim()
    ship = _winged(sim)
    st0, st1 = ship.stage_structs
    # the cruise stage was BORN with its wing: its books are the honest
    # birth state (a new wing, exactly what the ship's own books read at
    # spawn -- no invented age).
    assert st0.panel_dose == 0.0 and st0.panel_health == 1.0
    # the bus stage books nothing (R2: the hull's farm IS the ship's book)
    assert st1.panel_dose is None and st1.panel_health is None
    # the None sentinel follows the ship book; the own book is itself
    assert st1.stage_panel_health(0.7) == 0.7
    ship.panel_health = 0.7
    assert st0.stage_panel_health(0.7) == 1.0
    # a wingless designed stack stays all-None (the plain B-2 design)
    plain = _spawn(sim, "P-2", _power_genome(()))
    assert all(st.panel_health is None for st in plain.stage_structs)


def test_pre_slice_pickle_follows_the_ship_book_and_never_accrues() -> None:
    """The era-strip pin (the test_save_migration idiom): a pickle whose
    structs predate the B-9 fields reads None and NEVER ages an own
    book -- the wing follows the ship's one book, byte-identical."""
    sim = _sim()
    ship = _winged(sim)
    st0 = ship.stage_structs[0]
    st0.panel_dose = 1.5
    st0.panel_health = 0.8
    # the EXACT __dict__ a pre-B-9 pickle carried:
    for f in ("panel_dose", "panel_health"):
        st0.__dict__.pop(f, None)
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["P-1"]
    st0r = r.stage_structs[0]
    assert "panel_health" not in st0r.__dict__  # the strip survived
    assert st0r.panel_health is None  # the class default, never materialized
    _age(restored, r, TICKS_PER_YEAR)
    assert st0r.panel_health is None  # no migration, no invented age
    assert st0r.stage_panel_health(r.panel_health) == r.panel_health
    # the ship book aged exactly the one-year dose at flux 1.0
    assert r.panel_dose == pytest.approx(1.0, rel=1e-12)
    assert r.panel_health == pytest.approx(panel_health_of_dose(1.0), rel=1e-12)


# ---------------- §13 п.2: the aging driver -----------------------------------


def test_own_wing_accrues_at_the_same_flux_ship_book_untouched() -> None:
    sim = _sim()
    ship = _winged(sim)
    st0 = ship.stage_structs[0]
    ship_dose_before = ship.panel_dose
    _age(sim, ship, 120)  # two hours of cruise at the 1-AU rate
    dose = 120 / TICKS_PER_YEAR
    assert st0.panel_dose == pytest.approx(dose, rel=1e-12)
    assert st0.panel_health == pytest.approx(panel_health_of_dose(dose), rel=1e-12)
    # the ship book is the same increment it always was (its sequence is
    # the witness's -- the aging driver never touches it for the wing)
    assert ship.panel_dose - ship_dose_before == pytest.approx(dose, rel=1e-12)
    # a second age call accumulates additively on the own book
    _age(sim, ship, 60)
    assert st0.panel_dose == pytest.approx(180 / TICKS_PER_YEAR, rel=1e-12)


def test_warp_equals_many_small_steps_for_the_own_book() -> None:
    sim = _sim()
    ship = _winged(sim)
    _age(sim, ship, 100_000)
    warp_dose = ship.stage_structs[0].panel_dose
    sim2 = _sim()
    ship2 = _winged(sim2)
    for _ in range(100):
        _age(sim2, ship2, 1_000)
    assert ship2.stage_structs[0].panel_dose == pytest.approx(
        warp_dose, rel=1e-9
    )
    assert ship2.stage_structs[0].panel_health == pytest.approx(
        ship.stage_structs[0].panel_health, rel=1e-9
    )


# ---------------- §13 п.3: the θ honesty ---------------------------------------


def test_stage_local_supply_w_reads_the_own_health() -> None:
    from vnp_sim.engineering.production import ARRAY_ETA

    sim = _sim()
    ship = _winged(sim)
    ship.state = "ORBITING"
    st0 = ship.stage_structs[0]
    # an OLD wing on a FRESH ship: the own book is degraded, the ship's
    # is not -- the θ-supplement must read the OWN book (the §10.1 p.3
    # honesty: a stale wing does not borrow the ship's health).
    st0.panel_dose = 120.0  # two curve lifetimes -- deep in the floor
    st0.panel_health = panel_health_of_dose(120.0)
    assert st0.panel_health < 0.999
    w = ship.stage_local_supply_w(0, 1361.0)
    assert w == pytest.approx(
        300.0 * ARRAY_ETA * 1361.0 * st0.panel_health, rel=1e-12
    )
    # a repaired wing recovers (the overhaul reset below)
    st0.panel_health = 1.0
    st0.panel_dose = 0.0
    assert ship.stage_local_supply_w(0, 1361.0) == pytest.approx(
        300.0 * ARRAY_ETA * 1361.0, rel=1e-12
    )
    # a None book (the pre-B-9 pickle) follows the ship's -- bit-exact
    st0.__dict__.pop("panel_health", None)
    ship.panel_health = 0.5
    assert ship.stage_local_supply_w(0, 1361.0) == pytest.approx(
        300.0 * ARRAY_ETA * 1361.0 * 0.5, rel=1e-12
    )
    # the bus stage (zero records) adds exactly +0.0 W
    assert ship.stage_local_supply_w(1, 1361.0) == 0.0


# ---------------- §13 п.4: the full-farm overhaul -----------------------------


def test_repair_panels_is_a_full_farm_overhaul_one_lot(monkeypatch) -> None:
    import vnp_sim.engineering.production as prod

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    from vnp_sim.engineering.production import (
        PANEL_PART_MASS_KG,
        SHIP_DRY_REF_KG,
        ensure_stocks,
    )

    sim = _sim()
    ship = _winged(sim)
    ship.state = "ORBITING"
    st0 = ship.stage_structs[0]
    # the whole farm is old: the ship book AND the own book
    ship.panel_health = 0.6
    ship.panel_dose = 30.0
    st0.panel_health = 0.5
    st0.panel_dose = 60.0
    lot = PANEL_PART_MASS_KG * max(0.1, ship.dry_kg / SHIP_DRY_REF_KG)
    stocks = ensure_stocks(ship)
    stocks.setdefault("spares", {})["panel_set"] = lot * 3
    assert sim.repair_panels("P-1") is True
    # one lot, the price unchanged (class-C: the lot covers every wing)
    assert ship.panel_health == 1.0 and ship.panel_dose == 0.0
    assert st0.panel_health == 1.0 and st0.panel_dose == 0.0
    assert stocks["spares"]["panel_set"] == pytest.approx(lot * 2, rel=1e-9)
    # the refusal gate reads the WHOLE farm: the ship book fresh, the
    # own book degraded -> the repair STILL proceeds (and resets all)
    st0.panel_health = 0.4
    st0.panel_dose = 90.0
    assert sim.repair_panels("P-1") is True
    assert st0.panel_health == 1.0 and ship.panel_health == 1.0
    # everything healthy -> panels_healthy (no lot spent)
    spares_before = stocks["spares"]["panel_set"]
    assert sim.repair_panels("P-1") is False
    assert ship.last_result == "panels_healthy"
    assert stocks["spares"]["panel_set"] == spares_before


# ---------------- §13 п.5: the observability mirror ---------------------------


def test_stage_books_carry_the_own_health_only_for_own_wings() -> None:
    sim = _sim()
    ship = _winged(sim)
    ship.state = "ORBITING"
    ship.stage_structs[0].panel_dose = 10.0
    ship.stage_structs[0].panel_health = panel_health_of_dose(10.0)
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert "panel_health" in books[0]
    assert books[0]["panel_health"] == pytest.approx(
        panel_health_of_dose(10.0), rel=1e-4
    )
    assert "panel_health" not in books[1]  # the bus books nothing
    # a None own book (the pre-B-9 strip) publishes NOTHING
    ship.stage_structs[0].__dict__.pop("panel_health", None)
    ship.stage_structs[0].__dict__.pop("panel_dose", None)
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert "panel_health" not in books[0]
    # the ship-level chain book is still the one channel for uniform
    sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    uni = sim.ships["U-1"]
    obs = sim._bot_observation(uni)["ship"]
    assert "stage_books" not in obs  # uniform: no stage card at all


# ---------------- the uniform byte-identity ------------------------------------


def test_uniform_ship_ages_exactly_as_before() -> None:
    sim = _sim()
    sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    uni = sim.ships["U-1"]
    uni.state = "TRANSIT"
    assert uni.stage_structs == ()
    sim._age_ship_panels(uni, 5 * TICKS_PER_YEAR)
    assert uni.panel_dose == pytest.approx(5.0, rel=1e-12)
    assert uni.panel_health == pytest.approx(panel_health_of_dose(5.0), rel=1e-12)
    # and the aging never grew structs or keys on the uniform craft
    assert uni.stage_structs == ()
    view = uni.to_view(sim.tick, sim)
    assert "stage_families" not in view and "fuel_kinds" not in view
