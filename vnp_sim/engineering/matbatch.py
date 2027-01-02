"""MFG-1 (TZ-MANUFACTURING-SYSTEM section 5): the material-batch ledger.

The PURE library of the batch entity. A MATERIAL BATCH (TZ 5.2
"Материальная партия") is the unit of tracked metal: a slice of one
material with its OWN facts -- id, origin (the deposit rows that fed it),
mass, booked product, purity and its class, phase, the processing route
and a bounded processing history. The TZ's rule is absolute: two batches
of one material are NEVER automatically identical (5.2: two titanium
batches with different impurities or different processing must not carry
identical mechanical properties just because the name matches) -- so a
batch is a DICT of its own measured/booked facts, never a row of a
global materials table. Purity here is the honest realized share
(booked product / batch mass, computed by the CALLER and only CLIPPED
to [0, 1] here); the class string (smelted / electronic / ...) and the
phase stay the caller's honest labels.

Provenance (TZ 5.3 "Сохранение происхождения") must ride the whole chain
deposit -> mined batch -> concentrate -> extracted material -> blank ->
part -> component -> apparatus, and merging must NOT lose it (5.3: a merged
batch must carry the correct aggregated history and composition). This
ledger enforces
that structurally: the merged batch's deposits are the per-key union
sums, its purity is mass-weighted, its class is the shared class or the
honest "mixed:..." label, its route is the ordered union, and its
history is the capped concatenation of both parents' logs plus the
merge event. A merge of two DIFFERENT materials is an explicit refusal
(``ValueError``), never a silent blend.

The caps -- both registered Class-B administrative simplifications on
the observation/thought ring 64-record precedent of this codebase
(``ai/protocol.py`` ``THOUGHT_LIMIT = 64``: one bounded operational log
per entity, oldest records falling off):
* ``HISTORY_CAP = 64`` -- a batch's own processing log is a bounded
  ring. The registered simplification: the dropped OLDEST tail is
  summarized by the batch's surviving facts (mass, deposits, route,
  purity, class) -- the provenance that matters physically never rode
  the log tail, it rides the books;
* ``LEDGER_CAP = 64`` -- max ACTIVE batches per material before
  administrative consolidation: over the cap the OLDEST batches
  collapse into ONE consolidated batch (mass-weighted books, unioned
  deposits -- the metal's age, origin and composition survive the
  merge; only the batch COUNT is simplified).

What this module deliberately is NOT:
* the runtime seams (a smelt CREATING a batch, a part build CONSUMING
  one) are the integrator's work in the upper layers -- this module is
  the pure ledger arithmetic those seams call. It imports NOTHING from
  ``vnp_sim`` (the layer contract: engineering never reaches up into
  world/universe, and the batch ledger needs no sim state at all --
  every function is deterministic arithmetic over its arguments, with
  sorted iteration wherever a map is built);
* no physics numbers of its own: masses, purities and deposit rows are
  BOOKS the caller keeps honest; this module only conserves them
  (exact-float sums, mass-weighted means, proportional splits) and
  refuses the dishonest moves (the material-mismatched merge, the
  whole-batch "split");
* JSON-safe by construction: every value in a batch is
  str/int/float/list/dict -- the ship state pickles AND JSON
  round-trips the ledger verbatim.
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Section 1. The caps (every bound carries its basis)
# ---------------------------------------------------------------------------

#: Per-batch processing-event cap. Basis: the observation/thought ring
#: 64-record precedent of this codebase (``ai/protocol.py``'s
#: ``THOUGHT_LIMIT``). A batch's own history is a bounded operational
#: log: when over the cap the OLDEST events fall off. Registered Class-B
#: administrative simplification (see the module docstring): the recent
#: processing stays inspectable, the ancient steps of the same batch are
#: summarized by its surviving facts.
HISTORY_CAP: int = 64

#: Max ACTIVE batches per material before administrative consolidation.
#: Basis: the same ring 64-record precedent, registered as a Class-B
#: administrative simplification: over the cap the OLDEST batches merge
#: into one consolidated batch (mass-weighted books, unioned deposits
#: -- TZ 5.3 provenance survives; only the batch COUNT is simplified).
LEDGER_CAP: int = 64


def next_bid(ship_id: str, tick: int, material: str, seq: int) -> str:
    """Deterministic batch id: ``f"{ship_id}:{tick}:{material}:{seq}"``.

    The tailings-heap id idiom of this codebase (``economy.py`` builds
    ``heap_id=f"{ship_id}:{tick}:{method}"``): the owner ship, the tick,
    the material and a per-(tick, material) sequence number make every
    batch id unique, ordered by creation time and reproducible -- no rng,
    no uuid, no wall clock ever touches the ledger.
    """
    return f"{ship_id}:{int(tick)}:{material!s}:{int(seq)}"


def create_batch(
    *,
    bid: str,
    material: str,
    mass_kg: float,
    planet_id: str,
    deposits: dict[str, float],
    booked_product_kg: float,
    purity: float,
    purity_class: str,
    phase: str,
    route: list[str],
    tick: int,
) -> dict:
    """Build one material batch (TZ 5.2): a dict of the batch's OWN facts.

    The returned dict carries exactly: ``bid``, ``material``, ``mass_kg``,
    ``planet_id``, ``deposits`` (per-deposit kg rows -- the origin book),
    ``booked_product_kg``, ``purity`` (clipped to [0, 1]), ``purity_class``,
    ``phase``, ``route`` (stage strings, deduplicated preserving order),
    ``created_tick`` and ``history`` (starts with ONE event: ``created``).

    Honesty rules applied here, nothing else:
    * ``purity`` is the CALLER's honest realized share (booked product /
      batch mass) -- this constructor only CLIPS it to [0, 1] (the float
      hygiene of this codebase: a share is a share);
    * ``deposits`` is COPIED (never aliased into the ledger), its
      non-positive rows are DROPPED (a zero/negative origin row is book
      noise) and the keys are SORTED (deterministic dict layout -- the
      JSON round-trip of the ship state never depends on the caller's
      insertion order);
    * ``route`` is deduplicated preserving first-occurrence order (the
      batch passed the stage once; the union order is the processing
      order);
    * every scalar is cast to its canonical JSON-safe type
      (str/int/float) -- the ship state pickles AND JSON round-trips.
    """
    dep: dict[str, float] = {}
    for key in sorted(deposits):
        value = float(deposits[key])
        if value > 0.0:
            dep[key] = value
    seen: set[str] = set()
    route_out: list[str] = []
    for stage in route:
        if stage not in seen:
            seen.add(stage)
            route_out.append(str(stage))
    return {
        "bid": str(bid),
        "material": str(material),
        "mass_kg": float(mass_kg),
        "planet_id": str(planet_id),
        "deposits": dep,
        "booked_product_kg": float(booked_product_kg),
        "purity": min(1.0, max(0.0, float(purity))),
        "purity_class": str(purity_class),
        "phase": str(phase),
        "route": route_out,
        "created_tick": int(tick),
        "history": [{"op": "created", "tick": int(tick), "kg": float(mass_kg)}],
    }


def append_event(batch: dict, op: str, tick: int, kg: float, **facts: Any) -> None:
    """Append one processing event to the batch's bounded history log.

    The event is ``{"op", "tick", "kg", **facts}`` with the facts merged in
    SORTED key order (deterministic layout regardless of the caller's
    kwargs order). When the log exceeds ``HISTORY_CAP`` the OLDEST events
    are dropped -- the registered Class-B simplification: a batch's own
    history is a bounded operational ring (the thought-ring precedent),
    and the dropped tail is summarized by the batch's surviving books
    (mass, deposits, route, purity -- the provenance that matters
    physically never rode the log tail).
    """
    event: dict[str, Any] = {
        "op": str(op),
        "tick": int(tick),
        "kg": float(kg),
    }
    for key in sorted(facts):
        event[key] = facts[key]
    history = batch["history"]
    history.append(event)
    if len(history) > HISTORY_CAP:
        del history[: len(history) - HISTORY_CAP]


def merge_batches(a: dict, b: dict, *, bid: str, tick: int) -> dict:
    """Merge two batches of ONE material into a new batch (TZ 5.3).

    Raises ``ValueError("material mismatch: ...")`` when the materials
    differ: two batches of DIFFERENT materials never merge -- an explicit
    refusal, never a silent blend (a metallurgical cross-contamination is
    not a ledger operation).

    The merged batch (a NEW dict; the parents are not mutated):
    * mass = a.mass + b.mass; deposits = per-key union sums (sorted key
      layout); booked = a.booked + b.booked -- the mass books conserve;
    * purity = mass-weighted mean (a.purity*a.mass + b.purity*b.mass) /
      (a.mass + b.mass) -- an honest blend share, clipped by the
      constructor to [0, 1];
    * purity_class: the shared class when equal, else the honest mixed
      label ``"mixed:" + "+".join(sorted({a_class, b_class}))`` -- a
      mixed batch is never allowed to masquerade as one parent's class
      (the TZ 5.2 rule: same name, honestly different facts);
    * phase and planet from ``a`` (the older parent, list discipline);
    * route = a.route + the stages of b.route absent from a.route (the
      ordered union -- the processing history of both);
    * created_tick = a's (the metal is as old as its oldest part);
    * history = a.history + b.history, capped to the newest
      ``HISTORY_CAP`` events, PLUS one ``"merged"`` event (kg = the merged
      mass) -- provenance is NOT lost on merge (TZ 5.3's demand).
    """
    if a["material"] != b["material"]:
        raise ValueError(
            f"material mismatch: {a['material']!r} vs {b['material']!r} "
            "-- two batches of different materials never merge"
        )
    mass = float(a["mass_kg"]) + float(b["mass_kg"])
    deposits: dict[str, float] = {}
    for key in sorted(set(a["deposits"]) | set(b["deposits"])):
        deposits[key] = max(
            0.0,
            float(a["deposits"].get(key, 0.0)) + float(b["deposits"].get(key, 0.0)),
        )
    booked = float(a["booked_product_kg"]) + float(b["booked_product_kg"])
    if mass > 0.0:
        purity = (
            float(a["purity"]) * float(a["mass_kg"])
            + float(b["purity"]) * float(b["mass_kg"])
        ) / mass
    else:
        purity = 0.0
    class_a = str(a["purity_class"])
    class_b = str(b["purity_class"])
    purity_class = (
        class_a
        if class_a == class_b
        else "mixed:" + "+".join(sorted({class_a, class_b}))
    )
    route_a = [str(stage) for stage in a["route"]]
    route = route_a + [str(stage) for stage in b["route"] if stage not in route_a]
    merged = create_batch(
        bid=bid,
        material=a["material"],
        mass_kg=mass,
        planet_id=a["planet_id"],
        deposits=deposits,
        booked_product_kg=booked,
        purity=purity,
        purity_class=purity_class,
        phase=a["phase"],
        route=route,
        tick=a["created_tick"],
    )
    # The merged batch was not "created", it was MERGED: the history is the
    # capped concatenation of both parents' logs plus the merge event
    # (append_event enforces the cap -- the oldest fall off).
    merged["history"] = [dict(ev) for ev in a["history"]] + [
        dict(ev) for ev in b["history"]
    ]
    append_event(merged, "merged", tick, mass)
    return merged


def split_batch(a: dict, kg: float, *, bid: str, tick: int) -> tuple[dict, dict]:
    """Split ``kg`` out of batch ``a``: returns ``(child, a)``.

    Raises ``ValueError`` when ``kg <= 0`` (nothing is not a split) or
    ``kg >= a.mass`` (a split that consumes everything is not a split --
    that is a draw, and draws retire the batch honestly).

    The child is a NEW batch: mass ``kg``, deposits and booked scaled by
    the mass fraction ``f = kg / a.mass`` (proportional provenance: every
    deposit row rides the child in proportion), purity/class/phase/route
    inherited (a split does not change composition -- the shares are
    mass-invariant), its own ``bid``, ``created_tick = tick``, and history
    = the parent's log SNAPSHOT plus the ``"split-out"`` event.

    The parent is MUTATED IN PLACE (and returned as the second element):
    mass -= kg, deposits and booked scaled by (1 - f), plus the
    ``"split-kept"`` event (kg = the residual the parent kept).
    """
    mass = float(a["mass_kg"])
    if kg <= 0.0:
        raise ValueError(f"split kg must be > 0: {kg!r}")
    if kg >= mass:
        raise ValueError(
            f"split kg must be < the batch mass: {kg!r} >= {mass!r} "
            "-- a split that consumes everything is not a split"
        )
    fraction = float(kg) / mass
    child = create_batch(
        bid=bid,
        material=a["material"],
        mass_kg=kg,
        planet_id=a["planet_id"],
        deposits={
            key: float(a["deposits"][key]) * fraction
            for key in sorted(a["deposits"])
        },
        booked_product_kg=float(a["booked_product_kg"]) * fraction,
        purity=a["purity"],
        purity_class=a["purity_class"],
        phase=a["phase"],
        route=[str(stage) for stage in a["route"]],
        tick=tick,
    )
    child["history"] = [dict(ev) for ev in a["history"]]
    append_event(child, "split-out", tick, float(kg))
    a["mass_kg"] = mass - float(kg)
    a["deposits"] = {
        key: max(0.0, float(a["deposits"][key]) * (1.0 - fraction))
        for key in sorted(a["deposits"])
    }
    a["booked_product_kg"] = max(0.0, float(a["booked_product_kg"]) * (1.0 - fraction))
    append_event(a, "split-kept", tick, float(a["mass_kg"]))
    return child, a


def draw_batches(
    store: list[dict], material: str, kg: float, *, tick: int = 0
) -> dict:
    """FIFO consumption of ``kg`` of ``material`` from the batch store.

    The store's list order IS the physical pile discipline: batches are
    drawn in list order (oldest first) -- old metal never lingers behind
    new metal (the TZ 5.3 chain discipline applied to consumption). Each
    touched batch is decremented PROPORTIONALLY: mass, every deposit row
    and the booked product all scale by the drawn fraction, so purity
    (booked/mass) is invariant under a draw -- composition never changes
    by consumption. A ``"drawn"`` event (kg = the take) lands in each
    touched batch's history.

    A batch drawn to zero mass is REMOVED from the store (retired -- the
    additive-save rule of this codebase: zero rows never linger; the
    book dies with the batch, the drawn facts live in the result).

    Short draws are NOT an error: the ledger never draws more than it
    holds -- when the store cannot cover ``kg`` the result carries
    ``"short": True`` and ``drawn_kg < kg``; the CALLER decides what a
    short draw means (refuse the order, top up, wait -- the ledger only
    reports the physical truth).

    Returns ``{"drawn_kg": float, "short": bool, "bids": [...in draw
    order...], "deposits": {did: kg drawn}, "booked_kg": float}`` -- the
    drawn deposits aggregated per deposit id (sorted key layout, the
    caller's provenance booking), the booked product total, and the
    touched batch ids in draw order.
    """
    drawn = 0.0
    remaining = float(kg)
    bids: list[str] = []
    deposits_drawn: dict[str, float] = {}
    booked_drawn = 0.0
    i = 0
    while i < len(store) and remaining > 0.0:
        batch = store[i]
        if batch.get("material") != material:
            i += 1
            continue
        mass = float(batch.get("mass_kg", 0.0))
        if mass <= 0.0:
            # Zero-mass rows never linger: retire on sight.
            del store[i]
            continue
        take = mass if mass <= remaining else remaining
        fraction = take / mass
        batch["mass_kg"] = mass - take
        residual: dict[str, float] = {}
        for key in sorted(batch["deposits"]):
            value = float(batch["deposits"][key])
            drawn_share = value * fraction
            residual[key] = max(0.0, value - drawn_share)
            if drawn_share > 0.0:
                deposits_drawn[key] = deposits_drawn.get(key, 0.0) + drawn_share
        batch["deposits"] = residual
        booked = float(batch["booked_product_kg"])
        batch["booked_product_kg"] = max(0.0, booked - booked * fraction)
        booked_drawn += booked * fraction
        append_event(batch, "drawn", tick, take)
        bids.append(str(batch["bid"]))
        drawn += take
        remaining -= take
        if remaining < 0.0:
            remaining = 0.0
        if float(batch["mass_kg"]) <= 0.0:
            del store[i]
            continue
        i += 1
    return {
        "drawn_kg": drawn,
        "short": remaining > 0.0,
        "bids": bids,
        "deposits": {key: deposits_drawn[key] for key in sorted(deposits_drawn)},
        "booked_kg": booked_drawn,
    }


def ledger_mass(store: list[dict], material: str) -> float:
    """Sum of the ACTIVE batch masses of one material in the store.

    The honest ledger total (deterministic list-order float sum); retired
    batches contribute nothing -- they are not in the store anymore.
    """
    total = 0.0
    for batch in store:
        if batch.get("material") == material:
            total += float(batch.get("mass_kg", 0.0))
    return total


def consolidate(
    store: list[dict], material: str, *, bid: str, tick: int
) -> dict | None:
    """Administratively consolidate an over-cap material run.

    Registered Class-B administrative simplification (the module
    docstring): when the material's ACTIVE batch count exceeds
    ``LEDGER_CAP``, the OLDEST batches -- ALL BUT THE NEWEST ONE, in list
    order -- collapse into ONE consolidated batch. Provenance is NOT lost
    (TZ 5.3): the consolidated books are mass-weighted (purity) and
    unioned (deposits, per-key sums), the route is the ordered union plus
    the ``"consolidated"`` stage, and the history is the capped
    concatenation of every original's log plus the ``"consolidated"``
    event. Only the batch COUNT is simplified.

    Splice discipline: the originals are removed and the consolidated
    batch takes the HEAD of the material's run -- the old metal stays
    AHEAD of the newest batch, so the FIFO pile discipline survives the
    consolidation (the consolidated metal is drawn before the young
    batch; age order is never inverted administratively). Other
    materials' rows are untouched.

    Deterministic: the aggregation runs in list order (fixed float sum
    order, sorted deposit-key layout). Returns the consolidated batch
    dict (also inserted into the store), or ``None`` when the material
    is at or under the cap (nothing to administer).
    """
    indices = [
        i for i, batch in enumerate(store) if batch.get("material") == material
    ]
    if len(indices) <= LEDGER_CAP:
        return None
    merge_indices = indices[:-1]  # ALL but the newest one (list order = age order)
    originals = [store[i] for i in merge_indices]
    first = originals[0]
    mass = 0.0
    booked = 0.0
    purity_acc = 0.0
    for batch in originals:
        mass += float(batch["mass_kg"])
        booked += float(batch["booked_product_kg"])
        purity_acc += float(batch["purity"]) * float(batch["mass_kg"])
    deposits: dict[str, float] = {}
    for batch in originals:
        for key in sorted(batch["deposits"]):
            deposits[key] = deposits.get(key, 0.0) + float(batch["deposits"][key])
    classes = {str(batch["purity_class"]) for batch in originals}
    if len(classes) == 1:
        purity_class = next(iter(classes))
    else:
        purity_class = "mixed:" + "+".join(sorted(classes))
    route: list[str] = []
    for batch in originals:
        for stage in batch["route"]:
            if stage not in route:
                route.append(str(stage))
    if "consolidated" not in route:
        route.append("consolidated")
    consolidated = create_batch(
        bid=bid,
        material=material,
        mass_kg=mass,
        planet_id=first["planet_id"],
        deposits={key: deposits[key] for key in sorted(deposits)},
        booked_product_kg=booked,
        purity=(purity_acc / mass if mass > 0.0 else 0.0),
        purity_class=purity_class,
        phase=first["phase"],
        route=route,
        tick=first["created_tick"],
    )
    consolidated["history"] = [
        dict(ev) for batch in originals for ev in batch["history"]
    ]
    append_event(consolidated, "consolidated", tick, mass)
    for i in reversed(merge_indices):
        del store[i]
    store.insert(indices[0], consolidated)
    return consolidated


def batch_validate(b: dict) -> list[str]:
    """Integrity check of one batch dict -- the test/tamper helper.

    Returns ``[]`` when the batch is clean, else the honest complaint
    strings in a FIXED order (deterministic diagnostics):
    * ``mass_kg > 0`` (an empty batch is a retired row, not a ledger row);
    * every ``deposits`` value >= 0 (an origin book never goes negative);
    * ``booked_product_kg`` in [0, mass] (the realized product share is
      bracketed by the batch it came from);
    * ``purity`` in [0, 1] (a share is a share);
    * ``history`` length <= ``HISTORY_CAP`` (the ring holds);
    * ``bid`` is a str; ``route`` is a list (the JSON-safe shapes).
    """
    complaints: list[str] = []
    mass = b.get("mass_kg")
    if not (isinstance(mass, (int, float)) and mass > 0.0):
        complaints.append(f"mass_kg must be > 0: {mass!r}")
    deposits = b.get("deposits")
    if not isinstance(deposits, dict):
        complaints.append(f"deposits must be a dict of rows: {deposits!r}")
    else:
        for key in sorted(deposits):
            value = deposits[key]
            if not (isinstance(value, (int, float)) and value >= 0.0):
                complaints.append(f"deposits[{key!r}] must be >= 0: {value!r}")
    booked = b.get("booked_product_kg")
    if isinstance(mass, (int, float)) and mass > 0.0:
        if not (isinstance(booked, (int, float)) and 0.0 <= booked <= mass):
            complaints.append(f"booked_product_kg must be in [0, mass_kg]: {booked!r}")
    purity = b.get("purity")
    if not (isinstance(purity, (int, float)) and 0.0 <= purity <= 1.0):
        complaints.append(f"purity must be in [0, 1]: {purity!r}")
    history = b.get("history")
    if not isinstance(history, list):
        complaints.append(f"history must be a list of events: {history!r}")
    elif len(history) > HISTORY_CAP:
        complaints.append(
            f"history length {len(history)} exceeds HISTORY_CAP {HISTORY_CAP}"
        )
    bid = b.get("bid")
    if not isinstance(bid, str):
        complaints.append(f"bid must be a str: {bid!r}")
    route = b.get("route")
    if not isinstance(route, list):
        complaints.append(f"route must be a list of stages: {route!r}")
    return complaints
