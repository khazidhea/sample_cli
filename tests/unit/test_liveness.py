import os
from datetime import UTC, datetime, timedelta

from automation_cli.state import liveness
from automation_cli.state.models import Job, Run

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
STALE_AFTER = 60.0
NO_SUCH_PID = 4194303


def make_run(**overrides) -> Run:
    pid = overrides.get('pid', os.getpid())
    fields = {
        'run_id': 'r_1',
        'started_at': '2026-01-01T11:59:00.000Z',
        'finished_at': None,
        'argv': '{}',
        'pid': pid,
        'pid_start': liveness.pid_start_of(pid),
        'heartbeat_at': '2026-01-01T11:59:30.000Z',
    }
    fields.update(overrides)
    return Run(**fields)


def test_a_finalized_run_is_dead():
    run = make_run(finished_at='2026-01-01T11:59:59.000Z')
    assert liveness.run_is_dead(run, NOW, STALE_AFTER)


def test_a_live_beating_process_is_alive():
    assert not liveness.run_is_dead(make_run(), NOW, STALE_AFTER)


def test_a_gone_pid_is_dead():
    run = make_run(pid=NO_SUCH_PID, pid_start=None)
    assert liveness.run_is_dead(run, NOW, STALE_AFTER)


def test_a_recycled_pid_is_dead():
    run = make_run(pid_start='0')
    assert liveness.run_is_dead(run, NOW, STALE_AFTER)


def test_a_silent_heartbeat_is_dead_even_with_a_live_pid():
    run = make_run(heartbeat_at='2026-01-01T11:58:00.000Z')
    late = NOW + timedelta(seconds=STALE_AFTER)
    assert liveness.run_is_dead(run, late, STALE_AFTER)


def test_an_unclaimed_row_counts_as_dead_claim():
    job = Job(op_id='op_1', claimed_by_run=None)
    assert liveness.claim_is_dead(job, {}, NOW, STALE_AFTER)


def test_a_claim_held_by_a_live_run_is_alive():
    run = make_run()
    job = Job(op_id='op_1', claimed_by_run=run.run_id)
    runs = {run.run_id: run}
    assert not liveness.claim_is_dead(job, runs, NOW, STALE_AFTER)


def test_a_claim_by_an_unknown_run_is_dead():
    job = Job(op_id='op_1', claimed_by_run='r_ghost')
    assert liveness.claim_is_dead(job, {}, NOW, STALE_AFTER)
