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
from vnp_sim.engineering.thermal import thermal_violations
from vnp_sim.universe.propulsion import ENGINE_FAIL_FRACTION

# Thrust-to-mass margin at ignition: 5% net acceleration is the minimum a
# guided stack needs for control authority (hover needs 1.0; gravity losses
# below ~1.05 eat the ascent budget).
MIN_TWR = 1.05

# Reliability floor (class-B): a fleet probe that fails more often than
# ~1-in-10 within its DESIGN LIFE is not a reproducible machine, it is a
# lottery ticket. The reference builder states a 4-year design life.
R_MIN = 0.85

# --- Maintainability (PHASE 5 completion: "ремонтопригодность") -----------
# A design that must live `mission_years` carries SPARE PARTS. Class-B
# handbook practice: consumable/wear-out spares are a mass fraction of the
# dry bus; ~15% of dry mass is full on-board repair coverage of the failure
# rate family, ~2% is the floor below which a long mission is unmaintainable
# (one spare of everything critical and nothing more).
SPARES_FULL_COVERAGE = 0.15
SPARES_MIN_FRACTION = 0.02
MAINT_MISSION_YEARS = 2.0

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
    # PHASE 5 completion (maintainability): spares mass as a fraction of the
    # DRY bus. Covers the failure-rate family; see SPARES_* constants.
    spares_fraction: float = 0.0
    # PHASE 7 bridge: the manufacturing QC score of the lot this design is
    # printed from (1.0 = handbook-ideal). validate() prices the reliability
    # budget with it (lambda / q); see engineering/quality.py.
    quality: float = 1.0
    # REALISM 2026-12-12: the fleet's own model runs the probe as ONE
    # monolithic bus while the genome's staged shed-plan is priced at the
    # fleet level (staged_delta_v_kms in fleet_design_verdict). Such a
    # legitimately-nested assembly sets this flag; a USER who declares a
    # multi-stage assembly inside one Vehicle stage without it is still a
    # modeling error.
    nested_staging_ok: bool = False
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

    # ---------------- maintainability (PHASE 5 completion) ----------------
    def spares_kg(self) -> float:
        """Spares mass the design carries (a fraction of the DRY bus)."""
        dry = sum(s.assembly.dry_mass_kg for s in self.stages)
        return dry * max(0.0, self.spares_fraction)

    def maintenance_factor(self) -> float:
        """Effective failure-rate multiplier from on-board spares (class-B).

        Spares do not stop wear-out, they CONVERT failures into repairs: the
        covered share of the failure-rate family is fixed on site instead of
        ending the mission. Linear coverage, floored at 20% (some failures
        -- gimbals, optics alignment -- are not field-repairable even with
        a full parts room).
        """
        coverage = max(0.0, self.spares_fraction) / SPARES_FULL_COVERAGE
        return max(0.2, 1.0 - min(1.0, coverage))

    def reliability_at(
        self, years: float, quality: float | None = None
    ) -> float:
        """Series-system reliability over ``years`` (all components).

        `quality` is the manufacturing QC score in (0, 1] (PHASE 7 bridge:
        a printed lot with quality q carries lambda / q -- worse QC, more
        failures; clamped at 0.3 so a scrap lot is pessimistic, not
        infinite). None = the design's OWN lot quality (the `quality`
        field, which validate() prices). The maintainability factor then
        converts the covered share of that rate into repairs.
        """
        q = self.quality if quality is None else quality
        q = min(1.0, max(0.3, float(q)))
        lam = 0.0
        for c in self.components():
            lam += (
                RELIABILITY_LAMBDA_PER_YEAR.get(c.kind, DEFAULT_LAMBDA_PER_YEAR)
                / q
            )
        lam *= self.maintenance_factor()
        return math.exp(-lam * max(0.0, years))

    # ---------------- the constructor's firewall, hierarchy level ----------------
    def validate(
        self,
        gravity_ms2: float = 9.81,
        flux_w_m2: float = 1361.0,
    ) -> list[Violation]:
        out: list[Violation] = []
        if not self.stages:
            return [Violation("empty_vehicle", "no stages")]
        for i, st in enumerate(self.stages):
            for v in st.assembly.validate():
                out.append(Violation(f"s{i}:{v.code}", f"{st.label}: {v.detail}"))
            out += self._check_twr(i, st, gravity_ms2)
            out += self._check_engine_life(i, st)
            # PHASE 5 completion: every stage flies as an independent craft
            # after it separates -- its own bus network at the LOCAL flux.
            for code, detail in thermal_violations(
                st.assembly.components, flux_w_m2
            ):
                out.append(Violation(f"s{i}:{code}", f"{st.label}: {detail}"))
        out += self._check_reliability()
        out += self._check_spares()
        return out

    def _check_twr(
        self, i: int, st: Stage, gravity_ms2: float
    ) -> list[Violation]:
        if st.assembly.stages > 1 and not self.nested_staging_ok:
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

    def _check_spares(self) -> list[Violation]:
        """A long mission without a parts room is unmaintainable (class-B)."""
        if self.mission_years <= MAINT_MISSION_YEARS:
            return []
        if self.spares_fraction + 1e-12 < SPARES_MIN_FRACTION:
            return [
                Violation(
                    "no_spares",
                    f"{self.mission_years:g}-yr mission carries "
                    f"{self.spares_fraction * 100:.1f}% spares < "
                    f"{SPARES_MIN_FRACTION * 100:.0f}% floor "
                    f"({self.spares_kg():.0f} kg of "
                    f"{sum(s.assembly.dry_mass_kg for s in self.stages):.0f} kg dry)",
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
            # 2 m2 (not 3): the booster's tiny 158 W bus runs COLD on big
            # panels -- the survival heaters must stay affordable from its
            # own array surplus (thermal.py checks the heater budget).
            radiator_component("b-rad", 2.0, 60.0),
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
        extra_checks={"comms": True, "interstellar": True, "survey": True},
    )
    return Vehicle(
        name="survey-two-stage",
        stages=[
            Stage("booster", booster, jettisoned=True),
            Stage("survey-bus", bus, jettisoned=False),
        ],
        payload_kg=300.0,
        mission_years=4.0,
        # PHASE 5 completion: a 4-year mission carries a parts room.
        spares_fraction=0.05,
    )
