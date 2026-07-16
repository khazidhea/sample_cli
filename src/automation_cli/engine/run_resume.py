import asyncio

from automation_cli.cli.options import ResumeOpts
from automation_cli.core import status
from automation_cli.engine import lifecycle, planner, reconcile, report
from automation_cli.engine.drain import DrainController
from automation_cli.engine.pool import submit_pool
from automation_cli.engine.runtime import RunContext
from automation_cli.obs import vocab
from automation_cli.state import tx
from automation_cli.state.repo import queries


async def run_resume(opts: ResumeOpts, argv: str) -> report.RunReport:
    """Finish what a previous run left: reconcile first, then submit."""
    async with lifecycle.open_run(opts.common, opts.tuning, argv) as context:
        return await _resume_to_completion(context, opts)


async def _resume_to_completion(context: RunContext, opts: ResumeOpts) -> report.RunReport:
    plan = await planner.collect(
        context.sessions,
        context.clock.now(),
        opts.tuning.stale_after,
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
    summary = await lifecycle.seal_run(context, counts)
    driven = [*plan.pending, *plan.ambiguous]
    return await report.collect(context.sessions, summary, driven)


async def _work_through(context: RunContext, opts: ResumeOpts, plan: planner.ResumePlan) -> dict[str, int]:
    await _reclaim_stale(context, plan)
    counts = dict.fromkeys((status.SUCCEEDED, status.FAILED, 'unresolved'), 0)
    to_submit = list(plan.pending)
    await _settle_ambiguous(context, opts, plan, counts, to_submit)
    controller = DrainController(context.stream, opts.tuning.drain_grace)
    controller.install()
    pool_counts = await submit_pool(context, to_submit, opts.tuning, controller)
    controller.uninstall()
    for label, count in pool_counts.items():
        counts[label] = counts.get(label, 0) + count
    return counts


async def _settle_ambiguous(
    context: RunContext,
    opts: ResumeOpts,
    plan: planner.ResumePlan,
    counts: dict[str, int],
    to_submit: list,
) -> None:
    """Reconcile every ambiguous row and file it by verdict."""
    lookups = [reconcile.resolve(context, job, opts.tuning) for job in plan.ambiguous]
    answers = await asyncio.gather(*lookups)
    for job, answer in zip(plan.ambiguous, answers, strict=True):
        if answer is reconcile.Verdict.RETRY:
            job.status = status.PENDING
            to_submit.append(job)
        elif answer is reconcile.Verdict.PARKED:
            counts['unresolved'] += 1
        else:
            counts[status.SUCCEEDED] += 1


async def _reclaim_stale(context: RunContext, plan: planner.ResumePlan) -> None:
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
    moves = [tx.reclaim_stale(context.writer, job.op_id) for job in plan.stale_in_flight]
    await asyncio.gather(*moves)
    plan.ambiguous.extend(plan.stale_in_flight)


async def _selector_ops(context: RunContext, opts: ResumeOpts) -> set[str] | None:
    if opts.selector is None:
        return None
    rows = await queries.find_operations(context.sessions, opts.selector)
    return {job.op_id for job in rows}
