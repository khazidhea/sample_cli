from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from automation_cli.obs import vocab
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job


async def register_batch(
    sessions: Sessions,
    jobs: list[Job],
    run_id: str,
    supersedes: dict[str, str] | None = None,
) -> None:
    """Insert all jobs and their events in one transaction.

    The plan is durable before the first request leaves — even if
    the very first POST hangs, a later run knows the whole batch.
    ``supersedes`` maps a job's hash to the live op_id its forced
    registration supersedes, in the same transaction.
    """
    old_ops = supersedes or {}
    async with sessions() as session, session.begin():
        await _apply_supersedes(session, jobs, old_ops, run_id)
        for job in jobs:
            session.add(job)
            session.add(Event(
                run_id=run_id,
                op_id=job.op_id,
                ts=job.updated_at,
                event=vocab.JOB_REGISTERED,
                from_status=None,
                to_status=job.status,
            ))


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
