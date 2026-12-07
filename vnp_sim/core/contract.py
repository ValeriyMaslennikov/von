"""Surface<->universe boundary contract (instructions §39, direction B; P1-T2).

The two-domain architecture (owner decision 16; architecture_conclusion.md,
owner-approved 2026-12-08) formalizes here: the types the universe domain and
a surface exchange when a planet's truth is attached, time is commanded, and
the surface reports its resource deltas back.

Pure data (contract, not machinery): frozen dataclasses with slots, no rng, no
clocks, no vnp_sim imports at all -- determinism (I-3) and the no-wall-clock
rule (I-5) hold by construction. The layer gate (tests/test_layer_contracts.py)
enforces that core never reaches into universe/gateway; nothing here can leak
domain behavior into the contract.

PHASE 1 wires these types WITHOUT changing behavior (P1-T3 registers a lease
at the ``SimState.get_surface`` seam, bit-identical construction); PHASE 2
starts consuming ``TimeCommand(mode="catch_up")`` for the analytic warp
advancement (P2-T2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

# How the surface's time flows while it holds the lease (§39 decision 16):
# batch = episode/batch stepping (the P0-P1 surface stack), realtime = the
# gateway's paced stepping, analytic = closed-form advancement (PHASE 2+).
TimeMode = Literal["batch", "realtime", "analytic"]

# TimeCommand semantics (§6.2/§6.4): step = exactly one tick; advance = N
# ticks of honest stepwise simulation; catch_up = analytic advancement over N
# ticks with event boundaries (PHASE 2).
CommandMode = Literal["step", "advance", "catch_up"]


@dataclass(frozen=True, slots=True)
class SurfaceLease:
    """A surface's right to exist while its planet is focused (decision 16).

    The lease REGISTERS the truth parameters a surface was built from -- it
    never replaces them (P1-T3: ``get_surface`` validates the seed against the
    lease and rejects a mismatch; the construction itself stays untouched).

    Attributes:
        planet_id: the planet the lease is bound to (non-empty).
        landscape_seed: the exact seed the surface's rng registry was built
            from (``stream_seed(episode_seed, "surface:<planet_id>")``); a
            lease that names a different seed is a contract violation.
        surface_epoch_min: the sim-minute the lease was issued at (>= 0).
        tick_budget: how many surface ticks the holder may advance per lease
            period (> 0; the warp handles stay the fallback budget source).
        time_mode: which time flow the surface runs under.
    """

    planet_id: str
    landscape_seed: int
    surface_epoch_min: int
    tick_budget: int
    time_mode: TimeMode = "batch"

    def __post_init__(self) -> None:
        if not isinstance(self.planet_id, str) or not self.planet_id.strip():
            raise ValueError("planet_id must be a non-empty string")
        if not isinstance(self.landscape_seed, int) or isinstance(
            self.landscape_seed, bool
        ):
            raise ValueError("landscape_seed must be an int")
        if self.landscape_seed < 0:
            raise ValueError(f"landscape_seed must be >= 0, got {self.landscape_seed}")
        if self.surface_epoch_min < 0:
            raise ValueError(
                f"surface_epoch_min must be >= 0, got {self.surface_epoch_min}"
            )
        if self.tick_budget <= 0:
            raise ValueError(f"tick_budget must be > 0, got {self.tick_budget}")
        if self.time_mode not in ("batch", "realtime", "analytic"):
            raise ValueError(f"unknown time_mode: {self.time_mode!r}")


@dataclass(frozen=True, slots=True)
class TimeCommand:
    """How much time to advance, and by which mechanism (§6.2/§6.4).

    Attributes:
        mode: step (exactly one tick), advance (N stepwise ticks) or
            catch_up (analytic advancement over N ticks, event-bounded).
        ticks: the tick count; ``step`` demands exactly 1, every mode demands
            >= 1 (a zero/negative command is a caller bug, not a no-op).
    """

    mode: CommandMode
    ticks: int = 1

    def __post_init__(self) -> None:
        if self.mode not in ("step", "advance", "catch_up"):
            raise ValueError(f"unknown mode: {self.mode!r}")
        if not isinstance(self.ticks, int) or isinstance(self.ticks, bool):
            raise ValueError("ticks must be an int")
        if self.ticks < 1:
            raise ValueError(f"ticks must be >= 1, got {self.ticks}")
        if self.mode == "step" and self.ticks != 1:
            raise ValueError(f"mode='step' demands ticks == 1, got {self.ticks}")


@dataclass(frozen=True, slots=True)
class SurfaceReport:
    """The surface's delta report for one lease period (§39 table; P2-T2).

    Resource deltas of the period plus the two honesty meters: the mass
    ledger residual (must stay ~0 forever, spec 17.1) and the truth state
    hash (the ``truth_fingerprint`` precedent, world/state.py). Events are
    the exact-tick payload dicts the period produced.

    Attributes:
        mined_kg: mass extracted from deposits (>= 0).
        refined_kg: mass processed by refining (>= 0; 0 until PHASE 3).
        built: items produced/builds completed (>= 0).
        wear_h: accrued wear over the period in the surface's wear units
            (>= 0; the surface has no hour meter -- the field name is the
            contract's, the unit is documented per producer).
        leaked_kg: tank leakage booked in the period (>= 0; ship-side
            PHYS-12, surfaces report 0).
        events: the period's event payload dicts (exact-tick stamped).
        mass_balance_error: the ledger residual after the period (finite).
        state_hash: the surface truth hash after the period.
    """

    mined_kg: float = 0.0
    refined_kg: float = 0.0
    built: int = 0
    wear_h: float = 0.0
    leaked_kg: float = 0.0
    events: tuple[dict[str, Any], ...] = field(default=())
    mass_balance_error: float = 0.0
    state_hash: str = ""

    def __post_init__(self) -> None:
        for name in ("mined_kg", "refined_kg", "wear_h", "leaked_kg"):
            value = float(getattr(self, name))
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite, got {value}")
            if value < 0.0:
                raise ValueError(f"{name} must be >= 0, got {value}")
        if not math.isfinite(self.mass_balance_error):
            raise ValueError("mass_balance_error must be finite")
        if self.built < 0:
            raise ValueError(f"built must be >= 0, got {self.built}")
        object.__setattr__(
            self, "events", tuple(dict(ev) for ev in self.events)
        )
