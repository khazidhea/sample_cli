import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from automation_cli.cli.options import GlobalOpts, TuningOpts
from automation_cli.core import exit_codes, status
from automation_cli.core.endpoint import normalize
from automation_cli.engine.runtime import RunContext, open_context
from automation_cli.engine.stale import pid_start_of
from automation_cli.state import guard, schema
from automation_cli.state.models import Run
from automation_cli.state.repo import runs as runs_repo

_BASE_COUNTS = (status.SUCCEEDED, 'skipped', status.FAILED, 'unresolved')
_EXTRA_COUNTS = (status.AMBIGUOUS, status.PENDING, 'interrupted')


@asynccontextmanager
async def open_run(
    common: GlobalOpts,
    tuning: TuningOpts,
    argv: str,
) -> AsyncIterator[RunContext]:
    """The write-run ceremony every state-changing command shares.

    Guard the endpoint, own the run's resources, make the run
    itself durable — the caller receives a context whose journal
    writes all belong to a recorded run.
    """
    await guard.ensure_endpoint_matches(common.state_file, common.endpoint)
    async with open_context(common, tuning.rate) as context:
        await _start_run(context, argv)
        yield context


async def seal_run(
    context: RunContext,
    counts: dict[str, int],
    skipped: int = 0,
) -> dict[str, int]:
    """Shape the summary, stamp the runs row, return the summary.

    The runs row gets the same exit code the process will leave
    with — the summary is the contract, written down twice.
    """
    summary = {label: counts.get(label, 0) for label in _BASE_COUNTS}
    summary['skipped'] += skipped
    for extra in _EXTRA_COUNTS:
        if counts.get(extra):
            summary[extra] = counts[extra]
    await runs_repo.finalize(
        context.sessions,
        context.run_id,
        context.now(),
        exit_codes.resolve(summary),
    )
    return summary


async def _start_run(context: RunContext, argv: str) -> None:
    """Record the run itself before any job work happens."""
    now = context.now()
    await schema.ensure(
        context.engine,
        context.sessions,
        normalize(context.endpoint),
        now,
    )
    pid = os.getpid()
    await runs_repo.insert(context.sessions, Run(
        run_id=context.run_id,
        started_at=now,
        argv=argv,
        pid=pid,
        pid_start=pid_start_of(pid),
        heartbeat_at=now,
    ))
