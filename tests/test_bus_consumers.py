"""N45-S2 (night 45): the RED-side INTEGRATION test matrix of the "C-No.2
runtime bus temperature node" batch's CONSUMERS -- the station scan, the ONE
transit quote, the burn-entry gates, the strand-verdict mirroring and the
observability -- pinned per the 16.9 N45-S2 list BEFORE the core lands.

Contract source (authoritative, fixed BEFORE the core; commit ``a38fb85``):
docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 16 -- the gate (16.1), the
pure-function node (16.2), the derived burn-waste member (16.3), the ONE
q_par consumer line (16.4), the observability (16.5), the dated anchor
expectations (16.6), the numerical pins (16.7), the registered leftovers
(16.8) and THE PIN LIST 16.9 N45-S2 (a)-(h).  The kernel core (the new
module ``vnp_sim/engineering/bus_thermal.py`` + the cryo bus_k threading +
the wiring in fleet.py/sim.py) is written IN PARALLEL by the main agent;
this matrix documents the CONTRACT and must fail against the current kernel
for the EXPECTED reasons (ModuleNotFoundError of the node module, TypeError
of the ``bus_k`` keyword, KeyError of the new observation keys, AssertionError
that the refusal code ``bus_overtemp`` is not yet emitted), never for an
ImportError of this file.

The doctrine the batch pins (section 16, one honest book per consumer):

  - 16.1: VON_BUS_THERM, default ON; "0" is the differential escape hatch
    (the same gate class as VON_CRYO) -- at BUS off EVERY consumer reads the
    constant 280 K and the engine gates are gone: byte-identity at both
    VON_CRYO states (night 44 reproduces exactly).
  - 16.2: the node is a PURE function -- NO fields on Ship, no pickle
    migration: the radiator area and the baseline heat derive from the
    design ladder's own scale, the thermostat holds T_BUS_K = 280 K while
    the ONE power book (chain_power_w) feeds the heaters, and a farm-only
    craft beyond the light threshold (~2.9 AU) rides its natural ~226.9 K.
  - 16.3: the burn-window gate: an electric firing set adds its drive waste
    (P_module - F_module*ve/2, ~28 785 W per alive ion module, scaled by
    the already-computed throttle) to the node; overhot (t_bus > 333.15 K)
    refuses ``bus_overtemp`` BEFORE any fuel is priced.  Menu == predicate
    == booking (V-18): the strand verdict mirrors the gate verbatim in
    can_hop (the whole firing set) and can_land (the bus stage alone).
  - 16.4: ONE q_par consumer line: the live cryo consumers thread
    ``bus_k = bus_node(...).t_bus_k`` through the new keyword parameters
    (tank_heat_w / ship_drift_state / drift_(debits|rate)_after_zbo /
    stage_drift_kg_day / transit_debits_at_flux) -- every LEGACY call keeps
    the constant default and stays byte-identical.  design_transit_drift_kg
    (the birth ladder) stays UNTOUCHED.
  - 16.5: additive observability ONLY on a craft with live cryo slots OR an
    electric family in the stack: bus_temp_c (round 1) / bus_hot (bool) /
    bus_heat_w (round 1) in to_view AND the bot observation's ship block;
    uniform stacks gain NO keys; BUS off publishes nothing anywhere.
  - 16.6 (the dated anchor record): the uniform fleet has neither cryo
    slots nor electric families -- the node never runs, the gate is
    unreachable (waste 0.0), the anchors stay byte-identical at BOTH gate
    positions of VON_CRYO.  The designed-LH2 children (NTR + booked blocks)
    are HELD at 280 K on any station by the fission supply: the drift
    tickets stay the night-44 numbers ("no rotation").  A farm-only cryo
    craft beyond the light threshold rides the cold bus: q_par 0.1192
    W/m2 against 0.150 -- honestly cheaper.

The exact pinned API (the names the core must land; every new name is
touched through the lazy `_bus()` accessor or plain dict/keyword reads
INSIDE the tests, so this file collects cleanly against the pre-core
kernel):

  module vnp_sim.engineering.bus_thermal:
    BUS_THERM (env VON_BUS_THERM, default ON), bus_node(ship, flux_w_m2,
    live_draw_w=0.0) -> (t_bus_k, t_natural_k, heat_w, rad_area_m2,
    heater_w, heater_ok, overhot), bus_k_for(ship, flux_w_m2) -> float,
    burn_waste_w(ship, stage) -> float, burn_overhot(ship, stage, theta,
    flux_w_m2) -> bool;
  cryo.py keyword extensions (constant defaults, legacy byte-identity):
    tank_heat_w(..., bus_k=T_BUS_K), ship_drift_state(..., bus_k=T_BUS_K),
    drift_debits_after_zbo / drift_rate_after_zbo(..., bus_k=T_BUS_K),
    stage_drift_kg_day(..., bus_k=T_BUS_K),
    transit_debits_at_flux(..., bus_k=T_BUS_K);
  wiring (pinned BEHAVIOURALLY through the public surface):
    _cryo_drift_scan prices the window at bus_k = bus_node(ship,
    _chain_flux(ship)).t_bus_k; _hop_transit_drift prices the quote at the
    node of its OWN mean chord/intra flux; to_view + the bot ship block
    publish the three keys on the 16.5 condition; travel_to_planet /
    deploy / recall refuse "bus_overtemp" right after the theta<=0 refusal
    and BEFORE any fuel pricing (travel's firing set is None -- the whole
    cluster; deploy/recall fire the bus stage); _orbit_strand_state mirrors
    the gate verbatim (an overhot firing set sets can_hop False, an overhot
    bus stage sets can_land False) while the priced floors stay honest;
    reachable_targets' affordable gains "and not menu_gated" -- the row
    still PRICES (land_ok, the honest floor) but is not executable.

Honest red/green table (verified on the pre-batch HEAD ``a38fb85``, command:
``.venv/bin/python -m pytest tests/test_bus_consumers.py -q`` -- 23 tests,
9 passed, 14 failed, every failure for its expected reason):

    (a) GREEN -- test_s2_a_uniform_lifecycle_is_bus_gate_invariant: the
                 full uniform lifecycle (deploy, a DECIDE grid, recall,
                 another grid) keeps the IDENTICAL to_view, bot observation,
                 event stream and ship books at BOTH bus states, within
                 EACH cryo state -- the anchor fence (trivially green
                 pre-core: no gate exists; the graceful toggle turns real
                 the moment the module lands).
    (a) GREEN -- test_s2_a_cross_cryo_lifecycle_is_honestly_different: the
                 four-way cross-cryo comparison is a FALSE premise -- the
                 rover's Pewee LH2 tank (DRONE_TANK_KIND) boils on the
                 surface under VON_CRYO=1, the recall pump-back returns
                 23 999.4 kg against 24 000.0 (the night-44 witness
                 rotation's own differential, green today and untouched by
                 the bus node: the rover's surface node is its own temp_c).
    (b) GREEN -- test_s2_b_block_ship_drift_lines_are_night44_identical:
                 the designed-LH2 stack with TWO booked blocks parked in the
                 dark (sol-neptune) debits exactly 0.0 per window, banks the
                 night-44 reactor-hours, and every published drift line
                 (the cryo block, the blueprint rows, the stage books)
                 equals the constant-280 hand forms -- the "no rotation"
                 witness anchor that must STAY green when the core lands
                 (the fission supply holds the node at 280 K anywhere).
    (b) GREEN -- test_s2_b_light_threshold_window_is_the_280_walk: the
                 farm-only 5xLH2 stack parked at the light threshold
                 (sol-ceres, 2.768 AU -- the farm feeds the 29.8 kW heaters
                 but not the 59.4 kW coolers) debits EXACTLY the hand
                 bus_k=280 walk (rel 1e-9), and the 226.9 K twin is strictly
                 smaller (the wiring-live differential) -- green today (the
                 scan's constant IS 280), must STAY green (the node holds).
    (b) RED   -- test_s2_b_node_reads_280_at_the_light_threshold:
                 ModuleNotFoundError (the parallel-in-flight node module);
                 post-landing bus_k_for reads EXACTLY 280.0 with heater_ok
                 -- the hold is the NODE's, not the constant's inertia.
    (b) RED   -- test_s2_b_cryo_threading_keyword_carries_the_walk:
                 TypeError: tank_heat_w() got an unexpected keyword argument
                 'bus_k' (the pinned keyword surface); post-landing the
                 keyword form reproduces this file's independent hand heat
                 and the keyword walk reproduces the debiting window.
    (c) RED   -- test_s2_c_dark_window_debits_the_cold_bus: AssertionError
                 -- the dark window (sol-neptune, the farm dead) still
                 debits the constant-280 pricing; post-landing it must read
                 the cold node (0.1192 W/m2 parasitics, strictly cheaper).
    (c) RED   -- test_s2_c_dark_bus_temp_key_reads_the_cold_node: KeyError:
                 'bus_temp_c' (the observability keys do not exist yet);
                 post-landing the key reads ~ -46.5 C, below the 6.9 C hold,
                 and the hand form rebuilt at the OBSERVED key matches the
                 window within the round-1 band.
    (c) RED   -- test_s2_c_dark_telemetry_rotates_down: AssertionError --
                 the blueprint rows and the stage_books lines still carry
                 the 280 K form (34.275 kg/day); post-landing they rotate
                 down to the cold form (27.245 kg/day, ~ -20%).
    (d) RED   -- test_s2_d_travel_refuses_bus_overtemp_before_fuel: the
                 4-module whole-cluster departure (27 550 + 4*28 785 =
                 142 690 W over 100 m2 -> ~342 K > 333.15 K) still FLIES
                 today (travel returns True) -- the refusal code
                 'bus_overtemp' is not yet emitted; post-landing the books
                 must not move and ACTION_FAILED/bus_overtemp must fire.
    (d) RED   -- test_s2_d_all_electric_deploy_and_recall_refuse: craft B
                 (ion cruise AND ion bus) refuses landing_impossible /
                 too_heavy_to_lift today; post-landing both entries refuse
                 'bus_overtemp' first (the gate sits before the ticket
                 pricing) and no book moves.
    (d) GREEN -- test_s2_d_green_anchors_no_over_refusal: the gate must NOT
                 over-refuse: the 3-module cluster (~323 K), the same
                 4-module cluster on a 174 t hull (scale 1.5, ~316 K), the
                 4-module cluster at sol-p2 under theta ~ 0.5 (~300 K -- the
                 throttled waste) all FLY today and must keep flying; the
                 mixed craft lands and ascends on its cold NTP bus stage
                 (deploy+recall True -- the stage threading differential).
    (e) RED   -- test_s2_e_menu_prices_but_refuses_executable:
                 AssertionError -- the menu row still reads affordable=True;
                 post-landing the row PRICES (fuel_kg, land_ok) but
                 affordable reads False (menu_gated).
    (e) RED   -- test_s2_e_strand_verdict_mirrors_the_gate: AssertionError
                 -- can_hop still reads True; post-landing can_hop=False
                 while can_land/can_refine stay True (not stranded) and
                 hop_min_kg still prices (the honest floor); craft B's
                 can_land reads False (the co-occurring overhot branch).
    (f) RED   -- test_s2_f_bus_keys_on_cryo_and_electric_stacks: KeyError:
                 'bus_temp_c' -- the three keys do not exist yet on the cryo
                 stack (sol-ceres, held 6.9 C) nor on the electric storable
                 stack (sol-earth, the family-only condition).
    (f) GREEN -- test_s2_f_uniform_stack_gains_no_keys: the uniform NTR
                 craft publishes NONE of the three keys (today green; the
                 16.5 condition excludes it forever).
    (f) RED   -- test_s2_f_gate_off_publishes_nothing: ModuleNotFoundError
                 (the gate module); post-landing BUS_THERM=0 (default ON)
                 publishes no keys on the cryo stack's views.
    (f) RED   -- test_s2_f_gate_off_refuses_nothing: ModuleNotFoundError
                 (the gate module); post-landing BUS off makes craft A's
                 overhot departure fly again and the verdict keep can_hop
                 (the differential escape hatch), no keys on its view.
    (g) GREEN -- test_s2_g_no_new_ship_attributes: the scan + every
                 observation + the menu + the verdict leave sorted(vars())'s
                 KEY SET untouched on a uniform and a designed craft (the
                 node is derived, never stored); green today, must stay so.
    (g) GREEN -- test_s2_g_pickle_round_trip_resumes_the_drift_state: the
                 pickle round-trip keeps the attribute set and every drift
                 book, and the resumed scan's next window debits exactly the
                 fresh twin's; green today (the 3-R lazy books).
    (h) RED   -- test_s2_h_farm_only_transit_is_cheaper_than_the_constant:
                 AssertionError -- the intra quote still equals the
                 constant-280 twin (614 494.5 kg of LH2 over the
                 ceres->jupiter leg); post-landing the cold node prices
                 ~496 086 kg (strictly cheaper -- the cold cruise).
    (h) GREEN -- test_s2_h_block_ship_transit_quote_is_zero: the block
                 ship's quote reads EXACTLY 0.0 today (the fission book
                 fully intercepts -- the night-44 anchor) and the hand cold
                 walk with the same reactor surplus is 0.0 too -- no bus
                 rotation can create a debit where the book intercepts.
    (h) RED   -- test_s2_h_new_signature_reconciles_the_kernel_quote:
                 ModuleNotFoundError (the node module); post-landing the
                 NEW signature called with bus_k = bus_k_for(ship, mean
                 flux) reproduces the kernel's quote to 1e-9 -- the
                 FULL-PRECISION node book (the round-1 bus_temp_c display
                 never feeds back into physics; the dated integration
                 reconciliation).

Contract ambiguities and the honest readings this matrix pins (the minimal
reconciliations, listed for the core's author):

  1. "a hand-computed tank_heat_w(..., bus_k=280.0) walk" (the held-280
     pin): the matrix carries BOTH an INDEPENDENT retyped hand walk (the
     oracle discipline -- green today) and the pinned NEW-SIGNATURE calls
     (RED: TypeError) -- the anchor stays green while the keyword surface
     is proven by its own failure.
  2. "after the existing theta <= 0 refusal ... BEFORE any fuel pricing"
     (deploy/recall): pinned as IMMEDIATELY after the theta refusal --
     before the rover checks, the depot line and the landing/ascent
     ticket.  Craft B (all-electric) is the discriminating scene: its
     landing/ascent ticket is None by TWR, so a gate placed after the
     ticket would answer landing_impossible / too_heavy_to_lift; the pin
     demands 'bus_overtemp'.
  3. The can_land overhot mirror is structurally CO-OCCURRENT with
     landing_impossible: only an ELECTRIC bus stage can run the waste
     member, and its 3.3 N/module cluster can never arrest the fall -- the
     ticket is None first.  No discriminating scene exists; the pin holds
     the non-over-refusal direction (craft A's can_land stays True on its
     cold NTP bus) plus craft B's can_land False (consistent at all times).
  4. The verdict's hop floor under an overhot firing set: the menu pin's
     own doctrine ("the row still PRICES -- the honest floor") extends to
     the predicate: can_hop False with hop_min_kg still priced (not None).
  5. The scan's SURPLUS ages INSIDE the window: chain_power_w reads the
     live panel_health at the debiting tick, so the honest hand walk reads
     the POST-step power book (a spawn-tick surplus is off by ~3e-6 on the
     partially-intercepted slot -- the scratch lesson this file bakes in).
  6. The (a) four-way cross-cryo byte-identity is a FALSE premise: the
     uniform SHIP is cryo-invariant, but its DEPLOYED ROVER is not (the
     Pewee LH2 row DRONE_TANK_KIND boils on the surface under VON_CRYO=1
     and the recall pump-back honestly returns less) -- the matrix pins
     the two WITHIN-cryo pairs and records the differential as its own
     green witness.
  7. The canon's 226.9 K / 342.2 K are the canon's own roundings: with the
     kernel's SIGMA the baseline natural node reads 226.685 K (bus_temp_c
     -46.5 C) and the 4-module burn window ~342 K -- every conclusion
     (below 280, above 333.15) is unchanged.
  8. "a farm-only 5xLH2 stack" (the ~29.8 kW heaters / ~59.3 kW coolers at
     sol-ceres): the fixture -- five equal LH2 stages at dry 100 t,
     fuel_frac 3.0 -- reproduces 29.806 kW / 59.38 kW; the scene guards
     assert the PROPERTIES (the farm feeds the heaters, starves the
     coolers) through the kernel's own books, never the painted numbers.

Oracle discipline: every number is either the kernel's own pure function
(chain_power_w, reactor_supply_w, ship_cryo_slots, tank_area_m2,
book_cluster_burn, _hop_candidates, _hop_transit_drift,
_orbit_strand_state, reachable_targets) or THIS file's independent hand
formula written straight from canon 14.4/16.2/16.3/16.7 (the `_hand_*`
helpers, with the constants retyped and cross-checked against the kernel's
single homes in the (b) pins).  No wall clock, no RNG beyond the seeded
universes the fixtures build; every scene runs on DECIDE grids.  The
drift scenes need the REAL measured universe (the real_env fixture: the
conftest default is the legacy generation and sol-ceres/sol-neptune/
sol-earth only exist there); since N54 the GATE family rides the same
REAL universe (sol-mercury/sol-earth/sol-ceres -- see the constants
block below for the dated reseed record), and only the UNIFORM family
keeps the legacy battery-default worlds (sol-p1 at 0.199 AU).
"""

from __future__ import annotations

import math
import pickle

import pytest

from vnp_sim.core.si import DECIDE_EVERY_TICKS, SIGMA, TICK_SECONDS
from vnp_sim.engineering.components import REAGENTS
from vnp_sim.engineering.fleet_design import local_flux_w_m2
from vnp_sim.engineering.production import chain_power_w
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.sim import SimState, reactor_supply_w

# NOTE (RED discipline): vnp_sim.engineering.bus_thermal is a NEW kernel
# module written IN PARALLEL with this matrix.  It is touched ONLY through
# the lazy `_bus()` accessor inside the tests (ModuleNotFoundError pre-core,
# never an ImportError of this file); the graceful `_set_bus_gate()` helper
# keeps the GREEN anchors green before the module lands.  The cryo keyword
# extensions are read via plain keyword calls inside the tests (TypeError
# pre-core) and the observation keys via plain dict subscript (KeyError).

SEED = 42  # the battery-default legacy universe (the conftest default)
TRAITS = {"boldness": 0.5, "drive": 0.5, "patience": 0.5, "curiosity": 0.5}
NTP = "nuclear-thermal"
ION = "electric-ion"
# The legacy gate scenes: sol-p1 (0.199 AU -- the farm feeds the whole
# cluster, theta 1) and sol-p2 (1.258 AU -- theta ~ 0.5, the throttled
# waste).
# THE N54 RESEED (dated; the N53 ledger's route-block repair, measured in
# scripts/n54_gate_probe.py / n54_scene_probe.py / n54_min1_probe.py /
# n54_final_probe.py before any pin edit): the seed-42 legacy pair
# sol-p1 <-> sol-p2 has a Hohmann dv of 33,651.6 m/s -- past the V-19
# single-tank corner for every BOTH-STAGE layout of the gate family (the
# NTP stage's flow share is 1.0: its own tank must carry the whole
# price), and the ION-DOMINANT (0.75, 0.25) layouts that DO book the
# transit ion-alone strand the craft structurally on that pair (no
# single layout both hops the route and lands/ascends at sol-p1, and the
# return ticket can never fit the post-hop tank -- the honest one-way
# trap, the measured MIN-1 refusals).  The repair is the ledger's own
# branch 1 -- reseed the gate family onto worlds that host the ladder --
# and the measured truth keeps the thermal substance BIT-IDENTICAL: the
# node's burn window reads ONLY the throttle and the hull scale (canon
# 16.7: t_nat = (heat/(2*e*sigma*A))**0.25 has NO solar term), so at any
# theta-1 station the whole 342/323.2/316.2 K window family stands
# unchanged.  The REAL universe hosts it:
#   GATE_HOME   sol-mercury (0.387 AU -- the farm feeds the whole
#               8-module cluster: theta 1.0, window 341.97 K = the
#               canon's own 342.0 pin, measured);
#   GATE_FAR    sol-ceres (2.768 AU -- the small landable target: the
#               row prices the ion-alone transit + the cheap landing
#               reserve, land_ok True);
#   GATE_THROT  sol-earth (1.0 AU -- the throttled anchor: theta 0.789,
#               window 326.38 K, the DATED re-pin of the 300.5 K /
#               theta-0.5 pair that belonged to the legacy sol-p2).
GATE_STAR = "sol"
GATE_WORLD = "sol-mercury"  # the overhot station (real_env since N54)
GATE_FAR_WORLD = "sol-ceres"  # the landable target (real_env since N54)
GATE_THROTTLE_WORLD = "sol-earth"  # the throttled anchor station
# The UNIFORM family keeps the legacy battery universe (no route needed).
UNIFORM_WORLD = "sol-p1"
# The real-measured drift scenes (real_env): the light threshold, the dark
# and the electric-family observation world.
DRIFT_STAR = "sol"
DRIFT_LIGHT = "sol-ceres"  # 2.768 AU: the farm feeds the heaters, not the coolers
DRIFT_DARK = "sol-neptune"  # 30.178 AU: the farm is dead
DRIFT_HOME = "sol-earth"  # 1.0 AU: the electric stack's held node
DRIFT_FAR_TGT = "sol-jupiter"  # 5.204 AU: the cold intra leg for the quote pins
LH2_DENSITY = 71.0  # REAGENTS["LH2"].density_kg_m3 (cross-checked in (b))

# --- THIS file's independent hand constants (canon 14.3/14.4, retyped) -------
_H_CMB_K = 2.7
_H_ALPHA_COV = 0.20
_H_EPS_COV = 0.90
_H_Q_MLI = 0.75
_H_T_REF_K = 290.0
_H_Q_PAR = 0.15
_H_DT_PAR_K = 260.0
_H_TSAT = 20.3
_H_HVAP = 445_400.0
_H_COP_FRAC = 0.23
_H_T_HOT_K = 300.0

# --- THIS file's independent node constants (canon 16.2/16.3/16.7) -----------
_NODE_ROVER_KG = 6_000.0  # == engineering.drone.DRONE_TOTAL_DRY_KG
_PROBE_DRY_KG = 120_000.0  # == engineering.probe.PROBE_TOTAL_DRY_KG
_REF_ROVER_COUNT = 2  # the reference complement (the ladder's own)
_BUS_EMISS = 0.92  # two-sided radiator emittance (one school)
_BUS_SINK_K = 2.7  # the rejection sink
_BUS_HOT_K = 333.15  # the radiator bank's own temp_max (60 C)
_T_HOLD_K = 280.0  # == cryo.T_BUS_K (the thermostatted design point)
_AVIONICS_W = 600.0  # the p-computer avionics wattage
_MACHINERY_W = 77_000.0  # the five production machines' total draw
_DUTY_PAYLOAD = 0.35  # the plant duty baseline (27 550 W * scale)
_ION_POWER_W = 96_600.0  # the NEXT-C catalog PPU budget (96.6 kW/module)
_ION_THRUST_N = 3.30
_ION_UE_MS = 41_100.0
_ION_WASTE_W = _ION_POWER_W - _ION_THRUST_N * _ION_UE_MS / 2.0  # 28 785 W
_BASELINE_W = _AVIONICS_W + _MACHINERY_W * _DUTY_PAYLOAD  # 27 550 W
_BUS_KEYS = ("bus_temp_c", "bus_hot", "bus_heat_w")


@pytest.fixture()
def real_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests/test_first_departure.py contract: these sims see the REAL
    measured universe (the battery default is the legacy generation; the
    measured system carries sol-ceres at 2.768 AU, sol-neptune at 30.178 AU
    and sol-earth at exactly 1 AU -- the stations the node's farm-side
    story needs)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEXT", raising=False)


def _cryo():
    """The night-43/44 module (the landfall this batch threads): imported
    lazily, the N43/N44 matrix discipline."""
    from vnp_sim.engineering import cryo

    return cryo


def _bus():
    """The parallel-in-flight node module (canon 16.2): imported INSIDE the
    tests so the file collects cleanly against the pre-core kernel."""
    import vnp_sim.engineering.bus_thermal as bus_thermal

    return bus_thermal


def _set_bus_gate(monkeypatch: pytest.MonkeyPatch, on: bool) -> None:
    """Flip the VON_BUS_THERM gate when the parallel module has landed; a
    no-op pre-core (no gate exists to differ -- the GREEN anchors keep
    their meaning at both stages of the batch)."""
    try:
        bus = _bus()
    except ImportError:
        return
    monkeypatch.setattr(bus, "BUS_THERM", on)


def _of(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e.get("event") == kind]


# ---------------- scene helpers (the honest channels only) -------------------


def _uniform(sim: SimState, ship_id: str, star: str, planet: str):
    """A UNIFORM craft (no stage_families): the plain spawn -- the legacy NTP
    cluster, the witness/anchor class.  Full tank, ORBITING."""
    sim.spawn_ship(ship_id, star, planet, is_bot=False)
    ship = sim.ships[ship_id]
    assert not ship.stage_families, "scene guard: the uniform spawn"
    ship.state = "ORBITING"
    ship.set_tanks(ship.fuel_cap_kg)
    sim.drain_events()
    return ship


def _designed(
    sim: SimState,
    ship_id: str,
    kinds: tuple[str, ...],
    *,
    fams: tuple[str, ...] | None = None,
    star: str,
    planet: str,
    engines: int = 2,
    dry: float = 100_000.0,
    fuel_frac: float = 3.0,
    shares: tuple[float, ...] | None = None,
    reactor_blocks: int = 0,
):
    """A DESIGNED stack through the genome DESIGN channel (the night-43/44
    idiom): per-stage families and tank kinds, every tank filled to its own
    cap, the per-stage stocks synced into the pool.  The 5xLH2 drift fixture
    (five equal LH2 stages at dry 100 t) and the ion/NTP gate fixtures (two
    storable stages at dry 120 t / 174 t) both come from here."""
    n = len(kinds)
    fams = fams or (NTP,) * n
    genome = Genome(
        engine_name=fams[0],
        stages=n,
        dry_kg=dry,
        rover_count=_REF_ROVER_COUNT,
        fuel_frac=fuel_frac,
        hold_frac=1.0,
        engines=engines,
        stage_engines=tuple(fams),
        stage_fuel_frac=tuple(shares or (1.0 / n,) * n),
        stage_tank_kinds=tuple(kinds),
        reactor_blocks=reactor_blocks,
        traits=dict(TRAITS),
    )
    sim.spawn_ship(ship_id, star, planet, is_bot=False, genome=genome)
    ship = sim.ships[ship_id]
    assert ship.stage_families and ship.stage_structs, (
        "scene guard: the designed genome built a stack"
    )
    ship.state = "ORBITING"
    ship._seed_stage_stocks_once()
    for st in ship.stage_structs:
        st.propellant_kg = st.propellant_cap_kg
        if st.propellant_kind_2:
            st.propellant_2_kg = st.propellant_cap_2_kg
    ship._sync_fuel_from_stocks()
    sim.drain_events()
    return ship


def _lh2_farm_stack(sim: SimState, ship_id: str, *, planet: str, blocks: int = 0):
    """The farm-only 5xLH2 stack of the (b)/(c)/(h) scenes: five equal LH2
    stages, dry 100 t (node scale 88/108 -- the 29.8 kW heaters), fuel_frac
    3.0 (five 270 t spheres -- the 59.4 kW coolers), optionally with booked
    fission blocks (the 16.6 held-280 child)."""
    return _designed(
        sim,
        ship_id,
        ("LH2",) * 5,
        star=DRIFT_STAR,
        planet=planet,
        engines=2,
        dry=100_000.0,
        fuel_frac=3.0,
        shares=(0.2,) * 5,
        reactor_blocks=blocks,
    )


def _gate_stack(
    sim: SimState,
    ship_id: str,
    *,
    engines: int = 4,
    dry: float = 120_000.0,
    star: str = GATE_STAR,
    planet: str = GATE_WORLD,
    fams: tuple[str, ...] = (ION, NTP),
    drain_kg: float = 0.0,
    hold_kg: float = 0.0,
    shares: tuple[float, ...] = (0.25, 0.75),
    fuel_frac: float = 3.0,
):
    """The gate scene stack: an ion cruise stage over an NTP bus stage
    (storable tanks, `engines` modules per stage) at dry `dry` -- craft A
    (the 16.3 overhot departure) or craft B (all-electric, fams=(ION, ION)).
    `drain_kg` empties tank room per stage (the can_refine scene) and
    `hold_kg` loads ore.

    N54 (dated): the flight-needing scenes grow the ion share SYMMETRIC
    (0.5, 0.5) -- the 9fa167b cluster_burn_unification (d)/(e) precedent
    ("the design grows the ION tank share ... and the row books on the
    cruise alone (fire == (0,))") -- and the measured GATE_FAR route
    prices the transit ion-alone on the real stack; the (0.25, 0.75)
    bus-dominant default stays the honest layout for the pure-refusal
    scenes and the landing/ascension anchor."""
    ship = _designed(
        sim,
        ship_id,
        ("storable", "storable"),
        fams=fams,
        star=star,
        planet=planet,
        engines=engines,
        dry=dry,
        fuel_frac=fuel_frac,
        shares=shares,
    )
    if drain_kg > 0.0:
        for st in ship.stage_structs:
            st.propellant_kg = st.propellant_cap_kg - drain_kg
        ship._sync_fuel_from_stocks()
    if hold_kg > 0.0:
        ship.hold_kg = hold_kg
        from vnp_sim.engineering.production import ensure_stocks

        ensure_stocks(ship)
    sim.drain_events()
    return ship


def _books(ship) -> tuple:
    """The lifecycle book snapshot: the scalars and ledgers the entry calls,
    the scan and the observations can honestly move (the byte-identity
    comparisons of pin (a) and the no-fuel-moves half of pin (d))."""
    return (
        ship.state,
        ship.fuel_kg,
        ship.dry_kg,
        ship.hold_kg,
        float(getattr(ship, "boiled_kg", 0.0)),
        float(getattr(ship, "zbo_draw_w_s", 0.0)),
        int(getattr(ship, "cryo_tick", -1)),
        list(getattr(ship, "reactor_s", ())),
        ship.engine_hours,
        ship.bus_wear,
        ship.panel_health,
        ship.rover_slots,
        ship.rover_planet_id,
        ship.hops,
        len(ship.visited_stars),
        ship.nav_burn_no,
        [st.propellant_kg for st in getattr(ship, "stage_structs", ())],
        [st.propellant_2_kg for st in getattr(ship, "stage_structs", ())],
    )


# ------- the independent hand oracles (canon 14.4 + 16.2/16.3, retyped) --------
# These are NOT the kernel's formulas: they are this file's own reading of
# the contract, with the constants typed above independently and
# cross-checked against the kernel's single homes in the (b) pins.


def _hand_area_m2(cap_kg: float, density_kg_m3: float) -> float:
    """Canon 14.2: the sphere-equivalent shell of a tank sized by its CAP."""
    volume = cap_kg / density_kg_m3
    return (36.0 * math.pi) ** (1.0 / 3.0) * volume ** (2.0 / 3.0)


def _hand_tank_heat_w(area_m2: float, t_sat_k: float, flux_w_m2: float,
                      bus_k: float) -> float:
    """Canon 14.4 + the 16.4 bus_k thread: the two-term ingress -- the MLI
    band rescaled by the shell's radiative balance, clamped when the sky is
    colder than the tank, plus the bus parasitics at the LIVE node."""
    if area_m2 <= 0.0:
        return 0.0
    f = max(0.0, float(flux_w_m2))
    t_env = (_H_CMB_K ** 4 + _H_ALPHA_COV * f / (4.0 * _H_EPS_COV * SIGMA)) ** 0.25
    t_env4 = t_env ** 4
    denom = _H_T_REF_K ** 4 - t_sat_k ** 4
    mli = 0.0
    if denom > 0.0 and t_env4 > t_sat_k ** 4:
        mli = _H_Q_MLI * (t_env4 - t_sat_k ** 4) / denom
    par = _H_Q_PAR * max(0.0, bus_k - t_sat_k) / _H_DT_PAR_K
    return area_m2 * (mli + par)


def _hand_cop(t_sat_k: float) -> float:
    """Canon 14.6: COP = 23% of Carnot at the cooler's radiator side."""
    return _H_COP_FRAC * t_sat_k / (_H_T_HOT_K - t_sat_k)


def _hand_walk(cryo, ship, flux_w_m2: float, surplus_w: float, bus_k: float):
    """THIS file's own mirror of the ZBO walk (canon 14.4-14.6 with the 16.4
    thread): per-slot heat by the hand two-term form, the cooler's demand by
    the Carnot-fraction COP, the surplus threaded in the ship's own listing
    order, the numeric floor of a full interception.  Returns the per-slot
    ((stage, kind, kg/s)...) rates and the window's draw in W."""
    rates = []
    draw = 0.0
    left = max(0.0, float(surplus_w))
    for j, kind, cap, stock, t_sat, h_vap in cryo.ship_cryo_slots(ship):
        if stock <= 0.0:
            continue  # an empty tank has no liquid to boil (canon 14.2)
        heat = _hand_tank_heat_w(
            _hand_area_m2(cap, REAGENTS[kind].density_kg_m3), t_sat,
            flux_w_m2, bus_k,
        )
        demand = heat / _hand_cop(t_sat)
        w_int = min(demand, left)
        left -= w_int
        draw += w_int
        net = heat - w_int * _hand_cop(t_sat)
        if net <= 1e-9:
            continue  # the numeric floor of a full interception
        rates.append((j, kind, net / h_vap))
    return rates, draw


def _node_scale(ship) -> float:
    """Canon 16.2: the design ladder's own scale (probe.py's p-radiator
    basis, retyped): (dry - rovers)/(120 t - the reference rovers)."""
    rovers = int(getattr(ship.genome, "rover_count", _REF_ROVER_COUNT))
    return max(0.0, float(ship.dry_kg) - rovers * _NODE_ROVER_KG) / (
        _PROBE_DRY_KG - _REF_ROVER_COUNT * _NODE_ROVER_KG
    )


def _rad_area_m2(ship) -> float:
    return 100.0 * _node_scale(ship)


def _baseline_heat_w(ship) -> float:
    """Canon 16.2: (600 + 77 000*DUTY_PAYLOAD)*scale = 27 550*scale W."""
    return _BASELINE_W * _node_scale(ship)


def _rejection_w(t_k: float, area_m2: float) -> float:
    return 2.0 * _BUS_EMISS * SIGMA * (t_k ** 4 - _BUS_SINK_K ** 4) * area_m2


def _t_natural_k(heat_w: float, area_m2: float) -> float:
    """Canon 16.7: t_nat = (heat/(2*e*sigma*A))^(1/4) -- scale-invariant on
    the baseline (heat and area both linear in scale)."""
    return (heat_w / (2.0 * _BUS_EMISS * SIGMA * area_m2)) ** 0.25


def _heater_demand_w(ship, area_m2: float, t_nat_k: float) -> float:
    """Canon 16.2: the heaters that hold 280 K = rejection(280) -
    rejection(t_nat), clamped at zero (a bus already hotter needs none)."""
    return max(0.0, _rejection_w(_T_HOLD_K, area_m2) - _rejection_w(t_nat_k, area_m2))


def _hand_t_bus_k(ship, flux_w_m2: float, live_draw_w: float = 0.0) -> float:
    """Canon 16.2/16.3: the whole node in one hand form -- the baseline +
    the burn-window live draw over the ladder radiator, the thermostat held
    at 280 K while the ONE power book feeds the heaters, the natural
    temperature otherwise."""
    area = _rad_area_m2(ship)
    heat = _baseline_heat_w(ship) + max(0.0, live_draw_w)
    t_nat = _t_natural_k(heat, area)
    if t_nat >= _T_HOLD_K:
        return t_nat
    supply = chain_power_w(ship, flux_w_m2)
    if supply >= _heater_demand_w(ship, area, t_nat):
        return _T_HOLD_K
    return t_nat


def _burn_window_t_k(ship, theta: float, alive_ion_modules: int,
                      flux_w_m2: float) -> float:
    """Canon 16.3: the burn-window node -- the firing set's drive waste
    (alive modules x 28 785 W, scaled by the throttle the burn already
    computed) rides the baseline heat."""
    waste = alive_ion_modules * _ION_WASTE_W * max(0.0, min(1.0, float(theta)))
    return _hand_t_bus_k(ship, flux_w_m2, live_draw_w=waste)


# ---------------- (a) the uniform byte-identity, both gate pairs --------------


def test_s2_a_uniform_lifecycle_is_bus_gate_invariant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) GREEN anchor (16.9 (a); canon 16.1/16.6): a UNIFORM craft's full
    lifecycle -- deploy, one DECIDE grid, recall, another grid -- keeps the
    IDENTICAL to_view, bot observation, event stream and ship books at BOTH
    bus gate states, WITHIN each cryo state.  The uniform stack has no cryo
    slots and no electric family: the node never prices anything, the waste
    member reads 0.0, the burn gates never trip (the baseline bus is held
    at 280 K on the lit station).  Trivially green pre-core (no gate exists
    to differ); the graceful toggle turns real the moment the module lands
    and this fence must hold."""
    def _scene() -> tuple:
        sim = SimState.create(SEED)
        ship = _uniform(sim, "A-U1", GATE_STAR, UNIFORM_WORLD)
        assert sim.deploy(ship.id) is True  # lands + fabricates the rover
        sim.step(DECIDE_EVERY_TICKS)
        assert sim.recall(ship.id) is True  # the pump-back runs
        sim.step(DECIDE_EVERY_TICKS)
        books = _books(ship)
        obs = ship.to_view(sim.tick, sim)
        bot = sim._bot_observation(ship)
        evs = sim.drain_events()
        return books, obs, bot, evs

    cryo = _cryo()
    for cryo_on in (True, False):
        monkeypatch.setattr(cryo, "CRYO", cryo_on)
        _set_bus_gate(monkeypatch, True)
        on_books, on_obs, on_bot, on_evs = _scene()
        _set_bus_gate(monkeypatch, False)
        off_books, off_obs, off_bot, off_evs = _scene()
        # the WHOLE lifecycle: byte-identical at both bus states
        assert on_books == off_books, "the books are bus-invariant"
        assert on_obs == off_obs, "the ship view is bus-invariant"
        assert on_bot == off_bot, "the bot observation is bus-invariant"
        assert on_evs == off_evs, "the event stream is bus-invariant"
        # scene guard: the lifecycle really exercised the rover channel
        assert _of(on_evs, "ROVER_FUEL_TRANSFERRED"), (
            "the pump-back fired (the cryo differential's carrier)"
        )
        assert _of(on_evs, "SHIP_LANDED") and _of(on_evs, "SHIP_ORBITING")


def test_s2_a_cross_cryo_lifecycle_is_honestly_different(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) GREEN witness (16.9 (a), the anchor-honesty doctrine of 16.6):
    the four-way CROSS-cryo comparison is a FALSE premise and this matrix
    says so with a live scene -- the uniform SHIP is cryo-invariant but its
    DEPLOYED ROVER is not: the rover's tank is the Pewee LH2 row
    (DRONE_TANK_KIND) and it boils on the surface under VON_CRYO=1, so the
    recall's pump-back honestly returns less propellant.  Pin (a) holds the
    two WITHIN-cryo pairs; the differential below is the night-44 witness
    rotation's own record, green today and untouched by the bus node (the
    rover's surface node is its own temp_c, never the ship bus)."""
    def _scene() -> tuple:
        sim = SimState.create(SEED)
        ship = _uniform(sim, "A-U2", GATE_STAR, UNIFORM_WORLD)
        assert sim.deploy(ship.id) is True
        sim.step(DECIDE_EVERY_TICKS)
        assert sim.recall(ship.id) is True  # the pump-back fires at boarding
        books = _books(ship)
        evs = sim.drain_events()
        return books, evs

    cryo = _cryo()
    monkeypatch.setattr(cryo, "CRYO", True)
    books_on, evs_on = _scene()
    monkeypatch.setattr(cryo, "CRYO", False)
    books_off, evs_off = _scene()
    # the rover boiled under the cryo gate: the pump-back returned less
    tr_on = _of(evs_on, "ROVER_FUEL_TRANSFERRED")
    tr_off = _of(evs_off, "ROVER_FUEL_TRANSFERRED")
    assert tr_on and tr_off, "scene guard: both lifecycles pumped back"
    assert tr_on[0]["fuel_kg"] < tr_off[0]["fuel_kg"], (
        "the boiled rover returns less propellant under VON_CRYO=1"
    )
    assert books_on != books_off, (
        "the cross-cryo books differ: the four-way comparison is a false "
        "premise (the rover's own cryo tank, not the ship's)"
    )
    # every OTHER event is identical EXCEPT the ASCENT_BURN's own
    # fuel_spent_kg: V-19 (canon 23.1) prices the ascent from the REAL
    # ignition stack, so the pump-back's boiled differential propagates
    # into the ticket HONESTLY (measured N54, scripts/n54_residual_probe.py:
    # 240,122.0 kg under CRYO=1 vs 240,122.2 kg under CRYO=0 -- the leaner
    # tank books the leaner ticket; pre-V-19 the load form was tank-blind
    # and the two streams were byte-equal -- the dated re-expression of the
    # pin_i class: the event SCHEMA stays identical, the NUMBERS ride the
    # fly book's own stack).
    asc_on = _of(evs_on, "ASCENT_BURN")
    asc_off = _of(evs_off, "ASCENT_BURN")
    assert len(asc_on) == 1 and len(asc_off) == 1, (
        "scene guard: both lifecycles ascended"
    )
    on_fields = {k: v for k, v in asc_on[0].items() if k != "fuel_spent_kg"}
    off_fields = {k: v for k, v in asc_off[0].items() if k != "fuel_spent_kg"}
    assert on_fields == off_fields, "the ascent SCHEMA is cryo-identical"
    assert asc_on[0]["fuel_spent_kg"] < asc_off[0]["fuel_spent_kg"], (
        "the boiled pump-back books the honest leaner ascent ticket"
    )
    rest_on = [
        e for e in evs_on
        if e.get("event") not in ("ROVER_FUEL_TRANSFERRED", "ASCENT_BURN")
    ]
    rest_off = [
        e for e in evs_off
        if e.get("event") not in ("ROVER_FUEL_TRANSFERRED", "ASCENT_BURN")
    ]
    assert rest_on == rest_off


# ---------------- (b) the designed-LH2 "no rotation" anchors -----------------


def test_s2_b_block_ship_drift_lines_are_night44_identical(real_env) -> None:
    """(b) GREEN anchor (16.9 (b); canon 16.6, the dated record): the
    designed-LH2 child with TWO booked fission blocks parked in the DARK
    (sol-neptune -- the farm is dead there) is HELD at 280 K by the fission
    supply on any station: the window debits read EXACTLY 0.0 (the 200 kW
    book fully intercepts the ~53 kW cooler demand), the night-44
    reactor-hours bank, and every published drift line -- the cryo block,
    the blueprint stage rows, the stage books -- equals the constant-280
    hand forms.  "The witness gate-ON differential is ZERO" -- the rotation
    this batch must NOT create; green today, must STAY green when the node
    lands."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "B-BLK", planet=DRIFT_DARK, blocks=2)
    flux = sim._chain_flux(ship)
    # the pure-form fence: this file's constants are the kernel's homes
    assert cryo.T_BUS_K == _T_HOLD_K
    assert cryo.Q_PAR_W_M2 == _H_Q_PAR
    assert cryo.DT_PAR_K == _H_DT_PAR_K
    assert cryo.LH2_TSAT_K == _H_TSAT
    assert cryo.LH2_HVAP_J_KG == _H_HVAP
    assert REAGENTS["LH2"].density_kg_m3 == LH2_DENSITY
    assert reactor_supply_w(ship) == 200_000.0, "two fresh SP-100-class blocks"
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    # the hand 280 forms this window's numbers must equal
    rates280, _draw280 = _hand_walk(
        cryo, ship, flux, chain_power_w(ship, flux), _T_HOLD_K
    )
    assert rates280 == [], "scene guard: the fission book fully intercepts"
    passive_day = sum(
        _hand_tank_heat_w(
            _hand_area_m2(cap, LH2_DENSITY), _H_TSAT, flux, _T_HOLD_K
        ) / _H_HVAP * 86400.0
        for _j, _k, cap, _s, _t, _h in cryo.ship_cryo_slots(ship)
    )
    demand_w = sum(
        _hand_tank_heat_w(
            _hand_area_m2(cap, LH2_DENSITY), _H_TSAT, flux, _T_HOLD_K
        ) / _hand_cop(_H_TSAT)
        for _j, _k, cap, _s, _t, _h in cryo.ship_cryo_slots(ship)
    )
    assert demand_w < 200_000.0, "scene guard: the blocks cover the coolers"
    # --- the window: zero debits, banked hours, the night-44 anchor ----
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.step(2 * DECIDE_EVERY_TICKS)  # the stamp grid + one debiting window
    post = [st.propellant_kg for st in ship.stage_structs]
    assert post == pre, "the held-280 window debits exactly nothing"
    assert ship.boiled_kg == 0.0
    assert ship.zbo_draw_w_s == pytest.approx(demand_w * dt, rel=1e-9)
    assert list(ship.reactor_s) == pytest.approx([dt, dt], rel=1e-12), (
        "the night-44 ZBO reactor-hours anchor"
    )
    # --- every published drift line is the constant-280 form -----------
    view = ship.to_view(sim.tick, sim)
    assert "cryo" in view
    assert view["cryo"]["rate_kg_day"] == pytest.approx(
        round(passive_day, 3), abs=1e-9
    )
    assert view["cryo"]["zbo_w"] == pytest.approx(round(demand_w, 1), abs=1e-9)
    per_stage_day = passive_day / 5.0
    for row in view["blueprint"]["stages"]:
        assert row["drift_kg_day"] == pytest.approx(
            round(per_stage_day, 3), abs=1e-9
        ), "the blueprint row keeps the night-44 number"
    bot = sim._bot_observation(ship)
    for entry in bot["ship"]["stage_books"]:
        assert entry["drift_kg_day"] == pytest.approx(
            round(per_stage_day, 3), abs=1e-9
        ), "the stage book keeps the night-44 number"


def test_s2_b_light_threshold_window_is_the_280_walk(real_env) -> None:
    """(b) GREEN anchor (16.9 (b); canon 16.4/16.6): the farm-only 5xLH2
    stack parked at the LIGHT THRESHOLD (sol-ceres, 2.768 AU) debits
    EXACTLY the night-44 constant behavior -- the farm feeds the 29.8 kW
    heaters (the node HOLDS 280 K) while it cannot feed the 59.4 kW
    coolers (the window debits the un-intercepted remainder).  The window
    equals the hand bus_k=280 walk to rel 1e-9, and the 226.9 K twin is
    STRICTLY smaller -- the wiring-live differential: had the scan read the
    natural bus, the numbers would differ.  Green today (the scan's
    constant IS 280); the core must keep every number when the node lands."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "B-FARM", planet=DRIFT_LIGHT)
    flux = sim._chain_flux(ship)
    slots = cryo.ship_cryo_slots(ship)
    assert len(slots) == 5 and all(k == "LH2" for _j, k, *_r in slots)
    assert flux == pytest.approx(local_flux_w_m2(1.0, 2.768), rel=1e-9), (
        "scene guard: the real measured Ceres orbit"
    )
    # the light-threshold scene: the farm feeds the heaters, not the coolers
    area = _rad_area_m2(ship)
    t_nat = _t_natural_k(_baseline_heat_w(ship), area)
    heater_w = _heater_demand_w(ship, area, t_nat)
    supply = chain_power_w(ship, flux)
    assert heater_w == pytest.approx(29_806.0, rel=2e-3), (
        "the canon's own ~29.8 kW heater demand at node scale 88/108"
    )
    assert supply > heater_w, "the farm feeds the heaters (the node holds)"
    demand280 = sum(
        _hand_tank_heat_w(
            _hand_area_m2(cap, LH2_DENSITY), _H_TSAT, flux, _T_HOLD_K
        ) / _hand_cop(_H_TSAT)
        for _j, _k, cap, _s, _t, _h in slots
    )
    assert demand280 == pytest.approx(59_380.0, rel=2e-3), (
        "the canon's own ~59.3 kW cooler demand (five 270 t spheres)"
    )
    assert demand280 > supply, "the coolers are NOT fully fed (debits > 0)"
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.step(2 * DECIDE_EVERY_TICKS)  # the stamp grid + one debiting window
    post = [st.propellant_kg for st in ship.stage_structs]
    # the honest oracle reads the power book at the DEBITING tick (the
    # panel dose ages inside the window -- the ambiguity note 5)
    walk280, draw280 = _hand_walk(
        cryo, ship, flux, chain_power_w(ship, flux), _T_HOLD_K
    )
    exp = [0.0] * 5
    for j, _kind, rate in walk280:
        exp[j] += rate * dt
    deltas = [q - p for p, q in zip(post, pre, strict=True)]
    for j, (got, want) in enumerate(zip(deltas, exp, strict=True)):
        assert got == pytest.approx(want, rel=1e-9, abs=1e-12), (
            f"stage {j}: the window is the hand bus_k=280 walk"
        )
    assert sum(deltas) > 0.0, "scene guard: the window honestly debits"
    assert ship.boiled_kg == pytest.approx(sum(deltas), rel=1e-9)
    assert ship.zbo_draw_w_s == pytest.approx(draw280 * dt, rel=1e-9)
    # --- the 226.9 K twin: strictly smaller (the wiring-live proof) -----
    walk_cold, _draw_c = _hand_walk(
        cryo, ship, flux, chain_power_w(ship, flux), t_nat
    )
    cold_total = sum(r for _j, _k, r in walk_cold) * dt
    assert cold_total < sum(deltas), (
        "the natural-bus twin prices strictly cheaper: the equality above "
        "is the node's HOLD, not a hard-wired constant"
    )


def test_s2_b_node_reads_280_at_the_light_threshold(real_env) -> None:
    """(b) RED (16.9 (b); canon 16.2/16.4): the node itself, at the light
    threshold: bus_k_for reads EXACTLY 280.0 (the heaters fed by the farm),
    heater_ok is True, the bus is not overhot, and the node's own area and
    baseline heat are the design ladder's books.  RED pre-core:
    ModuleNotFoundError -- the parallel-in-flight node module; the moment it
    lands this pin proves the scan's 280 is the NODE's hold, never the
    constant's inertia."""
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "B-NODE", planet=DRIFT_LIGHT)
    flux = sim._chain_flux(ship)
    bus = _bus()  # RED: ModuleNotFoundError pre-core
    node = bus.bus_node(ship, flux)
    assert node.t_bus_k == 280.0, "the held design point, exactly"
    assert node.heater_ok is True
    assert node.overhot is False
    assert node.t_natural_k == pytest.approx(
        _t_natural_k(_baseline_heat_w(ship), _rad_area_m2(ship)), rel=1e-6
    )
    assert node.rad_area_m2 == pytest.approx(_rad_area_m2(ship), rel=1e-9)
    assert node.heat_w == pytest.approx(_baseline_heat_w(ship), rel=1e-9)
    assert node.heater_w == pytest.approx(
        _heater_demand_w(ship, _rad_area_m2(ship), node.t_natural_k), rel=1e-6
    )
    assert bus.bus_k_for(ship, flux) == 280.0, "the ONE consumer line"


def test_s2_b_cryo_threading_keyword_carries_the_walk(real_env) -> None:
    """(b) RED (16.9 (b); canon 16.4): the pinned keyword surface itself --
    tank_heat_w(..., bus_k=...) equals this file's independent two-term form
    at the held 280 K, and the keyword walk
    drift_debits_after_zbo(..., bus_k=280.0) reproduces the debiting window
    exactly, while the DEFAULT call keeps the constant's byte-identity.
    RED pre-core: TypeError -- the keyword does not exist yet."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "B-KW", planet=DRIFT_LIGHT)
    flux = sim._chain_flux(ship)
    area = _hand_area_m2(270_000.0, LH2_DENSITY)
    # RED pre-core: TypeError (unexpected keyword 'bus_k')
    heat_kw = cryo.tank_heat_w(area, _H_TSAT, flux, bus_k=_T_HOLD_K)
    assert heat_kw == pytest.approx(
        _hand_tank_heat_w(area, _H_TSAT, flux, _T_HOLD_K), rel=1e-12
    ), "the keyword form is this file's two-term form at the held node"
    assert heat_kw == cryo.tank_heat_w(area, _H_TSAT, flux), (
        "the constant default is byte-identical to bus_k=280.0"
    )
    # the keyword walk reproduces the debiting window (rel 1e-9)
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.step(2 * DECIDE_EVERY_TICKS)
    post = [st.propellant_kg for st in ship.stage_structs]
    surplus = chain_power_w(ship, flux)  # the book at the debiting tick
    rates_kw, draw_kw = cryo.drift_debits_after_zbo(
        ship, flux, surplus, bus_k=_T_HOLD_K
    )
    assert draw_kw == pytest.approx(surplus, rel=1e-9), (
        "the farm-only window spends the whole surplus on the coolers"
    )
    exp = [0.0] * 5
    for j, _which, _kind, rate in rates_kw:
        exp[j] += rate * dt
    deltas = [q - p for p, q in zip(post, pre, strict=True)]
    for j, (got, want) in enumerate(zip(deltas, exp, strict=True)):
        assert got == pytest.approx(want, rel=1e-9, abs=1e-12), (
            f"stage {j}: the keyword walk is the window"
        )


# ---------------- (c) the farm-only cold bus in the dark ---------------------


def test_s2_c_dark_window_debits_the_cold_bus(real_env) -> None:
    """(c) RED (16.9 (c); canon 16.2/16.4/16.7): the same farm-only 5xLH2
    stack parked in the DARK (sol-neptune, 30.178 AU -- the farm's ~279 W
    cannot feed the 29.8 kW heaters): the bus rides its natural ~226.9 K,
    q_par reads 0.15*(226.9-20.3)/260 = 0.1192 W/m2 against 0.150, and the
    window debits STRICTLY LESS than the constant-280 pricing -- exactly the
    cold hand walk, per slot.  RED pre-core: AssertionError -- the window
    still carries the constant (the two prices are equal today)."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "C-DARK", planet=DRIFT_DARK)
    flux = sim._chain_flux(ship)
    assert flux == pytest.approx(local_flux_w_m2(1.0, 30.178), rel=1e-9)
    # the dark scene: the heaters CANNOT run, the bus is natural
    area = _rad_area_m2(ship)
    t_nat = _t_natural_k(_baseline_heat_w(ship), area)
    heater_w = _heater_demand_w(ship, area, t_nat)
    supply = chain_power_w(ship, flux)
    assert supply < heater_w, "the dead farm cannot feed the heaters"
    assert t_nat == pytest.approx(226.685, abs=0.01), (
        "the canon's own ~226.9 K natural node (the kernel's sigma)"
    )
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.step(2 * DECIDE_EVERY_TICKS)
    post = [st.propellant_kg for st in ship.stage_structs]
    deltas = [q - p for p, q in zip(post, pre, strict=True)]
    got_total = sum(deltas)
    walk_cold, _draw = _hand_walk(
        cryo, ship, flux, chain_power_w(ship, flux), t_nat
    )
    cold_total = sum(r for _j, _k, r in walk_cold) * dt
    walk_280, _d2 = _hand_walk(
        cryo, ship, flux, chain_power_w(ship, flux), _T_HOLD_K
    )
    total_280 = sum(r for _j, _k, r in walk_280) * dt
    # RED pre-core: the window equals the 280 constant (got == total_280)
    assert got_total == pytest.approx(cold_total, rel=5e-3), (
        "the dark window reads the cold bus (q_par 0.1192 W/m2)"
    )
    assert got_total < total_280, (
        "the cold window is strictly cheaper than the constant pricing"
    )
    cold_by_stage = [0.0] * 5
    for j, _k, rate in walk_cold:
        cold_by_stage[j] += rate * dt
    for j, (got, want) in enumerate(zip(deltas, cold_by_stage, strict=True)):
        assert got == pytest.approx(want, rel=5e-3, abs=1e-9), (
            f"stage {j}: the cold window is the cold walk per slot"
        )


def test_s2_c_dark_bus_temp_key_reads_the_cold_node(real_env) -> None:
    """(c) RED (16.9 (c); canon 16.5/16.7): the dark craft's observation
    carries the live bus: bus_temp_c reads BELOW the 6.9 C hold (~ -46.5 C
    at the 226.685 K natural node), bus_hot is False (the cold bus is not
    the overheat), bus_heat_w is the baseline book, and the hand form
    rebuilt at the OBSERVED key reproduces the window within the round-1
    display band.  The bot ship block mirrors the same three keys.  RED
    pre-core: KeyError -- 'bus_temp_c' does not exist yet."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "C-KEY", planet=DRIFT_DARK)
    flux = sim._chain_flux(ship)
    pre = [st.propellant_kg for st in ship.stage_structs]
    sim.step(2 * DECIDE_EVERY_TICKS)
    post = [st.propellant_kg for st in ship.stage_structs]
    window = sum(q - p for p, q in zip(post, pre, strict=True))
    view = ship.to_view(sim.tick, sim)
    # RED pre-core: KeyError 'bus_temp_c'
    assert view["bus_temp_c"] < 6.9, "below the held-bus display (280 K)"
    assert view["bus_temp_c"] == pytest.approx(-46.5, abs=0.06), (
        "the round-1 display of the ~226.685 K natural node"
    )
    assert view["bus_hot"] is False
    assert view["bus_heat_w"] == pytest.approx(
        round(_baseline_heat_w(ship), 1), abs=1e-9
    )
    bot = sim._bot_observation(ship)
    assert bot["ship"]["bus_temp_c"] == view["bus_temp_c"]
    assert bot["ship"]["bus_hot"] is False
    assert bot["ship"]["bus_heat_w"] == view["bus_heat_w"]
    # the hand form rebuilt at the OBSERVED (rounded) key: the round-1 band
    observed_k = view["bus_temp_c"] + 273.15
    walk_obs, _draw = _hand_walk(
        cryo, ship, flux, chain_power_w(ship, flux), observed_k
    )
    dt = DECIDE_EVERY_TICKS * TICK_SECONDS
    assert sum(r for _j, _k, r in walk_obs) * dt == pytest.approx(
        window, rel=5e-3
    ), "the observed key rebuilds the window within the round-1 band"


def test_s2_c_dark_telemetry_rotates_down(real_env) -> None:
    """(c) RED (16.9 (c); canon 16.4/16.5): the per-stage telemetry lines --
    the blueprint stage row's drift_kg_day AND the bot observation's
    stage_books drift_kg_day -- rotate DOWN to the cold form in the dark:
    each LH2 line reads the hand cold passive rate (~27.245 kg/day at the
    natural bus), strictly below the constant-280 form (~34.275 kg/day).
    RED pre-core: AssertionError -- the lines still carry the 280 form."""
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "C-TEL", planet=DRIFT_DARK)
    flux = sim._chain_flux(ship)
    area = _hand_area_m2(270_000.0, LH2_DENSITY)
    t_nat = _t_natural_k(_baseline_heat_w(ship), _rad_area_m2(ship))
    cold_day = _hand_tank_heat_w(area, _H_TSAT, flux, t_nat) / _H_HVAP * 86400.0
    hold_day = (
        _hand_tank_heat_w(area, _H_TSAT, flux, _T_HOLD_K) / _H_HVAP * 86400.0
    )
    assert cold_day == pytest.approx(27.245, rel=1e-3)
    assert hold_day == pytest.approx(34.275, rel=1e-3)
    assert cold_day < hold_day, "scene guard: the rotation is real"
    sim.step(DECIDE_EVERY_TICKS)  # the stamp grid (the lines price at rest)
    view = ship.to_view(sim.tick, sim)
    rows = view["blueprint"]["stages"]
    assert len(rows) == 5
    for row in rows:
        # RED pre-core: the row still reads round(hold_day, 3)
        assert row["drift_kg_day"] == pytest.approx(
            round(cold_day, 3), abs=1e-9
        ), "the blueprint line rotates down to the cold bus"
        assert row["drift_kg_day"] < round(hold_day, 3)
    bot = sim._bot_observation(ship)
    for entry in bot["ship"]["stage_books"]:
        assert entry["drift_kg_day"] == pytest.approx(
            round(cold_day, 3), abs=1e-9
        ), "the stage book rotates down to the cold bus"


# ---------------- (d) the burn-entry gates ------------------------------------


def test_s2_d_travel_refuses_bus_overtemp_before_fuel(real_env) -> None:
    """(d) RED (16.9 (d); canon 16.3): craft A -- an electric-ion CRUISE
    stage over an NTP bus stage, storable tanks, 4 modules per stage, dry
    120 t (node scale exactly 1.0) parked at sol-mercury where the farm
    feeds the whole cluster (theta = 1): the 4-module whole-cluster
    departure reads 27 550 + 4*28 785 = 142 690 W over 100 m2 -> ~342 K >
    333.15 K, and travel_to_planet refuses 'bus_overtemp' BEFORE any fuel
    pricing -- no book moves, the craft stays ORBITING, last_result carries
    the code and ONE ACTION_FAILED event fires.  RED pre-core: AssertionError
    -- the hop still flies (travel returns True).
    N54 (dated): the station is sol-mercury, the target sol-ceres (the
    reseed record at the constants block); theta 1.0 and the 342.0 K
    window are the canon's own numbers, unchanged -- the node reads only
    the throttle and the hull scale."""
    sim = SimState.create(SEED)
    ship = _gate_stack(sim, "D-A", engines=4, dry=120_000.0)
    theta = sim._burn_throttle(ship, None)
    assert theta == 1.0, "scene guard: the farm feeds the whole cluster"
    t_win = _burn_window_t_k(
        ship, theta, alive_ion_modules=4, flux_w_m2=sim._chain_flux(ship)
    )
    assert t_win == pytest.approx(342.0, abs=0.3), (
        "the canon's own burn-window temperature (the kernel's sigma)"
    )
    assert t_win > _BUS_HOT_K, "scene guard: the departure is overhot"
    books_pre = _books(ship)
    # RED pre-core: the hop flies today (returns True)
    ok = sim.travel_to_planet(ship.id, GATE_FAR_WORLD)
    assert ok is False, "the overhot departure must refuse"
    assert ship.last_result == "bus_overtemp"
    assert ship.state == "ORBITING"
    assert _books(ship) == books_pre, "no fuel priced, no book moved"
    failed = _of(sim.drain_events(), "ACTION_FAILED")
    assert len(failed) == 1 and failed[0]["reason"] == "bus_overtemp"


def test_s2_d_all_electric_deploy_and_recall_refuse(real_env) -> None:
    """(d) RED (16.9 (d); canon 16.3 + the ambiguity note 2): craft B --
    ALL-ELECTRIC (an ion cruise stage AND an ion bus stage, 4 modules per
    stage): deploy refuses 'bus_overtemp' (the bus stage's own firing set
    is overhot: 4*28 785 W of drive waste over the 100 m2 bus radiator),
    and the white-box LANDED recall refuses likewise -- both BEFORE any
    fuel pricing, so no book moves.  RED pre-core: AssertionError -- deploy
    answers landing_impossible and recall too_heavy_to_lift today (the
    gate does not exist yet; the pin's reading places it right after the
    theta refusal, BEFORE the landing/ascent ticket).
    N54 (dated): the station is sol-mercury (the reseed record at the
    constants block); the scene's substance (the bus stage's own overhot
    firing set) is station-independent at theta 1."""
    sim = SimState.create(SEED)
    ship = _gate_stack(sim, "D-B", engines=4, fams=(ION, ION))
    theta = sim._burn_throttle(ship, ship.bus_stage_index)
    assert theta == 1.0
    t_win = _burn_window_t_k(
        ship, theta, alive_ion_modules=4, flux_w_m2=sim._chain_flux(ship)
    )
    assert t_win > _BUS_HOT_K, "scene guard: the bus stage's node is overhot"
    books_pre = _books(ship)
    assert sim.deploy(ship.id) is False
    assert ship.last_result == "bus_overtemp", (
        "RED pre-core: landing_impossible today; the gate owns the refusal"
    )
    assert _books(ship) == books_pre, "deploy priced nothing"
    # the ascent twin: white-box LANDED (no rover out -- nothing to pump)
    ship.state = "LANDED"
    books_pre = _books(ship)
    assert sim.recall(ship.id) is False
    assert ship.last_result == "bus_overtemp", (
        "RED pre-core: too_heavy_to_lift today; the gate owns the refusal"
    )
    assert _books(ship) == books_pre, "recall priced nothing"
    failed = _of(sim.drain_events(), "ACTION_FAILED")
    assert [e["reason"] for e in failed] == ["bus_overtemp", "bus_overtemp"]


def test_s2_d_green_anchors_no_over_refusal(real_env) -> None:
    """(d) GREEN anchors (16.9 (d); canon 16.7): the gate must NOT
    over-refuse -- every honest neighbor of the overhot scene still flies.
    N54 reseed (dated; the constants block): the station is sol-mercury
    (theta 1.0 -- the whole 342/323.2/316.2 K window family is
    theta-1-invariant, canon 16.7 has no solar term) and the target is
    sol-ceres (the small landable world).  The flight-needing anchors
    grow the ion share symmetric (0.5, 0.5) -- the 9fa167b (d)/(e)
    precedent -- and the 174 t hull grows fuel_frac 3.0 -> 4.0: the
    ceres transit books ION-ALONE (fire == (0,), the measured 864,269.9
    kg ticket needs the 900 t ion cap; at frac 3.0 the same row honestly
    refuses not_enough_fuel -- the honest scene growth):
      - the 3-module cluster: 27,550 + 3*28,785 W -> ~323 K (unchanged);
      - the same 4-module cluster on a 174 t hull (node scale 1.5, 150 m2):
        ~316 K (unchanged) -- the big hull honestly carries the same cluster;
      - the 4-module cluster at sol-earth (theta 0.789, the DATED re-pin
        of the 0.5 legacy value): the THROTTLED waste 4*28,785*0.789 W ->
        ~326.4 K (the dated re-pin of 300.5) -- the gate's own physics;
      - the mixed craft still LANDS and ASCENDS on its cold NTP bus stage
        (deploy + recall succeed at mercury -- v_orb 3.05 km/s, no honest
        strand; the (0.25, 0.75) bus-dominant layout: the stage threading
        differential, the landing fires the bus alone, waste member 0.0).
    All True today; the core must keep every one."""
    # the 3-module cluster flies
    sim3 = SimState.create(SEED)
    s3 = _gate_stack(sim3, "D-G3", engines=3, shares=(0.5, 0.5))
    th3 = sim3._burn_throttle(s3, None)
    t3 = _burn_window_t_k(s3, th3, 3, sim3._chain_flux(s3))
    assert t3 == pytest.approx(323.2, abs=0.3) and t3 < _BUS_HOT_K
    assert sim3.travel_to_planet(s3.id, GATE_FAR_WORLD) is True
    # the 174 t hull flies (node scale exactly 1.5)
    sim15 = SimState.create(SEED)
    s15 = _gate_stack(
        sim15, "D-G15", engines=4, dry=174_000.0, shares=(0.5, 0.5),
        fuel_frac=4.0,
    )
    assert _node_scale(s15) == 1.5
    t15 = _burn_window_t_k(s15, 1.0, 4, sim15._chain_flux(s15))
    assert t15 == pytest.approx(316.2, abs=0.3) and t15 < _BUS_HOT_K
    assert sim15.travel_to_planet(s15.id, GATE_FAR_WORLD) is True
    # the throttled waste at sol-earth flies (the dated re-pin: 0.789)
    sim2 = SimState.create(SEED)
    s2 = _gate_stack(
        sim2, "D-G2", engines=4, planet=GATE_THROTTLE_WORLD, shares=(0.5, 0.5)
    )
    th2 = sim2._burn_throttle(s2, None)
    assert th2 == pytest.approx(0.789, rel=5e-2), "the sol-earth throttle"
    t2 = _burn_window_t_k(s2, th2, 4, sim2._chain_flux(s2))
    assert t2 == pytest.approx(326.4, abs=0.3) and t2 < _BUS_HOT_K
    assert sim2.travel_to_planet(s2.id, GATE_FAR_WORLD) is True
    # the mixed craft lands and ascends on its cold bus stage
    simm = SimState.create(SEED)
    sm = _gate_stack(simm, "D-GM", engines=4)  # (0.25, 0.75) frac 3.0
    t_land = _burn_window_t_k(sm, 1.0, 0, simm._chain_flux(sm))
    assert t_land == _T_HOLD_K, "the bus stage's own node is cold (waste 0)"
    assert simm.deploy(sm.id) is True
    assert simm.recall(sm.id) is True
    assert sm.state == "ORBITING"


# ---------------- (e) the menu + verdict mirroring ----------------------------


def test_s2_e_menu_prices_but_refuses_executable(real_env) -> None:
    """(e) RED (16.9 (e); canon 16.3/16.4): the menu mirrors the gate -- the
    affordable flag gains 'and not menu_gated' where menu_gated =
    burn_overhot(ship, None, theta_menu, station flux): craft A's overhot
    whole-cluster departure makes every row NOT executable, while the row
    itself still PRICES (fuel_kg -- the honest price, land_ok -- the honest
    landing verdict).  RED pre-core: AssertionError -- the row still reads
    affordable=True.
    N54 (dated): the scene rides the reseed (sol-mercury -> sol-ceres, the
    constants block) with the SYMMETRIC layout (0.5, 0.5) and fuel_frac
    4.0 -- the honest growth: the ceres transit books ion-alone (the
    measured 864,269.9 kg ticket needs the 900 t ion cap; at frac 3.0
    the row honestly vanishes).  Measured menu: six sol rows, the ceres
    row land_ok True / fuel 824,273.6 kg, every row affordable False."""
    sim = SimState.create(SEED)
    ship = _gate_stack(
        sim, "E-1", engines=4, drain_kg=75_000.0, hold_kg=50_000.0,
        shares=(0.5, 0.5), fuel_frac=4.0,
    )
    rows = sim.reachable_targets(ship)
    assert rows, "scene guard: the menu has the intra row"
    row = next(r for r in rows if r["planet_id"] == GATE_FAR_WORLD)
    assert row["land_ok"] is True, "the landing verdict stays honest"
    assert row["fuel_kg"] > 0.0, "the row still prices the honest ticket"
    # RED pre-core: affordable still reads True
    assert row["affordable"] is False, (
        "the overhot departure is not executable (menu_gated)"
    )
    assert all(r["affordable"] is False for r in rows), (
        "the firing set is station-wide: every row is gated"
    )


def test_s2_e_strand_verdict_mirrors_the_gate(real_env) -> None:
    """(e) RED (16.9 (e); canon 16.3, the V-18 mirroring): the ONE strand
    verdict mirrors the gate VERBATIM: craft A's can_hop walk (theta > 0)
    sees the overhot whole-cluster firing set -> can_hop False while
    hop_min_kg STILL PRICES (the honest floor -- the ambiguity note 4), and
    the craft is NOT stranded: can_land stays True (the NTP bus stage's
    own node is cold), can_refine stays True (the ore holds the refine
    program).  Craft B's can_land reads False (the co-occurring overhot
    branch of the bus stage -- the ambiguity note 3).  RED pre-core:
    AssertionError -- can_hop still reads True.
    N54 (dated): the scene rides the reseed (sol-mercury, the constants
    block) with the (e) layout (0.5, 0.5) frac 4.0; measured verdict:
    can_hop False (gated), hop_min_kg 706,465.5 (the cheapest honest
    floor -- the venus row), can_land True (the mercury landing books
    on the 900 t bus tank), can_refine True, stranded False."""
    sim = SimState.create(SEED)
    ship = _gate_stack(
        sim, "E-2", engines=4, drain_kg=75_000.0, hold_kg=50_000.0,
        shares=(0.5, 0.5), fuel_frac=4.0,
    )
    verdict = sim._orbit_strand_state(ship)
    # RED pre-core: can_hop still reads True (the hop is affordable today)
    assert verdict["can_hop"] is False, (
        "the overhot firing set sets can_hop False (no affordable row)"
    )
    assert verdict["hop_min_kg"] is not None, (
        "the honest floor still prices the cheapest candidate"
    )
    assert verdict["can_land"] is True, (
        "the bus stage's own node is cold: the landing program stays"
    )
    assert verdict["can_refine"] is True, "the refine program stays"
    assert verdict["stranded"] is False, "the craft is not stranded"
    # craft B: the bus stage's own overhot branch (consistent at all times)
    simb = SimState.create(SEED)
    sb = _gate_stack(simb, "E-3", engines=4, fams=(ION, ION))
    verdict_b = simb._orbit_strand_state(sb)
    assert verdict_b["can_land"] is False


# ---------------- (f) the observability ---------------------------------------


def test_s2_f_bus_keys_on_cryo_and_electric_stacks(real_env) -> None:
    """(f) RED (16.9 (f); canon 16.5): the three additive keys publish on
    BOTH halves of the 16.5 condition:
      - live cryo slots: the farm-only 5xLH2 stack at sol-ceres (the held
        node: bus_temp_c 6.9 C, bus_hot False, bus_heat_w the baseline);
      - an electric family in the stack: craft A at sol-earth (the storable
        ion/NTP stack -- NO cryo block at all).
    The bot observation's ship block mirrors the same keys on the same
    condition.  RED pre-core: KeyError -- 'bus_temp_c' does not exist."""
    # the cryo half: the held node at the light threshold
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "F-1", planet=DRIFT_LIGHT)
    view = ship.to_view(sim.tick, sim)
    assert "cryo" in view, "scene guard: the night-43 cryo block stands"
    assert view["bus_temp_c"] == round(_T_HOLD_K - 273.15, 1), (  # RED: KeyError
        "the held design point's round-1 display"
    )
    assert view["bus_hot"] is False
    assert view["bus_heat_w"] == pytest.approx(
        round(_baseline_heat_w(ship), 1), abs=1e-9
    )
    bot = sim._bot_observation(ship)
    assert bot["ship"]["bus_temp_c"] == view["bus_temp_c"]
    assert bot["ship"]["bus_hot"] is False
    assert bot["ship"]["bus_heat_w"] == view["bus_heat_w"]
    # the electric-family half: no cryo block, the keys still publish
    sim2 = SimState.create(SEED)
    e_ship = _gate_stack(sim2, "F-2", engines=4, planet=DRIFT_HOME)
    view2 = e_ship.to_view(sim2.tick, sim2)
    assert "cryo" not in view2, (
        "scene guard: the storable stack has no cryo block"
    )
    assert view2["bus_temp_c"] == round(_T_HOLD_K - 273.15, 1)
    assert view2["bus_hot"] is False
    assert view2["bus_heat_w"] == pytest.approx(
        round(_baseline_heat_w(e_ship), 1), abs=1e-9
    )
    bot2 = sim2._bot_observation(e_ship)
    assert bot2["ship"]["bus_temp_c"] == view2["bus_temp_c"]
    assert bot2["ship"]["bus_hot"] is False
    assert bot2["ship"]["bus_heat_w"] == view2["bus_heat_w"]


def test_s2_f_uniform_stack_gains_no_keys() -> None:
    """(f) GREEN anchor (16.9 (f); canon 16.5/16.6): the uniform NTR craft
    has neither live cryo slots nor an electric family: to_view and the bot
    observation publish NONE of the three bus keys (the golden fleet's
    digest stays untouched).  Green today; must STAY green."""
    sim = SimState.create(SEED)
    ship = _uniform(sim, "F-U", GATE_STAR, UNIFORM_WORLD)
    sim.step(DECIDE_EVERY_TICKS)
    view = ship.to_view(sim.tick, sim)
    bot = sim._bot_observation(ship)
    for key in _BUS_KEYS:
        assert key not in view, f"the uniform view gains no {key}"
        assert key not in bot["ship"], f"the uniform bot block gains no {key}"
    assert "bus_wear" in view, "the LEGACY bus key stands untouched"


def test_s2_f_gate_off_publishes_nothing(
    monkeypatch: pytest.MonkeyPatch, real_env
) -> None:
    """(f) RED (16.9 (f); canon 16.1): under VON_BUS_THERM=0 NO key
    publishes anywhere -- the cryo stack's to_view and bot ship block
    carry none of the three keys (the full night-44 behavior).  The default
    gate state is ON (the honest physics is the simulator's default).  RED
    pre-core: ModuleNotFoundError -- the gate module."""
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "F-3", planet=DRIFT_LIGHT)
    bus = _bus()  # RED: ModuleNotFoundError pre-core
    assert bus.BUS_THERM is True, "the default gate state is ON"
    monkeypatch.setattr(bus, "BUS_THERM", False)
    view = ship.to_view(sim.tick, sim)
    bot = sim._bot_observation(ship)
    for key in _BUS_KEYS:
        assert key not in view, "gate off: no key on the cryo stack's view"
        assert key not in bot["ship"], "gate off: no key in the bot block"


def test_s2_f_gate_off_refuses_nothing(
    monkeypatch: pytest.MonkeyPatch, real_env
) -> None:
    """(f) RED (16.9 (f); canon 16.1, the differential escape hatch): under
    VON_BUS_THERM=0 NO entry refuses -- craft A's overhot departure flies
    again, the strand verdict keeps can_hop True, and the electric stack's
    view carries no keys: the exact pre-batch behavior at every consumer.
    RED pre-core: ModuleNotFoundError -- the gate module.
    N54 (dated): the scene rides the reseed (sol-mercury -> sol-ceres) with
    the (e) layout (0.5, 0.5) frac 4.0 -- the gate-off twin of the SAME
    craft the (e) pins refuse: with the gate off the mercury->ceres hop
    books and flies (the measured True) and the can_hop verdict reads
    True (the ceres landing reserve books on the bus tank)."""
    sim = SimState.create(SEED)
    ship = _gate_stack(
        sim, "F-4", engines=4, drain_kg=75_000.0, hold_kg=50_000.0,
        shares=(0.5, 0.5), fuel_frac=4.0,
    )
    bus = _bus()  # RED: ModuleNotFoundError pre-core
    monkeypatch.setattr(bus, "BUS_THERM", False)
    view = ship.to_view(sim.tick, sim)
    for key in _BUS_KEYS:
        assert key not in view, "gate off: no key on the electric stack"
    assert sim.travel_to_planet(ship.id, GATE_FAR_WORLD) is True, (
        "gate off: the overhot scene flies again (the differential hatch)"
    )
    ship2 = _gate_stack(
        sim, "F-5", engines=4, drain_kg=75_000.0, hold_kg=50_000.0,
        shares=(0.5, 0.5), fuel_frac=4.0,
    )
    assert sim._orbit_strand_state(ship2)["can_hop"] is True


# ---------------- (g) the 3-R purity ------------------------------------------


def test_s2_g_no_new_ship_attributes(real_env) -> None:
    """(g) GREEN anchor (16.9 (g); canon 16.2, "NO fields on Ship"): the
    node is DERIVED, never stored -- after the scan runs its windows and
    every observation surface renders (to_view, the bot observation, the
    blueprint, the menu, the strand verdict), a UNIFORM craft and a
    DESIGNED cryo craft carry exactly the attribute set they started with
    (sorted(vars()) before == after).  Green today; the core must keep it
    (no node cache, no migration)."""
    sim_u = SimState.create(SEED)
    uni = _uniform(sim_u, "G-U", DRIFT_STAR, DRIFT_HOME)
    sim_d = SimState.create(SEED)
    des = _lh2_farm_stack(sim_d, "G-D", planet=DRIFT_LIGHT)
    for sim, ship in ((sim_u, uni), (sim_d, des)):
        keys_pre = sorted(vars(ship).keys())
        sim.step(2 * DECIDE_EVERY_TICKS)  # the scan's stamp + debiting windows
        ship.to_view(sim.tick, sim)
        sim._bot_observation(ship)
        ship.blueprint_view(sim)
        sim.reachable_targets(ship)
        sim._orbit_strand_state(ship)
        assert sorted(vars(ship).keys()) == keys_pre, (
            "the node never stores anything on Ship"
        )


def test_s2_g_pickle_round_trip_resumes_the_drift_state(real_env) -> None:
    """(g) GREEN anchor (16.9 (g); canon 16.2, "no pickle migration"): the
    pickle round-trip keeps the attribute set and every drift book
    (boiled_kg, the scan stamp, the ZBO window ledger, the per-stage
    stocks), and the RESUMED scan's next window debits exactly what the
    fresh twin debits -- the 3-R lazy books need no migration.  Green
    today; the core must keep it (the node derives from the existing
    books, so a resumed craft prices the same)."""
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "G-P", planet=DRIFT_LIGHT)
    sim.step(2 * DECIDE_EVERY_TICKS)
    restored = pickle.loads(pickle.dumps(sim))
    ship2 = restored.ships["G-P"]
    assert sorted(vars(ship2).keys()) == sorted(vars(ship).keys())
    assert ship2.boiled_kg == ship.boiled_kg
    assert ship2.cryo_tick == ship.cryo_tick
    assert ship2.zbo_draw_w_s == ship.zbo_draw_w_s
    assert [st.propellant_kg for st in ship2.stage_structs] == [
        st.propellant_kg for st in ship.stage_structs
    ]
    # the resumed next window == the fresh twin's next window
    twin = SimState.create(SEED)
    t_ship = _lh2_farm_stack(twin, "G-P", planet=DRIFT_LIGHT)
    twin.step(2 * DECIDE_EVERY_TICKS)
    pre = [st.propellant_kg for st in ship.stage_structs]
    t_pre = [st.propellant_kg for st in t_ship.stage_structs]
    sim.step(DECIDE_EVERY_TICKS)
    twin.step(DECIDE_EVERY_TICKS)
    got = [
        q - p
        for p, q in zip(
            pre, [st.propellant_kg for st in ship.stage_structs], strict=True
        )
    ]
    want = [
        q - p
        for p, q in zip(
            t_pre, [st.propellant_kg for st in t_ship.stage_structs],
            strict=True,
        )
    ]
    assert got == pytest.approx(want, rel=1e-9, abs=1e-12), (
        "the resumed scan continues the drift identically"
    )


# ---------------- (h) the ONE transit quote ------------------------------------


def _jupiter_quote(sim: SimState, ship):
    """The intra leg sol-ceres -> sol-jupiter through the kernel's own one
    quote point (the menu's own candidate walk + _hop_transit_drift)."""
    theta = sim._burn_throttle(ship, None)
    parts = next(
        p for p in sim._hop_candidates(ship) if p["planet_id"] == DRIFT_FAR_TGT
    )
    tgt = sim.planet(DRIFT_FAR_TGT)
    booking = ship.book_cluster_burn(
        ship.dry_kg + ship.hold_kg, parts["dv_ms"], theta
    )
    assert booking is not None, "scene guard: the far leg prices"
    return (
        sim._hop_transit_drift(ship, parts, tgt, booking[1], theta),
        parts,
        theta,
    )


def test_s2_h_farm_only_transit_is_cheaper_than_the_constant(real_env) -> None:
    """(h) RED (16.9 (h); canon 16.4/16.7): the farm-only LH2 ship's intra
    quote (_hop_transit_drift -- the ONE quote the menu row, the strand
    projection and the booking all read) is strictly CHEAPER than the same
    quote priced at the constant 280 K (the twin: transit_debits_at_flux
    WITHOUT bus_k), because the node of the leg's own mean flux is COLD
    (the harmonic mean flux of the ceres->jupiter sweep, ~94.5 W/m2, cannot
    feed the heaters): the cold cruise.  The quote matches the hand cold
    form rebuilt at the node of the same mean flux.  RED pre-core:
    AssertionError -- the quote still EQUALS the constant twin."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "H-1", planet=DRIFT_LIGHT)
    # N46-II re-pin (dated): the quote grew its FIFTH element -- the cascade
    # (deaths_n, zbo_alive_s); this farm-only scene reads (0, window) (no
    # blocks to die), the four legacy elements keep their exact values.
    (_debits, total, bus_kg, zbo_w_s, _casc_n46), parts, _theta = _jupiter_quote(
        sim, ship
    )
    assert parts["interstellar"] is False
    dep = sim._ship_planet(ship)
    tgt = sim.planet(DRIFT_FAR_TGT)
    lum = sim.stars[dep.star_id].luminosity_solar
    mean_flux = cryo.intra_mean_flux_w_m2(lum, dep.a_au, tgt.a_au)
    assert mean_flux == pytest.approx(94.48, rel=1e-3), (
        "scene guard: the closed linear-sweep mean of the leg"
    )
    # the node of the SAME mean flux is cold: the heaters cannot run
    area = _rad_area_m2(ship)
    t_nat = _t_natural_k(_baseline_heat_w(ship), area)
    assert chain_power_w(ship, mean_flux) < _heater_demand_w(ship, area, t_nat)
    # the twin: the constant-280 pricing (the legacy default call)
    twin_debits, _twin_draw = cryo.transit_debits_at_flux(
        ship, parts["total_s"], mean_flux, reactor_supply_w(ship)
    )
    twin_total = sum(kg for _j, _w, _k, kg in twin_debits)
    # RED pre-core: the kernel quote still equals the twin
    assert total < twin_total, (
        "the cold bus prices the transit strictly cheaper (0.1192 W/m2 "
        "parasitics against 0.150)"
    )
    # the hand cold form at the node of the same mean flux
    walk_cold, _draw = _hand_walk(
        cryo, ship, mean_flux, reactor_supply_w(ship), t_nat
    )
    hand_total = sum(r for _j, _k, r in walk_cold) * parts["total_s"]
    assert total == pytest.approx(hand_total, rel=5e-3), (
        "the quote is the cold hand form at the leg's own mean-flux node"
    )
    assert bus_kg == pytest.approx(total / 5.0, rel=1e-6), (
        "the equal-share stack: the bus tank carries its own fifth"
    )
    assert zbo_w_s == 0.0, "the farm-only reactor book is empty"


def test_s2_h_block_ship_transit_quote_is_zero(real_env) -> None:
    """(h) GREEN anchor (16.9 (h); canon 16.6/16.8): the block ship's quote
    reads EXACTLY 0.0 -- the fission book (200 kW) fully intercepts the
    ~59 kW cooler demand on the decades-long leg (the night-44 anchor), and
    the hand COLD walk with the same reactor surplus is 0.0 too: no bus
    rotation can create a debit where the book intercepts -- the quote is
    zero AT ANY BUS.  Green today; must STAY green."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "H-2", planet=DRIFT_LIGHT, blocks=2)
    # N46-II re-pin (dated): the fifth cascade element rides; the ceres ->
    # jupiter window (a few years) never outlives a fresh block, the
    # cascade reads (0, window) and the zero-quote anchor keeps its exact
    # arithmetic.
    (debits, total, _bus, _zbo, _casc_n46), _parts, _theta = _jupiter_quote(
        sim, ship
    )
    assert total == 0.0 and debits == ()
    dep = sim._ship_planet(ship)
    tgt = sim.planet(DRIFT_FAR_TGT)
    mean_flux = cryo.intra_mean_flux_w_m2(
        sim.stars[dep.star_id].luminosity_solar, dep.a_au, tgt.a_au
    )
    for bus_k in (_T_HOLD_K, 226.685):  # the constant and the cold node
        walk, _draw = _hand_walk(
            cryo, ship, mean_flux, reactor_supply_w(ship), bus_k
        )
        assert walk == [], "the fission book intercepts at ANY bus"
        assert sum(r for _j, _k, r in walk) == 0.0


def test_s2_h_new_signature_reconciles_the_kernel_quote(real_env) -> None:
    """(h) RED (16.9 (h); canon 16.4 -- the dated integration
    reconciliation): calling the NEW signature transit_debits_at_flux(...,
    bus_k=bus_thermal.bus_k_for(ship, mean_flux)) reproduces the kernel's
    own quote to rel 1e-9 -- the FULL-PRECISION node book: the round-1
    bus_temp_c display NEVER feeds back into physics.  RED pre-core:
    ModuleNotFoundError (the node module; the bus_k keyword surface sits
    behind it -- the (b) keyword pin carries its own TypeError)."""
    cryo = _cryo()
    sim = SimState.create(SEED)
    ship = _lh2_farm_stack(sim, "H-3", planet=DRIFT_LIGHT)
    # N46-II re-pin (dated): the fifth cascade element rides -- (0, window)
    # on this block-less scene, the four legacy elements identical.
    (_d, total, _b, _z, _casc_n46), parts, _theta = _jupiter_quote(sim, ship)
    bus = _bus()  # RED: ModuleNotFoundError pre-core
    dep = sim._ship_planet(ship)
    tgt = sim.planet(DRIFT_FAR_TGT)
    mean_flux = cryo.intra_mean_flux_w_m2(
        sim.stars[dep.star_id].luminosity_solar, dep.a_au, tgt.a_au
    )
    node_k = bus.bus_k_for(ship, mean_flux)
    assert node_k == pytest.approx(
        _t_natural_k(_baseline_heat_w(ship), _rad_area_m2(ship)), rel=1e-6
    ), "the leg's own mean-flux node is the cold natural bus"
    debits, _draw = cryo.transit_debits_at_flux(
        ship, parts["total_s"], mean_flux, reactor_supply_w(ship), bus_k=node_k
    )
    assert sum(kg for _j, _w, _k, kg in debits) == pytest.approx(
        total, rel=1e-9
    ), "the new signature reproduces the kernel's quote (one book)"
