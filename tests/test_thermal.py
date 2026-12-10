"""PHASE 5 completion: the nodal thermal network (engineering/thermal.py).

The reference fleet probe must solve to a WORKING bus (every window held,
heaters affordable); the firewall must refuse real defects (halved
radiators, array-less outer-system flux).
"""

from __future__ import annotations

from vnp_sim.engineering.components import (
    battery_component,
    radiator_component,
    solar_component,
)
from vnp_sim.engineering.probe import build_vn_probe
from vnp_sim.engineering.thermal import (
    MAX_NODE_RISE_K,
    array_temp_c,
    bus_network,
    thermal_violations,
)
from vnp_sim.engineering.vehicle import build_two_stage_survey_vehicle


def _probe_components() -> list:
    return build_vn_probe().components


def test_array_runs_warm_but_within_window_at_1au() -> None:
    """A self-radiating array at 1 AU sits near 30-40 C, not at 900 C."""
    t = array_temp_c(700.0, 0.32, 1361.0)
    assert 20.0 < t < 60.0


def test_reference_probe_bus_holds_every_window() -> None:
    """The fleet's design document solves to a working bus at 1 AU."""
    codes = [c for c, _ in thermal_violations(_probe_components(), 1361.0)]
    assert codes == [], f"reference probe bus must be clean: {codes}"


def test_reference_probe_pipe_mass_is_real() -> None:
    """The 40 kW smelter demands an engineered heat pipe, priced in kg."""
    rep = bus_network(_probe_components(), 1361.0)
    assert rep.pipe_mass_kg > 20.0  # ~ (40+15+12+8+2) kW / 2000 W/kg


def test_halved_radiators_overheat_the_bus() -> None:
    """Strip half the rejection area and the bus window check bites."""
    comps = [
        c
        for c in _probe_components()
        if c.kind != "radiator"
    ]
    comps.append(radiator_component("half-rad", 50.0, 1_000.0))
    codes = [c for c, _ in thermal_violations(comps, 1361.0)]
    assert any(c.startswith("thermal_hot") or c == "thermal_bus_hot" for c in codes)


def test_node_rise_respects_the_pipe_rule() -> None:
    """No mounted node runs more than MAX_NODE_RISE_K above the bus."""
    rep = bus_network(_probe_components(), 1361.0)
    bus_c = rep.bus_temp_k - 273.15
    for t_c in rep.node_temps_c.values():
        assert t_c - bus_c <= MAX_NODE_RISE_K + 1e-6


def test_outer_system_flux_asks_for_heaters() -> None:
    """An IDLE bus in the outer system needs survival heater power.

    A WORKING replicator plant heats the bus by itself (the 77 kW of
    production waste keeps it warm even at Barnard's dim light); the
    binding case is the idle/cruise bus, which sinks toward space.
    """
    from dataclasses import replace

    idle = [
        replace(c, heat_w=0.0)
        if c.kind in ("furnace", "machine", "printer", "manipulator")
        else c
        for c in _probe_components()
    ]
    rep = bus_network(idle, 1361.0 * 0.0035 / 0.3**2)
    assert rep.heater_w > 0.0


def test_dark_arrays_freeze_and_are_refused() -> None:
    """Photovoltaics die in outer darkness: the cold window is honest."""
    arrays = [
        solar_component("dark", 100.0, 0.3, 500.0),
        battery_component("bat", 10.0, 200.0),
        radiator_component("rad", 5.0, 100.0),
    ]
    codes = [c for c, _ in thermal_violations(arrays, 5.0)]
    assert any(c.startswith("thermal_cold:dark") for c in codes)


def test_two_stage_reference_thermal_clean() -> None:
    """The hand-built reference passes the network at every stage."""
    v = build_two_stage_survey_vehicle()
    for i, st in enumerate(v.stages):
        codes = [c for c, _ in thermal_violations(st.assembly.components)]
        assert codes == [], f"stage {i} must be clean: {codes}"
