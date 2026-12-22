"""B-4 / TZ-CORE-1-VARIANT-B §10 pins (cycle 7, night 37/38): the
PER-STAGE ENERGY.

The R2 architecture keeps the 10-4 components on the hull -- the bus
stage IS the ship's bus, and `chain_power_w` feeds every attached stage
exactly as before. This slice gives the NON-BUS stages their OWN local
sources (`StageEnergy`: a panel wing / fission blocks / a local PMAD
section), and the theta path supplements the ship-bus supply with the
FIRING stage's locals for ITS OWN theta only:

- the ship bus feeds every attached stage (one bus, one V-8b/V-13
  window book -- chain_power_w is UNTOUCHED);
- a stage's local sources NEVER feed another stage (no routing without
  the explicit cross_feed hardware, §4);
- the local wing pays its mass into the stage's own dry share (the same
  source tables the ship-level assembly pays);
- zero records (every uniform ship, every pre-B-4 designed stack, every
  pre-slice pickle) add EXACTLY 0.0 W -- IEEE x + 0.0 = x keeps every
  legacy theta bit-identical (the anchors are uniform fleets).
"""

import pytest

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import (
    STAGE_ENERGY_NONE,
    StageEnergy,
    stage_structures,
    structs_dry_kg,
)

SEED = 20261238
ION = "electric-ion"
NTP = "nuclear-thermal"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _power_genome(power) -> Genome:
    return Genome(
        engine_name=ION,
        stages=2,
        dry_kg=400_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=(ION, NTP),
        stage_fuel_frac=(0.25, 0.75),
        stage_power=tuple(power),
        traits=dict(TRAITS),
    )


def _spawn(sim: SimState, ship_id: str, genome: Genome):
    sim.spawn_ship(
        ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome
    )
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


# ---------------- §10 п.1: the record ------------------------------------------


def test_the_record_defaults_and_the_sentinel() -> None:
    """StageEnergy defaults to all zeros (has_source False); the module
    sentinel is the immutable pre-slice default every old pickle reads;
    a None record resolves to the sentinel through the 3-R accessor."""
    e = StageEnergy()
    assert (e.panels_m2, e.reactor_blocks, e.bus_kw) == (0.0, 0, 0.0)
    assert e.has_source is False
    assert STAGE_ENERGY_NONE == StageEnergy()
    assert StageEnergy(panels_m2=300.0).has_source is True
    assert StageEnergy(reactor_blocks=1).has_source is True
    assert StageEnergy(bus_kw=10.0).has_source is False  # a bus alone is not a source


def test_the_genome_field_defaults_empty_and_publishes_when_declared() -> None:
    """Empty tuples = the uniform legacy (as_dict gains NO key); a declared
    stack publishes its records; the fingerprint rotates on the hardware
    (a stage with its own wing is a different proven configuration)."""
    from vnp_sim.universe.genome import design_fingerprint

    plain = _power_genome(())
    assert plain.stage_power == ()
    assert "stage_power" not in plain.as_dict()
    wired = _power_genome(((300.0, 0, 0.0), (0.0, 0, 0.0)))
    d = wired.as_dict()
    assert d["stage_power"] == [[300.0, 0, 0.0], [0.0, 0, 0.0]]
    assert design_fingerprint(plain) != design_fingerprint(wired)


def test_the_local_hardware_pays_mass_into_the_stage_share() -> None:
    """The wing/blocks/local-bus mass rides the STAGE's own weight (the
    same source tables the ship-level assembly pays); the bus stage
    books NOTHING local (the ship's own fields ARE its record -- R2);
    the dry-mass invariant still closes exactly."""
    from vnp_sim.engineering.probe import (
        BUS_KG_PER_KW,
        SOLAR_KG_PER_M2,
    )
    from vnp_sim.universe.genome import REACTOR_BLOCK_KG

    plain = stage_structures(_power_genome(()))
    wired = stage_structures(_power_genome(((300.0, 1, 50.0), (0.0, 0, 0.0))))
    # the stage gained exactly the hardware mass (the stage_power is
    # designed BEFORE the bus remainder settles -- the weight the bus
    # shares out shrank by the same amount)
    delta = wired[0].dry_kg - plain[0].dry_kg
    expect = 300.0 * SOLAR_KG_PER_M2 + 1 * REACTOR_BLOCK_KG + 50.0 * BUS_KG_PER_KW
    assert delta == pytest.approx(expect, rel=1e-12)
    assert structs_dry_kg(wired) == pytest.approx(400_000.0, abs=1e-6)
    # the record itself rides the struct (theta reads it)
    assert wired[0].stage_energy() == StageEnergy(300.0, 1, 50.0)
    assert wired[1].stage_energy() == STAGE_ENERGY_NONE  # the bus books nothing
    # and the plain stack reads the sentinel on every stage
    assert all(st.stage_energy() == STAGE_ENERGY_NONE for st in plain)


# ---------------- §10 п.3/п.4: the theta supplement -----------------------------


def test_the_local_supply_reads_only_the_firing_stages() -> None:
    """stage=None sums the locals of the whole FIRING set; stage=j reads
    only stage j's record; the local PMAD caps the local feed; zero
    records add EXACTLY 0.0 W on every path."""
    sim = _sim()
    wired = _spawn(
        sim, "S-W", _power_genome(((300.0, 1, 50.0), (0.0, 0, 0.0)))
    )
    flux = 1361.0
    from vnp_sim.engineering.production import ARRAY_ETA
    from vnp_sim.universe.sim import _reactor_block_kw_w

    local_wing = 300.0 * ARRAY_ETA * flux * wired.panel_health
    local_blocks = 1 * _reactor_block_kw_w()
    uncapped = local_wing + local_blocks
    # the 50 kW local PMAD section caps the whole local feed
    expect_stage0 = min(uncapped, 50_000.0)
    assert wired.stage_local_supply_w(0, flux) == pytest.approx(expect_stage0)
    assert wired.stage_local_supply_w(1, flux) == pytest.approx(0.0)  # the bus
    whole = wired.stage_local_supply_w(None, flux)
    assert whole == pytest.approx(expect_stage0)

    plain = _spawn(sim, "S-P", _power_genome(()))
    assert plain.stage_local_supply_w(0, flux) == 0.0
    assert plain.stage_local_supply_w(None, flux) == 0.0

    uniform = sim.ships.get("S-U") or _spawn(sim, "S-U", Genome.seed_genome())
    assert uniform.stage_local_supply_w(None, flux) == 0.0


def test_an_isolated_dark_stage_is_refused_without_its_own_source() -> None:
    """THE B-4 acceptance pin (TZ §5.4): an ISOLATED stage without its
    own source throttles to theta=0 in the dark. A single-stage electric
    craft whose ship farm is dead (dark flux = 0, no booked ship
    reactor) refuses the burn (`insufficient_power`); the SAME craft
    whose one stage carries its own fission blocks flies them."""
    sim = _sim()
    # uniform single-stage ion craft (the ship farm is the only source)
    genome_u = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.5, hold_frac=1.0, engines=2, traits=dict(TRAITS),
    )
    dark = _spawn(sim, "S-D", genome_u)
    theta_dark = sim._burn_throttle(dark, None)
    assert theta_dark == 1.0 or theta_dark == 0.0  # sanity: no flux set yet
    # force the DARK station: the craft at a 0-flux point with no ship
    # reactor -- the ship bus delivers nothing, no locals exist
    assert dark.stage_local_supply_w(None, 0.0) == 0.0
    from vnp_sim.engineering.production import chain_power_w

    assert chain_power_w(dark, 0.0) == 0.0
    theta0 = sim._burn_throttle_at(dark, None, 0.0)
    assert theta0 == 0.0  # the isolated no-source stage is refused

    # the same craft with a fission block ON ITS ONE (bus) stage cannot
    # book it locally (the ship's own reactor_blocks field IS the bus
    # stage's record -- R2): the honest route is the ship-level field.
    genome_r = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.5, hold_frac=1.0, engines=2, reactor_blocks=1,
        traits=dict(TRAITS),
    )
    lit = _spawn(sim, "S-L", genome_r)
    assert chain_power_w(lit, 0.0) > 0.0  # the book fission feeds the ship bus
    # ONE fresh block (100 kW) against the two-module ion cluster's
    # demand (2 x 96.6 kW) is the honest PARTIAL throttle -- the same
    # arithmetic, never a hand-wave to 1.0:
    demand_lit = lit.electric_burn_demand_w(None)
    theta_lit = sim._burn_throttle_at(lit, None, 0.0)
    assert theta_lit == pytest.approx(100_000.0 / demand_lit)
    # and a craft that BOOKS enough blocks to cover its cluster reads 1.0
    genome_r2 = Genome(
        engine_name=ION, stages=1, dry_kg=260_000.0, rover_count=2,
        fuel_frac=1.5, hold_frac=1.0, engines=2, reactor_blocks=2,
        traits=dict(TRAITS),
    )
    covered = _spawn(sim, "S-L2", genome_r2)
    assert sim._burn_throttle_at(covered, None, 0.0) == 1.0

    # and a DESIGNED two-stage craft: the ion cruise stage carries its
    # own blocks -> its OWN theta survives the dark; the NTP bus never
    # demanded power anyway (power_kw = 0).
    genome_d = _power_genome(((0.0, 1, 0.0), (0.0, 0, 0.0)))
    designed = _spawn(sim, "S-X", genome_d)
    assert designed.stage_local_supply_w(0, 0.0) == pytest.approx(
        100_000.0
    )  # one fresh SP-100 block, dark flux, no local PMAD cap
    assert designed.stage_local_supply_w(1, 0.0) == 0.0


def test_the_theta_arithmetic_stays_the_one_function() -> None:
    """The supplement feeds the SAME burn_throttle_factor: pass-1.0 /
    refusal-0.0 / partial-supply/demand -- no new theta math anywhere."""
    sim = _sim()
    wired = _spawn(
        sim, "S-W", _power_genome(((300.0, 1, 50.0), (0.0, 0, 0.0)))
    )
    # at a bright station the locals + the ship bus cover the demand: 1.0
    demand = wired.electric_burn_demand_w(0)
    assert demand > 0.0  # the ion stage demands power
    from vnp_sim.engineering.production import chain_power_w

    supply_bright = chain_power_w(wired, 1361.0) + wired.stage_local_supply_w(
        0, 1361.0
    )
    theta = wired.burn_throttle_factor(0, supply_bright)
    assert 0.0 < theta <= 1.0
    # and the zero-supply live-demand case is still the kept refusal
    assert wired.burn_throttle_factor(0, 0.0) == 0.0


# ---------------- §10 п.2: the design channel -----------------------------------


def test_apply_design_clamps_and_forces_the_bus_record() -> None:
    """The design may declare per-stage records; every field clamps with
    the ship-level bounds; the BUS record is FORCED to zeros (the ship's
    own fields are it -- a nonzero bus record would double-book); a
    uniform outcome clamps to (); omission inherits resized."""
    sim = _sim()
    parent = _spawn(sim, "S-1", _power_genome(((300.0, 0, 0.0), (0.0, 0, 0.0))))
    design = {
        "engine": ION,
        "stages": 2,
        "stage_engines": [ION, NTP],
        "stage_fuel_frac": [0.25, 0.75],
        # a too-small wing clamps up to the band; the BUS record (last)
        # is forced to zeros whatever the design says
        "stage_power": [[10.0, 99, 3.0], [500.0, 2, 400.0]],
    }
    out = sim.apply_design(parent, design)
    from vnp_sim.universe.genome import (
        PANELS_M2_MIN,
        REACTOR_BLOCKS_MAX,
    )

    rec0 = out.stage_power[0]
    assert rec0[0] == PANELS_M2_MIN  # below the band: the smallest real wing
    assert rec0[1] == REACTOR_BLOCKS_MAX  # clamped
    assert out.stage_power[-1] == (0.0, 0, 0.0)  # the bus record forced

    # omission inherits the parent's (resized); a uniform outcome -> ()
    out2 = sim.apply_design(
        parent,
        {k: v for k, v in design.items() if k != "stage_power"},
    )
    assert list(out2.stage_power[0]) == [300.0, 0, 0.0]
    plain_parent = sim.spawn_ship("S-2", "eps-eri", "eps-eri-p1", is_bot=False)
    out3 = sim.apply_design(
        plain_parent, {"engine": NTP, "stages": 3, "stage_power": [[100.0, 1, 20.0]]}
    )
    assert out3.stage_power == ()


def test_mutate_resizes_only_and_never_invents() -> None:
    """The blind ladder never invents hardware (Э9): the records only
    RESIZE with the stack (zero records pad the new stages; the tail
    cuts); a parent without records never grows any."""
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng

    genome = _power_genome(((300.0, 1, 50.0), (0.0, 0, 0.0)))
    for attempt in range(16):
        rng = DeterministicRng(
            generator(stream_seed(SEED, f"b4-mut-a{attempt}"))
        )
        child = genome.mutate(rng, 2)
        recs = child.stage_power
        if recs:
            assert len(recs) == child.stages
            assert recs[0][0] == 300.0 and recs[0][1] == 1  # the parent's record rides
        # the records-less parent never grows any
        child_u = Genome.seed_genome().mutate(rng, 2)
        assert child_u.stage_power == ()


def test_pre_slice_pickles_read_the_lazy_defaults() -> None:
    """3-R: a pickled struct WITHOUT the energy field reads the sentinel
    through the accessor (no migration, no invented hardware), and the
    observation publishes no new keys for it."""
    import pickle

    sim = _sim()
    ship = _spawn(sim, "S-P", _power_genome(()))
    st = ship.stage_structs[0]
    assert "energy" in st.__dict__  # the constructor wrote None
    st.__dict__.pop("energy", None)  # simulate the pre-B-4 pickle shape
    restored = pickle.loads(pickle.dumps(ship))
    st_r = restored.stage_structs[0]
    assert "energy" not in st_r.__dict__
    assert st_r.stage_energy() == STAGE_ENERGY_NONE  # the lazy default
    assert restored.stage_local_supply_w(0, 1361.0) == 0.0


def test_the_observation_publishes_the_local_sources() -> None:
    """stage_books carry the record ONLY when a source exists (has_source
    gate): a no-source stage gains NO new keys -- the uniform block and
    the plain designed stack stay byte-shaped."""
    sim = _sim()
    wired = _spawn(
        sim, "S-W", _power_genome(((300.0, 1, 50.0), (0.0, 0, 0.0)))
    )
    books = sim._bot_observation(wired)["ship"]["stage_books"]
    assert books[0]["has_source"] is True
    assert books[0]["local_panels_m2"] == 300.0
    assert books[0]["local_reactor_blocks"] == 1
    assert books[0]["power_local_kw"] == 50.0
    assert "has_source" not in books[1]  # the bus books nothing local
    plain = _spawn(sim, "S-P2", _power_genome(()))
    books_p = sim._bot_observation(plain)["ship"]["stage_books"]
    assert all("has_source" not in b for b in books_p)
    sim.spawn_ship("S-2", "eps-eri", "eps-eri-p1", is_bot=False)
    uniform = sim.ships["S-2"]
    assert "stage_books" not in sim._bot_observation(uniform)["ship"]


def test_the_ship_bus_still_feeds_every_attached_stage() -> None:
    """chain_power_w is UNTOUCHED (one bus, one window book): the ship's
    farm feeds the WHOLE craft exactly as before; the supplement only
    ADDS the firing stage's own sources to ITS theta -- the honest
    direction (never a subtraction, never a routing)."""
    sim = _sim()
    wired = _spawn(
        sim, "S-W", _power_genome(((300.0, 1, 50.0), (0.0, 0, 0.0)))
    )
    from vnp_sim.engineering.production import chain_power_w

    ship_bus = chain_power_w(wired, 1361.0)
    theta_supply = ship_bus + wired.stage_local_supply_w(0, 1361.0)
    # the stage's locals never REDUCE the ship bus (pure addition)
    assert theta_supply >= ship_bus
    # the demand of the OTHER stage never eats the locals of stage 0:
    # (the NTP bus demands 0 W -- power_kw = 0 -- its theta is 1.0)
    assert wired.electric_burn_demand_w(1) == 0.0
    assert sim._burn_throttle_at(wired, 1, 0.0) == 1.0
