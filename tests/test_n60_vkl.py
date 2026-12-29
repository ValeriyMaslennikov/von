"""N60-B (canon §29) pins: the VKL mechanism for the H2 axis -- the derived
verification statuses, the P5-T04 policy switch (all / verified_only /
all_with_mutation), the gated observation memory block, the runtime scar
mirror and the bot's consultation of the inherited ledger.

The H1-pilot lesson applied BEFORE the campaign: the RULE bot was policy-
blind to the inherited memory (the ledger transferred as data, no decision
ever read it) -- the H2 axis would have been inert by construction. This
machinery is the registered engineering prerequisite (canon §26.4), gated
so every closed-gate path stays byte-identical.
"""

from __future__ import annotations

import pytest

import vnp_sim.ai as ai_mod
from vnp_sim.ai import memory as mem
from vnp_sim.universe.bots import load_bot_class
from vnp_sim.universe.sim import SimState


class _Ship:
    """The minimal ship facade for the pure-memory unit tests."""

    def __init__(self, sid="probe-01", gen=1):
        self.id = sid
        self.gen = gen
        self.ai_memory = mem.empty_memory()
        self.state = "ORBITING"
        self.planet_id = "sol-ceres"
        self.fuel_kg = 100_000.0
        self.fuel_cap_kg = 400_000.0


class _Rng:
    """A deterministic rng facade (the FORGET_PROB draws are the fixture)."""

    def __init__(self, draws):
        self._draws = list(draws)

    def random(self):
        return self._draws.pop(0) if self._draws else 0.5

    def uniform(self, a, b):
        return a + (b - a) * self.random()


def _parent_ledger():
    p = _Ship("probe-01", gen=2)
    m = p.ai_memory
    m["visited"] = ["sol-earth", "sol-ceres"]
    m["refusals"] = {"cell_depleted": 3.0, "not_enough_fuel": 1.0}
    m["notes"] = ["n1", "n2"]
    m["role"] = "explorer"
    m["experiments"] = [
        {"tick": 1, "design": {"engine": "nuclear-thermal"}, "verdict": None},
        {"tick": 2, "design": {"engine": "chemical"}, "verdict": "design_invalid:twr"},
    ]
    m["world_scars"] = {
        "dead_wells": ["sol-venus"],
        "refused_at": {"sol-ceres": {"cell_depleted": 2.0}},
    }
    return p


# --- §29.1: the derived statuses and the K(g) composition ---------------------


def test_vkl_status_is_a_pure_classifier() -> None:
    assert mem.vkl_status("experiments", {"verdict": None}) == "verified"
    assert mem.vkl_status(
        "experiments", {"verdict": "design_invalid:twr"}
    ) == "refuted"
    assert mem.vkl_status("refusals") == "verified"
    assert mem.vkl_status("world_scars") == "verified"
    assert mem.vkl_status("visited") == "observed"
    assert mem.vkl_status("notes") == "unverified"
    assert mem.vkl_status("role") == "unverified"
    assert mem.vkl_status("dead_wells") == "unverified"


def test_vkl_composition_counts_the_parent_ledger() -> None:
    comp = mem.vkl_composition(_parent_ledger().ai_memory)
    # verified: 2 refusals + 1 refused_at row + 1 accepted experiment
    assert comp["verified"] == 4
    assert comp["refuted"] == 1
    assert comp["observed"] == 2
    # unverified: 2 notes + 1 role + 1 dead well
    assert comp["unverified"] == 4


# --- §29.2: the P5-T04 policy switch -------------------------------------------


def test_policy_all_transfers_everything_without_mutation(monkeypatch) -> None:
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all")
    parent = _parent_ledger()
    child = _Ship("probe-01-c1", gen=3)
    event = mem.inherit_vkl(parent, child, rng=_Rng([0.0]))
    m = child.ai_memory
    assert m["visited"] == ["sol-earth", "sol-ceres"]
    assert m["refusals"] == {"cell_depleted": 3.0, "not_enough_fuel": 1.0}
    assert m["notes"] == ["n1", "n2"]
    assert m["role"] == "explorer"  # no mutation under `all`
    assert m["world_scars"]["dead_wells"] == ["sol-venus"]
    assert m["world_scars"]["refused_at"] == {"sol-ceres": {"cell_depleted": 2.0}}
    assert event["policy"] == "all"
    assert event["kinds"]["dead_wells"] == 1
    assert "role_mutated" not in event["kinds"]


def test_policy_verified_only_drops_the_unverified_kinds(monkeypatch) -> None:
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "verified_only")
    parent = _parent_ledger()
    child = _Ship("probe-01-c1", gen=3)
    event = mem.inherit_vkl(parent, child, rng=_Rng([]))
    m = child.ai_memory
    assert m["visited"] == ["sol-earth", "sol-ceres"]  # observed transfers
    assert m["refusals"]  # the world verdicts transfer
    assert m["experiments"]  # the engineering knowledge transfers
    assert m["world_scars"]["refused_at"] == {"sol-ceres": {"cell_depleted": 2.0}}
    assert "notes" not in m or m.get("notes") == []
    assert not m.get("role")
    assert m["world_scars"].get("dead_wells") in (None, [])
    assert event["kinds"]["dropped_unverified"] == 1


def test_policy_all_with_mutation_mutates_the_unverified_subset(monkeypatch) -> None:
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all_with_mutation")
    parent = _parent_ledger()
    child = _Ship("probe-01-c1", gen=3)
    # first draw: the role mutation (>= ROLE_INHERIT_PROB -> mutates);
    # second: the dead-well forget draw (< FORGET_PROB -> forgotten)
    r = mem.ROLE_INHERIT_PROB
    event = mem.inherit_vkl(
        parent, child, rng=_Rng([r, 0.0])
    )
    m = child.ai_memory
    assert m["role"] != "explorer"  # mutated away from the parent's role
    assert m["world_scars"].get("dead_wells") == []
    assert event["kinds"]["dead_wells_forgotten"] == 1
    # the verified subset rides intact
    assert m["refusals"] == {"cell_depleted": 3.0, "not_enough_fuel": 1.0}
    assert m["world_scars"]["refused_at"] == {"sol-ceres": {"cell_depleted": 2.0}}


def test_policy_all_with_mutation_can_also_keep_the_unverified_subset(monkeypatch) -> None:
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all_with_mutation")
    parent = _parent_ledger()
    child = _Ship("probe-01-c1", gen=3)
    # draws that keep everything: role stays (draw < ROLE_INHERIT_PROB),
    # the dead well survives (draw >= FORGET_PROB)
    mem.inherit_vkl(parent, child, rng=_Rng([0.0, 1.0]))
    m = child.ai_memory
    assert m["role"] == "explorer"
    assert m["world_scars"]["dead_wells"] == ["sol-venus"]


# --- §29.1: the runtime scar mirror --------------------------------------------


def test_mirror_world_scars_binds_durable_refusons_to_worlds() -> None:
    ship = _Ship()
    bot = type("B", (), {"dead_wells": {"sol-venus"}})()
    mem.mirror_world_scars(ship, bot, "cell_depleted")
    mem.mirror_world_scars(ship, bot, "not_enough_fuel")  # a tank state: no scar
    scars = ship.ai_memory["world_scars"]
    assert scars["dead_wells"] == ["sol-venus"]
    assert scars["refused_at"] == {"sol-ceres": {"cell_depleted": 1.0}}


# --- §29.3/§29.4: the observation block and the bot consultation ---------------


@pytest.fixture()
def vkl_env(monkeypatch):
    # the REAL universe (the catalog flag is read PER CALL -- the
    # test_universe_real.py precedent; the battery default is legacy and
    # the birth pin's numbers are measured on sol-earth)
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)
    monkeypatch.setattr(ai_mod, "AI_RUNTIME", True)
    monkeypatch.setattr(ai_mod, "VKL", True)
    monkeypatch.setattr(ai_mod, "INHERIT_POLICY", "all")


def test_observation_publishes_the_memory_block_only_under_gates(
    vkl_env, monkeypatch
) -> None:
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    ship = sim.spawn_bot_ship(Bot)
    obs = sim._bot_observation(ship)
    # GEO-5 (night 63): the premise changed honestly -- the ship's
    # knowledge map is BORN with the ship (the spawn surveys the home
    # world and records the first-pass belief), so the memory block IS
    # live at spawn -- carrying exactly the geological record and
    # nothing else (no invented visited/notes/role).
    assert "memory" in obs
    assert obs["memory"]["geo_worlds"]
    assert ship.planet_id in obs["memory"]["geo_worlds"]
    # Nothing else is invented: the spawn wrote only the geological record.
    assert obs["memory"]["visited"] == []
    assert obs["memory"]["notes"] == []
    assert obs["memory"].get("role") is None
    ship.ai_memory = _parent_ledger().ai_memory
    ship.ai_memory.setdefault("geo_worlds", {})[ship.planet_id] = {
        "rich": 1.0,
        "tick": 0,
    }
    obs = sim._bot_observation(ship)
    assert obs["memory"]["visited"] == ["sol-earth", "sol-ceres"]
    assert obs["memory"]["world_scars"]["dead_wells"] == ["sol-venus"]
    # gates closed -> the key is gone (every legacy path byte-identical)
    monkeypatch.setattr(ai_mod, "VKL", False)
    obs = sim._bot_observation(ship)
    assert "memory" not in obs


def test_bot_consults_the_inherited_ledger_once(vkl_env) -> None:
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    ship = sim.spawn_bot_ship(Bot)
    ship.ai_memory = _parent_ledger().ai_memory
    bot = ship.bot
    obs = sim._bot_observation(ship)
    o = bot._norm(obs)
    assert "memory" in o or isinstance(o.get("memory"), dict)
    bot.decide(obs)
    assert bot.vkl_seeded is True
    # (1) the durable scar seeded bad_targets at the EXISTING skip threshold
    assert bot.bad_targets.get("sol-ceres") == 2
    # (2) the lineage's dead well seeded the navigation prior
    assert "sol-venus" in bot.dead_wells
    # (3) the observed worlds seeded the tour prior
    assert "sol-earth" in bot.visited and "sol-ceres" in bot.visited
    assert bot.vkl_consulted == {"scars": 1, "wells": 1}
    # the consultation is ONCE: a second poll does not re-seed
    ship.fuel_kg = max(0.0, ship.fuel_kg - 1_000.0)  # the state moves on
    bot.decide(sim._bot_observation(ship))
    assert bot.vkl_consulted == {"scars": 1, "wells": 1}


# --- §29.6: the closed gate keeps every existing path byte-identical ------------


def test_gate_closed_inheritance_is_the_legacy_slice2_call(monkeypatch) -> None:
    monkeypatch.setattr(ai_mod, "VKL", False)
    parent = _parent_ledger()
    child = _Ship("probe-01-c1", gen=3)
    before = dict(parent.ai_memory)
    mem.inherit_memory(parent, child, rng=_Rng([0.5] * 24))
    # the legacy path never touches world_scars/experiments (slice-2 shape)
    assert "world_scars" not in child.ai_memory
    assert "experiments" not in child.ai_memory
    assert parent.ai_memory == before


# --- §29.2: the build_child wiring (the real birth logs the event) --------------


def test_a_real_birth_logs_the_vkl_event(vkl_env) -> None:
    """The integration pin: a live photocopy birth under the gates writes
    the structured inheritance event into sim.vkl_log (the K(g) source)
    and the child's ledger carries the parent's transferred kinds. The
    parent's ledger is the test FIXTURE (white-boxed like the mobilization
    tests' depot): the wiring under test is economy.build_child ->
    inherit_vkl -> vkl_log, whatever filled the ledger. The build runs at
    tick 0 -- the photocopy's 20 km/s class floor is ephemeris-fragile
    (the N56-registered floor-margin class: the same call at tick 70
    refuses delta_v_short from the window drift alone)."""
    Bot = load_bot_class()
    sim = SimState.create(seed=42)
    ship = sim.spawn_bot_ship(Bot)
    ship.set_tanks(ship.fuel_cap_kg)
    ship.ai_memory = _parent_ledger().ai_memory  # the fixture ledger
    ship.hold_kg = 300_000.0  # the measured viable endowment class
    # EVO-V1: every attempt draws a FRESH mutation (build_attempts -- a
    # refused blueprint must not lock the parent onto the same dead
    # draw); the live bot redraws the same way, the test replays the
    # lottery until a viable blueprint lands (measured: attempt 3).
    built = False
    for _ in range(12):
        built = sim.build_child(ship.id)
        sim.drain_events()
        if built:
            break
        ship.hold_kg = 300_000.0  # the failed attempt may spend mass
    assert built is True
    log = getattr(sim, "vkl_log", None)
    assert isinstance(log, list) and len(log) == 1
    event = log[0]
    assert event["policy"] == "all"
    assert event["parent"] == ship.id
    assert event["gen"] == 2
    assert event["kinds"]["visited"] == 2
    assert event["kinds"]["refusals"] == 2
    assert event["kinds"]["experiments"] == 2
    assert event["kinds"]["dead_wells"] == 1
    child = next(s for s in sim.ships.values() if s.gen == 2)
    # the transferred kinds reached the child's ledger (and the child's
    # observation publishes them -- the consultation input)
    assert child.ai_memory["visited"] == ["sol-earth", "sol-ceres"]
    assert child.ai_memory["world_scars"]["dead_wells"] == ["sol-venus"]
    obs = sim._bot_observation(child)
    assert obs["memory"]["world_scars"]["dead_wells"] == ["sol-venus"]
