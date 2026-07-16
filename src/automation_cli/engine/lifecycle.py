import os

from automation_cli.core.endpoint import normalize
from automation_cli.engine.runtime import RunContext
from automation_cli.engine.stale import pid_start_of
from automation_cli.state import schema
from automation_cli.state.models import Run
from automation_cli.state.repo import runs as runs_repo


async def start_run(context: RunContext, argv: str) -> None:
    """Record the run itself before any job work happens."""
    now = context.now()
    await schema.ensure(
        context.engine,
        context.sessions,
        normalize(context.endpoint),
        now,
    )
    context.run_id = context.mint_id('r')
    context.stream.run_id = context.run_id
    pid = os.getpid()
    await runs_repo.insert(context.sessions, Run(
        run_id=context.run_id,
        started_at=now,
        argv=argv,
        pid=pid,
        pid_start=pid_start_of(pid),
        heartbeat_at=now,
    ))


async def finish_run(context: RunContext, exit_code: int) -> None:
    """The process's last write: finished_at plus exit_code."""
    await runs_repo.finalize(
        context.sessions,
        context.run_id,
        context.now(),
        exit_code,
    )
