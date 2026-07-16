from pathlib import Path

from tests.db_reader import read_events, read_jobs, read_runs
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


def test_rerun_skips_all_three_and_exits_zero(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    rerun = submit_batch(server, tmp_path)

    assert rerun.exit_code == 0
    assert rerun.summary()['skipped'] == 3
    assert rerun.summary()['succeeded'] == 0


def test_rerun_touches_neither_jobs_nor_events(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)
    state_db = tmp_path / 'state.db'
    jobs_before = read_jobs(state_db)
    events_before = read_events(state_db)

    submit_batch(server, tmp_path)

    assert read_jobs(state_db) == jobs_before
    assert read_events(state_db) == events_before
    assert len(read_runs(state_db)) == 2
    assert_invariants(state_db)


def test_rerun_never_contacts_the_service(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)
    requests_before = server.app.state.requests_seen

    submit_batch(server, tmp_path)

    assert server.app.state.requests_seen == requests_before


def force_web01(server, tmp_path):
    return run_cli(
        [
            'submit',
            '--name',
            'web-01',
            '--type',
            'c5.large',
            '--region',
            'eu-west-1',
            '--image',
            'ubuntu-24.04',
            '--force',
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
        ]
    )


def test_force_mints_a_sibling_operation(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    forced = force_web01(server, tmp_path)

    assert forced.exit_code == 0
    assert forced.summary()['succeeded'] == 1
    assert forced.summary()['skipped'] == 0
    jobs = read_jobs(tmp_path / 'state.db')
    web01_rows = [job for job in jobs if job['name'] == 'web-01']
    assert len(web01_rows) == 2
    [old] = [job for job in web01_rows if job['superseded_by']]
    [new] = [job for job in web01_rows if not job['superseded_by']]
    assert old['superseded_by'] == new['op_id']
    assert old['hash'] == new['hash']
    assert old['key'] != new['key']
    assert old['instance_id'] != new['instance_id']
    assert_invariants(tmp_path / 'state.db')


def test_after_force_plain_rerun_dedups_from_the_new_row(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)
    force_web01(server, tmp_path)
    requests_before = server.app.state.requests_seen

    rerun = submit_batch(server, tmp_path)

    assert rerun.summary()['skipped'] == 3
    assert server.app.state.requests_seen == requests_before


def test_skips_are_narrated_with_existing_instance(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    submit_batch(server, tmp_path)

    rerun = submit_batch(server, tmp_path)

    skips = [event for event in rerun.stderr_events if event['event'] == 'job.skipped']
    assert {skip['job'] for skip in skips} == {'web-01', 'db-01', 'cache-01'}
    for skip in skips:
        assert skip['reason'] == 'duplicate'
        assert skip['instance_id'].startswith('i-0')
