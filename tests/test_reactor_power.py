"""PHASE 3-E (TZ-SIM-DEEPENING §11): the BOOKED fission power in the bus ledger.

Formulas were FIXED BEFORE CODE (the TZ §11 block). Pinned here:
- the constants are the CONSERVATIVE end of the SP-100 mass band: one block
  = 100 kWe / 3600 kg (36 kg/kWe), at most REACTOR_BLOCKS_MAX blocks;
- the LEGACY paths stay byte-identical: no reactor component, no genome
  dict/fingerprint key, the EXACT legacy chain_power_w formula;
- a DESIGNED reactor prints its component (the hull pays the full block
  mass) and the validator referees the SUM farm+reactor (power_deficit /
  bus_overrated) -- a reactor ALONE cannot back a 1 MW bus, an honest
  fiction check;
- chain_power_w adds the CONSTANT block power (fission does not scale with
  the solar flux or panel_health) and the bus ceiling cuts the SUM;
- the Э8 burn gate: an ion craft at a dim star refuses without a booked
  reactor and flies with one (the demand counts modules; 2 modules need
  2 blocks, the honest NEP sizing);
- the Э2 fingerprint canonizes the reactor hardware; apply_design clamps
  to whole blocks and inherits; mutations never touch the field (the
  design-channel discipline, the Э9/10-4 precedent) and take no extra RNG
  draws; pre-3-E pickles read the class default 0;
- end-to-end: a born child books its reactor, paces at farm+reactor and
  the Э2 ledger counts the configuration exactly once.
"""

from __future__ import annotations

import pickle
import sys

sys.path.insert(0, ".")

import pytest

from vnp_sim.core.rng import generator, stream_seed
from vnp_sim.engineering.probe import build_vn_probe
from vnp_sim.engineering.production import (
    ARRAY_AREA_REF_M2,
    ARRAY_ETA,
    chain_power_w,
)
from vnp_sim.universe.bots import DeterministicRng
from vnp_sim.universe.genome import (
    REACTOR_BLOCK_KG,
    REACTOR_BLOCK_KW,
    REACTOR_BLOCKS_MAX,
    Genome,
    design_fingerprint,
)
from vnp_sim.universe.sim import SimState

# SEED = the Э8 file's seed: eps-eri-p1 sits at 3.673 AU around L=0.34 --
# the DIM station (flux 34.3 W/m2) where the honest power deficit lives.
SEED = 20261212
ION = "electric-ion"
NTP = "nuclear-thermal"

TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    sim = SimState.create(seed=SEED)
    sim.spawn_ship("X-1", "sol", "sol-p1", is_bot=False)
    return sim


def _violations(assembly) -> list[str]:
    return [v.code for v in assembly.validate()]


def _ion_genome(engines: int, reactor_blocks: int = 0) -> Genome:
    return Genome(
        engine_name=ION,
        stages=1,
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=engines,
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )


class _Ship:
    """Minimal chain_power_w surface (the pacing reads genome/dry/health)."""

    def __init__(self, genome: Genome, dry_kg: float = 120_000.0,
                 panel_health: float = 1.0):
        self.genome = genome
        self.dry_kg = dry_kg
        self.panel_health = panel_health


# --- the constants: the conservative end of the SP-100 band --------------------


def test_constants_are_the_conservative_sp100_band():
    # one block = 100 kWe / 3600 kg = 36 kg/kWe -- the HEAVIEST published
    # estimate of the SP-100 system (3600 kg system-definition study vs
    # 2770 kg from the Dean-1985 shield share; the program requirement was
    # < 3000 kg). The sim over-prices the block, never under-prices it.
    assert REACTOR_BLOCK_KW == 100.0
    assert REACTOR_BLOCK_KG == 3600.0
    assert REACTOR_BLOCK_KG / REACTOR_BLOCK_KW == pytest.approx(36.0)
    assert 1 <= REACTOR_BLOCKS_MAX <= 10
    assert REACTOR_BLOCKS_MAX == 5  # 500 kWe max: 5 x SP-100-class blocks


# --- the legacy identity -------------------------------------------------------


def test_legacy_assembly_and_genome_publish_nothing():
    a = build_vn_probe()
    assert "p-reactor" not in {c.cid for c in a.components}
    assert _violations(a) == []
    g = Genome()
    assert g.reactor_blocks == 0
    assert not g.is_component_designed
    assert "reactor_blocks" not in g.as_dict()


def test_legacy_fingerprint_string_is_unchanged():
    # the exact legacy Э2 canon (one string, byte-identical)
    assert design_fingerprint(Genome()) == (
        '{"dry_kg":120000.0,"engine":"nuclear-thermal","engines":1,'
        '"fuel_frac":1.0,"hold_frac":1.0,"rover_count":2,"stages":1}'
    )


def test_legacy_chain_power_is_bit_identical():
    s = _Ship(Genome())
    expected = ARRAY_AREA_REF_M2 * 1.0 * ARRAY_ETA * 1361.0
    assert chain_power_w(s, 1361.0) == pytest.approx(expected)
    assert chain_power_w(s, 1361.0) == pytest.approx(304_864.0)
    # a bus-only legacy design caps the dry-scaled generation (10-4 path)
    s.genome = Genome(engine_name=ION, bus_kw=100.0)
    assert chain_power_w(s, 1361.0) == pytest.approx(100_000.0)


# --- the designed hardware ------------------------------------------------------


def test_reactor_prints_component_and_the_hull_pays_it():
    a = build_vn_probe(
        dry_kg=300_000.0, engine_name=NTP, panels_m2=100.0, reactor_blocks=2
    )
    reactor = next(c for c in a.components if c.kind == "reactor")
    assert reactor.cid == "p-reactor"
    assert reactor.mass_kg == pytest.approx(2 * REACTOR_BLOCK_KG)
    assert reactor.extra["reactor_rating_w"] == pytest.approx(
        2 * REACTOR_BLOCK_KW * 1000.0
    )
    assert reactor.extra["reactor_blocks"] == 2
    # zero own draw/heat: conversion + rejection ride INSIDE the block rate
    assert reactor.power_draw_w == 0.0 and reactor.heat_w == 0.0
    # the hull absorbed the block delta (mass conservation, firewall I-1)
    assert next(c for c in a.components if c.kind == "hull").mass_kg > 0.0
    assert "nonpositive_mass" not in _violations(a)


def test_validator_referees_the_sum_farm_plus_reactor():
    # a 180 t hull with a token 100 m2 farm honestly refuses (the LIVE
    # balance: duty draw ~440 kW against 43.6 kW of farm)
    refus = build_vn_probe(
        dry_kg=180_000.0, engine_name=NTP, panels_m2=100.0,
    )
    assert "power_deficit" in _violations(refus)
    # the SAME hull with 5 booked blocks covers the duty draw -- the fission
    # source is generation the referee must count (43.6 kW farm + 500 kW
    # reactor >= draw; the residual delta_v_short is the tank budget, not
    # the power ledger -- both builds carry it, only the power line flips)
    rescued = build_vn_probe(
        dry_kg=180_000.0, engine_name=NTP, panels_m2=100.0, reactor_blocks=5,
    )
    assert "power_deficit" not in _violations(rescued)


def test_bus_rating_must_be_backed_by_farm_plus_reactor():
    # 1 MW bus: farm 2000 m2 (871.7 kW) + 2 blocks (200 kW) backs it
    ok = build_vn_probe(
        dry_kg=320_000.0, engine_name=NTP, panels_m2=2000.0,
        bus_kw=1000.0, reactor_blocks=2, stage_engines=(NTP, NTP),
    )
    assert "bus_overrated" not in _violations(ok)
    # farm 700 m2 + 5 blocks = 804.9 kW < 1 MW: the reactor ALONE does not
    # back a 1 MW bus (the honest fiction check, now on the SUM)
    over = build_vn_probe(
        dry_kg=320_000.0, engine_name=NTP, panels_m2=700.0,
        bus_kw=1000.0, reactor_blocks=5, stage_engines=(NTP, NTP),
    )
    assert "bus_overrated" in _violations(over)


# --- the fleet pacing (chain_power_w) -------------------------------------------


def test_chain_power_adds_the_constant_block_power():
    s = _Ship(Genome())
    farm_1au = ARRAY_AREA_REF_M2 * ARRAY_ETA * 1361.0
    s.genome = Genome(reactor_blocks=1)
    assert chain_power_w(s, 1361.0) == pytest.approx(farm_1au + 100_000.0)
    # fission does NOT scale with the flux: at a dim station the block is
    # the whole supply (the farm's share collapses, the kW stay)
    dim = 0.01  # W/m2: a dead station (the farm share collapses to ~2 W)
    s.genome = Genome()
    legacy_dim = chain_power_w(s, dim)
    s.genome = Genome(reactor_blocks=1)
    assert chain_power_w(s, dim) == pytest.approx(legacy_dim + 100_000.0)
    assert legacy_dim < 100.0  # the farm is dead out here; the block is not
    # panel_health degrades the FARM share only -- the block is immune
    s.genome = Genome(reactor_blocks=3)
    s.panel_health = 0.5
    assert chain_power_w(s, 1361.0) == pytest.approx(
        farm_1au * 0.5 + 3 * 100_000.0
    )


def test_bus_ceiling_cuts_the_sum_not_just_the_farm():
    # farm 900 m2 (392.0 kW at 1 AU) + 5 blocks (500 kW) = 892 kW; the 350
    # kW PMAD routes exactly its rating -- bright or dim, the cap is the bus
    s = _Ship(Genome(engine_name=ION, panels_m2=900.0, bus_kw=350.0,
                     reactor_blocks=5))
    assert chain_power_w(s, 1361.0) == pytest.approx(350_000.0)
    assert chain_power_w(s, 1.0) == pytest.approx(350_000.0)
    # an unrated bus on the same hardware lets the SUM through
    s.genome = Genome(engine_name=ION, panels_m2=900.0, reactor_blocks=5)
    assert chain_power_w(s, 1361.0) == pytest.approx(891_968.0)


# --- the Э8 burn gate ------------------------------------------------------------


def _ion_ship(sim: SimState, ship_id: str, engines: int, reactor_blocks: int):
    sim.spawn_ship(
        ship_id, "eps-eri", "eps-eri-p1", is_bot=False,
        genome=_ion_genome(engines, reactor_blocks),
    )
    ship = sim.ships[ship_id]
    ship.fuel_kg = ship.fuel_cap_kg
    return ship


def test_dim_star_throttles_without_a_booked_reactor():
    sim = _sim()
    ship = _ion_ship(sim, "I-1", engines=2, reactor_blocks=0)
    demand = ship.electric_burn_demand_w(None)
    assert demand == pytest.approx(2 * 96_600.0)  # 2 x NEXT-C modules
    supply = chain_power_w(ship, sim._chain_flux(ship))
    assert supply < demand  # the eps-eri farm cannot cover the wall
    # PHASE 3-T: the deficit is no longer an outright refusal -- the burn
    # THROTTLES to the fraction the farm can actually draw (and the honest
    # TWR/hours consequences price the weak burn downstream).
    assert sim._burn_throttle(ship, None) == pytest.approx(supply / demand)


def test_booked_blocks_make_the_ion_burn_fly_at_the_dim_star():
    sim = _sim()
    ship = _ion_ship(sim, "I-2", engines=2, reactor_blocks=2)
    demand = ship.electric_burn_demand_w(None)
    supply = chain_power_w(ship, sim._chain_flux(ship))
    # the honest NEP sizing: 2 modules need 2 blocks -- farm + 200 kWe >= 193.2 kWe
    assert supply == pytest.approx(chain_power_w(_Ship(Genome(), dry_kg=ship.dry_kg,
                                                   panel_health=ship.panel_health),
                                                sim._chain_flux(ship)) + 200_000.0)
    assert supply >= demand
    # full coverage: the exact Э8 pass branch (theta = 1.0 bit-identical)
    assert sim._burn_throttle(ship, None) == 1.0


def test_module_count_must_match_the_block_count():
    sim = _sim()
    # 3 modules (289.8 kWe demand) against 2 blocks (200 kWe): the honest
    # deficit -- booking hardware below the demand still THROTTLES the wall
    # (theta = 200/289.8); the full set covers every module at theta = 1.
    short = _ion_ship(sim, "I-3", engines=3, reactor_blocks=2)
    assert short.electric_burn_demand_w(None) == pytest.approx(3 * 96_600.0)
    supply = chain_power_w(short, sim._chain_flux(short))
    assert sim._burn_throttle(short, None) == pytest.approx(supply / (3 * 96_600.0))
    # the third block covers the third module
    full = _ion_ship(sim, "I-4", engines=3, reactor_blocks=3)
    assert sim._burn_throttle(full, None) == 1.0


def test_non_electric_families_demand_nothing():
    sim = _sim()
    sim.spawn_ship("N-1", "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships["N-1"]
    assert ship.engine.power_kw == 0.0
    # demand 0 -> theta = 1.0 without even reading the supply (3-T п.1)
    assert sim._burn_throttle(ship, None) == 1.0


# --- the Э2 fingerprint, apply_design, mutations, pickles ------------------------


def test_fingerprint_canonizes_the_reactor_hardware():
    fp0 = design_fingerprint(Genome(engine_name=ION))
    g1 = Genome(engine_name=ION, reactor_blocks=2)
    g2 = Genome(engine_name=ION, reactor_blocks=3)
    assert design_fingerprint(g1) != fp0
    assert design_fingerprint(g1) != design_fingerprint(g2)
    assert design_fingerprint(g1) == design_fingerprint(
        Genome(engine_name=ION, reactor_blocks=2)
    )
    # the dict publishes the hardware (additive telemetry)
    d = g1.as_dict()
    assert d["reactor_blocks"] == 2


def test_apply_design_clamps_to_whole_blocks_and_inherits():
    sim = _sim()
    ship = sim.ships["X-1"]
    g = sim.apply_design(ship, {"reactor_blocks": 3})
    assert g.reactor_blocks == 3
    g = sim.apply_design(ship, {"reactor_blocks": 8})
    assert g.reactor_blocks == REACTOR_BLOCKS_MAX  # the demonstrated band
    g = sim.apply_design(ship, {"reactor_blocks": 0.7})
    assert g.reactor_blocks == 0  # a block is DISCRETE: fractions are none
    g = sim.apply_design(ship, {"reactor_blocks": -2})
    assert g.reactor_blocks == 0
    g = sim.apply_design(ship, {"reactor_blocks": "garbage"})
    assert g.reactor_blocks == 0  # garbage keeps the parent's hardware
    # an omitted field keeps the PARENT's booked hardware
    ship.genome = sim.apply_design(ship, {"reactor_blocks": 2})
    g2 = sim.apply_design(ship, {"engine": ION})
    assert g2.reactor_blocks == 2


def test_mutate_never_touches_the_reactor_and_takes_no_extra_draws():
    # two parents IDENTICAL except the reactor count: the blind ladder must
    # produce the SAME mutation stream for both (no extra draws consumed --
    # the witness replay discipline) and the hardware rides unchanged.
    sim = _sim()
    ship = sim.ships["X-1"]
    plain = sim.apply_design(ship, {"panels_m2": 900.0})
    booked = sim.apply_design(ship, {"panels_m2": 900.0, "reactor_blocks": 2})

    def _mutate(parent: Genome, salt: str) -> Genome:
        rng = DeterministicRng(generator(stream_seed(sim.seed, salt)))
        return parent.mutate(rng, 9)

    c_plain = _mutate(plain, "genome:mut-a1")
    c_booked = _mutate(booked, "genome:mut-a1")
    assert c_booked.reactor_blocks == 2
    assert c_plain.reactor_blocks == 0
    # the mutation DRAWS were identical: every hardware/behaviour field agrees
    assert c_plain.engine_name == c_booked.engine_name
    assert c_plain.stages == c_booked.stages
    assert c_plain.dry_kg == c_booked.dry_kg
    assert c_plain.fuel_frac == c_booked.fuel_frac
    assert c_plain.hold_frac == c_booked.hold_frac
    assert c_plain.engines == c_booked.engines
    assert c_plain.traits == c_booked.traits


def test_pickle_round_trip_and_pre_3e_defaults():
    g = Genome(engine_name=ION, reactor_blocks=3, panels_m2=900.0)
    g2 = pickle.loads(pickle.dumps(g))
    assert g2.reactor_blocks == 3 and g2.is_component_designed
    # a pre-3-E genome (its __dict__ predates the field) reads the class
    # default 0 -- every old save loads honestly
    legacy = Genome.__new__(Genome)
    g3 = pickle.loads(pickle.dumps(legacy))
    assert g3.reactor_blocks == 0
    assert not g3.is_component_designed


# --- the end-to-end observable on the child --------------------------------------


_E2E = {
    "engine": ION, "stages": 2, "dry_kg": 300_000.0, "engines": 2,
    "stage_engines": [ION, NTP], "stage_fuel_frac": [0.85, 0.15],
    "panels_m2": 2000.0, "bus_kw": 700.0,
    # PHASE 3-E: the booked fission compliment of the honest NEP cruiser
    "reactor_blocks": 2,
}


def test_designed_child_books_its_reactor_end_to_end():
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    built = False
    for _ in range(400):
        ship.hold_kg = 2_000_000.0
        ship.fuel_kg = ship.fuel_cap_kg
        if sim.build_child(ship.id, design=dict(_E2E)):
            built = True
            break
    assert built, "the coherent reactor design must be buildable"
    child = sim.ships["X-1-c1"]
    assert child.genome.reactor_blocks == 2
    assert child.genome.panels_m2 == pytest.approx(2000.0)
    # at the BRIGHT home station the farm alone saturates the PMAD: the bus
    # rating (700 kW) routes the SUM, and the sources honestly exceed it
    flux = sim._chain_flux(child)
    mine = chain_power_w(child, flux)
    farm_reactor_w = 2000.0 * 0.32 * flux * child.panel_health + 200_000.0
    assert farm_reactor_w > 700_000.0  # the sources exceed the rating
    assert mine == pytest.approx(700_000.0)  # the bus ceiling cuts the SUM
    # at a DIM station the same craft paces at farm + reactor (no cap):
    # the fission share is CONSTANT -- the honest all-system factory
    dim = 34.3  # the eps-eri class station (W/m2)
    assert chain_power_w(child, dim) == pytest.approx(
        2000.0 * 0.32 * dim * child.panel_health + 200_000.0
    )


def test_reactor_design_is_one_experiment_and_a_repeat_is_not():
    sim = _sim()
    ship = sim.ships["X-1"]
    ship.state = "ORBITING"
    built = 0
    for _ in range(600):
        ship.hold_kg = 2_000_000.0
        ship.fuel_kg = ship.fuel_cap_kg
        if sim.build_child(ship.id, design=dict(_E2E)):
            built += 1
            if built >= 2:
                break
    assert built >= 2
    # Э2 with the reactor hardware: the FIRST build proved the configuration,
    # the repeat is a production run -- the ledger counts it exactly once.
    assert sim.tech_experiments == 1
