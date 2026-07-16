import json
import os
import random
from dataclasses import dataclass

import niquests

from automation_cli.cli.options import SubmitOpts
from automation_cli.core import ulid
from automation_cli.core.canonical import canonical_bytes
from automation_cli.core.clock import Clock, SystemClock, rfc3339
from automation_cli.core.hashing import payload_hash
from automation_cli.obs import vocab
from automation_cli.state import schema, tx
from automation_cli.state.engine import EngineLease, Sessions, sessions_for
from automation_cli.state.models import Job, Run
from automation_cli.state.repo import jobs as jobs_repo
from automation_cli.state.repo import runs as runs_repo

_CREATED = 201


@dataclass
class RunContext:
    """Wiring one write-run needs everywhere: db, ids, clock."""

    sessions: Sessions
    run_id: str
    clock: Clock
    rng: random.Random
    endpoint: str

    def now(self) -> str:
        return rfc3339(self.clock.now())

    def mint(self) -> str:
        return ulid.mint(self.rng)

    def mint_id(self, prefix: str) -> str:
        tail = self.mint().lower()
        return f'{prefix}_{tail}'


async def run_submit(opts: SubmitOpts, argv: str) -> dict[str, int]:
    """Submit the run's jobs; return the summary counters."""
    summary = {'succeeded': 0, 'skipped': 0, 'failed': 0}
    if opts.inline is None:
        return summary
    async with EngineLease(opts.common.state_file) as engine:
        context = await _start_run(engine, opts, argv)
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


async def _start_run(engine, opts: SubmitOpts, argv: str) -> RunContext:
    sessions = sessions_for(engine)
    context = RunContext(
        sessions=sessions,
        run_id='',
        clock=SystemClock(),
        rng=random.Random(),
        endpoint=opts.common.endpoint,
    )
    now = context.now()
    await schema.ensure(engine, sessions, opts.common.endpoint, now)
    context.run_id = context.mint_id('r')
    await runs_repo.insert(sessions, Run(
        run_id=context.run_id,
        started_at=now,
        argv=argv,
        pid=os.getpid(),
        heartbeat_at=now,
    ))
    return context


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
    response = await _post(context, payload, job.key)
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
    return job


async def _post(context: RunContext, payload: dict, key: str):
    async with niquests.AsyncSession() as session:
        return await session.post(
            f'{context.endpoint}/v1/instances',
            json=payload,
            headers={'Idempotency-Key': key},
        )


async def _record_reply(context: RunContext, job: Job, response) -> str:
    body = response.json() if response.status_code == _CREATED else {}
    succeeded = response.status_code == _CREATED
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
