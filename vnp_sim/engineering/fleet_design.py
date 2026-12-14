"""PHASE 5 completion: the LIVE fleet design seen through the constructor.

The genome (universe/genome.py) is the heritable blueprint; engineering/
probe.py builds its component sum and economy.build_child refuses an
unassemblable mutation at the ASSEMBLY level (power, thermal capacity,
tank walls, delta-v, hull closure). This module closes the remaining
instructions.md PHASE 5 gap -- "materials in the live design (genome ->
Vehicle)" and "constructor integration with build_child" -- by wrapping the
genome design as a Vehicle and running the checks the fleet's own path
does NOT run:

- engine life: the design's mission dv priced as one continuous burn
  against the SAME drive resource the fleet enforces (rated x 1.5,
  ENGINE_FAIL_FRACTION) — a blueprint that would burn its drive past the
  resource within the mission is refused;
- reliability budget: the series system over the probe's own components
  with the maintainability (spares) model — a fleet probe must beat the
  R_MIN floor over its mission life;
- thermal network: the bus solved at the LOCAL flux (the replicator runs
  where the parent lives: flux = solar constant x L / a^2) — a mutation
  replicated around a dim M-dwarf is checked where it will actually work.

The verdict is machine-readable: under the owner gate VON_VEHICLE_CHECKS=1
(universe/economy.py build_child) a failing verdict joins the
design_invalid refusal codes. The gate ships OFF — with it closed nothing
reads this module and the closed-gate run is untouched (golden discipline).
"""

from __future__ import annotations

import os

from vnp_sim.engineering.assembly import Violation
from vnp_sim.engineering.probe import PROBE_MISSION_DV_KMS, build_vn_probe
from vnp_sim.engineering.vehicle import (
    SPARES_MIN_FRACTION,
    Stage,
    Vehicle,
)
from vnp_sim.universe.genome import Genome
from vnp_sim.universe.propulsion import engine, staged_delta_v_kms

# Fleet design policy (class-B, stated): replicated probes carry a parts
# room of SPARES_FLEET_FRACTION of dry mass and a MISSION_YEARS design life
# -- the same numbers the fleet's mortality statistics live on. 10% is the
# maintenance budget that keeps the seed blueprint above R_MIN over 4
# years AND leaves headroom for the PHASE 7 quality penalty (a worn plant
# prints lots the constructor still accepts; only the worn+ancient worst
# case trips the floor -- then the plant overhauls first).
SPARES_FLEET_FRACTION = max(SPARES_MIN_FRACTION, 0.10)
MISSION_YEARS = 4.0

# Solar constant at 1 AU (W/m2) -- the same reference solar_power_w uses.
SOLAR_CONSTANT_W_M2 = 1361.0

# Owner gate (PHASE 5 completion): flip per run via VON_VEHICLE_CHECKS=1.
# Off by default -- the closed gate keeps the fleet path byte-identical.
VEHICLE_CHECKS: bool = os.environ.get("VON_VEHICLE_CHECKS", "0") == "1"


def local_flux_w_m2(luminosity_solar: float, a_au: float) -> float:
    """Solar flux at an orbit (inverse square, class-B: no atmosphere)."""
    if a_au <= 0.0:
        return SOLAR_CONSTANT_W_M2
    return SOLAR_CONSTANT_W_M2 * max(0.0, luminosity_solar) / (a_au * a_au)


def fleet_vehicle(
    genome: Genome,
    mission_years: float = MISSION_YEARS,
    spares_fraction: float = SPARES_FLEET_FRACTION,
) -> Vehicle:
    """The genome's blueprint as a constructor Vehicle (one probe, one bus).

    The probe is a MONOLITHIC design in the fleet's own model: the genome's
    `stages` is the sequential shed-structure burn plan the fleet prices
    with staged_delta_v_kms (structure sheds, engines persist), not a
    classic multi-engine stack. The hierarchy check therefore runs the
    whole craft as ONE stage -- the level where reliability, engine life
    and the thermal bus physically live for this design family.
    """
    assembly = build_vn_probe(
        genome.dry_kg,
        genome.engine_name,
        genome.rover_count,
        genome.fuel_cap_kg,
        # The Vehicle model is MONOLITHIC by design; the assembly carries the
        # genome's shed plan so its dv firewall validates the DELIVERED dv
        # (REALISM 2026-12-12), and nested_staging_ok documents that the
        # fleet prices that plan itself (fleet_design_verdict).
        stages=genome.stages,
        engines=genome.engines,
        # PHASE 10-4: the design's own bus hardware -- the Vehicle checks
        # the same power balance the fleet validator does (the open-gate
        # firewall must model what actually flies, not the reference bus).
        panels_m2=float(getattr(genome, "panels_m2", 0.0) or 0.0),
        bus_kw=float(getattr(genome, "bus_kw", 0.0) or 0.0),
        tank_material=str(getattr(genome, "tank_material", "Ti-6Al-4V")),
        # PHASE 3-E: the booked fission blocks (the SUM farm+reactor is the
        # generation the hierarchy firewall referees; legacy genomes pass 0).
        reactor_blocks=int(getattr(genome, "reactor_blocks", 0) or 0),
    )
    return Vehicle(
        name=f"genome-{genome.engine_name}-x{genome.engines}",
        stages=[Stage("bus", assembly, jettisoned=False)],
        payload_kg=0.0,  # rovers ride as components (probe.py ledger)
        mission_years=mission_years,
        spares_fraction=spares_fraction,
        nested_staging_ok=True,
        extra_checks=dict(assembly.extra_checks),
    )


def fleet_design_verdict(
    genome: Genome,
    gravity_ms2: float,
    flux_w_m2: float,
    mission_years: float = MISSION_YEARS,
    spares_fraction: float = SPARES_FLEET_FRACTION,
    quality: float = 1.0,
) -> list[Violation]:
    """Run the constructor's firewall on a LIVE fleet design.

    `gravity_ms2` prices the TWR gate where the child must fly (its birth
    world), `flux_w_m2` prices the thermal bus and the power/heat balance
    where it must work, `quality` is the manufacturing QC score of the lot
    (PHASE 7 bridge; 1.0 = handbook-ideal production).
    """
    # REALISM 2026-12-12: the design must fly its class mission at the dv it
    # will actually DELIVER -- the genome's staged burn plan (the same
    # staged_delta_v_kms the fleet prices), not the single-stage textbook
    # value. The Vehicle model is monolithic, so this check lives here.
    staged_dv = staged_delta_v_kms(
        genome.dry_kg, genome.fuel_cap_kg, genome.stages,
        engine(genome.engine_name).ue_kms,
    )
    if staged_dv + 1e-9 < PROBE_MISSION_DV_KMS:
        return [
            Violation(
                "dv_short",
                f"staged dv {staged_dv:.1f} km/s < mission "
                f"{PROBE_MISSION_DV_KMS:.1f} km/s",
            )
        ]
    vehicle = fleet_vehicle(genome, mission_years, spares_fraction)
    # PHASE 7 bridge: the lot's QC score prices the reliability budget.
    vehicle.quality = float(quality)
    return vehicle.validate(
        gravity_ms2=max(0.01, float(gravity_ms2)),
        flux_w_m2=max(1.0, float(flux_w_m2)),
    )


__all__ = [
    "MISSION_YEARS",
    "SPARES_FLEET_FRACTION",
    "fleet_design_verdict",
    "fleet_vehicle",
    "local_flux_w_m2",
]
