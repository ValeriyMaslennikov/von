"""CORE-1 variant B / B-8 (TZ-CORE-1-VARIANT-B §12, cycle 9, night 38
2026-12-38): the PER-STAGE HERMETICITY pins.

The leak is a STATE found by the birth bench, not a design: the bench has
MEASURED every designed stage's tank seal on its own stream since E5 --
the pre-slice code kept only the aggregate MAX (the ship scalar) and
threw away WHICH stage leaked. This slice stops the throwaway: every
stage's own verdict lands on its struct (`StageStructure.leak_frac`,
None = "never benched per-stage" -- the 3-R class default that follows
the ship scalar; the NUMBER 0.0 = "benched, clean"), the debit prices
the surcharge per leaking tank (`sum_j frac_j*w_j*priced`), the reseal
pays one substance-priced kit per CURRENTLY-LEAKING stage, and the
latent theta-as-shares TypeError (a designed+leaky craft crashed every
hop) is closed with the pin that the craft actually flies.

Uniform ships never grow structs: the scalar IS their one implicit tank
seal -- every uniform path below is the exact legacy float sequence (the
anchors are uniform fleets). Pinned here:

- THE TZ §7 p.2 ACCEPTANCE: a leaky auxiliary over a sealed bus pays
  ONLY the auxiliary's share of the ticket;
- the bench birth records every stage's verdict on ITS struct; the ship
  scalar keeps the aggregate-max semantics; same seed -> same verdicts;
- the all-None firing set (uniform, pre-B-8 designed pickles) takes the
  exact legacy scalar total, bit-identical;
- the mixed set sums per stage, a None stage reading the ship scalar;
- the reseal: one kit per leaking stage, descending order, the second
  leak needs a second kit; uniform == the legacy single kit; the
  `leak_before` telemetry reads BEFORE the reset (the 0.0 quirk);
- the refit's embedded reseal prices and resets the per-stage books;
- the observability `leak_pct` key only when the struct carries a
  number; uniform stacks publish no stage_books at all.
"""

from __future__ import annotations

import sys

import pytest

sys.path.insert(0, ".")

from tests.conftest import DESIGNED_ION_NTP

from vnp_sim.engineering import production as prod
from vnp_sim.universe import economy
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 20261240
ION = "electric-ion"
NTP = "nuclear-thermal"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _designed(
    sim: SimState,
    ship_id: str,
    fams: tuple[str, ...] = (ION, NTP),
    fracs: tuple[float, ...] = (0.25, 0.75),
):
    """A designed two-stage stack, spawned and fully tanked by the fill
    policy (the honest B-2 birth state; the structs carry None verdicts --
    the pre-B-8 book shape every accessor reads through the class default)."""
    genome = Genome(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=fams,
        stage_fuel_frac=fracs,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _leaky_pair(sim: SimState, ship_id: str = "K-1", aux=0.03, bus=0.0):
    """The acceptance stack: a leaky AUXILIARY over a SEALED bus, both
    carrying their own bench numbers, the scalar the aggregate max."""
    ship = _designed(sim, ship_id)
    aux_st, bus_st = ship.stage_structs
    aux_st.leak_frac = aux
    bus_st.leak_frac = bus
    ship.tank_leak_frac = max(aux, bus)
    return ship


def _stocks(ship) -> list[float]:
    return [ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))]


# --- §12 п.2: the debit --------------------------------------------------------


def test_the_acceptance_leaky_aux_over_a_sealed_bus_pays_only_the_aux_share():
    """THE TZ §7 p.2 ACCEPTANCE: the leak surcharge passes the leaking
    tank's own seal -- the sealed bus pays NOTHING for the auxiliary's
    hole, and the craft leaks less than the scalar total ever charged."""
    sim = _sim()
    ship = _leaky_pair(sim)
    fire = ship.burn_set_stages(None)
    shares = ship.cluster_flow_shares(fire, 1.0)
    priced = 40_000.0
    before = _stocks(ship)
    leaked = sim._charge_leak(
        ship, priced, fire, ship.cluster_flow_shares(fire, 1.0)
    )
    # the per-stage sum: only the auxiliary's own flow share pays
    assert leaked == 0.03 * shares[0] * priced  # bit-exact (sum with +0.0)
    assert leaked < 0.03 * priced  # under the legacy scalar total
    after = _stocks(ship)
    assert before[1] - after[1] == 0.0  # the sealed bus tank: untouched
    assert ship.leaked_kg == leaked
    assert sum(_stocks(ship)) == pytest.approx(ship.fuel_kg, abs=1e-9)


def test_the_all_none_firing_set_takes_the_legacy_scalar_total_bit_exact():
    """The pre-slice pickle path: every firing stage's book is None (the
    3-R class default) -> the exact legacy scalar total (frac*priced) split
    by the burn shares -- the identical float sequence the old code ran."""
    sim = _sim()
    ship = _designed(sim, "L-1")
    ship.tank_leak_frac = 0.05
    fire = ship.burn_set_stages(None)
    shares = ship.cluster_flow_shares(fire, 1.0)
    priced = 40_000.0
    before = _stocks(ship)
    leaked = sim._charge_leak(ship, priced, fire, shares)
    assert leaked == 0.05 * max(0.0, priced)  # bit-exact: _leak_kg's own order
    after = _stocks(ship)
    for k, j in enumerate(fire):
        assert before[j] - after[j] == pytest.approx(
            leaked * shares[k], rel=1e-9, abs=1e-6
        )
    assert ship.leaked_kg == pytest.approx(leaked)


def test_the_mixed_set_sums_per_stage_with_none_reading_the_scalar():
    """A None stage in a mixed firing set reads the SHIP SCALAR (benched
    pre-B-8 in the aggregate -- the registered reading), so the total is
    frac_aux*w_aux*priced + scalar*w_bus*priced."""
    sim = _sim()
    ship = _designed(sim, "M-1")
    aux_st, _bus_st = ship.stage_structs
    aux_st.leak_frac = 0.04  # the number
    ship.tank_leak_frac = 0.02  # the scalar a None stage reads
    fire = ship.burn_set_stages(None)
    shares = ship.cluster_flow_shares(fire, 1.0)
    priced = 40_000.0
    leaked = sim._charge_leak(ship, priced, fire, shares)
    expect = 0.04 * shares[0] * priced + 0.02 * shares[1] * priced
    assert leaked == pytest.approx(expect, rel=1e-12)


def test_the_uniform_pool_subtraction_is_bit_identical():
    """The uniform branch verbatim: the single-pool subtraction, the same
    floats as the pre-slice expression (the anchors' fleets are uniform)."""
    sim = _sim()
    sim.spawn_ship("U-1", "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships["U-1"]
    ship.state = "ORBITING"
    ship.set_tanks(100_000.0)
    ship.tank_leak_frac = 0.05
    pool = ship.fuel_kg
    leaked = sim._charge_leak(ship, 40_000.0)
    assert leaked == 0.05 * 40_000.0  # bit-exact
    assert ship.fuel_kg == max(0.0, pool - leaked)  # bit-exact
    assert ship.leaked_kg == leaked
    assert ship.stage_structs == ()  # the uniform craft never grows structs


# --- §12 п.1: the bench birth stops throwing the verdicts away ----------------


def _build_leaky_child(sim: SimState, monkeypatch, force_p: float):
    """Push a parent through the honest birth channel with the tank-seal
    odds FORCED (a test-local knob: the odds scale the verdict, the DRAW
    COUNT is unchanged -- the stream discipline stays intact)."""
    monkeypatch.setattr(economy, "bench_tank_defect_p", lambda n, t: force_p)
    sim.spawn_ship("S-1", "eps-eri", "eps-eri-p1", is_bot=False)
    parent = sim.ships["S-1"]
    parent.state = "ORBITING"
    for _ in range(400):
        parent.hold_kg = 2_000_000.0
        parent.set_tanks(parent.fuel_cap_kg)
        if sim.build_child("S-1", design=dict(DESIGNED_ION_NTP)):
            return sim.ships["S-1-c1"]
    pytest.fail("the designed child never built (acceptance changed?)")


def test_the_bench_birth_records_every_stage_verdict(monkeypatch):
    """With the seal odds forced to certainty every designed stage's own
    verdict lands on ITS struct (the measured 0.01..0.05 band); the ship
    scalar keeps the aggregate-MAX semantics; the same seed rebuilds the
    same verdicts (the stream names and draw order are untouched)."""
    sim = _sim()
    child = _build_leaky_child(sim, monkeypatch, force_p=1.0)
    verdicts = [st.leak_frac for st in child.stage_structs]
    # every stage carries a NUMBER in the propulsion band (not None)
    assert all(v is not None for v in verdicts)
    from vnp_sim.universe.propulsion import (
        TANK_LEAK_FRAC_MAX,
        TANK_LEAK_FRAC_MIN,
    )

    for v in verdicts:
        assert TANK_LEAK_FRAC_MIN <= v <= TANK_LEAK_FRAC_MAX
    # the scalar is the aggregate max of the recorded verdicts
    assert child.tank_leak_frac == max(verdicts)
    # determinism: the SAME seed rebuilds the identical verdict list
    sim2 = _sim()
    child2 = _build_leaky_child(sim2, monkeypatch, force_p=1.0)
    assert [st.leak_frac for st in child2.stage_structs] == verdicts
    assert child2.tank_leak_frac == child.tank_leak_frac


def test_a_clean_bench_writes_the_number_zero_not_none(monkeypatch):
    """The honest distinction: a benched-clean stage carries the NUMBER
    0.0 (measured, sealed) -- None stays "never benched per-stage". With
    the seal odds forced to zero every verdict is a recorded 0.0 and the
    scalar aggregate is exactly 0.0 too."""
    sim = _sim()
    child = _build_leaky_child(sim, monkeypatch, force_p=0.0)
    for st in child.stage_structs:
        assert st.leak_frac is not None
        assert st.leak_frac == 0.0
    assert child.tank_leak_frac == 0.0


# --- §12 п.3: the theta-shares crash regression --------------------------------


def test_a_designed_leaky_ship_hops_the_theta_shares_regression():
    """THE LATENT BUG PIN: the hop sites passed the scalar THETA as the
    leak `shares` -- `zip(js, theta)` raised TypeError on a DESIGNED leaky
    craft and grounded it on BOT_ERROR forever. The split is the firing
    set's flow shares now: the leaky craft actually flies, and only its
    leaking tank pays the surcharge (the acceptance shape at the hop's
    own scale: a leaky ion cruise over a sealed NTP bus)."""
    sim = _sim()
    # N42 (V-18) re-pin 2026-12-24 + N53 (V-19, dated): shares
    # 0.25/0.75 -> 0.18/0.82 -> 0.05/0.95 and fuel_frac 2.0 -> 4.5.  Under
    # the fly book the ion's 6.6 N thrust carries a ~1.6e-7 flow share --
    # the NTP bus pays ~the whole ticket from its own tank: the price is
    # ~0.567 x (dry + hold + T) (dv 7,298 / ue 8,720) and the legacy
    # 738 t bus cap sits far UNDER it (the deficit rule drops the bus,
    # the 6.6 N survivor books a different question, and NO intra row
    # publishes at all).  The bus-weighted layout at frac 4.5 lets the
    # honest (0, 1) set book and the p2 row is affordable (1,670,252.8,
    # measured).  The leak-split substance below is share-independent
    # (the flow shares do not depend on the tanks).
    genome = Genome(
        engine_name=ION,
        stages=2,
        dry_kg=300_000.0,
        rover_count=2,
        fuel_frac=4.5,
        hold_frac=1.7,
        engines=2,
        stage_engines=(ION, NTP),
        stage_fuel_frac=(0.05, 0.95),
        traits=dict(TRAITS),
    )
    sim.spawn_ship("H-1", "sol", "sol-p1", is_bot=False, genome=genome)
    ship = sim.ships["H-1"]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    ship.stage_structs[0].leak_frac = 0.03  # the leaky auxiliary
    ship.stage_structs[1].leak_frac = 0.0  # the sealed bus
    ship.tank_leak_frac = 0.03
    menu = [
        t for t in sim.reachable_targets(ship)
        if t["affordable"] and not t["interstellar"]
    ]
    assert menu, "the designed stack must have an affordable hop"
    tgt = menu[0]["planet_id"]
    pool = ship.fuel_kg
    aux_before, bus_before = _stocks(ship)
    # the pre-slice line raised TypeError here (a float is not iterable)
    assert sim.travel_to_planet(ship.id, tgt) is True
    assert ship.state == "TRANSIT"
    assert ship.leaked_kg > 0.0  # the leak rode the hop honestly
    ev = next(e for e in sim.drain_events() if e["event"] == "SHIP_DEPARTED")
    fuel_req = ev["fuel_spent_kg"]
    shares = ship.cluster_flow_shares((0, 1), 1.0)
    aux_after, bus_after = _stocks(ship)
    # the LEAK charged only the auxiliary's share: the bus tank lost
    # exactly the BURN's own debit, the auxiliary lost burn + its leak
    assert bus_before - bus_after == pytest.approx(fuel_req * shares[1], rel=1e-3)
    assert ship.leaked_kg == pytest.approx(
        0.03 * shares[0] * fuel_req, rel=1e-2
    )
    assert aux_before - aux_after == pytest.approx(
        fuel_req * shares[0] + ship.leaked_kg, rel=1e-3
    )
    # the mass books close: burn + leak == the pool's total debit
    assert pool - sum(_stocks(ship)) == pytest.approx(
        fuel_req + ship.leaked_kg, rel=1e-3
    )


# --- §12 п.4: the reseal and the refit -----------------------------------------


def _kit(ship, j: int) -> float:
    return 0.10 * float(ship.stage_structs[j].tank_shell_kg)


def test_reseal_pays_one_kit_per_leaking_stage_in_descending_order(
    monkeypatch,
):
    """Two leaking stages, ONE kit in stock: the WORST leak is resealed
    first (descending order), the second stays -- and needs a SECOND kit;
    the scalar recomputes to the worst remaining stage; zero kits with a
    live leak refuses no_spare_seal_kit."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    ship = _designed(sim, "R-1")
    ship.stage_structs[0].leak_frac = 0.02
    ship.stage_structs[1].leak_frac = 0.05
    ship.tank_leak_frac = 0.05  # the aggregate max
    # spares cover ONLY the bus stage's (worst) kit
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0, "materials": {},
        "spares": {"seal_kit": _kit(ship, 1)},
    }
    ship.hold_kg = _kit(ship, 1)
    assert sim.reseal_tank(ship.id) is True
    assert ship.stage_structs[1].leak_frac == 0.0  # the worst got the kit
    assert ship.stage_structs[0].leak_frac == 0.02  # the second stays
    assert ship.tank_leak_frac == 0.02  # the scalar recomputes
    assert float(ship.chain_stocks["spares"].get("seal_kit", 0.0)) == pytest.approx(
        0.0, abs=1e-9
    )
    # the event publishes the PRE-repair scalar (the 0.0 quirk is closed)
    ev = next(e for e in sim.drain_events() if e["event"] == "TANK_RESEALED")
    assert ev["leak_before"] == pytest.approx(0.05)
    # the second leak needs a SECOND kit: none in stock -> honest refusal
    assert sim.reseal_tank(ship.id) is False
    assert ship.last_result == "no_spare_seal_kit"
    ship.chain_stocks["spares"]["seal_kit"] = _kit(ship, 0)
    ship.hold_kg += _kit(ship, 0)
    assert sim.reseal_tank(ship.id) is True
    assert ship.stage_structs[0].leak_frac == 0.0
    assert ship.tank_leak_frac == 0.0
    assert sim.reseal_tank(ship.id) is False  # everything sealed now
    assert ship.last_result == "tank_sealed"


def test_reseal_uniform_keeps_the_legacy_kit_and_reads_leak_before(monkeypatch):
    """The uniform branch VERBATIM: one kit at the legacy whole-tank price
    and the scalar reset; the `leak_before` event field reads the scalar
    BEFORE the reset (the old order zeroed first and published 0.0)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    sim.spawn_ship("R-U", "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships["R-U"]
    ship.state = "ORBITING"
    ship.tank_leak_frac = 0.05
    kit_kg = sim._tank_seal_kit_kg(ship)
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0, "materials": {},
        "spares": {"seal_kit": kit_kg},
    }
    ship.hold_kg = kit_kg
    assert sim.reseal_tank(ship.id) is True
    assert ship.tank_leak_frac == 0.0
    assert ship.hold_kg == pytest.approx(0.0, abs=1e-6)
    ev = next(e for e in sim.drain_events() if e["event"] == "TANK_RESEALED")
    assert ev["leak_before"] == pytest.approx(0.05)  # not the zeroed 0.0
    assert ev["kit_kg"] == pytest.approx(kit_kg, abs=0.1)


def test_the_refit_embedded_reseal_prices_and_resets_per_stage():
    """The overhaul's embedded reseal follows the same per-stage
    semantics: a designed stack with two leaking stages prices TWO kits
    (10% of each stage's own V-17 shell, the build loss on top) and the
    reset zeroes EVERY stage's book with the scalar."""
    sim = _sim()
    ship = _designed(sim, "F-1")
    ship.stage_structs[0].leak_frac = 0.03
    ship.stage_structs[1].leak_frac = 0.05
    ship.tank_leak_frac = 0.05
    from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR

    expect_kits = (_kit(ship, 0) + _kit(ship, 1)) * BUILD_LOSS_FACTOR
    assert sim._refit_cost_kg(ship) == pytest.approx(expect_kits, rel=1e-9)
    ship.hold_kg = expect_kits * 4.0  # the emergency machine shop covers it
    assert sim.refit_drive(ship.id) is True
    assert ship.stage_structs[0].leak_frac == 0.0
    assert ship.stage_structs[1].leak_frac == 0.0
    assert ship.tank_leak_frac == 0.0


def test_the_degenerate_all_none_stack_sums_to_the_legacy_kit_price():
    """The 3-R bridge: a pre-B-8 designed pickle (every verdict None, the
    aggregate scalar leaking) reseals every aggregate stage -- and the
    per-stage kits sum to the LEGACY whole-tank price through the sphere
    identity (the shell attribution's own pinned invariant), so the old
    save's repair bill does not move."""
    sim = _sim()
    ship = _designed(sim, "R-2")  # structs carry None verdicts (the 3-R shape)
    ship.tank_leak_frac = 0.05
    legacy = sim._tank_seal_kit_kg(ship)
    kits = sim._tank_seal_kits_kg(ship)
    assert kits == pytest.approx(legacy, rel=1e-9)
    assert kits > 0.0


# --- §12 п.5: the observability -------------------------------------------------


def test_stage_books_carry_leak_pct_only_when_the_struct_carries_a_number():
    """`leak_pct` rides a stage's entry ONLY when its struct carries a
    number (0.0 = benched clean publishes 0.0); a None stage publishes
    NOTHING; the uniform ship publishes no stage_books at all."""
    sim = _sim()
    ship = _leaky_pair(sim, "O-1", aux=0.03, bus=0.0)
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert books[0]["leak_pct"] == pytest.approx(3.0)
    assert books[1]["leak_pct"] == 0.0  # benched clean is a NUMBER
    ship.stage_structs[0].leak_frac = None  # back to the pre-slice shape
    books = sim._bot_observation(ship)["ship"]["stage_books"]
    assert "leak_pct" not in books[0]
    assert "leak_pct" in books[1]
    sim.spawn_ship("O-2", "eps-eri", "eps-eri-p1", is_bot=False)
    assert "stage_books" not in sim._bot_observation(
        sim.ships["O-2"]
    )["ship"]


# --- the 3-R era row ------------------------------------------------------------


def test_pre_slice_pickles_read_none_and_follow_the_scalar():
    """The 3-R row: a struct WITHOUT the verdict attribute (the exact
    pre-B-8 pickle shape) reads None through the accessor, the debit
    falls to the scalar total, and a real pickle round trip keeps the
    lazily-resolved shape (never materialized by a read)."""
    import pickle

    sim = _sim()
    ship = _designed(sim, "P-1")
    for s in ship.stage_structs:
        assert s.leak_frac is None  # the constructor default
        s.__dict__.pop("leak_frac", None)  # simulate the pre-B-8 archive
    restored = pickle.loads(pickle.dumps(sim))
    r = restored.ships["P-1"]
    assert all("leak_frac" not in s.__dict__ for s in r.stage_structs)
    assert all(s.stage_leak_frac() is None for s in r.stage_structs)
    r.tank_leak_frac = 0.04
    fire = r.burn_set_stages(None)
    shares = r.cluster_flow_shares(fire, 1.0)
    leaked = restored._charge_leak(r, 10_000.0, fire, shares)
    assert leaked == 0.04 * 10_000.0  # the scalar total, bit-exact
    # the read never materialized the field (no migration on resume)
    assert all("leak_frac" not in s.__dict__ for s in r.stage_structs)
