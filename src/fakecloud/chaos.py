import random

from fakecloud.faults.script import FaultRule


class Chaos:
    """Seeded dice over one dial — reproducible misbehavior."""

    def __init__(self, fail_rate: float, seed: int) -> None:
        self.fail_rate = fail_rate
        self.rng = random.Random(seed)

    def roll(self) -> FaultRule | None:
        if self.fail_rate and self.rng.random() < self.fail_rate:
            return FaultRule(match='*', fault='http_500')
        return None
