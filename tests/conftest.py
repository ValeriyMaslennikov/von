"""Shared pytest fixtures for the VON test suite (night-19 remainder 3).

The designed-child birth channel was copy-pasted into 7 test files (the
"feed the parent until build_child succeeds" loop + the standard ion+NTP
blueprint). ONE copy lives here now (PROJECT_STRUCTURE §2 rule 5: one
artifact = one source); scenario-specific designs pass their own dicts.
"""

from __future__ import annotations

import os

# N24 (TZ-UNIVERSE-REALISM, night 24): the REGRESSION battery runs on the
# LEGACY universe by default. Its 800+ scenarios pin exact numbers
# (fuel tickets at seeded gravities, evo fleets, warp calendars) built on
# the pre-N24 generation; re-deriving every pin against the real Solar
# System is the staged migration registered in the TZ (each test file
# moves when its pins are re-derived on the real data). The REAL universe
# is covered by tests/test_universe_real.py (which clears this flag for
# its own SimState constructions) and by the witness/golden anchors
# (scripts clear the flag at startup). Differential: with this flag the
# pre-N24 witness/golden digests restore byte-identically.
os.environ.setdefault("VON_SOLAR_LEGACY", "1")
# The marker: the anchor scripts (witness/golden) honor an EXPLICIT user
# flag for the differential and only clear the INHERITED battery default.
os.environ.setdefault("VON_SOLAR_LEGACY_FROM_CONFTEST", "1")

import pytest

# The reference designed stack of TZ-STAGE-OBJECTS: an ion cruise stage
# over an NTP bus, dry 300 t, fuel split 0.85/0.15 (the birth guarantee
# reads the bus -- the LAST index -- per §4 п.1).
ION = "electric-ion"
NTP = "nuclear-thermal"
DESIGNED_ION_NTP = {
    "engine": ION,
    "stages": 2,
    "dry_kg": 300_000.0,
    "engines": 2,
    "stage_engines": [ION, NTP],
    "stage_fuel_frac": [0.85, 0.15],
}

# The parent's feed: always enough ore and a full tank, re-fed every
# attempt (build_child may refuse and consume; the honest channel retries).
HOLD_FEED_KG = 2_000_000.0
BUILD_ATTEMPTS = 400


@pytest.fixture
def build_designed_child():
    """Factory: push a parent through the honest birth channel.

    Feeds the parent (hold + full tank) and calls build_child(design)
    until the child lands; returns the CHILD ship object. pytest.fail when
    it never builds -- the acceptance contract changed (a design pinned
    as buildable MUST stay buildable).
    """

    def _build(sim, parent_id, design, *, attempts: int = BUILD_ATTEMPTS):
        parent = sim.ships[parent_id]
        parent.state = "ORBITING"
        for _ in range(attempts):
            parent.hold_kg = HOLD_FEED_KG
            parent.fuel_kg = parent.fuel_cap_kg
            if sim.build_child(parent_id, design=dict(design)):
                return sim.ships[f"{parent_id}-c1"]
        pytest.fail(
            f"the designed child of {parent_id!r} never built "
            "(acceptance changed?)"
        )

    return _build


@pytest.fixture
def designed_child(build_designed_child):
    """Factory: the STANDARD ion-cruise + NTP-bus designed child.

    Same as build_designed_child with the reference blueprint; extra
    genome keys (panels_m2, bus_kw, reactor_blocks, ...) merge in so the
    coherent-design files keep their scenario data local.
    """

    def _make(sim, parent_id: str = "S-1", **extra):
        design = dict(DESIGNED_ION_NTP)
        design.update(extra)
        return build_designed_child(sim, parent_id, design)

    return _make
