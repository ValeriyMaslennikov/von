"""CI gate: layer import-direction rules (conclusion sec 3, approved 2026-12-08;
instructions.md sec 39/47/48; specs: reports/phase_plan_1_3.md).

Scans every module of the vnp_sim package for `from vnp_sim.<pkg> ...` /
`import vnp_sim.<pkg>` and enforces the domain matrix:

- core        — shared kernel + the surface episode engine (SimEngine composes
                world BY DESIGN): config and world allowed; universe, gateway,
                lineage, protocol, units, engineering forbidden.
- world       — the surface domain: core/config/units/engineering/protocol allowed
                (protocol = the shared wire vocabulary: the surface builds
                ObservationSnapshot/ViewerSnapshot itself); universe forbidden.
                (P1-T1 re-homed TICKS_PER_YEAR into core/si.py, so the
                world/state.py -> universe.catalog edge is GONE; P1-T4 emptied
                this table -- nothing transitional remains.)
- universe    — the interstellar domain: world/units/engineering/core allowed;
                gateway forbidden (the gateway is the composition root, not a
                library the domains may call).
- units, engineering — shared layers used by both domains; gateway/lineage/
                protocol forbidden. Their universe.propulsion coupling (drive
                stack types) is a recorded PHASE 3 re-home candidate, not a new
                leak.
- lineage     — core only. protocol, config — leaves (no vnp_sim imports).
- gateway     — composition root, may import everything; conversely NOTHING
                inside vnp_sim except __main__.py may import gateway: the truth
                firewall (I-1) has exactly one front door.
- ai          — PHASE 8 (instructions.md §58, the owner's spec): the agent
                runtime ABOVE the domains. universe and gateway may import it
                (the sim polls the runtime hook; the gateway serves the agents
                block); ai may import engineering/protocol/config/core and —
                for the observation builder only — universe (documented
                exception: build_observation reuses the Bot-contract public
                facts; the KERNEL never imports back beyond the one hook).
                The firewall holds: ai WRITES only thoughts/counters, never
                sim state.

TRANSITIONAL edges (burned down during PHASE 1, task ids in the value):
- (burned 2026-12-08, P1-T1+P1-T4): world/state.py -> universe.catalog
  (TICKS_PER_YEAR) re-homed into core/si.py. The table now stays empty: a new
  leak is a design decision, not a write-in -- stop and renegotiate with the
  owner (§38).
"""

import re
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "vnp_sim"

ALLOWED: dict[str, set[str]] = {
    "core": {"core", "config", "world"},
    "protocol": set(),
    "config": {"config"},
    "lineage": {"core"},
    "world": {"core", "config", "world", "units", "engineering", "protocol"},
    "units": {"core", "config", "units", "world", "engineering", "universe"},
    "engineering": {"core", "config", "engineering", "universe"},
    "universe": {
        "core", "config", "world", "units", "engineering", "universe", "ai"
    },
    "ai": {
        "core", "config", "engineering", "protocol", "ai", "universe"
    },
    "gateway": {
        "core",
        "config",
        "world",
        "units",
        "engineering",
        "universe",
        "lineage",
        "protocol",
        "gateway",
        "ai",
    },
}

# (relative posix path, target package) -> the PHASE 1 task that removes the edge.
# P1-T4: EMPTY. The world -> universe edge died with P1-T1 (core/si.py).
TRANSITIONAL: dict[tuple[str, str], str] = {}

IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+vnp_sim\.([a-z_]+)")
ROOT_MODULES = {"__init__.py", "__main__.py", "demo.py"}


def test_layer_import_directions() -> None:
    offenders: list[str] = []
    for path in sorted(PKG.rglob("*.py")):
        rel = path.relative_to(PKG).as_posix()
        if len(rel.split("/")) == 1:
            continue  # root entry points (__init__/__main__/demo) are unconstrained
        pkg = rel.split("/", 1)[0]
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), 1
        ):
            m = IMPORT_RE.match(line)
            if not m:
                continue
            target = m.group(1)
            if target == pkg or (rel, target) in TRANSITIONAL:
                continue
            if target not in ALLOWED.get(pkg, set()):
                offenders.append(f"{rel}:{lineno} -> vnp_sim.{target}")
    assert not offenders, (
        "layer import-direction violation (phase_plan_1_3.md P1 rules): "
        + "; ".join(offenders)
    )


def test_gateway_has_a_single_front_door() -> None:
    # I-1: only the CLI entry point composes the gateway inside the package.
    offenders: list[str] = []
    for path in sorted(PKG.rglob("*.py")):
        rel = path.relative_to(PKG).as_posix()
        if rel in ROOT_MODULES or rel.startswith("gateway/"):
            continue
        if re.search(r"vnp_sim\.gateway", path.read_text(encoding="utf-8")):
            offenders.append(rel)
    assert not offenders, (
        "gateway must be imported only by the entry point: " + ", ".join(offenders)
    )


def test_transitional_allowlist_is_empty() -> None:
    # P1-T4: the table burned down to empty by the end of PHASE 1. It must
    # STAY empty -- a new leak is a design decision requiring the owner (§38),
    # not a write-in.
    assert TRANSITIONAL == {}, (
        "new transitional leak - stop and renegotiate the plan with the owner"
    )
