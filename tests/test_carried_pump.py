"""B-12 / TZ-CORE-1-VARIANT-B §16 pins (night 41): the carried DONOR in
pump_stage (the umbilical).

Contract source: docs/TZ-CORE-1-VARIANT-B.md, section «16. Формулы среза
B-12 "Carried-донор в pump_stage" (зафиксированы ДО кода, ночь 41)».  The
formulas are FIXED before this file; the CORE is not written yet (it is
still B-7).  Per §16.4 this matrix is written by a subagent BEFORE the
core: the red pins below are the target the B-12 implementation must turn
green, and the green pins fence the byte-identical legacy.

The doctrine the slice pins (§16.1/§16.2): demounting a stage severs the
STRUCTURAL manifold joint, so pass-through pumping «сквозь» a carried
stage stays FORBIDDEN (no teleportation through passive mass, §4
verbatim) -- but the carried stage rides aboard as dead iron (D-14: its
tank keeps the mass) and a supply line CAN be run down to it (the
Shuttle-ET feed-line class: the same pipe, no length surcharge, no new
constants).  So the DONOR j may be carried while every interior stage
(j+1..k-1) and the RECEIVER k stay attached («донор carried, приёмник
attached» -> ЛЕГАЛЕН); the receiver may never be carried (D-14: a passive
tank takes no fill); a carried stage strictly INSIDE the span keeps
refusing stage_carried; the all-attached path is byte-identical B-7; the
uniform hulls keep firing the FIRST gate no_cross_feed (the branch is
unreachable for the witness/golden anchor fleets).  §16.3 adds exactly ONE
observable: the STAGE_PUMPED event carries from_carried=True ONLY when
the donor is carried -- legacy paths never gain the key.

Honest red/green table (run against the CURRENT B-7 core, before any
vnp_sim change; command: uv run pytest tests/test_carried_pump.py -q):

    (a) RED   -- the carried donor refuses stage_carried in B-7 (the
                 umbilical path does not exist yet); expected red
                 reason: refusal instead of success.
    (b) GREEN -- the all-attached span is byte-identical B-7 and the
                 event carries NO from_carried key -- even when a
                 carried stage rides BELOW the span (the key tracks the
                 DONOR's state, not the ship's).
    (c) GREEN -- a carried receiver refuses stage_carried, books
                 bit-exact, no event (impossible geometry staged by the
                 sanctioned white-box surgery: the bus never detaches).
    (d) GREEN -- a carried stage strictly INSIDE the span refuses
                 stage_carried, books bit-exact, no event -- with an
                 attached donor AND with a carried donor (§16.1 п.1: the
                 rule reads the STATE, not the prefix invariant).
    (e) RED   -- the mismatch pin on the carried path asserts the B-12
                 verdict «substance_mismatch ... ДО книг (как B-7)» and
                 is honestly red now: the B-7 span gate answers
                 stage_carried BEFORE the substance gate is ever
                 reachable, and §16.2 row 1 changes exactly that verdict
                 class (stage_carried -> legal), so the mismatch verdict
                 is only observable once B-12 legalizes the span.  The
                 frozen-books half holds in both cores; the attached
                 control inside the pin is the unchanged B-7 gate.
    (f) GREEN -- «слитое окно → plant_busy, книг не двинул»: a drained
                 chain window refuses with the books frozen (the window
                 discipline is the attached-path B-7 one, §16.1 п.4).
    (g) GREEN -- without the manifold the FIRST gate is no_cross_feed:
                 a garbage span, a real carried donor without the iron
                 and a structless uniform hull all refuse before any
                 span logic runs.
    (h) RED   -- the kinded-room carried pump (the LOX pair half moving
                 only into the receiver's own LOX slot) refuses
                 stage_carried in B-7; expected red reason: refusal
                 instead of success.
    (i) GREEN -- the uniform hulls never emit STAGE_PUMPED (they cannot
                 even stage a carried donor: detach answers
                 not_designed), so the new from_carried key can never
                 fire on an anchor path.

Every fixture below is a REAL designed stack through the spawn channel
(Genome with stages + stage_tank_kinds + cross_feed=True, the
tests/test_cross_feed.py idiom -- no mock structs).  Carried states come
from the PUBLIC detach_stage wherever the geometry allows; only the
impossible geometries -- (c), the (d) interiors -- use the direct state
surgery the task sanctions, each marked with a WHITE-BOX comment.
"""

import pytest

from vnp_sim.core.si import DECIDE_EVERY_TICKS
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 2026123807  # the B-7 anchor seed: same universe, same station
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim(seed: int = SEED) -> SimState:
    return SimState.create(seed=seed)


def _genome(
    fams: tuple[str, ...],
    fracs: tuple[float, ...],
    *,
    kinds: tuple[str, ...] = (),
    cross_feed: bool = False,
) -> Genome:
    """A designed stack; cross_feed rides only when True (the field's own
    False default IS the uniform legacy -- constructing without the kwarg
    keeps the pre-slice byte shape)."""
    kw = dict(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(fracs),
        traits=dict(TRAITS),
    )
    if kinds:
        kw["stage_tank_kinds"] = tuple(kinds)
    if cross_feed:
        kw["cross_feed"] = True
    return Genome(**kw)


def _spawn(sim: SimState, ship_id: str, genome: Genome):
    """Direct kinded spawn (the test_cross_feed idiom: the birth channel
    refuses kinded children from a storable parent), orbiting, tanks dry."""
    sim.spawn_ship(
        ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome
    )
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


def _xfeed(
    sim: SimState,
    ship_id: str,
    fams: tuple[str, ...] = (ION, NTP),
    fracs: tuple[float, ...] = (0.25, 0.75),
    *,
    kinds: tuple[str, ...] = (),
):
    """A designed stack WITH the manifold hardware (the real design
    channel: Genome + apply_design-grade fields, never a mock struct)."""
    return _spawn(
        sim, ship_id, _genome(fams, fracs, kinds=kinds, cross_feed=True)
    )


def _books(ship):
    """The full tank book snapshot (both slots of every stage + the pool
    and the vent counter) a 'nothing moved' pin compares BIT-EXACTLY."""
    return (
        tuple(
            (st.propellant_kg, st.propellant_2_kg)
            for st in ship.stage_structs
        ),
        ship.fuel_kg,
        ship.leaked_kg,
    )


def _pumped(sim: SimState) -> list[dict]:
    """Drain the pending stream and keep ONLY the STAGE_PUMPED events
    (the detach/reattach mirror events stay out of the way)."""
    return [e for e in sim.drain_events() if e["event"] == "STAGE_PUMPED"]


# --- §16.4 (a): the carried donor pumps through the umbilical ----------------


def test_a_carried_donor_pumps_to_the_attached_receiver_above() -> None:
    """(a) «донор carried, приёмник attached» is LEGAL under B-12
    (§16.2 row 1: stage_carried -> ЛЕГАЛЕН, the umbilical): the transfer
    HAPPENS -- the donor tank is debited moved+loss, the receiver tank
    credited moved, the 2% vents into leaked_kg, chain_tick is stamped,
    and STAGE_PUMPED carries from_stage, slot, moved_kg, lost_kg AND the
    additive key from_carried=True (the key exists ONLY on this path,
    §16.3).  RED against B-7: refusal instead of success.
    """
    sim = _sim()
    ship = _xfeed(sim, "S-A")
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    # the PUBLIC demount: the bottom stage keeps its index, tank and books
    # and turns carried aboard (§6.5 п.3).
    assert sim.detach_stage("S-A") is True
    assert ship.stage_structs[0].state == "carried"
    assert ship.stage_structs[1].state == "attached"
    pool_before = ship.fuel_kg
    assert sim.pump_stage(
        "S-A", from_stage=0, to_stage=1, kg=1_000.0, slot=1
    ) is True
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        100_000.0 - 1_020.0, rel=1e-12
    )
    assert ship.stage_structs[1].propellant_kg == pytest.approx(
        1_000.0, rel=1e-12
    )
    assert ship.leaked_kg == pytest.approx(20.0, rel=1e-12)
    # §16.1 п.5: the pool counts the CARRIED tank too (the B-2 invariant
    # already reads it that way) -- the move nets zero in the pool, only
    # the vented 2% leaves (dead residual became live bus fuel).
    assert ship.fuel_kg == pytest.approx(pool_before - 20.0, rel=1e-9)
    assert sum(
        ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))
    ) == pytest.approx(ship.fuel_kg, abs=1e-9)
    assert ship.chain_tick == sim.tick  # the window stamp (the 3rd client)
    (ev,) = _pumped(sim)
    assert (ev["from_stage"], ev["to_stage"], ev["slot"]) == (0, 1, 1)
    assert ev["moved_kg"] == pytest.approx(1_000.0)
    assert ev["lost_kg"] == pytest.approx(20.0)
    assert ev["from_carried"] is True  # §16.3: the additive carried key

    # the longer span: a carried donor over an ATTACHED interior reaches
    # a higher attached receiver (§16.1 п.1: the interior j+1..k-1 must
    # be attached -- and its books never move).
    ship3 = _xfeed(sim, "S-A3", (ION, NTP, NTP), (0.2, 0.3, 0.5))
    ship3.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 0.0))
    assert sim.detach_stage("S-A3") is True
    assert sim.pump_stage(
        "S-A3", from_stage=0, to_stage=2, kg=1_000.0
    ) is True
    assert ship3.stage_structs[0].propellant_kg == pytest.approx(
        50_000.0 - 1_020.0, rel=1e-12
    )
    assert ship3.stage_structs[1].propellant_kg == pytest.approx(
        50_000.0, rel=1e-12
    )
    assert ship3.stage_structs[2].propellant_kg == pytest.approx(
        1_000.0, rel=1e-12
    )
    (ev3,) = _pumped(sim)
    assert (ev3["from_stage"], ev3["to_stage"]) == (0, 2)
    assert ev3["from_carried"] is True


# --- §16.4 (b): the full-attached regression (byte-identical B-7) -------------


def test_b_the_all_attached_span_stays_byte_identical_b7() -> None:
    """(b) full-attached regression: the SAME call geometry with every
    stage attached behaves EXACTLY as the current B-7 core -- the books,
    the window stamp and the event payload are the B-7 numbers and the
    event carries NO from_carried key (§16.3: the key rides ONLY the
    carried-donor path; a ship WITH a carried stage below the span must
    not gain it either -- the donor is attached there).
    """
    sim = _sim()
    ship = _xfeed(sim, "S-B")
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    pool_before = ship.fuel_kg
    assert sim.pump_stage(
        "S-B", from_stage=0, to_stage=1, kg=1_000.0, slot=1
    ) is True
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        100_000.0 - 1_020.0, rel=1e-12
    )
    assert ship.stage_structs[1].propellant_kg == pytest.approx(
        1_000.0, rel=1e-12
    )
    assert ship.leaked_kg == pytest.approx(20.0, rel=1e-12)
    assert ship.fuel_kg == pytest.approx(pool_before - 20.0, rel=1e-9)
    assert ship.chain_tick == sim.tick
    (ev,) = _pumped(sim)
    assert (ev["from_stage"], ev["to_stage"], ev["slot"]) == (0, 1, 1)
    assert ev["moved_kg"] == pytest.approx(1_000.0)
    assert ev["lost_kg"] == pytest.approx(20.0)
    assert "from_carried" not in ev  # the legacy path gains nothing

    # a carried stage OUTSIDE the span (below the attached donor) never
    # blocked the run in B-7 and must stay byte-identical under B-12: the
    # span [1, 2] is all-attached, the donor is NOT carried -- no key.
    ship2 = _xfeed(sim, "S-B2", (ION, NTP, NTP), (0.2, 0.3, 0.5))
    ship2.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 50_000.0))
    assert sim.detach_stage("S-B2") is True
    assert sim.pump_stage(
        "S-B2", from_stage=1, to_stage=2, kg=1_000.0
    ) is True
    assert ship2.stage_structs[1].propellant_kg == pytest.approx(
        48_980.0, rel=1e-12
    )
    (ev2,) = _pumped(sim)
    assert (ev2["from_stage"], ev2["to_stage"]) == (1, 2)
    assert "from_carried" not in ev2


# --- §16.4 (c): the carried receiver ------------------------------------------


def test_c_a_carried_receiver_refuses_stage_carried_books_frozen() -> None:
    """(c) «приёмник carried» -- the receiver must be attached ONLY
    (§16.1 п.2, D-14 verbatim: a carried tank takes NO fill -- the
    passive cargo never burns, its mass is dead): refusal stage_carried,
    every book bit-exact, no event.  Impossible geometry staged by the
    sanctioned white-box surgery: the public detach demounts the BOTTOM
    attached stage only, the TOP receiver (here the bus) can never be
    carried through it.
    """
    sim = _sim()
    ship = _xfeed(sim, "S-C")
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    # WHITE-BOX SURGERY (impossible geometry): mark the TOP receiver
    # stage carried -- the public API cannot reach this state.
    ship.stage_structs[1].state = "carried"
    before = _books(ship)
    assert sim.pump_stage(
        "S-C", from_stage=0, to_stage=1, kg=1_000.0
    ) is False
    assert ship.last_result == "stage_carried"
    assert _books(ship) == before
    assert not _pumped(sim)


# --- §16.4 (d): the carried interior ------------------------------------------


def test_d_a_carried_interior_refuses_stage_carried_books_frozen() -> None:
    """(d) «carried строго внутри промежутка» -- the through-run past a
    passive stage stays FORBIDDEN (§16.1 п.3: rule (1) does not share
    this case; no teleportation of mass through dead iron): refusal
    stage_carried, books bit-exact, no event.  The interior surgery is
    impossible geometry (the public detach can only carry a PREFIX); the
    second scene breaks the prefix invariant ON PURPOSE -- §16.1 п.1:
    «но правило читает состояние» (the rule reads the STATE, not the
    invariant).
    """
    sim = _sim()
    ship = _xfeed(sim, "S-D", (ION, NTP, NTP), (0.2, 0.3, 0.5))
    ship.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 50_000.0))
    # WHITE-BOX SURGERY (impossible geometry): a carried stage strictly
    # INSIDE the span, with an attached donor below it.
    ship.stage_structs[1].state = "carried"
    before = _books(ship)
    assert sim.pump_stage(
        "S-D", from_stage=0, to_stage=2, kg=1_000.0
    ) is False
    assert ship.last_result == "stage_carried"
    assert _books(ship) == before
    assert not _pumped(sim)

    # the same interior break with a CARRIED donor: the umbilical of (a)
    # does not share this case -- the run still refuses, the state (not
    # the invariant) decides.
    ship2 = _xfeed(sim, "S-D2", (ION, NTP, NTP), (0.2, 0.3, 0.5))
    ship2.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 50_000.0))
    assert sim.detach_stage("S-D2") is True  # the public carried donor
    # WHITE-BOX SURGERY (impossible geometry, breaks the prefix invariant
    # on purpose): the interior stage carried under a carried donor.
    ship2.stage_structs[1].state = "carried"
    before2 = _books(ship2)
    assert sim.pump_stage(
        "S-D2", from_stage=0, to_stage=2, kg=1_000.0
    ) is False
    assert ship2.last_result == "stage_carried"
    assert _books(ship2) == before2
    assert not _pumped(sim)


# --- §16.4 (e): the substance gate on the carried path -------------------------


def test_e_substance_mismatch_on_the_carried_path_refuses_before_books() -> None:
    """(e) «mismatch на carried-пути отказывает ДО книг (как B-7)» --
    once B-12 legalizes the carried donor at the span, the UNCHANGED
    substance gate must fire BEFORE any book moves: xenon into an LH2
    slot is a bookkeeping error, not a pump.  The scene is honestly RED
    against B-7 (the B-7 span gate answers stage_carried before the
    substance gate is reachable; §16.2 row 1 changes exactly that verdict
    class, so substance_mismatch is only observable under B-12).  The
    attached control below is the «как B-7» half -- it holds in both
    cores.
    """
    sim = _sim()
    ship = _xfeed(sim, "S-E", kinds=("xenon", "LH2"))
    ship.set_tanks(0.0, per_stage=(80_000.0, 100_000.0))
    assert sim.detach_stage("S-E") is True
    before = _books(ship)
    assert sim.pump_stage(
        "S-E", from_stage=0, to_stage=1, kg=10_000.0
    ) is False
    # the B-12 verdict: the carried donor is legal, the mismatch is not
    # -- and NOTHING moved either way (the books compare bit-exactly).
    assert ship.last_result == "substance_mismatch"
    assert _books(ship) == before
    assert not _pumped(sim)

    # the control: the SAME mismatch with both endpoints attached is the
    # unchanged B-7 gate (refusal before any book moves).
    ship2 = _xfeed(sim, "S-E2", kinds=("xenon", "LH2"))
    ship2.set_tanks(0.0, per_stage=(80_000.0, 100_000.0))
    before2 = _books(ship2)
    assert sim.pump_stage(
        "S-E2", from_stage=0, to_stage=1, kg=10_000.0
    ) is False
    assert ship2.last_result == "substance_mismatch"
    assert _books(ship2) == before2
    assert not _pumped(sim)


# --- §16.4 (f): the chain window ----------------------------------------------


def test_f_a_drained_chain_window_refuses_plant_busy_books_frozen() -> None:
    """(f) «слитое окно → plant_busy, книг не двинул» -- the window
    discipline is VERBATIM the attached-path B-7 one (§16.1 п.4: the
    carried path spends the SAME one bus window -- chain_budget_kg, no
    new constants): a hand-drained window refuses before any book moves,
    no event.
    """
    sim = _sim()
    ship = _xfeed(sim, "S-F")
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    ship.chain_tick = sim.tick  # the window was spent this very tick
    before = _books(ship)
    assert sim.pump_stage(
        "S-F", from_stage=0, to_stage=1, kg=100.0
    ) is False
    assert ship.last_result == "plant_busy"
    assert _books(ship) == before
    assert not _pumped(sim)


# --- §16.4 (g): the first gate without the iron --------------------------------


def test_g_without_the_manifold_the_first_gate_is_no_cross_feed() -> None:
    """(g) «юниформ (нет железа) → no_cross_feed (первый гейт)» -- the
    hardware gate fires BEFORE any span/carried logic: a garbage span, a
    REAL carried donor without the iron (the B-12 legalization must
    never bypass the design-channel claim) and a structless uniform hull
    all read no_cross_feed with the books bit-exact.  The carried donor
    here is staged through the PUBLIC detach (real geometry: any
    designed stack can demount, manifold or not).
    """
    sim = _sim()
    plain = _spawn(sim, "S-G", _genome((ION, NTP), (0.25, 0.75)))
    # the garbage span never reaches the stage logic (bad_stage would be
    # the span-reached answer; the first gate owns the verdict)
    assert sim.pump_stage("S-G", from_stage=99, to_stage=-3) is False
    assert plain.last_result == "no_cross_feed"
    # a real carried donor, still no manifold: the first gate again
    assert sim.detach_stage("S-G") is True
    assert plain.stage_structs[0].state == "carried"
    before = _books(plain)
    assert sim.pump_stage(
        "S-G", from_stage=0, to_stage=1, kg=1_000.0
    ) is False
    assert plain.last_result == "no_cross_feed"
    assert _books(plain) == before
    assert not _pumped(sim)

    # the structless uniform hull: no genome claim, no structs at all
    sim.spawn_ship("S-GU", "eps-eri", "eps-eri-p1", is_bot=False)
    uniform = sim.ships["S-GU"]
    uniform.state = "ORBITING"
    uniform.set_tanks(0.0)
    before_u = _books(uniform)
    assert sim.pump_stage(
        "S-GU", from_stage=0, to_stage=1, kg=1_000.0
    ) is False
    assert uniform.last_result == "no_cross_feed"
    assert _books(uniform) == before_u
    assert not _pumped(sim)


# --- §16.4 (h): the kinded room on the umbilical -------------------------------


def test_h_a_carried_pair_donor_lands_only_in_the_lox_slot() -> None:
    """(h) «вещества легального carried-прогона садятся ТОЛЬКО в слот
    своего вида» -- the kinded room on the umbilical: slot 2 moves ONLY
    the oxidizer half of the LOX pair (LOX -> LOX, the O/F split
    untouched, the fuel slots bit-identical), and slot 1 on the same
    pair moves ONLY the fuel slots -- the B-7 pin style, now with the
    donor carried through the PUBLIC detach.  The events carry
    from_carried=True: the pair path is a carried-donor path too.  RED
    against B-7: refusal instead of success.
    """
    sim = _sim()
    ship = _xfeed(
        sim, "S-H", (CHEM, CHEM), (0.25, 0.75), kinds=("LH2", "LH2")
    )
    st0, st1 = ship.stage_structs
    assert st0.propellant_kind_2 == "LOX" == st1.propellant_kind_2
    # the B-7 white-box tank staging idiom: the pair's own two slots
    st0.propellant_kg = 30_000.0
    st0.propellant_2_kg = 100_000.0
    st1.propellant_kg = 10_000.0
    st1.propellant_2_kg = 0.0
    ship._sync_fuel_from_stocks()
    assert sim.detach_stage("S-H") is True
    fuel0, fuel1 = st0.propellant_kg, st1.propellant_kg
    # slot 2: ONLY the oxidizer half moves, the fuel slots never move
    assert sim.pump_stage(
        "S-H", from_stage=0, to_stage=1, slot=2, kg=20_000.0
    ) is True
    assert st0.propellant_2_kg == pytest.approx(
        100_000.0 - 20_400.0, rel=1e-12
    )
    assert st1.propellant_2_kg == pytest.approx(20_000.0, rel=1e-12)
    assert (st0.propellant_kg, st1.propellant_kg) == (fuel0, fuel1)
    (ev,) = _pumped(sim)
    assert (ev["from_stage"], ev["to_stage"], ev["slot"]) == (0, 1, 2)
    assert ev["moved_kg"] == pytest.approx(20_000.0)
    assert ev["lost_kg"] == pytest.approx(400.0)
    assert ev["from_carried"] is True

    # one pump per window: the second pass needs a fresh window (the
    # test_cross_feed idiom), then slot 1 moves ONLY the fuel slots
    sim.tick += DECIDE_EVERY_TICKS
    ox0, ox1 = st0.propellant_2_kg, st1.propellant_2_kg
    assert sim.pump_stage(
        "S-H", from_stage=0, to_stage=1, slot=1, kg=5_000.0
    ) is True
    assert st0.propellant_kg == pytest.approx(
        fuel0 - 5_100.0, rel=1e-12
    )
    assert st1.propellant_kg == pytest.approx(
        fuel1 + 5_000.0, rel=1e-12
    )
    # the kinded room cut both ways: the LOX slots are frozen now
    assert (st0.propellant_2_kg, st1.propellant_2_kg) == (ox0, ox1)
    (ev2,) = _pumped(sim)
    assert ev2["slot"] == 1
    assert ev2["moved_kg"] == pytest.approx(5_000.0)
    assert ev2["from_carried"] is True


# --- §16.4 (i): the anchor guard ------------------------------------------------


def test_i_uniform_hulls_never_emit_stage_pumped() -> None:
    """(i) «якоря witness/golden не ротированы (юниформ не несёт
    железа)» -- the anchor fleets are uniform and the branch is
    unreachable for them, so the new from_carried key can NEVER fire on
    an anchor path: seed_genome claims no manifold, a structless uniform
    hull refuses the verb at the first gate (any span, any slot) AND
    cannot even stage a carried donor (detach answers not_designed -- no
    structs to carry), and the drained stream holds NO STAGE_PUMPED and
    no from_carried key on any event.
    """
    sim = _sim()
    seed = Genome.seed_genome()
    assert seed.cross_feed is False
    assert "cross_feed" not in seed.as_dict()

    sim.spawn_ship("S-U", "eps-eri", "eps-eri-p1", is_bot=False)
    uniform = sim.ships["S-U"]
    uniform.state = "ORBITING"
    uniform.set_tanks(0.0)
    for frm, to, slot in ((0, 1, 1), (0, 1, 2), (0, 99, 1)):
        assert sim.pump_stage(
            "S-U", from_stage=frm, to_stage=to, slot=slot
        ) is False
        assert uniform.last_result == "no_cross_feed"
    # no struct books -> no stage can EVER turn carried on this hull
    assert sim.detach_stage("S-U") is False
    assert uniform.last_result == "not_designed"
    events = sim.drain_events()
    assert not [e for e in events if e["event"] == "STAGE_PUMPED"]
    assert not any("from_carried" in e for e in events)
