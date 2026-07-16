from collections.abc import Iterable
from types import MappingProxyType

from automation_cli.core import status
from automation_cli.obs import vocab

_STATUS_AFTER = MappingProxyType(
    {
        vocab.JOB_REGISTERED: status.PENDING,
        vocab.ATTEMPT_FAILED: status.PENDING,
        vocab.RECONCILE_NOT_FOUND: status.PENDING,
        vocab.RETRY_MATCHED: status.PENDING,
        vocab.ATTEMPT_STARTED: status.IN_FLIGHT,
        vocab.ATTEMPT_OK: status.SUCCEEDED,
        vocab.RECONCILE_FOUND: status.SUCCEEDED,
        vocab.ATTEMPT_REJECTED: status.FAILED,
        vocab.BUDGET_EXHAUSTED: status.FAILED,
        vocab.ATTEMPT_TIMEOUT: status.AMBIGUOUS,
        vocab.ATTEMPT_LOST: status.AMBIGUOUS,
        vocab.DRAIN_TIMEOUT: status.AMBIGUOUS,
        vocab.RECOVER_STALE: status.AMBIGUOUS,
    }
)


def status_after(event: str) -> str | None:
    """Where one journal event lands a job; None for bookkeeping.

    This table is the one status machine: the write path asks it
    where each transition lands, and ``fold`` replays it — so the
    journal and the snapshot cannot disagree by construction.
    """
    return _STATUS_AFTER.get(event)


def fold(events: Iterable[str]) -> str | None:
    """Replay a job's journal: a status is a position in it.

    Bookkeeping events (reconcile.lookup, retry.backoff, …) leave
    the status where the last transition put it.
    """
    current = None
    for event in events:
        current = _STATUS_AFTER.get(event, current)
    return current
