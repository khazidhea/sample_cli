import random
from dataclasses import dataclass

from fakecloud.faults.script import FaultRule


@dataclass(frozen=True)
class Dials:
    """Probability dials for soak testing; scripts pin behavior."""

    fail_rate: float = 0
    drop_after_create: float = 0
    fail_after_create: float = 0

    def all_zero(self) -> bool:
        rates = (
            self.fail_rate,
            self.drop_after_create,
            self.fail_after_create,
        )
        return not any(rates)


class Chaos:
    """Seeded dice over the dials — reproducible misbehavior."""

    def __init__(self, dials: Dials, seed: int) -> None:
        self.dials = dials
        self.rng = random.Random(seed)

    def roll(self) -> FaultRule | None:
        if self.dials.all_zero():
            return None
        draw = self.rng.random()
        for fault, rate in self._ladder():
            if draw < rate:
                return FaultRule(match='*', fault=fault)
            draw -= rate
        return None

    def _ladder(self) -> tuple[tuple[str, float], ...]:
        return (
            ('http_500', self.dials.fail_rate),
            ('drop_response_after_create', self.dials.drop_after_create),
            ('fail_after_create', self.dials.fail_after_create),
        )
