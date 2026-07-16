from pathlib import Path

from tests.db_reader import read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'


def submit_fleet(server, tmp_path):
    return run_cli(
        [
            'submit',
            '--input',
            str(INSTANCES / 'fleet-20.jsonl'),
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--concurrency',
            '8',
            '--rate',
            '200/s',
            '--backoff-base',
            '5ms',
        ]
    )


def test_hidden_rate_limit_is_survived_as_a_set(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, rate_limit=8.0)

    outcome = submit_fleet(server, tmp_path)

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 20
    assert outcome.summary()['failed'] == 0
    statuses = {job['status'] for job in read_jobs(tmp_path / 'state.db')}
    assert statuses == {'succeeded'}
    assert_invariants(tmp_path / 'state.db')


def test_one_429_pauses_globally_and_halves_the_rate(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, rate_limit=8.0)

    outcome = submit_fleet(server, tmp_path)

    responses = [event for event in outcome.stderr_events if event['event'] == 'http.response']
    throttled = [event for event in responses if event['status'] == 429]
    assert throttled

    pause = next(event for event in outcome.stderr_events if event['event'] == 'ratelimit.pause')
    assert pause['scope'] == 'global'
    assert pause['source'] == 'retry-after'

    adapt = next(event for event in outcome.stderr_events if event['event'] == 'ratelimit.adapt')
    assert adapt['rate_after'] == adapt['rate_before'] / 2
    assert adapt['reason'] == 'http_429'
