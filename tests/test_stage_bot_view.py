"""TZ-STAGE-OBJECTS slice 8 (program stage 3): the stage state wired into
the AI observation and the bot's planned-overhaul decision.

The formulas were fixed BEFORE the code (TZ §6.4, commit 456bdfc). This
closes the night-17 honest remainder 1: the bot's proactive refit compared
the MAX book against the stage-0 family's passport -- an ion cruise's huge
rating judged a worn NTP bus, so the bus module never got a PLANNED
overhaul and had to die at 1.5x (the environment's own scan has been
per-family honest since slice 3).

Pinned here:
- the designed ship block carries stage_families + stage_books (per-stage
  family / cluster / alive / book hours / the family's passport) and the
  HONEST modules_mounted (the sum of the attached stages' clusters);
- the uniform ship block gains NO key and keeps the legacy values
  (byte-identical observation; the evo fleets are uniform);
- the NTP bus at 1.0x ITS passport with a fresh ion cruise now yields the
  bot's {"type": "refit"} decision (pre-fix: never);
- the uniform craft's decision predicate is the legacy max-vs-stage-0
  comparison (bit-identical decisions);
- the §58.3.1 packet (build_observation) carries the same blocks -- the
  MANUAL/LLM channel sees the stage state too.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from vnp_sim.engineering.probe import ENGINES as ENGINE_ROSTER
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import ENGINE_SERVICE_FRACTION
from vnp_sim.universe.sim import SimState

SEED = 20261212
ION = "electric-ion"
NTP = "nuclear-thermal"

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _designed_ship(sim: SimState, ship_id: str):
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
    ship.fuel_kg = ship.fuel_cap_kg
    return ship


def _bot(sim: SimState, ship_id: str):
    from vnp_sim.units.my_bot import Bot

    return Bot(
        ship_id=ship_id,
        intel=sim._intel,
        rng=DeterministicRng(None),
        genome=None,
    )


# --- the designed observation ---------------------------------------------


def test_designed_observation_carries_the_stage_books() -> None:
    sim = _sim()
    ship = _designed_ship(sim, "M-31")
    obs = sim._bot_observation(ship)
    blk = obs["ship"]
    # The families arrive in stage order; the books name each stage's own
    # cluster, alive modules and THE FAMILY'S passport.
    assert blk["stage_families"] == [ION, NTP]
    assert [b["family"] for b in blk["stage_books"]] == [ION, NTP]
    for b in blk["stage_books"]:
        assert b["modules_mounted"] == 2
        assert b["modules_alive"] == 2
        assert b["rated_hours_h"] == round(
            ENGINE_ROSTER[b["family"]].rated_burn_s / 3600.0, 1
        )
        assert b["hours_max_h"] == 0.0
    # The mounted count is the honest sum over the attached stages.
    assert blk["modules_mounted"] == 4
    assert blk["modules_ok"] == 4


def test_uniform_observation_gains_no_key() -> None:
    """The uniform (flat-book) ship block keeps EXACTLY the legacy keys --
    no stage_families, no stage_books -- and the legacy mounted count."""
    sim = _sim()
    ship = sim.spawn_ship("M-32", "eps-eri", "eps-eri-p1", is_bot=False)
    ship.fuel_kg = ship.fuel_cap_kg
    obs = sim._bot_observation(ship)
    blk = obs["ship"]
    assert "stage_families" not in blk
    assert "stage_books" not in blk
    assert blk["modules_mounted"] == max(1, ship.engines)


# --- the bot's per-family planned overhaul (the night-17 remainder) -------


def test_bot_proactive_refit_on_the_worn_bus_family() -> None:
    """The NTP bus book reaches 1.0x ITS OWN passport while the ion cruise
    book is far below the ion passport: the bot now requests the planned
    refit (pre-fix this scene NEVER triggered one -- the cruise rating
    judged the bus, the bus had to die at 1.5x)."""
    sim = _sim()
    ship = _designed_ship(sim, "M-33")
    ntp_rated_s = ENGINE_ROSTER[NTP].rated_burn_s
    ship.stage_structs[1].module_s[0] = ENGINE_SERVICE_FRACTION * ntp_rated_s
    ship.stage_structs[1].module_s[1] = 0.5 * ENGINE_SERVICE_FRACTION * ntp_rated_s
    # The ion cruise book stays pristine: the legacy max-vs-stage-0 check
    # saw `ion hours < ion rated` and never fired.
    cost = sim._refit_cost_kg(ship)
    ship.hold_kg = max(ship.hold_kg, cost + 10_000.0)
    assert ship.state == "ORBITING"
    bot = _bot(sim, "M-33")
    action = bot.decide(sim._bot_observation(ship))
    assert isinstance(action, dict) and action.get("type") == "refit"


def test_bot_uniform_predicate_unchanged() -> None:
    """No stage_books -> the legacy max-vs-stage-0 predicate, verbatim:
    hours >= rated asks for the refit, hours < rated does not."""
    sim = _sim()
    ship = sim.spawn_ship("M-34", "eps-eri", "eps-eri-p1", is_bot=False)
    ship.fuel_kg = ship.fuel_cap_kg
    bot = _bot(sim, "M-34")
    # Below the passport: no proactive refit request (nothing is due).
    ship.module_s[0] = 0.5 * ENGINE_SERVICE_FRACTION * ship.engine.rated_burn_s
    action = bot.decide(sim._bot_observation(ship))
    assert not (isinstance(action, dict) and action.get("type") == "refit")
    # At (just above) the passport: the legacy proactive branch fires
    # (bit-identical). NOTE: exactly AT the passport the observation's
    # 2-decimal hours round DOWN below the 1-decimal rated (41666.67 <
    # 41666.7 -- the pre-existing display-rounding edge of the legacy
    # predicate, unchanged tonight); the realistic service-due scene sits
    # above the threshold and fires honestly.
    ship.module_s[0] = 1.01 * ENGINE_SERVICE_FRACTION * ship.engine.rated_burn_s
    cost = sim._refit_cost_kg(ship)  # priced AFTER aging (the due scan)
    ship.hold_kg = max(ship.hold_kg, cost + 10_000.0)
    action2 = bot.decide(sim._bot_observation(ship))
    assert isinstance(action2, dict) and action2.get("type") == "refit"


# --- the 58 protocol packet ------------------------------------------------


def test_protocol_packet_carries_the_stage_books() -> None:
    """The MANUAL/LLM channel (build_observation, §58.3.1) reuses the bot
    observation -- the stage state reaches the external pilot too."""
    from vnp_sim.ai.protocol import build_observation

    sim = _sim()
    ship = _designed_ship(sim, "M-35")
    packet = build_observation(sim, ship)
    blk = packet["ship"]
    assert blk["stage_families"] == [ION, NTP]
    assert len(blk["stage_books"]) == 2
