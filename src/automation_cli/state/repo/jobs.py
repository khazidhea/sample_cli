from automation_cli.obs import vocab
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job


async def register_batch(
    sessions: Sessions,
    jobs: list[Job],
    run_id: str,
) -> None:
    """Insert all jobs and their events in one transaction.

    The plan is durable before the first request leaves — even if
    the very first POST hangs, a later run knows the whole batch.
    """
    async with sessions() as session, session.begin():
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
