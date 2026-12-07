"""P1-T1: SI time registry — the single home of the sim-time constants.

Acceptance (phase_plan_1_3.md P1-T1): the literal 525600 exists exactly once in
the package (the definition in core/si.py); consumers import instead of
redefining; the arithmetic of the calendar convention closes; the re-exports
match; the external bot's POLLS_PER_YEAR is unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path

from vnp_sim.core import si
from vnp_sim.units import my_bot
from vnp_sim.universe import catalog

PKG = Path(__file__).resolve().parents[1] / "vnp_sim"


def test_time_constant_values() -> None:
    assert si.TICK_SECONDS == 60
    assert si.YEAR_DAYS == 365
    assert si.SOL_TICKS == 1440
    assert si.TICKS_PER_YEAR == 525_600
    assert si.DECIDE_EVERY_TICKS == 60


def test_calendar_arithmetic_closes() -> None:
    # 1 tick = 1 sim-minute -> a 365-day year of 24-hour days:
    assert si.TICKS_PER_YEAR == si.YEAR_DAYS * 24 * 60
    # one sol is one 24-hour day of minutes:
    assert si.SOL_TICKS == 24 * 60


def test_single_definition_site() -> None:
    """The literal must live exactly once inside the package (acceptance)."""
    pattern = re.compile(r"\b525[_]?600\b")
    hits: list[str] = []
    for path in sorted(PKG.rglob("*.py")):
        if pattern.search(path.read_text(encoding="utf-8")):
            hits.append(path.relative_to(PKG).as_posix())
    assert hits == ["core/si.py"], f"525600 leaked into: {hits}"


def test_consumers_import_not_redefine() -> None:
    # universe.catalog re-exports (no literal left), world and the bot import.
    assert catalog.TICKS_PER_YEAR == si.TICKS_PER_YEAR
    from vnp_sim.world import state as world_state

    assert world_state.TICKS_PER_YEAR == si.TICKS_PER_YEAR
    assert my_bot.TICKS_PER_YEAR == si.TICKS_PER_YEAR


def test_my_bot_polls_per_year_unchanged() -> None:
    # POLLS_PER_YEAR must be bit-identical to the pre-refactor value 8760.
    assert my_bot.POLLS_PER_YEAR == si.TICKS_PER_YEAR // 60 == 8_760


def test_class_c_register_covers_the_audit() -> None:
    register = si.CLASS_C_REGISTER
    assert len(register) >= 6
    for key, value in register.items():
        assert value.strip(), f"empty class-C entry: {key}"
        assert "audit" in value, f"class-C entry without audit reference: {key}"
    # The warp freeze entry names the PHASE 2 lifting condition:
    assert "ANALYTIC_WARP" in register["warp-freeze"]
