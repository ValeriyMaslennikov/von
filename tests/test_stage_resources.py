"""TZ-STAGE-OBJECTS slice 3 (program stage 3): the stage owns ITS resources.

Pinned here (the formulas were fixed BEFORE the code -- TZ §6.2):
- the hours book moved INTO the stage object: StageStructure.module_s is the
  per-module thrust-seconds ledger of the stage's OWN cluster (len ==
  engines_n) and StageStructure.modules_announced is the LOCAL event book;
  for a DESIGNED ship the structs tuple is THE hours book and the flat
  `Ship.module_s` stays empty (one book, not two);
- a uniform ship keeps the flat book byte-identically (the seed path --
  witness `d8e097c9…` / golden `ee5fdcf4…` untouched);
- every module is judged by ITS OWN family's rating: the flat book applied
  the stage-0 family threshold to ALL modules on a mixed stack (the
  wrong-threshold class the move closed); uniform resolves to the same
  number (one family);
- banking: burn_set_stages drives the firing set (None -> every attached
  stage, j -> stage j), each stage banks into its own book;
- thrust/ue of a stage read the stage's own book;
- shed/jettison/recycle drop the stage object WITH its hours (the mass
  invariant survives, slice 2 pins keep their numbers);
- refit survives the move per-stage: per-family service thresholds, the
  price sum(k_j * ENGINE_MODULE_KG[family_j]) * BUILD_LOSS, the bench fires
  PER FAMILY from its own stream; uniform refit stays byte-identical;
- the pre-slice-3 pickle migration seeds the books from the flat blocks --
  hours move with NO invented age, announced flat indexes map to local;
- telemetry honesty: modules_mounted of a designed stack = sum(engines_n of
  attached), engine_hours = the most-worn module across the books.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering.probe import ENGINE_MODULE_KG
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    ENGINE_FAIL_FRACTION,
    ENGINE_SERVICE_FRACTION,
    ENGINES,
)
from vnp_sim.universe.sim import SimState

SEED = 20261217
ION = "electric-ion"
NTP = "nuclear-thermal"


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    return sim


# --- the book lives IN the object ----------------------------------------


def test_designed_spawn_builds_per_stage_books(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    # One book: the objects carry the hours, the flat list stays empty.
    assert ship.module_s == []
    assert len(ship.stage_structs) == 2
    for st in ship.stage_structs:
        assert len(st.module_s) == st.engines_n == ship.engines
        # The Э5 bench: stage j's FIRST module carries the hours its own
        # family's acceptance fire measured (the ion stage's NEXT-C wall
        # measures real wear; the NTP bench came back clean on this seed),
        # the rest start pristine.
        assert st.module_s[1:] == [0.0] * (st.engines_n - 1)
        assert st.module_s[0] >= 0.0
        assert st.module_s[0] < ENGINE_FAIL_FRACTION * 150_000_000.0  # alive
    # The explicit Э5 seeding: stage j's FIRST module keeps the passed
    # hours (its own family's bench), the rest start pristine.
    wears = [500.0, 900.0]
    ship2 = sim.spawn_ship(
        "S-2", "sol", "sol-p1", is_bot=False,
        genome=ship.genome, engine_s_stages=wears,
    )
    assert ship2.stage_structs[0].module_s[0] == pytest.approx(500.0)
    assert ship2.stage_structs[1].module_s[0] == pytest.approx(900.0)
    assert ship2.stage_structs[0].module_s[1] == 0.0


def test_uniform_ship_keeps_the_flat_book_byte_identically() -> None:
    sim = _sim()
    ship = sim.ships["S-1"]
    assert ship.stage_structs == ()  # uniform: no structures (slice 2 pin)
    assert len(ship.module_s) == max(1, ship.engines)
    ship.bank_burn(123.5)
    assert ship.module_s[0] == pytest.approx(123.5)  # the flat book banks
    assert ship.engine_s == pytest.approx(123.5)


# --- banking: the firing set banks its own books -------------------------


def test_bank_burn_banks_every_attached_stage_own_book(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    before = [list(st.module_s) for st in ship.stage_structs]
    ship.bank_burn(100.0, None)  # the whole-cluster burn: every stage fires
    for st, pre in zip(ship.stage_structs, before, strict=True):
        for s, s0 in zip(st.module_s, pre, strict=True):
            assert s == pytest.approx(s0 + 100.0)
    ship.bank_burn(50.0, 1)  # a bus-stage-only burn: stage 1's book only
    for s, s0 in zip(
        ship.stage_structs[0].module_s, before[0], strict=True
    ):
        assert s == pytest.approx(s0 + 100.0)  # stage 0 did not fire again
    for s, s0 in zip(
        ship.stage_structs[1].module_s, before[1], strict=True
    ):
        assert s == pytest.approx(s0 + 150.0)


def test_module_is_judged_by_its_own_family_rating(designed_child) -> None:
    """The wrong-threshold class the move closed: on the flat book a mixed
    stack judged EVERY module by the stage-0 family's rating. The catalog
    ratings differ by 4 orders -- NEXT-C (ion) is rated 1.5e8 s (~41,700 h,
    Dawn's NSTAR endurance) while the NERVA quad (NTP) is rated 1.26e4 s
    (the XE-demonstrated 3.5 h life, V-16 2026-12-28). A flat scan
    keyed on the ion family called an NTP
    module alive at ANY realistic age; the object book judges it by ITS
    family -- the module dies honestly at its own hardware's limit."""
    sim = _sim()
    ship = designed_child(sim)
    ion_rated = 150_000_000.0
    ntp_rated = ENGINES["nuclear-thermal"].rated_burn_s  # V-16: 12,600 s (NERVA XE, NETS-2015)
    assert ion_rated / ntp_rated > 1000.0
    # An NTP module at 19,500 s: DEAD by its own NERVA rating (fail point
    # 1.5 x 12,600 = 18,900 s, the XE-demonstrated life, V-16 2026-12-28)
    # yet far below the ion fail point (2.25e8 s) -- exactly the age the
    # flat scan wrongly kept alive. (The old example used 170,000 s, which
    # sat above the old UNSOURCED 30 h rating.)
    ntp_dead_hours = 19_500.0
    assert ntp_dead_hours > ENGINE_FAIL_FRACTION * ntp_rated
    assert ntp_dead_hours < ENGINE_FAIL_FRACTION * ion_rated
    ship.stage_structs[1].module_s[0] = ntp_dead_hours
    before = [list(st.module_s) for st in ship.stage_structs]
    ship.bank_burn(10.0, None)
    # The dead NTP module did NOT bank; every alive module did.
    assert ship.stage_structs[1].module_s[0] == pytest.approx(ntp_dead_hours)
    assert ship.stage_structs[1].module_s[1] == pytest.approx(
        before[1][1] + 10.0
    )
    for i, s in enumerate(ship.stage_structs[0].module_s):
        assert s == pytest.approx(before[0][i] + 10.0)
    # The alive counts follow the own-family judgments.
    assert ship.stage_alive_modules(1) == 1
    assert ship.alive_module_count() == 3
    # The bus stage's cluster thrust honestly lost the dead module's share.
    assert ship.stage_thrust_n(1) == pytest.approx(
        4_440_000.0, rel=1e-9
    )


# --- thrust / ue read the stage's own book -------------------------------


def test_stage_thrust_and_ue_read_the_object_book(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    base_thrust = ship.stage_thrust_n(0)
    base_ue = ship.stage_ue_ms(0)
    assert base_thrust > 0.0 and base_ue > 0.0
    # Kill ALL of stage 0's modules: its thrust honestly drops to zero...
    book = ship._stage_ledger(0)
    ion_rated = 150_000_000.0
    for i in range(len(book)):
        book[i] = ENGINE_FAIL_FRACTION * ion_rated + 1.0
    assert ship.stage_thrust_n(0) == 0.0
    assert ship.stage_alive_modules(0) == 0
    # ...the aggregate (the craft is grounded only when the LAST module of
    # EVERY stage is gone) still counts stage 1's live NTP cluster.
    assert ship.alive_module_count() == ship.stage_alive_modules(1)
    assert ship.engine_worn_out is False
    # The degraded ue reads the mean degradation of the stage's own book
    # (the floor value -- nothing flies on it anyway, §6).
    assert ship.stage_ue_ms(0) < base_ue


# --- the shed moves the stage WITH its hours -----------------------------


def test_shed_moves_the_stage_object_with_its_hours(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    ship.state = "ORBITING"
    before = [list(st.module_s) for st in ship.stage_structs]
    ship.bank_burn(777.0, None)
    bus_book = [
        s0 + 777.0 for s0 in before[1]
    ]  # the bus stage's book after the bank
    dry_before = ship.dry_kg
    share = ship.stage_structs[0].dry_kg
    assert sim.jettison_stage(ship.id) is True
    assert len(ship.stage_structs) == 1
    assert ship.stage_structs[0].module_s == pytest.approx(bus_book)
    assert ship.dry_kg == pytest.approx(dry_before - share)
    assert sum(s.dry_kg for s in ship.stage_structs) == pytest.approx(
        ship.dry_kg, abs=1e-6
    )
    # The aggregate hours answer only for what is still attached.
    assert ship.engine_s == pytest.approx(max(bus_book))


# --- refit per-stage ------------------------------------------------------


def test_refit_replaces_only_the_family_that_is_due(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    ship.state = "ORBITING"
    ion_rated = 150_000_000.0
    ntp_rated = ENGINES["nuclear-thermal"].rated_burn_s  # V-16: 12,600 s (NERVA XE, NETS-2015)
    # The ION stage is at ITS service limit; the NTP bus is fresh -- only
    # the ion batch is due (per-family thresholds; the flat scan judged
    # everything by the stage-0 family and could never see this split).
    ion_before = list(ship.stage_structs[0].module_s)
    ship.stage_structs[0].module_s[0] = ENGINE_SERVICE_FRACTION * ion_rated
    ship.stage_structs[1].module_s[0] = (
        0.5 * ENGINE_SERVICE_FRACTION * ntp_rated
    )
    ship.stage_structs[1].module_s[1] = (
        0.1 * ENGINE_SERVICE_FRACTION * ntp_rated
    )
    cost = sim._refit_cost_kg(ship)
    ship.hold_kg = max(ship.hold_kg, cost + 1_000.0)
    assert sim.refit_drive(ship.id) is True
    ion_book = ship.stage_structs[0].module_s
    ntp_book = ship.stage_structs[1].module_s
    # The ion batch passed ITS bench: the replaced module is fresh (or
    # carries only the bench-measured defect hours), NOT the service limit.
    assert ion_book[0] < ENGINE_SERVICE_FRACTION * ion_rated
    assert ion_book[1] == ion_before[1]  # was pristine, untouched
    # The NTP bus was NOT due by ITS family's limit -- its hours stand.
    assert ntp_book[0] == pytest.approx(
        0.5 * ENGINE_SERVICE_FRACTION * ntp_rated
    )
    assert ntp_book[1] == pytest.approx(
        0.1 * ENGINE_SERVICE_FRACTION * ntp_rated
    )


def test_refit_sees_the_ntp_due_the_flat_scan_missed(designed_child) -> None:
    """The honest closure of the wrong-threshold class: an NTP bus at ITS
    service limit (108,000 s) was INVISIBLE to the flat scan keyed on the
    ion family's 1.5e8 s limit -- the craft was refused as
    `drive_serviceable` with a genuinely spent bus. The per-stage scan sees
    it and overhauls the NERVA batch."""
    sim = _sim()
    ship = designed_child(sim)
    ship.state = "ORBITING"
    ntp_rated = ENGINES["nuclear-thermal"].rated_burn_s  # V-16: 12,600 s (NERVA XE, NETS-2015)
    ship.stage_structs[1].module_s[0] = (
        ENGINE_SERVICE_FRACTION * ntp_rated
    )
    ion_before = list(ship.stage_structs[0].module_s)
    cost = sim._refit_cost_kg(ship)
    assert cost == pytest.approx(
        float(ENGINE_MODULE_KG[NTP]) * BUILD_LOSS_FACTOR, rel=1e-9
    )
    ship.hold_kg = max(ship.hold_kg, cost + 1_000.0)
    # The old flat scan would have refused here (nothing past the ion
    # limit); the per-stage scan overhauls the bus.
    assert sim.refit_drive(ship.id) is True
    ntp_book = ship.stage_structs[1].module_s
    assert ntp_book[0] < ENGINE_SERVICE_FRACTION * ntp_rated
    assert list(ship.stage_structs[0].module_s) == ion_before


def test_refit_prices_per_family_and_benches_per_family(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    ship.state = "ORBITING"
    ion_rated = 150_000_000.0
    ntp_rated = ENGINES["nuclear-thermal"].rated_burn_s  # V-16: 12,600 s (NERVA XE, NETS-2015)
    ship.stage_structs[0].module_s[0] = ENGINE_SERVICE_FRACTION * ion_rated
    ship.stage_structs[1].module_s[0] = (
        ENGINE_SERVICE_FRACTION * ntp_rated
    )
    ship.stage_structs[1].module_s[1] = (
        ENGINE_SERVICE_FRACTION * ntp_rated
    )
    cost = sim._refit_cost_kg(ship)
    expected = (
        1 * float(ENGINE_MODULE_KG[ION]) + 2 * float(ENGINE_MODULE_KG[NTP])
    ) * BUILD_LOSS_FACTOR
    assert cost == pytest.approx(expected, rel=1e-9)
    ship.hold_kg = max(ship.hold_kg, cost + 1_000.0)
    hold_before = ship.hold_kg
    assert sim.refit_drive(ship.id) is True
    # Both batches passed THEIR benches: every replaced module is fresh (or
    # carries only its bench-measured defect hours), NOT the service limit.
    assert ship.stage_structs[0].module_s[0] < (
        ENGINE_SERVICE_FRACTION * ion_rated
    )
    assert ship.stage_structs[1].module_s[0] < (
        ENGINE_SERVICE_FRACTION * ntp_rated
    )
    assert ship.stage_structs[1].module_s[1] < (
        ENGINE_SERVICE_FRACTION * ntp_rated
    )
    # The hold paid the emergency machine shop (with the §9.2 loss).
    assert hold_before - ship.hold_kg == pytest.approx(cost, rel=1e-6)
    # The event published the plan's SUM (1 ion + 2 NTP).
    refits = [
        e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"
    ]
    assert refits and refits[-1]["modules_replaced"] == 3


def test_refit_event_names_the_refitted_families(designed_child) -> None:
    """Night 18 (the TZ honest remainder): the benches fire PER FAMILY on a
    designed stack, but the event's `engine` field prints only the stage-0
    family -- the actually-refitted families were invisible in telemetry.
    Additive: the designed payload carries the family -> replaced-modules
    map; the legacy `engine` field is untouched (consumer compatibility)."""
    sim = _sim()
    ship = designed_child(sim)
    ship.state = "ORBITING"
    ion_rated = 150_000_000.0
    ntp_rated = ENGINES["nuclear-thermal"].rated_burn_s  # V-16: 12,600 s (NERVA XE, NETS-2015)
    ship.stage_structs[0].module_s[0] = ENGINE_SERVICE_FRACTION * ion_rated
    ship.stage_structs[1].module_s[0] = ENGINE_SERVICE_FRACTION * ntp_rated
    ship.stage_structs[1].module_s[1] = ENGINE_SERVICE_FRACTION * ntp_rated
    cost = sim._refit_cost_kg(ship)
    ship.hold_kg = max(ship.hold_kg, cost + 1_000.0)
    assert sim.refit_drive(ship.id) is True
    refits = [
        e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"
    ]
    assert refits
    ev = refits[-1]
    # The map names BOTH families with THEIR replaced counts (1 ion + 2 NTP).
    assert ev["refit_families"] == {ION: 1, NTP: 2}
    # The legacy field keeps the stage-0 family (bit-identical consumers).
    assert ev["engine"] == ION
    assert ev["modules_replaced"] == 3


def test_refit_event_uniform_stays_byte_identical() -> None:
    """The uniform (flat-book) refit payload gains NO new key -- the golden
    slice reads this event shape (the additive-telemetry rule)."""
    sim = _sim()
    ship = sim.ships["S-1"]
    ship.state = "ORBITING"
    rated = ship.engine.rated_burn_s
    ship.module_s[0] = ENGINE_SERVICE_FRACTION * rated
    cost = sim._refit_cost_kg(ship)
    ship.hold_kg = max(ship.hold_kg, cost + 1_000.0)
    assert sim.refit_drive(ship.id) is True
    refits = [
        e for e in sim.drain_events() if e.get("event") == "ENGINE_REFIT"
    ]
    assert refits
    assert "refit_families" not in refits[-1]
    assert refits[-1]["engine"] == ship.engine_name


# --- the pre-slice pickle migration (3-R) ---------------------------------


def test_pre_slice_pickle_migrates_the_books_without_inventing_age(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    ship.bank_burn(1000.0, None)
    # Build the TRUE pre-slice-3 state: the structs lose the slice-3 fields
    # (the class defaults read empty -- exactly a slice-2 pickle) and the
    # hours live in the FLAT blocks of `engines` per stage.
    flat = []
    for st in ship.stage_structs:
        flat.extend(st.module_s)
    ship.module_s = list(flat)
    ship.modules_announced = {ship.engines}  # stage 1's first module, flat
    blob = pickle.dumps(sim)
    loaded = pickle.loads(blob)
    old = loaded.ships[ship.id]
    for st in old.stage_structs:
        del st.__dict__["module_s"]
        del st.__dict__["modules_announced"]
    per = max(1, old.engines)
    # The first read migrates lazily: stage j's book = its flat block,
    # bit-for-bit (NO invented age), the announced flat index maps local.
    assert old._stage_ledger(0) == flat[0:per]
    assert old._stage_ledger(1) == flat[per:2 * per]
    assert old.stage_structs[1].modules_announced == {0}
    assert old.stage_structs[0].modules_announced == set()
    # The aggregate answers from the migrated books.
    assert old.engine_s == pytest.approx(max(flat))
    # A second resume keeps the migrated books (idempotent, no re-seed).
    blob2 = pickle.dumps(loaded)
    loaded2 = pickle.loads(blob2)
    assert [
        list(st.module_s) for st in loaded2.ships[ship.id].stage_structs
    ] == [flat[0:per], flat[per:2 * per]]


def test_pre_slice_migration_survives_a_shed_pickle(designed_child) -> None:
    """A pre-slice-3 pickle of a ship that ALREADY shed its bottom stage:
    the flat blocks start at the CURRENT stage count's indexing."""
    sim = _sim()
    ship = designed_child(sim)
    ship.state = "ORBITING"
    ship.bank_burn(500.0, None)
    assert sim.jettison_stage(ship.id) is True  # slice-3 shed: structs[1:]
    # Force the pre-slice-3 shape on the RESIDUAL stack.
    flat = []
    for st in ship.stage_structs:
        flat.extend(st.module_s)
    ship.module_s = list(flat)
    for st in ship.stage_structs:
        del st.__dict__["module_s"]
        del st.__dict__["modules_announced"]
    per = max(1, ship.engines)
    assert ship._stage_ledger(0) == flat[0:per]  # the FIRST residual stage
    assert ship.stage_structs[0].family == NTP


# --- telemetry honesty ----------------------------------------------------


def test_telemetry_reports_the_whole_mounted_cluster(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    # modules_mounted = the SUM of the attached stages' clusters (today it
    # printed ONE stage's cluster -- below the live truth); modules_ok
    # aggregates the books.
    mounted = sum(st.engines_n for st in ship.stage_structs)
    assert mounted == 2 * ship.engines
    assert ship.alive_module_count() == mounted
    hours_before = ship.engine_hours
    stage0_before = max(ship.stage_structs[0].module_s)
    ship.bank_burn(3600.0, None)
    # The most-worn module (the bench-worn ion wall) gained exactly the
    # burn's real seconds.
    assert ship.engine_hours == pytest.approx(hours_before + 1.0)
    view = ship.to_view(sim.tick, sim)
    assert view["modules_mounted"] == mounted
    assert view["modules_ok"] == mounted
    # The read-only structure view carries the additive resource snapshot.
    sview = ship.stage_struct_view()
    assert sview[0]["modules_alive"] == ship.engines
    assert sview[0]["hours_max_s"] == pytest.approx(
        stage0_before + 3600.0, abs=0.1
    )
    # Uniform telemetry stays exactly the legacy number.
    uni = sim.ships["S-1"]
    assert uni.to_view(sim.tick, sim)["modules_mounted"] == max(1, uni.engines)


def test_module_failure_event_carries_the_stage_additively(designed_child) -> None:
    sim = _sim()
    ship = designed_child(sim)
    ion_rated = 150_000_000.0
    ship.stage_structs[0].module_s[1] = ENGINE_FAIL_FRACTION * ion_rated + 1.0
    sim._announce_module_failures(ship)
    evs = [
        e for e in sim.drain_events()
        if e.get("event") == "ENGINE_MODULE_FAILED"
    ]
    assert len(evs) == 1
    ev = evs[0]
    assert ev["stage"] == 0  # additive: WHICH stage's module died
    assert ev["module_idx"] == 1  # the flat index (viewer compatibility)
    assert ev["alive_left"] == ship.alive_module_count()
    # The second scan does not re-announce (the per-stage event book).
    sim._announce_module_failures(ship)
    assert not [
        e for e in sim.drain_events()
        if e.get("event") == "ENGINE_MODULE_FAILED"
    ]
