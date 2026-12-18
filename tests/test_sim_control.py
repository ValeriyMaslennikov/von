"""N26-C (TZ-SIM-MENU): the sim-control plane tests -- restart with
universe parameters and PARALLEL runs.

The accepted decision: one sim = ONE PROCESS. Parallelism is honest because
no kernel state is ever shared -- the control plane (the gateway the client
is connected to) spawns child gateway processes and keeps their registry.

Pinned here:

1. the protocol: Command carries the optional universe parameters
   (galaxy_seed/galaxy_stars) with None defaults, frozen like every model;
2. the universe rebuild: an explicit galaxy_seed really rebuilds the star
   field per the parameter (a different seed -> a different field; the same
   seed -> a byte-identical field), 0 = the honest OFF default;
3. honesty of the parameter path: os.environ is READ (the CLI env path
   stays) but NEVER MUTATED by a command (env before == env after);
4. the REST control plane: POST /api/sims spawns (MOCKED -- no real child
   process ever starts in the automated suite) on a free port with the
   honest argv/env, waits for the (MOCKED) health probe, registers the
   child; GET /api/sims publishes the session's own parameters and the
   registry with the lazy alive flag; dead children are purged;
5. failures are honest: no free port / a child that never answers -> 503
   with the reason, registry stays clean.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

from vnp_sim.gateway import server
from vnp_sim.gateway.server import SimSession, create_app
from vnp_sim.protocol import Command, SimSpawnRequest

# Russian fixture docstrings ride here on purpose (the menu speaks Russian).


@pytest.fixture()
def real_env(monkeypatch):
    """Clear the battery's legacy default: these sims see the REAL universe
    (the seeded galaxy mode lives on the real-generation path, N24)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)
    monkeypatch.delenv("VON_GALAXY_SEED", raising=False)
    monkeypatch.delenv("VON_GALAXY_STARS", raising=False)


# ---------------- 1. the protocol ----------------


def test_command_universe_fields_default_to_none() -> None:
    cmd = Command.model_validate({"type": "restart"})
    assert cmd.seed is None
    assert cmd.galaxy_seed is None
    assert cmd.galaxy_stars is None


def test_command_accepts_universe_params() -> None:
    cmd = Command.model_validate(
        {"type": "restart", "seed": 7, "galaxy_seed": 55, "galaxy_stars": 24}
    )
    assert cmd.seed == 7
    assert cmd.galaxy_seed == 55
    assert cmd.galaxy_stars == 24


def test_command_stays_frozen() -> None:
    from pydantic import ValidationError

    cmd = Command.model_validate({"type": "restart", "galaxy_seed": 1})
    with pytest.raises(ValidationError):
        cmd.galaxy_seed = 2  # type: ignore[misc]


def test_sim_spawn_request_defaults_and_fields() -> None:
    empty = SimSpawnRequest.model_validate({})
    assert empty.seed is None
    assert empty.galaxy_seed is None
    assert empty.galaxy_stars is None
    assert empty.bots is None
    assert empty.tps is None
    full = SimSpawnRequest.model_validate(
        {"seed": 1, "galaxy_seed": 2, "galaxy_stars": 3, "bots": 4, "tps": 5.0}
    )
    assert (full.seed, full.galaxy_seed, full.galaxy_stars, full.bots) == (1, 2, 3, 4)
    assert full.tps == 5.0


# ---------------- 2. the universe rebuild by parameters ----------------


def test_build_universe_explicit_params_override_env(real_env, monkeypatch) -> None:
    """The explicit parameter wins over VON_GALAXY_SEED, and the process env
    is only READ -- never mutated (env before == env after)."""
    from vnp_sim.universe.catalog import build_universe

    monkeypatch.setenv("VON_GALAXY_SEED", "111")
    monkeypatch.setenv("VON_GALAXY_STARS", "12")
    env_before = dict(os.environ)
    stars, _planets = build_universe(42, galaxy_seed=55, galaxy_stars=6)
    assert dict(os.environ) == env_before, "build_universe mutated the env"
    ids = set(stars)
    assert "sol" in ids
    assert sum(1 for i in ids if i.startswith("gs-")) == 6
    # the field belongs to seed 55, NOT to the env's 111
    again, _ = build_universe(42, galaxy_seed=55, galaxy_stars=6)
    assert set(again) == ids


def test_build_universe_env_path_unchanged(real_env, monkeypatch) -> None:
    """galaxy_seed=None keeps the historical env path exactly as it was."""
    from vnp_sim.universe.catalog import build_universe

    monkeypatch.setenv("VON_GALAXY_SEED", "111")
    monkeypatch.setenv("VON_GALAXY_STARS", "9")
    stars, _ = build_universe(42)
    assert sum(1 for i in stars if i.startswith("gs-")) == 9
    env_stars, _ = build_universe(42, galaxy_seed=None)
    assert set(env_stars) == set(stars)


def test_session_restart_rebuilds_by_parameters(real_env, tmp_path) -> None:
    """restart(galaxy_seed=...) really rebuilds the universe per the new
    parameters: a different seed -> a different star set; the same seed ->
    the identical field (the kernel is deterministic); a plain restart
    keeps the current mode; 0 = the honest OFF default."""
    s = SimSession(
        seed=42, tps=10.0, bots=0, bot_module="vnp_sim.units.my_bot",
        runs_root=tmp_path, galaxy_seed=55, galaxy_stars=6,
    )
    assert s.galaxy_seed == 55 and s.galaxy_stars == 6
    first = {i: (x.name, x.mass_solar, x.distance_ly) for i, x in s.sim.stars.items()}
    assert sum(1 for i in first if i.startswith("gs-")) == 6

    s.restart(galaxy_seed=77, galaxy_stars=6)
    second = {i: (x.name, x.mass_solar, x.distance_ly) for i, x in s.sim.stars.items()}
    # gs- ids are POSITIONAL (gs-001..gs-006) -- the FIELD differs by content:
    # masses/positions are new draws of the other seed.
    assert second != first, "a different galaxy_seed must rebuild the field"

    s.restart(galaxy_seed=55, galaxy_stars=6)
    again = {i: (x.name, x.mass_solar, x.distance_ly) for i, x in s.sim.stars.items()}
    assert again == first, "the same galaxy_seed must be deterministic"

    # a plain restart (no galaxy fields) keeps the session's own mode
    s.restart()
    assert s.galaxy_seed == 55
    assert sum(1 for i in s.sim.stars if i.startswith("gs-")) == 6

    # 0 = the honest OFF default: the real neighborhood, no gs- stars
    s.restart(galaxy_seed=0)
    assert s.galaxy_seed is None
    assert not any(i.startswith("gs-") for i in s.sim.stars)
    assert "sol" in s.sim.stars


def test_restart_does_not_mutate_env(real_env, tmp_path) -> None:
    s = SimSession(
        seed=1, tps=10.0, bots=0, bot_module="vnp_sim.units.my_bot",
        runs_root=tmp_path,
    )
    env_before = dict(os.environ)
    s.restart(seed=9, galaxy_seed=4, galaxy_stars=250)
    assert dict(os.environ) == env_before, "restart mutated the env"
    assert s.galaxy_seed == 4
    assert s.galaxy_stars == 200  # the honest 4..200 clamp, as galaxy.py


def test_galaxy_params_visible_on_session(real_env, tmp_path) -> None:
    """The resolved mode is what /api/sims publishes (N26-C)."""
    s = SimSession(
        seed=3, tps=10.0, bots=0, bot_module="vnp_sim.units.my_bot",
        runs_root=tmp_path, galaxy_seed=8, galaxy_stars=17,
    )
    assert (s.galaxy_seed, s.galaxy_stars) == (8, 17)
    off = SimSession(
        seed=3, tps=10.0, bots=0, bot_module="vnp_sim.units.my_bot",
        runs_root=tmp_path, galaxy_seed=0,
    )
    assert off.galaxy_seed is None


# ---------------- 3. the WS restart command end to end ----------------


def test_ws_restart_command_rebuilds_by_parameters(real_env, tmp_path) -> None:
    """The full wire: restart with universe params -> the broadcast
    universe_info describes the NEW field (no real child process here --
    this is the SAME session rebuilt in place)."""
    from tests.test_gateway import FakeSocket, _run

    app = create_app(
        seed=42, tps=50.0, bots=0, runs_root=tmp_path, port=8765
    )

    async def _flow(app):
        sock = FakeSocket(app)
        await sock.connect()
        before = await sock.wait_for(lambda m: m["type"] == "universe_info")
        assert not any(str(s["id"]).startswith("gs-") for s in before["stars"])
        sock.send_frame(
            {"type": "restart", "seed": 42, "galaxy_seed": 55, "galaxy_stars": 6}
        )

        def _rebuilt(m) -> bool:
            return m["type"] == "universe_info" and len(m["stars"]) == 7

        after = await sock.wait_for(_rebuilt)
        assert sum(1 for s in after["stars"] if str(s["id"]).startswith("gs-")) == 6
        await sock.close()

    _run(app, _flow)


# ---------------- 4. the REST control plane (MOCKED children) ----------------


class _FakePopen:
    """The mocked child process: records argv/env, never execs anything."""

    instances: ClassVar[list[_FakePopen]] = []

    def __init__(self, argv, *, exit_after_start: bool = False, **kw) -> None:
        self.argv = [str(a) for a in argv]
        self.env = dict(kw.get("env") or {})
        self.cwd = str(kw.get("cwd") or "")
        self.pid = 61000 + len(_FakePopen.instances)
        self._dead = exit_after_start
        self.returncode = 1 if exit_after_start else None
        self.terminated = False
        _FakePopen.instances.append(self)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.returncode = -9


@pytest.fixture()
def mocked_children(monkeypatch, tmp_path):
    """The honest test double: no real spawn, no real HTTP, ever."""
    _FakePopen.instances.clear()
    fake_sub = SimpleNamespace(
        Popen=lambda *a, **kw: _FakePopen(*a, **kw),
        DEVNULL=subprocess.DEVNULL,
        TimeoutExpired=subprocess.TimeoutExpired,
    )
    monkeypatch.setattr(server, "subprocess", fake_sub)
    monkeypatch.setattr(server, "_port_listening", lambda port: False)

    def _health(url, timeout=1.0):
        return {"ok": True, "years": 2.0, "tick": 321, "tps": 5.0}

    monkeypatch.setattr(server, "_fetch_json", _health)
    app = create_app(
        seed=42, tps=10.0, bots=0, runs_root=tmp_path, port=8765
    )
    return app


def test_post_sims_spawns_child_on_free_port(mocked_children) -> None:
    app = mocked_children
    client = TestClient(app)
    env_before = dict(os.environ)
    r = client.post(
        "/api/sims",
        json={"seed": 7, "galaxy_seed": 55, "galaxy_stars": 6, "bots": 1, "tps": 5.0},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["port"] == server.CHILD_PORT_BASE
    assert body["params"] == {
        "seed": 7, "galaxy_seed": 55, "galaxy_stars": 6, "bots": 1, "tps": 5.0,
    }
    assert dict(os.environ) == env_before, "POST /api/sims mutated the env"
    # the honest argv: a REAL gateway process command line for the child
    fake = _FakePopen.instances[-1]
    assert fake.argv[0] == sys.executable
    assert fake.argv[1:4] == ["-m", "vnp_sim", "gateway"]
    assert "8766" in fake.argv and "7" in fake.argv
    assert "--bots" in fake.argv and "1" in fake.argv
    # the galaxy mode rides the CHILD's env only
    assert fake.env["VON_GALAXY_SEED"] == "55"
    assert fake.env["VON_GALAXY_STARS"] == "6"
    # the registry holds the child
    assert server_child_ports(app) == [8766]


def test_post_sims_galaxy_off_strips_inherited_env(
    mocked_children, monkeypatch
) -> None:
    """galaxy_seed=0 is the honest OFF default: a parent that itself runs in
    the galaxy mode must NOT leak it into the child."""
    app = mocked_children
    monkeypatch.setenv("VON_GALAXY_SEED", "111")
    monkeypatch.setenv("VON_GALAXY_STARS", "12")
    client = TestClient(app)
    r = client.post("/api/sims", json={"galaxy_seed": 0})
    assert r.status_code == 200
    fake = _FakePopen.instances[-1]
    assert "VON_GALAXY_SEED" not in fake.env
    assert "VON_GALAXY_STARS" not in fake.env
    assert r.json()["params"]["galaxy_seed"] is None
    assert "VON_GALAXY_SEED" in os.environ  # the parent env itself is intact


def test_post_sims_unspecified_galaxy_inherits_parent_mode(
    mocked_children, monkeypatch
) -> None:
    app = mocked_children
    monkeypatch.setenv("VON_GALAXY_SEED", "111")
    monkeypatch.setenv("VON_GALAXY_STARS", "12")
    client = TestClient(app)
    r = client.post("/api/sims", json={"seed": 5})
    assert r.status_code == 200
    fake = _FakePopen.instances[-1]
    assert fake.env["VON_GALAXY_SEED"] == "111"  # inherited honestly
    assert r.json()["params"]["galaxy_seed"] == 111


def test_post_sims_no_free_port_is_honest_503(mocked_children, monkeypatch) -> None:
    app = mocked_children
    monkeypatch.setattr(server, "_port_listening", lambda port: True)
    client = TestClient(app)
    r = client.post("/api/sims", json={"seed": 1})
    assert r.status_code == 503
    assert "нет свободного порта" in r.json()["detail"]
    assert not _FakePopen.instances


def test_post_sims_child_never_answering_is_cleaned_up(
    mocked_children, monkeypatch
) -> None:
    """A child whose health probe NEVER answers is killed and dropped --
    the registry never keeps a sim that never proved its wire."""
    app = mocked_children
    fake_sub = SimpleNamespace(
        Popen=lambda *a, **kw: _FakePopen(*a, exit_after_start=True, **kw),
        DEVNULL=subprocess.DEVNULL,
        TimeoutExpired=subprocess.TimeoutExpired,
    )
    monkeypatch.setattr(server, "subprocess", fake_sub)
    monkeypatch.setattr(
        server, "_fetch_json", lambda url, timeout=1.0: None
    )
    client = TestClient(app)
    r = client.post("/api/sims", json={"seed": 1})
    assert r.status_code == 503
    assert "умер при старте" in r.json()["detail"]
    assert server_child_ports(app) == []  # the registry stays clean


def test_get_sims_publishes_me_and_children(mocked_children) -> None:
    app = mocked_children
    client = TestClient(app)
    client.post("/api/sims", json={"seed": 7, "galaxy_seed": 55, "galaxy_stars": 6})
    r = client.get("/api/sims")
    assert r.status_code == 200
    data = r.json()
    me = data["me"]
    assert me["port"] == 8765
    assert me["seed"] == 42
    assert me["tps"] == 10.0
    assert me["tick"] == 0
    assert me["galaxy"] is None
    assert me["bots"] == 0
    assert len(data["children"]) == 1
    child = data["children"][0]
    assert child["port"] == 8766
    assert child["alive"] is True
    # the child's OWN clock rides the health probe (the honest live age)
    assert child["years"] == 2.0
    assert child["tick"] == 321
    assert child["params"]["seed"] == 7
    assert "spawned_at" in child and "pid" in child


def test_get_sims_publishes_the_galaxy_mode(mocked_children, monkeypatch) -> None:
    app = mocked_children
    monkeypatch.setenv("VON_SOLAR_LEGACY", "0")
    app.state.session.galaxy_seed = 55
    app.state.session.galaxy_stars = 6
    client = TestClient(app)
    me = client.get("/api/sims").json()["me"]
    assert me["galaxy"] == {"seed": 55, "stars": 6}


def test_get_sims_purges_dead_children(mocked_children) -> None:
    app = mocked_children
    client = TestClient(app)
    client.post("/api/sims", json={"seed": 7})
    fake = _FakePopen.instances[-1]
    fake.returncode = 3  # the child process exited
    data = client.get("/api/sims").json()
    assert data["children"] == []
    assert server_child_ports(app) == []


def test_get_sims_hung_child_is_alive_false_but_kept(mocked_children, monkeypatch) -> None:
    """A HUNG child (process alive, health silent) stays in the registry with
    alive=false -- killing or hiding a still-running sim would be dishonest."""
    app = mocked_children
    client = TestClient(app)
    client.post("/api/sims", json={"seed": 7})  # healthy start (mock ok)
    monkeypatch.setattr(server, "_fetch_json", lambda url, timeout=1.0: None)
    data = client.get("/api/sims").json()
    assert len(data["children"]) == 1
    assert data["children"][0]["alive"] is False
    assert data["children"][0]["years"] is None


def test_post_sims_validates_the_body(mocked_children) -> None:
    app = mocked_children
    client = TestClient(app)
    r = client.post("/api/sims", json={"seed": "not-an-int"})
    assert r.status_code == 422
    assert not _FakePopen.instances


def server_child_ports(app) -> list[int]:
    return sorted(int(p) for p in app.state.sims)


# ---------------- 5. the shutdown ownership ----------------


def test_children_die_with_the_parent(mocked_children) -> None:
    """The control plane OWNS its children: a clean primary shutdown
    terminates them (the honest ownership contract of TZ-SIM-MENU)."""
    app = mocked_children
    client = TestClient(app)
    client.post("/api/sims", json={"seed": 7})
    client.post("/api/sims", json={"seed": 8})
    fakes = list(_FakePopen.instances)
    assert len(fakes) == 2
    server._shutdown_children(app)
    assert all(f.terminated for f in fakes)
    assert app.state.sims == {}


def test_json_roundtrip_of_the_spawn_request() -> None:
    """The wire shape the Godot client POSTs parses into the model."""
    raw = json.dumps(
        {"seed": 99, "galaxy_seed": 4242, "galaxy_stars": 24, "bots": 3, "tps": 20}
    )
    req = SimSpawnRequest.model_validate_json(raw)
    assert req.seed == 99
    assert req.galaxy_seed == 4242
    assert req.galaxy_stars == 24
    assert Path(req.model_dump_json()) is not None  # never raises
