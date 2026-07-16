"""The transition module: every durable job-state change, by name.

Each transition appends its journal event and updates the snapshot
in one transaction, and its landing status comes from the same
table ``fold`` replays — the journal and the snapshot cannot drift.
Callers name what happened; column names, fences and detail shapes
live here.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

from sqlalchemy import CursorResult, update
from sqlalchemy.ext.asyncio import AsyncSession

from automation_cli.core import status
from automation_cli.core.fold import status_after
from automation_cli.obs import vocab
from automation_cli.state.engine import Sessions
from automation_cli.state.models import LIVE_JOBS, Event, Job

_REASON = 'reason'


@dataclass(frozen=True)
class Writer:
    """One run's pen: what every transition needs to land."""

    sessions: Sessions
    run_id: str
    now: Callable[[], str]


async def claim(writer: Writer, op_id: str) -> bool:
    """pending -> in_flight: the claim IS the state transition.

    Exactly one run wins. SQLite serializes writers; the loser
    sees zero rows updated and learns from the return value.
    Journal row and claim commit together.
    """
    landed = await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.ATTEMPT_STARTED,
            from_status=status.PENDING,
            count_attempt=True,
            require_status=status.PENDING,
            fields=_claim_fields(writer),
        ),
    )
    return landed > 0


async def reclaim_stale(writer: Writer, op_id: str) -> None:
    """in_flight with no live owner -> ambiguous, epoch bumped.

    The bump fences out a wedged claimant that wakes up later —
    it matches zero rows forever after.
    """
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.RECOVER_STALE,
            from_status=status.IN_FLIGHT,
            fields=_claim_fields(writer),
        ),
    )


async def succeed(
    writer: Writer,
    job: Job,
    instance_id: str | None,
    replayed: bool,
    http_status: int | None,
) -> None:
    """in_flight -> succeeded; the name's failed dead ends retire."""
    await _apply(
        writer,
        _Change(
            op_id=job.op_id,
            event=vocab.ATTEMPT_OK,
            fenced=True,
            from_status=status.IN_FLIGHT,
            detail=json.dumps({'http_status': http_status}),
            fields={'instance_id': instance_id, 'replayed': replayed},
            supersede_failed_of=job.name,
        ),
    )


async def reject(writer: Writer, op_id: str, reason: str, http_status: int | None) -> None:
    """in_flight -> failed: the server said never."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.ATTEMPT_REJECTED,
            fenced=True,
            from_status=status.IN_FLIGHT,
            detail=json.dumps({'http_status': http_status}),
            fields={_REASON: reason},
        ),
    )


async def exhaust_budget(writer: Writer, op_id: str, from_status: str, error: str | None = None) -> None:
    """-> failed: the retry budget ran out before an answer did."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.BUDGET_EXHAUSTED,
            fenced=True,
            from_status=from_status,
            detail=json.dumps({'error': error}) if error else None,
            fields={_REASON: 'retry_budget_exhausted'},
        ),
    )


async def return_to_pending(writer: Writer, op_id: str, error: str) -> None:
    """in_flight -> pending: retryable failure, budget remains."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.ATTEMPT_FAILED,
            fenced=True,
            from_status=status.IN_FLIGHT,
            detail=json.dumps({'error': error}),
        ),
    )


async def mark_ambiguous(writer: Writer, op_id: str, error: str) -> None:
    """in_flight -> ambiguous: the outcome is unknown, written down."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.ATTEMPT_TIMEOUT,
            fenced=True,
            from_status=status.IN_FLIGHT,
            detail=json.dumps({'error': error}),
        ),
    )


async def drain_timeout(writer: Writer, op_id: str) -> None:
    """in_flight -> ambiguous: a request outlived the drain grace."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.DRAIN_TIMEOUT,
            from_status=status.IN_FLIGHT,
            detail=json.dumps({_REASON: 'drain_grace_expired'}),
        ),
    )


async def retry_matched(writer: Writer, op_id: str) -> None:
    """failed -> pending: the same payload came back, same key."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.RETRY_MATCHED,
            from_status=status.FAILED,
            fields={_REASON: None},
        ),
    )


async def reconcile_lookup(writer: Writer, op_id: str) -> None:
    """Bookkeeping: one GET-by-key is on the record, status holds."""
    await _apply(
        writer,
        _Change(op_id=op_id, event=vocab.RECONCILE_LOOKUP, from_status=status.AMBIGUOUS, to_status=status.AMBIGUOUS),
    )


async def reconcile_found(writer: Writer, job: Job, instance_id: str | None) -> None:
    """ambiguous -> succeeded: the server had it all along."""
    await _apply(
        writer,
        _Change(
            op_id=job.op_id,
            event=vocab.RECONCILE_FOUND,
            from_status=status.AMBIGUOUS,
            detail=json.dumps({'instance_id': instance_id}),
            fields={'instance_id': instance_id, 'reconciled': True},
            supersede_failed_of=job.name,
        ),
    )


async def reconcile_not_found(writer: Writer, op_id: str) -> None:
    """ambiguous -> pending: not processed, retry safe, same key."""
    change = _Change(op_id=op_id, event=vocab.RECONCILE_NOT_FOUND, from_status=status.AMBIGUOUS)
    await _apply(writer, change)


async def park(writer: Writer, op_id: str) -> None:
    """Bookkeeping: reconcile unavailable, still ambiguous, named."""
    await _apply(
        writer,
        _Change(
            op_id=op_id,
            event=vocab.RECONCILE_UNAVAILABLE,
            from_status=status.AMBIGUOUS,
            to_status=status.AMBIGUOUS,
            fields={_REASON: 'reconcile_unavailable'},
        ),
    )


@dataclass(frozen=True)
class _Change:
    """One transition's physical shape, filled in by a named move.

    ``to_status`` defaults to where the fold table says the event
    lands; only bookkeeping events (which land nowhere) set it.
    """

    op_id: str
    event: str
    from_status: str | None
    to_status: str | None = None
    detail: str | None = None
    fields: dict = field(default_factory=dict)
    count_attempt: bool = False
    supersede_failed_of: str | None = None
    require_status: str | None = None
    fenced: bool = False

    def landing(self) -> str:
        landing = self.to_status or status_after(self.event)
        if landing is None:
            raise LookupError(f'{self.event} lands nowhere — pass to_status')
        return landing


def _claim_fields(writer: Writer) -> dict:
    return {'claimed_by_run': writer.run_id, 'claim_epoch': Job.claim_epoch + 1}


async def _apply(writer: Writer, change: _Change) -> int:
    """Append the journal event and update the snapshot in one tx.

    The update is conditional when the change carries a claim
    requirement or a fence; a lost race updates zero rows and
    journals nothing — the loser learns from the return value.
    """
    ts = writer.now()
    async with writer.sessions() as session, session.begin():
        landed = cast(CursorResult, await session.execute(_statement_for(writer, change, ts)))
        rowcount = landed.rowcount
        if rowcount == 0:
            return 0
        session.add(
            Event(
                run_id=writer.run_id,
                op_id=change.op_id,
                ts=ts,
                event=change.event,
                from_status=change.from_status,
                to_status=change.landing(),
                detail=change.detail,
            )
        )
        if change.supersede_failed_of is not None:
            await _supersede_failed_generations(session, writer, change, ts)
    return rowcount


def _statement_for(writer: Writer, change: _Change, ts: str):
    statement = update(Job).where(Job.op_id == change.op_id)
    if change.require_status is not None:
        statement = statement.where(Job.status == change.require_status)
    if change.fenced:
        statement = statement.where(Job.claimed_by_run == writer.run_id)
    return statement.values(**_snapshot_values(change, ts))


async def _supersede_failed_generations(session: AsyncSession, writer: Writer, change: _Change, ts: str) -> None:
    """Retire every live failed op carrying the same name.

    The name is the logical-job identity: when some version of the
    job finally works, all its dead ends stop alarming at once.
    """
    dead_ends = await session.scalars(
        LIVE_JOBS.where(Job.name == change.supersede_failed_of)
        .where(Job.status == status.FAILED)
        .where(Job.op_id != change.op_id)
    )
    for old in dead_ends:
        old.superseded_by = change.op_id
        old.updated_at = ts
        session.add(
            Event(
                run_id=writer.run_id,
                op_id=old.op_id,
                ts=ts,
                event=vocab.JOB_SUPERSEDED,
                detail=f'superseded by {change.op_id} on success',
            )
        )


def _snapshot_values(change: _Change, ts: str) -> dict:
    snapshot = {'status': change.landing(), 'updated_at': ts, **change.fields}
    if change.count_attempt:
        snapshot['attempts'] = Job.attempts + 1
    return snapshot
