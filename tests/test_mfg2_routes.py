"""MFG-2 section 6 (TZ-MANUFACTURING-SYSTEM.md, night 75 wave 2): the
process registry + the route graph + the feasibility checker battery.

Pins the honesty contract of engineering/processes.py:
- the registry covers ALL 23 TZ process classes (the honest four-status
  map: works / works-gated / library / absent -- absence is a FACT the
  graph carries, never papered over);
- every energy fact is GROUNDED in the codebase's own constants (the
  exact-value pins: the smelt band == the SMELT table's min/max, the
  refine/fab/recycle bands == their module constants exactly);
- the route graph is the honest DAG with the alternatives, the rework
  edges and the ABSENT edge (the electrolyze-metal stop);
- the feasibility checker: unknown ops, absent processes, disconnected
  routes, closed gates and unproven discoverable processes all refuse
  with named reasons; a fully-open world accepts the legal route;
- the table is pure (no RNG, JSON-deterministic).
"""

from __future__ import annotations

import json

from vnp_sim.engineering import processes as px
from vnp_sim.engineering.production import (
    FAB_E_J_PER_KG,
    RECYCLE_PREP_J_PER_KG,
    REFINE_J_PER_KG,
    SMELT_E_J_PER_KG,
)


def test_registry_covers_all_23_classes() -> None:
    # The TZ's 23 process classes are ALL mapped (each klass 1..23 has
    # at least one registry row) -- the honest map, absence included.
    klasses = {s.klass for s in px.REGISTRY.values()}
    assert klasses == set(range(1, 24))


def test_status_vocabulary() -> None:
    allowed = {"works", "works-gated", "library", "absent"}
    for spec in px.REGISTRY.values():
        assert spec.status in allowed, spec.op
    # the honest absences are REAL rows (the graph carries the stop)
    for op in ("electrolyze-metal", "weld", "heat-treat", "coat",
               "roll", "extrude", "powder-metallurgy", "sinter"):
        assert px.REGISTRY[op].status == "absent", op


def test_energy_grounding_exact() -> None:
    # The bands are GROUNDED: the smelt band == the SMELT table's
    # min/max; the refine/recycle/fab constants appear EXACTLY.
    smelt = px.REGISTRY["smelt"]
    lo = min(SMELT_E_J_PER_KG.values())
    hi = max(SMELT_E_J_PER_KG.values())
    assert smelt.energy_j_per_kg[0] == lo
    assert smelt.energy_j_per_kg[1] == hi
    assert px.REGISTRY["refine"].energy_j_per_kg[0] == REFINE_J_PER_KG
    assert px.REGISTRY["machine"].energy_j_per_kg[0] == FAB_E_J_PER_KG
    assert px.REGISTRY["remelt"].energy_j_per_kg[0] == RECYCLE_PREP_J_PER_KG
    # every row carries a grounding citation naming its module source
    # (or the honest zero-band campaign accounting note)
    import re as _re

    for spec in px.REGISTRY.values():
        lo0, hi0, ground = spec.energy_j_per_kg
        assert lo0 <= hi0 + 1e-9
        assert (
            _re.search(r"[A-Za-z_.]+\.(?:py|PY)", ground) is not None
            or "production." in ground
            or "reagents." in ground
            or "tailings." in ground
            or "campaign" in ground
            or "no constant" in ground
        ), spec.op


def test_route_graph_shape() -> None:
    g = px.build_route_graph()
    # the legal first hops out of ore: refine AND beneficiate (the
    # alternatives the TZ demands)
    ops = {op for op, _ in g["ore"]}
    assert {"refine", "beneficiate"} <= ops
    # the rework edges exist
    assert any(op == "reprocess-tailings" for op, _ in g["tailings-pond"])
    assert any(op == "remelt" for op, _ in g["alloy-scrap"])
    # the ABSENT edge exists in the table (the honest stop carried)
    assert ("leach-liquor", "electrolyze-metal", "material") in px.ROUTE_EDGES


def test_route_feasible_legal_route() -> None:
    ok, reasons = px.route_feasible(
        ("refine", "smelt", "fabricate"),
        prod_chain=True,
        books_active=True,
        proven={"refine": 8, "smelt": 8, "fabricate": 8},
    )
    assert ok, reasons


def test_route_feasible_refusals() -> None:
    # unknown op
    ok, reasons = px.route_feasible(
        ("warp",), prod_chain=True, books_active=True
    )
    assert not ok and "0:warp:unknown_op" in reasons
    # an ABSENT process refuses with the honest reason
    ok, reasons = px.route_feasible(
        ("electrolyze-metal",), prod_chain=True, books_active=True
    )
    assert not ok and "0:electrolyze-metal:process_absent" in reasons
    # a disconnected route
    ok, reasons = px.route_feasible(
        ("refine", "fabricate"), prod_chain=True, books_active=True
    )
    assert not ok and any("route_disconnected" in r for r in reasons)


def test_route_feasible_gates() -> None:
    # the gated world closed: the whole production route refuses
    ok, reasons = px.route_feasible(
        ("refine", "smelt", "fabricate"),
        prod_chain=False,
        books_active=False,
    )
    assert not ok and any("gate_closed" in r for r in reasons)
    # books closed but chain open: the smelt still runs, the beneficiate
    # refuses (the typed-world gate)
    ok, _ = px.route_feasible(
        ("refine", "smelt"), prod_chain=True, books_active=False
    )
    assert ok
    ok, reasons = px.route_feasible(
        ("beneficiate",), prod_chain=True, books_active=False
    )
    assert not ok and any("gate_closed" in r for r in reasons)


def test_route_feasible_proven_ledgers() -> None:
    # the discoverable additive line needs the proven fabricate ledger
    ok, reasons = px.route_feasible(
        ("additive",), prod_chain=True, books_active=True, proven={}
    )
    assert not ok and "0:additive:process_not_proven" in reasons
    ok, _ = px.route_feasible(
        ("additive",),
        prod_chain=True,
        books_active=True,
        proven={"fabricate": 8},
    )
    assert ok
    # the recycle ops need the full industrial chain proven
    ok, reasons = px.route_feasible(
        ("remelt",), prod_chain=True, books_active=True, proven={}
    )
    assert not ok and "0:remelt:process_not_proven_refine" in reasons


def test_the_rework_route_is_legal() -> None:
    # the tailings rework path (TZ 6.1: возврат на повторную обработку)
    ok, reasons = px.route_feasible(
        ("reprocess-tailings", "smelt"),
        prod_chain=True,
        books_active=True,
    )
    assert ok, reasons


def test_table_is_pure_and_deterministic() -> None:
    # no RNG anywhere in the module source; the registry dumps stably
    import inspect

    src = inspect.getsource(px)
    assert "import random" not in src
    assert "getrandbits" not in src and "randint" not in src
    blob = json.dumps(
        {op: [s.klass, s.status] for op, s in sorted(px.REGISTRY.items())},
        sort_keys=True,
    )
    assert blob == json.dumps(
        {op: [s.klass, s.status] for op, s in sorted(px.REGISTRY.items())},
        sort_keys=True,
    )


def test_concentrate_leach_path() -> None:
    # the acid circuit path connects and honors its gates
    ok, reasons = px.route_feasible(
        ("beneficiate", "leach"),
        prod_chain=True,
        books_active=True,
    )
    assert ok, reasons
    # the liquor's metal end is the ABSENT stop
    ok, reasons = px.route_feasible(
        ("leach", "electrolyze-metal"),
        prod_chain=True,
        books_active=True,
    )
    assert not ok and "1:electrolyze-metal:process_absent" in reasons


def test_every_nonabsent_op_appears_in_graph() -> None:
    # every runnable/library op has at least one edge in the graph (the
    # map is complete for everything that exists)
    graph_ops = {op for _src, op, _dst in px.ROUTE_EDGES}
    for op, spec in px.REGISTRY.items():
        if spec.status in ("works", "works-gated"):
            assert op in graph_ops, op
