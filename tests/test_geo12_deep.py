"""GEO-12 slice 2b pins: DEEP MINING (TZ-PLANETARY-GEOLOGY PART XX 62.2,
the mandatory part; world/state.py typed_deep_at/draw_typed_deep + the
economy.py deep_mine verb, night 67).

Deep typed bodies exist in the typed map but NEVER express in the
legacy grid (the GEO-8 pin -- pinned again here from the mining side:
the surface seam keeps excluding them). These pins hold the honest
extraction chain:

* the twin seams: _typed_deposit_at EXCLUDES deep bodies, typed_deep_at
  resolves EXACTLY those (a deep body is reachable only through the
  deep seam -- never through the abundance grid);
* the depletion ledger: draws clamp to the body's remaining ore mass,
  exhaust at zero, resume across the save/load roundtrip, and the
  drawn book is the ONLY depletion state (the typed map itself stays
  the pure rebuilt truth);
* the parcel: the drawn rock carries the GEO-3 stoichiometry (the same
  realized_contained the surface mining consumes);
* the verb: the equipment cap (a body deeper than the DEEP_RIG's 50 m
  reach refuses -- never a silent clamp), the honest refusals (no deep
  body under the site, an exhausted body, the plant window), the hole
  book (a first campaign pays the drilling energy; a re-entry skips
  it), the drawn ore lands in the hold as TYPED ore with its realized
  composition booked, and the campaign's facts ride the event;
* gate discipline: books closed -> the verb refuses and the legacy
  corpus never sees a deep body at all.
"""

from __future__ import annotations

import json

import pytest

from vnp_sim.core.rng import RngRegistry
from vnp_sim.engineering import production as prod
from vnp_sim.engineering import refinery
from vnp_sim.universe import sim as sim_mod
from vnp_sim.world import ore_deposits as od
from vnp_sim.world import sampling as sampling_mod
from vnp_sim.world import terrain as terrain_mod
from vnp_sim.world.state import WorldState

EPISODE_SEED = 42
SEED = 20261207


# ---------------- a world with a synthetic deep body ----------------

def _deep_deposit(depth_top_m: float = 30.0, **kw) -> od.DepositModel:
    base = dict(
        did="test#deep01", dtype="magmatic-segregation", province_pid=0,
        province_kind="volcanic-plain", origin_process="magmatism",
        host_rock="anorthosite", carriers=(("magnetite", 1.0),),
        ore_share=0.60, target_kind="element", target="Fe",
        grade_wt=0.43, grade_oxide_wt=0.62, impurities=(),
        volatile_free_wt=0.0, volatile_structural_wt=0.0,
        center=(20, 16), area_cells=9, area_km2=9.0, shape="compact",
        depth_top_m=depth_top_m, thickness_m=8.0,
        depth_center_m=depth_top_m + 4.0, heterogeneity=0.3,
        structure="massive", density_kg_m3=3300.0, mohs_effective=6.0,
        porosity=0.05, abrasiveness=0.6, wall_stability="good",
        permeability="low",
        rock_mass_kg=2.38e8, ore_mass_kg=1.4e8, contained_mass_kg=1.0e8,
        recoverable_mass_kg=9.2e7, reserve_class="inferred",
        uncertainty_pct=35.0, access_class="deep", dip="steep",
        surface_state="buried", drill_class="deep-drill",
        overburden_kg=5.0e6, hazard="nominal", note="deep test",
    )
    base.update(kw)
    return od.DepositModel(**base)


_COLUMN = (
    od.SubsurfaceLayer(name="regolith", top_m=0.0, thickness_m=8.0),
    od.SubsurfaceLayer(name="upper-crust", top_m=8.0, thickness_m=992.0),
)


def _world_with_deep(depth_top_m: float = 30.0,
                     seed: int = EPISODE_SEED) -> WorldState:
    w = WorldState(
        RngRegistry(seed),
        terrain_mod.SurfaceParams(
            radius_km=3000.0, gravity_ms2=3.7, temp_c=-60.0,
            age_gyr=4.5, resource_rich=1.2, landscape="plains",
            tectonics="none", chemistry=(),
        ),
    )
    w.set_typed_deposits(od.TypedDepositMap(
        planet_id="test", deposits=(_deep_deposit(depth_top_m),),
        column=_COLUMN,
    ))
    return w


# ---------------------------------------------------------------------------
# 1. The twin seams
# ---------------------------------------------------------------------------

def test_the_twin_seams_split_surface_from_deep() -> None:
    w = _world_with_deep()
    cell = next(iter(w._typed_cells))
    # the SURFACE seam excludes the deep body (the GEO-8 pin)
    assert w._typed_deposit_at(cell[0], cell[1]) is None
    # the DEEP seam resolves exactly it
    d = w.typed_deep_at(cell[0], cell[1])
    assert d is not None and d.access_class == "deep"
    assert d.did == "test#deep01"
    # and a cell outside the footprint carries nothing either way
    assert w.typed_deep_at(cell[0] + 50, cell[1]) is None
    # without a typed map the deep seam refuses honestly
    w2 = _world_with_deep()
    w2.set_typed_deposits(None)
    assert w2.typed_deep_at(cell[0], cell[1]) is None


# ---------------------------------------------------------------------------
# 2. The depletion ledger
# ---------------------------------------------------------------------------

def test_draws_clamp_deplete_and_resume() -> None:
    w = _world_with_deep()
    dep = next(iter(w._typed_deposits.deposits))
    p1 = w.draw_typed_deep("test#deep01", 1000.0)
    assert p1 is not None and p1["drawn_kg"] == pytest.approx(1000.0)
    assert p1["remaining_kg"] == pytest.approx(dep.ore_mass_kg - 1000.0)
    assert not p1["exhausted"]
    # a non-deep or unknown did refuses with None
    assert w.draw_typed_deep("no-such-body", 1.0) is None
    # a huge request clamps to what remains (never a negative reservoir)
    p2 = w.draw_typed_deep("test#deep01", dep.ore_mass_kg * 10.0)
    assert p2["drawn_kg"] == pytest.approx(dep.ore_mass_kg - 1000.0)
    assert p2["exhausted"]
    # the exhausted body refuses at zero
    p3 = w.draw_typed_deep("test#deep01", 1.0)
    assert p3 is not None and p3["drawn_kg"] == 0.0 and p3["exhausted"]
    # the ledger rides the save and resumes exactly
    d = json.loads(json.dumps(w.to_dict()))
    assert d["typed_drawn_kg"]["test#deep01"] == pytest.approx(
        dep.ore_mass_kg
    )
    w2 = WorldState.from_dict(d)
    # the typed map is rebuilt by the caller (the pure truth); the
    # LEDGER is the persisted state
    assert w2._typed_drawn_kg["test#deep01"] == pytest.approx(dep.ore_mass_kg)
    # a pre-slice save (no keys) loads the honest empty ledgers
    w3 = WorldState.from_dict({
        k: v for k, v in json.loads(json.dumps(w.to_dict())).items()
        if k not in ("typed_drawn_kg", "deep_holes")
    })
    assert w3._typed_drawn_kg == {} and w3._deep_holes == {}


def test_the_parcel_carries_the_realized_stoichiometry() -> None:
    w = _world_with_deep()
    parcel = w.draw_typed_deep("test#deep01", 10_000.0)
    dep = parcel["deposit"]
    expect = od.realized_contained(dep.carriers, dep.ore_share, 10_000.0)
    assert parcel["contained"] == pytest.approx(expect)
    assert sum(parcel["contained"].values()) < parcel["drawn_kg"]
    # the drawn mass is ore rock, the content rides AT THE ROUTE SHARES


# ---------------------------------------------------------------------------
# 3. The verb
# ---------------------------------------------------------------------------

@pytest.fixture()
def deep_sim(monkeypatch):
    """The legacy universe with a landed ship; the typed books ON and the
    surface seeded with a synthetic deep body through the world seam."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("D-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 1_000_000.0
    surface = sim.get_surface("sol-p1")
    surface.set_typed_deposits(od.TypedDepositMap(
        planet_id="sol-p1", deposits=(_deep_deposit(30.0),), column=_COLUMN,
    ))
    return sim, ship, surface


def _events(sim, name: str):
    out = [e for e in sim.pending if e.get("event") == name]
    sim.pending.clear()
    return out


def test_the_gate_and_site_refusals(monkeypatch) -> None:
    # books closed: the verb refuses and never sees a deep body
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=SEED)
    ship = sim.spawn_ship("D-0", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    assert sim.deep_mine(ship.id) is False
    assert ship.last_result == "books_off"
    # a world with NO deep body under the given cell
    sim2 = sim_mod.SimState.create(seed=SEED)
    ship2 = sim2.spawn_ship("D-0", "sol", "sol-p1", is_bot=False)
    ship2.state = "LANDED"
    surface2 = sim2.get_surface("sol-p1")
    surface2.set_typed_deposits(od.TypedDepositMap(
        planet_id="sol-p1", deposits=(), column=_COLUMN,
    ))
    monkeypatch.setattr(refinery, "TYPED_MINING", True)
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    assert sim2.deep_mine(ship2.id, x=5, y=5) is False
    assert ship2.last_result == "no_deep_body"


def test_the_equipment_cap_is_the_librarys_own(deep_sim) -> None:
    sim, ship, surface = deep_sim
    # a body deeper than the DEEP_RIG's reach refuses -- the same
    # refusal the rover drill's depth gate gives, never a silent clamp
    surface.set_typed_deposits(od.TypedDepositMap(
        planet_id="sol-p1", deposits=(_deep_deposit(80.0),), column=_COLUMN,
    ))
    assert sampling_mod.DEEP_RIG.max_depth_m == 50.0
    assert sim.deep_mine(ship.id) is False
    assert ship.last_result == "depth_beyond_equipment"


def test_the_happy_campaign_and_the_hole_book(deep_sim) -> None:
    sim, ship, surface = deep_sim
    dep = next(iter(surface._typed_deposits.deposits))
    # grow an honest chain window (the fresh ship's first window is one
    # decision period; the campaign needs the drilling energy)
    sim.step(3000)
    stocks0 = prod.ensure_stocks(ship)
    ore0 = float(stocks0.get("ore", 0.0))
    typed0 = float(getattr(ship, "hold_ore_typed_kg", 0.0) or 0.0)
    ok = sim.deep_mine(ship.id, x=20, y=16, kg=5_000.0)
    assert ok, ship.last_result
    ev = _events(sim, "DEEP_MINED")[-1]
    assert ev["deposit_id"] == dep.did
    assert ev["new_hole"] is True  # the first campaign pays the hole
    assert ev["drill_kj"] > 0.0
    # the drawn rock is in the chain's ORE stock as TYPED ore with its
    # content (the add_ore seam books the stocks, not the raw hold)
    stocks1 = prod.ensure_stocks(ship)
    assert float(stocks1.get("ore", 0.0)) == pytest.approx(
        ore0 + ev["drawn_kg"], abs=0.11
    )
    assert ship.hold_ore_typed_kg == pytest.approx(
        typed0 + ev["drawn_kg"], abs=0.11
    )
    steel = ship.hold_ore_contained_kg.get("Steel-304", 0.0)
    assert steel == pytest.approx(
        ev["contained_kg"].get("Steel-304", 0.0), abs=0.11
    )
    assert steel > 0.0  # the magnetite body realizes its route target
    # the depletion ledger + the hole ride the world state
    assert surface._typed_drawn_kg[dep.did] == pytest.approx(ev["drawn_kg"])
    assert surface.deep_hole_depth(20, 16, dep.did) == pytest.approx(
        dep.depth_top_m
    )
    # a RE-ENTRY campaign skips the drilling energy (the hole persists)
    sim.step(3000)
    ok2 = sim.deep_mine(ship.id, x=20, y=16, kg=500.0)
    assert ok2, ship.last_result
    ev2 = _events(sim, "DEEP_MINED")[-1]
    assert ev2["new_hole"] is False
    assert ev2["drill_kj"] == 0.0
    assert surface._typed_drawn_kg[dep.did] == pytest.approx(
        ev["drawn_kg"] + ev2["drawn_kg"]
    )
    # the mass ledger of the SURFACE stays closed (the deep body was
    # never in it -- the rock left the untracked reservoir to the hold)
    assert abs(surface.mass_balance_error) < 1e-6


def test_the_exhaustion_and_plant_busy_refusals(deep_sim) -> None:
    sim, ship, surface = deep_sim
    dep = next(iter(surface._typed_deposits.deposits))
    # exhaust the body through the world seam directly (a fleet could
    # have drawn it in earlier campaigns): the verb then refuses
    surface.draw_typed_deep(dep.did, dep.ore_mass_kg)
    assert sim.deep_mine(ship.id, x=20, y=16) is False
    assert ship.last_result == "deposit_exhausted"
    # a FRESH body (a different did -- the depletion ledger is history,
    # it never resets on a re-attach) and a spent window: the campaign
    # right after a successful one reads plant_busy (elapsed = 0 since
    # the last chain stamp -> the window carries nothing)
    surface.set_typed_deposits(od.TypedDepositMap(
        planet_id="sol-p1", deposits=(_deep_deposit(30.0, did="test#deep02"),),
        column=_COLUMN,
    ))
    surface._deep_holes = {}  # a fresh hole for the fresh body
    sim.step(3000)
    assert sim.deep_mine(ship.id, x=20, y=16, kg=1000.0) is True
    assert sim.deep_mine(ship.id, x=20, y=16, kg=1000.0) is False
    assert ship.last_result == "plant_busy"


def test_the_bot_dispatch_route(deep_sim) -> None:
    sim, ship, _surface = deep_sim
    # grow an honest window first (the campaign needs the drilling
    # energy; the fresh ship's first window is one decision period and
    # whether it covers the hole depends on the real column -- the
    # stepped window deterministically does)
    sim.step(3000)
    sim.dispatch_bot_action(ship.id, {"type": "deep_mine", "x": 20, "y": 16,
                                      "kg": 1000.0})
    assert _events(sim, "DEEP_MINED"), "the route executed"
    # and the immediate re-entry refuses through the SAME route (the
    # spent window): the AI's one execution path carries refusals too
    sim.dispatch_bot_action(ship.id, {"type": "deep_mine", "x": 20, "y": 16,
                                      "kg": 1000.0})
    assert ship.last_result == "plant_busy"
