from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select

from automation_cli.engine import stale
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Job, Run

_RECOVERABLE = ('ambiguous', 'in_flight', 'pending')


@dataclass
class ResumePlan:
    """What a previous run left behind, sorted by what it needs."""

    ambiguous: list[Job] = field(default_factory=list)
    stale_in_flight: list[Job] = field(default_factory=list)
    pending: list[Job] = field(default_factory=list)


async def collect(
    sessions: Sessions,
    now: datetime,
    stale_after: float,
    hashes: set[str] | None = None,
    selector_ops: set[str] | None = None,
) -> ResumePlan:
    """Find every row a previous run left unfinished.

    An in_flight row counts only when its claiming run is provably
    dead or wedged; a live run's rows are its own business.
    """
    rows = await _recoverable_rows(sessions)
    runs = await _runs_by_id(sessions, rows)
    plan = ResumePlan()
    for job in rows:
        if not _in_scope(job, hashes, selector_ops):
            continue
        _place(plan, job, runs, now, stale_after)
    return plan


def _place(
    plan: ResumePlan,
    job: Job,
    runs: dict[str, Run],
    now: datetime,
    stale_after: float,
) -> None:
    if job.status == 'ambiguous':
        plan.ambiguous.append(job)
        return
    if job.status == 'pending':
        plan.pending.append(job)
        return
    claim_run = runs.get(job.claimed_by_run or '')
    claim_dead = claim_run is None or stale.run_is_dead(
        claim_run,
        now,
        stale_after,
    )
    if claim_dead:
        plan.stale_in_flight.append(job)


def _in_scope(
    job: Job,
    hashes: set[str] | None,
    selector_ops: set[str] | None,
) -> bool:
    if hashes is not None and job.hash not in hashes:
        return False
    if selector_ops is not None and job.op_id not in selector_ops:
        return False
    return True


async def _recoverable_rows(sessions: Sessions) -> list[Job]:
    async with sessions() as session:
        rows = await session.scalars(
            select(Job)
            .where(Job.status.in_(_RECOVERABLE))
            .where(Job.superseded_by.is_(None)),
        )
        return list(rows)


async def _runs_by_id(
    sessions: Sessions,
    rows: list[Job],
) -> dict[str, Run]:
    run_ids = {job.claimed_by_run for job in rows if job.claimed_by_run}
    if not run_ids:
        return {}
    async with sessions() as session:
        runs = await session.scalars(
            select(Run).where(Run.run_id.in_(run_ids)),
        )
        return {run.run_id: run for run in runs}
