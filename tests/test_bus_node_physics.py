"""N45-S1 (night 45): the RED-side test matrix of the "C-No.2 RUNTIME BUS
TEMPERATURE NODE" batch -- the bus stops being a held 280 K design constant
and becomes a LIVE node: a pure function of the books the ship already
carries (dry mass, rover complement, genome hardware, the ONE power book),
plus the derived drive-waste member of the electric families and the
burn-window gate that refuses an overhot radiator bank.

Contract source (authoritative, fixed BEFORE the core; commit a38fb85):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 16 -- the gate (16.1), the
node model (16.2), the derived burn-waste member (16.3), the q_par consumer
(16.4), the observability keys (16.5 -- S2's half), the anchor expectations
(16.6), the numeric pins (16.7) and THE PIN LIST 16.9 N45-S1 (a)-(j).  The
kernel core is written IN PARALLEL by the main agent; this matrix documents
the CONTRACT and must fail against the current kernel for the EXPECTED
reasons (the test_cluster_burn_unification.py / test_cryo_drift.py /
test_cryo_route_hours.py precedent: the matrix lands BEFORE the core, the
core greens it).

The doctrine the batch pins (section 16, one honest book per slice):

  - 16.2: the node is a PURE FUNCTION, no Ship fields, no pickle migration.
    The radiator bank IS the ladder's own p-radiator (A = 100 x scale, the
    probe.py scale over the rover complement); the baseline heat is the
    ladder's own component literals (600 W avionics at duty 1.0 plus
    77 kW of machinery at DUTY_PAYLOAD 0.35 -> 27 550 W per scale 1.0)
    read through NEW one-source exports on probe.py; SP-100 blocks do NOT
    load the bus (their ~2 MW thermal rides inside REACTOR_BLOCK_KG -- the
    bus sees only consumed kWe); the solver is the SCHOOL's bisection
    (thermal._solve_bus_temp_k, 60 steps, emissivity 0.92 two-sided, sink
    2.7 K); the thermostat holds T_BUS_K = 280 K (cryo.py's existing
    design point) with heaters priced from the ONE power book
    (production.chain_power_w: farm + aged reactor blocks, PMAD-capped);
    overhot := t_bus_k > BUS_HOT_K = 333.15 K (60 C -- the radiator bank's
    own temp_max).
  - 16.3: the burn-window member -- alive modules x (P_module x 1000 -
    F_module x v_e / 2), clamped at zero; families with power_kw = 0 read
    EXACTLY 0.0 (bit-identical paths).  For the electric-ion catalog row
    (P 96.6 kW, F 3.30 N, v_e 41 100 m/s) that is eta_jet 0.702 and
    28 785 W per module.  burn_overhot gates the burn window BEFORE fuel
    pricing: bus_node(ship, station flux, live_draw_w = waste x theta).
  - 16.4: the ONE consumer -- cryo.tank_heat_w grows the bus_k keyword with
    the 280 K constant default (every legacy call byte-identical); the
    CALLERS thread the live node (S1 pins the keyword and the default;
    S2 pins the wiring).
  - 16.1: VON_BUS_THERM, default ON; "0" is the differential escape hatch.
    Under BUS_THERM False the burn gate returns False always and the
    consumers fall back to the 280 K constant -- the fallback's wiring
    point is the CALLER, not bus_node.

The exact pinned API (the names the core must land; every new module name
is touched through the lazy `_bus()` accessor, the new probe.py exports
through plain attribute reads and the new cryo keyword through plain
keyword calls, so this FILE collects cleanly against the pre-core kernel):

  module vnp_sim.engineering.bus_thermal (NEW):
    BUS_THERM: bool -- the owner gate, env VON_BUS_THERM, default ON
    BUS_HOT_K: float = 333.15 -- the radiator bank's own temp_max (60 C)
    @dataclass class BusNode -- fields t_bus_k, t_natural_k, heat_w,
      rad_area_m2, heater_w, heater_ok, overhot
    bus_scale(ship) -> float -- the ladder scale over the ship's OWN genome
      rover_count (int(getattr(genome, "rover_count", PROBE_ROVER_COUNT)))
    bus_rad_area_m2(ship) -> float -- exactly 100.0 * bus_scale(ship)
    bus_baseline_heat_w(ship) -> float -- (PROBE_AVIONICS_HEAT_W +
      PROBE_MACHINERY_HEAT_W * DUTY_PAYLOAD) * bus_scale(ship)
    bus_node(ship, flux_w_m2, live_draw_w=0.0) -> BusNode -- t_natural =
      thermal._solve_bus_temp_k(baseline + live_draw, A); heater_w =
      max(0.0, rejection_at(280, A) - rejection_at(t_natural, A));
      heater_ok = heater_w <= chain_power_w(ship, flux) + 1e-9;
      t_bus_k = max(t_natural, 280.0) if heater_ok else t_natural
    burn_waste_w(ship, stage) -> float -- the firing-set walk
      electric_burn_demand_w paces (stage None = whole attached cluster,
      an index = that stage alone)
    burn_overhot(ship, stage, theta, flux_w_m2) -> bool -- the burn gate;
      owns the theta clamp max(0.0, min(1.0, theta)); demand <= 0 -> False
  module vnp_sim.engineering.probe (extends):
    PROBE_AVIONICS_HEAT_W = 600.0, PROBE_MACHINERY_HEAT_W = 77_000.0 --
    the ladder's own component literals, one source (the ladder reads them)
  module vnp_sim.engineering.cryo (extends):
    tank_heat_w(area_m2, t_sat_k, flux_w_m2, bus_k: float = T_BUS_K) --
    the parasitic term reads bus_k instead of T_BUS_K; the default keeps
    every existing caller byte-identical

Dated integration reconciliations (KNOWN before the core lands -- part of
the contract's honest doctrine; this matrix is written so they land green
in ONE pass):

  1. Canon 16.7's rounded figures are BANDS around the school's exact
     closed forms: t_nat(baseline) = 226.685 K (the canon's "226.9"),
     heater = 36 580.07 W (the canon's "36 581").  The CLOSED FORM is the
     primary pin (rel 1e-6); the canon figures are loose bands (0.35 K for
     226.9, 2 W per scale 1.0 for 36 581, 0.5 K for the cluster
     temperatures -- the canon's own 300.1 K sits 0.44 K under the
     school's 300.54 K at theta 0.5, the widest gap).
  2. The heater reads rejection_at(280, A) - rejection_at(t_nat on the
     TOTAL heat incl. live_draw), clamped >= 0: a bus already hotter than
     280 K reads heater EXACTLY 0.0 (and needs no power to "hold" it).
  3. burn_overhot owns the theta clamp internally: theta > 1 is the full
     waste, theta <= 0 is the baseline only.
  4. The scale-1 hull of the 4-module pins: dry 120 000 kg with rover_count
     2 (DRONE_TOTAL_DRY_KG 6 000 kg PER rover -> scale exactly 1.0); the
     1.5-scale rescue hull: dry 174 000 kg.

Honest red/green table (verified on the pre-batch HEAD a38fb85, command:
`.venv/bin/python -m pytest tests/test_bus_node_physics.py -q` -- 25
tests, 1 passed, 24 failed, every failure for its expected reason; the
dot stream reads "FFFFFFFFF.FFFFFFFFFFFFFFF" at 100% and the sandbox
kill eats the trailing count line itself, the N43/N44 precedent):

    (a) RED   -- test_s1_a_node_area_equals_the_ladder_p_radiator /
                 test_s1_a_degenerate_scale_clamps_at_the_rover_floor:
                 ModuleNotFoundError: No module named
                 'vnp_sim.engineering.bus_thermal' (the ladder halves --
                 build_vn_probe's p-radiator areas against this file's own
                 hand scale -- run and pass today; the node's own area
                 accessor is the missing name).
    (b) RED   -- test_s1_b_baseline_heat_is_the_ladder_literals:
                 AttributeError: module 'vnp_sim.engineering.probe' has no
                 attribute 'PROBE_AVIONICS_HEAT_W' (the ladder's component
                 literals 600/77 000 x scale are green today; the one-source
                 exports and the node's baseline accessor are the missing
                 names).
    (b) RED   -- test_s1_b_scale_invariance_of_the_natural_temperature:
                 ModuleNotFoundError (the node call; the invariance itself
                 is arithmetic: heat and area are both linear in scale).
    (c) RED   -- test_s1_c_block_ship_holds_280k_at_any_flux /
                 test_s1_c_sp100_blocks_do_not_load_the_bus:
                 ModuleNotFoundError (the ONE-power-book oracle
                 chain_power_w -- 100 kW at zero flux from a fresh block
                 ledger -- is green today and runs first).
    (d) RED   -- test_s1_d_farm_ship_holds_on_light_loses_in_the_dark /
                 test_s1_d_farm_threshold_sits_near_2_9_au /
                 test_s1_d_pmad_cap_and_the_supply_tie_grace:
                 ModuleNotFoundError (the flux -> heater_ok wiring is the
                 node's missing half; the farm/PMAD supply arithmetic is
                 chain_power_w's own, green today).
    (e) GREEN -- test_s1_e_school_anchor_stays_green: the school's own
                 constants and closed forms (thermal's 0.92/2.7 bisection,
                 cryo's 280 K, the ion catalog row, the ladder's 100 m2
                 bank at scale 1, the 100 kW fresh block supply) -- the
                 anchor fence that must STAY green when the core lands.
    (e) RED   -- test_s1_e_natural_temperature_closed_form_and_band /
                 test_s1_e_heater_demand_closed_form_band_and_hot_clamp /
                 test_s1_e_bus_hot_k_constant_and_the_strict_boundary /
                 test_s1_e_flux_only_feeds_the_power_book:
                 ModuleNotFoundError (BUS_HOT_K/BUS_THERM/BusNode and the
                 node itself are the missing names; the school numbers the
                 bands sit on are green in the anchor test).
    (f) RED   -- test_s1_f_waste_member_manual_pin /
                 test_s1_f_dead_modules_fire_nothing /
                 test_s1_f_power_kw_zero_families_read_exactly_zero /
                 test_s1_f_waste_clamps_at_zero_for_overjet_family:
                 ModuleNotFoundError (the demand walk electric_burn_
                 demand_w -- the green oracle inside -- paces the waste
                 member; the member itself is the missing name).
    (g) RED   -- test_s1_g_burn_gate_refuses_the_four_module_cluster /
                 test_s1_g_scale_rescue_carries_the_same_cluster /
                 test_s1_g_theta_softening_and_the_clamp:
                 ModuleNotFoundError (burn_overhot is the missing name; the
                 4-module cluster's 386 400 W demand oracle is green today).
    (h) RED   -- test_s1_h_gate_off_burn_gate_and_the_280_constant /
                 test_s1_h_gate_env_wiring_default_on:
                 ModuleNotFoundError (the BUS_THERM gate attribute and
                 burn_overhot are the missing names; cryo's 280 K constant
                 half is green today).
    (i) RED   -- test_s1_i_node_is_pure_repeat_identical_seven_fields:
                 ModuleNotFoundError (the node record is the missing name;
                 post-landing the node must write NOTHING on Ship and the
                 record must carry exactly the seven pinned fields).
    (j) RED   -- test_s1_j_tank_heat_w_threads_bus_k: TypeError:
                 tank_heat_w() got an unexpected keyword argument 'bus_k'
                 (the default-call half above it -- today's 280 K parasitic
                 term, deep space nulls the MLI term -- is green today and
                 must STAY green post-core, byte-identical).

Oracle discipline: every number is either the kernel's own pure function
(thermal._solve_bus_temp_k / thermal.rejection_at, production.
chain_power_w, Ship.electric_burn_demand_w / stage_alive_modules,
probe.build_vn_probe) or THIS file's independent hand formula written
straight from canon 16.2-16.7 with the canon's constants typed here
(_H_* below) and cross-checked against the kernel's single homes in the
(e) green anchor.  Deterministic pure fixtures only: no RNG, no clocks,
no network, fresh zero-hour reactor/module ledgers (factor 1.0).

Registered ambiguities of the contract and the resolutions pinned here:

  1. Canon 16.2's heater line reads "rejection_at(280, A) - rejection_at
     (t_nat, A)" without saying WHICH heat drives t_nat; resolution: t_nat
     is the node's natural temperature of the TOTAL heat incl. live_draw
     (reconciliation 2 above) -- a bus already hotter than 280 K reads
     heater EXACTLY 0.0 (pinned in the (e) heater test).
  2. Canon 16.3 writes "live_draw_w = waste x theta" with no clamp;
     resolution: burn_overhot owns max(0.0, min(1.0, theta)) internally
     (reconciliation 3 above; pinned in the (g) theta test).
  3. The zero-scale degenerate (canon 16.2's own max(0.0, ...) clamp can
     reach scale 0.0) is not assigned node outputs anywhere in section 16;
     the school's solver documents a saturating 1500 K "no radiator"
     report.  Resolution: the scale/area/baseline zeros are pinned exactly
     (the formula is frozen), the node's outputs on a zero-area bank are
     deliberately NOT pinned by S1 -- no spawnable hull is lighter than
     its rover complement, and the consumer fences are S2's half.
  4. Canon 16.2's scale names "rover_count" without a home; resolution:
     the pinned formula reads the SHIP's OWN genome with the
     PROBE_ROVER_COUNT default and an int() cast (pinned in the (a)
     degenerate test, genomeless and float-count cases included).
  5. probe.py's own mass-budget docstring says "rovers aboard 2x3 t" and
     the _REF_ROVER_KG line is commented "6 t aboard", but the CODE books
     DRONE_TOTAL_DRY_KG = 6 000 kg PER rover (the drone module's single
     source), so _REF_ROVER_KG = 12 000 kg and the scale denominator is
     108 000 kg.  Resolution: the matrix pins the CODE (the contract's
     own 174 000 kg -> scale 1.5 closes only with 6 t per rover); the
     stale comments are a kernel-documentation residue, not physics.
  6. Canon 16.9 (h) "VON_BUS_THERM=0 -> the 280 K constant everywhere":
     for S1 the fallback's wiring point is the CALLER, not bus_node --
     pinned as burn_overhot's always-False under the gate PLUS
     tank_heat_w's DEFAULT bus_k staying exactly cryo.T_BUS_K (the
     consumer passes the live node explicitly; the default never goes
     live).  The observation-key fences are S2's test_bus_consumers.py.
"""

from __future__ import annotations

import dataclasses
import importlib
from types import SimpleNamespace

import pytest

from vnp_sim.core.si import SIGMA
from vnp_sim.engineering import cryo, probe, thermal
from vnp_sim.engineering.assembly import DUTY_AVIONICS, DUTY_PAYLOAD
from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG
from vnp_sim.engineering.fleet_design import SOLAR_CONSTANT_W_M2
from vnp_sim.engineering.production import ARRAY_ETA, chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import ENGINES, Engine
from vnp_sim.universe.sim import Ship
from vnp_sim.universe.stages import StageStructure

# NOTE (RED discipline): vnp_sim.engineering.bus_thermal is a NEW kernel
# module, written IN PARALLEL with this matrix.  It is touched ONLY through
# the lazy `_bus()` accessor inside the tests, so this file imports cleanly
# against the pre-core kernel and every pin fails for its own expected
# reason (ModuleNotFoundError), never for an ImportError of this file.  The
# NEW probe.py exports are plain attribute reads on an EXISTING module
# (AttributeError at test time) and the NEW cryo keyword is a plain keyword
# call on an EXISTING function (TypeError at test time) -- the same
# N43/N44 discipline.

# ------- the canon's own constants, typed independently (16.2-16.7) ------
_H_RAD_EMISSIVITY = 0.92  # two-sided radiator emissivity (the school's own)
_H_SINK_K = 2.7  # cosmic microwave background (the school's own sink)
_H_Q_PAR_W_M2 = 0.15  # bus parasitics band, design point (cryo 14.4)
_H_DT_PAR_K = 260.0  # the parasitic band's reference drop (cryo 14.4)
_H_LH2_TSAT_K = 20.3  # LH2 saturation at the 0.25 MPa ullage band
_H_DUTY_PAYLOAD = 0.35  # assembly.py's own plant duty factor

ION = "electric-ion"
NTP = "nuclear-thermal"
CHEM = "chemical"
SAIL = "solar-sail"

# The crafted hulls of the 4-module pins (reconciliation 4): rover_count 2
# x DRONE_TOTAL_DRY_KG 6 000 kg -> the scale denominator is 108 000 kg.
SCALE1_DRY_KG = 120_000.0  # bus_scale exactly 1.0 (the 100 m2 bank)
SCALE15_DRY_KG = 174_000.0  # bus_scale exactly 1.5 (the 150 m2 bank)
# An ion module past its fail threshold: 1.5 x rated 150e6 s (dead hardware).
DEAD_ION_S = 1.5 * 150_000_000.0
# The canon's own hand pins (16.3/16.7), typed here and cross-checked
# against the catalog row in the (f)/(e) tests:
WASTE_PER_ION_MODULE_W = 96_600.0 - 3.30 * 41_100.0 / 2.0  # 28 785 W
BASELINE_SCALE1_W = 600.0 + 77_000.0 * _H_DUTY_PAYLOAD  # 27 550 W


def _bus():
    """The parallel-in-flight core module (canon 16): imported INSIDE the
    tests so the file collects cleanly against the pre-core kernel (the
    N43/N44 discipline)."""
    import vnp_sim.engineering.bus_thermal as bus_thermal

    return bus_thermal


# ------- the independent hand oracles (canon 16.2/16.7, retyped) ---------


def _hand_scale(dry_kg: float, rover_count: int) -> float:
    """Canon 16.2's ladder scale, retyped from the pinned formula: the
    rover complement rides OUTSIDE the scaling bus, the denominator is the
    ladder's own reference pair (120 t bus over 2 x 6 t rovers)."""
    return max(0.0, dry_kg - rover_count * DRONE_TOTAL_DRY_KG) / (
        probe.PROBE_TOTAL_DRY_KG - probe.PROBE_ROVER_COUNT * DRONE_TOTAL_DRY_KG
    )


def _hand_rejection_w(t_k: float, area_m2: float) -> float:
    """Canon 16.2: the two-sided Stefan-Boltzmann rejection of the bank."""
    return 2.0 * _H_RAD_EMISSIVITY * SIGMA * area_m2 * (t_k**4 - _H_SINK_K**4)


def _hand_t_natural_k(heat_w: float, area_m2: float) -> float:
    """Canon 16.7's closed form: T = (Q/(2 eps sigma A) + T_sink^4)**(1/4)
    -- the exact root the school's 60-step bisection converges to."""
    return (
        heat_w / (2.0 * _H_RAD_EMISSIVITY * SIGMA * area_m2) + _H_SINK_K**4
    ) ** 0.25


def _hand_heater_w(t_natural_k: float, area_m2: float) -> float:
    """Canon 16.2's thermostatic demand to hold cryo's 280 K design point,
    clamped (a bus already hotter than the hold reads zero heaters)."""
    return max(
        0.0,
        _hand_rejection_w(cryo.T_BUS_K, area_m2)
        - _hand_rejection_w(t_natural_k, area_m2),
    )


# ---------------- scene helpers (the honest channels only) ----------------


def _plain_ship(
    dry_kg: float,
    *,
    rover_count: int = 2,
    panels_m2: float = 0.0,
    bus_kw: float = 0.0,
    reactor_blocks: int = 0,
) -> SimpleNamespace:
    """The minimal Ship-LIKE object the node's own reads require: dry_kg,
    a genome namespace carrying exactly the fields chain_power_w and
    bus_scale getattr (rover_count / panels_m2 / bus_kw / reactor_blocks),
    the panel health scalar and a FRESH reactor ledger (zeros -> factor
    1.0).  No SimState, no world -- the node is a pure function of books."""
    return SimpleNamespace(
        dry_kg=float(dry_kg),
        genome=SimpleNamespace(
            rover_count=int(rover_count),
            panels_m2=float(panels_m2),
            bus_kw=float(bus_kw),
            reactor_blocks=int(reactor_blocks),
        ),
        panel_health=1.0,
        reactor_s=[0.0] * int(reactor_blocks),
    )


def _ion_ship(
    dry_kg: float = SCALE1_DRY_KG,
    *,
    modules: int = 4,
    dead: int = 0,
    rover_count: int = 2,
) -> Ship:
    """A REAL Ship with one DESIGNED electric-ion stage (the night-44
    `_designed` idiom minus the SimState: the walks the waste member paces
    -- stage_alive_modules / electric_burn_demand_w -- are pure Ship
    methods over stage_families + stage_structs).  `dead` modules ride the
    ledger past the fail threshold (dead hardware fires nothing)."""
    alive = max(0, int(modules) - int(dead))
    ledger = [0.0] * alive + [DEAD_ION_S] * int(dead)
    genome = Genome(
        engine_name=ION,
        stages=1,
        dry_kg=float(dry_kg),
        rover_count=int(rover_count),
        engines=int(modules),
        stage_engines=(ION,),
        stage_fuel_frac=(1.0,),
    )
    return Ship(
        id="bus-ion",
        is_bot=False,
        star_id="sol",
        planet_id="sol-earth",
        color="#ffffff",
        genome=genome,
        dry_kg=float(dry_kg),
        stages=1,
        engines=int(modules),
        stage_families=(ION,),
        stage_structs=(
            StageStructure(
                family=ION,
                dry_kg=float(dry_kg),
                tank_shell_kg=0.0,
                propellant_cap_kg=0.0,
                engines_n=int(modules),
                module_s=ledger,
            ),
        ),
    )


def _uniform_ship(
    family: str, *, modules: int, dry_kg: float = SCALE1_DRY_KG
) -> Ship:
    """A REAL UNIFORM Ship (no stage_families): the whole mounted cluster
    fires one family -- the legacy semantics of the demand walk."""
    genome = Genome(
        engine_name=family,
        dry_kg=float(dry_kg),
        rover_count=2,
        engines=int(modules),
    )
    return Ship(
        id="bus-uniform",
        is_bot=False,
        star_id="sol",
        planet_id="sol-earth",
        color="#ffffff",
        genome=genome,
        dry_kg=float(dry_kg),
        engine_name=family,
        engines=int(modules),
    )


def _two_stage_ship() -> Ship:
    """A DESIGNED two-stage stack: an NTR cruise stage (3 modules,
    power_kw = 0) over an ion bus stage (4 modules) -- the walk pin:
    stage None sums the whole attached cluster, an index isolates one."""
    genome = Genome(
        engine_name=NTP,
        stages=2,
        dry_kg=SCALE1_DRY_KG,
        rover_count=2,
        engines=4,
        stage_engines=(NTP, ION),
        stage_fuel_frac=(0.5, 0.5),
    )
    return Ship(
        id="bus-two-stage",
        is_bot=False,
        star_id="sol",
        planet_id="sol-earth",
        color="#ffffff",
        genome=genome,
        dry_kg=SCALE1_DRY_KG,
        stages=2,
        engines=4,
        stage_families=(NTP, ION),
        stage_structs=(
            StageStructure(
                family=NTP,
                dry_kg=60_000.0,
                tank_shell_kg=0.0,
                propellant_cap_kg=0.0,
                engines_n=3,
                module_s=[0.0, 0.0, 0.0],
            ),
            StageStructure(
                family=ION,
                dry_kg=60_000.0,
                tank_shell_kg=0.0,
                propellant_cap_kg=0.0,
                engines_n=4,
                module_s=[0.0, 0.0, 0.0, 0.0],
            ),
        ),
    )


# ------------------------- (a) the ladder's own bank ----------------------


def test_s1_a_node_area_equals_the_ladder_p_radiator() -> None:
    """(a) RED (16.9 a): the node's radiator bank IS the ladder's own
    p-radiator -- one source: bus_rad_area_m2(ship) == 100 x scale == the
    p-radiator component area of build_vn_probe for the same dry mass and
    rover complement (canon 16.2's single-source pin).  The ladder halves
    below run green today; the node's accessor is the missing name."""
    ladder: list[tuple[float, int, float]] = []
    for dry_kg, rovers in (
        (SCALE1_DRY_KG, 2),
        (SCALE15_DRY_KG, 2),
        (150_000.0, 2),
        (240_000.0, 3),
    ):
        asm = probe.build_vn_probe(dry_kg=dry_kg, rover_count=rovers)
        rad = next(c for c in asm.components if c.cid == "p-radiator")
        assert rad.area_m2 == pytest.approx(
            _hand_scale(dry_kg, rovers) * 100.0, rel=1e-12
        ), f"dry {dry_kg} kg / {rovers} rovers: the ladder's own bank"
        ladder.append((dry_kg, rovers, rad.area_m2))
    bus = _bus()  # RED: the parallel-in-flight module
    for dry_kg, rovers, area in ladder:
        ship = _plain_ship(dry_kg, rover_count=rovers)
        got = bus.bus_rad_area_m2(ship)
        assert got == pytest.approx(area, rel=1e-12), (
            f"dry {dry_kg} kg / {rovers} rovers: the node's bank must be "
            "the ladder's own p-radiator area (one source)"
        )
        assert got == pytest.approx(100.0 * bus.bus_scale(ship), rel=1e-12)


def test_s1_a_degenerate_scale_clamps_at_the_rover_floor() -> None:
    """(a) RED (16.2): the ladder's own max(0.0, ...) clamp -- a hull
    lighter than its rover complement reads scale EXACTLY 0.0 (zero bank,
    zero baseline heat); a genomeless ship reads the PROBE_ROVER_COUNT
    default; a float rover_count is int()-cast per the pinned formula.
    The node's OWN outputs on a zero-area bank are deliberately NOT pinned
    (module docstring, registered ambiguity 3)."""
    bus = _bus()
    degenerate = _plain_ship(6_000.0, rover_count=2)
    assert bus.bus_scale(degenerate) == 0.0
    assert bus.bus_rad_area_m2(degenerate) == 0.0
    assert bus.bus_baseline_heat_w(degenerate) == 0.0
    clearly_negative = _plain_ship(0.0, rover_count=2)
    assert bus.bus_scale(clearly_negative) == 0.0
    genomeless = SimpleNamespace(
        dry_kg=SCALE1_DRY_KG, genome=None, panel_health=1.0
    )
    assert bus.bus_scale(genomeless) == 1.0, (
        "getattr(None, 'rover_count', PROBE_ROVER_COUNT) reads the default"
    )
    float_count = _plain_ship(SCALE1_DRY_KG, rover_count=2)
    float_count.genome.rover_count = 2.0
    assert bus.bus_scale(float_count) == 1.0, "the int() cast of the pin"


# ------------------- (b) the baseline book and its invariance --------------


def test_s1_b_baseline_heat_is_the_ladder_literals() -> None:
    """(b) RED (16.2): the baseline heat is the ladder's OWN component
    literals through two NEW one-source exports -- PROBE_AVIONICS_HEAT_W
    (600 W, the p-computer at duty 1.0) and PROBE_MACHINERY_HEAT_W
    (77 kW, the five plant machines) x DUTY_PAYLOAD 0.35 -> 27 550 W per
    scale 1.0.  Expected failure FIRST: the missing probe.py export."""
    for dry_kg, scale in ((SCALE1_DRY_KG, 1.0), (SCALE15_DRY_KG, 1.5)):
        asm = probe.build_vn_probe(dry_kg=dry_kg, rover_count=2)
        comp = {c.cid: c for c in asm.components}
        assert comp["p-computer"].heat_w == pytest.approx(
            600.0 * scale, rel=1e-12
        ), "the avionics literal is the ladder's own p-computer heat"
        machinery = sum(
            comp[cid].heat_w
            for cid in ("p-smelter", "p-shop", "p-printers", "p-assembly",
                        "p-qc")
        )
        assert machinery == pytest.approx(77_000.0 * scale, rel=1e-12), (
            "the five plant machines are the 77 kW machinery literal"
        )
    # RED: the one-source exports the core must land on probe.py.
    assert probe.PROBE_AVIONICS_HEAT_W == pytest.approx(600.0, rel=1e-12)
    assert probe.PROBE_MACHINERY_HEAT_W == pytest.approx(77_000.0, rel=1e-12)
    # (behind the same RED: the node reads the exports, one source)
    bus = _bus()
    assert bus.bus_baseline_heat_w(_plain_ship(SCALE1_DRY_KG)) == (
        pytest.approx(BASELINE_SCALE1_W, rel=1e-12)
    )
    assert bus.bus_baseline_heat_w(_plain_ship(SCALE15_DRY_KG)) == (
        pytest.approx(BASELINE_SCALE1_W * 1.5, rel=1e-12)
    )


def test_s1_b_scale_invariance_of_the_natural_temperature() -> None:
    """(b) RED (16.7): t_nat(baseline) is SCALE-INVARIANT -- heat and area
    are both linear in scale, so two hulls differing only in the scale
    ride the SAME natural balance; the heater scales linearly with the
    bank."""
    bus = _bus()
    small = bus.bus_node(_plain_ship(SCALE1_DRY_KG), SOLAR_CONSTANT_W_M2)
    big = bus.bus_node(_plain_ship(SCALE15_DRY_KG), SOLAR_CONSTANT_W_M2)
    assert big.t_natural_k == pytest.approx(small.t_natural_k, rel=1e-9), (
        "the natural balance is scale-invariant (canon 16.7)"
    )
    assert big.heater_w == pytest.approx(1.5 * small.heater_w, rel=1e-9)
    assert big.rad_area_m2 == pytest.approx(1.5 * small.rad_area_m2, rel=1e-12)
    assert big.heat_w == pytest.approx(1.5 * small.heat_w, rel=1e-12)
    assert small.overhot is False and big.overhot is False


# ------------------------ (c) the fission supply --------------------------


def test_s1_c_block_ship_holds_280k_at_any_flux() -> None:
    """(c) RED (16.9 c): a BLOCK ship holds the 280 K design point at ANY
    flux -- fission does not scale with the solar flux, and even ONE
    SP-100 block (100 kWe) covers the 36 580 W heater demand of the
    scale-1 bank.  The chain oracle half runs green today."""
    ship = _plain_ship(SCALE1_DRY_KG, reactor_blocks=1)
    assert chain_power_w(ship, 0.0) == pytest.approx(100_000.0, rel=1e-12), (
        "a fresh block ledger reads factor 1.0 (the ONE power book)"
    )
    bus = _bus()
    for flux in (0.0, 200.0, SOLAR_CONSTANT_W_M2):
        node = bus.bus_node(ship, flux)
        assert node.heater_w == pytest.approx(
            _hand_heater_w(node.t_natural_k, node.rad_area_m2), rel=1e-9
        )
        assert node.heater_ok is True, "fission feeds the heaters at ANY flux"
        assert node.t_bus_k == cryo.T_BUS_K, "the held design point exactly"
        assert node.overhot is False


def test_s1_c_sp100_blocks_do_not_load_the_bus() -> None:
    """(c) RED (16.2): the SP-100 blocks' ~2 MW thermal NEVER loads the
    bus -- the rejection rides INSIDE the block's single-source mass rate
    (probe.py's "reactor + shield + conversion + radiators ride the rate");
    the bus sees only the CONSUMED kWe at the point of consumption.  Five
    booked blocks read the IDENTICAL node of the blockless twin."""
    bus = _bus()
    twin0 = _plain_ship(SCALE1_DRY_KG, reactor_blocks=0)
    twin5 = _plain_ship(SCALE1_DRY_KG, reactor_blocks=5)
    node0 = bus.bus_node(twin0, 0.0)
    node5 = bus.bus_node(twin5, 0.0)
    assert node5.heat_w == node0.heat_w, "blocks add ZERO bus heat"
    assert node5.t_natural_k == node0.t_natural_k
    assert node5.rad_area_m2 == node0.rad_area_m2
    assert node0.heat_w == pytest.approx(BASELINE_SCALE1_W, rel=1e-12)


# -------------------------- (d) the farm supply ----------------------------


def test_s1_d_farm_ship_holds_on_light_loses_in_the_dark() -> None:
    """(d) RED (16.9 d): a FARM ship holds 280 K on the light and loses it
    in the dark -- the heaters draw from the ONE power book, so an
    unpowered farm sags honestly to its natural 226.685 K (canon 16.6's
    cold-bus anchor)."""
    bus = _bus()
    farm = _plain_ship(SCALE1_DRY_KG, panels_m2=700.0)
    lit = bus.bus_node(farm, SOLAR_CONSTANT_W_M2)
    assert lit.heater_ok is True
    assert lit.t_bus_k == cryo.T_BUS_K
    dark = bus.bus_node(farm, 0.0)
    assert dark.heater_ok is False, "a dead farm cannot feed the heaters"
    assert dark.t_bus_k == dark.t_natural_k, "no held floor: the honest sag"
    assert dark.t_natural_k == pytest.approx(
        _hand_t_natural_k(BASELINE_SCALE1_W, 100.0), rel=1e-6
    )
    assert dark.overhot is False, "cold, not hot"


def test_s1_d_farm_threshold_sits_near_2_9_au() -> None:
    """(d) RED (16.6/16.7): the reference farm's light threshold sits at
    ~2.9 AU -- inside 2.85 AU the 700 m2 farm covers the 36 580 W heater
    demand, outside 2.90 AU it does not (the honest cold-bus threshold the
    canon's anchor expectation names)."""
    bus = _bus()
    farm = _plain_ship(SCALE1_DRY_KG, panels_m2=700.0)
    heater = bus.bus_node(farm, SOLAR_CONSTANT_W_M2).heater_w
    flux_hold = heater / (700.0 * ARRAY_ETA)
    au = (SOLAR_CONSTANT_W_M2 / flux_hold) ** 0.5
    assert 2.85 < au < 2.90, "the school's own threshold window"
    assert au == pytest.approx(2.9, abs=0.1), "canon 16.6's '~2.9 AU' band"
    inside = bus.bus_node(farm, SOLAR_CONSTANT_W_M2 / 2.85**2)
    assert inside.heater_ok is True
    assert inside.t_bus_k == cryo.T_BUS_K
    outside = bus.bus_node(farm, SOLAR_CONSTANT_W_M2 / 2.90**2)
    assert outside.heater_ok is False
    assert outside.t_bus_k == outside.t_natural_k


def test_s1_d_pmad_cap_and_the_supply_tie_grace() -> None:
    """(d) RED (16.2): the availability book is the ONE power book --
    PMAD-capped (an underrated switchgear starves the heaters even in
    full sunlight) and carrying the pinned +1e-9 tie grace (a supply a
    hair under the demand still holds; a real deficit does not)."""
    bus = _bus()
    heater = bus.bus_node(
        _plain_ship(SCALE1_DRY_KG, panels_m2=700.0), SOLAR_CONSTANT_W_M2
    ).heater_w
    starved = bus.bus_node(
        _plain_ship(SCALE1_DRY_KG, panels_m2=700.0, bus_kw=30.0),
        SOLAR_CONSTANT_W_M2,
    )
    assert starved.heater_ok is False, "a 30 kW PMAD cannot route 36.6 kW"
    assert starved.t_bus_k == starved.t_natural_k
    held = bus.bus_node(
        _plain_ship(SCALE1_DRY_KG, panels_m2=700.0, bus_kw=40.0),
        SOLAR_CONSTANT_W_M2,
    )
    assert held.heater_ok is True
    assert held.t_bus_k == cryo.T_BUS_K
    # Dated integration reconciliation (night 45, the core run): the
    # panels ARE the farm (chain_power_w prices panels_m2*eta*S
    # directly) -- the first draft divided by the REFERENCE farm's
    # 700 m2 too and starved BOTH probes to ~52 W; the intended tie is
    # a sub-1e-9 deficit and the intended deficit a real 1% one.
    tie = bus.bus_node(
        _plain_ship(
            SCALE1_DRY_KG,
            panels_m2=(heater - 5e-10)
            / (ARRAY_ETA * SOLAR_CONSTANT_W_M2),
        ),
        SOLAR_CONSTANT_W_M2,
    )
    assert tie.heater_ok is True, "a sub-1e-9 deficit sits inside the grace"
    deficit = bus.bus_node(
        _plain_ship(
            SCALE1_DRY_KG,
            panels_m2=heater * 0.99
            / (ARRAY_ETA * SOLAR_CONSTANT_W_M2),
        ),
        SOLAR_CONSTANT_W_M2,
    )
    assert deficit.heater_ok is False, "a 1% deficit is a real deficit"


# ----------------------- (e) the school's own numbers ----------------------


def test_s1_e_school_anchor_stays_green() -> None:
    """(e) GREEN -- the anchor fence: the school's own constants and
    closed forms (every name exists TODAY) must STAY green when the core
    lands -- the core adds names, it must not move the school."""
    assert thermal.RAD_EMISSIVITY == 0.92
    assert thermal.SINK_K == 2.7
    assert DUTY_PAYLOAD == 0.35
    assert DUTY_AVIONICS == 1.0
    assert cryo.T_BUS_K == 280.0
    spec = ENGINES[ION]
    assert spec.power_kw == pytest.approx(96.6, rel=1e-12)
    assert spec.thrust_n == pytest.approx(3.30, rel=1e-12)
    assert spec.exhaust_velocity_ms == 41_100.0
    t_nat = thermal._solve_bus_temp_k(BASELINE_SCALE1_W, 100.0)
    assert t_nat == pytest.approx(
        _hand_t_natural_k(BASELINE_SCALE1_W, 100.0), rel=1e-6
    )
    assert abs(t_nat - 226.9) < 0.35, "canon 16.7's rounded band"
    assert thermal.rejection_at(cryo.T_BUS_K, 100.0) == pytest.approx(
        64_130.065, rel=1e-6
    )
    asm = probe.build_vn_probe(dry_kg=SCALE1_DRY_KG, rover_count=2)
    rad = next(c for c in asm.components if c.cid == "p-radiator")
    assert rad.area_m2 == pytest.approx(100.0, rel=1e-12)
    assert chain_power_w(
        _plain_ship(SCALE1_DRY_KG, reactor_blocks=1), 0.0
    ) == pytest.approx(100_000.0, rel=1e-12)


def test_s1_e_natural_temperature_closed_form_and_band() -> None:
    """(e) RED (16.7): t_nat(baseline) -- the exact closed form is the
    PRIMARY pin (rel 1e-6), the canon's rounded 226.9 K is the loose band
    (< 0.35 K), and the node must run the SCHOOL's own bisection
    bit-for-bit (one solver: 60 steps, emissivity 0.92 two-sided, sink
    2.7 K)."""
    bus = _bus()
    node = bus.bus_node(_plain_ship(SCALE1_DRY_KG), 0.0)
    assert node.rad_area_m2 == pytest.approx(100.0, rel=1e-12)
    assert node.heat_w == pytest.approx(BASELINE_SCALE1_W, rel=1e-12)
    assert node.t_natural_k == thermal._solve_bus_temp_k(
        BASELINE_SCALE1_W, 100.0
    ), "the school's own solver, one source"
    assert node.t_natural_k == pytest.approx(
        _hand_t_natural_k(BASELINE_SCALE1_W, 100.0), rel=1e-6
    )
    assert abs(node.t_natural_k - 226.9) < 0.35, "canon 16.7's band"
    assert node.overhot is False


def test_s1_e_heater_demand_closed_form_band_and_hot_clamp() -> None:
    """(e) RED (16.7): the heater demand to hold 280 K on the 100 m2 bank
    -- rejection_at(280) - rejection_at(t_nat) = 36 580.07 W (the canon's
    rounded 36 581 W is the band), scaling linearly with the bank -- and
    the dated reconciliation: the heater reads rejection on the TOTAL
    heat incl. live_draw, clamped at zero (a bus already hotter than 280 K
    reads heater EXACTLY 0.0 and needs no power to hold it)."""
    bus = _bus()
    ship = _plain_ship(SCALE1_DRY_KG)
    node = bus.bus_node(ship, SOLAR_CONSTANT_W_M2)
    heater = node.heater_w
    assert heater == pytest.approx(
        thermal.rejection_at(cryo.T_BUS_K, 100.0)
        - thermal.rejection_at(node.t_natural_k, 100.0),
        rel=1e-9,
    )
    assert abs(heater - 36_581.0) <= 2.0, "canon 16.7's rounded band"
    rejection_280 = thermal.rejection_at(cryo.T_BUS_K, 100.0)
    assert abs(rejection_280 - 64_131.0) <= 2.0, "the canon's own pair"
    big = bus.bus_node(_plain_ship(SCALE15_DRY_KG), SOLAR_CONSTANT_W_M2)
    assert big.heater_w == pytest.approx(1.5 * heater, rel=1e-9)
    # the hot clamp: live draw pushes t_nat past the hold point
    hot = bus.bus_node(
        ship, SOLAR_CONSTANT_W_M2, live_draw_w=4.0 * WASTE_PER_ION_MODULE_W
    )
    assert hot.t_natural_k == pytest.approx(
        _hand_t_natural_k(
            BASELINE_SCALE1_W + 4.0 * WASTE_PER_ION_MODULE_W, 100.0
        ),
        rel=1e-6,
    )
    assert hot.heater_w == 0.0, "the clamp: a hot bus needs no heaters"
    assert hot.heater_ok is True, "0 W is affordable at any supply"
    assert hot.t_bus_k == hot.t_natural_k
    hot_dark = bus.bus_node(
        ship, 0.0, live_draw_w=4.0 * WASTE_PER_ION_MODULE_W
    )
    assert hot_dark.heater_w == 0.0
    assert hot_dark.heater_ok is True, "even at a literally zero supply"


def test_s1_e_bus_hot_k_constant_and_the_strict_boundary() -> None:
    """(e) RED (16.2/16.9 e): BUS_HOT_K is exactly 333.15 K (60 C -- the
    radiator bank's own temp_max, components.radiator_component), and
    overhot is the STRICT comparison: a total heat at 0.999 of the bank's
    333.15 K rejection reads False, at 1.001 reads True."""
    bus = _bus()
    assert bus.BUS_HOT_K == 333.15
    ship = _plain_ship(SCALE1_DRY_KG)
    hot_rejection = _hand_rejection_w(bus.BUS_HOT_K, 100.0)
    below = bus.bus_node(
        ship, 0.0, live_draw_w=hot_rejection * 0.999 - BASELINE_SCALE1_W
    )
    assert below.overhot is False
    assert below.t_bus_k == pytest.approx(
        _hand_t_natural_k(hot_rejection * 0.999, 100.0), rel=1e-6
    )
    above = bus.bus_node(
        ship, 0.0, live_draw_w=hot_rejection * 1.001 - BASELINE_SCALE1_W
    )
    assert above.overhot is True
    assert above.t_bus_k == pytest.approx(
        _hand_t_natural_k(hot_rejection * 1.001, 100.0), rel=1e-6
    )


def test_s1_e_flux_only_feeds_the_power_book() -> None:
    """(e) RED (16.2): the station flux feeds ONLY the availability book
    (chain_power_w -> heater_ok); the radiative balance itself rejects to
    the 2.7 K sky -- t_natural, heater_w and the bank are FLUX-INVARIANT,
    only heater_ok/t_bus flip between the dark and the light."""
    farm = _plain_ship(SCALE1_DRY_KG, panels_m2=700.0)
    assert chain_power_w(farm, 0.0) == 0.0
    assert chain_power_w(farm, SOLAR_CONSTANT_W_M2) == pytest.approx(
        700.0 * ARRAY_ETA * SOLAR_CONSTANT_W_M2, rel=1e-12
    ), "the ONE power book the availability reads (green today)"
    bus = _bus()
    dark = bus.bus_node(farm, 0.0)
    lit = bus.bus_node(farm, SOLAR_CONSTANT_W_M2)
    assert lit.t_natural_k == dark.t_natural_k, "flux never touches the bus"
    assert lit.heater_w == dark.heater_w
    assert lit.rad_area_m2 == dark.rad_area_m2
    assert dark.heater_ok is False and lit.heater_ok is True
    assert dark.t_bus_k == dark.t_natural_k
    assert lit.t_bus_k == cryo.T_BUS_K


# ------------------------ (f) the derived waste member --------------------


def test_s1_f_waste_member_manual_pin() -> None:
    """(f) RED (16.3/16.9 f): the derived drive-waste member -- alive
    modules x (P_module x 1000 - F_module x v_e / 2) per the CATALOG row
    (electric-ion: P 96.6 kW, F 3.30 N, v_e 41 100 m/s -> eta_jet 0.702,
    waste 28 785 W per module) -- paced by the SAME stage-set walk
    electric_burn_demand_w paces.  The demand oracles are green today."""
    spec = ENGINES[ION]
    per_module = (
        spec.power_kw * 1000.0
        - spec.thrust_n * spec.exhaust_velocity_ms / 2.0
    )
    assert per_module == pytest.approx(WASTE_PER_ION_MODULE_W, rel=1e-9), (
        "the canon's typed constant and the catalog row are one number"
    )
    assert per_module == pytest.approx(28_785.0, rel=1e-9)
    eta_jet = (
        spec.thrust_n * spec.exhaust_velocity_ms / 2.0 / (spec.power_kw * 1000.0)
    )
    assert eta_jet == pytest.approx(0.702, abs=0.001), "canon 16.3's band"
    jet_w = spec.thrust_n * spec.exhaust_velocity_ms / 2.0
    uniform = _uniform_ship(ION, modules=4)
    assert uniform.electric_burn_demand_w(None) == pytest.approx(
        spec.power_kw * 1000.0 * 4, rel=1e-9
    ), "the green demand oracle of the walk"
    designed = _ion_ship(SCALE1_DRY_KG, modules=4)
    two = _two_stage_ship()
    assert two.electric_burn_demand_w(None) == pytest.approx(
        spec.power_kw * 1000.0 * 4, rel=1e-9
    )
    assert two.electric_burn_demand_w(0) == 0.0
    bus = _bus()
    assert bus.burn_waste_w(uniform, None) == pytest.approx(
        4.0 * per_module, rel=1e-9
    )
    assert bus.burn_waste_w(uniform, None) == pytest.approx(
        uniform.electric_burn_demand_w(None) - 4.0 * jet_w, rel=1e-9
    ), "waste == demand minus the jet power of the alive modules"
    assert bus.burn_waste_w(designed, None) == pytest.approx(
        4.0 * per_module, rel=1e-9
    )
    assert bus.burn_waste_w(designed, 0) == pytest.approx(
        4.0 * per_module, rel=1e-9
    )
    assert bus.burn_waste_w(two, None) == pytest.approx(
        4.0 * per_module, rel=1e-9
    ), "stage None: the whole attached cluster"
    assert bus.burn_waste_w(two, 0) == 0.0, (
        "the NTR stage contributes exactly nothing"
    )
    assert bus.burn_waste_w(two, 1) == pytest.approx(4.0 * per_module, rel=1e-9)


def test_s1_f_dead_modules_fire_nothing() -> None:
    """(f) RED (16.3): ALIVE modules only -- a module past its family's
    fail threshold fires nothing (its ledger entry reads dead); an AGED
    but alive module still reads its FULL catalog waste (aging degrades
    the drive, not the PPU draw).  Three alive modules fly the gate (the
    canon's 3-module pin)."""
    spec = ENGINES[ION]
    per_module = (
        spec.power_kw * 1000.0
        - spec.thrust_n * spec.exhaust_velocity_ms / 2.0
    )
    ship = _ion_ship(SCALE1_DRY_KG, modules=4, dead=1)
    assert ship.stage_alive_modules(0) == 3, "the green alive oracle"
    worn = _ion_ship(SCALE1_DRY_KG, modules=4)
    worn.stage_structs[0].module_s = [100_000_000.0] * 4  # aged, alive
    assert worn.stage_alive_modules(0) == 4
    bus = _bus()
    assert bus.burn_waste_w(ship, None) == pytest.approx(
        3.0 * per_module, rel=1e-9
    )
    assert bus.burn_waste_w(worn, None) == pytest.approx(
        4.0 * per_module, rel=1e-9
    )
    assert bus.burn_overhot(ship, None, 1.0, SOLAR_CONSTANT_W_M2) is False, (
        "three alive modules: 113 905 W -> 323.2 K, the gate lets it fly"
    )


def test_s1_f_power_kw_zero_families_read_exactly_zero() -> None:
    """(f) RED (16.3): families with power_kw = 0 (chemical / NTR / pulse
    / fusion / sail) read EXACTLY 0.0 -- their paths stay bit-identical --
    and the burn gate is PROVABLY never hot for a non-electric ship (the
    demand <= 0 fast path), even at an absurd throttle."""
    for family, modules in ((NTP, 8), (CHEM, 8), (SAIL, 4)):
        assert ENGINES[family].power_kw == 0.0
        ship = _uniform_ship(family, modules=modules)
        assert ship.electric_burn_demand_w(None) == 0.0, (
            "the green fast-path oracle of the walk"
        )
        bus = _bus()
        assert bus.burn_waste_w(ship, None) == 0.0, (
            "power_kw=0 families contribute EXACTLY 0.0"
        )
        assert bus.burn_overhot(ship, None, 1.0, SOLAR_CONSTANT_W_M2) is False
    ntr = _uniform_ship(NTP, modules=8)
    bus = _bus()
    assert bus.burn_overhot(ntr, None, 1e9, SOLAR_CONSTANT_W_M2) is False, (
        "the fast path never opens the gate, whatever theta reads"
    )


def test_s1_f_waste_clamps_at_zero_for_overjet_family(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(f) RED (16.3): the [0, inf) clamp -- a family whose PPU draw sits
    UNDER its jet power (a synthetic over-efficient ion: 10 kW feeding
    67 815 W of jet) reads waste EXACTLY 0.0, never a negative member."""
    overjet = Engine(
        "test-overjet",
        41_100.0,
        3.30,
        1,
        "test-only over-efficient ion (PPU under jet power)",
        power_kw=10.0,
    )
    monkeypatch.setitem(ENGINES, "test-overjet", overjet)
    ship = _uniform_ship("test-overjet", modules=2)
    assert ship.alive_module_count() == 2
    bus = _bus()
    assert bus.burn_waste_w(ship, None) == 0.0, (
        "2 x (10 000 - 67 815) clamps to exactly 0.0, not -115 630"
    )
    assert bus.burn_overhot(ship, None, 1.0, SOLAR_CONSTANT_W_M2) is False


# --------------------------- (g) the burn-window gate ---------------------


def test_s1_g_burn_gate_refuses_the_four_module_cluster() -> None:
    """(g) RED (16.7/16.9 g): the crafted 4-module ion cluster at scale 1
    -- heat 27 550 + 4 x 28 785 = 142 690 W over the 100 m2 bank ->
    342.0 K > 333.15 K: the node is overhot and the burn gate REFUSES
    (flux-independent: the waste, not the sunlight, is the load).  Three
    modules (113 905 W -> 323.2 K) fly."""
    ship4 = _ion_ship(SCALE1_DRY_KG, modules=4)
    ship3 = _ion_ship(SCALE1_DRY_KG, modules=3)
    assert ship4.electric_burn_demand_w(None) == pytest.approx(
        4.0 * ENGINES[ION].power_kw * 1000.0, rel=1e-9
    ), "the green demand oracle: the 386 400 W cluster"
    bus = _bus()
    waste = 4.0 * WASTE_PER_ION_MODULE_W
    total = BASELINE_SCALE1_W + waste
    node = bus.bus_node(ship4, SOLAR_CONSTANT_W_M2, live_draw_w=waste)
    assert node.heat_w == pytest.approx(total, rel=1e-9)
    assert node.t_bus_k == pytest.approx(
        _hand_t_natural_k(total, 100.0), rel=1e-6
    )
    assert abs(node.t_bus_k - 342.2) < 0.5, "canon 16.7's rounded band"
    assert node.overhot is True
    assert bus.burn_overhot(ship4, None, 1.0, SOLAR_CONSTANT_W_M2) is True
    assert bus.burn_overhot(ship4, None, 1.0, 0.0) is True
    waste3 = 3.0 * WASTE_PER_ION_MODULE_W
    total3 = BASELINE_SCALE1_W + waste3
    node3 = bus.bus_node(ship3, SOLAR_CONSTANT_W_M2, live_draw_w=waste3)
    assert node3.heat_w == pytest.approx(total3, rel=1e-9)
    assert abs(node3.t_bus_k - 323.3) < 0.5, "canon 16.7's rounded band"
    assert node3.overhot is False
    assert bus.burn_overhot(ship3, None, 1.0, SOLAR_CONSTANT_W_M2) is False


def test_s1_g_scale_rescue_carries_the_same_cluster() -> None:
    """(g) RED (16.7): the SAME 4-module cluster on the 1.5x-scale hull
    (dry 174 000 kg -> the 150 m2 bank) is NOT overhot -- 41 325 +
    115 140 = 156 465 W over 150 m2 -> 316.2 K: a big hull honestly
    carries the same drive."""
    bus = _bus()
    ship = _ion_ship(SCALE15_DRY_KG, modules=4)
    assert bus.bus_scale(ship) == pytest.approx(1.5, rel=1e-12)
    waste = 4.0 * WASTE_PER_ION_MODULE_W
    total = BASELINE_SCALE1_W * 1.5 + waste
    node = bus.bus_node(ship, SOLAR_CONSTANT_W_M2, live_draw_w=waste)
    assert node.rad_area_m2 == pytest.approx(150.0, rel=1e-12)
    assert node.heat_w == pytest.approx(total, rel=1e-9)
    assert node.t_bus_k == pytest.approx(
        _hand_t_natural_k(total, 150.0), rel=1e-6
    )
    assert abs(node.t_bus_k - 316.1) < 0.5, "canon 16.7's rounded band"
    assert node.overhot is False
    assert bus.burn_overhot(ship, None, 1.0, SOLAR_CONSTANT_W_M2) is False


def test_s1_g_theta_softening_and_the_clamp() -> None:
    """(g) RED (16.3/16.7): a throttled burn heats HONESTLY less -- theta
    0.5 halves the waste (57 570 W -> 85 120 W -> 300.5 K, the gate lets
    it fly); the clamp is the gate's OWN: theta > 1 reads the full waste
    (still refused), theta <= 0 reads the baseline only (226.685 K, cold
    and quiet)."""
    ship4 = _ion_ship(SCALE1_DRY_KG, modules=4)
    assert ship4.electric_burn_demand_w(None) > 0.0
    bus = _bus()
    half = bus.bus_node(
        ship4,
        SOLAR_CONSTANT_W_M2,
        live_draw_w=4.0 * WASTE_PER_ION_MODULE_W * 0.5,
    )
    assert half.heat_w == pytest.approx(
        BASELINE_SCALE1_W + 2.0 * WASTE_PER_ION_MODULE_W, rel=1e-9
    )
    assert abs(half.t_bus_k - 300.1) < 0.5, "canon 16.7's rounded band"
    assert half.overhot is False
    assert bus.burn_overhot(ship4, None, 0.5, SOLAR_CONSTANT_W_M2) is False
    assert bus.burn_overhot(ship4, None, 1.5, SOLAR_CONSTANT_W_M2) is True, (
        "theta > 1 is the FULL waste (the internal clamp)"
    )
    assert bus.burn_overhot(ship4, None, 0.0, SOLAR_CONSTANT_W_M2) is False
    assert bus.burn_overhot(ship4, None, -0.75, SOLAR_CONSTANT_W_M2) is False
    idle = bus.bus_node(ship4, SOLAR_CONSTANT_W_M2, live_draw_w=0.0)
    # Dated integration reconciliation (night 45, the core run): the craft's
    # OWN legacy farm (dry-scaled 700 m2, ~305 kW at 1 AU) feeds the 36.6 kW
    # heaters, so the idle BUS is honestly HELD at the 280 K design point --
    # the baseline BALANCE (226.685 K) is the node's t_natural_k field, the
    # number the first draft read off the wrong field.
    assert idle.t_natural_k == pytest.approx(
        _hand_t_natural_k(BASELINE_SCALE1_W, 100.0), rel=1e-6
    ), "theta <= 0 leaves the baseline balance"
    assert idle.heater_ok is True
    assert idle.t_bus_k == cryo.T_BUS_K, "the lit station holds the idle bus"


# ------------------------- (h) the owner gate -----------------------------


def test_s1_h_gate_off_burn_gate_and_the_280_constant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(h) RED (16.1/16.9 h): VON_BUS_THERM=0 -- the differential escape
    hatch.  The burn gate returns False ALWAYS under BUS_THERM False (even
    the four-module cluster that is honestly overhot), and the consumer
    fallback is the CALLER passing the 280 K constant: bus_node is NOT the
    wiring point of the gate-off fallback -- tank_heat_w's DEFAULT bus_k
    stays exactly cryo.T_BUS_K (byte-identical legacy calls)."""
    assert cryo.T_BUS_K == 280.0, "the design point the fallback reads"
    bus = _bus()  # RED: the parallel-in-flight module
    ship4 = _ion_ship(SCALE1_DRY_KG, modules=4)
    monkeypatch.setattr(bus, "BUS_THERM", True)
    assert bus.burn_overhot(ship4, None, 1.0, SOLAR_CONSTANT_W_M2) is True
    monkeypatch.setattr(bus, "BUS_THERM", False)
    assert bus.burn_overhot(
        ship4, None, 1.0, SOLAR_CONSTANT_W_M2
    ) is False, "the gate-off hatch refuses nothing and lets everything fly"
    area, t_sat = 120.0, _H_LH2_TSAT_K
    legacy = cryo.tank_heat_w(area, t_sat, 0.0)
    assert legacy == cryo.tank_heat_w(area, t_sat, 0.0, bus_k=cryo.T_BUS_K), (
        "the default IS the constant (byte-identical legacy)"
    )
    assert legacy == cryo.tank_heat_w(area, t_sat, 0.0, bus_k=280.0)


def test_s1_h_gate_env_wiring_default_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """(h) RED (16.1): the gate reads VON_BUS_THERM with the simulator's
    default-ON convention -- "0" is off, anything else (and the absent
    variable) is on: the honest-physics-by-default mandate.  The reload
    dance re-reads the module's own env expression; the final reload
    restores the default state for the rest of the battery."""
    bus = _bus()
    monkeypatch.setenv("VON_BUS_THERM", "0")
    importlib.reload(bus)
    assert bus.BUS_THERM is False, '"0" switches the honest physics off'
    monkeypatch.setenv("VON_BUS_THERM", "1")
    importlib.reload(bus)
    assert bus.BUS_THERM is True
    monkeypatch.delenv("VON_BUS_THERM", raising=False)
    importlib.reload(bus)
    assert bus.BUS_THERM is True, "the default gate state is ON"


# ---------------------------- (i) the purity pin ---------------------------


def test_s1_i_node_is_pure_repeat_identical_seven_fields() -> None:
    """(i) RED (16.9 i): the node is a PURE function -- two calls with
    identical args return IDENTICAL records, NOTHING new appears on the
    ship object (no Ship fields, no pickle migration, canon 16.2), and
    the record carries EXACTLY the seven pinned fields of the @dataclass
    BusNode."""
    bus = _bus()
    ship = _ion_ship(SCALE1_DRY_KG, modules=4)
    keys_before = sorted(vars(ship))
    first = bus.bus_node(ship, SOLAR_CONSTANT_W_M2, live_draw_w=57_570.0)
    second = bus.bus_node(ship, SOLAR_CONSTANT_W_M2, live_draw_w=57_570.0)
    assert sorted(vars(ship)) == keys_before, "the node writes NOTHING on Ship"
    assert first == second, "identical args, identical records"
    assert first.t_bus_k == second.t_bus_k
    names = sorted(f.name for f in dataclasses.fields(first))
    assert names == [
        "heat_w",
        "heater_ok",
        "heater_w",
        "overhot",
        "rad_area_m2",
        "t_bus_k",
        "t_natural_k",
    ], "exactly the seven pinned fields (canon 16.2's record)"
    assert isinstance(first, bus.BusNode)
    plain = _plain_ship(SCALE15_DRY_KG, panels_m2=700.0)
    plain_keys = sorted(vars(plain))
    a = bus.bus_node(plain, 0.0)
    b = bus.bus_node(plain, 0.0)
    assert sorted(vars(plain)) == plain_keys
    assert a == b


# ------------------------ (j) the q_par consumer ---------------------------


def test_s1_j_tank_heat_w_threads_bus_k() -> None:
    """(j) RED (16.4/16.9 j): the ONE consumer -- tank_heat_w grows the
    bus_k keyword (default: the 280 K constant, byte-identical legacy); a
    COLD bus is honestly CHEAPER to the tanks (canon 16.6/16.7: 226.9 K
    -> q_par 0.1192 W/m2 against the 0.150 W/m2 design point).  Expected
    failure: TypeError (the keyword does not exist on the pre-core
    kernel); the default-call half above it runs green today and must
    stay green."""
    area = 120.0
    t_sat = _H_LH2_TSAT_K
    # GREEN anchor: today's (and tomorrow's) default call is the 280 K
    # parasitic term only -- deep space nulls the MLI term below the sky.
    default_w = cryo.tank_heat_w(area, t_sat, 0.0)
    assert default_w == pytest.approx(
        area * cryo.Q_PAR_W_M2 * max(0.0, cryo.T_BUS_K - t_sat) / cryo.DT_PAR_K,
        rel=1e-9,
    ), "the legacy default is the constant-bus term, unchanged"
    assert default_w == pytest.approx(
        area * _H_Q_PAR_W_M2 * (cryo.T_BUS_K - t_sat) / _H_DT_PAR_K, rel=1e-9
    ), "the hand oracle of the same term (canon constants, retyped)"
    assert default_w / area == pytest.approx(0.15, abs=0.001), (
        "canon 16.6's '0.150 W/m2' design point"
    )
    # RED: the bus_k keyword (the caller threads the live node)
    cold_w = cryo.tank_heat_w(area, t_sat, 0.0, bus_k=226.9)
    par_cold = _H_Q_PAR_W_M2 * max(0.0, 226.9 - t_sat) / _H_DT_PAR_K
    assert cold_w == pytest.approx(area * par_cold, rel=1e-9)
    assert abs(par_cold - 0.1192) < 0.0005, "canon 16.7's q_par band"
    assert cold_w < default_w, "the cold bus is honestly cheaper"
    # the node-driven bus: the dark farm sags to 226.685 K and the CALLER
    # threads that number (the wiring point is the caller, not the default)
    bus = _bus()
    dark_node = bus.bus_node(_plain_ship(SCALE1_DRY_KG, panels_m2=700.0), 0.0)
    live_w = cryo.tank_heat_w(area, t_sat, 0.0, bus_k=dark_node.t_bus_k)
    assert live_w == pytest.approx(
        area * _H_Q_PAR_W_M2 * max(0.0, dark_node.t_bus_k - t_sat)
        / _H_DT_PAR_K,
        rel=1e-9,
    )
    assert live_w < default_w
