import json

from tests.helpers import SEED, run_cli

INLINE = [
    '--name', 'web-01',
    '--type', 'c5.large',
    '--region', 'eu-west-1',
    '--image', 'ubuntu-24.04',
]


def submit(args, tmp_path):
    return run_cli([
        'submit',
        '--state-file', str(tmp_path / 'state.db'),
        *args,
    ])


def assert_rejected_without_a_trace(outcome, tmp_path):
    assert outcome.exit_code == 2
    assert not (tmp_path / 'state.db').exists()


def test_unknown_flag_is_a_usage_error(tmp_path):
    outcome = submit(['--input', 'x.jsonl', '--concurency', '8'], tmp_path)

    assert_rejected_without_a_trace(outcome, tmp_path)


def test_input_and_inline_job_are_mutually_exclusive(tmp_path):
    jobs = tmp_path / 'jobs.jsonl'
    jobs.write_text('{}\n')

    outcome = submit(['--input', str(jobs), *INLINE], tmp_path)

    assert_rejected_without_a_trace(outcome, tmp_path)


def test_partial_inline_job_is_a_usage_error(tmp_path):
    outcome = submit(['--name', 'web-01', '--type', 'c5.large'], tmp_path)

    assert_rejected_without_a_trace(outcome, tmp_path)


def test_no_job_at_all_is_a_usage_error(tmp_path):
    outcome = submit([], tmp_path)

    assert_rejected_without_a_trace(outcome, tmp_path)


def test_endpoint_mismatch_is_refused_without_writes(
    fakecloud,
    tmp_path,
):
    server = fakecloud(seed=SEED)
    first = submit(
        [*INLINE, '--endpoint', server.base_url, '--output', 'json'],
        tmp_path,
    )
    assert first.exit_code == 0
    before = (tmp_path / 'state.db').read_bytes()

    mismatched = submit(
        [*INLINE, '--endpoint', 'http://localhost:9999'],
        tmp_path,
    )

    assert mismatched.exit_code == 2
    assert (tmp_path / 'state.db').read_bytes() == before


def test_broken_file_is_rejected_whole_with_line_numbers(tmp_path):
    valid = {
        'name': 'web-01',
        'type': 'c5.large',
        'region': 'eu-west-1',
        'image': 'ubuntu-24.04',
    }
    broken = tmp_path / 'broken.jsonl'
    lines = [
        json.dumps({**valid, 'name': f'web-{index}'})
        for index in range(9)
    ]
    lines[2] = json.dumps({'name': 'web-2', 'region': 'eu-west-1'})
    lines[6] = '{"name": "web-6", "type":'
    broken.write_text('\n'.join([*lines, '']))

    outcome = submit(['--input', str(broken)], tmp_path)

    assert_rejected_without_a_trace(outcome, tmp_path)
    assert 'broken.jsonl:3' in outcome.stdout_and_stderr
    assert 'broken.jsonl:7' in outcome.stdout_and_stderr
    assert '0 of 9 jobs submitted' in outcome.stdout_and_stderr
