import re
from types import MappingProxyType

import typer

_DURATION_SHAPE = re.compile(r'^(?P<number>\d+(?:\.\d+)?)(?P<unit>ms|s|m)$')
_SECONDS_PER_UNIT = MappingProxyType({'ms': 0.001, 's': 1.0, 'm': 60.0})
_RATE_SHAPE = re.compile(r'^(?P<number>\d+(?:\.\d+)?)/s$')


def parse_duration(text: str) -> float:
    """Parse '500ms' / '10s' / '0.3s' / '2m' into seconds."""
    match = _DURATION_SHAPE.match(text.strip())
    if match is None:
        raise typer.BadParameter(
            f'invalid duration {text!r} — use e.g. 500ms, 10s, 2m',
        )
    scale = _SECONDS_PER_UNIT[match.group('unit')]
    return float(match.group('number')) * scale


def parse_rate(text: str) -> float:
    """Parse '10/s' into requests per second."""
    match = _RATE_SHAPE.match(text.strip())
    if match is None:
        raise typer.BadParameter(
            f'invalid rate {text!r} — use e.g. 10/s',
        )
    return float(match.group('number'))
