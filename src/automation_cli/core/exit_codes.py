from enum import IntEnum


class ExitCode(IntEnum):
    """The CLI's whole contract with scripts and CI, one integer."""

    OK = 0
    FAILED = 1
    USAGE = 2
    INTERRUPTED = 3
    PARKED = 4


def resolve(summary: dict) -> int:
    """One run, one code: 2 > 3 > 4 > 1 > 0.

    Usage errors (2) never reach this point — nothing ran.
    Interrupted outranks everything that ran because resume will
    settle it; parked ambiguous outranks failed because it needs
    reconcile or a human rather than a plain re-run.
    """
    if summary.get('interrupted'):
        return ExitCode.INTERRUPTED
    if summary.get('unresolved'):
        return ExitCode.PARKED
    if summary.get('failed'):
        return ExitCode.FAILED
    return ExitCode.OK
