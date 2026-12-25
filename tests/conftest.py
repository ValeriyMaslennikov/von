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
    # B-2/N32 (dated reason): the tank shares moved [0.85, 0.15] ->
    # [0.25, 0.75]. With LIVE per-stage tanks the child LANDS on its BUS
    # stage alone (Q1; no cross-feed ever moves the ion stage's propellant
    # into the bus tank), so the bus tank's design share must be able to
    # hold the landing pool: at 0.15 the mutated child's bus cap sits far
    # under its honest landing ticket -- a born-dead fleet slot, exactly
    # the child_stranded class the birth guarantee exists to refuse. The
    # window [0.60, 0.75] of bus shares keeps the FIRST build attempt
    # passing (the deterministic a1 mutation draw) -- the child keeps the
    # pinned 2-stage ion-cruise/NTP-bus architecture, stage 0 still the
    # ion cruise; only the tank split follows the physics now.
    "stage_fuel_frac": [0.25, 0.75],
    # B-1 (canon §21.4, 2026-12-49; the dated rotation): NEW DESIGNS
    # REQUIRE A SUBSTANCE -- the kinds-less designed proposal now refuses
    # the birth with design_requires_substance (the historical silent
    # storable auto-substitution was the free-universal-resource the
    # owner banned). The reference blueprint DECLARES the deliberate
    # legacy choice explicitly: storable tanks (the EXPLICIT declaration
    # is honored -- kind_stock('storable') == the pool on a uniform
    # mother, so the birth keeps the exact pre-B-1 plain-channel books;
    # the real kinded children have their own _kinds fixtures with
    # pumped mothers in the substance corpus).
    "stage_tank_kinds": ["storable", "storable"],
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
            parent.set_tanks(parent.fuel_cap_kg)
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
