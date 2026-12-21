"""PHASE 7 deeper: the staged ISRU production chain
(engineering/production.py + the owner-gated PROD_CHAIN actions in
universe/economy.py + fleet.py's spare-first refit).

The chain is a real industrial line, not a menu: ore -> refined feedstock ->
separated materials -> fabricated spares/rigs, mass-conserving at every
stage, power-paced at the LOCAL flux, wearing the ONE plant ledger. The
hold stays ONE mass ledger; the chain's partitions (chain_stocks) are a
bookkeeping view drained ore-first by every hold consumer.

Every behavioral test runs with the gate OPEN (VON_PROD_CHAIN=1 monkeypatch);
the closed-gate byte-identity is covered by the golden slice and a refusal
test here.
"""

from __future__ import annotations

import pytest

from vnp_sim.engineering import production as prod
from vnp_sim.engineering import quality as qc
from vnp_sim.engineering.probe import ENGINE_MODULE_KG
from vnp_sim.universe import sim as sim_mod


@pytest.fixture()
def chain_sim(monkeypatch):
    """A sim with the production gate OPEN and one landed ship holding ore."""
    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("C-1", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 100_000.0
    return sim, ship


def _stocks_total(ship):
    st = ship.chain_stocks
    return (
        float(st.get("ore", 0.0)) + float(st.get("feedstock", 0.0))
        + sum(st.get("materials", {}).values())
        + sum(st.get("spares", {}).values())
    )


# ---------------- gate discipline ----------------


def test_gate_closed_refuses_and_never_creates_the_split() -> None:
    """Gate closed: every chain action refuses and the hold stays legacy."""
    sim = sim_mod.SimState.create(seed=20261207)
    ship = sim.spawn_ship("C-0", "sol", "sol-p1", is_bot=False)
    ship.state = "LANDED"
    ship.hold_kg = 50_000.0
    assert prod.PROD_CHAIN is False
    assert sim.refine_ore(ship.id) is False
    assert sim.smelt_materials(ship.id, "Ti-6Al-4V") is False
    assert sim.fabricate_part(ship.id, "panel_set") is False
    assert sim.repair_panels(ship.id) is False
    assert sim.reseal_tank(ship.id) is False
    assert ship.chain_stocks == {}
    assert ship.last_result == "prod_chain_off"
    # The hold is untouched: the refusals happen before any mass moves.
    assert ship.hold_kg == pytest.approx(50_000.0)


# ---------------- refining ----------------


def test_refine_yield_is_the_crust_and_the_slag_leaves(chain_sim) -> None:
    """Ore -> feedstock at the crust's purity; the slag is jettisoned."""
    sim, ship = chain_sim
    ore_before = ship.hold_kg
    assert sim.refine_ore(ship.id) is True
    st = ship.chain_stocks
    # The batch is budget-limited: what left the ORE partition is what smelted.
    batch = ore_before - float(st["ore"])
    assert batch > 0.0
    # Conservation: hold drop == slag only.
    purity = qc.geology_purity(sim.planet(ship.planet_id).geology)
    feed = float(st["feedstock"])
    assert feed == pytest.approx(batch * purity, rel=1e-6)
    assert ore_before - ship.hold_kg == pytest.approx(batch * (1.0 - purity), rel=1e-6)
    assert _stocks_total(ship) == pytest.approx(ship.hold_kg, rel=1e-9)
    # The plant wears with the smelted tonnes (one ledger, quality.py).
    assert ship.plant_wear == pytest.approx(batch * qc.SMELTER_WEAR_PER_KG)
    assert ship.chain_tick == sim.tick


def test_refine_is_power_paced(chain_sim, monkeypatch) -> None:
    """Budget = power at the LOCAL flux / specific energy x elapsed time."""
    sim, ship = chain_sim
    ship.hold_kg = 500_000.0
    ship.chain_stocks = {}
    sim.refine_ore(ship.id)
    first = float(ship.chain_stocks["feedstock"])
    # One decision period later, same flux: the same batch again.
    sim.tick += sim_mod.DECIDE_EVERY_TICKS
    sim.refine_ore(ship.id)
    second = float(ship.chain_stocks["feedstock"]) - first
    assert second == pytest.approx(first, rel=1e-6)
    # An aged array (PHYS 8 EOL) refines slower -- the honest consequence.
    ship.panel_health = 0.5
    sim.tick += sim_mod.DECIDE_EVERY_TICKS
    sim.refine_ore(ship.id)
    third = float(ship.chain_stocks["feedstock"]) - first - second
    assert third == pytest.approx(first * 0.5, rel=1e-6)


def test_farther_from_the_star_is_slower_industry(chain_sim) -> None:
    """The chain rate is the array power at the local flux: 2 AU -> 1/4."""
    sim, ship = chain_sim
    sim.tick = 1_000
    budget_1au = prod.chain_budget_kg(ship, sim.tick, prod.REFINE_J_PER_KG, 1361.0)
    budget_2au = prod.chain_budget_kg(ship, sim.tick, prod.REFINE_J_PER_KG, 1361.0 / 4.0)
    assert budget_2au == pytest.approx(budget_1au / 4.0)


def test_rigs_do_not_multiply_the_energy_budget(chain_sim) -> None:
    """V-10 closed (TZ-PHYSICAL-ENGINEERING-REALISM §7.0, 2026-12-28).

    The legacy pin here once asserted `rigs` TRIPLED the window budget --
    i.e. (rigs-1)*P of free bus energy, the registered in-favor-of-probes
    error. The honest physics: one bus joule buys one joule of chain work
    however many lines wait. The budget must be INDEPENDENT of chain_rigs;
    the counter stays installed equipment (the future machine-rate ceiling
    is a registered slice of its own, master doc §9).
    """
    sim, ship = chain_sim
    sim.tick = 2_000
    base = prod.chain_budget_kg(ship, sim.tick, prod.REFINE_J_PER_KG, 1361.0)
    ship.chain_rigs = 3
    same_window = prod.chain_budget_kg(
        ship, sim.tick, prod.REFINE_J_PER_KG, 1361.0
    )
    assert same_window == pytest.approx(base)


# ---------------- smelting ----------------


def test_smelt_is_selective_and_tails_return(chain_sim) -> None:
    """One target per pass: produced at the crustal fraction, tailings BACK
    to the feedstock, only the fused slag leaves the ship."""
    sim, ship = chain_sim
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 10_000.0, "materials": {}, "spares": {}
    }
    ship.hold_kg = 10_000.0  # the partitions ARE the hold (one ledger)
    feed_before = 10_000.0
    hold_before = ship.hold_kg
    assert sim.smelt_materials(ship.id, "Ti-6Al-4V") is True
    st = ship.chain_stocks
    frac = prod.CRUST_FRACTION["Ti-6Al-4V"]
    produced = float(st["materials"]["Ti-6Al-4V"])
    assert produced > 0.0
    feed_after = float(st["feedstock"])
    feed_used = produced / frac
    slag = feed_used * prod.SMELT_SLAG_FRACTION
    # feed_after = feed_before - feed_used + tailings
    assert feed_after == pytest.approx(feed_before - produced - slag, rel=1e-6)
    # Only the slag left the hold.
    assert hold_before - ship.hold_kg == pytest.approx(slag, rel=1e-6)
    assert _stocks_total(ship) == pytest.approx(ship.hold_kg, rel=1e-9)


def test_smelt_refuses_polymers_and_unknowns(chain_sim) -> None:
    """Regolith has no organics: PEEK is not producible from rock."""
    sim, ship = chain_sim
    assert sim.smelt_materials(ship.id, "PEEK-polymer") is False
    assert ship.last_result == "unknown_material"
    assert sim.smelt_materials(ship.id, "Unobtanium") is False
    assert sim.smelt_materials(ship.id, "Steel-304") is False  # no feedstock yet
    assert ship.last_result == "no_feedstock"


# ---------------- fabrication ----------------


def test_fab_consumes_the_mix_and_stores_a_finished_part(chain_sim) -> None:
    """Materials -> panel_set: the mix is consumed, electronics as-is, the
    part lands in the spares stock at REFINED_PURITY."""
    sim, ship = chain_sim
    mass = prod.part_mass("panel_set", ship.dry_kg)
    ship.chain_stocks = {
        "ore": 0.0,
        "feedstock": 0.0,
        "materials": {
            "Si-monocrystal": 1_000.0,
            "Al-6061-T6": 1_000.0,
            "Glass-borosilicate": 1_000.0,
            "Copper-C110": 1_000.0,
        },
        "spares": {"electronics": 500.0},
    }
    ship.hold_kg = 4_500.0
    hold_before = ship.hold_kg
    # A big print needs the line to itself: give it the accrued budget.
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.fabricate_part(ship.id, "panel_set") is True
    st = ship.chain_stocks
    wm = qc.production_waste_factor(0.0)
    mix = prod.FAB_SPECS["panel_set"]["mix"]
    for mat, frac in mix.items():
        used = frac * mass * wm
        assert float(st["materials"].get(mat, 0.0)) == pytest.approx(
            1_000.0 - used, rel=1e-6
        )
    assert float(st["spares"]["panel_set"]) == pytest.approx(mass, rel=1e-6)
    elec = prod.FAB_SPECS["panel_set"]["electronics"] * mass
    assert float(st["spares"]["electronics"]) == pytest.approx(500.0 - elec, rel=1e-6)
    # Only the swarf left the hold.
    waste = (mass - elec) * (wm - 1.0)
    assert hold_before - ship.hold_kg == pytest.approx(waste, rel=1e-6)
    assert _stocks_total(ship) == pytest.approx(ship.hold_kg, rel=1e-9)
    assert ship.chain_spare_q["panel_set"] == pytest.approx(prod.REFINED_PURITY)


def test_fab_refuses_short_materials_and_missing_electronics(chain_sim) -> None:
    sim, ship = chain_sim
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0,
        "materials": {"Si-monocrystal": 1.0},
        "spares": {},
    }
    ship.hold_kg = 1.0
    assert sim.fabricate_part(ship.id, "panel_set") is False
    assert ship.last_result == "short_materials"
    # Enough metals but no electronics lot: the composite print refuses too.
    mass = prod.part_mass("panel_set", ship.dry_kg)
    ship.chain_stocks["materials"] = {
        "Si-monocrystal": mass, "Al-6061-T6": mass,
        "Glass-borosilicate": mass, "Copper-C110": mass,
    }
    assert sim.fabricate_part(ship.id, "panel_set") is False
    assert ship.last_result == "short_electronics"


def test_rig_is_installed_and_capped(chain_sim) -> None:
    """A smelter_rig print INSTALLS a parallel line; the bay caps at 4."""
    sim, ship = chain_sim
    rig_mass = prod.part_mass("smelter_rig", ship.dry_kg)
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0,
        "materials": {
            "Steel-304": rig_mass * 2.0, "SiC-ceramic": rig_mass * 2.0,
            "Copper-C110": rig_mass * 2.0, "Al-6061-T6": rig_mass * 2.0,
        },
        "spares": {"electronics": rig_mass},
    }
    ship.hold_kg = 100_000.0
    ship.chain_tick = sim.tick
    sim.tick += 500_000
    assert ship.chain_rigs == 1
    assert sim.fabricate_part(ship.id, "smelter_rig") is True
    assert ship.chain_rigs == 2
    ship.chain_rigs = prod.RIGS_MAX
    assert sim.fabricate_part(ship.id, "smelter_rig") is False
    assert ship.last_result == "rigs_max"


# ---------------- repairs ----------------


def test_repair_panels_consumes_the_fabricated_set(chain_sim) -> None:
    sim, ship = chain_sim
    panel_kg = prod.part_mass("panel_set", ship.dry_kg)
    ship.panel_health = 0.4
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0, "materials": {},
        "spares": {"panel_set": panel_kg},
    }
    ship.hold_kg = panel_kg
    assert sim.repair_panels(ship.id) is True
    assert ship.panel_health == pytest.approx(1.0)
    assert ship.panel_dose == pytest.approx(0.0)
    assert ship.hold_kg == pytest.approx(0.0, abs=1e-6)
    assert "panel_set" not in ship.chain_stocks["spares"]
    # Refusals: fresh panels or no spare.
    assert sim.repair_panels(ship.id) is False
    assert ship.last_result == "panels_healthy"
    ship.panel_health = 0.5
    assert sim.repair_panels(ship.id) is False
    assert ship.last_result == "no_spare_panel"


def test_reseal_tank_consumes_the_fabricated_kit(chain_sim) -> None:
    sim, ship = chain_sim
    kit_kg = sim._tank_seal_kit_kg(ship)
    ship.tank_leak_frac = 0.05
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0, "materials": {},
        "spares": {"seal_kit": kit_kg},
    }
    ship.hold_kg = kit_kg
    assert sim.reseal_tank(ship.id) is True
    assert ship.tank_leak_frac == pytest.approx(0.0)
    assert ship.hold_kg == pytest.approx(0.0, abs=1e-6)
    ship.tank_leak_frac = 0.02
    assert sim.reseal_tank(ship.id) is False
    assert ship.last_result == "no_spare_seal_kit"


# ---------------- the refit bridge ----------------


def test_refit_prefers_a_fabricated_spare(chain_sim) -> None:
    """With a drive_module spare in stock the bay consumes the FINISHED part
    (no swarf) and the bench prices the refined lot; the emergency path is
    the fallback when the stock is short."""
    sim, ship = chain_sim
    from vnp_sim.universe.propulsion import ENGINE_SERVICE_FRACTION

    ship.state = "ORBITING"
    ship.module_s = [ENGINE_SERVICE_FRACTION * ship.engine.rated_burn_s]
    module_mass = ENGINE_MODULE_KG[ship.engine_name]
    ship.chain_stocks = {
        "ore": 5_000.0, "feedstock": 0.0, "materials": {},
        "spares": {"drive_module": module_mass},
    }
    # REALISM: the mass gate now prices the EFFECTIVE charge (a finished
    # spare leaves the hold at its stocked mass), so hold == stocks here is
    # enough -- the with-loss emergency cost never gates this mother.
    ship.hold_kg = 5_000.0 + module_mass
    hold_before = ship.hold_kg
    assert sim.refit_drive(ship.id) is True
    assert ship.module_s[0] == pytest.approx(0.0, abs=1e-6)
    # The finished good left at its stocked mass: no BUILD_LOSS swarf.
    assert hold_before - ship.hold_kg == pytest.approx(module_mass, rel=1e-6)
    assert float(ship.chain_stocks["spares"].get("drive_module", 0.0)) == pytest.approx(
        0.0, abs=1e-6
    )
    assert _stocks_total(ship) == pytest.approx(ship.hold_kg, rel=1e-9)


def test_refit_emergency_path_keeps_the_loss(chain_sim) -> None:
    """No spare in stock: the historical raw-ore machine shop (x BUILD_LOSS)."""
    sim, ship = chain_sim
    from vnp_sim.universe.propulsion import BUILD_LOSS_FACTOR, ENGINE_SERVICE_FRACTION

    ship.state = "ORBITING"
    ship.module_s = [ENGINE_SERVICE_FRACTION * ship.engine.rated_burn_s]
    module_mass = ENGINE_MODULE_KG[ship.engine_name]
    cost = module_mass * BUILD_LOSS_FACTOR
    ship.chain_stocks = {
        "ore": cost, "feedstock": 0.0, "materials": {}, "spares": {}
    }
    ship.hold_kg = cost
    assert sim.refit_drive(ship.id) is True
    assert ship.hold_kg == pytest.approx(0.0, abs=1e-6)
    assert float(ship.chain_stocks["ore"]) == pytest.approx(0.0, abs=1e-6)


# ---------------- the partition invariant under foreign consumers ----------------


def test_build_child_drains_the_partitions_ore_first(chain_sim) -> None:
    """A build draws the ONE hold: the partitions drain ore-first and the
    invariant survives (the burns still price the whole hold)."""
    sim, ship = chain_sim
    ship.state = "ORBITING"
    ship.chain_stocks = {
        "ore": 20_000.0,
        "feedstock": 10_000.0,
        "materials": {"Steel-304": 2_000.0},
        "spares": {"panel_set": 300.0},
    }
    ship.hold_kg = 32_300.0
    ship.set_tanks(ship.fuel_cap_kg)
    cost = ship.genome.build_cost_kg
    # A build that CAN afford the price: the hold drains ore-first.
    ship.hold_kg += cost
    ship.chain_stocks["ore"] += cost
    sim.tick += 1
    ok = sim.build_child(ship.id)
    if ok:
        st = ship.chain_stocks
        # ore partition emptied first; the rest still sums to the hold.
        assert _stocks_total(ship) == pytest.approx(ship.hold_kg, rel=1e-9)
        assert st["ore"] == pytest.approx(20_000.0, rel=1e-6) or st["ore"] < 20_000.0


def test_hold_partitions_stay_consistent_through_a_chain_year(chain_sim) -> None:
    """A long grind: refine -> smelt -> fabricate repeatedly; the ONE-hold
    invariant never drifts."""
    sim, ship = chain_sim
    ship.hold_kg = 400_000.0
    prod.ensure_stocks(ship)  # the partitions ARE the hold from here on
    for i in range(40):
        sim.tick += sim_mod.DECIDE_EVERY_TICKS
        if ship.chain_stocks.get("ore", 0.0) > 1_000.0:
            sim.refine_ore(ship.id)
        elif ship.chain_stocks.get("feedstock", 0.0) > 500.0:
            sim.smelt_materials(ship.id, "Si-monocrystal")
        mats = ship.chain_stocks.get("materials", {})
        if mats.get("Si-monocrystal", 0.0) > 100.0:
            sim.smelt_materials(ship.id, "Al-6061-T6")
            sim.smelt_materials(ship.id, "Glass-borosilicate")
            sim.smelt_materials(ship.id, "Copper-C110")
        assert _stocks_total(ship) == pytest.approx(ship.hold_kg, rel=1e-9), (
            f"partition drift at iteration {i}: "
            f"{_stocks_total(ship)} != {ship.hold_kg}"
        )


# ---------------- the demo bot's industrial policy ----------------


def test_demo_bot_chain_step_orders_repairs_first(monkeypatch) -> None:
    """The gated policy: reseal/repair outrank stockpiling; fabrication only
    when the materials suffice; smelting only on banked feedstock."""

    monkeypatch.setattr(prod, "PROD_CHAIN", True)
    sim = sim_mod.SimState.create(seed=20261207)
    from vnp_sim.universe.bots.demo_bot import Bot as DemoBot
    ship = sim.spawn_ship("C-2", "sol", "sol-p1", is_bot=True, bot_class=DemoBot)
    ship.state = "LANDED"
    # A leaking tank + a spare kit: the reseal wins outright (rebuild the
    # observation AFTER the leak so the telemetry carries it).
    ship.tank_leak_frac = 0.05
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0, "materials": {},
        "spares": {"seal_kit": sim._tank_seal_kit_kg(ship)},
    }
    obs = sim._bot_observation(ship)
    chain = obs["chain"]
    bot = ship.bot
    step = bot._chain_step(obs, chain)
    assert step == {"type": "reseal_tank"}
    # Empty stock: no repairs possible, no materials -> bank feedstock.
    ship.tank_leak_frac = 0.0
    ship.chain_stocks = {}
    obs = sim._bot_observation(ship)
    chain = obs["chain"]
    step = bot._chain_step(obs, chain)
    assert step is None or step["type"] == "refine_ore"


# ---------------- V-14/V-15: the sourced primary tables (2026-12-28) ----------

def test_smelt_energies_are_sourced_v14() -> None:
    """V-14 CLOSED (TZ-PHYSICAL-ENGINEERING-REALISM §7.5): the
    primary-extraction table is SOURCED. The old Al = 20 MJ/kg sat BELOW
    the Hall-Heroult thermodynamic minimum (~45 MJ/kg) -- the registered
    'industry 2-6x cheaper than honest' violation.
    """
    al = prod.SMELT_E_J_PER_KG["Al-6061-T6"]
    # Hall-Heroult electrolysis: 13-15 kWh/kg = 47-54 MJ/kg (AIChE J 2024).
    assert al == pytest.approx(50.0e6)
    assert al >= 45.0e6  # the thermodynamic minimum floor
    # The REAL order is Fe < Cu < Al (the old comment claimed Fe < Al < Cu).
    assert (
        prod.SMELT_E_J_PER_KG["Steel-304"]
        < prod.SMELT_E_J_PER_KG["Copper-C110"]
        < al
    )
    # Acheson band 23-42 MJ/kg + a class-B sinter allowance: the old
    # unsourced 120 sat 2-4x above every sourced band.
    assert 42.0e6 <= prod.SMELT_E_J_PER_KG["SiC-ceramic"] <= 80.0e6


def test_crust_copper_is_the_measured_lunar_trace_v15() -> None:
    """V-15 CLOSED (TZ-PHYSICAL-ENGINEERING-REALISM §7.6): trace
    elements carry MEASURED Apollo values, not design-premise numbers.
    """
    # Apollo 17 drive tube 73001/2 average Cu = 7 ppm (Neuman 2025).
    assert prod.CRUST_FRACTION["Copper-C110"] == pytest.approx(7.0e-6)
    # Carbon-limited: soils average C 124+-45 ppm; SiC is 30% carbon by
    # mass, so even a 100% conversion ceiling is ~4.1e-4; the realized
    # share is conservatively 30 ppm.
    assert prod.CRUST_FRACTION["SiC-ceramic"] == pytest.approx(3.0e-5)
    assert prod.CRUST_FRACTION["SiC-ceramic"] <= 4.1e-4
    # The bulk-chemistry materials stay in the measured lunar bands.
    for mat, lo, hi in (
        ("Steel-304", 0.05, 0.20),
        ("Al-6061-T6", 0.05, 0.15),
        ("Si-monocrystal", 0.10, 0.25),
        ("Ti-6Al-4V", 0.005, 0.03),
    ):
        assert lo <= prod.CRUST_FRACTION[mat] <= hi, mat


def test_wafer_energy_is_the_electronic_polysilicon_band_v14() -> None:
    """V-14: electronic-grade polysilicon is 92-137 kWh/kg (Fraunhofer ISE
    2025; Tongwei 2023: 92-124) -- the old 100 MJ/kg (27.8 kWh/kg) sat ~4x
    below the bottom of the band.
    """
    assert prod.WAFER_E_J_PER_KG == pytest.approx(360.0e6)
    assert prod.WAFER_E_J_PER_KG > prod.SMELT_E_J_PER_KG["Si-monocrystal"]


def test_fab_refusals_never_leak_mass_anymore(chain_sim) -> None:
    """N31-C (C3-1, night 31): the atomic-take pin. The old order
    consumed the metals mix BEFORE the short_electronics and plant_busy
    verdicts and never refunded: the partitions invariant
    (partitions_total == hold_kg) broke PERMANENTLY (the audit probe
    measured a 455 kg leak on the short_electronics branch and 650 kg
    on plant_busy -- and every panel_set/rig attempt before the wafer
    line is proven used to leak its whole metals share). A refusal now
    leaves every ledger byte-identical.
    """
    sim, ship = chain_sim
    # A full materials mix and electronics; the FIRST fabricate drains the
    # energy window (a fresh ship has ONE decision period of budget), the
    # SECOND hits the plant_busy gate on a fresh snapshot.
    mass = prod.part_mass("panel_set", ship.dry_kg)
    ship.chain_stocks = {
        "ore": 0.0, "feedstock": 0.0,
        "materials": {"Si-monocrystal": mass * 10, "Al-6061-T6": mass * 10,
                      "Glass-borosilicate": mass * 10, "Copper-C110": mass * 10},
        "spares": {"electronics": 5_000.0},
    }
    ship.hold_kg = 100_000.0
    # Accrue the window like the passing consume pin does (a fresh ship's
    # 60-tick head start cannot price a big print).
    ship.chain_tick = sim.tick
    sim.tick += 100_000
    assert sim.fabricate_part(ship.id, "panel_set") is True  # drains the window
    snapshot_total = _stocks_total(ship)
    snapshot_hold = ship.hold_kg
    snapshot_stocks = {
        k: (dict(v) if isinstance(v, dict) else v)
        for k, v in ship.chain_stocks.items()
    }
    # Same-window fabricate: plant_busy (the window's budget is spent).
    assert sim.fabricate_part(ship.id, "panel_set") is False
    assert ship.last_result == "plant_busy"
    # ZERO leak: every ledger unchanged by the refusal.
    assert _stocks_total(ship) == pytest.approx(snapshot_total, rel=1e-9)
    assert ship.hold_kg == pytest.approx(snapshot_hold, rel=1e-9)
    assert ship.chain_stocks == snapshot_stocks

    # The short_electronics branch used to leak the whole metals mix.
    ship.chain_stocks["spares"] = {"electronics": 0.0}
    snapshot_stocks2 = {
        k: (dict(v) if isinstance(v, dict) else v)
        for k, v in ship.chain_stocks.items()
    }
    assert sim.fabricate_part(ship.id, "panel_set") is False
    assert ship.last_result == "short_electronics"
    assert ship.chain_stocks == snapshot_stocks2
