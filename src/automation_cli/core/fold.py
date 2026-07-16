from collections.abc import Iterable
from types import MappingProxyType

from automation_cli.core import status

_STATUS_AFTER = MappingProxyType({
    'job.registered': status.PENDING,
    'attempt.failed': status.PENDING,
    'reconcile.not_found': status.PENDING,
    'retry.matched': status.PENDING,
    'attempt.started': status.IN_FLIGHT,
    'attempt.ok': status.SUCCEEDED,
    'reconcile.found': status.SUCCEEDED,
    'attempt.rejected': status.FAILED,
    'budget.exhausted': status.FAILED,
    'attempt.timeout': status.AMBIGUOUS,
    'attempt.lost': status.AMBIGUOUS,
    'drain.timeout': status.AMBIGUOUS,
    'recover.stale': status.AMBIGUOUS,
})


def fold(events: Iterable[str]) -> str | None:
    """Replay a job's journal: a status is a position in it.

    Bookkeeping events (reconcile.lookup, retry.backoff, …) leave
    the status where the last transition put it.
    """
    status = None
    for event in events:
        status = _STATUS_AFTER.get(event, status)
    return status
