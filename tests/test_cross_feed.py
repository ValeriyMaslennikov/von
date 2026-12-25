"""B-7 / TZ-CORE-1-VARIANT-B §4 + §11 pins (night 38, cycle 8): the
EXPLICIT cross_feed hardware and the pump_stage verb.

The doctrine this slice pins: the manifold is EXPLICIT EQUIPMENT. A stack
without the p-crossfeed component has no plumbing between its stage tanks
(the §4 wording -- the whole reason B-2 could honestly strand a rich
auxiliary over a poor bus), and the only channel that may bolt it on is
apply_design (the Э9 blind ladder never invents hardware: mutate and
clamp_to_tech do not touch the flag at all). The iron is priced from the
TWO flown Shuttle-ET anchors -- the 17-inch LOX feedline carried
75 800 kg/min (design flux J = 8630 kg/m2/s) and ran ~70 ft against the
8.4 m LOX tank (L = 2.54 tank diameters) -- with the SAME hoop-stress
wall formula, the tank_material yield and the TANK_FEED_FACTOR margin the
tanks themselves use; the pump rides the bus stage at the PMAD specific
mass precedent (bus_kw x BUS_KG_PER_KW, no new constants).

The verb is the THIRD chain customer (V-8b/V-13): bottom->up only, along
ADJACENT attached stages (a carried stage breaks the coaxial span -- no
teleportation through it), the moved substance must match slot-to-slot
(checked BEFORE any book moves), the pace is the ONE bus window
(chain_budget_kg at the receiver slot's ullage energy E_kg =
p_recv/(rho*eta_pump), eta_pump = 0.5), and 2% of every pass goes
overboard into the leaked_kg book (the donor slot debited 1.02*moved,
the receiver credited moved -- mass conserved across the books, the O/F
split of a chemical pair never touched: slot 2 moves ONLY oxidizer).

Uniform byte-identity: cross_feed defaults False, as_dict / the bot
observation publish the key ONLY when True, seed_genome stays False,
pre-slice pickles read the class default (3-R, no migration), and a
uniform/single-family design proposal is REFUSED design_invalid (no
structures -- no manifold). Every expected mass below is computed from
the roster/REAGENTS/FOS numbers DIRECTLY, never from the kernel's own
helper -- an independent check, not a tautology.
"""

import math
import pickle
from dataclasses import replace

import pytest

from vnp_sim.ai.protocol import ACTION_TYPES, build_observation
from vnp_sim.engineering.components import (
    FOS_STRUCTURAL,
    REAGENTS,
    TANK_FEED_FACTOR,
)
from vnp_sim.engineering.materials import material
from vnp_sim.engineering.probe import BUS_KG_PER_KW
from vnp_sim.engineering.production import chain_budget_kg
from vnp_sim.universe.genome import Genome, design_fingerprint
from vnp_sim.universe.propulsion import ENGINES
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import stage_structures, structs_dry_kg

SEED = 2026123807
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

# The slice's TWO Shuttle-ET anchors, restated as literals here so the
# pins below are an INDEPENDENT arithmetic check of whatever the kernel
# publishes in components.py (§11 п.1-2: J = 75800/60 / (pi/4*0.4318^2)
# ~= 8630 kg/m2/s; L = 21.336/8.4 = 2.54 tank diameters).
_ET_FLUX_KG_M2_S = 8630.0
_ET_LINE_PER_TANK_D = 2.54
_ETA_PUMP = 0.5  # §11 п.5: conservative centrifugal cryo-pump efficiency


def _sim(seed: int = SEED) -> SimState:
    return SimState.create(seed=seed)


def _genome(
    fams: tuple[str, ...],
    fracs: tuple[float, ...],
    *,
    kinds: tuple[str, ...] = (),
    cross_feed: bool = False,
    dry: float = 260_000.0,
    fuel_frac: float = 2.0,
    engines: int = 2,
    bus_kw: float = 0.0,
) -> Genome:
    """A designed stack; cross_feed rides only when True (the field's own
    False default IS the uniform legacy -- constructing without the kwarg
    keeps the pre-slice byte shape)."""
    kw = dict(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=dry,
        rover_count=2,
        fuel_frac=fuel_frac,
        hold_frac=1.7,
        engines=engines,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(fracs),
        traits=dict(TRAITS),
    )
    if kinds:
        kw["stage_tank_kinds"] = tuple(kinds)
    if bus_kw:
        kw["bus_kw"] = bus_kw
    if cross_feed:
        kw["cross_feed"] = True
    return Genome(**kw)


def _spawn(sim: SimState, ship_id: str, genome: Genome):
    """Direct kinded spawn (the test_substance_v4/test_stage_power idiom:
    the birth channel refuses kinded children from a storable parent)."""
    sim.spawn_ship(
        ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome
    )
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


def _xfeed(
    sim: SimState,
    ship_id: str,
    fams: tuple[str, ...] = (ION, NTP),
    fracs: tuple[float, ...] = (0.25, 0.75),
    *,
    kinds: tuple[str, ...] = (),
    bus_kw: float = 0.0,
):
    """A designed stack WITH the manifold hardware, orbiting, tanks dry."""
    return _spawn(
        sim,
        ship_id,
        _genome(fams, fracs, kinds=kinds, cross_feed=True, bus_kw=bus_kw),
    )


def _books(ship):
    """The full tank book snapshot (both slots of every stage + the pool
    and the vent counter) a 'nothing moved' pin compares BIT-EXACTLY."""
    return (
        tuple(
            (st.propellant_kg, st.propellant_2_kg)
            for st in ship.stage_structs
        ),
        ship.fuel_kg,
        ship.leaked_kg,
    )


def _expected_segments(genome: Genome, structs) -> list[float]:
    """§11 п.1-2 from the roster/REAGENTS/FOS numbers directly -- the
    INDEPENDENT mirror of the one-source helper (never imported here).

    Segment j (donor stage j, the line feeding the tank it serves):
    mdot_j = thrust_n(fam_j)*n_eng_j/ue_ms(fam_j) from the ONE roster;
    D_j = sqrt(4*mdot_j/(pi*J)) at the ET design flux; thin-wall PIPE
    hoop (the §11 п.2 amendment, pinned BEFORE the kernel: a pipe's
    sigma = p*r/t is twice the sphere's) t_j = p_j*r_j/(sigma/FOS) at
    the DONOR reagent's storage pressure and the tank_material yield;
    L_j = 2.54 * the donor tank's spherical diameter (V = cap_j/rho_j);
    mass = pi*D*t*L*rho_metal, margined by the tanks' own
    TANK_FEED_FACTOR.
    """
    mat = material(genome.tank_material)
    sig_allow_pa = mat.yield_mpa * 1e6 / FOS_STRUCTURAL
    segs = []
    for j in range(len(structs) - 1):
        st = structs[j]
        eng = ENGINES[st.family]
        mdot = eng.thrust_n * st.engines_n / eng.exhaust_velocity_ms
        d_line = math.sqrt(4.0 * mdot / (math.pi * _ET_FLUX_KG_M2_S))
        reg = REAGENTS[st.propellant_kind or "storable"]
        v_tank = st.propellant_cap_kg / reg.density_kg_m3
        d_tank = 2.0 * (3.0 * v_tank / (4.0 * math.pi)) ** (1.0 / 3.0)
        t_wall = reg.storage_pressure_mpa * 1e6 * (d_line / 2.0) / (
            sig_allow_pa
        )
        segs.append(
            math.pi
            * d_line
            * t_wall
            * (_ET_LINE_PER_TANK_D * d_tank)
            * mat.density_kg_m3
            * TANK_FEED_FACTOR
        )
    return segs


# --- §11 п.1: the genome field (design channel only) --------------------------


def test_the_flag_is_design_channel_only_and_off_the_wire() -> None:
    """False is the 3-R class default every legacy genome reads; as_dict
    publishes the key ONLY when True (the witness pins event payloads
    byte-for-byte); the fingerprint ROTATES on the hardware -- a stack
    with a manifold is a different proven configuration."""
    uniform = Genome.seed_genome()
    assert uniform.cross_feed is False
    assert "cross_feed" not in uniform.as_dict()
    plain = _genome((ION, NTP), (0.25, 0.75))
    assert plain.cross_feed is False
    assert "cross_feed" not in plain.as_dict()
    wired = _genome((ION, NTP), (0.25, 0.75), cross_feed=True)
    d = wired.as_dict()
    assert d["cross_feed"] is True
    # ...and the same design with the flag canonizes to the same print.
    assert design_fingerprint(plain) != design_fingerprint(wired)
    assert design_fingerprint(wired) == design_fingerprint(
        _genome((ION, NTP), (0.25, 0.75), cross_feed=True)
    )


def test_the_ladder_the_clamp_and_old_pickles_never_touch_the_flag() -> None:
    """Э9: the blind ladder neither invents nor removes the iron (children
    inherit the flag verbatim, a uniform parent never grows it); the tech
    clamp re-validates families only; a pre-slice pickle reads the class
    default False -- no migration, no invented hardware."""
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng

    wired = _genome((ION, NTP), (0.25, 0.75), cross_feed=True)
    for attempt in range(16):
        rng = DeterministicRng(
            generator(stream_seed(SEED, f"b7-mut-a{attempt}"))
        )
        assert wired.mutate(rng, 2).cross_feed is True
        assert Genome.seed_genome().mutate(rng, 2).cross_feed is False
    # the clamp never touches it either way (families re-validate; the
    # design-channel fields ride untouched)
    assert wired.clamp_to_tech(0).cross_feed is True
    assert Genome.seed_genome().clamp_to_tech(0).cross_feed is False

    # 3-R: the frozen-genome strip (object.__delattr__, the B-4/B-5 save
    # idiom) + a real pickle round trip reads the class default.
    sim = _sim()
    ship = _spawn(sim, "S-K", wired)
    object.__delattr__(ship.genome, "cross_feed")
    restored = pickle.loads(pickle.dumps(ship))
    assert restored.genome.cross_feed is False
    assert "cross_feed" not in restored.genome.as_dict()


# --- §11 п.1-п.4: the iron, one helper, the stage weights ---------------------


def test_the_crossfeed_iron_rides_the_stage_weights_before_the_remainder():
    """Segments charge the DONOR stage's own weight, the pump the BUS
    stage's -- BEFORE the remainder R settles (the B-4 stage_power
    mechanism verbatim), so the dry decomposition still closes exactly
    and the bus hands back exactly the segments' mass through the R
    reallocation; the two published ET anchors are the numbers the
    formula actually uses (the pump's own mass is the component pin's
    business -- the remainder absorbs it here)."""
    from vnp_sim.engineering import components as comp_mod

    # the two registered anchors live in components.py with the citation
    assert (
        getattr(comp_mod, "CROSSFEED_DESIGN_FLUX_KG_M2_S", None)
        == _ET_FLUX_KG_M2_S
    )
    assert (
        getattr(comp_mod, "CROSSFEED_LINE_TANK_D", None)
        == _ET_LINE_PER_TANK_D
    )

    plain_g = _genome(
        (ION, NTP, NTP), (0.25, 0.35, 0.40),
        kinds=("xenon", "LH2", "storable"), dry=400_000.0, bus_kw=120.0,
    )
    plain = stage_structures(plain_g)
    wired = stage_structures(replace(plain_g, cross_feed=True))
    segs = _expected_segments(plain_g, plain)
    # the xenon cruise donor's line is hair-thin (µN-class flow), the
    # LH2 NTP donor's is the Shuttle-ET scale -- both pinned exactly (the
    # abs band rides the float quantization of a charge summed onto a
    # ~1e5 kg stage weight, never a formula slack)
    for j in range(2):
        assert wired[j].dry_kg - plain[j].dry_kg == pytest.approx(
            segs[j], rel=1e-9, abs=1e-9
        )
    # the pump rides the BUS stage's own weight (R2: the hull IS the bus
    # stage), and the charge landed BEFORE the remainder settled: the
    # R reallocation gives the bus back exactly the segments' mass
    assert wired[2].dry_kg - plain[2].dry_kg == pytest.approx(
        -(segs[0] + segs[1]), rel=1e-9, abs=1e-9
    )
    # the charge landed BEFORE the remainder: both decompositions still
    # close on dry exactly (R >= 0 held -- no proportional fallback)
    assert structs_dry_kg(wired) == pytest.approx(400_000.0, abs=1e-6)
    assert structs_dry_kg(plain) == pytest.approx(400_000.0, abs=1e-6)
    assert segs[1] > segs[0]  # sanity: the NTP line dwarfs the ion line


def test_the_component_prints_only_on_a_designed_crossfeed_genome() -> None:
    """p-crossfeed (kind="machine") prints in probe.py ONLY on a designed
    genome with the flag; its mass is the SAME total the stage weights
    charged (the one-source helper); no flag / no stage design prints
    nothing at all."""
    import inspect

    from vnp_sim.engineering.probe import build_vn_probe

    plain_g = _genome(
        (ION, NTP, NTP), (0.25, 0.35, 0.40),
        kinds=("xenon", "LH2", "storable"), dry=400_000.0, bus_kw=120.0,
    )
    total = sum(
        _expected_segments(plain_g, stage_structures(plain_g))
    ) + plain_g.bus_kw * BUS_KG_PER_KW

    params = inspect.signature(build_vn_probe).parameters

    def _build(g: Genome, flag: bool):
        kw = dict(
            dry_kg=g.dry_kg,
            engine_name=g.engine_name,
            rover_count=g.rover_count,
            propellant_kg=g.fuel_cap_kg,
            stages=g.stages,
            engines=g.engines,
            stage_engines=g.stage_engines,
            stage_fuel_frac=g.stage_fuel_frac,
            panels_m2=g.panels_m2,
            bus_kw=g.bus_kw,
            tank_material=g.tank_material,
        )
        if "stage_tank_kinds" in params:
            kw["stage_tank_kinds"] = g.stage_tank_kinds
        if "genome" in params:
            kw["genome"] = g
        if "cross_feed" in params:
            kw["cross_feed"] = flag
        elif flag:
            pytest.fail(
                "build_vn_probe has no cross_feed parameter: the "
                "p-crossfeed print seam (§11 п.4) is not wired"
            )
        return build_vn_probe(**kw).components

    comps = _build(replace(plain_g, cross_feed=True), True)
    cross = [c for c in comps if c.cid == "p-crossfeed"]
    assert cross and cross[0].kind == "machine"
    assert cross[0].mass_kg == pytest.approx(total, rel=1e-9)
    # no flag -> no component (the designed-False build)
    assert not [c for c in _build(plain_g, False) if c.cid == "p-crossfeed"]
    # the ONLY-designed gate: a uniform genome with the flag prints none
    assert not [
        c for c in _build(Genome.seed_genome(), True)
        if c.cid == "p-crossfeed"
    ]


# --- §11 п.4: the design channel and the birth gate --------------------------


def test_apply_design_accepts_the_flag_and_passes_it_through_omission() -> None:
    """The design channel validates the field as bool and accepts True on
    a designed stack; an explicit False un-mounts it; an omitted field
    INHERITS the parent's flag (the component discipline every other
    design field follows)."""
    sim = _sim()
    parent = _spawn(sim, "S-1", _genome((ION, NTP), (0.25, 0.75)))
    design = {
        "engine": ION,
        "stages": 2,
        "stage_engines": [ION, NTP],
        "stage_fuel_frac": [0.25, 0.75],
        "cross_feed": True,
    }
    assert sim.apply_design(parent, design).cross_feed is True
    assert sim.apply_design(
        parent, {**design, "cross_feed": False}
    ).cross_feed is False
    omitted = {k: v for k, v in design.items() if k != "cross_feed"}
    assert sim.apply_design(parent, omitted).cross_feed is False
    hw = _xfeed(sim, "S-2")
    assert sim.apply_design(hw, {"engine": ION}).cross_feed is True


def test_the_birth_channel_gates_the_flag_to_designed_stacks(
    designed_child,
) -> None:
    """True on a uniform/single-family outcome is design_invalid (no
    structures -- no manifold), a non-bool is rejected the same way, and
    the reference blueprint DOES build the flagged child: the flag rides
    the mutation verbatim (Э9) and the child's OWN structs carry the
    iron's charge (the donor stage gained its line, the dry closes)."""
    sim = _sim()
    sim.spawn_ship("P-1", "sol", "sol-p1", is_bot=False)
    parent = sim.ships["P-1"]
    parent.state = "ORBITING"
    parent.hold_kg = 2_000_000.0
    parent.set_tanks(parent.fuel_cap_kg)
    # the uniform proposal: refused, no child appears
    assert sim.build_child(
        "P-1", design={"engine": NTP, "stages": 3, "cross_feed": True}
    ) is False
    assert parent.last_result.startswith("design_invalid")
    assert sim.ships.get("P-1-c1") is None
    # the non-bool: the same design_invalid on the otherwise-legal
    # designed blueprint (the bool validation, §11 п.4)
    assert sim.build_child(
        "P-1",
        design={
            "engine": ION, "stages": 2, "engines": 2,
            "stage_engines": [ION, NTP], "stage_fuel_frac": [0.25, 0.75],
            # B-1 (canon 21.4, 2026-12-49): the deliberate legacy declaration
            # -- lets the bool-validation refusal under test fire as pinned
            "stage_tank_kinds": ["storable", "storable"],
            "cross_feed": "yes",
        },
    ) is False
    assert parent.last_result.startswith("design_invalid")
    # ...and the honest channel builds the hardware child (the conftest
    # feed-and-retry birth idiom; the mutations never drop the flag)
    child = designed_child(sim, "P-1", cross_feed=True, bus_kw=120.0)
    assert child.genome.cross_feed is True
    # the child's OWN structs carry the charge: the donor stage gained
    # its line's mass and the decomposition still closes on dry
    plain = stage_structures(replace(child.genome, cross_feed=False))
    segs = _expected_segments(child.genome, plain)
    assert child.stage_structs[0].dry_kg - plain[0].dry_kg == (
        pytest.approx(segs[0], rel=1e-9, abs=1e-9)
    )
    assert structs_dry_kg(child.stage_structs) == pytest.approx(
        child.genome.dry_kg, abs=1e-6
    )


# --- §11 п.9: the verb's geometry and hardware gates -------------------------


def test_the_verb_refuses_without_hardware_or_a_legal_span() -> None:
    """no_cross_feed fires BEFORE the stage geometry (even a garbage span
    reads no hardware, uniform stacks included); the state gate follows
    the chain-customer family (a TRANSIT craft pumps nothing); bad_stage
    (not-int / out-of-range / from==to) and wrong_direction (to < from)
    pin the matrix order."""
    sim = _sim()
    plain = _spawn(sim, "S-P", _genome((ION, NTP), (0.25, 0.75)))
    assert sim.pump_stage("S-P", from_stage=99, to_stage=-3) is False
    assert plain.last_result == "no_cross_feed"
    sim.spawn_ship("S-U", "eps-eri", "eps-eri-p1", is_bot=False)
    uniform = sim.ships["S-U"]
    uniform.state = "ORBITING"
    uniform.set_tanks(0.0)
    assert sim.pump_stage("S-U", from_stage=0, to_stage=1) is False
    assert uniform.last_result == "no_cross_feed"

    hw = _xfeed(sim, "S-X")
    hw.state = "TRANSIT"
    assert sim.pump_stage("S-X", from_stage=0, to_stage=1) is False
    assert hw.last_result == "not_in_orbit"
    hw.state = "ORBITING"
    for frm, to in ((0, 0), ("0", 1), (0, "1"), (-1, 1), (0, 99), (None, 1)):
        assert sim.pump_stage("S-X", from_stage=frm, to_stage=to) is False
        assert hw.last_result == "bad_stage", (frm, to)
    assert sim.pump_stage("S-X", from_stage=1, to_stage=0) is False
    assert hw.last_result == "wrong_direction"


def test_a_carried_stage_breaks_the_coaxial_span() -> None:
    """B-12 (§16.2, night 41): the DONOR may be carried (the umbilical --
    the demounted stage rides aboard and one feed line reaches the severed
    joint), while the RECEIVER and every INTERIOR stage of (j..k] must be
    attached (a passive tank takes no fill, no teleportation through
    passive mass). The carried stage BELOW or AT the donor end no longer
    breaks the run; a carried stage strictly INSIDE still does."""
    sim = _sim()
    fams = (ION, NTP, NTP)
    fracs = (0.2, 0.3, 0.5)
    ship = _xfeed(sim, "S-C", fams, fracs)
    ship.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 50_000.0))
    assert sim.detach_stage("S-C") is True
    assert ship.stage_structs[0].state == "carried"
    # §16.2 row 1: donor carried, interiors + receiver attached -> the
    # umbilical path is LEGAL; the books move and the event gains the
    # additive from_carried key (absent on every legacy path).
    assert sim.pump_stage(
        "S-C", from_stage=0, to_stage=2, kg=10_000.0
    ) is True
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        50_000.0 - 10_200.0
    )
    assert ship.stage_structs[2].propellant_kg == pytest.approx(60_000.0)
    assert ship.stage_structs[1].propellant_kg == pytest.approx(50_000.0)
    (ev,) = [
        e for e in sim.drain_events() if e["event"] == "STAGE_PUMPED"
    ]
    assert ev["from_carried"] is True
    # the span [1, 2] above the carried stage is still coaxial and pumps
    # (no from_carried key: the key tracks the DONOR's state). A FRESH
    # scene: the umbilical pump above already spent THIS decision window
    # (one pump per period -- the §11.4 p.3 discipline), so the coaxial
    # half gets its own window.
    ship1b = _xfeed(sim, "S-C2", fams, fracs)
    ship1b.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 50_000.0))
    assert sim.detach_stage("S-C2") is True
    assert sim.pump_stage(
        "S-C2", from_stage=1, to_stage=2, kg=1_000.0
    ) is True
    assert ship1b.stage_structs[1].propellant_kg == pytest.approx(48_980.0)
    (ev2,) = [
        e for e in sim.drain_events() if e["event"] == "STAGE_PUMPED"
    ]
    assert "from_carried" not in ev2
    # the interior break: a carried stage strictly inside the span refuses
    ship2 = _xfeed(sim, "S-D", fams, fracs)
    ship2.set_tanks(0.0, per_stage=(50_000.0, 50_000.0, 50_000.0))
    ship2.stage_structs[1].state = "carried"
    assert sim.pump_stage("S-D", from_stage=0, to_stage=2) is False
    assert ship2.last_result == "stage_carried"


def test_substance_mismatch_refuses_before_any_book_moves() -> None:
    """The slot kinds must match (xenon -> LH2 is a bookkeeping error,
    not a pump): the refusal lands BEFORE any book moves -- every tank,
    the pool and the vent counter read back BIT-EXACTLY."""
    sim = _sim()
    ship = _xfeed(sim, "S-M", kinds=("xenon", "LH2"))
    ship.set_tanks(0.0, per_stage=(80_000.0, 100_000.0))
    before = _books(ship)
    assert sim.pump_stage(
        "S-M", from_stage=0, to_stage=1, kg=10_000.0
    ) is False
    assert ship.last_result == "substance_mismatch"
    assert _books(ship) == before


def test_an_empty_donor_and_a_full_receiver_refuse_in_matrix_order() -> None:
    """donor_empty fires on a dry donor slot (even against a full
    receiver -- the matrix order); tank_full fires at room 0 and the
    clamp holds at the transitional over-full bus book as well."""
    sim = _sim()
    ship = _xfeed(sim, "S-E")
    cap1 = ship.stage_structs[1].propellant_cap_kg
    ship.set_tanks(0.0, per_stage=(0.0, 100_000.0))
    assert sim.pump_stage(
        "S-E", from_stage=0, to_stage=1, kg=1_000.0
    ) is False
    assert ship.last_result == "donor_empty"
    # the order pin: BOTH dry -- donor_empty reads first
    ship.set_tanks(0.0, per_stage=(0.0, cap1))
    assert sim.pump_stage("S-E", from_stage=0, to_stage=1) is False
    assert ship.last_result == "donor_empty"
    # exactly full -> room 0
    ship.set_tanks(0.0, per_stage=(100_000.0, cap1))
    assert sim.pump_stage(
        "S-E", from_stage=0, to_stage=1, kg=1_000.0
    ) is False
    assert ship.last_result == "tank_full"
    # the D-14/D-15 era over-full bus book: room < 0 clamps to tank_full
    ship.set_tanks(0.0, per_stage=(100_000.0, cap1 + 5_000.0))
    assert sim.pump_stage(
        "S-E", from_stage=0, to_stage=1, kg=1_000.0
    ) is False
    assert ship.last_result == "tank_full"


# --- §11 п.6-п.8: the pump physics -------------------------------------------


def test_the_pump_moves_min_and_books_the_two_percent_loss() -> None:
    """moved = min(kg, donor stock, receiver room, budget); the donor
    slot is debited 1.02*moved, the receiver credited moved, the 2%
    difference goes overboard into the SAME leak book the seals use --
    the pool keeps equaling the tanks' sum (mass conserved across the
    books); kg=None pours the whole donor up to the receiver room;
    STAGE_PUMPED carries the whole story."""
    sim = _sim()
    ship = _xfeed(sim, "S-P")
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    pool_before = ship.fuel_kg
    assert sim.pump_stage(
        "S-P", from_stage=0, to_stage=1, kg=1_000.0, slot=1
    ) is True
    assert ship.stage_structs[0].propellant_kg == pytest.approx(
        100_000.0 - 1_020.0, rel=1e-12
    )
    assert ship.stage_structs[1].propellant_kg == pytest.approx(
        1_000.0, rel=1e-12
    )
    assert ship.leaked_kg == pytest.approx(20.0, rel=1e-12)
    assert ship.fuel_kg == pytest.approx(pool_before - 20.0, rel=1e-9)
    assert sum(
        ship.stage_fuel_kg(j) for j in range(len(ship.stage_structs))
    ) == pytest.approx(ship.fuel_kg, abs=1e-9)
    ev = [e for e in sim.drain_events() if e["event"] == "STAGE_PUMPED"]
    assert ev
    assert (ev[0]["from_stage"], ev[0]["to_stage"], ev[0]["slot"]) == (
        0, 1, 1,
    )
    assert ev[0]["moved_kg"] == pytest.approx(1_000.0)
    assert ev[0]["lost_kg"] == pytest.approx(20.0)

    # kg=None: the donor's whole stock up to the RECEIVER ROOM (the bus
    # caps the pass, not the verb's request)
    ship2 = _xfeed(sim, "S-Q")
    room = 20_000.0
    ship2.set_tanks(
        0.0,
        per_stage=(
            100_000.0,
            ship2.stage_structs[1].propellant_cap_kg - room,
        ),
    )
    assert sim.pump_stage("S-Q", from_stage=0, to_stage=1) is True
    assert ship2.stage_structs[1].propellant_kg == pytest.approx(
        ship2.stage_structs[1].propellant_cap_kg, rel=1e-12
    )
    assert ship2.stage_structs[0].propellant_kg == pytest.approx(
        100_000.0 - 1.02 * room, rel=1e-12
    )


def test_the_bus_window_caps_the_batch_and_stamps_chain_tick() -> None:
    """The verb is the THIRD chain customer: budget_kg comes from the ONE
    window function at the receiver slot's ullage energy (storable:
    E_kg = 2.0 MPa / (1000 kg/m3 x 0.5) = 4000 J/kg, verified against a
    DIRECT chain_budget_kg call); a small PMAD bus caps the pass; the
    success stamps chain_tick so an immediate second call sees elapsed 0
    -> plant_busy (and a hand-drained window refuses first)."""
    sim = _sim()
    ship = _xfeed(sim, "S-W", bus_kw=10.0)
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    reg = REAGENTS["storable"]
    e_kg = reg.storage_pressure_mpa * 1e6 / (reg.density_kg_m3 * _ETA_PUMP)
    assert e_kg == 4000.0  # the doc's own arithmetic
    budget = chain_budget_kg(ship, sim.tick, e_kg, sim._chain_flux(ship))
    assert 0.0 < budget < 100_000.0  # the 10 kW bus caps the window
    assert sim.pump_stage("S-W", from_stage=0, to_stage=1) is True
    assert ship.stage_structs[1].propellant_kg == pytest.approx(
        budget, rel=1e-9
    )
    # the stamp: the window burned, a same-tick call has nothing left
    assert ship.chain_tick == sim.tick
    assert sim.pump_stage("S-W", from_stage=0, to_stage=1, kg=1.0) is False
    assert ship.last_result == "plant_busy"
    # the hand-drained window refuses the same way, no book moves
    ship2 = _xfeed(sim, "S-V")
    ship2.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    ship2.chain_tick = sim.tick
    assert sim.pump_stage(
        "S-V", from_stage=0, to_stage=1, kg=100.0
    ) is False
    assert ship2.last_result == "plant_busy"


def test_slot_two_pumps_the_lox_pair_alone() -> None:
    """Slot 2 moves ONLY the oxidizer (LOX -> LOX, the pair's own books;
    the O/F split untouched); slot 1 on the same pair moves ONLY the
    fuel slots (LH2 -> LH2); slot 2 into a stage with no LOX slot is a
    substance_mismatch with nothing moved."""
    sim = _sim()
    ship = _xfeed(
        sim, "S-L", (CHEM, CHEM), (0.25, 0.75), kinds=("LH2", "LH2")
    )
    st0, st1 = ship.stage_structs
    assert st0.propellant_kind_2 == "LOX" == st1.propellant_kind_2
    st0.propellant_kg = 30_000.0
    st0.propellant_2_kg = 100_000.0
    st1.propellant_kg = 10_000.0
    st1.propellant_2_kg = 0.0
    ship._sync_fuel_from_stocks()
    fuel0, fuel1 = st0.propellant_kg, st1.propellant_kg
    assert sim.pump_stage(
        "S-L", from_stage=0, to_stage=1, slot=2, kg=20_000.0
    ) is True
    assert st0.propellant_2_kg == pytest.approx(
        100_000.0 - 20_400.0, rel=1e-12
    )
    assert st1.propellant_2_kg == pytest.approx(20_000.0, rel=1e-12)
    assert (st0.propellant_kg, st1.propellant_kg) == (fuel0, fuel1)
    # one pump per window: the second pass needs a fresh window (the
    # test_birth_mobilization idiom)
    from vnp_sim.core.si import DECIDE_EVERY_TICKS

    sim.tick += DECIDE_EVERY_TICKS
    # slot 1 on the SAME pair: the fuel slots alone (LH2 -> LH2)
    assert sim.pump_stage(
        "S-L", from_stage=0, to_stage=1, slot=1, kg=5_000.0
    ) is True
    assert st0.propellant_kg == pytest.approx(fuel0 - 5_100.0, rel=1e-12)
    assert st1.propellant_kg == pytest.approx(fuel1 + 5_000.0, rel=1e-12)
    # slot 2 has no oxidizer to land in on a single-slot receiver
    mix = _xfeed(
        sim, "S-N", (CHEM, NTP), (0.25, 0.75), kinds=("LH2", "LH2")
    )
    assert mix.stage_structs[1].propellant_kind_2 == ""
    mix.set_tanks(0.0, per_stage=(50_000.0, 50_000.0))
    before = _books(mix)
    assert sim.pump_stage(
        "S-N", from_stage=0, to_stage=1, slot=2, kg=5_000.0
    ) is False
    assert mix.last_result == "substance_mismatch"
    assert _books(mix) == before


# --- §11 п.11-п.12: the protocol mirrors -------------------------------------


def test_the_dispatcher_and_the_wire_vocabulary_carry_the_verb() -> None:
    """dispatch_bot_action reaches the method through the ONE execution
    path (both the success and the refusal land), and the AI wire
    vocabulary names the action (parse_envelope's ACTION_TYPES)."""
    sim = _sim()
    ship = _xfeed(sim, "S-B")
    ship.set_tanks(0.0, per_stage=(100_000.0, 0.0))
    assert "pump_stage" in ACTION_TYPES
    sim.dispatch_bot_action(
        "S-B",
        {
            "type": "pump_stage",
            "from_stage": 0,
            "to_stage": 1,
            "kg": 2_000.0,
            "slot": 1,
        },
    )
    assert ship.stage_structs[1].propellant_kg == pytest.approx(
        2_000.0, rel=1e-12
    )
    assert [
        e for e in sim.drain_events() if e["event"] == "STAGE_PUMPED"
    ]
    sim.dispatch_bot_action(
        "S-B", {"type": "pump_stage", "from_stage": 1, "to_stage": 0}
    )
    assert ship.last_result == "wrong_direction"
    fails = [
        e for e in sim.drain_events() if e["event"] == "ACTION_FAILED"
    ]
    assert fails and fails[-1]["reason"] == "wrong_direction"


def test_the_observation_and_the_design_guide_mirror_the_flag() -> None:
    """The bot observation's ship block publishes cross_feed ONLY when
    True (the uniform and the plain designed ships gain NO key); the
    design guide documents the field for the external agent (type bool,
    the apply_design-only rule)."""
    sim = _sim()
    hw = _xfeed(sim, "S-O")
    plain = _spawn(sim, "S-P", _genome((ION, NTP), (0.25, 0.75)))
    sim.spawn_ship("S-U2", "eps-eri", "eps-eri-p1", is_bot=False)
    uniform = sim.ships["S-U2"]
    uniform.state = "ORBITING"
    uniform.set_tanks(0.0)
    assert sim._bot_observation(hw)["ship"]["cross_feed"] is True
    assert "cross_feed" not in sim._bot_observation(plain)["ship"]
    assert "cross_feed" not in sim._bot_observation(uniform)["ship"]
    guide = build_observation(sim, uniform)["design_guide"]["fields"]
    assert "cross_feed" in guide
    text = str(guide["cross_feed"]).lower()
    assert "bool" in text  # the field's declared type
    assert "apply_design" in text  # the design-channel-only rule (Э9)


def test_pumping_is_pure_arithmetic_no_new_rng_streams() -> None:
    """Determinism: two fresh sims at the SAME seed, identical stacks and
    tanks, the same call -- identical books BIT-EXACT (the verb is
    window arithmetic and slot moves, zero new rng draws)."""

    def _run(seed: int):
        sim = SimState.create(seed=seed)
        ship = _xfeed(sim, "S-R")
        ship.set_tanks(0.0, per_stage=(123_456.0, 0.0))
        assert sim.pump_stage(
            "S-R", from_stage=0, to_stage=1, kg=7_777.0
        ) is True
        ev = next(
            e for e in sim.drain_events() if e["event"] == "STAGE_PUMPED"
        )
        return ev, _books(ship), ship.leaked_kg

    ev_a, books_a, leak_a = _run(SEED)
    ev_b, books_b, leak_b = _run(SEED)
    assert ev_a["moved_kg"] == ev_b["moved_kg"]
    assert ev_a["lost_kg"] == ev_b["lost_kg"]
    assert books_a == books_b
    assert leak_a == leak_b
