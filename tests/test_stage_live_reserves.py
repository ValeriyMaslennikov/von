"""CORE-1 variant B / B-2: the LIVE per-stage propellant stocks
(TZ-CORE-1-VARIANT-B §1.1/§5.2, cycle 3, N32 2026-12-31).

The stage OWNS its tank. Every burn debits the FIRING stages' own stocks
(the cluster split by the actual mass-flow shares, the sequential tickets
phase-by-phase), every fill runs the documented fill policy (bus first,
then the attached auxiliaries, carried tanks hold), every transfer out
drains the auxiliaries first so the bus keeps the surface reserve, and the
booked-set deficit rule drops a stage whose own tank cannot cover its
flow share and re-prices the survivors (theta_j = 0, the spec's own
semantics). `Ship.fuel_kg` stays the stored ship-level SUM for every
legacy reader.

Uniform ships never materialize tanks at all: the pool IS the one
implicit bus tank and every primitive below takes the exact legacy
single-float branch -- the anchors (witness 2ca034ae, golden 96215a83
real / 281935a4 legacy) are uniform fleets, so their byte-identity is by
construction (the full-suite green + the anchor gates are the uniform
pins; the pins here stage DESIGNED stacks).

Pinned here (designed stacks, white-box where the kernel's own seams
allow):

- the lazy 3-R migration: a pre-B-2 pickle (structs without the stock
  attribute) reads the pool as "the bus tank carries it, the others are
  empty" -- the sum preserved BIT-EXACTLY, idempotent, round-trips;
- the fill policy: bus first, ascending auxiliaries, each tank capped at
  its own design share; the unplaced remainder stays in the source;
- the transfer policy: auxiliaries first, the bus last -- the existing
  pool-level reserve gates then imply the bus KEEPS the reserve;
- the independence rule: an isolated stage never eats another's stock
  (the landing burns the bus tank only; a rich auxiliary cannot rescue
  a poor bus);
- the booked-set deficit fixed point: a short stage drops, the ticket
  re-prices on the survivors; no bookable subset refuses the burn; a
  zero-flow remnant (a pure sail) can never mint a free ticket;
- THE B-2 ACCEPTANCE: a mixed stack with an EMPTY ion stage flies on the
  bus chemistry exactly on the bus's own tank;
- the shed: the stage's object leaves WITH its live stock;
- the leak: the surcharge passes the FIRING tanks' seals by the same
  shares the burn itself used;
- the pool==sum invariant holds after every operation.
"""

from __future__ import annotations

import pickle
import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import (
    ignition_burn_kg,
)
from vnp_sim.universe.sim import SimState

SEED = 20261226
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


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
    """A designed two-stage stack, spawned and fully tanked by the fill
    policy (the honest B-2 birth state)."""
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
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


def _stocks(ship) -> list[float]:
    return [ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))]


def _strip_stocks(ship) -> None:
    """Stage a pre-B-2 pickle: the structs lose the stock attribute (the
    dataclass class default reads 0.0 -- the exact legacy unpickle state)."""
    for st in ship.stage_structs:
        del st.__dict__["propellant_kg"]


# --- the lazy 3-R migration -----------------------------------------------


def test_lazy_seed_maps_the_pool_onto_the_bus_tank_bit_exactly() -> None:
    sim = _sim()
    ship = _designed(sim, "L-1", fracs=(0.5, 0.5))
    pool = ship.fuel_cap_kg
    ship.set_tanks(pool, per_stage=(321_000.0, 111_000.0))
    _strip_stocks(ship)
    # the pool field still carries the pre-slice state a pickle would
    assert ship.fuel_kg == pytest.approx(432_000.0)
    bus = ship.bus_stage_index
    assert ship.stage_fuel_kg(0) == 0.0  # the first read SEEDS: bus=pool, rest 0
    assert ship.stage_fuel_kg(bus) == pytest.approx(432_000.0)
    # the sum is preserved BIT-exactly (no invented, no destroyed stock)
    assert ship.fuel_kg == pytest.approx(432_000.0, abs=0.0)
    assert sum(_stocks(ship)) == ship.fuel_kg
    # idempotent: the second read never re-seeds
    ship.set_tanks(0.0, per_stage=(5.0, 0.0))
    _strip_stocks(ship)
    ship.fuel_kg = 77_000.0
    assert ship.stage_fuel_kg(bus) == pytest.approx(77_000.0)
    assert ship.stage_fuel_kg(0) == 0.0


def test_the_seed_survives_a_real_pickle_round_trip() -> None:
    sim = _sim()
    ship = _designed(sim, "L-2")
    pool = ship.fuel_kg
    restored = pickle.loads(pickle.dumps(sim))
    r_ship = restored.ships["L-2"]
    assert _stocks(r_ship) == _stocks(ship)
    assert r_ship.fuel_kg == pytest.approx(pool)


# --- the fill policy (D-14) ------------------------------------------------


def test_fills_go_bus_first_then_ascending_auxiliaries_capped() -> None:
    sim = _sim()
    ship = _designed(sim, "F-1", fracs=(0.25, 0.75))
    caps = [ship.stage_fuel_cap_kg(j) for j in range(2)]
    assert caps == pytest.approx([0.25 * ship.fuel_cap_kg, 0.75 * ship.fuel_cap_kg])
    ship.set_tanks(0.0)
    # a partial fill: the bus tank takes its cap FIRST, the ion auxiliary
    # (index 0) takes the remainder -- each capped at its own share.
    placed = ship.fill_stage_tanks(caps[1] + 10_000.0)
    assert placed == pytest.approx(caps[1] + 10_000.0)
    assert _stocks(ship)[1] == pytest.approx(caps[1])
    assert _stocks(ship)[0] == pytest.approx(10_000.0)
    assert sum(_stocks(ship)) == ship.fuel_kg  # the pool is the sum
    # the room reports the same two-term headroom
    assert ship.stage_fill_room_kg() == pytest.approx(caps[0] - 10_000.0)
    # what the tanks cannot take stays in the source ledger (the caller
    # keeps it): a fill beyond every cap places only the difference.
    ship.set_tanks(0.0)
    placed = ship.fill_stage_tanks(ship.fuel_cap_kg + 500.0)
    assert placed == pytest.approx(sum(caps), rel=1e-9)


def test_carried_tanks_never_fill_or_drain() -> None:
    """D-14: a demounted (carried) stage's tank holds -- no plumbing reaches
    it; its stock rides the books but never moves again."""
    sim = _sim()
    ship = _designed(sim, "F-2", fracs=(0.5, 0.5))
    ship.set_tanks(0.0, per_stage=(120_000.0, 120_000.0))
    from vnp_sim.universe.sim import SimState as S

    ok = S.dispatch_bot_action(sim, "F-2", {"type": "detach_stage"})
    assert ok is True or ok is None
    assert ship.stage_structs[0].state == "carried"
    carried_stock = ship.stage_fuel_kg(0)
    ship.fill_stage_tanks(1_000_000.0)
    assert ship.stage_fuel_kg(0) == pytest.approx(carried_stock)
    ship.draw_tanks_ordered(1_000_000.0)
    assert ship.stage_fuel_kg(0) == pytest.approx(carried_stock)


# --- the transfer policy (D-15) --------------------------------------------


def test_transfers_drain_auxiliaries_first_and_keep_the_bus_reserve() -> None:
    sim = _sim()
    ship = _designed(sim, "T-1", fracs=(0.5, 0.5))
    ship.set_tanks(0.0, per_stage=(100_000.0, 350_000.0))
    # an external consumer takes 120 t: the ion auxiliary drains to 0,
    # the bus pays only the 20 t remainder -- the surface reserve that
    # rides the bus tank survives the pool-level gate by construction.
    ship.draw_tanks_ordered(120_000.0)
    assert _stocks(ship) == pytest.approx([0.0, 330_000.0])
    # the bus-only case: auxiliaries empty, the whole draw hits the bus
    ship.set_tanks(0.0, per_stage=(0.0, 350_000.0))
    ship.draw_tanks_ordered(50_000.0)
    assert _stocks(ship)[1] == pytest.approx(300_000.0)
    assert sum(_stocks(ship)) == ship.fuel_kg


# --- the independence rule + the acceptance pin -----------------------------


def test_landing_debits_the_bus_tank_only_and_refuses_on_a_poor_bus() -> None:
    sim = _sim()
    ship = _designed(sim, "D-1", fracs=(0.5, 0.5))
    ship.set_tanks(0.0, per_stage=(400_000.0, 1_000.0))
    # the pool covers any honest landing ticket here, the bus tank cannot:
    assert ship.fuel_kg == pytest.approx(401_000.0)
    ok = sim.deploy("D-1")
    assert ok is False and ship.last_result == "not_enough_fuel"
    assert _stocks(ship) == pytest.approx([400_000.0, 1_000.0])  # nothing burned
    # the bus rich enough: the landing debits ONLY the bus tank. The
    # deploy's rover fabrication moves its fuel grant out through the
    # TRANSFER policy (auxiliaries first -- the B-2 doctrine), so the ion
    # tank's delta is exactly the ROVER_DEPLOYED grant, not the landing.
    ship.set_tanks(0.0, per_stage=(400_000.0, 449_000.0))
    ion_before, bus_before = _stocks(ship)
    ok = sim.deploy("D-1")
    grant = 0.0
    for ev in sim.drain_events():
        if ev["event"] == "ROVER_DEPLOYED":
            grant = float(ev.get("fuel_transferred_kg", 0.0))
    if ok:
        assert _stocks(ship)[0] == pytest.approx(ion_before - grant, abs=1e-6)
        assert _stocks(ship)[1] < bus_before
        assert ship.leaked_kg > 0.0 or _stocks(ship)[1] < bus_before
        assert sum(_stocks(ship)) == pytest.approx(ship.fuel_kg, abs=1e-6)
    else:
        # eps-eri-p1's own ticket exceeds the bus tank -- the honest
        # refusal either way, and the auxiliary fuel NEVER paid for it
        assert ship.last_result == "not_enough_fuel"


def test_the_acceptance_mixed_stack_with_an_empty_ion_stage_flies_on_the_bus_tank():
    """THE B-2 acceptance (TZ §5.2): a mixed stack with an EMPTY ion stage
    flies on the bus chemistry exactly on the bus's own tank.

    N53 (V-19): the booking prices from the REAL ignition stack (the
    riding bus tank included -- the empty ion stage rides as dry mass);
    the re-price mirror is the ignition form on the bus chemistry."""
    sim = _sim()
    ship = _designed(sim, "A-1", fracs=(0.5, 0.5))
    ship.set_tanks(0.0, per_stage=(0.0, ship.stage_fuel_cap_kg(1)))
    final_mass = ship.dry_kg + ship.hold_kg
    ignition = final_mass + ship.fuel_kg
    dv_ms = 3_000.0
    booking = ship.book_cluster_burn(ignition, dv_ms, 1.0)
    assert booking is not None
    fire, fuel_req, ue_eff, thrust_eff, _demand = booking
    # the empty ion stage is IN DEFICIT: it dropped out of the firing set
    assert fire == (1,)
    # the ticket re-priced on the bus chemistry alone -- the bus-only
    # IGNITION equation from the REAL stack (the whole tank rides)
    assert fuel_req == pytest.approx(
        ignition_burn_kg(ignition, dv_ms, ship.stage_ue_ms(1)),
        rel=1e-9,
    )
    assert ue_eff == pytest.approx(ship.stage_ue_ms(1), rel=1e-12)
    assert thrust_eff == pytest.approx(ship.stage_thrust_n(1), rel=1e-12)
    # the debit lands ONLY on the bus tank (the empty ion stage did not
    # borrow from anyone -- and no one paid for it)
    bus_before = ship.stage_fuel_kg(1)
    ship.draw_cluster_fuel(fire, 1.0, fuel_req)
    assert ship.stage_fuel_kg(0) == 0.0
    assert bus_before - ship.stage_fuel_kg(1) == pytest.approx(fuel_req, rel=1e-9)
    assert sum(_stocks(ship)) == ship.fuel_kg


def test_the_booked_set_deficit_drops_and_reprices_until_it_covers() -> None:
    # N53 (V-19, dated scene tune): fracs (0.4, 0.6) + fuel_frac 4.5.  The
    # fly price from the REAL stack rides the bus tank almost alone (the
    # ion's 6.6 N thrust carries a ~1.6e-7 flow share): the full-set ticket
    # is ~0.4363 x (dry + hold + T) kg, and the legacy 450 t bus cap sits
    # UNDER it -- the deficit rule would drop the NTP stage and the
    # survivor (the 6.6 N ion) would book a different question.  The
    # bigger, bus-weighted layout lets the HONSET (0, 1) set book.
    sim = _sim()
    ship = _designed(sim, "B-1", fracs=(0.4, 0.6), fuel_frac=4.5)
    final_mass = ship.dry_kg + ship.hold_kg
    ignition = final_mass + ship.fuel_kg
    dv_ms = 5_000.0
    # N53 (V-19): the booking prices from the REAL ignition stack.
    full = ship.book_cluster_burn(ignition, dv_ms, 1.0)
    assert full is not None and full[0] == (0, 1)
    shares = ship.cluster_flow_shares(full[0], 1.0)
    # the ion's own flow share of the full ticket, plus 1 kg of headroom
    ion_need = full[1] * shares[0]
    ship.set_tanks(0.0, per_stage=(ion_need - 1.0, ship.stage_fuel_cap_kg(1)))
    rebooked = ship.book_cluster_burn(ignition, dv_ms, 1.0)
    assert rebooked is not None
    assert rebooked[0] == (1,)  # the short ion stage dropped
    # m0 stays the caller's stack across rounds (the dropped stage's tank
    # RIDES as mass): the re-price is the bus-only IGNITION form from the
    # SAME ignition stack.
    assert rebooked[1] == pytest.approx(
        ignition_burn_kg(ignition, dv_ms, ship.stage_ue_ms(1)),
        rel=1e-9,
    )
    # EVERY stage short -> no bookable subset -> the honest refusal
    ship.set_tanks(0.0)
    assert ship.book_cluster_burn(ignition, dv_ms, 1.0) is None


def test_a_zero_flow_remnant_never_mints_a_free_ticket() -> None:
    """The deficit rule may not drop the set's last real engine: a pure
    sail remnant books no impulsive burn (staged_fuel_for_dv at ue=inf
    would collapse the ticket to ~0 -- the free-ride mint the guard
    refuses; the UNIFORM pure-sail craft keeps its established doctrine)."""
    sim = _sim()
    ship = _designed(sim, "S-9", fams=("solar-sail", CHEM), fracs=(0.05, 0.95))
    ship.set_tanks(0.0, per_stage=(0.0, 1_000.0))  # the chem bus is in deficit
    final_mass = ship.dry_kg + ship.hold_kg
    # N53 (V-19): the REAL ignition stack (the 1 t bus tank rides).
    assert ship.book_cluster_burn(
        final_mass + ship.fuel_kg, 5_000.0, 1.0
    ) is None


def test_the_cluster_debit_follows_the_flow_shares_exactly() -> None:
    sim = _sim()
    ship = _designed(sim, "C-1", fracs=(0.5, 0.5))
    fire = ship.burn_set_stages(None)
    theta = 1.0
    shares = ship.cluster_flow_shares(fire, theta)
    assert sum(shares) == pytest.approx(1.0, abs=1e-12)
    fuel_req = 50_000.0
    before = _stocks(ship)
    ship.draw_cluster_fuel(fire, theta, fuel_req)
    after = _stocks(ship)
    for k, j in enumerate(fire):
        assert before[j] - after[j] == pytest.approx(
            fuel_req * shares[k], rel=1e-9, abs=1e-8
        )
    assert sum(_stocks(ship)) == pytest.approx(ship.fuel_kg, abs=1e-9)


# --- the shed carries the stock ----------------------------------------------


def test_the_shed_stage_leaves_with_its_own_live_stock() -> None:
    sim = _sim()
    ship = _designed(sim, "W-1", fracs=(0.5, 0.5))
    ship.set_tanks(0.0, per_stage=(77_000.0, 300_000.0))
    pool_before = ship.fuel_kg
    shed = sim._shed_stage(ship, into_hold=False)
    assert shed is not None
    # the struct (and its tank) left the tuple: the pool dropped by
    # exactly the shed stage's remaining stock -- the propellant vented
    # with the stage (no cross-feed exists to pump it aboard first).
    assert ship.fuel_kg == pytest.approx(pool_before - 77_000.0)
    assert len(ship.stage_structs) == 1
    assert ship.stage_fuel_kg(0) == pytest.approx(300_000.0)


# --- the leak rides the firing tanks -----------------------------------------


def test_the_leak_charges_the_firing_tanks_by_the_same_shares() -> None:
    sim = _sim()
    ship = _designed(sim, "K-1", fracs=(0.5, 0.5))
    ship.tank_leak_frac = 0.1
    fire = ship.burn_set_stages(None)
    shares = ship.cluster_flow_shares(fire, 1.0)
    priced = 40_000.0
    before = _stocks(ship)
    leaked = sim._charge_leak(ship, priced, fire, shares)
    assert leaked == pytest.approx(4_000.0)
    after = _stocks(ship)
    for k, j in enumerate(fire):
        assert before[j] - after[j] == pytest.approx(
            leaked * shares[k], rel=1e-9, abs=1e-8
        )
    assert ship.leaked_kg == pytest.approx(4_000.0)
    assert sum(_stocks(ship)) == pytest.approx(ship.fuel_kg, abs=1e-9)


# --- the birth gate: the bus share must hold the landing pool ----------------


def test_a_designed_child_whose_bus_cannot_hold_its_landing_is_refused() -> None:
    """B-2's honest consequence inside the birth guarantee: the designed
    child lands on its bus stage alone -- a blueprint whose bus share
    cannot hold its own landing ticket is a born-dead fleet slot, refused
    child_stranded instead of orbiting forever. Staged in the sol-p1
    universe (the birth-world the conftest reference design flies from):
    there the ion-heavy [0.85, 0.15] split passes the assembly on some
    deterministic drafts and then dies on the bus-cap term -- the exact
    refusal that retired the pre-B-2 conftest design."""
    sim = SimState.create(seed=20261221)
    sim.spawn_ship("P-9", "sol", "sol-p1", is_bot=False)
    parent = sim.ships["P-9"]
    parent.state = "ORBITING"
    heavy = dict(
        engine=ION, stages=2, dry_kg=300_000.0, engines=2,
        stage_engines=[ION, NTP], stage_fuel_frac=[0.85, 0.15],
        # B-1 (canon 21.4, 2026-12-49): the deliberate legacy declaration
        stage_tank_kinds=["storable", "storable"],
    )
    verdicts = []
    for _ in range(12):
        parent.hold_kg = 2_000_000.0
        parent.set_tanks(parent.fuel_cap_kg)
        verdicts.append("BUILT" if sim.build_child("P-9", design=dict(heavy))
                        else str(parent.last_result).split(":")[0])
    # no draft of the ion-heavy split ever prints -- and the bus-cap term
    # is the binding refusal on the drafts that pass the assembly
    assert "BUILT" not in verdicts
    assert "child_stranded" in verdicts
    assert sim.ships.get("P-9-c1") is None


# --- uniform ships never materialize tanks ------------------------------------


def test_uniform_ships_keep_the_pool_as_the_one_implicit_bus_tank() -> None:
    sim = _sim()
    sim.spawn_ship("U-9", "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships["U-9"]
    assert ship.stage_families == () and ship.stage_structs == ()
    ship.set_tanks(123_000.0)
    assert ship.fuel_kg == 123_000.0
    ship.draw_tanks_ordered(3_000.0)
    assert ship.fuel_kg == 120_000.0
    placed = ship.fill_stage_tanks(30.0)
    assert placed == 30.0 and ship.fuel_kg == 120_030.0
    assert ship.stage_fill_room_kg() == ship.fuel_cap_kg - ship.fuel_kg
    # the primitive debits are the exact legacy single subtractions
    ship.fuel_kg = 100_000.0
    ship.draw_stage_fuel(0, 40_000.0)
    assert ship.fuel_kg == 60_000.0
    ship.fuel_kg = 100_000.0
    ship.draw_cluster_fuel((), 1.0, 40_000.0)
    assert ship.fuel_kg == 60_000.0
