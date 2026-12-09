"""Diagnose the frozen evo_headless state (PHYS stage 10 integration)."""

import pickle
import sys

sys.path.insert(0, "/home/z/my-project/von/scripts")

with open("/tmp/evo_headless.pkl", "rb") as f:
    st = pickle.load(f)
sim = st["sim"]
print("year:", sim.years, "ships:", len(sim.ships))
for sh in sim.ships.values():
    if sh.bot is None:
        print(sh.id, "no bot")
        continue
    obs = sim._bot_observation(sh)
    o = sh.bot._norm(obs)
    act = None
    try:
        act = sh.bot.decide(obs)
    except Exception as exc:
        act = f"EXC {exc}"
    s = sh
    print(
        f"{s.id} g{s.gen} {s.state} at {s.planet_id} fuel={s.fuel_kg/1000:.0f}t "
        f"hold={s.hold_kg/1000:.0f}t depot={obs.get('ship', {}).get('depot_kg', 0)/1000:.0f}t "
        f"role={sh.bot.role} target={sh.bot.target_star} "
        f"can_land={o['ship'].get('can_land')} can_asc={o['ship'].get('can_ascend')} "
        f"asc_fuel={obs['ship'].get('ascent_fuel_kg')} land_fuel={obs['ship'].get('landing_fuel_kg')} "
        f"last={sh.last_result} -> {act}"
    )
