"""PHASE 10-4 (TZ-SIM-DEEPENING §3): the component design channel.

Pinned here (formulas were FIXED BEFORE CODE -- the TZ §3 block):
- the LEGACY assembly stays byte-identical: no PMAD component, the dry-scaled
  700 m2 farm, the Ti tank, no component keys in the genome dict/fingerprint;
- the component rates derive from the REFERENCE BUS ITSELF (no new physics):
  2.2143 kg/m2 (1550 kg / 700 m2) and 5.0842 kg/kW (the same farm's kg/kW);
- a DESIGNED farm prints its EXACT area and pays every m2; the PMAD carries
  its rating in `extra` for the validator and the fleet pacing;
- the energy balance is LIVE: an undersized farm on a big hull honestly
  refuses (power_deficit -- the reference point carries a 7% margin, so the
  check was dead code until the farm became a design variable) and a bus
  rated above its farm refuses (bus_overrated);
- the tank class is the shell MATERIAL: the hoop-stress sizing prices the
  wall per metal (Al heavier than Ti at the same load, Steel heaviest) and
  the seal-kit rate follows the material;
- apply_design clamps to the demonstrated-hardware bands and inherits the
  parent's hardware for omitted/garbage fields;
- chain_power_w replaces the dry-scaled area ONLY for designed genomes (a
  bigger farm keeps more absolute kW at degraded health -- the panel
  survivability observable) and caps at the bus rating;
- the Э2 fingerprint canonizes the component hardware: a different farm/bus/
  tank class is a DIFFERENT proven experiment, repeating one is a production
  run (the anti-farming discipline extends to components);
- inheritance: the fields ride through mutate() unchanged (the design
  channel is the only inventor, the Э9 sail precedent) and survive pickles;
  a pre-10-4 genome dict (no component keys) reads the class defaults.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.engineering.probe import (
    BUS_KG_PER_KW,
    SOLAR_KG_PER_M2,
    build_vn_probe,
)
from vnp_sim.engineering.production import ARRAY_AREA_REF_M2, chain_power_w
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import (
    BUS_KW_MAX,
    BUS_KW_MIN,
    PANELS_M2_MAX,
    PANELS_M2_MIN,
    TANK_MATERIAL_DEFAULT,
    Genome,
    design_fingerprint,
)
from vnp_sim.universe.sim import SimState

SEED = 20261214
ION = "electric-ion"
NTP = "nuclear-thermal"


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def _violations(assembly) -> list[str]:
    return [v.code for v in assembly.validate()]


# --- the legacy identity ------------------------------------------------------


def test_legacy_assembly_is_unchanged():
    a = build_vn_probe()
    assert _violations(a) == []
    kinds = {c.cid for c in a.components}
    assert "p-pmad" not in kinds  # no bus hardware on a legacy hull
    solar = next(c for c in a.components if c.kind == "solar")
    assert solar.area_m2 == pytest.approx(700.0)  # the reference farm
    tank = next(c for c in a.components if c.kind == "tank")
    assert tank.material.name == TANK_MATERIAL_DEFAULT


def test_legacy_genome_publishes_nothing():
    g = Genome()
    d = g.as_dict()
    assert "panels_m2" not in d and "bus_kw" not in d
    assert "tank_material" not in d
    assert not g.is_component_designed
    # the exact legacy fingerprint string (the Э2 canon)
    assert design_fingerprint(g) == (
        '{"dry_kg":120000.0,"engine":"nuclear-thermal","engines":1,'
        '"fuel_frac":1.0,"hold_frac":1.0,"rover_count":2,"stages":1}'
    )


def test_component_rates_are_the_reference_bus_itself():
    assert SOLAR_KG_PER_M2 == pytest.approx(1550.0 / 700.0)
    assert BUS_KG_PER_KW == pytest.approx(
        (1550.0 / 700.0) / (0.32 * 1361.0) * 1000.0
    )  # 5.0842 kg/kW -- the farm's own kg/kW (conservative PMAD fork)
    assert PANELS_M2_MIN < PANELS_M2_MAX
    assert BUS_KW_MIN < BUS_KW_MAX


# --- the designed hardware ------------------------------------------------------


def test_designed_farm_prints_exact_area_and_pays_mass():
    a = build_vn_probe(panels_m2=900.0, bus_kw=350.0)
    assert _violations(a) == []  # a coherent design builds
    solar = next(c for c in a.components if c.kind == "solar")
    assert solar.area_m2 == pytest.approx(900.0)
    assert solar.mass_kg == pytest.approx(900.0 * SOLAR_KG_PER_M2)
    # the hull absorbed the farm delta (mass conservation, firewall I-1)
    hull = next(c for c in a.components if c.kind == "hull")
    assert hull.mass_kg > 0.0


def test_pmad_carries_mass_and_rating():
    a = build_vn_probe(panels_m2=900.0, bus_kw=350.0)
    pmad = [c for c in a.components if c.cid == "p-pmad"]
    assert len(pmad) == 1
    assert pmad[0].mass_kg == pytest.approx(350.0 * BUS_KG_PER_KW)
    assert pmad[0].extra["bus_rating_w"] == pytest.approx(350_000.0)
    # no bus field -> no PMAD component (the legacy hull)
    assert "p-pmad" not in {c.cid for c in build_vn_probe().components}


def test_undersized_farm_refuses_power_deficit():
    # 100 m2 generates 43.6 kW while the 120 t hull's duty-weighted draw is
    # 283 kW: the LIVE balance the reference design never could trip.
    a = build_vn_probe(panels_m2=100.0, bus_kw=30.0)
    assert "power_deficit" in _violations(a)
    # the coherent floor: the reference dry needs >= ~534 m2; the legacy
    # farm (dry-scaled) always balances -- the check was dead code before.
    assert _violations(build_vn_probe()) == []


def test_bus_above_the_farm_refuses():
    # 300 m2 generates 130.7 kW; a 200 kW rating is a fiction.
    a = build_vn_probe(panels_m2=300.0, bus_kw=200.0)
    assert "bus_overrated" in _violations(a)


def test_tank_material_prices_the_wall():
    # one coherent design point for ALL three classes (200 t dry, 140 t
    # propellant keeps the nuclear-pulse mission dv honest at every metal)
    point = dict(
        dry_kg=200_000.0, propellant_kg=140_000.0,
        panels_m2=1500.0, bus_kw=600.0,
    )
    ti = build_vn_probe(**point)
    al = build_vn_probe(tank_material="Al-6061-T6", **point)
    steel = build_vn_probe(tank_material="Steel-304", **point)
    assert _violations(ti) == [] and _violations(al) == []
    assert _violations(steel) == []
    m_ti = next(c for c in ti.components if c.kind == "tank").mass_kg
    m_al = next(c for c in al.components if c.kind == "tank").mass_kg
    m_steel = next(c for c in steel.components if c.kind == "tank").mass_kg
    assert m_al > m_ti  # yield 276 vs 880 MPa -> a thicker wall
    assert m_steel > m_al  # yield 215 MPa on an 8000 kg/m3 alloy
    # the hull still closes for every class (mass conservation holds)
    for a in (ti, al, steel):
        assert next(c for c in a.components if c.kind == "hull").mass_kg > 0.0
    # the seal-kit rate follows the shell material
    from vnp_sim.universe.sim import _tank_kg_per_prop

    r_ti = _tank_kg_per_prop()
    assert _tank_kg_per_prop("Al-6061-T6") > r_ti
    assert _tank_kg_per_prop("Steel-304") > _tank_kg_per_prop("Al-6061-T6")


# --- apply_design: the clamps and the inheritance -------------------------------


def test_apply_design_clamps_to_the_demonstrated_bands():
    sim = _sim()
    ship = sim.ships["X-1"]
    g = sim.apply_design(
        ship,
        {"panels_m2": 50.0, "bus_kw": 5.0, "tank_material": "Ti-6Al-4V"},
    )
    assert g.panels_m2 == PANELS_M2_MIN  # below the band: the smallest farm
    assert g.bus_kw == BUS_KW_MIN
    g = sim.apply_design(ship, {"panels_m2": 50_000.0, "bus_kw": 5000.0})
    assert g.panels_m2 == PANELS_M2_MAX
    assert g.bus_kw == BUS_KW_MAX


def test_apply_design_inherits_on_omitted_and_garbage_fields():
    sim = _sim()
    ship = sim.ships["X-1"]
    # a material outside the catalog metals keeps the parent's shell
    g = sim.apply_design(ship, {"tank_material": "SiC-ceramic"})
    assert g.tank_material == TANK_MATERIAL_DEFAULT
    g = sim.apply_design(ship, {"panels_m2": "garbage", "bus_kw": None})
    assert g.panels_m2 == 0.0 and g.bus_kw == 0.0
    # an omitted field keeps the PARENT's hardware (the stage-field rule)
    ship.genome = sim.apply_design(
        ship, {"panels_m2": 900.0, "bus_kw": 350.0, "tank_material": "Al-6061-T6"}
    )
    g2 = sim.apply_design(ship, {"engine": ION})
    assert g2.panels_m2 == 900.0 and g2.bus_kw == 350.0
    assert g2.tank_material == "Al-6061-T6"


# --- the fleet pacing (chain_power_w) -------------------------------------------


class _Ship:
    def __init__(self, genome: Genome, dry_kg: float = 120_000.0,
                 panel_health: float = 1.0):
        self.genome = genome
        self.dry_kg = dry_kg
        self.panel_health = panel_health


def test_chain_power_legacy_is_bit_identical():
    s = _Ship(Genome())
    assert chain_power_w(s, 1361.0) == pytest.approx(304_864.0)
    assert chain_power_w(s, 1361.0) == pytest.approx(
        ARRAY_AREA_REF_M2 * 1.0 * 0.32 * 1361.0
    )


def test_chain_power_designed_farm_and_bus_cap():
    s = _Ship(Genome(engine_name=ION, panels_m2=900.0))
    assert chain_power_w(s, 1361.0) == pytest.approx(900.0 * 0.32 * 1361.0)
    # the bus caps the routing even at a bright flux
    s.genome = Genome(engine_name=ION, panels_m2=900.0, bus_kw=200.0)
    assert chain_power_w(s, 1361.0) == pytest.approx(200_000.0)
    # a bus on a LEGACY farm caps the dry-scaled generation too
    s.genome = Genome(engine_name=ION, bus_kw=100.0)
    assert chain_power_w(s, 1361.0) == pytest.approx(100_000.0)
    s.genome = Genome(engine_name=ION, bus_kw=1000.0)
    assert chain_power_w(s, 1361.0) == pytest.approx(304_864.0)  # not binding


def test_panel_survivability_observable():
    # the живучесть readout: at the SAME degraded health fraction the farm
    # keeps its ABSOLUTE area -- the ratio is exactly the area ratio (the
    # fraction decays; the hardware does not shrink with it).
    legacy = _Ship(Genome(), panel_health=0.5)
    big = _Ship(Genome(engine_name=ION, panels_m2=2000.0), panel_health=0.5)
    ratio = chain_power_w(big, 1361.0) / chain_power_w(legacy, 1361.0)
    assert ratio == pytest.approx(2000.0 / 700.0)


# --- the Э2 fingerprint and inheritance ------------------------------------------


def test_fingerprint_canonizes_the_component_hardware():
    base = Genome(engine_name=ION)
    fp0 = design_fingerprint(base)
    assert design_fingerprint(Genome(engine_name=ION)) == fp0  # stable
    g1 = Genome(engine_name=ION, panels_m2=900.0)
    g2 = Genome(engine_name=ION, panels_m2=1200.0)
    g3 = Genome(engine_name=ION, tank_material="Al-6061-T6")
    assert design_fingerprint(g1) != fp0
    assert design_fingerprint(g2) != design_fingerprint(g1)
    assert design_fingerprint(g3) != fp0
    assert design_fingerprint(g1) == design_fingerprint(
        Genome(engine_name=ION, panels_m2=900.0)
    )


def test_mutate_inherits_components_unchanged():
    # a designed parent passes the hardware through the blind ladder
    # unchanged (the design channel is the only inventor, the Э9 rule)
    sim = _sim()
    ship = sim.ships["X-1"]
    parent = sim.apply_design(
        ship, {"panels_m2": 900.0, "bus_kw": 350.0, "tank_material": "Steel-304"}
    )
    rng = DeterministicRng(
        __import__("vnp_sim.core.rng", fromlist=["generator"]).generator(
            __import__("vnp_sim.core.rng", fromlist=["stream_seed"]).stream_seed(
                sim.seed, "genome:mut-a1"
            )
        )
    )
    child = parent.mutate(rng, 9)
    assert child.panels_m2 == pytest.approx(900.0)
    assert child.bus_kw == pytest.approx(350.0)
    assert child.tank_material == "Steel-304"


def test_pickle_round_trip_and_legacy_defaults():
    g = Genome(engine_name=ION, panels_m2=900.0, bus_kw=350.0,
               tank_material="Al-6061-T6")
    g2 = pickle.loads(pickle.dumps(g))
    assert g2.is_component_designed
    assert g2.panels_m2 == 900.0 and g2.bus_kw == 350.0
    assert g2.tank_material == "Al-6061-T6"
    # a pre-10-4 genome (its __dict__ predates the fields) reads the class
    # defaults -- every old save loads honestly
    legacy = Genome.__new__(Genome)
    blob = pickle.dumps(legacy)
    g3 = pickle.loads(blob)
    assert g3.panels_m2 == 0.0 and g3.bus_kw == 0.0
    assert g3.tank_material == TANK_MATERIAL_DEFAULT
    assert not g3.is_component_designed


# --- the end-to-end observable on the child --------------------------------------


_E2E = {
    "engine": ION, "stages": 2, "dry_kg": 300_000.0, "engines": 2,
    # B-2/N32 (the conftest twin, dated reason): the bus share must be
    # able to hold the child's own landing pool under live tanks -- the
    # [0.85, 0.15] ion-heavy split is a born-dead blueprint the birth
    # guarantee now refuses.
    "stage_engines": [ION, NTP], "stage_fuel_frac": [0.25, 0.75],
    # B-1 (canon 21.4, 2026-12-49): the deliberate legacy declaration
    "stage_tank_kinds": ["storable", "storable"],
    # the farm sized WITH the hull: at 300 t dry the duty draw is ~730 kW,
    # jitter takes it to ~805 -- the 2000 m2 farm generates 871.6 kW and the
    # 700 kW bus routes it (the coherent design the validator demands)
    "panels_m2": 2000.0, "bus_kw": 700.0,
}


def test_designed_build_flies_its_farm_end_to_end(designed_child):
    sim = _sim()
    child = designed_child(sim, "X-1", panels_m2=2000.0, bus_kw=700.0)
    assert child.genome.panels_m2 == pytest.approx(2000.0)
    assert child.genome.bus_kw == pytest.approx(700.0)
    # the observable: the child's plant paces at ITS OWN hardware -- at the
    # bright sol flux the 2000 m2 farm generates ~19 MW and the PMAD routes
    # EXACTLY its 700 kW rating (the cap is the design's honest ceiling)
    flux = sim._chain_flux(child)
    mine = chain_power_w(child, flux)
    farm_w = 2000.0 * 0.32 * flux * child.panel_health
    assert farm_w > 700_000.0  # the cap binds at this flux
    assert mine == pytest.approx(700_000.0)  # the bus rating, not the farm
    reference = _Ship(Genome(), dry_kg=child.dry_kg,
                      panel_health=child.panel_health)
    assert mine != pytest.approx(chain_power_w(reference, flux))


def test_component_design_is_one_experiment_and_a_repeat_is_not():
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    built = 0
    for _ in range(600):
        ship.hold_kg = 2_000_000.0
        ship.set_tanks(ship.fuel_cap_kg)
        if sim.build_child(ship.id, design=dict(_E2E)):
            built += 1
            if built >= 2:
                break
    assert built >= 2
    # Э2 with components: the FIRST build proved the configuration, the
    # repeat is a production run -- the ledger counts it exactly once.
    assert sim.tech_experiments == 1
