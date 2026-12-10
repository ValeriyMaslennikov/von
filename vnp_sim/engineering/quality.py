"""PHASE 7 slice: quality control of the manufacturing plant (class-B).

instructions.md §26 PHASE 7 items "контроль качества", "ремонт" and
"воспроизводство производственных мощностей" at the fleet level. The
replicator bay IS a factory, and a factory wears: every tonne smelted and
every child printed adds PLANT WEAR, and a worn plant builds worse.

The model (one source for every consumer):

- lot quality  q = purity x (1 - QC_WEAR_PENALTY x wear), clamped to
  [QC_MIN, 1]. Purity is the MATERIAL side (the crust the feedstock comes
  from: a young resurfaced crust gives cleaner ore than an ancient one --
  the PHASE 6 geology classes map to purity); wear is the MACHINE side.
- production waste: a worn plant loses more to swarf/slag/failed prints:
  waste factor = 1 + QC_WASTE_SLOPE x wear (multiplies the BUILD_LOSS
  price of a print).
- failure rate: the bridge to the PHASE 5 constructor is ONE function:
  lambda_eff = lambda x failure_rate_factor(q), q in (0, 1] -- the same
  `quality` parameter Vehicle.reliability_at already accepts. A scrap lot
  (q <= 0.3) doubles the failure rate, no more (the honest pessimistic
  clamp).
- repair: an OVERHAUL consumes feedstock and resets most of the wear
  (fresh wear surfaces, recalibrated metrology); the plant never returns
  to factory zero (OVERHAUL_RESET keeps a floor) -- that is what makes
  maintenance a real economy, not a reset button.

Determinism: pure arithmetic; no draws, no clocks (I-3/I-5). The wear
LEDGER accrues ungated (a float nothing reads while the owner gate
PLANT_QC is closed); every BEHAVIORAL consumer (build cost, reliability
verdict, overhaul action) reads it only under the gate.
"""

from __future__ import annotations

import os

# Owner gate (PHASE 7): flip per run via VON_PLANT_QC=1.
PLANT_QC: bool = os.environ.get("VON_PLANT_QC", "0") == "1"

# --- the QC model ----------------------------------------------------------
QC_WEAR_PENALTY = 0.5  # full wear halves the achievable lot quality
QC_MIN = 0.30  # a plant never ships below this (it refuses its own scrap)
QC_WASTE_SLOPE = 0.35  # full wear -> +35% production waste
FAILURE_RATE_MAX = 2.0  # scrap lot doubles the failure rate, no more

# Material purity by crust age (PHASE 6 geology classes; class-B mapping:
# young resurfaced crust = unweathered ore, ancient regolith = oxides).
GEOLOGY_PURITY = {"young": 0.90, "mature": 0.75, "ancient": 0.60}
GEOLOGY_PURITY_DEFAULT = 0.75  # unknown crust: the mature regime

# --- the wear ledger (per-ship plant state) --------------------------------
SMELTER_WEAR_PER_KG = 1.0 / 5_000_000.0  # 5 kt of smelting -> full wear
BUILD_WEAR_PER_CHILD = 0.05  # printing a 160 t probe wears the plant 5%
QC_INHERITED_FRACTION = 0.35  # a child inherits a third of the parent's wear
OVERHAUL_ORE_FRACTION = 0.05  # 5% of dry mass as feedstock per overhaul
OVERHAUL_RESET = 0.2  # an overhaul leaves 20% of the wear in place


def lot_quality(purity: float, wear: float) -> float:
    """Lot quality q in [QC_MIN, 1]: material purity x machine condition."""
    q = max(0.0, float(purity)) * (1.0 - QC_WEAR_PENALTY * max(0.0, float(wear)))
    return min(1.0, max(QC_MIN, q))


def production_waste_factor(wear: float) -> float:
    """Multiplier on the production-loss price (worn plant -> more swarf)."""
    return 1.0 + QC_WASTE_SLOPE * max(0.0, float(wear))


def failure_rate_factor(quality: float) -> float:
    """Failure-rate multiplier for a lot of the given quality (the bridge
    to engineering/vehicle.py reliability_at(quality=...))."""
    q = min(1.0, max(QC_MIN, float(quality)))
    return min(FAILURE_RATE_MAX, 1.0 / q)


def geology_purity(geology: str) -> float:
    """Material purity of the feedstock from the crust's age class."""
    return GEOLOGY_PURITY.get(geology, GEOLOGY_PURITY_DEFAULT)


def overhaul_wear(wear: float) -> float:
    """Wear remaining after an overhaul (a floor stays, never factory-new)."""
    return float(wear) * OVERHAUL_RESET


__all__ = [
    "BUILD_WEAR_PER_CHILD",
    "FAILURE_RATE_MAX",
    "GEOLOGY_PURITY",
    "OVERHAUL_ORE_FRACTION",
    "OVERHAUL_RESET",
    "PLANT_QC",
    "QC_INHERITED_FRACTION",
    "QC_MIN",
    "QC_WASTE_SLOPE",
    "QC_WEAR_PENALTY",
    "SMELTER_WEAR_PER_KG",
    "failure_rate_factor",
    "geology_purity",
    "lot_quality",
    "overhaul_wear",
    "production_waste_factor",
]
