"""Bot pilots: plug-in ship autopilots (owner decision 16, ASTRO v2).

A bot is ONE self-contained Python file (stdlib only) exposing:

    class Bot:
        def __init__(self, ship_id: str, intel: dict, rng) -> None: ...
        def decide(self, obs: dict) -> dict | None: ...

The full contract (intel/obs/action schemas, world rules, a standalone mock
harness for testing without the project) lives in docs/BOT_AGENT_BRIEF.md.

Bots are UNTRUSTED code: the sim polls them on a fixed cadence and converts any
exception into a BOT_ERROR event — a broken bot can only idle its own ship.
Determinism: bots receive a `rng` object (not the random module); using
random/time/os/env inside a bot breaks replay determinism and is forbidden by
the brief.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Sequence
from typing import Any


class DeterministicRng:
    """Stdlib-random-like facade over a numpy Generator (CI-clean: no `random`).

    Given to every bot at construction. Same seed -> same sequence, forever.
    """

    def __init__(self, gen: Any) -> None:
        self._gen = gen

    def random(self) -> float:
        return float(self._gen.random())

    def uniform(self, a: float, b: float) -> float:
        return float(self._gen.uniform(a, b))

    def randint(self, a: int, b: int) -> int:
        return int(self._gen.integers(a, b + 1))

    def choice(self, seq: Sequence) -> Any:
        return seq[int(self._gen.integers(0, len(seq)))]

    def shuffle(self, seq: list) -> None:
        self._gen.shuffle(seq)


def load_bot_class(module_name: str = "vnp_sim.bots.demo_bot") -> Callable[..., Any]:
    """Import a bot module and validate its Bot class (fail fast, clear error)."""
    module = importlib.import_module(module_name)
    bot_class = getattr(module, "Bot", None)
    if bot_class is None:
        raise ImportError(f"bot module {module_name!r} defines no class 'Bot'")
    if not callable(getattr(bot_class, "decide", None)):
        raise ImportError(f"bot class {module_name}.Bot must define decide(obs)")
    return bot_class
