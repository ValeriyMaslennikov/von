"""PHASE 5 slice: hierarchical construction -- a VEHICLE is stages, not parts.

instructions.md §26 PHASE 5 items covered here (the slice works on top of the
PHYS stage 2 Assembly, which already validates parts, power, thermal, tank
walls and delta-v per build):

- «иерархическая конструкция»: Stage = one Assembly that lights, burns and
  (optionally) drops; Vehicle = ordered stages + top payload. Cross-stage
  physics is checked AT the hierarchy level, where it actually lives.
- «прочность»: thrust-to-mass margin at EVERY stage ignition (a stack whose
  bottom stage cannot lift the whole stack does not fly, no matter how clean
  each part looked alone).
- «надёжность»: a design-level budget. Every component kind carries a
  handbook-scale failure rate (class-B, see the table); the vehicle is a
  series system, R(t) = prod exp(-lambda_i t), and a design below the floor
  is a violation, not an opinion.
- «деградация» (design level): engine life against the SAME rated resource
  the fleet flies with (propulsion rated_burn_s x ENGINE_FAIL_FRACTION) --
  the constructor must not blueprint a drive past the resource the sim will
  enforce on it later.

Class-B notes (stated plainly):
- TWR uses ONE gravity parameter (default: Earth surface -- a vehicle that
  lifts off Earth lifts off anything smaller); landing legs and descent
  velocities are out of scope here.
- Burn time is linearized as dv x mean_mass / thrust (mass drops during the
  burn; the linear form OVERestimates the burn, which is the honest side to
  err on for a life check).
- Jettisoned stages count against reliability for the FULL horizon (they
  must work until they drop; the model does not credit their removal).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from vnp_sim.engineering.assembly import Assembly, Violation
from vnp_sim.engineering.components import (
    ComponentSpec,
    battery_component,
    engine_component,
    radiator_component,
    solar_component,
    tank_component,
)
from vnp_sim.engineering.materials import material
from vnp_sim.universe.propulsion import ENGINE_FAIL_FRACTION

# Thrust-to-mass margin at ignition: 5% net acceleration is the minimum a
# guided stack needs for control authority (hover needs 1.0; gravity losses
# below ~1.05 eat the ascent budget).
MIN_TWR = 1.05

# Reliability floor (class-B): a fleet probe that fails more often than
# ~1-in-10 within its DESIGN LIFE is not a reproducible machine, it is a
# lottery ticket. The reference builder states a 4-year design life.
R_MIN = 0.85

# Handbook-scale failure rates per component kind (failures per year,
# class-B engineering approximation from space-qualified hardware practice:
# electronics ~2e-3/yr (~2e-7/h), pressure vessels ~1e-3, structures ~5e-4,
# working machinery ~1e-2; the engine rate reflects the fleet's own
# module-failure statistics family, PHYS stage 7).
RELIABILITY_LAMBDA_PER_YEAR: dict[str, float] = {
    "hull": 0.0005,
    "engine": 0.005,
    "tank": 0.001,
    "solar": 0.002,
    "battery": 0.002,
    "radiator": 0.002,
    "computer": 0.002,
    "drill": 0.01,
    "manipulator": 0.005,
    "cargo": 0.002,
    "payload": 0.002,
    "antenna": 0.002,
    "sensor": 0.002,
    "heatshield": 0.001,
    "furnace": 0.008,
    "machine": 0.008,
    "printer": 0.008,
}
DEFAULT_LAMBDA_PER_YEAR = 0.01  # unknown kinds: the honest pessimistic default


@dataclass
class Stage:
    """One ignition unit: an assembly that burns, then may drop."""

    label: str
    assembly: Assembly
    jettisoned: bool = True  # spent stages shed their dry mass by default

    @property
    def total_mass_kg(self) -> float:
        return self.assembly.dry_mass_kg + self.assembly.propellant_kg


@dataclass
class Vehicle:
    """Ordered stages (index 0 lights first) carrying a top payload."""

    name: str
    stages: list[Stage]
    payload_kg: float = 0.0
    mission_years: float = 4.0
    extra_checks: dict = field(default_factory=dict)

    # ---------------- hierarchy physics ----------------
    def ignition_mass_kg(self, stage_index: int) -> float:
        """Everything the stage must lift: itself, everything above, payload."""
        upper = sum(s.total_mass_kg for s in self.stages[stage_index:])
        return upper + self.payload_kg

    def stage_thrust_n(self, stage_index: int) -> float:
        return sum(
            c.thrust_n
            for c in self.stages[stage_index].assembly.components
            if c.kind == "engine"
        )

    def twr_at_ignition(self, stage_index: int, gravity_ms2: float) -> float:
        mass = self.ignition_mass_kg(stage_index)
        if mass <= 0.0 or gravity_ms2 <= 0.0:
            return 0.0
        return self.stage_thrust_n(stage_index) / (mass * gravity_ms2)

    def stage_burn_s(self, stage_index: int) -> float:
        """Linearized burn time of the stage's stated mission dv."""
        thrust = self.stage_thrust_n(stage_index)
        dv_ms = self.stages[stage_index].assembly.mission_dv_kms * 1000.0
        if thrust <= 0.0 or dv_ms <= 0.0:
            return 0.0
        m_ignite = self.ignition_mass_kg(stage_index)
        m_burnout = max(1.0, self.ignition_mass_kg(stage_index + 1))
        mean_mass = 0.5 * (m_ignite + m_burnout)
        return dv_ms * mean_mass / thrust

    def components(self) -> list[ComponentSpec]:
        out: list[ComponentSpec] = []
        for s in self.stages:
            out.extend(s.assembly.components)
        return out

    def reliability_at(self, years: float) -> float:
        """Series-system reliability over ``years`` (all components)."""
        lam = 0.0
        for c in self.components():
            lam += RELIABILITY_LAMBDA_PER_YEAR.get(
                c.kind, DEFAULT_LAMBDA_PER_YEAR
            )
        return math.exp(-lam * max(0.0, years))

    # ---------------- the constructor's firewall, hierarchy level ----------------
    def validate(self, gravity_ms2: float = 9.81) -> list[Violation]:
        out: list[Violation] = []
        if not self.stages:
            return [Violation("empty_vehicle", "no stages")]
        for i, st in enumerate(self.stages):
            for v in st.assembly.validate():
                out.append(Violation(f"s{i}:{v.code}", f"{st.label}: {v.detail}"))
            out += self._check_twr(i, st, gravity_ms2)
            out += self._check_engine_life(i, st)
        out += self._check_reliability()
        return out

    def _check_twr(
        self, i: int, st: Stage, gravity_ms2: float
    ) -> list[Violation]:
        if st.assembly.stages > 1:
            # A nested staging table inside one stage is a modeling error:
            # the hierarchy is Stage-level, not Assembly-level.
            return [
                Violation(
                    f"s{i}:nested_staging",
                    f"{st.label}: assembly declares {st.assembly.stages} stages; "
                    "declare them as separate Vehicle stages instead",
                )
            ]
        twr = self.twr_at_ignition(i, gravity_ms2)
        if twr + 1e-9 < MIN_TWR:
            return [
                Violation(
                    f"s{i}:twr_short",
                    f"{st.label}: TWR {twr:.2f} < {MIN_TWR} at ignition "
                    f"({self.stage_thrust_n(i) / 1000.0:.0f} kN vs "
                    f"{self.ignition_mass_kg(i) / 1000.0:.0f} t at "
                    f"{gravity_ms2:.2f} m/s^2)",
                )
            ]
        return []

    def _check_engine_life(self, i: int, st: Stage) -> list[Violation]:
        burn = self.stage_burn_s(i)
        for c in st.assembly.components:
            if c.kind != "engine":
                continue
            rated = float(c.extra.get("rated_burn_s", 0.0))
            if rated <= 0.0:
                continue
            # The SAME failure point the fleet enforces (PHYS stage 7):
            # the drive survives rated x ENGINE_FAIL_FRACTION, no more.
            budget = rated * ENGINE_FAIL_FRACTION
            if burn > budget:
                return [
                    Violation(
                        f"s{i}:engine_life_short",
                        f"{st.label}: burn {burn / 3600.0:.1f} h > drive "
                        f"resource {budget / 3600.0:.1f} h "
                        f"({c.extra.get('engine_name', '?')})",
                    )
                ]
        return []

    def _check_reliability(self) -> list[Violation]:
        r = self.reliability_at(self.mission_years)
        if r < R_MIN:
            lam = -math.log(r) / max(1e-9, self.mission_years)
            return [
                Violation(
                    "reliability_low",
                    f"R({self.mission_years:g} yr) = {r:.3f} < {R_MIN} "
                    f"(fleet lambda {lam:.4f}/yr)",
                )
            ]
        return []


# ---------------- reference builder ----------------


def build_two_stage_survey_vehicle() -> Vehicle:
    """A clean reference two-stager: chemical booster + survey bus.

    Proves the hierarchy: each stage is a legal Assembly on its own, the
    cross-stage checks (TWR, engine life, reliability) pass, and the spent
    booster's mass is shed. Hand-built from the component library -- no sim
    coupling, no golden-slice contact (same staging as the flyby library:
    library first, sim wiring is a separate owner decision).
    """
    booster = Assembly(
        name="booster",
        components=[
            ComponentSpec(
                cid="b-hull", kind="hull", label="booster frame",
                material=material("Al-6061-T6"), mass_kg=900.0,
            ),
            engine_component("b-eng", "chemical", 3000.0),
            tank_component("b-tank", 60_000.0, 2.5, material("Ti-6Al-4V")),
            battery_component("b-bat", 8.0, 120.0),
            solar_component("b-sol", 4.0, 0.22, 60.0),
            radiator_component("b-rad", 3.0, 60.0),
            ComponentSpec(
                cid="b-comp", kind="computer", label="stage controller",
                material=material("Copper-C110"),
                mass_kg=80.0, power_draw_w=200.0, heat_w=150.0,
            ),
        ],
        mission_dv_kms=4.5,
        propellant_kg=60_000.0,
        stages=1,
    )
    bus = Assembly(
        name="survey-bus",
        components=[
            ComponentSpec(
                cid="p-hull", kind="hull", label="bus frame",
                material=material("Al-6061-T6"), mass_kg=350.0,
            ),
            engine_component("p-eng", "nuclear-thermal", 200.0),
            tank_component("p-tank", 2_500.0, 2.5, material("Ti-6Al-4V")),
            battery_component("p-bat", 12.0, 140.0),
            solar_component("p-sol", 14.0, 0.25, 180.0),
            radiator_component("p-rad", 6.0, 90.0),
            ComponentSpec(
                cid="p-comp", kind="computer", label="flight computer",
                material=material("Copper-C110"),
                mass_kg=60.0, power_draw_w=250.0, heat_w=200.0,
            ),
            ComponentSpec(
                cid="p-ant", kind="antenna", label="high-gain antenna",
                material=material("Al-6061-T6"),
                mass_kg=45.0, power_draw_w=80.0,
            ),
            ComponentSpec(
                cid="p-sen", kind="sensor", label="survey suite",
                material=material("Glass-borosilicate"),
                mass_kg=70.0, power_draw_w=120.0, heat_w=90.0,
            ),
        ],
        mission_dv_kms=6.0,
        propellant_kg=2_500.0,
        stages=1,
        extra_checks={"comms": True, "interstellar": True},
    )
    return Vehicle(
        name="survey-two-stage",
        stages=[
            Stage("booster", booster, jettisoned=True),
            Stage("survey-bus", bus, jettisoned=False),
        ],
        payload_kg=300.0,
        mission_years=4.0,
    )
