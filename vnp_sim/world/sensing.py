"""GEO-4 (TZ-PLANETARY-GEOLOGY): instruments and the autonomous survey.

THE ONLY BRIDGE TRUTH -> AGENT. Before this layer the runtime published
geological truth verbatim: the rover snapshot carried the exact
(kind, abundance) of every deposit cell in sensor range (the baseline
audit's observability leak, PLANETARY-GEOLOGY-BASELINE-AUDIT 1.6/9), and
the landing site was picked off the raw seeded ore grid. From tonight the
agent sees only what its INSTRUMENTS measure (the stage's completion
criterion: the probe explores an unknown planet, receives incomplete
data and has NO direct access to the geological truth).

Physics, not oracles (every constant carries its rationale):

- ORBITAL SURVEY SUITE (the ship in low orbit before committing to a
  site -- spec 6.1 remote sensing, the Mars Odyssey GRS / Dawn GRaND
  class): a box footprint a few cells wide (orbital gamma/neutron
  mapping averages over a degree-scale footprint at spacecraft
  altitude), counting-statistics noise, and a detection limit. The
  measured ANOMALY map -- censored below the limit -- is what the
  site selection sees; the raw abundance grid never leaves the world.
- ROVER MAST SPECTROMETER (the surface snapshot's sensor): a standoff
  spectrometer whose instantaneous footprint is mostly the cell under
  it plus a small halo (the separable [0.05 0.90 0.05] kernel), ~10%
  relative precision after one integration window, a dark-current
  floor, and a report threshold (the limit of detection): a cell whose
  measured signal falls below it is published as NOTHING (a censored
  reading, not a fake zero). Detection is signal-vs-noise: a
  sub-threshold deposit can be MISSED (a false negative), and the halo
  of a real deposit -- or a counting excursion on its margin -- can be
  REPORTED (a false positive). Both directions are physically honest
  and self-correcting: the world's mining verdict (cell_depleted /
  no_yield feedback) is the CONTACT measurement that settles the
  belief.
- SPECTRAL CLASSIFICATION: the reported KIND is correct within
  KIND_ACCURACY; the residual confuses spectrally overlapping kinds
  deterministically. A halo cell (no deposit of its own) inherits the
  dominant neighborhood signature -- that is what the instrument's
  footprint honestly sees.
- INTEGRATION WINDOW: within SENSE_COHERENCE_TICKS the instrument
  returns the SAME reading for the same cell (a real integration, no
  per-tick flicker); the next window is a fresh integration with fresh
  noise. Window noise derives from (episode seed, window id) by SHA
  sub-streams (core.rng.stream_seed) -- NO registry state, so replays
  from a save reproduce byte-identical observations and the save
  format does not grow.

Epistemics (the GEO-3 closure, TZ-12): every deposit is 'inferred'
until an instrument touches it. An orbital/mast DETECTION raises the
cell's grade to 'indicated'; only a CONTACT event (mining the cell --
the drill is the ultimate ground truth) awards 'confirmed'.
knowledge_grade() is the single vocabulary; GEO-5's belief store
consumes it next.

Determinism (I-3/I-5): every draw flows through core.rng's SHA
derivations (stream_seed + generator) -- no wall clocks, no unseeded
sources; the test_no_random_outside_rng gate keeps that enforceable.
Same seed + same actions -> byte-identical measurements.
"""

from __future__ import annotations

import numpy as np

from vnp_sim.core.rng import generator as _rng_generator
from vnp_sim.core.rng import stream_seed
from vnp_sim.world.deposits import RESOURCE_KINDS

# --- The orbital survey suite (the pre-landing reconnaissance) ---------------
# Footprint half-width in cells: the planet grid cell spans 40-180 km at
# real body scales, and an orbital gamma/neutron spectrometer averages
# over a degree-scale footprint (Mars Odyssey GRS ~450 km; here the
# 3-cell box is the honest coarse cell for a low polar pass).
ORBITAL_FOOTPRINT_CELLS = 3
# Counting statistics of a finite-dwell orbital instrument: ~25%
# relative 1-sigma on the footprint-integrated signal (a few percent is
# the multi-year merged product; one orbital pass is far noisier).
ORBITAL_SIGMA_REL = 0.25
# Instrument background: the non-geological counts floor in abundance
# units (the same scale the deposit grid carries).
ORBITAL_SIGMA_ABS = 4.0
# The anomaly detection limit: below it the orbital suite publishes
# NOTHING for the cell (a censored reading).
ORBITAL_LOD = 45.0

# --- The rover mast spectrometer (the snapshot's sensor) ----------------------
# Instantaneous footprint, separable in x and y: mostly the cell under
# the instrument, a small halo from the standoff spot bleeding onto the
# adjacent outcrops (a ChemCam-class spot on a ~km-scale grid cell).
MAST_KERNEL = (0.05, 0.90, 0.05)
# One-integration-window relative precision (1-sigma): a settled
# spectrometer averaging over the dwell, ~10% -- the honest figure for
# a quick survey readout, far from a lab assay.
MAST_SIGMA_REL = 0.10
# Dark-current / cosmic-ray floor in abundance units.
MAST_SIGMA_ABS = 1.5
# The report threshold (limit of detection): a measured signal below it
# is published as nothing. Set under the miner's economic threshold
# (units.MIN_USABLE_ABUNDANCE = 50) so a usable deposit reads usable
# with overwhelming probability while genuinely barren ground stays
# censored: the margin is the honest uncertainty band.
MAST_LOD = 35.0
# Spectral classification accuracy: the correct kind within 94%; the
# residual is split evenly between the two spectrally overlapping
# confusions (silicate/metal/regolith features are not perfectly
# separable at survey speed).
KIND_ACCURACY = 0.94
# The integration window: 64 ticks (~1 hour) -- within it repeated
# looks return the same reading (one integration), across it the
# instrument starts a fresh one.
SENSE_COHERENCE_TICKS = 64

# --- Reserve epistemics (the GEO-3 knowledge classes; TZ-12) -----------------
# 'inferred' is every deposit's birth state (GEO-3 pinned it); a remote
# DETECTION may raise a cell to 'indicated'; ONLY contact (the drill)
# awards 'confirmed'. No other source may write these.
KNOWLEDGE_INFERRED = "inferred"
KNOWLEDGE_INDICATED = "indicated"
KNOWLEDGE_CONFIRMED = "confirmed"

_KIND_INDEX = {kind: i for i, kind in enumerate(RESOURCE_KINDS)}
_UNKNOWN_KIND = "unknown"  # no spectral signature at all (defensive: 23-sigma)


def knowledge_grade(source: str) -> str:
    """The knowledge class one measurement source may award (TZ-12).

    'orbital' and 'mast' are REMOTE detections: at most 'indicated'
    (an anomaly is there -- its extent and grade remain estimates).
    'contact' (mining the cell, the drill's own ground truth) is the
    only source that awards 'confirmed'. The default stays 'inferred'
    -- the GEO-3 epistemics this stage closes.
    """
    if source == "contact":
        return KNOWLEDGE_CONFIRMED
    if source in ("orbital", "mast"):
        return KNOWLEDGE_INDICATED
    return KNOWLEDGE_INFERRED


# --- Geometry helpers (x wraps the sphere, y clamps at the poles) -------------


def _shift_y(a: np.ndarray, dy: int) -> np.ndarray:
    """Shift along y by +dy, clamping at the grid poles."""
    out = np.empty_like(a)
    h = a.shape[1]
    if dy == 0:
        out[:] = a
    elif dy > 0:
        if dy >= h:  # degenerate grid: everything reads row 0
            out[:] = a[:, :1]
        else:
            out[:, :dy] = a[:, :1]
            out[:, dy:] = a[:, : h - dy]
    else:
        e = -dy
        if e >= h:
            out[:] = a[:, -1:]
        else:
            out[:, h - e :] = a[:, -1:]
            out[:, : h - e] = a[:, e:]
    return out


def mast_blur(truth_ab: np.ndarray) -> np.ndarray:
    """The mast spectrometer's footprint response over the truth grid.

    Separable MAST_KERNEL in x (wrap) and y (clamp): the reading of a
    cell is 90% its own ground plus 10% the halo of its neighbors -- a
    barren cell next to rich outcrop honestly reads the blend.
    """
    kx = MAST_KERNEL
    sx = kx[0] * np.roll(truth_ab, 1, axis=0) + kx[1] * truth_ab
    sx = sx + kx[2] * np.roll(truth_ab, -1, axis=0)
    out = kx[0] * _shift_y(sx, 1) + kx[1] * sx + kx[2] * _shift_y(sx, -1)
    return out


def orbital_footprint_mean(truth_ab: np.ndarray) -> np.ndarray:
    """The orbital suite's footprint average (the coarse cell)."""
    half = ORBITAL_FOOTPRINT_CELLS
    width = 2 * half + 1
    total = np.zeros_like(truth_ab, dtype=np.float64)
    for dx in range(-half, half + 1):
        rolled = np.roll(truth_ab, dx, axis=0)
        for dy in range(-half, half + 1):
            total += _shift_y(rolled, dy)
    return total / float(width * width)


def orbital_survey_map(
    truth_ab: np.ndarray, episode_seed: int
) -> np.ndarray:
    """The ONE orbital pass's measured anomaly map (spec 6.1).

    measured = footprint_mean * (1 + sigma_rel * n1) + sigma_abs * n2,
    censored below ORBITAL_LOD to exact 0.0. Drawn from the surface
    registry's own episode seed (already planet-distinct by
    construction), so the pass is a pure function of (seed, truth).

    This is the map the landing-site selection consumes -- the raw
    abundance grid never leaves the world layer again.
    """
    gen = _rng_generator(stream_seed(int(episode_seed), "sense:orbit"))
    blurred = orbital_footprint_mean(np.asarray(truth_ab, dtype=np.float64))
    n_rel = gen.standard_normal(blurred.shape)
    n_off = gen.standard_normal(blurred.shape)
    measured = blurred * (1.0 + ORBITAL_SIGMA_REL * n_rel) + ORBITAL_SIGMA_ABS * n_off
    out = np.where(measured >= ORBITAL_LOD, measured, 0.0)
    return np.round(out, 1)


def mast_window_fields(
    episode_seed: int, window: int, shape: tuple[int, int]
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One integration window's instrument draws (rel, off, kind_u).

    Derived by SHA sub-streams from the episode seed and the window id
    (tick // SENSE_COHERENCE_TICKS): no registry state, so a save/load
    replay reproduces the exact same fields without carrying them in
    the save, and windows never re-draw within their coherence span.
    """
    gen = _rng_generator(stream_seed(int(episode_seed), f"sense:mast:{int(window)}"))
    rel = gen.standard_normal(shape)
    off = gen.standard_normal(shape)
    kind_u = gen.random(shape)
    return rel, off, kind_u


def kind_influence_grid(
    deposit_ids: np.ndarray,
    id_kind_index: np.ndarray,
    truth_ab: np.ndarray,
) -> np.ndarray:
    """Per-cell kind indices: own deposit, else the dominant neighbor.

    'id_kind_index' maps every deposit id to its RESOURCE_KINDS index
    (or -1 for impossible ids). A cell inside a deposit reads its own
    kind; a barren cell reads the abundance-weighted dominant kind of
    its 3x3 neighborhood (the halo of the nearest outcrop); -1 when no
    deposit is near enough to leave a signature.
    """
    sel = deposit_ids >= 0
    idx = np.where(sel, deposit_ids, 0)
    own = np.where(sel, id_kind_index[idx], -1)
    best = own.copy()
    # Barren cells start at mass 0.0 with NO kind: a halo must actually
    # carry deposit mass (> 0) to leave a signature -- an all-zero
    # neighborhood stays signature-less (-1), never kind 0.
    best_mass = np.where(sel, np.asarray(truth_ab, dtype=np.float64), 0.0)
    for kind_i in range(len(RESOURCE_KINDS)):
        masked = np.where(own == kind_i, np.asarray(truth_ab, dtype=np.float64), 0.0)
        halo = np.zeros_like(masked)
        for dx in (-1, 0, 1):
            rolled = np.roll(masked, dx, axis=0)
            for dy in (-1, 0, 1):
                halo += _shift_y(rolled, dy)
        take = (own < 0) & (halo > best_mass)
        best_mass = np.where(take, halo, best_mass)
        best = np.where(take, kind_i, best)
    return best


def classify_kinds(
    influence: np.ndarray, kind_u: np.ndarray
) -> np.ndarray:
    """Spectral classification over a window (vectorized, deterministic).

    Within KIND_ACCURACY the reported kind is the influence kind (the
    cell's own deposit, or the halo signature). The residual splits
    evenly between the two remaining vocabulary kinds via the same
    uniform draw: u decides both WHETHER and WHICH confusion. A cell
    with NO signature (influence < 0) reports _UNKNOWN_KIND -- it can
    only appear behind a many-sigma noise excursion and is pinned never
    to occur on seeded worlds.
    """
    n_kinds = len(RESOURCE_KINDS)
    rest1 = (influence + 1) % n_kinds
    rest2 = (influence + 2) % n_kinds
    half_resid = KIND_ACCURACY + (1.0 - KIND_ACCURACY) / 2.0
    kind_idx = np.where(kind_u < KIND_ACCURACY, influence, rest1)
    kind_idx = np.where(kind_u >= half_resid, rest2, kind_idx)
    # No-signature cells (defensive) stay a distinct sentinel.
    kind_idx = np.where(influence < 0, -1, kind_idx)
    return kind_idx


def mast_window_state(
    truth_ab: np.ndarray,
    deposit_ids: np.ndarray,
    id_kind_index: np.ndarray,
    episode_seed: int,
    tick: int,
) -> tuple[int, np.ndarray, np.ndarray]:
    """The mast spectrometer's derived state for one coherence window.

    Returns (window_id, measured_grid, kind_grid): 'measured' is the
    noisy footprint response (NOT censored -- the caller applies
    MAST_LOD), 'kind' the classified kind INDEX per cell (-1 = no
    signature). Pure function of (truth, id map, seed, tick): the
    world caches it per window, replays rebuild it identically.
    """
    window = int(tick) // SENSE_COHERENCE_TICKS
    rel, _off, kind_u = mast_window_fields(
        int(episode_seed), window, tuple(truth_ab.shape)
    )
    blurred = mast_blur(np.asarray(truth_ab, dtype=np.float64))
    measured = blurred * (1.0 + MAST_SIGMA_REL * rel) + MAST_SIGMA_ABS * _off
    influence = kind_influence_grid(deposit_ids, id_kind_index, truth_ab)
    kind_idx = classify_kinds(influence, kind_u)
    return window, measured, kind_idx


def window_of(tick: int) -> int:
    """The integration window a tick belongs to."""
    return int(tick) // SENSE_COHERENCE_TICKS


def kind_name(kind_idx: int) -> str:
    """Kind index -> vocabulary name; the no-signature sentinel maps on."""
    if kind_idx < 0:
        return _UNKNOWN_KIND
    return RESOURCE_KINDS[kind_idx]


def id_kind_index_table(deposit_fields) -> np.ndarray:
    """Build the id -> RESOURCE_KINDS index table for a surface.

    The deposit ids are dense (0..len(fields)-1); the table is one
    ndarray lookup in the hot path instead of a per-cell dict walk.
    """
    table = np.full(len(deposit_fields) + 1, -1, dtype=np.int64)
    for f in deposit_fields:
        i = _KIND_INDEX.get(str(f.kind), -1)
        table[int(f.id)] = i
    return table


# --- GEO-10 slice 2 (TZ 60.3): the rover's two honest indirect methods ---------
# The geophysical instruments are the survey payload's INDIRECT channel:
# they publish ANOMALIES -- contrasts of a physical property -- and never
# a composition. A magnetic anomaly says "a susceptible body is down
# there"; a GPR reflector says "a dielectric contrast is at that depth".
# WHAT the body is stays the laboratory's question (the raw-vs-interpret
# provenance split of world/sampling.py). Both award at most 'inferred'
# (the knowledge_grade vocabulary: an indirect anomaly is weaker than a
# remote detection -- it neither confirms nor even indicates a deposit).

# The strongly magnetic carrier phases of the catalog (Class-B: massive
# magnetite carries susceptibility ~1-3 SI and native iron is
# ferromagnetic; every other catalog phase is orders weaker -- troilite
# is antiferromagnetic and honestly excluded).
MAGNETIC_CARRIERS: frozenset[str] = frozenset({"magnetite", "native_iron"})

# The buried-slab anomaly scale (nT): anomaly ~ scale * susceptibility
# weight * thickness / depth-to-centre. Class-C calibration: a 12 m
# magnetite band (ore share ~0.3, magnetite ~half the ore -> weight
# ~0.15) at ~6 m centre depth reads ~1.5 uT -- the documented order of
# magnetite-skarn aeromagnetic/ground anomalies.
_MAG_SCALE_NT = 5000.0
# Fluxgate noise floor and the 3-sigma report threshold (Class-B: rover
# fluxgate magnetometers resolve a few nT; below 3 x sigma the reading
# is published as nothing -- a censored anomaly, never a fake zero).
MAGNETOMETER_SIGMA_NT = 5.0
MAGNETOMETER_LOD_NT = 15.0


def magnetometer_reading(
    episode_seed: int,
    window: int,
    unit_id: str,
    deposit,
) -> dict | None:
    """One integration window's total-field magnetic anomaly at the site.

    The honest physics of a POINT total-field reading at km cell scale:
    a magnetometer on a rover sees the body directly beneath it (the
    cell's own footprint truth) -- lateral resolution at tens-of-km
    cells is the body's own footprint, not a scan radius. The anomaly
    is the buried-slab expression of the MAGNETIC carriers' weight
    (carrier share x ore share), falling with depth-to-centre; the sign
    is a ground property of the body (hashed off the deposit's id --
    remanence decides it, not the instrument); the noise is the
    per-(unit, window) SHA sub-stream (the sense:mast coherence
    precedent). NO composition claim ever rides the fact: the reading
    says an anomaly is there, not what makes it. ``deposit`` None (no
    typed truth under the cell) censors to None -- background reads
    background, published as nothing.
    """
    if deposit is None:
        return None
    weight = 0.0
    for pid, share in deposit.carriers:
        if pid in MAGNETIC_CARRIERS:
            weight += float(share) * float(deposit.ore_share)
    if weight <= 0.0:
        return None  # no susceptibility contrast: background
    gen = _rng_generator(
        stream_seed(int(episode_seed), f"sense:mag:{unit_id}:{int(window)}")
    )
    noise = MAGNETOMETER_SIGMA_NT * float(gen.standard_normal())
    sign_gen = _rng_generator(
        stream_seed(int(episode_seed), f"sense:magsign:{deposit.did}")
    )
    sign = 1.0 if sign_gen.random() < 0.5 else -1.0
    depth_c = max(float(deposit.depth_center_m), 0.5)
    anomaly = sign * _MAG_SCALE_NT * weight * float(deposit.thickness_m) / depth_c
    measured = anomaly + noise
    if abs(measured) < MAGNETOMETER_LOD_NT:
        return None  # censored below the 3-sigma report threshold
    return {
        "instrument": "fluxgate magnetometer",
        "reading": "magnetic_anomaly",
        "anomaly_nt": round(float(measured), 1),
        "grade": knowledge_grade("geophysical"),
        "note": (
            "a total-field magnetic anomaly is present at this site "
            "(susceptibility contrast; NO composition claim)"
        ),
    }


# The GPR penetration depth (m): a rover-scale ground-penetrating radar
# under a Class-B dry-regolith blanket resolves reflectors to a few
# metres (the task's own honest band; Mars analogues span metres to
# tens in the driest ground).
GPR_PENETRATION_M = 6.0
# The two-way-travel depth resolution under low-velocity regolith
# (Class-C: velocity uncertainty dominates at these depths).
GPR_DEPTH_SIGMA_M = 0.3


def gpr_reading(
    episode_seed: int,
    window: int,
    unit_id: str,
    column,
) -> dict | None:
    """One integration window's GPR section at the rover's cell.

    The honest information content: DIELECTRIC CONTRASTS within the
    penetration depth -- the stratigraphic boundaries the column carries
    (each reported at its noised two-way-travel depth) and the ICE TABLE
    (the top of the shallowest ice layer, the strongest contrast pore
    ice produces). Boundaries deeper than the penetration do not appear;
    a column homogeneous within the penetration censors to None (the
    instrument reads nothing it can resolve); NO mineralogical claim is
    made -- a reflector is a contrast at a depth, the lithology between
    reflectors stays the laboratory's question. ``column`` None (no
    injected subsurface context) censors to None honestly.
    """
    if column is None:
        return None
    gen = _rng_generator(
        stream_seed(int(episode_seed), f"sense:gpr:{unit_id}:{int(window)}")
    )
    reflectors: list[float] = []
    ice_table: float | None = None
    for layer in column.layers:
        if layer.bottom_m > GPR_PENETRATION_M:
            # the boundary is beyond the instrument's reach: nothing
            # deeper can reflect either (the honest stop)
            break
        measured = float(layer.bottom_m) + GPR_DEPTH_SIGMA_M * float(
            gen.standard_normal()
        )
        if measured <= 0.0:
            continue
        reflectors.append(round(max(measured, 0.05), 2))
        if layer.kind == "ice" and ice_table is None:
            ice_top = float(layer.top_m) + GPR_DEPTH_SIGMA_M * float(
                gen.standard_normal()
            )
            ice_table = round(max(ice_top, 0.05), 2)
    if not reflectors:
        return None  # homogeneous ground within the penetration
    fact = {
        "instrument": "ground-penetrating radar",
        "reading": "dielectric_reflectors",
        "reflectors_m": reflectors,
        "grade": knowledge_grade("geophysical"),
        "note": (
            "dielectric contrasts within "
            f"{GPR_PENETRATION_M:.0f} m penetration (NO mineralogy claim)"
        ),
    }
    if ice_table is not None:
        fact["ice_table_m"] = ice_table
    return fact
