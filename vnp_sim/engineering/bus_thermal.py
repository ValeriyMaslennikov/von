"""N45 (night 45): the C-No.2 RUNTIME bus temperature node (canon 16).

Direction C-No.2 of the canonical route
(docs/TZ-PHYSICAL-ENGINEERING-REALISM.md section 16, contract frozen BEFORE
this code). Until this module the ship bus was a CONSTANT --
``cryo.T_BUS_K`` 280 K, "the bus is held by the project" -- the parasitic
member of the cryo ingress (canon 14.4) and every honest thermal question
about the craft read that one thermostat point. The node makes the bus
LIVE: a pure closed-form steady state per craft per context.

The model (canon 16.2; every constant one-sourced, no invention):

- REJECTION: the design ladder's own radiator bank -- ``A = 100 * scale``
  m2, the same ``p-radiator`` component ``build_vn_probe`` prints and the
  design-time validator checked (``thermal.bus_network``'s school: two-sided
  Stefan-Boltzmann at RAD_EMISSIVITY against the 2.7 K sky, the shared
  bisection solver).
- HEAT (the baseline): the design's OWN component books -- avionics
  600 W at duty 1.0 plus the five production machines 77 kW at
  DUTY_PAYLOAD 0.35, all times the ladder scale (27 550 W at scale 1;
  the probe's own ``p-computer``/``p-smelter``/... rows).
- The SP-100 blocks do NOT load the bus: ~2 MWt of fission heat per
  100 kWe block exists, but the block's own radiator loop rides INSIDE
  ``REACTOR_BLOCK_KG`` (probe.py's documented single-source rate) -- the
  bus only ever sees the DELIVERED kWe at its point of use. The one big
  delivered load this batch books is the ELECTRIC DRIVE's waste (below).
- THERMOSTAT: the 280 K project point (``cryo.T_BUS_K``) is HELD by
  heaters whenever the natural bus runs colder and the craft's own power
  book (``production.chain_power_w`` -- farm + aged blocks, PMAD-capped)
  can feed them: a block ship holds anywhere (fission is flux-free), a
  farm ship only in the light.
- OVERHEAT: above ``BUS_HOT_K`` (333.15 K = the radiator bank's own
  60 C rating, ``components.radiator_component``'s temp_max) the bus is
  past its design -- the burn gates refuse (canon 16.3).
- The DRIVE WASTE member (canon 16.3, DERIVED -- no new constant): an
  electric family's module draws ``power_kw`` and puts ``F*v_e/2`` into
  the jet; the difference stays on the craft. electric-ion: 96.6 kW in,
  3.30 N x 41 100 m/s / 2 = 67.8 kW out -> 28 785 W of waste per module
  (eta_jet 0.702, the catalog's own numbers). Families with power_kw = 0
  (chemical / NTR / pulse / fusion -- their burn heat rides the open
  cycle, the design school's own exclusion) read EXACTLY 0.0: their paths
  stay bit-identical under any gate state.

Consumers (canon 16.4/16.5 -- the wiring lives in the callers):

1. the cryo parasitic term reads the LIVE node (``tank_heat_w(..., bus_k=)``)
   -- the scan, the observations, the per-stage telemetry and the transit
   quotes pass ``bus_node(...).t_bus_k``; the birth-ladder estimate
   (``design_transit_drift_kg``) keeps the 280 K safe-side bound;
2. the burn entries (travel / deploy / recall) and their menu/verdict
   mirrors refuse ``bus_overtemp`` through ``burn_overhot`` BEFORE any
   fuel pricing;
3. the observation publishes ``bus_temp_c`` / ``bus_hot`` / ``bus_heat_w``
   on craft with live cryo slots or an electric family in the stack.

Anchor doctrine (canon 16.6): ``BUS_THERM`` off (VON_BUS_THERM=0) is the
differential escape hatch -- every consumer falls back to the 280 K
constant and the exact pre-slice paths. The uniform fleet has neither cryo
slots nor electric families: the node never computes, no keys publish, no
gate can fire -- byte-identical anchors under any combination with
VON_CRYO.

Purity (canon 16.2): NO field on Ship -- the node is derived, never
stored; no clocks, no draws (I-3/I-5).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from vnp_sim.engineering.assembly import DUTY_PAYLOAD
from vnp_sim.engineering.probe import (
    PROBE_AVIONICS_HEAT_W,
    PROBE_MACHINERY_HEAT_W,
    PROBE_ROVER_COUNT,
    probe_scale,
)
from vnp_sim.engineering.thermal import (
    _solve_bus_temp_k,
    rejection_at,
)
from vnp_sim.universe.propulsion import ENGINES

# --- the gate (canon 16.1): default ON -- the honest physics is the       ---
# --- simulator's default state; "0" is the differential escape hatch.      ---
BUS_THERM: bool = os.environ.get("VON_BUS_THERM", "1") != "0"

# The bus's design ceiling (canon 16.2): the radiator bank's own rating --
# components.radiator_component pins temp_max_c = 60 C for every panel the
# ladder prints; above it the coolant loop is past its design point.
BUS_HOT_K = 333.15


@dataclass
class BusNode:
    """The steady state of one craft's bus at one context (canon 16.2).

    ``heat_w`` is the node's own dissipation book (the baseline + the
    caller's live draw); ``heater_w`` the thermostat demand (0.0 when the
    bus already runs at/above the hold point -- never negative);
    ``overhot`` the ``t_bus_k > BUS_HOT_K`` verdict.
    """

    t_bus_k: float
    t_natural_k: float
    heat_w: float
    rad_area_m2: float
    heater_w: float
    heater_ok: bool
    overhot: bool


def bus_scale(ship) -> float:
    """The design ladder's scale of THIS craft (canon 16.2, one source).

    The same ``probe_scale`` the assembly ladder uses: a ship that carries
    the reference 2-rover complement at 120 t dry reads exactly 1.0; the
    node's radiator bank and baseline heat are this craft's own design
    book, not a new table.
    """
    genome = getattr(ship, "genome", None)
    rover_count = int(
        getattr(genome, "rover_count", PROBE_ROVER_COUNT) or 0
    )
    return probe_scale(float(getattr(ship, "dry_kg", 0.0)), rover_count)


def bus_rad_area_m2(ship) -> float:
    """The craft's bus radiator bank (canon 16.2): the ladder's own area.

    Bit-for-bit the ``p-radiator`` component ``build_vn_probe`` prints for
    the same design point (100 m2 at scale 1) -- the validator checked
    THIS bank's capacity at design time; the runtime node solves the same
    bank's temperature.
    """
    return 100.0 * bus_scale(ship)


def bus_baseline_heat_w(ship) -> float:
    """The always-on bus heat of THIS craft (canon 16.2, one source).

    The design's own component rows: the avionics computer (600 W at duty
    1.0) plus the five production machines (77 kW together at
    DUTY_PAYLOAD 0.35) -- 27 550 W at scale 1, and the machinery share is
    the working plant's own duty mean (the same baseline the design-time
    ``thermal.bus_network`` solves). The SP-100 blocks' own thermal loop
    is NOT here: its radiators ride the block's mass rate (probe.py).
    """
    return (
        PROBE_AVIONICS_HEAT_W + PROBE_MACHINERY_HEAT_W * DUTY_PAYLOAD
    ) * bus_scale(ship)


def bus_node(ship, flux_w_m2: float, live_draw_w: float = 0.0) -> BusNode:
    """The LIVE steady state of the craft's bus (canon 16.2).

    Pure function of the existing books: the baseline dissipation plus
    the caller's live draw rejects through the craft's own radiator bank
    at the local flux; the 280 K project thermostat (``cryo.T_BUS_K``)
    is held by heaters whenever the natural bus runs colder AND the ONE
    power book (``chain_power_w`` at this flux: farm + aged blocks,
    PMAD-capped) can feed them. A fission craft holds anywhere; a
    farm-only craft holds only in the light (canon 16.6's cold regime).
    """
    from vnp_sim.engineering.cryo import T_BUS_K
    from vnp_sim.engineering.production import chain_power_w

    area = bus_rad_area_m2(ship)
    heat = bus_baseline_heat_w(ship) + max(0.0, float(live_draw_w))
    t_nat = _solve_bus_temp_k(heat, area)
    # The thermostatic hold (the design school's own idiom, thermal.py:
    # heater demand = the rejection gap, never negative -- a bus already
    # at/above the hold point needs no heaters).
    heater = max(
        0.0, rejection_at(T_BUS_K, area) - rejection_at(t_nat, area)
    )
    supply = chain_power_w(ship, max(0.0, float(flux_w_m2)))
    heater_ok = heater <= supply + 1e-9
    t_bus = max(t_nat, T_BUS_K) if heater_ok else t_nat
    return BusNode(
        t_bus_k=t_bus,
        t_natural_k=t_nat,
        heat_w=heat,
        rad_area_m2=area,
        heater_w=heater,
        heater_ok=heater_ok,
        overhot=t_bus > BUS_HOT_K,
    )


def bus_k_for(ship, flux_w_m2: float) -> float:
    """The bus temperature a q_par consumer prices with (canon 16.4).

    The ONE consumer line: the live node under the gate, the 280 K
    project constant when ``BUS_THERM`` is off (the differential escape
    hatch -- the caller passes this into ``tank_heat_w(bus_k=...)`` and
    the closed gate keeps the exact pre-slice arithmetic).
    """
    if not BUS_THERM:
        from vnp_sim.engineering.cryo import T_BUS_K

        return T_BUS_K
    return bus_node(ship, flux_w_m2).t_bus_k


def burn_waste_w(ship, stage) -> float:
    """The firing set's on-craft waste heat (canon 16.3, DERIVED).

    For every stage that fires ``stage`` (the SAME stage walk
    ``electric_burn_demand_w`` paces -- None = the whole attached
    cluster, an index = that stage alone): alive modules x (``power_kw``
    x 1000 - F x v_e / 2), clamped at 0. A family with ``power_kw`` = 0
    (chemical / NTR / pulse / fusion: the burn heat rides the open cycle
    -- the design school's own exclusion, thermal.py) contributes EXACTLY
    0.0 -- those paths are bit-identical under any gate state. The
    electric-ion module reads 96 600 - 67 815 = 28 785 W (eta_jet 0.702,
    the catalog's own row: 96.6 kWe, 3.30 N, 41 100 m/s).
    """
    if not ship.stage_families:
        spec = ship.engine
        if spec.power_kw <= 0.0:
            return 0.0
        jet_w = spec.thrust_n * spec.exhaust_velocity_ms / 2.0
        return ship.alive_module_count() * max(
            0.0, spec.power_kw * 1000.0 - jet_w
        )
    indexes = (
        range(ship.attached_stages)
        if stage is None
        else (max(0, min(int(stage), len(ship.stage_families) - 1)),)
    )
    total = 0.0
    for j in indexes:
        spec = ENGINES.get(ship.stage_families[j], ship.engine)
        if spec.power_kw <= 0.0:
            continue
        jet_w = spec.thrust_n * spec.exhaust_velocity_ms / 2.0
        total += ship.stage_alive_modules(j) * max(
            0.0, spec.power_kw * 1000.0 - jet_w
        )
    return total


def burn_overhot(
    ship, stage, theta: float, flux_w_m2: float
) -> bool:
    """The burn-window thermal gate (canon 16.3): True = REFUSE.

    The burn window's node: the baseline plus the firing set's waste at
    the throttle the craft will actually draw (a throttled burn heats
    honestly less -- theta is clamped here, the caller's convention).
    The demand-zero fast path returns False BEFORE any computation:
    a non-electric firing set can never overheat the baseline (27.55 kW
    over its own scale-invariant bank reads ~227 K -- nowhere near the
    rating), so those burns pay one comparison and stay bit-identical.
    With ``BUS_THERM`` off the gate never refuses (the escape hatch).
    """
    if not BUS_THERM:
        return False
    if ship.electric_burn_demand_w(stage) <= 0.0:
        return False
    th = max(0.0, min(1.0, float(theta)))
    node = bus_node(
        ship, flux_w_m2, live_draw_w=burn_waste_w(ship, stage) * th
    )
    return node.overhot


__all__ = [
    "BUS_HOT_K",
    "BUS_THERM",
    "BusNode",
    "burn_overhot",
    "burn_waste_w",
    "bus_baseline_heat_w",
    "bus_k_for",
    "bus_node",
    "bus_rad_area_m2",
    "bus_scale",
]
