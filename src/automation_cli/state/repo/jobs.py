from automation_cli.obs import vocab
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job


async def register(sessions: Sessions, job: Job, run_id: str) -> None:
    """Insert the job and its job.registered event in one transaction."""
    async with sessions() as session, session.begin():
        session.add(job)
        session.add(Event(
            run_id=run_id,
            op_id=job.op_id,
            ts=job.updated_at,
            event=vocab.JOB_REGISTERED,
            from_status=None,
            to_status=job.status,
        ))
