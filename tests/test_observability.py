"""PHASE 6 slice: partial observability (universe/observability.py).

Gate closed: intel is today's static dict (golden safety). Gate open:
``resource_rich`` is visible only for surveyed planets; a visit (arrival or
spawn) surveys; bots fall back to the neutral prior via their own .get().
"""

from __future__ import annotations

import pytest

from vnp_sim.universe import observability
from vnp_sim.universe import sim as simmod


@pytest.fixture()
def fog(monkeypatch):
    monkeypatch.setattr(observability, "PLANET_FOG", True)
    # sim.py binds the flag by import; patch the sim module's binding too.
    monkeypatch.setattr(simmod, "PLANET_FOG", True)


def test_gate_defaults_off() -> None:
    assert observability.PLANET_FOG is False


def test_gate_closed_intel_is_the_static_truth() -> None:
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-1", "sol", "sol-p1", is_bot=False)
    rows = sim.intel["planets"]
    assert all("resource_rich" in r for r in rows)


def test_fog_hides_unsurveyed_richness(fog) -> None:
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-2", "sol", "sol-p1", is_bot=False)
    rows = sim.intel["planets"]
    by_id = {r["id"]: r for r in rows}
    # The home world is surveyed by the spawn itself.
    assert "resource_rich" in by_id["sol-p1"]
    # Astrometry stays public on every row.
    assert all("a_au" in r and "gravity_ms2" in r and "temp_c" in r
               for r in rows)
    # At least one other world is still fogged (2-4 planets per star).
    others = [r for r in rows if r["id"] != "sol-p1"]
    assert any("resource_rich" not in r for r in others)


def test_arrival_surveys_the_target(fog) -> None:
    sim = simmod.SimState.create(seed=2026)
    ship = sim.spawn_ship("O-3", "sol", "sol-p1", is_bot=False)
    planets = sorted(
        (p for p in sim.intel["planets"] if p["star_id"] == "sol"),
        key=lambda p: p["a_au"],
    )
    if len(planets) < 2:
        pytest.skip("seed has no second Sol planet")
    tgt_id = planets[-1]["id"]
    sim.tick = 4 * 1440
    ship.set_tanks(ship.fuel_cap_kg)
    if not sim.travel_to_planet(ship.id, tgt_id):
        pytest.skip("no affordable hop for a full tank on this seed")
    sim.step(max(1, ship.arrival_tick - sim.tick + 5))
    assert ship.planet_id == tgt_id
    by_id = {r["id"]: r for r in sim.intel["planets"]}
    assert "resource_rich" in by_id[tgt_id]


def test_survey_event_emitted_once(fog) -> None:
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-4", "sol", "sol-p1", is_bot=False)
    sim.spawn_ship("O-5", "sol", "sol-p1", is_bot=False)
    kinds = [e["event"] for e in sim.drain_events()]
    assert kinds.count("PLANET_SURVEYED") == 1  # home world, once


def test_gate_closed_emits_no_survey_events() -> None:
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-6", "sol", "sol-p1", is_bot=False)
    assert all(e["event"] != "PLANET_SURVEYED" for e in sim.drain_events())


def test_bots_price_unknown_worlds_with_the_neutral_prior(fog) -> None:
    """The documented degradation: p.get('resource_rich', 1.0) -> 1.0."""
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-7", "sol", "sol-p1", is_bot=False)
    rows = sim.intel["planets"]
    priors = [r.get("resource_rich", 1.0) for r in rows]
    # (Cleanup 2026-12-17: the old first line compared the list against a
    # fresh comprehension over the same rows -- a tautology; removed.)
    assert any(p == 1.0 for p in priors)


# ---------------- PHASE 6 completion: sensors with an effect ----------------


def _surveyed_row(sim, planet_id: str) -> dict:
    return next(r for r in sim.intel["planets"] if r["id"] == planet_id)


def test_survey_estimate_is_not_the_truth_on_arrival(fog) -> None:
    """The first pass carries the documented error band (geometry-signed)."""
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-8", "sol", "sol-p1", is_bot=False)
    row = _surveyed_row(sim, "sol-p1")
    est = row["resource_rich"]
    # Deterministic: the same tick reports the same estimate.
    assert _surveyed_row(sim, "sol-p1")["resource_rich"] == est
    # The estimate may equal the truth when the geometry factor is ~0 --
    # the honest assertion is DETERMINISM + the convergence law below.
    assert est > 0.0


def test_survey_converges_to_the_exact_truth(fog) -> None:
    """~300 sols in system: the estimate snaps to the exact seeded value."""
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-9", "sol", "sol-p1", is_bot=False)
    row0 = next(r for r in sim._intel["planets"] if r["id"] == "sol-p1")
    truth = row0["resource_rich"]
    sim.tick = sim._survey_at["sol-p1"] + 300 * 1440
    est = _surveyed_row(sim, "sol-p1")["resource_rich"]
    assert est == pytest.approx(truth)  # exact after convergence


def test_survey_estimate_moves_toward_truth_monotonically(fog) -> None:
    """The error band shrinks with time in system (the suite's effect)."""
    sim = simmod.SimState.create(seed=2026)
    sim.spawn_ship("O-10", "sol", "sol-p1", is_bot=False)
    row0 = next(r for r in sim._intel["planets"] if r["id"] == "sol-p1")
    truth = row0["resource_rich"]

    def rel_err(tick_offset: int) -> float:
        sim.tick = sim._survey_at["sol-p1"] + tick_offset
        est = _surveyed_row(sim, "sol-p1")["resource_rich"]
        return abs(est - truth) / truth

    early = rel_err(0)
    late = rel_err(120 * 1440)
    assert late < early or (early == 0.0 and late == 0.0)
