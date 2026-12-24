"""The von Neumann probe as an ENGINEERED BUILD (owner directive 2026-12-04).

Directive: the probe is a >=100 t DRY PAYLOAD machine — a self-replicating
factory, not a cubesat. Its dry mass must be no less than 100 tonnes, and the
ROVER COMPLEMENT is part of that mass (it rides aboard as payload components
and rolls off on landing; see sim.deploy for the mass ledger).

Mass budget (reference 120 t bus, mission: system-scale hops >= 20 km/s):
  engine module        ~18 t   (per-family; scaled with the bus)
  main tank            ~24 t   (hoop-stress sized for the propellant load)
  replicator bay       ~39 t   (smelter, machine shop, printers, assembly
                                cell, QC lab — Spec §3.8/§9-10: the production
                                system rides ON the probe; it is no longer an
                                abstract "depot")
  power                ~12 t   (solar farm + buffer bank; a system-bound
                                factory runs on starlight, class-B)
  rovers aboard         2x3 t  (the working complement; payload components)
  hull closes the rest (margin-allocation practice, as with the rover build)

The build is the DESIGN DOCUMENT of the fleet: build_child charges a child by
THIS component sum (x BUILD_LOSS_FACTOR, the §9.2 production waste), so the
replication mass accounting is derived from hardware, not from a flat constant.

Class-C honest simplification: the validator's power budget is a steady-state
1 AU reference (the replicator plant runs near stars, not in deep transit);
engine burn heat rides the open cycle like every other build here.
"""

from __future__ import annotations

from vnp_sim.engineering.assembly import Assembly
from vnp_sim.engineering.components import (
    ComponentSpec,
    antenna_component,
    battery_component,
    engine_component,
    heat_shield_component,
    radiator_component,
    solar_component,
    star_tracker_component,
    tank_component,
)
from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG
from vnp_sim.engineering.materials import material
from vnp_sim.engineering.production import ARRAY_AREA_REF_M2
from vnp_sim.universe.genome import (
    BUS_KW_MAX,
    PANELS_M2_MAX,
    REACTOR_BLOCK_KG,
    REACTOR_BLOCK_KW,
    REACTOR_BLOCKS_MAX,
    TANK_MATERIAL_DEFAULT,
    TANK_MATERIALS,
)
from vnp_sim.universe.propulsion import (
    BUILD_LOSS_FACTOR,
    ENGINE_CLUSTER_MAX,
    ENGINES,
    FUEL_CAP_KG,
    SHIP_DRY_KG,
)

# --- Design targets (single source for the probe class) ---
PROBE_TOTAL_DRY_KG = SHIP_DRY_KG  # 120 t reference; >= 100 t per the directive
PROBE_PROPELLANT_KG = FUEL_CAP_KG  # 450 t at the reference fuel fraction 1.0
PROBE_TANK_PRESSURE_MPA = 2.0
PROBE_MISSION_DV_KMS = 20.0  # dearest intra-system hop + reserves (class req.)
PROBE_ROVER_COUNT = 2  # the reference complement (heritable via the genome)

# Engine module mass per family -- SINGLE SOURCE: propulsion.Engine's
# `engine_mass_kg` (REALISM slice, owner directive 2026-12-12). One sim module
# is a fixed CLUSTER of real reference engines (RS-25 single engine, 4x NERVA
# pod, 14x NEXT-C wall...), so its dry mass comes from that reference, not
# from a local table. PHYS stage 10 (clusters): a module's thrust is a fixed
# family constant, so its mass is one too -- the old "scaled with the bus"
# filler made a heavier engine with the SAME thrust, which is exactly the
# fictitious physics the honesty audit hunts. A cluster of n modules prints n
# components at this mass and the hull frame closes the rest (a design whose
# budget does not close is refused by the validator).
ENGINE_MODULE_KG = {
    name: eng.engine_mass_kg if eng.engine_mass_kg > 0.0 else 18_000.0
    for name, eng in ENGINES.items()
}

# Reference bus fractions (kg at the 120 t design): everything but the tank
# (physics) and the rover payload (per unit) scales linearly with the bus.
_REF_BUS_KG = {
    "solar": 1_550.0,       # ~700 m2 farm, eta 0.32 -> ~305 kW at 1 AU
    "battery": 8_000.0,     # 2 MWh buffer bank (night-side plant ops)
    "radiator": 2_000.0,    # ~100 m2 -> ~84 kW rejection at 300 K
    "computer": 300.0,      # avionics + fault management
    "sensor": 120.0,        # star tracker (interstellar navigation)
    "antenna": 250.0,      # high-gain link to the fleet
    "heatshield": 6_000.0,  # landing-burn protection
    "furnace": 16_000.0,   # ore smelter + refinery (§9.1-9.2)
    "machine": 9_000.0,    # machine shop: mill/lathe/rolling (§9.4)
    "printer": 5_000.0,    # additive printers (§9.4)
    "manipulator": 6_000.0,  # assembly cell (§9.5)
    "qc": 3_000.0,         # metrology + test equipment (§16)
    "cradle": 1_500.0,     # rover bay: cradles, charge line, dust locks
}
_REF_BUS_TOTAL = sum(_REF_BUS_KG.values())
_REF_ROVER_KG = PROBE_ROVER_COUNT * DRONE_TOTAL_DRY_KG  # 6 t aboard

# --- PHASE 10-4 (TZ-SIM-DEEPENING §3): the component hardware rates --------
# Every number derives from the REFERENCE BUS ITSELF (no new physics):
# - the farm's kg/m2: 1550 kg / 700 m2 (single source: _REF_BUS_KG["solar"]
#   over ARRAY_AREA_REF_M2) -- a design may mount a DIFFERENT AREA and pays
#   exactly this rate per m2;
# - the PMAD's kg/kW: the same farm's kg/kW (1550 kg / 304.9 kW) -- power
#   management is never lighter than its share of generation, so the rate
#   OVER-prices the switchgear (conservative, no invented optimism);
# - the tank shell material: the catalog metals (genome.TANK_MATERIALS);
#   the hoop-stress sizing in tank_component prices the wall per material.
SOLAR_KG_PER_M2 = _REF_BUS_KG["solar"] / ARRAY_AREA_REF_M2
# 2.2143 kg/m2 / 435.52 W/m2 = 0.005083 kg per WATT = 5.083 kg per kW.
BUS_KG_PER_KW = SOLAR_KG_PER_M2 / (0.32 * 1361.0) * 1000.0

# --- N45 (canon 16.2, C-No.2): the ladder's own DISSIPATION book ------------
# The always-on electrical heat the reference probe puts on its bus, W at
# the reference scale. The avionics computer is its own row below; the
# machinery constant is the SUM of the five production lines' heat
# (smelter 40 kW + shop 15 kW + printers 12 kW + assembly 8 kW + qc 2 kW
# -- the rows below are the per-line homes, this sum is the ONE exported
# constant the runtime bus node's baseline reads; no second 77 000
# literal anywhere).
PROBE_AVIONICS_HEAT_W = 600.0
PROBE_MACHINERY_HEAT_W = (
    40_000.0 + 15_000.0 + 12_000.0 + 8_000.0 + 2_000.0
)


def probe_scale(dry_kg: float, rover_count: int) -> float:
    """The design ladder's scale of a craft (canon 16.2; ONE home).

    The same linear ``(dry - rovers) / (120 t - the reference rovers)``
    ``build_vn_probe`` divides its component books by: every bus
    component -- masses, draws, heats, the radiator bank -- scales with
    it. The runtime bus node (engineering/bus_thermal.py) reads THIS
    function so its bank and baseline are the craft's own design book,
    bit-for-bit the assembly the validator checked.
    """
    rover_total = max(0, int(rover_count)) * DRONE_TOTAL_DRY_KG
    return max(0.0, (float(dry_kg) - rover_total)) / (
        PROBE_TOTAL_DRY_KG - _REF_ROVER_KG
    )


def build_vn_probe(
    dry_kg: float = PROBE_TOTAL_DRY_KG,
    # NOTE (night 23, TZ-PHYSICS-FIDELITY §6.1): this DEFAULT is the
    # design-reference family for the assembly-level tests
    # (test_thermal/test_component_design pin a network calibrated around
    # it). Every RUNTIME caller passes the family explicitly (genome);
    # do NOT rely on this default in new code paths.
    engine_name: str = "nuclear-pulse",
    rover_count: int = PROBE_ROVER_COUNT,
    propellant_kg: float = PROBE_PROPELLANT_KG,
    stages: int = 1,
    engines: int = 1,
    stage_engines: tuple[str, ...] = (),
    stage_fuel_frac: tuple[float, ...] = (),
    panels_m2: float = 0.0,
    bus_kw: float = 0.0,
    tank_material: str = TANK_MATERIAL_DEFAULT,
    reactor_blocks: int = 0,
    # B-7 (TZ-CORE-1-VARIANT-B §11, cycle 9): the EXPLICIT cross_feed
    # manifold. Printed ONLY when a DESIGNED stack declares the hardware
    # (False/absent = no component, the legacy blueprint byte-identical);
    # the per-stage reagent kinds ride along because the donor's line is
    # priced on its OWN substance (V-17 REAGENTS) and its own tank scale.
    cross_feed: bool = False,
    stage_tank_kinds: tuple[str, ...] = (),
) -> Assembly:
    """Assemble the probe class for a (genome) design point.

    Bus components scale linearly with the dry target (class-C: mass fractions
    of a design family hold across its size range — documented practice), the
    tank is sized from hoop stress for the propellant load, the rovers ride as
    payload components, and the hull frame closes the budget. A design whose
    budget does not close (hull <= 0) is returned anyway — `validate()` flags
    it, and build_child refuses to print it (firewall I-1: no free mass).

    PHYS stage 10: `engines` mounts a CLUSTER of identical drive modules
    (1..ENGINE_CLUSTER_MAX). Every module is a separate component at the
    family's fixed mass/thrust (thrust is additive, mass is per module) --
    the TWR becomes a design variable the hull budget must pay for.

    Э3 (TZ-MULTISTAGE-TECH §3.4.3): `stage_engines` (one family per stage)
    prints PER-STAGE module components -- each stage mounts `engines` modules
    of ITS family (the hull budget pays every module; a mixed stack is
    honestly heavier than a uniform one). `stage_fuel_frac` rides to the
    Assembly for the per-stage dv verdict. UNIFORM genomes (empty tuples)
    keep the legacy printing byte-identical.

    PHASE 10-4 (TZ-SIM-DEEPENING §3): the COMPONENT design fields mount the
    bus hardware a design chooses. `panels_m2` prints the farm at the EXACT
    area instead of the dry-scaled reference (the hull pays every m2 at
    SOLAR_KG_PER_M2); `bus_kw` mounts the PMAD switchgear (mass at
    BUS_KG_PER_KW) whose rating the validator referees against the farm
    (bus_overrated) and the chain pacing caps against (power = min(farm,
    bus)); `tank_material` prices the hoop-stress wall in the catalog metal
    (the default Ti keeps every legacy number bit-identical). Defaults (0.0
    / Ti) keep the legacy assembly byte-identical.

    PHASE 3-E (TZ-SIM-DEEPENING §11): `reactor_blocks` books the design's
    FISSION power into the bus ledger -- whole SP-100-class units (100 kWe /
    3600 kg each, the conservative end of the program's mass band). The
    block is a COMPONENT: the hull pays its full mass, the validator adds
    its constant rating to the generation (power_deficit / bus_overrated
    referee the SUM), and the fleet pacing + Э8 burn supply draw it from
    the same chain_power_w. Zero blocks = the legacy assembly,
    byte-identical. A fission source is INDEPENDENT of the solar flux --
    the honest all-system electric supply (real NEP hardware class).
    """
    rover_total = rover_count * DRONE_TOTAL_DRY_KG
    scale = probe_scale(dry_kg, rover_count)
    f = _REF_BUS_KG

    # PHASE 10-4: the tank shell material is a DESIGN field (catalog metals
    # only; anything else falls back to the default -- defensive, the same
    # hull-stress sizing prices whichever legal metal is chosen).
    shell = tank_material if tank_material in TANK_MATERIALS else TANK_MATERIAL_DEFAULT
    tank = tank_component(
        "p-tank", propellant_kg, PROBE_TANK_PRESSURE_MPA, material(shell)
    )
    n_eng = max(1, min(ENGINE_CLUSTER_MAX, int(engines)))
    crossfeed_c = None
    if cross_feed and stage_engines and len(stage_engines) == max(1, int(stages)):
        # B-7 (§11 п.4): the manifold prints ONLY on the designed stack
        # that declares it. One helper = one source of truth: the SAME
        # masses stage_structures charges into the stage weights; the
        # component's mass rides the hull budget (hull shrinks; a design
        # that cannot afford its plumbing gets a negative hull and the
        # validator refuses it -- firewall I-1: no free mass).
        from vnp_sim.engineering.components import crossfeed_component

        n_st_cf = max(1, int(stages))
        caps_cf = tuple(
            max(0.0, float(f)) * propellant_kg
            for f in (stage_fuel_frac or ())[:n_st_cf]
        )
        crossfeed_c = crossfeed_component(
            tuple(stage_engines[:n_st_cf]),
            n_eng,
            tuple((stage_tank_kinds or ())[:n_st_cf]),
            caps_cf,
            material(shell),
            bus_kw,
        )
    if stage_engines and len(stage_engines) == max(1, int(stages)):
        # The DESIGNED per-stage stack: stage j mounts its own cluster of the
        # stage's family; the components carry their stage index (the
        # validator groups by it: one family per stage, families may differ).
        n_st = max(1, int(stages))
        engines_c: list[ComponentSpec] = []
        for j, fam in enumerate(stage_engines[:n_st]):
            engines_c.extend(
                engine_component(
                    f"p-engine-s{j + 1}-{i + 1}",
                    fam,
                    ENGINE_MODULE_KG.get(fam, 18_000.0),
                    stage_index=j,
                )
                for i in range(n_eng)
            )
        stage_families: tuple[str, ...] = tuple(stage_engines[:n_st])
        stage_fracs: tuple[float, ...] = stage_fuel_frac
    else:
        engines_c = [
            engine_component(
                f"p-engine-{i + 1}",
                engine_name,
                ENGINE_MODULE_KG.get(engine_name, 18_000.0),
            )
            for i in range(n_eng)
        ]
        stage_families = ()
        stage_fracs = ()
    rovers = [
        ComponentSpec(
            cid=f"p-rover-{i + 1}",
            kind="payload",
            label="industrial rover (research-drone build) aboard",
            material=material("Al-6061-T6"),
            mass_kg=DRONE_TOTAL_DRY_KG,
            temp_min_c=-100.0,
            temp_max_c=90.0,
        )
        for i in range(rover_count)
    ]
    # PHASE 10-4: the DESIGNED farm prints at the EXACT area (defensive
    # clamps keep the bounds even for direct construction); the hull pays
    # every m2 at SOLAR_KG_PER_M2 instead of the dry-scaled reference mass.
    panels_eff = max(0.0, min(float(panels_m2), PANELS_M2_MAX))
    if panels_eff > 0.0:
        solar_c = solar_component(
            "p-solar", panels_eff, 0.32, panels_eff * SOLAR_KG_PER_M2
        )
    else:
        solar_c = solar_component("p-solar", 700.0 * scale, 0.32, f["solar"] * scale)
    # The PMAD switchgear: mass at BUS_KG_PER_KW, its rating rides in
    # `extra` for the validator (bus_overrated) and the fleet pacing
    # (chain_power_w caps at the rating). Zero own draw: the switchgear
    # loss rides the conservative rates (class-B, documented).
    bus_eff = max(0.0, min(float(bus_kw), BUS_KW_MAX))
    pmad_c = None
    if bus_eff > 0.0:
        pmad_c = ComponentSpec(
            cid="p-pmad", kind="computer", label="power bus (PMAD switchgear)",
            material=material("Copper-C110"), mass_kg=bus_eff * BUS_KG_PER_KW,
            power_draw_w=0.0, heat_w=0.0,
            temp_min_c=-60.0, temp_max_c=110.0,
            extra={"bus_rating_w": bus_eff * 1000.0},
        )
    # PHASE 3-E: the BOOKED fission blocks. One component carries the whole
    # reactor complement (discrete units of the SAME class, one ledger):
    # the mass is the full SP-100-class hardware (reactor + shield +
    # conversion + radiators ride the single-source rate), the constant
    # rating rides in `extra` for the validator (the SUM farm+reactor
    # referees bus_overrated / power_deficit) and the fleet pacing. Zero
    # own draw/heat: the conversion losses and rejection ride INSIDE the
    # block rate (class-B, documented) -- the same pattern as the PMAD.
    reactor_n = max(0, min(REACTOR_BLOCKS_MAX, int(reactor_blocks)))
    reactor_c = None
    if reactor_n > 0:
        reactor_c = ComponentSpec(
            cid="p-reactor", kind="reactor",
            label="SP-100-class fission power block(s), 100 kWe each",
            material=material("Steel-304"),
            mass_kg=reactor_n * REACTOR_BLOCK_KG,
            power_draw_w=0.0, heat_w=0.0,
            temp_min_c=-80.0, temp_max_c=350.0,
            extra={
                "reactor_rating_w": reactor_n * REACTOR_BLOCK_KW * 1000.0,
                "reactor_blocks": reactor_n,
            },
        )
    fixed: list[ComponentSpec] = [
        *engines_c,
        tank,
        solar_c,
        battery_component("p-battery", 2_000.0 * scale, f["battery"] * scale),
        *(() if pmad_c is None else (pmad_c,)),
        *(() if reactor_c is None else (reactor_c,)),
        *(() if crossfeed_c is None else (crossfeed_c,)),
        radiator_component("p-radiator", 100.0 * scale, f["radiator"] * scale),
        ComponentSpec(
            cid="p-computer", kind="computer", label="avionics + fleet fault mgmt",
            material=material("SiC-ceramic"), mass_kg=f["computer"] * scale,
            power_draw_w=PROBE_AVIONICS_HEAT_W * scale,
            heat_w=PROBE_AVIONICS_HEAT_W * scale,
            temp_min_c=-40.0, temp_max_c=85.0,
        ),
        star_tracker_component("p-nav", f["sensor"] * scale),
        antenna_component("p-antenna", f["antenna"] * scale, gain_dbi=34.0),
        heat_shield_component("p-shield", f["heatshield"] * scale),
        # --- the replicator bay (§3.8): production rides ON the probe ---
        ComponentSpec(
            cid="p-smelter", kind="furnace", label="ore smelter + refinery",
            material=material("Steel-304"), mass_kg=f["furnace"] * scale,
            power_draw_w=400_000.0 * scale, heat_w=40_000.0 * scale,
            temp_min_c=-80.0, temp_max_c=1_400.0,
        ),
        ComponentSpec(
            cid="p-shop", kind="machine", label="machine shop (mill/lathe/roll)",
            material=material("Steel-304"), mass_kg=f["machine"] * scale,
            power_draw_w=150_000.0 * scale, heat_w=15_000.0 * scale,
            temp_min_c=-60.0, temp_max_c=300.0,
        ),
        ComponentSpec(
            cid="p-printers", kind="printer", label="additive printer bank",
            material=material("Al-6061-T6"), mass_kg=f["printer"] * scale,
            power_draw_w=120_000.0 * scale, heat_w=12_000.0 * scale,
            temp_min_c=-40.0, temp_max_c=200.0,
        ),
        ComponentSpec(
            cid="p-assembly", kind="manipulator", label="assembly cell + gantry",
            material=material("Steel-304"), mass_kg=f["manipulator"] * scale,
            power_draw_w=80_000.0 * scale, heat_w=8_000.0 * scale,
            temp_min_c=-60.0, temp_max_c=150.0,
        ),
        ComponentSpec(
            cid="p-qc", kind="computer", label="metrology + test lab (§16)",
            material=material("SiC-ceramic"), mass_kg=f["qc"] * scale,
            power_draw_w=20_000.0 * scale, heat_w=2_000.0 * scale,
            temp_min_c=-40.0, temp_max_c=85.0,
        ),
        ComponentSpec(
            cid="p-cradle", kind="cargo", label="rover bay: cradles + charge line",
            material=material("Al-6061-T6"), mass_kg=f["cradle"] * scale,
            cargo_cap_kg=rover_total,
        ),
        *rovers,
    ]
    hull_mass = dry_kg - sum(c.mass_kg for c in fixed)
    hull = ComponentSpec(
        cid="p-hull", kind="hull", label="load-carrying frame + panels",
        material=material("Al-6061-T6"), mass_kg=hull_mass,
        temp_min_c=-100.0, temp_max_c=90.0,
    )
    return Assembly(
        name="vn-probe",
        components=[hull, *fixed],
        mission_dv_kms=PROBE_MISSION_DV_KMS,
        propellant_kg=propellant_kg,
        payload_kg=0.0,  # rovers ride as components; cargo rides in the hold
        stages=max(1, int(stages)),
        stage_families=stage_families,
        stage_fuel_frac=stage_fracs,
        extra_checks={"landing": True, "comms": True, "interstellar": True,
                      "survey": True,
                      # B-7: the manifold claim -- the validator refuses it
                      # on any stack that has no inter-stage plumbing.
                      "cross_feed": bool(cross_feed)},
    )


def probe_build_cost_kg(
    dry_kg: float,
    engine_name: str = "nuclear-pulse",
    rover_count: int = PROBE_ROVER_COUNT,
    propellant_kg: float = PROBE_PROPELLANT_KG,
    stages: int = 1,
    engines: int = 1,
    stage_engines: tuple[str, ...] = (),
    stage_fuel_frac: tuple[float, ...] = (),
) -> float:
    """Ore price of one probe: its COMPONENT SUM x the §9.2 production loss.

    This is the honest replication price (owner directive 2026-12-04): the
    child is the sum of its component masses (the assembly guarantees the sum
    equals the dry target when the budget closes) times the production-loss
    factor — swarf, slag and failed prints. It replaces the old flat 240 kg
    "print" that conjured a 500 kg bus + a free 300 kg rover out of nowhere.
    """
    build = build_vn_probe(
        dry_kg, engine_name, rover_count, propellant_kg, stages, engines,
        stage_engines, stage_fuel_frac,
    )
    return build.dry_mass_kg * BUILD_LOSS_FACTOR


__all__ = [
    "ENGINE_MODULE_KG",
    "PROBE_MISSION_DV_KMS",
    "PROBE_PROPELLANT_KG",
    "PROBE_ROVER_COUNT",
    "PROBE_TOTAL_DRY_KG",
    "build_vn_probe",
    "probe_build_cost_kg",
]
