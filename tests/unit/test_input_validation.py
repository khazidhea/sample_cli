import json

from automation_cli.input.batch_check import check_batch

VALID = {
    'name': 'web-01',
    'type': 'c5.large',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}


def write_jsonl(tmp_path, lines):
    path = tmp_path / 'jobs.jsonl'
    path.write_text('\n'.join(lines) + '\n')
    return path


def test_valid_file_yields_jobs_in_order(tmp_path):
    path = write_jsonl(tmp_path, [
        json.dumps(VALID),
        json.dumps({**VALID, 'name': 'db-01'}),
    ])

    report = check_batch(path)

    assert report.errors == []
    assert [job['name'] for job in report.jobs] == ['web-01', 'db-01']


def test_all_problems_reported_at_once_with_line_numbers(tmp_path):
    missing_type = {key: VALID[key] for key in VALID if key != 'type'}
    path = write_jsonl(tmp_path, [
        json.dumps(VALID),
        json.dumps(missing_type),
        '{"name": "cache-01", "type":',
    ])

    report = check_batch(path)

    assert report.jobs == []
    assert len(report.errors) == 2
    assert report.errors[0].line == 2
    assert 'type' in report.errors[0].message
    assert report.errors[1].line == 3
    assert 'JSON' in report.errors[1].message


def test_one_name_with_two_payloads_violates_name_identity(tmp_path):
    path = write_jsonl(tmp_path, [
        json.dumps(VALID),
        json.dumps({**VALID, 'type': 't3.small'}),
    ])

    report = check_batch(path)

    assert report.jobs == []
    assert len(report.errors) == 1
    assert 'web-01' in report.errors[0].message


def test_repeated_identical_lines_are_allowed(tmp_path):
    path = write_jsonl(tmp_path, [json.dumps(VALID), json.dumps(VALID)])

    report = check_batch(path)

    assert report.errors == []
    assert len(report.jobs) == 2
