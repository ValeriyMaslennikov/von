"""Engineering models for self-reproducing probe construction (PHYS stage 2).

Owner instruction "улучшение физики.md", Часть I (components, materials,
assembly) and §12 (structural checks): a craft is a BUILD of components, each
with physical characteristics, and the constructor must reject designs that
cannot work (thin tank walls, missing radiators, power deficits...).

Layer rules:
- this package depends ONLY on vnp_sim.universe.propulsion (the engine roster
  lives in exactly one place) — never on units/world (no cycles);
- every number is either a real handbook value (materials, class-B) or derived
  from a formula written next to it (tank wall, radiator area, tank capacity);
- approximations are documented and have a stated applicability domain.
"""

from vnp_sim.engineering.assembly import Assembly, Violation
from vnp_sim.engineering.components import ComponentSpec, Kind
from vnp_sim.engineering.drone import build_research_drone

__all__ = [
    "Assembly",
    "ComponentSpec",
    "Kind",
    "Violation",
    "build_research_drone",
]
