"""N41-B (the N40 registered client leftover): add the STRAND lineage
fixture to client_godot/client_check_fixtures.json.

The fixture `lineage_info_strand` is a deep copy of the shipped
lineage_info block with a LIVE stranded vigil on two ships:

  * probe-01: state ORBITING, stranded_deadline_tick = sim_tick + 2 years
    (the space_snapshot feed pins main.sim_tick = 312390300, so the
    client's _lineage_state_text must read "СТРАНД, гибель через ...");
  * probe-02: stranded_deadline_tick = sim_tick - 10 (the deadline passed
    -- the honest terminal-adjacent string "СТРАНД (дедлайн прошёл)").

The shipped lineage_info block stays byte-identical (the pin only ADDS a
fixture key); the client gate scene will feed this block after the plain
one and assert both rendered strings (I-8: the client FORMATS the sim's
own deadline ticks, it never recomputes the grace).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

P = Path("client_godot/client_check_fixtures.json")
fx = json.loads(P.read_text(encoding="utf-8"))

SIM_TICK = 312276600  # main.sim_tick AT the check: the surface snapshot
# fixture (#5, fed right before) re-pins the client clock -- the lineage
# feed itself never touches sim_tick (main.gd N36 comment).

YEAR = 525_600

strand = copy.deepcopy(fx["lineage_info"])
for s in strand["ships"]:
    if s["id"] == "probe-01":
        s["state"] = "ORBITING"
        s["stranded_since_tick"] = int(strand["tick"]) - 100_000
        s["stranded_deadline_tick"] = SIM_TICK + 2 * YEAR
    if s["id"] == "probe-02":
        s["state"] = "ORBITING"
        s["stranded_since_tick"] = int(strand["tick"]) - 100_000
        s["stranded_deadline_tick"] = SIM_TICK - 10

fx["lineage_info_strand"] = strand
P.write_text(json.dumps(fx, ensure_ascii=False, indent=1) + "\n",
             encoding="utf-8")
print("fixture keys:", sorted(fx.keys()))
print("probe-01 deadline:", strand["ships"][0]["stranded_deadline_tick"])
print("probe-02 deadline:", strand["ships"][1]["stranded_deadline_tick"])
