"""Demo bot: a deliberately primitive pilot (to be REPLACED by external bots).

Kept minimal on purpose — it exists so the system demonstrably works (probes
fly Hohmann transfers with launch windows, land on real landing burns, mine,
refuel via ISRU, and build copies) while the real primitive bots are written
by an external agent against docs/BOT_AGENT_BRIEF.md. This file is also the
reference implementation of the Bot contract.

v3.1 economics (the agent brief has the same tables):
- Hohmann hops: dv = dv1+dv2 between circular orbits; fuel = m*(e^(dv/ue)-1).
- Landing costs LOSS_LANDING x v_orbit; ascent costs LOSS_ASCENT x v_orbit.
- The bot estimates every cost from INTEL ALONE (star mass, a_au, radius_km)
  — the sim still re-validates and refuses (last_result) if it is wrong.

Strategy (deterministic, no rng): land -> mine until the depot covers the
ascent + a refuel margin -> recall -> build a copy when possible -> hop to the
nearest planet whose total trip cost fits the tank.
"""

from __future__ import annotations

import math
from typing import Any, ClassVar

DEPOT_TARGET_KG = 300_000.0  # one ascent + ISRU margin on an Earth-class body
BUILD_LOSS = 1.25  # published world rule: child = component sum x production loss
FLEET_LIMIT = 1000  # owner directive 2026-12-10: resource-bound ceiling, not policy
DEFAULT_DRY_KG = 120_000.0  # published world rule: the >=100 t probe class
HOLD_CAP_KG = 200_000.0

# Physics constants mirrored from the brief (bots may hardcode these: they
# are part of the published world rules, not secrets).
G_MS2 = 6.674e-11
SOLAR_MASS_KG = 1.989e30
AU_M = 1.495978707e11
PLANET_DENSITY_KG_M3 = 5500.0
ORBIT_ALT_M = 500_000.0
UE_MS = 40_000.0  # fallback exhaust velocity (the genome's value rules)
# Gravity-loss multipliers (REALISM 2026-12-12, the published class-B
# calibration of the world: landing K ~ 0.25 -> dv ~ 1.14-1.3x v_orb for
# T >= 1 stacks; ascent K ~ 0.2 -> ~1.3x). The pilot estimates CONSERVATIVELY
# above the sim's fixed-point tickets so a proposed action never silently
# strand the craft on a refusal.
LOSS_LANDING = 1.25
LOSS_ASCENT = 1.3

# Published fabrication tables (engineering/production.py FAB_SPECS): the
# metals mix per part + the packaged-electronics share. The bot estimates
# from these; the sim re-validates against the same tables.
MIX_FRACTIONS = {
    "drive_module": {
        "Ti-6Al-4V": 0.45, "SiC-ceramic": 0.20,
        "Al-6061-T6": 0.30, "Steel-304": 0.05,
    },
    "panel_set": {
        "Si-monocrystal": 0.385, "Al-6061-T6": 0.175,
        "Glass-borosilicate": 0.105, "Copper-C110": 0.035,
    },
    "seal_kit": {
        "Al-6061-T6": 0.55, "Glass-borosilicate": 0.25, "Steel-304": 0.20,
    },
    "electronics": {
        "Si-monocrystal": 0.35, "Copper-C110": 0.30,
        "Al-6061-T6": 0.20, "Glass-borosilicate": 0.15,
    },
    "smelter_rig": {
        "Steel-304": 0.54, "SiC-ceramic": 0.225,
        "Copper-C110": 0.09, "Al-6061-T6": 0.045,
    },
}
ELEC_FRACTION = {"panel_set": 0.30, "smelter_rig": 0.10}


def _fuel_for(dry_kg: float, dv_ms: float, stages: int = 1,
              ue_ms: float = UE_MS) -> float:
    """Tsiolkovsky fuel for the ship AS DESIGNED (published world rule).

    stages == 1 is the textbook equation; a staged stack sheds spent modules
    (each stage burns fuel/n and drops dry/n of structure), so the same ticket
    costs LESS propellant. The demo pilot plans with its own blueprint's stage
    count -- the sim re-validates and charges the same formula.
    REALISM 2026-12-12: the exhaust velocity comes from the pilot's ACTUAL
    genome (the honest NTP fleet flies ue 8.72 km/s, not the pulse 40).
    """
    if stages <= 1:
        return dry_kg * (math.expm1(dv_ms / ue_ms))
    # The SEQUENTIAL staged model the sim flies (PHYS stage 4): a stage
    # burns its propellant share on the CURRENT stack, and only then sheds
    # its structure -- jettison never enters the rocket equation.
    n = float(stages)
    lo, hi = 0.0, max(1.0, dry_kg) * 10.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        per_fuel = mid / n
        per_struct = dry_kg / n
        mass = dry_kg + mid
        total = 0.0
        for _j in range(stages - 1):
            total += ue_ms * math.log(mass / (mass - per_fuel))
            mass -= per_fuel + per_struct
        total += ue_ms * math.log(mass / (mass - per_fuel))
        if total < dv_ms:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _v_orbit_ms(radius_km: float) -> float:
    r_m = radius_km * 1000.0
    m = (4.0 / 3.0) * math.pi * r_m**3 * PLANET_DENSITY_KG_M3
    return math.sqrt(G_MS2 * m / (r_m + ORBIT_ALT_M))


def _surface_g_ms2(radius_km: float) -> float:
    """Surface gravity from the intel density model (same as _v_orbit_ms)."""
    r_m = radius_km * 1000.0
    m = (4.0 / 3.0) * math.pi * r_m**3 * PLANET_DENSITY_KG_M3
    return G_MS2 * m / (r_m * r_m)


def _hohmann_dv(a1: float, a2: float, mu: float) -> float:
    r1 = a1 * AU_M
    r2 = a2 * AU_M
    v1 = math.sqrt(mu / r1)
    v2 = math.sqrt(mu / r2)
    dv1 = v1 * abs(1.0 - math.sqrt(2.0 * r2 / (r1 + r2)))
    dv2 = v2 * abs(1.0 - math.sqrt(2.0 * r1 / (r1 + r2)))
    return dv1 + dv2


class Bot:
    """Reference pilot implementing the Bot contract (see the agent brief).

    v4: receives the ship's genome in `__init__` and the full target menu in
    each `decide()` call. The agent may inspect genome traits (boldness, drive)
    to steer decisions. An external agent can also call the sim's apply_design
    to reconfigure the child's blueprint before build.
    """

    def __init__(
        self,
        ship_id: str,
        intel: dict,
        rng: Any,
        genome: dict | None = None,
    ) -> None:
        self.ship_id = ship_id
        self.rng = rng
        self.planets: list[dict] = intel["planets"]
        self.star_mass: dict[str, float] = {
            s["id"]: float(s["mass_solar"]) for s in intel["stars"]
        }
        self.harvested: set[str] = set()
        self.genome = genome or {}  # may be absent on pre-EVO bots
        # The pilot plans with the blueprint it actually flies (stages matter:
        # a staged stack flies cheaper than the textbook single stage). The
        # constructor receives a Genome object (or a dict snapshot, or None).
        self.stages = 1
        stg = getattr(self.genome, "stages", None)
        if stg is None and isinstance(self.genome, dict):
            try:
                stg = self.genome.get("stages", 1)
            except AttributeError:
                stg = 1
        try:
            self.stages = max(1, int(stg or 1))
        except (TypeError, ValueError):
            self.stages = 1
        # REALISM 2026-12-12: the exhaust velocity of the blueprint the pilot
        # actually flies (the honest fleet defaults to nuclear-thermal,
        # ue 8.72 km/s) -- the pulse constant above stays only as the fallback.
        ue = getattr(self.genome, "ue_kms", None)
        if ue is None and isinstance(self.genome, dict):
            ue = self.genome.get("exhaust_velocity_kms")
        try:
            self.ue_ms = float(ue) * 1000.0 if ue else UE_MS
        except (TypeError, ValueError):
            self.ue_ms = UE_MS

    # -- cost model (from intel alone; the sim re-validates) ----------------
    def hop_fuel(self, p_from: dict, p_to: dict, dry_kg: float) -> float:
        if p_from["star_id"] == p_to["star_id"]:
            mu = G_MS2 * self.star_mass[p_from["star_id"]] * SOLAR_MASS_KG
            dv = _hohmann_dv(float(p_from["a_au"]), float(p_to["a_au"]), mu)
        else:
            dv = 2.0 * (30_000.0 if p_from["star_id"] != p_to["star_id"] else 8_000.0)
        return _fuel_for(dry_kg, dv, self.stages, self.ue_ms)

    def landing_fuel(self, planet: dict, dry_kg: float) -> float:
        dv = LOSS_LANDING * _v_orbit_ms(float(planet["radius_km"]))
        return _fuel_for(dry_kg, dv, self.stages, self.ue_ms)

    def ascent_fuel(self, planet: dict, dry_kg: float) -> float:
        dv = LOSS_ASCENT * _v_orbit_ms(float(planet["radius_km"]))
        return _fuel_for(dry_kg, dv, self.stages, self.ue_ms)

    # REALISM 2026-12-12: the honest liftable-hold rule. With the real NTP
    # cluster (2.22 MN per module, ue 8.72 km/s) a full 200 t hold does not
    # climb off heavy worlds (g > ~7 m/s2) -- the fixed-point ascent ticket
    # honestly refuses (too_heavy_to_lift). The published fill rule of the
    # world (ASCENT_TWR_FILL_MIN = 1.15) bounds the liftable stack mass, and
    # the hold and the ascent fuel SHARE that budget: hold + fuel(asc) must
    # fit under the liftable ceiling.
    ASCENT_TWR_FILL_MIN = 1.15  # published world rule (propulsion.py)

    def liftable_hold_kg(self, planet: dict, dry_base_kg: float,
                         thrust_n: float, hold_cap_kg: float) -> float:
        g = _surface_g_ms2(float(planet["radius_km"]))
        if g <= 0.0 or thrust_n <= 0.0:
            return hold_cap_kg
        liftable_mass = thrust_n / (self.ASCENT_TWR_FILL_MIN * g)
        # the ascent burn itself scales with the stack (dry + hold), so the
        # hold and the fuel split the ceiling: hold*(1+k) = ceil - dry*(1+k)
        k_asc = self.ascent_fuel(planet, dry_base_kg) / max(1.0, dry_base_kg)
        return max(0.0, min(
            hold_cap_kg,
            (liftable_mass - dry_base_kg * (1.0 + k_asc)) / (1.0 + k_asc),
        ))

    def _find_planet(self, planet_id: str) -> dict | None:
        for p in self.planets:
            if p["id"] == planet_id:
                return p
        return None

    # -- PHASE 7 deeper: the industrial policy (owner-gated PROD_CHAIN) ------
    # Deterministic, telemetry-driven, and DEFENSIVE: the chain works only
    # while the plant's wear stays below CHAIN_WEAR_GUARD (the reproduction
    # floor needs a healthy plant). The bot mirrors the PUBLISHED world rules
    # (the QC waste slope and the fabrication tables are class-B facts of the
    # engineering library, same as the rocket-equation constants above); the
    # sim still re-validates and refuses every wrong estimate.
    CHAIN_WEAR_GUARD = 0.55
    QC_WASTE_SLOPE = 0.35  # quality.py: full wear -> +35% swarf
    SHIP_DRY_REF_KG = 120_000.0
    SPARE_TARGETS = (
        "seal_kit", "electronics", "panel_set", "drive_module", "smelter_rig",
    )
    # Spare stockpile targets in UNITS of the kind (QA night 2026-12-16,
    # finding 1: the old `1.0 kg` literal was unit-confused -- one kg of a
    # 5-tonne seal kit is "one print ever", so the fleet's proven-practice
    # ledger stalled at 3 fabricates and the DISCOVERABLE processes
    # (recycling/electronics/rovers) were unreachable in any live run: the
    # gates need PROC_CHAIN_MIN = 8 successful prints, the deficit loop
    # never demanded more. Honest inventory: one unit in service, the
    # spares on the shelf -- the practice accrues as a SIDE EFFECT of real
    # stockpiling, the same deficit-driven plan. No physics touched: the
    # sim re-validates every print; the wear guard still bounds the bench.
    # While the electronics line is closed the reachable kinds are the
    # MECHANICAL ones (seal_kit, drive_module): 3 ships x (2 kits + 1
    # module) = 9 >= 8 -- the gates open through practice, the discovery
    # loop the reference fleet must demonstrate (chain_e2e's own purpose).
    SPARE_UNITS: ClassVar[dict[str, int]] = {
        "seal_kit": 2,
        # The packaged electronics stock also FEEDS the elec shares of the
        # other kinds (the sim consumes it as a fabricated good): panel_set
        # needs 0.30 x 300xscale = 90xscale kg, smelter_rig 0.10 x
        # 4000xscale = 400xscale kg. One unit (40xscale) could never feed
        # the rig -- the reference menu was unprintable even with the line
        # open; 10 units = 400xscale covers the largest share exactly.
        "electronics": 10,
        "panel_set": 1,
        "drive_module": 1,
        "smelter_rig": 1,
    }
    FEED_CAP_KG = 25_000.0  # banked refined feedstock before smelting starts

    def _part_mass_kg(self, obs: dict, kind: str) -> float:
        """Published design facts -> mass of ONE fabricated unit (class-B)."""
        ship = obs["ship"]
        g = obs.get("genome", {})
        scale = max(0.1, float(g.get("dry_kg", DEFAULT_DRY_KG)) / self.SHIP_DRY_REF_KG)
        if kind == "drive_module":
            modules = obs.get("design_limits", {}).get("engine_module_kg", {})
            return float(modules.get(ship.get("engine", ""), 18_000.0))
        if kind == "panel_set":
            return 300.0 * scale
        if kind == "seal_kit":
            tank_per_prop = float(
                obs.get("design_limits", {}).get("cluster_ref", {})
                .get("tank_kg_per_prop_kg", 0.075)
            )
            return tank_per_prop * float(ship["fuel_cap_kg"]) * 0.10
        if kind == "electronics":
            return 40.0 * scale
        if kind == "smelter_rig":
            return 4_000.0 * scale
        return 0.0

    def _can_fab(self, obs: dict, chain: dict, kind: str) -> bool:
        """True when the CURRENT materials stock covers the plant's mix."""
        mass = self._part_mass_kg(obs, kind)
        if mass <= 0.0:
            return False
        waste_mult = 1.0 + self.QC_WASTE_SLOPE * float(chain.get("plant_wear", 0.0))
        materials = chain.get("materials_kg", {})
        for mat, frac in MIX_FRACTIONS[kind].items():
            if frac * mass * waste_mult > materials.get(mat, 0.0) + 1e-6:
                return False
        elec = ELEC_FRACTION.get(kind, 0.0) * mass
        if elec > 1e-6 and elec > chain.get("spares_kg", {}).get("electronics", 0.0) + 1e-6:
            return False
        return True

    def _chain_step(self, obs: dict, chain: dict) -> dict | None:
        """One industrial action, or None (the plant rests, mining continues).

        The plan is deficit-driven: the first spare kind short of its target
        names the goal; the plant either prints it (materials suffice) or
        smelts its SCARCEST input; the feedstock bank refills between passes.
        """
        ship = obs["ship"]
        if float(chain.get("plant_wear", 0.0)) > self.CHAIN_WEAR_GUARD:
            return None
        spares = chain.get("spares_kg", {})
        materials = chain.get("materials_kg", {})
        # 1) Repairs outrank stockpiling (a bad seal grows the leak price of
        #    every burn; a dying array slows the plant itself).
        if ship.get("tank_leak_pct", 0.0) > 0.0 and spares.get("seal_kit", 0.0) > 0.0:
            return {"type": "reseal_tank"}
        if float(chain.get("panel_health", 1.0)) < 0.7 and spares.get("panel_set", 0.0) > 0.0:
            return {"type": "repair_panels"}
        # 2) The first spare kind short of its target drives the plan. A kind
        #    whose production process is not yet proven (the PUBLISHED fleet
        #    facts -- obs["chain"]["processes_proven"], the same gate the sim
        #    enforces) is skipped this period: the wafer line itself
        #    ("electronics") refuses process_not_proven, and every kind with
        #    an electronics share cannot print either (its required stock
        #    cannot exist while the line is closed). Skipping lets the
        #    MECHANICAL kinds print, accrue proven fabricate practice and
        #    OPEN the line honestly (PHASE 10-3 item 3, variant A: the agent
        #    finds the new combination of the operations it proved).
        #    Without the skip the plan would hammer the closed line's refusal
        #    forever and never reach the mechanical prints.
        processes = chain.get("processes_proven", {})
        electronics_open = bool(processes.get("electronics", False))
        kind = None
        for k in self.SPARE_TARGETS:
            if k == "electronics":
                if not electronics_open:
                    continue
            elif ELEC_FRACTION.get(k, 0.0) > 1e-9 and not electronics_open:
                continue
            target_kg = self._part_mass_kg(obs, k) * float(
                self.SPARE_UNITS.get(k, 1)
            )
            if spares.get(k, 0.0) + 1e-6 < target_kg:
                kind = k
                break
        ore = float(chain.get("ore_kg", 0.0))
        feed = float(chain.get("feedstock_kg", 0.0))
        if kind is not None and self._can_fab(obs, chain, kind):
            return {"type": "fabricate_part", "kind": kind}
        # 3) Bank refined feedstock (the extraction passes eat it): the depot
        #    surplus ABOVE the recall margin is fair game, the survival gate
        #    (DEPOT_TARGET_KG) stays.
        if feed < self.FEED_CAP_KG:
            if ore > 1_000.0:
                return {"type": "refine_ore"}
            depot = float(ship.get("depot_kg", 0.0))
            surplus = depot - DEPOT_TARGET_KG
            if surplus > 20_000.0:
                return {"type": "load_depot", "kg": min(surplus, 50_000.0)}
        # 4) Smelt the scarcest input of the pending kind (titanium gates the
        #    drive module, copper the electronics -- the deficits choose, not
        #    a fixed menu). The tailings return to the feedstock, so the feed
        #    oscillates around the cap while the line runs.
        if kind is not None and feed > 1_000.0:
            mass = self._part_mass_kg(obs, kind)
            if mass > 0.0:
                wm = 1.0 + self.QC_WASTE_SLOPE * float(chain.get("plant_wear", 0.0))
                best_mat, best_gap = None, 1e-9
                for mat, frac in MIX_FRACTIONS[kind].items():
                    gap = frac * mass * wm - materials.get(mat, 0.0)
                    if gap > best_gap:
                        best_mat, best_gap = mat, gap
                elec = ELEC_FRACTION.get(kind, 0.0) * mass
                if elec > spares.get("electronics", 0.0):
                    # The packaged-electronics lot is the binding input:
                    # its own mix (Si/Cu/Al/Glass) competes for the furnace.
                    elec_mass = self._part_mass_kg(obs, "electronics")
                    for mat, frac in MIX_FRACTIONS["electronics"].items():
                        gap = frac * elec_mass - materials.get(mat, 0.0)
                        if gap > best_gap:
                            best_mat, best_gap = mat, gap
                if best_mat is not None:
                    return {"type": "smelt_materials", "material": best_mat}
        return None

    # -- the decision --------------------------------------------------------
    def decide(self, obs: dict) -> dict | None:
        ship = obs["ship"]
        state = ship["state"]
        here = self._find_planet(ship["planet_id"])
        # The design the pilot flies NOW (the observed blueprint, not a guess):
        # dry mass + stage count come from the genome the sim reports.
        g = obs.get("genome", {})
        try:
            self.stages = max(1, int(g.get("stages", self.stages)))
        except (TypeError, ValueError):
            pass
        try:
            self.ue_ms = float(g.get("exhaust_velocity_kms", self.ue_ms / 1000.0)) * 1000.0
        except (TypeError, ValueError):
            pass
        dry = float(g.get("dry_kg", DEFAULT_DRY_KG)) + ship["hold_kg"]
        land_here = self.landing_fuel(here, dry) if here else 1e9
        # REALISM 2026-12-12: the honest cluster thrust of the blueprint the
        # pilot flies. The observation's thrust_kn is ALREADY the cluster
        # total (Genome.thrust_kn = family x engines) -- no extra multiply.
        try:
            self.thrust_n = float(g.get("thrust_kn", 0.0)) * 1000.0
        except (TypeError, ValueError):
            self.thrust_n = 0.0

        # PHASE 7 deeper (engineering/production.py, owner-gated PROD_CHAIN):
        # the industrial loop. One chain action per decision, ONLY when the
        # plant is not needed for survival: landed (the plant is idle while
        # the rover digs) and the plant's lot quality is still safely above
        # the reproduction floor. Priority: repairs first (a leaking tank or
        # a dying array outranks stockpiling), then keep one spare of each
        # kind, then a rig (throughput), and only then feedstock banking.
        chain = obs.get("chain")
        if chain is not None and state == "LANDED":
            # A big print occupies the line for many decision cycles: while
            # the plant reports plant_busy the honest pilot lets it work
            # (the mining loop below continues untouched).
            if obs.get("last_result") == "plant_busy":
                return None
            step = self._chain_step(obs, chain)
            if step is not None:
                return step

        if state == "LANDED":
            # Mine until the depot can BOTH refill the hold AND FILL THE TANK
            # (2026-12-04): tonnage-scale hops cost hundreds of tonnes, so an
            # "ascent-only" surplus is a fuel-poverty loop -- the probe would
            # orbit, build a child, give away 40% of its tank and land again,
            # forever. The depot target is hold + full tank + landing margin.
            # REALISM: the HOLD LOAD at recall is the LIFTABLE share (the
            # honest NTP cluster cannot climb a full 200 t bay off heavy
            # worlds -- the sim's fill rule T = 1.15 bounds the stack), so the
            # pilot recalls with a planned hold_kg instead of stranding.
            dry_base = float(g.get("dry_kg", DEFAULT_DRY_KG))
            want_hold = self.liftable_hold_kg(
                here, dry_base, self.thrust_n, ship["hold_cap_kg"]
            ) if here else ship["hold_cap_kg"]
            fuel_target = self.ascent_fuel(here, dry_base + want_hold) if here else 0.0
            need = want_hold + fuel_target + land_here
            if ship["depot_kg"] >= max(DEPOT_TARGET_KG, need):
                return {"type": "recall", "hold_kg": want_hold}
            return None  # the rover keeps working

        if state != "ORBITING":
            return None  # in transit: nothing to decide

        # A refusal told us the tanks are too dry for the last move: land and
        # mine propellant (ISRU) if the landing burn is still affordable.
        if obs.get("last_result") == "not_enough_fuel":
            if ship["rover_available"] and ship["fuel_kg"] >= land_here:
                return {"type": "deploy"}
            return None  # stranded in orbit: no fuel even to land (a real end)

        # PHASE 7 slice (engineering/quality.py, owner-gated PLANT_QC): the
        # maintenance loop. A build refused with reliability_low means the
        # plant's lot quality no longer clears the R floor -- the honest
        # pilot OVERHAULS the plant (feedstock from the hold) before it
        # retries anything else (a broken plant blocks reproduction, so
        # this outranks even the harvest claim). Gate closed: never fires.
        from vnp_sim.engineering.quality import PLANT_QC

        last = obs.get("last_result") or ""
        if PLANT_QC and "reliability_low" in last:
            return {"type": "overhaul_plant"}

        # REALISM 2026-12-12: the honest NTP ascent of a loaded stack drains
        # the tank -- before stranding in orbit, the pilot refines hold ore
        # into propellant (the bus ISRU plant, published world rule).
        if ship["hold_kg"] > 0.0 and ship["fuel_kg"] < land_here:
            return {"type": "refine", "kg": min(
                ship["hold_kg"],
                max(0.0, land_here - ship["fuel_kg"]) * 1.1 + 1000.0,
            )}

        # B-7 (TZ-CORE-1-VARIANT-B §11 п.13, cycle 9): the cross_feed
        # top-up. ONE pump per decision tick when the design carries the
        # manifold, the BUS tank has room and a LOWER attached stage still
        # holds the bus's own substance (the bottom feeds up: the bus
        # coverage grows and the hop menus grow with it, honestly -- the
        # transfer pays the bus window and 2% vents). Ships without the
        # hardware publish no key and never enter this branch (byte-
        # identical legacy decisions; the anchors' uniform fleets).
        if bool(ship.get("cross_feed")) and ship.get("stage_books"):
            books = ship["stage_books"]
            if len(books) >= 2:
                bus = books[-1]  # the last stage IS the bus (it never carries)
                donor = next(
                    (
                        (j, b)
                        for j, b in enumerate(books[:-1])
                        if b.get("propellant_kind") == bus.get("propellant_kind")
                        and float(b.get("propellant_kg", 0.0)) > 1e-9
                    ),
                    None,
                )
                room = float(bus.get("propellant_cap_kg", 0.0)) - float(
                    bus.get("propellant_kg", 0.0)
                )
                if donor is not None and room > 1e-9:
                    return {
                        "type": "pump_stage",
                        "from_stage": donor[0],
                        "to_stage": len(books) - 1,
                    }

        # Claim an unharvested planet first (resources before travel).
        planet_id = ship["planet_id"]
        if planet_id not in self.harvested and ship["rover_available"]:
            if ship["fuel_kg"] >= land_here:
                self.harvested.add(planet_id)
                return {"type": "deploy"}
            return None  # cannot afford the landing burn: do not strand

        # Nearest hop we can actually reach (keeping the landing burn there).
        best = None
        for target in sorted(
            self.planets, key=lambda p: (abs(p["a_au"] - float(here["a_au"])), p["id"])
        ):
            if target["id"] == planet_id:
                continue
            hop = self.hop_fuel(here, target, dry)
            land = self.landing_fuel(target, dry)
            if ship["fuel_kg"] >= hop + land:
                best = (target, hop + land)
                break

        # Build a copy only if we can still afford the next hop AFTER giving
        # the child its 40% fuel endowment (never strand yourself to breed).
        # The price is the OBSERVED genome's component sum x loss (the sim
        # re-derives it from the child's actual blueprint and refuses if the
        # hold is short).
        build_cost = float(obs.get("genome", {}).get("build_cost_kg", DEFAULT_DRY_KG * BUILD_LOSS))
        can_build = (
            ship["hold_kg"] >= build_cost
            and obs.get("ships_total", 0) < FLEET_LIMIT
        )
        if best is not None and can_build and ship["fuel_kg"] * 0.6 >= best[1]:
            return {"type": "build"}
        if best is not None:
            return {"type": "travel_to_planet", "planet_id": best[0]["id"]}
        if can_build:
            return {"type": "build"}
        # Nothing reachable and nothing to build: go back down and mine
        # propellant for the big hop (probes do not idle when they can dig).
        if ship["rover_available"] and ship["fuel_kg"] >= land_here:
            return {"type": "deploy"}
        return None
