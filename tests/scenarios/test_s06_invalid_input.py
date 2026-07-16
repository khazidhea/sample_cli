from pathlib import Path

from tests.db_reader import read_events, read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'


def submit_mixed(server, tmp_path):
    return run_cli(
        [
            'submit',
            '--input',
            str(INSTANCES / 'mixed.jsonl'),
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
        ]
    )


def test_one_bad_job_does_not_abort_the_batch(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    outcome = submit_mixed(server, tmp_path)

    assert outcome.exit_code == 1
    assert outcome.summary()['succeeded'] == 2
    assert outcome.summary()['failed'] == 1
    assert_invariants(tmp_path / 'state.db')


def test_the_rejection_is_terminal_on_attempt_one(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    submit_mixed(server, tmp_path)

    jobs = read_jobs(tmp_path / 'state.db')
    [failed] = [job for job in jobs if job['name'] == 'gpu-01']
    assert failed['status'] == 'failed'
    assert failed['attempts'] == 1
    assert 'z9.mega' in failed['reason']
    events = read_events(tmp_path / 'state.db')
    rejections = [event for event in events if event['event'] == 'attempt.rejected']
    assert len(rejections) == 1


def test_the_servers_message_is_surfaced_verbatim(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    outcome = submit_mixed(server, tmp_path)

    errors = [event for event in outcome.stderr_events if event['level'] == 'error']
    messages = [str(event.get('error', '')) for event in errors]
    assert any('z9.mega' in message for message in messages)
