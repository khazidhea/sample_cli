import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from automation_cli.core import status
from automation_cli.core.fold import fold
from automation_cli.state import tx
from automation_cli.state.engine import sessions_for
from automation_cli.state.models import Base, Event, Job

TS = '2026-01-01T00:00:00.000Z'


def drive(coroutine):
    return asyncio.run(coroutine)


async def fresh_writer(run_id='r_test'):
    engine = create_async_engine('sqlite+aiosqlite://')
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = sessions_for(engine)
    return tx.Writer(sessions=sessions, run_id=run_id, now=lambda: TS)


async def register(writer, op_id='op_1', name='web-01', **overrides):
    job = Job(
        op_id=op_id,
        hash=overrides.get('hash', f'hash-{op_id}'),
        name=name,
        payload='{}',
        key=overrides.get('key', f'key-{op_id}'),
        status=overrides.get('status', status.PENDING),
        updated_at=TS,
    )
    async with writer.sessions() as session, session.begin():
        session.add(job)
    return job


async def snapshot_and_journal(writer, op_id):
    async with writer.sessions() as session:
        job = await session.get(Job, op_id)
        events = await session.scalars(
            select(Event.event)
            .where(Event.op_id == op_id)
            .order_by(Event.event_id),
        )
        return job, list(events)


async def assert_journal_agrees(writer, op_id):
    job, events = await snapshot_and_journal(writer, op_id)
    assert fold(events) == job.status, events
    assert job.attempts == events.count('attempt.started')
    return job, events


def test_claim_lands_exactly_once():
    async def scenario():
        writer = await fresh_writer()
        await register(writer)
        first = await tx.claim(writer, 'op_1')
        second = await tx.claim(writer, 'op_1')
        job, events = await assert_journal_agrees(writer, 'op_1')
        return first, second, job, events

    first, second, job, events = drive(scenario())
    assert first is True
    assert second is False
    assert job.status == status.IN_FLIGHT
    assert job.attempts == 1
    assert job.claimed_by_run == 'r_test'
    assert job.claim_epoch == 1
    assert events == ['attempt.started']


def test_happy_path_keeps_journal_and_snapshot_agreeing():
    async def scenario():
        writer = await fresh_writer()
        job = await register(writer)
        await tx.claim(writer, job.op_id)
        await tx.succeed(
            writer,
            job,
            instance_id='i-123',
            replayed=False,
            http_status=201,
        )
        return await assert_journal_agrees(writer, job.op_id)

    job, events = drive(scenario())
    assert job.status == status.SUCCEEDED
    assert job.instance_id == 'i-123'
    assert events == ['attempt.started', 'attempt.ok']


def test_bookkeeping_events_leave_the_status_alone():
    async def scenario():
        writer = await fresh_writer()
        job = await register(writer)
        await tx.claim(writer, job.op_id)
        await tx.mark_ambiguous(writer, job.op_id, 'timeout')
        await tx.reconcile_lookup(writer, job.op_id)
        await tx.park(writer, job.op_id)
        return await assert_journal_agrees(writer, job.op_id)

    job, events = drive(scenario())
    assert job.status == status.AMBIGUOUS
    assert job.reason == 'reconcile_unavailable'
    assert events == [
        'attempt.started',
        'attempt.timeout',
        'reconcile.lookup',
        'reconcile.unavailable',
    ]


def test_reconcile_not_found_returns_the_row_to_pending():
    async def scenario():
        writer = await fresh_writer()
        job = await register(writer)
        await tx.claim(writer, job.op_id)
        await tx.mark_ambiguous(writer, job.op_id, 'connection reset')
        await tx.reconcile_not_found(writer, job.op_id)
        return await assert_journal_agrees(writer, job.op_id)

    job, _ = drive(scenario())
    assert job.status == status.PENDING
    assert job.attempts == 1


def test_fenced_transitions_ignore_rows_claimed_by_another_run():
    async def scenario():
        writer = await fresh_writer()
        stranger = tx.Writer(
            sessions=writer.sessions,
            run_id='r_other',
            now=lambda: TS,
        )
        job = await register(writer)
        await tx.claim(writer, job.op_id)
        await tx.exhaust_budget(
            stranger,
            job.op_id,
            from_status=status.IN_FLIGHT,
        )
        return await assert_journal_agrees(writer, job.op_id)

    job, events = drive(scenario())
    assert job.status == status.IN_FLIGHT
    assert events == ['attempt.started']


def test_success_retires_the_names_failed_generations():
    async def scenario():
        writer = await fresh_writer()
        await register(
            writer,
            op_id='op_old',
            name='web-01',
            status=status.FAILED,
        )
        fresh = await register(writer, op_id='op_new', name='web-01')
        await tx.claim(writer, 'op_new')
        await tx.succeed(
            writer,
            fresh,
            instance_id='i-9',
            replayed=False,
            http_status=201,
        )
        old, old_events = await snapshot_and_journal(writer, 'op_old')
        new, _ = await assert_journal_agrees(writer, 'op_new')
        return old, old_events, new

    old, old_events, new = drive(scenario())
    assert new.status == status.SUCCEEDED
    assert old.superseded_by == 'op_new'
    assert 'job.superseded' in old_events


def test_retry_matched_reopens_and_clears_the_reason():
    async def scenario():
        writer = await fresh_writer()
        job = await register(writer)
        await tx.claim(writer, job.op_id)
        await tx.reject(
            writer,
            job.op_id,
            reason='invalid_input: bad region',
            http_status=400,
        )
        await tx.retry_matched(writer, job.op_id)
        return await assert_journal_agrees(writer, job.op_id)

    job, events = drive(scenario())
    assert job.status == status.PENDING
    assert job.reason is None
    assert events == [
        'attempt.started',
        'attempt.rejected',
        'retry.matched',
    ]
