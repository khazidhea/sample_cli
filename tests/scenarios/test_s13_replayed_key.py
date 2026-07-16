from tests.db_reader import read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

VAULT = ['--name', 'vault-01', '--type', 'c5.xlarge', '--region', 'eu-west-1', '--image', 'ubuntu-24.04']
FAIL_AFTER = [{'match': 'vault-01', 'fault': 'fail_after_create', 'times': 1}]


def submit_vault(server, tmp_path):
    return run_cli(
        [
            'submit',
            *VAULT,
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


def test_retry_is_replayed_not_reexecuted(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=FAIL_AFTER)

    outcome = submit_vault(server, tmp_path)

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 1
    [job] = read_jobs(tmp_path / 'state.db')
    assert job['status'] == 'succeeded'
    assert job['attempts'] == 2
    assert job['replayed'] == 1
    assert server.app.state.store.ordinals == {'vault-01': 1}
    assert len(server.app.state.store.instances) == 1
    assert_invariants(tmp_path / 'state.db')


def test_the_replay_is_visible_in_narration(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=FAIL_AFTER)

    outcome = submit_vault(server, tmp_path)

    responses = [event for event in outcome.stderr_events if event['event'] == 'http.response']
    replayed = next(event for event in responses if event['status'] == 200)
    assert replayed['attempt'] == 2
