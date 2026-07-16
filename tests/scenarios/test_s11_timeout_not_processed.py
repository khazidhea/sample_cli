from tests.db_reader import read_events, read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

KAFKA = ['--name', 'kafka-01', '--type', 'm6.large', '--region', 'eu-west-1', '--image', 'ubuntu-24.04']
STALL = [{'match': 'kafka-01', 'fault': 'stall_before_create', 'times': 1}]


def submit_kafka(server, tmp_path):
    return run_cli(
        [
            'submit',
            *KAFKA,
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


def test_timeout_reconciles_to_not_found_then_retries(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=STALL)

    outcome = submit_kafka(server, tmp_path)

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 1
    [job] = read_jobs(tmp_path / 'state.db')
    assert job['status'] == 'succeeded'
    assert job['attempts'] == 2
    assert not job['reconciled']
    assert_invariants(tmp_path / 'state.db')


def test_ambiguity_hits_disk_before_the_reconcile_asks(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=STALL)

    submit_kafka(server, tmp_path)

    events = [event['event'] for event in read_events(tmp_path / 'state.db')]
    assert events == [
        'job.registered',
        'attempt.started',
        'attempt.timeout',
        'reconcile.lookup',
        'reconcile.not_found',
        'attempt.started',
        'attempt.ok',
    ]


def test_reconcile_conclusion_is_narrated(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=STALL)

    outcome = submit_kafka(server, tmp_path)

    not_found = next(event for event in outcome.stderr_events if event['event'] == 'reconcile.not_found')
    assert not_found['job'] == 'kafka-01'
    assert 'retry safe' in not_found['conclusion']
