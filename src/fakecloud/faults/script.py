from dataclasses import dataclass


@dataclass
class FaultRule:
    """One scripted fault: matched by name, consumed per hit."""

    match: str
    fault: str
    times: int | None = None
    delay_ms: int = 0

    def consume(self) -> bool:
        if self.times is None:
            return True
        if self.times <= 0:
            return False
        self.times -= 1
        return True


class FaultScript:
    """Per-name scripted faults for exact, deterministic replays."""

    def __init__(self, rules: list[dict] | None) -> None:
        self.rules = [FaultRule(**rule) for rule in rules or []]

    def next_fault(self, match: str) -> FaultRule | None:
        for rule in self.rules:
            if rule.match == match and rule.consume():
                return rule
        return None

    def next_lookup_fault(self, key: str) -> FaultRule | None:
        """Lookups match by 'lookup:<key>' or the wildcard form."""
        exact = self.next_fault(f'lookup:{key}')
        if exact is not None:
            return exact
        return self.next_fault('lookup:*')
