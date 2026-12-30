"""Mineral deposits: kinds, generation, depletion (PLAN.md P1-T02; spec 2.4).

Spec 2.4 requires per-field structure (kind, concentration, hardness, mass,
uncertainty). MVP keeps a per-cell abundance grid per deposit: mining a tile
reduces exactly that cell, giving exact mass conservation (firewall test P1-T05).
The deposit grid + abundance are TRUTH (spec 6.2): agents see only what their
sensors reach (see world.snapshot_for); the viewer sees everything (spec 9.4 —
the Experiment API view).
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from vnp_sim.core.rng import RngRegistry
from vnp_sim.world import geochem
from vnp_sim.world.terrain import passable_mask

# The three MVP resource kinds (PLAN.md 4.3; names aligned with spec 2.4).
RESOURCE_KINDS = ("regolith", "metal_ore", "silicates")

# Spec 2.4-style factual properties per kind (hardness drives mining time).
KIND_HARDNESS = {"regolith": 2.0, "metal_ore": 6.0, "silicates": 5.0}
KIND_CONCENTRATION = {"regolith": 0.18, "metal_ore": 0.32, "silicates": 0.24}

# Viewer colors (hex) per kind — presentation only, never logic.
KIND_COLOR_HEX = {"regolith": "#8a7f6a", "metal_ore": "#4f83c2", "silicates": "#5da05b"}

# How many deposit fields to generate per kind on a 64x64 reference patch.
# The whole-sphere grid is larger, so the count scales with area (the surface
# DENSITY of fields -- and the per-cell abundance -- stay unchanged: a bigger
# map honestly holds more ore, the deposits themselves are not inflated).
_FIELDS_PER_KIND = {"regolith": 5, "metal_ore": 3, "silicates": 4}
_REFERENCE_CELLS = 64 * 64
_MARE_METAL_BIAS = 0.72  # share of metal fields that prefer mare provinces

# Blob shape: abundance falls off with Chebyshev distance from the center.
_BLOB_RADIUS = 6
_BLOB_FLOOR = 5.0  # kg per cell below which a cell is "depleted" for agents
# 2026-12-05: the old 150-300 kg per cell was tuned for the old 3-8 MINUTE
# tile crossing (300-3600 km/h). With the real 5 km/h speed a 40-180 km tile
# is a 9-27 h trip, so the ground holds a real load: a 12 t bay fills in a
# handful of cells (a day or two of driving), not 150 cells. This keeps the
# mine -> refinery -> starship chain alive without teleporting rovers.
_BASE_ABUNDANCE = {"regolith": 1500.0, "metal_ore": 3000.0, "silicates": 2200.0}

# Night 26 (TZ-UNIVERSE-REALISM): the per-BODY chemistry channel. The
# constants above were one flat value for every world -- implicitly
# calibrated at a median basaltic crust. The measured spread (Mercury
# FeO <1 .. Mars FeO ~20.5 wt%, TZ section 1) says ore mass must scale
# with the body's own crust (geochem.metal_scale / silicate_scale):
# a Mars-class dust is iron-RICH, a Mercury-class S/Mg crust is
# Fe-poor. An empty chemistry (every legacy/unknown body) keeps the
# scale at exactly 1.0 -> the pre-N26 grid, byte-identical (the
# VON_SOLAR_LEGACY=1 differential and all historical call shapes).
def _kind_scale(kind: str, chemistry: tuple[tuple[str, float], ...]) -> float:
    if not chemistry:
        return 1.0
    if kind == "metal_ore":
        return geochem.metal_scale(chemistry)
    if kind == "silicates":
        return geochem.silicate_scale(chemistry)
    return 1.0  # regolith: fines blanket every landable body


def _kind_concentration(kind: str, chemistry: tuple[tuple[str, float], ...]) -> float:
    """Ore share in the rock, from the crust's own oxide share (clamped)."""
    base = KIND_CONCENTRATION[kind]
    scale = _kind_scale(kind, chemistry)
    if kind == "metal_ore":
        return float(np.clip(base * scale, 0.02, 0.85))
    if kind == "silicates":
        return float(np.clip(base * scale, 0.02, 0.60))
    return base


class DepositField(NamedTuple):
    """Scalar facts of one deposit field; abundance lives in the grid."""

    id: int
    kind: str
    center: tuple[int, int]
    hardness: float
    concentration: float


def generate_deposits(
    rngs: RngRegistry,
    terrain: np.ndarray,
    mare: np.ndarray | None = None,
    resource_rich: float = 1.0,
    chemistry: tuple[tuple[str, float], ...] = (),
) -> tuple[list[DepositField], np.ndarray, np.ndarray]:
    """Generate deposit fields -> (fields, id_grid, abundance_grid).

    `id_grid[x, y]` is the deposit id covering that cell (-1 = none);
    `abundance_grid[x, y]` is the remaining kg in that cell. The grid is the
    whole sphere [x=lon, y=lat]: blobs wrap across the antimeridian, and
    metal ore prefers mare basalt provinces (lunar maria are iron/titanium
    rich). `resource_rich` scales the number of fields (a rich planet has
    more deposits, not denser ones). Night 26: `chemistry` (crust oxide
    pairs) scales the per-kind mass and concentration with the body's own
    measured/derived crust (see _kind_scale); empty -> the flat legacy
    values, byte-identical.
    """
    width, height = terrain.shape
    id_grid = np.full((width, height), -1, dtype=np.int16)
    # float64: mass conservation is a firewall-tested invariant (P1-T05);
    # float32 accumulation noise would blur it over long runs.
    abundance = np.zeros((width, height), dtype=np.float64)
    passable = passable_mask(terrain)
    mare_cells = (
        np.argwhere(mare & passable) if mare is not None else np.zeros((0, 2), dtype=int)
    )
    area_scale = (width * height) / _REFERENCE_CELLS * max(0.25, resource_rich)
    fields: list[DepositField] = []

    rng = rngs.get("deposits")
    next_id = 0
    for kind in RESOURCE_KINDS:
        scale = _kind_scale(kind, chemistry)
        conc = _kind_concentration(kind, chemistry)
        target = max(1, round(_FIELDS_PER_KIND[kind] * area_scale))
        placed = 0
        attempts = 0
        while placed < target and attempts < 40 * target:
            attempts += 1
            if kind == "metal_ore" and len(mare_cells) > 0 and rng.random() < _MARE_METAL_BIAS:
                cx, cy = (int(v) for v in mare_cells[int(rng.integers(len(mare_cells)))])
            else:
                cx = int(rng.integers(0, width))
                cy = int(rng.integers(_BLOB_RADIUS, height - _BLOB_RADIUS))
            if not passable[cx, cy]:
                continue
            field = DepositField(
                id=next_id,
                kind=kind,
                center=(cx, cy),
                hardness=KIND_HARDNESS[kind],
                concentration=conc,
            )
            for dx in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
                for dy in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
                    x, y = (cx + dx) % width, cy + dy
                    if not (0 <= y < height) or not passable[x, y]:
                        continue
                    if id_grid[x, y] != -1:
                        continue
                    dist = max(abs(dx), abs(dy))
                    frac = 1.0 - dist / (_BLOB_RADIUS + 1.0)
                    if frac <= 0.0:
                        continue
                    jitter = 0.75 + 0.5 * float(rng.random())
                    kg = _BASE_ABUNDANCE[kind] * scale * frac * jitter
                    if kg < _BLOB_FLOOR:
                        continue
                    id_grid[x, y] = next_id
                    abundance[x, y] = kg
            fields.append(field)
            next_id += 1
            placed += 1
    return fields, id_grid, abundance


# ---------------------------------------------------------------------------
# GEO-8 (TZ PART XX section 58): the DERIVED surface grid -- one truth
# ---------------------------------------------------------------------------
# Night 66. The legacy generator above and the typed deposit model
# (ore_deposits.py) were TWO independent truths: different streams,
# different spatial rules, a measured 0-1.2% cell overlap (night-65
# journal). Under the VON_CAUSAL_GEO gate the P1-T05 grid stops being a
# second generator and becomes a DERIVED REPRESENTATION of the typed
# model -- the TZ 57.1 rule: the grid is what the equipment consumes,
# the typed map is the physical truth it derives from, never two
# independently generated reserves.
#
# The derivation (causal, no free knobs):
#   1. REGOLITH BACKGROUND -- the fine blanket every landable body
#      gardens. Field count scales with the body's age (an ancient
#      airless crust is a thick, widely-gardened blanket; a young crust
#      is not), drawn from the SAME "deposits" stream as legacy (same
#      blob machinery, honest determinism per seed).
#   2. TYPED DEPOSITS -- every non-deep body of the typed map claims its
#      footprint (ore_deposits.deposit_footprints: deterministic BFS,
#      no draws) and expresses a SURFACE CELL MASS from its own facts:
#      the kind maps from the deposit's target (TZ 57.1: a deposit's
#      composition determines what the equipment sees), the per-cell kg
#      calibrates on the legacy economy band (the mine-op cap the rover
#      machinery was built around) scaled by the body's chemistry and
#      the deposit's own ore share, the falloff follows the same
#      Chebyshev profile the rover code already knows.
#   Deep bodies do NOT express at the surface (the registered GEO-7/12
#   rule: no deep resources without the deep-drill technology).
#
# Per-deposit honesty: the summed grid mass of a deposit's cells is its
# EXPOSED, diggable skin -- a strict subset of the body's district-scale
# recoverable mass (pinned in the test battery: sum << recoverable). The
# typed map's reserves stay the epistemic assessment of the BODY; the
# grid is the reachable surface expression. One truth, two views.

# The typed-target -> legacy-kind vocabulary (TZ 57.1: the deposit's own
# composition decides what the mining equipment sees). Fe/Ti/Cr/Ni/Cu
# ores are metal_ore; quartz/feldspar/spinel-class (Si/Al/Na) targets
# are silicates; every water carrier (free ice, gypsum, clays -- soft,
# diggable material) is regolith-class to the equipment.
_TARGET_KIND = {
    "Fe": "metal_ore", "Ti": "metal_ore", "Cr": "metal_ore",
    "Ni": "metal_ore", "Cu": "metal_ore",
    "Si": "silicates", "Al": "silicates", "Na": "silicates",
    "H2O": "regolith",
}
# The per-cell grade lever: the deposit's own ore share against the
# legacy concentration the economy was calibrated on. A richer body
# packs a denser cell; the square root damps the band so a Ceres-class
# ice lens cannot dwarf the metal fields.
_GRADE_REF = {"metal_ore": 0.32, "silicates": 0.24, "regolith": 0.18}


def derive_deposits(
    rngs: RngRegistry,
    terrain: np.ndarray,
    mare: np.ndarray | None,
    tmap,
    chemistry: tuple[tuple[str, float], ...],
    age_gyr: float,
) -> tuple[list[DepositField], np.ndarray, np.ndarray, dict[str, float]]:
    """GEO-8: the P1-T05 grid DERIVED from the typed truth.

    Returns ``(fields, id_grid, abundance_grid, surface_kg)`` -- the
    last is the per-deposit exposed mass (the audit book for the
    one-truth invariant: every mined cell belongs to a typed body).
    Deterministic in (registry, tmap, terrain): the typed footprints
    consume NO stream, the regolith background consumes the SAME
    ``deposits`` stream as the legacy generator.
    """
    from vnp_sim.world.ore_deposits import deposit_footprints

    width, height = terrain.shape
    id_grid = np.full((width, height), -1, dtype=np.int16)
    abundance = np.zeros((width, height), dtype=np.float64)
    passable = passable_mask(terrain)
    area_scale = (width * height) / _REFERENCE_CELLS
    fields: list[DepositField] = []
    surface_kg: dict[str, float] = {}
    rng = rngs.get("deposits")

    # 1) the regolith background -- the age-gardened fines blanket
    #    (Class-C band: the blanket's density grows with surface age;
    #     0.4x on a fresh crust, ~1.1x on a 4.5 Gyr ancient one).
    reg_factor = float(np.clip(0.4 + 0.15 * max(0.0, age_gyr), 0.4, 1.1))
    target_reg = max(
        1, round(_FIELDS_PER_KIND["regolith"] * area_scale * reg_factor)
    )
    conc_reg = _kind_concentration("regolith", chemistry)
    placed = attempts = 0
    while placed < target_reg and attempts < 40 * target_reg:
        attempts += 1
        cx = int(rng.integers(0, width))
        cy = int(rng.integers(_BLOB_RADIUS, height - _BLOB_RADIUS))
        if not passable[cx, cy]:
            continue
        _stamp_blob(
            fields, id_grid, abundance, rng, next_id=len(fields),
            kind="regolith", cx=cx, cy=cy, scale=1.0, conc=conc_reg,
            passable=passable, width=width, height=height,
        )
        placed += 1

    # 2) the typed bodies -- footprints first (deterministic claims),
    #    then the surface expression of each claimed cell.
    claims = deposit_footprints(tmap, width, height)
    by_did: dict[str, list[tuple[int, int]]] = {}
    for (x, y), did in claims.items():
        by_did.setdefault(did, []).append((x, y))
    for dep in tmap.deposits:
        if getattr(dep, "access_class", "surface") == "deep":
            continue  # the GEO-7/12 rule: deep bodies never surface-express
        kind = _TARGET_KIND.get(dep.target, "silicates")
        scale = _kind_scale(kind, chemistry)
        # the deposit's own grade lever (damped band, see _GRADE_REF)
        grade_factor = float(np.clip(
            (dep.ore_share / _GRADE_REF[kind]) ** 0.5, 0.55, 1.7))
        conc = _kind_concentration(kind, chemistry)
        cells = sorted(by_did.get(dep.did, ()))
        if not cells:
            continue
        cx, cy = dep.center
        fid = len(fields)
        stamped = 0.0
        for (x, y) in cells:
            if not passable[x, y]:
                continue
            dx = min((x - cx) % width, (cx - x) % width)
            dy = abs(y - cy)
            dist = max(dx, dy)
            # the same Chebyshev profile the legacy blobs use, over the
            # BFS footprint's own radius
            radius = max(
                [
                    max(
                        (px - cx) % width,
                        (cx - px) % width,
                        abs(py - cy),
                    )
                    for px, py in cells
                ]
                or [1.0]
            )
            frac = 1.0 - dist / (radius + 1.0)
            if frac <= 0.0:
                continue
            # hash jitter (the parcel_water_wt precedent): no stream
            # consumed, deterministic in (did, cell)
            jitter = 0.75 + 0.5 * _cell_jitter(dep.did, x, y)
            kg = (
                _BASE_ABUNDANCE[kind]
                * scale
                * grade_factor
                * frac
                * jitter
            )
            if kg < _BLOB_FLOOR:
                continue
            if id_grid[x, y] != -1:
                continue  # the regolith background never displaces ore
            id_grid[x, y] = fid
            abundance[x, y] = kg
            stamped += kg
        if stamped > 0.0:
            fields.append(DepositField(
                id=fid, kind=kind, center=(cx, cy),
                hardness=KIND_HARDNESS[kind], concentration=conc,
            ))
            surface_kg[dep.did] = stamped
    return fields, id_grid, abundance, surface_kg


def _stamp_blob(
    fields, id_grid, abundance, rng, *, next_id, kind, cx, cy, scale,
    conc, passable, width, height,
) -> None:
    """The legacy blob profile, factored out (the legacy path reuses it)."""
    for dx in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
        for dy in range(-_BLOB_RADIUS, _BLOB_RADIUS + 1):
            x, y = (cx + dx) % width, cy + dy
            if not (0 <= y < height) or not passable[x, y]:
                continue
            if id_grid[x, y] != -1:
                continue
            dist = max(abs(dx), abs(dy))
            frac = 1.0 - dist / (_BLOB_RADIUS + 1.0)
            if frac <= 0.0:
                continue
            jitter = 0.75 + 0.5 * float(rng.random())
            kg = _BASE_ABUNDANCE[kind] * scale * frac * jitter
            if kg < _BLOB_FLOOR:
                continue
            id_grid[x, y] = next_id
            abundance[x, y] = kg
    fields.append(DepositField(
        id=next_id, kind=kind, center=(cx, cy),
        hardness=KIND_HARDNESS[kind], concentration=conc,
    ))


def _cell_jitter(did: str, x: int, y: int) -> float:
    """Deterministic per-cell jitter in [0, 1) -- no stream, no state.

    The geochem.parcel_water_wt precedent: a stable SHA-derived uniform
    over (did, cell), so the derivation replays bit-identically after a
    load without persisting anything.
    """
    import hashlib

    digest = hashlib.sha256(
        f"geo8:{did}:{x}:{y}".encode()
    ).digest()
    return int.from_bytes(digest[:8], "big") / float(2**64)
