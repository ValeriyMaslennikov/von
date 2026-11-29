"""SimEngine: the deterministic tick loop (PLAN.md 4.2, P0-T07; spec 8.1).

The same loop serves both time modes (PLAN.md 4.2); only the Pacer differs —
batch (NullPacer) vs realtime (RealtimePacer). The engine never reads the wall
clock (invariant I-5) and never draws randomness outside the RngRegistry
(invariant I-3). Gateway pause/step/resume controls (VIS-T01) wrap this loop
from the outside via `step_once()`.

Corpus event order per tick (stable, replay-relevant): TICK -> [arrival stub
at tick 1] -> world event payloads.
"""

from __future__ import annotations

from vnp_sim import __version__
from vnp_sim.config import Settings
from vnp_sim.core.clock import SimClock
from vnp_sim.core.events import EpisodeFinished, EpisodeStarted, EventBus, SimEvent, TickEvent
from vnp_sim.world import travel
from vnp_sim.world.state import WorldState


class SimEngine:
    """Advances a WorldState tick by tick, publishing events on the bus."""

    def __init__(
        self,
        *,
        settings: Settings,
        world: WorldState,
        bus: EventBus,
        clock: SimClock | None = None,
        episode_id: str | None = None,
    ) -> None:
        self.settings = settings
        self.world = world
        self.bus = bus
        self.clock = clock if clock is not None else SimClock()
        self.episode_id = episode_id or f"ep-{settings.EPISODE_SEED:08d}-{world.scenario_id}"

    def step_once(self) -> int:
        """Advance exactly one tick and publish its events; returns the tick."""
        tick = self.clock.advance()
        world_events = self.world.advance(tick)  # fresh environment + unit events
        self.bus.publish(
            TickEvent(
                episode_id=self.episode_id,
                tick=tick,
                data={
                    "solar_flux": round(self.world.sun_flux, 4),
                    "temperature_c": round(self.world.temperature_c, 2),
                    "sun_angle_rad": round(self.world.sun_angle_rad, 4),
                },
            )
        )
        if tick == 1:
            # Class-C arrival stub (P1-T03): one scripted sequence per episode.
            for payload in travel.arrival_sequence(self.world):
                self._publish_payload(tick, payload)
        for payload in world_events:
            self._publish_payload(tick, payload)
        return tick

    def _publish_payload(self, tick: int, payload: dict) -> None:
        data = {k: v for k, v in payload.items() if k != "event"}
        self.bus.publish(
            SimEvent(episode_id=self.episode_id, tick=tick, kind=payload["event"], data=data)
        )

    def run(self, max_ticks: int) -> int:
        """Run `max_ticks` ticks (batch mode); returns the final tick number."""
        self.bus.publish(
            EpisodeStarted(
                episode_id=self.episode_id,
                tick=self.clock.tick,
                data={
                    "simulation_version": __version__,
                    "random_seed": self.settings.EPISODE_SEED,
                    "scenario_id": self.world.scenario_id,
                    "units": len(self.world.units),
                },
            )
        )
        for _ in range(max_ticks):
            self.step_once()
        self.bus.publish(EpisodeFinished(episode_id=self.episode_id, tick=self.clock.tick, data={}))
        return self.clock.tick
