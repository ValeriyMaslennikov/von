"""A-T01 universe generation pins: real Kepler/equilibrium formulas,
the ten-star catalog with planets, per-seed determinism, and the
pioneer star-assignment coverage (split from test_universe.py,
night 20 -- one file per contour)."""

import math

from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
from vnp_sim.universe.catalog import (
    build_universe,
    distance_ly,
    equilibrium_temp_c,
    kepler_period_years,
)
from vnp_sim.universe.sim import (
    SimState,
)


def _sim(seed: int = 42, bots: int = 0) -> SimState:
    sim = SimState.create(seed)
    for _ in range(bots):
        sim.spawn_bot_ship(DemoBot)
    return sim



# ---------------- A-T01: real formulas ----------------
def test_kepler_third_law_earth() -> None:
    assert abs(kepler_period_years(1.0, 1.0) - 1.0) < 1e-12
    assert abs(kepler_period_years(2.0, 1.0) - math.sqrt(8.0)) < 1e-12


def test_equilibrium_temperature_earthlike() -> None:
    t_c = equilibrium_temp_c(1.0, 1.0, albedo=0.3)
    assert abs(t_c - (-18.0)) < 2.0


def test_ten_real_stars_with_planets() -> None:
    stars, by_star = build_universe(42)
    assert len(stars) == 10
    assert stars["sirius"].spectral == "A"
    for sid, planets in by_star.items():
        assert 2 <= len(planets) <= 4
        for p in planets:
            expected = math.sqrt(p.a_au**3 / stars[sid].mass_solar)
            assert abs(p.period_years - expected) < 0.01
    dist = distance_ly(stars["sol"].position_ly, stars["alpha-cen"].position_ly)
    assert abs(dist - 4.37) < 0.05


def test_universe_deterministic_per_seed() -> None:
    assert build_universe(7)[1] == build_universe(7)[1]
    assert build_universe(7)[1] != build_universe(8)[1]


def test_star_assignment_covers_every_catalog_star() -> None:
    """Bug fix 2026-12-03: the birth-order heuristic skipped stars and
    stranded grandchildren as 'local'. The modulo assignment must give
    EVERY child a star and must cover the whole catalog with the children
    three roots actually build."""
    from vnp_sim.units.my_bot import Bot

    sim = _sim(bots=0)
    intel = sim._intel
    stars = [str(s["id"]) for s in intel["stars"]]
    others = [s for s in stars if s != "sol"]
    targets: set[str] = set()
    # Reproduce the real build pattern: uneven children per root (4/8/9).
    for root in range(1, 4):
        for k in range(1, 10):
            ship_id = f"probe-{root:02d}-c{k}"
            bot = Bot(ship_id=ship_id, intel=intel,
                      rng=DeterministicRng(None), genome=None)
            o = {"ships_total": 3 + 9, "tick": 0,
                 "ship": {"star": "sol", "planet": "x", "gen": 2}}
            bot._assign_role(o)
            assert bot.role == "pioneer"
            assert bot.target_star in others
            if k <= (4 if root == 1 else 8 if root == 2 else 9):
                targets.add(bot.target_star)
    assert targets == set(others)  # no star left without a probe
    # Grandchildren (2nd wave): also pioneers, aimed at OTHER stars.
    bot = Bot(ship_id="probe-01-c1-c1", intel=intel,
              rng=DeterministicRng(None), genome=None)
    o = {"ships_total": 25, "tick": 0,
         "ship": {"star": "barnard", "planet": "x", "gen": 3}}
    bot._assign_role(o)
    assert bot.role == "pioneer"
    assert bot.target_star != "barnard" and bot.target_star in others
