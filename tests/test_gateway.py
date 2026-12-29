"""Gateway tests: in-process ASGI-level E2E, no HTTP server (ASTRO v3).

Night 25 (slice A, owner bug «долгий прогон виснет намертво»): the
freeze suite -- a slow consumer must never be permanently discarded
(the old Client.offer() -> False -> discard killed the viewer's feed
while its socket stayed open), the loop stride must be capped by the
measured per-tick cost (one sim.step call used to swallow tens of
seconds), and a repeating beat error must produce ONE loud diagnosis
without killing the process.
"""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from vnp_sim.gateway import server
from vnp_sim.gateway.server import Client, create_app
from vnp_sim.world import mapgen


def _run(app, coro_factory, timeout: float = 120.0):
    """Run `coro_factory(app)` with the app's lifespan active."""

    async def _main():
        async with app.router.lifespan_context(app):
            await coro_factory(app)

    return asyncio.run(asyncio.wait_for(_main(), timeout))


class FakeSocket:
    """Raw ASGI websocket client: injects frames, records outgoing messages."""

    def __init__(self, app, drain_delay: float = 0.0) -> None:
        self.app = app
        # Night 25 (slice A): drain_delay > 0 emulates a slow consumer
        # -- send() sleeps between frames, the sender task blocks in
        # send_text and the client outbox grows. drain_delay = 0.0
        # keeps the historical instant-drain behavior.
        self.drain_delay = drain_delay
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.sent: list[dict] = []
        self.times: list[float] = []  # arrival wall time, aligned with sent

    async def receive(self):
        return await self.incoming.get()

    async def send(self, message: dict) -> None:
        if self.drain_delay > 0.0:
            await asyncio.sleep(self.drain_delay)
        self.sent.append(message)
        self.times.append(time.monotonic())

    async def connect(self) -> None:
        self.task = asyncio.create_task(self.app(self._scope(), self.receive, self.send))
        self.incoming.put_nowait({"type": "websocket.connect"})
        for _ in range(100):
            if self.sent:
                assert self.sent[0]["type"] == "websocket.accept"
                return
            await asyncio.sleep(0.02)
        raise AssertionError("websocket was not accepted")

    def send_frame(self, payload: dict) -> None:
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(payload)})

    async def close(self) -> None:
        self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.sleep(0.05)

    def texts(self) -> list[dict]:
        out = []
        for m in self.sent:
            if m.get("type") == "websocket.send" and "text" in m:
                out.append(json.loads(m["text"]))
        return out

    def last_text_time(self) -> float | None:
        """Arrival wall time of the most recent text frame (None if never)."""
        for i in range(len(self.sent) - 1, -1, -1):
            if self.sent[i].get("type") == "websocket.send" and "text" in self.sent[i]:
                return self.times[i]
        return None

    async def wait_for(self, predicate, tries: int = 600, delay: float = 0.03):
        for _ in range(tries):
            matches = [t for t in self.texts() if predicate(t)]
            if matches:
                return matches[-1]
            await asyncio.sleep(delay)
        raise AssertionError("no matching message arrived")

    @staticmethod
    def _scope() -> dict:
        return {
            "type": "websocket",
            "path": "/ws",
            "headers": [],
            "query_string": b"",
            "subprotocols": [],
            "client": ("127.0.0.1", 1),
            "server": ("127.0.0.1", 8765),
        }


async def _test_autonomous_fleet_and_views(app) -> None:
    sock = FakeSocket(app)
    await sock.connect()

    # 1) universe + fleet of autonomous probes (no manual ship exists).
    info = await sock.wait_for(lambda m: m["type"] == "universe_info")
    assert len(info["stars"]) == 10
    first = await sock.wait_for(lambda m: m["type"] == "space_snapshot")
    assert all(s["is_bot"] for s in first["ships"])
    probe = first["ships"][0]
    # REALISM 2026-12-12: the honest NTP seed (NERVA quad pods, 900 t tank)
    assert probe["engine"] == "nuclear-thermal"
    assert probe["exhaust_velocity_kms"] == pytest.approx(8.72, abs=0.05)
    assert probe["gen"] == 1
    assert probe["fuel_cap_kg"] == 900_000.0
    probe_id = str(probe["id"])

    # 2) bots act on their own within a couple of decisions. GEO-4 (night
    #    62): the milestone accepts the first autonomous COMMITMENT --
    #    TRANSIT or LANDED -- so it stays honest under BOTH intel cards:
    #    the shipped verbatim card lands at home (seed 123), and the
    #    opt-in fog (VON_PLANET_FOG=1) makes prospecting prefer a transit
    #    over the first world seen (the frozen-fleet evidence lives in
    #    tests/test_observability.py's defaults pin).
    def _bots_acting() -> bool:
        return any(
            t["type"] == "space_snapshot"
            and any(
                s["state"] in ("TRANSIT", "LANDED") for s in t["ships"]
            )
            for t in sock.texts()
        )

    for _ in range(900):
        await asyncio.sleep(0.05)
        if _bots_acting():
            break
    assert _bots_acting(), "bots never committed to an autonomous action"

    # 3) time scale: the owner's slider drives sim-minutes per step.
    sock.send_frame({"type": "set_time_scale", "multiplier": 200.0})
    await sock.wait_for(lambda m: m.get("multiplier") == 200.0)
    sock.send_frame({"type": "set_time_scale", "multiplier": 60.0})
    await sock.wait_for(lambda m: m.get("multiplier") == 60.0)

    # 4) view_planet: the true-scale survey chart opens (map PNG included).
    some_planet = str(info["planets"][0]["id"])
    sock.send_frame({"type": "view_planet", "planet_id": some_planet})
    world = await sock.wait_for(lambda m: m["type"] == "world_info")
    assert world["width"] == 256 and world["height"] == 128
    assert world["map_meta"]["proj"] == "mercator"
    assert len(world["map_png"]) > 100_000
    surf = await sock.wait_for(
        lambda m: m["type"] == "snapshot" and m.get("planet_id") == some_planet
    )
    assert surf["planet_id"] == some_planet

    # 4b) view_region: the true-scale 3D section (one mining cell across,
    #     PATCH_N samples, per-subcell terrain codes + the sim's own ore field).
    landing = world["landing_site"]
    sock.send_frame({"type": "view_region", "cx": landing[0], "cy": landing[1]})
    region = await sock.wait_for(lambda m: m["type"] == "region_info")
    assert region["n"] == mapgen.PATCH_N
    assert abs(region["patch_km"] - region["cell_km"]) < 1e-6
    assert len(region["heights"]) == region["n"]
    assert len(region["heights"][0]) == region["n"]
    assert len(region["terrain"]) == region["n"]
    assert len(region["ore"]) == region["n"]
    assert region["landscape"] in ("hot", "icy", "rocky")
    assert region["sub_km"] > 0.0 and region["cell_km"] > 0.0

    # 5) programmatic control still exists for research/tests (not user UI).
    sock.send_frame({"type": "view_planet", "planet_id": None})
    await sock.wait_for(lambda m: m["type"] == "space_snapshot")
    sock.send_frame({"type": "recall", "ship_id": probe_id})
    err_or_snap = await sock.wait_for(
        lambda m: m["type"] in ("space_snapshot", "error"), tries=200
    )
    assert err_or_snap is not None  # refusal or snapshot: the loop survives

    # 6) invalid command -> typed error; loop survives client death.
    sock.send_frame({"type": "warp_to_mars"})
    await sock.wait_for(lambda m: m["type"] == "error")
    await sock.close()
    tick_before = app.state.session.sim.tick
    await asyncio.sleep(0.3)
    assert app.state.session.sim.tick > tick_before


# N33: heavy end-to-end/soak scene -- in the slow band for the dev loop.
@pytest.mark.slow
def test_gateway_autonomous_fleet_and_views() -> None:
    app = create_app(seed=123, tps=50.0, bots=3)
    _run(app, _test_autonomous_fleet_and_views)


async def _test_step_only_when_paused(app) -> None:
    session = app.state.session
    session.paused = True
    sock = FakeSocket(app)
    await sock.connect()
    tick0 = session.sim.tick
    await asyncio.sleep(0.2)
    assert session.sim.tick == tick0  # paused: nothing advances
    sock.send_frame({"type": "step"})
    await sock.wait_for(lambda m: m.get("tick") == tick0 + 1)
    assert session.sim.tick == tick0 + 1


def test_gateway_step_only_when_paused() -> None:
    app = create_app(seed=5, tps=50.0, bots=1)
    _run(app, _test_step_only_when_paused)


# ---------- night 25 (slice A): the freeze repro suite ----------


class _PaceStub:
    """Duck-typed pacing view of SimSession for the pure helpers.

    `_capped_stride` / `_record_step_cost` / `_record_fast_cost` touch
    `multiplier`, `step_cost_ema`, `cost_measured`, `fast_stride_cap`
    and `fast_cost_ema`; a stub keeps their unit tests free of a full
    SimState build (the pacing logic must stay pure).
    """

    def __init__(
        self,
        multiplier: float,
        cost: float,
        measured: bool = True,
        fast_cap: float | None = None,
        fast_cost: float | None = None,
    ) -> None:
        self.multiplier = multiplier
        self.step_cost_ema = cost
        self.cost_measured = measured
        self.fast_stride_cap = (
            server.FAST_STRIDE_START if fast_cap is None else fast_cap
        )
        self.fast_cost_ema = fast_cost


def test_capped_stride_cheap_ticks_allow_big_strides() -> None:
    """Night 25 (slice A): at ~1 us/tick the wall budget (0.2 s) allows
    200k ticks per beat, so the requested multiplier rides in full -- the
    honest way to reach high sim rates is many cheap beats, not one giant
    sim.step call that freezes the UI and the command queue."""
    assert server._capped_stride(_PaceStub(1000.0, 1e-6), None) == 1000
    assert server._capped_stride(_PaceStub(60.0, 0.0001), None) == 60


def test_capped_stride_expensive_ticks_cap_under_budget() -> None:
    """At 50 ms/tick one SLOW-band beat of `multiplier` ticks would take
    minutes; the expected step must stay under BEAT_BUDGET_S -> 0.2/0.05 = 4.
    N36: in the WARP band the same per-tick cost must NOT gate the stride
    (the warp call's work is kernel-bounded, sublinear in the stride) --
    the ADAPTIVE fast cap gates instead: 1e6 requested, cap 50k -> 50k."""
    assert server._capped_stride(_PaceStub(600.0, 0.05), None) == 4
    assert server._capped_stride(_PaceStub(600.0, 0.4), None) == 1
    assert server._capped_stride(_PaceStub(1e6, 0.05), None) == 50_000
    assert server._capped_stride(_PaceStub(1e6, 0.4, fast_cap=2_000), None) == 2_000


def test_capped_stride_respects_transit_cap_and_floor() -> None:
    # The exact-arrival cap still wins over the budget cap and the floor 1
    # always holds (never a 0-tick step, never below the owner's slider).
    assert server._capped_stride(_PaceStub(1e6, 1e-6), 37) == 37
    assert server._capped_stride(_PaceStub(1e6, 0.05), 3) == 3
    assert server._capped_stride(_PaceStub(60.0, 10.0), None) == 1
    assert server._capped_stride(_PaceStub(1e6, 10.0), 7) == 1


def test_capped_stride_warmup_seed_is_conservative() -> None:
    """Before the FIRST measurement the seed cost caps a SLOW-band beat
    conservatively (int(BEAT_BUDGET_S / STEP_COST_SEED) == 10); a warp-band
    request starts at the bounded FAST_STRIDE_START instead (N36: one warp
    call's work is kernel-bounded, so the unmeasured warm-up stride is the
    adaptive controller's safe start, not the per-tick seed math)."""
    # Slow band, unmeasured: the night-25 conservatism verbatim.
    stride = server._capped_stride(_PaceStub(600.0, server.STEP_COST_SEED), None)
    assert stride == int(server.BEAT_BUDGET_S / server.STEP_COST_SEED)
    assert 1 <= stride <= 32
    # Warp band, unmeasured: the bounded start, never a free huge stride.
    assert (
        server._capped_stride(_PaceStub(1e9, server.STEP_COST_SEED), None)
        == server.FAST_STRIDE_START
    )


# ---------- night 36: the two-band stride (the warp never engages bug) -----


def test_capped_stride_slow_band_unchanged_under_warp_threshold() -> None:
    """N36: requested strides at/below WARP_FAST_THRESHOLD keep the
    night-25 semantics EXACTLY -- the per-tick EMA caps the stride so one
    beat stays under BEAT_BUDGET_S (the mining regime measured ~400 us/tick
    -> stride 505; that is honest for the SLOW band)."""
    # 400 us/tick -> 0.2/0.0004 = 500
    assert server._capped_stride(_PaceStub(60.0, 4e-4), None) == 60
    assert server._capped_stride(_PaceStub(600.0, 4e-4), None) == 500
    assert server._capped_stride(_PaceStub(600.0, 1e-6), None) == 600


def test_capped_stride_warp_band_not_gated_by_slow_ema() -> None:
    """N36 (the owner's bug): a mining fleet's ~400 us/tick used to cap
    the stride at 505 -- FOREVER below WARP_FAST_THRESHOLD=600, so the
    warp path never engaged and every slider position delivered the same
    ~0.005 years/s. In the warp band the SLOW per-tick EMA must not gate:
    the stride is min(requested, fast_stride_cap, arrival cap), floored at
    WARP_FAST_THRESHOLD+1 so the band never falls back into the slow
    path."""
    import vnp_sim.universe.sim as simmod

    floor = simmod.WARP_FAST_THRESHOLD + 1
    # Expensive slow path (the old killer: 400 us/tick), huge request:
    # the warp engages at the adaptive cap, NOT at 505.
    s = _PaceStub(1e9, 4e-4, fast_cap=50_000)
    assert server._capped_stride(s, None) == 50_000
    # A request inside the band rides the multiplier verbatim.
    assert server._capped_stride(_PaceStub(2_000, 4e-4, fast_cap=50_000), None) == 2_000
    # The band floor: even a drifted-down cap cannot leave the warp band.
    assert server._capped_stride(_PaceStub(1e9, 4e-4, fast_cap=100), None) == floor
    # The exact-arrival cap still wins in the warp band.
    assert server._capped_stride(_PaceStub(1e9, 4e-4, fast_cap=50_000), 37) == 37
    # A stride just above the floor with no cap pressure rides verbatim.
    assert server._capped_stride(_PaceStub(601, 1e-6), None) == 601


def test_record_fast_cost_adapts_the_cap_within_bounds() -> None:
    """N36: the warp cap controller -- one measured warp call moves the
    cap toward stride * FAST_BEAT_TARGET_S / ema_cost, smoothed, and
    CLAMPED into [WARP_FAST_THRESHOLD+1, FAST_STRIDE_CEILING]; a slow
    (non-warp) call or a pause gap never touches it."""
    import vnp_sim.universe.sim as simmod

    floor = simmod.WARP_FAST_THRESHOLD + 1
    # A 50k-tick call that took 1.0 s (over budget ~5x): the cap shrinks
    # multiplicatively but never below the floor.
    s = _PaceStub(1e9, 1e-6, fast_cap=50_000, fast_cost=None)
    server._record_fast_cost(s, 1.0, 50_000)
    assert floor <= s.fast_stride_cap < 50_000
    # A cheap call grows the cap toward the ceiling but never past it.
    s2 = _PaceStub(1e9, 1e-6, fast_cap=50_000, fast_cost=0.01)
    server._record_fast_cost(s2, 0.001, 50_000)
    assert s2.fast_stride_cap > 50_000
    s3 = _PaceStub(1e9, 1e-6, fast_cap=server.FAST_STRIDE_CEILING, fast_cost=0.001)
    server._record_fast_cost(s3, 0.0001, server.FAST_STRIDE_CEILING)
    assert s3.fast_stride_cap == server.FAST_STRIDE_CEILING
    # Non-warp strides are not this controller's business.
    s4 = _PaceStub(60.0, 1e-6, fast_cap=50_000, fast_cost=None)
    server._record_fast_cost(s4, 5.0, 60)
    assert s4.fast_cost_ema is None and s4.fast_stride_cap == 50_000


def test_measure_rate_overload_uses_measured_ticks() -> None:
    """N36: `overloaded` compares the measured TICKS pace against the
    REQUESTED tps*multiplier (the number the owner's slider asked for),
    not the beats pace against tps: a warp band that holds its stride
    meets the request with few, long beats and must NOT be flagged."""
    # Requested 20 tps x 2500 = 50k ticks/s; measured ~990k (the warp cap
    # over-delivers) -> the request is met, NO honest overload flag.
    s = _PaceStub(2_500.0, 1e-6, fast_cap=50_000)
    s.tps = 20.0
    s.real_tps = 20.0
    s.real_ticks_s = 0.0
    s.overloaded = True
    s._win_ticks = 1_000_000
    server._measure_rate(s, time.monotonic() - 1.01, 20, 1_000_000)
    assert s.real_ticks_s >= 900_000.0
    assert s.overloaded is False
    # Requested 20 x 1e9 = 2e10 ticks/s; measured ~99k -> honestly flagged.
    s2 = _PaceStub(1e9, 1e-6, fast_cap=50_000)
    s2.tps = 20.0
    s2.real_tps = 2.0
    s2.real_ticks_s = 0.0
    s2.overloaded = False
    s2._win_ticks = 100_000
    server._measure_rate(s2, time.monotonic() - 1.01, 2, 100_000)
    assert s2.overloaded is True
    assert s2._win_ticks == 0


def test_record_step_cost_bootstraps_then_smooths() -> None:
    """The per-tick cost EMA: the first real measurement REPLACES the seed
    (no slow ramp), later samples fold in with weight STEP_COST_EMA_W; a
    zero-length or zero-stride sample is never folded in."""
    s = _PaceStub(60.0, server.STEP_COST_SEED, measured=False)
    server._record_step_cost(s, 0.5, 10)  # 50 ms/tick, replaces the seed
    assert s.step_cost_ema == pytest.approx(0.05)
    server._record_step_cost(s, 0.1, 10)  # 10 ms/tick pulls the EMA down
    expected = 0.05 * (1.0 - server.STEP_COST_EMA_W) + 0.01 * server.STEP_COST_EMA_W
    assert s.step_cost_ema == pytest.approx(expected)
    guard = _PaceStub(60.0, 0.001)
    server._record_step_cost(guard, 0.0, 10)  # degenerate: nothing to fold
    server._record_step_cost(guard, 0.1, 0)
    assert guard.step_cost_ema == pytest.approx(0.001)


def test_overflowing_client_is_never_discarded() -> None:
    """Night 25 (slice A) repro, part 1 -- the PERMANENT client discard.

    Owner bug («всё зависает»): the OLD Client.offer() returned False when
    the outbox was full and `_broadcast()` then REMOVED the client from the
    broadcast set -- while its websocket stayed open and the sim kept
    running, so the viewer never received another message: a permanently
    frozen UI that looks exactly like a dead process. This test drives the
    REAL `_broadcast` path into overflow; on the unfixed code it fails at
    the `client in app.state.clients` assertion (verified on 87bd71d).
    """
    client = Client(ws=object())
    for i in range(server.OUTBOX_MAX):
        assert client.offer(json.dumps({"type": "space_snapshot", "tick": i}))
    assert client.outbox.qsize() == server.OUTBOX_MAX
    app = SimpleNamespace(state=SimpleNamespace(clients={client}))
    newest = json.dumps({"type": "space_snapshot", "tick": 10**9})
    server._broadcast(app, newest)
    # NOT discarded: a slow consumer stays a client (old code: gone forever).
    assert client in app.state.clients
    # The overflow was resolved by shedding the OLDEST queued packets; the
    # queue stays bounded and holds the newest messages...
    assert client.outbox.qsize() == server.OUTBOX_MAX
    assert client.dropped > 0
    # ...so once the (fake) sender drains the backlog, the viewer's LAST
    # message is the NEWEST state -- not a stale one, and never silence.
    first = client.outbox.get_nowait()
    assert json.loads(first)["tick"] != 0  # the oldest packet was shed
    drained = [client.outbox.get_nowait() for _ in range(client.outbox.qsize())]
    assert json.loads(drained[-1])["tick"] == 10**9


async def _test_slow_consumer_soak(app, monkeypatch) -> None:
    """Night 25 (slice A) repro, part 2 -- the freeze soak.

    A viewer behind a slow socket, the time slider cranked high, a bounded
    wall window. The old gateway froze dead on BOTH counts: the runaway
    stride swallowed the loop (no commands answered, no snapshots sent) and
    the first outbox overflow permanently discarded the viewer. The fixed
    loop keeps beating, keeps answering, and sheds the backlog instead of
    the client.
    """
    # Shrunk outbox: the production bound is 256; 16 pins the overflow
    # inside a bounded window (the shed/discard decision is identical).
    monkeypatch.setattr(server, "OUTBOX_MAX", 16)
    session = app.state.session
    sock = FakeSocket(app, drain_delay=0.05)  # viewer drains ~20 msg/s
    await sock.connect()
    sock.send_frame({"type": "set_time_scale", "multiplier": 1_000_000.0})
    await sock.wait_for(lambda m: m.get("multiplier") == 1_000_000.0)
    client = next(iter(app.state.clients))
    # 2 s at a huge multiplier: the capped loop must keep beating (the
    # multiplier echo above already proves beats + command answers; a
    # fleet-_growth-dependent tick threshold would flake on first-deploy
    # surface generation, so only "it stepped at all" is pinned here).
    await asyncio.sleep(2.0)
    assert session.sim.tick > 0
    # Guaranteed overflow through the REAL broadcast path: the natural loop
    # rate depends on the machine (the cap keeps every beat under budget),
    # so a bounded burst pins the overflow inside the window.
    for i in range(64):
        server._broadcast(app, json.dumps({"type": "burst", "seq": i}))
    assert client.outbox.qsize() == server.OUTBOX_MAX
    assert client.dropped >= 64 - server.OUTBOX_MAX
    await asyncio.sleep(3.0)
    # 1) STILL a client: the old code discarded it here -> permanent freeze.
    assert client in app.state.clients
    # 2) STILL receiving: fresh traffic arrived recently (1.5 s covers the
    #    full outbox drain at the fake socket's pace; the old code went
    #    silent ~2 s before this point on the shrunk outbox).
    last = sock.last_text_time()
    assert last is not None and time.monotonic() - last < 1.5
    # 3) The burst did not poison the feed: recent arrivals are LIVE loop
    #    traffic -- the shed keeps the newest state at the queue tail, so
    #    the backlog a slow viewer works through is bounded and recent
    #    (old code: the client was already discarded in 1-2 above).
    recent = sock.texts()[-5:]
    assert any(m.get("type") in ("space_snapshot", "sim_event") for m in recent)
    # 4) The loop still ANSWERS within the capped beat: pause lands and is
    #    echoed back through the slow socket ("Ждём ответ шлюза" unstuck).
    sock.send_frame({"type": "pause"})
    paused = await sock.wait_for(
        lambda m: m.get("type") == "space_snapshot" and m.get("paused") is True,
        tries=100,
        delay=0.05,
    )
    assert paused is not None


# N33: heavy end-to-end/soak scene -- in the slow band for the dev loop.
@pytest.mark.slow
def test_gateway_slow_consumer_soak_no_freeze(monkeypatch) -> None:
    app = create_app(seed=25, tps=60.0, bots=1)
    _run(app, lambda a: _test_slow_consumer_soak(a, monkeypatch))


class _LogStub:
    """Records structured log events (the beat-error counter test)."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def error(self, event: str, **kw) -> None:
        self.events.append((event, kw))


async def _test_loop_survives_repeating_beat_errors(app, monkeypatch, stub) -> None:
    """Night 25 (slice A): the broad `except Exception` used to swallow a
    repeating beat error forever -- the sim frozen while the process lived.
    Now LOOP_ERROR_LIMIT consecutive failures raise ONE loud structured
    diagnosis with the traceback; the loop limps on and the health endpoint
    stays alive for diagnosis."""
    session = app.state.session
    sock = FakeSocket(app)
    await sock.connect()
    sim_cls = type(session.sim)
    orig_step = sim_cls.step

    def _boom(*args, **kwargs):
        raise RuntimeError("night-25 planted beat failure")

    monkeypatch.setattr(sim_cls, "step", _boom)
    # ~100 failing beats at tps=50 (2 s, 2x margin on a slow machine): the
    # loud diagnosis fires EXACTLY once, not once per beat.
    await asyncio.sleep(2.0)
    stuck = [e for e in stub.events if e[0] == "gateway_loop_stuck"]
    assert len(stuck) == 1
    assert "RuntimeError" in stuck[0][1]["traceback"]
    assert stuck[0][1]["consecutive"] == server.LOOP_ERROR_LIMIT
    first = next(e for e in stub.events if e[0] == "gateway_loop_error")
    assert first[1]["consecutive"] == 1
    # The health endpoint still answers while the beat is stuck.
    health = next(r for r in app.routes if getattr(r, "path", "") == "/api/health")
    assert (await health.endpoint())["ok"] is True
    # Recovery: unplant the failure, the loop keeps ticking (never died).
    monkeypatch.setattr(sim_cls, "step", orig_step)
    frozen = session.sim.tick
    snap = await sock.wait_for(lambda m: m["type"] == "space_snapshot" and m["tick"] > frozen)
    assert snap["tick"] > frozen


def test_gateway_loop_survives_repeating_beat_errors(monkeypatch) -> None:
    stub = _LogStub()
    monkeypatch.setattr(server, "log", stub)
    app = create_app(seed=11, tps=50.0, bots=1)
    _run(app, lambda a: _test_loop_survives_repeating_beat_errors(a, monkeypatch, stub))


def test_api_sims_warming_marks_fresh_children() -> None:
    """N31-A (night 31): a child inside its startup window carries
    `warming: True` in GET /api/sims so the client renders «стартует…»
    instead of the alarming «не отвечает» (the owner's parallel-sims
    report: a fresh child in warp catch-up answered /api/health slower
    than the lazy probe, so the menu alarmed right after a successful
    spawn). The row stays honest: the probe result is still `alive`.
    """

    class _FakeProc:
        # shutdown-compatible: the lifespan teardown terminates+waits every
        # registry entry and closes its log handle.
        def poll(self) -> int | None:
            return None  # the process lives

        def terminate(self) -> None:
            pass

        def wait(self, timeout: float = 0.0) -> int:
            return 0

    class _FakeLog:
        def close(self) -> None:
            pass

    async def _scenario(app) -> None:
        now = time.monotonic()
        for port, age_s in ((18766, 1.0), (18767, 90.0)):
            app.state.sims[port] = {
                "port": port,
                "pid": 1000 + port,
                "params": {"seed": 1, "galaxy_seed": None,
                           "galaxy_stars": None, "bots": 2, "tps": 10.0},
                "spawned_at": "2026-12-30T00:00:00",
                "started_at_monotonic": now - age_s,
                "proc": _FakeProc(),
                "log": _FakeLog(),
            }
        route = next(
            r for r in app.routes if getattr(r, "path", "") == "/api/sims"
        )
        payload = await route.endpoint()
        kids = {c["port"]: c for c in payload["children"]}
        assert kids[18766]["warming"] is True
        assert kids[18767]["warming"] is False
        # The dead-port probes are honest failures, not crashes: alive is
        # False for both, and the years/tick stay None (unknown).
        assert kids[18766]["alive"] is False
        assert kids[18767]["alive"] is False
        assert kids[18766]["years"] is None

    _run(create_app(seed=42, tps=50.0, bots=1), _scenario)


def test_same_seed_same_second_runs_never_share_a_corpus(tmp_path) -> None:
    """N31-C (C2-4): two same-seed sessions born inside one wall second
    used to open ONE events.jsonl ("w" truncates) and one lineage.db --
    the second run silently DESTROYED the first run's scientific record.
    The run dir is now unique (pid + retry), and both corpora survive.
    """
    from vnp_sim.gateway.server import SimSession

    s1 = SimSession(seed=42, tps=60.0, bots=0,
                    bot_module="vnp_sim.units.my_bot", runs_root=tmp_path)
    s2 = SimSession(seed=42, tps=60.0, bots=0,
                    bot_module="vnp_sim.units.my_bot", runs_root=tmp_path)
    assert s1._corpus_dir != s2._corpus_dir, "same-seed runs share a dir"
    assert s1.episode_id != s2.episode_id, "episodes merged across runs"
    # Both corpora are alive: the first run's sink still writes its OWN
    # file (the second open never truncated it).
    from vnp_sim.core.events import SimEvent

    s1.bus.publish(SimEvent(kind="RUN1", episode_id=s1.episode_id,
                           tick=1, data={}))
    s2.bus.publish(SimEvent(kind="RUN2", episode_id=s2.episode_id,
                           tick=1, data={}))
    s1._close_corpus()
    s2._close_corpus()
    p1 = (s1._corpus_dir / "events.jsonl").read_text()
    p2 = (s2._corpus_dir / "events.jsonl").read_text()
    assert "RUN1" in p1 and "RUN2" not in p1
    assert "RUN2" in p2 and "RUN1" not in p2


def test_restart_is_a_new_episode_and_a_new_generation(tmp_path) -> None:
    """N31-C (C2-6): restart REGENERATES the episode id (the lineage DB
    keys on (episode_id, id) -- all restarts of one seed merging into one
    episode is an analysis lie) and bumps the generation guard (C2-1)."""
    from vnp_sim.gateway.server import SimSession

    s = SimSession(seed=42, tps=60.0, bots=0,
                   bot_module="vnp_sim.units.my_bot", runs_root=tmp_path)
    gen_before = s._generation
    ep_before = s.episode_id
    s.restart()
    assert s._generation == gen_before + 1
    assert s.episode_id != ep_before
    s._close_corpus()


def test_fleet_command_refusals_reach_the_owner() -> None:
    """N31-C (C2-3): a command for a dead/unknown ship or with empty
    fields must ANSWER the owner with an error packet (LESSONS §8), not
    vanish silently -- the old code dropped it and the client never knew.
    """

    async def _scenario(app) -> None:
        ws = FakeSocket(app)
        await ws.connect()
        app.state.session.paused = True
        ws.send_frame({"type": "deploy", "ship_id": "probe-99"})
        ws.send_frame({"type": "travel_to", "ship_id": "probe-99",
                       "star_id": "sol"})
        ws.send_frame({"type": "recall", "ship_id": ""})
        await asyncio.sleep(0.3)
        app.state.session._event_out.drain()  # clear sim-event noise
        errs = [
            m for m in
            [json.loads(x["text"]) for x in ws.sent if "text" in x]
            if m.get("type") == "error"
        ]
        assert len(errs) == 3, errs
        assert all("неизвестный зонд" in e["detail"] or "не указана" in e["detail"]
                   for e in errs)
        await ws.close()

    _run(create_app(seed=123, tps=50.0, bots=1), _scenario)


def test_api_sims_concurrent_polls_never_500_on_a_dying_child() -> None:
    """N31-C (C2-2): the registry scan used to re-read app.state.sims
    AFTER its await; a concurrent poll purging the dying child made the
    re-read raise KeyError -> HTTP 500 on the polled endpoint. The rows
    are snapshotted BEFORE the health-probe await now."""

    class _DyingProc:
        """Alive on the first poll() (the scan), dead on the second (the
        concurrent poll's purge path) -- the exact audit interleaving."""

        def __init__(self) -> None:
            self.calls = 0
            self.dead = False

        def poll(self) -> int | None:
            self.calls += 1
            return 0 if self.dead else None

        def terminate(self) -> None:
            self.dead = True

        def wait(self, timeout: float = 0.0) -> int:
            return 0

        def kill(self) -> None:
            self.dead = True

    async def _scenario(app) -> None:
        proc = _DyingProc()
        app.state.sims[18771] = {
            "port": 18771, "pid": 1,
            "params": {"seed": 1, "galaxy_seed": None, "galaxy_stars": None,
                       "bots": 2, "tps": 10.0},
            "spawned_at": "2026-12-30T00:00:00",
            "started_at_monotonic": time.monotonic() - 90.0,
            "proc": proc,
            "log": None,
        }
        route = next(
            r for r in app.routes if getattr(r, "path", "") == "/api/sims"
        )
        # The second poll flips the child dead BEFORE its health probe
        # resolves: the first request's post-await re-read is the race.
        def _flip() -> None:
            proc.dead = True

        probe = asyncio.ensure_future(asyncio.to_thread(time.sleep, 0.0))
        # two concurrent endpoint calls, the child dies between their scans
        t1 = asyncio.ensure_future(route.endpoint())
        await asyncio.sleep(0.05)
        _flip()
        t2 = asyncio.ensure_future(route.endpoint())
        payload1 = await t1
        payload2 = await t2
        await probe
        assert payload1 is not None and payload2 is not None

    _run(create_app(seed=42, tps=50.0, bots=1), _scenario)


def test_event_outbox_is_scoped_to_the_session_not_the_module() -> None:
    """N31-C (C2-5): two gateway apps in ONE process (the battery builds
    one app per test) must never broadcast each other's sim_events, and a
    restart drops the dead run's pending packets."""
    async def _scenario(app) -> None:
        ws = FakeSocket(app)
        await ws.connect()
        session = app.state.session
        session.paused = True
        # A pending packet of the OLD run must not ride into the NEW run.
        session._event_out.append('{"type": "sim_event", "marker": "OLD"}')
        session.restart()
        # The restart rebuilt the universe_info; no OLD marker may ride.
        await asyncio.sleep(0.2)
        texts = [
            json.loads(m["text"]) for m in ws.sent if "text" in m
        ]
        markers = [
            t for t in texts if str(t).find("OLD") >= 0
        ]
        assert not markers, f"the dead run's packet leaked: {markers}"
        # The NEW session's ring starts empty and serves its own events.
        assert session._event_out.drain() == []
        await ws.close()

    _run(create_app(seed=42, tps=50.0, bots=1), _scenario)
