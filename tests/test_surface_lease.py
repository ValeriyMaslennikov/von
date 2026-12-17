"""P1-T3 get_surface contract-seam pins: the no-lease path is
bit-identical, leases register-never-rewrite, existing surfaces
stay consistent, mismatched leases refuse (split from
test_universe.py, night 20 -- one file per contour)."""


import pytest

from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.sim import (
    SimState,
)


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim



# ---------------- P1-T3: the get_surface contract seam ----------------
def _first_planet_id(sim: SimState) -> str:
    planets = next(iter(sim.planets_by_star.values()))
    return planets[0].id


def test_get_surface_without_lease_is_bit_identical() -> None:
    """lease=None keeps the historical construction exactly (golden)."""

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    surface = sim.get_surface(pid)
    # The construction recipe is (seed, planet_id) only: an independent
    # build from the same seed carries the same truth fingerprint.
    twin = _sim(seed=42).get_surface(pid)
    assert surface.width == sim.size
    assert sim.leases == {}  # no lease -> no registration
    assert surface.truth_fingerprint() == twin.truth_fingerprint()


def test_get_surface_with_lease_registers_never_rewrites() -> None:
    from vnp_sim.core.contract import SurfaceLease
    from vnp_sim.core.rng import stream_seed

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    derived = stream_seed(sim.seed, f"surface:{pid}")
    lease = SurfaceLease(
        planet_id=pid,
        landscape_seed=derived,
        surface_epoch_min=sim.tick,
        tick_budget=1440,
    )
    with_lease = sim.get_surface(pid, lease)
    without = _sim(seed=42).get_surface(pid)
    # Registration only: same object on the seam, and the built truth is
    # identical to a lease-free construction (same seed, same SurfaceParams):
    assert with_lease is sim.surfaces[pid]
    assert with_lease.params == without.params
    assert with_lease.width == without.width and with_lease.height == without.height
    assert with_lease.truth_fingerprint() == without.truth_fingerprint()
    assert sim.leases[pid] == lease


def test_get_surface_lease_on_existing_surface_is_consistent() -> None:
    from vnp_sim.core.contract import SurfaceLease
    from vnp_sim.core.rng import stream_seed

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    sim.get_surface(pid)  # build first
    lease = SurfaceLease(
        planet_id=pid,
        landscape_seed=stream_seed(sim.seed, f"surface:{pid}"),
        surface_epoch_min=0,
        tick_budget=60,
        time_mode="analytic",
    )
    assert sim.get_surface(pid, lease) is sim.surfaces[pid]
    assert sim.leases[pid].time_mode == "analytic"


def test_get_surface_lease_rejects_mismatches() -> None:
    from vnp_sim.core.contract import SurfaceLease
    from vnp_sim.core.rng import stream_seed

    sim = _sim(seed=42)
    pid = _first_planet_id(sim)
    good_seed = stream_seed(sim.seed, f"surface:{pid}")
    with pytest.raises(ValueError, match="not"):
        sim.get_surface(pid, SurfaceLease("other-planet", good_seed, 0, 60))
    with pytest.raises(ValueError, match="landscape_seed"):
        sim.get_surface(pid, SurfaceLease(pid, good_seed + 1, 0, 60))
    assert sim.leases == {}  # rejected leases never register
