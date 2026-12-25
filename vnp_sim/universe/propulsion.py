"""Propulsion roster + staging math (PHYS-V2, owner directive 2026-12-01).

REALISM SLICE (owner directive 2026-12-12: «зонды обходились существующими
технологиями пока что», with CONCRETE specs). Every family now carries its
real-world reference hardware, measured Isp, per-module thrust, TRL and a data
source; the full catalog with sources and derivations lives in
docs/PROPULSION_REALISM.md (the single source for the numbers below).

A sim "drive module" is a fixed CLUSTER of real engines (the genome mounts
1..ENGINE_CLUSTER_MAX modules; thrust and mass are per module). The families:

  family            tier  ue (km/s)  thrust (N/module)  TRL  status
  ----------------  ----  ---------  -----------------  ---  ----------------
  chemical           0        4.42        2.23e6        9   RS-25 (flown)
  electric-ion       1       41.10        3.30          6   14x NEXT-C + 100 kWe
  nuclear-thermal    2        8.72        4.44e6        6   4x NERVA NRX pod
  nuclear-pulse      3       40.00        3.00e6        3   Orion study (NOT existing)
  fusion             4      110.00        4.00e6        2   gas-core study (NOT existing)

The fleet DEFAULT is nuclear-thermal: the top EXISTING family. Tiers 3-4 are
design studies (buildable=False in the catalog): they are NOT available to the
starting fleet -- a probe «обходится существующими технологиями» unless the
fleet's own industry earns more (genome.tech_level).

STAGING. A rocket may split into 1..n modules; every module but the last is
jettisoned once its propellant is spent, so later stages push a lighter stack:

    dv = SUM_j  ue * ln( M_j / (M_j - f_j - s_j) )
    M_0 = dry + fuel,  f_j = fuel/n,  s_j = dry/n  for j < n-1,  s_last = 0

n = 1 collapses to the textbook rocket equation ue*ln((dry+fuel)/dry), which is
exactly what the v3 tests assert, so single-stage ships are unchanged.

THRUST matters as much as ue: the boost phase lasts t = v/(F/m), so a 6.6 N
ion cluster takes decades to reach cruise. Cruise speed is capped per family
(see CRUISE_CAP_MS) and the caps are DERIVED, not wished: the seed stack
(dry 120 t, fuel 450 t, 5 stages) stages to a ln(mass-ratio) budget of 2.06,
so 2*v_cruise + reserve must fit ue * 2.06 (derivation in the docs file).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS

# --- Mass model (kg) ---
SHIP_DRY_KG = 120_000.0  # the von Neumann seed bus (>= 100 t, directive 2026-12-04)
HOLD_CAP_KG = 200_000.0  # ore/child-stock: one 150 t child build fits aboard
FUEL_CAP_KG = 450_000.0  # mass ratio 4.75 on the seed bus (Tsiolkovsky-honest)
# Build cost is DERIVED, not flat: a child is the sum of its component masses
# (the Assembly in engineering/probe.py guarantees dry == component sum)
# times a production-loss factor (swarf, slag, failed prints; §9.2 waste).
BUILD_LOSS_FACTOR = 1.25  # ore kg per kg of finished dry mass
CHILD_FUEL_SHARE = 0.4  # a parent endows its child with 40% of its propellant

# Cruise-speed caps per family (m/s) -- DERIVED, not wished (owner directive
# 2026-12-12: no more unverifiable numbers). The seed stack (SHIP_DRY_KG 120 t,
# FUEL_CAP_KG 450 t, 5 stages) stages to a total ln(mass-ratio) budget of
# 2.06 (product of the five stage ratios; see docs/PROPULSION_REALISM.md §2).
# The cap is the cruise speed whose full boost+brake dv (2*v) plus a 2 km/s
# landing reserve fits that budget: v_cap = (ue * 2.06 - 2 km/s) / 2, rounded
# DOWN. nuclear-pulse keeps 30 km/s (Dyson's mid-band study value, 20-40);
# fusion 110 = its exhaust velocity. Consequence on existing tech: a 4.24 ly
# hop at the NTP cap takes ~1.6e5 years -- the honest timescale that makes
# interstellar expansion an EARNED capability, not a game mechanic.
CRUISE_INTRA_MS = 8_000.0  # inside one star system (unchanged from v3)
CRUISE_CAP_MS = {
    "chemical": 3_500.0,       # (4.42 * 2.06 - 2) / 2 = 3.55 -> 3.5
    "electric-ion": 40_000.0,   # (41.1 * 2.06 - 2) / 2 = 41.3 -> 40
    "nuclear-thermal": 8_000.0,  # (8.72 * 2.06 - 2) / 2 = 7.98 -> 8
    "nuclear-pulse": 30_000.0,   # study value kept (Dyson 1973 mid-band)
    "fusion": 110_000.0,        # study value = exhaust velocity
    # Э9 (PHASE 3-S): the sail's cap is NOT Tsiolkovsky (no propellant) --
    # it is the DEMONSTRATED solar-sail mission dv band (IKAROS ~0.1 km/s,
    # NEA Scout ~0.4 km/s; class-B generous rounding). A sail stage cannot
    # claim a cruise it never demonstrated: the honest slow-craft ceiling.
    "solar-sail": 500.0,
}

# Э9 (TZ-SIM-DEEPENING §5, PHASE 3-S): the sail family name (the per-stage
# design channel's wing; see SAIL notes at the catalog entry below).
SAIL_FAMILY = "solar-sail"


@dataclass(frozen=True)
class Engine:
    """One propulsion family. `tier` gates what a mutating genome may reach.

    PHYS stage 3 (owner instruction §6): `rated_burn_s` is the rated operating
    time between overhauls -- cumulative seconds of thrust. Past 50% of the
    resource the drive starts losing efficiency (see `ue_degradation_factor`);
    the loss saturates at 150% of the resource. Class-B ordering of the rates
    (pulse/fusion drives are pulse-rated devices, chemical chambers erode
    fastest in seconds of burn).
    """

    name: str
    exhaust_velocity_ms: float
    thrust_n: float
    tier: int
    label: str
    # V-16 (2026-12-28): the class default mirrors the SOURCED chemical
    # service block (10,200 s) -- every catalog entry sets its own rating,
    # but a forgotten field must not resurrect the old unsourced 36,000 s.
    rated_burn_s: float = 10_200.0
    # --- REALISM fields (owner directive 2026-12-12): every family must
    # name its real reference hardware and cite where the numbers come from.
    # `buildable=False` marks a DESIGN STUDY: not an existing technology,
    # reachable only when the fleet earns the tier through its own industry.
    reference: str = ""
    isp_s: float = 0.0  # reference specific impulse (s), ue = Isp * g0
    engine_mass_kg: float = 0.0  # one sim module (a fixed real-engine cluster)
    power_kw: float = 0.0  # module input power (electric families)
    propellant: str = ""
    trl: int = 0  # technology readiness level of the WEAKEST link
    buildable: bool = True
    # V-12 (cycle 2 2026-12-29): `mission_drive=False` marks a CRAFT drive
    # -- catalog hardware that is NOT a mission-family engine for the
    # ship design/mutation ladders (the rover's Pewee row: a real NTR,
    # but a 111 kN rover drive must never appear as a probe's primary).
    # The ladders (Genome.mutate / the tech clamps) filter on this flag,
    # keeping the historical five-family order bit-identical.
    mission_drive: bool = True
    source: str = ""

    @property
    def ue_kms(self) -> float:
        return self.exhaust_velocity_ms / 1_000.0

    @property
    def thrust_kn(self) -> float:
        return self.thrust_n / 1_000.0

    @property
    def accel_ms2_at(self) -> float:
        """Reference acceleration on the seed bus (F/m at launch mass)."""
        return self.thrust_n / (SHIP_DRY_KG + FUEL_CAP_KG)

    def cruise_ms(self, interstellar: bool) -> float:
        if not interstellar:
            return CRUISE_INTRA_MS
        return CRUISE_CAP_MS.get(self.name, 30_000.0)


# Thrust is PER MODULE (a fixed cluster of real engines -- see each family's
# `reference`): the genome mounts 1..ENGINE_CLUSTER_MAX modules, so the
# tonnage-scale stacks (owner directive 2026-12-04) get their lift from
# clusters, not from inflated per-engine numbers.
ENGINES: dict[str, Engine] = {
    e.name: e
    for e in (
        # RS-25 (SSME): the best-measured chemical vacuum engine, flown since
        # 1981. Isp 452 s vac, thrust 2.23 MN vac. One sim module = one RS-25.
        Engine(
            "chemical", 4_420.0, 2_230_000.0, 0, "RS-25 vacuum (LOX/LH2)",
            # V-16 (2026-12-28, TZ-PHYSICAL-ENGINEERING-REALISM §7.7): the
            # between-overhaul service block of the Shuttle program: ~20
            # certified flights x ~510 s of mainstage burn each at the
            # standard 104% RPL = ~10,200 s of hot time before the shop
            # (class-B program figure; the old 36,000 s had no source and
            # was ~3.5x any SSME service record).
            rated_burn_s=10_200.0,
            reference="RS-25 / SSME (SLS core, flown since 1981)",
            isp_s=452.0, engine_mass_kg=3_525.0, power_kw=0.0,
            propellant="LOX/LH2", trl=9,
            source="NASA RS-25 data sheet (Isp 452 s vac, 2.23 MN)",
        ),
        # NEXT-C ion thrusters are FLYING (NASA Psyche since 2023): Isp up to
        # 4190 s, 236 mN at 6.9 kW each. One sim module = a 14-thruster wall
        # (3.30 N) on a 100 kWe-class fission power unit (SP-100 was
        # ground-tested; never flown -> the family TRL is the power unit's 6).
        # ENDURANCE is the ion family's real advantage: Dawn's NSTAR ran
        # >50,000 h cumulative; rated_burn_s = 1.5e8 s (~41,700 h).
        Engine(
            "electric-ion", 41_100.0, 3.30, 1, "NEXT-C wall (xenon)",
            rated_burn_s=150_000_000.0,
            reference="14 x NEXT-C (Psyche-class) + 100 kWe fission unit",
            isp_s=4190.0, engine_mass_kg=5_000.0, power_kw=96.6,
            propellant="xenon", trl=6,
            source="NASA NEXT-C (Isp 4190 s, 236 mN, 6.9 kW); SP-100 ground tests",
        ),
        # NERVA NRX/XE: full-size ground demonstrations (1968-69), never
        # flown. Isp 889 s demonstrated (XE), ~1.11 MN per engine class.
        # One sim module = a NERVA QUAD pod (4 x NRX, 4.44 MN) -- the cluster
        # unit the heavy-launch NTP studies actually mounted per stage.
        Engine(
            "nuclear-thermal", 8_720.0, 4_440_000.0, 2, "NERVA quad (4x NRX, LH2)",
            # V-16 (2026-12-28): the only flight-configured NERVA engine
            # ever run -- NRX/XE -- performed 28 burns with MORE than 3.5 h
            # of cumulative operation (NETS-2015 proceedings, ANS); that
            # demonstrated life is the honest rating (12,600 s). The old
            # 108,000 s (30 h) had no source and no engine ever showed it.
            rated_burn_s=12_600.0,
            reference="4 x NERVA NRX-class (XE-Prime ground demos 1968-69)",
            isp_s=889.0, engine_mass_kg=32_000.0, power_kw=0.0,
            propellant="LH2", trl=6,
            source="NERVA XE test reports (1969): Isp ~889 s, ~1.11 MN/engine",
        ),
        # V-12 (TZ-PHYSICAL-ENGINEERING-REALISM §9.3, decision D-9, cycle 2
        # 2026-12-29): Pewee -- the small-class nuclear rocket that actually
        # RAN (December 1968, the last of the KIWI/Phoebus/Pewee line):
        # 25,000 lbf = 111 kN, Isp 845 s, 503 MW reactor, 40 minutes of
        # forced-mode operation (AIAA 2005-3762). THE ROVER'S OWN DRIVE:
        # until this row the 6 t industrial rover flew the NERVA QUAD
        # pod's 4.44 MN -- the V-12 registry finding (a 1.6 t component
        # commanding a four-engine ship pod). Component mass: class-B by
        # the catalog's own NERVA block on JET power (F*ue/2 -- the only
        # self-consistent pair both rows carry): 32,000 kg / 19.36 GW =
        # 1.653 kg/MW -> 111 kN x 8285.6 m/s / 2 = 460 MW -> 760 kg.
        # The honest consequences (the point of the slice): TWR ~2.28 wet
        # on Luna (g 1.62) -- small-g hops stay possible; Mars-class g
        # (3.71) honestly REFUSES the lift (too_heavy_to_lift); the
        # drive's demonstrated life is Pewee's own 40 min forced-mode
        # total (2,400 s), not the family block's 12,600 s.
        Engine(
            "ntp-pewee", 8_286.62, 111_000.0, 2, "Pewee small NTR (LH2)",
            rated_burn_s=2_400.0,
            reference="Pewee (Dec 1968, the small NTR that ran, TRL 6)",
            isp_s=845.0, engine_mass_kg=760.0, power_kw=0.0,
            propellant="LH2", trl=6, mission_drive=False,
            source="AIAA 2005-3762: 25,000 lbf, Isp 845 s, 503 MW, 40 min forced",
        ),
        # DESIGN STUDIES below -- NOT existing technologies (owner directive:
        # the starting fleet «обходится существующими технологиями»). Kept in
        # the catalog as the earn-through-evolution arc (tier 3+), with the
        # study values that the fleet's history has been using.
        Engine(
            "nuclear-pulse", 40_000.0, 3_000_000.0, 3, "Orion pulse (study)",
            # V-16 (2026-12-28): declared-concept value -- NO hardware
            # exists, so no source is possible; the number is kept as a
            # declared study parameter (honest class-C), never a fact.
            rated_burn_s=180_000.0,
            reference="Project Orion (Dyson 1973, exhaust 20-40 km/s)",
            isp_s=4_079.0, engine_mass_kg=18_000.0, power_kw=0.0,
            propellant="nuclear charges + pusher plate", trl=3, buildable=False,
            source="G. Dyson, Project Orion (paper study, never built)",
        ),
        Engine(
            "fusion", 110_000.0, 4_000_000.0, 4, "gas-core fusion (study)",
            # V-16 (2026-12-28): declared-concept value (same as pulse).
            rated_burn_s=360_000.0,
            reference="gas-core/fusion-thermal concept studies (TRL 2)",
            isp_s=11_217.0, engine_mass_kg=24_000.0, power_kw=0.0,
            propellant="fusion fuel", trl=2, buildable=False,
            source="concept-study projections; no built hardware",
        ),
        # Э9 (PHASE 3-S, TZ-SIM-DEEPENING §5): the SOLAR SAIL -- the fleet's
        # sixth family and the only ZERO-PROPELLANT drive. EXISTING technique
        # (flew): IKAROS (JAXA 2010) demonstrated a 196 m2 polyimide membrane
        # (7.5 um, aluminized, measured reflectivity class 0.85); NEA Scout
        # (NASA 2022) flew an 86 m2 CubeSat sail. One sim module = a bundle
        # of 10 IKAROS-class wings: area A = 10 x 196 = 1960 m2, thrust at
        # 1 AU from the REAL photon pressure (the TZ formula 2*P*A*R/c with
        # P = 1361 W/m2, R = 0.85): 2*1361*1960*0.85 / 2.998e8 = 15.1 mN.
        # ue = INF: the sail reflects EXTERNAL photons -- it carries no
        # reaction mass at all (the fuel math returns exactly 0.0; the
        # cruise cap 0.5 km/s above is the demonstrated-mission dv band).
        # Thrust is NOT constant: it falls with the local solar flux
        # (1/r^2, the same inverse-square ledger every solar consumer uses)
        # and is zero in deep space -- the honest refusal branches (a sail
        # stage cannot start a burn without a star). Thrust is sub-mN
        # against tonnage stacks: the honest research result is that sails
        # do NOT solve the fleet's logistics -- they are an auxiliary,
        # design-channel wing (TZ: "крыло в design-канале"); the blind
        # mutation ladder never draws it (the historical +-1 tier roll is
        # preserved bit-identically), a pilot PROPOSES it per stage.
        Engine(
            "solar-sail", math.inf, 0.01512, 1, "IKAROS wing bundle (x10)",
            # ~3.2 y of continuous thrust (IKAROS flew ~10 months; NEA Scout
            # 2.5 years -- class-B generous rounding for the bundle).
            rated_burn_s=100_000_000.0,
            reference="10 x IKAROS (JAXA 2010, 196 m2, 7.5 um polyimide) = 1960 m2",
            isp_s=0.0, engine_mass_kg=400.0, power_kw=0.0,
            propellant="photons (no propellant)", trl=9,
            source="JAXA IKAROS 2010 flight report (196 m2, ~1.12 mN at 1 AU); "
                   "NASA NEA Scout 2022 (86 m2); thrust = 2*P*A*R/c, R=0.85",
        ),
    )
}

# B-3 / V-11 (cycle 4, 2026-12-35): the CHEMICAL family's oxidizer/fuel
# MASS ratio O/F = 6.0 -- the RS-25's own operating point (PROPULSION_REALISM
# §1, the catalog row "RS-25 vacuum (LOX/LH2)"; the shuttle-era mainstage
# mixture ratio band ~5.5-6.5 with 6.0 the standard RPL point). ONE source:
# the stage tank pair (stages.py), the burn debit split (sim._draw_tank) and
# the synthesis pins all read THIS constant.
CHEM_STAGE_O_F = 6.0

# B-5 (TZ-CORE-1-VARIANT-B §9 п.2, cycle 6, 2026-12-37): the per-family
# LEGAL propellant SUBSTANCES a design may declare for a stage. The catalog's
# own `propellant` row is the ONE source (LESSONS §7 -- no second table of
# the same family facts): the row is projected onto the REAGENTS keys.
# "storable" is ALWAYS legal -- the historical water-like class-C surrogate
# every existing design flies (the degenerate 1:1 path). LOX is never a
# PRIMARY kind: it rides only as the chemical pair's second slot, booked by
# the kernel itself (B-3, O/F 6:1) when an LH2 stage meets a chemical
# family. Families whose catalog row names no reagent (pulse charges,
# fusion fuel, sail photons) keep the storable degenerate only.
_CATALOG_KIND_ROWS: dict[str, tuple[str, ...]] = {
    "LOX/LH2": ("LH2",),  # chemical: the RS-25 row; the kernel books the LOX pair
    "LH2": ("LH2",),      # nuclear-thermal: the NERVA/Pewee hydrogen rows
    "xenon": ("xenon",),  # electric-ion: the NEXT-C wall row
}


def family_legal_kinds(family: str) -> tuple[str, ...]:
    """The propellant substances a stage of THIS family may declare (B-5).

    Pure catalog projection (zero constants of its own); used by the design
    channel clamps (reproduction.apply_design / Genome.clamp_to_tech) so a
    declared kind never contradicts the drive that burns it -- an LH2 tank
    feeding an ion stage is not a design, it is a bookkeeping error.
    """
    row = ENGINES[family].propellant
    return ("storable", *_CATALOG_KIND_ROWS.get(row, ()))


# Engine wear (PHYS stage 3, owner instruction section 6: rated operating
# time and efficiency loss past the resource).
# The efficiency loss is linear between 50% and 150% of the rated operating
# time; fresh engines are exact (all pre-existing numbers hold at engine_s=0).
UE_LOSS_MAX = 0.08  # ue at -8% once the resource is 150% spent

# PHYS stage 7 (spec §6 resource, §10.3 failure levels, §10.4 repair):
# past ENGINE_FAIL_FRACTION of the rated resource the drive FAILS HARD
# (chamber erosion / pulse-plate fatigue finish what the ue degradation
# started): the craft is grounded until an overhaul. The failure point
# matches where ue degradation saturates (150%) -- the same physics.
ENGINE_FAIL_FRACTION = 1.5

# The bus fatigues from burn heat cycling (spec §10.3 D(t+dt)=D(t)+k*dt,
# same physics family as the drones' per-hop wear 2e-4/km*s): every km/s
# of burn dv adds SHIP_BUS_WEAR_PER_DV_KMS of irreparable damage to the
# bus systems (power/thermal/structure/computation). At 1.0 the probe is
# LOST (level 4, terminal -- PLAN 4.8). Calibration: a 120 t bus cycled
# through full mining visits (transit+landing+ascent ~ 80 km/s) wears out
# in ~12 visits -- the ACTIVE fleet turns over on a century scale, which
# is the selection pressure the evolution loop needs. 5x the drone rate:
# the big stack cycles its structure harder than a 300 kg rover does.
# Class-C: wear accrues from OPERATING stress only -- a coasting probe
# (interstellar transit ~30-40 kyr) ages negligibly, no calendar death
# can kill a flight. Refit (§10.4) restores the DRIVE, never the bus.
BUS_WEAR_PER_DV_KMS = 1.0e-3

# PHYS stage 11 (spec section 16, bench acceptance tests): a freshly printed
# drive stack passes a bench acceptance fire BEFORE entering service. The
# burn is real physics: BENCH_BURN_S seconds of rated cluster thrust, propellant
# = F/ue * t (Meshchersky), charged from the builder's tank. The test is NOT
# guaranteed to pass (the spec forbids promising a pass):
# a defect found at the bench leaves the module with worn hours -- measured
# HERE, never invented mid-flight -- and the controller decides: refit (make
# a new module) or accept and fly with degraded ue (PHYS stage 3 degradation).
# Defect odds come from measurable causes: manufacturing novelty (how many
# design fields the mutation changed) and the fleet's tech tier, never from
# a naked dice roll hidden from the telemetry.
BENCH_BURN_S = 8.0  # static-fire duration of the acceptance test
BENCH_DEFECT_P_BASE = 0.10  # defect odds at tech 2, zero novelty
BENCH_DEFECT_NOVELTY = 0.06  # odds multiplier per mutated design field
BENCH_PARTIAL_MULT = 2.0  # an incomplete bench (tank ran dry) doubles the odds
BENCH_WEAR_MIN = 0.25  # defect leaves 25..85% of the rated life burned
BENCH_WEAR_MAX = 0.85
BENCH_P_CAP = 0.9  # the bench may be unlucky, never rigged

# PHYS stage 12 (spec §15/§16): the bench also checks the TANK SEAL
# (герметичность, §16's own example). A defective seal passes hot propellant
# past the closure during every burn: the craft pays leak_frac EXTRA propellant
# on top of each priced ticket -- the mass seeps overboard (vented, tracked in
# leaked_kg so the books stay closed), it produces no thrust. Leaks are
# OPERATING-stress events (same documented class-C principle as bus_wear): a
# coasting probe does not leak, calendar time alone does not drain a tank.
TANK_LEAK_P_BASE = 0.06  # tank-seal defect odds at tech 2, zero novelty
TANK_LEAK_FRAC_MIN = 0.01  # a leaking seal passes 1..5% of the priced burn
TANK_LEAK_FRAC_MAX = 0.05

# PHYS stage 12 (spec §15/§10.4): planned-overhaul threshold. A module past
# SERVICE_FRACTION of its rated resource is due for replacement even before
# the hard ENGINE_FAIL_FRACTION failure -- the controller's §16 decision
# ("detect the defect and decide: repair or rebuild") can act early.
ENGINE_SERVICE_FRACTION = 1.0


def bench_defect_p(novelty: int, tech: int) -> float:
    """Defect odds of a freshly printed module (§16, measurable causes).

    `novelty` = how many design fields the child's genome changed against the
    parent's (an unmutated reprint is the baseline); `tech` is the fleet's
    tech tier -- industry above the seed baseline (tier 2) halves the odds
    per tier: better tooling, fewer flawed prints.
    """
    p = (
        BENCH_DEFECT_P_BASE
        * (1.0 + BENCH_DEFECT_NOVELTY * max(0, int(novelty)))
        * (0.5 ** max(0, int(tech) - 2))
    )
    return min(BENCH_P_CAP, p)


# --- Э6 (TZ-MULTISTAGE-TECH §4.1.3/§4.3, PHASE 10-3): the family's proven ---
# --- practice as a defect-odds factor (formulas FIXED BEFORE code) ---------
# Experience of a family = its proven builds (sim.engine_maturity: what the
# industry PRODUCED) plus its successful operating burns (sim.engine_service_
# record: landings / ascents / hop departures the family's engines actually
# flew, booked per executed burn, refusals never book). Both ledgers weigh 1:
# each is one more time the fleet has done this before -- comparable
# evidential weight, no invented exchange rate.
MATURITY_DEFECT_FLOOR = 0.4  # a fully mature family keeps 40% of its base odds
MATURITY_DEFECT_SAT = 8.0  # experience units for the half-effect


def family_defect_factor(experience: int) -> float:
    """Defect-odds multiplier of a family with `experience` proven events.

    factor = FLOOR + (1 - FLOOR) * SAT / (SAT + experience): a saturating
    curve -- the first proven builds/operations move the odds the most, the
    effect saturates with experience and NEVER reaches zero (experience
    sharpens a plant, it does not make manufacturing deterministic).
    experience 0 -> exactly 1.0: the historical odds, bit-identical (the
    witness scenario has no proven families -- every historical replay is
    byte-identical). Monotone in experience; documented in
    docs/PROPULSION_REALISM.md §5 (the single source).
    """
    exp = max(0, int(experience))
    return MATURITY_DEFECT_FLOOR + (1.0 - MATURITY_DEFECT_FLOOR) * (
        MATURITY_DEFECT_SAT / (MATURITY_DEFECT_SAT + exp)
    )


def bench_tank_defect_p(novelty: int, tech: int) -> float:
    """Tank-seal defect odds of a freshly built tank (§16 герметичность).

    Same measurable-cause scaling as the drive odds (novelty x tech tier);
    the base is lower -- a welded vessel is simpler hardware than a pulsed
    drive. The seal check shares the bench's completeness rule: a fuel-starved
    (blind) bench doubles the odds.
    """
    p = (
        TANK_LEAK_P_BASE
        * (1.0 + BENCH_DEFECT_NOVELTY * max(0, int(novelty)))
        * (0.5 ** max(0, int(tech) - 2))
    )
    return min(BENCH_P_CAP, p)


def bench_acceptance(
    *,
    thrust_n: float,
    ue_ms: float,
    rated_burn_s: float,
    fuel_available_kg: float,
    defect_p: float,
    rng: Any,
    tank_defect_p: float = 0.0,
) -> dict[str, Any]:
    """Static acceptance fire of a new drive stack (spec §16).

    Burns BENCH_BURN_S at rated cluster thrust; propellant is REAL mass
    (ṁ = F/ue), drawn from `fuel_available_kg`. If the tank cannot cover the
    full burn the test is INCOMPLETE and the defect odds double (an untested
    module is a blind module). A defect means the bench measured worn hours
    on the fresh module: they start the module's engine_s ledger (stage 3
    degradation + stage 7 hard-failure accounting apply on top, unchanged).

    PHYS stage 12: with `tank_defect_p` > 0 the bench ALSO checks the tank
    seal (§16: герметичность). The tank draws come AFTER the drive draws, so
    every pre-existing verdict stream is bit-identical. A found leak carries
    the measured share of propellant the bad seal passes per burn
    (TANK_LEAK_FRAC_MIN..MAX). Deterministic: `rng` is the caller's stream
    (same seed -> same verdict).
    """
    burn_kg = (thrust_n / ue_ms * BENCH_BURN_S) if ue_ms > 0.0 else 0.0
    burned = min(max(0.0, burn_kg), max(0.0, fuel_available_kg))
    complete = burned + 1e-9 >= burn_kg
    p = defect_p if complete else min(BENCH_P_CAP, defect_p * BENCH_PARTIAL_MULT)
    defect = bool(rng.random() < p)
    wear_s = (
        float(rng.uniform(BENCH_WEAR_MIN, BENCH_WEAR_MAX)) * rated_burn_s
        if defect
        else 0.0
    )
    tp = tank_defect_p if complete else min(BENCH_P_CAP, tank_defect_p * BENCH_PARTIAL_MULT)
    tank_defect = bool(rng.random() < tp)
    leak_frac = (
        float(rng.uniform(TANK_LEAK_FRAC_MIN, TANK_LEAK_FRAC_MAX))
        if tank_defect
        else 0.0
    )
    return {
        "burn_kg": burned,
        "requested_kg": burn_kg,
        "complete": complete,
        "defect": defect,
        "wear_s": wear_s,
        "tank_defect": tank_defect,
        "leak_frac": leak_frac,
    }


def ue_degradation_factor(
    burn_s: float, rated_burn_s: float, max_loss: float = UE_LOSS_MAX
) -> float:
    """Efficiency multiplier of a drive with `burn_s` of cumulative thrust.

    1.0 below 50% of the resource, then linear down to (1 - max_loss) at
    150% of the resource. Documented class-C approximation of chamber
    erosion / pulse-plate fatigue: efficiency first, no hard failure here
    (hard per-craft failure lives with the per-part wear system).
    """
    if rated_burn_s <= 0.0:
        return 1.0
    x = (burn_s / rated_burn_s - 0.5) / 1.0
    return 1.0 - max_loss * min(1.0, max(0.0, x))


def burn_time_s(dv_ms: float, thrust_n: float, ignition_mass_kg: float) -> float:
    """Duration of an impulsive burn: t = dv / (F/m0) = dv * m0 / F.

    m0 is the stack mass AT IGNITION (before the propellant leaves). Class-C:
    uses the constant-start mass instead of integrating the rising
    acceleration -- honest to first order, and it never undercounts the
    engine hours.
    """
    if thrust_n <= 0.0 or ignition_mass_kg <= 0.0:
        return 0.0
    return dv_ms * ignition_mass_kg / thrust_n


# --- PHASE 3-R (TZ-SIM-DEEPENING §13): the reactor block RESOURCE -----------
# --- (closes the 3-E class-B simplification "lifetime is not modeled") -----
# Reference hardware: SP-100 -- "has been designed to produce full rated
# power over a period of ten years with high reliability", "over 90% of
# initial power after 13 years in space" (AIAA 1991-3588 "SP-100 progress",
# abstract). The sim calendar year is 365 days (core/si.py YEAR_DAYS), so
# ten years of FULL-LOAD operation = 315,360,000 s = 87,600 h.
REACTOR_RATED_S = 315_360_000.0
# Thermoelectric conversion fade: 1.0 below 50% of the resource, linear down
# to 0.90 at 150%, saturates (the same ue_degradation discipline). The anchor
# stays honest: at 1.3x the resource (13 years of full load) the model reads
# 1 - 0.10 * 0.8 = 0.92 -- "over 90% of initial power after 13 years".
REACTOR_LOSS_MAX = 0.10
# Past this fraction of the resource the block is DEAD hardware (core burnup
# / conversion end of life): it contributes 0 W. The same threshold class as
# ENGINE_FAIL_FRACTION (1.5) -- one physics discipline for rated resources.
REACTOR_FAIL_FRACTION = 1.5


def reactor_power_factor(burn_s: float) -> float:
    """Electric-output multiplier of a block with `burn_s` operating seconds.

    1.0 below 50% of the rated resource, linear down to (1 - REACTOR_LOSS_MAX)
    at 150%, saturates -- the exact ue_degradation_factor shape with the
    reactor constants (single formula source, per-block hours).
    """
    return ue_degradation_factor(burn_s, REACTOR_RATED_S, REACTOR_LOSS_MAX)


def _reactor_ledger(ship: Any) -> list[float]:
    """The ship's per-block hours ledger, normalized to the genome's blocks.

    Legacy pickles (pre-3-R) carry no attribute: they read ZEROS -- until the
    slice the lifetime was not modeled, so zero accrued hours is the honest
    resume (no invented age). A short list extends with zeros; extra entries
    (impossible: the genome is fixed per ship) are ignored.
    """
    genome = getattr(ship, "genome", None)
    blocks = int(getattr(genome, "reactor_blocks", 0) or 0)
    if blocks <= 0:
        return []
    ledger = getattr(ship, "reactor_s", None)
    if not isinstance(ledger, list):
        ledger = [0.0] * blocks
        ship.reactor_s = ledger
    elif len(ledger) < blocks:
        ledger = ledger + [0.0] * (blocks - len(ledger))
        ship.reactor_s = ledger
    elif len(ledger) > blocks:
        # Defensive (a genome is fixed per ship): keep the live list, read
        # only the first `blocks` entries.
        del ledger[blocks:]
    # The LIVE list (banking mutates it in place -- a slice copy would lose
    # every banked second).
    return ledger


def reactor_supply_w(ship: Any) -> float:
    """Electric W the MOUNTED fission blocks deliver RIGHT NOW (PHASE 3-R).

    Sum over ALIVE blocks of REACTOR_BLOCK_KW x 1000 x the block's own power
    factor (its accrued operating hours). Fresh blocks (s = 0) read factor
    1.0 -- the 3-E supply bit-identical (integer-valued floats sum exactly);
    a dead block (past REACTOR_FAIL_FRACTION x RATED) contributes 0 W; a
    legacy craft (no blocks) contributes 0 W -- the exact legacy path.
    """
    # Lazy genome import: genome.py imports THIS module at its own module
    # level (BUILD_LOSS_FACTOR, ENGINES, ...) -- a module-level edge back
    # would be a circular import.
    from vnp_sim.universe.genome import REACTOR_BLOCK_KW

    w = 0.0
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    for s in _reactor_ledger(ship):
        if s < thr:
            w += REACTOR_BLOCK_KW * 1000.0 * reactor_power_factor(s)
    return w


def reactor_alive_blocks(ship: Any) -> int:
    """Blocks still delivering power (below the hard-failure threshold)."""
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    return sum(1 for s in _reactor_ledger(ship) if s < thr)


def reactor_bank_seconds(ship: Any, seconds: float) -> list[int]:
    """Bank operating seconds into every ALIVE block; return indices that
    crossed the hard-failure threshold during THIS bank.

    The seconds are the SAME real seconds the engines bank (the burn
    duration, 1/theta under the 3-T throttle) or the chain budget's own
    elapsed period -- one energy bookkeeping, no second clock. A dead block
    (already past the threshold) banks nothing -- it does not operate.
    Pure bookkeeping: NO RNG draws, the caller owns the event emission.
    """
    if seconds <= 0.0:
        return []
    ledger = _reactor_ledger(ship)
    if not ledger:
        return []
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    crossed: list[int] = []
    for i, s in enumerate(ledger):
        if s >= thr:
            continue
        ns = s + float(seconds)
        ledger[i] = ns
        if ns >= thr:
            crossed.append(i)
    return crossed


def reactor_bank_transit(ship: Any, seconds: float) -> list[int]:
    """Bank CRUISE seconds up to each block's exact death (canon §18.3, the
    N46-II millennia cascade).

    The burn-class ``reactor_bank_seconds`` books REAL seconds and may
    overshoot the hard-fail threshold mid-bank -- a block that dies during
    a burn still FINISHES the burn (the supply was priced at ignition and
    the craft did not fall out of the sky mid-impulse). A CRUISE is the
    opposite regime: the block runs until it dies and then does not
    operate posthumously for the remaining millennia -- so this bank caps
    every entry at exactly the threshold (``min(seconds, thr - s_i)`` with
    the cap assigned DIRECTLY, no s + (thr - s) rounding knife) and the
    cascade's own segment pricing books the honest supply before/after
    each death. Dead-at-departure entries bank nothing. No invented age:
    the ledger never exceeds the block's real operating life. Pure
    bookkeeping: NO RNG draws, the caller owns the announcement.
    """
    if seconds <= 0.0:
        return []
    ledger = _reactor_ledger(ship)
    if not ledger:
        return []
    thr = REACTOR_FAIL_FRACTION * REACTOR_RATED_S
    crossed: list[int] = []
    for i, s in enumerate(ledger):
        if s >= thr:
            continue
        if float(seconds) >= thr - s:
            ledger[i] = thr  # the exact death cap (no overshoot, no ulp)
            crossed.append(i)
        else:
            ledger[i] = s + float(seconds)
    return crossed


def reactor_bank_chain(ship: Any, tick: int) -> list[int]:
    """Bank the chain-work period the craft just produced through (PHASE 3-R).

    The elapsed is EXACTLY the period `chain_budget_kg` paces the budget with
    (DECIDE_EVERY_TICKS after the first action, one decision period before
    it): the budget IS power x elapsed / J_per_kg -- the same energy the bus
    drew, so the same seconds hit the reactor's ledger. Stamp discipline:
    only a SUCCESSFUL chain action banks (refusals never stamp chain_tick,
    so they never reach this helper either).
    """
    genome = getattr(ship, "genome", None)
    if int(getattr(genome, "reactor_blocks", 0) or 0) <= 0:
        return []
    prev = int(getattr(ship, "chain_tick", -1))
    elapsed = DECIDE_EVERY_TICKS if prev < 0 else max(0, int(tick) - prev)
    if elapsed <= 0:
        return []
    return reactor_bank_seconds(ship, elapsed * TICK_SECONDS)

# The default: the top EXISTING family (owner directive 2026-12-12). The
# launching civilisation's seed probes are nuclear-thermal (NERVA-class pods,
# TRL 6) -- not the Orion study. Generation-1 probes «обходятся существующими
# технологиями»; pulse/fusion stay earned-by-evolution design studies.
DEFAULT_ENGINE = "nuclear-thermal"


def engine(name: str) -> Engine:
    """Lookup with a safe fallback (a bad genome must not crash the sim)."""
    return ENGINES.get(name, ENGINES[DEFAULT_ENGINE])


def fuel_for_dv(final_mass_kg: float, dv_ms: float, ue_ms: float) -> float:
    """Tsiolkovsky inverse: m1*(e^(dv/ue) - 1). Unchanged from v3."""
    return final_mass_kg * math.expm1(dv_ms / ue_ms)


def ignition_burn_kg(ignition_mass_kg: float, dv_ms: float, ue_ms: float) -> float:
    """N51 (V-19, canon 23.1 form F1): the burn that delivers dv_ms from the
    REAL ignition stack -- p = m0*(1 - exp(-dv/ue)), so the surviving tank
    m0 - p rides the maneuver as mass instead of accelerating for free.

    The m1-side twin is exact algebra: fuel_for_dv(m0*exp(-dv/ue), dv, ue)
    == m0*(exp(dv/ue)-1)*exp(-dv/ue) == m0*(1-exp(-dv/ue)) == this value;
    the direct form keeps float error one-sided (no exp overflow at hot
    dv/ue, expm1 precision at the cold end). dv <= 0 -> 0.0; ue <= 0 or an
    infinite ratio -> inf (no impulsive book on a degenerate drive).
    """
    if dv_ms <= 0.0:
        return 0.0
    if ignition_mass_kg <= 0.0:
        return 0.0
    if ue_ms <= 0.0 or math.isinf(ue_ms):
        return float("inf")
    x = dv_ms / ue_ms
    if math.isinf(x):
        return float("inf")
    return ignition_mass_kg * -math.expm1(-x)


def staged_burn_from_ignition(
    ignition_mass_kg: float, dv_ms: float, ue_ms: float, stages: int
) -> float:
    """N51 (V-19, canon 23.1 form F2): the C3-3 virtual-staging burn priced
    from the REAL ignition stack. The pool solves the self-consistency

        pool = staged_fuel_for_dv(m0 - pool, dv, ue, n)

    (the surviving tank m0 - pool is the final mass the walk must carry).
    stages <= 1 is the explicit F1 (the naive fixed-point iteration
    DIVERGES at dv/ue > ln 2 -- never iterate the n=1 case). n >= 2 uses
    bisection on the strictly decreasing residual g(pool) = S(m0 - pool)
    - pool over [0, m0] (S increasing, g(0) = S(m0) > 0, g(m0) = -m0 < 0:
    the unique root; the staged_fuel_for_dv bisection discipline). T = 0
    keeps every legacy load-form number bit-identically (the callers that
    price the old question keep the old primitive -- this is the fly book).
    """
    n = max(1, int(stages))
    if n <= 1:
        return ignition_burn_kg(ignition_mass_kg, dv_ms, ue_ms)
    if dv_ms <= 0.0 or ignition_mass_kg <= 0.0:
        return 0.0
    lo = 0.0
    hi = ignition_mass_kg
    s_hi = staged_fuel_for_dv(0.0, dv_ms, ue_ms, n)
    if s_hi - hi >= 0.0:  # pragma: no cover - S(0)=0 < m0 always
        return float("inf")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        s = staged_fuel_for_dv(ignition_mass_kg - mid, dv_ms, ue_ms, n)
        if s - mid > 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def seq_burn_from_ignition(
    ignition_mass_kg: float,
    dv_ms: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None = None,
    keep: tuple[bool, ...] | None = None,
) -> float:
    """N51 (V-19, canon 23.1 form F3, the DESIGNED seq ladder): the
    per-stage sequential burn priced from the REAL ignition stack. The
    pool solves pool = staged_fuel_for_dv_seq(m0 - pool, ...) -- the
    surviving content rides every phase of the climb. Bisection over
    [0, m0] on the same strictly decreasing residual (the F-2 discipline).
    """
    if not ue_ms_seq:
        return float("inf")  # no drive: no honest book
    if len(ue_ms_seq) <= 1 and fracs is None:
        return ignition_burn_kg(ignition_mass_kg, dv_ms, ue_ms_seq[0])
    if dv_ms <= 0.0 or ignition_mass_kg <= 0.0:
        return 0.0
    lo = 0.0
    hi = ignition_mass_kg
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        s = staged_fuel_for_dv_seq(
            ignition_mass_kg - mid, dv_ms, ue_ms_seq, fracs, keep
        )
        if s - mid > 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def surface_burn_ticket_ignition(
    ignition_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms: float,
    stages: int,
    phase: str = "ascent",
) -> tuple[float, float] | None:
    """N51 (V-19, canon 23.1 form F3, the FLY question): the surface burn
    priced from the REAL ignition stack m0 = dry + hold + T.

    The gravity losses read the REAL stack (heavier tank -> bigger dv_req,
    the Meshchersky m_ignition was always ready for this) and the fuel
    side prices the burn that leaves m0 - pool riding. No fixed point:
    m0 is KNOWN, so the ticket is direct (the legacy pool-loaded fixed
    point stays for the LOAD question -- surface_burn_ticket). Refusals
    (TWR cannot climb / cannot arrest) come back as None, same semantics.
    """
    if ignition_mass_kg <= 0.0:
        return None
    dv_of = ascent_dv_ms if phase == "ascent" else landing_dv_ms
    dv_req = dv_of(v_orb_ms, ignition_mass_kg, thrust_n, g_ms2)
    if math.isinf(dv_req):
        return None
    pool = staged_burn_from_ignition(ignition_mass_kg, dv_req, ue_ms, stages)
    if math.isinf(pool):
        return None
    return (dv_req, pool)


def surface_burn_ticket_seq_ignition(
    ignition_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None = None,
    phase: str = "ascent",
) -> tuple[float, float] | None:
    """N51 (V-19, canon 23.1 form F3, the DESIGNED bottom-up ladder from the
    REAL ignition stack): the liftoff stage's thrust prices the climb's
    gravity losses on m0; the fuel side walks the per-stage sequence with
    the surviving content riding every phase. The keep policy is the
    V-18 F-2 ascent doctrine (KEEP-ALL: no stage sheds mid-climb)."""
    if ignition_mass_kg <= 0.0:
        return None
    dv_of = ascent_dv_ms if phase == "ascent" else landing_dv_ms
    dv_req = dv_of(v_orb_ms, ignition_mass_kg, thrust_n, g_ms2)
    if math.isinf(dv_req):
        return None
    n = len(ue_ms_seq)
    keep = (True,) * n if phase == "ascent" else None
    pool = seq_burn_from_ignition(
        ignition_mass_kg, dv_req, ue_ms_seq, fracs, keep
    )
    if math.isinf(pool):
        return None
    return (dv_req, pool)


def reserve_surface_kg(
    dry_hold_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms: float,
    stages: int,
    leak_frac: float,
    phase: str = "landing",
) -> float:
    """N51 (V-19, canon 23.1 form F4): the MINIMAL tank that can fly this
    surface maneuver -- the reserve covering its own burn AND its own leak:

        R = burn(dry + hold + R) * (1 + leak_frac)

    with the gravity losses priced on the stack that carries R (a heavier
    reserve is itself payload). Monotone fixed-point iteration from the
    legacy load-form ticket (the least fixed point; the sequence only
    climbs, so a divergence past the sanity ceiling is the honest
    "no finite reserve flies this" -- inf). This is what a hop/launch must
    GUARANTEE at arrival/ignition; the gate then prices the actual maneuver
    from the actual tank (surface_burn_ticket_ignition).
    """
    base = surface_burn_ticket(
        dry_hold_kg, v_orb_ms, thrust_n, g_ms2, ue_ms, stages, phase=phase
    )
    if base is None:
        return float("inf")
    r = base[1] * (1.0 + leak_frac)
    ceiling = max(1.0, dry_hold_kg) * 1000.0
    for _ in range(80):
        ticket = surface_burn_ticket_ignition(
            dry_hold_kg + r, v_orb_ms, thrust_n, g_ms2, ue_ms, stages,
            phase=phase,
        )
        if ticket is None:
            return float("inf")
        new = ticket[1] * (1.0 + leak_frac)
        if new > ceiling:
            return float("inf")
        if abs(new - r) < 1e-9:
            return new
        r = new
    return r


def reserve_cluster_kg(
    book,  # Callable[[float], tuple | None] -- the cluster booking at m0
    dry_hold_kg: float,
    leak_frac: float,
    ceiling_mult: float = 1000.0,
) -> float:
    """N51 (V-19, canon 23.1 form F4, the cluster variant): the minimal tank
    that can fly a CRUISE-class maneuver (giant exit, nav keep): iterate
    R = book(dry + hold + R)[1] * (1 + leak_frac) over the caller's booking
    (the deficit fixed point included). Monotone, least fixed point; inf
    when no finite reserve books."""
    booking = book(dry_hold_kg)
    if booking is None:
        return float("inf")
    r = booking[1] * (1.0 + leak_frac)
    ceiling = max(1.0, dry_hold_kg) * ceiling_mult
    for _ in range(80):
        booking = book(dry_hold_kg + r)
        if booking is None:
            return float("inf")
        new = booking[1] * (1.0 + leak_frac)
        if new > ceiling or math.isinf(new):
            return float("inf")
        if abs(new - r) < 1e-9:
            return new
        r = new
    return r


def staged_delta_v_kms(dry_kg: float, fuel_kg: float, stages: int, ue_kms: float) -> float:
    """Total Δv budget of a staged ship (km/s) -- SEQUENTIAL model.

    PHYS stage 4 (owner directive "не создавай фиктивную физику"): a stage
    first burns its propellant share (Tsiolkovsky on the CURRENT stack), and
    only then sheds its own structural mass. Jettison leaves at the ship's
    own velocity: it carries no momentum, so it must NOT enter the rocket
    equation -- it only lightens the stack for the NEXT burn. (The pre-stage-4
    draft folded `jettison` into the burn's mass ratio, which credited the
    craft with Δv from dropping inert mass -- a fictitious impulse.)

    Every module but the last sheds dry/n when emptied; the last module is
    the bus and keeps its structure. n = 1 collapses to the textbook equation
    ue*ln((dry+fuel)/dry), exactly what the v3 tests assert.
    """
    n = max(1, int(stages))
    if dry_kg <= 0.0 or fuel_kg <= 0.0:
        return 0.0
    per_fuel = fuel_kg / n
    per_struct = dry_kg / n
    mass = dry_kg + fuel_kg
    dv = 0.0
    for j in range(n):
        if mass <= 0.0:
            break
        burn = min(per_fuel, mass)
        if burn <= 0.0:
            break
        # The burn: propellant leaves at -ue; Tsiolkovsky on the stack.
        dv += ue_kms * math.log(mass / (mass - burn))
        mass -= burn
        # The shed: the emptied module drops its structure AT SHIP VELOCITY.
        # Mass for the next stage, no momentum of its own.
        if j < n - 1:
            mass -= min(per_struct, mass)
    return dv


def staged_fuel_for_dv(
    final_mass_kg: float, dv_ms: float, ue_ms: float, stages: int
) -> float:
    """Propellant needed to BUY dv_ms with a staged stack (inverse model).

    The forward model is `staged_delta_v_kms(final_mass, F, stages, ue)`: it is
    monotone increasing in F, so the ticket price is found by bisection. With
    one stage this reduces EXACTLY to `fuel_for_dv(final_mass, dv, ue)` (same
    algebra: ue*ln((m+F)/m) = dv  <=>  F = m*(e^(dv/ue)-1)), so every
    pre-existing single-stage number is untouched.

    Why this belongs in the flight model (PHYS stage 4, spec §7 "При отделении
    ступени её масса ... исключается из расчёта"): the sim used to CHARGE for
    hops by the non-staged equation even for a 5-module stack, so a designed
    multi-stage probe paid for its staging without ever getting the benefit --
    staging was cosmetic. Charging by the staged inverse makes the designed
    structure real: a 5-stage ticket costs ~2.5x less propellant than the
    same-dv single stage (the shed modules stop being carried as dead mass).

    Landing/ascent burns stay on the non-staged equation: the modules are
    already gone by then, and the ledger keeps the full dry mass, which makes
    those burns conservative (they overpay, never underpay).

    Performance (N37, instructions #35 -- the surface_burn_ticket
    precedent): a bounded memo on the COMPLETE argument tuple. The
    function is pure (a bisection over the module's own pure forward
    model, no rng, no state) and it sits under EVERY cruise pricing call
    (hop menus, travel/assist tickets, the nav correction, and the
    surface tickets' fuel side), which re-price the same stack every
    decide round. The result (a float, including the math.inf refusal)
    is the identical object the bisection would return: bit-identical.
    """
    key = (final_mass_kg, dv_ms, ue_ms, stages)
    hit = _FUEL_DV_CACHE.get(key, _FUEL_DV_MISS)
    if hit is not _FUEL_DV_MISS:
        return hit
    result = _staged_fuel_for_dv_compute(final_mass_kg, dv_ms, ue_ms, stages)
    if len(_FUEL_DV_CACHE) >= _FUEL_DV_CACHE_MAX:
        _FUEL_DV_CACHE.clear()
    _FUEL_DV_CACHE[key] = result
    return result


_FUEL_DV_CACHE: dict[tuple, float] = {}
_FUEL_DV_CACHE_MAX = 200_000
_FUEL_DV_MISS = object()


def _staged_fuel_for_dv_compute(
    final_mass_kg: float, dv_ms: float, ue_ms: float, stages: int
) -> float:
    """The original bisection (the math untouched, called on a miss)."""
    n = max(1, int(stages))
    if dv_ms <= 0.0 or final_mass_kg <= 0.0:
        return 0.0
    if n == 1:
        return fuel_for_dv(final_mass_kg, dv_ms, ue_ms)
    ue_kms = ue_ms / 1_000.0
    dv_kms = dv_ms / 1_000.0
    hi = max(1.0, final_mass_kg)
    # Expand the bracket until it covers the request (monotone forward model).
    for _ in range(200):
        if staged_delta_v_kms(final_mass_kg, hi, n, ue_kms) >= dv_kms:
            break
        hi *= 2.0
    else:
        return float("inf")  # no finite stack reaches dv with this drive
    lo = 0.0
    for _ in range(80):  # 80 halvings: exact to float precision
        mid = 0.5 * (lo + hi)
        if staged_delta_v_kms(final_mass_kg, mid, n, ue_kms) < dv_kms:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# --- Э3 (TZ-MULTISTAGE-TECH §3.2): the PER-STAGE generalization -------------
# A designed stack may carry a DIFFERENT drive family (and fuel share) on
# every stage: an ion cruise stage + a chemical landing stage is a real
# interstellar architecture, and the old single-ue model refused it at the
# assembly validator. The functions below are the SAME sequential physics
# (a stage burns its share, then sheds its structure; shed mass carries no
# momentum and never enters the rocket equation) with per-stage exhaust
# velocities and fuel shares. STRUCTURE still distributes equally (dry/n per
# stage -- there is no per-stage structure field yet; full stage objects are
# the future PHASE 5 slice, TZ §10.2).
#
# BIT-COMPATIBILITY CONTRACT: the uniform path (one family, equal shares)
# NEVER calls these -- the ship facade routes uniform genomes to the legacy
# functions above, so every pre-existing number stays bit-identical. The
# pin tests assert the general model agrees with the legacy one to 1e-12
# on uniform arguments (same algebra, different summation order).


def normalize_fuel_fracs(fracs: tuple[float, ...] | list[float]) -> tuple[float, ...]:
    """Clamp shares to [0.02, 1] and renormalize the sum to exactly 1.0.

    A stage below the floor is a dead stage (it carries structure it can
    never push honestly) -- the floor keeps every stage a real engine stage;
    the renormalization keeps the tank fully booked (mass conservation).
    """
    n = max(1, len(fracs))
    raw = [min(1.0, max(0.02, float(x))) for x in fracs] or [1.0]
    total = sum(raw)
    if total <= 0.0:
        return (1.0 / n,) * n
    return tuple(round(x / total, 12) for x in raw)


def stage_fuel_shares(stages: int, fracs: tuple[float, ...] | None) -> tuple[float, ...]:
    """Per-stage fuel shares: explicit `fracs` or equal shares (1/n each)."""
    n = max(1, int(stages))
    if not fracs or len(fracs) != n:
        return (1.0 / n,) * n
    return normalize_fuel_fracs(fracs)


def staged_delta_v_seq_kms(
    dry_kg: float,
    fuel_kg: float,
    ue_kms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None = None,
    keep: tuple[bool, ...] | None = None,
) -> float:
    """Total dv (km/s) of a PER-STAGE stack: family/ue and fuel share per stage.

    Same sequential model as `staged_delta_v_kms` (a stage burns its share on
    the CURRENT stack, then sheds its equal structural share; the last stage
    is the bus), generalized: `ue_kms_seq[j]` is stage j's exhaust velocity,
    `fracs[j]` its share of the tank (normalized; default equal). `keep[j]`
    marks a stage the pilot keeps ATTACHED after its burn (its structure
    stays in the stack of every later burn -- the honest price of keeping;
    default: every non-bus stage sheds, exactly the legacy behavior).
    """
    n = len(ue_kms_seq)
    if n == 0 or dry_kg <= 0.0 or fuel_kg <= 0.0:
        return 0.0
    shares = stage_fuel_shares(n, fracs)
    if keep is None or len(keep) != n:
        keep = (False,) * (n - 1) + (True,)
    per_struct = dry_kg / n
    mass = dry_kg + fuel_kg
    dv = 0.0
    for j in range(n):
        if mass <= 0.0:
            break
        burn = min(fuel_kg * shares[j], mass)
        if burn <= 0.0:
            break
        dv += ue_kms_seq[j] * math.log(mass / (mass - burn))
        mass -= burn
        if j < n - 1 and not keep[j]:
            mass -= min(per_struct, mass)
    return dv


def staged_fuel_for_dv_seq(
    final_mass_kg: float,
    dv_ms: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None = None,
    keep: tuple[bool, ...] | None = None,
) -> float:
    """Propellant needed to BUY dv_ms with a per-stage stack (inverse).

    Bisection over the monotone forward `staged_delta_v_seq_kms`, the same
    discipline as `staged_fuel_for_dv`. `math.inf` when no finite tank of
    this stack reaches the requested dv.

    N42 (V-18, direction A / F-2): the `keep` policy rides through to the
    forward model. `keep=None` is the historical shed semantics (the
    staging POTENTIAL under the serial-jettison doctrine); the ascent
    path prices `keep=(True,)*n` (KEEP-ALL: no stage sheds mid-climb --
    exactly what the ascent executes, canon 12.2).

    Performance (N37, instructions #35 -- the surface_burn_ticket
    precedent): a bounded memo on the COMPLETE argument tuple (the
    ue-sequence and the fuel shares -- None or explicit -- are part of
    the question, exactly like `stages` in the legacy ticket key). The
    function is pure and the DESIGNED-stack paths (cruise burns, the
    sequential surface ticket's fuel side) re-ask the same questions
    every decide round. The result (a float, including the math.inf
    refusal) is the identical object the bisection would return.
    """
    key = (final_mass_kg, dv_ms, ue_ms_seq, fracs, keep)
    hit = _FUEL_DV_SEQ_CACHE.get(key, _FUEL_DV_SEQ_MISS)
    if hit is not _FUEL_DV_SEQ_MISS:
        return hit
    result = _staged_fuel_for_dv_seq_compute(
        final_mass_kg, dv_ms, ue_ms_seq, fracs, keep
    )
    if len(_FUEL_DV_SEQ_CACHE) >= _FUEL_DV_SEQ_CACHE_MAX:
        _FUEL_DV_SEQ_CACHE.clear()
    _FUEL_DV_SEQ_CACHE[key] = result
    return result


_FUEL_DV_SEQ_CACHE: dict[tuple, float] = {}
_FUEL_DV_SEQ_CACHE_MAX = 200_000
_FUEL_DV_SEQ_MISS = object()


def _staged_fuel_for_dv_seq_compute(
    final_mass_kg: float,
    dv_ms: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None,
    keep: tuple[bool, ...] | None = None,
) -> float:
    """The original bisection (the math untouched, called on a miss)."""
    n = len(ue_ms_seq)
    if dv_ms <= 0.0 or final_mass_kg <= 0.0 or n == 0:
        return 0.0
    ue_seq = tuple(u / 1_000.0 for u in ue_ms_seq)
    dv_kms = dv_ms / 1_000.0
    hi = max(1.0, final_mass_kg)
    for _ in range(200):
        if staged_delta_v_seq_kms(final_mass_kg, hi, ue_seq, fracs, keep) >= dv_kms:
            break
        hi *= 2.0
    else:
        return float("inf")
    lo = 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if staged_delta_v_seq_kms(final_mass_kg, mid, ue_seq, fracs, keep) < dv_kms:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# --- PHYS stage 9 (spec §7/§11.2): honest surface launch + drone drop tanks ---
# --- PHYS stage 10 (2026-12-07): honest LANDING + engine clusters -----------

# Gravity losses of a surface-to-orbit ascent. The burn is impulsive (class-C
# trajectory) but its DURATION is real: t = dv*m0/F (burn_time_s convention,
# constant-start mass), and while the craft climbs, gravity taxes it:
#     dv = v_orb + g*t*mean_sin(pitch)  with  t = dv*m0/F  and  T = F/(m0*g)
#   =>  dv = v_orb * T / (T - K),  K = mean_sin(pitch) of the pitch program.
# K is calibrated on real launch families (class-B anchor): Saturn V
# (T ~ 1.2 at liftoff) pays ~1.5 km/s of gravity losses on ~9.3 km/s ideal,
# i.e. K = loss/dv * T ~ 0.2. Below T = 1 the hover-climb constraint forces a
# steeper program: K blends toward the hover physics (a craft at T slightly
# below 1 spends nearly all its thrust on holding itself up). A stack whose
# T does not clear K(T) cannot climb at ANY pitch of this class -- the launch
# is refused outright (the honest answer: lighten the stack or fit more thrust;
# ASCENT_DV_MAX_MULT caps the program class: real vehicles never pay 3x).
ASCENT_K_BASE = 0.2  # mean sin(pitch), T >= 1 launch family (class-B anchor)
ASCENT_K_HOVER_SLOPE = 0.8  # dK per unit of (1 - T) below T = 1
ASCENT_DV_MAX_MULT = 3.0  # refusal ceiling on dv/v_orb (program-class cap)

# Powered LANDING pays gravity losses too (PHYS stage 10, honesty audit): the
# textbook "kill v_orb" is the T->infinity ideal (a suicide burn of zero
# duration). A real descent burn lasts t = dv*m0/F and while it lasts gravity
# keeps accelerating the craft toward the surface, so the thrust must ALSO
# cancel g*t*mean_component(thrust vs gravity). The descent thrust vector
# points mostly UP (against gravity) all the way down, so K_land is well
# above the ascent family. Class-B anchor: Apollo LM powered descent paid
# ~2.0 km/s on a ~1.7 km/s ideal at T ~ 1.85 -> K_land ~ 0.25; the same
# formula gives mult = 1.85/(1.85-0.25) = 1.16 -- matching the LM numbers.
# The cap halves (real landers never pay 2x v_orb on a nominal descent).
LANDING_K_BASE = 0.25  # mean thrust-vs-gravity component of a descent burn
LANDING_K_HOVER_SLOPE = 0.8  # same hover blend as ascent (T < 1 cannot hold)
LANDING_DV_MAX_MULT = 2.0  # program-class ceiling on dv/v_orb (descent)

# The FUEL LINE is an engineering constraint, not free will (PHYS stage 10):
# a surface craft is topped up only to the fill its OWN thrust-to-weight can
# still lift (real launch vehicles launch at their liftoff T margin; a tank
# filled past it would sink the craft back onto its nozzles). The pilot's
# fill is capped at T = ASCENT_TWR_FILL_MIN on the full ignition stack
# (dry + hold + fuel); a stack that cannot reach this margin even DRY is
# honestly refused at ignition (too_heavy_to_lift).
ASCENT_TWR_FILL_MIN = 1.15

# Engine CLUSTERS (PHYS stage 10, owner decision 2026-12-07 "A. Clusters"):
# a genome may mount 1..ENGINE_CLUSTER_MAX identical drive modules. Thrust is
# additive, mass is per module (engineering/probe.py prints one component per
# module), and the fuel books never change (Tsiolkovsky does not care about
# thrust). This is the redesign that makes the honest ship ascent physically
# possible: the seed stack has T = 0.55-0.84 on catalog worlds with ONE
# nuclear-pulse module (reports/STAGE-LAUNCH-PHYS9.md) -- the fleet would be
# grounded forever. With a cluster the TWR becomes a DESIGN VARIABLE the
# mother probe trades against dry mass per generation.
#
# Night 25 (owner directive 2026-12-18: "modern technology CAN build a
# rocket that lifts off from Earth and even from heavier planets -- more
# powerful rockets, more fuel, staging"): the cap rises 3 -> 30 MODULES,
# on real-hardware clustering evidence, not a tuning knob:
#   - N1 (USSR, 1969-1972) mounted 30 NK-15 engines in its first stage;
#   - Saturn V's first stage carried 5 F-1 engines (33.4 MN liftoff);
#   - Falcon 9 flies 9 Merlins; SLS Block 1 stacks 4 RS-25 + 2 solids;
#   - one MODULE here is already a real engine pod (RS-25 = 1 engine,
#     the NERVA quad = 4), so 30 modules is 30..120 real engines --
#     the N1 class. Every cost stays: per-module mass (the engines alone
#     of a 30-NTP cluster weigh 960 t), per-module printing hours, the
#     V5 cluster floor in the design search. The cap is a domain BOUND,
#     not free thrust: the ladder still buys every module at catalog
#     mass. 3 was the PHYS-10 bookkeeping choice that made a 200 t probe
#     UNLIFTABLE from Earth (T = 3*4.44 MN / (300 t * g_E) at the fill
#     margin -- the honest ticket refused, 3739 too_heavy_to_lift in the
#     night-24 real-universe run): real launch clusters are exactly how
#     actual rockets lift such masses off Earth.
ENGINE_CLUSTER_MAX = 30


def ascent_k_factor(twr: float, k_base: float = ASCENT_K_BASE) -> float:
    """Mean gravity-facing component of the burn program for thrust-to-weight T.

    T >= 1: the calibrated gravity-turn (ascent, K ~ 0.2) or descent
    (landing, K ~ 0.25) family. T < 1: the program must stay steeper to keep
    climbing / from slamming down, K blends linearly toward the hover ceiling
    (K -> T as T drops: at the blend point all thrust fights gravity).
    """
    if twr >= 1.0:
        return k_base
    return min(twr, k_base + ASCENT_K_HOVER_SLOPE * (1.0 - twr))


def gravity_loss_dv_ms(
    v_orb_ms: float,
    m_ignition_kg: float,
    thrust_n: float,
    g_ms2: float,
    k_base: float = ASCENT_K_BASE,
    max_mult: float = ASCENT_DV_MAX_MULT,
) -> float:
    """Honest Meshchersky surface burn (PHYS stage 9/10, spec §8/§11.2).

    The burn must BUY the circular orbital speed on top of gravity losses
    priced from the craft's REAL stack (mass at ignition, engine thrust, local
    gravity) -- not from a blind constant. dv = v_orb*T/(T-K(K_base)) where
    T = F/(m0*g) and t = dv*m0/F is the burn duration the gravity tax
    integrates over (t = dv*m0/F is linear in dv, hence the closed form).
    Ascent uses k_base = ASCENT_K_BASE; powered landing uses LANDING_K_BASE.

    Returns math.inf when the burn is refused: K(T) >= T (no program of this
    class works) or the honest multiplier would exceed `max_mult` (the
    program-class fiction ceiling). Drag is NOT modelled (the sim has no
    atmosphere yet -- class-C, documented); the rotation bonus of the launch
    site is neglected (conservative).
    """
    if v_orb_ms <= 0.0 or m_ignition_kg <= 0.0 or thrust_n <= 0.0 or g_ms2 <= 0.0:
        return math.inf
    twr = thrust_n / (m_ignition_kg * g_ms2)
    k = ascent_k_factor(twr, k_base)
    if twr <= k:
        return math.inf
    mult = twr / (twr - k)
    if mult > max_mult:
        return math.inf
    return v_orb_ms * mult


def ascent_dv_ms(
    v_orb_ms: float, m_ignition_kg: float, thrust_n: float, g_ms2: float
) -> float:
    """Honest Meshchersky ASCENT (surface -> orbit). See gravity_loss_dv_ms."""
    return gravity_loss_dv_ms(
        v_orb_ms, m_ignition_kg, thrust_n, g_ms2, ASCENT_K_BASE, ASCENT_DV_MAX_MULT
    )


def landing_dv_ms(
    v_orb_ms: float, m_ignition_kg: float, thrust_n: float, g_ms2: float
) -> float:
    """Honest powered LANDING (orbit -> surface), PHYS stage 10.

    Same gravity-loss family as the ascent with the descent calibration
    (LANDING_K_BASE): the burn is impulsive (class-C) but its duration is
    real, and while it lasts gravity works AGAINST the deceleration. The old
    "1.0 x v_orb" was the T->infinity ideal -- optimistic, not conservative
    (honesty audit 2026-12-07). Returns math.inf when even a nominally flown
    descent program cannot arrest the fall (T <= K(T) or the honest
    multiplier would exceed LANDING_DV_MAX_MULT).
    """
    return gravity_loss_dv_ms(
        v_orb_ms, m_ignition_kg, thrust_n, g_ms2, LANDING_K_BASE, LANDING_DV_MAX_MULT
    )


def safe_fill_cap_kg(
    dry_hold_kg: float, thrust_n: float, g_ms2: float
) -> float:
    """Max propellant content a surface stack can still LIFT (fuel line).

    PHYS stage 10: the tank is topped up to T = ASCENT_TWR_FILL_MIN on the
    ignition stack (dry + hold + fuel). Returns the max FUEL kg (not the
    stack mass); 0.0 when even the dry+hold stack misses the margin (nothing
    may be added -- the craft is already at or past its liftoff limit).
    """
    if thrust_n <= 0.0 or g_ms2 <= 0.0 or dry_hold_kg < 0.0:
        return 0.0
    return max(0.0, thrust_n / (ASCENT_TWR_FILL_MIN * g_ms2) - dry_hold_kg)


def surface_burn_ticket(
    final_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms: float,
    stages: int,
    phase: str = "ascent",
) -> tuple[float, float] | None:
    """Fixed-point ticket (dv_ms, fuel_kg) of a surface burn (PHYS stage 10).

    Prices the STANDARD burn the way the drone hop plan does (PHYS stage 9):
    the craft loads exactly what the burn needs (pool = ticket, final mass =
    `final_mass_kg` = dry + hold), so the price is INDEPENDENT of the pilot's
    current tank state and menus stay stable. The honest dv depends on the
    loaded pool (heavier stack -> lower T -> bigger gravity losses), the pool
    on the dv; monotone in both -> converged by iteration to float precision.
    Refusals come back as None: "ascent" -> too_heavy_to_lift (TWR cannot
    climb / program-class cap), "landing" -> the descent cannot arrest the
    fall. The fuel side is the STAGED inverse (PHYS stage 4): the stack sheds
    spent modules during the burn exactly as it does on a hop.

    Performance (N36, instructions #35 -- the bot's own _surface_ticket
    precedent): a bounded memo on the COMPLETE argument tuple. The function
    is pure (a fixed-point of the module's own pure pricing calls, no rng,
    no state) and the OBSERVATION re-asks the same questions every decide
    round -- measured on the owner's sim (seed 42, the mining era): 85% of
    the calls repeat a key that a previous round already priced (~4.3 ms per
    miss; 3 tickets per ship per round ride the kernel's own telemetry).
    The result (including the None refusal, via the sentinel) is the
    identical object the fixed point would return: bit-identical.
    """
    key = (final_mass_kg, v_orb_ms, thrust_n, g_ms2, ue_ms, stages, phase)
    hit = _TICKET_CACHE.get(key, _TICKET_MISS)
    if hit is not _TICKET_MISS:
        return hit
    result = _surface_burn_ticket_compute(
        final_mass_kg, v_orb_ms, thrust_n, g_ms2, ue_ms, stages, phase
    )
    if len(_TICKET_CACHE) >= _TICKET_CACHE_MAX:
        _TICKET_CACHE.clear()
    _TICKET_CACHE[key] = result
    return result


_TICKET_CACHE: dict[tuple, tuple[float, float] | None] = {}
_TICKET_CACHE_MAX = 200_000
_TICKET_MISS = object()


def _surface_burn_ticket_compute(
    final_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms: float,
    stages: int,
    phase: str,
) -> tuple[float, float] | None:
    """The original fixed point (the math untouched, called on a miss)."""
    dv_of = ascent_dv_ms if phase == "ascent" else landing_dv_ms
    if final_mass_kg <= 0.0:
        return None
    pool = staged_fuel_for_dv(final_mass_kg, v_orb_ms, ue_ms, stages)
    for _ in range(80):
        dv = dv_of(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2)
        if math.isinf(dv):
            return None
        new_pool = staged_fuel_for_dv(final_mass_kg, dv, ue_ms, stages)
        if math.isinf(new_pool):
            return None  # the dv is beyond any finite staged stack of this drive
        if abs(new_pool - pool) < 1e-6:
            pool = new_pool
            break
        pool = new_pool
    else:
        return None  # the fixed point did not settle: refuse (honest)
    dv = dv_of(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2)
    if math.isinf(dv):
        return None
    return (dv, pool)


def surface_burn_ticket_seq(
    final_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None = None,
    phase: str = "ascent",
) -> tuple[float, float] | None:
    """The STAGED-SEQUENTIAL surface burn ticket (night 25, owner
    directive: "staging -- combine existing technologies").

    DESIGNED stacks (per-stage families) fly the way real launch vehicles
    do: the BOTTOM stage ignites on the full attached stack, sheds, the
    next fires... The gravity-loss side is priced at the LIFTOFF stage's
    thrust on the FULL ignition mass (final + pool) -- the same
    Meshchersky closed form as surface_burn_ticket; class-C CONSERVATIVE
    for a staged program: shedding only RAISES T from the liftoff T
    (mass falls faster than thrust), so pricing the whole climb at the
    liftoff T pays MORE gravity loss than the true staged program -- the
    honest direction (no free dv). Refusals: T <= K(T) (the liftoff
    program cannot climb) or the sequential stack cannot buy the dv at
    any finite pool (math.inf from staged_fuel_for_dv_seq).

    The fuel side is the per-stage sequential walk with the N42 KEEP-ALL
    policy (staged_fuel_for_dv_seq(keep=(True,)*n): each stage burns its
    share on the CURRENT stack and KEEPS its structure -- the honest
    price of a probe that lands its bus at the destination; the old shed
    credit priced a launch vehicle the executor never flew, V-18).
    Uniform ships never take this path (their legacy surface_burn_ticket
    stays bit-identical).

    Performance (N37, instructions #35 -- the surface_burn_ticket
    precedent): a bounded memo on the COMPLETE argument tuple -- the
    ue-sequence AND the fuel shares ride the key exactly like `stages`
    does in the legacy ticket (fracs=None is a legal key component; the
    separate _SEQ_TICKET_MISS sentinel distinguishes an ABSENT entry
    from the None REFUSAL value). The function is pure (a fixed point of
    the module's own pure pricing calls, no rng, no state) and the
    observation prices the designed ship's ascent twice per decide
    round. The result (including the None refusal, via the sentinel) is
    the identical tuple the fixed point would return: bit-identical.
    """
    key = (final_mass_kg, v_orb_ms, thrust_n, g_ms2, ue_ms_seq, fracs, phase)
    hit = _SEQ_TICKET_CACHE.get(key, _SEQ_TICKET_MISS)
    if hit is not _SEQ_TICKET_MISS:
        return hit
    result = _surface_burn_ticket_seq_compute(
        final_mass_kg, v_orb_ms, thrust_n, g_ms2, ue_ms_seq, fracs, phase
    )
    if len(_SEQ_TICKET_CACHE) >= _SEQ_TICKET_CACHE_MAX:
        _SEQ_TICKET_CACHE.clear()
    _SEQ_TICKET_CACHE[key] = result
    return result


_SEQ_TICKET_CACHE: dict[tuple, tuple[float, float] | None] = {}
_SEQ_TICKET_CACHE_MAX = 200_000
_SEQ_TICKET_MISS = object()


def _surface_burn_ticket_seq_compute(
    final_mass_kg: float,
    v_orb_ms: float,
    thrust_n: float,
    g_ms2: float,
    ue_ms_seq: tuple[float, ...],
    fracs: tuple[float, ...] | None,
    phase: str = "ascent",
) -> tuple[float, float] | None:
    """The original fixed point (the math untouched, called on a miss)."""
    dv_of = ascent_dv_ms if phase == "ascent" else landing_dv_ms
    if final_mass_kg <= 0.0 or not ue_ms_seq or v_orb_ms <= 0.0:
        return None
    # N42 (V-18 / F-2, canon 12.2): the fuel side prices KEEP-ALL -- no
    # stage sheds its structure mid-climb. The designed probe keeps every
    # stage for the mission (Q1: the bus must stay to land at the target);
    # the execution debits each phase from its own tank and dry_kg never
    # changes, so keep-all makes price == debit == execution. The old shed
    # credit priced a launch vehicle the executor never flew (V-18).
    keep_all = (True,) * len(ue_ms_seq)
    pool = staged_fuel_for_dv_seq(
        final_mass_kg, v_orb_ms, ue_ms_seq, fracs, keep_all
    )
    if math.isinf(pool):
        return None
    for _ in range(80):
        dv = dv_of(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2)
        if math.isinf(dv):
            return None
        new_pool = staged_fuel_for_dv_seq(
            final_mass_kg, dv, ue_ms_seq, fracs, keep_all
        )
        if math.isinf(new_pool):
            return None  # the dv is beyond any finite sequential stack
        if abs(new_pool - pool) < 1e-6:
            pool = new_pool
            break
        pool = new_pool
    else:
        return None  # the fixed point did not settle: refuse (honest)
    dv = dv_of(v_orb_ms, final_mass_kg + pool, thrust_n, g_ms2)
    if math.isinf(dv):
        return None
    return (dv, pool)


def drop_tank_walk(
    core_kg: float,
    cargo_kg: float,
    n_tanks: int,
    shell_kg: float,
    tank_cap_kg: float,
    pool_kg: float,
    ue_ms: float,
    phase_dv_ms: tuple[float, ...] = (),
    burn_kg: float | None = None,
) -> dict[str, float]:
    """Burn propellant through the DROP-TANK sequence (spec §7).

    The pool fills the craft AT DEPARTURE in feed order: drop tank 1 (content
    = min(cap, pool left)), tank 2, ..., core tank. The flight burns
    `burn_kg` of that pool (default: the whole pool) THROUGH the sequence;
    the shell of a tank is SHED the moment the burn empties that tank -- a
    tank the ticket does not empty stays attached with its leftover. A shed
    leaves at the craft's own velocity: it carries no momentum, so it must
    NOT enter the rocket equation -- it only lightens the next burn (the
    same sequential rule as the ships' `staged_delta_v_kms`, PHYS stage 4).

    Returns: 'dv_ms' (total bought by the burn), 'fuel_by_phase' (list aligned
    with `phase_dv_ms` -- each phase's dv is bought in order; a burn spanning
    a phase boundary shares its fuel proportionally to the dv portions, a
    class-C split used only for the per-burn heat pricing), 'shells_shed_kg',
    'shells_left_kg' (tanks still attached).
    """
    n = max(0, int(n_tanks))
    if burn_kg is None:
        burn_kg = pool_kg
    # Fill order at departure (independent of how much will burn).
    contents: list[float] = []
    left = pool_kg
    for _ in range(n):
        c = min(tank_cap_kg, max(0.0, left))
        contents.append(c)
        left -= c
    core_content = max(0.0, left)
    m = core_kg + n * shell_kg + cargo_kg + pool_kg
    to_burn = max(0.0, min(burn_kg, pool_kg))
    dv_total = 0.0
    sheds = 0
    per_phase = [0.0] * len(phase_dv_ms)
    chunks: list[tuple[float, float]] = []  # (dv, fuel) burned, in order
    segments: list[tuple[float, bool]] = [(contents[i], True) for i in range(n)]
    segments.append((core_content, False))
    for fuel_seg, is_tank in segments:
        if to_burn <= 1e-12:
            break
        burn = min(fuel_seg, to_burn)
        if burn <= 1e-12:
            continue  # an unfilled (or already dry) segment
        if m - burn <= 0.0:
            break
        dv = ue_ms * math.log(m / (m - burn))
        chunks.append((dv, burn))
        dv_total += dv
        m -= burn
        to_burn -= burn
        if is_tank and fuel_seg - burn <= 1e-9:
            m -= shell_kg  # the emptied module drops its shell at craft velocity
            sheds += 1
    # Allocate the burned fuel to the requested phases, in order -- EXACTLY,
    # not by dv proportions: each phase consumes m*(1-e^(-dv/ue)) from the
    # current stack, crossing chunk boundaries (a tank empties mid-phase ->
    # its shell drops and the phase continues on the lighter stack). This is
    # the same telescoped algebra the legacy backward chain used; the split
    # prices the per-burn heat soak and must be audit-exact.
    if phase_dv_ms:
        m_now = core_kg + n * shell_kg + cargo_kg + pool_kg
        seg_idx = 0
        for j, dv_need in enumerate(phase_dv_ms):
            dv_left = dv_need
            while dv_left > 1e-9 and seg_idx < len(segments):
                fuel_seg, is_tank = segments[seg_idx]
                if fuel_seg <= 1e-12:
                    seg_idx += 1
                    continue
                want = m_now * (1.0 - math.exp(-dv_left / ue_ms))
                use = min(want, fuel_seg)
                if use <= 1e-12:
                    seg_idx += 1
                    continue
                per_phase[j] += use
                m_after = m_now - use
                dv_left -= ue_ms * math.log(m_now / m_after)
                m_now = m_after
                if use >= fuel_seg - 1e-9:
                    if is_tank:
                        m_now -= shell_kg
                    seg_idx += 1
    return {
        "dv_ms": dv_total,
        "fuel_by_phase": per_phase,
        "shells_shed_kg": sheds * shell_kg,
        "shells_left_kg": (n - sheds) * shell_kg,
    }


def drop_tank_fuel_for_dv(
    core_kg: float,
    cargo_kg: float,
    n_tanks: int,
    shell_kg: float,
    tank_cap_kg: float,
    dv_ms: float,
    ue_ms: float,
) -> float:
    """Minimal pool that BUYS dv_ms through the drop-tank sequence (inverse).

    Prices the STANDARD flight: the craft loads exactly what the flight burns
    (pool = ticket, dry arrival), so the plan is independent of the pilot's
    current tank state -- menus stay stable and a dispatcher can demand the
    ticket with a plain `fuel_now >= ticket` check. The forward model
    (`drop_tank_walk`, burn = pool) is monotone in the pool, so the price is
    a bisection. With zero tanks this reduces EXACTLY to the textbook
    dry-tank flight `fuel_for_dv(core+cargo, dv, ue)` (verified by test).
    math.inf = unreachable even in theory with this drive.
    """
    n = max(0, int(n_tanks))
    if dv_ms <= 0.0:
        return 0.0
    if core_kg + cargo_kg <= 0.0 or ue_ms <= 0.0:
        return math.inf
    if n == 0:
        return fuel_for_dv(core_kg + cargo_kg, dv_ms, ue_ms)
    hi = max(1.0, n * tank_cap_kg)
    for _ in range(200):
        if (
            drop_tank_walk(
                core_kg, cargo_kg, n, shell_kg, tank_cap_kg, hi, ue_ms
            )["dv_ms"]
            >= dv_ms
        ):
            break
        hi *= 2.0
    else:
        return math.inf  # no finite pool reaches dv with this drive
    lo = 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if (
            drop_tank_walk(
                core_kg, cargo_kg, n, shell_kg, tank_cap_kg, mid, ue_ms
            )["dv_ms"]
            < dv_ms
        ):
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def hop_duration_s(dist_m: float, v_ms: float, accel_ms2: float) -> float:
    """Boost-cruise-brake calendar time (exact for the 3-phase profile)."""
    d_boost = v_ms * v_ms / (2.0 * accel_ms2)
    if dist_m <= 2.0 * d_boost:
        return 2.0 * math.sqrt(dist_m / accel_ms2)
    return 2.0 * (v_ms / accel_ms2) + (dist_m - 2.0 * d_boost) / v_ms


__all__ = [
    "ASCENT_DV_MAX_MULT",
    "ASCENT_K_BASE",
    "ASCENT_K_HOVER_SLOPE",
    "ASCENT_TWR_FILL_MIN",
    "BUS_WEAR_PER_DV_KMS",
    "CHILD_FUEL_SHARE",
    "CRUISE_CAP_MS",
    "CRUISE_INTRA_MS",
    "DEFAULT_ENGINE",
    "ENGINES",
    "ENGINE_CLUSTER_MAX",
    "ENGINE_FAIL_FRACTION",
    "FUEL_CAP_KG",
    "HOLD_CAP_KG",
    "LANDING_DV_MAX_MULT",
    "LANDING_K_BASE",
    "LANDING_K_HOVER_SLOPE",
    "REACTOR_FAIL_FRACTION",
    "REACTOR_LOSS_MAX",
    "REACTOR_RATED_S",
    "SAIL_FAMILY",
    "SHIP_DRY_KG",
    "UE_LOSS_MAX",
    "Engine",
    "ascent_dv_ms",
    "ascent_k_factor",
    "burn_time_s",
    "drop_tank_fuel_for_dv",
    "drop_tank_walk",
    "engine",
    "family_defect_factor",
    "fuel_for_dv",
    "gravity_loss_dv_ms",
    "hop_duration_s",
    "landing_dv_ms",
    "normalize_fuel_fracs",
    "reactor_alive_blocks",
    "reactor_bank_chain",
    "reactor_bank_seconds",
    "reactor_bank_transit",
    "reactor_power_factor",
    "reactor_supply_w",
    "safe_fill_cap_kg",
    "stage_fuel_shares",
    "staged_delta_v_kms",
    "staged_delta_v_seq_kms",
    "staged_fuel_for_dv",
    "staged_fuel_for_dv_seq",
    "surface_burn_ticket",
    "ue_degradation_factor",
]
