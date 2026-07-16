import asyncio
import json
import os

import niquests

from automation_cli.cli.options import SubmitOpts
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.endpoint import normalize
from automation_cli.core.hashing import payload_hash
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
    summary = {'succeeded': 0, 'skipped': 0, 'failed': 0}
    await guard.ensure_endpoint_matches(
        opts.common.state_file,
        opts.common.endpoint,
    )
    async with ContainerLease(opts.common) as container:
        context = await make_context(container, opts.common.endpoint)
        await _start_run(context, opts, argv)
        outcomes = await _submit_all(context, opts.jobs)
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


async def _submit_all(
    context: RunContext,
    jobs: tuple[dict, ...],
) -> list[str]:
    async with asyncio.TaskGroup() as group:
        tasks = [
            group.create_task(_submit_one(context, payload))
            for payload in jobs
        ]
    return [task.result() for task in tasks]


async def _submit_one(context: RunContext, payload: dict) -> str:
    job = await _register(context, payload)
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_STARTED,
        from_status='pending',
        to_status='in_flight',
        ts=context.now(),
        count_attempt=True,
    ))
    context.stream.emit_state(job.name, job.op_id, 'pending', 'in_flight')
    response = await _post(context, job, payload)
    return await _record_reply(context, job, response)


async def _register(context: RunContext, payload: dict) -> Job:
    job = Job(
        op_id=context.mint_id('op'),
        hash=payload_hash(payload),
        name=payload['name'],
        payload=canonical_bytes(payload).decode(),
        key=context.mint(),
        status='pending',
        updated_at=context.now(),
    )
    await jobs_repo.register(context.sessions, job, context.run_id)
    context.stream.emit(
        vocab.NARRATE_JOB_ACCEPTED,
        job=job.name,
        op_id=job.op_id,
        key=job.key,
        hash=job.hash,
        status='pending',
    )
    return job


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
    body = response.json() if response.status_code == _CREATED else {}
    succeeded = response.status_code == _CREATED
    context.stream.emit(
        vocab.NARRATE_HTTP_RESPONSE,
        job=job.name,
        op_id=job.op_id,
        attempt=1,
        status=response.status_code,
        instance_id=body.get('instance_id'),
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_OK if succeeded else vocab.ATTEMPT_FAILED,
        from_status='in_flight',
        to_status='succeeded' if succeeded else 'failed',
        ts=context.now(),
        detail=json.dumps({'http_status': response.status_code}),
        fields={'instance_id': body.get('instance_id')},
    ))
    return 'succeeded' if succeeded else 'failed'
