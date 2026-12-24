"""N43 (night 43): the cryogenic propellant drift -- boil-off and ZBO (V-20).

Direction C-№1 of the canonical route
(docs/TZ-PHYSICAL-ENGINEERING-REALISM.md §14, contract fixed BEFORE this code
at commit ``0224af9``). The audit of night 42 (§11.3) proved the honest gap
literally: the ``cryo`` flag of the B-1 reagent table was read NOWHERE -- an
LH2 tank rode a thirty-thousand-year cruise without losing a kilogram. This
module closes that gap on the DESIGNED paths; the uniform legacy fleet is
storable-propellant and never walks past the early exit (byte-identical under
any gate state, the anchor doctrine).

The model (every constant sourced/banded, canon §14.1-§14.8):

- Tank geometry: the sphere-equivalent of the slot's CAPACITY volume
  (a tank does not shrink as it empties), ``A = (36*pi)**(1/3) * V**(2/3)``.
- Tank environment: the shell's radiative balance against the CMB plus the
  local flux, ``T_env**4 = T_CMB**4 + a_cov*F/(4*e_cov*sigma)`` -- the same
  two-sided balance idiom as ``thermal.array_temp_c`` (one school).
- Heat ingress: the MLI reference flux rescaled by the fourth-power ratio
  (real-system band 0.5-1.0 W/m2 [21], design point 0.75 at 290 K) plus the
  bus parasitic share (pipes/mounts/probes through the insulation, the
  10-30% class of the MLI flux, design point 0.15 W/m2 at 260 K). Deep
  space (T_env < T_sat) nulls the MLI term: the tank passively outruns its
  sky and only the ship's own bus keeps it boiling.
- Boil-off: ``mdot = Q_net / h_vap`` (LH2 445.4 kJ/kg at 20.3 K, LOX 213
  kJ/kg at 90.2 K [24]).
- ZBO: ``COP = 0.23 * T_sat/(T_hot - T_sat)`` (Hill 2007 [22]: the flight
  turbo-Brayton design point -- 61 W/W at 20 K, 23% of Carnot); the onboard
  power intercepts what it can, the rest boils.
- Transit pricing: ONE closed piecewise chord form (canon §14.7/§14.8) --
  the mean flux along the star-to-star line, floors at the endpoint
  planets' orbital radii, the branch switch at the luminosity-scaled
  midpoint. The quote, the menu, the strand predicate and the booking all
  read THIS function (the V-18 doctrine: price == debit == execution).

Purity: closed forms only -- no clocks, no draws, no RNG (I-3/I-5). The
runtime state (the lazy scan book, the ZBO window ledger) lives on Ship /
SimState; this module only computes.
"""

from __future__ import annotations

import math
import os

from vnp_sim.core.si import SIGMA
from vnp_sim.engineering.components import REAGENTS
from vnp_sim.engineering.fleet_design import SOLAR_CONSTANT_W_M2
from vnp_sim.universe.orbits import AU_M
from vnp_sim.universe.sim import LIGHT_YEAR_M

# --- the gate (canon §14.11): default ON -- the honest physics is the      ---
# --- simulator's default state; "0" is the differential escape hatch.      ---
CRYO: bool = os.environ.get("VON_CRYO", "1") != "0"

# --- environment (canon §14.3) -----------------------------------------------
T_CMB_K = 2.7  # cosmic microwave background [Class-A]
ALPHA_COV = 0.20  # beta-cloth cover absorptance [Class-B band]
EPS_COV = 0.90  # beta-cloth cover emittance [Class-B band]

# --- insulation (canon §14.4; sources [21]-[23]) ----------------------------
Q_MLI_W_M2 = 0.75  # real-system MLI band 0.5-1.0 W/m2, design point
T_REF_K = 290.0  # the room/orbital reference of the band above
Q_PAR_W_M2 = 0.15  # bus parasitics: pipes/mounts/probes share
DT_PAR_K = 260.0  # the reference drop of the parasitic band
T_BUS_K = 280.0  # the thermostatted design point of the ship bus

# --- ZBO (canon §14.6; source [22]) ----------------------------------------
T_HOT_K = 300.0  # the cooler's radiator-side temperature
COP_CARNOT_FRAC = 0.23  # Hill 2007: COP = 23% of Carnot (61 W/W at 20 K)

# --- substances (canon §14.1; source [24]; densities: REAGENTS, B-1/V-17) --
LH2_TSAT_K = 20.3  # saturation at the 0.25 MPa ullage band
LH2_HVAP_J_KG = 445400.0
LOX_TSAT_K = 90.2
LOX_HVAP_J_KG = 213000.0

# One light-year in AU, DERIVED from the kernel's own meter pair
# (LIGHT_YEAR_M / AU_M ~ 63 240.9 -- the single source every other distance
# conversion in the universe domain already reads; the textbook 63 241 is
# the band, the pair is the book).
LY_AU = LIGHT_YEAR_M / AU_M

# The cryo reagent view: kind -> (t_sat_k, h_vap_j_kg). Built from the ONE
# catalog table (REAGENTS) -- a substance is cryo iff the catalog says so;
# storable/xenon never appear here.
CRYO_REAGENT: dict[str, tuple[float, float]] = {
    name: (LH2_TSAT_K if name == "LH2" else LOX_TSAT_K,
           LH2_HVAP_J_KG if name == "LH2" else LOX_HVAP_J_KG)
    for name in REAGENTS
    if getattr(REAGENTS[name], "cryo", False)
}


def tank_area_m2(cap_kg: float, density_kg_m3: float) -> float:
    """Sphere-equivalent area of a tank sized by its CAPACITY (canon §14.2).

    The tank does not shrink as it empties -- the heat ingress is a function
    of the shell, not of the stock. A 24 000 kg LH2 slot (rho 71) reads
    V = 338.03 m3 -> A ~ 234.8 m2.
    """
    if cap_kg <= 0.0 or density_kg_m3 <= 0.0:
        return 0.0
    v = cap_kg / density_kg_m3
    return (36.0 * math.pi) ** (1.0 / 3.0) * v ** (2.0 / 3.0)


def tank_env_k(flux_w_m2: float) -> float:
    """The shell's radiative-balance environment temperature (canon §14.3).

    ``T_env**4 = T_CMB**4 + a_cov*F/(4*e_cov*sigma)``: the sphere absorbs on
    its projected disc and radiates from its own whole surface (both
    "sides" are the same skin -- the same balance school as the self-
    radiating arrays of ``thermal.array_temp_c``). At 1 AU (F=1361) a
    beta-clothed shell rides ~191 K; in deep space it sinks to the CMB.
    """
    f = max(0.0, float(flux_w_m2))
    return (T_CMB_K ** 4 + ALPHA_COV * f / (4.0 * EPS_COV * SIGMA)) ** 0.25


def tank_heat_w(
    area_m2: float, t_sat_k: float, flux_w_m2: float, bus_k: float = T_BUS_K
) -> float:
    """The two-term heat ingress of one cryo tank (canon §14.4).

    MLI term: the reference flux rescaled by the fourth-power ratio against
    the shell's environment (clamped at zero -- a tank colder than its sky
    loses nothing through the blanket: in deep space the Sun is gone and
    only the bus term remains). Parasitic term: the ship's own bus
    conducted through the pipes/mounts/probes that pierce the insulation.
    N45 (canon §16.4): ``bus_k`` is the LIVE bus node's temperature when
    the caller prices a real craft (the station scan, the observations,
    the transit quotes -- ``bus_thermal.bus_k_for``); the default is the
    280 K project point (the birth-ladder estimate keeps it -- the
    safe-side bound, canon §14.10; the gate-closed paths read the exact
    pre-slice arithmetic).
    """
    if area_m2 <= 0.0:
        return 0.0
    t_env4 = tank_env_k(flux_w_m2) ** 4
    denom = T_REF_K ** 4 - t_sat_k ** 4
    mli = 0.0
    if denom > 0.0 and t_env4 > t_sat_k ** 4:
        mli = Q_MLI_W_M2 * (t_env4 - t_sat_k ** 4) / denom
    par = Q_PAR_W_M2 * max(0.0, float(bus_k) - t_sat_k) / DT_PAR_K
    return area_m2 * (mli + par)


def surface_tank_heat_w(
    area_m2: float, t_sat_k: float, ambient_k: float, bus_k: float
) -> float:
    """The two-term heat ingress of a tank RIDING A SURFACE (canon §15.3).

    The SAME two-term school as ``tank_heat_w`` -- but the environment is
    given DIRECTLY in kelvin (the surface's own climate book: the sol-curve
    + weather already folded the sky/sun/ground into ``temperature_c``;
    re-deriving the shell's radiative balance here would double-count),
    and the parasitic bus term reads the craft's LIVE thermal node (the
    rover's ``temp_c`` -- the unification canon §14.11 registered: "its
    temp_c physics already exists"), not the ship-side design constant.
    A cold night (ambient below T_sat) nulls the MLI term -- a cold
    environment does not heat; the deep-space MLI clamp, one school.
    """
    if area_m2 <= 0.0:
        return 0.0
    amb4 = max(0.0, float(ambient_k)) ** 4
    denom = T_REF_K ** 4 - t_sat_k ** 4
    mli = 0.0
    if denom > 0.0 and amb4 > t_sat_k ** 4:
        mli = Q_MLI_W_M2 * (amb4 - t_sat_k ** 4) / denom
    par = Q_PAR_W_M2 * max(0.0, float(bus_k) - t_sat_k) / DT_PAR_K
    return area_m2 * (mli + par)


def pool_tank_area_m2(
    core_cap_kg: float,
    drop_n: int,
    drop_cap_kg: float,
    fuel_kg: float,
    density_kg_m3: float,
) -> float:
    """The LIQUID-CARRYING shell area of a single-pool tank book (§15.3).

    The rover's fuel is ONE number across the core tank and its attached
    drop modules; the honest geometry is PER TANK with liquid in it: the
    core tank always (any fuel > 0), plus the drop tanks the pool actually
    overflows into -- ``min(drop_n, ceil((fuel - core_cap)/drop_cap))``
    when the pool exceeds the core (the drops burn first in flight, so the
    mass beyond the core cap rides there). An empty tank never boils (no
    liquid); a half-full tank takes the FULL ingress of its own shell
    (a tank does not shrink as it empties). Two 12 t spheres carry
    2**(1/3) more area than one 24 t sphere -- separate shells honestly.
    """
    fuel = max(0.0, float(fuel_kg))
    if fuel <= 0.0 or density_kg_m3 <= 0.0 or core_cap_kg <= 0.0:
        return 0.0
    area = tank_area_m2(core_cap_kg, density_kg_m3)
    if fuel > core_cap_kg and drop_n > 0 and drop_cap_kg > 0.0:
        over = fuel - core_cap_kg
        drops_live = int(over / drop_cap_kg) + (1 if over % drop_cap_kg else 0)
        drops_live = min(int(drop_n), drops_live)
        if drops_live > 0:
            area += drops_live * tank_area_m2(drop_cap_kg, density_kg_m3)
    return area


def zbo_cop(t_sat_k: float) -> float:
    """The zero-boil-off cooler's COP: 23% of Carnot (canon §14.6, [22])."""
    if t_sat_k >= T_HOT_K:
        return 0.0
    return COP_CARNOT_FRAC * t_sat_k / (T_HOT_K - t_sat_k)


def zbo_watts(heat_w: float, t_sat_k: float) -> float:
    """Electric power a cooler needs to intercept ``heat_w`` at ``t_sat_k``."""
    cop = zbo_cop(t_sat_k)
    if cop <= 0.0:
        return float("inf")
    return max(0.0, float(heat_w)) / cop


def rover_cooler_tick(
    heat_w: float,
    lift_w: float,
    t_sat_k: float,
    energy_kwh: float,
    floor_kwh: float,
    tick_s: float,
) -> tuple[float, float, float, bool]:
    """One fixed-speed ZBO-cooler tick against a surface tank (canon §17.5).

    The ONE source the surface tick and both observation views read (the
    V-18 doctrine: the published rate IS what the tick debits). Returns
    ``(net_heat_w, draw_w, draw_kwh, on)``:

    - No ingress to fight (or no lift booked) -> the machine gains nothing
      and burns nothing: ``(heat_w, 0.0, 0.0, False)``. The same zero
      books the RESERVE refusal: an OFF tick draws NOTHING (the returned
      draw is the actual debit, never the machine's appetite -- the
      rated pair is a static fact the views read from ``zbo_watts``).
    - The draw is the COP school's own ``zbo_watts(lift_w, t_sat_k)`` -- a
      FIXED-SPEED machine: real turbo-Braytons barely modulate, so the
      tick is either a full priced turn or OFF (partial throttling is a
      registered leftover, canon §17.10).
    - The reserve discipline of the bus heaters (§3.7): ON iff the pack
      holds the full draw ABOVE the survival floor -- ``energy_kwh -
      floor_kwh >= draw_kwh``. The floor is untouchable for the cooler
      exactly as it is for the heaters (the night-44 school: phantom
      cooler demand destroying the work cycle is the failure mode this
      predicate forbids).
    - ON: the intercept is ``min(heat_w, lift_w)`` and the tank's net
      ingress ``max(0.0, heat_w - lift_w)`` -- at ``heat <= lift`` the full
      ZBO moment (zero boil) buys one honest tick of rated power.

    Purity: a closed form over its arguments -- no clocks, no RNG, no
    mutation (I-3/I-5). The warm-side bus injection and the energy debit
    are the CALLER's books (the tick knows the craft, the helper does
    not).
    """
    heat = float(heat_w)
    lift = float(lift_w)
    if heat <= 1e-9 or lift <= 0.0:
        return heat, 0.0, 0.0, False
    draw_w = zbo_watts(lift, float(t_sat_k))
    draw_kwh = draw_w * float(tick_s) / 3.6e6
    if float(energy_kwh) - float(floor_kwh) < draw_kwh:
        # The reserve refusal: the machine stays OFF for the whole tick
        # (fixed speed, no partial turns), so NOTHING is drawn -- the
        # returned draw is the ACTUAL booked debit, and an OFF tick books
        # zero. The RATED pair stays a static design fact the callers
        # derive from zbo_watts when they publish it (canon §17.6).
        return heat, 0.0, 0.0, False
    net = heat - lift
    if net < 0.0:
        net = 0.0
    return net, draw_w, draw_kwh, True


def ship_cryo_slots(ship) -> tuple[tuple[int, str, float, float, float, float], ...]:
    """One entry per LIVE cryo slot: (stage_index, kind, cap, stock, T_sat, h_vap).

    The stage index of a second-slot entry is its own stage's index (the
    pair's oxidizer tank belongs to the same stage object).
    """
    structs = getattr(ship, "stage_structs", ())
    if not structs or not getattr(ship, "stage_families", ()):
        return ()
    out: list[tuple[int, str, float, float, float, float]] = []
    for j, st in enumerate(structs):
        primary = (getattr(st, "propellant_kind", "storable") or "storable")
        kind2 = (getattr(st, "propellant_kind_2", "") or "")
        # The pair's second slot is a DIFFERENT substance by construction
        # (the catalog's LOX/LH2 rows, O/F 6:1); a same-kind duplicate is
        # unphysical -- skipped loudly-honestly (no ambiguous debit target).
        if kind2 == primary:
            kind2 = ""
        for kind, cap, stock in (
            (primary, getattr(st, "propellant_cap_kg", 0.0),
             getattr(st, "propellant_kg", 0.0)),
            (kind2, getattr(st, "propellant_cap_2_kg", 0.0),
             getattr(st, "propellant_2_kg", 0.0)),
        ):
            if kind not in CRYO_REAGENT:
                continue
            cap = float(cap or 0.0)
            if cap <= 0.0:
                continue
            t_sat, h_vap = CRYO_REAGENT[kind]
            out.append((j, kind, cap, float(stock or 0.0), t_sat, h_vap))
    return tuple(out)


def ship_drift_state(
    ship, flux_w_m2: float, bus_k: float = T_BUS_K
) -> dict:
    """The passive drift state of the craft at ``flux`` (no ZBO applied).

    Keys: ``rate_kg_s`` (the full passive boil rate), ``zbo_w`` (the power
    the coolers would need to hold every tank), ``lh2_kg``/``lox_kg`` (live
    cryo stocks), ``slots`` (how many live slots). An empty-slot ship reads
    zeros throughout -- the caller's early exit. N45 (canon §16.4):
    ``bus_k`` is the live node's temperature (the default keeps the 280 K
    project point -- the pre-slice paths).
    """
    rate = 0.0
    zbo = 0.0
    lh2 = 0.0
    lox = 0.0
    slots = 0
    for _j, kind, cap, stock, t_sat, h_vap in ship_cryo_slots(ship):
        slots += 1
        if kind == "LH2":
            lh2 += stock
        elif kind == "LOX":
            lox += stock
        if stock <= 0.0:
            continue  # an empty tank has no liquid to boil (canon §14.2)
        dens = REAGENTS[kind].density_kg_m3
        heat = tank_heat_w(tank_area_m2(cap, dens), t_sat, flux_w_m2, bus_k)
        rate += heat / h_vap
        zbo += zbo_watts(heat, t_sat)
    return {"rate_kg_s": rate, "zbo_w": zbo, "lh2_kg": lh2, "lox_kg": lox,
            "slots": slots}


def drift_rate_after_zbo(
    ship, flux_w_m2: float, surplus_w: float, bus_k: float = T_BUS_K
) -> tuple[float, float]:
    """(boil_kg_s, zbo_draw_w) after the onboard power intercepts what it can.

    The surplus feeds the slots in listing order (stage order, primary then
    oxidizer); each cooler takes ``min(its demand, what is left)``; the
    un-intercepted heat boils its own tank's propellant. One-sided in favor
    of thrust is the V-8b doctrine: THIS call sees only the surplus the
    caller hands it (the burns read their supply first). N45 (canon
    §16.4): ``bus_k`` is the live node's temperature (default: the 280 K
    point).
    """
    rates, draw = drift_debits_after_zbo(ship, flux_w_m2, surplus_w, bus_k)
    return (sum(r for _j, _w, _k, r in rates), draw)


def drift_debits_after_zbo(
    ship, flux_w_m2: float, surplus_w: float, bus_k: float = T_BUS_K
) -> tuple[tuple[tuple[int, str, str, float], ...], float]:
    """Per-slot boil rates after ZBO: ((stage, which, kind, kg/s)...) + draw W.

    ``which`` is ``"primary"`` or ``"oxidizer"`` -- the slot's own stock
    field inside the stage object. Empty slots are listed by the ship-level
    listing (``ship_cryo_slots``) but never boil (no liquid to heat).
    N45 (canon §16.4): ``bus_k`` is the live node's temperature (default:
    the 280 K point -- the pre-slice paths).
    """
    structs = getattr(ship, "stage_structs", ())
    out: list[tuple[int, str, str, float]] = []
    draw = 0.0
    left = max(0.0, float(surplus_w))
    for j, kind, cap, stock, t_sat, h_vap in ship_cryo_slots(ship):
        if stock <= 0.0:
            continue
        dens = REAGENTS[kind].density_kg_m3
        heat = tank_heat_w(tank_area_m2(cap, dens), t_sat, flux_w_m2, bus_k)
        demand = zbo_watts(heat, t_sat)
        w_int = min(demand, left)
        left -= w_int
        draw += w_int
        net = heat - w_int * zbo_cop(t_sat)
        if net <= 1e-9:
            # the numeric floor of a full interception: the back-multiplying
            # residue (heat - (heat/COP)*COP ~ 1e-19 W in IEEE) is zero
            # below any resolution this sim books -- a clean zero vent.
            continue
        st = structs[j] if 0 <= j < len(structs) else None
        is_ox = (
            st is not None
            and kind == (getattr(st, "propellant_kind_2", "") or "")
            and kind != (getattr(st, "propellant_kind", "storable") or "storable")
        )
        out.append((j, "oxidizer" if is_ox else "primary", kind, net / h_vap))
    return (tuple(out), draw)


def intra_mean_flux_w_m2(l_star: float, a_dep_au: float, a_tgt_au: float) -> float:
    """The mean stellar flux of an intra-system transfer (canon §14.7).

    The radius along a Hohmann sweep is bounded by the two endpoint orbits
    (its perihelion touches the inner orbit); the linear radius sweep
    r(f) = a_dep + f*(a_tgt - a_dep) is the honest class-B proxy, and its
    mean inverse square is CLOSED: <1/r^2> = 1/(a_dep*a_tgt). At either
    endpoint the value reads the endpoint's own flux -- the transfer never
    dips inside the inner orbit.
    """
    if a_dep_au <= 0.0 or a_tgt_au <= 0.0:
        return 0.0
    return SOLAR_CONSTANT_W_M2 * max(0.0, float(l_star)) / (a_dep_au * a_tgt_au)


def _block_death_book(ship, transit_s: float) -> tuple[list[float], int]:
    """(death times, dying-block count) of the window -- the ONE source both
    the cascade quote and the seam's cascade info read (canon §18.2/§18.4).

    The TIMES collapse duplicates (blocks of one generation die together --
    the segments price ONE breakpoint per time); the COUNT does not (the
    contract's ``deaths_n`` is the number of BLOCKS dying in the window,
    canon §18.4's own wording -- five fresh blocks on a millennia cruise
    read one death time and five dying blocks).
    """
    if transit_s <= 0.0:
        return [], 0
    from vnp_sim.universe.propulsion import (
        REACTOR_FAIL_FRACTION,
        REACTOR_RATED_S,
    )

    ledger = getattr(ship, "reactor_s", None) or ()
    if not ledger:
        return [], 0
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    times = {
        thr - float(s)
        for s in ledger
        if 0.0 < thr - float(s) < float(transit_s)
    }
    count = sum(
        1
        for s in ledger
        if 0.0 < thr - float(s) < float(transit_s)
    )
    return sorted(times), count


def transit_block_deaths(ship, transit_s: float) -> list[float]:
    """The sorted times inside the transit window when a reactor block dies
    (canon §18.2, the ONE source for the quote's segment bounds).

    A block with ``s_i`` accrued seconds dies at ``thr - s_i`` of CONTINUOUS
    cruise operation (the same real seconds the burns and the chain work
    bank -- one clock). Already-dead entries (``s_i >= thr``) contribute
    nothing: they do not operate. Duplicate wear collapses (blocks of one
    generation die together). The window is OPEN: a death AT the departure
    instant was dead at departure, at the arrival instant it never boiled
    a dead-man's tank. Ships without a block ledger read [] -- the legacy
    quote's single pass. Purity: a read-only derivation, no mutation.
    """
    return _block_death_book(ship, transit_s)[0]


def transit_block_death_n(ship, transit_s: float) -> int:
    """The number of BLOCKS dying inside the window (canon §18.4's
    ``deaths_n`` -- the count, not the collapsed death-time set; the twin
    of ``transit_block_deaths`` over the same one book)."""
    return _block_death_book(ship, transit_s)[1]


def transit_debits_at_flux(
    ship,
    transit_s: float,
    mean_flux_w_m2: float,
    reactor_w: float,
    bus_k: float = T_BUS_K,
    dead_bus_k: float | None = None,
) -> tuple[tuple[tuple[int, str, str, float], ...], float]:
    """Per-slot ATOMIC transit debits at a known mean flux (canon §14.8).

    The ZBO interception draws on the REACTOR power only -- the farm is
    dead for the decades that dominate a light-year transit (the station
    scan keeps the full ``chain_power_w`` book, canon §14.6). Returns
    ((stage, which, kind, kg)...) and the window's ZBO draw in W*s.
    N45 (canon §16.4): ``bus_k`` is the transit node's temperature (the
    caller prices it with ``bus_thermal.bus_k_for`` at the SAME mean
    flux -- one book: menu row == strand projection == booking debit).

    N46-II (canon §18.2): the MILLENNIA CASCADE. ``dead_bus_k`` (the same
    node's ``t_natural``) arms it: reactor blocks do not outlive their
    15-year hard-fail inside a multi-decade cruise, so the window is
    SEGMENTED at each block's death time -- the alive segments keep the
    caller's bus and the derived block supply (the factor frozen at the
    segment start, the class-B resolution note in the canon), the dead
    tail rides ``dead_bus_k`` with zero supply and the CHEAPER cold-bus
    parasitic (§16.6). Without ``dead_bus_k`` -- or when nothing dies
    inside the window -- the function is EXACTLY the pre-slice single
    pass (every legacy scene is byte-identical; the deaths source is
    ``transit_block_deaths``, one home).
    """
    if transit_s <= 0.0:
        return ((), 0.0)
    deaths: list[float] = []
    if dead_bus_k is not None:
        deaths = transit_block_deaths(ship, transit_s)
    if not deaths:
        rates, draw_w = drift_debits_after_zbo(
            ship, mean_flux_w_m2, reactor_w, bus_k
        )
        debits = tuple(
            (j, which, kind, rate * transit_s)
            for j, which, kind, rate in rates
        )
        return (debits, draw_w * transit_s)
    # The cascade: segments [0, ..., each death, ..., transit_s]; the
    # per-slot machinery is the EXISTING school, per segment (nothing
    # new is invented -- the segments only re-price the supply and the
    # bus as the blocks die and the heaters with them).
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW
    from vnp_sim.universe.propulsion import (
        REACTOR_FAIL_FRACTION,
        REACTOR_RATED_S,
        reactor_power_factor,
    )

    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    ledger = [float(s) for s in (getattr(ship, "reactor_s", None) or ())]
    bounds = [0.0, *deaths, float(transit_s)]
    kg: dict[tuple[int, str, str], float] = {}
    zbo_w_s = 0.0
    for k in range(len(bounds) - 1):
        t0 = bounds[k]
        dt = bounds[k + 1] - t0
        if dt <= 0.0:
            continue
        alive = [s + t0 for s in ledger if s + t0 < thr]
        if alive:
            supply = sum(
                REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(x)
                for x in alive
            )
            seg_bus = bus_k
        else:
            supply = 0.0
            seg_bus = dead_bus_k
        seg_rates, seg_draw = drift_debits_after_zbo(
            ship, mean_flux_w_m2, supply, seg_bus
        )
        for j, which, kind, rate in seg_rates:
            key = (j, which, kind)
            kg[key] = kg.get(key, 0.0) + rate * dt
        zbo_w_s += seg_draw * dt
    debits = tuple(
        (key[0], key[1], key[2], m) for key, m in kg.items()
    )
    return (debits, zbo_w_s)


def design_transit_drift_kg(cap_kg: float, kind: str, transit_s: float) -> float:
    """The BIRTH-LADDER estimate: one DESIGN tank's deep-cruise floor.

    The design channel (my_bot's engine ladder) has no star luminosities
    and no future-power knowledge for the child it is sizing; the honest
    bound it CAN see is the deep-space parasitic floor with NO ZBO -- the
    drift every LH2 design must budget before any reactor exists to save
    it (canon §14.10). A design that later books reactor blocks prices
    cheaper at the real gates -- the estimate errs on the safe side, the
    margin discipline.
    """
    if kind not in CRYO_REAGENT or cap_kg <= 0.0 or transit_s <= 0.0:
        return 0.0
    t_sat, h_vap = CRYO_REAGENT[kind]
    dens = REAGENTS[kind].density_kg_m3
    heat = tank_heat_w(tank_area_m2(cap_kg, dens), t_sat, 0.0)
    return heat / h_vap * transit_s


def stage_drift_kg_day(
    stage, flux_w_m2: float, bus_k: float = T_BUS_K
) -> float:
    """One stage's OWN passive boil rate (kg/day) at ``flux`` -- the per-stage
    telemetry line (canon §14.9). Empty slots do not boil (no liquid); a
    storable-only stage reads exactly 0.0 (the line's early exit -- the
    observation publishes nothing for it rather than a zero). N45 (canon
    §16.4): ``bus_k`` is the live node's temperature of the CRAFT the stage
    rides (the bus is one node; the default keeps the 280 K point)."""
    rate = 0.0
    primary = (getattr(stage, "propellant_kind", "storable") or "storable")
    kind2 = (getattr(stage, "propellant_kind_2", "") or "")
    if kind2 == primary:
        kind2 = ""
    for kind, cap, stock in (
        (primary, getattr(stage, "propellant_cap_kg", 0.0),
         getattr(stage, "propellant_kg", 0.0)),
        (kind2, getattr(stage, "propellant_cap_2_kg", 0.0),
         getattr(stage, "propellant_2_kg", 0.0)),
    ):
        if kind not in CRYO_REAGENT:
            continue
        cap = float(cap or 0.0)
        if cap <= 0.0 or float(stock or 0.0) <= 0.0:
            continue
        t_sat, h_vap = CRYO_REAGENT[kind]
        heat = tank_heat_w(
            tank_area_m2(cap, REAGENTS[kind].density_kg_m3), t_sat,
            flux_w_m2, bus_k,
        )
        rate += heat / h_vap
    return rate * 86400.0


def route_mean_flux_w_m2(l_dep: float, l_tgt: float, d_au: float,
                         a_dep_au: float, a_tgt_au: float) -> float:
    """The mean stellar flux along the star-to-star chord (canon §14.7).

    ``F(f) = max(L_dep*S/(f*d)^2, L_tgt*S/((1-f)*d)^2)`` with floors
    ``f*d >= a_dep`` and ``(1-f)*d >= a_tgt`` (the craft starts and ends at
    a planet's orbit, not at the stellar core). The mean is the CLOSED
    PIECEWISE INTEGRAL over [f_lo, f_hi]: each ``K/(f*d)^2`` branch
    integrates to ``K/d^2 * (1/f_a - 1/f_b)``; the branches switch at
    ``f_sw = sqrt(L_dep)/(sqrt(L_dep)+sqrt(L_tgt))`` clamped into the
    floor window. Degenerate window (f_hi <= f_lo -- the chord is inside
    the endpoint orbits): the closer-star endpoint flux (the max of the
    two endpoint floors).
    """
    d = max(0.0, float(d_au))
    l_dep = max(0.0, float(l_dep))
    l_tgt = max(0.0, float(l_tgt))
    a_dep = max(0.0, float(a_dep_au))
    a_tgt = max(0.0, float(a_tgt_au))
    if d <= 0.0:
        return SOLAR_CONSTANT_W_M2 * max(l_dep, l_tgt)
    f_lo = min(1.0, a_dep / d)
    f_hi = max(0.0, 1.0 - a_tgt / d)
    if f_hi <= f_lo:
        # Both endpoints inside their orbital floors: the local endpoint
        # flux dominates the whole ride -- the honest bounded answer.
        f_dep = SOLAR_CONSTANT_W_M2 * l_dep / max(a_dep, 1e-9) ** 2 if a_dep > 0.0 else 0.0
        f_tgt = SOLAR_CONSTANT_W_M2 * l_tgt / max(a_tgt, 1e-9) ** 2 if a_tgt > 0.0 else 0.0
        return max(f_dep, f_tgt, 0.0)
    k_dep = l_dep * SOLAR_CONSTANT_W_M2
    k_tgt = l_tgt * SOLAR_CONSTANT_W_M2
    denom = math.sqrt(l_dep) + math.sqrt(l_tgt)
    f_sw = (math.sqrt(l_dep) / denom) if denom > 0.0 else 0.5
    f_sw = min(max(f_sw, f_lo), f_hi)
    total = 0.0
    if f_sw > f_lo:
        # departure branch is the max on [f_lo, f_sw]
        total += k_dep / (d * d) * (1.0 / f_lo - 1.0 / f_sw)
    if f_hi > f_sw:
        # target branch is the max on [f_sw, f_hi]
        total += k_tgt / (d * d) * (1.0 / (1.0 - f_hi) - 1.0 / (1.0 - f_sw))
    return total / (f_hi - f_lo)


def transit_drift_kg(ship, transit_s: float, l_dep: float, l_tgt: float,
                     d_au: float, a_dep_au: float, a_tgt_au: float,
                     reactor_w: float, bus_k: float = T_BUS_K,
                     ) -> tuple[float, float]:
    """The ATOMIC transit drift quote (canon §14.8): price == debit.

    The mean chord flux feeds every live cryo slot; the ZBO interception
    draws on the REACTOR power only (the farm is dead in deep cruise -- the
    decades' mean flux a light-year out is a rounding error of the panels'
    reference, and the designed ZBO-capable stacks are reactor ships; the
    station scan keeps the full ``chain_power_w`` book, canon §14.6).
    Returns ``(drift_kg, zbo_draw_w_s)`` over the whole transit; a ship
    without cryo slots reads exactly ``(0.0, 0.0)``.
    """
    if transit_s <= 0.0:
        return (0.0, 0.0)
    slots = ship_cryo_slots(ship)
    if not slots:
        return (0.0, 0.0)
    flux = route_mean_flux_w_m2(l_dep, l_tgt, d_au, a_dep_au, a_tgt_au)
    boil_s, draw_w = drift_rate_after_zbo(ship, flux, reactor_w, bus_k)
    return (boil_s * transit_s, draw_w * transit_s)


__all__ = [
    "ALPHA_COV",
    "COP_CARNOT_FRAC",
    "CRYO",
    "CRYO_REAGENT",
    "DT_PAR_K",
    "EPS_COV",
    "LH2_HVAP_J_KG",
    "LH2_TSAT_K",
    "LOX_HVAP_J_KG",
    "LOX_TSAT_K",
    "LY_AU",
    "Q_MLI_W_M2",
    "Q_PAR_W_M2",
    "T_BUS_K",
    "T_CMB_K",
    "T_HOT_K",
    "T_REF_K",
    "design_transit_drift_kg",
    "drift_debits_after_zbo",
    "drift_rate_after_zbo",
    "intra_mean_flux_w_m2",
    "pool_tank_area_m2",
    "route_mean_flux_w_m2",
    "rover_cooler_tick",
    "ship_cryo_slots",
    "ship_drift_state",
    "surface_tank_heat_w",
    "tank_area_m2",
    "tank_env_k",
    "tank_heat_w",
    "transit_block_death_n",
    "transit_block_deaths",
    "transit_debits_at_flux",
    "transit_drift_kg",
    "zbo_cop",
    "zbo_watts",
]
