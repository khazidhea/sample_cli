import asyncio

from automation_cli.cli.options import SubmitOpts
from automation_cli.core import exit_codes
from automation_cli.core.aimd import AimdLimiter
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.hashing import payload_hash
from automation_cli.engine import dedup, lifecycle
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
from automation_cli.state.repo import jobs as jobs_repo

_BASE_COUNTS = ('succeeded', 'skipped', 'failed', 'unresolved')


async def run_submit(opts: SubmitOpts, argv: str) -> dict[str, int]:
    """Submit the run's jobs; return the summary counters."""
    await guard.ensure_endpoint_matches(
        opts.common.state_file,
        opts.common.endpoint,
    )
    async with ContainerLease(opts.common) as container:
        context = await make_context(container, opts.common.endpoint)
        context.limiter = AimdLimiter(clock=context.clock, rate=opts.rate)
        return await _run_to_completion(context, opts, argv)


async def _run_to_completion(
    context: RunContext,
    opts: SubmitOpts,
    argv: str,
) -> dict[str, int]:
    await lifecycle.start_run(context, argv)
    controller = DrainController(context.stream, opts.drain_grace)
    controller.install()
    plan = await dedup.decide(context.sessions, opts.jobs, opts.force)
    _narrate_skips(context, plan)
    jobs = await _collect_jobs(context, plan)
    counts = await submit_pool(
        context,
        jobs,
        _policy_from(opts),
        opts.concurrency,
        controller,
    )
    controller.uninstall()
    summary = _summarize(counts, skipped=len(plan.skips))
    await lifecycle.finish_run(context, exit_codes.resolve(summary))
    return summary


def _policy_from(opts: SubmitOpts) -> AttemptPolicy:
    return AttemptPolicy(
        max_attempts=opts.max_attempts,
        backoff_base=opts.backoff_base,
        timeout=opts.timeout,
        reconcile_attempts=opts.reconcile_attempts,
    )


def _summarize(counts: dict[str, int], skipped: int) -> dict[str, int]:
    summary = {label: counts.get(label, 0) for label in _BASE_COUNTS}
    summary['skipped'] = skipped
    for extra in ('ambiguous', 'pending', 'interrupted'):
        if counts.get(extra):
            summary[extra] = counts[extra]
    return summary


def _narrate_skips(context: RunContext, plan: dedup.DedupPlan) -> None:
    for skip in plan.skips:
        context.stream.emit(
            vocab.NARRATE_JOB_SKIPPED,
            job=skip.name,
            reason='duplicate',
            hash=skip.hash,
            instance_id=skip.instance_id,
        )


async def _collect_jobs(
    context: RunContext,
    plan: dedup.DedupPlan,
) -> list[Job]:
    registered = await _register_all(context, plan)
    return registered + await _reopen_retries(context, plan.retries)


async def _register_all(
    context: RunContext,
    plan: dedup.DedupPlan,
) -> list[Job]:
    if not plan.to_submit:
        return []
    jobs = [_build_job(context, payload) for payload in plan.to_submit]
    inserted = await jobs_repo.register_batch(
        context.sessions,
        jobs,
        context.run_id,
        supersedes=plan.supersedes,
    )
    context.stream.emit(
        vocab.NARRATE_BATCH_ACCEPTED,
        jobs=len(jobs),
        status='pending',
    )
    for job in inserted:
        context.stream.emit(
            vocab.NARRATE_JOB_ACCEPTED,
            job=job.name,
            op_id=job.op_id,
            key=job.key,
            hash=job.hash,
            status='pending',
        )
    return inserted + await _adopt_lost_races(context, jobs, inserted)


async def _adopt_lost_races(
    context: RunContext,
    wanted: list[Job],
    inserted: list[Job],
) -> list[Job]:
    """Two runs can never mint two keys for one payload.

    A payload another process registered first keeps that process's
    row and key; this run adopts the winner's row and continues it.
    """
    lost = {job.hash for job in wanted} - {job.hash for job in inserted}
    if not lost:
        return []
    adopted = await jobs_repo.live_by_hashes(context.sessions, lost)
    for row in adopted:
        context.stream.emit(
            vocab.NARRATE_JOB_ACCEPTED,
            job=row.name,
            op_id=row.op_id,
            key=row.key,
            hash=row.hash,
            status=row.status,
            note='adopted — registered first by another run',
        )
    return adopted


async def _reopen_retries(
    context: RunContext,
    retries: list[Job],
) -> list[Job]:
    """Reopen matched failed rows: retry.matched, same key.

    Rows still pending just continue; dedup shields only success.
    """
    failed_rows = [job for job in retries if job.status == 'failed']
    for job in failed_rows:
        context.stream.emit(
            vocab.NARRATE_RETRY_MATCHED,
            job=job.name,
            op_id=job.op_id,
            key=job.key,
            prior_attempts=job.attempts,
            note='payload matches failed row — retrying',
        )
    await asyncio.gather(*[
        tx.apply(context.sessions, tx.Change(
            run_id=context.run_id,
            op_id=row.op_id,
            event=vocab.RETRY_MATCHED,
            from_status='failed',
            to_status='pending',
            ts=context.now(),
            fields={'reason': None},
        ))
        for row in failed_rows
    ])
    for reopened in failed_rows:
        reopened.status = 'pending'
    return retries


def _build_job(context: RunContext, payload: dict) -> Job:
    return Job(
        op_id=context.mint_id('op'),
        hash=payload_hash(payload),
        name=payload['name'],
        payload=canonical_bytes(payload).decode(),
        key=context.mint(),
        status='pending',
        updated_at=context.now(),
    )
