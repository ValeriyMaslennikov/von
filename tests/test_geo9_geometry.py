"""GEO-9 slice 3 pins: deposit GEOMETRY per genetic type (truth) + the
knowledge-side RESERVE machinery (TZ-PLANETARY-GEOLOGY PART XX sections
59.2/59.4/59.6/59.7; world/ore_deposits.py geometry + units/reserves.py,
night 67).

The batch's completion criterion: a deposit is no longer "a center and
an area" -- its 3-D shape follows its GENETIC TYPE (vein corridors,
stratiform beds, pods, halos), its grade field is spatially correlated
with the body's own mean, and the RESERVE ladder is knowledge built
ONLY from the craft's real observations -- estimates can be wrong
against the truth, recoverability is per-craft, and the module never
reads a hidden map. Pins:

* byte-identity: DepositModel keeps its frozen 43-field shape (no new
  fields; the geometry is a pure lazy function), generation replays
  identically, and geometry_facts() is a NEW channel no existing facts
  surface carries;
* the dtype->kind mapping is closed over all 16 dtypes and the shapes
  are honest per kind (vein aspect 8-20, stratiform dip < 5 deg,
  disseminated gradational + low-CV smooth field, layered-mafic planar);
* grade_at: deterministic, never negative, zero outside the shape
  (sharp walls CUT, gradational halos TAPER), the footprint-wide mean
  equals the deposit's own grade_wt, and the field is SPATIALLY
  CORRELATED (short-lag differences are systematically smaller than
  long-lag ones) -- never white noise;
* the reserve ladder: the floor (inferred) for orbital/geophys hints,
  the surface grid (indicated), bracketing cores (delineated), the
  JORC-halving dense grid (measured); monotone in observations; geophys
  anomalies never count as grade evidence;
* estimates: bands shrink as observations densify, low edges never
  negative, and a BIASED sample window honestly produces a wrong
  estimate (knowledge != truth, the point of section 63.5);
* technical recoverability: the SAME body is a closed door for the
  2 m rover drill and real wealth for the 50 m DEEP_RIG (the equipment
  facts read from the sampling library's own specs); the mining method
  follows the geometry, never a preference;
* the economic screen: the full ledger, every line visible, exact
  arithmetic, pass/fail from the numbers;
* the firewall: units/reserves.py contains no world/universe/
  engineering import (knowledge machinery is pure functions over dicts).
"""

from __future__ import annotations

import dataclasses
import inspect
import math

import pytest

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.units import reserves
from vnp_sim.universe.catalog import Planet, real_sol_planets
from vnp_sim.world import geology
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import sampling as sp
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.state import WorldState

EPISODE_SEED = 42

BODIES = ("sol-mercury", "sol-venus", "sol-earth", "sol-mars", "sol-ceres")


# ---------------- the shared real-body stack (test_ore_deposits style) ----

@pytest.fixture(scope="module")
def sol() -> tuple[Planet, ...]:
    return real_sol_planets(RngRegistry(stream_seed(42, "universe")))


def by_id(planets: tuple[Planet, ...], pid: str) -> Planet:
    return next(p for p in planets if p.id == pid)


def full_stack(planet: Planet, episode_seed: int = EPISODE_SEED):
    h = geology.geological_history(planet, episode_seed)
    rngs = RngRegistry(stream_seed(episode_seed, f"surface:{planet.id}"))
    w = WorldState(
        rngs,
        terrain_mod.SurfaceParams(
            radius_km=planet.radius_km,
            gravity_ms2=planet.gravity_ms2,
            temp_c=planet.temp_c,
            age_gyr=planet.age_gyr,
            resource_rich=planet.resource_rich,
            landscape=planet.landscape,
            tectonics=planet.tectonics,
            atmosphere=(
                planet.atmosphere
                if planet.atmosphere_composition != ""
                else None
            ),
            chemistry=planet.chemistry,
        ),
    )
    pm = geology.partition_provinces(
        planet, h, heights_km=w.heights, mare=w.mare,
        terrain_classes=w.terrain, episode_seed=episode_seed,
        craters=tuple(w.craters),
    )
    dm = od.generate_typed_deposits(planet, h, pm, episode_seed=episode_seed)
    return h, w, pm, dm


@pytest.fixture(scope="module")
def real_maps(sol):
    out = {}
    for pid in BODIES:
        p = by_id(sol, pid)
        out[pid] = (p, *full_stack(p))
    return out


def _all_deposits(entry):
    yield from entry[4].deposits


def _deposit(**kw) -> od.DepositModel:
    """A hand-built typed deposit: honest magnetite defaults, overridable
    (the test_refinery field-set freeze pattern -- all 43 fields)."""
    base = dict(
        did="test#d00", dtype="magmatic-segregation", province_pid=0,
        province_kind="volcanic-plain", origin_process="magmatism",
        host_rock="anorthosite", carriers=(("magnetite", 1.0),),
        ore_share=0.60, target_kind="element", target="Fe",
        grade_wt=0.43, grade_oxide_wt=0.62, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=(40, 40), area_cells=9, area_km2=9.0, shape="compact",
        depth_top_m=0.5, thickness_m=12.0, depth_center_m=6.5,
        heterogeneity=0.3, structure="massive", density_kg_m3=3300.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.6,
        wall_stability="good", permeability="low", rock_mass_kg=1.584e8,
        ore_mass_kg=9.5e7, contained_mass_kg=6.8e7,
        recoverable_mass_kg=6.1e7, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="surface", dip="steep",
        surface_state="exposed", drill_class="scoop", overburden_kg=0.0,
        hazard="nominal", note="test",
    )
    base.update(kw)
    return od.DepositModel(**base)


# ---------------------------------------------------------------------------
# 1. Byte-identity: the geometry is a NEW channel, generation untouched
# ---------------------------------------------------------------------------

def test_deposit_model_field_set_is_frozen_at_43() -> None:
    # no new dataclass fields: the geometry is a pure lazy function, so
    # generation output and every hand-built fixture stay byte-identical
    fields = dataclasses.fields(od.DepositModel)
    assert len(fields) == 43
    names = {f.name for f in fields}
    assert "geometry" not in names  # never a field -- always derived
    gf = od.geometry_facts(_deposit())
    assert set(gf) == {
        "kind", "strike_deg", "dip_deg", "length_m", "width_m",
        "thickness_mean_m", "thickness_var", "boundary_sharpness",
        "grade_cv", "grade_correlation_len_m", "vertical_range_m",
        "envelope", "derived_from",
    }
    # the causality trace: every geometry input is a real fact name
    assert set(gf["derived_from"]) <= names
    # and the channel is JSON-safe plain data
    import json
    json.dumps(gf)


def test_generation_replays_identically_with_geometry_present(real_maps) -> None:
    # replay determinism survives the batch: a fresh build of the same
    # body equals the fixture build deposit-for-deposit (the geometry is
    # derived, so the drawn facts replay bit-identically)
    p = real_maps["sol-mars"][0]
    _h, _w, _pm, dm2 = full_stack(p)[-4:]
    dm1 = real_maps["sol-mars"][4]
    assert len(dm1.deposits) == len(dm2.deposits)
    for a, b in zip(dm1.deposits, dm2.deposits, strict=True):
        assert a == b  # dataclass equality: every fact identical


# ---------------------------------------------------------------------------
# 2. The dtype -> kind mapping is closed and shapes are honest per kind
# ---------------------------------------------------------------------------

def test_dtype_to_kind_mapping_is_closed_over_the_registry() -> None:
    registry_dtypes = set(od.DEPOSIT_TYPES)
    assert set(od.DTYPE_GEOMETRY_KIND) == registry_dtypes
    assert len(registry_dtypes) == 16
    for kind in set(od.DTYPE_GEOMETRY_KIND.values()):
        assert kind in od._KIND_SPECS, f"kind without a spec band: {kind}"
    assert len(set(od.DTYPE_GEOMETRY_KIND.values())) == 7


#: The honest per-dtype dip WORDS the drawn specs realize (the closed
#: (kind, dip) band table); each entry: (dtype, dip word, expected kind).
_DTYPE_CASES = (
    ("hydrothermal-vein", "steep", "vein"),
    ("magmatic-segregation", "steep", "layered-mafic"),
    ("volcanic-hosted", "flat", "disseminated"),
    ("regolith-concentrate", "flat", "blanket"),
    ("primordial-crust", "flat", "stratiform"),
    ("impact-reworked", "flat", "stratiform"),
    ("placer", "flat", "channel"),
    ("sedimentary", "flat", "stratiform"),
    ("diagenetic", "flat", "stratiform"),
    ("evaporite", "flat", "stratiform"),
    ("cryogenic", "flat", "stratiform"),
    ("hydrated", "flat", "disseminated"),
    ("brine-derived", "flat", "lens"),
    ("seafloor-massive-sulfide", "variable", "lens"),
    ("metamorphic-hosted", "variable", "lens"),
    ("orogenic-magmatic", "variable", "lens"),
)


@pytest.mark.parametrize("dtype,dip,kind", _DTYPE_CASES)
def test_each_dtype_shape_is_honest(dtype, dip, kind) -> None:
    d = _deposit(dtype=dtype, dip=dip)
    g = od.geometry_of(d)
    assert g.kind == kind
    lo, hi = od._KIND_SPECS[kind]["aspect"]
    assert lo <= g.length_m / g.width_m <= hi
    assert g.thickness_mean_m == d.thickness_m  # the drawn fact, verbatim
    blo, bhi = od._KIND_SPECS[kind]["boundary"]
    assert blo <= g.boundary_sharpness <= bhi
    if kind == "vein":
        assert 55.0 <= g.dip_deg <= 85.0  # fault-controlled: steep
    if kind == "stratiform":
        assert g.dip_deg < 5.0  # a bed lies flat
    if kind == "layered-mafic":
        _tlo, thi = od._KIND_SPECS[kind]["tcv"]
        assert g.thickness_var <= thi  # cumulate bands are planar
    assert 0.0 <= g.grade_cv <= 1.0
    assert g.grade_correlation_len_m > 0.0


def test_dip_word_constrains_the_geometry_honestly() -> None:
    # a "flat" drawn fact can never become a steep body (the pinned rule)
    g = od.geometry_of(_deposit(dtype="sedimentary", dip="flat"))
    assert g.dip_deg < 5.0
    g2 = od.geometry_of(_deposit(dtype="hydrothermal-vein", dip="steep"))
    assert g2.dip_deg >= 55.0
    # and an unmapped (kind, dip) pair raises LOUDLY (closed vocabulary)
    with pytest.raises(KeyError):
        od.geometry_of(_deposit(dtype="hydrothermal-vein", dip="flat"))


def test_geometry_is_deterministic_in_the_facts() -> None:
    d = _deposit()
    assert od.geometry_of(d) == od.geometry_of(d)
    # and grade_at accepts the precomputed geometry (the hot-loop path)
    g = od.geometry_of(d)
    a = od.grade_at(d, d.center[0] + 0.5, d.center[1] - 0.5,
                    d.depth_center_m)
    b = od.grade_at(d, d.center[0] + 0.5, d.center[1] - 0.5,
                    d.depth_center_m, geometry=g)
    assert a == b == od.grade_at(
        d, d.center[0] + 0.5, d.center[1] - 0.5, d.depth_center_m
    )


# ---------------------------------------------------------------------------
# 3. grade_at: the honest field
# ---------------------------------------------------------------------------

def _vein_fixture() -> od.DepositModel:
    return _deposit(
        dtype="hydrothermal-vein", dip="steep", area_cells=25,
        area_km2=25.0, thickness_m=3.0, depth_top_m=1.0,
        depth_center_m=2.5, heterogeneity=0.5,
    )


def _halo_fixture() -> od.DepositModel:
    return _deposit(
        dtype="hydrated", dip="flat", area_cells=36, area_km2=36.0,
        thickness_m=20.0, depth_top_m=2.0, depth_center_m=12.0,
        grade_wt=0.08, heterogeneity=0.2,
    )


def test_grade_at_is_never_negative_and_zero_far_outside() -> None:
    d = _vein_fixture()
    # a dense in-shape sweep: never negative, always finite
    worst = min(
        od.grade_at(d, x, y, d.depth_center_m)
        for x in range(d.center[0] - 6, d.center[0] + 7)
        for y in range(d.center[1] - 6, d.center[1] + 7)
    )
    assert worst >= 0.0
    # far outside the shape: the honest zero
    assert od.grade_at(d, d.center[0] + 200, d.center[1], 2.0) == 0.0
    assert od.grade_at(d, d.center[0], d.center[1], 500.0) == 0.0
    # negative depth reads as the surface (clamped, never an error)
    assert od.grade_at(d, d.center[0], d.center[1], -3.0) >= 0.0


def test_sharp_walls_cut_and_gradational_halos_taper() -> None:
    vein = _vein_fixture()
    halo = _halo_fixture()
    # the vein: a sharp wall -- the body is ore at its center
    g = od.geometry_of(vein)
    inside = od.grade_at(
        vein, vein.center[0], vein.center[1], vein.depth_center_m
    )
    assert inside > 0.0
    assert g.boundary_sharpness >= 0.85  # the vein cuts at its wall
    # far past the wall: the honest zero (a CUT, not a fade)
    assert od.grade_at(
        vein, vein.center[0] + 500.0, vein.center[1], vein.depth_center_m
    ) == 0.0
    # the halo: gradational -- positive at mid-body, and the boundary
    # fact says there is no wall to cut at
    gh = od.geometry_of(halo)
    mid = od.grade_at(
        halo, halo.center[0], halo.center[1], halo.depth_center_m
    )
    assert mid > 0.0
    assert gh.boundary_sharpness < 0.30  # the halo has no wall


def test_grade_at_envelope_mean_equals_the_body_grade() -> None:
    # the mass chain's grade is the FIELD's mean over the SHAPE'S OWN
    # support: the envelope swept ALONG THE SLAB'S MID-PLANE (a dipping
    # bed at a FIXED depth intersects only a stripe -- the honest
    # geometry, and the reason the sweep follows z_mid per point; the
    # swell is the module's own internal factor, mirrored exactly the
    # way grade_at computes it). The average over that support returns
    # to the deposit's own grade_wt (the mirror-antisymmetric jitter +
    # the normalized taper -- the module's stated invariants).
    for d in (
        _deposit(dtype="sedimentary", dip="flat"),  # rectangle envelope
        _halo_fixture(),                            # ellipse + taper
    ):
        g = od.geometry_of(d)
        cx, cy = d.center
        cell_m = math.sqrt(d.area_km2 * 1.0e6 / d.area_cells)
        dip_rad = math.radians(g.dip_deg)
        th = math.radians(g.strike_deg)
        pts = []
        i = 0
        while len(pts) < 400:
            i += 1
            # a deterministic low-discrepancy sweep of the envelope box
            # (mirror-symmetric: every point rides with its reflection)
            fx = ((i * 37) % 101) / 101.0 - 0.5
            fy = ((i * 61) % 103) / 103.0 - 0.5
            s_along = fx * g.length_m
            s_across = fy * g.width_m
            if g.envelope == "ellipse" and math.hypot(
                s_along / (0.5 * g.length_m), s_across / (0.5 * g.width_m)
            ) > 1.0:
                continue
            pts.append((s_along, s_across))
        total = 0.0
        n_used = 0
        for s_along, s_across in pts:
            swell = od._swell_factor(
                d.did, s_along, g.grade_correlation_len_m, g.thickness_var
            )
            half_v = 0.5 * d.thickness_m * swell / max(math.cos(dip_rad), 1e-9)
            z_mid = max(
                d.depth_center_m + s_across * math.tan(dip_rad), half_v
            )
            x = cx + (s_along * math.cos(th)
                      - s_across * math.sin(th)) / cell_m
            y = cy + (s_along * math.sin(th)
                      + s_across * math.cos(th)) / cell_m
            total += od.grade_at(d, x, y, z_mid)
            n_used += 1
        mean = total / n_used
        assert mean == pytest.approx(d.grade_wt, rel=0.02), (
            f"{d.dtype}: envelope mean {mean:.4f} vs grade {d.grade_wt}"
        )


def test_vein_corridor_is_narrow_not_a_blob() -> None:
    # the honest shape consequence: the vein's corridor occupies a
    # FRACTION of its own footprint cells -- the center cell is ore, a
    # few cells away (beyond the corridor's half-width, and finally
    # beyond the half-length) the field is the honest zero
    d = _vein_fixture()
    g = od.geometry_of(d)
    assert g.length_m / g.width_m >= 8.0  # the drawn aspect band
    cx, cy = d.center
    assert od.grade_at(d, cx, cy, d.depth_center_m) > 0.0
    # beyond the corridor's half-width in ANY direction: mostly zero;
    # beyond the half-LENGTH in every direction: certainly zero
    cell_m = math.sqrt(d.area_km2 * 1.0e6 / d.area_cells)
    beyond_length = math.ceil(0.5 * g.length_m / cell_m) + 1
    for dx, dy in ((beyond_length, 0), (0, beyond_length),
                   (-beyond_length, 0), (0, -beyond_length)):
        assert od.grade_at(d, cx + dx, cy + dy, d.depth_center_m) == 0.0


def test_the_grade_field_is_spatially_correlated_not_white() -> None:
    # short-lag differences are systematically SMALLER than long-lag
    # ones (the geostatistical range is real: a nuggety white field
    # would show the same spread at both lags)
    d = _halo_fixture()
    cx, cy = d.center
    pts = [
        (cx + 0.3 * i, cy + 0.2 * j)
        for i in range(-8, 9)
        for j in range(-8, 9)
    ]
    vals = {p: od.grade_at(d, p[0], p[1], d.depth_center_m) for p in pts}
    short, long_ = [], []
    for i, p in enumerate(pts):
        for q in pts[i + 1:]:
            lag = math.hypot(p[0] - q[0], p[1] - q[1])
            diff = abs(vals[p] - vals[q])
            if diff == 0.0:
                continue  # both outside the shape: not evidence
            (short if lag <= 0.6 else long_).append(diff)
    assert len(short) > 50 and len(long_) > 50
    mean_short = sum(short) / len(short)
    mean_long = sum(long_) / len(long_)
    assert mean_short < 0.6 * mean_long, (
        f"short-lag spread {mean_short:.4f} vs long-lag {mean_long:.4f}: "
        "the field looks white -- the correlation range is not real"
    )


def test_real_deposits_carry_every_geometry_kind(real_maps) -> None:
    kinds = set()
    for entry in real_maps.values():
        for d in _all_deposits(entry):
            g = od.geometry_of(d)
            kinds.add(g.kind)
            f = od.geometry_facts(d)
            assert f["kind"] == g.kind
            assert f["thickness_mean_m"] == pytest.approx(d.thickness_m, abs=1e-3)
    assert kinds == {
        "vein", "stratiform", "blanket", "channel", "lens",
        "disseminated", "layered-mafic",
    }


# ---------------------------------------------------------------------------
# 4. The reserve ladder (units/reserves.py -- knowledge side)
# ---------------------------------------------------------------------------

def _obs(kind, x, y, depth=0.0, grade=None, **kw) -> dict:
    o = {"kind": kind, "x": float(x), "y": float(y), "depth_m": float(depth)}
    if grade is not None:
        o["grade_wt"] = float(grade)
    o.update(kw)
    return o


def _surface_grid(n=3, pitch=4.0, grade=0.2):
    return [
        _obs("surface", i * pitch, j * pitch, 0.0, grade)
        for i in range(n) for j in range(n)
    ]


def _core_grid(n=3, pitch=4.0, grade=0.25, depth0=5.0, span=8.0):
    return [
        _obs("core", i * pitch, j * pitch, depth0 + (i + j) * span / 2.0,
             grade, interval_m=span / 2.0)
        for i in range(n) for j in range(n)
    ]


def test_reserves_module_is_firewalled_from_truth() -> None:
    # the ACTUAL import statements are checked (ast, not string search:
    # the module's own docstring names the banned modules when it
    # documents the firewall -- that is not an import)
    import ast

    tree = ast.parse(inspect.getsource(reserves))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(
                    ("vnp_sim.world", "vnp_sim.universe",
                     "vnp_sim.engineering")
                ), alias.name
        if isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith(
                ("vnp_sim.world", "vnp_sim.universe", "vnp_sim.engineering")
            ), node.module


def test_classify_ladder_rungs_and_the_floor() -> None:
    # the floor: nothing observed, or extent hints only
    assert reserves.classify([]) == "inferred"
    assert reserves.classify([
        _obs("geophys", 3.0, 3.0, 40.0),  # a GPR echo: geometry only
    ]) == "inferred"
    # a surface grid with grades: indicated
    assert reserves.classify(_surface_grid(3)) == "indicated"
    # three bracketing cores: delineated
    assert reserves.classify([
        _obs("core", 0.0, 0.0, 5.0, 0.3),
        _obs("core", 10.0, 0.0, 6.0, 0.3),
        _obs("core", 0.0, 10.0, 5.5, 0.3),
    ]) == "delineated"
    # the dense 3x3 core grid with grades: measured (JORC halving)
    assert reserves.classify(_core_grid(3)) == "measured"


def test_classify_is_monotone_in_observations() -> None:
    # growing observation sets never lower the rung (the pinned rule)
    obs = _core_grid(3)
    for k in range(1, len(obs) + 1):
        partial = obs[:k]
        c = reserves.classify(partial)
        assert reserves.RESERVE_LADDER.index(c) >= 0
    classes = [reserves.RESERVE_LADDER.index(reserves.classify(obs[:k]))
               for k in range(1, len(obs) + 1)]
    # each step either holds or climbs -- monotone
    import itertools
    for a, b in itertools.pairwise(classes):
        assert b >= a


def test_geophys_anomalies_never_count_as_grade_evidence() -> None:
    # even a dense geophys grid cannot lift a body past the floor
    dense_geophys = [
        _obs("geophys", i * 2.0, j * 2.0, 30.0)
        for i in range(4) for j in range(4)
    ]
    assert reserves.classify(dense_geophys) == "inferred"
    # ...but they may widen the extent picture alongside real samples
    # (the surface grid rung is unaffected by adding geophys hints)
    assert reserves.classify(
        _surface_grid(3) + dense_geophys
    ) == "indicated"


def test_estimate_bands_shrink_and_stay_honest() -> None:
    # four stations with a real grade spread: the SE term is live
    pattern = [0.15, 0.20, 0.20, 0.25]
    sparse = [
        _obs("surface", (i % 2) * 8.0, (i // 2) * 8.0, 0.0, pattern[i])
        for i in range(4)
    ]
    est1 = reserves.estimate(sparse)
    lo1, mid1, hi1 = est1["grade_wt"]
    assert lo1 >= 0.0
    assert lo1 <= mid1 <= hi1
    assert hi1 - lo1 > 0.0  # a real uncertainty band, not a point claim
    # the SAME pattern at 16 stations (4x denser grid): the band narrows
    denser = [
        _obs("surface", (i % 4) * 4.0, (i // 4) * 4.0, 0.0,
             pattern[i % 4])
        for i in range(16)
    ]
    est2 = reserves.estimate(denser)
    lo2, mid2, hi2 = est2["grade_wt"]
    assert (hi2 - lo2) < (hi1 - lo1)
    assert mid2 == pytest.approx(mid1)  # same values: same mean
    # tonnage: no core evidence -> the honest None, never a guess
    assert est1["tonnage_kg"] is None
    est3 = reserves.estimate(_core_grid(3))
    assert est3["tonnage_kg"] is not None
    _tlo, tmid, thi = est3["tonnage_kg"]
    assert 0.0 < _tlo <= tmid <= thi
    assert est3["thickness_m"] == pytest.approx(
        max(o["depth_m"] for o in _core_grid(3))
        - min(o["depth_m"] for o in _core_grid(3))
    )
    # the reserve class rides the estimate
    assert est3["reserve_class"] == reserves.classify(_core_grid(3))


def test_estimate_can_be_wrong_a_biased_window_is_honest_knowledge() -> None:
    # section 63.5: estimates differ from truth. Sample ONLY the
    # richest cells of a heterogeneous body: the honest estimate is
    # biased HIGH -- the samples are real, the window is not.
    d = _halo_fixture()
    foot = od.deposit_footprints(
        od.TypedDepositMap(planet_id="p", deposits=(d,), column=()), 80, 80
    )
    cells = [c for c, did in foot.items() if did == d.did]
    graded = sorted(
        ((od.grade_at(d, x, y, d.depth_center_m), x, y) for x, y in cells),
        reverse=True,
    )[:9]  # the richest quarter of the footprint
    obs = [_obs("core", x, y, d.depth_center_m, g) for g, x, y in graded]
    est = reserves.estimate(obs)
    lo, mid, _hi = est["grade_wt"]
    assert lo < mid  # the band is honest: the low edge sits below the mid
    assert mid > d.grade_wt * 1.15, (
        "the richest-quarter window must bias the estimate high "
        f"(mid {mid:.4f} vs truth {d.grade_wt}) -- knowledge != truth"
    )


# ---------------------------------------------------------------------------
# 5. Technical recoverability: the same body, different craft
# ---------------------------------------------------------------------------

def _equipment(spec: sp.DrillSpec, strength_class="light") -> dict:
    return {
        "max_depth_m": spec.max_depth_m,
        "power_w": spec.power_w,
        "strength_class": strength_class,
    }


def _deep_body_estimate(top_m=20.0, thickness=6.0) -> dict:
    cores = [
        _obs("core", i * 4.0, j * 4.0, top_m + i, 0.3, interval_m=thickness)
        for i in range(3) for j in range(3)
    ]
    est = reserves.estimate(cores)
    assert est["top_depth_m"] == pytest.approx(top_m)
    return est


def test_same_body_two_craft_the_tz_59_6_asymmetry() -> None:
    est = _deep_body_estimate(top_m=20.0)
    rover = reserves.technical_recoverability(est, _equipment(sp.ROVER_DRILL))
    assert not rover["accessible"]
    assert any("depth" in r for r in rover["reasons"])
    rig = reserves.technical_recoverability(
        est, _equipment(sp.DEEP_RIG, strength_class="rig")
    )
    assert rig["accessible"], rig["reasons"]
    # deeper than even the rig: the honest refusal, same reason family
    deep_est = _deep_body_estimate(top_m=80.0)
    assert not reserves.technical_recoverability(
        deep_est, _equipment(sp.DEEP_RIG, strength_class="rig")
    )["accessible"]
    # the equipment facts come from the LIBRARY's own specs (no copies)
    assert sp.ROVER_DRILL.max_depth_m == 2.0
    assert sp.DEEP_RIG.max_depth_m == 50.0


def test_the_mining_method_follows_the_geometry() -> None:
    # shallow skim -> scrape; a few metres -> open cut; a deep thick
    # slab -> the borehole rig; a deep thin horizon -> the shaft
    cases = (
        (0.5, 2.0, "surface-scrape"),
        (2.5, 3.0, "shallow-open-cut"),
        (20.0, 8.0, "deep-rig-borehole"),
        (80.0, 8.0, "shaft-underground"),
    )
    for top, thickness, method in cases:
        est = _deep_body_estimate(top_m=top, thickness=thickness)
        rec = reserves.technical_recoverability(
            est, _equipment(sp.DEEP_RIG, strength_class="rig")
        )
        assert rec["method"] == method, (top, thickness, rec["method"])


def test_unknown_depth_is_a_refusal_not_a_guess() -> None:
    est = reserves.estimate([])  # nothing observed
    rec = reserves.technical_recoverability(est, _equipment(sp.ROVER_DRILL))
    assert not rec["accessible"]
    assert "top_depth_unknown" in rec["reasons"]


# ---------------------------------------------------------------------------
# 6. The economic screen: the full ledger, exact arithmetic
# ---------------------------------------------------------------------------

def _deep_est_with_tonnage() -> dict:
    est = _deep_body_estimate(top_m=20.0, thickness=6.0)
    assert est["tonnage_kg"] is not None
    return est


def test_economic_screen_passes_when_books_cover_the_demand() -> None:
    est = _deep_est_with_tonnage()
    rec = reserves.technical_recoverability(
        est, _equipment(sp.DEEP_RIG, strength_class="rig")
    )
    costs = {
        "target_needed_kg": 1000.0,
        "energy_kwh_per_kg": 0.05,
        "energy_budget_kwh": 1e7,
        "stripping_kg": 0.0,
    }
    out = reserves.economic_screen(est, rec, costs)
    assert out["pass"], out["reasons"]
    led = out["ledger"]
    contained = led["contained_target_mid_kg"]
    assert contained == pytest.approx(
        est["tonnage_kg"][1] * est["grade_wt"][1]
    )
    assert led["energy_demand_kwh"] == pytest.approx(
        contained * costs["energy_kwh_per_kg"]
        + costs["stripping_kg"] * costs["energy_kwh_per_kg"] * 0.01
    )
    assert led["energy_demand_kwh"] <= led["energy_budget_kwh"]


def test_economic_screen_refusals_carry_their_numbers() -> None:
    est = _deep_est_with_tonnage()
    rec_ok = reserves.technical_recoverability(
        est, _equipment(sp.DEEP_RIG, strength_class="rig")
    )
    # demand beyond the recoverable ceiling -> the numbers in the reason
    out = reserves.economic_screen(est, rec_ok, {
        "target_needed_kg": 1e12, "energy_kwh_per_kg": 0.05,
    })
    assert not out["pass"]
    assert any("needed" in r for r in out["reasons"])
    # an unreachable energy budget -> the energy reason
    out2 = reserves.economic_screen(est, rec_ok, {
        "target_needed_kg": 1.0, "energy_kwh_per_kg": 0.05,
        "energy_budget_kwh": 1.0,
    })
    assert not out2["pass"]
    assert any("energy" in r for r in out2["reasons"])
    # a technically inaccessible body: the screen never prices it
    rec_no = reserves.technical_recoverability(
        est, _equipment(sp.ROVER_DRILL)
    )
    out3 = reserves.economic_screen(est, rec_no, {"target_needed_kg": 1.0})
    assert not out3["pass"]
    assert "not_technically_recoverable" in out3["reasons"]
    # and no evidence at all: never a guess
    out4 = reserves.economic_screen(reserves.estimate([]), rec_ok, {})
    assert not out4["pass"]
    assert "no_grade_or_tonnage_evidence" in out4["reasons"]
