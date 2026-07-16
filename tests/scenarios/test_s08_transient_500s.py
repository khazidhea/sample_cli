from pathlib import Path

from tests.db_reader import read_events, read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'
DB01_SCRIPT = [{'match': 'db-01', 'fault': 'http_500', 'times': 2}]


def submit_batch(server, tmp_path):
    return run_cli(
        [
            'submit',
            '--input',
            str(INSTANCES / 'instances.jsonl'),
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


def test_two_500s_are_survived_with_backoff(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=DB01_SCRIPT)

    outcome = submit_batch(server, tmp_path)

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 3
    jobs = read_jobs(tmp_path / 'state.db')
    [db01] = [job for job in jobs if job['name'] == 'db-01']
    assert db01['attempts'] == 3
    assert db01['status'] == 'succeeded'
    assert_invariants(tmp_path / 'state.db')


def test_every_attempt_reuses_the_same_key(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=DB01_SCRIPT)

    submit_batch(server, tmp_path)

    flaky = fakecloud(seed=SEED, script=DB01_SCRIPT)
    clean = fakecloud(seed=SEED)
    for index, reference in enumerate((flaky, clean)):
        run_cli(
            [
                'submit',
                '--input',
                str(INSTANCES / 'instances.jsonl'),
                '--endpoint',
                reference.base_url,
                '--state-file',
                str(tmp_path / f'ref-{index}.db'),
                '--output',
                'json',
                '--backoff-base',
                '5ms',
            ]
        )
    assert flaky.app.state.store.ordinals == clean.app.state.store.ordinals


def test_failed_attempts_are_journaled_before_the_next_try(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=DB01_SCRIPT)

    outcome = submit_batch(server, tmp_path)

    op_names = _op_names(tmp_path)
    events = [
        event['event']
        for event in read_events(tmp_path / 'state.db')
        if event['op_id'] is not None and 'db-01' in op_names[event['op_id']]
    ]
    assert events == [
        'job.registered',
        'attempt.started',
        'attempt.failed',
        'attempt.started',
        'attempt.failed',
        'attempt.started',
        'attempt.ok',
    ]
    backoffs = [event for event in outcome.stderr_events if event['event'] == 'retry.backoff']
    assert len(backoffs) == 2
    assert {event['reason'] for event in backoffs} == {'http_500'}


def _op_names(tmp_path) -> dict:
    return {job['op_id']: job['name'] for job in read_jobs(tmp_path / 'state.db')}
