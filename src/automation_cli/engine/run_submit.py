import asyncio
import json
import os

import niquests

from automation_cli.cli.options import SubmitOpts
from automation_cli.core import classify
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.endpoint import normalize
from automation_cli.core.hashing import payload_hash
from automation_cli.engine import dedup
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

_CREATED = 201


async def run_submit(opts: SubmitOpts, argv: str) -> dict[str, int]:
    """Submit the run's jobs; return the summary counters."""
    await guard.ensure_endpoint_matches(
        opts.common.state_file,
        opts.common.endpoint,
    )
    async with ContainerLease(opts.common) as container:
        context = await make_context(container, opts.common.endpoint)
        return await _run_to_completion(context, opts, argv)


async def _run_to_completion(
    context: RunContext,
    opts: SubmitOpts,
    argv: str,
) -> dict[str, int]:
    summary = {'succeeded': 0, 'skipped': 0, 'failed': 0}
    await _start_run(context, opts, argv)
    plan = await dedup.decide(context.sessions, opts.jobs, opts.force)
    _narrate_skips(context, plan)
    summary['skipped'] = len(plan.skips)
    jobs = await _register_all(context, plan)
    outcomes = await _submit_all(context, jobs, opts.concurrency)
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


async def _submit_all(
    context: RunContext,
    jobs: list[Job],
    concurrency: int,
) -> list[str]:
    slots = asyncio.Semaphore(concurrency)
    async with asyncio.TaskGroup() as group:
        tasks = [
            group.create_task(_submit_one(context, job, slots))
            for job in jobs
        ]
    return [task.result() for task in tasks]


async def _submit_one(
    context: RunContext,
    job: Job,
    slots: asyncio.Semaphore,
) -> str:
    async with slots:
        await tx.apply(context.sessions, tx.Change(
            run_id=context.run_id,
            op_id=job.op_id,
            event=vocab.ATTEMPT_STARTED,
            from_status='pending',
            to_status='in_flight',
            ts=context.now(),
            count_attempt=True,
        ))
        context.stream.emit_state(
            job.name,
            job.op_id,
            'pending',
            'in_flight',
        )
        response = await _post(context, job, json.loads(job.payload))
        return await _record_reply(context, job, response)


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


async def _post(context: RunContext, job: Job, payload: dict):
    context.stream.emit(
        vocab.NARRATE_HTTP_REQUEST,
        job=job.name,
        op_id=job.op_id,
        attempt=1,
        method='POST',
        path='/v1/instances',
    )
    async with niquests.AsyncSession() as session:
        return await session.post(
            f'{context.endpoint}/v1/instances',
            json=payload,
            headers={'Idempotency-Key': job.key},
        )


async def _record_reply(context: RunContext, job: Job, response) -> str:
    verdict = classify.for_status(response.status_code)
    body = response.json()
    succeeded = verdict == classify.Verdict.SUCCESS
    context.stream.emit(
        vocab.NARRATE_HTTP_RESPONSE,
        level='info' if succeeded else 'error',
        job=job.name,
        op_id=job.op_id,
        attempt=1,
        status=response.status_code,
        instance_id=body.get('instance_id'),
        error=body.get('detail'),
    )
    if succeeded:
        await _record_success(context, job, response.status_code, body)
        return 'succeeded'
    await _record_rejection(context, job, response.status_code, body)
    return 'failed'


async def _record_success(
    context: RunContext,
    job: Job,
    status: int,
    body: dict,
) -> None:
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_OK,
        from_status='in_flight',
        to_status='succeeded',
        ts=context.now(),
        detail=json.dumps({'http_status': status}),
        fields={'instance_id': body.get('instance_id')},
        supersede_failed_of=job.name,
    ))


async def _record_rejection(
    context: RunContext,
    job: Job,
    status: int,
    body: dict,
) -> None:
    detail = body.get('detail', '')
    reason = f'invalid_input: {detail}'
    context.stream.emit_state(job.name, job.op_id, 'in_flight', 'failed')
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_REJECTED,
        from_status='in_flight',
        to_status='failed',
        ts=context.now(),
        detail=json.dumps({'http_status': status}),
        fields={'reason': reason},
    ))
