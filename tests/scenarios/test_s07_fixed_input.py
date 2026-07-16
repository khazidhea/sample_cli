import json
from pathlib import Path

from tests.db_reader import read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'


def submit_file(server, tmp_path, jobs_file):
    return run_cli(
        [
            'submit',
            '--input',
            str(jobs_file),
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
        ]
    )


def fixed_file(tmp_path) -> Path:
    source = (INSTANCES / 'mixed.jsonl').read_text()
    fixed = tmp_path / 'mixed.jsonl'
    fixed.write_text(source.replace('z9.mega', 'p4.xlarge'))
    return fixed


def test_corrected_payload_becomes_a_new_operation(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_file(server, tmp_path, INSTANCES / 'mixed.jsonl')

    rerun = submit_file(server, tmp_path, fixed_file(tmp_path))

    assert rerun.exit_code == 0
    assert rerun.summary()['skipped'] == 2
    assert rerun.summary()['succeeded'] == 1
    jobs = read_jobs(tmp_path / 'state.db')
    gpu_rows = [job for job in jobs if job['name'] == 'gpu-01']
    assert len(gpu_rows) == 2
    [old] = [job for job in gpu_rows if job['status'] == 'failed']
    [new] = [job for job in gpu_rows if job['status'] == 'succeeded']
    assert old['hash'] != new['hash']
    assert old['key'] != new['key']
    assert old['superseded_by'] == new['op_id']
    assert new['superseded_by'] is None
    assert_invariants(tmp_path / 'state.db')


def test_status_lists_both_generations_newest_first(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_file(server, tmp_path, INSTANCES / 'mixed.jsonl')
    submit_file(server, tmp_path, fixed_file(tmp_path))

    outcome = run_cli(
        [
            'status',
            'gpu-01',
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
        ]
    )

    rows = json.loads(outcome.stdout)
    assert len(rows) == 2
    assert rows[0]['status'] == 'succeeded'
    assert rows[0]['live'] is True
    assert rows[1]['status'] == 'failed'
    assert rows[1]['live'] is False
