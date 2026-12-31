"""The agent's long-term memory (§58.2 memory.py; PHASE 9 slice §59).

PHASE 8 scope: a FIXED skeleton the runtime reads/writes. PHASE 9 slice
(instructions.md §59) adds the evolution of that memory WITHOUT touching
the fleet path (I-1): memory is data the AI sees, never physics it drives.

- goals: the agent's declared plan stack (short strings);
- visited: the worlds the craft has been at (planet ids);
- refusals: the learned refusal ledger (reason -> count) -- "the fire the
  probe already put its hand into";
- notes: free-form facts the agent wrote to itself (<= 32 entries);
- degraded: the honest degradation flag (§59.4) -- 3 refusals in a row.

The memory lives on the ship (`Ship.ai_memory`, a plain dict) so it is
snapshotted with the fleet and offered back to the policy in every
observation packet. Nothing in the kernel reads it.

PHASE 9 additions (all gated by VON_AI_RUNTIME at the call sites):

- inherit_memory(parent, child): the PRUNED inheritance at build_child --
  the child starts with what the parent actually SAW (visited worlds, the
  learned refusals ledger, recent notes) and NO goals of its own;
- ai_fitness(ship): the deterministic effectiveness verdict (§59.3) from
  the counters and the memory -- the future selection input.
- inherit_memory(parent, child, rng=...) -- SLICE 2 (§59.5): weighted
  memory mutations. The refusal ledger becomes FLOAT-WEIGHTED and mutates
  on the registered stream `genome:<child_id>mem`: each inherited refusal
  is wholly forgotten with probability FORGET_PROB; a survivor's weight
  decays by exp(-FORGET_LAMBDA) and jitters multiplicatively. Fresh
  refusals add 1.0 -- recent experience outweighs forgotten ancestry.
"""

from __future__ import annotations

import math
from typing import Any

NOTES_LIMIT = 32
GOALS_LIMIT = 8
# The inheritance caps (§59.1): a child starts with a PRUNED copy, not the
# whole ledger -- the memory "mutates" in volume every generation.
INHERIT_REFUSALS_LIMIT = 16
INHERIT_NOTES_LIMIT = 16
# Degradation (§59.4): this many consecutive refused decisions flag the
# agent as degraded (an honest indicator, never a fleet-path change).
DEGRADATION_STREAK = 3
REFUSAL_PENALTY = 2.0
CHILDREN_REWARD = 100.0
VISIT_REWARD = 10.0
DEGRADED_PENALTY = 50.0
# Slice 2 (§59.5): the weighted-mutation constants. The ТЗ pins them here
# so the evolution of memory cannot be silently re-tuned.
FORGET_PROB = 0.35          # an inherited refusal is wholly forgotten
FORGET_LAMBDA = 0.18        # exponential weight decay per generation
WEIGHT_JITTER_SIGMA = 0.25  # multiplicative jitter on a surviving weight
MIN_WEIGHT = 0.05           # the floor: quieter entries are erased
# Slice 3 (§59.6): the agent SPECIALIZATION. The role is a stable lineage
# label (the panel and the future selection read it); it mutates 30% of
# the time so the lineages do not ossify. NEVER a physics input (I-1).
ROLE_INHERIT_PROB = 0.7
# GEO-11 slice 3 (TZ PART XX 61.6): the geological knowledge record --
# the caps keep the per-planet geo record bounded (the ship-level map is
# the INHERITANCE record, not the working map: the rover's BeliefStore
# stays the working memory; this rides ai_memory for the lineage).
GEO_MEASUREMENTS_CAP = 16   # measured cells carried per planet record
GEO_HYPOTHESES_CAP = 8      # hypothesis rows carried per planet record
GEO_DEPOSIT_CAP = 8         # deposit-specific facts per planet record
# The SECOND-HAND confidence an inherited measurement carries (61.6: the
# child inherits the parent's planet measurements as second-hand -- the
# confidence DEGRADES every generation; the VALUES ride verbatim, never
# silently distorted -- the slice-1 measurement-is-a-measurement pin).
GEO_INHERIT_CONF = 0.5
# The provenance markers: "own" = the craft measured it itself;
# f"inherited:{parent_id}" = the immediate ancestor that did.
GEO_PROV_OWN = "own"
# The six-way classification of one planet's geological knowledge
# (TZ PART XX 61.6 -- the table both sides pin):
#   general_science -- (a) confirmed general science: CODE-LEVEL constants
#       (the mineralogy/route tables); the record only CITES them -- public
#       and always inheritable;
#   measurements    -- (b) the planet's measured cells (the parent's own
#       belief measurements for THIS planet id);
#   interpretations  -- (c) the deposit-extent hypotheses (the agent's own
#       claims, never the world's verdict);
#   deposit_facts   -- (d) deposit-specific economic memory (mine/decline
#       verdicts, ledger estimates -- keyed BY PLANET, never applicable
#       to another body);
#   refuted         -- (e) the refuted hypotheses carried at their cost
#       (the error memory, planet-keyed);
#   unknown         -- (f) what the parent never knew: no record at all --
#       the child inherits NOTHING about it (the §63.5 preview).
GEO_CLASSES = (
    "general_science",
    "measurements",
    "interpretations",
    "deposit_facts",
    "refuted",
    "unknown",
)


def empty_memory() -> dict[str, Any]:
    return {"goals": [], "visited": [], "refusals": {}, "notes": []}


def ensure_memory(ship: Any) -> dict[str, Any]:
    mem = getattr(ship, "ai_memory", None)
    if not isinstance(mem, dict):
        mem = empty_memory()
        ship.ai_memory = mem
    for key, default in empty_memory().items():
        mem.setdefault(key, default)
    return mem


def remember_visit(ship: Any, planet_id: str) -> None:
    mem = ensure_memory(ship)
    if planet_id and planet_id not in mem["visited"]:
        mem["visited"].append(str(planet_id))


def remember_refusal(ship: Any, reason: str) -> None:
    """A refusal the agent EXPERIENCED itself: +1.0 to the float weight.

    Slice 2 (§59.5): the ledger is weighted, so an accumulated inherited
    weight must grow, never reset to an integer count (fresh experience
    stacks on top of the decayed ancestry, it does not overwrite it).
    """
    mem = ensure_memory(ship)
    key = str(reason)
    mem["refusals"][key] = round(float(mem["refusals"].get(key, 0.0)) + 1.0, 4)


EXPERIMENTS_LIMIT = 16


def remember_experiment(ship: Any, design: dict, verdict: Any, tick: int = 0) -> None:
    """§60: one TECHNOLOGY EXPERIMENT in the agent's memory.

    The agent proposed a build design, the world returned its verdict
    (None = accepted / a design_invalid:* reason / any other refusal) --
    the pair is what future design proposals learn from. The ledger tail
    is capped (EXPERIMENTS_LIMIT); the design is stored compactly (plain
    JSON-safe scalars only). Gate-gated at the call site; the kernel
    never reads this.
    """
    mem = ensure_memory(ship)
    if "experiments" not in mem or not isinstance(mem.get("experiments"), list):
        mem["experiments"] = []
    compact: dict[str, Any] = {}
    for k, v in (design or {}).items():
        if isinstance(v, (int, float, str, bool)):
            compact[str(k)] = v
    mem["experiments"].append(
        {"tick": int(tick), "design": compact, "verdict": verdict}
    )
    del mem["experiments"][: max(0, len(mem["experiments"]) - EXPERIMENTS_LIMIT)]


def add_note(ship: Any, note: str) -> None:
    mem = ensure_memory(ship)
    note = str(note).strip()[:160]
    if note:
        mem["notes"].append(note)
        del mem["notes"][: len(mem["notes"]) - NOTES_LIMIT]


def inherit_memory(parent: Any, child: Any, rng: Any = None) -> dict[str, Any]:
    """§59.1/§59.5: the child's memory is a PRUNED, MUTATED copy of the
    parent's.

    Deterministic, honest, and evolving: only what the parent actually saw
    transfers; the child's goals start empty. Without `rng` (slice 1) the
    prune is deterministic -- byte-compatible with the accepted slice 1.
    With `rng` (slice 2, the registered stream `genome:<child_id>mem`) the
    refusal ledger becomes FLOAT-WEIGHTED and mutates: each entry is wholly
    forgotten with probability FORGET_PROB, a survivor's weight decays by
    exp(-FORGET_LAMBDA) and jitters multiplicatively, entries below
    MIN_WEIGHT are erased, the top-16 by WEIGHT pass on. The caps ARE the
    mutation -- every generation the inherited ledger narrows. Called from
    build_child ONLY under the AI runtime gate.
    """
    pmem = getattr(parent, "ai_memory", None)
    if not isinstance(pmem, dict):
        return ensure_memory(child)
    mem = ensure_memory(child)
    mem["visited"] = [str(p) for p in pmem.get("visited", [])][:GOALS_LIMIT * 4]
    refusals = dict(pmem.get("refusals", {}) or {})
    if rng is None:
        # Slice 1: the deterministic prune (count order), pinned by tests.
        top = sorted(refusals.items(), key=lambda kv: (-float(kv[1]), kv[0]))
        mem["refusals"] = dict(top[:INHERIT_REFUSALS_LIMIT])
        forgotten = 0
    else:
        # Slice 2 (§59.5): the weighted mutation on the registered stream.
        top = sorted(refusals.items(), key=lambda kv: (-float(kv[1]), kv[0]))
        mutated: dict[str, float] = {}
        forgotten = 0
        for key, weight in top[:INHERIT_REFUSALS_LIMIT]:
            if rng.random() < FORGET_PROB:
                forgotten += 1
                continue
            jitter = max(0.5, 1.0 + rng.uniform(-WEIGHT_JITTER_SIGMA, WEIGHT_JITTER_SIGMA))
            w = float(weight) * math.exp(-FORGET_LAMBDA) * jitter
            if w < MIN_WEIGHT:
                forgotten += 1
                continue
            mutated[key] = round(w, 2)
        mem["refusals"] = mutated
        mem["inherited_from"] = str(getattr(parent, "id", "?"))
    mem["notes"] = [str(n) for n in pmem.get("notes", [])][-INHERIT_NOTES_LIMIT:]
    mem["goals"] = []  # the child makes its own plans
    mem.setdefault("degraded", False)
    # Slice 3 (§59.6): the SPECIALIZATION. ONE draw after the refusal
    # mutations (the ТЗ pins the draw order), same registered stream. An
    # unspecialized parent starts the lineage by telemetry (no draw); a
    # specialized one passes the role with ROLE_INHERIT_PROB, else the
    # role mutates to the birth telemetry (or the NEXT role in ROLES when
    # the telemetry repeats the parent's -- a mutation must change).
    parent_role = pmem.get("role")
    if isinstance(parent_role, str) and parent_role:
        if rng is not None and rng.random() >= ROLE_INHERIT_PROB:
            from vnp_sim.ai.protocol import ROLES, ship_role

            birth_role = ship_role(child)
            if birth_role == parent_role:
                birth_role = ROLES[(ROLES.index(parent_role) + 1) % len(ROLES)]
            mem["role"] = birth_role
        else:
            mem["role"] = parent_role
    elif rng is not None:
        from vnp_sim.ai.protocol import ship_role

        mem["role"] = ship_role(child)
    if rng is None:
        add_note(parent, f"потомок {getattr(child, 'id', '?')} напечатан — память передана")
    else:
        add_note(
            parent,
            f"потомок {getattr(child, 'id', '?')} напечатан — "
            f"память передана с мутацией ({forgotten} отказов забыто)",
        )
    return mem


def vkl_status(kind: str, entry: Any = None) -> str:
    """N60-B (canon §29.1): the DERIVED verification status of one memory
    entry -- a pure classifier over the EXISTING content, nothing new is
    stored (zero anchor rotations). Kinds:

    - "experiments": verified (the world accepted the design, verdict
      None) or refuted (a design_invalid:* refusal) -- a WORLD verdict;
    - "refusals"/"world_scars": verified (the kernel's own refusal
      reasons, the world said no);
    - "visited": observed (the craft was there -- ground truth);
    - "notes"/"role"/"dead_wells": unverified (free-form beliefs and
      design-relative inferences);
    - "geo_worlds" (GEO-5, night 63): unverified -- the worlds'
      richness beliefs the craft MEASURED itself (first-pass survey
      estimates, ~30% honest error; a belief, never the world's
      verdict; the applicability check is the planet-id key itself:
      knowledge about one planet never transfers as generic knowledge
      to another body, TZ 43).
    """
    if kind == "experiments":
        verdict = (entry or {}).get("verdict") if isinstance(entry, dict) else None
        return "refuted" if verdict else "verified"
    if kind in ("refusals", "world_scars"):
        return "verified"
    if kind == "visited":
        return "observed"
    return "unverified"


VKL_UNVERIFIED_KINDS = ("notes", "role", "dead_wells", "geo_worlds")


def vkl_composition(mem: dict[str, Any]) -> dict[str, Any]:
    """N60-B (canon §29.1/§29.5): the K(g) input -- per-kind entry counts
    by derived status for one ledger (the campaign's per-generation
    composition record)."""
    counts: dict[str, int] = {}
    for st in ("verified", "refuted", "observed", "unverified"):
        counts[st] = 0
    counts["verified"] += len(mem.get("refusals", {}) or {})
    scars = mem.get("world_scars") or {}
    counts["verified"] += sum(
        len(v) for v in (scars.get("refused_at") or {}).values()
    )
    counts["verified"] += sum(
        1 for e in mem.get("experiments", []) or []
        if vkl_status("experiments", e) == "verified"
    )
    counts["refuted"] += sum(
        1 for e in mem.get("experiments", []) or []
        if vkl_status("experiments", e) == "refuted"
    )
    counts["observed"] += len(mem.get("visited", []) or [])
    counts["unverified"] += (
        len(mem.get("notes", []) or [])
        + (1 if mem.get("role") else 0)
        + len(scars.get("dead_wells") or [])
        + len(mem.get("geo_worlds") or {})  # GEO-5: the geo knowledge map
    )
    return counts


def inherit_vkl(parent: Any, child: Any, rng: Any = None) -> dict[str, Any]:
    """N60-B (canon §29.2): the POLICY-AWARE inheritance for the H2 axis.

    Reads vnp_sim.ai.INHERIT_POLICY (the batch platform flips it with
    setattr+undo). Semantics per PLAN P5-T04 verbatim:

    - ``all``: every kind transfers (the existing caps; the refusal
      ledger deterministic top-16, no rng mutation);
    - ``verified_only``: the unverified kinds (notes, role, dead_wells)
      are DROPPED -- only world verdicts and observations transfer;
    - ``all_with_mutation``: everything transfers and the UNVERIFIED
      subset MUTATES on the registered stream (dead_wells entries are
      wholly forgotten with FORGET_PROB; role rides the existing
      ROLE_INHERIT_PROB channel; notes keep the existing tail cap);
      the verified subset transfers intact.

    The world_scars mirror (dead_wells + the per-world durable refusal
    counts) transfers with the SAME policy discipline: refused_at is a
    world verdict (verified), dead_wells is a design-relative inference
    (unverified). Returns the structured inheritance event (the
    sim.vkl_log record: policy, per-kind counts, the K(g) composition).
    """
    from vnp_sim.ai import INHERIT_POLICY

    mem = ensure_memory(child)
    pmem = getattr(parent, "ai_memory", None)
    event: dict[str, Any] = {
        "policy": str(INHERIT_POLICY),
        "child": str(getattr(child, "id", "?")),
        "parent": str(getattr(parent, "id", "?")),
        "gen": int(getattr(child, "gen", 1) or 1),
    }
    if not isinstance(pmem, dict):
        event["kinds"] = {}
        event["composition"] = vkl_composition(mem)
        return event

    policy = str(INHERIT_POLICY)
    keep_unverified = policy != "verified_only"
    mutate = policy == "all_with_mutation" and rng is not None

    mem["visited"] = [str(p) for p in pmem.get("visited", [])][:GOALS_LIMIT * 4]
    refusals = dict(pmem.get("refusals", {}) or {})
    top = sorted(refusals.items(), key=lambda kv: (-float(kv[1]), kv[0]))
    mem["refusals"] = dict(top[:INHERIT_REFUSALS_LIMIT])
    mem["experiments"] = [
        dict(e) for e in (pmem.get("experiments", []) or [])
    ][-EXPERIMENTS_LIMIT:]
    # the world-scars mirror: refused_at (verified) always; dead_wells
    # (unverified) only when the policy keeps unverified kinds
    pscars = pmem.get("world_scars") or {}
    refused_at = {
        str(w): {str(k): float(v) for k, v in (reasons or {}).items()}
        for w, reasons in (pscars.get("refused_at") or {}).items()
    }
    scars: dict[str, Any] = {"refused_at": refused_at}
    kinds = {
        "visited": len(mem["visited"]),
        "refusals": len(mem["refusals"]),
        "experiments": len(mem["experiments"]),
        "refused_at": len(refused_at),
    }
    if keep_unverified:
        mem["notes"] = [str(n) for n in pmem.get("notes", [])][-INHERIT_NOTES_LIMIT:]
        parent_role = pmem.get("role")
        if isinstance(parent_role, str) and parent_role:
            if mutate and rng.random() >= ROLE_INHERIT_PROB:
                from vnp_sim.ai.protocol import ROLES, ship_role

                birth_role = ship_role(child)
                if birth_role == parent_role:
                    birth_role = ROLES[(ROLES.index(parent_role) + 1) % len(ROLES)]
                mem["role"] = birth_role
                kinds["role_mutated"] = 1
            else:
                mem["role"] = parent_role
        dead = [str(w) for w in (pscars.get("dead_wells") or [])]
        if mutate:
            survivors = []
            for w in dead:
                if rng.random() < FORGET_PROB:
                    kinds["dead_wells_forgotten"] = (
                        kinds.get("dead_wells_forgotten", 0) + 1
                    )
                    continue
                survivors.append(w)
            dead = survivors
        scars["dead_wells"] = sorted(set(dead))
        # GEO-5 (night 63): the geological knowledge map -- the parent's
        # measured richness beliefs per world. verified_only drops it
        # (an unverified kind); all_with_mutation forgets WHOLE entries
        # with FORGET_PROB (a world's reading is wholly misremembered,
        # never silently distorted -- a measurement survives as a
        # measurement or is lost). Entries carry their planet-id key:
        # the applicability check IS the key (no generic transfer).
        geo = pmem.get("geo_worlds") or {}
        if mutate and geo:
            survivors = {}
            for pid, rec in sorted(geo.items()):
                if rng.random() < FORGET_PROB:
                    kinds["geo_forgotten"] = kinds.get("geo_forgotten", 0) + 1
                    continue
                survivors[str(pid)] = dict(rec)
            geo = survivors
        else:
            geo = {str(pid): dict(rec) for pid, rec in sorted(geo.items())}
        # GEO-11 slice 3 (TZ 61.6): the SURVIVING records pass through the
        # six-way policy -- every transferred entry becomes the CHILD's
        # second-hand geological knowledge (provenance-carrying, the
        # confidence degraded, the grade never 'confirmed' for the child,
        # the hypotheses unverified, the refuted kept at cost). The VALUES
        # ride verbatim (the slice-1 pin: a whole-entry FORGET is the only
        # loss channel, a measurement is never silently distorted); the
        # planets the parent never surveyed produce NO entry -- the child
        # starts geo-blind there (the unknown class).
        geo = {
            str(pid): inherit_geo_record(rec, str(getattr(parent, "id", "?")))
            for pid, rec in geo.items()
        }
        mem["geo_worlds"] = geo
        kinds["geo_worlds"] = len(geo)
        kinds["notes"] = len(mem["notes"])
        kinds["role"] = 1 if mem.get("role") else 0
        kinds["dead_wells"] = len(scars["dead_wells"])
    else:
        kinds["dropped_unverified"] = 1
    mem["world_scars"] = scars
    mem["goals"] = []  # the child makes its own plans
    mem.setdefault("degraded", False)
    event["kinds"] = kinds
    event["composition"] = vkl_composition(mem)
    return event


# ---------------- GEO-11 slice 3 (TZ PART XX 61.6) ----------------
# The geological knowledge record: one planet-keyed dict per surveyed
# body inside ai_memory["geo_worlds"]. The slice-1 row ({"rich", "tick"}
# -- the first-pass survey belief) keeps its keys verbatim; the six-way
# machinery rides ADDITIVE blocks: "science" (the citation), "measured"
# (the cells), "hypotheses" (the structure book), "deposit_facts" (the
# economic memory), "provenance" + "confidence" (the epistemic stamps).
# An old pickle with only {"rich", "tick"} resumes cleanly: every block
# reads as empty, the classification table stays derivable, and the
# writers re-grow it. The truth firewall is absolute: nothing here reads
# world state -- the callers hand in the AGENT'S OWN measurements.


def geo_record(mem: dict[str, Any], planet_id: str) -> dict[str, Any] | None:
    """The planet's geological record -- or None (geo-blind there).

    The applicability check IS the key (TZ 43): a record never leaves
    its planet; a lookup for another body finds NOTHING, never a
    borrowed entry. An absent record is the UNKNOWN class -- nothing
    about that body's deposits is knowable from this ledger."""
    geo = mem.get("geo_worlds") or {}
    rec = geo.get(str(planet_id))
    return rec if isinstance(rec, dict) else None


def _geo_slot(mem: dict[str, Any], planet_id: str) -> dict[str, Any]:
    geo = mem.setdefault("geo_worlds", {})
    rec = geo.get(str(planet_id))
    if not isinstance(rec, dict):
        rec = {}
        geo[str(planet_id)] = rec
    return rec


def geo_note_measurement(
    mem: dict[str, Any],
    planet_id: str,
    site: tuple[int, int],
    mean: float,
    var: float,
    grade: str,
    tick: int = 0,
) -> None:
    """(b) ONE planet measurement the craft made ITSELF.

    The OWN measurement OVERWRITES whatever the slot held: an inherited
    second-hand entry (provenance "inherited:*") is replaced by the
    craft's own reading (61.6: the child's own measurement overwrites
    the prior). Bounded per planet; JSON-safe scalars only."""
    rec = _geo_slot(mem, planet_id)
    cells = rec.setdefault("measured", [])
    key = [int(site[0]), int(site[1])]
    cells[:] = [row for row in cells if row.get("site") != key]
    cells.append(
        {
            "site": key,
            "mean": round(float(mean), 3),
            "var": round(max(1e-6, float(var)), 6),
            "grade": str(grade),
            "provenance": GEO_PROV_OWN,
        }
    )
    del cells[: max(0, len(cells) - GEO_MEASUREMENTS_CAP)]
    rec["tick"] = int(tick)
    rec["provenance"] = GEO_PROV_OWN


def geo_note_hypothesis(
    mem: dict[str, Any],
    planet_id: str,
    cells: tuple[tuple[int, int], ...],
    state: str,
    spent_kj: float = 0.0,
    spent_ops: int = 0,
) -> None:
    """(c)/(e) ONE deposit-extent hypothesis -- the agent's own claim.

    A REFUTED row keeps its PRICE forever (spent_kj / spent_ops -- the
    wrong-hypothesis cost is the record itself, never deleted); the
    hypothesis rows are planet-keyed by construction (they ride the
    planet's record)."""
    rec = _geo_slot(mem, planet_id)
    rows = rec.setdefault("hypotheses", [])
    key = [list(map(int, c)) for c in cells]
    rows[:] = [r for r in rows if r.get("cells") != key]
    rows.append(
        {
            "cells": key,
            "state": str(state),
            "spent_kj": round(float(spent_kj), 3),
            "spent_ops": int(spent_ops),
            "provenance": GEO_PROV_OWN,
        }
    )
    del rows[: max(0, len(rows) - GEO_HYPOTHESES_CAP)]
    rec["provenance"] = GEO_PROV_OWN


def geo_note_deposit_fact(
    mem: dict[str, Any],
    planet_id: str,
    site: tuple[int, int],
    verdict: str,
    reason: str | None = None,
) -> None:
    """(d) ONE deposit-specific economic memory (mine/decline).

    The ledger verdict on one site -- keyed BY PLANET (it rides the
    planet's record; another body's ground never sees it). Bounded:
    the oldest rows go first (deterministic dict order)."""
    rec = _geo_slot(mem, planet_id)
    facts = rec.setdefault("deposit_facts", {})
    facts[f"{int(site[0])},{int(site[1])}"] = {
        "verdict": str(verdict),
        "reason": str(reason or ""),
        "provenance": GEO_PROV_OWN,
    }
    if len(facts) > GEO_DEPOSIT_CAP:
        for k in list(facts)[: len(facts) - GEO_DEPOSIT_CAP]:
            del facts[k]
    rec["provenance"] = GEO_PROV_OWN


def geo_note_science(
    mem: dict[str, Any], planet_id: str, citation: dict[str, Any]
) -> None:
    """(a) the citation of the CONFIRMED GENERAL SCIENCE the record rides.

    The code-level constants (the mineralogy/route tables) are PUBLIC and
    always inheritable -- the record only CITES them (counts/labels,
    never a copy of the science: the same code IS the science, the child
    runs it too)."""
    rec = _geo_slot(mem, planet_id)
    comp = dict(citation) if isinstance(citation, dict) else {}
    rec["science"] = {str(k): v for k, v in comp.items()}
    rec["provenance"] = GEO_PROV_OWN


def geo_classify(mem: dict[str, Any], planet_id: str) -> dict[str, int]:
    """The six-way classification table of one planet's knowledge.

    Counts per class: the science citation (a); the measured cells (b);
    the NON-refuted hypotheses (c); the deposit facts (d); the REFUTED
    hypotheses (e); and ``unknown`` -- 1 exactly when the ledger holds
    NO record for that planet (f: the never-known case; a KNOWN record
    is never unknown, even when it is only the first-pass richness)."""
    out = {c: 0 for c in GEO_CLASSES}
    rec = geo_record(mem, planet_id)
    if rec is None:
        out["unknown"] = 1
        return out
    out["general_science"] = 1 if rec.get("science") else 0
    # the slice-1 "rich" row IS a planet measurement (the first-pass
    # survey belief); the cell rows are the rest (the legacy record
    # classifies as one measurement, never as unknown).
    out["measurements"] = len(rec.get("measured") or []) + (
        1 if rec.get("rich") is not None else 0
    )
    rows = rec.get("hypotheses") or []
    out["interpretations"] = sum(
        1 for r in rows if str(r.get("state")) != "refuted"
    )
    out["refuted"] = sum(
        1 for r in rows if str(r.get("state")) == "refuted"
    )
    out["deposit_facts"] = len(rec.get("deposit_facts") or {})
    return out


def inherit_geo_record(
    rec: dict[str, Any], parent_id: str, conf: float = GEO_INHERIT_CONF
) -> dict[str, Any]:
    """The SIX-WAY policy applied to ONE planet record (61.6).

    Per class: (a) the science citation rides VERBATIM (public, always
    inheritable); (b) the measurements ride as SECOND-HAND -- the values
    verbatim (a measurement is a measurement, never distorted), the
    provenance becomes "inherited:<parent>", and a 'confirmed' grade
    NEVER survives for the child (only the child's own contact
    confirms -- second-hand evidence is at most 'indicated'); (c) the
    non-refuted hypotheses ride UNVERIFIED with the provenance (the
    parent's own state is kept in ``parent_state`` -- the child cannot
    ride the parent's confirmation); (d) the deposit facts ride inside
    the SAME planet key, provenance-stamped (never applicable
    elsewhere); (e) the refuted hypotheses ride at their cost, still
    marked refuted; and nothing else exists -- (f) the unknown stays
    absent by construction (the caller never invents a record). The
    slice-1 keys (rich/tick) ride verbatim; the record-level confidence
    degrades multiplicatively each generation.
    """
    child = dict(rec)
    child["provenance"] = f"inherited:{parent_id}"
    prior = float(rec.get("confidence", 1.0) or 0.0)
    child["confidence"] = round(max(0.0, prior * float(conf)), 4)
    meas = []
    for row in rec.get("measured") or []:
        r = dict(row)
        r["provenance"] = f"inherited:{parent_id}"
        if r.get("grade") == "confirmed":
            r["grade"] = "indicated"  # second-hand never confirms
        meas.append(r)
    child["measured"] = meas[-GEO_MEASUREMENTS_CAP:]
    hy = []
    for row in rec.get("hypotheses") or []:
        r = dict(row)
        state = str(r.get("state"))
        r["provenance"] = f"inherited:{parent_id}"
        if state != "refuted":
            r["parent_state"] = state
            r["state"] = "unverified"
        hy.append(r)  # a refuted row stays refuted WITH its price
    child["hypotheses"] = hy[-GEO_HYPOTHESES_CAP:]
    facts: dict[str, Any] = {}
    for k, v in sorted((rec.get("deposit_facts") or {}).items()):
        f = dict(v) if isinstance(v, dict) else {"verdict": str(v)}
        f["provenance"] = f"inherited:{parent_id}"
        facts[str(k)] = f
    child["deposit_facts"] = facts
    return child


def mirror_world_scars(ship: Any, bot: Any, refusal: Any) -> None:
    """N60-B (canon §29.1): the agent-side scar mirror, called from the
    runtime under (AI_RUNTIME and VKL). Records (a) the bot's learned
    dead_wells set (a design-relative inference -- unverified), and (b)
    the world binding of a durable mining refusal (cell_depleted /
    no_yield / no_ore -- verified world verdicts). Fuel/mass refusals
    are tank STATES, never world scars."""
    from vnp_sim.ai import WORLD_SCAR_REASONS

    mem = ensure_memory(ship)
    scars = mem.setdefault("world_scars", {})
    dead = getattr(bot, "dead_wells", None)
    if isinstance(dead, (set, frozenset, list, tuple)):
        scars["dead_wells"] = sorted(str(w) for w in dead)
    reason = str(refusal) if refusal else ""
    if reason in WORLD_SCAR_REASONS:
        planet = str(getattr(ship, "planet_id", "") or "")
        if planet:
            at = scars.setdefault("refused_at", {})
            reasons = at.setdefault(planet, {})
            reasons[reason] = round(float(reasons.get(reason, 0.0)) + 1.0, 4)


def check_degradation(ship: Any, recent_results: list[Any]) -> bool:
    """§59.4: flag degradation when the last DEGRADATION_STREAK decided
    actions all came back refused. `recent_results` is the rolling window
    of the PREVIOUS cycles' verdicts (None = the world accepted it). The
    flag lives in ai_memory for the panel and the future policy; the fleet
    path is never touched (I-1)."""
    mem = ensure_memory(ship)
    tail = [r for r in recent_results[-DEGRADATION_STREAK:]]
    degraded = len(tail) == DEGRADATION_STREAK and all(tail)
    mem["degraded"] = bool(degraded)
    return degraded


def refusal_share(ship: Any) -> float:
    """Refused decisions / all decided actions (deterministic, 0..1).

    Slice 2 (§59.5): the ledger is float-weighted, so the numerator is the
    WEIGHT sum (an inherited refusal still counts, just decayed).
    """
    counters = getattr(ship, "ai_counters", {}) or {}
    total = int(counters.get("total", 0))
    refusals = float(sum((getattr(ship, "ai_memory", {}) or {}).get("refusals", {}).values()))
    if total <= 0:
        return 0.0
    return min(1.0, refusals / total)


def ai_fitness(ship: Any) -> float:
    """§59.3: the effectiveness verdict (PHASE 9's selection input).

    Deterministic from what the agent DID (counters) and SAW (memory):
    built children dominate, visited worlds reward, refusals and the
    degradation flag cost. Pure function of the ship's state.
    """
    children = int(getattr(ship, "children", 0) or 0)
    visits = len((getattr(ship, "ai_memory", {}) or {}).get("visited", []))
    refusals = float(sum((getattr(ship, "ai_memory", {}) or {}).get("refusals", {}).values()))
    degraded = bool((getattr(ship, "ai_memory", {}) or {}).get("degraded", False))
    score = (
        CHILDREN_REWARD * children
        + VISIT_REWARD * visits
        - REFUSAL_PENALTY * refusals
        - DEGRADED_PENALTY * degraded
    )
    # The refusal SHARE refines the picture for busy agents: a probe that
    # decided 500 times with 5 refusals is healthier than a 12-decision
    # probe with the same 5 refusals.
    share = refusal_share(ship)
    score -= 100.0 * share
    return round(score, 2)


__all__ = [
    "DEGRADATION_STREAK",
    "EXPERIMENTS_LIMIT",
    "FORGET_LAMBDA",
    "FORGET_PROB",
    "GEO_CLASSES",
    "GEO_DEPOSIT_CAP",
    "GEO_HYPOTHESES_CAP",
    "GEO_INHERIT_CONF",
    "GEO_MEASUREMENTS_CAP",
    "GEO_PROV_OWN",
    "GOALS_LIMIT",
    "INHERIT_NOTES_LIMIT",
    "INHERIT_REFUSALS_LIMIT",
    "MIN_WEIGHT",
    "NOTES_LIMIT",
    "ROLE_INHERIT_PROB",
    "VKL_UNVERIFIED_KINDS",
    "WEIGHT_JITTER_SIGMA",
    "add_note",
    "ai_fitness",
    "check_degradation",
    "empty_memory",
    "ensure_memory",
    "geo_classify",
    "geo_note_deposit_fact",
    "geo_note_hypothesis",
    "geo_note_measurement",
    "geo_note_science",
    "geo_record",
    "inherit_geo_record",
    "inherit_memory",
    "inherit_vkl",
    "mirror_world_scars",
    "refusal_share",
    "remember_experiment",
    "remember_refusal",
    "remember_visit",
    "vkl_composition",
    "vkl_status",
]
