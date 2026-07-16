from typing import cast

from sqlalchemy import CursorResult, select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from automation_cli.obs import vocab
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job

_LIVE_ROW_CONDITION = text('superseded_by IS NULL')


async def register_batch(
    sessions: Sessions,
    jobs: list[Job],
    run_id: str,
    supersedes: dict[str, str] | None = None,
) -> list[Job]:
    """Insert all jobs and their events in one transaction.

    The plan is durable before the first request leaves — even if
    the very first POST hangs, a later run knows the whole batch.
    Registration is race-safe: inserts run against the one-live-
    row-per-hash index, and a payload another process registered
    first is simply not ours — the caller adopts the winner's row.
    Returns the jobs this run actually registered.
    """
    old_ops = supersedes or {}
    inserted = []
    async with sessions() as session, session.begin():
        await _apply_supersedes(session, jobs, old_ops, run_id)
        queue = list(jobs)
        while queue:
            job = queue.pop(0)
            landed = cast(
                CursorResult,
                await session.execute(_racing_insert(job)),
            )
            if landed.rowcount:
                inserted.append(job)
                session.add(Event(
                    run_id=run_id,
                    op_id=job.op_id,
                    ts=job.updated_at,
                    event=vocab.JOB_REGISTERED,
                    from_status=None,
                    to_status=job.status,
                ))
    return inserted


async def live_by_hashes(
    sessions: Sessions,
    hashes: set[str],
) -> list[Job]:
    async with sessions() as session:
        rows = await session.scalars(
            select(Job)
            .where(Job.hash.in_(hashes))
            .where(Job.superseded_by.is_(None)),
        )
        return list(rows)


def _racing_insert(job: Job):
    return sqlite_insert(Job).values(
        op_id=job.op_id,
        hash=job.hash,
        name=job.name,
        payload=job.payload,
        key=job.key,
        status=job.status,
        attempts=0,
        reconciled=False,
        replayed=False,
        claim_epoch=0,
        updated_at=job.updated_at,
    ).on_conflict_do_nothing(
        index_elements=['hash'],
        index_where=_LIVE_ROW_CONDITION,
    )


async def statuses_of(
    sessions: Sessions,
    op_ids: list[str],
) -> dict[str, str]:
    async with sessions() as session:
        rows = await session.execute(
            select(Job.op_id, Job.status).where(Job.op_id.in_(op_ids)),
        )
        return dict(rows.tuples().all())


async def _apply_supersedes(
    session: AsyncSession,
    jobs: list[Job],
    old_ops: dict[str, str],
    run_id: str,
) -> None:
    """Retire superseded rows before their successors are inserted.

    Ordering matters: the one-live-row-per-hash index only admits
    the new row once the old one stops being live.
    """
    if not old_ops:
        return
    new_by_hash = {job.hash: job for job in jobs}
    rows = [
        {
            'op_id': old_op_id,
            'superseded_by': new_by_hash[digest].op_id,
            'updated_at': new_by_hash[digest].updated_at,
        }
        for digest, old_op_id in old_ops.items()
    ]
    await session.execute(update(Job), rows)
    for digest, old_op_id in old_ops.items():
        new_job = new_by_hash[digest]
        session.add(Event(
            run_id=run_id,
            op_id=old_op_id,
            ts=new_job.updated_at,
            event=vocab.JOB_SUPERSEDED,
            detail=f'superseded by {new_job.op_id} at registration',
        ))
