"""PHASE 5 completion: the nodal thermal network (steady state, class-B).

instructions.md §26 PHASE 5 item "тепловой баланс". The PHYS stage 2
`Assembly._check_thermal` already guarantees that the radiator AREA is big
enough in total (Σ rejection ≥ Σ heat). This module answers the questions
that capacity check cannot:

- HOW HOT does the bus actually run? (A 10 kW surplus on a 10.1 kW radiator
  is a 300 C bus, not a "passing" one.)
- WHAT TEMPERATURE does every component sit at, given its mount conductance?
- WHAT does the design look like away from 1 AU? (Solar arrays absorb flux
  and reject it from their own area; the bus mostly does not see the Sun.)
- WHAT does an idle bus in the outer system need to stay unfrozen?
  (Heater power -- a real, priced requirement, not a hand-wave.)

Model (documented simplifications):
- One isothermal BUS node; every non-engine component mounts on it with a
  conductive link G = max(G_base, Q / MAX_NODE_RISE_K). G_base scales with
  the material's conductivity and the component mass (a bolted Al frame);
  the Q/MAX_NODE_RISE_K term is the engineered heat-pipe rule: no component
  may run more than MAX_NODE_RISE_K above the bus, the designer must provide
  the conductance (pipe). Required pipe mass is REPORTED (priced, not free).
- Engines are excluded (burn heat rides the open cycle -- the SAME rule the
  PHYS stage 2 budget uses, stated in assembly.py).
- Solar arrays are SELF-RADIATING nodes: their absorbed flux
  (1 - eta) x flux x A plus their own heat_w is rejected from their OWN two
  sides; they do not load the bus. This is what makes the 1 AU reference
  probe close honestly (a 700 m2 farm absorbs ~650 kW; no bus radiator
  carries that).
- Everything else (hull shading, planetary albedo, attitude) is class-C and
  out of scope here.

Determinism: pure closed forms + one bisection on the bus temperature; no
clocks, no draws (I-3/I-5).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vnp_sim.core.si import SIGMA  # Stefan-Boltzmann, W/(m2 K4) -- single home core/si.py
from vnp_sim.engineering.assembly import DUTY_AVIONICS, DUTY_PAYLOAD
from vnp_sim.engineering.components import ComponentSpec, solar_power_w

RAD_EMISSIVITY = 0.92  # same handbook value the radiator sizing uses
SINK_K = 2.7  # cosmic microwave background
G_REF_W_K = 5.0  # bolted-mount base conductance at reference material/mass
K_REF = 167.0  # reference conductivity (Al-6061-T6, W/(m K))
M_REF_KG = 1000.0
MAX_NODE_RISE_K = 60.0  # no component runs >60 K above the bus (pipe rule)
PIPE_W_PER_KG = 2000.0  # engineered ammonia-loop capacity per kg of pipe


@dataclass
class ThermalReport:
    """Steady-state thermal state of one assembly (one bus)."""

    bus_temp_k: float
    bus_heat_w: float  # total heat the bus must reject
    rejection_w: float  # radiator capacity AT the solved bus temperature
    node_temps_c: dict[str, float]  # cid -> mounted temperature, C
    pipe_mass_kg: float  # engineered heat-pipe mass the links require
    heater_w: float  # power to hold the tightest temp_min when idle
    power_surplus_w: float  # generation - duty draw at the LOCAL flux
    heater_ok: bool  # heaters affordable from the bus's own power
    array_temps_c: dict[str, float]  # self-radiating arrays, C

    def violations(self) -> list[tuple[str, str]]:
        """(code, detail) pairs for the constructor's firewall."""
        out: list[tuple[str, str]] = []
        if self.rejection_w + 1e-9 < self.bus_heat_w:
            out.append(
                (
                    "thermal_bus_hot",
                    f"bus {self.bus_temp_k - 273.15:.0f} C: heat "
                    f"{self.bus_heat_w:.0f} W > rejection "
                    f"{self.rejection_w:.0f} W",
                )
            )
        if self.heater_w > 0.0 and not self.heater_ok:
            out.append(
                (
                    "thermal_heaters_deficit",
                    f"survival heaters need {self.heater_w:.0f} W but the "
                    f"power surplus at this flux is "
                    f"{self.power_surplus_w:.0f} W",
                )
            )
        return out


def _mount_conductance(c: ComponentSpec) -> float:
    """Bolted-mount conductance, then the heat-pipe floor (see module doc)."""
    g_base = (
        G_REF_W_K
        * math.sqrt(max(1.0, c.material.thermal_cond_w_mk) / K_REF)
        * math.sqrt(max(1.0, c.mass_kg) / M_REF_KG)
    )
    return max(g_base, c.heat_w / MAX_NODE_RISE_K, 0.5)


def array_temp_c(
    area_m2: float, eta: float, flux_w_m2: float, heat_w: float = 0.0
) -> float:
    """Self-radiating array temperature (C).

    The panel absorbs flux x A and keeps the fraction the cells do NOT
    convert (1 - eta) plus its own losses; both faces radiate to space.
    T = (((1 - eta) flux + heat/A) / (2 eps sigma)) ** 0.25.
    """
    if area_m2 <= 0.0:
        return SINK_K - 273.15
    q = (1.0 - eta) * flux_w_m2 + heat_w / area_m2
    t_k = (max(0.0, q) / (2.0 * RAD_EMISSIVITY * SIGMA)) ** 0.25
    return t_k - 273.15


def rejection_at(t_k: float, rad_area_m2: float) -> float:
    """Two-sided Stefan-Boltzmann rejection of the radiator bank at T."""
    return 2.0 * RAD_EMISSIVITY * SIGMA * rad_area_m2 * (t_k**4 - SINK_K**4)


def _solve_bus_temp_k(heat_w: float, rad_area_m2: float) -> float:
    """Bisection on T: 2 eps sigma A (T^4 - sink^4) = heat."""
    if rad_area_m2 <= 0.0:
        return 1500.0  # no radiator: report a saturating bus
    lo, hi = SINK_K, 1500.0
    for _ in range(60):  # fixed count: deterministic, converges far earlier
        mid = 0.5 * (lo + hi)
        rej = 2.0 * RAD_EMISSIVITY * SIGMA * rad_area_m2 * (mid**4 - SINK_K**4)
        if rej < heat_w:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _duty_draw_w(components: list[ComponentSpec]) -> float:
    """Electrical draw at the SAME duty factors the power budget uses.

    One source of truth (assembly.py constants); arrays and radiators draw
    nothing, production machinery runs at its duty factor.
    """
    draw = 0.0
    for c in components:
        if c.kind in ("solar", "radiator", "engine"):
            continue
        duty = (
            DUTY_PAYLOAD
            if c.kind in ("drill", "manipulator", "furnace", "machine", "printer")
            else DUTY_AVIONICS
        )
        draw += c.power_draw_w * duty
    return draw


def bus_network(
    components: list[ComponentSpec], flux_w_m2: float = 1361.0
) -> ThermalReport:
    """Solve the steady-state bus network of one assembly.

    Engines ride the open cycle (excluded); arrays self-radiate (excluded
    from the bus); everything else mounts on the bus with its link
    conductance. The tightest temp_min defines the heater requirement: the
    bus must at least hold THAT temperature when production is idle (heat =
    0), which prices the deep-space/outer-system cruise case. Heaters draw
    from the bus's own electrical surplus at the LOCAL flux -- a design
    whose panels cannot feed its own survival heaters is refused, honest
    even at 1 AU (a big radiator on a cold small bus needs them).
    """
    arrays = [c for c in components if c.kind == "solar"]
    on_bus = [
        c
        for c in components
        if c.kind not in ("engine", "solar", "radiator")
    ]
    rads = [c for c in components if c.kind == "radiator"]

    heat = sum(c.heat_w for c in on_bus)
    rad_area = sum(c.area_m2 for c in rads)
    t_natural_k = _solve_bus_temp_k(heat, rad_area)
    rejection = (
        2.0 * RAD_EMISSIVITY * SIGMA * rad_area * (t_natural_k**4 - SINK_K**4)
    )

    # Thermostatic heaters: hold the tightest temp_min (+ 5 K control band)
    # whenever the natural bus runs colder. The mounted nodes ride ABOVE the
    # bus, so holding the bus holds everything (mounted rise stays <= the
    # MAX_NODE_RISE_K pipe rule).
    min_c = max((c.temp_min_c for c in on_bus), default=-120.0)
    t_hold_k = min_c + 5.0 + 273.15
    heater = max(0.0, rejection_at(t_hold_k, rad_area) - rejection_at(t_natural_k, rad_area))
    surplus = (
        sum(solar_power_w(c.area_m2, c.efficiency, flux_w_m2) for c in arrays)
        - _duty_draw_w(components)
    )
    heater_ok = heater <= max(0.0, surplus) + 1e-9
    t_bus_k = max(t_natural_k, t_hold_k) if heater_ok else t_natural_k

    nodes: dict[str, float] = {}
    pipe_mass = 0.0
    for c in on_bus:
        g = _mount_conductance(c)
        pipe_mass += c.heat_w / PIPE_W_PER_KG
        nodes[c.cid] = (t_bus_k + c.heat_w / g) - 273.15
    arrays_c = {
        c.cid: array_temp_c(c.area_m2, c.efficiency, flux_w_m2, c.heat_w)
        for c in arrays
    }
    return ThermalReport(
        bus_temp_k=t_bus_k,
        bus_heat_w=heat,
        rejection_w=rejection,
        node_temps_c=nodes,
        pipe_mass_kg=pipe_mass,
        heater_w=heater,
        power_surplus_w=surplus,
        heater_ok=heater_ok,
        array_temps_c=arrays_c,
    )


def thermal_violations(
    components: list[ComponentSpec], flux_w_m2: float = 1361.0
) -> list[tuple[str, str]]:
    """(code, detail) violations of the network against the temp windows.

    Hot side: bus above the tightest temp_max, or any mounted node above
    ITS OWN temp_max (the mount rise is the point of the network). Arrays
    are checked against their own window at the LOCAL flux.
    """
    rep = bus_network(components, flux_w_m2)
    out: list[tuple[str, str]] = rep.violations()
    by_cid = {c.cid: c for c in components}
    for cid, t_c in list(rep.node_temps_c.items()) + list(
        rep.array_temps_c.items()
    ):
        c = by_cid[cid]
        if t_c > c.temp_max_c:
            out.append(
                (
                    f"thermal_hot:{cid}",
                    f"{cid} ({c.kind}) at {t_c:.0f} C > max "
                    f"{c.temp_max_c:.0f} C",
                )
            )
        elif t_c < c.temp_min_c:
            out.append(
                (
                    f"thermal_cold:{cid}",
                    f"{cid} ({c.kind}) at {t_c:.0f} C < min "
                    f"{c.temp_min_c:.0f} C",
                )
            )
    return out


__all__ = [
    "MAX_NODE_RISE_K",
    "PIPE_W_PER_KG",
    "ThermalReport",
    "array_temp_c",
    "bus_network",
    "thermal_violations",
]
