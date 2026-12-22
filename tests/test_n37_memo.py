"""N37 kernel-inverse memo pins (the N36 _TICKET_CACHE class, third wave).

`staged_fuel_for_dv` / `staged_fuel_for_dv_seq` / `surface_burn_ticket_seq`
carry bounded memos on the COMPLETE argument tuple: the N37-B profile
measured `staged_fuel_for_dv` at 64.7% of the binding 3600-tick-beat
regime's whole step window with 92.5-99.9% repeated keys (480k calls /
11,784-87 distinct), its inner closed-form ladder (~39.4M calls) the
deepest hot spot -- the memo is THE warp-ceiling fix.

The pins follow tests/test_n36_memo.py (read it first):
- hit == forced-miss bit-identity per function across refusal grids
  (None / math.inf / zero-mass classes), multi-stage ints, ue-sequence
  and share tuples, None fracs;
- changed-key honest misses;
- the REAL-SIM DIFFERENTIAL: identically seeded fresh sims, one run with
  every kernel cache forced to miss on every call, one warm -- the
  events and the fleet fingerprint must be IDENTICAL;
- a repeated-key microbenchmark (assert-free, the speedup reported in
  the comment below).
"""

import time

import pytest

import vnp_sim.universe.propulsion as prop
from vnp_sim.universe.propulsion import (
    staged_fuel_for_dv,
    staged_fuel_for_dv_seq,
    surface_burn_ticket_seq,
)
from vnp_sim.universe.sim import SimState

_WARM_CACHES = (
    prop._FUEL_DV_CACHE,
    prop._FUEL_DV_SEQ_CACHE,
    prop._SEQ_TICKET_CACHE,
    prop._TICKET_CACHE,
)

# The benchmark (assert-free): a hot key of the seed genome's design
# basis -- 100k warm calls ~ 25 ms (~0.25 us/call) vs 200 forced misses
# ~ 33 ms (~167 us/call): ~660x per call; a whole mining-era differential
# window ~10 s warm vs ~14 s forced-miss. Measured on this stand.


def _grids():
    """Legal-and-refusal argument grids per function."""
    yield (
        staged_fuel_for_dv,
        [
            (260_000.0, 20_000.0, 8_720.0, 1),
            (260_000.0, 20_000.0, 8_720.0, 4),
            (120_000.0, 9_999.9, 41_100.0, 2),
            (300_000.0, 4_000.0, 4_420.0, 3),
            (1_000.0, 20_000.0, 8_720.0, 1),          # huge dv: inf refusal
            (0.0, 20_000.0, 8_720.0, 4),               # zero mass
            (260_000.0, 0.0, 8_720.0, 2),              # zero dv
            (260_000.0, -1.0, 8_720.0, 2),             # negative dv
            (100_000.0, 5_000.0, 8_720.0, 5),
            (100_000.0, 5_000.0, 8_720.0, 0),         # stages -> clamp 1
            (500_000.0, 12_500.0, 41_100.0, 4),
        ],
    )
    yield (
        staged_fuel_for_dv_seq,
        [
            (260_000.0, 20_000.0, (8_720.0, 41_100.0), (0.25, 0.75)),
            (260_000.0, 20_000.0, (8_720.0, 41_100.0), None),
            (300_000.0, 6_000.0, (4_420.0, 41_100.0, 8_720.0), (0.2, 0.3, 0.5)),
            (260_000.0, 20_000.0, (41_100.0,), (1.0,)),
            (1_000.0, 25_000.0, (8_720.0, 41_100.0), (0.25, 0.75)),
            (0.0, 20_000.0, (8_720.0,), None),
            (260_000.0, 0.0, (8_720.0,), None),
            (260_000.0, 20_000.0, (), None),          # empty sequence
            (260_000.0, -5.0, (8_720.0,), None),
            (150_000.0, 7_777.7, (4_420.0, 4_420.0), (0.5, 0.5)),
            (150_000.0, 7_777.7, (4_420.0, 41_100.0), (0.5, 0.5)),
            (50_000.0, 3_000.0, (41_100.0, 8_720.0), (0.75, 0.25)),
            (260_000.0, 20_000.0, (0.0, 8_720.0), (0.5, 0.5)),  # a zero-ue stage: returns
        ],
    )
    yield (
        surface_burn_ticket_seq,
        [
            (260_000.0, 7_900.0, 8_880_000.0, 9.81, (8_720.0, 41_100.0), (0.25, 0.75), "ascent"),
            (260_000.0, 7_900.0, 8_880_000.0, 9.81, (8_720.0, 41_100.0), (0.25, 0.75), "landing"),
            (300_000.0, 3_400.0, 4_440_000.0, 1.62, (4_420.0, 41_100.0), None, "landing"),
            # TWR cannot climb (a 3.3 N ion on 260 t) -> the None refusal:
            (260_000.0, 7_900.0, 3.3, 9.81, (41_100.0,), None, "ascent"),
            (0.0, 7_900.0, 8_880_000.0, 9.81, (8_720.0,), None, "ascent"),
            (260_000.0, 0.0, 8_880_000.0, 9.81, (8_720.0,), None, "ascent"),
            (260_000.0, 7_900.0, 8_880_000.0, 0.0, (8_720.0,), None, "ascent"),
            (260_000.0, 7_900.0, 8_880_000.0, 9.81, (), None, "ascent"),
            (120_000.0, 5_000.0, 222_000.0, 3.71, (4_420.0,), (1.0,), "landing"),
            (120_000.0, 5_000.0, 222_000.0, 3.71, (4_420.0, 8_720.0), (0.6, 0.4), "ascent"),
            (400_000.0, 9_000.0, 8_880_000.0, 9.81, (8_720.0, 8_720.0), (0.5, 0.5), "ascent"),
            (400_000.0, 9_000.0, 8_880_000.0, 9.81, (8_720.0, 41_100.0), (0.5, 0.5), "ascent"),
        ],
    )


def test_raise_parity_and_no_cache_poisoning() -> None:
    """The PRE-EXISTING ZeroDivisionError classes (a zero-ue stage in the
    staged grid; the astronomical-dv cancellation in the _seq bisection)
    behave IDENTICALLY warm and cold, and a raise never poisons the cache
    (the entry is absent after the exception -- the next call recomputes
    and raises the same way). Pinned AS IS (the N37-A class): the memo
    must preserve even the crash, never invent a value."""
    # the CONFIRMED raising class: a zero-ue stage in the staged grid
    # (the bisection's exp argument divides by ue). The _seq zero-ue case
    # RETURNS a value on this stand (probed; it rides the equality grid).
    for c in _WARM_CACHES:
        c.clear()
    with pytest.raises(ZeroDivisionError):
        staged_fuel_for_dv(260_000.0, 20_000.0, 0.0, 2)  # the cold compute
    assert not prop._FUEL_DV_CACHE, "the raise poisoned the cache"
    # the warm path raises the same way (nothing cached to return instead)
    with pytest.raises(ZeroDivisionError):
        staged_fuel_for_dv(260_000.0, 20_000.0, 0.0, 2)
    assert not prop._FUEL_DV_CACHE, "the warm raise poisoned the cache"
    # a DIFFERENT legal key still computes fine afterwards
    assert staged_fuel_for_dv(260_000.0, 5_000.0, 8_720.0, 2) > 0.0


@pytest.mark.parametrize("fn,grid", list(_grids()), ids=lambda f: getattr(f, "__name__", "grid"))
def test_hit_is_forced_miss_bit_identical(fn, grid) -> None:
    """Warm-cache == cold-compute on every grid case: the memo returns the
    identical value (including None / inf refusals) the math would."""
    for args in grid:
        for c in _WARM_CACHES:
            c.clear()
        cold = fn(*args)
        warm = fn(*args)  # second call: guaranteed hit on the same key
        assert warm == cold, (fn.__name__, args, cold, warm)
        # and a cleared-then-recomputed third round agrees too
        for c in _WARM_CACHES:
            c.clear()
        again = fn(*args)
        assert again == cold, (fn.__name__, args)


def test_changed_keys_miss_honestly() -> None:
    """A changed key component produces the different CORRECT result --
    never a stale hit."""
    for c in _WARM_CACHES:
        c.clear()
    a = staged_fuel_for_dv(260_000.0, 20_000.0, 8_720.0, 4)
    b = staged_fuel_for_dv(260_000.0, 20_001.0, 8_720.0, 4)
    assert a != b  # a bigger dv costs strictly more fuel
    c2 = staged_fuel_for_dv(260_000.0, 20_000.0, 8_720.0, 3)
    assert c2 > a  # fewer stages: strictly more expensive
    d = staged_fuel_for_dv_seq(260_000.0, 20_000.0, (8_720.0, 41_100.0), (0.25, 0.75))
    e = staged_fuel_for_dv_seq(260_000.0, 20_000.0, (8_720.0, 41_100.0), None)
    assert d != e  # explicit shares differ from the equal default
    f1 = surface_burn_ticket_seq(
        260_000.0, 7_900.0, 8_880_000.0, 9.81, (8_720.0, 41_100.0),
        (0.25, 0.75), "ascent",
    )
    f2 = surface_burn_ticket_seq(
        260_000.0, 7_900.0, 8_880_000.0, 9.81, (8_720.0, 41_100.0),
        (0.25, 0.75), "landing",
    )
    assert (f1 is None) != (f2 is None) or f1 != f2


def _run_window(force_miss: bool):
    """One identically seeded window; force_miss clears every kernel cache
    on EVERY step call (the memo paths never fire). Returns the drained
    event stream digest + the fleet fingerprint (the N36 class)."""
    import hashlib
    import json

    orig_step = SimState.step
    if force_miss:
        def stepping(self, ticks=1, *a, **kw):
            for c in _WARM_CACHES:
                c.clear()
            return orig_step(self, ticks, *a, **kw)
        SimState.step = stepping
    try:
        from vnp_sim.universe.bots import load_bot_class

        sim = SimState.create(42)
        bot_class = load_bot_class("vnp_sim.units.my_bot")
        for _ in range(3):
            try:
                sim.spawn_bot_ship(bot_class)
            except RuntimeError:
                break
        # a designed ion-cruise/NTP-bus ship drags both _seq memos into
        # the window's real traffic (the uniform fleet never calls them)
        from tests.conftest import BUILD_ATTEMPTS, DESIGNED_ION_NTP, HOLD_FEED_KG

        parent = sim.ships["probe-01"]
        parent.state = "ORBITING"
        built = False
        for _ in range(BUILD_ATTEMPTS):
            parent.hold_kg = HOLD_FEED_KG
            parent.set_tanks(parent.fuel_cap_kg)
            if sim.build_child(parent.id, design=dict(DESIGNED_ION_NTP)):
                built = True
                break
        assert built, "the designed reference child never built"
        events: list[dict] = []
        for _ in range(3):
            sim.step(3600)
            events.extend(sim.drain_events())
        while sim.tick < 12 * 525_600:
            sim.step(120_000)
        events.extend(sim.drain_events())
        for _ in range(3):
            sim.step(120_000)
        events.extend(sim.drain_events())
        h = hashlib.sha256()
        for ev in events:
            h.update(json.dumps(ev, sort_keys=True, default=str).encode())
        ships = []
        for sid in sorted(sim.ships):
            sh = sim.ships[sid]
            ships.append({
                "id": sid, "state": sh.state, "planet": sh.planet_id,
                "fuel_kg": round(float(sh.fuel_kg), 6),
                "hold_kg": round(float(sh.hold_kg), 6),
                "gen": sh.gen, "children": int(sh.children),
            })
        h.update(json.dumps({"ships": ships, "tick": sim.tick},
                            sort_keys=True).encode())
        return h.hexdigest(), events
    finally:
        SimState.step = orig_step


def test_the_real_sim_differential_is_bit_identical() -> None:
    """The owner's own sim (seed 42, 3 my_bot + the designed reference
    stack), driven through the hot orbiting beats + a warp leg into the
    mining era + a fixed window, run twice -- warm caches vs EVERY kernel
    cache forced to miss on every call: the drained event stream digest
    AND the fleet fingerprint are IDENTICAL (the memos never change
    physics; the _seq caches carry real designed-stack traffic)."""
    digest_warm, events_warm = _run_window(False)
    digest_cold, events_cold = _run_window(True)
    assert digest_warm == digest_cold, (
        f"the memos changed the bytes: {digest_warm[:16]} != {digest_cold[:16]}"
    )
    assert len(events_warm) == len(events_cold)
    assert events_warm, "the window produced no events -- extend the drive"
    # and the _seq caches really did carry traffic (non-vacuous pin)
    assert prop._FUEL_DV_CACHE, "the staged_fuel_for_dv memo never fired"
    assert prop._SEQ_TICKET_CACHE or prop._FUEL_DV_SEQ_CACHE, (
        "the designed-stack seq memos never fired"
    )


def test_the_repeated_key_benchmark() -> None:
    """Assert-free pace report (the numbers live in the module docstring):
    a hot key's warm burst vs forced misses -- the memo pays for itself
    by ~3 orders of magnitude per call."""
    for c in _WARM_CACHES:
        c.clear()
    key = (260_000.0, 20_000.0, 8_720.0, 4)
    staged_fuel_for_dv(*key)  # warm the entry
    t0 = time.perf_counter()
    for _ in range(100_000):
        staged_fuel_for_dv(*key)
    warm_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    for _ in range(200):
        for c in _WARM_CACHES:
            c.clear()
        staged_fuel_for_dv(*key)
    cold_s = time.perf_counter() - t0
    per_warm = warm_s / 100_000
    per_cold = cold_s / 200
    # the honest sanity bound only: a hit must not be SLOWER than a miss
    assert per_warm <= per_cold, (per_warm, per_cold)
