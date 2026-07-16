import random
from functools import partial

from automation_cli.core.backoff import next_delay, respect_retry_after

BASE = 0.5
CAP = 30.0
SCHEDULE = (
    (1, 0.5),
    (2, 1.0),
    (3, 2.0),
    (4, 4.0),
)


def delays_for(attempt: int, tries: int = 200) -> list[float]:
    rng = random.Random(42)
    one_delay = partial(next_delay, attempt, base=BASE, cap=CAP, rng=rng)
    return [one_delay() for _ in range(tries)]


def test_delay_grows_exponentially_around_the_schedule():
    for attempt, nominal in SCHEDULE:
        for delay in delays_for(attempt):
            assert nominal * 0.75 <= delay <= nominal * 1.25


def test_delay_is_capped_before_jitter():
    for delay in delays_for(attempt=12):
        assert delay <= CAP * 1.25


def test_jitter_actually_spreads_delays():
    assert len({round(delay, 6) for delay in delays_for(1)}) > 100


def test_seeded_rng_reproduces_the_sequence():
    assert delays_for(3) == delays_for(3)


def test_retry_after_is_a_floor_never_jittered_down():
    rng = random.Random(42)
    for _ in range(200):
        delay = respect_retry_after(2.0, computed=0.4, rng=rng)
        assert delay >= 2.0


def test_computed_backoff_above_retry_after_wins():
    rng = random.Random(42)
    delay = respect_retry_after(1.0, computed=8.0, rng=rng)
    assert delay >= 8.0 * 0.75
