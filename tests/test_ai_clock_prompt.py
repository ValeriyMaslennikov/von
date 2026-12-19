"""N24 (TZ-AI-MULTIAGENT): the agent's clock and the prompt variants.

- the clock block: present, honest (tick/years/cadence/sim_date), and
  carries the DELIVERY history (dt grows between observation cycles);
- the prompt file: TWO self-contained variants (full + compact), both
  naming the transmit action, the clock block, the inbox and the radio
  rules; the loader refuses unknown variants; the legacy single-marker
  layout still loads.
"""

from __future__ import annotations

import pytest

from vnp_sim.ai.manual import (
    PROMPT_MARKER,
    PROMPT_MARKER_COMPACT,
    PROMPT_MARKER_LEGACY,
    PROMPT_VARIANTS,
    build_prompt_package,
    extract_envelope,
    load_system_prompt,
)
from vnp_sim.ai.protocol import build_observation
from vnp_sim.universe.sim import SimState


@pytest.fixture()
def sim() -> SimState:
    s = SimState.create(seed=42)
    s.spawn_ship("P-1", "sol", "sol-p1", is_bot=False)
    return s


# ---------------- the clock block ----------------


def test_clock_block_tells_the_pilot_what_time_it_is(sim: SimState) -> None:
    obs = build_observation(sim, sim.ships["P-1"])
    clock = obs["clock"]
    assert clock["tick"] == sim.tick
    assert clock["tick_seconds"] == 60
    assert clock["ticks_per_year"] == 525_600
    assert clock["decision_cadence_ticks"] == 60
    assert clock["sim_date"].startswith("Y0 SOL000 ")
    # the FIRST package has no history: dt is honestly zero
    assert clock["dt_ticks_since_last_observation"] == 0


def test_clock_dt_grows_between_observation_cycles(sim: SimState) -> None:
    build_observation(sim, sim.ships["P-1"])  # mark t0
    sim.step(120)  # two sim-hours of world time
    obs = build_observation(sim, sim.ships["P-1"])
    assert obs["clock"]["dt_ticks_since_last_observation"] == 120
    assert obs["clock"]["tick"] == sim.tick
    sim.step(240)
    obs = build_observation(sim, sim.ships["P-1"])
    assert obs["clock"]["dt_ticks_since_last_observation"] == 240
    # published at 5 decimals -- the same precision the panel shows
    assert obs["clock"]["years"] == pytest.approx(
        round(sim.tick / 525_600, 5)
    )


def test_clock_calendar_is_the_si_convention(sim: SimState) -> None:
    sim.step(525_600 + 1440 * 2 + 61)  # 1 year + 2 sols + 1h1m
    obs = build_observation(sim, sim.ships["P-1"])
    assert obs["clock"]["sim_date"] == "Y1 SOL002 01:01"


# ---------------- the two prompt variants ----------------


def test_both_markers_exist_in_the_prompt_file() -> None:
    raw = (load_system_prompt.__globals__["DEFAULT_PROMPT_PATH"]).read_text(
        encoding="utf-8"
    )
    assert PROMPT_MARKER in raw
    assert PROMPT_MARKER_COMPACT in raw


def test_full_variant_self_contained_and_carries_the_radio() -> None:
    full = load_system_prompt(variant="full")
    assert PROMPT_MARKER not in full
    assert PROMPT_MARKER_COMPACT not in full
    for needle in ("transmit", "clock", "inbox", "comms", "dt_ticks",
                   "link_too_long", "no_solid_surface",
                   # N25 (TZ-AI-MULTIAGENT section 6): the honest-leftover
                   # vocabulary -- the isru time batch, both ascent tickets,
                   # the lab bridge cycle; hold_kg is the recall argument
                   # the dispatcher really reads (the old table said kg).
                   "isru", "refine_ready_kg", "ascent_fuel_partial_kg",
                   "can_ascend_partial", "lab_cycle", "hold_kg",
                   # N27-C (program stage 5): the engineering card -- the
                   # stage-verb legality mirror, the per-book spent read
                   # and the maintenance price card.
                   "stage_verbs", "spent", "maintenance", "no_hold_space",
                   # N28-B (night-27 honest-leftovers item 5): the carried
                   # leg of the spent-stage cycle -- the card allows
                   # recycling a detached-but-kept spent stage too.
                   "`carried`-ступени", "к нижней книге стека"):
        assert needle in full, f"full prompt lost {needle!r}"
    # the vocabulary: every ACTION_TYPES entry is named
    from vnp_sim.ai.protocol import ACTION_TYPES
    for atype in ACTION_TYPES:
        assert atype in full, f"full prompt lost the action {atype!r}"


def test_compact_variant_is_a_tight_self_sufficient_contract() -> None:
    compact = load_system_prompt(variant="compact")
    assert PROMPT_MARKER_COMPACT not in compact
    full = load_system_prompt(variant="full")
    assert len(compact) < len(full) / 2
    # the same essentials, none dropped:
    for needle in ("transmit", "clock", "inbox", "last_result",
                   "travel_to_planet", "recycle_scrap", "drone_send",
                   "build", "refit", "perceive|plan|act|reflect",
                   # N25: the same honest-leftover vocabulary, compact form
                   "isru", "ascent_fuel_partial_kg", "lab_cycle",
                   "hold_kg",
                   # N27-C: the engineering card, compact form
                   "stage_verbs", "spent", "maintenance",
                   # N28-B: the carried leg, compact form
                   "`carried`-ступень"):
        assert needle in compact, f"compact prompt lost {needle!r}"


def test_variant_vocabulary_is_enumerated() -> None:
    assert PROMPT_VARIANTS == ("full", "compact")


def test_unknown_variant_refuses_loudly() -> None:
    with pytest.raises(ValueError, match="вариант промпта"):
        load_system_prompt(variant="mega")


def test_legacy_single_marker_layout_still_loads(tmp_path) -> None:
    """A pre-N24 prompt file (one marker, no second section) still works."""
    legacy = tmp_path / "prompt.md"
    legacy.write_text(
        f"header comment\n===== {PROMPT_MARKER_LEGACY} =====\n# контракт\n\n"
        "Ты — ИИ зонда. Отвечай одним JSON.\n",
        encoding="utf-8",
    )
    text = load_system_prompt(legacy, variant="full")
    assert "ИИ зонда" in text and "=====" not in text


def test_package_carries_the_variant(sim: SimState) -> None:
    """The paste-ready package embeds the CHOSEN variant verbatim."""
    ship = sim.ships["P-1"]
    obs = build_observation(sim, ship)
    compact = load_system_prompt(variant="compact")
    package = build_prompt_package(compact, obs)
    assert "КОМПАКТ" in package
    assert '"clock"' in package and '"tick"' in package
    # the observation is valid JSON inside the package -> an envelope round
    # trip still parses through the forgiving extractor
    env = extract_envelope(
        package[package.index("# ТЕКУЩЕЕ НАБЛЮДЕНИЕ"):] + '\n{"protocol": 1}'
    )
    assert env["protocol"] == 1
