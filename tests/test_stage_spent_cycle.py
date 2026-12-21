"""N27-C (program stage 5, VON-NEUMANN-RESEARCH-PROGRAM §5): the spent-stage
management cycle -- the engineering capabilities wired into the AI's
OBSERVATION and the RULE bot's honest decision loop.

Pinned here (all additive-view contracts):

- the designed stack publishes its ENGINEERING card: per-book structural
  mass (``dry_kg``), mount ``state``, the sequential-burn ``spent`` read,
  the stack counts (attached / carried / firing) and the ``stage_verbs``
  legality card mirroring the kernel's own refusal order;
- the uniform craft publishes NONE of it (the slice-8 information
  boundary: no stage_books -> no stage state, byte-identical decisions);
- the RULE bot's cycle: a SPENT bottom stage becomes production stock
  (``recycle_stage`` -- N28-B: in EITHER mount state, attached or a
  detached-but-kept carried stage, the owner's night-27 honest-leftovers
  item 5), then -- once the fleet PROVED the chain -- the booked alloy is
  remelted per-alloy (``recycle_scrap`` with the deterministic
  sorted-first material); hold-full / not-spent / uniform paths honestly
  refuse to propose;
- the maintenance card (``chain.maintenance``): honest availability,
  refusal reason and TODAY's price for overhaul_plant / repair_panels /
  reseal_tank, riding the PROD_CHAIN-gated chain block only.

Digest anchors (witness/golden, real + legacy) are byte-identical: the
anchored scenarios never reach the new branch -- proven by the night-27
run, see reports/night-2026-12-26.md. The N28-B carried leg is the same
class: carried stages only ever appear through a detach_stage dispatch
(the RULE bot never proposes one), so the anchored scenarios cannot
reach the new branch either.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.ai.protocol import build_observation
from vnp_sim.engineering import production as prod
from vnp_sim.units.my_bot import Bot
from vnp_sim.universe import sim as sim_mod
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

SEED = 20261226
ION = "electric-ion"
NTP = "nuclear-thermal"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

_STACK_VERBS = (
    "jettison_stage",
    "recycle_stage",
    "detach_stage",
    "reattach_stage",
    "recycle_scrap",
)
_MAINTENANCE_VERBS = ("overhaul_plant", "repair_panels", "reseal_tank")


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _designed(sim: SimState, ship_id: str = "P-27"):
    genome = Genome(
        engine_name=ION,
        stages=2,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=(ION, NTP),
        stage_fuel_frac=(0.5, 0.5),
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    ship.hold_kg = 0.0
    return ship


def _bot(sim: SimState, ship_id: str) -> Bot:
    return Bot(
        ship_id=ship_id,
        intel=sim._intel,
        rng=DeterministicRng(None),
        genome=None,
    )


# ---------------- the observation card (designed vs uniform) ---------------


def test_designed_stack_publishes_the_engineering_card() -> None:
    """stages_* counts, per-book dry_kg/state and the legality card."""
    sim = _sim()
    ship = _designed(sim)
    obs = sim._bot_observation(ship)
    blk = obs["ship"]
    assert blk["stages_attached"] == 2
    assert blk["stages_carried"] == 0
    assert blk["stages_firing"] == 2
    verbs = blk["stage_verbs"]
    for v in _STACK_VERBS:
        assert set(verbs[v].keys()) >= {"ok", "reason"}, v
    # the craft carries nothing detached yet -> the LIFO mirror refuses
    assert verbs["reattach_stage"] == {"ok": False, "reason": "nothing_carried"}
    # the chain is off in tests -> the process verb refuses by the GATE
    assert verbs["recycle_scrap"]["ok"] is False
    assert verbs["recycle_scrap"]["reason"] == "prod_chain_off"
    # the book extras: structural mass + state + NOT spent (tank is full)
    b0 = blk["stage_books"][0]
    assert b0["dry_kg"] == pytest.approx(ship.stage_structs[0].dry_kg, abs=0.1)
    assert b0["state"] == "attached"
    assert b0["spent"] is False


def test_spent_reads_the_stages_own_live_tank() -> None:
    """spent (B-2/N32, re-pinned from the pool-derived read with a dated
    reason): the stage's OWN tank is empty. Pre-B-2 the predicate was
    DERIVED from the pool against the shares above j -- a number that
    lied under live tanks (a rich auxiliary masked an empty bus share);
    with the stage owning its tank the honest read is its own stock, and
    the bot's cycle below branches on exactly this published boolean."""
    sim = _sim()
    ship = _designed(sim)
    # full tanks -> nothing spent
    obs = sim._bot_observation(ship)
    assert all(b["spent"] is False for b in obs["ship"]["stage_books"])
    # the BOTTOM stage's own tank drained, the bus tank still full -> the
    # bottom book is spent, the bus one is not (the exact scene the old
    # pool-derived predicate needed a partial-pool drain to stage)
    ship.set_tanks(0.0, per_stage=(0.0, ship.stage_fuel_cap_kg(1)))
    obs = sim._bot_observation(ship)
    books = obs["ship"]["stage_books"]
    assert books[0]["spent"] is True
    assert books[1]["spent"] is False
    # every tank empty -> every book spent (the pool-derived predicate
    # kept the top stage alive at epsilon; the honest tank read does not)
    ship.set_tanks(0.0)
    obs = sim._bot_observation(ship)
    assert all(b["spent"] is True for b in obs["ship"]["stage_books"])


def test_uniform_observation_publishes_no_stage_state() -> None:
    """The slice-8 boundary: no stage_books -> no stage state keys at all."""
    sim = _sim()
    ship = sim.spawn_ship("U-27", "eps-eri", "eps-eri-p1", is_bot=False)
    ship.set_tanks(ship.fuel_cap_kg)
    obs = sim._bot_observation(ship)
    blk = obs["ship"]
    assert "stage_books" not in blk
    assert "stage_verbs" not in blk
    assert "stages_attached" not in blk
    assert "stages_carried" not in blk
    assert "stages_firing" not in blk
    # the maintenance card rides the CHAIN block -- chain off -> no card
    assert "maintenance" not in (obs.get("chain") or {})


def test_protocol_packet_carries_the_card_for_llm_agents() -> None:
    """The §58.3.1 AI packet (build_observation) exposes the same card."""
    sim = _sim()
    ship = _designed(sim)
    obs = build_observation(sim, ship)
    blk = obs["ship"]
    assert "stage_verbs" in blk and "stages_attached" in blk
    assert blk["stage_books"][0]["dry_kg"] == pytest.approx(
        ship.stage_structs[0].dry_kg, abs=0.1
    )


# ---------------- the RULE bot's spent-stage cycle ----------------


@pytest.fixture()
def chain_sim(monkeypatch):
    """The recycling gate OPEN, the ledger PROVEN (the fleet did 8/8/8)."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = _sim()
    for op in ("refine", "smelt", "fabricate"):
        sim.chain_service_record[op] = 8
    return sim


def test_bot_proposes_recycle_stage_on_a_spent_bottom_stage() -> None:
    sim = _sim()
    ship = _designed(sim)
    ship.set_tanks(0.0)
    bot = _bot(sim, ship.id)
    action = bot.decide(sim._bot_observation(ship))
    assert action == {"type": "recycle_stage"}


def test_hold_full_bot_stays_silent_no_refusal_spam() -> None:
    """No hold room for the stage's explicit dry mass -> the card refuses
    (no_hold_space) and the bot proposes NO stage verb (its OTHER honest
    priorities may still speak -- a full hold of ore legitimately wants
    refine; the pin is the CYCLE's silence)."""
    sim = _sim()
    ship = _designed(sim)
    ship.set_tanks(0.0)
    ship.hold_kg = ship.hold_cap_kg
    obs = sim._bot_observation(ship)
    assert obs["ship"]["stage_verbs"]["recycle_stage"]["reason"] == "no_hold_space"
    bot = _bot(sim, ship.id)
    action = bot.decide(obs)
    assert action is None or action.get("type") not in _STACK_VERBS


def test_the_full_cycle_books_alloy_then_bot_remelts_it(chain_sim) -> None:
    """recycle_stage (executed by the ENVIRONMENT) -> the alloy table is
    published -> the bot remelts the deterministic sorted-first alloy."""
    sim = chain_sim
    ship = _designed(sim)
    ship.set_tanks(0.0)
    bot = _bot(sim, ship.id)
    first = bot.decide(sim._bot_observation(ship))
    assert first == {"type": "recycle_stage"}
    # NOTE: dispatch_bot_action is -> None by contract; the verdict
    # rides ship.last_result (None = success) and the state change itself.
    sim_mod.SimState.dispatch_bot_action(sim, ship.id, dict(first))
    assert ship.last_result is None
    # The cycle's second leg must be reachable regardless of the bot's
    # FUEL priority in this universe: refill the tank (the spent stage is
    # already recycled; books[0] is the intact upper stage now).
    ship.set_tanks(ship.fuel_cap_kg)
    obs = sim._bot_observation(ship)
    chain = obs["chain"]
    assert chain["processes_proven"]["recycling"] is True
    alloy = chain["alloy_scrap"]
    assert alloy and all(kg > 0.0 for kg in alloy.values())
    second = bot.decide(obs)
    assert second == {"type": "recycle_scrap", "material": sorted(alloy)[0]}


# ---------------- N28-B: the carried leg of the honest cycle ----------------


def _carried_spent(sim: SimState):
    """The scene: a designed 2-stage stack whose SPENT bottom stage the
    owner DETACHED (carried) -- a reuse choice whose dead mass the honest
    cycle now also reclaims (night-27 honest-leftovers item 5)."""
    ship = _designed(sim)
    ship.set_tanks(0.0)
    sim_mod.SimState.dispatch_bot_action(sim, ship.id, {"type": "detach_stage"})
    assert ship.last_result is None
    return ship


def test_carried_spent_stage_enters_the_honest_cycle(chain_sim) -> None:
    """(a) The card ALREADY exposes carried-stage legality: the kernel's
    _shed_stage never reads the mount state, so the bot proposes the
    same honest recycle_stage for the spent carried bottom book."""
    sim = chain_sim
    ship = _carried_spent(sim)
    obs = sim._bot_observation(ship)
    books = obs["ship"]["stage_books"]
    assert books[0]["state"] == "carried" and books[0]["spent"] is True
    # the card mirror of the kernel predicate: ok for the carried bottom
    assert obs["ship"]["stage_verbs"]["recycle_stage"] == {"ok": True, "reason": None}
    bot = _bot(sim, ship.id)
    assert bot.decide(obs) == {"type": "recycle_stage"}


def test_the_carried_cycle_executes_and_books_the_scrap_partition(
    chain_sim,
) -> None:
    """(b) End-to-end: the environment ACCEPTS the proposal (the night-27
    live probe) and the stage mass books into the scrap partition."""
    sim = chain_sim
    ship = _carried_spent(sim)
    stage_kg = ship.stage_structs[0].dry_kg
    bot = _bot(sim, ship.id)
    action = bot.decide(sim._bot_observation(ship))
    assert action == {"type": "recycle_stage"}
    sim_mod.SimState.dispatch_bot_action(sim, ship.id, dict(action))
    assert ship.last_result is None  # the kernel accepted the carried stage
    assert ship.hold_kg == pytest.approx(stage_kg)
    stocks = ship.chain_stocks
    alloy = stocks.get("alloy_scrap", {})
    assert alloy and all(kg > 0.0 for kg in alloy.values())
    booked = sum(alloy.values()) + float(stocks.get("scrap", 0.0))
    assert booked == pytest.approx(stage_kg)  # the scrap partition took it all
    # the carried set is empty now; the intact upper stage is the bottom
    obs = sim._bot_observation(ship)
    assert obs["ship"]["stages_carried"] == 0
    assert obs["ship"]["stage_books"][0]["state"] == "attached"


def test_carried_stage_not_spent_stays_untouched(chain_sim) -> None:
    """(c) A carried stage whose designed share the pool still covers is
    NOT proposed -- the cycle is spent-only (the bot's own policy)."""
    sim = chain_sim
    ship = _designed(sim)  # full tank -> nothing spent
    sim_mod.SimState.dispatch_bot_action(sim, ship.id, {"type": "detach_stage"})
    assert ship.last_result is None
    obs = sim._bot_observation(ship)
    assert obs["ship"]["stage_books"][0]["state"] == "carried"
    assert obs["ship"]["stage_books"][0]["spent"] is False
    bot = _bot(sim, ship.id)
    action = bot.decide(obs)
    assert action is None or action.get("type") != "recycle_stage"


def test_carried_cycle_is_silent_when_the_hold_cannot_take_the_mass(
    chain_sim,
) -> None:
    """(d) No bay room for the carried stage's explicit dry mass -> the
    card refuses (no_hold_space) and the bot does not spam the verb."""
    sim = chain_sim
    ship = _carried_spent(sim)
    ship.hold_kg = ship.hold_cap_kg
    obs = sim._bot_observation(ship)
    assert obs["ship"]["stage_verbs"]["recycle_stage"]["reason"] == "no_hold_space"
    bot = _bot(sim, ship.id)
    action = bot.decide(obs)
    assert action is None or action.get("type") not in _STACK_VERBS


def test_validate_mirror_agrees_on_the_carried_cycle(chain_sim) -> None:
    """(e) The night-17 mirror discipline: _validate carries the SAME
    predicate as the _spent_stage_action branch for the carried leg."""
    sim = chain_sim
    ship = _carried_spent(sim)
    bot = _bot(sim, ship.id)
    o = bot._norm(sim._bot_observation(ship))
    # spent + carried + room -> the honest proposal validates
    assert bot._validate({"type": "recycle_stage"}, o) == {"type": "recycle_stage"}
    # B-2/N32 (re-pinned with a dated reason): "the share covered again"
    # used to be staged by REFILLING the ship -- under live tanks a
    # CARRIED stage's tank can never be refilled (D-14: no plumbing
    # reaches a demounted stage), so the honest not-spent scene is a
    # carried stage that still HOLDS its own stock (a reuse candidate the
    # pilot chose to carry precisely because its tank is not empty).
    ship.set_tanks(0.0, per_stage=(ship.stage_fuel_cap_kg(0), 0.0))
    o = bot._norm(sim._bot_observation(ship))
    assert o["ship"]["stage_books"][0]["spent"] is False
    # not spent + carried -> the mirror drops the verb
    assert bot._validate({"type": "recycle_stage"}, o) is None


def test_validate_mirror_rejects_stale_stage_verbs() -> None:
    """The night-18 mirror discipline: _validate must not bless a verb the
    environment would refuse (and must not block the honest one)."""
    sim = _sim()
    ship = _designed(sim)
    bot = _bot(sim, ship.id)
    o = bot._norm(sim._bot_observation(ship))
    # fresh stage -> recycle_stage is NOT honest, the mirror drops it
    kept = bot._validate({"type": "recycle_stage"}, o)
    assert kept is None
    # spent + attached + room -> the honest proposal passes
    ship.set_tanks(0.0)
    o = bot._norm(sim._bot_observation(ship))
    kept = bot._validate({"type": "recycle_stage"}, o)
    assert kept == {"type": "recycle_stage"}
    # a recycle_scrap for an alloy with no stock -> the mirror drops it
    kept = bot._validate({"type": "recycle_scrap", "material": "Unobtainium"}, o)
    assert kept is None


# ---------------- the maintenance card ----------------


def test_maintenance_card_prices_the_three_verbs(chain_sim) -> None:
    sim = chain_sim
    ship = _designed(sim)
    obs = sim._bot_observation(ship)
    card = obs["chain"]["maintenance"]
    for v in _MAINTENANCE_VERBS:
        entry = card[v]
        assert set(entry.keys()) >= {"ok", "reason", "cost_kg"}, v
        assert entry["cost_kg"] > 0.0
    # a fresh craft: panels healthy, tank sealed -> both refuse honestly
    assert card["repair_panels"]["reason"] == "panels_healthy"
    assert card["reseal_tank"]["reason"] == "tank_sealed"
    # the overhaul price is the published 5 % of dry mass as feedstock
    from vnp_sim.engineering.quality import OVERHAUL_ORE_FRACTION

    assert card["overhaul_plant"]["cost_kg"] == pytest.approx(
        ship.dry_kg * OVERHAUL_ORE_FRACTION, rel=0.02
    )


def test_maintenance_card_rides_only_the_gated_chain_block() -> None:
    """Chain OFF -> no chain block -> no maintenance card (additivity)."""
    sim = _sim()
    ship = _designed(sim)
    obs = sim._bot_observation(ship)
    assert obs.get("chain") is None
