from pathlib import Path

from tests.db_reader import read_events, read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'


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
        ]
    )


def test_batch_of_three_succeeds_as_a_set(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    outcome = submit_batch(server, tmp_path)

    assert outcome.exit_code == 0
    assert outcome.summary()['succeeded'] == 3
    names = {job['name'] for job in read_jobs(tmp_path / 'state.db')}
    assert names == {'web-01', 'db-01', 'cache-01'}
    assert_invariants(tmp_path / 'state.db')


def test_every_job_gets_its_own_key(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    submit_batch(server, tmp_path)

    keys = {job['key'] for job in read_jobs(tmp_path / 'state.db')}
    assert len(keys) == 3


def test_the_whole_plan_is_durable_before_the_first_request(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    submit_batch(server, tmp_path)

    events = read_events(tmp_path / 'state.db')
    registered = [event['event_id'] for event in events if event['event'] == 'job.registered']
    started = [event['event_id'] for event in events if event['event'] == 'attempt.started']
    assert len(registered) == 3
    assert max(registered) < min(started)


def test_batch_accepted_narration(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    outcome = submit_batch(server, tmp_path)

    [accepted] = [event for event in outcome.stderr_events if event['event'] == 'batch.accepted']
    assert accepted['jobs'] == 3
