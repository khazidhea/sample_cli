from datetime import datetime

from sqlalchemy import or_, select

from automation_cli.state import liveness
from automation_cli.state.engine import Sessions
from automation_cli.state.models import LIVE_JOBS, Event, Job, Run

_ALARMING = ('failed', 'ambiguous')
_MAYBE_ORPHANED = ('in_flight', 'pending')
_SELECTOR_COLUMNS = (Job.name, Job.hash, Job.key, Job.op_id)
_NEWEST_FIRST = (Job.updated_at.desc(), Job.op_id.desc())


async def find_operations(sessions: Sessions, selector: str) -> list[Job]:
    """Match operations by name, payload hash, key, or op id.

    A name can match several operations — all are returned, newest
    first; key and op id always address exactly one.
    """
    matches = or_(*[column == selector for column in _SELECTOR_COLUMNS])
    by_identity = select(Job).where(matches).order_by(*_NEWEST_FIRST)
    async with sessions() as session:
        rows = await session.scalars(by_identity)
        return list(rows)


async def all_operations(sessions: Sessions) -> list[Job]:
    """Every operation, newest first — the unscoped `status` listing."""
    async with sessions() as session:
        rows = await session.scalars(select(Job).order_by(*_NEWEST_FIRST))
        return list(rows)


async def by_op_ids(sessions: Sessions, op_ids: list[str]) -> list[Job]:
    """Final rows for the operations a run drove, input order kept."""
    query = select(Job).where(Job.op_id.in_(op_ids))
    async with sessions() as session:
        rows = {job.op_id: job for job in await session.scalars(query)}
    return [rows[op_id] for op_id in op_ids if op_id in rows]


async def attention_rows(sessions: Sessions, now: datetime, stale_after: float) -> list[Job]:
    """Everything that won't fix itself: failed, ambiguous, stale
    in_flight, orphaned pending. Healthy rows and superseded
    failures stay out of the way."""
    unsettled = LIVE_JOBS.where(Job.status.in_(_ALARMING + _MAYBE_ORPHANED))
    async with sessions() as session:
        rows = list(await session.scalars(unsettled.order_by(Job.updated_at)))
        registered = await _registering_runs(session, rows)
        dead = await _dead_runs(session, rows, registered, now, stale_after)
    return [job for job in rows if _alarms(job, dead, registered)]


def _alarms(job: Job, dead: set[str], registered: dict[str, str]) -> bool:
    if job.status in _ALARMING:
        return True
    claim_dead = job.claimed_by_run is None or job.claimed_by_run in dead
    if job.status == 'in_flight':
        return claim_dead
    origin = registered.get(job.op_id)
    origin_dead = origin is None or origin in dead
    return claim_dead and origin_dead


async def _dead_runs(session, rows, registered, now, stale_after) -> set[str]:
    run_ids = {job.claimed_by_run for job in rows if job.claimed_by_run}
    run_ids.update(registered.values())
    claimants = select(Run).where(Run.run_id.in_(run_ids))
    runs = await session.scalars(claimants)
    dead = (run for run in runs if liveness.run_is_dead(run, now, stale_after))
    return {run.run_id for run in dead}


async def _registering_runs(session, rows) -> dict[str, str]:
    events = await session.execute(
        select(Event.op_id, Event.run_id)
        .where(Event.event == 'job.registered')
        .where(Event.op_id.in_([job.op_id for job in rows]))
    )
    return dict(events.tuples().all())


async def history_of(sessions: Sessions, op_ids: list[str]) -> list[Event]:
    journal = select(Event).where(Event.op_id.in_(op_ids))
    async with sessions() as session:
        rows = await session.scalars(journal.order_by(Event.event_id))
        return list(rows)
