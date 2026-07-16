import asyncio

from automation_cli.cli.options import SubmitOpts
from automation_cli.core import status
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.hashing import payload_hash
from automation_cli.engine import dedup, lifecycle
from automation_cli.engine.drain import DrainController
from automation_cli.engine.pool import submit_pool
from automation_cli.engine.runtime import RunContext
from automation_cli.obs import vocab
from automation_cli.state import tx
from automation_cli.state.models import Job
from automation_cli.state.repo import jobs as jobs_repo


async def run_submit(opts: SubmitOpts, argv: str) -> dict[str, int]:
    """Submit the run's jobs; return the summary counters."""
    async with lifecycle.open_run(opts.common, opts.tuning, argv) as context:
        return await _run_to_completion(context, opts)


async def _run_to_completion(
    context: RunContext,
    opts: SubmitOpts,
) -> dict[str, int]:
    controller = DrainController(context.stream, opts.tuning.drain_grace)
    controller.install()
    plan = await dedup.decide(context.sessions, opts.jobs, opts.force)
    _narrate_skips(context, plan)
    jobs = await _collect_jobs(context, plan)
    counts = await submit_pool(context, jobs, opts.tuning, controller)
    controller.uninstall()
    return await lifecycle.seal_run(context, counts, skipped=len(plan.skips))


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
        status=status.PENDING,
    )
    for job in inserted:
        context.stream.emit(
            vocab.NARRATE_JOB_ACCEPTED,
            job=job.name,
            op_id=job.op_id,
            key=job.key,
            hash=job.hash,
            status=status.PENDING,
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
    failed_rows = [job for job in retries if job.status == status.FAILED]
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
            from_status=status.FAILED,
            to_status=status.PENDING,
            ts=context.now(),
            fields={'reason': None},
        ))
        for row in failed_rows
    ])
    for reopened in failed_rows:
        reopened.status = status.PENDING
    return retries


def _build_job(context: RunContext, payload: dict) -> Job:
    return Job(
        op_id=context.mint_id('op'),
        hash=payload_hash(payload),
        name=payload['name'],
        payload=canonical_bytes(payload).decode(),
        key=context.mint(),
        status=status.PENDING,
        updated_at=context.now(),
    )
