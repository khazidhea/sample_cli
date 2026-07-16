import socket

from tests.db_reader import read_events, read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

WEB09 = ['--name', 'web-09', '--type', 'c5.large', '--region', 'eu-west-1', '--image', 'ubuntu-24.04']


def refused_port() -> int:
    probe = socket.socket()
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def submit_web09(endpoint, tmp_path):
    return run_cli(
        [
            'submit',
            *WEB09,
            '--endpoint',
            endpoint,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--backoff-base',
            '5ms',
        ]
    )


def test_budget_spent_fails_loudly_and_keeps_state(tmp_path):
    endpoint = f'http://127.0.0.1:{refused_port()}'

    outcome = submit_web09(endpoint, tmp_path)

    assert outcome.exit_code == 1
    assert outcome.summary()['failed'] == 1
    [job] = read_jobs(tmp_path / 'state.db')
    assert job['status'] == 'failed'
    assert job['attempts'] == 5
    assert job['reason'] == 'retry_budget_exhausted'
    events = read_events(tmp_path / 'state.db')
    exhaustions = [event for event in events if event['event'] == 'budget.exhausted']
    assert len(exhaustions) == 1
    assert_invariants(tmp_path / 'state.db')


def test_rerun_when_service_is_back_matches_the_failed_row(fakecloud, tmp_path):
    port = refused_port()
    endpoint = f'http://127.0.0.1:{port}'
    submit_web09(endpoint, tmp_path)
    [before] = read_jobs(tmp_path / 'state.db')

    fakecloud(seed=SEED, port=port)
    rerun = submit_web09(endpoint, tmp_path)

    assert rerun.exit_code == 0
    assert rerun.summary()['succeeded'] == 1
    matched = next(event for event in rerun.stderr_events if event['event'] == 'retry.matched')
    assert matched['job'] == 'web-09'
    assert matched['prior_attempts'] == 5
    [job] = read_jobs(tmp_path / 'state.db')
    assert job['op_id'] == before['op_id']
    assert job['key'] == before['key']
    assert job['attempts'] == 6
    assert job['status'] == 'succeeded'
    assert_invariants(tmp_path / 'state.db')
