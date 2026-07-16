import asyncio

from automation_cli.cli.options import ResumeOpts
from automation_cli.core import exit_codes
from automation_cli.core.aimd import AimdLimiter
from automation_cli.engine import lifecycle, planner, reconcile
from automation_cli.engine.attempt import AttemptPolicy
from automation_cli.engine.drain import DrainController
from automation_cli.engine.pool import submit_pool
from automation_cli.engine.runtime import (
    ContainerLease,
    RunContext,
    make_context,
)
from automation_cli.obs import vocab
from automation_cli.state import guard, tx
from automation_cli.state.models import Job
from automation_cli.state.repo import queries

_BASE_COUNTS = ('succeeded', 'skipped', 'failed', 'unresolved')


async def run_resume(opts: ResumeOpts, argv: str) -> dict[str, int]:
    """Finish what a previous run left: reconcile first, then submit."""
    await guard.ensure_endpoint_matches(
        opts.common.state_file,
        opts.common.endpoint,
    )
    async with ContainerLease(opts.common) as container:
        context = await make_context(container, opts.common.endpoint)
        context.limiter = AimdLimiter(clock=context.clock, rate=opts.rate)
        return await _resume_to_completion(context, opts, argv)


async def _resume_to_completion(
    context: RunContext,
    opts: ResumeOpts,
    argv: str,
) -> dict[str, int]:
    await lifecycle.start_run(context, argv)
    plan = await planner.collect(
        context.sessions,
        context.clock.now(),
        opts.stale_after,
        hashes=opts.scope_hashes,
        selector_ops=await _selector_ops(context, opts),
    )
    context.stream.emit(
        vocab.NARRATE_RESUME_PLAN,
        pending=len(plan.pending),
        ambiguous=len(plan.ambiguous),
        in_flight_stale=len(plan.stale_in_flight),
    )
    counts = await _work_through(context, opts, plan)
    summary = {label: counts.get(label, 0) for label in _BASE_COUNTS}
    await lifecycle.finish_run(context, exit_codes.resolve(summary))
    return summary


async def _work_through(
    context: RunContext,
    opts: ResumeOpts,
    plan: planner.ResumePlan,
) -> dict[str, int]:
    policy = AttemptPolicy(
        max_attempts=opts.max_attempts,
        backoff_base=opts.backoff_base,
        timeout=opts.timeout,
        reconcile_attempts=opts.reconcile_attempts,
    )
    await _reclaim_stale(context, plan)
    counts = dict.fromkeys(('succeeded', 'failed', 'unresolved'), 0)
    to_submit = list(plan.pending)
    answers = await asyncio.gather(*[
        reconcile.resolve(context, job, policy.reconcile_policy())
        for job in plan.ambiguous
    ])
    for job, answer in zip(plan.ambiguous, answers, strict=True):
        if answer == 'pending':
            job.status = 'pending'
            to_submit.append(job)
        elif answer == 'parked':
            counts['unresolved'] += 1
        else:
            counts['succeeded'] += 1
    controller = DrainController(context.stream, opts.drain_grace)
    controller.install()
    pool_counts = await submit_pool(
        context,
        to_submit,
        policy,
        opts.concurrency,
        controller,
    )
    controller.uninstall()
    for label, count in pool_counts.items():
        counts[label] = counts.get(label, 0) + count
    return counts


async def _reclaim_stale(
    context: RunContext,
    plan: planner.ResumePlan,
) -> None:
    """A stale in_flight row may have reached the server: ambiguous.

    Reclaiming bumps the fencing epoch, so a wedged claimant that
    wakes up later matches zero rows forever after.
    """
    if not plan.stale_in_flight:
        return
    context.stream.emit(
        vocab.RECOVER_STALE,
        level='warn',
        jobs=[job.name for job in plan.stale_in_flight],
        note='in_flight with no live process — treating as ambiguous',
    )
    await asyncio.gather(*[
        tx.apply(context.sessions, tx.Change(
            run_id=context.run_id,
            op_id=job.op_id,
            event=vocab.RECOVER_STALE,
            from_status='in_flight',
            to_status='ambiguous',
            ts=context.now(),
            fields={
                'claimed_by_run': context.run_id,
                'claim_epoch': Job.claim_epoch + 1,
            },
        ))
        for job in plan.stale_in_flight
    ])
    plan.ambiguous.extend(plan.stale_in_flight)


async def _selector_ops(
    context: RunContext,
    opts: ResumeOpts,
) -> set[str] | None:
    if opts.selector is None:
        return None
    rows = await queries.find_operations(context.sessions, opts.selector)
    return {job.op_id for job in rows}
