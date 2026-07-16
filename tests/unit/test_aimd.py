import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from automation_cli.core.aimd import AimdLimiter


@dataclass
class FakeClock:
    current: float = 0
    slept: list[float] = field(default_factory=list)

    def now(self) -> datetime:
        epoch = datetime(2026, 1, 1, tzinfo=UTC)
        return epoch + timedelta(seconds=self.current)

    def monotonic(self) -> float:
        return self.current

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.current += seconds


def drive(coroutine):
    return asyncio.run(coroutine)


async def acquire_times(limiter, clock, count):
    stamps = []
    while len(stamps) < count:
        await limiter.acquire()
        stamps.append(clock.monotonic())
    return stamps


def test_acquire_paces_at_the_current_rate():
    clock = FakeClock()
    limiter = AimdLimiter(clock=clock, rate=10.0)

    stamps = drive(acquire_times(limiter, clock, 3))

    assert stamps[1] - stamps[0] >= 0.099
    assert stamps[2] - stamps[1] >= 0.099


def test_429_halves_the_rate_with_a_floor():
    clock = FakeClock()
    limiter = AimdLimiter(clock=clock, rate=10.0)

    assert limiter.on_rate_limited(None) == (10.0, 5.0)
    assert limiter.on_rate_limited(None) == (5.0, 2.5)
    for _ in range(10):
        limiter.on_rate_limited(None)
    assert limiter.rate == 1.0


def test_retry_after_pauses_everyone():
    clock = FakeClock()
    limiter = AimdLimiter(clock=clock, rate=10.0)

    limiter.on_rate_limited(2.0)
    drive(acquire_times(limiter, clock, 1))

    assert clock.monotonic() >= 2.0


def test_clean_interval_creeps_the_rate_back_up():
    clock = FakeClock()
    limiter = AimdLimiter(clock=clock, rate=10.0)
    limiter.on_rate_limited(None)
    assert limiter.rate == 5.0

    clock.current += 5.1
    drive(acquire_times(limiter, clock, 1))

    assert limiter.rate == 6.0
