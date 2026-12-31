"""GEO-9 slice 4: the block-panel mining RUNTIME library (TZ-PLANETARY-GEOLOGY
PART XX 59.6/59.8 + 62.1/62.3, night 68).

The slice-3 ``BlockPanel`` (ore_deposits.py, TZ 59.3) described a body's
regular block model; THIS module is the depletion physics that runs on it:

* ``PanelState`` -- the per-body depletion book: every block's REMAINING
  mass plus the drawn total, CLOSED on the panel's rock mass to 1e-9 (a
  violation RAISES -- the mass/chemistry rule; the runtime never invents
  or loses rock). ``draw()`` returns the next FROZEN state; an overshoot
  past the current bench block, a negative bite or a non-closing books
  pair refuses loudly. ``to_facts``/``from_facts`` re-validate the
  closure on load (rot raises, never silently clamped).
* the TZ 62.1 BENCH DESCENT: the draw order runs the TOP slice across the
  footprint's columns first, then the next slice down -- a block below is
  unreachable until the block above it is gone (a bench/stope is mined as
  a horizontal cut, never a chimney).
* the TZ 62.3 OVERBURDEN/STRIP books (``overburden_t``/``strip_ratio``):
  the waste rock above the deposit's
  top integrated over the SITE's stratigraphic column at the layers' own
  catalog densities over the body's footprint; the ORE BAND is excluded by
  construction (the integration stops at the body's top); a column that
  cannot price the cover REFUSES (a short column or a rockless interval
  is a loud error, never a silent undercount). ``strip_ratio`` is the
  waste : ore-rock quotient the runtime prices the op with.
* the TZ 59.6 LEDGER re-derivation: ``ledger_of`` re-states a caller-built
  ``ReserveLedger`` from the DEPLETED panel -- mined is the DRAWN fact,
  remaining = economic - drawn (a negative overshoot is kept honest, the
  upper stages are never re-estimated).
* ``op_context`` -- the per-op facts, with the front block's own numbers
  read through ``BlockPanel.block_at`` itself (this is the registered
  GEO-12 remainder "3D panel in mining (block_at consumption)" closing).

PURITY: this is a pure library -- no generator, no rng stream, no clock,
no state of its own. Every parameter is either a passed fact (the deposit
record, the column, the strip constants) or derived deterministically
from the panel's own books, so two calls on the same inputs are identical.
The state.py wiring (behind ``refinery.books_active()``) is a separate
seam; default gate closed = the legacy world, byte-identical.

Honest registered limits (carried from the slice-3 design, stated here so
the runtime never silently over-claims):

* the ~25 m bench scale and the 4x4x4 panel caps are the slice-3 Class-C
  scales -- computationally sane, never a geological claim;
* the P1-T05 legacy grid stays the minable-MASS carrier: the panel only
  TIGHTENS the bite (the legacy cell's abundance still bounds every
  yield, and the grid drops exactly the bite the panel drew);
* DEEP bodies keep the borehole aggregate books (TZ 62.2) -- no deep panel
  is built here, by construction;
* the spoil heap is a booked fact OFF the tracked mass identity: the
  overburden was never part of the P1-T05 ore grid, so its movement to
  the heap never enters ``mass_now_kg`` (the book, not the ledger).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from vnp_sim.world.ore_deposits import (
    BlockPanel,
    DepositModel,
    ReserveLedger,
    block_panel,
)
from vnp_sim.world.subsurface import SubsurfaceColumn

# The closure tolerance of the mass/chemistry rule (the codebase-wide 1e-9).
_CLOSURE_TOL = 1e-9
# Depth contiguity tolerance of the stratigraphic walk (the model rounds
# layer boundaries to 0.1 m; a genuinely gapped column is a loud refusal).
_CONTIG_TOL_M = 1e-6


# ---------------------------------------------------------------------------
# Section 1. The depletion book over the block panel (TZ 62.1 bench descent)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PanelState:
    """One body's live depletion book over its slice-3 ``BlockPanel``.

    ``remaining_kg`` is the per-block remaining rock mass (column-major,
    keyed exactly like the panel's own ``masses_kg``: block b(ix, iz) =
    ``ix * n_slices + iz``); ``drawn_kg`` is the total mass ever drawn.
    The book is CONSTRUCTED CLOSED:

    * ``fsum(remaining) + drawn == panel.rock_mass_kg`` to 1e-9 -- a
      violation RAISES (the panel never invents or loses rock);
    * every remaining entry lies in [0, the block's own mass] -- the
      per-block book can never exceed the block it tracks.

    ``draw(mass_kg)`` returns the next FROZEN state with the bite taken
    from the CURRENT bench block (the front block of the bench order): a
    bite that overshoots the front block's remaining mass refuses loudly
    (a bench bite never spans blocks), a non-positive bite refuses, and a
    mined-out panel refuses. Pure value semantics: the old state stays
    valid, the new one is independently closed.
    """

    panel: BlockPanel
    remaining_kg: tuple[float, ...]
    drawn_kg: float

    # -- construction / validation ------------------------------------------

    def __post_init__(self) -> None:
        nb = len(self.panel.masses_kg)
        if len(self.remaining_kg) != nb:
            raise ValueError(
                f"{self.panel.did}: the depletion book must hold {nb} blocks, "
                f"got {len(self.remaining_kg)}"
            )
        if not math.isfinite(self.drawn_kg) or self.drawn_kg < 0.0:
            raise ValueError(
                f"{self.panel.did}: a drawn mass must be finite and "
                f"non-negative, got {self.drawn_kg!r}"
            )
        for r, m in zip(self.remaining_kg, self.panel.masses_kg, strict=True):
            if not math.isfinite(r) or r < 0.0:
                raise ValueError(
                    f"{self.panel.did}: a negative remaining block mass "
                    f"{r!r} -- the depletion book never goes below zero"
                )
            if r > m + _CLOSURE_TOL * max(1.0, abs(m)):
                raise ValueError(
                    f"{self.panel.did}: a block's remaining book {r!r} kg "
                    f"exceeds the block's own mass {m!r} kg -- the per-block "
                    f"book can never over-fill its block"
                )
        total = math.fsum(self.remaining_kg) + self.drawn_kg
        rock = self.panel.rock_mass_kg
        if abs(total - rock) > _CLOSURE_TOL * max(1.0, abs(rock)):
            raise ValueError(
                f"{self.panel.did}: the depletion book must close on the "
                f"rock mass EXACTLY: {total!r} vs {rock!r} kg"
            )

    @classmethod
    def open(cls, deposit: DepositModel) -> PanelState:
        """The pristine book over a deposit's panel (nothing drawn yet).

        Refuses a record without its genetic geometry exactly like
        ``block_panel`` does (the slice-3 contract: the panel is
        geometry-derived, never fabricated) -- a geometryless body keeps
        the caller's aggregate books.
        """
        panel = block_panel(deposit)  # ValueError: geometryless (loud)
        return cls(panel=panel, remaining_kg=panel.masses_kg, drawn_kg=0.0)

    # -- the bench order (TZ 62.1) -------------------------------------------

    @property
    def draw_order(self) -> tuple[tuple[int, int], ...]:
        """The bench-descent sequence: the top slice ACROSS the footprint's
        columns first, then the next slice down (a block below is
        unreachable until the block above it is gone)."""
        return tuple(
            (ix, iz)
            for iz in range(self.panel.n_slices)
            for ix in range(self.panel.n_columns)
        )

    @property
    def current_block(self) -> tuple[int, int] | None:
        """The FRONT block of the bench descent (the next mineable block),
        or None when the panel is mined out."""
        for ix, iz in self.draw_order:
            if self.remaining_kg[ix * self.panel.n_slices + iz] > 0.0:
                return ix, iz
        return None

    @property
    def mined_out(self) -> bool:
        """True when every block of the panel is fully drawn."""
        return self.current_block is None

    def remaining_at(self, ix: int, iz: int) -> float:
        """The remaining rock mass of block (ix, iz) -- IndexError off-panel."""
        if not (0 <= ix < self.panel.n_columns and 0 <= iz < self.panel.n_slices):
            raise IndexError(
                f"block ({ix}, {iz}) outside the panel "
                f"({self.panel.n_columns} columns x {self.panel.n_slices} slices)"
            )
        return self.remaining_kg[ix * self.panel.n_slices + iz]

    @property
    def total_remaining_kg(self) -> float:
        """The panel's whole remaining rock mass (the closure's other side)."""
        return math.fsum(self.remaining_kg)

    # -- the depletion transition -------------------------------------------

    def draw(self, mass_kg: float) -> PanelState:
        """The next frozen state with ``mass_kg`` drawn from the FRONT
        bench block. Refuses loudly: a non-positive bite, a mined-out
        panel, a bite overshooting the front block (a bench bite never
        spans blocks)."""
        front = self.current_block
        if front is None:
            raise ValueError(
                f"{self.panel.did}: the panel is mined out -- there is "
                f"nothing left to draw"
            )
        kg = float(mass_kg)
        if not math.isfinite(kg) or kg <= 0.0:
            raise ValueError(
                f"{self.panel.did}: a draw must be a positive finite mass, "
                f"got {mass_kg!r}"
            )
        ix, iz = front
        b = ix * self.panel.n_slices + iz
        rem = self.remaining_kg[b]
        if kg > rem:
            raise ValueError(
                f"{self.panel.did}: the draw {kg!r} kg overshoots the bench "
                f"block ({ix}, {iz}) holding {rem!r} kg -- a bench bite "
                f"never spans blocks"
            )
        remaining = list(self.remaining_kg)
        remaining[b] = rem - kg
        return PanelState(
            panel=self.panel,
            remaining_kg=tuple(remaining),
            drawn_kg=self.drawn_kg + kg,
        )

    # -- serialization (the save/load seam) ----------------------------------

    def to_facts(self) -> dict[str, Any]:
        """The JSON-safe book (full-precision floats -- a reloaded state
        replays bit-identically; the panel rides embedded so the book is
        self-contained)."""
        return {
            "panel": self.panel.to_facts(),
            "remaining_kg": list(self.remaining_kg),
            "drawn_kg": self.drawn_kg,
        }

    @classmethod
    def from_facts(cls, facts: dict[str, Any]) -> PanelState:
        """Rebuild the book from its facts -- the closure is RE-VALIDATED
        (rot raises, never a silent clamp)."""
        pf = dict(facts["panel"])
        pf["masses_kg"] = tuple(float(v) for v in pf["masses_kg"])
        pf["grade_mult"] = tuple(float(v) for v in pf["grade_mult"])
        panel = BlockPanel(**pf)  # its own closure + shape validation
        return cls(
            panel=panel,
            remaining_kg=tuple(float(v) for v in facts["remaining_kg"]),
            drawn_kg=float(facts["drawn_kg"]),
        )


# ---------------------------------------------------------------------------
# Section 2. The overburden and strip books (TZ 62.3)
# ---------------------------------------------------------------------------


def overburden_t(
    column: SubsurfaceColumn,
    top_m: float,
    footprint_m2: float,
) -> float:
    """The WASTE ROCK above a body's top, integrated over the site's own
    stratigraphic column (TZ 62.3).

    Every layer's overlap with the interval [0, top_m) is priced at the
    layer's OWN bulk density (the GEO-1/3 catalog anchors the subsurface
    model already carries) and scaled by the body's footprint area; the
    ORE BAND is excluded by construction (nothing at or below ``top_m``
    is ever counted -- the waste book never eats the ore).

    Honest refusals (never a silent undercount):

    * a SHORT column -- one whose layers stop above the body's top --
      raises: the cover's depth is not honestly known, so the stripping
      cannot be priced;
    * a ROCKLESS interval -- a gap between the surface and the body's
      top that no layer covers -- raises for the same reason.

    A surface body (``top_m <= 0``) carries no cover: 0.0 kg.
    """
    top_m = float(top_m)
    if top_m <= 0.0:
        return 0.0  # a body at the surface: nothing above it
    footprint_m2 = float(footprint_m2)
    if not (footprint_m2 > 0.0):
        raise ValueError(
            f"the body's footprint must be a positive area, got "
            f"{footprint_m2!r} m2"
        )
    covered = 0.0  # the depth whose cover is already priced (m)
    waste = 0.0  # kg per m2 of footprint
    for layer in column.layers:
        if covered >= top_m - _CONTIG_TOL_M:
            break
        lo = float(layer.top_m)
        hi = float(layer.bottom_m)
        if lo > covered + _CONTIG_TOL_M:
            raise ValueError(
                f"rockless overburden interval: no known rock covers "
                f"[{covered:.3f}, {lo:.3f}) m of the body's cover "
                f"(top {top_m:.3f} m) -- never a silent undercount"
            )
        if hi <= covered + _CONTIG_TOL_M:
            continue  # a zero-thickness sliver on the covered line
        seg_top = max(lo, covered)
        seg_bottom = min(hi, top_m)
        if seg_bottom > seg_top:
            waste += (seg_bottom - seg_top) * float(layer.density_kg_m3)
        covered = max(covered, hi)
    if covered < top_m - _CONTIG_TOL_M:
        raise ValueError(
            f"the column stops at {covered:.3f} m -- short of the body's "
            f"top {top_m:.3f} m; the cover's depth is not honestly known, "
            f"so the stripping cannot be priced (never a silent undercount)"
        )
    return waste * footprint_m2


def strip_ratio(waste_kg: float, rock_kg: float) -> float:
    """The stripping ratio: waste : ore-rock (the TZ 62.3 quotient).

    Both sides are the model's own books -- the integrated column waste
    over the body's footprint and the panel's rock mass -- so the ratio
    is dimensionless mass : mass. A non-positive rock mass or a negative
    waste mass refuses loudly (there is no strip ratio of nothing).
    """
    waste_kg = float(waste_kg)
    rock_kg = float(rock_kg)
    if rock_kg <= 0.0:
        raise ValueError(
            f"a deposit with {rock_kg!r} kg of rock has no strip ratio"
        )
    if waste_kg < 0.0:
        raise ValueError(f"negative waste mass {waste_kg!r} kg")
    return waste_kg / rock_kg


# ---------------------------------------------------------------------------
# Section 3. The ledger re-derivation (TZ 59.6)
# ---------------------------------------------------------------------------


def ledger_of(state: PanelState, ledger: ReserveLedger) -> ReserveLedger:
    """Re-state a caller-built reserve ledger from the DEPLETED panel.

    The knowledge/equipment/economics chain ABOVE the mined stage is the
    CALLER's own assessment (passed in as the already-dressed ledger --
    the world layer never awards itself a reserve class); ``ledger_of``
    moves exactly two numbers:

    * ``mined_kg`` becomes the panel's DRAWN fact (never re-estimated,
      never re-derived from the upper stages);
    * ``remaining_kg`` becomes economic - drawn -- a NEGATIVE remainder is
      the honest overshoot (mining beyond the economic estimate) and is
      KEPT, never clamped.

    Refuses a ledger/panel pair naming different bodies.
    """
    if ledger.did != state.panel.did:
        raise ValueError(
            f"the ledger is for {ledger.did!r}, the panel for "
            f"{state.panel.did!r} -- the depletion fact must ride its own "
            f"body's ledger"
        )
    mined = float(state.drawn_kg)
    return ReserveLedger(
        did=ledger.did,
        dtype=ledger.dtype,
        knowledge_grade=ledger.knowledge_grade,
        geological_kg=ledger.geological_kg,
        mineral_resource_kg=ledger.mineral_resource_kg,
        classified_resource_kg=ledger.classified_resource_kg,
        technically_recoverable_kg=ledger.technically_recoverable_kg,
        economically_extractable_kg=ledger.economically_extractable_kg,
        mined_kg=mined,
        remaining_kg=ledger.economically_extractable_kg - mined,
        gates=ledger.gates,
    )


# ---------------------------------------------------------------------------
# Section 4. The per-op context (TZ 59.8's operational facts)
# ---------------------------------------------------------------------------


def op_context(
    state: PanelState,
    *,
    strip_ratio: float,
    overburden_kg: float,
) -> dict[str, Any] | None:
    """The per-op context of one body's live panel -- a pure snapshot of
    the NEXT op's own facts (the front bench block, its numbers read
    through ``BlockPanel.block_at`` itself, and the site's strip books).

    None when the panel is mined out (the honest absence -- there is no
    next op). The caller's strip constants are stated, never invented
    here: the runtime passes the site's books, the observability seam
    passes its own derivation.
    """
    front = state.current_block
    if front is None:
        return None
    ix, iz = front
    # THE GEO-12 REMAINDER CLOSES HERE: the front block's own facts come
    # through the panel's block_at (mass, grade multiplier, useful
    # fraction) -- the 3D panel is now CONSUMED by the mining runtime.
    mass_kg, mult, useful_wt = state.panel.block_at(ix, iz)
    return {
        "did": state.panel.did,
        "block": [int(ix), int(iz)],
        "block_mass_kg": float(mass_kg),
        "block_grade_mult": float(mult),
        "block_useful_wt": float(useful_wt),
        "block_remaining_kg": state.remaining_at(ix, iz),
        "drawn_kg": float(state.drawn_kg),
        "remaining_kg": float(state.total_remaining_kg),
        "strip_ratio": float(strip_ratio),
        "overburden_kg": float(overburden_kg),
    }
