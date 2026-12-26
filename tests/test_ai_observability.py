"""N25 (TZ-AI-MULTIAGENT section 6): the honest leftovers of the night-24
lab run -- the three observability gaps, closed.

Gap 3 -- nothing_to_refine was AMBIGUOUS: with ore in the hold a pilot
could not tell "the p-smelter is cooking a time batch, come back later"
(rate x elapsed) from "there is genuinely nothing to refine". The AI
observation now carries the `isru` block -- the batch state the kernel's
refine_propellant actually prices by. Pinned: the published ready number
is EXACTLY what the smelter converts on the same tick, the block exists
ONLY where the smelter can legally run (Э3: conditional fields), and the
rate honestly follows the panel health.

Gap 4 -- can_ascend quoted the WORST case (a full hold) while the kernel's
recall() burns the ACTUAL stack: a stranded-looking pilot could not tell
"shed mass / fly light" from "stuck forever". The world card now publishes
BOTH honest numbers; the partial ticket is pinned against the kernel's
own climb (recall with no extra load spends exactly what was published).

Gap 5 -- the lab file-bridge wrote observations sequentially, so an
external brain could read a STALE package. Every lab package now carries
lab_cycle; a brain echoing a mismatched cycle is held course, never
executed; a missing echo (the pre-N25 format) still executes.
"""

from __future__ import annotations

import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")

import multi_agent_lab as lab

from vnp_sim.ai.protocol import build_observation
from vnp_sim.core.si import DECIDE_EVERY_TICKS
from vnp_sim.engineering.production import (
    PROP_SYNTH_J_PER_KG,
    chain_budget_kg,
)
from vnp_sim.universe.propulsion import (
    surface_burn_ticket,
    surface_burn_ticket_ignition,
)
from vnp_sim.universe.sim import (
    SimState,
    low_orbit_speed_ms,
    surface_gravity_ms2,
)


@pytest.fixture()
def sim() -> SimState:
    s = SimState.create(seed=42)
    s.spawn_ship("P-1", "sol", "sol-p1", is_bot=False)
    return s


# ---------------- gap 3: the p-smelter time batch (isru block) -------------


def _window_budget(sim: SimState, ship) -> float:
    """The kernel's own open-window propellant batch (V-13, 2026-12-28):
    chain_budget_kg at the sourced PROP_SYNTH_J_PER_KG over the LOCAL
    flux -- the exact expression refine/refine_propellant and the isru
    observation both use."""
    return chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship)
    )


def test_isru_block_is_conditional_and_honest_at_birth(sim: SimState) -> None:
    obs = build_observation(sim, sim.ships["P-1"])
    isru = obs["isru"]
    # V-13 window semantics (2026-12-28): the ready batch is the OPEN BUS
    # WINDOW at the sourced 216 MJ/kg. A fresh ship never worked the chain,
    # so the window carries the same idle-accumulation head start every
    # chain action gets (one decision period of the idle flight).
    ship = sim.ships["P-1"]
    ready_expect = max(
        0.0,
        min(
            ship.fuel_cap_kg - ship.fuel_kg, ship.hold_kg, _window_budget(sim, ship)
        ),
    )
    assert isru["refine_ready_kg"] == pytest.approx(ready_expect, abs=1e-3)
    assert isru["batch_started_tick"] is None  # the chain never stamped
    # the rate is the window budget's per-tick share at THIS station's
    # flux (flux-dependent now -- the old flat 0.25 kg/tick implied an
    # unledgered ~20 kWh/kg everywhere)
    assert isru["rate_kg_per_tick"] == pytest.approx(
        _window_budget(sim, ship) / DECIDE_EVERY_TICKS, abs=1e-6
    )
    # N31-C (C4-1): the pace divides by the window's OWN length, not a
    # hardcoded 60 -- at the auto-pilot's 3600-tick cadence the old
    # expression overstated the pace 60x (the audit probe: elapsed=3600
    # published 270.31 kg/tick against the honest 4.505).
    sim.tick += 3600  # open a REAL window: chain_tick >= 0, elapsed 3600
    ship.chain_tick = sim.tick - 3600
    obs2 = build_observation(sim, ship)
    budget2 = chain_budget_kg(
        ship, sim.tick, PROP_SYNTH_J_PER_KG, sim._chain_flux(ship)
    )
    assert obs2["isru"]["rate_kg_per_tick"] == pytest.approx(
        budget2 / 3600.0, abs=1e-6
    )
    ship.chain_tick = -1  # restore the fixture for the suites below
    sim.tick -= 3600
    # Э3: the block exists ONLY where the smelter can legally run
    sim.ships["P-1"].state = "TRANSIT"
    assert "isru" not in build_observation(sim, sim.ships["P-1"])


def test_isru_ready_is_exactly_what_the_smelter_converts(sim: SimState) -> None:
    ship = sim.ships["P-1"]
    ship.hold_kg = 500.0
    ship.set_tanks(0.0)
    # V-13: the first call HARVESTS the open window (the idle-flight head
    # start) -- the observation published exactly this batch.
    obs = build_observation(sim, ship)
    ready = obs["isru"]["refine_ready_kg"]
    assert ready > 0.0
    fuel_before = ship.fuel_kg
    assert sim.refine_propellant(ship.id)
    # THE honesty pin: the published number is the kernel's own conversion
    assert ship.fuel_kg - fuel_before == pytest.approx(ready, abs=1e-3)
    # the window is spent now: the same-tick observation says wait
    obs2 = build_observation(sim, ship)
    assert obs2["isru"]["refine_ready_kg"] == 0.0
    assert obs2["isru"]["batch_started_tick"] == sim.tick
    assert ship.chain_tick == sim.tick  # the kernel stamped the window
    sim.step(1440)  # a sol of idle accumulation re-opens the window
    obs3 = build_observation(sim, ship)
    assert obs3["isru"]["refine_ready_kg"] > 0.0
    assert sim.refine_propellant(ship.id)  # and the re-opened batch converts
    assert ship.fuel_kg > fuel_before + ready


def test_nothing_to_refine_is_disambiguable_now(sim: SimState) -> None:
    ship = sim.ships["P-1"]
    # the "wait" case (V-13): ore aboard, the WINDOW just spent by the
    # chain/synth work -- NOT "no ore"
    ship.hold_kg = 300.0
    ship.chain_tick = sim.tick
    obs = build_observation(sim, ship)
    assert obs["ship"]["hold_kg"] > 0.0
    assert obs["isru"]["refine_ready_kg"] == 0.0
    assert obs["isru"]["batch_started_tick"] == sim.tick
    # the "mine/load" case: the hold is the honest empty one
    ship.hold_kg = 0.0
    obs2 = build_observation(sim, ship)
    assert obs2["ship"]["hold_kg"] == 0.0
    assert obs2["isru"]["refine_ready_kg"] == 0.0
    # both cases read identically WITHOUT the isru block -- the gap itself


def test_isru_rate_follows_panel_health_to_zero(sim: SimState) -> None:
    ship = sim.ships["P-1"]
    full = build_observation(sim, ship)["isru"]["rate_kg_per_tick"]
    ship.panel_health = 0.5
    half = build_observation(sim, ship)["isru"]["rate_kg_per_tick"]
    # the farm term halves with health (the kernel's own chain_power --
    # the reference ship carries no reactor, so the relation is exact)
    assert half == pytest.approx(0.5 * full, abs=1e-6)  # the published rate rounds to 6dp
    # dead panels: the smelter is dead and the observation says so
    # (health is the test's scenario input; no step afterwards -- the
    # degradation model would recompute it)
    sim.step(10)
    ship.panel_health = 0.0
    ship.chain_tick = 0
    obs2 = build_observation(sim, ship)
    assert obs2["isru"]["batch_started_tick"] == 0  # a long-open window...
    assert obs2["isru"]["rate_kg_per_tick"] == 0.0
    assert obs2["isru"]["refine_ready_kg"] == 0.0


# ---------------- gap 4: both honest ascent tickets ----------------------


def test_world_card_publishes_both_ascent_tickets(sim: SimState) -> None:
    ship = sim.ships["P-1"]
    ship.state = "LANDED"
    obs = sim._bot_observation(ship)
    card = obs["ship"]
    worst = card["ascent_fuel_kg"]
    partial = card["ascent_fuel_partial_kg"]
    assert worst is not None and partial is not None
    # N52 (V-19, dated re-derivation): the two fields answer the two
    # books' questions. worst = the FULL-BAY LOAD corner (the threshold:
    # can this craft ever lift a full bay -- the corner lemma keeps the
    # load form); partial = the FLY quote of the CURRENT stack (the
    # recall gate's own charge -- the tank rides). The pre-V-19 invariant
    # partial <= worst died with the load-form partial: at a LOADED tank
    # the riding mass makes the NOW climb DEARER than the full-bay
    # corner (measured on this very scene: 307,966.2 vs 292,061.3).
    assert partial > worst, (
        "the loaded tank rides the NOW climb -- dearer than the full-bay "
        "corner (the dated V-19 inversion)"
    )
    # each field is its own book's mirror, argument-for-argument
    planet = sim._ship_planet(ship)
    v_orb = low_orbit_speed_ms(planet)
    g_ms2 = surface_gravity_ms2(planet)
    ue_sur, thrust_sur, stages_sur = ship.surface_burn_params()
    corner = surface_burn_ticket(
        ship.dry_kg + ship.hold_cap_kg, v_orb, thrust_sur, g_ms2, ue_sur,
        stages_sur, phase="ascent",
    )
    assert corner is not None, "scene guard: the full-bay corner exists"
    assert worst == pytest.approx(
        corner[1] * (1.0 + ship.tank_leak_frac), abs=0.5
    )
    fly = surface_burn_ticket_ignition(
        ship.dry_kg + ship.hold_kg + ship.fuel_kg, v_orb, thrust_sur,
        g_ms2, ue_sur, stages_sur, phase="ascent",
    )
    assert fly is not None, "scene guard: the fly climb admits the stack"
    assert partial == pytest.approx(
        fly[1] * (1.0 + ship.tank_leak_frac), abs=0.5
    )
    # the readable deadlock: the LEAN-tank zone (the (g) under-corner
    # region -- the fly quote below the full-bay corner): a tank above
    # its own fly quote but under the corner can fly light, not full
    lean = worst * 0.5
    ship.set_tanks(lean)
    card2 = sim._bot_observation(ship)["ship"]
    assert card2["ascent_fuel_partial_kg"] is not None
    assert card2["ascent_fuel_partial_kg"] < lean < worst, (
        "scene guard: the lean tank sits between its fly quote and the corner"
    )
    assert card2["can_ascend"] is False
    assert card2["can_ascend_partial"] is True
    # and the honest both-false: not enough even light
    ship.set_tanks(card2["ascent_fuel_partial_kg"] / 2.0)
    card3 = sim._bot_observation(ship)["ship"]
    assert card3["can_ascend"] is False
    assert card3["can_ascend_partial"] is False


def test_partial_ticket_is_the_kernels_own_climb_price(sim: SimState) -> None:
    ship = sim.ships["P-1"]
    ship.state = "LANDED"
    ship.hold_kg = 0.0
    partial = sim._bot_observation(ship)["ship"]["ascent_fuel_partial_kg"]
    fuel_before = ship.fuel_kg
    assert sim.recall(ship.id, 0.0)  # the light climb: no extra load
    assert fuel_before - ship.fuel_kg == pytest.approx(partial, abs=0.05)
    assert ship.state == "ORBITING"


def test_partial_ticket_absent_in_transit_like_the_neighbors(
    sim: SimState,
) -> None:
    ship = sim.ships["P-1"]
    ship.state = "TRANSIT"
    card = sim._bot_observation(ship)["ship"]
    # the same convention as the pre-existing ticket fields: null in flight
    assert card["landing_fuel_kg"] is None
    assert card["ascent_fuel_kg"] is None
    assert card["ascent_fuel_partial_kg"] is None
    assert card["can_ascend_partial"] is None


# ---------------- gap 5: the bridge cycle number (lab_cycle) --------------


def test_lab_cycle_is_stamped_into_the_written_package(
    monkeypatch, tmp_path
) -> None:
    # the module global the bridge reads at call time -- patched, not leaked
    monkeypatch.setattr(lab, "LAB_DIR", tmp_path)
    brain = lab.FileBrain("P-1", tmp_path / "P-1" / "prompt.txt")
    obs = {"ship": {"id": "P-1"}, "clock": {"tick": 0}}
    lab.stamp_cycle(obs, 3)
    brain.write_observation(obs)
    written = json.loads(
        (tmp_path / "P-1" / "observation.json").read_text(encoding="utf-8")
    )
    assert written["lab_cycle"] == 3


def test_stale_echo_is_refused_fresh_and_legacy_execute() -> None:
    env = {"protocol": 1, "ship_id": "P-1", "thoughts": [], "action": None}
    # the pre-N25 format (no echo) still executes: additive protocol
    assert lab.stale_decision(dict(env), 5) is False
    # a fresh echo executes
    assert lab.stale_decision(dict(env, lab_cycle=5), 5) is False
    # a lagging brain answers the PREVIOUS package: held, not executed
    assert lab.stale_decision(dict(env, lab_cycle=4), 5) is True
    # a malformed echo cannot be proven fresh: stale
    assert lab.stale_decision(dict(env, lab_cycle="soon"), 5) is True
    assert lab.stale_decision(dict(env, lab_cycle=None), 5) is False


def _run_smoke_lab(monkeypatch, tmp_path, ships: int, cycles: int) -> dict:
    monkeypatch.setattr(sys, "argv", [
        "multi_agent_lab.py", "smoke",
        "--ships", str(ships), "--cycles", str(cycles), "--stride", "1440",
    ])
    monkeypatch.setattr(lab, "LAB_DIR", tmp_path)
    lab.main()
    return json.loads(
        (tmp_path / "report.json").read_text(encoding="utf-8")
    )


def test_smoke_lab_numbers_cycles_and_holds_a_stale_answer(
    monkeypatch, tmp_path
) -> None:
    report = _run_smoke_lab(monkeypatch, tmp_path, ships=2, cycles=3)
    # every logged decision carries the lab cycle it was made in
    assert [d["cycle"] for d in report["decisions"]] == [1, 1, 2, 2, 3, 3]
    assert report["stale_decisions"] == 0
    # a lagging brain: every answer echoes the PREVIOUS cycle's package
    orig_env = lab.ScriptedSmokeBrain._env

    def lagging_env(self, atype, **args):
        env = orig_env(self, atype, **args)
        if env.get("lab_cycle") is not None:
            env["lab_cycle"] = int(env["lab_cycle"]) - 1
        return env

    monkeypatch.setattr(lab.ScriptedSmokeBrain, "_env", lagging_env)
    report2 = _run_smoke_lab(monkeypatch, tmp_path, ships=2, cycles=2)
    assert report2["stale_decisions"] == 4  # 2 ships x 2 cycles, all stale
    assert report2["executed"] == 0  # nothing stale was ever executed


def test_legal_null_action_never_reaches_the_dispatcher(
    monkeypatch, tmp_path, sim: SimState
) -> None:
    """Found while wiring lab_cycle: the protocol's legal hold-course marker
    (action=null, §58.3.2) used to be dispatched -- a fake BOT_ERROR "bad
    action" landed in the kernel's event ledger. The gateway guards with
    `if action:`; the lab does the same now."""
    report = _run_smoke_lab(monkeypatch, tmp_path, ships=1, cycles=1)
    assert report["executed"] == 0  # the smoke brain holds course in orbit
    assert all(d["action"] is None for d in report["decisions"])
