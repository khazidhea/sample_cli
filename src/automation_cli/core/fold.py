from collections.abc import Iterable
from types import MappingProxyType

_STATUS_AFTER = MappingProxyType({
    'job.registered': 'pending',
    'attempt.failed': 'pending',
    'reconcile.not_found': 'pending',
    'retry.matched': 'pending',
    'attempt.started': 'in_flight',
    'attempt.ok': 'succeeded',
    'reconcile.found': 'succeeded',
    'attempt.rejected': 'failed',
    'budget.exhausted': 'failed',
    'attempt.timeout': 'ambiguous',
    'attempt.lost': 'ambiguous',
    'drain.timeout': 'ambiguous',
    'recover.stale': 'ambiguous',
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
