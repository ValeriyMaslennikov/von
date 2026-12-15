"""PHASE 10-3 item 3 (TZ-SIM-DEEPENING §15): the ELECTRONICS (wafer line)
PROCESS -- the second discoverable production process (variant A, program
stage 4, after the recycling process of §14/test_recycle_process.py).

The wafer line (crystal pulling + lithography, 100 MJ/kg -- the most
demanding industrial pass aboard) opens only on PROVEN precision
fabrication practice: sim.chain_service_record["fabricate"] >=
PROC_CHAIN_MIN (8 -- the same proven-practice threshold class as the
recycling gate; the 8/32 FAMILY thresholds untouched). Successful prints
of the MECHANICAL kinds (seal_kit, drive_module -- no electronics share)
accrue the same ledger. The refusal lands BEFORE any bookkeeping: no
materials move, no energy is budgeted, no wear accrues, nothing is
stamped. Consuming an EXISTING electronics stock is NOT gated -- inventory
is a fact, the PRODUCTION process is the discoverable knowledge (the V-1
scrap principle).

Pinned here:
- the gate: 0/7 closed, 8 open; fabricate-only does NOT open recycling
  (the recycling gate needs the full chain -- the two gates stay honest);
- the closed line refuses process_not_proven before ANY bookkeeping
  (materials/hold/wear/chain_tick/ledger untouched, no event);
- mechanical kinds are NOT gated and accrue the ledger;
- refusals never record;
- stock consumption is not gated (panel_set prints with a seeded stock
  while the line is closed);
- telemetry additive: tech_progress/evolution_report gain
  processes_proven.electronics, the bot observation publishes the same
  fleet facts inside the chain block; the chain-off observation has NO
  chain key at all (the legacy byte-identity by construction);
- pickle round trip keeps the gate state; the pre-slice resume (no
  ledger) reads the line closed -- no invented age;
- e2e: the protocol routes fabricate_part('electronics') through the ONE
  dispatcher to the same verdicts (I-1: the world decides);
- the demo bot honestly skips kinds whose production process is unproven
  and prints mechanics -- the line opens through PROVEN PRACTICE
  (variant A: the agent finds the new combination itself).
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering import production as prod
from vnp_sim.engineering.production import (
    PROC_CHAIN_MIN,
    electronics_proven,
    recycling_proven,
)
from vnp_sim.universe import sim as sim_mod
from vnp_sim.universe.bots.demo_bot import Bot

SEED = 20261215


@pytest.fixture()
def chain_sim(monkeypatch):
    """The chain gate OPEN, one landed ship, materials on board."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("W-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.chain_stocks = {
        "ore": 0.0,
        "feedstock": 0.0,
        "materials": {
            "Si-monocrystal": 5_000.0,
            "Copper-C110": 5_000.0,
            "Al-6061-T6": 20_000.0,
            "Glass-borosilicate": 5_000.0,
            "Ti-6Al-4V": 20_000.0,
            "SiC-ceramic": 10_000.0,
            "Steel-304": 10_000.0,
        },
        "spares": {},
    }
    ship.hold_kg = 75_000.0
    return sim, ship


def _stamp_fabricate(sim: sim_mod.SimState, n: int) -> None:
    """Fill the ledger directly: the gate reads what the industry did."""
    rec = sim.chain_service_record
    rec["fabricate"] = rec.get("fabricate", 0) + n


def _give_budget(sim: sim_mod.SimState, ship, ticks: int = 100_000) -> None:
    """Accrue one furnace budget (the same pattern the §7 tests use)."""
    ship.chain_tick = sim.tick
    sim.tick += ticks


# ---------------- the gate and its honest relations ----------------


def test_gate_thresholds_and_the_two_gates_stay_honest() -> None:
    """0/7 closed, 8 open; fabricate-only does NOT open recycling."""
    assert electronics_proven({}) is False
    assert electronics_proven({"fabricate": PROC_CHAIN_MIN - 1}) is False
    assert electronics_proven({"fabricate": PROC_CHAIN_MIN}) is True
    assert electronics_proven({"fabricate": PROC_CHAIN_MIN + 5}) is True
    assert electronics_proven(None) is False  # getattr-safe pre-slice read
    # The recycling gate is a DIFFERENT gate: the full industrial chain.
    assert recycling_proven({"fabricate": 99}) is False


def test_closed_line_refuses_before_any_bookkeeping(chain_sim) -> None:
    """The refusal lands BEFORE materials/energy/wear/stamps."""
    sim, ship = chain_sim
    stocks_before = {k: dict(v) if isinstance(v, dict) else v
                     for k, v in ship.chain_stocks.items()}
    hold_before = ship.hold_kg
    wear_before = ship.plant_wear
    tick_before = ship.chain_tick
    events_before = len(sim.pending)
    assert sim.fabricate_part(ship.id, "electronics") is False
    assert ship.last_result == "process_not_proven"
    # Nothing moved: the gate is before the whole accounting.
    assert ship.chain_stocks == stocks_before
    assert ship.hold_kg == pytest.approx(hold_before)
    assert ship.plant_wear == pytest.approx(wear_before)
    assert ship.chain_tick == tick_before
    assert getattr(sim, "chain_service_record", {}) == {}
    assert len(sim.pending) == events_before + 1  # only ACTION_FAILED


def test_mechanical_prints_accrue_the_ledger(chain_sim) -> None:
    """A mechanical kind (no electronics share) prints with the line
    closed and its success stamps the SAME ledger that opens the line."""
    sim, ship = chain_sim
    _give_budget(sim, ship)
    assert sim.fabricate_part(ship.id, "drive_module") is True
    rec = getattr(sim, "chain_service_record", {})
    assert rec.get("fabricate", 0) == 1
    # The line is still closed at 1 of 8.
    assert sim.fabricate_part(ship.id, "electronics") is False
    assert ship.last_result == "process_not_proven"
    assert rec.get("fabricate", 0) == 1  # the refusal never records


def test_eight_proven_fabricates_open_the_line(chain_sim) -> None:
    """7 refused, 8 open; the print lands the packaged electronics lot."""
    sim, ship = chain_sim
    _stamp_fabricate(sim, PROC_CHAIN_MIN - 1)
    assert sim.fabricate_part(ship.id, "electronics") is False
    assert ship.last_result == "process_not_proven"
    _stamp_fabricate(sim, 1)  # the 8th proven print
    _give_budget(sim, ship)
    assert sim.fabricate_part(ship.id, "electronics") is True
    mass = prod.part_mass("electronics", ship.dry_kg)
    assert float(ship.chain_stocks["spares"]["electronics"]) == pytest.approx(
        mass, rel=1e-6
    )
    assert ship.chain_spare_q["electronics"] == pytest.approx(prod.REFINED_PURITY)


def test_stock_consumption_is_not_gated(chain_sim) -> None:
    """Inventory is a FACT, the production process is the KNOWLEDGE:
    a panel_set prints with a seeded electronics stock while the line
    itself is closed (the V-1 scrap principle)."""
    sim, ship = chain_sim
    assert getattr(sim, "chain_service_record", {}) == {}
    ship.chain_stocks["spares"]["electronics"] = 500.0
    ship.hold_kg += 500.0
    _give_budget(sim, ship)
    assert sim.fabricate_part(ship.id, "panel_set") is True
    assert float(ship.chain_stocks["spares"]["panel_set"]) > 0.0
    # The electronics lot was consumed as-is (no new lot was produced).
    mass = prod.part_mass("panel_set", ship.dry_kg)
    elec = prod.FAB_SPECS["panel_set"]["electronics"] * mass
    assert float(ship.chain_stocks["spares"]["electronics"]) == pytest.approx(
        500.0 - elec, rel=1e-6
    )
    assert ship.chain_stocks["spares"].get("electronics", 0.0) < 500.0


# ---------------- telemetry: additive, one source of facts ----------------


def test_telemetry_publishes_the_gate_to_every_consumer(chain_sim) -> None:
    """tech_progress/evolution_report/the bot observation read the SAME
    gate; the chain-off observation has no chain key (byte-identity)."""
    sim, ship = chain_sim
    tp = sim.tech_progress()
    assert tp["processes_proven"] == {
        "recycling": False,
        "electronics": False,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }
    obs = sim._bot_observation(ship)
    assert obs["chain"]["processes_proven"] == {
        "recycling": False,
        "electronics": False,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }
    _stamp_fabricate(sim, PROC_CHAIN_MIN)
    tp = sim.tech_progress()
    assert tp["processes_proven"]["electronics"] is True
    assert tp["processes_proven"]["recycling"] is False  # chain incomplete
    rep = sim.evolution_report()
    assert rep["processes_proven"] == {
        "recycling": False,
        "electronics": True,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }
    obs = sim._bot_observation(ship)
    assert obs["chain"]["processes_proven"] == {
        "recycling": False,
        "electronics": True,
        "rover_builds": 0,  # TZ §19: the third process count (additive)
    }


def test_chain_off_observation_has_no_chain_block(monkeypatch) -> None:
    """Gate closed: the observation is the legacy shape (no chain key at
    all) -- the golden slice digests it byte-identical."""
    assert prod.PROD_CHAIN is False
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("W-0", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    obs = sim._bot_observation(ship)
    assert "chain" not in obs


# ---------------- state: pickle + the pre-slice resume ----------------


def test_pickle_round_trip_keeps_the_gate_state(chain_sim) -> None:
    """The ledger is core state: the gate survives a pickle round trip."""
    sim, _ship = chain_sim
    _stamp_fabricate(sim, PROC_CHAIN_MIN)
    sim2 = pickle.loads(pickle.dumps(sim))
    assert electronics_proven(getattr(sim2, "chain_service_record", None)) is True


def test_pre_slice_resume_reads_the_line_closed(chain_sim) -> None:
    """A state saved BEFORE the ledger existed reads an empty registry:
    the line is closed, the honest resume invents no age."""
    sim, ship = chain_sim
    if hasattr(sim, "chain_service_record"):
        del sim.chain_service_record  # simulate the pre-slice pickle
    assert electronics_proven(getattr(sim, "chain_service_record", None)) is False
    _give_budget(sim, ship)
    assert sim.fabricate_part(ship.id, "electronics") is False
    assert ship.last_result == "process_not_proven"


# ---------------- e2e: the ONE dispatcher ----------------


def test_e2e_dispatcher_routes_the_same_verdicts(chain_sim) -> None:
    """The protocol action goes through the ONE execution path (I-1:
    bots propose, the world decides) -- same refusals, same success.
    (A success keeps the previous one-shot feedback -- only refusals
    write last_result; the spares stock is the honest success proof.)"""
    sim, ship = chain_sim
    sim.dispatch_bot_action(ship.id, {"type": "fabricate_part", "kind": "electronics"})
    assert ship.last_result == "process_not_proven"
    _stamp_fabricate(sim, PROC_CHAIN_MIN)
    _give_budget(sim, ship)
    mass = prod.part_mass("electronics", ship.dry_kg)
    sim.dispatch_bot_action(ship.id, {"type": "fabricate_part", "kind": "electronics"})
    assert float(ship.chain_stocks["spares"]["electronics"]) == pytest.approx(
        mass, rel=1e-6
    )


# ---------------- the demo bot: honest skip, honest discovery ----------------


def _bot_obs() -> tuple[Bot, dict, dict]:
    """A minimal deterministic observation the bot can plan against."""
    bot = Bot("W-1", {"planets": [], "stars": []}, rng=None)
    obs = {
        "ship": {"engine": "chemical-rs25", "fuel_cap_kg": 100_000.0},
        "genome": {"dry_kg": 120_000.0},
        "design_limits": {
            "engine_module_kg": {"chemical-rs25": 18_000.0},
            "cluster_ref": {"tank_kg_per_prop_kg": 0.075},
        },
    }
    chain = {
        "ore_kg": 0.0,
        "feedstock_kg": 0.0,
        "materials_kg": {
            "Si-monocrystal": 5_000.0,
            "Copper-C110": 5_000.0,
            "Al-6061-T6": 20_000.0,
            "Glass-borosilicate": 5_000.0,
            "Ti-6Al-4V": 20_000.0,
            "SiC-ceramic": 10_000.0,
            "Steel-304": 10_000.0,
        },
        "spares_kg": {
            "seal_kit": 1500.0,
        },  # seal_kit at its 2-unit target (2 x 750 kg); no electronics
        "rigs": 1,
        "plant_wear": 0.0,
        "panel_health": 1.0,
    }
    return bot, obs, chain


def test_bot_skips_unreachable_kinds_and_prints_mechanics() -> None:
    """Line closed: electronics/panel_set/smelter_rig are unreachable
    (no stock can exist); the plan falls through to the MECHANICAL kind."""
    bot, obs, chain = _bot_obs()
    chain["processes_proven"] = {"recycling": False, "electronics": False}
    action = bot._chain_step(obs, chain)
    assert action == {"type": "fabricate_part", "kind": "drive_module"}


def test_bot_does_not_hammer_the_closed_line() -> None:
    """Line closed with NO mechanical deficit either: the plant rests --
    it never requests the kind the sim would refuse (no refusal spam).
    The full reference inventory: 2 seal kits (2 x 750 kg) + one drive
    module (18 t) -- the UNITS-based targets of the QA-night policy."""
    bot, obs, chain = _bot_obs()
    chain["processes_proven"] = {"recycling": False, "electronics": False}
    chain["spares_kg"] = {"seal_kit": 1500.0, "drive_module": 20_000.0}
    assert bot._chain_step(obs, chain) is None


def test_bot_prints_electronics_once_the_line_is_proven() -> None:
    """Line open: the packaged-electronics deficit drives the plan again
    (the bot discovered the process through proven practice)."""
    bot, obs, chain = _bot_obs()
    chain["processes_proven"] = {"recycling": False, "electronics": True}
    action = bot._chain_step(obs, chain)
    assert action == {"type": "fabricate_part", "kind": "electronics"}
