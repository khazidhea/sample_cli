from datetime import datetime

from sqlalchemy import or_, select

from automation_cli.state import liveness
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job, Run

_ALARMING = ('failed', 'ambiguous')
_MAYBE_ORPHANED = ('in_flight', 'pending')


async def find_operations(sessions: Sessions, selector: str) -> list[Job]:
    """Match operations by name, payload hash, key, or op id.

    A name can match several operations — all are returned, newest
    first; key and op id always address exactly one.
    """
    async with sessions() as session:
        rows = await session.scalars(
            select(Job)
            .where(or_(
                Job.name == selector,
                Job.hash == selector,
                Job.key == selector,
                Job.op_id == selector,
            ))
            .order_by(Job.updated_at.desc(), Job.op_id.desc()),
        )
        return list(rows)


async def attention_rows(
    sessions: Sessions,
    now: datetime,
    stale_after: float,
) -> list[Job]:
    """Everything that won't fix itself: failed, ambiguous, stale
    in_flight, orphaned pending. Healthy rows and superseded
    failures stay out of the way."""
    async with sessions() as session:
        rows = list(await session.scalars(
            select(Job)
            .where(Job.status.in_(_ALARMING + _MAYBE_ORPHANED))
            .where(Job.superseded_by.is_(None))
            .order_by(Job.updated_at),
        ))
        dead = await _dead_runs(session, rows, now, stale_after)
        registered = await _registering_runs(session, rows)
    return [job for job in rows if _alarms(job, dead, registered)]


def _alarms(
    job: Job,
    dead: set[str],
    registered: dict[str, str],
) -> bool:
    if job.status in _ALARMING:
        return True
    claim_dead = job.claimed_by_run is None or job.claimed_by_run in dead
    if job.status == 'in_flight':
        return claim_dead
    origin = registered.get(job.op_id)
    origin_dead = origin is None or origin in dead
    return claim_dead and origin_dead


async def _dead_runs(session, rows, now, stale_after) -> set[str]:
    run_ids = {job.claimed_by_run for job in rows if job.claimed_by_run}
    events = await session.execute(
        select(Event.run_id)
        .where(Event.event == 'job.registered')
        .where(Event.op_id.in_([job.op_id for job in rows])),
    )
    run_ids.update(events.scalars())
    runs = await session.scalars(
        select(Run).where(Run.run_id.in_(run_ids)),
    )
    return {
        run.run_id for run in runs
        if liveness.run_is_dead(run, now, stale_after)
    }


async def _registering_runs(session, rows) -> dict[str, str]:
    events = await session.execute(
        select(Event.op_id, Event.run_id)
        .where(Event.event == 'job.registered')
        .where(Event.op_id.in_([job.op_id for job in rows])),
    )
    return dict(events.tuples().all())


async def history_of(sessions: Sessions, op_ids: list[str]) -> list[Event]:
    async with sessions() as session:
        rows = await session.scalars(
            select(Event)
            .where(Event.op_id.in_(op_ids))
            .order_by(Event.event_id),
        )
        return list(rows)
