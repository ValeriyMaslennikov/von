"""GEO-9 slice 4 (TZ-PLANETARY-GEOLOGY PART XX 59.6/59.8 + 62.1/62.3): the
block-panel mining RUNTIME battery -- the world/state.py wiring over the
world/mine_panel.py pure library, pinned end to end.

The slice-3 battery (tests/test_ore_deposits.py) pinned the BlockPanel's
CONSTRUCTION (the closure, the mean grade, the caps); this battery pins the
DEPLETION PHYSICS the TZ's completion criterion demands (59.8: "modelling
depletion ... calculating overburden volumes"):

* the PanelState book: CLOSED on the rock to 1e-9 (construction, every draw,
  and the save/load roundtrip -- rot RAISES); the bench-descent order
  (62.1: the top slice across the columns first, a block below unreachable
  until the block above is gone); the loud refusals (overshoot, negative,
  non-closing books);
* the 62.3 overburden/strip books from the REAL geometry: the waste above
  the body's top integrated over the SITE's stratigraphic column at the
  layers' own densities over the body's footprint (the ore band excluded
  by construction; short/rockless columns REFUSE, never a silent
  undercount; the GEO-3 nominal the honest no-context fallback);
* the RUNTIME op: the bite bounded by the current bench block (the legacy
  P1-T05 grid stays the mass CARRIER -- it drops exactly the same bite),
  the strip pricing of the op's energy and time (the DEEP_MINE_* precedent),
  the waste = yield x SR to the spoil heap (OFF the tracked identity), the
  parcel content scaled by the block multiplier (the borate row the
  registered exception), the water-target texture through the same
  parcel_water_wt mean, and the 59.8 event facts;
* the full-body depletion: the bench sequence, sum(yield) == rock to 1e-9,
  "typed body depleted" refused ATOMICALLY at BOTH twins;
* the honest aggregate fallbacks: a geometryless record keeps the legacy
  aggregate books (no fabricated panel); a DEEP body keeps the borehole
  chain (no deep panel);
* the GATE: closed (the default corpus) the world is byte-identical to a
  plain legacy world with the same map and context attached (events AND
  the full to_dict JSON); the panel consumes NO rng draw the legacy op
  does not (the registry state is identical on/off), never creates the
  'survey' stream, and replays same-seed identically;
* save/load: the stores ride additively (only when non-empty), the closure
  re-validated on load, the depletion resuming mid-body (block (2,0)).

Every fixture is a hand-built typed body on a fresh WorldState (the
test_survey_verbs precedent) -- deterministic, zero recorded-replay
dependencies.
"""

from __future__ import annotations

import dataclasses
import inspect
import json

import numpy as np
import pytest

from vnp_sim.core.rng import RngRegistry, generator, stream_seed
from vnp_sim.engineering import refinery
from vnp_sim.units.unit import (
    CARGO_CAP_KG,
    MIN_USABLE_ABUNDANCE,
    MINE_BASE_TICKS,
    MINE_COST_PER_OP,
    MINE_OP_CAP_KG,
    MINE_TICKS_PER_HARDNESS,
)
from vnp_sim.world import mine_panel as mp
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import sampling as sp
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.deposits import KIND_HARDNESS
from vnp_sim.world.geochem import parcel_water_wt
from vnp_sim.world.state import WorldState
from vnp_sim.world.subsurface import (
    CLASS_C,
    LayerUncertainty,
    StratigraphicLayer,
    SubsurfaceColumn,
)

SEED = 4267


# ---------------------------------------------------------------------------
# Fixtures: fresh worlds, minable ore cells, hand-built typed bodies
# ---------------------------------------------------------------------------


def _world(seed: int = SEED, width: int = 64, height: int = 32) -> WorldState:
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


def _ore_cell(w: WorldState, kind: str = "metal_ore", min_ab: float = 200.0):
    """A legacy cell of the requested kind with minable abundance (the typed
    body sits on exactly this cell -- the P1-T05 grid is the mass carrier)."""
    for dep_id, field in enumerate(w.deposit_fields):
        if field.kind != kind:
            continue
        for x in range(w.width):
            for y in range(w.height):
                if (
                    int(w.deposit_ids[x, y]) == int(dep_id)
                    and float(w.deposit_abundance[x, y]) >= min_ab
                ):
                    return x, y
    raise AssertionError(f"no {kind!r} cells with abundance >= {min_ab}")


_COLUMN_SPEC = (
    od.SubsurfaceLayer(name="regolith", top_m=0.0, thickness_m=300.0),
)


def _body(did: str, center: tuple[int, int], **kw) -> od.DepositModel:
    """A hand-built typed magnetite body WITH its genetic geometry (the
    test_benefic_runtime record pattern + deposit_geometry attached)."""
    base = dict(
        did=did, dtype="volcanic-hosted", province_pid=0,
        province_kind="volcanic-plains", origin_process="volcanism",
        host_rock="basalt", carriers=(("magnetite", 0.7), ("anorthite", 0.3)),
        ore_share=0.40, target_kind="element", target="Fe",
        grade_wt=0.29, grade_oxide_wt=0.40, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=center, area_cells=4, area_km2=0.01, shape="compact",
        depth_top_m=15.0, thickness_m=100.0, depth_center_m=65.0,
        heterogeneity=0.3, structure="massive", density_kg_m3=2750.0,
        mohs_effective=6.0, porosity=0.05, abrasiveness=0.6,
        wall_stability="good", permeability="low",
        rock_mass_kg=100.0, ore_mass_kg=40.0, contained_mass_kg=29.0,
        recoverable_mass_kg=20.0, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="surface", dip="flat",
        surface_state="buried", drill_class="shallow-drill",
        overburden_kg=50.0, hazard="nominal", note="test body",
    )
    base.update(kw)
    d = od.DepositModel(**base)
    return dataclasses.replace(d, geometry=od.deposit_geometry(d))


def _tiny(did: str = "test#p001") -> od.DepositModel:
    """The TINY bench body: rock 100 kg over a 2x2-column x 4-slice panel
    (16 blocks, each small enough that the BLOCK binds the bite), nominal
    overburden 50 kg -> the strip ratio is EXACTLY 0.5 with no survey
    context attached (the GEO-3 nominal fallback)."""
    return _body(did, (0, 0))


def _layer(name: str, kind: str, top: float, bottom: float, density: float):
    return StratigraphicLayer(
        name=name, kind=kind, top_m=top, bottom_m=bottom,
        density_kg_m3=density, porosity=0.3, strength_mpa=None,
        conductivity_w_mk=2.0, volatile_wt=0.0,
        mineralogy=(("anorthite", 0.6), ("diopside", 0.4)), grade_hint=(),
        uncertainty=LayerUncertainty(CLASS_C, 50.0), derived_from=(),
    )


#: The hand-computable site column: 10 m of fines at 1500 kg/m3 + 5 m of
#: cap basalt at 2500 kg/m3 over the country rock -- the body's top at
#: 15 m, its footprint 1e4 m2 (area_km2 0.01), so the column's waste book
#: is EXACTLY 10*1500*1e4 + 5*2500*1e4 = 2.75e8 kg (and against the
#: 5.5e8 kg column body the strip ratio is EXACTLY 0.5).
PANEL_COLUMN = SubsurfaceColumn(
    planet_id="panel-test", province_pid=0, province_kind="basin",
    layers=(
        _layer("fines", "regolith", 0.0, 10.0, 1500.0),
        _layer("cap basalt", "volcanic", 10.0, 15.0, 2500.0),
        _layer("country rock", "volcanic", 15.0, 300.0, 3000.0),
    ),
    total_depth_m=300.0,
)


def _attach(w: WorldState, *deposits: od.DepositModel) -> None:
    w.set_typed_deposits(od.TypedDepositMap(
        planet_id="test", deposits=tuple(deposits), column=_COLUMN_SPEC,
    ))


def _attach_context(w: WorldState, column: SubsurfaceColumn) -> None:
    """The sim's survey-context injection seam (the test_survey_verbs call)."""
    w.set_survey_context(sp.SurveyContext(
        planet_id="panel-test",
        province_grid=np.zeros((w.width, w.height), dtype=np.int16),
        columns={0: column},
    ))


def _rig(monkeypatch, *, deposit=None, column=None, crust_water=None,
         seed: int = SEED):
    """A fresh world, the books gate OPEN, the typed body sitting on a
    minable legacy ore cell, and a unit parked on that cell."""
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    w = _world(seed)
    x, y = _ore_cell(w)
    dep = deposit if deposit is not None else _body("test#p001", (x, y))
    if dep.center != (x, y):
        # the footprint derives from the record's own center -- the rig
        # seats whatever body it was handed on the minable ore cell (the
        # genetic geometry is identity-derived, the center is placement)
        dep = dataclasses.replace(dep, center=(x, y))
    _attach(w, dep)
    if column is not None:
        _attach_context(w, column)
    if crust_water is not None:
        w.set_crust_water_wt(crust_water)
    u = w.spawn_unit("rover-1")
    u.x, u.y = x, y
    return w, u, dep, x, y


def _mine_once(w: WorldState, unit, x: int, y: int):
    """One mining op through the world's own lifecycle (start + complete)."""
    events: list[dict] = []
    assert w._mine_op_start(unit, x, y, events) is True
    got = w._mine_op_complete(unit, x, y, events)
    return got, events


def _events_of(events: list[dict], name: str) -> list[dict]:
    return [e for e in events if e.get("event") == name]


def _failures(events: list[dict]) -> list[str]:
    return [e["reason"] for e in _events_of(events, "ACTION_FAILED")]


def _fresh_mining_rng(seed: int = SEED):
    """A generator seeded exactly like the world's lazily-created 'mining'
    stream -- the FIRST mine op on a fresh world draws from this state."""
    return generator(stream_seed(seed, "mining"))


# ---------------------------------------------------------------------------
# 1. The PanelState book: closure, second draw, overshoot, non-closing
# ---------------------------------------------------------------------------


def test_panel_state_closure_second_draw_overshoot_refuses() -> None:
    """The depletion book is CONSTRUCTED CLOSED (sum(remaining) + drawn ==
    rock to 1e-9, a violation RAISES); a draw returns the next frozen
    state (the old one intact, the new one independently closed); the
    overshoot past the front block and the negative bite refuse loudly."""
    dep = _tiny()
    st0 = mp.PanelState.open(dep)
    assert st0.drawn_kg == 0.0
    assert st0.total_remaining_kg == pytest.approx(dep.rock_mass_kg, rel=1e-9)
    assert st0.current_block == (0, 0)
    front = st0.remaining_at(0, 0)
    assert front > 0.0
    # the first draw: the whole front block
    st1 = st0.draw(front)
    assert st0.remaining_at(0, 0) == front  # frozen: the old state is intact
    assert st1.remaining_at(0, 0) == 0.0
    assert st1.drawn_kg == pytest.approx(front, rel=1e-12)
    assert st1.total_remaining_kg + st1.drawn_kg == pytest.approx(
        dep.rock_mass_kg, rel=1e-9
    )
    assert st1.current_block == (1, 0)  # the bench moved on the TOP slice
    # the SECOND draw: a partial bite from the CURRENT front block (the
    # blocks carry different SHA shares -- the bench order is fixed, the
    # masses are not)
    second_front = st1.remaining_at(1, 0)
    st2 = st1.draw(second_front / 4.0)
    assert st2.remaining_at(1, 0) == pytest.approx(
        second_front * 3.0 / 4.0, rel=1e-12
    )
    assert st2.drawn_kg == pytest.approx(front + second_front / 4.0, rel=1e-12)
    assert st2.total_remaining_kg + st2.drawn_kg == pytest.approx(
        dep.rock_mass_kg, rel=1e-9
    )
    # the overshoot: a bite bigger than the front block's remaining mass
    with pytest.raises(ValueError, match="overshoots the bench block"):
        st2.draw(st2.remaining_at(1, 0) + 1e-6)
    # the negative / zero bite refuses
    with pytest.raises(ValueError, match="positive finite mass"):
        st2.draw(-1.0)
    with pytest.raises(ValueError, match="positive finite mass"):
        st2.draw(0.0)
    # the mined-out panel refuses any draw
    dead = st0
    while not dead.mined_out:
        dead = dead.draw(dead.remaining_at(*dead.current_block))
    with pytest.raises(ValueError, match="mined out"):
        dead.draw(1.0)
    # a NON-CLOSING book refuses construction (rot never builds a state)
    bad_remaining = list(dead.remaining_kg)
    bad_remaining[0] += 1.0
    with pytest.raises(ValueError, match="close on the rock mass"):
        mp.PanelState(panel=dead.panel, remaining_kg=tuple(bad_remaining),
                      drawn_kg=dead.drawn_kg)
    # a negative remaining entry refuses too
    neg = list(dead.remaining_kg)
    neg[0] = -1.0
    with pytest.raises(ValueError, match="never goes below zero"):
        mp.PanelState(panel=dead.panel, remaining_kg=tuple(neg),
                      drawn_kg=dead.drawn_kg + 1.0)
    # a per-block book over its own block's mass refuses (the closure alone
    # would NOT catch a between-blocks shift -- the per-block check does)
    shifted = list(dead.remaining_kg)
    m0, m1 = dead.panel.masses_kg[0], dead.panel.masses_kg[1]
    shifted[0] = m0 + m1
    with pytest.raises(ValueError, match="over-fill"):
        mp.PanelState(panel=dead.panel, remaining_kg=tuple(shifted),
                      drawn_kg=dead.drawn_kg)


def test_panel_state_facts_roundtrip_and_rot_raises() -> None:
    """to_facts -> from_facts roundtrips the EXACT state (full-precision
    floats); a rotted facts dict raises on rebuild -- never a silent
    clamp or a quietly re-closed book."""
    dep = _tiny()
    st = mp.PanelState.open(dep)
    front = st.remaining_at(0, 0)
    st = st.draw(front)
    st = st.draw(st.remaining_at(1, 0) / 3.0)
    rebuilt = mp.PanelState.from_facts(st.to_facts())
    assert rebuilt == st  # the frozen dataclass equality, floats included
    assert rebuilt.panel == st.panel
    # rot 1: the closure broken (a remaining entry bumped)
    facts = st.to_facts()
    facts["remaining_kg"][0] = facts["remaining_kg"][0] + 1.0
    with pytest.raises(ValueError, match="close on the rock mass"):
        mp.PanelState.from_facts(facts)
    # rot 2: the drawn side broken
    facts = st.to_facts()
    facts["drawn_kg"] = facts["drawn_kg"] - 1.0
    with pytest.raises(ValueError, match="close on the rock mass"):
        mp.PanelState.from_facts(facts)
    # rot 3: the embedded panel's own books rotted (the mass book broken)
    facts = st.to_facts()
    facts["panel"]["masses_kg"][0] = facts["panel"]["masses_kg"][0] * 2.0
    with pytest.raises(ValueError):
        mp.PanelState.from_facts(facts)
    # the JSON roundtrip keeps the floats exact (the save/load contract)
    via_json = json.loads(json.dumps(st.to_facts()))
    assert mp.PanelState.from_facts(via_json) == st


def test_bench_descent_front_minedout_offpanel() -> None:
    """TZ 62.1: the draw order runs the TOP slice across the columns
    first, then the next slice down -- a block below is unreachable
    until the block above it is gone; the mined-out panel's front is
    None; off-panel indices raise IndexError."""
    dep = _tiny()
    st = mp.PanelState.open(dep)
    panel = st.panel
    assert panel.nx == 2 and panel.ny == 2 and panel.n_slices == 4
    assert st.draw_order == tuple(
        (ix, iz) for iz in range(panel.n_slices) for ix in range(panel.n_columns)
    )
    # exhausting the front (0, 0) moves the bench SIDEWAYS to (1, 0) --
    # the block directly below (0, 1) stays unreachable until the whole
    # top slice is gone.
    st = st.draw(st.remaining_at(0, 0))
    assert st.current_block == (1, 0)
    assert st.current_block != (0, 1)
    # ... and exhausting the rest of the top slice descends to (0, 1)
    while st.current_block is not None and st.current_block[1] == 0:
        st = st.draw(st.remaining_at(*st.current_block))
    assert st.current_block == (0, 1)
    # the full bench sequence, front by front, is exactly draw_order
    st = mp.PanelState.open(dep)
    visited: list[tuple[int, int]] = []
    while st.current_block is not None:
        visited.append(st.current_block)
        st = st.draw(st.remaining_at(*st.current_block))
    assert visited == list(st.draw_order)
    assert st.mined_out and st.current_block is None
    assert st.drawn_kg == pytest.approx(dep.rock_mass_kg, rel=1e-9)
    assert st.total_remaining_kg == pytest.approx(0.0, abs=1e-9)
    # a partial draw keeps the front on the SAME block
    st2 = mp.PanelState.open(dep)
    st2 = st2.draw(st2.remaining_at(0, 0) / 2.0)
    assert st2.current_block == (0, 0)
    # off-panel indices raise (the panel's own contract, mirrored here)
    with pytest.raises(IndexError):
        st2.remaining_at(panel.n_columns, 0)
    with pytest.raises(IndexError):
        st2.remaining_at(0, panel.n_slices)


# ---------------------------------------------------------------------------
# 2. The overburden / strip books (TZ 62.3)
# ---------------------------------------------------------------------------


def test_overburden_strip_hand_computable_and_the_refusals(
    monkeypatch,
) -> None:
    """The waste book integrates the site column over the body's footprint
    at the layers' own densities: 10 m @ 1500 + 5 m @ 2500 over 1e4 m2 ==
    2.75e8 kg EXACTLY (SR 0.5 against a 5.5e8 kg body). The ore band is
    excluded by construction; a surface body carries no cover; a short
    column and a rockless interval REFUSE (never a silent undercount);
    with no survey context the runtime falls back to the deposit's
    registered GEO-3 nominal."""
    # the hand-computable integration
    ob = mp.overburden_t(PANEL_COLUMN, 15.0, 1.0e4)
    assert ob == pytest.approx(10.0 * 1500.0 * 1.0e4 + 5.0 * 2500.0 * 1.0e4,
                               rel=1e-12)
    assert ob == pytest.approx(2.75e8, rel=1e-12)
    assert mp.strip_ratio(ob, 5.5e8) == pytest.approx(0.5, abs=1e-15)
    # a single layer SPANNING the ore band contributes only its part above
    # the body's top: the band itself is excluded by construction
    spanning = SubsurfaceColumn(
        planet_id="panel-test", province_pid=0, province_kind="basin",
        layers=(_layer("all rock", "volcanic", 0.0, 300.0, 2000.0),),
        total_depth_m=300.0,
    )
    assert mp.overburden_t(spanning, 15.0, 1.0e4) == pytest.approx(
        15.0 * 2000.0 * 1.0e4, rel=1e-12
    )
    # a surface body: nothing above it
    assert mp.overburden_t(PANEL_COLUMN, 0.0, 1.0e4) == 0.0
    # a SHORT column refuses (the cover's depth is not honestly known)
    short = SubsurfaceColumn(
        planet_id="panel-test", province_pid=0, province_kind="basin",
        layers=(_layer("fines", "regolith", 0.0, 5.0, 1500.0),),
        total_depth_m=5.0,
    )
    with pytest.raises(ValueError, match="short of the body's top"):
        mp.overburden_t(short, 15.0, 1.0e4)
    # a ROCKLESS interval refuses (a gap no layer covers)
    gapped = SubsurfaceColumn(
        planet_id="panel-test", province_pid=0, province_kind="basin",
        layers=(_layer("cap", "volcanic", 2.0, 300.0, 2500.0),),
        total_depth_m=300.0,
    )
    with pytest.raises(ValueError, match="rockless overburden"):
        mp.overburden_t(gapped, 15.0, 1.0e4)
    # the strip ratio refuses degenerate books
    with pytest.raises(ValueError, match="no strip ratio"):
        mp.strip_ratio(1.0, 0.0)
    with pytest.raises(ValueError, match="negative waste"):
        mp.strip_ratio(-1.0, 100.0)
    # the GEO-3 NOMINAL fallback: no survey context attached -> the
    # runtime's overburden book is the deposit's own registered nominal
    w, _u, dep, x, y = _rig(monkeypatch)
    assert w._survey_context is None
    assert w._panel_overburden_for(dep, x, y) == pytest.approx(
        dep.overburden_kg, rel=1e-12
    )
    assert w._panel_overburden_kg[dep.did] == pytest.approx(
        dep.overburden_kg, rel=1e-12
    )


# ---------------------------------------------------------------------------
# 3. The ledger re-derivation (TZ 59.6)
# ---------------------------------------------------------------------------


def test_ledger_of_moves_only_mined_and_remaining() -> None:
    """ledger_of re-states the caller's ledger from the depleted panel:
    EVERY upper stage is untouched (geological/resource/classified/
    technical/economic + the gates), mined becomes the DRAWN fact, and
    remaining = economic - drawn -- a NEGATIVE remainder is the honest
    overshoot, kept, never clamped."""
    dep = _body("test#led01", (0, 0), area_cells=1, area_km2=0.0025)
    full_reach = od.TechnicalCaps(rig_reach_m=1.0e6)
    no_econ = od.Economics()
    base = od.reserve_ledger(dep, "indicated", full_reach, no_econ)
    assert base.mined_kg == 0.0
    # draw past the economic estimate on a low-knowledge chain: the
    # 1-column panel holds 4 SHA-massed blocks; two full front draws put
    # the drawn book well past the 12 kg economic estimate.
    st = mp.PanelState.open(dep)
    st = st.draw(st.remaining_at(*st.current_block))
    st = st.draw(st.remaining_at(*st.current_block))
    assert st.drawn_kg > 2 * dep.rock_mass_kg * dep.ore_share * 0.60
    led = mp.ledger_of(st, base)
    assert led.mined_kg == pytest.approx(st.drawn_kg, rel=1e-12)
    assert led.remaining_kg == pytest.approx(
        led.economically_extractable_kg - st.drawn_kg, rel=1e-12
    )
    # ONLY the two tail numbers moved: every upper stage is verbatim
    for field in ("did", "dtype", "knowledge_grade", "geological_kg",
                  "mineral_resource_kg", "classified_resource_kg",
                  "technically_recoverable_kg", "economically_extractable_kg",
                  "gates"):
        assert getattr(led, field) == getattr(base, field)
    # the low knowledge class cut the confident share: mining the drawn
    # kilograms of a 12 kg economic estimate is the honest overshoot,
    # NEGATIVE and kept
    assert led.economically_extractable_kg == pytest.approx(
        dep.rock_mass_kg * dep.ore_share * 0.60, rel=1e-9
    )
    assert led.mined_kg > led.economically_extractable_kg
    assert led.remaining_kg == pytest.approx(
        led.economically_extractable_kg - st.drawn_kg, rel=1e-12
    )
    assert led.remaining_kg < 0.0
    # the mismatched pair refuses (the depletion fact rides its own body)
    other = _body("test#led02", (0, 0), area_cells=1, area_km2=0.0025)
    other_ledger = od.reserve_ledger(other, "indicated", full_reach, no_econ)
    with pytest.raises(ValueError, match="its own body's ledger"):
        mp.ledger_of(st, other_ledger)


# ---------------------------------------------------------------------------
# 4. The runtime op: the bite, the grid, the 59.8 event facts
# ---------------------------------------------------------------------------


@pytest.fixture()
def tiny(monkeypatch):
    """The TINY bench world: rock 100 kg (16 blocks), nominal overburden
    50 kg (SR exactly 0.5), no survey context, a fresh unit on the body."""
    return _rig(monkeypatch)


def test_first_draw_is_the_front_block_and_grid_drops_the_same_bite(
    tiny,
) -> None:
    """The first op's bite is the FRONT BLOCK's remaining mass EXACTLY (the
    block binds the min); the legacy P1-T05 grid drops the SAME bite (the
    mass carrier never diverges from the panel's book); the event carries
    the 59.8 facts (panel_block, block_grade_mult, strip_ratio,
    waste_moved_kg) and the site prep publishes the nominal overburden."""
    w, u, dep, x, y = tiny
    st = w._panel_states.get(dep.did)
    assert st is None  # built at the first op, not before
    ab_before = float(w.deposit_abundance[x, y])
    got, events = _mine_once(w, u, x, y)
    st = w._panel_states[dep.did]
    front_mass, front_mult, _front_useful = st.panel.block_at(0, 0)
    # the bite == the front block's remaining mass, bit-exact (the min
    # bound that binds is the block itself)
    assert got == pytest.approx(front_mass, rel=1e-12)
    assert st.drawn_kg == pytest.approx(got, rel=1e-12)
    assert st.remaining_at(0, 0) == pytest.approx(0.0, abs=1e-12)
    assert st.current_block == (1, 0)
    # the P1-T05 grid dropped exactly the same bite
    assert ab_before - float(w.deposit_abundance[x, y]) == pytest.approx(
        got, abs=1e-9
    )
    # the cargo and the tracked identity
    kind = "metal_ore"  # the LEGACY kind -- the mass carrier's convention
    assert u.cargo[kind] == pytest.approx(got, rel=1e-12)
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-9)
    # the 59.8 event facts
    ev = _events_of(events, "MINING_COMPLETED")[0]
    assert ev["panel_block"] == [0, 0]
    assert ev["block_grade_mult"] == pytest.approx(front_mult, rel=1e-12)
    assert ev["strip_ratio"] == pytest.approx(0.5, abs=1e-9)
    assert ev["waste_moved_kg"] == pytest.approx(round(got * 0.5, 3), abs=1e-9)
    assert ev["kind"] == kind
    assert ev["deposit_dtype"] == dep.dtype
    assert ev["deposit_target"] == dep.target
    # the site prep published the NOMINAL overburden (no survey context)
    preps = _events_of(events, "SITE_PREPARED")
    assert len(preps) == 1
    assert preps[0]["overburden_kg"] == pytest.approx(dep.overburden_kg,
                                                     abs=1e-6)
    assert preps[0]["overburden_source"] == "nominal"
    # the waste book: the bite x SR, to the spoil heap
    assert w._waste_moved_kg[dep.did] == pytest.approx(got * 0.5, rel=1e-12)


def test_full_body_depletion_bench_sequence_and_both_twins(tiny) -> None:
    """The whole body depletes front by front along the bench sequence;
    sum(yield) == rock to 1e-9; once the panel is mined out the op
    refuses 'typed body depleted' ATOMICALLY at BOTH twins (no energy
    consumed, no mass drawn) -- even though the legacy cell still holds
    minable mass (the panel TIGHTENS the bite, the grid never re-roots)."""
    w, u, dep, x, y = tiny
    st = w._panel_states[dep.did] if dep.did in w._panel_states else None
    visited: list[tuple[int, int]] = []
    total = 0.0
    while True:
        events: list[dict] = []
        if not w._mine_op_start(u, x, y, events):
            assert "typed body depleted" in _failures(events)
            break
        got = w._mine_op_complete(u, x, y, events)
        completed = _events_of(events, "MINING_COMPLETED")
        if not completed:
            assert "typed body depleted" in _failures(events)
            break
        visited.append(tuple(completed[0]["panel_block"]))
        total += got
    st = w._panel_states[dep.did]
    # the bench sequence: the whole top slice across the 4 columns, then
    # down -- exactly the draw order
    assert visited == list(st.draw_order)
    assert len(visited) == 16
    # the life-of-body closure: every kilogram of the panel's rock came up
    assert total == pytest.approx(dep.rock_mass_kg, rel=1e-9)
    assert st.drawn_kg == pytest.approx(dep.rock_mass_kg, rel=1e-9)
    assert st.mined_out
    # the twins refuse atomically
    e_before = u.energy_kwh
    cargo_before = u.cargo_kg
    drawn_before = st.drawn_kg
    events = []
    assert w._mine_op_start(u, x, y, events) is False
    assert _failures(events) == ["typed body depleted"]
    assert u.energy_kwh == e_before  # atomic: nothing consumed
    events = []
    assert w._mine_op_complete(u, x, y, events) == 0.0
    assert _failures(events) == ["typed body depleted"]
    assert u.cargo_kg == cargo_before
    assert w._panel_states[dep.did].drawn_kg == drawn_before
    # the legacy cell STILL holds minable mass (the grid kept its own book)
    assert float(w.deposit_abundance[x, y]) >= MIN_USABLE_ABUNDANCE
    # and the tracked identity stayed exact through the whole campaign
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-9)


def test_parcel_content_exact_multiplier_and_consecutive_blocks(tiny) -> None:
    """The parcel's realized content is realized_contained on the
    block-scaled basis -- the same machinery, scaled by the multiplier --
    EXACTLY (the test repeats the runtime's own call); consecutive blocks
    differ (the SHA grade texture is real); a dry metal body books no
    water row at all."""
    w, u, dep, x, y = tiny
    got1, events1 = _mine_once(w, u, x, y)
    mult1 = _events_of(events1, "MINING_COMPLETED")[0]["block_grade_mult"]
    got2, events2 = _mine_once(w, u, x, y)
    mult2 = _events_of(events2, "MINING_COMPLETED")[0]["block_grade_mult"]
    # the two consecutive bench blocks carry DIFFERENT grade multipliers
    # (the nugget texture -- the mass-weighted mean is 1.0, the blocks vary)
    assert mult1 != mult2
    kind = "metal_ore"
    # the content is the runtime's exact call: realized_contained on the
    # yield scaled by the block multiplier (same machinery, scaled)
    expected1 = od.realized_contained(
        dep.carriers, float(dep.ore_share), got1 * mult1
    )
    expected2 = od.realized_contained(
        dep.carriers, float(dep.ore_share), got2 * mult2
    )
    booked = u.cargo_contained_kg[kind]
    for mat, v in expected1.items():
        assert booked[mat] == pytest.approx(
            v + expected2.get(mat, 0.0), rel=1e-12
        )
    assert set(booked) == set(expected1) | set(expected2)
    # per-kilogram content differs between the two blocks
    per_kg1 = sum(expected1.values()) / got1
    per_kg2 = sum(expected2.values()) / got2
    assert per_kg1 != pytest.approx(per_kg2, rel=1e-9)
    # the typed mass basis books the unscaled yield (the water book is NOT
    # the basis; the content basis is the block-scaled one)
    assert u.cargo_typed_kg[kind] == pytest.approx(got1 + got2, rel=1e-12)
    # the DRY metal body books no water at all (no volatile truth)
    assert u.cargo_water_kg.get(kind) is None
    assert u.cargo_book_kg.get(kind) is None
    # the provenance book names the typed body both times
    assert w._cart_parcel_dep[u.id][kind][dep.did] == pytest.approx(
        got1 + got2, rel=1e-12
    )


def test_water_target_textured_by_the_block_and_ice_books_free(monkeypatch):
    """A WATER-target body's parcel water mean is textured by the block
    multiplier (the panel textures the TARGET grade; metal volatiles are
    NOT textured -- the registered narrow reading): the booked share is
    parcel_water_wt recomputed on the TEXTURED mean (the untextured
    control differs), and the water classes book the ice as FREE (the
    T-gate classes it at -60 C)."""
    ice = _body(
        "test#ice01", (0, 0),
        dtype="cryogenic", province_kind="cold-trap",
        origin_process="cold-trapping", host_rock="regolith",
        carriers=(("water_ice", 1.0),), ore_share=0.90,
        target_kind="component", target="H2O", grade_wt=0.90,
        grade_oxide_wt=0.0, volatile_free_wt=1.0,
        volatile_structural_wt=0.0, density_kg_m3=1000.0,
        mohs_effective=1.5, surface_state="exposed", drill_class="scoop",
        overburden_kg=0.0, depth_top_m=0.5, depth_center_m=50.5,
    )
    w, u, dep, x, y = _rig(monkeypatch, deposit=ice, crust_water=0.40)
    got, events = _mine_once(w, u, x, y)
    mult = _events_of(events, "MINING_COMPLETED")[0]["block_grade_mult"]
    kind = _events_of(events, "MINING_COMPLETED")[0]["kind"]
    dep_id = int(w.deposit_ids[x, y])
    # the textured mean: ore_share x volatiles x the block multiplier
    textured_mean = min(1.0, float(dep.ore_share)
                        * float(dep.volatile_free_wt) * mult)
    plain_mean = min(1.0, float(dep.ore_share) * float(dep.volatile_free_wt))
    expected = parcel_water_wt(
        w._rngs.episode_seed, dep_id, x, y, textured_mean
    )
    control = parcel_water_wt(
        w._rngs.episode_seed, dep_id, x, y, plain_mean
    )
    booked = u.cargo_water_kg[kind]
    assert booked == pytest.approx(got * expected, rel=1e-12)
    # the UNMULTIPLIED control differs (the texture is real, not cosmetic)
    assert got * control != pytest.approx(booked, rel=1e-9)
    assert expected != pytest.approx(control, abs=1e-12)
    # the water book's basis is the unscaled yield
    assert u.cargo_book_kg[kind] == pytest.approx(got, rel=1e-12)
    # the structural share of a free-ice body is zero -- the classes book
    # the WHOLE parcel water as ice (free water at -60 C, the T-gate)
    classes = w._cart_water_class[u.id][kind]
    assert set(classes) == {"ice"}
    assert classes["ice"] == pytest.approx(booked, rel=1e-12)
    assert u.cargo_water_struct_kg.get(kind) is None


def test_per_op_context_pure_and_honest_none(tiny, monkeypatch) -> None:
    """The per-op context is a GATED PURE read: two reads return the same
    dict and move no store; every absence is honestly None (gate closed,
    no typed body, no panel state, no site book yet, mined out)."""
    w, u, dep, x, y = tiny
    # nothing live yet: the site book does not exist before the first op
    assert w._panel_op_context(x, y) is None
    _mine_once(w, u, x, y)
    ctx1 = w._panel_op_context(x, y)
    ctx2 = w._panel_op_context(x, y)
    assert ctx1 == ctx2
    assert ctx1 is not None
    # the front block's facts come through block_at itself (the GEO-12
    # remainder: the 3D panel is consumed by the runtime)
    st = w._panel_states[dep.did]
    ix, iz = st.current_block
    m, mult, useful = st.panel.block_at(ix, iz)
    assert ctx1["block"] == [ix, iz]
    assert ctx1["block_mass_kg"] == pytest.approx(m, rel=1e-12)
    assert ctx1["block_grade_mult"] == pytest.approx(mult, rel=1e-12)
    assert ctx1["block_useful_wt"] == pytest.approx(useful, rel=1e-12)
    assert ctx1["block_remaining_kg"] == pytest.approx(
        st.remaining_at(ix, iz), rel=1e-12
    )
    assert ctx1["drawn_kg"] == pytest.approx(st.drawn_kg, rel=1e-12)
    assert ctx1["strip_ratio"] == pytest.approx(0.5, abs=1e-9)
    assert ctx1["overburden_kg"] == pytest.approx(dep.overburden_kg, rel=1e-12)
    # purity: the reads moved no store
    assert w._panel_states[dep.did] is st
    assert w._waste_moved_kg[dep.did] == pytest.approx(
        st.drawn_kg * 0.5, rel=1e-9
    )
    # the honest None absences
    monkeypatch.setattr(refinery, "TYPED_MINING", False)
    assert w._panel_op_context(x, y) is None  # the gate closed
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    # a cell with no typed body
    bx, by = ((x + 10) % w.width, y)
    assert w._typed_deposit_at(bx, by) is None
    assert w._panel_op_context(bx, by) is None
    # a body with no panel state (never mined through the panel) -- the
    # geoless aggregate case
    w2, _u2, _dep2, x2, y2 = _rig(
        monkeypatch,
        deposit=dataclasses.replace(_body("test#geo01", (0, 0)), geometry=None),
    )
    assert w2._panel_op_context(x2, y2) is None
    # a MINED-OUT panel: no next op, honestly None
    w3, u3, dep3, x3, y3 = _rig(monkeypatch)
    while True:
        events: list[dict] = []
        if not w3._mine_op_start(u3, x3, y3, events):
            break
        w3._mine_op_complete(u3, x3, y3, events)
    assert w3._panel_states[dep3.did].mined_out
    assert w3._panel_op_context(x3, y3) is None


def test_site_prep_publishes_the_column_book_once(monkeypatch) -> None:
    """The SITE_PREPARED event publishes the body's overburden book ONCE
    (at the first panel op, never again): the COLUMN's integrated waste
    (2.75e8 kg over the 1e4 m2 footprint), NOT the deposit's nominal
    decoy (3.6e8 kg); the waste book accumulates per op after it."""
    column_body = _body(
        "test#col01", (0, 0),
        rock_mass_kg=5.5e8, ore_mass_kg=2.2e8, contained_mass_kg=1.6e8,
        recoverable_mass_kg=1.1e8, overburden_kg=3.6e8,
    )
    w, u, dep, x, y = _rig(monkeypatch, deposit=column_body,
                            column=PANEL_COLUMN)
    # the bites are availability-bound on this big-body fixture (the
    # blocks dwarf the cell) -- load the cell's legacy book up front so
    # three ops stay inside the minable window (the grid is the carrier)
    w.deposit_abundance[x, y] = 20000.0
    total = 0.0
    all_events: list[dict] = []
    for _ in range(3):
        got, events = _mine_once(w, u, x, y)
        total += got
        all_events.extend(events)
    preps = _events_of(all_events, "SITE_PREPARED")
    assert len(preps) == 1  # ONCE, whatever the number of ops
    assert preps[0]["overburden_kg"] == pytest.approx(2.75e8, abs=1e-3)
    assert preps[0]["overburden_source"] == "column"
    # the COLUMN's book, not the nominal decoy
    assert preps[0]["overburden_kg"] != pytest.approx(dep.overburden_kg,
                                                      rel=0.01)
    # the cached site book is the column's
    assert w._panel_overburden_kg[dep.did] == pytest.approx(2.75e8, rel=1e-12)
    # the waste accumulates: sum(yield x SR) over the three ops
    sr = 2.75e8 / 5.5e8
    assert w._waste_moved_kg[dep.did] == pytest.approx(total * sr, rel=1e-12)
    # a body whose site column CANNOT price the cover refuses loudly (the
    # short column, never the nominal decoy)
    short = SubsurfaceColumn(
        planet_id="panel-test", province_pid=0, province_kind="basin",
        layers=(_layer("fines", "regolith", 0.0, 5.0, 1500.0),),
        total_depth_m=5.0,
    )
    w2, u2, dep2, x2, y2 = _rig(monkeypatch, deposit=_body("test#col02", (0, 0)),
                                column=short)
    events: list[dict] = []
    assert w2._mine_op_start(u2, x2, y2, events) is False
    assert any("short of the body's top" in r for r in _failures(events))
    assert dep2.did not in w2._panel_overburden_kg
    assert dep2.did not in w2._waste_moved_kg
    assert not _events_of(events, "SITE_PREPARED")


def test_strip_prices_the_op_energy_and_ticks(monkeypatch) -> None:
    """The strip ratio prices the op: the energy is MINE_COST_PER_OP x
    (1 + SR) (the DEEP_MINE_ENERGY_MULT precedent on the SAME books), and
    the ticks are the HISTORICAL duration x (1 + SR) -- pinned against a
    gate-closed twin world that runs the same op unpriced."""
    w, u, dep, x, y = _rig(monkeypatch)  # SR == 0.5 exactly (nominal/rock)
    e_before = u.energy_kwh
    ab = float(w.deposit_abundance[x, y])
    events: list[dict] = []
    assert w._mine_op_start(u, x, y, events)
    # the energy: the single existing book scaled by the strip multiplier
    assert e_before - u.energy_kwh == pytest.approx(
        MINE_COST_PER_OP * 1.5, abs=1e-12
    )
    # the ticks: the historical duration x (1 + SR)
    hardness = KIND_HARDNESS["metal_ore"]
    historical = (
        (MINE_BASE_TICKS + hardness * MINE_TICKS_PER_HARDNESS)
        * (1.0 + 2.0 * u.parts["drill"].wear)
        * min(1.0, max(0.12, ab / MINE_OP_CAP_KG))
    )
    assert u.action_ticks_left == int(historical * 1.5)
    w._mine_op_complete(u, x, y, events)
    # the gate-closed twin: the SAME op unpriced (the legacy duration)
    monkeypatch.setattr(refinery, "TYPED_MINING", False)
    w2 = _world()
    x2, y2 = _ore_cell(w2)
    assert (x2, y2) == (x, y)
    _attach(w2, dep)
    u2 = w2.spawn_unit("rover-2")
    u2.x, u2.y = x2, y2
    e2_before = u2.energy_kwh
    ev2: list[dict] = []
    assert w2._mine_op_start(u2, x2, y2, ev2)
    assert u2.action_ticks_left == int(historical)
    assert e2_before - u2.energy_kwh == pytest.approx(
        MINE_COST_PER_OP, abs=1e-12
    )
    w2._mine_op_complete(u2, x2, y2, ev2)


def test_waste_identity_and_life_of_body_closure(tiny) -> None:
    """Per op the waste is exactly the yield x SR; over the whole body the
    spoil heap closes EXACTLY (sum(yield x SR) == SR x rock); and the
    spoil stays OFF the P1-T05 identity -- the conservation residual is
    exact through the whole campaign (the heap is a booked fact, never a
    tracked mass)."""
    w, u, dep, x, y = tiny
    sr = 0.5
    total_waste = 0.0
    total_yield = 0.0
    while True:
        events: list[dict] = []
        if not w._mine_op_start(u, x, y, events):
            break
        got = w._mine_op_complete(u, x, y, events)
        completed = _events_of(events, "MINING_COMPLETED")
        if not completed:
            break
        ev = completed[0]
        # per op: the waste is exactly the yield x SR
        assert ev["waste_moved_kg"] == pytest.approx(round(got * sr, 3),
                                                     abs=1e-9)
        total_yield += got
        total_waste += got * sr
    # the life-of-body closure: SR x rock, EXACT
    assert total_yield == pytest.approx(dep.rock_mass_kg, rel=1e-9)
    assert w._waste_moved_kg[dep.did] == pytest.approx(
        sr * dep.rock_mass_kg, rel=1e-12
    )
    assert total_waste == pytest.approx(sr * dep.rock_mass_kg, rel=1e-12)
    # the spoil stays OFF the tracked identity: the conservation residual
    # is exact to 1e-9 after the whole campaign
    assert w.mass_balance_error == pytest.approx(0.0, abs=1e-9)
    # the spoil heap is NOT inside mass_now_kg: the tracked mass moved
    # only the yield (grid -> cargo), never the waste
    assert u.cargo_kg == pytest.approx(total_yield, rel=1e-12)
    assert float(w.deposit_abundance.sum()) < w.initial_mass_kg  # grid paid


# ---------------------------------------------------------------------------
# 5. The gate: byte-identity, the differential, the rng parity
# ---------------------------------------------------------------------------


def test_gate_off_byte_identical_with_map_and_context_attached() -> None:
    """Gates closed (the default corpus): a world with the typed map AND
    the survey context attached behaves EXACTLY like a plain legacy world
    -- the same op sequence produces identical events AND the identical
    full to_dict JSON (the panel stores never exist)."""
    plain = _world()
    attached = _world()
    x, y = _ore_cell(plain)
    assert _ore_cell(attached) == (x, y)
    dep = _body("test#p001", (x, y))
    _attach(attached, dep)
    _attach_context(attached, PANEL_COLUMN)
    events_by_world: dict[str, list[dict]] = {}
    for tag, w in (("plain", plain), ("attached", attached)):
        u = w.spawn_unit("rover-1")  # the SAME id: the saves must match
        u.x, u.y = x, y
        collected: list[dict] = []
        for _ in range(2):
            ev: list[dict] = []
            assert w._mine_op_start(u, x, y, ev)
            w._mine_op_complete(u, x, y, ev)
            collected.extend(ev)
        events_by_world[tag] = collected
    assert events_by_world["plain"] == events_by_world["attached"]
    # and the FULL save is byte-identical (JSON, sorted keys)
    d_plain = json.dumps(plain.to_dict(), sort_keys=True)
    d_attached = json.dumps(attached.to_dict(), sort_keys=True)
    assert d_plain == d_attached
    # the panel stores never existed on either side
    for key in ("panel_states", "panel_overburden_kg", "panel_waste_moved_kg"):
        assert key not in plain.to_dict()
        assert key not in attached.to_dict()
    assert attached._panel_states == {}


def test_gate_differential_rng_parity_and_purity(monkeypatch) -> None:
    """The gate differential: the SAME cell, the SAME seed, the same one
    registry draw -- the panel world's yield is the front BLOCK while the
    legacy world's is the scaled bite (they differ); the rng_state is
    IDENTICAL after the op (the panel invents no draw); the 'survey'
    stream never exists; two same-seed gate-on worlds replay identically;
    and the sources carry no generator of their own."""
    # -- the differential + the parity -----------------------------------
    yields: dict[bool, float] = {}
    states: dict[bool, dict] = {}
    for gate in (False, True):
        monkeypatch.setattr(refinery, "TYPED_MINING", gate)
        w = _world()
        x, y = _ore_cell(w)
        dep = _body("test#p001", (x, y))
        _attach(w, dep)
        u = w.spawn_unit("rover-1")
        u.x, u.y = x, y
        available = float(w.deposit_abundance[x, y])
        events: list[dict] = []
        assert w._mine_op_start(u, x, y, events)
        got = w._mine_op_complete(u, x, y, events)
        yields[gate] = got
        states[gate] = w._rngs.to_state()
        if gate:
            # the panel bite: the front block exactly
            st = w._panel_states[dep.did]
            assert got == pytest.approx(
                st.panel.block_at(0, 0)[0], rel=1e-12
            )
        else:
            # the legacy bite: min(available x factor, cap, space,
            # available) with the SAME first 'mining' draw
            factor = 0.75 + 0.5 * float(_fresh_mining_rng().random())
            space = CARGO_CAP_KG - u.cargo_kg
            assert got == pytest.approx(
                min(available * factor, MINE_OP_CAP_KG, space, available),
                rel=1e-12,
            )
    # the differential is real: the panel TIGHTENS the bite
    assert yields[True] != yields[False]
    assert yields[True] < yields[False]
    # the rng parity: identical registry states (one draw each, the same
    # stream -- the panel consumed nothing extra)
    assert states[False] == states[True]
    assert "survey" not in states[True]  # the survey stream NEVER exists
    # -- the same-seed replay: two gate-on worlds, identical streams ------
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    streams: list[list[dict]] = []
    for _ in range(2):
        w = _world()
        x, y = _ore_cell(w)
        _attach(w, _body("test#p001", (x, y)))
        u = w.spawn_unit("rover-1")
        u.x, u.y = x, y
        collected: list[dict] = []
        for _ in range(3):
            got, events = _mine_once(w, u, x, y)
            collected.extend(events)
        streams.append(collected)
    assert streams[0] == streams[1]
    # -- the sources carry no generator of their own -----------------------
    src = inspect.getsource(mp)
    for banned in ("generator(", "stream_seed", "RngRegistry", ".random("):
        assert banned not in src
    for fn in (WorldState._panel_state_for,
               WorldState._panel_overburden_for,
               WorldState._mine_op_start_panel,
               WorldState._mine_op_complete_panel):
        s = inspect.getsource(fn)
        assert 'get("survey")' not in s
        assert "SURVEY_STREAM" not in s


# ---------------------------------------------------------------------------
# 6. The honest aggregate fallbacks
# ---------------------------------------------------------------------------


def test_geometryless_record_keeps_the_aggregate_books(monkeypatch) -> None:
    """A typed record WITHOUT its genetic geometry never gets a panel
    (the slice-3 contract: the panel is geometry-derived, never
    fabricated): the op runs the LEGACY aggregate path (the un-priced
    energy, the typed composition books, no panel facts in the event, no
    panel state, no site prep, no waste)."""
    geoless = dataclasses.replace(_body("test#geo01", (0, 0)), geometry=None)
    w, u, dep, x, y = _rig(monkeypatch, deposit=geoless)
    e_before = u.energy_kwh
    got, events = _mine_once(w, u, x, y)
    ev = _events_of(events, "MINING_COMPLETED")[0]
    # the aggregate books rode: the typed composition via the legacy path
    assert ev["deposit_dtype"] == dep.dtype
    assert ev["deposit_target"] == dep.target
    assert ev["booked_content_kg"]
    expected = od.realized_contained(
        dep.carriers, float(dep.ore_share), got  # UNSCALED: no block
    )
    kind = ev["kind"]
    assert u.cargo_contained_kg[kind] == pytest.approx(expected, rel=1e-9)
    # NO panel facts in the event, no panel state, no site prep, no waste
    for key in ("panel_block", "block_grade_mult", "strip_ratio",
                "waste_moved_kg"):
        assert key not in ev
    assert not _events_of(events, "SITE_PREPARED")
    assert w._panel_states == {}
    assert w._panel_overburden_kg == {}
    assert w._waste_moved_kg == {}
    # the aggregate op is UNPRICED (no strip multiplier: the legacy cost)
    assert e_before - u.energy_kwh == pytest.approx(
        MINE_COST_PER_OP, abs=1e-12
    )
    # the save carries no panel stores (the additive idiom)
    for key in ("panel_states", "panel_overburden_kg", "panel_waste_moved_kg"):
        assert key not in w.to_dict()
    # and the observability seams report the honest absence
    assert w.panel_books(dep.did) is None
    assert w.panel_ledger(
        dep.did, "confirmed", od.TechnicalCaps(rig_reach_m=1.0e6),
        od.Economics(),
    ) is None


def test_deep_body_keeps_the_borehole_chain_no_panel(monkeypatch) -> None:
    """A DEEP typed body under the open gate mines ONLY through the
    borehole chain (the pinned TZ 62.2 refusal without a hole); no panel
    state is ever built for it (the aggregate borehole books are the deep
    body's registered road -- no deep panel)."""
    deep = _body(
        "test#deep01", (0, 0),
        dtype="magmatic-segregation", access_class="deep",
        surface_state="buried", drill_class="deep-drill",
        depth_top_m=25.0, thickness_m=20.0, depth_center_m=35.0,
        overburden_kg=1.0e6,
    )
    w, u, dep, x, y = _rig(monkeypatch, deposit=deep)
    assert w._typed_deep_body_at(x, y) is not None
    events: list[dict] = []
    assert w._mine_op_start(u, x, y, events) is False
    assert _failures(events) == ["deep_body_requires_borehole"]
    # no panel state, no site book, no waste -- the deep body is NOT the
    # panel runtime's to book (the borehole chain's aggregate books are)
    assert w._panel_states == {}
    assert w._panel_overburden_kg == {}
    assert w._waste_moved_kg == {}
    assert w.panel_books(dep.did) is None


# ---------------------------------------------------------------------------
# 7. Save / load: additive stores, the mid-body resume, rot
# ---------------------------------------------------------------------------


def test_save_load_additive_resume_mid_body_and_rot(tiny) -> None:
    """The panel stores ride the save ONLY when non-empty (a plain legacy
    save carries none of the keys -- the additive idiom); the loaded
    world resumes the depletion MID-BODY (the front block is exactly
    (2, 0) after two ops); the closure is re-validated on load -- a
    rotted store raises."""
    w, u, dep, x, y = tiny
    # a plain legacy world saves NO panel stores (the pre-slice shape)
    plain = _world()
    for key in ("panel_states", "panel_overburden_kg", "panel_waste_moved_kg"):
        assert key not in plain.to_dict()
    # two ops: the front moves (0,0) -> (1,0) -> (2,0)
    got1, _ = _mine_once(w, u, x, y)
    got2, _ = _mine_once(w, u, x, y)
    assert w._panel_states[dep.did].current_block == (2, 0)
    drawn_before = w._panel_states[dep.did].drawn_kg
    data = w.to_dict()
    # the three stores ride (the campaign really ran)
    assert "panel_states" in data
    assert "panel_overburden_kg" in data and dep.did in data["panel_overburden_kg"]
    assert "panel_waste_moved_kg" in data
    assert data["panel_overburden_kg"][dep.did] == pytest.approx(
        dep.overburden_kg, rel=1e-12
    )
    # the load: the depletion resumes mid-body
    w2 = WorldState.from_dict(data)
    _attach(w2, dep)  # the sim's surface seam re-attaches the typed truth
    u2 = w2.units["rover-1"]
    st2 = w2._panel_states[dep.did]
    assert st2 == w._panel_states[dep.did]  # the exact frozen state
    assert st2.current_block == (2, 0)
    assert st2.drawn_kg == pytest.approx(got1 + got2, rel=1e-12)
    assert w2._panel_overburden_kg[dep.did] == pytest.approx(
        dep.overburden_kg, rel=1e-12
    )
    assert w2._waste_moved_kg[dep.did] == pytest.approx(
        (got1 + got2) * 0.5, rel=1e-12
    )
    # the resumed op mines exactly block (2, 0) -- no site prep re-emitted
    events: list[dict] = []
    assert w2._mine_op_start(u2, x, y, events)
    got3 = w2._mine_op_complete(u2, x, y, events)
    ev = _events_of(events, "MINING_COMPLETED")[0]
    assert ev["panel_block"] == [2, 0]
    assert got3 == pytest.approx(
        w2._panel_states[dep.did].panel.block_at(2, 0)[0], rel=1e-12
    )
    assert w2._panel_states[dep.did].drawn_kg == pytest.approx(
        drawn_before + got3, rel=1e-12
    )
    assert not _events_of(events, "SITE_PREPARED")  # ONCE, even across loads
    # the conservation identity through the save/load/resume
    assert w2.mass_balance_error == pytest.approx(0.0, abs=1e-9)
    # rot: a doctored depletion book raises at the load
    bad = w.to_dict()
    bad["panel_states"][dep.did]["remaining_kg"][0] = \
        bad["panel_states"][dep.did]["remaining_kg"][0] + 1.0
    with pytest.raises(ValueError, match="close on the rock mass"):
        WorldState.from_dict(bad)
    # rot on the drawn side raises too
    bad2 = w.to_dict()
    bad2["panel_states"][dep.did]["drawn_kg"] -= 1.0
    with pytest.raises(ValueError, match="close on the rock mass"):
        WorldState.from_dict(bad2)


def test_panel_books_and_ledger_observability_seams(tiny) -> None:
    """The observability seams: panel_books states the panel facts, the
    depletion, the overburden and the strip books (re-derived at the
    body's CENTER cell here -- the nominal, with no survey context
    attached); panel_ledger dresses the caller's chain and states the
    drawn fact; both honestly None for an unknown body."""
    w, u, dep, x, y = tiny
    got, _ = _mine_once(w, u, x, y)
    books = w.panel_books(dep.did)
    assert books is not None
    st = w._panel_states[dep.did]
    assert books["did"] == dep.did
    assert books["panel"] == st.panel.to_facts()
    assert books["drawn_kg"] == pytest.approx(got, rel=1e-12)
    assert books["remaining_kg"] == pytest.approx(
        dep.rock_mass_kg - got, rel=1e-9
    )
    assert books["mined_out"] is False
    assert books["waste_moved_kg"] == pytest.approx(got * 0.5, rel=1e-12)
    assert books["overburden_source"] == "nominal"
    assert books["overburden_kg"] == pytest.approx(dep.overburden_kg, rel=1e-12)
    assert books["strip_ratio"] == pytest.approx(0.5, abs=1e-9)
    # the ledger seam: the caller's knowledge/equipment/economics, the
    # panel's drawn fact
    ledger = w.panel_ledger(
        dep.did, "confirmed", od.TechnicalCaps(rig_reach_m=1.0e6),
        od.Economics(),
    )
    assert ledger is not None
    assert ledger.mined_kg == pytest.approx(got, rel=1e-12)
    assert ledger.knowledge_grade == "confirmed"
    assert ledger.remaining_kg == pytest.approx(
        ledger.economically_extractable_kg - got, rel=1e-12
    )
    # honest absences
    assert w.panel_books("test#nobody") is None
    assert w.panel_ledger(
        "test#nobody", "confirmed", od.TechnicalCaps(rig_reach_m=1.0e6),
        od.Economics(),
    ) is None
