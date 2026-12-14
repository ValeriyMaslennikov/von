"""ENV-1 (TZ-SIM-DEEPENING §7): the deterministic stochastic environment.

Pinned here (formulas were FIXED BEFORE CODE -- the TZ §7 block):
- the GATE CLOSED default: no ledger is ever built, no draw is consumed and
  no number changes -- the exact table flux/temperature, the exact legacy
  chain flux (the witness hash pins this path);
- the SAME SEED produces BYTE-IDENTICAL weather: two ledgers replay the
  same sequence and a pickled ledger resumes from its exact draw state
  (the fixed per-sol draw order: storm marker first, cold marker second);
- the martian-analog bands hold: storm depth 0.45..0.85 (the flux
  multiplier 0.15..0.55), cold delta -70..-30 C, durations in the observed
  ranges, and the frequencies sit in the Poisson band around the pinned
  rates (1.5 storms / 1.0 cold wave per LOCAL year);
- the events reach the UNITS and the TELEMETRY: the stepwise world's
  sun_flux/temperature_c carry the weather (charging, panel dose, thermal
  wear and the snapshots all consume those fields);
- the fleet feels it at the station: a LANDED/ORBITING ship's chain flux
  sags in a storm (the pacing and the Э8 supply with it), a TRANSIT ship
  carries no local weather;
- the weather stream is INDEPENDENT of the surface stream: the ledger
  draws from stream_seed(seed, "env:<pid>") and never consumes the
  "surface:<pid>" draws the terrain/units own.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.world import weather as weather_mod
from vnp_sim.world.environment import temperature_c
from vnp_sim.world.state import WorldState
from vnp_sim.world.weather import (
    COLD_DELTA_MAX,
    COLD_DELTA_MIN,
    COLD_DUR_SOL_MAX,
    COLD_DUR_SOL_MIN,
    DUST_DEPTH_MAX,
    DUST_DEPTH_MIN,
    DUST_DUR_SOL_MAX,
    DUST_DUR_SOL_MIN,
    WeatherLedger,
)

SEED = 20261214
PERIOD_DAYS = 300.0  # a 300-sol local year for fast statistics


def _storm_sols(led: WeatherLedger, sols: int) -> list[int]:
    out = []
    for s in range(sols):
        if led.at(s).storm:
            out.append(s)
    return out


def _cold_sols(led: WeatherLedger, sols: int) -> list[int]:
    return [s for s in range(sols) if led.at(s).cold]


# --- the gate-closed identity ---------------------------------------------------


def test_gate_closed_is_byte_identical():
    assert weather_mod.ENV_STOCH is False  # the default (the witness path)
    w = WorldState(RngRegistry(SEED))
    w._advance_environment(7777)
    assert w.weather_now() is None  # no ledger exists on the closed gate
    w2 = WorldState(RngRegistry(SEED))
    w2._advance_environment(7777)
    assert w2.sun_flux == w.sun_flux and w2.temperature_c == w.temperature_c


def test_gate_closed_chain_flux_is_the_exact_formula():
    from vnp_sim.engineering.fleet_design import local_flux_w_m2
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["X-1"]
    planet = sim.planet("sol-p1")
    star = sim.stars[planet.star_id]
    raw = local_flux_w_m2(star.luminosity_solar, planet.a_au)
    assert sim._chain_flux(ship) == raw  # no weather, no drift
    assert getattr(sim, "_env_weather", None) is None  # nothing cached


# --- determinism (the acceptance: same seed -> byte-identical weather) -----------


def test_same_seed_same_weather_byte_identical():
    a = WeatherLedger(SEED, "p", PERIOD_DAYS)
    b = WeatherLedger(SEED, "p", PERIOD_DAYS)
    for s in range(2000):
        wa, wb = a.at(s), b.at(s)
        assert (wa.flux_mult, wa.temp_delta_c, wa.storm, wa.cold) == (
            wb.flux_mult, wb.temp_delta_c, wb.storm, wb.cold,
        )


def test_pickle_resume_is_identical():
    a = WeatherLedger(SEED, "p", PERIOD_DAYS)
    full = [a.at(s) for s in range(2000)]
    cut = WeatherLedger(SEED, "p", PERIOD_DAYS)
    for s in range(1234):
        cut.at(s)
    cut = pickle.loads(pickle.dumps(cut))
    for s in range(1234, 2000):
        w = cut.at(s)
        assert (w.flux_mult, w.temp_delta_c) == (
            full[s].flux_mult, full[s].temp_delta_c,
        )


def test_weather_stream_is_independent_of_the_surface_stream():
    # the env stream key differs from the surface stream key, so the weather
    # never consumes the terrain/unit draws (the mapgen sequences stand)
    assert stream_seed(SEED, "env:p") != stream_seed(SEED, "surface:p")
    g1 = generator(stream_seed(SEED, "surface:p"))
    first = g1.random()
    WeatherLedger(SEED, "p", PERIOD_DAYS).at(999)  # the weather draws freely
    g2 = generator(stream_seed(SEED, "surface:p"))
    assert g2.random() == first  # the surface stream is untouched


# --- the martian-analog bands and frequencies -------------------------------------


def test_event_amplitudes_within_the_fixed_bands():
    led = WeatherLedger(SEED, "p", PERIOD_DAYS)
    for s in range(4000):
        w = led.at(s)
        if w.storm:
            assert DUST_DEPTH_MIN <= 1.0 - w.flux_mult <= DUST_DEPTH_MAX
        else:
            assert w.flux_mult == 1.0
        if w.cold:
            assert COLD_DELTA_MIN <= w.temp_delta_c <= COLD_DELTA_MAX
        else:
            assert w.temp_delta_c == 0.0

def test_event_durations_within_the_fixed_bands():
    sols = 6000

    def _runs(flags: list[bool]) -> list[int]:
        runs, cur = [], 0
        for f in flags:
            if f:
                cur += 1
            elif cur:
                runs.append(cur)
                cur = 0
        if cur:
            runs.append(cur)
        return runs

    # a fresh ledger per hazard (the ledger is forward-only: SEQUENTIAL
    # queries on one instance replay the exact sequence)
    storm_led = WeatherLedger(SEED, "p", PERIOD_DAYS)
    storm_flags = [storm_led.at(s).storm for s in range(sols)]
    cold_led = WeatherLedger(SEED, "p2", PERIOD_DAYS)
    cold_flags = [cold_led.at(s).cold for s in range(sols)]
    for r in _runs(storm_flags):
        assert DUST_DUR_SOL_MIN <= r <= DUST_DUR_SOL_MAX
    for r in _runs(cold_flags):
        assert COLD_DUR_SOL_MIN <= r <= COLD_DUR_SOL_MAX


def test_frequencies_sit_in_the_poisson_band():
    # 100 local years: 1.5 storms/yr and 1.0 cold waves/yr (the pinned
    # rates); the Poisson process must land inside a generous +-40% band
    # (a deterministic stream, not a fit: the band just catches a broken
    # rate or a broken interval arithmetic). ONE FRESH LEDGER PER HAZARD --
    # the ledger is forward-only, a second pass over the same instance
    # would read the cursor state, not the sequence.
    sols = int(100 * PERIOD_DAYS)

    def _events(flags: list[bool]) -> int:
        n, prev = 0, False
        for f in flags:
            if f and not prev:
                n += 1
            prev = f
        return n

    storm_led = WeatherLedger(SEED, "p", PERIOD_DAYS)
    storms = _events([storm_led.at(s).storm for s in range(sols)])
    cold_led = WeatherLedger(SEED, "p2", PERIOD_DAYS)
    colds = _events([cold_led.at(s).cold for s in range(sols)])
    assert 0.6 * 150 <= storms <= 1.4 * 150  # 1.5/yr x 100 yr
    assert 0.6 * 100 <= colds <= 1.4 * 100  # 1.0/yr x 100 yr


# --- the events reach the units and the telemetry ----------------------------------


@pytest.fixture()
def _gate_open(monkeypatch):
    monkeypatch.setattr(weather_mod, "ENV_STOCH", True)
    yield


def _weather_world() -> WorldState:
    w = WorldState(RngRegistry(SEED), env_seed=SEED)
    w.set_weather_period("p", PERIOD_DAYS)
    return w


def test_gate_open_world_has_weather_and_clear_sols_match_the_table(_gate_open):
    w = _weather_world()
    storm_sols = _storm_sols(WeatherLedger(SEED, "p", PERIOD_DAYS), 4000)
    cold_sols = _cold_sols(WeatherLedger(SEED, "p", PERIOD_DAYS), 4000)
    assert storm_sols and cold_sols, "the fixture stream must contain both"
    # NOON of a sol (phase 0.25): the first tick of a sol is midnight, the
    # table flux there is 0 -- every comparison prices the noon tick.
    def _noon(sol: int) -> int:
        return sol * weather_mod.SOL_TICKS + weather_mod.SOL_TICKS // 4

    # a CLEAR sol: the exact table values (the weather is a no-op there)
    clear = next(s for s in range(4000) if s not in storm_sols and s not in cold_sols)
    w._advance_environment(_noon(clear))
    from vnp_sim.world import environment

    f, _ = environment.sun_state_sol(_noon(clear))
    assert f > 0.0
    assert w.sun_flux == f
    assert w.temperature_c == temperature_c(f)
    # a STORM sol: the insolation honestly sags
    s0 = storm_sols[0]
    w._advance_environment(_noon(s0))
    wf = w.weather_now()
    assert wf is not None and wf.storm
    f, _ = environment.sun_state_sol(_noon(s0))
    assert w.sun_flux == pytest.approx(f * wf.flux_mult)
    assert w.sun_flux < f
    # a COLD sol: the temperature shift reaches the field the units consume
    c0 = next(c for c in cold_sols if c not in storm_sols)
    w._advance_environment(_noon(c0))
    f, _ = environment.sun_state_sol(_noon(c0))
    assert w.temperature_c == pytest.approx(temperature_c(f) + w.weather_now().temp_delta_c)


def test_units_charge_less_through_a_storm_sol(_gate_open):
    # two identical worlds; the storm world charges strictly less on the
    # same sol (the charging/dose read the weather-adjusted sun_flux)
    storm_sols = _storm_sols(WeatherLedger(SEED, "p", PERIOD_DAYS), 4000)
    s0 = storm_sols[0]

    w_closed = WorldState(RngRegistry(SEED))
    unit_closed = w_closed.spawn_unit("R-1")
    w_open = WorldState(RngRegistry(SEED), env_seed=SEED)
    w_open.set_weather_period("p", PERIOD_DAYS)
    unit_open = w_open.spawn_unit("R-1")
    # walk the storm sol tick by tick on BOTH worlds (the charge is per tick)
    base = s0 * weather_mod.SOL_TICKS
    noon = base + weather_mod.SOL_TICKS // 4  # the table's flux peak
    for t in range(base + 1, base + weather_mod.SOL_TICKS):
        w_closed.advance(t)
        w_open.advance(t)
    assert w_open.weather_now() is not None and w_open.weather_now().storm
    # at the sol's noon the storm dims the insolation strictly
    w_closed.advance(noon)  # a re-advance of the same tick re-reads weather
    w_open.advance(noon)
    assert w_closed.sun_flux > 0.0  # noon: the table flux is positive
    assert w_open.sun_flux < w_closed.sun_flux
    # the dose integrates the flux with NO cap -> the strict observable
    assert unit_open.panel_dose < unit_closed.panel_dose
    # the banked energy never grows faster in the storm
    assert unit_open.energy_kwh <= unit_closed.energy_kwh


def test_fleet_chain_flux_sags_in_a_storm_and_transit_does_not(_gate_open):
    from vnp_sim.engineering.fleet_design import local_flux_w_m2
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    ship = sim.ships["X-1"]
    ship.state = "LANDED"
    planet = sim.planet("sol-p1")
    star = sim.stars[planet.star_id]
    raw = local_flux_w_m2(star.luminosity_solar, planet.a_au)
    # the sim's own ledger (the env stream of sol-p1) must contain a storm;
    # the STORM LIST comes from a FRESH ledger with the same parameters --
    # the sim's cached ledger is forward-only, enumerating on IT would push
    # the cursor past the storm and the query would read the wrong sol
    probe = WeatherLedger(sim.seed, "sol-p1", sim._env_ledger("sol-p1").year_sols)
    storm_sols = _storm_sols(probe, 20000)
    assert storm_sols, "the fixture planet must see storms"
    s0 = storm_sols[0]
    sim.tick = s0 * weather_mod.SOL_TICKS
    sagged = sim._chain_flux(ship)
    assert sagged < raw  # the storm dims the station's flux
    # the TRANSIT craft carries no local weather (the same sol, raw flux)
    ship.state = "TRANSIT"
    assert sim._chain_flux(ship) == raw


def test_surface_seam_builds_the_ledger_only_when_open(_gate_open):
    from vnp_sim.universe.sim import SimState

    sim = SimState.create(seed=SEED)
    surface = sim.get_surface("sol-p1")
    assert surface.weather_now() is not None  # the seam passed the env seed
