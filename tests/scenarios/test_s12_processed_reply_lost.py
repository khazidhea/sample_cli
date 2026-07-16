from tests.db_reader import read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

CACHE = ['--name', 'cache-02', '--type', 't3.small', '--region', 'eu-west-1', '--image', 'ubuntu-24.04']
DROP = [{'match': 'cache-02', 'fault': 'drop_response_after_create', 'times': 1}]


def submit_cache(server, tmp_path):
    return run_cli(
        [
            'submit',
            *CACHE,
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--timeout',
            '2s',
            '--backoff-base',
            '5ms',
        ]
    )


def test_lost_reply_is_recovered_without_resubmit(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=DROP)

    outcome = submit_cache(server, tmp_path)

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 1
    [job] = read_jobs(tmp_path / 'state.db')
    assert job['status'] == 'succeeded'
    assert job['attempts'] == 1
    assert job['reconciled'] == 1
    assert_invariants(tmp_path / 'state.db')


def test_no_second_create_ever_happens(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=DROP)

    outcome = submit_cache(server, tmp_path)

    assert server.app.state.store.ordinals == {'cache-02': 1}
    found = next(event for event in outcome.stderr_events if event['event'] == 'reconcile.found')
    assert found['server_state'] == 'running'
    [job] = read_jobs(tmp_path / 'state.db')
    assert job['instance_id'] in server.app.state.store.instances
