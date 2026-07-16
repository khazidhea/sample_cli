from dataclasses import dataclass, field

from automation_cli.core.clock import Clock

_FLOOR_RATE = 1.0
_CREEP_INTERVAL = 5.0
_CREEP_STEP = 1.0


@dataclass
class AimdLimiter:
    """Discover a sustainable pace: AIMD, as in TCP.

    One 429 pauses the whole pipeline (a rate limit is a property
    of the service, not one request) and halves the rate, floored
    so a hostile streak slows us to a crawl, never a standstill.
    Clean intervals creep the rate back up. The adapted rate is
    deliberately not persisted — it describes the service's mood,
    not our jobs.
    """

    clock: Clock
    rate: float
    next_slot: float = 0
    paused_until: float = 0
    clean_since: float = field(default=0)

    async def acquire(self) -> None:
        wait = self._wait_needed()
        while wait > 0:
            await self.clock.sleep(wait)
            wait = self._wait_needed()
        now = self.clock.monotonic()
        self.next_slot = max(self.next_slot, now) + 1 / self.rate

    def on_rate_limited(
        self,
        retry_after: float | None,
    ) -> tuple[float, float]:
        """Pause globally, halve the rate; returns (before, after)."""
        now = self.clock.monotonic()
        if retry_after is not None:
            self.paused_until = max(self.paused_until, now + retry_after)
        before = self.rate
        self.rate = max(self.rate / 2, _FLOOR_RATE)
        self.clean_since = now
        return before, self.rate

    def _wait_needed(self) -> float:
        now = self.clock.monotonic()
        self._maybe_creep(now)
        return max(self.paused_until - now, self.next_slot - now, 0)

    def _maybe_creep(self, now: float) -> None:
        if now - self.clean_since >= _CREEP_INTERVAL:
            self.rate += _CREEP_STEP
            self.clean_since = now
