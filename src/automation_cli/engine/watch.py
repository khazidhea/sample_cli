from collections import Counter

from automation_cli.engine.runtime import RunContext
from automation_cli.obs import vocab
from automation_cli.state.models import Job
from automation_cli.state.repo import jobs as jobs_repo

_POLL_SECONDS = 0.1
_MAX_WAIT_SECONDS = 120.0
_TERMINAL = ('succeeded', 'failed')


async def watch_to_completion(
    context: RunContext,
    jobs: list[Job],
) -> Counter:
    """Wait on rows another run claimed until they settle.

    The exit code covers the whole batch, so nobody takes credit
    for the other process's unfinished work — watched outcomes
    flow into this process's summary like its own jobs.
    """
    counts: Counter = Counter()
    if not jobs:
        return counts
    context.stream.emit(
        vocab.NARRATE_CLAIM_WATCH,
        jobs=len(jobs),
        note='exit code covers the whole batch — waiting for '
             'their terminal states',
    )
    waiting = {job.op_id for job in jobs}
    deadline = context.clock.monotonic() + _MAX_WAIT_SECONDS
    while waiting and context.clock.monotonic() < deadline:
        statuses = await jobs_repo.statuses_of(
            context.sessions,
            sorted(waiting),
        )
        for op_id, status in statuses.items():
            if status in _TERMINAL:
                counts[status] += 1
                waiting.discard(op_id)
        if waiting:
            await context.clock.sleep(_POLL_SECONDS)
    counts['unresolved'] += len(waiting)
    return counts
