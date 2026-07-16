import math
import time
from dataclasses import dataclass, field


@dataclass
class TokenBucket:
    """The hidden 429 threshold: capacity == one second of rate."""

    rate: float
    tokens: float = field(init=False)
    refilled_at: float = field(init=False)

    def __post_init__(self) -> None:
        self.tokens = self.rate
        self.refilled_at = time.monotonic()

    def try_take(self) -> float | None:
        """Take a token, or return the wait (seconds) until one."""
        self._refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return None
        return math.ceil((1 - self.tokens) / self.rate)

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self.refilled_at
        self.tokens = min(self.rate, self.tokens + elapsed * self.rate)
        self.refilled_at = now
