from dataclasses import dataclass, field
from typing import cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job


@dataclass(frozen=True)
class Change:
    """One durable transition: journal event plus snapshot update."""

    run_id: str
    op_id: str
    event: str
    from_status: str | None
    to_status: str
    ts: str
    detail: str | None = None
    fields: dict = field(default_factory=dict)
    count_attempt: bool = False
    supersede_failed_of: str | None = None
    require_status: str | None = None
    fence_run: str | None = None


async def apply(sessions: Sessions, change: Change) -> int:
    """Append the journal event and update the snapshot in one tx.

    The update is conditional when the change carries a claim
    requirement or a fence; a lost race updates zero rows and
    journals nothing — the loser learns from the return value.
    """
    async with sessions() as session, session.begin():
        landed = cast(
            CursorResult,
            await session.execute(_statement_for(change)),
        )
        rowcount = landed.rowcount
        if rowcount == 0:
            return 0
        session.add(Event(
            run_id=change.run_id,
            op_id=change.op_id,
            ts=change.ts,
            event=change.event,
            from_status=change.from_status,
            to_status=change.to_status,
            detail=change.detail,
        ))
        if change.supersede_failed_of is not None:
            await _supersede_failed_generations(session, change)
    return rowcount


def _statement_for(change: Change):
    statement = update(Job).where(Job.op_id == change.op_id)
    if change.require_status is not None:
        statement = statement.where(Job.status == change.require_status)
    if change.fence_run is not None:
        statement = statement.where(Job.claimed_by_run == change.fence_run)
    return statement.values(**_snapshot_values(change))


async def _supersede_failed_generations(
    session: AsyncSession,
    change: Change,
) -> None:
    """Retire every live failed op carrying the same name.

    The name is the logical-job identity: when some version of the
    job finally works, all its dead ends stop alarming at once.
    """
    dead_ends = await session.scalars(
        select(Job)
        .where(Job.name == change.supersede_failed_of)
        .where(Job.status == 'failed')
        .where(Job.superseded_by.is_(None))
        .where(Job.op_id != change.op_id),
    )
    for old in dead_ends:
        old.superseded_by = change.op_id
        old.updated_at = change.ts
        session.add(Event(
            run_id=change.run_id,
            op_id=old.op_id,
            ts=change.ts,
            event='job.superseded',
            detail=f'superseded by {change.op_id} on success',
        ))


def _snapshot_values(change: Change) -> dict:
    snapshot = {
        'status': change.to_status,
        'updated_at': change.ts,
        **change.fields,
    }
    if change.count_attempt:
        snapshot['attempts'] = Job.attempts + 1
    return snapshot
