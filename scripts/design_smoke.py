"""Smoke: mission-driven child design (PHYS stage 10).

The mother at sol-p1 builds a child whose assigned star is known; the design
must (a) close the hull, (b) honestly lift off at the birth world, (c) honestly
land at the mission target, (d) honestly ascend there, (e) pass the sim's birth
guarantee with a rich parent tank.
"""

from vnp_sim.universe.sim import SimState, surface_gravity_ms2, low_orbit_speed_ms
from vnp_sim.universe.propulsion import surface_burn_ticket, BUILD_LOSS_FACTOR
from vnp_sim.engineering.probe import build_vn_probe
from vnp_sim.units.my_bot import Bot


def main() -> None:
    sim = SimState.create(42)
    sim.spawn_bot_ship(Bot)
    ship = next(iter(sim.ships.values()))
    ship.fuel_kg = ship.fuel_cap_kg  # rich mother
    obs = sim._bot_observation(ship)
    o = ship.bot._norm(obs)
    d = ship.bot._child_design(o)
    print("design:", d)
    print("target star for the child:", ship.bot._child_target_star(o))
    b = build_vn_probe(d["dry_kg"], d["engine"], d.get("rover_count", 2),
                       d["fuel_frac"] * 450_000.0, d["stages"], d["engines"])
    viol = b.validate()
    print("hull:", round(next(c.mass_kg for c in b.components if c.cid == "p-hull")),
          "violations:", [v.code for v in viol] or "none")
    planet = sim.planet(ship.planet_id)
    thrust = d["engines"] * 3_000_000.0
    asc = surface_burn_ticket(d["dry_kg"], low_orbit_speed_ms(planet), thrust,
                              surface_gravity_ms2(planet), 40_000.0,
                              d["stages"], phase="ascent")
    print("ascent at birth:", None if asc is None else (asc[0] / 1000, asc[1]))
    tgt_star = ship.bot._child_target_star(o)
    tps = sim.planets_by_star.get(tgt_star, [])
    if tps:
        tgt = max(tps, key=lambda p: p.resource_rich)
        land = surface_burn_ticket(d["dry_kg"], low_orbit_speed_ms(tgt), thrust,
                                   surface_gravity_ms2(tgt), 40_000.0,
                                   d["stages"], phase="landing")
        asc2 = surface_burn_ticket(d["dry_kg"], low_orbit_speed_ms(tgt), thrust,
                                   surface_gravity_ms2(tgt), 40_000.0,
                                   d["stages"], phase="ascent")
        print(f"mission target {tgt.id}: land",
              None if land is None else round(land[1]),
              "ascend", None if asc2 is None else round(asc2[1]))
    ship.hold_kg = d["dry_kg"] * BUILD_LOSS_FACTOR * 1.5
    ok = sim.build_child(ship.id, design=dict(d))
    print("build_child with design:", ok, "last_result:", ship.last_result)


if __name__ == "__main__":
    main()
