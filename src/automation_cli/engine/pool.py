import asyncio
import json
from collections import Counter

from automation_cli.cli.options import TuningOpts
from automation_cli.engine.attempt import submit_job
from automation_cli.engine.drain import DrainController
from automation_cli.engine.runtime import RunContext
from automation_cli.engine.watch import watch_to_completion
from automation_cli.obs import vocab
from automation_cli.state import tx
from automation_cli.state.models import Job
from automation_cli.state.repo import jobs as jobs_repo


async def submit_pool(
    context: RunContext,
    jobs: list[Job],
    tuning: TuningOpts,
    controller: DrainController,
) -> dict[str, int]:
    """Drive all jobs through bounded workers; drain on signal."""
    slots = asyncio.Semaphore(tuning.concurrency)
    tasks = {
        asyncio.ensure_future(
            _submit_bounded(context, job, tuning, slots, controller),
        ): job
        for job in jobs
    }
    if not tasks:
        return Counter()
    everything = asyncio.ensure_future(
        asyncio.gather(*tasks, return_exceptions=False),
    )
    drain = asyncio.ensure_future(controller.draining.wait())
    await asyncio.wait(
        {everything, drain},
        return_when=asyncio.FIRST_COMPLETED,
    )
    if everything.done():
        drain.cancel()
        return await _with_watched(context, tasks, everything.result())
    return await _drain_and_flush(context, tasks, controller, everything)


async def _with_watched(
    context: RunContext,
    tasks: dict,
    outcomes: list[str],
) -> Counter:
    counts = Counter(outcomes)
    if not counts.pop('claimed_elsewhere', 0):
        return counts
    watched = [
        job for job, outcome in zip(tasks.values(), outcomes, strict=True)
        if outcome == 'claimed_elsewhere'
    ]
    counts.update(await watch_to_completion(context, watched))
    return counts


class _InFlightMark:
    """Keeps the controller's in-flight gauge honest."""

    def __init__(self, controller: DrainController) -> None:
        self.controller = controller

    def __enter__(self) -> None:
        self.controller.in_flight += 1

    def __exit__(self, *exc_info) -> None:
        self.controller.in_flight -= 1


async def _submit_bounded(
    context: RunContext,
    job: Job,
    tuning: TuningOpts,
    slots: asyncio.Semaphore,
    controller: DrainController,
) -> str:
    async with slots:
        if controller.draining.is_set():
            return 'pending'
        with _InFlightMark(controller):
            return await submit_job(context, job, tuning)


async def _drain_and_flush(
    context: RunContext,
    tasks: dict,
    controller: DrainController,
    everything: asyncio.Future,
) -> dict[str, int]:
    await asyncio.wait(set(tasks), timeout=controller.grace)
    counts: Counter = Counter()
    survivors = []
    for task, job in tasks.items():
        if task.done() and not task.cancelled():
            counts[task.result()] += 1
        else:
            task.cancel()
            survivors.append(job)
    everything.cancel()
    await asyncio.gather(*tasks, everything, return_exceptions=True)
    counts.update(await _mark_drained(context, survivors))
    counts['interrupted'] = 1
    _narrate_flush(context, counts)
    return counts


async def _mark_drained(
    context: RunContext,
    survivors: list[Job],
) -> Counter:
    """Cancelled work is pending or ambiguous — the row decides."""
    counts: Counter = Counter()
    statuses = await jobs_repo.statuses_of(
        context.sessions,
        [job.op_id for job in survivors],
    )
    in_flight = [
        job for job in survivors
        if statuses.get(job.op_id) == 'in_flight'
    ]
    for job in in_flight:
        context.stream.emit(
            vocab.DRAIN_TIMEOUT,
            level='warn',
            job=job.name,
            op_id=job.op_id,
            action='mark ambiguous',
        )
    await asyncio.gather(*[
        tx.apply(context.sessions, tx.Change(
            run_id=context.run_id,
            op_id=row.op_id,
            event=vocab.DRAIN_TIMEOUT,
            from_status='in_flight',
            to_status='ambiguous',
            ts=context.now(),
            detail=json.dumps({'reason': 'drain_grace_expired'}),
        ))
        for row in in_flight
    ])
    counts['ambiguous'] = len(in_flight)
    counts['pending'] = len(survivors) - len(in_flight)
    return counts


def _narrate_flush(context: RunContext, counts: Counter) -> None:
    context.stream.emit(
        vocab.NARRATE_STATE_FLUSH,
        succeeded=counts.get('succeeded', 0),
        ambiguous=counts.get('ambiguous', 0),
        pending=counts.get('pending', 0),
    )
