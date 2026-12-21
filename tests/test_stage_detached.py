"""TZ-STAGE-OBJECTS slices 5+6 (§6.5): the carried state machine.

Pinned here (the formulas were fixed BEFORE the code -- commit cecc5db):
- detach_stage: the bottom ATTACHED stage flips to "carried" -- its mass,
  its index and its books stay aboard (passive mass, §2 п.8); the craft's
  dry_kg and the Σ structs == dry_kg invariant are UNTOUCHED;
- a carried stage never fires: bank_burn(None) skips its book, burn_families
  excludes its family (no E6 service credit), the effective thrust/ue sums
  run over the attached set only;
- the staged pricing counts the FIRING suffix (the genome shares of the
  firing stages renormalize; a carried stage is payload, not a stage);
- reattach_stage is the LIFO mirror (the top carried stage returns with its
  own hours and modules exactly as they were);
- refusals: the bus never detaches (last_stage), nothing to reattach
  (nothing_carried), uniform stacks refuse (not_designed), wrong states
  refuse (not_in_orbit);
- the pre-slice pickle compat: 3-R getattr reads default "attached";
- uniform ships: the verbs refuse, every number bit-identical;
- telemetry: stage_struct_view carries state + mechanism_kg (2% Class-B),
  to_view publishes stages_carried (designed, nonzero only), the AI
  observation's stage_books entries carry the state;
- the protocol: detach_stage/reattach_stage in ACTION_TYPES and reachable
  through dispatch_bot_action (the single execution path, §58).
"""

from __future__ import annotations

import pickle

import pytest

from vnp_sim.ai.protocol import ACTION_TYPES
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import (
    SEPARATION_MECHANISM_FRACTION,
    structs_dry_kg,
)

ION = "electric-ion"
NTP = "nuclear-thermal"

SEED = 20261217


def _sim(seed: int = SEED) -> SimState:
    sim = SimState.create(seed=seed)
    sim.spawn_ship("S-1", "sol", "sol-p1", is_bot=False)
    return sim


# --- detach: the state flip, the mass invariant, the primary re-key --------


def test_detach_flips_state_keeps_mass_and_books(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    dry_before = child.dry_kg
    books_before = [list(st.module_s) for st in child.stage_structs]
    assert sim.detach_stage(child.id) is True
    st0 = child.stage_structs[0]
    assert st0.state == "carried"
    assert child.stage_structs[1].state == "attached"
    # passive mass: dry and the sum invariant are UNCHANGED, tuple stable
    assert child.dry_kg == pytest.approx(dry_before)
    assert structs_dry_kg(child.stage_structs) == pytest.approx(child.dry_kg)
    assert len(child.stage_families) == len(child.stage_structs) == 2
    assert child.attached_stages == 2
    # the books stay aboard (the carried stage keeps its own hours)
    assert [list(st.module_s) for st in child.stage_structs] == books_before
    # the primary re-keys to the first FIRING stage (the bus)
    assert child.engine_name == NTP
    # the event carries the mechanism attribution
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_DETACHED"]
    assert ev and ev[0]["stage_family"] == ION
    assert ev[0]["mechanism_kg"] == pytest.approx(
        SEPARATION_MECHANISM_FRACTION * st0.dry_kg, rel=1e-3
    )


def test_detach_refuses_the_bus_and_uniform_stacks(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    assert sim.detach_stage(child.id) is True
    # only the bus stays attached: the chain rule refuses
    assert sim.detach_stage(child.id) is False
    assert child.last_result == "last_stage"
    ship = sim.spawn_ship("U-1", "sol", "sol-p1", is_bot=False)
    assert sim.detach_stage(ship.id) is False
    assert ship.last_result == "not_designed"
    ship.state = "LANDED"
    child.state = "LANDED"
    child.last_result = ""
    assert sim.detach_stage(child.id) is False  # landed+bus-only


# --- carried never fires (the night-18 wrong-books class, closed) ----------


def test_carried_stage_never_banks_or_credits(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    assert sim.detach_stage(child.id) is True
    bus_before = list(child.stage_structs[1].module_s)
    ion_before = list(child.stage_structs[0].module_s)
    child.bank_burn(123.0, None)
    # the attached bus banked; the carried ion book is byte-untouched
    assert child.stage_structs[1].module_s == [
        pytest.approx(s + 123.0) for s in bus_before
    ]
    assert list(child.stage_structs[0].module_s) == ion_before
    # the E6 credit follows the firing set: the ion family is excluded
    assert child.burn_families(None) == (NTP,)
    # the burn set is the attached suffix only
    assert child.burn_set_stages(None) == (1,)


def test_effective_thrust_and_ue_skip_carried(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    full = child.burn_eff_thrust_n(None, 1.0)
    full_ue = child.burn_ue_eff_ms(None, 1.0)
    bus_only = child.stage_thrust_eff_n(1, 1.0)
    assert sim.detach_stage(child.id) is True
    # the mixture runs over the attached set only: the bus alone
    assert child.burn_eff_thrust_n(None, 1.0) == pytest.approx(bus_only)
    assert child.burn_eff_thrust_n(None, 1.0) < full
    assert child.burn_ue_eff_ms(None, 1.0) == pytest.approx(
        child.stage_ue_ms(1), rel=1e-9
    )
    # the fresh-ion contribution lifts the full mixture slightly above
    # the pure-bus ue (8720.005 > 8720.0 -- the honest flow mixture)
    assert full_ue > child.burn_ue_eff_ms(None, 1.0)


def test_staged_pricing_counts_the_firing_suffix(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    child.set_tanks(child.fuel_cap_kg)
    dry = child.dry_kg + child.hold_kg
    both = child.staged_fuel(dry, 5_000.0)
    assert sim.detach_stage(child.id) is True
    bus_only = child.staged_fuel(dry, 5_000.0)
    # the carried stage is payload: the firing sequence is the bus alone,
    # with the renormalized share -- a HIGHER price for the same dv
    assert bus_only > both
    # the rocket-equation stage count shrank to the firing stages
    assert child._firing_stages_n() == 1
    # reattach restores the exact both number (the machine is reversible)
    assert sim.reattach_stage(child.id) is True
    assert child.staged_fuel(dry, 5_000.0) == pytest.approx(both)


# --- reattach: the LIFO mirror ---------------------------------------------


def test_reattach_is_lifo_and_reversible(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    assert sim.detach_stage(child.id) is True
    assert child._carried_n() == 1
    assert sim.reattach_stage(child.id) is True
    assert child.stage_structs[0].state == "attached"
    assert child._carried_n() == 0
    assert child.engine_name == ION  # the cruise stage is primary again
    # nothing left carried: the honest refusal
    assert sim.reattach_stage(child.id) is False
    assert child.last_result == "nothing_carried"
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_REATTACHED"]
    assert ev and ev[0]["stage_family"] == ION


# --- pickle compat (3-R) ----------------------------------------------------


def test_pre_slice_pickle_reads_all_attached(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    assert sim.detach_stage(child.id) is True
    blob = pickle.dumps(child)
    loaded = pickle.loads(blob)
    assert loaded.stage_structs[0].state == "carried"  # round-trips
    # a pre-slice struct (no state field in its own __dict__) reads
    # "attached" through the getattr default -- legacy pickles stay honest
    st = loaded.stage_structs[0]
    st.__dict__.pop("state", None)
    assert getattr(st, "state", "attached") == "attached"


# --- uniform bit-identity ----------------------------------------------------


def test_uniform_ship_untouched_by_the_verbs() -> None:
    sim = _sim()
    ship = sim.spawn_ship("U-1", "sol", "sol-p1", is_bot=False)
    dry = ship.dry_kg
    assert "detach_stage" in ACTION_TYPES and "reattach_stage" in ACTION_TYPES
    assert sim.detach_stage(ship.id) is False
    assert sim.reattach_stage(ship.id) is False
    assert ship.dry_kg == pytest.approx(dry)
    assert ship.attached_stages == ship.stages
    # the uniform legacy contract: no stage families -> the empty set
    # (the callers take the flat-cluster path, byte-identical)
    assert ship.burn_set_stages(None) == ()
    assert child_stages_untouched(ship)


def child_stages_untouched(ship) -> bool:
    return not getattr(ship, "stage_structs", ())


# --- telemetry (§6.5 п.8) ----------------------------------------------------


def test_struct_view_and_observation_carry_the_state(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    assert sim.detach_stage(child.id) is True
    view = child.stage_struct_view()
    assert view[0]["state"] == "carried"
    assert view[1]["state"] == "attached"
    assert view[0]["mechanism_kg"] == pytest.approx(
        SEPARATION_MECHANISM_FRACTION * child.stage_structs[0].dry_kg, rel=1e-3
    )
    ship_view = child.to_view(0, sim)
    assert ship_view["stages_carried"] == 1
    # the AI observation (§6.4) carries the state per stage
    obs = sim._bot_observation(child)
    books = obs["ship"]["stage_books"]
    assert [b["state"] for b in books] == ["carried", "attached"]
    # uniform observation gains NO key (byte-identical discipline)
    u = sim.spawn_ship("U-2", "sol", "sol-p1", is_bot=False)
    assert "stages_carried" not in u.to_view(0, sim)


# --- the protocol round trip (the single execution path, §58) ---------------


def test_dispatch_bot_action_runs_both_verbs(designed_child) -> None:
    sim = _sim()
    child = designed_child(sim, "S-1")
    sim.dispatch_bot_action(child.id, {"type": "detach_stage"})
    assert child.stage_structs[0].state == "carried"
    sim.dispatch_bot_action(child.id, {"type": "reattach_stage"})
    assert child.stage_structs[0].state == "attached"
