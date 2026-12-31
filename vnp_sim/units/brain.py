"""Scripted G0 baseline brain (PLAN.md P2-T06 partial, VIS-T03; spec 6.3, 9.1).

A deterministic rule-based agent: explore -> travel -> mine -> return -> unload.
It receives ONLY a frozen ObservationSnapshot (sensor-bounded, spec 9.1/9.2/6.2)
and returns action PROPOSALS; the world validates and executes them
(ground-truth firewall). This is the plan's G0 scripted agent that keeps the
project unblocked regardless of LLM capability (PLAN.md section 9 fallback).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vnp_sim.units import survey_brain
from vnp_sim.units.actions import (
    Action,
    Mine,
    MoveTo,
    NoOp,
    Refuel,
    Repair,
    ReturnHome,
    Salvage,
    Unload,
    Wait,
)
from vnp_sim.units.beliefs import (
    P_COMMIT,
    BeliefStore,
    p_usable,
)
from vnp_sim.units.unit import MIN_USABLE_ABUNDANCE
from vnp_sim.world import sensing

if TYPE_CHECKING:
    from vnp_sim.world.state import ObservationSnapshot

# Deterministic exploration: expanding rings of waypoints around the landing
# site, visited in order. Ring radii are FRACTIONS of the planet grid (the
# sphere is 256x128; a rover explores its own region first). Out-of-range
# proposals are harmlessly rejected by the world if the grid ever changes.
_EXPLORE_RING_FRACTIONS = (0.06, 0.12, 0.18, 0.24, 0.32, 0.40, 0.48)
_EXPLORE_DIRECTIONS = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))


def _explore_points(width: int, height: int, home: tuple[int, int]) -> list[tuple[int, int]]:
    """Ring waypoints around `home`, wrapped/clamped to the planet grid."""
    points: list[tuple[int, int]] = []
    for frac in _EXPLORE_RING_FRACTIONS:
        rx = max(1, round(width * frac))
        ry = max(1, round(height * frac))
        for dx, dy in _EXPLORE_DIRECTIONS:
            x = (home[0] + dx * rx) % width
            y = min(max(home[1] + dy * ry, 0), height - 1)
            points.append((x, y))
    return list(dict.fromkeys(points))
# Action-result failures after which the current target is abandoned (spec 9.2).
_ABANDON_ON = {"unreachable", "target_out_of_bounds"}


def _window_left(tick: int) -> int:
    """Ticks until the mast's next integration window (GEO-5).

    The recheck arbitration waits EXACTLY this long: one fresh
    integration re-measures the doubtful cell; a shorter wait would
    re-poll the same coherent window (no new information), a longer
    one wastes prospecting time.
    """
    w = sensing.SENSE_COHERENCE_TICKS
    return max(1, w - (int(tick) % w))


# Repair policy (PHYS stage 6): a part is sent to the workshop once its wear
# crosses this threshold (integrity 1 - wear). Critical parts first: a failed
# power bus kills (spec 10.3), a worn drill slows every op (spec 4.3).
_REPAIR_WEAR_THRESHOLD = 0.25
_REPAIR_PRIORITY = ("power", "compute", "engine", "drill", "manipulator", "chassis")


class ScriptedBrain:
    """G0 rule-based agent. Memory: discovered deposit cells + exploration index.

    Memory cells are BELIEFS, not truth (spec 6.2): an out-of-range cell is
    assumed usable until re-observed; an in-range cell observed depleted is
    forgotten. Targets proven unreachable (via last_result feedback) are
    blacklisted for routing — cliffs are static in the MVP. The world remains
    the only verifier.
    """

    def __init__(
        self,
        known_deposits: tuple[tuple[int, int], ...] = (),
        explore_index: int = 0,
        target: tuple[int, int] | None = None,
        failed_targets: tuple[tuple[int, int], ...] = (),
        refuel_dry: bool = False,
        home_blocked: bool = False,
        refuel_mark: float | None = None,
        beliefs_raw: dict | None = None,
        declined: tuple[tuple[int, int], ...] = (),
        lab_done: tuple[tuple[str, str], ...] = (),
        declined_energy: tuple[tuple[tuple[int, int], float], ...] = (),
    ) -> None:
        self.known_deposits = set(known_deposits)
        self.explore_index = explore_index
        self.target = target
        self.failed_targets = set(failed_targets)
        # DRONE-F: set when the depot had no ore for the ISRU plant; cleared
        # on the next successful unload (new ore arrived at the base). The
        # repair shop shares the flag: one depot, one stock of mass.
        self.refuel_dry = refuel_dry
        # PHYS stage 6 follow-up (2026-12-03): the landing site is proven
        # unreachable from here (the rover stands on a disconnected island).
        # Proposing ReturnHome every tick then floods the corpus with
        # `unreachable` refusals (~400k per long run). The flag survives until
        # on_relocate (a new planet may connect anything).
        self.home_blocked = home_blocked
        # N44 (canon §15.3, the refuel hysteresis): the tank level the LAST
        # Refuel proposal started from. Under the honest cryo gate a live
        # tank never reads full (the boil always leaves ullage) and the
        # plant's shift may end partial (the counter bound + the 60 kWh/kg
        # synthesis honest energy: keeping 24 t of LH2 topped EXCEEDS the
        # craft's whole solar income on a temperate world) -- without a mark
        # the top-up rule would re-fire every poll and eat the mining duty
        # (the bench-tolerance trace caught exactly that). The mark makes the
        # top-up a bounded sawtooth: re-fire only after the tank fell ANOTHER
        # band below the last pre-shift level. Gate-off (no published drift)
        # keeps the historical epsilon band: the mark degenerates to the
        # legacy `tank not full` semantics bit-identically.
        self.refuel_mark = refuel_mark
        # GEO-5 (night 63): the geological knowledge map -- beliefs and
        # hypotheses built ONLY from the craft's own measurements
        # (beliefs.py; the truth firewall is absolute). Rides the save
        # additively; an old pickle resumes with the empty map.
        self.beliefs = BeliefStore.from_dict(beliefs_raw)
        # GEO-11 slice 1 (night 67, gated VON_SURVEY_BRAIN): the ECONOMIC
        # memory -- cells the agent's OWN reserve ledger declined (with
        # the recorded reason, brain-local: an economic refusal under one
        # energy/equipment state is not a geological fact, so it never
        # rides the belief map), and the lab bookkeeping -- the
        # (sample_id, method) runs already INGESTED from the snapshot's
        # lab_results log (the exactly-once partner of the belief map's
        # own lab_window guard). Additive: old pickles resume empty.
        self.declined: dict[tuple[int, int], str] = {
            tuple(c): str(r) for c, r in declined
        }
        self.lab_done: set[tuple[str, str]] = set(lab_done)
        # GEO-11 remainder (N70-A, night 70, gated VON_SURVEY_BRAIN):
        # the declined book's ENERGY CONTEXT -- the tank fraction each
        # verdict was made at (the entry-level state the re-decline
        # seam re-reads on every poll). Additive: an old pickle resumes
        # empty, and an empty context reads HEALTHY (the survival bar
        # precedes the ledger in decide(), so every decline the wired
        # path itself records carries a healthy-context fraction; the
        # re-open seam serves the states that path cannot reach).
        self.declined_energy: dict[tuple[int, int], float] = {
            tuple(c): float(f) for c, f in declined_energy
        }
        # The confirmation probe: the world sets last_result ONLY on
        # refusals (a completed mining op is silent), so "we proposed
        # Mine and no refusal came back" is the CONTACT success event
        # -- the drill's own confirmation (spec 9.2 one-shot).
        self.mine_probe: tuple[int, int] | None = None
        # The movement target of the LAST proposed action ("move" | "home" |
        # None): the unreachable feedback one shot later must blacklist THAT
        # proposal, not whatever self.target holds by then.
        self.proposal: str | None = None
        # Poll-cooldown after an abandon refusal: a cluster of dead targets
        # must fail one-by-one over several polls, not one-per-tick in a burst
        # (the corpus stays readable; normal ops pause three polls at most).
        self.cool_polls = 0

    def decide(self, obs: ObservationSnapshot) -> tuple[Action, ...]:
        """Pure function of the observation + own memory; never touches the world."""
        if not obs.unit.alive:
            return (NoOp(),)

        # Action-result feedback (spec 9.2): abandon targets proven unreachable.
        # Blacklist exactly what was proposed: a failed ReturnHome says nothing
        # about the (possibly stale) self.target, and vice versa.
        if obs.last_result in _ABANDON_ON:
            if self.proposal == "move" and self.target is not None:
                self.failed_targets.add(self.target)
            elif self.proposal == "home":
                self.home_blocked = True  # stop re-proposing every tick
            self.target = None
            self.proposal = None
            self.cool_polls = 3
        elif obs.last_result in ("cell_depleted", "no_yield") and self.target is not None:
            # 2026-12-04: the world PROVED the mined-out cell dead (ground
            # truth; the sensor's 256-cell cut can hide it from re-observation
            # at industrial deposit density). Trust the verdict and prune the
            # memory -- otherwise the rover spins on the same dead cell
            # forever (39k refusals in a 60k-tick window).
            self.known_deposits.discard(self.target)
            # GEO-6 (night 64, the night-63 double-bookkeeping merge): the
            # GEOLOGICAL verdict records ONCE -- in the belief map, the
            # single carrier of the world's contact verdicts (a contact on
            # an unmeasured cell CREATES the refuted entry -- see
            # beliefs.apply_contact). The brain-local blacklist keeps only
            # NAVIGATION verdicts (unreachable paths), which say nothing
            # about the ground; the routing still honors OLD saves'
            # failed_targets entries on read (the union discipline).
            # The wrong-hypothesis cost is the wasted trip already charged;
            # the map must remember it, never silently forget).
            self.beliefs.apply_contact(self.target, obs.last_result, obs.tick)
            self.target = None
            self.proposal = None
            self.cool_polls = 1
        else:
            self.proposal = None
        # The depot was empty last time we tried: stop re-proposing refuel
        # every poll until new ore actually reaches the base.
        if obs.last_result == "no_ore":
            self.refuel_dry = True
        if obs.last_result == "tank_full":
            self.refuel_dry = True
        # B-3 / V-11: a MEASURED-DRY crust refuses the plant up front --
        # the same back-off as an empty pile (one refused attempt per
        # mining cycle: the flag clears when the next unload lands).
        if obs.last_result == "no_water_in_ore":
            self.refuel_dry = True

        # Sensor merge (spec 9.1): learn visible cells, forget re-observed depleted ones.
        visible = {(x, y): ab for x, y, _kind, ab in obs.visible_deposits}
        for cell, ab in visible.items():
            if ab >= MIN_USABLE_ABUNDANCE:
                self.known_deposits.add(cell)
        self.known_deposits = {
            cell
            for cell in self.known_deposits
            if cell not in visible or visible[cell] >= MIN_USABLE_ABUNDANCE
        }
        # GEO-5 (night 63): the knowledge map ingests the SAME observation --
        # measured readings update the cell posteriors, covered-but-silent
        # cells take the censored fill (the below-detection convention),
        # contradictions re-check. The recheck wait below arbitrates them
        # BEFORE any long commitment: the prospector does not walk to noise.
        # The confirmation probe: no refusal came back from the world after
        # our own Mine proposal -> the drill's contact SUCCESS (the world is
        # silent on success, loud on refusal -- spec 9.2 one-shot feedback).
        if self.mine_probe is not None:
            probe = self.mine_probe
            self.mine_probe = None
            if obs.last_result is None:
                self.beliefs.apply_contact(probe, "confirmed", obs.tick)
        in_range_known = [
            cell
            for cell in self.beliefs.cells
            if abs(cell[0] - obs.unit.x) <= 12
            and abs(cell[1] - obs.unit.y) <= 12
        ]
        self.beliefs.ingest_snapshot(
            obs.visible_deposits, obs.tick, tuple(in_range_known)
        )
        # GEO-11 slice 1 (night 67, GATED -- VON_SURVEY_BRAIN): slurp
        # the LABORATORY results into the map BEFORE any routing -- the
        # same pattern as the mast slurp above: the map must be current
        # before a decision reads it. Each result lands on its own site
        # cell with the per-method knowledge ladder (beliefs.ingest_lab;
        # the exactly-once guard is the cell's lab_window). The
        # (sample_id, method) bookkeeping feeds the survey cycle's rack
        # discipline below. Gate-off: the legacy corpus byte-identical
        # (a legacy bot never runs a lab, so the block is empty anyway
        # -- but the read itself stays under the gate, one flag = one
        # behavior).
        if obs.lab_results and survey_brain.survey_brain_active():
            self.beliefs.ingest_lab(obs.lab_results, obs.tick)
            for m in obs.lab_results:
                self.lab_done.add(
                    (str(m.get("sample_id")), str(m.get("method")))
                )
        # GEO-11 slice 2 (night 67 wave 2, GATED -- VON_SURVEY_BRAIN):
        # the indirect instruments' anomaly facts attach to the
        # STRUCTURE book (beliefs.ingest_geophysics -- TZ 61.3: a
        # coherent magnetic/GPR anomaly over a deposit candidate is
        # structure-level evidence; the site is passed by the caller
        # because the geophysics block carries the CRAFT'S OWN site
        # readings, no x/y). One ingest per coherence window (the
        # store's own guard); gate-off stays byte-identical (a legacy
        # bot's map never reads the block).
        if obs.geophysics and survey_brain.survey_brain_active():
            self.beliefs.ingest_geophysics(
                obs.geophysics,
                (obs.unit.x, obs.unit.y),
                obs.tick,
            )
        # GEO-11 remainder (N70-A, night 70, gated VON_SURVEY_BRAIN):
        # the ENERGY-STATE RE-DECLINE. A decline is a function of the
        # state it was made in; the entry carries its energy context
        # (the tank fraction at the verdict). A poll that observes a
        # MATERIALLY different state -- the recorded context sat below
        # the survival line and the tank now reads at/above it (the
        # shipped band: the same ENERGY_RESERVE_FRAC line the survival
        # bar reads) -- re-opens the entry: the routing falls back to
        # the ledger and the EXISTING decide path re-runs
        # mine_or_decline (nothing is ever auto-committed). The other
        # semantics stand: healthy-context declines ignore noise (the
        # class crossing IS the hysteresis), context-less entries (old
        # saves) read healthy and stay closed, and the book still
        # resets on the hop.
        if survey_brain.survey_brain_active() and self.declined:
            _frac = survey_brain.decline_energy_frac(obs)
            for _cell in survey_brain.reopen_declined(
                self.declined_energy, _frac
            ):
                self.declined.pop(_cell, None)
                self.declined_energy.pop(_cell, None)
        self.beliefs.refresh_hypotheses(obs.tick)
        wrecks = {(wx, wy): m for wx, wy, m in obs.visible_wrecks if m > 0}

        home = obs.landing_site
        ux, uy = obs.unit.x, obs.unit.y
        at_home = (ux, uy) == home
        parts = obs.unit.parts_integrity
        drill_ok = parts.get("drill", 1.0) > 0.05
        chassis_ok = parts.get("chassis", 1.0) > 0.05

        # 0. Immobility: a failed chassis means no more travelling (spec 4.3)
        #    — unless the workshop is right here and the depot has stock:
        #    then the next ladder step repairs instead of waiting forever.
        if not chassis_ok and not (at_home and not self.refuel_dry):
            return (Wait(ticks=30),)

        # 1. Survival: low battery -> go home and wait for daylight charging.
        #    A stranded rover (home proven unreachable) waits on the reserve
        #    instead of re-proposing ReturnHome every tick: the world still
        #    decides whether the reserve is enough (energy_starvation).
        if obs.unit.energy_kwh < 0.25 * obs.unit.battery_kwh:
            if self.home_blocked:
                return (Wait(ticks=60),)
            if not at_home:
                self.proposal = "home"
                return (ReturnHome(),)
            return (Wait(ticks=60),)

        # 2. Cargo full -> return and unload at the base.
        if obs.unit.cargo_kg >= obs.unit.cargo_cap_kg - 1e-6:
            if at_home:
                return (Unload(),)
            if self.home_blocked:
                return (Wait(ticks=60),)  # nowhere to deliver yet
            self.proposal = "home"
            return (ReturnHome(),)

        # 2.1 Standing at the base with ANY cargo and nothing better to do:
        #     unload it (the depot grows with every haul, not only full ones).
        if at_home and obs.unit.cargo_kg > 1e-6:
            return (Unload(),)

        # 2.2 A meaningful partial load is worth delivering even when more
        #     ore is known: with real rover speeds (5 km/h, a 40-180 km cell
        #     is hours) waiting for the full 12 t bay can take months, and the
        #     base starves while the rover wanders. Haul at >=15% and come
        #     back for the rest (owner 2026-12-05: rovers must be seen
        #     working, and the depot must keep growing).
        if obs.unit.cargo_kg >= 0.15 * obs.unit.cargo_cap_kg:
            if at_home:
                return (Unload(),)
            if not self.home_blocked:
                self.proposal = "home"
                return (ReturnHome(),)

        # 2.5 DRONE-F: standing idle at the base with tank room -> run the ISRU
        #     plant. The world decides how much ore actually converts (it may
        #     answer no_ore — then we go mining instead of spinning wheels).
        #     A full tank is the prerequisite for any interplanetary hop.
        #     N44 (canon §15.3): under the honest cryo gate the tank NEVER
        #     reads full -- the boil leaves ullage every tick -- so "tank
        #     room" must mean a HOP-RELEVANT band, not any epsilon, and the
        #     re-fire waits for another band's fall below the last proposal's
        #     starting level (the hysteresis: one bounded plant shift per
        #     band-crossing, never a per-poll treadmill -- the bench trace
        #     proved the treadmill eats the whole mining duty). The band =
        #     30 sols of the PUBLISHED drift (≈2.5% of a 24 t tank: the tank
        #     stays ≥97% full for any dispatch; gate-off publishes no drift
        #     and the epsilon band keeps the legacy semantics exactly).
        _ullage = 1e-6
        _drift_day = getattr(obs.unit, "drift_kg_day", None)
        if _drift_day:
            _ullage = max(_ullage, 30.0 * float(_drift_day))
        _fuel_now = obs.unit.fuel_kg
        _fire_refuel = _fuel_now < obs.unit.fuel_cap_kg - _ullage
        if _fire_refuel and self.refuel_mark is not None:
            _fire_refuel = _fuel_now < self.refuel_mark - _ullage
        if at_home and not self.refuel_dry and _fire_refuel:
            self.refuel_mark = _fuel_now
            return (Refuel(),)
        # N44: only a REALLY full tank clears the mark (>= cap - epsilon --
        # the legacy "topped" state a hopping rover reaches on an affordable
        # world). Clearing at the band edge would re-arm the treadmill at a
        # 1-sol cadence; the mark's own band IS the sawtooth's tooth.
        if self.refuel_mark is not None and _fuel_now >= obs.unit.fuel_cap_kg - 1e-6:
            self.refuel_mark = None

        # 2.6 PHYS stage 6: the workshop. A worn part is repaired at the base
        # for depot stock + energy (the world prices and performs the job).
        # Power/compute first (failure = death), then the parts that slow the
        # work (drill) or ground the craft (engine). Skipped while the depot
        # is known dry (shared refuel_dry flag: one depot, one stock).
        if at_home and not self.refuel_dry:
            part = self._most_worn_part(parts)
            if part is not None:
                self.proposal = None
                return (Repair(part=part),)

        # 3. Standing on a usable deposit cell -> mine it (needs a working
        #    drill). GEO-4 (night 62): the reading is a MEASUREMENT -- a
        #    spot the world's own drill verdict already blacklisted is not
        #    re-drilled while a stale integration window keeps reading it
        #    usable (the halo of a rich neighbor reads over the threshold
        #    while the ground underfoot is sub-grade). The prospector
        #    walks to the anomaly's core instead: branch 4's nearest
        #    candidate is exactly that neighbor.
        #    GEO-5 (night 63): the COMMIT decision runs through the belief
        #    posterior -- P(usable) >= P_COMMIT. A marginal reading inside
        #    the doubt band is re-measured by waiting out the integration
        #    window instead of burning a doomed op: the prospector does
        #    not drill noise. Every Mine proposal arms the confirmation
        #    probe (the world is silent on success, loud on refusal).
        #    GEO-6 (night 64): the geological blacklist reads from the ONE
        #    record -- the belief map's refuted cells (the union with the
        #    legacy failed_targets honors old saves).
        _belief_here = self.beliefs.cells.get((ux, uy))
        if (
            drill_ok
            and (ux, uy) not in self.failed_targets
            and not (_belief_here is not None and _belief_here.refuted)
            and visible.get((ux, uy), 0.0) >= MIN_USABLE_ABUNDANCE
        ):
            if _belief_here is None or p_usable(_belief_here) >= P_COMMIT:
                # GEO-11 (gated): the commit runs through the agent's OWN
                # reserve ledger -- the knowledge grade the map really
                # holds, the rover's own rig, the agent's economics. A
                # declined cell is recorded WITH its reason (the economic
                # memory) and never mined; the routing falls through to
                # the survey cycle / travel below. Gate-off: the legacy
                # proposal, byte-identical.
                _mine_ok = True
                if survey_brain.survey_brain_active() and _belief_here is not None:
                    _mine_ok, _reason = survey_brain.mine_or_decline(
                        self.beliefs, (ux, uy), obs
                    )
                    if not _mine_ok:
                        self.declined[(ux, uy)] = str(_reason)
                        # N70-A: the verdict's energy context rides the
                        # book (the re-decline seam's own record)
                        self.declined_energy[(ux, uy)] = (
                            survey_brain.decline_energy_frac(obs)
                        )
                if _mine_ok:
                    self.target = (ux, uy)
                    self.refuel_dry = False
                    self.proposal = None
                    self.mine_probe = (ux, uy)
                    return (Mine(x=ux, y=uy),)
                # declined underfoot: fall through -- the survey cycle
                # (3.S) or the travel routing (4) take over
            elif not survey_brain.survey_brain_active():
                # Marginal underfoot: wait out the window, re-measure.
                return (Wait(ticks=_window_left(obs.tick)),)
            # (gated marginal underfoot: fall to 3.S -- the contact
            # check replaces the window re-measure)

        # 3.5. Standing on a wreck with cargo space -> salvage it (spec 10.4 spirit:
        #      dead units' mass is a resource, and scrapping beats idle travel).
        # 3.S GEO-11 slice 1 (night 67, GATED -- VON_SURVEY_BRAIN): the
        #      autonomous survey cycle. The rack discipline first (an
        #      un-analyzed sample is analyzed BEFORE any new take -- the
        #      finite rack must keep turning over), then the marginal
        #      ground underfoot gets its CONTACT check (dig / drill,
        #      the kind and the geophysics cues choose, the energy
        #      budget gates). None = not the survey's case: route on.
        if survey_brain.survey_brain_active():
            _survey_act = survey_brain.survey_step(
                obs, self.beliefs, self.lab_done, set(self.declined)
            )
            if _survey_act is not None:
                self.proposal = None
                self.target = None
                return (_survey_act,)
        if (ux, uy) in wrecks:
            return (Salvage(x=ux, y=uy),)

        # 4. Head to the nearest usable deposit cell (in-range verified usable,
        #    out-of-range remembered, never blacklisted). Ties deterministic.
        #    After a refusal the rover pauses a few polls instead of burning
        #    one dead target per tick in a burst.
        #    GEO-5 (night 63): the TRAVEL commitment runs through the belief
        #    posterior too -- a known cell whose P(usable) sits in the doubt
        #    band is not worth the walk yet: if it is in sensor range the
        #    next integration window re-measures it for free (the recheck
        #    arbitration below); out of range it waits for a better reading.
        #    A contradiction-flagged cell (an expected detection that went
        #    silent) is ALWAYS re-observed before any new commitment.
        if self.cool_polls > 0:
            self.cool_polls -= 1
            return (Wait(ticks=10),)
        # 4.0 The recheck arbitration: contradictions first. A flagged cell
        #     in range is measured again by waiting out the window -- the
        #     map must arbitrate the conflict before any plan built on it.
        _recheck_in_range = [
            c for c in self.beliefs.recheck_cells()
            if abs(c[0] - ux) <= 12 and abs(c[1] - uy) <= 12
        ]
        if _recheck_in_range:
            return (Wait(ticks=_window_left(obs.tick)),)
        candidates = []
        marginal_wait = False
        marginal_cells: list[tuple[int, int]] = []
        if drill_ok:
            for (x, y) in sorted(self.known_deposits):
                if (x, y) in self.failed_targets:
                    continue
                _cb = self.beliefs.cells.get((x, y))
                if _cb is not None and _cb.refuted:
                    # GEO-6: the map's refuted cells are the SINGLE
                    # geological record -- never a target again
                    continue
                # GEO-11 (gated): a ledger-declined cell is not a target
                # (the economic memory -- un-declining is a re-evaluation,
                # a later slice)
                if survey_brain.survey_brain_active() and (x, y) in self.declined:
                    continue
                if (x, y) in visible and visible[(x, y)] < MIN_USABLE_ABUNDANCE:
                    continue
                if _cb is not None and not _cb.refuted:
                    _cp = p_usable(_cb)
                    if _cp < P_COMMIT:
                        if _cp >= 0.35 and abs(x - ux) <= 12 and abs(y - uy) <= 12:
                            # In range + plausible: the next window
                            # re-measures it -- cheaper than a doomed walk.
                            marginal_wait = True
                            marginal_cells.append((x, y))
                        continue
                # GEO-11 (gated): the TRAVEL commitment runs the ledger
                # too -- walking to a cell the agent's own books reject
                # is a doomed trip, priced in real energy
                if survey_brain.survey_brain_active() and _cb is not None:
                    _ok, _why = survey_brain.mine_or_decline(
                        self.beliefs, (x, y), obs
                    )
                    if not _ok:
                        self.declined[(x, y)] = str(_why)
                        # N70-A: the verdict's energy context rides the
                        # book (the re-decline seam's own record)
                        self.declined_energy[(x, y)] = (
                            survey_brain.decline_energy_frac(obs)
                        )
                        continue
                candidates.append((abs(x - ux) + abs(y - uy), x, y))
        if marginal_wait and not candidates:
            # GEO-11 (gated): the marginal cell gets the CONTACT check,
            # not another remote window -- walk to the nearest one and
            # let the survey cycle (3.S) sample it. Gate-off: the legacy
            # window wait, byte-identical.
            if survey_brain.survey_brain_active() and marginal_cells:
                marginal_cells.sort(
                    key=lambda c: (abs(c[0] - ux) + abs(c[1] - uy), c)
                )
                _mx, _my = marginal_cells[0]
                if (_mx, _my) != (ux, uy):
                    self.target = (_mx, _my)
                    self.proposal = "move"
                    return (MoveTo(x=_mx, y=_my),)
            # Nothing committed yet, but a marginal cell is observable here:
            # hold the position for the next integration window.
            return (Wait(ticks=_window_left(obs.tick)),)
        if candidates:
            candidates.sort()
            _, tx, ty = candidates[0]
            if (tx, ty) == (ux, uy):
                # 2026-12-06 (evo y=65890, barnard-p3): a direct memory mine
                # MUST set the target exactly like branch 3 does. Without a
                # target the "cell_depleted" refusal never fired in the
                # feedback branch (`and self.target is not None`) -- and a
                # rover whose own column falls outside the sensor's 256-cell
                # slice (SENSOR_RADIUS=12 -> 625 cells, 256 kept) kept hitting
                # a dead cell under its feet EVERY tick: 320k refusals per
                # chunk. The world's verdict must reach the blacklist either
                # way.
                self.target = (tx, ty)
                self.proposal = None
                self.mine_probe = (tx, ty)
                return (Mine(x=ux, y=uy),)
            self.target = (tx, ty)
            self.proposal = "move"
            return (MoveTo(x=tx, y=ty),)

        # 4.4. No usable deposit in memory: haul a meaningful load home first
        #      (a bay 15% full is worth delivering; wandering the whole planet
        #      with cargo aboard while exploring is wasted energy).
        if obs.unit.cargo_kg >= 0.15 * obs.unit.cargo_cap_kg:
            if at_home:
                return (Unload(),)
            if not self.home_blocked:
                self.proposal = "home"
                return (ReturnHome(),)

        # 4.5. No usable deposits in memory -> nearest visible wreck is free mass.
        if wrecks:
            wreck_list = sorted(
                (abs(x - ux) + abs(y - uy), x, y) for (x, y) in wrecks
            )
            _, tx, ty = wreck_list[0]
            if (tx, ty) == (ux, uy):
                return (Salvage(x=ux, y=uy),)
            self.target = (tx, ty)
            self.proposal = "move"
            return (MoveTo(x=tx, y=ty),)

        # 5. Nothing known in range -> explore the next ring waypoint.
        points = _explore_points(obs.grid_width, obs.grid_height, home)
        while self.explore_index < len(points):
            wx, wy = points[self.explore_index]
            self.explore_index += 1
            if (wx, wy) != (ux, uy):
                self.target = (wx, wy)
                self.proposal = "move"
                return (MoveTo(x=wx, y=wy),)
        # Rings exhausted: haul whatever we hold to the base (a stranded load
        # is worthless), then hold position and wait for daylight.
        if obs.unit.cargo_kg > 1e-6 and not self.home_blocked:
            self.proposal = "home"
            return (ReturnHome(),)
        return (Wait(ticks=30),)

    @staticmethod
    def _most_worn_part(parts: dict[str, float]) -> str | None:
        """The part to overhaul: FAILED parts first (they block everything),
        then by priority, then by wear."""
        for name in _REPAIR_PRIORITY:
            if 1.0 - parts.get(name, 1.0) >= 0.999:
                return name  # failed: restore mobility/work first
        best: tuple[int, float, str] | None = None
        for name in _REPAIR_PRIORITY:
            wear = 1.0 - parts.get(name, 1.0)
            if wear < _REPAIR_WEAR_THRESHOLD:
                continue
            key = (_REPAIR_PRIORITY.index(name), -wear, name)
            if best is None or key < best:
                best = key
        return best[2] if best else None

    def on_relocate(self) -> None:
        """Interplanetary hop: memory of the old surface is meaningless now.

        Deposit beliefs are planet-local coordinates (spec 6.2 beliefs). They
        are RESET on arrival, not carried: walking to remembered cells of
        another planet would be a beliefs bug, not inheritance. The explore
        ring index is kept (deterministic exploration restarts from the
        centre on every world, which is the G0 contract anyway).
        """
        self.known_deposits = set()
        self.target = None
        self.failed_targets = set()
        self.refuel_dry = False
        self.home_blocked = False  # a new surface may connect anything
        self.proposal = None
        self.cool_polls = 0
        # GEO-5: the knowledge map is PLANET-LOCAL -- cells, hypotheses,
        # grades: none of it survives a hop (TZ 43: knowledge about one
        # planet never transfers to another body; the applicability
        # check is the reset itself). The ship-level world knowledge
        # rides the VKL ledger instead (ai.memory.geo_worlds).
        self.beliefs = BeliefStore()
        self.mine_probe = None
        # GEO-11: the economic memory and the lab bookkeeping are
        # PLANET-LOCAL like the map -- a declined cell of the old world
        # says nothing about the new one.
        self.declined = {}
        self.declined_energy = {}
        self.lab_done = set()

    # --- Save/load ---
    def to_dict(self) -> dict[str, Any]:
        return {
            "known_deposits": sorted(self.known_deposits),
            "explore_index": self.explore_index,
            "target": self.target,
            "failed_targets": sorted(self.failed_targets),
            "refuel_dry": self.refuel_dry,
            "home_blocked": self.home_blocked,
            # N44: the refuel hysteresis mark rides the save (a pre-slice
            # pickle resumes without it -- the None default re-arms on the
            # first proposal, no invented state).
            "refuel_mark": self.refuel_mark,
            # GEO-5 (night 63): the geological knowledge map -- beliefs
            # and hypotheses, additive (a pre-GEO-5 pickle resumes with
            # the empty map, no invented knowledge).
            "beliefs": self.beliefs.to_dict(),
            # GEO-11 slice 1 (night 67): the economic memory (cell ->
            # the ledger's recorded refusal reason) and the lab runs
            # bookkeeping -- additive, JSON-safe.
            "declined": [
                [list(c), r] for c, r in sorted(self.declined.items())
            ],
            # N70-A: the declined book's energy context (additive; an
            # old pickle resumes without it -- the entries then read
            # healthy and stay closed, no invented state).
            "declined_energy": [
                [list(c), round(float(f), 6)]
                for c, f in sorted(self.declined_energy.items())
            ],
            "lab_done": sorted(self.lab_done),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScriptedBrain:
        _mark = data.get("refuel_mark")
        return cls(
            known_deposits=tuple(tuple(c) for c in data["known_deposits"]),
            explore_index=data["explore_index"],
            target=tuple(data["target"]) if data["target"] else None,
            failed_targets=tuple(tuple(c) for c in data["failed_targets"]),
            refuel_dry=bool(data.get("refuel_dry", False)),
            home_blocked=bool(data.get("home_blocked", False)),
            refuel_mark=(float(_mark) if _mark is not None else None),
            beliefs_raw=data.get("beliefs"),
            declined=tuple(
                (tuple(row[0]), str(row[1]))
                for row in data.get("declined", ())
                if isinstance(row, (list, tuple)) and len(row) == 2
            ),
            declined_energy=tuple(
                (tuple(row[0]), float(row[1]))
                for row in data.get("declined_energy", ())
                if isinstance(row, (list, tuple)) and len(row) == 2
            ),
            lab_done=tuple(
                (str(row[0]), str(row[1]))
                for row in data.get("lab_done", ())
                if isinstance(row, (list, tuple)) and len(row) == 2
            ),
        )
