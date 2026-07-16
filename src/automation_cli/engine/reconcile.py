import json
from dataclasses import dataclass

from automation_cli.core import backoff
from automation_cli.engine.runtime import RunContext
from automation_cli.net import api
from automation_cli.obs import vocab
from automation_cli.state import tx
from automation_cli.state.models import Job

_FOUND = 200
_NOT_FOUND = 404
_BACKOFF_CAP = 30.0


@dataclass(frozen=True)
class ReconcilePolicy:
    """GET-by-key budget per ambiguous row, same backoff schedule."""

    attempts: int = 3
    backoff_base: float = 0.5
    timeout: float = 10.0


async def resolve(
    context: RunContext,
    job: Job,
    policy: ReconcilePolicy,
) -> str:
    """Ask the server what an ambiguous row's outcome really was.

    found -> succeeded, no resubmit; 404 -> pending, retry safe;
    can't ask -> parked, still ambiguous. Lookups are journaled
    but never increment attempts.
    """
    attempt = 0
    while attempt < policy.attempts:
        attempt += 1
        reply = await _lookup_once(context, job, attempt, policy)
        if reply.status == _FOUND:
            await _record_found(context, job, reply)
            return 'succeeded'
        if reply.status == _NOT_FOUND:
            await _record_not_found(context, job)
            return 'pending'
        if attempt < policy.attempts:
            await _wait_between_lookups(context, attempt, policy)
    await _record_parked(context, job, policy.attempts)
    return 'parked'


async def _lookup_once(
    context: RunContext,
    job: Job,
    attempt: int,
    policy: ReconcilePolicy,
) -> api.Reply:
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.RECONCILE_LOOKUP,
        from_status='ambiguous',
        to_status='ambiguous',
        ts=context.now(),
    ))
    context.stream.emit(
        vocab.RECONCILE_LOOKUP,
        job=job.name,
        op_id=job.op_id,
        attempt=attempt,
        path=f'/v1/instances?key={job.key}',
    )
    reply = await api.lookup_by_key(
        context.http,
        context.endpoint,
        job.key,
        request_timeout=policy.timeout,
    )
    if reply.status not in {_FOUND, _NOT_FOUND}:
        context.stream.emit(
            vocab.NARRATE_RECONCILE_ERROR,
            level='error',
            job=job.name,
            op_id=job.op_id,
            status=reply.status,
            error=reply.describe(),
            note='lookup endpoint also degraded',
        )
    return reply


async def _record_found(
    context: RunContext,
    job: Job,
    reply: api.Reply,
) -> None:
    instance_id = reply.body.get('instance_id')
    context.stream.emit(
        vocab.RECONCILE_FOUND,
        job=job.name,
        op_id=job.op_id,
        instance_id=instance_id,
        server_state=reply.body.get('state'),
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.RECONCILE_FOUND,
        from_status='ambiguous',
        to_status='succeeded',
        ts=context.now(),
        detail=json.dumps({'instance_id': instance_id}),
        fields={'instance_id': instance_id, 'reconciled': True},
        supersede_failed_of=job.name,
    ))


async def _record_not_found(context: RunContext, job: Job) -> None:
    context.stream.emit(
        vocab.RECONCILE_NOT_FOUND,
        job=job.name,
        op_id=job.op_id,
        status=_NOT_FOUND,
        conclusion=(
            'not processed as of this read — retry safe, same key'
        ),
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.RECONCILE_NOT_FOUND,
        from_status='ambiguous',
        to_status='pending',
        ts=context.now(),
    ))


async def _record_parked(
    context: RunContext,
    job: Job,
    lookups: int,
) -> None:
    context.stream.emit(
        vocab.RECONCILE_UNAVAILABLE,
        level='error',
        job=job.name,
        op_id=job.op_id,
        attempts=lookups,
    )
    context.stream.emit(
        vocab.NARRATE_JOB_PARKED,
        level='warn',
        job=job.name,
        op_id=job.op_id,
        status='ambiguous',
        note='outcome unknown — will reconcile on resume',
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.RECONCILE_UNAVAILABLE,
        from_status='ambiguous',
        to_status='ambiguous',
        ts=context.now(),
        fields={'reason': 'reconcile_unavailable'},
    ))


async def _wait_between_lookups(
    context: RunContext,
    attempt: int,
    policy: ReconcilePolicy,
) -> None:
    delay = backoff.next_delay(
        attempt,
        base=policy.backoff_base,
        cap=_BACKOFF_CAP,
        rng=context.rng,
    )
    await context.clock.sleep(delay)
