"""GEO-C2 (TZ-PLANETARY-GEOLOGY PART XXI section 70, night 74): the
extended-seed-grid diversity scan.

The section's demand: qualify the causal generation on a WIDE seed grid --
the 13 body-condition classes of the TZ, the differences arising from
composition/history/processes (never independent resource assignment), and
the RARE 16th deposit type's statistical frequency over the grid (expected
genesis conditions, generator capability, no bias, absence = valid outcome).

The grid is REGISTERED BEFORE the scan runs (no cherry-picking): the
protocol seed-42 universe + 16 fresh universe seeds 43..58. Every universe
is built through the sim's OWN construction path (SimState.create -> the
real-universe env discipline of the geo13 batteries). The scan is fully
deterministic: the same grid rebuilds the byte-identical JSON.

Output: runs/geo_c2/scan.json (committed) + the printed summary.
Runtime: ~3-4 minutes for the full grid (2-core discipline).
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vnp_sim.universe.sim import SimState

#: The registered grid: the protocol universe + 16 fresh seeds.
SEEDS = (42, *tuple(range(43, 59)))

#: The 13 TZ body-condition classes (TZ section 70's own list, mapped to
#: the formation-fact classifiers of the geo13-diversity battery; the
#: 63.1 vocabulary adds the heterogeneous/quiet two which we also count).
CLASSES = (
    "iron-rich", "iron-poor", "dry", "water-bearing", "dry-basaltic",
    "hydrated", "strongly-differentiated", "weakly-differentiated",
    "volcanic-provinces", "hydrothermal-provinces",
    "sedimentary-evaporite-basins", "metamorphic-areas", "deep-rich",
    "poor-surface", "resource-deficient",
)

_OUT = Path("runs/geo_c2/scan.json")


def _feo(planet) -> float:
    for name, wt in planet.chemistry:
        if name == "FeO":
            return float(wt)
    return 0.0


def _body_facts(sim, planet, surface):
    """The formation facts + the condition-class membership of one body."""
    h, pm, tmap = sim._geo_stacks[planet.id]
    kinds = {pr.kind for pr in pm.provinces}
    deep_kg = sum(d.recoverable_mass_kg for d in tmap.deposits
                  if d.access_class == "deep")
    surf_kg = sum(d.recoverable_mass_kg for d in tmap.deposits
                  if d.access_class != "deep")
    water_history = h.water_history
    classes = []
    feo = _feo(planet)
    if feo >= 15.0:
        classes.append("iron-rich")
    if feo < 2.0:
        classes.append("iron-poor")
    if water_history == "none":
        classes.append("dry")
    if water_history in ("persistent", "transient-ancient",
                         "ice-dominated"):
        classes.append("water-bearing")
    if water_history == "none" and "volcanic-plains" in kinds:
        classes.append("dry-basaltic")
    if water_history in ("persistent", "transient-ancient",
                         "ice-dominated") and (
            "cryo-hydrated-plains" in kinds
            or any(d.dtype in ("hydrated", "cryogenic", "brine-derived")
                   for d in tmap.deposits)):
        classes.append("hydrated")
    if h.differentiation == "differentiated":
        classes.append("strongly-differentiated")
    if h.differentiation in ("partial", "undifferentiated"):
        classes.append("weakly-differentiated")
    if "volcanic-plains" in kinds or "volcanic-province" in kinds:
        classes.append("volcanic-provinces")
    if h.has_episode("hydrothermal"):
        classes.append("hydrothermal-provinces")
    if kinds & {"sedimentary-basin", "evaporite-basin"}:
        classes.append("sedimentary-evaporite-basins")
    if "orogenic-belt" in kinds:
        classes.append("metamorphic-areas")
    if deep_kg > 9.0 * surf_kg and deep_kg > 0.0:
        classes.append("deep-rich")
    if surf_kg == 0.0:
        classes.append("poor-surface")
    # the honest resource-deficient class: no routable deposit content at
    # all (the honest poverty -- nothing invented for the probe)
    routable = any(
        any(kg > 0.0 for _m, kg in od_realized(d)) for d in tmap.deposits
    ) if tmap.deposits else False
    if not routable:
        classes.append("resource-deficient")
    return {
        "planet_id": planet.id,
        "feo_wt": round(feo, 3),
        "water_history": water_history,
        "differentiation": h.differentiation,
        "volcanic": h.volcanic,
        "thermal_regime": h.thermal_regime,
        "province_kinds": sorted(kinds),
        "hydrothermal_episode": bool(h.has_episode("hydrothermal")),
        "n_deposits": len(tmap.deposits),
        "deep_recoverable_kg": deep_kg,
        "surface_recoverable_kg": surf_kg,
        "routable_content": bool(routable),
        "deposit_types": sorted(Counter(
            d.dtype for d in tmap.deposits
        ).items()),
        "classes": classes,
    }


def od_realized(dep):
    """The routable content rows of one deposit (the carrier table)."""
    from vnp_sim.world import ore_deposits as od

    return od.realized_contained(
        dep.carriers, float(dep.ore_share), 1.0
    ).items()


def main() -> None:
    # the geo13-battery env discipline: the REAL measured bodies
    saved: dict[str, str] = {}
    for key in ("VON_SOLAR_LEGACY", "VON_SOLAR_LEGACY_FROM_CONFTEST"):
        if key in os.environ:
            saved[key] = os.environ.pop(key)
    try:
        universe = []
        for seed in SEEDS:
            sim = SimState.create(seed=seed)
            bodies = []
            for _sid, planets in sim.planets_by_star.items():
                for p in planets:
                    if not p.landable:
                        continue
                    surface = sim.get_surface(p.id)
                    bodies.append(_body_facts(sim, p, surface))
            universe.append({
                "seed": seed,
                "n_landable": len(bodies),
                "bodies": bodies,
            })
    finally:
        os.environ.update(saved)

    # the aggregates
    all_classes: Counter[str] = Counter()
    type_census: Counter[str] = Counter()
    hydro_bodies = 0
    hydro_district_provinces = 0
    sixteen = []
    total_bodies = 0
    for u in universe:
        total_bodies += u["n_landable"]
        for b in u["bodies"]:
            all_classes.update(b["classes"])
            for dtype, n in b["deposit_types"]:
                type_census[dtype] += n
                if dtype == "seafloor-massive-sulfide":
                    sixteen.append((u["seed"], b["planet_id"], n))
            if "hydrothermal-district" in b["province_kinds"]:
                hydro_district_provinces += 1
            if b["hydrothermal_episode"]:
                hydro_bodies += 1
    summary = {
        "grid": list(SEEDS),
        "universes": len(SEEDS),
        "total_landable_bodies": total_bodies,
        "class_census": dict(sorted(all_classes.items())),
        "deposit_type_census": dict(sorted(type_census.items())),
        "bodies_with_hydrothermal_episode": hydro_bodies,
        "bodies_with_hydrothermal_district_province": (
            hydro_district_provinces),
        "seafloor_massive_sulfide_instances": sixteen,
    }
    _OUT.parent.mkdir(parents=True, exist_ok=True)
    _OUT.write_text(json.dumps(
        {"summary": summary, "universes": universe}, indent=1,
        sort_keys=True,
    ) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
