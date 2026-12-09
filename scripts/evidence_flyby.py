"""PHASE 4 completion evidence: a gravity-assist ticket the direct Hohmann refuses.

The honest demonstration the journal cites:
1. pick the star whose outer hop admits an assisted route with the largest
   real saving (deterministic catalog sweep, seed 2026);
2. build the sim scenario and starve the probe tank to just below the DIRECT
   ticket requirement -- the direct hop refuses (not_enough_fuel);
3. open the owner gate (navigation.GRAV_ASSISTS = True, the exact state
   VON_GRAV_ASSISTS=1 produces at import) -- the SAME hop books on the
   assisted route, the SHIP_FLYBY horizon resolves in warp, the probe arrives;
4. print the numbers and save the route chart to reports/.

Run: python scripts/evidence_flyby.py
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

font_manager.fontManager.addfont(
    "/usr/share/fonts/truetype/chinese/NotoSansSC-Regular.ttf"
)
plt.rcParams["font.sans-serif"] = ["Noto Sans SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

from vnp_sim.universe import navigation  # noqa: E402
from vnp_sim.universe.assists import plan_flyby_route  # noqa: E402
from vnp_sim.universe.catalog import build_universe  # noqa: E402
from vnp_sim.universe.orbits import (  # noqa: E402
    G_MS2,
    low_orbit_speed_ms,
    planet_mass_kg,
    star_mu,
    surface_gravity_ms2,
)
from vnp_sim.universe.propulsion import (  # noqa: E402
    staged_fuel_for_dv,
    surface_burn_ticket,
)

YR = 3.156e7  # s
DEG = 180.0 / math.pi


def _ellipse_points(r_p_au: float, r_a_au: float, nus) -> tuple[list, list]:
    """Polar ellipse around the focus (the star), perihelion at angle 0."""
    a_m = 0.5 * (r_p_au + r_a_au)
    e = (r_a_au - r_p_au) / (r_a_au + r_p_au)
    xs, ys = [], []
    for nu in nus:
        r = a_m * (1.0 - e * e) / (1.0 + e * math.cos(nu))
        xs.append(r * math.cos(nu))
        ys.append(r * math.sin(nu))
    return xs, ys


def _nu_at_radius(r_p_au: float, r_a_au: float, r_au: float) -> float:
    """True anomaly of the OUTBOUND crossing at radius r (0 < nu < pi)."""
    a_m = 0.5 * (r_p_au + r_a_au)
    e = (r_a_au - r_p_au) / (r_a_au + r_p_au)
    p = a_m * (1.0 - e * e)
    cos_nu = max(-1.0, min(1.0, (p / r_au - 1.0) / e))
    return math.acos(cos_nu)


def find_case():
    """Deterministic sweep: the best assisted outer hop in the catalog."""
    stars, by_star = build_universe(2026)
    best = None
    for sid, planets in sorted(by_star.items()):
        planets = sorted(planets, key=lambda p: p.a_au)
        if len(planets) < 3:
            continue
        mu = star_mu(stars[sid])
        dep, tgt = planets[0], planets[-1]
        for assist in planets[1:-1]:
            r = plan_flyby_route(
                dep.a_au, tgt.a_au, assist.a_au, assist.id,
                assist.radius_km * 1000.0, mu, G_MS2 * planet_mass_kg(assist),
            )
            if r is not None and (best is None or r.saving_ms > best[0].saving_ms):
                best = (r, sid, dep, assist, tgt)
    return best


def main() -> int:
    case = find_case()
    assert case is not None, "no assisted case in the catalog sweep"
    route, sid, dep, assist, tgt = case
    print(f"=== {sid}: {dep.id} ({dep.a_au:.2f} AU) -> {tgt.id} "
          f"({tgt.a_au:.2f} AU), assist {assist.id} ({assist.a_au:.2f} AU) ===")
    dv1_direct = route.dv_direct_ms - route.dv_capture_ms
    print(f"direct Hohmann ticket : {route.dv_direct_ms/1000:6.2f} km/s "
          f"(dep {dv1_direct/1000:.2f} + cap {route.dv_capture_ms/1000:.2f})")
    print(f"assisted ticket       : {route.dv_total_ms/1000:6.2f} km/s "
          f"(dep onto E0 {route.dv_departure_ms/1000:.2f} + cap "
          f"{route.dv_capture_ms/1000:.2f})")
    print(f"saving                : {route.saving_ms/1000:6.2f} km/s "
          f"({100*route.saving_ms/route.dv_direct_ms:.1f}% of the direct ticket)")
    print(f"flyby geometry        : v_inf {route.v_inf_ms/1000:.2f} km/s, "
          f"turn {route.turn_rad*DEG:.1f} deg at rp {route.rp_m/1000:.0f} km "
          f"-> pump {route.pump_dv_ms/1000:.2f} km/s")
    print(f"calendar              : leg1 {route.t_leg1_s/YR:.2f} yr + "
          f"leg2 {route.t_leg2_s/YR:.2f} yr (per-arc Kepler TOFs)")
    print(f"E0 aphelion           : {route.a0_au:.3f} AU (between the assist "
          f"{assist.a_au:.2f} and target {tgt.a_au:.2f})")

    # --- sim story: the SAME starved hop refuses, then flies ---------------
    from vnp_sim.universe import sim as simmod

    simmod.ANALYTIC_WARP = True
    sim = simmod.SimState.create(seed=2026)
    ship = sim.spawn_ship("E-1", sid, dep.id, is_bot=False)
    sim.tick = 4 * 1440
    final_mass = ship.dry_kg + ship.hold_kg
    fuel_direct = staged_fuel_for_dv(
        final_mass, route.dv_direct_ms, ship.ue_ms, ship.stages
    )
    land_ticket = surface_burn_ticket(
        final_mass, low_orbit_speed_ms(tgt), ship.thrust_n,
        surface_gravity_ms2(tgt), ship.ue_ms, ship.stages, phase="landing",
    )
    need = fuel_direct + (land_ticket[1] if land_ticket else 0.0)
    fuel_assisted = staged_fuel_for_dv(
        final_mass, route.dv_total_ms, ship.ue_ms, ship.stages
    )
    # Starve to just below the DIRECT total but above the ASSISTED total:
    # the direct hop must honestly refuse, the assisted must honestly book.
    ship.fuel_kg = need * 0.97
    assert fuel_assisted + (land_ticket[1] if land_ticket else 0.0) < ship.fuel_kg
    ok_direct = sim.travel_to_planet(ship.id, tgt.id)
    print(f"\nsim, gate CLOSED: tank {ship.fuel_kg:.0f} kg < direct ticket "
          f"{need:.0f} kg -> travel_to_planet = {ok_direct} (honest refusal)")
    assert ok_direct is False

    navigation.GRAV_ASSISTS = True  # exactly what VON_GRAV_ASSISTS=1 yields
    ok_assisted = sim.travel_to_planet(ship.id, tgt.id)
    assert ok_assisted is True, "the assisted hop must book"
    print(f"sim, gate OPEN  : the same hop books via {ship.flyby_assist_id} "
          f"(flyby tick {ship.flyby_tick}, arrival {ship.arrival_tick}, "
          f"fuel charged {need*0.97 - ship.fuel_kg:.0f} kg)")
    sim.step(max(1, ship.flyby_tick - sim.tick + 2))
    assert ship.flyby_done is True
    print(f"SHIP_FLYBY resolved in warp at tick {ship.flyby_tick} "
          f"(pump {ship.flyby_pump_dv_ms/1000:.2f} km/s)")
    sim.step(max(1, ship.arrival_tick - sim.tick + 2))
    assert ship.state == "ORBITING" and ship.planet_id == tgt.id
    print(f"SHIP_ARRIVED at tick {ship.arrival_tick} ({tgt.id}, "
          f"fuel left {ship.fuel_kg:.0f} kg)")

    # --- the route chart ----------------------------------------------------
    full = [2.0 * math.pi * i / 720 for i in range(721)]
    # The handoff happens at the SAME radius on two different ellipses: E0
    # crosses at its own true anomaly, the direct ellipse at ANOTHER one --
    # the angular gap between the two crossing points IS the flyby's turn.
    nu1 = _nu_at_radius(dep.a_au, route.a0_au, assist.a_au)
    nu2 = _nu_at_radius(dep.a_au, tgt.a_au, assist.a_au)
    leg1 = [nu1 * i / 360 for i in range(361)]  # 0..nu1 on E0
    leg2 = [nu2 + (math.pi - nu2) * i / 360 for i in range(361)]
    fig, ax = plt.subplots(figsize=(8.6, 8.2), constrained_layout=True)
    for orbit, color, label in (
        (dep.a_au, "#9aa7b5", f"{dep.id} ({dep.a_au:.2f} AU)"),
        (assist.a_au, "#c9a227", f"{assist.id} ({assist.a_au:.2f} AU)"),
        (tgt.a_au, "#5a8fd0", f"{tgt.id} ({tgt.a_au:.2f} AU)"),
    ):
        th = full
        ax.plot(
            [orbit * math.cos(t) for t in th],
            [orbit * math.sin(t) for t in th],
            color=color, lw=1.0, ls="--", alpha=0.75, label=label,
        )
    x_e0, y_e0 = _ellipse_points(dep.a_au, route.a0_au, full)
    ax.plot(x_e0, y_e0, color="#bbbbbb", lw=0.9, ls=":",
            label=f"E0 (aphelion {route.a0_au:.2f} AU, full)")
    x_d, y_d = _ellipse_points(dep.a_au, tgt.a_au, full)
    ax.plot(x_d, y_d, color="#c1c8d4", lw=0.9, ls=":",
            label=f"direct Hohmann ellipse (refused, {route.dv_direct_ms/1000:.1f} km/s)")
    x_f1, y_f1 = _ellipse_points(dep.a_au, route.a0_au, leg1)
    x_f2, y_f2 = _ellipse_points(dep.a_au, tgt.a_au, leg2)
    ax.plot(x_f1 + x_f2, y_f1 + y_f2, color="#d05a5a", lw=2.4,
            label=f"flown route (ticket {route.dv_total_ms/1000:.2f} km/s)")
    x_cross = assist.a_au * math.cos(nu1)
    y_cross = assist.a_au * math.sin(nu1)
    x_hand = assist.a_au * math.cos(nu2)
    y_hand = assist.a_au * math.sin(nu2)
    ax.plot([x_cross], [y_cross], marker="o", ms=11, color="#c9a227", mec="k",
            zorder=6, label=f"flyby (+{route.pump_dv_ms/1000:.2f} km/s, "
            f"turn {route.turn_rad*DEG:.0f} deg)")
    ax.plot([x_hand], [y_hand], marker="x", ms=9, color="#d05a5a", mew=2.0,
            zorder=6)
    ax.plot([dep.a_au], [0], marker="^", ms=11, color="#5a8fd0", mec="k",
            zorder=6, label=f"depart {dep.id}")
    ax.plot([-tgt.a_au], [0], marker="s", ms=10, color="#5a8fd0", mec="k",
            zorder=6, label=f"arrive {tgt.id}")
    ax.plot([0], [0], marker="*", ms=20, color="#ffd54a", mec="k",
            zorder=7, label=sid)
    ax.set_aspect("equal")
    ax.set_xlabel("x, AU")
    ax.set_ylabel("y, AU")
    ax.set_title(
        f"VON PHASE 4: gravity-assist route {dep.id} -> {tgt.id}\n"
        f"ticket {route.dv_total_ms/1000:.2f} km/s vs refused direct "
        f"{route.dv_direct_ms/1000:.2f} km/s "
        f"(saving {route.saving_ms/1000:.2f} km/s)",
        fontsize=11,
    )
    ax.legend(loc="upper left", fontsize=8, framealpha=0.92)
    ax.grid(alpha=0.2)
    out = os.path.join(os.path.dirname(__file__), "..", "reports",
                       "phase4_flyby_route.png")
    fig.savefig(out, dpi=120)
    print("\nchart saved: reports/phase4_flyby_route.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
