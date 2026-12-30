"""GEO-12 slice 2 pins: the TAILINGS ECONOMY SEAM + the RE-MILL VERB
(TZ-PLANETARY-GEOLOGY PART XX 62.7; universe/economy.py smelt seam +
reprocess_tailings, night 67).

The night-66 library (tests/test_tailings.py, 18 pins) holds the pure
books: the heap, the TZ 62.6 balance to 1e-9, the regrade floor, the
second-pass share strictly below the first, the never-zero second heap.
These pins hold the ECONOMY wiring:

* gate discipline: books closed -> the smelt payload keeps its exact
  legacy shape (no heap keys), the verb refuses books_off, and nothing
  is ever booked on the ship;
* the gated smelt books its heap on the ship (payload keys additive;
  the store rides the ship's save seam additively);
* the mass identity closes: heap == the returned tailings mass, and
  the drawn content never exceeds the drawn feed;
* the re-mill happy path: product into materials, the LEANER second
  heap replaces the book (never zero), second-pass recovery strictly
  below the primary route share, the pile's composition books lose the
  product's target share and keep everything else;
* every refusal carries its honest reason (no_heap, heap_too_lean,
  heap_too_small, unroutable_residual, heap_drained, plant_busy,
  books_off, prod_chain_off);
* the depletion ladder: consecutive campaigns of the same heap get
  monotonically leaner until the regrade floor refuses.
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery
from vnp_sim.engineering import tailings as tail
from vnp_sim.universe import sim as sim_mod

SEED = 20261207


@pytest.fixture()
def chain_sim(monkeypatch):
    """The production gate OPEN + the typed books ACTIVE + one landed
    ship (the test_production chain_sim + the test_refinery gate)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 1_000_000.0
    return sim, ship


def _load_pile(sim, ship, feed_kg: float, content: dict[str, float],
               typed_kg: float):
    """Load the feedstock pile with a BOOKED composition (the GEO-6
    books). ``typed_kg`` is the parcels' own ROCK mass basis -- the
    realized content rides it AT THE ROUTE SHARES, so the content sum
    is strictly BELOW the basis (a 43%-Fe magnetite parcel realizes
    ~its grade times the route share, never its whole mass)."""
    stocks = prod.ensure_stocks(ship)
    stocks["feedstock"] = float(stocks.get("feedstock", 0.0)) + feed_kg
    ship.feed_contained_kg = dict(content)
    ship.feed_typed_kg = float(typed_kg)
    assert sum(content.values()) < typed_kg, "content rides the basis at route shares"


def _heap_of(ship) -> dict | None:
    store = getattr(ship, "tailings_books", None) or {}
    if not store:
        return None
    return next(iter(sorted(
        store.values(), key=lambda b: -float(b.get("tailings_kg", 0.0))
    )))


def _events(sim, name: str):
    out = [e for e in sim.pending if e.get("event") == name]
    sim.pending.clear()
    return out


# ---------------------------------------------------------------------------
# 1. Gate discipline
# ---------------------------------------------------------------------------

def test_gate_closed_neither_books_nor_emits(monkeypatch) -> None:
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    # books closed: the typed gate stays off
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("C-0", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 500_000.0
    stocks = prod.ensure_stocks(ship)
    stocks["feedstock"] = 50_000.0
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    ev = _events(sim, "MATERIALS_SMELTED")[-1]
    # the payload keeps its exact legacy shape: NO heap keys
    assert "heap_id" not in ev
    assert "heap_kg" not in ev
    assert "mix_frac" not in ev
    assert getattr(ship, "tailings_books", None) in (None, {})
    # and the verb refuses honestly
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "books_off"


def test_prod_chain_closed_refuses_first() -> None:
    # the production chain gate is checked BEFORE the books gate: the
    # historical precedence of the chain verbs
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("C-0", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    assert prod.PROD_CHAIN is False
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "prod_chain_off"


# ---------------------------------------------------------------------------
# 2. The gated smelt books its heap
# ---------------------------------------------------------------------------

def test_the_smelt_books_the_heap_on_the_ship(chain_sim) -> None:
    sim, ship = chain_sim
    # a rich booked pile: magnetite-class parcels whose routes realize
    # 8 t of Steel-304 and 6 t of Si on a 60-t rock basis; the OTHER
    # material rides the heap after a Steel pass
    _load_pile(sim, ship, 200_000.0,
               {"Steel-304": 8_000.0, "Si-monocrystal": 6_000.0},
               typed_kg=60_000.0)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    ev = _events(sim, "MATERIALS_SMELTED")[-1]
    # the payload keys are ADDITIVE (the legacy keys all still present)
    for key in ("produced_kg", "feed_used_kg", "tailings_kg", "slag_kg",
                "wear", "mix_frac"):
        assert key in ev, key
    assert "heap_id" in ev and "heap_kg" in ev and "heap_grade_wt" in ev
    # the heap lands exactly on the RETURNED tailings mass (the seam's
    # net-of-slag convention)
    heap = tail.TailingsBook.from_dict(
        ship.tailings_books[ev["heap_id"]]
    )
    assert heap.tailings_kg == pytest.approx(ev["tailings_kg"], abs=0.11)
    assert heap.typed is True
    # the OTHER material rides the heap intact; the target's residual is
    # the drawn share minus the product
    assert "Si-monocrystal" in heap.residual_content
    assert heap.residual_content["Steel-304"] < 8_000.0
    # the TZ 62.6 identity holds on the booked facts
    assert (
        heap.residual_useful_kg + heap.residual_water_kg + heap.gangue_kg
        + heap.first_pass_yield_kg + heap.implied_vents_kg
        == pytest.approx(heap.source_batch_kg, abs=1e-9)
    )
    # the heap's grade is a REAL grade (above the regrade floor after a
    # rich magnetite pass): the campaign below must find it feasible
    assert heap.grade_residual_wt > tail.MIN_REGRADE_WT


def test_the_store_rides_the_ship_additively(chain_sim) -> None:
    # a pre-slice ship (no tailings_books attribute at all) is created
    # by the plain spawn path and reads empty; after a pass the store
    # exists and its dicts are JSON-safe (the save seam's discipline)
    import json

    sim, ship = chain_sim
    assert getattr(ship, "tailings_books", None) in (None, {})
    _load_pile(sim, ship, 100_000.0, {"Steel-304": 5_000.0},
               typed_kg=40_000.0)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    store = ship.tailings_books
    assert len(store) == 1
    json.dumps(store)  # JSON-safe: the additive save discipline


# ---------------------------------------------------------------------------
# 3. The re-mill campaign
# ---------------------------------------------------------------------------

def _big_heap_sim(monkeypatch, *, content=None, feed_kg: float = 500_000.0,
                  window_ticks: int = 2000):
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("R-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 5_000_000.0
    content = content or {"Steel-304": 30_000.0, "Si-monocrystal": 4_000.0}
    _load_pile(sim, ship, feed_kg, content, typed_kg=4.0 * sum(content.values()))
    # the chain window is ELAPSED-TIME paced since the LAST chain stamp
    # (chain_budget_kg), and a fresh ship's first window is one decision
    # period regardless of the clock -- so: a small first pass STAMPS
    # the window, sim.step() grows the budget honestly (the plant's own
    # power x elapsed time), and the SECOND pass draws the big window.
    # No internal pokes anywhere.
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    sim.step(window_ticks)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    return sim, ship


def _largest_heap_id(ship) -> str:
    """The campaign's own pick: the largest heap book on the ship."""
    store = ship.tailings_books
    return max(store, key=lambda h: float(store[h]["tailings_kg"]))


def test_the_remill_happy_path_full_ledger(monkeypatch) -> None:
    sim, ship = _big_heap_sim(monkeypatch)
    # a fresh window for the campaign (the smelt consumed the last one)
    sim.step(2000)
    store = ship.tailings_books
    heap_id = _largest_heap_id(ship)
    book0 = tail.TailingsBook.from_dict(store[heap_id])
    assert book0.tailings_kg >= tail.MIN_REPROCESS_BATCH_KG
    stocks0 = dict(prod.ensure_stocks(ship))
    feed0 = float(stocks0["feedstock"])
    steel0 = float(stocks0.get("materials", {}).get("Steel-304", 0.0))
    steel_pile_before = float(ship.feed_contained_kg.get("Steel-304", 0.0))
    si_pile_before = float(ship.feed_contained_kg.get("Si-monocrystal", 0.0))
    assert sim.reprocess_tailings(ship.id, "Steel-304") is True
    ev = _events(sim, "MATERIALS_REPROCESSED")[-1]
    assert ev["heap_id"] == heap_id
    assert ev["material"] == "Steel-304"
    # the product landed in materials
    stocks1 = prod.ensure_stocks(ship)
    assert stocks1["materials"]["Steel-304"] == pytest.approx(
        steel0 + ev["produced_kg"], abs=0.11
    )
    # the SECOND-PASS yield is strictly below the FIRST-PASS share of
    # the residual it reworked (the library's own pin, at the seam)
    share = tail.RECOVERY_SECOND_PASS["Steel-304"]
    assert ev["produced_kg"] == pytest.approx(
        book0.residual_content["Steel-304"] * share, abs=0.11
    )
    # the pile: heap out, leaner heap back, fused overboard
    assert float(stocks1["feedstock"]) == pytest.approx(
        feed0 - book0.tailings_kg + ev["new_heap_kg"], abs=0.11
    )
    # the LEANER second heap: never zero, grade strictly below, same id
    book1 = tail.TailingsBook.from_dict(store[heap_id])
    assert 0.0 < book1.tailings_kg < book0.tailings_kg
    assert book1.grade_residual_wt < book0.grade_residual_wt
    assert ev["new_heap_grade_wt"] == pytest.approx(
        book1.grade_residual_wt, abs=1e-6
    )
    # the pile's composition book lost the product's target share ONLY
    # (the pile book tracks the WHOLE pile -- the heap is a subset: the
    # delta is the campaign's yield, the OTHER rows untouched)
    fb = ship.feed_contained_kg
    assert fb.get("Steel-304", 0.0) == pytest.approx(
        steel_pile_before - ev["produced_kg"], abs=0.11
    )
    assert fb.get("Si-monocrystal", 0.0) == pytest.approx(
        si_pile_before, abs=0.11
    )  # the other rows ride
    # the campaign's energy is the regrind band over the product (the
    # plan's UNROUNDED yield -- the event's produced_kg is the 1-digit
    # payload view, too coarse for the MJ-scale product)
    yield_exact = (
        book0.residual_content["Steel-304"]
        * tail.RECOVERY_SECOND_PASS["Steel-304"]
    )
    assert ev["energy_kj"] == pytest.approx(
        prod.SMELT_E_J_PER_KG["Steel-304"] * tail.REGRIND_ENERGY_MULT
        * yield_exact / 1000.0, abs=1.0
    )
    # the mass ledger closes across the campaign
    assert (
        book0.tailings_kg
        == pytest.approx(
            book1.tailings_kg + ev["produced_kg"] + ev["fused_kg"], abs=0.11
        )
    )


def test_every_refusal_carries_its_honest_reason(monkeypatch) -> None:
    # no heap at all
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("R-0", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "no_heap"
    # a LEAN heap: below the regrade floor
    lean = tail.TailingsBook.from_dict({
        "heap_id": "h-lean", "source_batch_kg": 2000.0,
        "first_pass_yield_kg": 1.0, "tailings_kg": 1999.0,
        "residual_content": {"Steel-304": 1.0}, "residual_water_kg": 0.0,
        "gangue_kg": 1998.0, "grade_residual_wt": 1.0 / 1999.0,
        "created_tick": 0, "typed": True,
    })
    ship.tailings_books = {"h-lean": lean.to_dict()}
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "heap_too_lean"
    # a SMALL heap: below the campaign minimum
    small = tail.TailingsBook.from_dict({
        "heap_id": "h-small", "source_batch_kg": 900.0,
        "first_pass_yield_kg": 1.0, "tailings_kg": 899.0,
        "residual_content": {"Steel-304": 100.0}, "residual_water_kg": 0.0,
        "gangue_kg": 799.0, "grade_residual_wt": 100.0 / 899.0,
        "created_tick": 0, "typed": True,
    })
    ship.tailings_books = {"h-small": small.to_dict()}
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "heap_too_small"
    # an UNROUTABLE residual: no second-pass route for the material
    weird = tail.TailingsBook.from_dict({
        "heap_id": "h-weird", "source_batch_kg": 5000.0,
        "first_pass_yield_kg": 1.0, "tailings_kg": 4999.0,
        "residual_content": {"Unobtanium": 200.0}, "residual_water_kg": 0.0,
        "gangue_kg": 4799.0, "grade_residual_wt": 200.0 / 4999.0,
        "created_tick": 0, "typed": True,
    })
    ship.tailings_books = {"h-weird": weird.to_dict()}
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "unroutable_residual"
    # a heap whose MASS no longer rides the pile: the stale record
    # retires honestly
    gone = tail.TailingsBook.from_dict({
        "heap_id": "h-gone", "source_batch_kg": 4000.0,
        "first_pass_yield_kg": 1.0, "tailings_kg": 3999.0,
        "residual_content": {"Steel-304": 500.0}, "residual_water_kg": 0.0,
        "gangue_kg": 3499.0, "grade_residual_wt": 500.0 / 3999.0,
        "created_tick": 0, "typed": True,
    })
    ship.tailings_books = {"h-gone": gone.to_dict()}
    prod.ensure_stocks(ship)["feedstock"] = 10.0  # the pile was eaten
    assert sim.reprocess_tailings(ship.id) is False
    assert ship.last_result == "heap_drained"
    assert "h-gone" not in ship.tailings_books  # retired, not re-used


def test_the_depletion_ladder_gets_monotonically_leaner(monkeypatch) -> None:
    # consecutive campaigns of the same heap: each pass is strictly
    # leaner, and the ladder ENDS at the regrade floor -- the honest
    # depletion, never an infinite well
    sim, ship = _big_heap_sim(monkeypatch)
    grades = []
    for _ in range(12):
        sim.step(2000)  # a fresh window per campaign (honest pacing)
        ok = sim.reprocess_tailings(ship.id, "Steel-304")
        if not ok:
            assert ship.last_result in ("heap_too_lean", "plant_busy",
                                        "heap_too_small",
                                        "unroutable_residual")
            break
        ev = _events(sim, "MATERIALS_REPROCESSED")[-1]
        store = ship.tailings_books
        after = tail.TailingsBook.from_dict(store[ev["heap_id"]])
        grades.append((ev["new_heap_grade_wt"], after.grade_residual_wt))
    assert len(grades) >= 2, "the campaign ladder never ran"
    for reported, actual in grades:
        # the event's grade is the book's, rounded to the payload's 6
        # digits -- the pair is the same number, not an ordering claim
        assert actual == pytest.approx(reported, abs=1e-6)
    # each campaign's heap grade is strictly below the previous one ON
    # THE BOOK (the unrounded truth: the campaign sequence converges
    # geometrically, and late steps can tie at the event's 6-digit
    # display precision while the books still strictly decrease)
    import itertools
    seq = [b for _, b in grades]
    for a, b in itertools.pairwise(seq):
        assert b < a  # strictly leaner, never zero


def test_the_bot_dispatch_route_exists(chain_sim) -> None:
    # the AI's one execution path: dispatch_bot_action routes the verb
    sim, ship = chain_sim
    sim.dispatch_bot_action(ship.id, {"type": "reprocess_tailings"})
    assert ship.last_result == "no_heap"  # routed and honestly refused
    _load_pile(sim, ship, 100_000.0, {"Steel-304": 5_000.0},
               typed_kg=40_000.0)
    # stamp the window with a small pass, grow it, then the big heap
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    sim.step(2000)
    assert sim.smelt_materials(ship.id, "Steel-304") is True
    sim.step(2000)  # a fresh window for the campaign
    sim.dispatch_bot_action(
        ship.id, {"type": "reprocess_tailings", "material": "Steel-304"}
    )
    assert _events(sim, "MATERIALS_REPROCESSED"), "the route executed"
