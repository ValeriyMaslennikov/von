"""PHASE 7 deeper: the staged ISRU production chain (owner-gated VON_PROD_CHAIN).

instructions.md §26 PHASE 7 items this module closes: "переработка",
"производство материалов", "компоненты", "электроника", "оборудование",
"ремонт" and "воспроизводство производственных мощностей".

The honest industrial chain inside the replicator bay (ONE plant, ONE wear
ledger -- engineering/quality.py):

    ore --refine--> feedstock --smelt (per-material extraction)--> materials
        --fabricate--> spare parts / industrial rigs

Physical model (class-B values, conservative mid-range):

- REFINING: raw ore -> refined feedstock. Yield = the crust's geology purity
  (the PHASE 6 age classes): the mass the yield removes IS the slag --
  refining IS purification, one fact feeding two ledgers. Slag is jettisoned
  overboard immediately (hold_kg drops by exactly the slag; the bay never
  stores inert bulk).
- SMELTING: one TARGET material per pass. Real primary extraction is
  selective (magnetic/electrostatic separation, ilmenite reduction,
  carbothermic/electrolytic cells), not bulk alchemy: the pass consumes
  feedstock at the element's crustal mass fraction, yields the metal, and
  RETURNS THE TAILINGS to the feedstock stock (the other refined oxides are
  still feed -- only the fused slag ~2% of the pass leaves the ship).
- FABRICATION: named spare parts from a materials mix at the production
  waste factor of the CURRENT plant wear (quality.py); plant wear accrues
  per printed kg exactly as it does per printed child.
- ELECTRONICS: a wafer line (Si-monocrystal + Copper). Copper is TRACE
  in regolith (7 ppm, the Apollo 17 measured average -- V-15 closed,
  2026-12-28): fresh mining barely yields it, so packaged electronics is
  the scarce industrial resource, and the honest supply is RECYCLING dead
  hardware (alloy_scrap credits the exact measured composition) -- that is
  what makes panel/board repair a real economy.
- POWER PACING: the chain rate is the array power at the LOCAL flux
  (700 m2 x eta 0.32 x 1361 W/m2 x L / a^2, scaled with the ship's dry
  mass, degraded by panel_health -- the same honest pacing the p-smelter
  uses) divided by the stage's specific energy. Farther from the star =
  slower industry; an aged array refines slower; more rigs = more parallel
  lines.
- CAPACITY REPRODUCTION: an industrial rig (kind "smelter_rig") multiplies
  the chain throughput. Rigs are fabricated goods -- reproducing the
  production capacity is itself a production act (PHASE 7 "воспроизводство
  производственных мощностей").

CARGO PARTITIONS: the hold stays ONE mass ledger (burns price hold_kg; that
frozen contract is untouched). The chain tracks which portion of the hold is
ore / feedstock / materials / spares in ``Ship.chain_stocks``. Every hold
consumer drains the partitions ORE-FIRST through ``rebalance_after_take``
(a strict no-op unless the ship actually carries chain stock -- with the
owner gate closed the split is never created, so the golden slice and every
historical test path are byte-identical).

Determinism: pure arithmetic; no draws, no wall clocks (I-3/I-5); the only
randomness in the chain's reach is the pre-existing bench acceptance fire.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

# Owner gate (PHASE 7 deeper): flip per run via VON_PROD_CHAIN=1.
from vnp_sim.core.si import DECIDE_EVERY_TICKS, TICK_SECONDS
from vnp_sim.engineering.quality import (
    BUILD_WEAR_PER_CHILD,
    production_waste_factor,
)
from vnp_sim.universe.propulsion import reactor_supply_w

PROD_CHAIN: bool = os.environ.get("VON_PROD_CHAIN", "0") == "1"

# --- refining: ore -> feedstock ---------------------------------------------
# The refined feedstock is CLEAN (the refinement removed the impurities --
# that is what the yield loss physically is), so chain-fabricated parts carry
# this lot purity; emergency parts machined straight from raw ore keep the
# crust's own geology purity (quality.geology_purity).
REFINED_PURITY = 0.95
REFINE_J_PER_KG = 2.5e6  # beneficiation + melt, class-B conservative

# --- smelting: feedstock -> ONE target material per pass ---------------------
SMELT_SLAG_FRACTION = 0.02  # fused losses of one extraction pass
# Specific energy of PRIMARY extraction per kg of product. V-14 CLOSED
# (TZ-PHYSICAL-ENGINEERING-REALISM §7.5, 2026-12-28): every value carries a
# sourced band (see the master doc §8 bibliography). Real order:
# Fe < Cu < Al ~= Si < Ti ~= SiC (the old comment's claimed "Fe < Al < Cu"
# was inverted vs reality -- Al 47-54 > Cu 9.3-12.8 MJ/kg).
#   Steel-304  9  MJ/kg -- electric DRI/EAF-class steelmaking 8-12 MJ/kg
#   Al-6061-T6 50 MJ/kg -- Hall-Heroult electrolysis 13-15 kWh/kg = 47-54
#               MJ/kg (AIChE J. 2024 doi:10.1002/ep.70004; ClimateCost
#               13-16 MWh/t); the OLD 20 MJ/kg was BELOW the thermodynamic
#               minimum (~45 MJ/kg) -- the registered V-14 violation.
#   Copper     12 MJ/kg -- anode smelting 9.3-12.8 MJ/kg (Koppelaar & Kool
#               2016, doi:10.1007/s41247-016-0012-x); top of band.
#   Si-mono    55 MJ/kg -- metallurgical Si 36-47 MJ/kg + Czochralski mono
#               growth (Rakhimov 2026, doi:10.1016/j....; in band).
#   Ti-6Al-4V  60 MJ/kg -- Kroll-route 30-60 MJ/kg; top of band (conservative).
#   SiC-ceram  60 MJ/kg -- Acheson furnace 23-42 MJ/kg (11.6 MWh/t LCOSiC;
#               EU OJ L247/1997: ESK plant 6.3-7.1 kWh/kg) + ceramic sinter
#               allowance ~18 MJ/kg (class-B) = 60; the old 120 had no source
#               and sat 2-4x above any sourced band.
#   Glass      6  MJ/kg -- borosilicate melt 3-8 MJ/kg (class-B band, kept).
SMELT_E_J_PER_KG = {
    "Steel-304": 9.0e6,
    "Al-6061-T6": 50.0e6,
    "Copper-C110": 12.0e6,
    "Si-monocrystal": 55.0e6,
    "Ti-6Al-4V": 60.0e6,
    "SiC-ceramic": 60.0e6,
    "Glass-borosilicate": 6.0e6,
}
# Crustal mass fraction available as THAT material from refined feedstock
# (lunar-regolith analog). V-15 CLOSED (TZ-PHYSICAL-ENGINEERING-REALISM
# §7.6, 2026-12-28): trace elements now carry MEASURED Apollo values, not
# design-premise numbers.
#   Copper-C110 7.0e-6  -- Apollo 17 drive tube 73001/2 average Cu 7 ppm
#               (Neuman et al. 2025 / Broussard et al. 2025 GCA,
#               doi:10.1016/j.gca.2025.06.0XX); the old 1.5 g/kg was
#               50-300x the real abundance (the registered V-15 violation,
#               previously a stated design premise of the electronics
#               economy). Copper now honestly comes from RECYCLING dead
#               hardware (alloy_scrap credits the exact composition).
#   SiC-ceramic 3.0e-5   -- carbon-limited: Apollo soils average C
#               124+-45 ppm (Zhong et al. 2025, NatComms, s41467-025-58865);
#               SiC is 30% carbon by mass -> the ceiling at 100% conversion
#               is 4.1e-4; 30 ppm is the conservative realized share.
#               The old 0.003 needed 900+ ppm of carbon that regolith
#               does not have.
#   The rest are in the measured lunar bands already (FeO 10-22% -> Fe
#   8-17%; Al2O3 13-26% -> Al 7-14%; SiO2 40-50% -> Si 19-24% (kept
#   conservative at 0.16); TiO2 2-4% average -> Ti 1.2-2.4%;
#   agglutinates/glass 30-70% in mature soils (kept at 0.05).
#   Glass-borosilicate 0.05 is a Class-C PROXY, stated on the spot (TZ
#   62.9): the value prices the melt's yield from ordinary crust glass
#   and ASSUMES the borosilicate flux -- B is ~1 ppm crustal and the
#   sim's geology carries NO boron carrier today. A parcel that BOOKS a
#   real B2O3 flux mass (the additive composition-book row
#   refinery.B2O3_FLUX_KEY, GEO-12 slice 2) raises the glass smelt's
#   fraction stoichiometrically (refinery.smelt_mix); the unbooked share
#   keeps THIS proxy verbatim -- never masked, never silently re-tuned.
CRUST_FRACTION = {
    "Steel-304": 0.12,
    "Al-6061-T6": 0.07,
    "Copper-C110": 7.0e-6,
    "Si-monocrystal": 0.16,
    "Ti-6Al-4V": 0.012,
    "SiC-ceramic": 3.0e-5,
    "Glass-borosilicate": 0.05,
}
# Regolith carries no organics: polymers are NOT producible from rock (an
# honest gap -- parts specs below avoid PEEK on purpose).
NON_PRODUCIBLE = ("PEEK-polymer",)

# --- propellant synthesis: ore -> working fluid (V-13, 2026-12-28) ------------
# The single source of the SPECIFIC ENERGY of turning mined rock into the
# fleets' propellant (LH2-class chemistry: water electrolysis + cryogenic
# liquefaction). Every conversion path (the rover's depot refuel, the
# onboard p-smelter, the recall fuel line) pays THIS number -- the old
# fleet had a 1000x internal divergence (0.02 kWh/kg rover vs an implied
# ~20 kWh/kg ship rate with no ledger at all).
# Sourced band 50-65 kWh/kg: electrolysis thermodynamic minimum 39.4
#   kWh/kg H2 HHV (Tashie-Lewis & Niu 2021, doi:10.1016/j...S2666821121000880)
#   / real stack efficiency ~72% ~= 54.7 + liquefaction 10-13 (contemporary
#   plants 13-15 kWh/kg, Ismail 2025 doi:10.1038/s41598-025-14258-8;
#   design targets 6-7, Cardella 2017). The engineering point 60 sits in
#   the middle of the registered V-13 band, NOT tuned to any fleet outcome.
# Class-B: the mass yield (water 9:1 -> H2) is the SEPARATE open V-11
# chemistry slice (TZ-PHYSICAL-ENGINEERING-REALISM §9.1) -- this constant
# is the ENERGY side only.
PROP_SYNTH_KWH_PER_KG = 60.0
PROP_SYNTH_J_PER_KG = PROP_SYNTH_KWH_PER_KG * 3.6e6  # 216.0 MJ/kg

# --- B-3 / V-11 MASS chemistry: ore -> working fluid stoichiometry ------------
# (TZ-CORE-1-VARIANT-B §5.3, TZ-PHYSICAL-ENGINEERING-REALISM §9.1; cycle 4,
# 2026-12-35). V-13 closed the ENERGY side; this section closes the MASS side
# for every tank that NAMES its substance (components.REAGENTS). The scout
# map (night 32, journal appendix) measured the anchor facts this design
# obeys: the witness/golden fleets are UNIFORM (the implicit storable bus
# tank -- the 1:1 class-C convention below), no refine fires inside the
# witness horizon, and the views stay frozen until B-5.
#
# Stoichiometry (exact, Class-A -- the electrolysis of water):
#   2 H2O -> 2 H2 + O2 :  18.015 x 2 g water -> 2.016 x 2 g H2 + 31.998 g O2
#   per 1 kg H2: 8.903 kg water (the model's 9.1 band -> 9.0 kg) and the
#   byproduct O2 = water - H2 = 8.0 kg per kg H2 (the exact complement).
# The engine side is SEPARATE: the RS-25 burns at O/F 6.0 (PROPULSION_REALISM
# §1 -- the catalog's own row), so the electrolysis byproduct ratio (8:1)
# EXCEEDS the engine's burn ratio (6:1): a full-water electrolysis feeding a
# LOX/LH2 stage VENTS the 2 kg excess per kg H2 -- honest chemistry, pinned.
STORAGE_WATER_PER_H2_KG = 9.0  # kg water per kg H2 (the 9:1 electrolysis)
STORAGE_O2_PER_H2_KG = 8.0  # the exact byproduct complement (water - H2)
CHEM_BURN_O_F = 6.0  # RS-25 O/F (the engine-side ratio, catalog §1)

# The refusal reasons of the substance-aware synthesis (the honest
# ACTION_FAILED semantics at the four conversion seams).
SYNTH_REFUSAL_NO_WATER = "no_water_in_ore"
SYNTH_REFUSAL_NOT_MINEABLE = "substance_not_mineable"


def synth_plan(
    kind: str, crust_water_wt: float | None
) -> tuple[float, float, str] | None:
    """The ore -> propellant MASS plan for one tank substance (B-3/B-1).

    Returns ``(product_per_ore, o2_per_ore, reason)`` -- the product and
    the O2-side deliverable per ONE kg of drawn ore -- or ``None`` for a
    refusal (``reason`` in SYNTH_REFUSAL_*). ``None`` for
    ``crust_water_wt`` means the body carries NO measured chemistry
    (every legacy/test world): the pre-N26 class-C convention holds --
    the ore converts 1:1 with no byproduct, for EVERY kind (the
    registered degenerate the anchors and the whole legacy battery
    replay on).

    - "storable" (and "" -- the historical water-like default): the
      registered V-11 class-C share -- 1:1 from the ore, whatever the
      crust. Re-pricing the storable path rotates every uniform anchor
      and the N33 departure economy: an owner-gated slice, never a
      night decision.
    - "LH2" (B-1, canon §21): the STAGED chain S1-S8 of
      prop_stages.staged_plan -- the tuple's yields are the NET
      deliverables after the named stage losses (purify reject returns,
      separation gas loss, liquefaction flash; the line's chilldown and
      the slot overflow book at the SEAM). The GROSS 9:1 / 8:1
      stoichiometry (the registered constants) lives inside the module;
      the product of the eta chain is NEVER tuned back to the old 9:1
      -- the honest yields drop. A dry crust (water_wt == 0 -- measured
      sol-earth/mercury/mars, every inner basaltic draw) refuses
      SYNTH_REFUSAL_NO_WATER: hydrogen cannot be mined where the rock
      carries none (the honest ISRU geography, TZ §9.1).
    - "xenon" (or any other table substance): SYNTH_REFUSAL_NOT_MINEABLE
      -- xenon is 0.1 ppm crustal (the catalog's own note): recycling and
      transfers only, never synthesis.
    """
    if crust_water_wt is None:
        return (1.0, 0.0, "")  # the pre-N26 class-C degenerate (no chemistry)
    if kind in ("", "storable"):
        return (1.0, 0.0, "")  # V-11's registered class-C share
    if kind == "LH2":
        if crust_water_wt <= 0.0:
            return None  # SYNTH_REFUSAL_NO_WATER
        from vnp_sim.engineering.prop_stages import staged_plan

        plan = staged_plan(crust_water_wt)  # the ship line (LOX produced)
        return (plan.product_per_ore, plan.lox_per_ore, "")
    return None  # xenon and anything not mineable: SYNTH_REFUSAL_NOT_MINEABLE


def synth_refusal(kind: str, crust_water_wt: float | None) -> str:
    """The honest refusal reason a plan-less synthesis reports (or "")."""
    if kind in ("", "storable") or crust_water_wt is None:
        return ""
    if kind == "LH2":
        return "" if crust_water_wt > 0.0 else SYNTH_REFUSAL_NO_WATER
    return SYNTH_REFUSAL_NOT_MINEABLE

# --- fabrication: materials -> spare parts -----------------------------------
FAB_E_J_PER_KG = 1.5e6  # machining/printing
# V-14: electronic-grade polysilicon is 92-137 kWh/kg (Fraunhofer ISE 2025
# report on electricity for e-grade polysilicon; Tongwei 2023: 92-124;
# the old 100 MJ/kg = 27.8 kWh/kg sat ~4x below the bottom of the band).
WAFER_E_J_PER_KG = 360.0e6  # electronics: 100 kWh/kg polysilicon + wafering

# --- recycling: structural scrap -> feedstock (PHASE 10-3 item 2) ------------
# TZ-SIM-DEEPENING section 14 (formulas FIXED BEFORE code, 2026-12-15).
# Scrap skips MINING and ORE BENEFICIATION entirely (no rock comminution):
# mechanical prep of structural alloy scrap is an order of magnitude below
# the ore path (REFINE_J_PER_KG = 2.5 MJ/kg covers beneficiation + melt;
# aluminium scrap remelt runs ~0.5-0.8 MJ/kg, IAI/EAA data class). One
# CONSERVATIVE number for every structural alloy -- the sim does not know
# the stage's material composition yet (TZ-STAGE-OBJECTS will give it; the
# per-alloy upgrade is the honest next step, never an invented mix).
RECYCLE_PREP_J_PER_KG = 0.6e6
# One remelt-prep pass: dross / oxidation / contaminants. Aluminium remelt
# loss band is 2-5 % -- the conservative middle. The loss leaves the ship
# overboard (the 9.2 ledger closes through the logged event).
RECYCLE_LOSS_FRACTION = 0.03
# The recycling PROCESS gate (the PHASE 10-2 gate pattern): the fleet must
# have PROVEN the full industrial chain -- successful refine AND smelt AND
# fabricate operations, each at least PROC_CHAIN_MIN, in
# sim.chain_service_record. Same threshold class as genome.TECH_EXP_T3 = 8
# (proven practice); the 8/32 FAMILY thresholds are NOT touched.
PROC_CHAIN_MIN = 8

# Reference array facts (engineering/probe.py _REF_BUS_KG["solar"]): the
# fleet's solar farm is 700 m2 at eta 0.32 (~305 kW at 1 AU), scaled with
# the ship's dry mass and degraded by panel_health (PHYS 8).
ARRAY_AREA_REF_M2 = 700.0
ARRAY_ETA = 0.32
SHIP_DRY_REF_KG = 120_000.0

RIGS_MAX = 4  # hard bay limit on parallel industrial lines

# Spare-part specs: the METALS mix (fractions of part mass, sums to
# 1 - electronics) + the packaged-electronics share (fraction of part mass;
# consumed from the fabricated "electronics" stock as-is -- the wafer line
# already paid its losses). A part with mass None is sized from design facts
# the caller supplies (drive modules by engine family, the tank seal kit
# from the actual tank shell).
FAB_SPECS: dict[str, dict[str, Any]] = {
    "drive_module": {
        "mix": {
            "Ti-6Al-4V": 0.45,
            "SiC-ceramic": 0.20,
            "Al-6061-T6": 0.30,
            "Steel-304": 0.05,
        },
        "electronics": 0.0,
    },
    "panel_set": {
        "mix": {
            "Si-monocrystal": 0.385,
            "Al-6061-T6": 0.175,
            "Glass-borosilicate": 0.105,
            "Copper-C110": 0.035,
        },
        "electronics": 0.30,
    },
    "seal_kit": {
        "mix": {"Al-6061-T6": 0.55, "Glass-borosilicate": 0.25, "Steel-304": 0.20},
        "electronics": 0.0,
    },
    "electronics": {
        "mix": {
            "Si-monocrystal": 0.35,
            "Copper-C110": 0.30,
            "Al-6061-T6": 0.20,
            "Glass-borosilicate": 0.15,
        },
        "electronics": 0.0,  # this IS the electronics line
    },
    "smelter_rig": {
        "mix": {
            "Steel-304": 0.54,
            "SiC-ceramic": 0.225,
            "Copper-C110": 0.09,
            "Al-6061-T6": 0.045,
        },
        "electronics": 0.10,
    },
}
RIG_PART_MASS_KG = 4_000.0  # per unit dry mass of the ship
PANEL_PART_MASS_KG = 300.0  # maintenance lot of panels per unit dry mass
ELECTRONICS_PART_MASS_KG = 40.0  # one packaged avionics lot per unit dry mass


# --- cargo partitions (the hold_split helpers) -------------------------------

def ensure_stocks(ship: Any) -> dict[str, Any]:
    """Lazy-init the partition view of the hold.

    All mass the ship already carries is declared ORE (honest default: mass
    that entered the hold before the chain existed is raw feedstock). The
    invariant ``ore + feedstock + scrap + materials + spares == hold_kg`` is
    maintained by rebalance_after_take/add_ore around every hold mutation.
    """
    stocks = getattr(ship, "chain_stocks", None)
    if not stocks:
        stocks = {
            "ore": max(0.0, float(ship.hold_kg)),
            "feedstock": 0.0,
            "materials": {},
            "spares": {},
        }
        ship.chain_stocks = stocks
    return stocks


def partitions_total(stocks: dict[str, Any]) -> float:
    # Slice 7 (TZ-STAGE-OBJECTS §6.6 п.2): the per-alloy typed scrap table
    # rides the partition invariant -- recycled KNOWN alloys are hold mass
    # the same gram-for-gram as everything else.
    # GEO-12 slice 4 (TZ 62.5/62.6): the REAGENT tanks are hold mass too
    # (the acid the plant produced boards the ship) -- additive with a
    # default 0, so every pre-slice partition pin stays bit-identical.
    return (
        float(stocks.get("ore", 0.0))
        + float(stocks.get("feedstock", 0.0))
        + float(stocks.get("scrap", 0.0))
        + float(stocks.get("tailings", 0.0))
        + sum(float(v) for v in stocks.get("alloy_scrap", {}).values())
        + sum(float(v) for v in stocks.get("materials", {}).values())
        + sum(float(v) for v in stocks.get("spares", {}).values())
        + sum(float(v) for v in stocks.get("reagents", {}).values())
    )


def rebalance_after_take(ship: Any, taken_kg: float) -> None:
    """Drain the partitions ORE-FIRST after any hold_kg decrease.

    Gate closed (or the ship carries no split): a strict no-op -- the
    historical paths never create the split, the golden slice is untouched.
    Gate open: the split materializes on the FIRST hold change (everything
    aboard at that moment is declared ore) and the draw drains it honestly.
    The fresh split is seeded with the PRE-draw hold (hold + taken), so the
    invariant ``partitions == hold`` holds immediately.
    """
    stocks = getattr(ship, "chain_stocks", None)
    if not stocks:
        if not PROD_CHAIN:
            return
        taken = max(0.0, float(taken_kg))
        stocks = {
            "ore": max(0.0, float(ship.hold_kg) + taken),
            "feedstock": 0.0,
            "materials": {},
            "spares": {},
        }
        ship.chain_stocks = stocks
    left = max(0.0, float(taken_kg))
    # B-1 (canon §21.3): capture the ORE part of the take -- the parcel
    # water book drains with it (proportionally), at this ONE choke point
    # every typed ore draw goes through (the refine seams, the smelter,
    # the birth cost, the jettison, the refit, the transfers).
    _ore_take = 0.0
    for key in ("ore", "feedstock", "scrap"):
        have = float(stocks.get(key, 0.0))
        take = min(have, left)
        stocks[key] = have - take
        left -= take
        if key == "ore":
            _ore_take = take
    if _ore_take > 0.0:
        drain_ore_book(ship, _ore_take)
    # Slice 7 (TZ-STAGE-OBJECTS §6.6 п.2): the typed alloy scrap drains with
    # the scrap class -- AFTER the untyped share, BEFORE the refined
    # materials (the least-processed-first order; a typed Ti batch is still
    # scrap, just a KNOWN one). The setdefault pattern mirrors the tables
    # below (draining only what exists).
    for table in ("alloy_scrap", "materials", "spares"):
        if left <= 1e-12:
            break
        tbl = stocks.setdefault(table, {})
        for name in sorted(tbl):
            if left <= 1e-12:
                break
            have = float(tbl[name])
            take = min(have, left)
            tbl[name] = have - take
            left -= take
    # GEO-12 slice 2: the TAILINGS POND is hold mass too -- it drains
    # LAST (processed waste: every other partition goes first) and its
    # per-heap BOOKS scale with the drained share (the drain_ore_book
    # pattern -- a jettison that reaches the pond takes book mass with
    # it, never a silent heap drift).
    pond = float(stocks.get("tailings", 0.0))
    if left > 1e-12 and pond > 0.0:
        take = min(pond, left)
        stocks["tailings"] = pond - take
        left -= take
        _drain_tailings_books(ship, take / pond)
    _sanitize(stocks)


def add_ore(
    ship: Any,
    kg: float,
    book_kg: float = 0.0,
    water_kg: float = 0.0,
    water_struct_kg: float = 0.0,
    contained: dict[str, float] | None = None,
    typed_kg: float = 0.0,
    dep: dict[str, float] | None = None,
) -> None:
    """Book NEW hold mass (depot load, belt ore, refunds) as raw ore.

    Gate open: the split materializes on the first addition (the pre-add
    hold is declared ore; the new mass joins it). Gate closed: no-op.

    B-1 (canon §21.3, 2026-12-49): the optional PARCEL WATER BOOK parts
    (the booked mass and ITS water) ride the ship's hold book -- the
    parcel provenance survives the depot -> hold move. Zero defaults
    keep every legacy call site byte-identical (unbooked ore: the
    body-share fallback at the seams).

    GEO-6 (night 64): the optional STRUCTURAL water share and the
    realized COMPOSITION table ride the same books (the B-1 pattern
    extended; the smelt/refine seams read the mix, the unbooked share
    keeps the CRUST_FRACTION fallback). Zero/None defaults keep every
    pre-GEO-6 call site byte-identical.

    MFG-1 (night 75, TZ-MANUFACTURING-SYSTEM section 5.3): the optional
    DEPOSIT provenance table -- the drawn batch's per-DEPOSIT mass --
    rides the same move (the GEO-12 parcel provenance survives into the
    ship's hold; the smelt consumes it into the material batch,
    engineering/matbatch.py). None default keeps every pre-MFG-1 call
    site byte-identical.
    """
    _add_bulk(ship, kg, "ore")
    if book_kg > 0.0 or water_kg > 0.0:
        ship.hold_ore_book_kg = (
            float(getattr(ship, "hold_ore_book_kg", 0.0)) + float(book_kg)
        )
        ship.hold_ore_water_kg = (
            float(getattr(ship, "hold_ore_water_kg", 0.0)) + float(water_kg)
        )
    if water_struct_kg > 0.0:
        ship.hold_ore_water_struct_kg = (
            float(getattr(ship, "hold_ore_water_struct_kg", 0.0))
            + float(water_struct_kg)
        )
    if contained:
        tbl: dict[str, float] = getattr(ship, "hold_ore_contained_kg", None) or {}
        for mat, x in contained.items():
            tbl[mat] = max(0.0, float(tbl.get(mat, 0.0)) + max(0.0, float(x)))
        ship.hold_ore_contained_kg = tbl
    if typed_kg > 0.0:
        ship.hold_ore_typed_kg = (
            float(getattr(ship, "hold_ore_typed_kg", 0.0)) + float(typed_kg)
        )
    if dep:
        # MFG-1: the drawn batch's DEPOSIT provenance rides the move; the
        # rows are kg of the NEW ore attributable to each deposit id.
        dtbl: dict[str, float] = getattr(ship, "hold_ore_dep_kg", None) or {}
        for did, x in sorted(dep.items()):
            dtbl[did] = max(0.0, float(dtbl.get(did, 0.0)) + max(0.0, float(x)))
        ship.hold_ore_dep_kg = dtbl


def drain_ore_book(ship: Any, ore_kg: float) -> None:
    """B-1 (canon §21.3): drain the hold's parcel WATER BOOK with an ORE
    draw (proportional: the drawn kg splits the booked/unbooked shares
    exactly as the hold holds them -- the HOLD is the basis the
    propellant seams draw on, so the book drains on that basis too,
    partition or not). A no-op for an empty book -- the pre-B-1 legacy
    keeps the body-share fallback bit-identically. Called by
    rebalance_after_take (the ONE choke point of the hold draws) and by
    refine_ore's direct partition take.
    """
    book_m = float(getattr(ship, "hold_ore_book_kg", 0.0) or 0.0)
    book_w = float(getattr(ship, "hold_ore_water_kg", 0.0) or 0.0)
    hold_pre = float(getattr(ship, "hold_kg", 0.0) or 0.0) + float(ore_kg)
    if ore_kg <= 0.0 or hold_pre <= 0.0:
        return
    frac = min(1.0, float(ore_kg) / hold_pre)
    # MFG-1 (night 75, TZ 5.3): the DEPOSIT provenance book drains at the
    # SAME choke point, the same fraction -- the drawn ore's deposit
    # attribution leaves with the mass (a plain hold take takes the
    # provenance overboard with the ore; the consumer seams re-book what
    # they carry forward into batches). It drains FIRST, UNCONDITIONALLY:
    # it is provenance of the ORE MASS itself, not of the parcel WATER
    # book -- a dry typed world (an empty water book) still carries its
    # deposit rows, and they must not linger on mass that left the ship.
    _dep = getattr(ship, "hold_ore_dep_kg", None) or {}
    if _dep:
        for did in sorted(_dep):
            _dep[did] = max(0.0, float(_dep[did]) * (1.0 - frac))
        for did in [d for d, v in _dep.items() if v <= 1e-12]:
            _dep.pop(did, None)
    if book_m <= 0.0:
        # an empty parcel WATER book: the water-class books stay empty
        # and the drain above already did the provenance's own work.
        return
    ship.hold_ore_book_kg = max(0.0, book_m - book_m * frac)
    ship.hold_ore_water_kg = max(0.0, book_w - book_w * frac)
    # GEO-6 (night 64): the typed books drain at the SAME choke point,
    # the same fraction -- the composition table rides the TYPED mass
    # basis (its own book), the structural water rides the water book.
    # The drawn content goes overboard with the ore (the consumer seams
    # re-book what they carry forward; a plain hold take leaves the ship).
    _tbl = getattr(ship, "hold_ore_contained_kg", None) or {}
    if _tbl:
        for mat in sorted(_tbl):
            _tbl[mat] = max(0.0, float(_tbl[mat]) * (1.0 - frac))
        for mat in [m for m, v in _tbl.items() if v <= 1e-12]:
            _tbl.pop(mat, None)
    _typed = float(getattr(ship, "hold_ore_typed_kg", 0.0) or 0.0)
    if _typed > 0.0:
        ship.hold_ore_typed_kg = max(0.0, _typed * (1.0 - frac))
    _struct = float(getattr(ship, "hold_ore_water_struct_kg", 0.0) or 0.0)
    if _struct > 0.0:
        ship.hold_ore_water_struct_kg = max(0.0, _struct * (1.0 - frac))


def hold_ore_water_share(ship: Any, body_share: float | None) -> float | None:
    """B-1 (canon §21.3): the hold's ore-mix effective water share.

    The booked parcel mass carries ITS OWN per-cell share; the UNBOOKED
    ore (legacy seeds, pre-slice saves, birth refunds) keeps the body's
    registered share -- the documented fallback. The basis is the HOLD
    itself (the mass the propellant seams actually draw as ore) -- the
    read is INDEPENDENT of the PROD_CHAIN partition gate: the parcel
    provenance is live at the hold seams in every configuration (the
    2026-12-49 follow-up to the core party; before it the read required
    the partition and the default-gate scenes fell back to the body
    mean). Returns ``body_share`` unchanged for an empty book or an
    empty hold (the legacy read, the pre-B-1 seams' exact semantics);
    None passes through None (the unmeasured degenerate never reads a
    share at all).
    """
    if body_share is None:
        return None
    book_m = float(getattr(ship, "hold_ore_book_kg", 0.0) or 0.0)
    book_w = float(getattr(ship, "hold_ore_water_kg", 0.0) or 0.0)
    basis = float(getattr(ship, "hold_kg", 0.0) or 0.0)
    if basis <= 0.0 or book_m <= 0.0:
        return body_share
    unbooked = max(0.0, basis - book_m)
    return min(1.0, (book_w + unbooked * float(body_share)) / basis)


def hold_ore_struct_share(ship: Any) -> float:
    """GEO-6: the booked water's STRUCTURAL share of the hold's ore mix.

    The fraction of the BOOKED parcel water that is mineral-bound (the
    dehydration premium's basis at the ship seams); 0.0 for an empty
    book or unknown crust water -- the unbooked share's mineral state
    is never invented. Reads the book INDEPENDENT of the PROD_CHAIN
    partition gate (the hold_ore_water_share convention).
    """
    book_w = float(getattr(ship, "hold_ore_water_kg", 0.0) or 0.0)
    if book_w <= 1e-12:
        return 0.0
    struct = float(getattr(ship, "hold_ore_water_struct_kg", 0.0) or 0.0)
    return min(1.0, max(0.0, struct / book_w))


# --- GEO-12 slice 2: the tailings pond (the per-heap book store) ------------


def tailings_store(ship: Any) -> dict[str, dict[str, Any]]:
    """The ship's per-heap TAILINGS BOOK store (the pond's composition
    authority, TZ 62.7).

    Additive ship attribute (the o2_vented_kg 3-R pattern: pre-slice
    pickles resume without it -- getattr-safe, first touch creates it).
    Each entry is one heap's JSON-safe ``TailingsBook.to_dict()`` row;
    the store's ``tailings_kg`` sum IS the ``tailings`` partition of
    ``chain_stocks`` (the pinned identity -- the books describe the
    pond mass exactly, never more)."""
    store = getattr(ship, "tailings_heaps", None)
    if not isinstance(store, dict):
        store = {}
        ship.tailings_heaps = store
    return store


def store_tailings_heap(ship: Any, book: Mapping[str, Any]) -> str:
    """File one heap book into the store; returns the heap id.

    A colliding id (two smelts of the same material at the same tick)
    gets a deterministic ``#n`` suffix -- ids never overwrite."""
    store = tailings_store(ship)
    heap_id = str(book["heap_id"])
    if heap_id in store:
        n = 2
        while f"{heap_id}#{n}" in store:
            n += 1
        heap_id = f"{heap_id}#{n}"
        book = dict(book)
        book["heap_id"] = heap_id
    store[heap_id] = dict(book)
    return heap_id


def drop_tailings_heap(ship: Any, heap_id: str) -> dict[str, Any] | None:
    """Remove one heap book from the store (the re-mill consumed it);
    None when the id is unknown."""
    store = tailings_store(ship)
    return store.pop(str(heap_id), None)


def _drain_tailings_books(ship: Any, frac: float) -> None:
    """Scale every heap book by a pond draw's share (the jettison path).

    Linear scaling keeps each book's own balance exact to BALANCE_EPS
    (every stream field scales by the same factor) and the rebuild goes
    through ``TailingsBook.from_dict`` -- the same tamper-refusing
    validation the loads use; a heap that will not balance never
    re-enters the store. A no-op on an empty store (the legacy paths)."""
    if not (0.0 < float(frac) < 1.0):
        return
    store = tailings_store(ship)
    if not store:
        return
    from vnp_sim.engineering.tailings import BALANCE_EPS, TailingsBook

    scale = 1.0 - float(frac)
    for heap_id in sorted(store):
        d = dict(store[heap_id])
        d["source_batch_kg"] = float(d["source_batch_kg"]) * scale
        d["first_pass_yield_kg"] = float(d["first_pass_yield_kg"]) * scale
        d["tailings_kg"] = float(d["tailings_kg"]) * scale
        d["residual_content"] = {
            str(m): float(v) * scale for m, v in dict(d["residual_content"]).items()
        }
        d["residual_water_kg"] = float(d["residual_water_kg"]) * scale
        d["gangue_kg"] = float(d["gangue_kg"]) * scale
        d["grade_residual_wt"] = float(d["grade_residual_wt"])
        try:
            book = TailingsBook.from_dict(d)
        except ValueError:
            # a scaled book that will not close to 1e-9: refuse the
            # drain rather than corrupt the store (the honest guard;
            # linear scaling of finite masses stays far inside eps).
            continue
        if book.tailings_kg <= BALANCE_EPS:
            store.pop(heap_id, None)
        else:
            store[heap_id] = book.to_dict()


def add_scrap(ship: Any, kg: float) -> None:
    """Book RECYCLED STRUCTURE mass as SCRAP (PHASE 10-3 item 2, fix V-1).

    `recycle_stage` demounts a stack stage into the hold: that mass is
    structural ALLOY, not rock -- the honest stock TYPE is scrap (a fact,
    not knowledge: the mass was always alloy; what the fleet must PROVE is
    the process that USES it -- the recycling gate, TZ section 14 item 5).
    Before this booking the recycled mass sat OUTSIDE the partition view
    (the V-1 drift: the invariant ``partitions == hold`` broke and the
    structure could never be re-smelted).

    Mirror of add_ore: gate open -- the split materializes on the first
    addition (the PRE-add hold is declared ore, the new mass is scrap);
    gate closed -- strict no-op (every historical path byte-identical).
    """
    _add_bulk(ship, kg, "scrap")


def _add_bulk(ship: Any, kg: float, kind: str) -> None:
    """Common booking of new hold mass as `kind` (add_ore / add_scrap)."""
    stocks = getattr(ship, "chain_stocks", None)
    if not stocks:
        if not PROD_CHAIN:
            return
        added = max(0.0, float(kg))
        stocks = {
            "ore": max(0.0, float(ship.hold_kg) - added),
            "feedstock": 0.0,
            "materials": {},
            "spares": {},
        }
        ship.chain_stocks = stocks
    stocks[kind] = max(0.0, float(stocks.get(kind, 0.0)) + max(0.0, float(kg)))
    _sanitize(stocks)


def add_alloy_scrap(
    ship: Any, per_material_kg: dict[str, float], mixed_kg: float
) -> None:
    """Book a demounted DESIGNED stage per-alloy (TZ-STAGE-OBJECTS §6.6 п.2).

    The slice-7 companion of add_scrap: `per_material_kg` carries the
    stage's KNOWN clean-alloy shares (the composition from
    stages.stage_composition) into the typed `alloy_scrap` table; the
    mixed share (the separation mechanism + the tank's feed/insulation
    + the bus remainder -- never clean alloy) rides the UNTYPED `scrap`
    slot exactly like the pre-slice path (the crust-diluted conservative
    route). The partition invariant keeps closing gram-for-gram:
    ore + feedstock + scrap + alloy_scrap + materials + spares == hold.

    The same gate discipline as _add_bulk: gate closed / no split yet --
    a strict no-op (the mass is in the hold either way; every historical
    path byte-identical). Gate open -- the split materializes on this
    first addition (the PRE-add hold is declared ore), the new mass
    books as scrap.
    """
    stocks = getattr(ship, "chain_stocks", None)
    if not stocks:
        if not PROD_CHAIN:
            return
        added = sum(max(0.0, float(v)) for v in per_material_kg.values()) + max(
            0.0, float(mixed_kg)
        )
        stocks = {
            "ore": max(0.0, float(ship.hold_kg) - added),
            "feedstock": 0.0,
            "materials": {},
            "spares": {},
        }
        ship.chain_stocks = stocks
    tbl = stocks.setdefault("alloy_scrap", {})
    for mat, kg in per_material_kg.items():
        tbl[mat] = max(0.0, float(tbl.get(mat, 0.0)) + max(0.0, float(kg)))
    stocks["scrap"] = max(
        0.0, float(stocks.get("scrap", 0.0)) + max(0.0, float(mixed_kg))
    )
    _sanitize(stocks)


def remelt_prep_j_per_kg(material: str) -> float:
    """Specific remelt-prep energy of ONE KNOWN alloy (TZ-STAGE-OBJECTS §6.6 п.4).

    Class-B derivation from the EXISTING tables, zero new constants:
    the ratio of PRIMARY extraction energies (SMELT_E_J_PER_KG) is the
    proxy for remelt difficulty -- the Al scrap-prep number the fleet
    already pays (RECYCLE_PREP_J_PER_KG, the IAI/EAA class) scales UP by
    the alloy's primary-energy ratio, floored at unity so NO alloy gets
    cheaper than the Al base (V-14 sourcing, 2026-12-28: Steel 0.6,
    Cu 0.6, Si 0.66, Ti 0.72, SiC 0.72 MJ/kg at Al 50 MJ/kg -- N31-C:
    the pre-V-14 example list was internally inconsistent). Honest
    registration: the proxy UNDERSTATES the measured remelt bands (Ti
    VAR ~1-5, SiC re-sinter ~2-5, EAF steel scrap ~0.4-0.8 MJ/kg) --
    the conservative-in-favor-of-the-probes direction, registered
    class-C in TZ-PHYSICAL-ENGINEERING-REALISM.
    """
    al = SMELT_E_J_PER_KG["Al-6061-T6"]
    ratio = SMELT_E_J_PER_KG[material] / al if material in SMELT_E_J_PER_KG else 1.0
    return RECYCLE_PREP_J_PER_KG * max(1.0, ratio)


def _sanitize(stocks: dict[str, Any]) -> None:
    """Drop zero entries; keep the dict JSON-stable for the observation."""
    for key in ("ore", "feedstock", "scrap", "tailings"):
        if float(stocks.get(key, 0.0)) < 1e-9:
            stocks[key] = 0.0
    for table in ("alloy_scrap", "materials", "spares"):
        tbl = stocks.setdefault(table, {})
        for name in [n for n, v in tbl.items() if float(v) < 1e-9]:
            del tbl[name]


def recycling_proven(record: Any) -> bool:
    """The recycling PROCESS gate (TZ-SIM-DEEPENING section 14, item 5).

    Open only when the fleet has proven the FULL industrial chain: the
    successful-operation ledger ``chain_service_record`` shows refine,
    smelt and fabricate EACH at PROC_CHAIN_MIN. Refusals never record
    (the ledger grows only at the success stamps), so the gate reads what
    the industry actually did. getattr-safe: pre-slice states (no ledger)
    read an empty dict -- nothing was counted before the slice existed,
    the honest resume invents no age.
    """
    rec = record if isinstance(record, dict) else {}
    return all(
        int(rec.get(op, 0)) >= PROC_CHAIN_MIN
        for op in ("refine", "smelt", "fabricate")
    )


def electronics_proven(record: Any) -> bool:
    """The ELECTRONICS (wafer line) PROCESS gate (TZ-SIM-DEEPENING §15).

    The second discoverable production process (variant A, program stage 4,
    after the recycling gate of section 14): the wafer line -- crystal
    pulling + lithography, 360 MJ/kg (V-14: electronic-grade polysilicon
    92-137 kWh/kg, Fraunhofer ISE 2025/Tongwei 2023; the old 100 MJ/kg
    figure sat ~4x below the band), the most demanding industrial pass
    aboard -- opens only when the fleet PROVED precision-fabrication
    practice: ``chain_service_record["fabricate"] >= PROC_CHAIN_MIN``
    successful fabricate operations (the same proven-practice threshold
    class as the recycling gate; the 8/32 FAMILY thresholds are NOT
    touched). Successful prints of the MECHANICAL kinds (seal_kit,
    drive_module -- no electronics share) accrue the same ledger: precision
    machining is the predecessor of precision electronics, the same bench
    practice. Refusals never record. getattr-safe: pre-slice states (no
    ledger) read an empty dict -- the line closed, the honest resume
    invents no age.
    """
    rec = record if isinstance(record, dict) else {}
    return int(rec.get("fabricate", 0)) >= PROC_CHAIN_MIN


def rover_process_proven(record: Any) -> bool:
    """The ROVER (machine-building line) PROCESS gate (TZ-SIM-DEEPENING §19).

    The third discoverable production process (variant A, program stage 4,
    after the recycling gate of section 14 and the wafer line of section
    15): the replicator bay assembles a 6-t ROVER -- the heaviest machine
    the bay can build -- only when the fleet PROVED machine-building
    practice: ``chain_service_record["fabricate"] >= PROC_CHAIN_MIN``
    successful fabricate operations (the SAME threshold class as the
    recycling and wafer-line gates; no new numbers, the 8/32 FAMILY
    thresholds untouched). Precision machining precedes machine-building:
    the bay that never printed a drive module does not print a rover.
    Refusals never record. getattr-safe: pre-slice states (no ledger) read
    an empty dict -- the line closed, the honest resume invents no age.
    The gate covers ONLY the fabrication branch of the rover path (no hull
    spare left): deploying a hull-budget spare is NOT production work (the
    factory's practice at the probe's assembly) -- the birth guarantee
    (owner decision 2026-12-07) is preserved word-for-word.
    """
    rec = record if isinstance(record, dict) else {}
    return int(rec.get("fabricate", 0)) >= PROC_CHAIN_MIN


def rover_fab_energy_j() -> float:
    """Machine energy of ONE rover build (TZ-SIM-DEEPENING §19 п.2).

    Class-B anchor WITHOUT invented numbers: the heavy-machinery reference
    ``fab_energy_j("drive_module", DRONE_TOTAL_DRY_KG)`` -- machining at
    FAB_E_J_PER_KG plus the drive_module's packaged-electronics share at
    WAFER_E_J_PER_KG, taken over the rover's whole dry mass (the rover is
    a machine of the same class as the drive module: motors, a computer,
    a manipulator). The bay-throughput pacing divides by the same mass
    (J/kg), so the budget check is mass-shaped like every other action.
    """
    from vnp_sim.engineering.drone import DRONE_TOTAL_DRY_KG

    return fab_energy_j("drive_module", DRONE_TOTAL_DRY_KG)


# --- power pacing -------------------------------------------------------------

def chain_power_w(ship: Any, flux_w_m2: float) -> float:
    """Array+reactor power available to the industrial line at the LOCAL flux.

    PHASE 10-4 (TZ-SIM-DEEPENING §3): a DESIGNED genome mounts its OWN farm
    (`genome.panels_m2` replaces the dry-scaled reference area) and may cap
    the bus at its PMAD rating (`genome.bus_kw` -- the switchgear routes no
    more than it is rated for; the assembly validator already refused a bus
    above the farm, so the cap binds only at bright flux). LEGACY genomes
    (both fields 0.0 -- every ship the witness ever flew) keep the EXACT
    legacy formula below, byte-identical.

    PHASE 3-E (TZ-SIM-DEEPENING §11): the genome's BOOKED fission blocks
    (`reactor_blocks`, SP-100 class, 100 kWe each) add CONSTANT power --
    fission does not scale with the solar flux (no 1/r^2, no panel_health).
    The supply is the SUM farm + reactor; the bus ceiling cuts the SUM.
    Zero booked blocks = the EXACT legacy path (witness-pinned).

    PHASE 3-R (TZ-SIM-DEEPENING §13): the blocks deliver their AGED output
    (`reactor_supply_w`: each alive block's own power factor over its
    accrued operating hours; a block past REACTOR_FAIL_FRACTION x rated
    delivers 0 W). FRESH blocks read factor 1.0 -- the 3-E sum bit-identical
    (integer-valued floats); a degraded fleet honestly paces slower and
    throttles deeper through the SAME single-source supply.
    """
    genome = getattr(ship, "genome", None)
    panels = float(getattr(genome, "panels_m2", 0.0) or 0.0)
    bus_kw = float(getattr(genome, "bus_kw", 0.0) or 0.0)
    reactor_w = reactor_supply_w(ship)
    health = float(getattr(ship, "panel_health", 1.0))
    flux = max(0.0, flux_w_m2)
    if panels > 0.0:
        w = panels * ARRAY_ETA * flux * health + reactor_w
        if bus_kw > 0.0:
            w = min(w, bus_kw * 1000.0)
        return w
    scale = max(0.1, float(ship.dry_kg) / SHIP_DRY_REF_KG)
    # The +0.0 for zero booked blocks is bit-identical (IEEE: x + 0.0 = x
    # for every finite non-negative x the products above can produce).
    legacy = ARRAY_AREA_REF_M2 * scale * ARRAY_ETA * flux * health + reactor_w
    if bus_kw > 0.0:
        return min(legacy, bus_kw * 1000.0)
    return legacy


def chain_budget_kg(ship: Any, tick: int, j_per_kg: float, flux_w_m2: float) -> float:
    """Kg the chain can process THIS decision for a stage of j_per_kg J/kg.

    Budget = elapsed sim time since the last chain work x the power-paced
    rate. The FIRST call of a fresh ship sees one decision period of
    accumulation (the rig was idle while the ship flew). Consumes nothing:
    the action stamps ship.chain_tick = tick itself.

    V-8b (TZ-SIM-DEEPENING §18): the window's BURN DRAW is honored -- the
    chain cannot spend joules the bus already promised to a burn inside the
    same accrual window: budget = max(0, P*E - burn_draw_w_s)/J (the
    registry wording "the chain is paced by the supply minus the period's
    burn draw"; the burn's own theta gate is UNCHANGED -- the one-sided
    resolution in favor of thrust). A clean window (no electric burn since
    the last stamp -- every chem/sail craft the witness ever flew books
    exactly 0.0) keeps the legacy expression below; rigs=1 is byte-identical.

    V-10 CLOSED (TZ-PHYSICAL-ENGINEERING-REALISM §7.0, 2026-12-28, the
    owner pre-authorization directive 2026-12-20): the rigs factor no
    longer multiplies the ENERGY budget -- (rigs-1)*P was free energy
    (the registered direction: in favor of the probes). `chain_rigs`
    remains the installed-equipment counter and the FUTURE machine
    throughput ceiling (a slice of its own); the bus is one, and one
    joule buys one joule of chain work no matter how many lines wait.
    rigs=1 ships are bit-identical to the legacy expression. The 3-R
    reactor banking is UNCHANGED: the reactor produced power all E
    seconds; the burn drew FROM its output, the chain got the rest.
    """
    prev = int(getattr(ship, "chain_tick", -1))
    elapsed_ticks = DECIDE_EVERY_TICKS if prev < 0 else max(0, int(tick) - prev)
    power = chain_power_w(ship, flux_w_m2)
    if power <= 0.0 or j_per_kg <= 0.0:
        return 0.0
    draw_j = float(getattr(ship, "burn_draw_w_s", 0.0) or 0.0)
    # N43 (V-20, canon §14.6): the window's ZBO draw rides the same ledger
    # discipline as the burns -- the coolers ate their share of the window's
    # production before the line gets its turn. A clean window (no cryo
    # tanks -- every uniform ship, every storable designed stack) reads the
    # exact pre-slice expression: x + 0.0 = x bit-identically.
    zbo_j = float(getattr(ship, "zbo_draw_w_s", 0.0) or 0.0)
    debt_j = draw_j + (zbo_j if zbo_j > 0.0 else 0.0)
    if debt_j > 0.0:
        energy_j = power * elapsed_ticks * TICK_SECONDS - debt_j
        if energy_j <= 0.0:
            # The window's bus energy went to the burns (impulsive surface
            # tickets do not move the clock -- an overloaded window): the
            # honest answer is plant_busy, the line waits.
            return 0.0
        return energy_j / float(j_per_kg)
    rate_kg_s = power / float(j_per_kg)
    return rate_kg_s * elapsed_ticks * TICK_SECONDS


# --- stage models (pure functions) --------------------------------------------

def refine_split(ore_kg: float, purity: float) -> tuple[float, float]:
    """Ore -> (feedstock, slag); the slag IS the removed impurity."""
    ore = max(0.0, float(ore_kg))
    p = min(1.0, max(0.0, float(purity)))
    return ore * p, ore * (1.0 - p)


def smelt_pass(
    feedstock_kg: float,
    material: str,
    want_kg: float,
    frac: float | None = None,
) -> tuple[float, float, float]:
    """One selective extraction pass -> (produced, slag, tailings).

    The tailings (the other refined oxides) RETURN to the feedstock stock;
    only the fused slag leaves the ship. Production is capped by what the
    available feedstock physically contains of the target element.

    GEO-6 (night 64): ``frac`` is the realized share of the target in
    the feed -- None keeps the historical flat ``CRUST_FRACTION``
    (byte-identical); the typed seam passes the pile's OWN effective
    fraction (booked content + the crust fallback on the unbooked
    share, refinery.smelt_mix).
    """
    if frac is None:
        frac = CRUST_FRACTION[material]
    available = max(0.0, float(feedstock_kg)) * float(frac)
    produced = max(0.0, min(float(want_kg), available))
    if produced <= 1e-12:
        return 0.0, 0.0, 0.0
    feed_used = produced / float(frac)
    slag = feed_used * SMELT_SLAG_FRACTION
    tailings = feed_used - produced - slag
    return produced, slag, max(0.0, tailings)


def fab_needs(
    kind: str,
    part_mass_kg: float,
    wear: float,
) -> tuple[dict[str, float], float, float, float]:
    """Materials demand of one part -> (mix_kg, electronics_kg, waste_kg, wear).

    The METALS side of the mix is priced at the CURRENT production waste
    factor (a worn plant loses more to swarf/failed prints -- quality.py,
    the same ledger a child's build pays); the packaged-electronics share
    is a finished good consumed as-is. The waste leaves the ship
    (overboard). Plant wear accrues per printed kg exactly as per printed
    child.
    """
    spec = FAB_SPECS[kind]
    mass = max(0.0, float(part_mass_kg))
    waste_mult = production_waste_factor(wear)
    mix = {
        mat: need * mass * waste_mult
        for mat, need in spec["mix"].items()
    }
    electronics = float(spec["electronics"]) * mass
    waste = (mass - electronics) * (waste_mult - 1.0)
    wear_delta = BUILD_WEAR_PER_CHILD * (mass / SHIP_DRY_REF_KG)
    return mix, electronics, waste, wear_delta


def part_mass(
    kind: str,
    dry_kg: float,
    engine_module_kg: float | None = None,
    tank_kit_kg: float | None = None,
) -> float:
    """Mass of ONE fabricated unit of `kind` for THIS craft."""
    scale = max(0.1, float(dry_kg) / SHIP_DRY_REF_KG)
    if kind == "drive_module":
        return float(engine_module_kg or 0.0)
    if kind == "panel_set":
        return PANEL_PART_MASS_KG * scale
    if kind == "seal_kit":
        return float(tank_kit_kg or 0.0)
    if kind == "electronics":
        return ELECTRONICS_PART_MASS_KG * scale
    if kind == "smelter_rig":
        return RIG_PART_MASS_KG * scale
    raise KeyError(f"unknown fabricated part kind: {kind}")


def fab_energy_j(kind: str, part_mass_kg: float) -> float:
    """Machine energy of one part (machining + the electronics line share)."""
    spec = FAB_SPECS[kind]
    mass = max(0.0, float(part_mass_kg))
    return mass * FAB_E_J_PER_KG + float(spec["electronics"]) * mass * WAFER_E_J_PER_KG


def smelt_energy_j(material: str, produced_kg: float) -> float:
    return SMELT_E_J_PER_KG[material] * max(0.0, float(produced_kg))


def materials_available(stocks: dict[str, Any], mix: dict[str, float]) -> bool:
    """N31-C (C3-1, night 31): pure READ -- is the materials mix covered?

    The gate-before-accounting half of consume_materials, exported so a
    caller can validate EVERY article (materials, spares, energy budget)
    BEFORE taking any of them: a refusal after a partial take is a mass
    leak (the partitions invariant breaks permanently -- nothing ever
    re-adds the phantom mass).
    """
    for mat, need in mix.items():
        if need > 1e-9 and float(stocks.get("materials", {}).get(mat, 0.0)) < need:
            return False
    return True


def consume_materials(stocks: dict[str, Any], mix: dict[str, float]) -> bool:
    """Take the mix out of the materials stock (all-or-nothing)."""
    for mat, need in mix.items():
        if need > 1e-9 and float(stocks.get("materials", {}).get(mat, 0.0)) < need:
            return False
    for mat, need in mix.items():
        have = float(stocks["materials"].get(mat, 0.0))
        stocks["materials"][mat] = have - need
    _sanitize(stocks)
    return True


__all__ = [
    "ARRAY_AREA_REF_M2",
    "ARRAY_ETA",
    "CRUST_FRACTION",
    "ELECTRONICS_PART_MASS_KG",
    "FAB_E_J_PER_KG",
    "FAB_SPECS",
    "NON_PRODUCIBLE",
    "PANEL_PART_MASS_KG",
    "PROC_CHAIN_MIN",
    "PROD_CHAIN",
    "RECYCLE_LOSS_FRACTION",
    "RECYCLE_PREP_J_PER_KG",
    "REFINED_PURITY",
    "REFINE_J_PER_KG",
    "RIGS_MAX",
    "RIG_PART_MASS_KG",
    "SHIP_DRY_REF_KG",
    "SMELT_E_J_PER_KG",
    "SMELT_SLAG_FRACTION",
    "WAFER_E_J_PER_KG",
    "add_alloy_scrap",
    "add_ore",
    "add_scrap",
    "chain_budget_kg",
    "chain_power_w",
    "consume_materials",
    "drop_tailings_heap",
    "electronics_proven",
    "ensure_stocks",
    "fab_energy_j",
    "fab_needs",
    "hold_ore_struct_share",
    "part_mass",
    "partitions_total",
    "rebalance_after_take",
    "recycling_proven",
    "refine_split",
    "remelt_prep_j_per_kg",
    "rover_fab_energy_j",
    "rover_process_proven",
    "smelt_energy_j",
    "smelt_pass",
    "store_tailings_heap",
    "tailings_store",
]
