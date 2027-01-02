"""MFG-1 (TZ-MANUFACTURING-SYSTEM section 5): the batch ledger pins.

The stage's honest contract, pinned from every side (the entity of 5.2
"Материальная партия" and the provenance law of 5.3 "Сохранение
происхождения"):

- THE BATCH IS ITS OWN BOOK: the dict shape, the JSON round-trip (the
  ship state pickles AND JSON round-trips the ledger verbatim), the
  pruned/sorted deposit rows, the deduped route, the CLIPPED purity
  (the caller's honest realized share -- the constructor never invents
  one);
- MERGE CONSERVES PROVENANCE (5.3 demands origin is never lost on
  merge): per-key deposit sums, mass-weighted purity, the ordered route
  union, both parents' logs plus the merged event -- and a material
  mismatch is an explicit refusal, never a silent blend;
- SPLIT IS PROPORTIONAL IN EVERY BOOK (deposits, booked, purity ride
  the mass fraction to 1e-9; the parent is mutated in place and both
  events land); the degenerate splits refuse;
- DRAW IS THE PHYSICAL PILE (FIFO in list order -- old metal never
  lingers behind new), proportional decrement per touched batch
  (purity invariant), zero-mass rows retired (no zero row lingers),
  short draws HONEST (short:True, drawn<kg -- the caller decides) and
  other materials' rows untouched;
- CONSOLIDATE is the registered Class-B administrative simplification
  over LEDGER_CAP=64 (the ring 64-record precedent): over the cap the
  oldest batches (all but the newest one) collapse into ONE batch at
  the FIFO head -- mass conserved to 1e-9, deposits unioned, the route
  gains "consolidated", and only the batch COUNT is simplified;
- DETERMINISM: identical op sequences from identical inputs (and from
  input dicts built in DIFFERENT insertion orders) produce the identical
  json.dumps of the whole store -- books, not dice;
- the caps hold (history never exceeds HISTORY_CAP) and the tamper
  helper speaks (batch_validate returns the honest complaints).
"""

from __future__ import annotations

import json

import pytest

from vnp_sim.engineering.matbatch import (
    HISTORY_CAP,
    LEDGER_CAP,
    append_event,
    batch_validate,
    consolidate,
    create_batch,
    draw_batches,
    ledger_mass,
    merge_batches,
    next_bid,
    split_batch,
)

MAT = "Ti-6Al-4V"
OTHER = "Steel-304"
TOL = 1e-9


# ---------------- Fixtures: honest hand-built batches ----------------


def _batch(
    bid: str = "b0",
    mass: float = 100.0,
    deposits: dict[str, float] | None = None,
    booked: float = 40.0,
    purity: float | None = None,
    cls: str = "smelted",
    phase: str = "solid",
    route: tuple[str, ...] = ("mine", "smelt"),
    planet: str = "P-1",
    tick: int = 5,
    material: str = MAT,
) -> dict:
    """One clean batch; defaults chosen so purity is a plain 0.4 share."""
    if deposits is None:
        deposits = {"dep-2": 10.0, "dep-1": 5.0}
    if purity is None:
        purity = booked / mass if mass > 0.0 else 0.0
    return create_batch(
        bid=bid,
        material=material,
        mass_kg=mass,
        planet_id=planet,
        deposits=deposits,
        booked_product_kg=booked,
        purity=purity,
        purity_class=cls,
        phase=phase,
        route=list(route),
        tick=tick,
    )


# ---------------- 5.2: the entity and its shape ----------------


def test_next_bid_is_the_tailings_heap_idiom() -> None:
    """The id is the deterministic heap id: owner:tick:material:seq."""
    assert next_bid("ship-7", 1234, "Ti-6Al-4V", 3) == "ship-7:1234:Ti-6Al-4V:3"
    assert next_bid("S-1", 0, MAT, 0) == f"S-1:0:{MAT}:0"


def test_create_batch_shape_and_json_round_trip() -> None:
    """The 12-key dict of the batch's OWN facts, JSON-safe end to end."""
    b = _batch()
    assert list(b) == [
        "bid",
        "material",
        "mass_kg",
        "planet_id",
        "deposits",
        "booked_product_kg",
        "purity",
        "purity_class",
        "phase",
        "route",
        "created_tick",
        "history",
    ]
    assert b["history"] == [{"op": "created", "tick": 5, "kg": 100.0}]
    assert json.loads(json.dumps(b)) == b


def test_create_batch_deposits_pruned_and_sorted() -> None:
    """Non-positive origin rows drop; the surviving keys sort."""
    b = _batch(deposits={"zeta": 3.0, "alpha": -1.0, "mid": 0.0, "beta": 2.0})
    assert list(b["deposits"]) == ["beta", "zeta"]
    assert b["deposits"] == {"beta": 2.0, "zeta": 3.0}


def test_create_batch_purity_clipped() -> None:
    """A share is a share: the caller's purity is clipped to [0, 1]."""
    assert _batch(purity=1.7)["purity"] == 1.0
    assert _batch(purity=-0.3)["purity"] == 0.0
    assert _batch(purity=0.4)["purity"] == 0.4


def test_append_event_caps_the_ring_and_sorts_facts() -> None:
    """History never exceeds HISTORY_CAP; the oldest fall off."""
    b = _batch()
    for i in range(HISTORY_CAP + 40):
        append_event(b, "processed", i, 1.0, note=f"n{i}")
    assert len(b["history"]) == HISTORY_CAP
    assert b["history"][-1]["tick"] == HISTORY_CAP + 39
    assert all(ev["op"] != "created" for ev in b["history"])
    append_event(b, "flagged", 1, 2.0, zeta=1, alpha=2)
    assert len(b["history"]) == HISTORY_CAP
    assert list(b["history"][-1]) == ["op", "tick", "kg", "alpha", "zeta"]


# ---------------- 5.3: merge conserves provenance ----------------


def test_merge_identity() -> None:
    """Mass, deposits, booked conserve; purity is mass-weighted."""
    a = _batch(
        bid="a", mass=100.0, deposits={"d1": 10.0, "d2": 5.0}, booked=40.0, purity=0.4
    )
    b = _batch(
        bid="b",
        mass=300.0,
        deposits={"d2": 15.0, "d3": 7.0},
        booked=60.0,
        purity=0.2,
        route=("smelt", "cast"),
        tick=8,
    )
    m = merge_batches(a, b, bid="m", tick=9)
    assert m["mass_kg"] == pytest.approx(400.0, abs=TOL)
    assert m["deposits"] == pytest.approx({"d1": 10.0, "d2": 20.0, "d3": 7.0}, abs=TOL)
    assert m["booked_product_kg"] == pytest.approx(100.0, abs=TOL)
    assert m["purity"] == pytest.approx((0.4 * 100.0 + 0.2 * 300.0) / 400.0, abs=TOL)
    assert m["route"] == ["mine", "smelt", "cast"]
    assert m["created_tick"] == 5  # the older parent's age
    assert m["planet_id"] == "P-1"
    assert m["phase"] == "solid"
    assert [ev["op"] for ev in m["history"]] == ["created", "created", "merged"]
    assert m["history"][-1]["kg"] == pytest.approx(400.0, abs=TOL)
    assert batch_validate(m) == []
    # the parents are not mutated by the merge
    assert a["mass_kg"] == pytest.approx(100.0, abs=TOL)
    assert b["mass_kg"] == pytest.approx(300.0, abs=TOL)


def test_merge_mixed_class_and_material_refusal() -> None:
    """Different classes -> the honest mixed label; different materials -> refusal."""
    m = merge_batches(
        _batch(cls="electronic"), _batch(cls="pyro"), bid="m", tick=9
    )
    assert m["purity_class"] == "mixed:electronic+pyro"
    with pytest.raises(ValueError, match="material mismatch"):
        merge_batches(_batch(), _batch(material=OTHER), bid="x", tick=9)


def test_split_proportional_and_parent_mutated_in_place() -> None:
    """Every book rides the mass fraction; the parent shrinks in place."""
    a = _batch(
        bid="p", mass=100.0, deposits={"d1": 10.0, "d2": 6.0}, booked=40.0, purity=0.4
    )
    child, parent = split_batch(a, 25.0, bid="c", tick=20)
    assert parent is a  # mutated in place and returned
    assert child["bid"] == "c"
    assert child["created_tick"] == 20
    assert child["mass_kg"] == pytest.approx(25.0, abs=TOL)
    assert child["deposits"] == pytest.approx({"d1": 2.5, "d2": 1.5}, abs=TOL)
    assert child["booked_product_kg"] == pytest.approx(10.0, abs=TOL)
    assert child["purity"] == pytest.approx(0.4, abs=TOL)
    assert child["purity_class"] == "smelted"
    assert child["route"] == ["mine", "smelt"]
    assert child["history"][0] == {"op": "created", "tick": 5, "kg": 100.0}
    assert child["history"][-1] == {"op": "split-out", "tick": 20, "kg": 25.0}
    assert a["mass_kg"] == pytest.approx(75.0, abs=TOL)
    assert a["deposits"] == pytest.approx({"d1": 7.5, "d2": 4.5}, abs=TOL)
    assert a["booked_product_kg"] == pytest.approx(30.0, abs=TOL)
    assert a["history"][-1]["op"] == "split-kept"
    assert a["history"][-1]["kg"] == pytest.approx(75.0, abs=TOL)
    # conservation to 1e-9 across the split
    assert child["mass_kg"] + a["mass_kg"] == pytest.approx(100.0, abs=TOL)
    assert child["booked_product_kg"] + a["booked_product_kg"] == pytest.approx(
        40.0, abs=TOL
    )
    for key, origin in {"d1": 10.0, "d2": 6.0}.items():
        assert child["deposits"][key] + a["deposits"][key] == pytest.approx(
            origin, abs=TOL
        )
    assert batch_validate(child) == []
    assert batch_validate(a) == []


def test_split_refuses_degenerate_kg() -> None:
    """Nothing and everything are not splits."""
    a = _batch(mass=100.0)
    for kg in (0.0, -5.0, 100.0, 150.0):
        with pytest.raises(ValueError):
            split_batch(a, kg, bid="c", tick=1)


# ---------------- draw: the physical pile discipline ----------------


def test_draw_fifo_order_and_partial_residue() -> None:
    """Bids are drawn in list order (oldest first); b1 retires, b2 halves."""
    store = [
        _batch(bid="b1", mass=10.0, deposits={"d1": 1.0}, booked=4.0, purity=0.4),
        _batch(bid="b2", mass=10.0, deposits={"d1": 1.0}, booked=4.0, purity=0.4),
        _batch(bid="b3", mass=10.0, deposits={"d1": 1.0}, booked=4.0, purity=0.4),
    ]
    res = draw_batches(store, MAT, 15.0, tick=7)
    assert res["bids"] == ["b1", "b2"]
    assert res["drawn_kg"] == pytest.approx(15.0, abs=TOL)
    assert res["short"] is False
    assert [b["bid"] for b in store] == ["b2", "b3"]  # b1 retired, no zero rows
    assert store[0]["mass_kg"] == pytest.approx(5.0, abs=TOL)
    assert store[0]["booked_product_kg"] == pytest.approx(2.0, abs=TOL)
    assert store[1]["mass_kg"] == pytest.approx(10.0, abs=TOL)  # untouched
    assert store[0]["history"][-1]["op"] == "drawn"
    assert ledger_mass(store, MAT) == pytest.approx(15.0, abs=TOL)


def test_draw_deposits_aggregation_and_tickless_default() -> None:
    """The result books per-deposit drawn kg; the tick defaults to 0."""
    store = [
        _batch(bid="b1", mass=10.0, deposits={"d1": 2.0, "d2": 1.0}, booked=4.0)
    ]
    res = draw_batches(store, MAT, 4.0, tick=7)
    assert res["bids"] == ["b1"]
    assert res["drawn_kg"] == pytest.approx(4.0, abs=TOL)
    assert res["short"] is False
    assert store[0]["mass_kg"] == pytest.approx(6.0, abs=TOL)
    assert store[0]["deposits"] == pytest.approx({"d1": 1.2, "d2": 0.6}, abs=TOL)
    assert store[0]["booked_product_kg"] == pytest.approx(2.4, abs=TOL)
    assert store[0]["purity"] == pytest.approx(0.4, abs=TOL)  # invariant under draw
    assert res["deposits"] == pytest.approx({"d1": 0.8, "d2": 0.4}, abs=TOL)
    assert res["booked_kg"] == pytest.approx(1.6, abs=TOL)
    assert store[0]["history"][-1] == {"op": "drawn", "tick": 7, "kg": 4.0}
    draw_batches(store, MAT, 1.0)  # the tick-less seam: tick 0
    assert store[0]["history"][-1] == {"op": "drawn", "tick": 0, "kg": 1.0}


def test_draw_short_is_honest_not_an_error() -> None:
    """The ledger never draws more than it holds; short draws retire rows."""
    store = [_batch(bid="b1", mass=3.0), _batch(bid="b2", mass=4.0)]
    res = draw_batches(store, MAT, 10.0, tick=1)
    assert res["short"] is True
    assert res["drawn_kg"] == pytest.approx(7.0, abs=TOL)
    assert res["drawn_kg"] < 10.0
    assert res["bids"] == ["b1", "b2"]
    assert store == []  # both retired -- zero rows never linger
    assert ledger_mass(store, MAT) == 0.0


def test_draw_skips_other_materials() -> None:
    """A draw touches only its material's rows."""
    store = [
        _batch(bid="ti1", mass=2.0),
        _batch(bid="fe1", mass=5.0, material=OTHER),
        _batch(bid="ti2", mass=2.0),
    ]
    res = draw_batches(store, MAT, 4.0, tick=1)
    assert res["bids"] == ["ti1", "ti2"]
    assert [b["bid"] for b in store] == ["fe1"]
    assert store[0]["mass_kg"] == pytest.approx(5.0, abs=TOL)


def test_ledger_mass_sums_only_the_material() -> None:
    """The honest per-material total of the ACTIVE rows."""
    store = [
        _batch(bid="a", mass=2.0),
        _batch(bid="b", mass=3.0, material=OTHER),
        _batch(bid="c", mass=5.0),
    ]
    assert ledger_mass(store, MAT) == pytest.approx(7.0, abs=TOL)
    assert ledger_mass(store, OTHER) == pytest.approx(3.0, abs=TOL)
    assert ledger_mass(store, "Si-monocrystal") == 0.0


# ---------------- consolidate: the Class-B administrative cap ----------------


def test_consolidate_over_cap() -> None:
    """Over LEDGER_CAP: the oldest collapse into ONE batch at the FIFO head."""
    n = LEDGER_CAP + 2
    store = [
        _batch(
            bid=f"b{i:03d}",
            mass=10.0,
            deposits={"dA": 1.0, f"d{i:03d}": 0.5},
            booked=4.0,
            purity=0.4,
            tick=i,
        )
        for i in range(n)
    ]
    total = ledger_mass(store, MAT)
    c = consolidate(store, MAT, bid="CONS", tick=99)
    assert c is not None
    assert c["bid"] == "CONS"
    assert [b["bid"] for b in store] == ["CONS", f"b{n - 1:03d}"]
    assert c["mass_kg"] == pytest.approx(10.0 * (n - 1), abs=TOL)
    assert ledger_mass(store, MAT) == pytest.approx(total, abs=TOL)
    assert c["deposits"]["dA"] == pytest.approx(float(n - 1), abs=TOL)
    assert c["deposits"]["d000"] == pytest.approx(0.5, abs=TOL)
    assert c["purity"] == pytest.approx(0.4, abs=TOL)
    assert "consolidated" in c["route"]
    assert c["history"][-1]["op"] == "consolidated"
    assert len(c["history"]) <= HISTORY_CAP
    assert c["created_tick"] == 0  # the oldest original's age
    assert batch_validate(c) == []
    # under/at the cap: nothing to administer
    small = [_batch(bid=f"s{i}", mass=1.0) for i in range(LEDGER_CAP)]
    assert consolidate(small, MAT, bid="C", tick=1) is None
    assert len(small) == LEDGER_CAP
    # exactly one over: still consolidates to the newest + 1 row
    one_over = [_batch(bid=f"o{i:03d}", mass=1.0) for i in range(LEDGER_CAP + 1)]
    assert consolidate(one_over, MAT, bid="C1", tick=2) is not None
    assert len(one_over) == 2


# ---------------- determinism: books, not dice ----------------


def test_determinism_of_the_whole_ledger() -> None:
    """Identical op sequences -> the identical json.dumps of the store."""
    def _scenario(flip: bool) -> str:
        dep_a = {"d2": 3.0, "d1": 1.0}
        dep_b = {"d1": 1.0, "d2": 3.0}
        store = [
            create_batch(
                bid="s:1:Ti:0",
                material=MAT,
                mass_kg=100.0,
                planet_id="P-1",
                deposits=dep_b if flip else dep_a,
                booked_product_kg=40.0,
                purity=0.4,
                purity_class="smelted",
                phase="solid",
                route=["mine", "smelt"],
                tick=1,
            )
        ]
        child, _parent = split_batch(store[0], 30.0, bid="s:2:Ti:1", tick=2)
        store.append(child)
        store.append(merge_batches(store[0], store[1], bid="s:3:Ti:2", tick=3))
        draw_batches(store, MAT, 70.0, tick=4)
        return json.dumps(store)

    assert _scenario(False) == _scenario(False)  # run twice: identical
    assert _scenario(False) == _scenario(True)  # input dict ORDER never leaks


# ---------------- the tamper helper ----------------


def test_batch_validate_clean_and_complaints() -> None:
    """A clean batch returns []; each honest tamper complains once."""
    assert batch_validate(_batch()) == []
    cases = [
        ("mass_kg", 0.0),
        ("deposits", {"d": -1.0}),
        ("booked_product_kg", 101.0),
        ("purity", 1.2),
        ("bid", 7),
        ("route", "mine"),
    ]
    for key, value in cases:
        bad = dict(_batch())
        bad[key] = value
        complaints = batch_validate(bad)
        assert len(complaints) == 1, (key, complaints)
        assert key in complaints[0]
    bad = dict(_batch())
    bad["history"] = _batch()["history"] * (HISTORY_CAP + 1)
    complaints = batch_validate(bad)
    assert len(complaints) == 1
    assert "history" in complaints[0]
