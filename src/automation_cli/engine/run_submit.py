import json
import os
import random
from dataclasses import dataclass

import niquests
from dishka import AsyncContainer
from sqlalchemy.ext.asyncio import AsyncEngine

from automation_cli.cli.options import SubmitOpts
from automation_cli.core import ulid
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.clock import Clock, rfc3339
from automation_cli.core.hashing import payload_hash
from automation_cli.engine.runtime import build_container
from automation_cli.obs import vocab
from automation_cli.obs.stream import EventStream
from automation_cli.state import schema, tx
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Job, Run
from automation_cli.state.repo import jobs as jobs_repo
from automation_cli.state.repo import runs as runs_repo

_CREATED = 201


@dataclass
class RunContext:
    """Wiring one write-run needs everywhere: db, ids, clock, voice."""

    engine: AsyncEngine
    sessions: Sessions
    clock: Clock
    rng: random.Random
    stream: EventStream
    endpoint: str
    run_id: str = ''

    def now(self) -> str:
        return rfc3339(self.clock.now())

    def mint(self) -> str:
        return ulid.mint(self.rng)

    def mint_id(self, prefix: str) -> str:
        tail = self.mint().lower()
        return f'{prefix}_{tail}'


class ContainerLease:
    """Async context manager owning the DI container's lifecycle."""

    def __init__(self, container: AsyncContainer) -> None:
        self.container = container

    async def __aenter__(self) -> AsyncContainer:
        return self.container

    async def __aexit__(self, *exc_info) -> None:
        await self.container.close()


async def run_submit(opts: SubmitOpts, argv: str) -> dict[str, int]:
    """Submit the run's jobs; return the summary counters."""
    summary = {'succeeded': 0, 'skipped': 0, 'failed': 0}
    if opts.inline is None:
        return summary
    async with ContainerLease(build_container(opts.common)) as container:
        context = await _make_context(container, opts)
        await _start_run(context, opts, argv)
        outcome = await _submit_one(context, opts.inline.payload())
        summary[outcome] += 1
        exit_code = 0 if summary['failed'] == 0 else 1
        await runs_repo.finalize(
            context.sessions,
            context.run_id,
            context.now(),
            exit_code,
        )
    return summary


async def _make_context(
    container: AsyncContainer,
    opts: SubmitOpts,
) -> RunContext:
    return RunContext(
        engine=await container.get(AsyncEngine),
        sessions=await container.get(Sessions),
        clock=await container.get(Clock),
        rng=await container.get(random.Random),
        stream=await container.get(EventStream),
        endpoint=opts.common.endpoint,
    )


async def _start_run(context: RunContext, opts: SubmitOpts, argv: str):
    now = context.now()
    await schema.ensure(
        context.engine,
        context.sessions,
        opts.common.endpoint,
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
