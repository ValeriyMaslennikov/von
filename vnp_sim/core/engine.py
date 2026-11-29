"""SimEngine: the deterministic tick loop (PLAN.md 4.2, P0-T07; spec 8.1).

The same loop serves both time modes (PLAN.md 4.2); only the Pacer differs —
batch (NullPacer) vs realtime (RealtimePacer). The engine never reads the wall
clock (invariant I-5) and never draws randomness outside the RngRegistry
(invariant I-3). Gateway pause/step/resume controls (P7-T01) wrap this loop
from the outside.
"""

from __future__ import annotations

from vnp_sim import __version__
from vnp_sim.config import Settings
from vnp_sim.core.clock import SimClock
from vnp_sim.core.events import EpisodeFinished, EpisodeStarted, EventBus, TickEvent
from vnp_sim.core.rng import RngRegistry
from vnp_sim.world.state import WorldState


class SimEngine:
    """Advances a WorldState tick by tick, publishing events on the bus."""

    def __init__(
        self,
        *,
        settings: Settings,
        world: WorldState,
        rngs: RngRegistry,
        bus: EventBus,
        clock: SimClock | None = None,
        episode_id: str | None = None,
    ) -> None:
        self.settings = settings
        self.world = world
        self.rngs = rngs
        self.bus = bus
        self.clock = clock if clock is not None else SimClock()
        self.episode_id = episode_id or f"ep-{settings.EPISODE_SEED:08d}-{world.scenario_id}"

    def run(self, max_ticks: int) -> int:
        """Run `max_ticks` ticks; returns the final tick number."""
        self.bus.publish(
            EpisodeStarted(
                episode_id=self.episode_id,
                tick=self.clock.tick,
                data={
                    "simulation_version": __version__,
                    "random_seed": self.settings.EPISODE_SEED,
                    "scenario_id": self.world.scenario_id,
                },
            )
        )
        for _ in range(max_ticks):
            tick = self.clock.advance()
            self.world.advance(tick, self.rngs)
            self.bus.publish(
                TickEvent(
                    episode_id=self.episode_id,
                    tick=tick,
                    data={"solar_flux": self.world.solar_flux},
                )
            )
        self.bus.publish(EpisodeFinished(episode_id=self.episode_id, tick=self.clock.tick, data={}))
        return self.clock.tick
