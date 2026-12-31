"""N72-B pins: the conformance battery of the H1-designed CAMPAIGN
PREREGISTRATION (docs/prereg/PREREG-H1-DESIGNED-CAMPAIGN.md) -- the
document of record registered BEFORE any campaign data exists (PLAN.md
decision-table row 22: the designed-class birth evidence -> THIS prereg ->
the campaign).

The prereg discipline (TEMPLATE.md): criteria fixed BEFORE data; no
post-hoc criteria edits; surprises go to a marked "post-hoc observations"
section; a negative result is a result of equal quality. This battery
pins the DOCUMENT, never the physics -- no sim runs anywhere, just plain
string parsing on the file (the house "simple honest pins" style):

- the 13 mandatory section headings (TEMPLATE sections 1-12 + the dated
  pre-data addendum, the PREREG-H2-CAMPAIGN1 section 13 pattern);
- the code constants the doc cites BY SYMBOL AND VALUE (the drift pin:
  if vnp_sim/units/my_bot.py ever changes DESIGN_MISSION_DV_KMS /
  CHILD_FUEL_SHARE / FLEET_LIMIT, the doc's citation goes stale and this
  battery FORCES the re-registration instead of silently drifting);
- the seed protocol: the fresh campaign grid 4300-4305 declared as a
  list, parsed out of the doc, and arithmetically disjoint from the
  measurement seeds (the n71 diagnostic 4200/4201 + the N72-A
  birth-horizon sweep 4200-4203 -- measurement seeds are never reused
  for the campaign);
- the 500-year window registered in BOTH the horizon section (7) and the
  run manifest (11: --years 500);
- the uniform CONTROL arm present in the groups section (4) and in the
  manifest commands (11: --fleet designed AND --fleet uniform);
- zero unfilled placeholders (no TODO, no XXX, no "?" holes, no the
  fullwidth brackets);
- the interpretation thresholds (10) carrying CONCRETE integer values
  (the confirm >=4/6 clause, the refute >=2 clauses, the
  stranded_in_orbit cluster operationalization);
- the dated addendum (13) carrying the N72-A marker line and the n71
  registered numbers ONLY (fit_for_campaign=True at 50/300 years,
  births=0 at 300 y) -- the horizon number itself is NOT invented here
  (the orchestrator appends it as a dated addendum after the N72-A
  measurement, before the campaign starts).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")

import vnp_sim.units.my_bot as my_bot

PREREG = Path("docs/prereg/PREREG-H1-DESIGNED-CAMPAIGN.md")

# The code constants the prereg cites by symbol (my_bot.py: the bot's own
# child-design dv floor, the child fuel endowment share, the population
# ceiling). The battery re-reads them from the tree so a doc/code split
# is a FAILURE, never a silent drift.
_CITED_CONSTANTS = (
    ("DESIGN_MISSION_DV_KMS", my_bot.DESIGN_MISSION_DV_KMS),
    ("CHILD_FUEL_SHARE", my_bot.CHILD_FUEL_SHARE),
    ("FLEET_LIMIT", my_bot.FLEET_LIMIT),
)

# The Russian prereg heading marker (the prereg house language) matched
# without carrying Cyrillic literals in this English-source file.
_CYRILLIC = "[\u0410-\u042f\u0430-\u044f\u0451\u0401]"
_GE = "\u2265"  # the >= glyph the prereg's thresholds use


def _doc() -> str:
    """The prereg text -- the battery never runs anything, it reads it."""
    assert PREREG.exists(), f"the prereg is missing: {PREREG}"
    return PREREG.read_text(encoding="utf-8")


def _section(text: str, num: int) -> str:
    """The full '## N. ...' block of mandatory section `num`."""
    m = re.search(rf"^## {num}\..*?(?=^## \d+\.|\Z)", text, re.M | re.S)
    assert m, f"mandatory section {num} of the prereg is missing"
    return m.group(0)


def test_the_thirteen_mandatory_sections_exist() -> None:
    """TEMPLATE.md sections 1-12 + the dated pre-data addendum (13)."""
    text = _doc()
    for num in range(1, 13):
        assert re.search(rf"^## {num}\.", text, re.M), \
            f"mandatory section {num} is missing"
    m = re.search(r"^## 13\..*", text, re.M)
    assert m, "the dated pre-data addendum (section 13) is missing"
    # the addendum heading is RUSSIAN -- the prereg house language
    assert re.search(_CYRILLIC, m.group(0))


def test_the_campaign_report_convention_is_declared() -> None:
    """The campaign report path is declared (the report itself is written
    only AFTER the campaign -- never before the data exists)."""
    text = _doc()
    assert "reports/EXP-H1-DESIGNED-CAMPAIGN1.md" in text


@pytest.mark.parametrize(("symbol", "value"), _CITED_CONSTANTS)
def test_the_cited_constants_match_the_tree(symbol: str, value: float) -> None:
    """The doc cites every constant BY SYMBOL with the TREE's value on
    the same line -- the anti-drift pin (re-register, never relax)."""
    text = _doc()
    lines = [ln for ln in text.splitlines() if symbol in ln]
    assert lines, f"the prereg never cites the symbol {symbol}"
    cited = [
        float(n)
        for ln in lines
        for n in re.findall(r"\d+(?:\.\d+)?", ln)
    ]
    assert any(abs(n - float(value)) < 1e-9 for n in cited), (
        f"the prereg cites {symbol} but never its tree value {value!r}"
    )


def test_the_seed_grid_is_fresh_and_disjoint_from_measurement_seeds() -> None:
    """6 fresh seeds 4300-4305, declared as a list and parsed out of the
    doc; the measurement seeds (n71 diagnostic 4200/4201 + the N72-A
    sweep 4200-4203) are named and the grids are DISJOINT by arithmetic."""
    text = _doc()
    grid = re.search(r"4300,\s*4301,\s*4302,\s*4303,\s*4304,\s*4305", text)
    assert grid, "the prereg does not declare the 4300..4305 grid as a list"
    campaign = [int(t) for t in re.findall(r"\d{4}", grid.group(0))]
    measure = re.search(r"4200,\s*4201,\s*4202,\s*4203", text)
    assert measure, "the prereg does not name the measurement seeds"
    measured = [int(t) for t in re.findall(r"\d{4}", measure.group(0))]
    assert campaign == [4300, 4301, 4302, 4303, 4304, 4305]
    assert measured == [4200, 4201, 4202, 4203]
    assert set(campaign).isdisjoint(measured)
    # the disjointness is DECLARED in the randomization section, next to
    # the measurement seeds it avoids (the N72-A sweep is named there)
    s5 = _section(text, 5)
    assert "N72-A" in s5 and "4300" in s5 and "4200" in s5


def test_the_500_year_window_is_registered_in_horizon_and_manifest() -> None:
    """The window appears in section 7 (the horizon rationale) AND in the
    section 11 manifest commands (--years 500 on both arms)."""
    text = _doc()
    assert "500" in _section(text, 7)
    s11 = _section(text, 11)
    assert "--years 500" in s11
    assert "--seed-base 4300" in s11 and "--seeds 6" in s11


def test_the_uniform_control_arm_is_registered() -> None:
    """The honest baseline: the uniform CONTROL arm rides section 4
    (groups) and the manifest commands (--fleet designed AND --fleet
    uniform -- the paired design, one command per arm)."""
    text = _doc()
    assert "uniform" in _section(text, 4)
    s11 = _section(text, 11)
    assert "--fleet designed" in s11
    assert "--fleet uniform" in s11
    assert "--arm all" in s11  # the policy fixed identical in both arms


def test_no_unfilled_placeholders_remain() -> None:
    """A document of record: zero TODO/XXX markers, zero "?" holes, zero
    fullwidth placeholder brackets."""
    text = _doc()
    for marker in ("TODO", "XXX", "\u3010", "?"):
        assert marker not in text, f"placeholder marker {marker!r} found"


def test_the_interpretation_thresholds_are_concrete() -> None:
    """Section 10 carries concrete INTEGER thresholds fixed before data:
    the confirm clause (>=4/6 seeds alive), the refute clauses (>=2 dead
    seeds / the stranded_in_orbit cluster), the activity clause (>=1
    landing per seed) -- all on the registered primary survived_500."""
    s10 = _section(_doc(), 10)
    assert f"{_GE}4/6" in s10
    assert f"{_GE}2" in s10
    assert f"{_GE}1" in s10
    assert "stranded_in_orbit" in s10
    assert "survived_500" in s10


def test_the_dated_addendum_carries_the_n72a_marker_and_n71_only() -> None:
    """Section 13: the n71 registered numbers ONLY (the fit gates at both
    windows + births=0 at 300 y) + the marked N72-A line that names
    reports/night-72.md -- the horizon number itself is never invented in
    the prereg (the orchestrator appends the dated addendum)."""
    s13 = _section(_doc(), 13)
    assert "N72-A" in s13
    assert "reports/night-72.md" in s13
    assert "fit_for_campaign" in s13
    assert "births=0" in s13
    assert "300" in s13
