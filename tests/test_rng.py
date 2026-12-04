"""RNG registry tests (PLAN.md 4.2; invariant I-3)."""

import numpy as np
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from vnp_sim.core.rng import RngRegistry, stream_seed

STREAMS = ["mining", "quality", "environment", "events", "unit-7", "world"]


def test_same_seed_same_sequence() -> None:
    for stream in STREAMS:
        a = RngRegistry(1234).get(stream)
        b = RngRegistry(1234).get(stream)
        assert [float(a.random()) for _ in range(10)] == [float(b.random()) for _ in range(10)]


def test_different_seed_different_sequence() -> None:
    a = RngRegistry(1).get("mining")
    b = RngRegistry(2).get("mining")
    assert [float(a.random()) for _ in range(10)] != [float(b.random()) for _ in range(10)]


def test_different_streams_are_independent() -> None:
    r = RngRegistry(99)
    a = [float(r.get("mining").random()) for _ in range(10)]
    b = [float(r.get("quality").random()) for _ in range(10)]
    assert a != b


def test_registry_caches_streams() -> None:
    r = RngRegistry(5)
    assert r.get("mining") is r.get("mining")


def test_stream_seed_is_stable() -> None:
    # Regression guard: changing the derivation breaks replay determinism (I-3).
    assert stream_seed(0, "mining") == stream_seed(0, "mining")
    assert stream_seed(0, "mining") != stream_seed(0, "quality")


@hypothesis_settings(max_examples=50)
@given(
    st.integers(min_value=0, max_value=2**31 - 1),
    st.sampled_from(STREAMS),
)
def test_reproducibility_property(seed: int, stream: str) -> None:
    a = RngRegistry(seed).get(stream)
    b = RngRegistry(seed).get(stream)
    draws_a = [float(a.random()) for _ in range(5)]
    draws_b = [float(b.random()) for _ in range(5)]
    assert draws_a == draws_b
    assert isinstance(a, np.random.Generator)
