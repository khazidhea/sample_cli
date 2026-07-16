import asyncio
import os

from automation_cli.cli.options import SubmitOpts
from automation_cli.core.aimd import AimdLimiter
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.endpoint import normalize
from automation_cli.core.hashing import payload_hash
from automation_cli.engine import dedup
from automation_cli.engine.attempt import AttemptPolicy, submit_job
from automation_cli.engine.runtime import (
    ContainerLease,
    RunContext,
    make_context,
)
from automation_cli.obs import vocab
from automation_cli.state import guard, schema, tx
from automation_cli.state.models import Job, Run
from automation_cli.state.repo import jobs as jobs_repo
from automation_cli.state.repo import runs as runs_repo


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
    summary = {'succeeded': 0, 'skipped': 0, 'failed': 0, 'unresolved': 0}
    await _start_run(context, opts, argv)
    plan = await dedup.decide(context.sessions, opts.jobs, opts.force)
    _narrate_skips(context, plan)
    summary['skipped'] = len(plan.skips)
    jobs = await _collect_jobs(context, plan)
    outcomes = await _submit_all(context, jobs, opts)
    for outcome in outcomes:
        summary[outcome] += 1
    exit_code = 0 if summary['failed'] == 0 else 1
    await runs_repo.finalize(
        context.sessions,
        context.run_id,
        context.now(),
        exit_code,
    )
    return summary


async def _start_run(context: RunContext, opts: SubmitOpts, argv: str):
    now = context.now()
    await schema.ensure(
        context.engine,
        context.sessions,
        normalize(opts.common.endpoint),
        now,
    )
    context.run_id = context.mint_id('r')
    context.stream.run_id = context.run_id
    await runs_repo.insert(context.sessions, Run(
        run_id=context.run_id,
        started_at=now,
        argv=argv,
        pid=os.getpid(),
        heartbeat_at=now,
    ))


def _narrate_skips(context: RunContext, plan: dedup.DedupPlan) -> None:
    for skip in plan.skips:
        context.stream.emit(
            vocab.NARRATE_JOB_SKIPPED,
            job=skip.name,
            reason='duplicate',
            hash=skip.hash,
            instance_id=skip.instance_id,
        )


async def _register_all(
    context: RunContext,
    plan: dedup.DedupPlan,
) -> list[Job]:
    if not plan.to_submit:
        return []
    jobs = [_build_job(context, payload) for payload in plan.to_submit]
    await jobs_repo.register_batch(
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
    for job in jobs:
        context.stream.emit(
            vocab.NARRATE_JOB_ACCEPTED,
            job=job.name,
            op_id=job.op_id,
            key=job.key,
            hash=job.hash,
            status='pending',
        )
    return jobs


async def _collect_jobs(
    context: RunContext,
    plan: dedup.DedupPlan,
) -> list[Job]:
    registered = await _register_all(context, plan)
    return registered + await _reopen_retries(context, plan.retries)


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


async def _submit_all(
    context: RunContext,
    jobs: list[Job],
    opts: SubmitOpts,
) -> list[str]:
    policy = AttemptPolicy(
        max_attempts=opts.max_attempts,
        backoff_base=opts.backoff_base,
        timeout=opts.timeout,
        reconcile_attempts=opts.reconcile_attempts,
    )
    slots = asyncio.Semaphore(opts.concurrency)
    async with asyncio.TaskGroup() as group:
        tasks = [
            group.create_task(_submit_bounded(context, job, policy, slots))
            for job in jobs
        ]
    return [task.result() for task in tasks]


async def _submit_bounded(
    context: RunContext,
    job: Job,
    policy: AttemptPolicy,
    slots: asyncio.Semaphore,
) -> str:
    async with slots:
        return await submit_job(context, job, policy)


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
