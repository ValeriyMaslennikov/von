"""Viewer genealogy (2026-12-06): the lineage registry is complete and honest.

The family tree must contain EVERY probe ever spawned or built (the living
AND the dead -- PLAN 4.8: death is terminal, and the tree is the run's
history), with parent links derivable from the build chain. View-only data:
nothing in the physics may read it (firewall I-1).
"""

from vnp_sim.units.my_bot import Bot
from vnp_sim.universe.sim import SimState


def _fresh_sim() -> SimState:
    sim = SimState.create(42)
    sim.spawn_bot_ship(Bot)
    return sim


def test_root_ship_has_empty_parent_and_is_alive() -> None:
    sim = _fresh_sim()
    lv = {r["id"]: r for r in sim.lineage_view()}
    assert "probe-01" in lv
    root = lv["probe-01"]
    assert root["parent"] == "" and root["gen"] == 1
    assert root["alive"] is True
    assert root["death_tick"] is None and root["death_cause"] is None


def test_child_links_parent_and_parent_lists_child() -> None:
    sim = _fresh_sim()
    parent = sim.ships["probe-01"]
    sim.spawn_ship(
        "probe-01-c1",
        parent.star_id,
        parent.planet_id,
        is_bot=True,
        gen=2,
        parent_id=parent.id,
    )
    lv = {r["id"]: r for r in sim.lineage_view()}
    assert lv["probe-01-c1"]["parent"] == "probe-01"
    assert lv["probe-01-c1"]["gen"] == 2
    assert "probe-01-c1" in lv["probe-01"]["children"]
    assert lv["probe-01"]["children"] == ["probe-01-c1"]


def test_death_is_recorded_and_ship_leaves_the_fleet() -> None:
    sim = _fresh_sim()
    ship = sim.ships["probe-01"]
    ship.bus_wear = 1.0
    sim._check_fleet_mortality()
    assert ship.id not in sim.ships  # terminal: the slot is free
    lv = {r["id"]: r for r in sim.lineage_view()}
    dead = lv["probe-01"]
    assert dead["alive"] is False
    assert dead["death_cause"] == "bus_wear_exhausted"
    assert dead["death_tick"] == sim.tick


def test_build_child_registers_birth_with_parent() -> None:
    sim = _fresh_sim()
    ship = sim.ships["probe-01"]
    ship.hold_kg = 360_000.0  # afford the child (seed dry 260 t x 1.25 = 325 t)
    ship.state = "ORBITING"
    ok = False
    for _ in range(12):  # honest NTP mutations: refused drafts redraw
        if sim.build_child("probe-01"):
            ok = True
            break
    assert ok
    lv = {r["id"]: r for r in sim.lineage_view()}
    child_id = "probe-01-c1"
    assert child_id in lv
    assert lv[child_id]["parent"] == "probe-01"
    assert lv[child_id]["gen"] == 2
    assert lv[child_id]["born_tick"] == sim.tick


def test_lineage_view_is_view_only_data() -> None:
    """The registry must not feed back into the physics (firewall I-1).

    Two identical sims; in one the registry is poisoned with garbage before
    the same build. The child's design and fuel must be BIT-identical: no
    pricing, RNG or flight path may read the tree.
    """
    sim_a = _fresh_sim()
    sim_b = _fresh_sim()
    sim_b.births["probe-01"]["gen"] = 999
    sim_b.births["probe-01"]["dry_kg"] = -1.0
    for sim in (sim_a, sim_b):
        ship = sim.ships["probe-01"]
        ship.hold_kg = 360_000.0  # afford the child (seed dry 260 t x 1.25 = 325 t)
        ship.state = "ORBITING"
        ok = False
        for _ in range(12):  # honest NTP mutations: refused drafts redraw
            if sim.build_child("probe-01"):
                ok = True
                break
        assert ok
        child = sim.ships["probe-01-c1"]
        assert child.genome.as_dict() == sim_a.ships["probe-01-c1"].genome.as_dict()
        assert child.fuel_kg == sim_a.ships["probe-01-c1"].fuel_kg
        assert child.dry_kg == sim_a.ships["probe-01-c1"].dry_kg
