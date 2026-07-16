import json
from pathlib import Path

from tests.db_reader import read_runs
from tests.helpers import SEED, run_cli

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


def status(tmp_path, server, args):
    state_file = str(tmp_path / 'state.db')
    return run_cli(['status', *args, '--endpoint', server.base_url, '--state-file', state_file])


def test_status_answers_from_local_state(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    outcome = status(tmp_path, server, ['cache-01'])

    assert outcome.exit_code == 0
    assert 'succeeded' in outcome.stdout
    assert 'i-0' in outcome.stdout


def test_status_json_is_machine_readable(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    outcome = status(tmp_path, server, ['cache-01', '--output', 'json'])

    row = json.loads(outcome.stdout)
    assert row['job'] == 'cache-01'
    assert row['status'] == 'succeeded'
    assert row['attempts'] == 1
    assert row['instance_id'].startswith('i-0')
    assert len(row['key']) == 26


def test_status_never_writes_a_row(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)
    runs_before = read_runs(tmp_path / 'state.db')

    status(tmp_path, server, ['cache-01'])

    assert read_runs(tmp_path / 'state.db') == runs_before


def test_status_works_while_the_service_is_down(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)
    endpoint = server.base_url
    state_file = str(tmp_path / 'state.db')
    server.stop()

    outcome = run_cli(['status', 'cache-01', '--endpoint', endpoint, '--state-file', state_file])

    assert outcome.exit_code == 0


def test_bare_status_lists_every_operation(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    outcome = status(tmp_path, server, [])

    assert outcome.exit_code == 0
    for name in ('cache-01', 'web-01', 'db-01'):
        assert name in outcome.stdout


def test_bare_status_json_lists_every_operation(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    outcome = status(tmp_path, server, ['--output', 'json'])

    rows = json.loads(outcome.stdout)
    assert {row['job'] for row in rows} == {'cache-01', 'web-01', 'db-01'}


def test_unknown_job_is_exit_one(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    outcome = status(tmp_path, server, ['nosuch-99'])

    assert outcome.exit_code == 1


def test_key_and_op_id_select_the_same_operation(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)
    by_name = json.loads(status(tmp_path, server, ['cache-01', '--output', 'json']).stdout)

    outcome = status(tmp_path, server, [by_name['key'], '--output', 'json'])
    by_key = json.loads(outcome.stdout)

    assert by_key == by_name


def test_history_replays_the_journal(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    outcome = status(tmp_path, server, ['cache-01', '--history'])

    assert outcome.exit_code == 0
    assert 'job.registered' in outcome.stdout
    assert 'attempt.started' in outcome.stdout
    assert 'attempt.ok' in outcome.stdout


def test_verify_reports_agreement_then_drift(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    agreeing = status(tmp_path, server, ['cache-01', '--verify'])
    assert agreeing.exit_code == 0
    assert 'matches' in agreeing.stdout

    row = json.loads(status(tmp_path, server, ['cache-01', '--output', 'json']).stdout)
    store = server.app.state.store
    store.instances.pop(row['instance_id'])

    drifted = status(tmp_path, server, ['cache-01', '--verify'])
    assert drifted.exit_code == 1
    assert 'drift' in drifted.stdout
