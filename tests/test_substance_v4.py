"""B-5 / TZ-CORE-1-VARIANT-B §9 pins (cycle 6, night 37): the SUBSTANCES
in the design channel and the telemetry.

The B-3 kernel already knew the substances (per-reagent shells V-17, the
chemical LOX pair at O/F 6:1, the substance-aware synthesis) -- but the
GENOME carried no field, the design channel could not propose one, the
bot/§58.3.1 observation and the wire published only the pool. This slice
wires the kinds END TO END:

- the catalog propellant row is the ONE source of the per-family legal
  kinds (LESSONS §7 -- no second table of family facts);
- Genome.stage_tank_kinds: design-channel only, the mutation ladder never
  invents kinds (Э9) -- it only RESIZES/RE-VALIDATES them;
- the observation/protocol/blueprint publish the kinds + the LOX pair's
  own live book; the isru block publishes the crust water + the honest
  refine verdict (the §8.8 observability closure);
- every uniform path stays byte-identical: empty tuples, conditional keys.

The birth gate itself (the substance_mismatch refusal, the kinded
endowment/bench draws, the kinded spawn fill) is pinned separately in
tests/test_substance_birth.py.
"""

import pytest

from vnp_sim.ai.protocol import build_observation
from vnp_sim.protocol.models import PROTOCOL_VERSION, ShipView
from vnp_sim.universe.genome import Genome, design_fingerprint
from vnp_sim.universe.propulsion import family_legal_kinds
from vnp_sim.universe.sim import SimState
from vnp_sim.universe.stages import stage_structures

SEED = 20261237
ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
SAIL = "solar-sail"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _kinds_genome(
    fams: tuple[str, ...],
    kinds: tuple[str, ...],
    *,
    fracs: tuple[float, ...] = (0.25, 0.75),
) -> Genome:
    return Genome(
        engine_name=fams[0],
        stages=len(fams),
        dry_kg=260_000.0,
        rover_count=2,
        fuel_frac=2.0,
        hold_frac=1.7,
        engines=2,
        stage_engines=tuple(fams),
        stage_fuel_frac=fracs,
        stage_tank_kinds=tuple(kinds),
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


def _uniform(sim: SimState, ship_id: str = "S-2"):
    """A plain UNIFORM ship (the seed reference build), orbiting, empty."""
    sim.spawn_ship(ship_id, "eps-eri", "eps-eri-p1", is_bot=False)
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


def _crust(sim: SimState, planet_id: str, water_pct: float | None) -> None:
    """White-box the crust chemistry (the test_synth_chemistry fixture
    idiom: the scene world is the fixture, the chemistry the variable)."""
    planet = sim.planet(planet_id)
    if water_pct is None:
        object.__setattr__(planet, "chemistry", ())
    else:
        object.__setattr__(
            planet, "chemistry", (("SiO2", 40.0), ("H2O", float(water_pct)))
        )


# ---------------- §9 п.2: the catalog is the one source -----------------------


def test_the_family_kind_matrix_is_the_catalog_row() -> None:
    """Legal kinds = {"storable"} + the family's own propellant row
    projected onto REAGENTS: chemical (LOX/LH2) and nuclear-thermal (LH2)
    may carry LH2; electric-ion (xenon) may carry xenon; the rows that
    name no reagent (pulse charges, fusion fuel, sail photons) keep the
    storable degenerate only. LOX is never a primary kind."""
    assert family_legal_kinds(CHEM) == ("storable", "LH2")
    assert family_legal_kinds(NTP) == ("storable", "LH2")
    assert family_legal_kinds(ION) == ("storable", "xenon")
    for fam in ("nuclear-pulse", "fusion", SAIL):
        assert family_legal_kinds(fam) == ("storable",)
    # LOX is the chemical pair's SECOND slot only -- never legal as a
    # stage's declared primary kind, on any family.
    for fam in (CHEM, NTP, ION):
        assert "LOX" not in family_legal_kinds(fam)


# ---------------- §9 п.1: the genome field ------------------------------------


def test_the_genome_field_defaults_empty_and_publishes_when_declared() -> None:
    """Empty tuples = the uniform legacy: as_dict gains NO key (the witness
    pins the event payloads byte-for-byte). A declared designed stack
    publishes its kinds; a designed stack with empty kinds does not."""
    uniform = Genome.seed_genome()
    assert uniform.stage_tank_kinds == ()
    assert "stage_tank_kinds" not in uniform.as_dict()
    designed_plain = _kinds_genome((ION, NTP), ())
    assert "stage_tank_kinds" not in designed_plain.as_dict()
    kinded = _kinds_genome((ION, NTP), ("xenon", "LH2"))
    d = kinded.as_dict()
    assert d["stage_tank_kinds"] == ["xenon", "LH2"]


def test_the_fingerprint_rotates_on_the_substances() -> None:
    """The kinds ARE the hardware claim: the same stack with different
    substances prices different shells (V-17) and books the LOX pair
    (O/F 6:1) -- a different proven configuration, a different print."""
    base = _kinds_genome((ION, NTP), ("storable", "storable"))
    cryo = _kinds_genome((ION, NTP), ("storable", "LH2"))
    assert design_fingerprint(base) != design_fingerprint(cryo)
    # ...and the same kinds canonize to the same proven configuration.
    assert design_fingerprint(cryo) == design_fingerprint(
        _kinds_genome((ION, NTP), ("storable", "LH2"))
    )


def test_stage_structures_carry_the_genome_kinds() -> None:
    """The REAL wiring (B-3 staged it white-box; this is the design
    channel reaching it): the structs read the kinds, and a chemical
    stage declared LH2 books the LOX pair at the catalog O/F."""
    structs = stage_structures(_kinds_genome((ION, NTP), ("xenon", "LH2")))
    assert [s.propellant_kind for s in structs] == ["xenon", "LH2"]
    # The chemical pair: caps 1/7 fuel : 6/7 oxidizer, the second slot
    # named LOX (the pinned B-3 invariant).
    chem = stage_structures(_kinds_genome((CHEM, NTP), ("LH2", "LH2")))
    st0 = chem[0]
    share = st0.propellant_cap_kg + st0.propellant_cap_2_kg
    assert st0.propellant_kind_2 == "LOX"
    assert st0.propellant_cap_kg == pytest.approx(share / 7.0)
    assert st0.propellant_cap_2_kg == pytest.approx(share * 6.0 / 7.0)
    # All-storable kinds stay the DEGENERATE attribution (the B-2 shells,
    # byte-identical): no pair is ever booked on a storable stage.
    plain = stage_structures(_kinds_genome((ION, NTP), ("storable", "storable")))
    assert all(s.propellant_kind_2 == "" for s in plain)


# ---------------- §9 п.1/п.2: the clamps never invent kinds --------------------


def test_clamp_to_tech_degrades_illegal_kinds_to_storable() -> None:
    """A family the tech clamp REPLACED may burn a different substance:
    the kind degrades to the always-legal storable surrogate -- a CLAMP,
    never a draw; empty kinds stay empty (uniform paths untouched)."""
    genome = _kinds_genome((ION, NTP), ("xenon", "LH2"))
    clamped = genome.clamp_to_tech(0)  # only chemical is earned
    assert all(f == CHEM for f in clamped.stage_engines)
    # chemical is LH2-legal: the cryo kind SURVIVES the family clamp;
    # the xenon cruise stage became chemical -> the xenon kind degrades.
    assert list(clamped.stage_tank_kinds) == ["storable", "LH2"]
    # The empty-tuple case: uniform genomes keep () through any clamp.
    assert Genome.seed_genome().clamp_to_tech(0).stage_tank_kinds == ()


def test_mutate_keeps_the_kinds_consistent_with_the_drawn_families() -> None:
    """The blind ladder never invents kinds (Э9) -- but a family it DRAWS
    may invalidate the declared one, and then the kind must follow the
    physics: every child kind stays legal for its child family, resized
    with the stack. Zero new rng draws (the kinds only clamp)."""
    from vnp_sim.core.rng import generator, stream_seed
    from vnp_sim.universe.bots import DeterministicRng
    from vnp_sim.universe.reproduction import tech_level

    sim = _sim()
    genome = _kinds_genome((ION, NTP), ("xenon", "LH2"))
    for attempt in range(24):
        rng = DeterministicRng(
            generator(stream_seed(SEED, f"mut-kinds-a{attempt}"))
        )
        child = genome.mutate(rng, tech_level(sim))
        fams = child.stage_families()
        kinds = child.stage_tank_kinds
        assert len(kinds) == len(fams) if kinds else True
        if kinds:
            for j, (fam, kind) in enumerate(zip(fams, kinds, strict=True)):
                assert kind in family_legal_kinds(fam), (attempt, j, fam, kind)
        # The uniform parent never grows kinds out of thin air.
        uniform_child = Genome.seed_genome().mutate(rng, 2)
        assert uniform_child.stage_tank_kinds == ()


# ---------------- §9 п.3: the design channel -----------------------------------


def test_apply_design_accepts_and_clamps_the_kinds() -> None:
    """The design may declare per-stage substances with the stage fields'
    own discipline: legal kinds ride; an illegal kind (xenon on an NTP
    stage), LOX-as-primary or garbage keeps the PARENT's kind; an omitted
    field inherits (resized); a uniform outcome clamps to () -- the
    substance-blind legacy."""
    sim = _sim()
    parent = _spawn(sim, "S-1", _kinds_genome((ION, NTP), ("xenon", "LH2")))
    design = {
        "engine": ION,
        "stages": 2,
        "stage_engines": [ION, NTP],
        "stage_fuel_frac": [0.25, 0.75],
        # xenon on the (legal) ion stage; an ILLEGAL xenon on the NTP bus
        # (the parent's bus kind LH2 must survive); garbage on neither.
        "stage_tank_kinds": ["xenon", "xenon"],
    }
    out = sim.apply_design(parent, design)
    assert list(out.stage_tank_kinds) == ["xenon", "LH2"]

    # LOX as a primary kind is refused on every stage (the pair's second
    # slot only); the parent's kinds hold.
    out2 = sim.apply_design(
        parent, {**design, "stage_tank_kinds": ["LOX", "LOX"]}
    )
    assert list(out2.stage_tank_kinds) == ["xenon", "LH2"]

    # Garbage entries keep the parent's kind at that stage.
    out3 = sim.apply_design(
        parent, {**design, "stage_tank_kinds": [42, "not-a-substance"]}
    )
    assert list(out3.stage_tank_kinds) == ["xenon", "LH2"]

    # Omitted kinds INHERIT the parent's (the component discipline).
    out4 = sim.apply_design(parent, {k: v for k, v in design.items()
                                     if k != "stage_tank_kinds"})
    assert list(out4.stage_tank_kinds) == ["xenon", "LH2"]

    # A provided kinds list on a UNIFORM outcome clamps to () -- the
    # substance-blind legacy path rides every uniform stack.
    plain_parent = sim.spawn_ship(
        "S-2", "eps-eri", "eps-eri-p1", is_bot=False
    )
    out5 = sim.apply_design(
        plain_parent, {"engine": NTP, "stages": 3, "stage_tank_kinds": ["LH2"] * 3}
    )
    assert out5.stage_tank_kinds == ()
    # ...and a designed child of a kinds-less parent with omitted kinds
    # stays kinds-less (the degenerate storable path).
    out6 = sim.apply_design(
        plain_parent,
        {"engine": ION, "stages": 2, "stage_engines": [ION, NTP],
         "stage_fuel_frac": [0.25, 0.75]},
    )
    assert out6.stage_tank_kinds == ()


# ---------------- §9 п.4/п.5/п.8: the observation mirrors ------------------------


def test_the_bot_observation_publishes_kinds_and_the_lox_book() -> None:
    """stage_books carries each tank's own SUBSTANCE, and a chemical pair
    publishes its oxidizer's own live book. The uniform ship publishes no
    stage_books at all (byte-identical block)."""
    sim = _sim()
    kinded = _spawn(sim, "S-K", _kinds_genome((ION, NTP), ("xenon", "LH2")))
    obs = sim._bot_observation(kinded)
    books = obs["ship"]["stage_books"]
    assert [b["propellant_kind"] for b in books] == ["xenon", "LH2"]
    # Single-slot stages carry NO second-slot keys.
    assert all("propellant_kind_2" not in b for b in books)

    chem = _spawn(
        sim, "S-C", _kinds_genome((CHEM, NTP), ("LH2", "LH2"))
    )
    books_c = sim._bot_observation(chem)["ship"]["stage_books"]
    assert books_c[0]["propellant_kind"] == "LH2"
    assert books_c[0]["propellant_kind_2"] == "LOX"
    assert "propellant_cap_2_kg" in books_c[0]
    assert "propellant_2_kg" in books_c[0]
    # The pair's live stock migrates in-ratio on the first read (3-R) --
    # the caps split 1:6, the stocks read back split 1:6.
    chem.set_tanks(chem.fuel_cap_kg)
    books_c = sim._bot_observation(chem)["ship"]["stage_books"]
    st0 = chem.stage_structs[0]
    assert books_c[0]["propellant_2_kg"] == pytest.approx(
        round(st0.propellant_2_kg, 1)
    )

    # The uniform ship: NO stage_books block (the slice-8 contract).
    uniform = _uniform(sim)
    ship_block = sim._bot_observation(uniform)["ship"]
    assert "stage_books" not in ship_block
    assert "stage_families" not in ship_block


def test_the_isru_block_publishes_the_substance_context() -> None:
    """The §8.8 observability closure: the pilot sees WHAT the plant
    produces, the local crust's measured water, and the honest verdict
    refine_propellant would return right now -- the same synth_refusal
    the kernel refuses with."""
    sim = _sim()
    uniform = _uniform(sim)
    _crust(sim, uniform.planet_id, 0.0)  # a measured DRY crust
    obs_u = build_observation(sim, uniform)
    assert obs_u["isru"]["bus_kind"] == "storable"
    assert obs_u["isru"]["crust_water_wt"] == 0.0
    # The storable class-C degenerate refuses nothing (the 1:1 path).
    assert obs_u["isru"]["refine_verdict"] == "ok"

    kinded = _spawn(sim, "S-K2", _kinds_genome((ION, NTP), ("xenon", "LH2")))
    # The LH2 bus over the SAME dry crust: hydrogen cannot be mined there.
    obs_dry = build_observation(sim, kinded)
    assert obs_dry["isru"]["bus_kind"] == "LH2"
    assert obs_dry["isru"]["refine_verdict"] == "no_water_in_ore"
    # ...over an icy crust the local synthesis is possible again.
    _crust(sim, kinded.planet_id, 27.0)
    obs_icy = build_observation(sim, kinded)
    assert obs_icy["isru"]["crust_water_wt"] == pytest.approx(0.27)
    assert obs_icy["isru"]["refine_verdict"] == "ok"
    # ...and an unmeasured body keeps the pre-N26 1:1 degenerate for every
    # kind (the conversion never depends on undeclared chemistry).
    _crust(sim, kinded.planet_id, None)
    obs_legacy = build_observation(sim, kinded)
    assert obs_legacy["isru"]["crust_water_wt"] is None
    assert obs_legacy["isru"]["refine_verdict"] == "ok"


def test_the_design_guide_carries_the_vocabulary() -> None:
    """The §60 design guide names the new field: the agent learns the
    substances exist, their legal families, and the xenon doctrine."""
    sim = _sim()
    ship = _uniform(sim)
    guide = build_observation(sim, ship)["design_guide"]["fields"]
    assert "stage_tank_kinds" in guide
    text = str(guide["stage_tank_kinds"])
    for key in ("storable", "LH2", "xenon"):
        assert key in text
    assert "O/F 6.0" in text  # the chemical pair's oxidizer share


# ---------------- §9 п.6/п.7: the wire ------------------------------------------


def test_to_view_publishes_fuel_kinds_only_on_designed_stacks() -> None:
    """A designed stack publishes its distinct substances (sorted); the
    LOX pair publishes as its LH2 stage (the per-slot detail lives in the
    blueprint block); a UNIFORM ship gains NO key (the anchor fleets are
    uniform -- to_view/evolution_report stay byte-identical)."""
    sim = _sim()
    kinded = _spawn(sim, "S-K3", _kinds_genome((ION, NTP), ("xenon", "LH2")))
    view = kinded.to_view(sim.tick, sim)
    assert view["fuel_kinds"] == ["LH2", "xenon"]
    chem = _spawn(sim, "S-C3", _kinds_genome((CHEM, NTP), ("LH2", "LH2")))
    view_c = chem.to_view(sim.tick, sim)
    assert view_c["fuel_kinds"] == ["LH2"]  # the pair rides its fuel stage
    plain = _spawn(sim, "S-P", _kinds_genome((ION, NTP), ("storable", "storable")))
    assert plain.to_view(sim.tick, sim)["fuel_kinds"] == ["storable"]
    uniform = _uniform(sim, "S-U")
    assert "fuel_kinds" not in uniform.to_view(sim.tick, sim)


def test_the_protocol_is_version_5_and_the_schema_stays_additive() -> None:
    """PROTOCOL_VERSION 5 (GEO-4 night 62, the sensing rotation: the rover
    snapshot's visible_deposits carries instrument MEASUREMENTS, not the
    verbatim truth scan; rotation history: 4 = substances). ShipView pins
    the wire's per-stage facts with N26-convention defaults -- older
    payloads and the regression fixtures still construct."""
    assert PROTOCOL_VERSION == 5
    sim = _sim()
    uniform = _uniform(sim)
    view = uniform.to_view(sim.tick, sim)
    # A legacy-shaped payload (the uniform wire dict) constructs the model
    # with the field defaults.
    model = ShipView(
        id=view["id"], state=view["state"], star_id=view["star_id"],
        planet_id=view["planet_id"], target_planet_id=view["target_planet_id"],
        depart_planet_id=view["depart_planet_id"], depart_tick=view["depart_tick"],
        arrival_tick=view["arrival_tick"], progress=view["progress"],
        hold_kg=view["hold_kg"], hold_cap_kg=view["hold_cap_kg"],
        fuel_kg=view["fuel_kg"], fuel_cap_kg=view["fuel_cap_kg"],
        rover_available=view["rover_available"], is_bot=view["is_bot"],
        children=view["children"], gen=view["gen"], color=view["color"],
        engine=view["engine"], exhaust_velocity_kms=view["exhaust_velocity_kms"],
        thrust_kn=view["thrust_kn"], speed_kms=view["speed_kms"],
        speed_reference=view["speed_reference"], phase=view["phase"],
        mass_kg=view["mass_kg"],
    )
    assert model.fuel_kinds == ()
    assert model.stage_families == ()


def test_the_genome_kinds_reach_the_blueprint_the_whitebox_staged() -> None:
    """The design-channel wiring produces EXACTLY the structures the B-3
    pins staged white-box (test_synth_chemistry._lh2_bus): the genome field
    is the upstream of that hand-staging, and the two agree."""
    sim = _sim()
    genome = _kinds_genome((ION, NTP), ("", "LH2"))
    ship = _spawn(sim, "S-B", genome)
    st = ship.stage_structs[ship.bus_stage_index]
    assert st.propellant_kind == "LH2"  # what _lh2_bus staged by hand
    bp = ship.blueprint_view(sim)
    bus_row = next(s for s in bp["stages"] if s["role"] == "bus")
    assert bus_row["propellant_kind"] == "LH2"
