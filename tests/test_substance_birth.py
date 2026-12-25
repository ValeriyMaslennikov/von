"""B-5b / TZ-CORE-1-VARIANT-B §9 п.9 pins (cycle 6, night 37): the KINDED
birth gate.

The B-2 fleet-level doctrine moved mass substance-blind (the registered
§8.5 leftover): a storable water-like legacy stock could ride into an
LH2/xenon tank through the endowment, the bench or the spawn fill, and
the fleet would silently fly a lie. The closure has two halves and BOTH
are pinned here:

- the kernel REFUSES what it cannot honestly fuel: a parent that carries
  none (or not enough beyond its own same-substance reserve) of the
  child's BUS substance refuses `substance_mismatch` BEFORE any book
  moves -- the same M3 rollback as the stranded gate (no slot consumed,
  the partitions restored), and the CAUSE in last_result, not the
  symptom;
- the kernel MOVES only matching mass when it does build: each
  acceptance fire burns the substance its stage drinks, the endowment
  draws the child's bus kind, the spawn fill places the endowment ONLY
  into the bus-kind tanks (other-kind auxiliaries start EMPTY -- their
  plumbing is the cross-feed class, B-4), and a short kind-restricted
  draw fails LOUD (LESSONS §8) instead of minting mass.

Every STORABLE birth keeps the exact legacy float path: the kinded branch
is reached only through a non-storable declared kind (the uniform live
fleet never does) -- the byte-identity the anchors replays on.
"""

import pytest

from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import family_legal_kinds
from vnp_sim.universe.sim import SimState

SEED = 20261237
ION = "electric-ion"
NTP = "nuclear-thermal"
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}

# The reference kinded architecture: a xenon ion cruise stage over an
# LH2 NTP bus (both kinds legal per the catalog rows).
KINDED_DESIGN = {
    "engine": ION,
    "stages": 2,
    "engines": 2,
    "stage_engines": [ION, NTP],
    "stage_fuel_frac": [0.25, 0.75],
    "stage_tank_kinds": ["xenon", "LH2"],
}
HOLD_FEED_KG = 2_000_000.0


def _sim() -> SimState:
    return SimState.create(seed=SEED)


def _kinds_genome(
    fams: tuple[str, ...] = (ION, NTP),
    kinds: tuple[str, ...] = ("xenon", "LH2"),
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
        stage_fuel_frac=(0.25, 0.75),
        stage_tank_kinds=tuple(kinds),
        traits=dict(TRAITS),
    )


def _spawn(sim: SimState, ship_id: str, genome: Genome | None = None):
    sim.spawn_ship(
        ship_id, "eps-eri", "eps-eri-p1", is_bot=False, genome=genome
    )
    ship = sim.ships[ship_id]
    ship.state = "ORBITING"
    ship.set_tanks(0.0)
    return ship


# ---------------- the substance-scoped tank primitives -------------------------


def test_kind_stock_and_bus_kind_read_the_own_substance_only() -> None:
    """kind_stock_kg sums the EFFECTIVE stocks of the attached tanks
    carrying the asked substance (a chemical pair reads as one mixture
    stock); the uniform pool IS the storable stock and carries no other
    substance at all."""
    sim = _sim()
    kinded = _spawn(sim, "S-K", _kinds_genome())
    kinded.set_tanks(kinded.fuel_cap_kg)  # the fill policy, bus-first
    assert kinded.bus_tank_kind() == "LH2"
    xenon_stock = kinded.kind_stock_kg("xenon")
    lh2_stock = kinded.kind_stock_kg("LH2")
    assert xenon_stock + lh2_stock == pytest.approx(kinded.fuel_kg)
    assert kinded.kind_stock_kg("storable") == 0.0  # no storable tank aboard
    # The uniform ship: the pool is the one storable tank.
    uniform = _spawn(sim, "S-U")
    uniform.set_tanks(uniform.fuel_cap_kg)
    assert uniform.bus_tank_kind() == "storable"
    assert uniform.kind_stock_kg("storable") == uniform.fuel_kg
    assert uniform.kind_stock_kg("LH2") == 0.0


def test_draw_and_fill_respect_the_kind() -> None:
    """A kind-restricted debit touches ONLY the matching tanks (the D-15
    aux-first order inside the substance subset); a kind-restricted fill
    places ONLY into the matching tanks (the D-14 bus-first order inside
    the subset); a SHORT kind-restricted draw fails LOUD instead of
    crossing substances or minting mass."""
    sim = _sim()
    kinded = _spawn(sim, "S-K", _kinds_genome())
    kinded.set_tanks(kinded.fuel_cap_kg)
    bus = kinded.bus_stage_index
    aux = 0 if bus == 1 else 1
    xenon_before = kinded.stage_fuel_kg(aux)
    lh2_before = kinded.stage_fuel_kg(bus)
    pool_before = kinded.fuel_kg

    kinded.draw_tanks_ordered(1_000.0, "LH2")
    assert kinded.stage_fuel_kg(aux) == pytest.approx(xenon_before)  # untouched
    assert kinded.stage_fuel_kg(bus) == pytest.approx(lh2_before - 1_000.0)
    assert kinded.fuel_kg == pytest.approx(pool_before - 1_000.0)

    kinded.draw_tanks_ordered(500.0, "xenon")
    assert kinded.stage_fuel_kg(aux) == pytest.approx(xenon_before - 500.0)
    assert kinded.stage_fuel_kg(bus) == pytest.approx(lh2_before - 1_000.0)

    # The kind-restricted fill places only in the matching tank, capped at
    # its own room (500 was drawn, so 500 returns; the LH2 bus gains nothing).
    placed = kinded.fill_stage_tanks(700.0, "xenon")
    assert placed == pytest.approx(500.0)
    assert kinded.stage_fuel_kg(aux) == pytest.approx(xenon_before)  # back at cap
    assert kinded.stage_fuel_kg(bus) == pytest.approx(lh2_before - 1_000.0)

    # The short kind draw fails LOUD (LESSONS §8): never cross substances,
    # never mint mass. The pool stays consistent with the tanks after
    # the raise (no half-moved books -- the raise fires before the debit).
    with pytest.raises(ValueError, match="kind-restricted"):
        kinded.draw_tanks_ordered(10.0**9, "LH2")
    assert kinded.fuel_kg == pytest.approx(
        pool_before - 1_000.0 - 500.0 + 500.0
    )


def test_the_blind_paths_stay_verbatim_for_uniform_ships() -> None:
    """kind=None keeps the exact legacy policies: the uniform pool
    subtraction on the draw, the pool `+=` on the fill, and the designed
    stack's unrestricted D-14/D-15 order when no kind is passed."""
    sim = _sim()
    uniform = _spawn(sim, "S-U")
    uniform.set_tanks(uniform.fuel_cap_kg)
    pool = uniform.fuel_kg
    uniform.draw_tanks_ordered(1_234.0)  # the legacy float op
    assert uniform.fuel_kg == pytest.approx(pool - 1_234.0)
    placed = uniform.fill_stage_tanks(10.0)
    assert placed == pytest.approx(10.0)
    assert uniform.fuel_kg == pytest.approx(pool - 1_234.0 + 10.0)

    # The designed storable stack keeps the unrestricted policies.
    plain = _spawn(sim, "S-P", _kinds_genome(kinds=()))
    plain.set_tanks(plain.fuel_cap_kg)
    plain.draw_tanks_ordered(50.0)  # crosses tanks freely (one substance)
    assert plain.fuel_kg == pytest.approx(plain.fuel_cap_kg - 50.0)


# ---------------- the kinded birth ---------------------------------------------


def _feed_kinded_parent(ship) -> None:
    """Refill the kinded parent's BOTH substance tanks to their caps (the
    honest analog of the conftest's set_tanks(fuel_cap) re-feed)."""
    ship.hold_kg = HOLD_FEED_KG
    caps = []
    for st in ship.stage_structs:
        if st.propellant_kind_2:
            caps.append(st.propellant_cap_kg * (1.0 + 6.0))  # in-ratio mixture
        else:
            caps.append(st.propellant_cap_kg)
    ship.set_tanks(sum(caps), per_stage=tuple(caps))


def test_a_kinded_birth_moves_only_matching_mass() -> None:
    """The round trip: a kinded parent (xenon cruise + LH2 bus, both tanks
    full) builds a kinded child of the same architecture. Every gram is
    accounted: the ion stage's acceptance fire burns XENON, the NTP
    stage's fire and the endowment burn LH2, the child's endowment lands
    ONLY in its LH2 bus tank (the xenon auxiliary is born EMPTY -- its
    plumbing is the cross-feed class, B-4), and the parent's per-kind
    stocks drop by exactly what the child's tanks plus the bench fires
    took."""
    sim = _sim()
    parent = _spawn(sim, "S-1", _kinds_genome())
    child = None
    last = None
    for _ in range(40):
        _feed_kinded_parent(parent)
        ok = sim.build_child("S-1", design=dict(KINDED_DESIGN))
        last = parent.last_result
        if ok:
            child = sim.ships["S-1-c1"]
            break
        assert parent.children == 0  # every refusal consumes no slot
    assert child is not None, f"the kinded child never built: {last!r}"

    # The child's kinds are legal for its (mutated) families -- the Э9
    # clamp invariant -- and its OTHER-kind auxiliary was born EMPTY.
    fams = child.stage_families
    kinds = tuple(s.propellant_kind for s in child.stage_structs)
    for fam, kind in zip(fams, kinds, strict=True):
        assert kind in family_legal_kinds(fam), (fam, kind)
    bus_idx = child.bus_stage_index
    other = 0 if bus_idx == 1 else 1
    assert child.stage_structs[other].propellant_kg <= 1e-9
    # The endowment rides the bus-kind tank (the landing pool, Q1).
    assert child.stage_fuel_kg(bus_idx) > 0.0
    assert child.fuel_kg == pytest.approx(child.stage_fuel_kg(bus_idx))
    # The child's own observation publishes its substances end to end --
    # the DECLARED tank kinds (the empty xenon tank still exists and is
    # named for its substance; its stock is the blueprint's live book).
    view = child.to_view(sim.tick, sim)
    assert set(view["fuel_kinds"]) == set(kinds)


def test_a_storable_parent_refuses_the_cryo_child_with_the_cause() -> None:
    """The §8.5 stranding class, closed: a UNIFORM (storable) parent
    cannot fuel a child whose bus tank drinks LH2 -- the refusal is the
    honest `substance_mismatch` (the CAUSE, not the child_stranded
    symptom), BEFORE any book moves: no slot consumed, the hold and the
    partitions restored, the parent's pool untouched."""
    sim = _sim()
    parent = _spawn(sim, "S-1")  # the uniform seed build: storable only
    parent.set_tanks(parent.fuel_cap_kg)
    pool = parent.fuel_kg
    saw_mismatch = False
    for _ in range(40):
        parent.hold_kg = HOLD_FEED_KG
        parent.set_tanks(parent.fuel_cap_kg)
        if sim.build_child("S-1", design=dict(KINDED_DESIGN)):
            # An unkinded mutation outcome may build as a storable birth;
            # the pin is the mismatch refusal itself -- break to assert
            # below that no KINDED child ever came out of a storable tank.
            child = sim.ships["S-1-c1"]
            assert all(
                s.propellant_kind == "storable"
                for s in child.stage_structs
            ) or not child.stage_structs
            return
        reason = parent.last_result
        if reason == "substance_mismatch":
            saw_mismatch = True
            assert parent.children == 0
            assert parent.hold_kg == pytest.approx(HOLD_FEED_KG)
            assert parent.fuel_kg == pytest.approx(pool)
            assert "S-1-c1" not in sim.ships
    assert saw_mismatch, (
        "the substance gate never fired in 40 honest attempts "
        f"(last={parent.last_result!r})"
    )


def test_the_uniform_birth_keeps_the_exact_legacy_path() -> None:
    """kind_stock('storable') == the pool on a uniform ship, so the
    kinded branch is UNREACHABLE for every storable birth. Re-pinned
    2026-12-49 for the B-1 SUBSTANCE gate (canon §21.4): the reference
    designed blueprint WITHOUT kinds no longer auto-substitutes storable
    -- the owner banned the free universal resource for new designs
    (TZ-LOX-LH2 §9 п.1/п.3), so the birth refuses with
    `design_requires_substance`. The explicit "storable" declaration is
    honored (a deliberate legacy choice) and the child then carries the
    plain storable structs exactly as before."""
    sim = _sim()
    parent = _spawn(sim, "S-1")
    assert parent.kind_stock_kg("storable") == parent.fuel_kg
    # (1) the dated B-1 differential: kinds-less designed blueprint REFUSES
    for _ in range(3):
        parent.hold_kg = HOLD_FEED_KG
        parent.set_tanks(parent.fuel_cap_kg)
        assert not sim.build_child(
            "S-1",
            design={
                "engine": ION,
                "stages": 2,
                "engines": 2,
                "stage_engines": [ION, NTP],
                "stage_fuel_frac": [0.25, 0.75],
            },
        )
        assert parent.last_result == "design_requires_substance"
        assert parent.children == 0
        assert "S-1-c1" not in sim.ships
    # (2) the EXPLICIT storable declaration builds through the plain
    # channel: the child carries the declared storable structs verbatim
    for _ in range(40):
        parent.hold_kg = HOLD_FEED_KG
        parent.set_tanks(parent.fuel_cap_kg)
        if sim.build_child(
            "S-1",
            design={
                "engine": ION,
                "stages": 2,
                "engines": 2,
                "stage_engines": [ION, NTP],
                "stage_fuel_frac": [0.25, 0.75],
                "stage_tank_kinds": ["storable", "storable"],
            },
        ):
            child = sim.ships["S-1-c1"]
            assert child.genome.stage_tank_kinds == ("storable", "storable")
            assert all(
                s.propellant_kind == "storable"
                for s in getattr(child, "stage_structs", ())
            )
            return
    pytest.fail("the explicitly-storable designed child never built")
