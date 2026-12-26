"""N54 endowment probe: does the founding generation bootstrap at FULL
tanks on the current (V-19) kernel?

The E-probe's deadlock finding: at the legacy 0.75 endowment (675 t of a
900 t tank) NO honest program fits -- the earth landing alone prices
446,624.4 kg (the V-19 ignition form), the return ascent 422,483.3 kg,
the land-mine-return bootstrap 869.1 t > 675 t; the cheapest menu hop
plus its mission leg exceeds the endowment too; decide() returns None
forever (no refusals -- the bots never even propose).

This probe measures the SAME scenario at the honest candidate endowment
levels (0.90 / 1.00 of the seed cap) -- spawn_ship's fuel_kg argument:
  - do the probes depart within the acceptance horizon (~19 y)?
  - where do they land, what do they mine/refine/build?
  - what refusals appear (the honest operational classes only)?
"""

from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.abspath(sys.path[0] if sys.path else ".") != _ROOT:
    sys.path.insert(0, _ROOT)

if os.environ.get("VON_SOLAR_LEGACY_FROM_CONFTEST") == "1":
    os.environ.pop("VON_SOLAR_LEGACY", None)

from vnp_sim.universe.sim import SimState  # noqa: E402


def drain(sim) -> list[dict]:
    got = list(getattr(sim, "pending", []))
    sim.pending.clear()
    for surface in sim.surfaces.values():
        got.extend(surface._pending)
        surface._pending.clear()
    return got


def run(frac: float) -> None:
    from vnp_sim.units.my_bot import Bot

    sim = SimState.create(seed=42)
    cap = sim.ships  # noqa: F841 -- no ships yet
    genome_cap = 900_000.0
    fuel = round(frac * genome_cap)
    for i in range(3):
        sim.spawn_ship(
            f"probe-{i + 1:02d}", "sol", "sol-earth",
            is_bot=True, bot_class=Bot, fuel_kg=fuel,
        )
    events: list[dict] = []
    for _round in range(5):
        sim.step(2_000_000)
        events.extend(drain(sim))
    kinds: dict[str, int] = {}
    refusals: dict[str, int] = {}
    for e in events:
        k = str(e.get("event", "?"))
        kinds[k] = kinds.get(k, 0) + 1
        if k == "ACTION_FAILED":
            r = str(e.get("reason", "?"))
            refusals[r] = refusals.get(r, 0) + 1
    fleet = [
        {
            "id": sid,
            "state": s.state,
            "planet": s.planet_id,
            "hops": s.hops,
            "fuel": round(s.fuel_kg, 1),
        }
        for sid, s in sorted(sim.ships.items())
    ]
    print("ENDOW " + json.dumps({
        "frac": frac,
        "fuel_kg": fuel,
        "departed": sum(1 for s in sim.ships.values() if s.hops >= 1),
        "kinds": kinds,
        "refusals": refusals,
        "fleet": fleet,
        "years": round(sim.tick / 525_600, 2),
    }, sort_keys=True))


if __name__ == "__main__":
    for frac in (0.90, 1.00):
        run(frac)
