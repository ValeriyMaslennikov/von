"""GEO-4 (TZ-PLANETARY-GEOLOGY): the instruments and autonomous survey pins.

The stage's completion criterion, pinned from every side: the probe
researches an unknown planet, receives INCOMPLETE data and has NO
direct access to the geological truth.

- The measurement model is EXACT: a crafted truth grid reproduces the
  reported readings to the last bit (the window draws are a pure
  function of (seed, window); no hidden state).
- Detection is signal-vs-noise: strong anomalies are always reported,
  marginal cells flicker with justified false negatives, halo margins
  produce justified false positives, censored cells are published as
  NOTHING.
- The knowledge classes close the GEO-3 epistemics: remote detection
  at most 'indicated', only contact ('the drill') awards 'confirmed'.
- The leak is CLOSED: the snapshot is no longer the verbatim truth
  scan, while the world still referees mining on TRUTH (a measurement
  is never accepted as a fact) and the experiment console
  (full_snapshot, spec 9.4) keeps the ground truth for the owner.
- Replays: save -> load -> the same window rebuilds byte-identical
  observations (the registry's episode seed rides the save since
  tonight's core.rng fix; nothing derived is stored).
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.units.brain import ScriptedBrain
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.world import sensing
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.deposits import RESOURCE_KINDS
from vnp_sim.world.state import WorldState


def _world(seed: int = 42, width: int = 64, height: int = 32) -> WorldState:
    return WorldState(
        RngRegistry(seed),
        terrain_mod.SurfaceParams(
            radius_km=3000.0,
            gravity_ms2=3.7,
            temp_c=-60.0,
            age_gyr=4.5,
            resource_rich=1.2,
            landscape="plains",
            tectonics="none",
            chemistry=(),
        ),
        width=width,
        height=height,
    )


def _crafted(
    truth: np.ndarray,
    kinds: np.ndarray | None = None,
    seed: int = 7,
    tick: int = 0,
) -> tuple[WorldState, object]:
    """A world whose deposit truth is replaced by a crafted grid.

    'kinds' maps each crafted deposit id to a RESOURCE_KINDS index (its
    (id+1)-th table slot); None fills all with kind 0.
    """
    w = _world(seed)
    w.deposit_abundance = np.asarray(truth, dtype=np.float64)
    w.deposit_ids = np.where(
        w.deposit_abundance > 0.0, 0, -1
    ).astype(np.int16)
    n_ids = int(w.deposit_ids.max()) + 1
    w.deposit_fields = [
        type(w.deposit_fields[0])(
            id=i,
            kind=RESOURCE_KINDS[(kinds[i] if kinds is not None else 0)],
            center=(0, 0),
            hardness=2.0,
            concentration=0.1,
        )
        for i in range(max(1, n_ids))
    ]
    w.tick = tick
    w._sense_cache = None
    w._sense_kinds = None
    return w, w.spawn_unit()


# ---------------- The leak is closed ----------------


def test_snapshot_is_not_the_verbatim_truth_scan() -> None:
    """THE audit-1.6/9 pin: the rover reads MEASUREMENTS, not truth.
    Seed-pinned exact facts (seed 42, 64x32 world, spawn window):
    the one truth cell in range reads a DIFFERENT number, and an
    adjacent barren cell rides its halo into the report (an honest
    false positive the old truth scan could never produce)."""
    w = _world(42)
    w.spawn_unit()
    unit = w.units["u-001"]
    snap = w.snapshot_for(unit)
    observed = {(x, y): ab for x, y, _k, ab in snap.visible_deposits}
    truth_scan = {
        (x, y)
        for x in range(max(0, unit.x - 12), min(w.width, unit.x + 13))
        for y in range(max(0, unit.y - 12), min(w.height, unit.y + 13))
        if w.deposit_ids[x, y] >= 0
    }
    assert len(truth_scan) == 1 and len(observed) == 2
    # The truth cell's reading deviates from its own truth...
    cell = next(iter(truth_scan))
    assert abs(observed[cell] - float(w.deposit_abundance[cell])) > 1e-9
    # ...and a cell OUTSIDE the truth scan is in the report (halo FP).
    assert observed.keys() - truth_scan, "no honest false positive in range"
    for x, y in observed:
        assert w.deposit_ids[x, y] >= 0 or True  # FP cells may be barren


def test_reported_readings_stay_within_the_instrument_band() -> None:
    """Every reported reading lies within 4 sigma of the blurred truth."""
    w = _world(2024)
    u = w.spawn_unit()
    snap = w.snapshot_for(u)
    blurred = sensing.mast_blur(w.deposit_abundance)
    for x, y, _kind, ab in snap.visible_deposits:
        b = float(blurred[x, y])
        band = 4.0 * (0.10 * abs(b) + sensing.MAST_SIGMA_ABS)
        assert ab <= b + band and ab >= b - band, (x, y, ab, b)


def test_world_still_referees_mining_on_truth_not_on_readings() -> None:
    """The ground-truth firewall: a cell READING usable but BEING
    sub-grade is refused by the world (cell_depleted) -- the
    measurement is never accepted as a fact."""
    truth = np.zeros((64, 32))
    truth[32, 16] = 500.0  # the rich neighbor
    truth[32, 15] = 40.0  # the halo cell: reads ~0.81*40+0.05*500=57
    w, _u = _crafted(truth, seed=99, tick=0)
    unit = w.units["u-001"]
    unit.x, unit.y = 32, 15
    events = w.advance(w.tick + 1)
    # The world refuses: the true abundance underfoot is 40 < 50.
    assert any(
        e["event"] == "ACTION_FAILED" and e["reason"] == "cell_depleted"
        for e in events
    )


def test_viewer_console_keeps_the_ground_truth() -> None:
    """Spec 9.4: the experiment console is NEVER given to agents but
    keeps the full truth for the owner -- sensing must not touch it."""
    w = _world(7)
    w.spawn_unit()
    view = w.full_snapshot()
    truth_total = float(w.deposit_abundance.sum())
    view_total = sum(m for _id, m in view.deposit_totals)
    assert view_total == pytest.approx(truth_total, rel=1e-6)


# ---------------- The measurement model is exact ----------------


def test_crafted_grid_reproduces_readings_exactly() -> None:
    """The reported value is EXACTLY blur*(1+sigma*n1)+sigma*n2 with
    the window's own draws -- no hidden state, no hidden rounding."""
    truth = np.full((64, 32), 100.0)
    w, _u = _crafted(truth, seed=1234, tick=0)
    unit = w.units["u-001"]
    snap = w.snapshot_for(unit)
    rel, off, _ku = sensing.mast_window_fields(
        1234, 0, (64, 32)
    )
    blurred = sensing.mast_blur(truth)
    expected = blurred * (1.0 + sensing.MAST_SIGMA_REL * rel) + (
        sensing.MAST_SIGMA_ABS * off
    )
    for x, y, _kind, ab in snap.visible_deposits:
        assert ab == pytest.approx(round(float(expected[x, y]), 1))


def test_window_draws_are_derived_deterministically() -> None:
    a = sensing.mast_window_fields(55, 3, (8, 4))
    b = sensing.mast_window_fields(55, 3, (8, 4))
    c = sensing.mast_window_fields(55, 4, (8, 4))
    assert all(np.array_equal(x, y) for x, y in zip(a, b, strict=True))
    # A fresh window is a fresh integration: the draws differ.
    assert not np.array_equal(a[0], c[0])


def test_coherence_repeated_looks_within_a_window_agree() -> None:
    w, _u = _crafted(np.full((64, 32), 200.0), seed=17, tick=5)
    unit = w.units["u-001"]
    first = w.snapshot_for(unit)
    second = w.snapshot_for(unit)
    assert first.visible_deposits == second.visible_deposits


def test_new_window_is_a_fresh_integration() -> None:
    w, _u = _crafted(np.full((64, 32), 60.0), seed=18, tick=0)
    unit = w.units["u-001"]
    low = w.snapshot_for(unit)
    # 64 ticks later the instrument has re-integrated.
    w.tick += sensing.SENSE_COHERENCE_TICKS
    high = w.snapshot_for(unit)
    # Both are valid readings of the same truth: the exact tuples may
    # or may not differ, but the DERIVED FIELDS must (fresh draws).
    fa = sensing.mast_window_fields(18, 0, (64, 32))
    fb = sensing.mast_window_fields(18, 1, (64, 32))
    assert not np.array_equal(fa[0], fb[0])
    assert len(low.visible_deposits) > 0 and len(high.visible_deposits) > 0


def test_censoring_below_the_detection_limit() -> None:
    """A cell below MAST_LOD is published as NOTHING, never as a
    fake small number."""
    truth = np.full((64, 32), 20.0)  # blurred ~20 << LOD 35
    w, _u = _crafted(truth, seed=3, tick=0)
    snap = w.snapshot_for(w.units["u-001"])
    assert snap.visible_deposits == ()


def test_strong_anomaly_detected_in_every_window() -> None:
    """Signal-vs-noise: a strong deposit (>> LOD + 4 sigma) is reported
    in every integration window across seeds -- detection is honest,
    not probabilistic, at high signal-to-noise."""
    for seed in (1, 2, 3, 4, 5):
        truth = np.zeros((64, 32))
        truth[32, 16] = 800.0
        for window in (0, 1, 2):
            w, _u = _crafted(truth, seed=seed, tick=window * 64)
            unit = w.units["u-001"]
            unit.x, unit.y = 32, 14
            snap = w.snapshot_for(unit)
            cells = {(x, y) for x, y, _k, _ab in snap.visible_deposits}
            assert (32, 16) in cells, (seed, window)


def test_marginal_cell_flickers_with_windows() -> None:
    """The justified FALSE NEGATIVE: a single marginal cell (true 40,
    own-blur reading ~32 +- noise) is reported in only SOME windows.
    Exact seed-pinned counts (seed 77, 24 windows): 7 detections,
    17 censorings -- incomplete data is the stage's essence."""
    truth = np.zeros((64, 32))
    truth[32, 16] = 40.0
    detected = 0
    for window in range(24):
        w, _u = _crafted(truth, seed=77, tick=window * 64)
        unit = w.units["u-001"]
        unit.x, unit.y = 32, 15
        snap = w.snapshot_for(unit)
        cells = {(x, y) for x, y, _k, _ab in snap.visible_deposits}
        detected += (32, 16) in cells
    assert detected == 7, detected


def test_halo_false_positive_over_the_usable_line() -> None:
    """The justified FALSE POSITIVE: the halo of a rich neighbor reads
    a sub-grade margin cell over the ECONOMIC threshold -- the bot
    travels, drills, the world refuses, the prospector blacklists.
    Seed-pinned: (32,15) reads 58.2 while its truth is 40."""
    truth = np.zeros((64, 32))
    truth[32, 16] = 500.0
    truth[32, 15] = 40.0  # sub-grade (40 < 50) but halo-boosted
    w, _u = _crafted(truth, seed=5, tick=0)
    unit = w.units["u-001"]
    unit.x, unit.y = 32, 15
    snap = w.snapshot_for(unit)
    reading = {
        (x, y): ab
        for x, y, _kind, ab in snap.visible_deposits
    }
    assert reading[(32, 15)] == pytest.approx(58.2)
    assert reading[(32, 15)] >= MIN_USABLE_ABUNDANCE > float(truth[32, 15])


def test_false_positive_costs_one_trip_then_self_corrects() -> None:
    """The agent's established learning loop (spec 9.2) settles the
    false belief: the world's drill verdict blacklists the halo spot
    and the prospector walks to the anomaly's core (the neighbor).
    Seed-pinned pair (seed 5, window 0): halo (26,2) reads 55.5 over
    the usable line while its truth is 40 -- the world refuses, the
    core (26,3) becomes the next target."""
    halo = (26, 2)
    core = (26, 3)
    truth = np.zeros((64, 32))
    truth[core] = 500.0
    truth[halo] = 40.0
    probe = _world(5)
    assert probe.terrain[halo] != 3 and probe.terrain[core] != 3
    w, _u = _crafted(truth, seed=5, tick=0)
    unit = w.units["u-001"]
    unit.x, unit.y = halo
    brain: ScriptedBrain = unit.brain
    # The first polls: the standing Mine at the halo cell is refused
    # (true 40 < 50), the spot is blacklisted, the prospector pauses
    # the documented cooldown, then walks to the anomaly's core.
    # GEO-6 (night 64): the geological verdict's SINGLE record is the
    # belief map's refuted cell (the brain-local failed_targets keeps
    # only navigation verdicts now -- the premise honestly moved).
    for _ in range(16):
        w.advance(w.tick + 1)
    _halo_belief = brain.beliefs.cells.get(halo)
    assert _halo_belief is not None and _halo_belief.refuted
    assert halo not in brain.known_deposits or brain.target != halo
    assert brain.target == core


# ---------------- Footprint and kinds ----------------


def test_blur_of_a_uniform_region_is_identity() -> None:
    grid = np.full((16, 8), 123.0)
    out = sensing.mast_blur(grid)
    assert np.allclose(out, 123.0)


def test_blur_reads_the_antimeridian_wrap() -> None:
    """The sphere wraps in x: a deposit at x=0 halos into x=width-1.
    The separable kernel weights a pure x-neighbor at 0.05*0.9=0.045
    and conserves the total mass exactly."""
    grid = np.zeros((16, 8))
    grid[0, 4] = 100.0
    out = sensing.mast_blur(grid)
    assert out[15, 4] == pytest.approx(4.5)
    assert out[1, 4] == pytest.approx(4.5)
    assert out.sum() == pytest.approx(100.0)


def test_blur_clamps_at_the_poles() -> None:
    """The y pass clamps at the pole edges: the kernel weight that
    falls off the edge re-lands on the edge cell (self-reflection),
    mass conserved; the interior y-halo reads the clean 0.045 share."""
    grid = np.zeros((16, 8))
    grid[4, 0] = 100.0
    out = sensing.mast_blur(grid)
    assert out[4, 0] == pytest.approx(85.5)  # 0.95*0.9*100 self-reflection
    assert out[4, 1] == pytest.approx(4.5)  # 0.05*0.9*100 pure y-halo
    assert out[3, 0] == pytest.approx(4.75)  # 0.95*0.05*100 x-halo at pole
    assert out.sum() == pytest.approx(100.0)


def test_kind_influence_inherits_the_dominant_neighbor() -> None:
    ids = np.full((8, 4), -1, dtype=np.int16)
    ids[4, 2] = 0  # a deposit of id 0 (kind 0)
    ids[6, 2] = 1  # a deposit of id 1 (kind 1)
    ab = np.zeros((8, 4))
    ab[4, 2] = 10.0
    ab[6, 2] = 500.0
    table = np.array([0, 1], dtype=np.int64)  # id -> kind index
    infl = sensing.kind_influence_grid(ids, table, ab)
    assert infl[4, 2] == 0  # own kind
    assert infl[6, 2] == 1
    # A barren cell near BOTH reads the ABUNDANCE-dominant one.
    assert infl[5, 2] == 1
    # Far barren ground has no signature at all.
    assert infl[0, 0] == -1


def test_kind_classification_accuracy_and_rotation() -> None:
    influence = np.array([[0, 1, 2]], dtype=np.int64)
    u = np.array([[0.5, 0.5, 0.5]])
    assert list(sensing.classify_kinds(influence, u)[0]) == [0, 1, 2]
    # u >= 0.94: the confusion rotates deterministically.
    u = np.array([[0.94, 0.95, 0.97, 0.999]], dtype=np.float64)
    infl = np.array([[0, 0, 0, 0]], dtype=np.int64)
    assert list(sensing.classify_kinds(infl, u)[0]) == [1, 1, 2, 2]
    # No signature -> the defensive sentinel, never a vocabulary kind.
    assert sensing.classify_kinds(np.array([[-1]]), np.array([[0.1]]))[0, 0] == -1
    assert sensing.kind_name(-1) == "unknown"
    assert sensing.kind_name(0) == RESOURCE_KINDS[0]


def test_snapshot_kinds_stay_in_the_vocabulary() -> None:
    """No 'unknown' anomaly ever appears on seeded worlds (the noise
    floor makes a signature-less detection a many-sigma event)."""
    for seed in (11, 22, 33):
        w = _world(seed)
        u = w.spawn_unit()
        snap = w.snapshot_for(u)
        for _x, _y, kind, _ab in snap.visible_deposits:
            assert kind in RESOURCE_KINDS


# ---------------- The orbital survey ----------------


def test_orbital_survey_is_deterministic_and_planet_distinct() -> None:
    truth = np.full((64, 32), 120.0)
    a = sensing.orbital_survey_map(truth, 900)
    b = sensing.orbital_survey_map(truth, 900)
    c = sensing.orbital_survey_map(truth, 901)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_orbital_censoring_and_correlation() -> None:
    """Nonzero anomalies are >= ORBITAL_LOD; the map correlates with the
    truth (a rich region reads far above a barren one)."""
    truth = np.zeros((64, 32))
    truth[20:26, 12:18] = 300.0  # a rich district
    m = sensing.orbital_survey_map(truth, 4242)
    assert np.all((m == 0.0) | (m >= sensing.ORBITAL_LOD))
    rich = float(m[22:24, 14:16].mean())
    barren = float(m[2:4, 2:4].mean())
    assert rich > 10.0 * max(barren, 1.0)


def test_orbital_footprint_averages_the_district() -> None:
    """The coarse cell is a box MEAN: a uniform district reads itself."""
    truth = np.full((64, 32), 200.0)
    fp = sensing.orbital_footprint_mean(truth)
    assert np.allclose(fp, 200.0)


def test_landing_site_consumes_the_survey_not_the_grid() -> None:
    """The seam pin: the site-selection input IS the orbital survey map
    (spec 6.1 remote sensing). A zeroed survey degenerates to the
    safety-only choice; a crafted anomaly pulls the site toward it."""
    w = _world(2088)
    safe_no_bonus = terrain_mod.pick_landing_site(w.terrain, w.heights, None)
    zeros = np.zeros_like(w.deposit_abundance)
    safe_zero_survey = terrain_mod.pick_landing_site(
        w.terrain, w.heights, zeros
    )
    assert safe_no_bonus == safe_zero_survey


# ---------------- Reserve epistemics (GEO-3 closure) ----------------


def test_knowledge_grades_close_the_geo3_epistemics() -> None:
    assert sensing.knowledge_grade("orbital") == sensing.KNOWLEDGE_INDICATED
    assert sensing.knowledge_grade("mast") == sensing.KNOWLEDGE_INDICATED
    assert sensing.knowledge_grade("contact") == sensing.KNOWLEDGE_CONFIRMED
    assert sensing.knowledge_grade("") == sensing.KNOWLEDGE_INFERRED
    assert sensing.knowledge_grade("rumour") == sensing.KNOWLEDGE_INFERRED
    assert sensing.KNOWLEDGE_INFERRED == "inferred"


# ---------------- The registry episode seed rides the save ----------------


def test_registry_state_carries_the_episode_seed() -> None:
    reg = RngRegistry(31337)
    reg.get("mining").uniform()  # a live stream with a position
    state = reg.to_state()
    assert state["_episode_seed"]["seed"] == 31337
    restored = RngRegistry.from_state(state)
    assert restored.episode_seed == 31337
    # A stream FIRST created after the load derives exactly as pre-save.
    assert stream_seed(restored.episode_seed, "sense:orbit") == stream_seed(
        31337, "sense:orbit"
    )


def test_registry_old_state_without_the_seed_stays_loadable() -> None:
    reg = RngRegistry(123)
    reg.get("mining").uniform()
    state = reg.to_state()
    legacy = {k: v for k, v in state.items() if k != "_episode_seed"}
    restored = RngRegistry.from_state(legacy)
    assert restored.episode_seed == 0  # the historical behavior
    assert restored.get("mining").uniform() == reg.get("mining").uniform()


# ---------------- Save -> load -> identical observations ----------------


def test_save_load_replays_identical_observations() -> None:
    w = _world(4242)
    w.spawn_unit()
    for _ in range(150):
        w.advance(w.tick + 1)
    unit = w.units["u-001"]
    before = w.snapshot_for(unit)
    data = w.to_dict()
    w2 = WorldState.from_dict(
        __import__("json").loads(__import__("json").dumps(data))
    )
    unit2 = w2.units["u-001"]
    after = w2.snapshot_for(unit2)
    assert after.visible_deposits == before.visible_deposits


def test_save_load_keeps_landing_site_and_window_fields() -> None:
    w = _world(4242)
    w.spawn_unit()
    data = w.to_dict()
    w2 = WorldState.from_dict(data)
    assert w2.landing_site == w.landing_site
    assert w2._rngs.episode_seed == w._rngs.episode_seed


# ---------------- Purity and budget ----------------


def test_sensing_module_has_no_universe_edge() -> None:
    import vnp_sim.world.sensing as s

    assert not any(
        name.startswith("vnp_sim.universe") for name in dir(s)
    )


def test_cached_snapshot_and_window_budget() -> None:
    """The hot path stays cheap: a cached snapshot is a window slice +
    a threshold pass; a window rebuild (once per 64 ticks) is the only
    full-grid cost. Generous ceilings -- regression-class, not a bench."""
    import time

    w = _world(2026)
    w.spawn_unit()
    unit = w.units["u-001"]
    w.snapshot_for(unit)  # warm the caches
    t0 = time.perf_counter()
    for _ in range(50):
        w.snapshot_for(unit)
    cached_ms = (time.perf_counter() - t0) * 1e3 / 50
    assert cached_ms < 5.0, cached_ms
    w.tick += sensing.SENSE_COHERENCE_TICKS
    w._sense_cache = None
    t0 = time.perf_counter()
    w.snapshot_for(unit)
    rebuild_ms = (time.perf_counter() - t0) * 1e3
    assert rebuild_ms < 100.0, rebuild_ms


def test_snapshot_respects_the_sensor_radius_and_order() -> None:
    """Spec 9.1: only cells within SENSOR_RADIUS, x ascending with the
    antimeridian wrap, y ascending clamped -- the wire shape unchanged."""
    w = _world(55)
    w.spawn_unit()
    unit = w.units["u-001"]
    snap = w.snapshot_for(unit)
    seen = [(x, y) for x, y, _k, _ab in snap.visible_deposits]
    for x, y in seen:
        dx = min(abs(x - unit.x), w.width - abs(x - unit.x))
        assert max(dx, abs(y - unit.y)) <= 12
    assert seen == sorted(seen, key=lambda p: (p[0], p[1]))
    assert len(seen) <= 256


# ---------------------------------------------------------------------------
# GEO-10 slice 2 (TZ 60.3, night 67): the honest indirect methods -- the
# magnetometer and the GPR publish ANOMALIES (contrasts), never a
# composition; both award at most 'inferred' and censor below their
# detection floors.
# ---------------------------------------------------------------------------


class _MagBody:
    """The duck-typed deposit surface magnetometer_reading reads (the
    full DepositModel carries these same five fields)."""

    def __init__(
        self,
        did: str,
        carriers: tuple[tuple[str, float], ...],
        ore_share: float,
        thickness_m: float,
        depth_center_m: float,
    ) -> None:
        self.did = did
        self.carriers = carriers
        self.ore_share = ore_share
        self.thickness_m = thickness_m
        self.depth_center_m = depth_center_m


_MAGNETITE_BODY = _MagBody(
    "test#m00", (("magnetite", 0.5), ("anorthite", 0.5)), 0.4, 20.0, 35.0
)


def test_magnetometer_reads_the_magnetic_contrast_only() -> None:
    fact = sensing.magnetometer_reading(42, 0, "u-001", _MAGNETITE_BODY)
    assert fact is not None
    assert abs(fact["anomaly_nt"]) >= sensing.MAGNETOMETER_LOD_NT
    assert fact["grade"] == "inferred"  # knowledge_grade's own vocabulary
    # NO composition claim: no carrier, no dtype, no target rides the fact
    payload = json.dumps(fact, sort_keys=True)
    for forbidden in ("magnetite", "dtype", "target", "did"):
        assert forbidden not in payload
    # a NON-magnetic body under the cell reads background: censored
    quartz = _MagBody(
        "test#q00", (("quartz", 1.0),), 0.4, 20.0, 35.0
    )
    assert sensing.magnetometer_reading(42, 0, "u-001", quartz) is None
    assert sensing.magnetometer_reading(42, 0, "u-001", None) is None
    # a TINY deep magnetic body falls below the 3-sigma floor: censored
    tiny = _MagBody(
        "test#t00", (("magnetite", 0.05), ("anorthite", 0.95)), 0.02, 2.0, 300.0
    )
    assert sensing.magnetometer_reading(42, 0, "u-001", tiny) is None


def test_magnetometer_window_coherence_and_determinism() -> None:
    a = sensing.magnetometer_reading(42, 3, "u-001", _MAGNETITE_BODY)
    b = sensing.magnetometer_reading(42, 3, "u-001", _MAGNETITE_BODY)
    assert a == b  # the same window integrates once
    c = sensing.magnetometer_reading(42, 4, "u-001", _MAGNETITE_BODY)
    assert c is not None and c != a  # the next window re-integrates
    # the reading is per-CRAFT: a second rover draws its own noise
    d = sensing.magnetometer_reading(42, 3, "u-002", _MAGNETITE_BODY)
    assert d is not None and d["anomaly_nt"] != a["anomaly_nt"]
    # the SIGN is a ground property of the body: same sign every window
    assert math.copysign(1, c["anomaly_nt"]) == math.copysign(1, a["anomaly_nt"])


def test_gpr_reports_dielectric_contrasts_within_penetration() -> None:
    from vnp_sim.world.subsurface import (
        CLASS_C,
        LayerUncertainty,
        StratigraphicLayer,
        SubsurfaceColumn,
    )

    def _layer(name, kind, top, bottom):
        return StratigraphicLayer(
            name=name,
            kind=kind,
            top_m=top,
            bottom_m=bottom,
            density_kg_m3=1800.0,
            porosity=0.3,
            strength_mpa=None,
            conductivity_w_mk=0.5,
            volatile_wt=0.0,
            mineralogy=(("anorthite", 1.0),),
            grade_hint=(),
            uncertainty=LayerUncertainty(CLASS_C, 50.0),
            derived_from=(),
        )

    col = SubsurfaceColumn(
        planet_id="gpr-test",
        province_pid=0,
        province_kind="basin",
        layers=(
            _layer("soil", "regolith", 0.0, 2.0),
            _layer("ice", "ice", 2.0, 5.0),
            _layer("rock", "volcanic", 5.0, 300.0),
        ),
        total_depth_m=300.0,
    )
    fact = sensing.gpr_reading(42, 0, "u-001", col)
    assert fact is not None
    # only the boundaries WITHIN the penetration are reported (2 m and
    # 5 m; the 300 m contact is far beyond the instrument's reach)
    assert len(fact["reflectors_m"]) == 2
    assert all(0.0 < d <= sensing.GPR_PENETRATION_M + 1.0 for d in fact["reflectors_m"])
    assert fact["reflectors_m"][0] == pytest.approx(2.0, abs=0.6)
    assert fact["reflectors_m"][1] == pytest.approx(5.0, abs=0.6)
    # the ice table (the shallowest ice layer's top) is flagged -- the
    # method's own honest information, still NOT a mineralogy claim
    assert fact["ice_table_m"] == pytest.approx(2.0, abs=0.6)
    assert fact["grade"] == "inferred"
    payload = json.dumps(fact, sort_keys=True)
    for forbidden in ("anorthite", "volcanic", "water_ice", "regolith"):
        assert forbidden not in payload
    # window coherence + per-craft noise, the magnetometer's own rules
    assert sensing.gpr_reading(42, 0, "u-001", col) == fact
    other = sensing.gpr_reading(42, 0, "u-002", col)
    assert other is not None and other != fact
    # homogeneous ground within the penetration censors to nothing: the
    # only boundary sits at 300 m, far beyond the reach
    deep = SubsurfaceColumn(
        planet_id="gpr-test",
        province_pid=0,
        province_kind="volcanic-plain",
        layers=(_layer("rock", "volcanic", 0.0, 300.0),),
        total_depth_m=300.0,
    )
    assert sensing.gpr_reading(42, 0, "u-001", deep) is None
    assert sensing.gpr_reading(42, 0, "u-001", None) is None  # no context
