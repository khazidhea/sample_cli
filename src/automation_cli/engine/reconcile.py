import json

from automation_cli.cli.options import TuningOpts
from automation_cli.core import backoff, status
from automation_cli.engine.runtime import RunContext
from automation_cli.net import api
from automation_cli.obs import vocab
from automation_cli.state import tx
from automation_cli.state.models import Job

_FOUND = 200
_NOT_FOUND = 404
_BACKOFF_CAP = 30.0


async def resolve(
    context: RunContext,
    job: Job,
    tuning: TuningOpts,
) -> str:
    """Ask the server what an ambiguous row's outcome really was.

    found -> succeeded, no resubmit; 404 -> pending, retry safe;
    can't ask -> parked, still ambiguous. Lookups are journaled
    but never increment attempts.
    """
    attempt = 0
    while attempt < tuning.reconcile_attempts:
        attempt += 1
        reply = await _lookup_once(context, job, attempt, tuning)
        if reply.status == _FOUND:
            await _record_found(context, job, reply)
            return status.SUCCEEDED
        if reply.status == _NOT_FOUND:
            await _record_not_found(context, job)
            return status.PENDING
        if attempt < tuning.reconcile_attempts:
            await _wait_between_lookups(context, attempt, tuning)
    await _record_parked(context, job, tuning.reconcile_attempts)
    return 'parked'


async def _lookup_once(
    context: RunContext,
    job: Job,
    attempt: int,
    tuning: TuningOpts,
) -> api.Reply:
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.RECONCILE_LOOKUP,
        from_status=status.AMBIGUOUS,
        to_status=status.AMBIGUOUS,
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
        request_timeout=tuning.timeout,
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
        from_status=status.AMBIGUOUS,
        to_status=status.SUCCEEDED,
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
        from_status=status.AMBIGUOUS,
        to_status=status.PENDING,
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
        status=status.AMBIGUOUS,
        note='outcome unknown — will reconcile on resume',
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.RECONCILE_UNAVAILABLE,
        from_status=status.AMBIGUOUS,
        to_status=status.AMBIGUOUS,
        ts=context.now(),
        fields={'reason': 'reconcile_unavailable'},
    ))


async def _wait_between_lookups(
    context: RunContext,
    attempt: int,
    tuning: TuningOpts,
) -> None:
    delay = backoff.next_delay(
        attempt,
        base=tuning.backoff_base,
        cap=_BACKOFF_CAP,
        rng=context.rng,
    )
    await context.clock.sleep(delay)
