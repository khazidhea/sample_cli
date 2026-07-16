import re

from tests.db_reader import read_events, read_jobs, read_meta, read_runs
from tests.helpers import run_cli
from tests.invariants import assert_invariants

ULID_SHAPE = re.compile('^[0-9A-HJKMNP-TV-Z]{26}$')
SHA256_SHAPE = re.compile('^[0-9a-f]{64}$')

WEB01_FLAGS = [
    '--name', 'web-01',
    '--type', 'c5.large',
    '--region', 'eu-west-1',
    '--image', 'ubuntu-24.04',
]


def submit_web01(server, tmp_path, extra: list[str] | None = None):
    return run_cli([
        'submit',
        *WEB01_FLAGS,
        '--endpoint', server.base_url,
        '--state-file', str(tmp_path / 'state.db'),
        '--output', 'json',
        *(extra or []),
    ])


def test_single_inline_job_succeeds(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    outcome = submit_web01(server, tmp_path)

    assert outcome.exit_code == 0
    summary = outcome.summary()
    assert summary['succeeded'] == 1
    assert summary['skipped'] == 0
    assert summary['failed'] == 0


def test_created_instance_exists_server_side(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    assert server.app.state.store.ordinals == {'web-01': 1}


def test_job_row_records_the_operation_durably(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    [job] = read_jobs(tmp_path / 'state.db')
    assert job['name'] == 'web-01'
    assert job['status'] == 'succeeded'
    assert job['attempts'] == 1
    assert ULID_SHAPE.match(job['key'])
    assert SHA256_SHAPE.match(job['hash'])
    assert job['instance_id'] in server.app.state.store.instances


def test_key_on_server_matches_key_on_disk(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    [job] = read_jobs(tmp_path / 'state.db')
    assert list(server.app.state.store.keys) == [job['key']]


def test_meta_pins_schema_and_endpoint(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    meta = read_meta(tmp_path / 'state.db')
    assert meta['schema_version'] == 1
    assert meta['endpoint'] == server.base_url


def test_journal_tells_the_whole_story(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    transitions = [
        (event['event'], event['from_status'], event['to_status'])
        for event in read_events(tmp_path / 'state.db')
    ]
    assert transitions == [
        ('job.registered', None, 'pending'),
        ('attempt.started', 'pending', 'in_flight'),
        ('attempt.ok', 'in_flight', 'succeeded'),
    ]
    assert_invariants(tmp_path / 'state.db')


def test_run_row_records_argv_and_exit_code(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    [run] = read_runs(tmp_path / 'state.db')
    assert 'submit' in run['argv']
    assert 'web-01' in run['argv']
    assert run['exit_code'] == 0
    assert run['finished_at'] is not None
