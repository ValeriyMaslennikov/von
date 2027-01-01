"""GEO-C3 (TZ-PLANETARY-GEOLOGY PART XXI section 71, night 74): the
NATURAL-PLANET autonomous-mission qualification battery.

The section's demands:
* 71.1 -- the through scenarios on NATURALLY generated planets: nothing
  is placed under the base, no coordinates are handed to the agent. The
  GEO-7 scenario worlds ARE natural generations (the causal generator with
  the Class-anchor invariants -- build_world refuses non-empty foreign
  invariants; the worlds' own typed maps and stratigraphy come from the
  SAME generation path the real universe uses). The real Bot
  (units/my_bot.py) is the ONLY decision-maker of the autonomous phase
  (the run_experiment precedent: the harness never proposes); the agent
  runs the full cycle -- arrive, survey, land, prospect, mine, haul --
  and the 10-sim-year record is the honest outcome, successful AND
  unsuccessful alike.
* 71.2 -- the leak control: the distilled record carries OBSERVABLE run
  data only; the typed truth never rides the closed-gate record.
* 71.3 -- the fleet-level planet-choice seam: the my_bot launch policy
  picks the planet by the bot's OWN facts (the richest measured world
  wins, the bad-target discipline holds, the choice is deterministic);
  the development outcomes of the chosen vs the rejected world are the
  two natural missions pinned here (the successful rich world closes the
  fuel cycle; the rejected deficient world never does -- the honest
  fleet-level through-link this battery owns).

The records are DETERMINISTIC: same (scenario, seed, profile) -> the same
record to the last float (pinned by re-running).
"""

from __future__ import annotations

import dataclasses

from vnp_sim.units import my_bot
from vnp_sim.universe.geo_scenarios import AUTONOMOUS_YEARS, run_experiment

#: The autonomous-only runs (no operator phase: the agent alone).
OPTS = {"operator_years": 0.0}


def _iron() -> "object":
    return run_experiment("iron-rich", **OPTS)


def _insufficient() -> "object":
    return run_experiment("insufficient", **OPTS)


# ---------------------------------------------------------------------------
# 71.1 -- the natural successful mission
# ---------------------------------------------------------------------------


def test_the_natural_successful_mission() -> None:
    """The natural IRON-RICH world, the agent alone, 10 sim years: the
    bot's own survey -> landing commit -> prospecting -> mining -> haul
    chain (NO prepared deposits, NO handed coordinates -- the world's own
    typed map decides what the mission finds). The successful outcome:
    landings, real mined mass, and the LOX/LH2 rover-fuel line CLOSES
    (FUEL_SYNTHESIZED -- the fuel cycle works on the rich ground); the
    fleet stays alive (died False)."""
    r = _iron()
    assert abs(r.years - AUTONOMOUS_YEARS["iron-rich"]) <= 0.5  # the stride-rounded horizon
    assert r.landings >= 1
    assert r.mined_ops > 0 and r.mined_kg > 0.0
    assert r.rover_fuel_ops == 1  # the fuel line closed exactly once
    assert r.propellant_kg > 0.0
    assert r.died is False
    # the world's own kinds (the honest haul): the rich ground's parcels
    assert set(r.mined_kinds) == {"regolith", "silicates"}


# ---------------------------------------------------------------------------
# 71.1 -- the natural UNSUCCESSFUL mission (the valid outcome)
# ---------------------------------------------------------------------------


def test_the_natural_unsuccessful_mission() -> None:
    """The natural INSUFFICIENT world (the honest resource-deficient
    anchor): the agent runs the SAME autonomous cycle -- it surveys,
    COMMITS landings, attempts mining -- but the world refuses honestly
    (the no_ore refusals are the world's own verdicts) and the fuel
    cycle NEVER closes (rover_fuel_ops == 0: the LOX/LH2 line cannot run
    on the deficient ground), no materials, no reproduction. The
    unsuccessful mission is a VALID outcome: nothing invented for the
    probe's convenience, the record is the honest failure."""
    r = _insufficient()
    assert r.landings >= 1  # the agent committed to the ground
    assert r.mined_ops > 0  # the honest attempts happened
    assert r.mined_kg > 0.0
    assert r.refusals.get("no_ore", 0) > 0  # the world's own refusals
    assert r.refusals.get("cell_depleted", 0) > 0  # the honest depletion
    assert r.rover_fuel_ops == 0  # the fuel line NEVER closed
    assert r.materials == {} and r.parts == {}
    assert r.children == 0  # no reproduction on the deficient ground
    assert r.died is False  # the probe survives; the DEVELOPMENT failed


# ---------------------------------------------------------------------------
# 71.2 -- the leak control on the natural records
# ---------------------------------------------------------------------------


def test_the_natural_record_leaks_no_truth() -> None:
    """The distilled record carries OBSERVABLE run data only: the
    dataclass's own field vocabulary holds no typed-truth field (no
    rock_mass/ore_share/carrier/depth book ever rides the record), and
    under the default profile (the shipped gates closed) the typed
    deposit classes NEVER leak into the record (mined_dtypes empty -- the
    typed vocabulary is a gated book, not a public observation)."""
    for r in (_iron(), _insufficient()):
        fields = {f.name for f in dataclasses.fields(r)}
        truthish = {
            "rock_mass_kg", "ore_share", "carriers", "depth_top_m",
            "contained_mass_kg", "recoverable_mass_kg", "grade_wt",
            "dtype", "did", "geological_kg",
        }
        assert not (fields & truthish)
        assert r.mined_dtypes == {}  # the typed classes stay gated


# ---------------------------------------------------------------------------
# 71.3 -- the fleet-level planet choice (the my_bot launch policy)
# ---------------------------------------------------------------------------


class _PolicyStub:
    """The real policy on controlled inputs: the harness carries the
    REAL my_bot.Bot._launch_planet method over the bot's OWN fact
    structure (by_star/bad_targets/target_star) -- no decision is
    substituted, the policy itself is under test."""

    def __init__(self, planets, bad=None):
        self.target_star = "sol"
        self.by_star = {"sol": planets}
        self.bad_targets = bad or {}


def test_the_fleet_level_planet_choice_policy() -> None:
    """The fleet-level seam (the geo13-mission step-2 registered mapping):
    the bot's launch policy picks the planet by ITS OWN measured facts --
    the richest known world wins deterministically; a world with two
    failed verdicts is honestly skipped (the bad-target discipline); the
    choice never reads the truth side. The through-link's two
    development outcomes are the two natural missions pinned above: the
    chosen rich world closes the fuel cycle; the rejected deficient
    world never does."""
    rich = {"id": "rich-world", "rich": 0.9}
    poor = {"id": "deficient-world", "rich": 0.1}
    # the richest wins, deterministically (the tie-break: the id order)
    assert my_bot.Bot._launch_planet(
        _PolicyStub([poor, rich]), None) == "rich-world"
    assert my_bot.Bot._launch_planet(
        _PolicyStub([rich, poor]), None) == "rich-world"
    # the bad-target discipline: two honest failures exclude the world
    assert my_bot.Bot._launch_planet(
        _PolicyStub([rich, poor], bad={"rich-world": 2})) == "deficient-world"
    # one failure does not exclude yet (the honest second chance)
    assert my_bot.Bot._launch_planet(
        _PolicyStub([rich, poor], bad={"rich-world": 1})) == "rich-world"
    # no known world -> the honest decline (None, never a guess)
    assert my_bot.Bot._launch_planet(_PolicyStub([]), None) is None


# ---------------------------------------------------------------------------
# The determinism of the natural records
# ---------------------------------------------------------------------------


def test_the_natural_records_are_deterministic() -> None:
    """Same (scenario, seed, profile) -> the same record to the last
    float: the natural mission is a function of the world and the agent,
    never of the clock (the save/replay contract of the mission
    machinery)."""
    a = _iron()
    b = _iron()
    assert dataclasses.asdict(a) == dataclasses.asdict(b)
