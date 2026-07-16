from pathlib import Path

from tests.db_reader import read_events, read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'

# The POST outcome is unknown AND the mechanism for resolving
# unknowns is itself down: three lookups all answer 503.
SCRIPT = [
    {'match': 'node-11', 'fault': 'stall_before_create', 'times': 1},
    {'match': 'lookup:*', 'fault': 'http_503', 'times': 3},
]


def submit_fleet_b(server, tmp_path):
    return run_cli(
        [
            'submit',
            '--input',
            str(INSTANCES / 'fleet-b.jsonl'),
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--timeout',
            '300ms',
            '--backoff-base',
            '5ms',
        ]
    )


def test_unreconcilable_job_is_parked_with_exit_four(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)

    outcome = submit_fleet_b(server, tmp_path)

    assert outcome.exit_code == 4
    assert outcome.summary()['succeeded'] == 9
    assert outcome.summary()['failed'] == 0
    assert outcome.summary()['unresolved'] == 1
    jobs = read_jobs(tmp_path / 'state.db')
    [parked] = [job for job in jobs if job['name'] == 'node-11']
    assert parked['status'] == 'ambiguous'
    assert parked['attempts'] == 1
    assert parked['reason'] == 'reconcile_unavailable'
    assert_invariants(tmp_path / 'state.db')


def test_reconcile_tries_are_journaled_but_never_counted(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)

    outcome = submit_fleet_b(server, tmp_path)

    events = read_events(tmp_path / 'state.db')
    lookups = [event for event in events if event['event'] == 'reconcile.lookup']
    assert len(lookups) == 3
    unavailable = next(event for event in outcome.stderr_events if event['event'] == 'reconcile.unavailable')
    assert unavailable['attempts'] == 3
    parked_note = next(event for event in outcome.stderr_events if event['event'] == 'job.parked')
    assert parked_note['job'] == 'node-11'


def test_scoped_resume_settles_the_parked_job(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)
    submit_fleet_b(server, tmp_path)

    outcome = run_cli(
        [
            'resume',
            'node-11',
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--backoff-base',
            '5ms',
        ]
    )

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 1
    jobs = read_jobs(tmp_path / 'state.db')
    [settled] = [job for job in jobs if job['name'] == 'node-11']
    assert settled['status'] == 'succeeded'
    assert_invariants(tmp_path / 'state.db')
