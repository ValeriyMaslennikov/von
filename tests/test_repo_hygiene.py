"""Repo-hygiene guards: the MECHANICAL junk-prevention gate (night 19, 2026-12-17).

docs/PROJECT_STRUCTURE.md §3 codifies the cleanliness rules in prose; this
module pins them so a violation FAILS CI instead of waiting for the next
nightly sweep. The rules guarded here (each test names its rule):

1. Every file in docs/ is REGISTERED in the instructions.md §3.8 document
   map ("an unregistered file in docs/ is a duplicate candidate").
2. Every ruff.toml per-file-ignore points at a file that EXISTS (the
   rover_brain_live.py stale-ignore class).
3. No TODO/FIXME/XXX/HACK markers in vnp_sim/ (the repo carries zero; a
   task belongs on the PLAN board or a night journal, not in code).
4. Every committed PNG in reports/ is REFERENCED by some markdown (the
   night-14 screenshot-duplicate rule: unreferenced + reproducible = junk).
5. No script sets the phantom WARP_MAX_SURFACE_STEPS/TICKS knobs (the
   night-19 dead-knob class; the real budget knobs are WARP_SURFACE_*).
6. The design-channel dry bound mirrors the CANONICAL genome bounds
   (DRY_MIN/DRY_MAX) in the bot's default limits -- the five-copy hand-
   written bound drifted to 400 t once; pinned so it cannot drift again.
7. The bot's stdlib-only engine tables SYNC with the sim's ENGINES roster
   (LESSONS_LEARNED §7: the tables were a drift channel once).
8. No POSITIVE game framing in living code/client/scripts/tests and
   the root documents («геймплей/игрок/player», «ядро игры/core of the
   game"): LESSONS §10, night 23 (negations like «не игра» stay legal;
   dated reports and changelog archives are immutable history).
9. No tracked blob exceeds the delivery size policy (10 MB, 1/10 of
   the GitHub 100 MB hard limit): the night-32 incident committed the
   Godot editor binary (146,414,384 B) and a copy of von54.bundle
   (78,088,261 B) -- the push became impossible and the von55 delivery
   bundle bloated to 156 MB; the gate fails the build BEFORE a bundle
   ever ships.
10. .gitignore pins the junk classes of rule 9 (tools/godot/ for the
    local editor binary, *.bundle for delivery bundle copies).

These guards are deliberately conservative: they only pin things that are
REGISTRY/STRUCTURE facts, not style.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")

REPO = Path(__file__).resolve().parents[1]


def _section(markdown: str, start: str, end: str) -> str:
    i = markdown.find(start)
    assert i >= 0, f"section marker {start!r} missing"
    j = markdown.find(end, i + len(start))
    assert j >= 0, f"end marker {end!r} missing after {start!r}"
    return markdown[i:j]


# ---------------- 1. the docs/ registry (instructions.md §3.8) ---------------
def test_every_docs_file_is_registered_in_the_document_map() -> None:
    instructions = (REPO / "instructions.md").read_text(encoding="utf-8")
    the_map = _section(instructions, "## 3.8.", "### 3.9.")
    unregistered = []
    for f in sorted((REPO / "docs").rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(REPO).as_posix()
        if rel.startswith("docs/adr/"):
            if "docs/adr/" not in the_map:
                unregistered.append(rel)
            continue
        if rel not in the_map:
            unregistered.append(rel)
    assert not unregistered, (
        "docs/ files missing from the instructions.md §3.8 document map "
        f"(register them or move them to reports/): {unregistered}"
    )


# ---------------- 2. ruff per-file-ignores reference real files ------------
def test_ruff_per_file_ignores_target_existing_files() -> None:
    import re

    ruff = (REPO / "ruff.toml").read_text(encoding="utf-8")
    missing = []
    for m in re.finditer(r'^"([^"]+)"\s*=\s*\[', ruff, re.M):
        target = m.group(1)
        # glob patterns from ruff are respected; repo uses plain paths
        if "*" in target:
            continue
        if not (REPO / target).exists():
            missing.append(target)
    assert not missing, (
        f"ruff.toml per-file-ignores target files that do not exist: {missing}"
    )


# ---------------- 3. no TODO/FIXME markers in the sim source ---------------
def test_no_todo_fixme_markers_in_vnp_sim() -> None:
    offenders = []
    for f in sorted((REPO / "vnp_sim").rglob("*.py")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for marker in ("TODO", "FIXME", "XXX:", "HACK:"):
                if marker in line:
                    offenders.append(f"{f.relative_to(REPO)}:{n}: {marker}")
    assert not offenders, (
        "TODO/FIXME-style markers found (put the task on the PLAN board "
        f"or in the night journal instead): {offenders}"
    )


# ---------------- 4. committed PNGs are referenced by markdown --------------
def test_reports_pngs_are_referenced_by_markdown() -> None:
    pngs = sorted((REPO / "reports").glob("*.png"))
    assert pngs, "expected the pinned evidence PNGs to exist"
    haystack_files = [REPO / "README.md", REPO / "CHANGELOG.md",
                      REPO / "PLAN.md", REPO / "RESEARCH.md",
                      REPO / "instructions.md"]
    haystack_files += sorted((REPO / "docs").rglob("*.md"))
    haystack_files += sorted((REPO / "reports").rglob("*.md"))
    haystack = "\n".join(f.read_text(encoding="utf-8") for f in haystack_files)
    unreferenced = [
        p.name for p in pngs if p.name not in haystack
    ]
    assert not unreferenced, (
        "reports/ carries PNGs no markdown references (night-14 rule: "
        "unreferenced + reproducible screenshots are junk -- either "
        f"reference the PNG or delete it): {unreferenced}"
    )


# ---------------- 5. the phantom warp knobs stay dead ------------------------
def test_no_script_sets_the_phantom_warp_knobs() -> None:
    """The guarded class is the ASSIGNMENT `simmod.WARP_MAX_SURFACE_* = ...`
    (an attribute the sim never read). Honest NOTE comments MENTIONING the
    dead knobs are fine -- they are the tombstones."""
    import re

    offenders = []
    pat = re.compile(r"WARP_MAX_SURFACE_(STEPS|TICKS)\s*=\s*[^=]")
    for f in sorted((REPO / "scripts").glob("*.py")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                offenders.append(f"{f.name}:{n}: {line.strip()}")
    assert not offenders, (
        "scripts/ assigns WARP_MAX_SURFACE_STEPS/TICKS -- attributes the sim "
        "never reads (the real budget knobs are WARP_SURFACE_WINDOW/BUDGET/"
        f"DUTY + WARP_MAX_DECIDE_ROUNDS): {offenders}"
    )


# ---------------- 6. the design bounds mirror the canonical genome bounds ---
def test_bot_default_design_limits_mirror_the_canonical_genome_bounds() -> None:
    from vnp_sim.units.my_bot import Bot
    from vnp_sim.universe.genome import DRY_MAX, DRY_MIN

    bot = Bot(
        ship_id="probe-01",
        intel={"stars": [], "planets": []},
        rng=None,
    )
    assert bot.design_limits["dry_kg"] == [DRY_MIN, DRY_MAX], (
        "the bot's conservative default dry bound must equal the canonical "
        "genome bound (DRY_MIN/DRY_MAX) -- the hand-copied 400 t drift class"
    )
    assert (DRY_MIN, DRY_MAX) == (100_000.0, 320_000.0)  # the derivation holds
    # N46 (canon 17.4, dated 2026-12-46): the rover complement's ZBO cooler
    # band mirrors the same way -- the stdlib-only bot CARRIES a copy of the
    # sim's design_limits entry [0, DRONE_ZBO_MAX], so the pin catches drift
    # in either book (the sim-side band is pinned by the N46-S1 matrix's
    # design_limits observation pin).
    from vnp_sim.engineering.drone import DRONE_ZBO_MAX

    assert bot.design_limits["rover_zbo_coolers"] == [0, DRONE_ZBO_MAX] == [0, 1]


# ---------------- 7. the bot's engine tables sync with the sim roster -------
def test_bot_engine_tables_sync_with_the_sim_roster() -> None:
    """LESSONS_LEARNED §7: the stdlib-only bot CARRIES COPIES of the roster
    (its contract forbids imports); the copies must not drift from the sim's
    single source (universe/propulsion.ENGINES). The solar-sail family is
    INTENTIONALLY absent from the bot's km/s tables (ue = inf; the sail is
    never a blind-mutation ladder run, only a per-stage proposal) -- pinned
    here so the exclusion stays explicit."""
    import vnp_sim.units.my_bot as mb
    from vnp_sim.universe.propulsion import ENGINES

    for table in (mb.UE_BY_ENGINE, mb.ENGINE_THRUST_KN, mb.ENGINE_MODULE_MASS_KG):
        assert "solar-sail" not in table, (
            "the bot's finite numeric tables must not carry the ue=inf sail"
        )
    for name, engine in ENGINES.items():
        if name == "solar-sail":
            continue
        assert mb.UE_BY_ENGINE[name] == pytest.approx(engine.ue_kms, rel=1e-9), (
            f"bot UE_BY_ENGINE[{name}] drifted from the roster"
        )
        assert mb.ENGINE_THRUST_KN[name] == pytest.approx(
            engine.thrust_kn, rel=1e-9
        ), f"bot ENGINE_THRUST_KN[{name}] drifted from the roster"
        assert mb.ENGINE_MODULE_MASS_KG[name] == pytest.approx(
            engine.engine_mass_kg, rel=1e-9
        ), f"bot ENGINE_MODULE_MASS_KG[{name}] drifted from the roster"


# ---------------- 8. the game-wording gate (LESSONS §10) --------------------
def test_no_game_wording_in_living_code_and_docs() -> None:
    """LESSONS_LEARNED §10 / VON-NEUMANN-RESEARCH-PROGRAM §1: VON is a
    SIMULATION, not a game. The ban is on POSITIVE game framing:
    «геймплей/gameplay», «игрок» (and Russian inflections carrying the
    stem), standalone English "player", and the «ядро игры / core of the
    game» class the constitution itself carried until night 23
    (instructions.md:427, fixed together with the galaxy_conquest_* ->
    galaxy_reach_* script renames). NEGATIONS stay legal and are the
    rule's own text («не игра», «not a game pickup», «no game logic in
    client»), so the patterns are deliberately narrow. History is never
    rewritten: reports/, docs/CHANGELOG-archive-*, the append-only
    CHANGELOG.md and the owner's file «улучшение физики.md» are out of
    scope; root documents are gated only on the «core of the game» class
    because PLAN/RESEARCH quote the ban itself."""
    import re

    offenders = []
    cyrillic = re.compile(r"геймплей|игрок|ядро игры", re.I)
    latin = re.compile(r"gameplay|core of the game|\bplayer\b", re.I)
    text_suffixes = {".py", ".gd", ".tscn", ".json", ".toml", ".cfg",
                     ".godot", ".uid", ".bat", ".sh", ".yml", ".md", ".txt"}
    for d in ("vnp_sim", "client_godot", "scripts", "tests"):
        for f in sorted((REPO / d).rglob("*")):
            if not f.is_file() or f.suffix not in text_suffixes:
                continue
            if f.name == "test_repo_hygiene.py":
                # the gate PINS the banned vocabulary in its own docstring
                # and patterns (a quote of the ban, not a violation)
                continue
            for n, line in enumerate(
                f.read_text(encoding="utf-8").splitlines(), 1
            ):
                if cyrillic.search(line) or latin.search(line):
                    offenders.append(
                        f"{f.relative_to(REPO).as_posix()}:{n}: {line.strip()[:80]}"
                    )
    for name in ("README.md", "PLAN.md", "RESEARCH.md", "instructions.md"):
        f = REPO / name
        for n, line in enumerate(
            f.read_text(encoding="utf-8").splitlines(), 1
        ):
            if re.search(r"ядро игры|core of the game", line, re.I):
                offenders.append(f"{name}:{n}: {line.strip()[:80]}")
    assert not offenders, (
        "game-framing wording found in living files (LESSONS §10: VON is a "
        "simulation, not a game -- reword; history in reports/ and the "
        f"changelog archives stays untouched): {offenders}"
    )


def test_ai_prompt_carries_no_retired_physics_literals() -> None:
    """N31-C (night 31, C4-2/3/6/7): the runtime ships
    docs/ai_system_prompt.md VERBATIM to the external model
    (manual.load_system_prompt) -- a physics number retired by a
    program slice must never keep teaching the LLM the old model. The
    banned literals are the pre-sourcing values each closed item
    replaced (V-10 rigs, V-13 ISRU windows, V-14 remelt energies,
    V-15 the measured copper crust, V-12 the Pewee range). A violation
    is a SYNC BUG in the slice that closed the item, caught here the
    same night instead of living as an LLM planning lie (the audit
    measured the copper claim 214x off the kernel's sourced 7 ppm)."""
    prompt = (REPO / "docs" / "ai_system_prompt.md").read_text(
        encoding="utf-8"
    )
    banned = {
        "медь 0.15%": "V-15: the measured Apollo-17 copper is 7 ppm",
        "Ti 1.8": "V-14: remelt prep is 0.72 MJ/kg at the sourced table",
        "SiC 3.6": "V-14: remelt prep is 0.72 MJ/kg at the sourced table",
        "параллельных линий": (
            "V-10: rigs do not multiply the energy budget -- the counter is "
            "the future machine-rate ceiling"
        ),
        "параллельные линии": (
            "V-10: rigs do not multiply the energy budget"
        ),
        "запускает часы": (
            "V-13: a fresh window's FIRST call harvests the idle batch"
        ),
        "8.72": "V-12: the rover flies the Pewee (ue 8,286.62 m/s)",
    }
    for literal, why in banned.items():
        assert literal not in prompt, (
            f"the prompt still teaches the retired value «{literal}» "
            f"({why})"
        )


def test_ship_fuel_kg_writes_live_only_in_the_tank_primitives() -> None:
    """N32/B-2 (TZ-CORE-1-VARIANT-B §1.1): `Ship.fuel_kg` on a DESIGNED
    stack is the SUM of the live per-stage stocks -- a write that bypasses
    the tank primitives desyncs the pool from the tanks and every guard
    downstream reads a lie. This gate pins the COMPLETE whitelist of
    write sites: the Ship primitives themselves (the resync, the uniform
    legacy branches inside them), the uniform-only single-float branches
    at the fleet/economy seams the primitives deliberately keep inline
    (the leak charge, the uniform bench, the uniform nav debit), the
    spawn pool clamp (the load BEFORE the fill policy distributes it),
    and the UNIT/rover tanks (a separate ledger -- `Unit.fuel_kg`, not
    the ship pool). A new write site must either go through a primitive
    or consciously extend this whitelist with a dated reason."""
    import ast

    whitelist = {
        ("vnp_sim/universe/sim.py", "_sync_fuel_from_stocks"),
        ("vnp_sim/universe/sim.py", "fill_stage_tanks"),
        ("vnp_sim/universe/sim.py", "draw_stage_fuel"),
        ("vnp_sim/universe/sim.py", "draw_tanks_ordered"),
        ("vnp_sim/universe/sim.py", "set_tanks"),
        ("vnp_sim/universe/sim.py", "draw_cluster_fuel"),
        ("vnp_sim/universe/fleet.py", "_charge_leak"),
        ("vnp_sim/universe/fleet.py", "refit_drive"),
        ("vnp_sim/universe/fleet.py", "_nav_correction_burn"),
        ("vnp_sim/universe/reproduction.py", "spawn_ship"),
        ("vnp_sim/units/unit.py", "__init__"),
        ("vnp_sim/units/unit.py", "from_dict"),
        ("vnp_sim/world/state.py", "_tick_refuel"),
        ("vnp_sim/world/state.py", "import_unit"),
    }
    offenders: list[str] = []
    for f in (REPO / "vnp_sim").rglob("*.py"):
        rel = f.relative_to(REPO).as_posix()
        tree = ast.parse(f.read_text(encoding="utf-8"))
        stack: list[str] = [""]
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stack.append(node.name)
        # walk with function context (recursive visitor)
        def _walk(t, fn, rel=rel):
            if isinstance(t, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn.append(t.name)
                for ch in ast.iter_child_nodes(t):
                    _walk(ch, fn, rel)
                fn.pop()
                return
            if isinstance(t, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                targets = t.targets if isinstance(t, ast.Assign) else [t.target]
                for tgt in targets:
                    if not (isinstance(tgt, ast.Attribute) and tgt.attr == "fuel_kg"):
                        continue
                    # UNIT/rover tanks are a SEPARATE ledger (Unit.fuel_kg,
                    # never the ship pool): a receiver named rover/unit --
                    # or any `...units[...]` subscript -- is the unit book.
                    base = tgt.value
                    if isinstance(base, ast.Subscript):
                        base = base.value
                    recv = (
                        base.id if isinstance(base, ast.Name) else
                        base.attr if isinstance(base, ast.Attribute) else "?"
                    )
                    if recv in ("rover", "unit", "u", "away_rover",
                                "far_unit", "units") or recv.endswith("units"):
                        continue
                    if (rel, fn[-1] or "<module>") not in whitelist:
                        offenders.append(f"{rel}:{tgt.lineno}: {fn[-1] or '<module>'}")
            for ch in ast.iter_child_nodes(t):
                _walk(ch, fn, rel)
        _walk(tree, [])
    assert not offenders, (
        "Ship.fuel_kg written outside the tank primitives (B-2: the pool is "
        "the SUM of the live stocks -- route the write through "
        "draw_*/fill_stage_tanks/set_tanks or extend the whitelist with a "
        f"dated reason): {offenders}"
    )


# ------- 9. no tracked blob over the delivery size policy (night 34) -------
MAX_TRACKED_BLOB_BYTES = 10 * 1024 * 1024  # policy: 1/10 of GitHub's 100 MB


def test_no_tracked_blob_exceeds_the_size_policy() -> None:
    """Night-32 incident (2026-12-21, the von54/von55 delivery failure):
    the shift committed the Godot editor binary itself
    (tools/godot/godot, 146,414,384 B -- over the GitHub 100 MB/file hard
    limit, so the push could never succeed) plus a copy of the von54.bundle
    delivery artifact (78,088,261 B); the range bundle von55 bloats to 156 MB
    and would not even download. Policy: no tracked blob over 10 MB (the
    honest ceiling is the ~0.9 MB report PNG fixtures). The gate walks the
    INDEX so it fails BEFORE history, not after a broken push."""
    import subprocess

    ls = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-s"],
        capture_output=True, text=True, check=True,
    ).stdout
    paths: dict[str, str] = {}
    for line in ls.splitlines():
        meta, path = line.split("\t", 1)
        paths.setdefault(meta.split()[1], path)
    out = subprocess.run(
        ["git", "-C", str(REPO), "cat-file", "--batch-check"],
        input="\n".join(paths) + "\n", capture_output=True, text=True,
        check=True,
    ).stdout
    offenders: list[str] = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "blob":
            size = int(parts[2])
            if size > MAX_TRACKED_BLOB_BYTES:
                offenders.append(f"{paths[parts[0]]}: {size} B")
    assert not offenders, (
        "tracked blobs over the 10 MB delivery policy (the GitHub hard "
        "limit is 100 MB/file -- the von54/von55 incident class): move "
        "the file out of the repo, untrack it and pin it in .gitignore: "
        f"{offenders}"
    )


# ------- 10. .gitignore pins the delivery junk (night 34) -------------------
def test_gitignore_pins_the_delivery_junk() -> None:
    """The structural twin of rule 9: the junk classes of the night-32
    incident stay IGNORED so they can never enter the index again --
    tools/godot/ (the local Godot editor binary; the parse gates discover
    it in tools/ and skip honestly where it is absent) and *.bundle
    (delivery bundles are built OUTSIDE the repo, never committed)."""
    gi = (REPO / ".gitignore").read_text(encoding="utf-8")
    assert "tools/godot/" in gi, (
        ".gitignore lost the tools/godot/ pin (night-32 incident class: "
        "the Godot editor binary must stay untracked)"
    )
    assert "*.bundle" in gi, (
        ".gitignore lost the *.bundle pin (night-32 incident class: "
        "delivery bundles are built outside the repo)"
    )
