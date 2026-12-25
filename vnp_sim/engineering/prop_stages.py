"""The B-1 staged LOX/LH2 production chain (canon TZ-PHYSICAL-
ENGINEERING-REALISM §21, the contract FROZEN BEFORE CODE at commit
43473c8; the TZ docs/TZ-LOX-LH2-PRODUCTION.md §2-§8).

The ONE stage module every conversion seam reads (the V-11 closure: all
five seams -- economy refine/refine_propellant, fleet launch lines x2,
the rover's ISRU refuel -- route through here; pin N48-B1 (g)).

The chain (mass per 1 kg of drawn ore with water share w > 0):

    S1  mining/grinding      ore drawn (the parcel, §21.3); the seam's
                             ore feed pays REFINE_J_PER_KG per kg here
    S2  water extract+purify reject = w x ETA_PURIFY returns to the
                             plant tailings (mass-RETURN, booked, never
                             vanishes); clean = w x (1 - ETA_PURIFY)
    S3  electrolysis        EXACT 2 H2O -> 2 H2 + O2 (the registered
                             constants 9.0 / 8.0): h2 = clean/9,
                             o2 = clean x 8/9 -- the complement
    S4  gas separation       both streams lose ETA_SEP (gas vent,
                             event+book); energy = S4_SEP_SHARE_OF_S3 x S3
    S5  LH2 liquefaction     flash = ETA_LIQ_H2 of the separated H2
                             (vent, event+book)
    S6  LOX liquefaction    flash = ETA_LIQ_O2 of the separated O2
                             (vent, event+book) -- only when the consumer
                             HAS an oxidizer slot (the ship pair); the
                             rover vents its O2 as gas after S4
    S7  storage             the EXISTING cryo.py boil-off/ZBO physics,
                             per-reagent tanks -- NOT a refine-window
                             stage (eta_store IS physics, no coefficient)
    S8  fueling chilldown   at every tank placement the line flashes
                             ETA_FUEL of the delivered mass (event
                             "chilldown loss", booked)

NO NEW physical constant outside the frozen §21.1 bands. Every eta is a
NAMED sourced constant with units and a pin; the product of the chain is
NEVER tuned to the historical 9:1 (the yields honestly drop by the eta
product -- the dated rotation of the B-3 pins, canon §21).

The energy book (J per 1 kg of S5 product): S1 + S2 + S3 + S4 + S5 + S6
sums against the ONE chain power window (V-10: N rigs multiply
THROUGHPUT inside the available power, never the energy per kg; pin
N48-B1 (b)). S7 lives in the runtime cryo tick; S8 is a mass loss.

Class-B status of the points inside the frozen bands is registered in
the constant comments and canon §21.1; the Class-A anchors (the exact
stoichiometry, the RS-25 O/F 6.0, the thermodynamic minimum 39.4) are
the SAME registered sources the pre-B-1 model already carried.
"""

from __future__ import annotations

from dataclasses import dataclass

from vnp_sim.engineering.production import (
    REFINE_J_PER_KG,
    STORAGE_O2_PER_H2_KG,
    STORAGE_WATER_PER_H2_KG,
)

_KWH_J = 3.6e6  # 1 kWh in joules (the unit bridge of the registered bands)

# --- the named stage constants (the frozen §21.1 bands; zero new physics) ---

# S2 water extraction + purification. The specific energy band 0.05-0.2
# kWh per kg of RAW water (the frozen table: terrestrial wastewater
# treatment / distillation bands); the mid point 0.125 kWh/kg is the
# engineering point, Class-B.
S2_WATER_KWH_PER_KG = 0.125
# S2 one-pass reject share: the filtrate/concentrate stream RETURNS to
# the plant tailings (mass-return, booked in the batch event -- the mass
# never vanishes); it does NOT reach the electrolyzer. Terrestrial
# membrane/distillation reject bands run a few percent; 5% is the
# conservative Class-B point.
ETA_PURIFY = 0.05

# S3 electrolysis. The thermodynamic minimum 39.4 kWh/kg H2 (HHV,
# Tashie-Lewis & Niu 2021, doi:10.1016/j...S2666821121000880 -- the
# registered V-13 source) over the stack efficiency ~72% (the same V-13
# band): 54.7222 kWh/kg of GROSS H2. Class-A anchor, Class-B efficiency.
H2_THERMO_MIN_KWH_PER_KG = 39.4
ETA_STACK = 0.72
S3_ELECTRO_KWH_PER_KG = H2_THERMO_MIN_KWH_PER_KG / ETA_STACK  # 54.7222...

# S4 gas separation: the frozen table prices it as a share of S3; gas
# separation + drying of electrolytic streams runs a few percent of the
# electrolysis duty. The 3% point is Class-B (mid of the "few percent"
# class); the MASS loss of both streams is ETA_SEP below.
S4_SEP_SHARE_OF_S3 = 0.03
ETA_SEP = 0.02

# S5 LH2 liquefaction: the registered 10-13 kWh/kg band (Ismail 2025,
# doi:10.1038/s41598-025-14258-8: contemporary plants 13-15; Cardella
# 2017 design targets 6-7). The 10.0 point keeps S3+S5 = 64.72 inside
# the registered V-13 TOTAL band 50-65 -- the sum is NOT tuned to the
# historical single 60. Class-B. Flash/chilldown loss of the separated
# H2: Cardella-class plant losses, 4% Class-B.
S5_LIQ_H2_KWH_PER_KG = 10.0
ETA_LIQ_H2 = 0.04

# S6 LOX liquefaction: the frozen band 0.2-0.5 kWh per kg O2 (cryogenic
# oxygen is an order cheaper than hydrogen); the 0.35 mid point, Class-B.
# Flash loss 3% (the same plant class, the less volatile fluid).
S6_LIQ_O2_KWH_PER_KG = 0.35
ETA_LIQ_O2 = 0.03

# S8 fueling chilldown: the transfer line flashes this share of EVERY
# delivered cryo mass at EVERY tank placement (uniform rule, all five
# seams); the loss books as "chilldown loss" in the batch event.
# 1% Class-B (line chilldown on flight-weight plumbing).
ETA_FUEL = 0.01


@dataclass(frozen=True)
class StagedPlan:
    """The staged ore -> LOX/LH2 plan for ONE kg of drawn ore.

    product_per_ore/lox_per_ore/o2_gas_per_ore are kg per kg ore; the
    energies are J per kg of S5 product (the batch scales linearly).
    """

    product_per_ore: float  # net LH2 after S2..S5 (kg / kg ore)
    lox_per_ore: float  # net LOX after S6 (kg / kg ore; 0 when the
    #                  consumer has no oxidizer slot -- the rover)
    o2_gross_per_ore: float  # the electrolyzer's O2 byproduct (kg / kg
    #                        ore, the clean-water basis) -- the widest
    #                        O2 book, before the separation/liquefaction
    o2_gas_per_ore: float  # the separated O2 gas (kg / kg ore): what a
    #                       no-LOX consumer vents after S4
    reject_per_ore: float  # S2 tailings return (kg / kg ore)
    energy_j_per_kg_product: float  # S1..S6 (or S1..S5, see below)
    stage_energy_j: dict[str, float]  # named per-stage shares (the same
    #                                   sum), for observability and pins


def staged_plan(
    water_wt: float, produce_lox: bool = True
) -> StagedPlan:
    """The staged chain plan for a water share ``water_wt > 0``.

    ``produce_lox=False`` is the ROVER line: no oxidizer slot aboard --
    the O2 byproduct vents as gas after S4 and the chain never pays the
    S6 liquefaction duty for it (the ship pair line produces LOX).
    """
    w = float(water_wt)
    if w <= 0.0:
        raise ValueError("staged_plan: water_wt must be > 0")
    reject = w * ETA_PURIFY
    clean = w - reject
    h2_gross = clean / STORAGE_WATER_PER_H2_KG
    o2_gross = clean * STORAGE_O2_PER_H2_KG / STORAGE_WATER_PER_H2_KG
    h2_sep = h2_gross * (1.0 - ETA_SEP)
    o2_sep = o2_gross * (1.0 - ETA_SEP)
    lh2 = h2_sep * (1.0 - ETA_LIQ_H2)
    lox = o2_sep * (1.0 - ETA_LIQ_O2) if produce_lox else 0.0

    # the energy book per kg of S5 product (the gross flows scale first:
    # the flash/sep losses were PAID for upstream, they do not vanish
    # from the energy side -- the honest asymmetry of a lossy chain)
    gross_h2_per_lh2 = 1.0 / (h2_sep / h2_gross) / (1.0 - ETA_LIQ_H2)
    gross_o2_per_lh2 = STORAGE_O2_PER_H2_KG * gross_h2_per_lh2
    raw_water_per_lh2 = (
        STORAGE_WATER_PER_H2_KG * gross_h2_per_lh2 / (1.0 - ETA_PURIFY)
    )
    ore_per_lh2 = raw_water_per_lh2 / w
    e_s1 = REFINE_J_PER_KG * ore_per_lh2
    e_s2 = S2_WATER_KWH_PER_KG * _KWH_J * raw_water_per_lh2
    e_s3 = S3_ELECTRO_KWH_PER_KG * _KWH_J * gross_h2_per_lh2
    e_s4 = S4_SEP_SHARE_OF_S3 * e_s3
    e_s5 = S5_LIQ_H2_KWH_PER_KG * _KWH_J
    e_s6 = S6_LIQ_O2_KWH_PER_KG * _KWH_J * (
        gross_o2_per_lh2 if produce_lox else 0.0
    )
    stages = {
        "s1_mining": e_s1,
        "s2_water": e_s2,
        "s3_electrolysis": e_s3,
        "s4_separation": e_s4,
        "s5_liq_h2": e_s5,
        "s6_liq_o2": e_s6,
    }
    total = e_s1 + e_s2 + e_s3 + e_s4 + e_s5 + e_s6
    return StagedPlan(
        product_per_ore=lh2,
        lox_per_ore=lox,
        o2_gross_per_ore=o2_gross,
        o2_gas_per_ore=o2_sep if not produce_lox else 0.0,
        reject_per_ore=reject,
        energy_j_per_kg_product=total,
        stage_energy_j=stages,
    )


def chain_closure(ore_kg: float, water_wt: float, produce_lox: bool = True) -> dict:
    """The FULL mass closure book of one batch (pin N48-B1 (a)).

    Every kg of the drawn ore is accounted: the dry rock share stays with
    the tailings, the reject returns, the products and every named loss
    carry the water's mass exactly -- sum(inputs) == sum(outputs + the
    loss book), bit-exact up to float rounding.
    """
    w = float(water_wt)
    plan = staged_plan(w, produce_lox)
    rock = ore_kg * (1.0 - w)
    reject = ore_kg * plan.reject_per_ore
    clean = ore_kg * w - reject
    h2_gross = clean / STORAGE_WATER_PER_H2_KG
    o2_gross = clean - h2_gross
    sep_h2 = h2_gross * ETA_SEP
    sep_o2 = o2_gross * ETA_SEP
    h2_sep = h2_gross - sep_h2
    o2_sep = o2_gross - sep_o2
    lh2 = h2_sep * (1.0 - ETA_LIQ_H2)
    flash_h2 = h2_sep * ETA_LIQ_H2
    if produce_lox:
        lox = o2_sep * (1.0 - ETA_LIQ_O2)
        flash_o2 = o2_sep * ETA_LIQ_O2
        o2_gas = 0.0
    else:
        lox = 0.0
        flash_o2 = 0.0
        o2_gas = o2_sep
    return {
        "ore_kg": ore_kg,
        "rock_tailings_kg": rock,
        "purify_reject_kg": reject,
        "sep_loss_h2_kg": sep_h2,
        "sep_loss_o2_kg": sep_o2,
        "liq_flash_h2_kg": flash_h2,
        "liq_flash_o2_kg": flash_o2,
        "lh2_kg": lh2,
        "lox_kg": lox,
        "o2_gas_vented_kg": o2_gas,
    }


def closure_residual(book: dict) -> float:
    """mass in - (products + the loss book): must be ~0 (the pin)."""
    out = (
        book["rock_tailings_kg"]
        + book["purify_reject_kg"]
        + book["sep_loss_h2_kg"]
        + book["sep_loss_o2_kg"]
        + book["liq_flash_h2_kg"]
        + book["liq_flash_o2_kg"]
        + book["lh2_kg"]
        + book["lox_kg"]
        + book["o2_gas_vented_kg"]
    )
    return book["ore_kg"] - out


def stage_energy_j_per_kg(water_wt: float, produce_lox: bool = True) -> float:
    """The one number the seams hand chain_budget_kg (V-10: per kg)."""
    return staged_plan(water_wt, produce_lox).energy_j_per_kg_product


def chilldown_kg(delivered_kg: float) -> float:
    """S8: the line-flash mass the placement loses (the caller books it)."""
    return max(0.0, float(delivered_kg)) * ETA_FUEL


__all__ = [
    "ETA_FUEL",
    "ETA_LIQ_H2",
    "ETA_LIQ_O2",
    "ETA_PURIFY",
    "ETA_SEP",
    "ETA_STACK",
    "H2_THERMO_MIN_KWH_PER_KG",
    "S2_WATER_KWH_PER_KG",
    "S3_ELECTRO_KWH_PER_KG",
    "S4_SEP_SHARE_OF_S3",
    "S5_LIQ_H2_KWH_PER_KG",
    "S6_LIQ_O2_KWH_PER_KG",
    "StagedPlan",
    "chain_closure",
    "chilldown_kg",
    "closure_residual",
    "stage_energy_j_per_kg",
    "staged_plan",
]
