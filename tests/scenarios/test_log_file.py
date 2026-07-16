import json

from tests.helpers import SEED, run_cli
from tests.scenarios.test_s01_happy import WEB01_FLAGS, submit_web01


def submit_logged(server, tmp_path, log_path):
    return run_cli(
        [
            'submit',
            *WEB01_FLAGS,
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--log-file',
            str(log_path),
        ]
    )


def read_log(log_path) -> list[dict]:
    return [json.loads(line) for line in log_path.read_text().splitlines()]


def test_log_file_carries_the_event_stream_instead_of_stderr(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    log_path = tmp_path / 'run.log'

    outcome = submit_logged(server, tmp_path, log_path)

    assert outcome.exit_code == 0
    assert outcome.stderr_events == []
    logged = read_log(log_path)
    narrated = [(event['event'], event.get('job')) for event in logged]
    assert ('job.accepted', 'web-01') in narrated
    assert ('http.request', 'web-01') in narrated
    assert ('http.response', 'web-01') in narrated
    for event in logged:
        assert 'ts' in event
        assert 'level' in event
        assert event['run_id'].startswith('r_')


def test_consecutive_runs_append_to_one_log(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    log_path = tmp_path / 'run.log'

    submit_logged(server, tmp_path, log_path)
    submit_logged(server, tmp_path, log_path)

    run_ids = {event['run_id'] for event in read_log(log_path)}
    assert len(run_ids) == 2


def test_resume_accepts_the_flag_and_logs_there(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    log_path = tmp_path / 'resume.log'
    submit_web01(server, tmp_path)

    state_flags = ['--state-file', str(tmp_path / 'state.db'), '--log-file', str(log_path)]
    outcome = run_cli(['resume', '--endpoint', server.base_url, *state_flags])

    assert outcome.exit_code == 0
    assert outcome.stderr_events == []
    assert any(event['event'] == 'resume.plan' for event in read_log(log_path))


def test_unwritable_log_file_is_a_usage_error(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    log_path = tmp_path / 'no-such-dir' / 'run.log'

    outcome = submit_logged(server, tmp_path, log_path)

    assert outcome.exit_code == 2
    assert '--log-file' in outcome.stderr
    assert not (tmp_path / 'state.db').exists()
