"""Photovoltaic ageing of the fleet: radiation dose and EOL health (P3-T4).

phase_plan_1_3.md P3-T4 (approved 2026-12-08): the panel-ageing zone of the
sim.py monolith moved VERBATIM into this PanelsMixin that SimState inherits
(move-don't-rewrite, golden-slice digest must be bit-identical).

PHYS stage 8 (spec §14): radiation ageing of the photovoltaic surface.
The dose is measured in "1-AU years" of full flux: dose += flux * dt,
where flux ~ 1/a^2 is the same inverse-square normalization the surface
sun_flux and the solar charge use. The saturating BOL->EOL curve
(health = 1 - EOL_LOSS*(1-exp(-dose/D0))) lives in units/unit.py -- single
source for both the surface tick and the fleet-level stride accrual.
Ship-side accrual is ANALYTIC per stride (warp-honest): dose = rate * ticks.
Transits spend centuries between stars; class-C: a cruising probe accrues
at the 1-AU rate (its panels keep facing the sun; the mean system radius
effect is folded into D0's calibration).

The Ship dataclass keeps its panel_dose / panel_health fields (moving them
would rewrite the vehicle schema for no gain); this mixin owns the ACCRUAL
POLICY -- where the flux factor comes from and how the dose integrates.
No wall clocks (I-5); the dose is paid by sim time, not by step count.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vnp_sim.core.si import TICKS_PER_YEAR
from vnp_sim.units.unit import panel_health_of_dose

if TYPE_CHECKING:  # hints only: a runtime sim import here would be a cycle
    from vnp_sim.universe.sim import Ship


class PanelsMixin:
    """The fleet-side radiation-dose ledger of SimState."""

    # ---------------- PHYS stage 8: panel ageing (§14) ----------------
    def _age_ship_panels(self, ship: Ship, n_ticks: int) -> None:
        """Accrue n sim-minutes of radiation dose on the ship's panels.

        Flux factor by mission phase (class-C, documented): LANDED/ORBITING
        pay by their planet's orbital radius (1/a^2, the same inverse-square
        law the surface's sun_flux obeys); TRANSIT pays the 1-AU rate -- the
        cruise decades dominate fleet age, and the calibration of D0 already
        assumes full-flux exposure.
        """
        if n_ticks <= 0 or ship.panel_health is None:
            return
        if ship.state == "TRANSIT" or not ship.planet_id:
            flux_factor = 1.0
        else:
            # Performance (2026-12-12, instructions.md #35): a planet's a_au
            # is immutable, so the inverse-square factor is cached per
            # planet_id (the cached value is exactly the expression below --
            # byte-identical, and the slow path called it per ship per tick).
            cache = getattr(self, "_panel_flux_cache", None)
            if cache is None:
                cache = self._panel_flux_cache = {}
            pid = ship.planet_id
            flux_factor = cache.get(pid)
            if flux_factor is None:
                try:
                    a_au = self.planet(pid).a_au
                except KeyError:
                    flux_factor = 1.0
                else:
                    flux_factor = 1.0 / max(0.05, a_au * a_au)
                cache[pid] = flux_factor
        dose = flux_factor * (n_ticks / TICKS_PER_YEAR)
        ship.panel_dose += dose
        ship.panel_health = panel_health_of_dose(ship.panel_dose)
        # B-9 (TZ-CORE-1-VARIANT-B §13 п.2, cycle 9, night 38): the OWN
        # books of a DESIGNED stack's wings. The ship book above is
        # computed VERBATIM first (uniform ships never enter this block --
        # no structs; their float sequence is the witness's, byte-for-byte).
        # A non-bus stage that carries its own wing (StageEnergy.panels_m2,
        # B-4 -- the bus stage's record is forced zeros: the hull's farm IS
        # the ship's book, R2) accrues its OWN dose at the SAME flux factor
        # with the SAME curve -- one flux per ship per call, the class-C
        # "wings in one environment pocket" reading; no new constants. A
        # None book (every pre-B-9 pickle) does NOT migrate here: only a
        # book that already exists ages -- "no invented age" is the whole
        # 3-R discipline; a freshly designed child's books are SEEDED at
        # its birth (dose 0.0 / health 1.0, the struct builder).
        structs = getattr(ship, "stage_structs", ()) or ()
        if structs:
            n = len(structs)
            for j in range(n - 1):  # the bus stage keeps the ship's book
                st = structs[j]
                if st.panel_health is None:
                    continue  # no own book yet: it follows the ship's
                rec = st.stage_energy()
                if float(rec.panels_m2) <= 0.0:
                    continue  # reactor-only / zero records add no dose
                st.panel_dose = float(st.panel_dose) + dose
                st.panel_health = panel_health_of_dose(st.panel_dose)
