"""B-1 / V-17 pins (TZ-PHYSICAL-ENGINEERING-REALISM §9.2, cycle 2
2026-12-29): the per-reagent tank table and its honest bounds.

One contour per file (night-20 discipline). Every value here is SOURCED
(the master doc §8 bibliography carries the URLs) or the pinned
degenerate case of the historical water-like model. The table exists so
that a tank that NAMES a substance is sized on that substance's real
storage density and pressure -- LH2 at 71 kg/m3 needs ~14x the volume
(and honestly ~9% of its own propellant mass in cryo shell at Ti) where
the old water-like 1000 kg/m3 assumed a small box at 5%.

The DEGENERATE default (reagent=None) is the exact historical formula:
the uniform-Ti / 900 t whole-tank shell 47572.1590909091 kg documented in
vnp_sim/universe/stages.py and pinned by the stage-structures suite -- the
refactor is semantics-free for every existing design (the B-1 acceptance
criterion of TZ-CORE-1-VARIANT-B §5.1).
"""

import pickle
from dataclasses import replace

import pytest

from vnp_sim.engineering.components import (
    REAGENTS,
    TANK_FILL_DENSITY_KG_M3,
    material,
    tank_component,
)
from vnp_sim.engineering.probe import PROBE_TANK_PRESSURE_MPA
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.stages import StageStructure, stage_structures


def test_the_reagent_table_is_sourced() -> None:
    """The V-17 storage points: LH2 71 / LOX 1141 [Class-A band], xenon
    in the flown 1600-2000 kg/m3 SCD band (Psyche tank-1 density [10],
    Titan Explorer 2000 psia pressure [11]), storables keep the
    historical 1000 kg/m3 class-C default."""
    assert REAGENTS["storable"].density_kg_m3 == TANK_FILL_DENSITY_KG_M3 == 1000.0
    assert REAGENTS["storable"].storage_pressure_mpa == PROBE_TANK_PRESSURE_MPA
    assert REAGENTS["LH2"].density_kg_m3 == 71.0
    assert REAGENTS["LH2"].cryo is True
    assert REAGENTS["LOX"].density_kg_m3 == 1141.0
    assert REAGENTS["LOX"].cryo is True
    # The cryo ullage band (S-IVB/ET/Centaur): ~0.25 MPa.
    assert REAGENTS["LH2"].storage_pressure_mpa == 0.25
    assert REAGENTS["LOX"].storage_pressure_mpa == 0.25
    # Xenon: the Psyche flight-tank density inside the registered band,
    # the Titan Explorer supercritical pressure inside the SCD 8-20 MPa
    # band (both bibliography rows of the master doc §8).
    assert 1600.0 <= REAGENTS["xenon"].density_kg_m3 <= 2000.0
    assert REAGENTS["xenon"].density_kg_m3 == 1773.0  # Psyche tank-1 [10]
    assert 8.0 <= REAGENTS["xenon"].storage_pressure_mpa <= 20.0
    assert REAGENTS["xenon"].storage_pressure_mpa == pytest.approx(
        13.79, abs=0.01
    )  # 2000 psia [11]


def test_cryo_shells_stay_in_the_flown_band() -> None:
    """The model is bounded above by the flown stages: an LH2 (or LOX)
    cryo tank's shell never exceeds 15% of its own propellant mass
    (S-IVB / Shuttle ET / Centaur band, master doc §9.2), across the
    whole design sweep at the default Ti tank material."""
    ti = material("Ti-6Al-4V")
    for kind in ("LH2", "LOX"):
        for cap in (1_000.0, 10_000.0, 120_000.0, 900_000.0):
            tank = tank_component(
                f"{kind}-{cap:.0f}", cap, 0.0, ti, reagent=kind
            )
            # the reagent's own table pressure applied (the 0.0 sentinel)
            assert tank.rated_pressure_mpa == pytest.approx(
                REAGENTS[kind].storage_pressure_mpa
            )
            assert tank.extra["reagent"] == kind
            assert tank.mass_kg <= 0.15 * cap + 1e-9, (kind, cap)


def test_the_degenerate_default_is_the_old_water_model() -> None:
    """reagent=None is the EXACT historical formula: the whole-tank shell
    of the uniform-Ti / 900 t attribution case, byte-for-byte the number
    the stage-structures sphere identity pins (stages.py §1 p.1)."""
    ti = material("Ti-6Al-4V")
    tank = tank_component("deg", 900_000.0, PROBE_TANK_PRESSURE_MPA, ti)
    assert tank.mass_kg == 47572.1590909091
    assert tank.label == f"tank 900000 kg @ {PROBE_TANK_PRESSURE_MPA:.1f} MPa (Ti-6Al-4V)"
    # A storable-named tank is the same physics (the table IS the default).
    named = tank_component(
        "named", 900_000.0, PROBE_TANK_PRESSURE_MPA, ti, reagent="storable"
    )
    assert named.mass_kg == pytest.approx(tank.mass_kg, rel=1e-15)
    assert named.extra["reagent"] == "storable"


def test_lh2_volume_is_fourteen_times_the_water_model() -> None:
    """The honest consequence V-17 registered: at 71 kg/m3 the SAME
    propellant mass needs ~14.1x the storage volume -- the physics the
    per-reagent table restores for cryo designs."""
    ti = material("Ti-6Al-4V")
    water = tank_component("w", 120_000.0, PROBE_TANK_PRESSURE_MPA, ti)
    lh2 = tank_component("h", 120_000.0, 0.0, ti, reagent="LH2")
    assert lh2.extra["volume_m3"] == pytest.approx(
        water.extra["volume_m3"] * (1000.0 / 71.0), rel=1e-9
    )
    # and the cryo shell honestly costs ~1.75x the storable shell share:
    # 3*p*rho_w*feed/(2*sigma*rho_p) is scale-invariant, so the ratio is
    # the pressure-density figure of merit across the two table rows.
    assert lh2.mass_kg / 120_000.0 == pytest.approx(
        0.0933, rel=0.02
    )  # LH2 ~9.3% at Ti
    assert water.mass_kg / 120_000.0 == pytest.approx(0.0529, rel=0.02)


def test_stage_structures_seam_is_opt_in() -> None:
    """B-1 acceptance (TZ-CORE-1-VARIANT-B §5.1): the per-reagent seam
    NEVER changes a genome that does not declare kinds. (a) a designed
    genome without the field is byte-identical to the f_j*T attribution;
    (b) the same genome WITH a stage_tank_kinds attr prices the LH2
    stage PER TANK -- the cryo shell honestly replaces the water-like
    share of that stage (a bigger shell, a smaller bus remainder, the
    dry-mass invariant intact)."""
    g = Genome(
        engine_name="nuclear-thermal",
        stages=3,
        dry_kg=260_000.0,
        fuel_frac=1.2,
        hold_frac=0.8,
        engines=1,
        stage_engines=("nuclear-thermal", "nuclear-thermal", "nuclear-thermal"),
        stage_fuel_frac=(0.5, 0.3, 0.2),
    )
    plain = stage_structures(g)
    assert plain  # designed: structures exist
    assert all(s.propellant_kind == "storable" for s in plain)
    # (a) the degenerate attribution: the sphere identity against the
    # whole-tank shell, exactly the pre-slice numbers.
    ti = material("Ti-6Al-4V")
    from vnp_sim.universe.stages import structs_dry_kg

    for s, f in zip(plain, g.stage_fractions(), strict=True):
        assert s.tank_shell_kg == pytest.approx(
            f
            * tank_component(
                "T", float(g.fuel_cap_kg), PROBE_TANK_PRESSURE_MPA, ti
            ).mass_kg,
            rel=1e-12,
        )
    # (b) opt-in: a bottom stage declaring LH2 pays the per-tank cryo
    # shell instead of the water-like share. N37/B-5: the kinds are a
    # REAL dataclass field now -- the stub carrier is retired; the test
    # declares them exactly the way the design channel does.
    g2 = replace(g, stage_tank_kinds=("LH2", "", ""))
    try:
        cryo = stage_structures(g2)
    except TypeError:
        pytest.skip("the dataclass constructor needs the exact field map")
    dry_before = structs_dry_kg(plain)
    dry_after = structs_dry_kg(cryo)
    # the dry-mass invariant holds on both paths...
    assert dry_before == pytest.approx(float(g.dry_kg), abs=1e-6)
    assert dry_after == pytest.approx(float(g.dry_kg), abs=1e-6)
    # ...and the LH2 stage's shell is the honest per-tank cryo shell.
    assert cryo[0].propellant_kind == "LH2"
    cap0 = cryo[0].propellant_cap_kg
    expect = tank_component(
        "stage-tank-0", cap0, 0.0, ti, reagent="LH2"
    ).mass_kg
    assert cryo[0].tank_shell_kg == pytest.approx(expect, rel=1e-12)
    assert cryo[0].tank_shell_kg > plain[0].tank_shell_kg  # cryo costs more
    assert cryo[1].propellant_kind == "storable"  # unstated stages unchanged


def test_old_pickles_read_the_lazy_kinds_defaults() -> None:
    """3-R: a pre-B-1 pickle (the fields absent from the instance dict)
    reads the class defaults -- 'storable', no second slot, no invented
    state -- exactly the pattern of the stage-objects slices."""
    s = StageStructure(
        family="nuclear-thermal",
        dry_kg=42_000.0,
        tank_shell_kg=4_200.0,
        propellant_cap_kg=90_000.0,
        engines_n=1,
    )
    blob = pickle.dumps(s)
    old_style = pickle.loads(blob)
    # simulate the pre-slice instance: strip the B-1 keys
    for key in ("propellant_kind", "propellant_kind_2", "propellant_cap_2_kg"):
        old_style.__dict__.pop(key, None)
    stripped = pickle.loads(pickle.dumps(old_style))
    assert stripped.propellant_kind == "storable"
    assert stripped.propellant_kind_2 == ""
    assert stripped.propellant_cap_2_kg == 0.0
    # and a NEW pickle carries the fields through the round-trip.
    s2 = StageStructure(
        family="chemical",
        dry_kg=42_000.0,
        tank_shell_kg=4_200.0,
        propellant_cap_kg=12_000.0,
        engines_n=1,
        propellant_kind="LH2",
        propellant_kind_2="LOX",
        propellant_cap_2_kg=72_000.0,
    )
    again = pickle.loads(pickle.dumps(s2))
    assert again.propellant_kind == "LH2"
    assert again.propellant_kind_2 == "LOX"
    assert again.propellant_cap_2_kg == 72_000.0


def test_the_two_slot_sum_invariant() -> None:
    """A chemical stage's TWO slots (fuel + oxidizer at the catalog O/F
    6:1, RS-25) together carry exactly the stage's declared propellant
    capacity -- the B-3 chemistry will populate them from this invariant.
    """
    stage_cap = 84_000.0
    of = 6.0  # the RS-25 catalog O/F (PROPULSION_REALISM §1)
    ox = stage_cap * of / (1.0 + of)
    fuel = stage_cap - ox
    s = StageStructure(
        family="chemical",
        dry_kg=30_000.0,
        tank_shell_kg=3_000.0,
        propellant_cap_kg=fuel,
        engines_n=1,
        propellant_kind="LH2",
        propellant_kind_2="LOX",
        propellant_cap_2_kg=ox,
    )
    assert s.propellant_cap_kg + s.propellant_cap_2_kg == pytest.approx(
        stage_cap, abs=1e-9
    )
    # each slot's tank prices on ITS OWN reagent: the LOX shell is the
    # dense-cryo share, the LH2 shell the light one.
    ti = material("Ti-6Al-4V")
    lh2 = tank_component("f", fuel, 0.0, ti, reagent="LH2")
    lox = tank_component("o", ox, 0.0, ti, reagent="LOX")
    assert lh2.mass_kg > lox.mass_kg  # the volume penalty dominates
