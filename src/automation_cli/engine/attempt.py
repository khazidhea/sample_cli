import json

from automation_cli.cli.options import TuningOpts
from automation_cli.core import backoff, classify, status
from automation_cli.engine import reconcile
from automation_cli.engine.runtime import RunContext
from automation_cli.net import api
from automation_cli.obs import vocab
from automation_cli.state import tx
from automation_cli.state.models import Job

_BACKOFF_CAP = 30.0
_CONTINUE = 'continue'


async def submit_job(
    context: RunContext,
    job: Job,
    tuning: TuningOpts,
) -> str:
    """Drive one job through its attempts until a terminal answer.

    The budget is per run; the cumulative count lives in the
    journal as attempt.started events.
    """
    attempt = 0
    while attempt < tuning.max_attempts:
        attempt += 1
        claimed = await _claim(context, job, attempt)
        if not claimed:
            context.stream.emit(
                vocab.NARRATE_JOB_CLAIM,
                job=job.name,
                op_id=job.op_id,
                outcome='already_claimed',
            )
            return 'claimed_elsewhere'
        outcome = await _drive_attempt(context, job, attempt, tuning)
        if outcome != _CONTINUE:
            return outcome
    return await _give_up_pending(context, job)


async def _drive_attempt(
    context: RunContext,
    job: Job,
    attempt: int,
    tuning: TuningOpts,
) -> str:
    reply = await _attempt_once(context, job, attempt, tuning)
    outcome = await _settle(context, job, reply, tuning)
    if outcome is not None:
        return outcome
    _notify_rate_limited(context, reply)
    exhausted = attempt == tuning.max_attempts
    await _record_retryable(context, job, reply, exhausted=exhausted)
    if exhausted:
        return status.FAILED
    await _wait_before_retry(context, job, attempt, tuning, reply)
    return _CONTINUE


async def _settle(
    context: RunContext,
    job: Job,
    reply: api.Reply,
    tuning: TuningOpts,
) -> str | None:
    """Record a terminal verdict; None means retry territory."""
    verdict = _verdict_of(reply)
    if verdict == classify.Verdict.SUCCESS:
        await _record_success(context, job, reply)
        return status.SUCCEEDED
    if verdict == classify.Verdict.TERMINAL:
        await _record_rejection(context, job, reply)
        return status.FAILED
    if verdict == classify.Verdict.AMBIGUOUS:
        return await _resolve_ambiguity(context, job, reply, tuning)
    return None


async def _resolve_ambiguity(
    context: RunContext,
    job: Job,
    reply: api.Reply,
    tuning: TuningOpts,
) -> str:
    """Never guess: write the unknown down, then ask the server.

    A 404 answer sends the job back to pending and the retry still
    consumes the attempt budget — a black-holing server can't trap
    us in an infinite verify-retry loop.
    """
    await _record_ambiguous(context, job, reply)
    answer = await reconcile.resolve(context, job, tuning)
    if answer == status.PENDING:
        return _CONTINUE
    if answer == 'parked':
        return 'unresolved'
    return answer


async def _give_up_pending(context: RunContext, job: Job) -> str:
    """The budget ran out while the row sat pending after reconcile."""
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.BUDGET_EXHAUSTED,
        fence_run=context.run_id,
        from_status=status.PENDING,
        to_status=status.FAILED,
        ts=context.now(),
        fields={'reason': 'retry_budget_exhausted'},
    ))
    return status.FAILED


def _notify_rate_limited(context: RunContext, reply: api.Reply) -> None:
    if _verdict_of(reply) != classify.Verdict.RATE_LIMITED:
        return
    before, after = context.limiter.on_rate_limited(reply.retry_after)
    if reply.retry_after is not None:
        context.stream.emit(
            vocab.NARRATE_RATELIMIT_PAUSE,
            scope='global',
            for_ms=round(reply.retry_after * 1000),
            source='retry-after',
        )
    context.stream.emit(
        vocab.NARRATE_RATELIMIT_ADAPT,
        rate_before=before,
        rate_after=after,
        reason='http_429',
    )


async def _claim(context: RunContext, job: Job, attempt: int) -> bool:
    """The claim IS the state transition: exactly one run wins.

    SQLite serializes writers; the loser sees zero rows updated
    and moves on. Journal row and claim commit together.
    """
    landed = await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_STARTED,
        from_status=status.PENDING,
        to_status=status.IN_FLIGHT,
        ts=context.now(),
        count_attempt=True,
        require_status=status.PENDING,
        fields={
            'claimed_by_run': context.run_id,
            'claim_epoch': Job.claim_epoch + 1,
        },
    ))
    return landed > 0


async def _attempt_once(
    context: RunContext,
    job: Job,
    attempt: int,
    tuning: TuningOpts,
) -> api.Reply:
    await context.limiter.acquire()
    context.stream.emit_state(
        job.name,
        job.op_id,
        status.PENDING,
        status.IN_FLIGHT,
    )
    context.stream.emit(
        vocab.NARRATE_HTTP_REQUEST,
        job=job.name,
        op_id=job.op_id,
        attempt=attempt,
        method='POST',
        path='/v1/instances',
    )
    reply = await api.create_instance(
        context.http,
        context.endpoint,
        json.loads(job.payload),
        job.key,
        request_timeout=tuning.timeout,
    )
    _narrate_reply(context, job, attempt, reply)
    return reply


def _verdict_of(reply: api.Reply) -> classify.Verdict:
    if reply.failure is not None:
        return classify.for_transport(reply.failure)
    return classify.for_status(reply.status or 0)


def _error_detail(reply: api.Reply) -> str:
    return json.dumps({'error': reply.describe()})


def _narrate_reply(
    context: RunContext,
    job: Job,
    attempt: int,
    reply: api.Reply,
) -> None:
    if reply.failure is not None:
        context.stream.emit(
            vocab.NARRATE_HTTP_ERROR,
            level='error',
            job=job.name,
            op_id=job.op_id,
            attempt=attempt,
            error=reply.failure.value,
        )
        return
    levels = {
        classify.Verdict.SUCCESS: 'info',
        classify.Verdict.TERMINAL: 'error',
    }
    context.stream.emit(
        vocab.NARRATE_HTTP_RESPONSE,
        level=levels.get(_verdict_of(reply), 'warn'),
        job=job.name,
        op_id=job.op_id,
        attempt=attempt,
        status=reply.status,
        instance_id=reply.body.get('instance_id'),
        error=reply.body.get('detail'),
    )


async def _record_success(
    context: RunContext,
    job: Job,
    reply: api.Reply,
) -> None:
    context.stream.emit_state(
        job.name,
        job.op_id,
        status.IN_FLIGHT,
        status.SUCCEEDED,
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_OK,
        fence_run=context.run_id,
        from_status=status.IN_FLIGHT,
        to_status=status.SUCCEEDED,
        ts=context.now(),
        detail=json.dumps({'http_status': reply.status}),
        fields={
            'instance_id': reply.body.get('instance_id'),
            'replayed': bool(reply.body.get('replayed', False)),
        },
        supersede_failed_of=job.name,
    ))


async def _record_rejection(
    context: RunContext,
    job: Job,
    reply: api.Reply,
) -> None:
    detail = reply.body.get('detail', '')
    context.stream.emit_state(
        job.name,
        job.op_id,
        status.IN_FLIGHT,
        status.FAILED,
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_REJECTED,
        fence_run=context.run_id,
        from_status=status.IN_FLIGHT,
        to_status=status.FAILED,
        ts=context.now(),
        detail=json.dumps({'http_status': reply.status}),
        fields={'reason': f'invalid_input: {detail}'},
    ))


async def _record_ambiguous(
    context: RunContext,
    job: Job,
    reply: api.Reply,
) -> None:
    context.stream.emit_state(
        job.name,
        job.op_id,
        status.IN_FLIGHT,
        status.AMBIGUOUS,
    )
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_TIMEOUT,
        fence_run=context.run_id,
        from_status=status.IN_FLIGHT,
        to_status=status.AMBIGUOUS,
        ts=context.now(),
        detail=_error_detail(reply),
    ))


async def _record_retryable(
    context: RunContext,
    job: Job,
    reply: api.Reply,
    exhausted: bool,
) -> None:
    if exhausted:
        context.stream.emit_state(
            job.name,
            job.op_id,
            status.IN_FLIGHT,
            status.FAILED,
        )
        await tx.apply(context.sessions, tx.Change(
            run_id=context.run_id,
            op_id=job.op_id,
            event=vocab.BUDGET_EXHAUSTED,
            fence_run=context.run_id,
            from_status=status.IN_FLIGHT,
            to_status=status.FAILED,
            ts=context.now(),
            detail=_error_detail(reply),
            fields={'reason': 'retry_budget_exhausted'},
        ))
        return
    await tx.apply(context.sessions, tx.Change(
        run_id=context.run_id,
        op_id=job.op_id,
        event=vocab.ATTEMPT_FAILED,
        fence_run=context.run_id,
        from_status=status.IN_FLIGHT,
        to_status=status.PENDING,
        ts=context.now(),
        detail=_error_detail(reply),
    ))


async def _wait_before_retry(
    context: RunContext,
    job: Job,
    attempt: int,
    tuning: TuningOpts,
    reply: api.Reply,
) -> None:
    delay = backoff.next_delay(
        attempt,
        base=tuning.backoff_base,
        cap=_BACKOFF_CAP,
        rng=context.rng,
    )
    if reply.retry_after is not None:
        delay = backoff.respect_retry_after(
            reply.retry_after,
            computed=delay,
            rng=context.rng,
        )
    context.stream.emit(
        vocab.NARRATE_RETRY_BACKOFF,
        job=job.name,
        op_id=job.op_id,
        next_attempt=attempt + 1,
        delay_ms=round(delay * 1000),
        reason=reply.describe(),
    )
    await context.clock.sleep(delay)
