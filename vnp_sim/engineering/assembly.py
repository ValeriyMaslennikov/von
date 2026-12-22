"""Assembly: build a craft from components and check that it can actually work
(PHYS stage 2, owner instruction §5, §12-§14).

`validate()` is the constructor's firewall: it lists every violation that makes
the design non-buildable or non-operable (missing subsystems, power deficit,
thermal deficit, over-pressure walls, no Δv for the mission). The reference
drone validates clean; tests deliberately break it in each way and must see
the matching violation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from vnp_sim.engineering.components import (
    ComponentSpec,
    Kind,
    radiator_capacity_w,
    solar_power_w,
)
from vnp_sim.universe.propulsion import (
    fuel_for_dv,
    stage_fuel_shares,
    staged_delta_v_kms,
    staged_delta_v_seq_kms,
)

# Required subsystems (owner instruction §5: "наличие всех обязательных
# подсистем"; the minimal set a working craft cannot go without).
REQUIRED_KINDS: tuple[Kind, ...] = (
    "hull", "engine", "tank", "solar", "battery", "radiator", "computer",
)

# Average duty factors for the power budget (class-C: the plant does not run
# everything at full draw simultaneously, but avionics never sleep).
DUTY_AVIONICS = 1.0
DUTY_PAYLOAD = 0.35

# Compatibility requirements (§5 "совместимость компонентов"): mission flags
# in `extra_checks` demand specific component kinds. The validator turns a
# missing pairing into a machine-readable violation, so an incompatible build
# cannot be assembled (PHYS stage 2 cont.).
MISSION_REQUIREMENTS: dict[str, Kind] = {
    "landing": "heatshield",  # the mission ends on a surface
    "comms": "antenna",  # the craft talks to its bus/fleet
    "interstellar": "sensor",  # the mission leaves the home system
    "survey": "sensor",  # PHASE 6: deposit mapping needs an instrument
}


@dataclass(frozen=True)
class Violation:
    """One reason the design cannot be built or operated as intended."""

    code: str  # stable machine-readable code
    detail: str


@dataclass
class Assembly:
    """An ordered build of components + loaded propellant = a craft design."""

    name: str
    components: list[ComponentSpec]
    mission_dv_kms: float = 40.0  # the Δv the design must be able to deliver
    propellant_kg: float = 0.0  # loaded on top of the dry mass
    payload_kg: float = 0.0  # carried cargo (part of the final mass)
    stages: int = 1  # 2026-12-04: staged designs are evaluated AS DESIGNED
    # Э3 (TZ-MULTISTAGE-TECH §3.4.3): the per-stage design. Empty tuple = the
    # legacy uniform stack (one family everywhere; the single-ue checks).
    # Non-empty: stage j's family, with `stage_fuel_frac` the normalized
    # per-stage fuel shares -- the dv is priced by the per-stage sequential
    # model and the validator allows different families BETWEEN stages.
    stage_families: tuple[str, ...] = ()
    stage_fuel_frac: tuple[float, ...] = ()
    extra_checks: dict = field(default_factory=dict)

    # ---------------- derived characteristics ----------------
    @property
    def dry_mass_kg(self) -> float:
        return sum(c.mass_kg for c in self.components)

    @property
    def propellant_capacity_kg(self) -> float:
        tanks = [c for c in self.components if c.kind == "tank"]
        return sum(t.propellant_capacity_kg for t in tanks)

    @property
    def engine(self) -> ComponentSpec:
        for c in self.components:
            if c.kind == "engine":
                return c
        raise KeyError("no engine component")

    @property
    def ue_ms(self) -> float:
        for c in self.components:
            if c.kind == "engine":
                return c.exhaust_velocity_ms
        return 0.0  # no engine: zero exhaust velocity, zero delta-v

    def final_mass_kg(self) -> float:
        """Mass left when the tanks run dry: dry bus + payload."""
        return self.dry_mass_kg + self.payload_kg

    def stage_ue_kms_seq(self) -> tuple[float, ...]:
        """Exhaust velocity (km/s) of each designed stage's family (Э3)."""
        from vnp_sim.universe.propulsion import engine as _engine

        return tuple(_engine(f).ue_kms for f in self.stage_families)

    def delta_v_kms(self) -> float:
        """Tsiolkovsky with the LOADED propellant, staged AS DESIGNED.

        stages == 1 is the textbook equation; stages > 1 sheds spent modules
        (the same staged_delta_v_kms the fleet flies), so a staged blueprint is
        validated at the Δv it will actually deliver — never less.

        Э3: a designed per-stage stack prices the dv by the SEQUENTIAL
        per-stage model (each stage burns its share with its own ue) -- the
        mixed-family architectures finally price their honest capacity.
        Uniform stacks keep the legacy single-ue math bit-identical.
        """
        if self.ue_ms <= 0.0:
            return 0.0
        m1 = self.final_mass_kg()
        if m1 <= 0.0:
            return 0.0
        if self.stage_families and len(self.stage_families) == max(1, int(self.stages)):
            return staged_delta_v_seq_kms(
                m1,
                self.propellant_kg,
                self.stage_ue_kms_seq(),
                stage_fuel_shares(max(1, int(self.stages)), self.stage_fuel_frac),
            )
        m0 = m1 + self.propellant_kg
        if self.stages > 1:
            return staged_delta_v_kms(m1, self.propellant_kg, self.stages, self.ue_ms / 1000.0)
        return self.ue_ms * math.log(m0 / m1) / 1000.0

    def fuel_for_dv_kg(self, dv_ms: float) -> float:
        """Propellant needed to add dv to the craft's residual mass."""
        return fuel_for_dv(self.final_mass_kg(), dv_ms, self.ue_ms)

    # ---------------- the constructor's firewall ----------------
    def validate(self) -> list[Violation]:
        out: list[Violation] = []
        out += self._check_subsystems()
        out += self._check_mission_compatibility()
        out += self._check_masses()
        out += self._check_power()
        out += self._check_thermal()
        out += self._check_tank_walls()
        out += self._check_delta_v()
        return out

    def _check_mission_compatibility(self) -> list[Violation]:
        """Mission flags demand their component pairings (§5, PHYS 2 cont.)."""
        have = {c.kind for c in self.components}
        out: list[Violation] = []
        for flag, kind in MISSION_REQUIREMENTS.items():
            if self.extra_checks.get(flag) and kind not in have:
                out.append(
                    Violation(
                        f"no_{kind}",
                        f"mission flag '{flag}' requires a {kind} component",
                    )
                )
        # B-7 (TZ-CORE-1-VARIANT-B §11, cycle 9): the cross_feed manifold
        # is only certifiable on a REAL multi-stage stack -- a uniform or
        # single-stage craft has no inter-stage plumbing to certify (no
        # structures, no lines, no pump seat). The flag rides the design
        # claim (probe.py sets it ONLY when the blueprint carries the
        # claim); refusing it here is the design_invalid the birth gate
        # reports -- a ghost claim never reaches a hull.
        if self.extra_checks.get("cross_feed") and len(self.stage_families) < 2:
            out.append(
                Violation(
                    "cross_feed_unstacked",
                    "cross_feed requires a designed per-stage stack (2+)",
                )
            )
        return out

    def _check_subsystems(self) -> list[Violation]:
        have = {c.kind for c in self.components}
        missing = [k for k in REQUIRED_KINDS if k not in have]
        if missing:
            return [Violation("missing_subsystem", ", ".join(sorted(missing)))]
        engines = [c for c in self.components if c.kind == "engine"]
        if self.stage_families and len(self.stage_families) == max(1, int(self.stages)):
            # Э3: a DESIGNED per-stage stack. The rule stays per-stage (the
            # PROPULSION_REALISM §0.4 discipline, stage-wise): inside ONE
            # stage every module is the same family; BETWEEN stages any
            # legal families may mix (that is the target design freedom).
            groups: dict[int, set[float]] = {}
            for c in engines:
                idx = int(c.extra.get("stage_index", -1))
                if idx < 0:
                    return [
                        Violation(
                            "engine_ambiguous",
                            "per-stage stack has an unattributed engine component",
                        )
                    ]
                groups.setdefault(idx, set()).add(round(c.exhaust_velocity_ms, 3))
            for idx, fams in sorted(groups.items()):
                if len(fams) > 1:
                    return [
                        Violation(
                            "engine_ambiguous",
                            f"stage {idx + 1}: {len(fams)} families in one stage",
                        )
                    ]
            if sorted(groups) != list(range(len(self.stage_families))):
                return [
                    Violation(
                        "engine_ambiguous",
                        "per-stage stack does not cover every stage",
                    )
                ]
            return []
        # PHYS stage 10: a CLUSTER of identical drive modules is a legal
        # design (one family, n mounted copies -- the genome's `engines`).
        # Ambiguity is mixing FAMILIES: two different exhaust velocities in
        # one stack have no single ue to fly the rocket equation with.
        families = {round(c.exhaust_velocity_ms, 3) for c in engines}
        if len(families) > 1:
            return [
                Violation(
                    "engine_ambiguous",
                    f"{len(engines)} engine components of {len(families)} families",
                )
            ]
        return []

    def _check_masses(self) -> list[Violation]:
        bad = [c.cid for c in self.components if c.mass_kg <= 0.0]
        if bad:
            return [Violation("nonpositive_mass", ", ".join(bad))]
        return []

    def _check_power(self) -> list[Violation]:
        """Average generation must cover average draw (battery only smooths)."""
        solar = [c for c in self.components if c.kind == "solar"]
        # PHASE 3-E (TZ-SIM-DEEPENING §11): the BOOKED fission blocks are a
        # generation source INDEPENDENT of the solar flux -- the honest
        # all-system electric supply. The bus ledger referees the SUM
        # (farm + reactor) against both the PMAD rating and the duty draw.
        reactor_w = sum(
            float(c.extra.get("reactor_rating_w", 0.0) or 0.0)
            for c in self.components
        )
        if not solar and reactor_w <= 0.0:
            return [Violation("power_deficit", "no solar array")]
        gen = sum(solar_power_w(c.area_m2, c.efficiency) for c in solar) + reactor_w
        # PHASE 10-4 (TZ-SIM-DEEPENING §3): the bus rating must be BACKED by
        # the generation -- a PMAD rated above what the farm generates at
        # 1 AU PLUS what the booked reactor blocks deliver is a fiction (the
        # switchgear cannot route power that never arrives). The consumers'
        # draw is checked below; the rating is the CEILING of what the bus
        # may route, so the sources must at least cover it.
        for c in self.components:
            rating_w = float(c.extra.get("bus_rating_w", 0.0) or 0.0)
            if rating_w > 0.0 and gen + 1e-9 < rating_w:
                return [
                    Violation(
                        "bus_overrated",
                        f"bus rating {rating_w:.0f} W > generation {gen:.0f} W",
                    )
                ]
        draw = 0.0
        for c in self.components:
            if c.kind == "solar" or c.kind == "radiator":
                continue
            duty = (
                DUTY_PAYLOAD
                if c.kind in ("drill", "manipulator", "furnace", "machine", "printer")
                else DUTY_AVIONICS
            )
            draw += c.power_draw_w * duty
        if gen + 1e-9 < draw:
            return [
                Violation(
                    "power_deficit",
                    f"draw {draw:.0f} W > generation {gen:.0f} W",
                )
            ]
        return []

    def _check_thermal(self) -> list[Violation]:
        """Radiators must reject the waste heat the bus produces."""
        rads = [c for c in self.components if c.kind == "radiator"]
        if not rads:
            return [Violation("thermal_deficit", "no radiator")]
        heat = sum(c.heat_w for c in self.components if c.kind != "engine")
        # Engine burns are short; their heat rides the open cycle (documented
        # approximation: steady-state bus budget only).
        cap = sum(radiator_capacity_w(c.area_m2) for c in rads)
        if cap + 1e-9 < heat:
            return [
                Violation(
                    "thermal_deficit",
                    f"heat {heat:.0f} W > rejection {cap:.0f} W",
                )
            ]
        return []

    def _check_tank_walls(self) -> list[Violation]:
        """Re-verify each tank's wall against its rated pressure (hoop, sphere)."""
        out: list[Violation] = []
        for c in self.components:
            if c.kind != "tank":
                continue
            r = float(c.extra.get("radius_m", 0.0))
            t = float(c.extra.get("wall_mm", 0.0)) / 1000.0
            if r <= 0.0 or t <= 0.0:
                out.append(Violation("tank_wall_unknown", c.cid))
                continue
            sigma_mpa = c.rated_pressure_mpa * r / (2.0 * t)
            allow = c.material.yield_mpa / 2.0
            if sigma_mpa > allow + 1e-6:  # float identity, not a real overpressure
                out.append(
                    Violation(
                        "tank_overpressure",
                        f"{c.cid}: {sigma_mpa:.0f} MPa > allow {allow:.0f} MPa",
                    )
                )
        return out

    def _check_delta_v(self) -> list[Violation]:
        """The design must be able to fly its stated mission (Tsiolkovsky)."""
        tanks = [c for c in self.components if c.kind == "tank"]
        if tanks and self.propellant_kg <= 0.0:
            return [Violation("no_propellant_load", "tank present, tanks empty")]
        if self.delta_v_kms() + 1e-9 < self.mission_dv_kms:
            return [
                Violation(
                    "delta_v_short",
                    f"{self.delta_v_kms():.1f} km/s < mission {self.mission_dv_kms:.1f} km/s",
                )
            ]
        return []

    def temperature_clamp_c(self) -> tuple[float, float]:
        """The tightest component limits define the bus operating envelope."""
        lo = max(c.temp_min_c for c in self.components)
        hi = min(c.temp_max_c for c in self.components)
        return (lo, hi)
