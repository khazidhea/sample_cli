"""ANSI paint for humans at a TTY; every pipe gets bare bytes.

Paint never changes content: a painted string wraps the exact text a
pipe would receive, so ``2>run.log``, --log-file and --output json
stay byte-clean JSON. NO_COLOR (https://no-color.org) turns paint off
even on a terminal.
"""

import os
import sys
from types import MappingProxyType
from typing import TextIO

_RESET = '\x1b[0m'
_TONES = MappingProxyType(
    {
        'ok': '\x1b[32m',
        'warn': '\x1b[33m',
        'err': '\x1b[31m',
        # The playbook's violet: "outcome unknown", never alarm-red.
        'ambig': '\x1b[95m',
        'bold': '\x1b[1m',
        'dim': '\x1b[2m',
    }
)

STATUS_TONES = MappingProxyType(
    {
        'succeeded': 'ok',
        'failed': 'err',
        'ambiguous': 'ambig',
        'in_flight': 'bold',
        'pending': 'dim',
    }
)
STATUS_GLYPHS = MappingProxyType({'succeeded': '✔', 'failed': '✖', 'ambiguous': '?'})


def wants_color(sink: TextIO) -> bool:
    """Paint only for a human at a terminal: a TTY sink and no NO_COLOR."""
    if os.environ.get('NO_COLOR'):
        return False
    isatty = getattr(sink, 'isatty', None)
    return bool(isatty is not None and isatty())


def stdout_wants_color() -> bool:
    return wants_color(sys.stdout)


def tint(text: str, tone: str) -> str:
    return f'{_TONES[tone]}{text}{_RESET}'


def tint_when(painted: bool, text: str, tone: str) -> str:
    """The call-site convenience: paint for a TTY, pass through for a pipe."""
    return tint(text, tone) if painted else text
