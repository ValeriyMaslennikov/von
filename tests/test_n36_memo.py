"""N36 pins: the _liftable_hold_kg memo (the ORBITING decide hotspot).

Owner directive (night 36): the pre-departure years stall the loop -- the
measured decide round is ~510 ms for 3 bots, 70% of it this ONE bisection
(~170 ms/call: a 40-step hold bisection, each step an 80-iteration
fixed-point ticket, each iteration a 60-step staged-fuel bisection). The
bot re-asks the SAME question every poll for years of orbiting.

The fix is the established instructions-#35 memo class (night 33's
binary-search precedent): a bounded memo on the complete key. These pins:

1. UNIT: a cache hit returns EXACTLY what a forced miss computes, across
   observation variants (rover aboard/away, other worlds, changed bays,
   different designs); a mutated key misses honestly.
2. DIFFERENTIAL: the owner's own sim (seed 42, 3 x my_bot) driven through
   the pre-departure + mining window TWICE -- once with the memo, once with
   the cache forced to miss EVERY call -- the event streams and the final
   fleet fingerprint are BYTE-IDENTICAL (the perf_witness.canonical class).
"""

from __future__ import annotations

import hashlib
import json
import sys

import pytest

sys.path.insert(0, ".")

from vnp_sim.units.my_bot import Bot
from vnp_sim.universe.bots import DeterministicRng, load_bot_class
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState

# The witness-style reference stack (the night-25 launch vehicle).
_NTP = "nuclear-thermal"
_TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


@pytest.fixture()
def real_env(monkeypatch):
    """The REAL measured universe (the battery default is the legacy
    generation via conftest; the Earth launch scene lives in the real
    one — same as tests/test_earth_launch.py's fixture)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


def _orbiting_probe(sim: SimState, sid: str = "M-1"):
    """The witness-style orbiting mother at sol-earth (the launch scene)."""
    genome = Genome(
        engine_name=_NTP,
        stages=4,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=1.6,
        hold_frac=2.0,
        engines=2,
        traits=dict(_TRAITS),
    )
    sim.spawn_ship(sid, "sol", "sol-earth", is_bot=False, genome=genome)
    ship = sim.ships[sid]
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    return ship


class _AlwaysMissBot(Bot):
    """The differential control: the memo exists but NEVER hits.

    Same class, same decisions -- only the cache is emptied before every
    call, i.e. exactly the pre-N36 costing.
    """

    def _liftable_hold_kg(self, o):
        self._liftable_cache.clear()
        return super()._liftable_hold_kg(o)


def test_liftable_memo_hits_are_exactly_the_forced_miss_values(real_env) -> None:
    """Unit pin: hit == fresh compute, byte-for-byte, across variants."""
    sim = SimState.create(seed=42)
    ship = _orbiting_probe(sim)
    bot = Bot(
        ship_id=ship.id,
        intel=sim._intel,
        rng=DeterministicRng(None),
        genome=None,
    )
    o = bot._norm(sim._bot_observation(ship))
    first = bot._liftable_hold_kg(o)
    assert first is not None  # the Earth scene lifts (night 25)
    # The second call is a HIT and returns the identical object/value.
    assert bot._liftable_cache, "the memo must be populated"
    assert bot._liftable_hold_kg(o) == first

    # Variants that MUST miss and recompute honestly:
    # a) the rover is away (the ignition dry drops by its body).
    ship2 = _orbiting_probe(sim, "M-2")
    o2 = bot._norm(sim._bot_observation(ship2))
    o2["ship"]["rover_info"] = {"planet_id": "somewhere-else"}
    away = bot._liftable_hold_kg(o2)
    # b) a different design basis (more modules -> more thrust -> higher cap).
    o3 = bot._norm(sim._bot_observation(ship2))
    o3["ship"]["modules_mounted"] = int(o3["ship"]["modules_mounted"]) + 3
    beefed = bot._liftable_hold_kg(o3)
    assert beefed is not None and beefed != away
    # Every hit after a miss still mirrors the forced-miss compute.
    control = _AlwaysMissBot(
        ship_id=ship2.id, intel=sim._intel, rng=DeterministicRng(None),
        genome=None,
    )
    oc = control._norm(sim._bot_observation(ship2))
    assert control._liftable_hold_kg(oc) == away
    oc["ship"]["modules_mounted"] = int(oc["ship"]["modules_mounted"]) + 3
    assert control._liftable_hold_kg(oc) == beefed


def test_liftable_memo_decisions_are_byte_identical() -> None:
    """Differential pin: the memo never changes a single decision.

    The owner's exact sim (seed 42, 3 bots), driven through the departure
    window (slow beats + one warp) twice -- Bot vs _AlwaysMissBot -- the
    drained event stream AND the final fleet fingerprint are identical.
    """

    Bot = load_bot_class()

    class _AlwaysMissBot(Bot):
        """The differential control: the memo exists but NEVER hits."""

        def _liftable_hold_kg(self, o):
            self._liftable_cache.clear()
            return super()._liftable_hold_kg(o)

    def run(bot_cls) -> tuple[str, list]:
        sim = SimState.create(seed=42)
        for _ in range(3):
            sim.spawn_bot_ship(bot_cls)
        events: list[dict] = []
        # The pre-departure grid (the ORBITING decides -- the hot band) +
        # a warp leg into the mining era.
        for _ in range(3):
            sim.step(3600)
            events.extend(sim.drain_events())
        sim.step(9 * 525_600)
        events.extend(sim.drain_events())
        for _ in range(2):
            sim.step(3600)
            events.extend(sim.drain_events())
        h = hashlib.sha256()
        for ev in events:
            h.update(json.dumps(ev, sort_keys=True, default=str).encode())
        ships = []
        for sid in sorted(sim.ships):
            s = sim.ships[sid]
            ships.append({
                "id": sid, "state": s.state, "planet": s.planet_id,
                "dry_kg": round(s.dry_kg, 6),
                "fuel_kg": round(s.fuel_kg, 6),
                "hold_kg": round(s.hold_kg, 6),
                "gen": s.gen,
                "tick": sim.tick,
            })
        h.update(json.dumps({"ships": ships, "tick": sim.tick},
                            sort_keys=True).encode())
        return h.hexdigest(), events

    digest_memo, events_memo = run(Bot)
    digest_ctrl, events_ctrl = run(_AlwaysMissBot)
    assert digest_memo == digest_ctrl, (
        "the memo changed the bytes: "
        f"{digest_memo[:16]} != {digest_ctrl[:16]}"
    )
    assert len(events_memo) == len(events_ctrl)
    assert [e.get("event") for e in events_memo] == [
        e.get("event") for e in events_ctrl
    ]
    assert events_memo, "the window produced no events -- extend the drive"


def test_kernel_surface_ticket_memo_is_bit_identical() -> None:
    """N36: the KERNEL's own surface_burn_ticket memo (propulsion.py) --
    a hit returns the identical tuple a forced miss computes; the None
    refusal is cached too (the sentinel class); the complete-argument key
    misses honestly on every changed input."""
    from vnp_sim.universe import propulsion as P

    # a light craft that honestly lifts: TWR ~2.6 (the heavy-world
    # variants refuse -- the None path is pinned below)
    args = (26_000.0, 7_800.0, 667_200.0, 9.81, 8_720.0, 4, "ascent")
    P._TICKET_CACHE.clear()
    first = P.surface_burn_ticket(*args)
    assert first is not None
    # the hit is the SAME object (the tuple is immutable -- safe to share)
    assert P.surface_burn_ticket(*args) is first
    # a forced miss computes the identical numbers
    fresh = P._surface_burn_ticket_compute(*args)
    assert fresh == first
    # every changed input misses honestly (and computes fine)
    for i, v in enumerate((26_001.0, 7_900.0, 668_000.0, 9.9, 8_721.0, 3)):
        key = list(args)
        key[i] = v
        assert P.surface_burn_ticket(*key) is not None
    # the landing phase is a different question (a different key)
    largs = list(args)
    largs[6] = "landing"
    assert P.surface_burn_ticket(*largs) is not None
    assert tuple(largs) in P._TICKET_CACHE
    # the refusal caches: a degenerate mass is None, cached as None
    assert P.surface_burn_ticket(0.0, 7_800.0, 667_200.0, 9.81, 8_720.0, 4,
                                  "ascent") is None
    assert P.surface_burn_ticket(0.0, 7_800.0, 667_200.0, 9.81, 8_720.0, 4,
                                  "ascent") is None
    assert (0.0, 7_800.0, 667_200.0, 9.81, 8_720.0, 4, "ascent") in P._TICKET_CACHE
    P._TICKET_CACHE.clear()


def test_liftable_memo_survives_none_results(real_env) -> None:
    """A world where even the empty bay does not lift: None is cached and
    re-returned (the None sentinel class of _surface_ticket)."""
    sim = SimState.create(seed=42)
    ship = _orbiting_probe(sim)
    bot = Bot(
        ship_id=ship.id,
        intel=sim._intel,
        rng=DeterministicRng(None),
        genome=None,
    )
    o = bot._norm(sim._bot_observation(ship))
    # A garbage world entry for a planet with no gravity data: g=0 ->
    # the honest refusal (None), cached, stable.
    o["ship"]["planet"] = "not-a-world"
    o["ship"]["hold_cap"] = 5000.0
    assert bot._liftable_hold_kg(o) is None
    assert bot._liftable_hold_kg(o) is None
    assert any(v is None for v in bot._liftable_cache.values())
