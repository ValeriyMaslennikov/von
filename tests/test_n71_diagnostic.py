"""N71-B pins: the designed-fleet VIABILITY DIAGNOSTIC instrument
(scripts/n71_designed_diagnostic.py) -- the campaign-readiness gate the
PREREG-H1-DESIGNED-DIAGNOSTIC.md "Consequences" list requires to be
re-measured after the founder re-specification.

The prereg's registered fact (measured on f995b16, re-measured by the N71
probe on d15d0b8): the OLD designed founder specs are physically
incoherent at the cradle -- the chemical lifter can neither land nor hop
with a full tank, the NTP ferry's cheapest hop and landing ticket both
exceed its 540 t pool -- so 2 of 3 founders strand at spawn and die
``stranded_in_orbit`` by y ~ 7.6. The instrument exists so the
re-specified fleet (the parallel N71-A worktree) can be GATED on measured
numbers before any designed campaign is allowed.

Testing tiers (instructions.md section 32): this battery is the targeted
tier -- unit pins on the pure predicate and the legality table, bounded
in-process scenes (years <= 3, one seed, seconds each; the
test_n60_campaign bounded-window precedent) for the instrument's arms.
The heavy E2E (50-year, multi-seed) is the orchestrator's job, not the
battery's. The instrument's own discipline (section 31): it never fakes --
every pin below is a MEASURED truth of the tree it runs on, and the
tree-truth pins (the cradle verdicts, the census counts) are anchored to
the OLD founder specs of base d15d0b8; if N71-A's re-specification lands,
those pins are EXPECTED to move and must be re-measured, never relaxed.
"""

from __future__ import annotations

import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")

import campaign_runs as cr
import n71_designed_diagnostic as n71

CHEM = cr.CHEM
NTP = cr.NTP
ION = cr.ION


@pytest.fixture()
def real_env(monkeypatch):
    """The REAL universe in-process (the test_n60_campaign precedent: the
    battery's conftest default is the legacy card, the campaign platform
    and this instrument's gates run on the real sol worlds)."""
    monkeypatch.delenv("VON_SOLAR_LEGACY", raising=False)
    monkeypatch.delenv("VON_SOLAR_LEGACY_FROM_CONFTEST", raising=False)


# --- (e) the fit_for_campaign predicate: pure unit pins ------------------


def _synthetic_run(seed=4200, *, stranded=False, landings=2, departures=2,
                   strand_deaths=0, bot_errors=0, legal=True):
    """A minimal synthetic record with EXACTLY the shape evaluate_fit
    reads (the same keys the real diagnostic.json carries)."""
    return {
        "manifest": {"seed": seed, "fleet": "designed"},
        "founders": [{
            "id": "probe-01",
            "cradle_verdict": {
                "can_land": not stranded, "landing_kg": 1.0,
                "can_hop": not stranded, "hop_min_kg": 1.0,
                "can_refine": False, "can_skim": False,
                "stranded": stranded,
            },
            "legality": {"legal": legal,
                         "checks": [] if legal else
                         [{"check": "fuel_frac_band", "ok": False,
                           "detail": "out of band"}]},
        }],
        "census": {
            "death_causes": {"stranded_in_orbit": strand_deaths},
            "bot_errors": bot_errors,
            "landings": landings,
            "departures": departures,
        },
    }


def test_fit_predicate_stranded_founder_is_unfit() -> None:
    """The gate's first clause: a founder stranded AT SPAWN makes the
    whole fleet unfit, whatever the window did (the prereg's root defect:
    the cradle verdict is measured BEFORE the window, so no later event
    can hide it)."""
    verdict = n71.evaluate_fit([_synthetic_run(stranded=True)])
    assert verdict["fit_for_campaign"] is False
    assert verdict["every_founder_not_stranded_at_spawn"] is False
    assert any("stranded at spawn" in r for r in verdict["reasons"])


def test_fit_predicate_legal_landed_hopped_fleet_is_fit() -> None:
    """The positive control: every clause satisfied -- founders not
    stranded, zero strand deaths, zero bot errors, a landing AND a
    departure in the window, genome-channel-legal -- fit_for_campaign is
    True and the reasons list is empty."""
    verdict = n71.evaluate_fit([_synthetic_run()])
    assert verdict["fit_for_campaign"] is True
    assert verdict["reasons"] == []
    assert verdict["every_founder_genome_channel_legal"] is True


def test_fit_predicate_bot_error_is_unfit() -> None:
    """The runtime clause: a single BOT_ERROR in any window fails the
    gate (an instrumented fleet whose pilots crash is not campaign-ready
    -- the campaign platform's own bot_errors axis)."""
    verdict = n71.evaluate_fit([_synthetic_run(bot_errors=1)])
    assert verdict["fit_for_campaign"] is False
    assert verdict["zero_bot_errors"] is False
    assert any("bot errors" in r for r in verdict["reasons"])


def test_fit_predicate_stranded_in_orbit_death_is_unfit() -> None:
    """The prereg's own death signature: a single stranded_in_orbit death
    over the windows fails the gate even if the founder was healthy at
    spawn (the vigil kills by STRAND_GRACE_TICKS -- the N60 diagnostic's
    4-in-6-run defect class)."""
    verdict = n71.evaluate_fit([_synthetic_run(strand_deaths=1)])
    assert verdict["fit_for_campaign"] is False
    assert verdict["zero_stranded_in_orbit_deaths"] is False
    assert any("stranded_in_orbit deaths" in r for r in verdict["reasons"])


def test_fit_predicate_illegal_genome_channel_is_unfit() -> None:
    """The legality clause: a founder spec the genome channel would not
    accept (an out-of-band fuel_frac here) fails the gate even if the
    fleet flew -- the admission check runs before the campaign."""
    verdict = n71.evaluate_fit([_synthetic_run(legal=False)])
    assert verdict["fit_for_campaign"] is False
    assert verdict["every_founder_genome_channel_legal"] is False
    assert any("genome-channel illegal" in r for r in verdict["reasons"])


def test_fit_predicate_requires_landing_and_departure_per_seed() -> None:
    """The activity clause is PER SEED: a fleet that hopped but never
    landed in one seed's window (the designed arm's honest 3-year record:
    departures=1, landings=0) is unfit for that seed -- and one bad seed
    fails the whole fleet verdict."""
    hop_only = _synthetic_run(seed=4200, landings=0, departures=2)
    landed = _synthetic_run(seed=4201)
    verdict = n71.evaluate_fit([hop_only, landed])
    assert verdict["fit_for_campaign"] is False
    assert verdict["landing_and_departure_per_seed"] is False
    assert any("landings=0" in r and "seed 4200" in r
               for r in verdict["reasons"])


# --- (c) the genome-channel legality table: pure unit pins ---------------


def test_legality_table_accepts_the_current_designed_founders() -> None:
    """The honest baseline: the OLD founder specs on this tree (base
    d15d0b8) are all genome-channel LEGAL -- their failure is physical
    (the cradle verdict), never a bookkeeping error, so the re-spec batch
    starts from a legal-but-unviable record."""
    for spec in cr.DESIGNED_FOUNDERS:
        table = n71.legality_table(spec)
        assert table["legal"] is True, spec["engine"]
        assert table["applicable"] is True
        names = {row["check"] for row in table["checks"]}
        assert names == {"fuel_frac_band", "hold_frac_band", "engines_band",
                         "primary_stage_invariant", "stage_channel_lengths",
                         "stage_tank_kinds"}


def test_legality_table_flags_a_broken_founder_spec() -> None:
    """The admission check catches the re-spec failure modes row by row:
    a fuel_frac out of the Genome's own band, a primary stage that
    contradicts the declared engine, and a tank kind illegal for its stage
    family (an LH2 tank feeding an ion stage is a bookkeeping error, the
    family_legal_kinds doctrine)."""
    broken = {
        "engine": CHEM, "stages": 2, "dry_kg": 240_000.0, "engines": 2,
        "rover_count": 3, "fuel_frac": 2.5, "hold_frac": 2.0,
        "stage_engines": (NTP, CHEM), "stage_fuel_frac": (0.3, 0.7),
        "stage_tank_kinds": ("xenon", "storable"),
        "traits": {"boldness": 0.3, "drive": 0.6, "patience": 0.8,
                   "curiosity": 0.3},
    }
    table = n71.legality_table(broken)
    assert table["legal"] is False
    failed = {row["check"] for row in table["checks"] if not row["ok"]}
    assert failed == {"fuel_frac_band", "primary_stage_invariant",
                      "stage_tank_kinds"}


def test_legality_table_passes_the_uniform_degenerate() -> None:
    """A spec with NO stage channel is the uniform legacy degenerate the
    genome module itself declares always-legal: the legality table
    records the degeneracy (applicable=False) and never invents a
    failure -- the calibration arm's founders cannot be failed by a check
    that does not apply to them."""
    table = n71.legality_table({"engine": NTP, "stages": 4, "engines": 2,
                                "fuel_frac": 2.0, "hold_frac": 1.7})
    assert table["legal"] is True
    assert table["applicable"] is False


# --- the instrument's arms: bounded in-process scenes ---------------------


def test_diagnostic_record_shape_and_manifest(real_env) -> None:
    """The verdict record's contract (task (e)): the manifest key set per
    run (seed, fleet, config, years_target, stride, universe, protocol,
    terminated -- no wall clock anywhere), the founder block key set
    (id/channel/spec/spawn_truth/cradle_verdict/legality), the cradle
    verdict's key set (the fleet's own gates: can_land/landing_kg/
    can_hop/hop_min_kg/can_refine/can_skim/stranded) and the census key
    set -- every number the gate reads rides the record."""
    rec = n71.diagnose_seed(4200, 3.0, "designed")
    assert set(rec) == {"manifest", "founders", "census"}
    m = rec["manifest"]
    assert m["seed"] == 4200 and m["fleet"] == "designed"
    assert m["years_target"] == 3.0 and m["stride"] == cr.STRIDE
    assert m["universe"] == "real"
    assert m["terminated"] in ("year_cap", "extinct")
    assert set(m) == {"seed", "fleet", "config", "years_target", "stride",
                      "universe", "protocol", "terminated"}
    for founder in rec["founders"]:
        assert set(founder) == {"id", "channel", "spec", "spawn_truth",
                                "cradle_verdict", "legality"}
        assert founder["channel"] == "designed_spec"
        assert set(founder["cradle_verdict"]) == {
            "can_land", "landing_kg", "can_hop", "hop_min_kg",
            "can_refine", "can_skim", "stranded"}
    assert set(rec["census"]) == {
        "years_done", "ships_alive", "extinct", "deaths", "death_causes",
        "landings", "departures", "arrivals", "inter_arrivals", "refits",
        "bot_errors", "stranded_episodes", "births", "first_birth_year",
        "builds", "fails", "lost", "survivors", "survivor_verdicts",
        "runtime"}
    assert set(rec["census"]["runtime"]) == {"strides", "ticks"}
    json.dumps(rec, sort_keys=True)  # JSON-safe, sorted (I-3/I-5)


def test_spawn_truth_books_the_per_tank_kined_fills(real_env) -> None:
    """Task (a): the spawn truth is read from the SHIP the platform
    spawned (never from the spec alone) -- the per-tank kined fills from
    the ship's own stage_structs, the tank caps from the design shares,
    and the tanks' summed fill equals the ship's pool to the kilogram
    (the B-2 bus-first spawn fill policy)."""
    rec = n71.diagnose_seed(4200, 0.0, "designed")
    by_id = {f["id"]: f for f in rec["founders"]}
    # the ferry's declared tanks: an LH2 auxiliary + a storable bus
    ferry = by_id["probe-02"]
    kinds = [t["kind"] for t in ferry["spawn_truth"]["tanks"]]
    assert kinds == ["LH2", "storable"]
    assert [t["family"] for t in ferry["spawn_truth"]["tanks"]] == [NTP, NTP]
    for founder in rec["founders"]:
        truth = founder["spawn_truth"]
        assert truth["tanks"]
        total = sum(t["fuel_kg"] for t in truth["tanks"])
        assert total == pytest.approx(truth["fuel_kg"], abs=1.0)
        assert len(truth["tanks"]) == truth["stages"]
    # the founder specs ride the record verbatim (read dynamically from
    # campaign_runs.DESIGNED_FOUNDERS at call time -- any N71-A re-spec
    # lands here unmodified)
    assert by_id["probe-01"]["spec"]["engine"] == CHEM
    assert by_id["probe-03"]["spec"]["stage_engines"] == (ION, NTP)


def test_cradle_verdict_measures_the_tree_truth(real_env) -> None:
    """Task (b) -- the instrument's honesty pin: the cradle verdict calls
    the fleet's own gates (sim._orbit_strand_state) and reports the
    MEASURED truth of the tree it runs on. On the N71-A RE-SPECIFIED tree
    every designed founder closes its cradle gates: the chemical lifter
    (an NTP bus stage at a 0.98 share, 4 NERVA quads) can_land=True with
    the ticket inside the bus tank and can_hop=True with the cheapest row
    inside the pool; the NTP ferry likewise; the ion pathfinder books its
    hop (its landing ticket honestly exceeds the xenon bus tank -- the
    pathfinder lands where the ticket is cheap). This pin MOVED with the
    re-specification exactly as its pre-re-spec docstring mandated:
    re-measure, never relax -- the OLD tree's record (both inner founders
    stranded=True at spawn) is preserved in the night-71 journal's
    before/after table."""
    rec = n71.diagnose_seed(4200, 1.0, "designed")
    by_id = {f["id"]: f for f in rec["founders"]}
    lifter = by_id["probe-01"]["cradle_verdict"]
    ferry = by_id["probe-02"]["cradle_verdict"]
    pathfinder = by_id["probe-03"]["cradle_verdict"]
    # the re-specified inner founders: no stranding, both gates closed
    assert lifter["stranded"] is False
    assert lifter["can_land"] is True and lifter["can_hop"] is True
    assert lifter["landing_kg"] == pytest.approx(595_555.9, abs=0.2)
    assert lifter["hop_min_kg"] == pytest.approx(549_250.7, abs=0.2)
    assert ferry["stranded"] is False
    assert ferry["can_land"] is True and ferry["can_hop"] is True
    # the NTP ferry's landing ticket now fits the 705.6-t bus tank
    # (the OLD spec's 570 739.1 kg ticket exceeded BOTH the 540-t pool
    # and the 108-t LH2 bus tank -- the prereg's measured quote,
    # preserved in the journal's before/after table)
    assert ferry["landing_kg"] == pytest.approx(627_828.5, abs=0.2)
    assert ferry["hop_min_kg"] == pytest.approx(574_762.6, abs=0.2)
    # the ion pathfinder unchanged: the hop books, the cradle landing
    # ticket honestly exceeds the xenon bus tank (it lands at the cheap
    # target instead -- the viable program)
    assert pathfinder["stranded"] is False
    assert pathfinder["can_hop"] is True
    assert pathfinder["hop_min_kg"] == pytest.approx(155_342.8, abs=0.2)
    assert pathfinder["can_land"] is False


def test_broken_founder_specs_flag_through_the_dynamic_read(
        real_env, monkeypatch) -> None:
    """The instrument reads campaign_runs.DESIGNED_FOUNDERS DYNAMICALLY
    (never its own copy): a MONKEYPATCHED broken spec tuple -- IN-TEST
    ONLY, campaign_runs itself is never edited -- flows through the
    spawn, the record and the legality table, and the flag comes from the
    table's own rows (fuel_frac out of band + a primary that contradicts
    the declared engine + an illegal tank kind)."""
    broken = (
        {"engine": CHEM, "stages": 2, "dry_kg": 240_000.0, "engines": 2,
         "rover_count": 3, "fuel_frac": 2.5, "hold_frac": 2.0,
         "stage_engines": (NTP, CHEM), "stage_fuel_frac": (0.3, 0.7),
         "stage_tank_kinds": ("xenon", "storable"),
         "traits": {"boldness": 0.3, "drive": 0.6, "patience": 0.8,
                    "curiosity": 0.3}},
    )
    monkeypatch.setattr(cr, "DESIGNED_FOUNDERS", broken)
    rec = n71.diagnose_seed(4200, 0.0, "designed")
    assert len(rec["founders"]) == 1
    founder = rec["founders"][0]
    assert founder["spec"]["fuel_frac"] == 2.5  # the dynamic read, verbatim
    assert founder["legality"]["legal"] is False
    failed = {row["check"] for row in founder["legality"]["checks"]
              if not row["ok"]}
    assert failed == {"fuel_frac_band", "primary_stage_invariant",
                      "stage_tank_kinds"}
    verdict = n71.evaluate_fit([rec])
    assert verdict["fit_for_campaign"] is False
    assert verdict["every_founder_genome_channel_legal"] is False


def test_uniform_calibration_arm_reports_fit_founders(real_env) -> None:
    """The calibration arm: --fleet uniform over a SHORT window (3 years,
    one seed -- seconds, the bounded-scene discipline of
    test_n60_campaign). The uniform fleet's viability is established by
    the long runs of nights 57/58, so a healthy instrument must report
    the uniform founders FIT at spawn (not stranded, can_hop booked) --
    this is the instrument's own sanity check, never a designed verdict."""
    rec = n71.diagnose_seed(4200, 3.0, "uniform")
    assert rec["manifest"]["fleet"] == "uniform"
    assert len(rec["founders"]) == 3
    for founder in rec["founders"]:
        assert founder["channel"] == "spawn_bot_ship"
        assert founder["cradle_verdict"]["stranded"] is False
        assert founder["cradle_verdict"]["can_hop"] is True
        # the uniform founder carries no design-channel spec: the
        # legality block records the channel honestly, never a failure
        assert founder["legality"]["applicable"] is False
        assert founder["legality"]["legal"] is True
    # the uniform founders still showed live activity in the window
    assert rec["census"]["departures"] >= 1


def test_uniform_calibration_full_fit_over_a_12_year_window(real_env) -> None:
    """The instrument's positive control: over a 12-year window the
    KNOWN-VIABLE uniform fleet (the nights 57/58 long-run evidence, the
    prereg's calibration class) measures fit_for_campaign=True -- founders
    not stranded at spawn, landings AND departures in the window, zero
    strand deaths, zero bot errors, zero strand episodes (measured on
    this tree, seed 4200: 3 landings / 12 departures -- seconds, still
    the bounded-scene discipline). The gate CAN say yes: the designed
    arm's honest 'no' is a measurement, never a bias."""
    rec = n71.diagnose_seed(4200, 12.0, "uniform")
    verdict = n71.evaluate_fit([rec])
    assert verdict["fit_for_campaign"] is True
    assert verdict["reasons"] == []
    assert rec["census"]["landings"] == 3
    assert rec["census"]["departures"] == 12
    assert rec["census"]["deaths"] == 0
    assert rec["census"]["stranded_episodes"] == 0
    assert rec["census"]["bot_errors"] == 0


def test_census_counts_events_honestly(real_env) -> None:
    """Task (d) -- the census never invents: a tiny window with ZERO
    landings reports zero (measured on this tree, seed 4200, the uniform
    calibration arm: 6 departures and 3 arrivals are COUNTED real events,
    while landings / deaths / births / bot errors / strand episodes all
    read the honest 0)."""
    rec = n71.diagnose_seed(4200, 3.0, "uniform")
    census = rec["census"]
    assert census["landings"] == 0
    assert census["deaths"] == 0 and census["death_causes"] == {}
    assert census["births"] == 0 and census["first_birth_year"] is None
    assert census["bot_errors"] == 0
    assert census["stranded_episodes"] == 0
    assert census["departures"] == 6 and census["arrivals"] == 3


def test_zero_year_window_reports_all_zeros(real_env) -> None:
    """The census's floor case: a zero-year window never steps the sim, so
    every counter reads 0 and no event is ever invented -- while the
    spawn-time founder measurements (the pure verdict reads) still ride
    the record."""
    rec = n71.diagnose_seed(4200, 0.0, "designed")
    census = rec["census"]
    assert census["years_done"] == 0.0
    assert census["runtime"] == {"strides": 0, "ticks": 0}
    for key in ("deaths", "landings", "departures", "arrivals",
                "inter_arrivals", "refits", "bot_errors",
                "stranded_episodes", "births"):
        assert census[key] == 0
    assert census["lost"] == {}
    # no window ran, so every survivor is a founder still ORBITING at the
    # cradle and the post-window verdicts are the spawn verdicts
    assert len(census["survivor_verdicts"]) == 3
    assert len(rec["founders"]) == 3  # the spawn measurements survived


def test_determinism_same_seed_byte_identical_json(real_env) -> None:
    """I-3/I-5 (instructions.md section 33): the same seed twice yields a
    BYTE-IDENTICAL record -- no wall clock, no unsorted maps, no RNG
    outside the sim; the gates and the decide budget restore between
    runs (the run_one isolation fix the instrument reuses)."""
    first = n71.diagnose_seed(4200, 3.0, "designed")
    second = n71.diagnose_seed(4200, 3.0, "designed")
    a = json.dumps(first, sort_keys=True)
    b = json.dumps(second, sort_keys=True)
    assert a == b
    doc_a = json.dumps(n71.build_document("designed", [4200], 3.0,
                                          cr.STRIDE, [first]),
                       sort_keys=True)
    doc_b = json.dumps(n71.build_document("designed", [4200], 3.0,
                                          cr.STRIDE, [second]),
                       sort_keys=True)
    assert doc_a == doc_b


def test_cli_writes_a_well_formed_verdict_record(real_env, monkeypatch,
                                                 tmp_path) -> None:
    """The gate's CLI surface: the documented invocation shape
    (``--fleet designed --seeds 1 --years 3 --out <dir>``) writes
    <out>/diagnostic.json -- one well-formed JSON document whose
    fleet_verdict block carries the clause sub-flags and whose honest
    verdict for THE WINDOW IT MEASURED is recorded: on the re-specified
    tree a 3-year window finds every founder not-stranded-at-spawn and
    channel-legal (the re-specification's own achievement) but no
    landing yet (the founders' surface program takes more than 3 years)
    -- fit_for_campaign=False on the activity clause alone, the reasons
    naming it. The campaign-readiness bar is the 50-year gate (the
    night-71 journal's measured fit_for_campaign=True with
    landings=2/departures=3 per seed). Never relaxed, never faked: the
    gate reports the window's truth."""
    out = tmp_path / "diag"
    argv = [sys.argv[0], "--fleet", "designed", "--seeds", "1",
            "--years", "3", "--out", str(out)]
    monkeypatch.setattr(sys, "argv", argv)
    assert n71.main() == 0
    doc = json.loads((out / "diagnostic.json").read_text(encoding="utf-8"))
    assert doc["instrument"] == "n71_designed_diagnostic"
    assert doc["fleet"] == "designed" and doc["seeds"] == [4200]
    assert doc["universe"] == "real"
    verdict = doc["fleet_verdict"]
    # the 3-year window: the founders are spawn-viable (the re-spec's
    # achievement) but the surface program has not landed inside 3 years
    assert verdict["fit_for_campaign"] is False
    assert verdict["every_founder_genome_channel_legal"] is True
    assert verdict["every_founder_not_stranded_at_spawn"] is True
    assert verdict["zero_stranded_in_orbit_deaths"] is True
    assert verdict["zero_bot_errors"] is True
    reasons = " | ".join(verdict["reasons"])
    assert "landing" in reasons.lower()
